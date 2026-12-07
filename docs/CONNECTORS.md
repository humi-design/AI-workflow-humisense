# Connector platform

## Operational status

| Key | Adapter | Status | Evidence |
|---|---|---|---|
| `csv` | CSV upload | Operational | `tests/test_connectors.py` upload, dedupe, quarantine tests |
| `webhook` | Signed webhook | Operational | HMAC, timestamp, replay and tenant-isolation tests |
| `canary` | Canary Labs Views Read API | Adapter implemented; live historian BLOCKED | `app/connectors/canary_connector.py`, `tests/test_canary_connector.py` fixtures |
| `email` | Email/IMAP | Prepared | `PreparedConnector` returns `501` |
| `teams` | Microsoft Teams | Prepared | `PreparedConnector` returns `501` |
| `slack` | Slack | Prepared | `PreparedConnector` returns `501` |
| `whatsapp_business` | WhatsApp Business | Prepared | `PreparedConnector` returns `501` |
| `erp` | ERP | Prepared | `PreparedConnector` returns `501` |
| `crm` | CRM | Prepared | `PreparedConnector` returns `501` |
| `rest` | REST polling | Operational | `app/connectors/rest_connector.py`, `tests/test_05f_completion.py` local-server and SSRF tests |
| `opcua` | OPC-UA | Prepared | `PreparedConnector` returns `501` |
| `mqtt` | MQTT | Prepared | `PreparedConnector` returns `501` |
| `custom` | Custom manufacturing | Prepared | `PreparedConnector` returns `501` |
| `other` | Other | Prepared | `PreparedConnector` returns `501` |

A prepared adapter is not operational. It exposes a configuration surface and
fails closed with `501 Not Implemented`.

## REST adapter

The REST adapter polls JSON endpoints with configurable authentication,
pagination and field mapping:

```json
{
  "base_url": "https://api.example.com",
  "path": "/v1/events",
  "method": "GET",
  "auth_type": "bearer",
  "records_path": "data.items",
  "id_field": "id",
  "title_field": "title",
  "description_field": "description",
  "occurred_at_field": "occurred_at",
  "cursor_param": "cursor",
  "cursor_field": "next_cursor",
  "page_size_param": "limit",
  "page_size": 100,
  "max_pages": 10
}
```

Credentials are stored encrypted (`api_key`, `token`, `username`, `password`)
and are never returned to the browser. Outbound URLs are resolved and checked
before every request and redirect. Loopback, private, link-local, multicast,
reserved and cloud-metadata addresses are rejected unless the server operator
sets `CONNECTOR_ALLOW_PRIVATE_NETWORKS=true`. Keep that setting false on public
hosts; it is intended only for controlled on-premise deployments.

## Canary Labs adapter

The adapter targets the documented Canary Views Read API v2:

- `POST /api/v2/getUserToken` for Windows credentials.
- `POST /api/v2/browseNodes` for authentication/health and tag discovery.
- `POST /api/v2/browseTags` when no explicit tags are configured.
- `POST /api/v2/getTagData` for latest, raw or aggregated values.

Configuration:

```json
{
  "base_url": "https://canary.internal.example:55236",
  "site_id": "plant-a",
  "tags": ["Plant.Line1.Temperature"],
  "path": "",
  "deep": true,
  "search": "",
  "start_time": "now-1h",
  "end_time": "now",
  "aggregate_name": "TimeAverage2",
  "aggregate_interval": "5m",
  "include_quality": true,
  "max_size": 5000,
  "create_work_items": false
}
```

Credentials are submitted separately and encrypted at rest:

```json
{"api_token": "<Canary API token>"}
```

or `{"username": "...", "password": "..."}`. Prefer a scoped API token over a
Windows account. The token is sent as `Authorization: Bearer ...`; user tokens
are sent in the request body and are never logged.

### Network boundary

Do not expose a historian directly to the public internet. The supported
production topology is an outbound edge connector or a customer-controlled
gateway that reaches the historian inside the plant network and forwards only
the required tags to the Humisense API.

### Verification status

Fixture tests cover authentication, tag-data parsing, normalization and
credential redaction. **Real Canary connectivity is BLOCKED**: no historian,
API token or license is available in this environment. Do not mark a customer
deployment verified until a real tag browse and a bounded historical query have
been executed against that customer's Views service.

## Ingestion pipeline

```
receive/authenticate → validate → deduplicate → normalize
→ persist raw source event → optionally create work item
→ record delivery outcome → quarantine on permanent failure
```

- `ConnectorDelivery.delivery_key` is the idempotency key.
- Retries use bounded exponential backoff and stop at `max_attempts`.
- Permanent validation and authentication errors are not retried forever.
- Malformed records are quarantined, never silently dropped.
- Credentials are encrypted with `SensitiveDataCipher`; API responses expose
  only `has_credentials` and `has_webhook_secret`.

## Webhook security

Signed webhooks verify an HMAC over the raw request body, enforce a timestamp
tolerance, deduplicate by delivery key and isolate tenants by the webhook key.
The receiver never trusts tenant headers.

## Adding an adapter

1. Add a Pydantic config model with `extra="forbid"`.
2. Subclass `ConnectorDefinition`; keep all vendor code inside the adapter.
3. Implement `authenticate`, `health`, `fetch`/`receive`, `normalize` and
   `disconnect` as applicable.
4. Register it in `app/connectors/bootstrap.py`.
5. Add fixture tests and a live-verification checklist. Do not set
   `operational = True` until both exist.
