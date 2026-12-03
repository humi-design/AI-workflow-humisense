import { Activity, Database, RefreshCw, Server, Timer, TriangleAlert } from "lucide-react";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardAction,
  CardContent,
  CardDescription,
  CardFooter,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Separator } from "@/components/ui/separator";
import { Skeleton } from "@/components/ui/skeleton";
import { formatLatency, formatTimestamp, formatUptime } from "@/lib/format";
import type { HealthSummaryResponse, ServiceMeta } from "@/lib/api/types";

interface SystemStatusCardProps {
  health?: HealthSummaryResponse;
  meta?: ServiceMeta;
  isLoading: boolean;
  error: string | null;
  onRefresh: () => void;
  isRefreshing?: boolean;
}

function StatusBadge({ error, health }: Pick<SystemStatusCardProps, "error" | "health">) {
  if (error) {
    return <Badge variant="destructive">Unreachable</Badge>;
  }
  if (!health) {
    return <Badge variant="secondary">Checking</Badge>;
  }
  return health.status === "ok" ? (
    <Badge variant="success">Operational</Badge>
  ) : (
    <Badge variant="warning">Degraded</Badge>
  );
}

export function SystemStatusCard({
  health,
  meta,
  isLoading,
  error,
  onRefresh,
  isRefreshing = false,
}: SystemStatusCardProps) {
  const database = health?.checks.database;
  const serviceName = meta?.name ?? health?.service ?? "Humisense Brain API";

  return (
    <Card className="overflow-hidden">
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <Activity className="size-4 text-primary" aria-hidden="true" />
          System status
        </CardTitle>
        <CardDescription>Live view of the API process and its dependencies.</CardDescription>
        <CardAction className="flex items-center gap-2">
          <StatusBadge error={error} health={health} />
          <Button
            variant="outline"
            size="sm"
            onClick={onRefresh}
            disabled={isRefreshing}
            aria-label="Refresh system status"
          >
            <RefreshCw className={isRefreshing ? "animate-spin" : undefined} aria-hidden="true" />
            Refresh
          </Button>
        </CardAction>
      </CardHeader>

      <CardContent>
        {error ? (
          <Alert variant="destructive">
            <TriangleAlert aria-hidden="true" />
            <AlertTitle>Status unavailable</AlertTitle>
            <AlertDescription>{error}</AlertDescription>
          </Alert>
        ) : isLoading || !health ? (
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4" aria-busy="true">
            {Array.from({ length: 4 }).map((_, index) => (
              <div key={index} className="space-y-2 rounded-lg border p-4">
                <Skeleton className="h-4 w-24" />
                <Skeleton className="h-7 w-20" />
              </div>
            ))}
          </div>
        ) : (
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <StatusMetric
              icon={<Server className="size-4" aria-hidden="true" />}
              label="API"
              value={health.status === "ok" ? "Online" : "Degraded"}
              hint={serviceName}
            />
            <StatusMetric
              icon={<Database className="size-4" aria-hidden="true" />}
              label="MySQL"
              value={database?.status === "ok" ? "Connected" : "Unavailable"}
              hint={formatLatency(database?.latency_ms)}
              tone={database?.status === "ok" ? "success" : "destructive"}
            />
            <StatusMetric
              icon={<Activity className="size-4" aria-hidden="true" />}
              label="Environment"
              value={health.environment}
              hint={`v${meta?.version ?? health.version}`}
            />
            <StatusMetric
              icon={<Timer className="size-4" aria-hidden="true" />}
              label="Uptime"
              value={formatUptime(health.uptime_seconds)}
              hint="since last restart"
            />
          </div>
        )}
      </CardContent>

      <Separator />
      <CardFooter className="justify-between gap-2 text-xs text-muted-foreground">
        <span>Last checked {formatTimestamp(health?.timestamp)}</span>
        <span className="font-mono">{meta?.api_prefix ?? "/api/v1"}</span>
      </CardFooter>
    </Card>
  );
}

function StatusMetric({
  icon,
  label,
  value,
  hint,
  tone = "default",
}: {
  icon: React.ReactNode;
  label: string;
  value: string;
  hint?: string;
  tone?: "default" | "success" | "destructive";
}) {
  return (
    <div className="rounded-lg border bg-background/60 p-4">
      <div className="flex items-center gap-2 text-xs font-medium uppercase tracking-wide text-muted-foreground">
        {icon}
        {label}
      </div>
      <p
        className={
          tone === "success"
            ? "mt-2 text-lg font-semibold text-success"
            : tone === "destructive"
              ? "mt-2 text-lg font-semibold text-destructive"
              : "mt-2 text-lg font-semibold"
        }
      >
        {value}
      </p>
      {hint ? <p className="mt-1 text-xs text-muted-foreground">{hint}</p> : null}
    </div>
  );
}
