import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Activity,
  Antenna,
  CheckCircle2,
  CircleAlert,
  Database,
  FlaskConical,
  Gauge,
  Link2,
  Play,
  Plus,
  RefreshCw,
  Search,
  ShieldCheck,
  Square,
  TestTube2,
  Waves,
} from "lucide-react";
import { useMemo, useState } from "react";

import { PageHeader } from "@/components/shell/page-header";
import { MetricStrip, Panel, SectionHeading, StatusLabel } from "@/components/shell/presentation";
import { Dialog } from "@/components/shell/dialog";
import { EmptyState, ErrorState, LoadingState } from "@/components/shell/states";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  autoMapCanary,
  createCanaryConnection,
  discoverCanary,
  fetchCanaryAssets,
  fetchCanaryLatest,
  fetchCanaryOverview,
  fetchCanaryTags,
  pollCanaryLive,
  previewCanaryData,
  runCanarySync,
  selectCanaryTags,
  setCanarySyncPaused,
  startCanaryLive,
  stopCanaryLive,
  testCanaryConnection,
  updateCanaryMapping,
  type CanaryConnectionSummary,
  type CanaryData,
  type CanarySyncResult,
  type CanaryTag,
  type CreateCanaryConnectionInput,
} from "@/lib/api/canary";
import { fetchMachines } from "@/lib/api/domain";
import { formatDate, formatRelative } from "@/lib/format";
import { cn } from "@/lib/utils";

const SCENARIOS = [
  { value: "mixed", label: "Mixed (recommended)" },
  { value: "normal", label: "Normal operation" },
  { value: "drift", label: "Gradual drift" },
  { value: "missing", label: "Missing readings" },
  { value: "poor_quality", label: "Poor quality" },
  { value: "outlier", label: "Outliers" },
] as const;

function qualityTone(value: string | null): string {
  if (value === "GOOD") return "text-success";
  if (value === "UNCERTAIN" || value === "UNKNOWN") return "text-warning-foreground dark:text-warning";
  if (value === "BAD" || value === "MISSING") return "text-destructive";
  return "text-muted-foreground";
}

function formatValue(value: unknown): string {
  if (value === null || value === undefined) return "—";
  if (typeof value === "object") return JSON.stringify(value);
  return String(value);
}

function ConnectionCard({
  connection,
  active,
  onSelect,
  onTest,
  onDiscover,
  onSync,
  onTogglePause,
  busy,
}: {
  connection: CanaryConnectionSummary;
  active: boolean;
  onSelect: () => void;
  onTest: () => void;
  onDiscover: () => void;
  onSync: () => void;
  onTogglePause: () => void;
  busy: boolean;
}) {
  return (
    <div
      className={cn(
        "border bg-card p-4 transition-colors",
        active ? "border-primary/60 ring-1 ring-primary/20" : "hover:border-foreground/20",
      )}
    >
      <button type="button" onClick={onSelect} className="w-full text-left">
        <div className="flex items-start justify-between gap-3">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h3 className="font-display text-base font-semibold">{connection.name}</h3>
              {connection.simulated ? (
                <Badge variant="warning" className="rounded-sm px-1.5 py-0 font-mono text-[9px] uppercase tracking-[0.1em]">
                  SIMULATED
                </Badge>
              ) : null}
            </div>
            <p className="mt-1 text-xs text-muted-foreground">
              {connection.site_id ?? "No site"} · {connection.view ?? "Default view"}
            </p>
          </div>
          <StatusLabel status={connection.status} />
        </div>
        <div className="mt-4 grid grid-cols-3 gap-3 border-t pt-3 text-xs">
          <div>
            <p className="font-mono text-[9px] uppercase tracking-[0.12em] text-muted-foreground">Tags</p>
            <p className="mt-1 font-display text-lg font-semibold">{connection.tag_count}</p>
          </div>
          <div>
            <p className="font-mono text-[9px] uppercase tracking-[0.12em] text-muted-foreground">Monitored</p>
            <p className="mt-1 font-display text-lg font-semibold">{connection.monitored_tag_count}</p>
          </div>
          <div>
            <p className="font-mono text-[9px] uppercase tracking-[0.12em] text-muted-foreground">Last sync</p>
            <p className="mt-1 text-[11px] text-muted-foreground">
              {connection.last_sync_at ? formatRelative(connection.last_sync_at) : "Never"}
            </p>
          </div>
        </div>
      </button>
      {connection.last_error ? (
        <p className="mt-3 line-clamp-2 border-l-2 border-destructive pl-2 text-[11px] text-destructive">
          {connection.last_error}
        </p>
      ) : null}
      <div className="mt-3 flex flex-wrap gap-1.5">
        <Button size="sm" variant="outline" onClick={onTest} disabled={busy}>
          <TestTube2 aria-hidden="true" />
          Test
        </Button>
        <Button size="sm" variant="outline" onClick={onDiscover} disabled={busy}>
          <Search aria-hidden="true" />
          Discover
        </Button>
        <Button size="sm" onClick={onSync} disabled={busy}>
          <RefreshCw aria-hidden="true" className={busy ? "animate-spin" : undefined} />
          Sync
        </Button>
        <Button size="sm" variant="ghost" onClick={onTogglePause} disabled={busy}>
          {connection.sync_state?.paused ? <Play aria-hidden="true" /> : <Square aria-hidden="true" />}
          {connection.sync_state?.paused ? "Resume" : "Pause"}
        </Button>
      </div>
    </div>
  );
}

function TagRow({
  tag,
  machines,
  onToggle,
  onMap,
  busy,
}: {
  tag: CanaryTag;
  machines: Array<{ id: string; code: string; name: string }>;
  onToggle: (selected: boolean) => void;
  onMap: (machineId: string | null) => void;
  busy: boolean;
}) {
  return (
    <tr className="border-b last:border-0">
      <td className="px-3 py-2.5">
        <input
          type="checkbox"
          checked={tag.is_selected}
          onChange={(event) => onToggle(event.target.checked)}
          disabled={busy}
          aria-label={`Select ${tag.source_tag_id}`}
          className="size-3.5 accent-primary"
        />
      </td>
      <td className="max-w-[20rem] px-3 py-2.5">
        <p className="truncate font-mono text-[11px]" title={tag.source_tag_id}>
          {tag.source_tag_id}
        </p>
        <p className="mt-0.5 truncate text-[10px] text-muted-foreground">{tag.name}</p>
      </td>
      <td className="px-3 py-2.5 text-[11px] text-muted-foreground">{tag.asset_instance ?? "—"}</td>
      <td className="px-3 py-2.5 text-[11px]">{tag.engineering_unit ?? "—"}</td>
      <td className="px-3 py-2.5">
        <span className={cn("font-mono text-[10px] uppercase tracking-[0.08em]", qualityTone(tag.last_quality_category))}>
          {tag.last_quality_category ?? "NO DATA"}
        </span>
        {tag.last_quality_description ? (
          <p className="mt-0.5 text-[10px] text-muted-foreground">{tag.last_quality_description}</p>
        ) : null}
      </td>
      <td className="px-3 py-2.5">
        <StatusLabel status={(tag.last_freshness ?? "unknown").toLowerCase()} />
      </td>
      <td className="px-3 py-2.5">
        <select
          value={tag.machine_id ?? ""}
          onChange={(event) => onMap(event.target.value || null)}
          disabled={busy}
          className="h-8 w-36 border bg-background px-2 text-[11px] outline-none focus:border-primary"
          aria-label={`Map ${tag.source_tag_id} to a machine`}
        >
          <option value="">Unmapped</option>
          {machines.map((machine) => (
            <option key={machine.id} value={machine.id}>
              {machine.code} · {machine.name}
            </option>
          ))}
        </select>
      </td>
    </tr>
  );
}

function DataTable({ data, title }: { data: CanaryData | null; title: string }) {
  const entries = data ? Object.entries(data.data) : [];
  if (!data) return null;
  return (
    <div className="border">
      <div className="flex items-center justify-between border-b px-3 py-2">
        <p className="font-mono text-[10px] uppercase tracking-[0.12em] text-muted-foreground">{title}</p>
        {data.simulated ? (
          <Badge variant="warning" className="rounded-sm px-1.5 py-0 font-mono text-[9px] uppercase tracking-[0.1em]">
            SIMULATED
          </Badge>
        ) : null}
      </div>
      <div className="max-h-72 overflow-auto">
        <table className="w-full text-left text-xs">
          <thead className="sticky top-0 bg-muted/70">
            <tr>
              <th className="px-3 py-2 font-mono text-[9px] uppercase tracking-[0.12em] text-muted-foreground">Tag</th>
              <th className="px-3 py-2 font-mono text-[9px] uppercase tracking-[0.12em] text-muted-foreground">Timestamp</th>
              <th className="px-3 py-2 font-mono text-[9px] uppercase tracking-[0.12em] text-muted-foreground">Value</th>
              <th className="px-3 py-2 font-mono text-[9px] uppercase tracking-[0.12em] text-muted-foreground">Quality</th>
            </tr>
          </thead>
          <tbody>
            {entries.flatMap(([tag, points]) =>
              points.slice(-25).map((point) => (
                <tr key={`${tag}-${point.timestamp_text}`} className="border-t">
                  <td className="max-w-[18rem] truncate px-3 py-1.5 font-mono text-[10px]" title={tag}>
                    {tag}
                  </td>
                  <td className="whitespace-nowrap px-3 py-1.5 font-mono text-[10px] text-muted-foreground">
                    {formatDate(point.timestamp)}
                  </td>
                  <td className="px-3 py-1.5 font-mono text-[11px]">{formatValue(point.value)}</td>
                  <td className={cn("px-3 py-1.5 font-mono text-[10px]", qualityTone(point.quality_category))}>
                    {point.quality_category ?? "UNKNOWN"}
                    {point.quality_code !== null ? ` (${point.quality_code})` : ""}
                  </td>
                </tr>
              )),
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function CreateConnectionDialog({
  open,
  onOpenChange,
  onCreated,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onCreated: (id: string) => void;
}) {
  const queryClient = useQueryClient();
  const [simulation, setSimulation] = useState(true);
  const [name, setName] = useState("Plant historian");
  const [siteId, setSiteId] = useState("plant-a");
  const [view, setView] = useState("Humisense Demo Plant");
  const [path, setPath] = useState("HumisenseDemo");
  const [scenario, setScenario] = useState<(typeof SCENARIOS)[number]["value"]>("mixed");
  const [baseUrl, setBaseUrl] = useState("");
  const [authMethod, setAuthMethod] = useState<"anonymous" | "windows" | "access_token">("access_token");
  const [accessToken, setAccessToken] = useState("");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);

  const mutation = useMutation({
    mutationFn: async () => {
      const payload: CreateCanaryConnectionInput = {
        name,
        site_id: siteId || undefined,
        view: view || undefined,
        path,
        auth_method: simulation ? "anonymous" : authMethod,
        historical_window_hours: 24,
        live_enabled: true,
        simulation,
        simulation_scenario: scenario,
      };
      if (!simulation) {
        payload.base_url = baseUrl;
        if (authMethod === "access_token") payload.access_token = accessToken;
        if (authMethod === "windows") {
          payload.username = username;
          payload.password = password;
        }
      }
      return createCanaryConnection(payload);
    },
    onSuccess: async (connection) => {
      await queryClient.invalidateQueries({ queryKey: ["canary"] });
      onCreated(connection.id);
      onOpenChange(false);
    },
    onError: (mutationError) => setError(mutationError instanceof Error ? mutationError.message : "Connection failed."),
  });

  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title="Add a Canary connection"
      description="Connect read-only to the Canary Views Read API. Credentials are encrypted at rest and never returned to the browser."
      footer={
        <>
          <Button variant="outline" onClick={() => onOpenChange(false)}>
            Cancel
          </Button>
          <Button onClick={() => mutation.mutate()} disabled={mutation.isPending || !name.trim()}>
            {mutation.isPending ? "Creating…" : "Create connection"}
          </Button>
        </>
      }
    >
      <div className="space-y-4">
        <label className="flex items-start gap-3 border bg-muted/30 p-3">
          <input
            type="checkbox"
            checked={simulation}
            onChange={(event) => setSimulation(event.target.checked)}
            className="mt-0.5 size-4 accent-primary"
          />
          <span>
            <span className="flex items-center gap-2 text-sm font-medium">
              <FlaskConical className="size-4" aria-hidden="true" />
              Use the simulated historian
            </span>
            <span className="mt-1 block text-xs leading-5 text-muted-foreground">
              Generates labelled SIMULATED readings for local verification. This adapter is disabled in production.
            </span>
          </span>
        </label>

        <div className="grid gap-3 sm:grid-cols-2">
          <label className="block">
            <span className="eyebrow text-muted-foreground">Connection name *</span>
            <input value={name} onChange={(event) => setName(event.target.value)} className="mt-1 h-9 w-full border bg-background px-3 text-sm outline-none focus:border-primary" />
          </label>
          <label className="block">
            <span className="eyebrow text-muted-foreground">Site ID</span>
            <input value={siteId} onChange={(event) => setSiteId(event.target.value)} className="mt-1 h-9 w-full border bg-background px-3 text-sm outline-none focus:border-primary" />
          </label>
          <label className="block">
            <span className="eyebrow text-muted-foreground">View</span>
            <input value={view} onChange={(event) => setView(event.target.value)} className="mt-1 h-9 w-full border bg-background px-3 text-sm outline-none focus:border-primary" />
          </label>
          <label className="block">
            <span className="eyebrow text-muted-foreground">Tag path</span>
            <input value={path} onChange={(event) => setPath(event.target.value)} className="mt-1 h-9 w-full border bg-background px-3 text-sm outline-none focus:border-primary" />
          </label>
        </div>

        {simulation ? (
          <label className="block">
            <span className="eyebrow text-muted-foreground">Data scenario</span>
            <select value={scenario} onChange={(event) => setScenario(event.target.value as typeof scenario)} className="mt-1 h-9 w-full border bg-background px-3 text-sm outline-none focus:border-primary">
              {SCENARIOS.map((item) => (
                <option key={item.value} value={item.value}>
                  {item.label}
                </option>
              ))}
            </select>
          </label>
        ) : (
          <div className="space-y-3 border-t pt-4">
            <label className="block">
              <span className="eyebrow text-muted-foreground">Canary base URL *</span>
              <input value={baseUrl} onChange={(event) => setBaseUrl(event.target.value)} placeholder="https://historian.example.com" className="mt-1 h-9 w-full border bg-background px-3 text-sm outline-none focus:border-primary" />
            </label>
            <label className="block">
              <span className="eyebrow text-muted-foreground">Authentication</span>
              <select value={authMethod} onChange={(event) => setAuthMethod(event.target.value as typeof authMethod)} className="mt-1 h-9 w-full border bg-background px-3 text-sm outline-none focus:border-primary">
                <option value="access_token">Access token (recommended)</option>
                <option value="windows">Windows account</option>
                <option value="anonymous">Anonymous</option>
              </select>
            </label>
            {authMethod === "access_token" ? (
              <label className="block">
                <span className="eyebrow text-muted-foreground">Access token *</span>
                <input type="password" value={accessToken} onChange={(event) => setAccessToken(event.target.value)} autoComplete="off" className="mt-1 h-9 w-full border bg-background px-3 text-sm outline-none focus:border-primary" />
              </label>
            ) : null}
            {authMethod === "windows" ? (
              <div className="grid gap-3 sm:grid-cols-2">
                <label className="block">
                  <span className="eyebrow text-muted-foreground">Username *</span>
                  <input value={username} onChange={(event) => setUsername(event.target.value)} autoComplete="off" className="mt-1 h-9 w-full border bg-background px-3 text-sm outline-none focus:border-primary" />
                </label>
                <label className="block">
                  <span className="eyebrow text-muted-foreground">Password *</span>
                  <input type="password" value={password} onChange={(event) => setPassword(event.target.value)} autoComplete="new-password" className="mt-1 h-9 w-full border bg-background px-3 text-sm outline-none focus:border-primary" />
                </label>
              </div>
            ) : null}
          </div>
        )}
        {error ? (
          <p className="border border-destructive/30 bg-destructive/5 px-3 py-2 text-xs text-destructive" role="alert">
            {error}
          </p>
        ) : null}
        <p className="flex items-start gap-2 text-[11px] leading-5 text-muted-foreground">
          <ShieldCheck className="mt-0.5 size-3.5 shrink-0" aria-hidden="true" />
          Humisense never accepts tenant IDs from request headers and never writes to the historian. Private network
          targets are blocked unless an administrator explicitly enables them.
        </p>
      </div>
    </Dialog>
  );
}

export function CanaryPage() {
  const queryClient = useQueryClient();
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [createOpen, setCreateOpen] = useState(false);
  const [search, setSearch] = useState("");
  const [notice, setNotice] = useState<string | null>(null);
  const [syncResult, setSyncResult] = useState<CanarySyncResult | null>(null);
  const [preview, setPreview] = useState<CanaryData | null>(null);
  const [previewTitle, setPreviewTitle] = useState("Historical preview");
  const [liveData, setLiveData] = useState<CanaryData | null>(null);

  const overviewQuery = useQuery({
    queryKey: ["canary", "overview"],
    queryFn: fetchCanaryOverview,
    refetchInterval: 30_000,
  });
  const connections = useMemo(() => overviewQuery.data?.connections ?? [], [overviewQuery.data?.connections]);
  const activeId = selectedId ?? connections[0]?.id ?? null;
  const active = useMemo(
    () => connections.find((connection) => connection.id === activeId) ?? null,
    [activeId, connections],
  );

  const tagsQuery = useQuery({
    queryKey: ["canary", activeId, "tags", search],
    queryFn: () => fetchCanaryTags(activeId ?? "", { search: search || undefined, limit: 500 }),
    enabled: Boolean(activeId),
  });
  const assetsQuery = useQuery({
    queryKey: ["canary", activeId, "assets"],
    queryFn: () => fetchCanaryAssets(activeId ?? ""),
    enabled: Boolean(activeId),
  });
  const machinesQuery = useQuery({
    queryKey: ["machines"],
    queryFn: fetchMachines,
    staleTime: 60_000,
  });

  const refreshAll = async () => {
    await queryClient.invalidateQueries({ queryKey: ["canary"] });
  };

  const testMutation = useMutation({
    mutationFn: (connectorId: string) => testCanaryConnection(connectorId),
    onSuccess: async (result) => {
      setNotice(
        result.authenticated && result.licensed
          ? `Connection healthy in ${Math.round(result.latency_ms ?? 0)} ms via ${result.auth_method}.`
          : result.detail ?? "Connection test failed.",
      );
      await refreshAll();
    },
    onError: (error) => setNotice(error instanceof Error ? error.message : "Connection test failed."),
  });

  const discoverMutation = useMutation({
    mutationFn: (connectorId: string) => discoverCanary(connectorId),
    onSuccess: async (result) => {
      setNotice(`Discovered ${result.tags.length} tags and ${result.assets.length} assets.`);
      await refreshAll();
    },
    onError: (error) => setNotice(error instanceof Error ? error.message : "Discovery failed."),
  });

  const syncMutation = useMutation({
    mutationFn: (connectorId: string) => {
      const end = new Date();
      const start = new Date(end.getTime() - 60 * 60 * 1000);
      return runCanarySync(connectorId, start.toISOString(), end.toISOString());
    },
    onSuccess: async (result) => {
      setSyncResult(result);
      setNotice(
        result.status === "failed"
          ? result.error ?? "Synchronization failed."
          : `Sync ${result.status}: ${result.records_ingested} inserted, ${result.records_duplicate} duplicate, ${result.records_missing} missing.`,
      );
      await refreshAll();
    },
    onError: (error) => setNotice(error instanceof Error ? error.message : "Synchronization failed."),
  });

  const pauseMutation = useMutation({
    mutationFn: ({ connectorId, paused }: { connectorId: string; paused: boolean }) =>
      setCanarySyncPaused(connectorId, paused),
    onSuccess: refreshAll,
    onError: (error) => setNotice(error instanceof Error ? error.message : "Could not update sync state."),
  });

  const selectMutation = useMutation({
    mutationFn: ({ tag, selected }: { tag: string; selected: boolean }) =>
      selectCanaryTags(activeId ?? "", [tag], selected, selected),
    onSuccess: refreshAll,
    onError: (error) => setNotice(error instanceof Error ? error.message : "Could not update tag selection."),
  });

  const selectAllMutation = useMutation({
    mutationFn: (selected: boolean) => {
      const sourceTagIds = (tagsQuery.data?.items ?? []).map((tag) => tag.source_tag_id);
      if (sourceTagIds.length === 0) throw new Error("Discover tags before selecting them.");
      return selectCanaryTags(activeId ?? "", sourceTagIds, selected, selected);
    },
    onSuccess: async (result) => {
      setNotice(`${result.updated} tag(s) updated.`);
      await refreshAll();
    },
    onError: (error) => setNotice(error instanceof Error ? error.message : "Could not update tags."),
  });

  const mapMutation = useMutation({
    mutationFn: ({ tag, machineId }: { tag: CanaryTag; machineId: string | null }) =>
      updateCanaryMapping(activeId ?? "", tag.id, {
        machine_id: machineId,
        monitoring_enabled: tag.monitoring_enabled || Boolean(machineId),
      }),
    onSuccess: async () => {
      setNotice("Tag mapping updated.");
      await refreshAll();
    },
    onError: (error) => setNotice(error instanceof Error ? error.message : "Could not update mapping."),
  });

  const autoMapMutation = useMutation({
    mutationFn: () => autoMapCanary(activeId ?? ""),
    onSuccess: async (result) => {
      setNotice(`Auto-mapping suggested ${result.mapped} mapping(s); ${result.skipped} tag(s) were left unchanged.`);
      await refreshAll();
    },
    onError: (error) => setNotice(error instanceof Error ? error.message : "Auto-mapping failed."),
  });

  const selectedTagNames = () =>
    (tagsQuery.data?.items ?? []).filter((tag) => tag.is_selected).map((tag) => tag.source_tag_id);

  const latestMutation = useMutation({
    mutationFn: () => {
      const selected = selectedTagNames();
      if (selected.length === 0) throw new Error("Select at least one tag before reading data.");
      return fetchCanaryLatest(activeId ?? "", selected.slice(0, 20));
    },
    onSuccess: (result) => {
      setPreview({ ...result, continuation: [], simulated: result.simulated });
      setPreviewTitle("Latest values");
    },
    onError: (error) => setNotice(error instanceof Error ? error.message : "Latest data could not be loaded."),
  });

  const previewMutation = useMutation({
    mutationFn: () => {
      const selected = selectedTagNames();
      if (selected.length === 0) throw new Error("Select at least one tag before previewing data.");
      const end = new Date();
      const start = new Date(end.getTime() - 60 * 60 * 1000);
      return previewCanaryData(activeId ?? "", {
        tags: selected.slice(0, 10),
        start_time: start.toISOString(),
        end_time: end.toISOString(),
        max_size: 200,
      });
    },
    onSuccess: (result) => {
      setPreview(result);
      setPreviewTitle("Historical preview · 1 hour");
    },
    onError: (error) => setNotice(error instanceof Error ? error.message : "Historical preview failed."),
  });

  const liveStartMutation = useMutation({
    mutationFn: () => {
      const selected = selectedTagNames();
      if (selected.length === 0) throw new Error("Select at least one tag before starting live data.");
      return startCanaryLive(activeId ?? "", {
        tags: selected.slice(0, 20),
        mode: "AllValues",
      });
    },
    onSuccess: (result) => {
      setLiveData(result);
      setNotice("Live-data context started. Poll to receive new points; stop when finished.");
    },
    onError: (error) => setNotice(error instanceof Error ? error.message : "Live data could not be started."),
  });

  const livePollMutation = useMutation({
    mutationFn: () => pollCanaryLive(activeId ?? ""),
    onSuccess: setLiveData,
    onError: (error) => setNotice(error instanceof Error ? error.message : "Live poll failed."),
  });

  const liveStopMutation = useMutation({
    mutationFn: () => stopCanaryLive(activeId ?? ""),
    onSuccess: () => {
      setLiveData(null);
      setNotice("Live-data context stopped.");
    },
    onError: (error) => setNotice(error instanceof Error ? error.message : "Live data could not be stopped."),
  });

  const busy =
    testMutation.isPending ||
    discoverMutation.isPending ||
    syncMutation.isPending ||
    pauseMutation.isPending ||
    selectAllMutation.isPending ||
    mapMutation.isPending ||
    autoMapMutation.isPending ||
    liveStartMutation.isPending;

  const metrics = overviewQuery.data
    ? [
        { label: "Connections", value: String(overviewQuery.data.connections.length), detail: "Canary historians" },
        { label: "Discovered tags", value: String(overviewQuery.data.total_tags), detail: `${overviewQuery.data.selected_tags} selected` },
        { label: "Live", value: String(overviewQuery.data.live_tags), detail: "Fresh source timestamps" },
        {
          label: "Attention",
          value: String(overviewQuery.data.stale_tags + overviewQuery.data.missing_tags),
          detail: "Stale or missing",
          tone: overviewQuery.data.stale_tags + overviewQuery.data.missing_tags > 0 ? ("warning" as const) : undefined,
        },
      ]
    : [];

  if (overviewQuery.isLoading) {
    return (
      <div className="space-y-6">
        <PageHeader eyebrow="Layer 05 · Industrial data" title="Canary Historian" description="Loading connections, tags and freshness." />
        <LoadingState label="Loading Canary integration" rows={4} />
      </div>
    );
  }

  if (overviewQuery.isError) {
    return (
      <div className="space-y-6">
        <PageHeader eyebrow="Layer 05 · Industrial data" title="Canary Historian" />
        <ErrorState
          title="Canary integration could not be loaded"
          description={overviewQuery.error instanceof Error ? overviewQuery.error.message : undefined}
          onRetry={() => overviewQuery.refetch()}
        />
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Layer 05 · Industrial data"
        title="Canary Historian"
        description="Discover Canary views and tags, map them to machines, synchronize historical readings and poll live values. Every reading keeps its source timestamp and quality."
        actions={
          <>
            <Button variant="outline" onClick={() => overviewQuery.refetch()}>
              <RefreshCw aria-hidden="true" />
              Refresh
            </Button>
            <Button onClick={() => setCreateOpen(true)}>
              <Plus aria-hidden="true" />
              Add connection
            </Button>
          </>
        }
        meta={
          <>
            <span className="font-mono text-[10px] uppercase tracking-[0.12em] text-muted-foreground">
              Read API 21.4
            </span>
            <span className="font-mono text-[10px] uppercase tracking-[0.12em] text-muted-foreground">
              {overviewQuery.data?.last_sync_at ? `Last sync ${formatRelative(overviewQuery.data.last_sync_at)}` : "No sync yet"}
            </span>
          </>
        }
      />

      {metrics.length ? <MetricStrip metrics={metrics} /> : null}

      {notice ? (
        <div className="flex items-start justify-between gap-3 border border-primary/25 bg-primary/5 px-4 py-3 text-xs" role="status">
          <span className="flex items-start gap-2">
            <CheckCircle2 className="mt-0.5 size-3.5 shrink-0 text-primary" aria-hidden="true" />
            {notice}
          </span>
          <button type="button" onClick={() => setNotice(null)} className="font-mono text-[10px] uppercase tracking-[0.12em] text-muted-foreground hover:text-foreground">
            Dismiss
          </button>
        </div>
      ) : null}

      {overviewQuery.data?.warnings.length ? (
        <div className="border border-warning/30 bg-warning/5 px-4 py-3">
          <p className="flex items-center gap-2 font-mono text-[10px] uppercase tracking-[0.12em] text-warning-foreground dark:text-warning">
            <CircleAlert className="size-3.5" aria-hidden="true" />
            Operator attention
          </p>
          <ul className="mt-2 space-y-1 text-xs leading-5 text-muted-foreground">
            {overviewQuery.data.warnings.map((warning) => (
              <li key={warning}>· {warning}</li>
            ))}
          </ul>
        </div>
      ) : null}

      <div className="grid gap-4 xl:grid-cols-[22rem_minmax(0,1fr)]">
        <Panel className="p-4">
          <SectionHeading
            title="Connections"
            description="Read-only historian connections for this organization."
            action={<Badge variant="outline" className="rounded-sm px-1.5 py-0 font-mono text-[9px] uppercase tracking-[0.1em]">{connections.length}</Badge>}
          />
          <div className="mt-4 space-y-3">
            {connections.length ? (
              connections.map((connection) => (
                <ConnectionCard
                  key={connection.id}
                  connection={connection}
                  active={connection.id === activeId}
                  onSelect={() => setSelectedId(connection.id)}
                  onTest={() => testMutation.mutate(connection.id)}
                  onDiscover={() => discoverMutation.mutate(connection.id)}
                  onSync={() => syncMutation.mutate(connection.id)}
                  onTogglePause={() => pauseMutation.mutate({ connectorId: connection.id, paused: !connection.sync_state?.paused })}
                  busy={busy}
                />
              ))
            ) : (
              <EmptyState
                icon={Antenna}
                title="No Canary connection"
                description="Add a simulated connection to verify the full flow, or connect a real historian with an access token."
                action={
                  <Button onClick={() => setCreateOpen(true)}>
                    <Plus aria-hidden="true" />
                    Add connection
                  </Button>
                }
              />
            )}
          </div>
        </Panel>

        <div className="space-y-4">
          {active ? (
            <>
              <Panel className="p-4">
                <SectionHeading
                  title={active.name}
                  description={`${active.simulated ? "SIMULATED adapter" : "Live Canary historian"} · ${active.site_id ?? "no site"} · ${active.view ?? "default view"}`}
                  action={<StatusLabel status={active.status} />}
                />
                <div className="mt-4 grid gap-3 sm:grid-cols-3">
                  <div className="border bg-muted/20 p-3">
                    <p className="flex items-center gap-1.5 font-mono text-[9px] uppercase tracking-[0.12em] text-muted-foreground">
                      <ShieldCheck className="size-3" aria-hidden="true" /> Authentication
                    </p>
                    <p className="mt-1 text-sm">{active.health?.authenticated ? "Verified" : "Not verified"}</p>
                    <p className="mt-1 text-[10px] text-muted-foreground">{active.health?.detail ?? "Run a connection test."}</p>
                  </div>
                  <div className="border bg-muted/20 p-3">
                    <p className="flex items-center gap-1.5 font-mono text-[9px] uppercase tracking-[0.12em] text-muted-foreground">
                      <Gauge className="size-3" aria-hidden="true" /> Latency
                    </p>
                    <p className="mt-1 text-sm">{active.health?.latency_ms ? `${Math.round(active.health.latency_ms)} ms` : "—"}</p>
                    <p className="mt-1 text-[10px] text-muted-foreground">
                      {active.health?.checked_at ? `Checked ${formatRelative(active.health.checked_at)}` : "No health record"}
                    </p>
                  </div>
                  <div className="border bg-muted/20 p-3">
                    <p className="flex items-center gap-1.5 font-mono text-[9px] uppercase tracking-[0.12em] text-muted-foreground">
                      <Database className="size-3" aria-hidden="true" /> Sync state
                    </p>
                    <p className="mt-1 text-sm capitalize">{active.sync_state?.paused ? "Paused" : active.sync_state?.status ?? "idle"}</p>
                    <p className="mt-1 text-[10px] text-muted-foreground">
                      {active.sync_state?.last_success_at ? `Success ${formatRelative(active.sync_state.last_success_at)}` : "No successful sync"}
                    </p>
                  </div>
                </div>
                {active.last_error ? (
                  <p className="mt-3 border-l-2 border-destructive pl-2 text-xs text-destructive">{active.last_error}</p>
                ) : null}
              </Panel>

              <Panel className="p-4">
                <SectionHeading
                  title="Tag discovery and mapping"
                  description="Discovered tags are never selected or mapped automatically. Mapping is validated against this organization's machines and production lines."
                  action={
                    <div className="flex gap-1.5">
                      <Button size="sm" variant="outline" onClick={() => autoMapMutation.mutate()} disabled={busy}>
                        <Link2 aria-hidden="true" />
                        Auto-map
                      </Button>
                      <Button size="sm" variant="outline" onClick={() => selectAllMutation.mutate(true)} disabled={busy || !tagsQuery.data?.items.length}>
                        Select all
                      </Button>
                      <Button size="sm" variant="ghost" onClick={() => selectAllMutation.mutate(false)} disabled={busy || !tagsQuery.data?.items.length}>
                        Clear
                      </Button>
                    </div>
                  }
                />
                <div className="mt-3 flex flex-wrap items-center gap-3">
                  <label className="relative flex-1 sm:max-w-xs">
                    <Search className="pointer-events-none absolute left-2.5 top-1/2 size-3.5 -translate-y-1/2 text-muted-foreground" aria-hidden="true" />
                    <input
                      value={search}
                      onChange={(event) => setSearch(event.target.value)}
                      placeholder="Search source tag"
                      className="h-9 w-full border bg-background pl-8 pr-3 text-xs outline-none focus:border-primary"
                    />
                  </label>
                  <span className="font-mono text-[10px] uppercase tracking-[0.12em] text-muted-foreground">
                    {tagsQuery.data?.total ?? 0} tags · {assetsQuery.data?.length ?? 0} assets
                  </span>
                </div>
                <div className="mt-3 overflow-x-auto border">
                  {tagsQuery.isLoading ? (
                    <div className="p-4">
                      <LoadingState label="Loading tags" rows={3} />
                    </div>
                  ) : tagsQuery.isError ? (
                    <ErrorState title="Tags could not be loaded" onRetry={() => tagsQuery.refetch()} />
                  ) : tagsQuery.data?.items.length ? (
                    <table className="w-full min-w-[62rem] text-left">
                      <thead className="bg-muted/60">
                        <tr>
                          <th className="w-8 px-3 py-2" />
                          <th className="px-3 py-2 font-mono text-[9px] uppercase tracking-[0.12em] text-muted-foreground">Source tag</th>
                          <th className="px-3 py-2 font-mono text-[9px] uppercase tracking-[0.12em] text-muted-foreground">Asset</th>
                          <th className="px-3 py-2 font-mono text-[9px] uppercase tracking-[0.12em] text-muted-foreground">Unit</th>
                          <th className="px-3 py-2 font-mono text-[9px] uppercase tracking-[0.12em] text-muted-foreground">Quality</th>
                          <th className="px-3 py-2 font-mono text-[9px] uppercase tracking-[0.12em] text-muted-foreground">Freshness</th>
                          <th className="px-3 py-2 font-mono text-[9px] uppercase tracking-[0.12em] text-muted-foreground">Machine</th>
                        </tr>
                      </thead>
                      <tbody>
                        {tagsQuery.data.items.map((tag) => (
                          <TagRow
                            key={tag.id}
                            tag={tag}
                            machines={machinesQuery.data ?? []}
                            onToggle={(selected) => selectMutation.mutate({ tag: tag.source_tag_id, selected })}
                            onMap={(machineId) => mapMutation.mutate({ tag, machineId })}
                            busy={busy || selectMutation.isPending || mapMutation.isPending}
                          />
                        ))}
                      </tbody>
                    </table>
                  ) : (
                    <EmptyState
                      icon={Search}
                      title="No tags discovered"
                      description="Run discovery against the historian to load views, assets and tags."
                      action={
                        <Button size="sm" onClick={() => activeId && discoverMutation.mutate(activeId)}>
                          <Search aria-hidden="true" />
                          Discover tags
                        </Button>
                      }
                    />
                  )}
                </div>
              </Panel>

              <Panel className="p-4">
                <SectionHeading
                  title="Data explorer and live values"
                  description="Preview historical data or poll the Canary live-data endpoint. Missing values are never converted to zero."
                  action={
                    <div className="flex flex-wrap gap-1.5">
                      <Button size="sm" variant="outline" onClick={() => latestMutation.mutate()} disabled={latestMutation.isPending}>
                        <Waves aria-hidden="true" />
                        Latest
                      </Button>
                      <Button size="sm" variant="outline" onClick={() => previewMutation.mutate()} disabled={previewMutation.isPending}>
                        <Activity aria-hidden="true" />
                        Preview 1h
                      </Button>
                      <Button size="sm" onClick={() => liveStartMutation.mutate()} disabled={liveStartMutation.isPending || Boolean(liveData)}>
                        <Play aria-hidden="true" />
                        Start live
                      </Button>
                      <Button size="sm" variant="outline" onClick={() => livePollMutation.mutate()} disabled={livePollMutation.isPending || !liveData}>
                        <RefreshCw aria-hidden="true" />
                        Poll
                      </Button>
                      <Button size="sm" variant="ghost" onClick={() => liveStopMutation.mutate()} disabled={liveStopMutation.isPending || !liveData}>
                        <Square aria-hidden="true" />
                        Stop
                      </Button>
                    </div>
                  }
                />
                <div className="mt-4 space-y-3">
                  {syncResult ? (
                    <div className="grid gap-2 border bg-muted/20 p-3 text-[11px] sm:grid-cols-5">
                      <div><span className="block text-muted-foreground">Received</span>{syncResult.records_received}</div>
                      <div><span className="block text-muted-foreground">Inserted</span>{syncResult.records_ingested}</div>
                      <div><span className="block text-muted-foreground">Duplicate</span>{syncResult.records_duplicate}</div>
                      <div><span className="block text-muted-foreground">Missing</span>{syncResult.records_missing}</div>
                      <div><span className="block text-muted-foreground">Bad quality</span>{syncResult.records_bad_quality}</div>
                    </div>
                  ) : null}
                  {preview ? <DataTable data={preview} title={previewTitle} /> : null}
                  {liveData ? <DataTable data={liveData} title="Live values" /> : null}
                  {!preview && !liveData ? (
                    <p className="border border-dashed px-4 py-6 text-center text-xs text-muted-foreground">
                      Select monitored tags, then load latest values, preview one hour, or start a live-data context.
                    </p>
                  ) : null}
                </div>
              </Panel>
            </>
          ) : (
            <Panel>
              <EmptyState
                icon={Antenna}
                title="Select a connection"
                description="Choose a Canary connection to discover tags, map assets and inspect readings."
              />
            </Panel>
          )}
        </div>
      </div>

      <CreateConnectionDialog open={createOpen} onOpenChange={setCreateOpen} onCreated={setSelectedId} />
    </div>
  );
}
