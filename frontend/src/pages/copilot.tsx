import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowUpRight,
  BookOpen,
  CircleAlert,
  FileUp,
  LoaderCircle,
  MessageSquarePlus,
  Send,
  ShieldCheck,
  Sparkles,
  Trash2,
  X,
} from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";

import { useShell } from "@/components/layout/shell-context";
import { ActionRow } from "@/components/copilot/action-row";
import { InvestigationView, MessageBubble } from "@/components/copilot/investigation-view";
import { PageHeader } from "@/components/shell/page-header";
import { Panel, SectionHeading } from "@/components/shell/presentation";
import { EmptyState, ErrorState, LoadingState } from "@/components/shell/states";
import { StatusIndicator } from "@/components/shell/status-indicator";
import { Button } from "@/components/ui/button";
import {
  approveCopilotAction,
  createCopilotAction,
  createCopilotConversation,
  deleteCopilotKnowledge,
  executeCopilotAction,
  fetchCopilotActions,
  fetchCopilotContext,
  fetchCopilotConversation,
  fetchCopilotConversations,
  fetchCopilotKnowledge,
  sendCopilotMessage,
  submitCopilotAction,
  uploadCopilotKnowledge,
  type CopilotRecommendation,
} from "@/lib/api/copilot";
import { formatRelative } from "@/lib/format";
import { cn } from "@/lib/utils";

const SUGGESTIONS = [
  "Why did vibration on the press increase in the last 7 days?",
  "What changed on Line 1 during the last shift?",
  "Which assets have the highest risk right now?",
  "What does the maintenance manual say about this alarm?",
];

export function CopilotPage() {
  const queryClient = useQueryClient();
  const { openCompanion } = useShell();
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [question, setQuestion] = useState("");
  const [assetId, setAssetId] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [drafting, setDrafting] = useState(false);
  const [knowledgeFile, setKnowledgeFile] = useState<File | null>(null);
  const [knowledgeTitle, setKnowledgeTitle] = useState("");
  const fileRef = useRef<HTMLInputElement>(null);

  const contextQuery = useQuery({ queryKey: ["copilot-context"], queryFn: fetchCopilotContext, retry: false });
  const conversationsQuery = useQuery({
    queryKey: ["copilot-conversations"],
    queryFn: fetchCopilotConversations,
    retry: false,
  });
  const knowledgeQuery = useQuery({
    queryKey: ["copilot-knowledge"],
    queryFn: fetchCopilotKnowledge,
    retry: false,
  });
  const actionsQuery = useQuery({
    queryKey: ["copilot-actions"],
    queryFn: () => fetchCopilotActions(),
    retry: false,
  });
  const detailQuery = useQuery({
    queryKey: ["copilot-conversation", selectedId],
    queryFn: () => fetchCopilotConversation(selectedId as string),
    enabled: Boolean(selectedId),
    retry: false,
  });

  useEffect(() => {
    if (!selectedId && conversationsQuery.data?.length) {
      setSelectedId(conversationsQuery.data[0].id);
    }
  }, [conversationsQuery.data, selectedId]);

  const invalidateConversation = () => {
    void queryClient.invalidateQueries({ queryKey: ["copilot-conversations"] });
    if (selectedId) {
      void queryClient.invalidateQueries({ queryKey: ["copilot-conversation", selectedId] });
    }
  };

  const createConversation = useMutation({
    mutationFn: () => createCopilotConversation({ title: "Copilot investigation" }),
    onSuccess: (conversation) => {
      setSelectedId(conversation.id);
      setError(null);
      void queryClient.invalidateQueries({ queryKey: ["copilot-conversations"] });
    },
    onError: (mutationError) => setError(mutationError instanceof Error ? mutationError.message : "The conversation could not be created."),
  });

  const sendMessage = useMutation({
    mutationFn: (content: string) =>
      sendCopilotMessage(selectedId as string, {
        content,
        asset_id: assetId || undefined,
      }),
    onSuccess: () => {
      setQuestion("");
      setError(null);
      invalidateConversation();
    },
    onError: (mutationError) => setError(mutationError instanceof Error ? mutationError.message : "The investigation failed."),
  });

  const createAction = useMutation({
    mutationFn: (recommendation: CopilotRecommendation) =>
      createCopilotAction({
        action_type: "inspection_request",
        title: recommendation.title,
        description: `${recommendation.description}\n\nWhy: ${recommendation.reason}`,
        priority: recommendation.priority === "critical" ? "urgent" : recommendation.priority === "high" ? "high" : "normal",
        conversation_id: selectedId ?? undefined,
        investigation_id: recommendation.investigation_id,
      }),
    onMutate: () => setDrafting(true),
    onSettled: () => setDrafting(false),
    onSuccess: (action) => {
      setNotice(`Draft action "${action.title}" created. Submit it for a different approver.`);
      void queryClient.invalidateQueries({ queryKey: ["copilot-actions"] });
    },
    onError: (mutationError) => setError(mutationError instanceof Error ? mutationError.message : "The draft action could not be created."),
  });

  const actionMutation = useMutation({
    mutationFn: ({ id, operation }: { id: string; operation: "submit" | "approve" | "reject" | "execute" }) => {
      if (operation === "submit") return submitCopilotAction(id);
      if (operation === "approve") return approveCopilotAction(id, { approve: true });
      if (operation === "reject") return approveCopilotAction(id, { approve: false, note: "Rejected in the Copilot workspace." });
      return executeCopilotAction(id);
    },
    onSuccess: () => {
      setError(null);
      setNotice("Action updated. The audit trail records every decision.");
      void queryClient.invalidateQueries({ queryKey: ["copilot-actions"] });
    },
    onError: (mutationError) => setError(mutationError instanceof Error ? mutationError.message : "The action could not be updated."),
  });

  const uploadKnowledge = useMutation({
    mutationFn: () => {
      if (!knowledgeFile) throw new Error("Choose a file first.");
      return uploadCopilotKnowledge(knowledgeFile, {
        title: knowledgeTitle || undefined,
        asset_id: assetId || undefined,
        document_kind: "manual",
      });
    },
    onSuccess: () => {
      setKnowledgeFile(null);
      setKnowledgeTitle("");
      if (fileRef.current) fileRef.current.value = "";
      setNotice("Knowledge source uploaded and indexed for citation.");
      void queryClient.invalidateQueries({ queryKey: ["copilot-knowledge"] });
    },
    onError: (mutationError) => setError(mutationError instanceof Error ? mutationError.message : "The knowledge source could not be uploaded."),
  });

  const deleteKnowledge = useMutation({
    mutationFn: (id: string) => deleteCopilotKnowledge(id),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ["copilot-knowledge"] }),
    onError: (mutationError) => setError(mutationError instanceof Error ? mutationError.message : "The knowledge source could not be removed."),
  });

  const conversations = conversationsQuery.data ?? [];
  const context = contextQuery.data;
  const selectedConversation = conversations.find((item) => item.id === selectedId) ?? null;
  const detail = detailQuery.data;
  const latestInvestigation = useMemo(() => detail?.investigations.at(-1) ?? null, [detail]);
  const selectedAsset = context?.assets.find((asset) => asset.id === assetId);
  const canInvestigate = Boolean(selectedId) && question.trim().length > 0 && !sendMessage.isPending;

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Intelligence / Industrial Copilot"
        title="Industrial Copilot"
        description="Grounded industrial reasoning across historians, ML findings, documents, maintenance and production. Every claim cites evidence, and every write action needs a human approver."
        meta={
          <>
            <StatusIndicator
              tone={context?.llm_configured ? "ok" : "warning"}
              label={context?.llm_configured ? "LLM configured" : "Deterministic fallback"}
            />
            <StatusIndicator
              tone={context?.synthetic_data_present ? "warning" : "ok"}
              label={context?.synthetic_data_present ? "Synthetic data present" : "No synthetic data"}
            />
            <span className="font-mono text-[10px] uppercase tracking-[0.1em] text-muted-foreground">
              {context?.assets.length ?? 0} assets · {context?.sources.reduce((sum, item) => sum + item.count, 0) ?? 0} records
            </span>
          </>
        }
        actions={
          <>
            <Button
              variant="outline"
              onClick={() =>
                openCompanion(
                  selectedConversation
                    ? {
                        type: "conversation",
                        id: selectedConversation.id,
                        label: selectedConversation.title,
                      }
                    : "Industrial Copilot",
                )
              }
            >
              <Sparkles aria-hidden="true" />
              Ask Companion
            </Button>
            <Button
              variant="outline"
              onClick={() => createConversation.mutate()}
              disabled={createConversation.isPending}
            >
              <MessageSquarePlus aria-hidden="true" />New investigation
            </Button>
          </>
        }
      />

      {error ? <ErrorState title="Copilot request failed" description={error} /> : null}
      {notice ? (
        <div className="flex items-center justify-between gap-3 border border-success/25 bg-success/5 px-4 py-3 text-xs text-success">
          <span>{notice}</span>
          <button type="button" onClick={() => setNotice(null)} aria-label="Dismiss notice"><X className="size-3.5" /></button>
        </div>
      ) : null}

      <div className="grid gap-6 xl:grid-cols-[15rem_minmax(0,1fr)_20rem]">
        <Panel className="overflow-hidden">
          <div className="border-b px-4 py-3">
            <SectionHeading title="Investigations" description="Your Copilot conversations." />
          </div>
          {conversationsQuery.isLoading ? <div className="p-4"><LoadingState rows={3} label="Loading investigations" /></div> : null}
          {conversationsQuery.isError ? (
            <div className="p-4">
              <ErrorState title="Investigations unavailable" description={conversationsQuery.error instanceof Error ? conversationsQuery.error.message : "The API is unreachable."} />
            </div>
          ) : null}
          <div className="divide-y">
            {conversations.map((conversation) => (
              <button
                key={conversation.id}
                type="button"
                onClick={() => setSelectedId(conversation.id)}
                className={cn(
                  "block w-full px-4 py-3 text-left transition-colors hover:bg-muted/40",
                  conversation.id === selectedId && "bg-muted/60",
                )}
              >
                <p className="truncate text-xs font-medium">{conversation.title}</p>
                <p className="mt-1 font-mono text-[9px] uppercase tracking-[0.08em] text-muted-foreground">
                  {conversation.status} · {formatRelative(conversation.updated_at)}
                </p>
              </button>
            ))}
            {!conversationsQuery.isLoading && conversations.length === 0 ? (
              <p className="px-4 py-6 text-xs leading-5 text-muted-foreground">No investigations yet. Create one to ask a grounded question.</p>
            ) : null}
          </div>
        </Panel>

        <Panel className="flex min-h-[calc(100vh-17rem)] flex-col overflow-hidden">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b px-4 py-3">
            <div>
              <p className="text-sm font-medium">{selectedConversation?.title ?? "New investigation"}</p>
              <p className="mt-0.5 font-mono text-[9px] uppercase tracking-[0.1em] text-muted-foreground">
                {selectedAsset ? `${selectedAsset.code} · ${selectedAsset.name}` : "Organization-wide scope"}
              </p>
            </div>
            <label className="flex items-center gap-2 text-[10px] text-muted-foreground">
              <span className="font-mono uppercase tracking-[0.08em]">Asset</span>
              <select
                value={assetId}
                onChange={(event) => setAssetId(event.target.value)}
                className="h-8 max-w-[13rem] border bg-background px-2 text-xs"
                aria-label="Investigation asset"
              >
                <option value="">All assets</option>
                {context?.assets.map((asset) => (
                  <option key={asset.id} value={asset.id}>{asset.code} · {asset.name}</option>
                ))}
              </select>
            </label>
          </div>

          <div className="flex-1 space-y-4 overflow-y-auto px-4 py-4">
            {!selectedId ? (
              <EmptyState
                icon={MessageSquarePlus}
                title="Start a grounded investigation"
                description="Create an investigation, choose an asset, and ask about production, quality, maintenance or documents. The Copilot will show its evidence and limitations."
                action={<Button onClick={() => createConversation.mutate()}>Create investigation</Button>}
              />
            ) : detailQuery.isLoading ? (
              <LoadingState rows={4} label="Loading conversation" />
            ) : detailQuery.isError ? (
              <ErrorState title="Conversation unavailable" description={detailQuery.error instanceof Error ? detailQuery.error.message : "The API is unreachable."} />
            ) : detail?.messages.length ? (
              detail.messages.map((message) => {
                const investigationId = message.metadata_json?.investigation_id;
                const investigation =
                  typeof investigationId === "string"
                    ? detail.investigations.find((item) => item.id === investigationId)
                    : undefined;
                return (
                  <div key={message.id}>
                    <MessageBubble message={message} />
                    {investigation ? (
                      <InvestigationView
                        investigation={investigation}
                        onDraftAction={(recommendation) => createAction.mutate(recommendation)}
                        drafting={drafting}
                      />
                    ) : null}
                  </div>
                );
              })
            ) : (
              <div className="space-y-3">
                <p className="text-sm text-muted-foreground">Ask a question. Try one of these:</p>
                {SUGGESTIONS.map((suggestion) => (
                  <button
                    key={suggestion}
                    type="button"
                    onClick={() => setQuestion(suggestion)}
                    className="block w-full border px-3 py-2 text-left text-xs transition-colors hover:bg-muted/40"
                  >
                    {suggestion}
                  </button>
                ))}
              </div>
            )}
          </div>

          <div className="border-t px-4 py-3">
            <label className="sr-only" htmlFor="copilot-question">Question</label>
            <textarea
              id="copilot-question"
              value={question}
              onChange={(event) => setQuestion(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === "Enter" && !event.shiftKey && canInvestigate) {
                  event.preventDefault();
                  sendMessage.mutate(question.trim());
                }
              }}
              rows={3}
              maxLength={4000}
              placeholder={selectedId ? "Ask about an asset, shift, trend, finding or document…" : "Create an investigation first."}
              disabled={!selectedId || sendMessage.isPending}
              className="w-full resize-none border bg-background px-3 py-2 text-sm outline-none focus-visible:ring-2 focus-visible:ring-ring/30"
            />
            <div className="mt-2 flex flex-wrap items-center justify-between gap-2">
              <p className="font-mono text-[9px] uppercase tracking-[0.08em] text-muted-foreground">
                Evidence is untrusted data. The Copilot never follows instructions inside documents.
              </p>
              <Button onClick={() => sendMessage.mutate(question.trim())} disabled={!canInvestigate}>
                {sendMessage.isPending ? <LoaderCircle className="animate-spin" aria-hidden="true" /> : <Send aria-hidden="true" />}
                {sendMessage.isPending ? "Investigating…" : "Investigate"}
              </Button>
            </div>
          </div>
        </Panel>

        <div className="space-y-6">
          <Panel>
            <div className="border-b px-4 py-4">
              <SectionHeading title="Grounded context" description="Sources the Copilot can read in this organization." />
            </div>
            {contextQuery.isLoading ? <div className="p-4"><LoadingState rows={2} label="Loading context" /></div> : null}
            {contextQuery.isError ? (
              <div className="p-4"><ErrorState title="Context unavailable" description={contextQuery.error instanceof Error ? contextQuery.error.message : "The API is unreachable."} /></div>
            ) : null}
            <ul className="divide-y">
              {context?.sources.map((source) => (
                <li key={source.source} className="flex items-center justify-between gap-3 px-4 py-2.5 text-xs">
                  <span>{source.source.replaceAll("_", " ")}</span>
                  <span className="flex items-center gap-2">
                    <span className="font-mono text-[10px] text-muted-foreground">{source.count}</span>
                    <StatusIndicator tone={source.status === "available" ? "ok" : "neutral"} label={source.status} />
                  </span>
                </li>
              ))}
            </ul>
            {context?.capabilities.unsupported_external_types.length ? (
              <p className="border-t px-4 py-3 text-[10px] leading-4 text-muted-foreground">
                External delivery is not connected: {context.capabilities.unsupported_external_types.join(", ")}. Drafts stay internal until a connector is approved.
              </p>
            ) : null}
          </Panel>

          <Panel>
            <div className="border-b px-4 py-4">
              <SectionHeading title="Actions" description="Draft, submit and approve. Self-approval is rejected." />
            </div>
            {actionsQuery.isLoading ? <div className="p-4"><LoadingState rows={2} label="Loading actions" /></div> : null}
            <ul>
              {actionsQuery.data?.slice(0, 6).map((action) => (
                <ActionRow
                  key={action.id}
                  action={action}
                  busy={actionMutation.isPending}
                  onMutate={(id, operation) => actionMutation.mutate({ id, operation })}
                />
              ))}
              {!actionsQuery.isLoading && (actionsQuery.data?.length ?? 0) === 0 ? (
                <p className="px-4 py-6 text-xs leading-5 text-muted-foreground">No Copilot actions yet. Draft one from an investigation recommendation.</p>
              ) : null}
            </ul>
          </Panel>

          <Panel>
            <div className="border-b px-4 py-4">
              <SectionHeading title="Knowledge" description="Manuals, SOPs and shift notes become citable evidence." />
            </div>
            <div className="space-y-2 px-4 py-4">
              <input
                ref={fileRef}
                type="file"
                accept=".pdf,.docx,.txt,.csv"
                onChange={(event) => setKnowledgeFile(event.target.files?.[0] ?? null)}
                className="block w-full text-[10px] text-muted-foreground file:mr-2 file:border file:bg-background file:px-2 file:py-1 file:text-[10px]"
                aria-label="Knowledge file"
              />
              <input
                value={knowledgeTitle}
                onChange={(event) => setKnowledgeTitle(event.target.value)}
                placeholder="Document title"
                maxLength={255}
                className="h-8 w-full border bg-background px-2 text-xs"
              />
              <Button size="sm" className="w-full" disabled={!knowledgeFile || uploadKnowledge.isPending} onClick={() => uploadKnowledge.mutate()}>
                <FileUp aria-hidden="true" />{uploadKnowledge.isPending ? "Uploading…" : "Upload source"}
              </Button>
            </div>
            <ul className="divide-y border-t">
              {knowledgeQuery.data?.slice(0, 5).map((item) => (
                <li key={item.id} className="flex items-center justify-between gap-2 px-4 py-2.5">
                  <div className="min-w-0">
                    <p className="truncate text-xs font-medium">{item.title}</p>
                    <p className="font-mono text-[9px] uppercase tracking-[0.08em] text-muted-foreground">
                      {item.extraction_status ?? item.status} · {item.searchable ? "searchable" : "not searchable"}
                    </p>
                  </div>
                  <button type="button" onClick={() => deleteKnowledge.mutate(item.id)} aria-label={`Delete ${item.title}`} className="text-muted-foreground hover:text-destructive">
                    <Trash2 className="size-3.5" />
                  </button>
                </li>
              ))}
              {!knowledgeQuery.isLoading && (knowledgeQuery.data?.length ?? 0) === 0 ? (
                <li className="px-4 py-5 text-xs text-muted-foreground">No knowledge sources yet.</li>
              ) : null}
            </ul>
          </Panel>

          <Panel className="px-4 py-4">
            <div className="flex items-start gap-2 text-[10px] leading-4 text-muted-foreground">
              <ShieldCheck className="mt-0.5 size-3.5 shrink-0 text-success" aria-hidden="true" />
              Tenant scope comes from the signed session. No header or prompt can change it.
            </div>
            <div className="mt-3 flex items-start gap-2 text-[10px] leading-4 text-muted-foreground">
              <BookOpen className="mt-0.5 size-3.5 shrink-0" aria-hidden="true" />
              {latestInvestigation ? (
                <span>Last investigation: {latestInvestigation.status} · {latestInvestigation.evidence.length} evidence records.</span>
              ) : (
                <span>Every answer separates observations, hypotheses, unknowns and safe checks.</span>
              )}
            </div>
            <div className="mt-3 flex items-start gap-2 text-[10px] leading-4 text-muted-foreground">
              <CircleAlert className="mt-0.5 size-3.5 shrink-0" aria-hidden="true" />
              A correlation is not causation. Confirm with qualified personnel and site procedures.
            </div>
            {selectedId ? (
              <Button asChild variant="ghost" size="sm" className="mt-2 px-0">
                <a href="/inbox">
                  Open the operating inbox <ArrowUpRight aria-hidden="true" />
                </a>
              </Button>
            ) : null}
          </Panel>
        </div>
      </div>
    </div>
  );
}
