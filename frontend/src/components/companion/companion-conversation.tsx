import { ArrowUp, CornerDownLeft, FileText, Sparkles } from "lucide-react";
import { useEffect, useRef, useState, type FormEvent } from "react";

import { StatusIndicator } from "@/components/shell/status-indicator";
import { Button } from "@/components/ui/button";
import {
  createCompanionConversation,
  fetchCompanionConversation,
  sendCompanionMessage,
  type CompanionCitation,
  type CompanionContextRef,
  type CompanionConversationDetail,
  type CompanionMessage,
} from "@/lib/api/companion";
import { cn } from "@/lib/utils";

const DEFAULT_SUGGESTIONS = [
  "Summarize my highest-risk open work.",
  "What decisions are waiting for approval?",
  "Which assets need attention this shift?",
  "Help me prepare a handover note.",
];

function welcome(contextLabel?: string): CompanionMessage {
  return {
    id: "welcome",
    organization_id: "",
    conversation_id: "",
    sender_user_id: null,
    sequence: 0,
    role: "assistant",
    content: contextLabel
      ? `I have ${contextLabel} in context. I can summarize the situation, find related work, or prepare a decision brief. What do you need?`
      : "I can summarize open work, production signals and approvals. What do you need?",
    token_count: null,
    metadata_json: {},
    citations: [],
    context_refs: [],
    provider: null,
    model: null,
    used_llm: false,
    created_at: new Date().toISOString(),
  };
}

function CitationList({ citations }: { citations: CompanionCitation[] }) {
  if (citations.length === 0) return null;
  return (
    <details className="mt-2 border-t pt-2 text-[11px] text-muted-foreground">
      <summary className="cursor-pointer font-mono text-[9px] uppercase tracking-[0.1em]">
        {citations.length} source{citations.length === 1 ? "" : "s"}
      </summary>
      <ul className="mt-2 space-y-1.5">
        {citations.slice(0, 8).map((citation) => (
          <li key={citation.citation_id} className="flex gap-2">
            <span className="font-mono text-[9px] text-primary">[{citation.citation_id}]</span>
            <span>
              <span className="font-medium text-foreground">{citation.title}</span>
              <span className="ml-1 font-mono text-[9px] uppercase tracking-[0.08em]">
                {citation.source_type}
              </span>
            </span>
          </li>
        ))}
      </ul>
    </details>
  );
}

function MessageBubble({ message }: { message: CompanionMessage }) {
  const isAssistant = message.role === "assistant";
  return (
    <div className={cn("flex gap-2.5", !isAssistant && "justify-end")}>
      {isAssistant ? (
        <span className="mt-0.5 flex size-6 shrink-0 items-center justify-center border bg-foreground font-display text-[10px] font-semibold text-background">
          H
        </span>
      ) : null}
      <div
        className={cn(
          "max-w-[86%] border px-3 py-2.5 text-sm leading-6",
          isAssistant
            ? "border-border/80 bg-muted/30 text-foreground"
            : "border-primary/25 bg-primary/10 text-foreground",
        )}
      >
        <p className="whitespace-pre-wrap">{message.content}</p>
        {isAssistant ? (
          <>
            <CitationList citations={message.citations} />
            {message.content ? (
              <p className="mt-2 flex items-center gap-1 font-mono text-[8px] uppercase tracking-[0.1em] text-muted-foreground/80">
                <FileText className="size-2.5" aria-hidden="true" />
                {message.used_llm ? "Grounded model answer" : "Deterministic fallback"}
              </p>
            ) : null}
          </>
        ) : null}
      </div>
    </div>
  );
}

export function CompanionConversation({
  contextLabel,
  contextRef,
  conversationId,
  refreshKey = 0,
  suggestions = DEFAULT_SUGGESTIONS,
  compact = false,
  className,
  onConversationCreated,
  onConversationChanged,
  onDetailChange,
}: {
  contextLabel?: string;
  contextRef?: CompanionContextRef;
  conversationId?: string;
  refreshKey?: number;
  suggestions?: string[];
  compact?: boolean;
  className?: string;
  onConversationCreated?: (conversationId: string) => void;
  onConversationChanged?: () => void;
  onDetailChange?: (detail: CompanionConversationDetail) => void;
}) {
  const [activeId, setActiveId] = useState<string | undefined>(conversationId);
  const [detail, setDetail] = useState<CompanionConversationDetail | null>(null);
  const [input, setInput] = useState("");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const scrollRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    setActiveId(conversationId);
    if (!conversationId) {
      setDetail(null);
      return;
    }
    let cancelled = false;
    setPending(true);
    fetchCompanionConversation(conversationId)
      .then((next) => {
        if (cancelled) return;
        setDetail(next);
        onDetailChange?.(next);
      })
      .catch((fetchError) => {
        if (cancelled) return;
        setError(
          fetchError instanceof Error
            ? fetchError.message
            : "The companion conversation could not be loaded.",
        );
      })
      .finally(() => {
        if (!cancelled) setPending(false);
      });
    return () => {
      cancelled = true;
    };
  }, [conversationId, refreshKey, onDetailChange]);

  const messages = detail?.messages.length ? detail.messages : [welcome(contextLabel)];

  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: "smooth" });
  }, [messages.length, pending]);

  const send = async (text: string) => {
    const prompt = text.trim();
    if (!prompt || pending) return;
    setInput("");
    setError(null);
    setPending(true);
    const refs = contextRef ? [contextRef] : [];
    try {
      let targetId = activeId;
      if (!targetId) {
        const conversation = await createCompanionConversation({
          title: prompt.slice(0, 80),
          context_refs: refs,
        });
        targetId = conversation.id;
        setActiveId(targetId);
        onConversationCreated?.(targetId);
      }
      const next = await sendCompanionMessage(targetId, {
        content: prompt,
        context_refs: refs,
      });
      setDetail(next);
      onDetailChange?.(next);
      onConversationChanged?.();
    } catch (sendError) {
      setError(
        sendError instanceof Error
          ? sendError.message
          : "The companion request failed. Check the workspace connection.",
      );
    } finally {
      setPending(false);
    }
  };

  const onSubmit = (event: FormEvent) => {
    event.preventDefault();
    void send(input);
  };

  return (
    <div className={cn("flex min-h-0 flex-1 flex-col", className)}>
      <div className="flex items-center justify-between gap-3 border-b px-4 py-3">
        <StatusIndicator
          tone="ai"
          label={pending ? "Reading authorized context" : "Companion ready"}
        />
        <span className="max-w-[55%] truncate font-mono text-[9px] uppercase tracking-[0.14em] text-muted-foreground">
          {contextLabel ? `Context: ${contextLabel}` : "Private · audited"}
        </span>
      </div>

      <div ref={scrollRef} className="min-h-0 flex-1 overflow-y-auto px-4 py-4">
        <div className={cn("space-y-4", !compact && "mx-auto max-w-2xl")}>
          {messages.map((message) => (
            <MessageBubble key={message.id} message={message} />
          ))}
          {pending ? (
            <div
              className="flex items-center gap-2.5 text-xs text-muted-foreground"
              aria-live="polite"
            >
              <span className="flex size-6 items-center justify-center border bg-foreground font-display text-[10px] font-semibold text-background">
                H
              </span>
              <span className="flex items-center gap-1">
                <span className="size-1 animate-pulse rounded-full bg-primary" />
                <span className="size-1 animate-pulse rounded-full bg-primary [animation-delay:120ms]" />
                <span className="size-1 animate-pulse rounded-full bg-primary [animation-delay:240ms]" />
                <span className="ml-1">Reading authorized context</span>
              </span>
            </div>
          ) : null}
          {error ? (
            <div
              role="alert"
              className="border border-destructive/30 bg-destructive/5 px-3 py-2 text-xs text-destructive"
            >
              {error}
            </div>
          ) : null}
        </div>
      </div>

      <div className="border-t px-4 py-3">
        <div className="mb-2 flex flex-wrap gap-1.5">
          {suggestions.slice(0, compact ? 2 : 4).map((suggestion) => (
            <button
              key={suggestion}
              type="button"
              onClick={() => void send(suggestion)}
              disabled={pending}
              className="border bg-background px-2 py-1 text-left text-[11px] leading-4 text-muted-foreground transition-colors hover:border-primary/40 hover:text-foreground disabled:opacity-50"
            >
              {suggestion}
            </button>
          ))}
        </div>
        <form onSubmit={onSubmit} className="flex items-end gap-2">
          <label className="flex-1">
            <span className="sr-only">Message the AI Companion</span>
            <textarea
              value={input}
              onChange={(event) => setInput(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === "Enter" && !event.shiftKey) {
                  event.preventDefault();
                  void send(input);
                }
              }}
              rows={2}
              placeholder="Ask about work, assets, approvals or the shift…"
              className="w-full resize-none border bg-background px-3 py-2 text-sm leading-5 outline-none transition-colors placeholder:text-muted-foreground/70 focus:border-primary"
            />
          </label>
          <Button
            type="submit"
            size="icon"
            disabled={!input.trim() || pending}
            aria-label="Send message"
          >
            <ArrowUp aria-hidden="true" />
          </Button>
        </form>
        <p className="mt-2 flex items-center gap-1.5 font-mono text-[9px] uppercase tracking-[0.1em] text-muted-foreground">
          <CornerDownLeft className="size-2.5" aria-hidden="true" />
          Enter to send · Shift + Enter for a new line
          <Sparkles className="ml-auto size-2.5 text-primary/70" aria-hidden="true" />
          Private · cited · audited
        </p>
      </div>
    </div>
  );
}
