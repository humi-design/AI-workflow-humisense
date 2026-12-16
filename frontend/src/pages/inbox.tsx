import {
  AlertTriangle,
  Bot,
  Check,
  CheckCircle2,
  Clock,
  FileText,
  Inbox,
  MessageSquare,
  Plus,
  RefreshCw,
  ShieldCheck,
  Sparkles,
  UserRound,
  X,
} from "lucide-react";
import { useEffect, useMemo, useState, type FormEvent, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link, useSearchParams } from "react-router-dom";

import { useShell } from "@/components/layout/shell-context";
import { Dialog } from "@/components/shell/dialog";
import { FilterBar, FilterSelect, SearchField } from "@/components/shell/filter-bar";
import { PageHeader } from "@/components/shell/page-header";
import {
  KeyValue,
  Panel,
  PriorityLabel,
  SectionHeading,
  StatusLabel,
} from "@/components/shell/presentation";
import { SourceBadge } from "@/components/shell/source-badge";
import { StatusIndicator } from "@/components/shell/status-indicator";
import { Button } from "@/components/ui/button";
import type {
  ApiInboxDetail,
  ApiInboxItem,
  InboxCategory,
  InboxItemType,
  InboxSort,
} from "@/lib/api/inbox";
import { fetchEmployees } from "@/lib/api/people";
import { formatRelative } from "@/lib/format";
import {
  useAddInboxComment,
  useAssignInboxItem,
  useCreateInboxItem,
  useInbox,
  useInboxDetail,
  useReopenInboxItem,
  useResolveInboxItem,
  useSetInboxPriority,
  useSetInboxStatus,
} from "@/lib/hooks/use-inbox";
import { useDecideApproval } from "@/lib/hooks/use-workspace-data";
import type { WorkItemPriority } from "@/lib/domain-types";
import { useAuth } from "@/providers/auth-provider";
import { cn } from "@/lib/utils";

const CATEGORY_OPTIONS: Array<{ value: InboxCategory; label: string }> = [
  { value: "all", label: "All work" },
  { value: "needs_attention", label: "Needs attention" },
  { value: "my_tasks", label: "My tasks" },
  { value: "ai_working", label: "AI working" },
  { value: "ai_partially_completed", label: "AI partial" },
  { value: "ai_completed", label: "AI completed" },
  { value: "awaiting_approval", label: "Awaiting approval" },
  { value: "waiting_on_others", label: "Waiting on others" },
  { value: "industrial_alerts", label: "Industrial alerts" },
  { value: "completed", label: "Completed" },
];

const SOURCE_OPTIONS = [
  { value: "all", label: "All sources" },
  { value: "email", label: "Email" },
  { value: "whatsapp_business", label: "WhatsApp Business" },
  { value: "teams", label: "Microsoft Teams" },
  { value: "slack", label: "Slack" },
  { value: "canary", label: "Canary" },
  { value: "erp", label: "ERP" },
  { value: "crm", label: "CRM" },
  { value: "internal_task", label: "Internal task" },
  { value: "ai_task", label: "AI task" },
  { value: "copilot", label: "Copilot investigation" },
  { value: "document", label: "Document" },
  { value: "industrial_alert", label: "Industrial alert" },
  { value: "manual", label: "Manual" },
];

const STATUS_OPTIONS = [
  { value: "all", label: "All statuses" },
  { value: "new", label: "New" },
  { value: "triaged", label: "Triaged" },
  { value: "classified", label: "Classified" },
  { value: "assigned", label: "Assigned" },
  { value: "in_progress", label: "In progress" },
  { value: "ai_working", label: "AI working" },
  { value: "ai_partially_completed", label: "AI partial" },
  { value: "ai_completed", label: "AI completed" },
  { value: "employee_required", label: "Employee required" },
  { value: "blocked", label: "Blocked" },
  { value: "awaiting_approval", label: "Awaiting approval" },
  { value: "approved", label: "Approved" },
  { value: "executing", label: "Executing" },
  { value: "completed", label: "Completed" },
  { value: "rejected", label: "Rejected" },
  { value: "failed", label: "Failed" },
  { value: "cancelled", label: "Cancelled" },
  { value: "open", label: "Open" },
  { value: "acknowledged", label: "Acknowledged" },
  { value: "resolved", label: "Resolved" },
  { value: "dismissed", label: "Dismissed" },
];

const PRIORITY_OPTIONS = [
  { value: "all", label: "All priorities" },
  { value: "urgent", label: "Urgent" },
  { value: "high", label: "High" },
  { value: "normal", label: "Normal" },
  { value: "low", label: "Low" },
];

const SORT_OPTIONS: Array<{ value: InboxSort; label: string }> = [
  { value: "received", label: "Newest received" },
  { value: "updated", label: "Recently updated" },
  { value: "priority", label: "Priority" },
  { value: "due", label: "Due date" },
];

const ITEM_TYPE_META: Record<InboxItemType, { label: string; icon: typeof Inbox }> = {
  work_item: { label: "Work item", icon: Inbox },
  task: { label: "Task", icon: CheckCircle2 },
  anomaly: { label: "Industrial alert", icon: AlertTriangle },
  document: { label: "Document", icon: FileText },
  copilot_investigation: { label: "Copilot investigation", icon: Bot },
};

const PAGE_SIZE = 25;

function sourceOptionsFor(items: ApiInboxItem[]) {
  const seen = new Map(SOURCE_OPTIONS.map((option) => [option.value, option]));
  for (const item of items) {
    if (!seen.has(item.source)) {
      seen.set(item.source, { value: item.source, label: item.source_label });
    }
  }
  return [...seen.values()];
}

function detailPath(item: ApiInboxItem): string {
  return `${item.item_type}:${item.item_id}`;
}

function ItemTypeIcon({ type, className }: { type: InboxItemType; className?: string }) {
  const Icon = ITEM_TYPE_META[type].icon;
  return <Icon className={cn("size-4", className)} aria-hidden="true" />;
}

function NewInboxItemDialog({
  open,
  onOpenChange,
  onCreated,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onCreated: (item: ApiInboxItem) => void;
}) {
  const create = useCreateInboxItem();
  const employees = useQuery({
    queryKey: ["employees", "inbox"],
    queryFn: () => fetchEmployees(),
    retry: false,
  });
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [source, setSource] = useState("manual");
  const [category, setCategory] = useState("Operations");
  const [priority, setPriority] = useState<WorkItemPriority>("normal");
  const [dueAt, setDueAt] = useState("");
  const [assignedEmployeeId, setAssignedEmployeeId] = useState("");
  const [error, setError] = useState<string | null>(null);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setError(null);
    if (!title.trim()) {
      setError("A title is required.");
      return;
    }
    try {
      const created = await create.mutateAsync({
        title: title.trim(),
        description: description.trim() || undefined,
        source,
        priority,
        category: category.trim() || undefined,
        due_at: dueAt ? new Date(dueAt).toISOString() : undefined,
        assigned_employee_id: assignedEmployeeId || undefined,
      });
      onCreated(created);
      setTitle("");
      setDescription("");
      setSource("manual");
      setCategory("Operations");
      setPriority("normal");
      setDueAt("");
      setAssignedEmployeeId("");
      onOpenChange(false);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "The work item could not be created.");
    }
  };

  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title="New work item"
      description="Capture a signal manually. The organization and creator come from your signed session."
      size="lg"
      footer={
        <>
          <Button variant="ghost" onClick={() => onOpenChange(false)}>
            Cancel
          </Button>
          <Button type="submit" form="new-inbox-item-form" disabled={create.isPending}>
            {create.isPending ? "Creating…" : "Create work item"}
          </Button>
        </>
      }
    >
      <form id="new-inbox-item-form" onSubmit={submit} className="space-y-4">
        <label className="block" htmlFor="inbox-title">
          <span className="eyebrow text-muted-foreground">Title</span>
          <input
            id="inbox-title"
            value={title}
            onChange={(event) => setTitle(event.target.value)}
            maxLength={255}
            placeholder="What needs attention?"
            className="mt-2 h-10 w-full border bg-background px-3 text-sm outline-none focus:border-primary"
            autoFocus
          />
        </label>
        <label className="block" htmlFor="inbox-description">
          <span className="eyebrow text-muted-foreground">Description</span>
          <textarea
            id="inbox-description"
            value={description}
            onChange={(event) => setDescription(event.target.value)}
            rows={4}
            placeholder="Add the context a human or agent will need."
            className="mt-2 w-full resize-none border bg-background px-3 py-2 text-sm leading-6 outline-none focus:border-primary"
          />
        </label>
        <div className="grid gap-4 sm:grid-cols-2">
          <label className="block" htmlFor="inbox-source">
            <span className="eyebrow text-muted-foreground">Source</span>
            <select
              id="inbox-source"
              value={source}
              onChange={(event) => setSource(event.target.value)}
              className="mt-2 h-10 w-full border bg-background px-3 text-sm outline-none focus:border-primary"
            >
              {SOURCE_OPTIONS.filter((option) => option.value !== "all").map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </select>
          </label>
          <label className="block" htmlFor="inbox-priority">
            <span className="eyebrow text-muted-foreground">Priority</span>
            <select
              id="inbox-priority"
              value={priority}
              onChange={(event) => setPriority(event.target.value as WorkItemPriority)}
              className="mt-2 h-10 w-full border bg-background px-3 text-sm outline-none focus:border-primary"
            >
              <option value="low">Low</option>
              <option value="normal">Normal</option>
              <option value="high">High</option>
              <option value="urgent">Urgent</option>
            </select>
          </label>
          <label className="block" htmlFor="inbox-category">
            <span className="eyebrow text-muted-foreground">Category</span>
            <input
              id="inbox-category"
              value={category}
              onChange={(event) => setCategory(event.target.value)}
              maxLength={80}
              className="mt-2 h-10 w-full border bg-background px-3 text-sm outline-none focus:border-primary"
            />
          </label>
          <label className="block" htmlFor="inbox-due">
            <span className="eyebrow text-muted-foreground">Due</span>
            <input
              id="inbox-due"
              type="datetime-local"
              value={dueAt}
              onChange={(event) => setDueAt(event.target.value)}
              className="mt-2 h-10 w-full border bg-background px-3 text-sm outline-none focus:border-primary"
            />
          </label>
          <label className="block sm:col-span-2" htmlFor="inbox-assignee">
            <span className="eyebrow text-muted-foreground">Assign to</span>
            <select
              id="inbox-assignee"
              value={assignedEmployeeId}
              onChange={(event) => setAssignedEmployeeId(event.target.value)}
              className="mt-2 h-10 w-full border bg-background px-3 text-sm outline-none focus:border-primary"
            >
              <option value="">Unassigned</option>
              {(employees.data ?? []).map((employee) => (
                <option key={employee.id} value={employee.id}>
                  {employee.first_name} {employee.last_name}
                </option>
              ))}
            </select>
          </label>
        </div>
        {error ? <p className="text-xs leading-5 text-destructive">{error}</p> : null}
        <p className="border-t pt-3 text-[11px] leading-5 text-muted-foreground">
          The item is persisted through <span className="font-mono">POST /inbox/items</span>, audited,
          and routed into the same queue as connected sources.
        </p>
      </form>
    </Dialog>
  );
}

function QueueItem({
  item,
  active,
  onSelect,
}: {
  item: ApiInboxItem;
  active: boolean;
  onSelect: () => void;
}) {
  return (
    <button
      type="button"
      onClick={onSelect}
      aria-current={active ? "true" : undefined}
      className={cn(
        "w-full border-b px-4 py-3 text-left transition-colors last:border-b-0 hover:bg-muted/40",
        active && "bg-primary/5",
      )}
    >
      <div className="flex items-start gap-3">
        <span className="mt-0.5 flex size-8 shrink-0 items-center justify-center border bg-card text-muted-foreground">
          <ItemTypeIcon type={item.item_type} />
        </span>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="font-mono text-[9px] uppercase tracking-[0.12em] text-muted-foreground">
              {ITEM_TYPE_META[item.item_type].label}
            </span>
            <span className="text-muted-foreground/40">·</span>
            <span className="font-mono text-[9px] uppercase tracking-[0.12em] text-muted-foreground">
              {item.source_label}
            </span>
            {item.synthetic ? (
              <span className="border border-warning/40 bg-warning/10 px-1 py-0.5 font-mono text-[8px] uppercase tracking-[0.1em] text-warning-foreground dark:text-warning">
                Simulated
              </span>
            ) : null}
          </div>
          <p className="mt-1 line-clamp-2 text-sm font-medium leading-5">{item.title}</p>
          {item.context ? (
            <p className="mt-0.5 line-clamp-1 text-xs leading-5 text-muted-foreground">{item.context}</p>
          ) : null}
          <div className="mt-2 flex flex-wrap items-center gap-2">
            <PriorityLabel priority={item.priority} />
            <StatusLabel status={item.status} />
            {item.ai_status && item.ai_status !== item.status ? (
              <span className="font-mono text-[9px] uppercase tracking-[0.1em] text-primary">
                AI: {item.ai_status.replaceAll("_", " ")}
              </span>
            ) : null}
            {item.is_overdue ? (
              <span className="inline-flex items-center gap-1 font-mono text-[9px] uppercase tracking-[0.1em] text-destructive">
                <Clock className="size-3" aria-hidden="true" />
                Overdue
              </span>
            ) : null}
          </div>
          <div className="mt-2 flex flex-wrap items-center justify-between gap-2 text-[10px] text-muted-foreground">
            <span className="inline-flex items-center gap-1">
              <UserRound className="size-3" aria-hidden="true" />
              {item.assigned_employee_name ?? "Unassigned"}
            </span>
            <span>{formatRelative(item.received_at)}</span>
          </div>
          <p className="mt-2 text-[11px] leading-5 text-muted-foreground">{item.next_recommended_action}</p>
        </div>
      </div>
    </button>
  );
}

function DetailSection({
  title,
  children,
  action,
}: {
  title: string;
  children: ReactNode;
  action?: ReactNode;
}) {
  return (
    <section className="border-t pt-4">
      <SectionHeading title={title} action={action} />
      <div className="mt-3">{children}</div>
    </section>
  );
}

function EmptyDetail() {
  return (
    <div className="flex h-full min-h-[26rem] flex-col items-center justify-center px-6 py-12 text-center">
      <span className="flex size-12 items-center justify-center border bg-muted/30 text-muted-foreground">
        <Inbox className="size-5" aria-hidden="true" />
      </span>
      <p className="mt-4 font-display text-lg font-semibold">Select an item</p>
      <p className="mt-1 max-w-sm text-sm leading-6 text-muted-foreground">
        Review the source, AI work, approvals and audit trail without leaving the queue.
      </p>
    </div>
  );
}

function ItemDetail({
  detail,
  canWrite,
  canDecide,
  employees,
  onClose,
  onAskCompanion,
  onNotice,
}: {
  detail: ApiInboxDetail;
  canWrite: boolean;
  canDecide: boolean;
  employees: Array<{ id: string; name: string }>;
  onClose: () => void;
  onAskCompanion: () => void;
  onNotice: (message: string) => void;
}) {
  const item = detail.item;
  const assign = useAssignInboxItem();
  const priority = useSetInboxPriority();
  const status = useSetInboxStatus();
  const resolve = useResolveInboxItem();
  const reopen = useReopenInboxItem();
  const comment = useAddInboxComment();
  const decide = useDecideApproval();
  const [nextStatus, setNextStatus] = useState(item.status);
  const [commentBody, setCommentBody] = useState("");
  const [actionError, setActionError] = useState<string | null>(null);

  useEffect(() => {
    setNextStatus(item.status);
  }, [item.status]);

  const run = async (operation: () => Promise<unknown>, success: string) => {
    setActionError(null);
    try {
      await operation();
      onNotice(success);
    } catch (cause) {
      setActionError(cause instanceof Error ? cause.message : "The action could not be completed.");
    }
  };

  const pendingApprovals = detail.approvals.filter((approval) => approval.status === "pending");

  return (
    <div className="space-y-5 px-4 py-4 sm:px-5">
      <header className="flex flex-col gap-3 border-b pb-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-2">
            <span className="inline-flex items-center gap-1.5 border bg-muted/30 px-2 py-1 font-mono text-[9px] uppercase tracking-[0.12em] text-muted-foreground">
              <ItemTypeIcon type={item.item_type} className="size-3" />
              {ITEM_TYPE_META[item.item_type].label}
            </span>
            <span className="font-mono text-[9px] uppercase tracking-[0.12em] text-muted-foreground">
              {item.source_label}
            </span>
            {item.synthetic ? (
              <span className="border border-warning/40 bg-warning/10 px-1.5 py-0.5 font-mono text-[8px] uppercase tracking-[0.1em] text-warning-foreground dark:text-warning">
                Simulated
              </span>
            ) : null}
          </div>
          <button
            type="button"
            onClick={onClose}
            className="flex size-8 items-center justify-center border text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
            aria-label="Close item"
          >
            <X className="size-4" aria-hidden="true" />
          </button>
        </div>
        <div>
          <h2 className="font-display text-xl font-semibold leading-tight tracking-[-0.02em]">
            {item.title}
          </h2>
          {item.context ? (
            <p className="mt-2 whitespace-pre-line text-sm leading-6 text-muted-foreground">
              {item.context}
            </p>
          ) : null}
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <PriorityLabel priority={item.priority} />
          <StatusLabel status={item.status} />
          {item.ai_status ? <StatusLabel status={item.ai_status} /> : null}
          {item.approval_status ? (
            <span className="inline-flex items-center gap-1.5">
              <span className="font-mono text-[9px] uppercase tracking-[0.1em] text-muted-foreground">
                Approval
              </span>
              <StatusLabel status={item.approval_status} />
            </span>
          ) : null}
          {item.is_overdue ? (
            <span className="inline-flex items-center gap-1 font-mono text-[9px] uppercase tracking-[0.1em] text-destructive">
              <Clock className="size-3" aria-hidden="true" />
              Overdue
            </span>
          ) : null}
        </div>
        <div className="border-l-2 border-primary bg-primary/5 px-3 py-2">
          <p className="eyebrow text-primary">Next recommended action</p>
          <p className="mt-1 text-sm leading-6">{item.next_recommended_action}</p>
        </div>
        {actionError ? (
          <p className="border border-destructive/25 bg-destructive/5 px-3 py-2 text-xs leading-5 text-destructive">
            {actionError}
          </p>
        ) : null}
      </header>

      <dl className="grid grid-cols-2 gap-4">
        <KeyValue label="Owner">{item.assigned_employee_name ?? "Unassigned"}</KeyValue>
        <KeyValue label="Received">{formatRelative(item.received_at)}</KeyValue>
        <KeyValue label="Due">{item.due_at ? formatRelative(item.due_at) : "No due date"}</KeyValue>
        <KeyValue label="Original reference">{item.original_source_reference ?? "—"}</KeyValue>
        <KeyValue label="Sender">{item.sender ?? "—"}</KeyValue>
        <KeyValue label="Sender email">{item.sender_email ?? "—"}</KeyValue>
      </dl>

      {canWrite ? (
        <div className="grid gap-3 border-y py-4 sm:grid-cols-2">
          <label className="block" htmlFor="detail-assignee">
            <span className="eyebrow text-muted-foreground">Assign</span>
            <select
              id="detail-assignee"
              value={item.assigned_employee_id ?? ""}
              onChange={(event) =>
                run(
                  () =>
                    assign.mutateAsync({
                      itemType: item.item_type,
                      itemId: item.item_id,
                      assignedEmployeeId: event.target.value || null,
                    }),
                  "Assignment updated.",
                )
              }
              disabled={assign.isPending}
              className="mt-2 h-9 w-full border bg-background px-2 text-sm outline-none focus:border-primary"
            >
              <option value="">Unassigned</option>
              {employees.map((employee) => (
                <option key={employee.id} value={employee.id}>
                  {employee.name}
                </option>
              ))}
            </select>
          </label>
          <label className="block" htmlFor="detail-priority">
            <span className="eyebrow text-muted-foreground">Priority</span>
            <select
              id="detail-priority"
              value={item.priority}
              onChange={(event) =>
                run(
                  () =>
                    priority.mutateAsync({
                      itemType: item.item_type,
                      itemId: item.item_id,
                      priority: event.target.value as WorkItemPriority,
                    }),
                  "Priority updated.",
                )
              }
              disabled={priority.isPending}
              className="mt-2 h-9 w-full border bg-background px-2 text-sm outline-none focus:border-primary"
            >
              <option value="low">Low</option>
              <option value="normal">Normal</option>
              <option value="high">High</option>
              <option value="urgent">Urgent</option>
            </select>
          </label>
          {detail.allowed_statuses.length > 0 ? (
            <div className="sm:col-span-2">
              <span className="eyebrow text-muted-foreground">Status</span>
              <div className="mt-2 flex flex-wrap items-center gap-2">
                <select
                  value={nextStatus}
                  onChange={(event) => setNextStatus(event.target.value)}
                  className="h-9 border bg-background px-2 text-sm outline-none focus:border-primary"
                  aria-label="Next status"
                >
                  {detail.allowed_statuses.map((value) => (
                    <option key={value} value={value}>
                      {value.replaceAll("_", " ")}
                    </option>
                  ))}
                </select>
                <Button
                  size="sm"
                  variant="outline"
                  disabled={status.isPending || nextStatus === item.status}
                  onClick={() =>
                    run(
                      () =>
                        status.mutateAsync({
                          itemType: item.item_type,
                          itemId: item.item_id,
                          status: nextStatus,
                        }),
                      "Status updated.",
                    )
                  }
                >
                  Apply status
                </Button>
                <Button
                  size="sm"
                  onClick={() =>
                    run(
                      () =>
                        resolve.mutateAsync({
                          itemType: item.item_type,
                          itemId: item.item_id,
                        }),
                      "Item resolved.",
                    )
                  }
                  disabled={resolve.isPending || item.status === "completed" || item.status === "resolved"}
                >
                  <Check className="size-3.5" aria-hidden="true" />
                  Resolve
                </Button>
                <Button
                  size="sm"
                  variant="ghost"
                  onClick={() =>
                    run(
                      () =>
                        reopen.mutateAsync({
                          itemType: item.item_type,
                          itemId: item.item_id,
                        }),
                      "Item reopened.",
                    )
                  }
                  disabled={reopen.isPending}
                >
                  Reopen
                </Button>
              </div>
            </div>
          ) : null}
        </div>
      ) : null}

      {detail.ai_executions.length > 0 ? (
        <DetailSection title="AI work">
          <div className="space-y-3">
            {detail.ai_executions.map((execution) => (
              <div key={execution.id} className="border bg-muted/20 px-3 py-2">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="inline-flex items-center gap-1.5 font-mono text-[9px] uppercase tracking-[0.1em] text-muted-foreground">
                    <Sparkles className="size-3" aria-hidden="true" />
                    {execution.provider} / {execution.model}
                  </span>
                  <StatusLabel status={execution.status} />
                </div>
                <p className="mt-2 text-xs leading-5 text-muted-foreground">
                  {execution.output_summary ??
                    execution.error_message ??
                    "The execution has not produced a summary yet."}
                </p>
                <p className="mt-1 font-mono text-[9px] uppercase tracking-[0.1em] text-muted-foreground">
                  {formatRelative(execution.created_at)}
                </p>
              </div>
            ))}
          </div>
        </DetailSection>
      ) : null}

      {detail.approvals.length > 0 ? (
        <DetailSection
          title="Approvals"
          action={
            pendingApprovals.length > 0 ? (
              <StatusIndicator tone="warning" label={`${pendingApprovals.length} pending`} />
            ) : undefined
          }
        >
          <div className="space-y-3">
            {detail.approvals.map((approval) => (
              <div key={approval.id} className="border px-3 py-2">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <p className="text-sm font-medium">{approval.proposed_action}</p>
                  <StatusLabel status={approval.status} />
                </div>
                <p className="mt-1 text-xs leading-5 text-muted-foreground">
                  {approval.change_summary ?? `${approval.target_type} change requested.`}
                </p>
                <p className="mt-1 font-mono text-[9px] uppercase tracking-[0.1em] text-muted-foreground">
                  Requested by {approval.requested_by_name ?? approval.requested_by_user_id} ·{" "}
                  {formatRelative(approval.created_at)}
                </p>
                {approval.decision_note ? (
                  <p className="mt-1 text-xs leading-5 text-muted-foreground">
                    Decision: {approval.decision_note}
                  </p>
                ) : null}
                {approval.status === "pending" && canDecide ? (
                  <div className="mt-2 flex gap-2">
                    <Button
                      size="sm"
                      onClick={() =>
                        run(
                          () =>
                            decide.mutateAsync({
                              approvalId: approval.id,
                              decision: "approved",
                            }),
                          "Approval recorded.",
                        )
                      }
                      disabled={decide.isPending}
                    >
                      <ShieldCheck className="size-3.5" aria-hidden="true" />
                      Approve
                    </Button>
                    <Button
                      size="sm"
                      variant="outline"
                      onClick={() =>
                        run(
                          () =>
                            decide.mutateAsync({
                              approvalId: approval.id,
                              decision: "rejected",
                            }),
                          "Rejection recorded.",
                        )
                      }
                      disabled={decide.isPending}
                    >
                      <X className="size-3.5" aria-hidden="true" />
                      Reject
                    </Button>
                  </div>
                ) : null}
              </div>
            ))}
          </div>
        </DetailSection>
      ) : null}

      {detail.documents.length > 0 ? (
        <DetailSection title="Documents">
          <div className="divide-y border">
            {detail.documents.map((document) => (
              <div key={document.id} className="flex items-center justify-between gap-3 px-3 py-2">
                <div className="min-w-0">
                  <p className="truncate text-sm font-medium">{document.title}</p>
                  <p className="mt-0.5 font-mono text-[9px] uppercase tracking-[0.1em] text-muted-foreground">
                    {document.document_type} · {document.source}
                  </p>
                </div>
                <StatusLabel status={document.status} />
              </div>
            ))}
          </div>
        </DetailSection>
      ) : null}

      {detail.recommendations.length > 0 ? (
        <DetailSection title="Recommendations">
          <div className="space-y-2">
            {detail.recommendations.map((recommendation) => (
              <div key={recommendation.id} className="border bg-muted/20 px-3 py-2">
                <div className="flex items-center justify-between gap-2">
                  <p className="text-sm font-medium">{recommendation.title}</p>
                  <PriorityLabel priority={recommendation.priority as WorkItemPriority} />
                </div>
                <p className="mt-1 text-xs leading-5 text-muted-foreground">
                  {recommendation.description}
                </p>
              </div>
            ))}
          </div>
        </DetailSection>
      ) : null}

      {detail.anomaly ? (
        <DetailSection title="Industrial alert">
          <dl className="grid grid-cols-2 gap-3">
            <KeyValue label="Severity">{String(detail.anomaly.severity)}</KeyValue>
            <KeyValue label="Score">{String(detail.anomaly.score ?? "—")}</KeyValue>
            <KeyValue label="Type">{String(detail.anomaly.anomaly_type)}</KeyValue>
            <KeyValue label="Detected">
              {formatRelative(String(detail.anomaly.detected_at))}
            </KeyValue>
          </dl>
        </DetailSection>
      ) : null}

      {detail.investigation ? (
        <DetailSection title="Copilot investigation">
          <p className="text-sm leading-6 text-muted-foreground">
            {String(detail.investigation.summary ?? detail.investigation.question ?? "")}
          </p>
          <p className="mt-2 font-mono text-[9px] uppercase tracking-[0.1em] text-muted-foreground">
            Confidence {String(detail.investigation.confidence ?? "—")} ·{" "}
            {String(detail.investigation.model_provider ?? "deterministic")} /{" "}
            {String(detail.investigation.model_name ?? "fallback")}
          </p>
        </DetailSection>
      ) : null}

      {detail.source_event ? (
        <DetailSection title="Source payload">
          <details className="border bg-muted/20 px-3 py-2">
            <summary className="cursor-pointer text-xs font-medium">
              {String(detail.source_event.source)} · {String(detail.source_event.event_type)}
            </summary>
            <pre className="mt-2 max-h-64 overflow-auto whitespace-pre-wrap break-words text-[11px] leading-5 text-muted-foreground">
              {JSON.stringify(detail.source_event.payload, null, 2)}
            </pre>
          </details>
        </DetailSection>
      ) : null}

      <DetailSection
        title="Comments"
        action={<MessageSquare className="size-4 text-muted-foreground" aria-hidden="true" />}
      >
        <div className="space-y-3">
          {detail.comments.length === 0 ? (
            <p className="text-xs text-muted-foreground">No comments yet.</p>
          ) : (
            detail.comments.map((entry) => (
              <div key={entry.id} className="border-l-2 border-border pl-3">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-xs font-medium">{entry.author_name ?? "Team member"}</span>
                  <span className="font-mono text-[9px] uppercase tracking-[0.1em] text-muted-foreground">
                    {entry.source} · {formatRelative(entry.created_at)}
                  </span>
                </div>
                <p className="mt-1 whitespace-pre-line text-sm leading-6">{entry.body}</p>
              </div>
            ))
          )}
        </div>
        {canWrite ? (
          <div className="mt-3">
            <textarea
              value={commentBody}
              onChange={(event) => setCommentBody(event.target.value)}
              rows={3}
              placeholder="Add context, a decision or a handoff note."
              className="w-full resize-none border bg-background px-3 py-2 text-sm leading-6 outline-none focus:border-primary"
              aria-label="New comment"
            />
            <div className="mt-2 flex justify-end">
              <Button
                size="sm"
                variant="outline"
                disabled={comment.isPending || !commentBody.trim()}
                onClick={() =>
                  run(async () => {
                    await comment.mutateAsync({
                      itemType: item.item_type,
                      itemId: item.item_id,
                      body: commentBody.trim(),
                    });
                    setCommentBody("");
                  }, "Comment added.")
                }
              >
                <MessageSquare className="size-3.5" aria-hidden="true" />
                Add comment
              </Button>
            </div>
          </div>
        ) : null}
      </DetailSection>

      {detail.audit_events.length > 0 ? (
        <DetailSection title="Audit trail">
          <div className="divide-y border">
            {detail.audit_events.map((event) => (
              <div key={event.id} className="flex flex-wrap items-center justify-between gap-2 px-3 py-2">
                <span className="font-mono text-[10px] uppercase tracking-[0.1em] text-muted-foreground">
                  {event.action}
                </span>
                <span className="text-[10px] text-muted-foreground">
                  {formatRelative(event.occurred_at)}
                </span>
              </div>
            ))}
          </div>
        </DetailSection>
      ) : null}

      <div className="flex flex-wrap justify-between gap-2 border-t pt-4">
        <Button variant="outline" size="sm" onClick={onAskCompanion}>
          <Sparkles aria-hidden="true" />
          Ask Companion
        </Button>
        <Button variant="ghost" size="sm" asChild>
          <Link to="/copilot">
            Open Copilot
            <Bot aria-hidden="true" />
          </Link>
        </Button>
      </div>
    </div>
  );
}

export function InboxPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const { openCompanion } = useShell();
  const { session } = useAuth();
  const [category, setCategory] = useState<InboxCategory>("all");
  const [query, setQuery] = useState("");
  const [source, setSource] = useState("all");
  const [priority, setPriority] = useState("all");
  const [status, setStatus] = useState("all");
  const [sort, setSort] = useState<InboxSort>("received");
  const [assigned, setAssigned] = useState("all");
  const [page, setPage] = useState(0);
  const [createOpen, setCreateOpen] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);

  useEffect(() => {
    setPage(0);
  }, [category, query, source, priority, status, sort, assigned]);

  const inboxQuery = useMemo(
    () => ({
      category,
      q: query.trim() || undefined,
      source: source === "all" ? undefined : source,
      priority: priority === "all" ? undefined : (priority as WorkItemPriority),
      status: status === "all" ? undefined : status,
      assigned_employee_id: assigned === "all" ? undefined : assigned,
      sort,
      direction: "desc" as const,
      limit: PAGE_SIZE,
      offset: page * PAGE_SIZE,
    }),
    [assigned, category, page, priority, query, sort, source, status],
  );
  const inbox = useInbox(inboxQuery);
  const employees = useQuery({
    queryKey: ["employees", "inbox"],
    queryFn: () => fetchEmployees(),
    retry: false,
  });

  const selectedKey =
    searchParams.get("item") ??
    (searchParams.get("work") ? `work_item:${searchParams.get("work")}` : null);
  const [selectedType, selectedId] = (selectedKey?.split(":") ?? []) as [
    InboxItemType | undefined,
    string | undefined,
  ];
  const detail = useInboxDetail(selectedType ?? null, selectedId ?? null);

  const items = useMemo(() => inbox.data?.items ?? [], [inbox.data?.items]);
  const counts = inbox.data?.counts ?? {};
  const total = inbox.data?.total ?? 0;
  const sourceOptions = useMemo(() => sourceOptionsFor(items), [items]);
  const employeeOptions = useMemo(
    () =>
      (employees.data ?? []).map((employee) => ({
        id: employee.id,
        name: `${employee.first_name} ${employee.last_name}`.trim(),
      })),
    [employees.data],
  );
  const permissions = session?.permissions ?? [];
  const canWrite = permissions.includes("work.write");
  const canDecide = permissions.includes("approval.decide");

  const selectItem = (item: ApiInboxItem) => {
    const next = new URLSearchParams(searchParams);
    next.set("item", detailPath(item));
    next.delete("work");
    next.delete("approval");
    setSearchParams(next, { replace: true });
  };
  const closeDetail = () => {
    const next = new URLSearchParams(searchParams);
    next.delete("item");
    next.delete("work");
    next.delete("approval");
    setSearchParams(next, { replace: true });
  };

  const activeFilterCount = [
    category !== "all",
    Boolean(query.trim()),
    source !== "all",
    priority !== "all",
    status !== "all",
    assigned !== "all",
    sort !== "received",
  ].filter(Boolean).length;

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Workspace / Unified Inbox"
        title="Unified Inbox"
        description="Every incoming signal, employee task, AI task, industrial alert and approval request in one operating queue with one source of truth."
        meta={
          <>
            <SourceBadge source={session ? "live" : "offline"} />
            <span className="font-mono text-[10px] uppercase tracking-[0.1em] text-muted-foreground">
              {total} matching · {counts.needs_attention ?? 0} need attention
            </span>
          </>
        }
        actions={
          <>
            <Button variant="outline" onClick={() => void inbox.refetch()}>
              <RefreshCw aria-hidden="true" />
              Refresh
            </Button>
            <Button onClick={() => setCreateOpen(true)}>
              <Plus aria-hidden="true" />
              New work item
            </Button>
          </>
        }
      />

      {notice ? (
        <div className="flex items-center justify-between gap-3 border border-success/25 bg-success/5 px-4 py-3 text-xs text-success">
          <span className="flex items-center gap-2">
            <Check className="size-3.5" aria-hidden="true" />
            {notice}
          </span>
          <button type="button" onClick={() => setNotice(null)} aria-label="Dismiss notice">
            <X className="size-3.5" aria-hidden="true" />
          </button>
        </div>
      ) : null}

      {inbox.error ? (
        <div className="border border-destructive/25 bg-destructive/5 px-4 py-3 text-xs leading-5 text-destructive">
          The live inbox API did not respond. {inbox.error.message}
        </div>
      ) : null}

      <Panel>
        <div className="flex gap-1 overflow-x-auto border-b px-2 py-2">
          {CATEGORY_OPTIONS.map((option) => (
            <button
              key={option.value}
              type="button"
              onClick={() => setCategory(option.value)}
              className={cn(
                "flex shrink-0 items-center gap-1.5 px-3 py-2 font-mono text-[10px] uppercase tracking-[0.1em] transition-colors",
                category === option.value
                  ? "bg-primary text-primary-foreground"
                  : "text-muted-foreground hover:bg-muted hover:text-foreground",
              )}
            >
              {option.label}
              <span
                className={cn(
                  "rounded-sm px-1 py-0.5 text-[9px]",
                  category === option.value ? "bg-primary-foreground/15" : "bg-muted",
                )}
              >
                {counts[option.value] ?? 0}
              </span>
            </button>
          ))}
        </div>
        <div className="px-4 pt-4 sm:px-5">
          <FilterBar
            onReset={() => {
              setCategory("all");
              setQuery("");
              setSource("all");
              setPriority("all");
              setStatus("all");
              setAssigned("all");
              setSort("received");
            }}
            activeCount={activeFilterCount}
          >
            <SearchField
              value={query}
              onChange={setQuery}
              placeholder="Search title, sender, context…"
            />
            <FilterSelect value={source} onChange={setSource} options={sourceOptions} label="Filter by source" />
            <FilterSelect value={status} onChange={setStatus} options={STATUS_OPTIONS} label="Filter by status" />
            <FilterSelect value={priority} onChange={setPriority} options={PRIORITY_OPTIONS} label="Filter by priority" />
            <FilterSelect
              value={assigned}
              onChange={setAssigned}
              options={[
                { value: "all", label: "All owners" },
                { value: "me", label: "My work" },
                { value: "unassigned", label: "Unassigned" },
                ...employeeOptions.map((employee) => ({
                  value: employee.id,
                  label: employee.name,
                })),
              ]}
              label="Filter by owner"
            />
            <FilterSelect
              value={sort}
              onChange={(value) => setSort(value as InboxSort)}
              options={SORT_OPTIONS}
              label="Sort inbox"
            />
          </FilterBar>
        </div>
      </Panel>

      <div className="grid gap-4 xl:grid-cols-[minmax(0,0.9fr)_minmax(0,1.35fr)]">
        <Panel className="min-h-[28rem] overflow-hidden">
          <div className="border-b px-4 py-3">
            <SectionHeading
              title="Inbox queue"
              description="Sorted by received time unless you change the order."
              action={
                <span className="font-mono text-[9px] uppercase tracking-[0.1em] text-muted-foreground">
                  {total} items
                </span>
              }
            />
          </div>
          {inbox.isLoading ? (
            <div className="space-y-3 p-4">
              {[0, 1, 2, 3].map((row) => (
                <div key={row} className="h-24 animate-pulse border bg-muted/30" />
              ))}
            </div>
          ) : items.length === 0 ? (
            <div className="flex min-h-[20rem] flex-col items-center justify-center px-6 py-10 text-center">
              <span className="flex size-11 items-center justify-center border bg-muted/30 text-muted-foreground">
                <Inbox className="size-5" aria-hidden="true" />
              </span>
              <p className="mt-3 text-sm font-medium">No items match these filters</p>
              <p className="mt-1 max-w-xs text-xs leading-5 text-muted-foreground">
                Clear the filters or capture a new signal to get started.
              </p>
            </div>
          ) : (
            <div className="max-h-[calc(100vh-19rem)] overflow-y-auto">
              {items.map((item) => (
                <QueueItem
                  key={item.id}
                  item={item}
                  active={selectedType === item.item_type && selectedId === item.item_id}
                  onSelect={() => selectItem(item)}
                />
              ))}
            </div>
          )}
          <div className="flex items-center justify-between gap-2 border-t px-4 py-2">
            <span className="font-mono text-[9px] uppercase tracking-[0.1em] text-muted-foreground">
              {total === 0
                ? "0 items"
                : `${page * PAGE_SIZE + 1}–${Math.min((page + 1) * PAGE_SIZE, total)} of ${total}`}
            </span>
            <div className="flex gap-1">
              <Button
                size="sm"
                variant="ghost"
                disabled={page === 0}
                onClick={() => setPage((current) => Math.max(0, current - 1))}
              >
                Previous
              </Button>
              <Button
                size="sm"
                variant="ghost"
                disabled={(page + 1) * PAGE_SIZE >= total}
                onClick={() => setPage((current) => current + 1)}
              >
                Next
              </Button>
            </div>
          </div>
        </Panel>

        <Panel className="min-h-[28rem] overflow-hidden">
          {!selectedKey ? (
            <EmptyDetail />
          ) : detail.isLoading ? (
            <div className="space-y-3 p-5">
              <div className="h-8 w-2/3 animate-pulse bg-muted" />
              <div className="h-24 animate-pulse bg-muted/40" />
              <div className="h-40 animate-pulse bg-muted/30" />
            </div>
          ) : detail.error ? (
            <div className="p-5">
              <p className="text-sm font-medium text-destructive">The item could not be loaded.</p>
              <p className="mt-1 text-xs leading-5 text-muted-foreground">{detail.error.message}</p>
              <Button className="mt-3" size="sm" variant="outline" onClick={() => void detail.refetch()}>
                Retry
              </Button>
            </div>
          ) : detail.data ? (
            <div className="max-h-[calc(100vh-12rem)] overflow-y-auto">
              <ItemDetail
                detail={detail.data}
                canWrite={canWrite}
                canDecide={canDecide}
                employees={employeeOptions}
                onClose={closeDetail}
                onAskCompanion={() => {
                  const item = detail.data?.item;
                  if (!item) return;
                  if (item.work_item_id) {
                    openCompanion({ type: "work_item", id: item.work_item_id, label: item.title });
                  } else if (item.task_id) {
                    openCompanion({ type: "task", id: item.task_id, label: item.title });
                  } else {
                    openCompanion(item.title);
                  }
                }}
                onNotice={setNotice}
              />
            </div>
          ) : (
            <EmptyDetail />
          )}
        </Panel>
      </div>

      <NewInboxItemDialog
        open={createOpen}
        onOpenChange={setCreateOpen}
        onCreated={(item) => {
          setNotice("Work item created. The live queue will refresh.");
          const next = new URLSearchParams(searchParams);
          next.set("item", `${item.item_type}:${item.item_id}`);
          setSearchParams(next, { replace: true });
          void inbox.refetch();
        }}
      />
    </div>
  );
}
