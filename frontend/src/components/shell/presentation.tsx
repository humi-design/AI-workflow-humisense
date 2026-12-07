import type { ReactNode } from "react";

import { StatusIndicator, statusToneFor, type StatusTone } from "@/components/shell/status-indicator";
import { Badge } from "@/components/ui/badge";
import type { WorkItemPriority } from "@/lib/domain-types";
import { cn } from "@/lib/utils";

export function SectionHeading({
  title,
  description,
  action,
  className,
}: {
  title: string;
  description?: string;
  action?: ReactNode;
  className?: string;
}) {
  return (
    <div className={cn("flex items-start justify-between gap-4", className)}>
      <div>
        <h2 className="font-display text-lg font-semibold tracking-[-0.02em]">{title}</h2>
        {description ? <p className="mt-1 text-xs leading-5 text-muted-foreground">{description}</p> : null}
      </div>
      {action ? <div className="shrink-0">{action}</div> : null}
    </div>
  );
}

export function Panel({ children, className }: { children: ReactNode; className?: string }) {
  return <section className={cn("border bg-card", className)}>{children}</section>;
}

export interface Metric {
  label: string;
  value: string;
  detail?: string;
  tone?: StatusTone;
}

export function MetricStrip({ metrics, className }: { metrics: Metric[]; className?: string }) {
  return (
    <div className={cn("grid grid-cols-2 border-y bg-card/50 lg:grid-cols-4", className)}>
      {metrics.map((metric, index) => (
        <div
          key={metric.label}
          className={cn(
            "px-4 py-4 sm:px-5",
            index % 2 === 1 && "border-l",
            index >= 2 && "border-t lg:border-t-0",
            index > 0 && "lg:border-l",
          )}
        >
          <p className="font-mono text-[9px] uppercase tracking-[0.14em] text-muted-foreground">{metric.label}</p>
          <div className="mt-2 flex items-baseline gap-2">
            <p className="font-display text-2xl font-semibold leading-none tracking-[-0.04em]">{metric.value}</p>
            {metric.tone ? <StatusIndicator tone={metric.tone} label="" compact /> : null}
          </div>
          {metric.detail ? <p className="mt-2 text-xs leading-4 text-muted-foreground">{metric.detail}</p> : null}
        </div>
      ))}
    </div>
  );
}

export function StatusLabel({ status, className }: { status: string; className?: string }) {
  return (
    <StatusIndicator
      tone={statusToneFor(status)}
      label={status.replaceAll("_", " ")}
      className={className}
    />
  );
}

export function PriorityLabel({ priority }: { priority: WorkItemPriority }) {
  const variant =
    priority === "urgent" ? "destructive" : priority === "high" ? "warning" : priority === "normal" ? "secondary" : "outline";
  return (
    <Badge variant={variant} className="rounded-sm px-1.5 py-0 font-mono text-[9px] uppercase tracking-[0.1em]">
      {priority}
    </Badge>
  );
}

export function RiskLabel({ risk }: { risk: "low" | "medium" | "high" }) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 font-mono text-[9px] uppercase tracking-[0.12em]",
        risk === "high" ? "text-destructive" : risk === "medium" ? "text-warning-foreground dark:text-warning" : "text-muted-foreground",
      )}
    >
      <span
        className={cn(
          "size-1.5 rounded-full",
          risk === "high" ? "bg-destructive" : risk === "medium" ? "bg-warning" : "bg-muted-foreground/50",
        )}
        aria-hidden="true"
      />
      {risk} risk
    </span>
  );
}

export function ProgressBar({
  value,
  tone = "primary",
  className,
  label,
}: {
  value: number;
  tone?: "primary" | "success" | "warning" | "destructive";
  className?: string;
  label?: string;
}) {
  const safe = Math.max(0, Math.min(100, value));
  return (
    <div
      className={cn("h-1.5 w-full overflow-hidden bg-muted", className)}
      role="progressbar"
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={safe}
      aria-label={label}
    >
      <div
        className={cn(
          "h-full transition-[width]",
          tone === "success" ? "bg-success" : tone === "warning" ? "bg-warning" : tone === "destructive" ? "bg-destructive" : "bg-primary",
        )}
        style={{ width: `${safe}%` }}
      />
    </div>
  );
}

export function KeyValue({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div>
      <dt className="font-mono text-[9px] uppercase tracking-[0.12em] text-muted-foreground">{label}</dt>
      <dd className="mt-1 text-sm">{children}</dd>
    </div>
  );
}
