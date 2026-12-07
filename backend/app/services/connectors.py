"""Connector lifecycle service.

This service owns configuration validation, credential encryption, connection
state and audit records. It never returns credential values.
"""

from __future__ import annotations

import secrets
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.connectors.base import ConnectorDefinition, ConnectorRegistry, build_context
from app.connectors.bootstrap import build_connector_registry
from app.core.config import Settings, get_settings
from app.core.errors import BadRequestError, NotFoundError, NotImplementedFeatureError
from app.models.enums import ActorType, ConnectorStatus, ConnectorType
from app.models.integration import Connector
from app.repositories.base import utcnow
from app.repositories.integration import ConnectorRepository
from app.schemas.connectors import ConnectorHealthRead, ConnectorTestRead
from app.schemas.integration import ConnectorCreate, ConnectorRead, ConnectorUpdate
from app.security.credentials import CredentialCipher
from app.services.operations import AuditService


class ConnectorService:
    def __init__(
        self,
        session: AsyncSession,
        *,
        settings: Settings | None = None,
        registry: ConnectorRegistry | None = None,
    ) -> None:
        self.session = session
        self.settings = settings or get_settings()
        self.registry = registry or build_connector_registry()
        self.cipher = CredentialCipher.from_settings(self.settings)
        self.repo = ConnectorRepository(session)
        self.audit = AuditService(session)

    def definition_for(self, connector: Connector) -> ConnectorDefinition:
        key = str((connector.metadata_json or {}).get("connector_key") or "")
        if key:
            definition = self.registry.get(key)
            if definition is not None:
                return definition
        return self.registry.for_type(connector.connector_type)

    def definition_for_type(self, connector_type: ConnectorType) -> ConnectorDefinition:
        return self.registry.for_type(connector_type)

    async def create_connector(
        self,
        *,
        organization_id: str,
        payload: ConnectorCreate,
        actor_user_id: str | None = None,
        request_id: str | None = None,
    ) -> Connector:
        if payload.connector_key:
            definition = self.registry.require(payload.connector_key)
            if definition.connector_type != payload.connector_type:
                raise BadRequestError("The connector key does not match the connector type.")
        else:
            definition = self.definition_for_type(payload.connector_type)
        if definition.key == "canary_simulated" and self.settings.is_production:
            raise BadRequestError("The simulated Canary adapter is disabled in production.")
        config = definition.validate_config(payload.config)
        if definition.key == "canary" and not config.get("tls_verify", True):
            if self.settings.is_production:
                raise BadRequestError("Canary TLS verification cannot be disabled in production.")
        credentials = dict(payload.credentials)
        webhook_secret = payload.webhook_secret
        if definition.key == "webhook":
            if not webhook_secret:
                raise BadRequestError("A webhook signing secret is required.")
        elif webhook_secret is not None:
            raise BadRequestError("Only webhook connectors accept a webhook signing secret.")

        connector = await self.repo.create(
            organization_id=organization_id,
            name=payload.name,
            connector_type=payload.connector_type,
            status=payload.status,
            description=payload.description,
            config=config,
            credentials_ref=payload.credentials_ref,
            credentials_encrypted=self.cipher.encrypt_json(credentials) if credentials else None,
            webhook_key=secrets.token_urlsafe(32) if definition.key == "webhook" else None,
            webhook_secret_encrypted=(
                self.cipher.encrypt_text(webhook_secret) if webhook_secret else None
            ),
            webhook_enabled=(
                payload.webhook_enabled
                if payload.webhook_enabled is not None
                else definition.key == "webhook"
            ),
            is_active=payload.is_active,
            metadata_json={**payload.metadata_json, "connector_key": definition.key},
        )
        await self.audit.record(
            organization_id=organization_id,
            action="connector.created",
            entity_type="connector",
            entity_id=connector.id,
            actor_user_id=actor_user_id,
            actor_type=ActorType.USER if actor_user_id else ActorType.SYSTEM,
            after={
                "name": connector.name,
                "connector_type": connector.connector_type.value,
                "connector_key": definition.key,
            },
            request_id=request_id,
        )
        return connector

    async def update_connector(
        self,
        *,
        organization_id: str,
        connector_id: str,
        payload: ConnectorUpdate,
        actor_user_id: str | None = None,
        request_id: str | None = None,
    ) -> Connector:
        connector = await self.get_connector(
            organization_id=organization_id, connector_id=connector_id
        )
        definition = self.definition_for(connector)
        values: dict[str, Any] = {}
        if payload.name is not None:
            values["name"] = payload.name
        if payload.description is not None:
            values["description"] = payload.description
        if payload.is_active is not None:
            values["is_active"] = payload.is_active
        if payload.metadata_json is not None:
            values["metadata_json"] = {**connector.metadata_json, **payload.metadata_json}
        if payload.config is not None:
            values["config"] = definition.validate_config(payload.config)
        if payload.credentials is not None:
            values["credentials_encrypted"] = (
                self.cipher.encrypt_json(payload.credentials) if payload.credentials else None
            )
        if payload.webhook_secret is not None:
            if definition.key != "webhook":
                raise BadRequestError("Only webhook connectors accept a webhook signing secret.")
            values["webhook_secret_encrypted"] = self.cipher.encrypt_text(payload.webhook_secret)
        if payload.webhook_enabled is not None:
            values["webhook_enabled"] = payload.webhook_enabled
        updated = await self.repo.update(connector, values)
        await self.audit.record(
            organization_id=organization_id,
            action="connector.updated",
            entity_type="connector",
            entity_id=connector.id,
            actor_user_id=actor_user_id,
            actor_type=ActorType.USER if actor_user_id else ActorType.SYSTEM,
            after={"name": updated.name, "is_active": updated.is_active},
            request_id=request_id,
        )
        return updated

    async def list_connectors(
        self, *, organization_id: str, limit: int = 50, offset: int = 0
    ) -> list[Connector]:
        return await self.repo.list(organization_id=organization_id, limit=limit, offset=offset)

    async def get_connector(self, *, organization_id: str, connector_id: str) -> Connector:
        connector = await self.repo.get(organization_id=organization_id, entity_id=connector_id)
        if connector is None:
            raise NotFoundError("The connector was not found.")
        return connector

    async def get_by_webhook_key(self, webhook_key: str) -> Connector:
        connector = await self.repo.get_by_webhook_key(webhook_key=webhook_key)
        if connector is None:
            raise NotFoundError("The webhook endpoint was not found.")
        if not connector.webhook_enabled or not connector.is_active:
            raise NotFoundError("The webhook endpoint was not found.")
        return connector

    def to_read(self, connector: Connector) -> ConnectorRead:
        model = ConnectorRead.model_validate(connector)
        webhook_path = None
        if connector.webhook_key:
            webhook_path = f"{self.settings.api_v1_prefix}/webhooks/{connector.webhook_key}"
        return model.model_copy(update={"webhook_path": webhook_path})

    async def connect(
        self,
        *,
        organization_id: str,
        connector_id: str,
        actor_user_id: str | None = None,
        request_id: str | None = None,
    ) -> Connector:
        connector = await self.get_connector(
            organization_id=organization_id, connector_id=connector_id
        )
        definition = self.definition_for(connector)
        if not definition.operational:
            raise NotImplementedFeatureError(
                f"{definition.display_name} is prepared but not operational yet."
            )
        context = self.build_context(connector)
        result = await definition.connect(context)
        if not result.authenticated:
            connector.status = ConnectorStatus.ERROR
            connector.last_error = result.detail or "Connector authentication failed."
            connector.last_error_at = utcnow()
            await self.session.flush()
            raise BadRequestError(connector.last_error)
        connector.status = ConnectorStatus.ACTIVE
        connector.last_error = None
        connector.last_error_at = None
        connector.last_health_check_at = utcnow()
        connector.consecutive_failures = 0
        await self.session.flush()
        await self.session.refresh(connector)
        await self.audit.record(
            organization_id=organization_id,
            action="connector.connected",
            entity_type="connector",
            entity_id=connector.id,
            actor_user_id=actor_user_id,
            actor_type=ActorType.USER if actor_user_id else ActorType.SYSTEM,
            after={"status": connector.status.value},
            request_id=request_id,
        )
        return connector

    async def disconnect(
        self,
        *,
        organization_id: str,
        connector_id: str,
        actor_user_id: str | None = None,
        request_id: str | None = None,
    ) -> Connector:
        connector = await self.get_connector(
            organization_id=organization_id, connector_id=connector_id
        )
        await self.definition_for(connector).disconnect(self.build_context(connector))
        connector.status = ConnectorStatus.INACTIVE
        await self.session.flush()
        await self.session.refresh(connector)
        await self.audit.record(
            organization_id=organization_id,
            action="connector.disconnected",
            entity_type="connector",
            entity_id=connector.id,
            actor_user_id=actor_user_id,
            actor_type=ActorType.USER if actor_user_id else ActorType.SYSTEM,
            after={"status": connector.status.value},
            request_id=request_id,
        )
        return connector

    async def test_connection(
        self, *, organization_id: str, connector_id: str
    ) -> ConnectorTestRead:
        connector = await self.get_connector(
            organization_id=organization_id, connector_id=connector_id
        )
        definition = self.definition_for(connector)
        if not definition.operational:
            raise NotImplementedFeatureError(
                f"{definition.display_name} is prepared but not operational yet."
            )
        context = self.build_context(connector)
        auth = await definition.authenticate(context)
        health = await definition.health(context)
        connector.last_health_check_at = utcnow()
        await self.session.flush()
        return ConnectorTestRead(
            authenticated=auth.authenticated,
            healthy=health.healthy,
            detail=auth.detail or health.detail,
        )

    async def rotate_webhook_secret(
        self,
        *,
        organization_id: str,
        connector_id: str,
        webhook_secret: str,
        actor_user_id: str | None = None,
        request_id: str | None = None,
    ) -> Connector:
        connector = await self.get_connector(
            organization_id=organization_id, connector_id=connector_id
        )
        if self.definition_for(connector).key != "webhook":
            raise BadRequestError("Only webhook connectors have a signing secret.")
        connector.webhook_secret_encrypted = self.cipher.encrypt_text(webhook_secret)
        await self.session.flush()
        await self.session.refresh(connector)
        await self.audit.record(
            organization_id=organization_id,
            action="connector.webhook_secret_rotated",
            entity_type="connector",
            entity_id=connector.id,
            actor_user_id=actor_user_id,
            actor_type=ActorType.USER if actor_user_id else ActorType.SYSTEM,
            request_id=request_id,
        )
        return connector

    def build_context(self, connector: Connector, *, correlation_id: str | None = None):
        credentials: dict[str, str] = {}
        if connector.credentials_encrypted:
            credentials.update(self.cipher.decrypt_json(connector.credentials_encrypted))
        if connector.webhook_secret_encrypted:
            credentials["webhook_secret"] = self.cipher.decrypt_text(
                connector.webhook_secret_encrypted
            )
        return build_context(
            organization_id=connector.organization_id,
            connector_id=connector.id,
            config=connector.config,
            credentials=credentials,
            correlation_id=correlation_id,
            allow_private_networks=self.settings.connector_allow_private_networks,
            allow_insecure_http=self.settings.connector_allow_insecure_http,
        )

    async def health(self, *, organization_id: str, connector_id: str) -> ConnectorHealthRead:
        from app.services.ingestion import ConnectorIngestionService

        connector = await self.get_connector(
            organization_id=organization_id, connector_id=connector_id
        )
        return await ConnectorIngestionService(
            self.session, settings=self.settings, registry=self.registry
        ).health(connector=connector)

    async def record_connector_error(self, *, connector: Connector, message: str) -> None:
        connector.status = ConnectorStatus.ERROR
        connector.last_error = message[:2000]
        connector.last_error_at = utcnow()
        connector.consecutive_failures += 1
        await self.session.flush()
