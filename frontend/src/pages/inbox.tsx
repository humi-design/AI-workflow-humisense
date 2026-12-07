import { Check, Inbox, Plus, Sparkles, X } from "lucide-react";
import { useMemo, useState, type FormEvent } from "react";
import { Link, useSearchParams } from "react-router-dom";

import { useShell } from "@/components/layout/shell-context";
import { formatRelative } from "@/lib/format";
import { DataTable, type DataTableColumn } from "@/components/shell/data-table";
import { Dialog } from "@/components/shell/dialog";
import { FilterBar, FilterSelect, SearchField } from "@/components/shell/filter-bar";
import { PageHeader } from "@/components/shell/page-header";
import {
  KeyValue,
  Panel,
  PriorityLabel,
  RiskLabel,
  SectionHeading,
  StatusLabel,
} from "@/components/shell/presentation";
import { SourceBadge, SourceNote } from "@/components/shell/source-badge";
import { StatusIndicator } from "@/components/shell/status-indicator";
import { Button } from "@/components/ui/button";
import type { Approval, WorkItem, WorkItemPriority } from "@/lib/demo-data";
import {
  useApprovals,
  useCreateWorkItem,
  useDecideApproval,
  useWorkItems,
} from "@/lib/hooks/use-workspace-data";

const SOURCE_OPTIONS = [
  { value: "all", label: "All sources" },
  { value: "mqtt", label: "MQTT" },
  { value: "opcua", label: "OPC-UA" },
  { value: "email", label: "Email" },
  { value: "erp", label: "ERP" },
  { value: "teams", label: "Teams" },
  { value: "manual", label: "Manual" },
];

const STATUS_OPTIONS = [
  { value: "all", label: "All statuses" },
  { value: "new", label: "New" },
  { value: "triaged", label: "Triaged" },
  { value: "in_progress", label: "In progress" },
  { value: "blocked", label: "Blocked" },
  { value: "awaiting_approval", label: "Awaiting approval" },
  { value: "completed", label: "Completed" },
];

const PRIORITY_OPTIONS = [
  { value: "all", label: "All priorities" },
  { value: "urgent", label: "Urgent" },
  { value: "high", label: "High" },
  { value: "normal", label: "Normal" },
  { value: "low", label: "Low" },
];

const columns: DataTableColumn<WorkItem>[] = [
  {
    key: "work",
    header: "Work",
    className: "min-w-[20rem]",
    render: (item) => (
      <div>
        <p className="text-sm font-medium leading-5">{item.title}</p>
        <p className="mt-0.5 font-mono text-[9px] uppercase tracking-[0.1em] text-muted-foreground">
          {item.code} · {item.sourceLabel}
        </p>
      </div>
    ),
  },
  {
    key: "category",
    header: "Category",
    render: (item) => <span className="text-xs text-muted-foreground">{item.category}</span>,
  },
  {
    key: "owner",
    header: "Owner",
    render: (item) => (
      <span className="flex items-center gap-2 whitespace-nowrap text-xs">
        <span className="flex size-6 items-center justify-center border bg-muted/40 font-mono text-[9px]">
          {item.ownerInitials}
        </span>
        {item.owner}
      </span>
    ),
  },
  {
    key: "priority",
    header: "Priority",
    render: (item) => <PriorityLabel priority={item.priority} />,
  },
  {
    key: "status",
    header: "Status",
    render: (item) => <StatusLabel status={item.status} />,
  },
  {
    key: "age",
    header: "Age",
    render: (item) => <span className="whitespace-nowrap font-mono text-[10px] text-muted-foreground">{item.age}</span>,
  },
];

function NewWorkItemDialog({
  open,
  onOpenChange,
  onCreated,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onCreated: (item: WorkItem) => void;
}) {
  const create = useCreateWorkItem();
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [category, setCategory] = useState("Operations");
  const [priority, setPriority] = useState<WorkItemPriority>("normal");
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
        category: category.trim() || "Operations",
        priority,
      });
      onCreated(created);
      setTitle("");
      setDescription("");
      setCategory("Operations");
      setPriority("normal");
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
      description="Capture a signal manually. The organization and creator are derived from your signed session."
      footer={
        <>
          <Button variant="ghost" onClick={() => onOpenChange(false)}>
            Cancel
          </Button>
          <Button type="submit" form="new-work-item-form" disabled={create.isPending}>
            {create.isPending ? "Creating…" : "Create work item"}
          </Button>
        </>
      }
    >
      <form id="new-work-item-form" onSubmit={submit} className="space-y-4">
        <label className="block">
          <span className="eyebrow text-muted-foreground">Title</span>
          <input
            value={title}
            onChange={(event) => setTitle(event.target.value)}
            maxLength={255}
            placeholder="What needs attention?"
            className="mt-2 h-10 w-full border bg-background px-3 text-sm outline-none focus:border-primary"
            autoFocus
          />
        </label>
        <label className="block">
          <span className="eyebrow text-muted-foreground">Description</span>
          <textarea
            value={description}
            onChange={(event) => setDescription(event.target.value)}
            rows={4}
            placeholder="Add the context a human or agent will need."
            className="mt-2 w-full resize-none border bg-background px-3 py-2 text-sm leading-6 outline-none focus:border-primary"
          />
        </label>
        <div className="grid gap-4 sm:grid-cols-2">
          <label className="block">
            <span className="eyebrow text-muted-foreground">Category</span>
            <input
              value={category}
              onChange={(event) => setCategory(event.target.value)}
              maxLength={80}
              className="mt-2 h-10 w-full border bg-background px-3 text-sm outline-none focus:border-primary"
            />
          </label>
          <label className="block">
            <span className="eyebrow text-muted-foreground">Priority</span>
            <select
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
        </div>
        {error ? <p className="text-xs leading-5 text-destructive">{error}</p> : null}
        <p className="border-t pt-3 text-[11px] leading-5 text-muted-foreground">
          The work item is persisted through <span className="font-mono">POST /work-items</span> and
          attributed to your signed session.
        </p>
      </form>
    </Dialog>
  );
}

function WorkItemDialog({
  item,
  onClose,
  onAskCompanion,
}: {
  item: WorkItem;
  onClose: () => void;
  onAskCompanion: () => void;
}) {
  return (
    <Dialog
      open
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
      title={item.title}
      description={`${item.code} · ${item.sourceLabel}`}
      size="lg"
      footer={
        <>
          <Button variant="outline" onClick={onAskCompanion}>
            <Sparkles aria-hidden="true" />
            Ask Companion
          </Button>
          <Button onClick={onClose}>Close</Button>
        </>
      }
    >
      <div className="grid gap-6 lg:grid-cols-[1.4fr_1fr]">
        <div>
          <p className="text-sm leading-6 text-muted-foreground">{item.description}</p>
          {item.aiRecommendation ? (
            <div className="mt-5 border-l-2 border-primary bg-primary/5 px-4 py-3">
              <p className="eyebrow text-primary">AI recommendation</p>
              <p className="mt-2 text-sm leading-6">{item.aiRecommendation}</p>
            </div>
          ) : null}
          <div className="mt-5 flex flex-wrap gap-2">
            <PriorityLabel priority={item.priority} />
            <StatusLabel status={item.status} />
            <span className="border bg-muted/30 px-2 py-1 font-mono text-[9px] uppercase tracking-[0.1em] text-muted-foreground">
              {item.category}
            </span>
          </div>
        </div>
        <dl className="grid grid-cols-2 gap-4 border-t pt-4 lg:border-l lg:border-t-0 lg:pl-6 lg:pt-0">
          <KeyValue label="Owner">{item.owner}</KeyValue>
          <KeyValue label="Age">{item.age}</KeyValue>
          <KeyValue label="Due">{item.dueLabel}</KeyValue>
          <KeyValue label="Source">{item.sourceLabel}</KeyValue>
        </dl>
      </div>
    </Dialog>
  );
}

function ApprovalDialog({
  approval,
  onClose,
  onDecision,
}: {
  approval: Approval;
  onClose: () => void;
  onDecision: (decision: "approved" | "rejected") => void;
}) {
  return (
    <Dialog
      open
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
      title={approval.title}
      description={`${approval.code} · ${approval.taskCode}`}
      footer={
        <>
          <Button variant="ghost" onClick={() => onDecision("rejected")}>
            <X aria-hidden="true" />
            Reject
          </Button>
          <Button onClick={() => onDecision("approved")}>
            <Check aria-hidden="true" />
            Approve
          </Button>
        </>
      }
    >
      <div className="flex items-center justify-between gap-3 border-b pb-4">
        <RiskLabel risk={approval.risk} />
        <span className="font-mono text-[10px] uppercase tracking-[0.1em] text-muted-foreground">
          Requested by {approval.requestedBy} · {approval.age}
        </span>
      </div>
      <p className="mt-4 text-sm leading-6 text-muted-foreground">{approval.summary}</p>
      <div className="mt-5 border border-warning/30 bg-warning/5 px-4 py-3 text-xs leading-5 text-muted-foreground">
        Approval decisions are consequential. This decision is sent to the API, checked against
        your permissions, expiration and separation of duties, and written to the audit trail.
      </div>
      {approval.expiresAt ? (
        <p className="mt-3 font-mono text-[10px] uppercase tracking-[0.1em] text-muted-foreground">
          Expires {formatRelative(approval.expiresAt)}
        </p>
      ) : null}
    </Dialog>
  );
}

export function InboxPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const { openCompanion } = useShell();
  const workItems = useWorkItems();
  const approvals = useApprovals();
  const [query, setQuery] = useState("");
  const [source, setSource] = useState("all");
  const [status, setStatus] = useState("all");
  const [priority, setPriority] = useState("all");
  const [createOpen, setCreateOpen] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const decide = useDecideApproval();

  const selectedWorkId = searchParams.get("work");
  const selectedApprovalId = searchParams.get("approval");
  const allItems = workItems.data;
  const selectedWork = allItems.find((item) => item.id === selectedWorkId) ?? null;
  const selectedApproval = approvals.data.find((approval) => approval.id === selectedApprovalId) ?? null;
  const activeFilters = [source !== "all", status !== "all", priority !== "all"].filter(Boolean).length;

  const filtered = useMemo(() => {
    const normalized = query.trim().toLowerCase();
    return allItems.filter((item) => {
      const matchesQuery =
        !normalized ||
        item.title.toLowerCase().includes(normalized) ||
        item.code.toLowerCase().includes(normalized) ||
        item.category.toLowerCase().includes(normalized) ||
        item.owner.toLowerCase().includes(normalized);
      return (
        matchesQuery &&
        (source === "all" || item.source === source) &&
        (status === "all" || item.status === status) &&
        (priority === "all" || item.priority === priority)
      );
    });
  }, [allItems, priority, query, source, status]);

  const closeDialog = () => {
    const next = new URLSearchParams(searchParams);
    next.delete("work");
    next.delete("approval");
    setSearchParams(next, { replace: true });
  };

  const sourceForBadge =
    workItems.source === "demo-fallback" ? "demo-fallback" : workItems.source;

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Workspace / Unified Inbox"
        title="Unified Inbox"
        description="Every signal from email, chat, ERP and the plant floor, normalized into one queue with a clear owner and next action."
        meta={
          <>
            <SourceBadge source={sourceForBadge} />
            <SourceNote source={sourceForBadge} />
            <span className="font-mono text-[10px] uppercase tracking-[0.1em] text-muted-foreground">
              {filtered.length} visible · {allItems.length} total
            </span>
          </>
        }
        actions={
          <>
            <Button variant="outline" asChild>
              <Link to="/production">
                <Inbox aria-hidden="true" />
                Production signals
              </Link>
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

      {workItems.source === "demo-fallback" ? (
        <div className="border border-destructive/25 bg-destructive/5 px-4 py-3 text-xs leading-5 text-destructive">
          The live work-item API did not respond. Showing the demo queue. {workItems.error}
        </div>
      ) : null}

      <Panel>
        <div className="px-4 pt-4 sm:px-5">
          <FilterBar
            onReset={() => {
              setQuery("");
              setSource("all");
              setStatus("all");
              setPriority("all");
            }}
            activeCount={activeFilters}
          >
            <SearchField value={query} onChange={setQuery} placeholder="Search work, code or owner…" />
            <FilterSelect value={source} onChange={setSource} options={SOURCE_OPTIONS} label="Filter by source" />
            <FilterSelect value={status} onChange={setStatus} options={STATUS_OPTIONS} label="Filter by status" />
            <FilterSelect value={priority} onChange={setPriority} options={PRIORITY_OPTIONS} label="Filter by priority" />
          </FilterBar>
        </div>
        <div className="px-1 pb-1">
          <DataTable
            columns={columns}
            rows={filtered}
            getRowKey={(item) => item.id}
            onRowClick={(item) => {
              const next = new URLSearchParams(searchParams);
              next.set("work", item.id);
              next.delete("approval");
              setSearchParams(next);
            }}
            isLoading={workItems.isLoading}
            error={workItems.source === "demo-fallback" ? null : workItems.error}
            onRetry={workItems.refetch}
            emptyTitle="No work matches these filters"
            emptyDescription="Clear the filters or capture a new signal to get started."
            emptyAction={
              <Button
                variant="outline"
                onClick={() => {
                  setQuery("");
                  setSource("all");
                  setStatus("all");
                  setPriority("all");
                }}
              >
                Clear filters
              </Button>
            }
          />
        </div>
      </Panel>

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {[
          { label: "Unassigned", value: allItems.filter((item) => item.owner === "Unassigned").length, tone: "warning" as const },
          { label: "Blocked", value: allItems.filter((item) => item.status === "blocked").length, tone: "critical" as const },
          { label: "Awaiting approval", value: allItems.filter((item) => item.status === "awaiting_approval").length, tone: "warning" as const },
          { label: "Completed today", value: allItems.filter((item) => item.status === "completed").length, tone: "ok" as const },
        ].map((metric) => (
          <Panel key={metric.label} className="px-4 py-3">
            <p className="font-mono text-[9px] uppercase tracking-[0.14em] text-muted-foreground">{metric.label}</p>
            <div className="mt-2 flex items-baseline justify-between gap-2">
              <p className="font-display text-2xl font-semibold leading-none">{metric.value}</p>
              <StatusIndicator tone={metric.tone} label="" compact />
            </div>
          </Panel>
        ))}
      </div>

      <Panel className="px-4 py-4 sm:px-5">
        <SectionHeading
          title="Approval queue"
          description="Decisions with an operational consequence. Review the evidence before acting."
          action={<StatusIndicator tone="warning" label={`${approvals.data.filter((approval) => approval.status === "pending").length} pending`} />}
        />
        <div className="mt-4 divide-y border-t">
          {approvals.data.map((approval) => {
            const decided = approval.status !== "pending" ? approval.status : null;
            return (
              <div key={approval.id} className="flex flex-col gap-3 py-3 sm:flex-row sm:items-center sm:justify-between">
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-mono text-[9px] text-muted-foreground">{approval.code}</span>
                    <RiskLabel risk={approval.risk} />
                    {decided ? (
                      <StatusIndicator tone={decided === "approved" ? "ok" : "critical"} label={decided} />
                    ) : null}
                  </div>
                  <p className="mt-1 text-sm font-medium">{approval.title}</p>
                  <p className="mt-0.5 text-xs text-muted-foreground">
                    {approval.requestedBy} · {approval.age}
                  </p>
                </div>
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => {
                    const next = new URLSearchParams(searchParams);
                    next.set("approval", approval.id);
                    next.delete("work");
                    setSearchParams(next);
                  }}
                  disabled={Boolean(decided)}
                >
                  {decided ? "Decision recorded" : "Review"}
                </Button>
              </div>
            );
          })}
        </div>
      </Panel>

      <NewWorkItemDialog
        open={createOpen}
        onOpenChange={setCreateOpen}
        onCreated={() => {
          setNotice("Work item created. The live queue will refresh.");
        }}
      />

      {selectedWork ? (
        <WorkItemDialog
          item={selectedWork}
          onClose={closeDialog}
          onAskCompanion={() => {
            closeDialog();
            openCompanion(selectedWork.code);
          }}
        />
      ) : null}

      {selectedApproval ? (
        <ApprovalDialog
          approval={selectedApproval}
          onClose={closeDialog}
          onDecision={(decision) => {
            decide.mutate(
              { approvalId: selectedApproval.id, decision },
              {
                onSuccess: () => {
                  setNotice(`Approval ${decision}. The decision was recorded and audited.`);
                  closeDialog();
                },
                onError: (cause) => {
                  setNotice(
                    cause instanceof Error
                      ? cause.message
                      : "The approval decision could not be recorded.",
                  );
                },
              },
            );
          }}
        />
      ) : null}
    </div>
  );
}
