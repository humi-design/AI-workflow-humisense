import { Database, FlaskConical, Radio } from "lucide-react";

import type { DataSource } from "@/lib/hooks/use-workspace-data";
import { cn } from "@/lib/utils";

const SOURCE_META = {
  demo: {
    label: "Demo data",
    description: "Illustrative UI data. It is not production data.",
    icon: FlaskConical,
    className: "border-warning/30 bg-warning/10 text-warning-foreground dark:text-warning",
  },
  live: {
    label: "Live API",
    description: "Data is coming from the authenticated Humisense API.",
    icon: Radio,
    className: "border-success/30 bg-success/10 text-success",
  },
  "demo-fallback": {
    label: "Demo fallback",
    description: "The live API did not respond. The shell is showing demo data.",
    icon: Database,
    className: "border-destructive/30 bg-destructive/10 text-destructive",
  },
} as const;

export function SourceBadge({
  source,
  className,
}: {
  source: DataSource;
  className?: string;
}) {
  const meta = SOURCE_META[source];
  const Icon = meta.icon;
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 rounded-sm border px-2 py-1 font-mono text-[10px] font-medium uppercase tracking-[0.12em]",
        meta.className,
        className,
      )}
      title={meta.description}
    >
      <Icon className="size-3" aria-hidden="true" />
      {meta.label}
    </span>
  );
}

export function SourceNote({ source }: { source: DataSource }) {
  return <span className="text-xs text-muted-foreground">{SOURCE_META[source].description}</span>;
}
