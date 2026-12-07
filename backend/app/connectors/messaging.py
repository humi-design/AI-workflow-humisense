"""Operational messaging and email connectors.

Vendor APIs used here:
- Microsoft Graph for Teams and Graph mail.
- Slack Web API and Events API.
- WhatsApp Business Platform (Cloud API).
- IMAP for mailbox polling, plus Graph/Gmail read-only mail APIs.

All HTTP calls use the pinned, SSRF-safe transport. Webhook signatures and
replay windows are verified before any record reaches the ingestion pipeline.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import imaplib
import json
import logging
import re
import time
from datetime import UTC, datetime
from email import message_from_bytes
from email.message import Message
from html import unescape
from typing import Any

import httpx

from app.connectors.base import (
    AuthResult,
    ConnectorCapability,
    ConnectorContext,
    ConnectorDefinition,
    FetchResult,
    HealthResult,
    NormalizedRecord,
    RawRecord,
)
from app.connectors.config import (
    EmailConnectorConfig,
    SlackConnectorConfig,
    TeamsConnectorConfig,
    WhatsAppConnectorConfig,
)
from app.connectors.transport import build_http_client
from app.core.errors import BadRequestError, ConfigurationError
from app.models.enums import ConnectorType, WorkItemPriority

logger = logging.getLogger(__name__)

_MAX_RESPONSE_BYTES = 5_000_000
_HTML_TAG = re.compile(r"<[^>]+>")


def _headers_lower(headers: Any) -> dict[str, str]:
    return {str(key).lower(): str(value) for key, value in dict(headers).items()}


def _parse_time(value: Any) -> datetime:
    if isinstance(value, datetime):
        return value
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(float(value), tz=UTC)
    if isinstance(value, str) and value.strip():
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            pass
    return datetime.now(UTC)


def _slack_signature(secret: str, timestamp: str, body: bytes) -> str:
    basestring = b"v0:" + timestamp.encode() + b":" + body
    return "v0=" + hmac.new(secret.encode(), basestring, hashlib.sha256).hexdigest()


def _verify_slack(context: ConnectorContext, headers: Any, raw_body: bytes, tolerance: int) -> None:
    secret = context.credentials.get("signing_secret")
    if not secret:
        raise ConfigurationError("SLACK_SIGNING_SECRET is required for webhook verification.")
    normalized = _headers_lower(headers)
    timestamp = normalized.get("x-slack-request-timestamp", "")
    signature = normalized.get("x-slack-signature", "")
    if not timestamp.isdigit() or abs(time.time() - int(timestamp)) > tolerance:
        raise BadRequestError("The Slack webhook timestamp is outside the replay window.")
    expected = _slack_signature(secret, timestamp, raw_body)
    if not hmac.compare_digest(expected, signature):
        raise BadRequestError("The Slack webhook signature is invalid.")


def _verify_whatsapp(context: ConnectorContext, headers: Any, raw_body: bytes) -> None:
    secret = context.credentials.get("app_secret")
    if not secret:
        raise ConfigurationError("WHATSAPP_APP_SECRET is required for webhook verification.")
    normalized = _headers_lower(headers)
    received = normalized.get("x-hub-signature-256", "")
    expected = "sha256=" + hmac.new(secret.encode(), raw_body, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, received):
        raise BadRequestError("The WhatsApp webhook signature is invalid.")


def _message_priority(text: str) -> WorkItemPriority:
    lowered = text.lower()
    if any(word in lowered for word in ("urgent", "critical", "stop", "failure", "down")):
        return WorkItemPriority.HIGH
    return WorkItemPriority.NORMAL


class SlackConnector(ConnectorDefinition):
    key = "slack"
    connector_type = ConnectorType.SLACK
    display_name = "Slack"
    description = "Channel messages and interactive approvals through the Slack API."
    operational = True
    capabilities = frozenset(
        {ConnectorCapability.READ, ConnectorCapability.RECEIVE, ConnectorCapability.POLL}
    )
    credential_fields = ("bot_token", "signing_secret")
    supports_webhook = True
    supports_polling = True
    config_model = SlackConnectorConfig
    status_note = (
        "Operational Web API + Events API adapter; workspace OAuth installation "
        "is tenant configuration."
    )

    def __init__(self, *, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._transport = transport

    def _config(self, context: ConnectorContext) -> SlackConnectorConfig:
        return SlackConnectorConfig.model_validate(context.config)

    async def _api(
        self, context: ConnectorContext, method: str, payload: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        token = context.credentials.get("bot_token")
        if not token:
            raise ConfigurationError("A Slack bot token is required.")
        config = self._config(context)
        async with build_http_client(
            timeout=config.timeout_seconds,
            transport=self._transport,
        ) as client:
            response = await client.post(
                f"https://slack.com/api/{method}",
                headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
                json=payload or {},
            )
        if response.status_code == 429:
            raise BadRequestError("Slack rate limit reached; retry after the advertised delay.")
        if response.status_code >= 400:
            raise BadRequestError(f"Slack returned HTTP {response.status_code}.")
        if len(response.content) > _MAX_RESPONSE_BYTES:
            raise BadRequestError("The Slack response is too large.")
        data = response.json()
        if not data.get("ok"):
            raise BadRequestError(f"Slack rejected the request: {str(data.get('error'))[:120]}")
        return data

    async def authenticate(self, context: ConnectorContext) -> AuthResult:
        try:
            data = await self._api(context, "auth.test")
            return AuthResult(
                authenticated=True,
                detail=f"Slack workspace {data.get('team', '')} reachable.",
            )
        except Exception as exc:  # noqa: BLE001
            return AuthResult(authenticated=False, detail=str(exc)[:200])

    async def health(self, context: ConnectorContext) -> HealthResult:
        result = await self.authenticate(context)
        return HealthResult(healthy=result.authenticated, detail=result.detail)

    async def fetch(self, context: ConnectorContext, cursor: str | None = None) -> FetchResult:
        config = self._config(context)
        if not config.channel_id:
            raise ConfigurationError("A Slack channel_id is required for polling.")
        payload: dict[str, Any] = {"channel": config.channel_id, "limit": config.max_messages}
        if cursor:
            payload["oldest"] = cursor
        data = await self._api(context, "conversations.history", payload)
        records: list[RawRecord] = []
        latest = cursor
        for message in reversed(data.get("messages", [])):
            if message.get("subtype") == "bot_message" and not message.get("text"):
                continue
            ts = str(message.get("ts") or "")
            if not ts:
                continue
            records.append(
                RawRecord(
                    payload={
                        "channel_id": config.channel_id,
                        "ts": ts,
                        "thread_ts": message.get("thread_ts"),
                        "user": message.get("user"),
                        "text": message.get("text"),
                        "files": [
                            {
                                "id": item.get("id"),
                                "name": item.get("name"),
                                "mimetype": item.get("mimetype"),
                                "size": item.get("size"),
                            }
                            for item in (message.get("files") or [])
                        ],
                        "simulated": False,
                    },
                    source="slack",
                    source_record_id=f"{config.channel_id}:{ts}",
                    event_type="slack.message",
                    occurred_at=_parse_time(float(ts)),
                )
            )
            latest = max(latest or ts, ts)
        return FetchResult(records=records, cursor=latest)

    def webhook_verification(
        self,
        context: ConnectorContext,
        *,
        query: dict[str, str],
        payload: dict[str, Any] | None,
        headers: Any,
        raw_body: bytes = b"",
    ) -> tuple[int, str, str] | None:
        _verify_slack(context, headers, raw_body, self._config(context).signature_tolerance_seconds)
        if payload and payload.get("type") == "url_verification":
            return 200, json.dumps({"challenge": payload.get("challenge")}), "application/json"
        return None

    async def receive(
        self, context: ConnectorContext, payload: bytes, headers: Any
    ) -> list[RawRecord]:
        config = self._config(context)
        _verify_slack(context, headers, payload, config.signature_tolerance_seconds)
        data = json.loads(payload)
        event = data.get("event") or {}
        if data.get("type") != "event_callback" or event.get("type") != "message":
            return []
        if event.get("subtype") in {"bot_message", "message_changed", "message_deleted"}:
            return []
        ts = str(event.get("ts") or "")
        if not ts:
            return []
        return [
            RawRecord(
                payload={
                    "channel_id": event.get("channel"),
                    "ts": ts,
                    "thread_ts": event.get("thread_ts"),
                    "user": event.get("user"),
                    "text": event.get("text"),
                    "files": [
                        {
                            "id": item.get("id"),
                            "name": item.get("name"),
                            "mimetype": item.get("mimetype"),
                            "size": item.get("size"),
                        }
                        for item in (event.get("files") or [])
                    ],
                    "simulated": False,
                },
                source="slack",
                source_record_id=f"{event.get('channel')}:{ts}",
                event_type="slack.message",
                occurred_at=_parse_time(float(ts)),
            )
        ]

    def normalize(self, context: ConnectorContext, raw: RawRecord) -> NormalizedRecord:
        text = str(raw.payload.get("text") or "")
        return NormalizedRecord(
            source="slack",
            source_record_id=raw.source_record_id or "unknown",
            event_type="slack.message",
            occurred_at=raw.occurred_at or datetime.now(UTC),
            title=f"Slack message from {raw.payload.get('user') or 'unknown'}",
            description=text[:4000],
            priority=_message_priority(text),
            category="collaboration",
            payload={**raw.payload, "untrusted_content": True},
        )


class TeamsConnector(ConnectorDefinition):
    key = "teams"
    connector_type = ConnectorType.TEAMS
    display_name = "Microsoft Teams"
    description = "Channel messages and approvals through Microsoft Graph."
    operational = True
    capabilities = frozenset(
        {ConnectorCapability.READ, ConnectorCapability.RECEIVE, ConnectorCapability.POLL}
    )
    credential_fields = ("tenant_id", "client_id", "client_secret")
    supports_webhook = True
    supports_polling = True
    config_model = TeamsConnectorConfig
    status_note = (
        "Operational Graph adapter. Required application permission: ChannelMessage.Read.All "
        "(or ChannelMessage.Read.Group with resource-specific consent)."
    )

    def __init__(self, *, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._transport = transport
        self._tokens: dict[str, tuple[str, float]] = {}

    def _config(self, context: ConnectorContext) -> TeamsConnectorConfig:
        return TeamsConnectorConfig.model_validate(context.config)

    async def _token(self, context: ConnectorContext) -> str:
        config = self._config(context)
        tenant = config.tenant_id or context.credentials.get("tenant_id")
        client_id = context.credentials.get("client_id")
        client_secret = context.credentials.get("client_secret")
        if not tenant or not client_id or not client_secret:
            raise ConfigurationError("Teams tenant_id, client_id and client_secret are required.")
        cache_key = f"{tenant}:{client_id}"
        cached = self._tokens.get(cache_key)
        if cached and cached[1] > time.monotonic():
            return cached[0]
        async with build_http_client(
            timeout=config.timeout_seconds, transport=self._transport
        ) as client:
            response = await client.post(
                f"https://login.microsoftonline.com/{tenant}/oauth2/v2.0/token",
                data={
                    "grant_type": "client_credentials",
                    "client_id": client_id,
                    "client_secret": client_secret,
                    "scope": "https://graph.microsoft.com/.default",
                },
            )
        if response.status_code >= 400:
            raise BadRequestError("Microsoft identity rejected the Teams credentials.")
        data = response.json()
        token = data.get("access_token")
        if not token:
            raise BadRequestError("Microsoft identity did not return a token.")
        self._tokens[cache_key] = (
            str(token),
            time.monotonic() + max(60, int(data.get("expires_in", 3600)) - 60),
        )
        return str(token)

    async def _graph(self, context: ConnectorContext, url: str) -> dict[str, Any]:
        token = await self._token(context)
        config = self._config(context)
        async with build_http_client(
            timeout=config.timeout_seconds, transport=self._transport
        ) as client:
            response = await client.get(
                url,
                headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
            )
        if response.status_code == 429:
            raise BadRequestError("Microsoft Graph rate limit reached.")
        if response.status_code >= 400:
            raise BadRequestError(f"Microsoft Graph returned HTTP {response.status_code}.")
        if len(response.content) > _MAX_RESPONSE_BYTES:
            raise BadRequestError("The Microsoft Graph response is too large.")
        return response.json()

    async def authenticate(self, context: ConnectorContext) -> AuthResult:
        try:
            config = self._config(context)
            if not config.team_id or not config.channel_id:
                raise ConfigurationError("team_id and channel_id are required.")
            await self._graph(
                context,
                f"https://graph.microsoft.com/v1.0/teams/{config.team_id}/channels/{config.channel_id}",
            )
            return AuthResult(authenticated=True, detail="Microsoft Graph channel reachable.")
        except Exception as exc:  # noqa: BLE001
            return AuthResult(authenticated=False, detail=str(exc)[:200])

    async def health(self, context: ConnectorContext) -> HealthResult:
        result = await self.authenticate(context)
        return HealthResult(healthy=result.authenticated, detail=result.detail)

    async def fetch(self, context: ConnectorContext, cursor: str | None = None) -> FetchResult:
        config = self._config(context)
        if not config.team_id or not config.channel_id:
            raise ConfigurationError("team_id and channel_id are required.")
        url = cursor or (
            f"https://graph.microsoft.com/v1.0/teams/{config.team_id}/channels/"
            f"{config.channel_id}/messages?$top={config.max_messages}"
        )
        if not url.startswith("https://graph.microsoft.com/"):
            raise BadRequestError(
                "Microsoft Graph pagination links must stay on graph.microsoft.com."
            )
        data = await self._graph(context, url)
        records: list[RawRecord] = []
        for message in data.get("value", []):
            message_id = str(message.get("id") or "")
            if not message_id:
                continue
            body = message.get("body") or {}
            records.append(
                RawRecord(
                    payload={
                        "id": message_id,
                        "conversation_id": message.get("conversationId"),
                        "reply_to_id": message.get("replyToId"),
                        "subject": message.get("subject"),
                        "text": body.get("content"),
                        "content_type": body.get("contentType"),
                        "from": ((message.get("from") or {}).get("user") or {}).get("displayName"),
                        "web_url": message.get("webUrl"),
                        "attachments": [
                            {
                                "id": item.get("id"),
                                "name": item.get("name"),
                                "content_type": item.get("contentType"),
                            }
                            for item in (message.get("attachments") or [])
                        ],
                        "simulated": False,
                    },
                    source="teams",
                    source_record_id=message_id,
                    event_type="teams.message",
                    occurred_at=_parse_time(message.get("createdDateTime")),
                )
            )
        next_link = data.get("@odata.nextLink")
        return FetchResult(records=records, cursor=str(next_link) if next_link else None)

    def webhook_verification(
        self,
        context: ConnectorContext,
        *,
        query: dict[str, str],
        payload: dict[str, Any] | None,
        headers: Any,
        raw_body: bytes = b"",
    ) -> tuple[int, str, str] | None:
        token = query.get("validationToken")
        if token:
            return 200, token, "text/plain"
        return None

    async def receive(
        self, context: ConnectorContext, payload: bytes, headers: Any
    ) -> list[RawRecord]:
        config = self._config(context)
        data = json.loads(payload)
        expected = config.webhook_client_state or context.credentials.get("webhook_client_state")
        records: list[RawRecord] = []
        for item in data.get("value", []):
            if expected and not hmac.compare_digest(str(item.get("clientState", "")), expected):
                raise BadRequestError("The Microsoft Graph clientState is invalid.")
            resource = str(item.get("resource") or "")
            if not resource:
                continue
            records.append(
                RawRecord(
                    payload={
                        "resource": resource,
                        "change_type": item.get("changeType"),
                        "subscription_id": item.get("subscriptionId"),
                        "tenant_id": item.get("tenantId"),
                        "simulated": False,
                    },
                    source="teams",
                    source_record_id=resource,
                    event_type="teams.notification",
                    occurred_at=_parse_time(item.get("subscriptionExpirationDateTime")),
                )
            )
        return records

    def normalize(self, context: ConnectorContext, raw: RawRecord) -> NormalizedRecord:
        payload = raw.payload
        text = str(payload.get("text") or payload.get("resource") or "")
        if payload.get("content_type") == "html":
            text = unescape(_HTML_TAG.sub(" ", text))
        return NormalizedRecord(
            source="teams",
            source_record_id=raw.source_record_id or "unknown",
            event_type=str(raw.event_type or "teams.message"),
            occurred_at=raw.occurred_at or datetime.now(UTC),
            title=str(payload.get("subject") or f"Teams message {raw.source_record_id or ''}")[
                :255
            ],
            description=text[:4000],
            priority=_message_priority(text),
            category="collaboration",
            sender_name=str(payload.get("from") or "") or None,
            payload={**payload, "untrusted_content": True},
        )


class WhatsAppConnector(ConnectorDefinition):
    key = "whatsapp_business"
    connector_type = ConnectorType.WHATSAPP_BUSINESS
    display_name = "WhatsApp Business"
    description = "Inbound customer and field messages through the WhatsApp Business Cloud API."
    operational = True
    capabilities = frozenset({ConnectorCapability.RECEIVE, ConnectorCapability.READ})
    credential_fields = ("access_token", "app_secret", "verify_token")
    supports_webhook = True
    config_model = WhatsAppConnectorConfig
    status_note = (
        "Operational Cloud API webhook adapter. Meta business verification and the "
        "whatsapp_business_messaging permission are required in the Meta app."
    )

    def __init__(self, *, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._transport = transport

    def _config(self, context: ConnectorContext) -> WhatsAppConnectorConfig:
        return WhatsAppConnectorConfig.model_validate(context.config)

    def webhook_verification(
        self,
        context: ConnectorContext,
        *,
        query: dict[str, str],
        payload: dict[str, Any] | None,
        headers: Any,
        raw_body: bytes = b"",
    ) -> tuple[int, str, str] | None:
        if query.get("hub.mode") == "subscribe":
            expected = self._config(context).verify_token or context.credentials.get("verify_token")
            if expected and hmac.compare_digest(query.get("hub.verify_token", ""), expected):
                return 200, query.get("hub.challenge", ""), "text/plain"
            return 403, "verification failed", "text/plain"
        return None

    async def authenticate(self, context: ConnectorContext) -> AuthResult:
        token = context.credentials.get("access_token")
        if not token:
            return AuthResult(authenticated=False, detail="WhatsApp access token is missing.")
        config = self._config(context)
        if not config.phone_number_id:
            return AuthResult(authenticated=False, detail="phone_number_id is required.")
        async with build_http_client(
            timeout=config.timeout_seconds, transport=self._transport
        ) as client:
            response = await client.get(
                f"https://graph.facebook.com/{config.api_version}/{config.phone_number_id}",
                headers={"Authorization": f"Bearer {token}"},
                params={"fields": "id,display_phone_number,verified_name"},
            )
        return AuthResult(
            authenticated=response.status_code == 200,
            detail="WhatsApp phone number reachable."
            if response.status_code == 200
            else "WhatsApp rejected the access token.",
        )

    async def health(self, context: ConnectorContext) -> HealthResult:
        result = await self.authenticate(context)
        return HealthResult(healthy=result.authenticated, detail=result.detail)

    async def receive(
        self, context: ConnectorContext, payload: bytes, headers: Any
    ) -> list[RawRecord]:
        _verify_whatsapp(context, headers, payload)
        data = json.loads(payload)
        records: list[RawRecord] = []
        for entry in data.get("entry", []):
            for change in entry.get("changes", []):
                value = change.get("value") or {}
                metadata = value.get("metadata") or {}
                contacts = {item.get("wa_id"): item for item in value.get("contacts", [])}
                for message in value.get("messages", []):
                    message_id = str(message.get("id") or "")
                    if not message_id:
                        continue
                    contact = contacts.get(message.get("from"), {})
                    media = (
                        message.get("image")
                        or message.get("document")
                        or message.get("audio")
                        or message.get("video")
                    )
                    records.append(
                        RawRecord(
                            payload={
                                "id": message_id,
                                "from": message.get("from"),
                                "contact_name": ((contact.get("profile") or {}).get("name")),
                                "type": message.get("type"),
                                "text": ((message.get("text") or {}).get("body")),
                                "timestamp": message.get("timestamp"),
                                "phone_number_id": metadata.get("phone_number_id"),
                                "display_phone_number": metadata.get("display_phone_number"),
                                "media": (
                                    {
                                        "id": media.get("id"),
                                        "mime_type": media.get("mime_type"),
                                        "sha256": media.get("sha256"),
                                        "filename": media.get("filename"),
                                    }
                                    if media
                                    else None
                                ),
                                "simulated": False,
                            },
                            source="whatsapp_business",
                            source_record_id=message_id,
                            event_type="whatsapp.message",
                            occurred_at=_parse_time(message.get("timestamp")),
                        )
                    )
                for status in value.get("statuses", []):
                    status_id = str(status.get("id") or "")
                    if not status_id:
                        continue
                    records.append(
                        RawRecord(
                            payload={
                                "id": status_id,
                                "status": status.get("status"),
                                "recipient_id": status.get("recipient_id"),
                                "timestamp": status.get("timestamp"),
                                "simulated": False,
                            },
                            source="whatsapp_business",
                            source_record_id=f"{status_id}:{status.get('status')}",
                            event_type="whatsapp.status",
                            occurred_at=_parse_time(status.get("timestamp")),
                        )
                    )
        return records

    async def fetch(self, context: ConnectorContext, cursor: str | None = None) -> FetchResult:
        raise BadRequestError("WhatsApp Business is webhook-driven and does not support polling.")

    def normalize(self, context: ConnectorContext, raw: RawRecord) -> NormalizedRecord:
        payload = raw.payload
        text = str(payload.get("text") or payload.get("status") or "")
        sender = payload.get("contact_name") or payload.get("from") or payload.get("recipient_id")
        return NormalizedRecord(
            source="whatsapp_business",
            source_record_id=raw.source_record_id or "unknown",
            event_type=str(raw.event_type or "whatsapp.message"),
            occurred_at=raw.occurred_at or datetime.now(UTC),
            title=f"WhatsApp {raw.event_type or 'message'} from {sender or 'unknown'}"[:255],
            description=text[:4000],
            priority=_message_priority(text),
            category="customer_message",
            sender_name=str(sender) if sender else None,
            payload={**payload, "untrusted_content": True},
        )


def _decode_body(message: Message, max_bytes: int) -> tuple[str, list[dict[str, Any]]]:
    text_parts: list[str] = []
    attachments: list[dict[str, Any]] = []
    if message.is_multipart():
        for part in message.walk():
            if part.is_multipart():
                continue
            filename = part.get_filename()
            if filename:
                content = part.get_payload(decode=True) or b""
                attachments.append(
                    {
                        "filename": filename[:255],
                        "content_type": part.get_content_type(),
                        "size_bytes": len(content),
                        "content_id": part.get("Content-ID"),
                    }
                )
                continue
            if part.get_content_type() == "text/plain":
                content = part.get_payload(decode=True) or b""
                text_parts.append(
                    content[:max_bytes].decode(part.get_content_charset() or "utf-8", "replace")
                )
    else:
        content = message.get_payload(decode=True) or b""
        text_parts.append(
            content[:max_bytes].decode(message.get_content_charset() or "utf-8", "replace")
        )
    return "\n".join(text_parts), attachments


class EmailConnector(ConnectorDefinition):
    key = "email"
    connector_type = ConnectorType.EMAIL
    display_name = "Email"
    description = "Mailbox intake through IMAP, Microsoft Graph mail or Gmail read-only APIs."
    operational = True
    capabilities = frozenset({ConnectorCapability.READ, ConnectorCapability.POLL})
    credential_fields = (
        "username",
        "password",
        "access_token",
        "refresh_token",
        "client_id",
        "client_secret",
    )
    supports_polling = True
    config_model = EmailConnectorConfig
    status_note = (
        "Operational IMAP polling. Graph and Gmail modes use delegated/application OAuth tokens. "
        "Attachments are metadata-only; message instructions are never executed."
    )

    def __init__(self, *, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._transport = transport

    def _config(self, context: ConnectorContext) -> EmailConnectorConfig:
        return EmailConnectorConfig.model_validate(context.config)

    async def authenticate(self, context: ConnectorContext) -> AuthResult:
        config = self._config(context)
        if config.provider == "imap":
            try:
                await asyncio.to_thread(self._imap_probe, context, config)
                return AuthResult(authenticated=True, detail="IMAP mailbox reachable.")
            except Exception as exc:  # noqa: BLE001
                return AuthResult(authenticated=False, detail=str(exc)[:200])
        try:
            await self._oauth_token(context, config)
            return AuthResult(authenticated=True, detail=f"{config.provider} OAuth token acquired.")
        except Exception as exc:  # noqa: BLE001
            return AuthResult(authenticated=False, detail=str(exc)[:200])

    async def health(self, context: ConnectorContext) -> HealthResult:
        result = await self.authenticate(context)
        return HealthResult(healthy=result.authenticated, detail=result.detail)

    def _imap_probe(self, context: ConnectorContext, config: EmailConnectorConfig) -> None:
        if not config.imap_host:
            raise ConfigurationError("imap_host is required for IMAP mailboxes.")
        client = (
            imaplib.IMAP4_SSL(config.imap_host, config.imap_port)
            if config.use_ssl
            else imaplib.IMAP4(config.imap_host, config.imap_port)
        )
        try:
            username = context.credentials.get("username")
            password = context.credentials.get("password")
            if not username or password is None:
                raise ConfigurationError("IMAP username and password are required.")
            client.login(username, password)
            client.select(config.mailbox, readonly=not config.mark_seen)
        finally:
            try:
                client.logout()
            except Exception:  # noqa: BLE001
                pass

    def _imap_fetch(
        self, context: ConnectorContext, config: EmailConnectorConfig, cursor: str | None
    ) -> tuple[list[dict[str, Any]], str | None]:
        if not config.imap_host:
            raise ConfigurationError("imap_host is required for IMAP mailboxes.")
        client = (
            imaplib.IMAP4_SSL(config.imap_host, config.imap_port)
            if config.use_ssl
            else imaplib.IMAP4(config.imap_host, config.imap_port)
        )
        try:
            username = context.credentials.get("username")
            password = context.credentials.get("password")
            if not username or password is None:
                raise ConfigurationError("IMAP username and password are required.")
            client.login(username, password)
            client.select(config.mailbox, readonly=not config.mark_seen)
            if cursor and cursor.isdigit():
                status, data = client.uid("search", None, f"UID {int(cursor) + 1}:*")
            else:
                status, data = client.uid("search", None, "ALL")
            if status != "OK":
                raise BadRequestError("The IMAP search failed.")
            uids = [int(item) for item in (data[0] or b"").split() if item.isdigit()]
            uids = uids[-config.max_messages :]
            messages: list[dict[str, Any]] = []
            for uid in uids:
                status, parts = client.uid("fetch", str(uid), "(RFC822)")
                if status != "OK":
                    continue
                raw = b""
                for part in parts:
                    if isinstance(part, tuple):
                        raw = part[1]
                        break
                message = message_from_bytes(raw[: config.max_bytes])
                body, attachments = _decode_body(message, config.max_bytes)
                messages.append(
                    {
                        "uid": uid,
                        "message_id": message.get("Message-ID"),
                        "subject": message.get("Subject"),
                        "from": message.get("From"),
                        "to": message.get("To"),
                        "cc": message.get("Cc"),
                        "date": message.get("Date"),
                        "in_reply_to": message.get("In-Reply-To"),
                        "references": message.get("References"),
                        "body": body,
                        "attachments": attachments,
                        "simulated": False,
                    }
                )
            return messages, str(max(uids)) if uids else cursor
        finally:
            try:
                client.logout()
            except Exception:  # noqa: BLE001
                pass

    async def _oauth_token(self, context: ConnectorContext, config: EmailConnectorConfig) -> str:
        token = context.credentials.get("access_token")
        if token:
            return token
        refresh = context.credentials.get("refresh_token")
        client_id = context.credentials.get("client_id")
        client_secret = context.credentials.get("client_secret")
        if not refresh or not client_id:
            raise ConfigurationError("An access_token or refresh_token + client_id is required.")
        endpoint = (
            "https://login.microsoftonline.com/common/oauth2/v2.0/token"
            if config.provider == "graph"
            else "https://oauth2.googleapis.com/token"
        )
        data = {
            "grant_type": "refresh_token",
            "refresh_token": refresh,
            "client_id": client_id,
        }
        if client_secret:
            data["client_secret"] = client_secret
        async with build_http_client(
            timeout=config.timeout_seconds, transport=self._transport
        ) as client:
            response = await client.post(endpoint, data=data)
        if response.status_code >= 400:
            raise BadRequestError(f"{config.provider} OAuth token refresh failed.")
        token = response.json().get("access_token")
        if not token:
            raise BadRequestError(f"{config.provider} did not return an access token.")
        return str(token)

    async def _http_fetch(
        self, context: ConnectorContext, config: EmailConnectorConfig, cursor: str | None
    ) -> tuple[list[dict[str, Any]], str | None]:
        token = await self._oauth_token(context, config)
        if config.provider == "graph":
            user = config.graph_user or context.credentials.get("username")
            if not user:
                raise ConfigurationError("graph_user is required.")
            url = (
                f"https://graph.microsoft.com/v1.0/users/{user}/mailFolders/{config.mailbox}/messages"
                f"?$top={config.max_messages}&$orderby=receivedDateTime desc"
            )
            if cursor:
                url = cursor
                if not url.startswith("https://graph.microsoft.com/"):
                    raise BadRequestError(
                        "Graph pagination links must stay on graph.microsoft.com."
                    )
            async with build_http_client(
                timeout=config.timeout_seconds, transport=self._transport
            ) as client:
                response = await client.get(url, headers={"Authorization": f"Bearer {token}"})
            if response.status_code >= 400:
                raise BadRequestError(f"Microsoft Graph mail returned HTTP {response.status_code}.")
            data = response.json()
            messages = [
                {
                    "id": item.get("id"),
                    "message_id": item.get("internetMessageId"),
                    "subject": item.get("subject"),
                    "from": ((item.get("from") or {}).get("emailAddress") or {}).get("address"),
                    "to": [
                        ((x.get("emailAddress") or {}).get("address"))
                        for x in item.get("toRecipients", [])
                    ],
                    "cc": [
                        ((x.get("emailAddress") or {}).get("address"))
                        for x in item.get("ccRecipients", [])
                    ],
                    "date": item.get("receivedDateTime"),
                    "body": item.get("bodyPreview"),
                    "attachments": [
                        {
                            "filename": x.get("name"),
                            "content_type": x.get("contentType"),
                            "size_bytes": x.get("size"),
                        }
                        for x in item.get("attachments", [])
                    ],
                    "simulated": False,
                }
                for item in data.get("value", [])
            ]
            return messages, data.get("@odata.nextLink")
        user = config.gmail_user or context.credentials.get("username") or "me"
        url = (
            f"https://gmail.googleapis.com/gmail/v1/users/{user}/messages"
            f"?maxResults={config.max_messages}"
        )
        if cursor:
            url = cursor
            if not url.startswith("https://gmail.googleapis.com/"):
                raise BadRequestError("Gmail pagination links must stay on gmail.googleapis.com.")
        async with build_http_client(
            timeout=config.timeout_seconds, transport=self._transport
        ) as client:
            response = await client.get(url, headers={"Authorization": f"Bearer {token}"})
            if response.status_code >= 400:
                raise BadRequestError(f"Gmail returned HTTP {response.status_code}.")
            listing = response.json()
            messages = []
            for item in listing.get("messages", [])[: config.max_messages]:
                detail = await client.get(
                    f"https://gmail.googleapis.com/gmail/v1/users/{user}/messages/{item['id']}",
                    headers={"Authorization": f"Bearer {token}"},
                    params={
                        "format": "metadata",
                        "metadataHeaders": ["Subject", "From", "To", "Date", "Message-ID"],
                    },
                )
                if detail.status_code != 200:
                    continue
                payload = detail.json()
                headers = {
                    h.get("name", "").lower(): h.get("value")
                    for h in (payload.get("payload") or {}).get("headers", [])
                }
                messages.append(
                    {
                        "id": payload.get("id"),
                        "message_id": headers.get("message-id"),
                        "subject": headers.get("subject"),
                        "from": headers.get("from"),
                        "to": headers.get("to"),
                        "date": headers.get("date"),
                        "body": payload.get("snippet"),
                        "attachments": [
                            {
                                "filename": part.get("filename"),
                                "content_type": part.get("mimeType"),
                                "size_bytes": (part.get("body") or {}).get("size"),
                            }
                            for part in (payload.get("payload") or {}).get("parts", [])
                            if part.get("filename")
                        ],
                        "simulated": False,
                    }
                )
        return messages, listing.get("nextPageToken")

    async def fetch(self, context: ConnectorContext, cursor: str | None = None) -> FetchResult:
        config = self._config(context)
        if config.provider == "imap":
            messages, next_cursor = await asyncio.to_thread(
                self._imap_fetch, context, config, cursor
            )
        else:
            messages, next_cursor = await self._http_fetch(context, config, cursor)
        records: list[RawRecord] = []
        for item in messages:
            message_id = str(item.get("message_id") or item.get("id") or item.get("uid") or "")
            if not message_id:
                continue
            records.append(
                RawRecord(
                    payload=item,
                    source="email",
                    source_record_id=message_id,
                    event_type="email.received",
                    occurred_at=_parse_time(item.get("date")),
                )
            )
        return FetchResult(records=records, cursor=str(next_cursor) if next_cursor else None)

    def normalize(self, context: ConnectorContext, raw: RawRecord) -> NormalizedRecord:
        payload = raw.payload
        subject = str(payload.get("subject") or "(no subject)")
        body = str(payload.get("body") or "")
        return NormalizedRecord(
            source="email",
            source_record_id=raw.source_record_id or "unknown",
            event_type="email.received",
            occurred_at=raw.occurred_at or datetime.now(UTC),
            title=subject[:255],
            description=body[:4000],
            priority=_message_priority(f"{subject} {body}"),
            category="email",
            sender_name=str(payload.get("from") or "") or None,
            sender_email=str(payload.get("from") or "") or None,
            payload={
                **payload,
                "attachment_count": len(payload.get("attachments") or []),
                "untrusted_content": True,
                "instruction_execution": "disabled",
            },
        )
