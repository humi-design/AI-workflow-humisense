import { ArrowUp, CornerDownLeft, Sparkles } from "lucide-react";
import { useEffect, useRef, useState, type FormEvent } from "react";

import { StatusIndicator } from "@/components/shell/status-indicator";
import { Button } from "@/components/ui/button";
import { complete } from "@/lib/api/ai";
import { cn } from "@/lib/utils";

interface Message {
  id: string;
  role: "user" | "assistant";
  content: string;
}

const DEFAULT_SUGGESTIONS = [
  "Summarize the highest-risk open work.",
  "What decisions are waiting for approval?",
  "Which assets need attention this shift?",
];

function initialMessages(contextLabel?: string): Message[] {
  return [
    {
      id: "welcome",
      role: "assistant",
      content: contextLabel
        ? `I have ${contextLabel} in context. I can summarize the situation, find related work, or prepare a decision brief. What do you need?`
        : "I can summarize open work, production signals and approvals. What do you need?",
    },
  ];
}

export function CompanionConversation({
  contextLabel,
  suggestions = DEFAULT_SUGGESTIONS,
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

  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: "smooth" });
  }, [messages, pending]);

  const send = async (text: string) => {
    const prompt = text.trim();
    if (!prompt || pending) return;
    const userMessage: Message = {
      id: `user-${Date.now()}`,
      role: "user",
      content: prompt,
    };
    const history = messages.filter((message) => message.id !== "welcome");
    setMessages((current) => [...current, userMessage]);
    setInput("");
    setPending(true);
    try {
      const response = await complete(
        [
          {
            role: "system",
            content: [
              "You are the Humisense Companion for an industrial operations team.",
              "Use only the workspace context supplied in this conversation.",
              "Do not claim that an action was executed. Consequential actions require a human approval.",
              contextLabel ? `Workspace context: ${contextLabel}.` : "No workspace record is selected.",
            ].join(" "),
          },
          ...history.map((message) => ({ role: message.role, content: message.content })),
          { role: "user" as const, content: prompt },
        ],
        { temperature: 0.2, max_tokens: 800 },
      );
      setMessages((current) => [
        ...current,
        {
          id: `assistant-${Date.now()}`,
          role: "assistant",
          content: response.content,
        },
      ]);
    } catch (error) {
      setMessages((current) => [
        ...current,
        {
          id: `assistant-${Date.now()}`,
          role: "assistant",
          content:
            error instanceof Error
              ? `The model request failed: ${error.message}`
              : "The model request failed. Check the provider configuration in Settings.",
        },
      ]);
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
        <StatusIndicator tone="ai" label={pending ? "Thinking" : "Companion ready"} />
        <span className="font-mono text-[9px] uppercase tracking-[0.14em] text-muted-foreground">
          Provider-routed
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
                  "max-w-[86%] whitespace-pre-wrap border px-3 py-2.5 text-sm leading-6",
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
          <Button type="submit" size="icon" disabled={!input.trim() || pending} aria-label="Send message">
            <ArrowUp aria-hidden="true" />
          </Button>
        </form>
        <p className="mt-2 flex items-center gap-1.5 font-mono text-[9px] uppercase tracking-[0.1em] text-muted-foreground">
          <CornerDownLeft className="size-2.5" aria-hidden="true" />
          Enter to send · Shift + Enter for a new line
          <Sparkles className="ml-auto size-2.5 text-primary/70" aria-hidden="true" />
          Provider-neutral · audited
        </p>
      </div>
    </div>
  );
}
