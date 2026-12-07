"""Configurable ERP, CRM and custom-manufacturing REST adapters.

These adapters intentionally do not invent vendor endpoints. A tenant supplies
the documented base URL, read path, authentication and field mapping. Vendor
profiles are configuration presets, not hard-coded API assumptions.
"""

from __future__ import annotations

from typing import Any

from app.connectors.base import ConnectorCapability, ConnectorContext, FetchResult
from app.connectors.config import (
    CrmConnectorConfig,
    CustomConnectorConfig,
    ErpConnectorConfig,
)
from app.connectors.rest_connector import RestConnector
from app.models.enums import ConnectorType


class _EnterpriseRestConnector(RestConnector):
    default_path = ""

    async def fetch(self, context: ConnectorContext, cursor: str | None = None) -> FetchResult:
        config = self._config(context)
        if not config.path:
            path = self.default_path.format(entity=getattr(config, "entity", "records"))
            config = config.model_copy(update={"path": path})
            context = context.model_copy(update={"config": config.model_dump(mode="json")})
        return await super().fetch(context, cursor)


class ErpConnector(_EnterpriseRestConnector):
    key = "erp"
    connector_type = ConnectorType.ERP
    display_name = "ERP"
    description = "Work orders, assets and maintenance records from a documented ERP API."
    operational = True
    capabilities = frozenset({ConnectorCapability.READ, ConnectorCapability.POLL})
    credential_fields = ("api_key", "token", "username", "password", "client_id", "client_secret")
    supports_polling = True
    config_model = ErpConnectorConfig
    default_path = "/api/{entity}"
    status_note = (
        "Operational configurable REST framework. Supply the ERP vendor's "
        "documented read endpoint, "
        "authentication and field mapping. No vendor endpoints are assumed."
    )


class CrmConnector(_EnterpriseRestConnector):
    key = "crm"
    connector_type = ConnectorType.CRM
    display_name = "CRM"
    description = (
        "Contacts, accounts, opportunities, activities and notes from a documented CRM API."
    )
    operational = True
    capabilities = frozenset({ConnectorCapability.READ, ConnectorCapability.POLL})
    credential_fields = ("api_key", "token", "username", "password", "client_id", "client_secret")
    supports_polling = True
    config_model = CrmConnectorConfig
    default_path = "/api/{entity}"
    status_note = (
        "Operational configurable REST framework. Supply the CRM vendor's "
        "documented read endpoint, "
        "authentication and field mapping. No vendor endpoints are assumed."
    )


class CustomManufacturingConnector(_EnterpriseRestConnector):
    key = "custom"
    connector_type = ConnectorType.CUSTOM
    display_name = "Custom manufacturing application"
    description = "Tenant-specific manufacturing REST API with field and asset mapping."
    operational = True
    capabilities = frozenset(
        {ConnectorCapability.READ, ConnectorCapability.POLL, ConnectorCapability.RECEIVE}
    )
    credential_fields = ("api_key", "token", "username", "password")
    supports_polling = True
    supports_webhook = True
    config_model = CustomConnectorConfig
    status_note = (
        "Operational configurable REST adapter. No arbitrary database connection or code execution "
        "is exposed; webhook ingestion uses the signed generic receiver."
    )

    async def receive(self, context: ConnectorContext, payload: bytes, headers: Any):
        import json

        from app.connectors.base import RawRecord
        from app.core.errors import BadRequestError

        data = json.loads(payload)
        items = (
            data if isinstance(data, list) else data.get("records") or data.get("items") or [data]
        )
        records = []
        for index, item in enumerate(items):
            if not isinstance(item, dict):
                item = {"value": item}
            record_id = item.get("id") or item.get("key") or f"webhook-{index}"
            records.append(
                RawRecord(
                    payload={**item, "simulated": False},
                    source="custom",
                    source_record_id=str(record_id),
                    event_type="custom.record",
                )
            )
        if not records:
            raise BadRequestError("The custom webhook did not contain any records.")
        return records
