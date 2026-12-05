"""Generic signed webhook connector.

Inbound requests are authenticated with an HMAC-SHA256 signature over the raw
body. The receiver is public by design, so the signature is mandatory.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import time
from collections.abc import Mapping
from datetime import datetime
from typing import Any

from app.connectors.base import (
    ConnectorCapability,
    ConnectorContext,
    ConnectorDefinition,
    NormalizedRecord,
    RawRecord,
    checksum_payload,
)
from app.connectors.config import WebhookConnectorConfig
from app.connectors.util import parse_datetime, parse_priority, text
from app.core.errors import BadRequestError, PayloadTooLargeError, UnauthorizedError
from app.models.enums import ConnectorType


def _header(headers: Mapping[str, str], name: str) -> str | None:
    wanted = name.lower()
    for key, value in headers.items():
        if key.lower() == wanted:
            return value
    return None


def _signature(value: str) -> str:
    raw = value.strip()
    return raw.split("=", 1)[1] if raw.startswith("sha256=") else raw


class WebhookConnector(ConnectorDefinition):
    key = "webhook"
    connector_type = ConnectorType.WEBHOOK
    display_name = "Generic webhook"
    description = "Receive signed JSON events from a custom system."
    operational = True
    capabilities = frozenset({ConnectorCapability.RECEIVE})
    credential_fields = ("webhook_secret",)
    supports_webhook = True
    config_model = WebhookConnectorConfig
    status_note = "Operational: HMAC-signed JSON delivery is tested."

    async def authenticate(self, context: ConnectorContext):
        if not context.credentials.get("webhook_secret"):
            raise BadRequestError("A webhook signing secret is required.")
        return await super().authenticate(context)

    async def receive(
        self,
        context: ConnectorContext,
        payload: bytes,
        headers: Mapping[str, str],
    ) -> list[RawRecord]:
        config = WebhookConnectorConfig.model_validate(context.config)
        if len(payload) > config.max_bytes:
            raise PayloadTooLargeError(
                f"The webhook payload exceeds the {config.max_bytes} byte connector limit."
            )
        secret = context.credentials.get("webhook_secret", "")
        if not secret:
            raise UnauthorizedError("The webhook signing secret is not configured.")
        supplied = _header(headers, config.signature_header)
        if not supplied:
            raise UnauthorizedError("The webhook signature header is missing.")
        expected = hmac.new(secret.encode("utf-8"), payload, hashlib.sha256).hexdigest()
        if not hmac.compare_digest(_signature(supplied), expected):
            raise UnauthorizedError("The webhook signature is invalid.")

        if config.timestamp_header and config.tolerance_seconds > 0:
            timestamp = _header(headers, config.timestamp_header)
            if not timestamp:
                raise UnauthorizedError("The webhook timestamp header is missing.")
            try:
                sent_at = float(timestamp)
            except ValueError as exc:
                raise UnauthorizedError("The webhook timestamp is invalid.") from exc
            if abs(time.time() - sent_at) > config.tolerance_seconds:
                raise UnauthorizedError("The webhook timestamp is outside the allowed window.")

        try:
            body: Any = json.loads(payload)
        except json.JSONDecodeError as exc:
            raise BadRequestError("The webhook payload must be valid JSON.") from exc
        if not isinstance(body, dict):
            raise BadRequestError("The webhook payload must be a JSON object.")
        record_id = (
            text(body.get("id"))
            or text(body.get("event_id"))
            or text(body.get("source_record_id"))
            or checksum_payload(body)
        )[:255]
        return [
            RawRecord(
                payload=body,
                source=config.source,
                source_record_id=record_id,
                event_type=(
                    text(body.get("event_type"))
                    or text(body.get("type"))
                    or config.event_type
                )[:80],
            )
        ]

    async def fetch(self, context: ConnectorContext, cursor: str | None = None):
        raise BadRequestError("Webhook connectors are push-driven; polling is not supported.")

    def normalize(self, context: ConnectorContext, raw: RawRecord) -> NormalizedRecord:
        config = WebhookConnectorConfig.model_validate(context.config)
        payload = raw.payload
        source_record_id = (text(raw.source_record_id) or checksum_payload(payload))[:255]
        sender = payload.get("sender") if isinstance(payload.get("sender"), dict) else {}
        occurred_at: datetime = raw.occurred_at or parse_datetime(
            payload.get("occurred_at")
            or payload.get("timestamp")
            or payload.get("created_at")
            or payload.get("time")
        )
        title = (
            text(payload.get("title"))
            or text(payload.get("subject"))
            or text(payload.get("summary"))
            or text(payload.get("message"))
        )
        description = (
            text(payload.get("description"))
            or text(payload.get("body"))
            or text(payload.get("text"))
            or None
        )
        return NormalizedRecord(
            source=text(raw.source) or config.source,
            source_record_id=source_record_id,
            event_type=text(raw.event_type) or config.event_type,
            occurred_at=occurred_at,
            title=title,
            description=description,
            priority=parse_priority(payload.get("priority")),
            category=text(payload.get("category")) or None,
            sender_name=text(payload.get("sender_name")) or text(sender.get("name")) or None,
            sender_email=text(payload.get("sender_email")) or text(sender.get("email")) or None,
            payload=payload,
        )
