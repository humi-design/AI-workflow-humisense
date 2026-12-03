import { useQuery } from "@tanstack/react-query";
import { Layers, LockKeyhole, PlugZap } from "lucide-react";

import { ModuleGrid } from "@/components/module-grid";
import {
  Card,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { fetchServiceMeta, systemKeys } from "@/lib/api/health";
import { FALLBACK_MODULES } from "@/lib/modules";

const PRINCIPLES = [
  {
    icon: Layers,
    title: "Modular monolith",
    description:
      "One deployable API with hard internal boundaries. Modules can be extracted later without changing callers.",
  },
  {
    icon: LockKeyhole,
    title: "Tenant isolation",
    description:
      "Identity and organization scope come from verified credentials, never from request headers.",
  },
  {
    icon: PlugZap,
    title: "Contract first",
    description:
      "Providers, connectors, agents, workflows and memory are protocols today and implementations next.",
  },
];

export function ModulesPage() {
  const metaQuery = useQuery({
    queryKey: systemKeys.meta,
    queryFn: fetchServiceMeta,
    staleTime: 5 * 60_000,
  });
  const modules = metaQuery.data?.modules ?? [...FALLBACK_MODULES];

  return (
    <div className="flex flex-col gap-8">
      <section>
        <p className="text-xs font-semibold uppercase tracking-[0.22em] text-primary">
          Architecture
        </p>
        <h2 className="mt-2 text-3xl font-semibold tracking-tight">Platform modules</h2>
        <p className="mt-3 max-w-2xl text-sm leading-relaxed text-muted-foreground">
          The backend is organised as a modular monolith. Each module owns its contracts; the
          API layer only coordinates them. The list below is served by the running API at
          <span className="font-mono text-foreground"> /api/v1/meta</span>.
        </p>
      </section>

      <section className="grid gap-4 md:grid-cols-3">
        {PRINCIPLES.map((principle) => (
          <Card key={principle.title}>
            <CardHeader>
              <span className="flex size-9 items-center justify-center rounded-lg bg-primary/10 text-primary">
                <principle.icon className="size-4" aria-hidden="true" />
              </span>
              <CardTitle className="text-base">{principle.title}</CardTitle>
              <CardDescription>{principle.description}</CardDescription>
            </CardHeader>
          </Card>
        ))}
      </section>

      <section>
        <ModuleGrid modules={modules} />
      </section>
    </div>
  );
}
