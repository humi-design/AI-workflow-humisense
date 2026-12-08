import { AlertTriangle, Plus } from "lucide-react";

import { StatusIndicator } from "@/components/shell/status-indicator";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import type {
  CopilotEvidence,
  CopilotInvestigation,
  CopilotMessage,
  CopilotRecommendation,
} from "@/lib/api/copilot";
import { formatRelative } from "@/lib/format";
import { cn } from "@/lib/utils";

function statusTone(status: string): "ok" | "warning" | "critical" | "neutral" | "ai" {
  if (["completed", "approved", "available"].includes(status)) return "ok";
  if (["pending_approval", "draft", "executing", "no_data", "degraded"].includes(status)) return "warning";
  if (["rejected", "failed", "expired", "unavailable"].includes(status)) return "critical";
  if (["running", "open"].includes(status)) return "ai";
  return "neutral";
}

function sourceLabel(value: string): string {
  return value.replaceAll("_", " ");
}

export function MessageBubble({ message }: { message: CopilotMessage }) {
  const isUser = message.role === "user";
  return (
    <div className={cn("flex", isUser ? "justify-end" : "justify-start")}>
      <div
        className={cn(
          "max-w-[85%] border px-4 py-3 text-sm leading-6",
          isUser ? "border-primary/20 bg-primary/5" : "bg-card",
        )}
      >
        <div className="mb-1 flex items-center gap-2 font-mono text-[9px] uppercase tracking-[0.12em] text-muted-foreground">
          <span>{isUser ? "You" : "Copilot"}</span>
          <span>·</span>
          <span>{formatRelative(message.created_at)}</span>
        </div>
        <p className="whitespace-pre-wrap">{message.content}</p>
      </div>
    </div>
  );
}

function EvidenceRow({ evidence }: { evidence: CopilotEvidence }) {
  const title =
    (evidence.details?.title as string | undefined) ??
    (evidence.details?.model_name as string | undefined) ??
    evidence.source_id ??
    evidence.evidence_id;
  return (
    <li className="border-b px-4 py-3 last:border-b-0">
      <div className="flex flex-wrap items-center gap-2">
        <Badge variant="outline" className="rounded-sm px-1.5 py-0 font-mono text-[9px] uppercase tracking-[0.08em]">
          {sourceLabel(evidence.source_type)}
        </Badge>
        <span className="text-xs font-medium">{title}</span>
        {evidence.synthetic ? (
          <Badge variant="warning" className="rounded-sm px-1.5 py-0 font-mono text-[9px] uppercase">synthetic</Badge>
        ) : null}
        {evidence.timestamp ? (
          <span className="font-mono text-[9px] text-muted-foreground">{formatRelative(evidence.timestamp)}</span>
        ) : null}
      </div>
      {evidence.observed_text ? (
        <p className="mt-2 line-clamp-4 text-xs leading-5 text-muted-foreground">{evidence.observed_text}</p>
      ) : null}
      <p className="mt-2 font-mono text-[9px] uppercase tracking-[0.08em] text-muted-foreground">
        {evidence.evidence_id}
        {evidence.quality ? ` · quality ${evidence.quality}` : ""}
        {evidence.limitations ? ` · ${evidence.limitations}` : ""}
      </p>
    </li>
  );
}

export function InvestigationView({
  investigation,
  onDraftAction,
  drafting,
}: {
  investigation: CopilotInvestigation;
  onDraftAction: (recommendation: CopilotRecommendation) => void;
  drafting: boolean;
}) {
  return (
    <div className="mt-3 border bg-background/60">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b px-4 py-3">
        <div className="flex flex-wrap items-center gap-3">
          <StatusIndicator tone={statusTone(investigation.status)} label={investigation.status} />
          <span className="font-mono text-[9px] uppercase tracking-[0.1em] text-muted-foreground">
            confidence {investigation.confidence}
          </span>
          <span className="font-mono text-[9px] uppercase tracking-[0.1em] text-muted-foreground">
            {investigation.model_provider ? `${investigation.model_provider} · ${investigation.model_name}` : "deterministic fallback"}
          </span>
          {investigation.synthetic ? (
            <Badge variant="warning" className="rounded-sm px-1.5 py-0 font-mono text-[9px] uppercase">synthetic data</Badge>
          ) : null}
        </div>
        <span className="font-mono text-[9px] text-muted-foreground">{investigation.evidence.length} evidence records</span>
      </div>

      <div className="space-y-4 px-4 py-4">
        {investigation.observed_facts.length ? (
          <section>
            <h4 className="eyebrow text-muted-foreground">Observed facts</h4>
            <ul className="mt-2 space-y-2">
              {investigation.observed_facts.map((fact, index) => (
                <li key={`${fact.statement}-${index}`} className="text-xs leading-5">
                  {fact.statement}
                  {fact.evidence_ids.length ? (
                    <span className="ml-1 font-mono text-[9px] text-muted-foreground">[{fact.evidence_ids.join(", ")}]</span>
                  ) : null}
                </li>
              ))}
            </ul>
          </section>
        ) : null}

        {investigation.hypotheses.length ? (
          <section>
            <h4 className="eyebrow text-muted-foreground">Hypotheses, not conclusions</h4>
            <ul className="mt-2 space-y-2">
              {investigation.hypotheses.map((hypothesis, index) => (
                <li key={`${hypothesis.statement}-${index}`} className="text-xs leading-5">
                  {hypothesis.statement}
                  <span className="ml-1 font-mono text-[9px] text-muted-foreground">
                    [{hypothesis.evidence_ids.join(", ")}] · {hypothesis.confidence}
                  </span>
                </li>
              ))}
            </ul>
          </section>
        ) : null}

        {investigation.recommended_checks.length ? (
          <section>
            <h4 className="eyebrow text-muted-foreground">Safe checks</h4>
            <ul className="mt-2 space-y-2">
              {investigation.recommended_checks.map((check, index) => (
                <li key={`${check.check}-${index}`} className="text-xs leading-5">
                  {check.check}
                  <span className="ml-1 text-muted-foreground">{check.reason}</span>
                </li>
              ))}
            </ul>
          </section>
        ) : null}

        {investigation.unknowns.length || investigation.limitations.length ? (
          <section className="border border-warning/25 bg-warning/5 px-3 py-3">
            <h4 className="eyebrow flex items-center gap-1.5 text-warning-foreground dark:text-warning">
              <AlertTriangle className="size-3" aria-hidden="true" /> Limits of this answer
            </h4>
            <ul className="mt-2 space-y-1.5 text-xs leading-5 text-muted-foreground">
              {[...investigation.unknowns, ...investigation.limitations].map((item, index) => (
                <li key={`${item}-${index}`}>{item}</li>
              ))}
            </ul>
          </section>
        ) : null}

        {investigation.recommendations.length ? (
          <section>
            <h4 className="eyebrow text-muted-foreground">Recommended next steps</h4>
            <ul className="mt-2 space-y-2">
              {investigation.recommendations.map((recommendation) => (
                <li key={recommendation.id} className="border px-3 py-3">
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div>
                      <p className="text-xs font-medium">{recommendation.title}</p>
                      <p className="mt-1 text-xs leading-5 text-muted-foreground">{recommendation.reason}</p>
                      <p className="mt-1 font-mono text-[9px] uppercase tracking-[0.08em] text-muted-foreground">
                        {recommendation.priority} · {recommendation.confidence_note}
                      </p>
                    </div>
                    <Button size="sm" variant="outline" disabled={drafting} onClick={() => onDraftAction(recommendation)}>
                      <Plus aria-hidden="true" />Draft action
                    </Button>
                  </div>
                </li>
              ))}
            </ul>
          </section>
        ) : null}

        <details className="border-t pt-3">
          <summary className="cursor-pointer font-mono text-[9px] uppercase tracking-[0.1em] text-muted-foreground">
            Evidence · {investigation.evidence.length}
          </summary>
          <ul className="mt-2">
            {investigation.evidence.map((evidence) => (
              <EvidenceRow key={evidence.evidence_id} evidence={evidence} />
            ))}
          </ul>
        </details>
      </div>
    </div>
  );
}
