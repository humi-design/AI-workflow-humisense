"""CSV upload connector.

CSV is intentionally upload-driven: a tenant uploads a file, the connector
parses each row, and the shared ingestion service handles deduplication,
validation, quarantine and retries.
"""

from __future__ import annotations

import csv
import io
from collections.abc import Mapping
from datetime import datetime

from app.connectors.base import (
    ConnectorCapability,
    ConnectorContext,
    ConnectorDefinition,
    NormalizedRecord,
    RawRecord,
    checksum_payload,
)
from app.connectors.config import CsvConnectorConfig
from app.connectors.util import parse_datetime, parse_priority, text
from app.core.errors import BadRequestError, PayloadTooLargeError
from app.models.enums import ConnectorType


class CsvConnector(ConnectorDefinition):
    key = "csv"
    connector_type = ConnectorType.CSV
    display_name = "CSV upload"
    description = "Upload comma-separated work records with a configurable field mapping."
    operational = True
    capabilities = frozenset({ConnectorCapability.RECEIVE, ConnectorCapability.READ})
    config_model = CsvConnectorConfig
    status_note = "Operational: file upload and row ingestion are tested."

    async def receive(
        self,
        context: ConnectorContext,
        payload: bytes,
        headers: Mapping[str, str],
    ) -> list[RawRecord]:
        config = CsvConnectorConfig.model_validate(context.config)
        if len(payload) > config.max_bytes:
            raise PayloadTooLargeError(
                f"The CSV file exceeds the {config.max_bytes} byte connector limit."
            )
        try:
            content = payload.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise BadRequestError("The CSV file must be UTF-8 encoded.") from exc
        if not content.strip():
            raise BadRequestError("The CSV file is empty.")

        reader = csv.DictReader(io.StringIO(content), delimiter=config.delimiter)
        if not reader.fieldnames:
            raise BadRequestError("The CSV file must include a header row.")
        if len(reader.fieldnames) > 200:
            raise BadRequestError("The CSV file has too many columns.")
        # A missing id column is allowed; a deterministic checksum is used.

        records: list[RawRecord] = []
        for index, row in enumerate(reader, start=1):
            if index > config.max_rows:
                raise BadRequestError(
                    f"The CSV file exceeds the {config.max_rows} row connector limit."
                )
            if not any(value for value in row.values() if value not in (None, "")):
                continue
            record_id = (text(row.get(config.id_field)) or checksum_payload(dict(row)))[:255]
            records.append(
                RawRecord(
                    payload=dict(row),
                    source=config.source,
                    source_record_id=record_id,
                    event_type=config.event_type,
                )
            )
        if not records:
            raise BadRequestError("The CSV file contains no data rows.")
        return records

    async def fetch(self, context: ConnectorContext, cursor: str | None = None):
        raise BadRequestError("CSV connectors are upload-driven; use the CSV upload endpoint.")

    def normalize(self, context: ConnectorContext, raw: RawRecord) -> NormalizedRecord:
        config = CsvConnectorConfig.model_validate(context.config)
        payload = raw.payload
        source_record_id = (
            text(raw.source_record_id) or text(payload.get(config.id_field))
        )[:255]
        if not source_record_id:
            source_record_id = checksum_payload(payload)
        occurred_at: datetime = raw.occurred_at or parse_datetime(
            payload.get(config.occurred_at_field)
        )
        return NormalizedRecord(
            source=text(raw.source) or config.source,
            source_record_id=source_record_id,
            event_type=text(raw.event_type) or config.event_type,
            occurred_at=occurred_at,
            title=text(payload.get(config.title_field)),
            description=text(payload.get(config.description_field)) or None,
            priority=parse_priority(payload.get(config.priority_field)),
            category=text(payload.get(config.category_field)) or None,
            payload=payload,
        )
