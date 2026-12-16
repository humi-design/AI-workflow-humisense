import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowUpRight,
  Bot,
  ClipboardCheck,
  FileSearch,
  FileText,
  ListChecks,
  MessageSquareText,
  Plus,
  Search,
  ShieldCheck,
  Sparkles,
  Trash2,
  X,
} from "lucide-react";
import { useEffect, useMemo, useState } from "react";

import { CompanionConversation as CompanionThread } from "@/components/companion/companion-conversation";
import { Dialog } from "@/components/shell/dialog";
import { PageHeader } from "@/components/shell/page-header";
import { EmptyState, ErrorState, LoadingState } from "@/components/shell/states";
import { KeyValue, Panel, SectionHeading } from "@/components/shell/presentation";
import { StatusIndicator } from "@/components/shell/status-indicator";
import { Button } from "@/components/ui/button";
import {
  deleteCompanionConversation,
  fetchCompanionConversations,
  handoffCompanionConversation,
  type CompanionConversation as CompanionConversationRecord,
  type CompanionConversationDetail,
  type CompanionHandoffType,
} from "@/lib/api/companion";
import { formatRelative } from "@/lib/format";
import { cn } from "@/lib/utils";
import { useAuth } from "@/providers/auth-provider";

const HANDOFF_OPTIONS: Array<{
  type: CompanionHandoffType;
  label: string;
  description: string;
  icon: typeof ListChecks;
}> = [
  {
    type: "task",
    label: "Create a task",
    description: "Turn the conversation into an assigned follow-up.",
    icon: ListChecks,
  },
  {
    type: "workforce",
    label: "Assign AI Workforce",
    description: "Ask a configured agent to plan and execute with approvals.",
    icon: Bot,
  },
  {
    type: "investigation",
    label: "Open an investigation",
    description: "Run a grounded Industrial Copilot investigation.",
    icon: FileSearch,
  },
  {
    type: "report",
    label: "Request a report",
    description: "Create a cited report request for an owner.",
    icon: FileText,
  },
  {
    type: "approval",
    label: "Request approval",
    description: "Create a pending decision for a different employee.",
    icon: ClipboardCheck,
  },
];

function HandoffDialog({
  open,
  type,
  conversation,
  onClose,
  onCreated,
}: {
  open: boolean;
  type: CompanionHandoffType;
  conversation: CompanionConversationRecord | null;
  onClose: () => void;
  onCreated: (message: string) => void;
}) {
  const [title, setTitle] = useState("");
  const [instructions, setInstructions] = useState("");
  const [priority, setPriority] = useState<"low" | "normal" | "high" | "urgent">("normal");
  const [error, setError] = useState<string | null>(null);
  const mutation = useMutation({
    mutationFn: () =>
      handoffCompanionConversation(conversation?.id as string, {
        type,
        title: title.trim() || undefined,
        instructions: instructions.trim() || undefined,
        priority,
      }),
    onSuccess: (result) => {
      onCreated(result.message);
      onClose();
    },
    onError: (mutationError) =>
      setError(
        mutationError instanceof Error ? mutationError.message : "The handoff could not be created.",
      ),
  });
  const option = HANDOFF_OPTIONS.find((item) => item.type === type) ?? HANDOFF_OPTIONS[0];

  useEffect(() => {
    if (!open) {
      setTitle("");
      setInstructions("");
      setError(null);
    }
  }, [open]);

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        if (!next) onClose();
      }}
      title={option.label}
      description={option.description}
      size="md"
      footer={
        <>
          <Button variant="outline" onClick={onClose}>
            Cancel
          </Button>
          <Button
            onClick={() => mutation.mutate()}
            disabled={!conversation || mutation.isPending}
          >
            Create handoff
          </Button>
        </>
      }
    >
      <div className="space-y-4">
        {error ? <ErrorState title="Not created" description={error} /> : null}
        <label className="block">
          <span className="eyebrow text-muted-foreground">Title</span>
          <input
            value={title}
            onChange={(event) => setTitle(event.target.value)}
            placeholder={conversation?.title ?? "Companion follow-up"}
            aria-label="Handoff title"
            className="mt-2 h-10 w-full border bg-background px-3 text-sm"
          />
        </label>
        <label className="block">
          <span className="eyebrow text-muted-foreground">Instructions</span>
          <textarea
            value={instructions}
            onChange={(event) => setInstructions(event.target.value)}
            rows={4}
            placeholder="What should the owner or agent do with this conversation?"
            aria-label="Handoff instructions"
            className="mt-2 w-full resize-none border bg-background px-3 py-2 text-sm leading-5"
          />
        </label>
        <label className="block">
          <span className="eyebrow text-muted-foreground">Priority</span>
          <select
            value={priority}
            onChange={(event) =>
              setPriority(event.target.value as "low" | "normal" | "high" | "urgent")
            }
            aria-label="Handoff priority"
            className="mt-2 h-10 w-full border bg-background px-3 text-sm"
          >
            <option value="low">Low</option>
            <option value="normal">Normal</option>
            <option value="high">High</option>
            <option value="urgent">Urgent</option>
          </select>
        </label>
        <p className="border bg-muted/30 px-3 py-2 text-[11px] leading-5 text-muted-foreground">
          Handoffs never execute a consequential action. Approval requests must be decided by a
          different employee, and the audit trail records every handoff.
        </p>
      </div>
    </Dialog>
  );
}

export function CompanionPage() {
  const { session } = useAuth();
  const queryClient = useQueryClient();
  const [query, setQuery] = useState("");
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [newConversation, setNewConversation] = useState(false);
  const [detail, setDetail] = useState<CompanionConversationDetail | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [handoffOpen, setHandoffOpen] = useState(false);
  const [handoffType, setHandoffType] = useState<CompanionHandoffType>("task");
  const [refreshKey, setRefreshKey] = useState(0);

  const conversationsQuery = useQuery({
    queryKey: ["companion-conversations", query],
    queryFn: () => fetchCompanionConversations(query),
    retry: false,
  });
  const conversations = useMemo(() => conversationsQuery.data ?? [], [conversationsQuery.data]);
  const selected = useMemo(
    () => conversations.find((conversation) => conversation.id === selectedId) ?? null,
    [conversations, selectedId],
  );

  useEffect(() => {
    if (!selectedId && conversations.length > 0 && !newConversation) {
      setSelectedId(conversations[0].id);
    }
  }, [conversations, newConversation, selectedId]);

  const invalidate = () => {
    void queryClient.invalidateQueries({ queryKey: ["companion-conversations"] });
    setRefreshKey((value) => value + 1);
  };

  const deleteMutation = useMutation({
    mutationFn: (id: string) => deleteCompanionConversation(id),
    onSuccess: (_result, id) => {
      if (selectedId === id) {
        setSelectedId(null);
        setDetail(null);
      }
      setNotice("Conversation deleted. Retention policy still applies to stored copies.");
      invalidate();
    },
    onError: (mutationError) =>
      setError(
        mutationError instanceof Error
          ? mutationError.message
          : "The conversation could not be deleted.",
      ),
  });

  const openHandoff = (type: CompanionHandoffType) => {
    setHandoffType(type);
    setHandoffOpen(true);
  };

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Intelligence / AI Companion"
        title="Your operational companion"
        description="A private assistant grounded in your authorized work, conversations and organizational knowledge. Every answer cites its sources, and every handoff is audited."
        meta={
          <>
            <StatusIndicator tone="ai" label="Grounded assistance" />
            <span className="font-mono text-[10px] uppercase tracking-[0.1em] text-muted-foreground">
              {conversations.length} conversations · {session?.organization?.name ?? "Workspace"}
            </span>
            <span className="border border-success/30 bg-success/10 px-2 py-1 font-mono text-[9px] uppercase tracking-[0.1em] text-success">
              Private to you
            </span>
          </>
        }
        actions={
          <Button
            onClick={() => {
              setNewConversation(true);
              setSelectedId(null);
              setDetail(null);
              setQuery("");
            }}
          >
            <Plus aria-hidden="true" />
            New conversation
          </Button>
        }
      />

      {error ? <ErrorState title="Companion request failed" description={error} /> : null}
      {notice ? (
        <div className="flex items-center justify-between gap-3 border border-success/25 bg-success/5 px-4 py-3 text-xs text-success">
          <span>{notice}</span>
          <button type="button" onClick={() => setNotice(null)} aria-label="Dismiss notice">
            <X className="size-3.5" />
          </button>
        </div>
      ) : null}

      <div className="grid gap-4 xl:grid-cols-[18rem_minmax(0,1fr)_19rem]">
        <Panel className="flex min-h-[calc(100vh-17rem)] flex-col overflow-hidden">
          <div className="border-b p-3">
            <label className="relative block">
              <span className="sr-only">Search conversations</span>
              <Search
                className="pointer-events-none absolute left-3 top-1/2 size-3.5 -translate-y-1/2 text-muted-foreground"
                aria-hidden="true"
              />
              <input
                value={query}
                onChange={(event) => setQuery(event.target.value)}
                placeholder="Search conversations"
                className="h-9 w-full border bg-background pl-9 pr-3 text-xs outline-none focus:border-primary"
              />
            </label>
          </div>
          <div className="min-h-0 flex-1 overflow-y-auto">
            {conversationsQuery.isLoading ? (
              <div className="p-3">
                <LoadingState label="Loading conversations" />
              </div>
            ) : conversations.length === 0 ? (
              <div className="p-3">
                <EmptyState
                  title="No conversations yet"
                  description="Ask the companion about your work to start a private thread."
                />
              </div>
            ) : (
              <ul className="divide-y">
                {conversations.map((conversation) => (
                  <li key={conversation.id}>
                    <button
                      type="button"
                      onClick={() => {
                        setNewConversation(false);
                        setSelectedId(conversation.id);
                      }}
                      className={cn(
                        "group flex w-full flex-col gap-1 px-3 py-3 text-left transition-colors hover:bg-muted/40",
                        selectedId === conversation.id && "bg-primary/5",
                      )}
                    >
                      <span className="line-clamp-2 text-xs font-medium leading-5">
                        {conversation.title}
                      </span>
                      <span className="flex items-center gap-2 font-mono text-[9px] uppercase tracking-[0.08em] text-muted-foreground">
                        {formatRelative(conversation.updated_at)}
                        <span className="ml-auto">{conversation.retention_days}d</span>
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </Panel>

        <Panel className="flex min-h-[calc(100vh-17rem)] flex-col overflow-hidden">
          <div className="flex items-center justify-between gap-3 border-b px-4 py-3">
            <div className="flex min-w-0 items-center gap-2">
              <MessageSquareText className="size-4 shrink-0 text-primary" aria-hidden="true" />
              <p className="truncate text-sm font-medium">
                {selected?.title ?? "New private conversation"}
              </p>
            </div>
            <div className="flex items-center gap-1">
              {selected ? (
                <Button
                  variant="ghost"
                  size="icon"
                  aria-label="Delete conversation"
                  onClick={() => {
                    if (window.confirm("Delete this companion conversation?")) {
                      deleteMutation.mutate(selected.id);
                    }
                  }}
                >
                  <Trash2 aria-hidden="true" />
                </Button>
              ) : null}
            </div>
          </div>
          <CompanionThread
            conversationId={selectedId ?? undefined}
            refreshKey={refreshKey}
            onConversationCreated={(id) => {
              setNewConversation(false);
              setSelectedId(id);
              invalidate();
            }}
            onConversationChanged={invalidate}
            onDetailChange={setDetail}
          />
        </Panel>

        <div className="space-y-4">
          <Panel>
            <div className="border-b px-4 py-4">
              <SectionHeading
                title="Context used"
                description="Only authorized, bounded sources appear here."
              />
            </div>
            <div className="space-y-3 p-4">
              {detail?.context_sections.length ? (
                <div className="space-y-2">
                  {detail.context_sections.slice(0, 8).map((section) => (
                    <div key={section.name} className="flex items-center justify-between gap-2 text-[11px]">
                      <span className="truncate text-muted-foreground">{section.name}</span>
                      <span
                        className={cn(
                          "shrink-0 border px-1.5 py-0.5 font-mono text-[8px] uppercase tracking-[0.08em]",
                          section.status === "ok"
                            ? "border-success/30 text-success"
                            : "border-border text-muted-foreground",
                        )}
                      >
                        {section.status} · {section.count}
                      </span>
                    </div>
                  ))}
                </div>
              ) : (
                <p className="text-xs leading-5 text-muted-foreground">
                  Send a message to assemble context from your authorized work, conversations and
                  knowledge.
                </p>
              )}
              {detail?.citations.length ? (
                <div className="border-t pt-3">
                  <p className="font-mono text-[9px] uppercase tracking-[0.1em] text-muted-foreground">
                    {detail.citations.length} cited sources
                  </p>
                  <ul className="mt-2 space-y-1.5">
                    {detail.citations.slice(0, 6).map((citation) => (
                      <li key={citation.citation_id} className="flex gap-2 text-[11px] leading-5">
                        <span className="font-mono text-[9px] text-primary">
                          [{citation.citation_id}]
                        </span>
                        <span className="truncate">{citation.title}</span>
                      </li>
                    ))}
                  </ul>
                </div>
              ) : null}
            </div>
          </Panel>

          <Panel>
            <div className="border-b px-4 py-4">
              <SectionHeading title="Turn it into action" description="Every handoff is audited." />
            </div>
            <div className="divide-y">
              {HANDOFF_OPTIONS.map((option) => {
                const Icon = option.icon;
                return (
                  <button
                    key={option.type}
                    type="button"
                    onClick={() => openHandoff(option.type)}
                    disabled={!selected}
                    className="flex w-full items-start gap-3 px-4 py-3 text-left transition-colors hover:bg-muted/40 disabled:cursor-not-allowed disabled:opacity-40"
                  >
                    <Icon className="mt-0.5 size-3.5 shrink-0 text-primary" aria-hidden="true" />
                    <span>
                      <span className="block text-xs font-medium">{option.label}</span>
                      <span className="mt-0.5 block text-[10px] leading-4 text-muted-foreground">
                        {option.description}
                      </span>
                    </span>
                  </button>
                );
              })}
            </div>
          </Panel>

          <Panel>
            <div className="border-b px-4 py-4">
              <SectionHeading title="Memory boundary" description="What the companion can retain." />
            </div>
            <dl className="grid grid-cols-2 gap-4 px-4 py-4">
              <KeyValue label="Scope">Personal</KeyValue>
              <KeyValue label="Tenant">{session?.organization?.name ?? "Current organization"}</KeyValue>
              <KeyValue label="Retention">{selected?.retention_days ?? 90} days</KeyValue>
              <KeyValue label="Model">Provider-neutral</KeyValue>
            </dl>
            <div className="flex items-start gap-2 border-t px-4 py-3 text-[11px] leading-5 text-muted-foreground">
              <ShieldCheck className="mt-0.5 size-3.5 shrink-0 text-success" aria-hidden="true" />
              Memory is namespaced by organization and user. The companion never reads another
              employee's private conversations.
            </div>
          </Panel>

          <div className="flex items-center gap-2 px-1 text-[10px] text-muted-foreground">
            <Sparkles className="size-3" aria-hidden="true" />
            Grounded, cited and bounded
            <ArrowUpRight className="ml-auto size-3" aria-hidden="true" />
          </div>
        </div>
      </div>

      <HandoffDialog
        open={handoffOpen}
        type={handoffType}
        conversation={selected}
        onClose={() => setHandoffOpen(false)}
        onCreated={(message) => {
          setNotice(message);
          invalidate();
        }}
      />
    </div>
  );
}
