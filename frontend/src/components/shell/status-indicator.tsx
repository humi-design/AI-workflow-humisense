/* eslint-disable react-refresh/only-export-components */
import { cn } from "@/lib/utils";

export type StatusTone = "ok" | "warning" | "critical" | "info" | "neutral" | "ai";

const TONE_CLASSES: Record<StatusTone, { dot: string; text: string; ring: string }> = {
  ok: {
    dot: "bg-success",
    text: "text-success",
    ring: "bg-success/15",
  },
  warning: {
    dot: "bg-warning",
    text: "text-warning-foreground dark:text-warning",
    ring: "bg-warning/15",
  },
  critical: {
    dot: "bg-destructive",
    text: "text-destructive",
    ring: "bg-destructive/15",
  },
  info: {
    dot: "bg-chart-3",
    text: "text-chart-3",
    ring: "bg-chart-3/15",
  },
  neutral: {
    dot: "bg-muted-foreground/50",
    text: "text-muted-foreground",
    ring: "bg-muted",
  },
  ai: {
    dot: "bg-primary",
    text: "text-primary",
    ring: "bg-primary/15",
  },
};

export function StatusIndicator({
  tone = "neutral",
  label,
  className,
  compact = false,
}: {
  tone?: StatusTone;
  label: string;
  className?: string;
  compact?: boolean;
}) {
  const classes = TONE_CLASSES[tone];
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 whitespace-nowrap font-mono text-[10px] font-medium uppercase tracking-[0.12em]",
        classes.text,
        className,
      )}
    >
      <span className={cn("size-1.5 rounded-full", classes.dot)} aria-hidden="true" />
      {compact ? null : label}
      {compact ? <span className="sr-only">{label}</span> : null}
    </span>
  );
}

export function StatusDot({ tone = "neutral", className }: { tone?: StatusTone; className?: string }) {
  return (
    <span
      className={cn("inline-block size-1.5 rounded-full", TONE_CLASSES[tone].dot, className)}
      aria-hidden="true"
    />
  );
}

export function statusToneFor(value: string): StatusTone {
  switch (value) {
    case "running":
    case "active":
    case "completed":
    case "ok":
    case "approved":
    case "success":
    case "verified":
      return "ok";
    case "in_progress":
    case "ai_working":
    case "awaiting_approval":
    case "maintenance":
    case "warning":
    case "outdated":
      return "warning";
    case "blocked":
    case "fault":
    case "critical":
    case "failed":
    case "rejected":
    case "error":
    case "incorrect":
      return "critical";
    case "new":
    case "triaged":
    case "idle":
    case "unverified":
      return "info";
    default:
      return "neutral";
  }
}
