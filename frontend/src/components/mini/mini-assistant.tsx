import {
  AlertTriangle,
  ArrowUp,
  Bot,
  Check,
  CheckCircle2,
  ChevronDown,
  ExternalLink,
  Factory,
  FileText,
  Inbox,
  Mail,
  MessageCircle,
  MessageSquare,
  PanelRightOpen,
  Settings,
  ShieldCheck,
  Sparkles,
  UserRound,
  Users,
  type LucideIcon,
} from "lucide-react";
import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type FormEvent,
  type KeyboardEvent as ReactKeyboardEvent,
} from "react";
import { useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";

import { useShell } from "@/components/layout/shell-context";
import { Dialog } from "@/components/shell/dialog";
import { PriorityLabel, StatusLabel } from "@/components/shell/presentation";
import { StatusIndicator } from "@/components/shell/status-indicator";
import { Button } from "@/components/ui/button";
import {
  createCompanionConversation,
  handoffCompanionConversation,
  sendCompanionMessage,
  type CompanionCitation,
  type CompanionContextRef,
} from "@/lib/api/companion";
import type { ApiInboxItem } from "@/lib/api/inbox";
import {
  markNotificationRead,
  type MiniNotification,
  type MiniNotificationKind,
  type MiniSourceKey,
} from "@/lib/api/mini";
import { formatRelative } from "@/lib/format";
import { useAssignInboxItem, useInbox, useResolveInboxItem } from "@/lib/hooks/use-inbox";
import { useMiniNotifications, useMiniSummary } from "@/lib/hooks/use-mini";
import {
  DEFAULT_MINI_PREFERENCES,
  loadMiniPreferences,
  matchesShortcut,
  saveMiniPreferences,
  shortcutFromEvent,
  shortcutLabel,
  type MiniPreferences,
} from "@/lib/mini-preferences";
import { cn } from "@/lib/utils";

const SOURCE_ICONS: Record<string, LucideIcon> = {
  email: Mail,
  teams: Users,
  slack: MessageSquare,
  whatsapp_business: MessageCircle,
  canary: Factory,
  industrial_alert: Factory,
  ml: Factory,
  mqtt: Factory,
  opcua: Factory,
  ai_task: Bot,
  ai_workforce: Bot,
  workforce: Bot,
  copilot: Bot,
  document: FileText,
  internal_task: Inbox,
  manual: Inbox,
};

const NOTIFICATION_ICONS: Record<MiniNotificationKind, LucideIcon> = {
  new_work: Inbox,
  approval: ShieldCheck,
  ai_result: Bot,
  production_alert: AlertTriangle,
  failed_ai: AlertTriangle,
};

const NOTIFICATION_TONES: Record<MiniNotificationKind, string> = {
  new_work: "border-border bg-muted/40 text-muted-foreground",
  approval: "border-warning/25 bg-warning/10 text-warning-foreground dark:text-warning",
  ai_result: "border-primary/25 bg-primary/10 text-primary",
  production_alert: "border-destructive/25 bg-destructive/10 text-destructive",
  failed_ai: "border-destructive/25 bg-destructive/10 text-destructive",
};

const RESOLVABLE_TYPES = new Set(["work_item", "task", "anomaly"]);
const TERMINAL_STATUSES = new Set([
  "completed",
  "resolved",
  "dismissed",
  "cancelled",
  "rejected",
  "failed",
]);
const INDUSTRIAL_SOURCES = new Set(["canary", "industrial_alert", "ml", "mqtt", "opcua"]);

function SourceGlyph({ source, className }: { source: string; className?: string }) {
  const Icon = SOURCE_ICONS[source] ?? Inbox;
  return <Icon className={className} aria-hidden="true" />;
}

function canResolve(item: ApiInboxItem): boolean {
  return RESOLVABLE_TYPES.has(item.item_type) && !TERMINAL_STATUSES.has(item.status);
}

function companionContext(item: ApiInboxItem): CompanionContextRef | string {
  if (item.work_item_id) {
    return { type: "work_item", id: item.work_item_id, label: item.title };
  }
  if (item.task_id) {
    return { type: "task", id: item.task_id, label: item.title };
  }
  if (item.investigation_id) {
    return { type: "investigation", id: item.investigation_id, label: item.title };
  }
  if (item.document_id) {
    return { type: "document", id: item.document_id, label: item.title };
  }
  return item.title;
}

function MiniLogo({ className }: { className?: string }) {
  return (
    <span
      className={cn(
        "flex size-8 shrink-0 items-center justify-center border border-foreground/15 bg-foreground font-display text-sm font-semibold text-background",
        className,
      )}
      aria-hidden="true"
    >
      H
    </span>
  );
}

function MiniCount({
  label,
  value,
  tone = "neutral",
}: {
  label: string;
  value: number;
  tone?: "neutral" | "warning" | "success";
}) {
  return (
    <span className="inline-flex items-baseline gap-1 font-mono text-[9px] uppercase tracking-[0.12em] text-muted-foreground">
      <span
        className={cn(
          "font-display text-sm font-semibold tracking-[-0.03em]",
          tone === "warning"
            ? "text-warning-foreground dark:text-warning"
            : tone === "success"
              ? "text-success"
              : "text-foreground",
        )}
      >
        {value}
      </span>
      {label}
    </span>
  );
}

function QuickAction({
  icon: Icon,
  label,
  onClick,
  disabled = false,
}: {
  icon: LucideIcon;
  label: string;
  onClick: () => void;
  disabled?: boolean;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      disabled={disabled}
      aria-label={label}
      title={label}
      className="inline-flex h-7 items-center gap-1 border bg-background px-1.5 text-[9px] font-medium text-muted-foreground transition-colors hover:border-primary/40 hover:text-foreground disabled:opacity-40"
    >
      <Icon className="size-3" aria-hidden="true" />
      {label}
    </button>
  );
}

function MiniWorkItem({
  item,
  currentEmployeeId,
  onOpen,
  onAssign,
  onAskAi,
  onCopilot,
  onResolve,
  busy,
}: {
  item: ApiInboxItem;
  currentEmployeeId: string | null;
  onOpen: () => void;
  onAssign: () => void;
  onAskAi: () => void;
  onCopilot: () => void;
  onResolve: () => void;
  busy: boolean;
}) {
  const approvalPending =
    item.approval_status === "pending" || item.status === "awaiting_approval";
  const assignedToMe = Boolean(
    currentEmployeeId && item.assigned_employee_id === currentEmployeeId,
  );
  const canAssign =
    RESOLVABLE_TYPES.has(item.item_type) &&
    !assignedToMe &&
    !TERMINAL_STATUSES.has(item.status);
  const showCopilot = INDUSTRIAL_SOURCES.has(item.source) || Boolean(item.anomaly_id);
  return (
    <article className="border-b px-3 py-3 last:border-b-0" aria-label={item.title}>
      <div className="flex min-w-0 items-center gap-1.5">
        <span className="flex size-5 shrink-0 items-center justify-center border bg-muted/30 text-muted-foreground">
          <SourceGlyph source={item.source} className="size-3" />
        </span>
        <span className="truncate font-mono text-[9px] uppercase tracking-[0.12em] text-muted-foreground">
          {item.source_label}
        </span>
        <span className="min-w-0 truncate text-[10px] text-muted-foreground">
          · {item.sender ?? "Originating system"}
        </span>
        <span className="ml-auto shrink-0 font-mono text-[9px] text-muted-foreground">
          {formatRelative(item.received_at)}
        </span>
      </div>
      <div className="mt-1.5 flex items-start gap-2">
        <h3 className="min-w-0 flex-1 text-[13px] font-semibold leading-5">{item.title}</h3>
        <PriorityLabel priority={item.priority} />
      </div>
      {item.context ? (
        <p className="mt-1 line-clamp-2 text-[11px] leading-4 text-muted-foreground">
          {item.context}
        </p>
      ) : null}
      <div className="mt-2 flex flex-wrap items-center gap-2">
        <StatusLabel status={item.status} />
        {approvalPending ? <StatusIndicator tone="warning" label="Approval" /> : null}
        {item.is_overdue ? <StatusIndicator tone="critical" label="Overdue" /> : null}
        {item.assigned_employee_name ? (
          <span className="truncate font-mono text-[9px] uppercase tracking-[0.08em] text-muted-foreground">
            {item.assigned_employee_name}
          </span>
        ) : null}
      </div>
      <div className="mt-2 flex flex-wrap gap-1">
        <QuickAction icon={ExternalLink} label="Open" onClick={onOpen} />
        {canAssign ? (
          <QuickAction
            icon={UserRound}
            label="Assign to me"
            onClick={onAssign}
            disabled={busy || !currentEmployeeId}
          />
        ) : null}
        <QuickAction icon={Sparkles} label="Ask AI" onClick={onAskAi} />
        {showCopilot ? (
          <QuickAction icon={Bot} label="Open Industrial Copilot" onClick={onCopilot} />
        ) : null}
        {approvalPending ? (
          <QuickAction icon={ShieldCheck} label="Review approval" onClick={onOpen} />
        ) : null}
        {canResolve(item) ? (
          <QuickAction
            icon={Check}
            label="Mark resolved"
            onClick={onResolve}
            disabled={busy}
          />
        ) : null}
      </div>
    </article>
  );
}

function MiniNotificationRow({
  notification,
  onClick,
}: {
  notification: MiniNotification;
  onClick: () => void;
}) {
  const Icon = NOTIFICATION_ICONS[notification.kind];
  return (
    <button
      type="button"
      onClick={onClick}
      className={cn(
        "flex w-full items-start gap-2.5 border-b px-3 py-3 text-left transition-colors last:border-b-0 hover:bg-muted/40",
        notification.unread && "bg-primary/[0.035]",
      )}
    >
      <span
        className={cn(
          "mt-0.5 flex size-7 shrink-0 items-center justify-center border",
          NOTIFICATION_TONES[notification.kind],
        )}
      >
        <Icon className="size-3.5" aria-hidden="true" />
      </span>
      <span className="min-w-0 flex-1">
        <span className="flex items-start gap-2">
          <span className="min-w-0 flex-1 text-[12px] font-medium leading-5">
            {notification.title}
          </span>
          {notification.unread ? (
            <span
              className="mt-1.5 size-1.5 shrink-0 rounded-full bg-primary"
              aria-label="Unread"
            />
          ) : null}
        </span>
        {notification.detail ? (
          <span className="mt-0.5 line-clamp-2 block text-[11px] leading-4 text-muted-foreground">
            {notification.detail}
          </span>
        ) : null}
        <span className="mt-1 flex items-center gap-2 font-mono text-[9px] uppercase tracking-[0.08em] text-muted-foreground">
          {notification.kind.replaceAll("_", " ")}
          <span aria-hidden="true">·</span>
          {formatRelative(notification.created_at)}
        </span>
      </span>
    </button>
  );
}

export function MiniAssistant({
  organizationId,
  userId,
}: {
  organizationId: string;
  userId: string;
}) {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const { openCompanion } = useShell();
  const summaryQuery = useMiniSummary();
  const [tab, setTab] = useState<"work" | "notifications">("work");
  const [preferences, setPreferences] = useState<MiniPreferences>(() =>
    loadMiniPreferences(organizationId, userId),
  );
  const [activeSource, setActiveSource] = useState<MiniSourceKey>(
    () => loadMiniPreferences(organizationId, userId).defaultSource,
  );
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [draft, setDraft] = useState<MiniPreferences>(preferences);
  const [recordingShortcut, setRecordingShortcut] = useState(false);
  const [actionMessage, setActionMessage] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [busyItemId, setBusyItemId] = useState<string | null>(null);
  const [aiMode, setAiMode] = useState<"ask" | "task">("ask");
  const [aiInput, setAiInput] = useState("");
  const [aiPending, setAiPending] = useState(false);
  const [aiError, setAiError] = useState<string | null>(null);
  const [aiConversationId, setAiConversationId] = useState<string | null>(null);
  const [aiAnswer, setAiAnswer] = useState<{
    content: string;
    citations: CompanionCitation[];
    usedLlm: boolean;
  } | null>(null);
  const [createdTaskId, setCreatedTaskId] = useState<string | null>(null);
  const aiInputRef = useRef<HTMLTextAreaElement>(null);

  const expanded = preferences.expanded;
  const summary = summaryQuery.data;
  const currentEmployeeId = summary?.current_employee_id ?? null;
  const itemsQuery = useInbox(
    {
      source_group: activeSource,
      sort: "updated",
      direction: "desc",
      limit: 20,
    },
    expanded && tab === "work",
  );
  const notificationsQuery = useMiniNotifications(expanded && tab === "notifications");
  const assignItem = useAssignInboxItem();
  const resolveItem = useResolveInboxItem();

  const availableSources = useMemo(
    () => (summary?.sources ?? []).filter((source) => source.available),
    [summary?.sources],
  );

  const setExpanded = useCallback(
    (next: boolean) => {
      setPreferences((current) => {
        const updated = { ...current, expanded: next };
        saveMiniPreferences(organizationId, userId, updated);
        return updated;
      });
    },
    [organizationId, userId],
  );

  const updatePreferences = useCallback(
    (patch: Partial<MiniPreferences>) => {
      setPreferences((current) => {
        const updated = { ...current, ...patch };
        saveMiniPreferences(organizationId, userId, updated);
        return updated;
      });
    },
    [organizationId, userId],
  );

  useEffect(() => {
    const stored = loadMiniPreferences(organizationId, userId);
    setPreferences(stored);
    setActiveSource(stored.defaultSource);
  }, [organizationId, userId]);

  useEffect(() => {
    if (preferences.defaultSource !== activeSource) {
      setActiveSource(preferences.defaultSource);
    }
  }, [activeSource, preferences.defaultSource]);

  useEffect(() => {
    if (!summary) return;
    const available = new Set(availableSources.map((source) => source.key));
    if (!available.has(activeSource)) {
      setActiveSource("all");
      updatePreferences({ defaultSource: "all" });
    }
  }, [activeSource, availableSources, summary, updatePreferences]);

  useEffect(() => {
    if (!expanded || !summary?.revision) return;
    void queryClient.invalidateQueries({ queryKey: ["inbox"] });
  }, [expanded, queryClient, summary?.revision]);

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (settingsOpen || recordingShortcut) return;
      if (event.defaultPrevented) return;
      if (matchesShortcut(event, preferences.shortcut)) {
        const target = event.target;
        if (
          target instanceof HTMLElement &&
          target.closest("input, textarea, select, [contenteditable='true']")
        ) {
          return;
        }
        event.preventDefault();
        setExpanded(!preferences.expanded);
        return;
      }
      if (event.key === "Escape" && preferences.expanded) {
        event.preventDefault();
        setExpanded(false);
      }
    };
    document.addEventListener("keydown", onKeyDown);
    return () => document.removeEventListener("keydown", onKeyDown);
  }, [
    preferences.expanded,
    preferences.shortcut,
    recordingShortcut,
    setExpanded,
    settingsOpen,
  ]);

  const refreshMini = useCallback(() => {
    void queryClient.invalidateQueries({ queryKey: ["mini"] });
    void queryClient.invalidateQueries({ queryKey: ["inbox"] });
  }, [queryClient]);

  const openItem = useCallback(
    (item: ApiInboxItem) => {
      navigate(`/inbox?item=${encodeURIComponent(`${item.item_type}:${item.item_id}`)}`);
      setExpanded(false);
    },
    [navigate, setExpanded],
  );

  const assignToMe = useCallback(
    async (item: ApiInboxItem) => {
      if (!currentEmployeeId) return;
      setBusyItemId(item.id);
      setActionError(null);
      try {
        await assignItem.mutateAsync({
          itemType: item.item_type,
          itemId: item.item_id,
          assignedEmployeeId: currentEmployeeId,
        });
        setActionMessage(`Assigned “${item.title}” to you.`);
        refreshMini();
      } catch (error) {
        setActionError(
          error instanceof Error ? error.message : "The item could not be assigned.",
        );
      } finally {
        setBusyItemId(null);
      }
    },
    [assignItem, currentEmployeeId, refreshMini],
  );

  const resolve = useCallback(
    async (item: ApiInboxItem) => {
      setBusyItemId(item.id);
      setActionError(null);
      try {
        await resolveItem.mutateAsync({
          itemType: item.item_type,
          itemId: item.item_id,
          note: "Resolved from Humisense Mini.",
        });
        setActionMessage(`Resolved “${item.title}”.`);
        refreshMini();
      } catch (error) {
        setActionError(
          error instanceof Error ? error.message : "The item could not be resolved.",
        );
      } finally {
        setBusyItemId(null);
      }
    },
    [refreshMini, resolveItem],
  );

  const openNotification = useCallback(
    async (notification: MiniNotification) => {
      if (notification.notification_id) {
        try {
          await markNotificationRead(notification.notification_id);
        } catch {
          // Navigation is still useful if the read receipt fails.
        }
      }
      refreshMini();
      navigate(notification.href);
      setExpanded(false);
    },
    [navigate, refreshMini, setExpanded],
  );

  const ensureConversation = useCallback(
    async (title: string) => {
      if (aiConversationId) return aiConversationId;
      const conversation = await createCompanionConversation({
        title: title.slice(0, 80),
      });
      setAiConversationId(conversation.id);
      return conversation.id;
    },
    [aiConversationId],
  );

  const askAi = useCallback(
    async (text: string) => {
      const prompt = text.trim();
      if (!prompt || aiPending) return;
      setAiPending(true);
      setAiError(null);
      setCreatedTaskId(null);
      try {
        const conversationId = await ensureConversation(prompt);
        if (aiMode === "task") {
          const handoff = await handoffCompanionConversation(conversationId, {
            type: "task",
            title: prompt.slice(0, 255),
            instructions: "Created from the Humisense Mini assistant.",
          });
          setCreatedTaskId(handoff.task_id);
          setAiAnswer({
            content: handoff.message,
            citations: [],
            usedLlm: false,
          });
          setAiInput("");
          setAiMode("ask");
          return;
        }
        const detail = await sendCompanionMessage(conversationId, { content: prompt });
        const answer = [...detail.messages]
          .reverse()
          .find((message) => message.role === "assistant");
        setAiAnswer({
          content: answer?.content ?? "The companion returned no answer.",
          citations: answer?.citations ?? [],
          usedLlm: answer?.used_llm ?? false,
        });
        setAiInput("");
      } catch (error) {
        setAiError(
          error instanceof Error ? error.message : "The companion request failed.",
        );
      } finally {
        setAiPending(false);
      }
    },
    [aiMode, aiPending, ensureConversation],
  );

  const submitAi = (event: FormEvent) => {
    event.preventDefault();
    void askAi(aiInput);
  };

  const startTaskMode = () => {
    setAiMode("task");
    window.setTimeout(() => aiInputRef.current?.focus(), 0);
  };

  const openSettings = () => {
    setDraft(preferences);
    setRecordingShortcut(false);
    setSettingsOpen(true);
  };

  const saveSettings = () => {
    updatePreferences(draft);
    setSettingsOpen(false);
  };

  const handleShortcutRecord = (event: ReactKeyboardEvent<HTMLButtonElement>) => {
    event.preventDefault();
    event.stopPropagation();
    if (event.key === "Escape") {
      setRecordingShortcut(false);
      return;
    }
    const shortcut = shortcutFromEvent(event.nativeEvent);
    if (shortcut) {
      setDraft((current) => ({ ...current, shortcut }));
      setRecordingShortcut(false);
    }
  };

  const sources =
    availableSources.length > 0
      ? availableSources
      : [{ key: "all" as const, label: "All", available: true, count: 0 }];
  const badge = summary?.notification_badge ?? 0;
  const items = itemsQuery.data?.items ?? [];

  if (!expanded) {
    return (
      <button
        type="button"
        onClick={() => setExpanded(true)}
        aria-label="Open Humisense Mini"
        aria-expanded={false}
        aria-controls="humisense-mini-panel"
        className="fixed bottom-4 right-4 z-50 flex h-12 items-center gap-2 border bg-card px-3 text-left shadow-xl transition-colors hover:border-primary/40"
      >
        <MiniLogo className="size-7" />
        <span className="hidden sm:block">
          <span className="block font-display text-xs font-semibold leading-4">Mini</span>
          <span className="block font-mono text-[8px] uppercase tracking-[0.12em] text-muted-foreground">
            {summary ? `${summary.open_count} open` : "Work & AI"}
          </span>
        </span>
        {preferences.showBadge && badge > 0 ? (
          <span
            className="absolute -right-1.5 -top-1.5 flex min-w-5 items-center justify-center rounded-full bg-primary px-1 font-mono text-[9px] font-semibold text-primary-foreground"
            aria-label={`${badge} unread notifications`}
          >
            {badge > 99 ? "99+" : badge}
          </span>
        ) : null}
        <span className="sr-only">
          {summary ? `${summary.open_count} open items, ${summary.resolved_count} resolved` : ""}
        </span>
      </button>
    );
  }

  return (
    <>
      <section
        id="humisense-mini-panel"
        role="region"
        aria-label="Humisense Mini"
        className="fixed inset-x-3 bottom-3 z-50 flex max-h-[calc(100dvh-1.5rem)] flex-col border bg-card shadow-2xl sm:inset-x-auto sm:bottom-4 sm:right-4 sm:max-h-[calc(100vh-2rem)] sm:w-[26rem]"
      >
        <header className="border-b px-3 py-3">
          <div className="flex items-start gap-2.5">
            <MiniLogo />
            <div className="min-w-0 flex-1">
              <div className="flex items-center gap-2">
                <h2 className="font-display text-sm font-semibold tracking-tight">
                  Humisense Mini
                </h2>
                <StatusIndicator tone="ai" label="Live" compact />
              </div>
              <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1">
                <MiniCount label="open" value={summary?.open_count ?? 0} tone="warning" />
                <MiniCount
                  label="resolved"
                  value={summary?.resolved_count ?? 0}
                  tone="success"
                />
                <span className="font-mono text-[9px] uppercase tracking-[0.1em] text-muted-foreground">
                  Updated {formatRelative(summary?.last_updated_at ?? summary?.generated_at)}
                </span>
              </div>
            </div>
            <div className="flex shrink-0 items-center gap-1">
              <button
                type="button"
                onClick={() => {
                  navigate("/inbox");
                  setExpanded(false);
                }}
                aria-label="Open full inbox"
                title="Open full inbox"
                className="flex size-7 items-center justify-center border text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
              >
                <PanelRightOpen className="size-3.5" aria-hidden="true" />
              </button>
              <button
                type="button"
                onClick={openSettings}
                aria-label="Mini settings"
                title="Mini settings"
                className="flex size-7 items-center justify-center border text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
              >
                <Settings className="size-3.5" aria-hidden="true" />
              </button>
              <button
                type="button"
                onClick={() => setExpanded(false)}
                aria-label="Collapse Humisense Mini"
                title="Collapse"
                className="flex size-7 items-center justify-center border text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
              >
                <ChevronDown className="size-3.5" aria-hidden="true" />
              </button>
            </div>
          </div>
        </header>

        <div role="tablist" aria-label="Mini views" className="flex border-b">
          <button
            type="button"
            role="tab"
            aria-selected={tab === "work"}
            onClick={() => setTab("work")}
            className={cn(
              "flex flex-1 items-center justify-center gap-1.5 border-b-2 px-2 py-2 text-[11px] font-medium transition-colors",
              tab === "work"
                ? "border-primary text-foreground"
                : "border-transparent text-muted-foreground hover:text-foreground",
            )}
          >
            <Inbox className="size-3.5" aria-hidden="true" />
            Work
            {summary ? <span className="font-mono text-[9px]">{summary.open_count}</span> : null}
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={tab === "notifications"}
            onClick={() => setTab("notifications")}
            className={cn(
              "flex flex-1 items-center justify-center gap-1.5 border-b-2 px-2 py-2 text-[11px] font-medium transition-colors",
              tab === "notifications"
                ? "border-primary text-foreground"
                : "border-transparent text-muted-foreground hover:text-foreground",
            )}
          >
            <AlertTriangle className="size-3.5" aria-hidden="true" />
            Notifications
            {preferences.showBadge && badge > 0 ? (
              <span className="rounded-full bg-primary px-1 font-mono text-[8px] text-primary-foreground">
                {badge > 99 ? "99+" : badge}
              </span>
            ) : null}
          </button>
        </div>

        {tab === "work" ? (
          <div
            role="group"
            aria-label="Filter work by source"
            className="flex gap-1 overflow-x-auto border-b px-2 py-2"
          >
            {sources.map((source) => (
              <button
                key={source.key}
                type="button"
                onClick={() => {
                  setActiveSource(source.key);
                  updatePreferences({ defaultSource: source.key });
                }}
                aria-pressed={activeSource === source.key}
                className={cn(
                  "inline-flex shrink-0 items-center gap-1 border px-2 py-1 text-[9px] font-medium uppercase tracking-[0.08em] transition-colors",
                  activeSource === source.key
                    ? "border-foreground bg-foreground text-background"
                    : "bg-background text-muted-foreground hover:border-primary/40 hover:text-foreground",
                )}
              >
                {source.label}
                {source.count > 0 ? (
                  <span className="font-mono opacity-70">{source.count}</span>
                ) : null}
              </button>
            ))}
          </div>
        ) : null}

        <div className="min-h-0 flex-1 overflow-y-auto">
          {tab === "work" ? (
            itemsQuery.isLoading ? (
              <div className="px-4 py-8 text-center text-xs text-muted-foreground">
                Loading work…
              </div>
            ) : itemsQuery.error ? (
              <div className="border-b bg-destructive/5 px-4 py-3 text-xs text-destructive">
                Work is unavailable.{" "}
                {itemsQuery.error instanceof Error ? itemsQuery.error.message : ""}
              </div>
            ) : items.length === 0 ? (
              <div className="px-4 py-10 text-center">
                <CheckCircle2 className="mx-auto size-5 text-success" aria-hidden="true" />
                <p className="mt-2 text-sm font-medium">You are caught up.</p>
                <p className="mt-1 text-xs text-muted-foreground">No open work in this source.</p>
              </div>
            ) : (
              items.map((item) => (
                <MiniWorkItem
                  key={item.id}
                  item={item}
                  currentEmployeeId={currentEmployeeId}
                  onOpen={() => openItem(item)}
                  onAssign={() => void assignToMe(item)}
                  onAskAi={() => {
                    openCompanion(companionContext(item));
                    setExpanded(false);
                  }}
                  onCopilot={() => {
                    navigate("/copilot");
                    setExpanded(false);
                  }}
                  onResolve={() => void resolve(item)}
                  busy={busyItemId === item.id}
                />
              ))
            )
          ) : notificationsQuery.isLoading ? (
            <div className="px-4 py-8 text-center text-xs text-muted-foreground">
              Loading notifications…
            </div>
          ) : notificationsQuery.error ? (
            <div className="border-b bg-destructive/5 px-4 py-3 text-xs text-destructive">
              Notifications are unavailable.{" "}
              {notificationsQuery.error instanceof Error
                ? notificationsQuery.error.message
                : ""}
            </div>
          ) : (notificationsQuery.data?.items.length ?? 0) === 0 ? (
            <div className="px-4 py-10 text-center">
              <CheckCircle2 className="mx-auto size-5 text-success" aria-hidden="true" />
              <p className="mt-2 text-sm font-medium">No important updates.</p>
              <p className="mt-1 text-xs text-muted-foreground">
                Approvals, production alerts and AI results appear here.
              </p>
            </div>
          ) : (
            notificationsQuery.data?.items.map((notification) => (
              <MiniNotificationRow
                key={notification.id}
                notification={notification}
                onClick={() => void openNotification(notification)}
              />
            ))
          )}
        </div>

        {actionMessage || actionError ? (
          <div
            role="status"
            className={cn(
              "border-t px-3 py-2 text-[11px]",
              actionError ? "bg-destructive/5 text-destructive" : "bg-success/5 text-success",
            )}
          >
            {actionError ?? actionMessage}
          </div>
        ) : null}

        <div className="border-t px-3 py-2.5">
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-1">
              <StatusIndicator tone="ai" label="AI companion" />
              <div className="ml-1 flex border">
                <button
                  type="button"
                  aria-pressed={aiMode === "ask"}
                  onClick={() => setAiMode("ask")}
                  className={cn(
                    "px-1.5 py-0.5 font-mono text-[8px] uppercase tracking-[0.08em]",
                    aiMode === "ask" ? "bg-foreground text-background" : "text-muted-foreground",
                  )}
                >
                  Ask
                </button>
                <button
                  type="button"
                  aria-pressed={aiMode === "task"}
                  onClick={() => setAiMode("task")}
                  className={cn(
                    "border-l px-1.5 py-0.5 font-mono text-[8px] uppercase tracking-[0.08em]",
                    aiMode === "task" ? "bg-foreground text-background" : "text-muted-foreground",
                  )}
                >
                  Task
                </button>
              </div>
            </div>
            <button
              type="button"
              onClick={() => {
                navigate("/companion");
                setExpanded(false);
              }}
              disabled={!aiConversationId}
              className="font-mono text-[8px] uppercase tracking-[0.1em] text-primary disabled:text-muted-foreground"
            >
              Open full conversation
            </button>
          </div>

          {aiAnswer ? (
            <div className="mt-2 border bg-muted/25 px-2 py-2">
              <p className="line-clamp-4 whitespace-pre-wrap text-[11px] leading-4">
                {aiAnswer.content}
              </p>
              <div className="mt-1 flex items-center gap-2 font-mono text-[8px] uppercase tracking-[0.08em] text-muted-foreground">
                {aiAnswer.usedLlm ? "Grounded model answer" : "Deterministic fallback"}
                {aiAnswer.citations.length > 0
                  ? ` · ${aiAnswer.citations.length} sources`
                  : ""}
                {createdTaskId ? (
                  <button
                    type="button"
                    onClick={() => navigate(`/inbox?item=task:${createdTaskId}`)}
                    className="ml-auto text-primary"
                  >
                    Open task
                  </button>
                ) : null}
              </div>
            </div>
          ) : null}

          <div className="mt-2 flex flex-wrap gap-1">
            <button
              type="button"
              onClick={() =>
                void askAi("Summarize my highest-priority open work and pending approvals.")
              }
              disabled={aiPending}
              className="border bg-background px-1.5 py-0.5 text-[9px] text-muted-foreground hover:border-primary/40 hover:text-foreground disabled:opacity-50"
            >
              Summarize work
            </button>
            <button
              type="button"
              onClick={() =>
                void askAi("Draft a concise response to my most urgent open work item.")
              }
              disabled={aiPending}
              className="border bg-background px-1.5 py-0.5 text-[9px] text-muted-foreground hover:border-primary/40 hover:text-foreground disabled:opacity-50"
            >
              Draft response
            </button>
            <button
              type="button"
              onClick={startTaskMode}
              className="border bg-background px-1.5 py-0.5 text-[9px] text-muted-foreground hover:border-primary/40 hover:text-foreground"
            >
              Create task
            </button>
          </div>

          {aiError ? (
            <p role="alert" className="mt-1.5 text-[10px] text-destructive">
              {aiError}
            </p>
          ) : null}

          <form onSubmit={submitAi} className="mt-2 flex items-end gap-1.5">
            <label className="flex-1">
              <span className="sr-only">
                {aiMode === "task" ? "Task title" : "Message the AI Companion"}
              </span>
              <textarea
                ref={aiInputRef}
                value={aiInput}
                onChange={(event) => setAiInput(event.target.value)}
                onKeyDown={(event) => {
                  if (event.key === "Enter" && !event.shiftKey) {
                    event.preventDefault();
                    void askAi(aiInput);
                  }
                }}
                rows={1}
                placeholder={
                  aiMode === "task"
                    ? "Task title, then Enter to create…"
                    : "Ask about work, assets or approvals…"
                }
                className="w-full resize-none border bg-background px-2 py-1.5 text-[11px] leading-4 outline-none placeholder:text-muted-foreground/70 focus:border-primary"
              />
            </label>
            <Button
              type="submit"
              size="icon"
              className="size-8"
              disabled={!aiInput.trim() || aiPending}
              aria-label={aiMode === "task" ? "Create task from Mini" : "Send message"}
            >
              {aiMode === "task" ? <Check aria-hidden="true" /> : <ArrowUp aria-hidden="true" />}
            </Button>
          </form>
          <p className="mt-1 flex items-center gap-1 font-mono text-[8px] uppercase tracking-[0.1em] text-muted-foreground">
            <Sparkles className="size-2.5 text-primary/70" aria-hidden="true" />
            Private · cited · audited
            <span className="ml-auto">{shortcutLabel(preferences.shortcut)}</span>
          </p>
        </div>
      </section>

      <Dialog
        open={settingsOpen}
        onOpenChange={setSettingsOpen}
        title="Mini settings"
        description="Preferences are saved for this user and organization on this browser."
        size="sm"
        footer={
          <>
            <Button
              variant="ghost"
              onClick={() =>
                setDraft({ ...DEFAULT_MINI_PREFERENCES, expanded: preferences.expanded })
              }
            >
              Reset
            </Button>
            <Button variant="ghost" onClick={() => setSettingsOpen(false)}>
              Cancel
            </Button>
            <Button onClick={saveSettings}>Save preferences</Button>
          </>
        }
      >
        <div className="space-y-4">
          <label className="block">
            <span className="eyebrow text-muted-foreground">Default source</span>
            <select
              value={draft.defaultSource}
              onChange={(event) =>
                setDraft((current) => ({
                  ...current,
                  defaultSource: event.target.value as MiniSourceKey,
                }))
              }
              className="mt-2 h-9 w-full border bg-background px-2 text-sm outline-none focus:border-primary"
            >
              {sources.map((source) => (
                <option key={source.key} value={source.key}>
                  {source.label}
                </option>
              ))}
            </select>
          </label>
          <div>
            <span className="eyebrow text-muted-foreground">Keyboard shortcut</span>
            <button
              type="button"
              onClick={() => setRecordingShortcut(true)}
              onKeyDown={handleShortcutRecord}
              aria-label="Record Mini keyboard shortcut"
              className={cn(
                "mt-2 flex h-9 w-full items-center justify-center border bg-background px-2 font-mono text-xs uppercase tracking-[0.1em] outline-none transition-colors",
                recordingShortcut ? "border-primary text-primary" : "text-foreground",
              )}
            >
              {recordingShortcut ? "Press a shortcut…" : shortcutLabel(draft.shortcut)}
            </button>
            <p className="mt-1 text-[11px] text-muted-foreground">
              Use at least one modifier, for example Alt + M or Ctrl + Shift + M.
            </p>
          </div>
          <label className="flex items-start gap-2 text-sm">
            <input
              type="checkbox"
              checked={draft.showBadge}
              onChange={(event) =>
                setDraft((current) => ({ ...current, showBadge: event.target.checked }))
              }
              className="mt-0.5"
            />
            <span>
              Show notification badge
              <span className="mt-0.5 block text-[11px] text-muted-foreground">
                Counts important work and unread notifications.
              </span>
            </span>
          </label>
        </div>
      </Dialog>
    </>
  );
}
