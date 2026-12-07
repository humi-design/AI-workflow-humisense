import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowRight,
  Check,
  CircleAlert,
  KeyRound,
  PlugZap,
  Plus,
  RefreshCw,
  ShieldCheck,
  TestTube2,
} from "lucide-react";
import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";

import { Dialog } from "@/components/shell/dialog";
import { PageHeader } from "@/components/shell/page-header";
import { Panel, SectionHeading, StatusLabel } from "@/components/shell/presentation";
import { EmptyState, ErrorState, LoadingState } from "@/components/shell/states";
import { StatusIndicator } from "@/components/shell/status-indicator";
import { Button } from "@/components/ui/button";
import {
  connectConnector,
  createConnector,
  fetchConnectorCatalog,
  fetchConnectors,
  testConnector,
  type ApiConnector,
  type ConnectorCatalogItem,
} from "@/lib/api/connectors";
import { getAccessToken } from "@/lib/api/session";
import { formatRelative } from "@/lib/format";
import { cn } from "@/lib/utils";

type FieldKind = "text" | "password" | "number" | "select";

interface FieldSpec {
  key: string;
  label: string;
  kind?: FieldKind;
  required?: boolean;
  placeholder?: string;
  options?: Array<{ value: string; label: string }>;
  help?: string;
}

const CONFIG_FIELDS: Record<string, FieldSpec[]> = {
  csv: [
    { key: "source", label: "Source key", required: true, placeholder: "csv" },
    { key: "event_type", label: "Event type", required: true, placeholder: "csv.row" },
    { key: "id_field", label: "ID column", placeholder: "id" },
    { key: "title_field", label: "Title column", placeholder: "title" },
    { key: "description_field", label: "Description column", placeholder: "description" },
    { key: "occurred_at_field", label: "Occurred-at column", placeholder: "occurred_at" },
  ],
  webhook: [
    { key: "source", label: "Source key", required: true, placeholder: "webhook" },
    { key: "event_type", label: "Event type", required: true, placeholder: "webhook.event" },
    { key: "signature_header", label: "Signature header", placeholder: "X-Humisense-Signature" },
    { key: "timestamp_header", label: "Timestamp header", placeholder: "X-Humisense-Timestamp" },
    { key: "tolerance_seconds", label: "Replay tolerance (seconds)", kind: "number", placeholder: "300" },
  ],
  rest: [
    { key: "base_url", label: "Base URL", required: true, placeholder: "https://api.example.com" },
    { key: "path", label: "Path", placeholder: "/v1/events" },
    {
      key: "method",
      label: "Method",
      kind: "select",
      options: [
        { value: "GET", label: "GET" },
        { value: "POST", label: "POST" },
      ],
    },
    {
      key: "auth_type",
      label: "Authentication",
      kind: "select",
      options: [
        { value: "none", label: "None" },
        { value: "api_key", label: "API key header" },
        { value: "bearer", label: "Bearer token" },
        { value: "basic", label: "Basic auth" },
      ],
    },
    { key: "api_key_header", label: "API key header", placeholder: "X-API-Key" },
    { key: "records_path", label: "Records path", placeholder: "data.items" },
    { key: "id_field", label: "ID field", placeholder: "id" },
    { key: "title_field", label: "Title field", placeholder: "title" },
    { key: "event_type", label: "Event type", placeholder: "rest.record" },
    { key: "cursor_param", label: "Cursor query parameter", placeholder: "cursor" },
    { key: "cursor_field", label: "Cursor response field", placeholder: "next_cursor" },
    { key: "page_size", label: "Page size", kind: "number", placeholder: "100" },
    { key: "max_pages", label: "Maximum pages", kind: "number", placeholder: "1" },
  ],
  canary: [
    { key: "base_url", label: "Canary base URL", placeholder: "https://canary.example.com" },
    { key: "site_id", label: "Site ID", placeholder: "customer-site" },
    { key: "tags", label: "Tag names (comma separated)", placeholder: "Machine.Temperature, Machine.Pressure" },
    { key: "path", label: "Views path", placeholder: "" },
  ],
  email: [
    { key: "imap_host", label: "IMAP host", placeholder: "imap.example.com" },
    { key: "imap_port", label: "IMAP port", kind: "number", placeholder: "993" },
    { key: "mailbox", label: "Mailbox", placeholder: "INBOX" },
  ],
  mqtt: [
    { key: "broker_url", label: "Broker URL", placeholder: "mqtts://broker.example.com:8883" },
    { key: "topic", label: "Topic", placeholder: "plant/+/telemetry" },
    { key: "client_id", label: "Client ID", placeholder: "humisense-client" },
  ],
  opcua: [
    { key: "endpoint", label: "OPC-UA endpoint", placeholder: "opc.tcp://historian:4840" },
    { key: "security_policy", label: "Security policy", placeholder: "Basic256Sha256" },
  ],
};

function configForType(item: ConnectorCatalogItem): FieldSpec[] {
  return (
    CONFIG_FIELDS[item.key] ?? [
      { key: "base_url", label: "Endpoint URL", placeholder: "https://api.example.com" },
      { key: "description", label: "Integration notes", placeholder: "Vendor API contract" },
    ]
  );
}

function connectorForType(connectors: ApiConnector[], item: ConnectorCatalogItem) {
  return connectors.find(
    (connector) =>
      connector.connector_type === item.connector_type &&
      (connector.metadata_json.connector_key === item.key ||
        connector.connector_type === item.connector_type),
  );
}

function catalogueStatus(item: ConnectorCatalogItem, connector?: ApiConnector) {
  if (!connector) return item.operational ? "not_configured" : "configuration_required";
  if (connector.status === "error" || connector.last_error) return "degraded";
  if (!connector.is_active) return "disabled";
  return connector.status;
}

function Field({
  spec,
  value,
  onChange,
}: {
  spec: FieldSpec;
  value: string;
  onChange: (value: string) => void;
}) {
  return (
    <label className="block">
      <span className="eyebrow text-muted-foreground">
        {spec.label}
        {spec.required ? " *" : ""}
      </span>
      {spec.kind === "select" ? (
        <select
          value={value}
          onChange={(event) => onChange(event.target.value)}
          className="mt-2 h-10 w-full border bg-background px-3 text-sm outline-none focus:border-primary"
        >
          {spec.options?.map((option) => (
            <option key={option.value} value={option.value}>
              {option.label}
            </option>
          ))}
        </select>
      ) : (
        <input
          type={spec.kind === "password" ? "password" : spec.kind === "number" ? "number" : "text"}
          value={value}
          required={spec.required}
          placeholder={spec.placeholder}
          onChange={(event) => onChange(event.target.value)}
          className="mt-2 h-10 w-full border bg-background px-3 text-sm outline-none focus:border-primary"
        />
      )}
      {spec.help ? <span className="mt-1 block text-[11px] text-muted-foreground">{spec.help}</span> : null}
    </label>
  );
}

function ConnectorWizard({
  catalog,
  open,
  onClose,
}: {
  catalog: ConnectorCatalogItem[];
  open: boolean;
  onClose: () => void;
}) {
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const [step, setStep] = useState(1);
  const [selected, setSelected] = useState<ConnectorCatalogItem | null>(null);
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [config, setConfig] = useState<Record<string, string>>({});
  const [credentials, setCredentials] = useState<Record<string, string>>({});
  const [secret, setSecret] = useState("");
  const [activate, setActivate] = useState(true);
  const [created, setCreated] = useState<ApiConnector | null>(null);
  const [testResult, setTestResult] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const reset = () => {
    setStep(1);
    setSelected(null);
    setName("");
    setDescription("");
    setConfig({});
    setCredentials({});
    setSecret("");
    setActivate(true);
    setCreated(null);
    setTestResult(null);
    setError(null);
  };

  const close = () => {
    reset();
    onClose();
  };

  const createMutation = useMutation({
    mutationFn: async () => {
      if (!selected) throw new Error("Select a connector type.");
      const payloadConfig: Record<string, unknown> = {};
      for (const [key, value] of Object.entries(config)) {
        if (value === "") continue;
        const spec = configForType(selected).find((item) => item.key === key);
        payloadConfig[key] =
          spec?.kind === "number" ? Number(value) : key === "tags" ? value.split(",").map((item) => item.trim()).filter(Boolean) : value;
      }
      const connector = await createConnector({
        name: name || selected.display_name,
        connector_type: selected.connector_type,
        description: description || undefined,
        config: payloadConfig,
        credentials,
        webhook_secret: selected.key === "webhook" ? secret : undefined,
      });
      if (activate && selected.operational) {
        await connectConnector(connector.id);
      }
      if (selected.operational) {
        try {
          const test = await testConnector(connector.id);
          setTestResult(test.detail ?? (test.healthy ? "Connection test passed." : "Connection test failed."));
        } catch (testError) {
          setTestResult(testError instanceof Error ? testError.message : "Connection test failed.");
        }
      }
      return connector;
    },
    onSuccess: (connector) => {
      setCreated(connector);
      setStep(6);
      void queryClient.invalidateQueries({ queryKey: ["connectors"] });
    },
    onError: (mutationError) => {
      setError(mutationError instanceof Error ? mutationError.message : "The connector could not be created.");
    },
  });

  const fields = selected ? configForType(selected) : [];

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        if (!next) close();
      }}
      title="Add connector"
      description="Configure a source. Credentials are encrypted on the backend and are never returned to the browser."
      size="lg"
      footer={
        step === 6 ? (
          <>
            <Button variant="outline" onClick={close}>
              Close
            </Button>
            {created ? (
              <Button onClick={() => navigate(`/connectors/${created.id}`)}>
                Open connector
                <ArrowRight aria-hidden="true" />
              </Button>
            ) : null}
          </>
        ) : (
          <>
            <Button variant="outline" onClick={() => setStep((current) => Math.max(1, current - 1))} disabled={step === 1}>
              Back
            </Button>
            {step < 5 ? (
              <Button
                onClick={() => setStep((current) => current + 1)}
                disabled={step === 1 && !selected}
              >
                Continue
                <ArrowRight aria-hidden="true" />
              </Button>
            ) : (
              <Button onClick={() => createMutation.mutate()} disabled={createMutation.isPending || !selected}>
                {createMutation.isPending ? "Saving…" : "Save and activate"}
              </Button>
            )}
          </>
        )
      }
    >
      <ol className="mb-6 grid grid-cols-3 gap-2 text-[10px] uppercase tracking-[0.1em] text-muted-foreground sm:grid-cols-6">
        {["Type", "Connection", "Credentials", "Scopes", "Review", "Done"].map((label, index) => (
          <li key={label} className={cn("border px-2 py-2", step === index + 1 && "border-primary text-foreground")}>
            {index + 1}. {label}
          </li>
        ))}
      </ol>

      {error ? <ErrorState title="Connector not saved" description={error} className="mb-5" /> : null}

      {step === 1 ? (
        <div className="grid gap-3 sm:grid-cols-2">
          {catalog.map((item) => (
            <button
              key={item.key}
              type="button"
              onClick={() => {
                setSelected(item);
                setName(item.display_name);
                setConfig(
                  Object.fromEntries(
                    configForType(item).map((field) => [
                      field.key,
                      field.kind === "select" ? field.options?.[0]?.value ?? "" : "",
                    ]),
                  ),
                );
              }}
              className={cn(
                "border p-4 text-left transition-colors hover:bg-muted/40",
                selected?.key === item.key && "border-primary bg-primary/5",
              )}
            >
              <div className="flex items-center justify-between gap-2">
                <span className="text-sm font-medium">{item.display_name}</span>
                <StatusLabel status={item.operational ? "available" : "configuration_required"} />
              </div>
              <p className="mt-2 text-xs leading-5 text-muted-foreground">{item.description}</p>
              <p className="mt-2 font-mono text-[9px] uppercase tracking-[0.1em] text-muted-foreground">
                {item.supports_polling ? "Polling" : ""} {item.supports_webhook ? "Webhook" : ""}
              </p>
            </button>
          ))}
        </div>
      ) : null}

      {step === 2 && selected ? (
        <div className="space-y-4">
          <label className="block">
            <span className="eyebrow text-muted-foreground">Connector name *</span>
            <input
              value={name}
              onChange={(event) => setName(event.target.value)}
              className="mt-2 h-10 w-full border bg-background px-3 text-sm outline-none focus:border-primary"
            />
          </label>
          <label className="block">
            <span className="eyebrow text-muted-foreground">Description</span>
            <textarea
              value={description}
              onChange={(event) => setDescription(event.target.value)}
              rows={2}
              className="mt-2 w-full border bg-background px-3 py-2 text-sm outline-none focus:border-primary"
            />
          </label>
          {fields.map((field) => (
            <Field
              key={field.key}
              spec={field}
              value={config[field.key] ?? ""}
              onChange={(value) => setConfig((current) => ({ ...current, [field.key]: value }))}
            />
          ))}
        </div>
      ) : null}

      {step === 3 && selected ? (
        <div className="space-y-4">
          <div className="border border-primary/20 bg-primary/5 px-4 py-3 text-xs leading-5 text-muted-foreground">
            <ShieldCheck className="mr-2 inline size-3.5 text-primary" aria-hidden="true" />
            Credentials are encrypted with the server-side connector key. They are never returned by the API.
          </div>
          {selected.credential_fields.length === 0 && selected.key !== "webhook" ? (
            <p className="text-sm text-muted-foreground">This connector does not require stored credentials.</p>
          ) : null}
          {selected.credential_fields.map((field) => (
            <Field
              key={field}
              spec={{ key: field, label: field.replaceAll("_", " "), kind: "password" }}
              value={credentials[field] ?? ""}
              onChange={(value) => setCredentials((current) => ({ ...current, [field]: value }))}
            />
          ))}
          {selected.key === "webhook" ? (
            <Field
              spec={{ key: "webhook_secret", label: "Webhook signing secret", kind: "password", required: true }}
              value={secret}
              onChange={setSecret}
            />
          ) : null}
          <p className="text-[11px] leading-5 text-muted-foreground">
            Leave credentials blank to configure them later. You can rotate them from the connector detail page.
          </p>
        </div>
      ) : null}

      {step === 4 && selected ? (
        <div className="space-y-4">
          <div className="grid gap-4 sm:grid-cols-2">
            <label className="flex items-start gap-3 border p-4">
              <input type="checkbox" checked={activate} onChange={(event) => setActivate(event.target.checked)} className="mt-1" />
              <span>
                <span className="block text-sm font-medium">Activate after saving</span>
                <span className="mt-1 block text-xs text-muted-foreground">
                  Runs a connection test when the adapter is operational.
                </span>
              </span>
            </label>
            <div className="border p-4">
              <p className="text-sm font-medium">Sync policy</p>
              <p className="mt-1 text-xs leading-5 text-muted-foreground">
                {selected.supports_polling
                  ? "Manual sync is available. Scheduled sync will use the cron-compatible task runner."
                  : "This connector is upload or webhook driven; no polling schedule is needed."}
              </p>
            </div>
          </div>
          <div className="border bg-muted/20 p-4">
            <p className="text-sm font-medium">Capabilities</p>
            <p className="mt-2 font-mono text-[10px] uppercase tracking-[0.1em] text-muted-foreground">
              {selected.capabilities.join(" · ")}
            </p>
            <p className="mt-3 text-xs leading-5 text-muted-foreground">{selected.status_note}</p>
          </div>
        </div>
      ) : null}

      {step === 5 && selected ? (
        <div className="space-y-4">
          <div className="border p-4">
            <SectionHeading title={name || selected.display_name} description={selected.description} />
            <dl className="mt-4 grid gap-3 text-sm sm:grid-cols-2">
              <div>
                <dt className="eyebrow text-muted-foreground">Type</dt>
                <dd className="mt-1">{selected.display_name}</dd>
              </div>
              <div>
                <dt className="eyebrow text-muted-foreground">Credentials</dt>
                <dd className="mt-1">{Object.keys(credentials).length > 0 || secret ? "Will be encrypted" : "None"}</dd>
              </div>
            </dl>
          </div>
          {testResult ? (
            <div className="border border-success/25 bg-success/5 px-4 py-3 text-sm">
              <TestTube2 className="mr-2 inline size-3.5 text-success" aria-hidden="true" />
              {testResult}
            </div>
          ) : null}
          <p className="text-xs leading-5 text-muted-foreground">
            Saving stores the configuration and encrypted credentials. A connection test never claims live connectivity unless the adapter actually reaches the source.
          </p>
        </div>
      ) : null}

      {step === 6 && created ? (
        <div className="space-y-4">
          <div className="flex items-start gap-3 border border-success/25 bg-success/5 px-4 py-4">
            <Check className="mt-0.5 size-5 text-success" aria-hidden="true" />
            <div>
              <p className="text-sm font-medium">{created.name} saved</p>
              <p className="mt-1 text-xs text-muted-foreground">
                Status: {created.status}. {testResult ?? "No connection test was run."}
              </p>
            </div>
          </div>
          {created.webhook_path ? (
            <div className="border p-4">
              <p className="eyebrow text-muted-foreground">Webhook path</p>
              <code className="mt-2 block break-all bg-muted/40 p-2 text-xs">{created.webhook_path}</code>
            </div>
          ) : null}
        </div>
      ) : null}
    </Dialog>
  );
}

export function ConnectorsPage() {
  const token = getAccessToken();
  const [wizardOpen, setWizardOpen] = useState(false);
  const catalogQuery = useQuery({
    queryKey: ["connector-catalog"],
    queryFn: fetchConnectorCatalog,
    enabled: Boolean(token),
  });
  const connectorsQuery = useQuery({
    queryKey: ["connectors", token],
    queryFn: fetchConnectors,
    enabled: Boolean(token),
    retry: false,
  });
  const connectors = connectorsQuery.data ?? [];
  const catalog = catalogQuery.data ?? [];
  const configured = connectors.length;
  const healthy = connectors.filter((connector) => connector.status === "active" && !connector.last_error).length;
  const errors = connectors.filter((connector) => connector.status === "error" || connector.last_error).length;
  const cards = catalog.map((item) => ({
    item,
    connector: connectorForType(connectors, item),
  }));

  if (!token) {
    return <EmptyState title="Sign in required" description="Connector management is tenant scoped." />;
  }

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="System / Integrations"
        title="Connectors"
        description="Connect the systems that feed Humisense. A configured card is not the same as a verified live connection."
        meta={
          <>
            <StatusIndicator tone={errors > 0 ? "critical" : "ok"} label={errors > 0 ? `${errors} need attention` : "No connector errors"} />
            <span className="font-mono text-[10px] uppercase tracking-[0.1em] text-muted-foreground">
              {configured} configured · {healthy} healthy
            </span>
          </>
        }
        actions={
          <Button onClick={() => setWizardOpen(true)}>
            <Plus aria-hidden="true" />
            Add connector
          </Button>
        }
      />

      {catalogQuery.isError ? <ErrorState title="Connector catalogue unavailable" description="The backend catalogue could not be loaded." onRetry={() => void catalogQuery.refetch()} /> : null}
      {connectorsQuery.isError ? <ErrorState title="Connectors unavailable" description={connectorsQuery.error instanceof Error ? connectorsQuery.error.message : undefined} onRetry={() => void connectorsQuery.refetch()} /> : null}
      {catalogQuery.isLoading || connectorsQuery.isLoading ? <LoadingState rows={4} /> : null}

      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
        {cards.map(({ item, connector }) => {
          const status = catalogueStatus(item, connector);
          return (
            <Panel key={item.key} className="flex h-full flex-col">
              <div className="flex items-start justify-between gap-3 border-b px-4 py-4">
                <div>
                  <p className="text-sm font-semibold">{item.display_name}</p>
                  <p className="mt-1 font-mono text-[9px] uppercase tracking-[0.12em] text-muted-foreground">
                    {item.connector_type.replaceAll("_", " ")} · {item.operational ? "operational" : "prepared"}
                  </p>
                </div>
                <StatusLabel status={status} />
              </div>
              <div className="flex flex-1 flex-col p-4">
                <p className="text-xs leading-5 text-muted-foreground">{item.description}</p>
                <div className="mt-4 space-y-2 text-[11px] text-muted-foreground">
                  <p>
                    <span className="font-mono uppercase tracking-[0.1em]">Capabilities:</span>{" "}
                    {item.capabilities.join(", ") || "none"}
                  </p>
                  <p>
                    <span className="font-mono uppercase tracking-[0.1em]">Last sync:</span>{" "}
                    {connector?.last_synced_at ? formatRelative(connector.last_synced_at) : "Never"}
                  </p>
                  <p>
                    <span className="font-mono uppercase tracking-[0.1em]">Credentials:</span>{" "}
                    {connector?.has_credentials || connector?.has_webhook_secret ? "Configured" : "Not configured"}
                  </p>
                  {connector?.last_error ? <p className="text-destructive">{connector.last_error}</p> : null}
                </div>
                <div className="mt-auto flex flex-wrap gap-2 pt-5">
                  {connector ? (
                    <>
                      <Button asChild size="sm" variant="outline">
                        <Link to={`/connectors/${connector.id}`}>Open</Link>
                      </Button>
                      <Button asChild size="sm" variant="ghost">
                        <Link to={`/connectors/${connector.id}?tab=history`}>History</Link>
                      </Button>
                    </>
                  ) : (
                    <Button size="sm" variant="outline" onClick={() => setWizardOpen(true)}>
                      <PlugZap aria-hidden="true" />
                      Configure
                    </Button>
                  )}
                </div>
              </div>
            </Panel>
          );
        })}
      </div>

      <Panel>
        <div className="border-b px-4 py-4">
          <SectionHeading
            title="Connector safety"
            description="Credentials stay encrypted; webhooks require a signature and replay window; REST endpoints reject private and metadata destinations by default."
            action={<KeyRound className="size-4 text-muted-foreground" aria-hidden="true" />}
          />
        </div>
        <div className="grid gap-4 p-4 text-xs leading-5 text-muted-foreground sm:grid-cols-3">
          <p><ShieldCheck className="mr-1 inline size-3.5 text-primary" aria-hidden="true" /> Tenant-scoped configuration and audit events.</p>
          <p><RefreshCw className="mr-1 inline size-3.5 text-primary" aria-hidden="true" /> Retry, quarantine and idempotent replay.</p>
          <p><CircleAlert className="mr-1 inline size-3.5 text-primary" aria-hidden="true" /> Live connectivity is only claimed after a real test.</p>
        </div>
      </Panel>

      <ConnectorWizard catalog={catalog} open={wizardOpen} onClose={() => setWizardOpen(false)} />
    </div>
  );
}
