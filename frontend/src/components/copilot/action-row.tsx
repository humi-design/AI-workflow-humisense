import { Check, X } from "lucide-react";

import { StatusIndicator } from "@/components/shell/status-indicator";
import { Button } from "@/components/ui/button";
import type { CopilotAction } from "@/lib/api/copilot";
import { formatRelative } from "@/lib/format";

const TERMINAL_ACTION_STATES = new Set(["completed", "rejected", "cancelled", "failed", "expired"]);

function statusTone(status: string): "ok" | "warning" | "critical" | "neutral" | "ai" {
  if (["completed", "approved"].includes(status)) return "ok";
  if (["pending_approval", "draft", "executing"].includes(status)) return "warning";
  if (["rejected", "failed", "expired"].includes(status)) return "critical";
  if (status === "open") return "ai";
  return "neutral";
}

export function ActionRow({
  action,
  onMutate,
  busy,
}: {
  action: CopilotAction;
  onMutate: (id: string, operation: "submit" | "approve" | "reject" | "execute") => void;
  busy: boolean;
}) {
  return (
    <li className="border-b px-4 py-3 last:border-b-0">
      <div className="flex items-start justify-between gap-2">
        <div>
          <p className="text-xs font-medium">{action.title}</p>
          <p className="mt-1 font-mono text-[9px] uppercase tracking-[0.08em] text-muted-foreground">
            {action.action_type.replaceAll("_", " ")} · {action.priority} · {formatRelative(action.created_at)}
          </p>
        </div>
        <StatusIndicator tone={statusTone(action.status)} label={action.status} />
      </div>
      {action.rejection_reason ? (
        <p className="mt-2 text-xs text-destructive">{action.rejection_reason}</p>
      ) : null}
      <div className="mt-2 flex flex-wrap gap-2">
        {action.status === "draft" ? (
          <Button size="sm" variant="outline" disabled={busy} onClick={() => onMutate(action.id, "submit")}>
            Submit for approval
          </Button>
        ) : null}
        {action.status === "pending_approval" ? (
          <>
            <Button size="sm" disabled={busy} onClick={() => onMutate(action.id, "approve")}>
              <Check aria-hidden="true" />Approve
            </Button>
            <Button size="sm" variant="outline" disabled={busy} onClick={() => onMutate(action.id, "reject")}>
              <X aria-hidden="true" />Reject
            </Button>
          </>
        ) : null}
        {action.status === "approved" ? (
          <Button size="sm" disabled={busy} onClick={() => onMutate(action.id, "execute")}>
            Execute internal record
          </Button>
        ) : null}
        {TERMINAL_ACTION_STATES.has(action.status) ? null : (
          <span className="self-center font-mono text-[9px] text-muted-foreground">human approval required</span>
        )}
      </div>
    </li>
  );
}
