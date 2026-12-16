import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Activity,
  AlertTriangle,
  ArrowUpRight,
  CheckCircle2,
  ClipboardList,
  Factory,
  Gauge,
  LoaderCircle,
  RefreshCw,
  Sparkles,
  Thermometer,
  Waves,
  Zap,
} from "lucide-react";
import { useMemo, useState } from "react";
import { Link } from "react-router-dom";

import { Dialog } from "@/components/shell/dialog";
import { PageHeader } from "@/components/shell/page-header";
import {
  KeyValue,
  MetricStrip,
  Panel,
  ProgressBar,
  SectionHeading,
  StatusLabel,
} from "@/components/shell/presentation";
import { EmptyState, ErrorState, LoadingState } from "@/components/shell/states";
import { StatusIndicator, type StatusTone } from "@/components/shell/status-indicator";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  acknowledgeProductionAlert,
  createAlertMaintenanceTask,
  createProductionTarget,
  evaluateProductionAlerts,
  fetchProductionAlerts,
  fetchProductionDashboard,
  fetchProductionHealth,
  fetchProductionReports,
  fetchProductionTargets,
  fetchProductionTrends,
  generateProductionReport,
  resolveProductionAlert,
  type AlertSeverity,
  type DataStatus,
  type MachineMonitor,
  type ProductionAlert,
  type ProductionDashboard,
  type ProductionMetric,
  type ProductionMetricKey,
  type ProductionReport,
  type ReportType,
  type TrendGranularity,
  type TrendSeries,
} from "@/lib/api/production";
import { formatDate, formatRelative } from "@/lib/format";
import { cn } from "@/lib/utils";

const METRIC_OPTIONS: Array<{ value: ProductionMetricKey; label: string }> = [
  { value: "production_count", label: "Production output" },
  { value: "temperature", label: "Temperature" },
  { value: "pressure", label: "Pressure" },
  { value: "motor_current", label: "Motor current" },
  { value: "vibration", label: "Vibration" },
  { value: "cycle_time", label: "Cycle time" },
];

const GRANULARITY_OPTIONS: Array<{ value: TrendGranularity; label: string }> = [
  { value: "hour", label: "Hourly" },
  { value: "shift", label: "Per shift" },
  { value: "day", label: "Daily" },
  { value: "week", label: "Weekly" },
];

const REPORT_OPTIONS: Array<{ value: ReportType; label: string }> = [
  { value: "daily_production", label: "Daily production" },
  { value: "shift_performance", label: "Shift performance" },
  { value: "machine_performance", label: "Machine performance" },
  { value: "downtime", label: "Downtime" },
  { value: "anomaly", label: "Anomaly" },
];

const KEY_METRICS: Array<{ key: string; label: string; icon: typeof Thermometer }> = [
  { key: "temperature", label: "Temperature", icon: Thermometer },
  { key: "pressure", label: "Pressure", icon: Gauge },
  { key: "motor_current", label: "Motor current", icon: Zap },
  { key: "vibration", label: "Vibration", icon: Waves },
  { key: "cycle_time", label: "Cycle time", icon: Activity },
];

function dataStatusTone(status: DataStatus): StatusTone {
  switch (status) {
    case "ok":
      return "ok";
    case "partial":
    case "stale":
      return "warning";
    case "bad_quality":
      return "critical";
    case "unavailable":
    case "no_data":
    default:
      return "neutral";
  }
}

function severityTone(severity: AlertSeverity): StatusTone {
  switch (severity) {
    case "critical":
    case "high":
      return "critical";
    case "medium":
      return "warning";
    case "low":
      return "info";
    default:
      return "neutral";
  }
}

function formatMetric(metric: ProductionMetric | undefined): string {
  if (!metric || metric.value === null) {
    return "No data";
  }
  const value = Math.abs(metric.value) >= 100 ? metric.value.toFixed(0) : metric.value.toFixed(2);
  return metric.unit ? `${value} ${metric.unit}` : value;
}

function formatValue(value: number | null, unit: string | null): string {
  if (value === null) {
    return "No data";
  }
  const text = Math.abs(value) >= 100 ? value.toFixed(0) : value.toFixed(2);
  return unit ? `${text} ${unit}` : text;
}

function TrendChart({ series }: { series: TrendSeries }) {
  const points = series.points;
  const values = points
    .map((point) => point.value)
    .filter((value): value is number => value !== null);
  if (values.length === 0) {
    return (
      <div className="flex h-48 items-center justify-center border border-dashed text-sm text-muted-foreground">
        No readings exist for this series and range.
      </div>
    );
  }
  const width = 720;
  const height = 190;
  const paddingX = 24;
  const paddingY = 22;
  const min = Math.min(...values, 0);
  const max = Math.max(...values, 1);
  const span = max - min || 1;
  const xFor = (index: number) =>
    paddingX + (index / Math.max(points.length - 1, 1)) * (width - paddingX * 2);
  const yFor = (value: number) =>
    height - paddingY - ((value - min) / span) * (height - paddingY * 2);
  const segments: string[] = [];
  let current = "";
  points.forEach((point, index) => {
    if (point.value === null) {
      if (current) {
        segments.push(current);
        current = "";
      }
      return;
    }
    const command = current ? "L" : "M";
    current = `${current} ${command} ${xFor(index).toFixed(1)} ${yFor(point.value).toFixed(1)}`;
  });
  if (current) {
    segments.push(current);
  }
  return (
    <div className="space-y-3">
      <svg
        viewBox={`0 0 ${width} ${height}`}
        role="img"
        aria-label={`${series.label} trend`}
        className="h-52 w-full overflow-visible"
      >
        {[0, 0.5, 1].map((fraction) => {
          const y = paddingY + fraction * (height - paddingY * 2);
          return (
            <line
              key={fraction}
              x1={paddingX}
              x2={width - paddingX}
              y1={y}
              y2={y}
              stroke="currentColor"
              className="text-border"
              strokeDasharray="3 4"
            />
          );
        })}
        {segments.map((segment, index) => (
          <path
            key={index}
            d={segment.trim()}
            fill="none"
            stroke="currentColor"
            className="text-primary"
            strokeWidth="2.5"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        ))}
        {points.map((point, index) =>
          point.value === null ? null : (
            <circle
              key={`${point.bucket_start}-${index}`}
              cx={xFor(index)}
              cy={yFor(point.value)}
              r="3"
              className="fill-primary"
            >
              <title>{`${point.label}: ${formatValue(point.value, series.unit)}`}</title>
            </circle>
          ),
        )}
      </svg>
      <div className="flex flex-wrap items-center justify-between gap-2 font-mono text-[10px] uppercase tracking-[0.1em] text-muted-foreground">
        <span>{points[0]?.label ?? "No bucket"}</span>
        <span>
          {series.aggregation} · {series.unit ?? "no unit"} · {series.status.replaceAll("_", " ")}
        </span>
        <span>{points[points.length - 1]?.label ?? "No bucket"}</span>
      </div>
    </div>
  );
}

function MachineDialog({ machine, onClose }: { machine: MachineMonitor; onClose: () => void }) {
  return (
    <Dialog
      open
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
      title={machine.name}
      description={`${machine.code} · ${machine.production_line_name ?? "Unassigned line"}`}
      footer={<Button onClick={onClose}>Close</Button>}
    >
      <div className="flex flex-wrap items-center justify-between gap-3 border-b pb-4">
        <StatusLabel status={machine.status} />
        <StatusIndicator
          tone={dataStatusTone(machine.data_status)}
          label={machine.data_status.replaceAll("_", " ")}
        />
      </div>
      <dl className="mt-5 grid grid-cols-2 gap-4">
        <KeyValue label="Asset code">{machine.code}</KeyValue>
        <KeyValue label="Machine type">{machine.machine_type}</KeyValue>
        <KeyValue label="Last source reading">{formatDate(machine.last_updated)}</KeyValue>
        <KeyValue label="Quality">
          {Object.entries(machine.quality_summary)
            .filter(([, count]) => count > 0)
            .map(([key, count]) => `${key} ${count}`)
            .join(" · ") || "No mapped readings"}
        </KeyValue>
      </dl>
      {machine.data_detail ? (
        <p className="mt-4 border-l-2 border-warning/50 pl-3 text-xs leading-5 text-muted-foreground">
          {machine.data_detail}
        </p>
      ) : null}
      <div className="mt-6 divide-y border">
        {machine.readings.length === 0 ? (
          <p className="px-4 py-8 text-center text-sm text-muted-foreground">
            No tags are mapped to this machine.
          </p>
        ) : (
          machine.readings.map((reading) => (
            <div key={reading.tag_id} className="flex flex-wrap items-center justify-between gap-3 px-4 py-3">
              <div>
                <p className="text-sm font-medium">{reading.tag_name}</p>
                <p className="mt-1 font-mono text-[9px] uppercase tracking-[0.1em] text-muted-foreground">
                  {reading.tag_key} · {reading.metric} · {reading.source ?? "unknown source"}
                </p>
              </div>
              <div className="text-right">
                <p className="font-mono text-sm">{formatMetric(reading)}</p>
                <p className="mt-1 font-mono text-[9px] uppercase tracking-[0.1em] text-muted-foreground">
                  {reading.quality} · {formatRelative(reading.recorded_at)}
                </p>
              </div>
            </div>
          ))
        )}
      </div>
    </Dialog>
  );
}

function ReportDialog({ report, onClose }: { report: ProductionReport; onClose: () => void }) {
  return (
    <Dialog
      open
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
      title={report.title}
      description={`${report.report_type.replaceAll("_", " ")} · ${formatDate(report.generated_at)}`}
      footer={<Button onClick={onClose}>Close</Button>}
    >
      <div className="space-y-4">
        <dl className="grid grid-cols-2 gap-4">
          <KeyValue label="Period start">{formatDate(report.period_start)}</KeyValue>
          <KeyValue label="Period end">{formatDate(report.period_end)}</KeyValue>
          <KeyValue label="Status">{report.status}</KeyValue>
          <KeyValue label="Evidence">
            {String((report.payload_json.data_status as string | undefined) ?? "see payload")}
          </KeyValue>
        </dl>
        <pre className="max-h-[26rem] overflow-auto border bg-muted/30 p-4 font-mono text-[10px] leading-5">
          {JSON.stringify(report.payload_json, null, 2)}
        </pre>
      </div>
    </Dialog>
  );
}

function TargetDialog({
  dashboard,
  onClose,
  onCreated,
}: {
  dashboard: ProductionDashboard;
  onClose: () => void;
  onCreated: () => void;
}) {
  const lines = dashboard.lines;
  const [lineId, setLineId] = useState(lines[0]?.id ?? "");
  const [target, setTarget] = useState("100");
  const mutation = useMutation({
    mutationFn: () =>
      createProductionTarget({
        production_line_id: lineId || undefined,
        metric_key: "production_count",
        period: "daily",
        target_value: Number(target),
        unit: "parts",
      }),
    onSuccess: () => {
      onCreated();
      onClose();
    },
  });
  return (
    <Dialog
      open
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
      title="Set a daily production target"
      description="Targets are tenant-scoped and appear beside actual output. A target is never inferred."
      footer={
        <>
          <Button variant="outline" onClick={onClose}>
            Cancel
          </Button>
          <Button
            onClick={() => mutation.mutate()}
            disabled={mutation.isPending || !lineId || !Number(target)}
          >
            {mutation.isPending ? <LoaderCircle className="animate-spin" /> : null}
            Save target
          </Button>
        </>
      }
    >
      <div className="space-y-4">
        <label className="block text-sm">
          <span className="font-medium">Production line</span>
          <select
            className="mt-2 h-9 w-full border bg-background px-3 text-sm"
            value={lineId}
            onChange={(event) => setLineId(event.target.value)}
          >
            {lines.map((line) => (
              <option key={line.id} value={line.id}>
                {line.name}
              </option>
            ))}
          </select>
        </label>
        <label className="block text-sm">
          <span className="font-medium">Daily target (parts)</span>
          <input
            className="mt-2 h-9 w-full border bg-background px-3 font-mono text-sm"
            inputMode="numeric"
            value={target}
            onChange={(event) => setTarget(event.target.value)}
          />
        </label>
        {mutation.isError ? (
          <p className="text-xs text-destructive">{(mutation.error as Error).message}</p>
        ) : null}
      </div>
    </Dialog>
  );
}

export function ProductionPage() {
  const queryClient = useQueryClient();
  const [lineFilter, setLineFilter] = useState("all");
  const [metric, setMetric] = useState<ProductionMetricKey>("production_count");
  const [granularity, setGranularity] = useState<TrendGranularity>("hour");
  const [selectedMachine, setSelectedMachine] = useState<MachineMonitor | null>(null);
  const [selectedReport, setSelectedReport] = useState<ProductionReport | null>(null);
  const [targetOpen, setTargetOpen] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);

  const dashboardQuery = useQuery({
    queryKey: ["production-dashboard", lineFilter],
    queryFn: () =>
      fetchProductionDashboard({
        production_line_id: lineFilter === "all" ? undefined : lineFilter,
      }),
    retry: false,
  });
  const healthQuery = useQuery({
    queryKey: ["production-health"],
    queryFn: fetchProductionHealth,
    retry: false,
  });
  const alertsQuery = useQuery({
    queryKey: ["production-alerts"],
    queryFn: () => fetchProductionAlerts({ limit: 50 }),
    retry: false,
  });
  const reportsQuery = useQuery({
    queryKey: ["production-reports"],
    queryFn: () => fetchProductionReports(),
    retry: false,
  });
  const targetsQuery = useQuery({
    queryKey: ["production-targets"],
    queryFn: fetchProductionTargets,
    retry: false,
  });
  const trendQuery = useQuery({
    queryKey: ["production-trend", metric, granularity, lineFilter],
    queryFn: () =>
      fetchProductionTrends({
        metric,
        granularity,
        production_line_id: lineFilter === "all" ? undefined : lineFilter,
      }),
    retry: false,
  });

  const invalidateProduction = () => {
    void queryClient.invalidateQueries({ queryKey: ["production-dashboard"] });
    void queryClient.invalidateQueries({ queryKey: ["production-alerts"] });
    void queryClient.invalidateQueries({ queryKey: ["production-health"] });
    void queryClient.invalidateQueries({ queryKey: ["production-targets"] });
    void queryClient.invalidateQueries({ queryKey: ["production-reports"] });
  };

  const evaluateMutation = useMutation({
    mutationFn: evaluateProductionAlerts,
    onSuccess: (result) => {
      setNotice(`Evaluated alerts. ${result.created} new alert${result.created === 1 ? "" : "s"}.`);
      invalidateProduction();
    },
  });
  const acknowledgeMutation = useMutation({
    mutationFn: (alertId: string) => acknowledgeProductionAlert(alertId),
    onSuccess: () => {
      setNotice("Alert acknowledged.");
      invalidateProduction();
    },
  });
  const resolveMutation = useMutation({
    mutationFn: (alertId: string) => resolveProductionAlert(alertId, "Resolved from the production console."),
    onSuccess: () => {
      setNotice("Alert resolved.");
      invalidateProduction();
    },
  });
  const taskMutation = useMutation({
    mutationFn: (alert: ProductionAlert) =>
      createAlertMaintenanceTask(alert.id, { title: `Maintenance: ${alert.title}` }),
    onSuccess: () => {
      setNotice("Maintenance task created and linked to the alert.");
      invalidateProduction();
    },
  });
  const reportMutation = useMutation({
    mutationFn: (reportType: ReportType) => {
      const end = new Date();
      const start = new Date(end.getTime() - 24 * 60 * 60 * 1000);
      return generateProductionReport({
        report_type: reportType,
        period_start: start.toISOString(),
        period_end: end.toISOString(),
        production_line_id: lineFilter === "all" ? undefined : lineFilter,
      });
    },
    onSuccess: (report) => {
      setSelectedReport(report);
      setNotice(`${report.title} generated.`);
      invalidateProduction();
    },
  });

  const dashboard = dashboardQuery.data;
  const alerts = alertsQuery.data ?? dashboard?.active_alerts ?? [];
  const lines = useMemo(() => dashboard?.lines ?? [], [dashboard?.lines]);
  const lineOptions = useMemo(
    () => [{ id: "all", name: "All lines" }, ...lines.map((line) => ({ id: line.id, name: line.name }))],
    [lines],
  );
  const machines = useMemo(() => {
    const items = dashboard?.machines ?? [];
    return lineFilter === "all"
      ? items
      : items.filter((machine) => machine.production_line_id === lineFilter);
  }, [dashboard?.machines, lineFilter]);
  const trendSeries = trendQuery.data?.series[0] ?? null;
  const targets = targetsQuery.data ?? [];
  const reports = reportsQuery.data ?? [];

  if (dashboardQuery.isLoading) {
    return <LoadingState label="Loading production intelligence" rows={6} />;
  }
  if (dashboardQuery.isError) {
    return (
      <ErrorState
        title="Production intelligence is unavailable"
        description={(dashboardQuery.error as Error).message}
        onRetry={() => void dashboardQuery.refetch()}
      />
    );
  }
  if (!dashboard) {
    return (
      <EmptyState
        title="No production data yet"
        description="Connect a historian or add industrial tags to start monitoring production."
        icon={Factory}
      />
    );
  }

  const health = healthQuery.data;
  const openAlerts = alerts.filter((alert) => alert.status === "open" || alert.status === "acknowledged");

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Workspace / Production intelligence"
        title="Production intelligence"
        description="Machine monitoring, production analytics, industrial alerts and evidence-based reports. Values come from mapped telemetry; missing data is shown as missing, never inferred."
        meta={
          <>
            <StatusIndicator
              tone={dataStatusTone(health?.data_status ?? dashboard.lines[0]?.data_status ?? "no_data")}
              label={`Data ${(health?.data_status ?? "no_data").replaceAll("_", " ")}`}
            />
            <span className="font-mono text-[10px] uppercase tracking-[0.1em] text-muted-foreground">
              {formatDate(dashboard.period_start)} → {formatDate(dashboard.period_end)}
            </span>
            {health ? (
              <span className="font-mono text-[10px] uppercase tracking-[0.1em] text-muted-foreground">
                {health.machine_count} assets · {health.tag_count} tags · {health.readings_last_hour} readings / h
              </span>
            ) : null}
          </>
        }
        actions={
          <>
            <Button variant="outline" asChild>
              <Link to="/copilot">
                <Sparkles aria-hidden="true" />
                Ask Copilot
              </Link>
            </Button>
            <Button
              variant="outline"
              onClick={() => evaluateMutation.mutate()}
              disabled={evaluateMutation.isPending}
            >
              {evaluateMutation.isPending ? <LoaderCircle className="animate-spin" /> : <RefreshCw aria-hidden="true" />}
              Evaluate alerts
            </Button>
            <Button onClick={() => setTargetOpen(true)}>
              <Gauge aria-hidden="true" />
              Set target
            </Button>
          </>
        }
      />

      {notice ? (
        <div className="flex items-center justify-between gap-3 border border-primary/25 bg-primary/5 px-4 py-3 text-sm">
          <span className="flex items-center gap-2">
            <CheckCircle2 className="size-4 text-primary" aria-hidden="true" />
            {notice}
          </span>
          <Button variant="ghost" size="sm" onClick={() => setNotice(null)}>
            Dismiss
          </Button>
        </div>
      ) : null}

      <MetricStrip
        metrics={dashboard.kpis.map((kpi) => ({
          label: kpi.label,
          value: kpi.display_value,
          detail: kpi.detail ?? undefined,
          tone:
            kpi.tone === "ok" || kpi.tone === "warning" || kpi.tone === "critical" || kpi.tone === "info"
              ? kpi.tone
              : "neutral",
        }))}
      />

      <div className="grid gap-6 xl:grid-cols-[1.35fr_1fr]">
        <Panel>
          <div className="border-b px-4 py-4 sm:px-5">
            <SectionHeading
              title="Production trend"
              description="Output, temperature, pressure, current, vibration and cycle time over the selected range."
              action={
                <StatusIndicator
                  tone={dataStatusTone(trendSeries?.status ?? "no_data")}
                  label={(trendSeries?.status ?? "no_data").replaceAll("_", " ")}
                />
              }
            />
            <div className="mt-4 flex flex-wrap gap-2">
              <select
                aria-label="Production line"
                className="h-8 border bg-background px-2 text-xs"
                value={lineFilter}
                onChange={(event) => setLineFilter(event.target.value)}
              >
                {lineOptions.map((line) => (
                  <option key={line.id} value={line.id}>
                    {line.name}
                  </option>
                ))}
              </select>
              <select
                aria-label="Production metric"
                className="h-8 border bg-background px-2 text-xs"
                value={metric}
                onChange={(event) => setMetric(event.target.value as ProductionMetricKey)}
              >
                {METRIC_OPTIONS.map((option) => (
                  <option key={option.value} value={option.value}>
                    {option.label}
                  </option>
                ))}
              </select>
              <select
                aria-label="Trend granularity"
                className="h-8 border bg-background px-2 text-xs"
                value={granularity}
                onChange={(event) => setGranularity(event.target.value as TrendGranularity)}
              >
                {GRANULARITY_OPTIONS.map((option) => (
                  <option key={option.value} value={option.value}>
                    {option.label}
                  </option>
                ))}
              </select>
            </div>
          </div>
          <div className="px-4 py-4 sm:px-5">
            {trendQuery.isLoading ? <LoadingState label="Loading trend" rows={2} /> : null}
            {trendQuery.isError ? (
              <p className="py-10 text-center text-sm text-muted-foreground">
                {(trendQuery.error as Error).message}
              </p>
            ) : null}
            {trendSeries ? (
              <>
                <div className="mb-4 flex flex-wrap items-end justify-between gap-3">
                  <div>
                    <p className="text-sm font-medium">{trendSeries.label}</p>
                    <p className="mt-1 font-mono text-[10px] uppercase tracking-[0.1em] text-muted-foreground">
                      {trendSeries.points.filter((point) => point.value !== null).length} buckets with readings
                    </p>
                  </div>
                  {trendSeries.detail ? (
                    <p className="max-w-sm text-right text-xs text-muted-foreground">{trendSeries.detail}</p>
                  ) : null}
                </div>
                <TrendChart series={trendSeries} />
              </>
            ) : null}
            {!trendQuery.isLoading && !trendSeries ? (
              <p className="py-10 text-center text-sm text-muted-foreground">
                No trend is available for this metric.
              </p>
            ) : null}
          </div>
        </Panel>

        <Panel>
          <div className="border-b px-4 py-4">
            <SectionHeading
              title="Line performance"
              description="Actual output, target and utilization. Utilization stays unavailable without reliable downtime events."
            />
          </div>
          <div className="divide-y">
            {lines.length === 0 ? (
              <EmptyState title="No production lines" description="Add a production line and map machines to it." />
            ) : (
              lines.map((line) => (
                <div key={line.id} className="px-4 py-4">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <p className="text-sm font-medium">{line.name}</p>
                      <p className="mt-1 font-mono text-[9px] uppercase tracking-[0.1em] text-muted-foreground">
                        {line.code} · {line.site ?? "No site"} · {line.running_count}/{line.machine_count} running
                      </p>
                    </div>
                    <div className="flex items-center gap-3">
                      {line.active_alerts > 0 ? (
                        <Badge variant="warning">{line.active_alerts} alerts</Badge>
                      ) : null}
                      <StatusIndicator tone={dataStatusTone(line.data_status)} label={line.data_status.replaceAll("_", " ")} />
                    </div>
                  </div>
                  <div className="mt-4 grid grid-cols-2 gap-4">
                    <KeyValue label="Actual output">{formatValue(line.output.value, line.output.unit)}</KeyValue>
                    <KeyValue label="Target">
                      {line.output.target_value === null
                        ? "No target"
                        : formatValue(line.output.target_value, line.output.unit)}
                    </KeyValue>
                    <KeyValue label="Achievement">
                      {line.output.achievement_percent === null
                        ? "Not available"
                        : `${line.output.achievement_percent.toFixed(1)}%`}
                    </KeyValue>
                    <KeyValue label="Downtime">{formatValue(line.downtime.value, line.downtime.unit)}</KeyValue>
                  </div>
                  {line.output.achievement_percent !== null ? (
                    <ProgressBar
                      className="mt-3"
                      value={line.output.achievement_percent}
                      tone={line.output.achievement_percent >= 100 ? "success" : line.output.achievement_percent >= 75 ? "warning" : "destructive"}
                      label={`${line.name} target achievement`}
                    />
                  ) : null}
                  <p className="mt-3 text-xs leading-5 text-muted-foreground">
                    {line.output.detail ?? line.utilization.detail ?? "Output is aggregated from mapped production-count tags."}
                  </p>
                </div>
              ))
            )}
          </div>
        </Panel>
      </div>

      <div className="grid gap-6 xl:grid-cols-[1.35fr_1fr]">
        <Panel>
          <div className="border-b px-4 py-4 sm:px-5">
            <SectionHeading
              title="Machine monitoring"
              description="Latest source readings by machine. Click an asset to inspect every mapped tag."
              action={<StatusIndicator tone="ok" label={`${machines.length} assets`} />}
            />
          </div>
          <div className="divide-y">
            {machines.length === 0 ? (
              <EmptyState title="No machines in this scope" description="Map a machine to the selected line." icon={Factory} />
            ) : (
              machines.map((machine) => (
                <button
                  key={machine.id}
                  type="button"
                  onClick={() => setSelectedMachine(machine)}
                  className="w-full px-4 py-4 text-left transition-colors hover:bg-muted/40 sm:px-5"
                >
                  <div className="flex flex-wrap items-center justify-between gap-3">
                    <div className="flex min-w-0 items-center gap-3">
                      <span className="flex size-8 items-center justify-center border bg-background">
                        <Factory className="size-3.5 text-muted-foreground" aria-hidden="true" />
                      </span>
                      <div className="min-w-0">
                        <p className="truncate text-sm font-medium">{machine.name}</p>
                        <p className="font-mono text-[9px] uppercase tracking-[0.1em] text-muted-foreground">
                          {machine.code} · {machine.production_line_name ?? "Unassigned"} · {machine.machine_type}
                        </p>
                      </div>
                    </div>
                    <div className="flex flex-wrap items-center gap-3">
                      <StatusIndicator tone={dataStatusTone(machine.data_status)} label={machine.data_status.replaceAll("_", " ")} />
                      <StatusLabel status={machine.status} />
                      <ArrowUpRight className="size-3.5 text-muted-foreground" aria-hidden="true" />
                    </div>
                  </div>
                  <div className="mt-3 grid grid-cols-2 gap-2 sm:grid-cols-5">
                    {KEY_METRICS.map(({ key, label, icon: Icon }) => {
                      const reading = machine.metrics[key];
                      return (
                        <div key={key} className="border bg-muted/20 px-2.5 py-2">
                          <p className="flex items-center gap-1 font-mono text-[8px] uppercase tracking-[0.1em] text-muted-foreground">
                            <Icon className="size-3" aria-hidden="true" />
                            {label}
                          </p>
                          <p className={cn("mt-1 font-mono text-xs", reading?.value === null || !reading ? "text-muted-foreground" : "text-foreground")}>
                            {formatMetric(reading)}
                          </p>
                        </div>
                      );
                    })}
                  </div>
                  <p className="mt-2 font-mono text-[9px] uppercase tracking-[0.1em] text-muted-foreground">
                    Last reading {formatRelative(machine.last_updated)}
                    {machine.data_detail ? ` · ${machine.data_detail}` : ""}
                  </p>
                </button>
              ))
            )}
          </div>
        </Panel>

        <div className="space-y-6">
          <Panel>
            <div className="border-b px-4 py-4">
              <SectionHeading
                title="Industrial alerts"
                description="Thresholds, ML anomalies, quality problems, stale readings and operational rules."
                action={
                  <StatusIndicator
                    tone={openAlerts.length > 0 ? "critical" : "ok"}
                    label={`${openAlerts.length} open`}
                  />
                }
              />
            </div>
            <div className="max-h-[32rem] divide-y overflow-auto">
              {alerts.length === 0 ? (
                <EmptyState
                  title="No industrial alerts"
                  description="Evaluate alerts to check current thresholds, ML findings and data freshness."
                  icon={AlertTriangle}
                />
              ) : (
                alerts.slice(0, 20).map((alert) => (
                  <div key={alert.id} className="px-4 py-3">
                    <div className="flex items-start justify-between gap-3">
                      <div className="min-w-0">
                        <p className="text-sm font-medium leading-5">{alert.title}</p>
                        <p className="mt-1 font-mono text-[9px] uppercase tracking-[0.1em] text-muted-foreground">
                          {alert.alert_type.replaceAll("_", " ")} · {alert.machine_name ?? "No asset"} ·{" "}
                          {formatRelative(alert.detected_at)}
                        </p>
                      </div>
                      <StatusIndicator tone={severityTone(alert.severity)} label={alert.severity} />
                    </div>
                    <div className="mt-2 flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
                      {alert.observed_value !== null ? (
                        <span className="font-mono">
                          Observed {alert.observed_value}
                          {alert.unit ? ` ${alert.unit}` : ""}
                        </span>
                      ) : null}
                      {alert.threshold_value !== null ? (
                        <span className="font-mono">
                          Threshold {alert.threshold_value}
                          {alert.unit ? ` ${alert.unit}` : ""}
                        </span>
                      ) : null}
                      <Badge variant={alert.status === "resolved" ? "success" : alert.status === "acknowledged" ? "secondary" : "outline"}>
                        {alert.status}
                      </Badge>
                    </div>
                    {alert.description ? (
                      <p className="mt-2 text-xs leading-5 text-muted-foreground">{alert.description}</p>
                    ) : null}
                    <div className="mt-2 flex flex-wrap gap-1.5">
                      {alert.status === "open" ? (
                        <Button
                          variant="outline"
                          size="sm"
                          onClick={() => acknowledgeMutation.mutate(alert.id)}
                          disabled={acknowledgeMutation.isPending}
                        >
                          Acknowledge
                        </Button>
                      ) : null}
                      {alert.status !== "resolved" ? (
                        <Button
                          variant="outline"
                          size="sm"
                          onClick={() => resolveMutation.mutate(alert.id)}
                          disabled={resolveMutation.isPending}
                        >
                          Resolve
                        </Button>
                      ) : null}
                      {!alert.maintenance_task_id ? (
                        <Button
                          variant="ghost"
                          size="sm"
                          onClick={() => taskMutation.mutate(alert)}
                          disabled={taskMutation.isPending}
                        >
                          <ClipboardList aria-hidden="true" />
                          Maintenance task
                        </Button>
                      ) : (
                        <Badge variant="success">Task linked</Badge>
                      )}
                    </div>
                  </div>
                ))
              )}
            </div>
          </Panel>

          <Panel>
            <div className="border-b px-4 py-4">
              <SectionHeading title="Data health" description="Freshness and quality of the source telemetry." />
            </div>
            <div className="grid grid-cols-2 gap-4 px-4 py-4">
              <KeyValue label="Lines">{health?.line_count ?? lines.length}</KeyValue>
              <KeyValue label="Machines">{health?.machine_count ?? machines.length}</KeyValue>
              <KeyValue label="Tags">{health?.tag_count ?? "n/a"}</KeyValue>
              <KeyValue label="Readings last hour">{health?.readings_last_hour ?? "n/a"}</KeyValue>
              <KeyValue label="Stale tags">{health?.stale_tag_count ?? "n/a"}</KeyValue>
              <KeyValue label="Open alerts">{health?.open_alert_count ?? openAlerts.length}</KeyValue>
            </div>
            <p className="border-t px-4 py-3 text-xs leading-5 text-muted-foreground">
              {health?.detail ?? "No freshness warnings were reported for the mapped tags."}
            </p>
          </Panel>
        </div>
      </div>

      <div className="grid gap-6 xl:grid-cols-[1.35fr_1fr]">
        <Panel>
          <div className="border-b px-4 py-4 sm:px-5">
            <SectionHeading
              title="Production reports"
              description="Reports preserve the evidence and the limitations of the source data."
              action={<ClipboardList className="size-4 text-muted-foreground" aria-hidden="true" />}
            />
            <div className="mt-3 flex flex-wrap gap-2">
              {REPORT_OPTIONS.map((option) => (
                <Button
                  key={option.value}
                  variant="outline"
                  size="sm"
                  onClick={() => reportMutation.mutate(option.value)}
                  disabled={reportMutation.isPending}
                >
                  {reportMutation.isPending ? <LoaderCircle className="animate-spin" /> : null}
                  {option.label}
                </Button>
              ))}
            </div>
            {reportMutation.isError ? (
              <p className="mt-2 text-xs text-destructive">{(reportMutation.error as Error).message}</p>
            ) : null}
          </div>
          <div className="divide-y">
            {reports.length === 0 ? (
              <EmptyState title="No reports yet" description="Generate a report from the buttons above." icon={ClipboardList} />
            ) : (
              reports.map((report) => (
                <button
                  key={report.id}
                  type="button"
                  onClick={() => setSelectedReport(report)}
                  className="flex w-full flex-wrap items-center justify-between gap-3 px-4 py-3 text-left transition-colors hover:bg-muted/40 sm:px-5"
                >
                  <div>
                    <p className="text-sm font-medium">{report.title}</p>
                    <p className="mt-1 font-mono text-[9px] uppercase tracking-[0.1em] text-muted-foreground">
                      {report.report_type.replaceAll("_", " ")} · {formatDate(report.generated_at)}
                    </p>
                  </div>
                  <div className="flex items-center gap-2">
                    <Badge variant="outline">{report.status}</Badge>
                    <ArrowUpRight className="size-3.5 text-muted-foreground" aria-hidden="true" />
                  </div>
                </button>
              ))
            )}
          </div>
        </Panel>

        <Panel>
          <div className="border-b px-4 py-4">
            <SectionHeading title="Targets" description="Configured target versus actual output." />
          </div>
          <div className="divide-y">
            {targets.length === 0 ? (
              <EmptyState title="No targets configured" description="Set a daily target to compare actual output." icon={Gauge} />
            ) : (
              targets.map((target) => (
                <div key={target.id} className="flex items-center justify-between gap-3 px-4 py-3">
                  <div>
                    <p className="text-sm font-medium">
                      {target.metric_key.replaceAll("_", " ")} · {target.period}
                    </p>
                    <p className="mt-1 font-mono text-[9px] uppercase tracking-[0.1em] text-muted-foreground">
                      {target.production_line_id ? "Line target" : "Machine target"}
                      {target.shift_code ? ` · ${target.shift_code}` : ""}
                    </p>
                  </div>
                  <p className="font-mono text-sm">
                    {target.target_value}
                    {target.unit ? ` ${target.unit}` : ""}
                  </p>
                </div>
              ))
            )}
          </div>
          <div className="border-t px-4 py-3">
            <p className="text-xs leading-5 text-muted-foreground">
              Targets are explicit tenant records. When no target exists, achievement is shown as unavailable.
            </p>
          </div>
        </Panel>
      </div>

      {selectedMachine ? <MachineDialog machine={selectedMachine} onClose={() => setSelectedMachine(null)} /> : null}
      {selectedReport ? <ReportDialog report={selectedReport} onClose={() => setSelectedReport(null)} /> : null}
      {targetOpen ? (
        <TargetDialog
          dashboard={dashboard}
          onClose={() => setTargetOpen(false)}
          onCreated={() => {
            setNotice("Production target saved.");
            invalidateProduction();
          }}
        />
      ) : null}
    </div>
  );
}
