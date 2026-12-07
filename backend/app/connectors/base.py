"""Provider-independent connector contracts and registry.

A connector definition is a stateless adapter. Organization-specific state is
passed through ``ConnectorContext`` on every call. The same interface is used
by upload-driven connectors, webhook receivers and future polling adapters.
"""

from __future__ import annotations

import hashlib
import json
import logging
from abc import ABC, abstractmethod
from collections.abc import Mapping
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any, ClassVar

from pydantic import BaseModel, Field, ValidationError

from app.core.errors import BadRequestError, NotFoundError, NotImplementedFeatureError
from app.models.enums import ConnectorType, WorkItemPriority

logger = logging.getLogger(__name__)


class ConnectorCapability(StrEnum):
    READ = "read"
    WRITE = "write"
    STREAM = "stream"
    RECEIVE = "receive"
    POLL = "poll"


class ConnectorContext(BaseModel):
    organization_id: str = Field(min_length=1)
    connector_id: str = Field(min_length=1)
    config: dict[str, Any] = Field(default_factory=dict)
    credentials: dict[str, str] = Field(default_factory=dict, repr=False)
    correlation_id: str | None = None
    allow_private_networks: bool = False
    allow_insecure_http: bool = False


class ConnectorInfo(BaseModel):
    key: str
    connector_type: ConnectorType
    display_name: str
    description: str
    operational: bool
    capabilities: list[ConnectorCapability]
    credential_fields: list[str]
    supports_webhook: bool
    supports_polling: bool
    status_note: str


class RawRecord(BaseModel):
    payload: dict[str, Any]
    source: str | None = None
    source_record_id: str | None = None
    event_type: str | None = None
    occurred_at: datetime | None = None


class DeliveryIdentity(BaseModel):
    delivery_key: str
    source: str
    source_record_id: str
    event_type: str
    checksum: str


class NormalizedRecord(BaseModel):
    source: str = Field(min_length=1, max_length=80)
    source_record_id: str = Field(min_length=1, max_length=255)
    event_type: str = Field(min_length=1, max_length=80)
    occurred_at: datetime
    title: str = Field(default="", max_length=255)
    description: str | None = None
    priority: WorkItemPriority = WorkItemPriority.NORMAL
    category: str | None = Field(default=None, max_length=80)
    sender_name: str | None = Field(default=None, max_length=160)
    sender_email: str | None = Field(default=None, max_length=255)
    payload: dict[str, Any] = Field(default_factory=dict)

    @property
    def checksum(self) -> str:
        return checksum_payload(self.payload)


class ValidationResult(BaseModel):
    valid: bool
    errors: list[str] = Field(default_factory=list)


class AuthResult(BaseModel):
    authenticated: bool
    detail: str | None = None


class FetchResult(BaseModel):
    records: list[RawRecord] = Field(default_factory=list)
    cursor: str | None = None


class SyncResult(BaseModel):
    records: list[RawRecord] = Field(default_factory=list)
    cursor: str | None = None
    detail: str | None = None


class HealthResult(BaseModel):
    healthy: bool
    detail: str | None = None


def checksum_payload(payload: Mapping[str, Any]) -> str:
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _safe_validation_details(exc: ValidationError) -> list[dict[str, str]]:
    return [
        {
            "location": ".".join(str(part) for part in error.get("loc", ())),
            "message": error.get("msg", "Invalid value"),
            "type": error.get("type", "value_error"),
        }
        for error in exc.errors()
    ]


class ConnectorDefinition(ABC):
    """Common connector interface.

    Implementations are registered once at startup. They must not keep
    organization-specific state on ``self``.
    """

    key: ClassVar[str]
    connector_type: ClassVar[ConnectorType]
    display_name: ClassVar[str]
    description: ClassVar[str]
    operational: ClassVar[bool] = False
    capabilities: ClassVar[frozenset[ConnectorCapability]] = frozenset()
    credential_fields: ClassVar[tuple[str, ...]] = ()
    supports_webhook: ClassVar[bool] = False
    supports_polling: ClassVar[bool] = False
    config_model: ClassVar[type[BaseModel]]
    status_note: ClassVar[str] = ""

    def info(self) -> ConnectorInfo:
        return ConnectorInfo(
            key=self.key,
            connector_type=self.connector_type,
            display_name=self.display_name,
            description=self.description,
            operational=self.operational,
            capabilities=sorted(self.capabilities),
            credential_fields=list(self.credential_fields),
            supports_webhook=self.supports_webhook,
            supports_polling=self.supports_polling,
            status_note=self.status_note,
        )

    def validate_config(self, config: Mapping[str, Any]) -> dict[str, Any]:
        try:
            parsed = self.config_model.model_validate(dict(config))
        except ValidationError as exc:
            raise BadRequestError(
                "The connector configuration is invalid.",
                details=_safe_validation_details(exc),
            ) from exc
        return parsed.model_dump(mode="json")

    async def connect(self, context: ConnectorContext) -> AuthResult:
        return await self.authenticate(context)

    async def disconnect(self, context: ConnectorContext) -> None:
        return None

    async def authenticate(self, context: ConnectorContext) -> AuthResult:
        return AuthResult(authenticated=True, detail="No external authentication required.")

    async def fetch(self, context: ConnectorContext, cursor: str | None = None) -> FetchResult:
        raise NotImplementedFeatureError(
            f"{self.display_name} polling is not implemented in this release."
        )

    async def receive(
        self,
        context: ConnectorContext,
        payload: bytes,
        headers: Mapping[str, str],
    ) -> list[RawRecord]:
        raise NotImplementedFeatureError(f"{self.display_name} does not expose a webhook receiver.")

    def webhook_verification(
        self,
        context: ConnectorContext,
        *,
        query: Mapping[str, str],
        payload: dict[str, Any] | None,
        headers: Mapping[str, str],
        raw_body: bytes = b"",
    ) -> tuple[int, str, str] | None:
        """Return a provider verification response, or None to ingest records."""
        return None

    @abstractmethod
    def normalize(self, context: ConnectorContext, raw: RawRecord) -> NormalizedRecord:
        """Convert a source record into the common normalized shape."""

    def validate(self, context: ConnectorContext, record: NormalizedRecord) -> ValidationResult:
        errors: list[str] = []
        if not record.source.strip():
            errors.append("source is required")
        if not record.source_record_id.strip():
            errors.append("source_record_id is required")
        if not record.event_type.strip():
            errors.append("event_type is required")
        if not record.title.strip():
            errors.append("title is required")
        if record.occurred_at.tzinfo is not None:
            record.occurred_at = record.occurred_at.astimezone(UTC).replace(tzinfo=None)
        return ValidationResult(valid=not errors, errors=errors)

    async def synchronize(self, context: ConnectorContext, cursor: str | None = None) -> SyncResult:
        if not self.supports_polling:
            raise BadRequestError(
                "This connector is upload or webhook driven and does not support polling."
            )
        result = await self.fetch(context, cursor)
        return SyncResult(records=result.records, cursor=result.cursor)

    async def health(self, context: ConnectorContext) -> HealthResult:
        return HealthResult(healthy=True, detail="Connector interface is available.")

    async def report_error(self, context: ConnectorContext, error: Exception) -> None:
        logger.warning(
            "connector_error",
            extra={
                "event": "connector_error",
                "connector_key": self.key,
                "connector_id": context.connector_id,
                "organization_id": context.organization_id,
                "error_type": type(error).__name__,
            },
        )

    def delivery_identity(self, context: ConnectorContext, raw: RawRecord) -> DeliveryIdentity:
        checksum = checksum_payload(raw.payload)
        source = raw.source or str(context.config.get("source") or self.key)
        event_type = raw.event_type or str(context.config.get("event_type") or "event")
        source_record_id = raw.source_record_id or checksum
        delivery_key = hashlib.sha256(
            f"{source}|{event_type}|{source_record_id}".encode()
        ).hexdigest()
        return DeliveryIdentity(
            delivery_key=delivery_key,
            source=source,
            source_record_id=source_record_id,
            event_type=event_type,
            checksum=checksum,
        )


class ConnectorRegistry:
    def __init__(self) -> None:
        self._definitions: dict[str, ConnectorDefinition] = {}

    def register(self, definition: ConnectorDefinition) -> None:
        if definition.key in self._definitions:
            raise ValueError(f"Connector already registered: {definition.key}")
        self._definitions[definition.key] = definition

    def get(self, key: str) -> ConnectorDefinition | None:
        return self._definitions.get(key)

    def require(self, key: str) -> ConnectorDefinition:
        definition = self.get(key)
        if definition is None:
            raise NotFoundError("The connector type is not supported.")
        return definition

    def for_type(self, connector_type: ConnectorType) -> ConnectorDefinition:
        for definition in self._definitions.values():
            if definition.connector_type == connector_type:
                return definition
        raise NotFoundError("The connector type is not supported.")

    def catalog(self) -> list[ConnectorDefinition]:
        return sorted(self._definitions.values(), key=lambda item: item.display_name)

    def keys(self) -> list[str]:
        return sorted(self._definitions)


def build_context(
    *,
    organization_id: str,
    connector_id: str,
    config: Mapping[str, Any],
    credentials: Mapping[str, str] | None = None,
    correlation_id: str | None = None,
    allow_private_networks: bool = False,
    allow_insecure_http: bool = False,
) -> ConnectorContext:
    return ConnectorContext(
        organization_id=organization_id,
        connector_id=connector_id,
        config=dict(config),
        credentials={key: str(value) for key, value in (credentials or {}).items()},
        correlation_id=correlation_id,
        allow_private_networks=allow_private_networks,
        allow_insecure_http=allow_insecure_http,
    )
