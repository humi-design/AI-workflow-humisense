import { useQuery } from "@tanstack/react-query";
import { ArrowRight, Cable, Network, ShieldCheck, Sparkles } from "lucide-react";
import { Link } from "react-router-dom";

import { ModuleGrid } from "@/components/module-grid";
import { SystemStatusCard } from "@/components/system-status-card";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { fetchHealthSummary, fetchServiceMeta, systemKeys } from "@/lib/api/health";
import { FALLBACK_MODULES } from "@/lib/modules";

const PILLARS = [
  {
    icon: ShieldCheck,
    title: "Multi-tenant by design",
    description:
      "Organizations are the tenant boundary. Repositories require an explicit organization scope on every call.",
  },
  {
    icon: Sparkles,
    title: "Provider-independent AI",
    description:
      "One LLM contract with registry-selected OpenAI, Anthropic Claude and Groq providers. No vendor lock-in.",
  },
  {
    icon: Cable,
    title: "Deployment ready",
    description:
      "Static frontend, Python API, MySQL 8 and cron tasks. Built to fit a cPanel-style host without Kubernetes.",
  },
];

const PIPELINE = [
  { label: "Connectors", hint: "OT, MQTT, ERP" },
  { label: "Intelligence", hint: "signals to insight" },
  { label: "Agents", hint: "reasoning" },
  { label: "Workflows", hint: "orchestration" },
  { label: "Memory", hint: "organizational recall" },
];

export function DashboardPage() {
  const healthQuery = useQuery({
    queryKey: systemKeys.health,
    queryFn: fetchHealthSummary,
    refetchInterval: 30_000,
  });
  const metaQuery = useQuery({
    queryKey: systemKeys.meta,
    queryFn: fetchServiceMeta,
    staleTime: 5 * 60_000,
  });

  return (
    <div className="flex flex-col gap-8">
      <section className="flex flex-col gap-4 md:flex-row md:items-end md:justify-between">
        <div>
          <p className="text-xs font-semibold uppercase tracking-[0.22em] text-primary">
            Humisense Brain
          </p>
          <h2 className="mt-2 text-3xl font-semibold tracking-tight sm:text-4xl">
            Industrial intelligence, composed.
          </h2>
          <p className="mt-3 max-w-2xl text-sm leading-relaxed text-muted-foreground">
            The operating system for connected operations. This release establishes the
            platform foundation: a hardened API, tenant-aware data layer, provider-neutral AI
            gateway and a typed web console.
          </p>
        </div>
        <Button asChild variant="outline">
          <Link to="/modules">
            Explore modules
            <ArrowRight aria-hidden="true" />
          </Link>
        </Button>
      </section>

      <SystemStatusCard
        health={healthQuery.data}
        meta={metaQuery.data}
        isLoading={healthQuery.isLoading}
        error={healthQuery.error?.message ?? null}
        onRefresh={() => {
          void healthQuery.refetch();
          void metaQuery.refetch();
        }}
        isRefreshing={healthQuery.isFetching}
      />

      <section className="grid gap-4 md:grid-cols-3">
        {PILLARS.map((pillar) => (
          <Card key={pillar.title}>
            <CardHeader>
              <span className="flex size-9 items-center justify-center rounded-lg bg-primary/10 text-primary">
                <pillar.icon className="size-4" aria-hidden="true" />
              </span>
              <CardTitle className="text-base">{pillar.title}</CardTitle>
              <CardDescription>{pillar.description}</CardDescription>
            </CardHeader>
          </Card>
        ))}
      </section>

      <section>
        <div className="mb-4 flex items-end justify-between gap-4">
          <div>
            <h3 className="text-lg font-semibold tracking-tight">Platform modules</h3>
            <p className="text-sm text-muted-foreground">
              Every module exists as a contract-first skeleton, ready for implementation.
            </p>
          </div>
          <Button asChild variant="ghost" size="sm">
            <Link to="/modules">
              View all
              <ArrowRight aria-hidden="true" />
            </Link>
          </Button>
        </div>
        <ModuleGrid modules={(metaQuery.data?.modules ?? [...FALLBACK_MODULES]).slice(0, 6)} />
      </section>

      <section>
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-base">
              <Network className="size-4 text-primary" aria-hidden="true" />
              Request flow
            </CardTitle>
            <CardDescription>
              How signals become decisions inside a single tenant boundary.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <ol className="flex flex-col gap-3 md:flex-row md:items-center">
              {PIPELINE.map((step, index) => (
                <li key={step.label} className="flex flex-1 items-center gap-3">
                  <span className="flex size-7 shrink-0 items-center justify-center rounded-full border text-xs font-semibold">
                    {index + 1}
                  </span>
                  <span>
                    <span className="block text-sm font-medium">{step.label}</span>
                    <span className="block text-xs text-muted-foreground">{step.hint}</span>
                  </span>
                  {index < PIPELINE.length - 1 ? (
                    <ArrowRight
                      className="ml-auto hidden size-4 text-muted-foreground md:block"
                      aria-hidden="true"
                    />
                  ) : null}
                </li>
              ))}
            </ol>
          </CardContent>
        </Card>
      </section>
    </div>
  );
}
