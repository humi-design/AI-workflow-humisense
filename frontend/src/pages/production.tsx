import { ArrowUpRight, Factory, Sparkles, TriangleAlert } from "lucide-react";
import { useQuery } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { Link } from "react-router-dom";

import { useShell } from "@/components/layout/shell-context";
import { Dialog } from "@/components/shell/dialog";
import { FilterBar, FilterSelect } from "@/components/shell/filter-bar";
import { PageHeader } from "@/components/shell/page-header";
import {
  KeyValue,
  MetricStrip,
  Panel,
  SectionHeading,
  StatusLabel,
} from "@/components/shell/presentation";
import { SourceBadge, SourceNote } from "@/components/shell/source-badge";
import { StatusIndicator } from "@/components/shell/status-indicator";
import { Button } from "@/components/ui/button";
import type { Machine } from "@/lib/domain-types";
import { fetchMlModels } from "@/lib/api/ai";
import { useProduction } from "@/lib/hooks/use-workspace-data";
import { cn } from "@/lib/utils";

const STATUS_OPTIONS = [
  { value: "all", label: "All machine states" },
  { value: "running", label: "Running" },
  { value: "idle", label: "Idle" },
  { value: "maintenance", label: "Maintenance" },
  { value: "fault", label: "Fault" },
  { value: "offline", label: "Offline" },
];

function MachineDialog({ machine, lineName, onClose }: { machine: Machine; lineName: string; onClose: () => void }) {
  const { openCompanion } = useShell();
  return (
    <Dialog
      open
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
      title={machine.name}
      description={`${machine.code} · ${lineName}`}
      footer={
        <>
          <Button
            variant="outline"
            onClick={() => {
              onClose();
              openCompanion(`${machine.name} (${machine.code})`);
            }}
          >
            <Sparkles aria-hidden="true" />
            Ask Copilot
          </Button>
          <Button onClick={onClose}>Close</Button>
        </>
      }
    >
      <div className="flex items-center justify-between gap-3 border-b pb-4">
        <StatusLabel status={machine.status} />
        <span className="font-mono text-[10px] uppercase tracking-[0.1em] text-muted-foreground">
          {machine.machineType}
        </span>
      </div>
      <div className="mt-5 grid gap-5 sm:grid-cols-2">
        <dl className="grid grid-cols-2 gap-4">
          <KeyValue label="Asset code">{machine.code}</KeyValue>
          <KeyValue label="Line">{lineName}</KeyValue>
          <KeyValue label="Type">{machine.machineType}</KeyValue>
          <KeyValue label="State">{machine.status}</KeyValue>
        </dl>
      </div>
    </Dialog>
  );
}

export function ProductionPage() {
  const production = useProduction();
  const modelsQuery = useQuery({ queryKey: ["ml-models"], queryFn: fetchMlModels, retry: false });
  const [lineFilter, setLineFilter] = useState("all");
  const [statusFilter, setStatusFilter] = useState("all");
  const [selected, setSelected] = useState<{ machine: Machine; lineName: string } | null>(null);

  const lines = production.data.lines;
  const anomalies = production.data.anomalies;
  const allMachines = lines.flatMap((line) => line.machines);
  const running = allMachines.filter((machine) => machine.status === "running").length;
  const faulted = allMachines.filter((machine) => machine.status === "fault").length;
  const visibleLines = lineFilter === "all" ? lines : lines.filter((line) => line.id === lineFilter);
  const activeFilters = [lineFilter !== "all", statusFilter !== "all"].filter(Boolean).length;

  const lineOptions = useMemo(
    () => [{ value: "all", label: "All lines" }, ...lines.map((line) => ({ value: line.id, label: line.name }))],
    [lines],
  );

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Workspace / Production"
        title="Production overview"
        description="A live view of line health, asset state and the signals that require a human decision. No charts unless a trend needs one."
        meta={
          <>
            <SourceBadge source={production.source} />
            <SourceNote source={production.source} />
            <span className="flex items-center gap-1.5 font-mono text-[10px] uppercase tracking-[0.1em] text-muted-foreground">
              <Factory className="size-3.5" aria-hidden="true" />
              {lines.length} lines · {allMachines.length} assets
            </span>
          </>
        }
        actions={
          <>
            <Button asChild variant="outline">
              <Link to="/inbox">
                Production signals
                <ArrowUpRight aria-hidden="true" />
              </Link>
            </Button>
            <Button onClick={() => setStatusFilter("fault")} variant="outline">
              <TriangleAlert aria-hidden="true" />
              Show faults
            </Button>
          </>
        }
      />

      <MetricStrip
        metrics={[
          { label: "Lines active", value: `${lines.filter((line) => line.status === "active").length}/${lines.length}`, detail: "All scheduled lines", tone: "ok" },
          { label: "Machines running", value: `${running}/${allMachines.length}`, detail: `${allMachines.length - running} need attention`, tone: running === allMachines.length ? "ok" : "warning" },
          { label: "Assets in fault", value: String(faulted), detail: "Require maintenance review", tone: faulted > 0 ? "critical" : "ok" },
          { label: "Open anomalies", value: String(anomalies.length), detail: `${anomalies.filter((anomaly) => anomaly.severity === "critical").length} critical`, tone: anomalies.length > 0 ? "critical" : "ok" },
        ]}
      />

      <div className="grid gap-6 xl:grid-cols-[1.5fr_1fr]">
        <Panel>
          <div className="border-b px-4 py-4 sm:px-5">
            <SectionHeading
              title="Asset hierarchy"
              description="Lines, machines and the current operating state."
              action={<StatusIndicator tone="ok" label="Telemetry connected" />}
            />
            <FilterBar
              className="mt-4 pb-0"
              onReset={() => {
                setLineFilter("all");
                setStatusFilter("all");
              }}
              activeCount={activeFilters}
            >
              <FilterSelect value={lineFilter} onChange={setLineFilter} options={lineOptions} label="Filter by line" />
              <FilterSelect value={statusFilter} onChange={setStatusFilter} options={STATUS_OPTIONS} label="Filter by machine state" />
            </FilterBar>
          </div>
          <div className="divide-y">
            {visibleLines.map((line) => {
              const machines = line.machines.filter((machine) => statusFilter === "all" || machine.status === statusFilter);
              return (
                <section key={line.id}>
                  <div className="flex flex-wrap items-center justify-between gap-3 bg-muted/30 px-4 py-3 sm:px-5">
                    <div className="flex items-center gap-3">
                      <span className="flex size-7 items-center justify-center border bg-background">
                        <Factory className="size-3.5 text-muted-foreground" aria-hidden="true" />
                      </span>
                      <div>
                        <p className="text-sm font-medium">{line.name}</p>
                        <p className="text-[11px] text-muted-foreground">{line.product}</p>
                      </div>
                    </div>
                    <div className="flex items-center gap-4">
                      <StatusLabel status={line.status} />
                      <span className="font-mono text-[10px] text-muted-foreground">
                        {line.machines.filter((machine) => machine.status === "running").length}/{line.machines.length} running
                      </span>
                    </div>
                  </div>
                  {machines.length === 0 ? (
                    <p className="px-5 py-6 text-sm text-muted-foreground">No machines match this state.</p>
                  ) : (
                    machines.map((machine) => (
                      <button
                        key={machine.id}
                        type="button"
                        onClick={() => setSelected({ machine, lineName: line.name })}
                        className="flex w-full flex-wrap items-center justify-between gap-3 border-t border-border/60 px-4 py-3 text-left transition-colors first:border-t-0 hover:bg-muted/40 sm:px-5"
                      >
                        <div className="flex min-w-0 items-center gap-3">
                          <span
                            className={cn(
                              "size-1.5 shrink-0 rounded-full",
                              machine.status === "running" ? "bg-success" : machine.status === "fault" ? "bg-destructive" : machine.status === "maintenance" ? "bg-warning" : "bg-muted-foreground/50",
                            )}
                            aria-hidden="true"
                          />
                          <span className="min-w-0">
                            <span className="block text-sm font-medium">{machine.name}</span>
                            <span className="block font-mono text-[9px] uppercase tracking-[0.1em] text-muted-foreground">
                              {machine.code} · {machine.machineType}
                            </span>
                          </span>
                        </div>
                        <div className="flex items-center gap-4">
                          <StatusLabel status={machine.status} />

                          <ArrowUpRight className="size-3.5 text-muted-foreground" aria-hidden="true" />
                        </div>
                      </button>
                    ))
                  )}
                </section>
              );
            })}
          </div>
        </Panel>

        <div className="space-y-6">
          <Panel>
            <div className="border-b px-4 py-4">
              <SectionHeading
                title="Anomalies"
                description="Signals that crossed a threshold or broke a baseline."
                action={<StatusIndicator tone={anomalies.length > 0 ? "critical" : "ok"} label={`${anomalies.length} open`} />}
              />
            </div>
            <div className="divide-y">
              {anomalies.slice(0, 4).map((anomaly) => (
                <div key={anomaly.id} className="flex gap-3 px-4 py-4">
                  <span
                    className={cn(
                      "mt-0.5 flex size-7 shrink-0 items-center justify-center border",
                      anomaly.severity === "critical"
                        ? "border-destructive/25 bg-destructive/10 text-destructive"
                        : "border-warning/25 bg-warning/10 text-warning-foreground dark:text-warning",
                    )}
                  >
                    <TriangleAlert className="size-3.5" aria-hidden="true" />
                  </span>
                  <div className="min-w-0">
                    <p className="text-sm font-medium leading-5">{anomaly.title}</p>
                    <p className="mt-1 text-xs leading-5 text-muted-foreground">{anomaly.detail}</p>
                    <p className="mt-2 font-mono text-[9px] uppercase tracking-[0.1em] text-muted-foreground">
                      {anomaly.source} · {anomaly.time}
                    </p>
                  </div>
                </div>
              ))}
              {anomalies.length === 0 ? (
                <p className="px-4 py-10 text-center text-sm text-muted-foreground">No open anomalies.</p>
              ) : null}
            </div>
          </Panel>

        </div>
      </div>

      <Panel>
        <div className="border-b px-4 py-4 sm:px-5">
          <SectionHeading title="ML models" description="Statistical baselines and anomaly detectors trained on tenant readings." action={<Sparkles className="size-4 text-muted-foreground" aria-hidden="true" />} />
        </div>
        <div className="divide-y">
          {modelsQuery.data?.slice(0, 8).map((model) => (
            <div key={model.id} className="flex flex-wrap items-center justify-between gap-3 px-4 py-3 sm:px-5">
              <div>
                <p className="text-sm font-medium">{model.name}</p>
                <p className="mt-1 font-mono text-[10px] text-muted-foreground">{model.model_type} · v{model.version} · {model.training_row_count} rows</p>
              </div>
              <StatusLabel status={model.status} />
            </div>
          ))}
          {modelsQuery.data?.length === 0 ? <p className="px-4 py-8 text-center text-sm text-muted-foreground">No ML models trained yet.</p> : null}
          {modelsQuery.isError ? <p className="px-4 py-8 text-center text-sm text-muted-foreground">ML models are unavailable.</p> : null}
        </div>
      </Panel>

      {selected ? (
        <MachineDialog
          machine={selected.machine}
          lineName={selected.lineName}
          onClose={() => setSelected(null)}
        />
      ) : null}
    </div>
  );
}
