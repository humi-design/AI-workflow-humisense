import { ArrowUp, CornerDownLeft, Sparkles } from "lucide-react";
import { useEffect, useRef, useState, type FormEvent } from "react";

import { StatusIndicator } from "@/components/shell/status-indicator";
import { Button } from "@/components/ui/button";
import { companionPrompts, companionReplies } from "@/lib/demo-data";
import { cn } from "@/lib/utils";

interface Message {
  id: string;
  role: "user" | "assistant";
  content: string;
}

function replyFor(prompt: string): string {
  const lower = prompt.toLowerCase();
  if (lower.includes("line 3") || lower.includes("torque")) return companionReplies.line3;
  if (lower.includes("approval") || lower.includes("risk")) return companionReplies.approval;
  if (lower.includes("shift") || lower.includes("brief")) return companionReplies.shift;
  return companionReplies.default;
}

function initialMessages(contextLabel?: string): Message[] {
  return [
    {
      id: "welcome",
      role: "assistant",
      content: contextLabel
        ? `I have ${contextLabel} in context. I can summarize the situation, find related work, or prepare a decision brief. What do you need?`
        : "I have the North River workspace in context. I can summarize the operation, find risk, or prepare a briefing. What do you need?",
    },
  ];
}

export function CompanionConversation({
  contextLabel,
  suggestions = companionPrompts,
  compact = false,
  className,
}: {
  contextLabel?: string;
  suggestions?: string[];
  compact?: boolean;
  className?: string;
}) {
  const [messages, setMessages] = useState<Message[]>(() => initialMessages(contextLabel));
  const [input, setInput] = useState("");
  const [pending, setPending] = useState(false);
  const scrollRef = useRef<HTMLDivElement>(null);
  const timerRef = useRef<number | null>(null);

  useEffect(() => {
    return () => {
      if (timerRef.current) window.clearTimeout(timerRef.current);
    };
  }, []);

  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: "smooth" });
  }, [messages, pending]);

  const send = (text: string) => {
    const prompt = text.trim();
    if (!prompt || pending) return;
    setMessages((current) => [
      ...current,
      { id: `user-${Date.now()}`, role: "user", content: prompt },
    ]);
    setInput("");
    setPending(true);
    timerRef.current = window.setTimeout(() => {
      setMessages((current) => [
        ...current,
        { id: `assistant-${Date.now()}`, role: "assistant", content: replyFor(prompt) },
      ]);
      setPending(false);
    }, 420);
  };

  const onSubmit = (event: FormEvent) => {
    event.preventDefault();
    send(input);
  };

  return (
    <div className={cn("flex min-h-0 flex-1 flex-col", className)}>
      <div className="flex items-center justify-between gap-3 border-b px-4 py-3">
        <StatusIndicator tone="ai" label="Companion ready" />
        <span className="font-mono text-[9px] uppercase tracking-[0.14em] text-muted-foreground">
          Demo conversation
        </span>
      </div>

      <div ref={scrollRef} className="min-h-0 flex-1 overflow-y-auto px-4 py-4">
        <div className={cn("space-y-4", !compact && "mx-auto max-w-2xl")}>
          {messages.map((message) => (
            <div
              key={message.id}
              className={cn("flex gap-2.5", message.role === "user" && "justify-end")}
            >
              {message.role === "assistant" ? (
                <span className="mt-0.5 flex size-6 shrink-0 items-center justify-center border bg-foreground font-display text-[10px] font-semibold text-background">
                  H
                </span>
              ) : null}
              <div
                className={cn(
                  "max-w-[86%] border px-3 py-2.5 text-sm leading-6",
                  message.role === "assistant"
                    ? "border-border/80 bg-muted/30 text-foreground"
                    : "border-primary/25 bg-primary/10 text-foreground",
                )}
              >
                {message.content}
              </div>
            </div>
          ))}
          {pending ? (
            <div className="flex items-center gap-2.5 text-xs text-muted-foreground" aria-live="polite">
              <span className="flex size-6 items-center justify-center border bg-foreground font-display text-[10px] font-semibold text-background">
                H
              </span>
              <span className="flex items-center gap-1">
                <span className="size-1 animate-pulse rounded-full bg-primary" />
                <span className="size-1 animate-pulse rounded-full bg-primary [animation-delay:120ms]" />
                <span className="size-1 animate-pulse rounded-full bg-primary [animation-delay:240ms]" />
                <span className="ml-1">Reading workspace context</span>
              </span>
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
              onClick={() => send(suggestion)}
              className="border bg-background px-2 py-1 text-left text-[11px] leading-4 text-muted-foreground transition-colors hover:border-primary/40 hover:text-foreground"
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
                  send(input);
                }
              }}
              rows={2}
              placeholder="Ask about work, assets, approvals or the shift…"
              className="w-full resize-none border bg-background px-3 py-2 text-sm leading-5 outline-none transition-colors placeholder:text-muted-foreground/70 focus:border-primary"
            />
          </label>
          <Button type="submit" size="icon" disabled={!input.trim() || pending} aria-label="Send message">
            <ArrowUp aria-hidden="true" />
          </Button>
        </form>
        <p className="mt-2 flex items-center gap-1.5 font-mono text-[9px] uppercase tracking-[0.1em] text-muted-foreground">
          <CornerDownLeft className="size-2.5" aria-hidden="true" />
          Enter to send · Shift + Enter for a new line
          <Sparkles className="ml-auto size-2.5 text-primary/70" aria-hidden="true" />
          Demo mode
        </p>
      </div>
    </div>
  );
}
