import { Database, Radio } from "lucide-react";

import type { DataSource } from "@/lib/hooks/use-workspace-data";
import { cn } from "@/lib/utils";

const SOURCE_META = {
  live: {
    label: "Live API",
    description: "Data is coming from the authenticated Humisense API.",
    icon: Radio,
    className: "border-success/30 bg-success/10 text-success",
  },
  offline: {
    label: "Not connected",
    description: "Sign in to load tenant-scoped data from the Humisense API.",
    icon: Database,
    className: "border-border bg-muted/40 text-muted-foreground",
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
