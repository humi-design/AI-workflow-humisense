"""Read-only OPC-UA and MQTT industrial connectors.

OPC-UA uses the maintained ``asyncua`` client. MQTT uses ``paho-mqtt``. Both
adapters are bounded, read-only and fail closed. No write service or method
call is exposed, and wildcard MQTT topics are rejected unless an administrator
explicitly enables them.
"""

from __future__ import annotations

import asyncio
import json
import logging
import ssl
import time
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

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
from app.connectors.config import MqttConnectorConfig, OpcUaConnectorConfig
from app.core.errors import BadRequestError, ConfigurationError
from app.models.enums import ConnectorType, ReadingQuality

logger = logging.getLogger(__name__)

_OPC_SECURITY_POLICIES = {
    "None": "None",
    "Basic128Rsa15": "Basic128Rsa15",
    "Basic256": "Basic256",
    "Basic256Sha256": "Basic256Sha256",
    "Aes128Sha256RsaOaep": "Aes128Sha256RsaOaep",
    "Aes256Sha256RsaPss": "Aes256Sha256RsaPss",
}


def _quality(status_code: Any) -> ReadingQuality:
    try:
        value = int(getattr(status_code, "value", status_code))
    except (TypeError, ValueError):
        return ReadingQuality.BAD
    if value == 0:
        return ReadingQuality.GOOD
    if value & 0x80000000:
        return ReadingQuality.BAD
    if value & 0x40000000:
        return ReadingQuality.UNCERTAIN
    return ReadingQuality.BAD


def _as_datetime(value: Any) -> datetime:
    if isinstance(value, datetime):
        return value.astimezone(UTC) if value.tzinfo else value.replace(tzinfo=UTC)
    return datetime.now(UTC)


class OpcUaConnector(ConnectorDefinition):
    key = "opcua"
    connector_type = ConnectorType.OPCUA
    display_name = "OPC-UA"
    description = "Read-only industrial tag polling from an OPC-UA server."
    operational = True
    capabilities = frozenset({ConnectorCapability.READ, ConnectorCapability.POLL})
    credential_fields = ("username", "password")
    supports_polling = True
    config_model = OpcUaConnectorConfig
    status_note = (
        "Operational read-only asyncua adapter. Certificate paths and endpoint policy are tenant "
        "configuration. PLC writes and method calls are not implemented."
    )

    def __init__(self, *, client_factory: Callable[..., Any] | None = None) -> None:
        self._client_factory = client_factory

    def _config(self, context: ConnectorContext) -> OpcUaConnectorConfig:
        return OpcUaConnectorConfig.model_validate(context.config)

    async def _connect(self, context: ConnectorContext) -> Any:
        config = self._config(context)
        if not config.endpoint:
            raise ConfigurationError("An OPC-UA endpoint is required.")
        if not config.endpoint.startswith(("opc.tcp://", "opc.https://", "https://")):
            raise ConfigurationError("The OPC-UA endpoint must use opc.tcp, opc.https or https.")
        if self._client_factory is not None:
            client = self._client_factory(config.endpoint, timeout=config.timeout_seconds)
        else:
            from asyncua import Client

            client = Client(url=config.endpoint, timeout=config.timeout_seconds)
        if config.security_policy != "None":
            if not config.certificate_path or not config.private_key_path:
                raise ConfigurationError(
                    "OPC-UA certificate_path and private_key_path are required for a secure policy."
                )
            if not hasattr(client, "set_security_string"):
                raise ConfigurationError(
                    "The OPC-UA client does not support security policy configuration."
                )
            client.set_security_string(
                f"{_OPC_SECURITY_POLICIES.get(config.security_policy, 'Basic256Sha256')},"
                f"{config.certificate_path},{config.private_key_path}"
            )
        username = context.credentials.get("username")
        password = context.credentials.get("password")
        if username:
            client.set_user(username)
            if password is not None:
                client.set_password(password)
        await client.connect()
        return client

    async def authenticate(self, context: ConnectorContext) -> AuthResult:
        client = None
        try:
            client = await self._connect(context)
            namespaces = await client.get_namespace_array()
            return AuthResult(
                authenticated=True,
                detail=f"OPC-UA session established ({len(namespaces)} namespaces).",
            )
        except Exception as exc:  # noqa: BLE001
            return AuthResult(authenticated=False, detail=str(exc)[:200])
        finally:
            if client is not None:
                try:
                    await client.disconnect()
                except Exception:  # noqa: BLE001
                    pass

    async def health(self, context: ConnectorContext) -> HealthResult:
        result = await self.authenticate(context)
        return HealthResult(healthy=result.authenticated, detail=result.detail)

    async def discover_nodes(self, context: ConnectorContext, path: str = "Objects") -> list[str]:
        client = await self._connect(context)
        try:
            node = client.get_node("ns=0;i=85") if path == "Objects" else client.get_node(path)
            children = await node.get_children()
            return [
                child.nodeid.to_string() for child in children[: self._config(context).max_nodes]
            ]
        finally:
            await client.disconnect()

    async def fetch(self, context: ConnectorContext, cursor: str | None = None) -> FetchResult:
        config = self._config(context)
        node_ids = list(config.node_ids)
        if not node_ids:
            node_ids = await self.discover_nodes(context)
        if not node_ids:
            raise ConfigurationError("At least one OPC-UA node_id is required.")
        node_ids = node_ids[: config.max_nodes]
        client = await self._connect(context)
        records: list[RawRecord] = []
        try:
            for node_id in node_ids:
                try:
                    data_value = await client.get_node(node_id).read_data_value()
                except Exception as exc:  # noqa: BLE001
                    logger.warning(
                        "opcua_node_read_failed",
                        extra={
                            "event": "opcua_node_read_failed",
                            "node_id": node_id,
                            "error": type(exc).__name__,
                        },
                    )
                    continue
                occurred = _as_datetime(getattr(data_value, "SourceTimestamp", None))
                quality = _quality(getattr(data_value, "StatusCode", None))
                records.append(
                    RawRecord(
                        payload={
                            "node_id": node_id,
                            "value": getattr(data_value, "Value", None).Value
                            if hasattr(getattr(data_value, "Value", None), "Value")
                            else getattr(data_value, "Value", None),
                            "quality": quality.value,
                            "source_timestamp": occurred.isoformat(),
                            "simulated": False,
                        },
                        source="opcua",
                        source_record_id=f"{node_id}:{occurred.isoformat()}",
                        event_type="opcua.reading",
                        occurred_at=occurred,
                    )
                )
        finally:
            try:
                await client.disconnect()
            except Exception:  # noqa: BLE001
                pass
        return FetchResult(records=records, cursor=cursor)

    def normalize(self, context: ConnectorContext, raw: RawRecord) -> NormalizedRecord:
        node_id = str(raw.payload.get("node_id") or "unknown")
        return NormalizedRecord(
            source="opcua",
            source_record_id=raw.source_record_id or f"{node_id}:{datetime.now(UTC).isoformat()}",
            event_type="opcua.reading",
            occurred_at=raw.occurred_at or datetime.now(UTC),
            title=f"OPC-UA {node_id}",
            description=f"Read-only value from {node_id}; quality {raw.payload.get('quality')}.",
            category="industrial_telemetry",
            payload=raw.payload,
        )


class MqttConnector(ConnectorDefinition):
    key = "mqtt"
    connector_type = ConnectorType.MQTT
    display_name = "MQTT"
    description = "Bounded read-only MQTT telemetry collection."
    operational = True
    capabilities = frozenset({ConnectorCapability.READ, ConnectorCapability.POLL})
    credential_fields = ("username", "password")
    supports_polling = True
    config_model = MqttConnectorConfig
    status_note = (
        "Operational paho-mqtt adapter. TLS is enabled by default; wildcard topics are rejected "
        "unless explicitly enabled. No publish operations are exposed."
    )

    def __init__(self, *, client_factory: Callable[..., Any] | None = None) -> None:
        self._client_factory = client_factory

    def _config(self, context: ConnectorContext) -> MqttConnectorConfig:
        return MqttConnectorConfig.model_validate(context.config)

    def _client(self, context: ConnectorContext) -> Any:
        config = self._config(context)
        if not config.broker_url:
            raise ConfigurationError("An MQTT broker_url is required.")
        if config.use_tls and not config.broker_url.startswith("mqtts://"):
            raise ConfigurationError("TLS MQTT requires an mqtts:// broker URL.")
        if not config.topic:
            raise ConfigurationError("An MQTT topic is required.")
        if not config.allow_wildcards and any(char in config.topic for char in ("#", "+")):
            raise BadRequestError("Wildcard MQTT topics require explicit administrator approval.")
        if self._client_factory is not None:
            return self._client_factory(config)
        import paho.mqtt.client as mqtt

        client_id = config.client_id or f"humisense-{uuid.uuid4().hex[:16]}"
        client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=client_id)
        username = context.credentials.get("username")
        password = context.credentials.get("password")
        if username:
            client.username_pw_set(username, password)
        if config.use_tls:
            client.tls_set(ca_certs=config.ca_cert_path, tls_version=ssl.PROTOCOL_TLS_CLIENT)
            client.tls_insecure_set(False)
        return client

    def _collect(self, context: ConnectorContext) -> list[dict[str, Any]]:
        config = self._config(context)
        client = self._client(context)
        messages: list[dict[str, Any]] = []
        errors: list[str] = []

        def on_connect(
            client: Any, userdata: Any, flags: Any, reason_code: Any, properties: Any = None
        ) -> None:
            if int(getattr(reason_code, "value", reason_code)) != 0:
                errors.append("connection_rejected")
                return
            client.subscribe(config.topic, qos=config.qos)

        def on_message(client: Any, userdata: Any, message: Any) -> None:
            if len(messages) >= config.max_messages:
                return
            if len(message.payload) > config.max_payload_bytes:
                errors.append("payload_too_large")
                return
            try:
                payload = json.loads(message.payload.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                errors.append("invalid_json")
                return
            if not isinstance(payload, dict):
                payload = {"value": payload}
            timestamp = payload.get("timestamp") or payload.get("ts") or payload.get("time")
            messages.append(
                {
                    "topic": message.topic,
                    "qos": message.qos,
                    "payload": payload,
                    "timestamp": timestamp,
                    "simulated": False,
                }
            )

        client.on_connect = on_connect
        client.on_message = on_message
        if hasattr(client, "connect"):
            host = config.broker_url.split("://", 1)[-1]
            hostname, _, port = host.partition(":")
            client.connect(hostname, int(port or (8883 if config.use_tls else 1883)), keepalive=30)
        client.loop_start()
        try:
            deadline = time.monotonic() + config.max_seconds
            while time.monotonic() < deadline and len(messages) < config.max_messages:
                time.sleep(0.05)
        finally:
            client.loop_stop()
            try:
                client.disconnect()
            except Exception:  # noqa: BLE001
                pass
        if errors and not messages:
            raise BadRequestError(f"MQTT collection failed: {errors[0]}.")
        return messages

    async def authenticate(self, context: ConnectorContext) -> AuthResult:
        return await asyncio.to_thread(self._authenticate_sync, context)

    def _authenticate_sync(self, context: ConnectorContext) -> AuthResult:
        try:
            config = self._config(context)
            client = self._client(context)
            result: dict[str, Any] = {}

            def on_connect(
                client: Any, userdata: Any, flags: Any, reason_code: Any, properties: Any = None
            ) -> None:
                result["code"] = int(getattr(reason_code, "value", reason_code))

            client.on_connect = on_connect
            host = config.broker_url.split("://", 1)[-1]
            hostname, _, port = host.partition(":")
            client.connect(hostname, int(port or (8883 if config.use_tls else 1883)), keepalive=10)
            client.loop_start()
            deadline = time.monotonic() + config.max_seconds
            while "code" not in result and time.monotonic() < deadline:
                time.sleep(0.05)
            client.loop_stop()
            client.disconnect()
            return AuthResult(
                authenticated=result.get("code") == 0,
                detail="MQTT broker reachable."
                if result.get("code") == 0
                else "MQTT broker rejected the session.",
            )
        except Exception as exc:  # noqa: BLE001
            return AuthResult(authenticated=False, detail=str(exc)[:200])

    async def health(self, context: ConnectorContext) -> HealthResult:
        result = await self.authenticate(context)
        return HealthResult(healthy=result.authenticated, detail=result.detail)

    async def fetch(self, context: ConnectorContext, cursor: str | None = None) -> FetchResult:
        messages = await asyncio.to_thread(self._collect, context)
        records: list[RawRecord] = []
        for message in messages:
            timestamp = message.get("timestamp")
            occurred = _parse_timestamp(timestamp)
            payload = message.get("payload") or {}
            record_id = str(payload.get("id") or payload.get("message_id") or "")
            if not record_id:
                digest = hash(json.dumps(payload, sort_keys=True))
                record_id = f"{message.get('topic')}:{occurred.isoformat()}:{digest}"
            records.append(
                RawRecord(
                    payload=message,
                    source="mqtt",
                    source_record_id=record_id,
                    event_type="mqtt.message",
                    occurred_at=occurred,
                )
            )
        return FetchResult(records=records, cursor=cursor)

    def normalize(self, context: ConnectorContext, raw: RawRecord) -> NormalizedRecord:
        topic = str(raw.payload.get("topic") or "unknown")
        return NormalizedRecord(
            source="mqtt",
            source_record_id=raw.source_record_id or "unknown",
            event_type="mqtt.message",
            occurred_at=raw.occurred_at or datetime.now(UTC),
            title=f"MQTT {topic}",
            description=f"Bounded read-only MQTT message on {topic}.",
            category="industrial_telemetry",
            payload={**raw.payload, "untrusted_content": True},
        )


def _parse_timestamp(value: Any) -> datetime:
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(float(value), tz=UTC)
    if isinstance(value, str) and value.strip():
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
            return parsed.astimezone(UTC) if parsed.tzinfo else parsed.replace(tzinfo=UTC)
        except ValueError:
            pass
    return datetime.now(UTC)
