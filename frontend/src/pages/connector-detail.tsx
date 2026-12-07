import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowLeft,
  CircleAlert,
  KeyRound,
  RefreshCw,
  RotateCcw,
  ShieldCheck,
  Upload,
  X,
} from "lucide-react";
import { useMemo, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";

import { PageHeader } from "@/components/shell/page-header";
import { KeyValue, MetricStrip, Panel, SectionHeading, StatusLabel } from "@/components/shell/presentation";
import { DataTable, type DataTableColumn } from "@/components/shell/data-table";
import { ErrorState, LoadingState } from "@/components/shell/states";
import { Button } from "@/components/ui/button";
import {
  connectConnector,
  discardConnectorQuarantine,
  disconnectConnector,
  fetchConnector,
  fetchConnectorDeliveries,
  fetchConnectorHealth,
  fetchConnectorQuarantine,
  fetchConnectorRuns,
  retryConnectorQuarantine,
  rotateWebhookSecret,
  syncConnector,
  testConnector,
  updateConnector,
  uploadConnectorCsv,
  type ConnectorDelivery,
  type ConnectorQuarantine,
  type ConnectorRun,
} from "@/lib/api/connectors";
import { formatDate, formatRelative } from "@/lib/format";
import { cn } from "@/lib/utils";

type Tab = "overview" | "configuration" | "history" | "quarantine";

const TABS: Array<{ id: Tab; label: string }> = [
  { id: "overview", label: "Overview" },
  { id: "configuration", label: "Configuration" },
  { id: "history", label: "Sync & events" },
  { id: "quarantine", label: "Quarantine" },
];

export function ConnectorDetailPage() {
  const { connectorId = "" } = useParams();
  const [searchParams, setSearchParams] = useSearchParams();
  const tab = (searchParams.get("tab") as Tab | null) ?? "overview";
  const queryClient = useQueryClient();
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [configText, setConfigText] = useState<string | null>(null);
  const [credentialValues, setCredentialValues] = useState<Record<string, string>>({});
  const [secret, setSecret] = useState("");
  const [file, setFile] = useState<File | null>(null);

  const connectorQuery = useQuery({
    queryKey: ["connector", connectorId],
    queryFn: () => fetchConnector(connectorId),
    enabled: Boolean(connectorId),
  });
  const healthQuery = useQuery({
    queryKey: ["connector-health", connectorId],
    queryFn: () => fetchConnectorHealth(connectorId),
    enabled: Boolean(connectorId),
    retry: false,
  });
  const runsQuery = useQuery({
    queryKey: ["connector-runs", connectorId],
    queryFn: () => fetchConnectorRuns(connectorId),
    enabled: Boolean(connectorId),
  });
  const deliveriesQuery = useQuery({
    queryKey: ["connector-deliveries", connectorId],
    queryFn: () => fetchConnectorDeliveries(connectorId),
    enabled: Boolean(connectorId),
  });
  const quarantineQuery = useQuery({
    queryKey: ["connector-quarantine", connectorId],
    queryFn: () => fetchConnectorQuarantine(connectorId),
    enabled: Boolean(connectorId),
  });

  const connector = connectorQuery.data;
  const invalidate = () => {
    void queryClient.invalidateQueries({ queryKey: ["connector", connectorId] });
    void queryClient.invalidateQueries({ queryKey: ["connector-health", connectorId] });
    void queryClient.invalidateQueries({ queryKey: ["connector-runs", connectorId] });
    void queryClient.invalidateQueries({ queryKey: ["connector-deliveries", connectorId] });
    void queryClient.invalidateQueries({ queryKey: ["connector-quarantine", connectorId] });
    void queryClient.invalidateQueries({ queryKey: ["connectors"] });
  };

  const actionMutation = useMutation({
    mutationFn: async (action: "test" | "sync" | "connect" | "disconnect") => {
      if (action === "test") return testConnector(connectorId);
      if (action === "sync") return syncConnector(connectorId);
      if (action === "connect") return connectConnector(connectorId);
      return disconnectConnector(connectorId);
    },
    onSuccess: (result, action) => {
      invalidate();
      setError(null);
      setNotice(
        action === "test"
          ? `Connection test: ${"healthy" in result && result.healthy ? "healthy" : "not healthy"}. ${"detail" in result && result.detail ? result.detail : ""}`
          : action === "sync"
            ? "Sync completed."
            : `Connector ${action === "connect" ? "connected" : "disconnected"}.`,
      );
    },
    onError: (mutationError) => setError(mutationError instanceof Error ? mutationError.message : "Action failed."),
  });

  const saveConfigMutation = useMutation({
    mutationFn: async () => {
      if (!connector) throw new Error("Connector not loaded.");
      const parsed = JSON.parse(configText ?? JSON.stringify(connector.config)) as Record<string, unknown>;
      return updateConnector(connectorId, {
        config: parsed,
        credentials: Object.keys(credentialValues).length > 0 ? credentialValues : undefined,
      });
    },
    onSuccess: () => {
      setNotice("Configuration saved. Credentials, if supplied, were encrypted.");
      setCredentialValues({});
      invalidate();
    },
    onError: (mutationError) => setError(mutationError instanceof Error ? mutationError.message : "Configuration could not be saved."),
  });

  const secretMutation = useMutation({
    mutationFn: () => rotateWebhookSecret(connectorId, secret),
    onSuccess: () => {
      setNotice("Webhook signing secret rotated.");
      setSecret("");
      invalidate();
    },
    onError: (mutationError) => setError(mutationError instanceof Error ? mutationError.message : "Secret rotation failed."),
  });

  const retryMutation = useMutation({
    mutationFn: (quarantineId: string) => retryConnectorQuarantine(connectorId, quarantineId),
    onSuccess: () => {
      setNotice("Quarantined record retried through the canonical pipeline.");
      invalidate();
    },
    onError: (mutationError) => setError(mutationError instanceof Error ? mutationError.message : "Retry failed."),
  });

  const discardMutation = useMutation({
    mutationFn: (quarantineId: string) => discardConnectorQuarantine(connectorId, quarantineId, "Discarded from the connector UI."),
    onSuccess: () => {
      setNotice("Quarantined record discarded.");
      invalidate();
    },
    onError: (mutationError) => setError(mutationError instanceof Error ? mutationError.message : "Discard failed."),
  });

  const uploadMutation = useMutation({
    mutationFn: () => {
      if (!file) throw new Error("Choose a CSV file first.");
      return uploadConnectorCsv(connectorId, file);
    },
    onSuccess: (result) => {
      setNotice(`CSV ingested: ${result.records_ingested} accepted, ${result.records_duplicate} duplicate, ${result.records_quarantined} quarantined.`);
      setFile(null);
      invalidate();
    },
    onError: (mutationError) => setError(mutationError instanceof Error ? mutationError.message : "CSV upload failed."),
  });

  const runColumns: DataTableColumn<ConnectorRun>[] = useMemo(
    () => [
      { key: "started", header: "Started", render: (run) => <span className="font-mono text-[10px]">{formatDate(run.started_at)}</span> },
      { key: "type", header: "Type", render: (run) => <span className="font-mono text-[10px] uppercase">{run.run_type.replaceAll("_", " ")}</span> },
      { key: "status", header: "Status", render: (run) => <StatusLabel status={run.status} /> },
      { key: "received", header: "Received", render: (run) => run.records_received },
      { key: "accepted", header: "Accepted", render: (run) => run.records_ingested },
      { key: "duplicate", header: "Duplicates", render: (run) => run.records_duplicate },
      { key: "quarantined", header: "Quarantined", render: (run) => run.records_quarantined },
      { key: "failed", header: "Failed", render: (run) => run.records_failed },
      { key: "error", header: "Error", render: (run) => <span className="line-clamp-2 max-w-[18rem] text-xs text-destructive">{run.error_message ?? "—"}</span> },
    ],
    [],
  );

  const deliveryColumns: DataTableColumn<ConnectorDelivery>[] = [
    { key: "source", header: "Source", render: (item) => <span className="font-mono text-[10px]">{item.source}</span> },
    { key: "record", header: "Record", render: (item) => <span className="font-mono text-[10px]">{item.source_record_id}</span> },
    { key: "event", header: "Event", render: (item) => item.event_type },
    { key: "status", header: "Status", render: (item) => <StatusLabel status={item.status} /> },
    { key: "attempts", header: "Attempts", render: (item) => item.attempts },
    { key: "created", header: "Received", render: (item) => <span className="font-mono text-[10px]">{formatRelative(item.created_at)}</span> },
    { key: "error", header: "Last error", render: (item) => <span className="text-xs text-destructive">{item.last_error ?? "—"}</span> },
  ];

  const quarantineColumns: DataTableColumn<ConnectorQuarantine>[] = [
    { key: "reason", header: "Reason", render: (item) => <span className="text-xs">{item.error_code}: {item.error_message}</span> },
    { key: "payload", header: "Sanitized payload", render: (item) => <code className="line-clamp-2 block max-w-[24rem] text-[10px]">{JSON.stringify(item.payload)}</code> },
    { key: "attempts", header: "Attempts", render: (item) => item.attempts },
    { key: "status", header: "Status", render: (item) => <StatusLabel status={item.status} /> },
    {
      key: "actions",
      header: "Actions",
      render: (item) => (
        <div className="flex gap-2">
          <Button size="sm" variant="outline" onClick={() => retryMutation.mutate(item.id)} disabled={retryMutation.isPending}>
            <RotateCcw aria-hidden="true" />
            Retry
          </Button>
          <Button size="sm" variant="ghost" onClick={() => discardMutation.mutate(item.id)} disabled={discardMutation.isPending}>
            <X aria-hidden="true" />
            Dismiss
          </Button>
        </div>
      ),
    },
  ];

  if (connectorQuery.isLoading) return <LoadingState rows={5} />;
  if (connectorQuery.isError || !connector) {
    return <ErrorState title="Connector not found" description={connectorQuery.error instanceof Error ? connectorQuery.error.message : undefined} onRetry={() => void connectorQuery.refetch()} />;
  }

  const isCsv = connector.connector_type === "csv";
  const health = healthQuery.data;

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="System / Integrations / Connector"
        title={connector.name}
        description={connector.description ?? "Connector configuration and operational history."}
        meta={
          <>
            <StatusLabel status={health?.status ?? connector.status} />
            <span className="font-mono text-[10px] uppercase tracking-[0.1em] text-muted-foreground">
              {connector.connector_type.replaceAll("_", " ")} · {connector.is_active ? "enabled" : "disabled"}
            </span>
          </>
        }
        actions={
          <>
            <Button asChild variant="ghost">
              <Link to="/connectors"><ArrowLeft aria-hidden="true" />Connectors</Link>
            </Button>
            <Button variant="outline" onClick={() => actionMutation.mutate("test")} disabled={actionMutation.isPending}>
              <ShieldCheck aria-hidden="true" />
              Test connection
            </Button>
            <Button variant="outline" onClick={() => actionMutation.mutate("sync")} disabled={actionMutation.isPending || !connector.is_active}>
              <RefreshCw aria-hidden="true" />
              Manual sync
            </Button>
          </>
        }
      />

      {notice ? <div className="border border-success/25 bg-success/5 px-4 py-3 text-sm text-success">{notice}</div> : null}
      {error ? <ErrorState title="Connector action failed" description={error} onRetry={() => setError(null)} /> : null}

      <MetricStrip
        metrics={[
          { label: "Health", value: health?.status ?? "unknown", detail: health?.detail ?? "No health check yet", tone: health?.status === "healthy" ? "ok" : "warning" },
          { label: "Last sync", value: connector.last_synced_at ? formatRelative(connector.last_synced_at) : "never", detail: "Successful ingestion", tone: "neutral" },
          { label: "Failures", value: String(connector.consecutive_failures), detail: "Consecutive connector failures", tone: connector.consecutive_failures > 0 ? "critical" : "ok" },
          { label: "Quarantine", value: String(health?.open_quarantine ?? 0), detail: "Open rejected records", tone: (health?.open_quarantine ?? 0) > 0 ? "warning" : "ok" },
        ]}
      />

      <div className="flex flex-wrap gap-1 border-b">
        {TABS.map((item) => (
          <button
            key={item.id}
            type="button"
            onClick={() => setSearchParams({ tab: item.id })}
            className={cn(
              "border-b-2 px-4 py-2.5 text-sm transition-colors",
              tab === item.id ? "border-primary text-foreground" : "border-transparent text-muted-foreground hover:text-foreground",
            )}
          >
            {item.label}
          </button>
        ))}
      </div>

      {tab === "overview" ? (
        <div className="grid gap-6 xl:grid-cols-[1.3fr_1fr]">
          <Panel>
            <div className="border-b px-4 py-4"><SectionHeading title="Connection" description="What this connector is and how it is operating." /></div>
            <dl className="grid gap-5 p-4 sm:grid-cols-2">
              <KeyValue label="Type">{connector.connector_type.replaceAll("_", " ")}</KeyValue>
              <KeyValue label="Status">{connector.status}</KeyValue>
              <KeyValue label="Credentials">{connector.has_credentials ? "Stored encrypted" : "Not configured"}</KeyValue>
              <KeyValue label="Webhook secret">{connector.has_webhook_secret ? "Configured" : "Not configured"}</KeyValue>
              <KeyValue label="Last error">{connector.last_error ?? "None"}</KeyValue>
              <KeyValue label="Last health check">{formatRelative(connector.last_health_check_at)}</KeyValue>
              <KeyValue label="Created">{formatDate(connector.created_at)}</KeyValue>
              <KeyValue label="Updated">{formatDate(connector.updated_at)}</KeyValue>
            </dl>
            {connector.webhook_path ? (
              <div className="border-t p-4">
                <p className="eyebrow text-muted-foreground">Webhook endpoint</p>
                <code className="mt-2 block break-all bg-muted/40 p-2 text-xs">{connector.webhook_path}</code>
                <p className="mt-2 text-[11px] text-muted-foreground">Use a signed request. Localhost is not exposed automatically.</p>
              </div>
            ) : null}
            <div className="flex flex-wrap gap-2 border-t p-4">
              <Button variant="outline" onClick={() => actionMutation.mutate(connector.is_active ? "disconnect" : "connect")} disabled={actionMutation.isPending}>
                {connector.is_active ? "Disconnect" : "Connect"}
              </Button>
            </div>
          </Panel>
          <div className="space-y-6">
            <Panel>
              <div className="border-b px-4 py-4"><SectionHeading title="Data scopes" description="The configured source and event mapping." /></div>
              <pre className="overflow-auto p-4 text-[11px] leading-5">{JSON.stringify(connector.config, null, 2)}</pre>
            </Panel>
            {isCsv ? (
              <Panel>
                <div className="border-b px-4 py-4"><SectionHeading title="CSV import" description="Upload through the same canonical ingestion pipeline." /></div>
                <div className="space-y-3 p-4">
                  <input type="file" accept=".csv,text/csv" onChange={(event) => setFile(event.target.files?.[0] ?? null)} className="block w-full text-xs" />
                  <Button onClick={() => uploadMutation.mutate()} disabled={!file || uploadMutation.isPending}>
                    <Upload aria-hidden="true" />
                    {uploadMutation.isPending ? "Uploading…" : "Import CSV"}
                  </Button>
                </div>
              </Panel>
            ) : null}
          </div>
        </div>
      ) : null}

      {tab === "configuration" ? (
        <Panel>
          <div className="border-b px-4 py-4"><SectionHeading title="Configuration" description="Non-secret configuration is visible. Credentials are write-only." /></div>
          <div className="space-y-4 p-4">
            <label className="block">
              <span className="eyebrow text-muted-foreground">Configuration JSON</span>
              <textarea
                value={configText ?? JSON.stringify(connector.config, null, 2)}
                onChange={(event) => setConfigText(event.target.value)}
                rows={14}
                className="mt-2 w-full border bg-background px-3 py-2 font-mono text-xs outline-none focus:border-primary"
              />
            </label>
            <div className="border border-primary/20 bg-primary/5 px-4 py-3 text-xs leading-5 text-muted-foreground">
              <KeyRound className="mr-2 inline size-3.5 text-primary" aria-hidden="true" />
              Submit credentials only when rotating them. The API never returns decrypted values.
            </div>
            <div className="grid gap-3 sm:grid-cols-2">
              {["api_key", "token", "username", "password", "client_id", "client_secret", "bot_token", "signing_secret", "access_token", "app_secret", "verify_token"].map((field) => (
                <label key={field} className="block">
                  <span className="eyebrow text-muted-foreground">{field.replaceAll("_", " ")}</span>
                  <input
                    type="password"
                    value={credentialValues[field] ?? ""}
                    onChange={(event) => setCredentialValues((current) => ({ ...current, [field]: event.target.value }))}
                    className="mt-2 h-10 w-full border bg-background px-3 text-sm outline-none focus:border-primary"
                  />
                </label>
              ))}
            </div>
            <Button onClick={() => saveConfigMutation.mutate()} disabled={saveConfigMutation.isPending}>
              Save configuration
            </Button>
            {connector.connector_type === "webhook" ? (
              <div className="border-t pt-4">
                <p className="eyebrow text-muted-foreground">Rotate webhook signing secret</p>
                <div className="mt-2 flex gap-2">
                  <input type="password" value={secret} onChange={(event) => setSecret(event.target.value)} className="h-10 min-w-0 flex-1 border bg-background px-3 text-sm" placeholder="New secret (16+ characters)" />
                  <Button variant="outline" onClick={() => secretMutation.mutate()} disabled={secret.length < 16 || secretMutation.isPending}>Rotate</Button>
                </div>
              </div>
            ) : null}
          </div>
        </Panel>
      ) : null}

      {tab === "history" ? (
        <div className="space-y-6">
          <Panel>
            <div className="border-b px-4 py-4"><SectionHeading title="Sync history" description="Every run, its counts and its errors." /></div>
            <DataTable columns={runColumns} rows={runsQuery.data ?? []} getRowKey={(run) => run.id} isLoading={runsQuery.isLoading} error={runsQuery.error instanceof Error ? runsQuery.error.message : null} onRetry={() => void runsQuery.refetch()} emptyTitle="No sync runs yet" emptyDescription="Run a manual sync or upload records to create history." />
          </Panel>
          <Panel>
            <div className="border-b px-4 py-4"><SectionHeading title="Event deliveries" description="Provider-independent delivery records and deduplication outcomes." /></div>
            <DataTable columns={deliveryColumns} rows={deliveriesQuery.data ?? []} getRowKey={(item) => item.id} isLoading={deliveriesQuery.isLoading} error={deliveriesQuery.error instanceof Error ? deliveriesQuery.error.message : null} onRetry={() => void deliveriesQuery.refetch()} emptyTitle="No deliveries yet" emptyDescription="Inbound events will appear here." />
          </Panel>
        </div>
      ) : null}

      {tab === "quarantine" ? (
        <Panel>
          <div className="border-b px-4 py-4">
            <SectionHeading
              title="Quarantine"
              description="Rejected records can be retried idempotently or dismissed by an authorized user."
              action={<CircleAlert className="size-4 text-warning" aria-hidden="true" />}
            />
          </div>
          <DataTable columns={quarantineColumns} rows={quarantineQuery.data ?? []} getRowKey={(item) => item.id} isLoading={quarantineQuery.isLoading} error={quarantineQuery.error instanceof Error ? quarantineQuery.error.message : null} onRetry={() => void quarantineQuery.refetch()} emptyTitle="No quarantined records" emptyDescription="Rejected events will appear here for review." />
        </Panel>
      ) : null}
    </div>
  );
}
