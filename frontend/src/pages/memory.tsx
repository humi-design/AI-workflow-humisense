import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Brain,
  CheckCircle2,
  Clock3,
  FileUp,
  Pencil,
  Plus,
  Search,
  ShieldCheck,
  Trash2,
} from "lucide-react";
import { useState } from "react";

import { Dialog } from "@/components/shell/dialog";
import { PageHeader } from "@/components/shell/page-header";
import { EmptyState, ErrorState, LoadingState } from "@/components/shell/states";
import {
  KeyValue,
  MetricStrip,
  Panel,
  SectionHeading,
  StatusLabel,
} from "@/components/shell/presentation";
import { Button } from "@/components/ui/button";
import {
  addMemoryFeedback,
  createMemoryRecord,
  deleteMemoryRecord,
  fetchMemoryDetail,
  fetchMemoryStats,
  ingestMemoryUpload,
  searchMemory,
  type MemoryAccessScope,
  type MemoryDetail,
  type MemoryRecord,
  type MemorySearchMode,
  type MemoryType,
  type MemoryVerificationStatus,
} from "@/lib/api/memory";
import { formatRelative } from "@/lib/format";
import { cn } from "@/lib/utils";

const MEMORY_TYPES: Array<{ value: MemoryType; label: string }> = [
  { value: "organizational_knowledge", label: "Organizational knowledge" },
  { value: "industrial_knowledge", label: "Industrial knowledge" },
  { value: "machine_history", label: "Machine history" },
  { value: "production_history", label: "Production history" },
  { value: "previous_investigation", label: "Previous investigation" },
  { value: "employee_decision", label: "Employee decision" },
  { value: "approved_recommendation", label: "Approved recommendation" },
  { value: "task_history", label: "Task history" },
  { value: "workflow_outcome", label: "Workflow outcome" },
  { value: "document_report", label: "Document or report" },
  { value: "operational_procedure", label: "Operational procedure" },
  { value: "business_information", label: "Business information" },
];

const ACCESS_SCOPES: Array<{ value: MemoryAccessScope; label: string }> = [
  { value: "organization", label: "Whole organization" },
  { value: "department", label: "Department only" },
  { value: "private", label: "Private to me" },
];

const SEARCH_MODES: Array<{ value: MemorySearchMode; label: string }> = [
  { value: "hybrid", label: "Hybrid" },
  { value: "keyword", label: "Keyword" },
  { value: "semantic", label: "Semantic" },
];

const VERIFICATION: Array<{ value: MemoryVerificationStatus; label: string }> = [
  { value: "unverified", label: "Unverified" },
  { value: "verified", label: "Verified" },
  { value: "outdated", label: "Outdated" },
  { value: "incorrect", label: "Incorrect" },
];

const inputClass =
  "h-9 w-full border bg-background px-3 text-sm outline-none focus-visible:ring-2 focus-visible:ring-ring/40";
const textareaClass =
  "min-h-32 w-full border bg-background px-3 py-2 text-sm outline-none focus-visible:ring-2 focus-visible:ring-ring/40";

function RecordDialog({
  open,
  onOpenChange,
  onCreated,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onCreated: (recordId: string) => void;
}) {
  const queryClient = useQueryClient();
  const [title, setTitle] = useState("");
  const [content, setContent] = useState("");
  const [summary, setSummary] = useState("");
  const [memoryType, setMemoryType] = useState<MemoryType>("organizational_knowledge");
  const [accessScope, setAccessScope] = useState<MemoryAccessScope>("organization");
  const [verificationStatus, setVerificationStatus] =
    useState<MemoryVerificationStatus>("unverified");
  const [tags, setTags] = useState("");
  const [error, setError] = useState<string | null>(null);
  const mutation = useMutation({
    mutationFn: () =>
      createMemoryRecord({
        memory_type: memoryType,
        title: title.trim(),
        content: content.trim(),
        summary: summary.trim() || null,
        access_scope: accessScope,
        verification_status: verificationStatus,
        source: "manual",
        tags: tags
          .split(",")
          .map((item) => item.trim())
          .filter(Boolean),
      }),
    onSuccess: (result) => {
      void queryClient.invalidateQueries({ queryKey: ["memory"] });
      onCreated(result.record.id);
      onOpenChange(false);
      setTitle("");
      setContent("");
      setSummary("");
      setTags("");
      setError(null);
    },
    onError: (mutationError) =>
      setError(
        mutationError instanceof Error ? mutationError.message : "The memory could not be saved.",
      ),
  });

  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title="Add organizational memory"
      description="Capture a fact, decision, procedure or history note for grounded retrieval."
      size="lg"
      footer={
        <>
          <Button variant="outline" onClick={() => onOpenChange(false)}>
            Cancel
          </Button>
          <Button
            onClick={() => mutation.mutate()}
            disabled={!title.trim() || !content.trim() || mutation.isPending}
          >
            {mutation.isPending ? "Saving…" : "Save memory"}
          </Button>
        </>
      }
    >
      <div className="space-y-4">
        {error ? <ErrorState title="The memory was not saved" description={error} /> : null}
        <label className="block text-xs font-medium">
          Title
          <input
            className={cn(inputClass, "mt-1")}
            value={title}
            onChange={(event) => setTitle(event.target.value)}
          />
        </label>
        <div className="grid gap-4 sm:grid-cols-2">
          <label className="block text-xs font-medium">
            Memory type
            <select
              className={cn(inputClass, "mt-1")}
              value={memoryType}
              onChange={(event) => setMemoryType(event.target.value as MemoryType)}
            >
              {MEMORY_TYPES.map((item) => (
                <option key={item.value} value={item.value}>
                  {item.label}
                </option>
              ))}
            </select>
          </label>
          <label className="block text-xs font-medium">
            Access scope
            <select
              className={cn(inputClass, "mt-1")}
              value={accessScope}
              onChange={(event) => setAccessScope(event.target.value as MemoryAccessScope)}
            >
              {ACCESS_SCOPES.map((item) => (
                <option key={item.value} value={item.value}>
                  {item.label}
                </option>
              ))}
            </select>
          </label>
        </div>
        <label className="block text-xs font-medium">
          Content
          <textarea
            className={cn(textareaClass, "mt-1")}
            value={content}
            onChange={(event) => setContent(event.target.value)}
          />
        </label>
        <label className="block text-xs font-medium">
          Summary
          <input
            className={cn(inputClass, "mt-1")}
            value={summary}
            onChange={(event) => setSummary(event.target.value)}
          />
        </label>
        <div className="grid gap-4 sm:grid-cols-2">
          <label className="block text-xs font-medium">
            Tags
            <input
              className={cn(inputClass, "mt-1")}
              placeholder="bearing, vibration"
              value={tags}
              onChange={(event) => setTags(event.target.value)}
            />
          </label>
          <label className="block text-xs font-medium">
            Verification
            <select
              className={cn(inputClass, "mt-1")}
              value={verificationStatus}
              onChange={(event) =>
                setVerificationStatus(event.target.value as MemoryVerificationStatus)
              }
            >
              {VERIFICATION.map((item) => (
                <option key={item.value} value={item.value}>
                  {item.label}
                </option>
              ))}
            </select>
          </label>
        </div>
      </div>
    </Dialog>
  );
}

function UploadDialog({
  open,
  onOpenChange,
  onCreated,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onCreated: (recordId: string) => void;
}) {
  const queryClient = useQueryClient();
  const [file, setFile] = useState<File | null>(null);
  const [memoryType, setMemoryType] = useState<MemoryType>("document_report");
  const [tags, setTags] = useState("");
  const [title, setTitle] = useState("");
  const [error, setError] = useState<string | null>(null);
  const mutation = useMutation({
    mutationFn: () => ingestMemoryUpload({ file: file as File, memoryType, tags, title }),
    onSuccess: (result) => {
      void queryClient.invalidateQueries({ queryKey: ["memory"] });
      onCreated(result.record.id);
      onOpenChange(false);
      setFile(null);
      setTags("");
      setTitle("");
      setError(null);
    },
    onError: (mutationError) =>
      setError(
        mutationError instanceof Error
          ? mutationError.message
          : "The document could not be ingested.",
      ),
  });
  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title="Ingest a document"
      description="Upload a document and index its extracted text into organizational memory."
      footer={
        <>
          <Button variant="outline" onClick={() => onOpenChange(false)}>
            Cancel
          </Button>
          <Button onClick={() => mutation.mutate()} disabled={!file || mutation.isPending}>
            {mutation.isPending ? "Ingesting…" : "Ingest"}
          </Button>
        </>
      }
    >
      <div className="space-y-4">
        {error ? <ErrorState title="The document was not ingested" description={error} /> : null}
        <label className="block text-xs font-medium">
          File
          <input
            className={cn(inputClass, "mt-1 py-1.5")}
            type="file"
            onChange={(event) => setFile(event.target.files?.[0] ?? null)}
          />
        </label>
        <label className="block text-xs font-medium">
          Memory type
          <select
            className={cn(inputClass, "mt-1")}
            value={memoryType}
            onChange={(event) => setMemoryType(event.target.value as MemoryType)}
          >
            {MEMORY_TYPES.map((item) => (
              <option key={item.value} value={item.value}>
                {item.label}
              </option>
            ))}
          </select>
        </label>
        <label className="block text-xs font-medium">
          Title override
          <input
            className={cn(inputClass, "mt-1")}
            value={title}
            onChange={(event) => setTitle(event.target.value)}
          />
        </label>
        <label className="block text-xs font-medium">
          Tags
          <input
            className={cn(inputClass, "mt-1")}
            value={tags}
            onChange={(event) => setTags(event.target.value)}
          />
        </label>
      </div>
    </Dialog>
  );
}

function CorrectionDialog({
  open,
  onOpenChange,
  record,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  record: MemoryRecord | null;
}) {
  const queryClient = useQueryClient();
  const [content, setContent] = useState(record?.content ?? "");
  const [note, setNote] = useState("");
  const mutation = useMutation({
    mutationFn: () =>
      addMemoryFeedback(record?.id as string, {
        feedback_type: "correct",
        corrected_title: record?.title,
        corrected_content: content.trim(),
        note: note.trim() || null,
      }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["memory"] });
      onOpenChange(false);
    },
  });
  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title="Correct this memory"
      description="A correction creates a new version and marks the record as verified."
      size="lg"
      footer={
        <>
          <Button variant="outline" onClick={() => onOpenChange(false)}>
            Cancel
          </Button>
          <Button
            onClick={() => mutation.mutate()}
            disabled={!content.trim() || mutation.isPending}
          >
            Save correction
          </Button>
        </>
      }
    >
      <div className="space-y-4">
        <label className="block text-xs font-medium">
          Corrected content
          <textarea
            className={cn(textareaClass, "mt-1")}
            value={content}
            onChange={(event) => setContent(event.target.value)}
          />
        </label>
        <label className="block text-xs font-medium">
          Note
          <input
            className={cn(inputClass, "mt-1")}
            value={note}
            onChange={(event) => setNote(event.target.value)}
          />
        </label>
      </div>
    </Dialog>
  );
}

function DetailPanel({
  detail,
  onFeedback,
  onCorrect,
  onDelete,
  isMutating,
}: {
  detail: MemoryDetail;
  onFeedback: (type: "confirm" | "outdated" | "incorrect") => void;
  onCorrect: () => void;
  onDelete: () => void;
  isMutating: boolean;
}) {
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <p className="eyebrow text-primary">{detail.memory_type.replaceAll("_", " ")}</p>
          <h2 className="mt-1 font-display text-xl font-semibold tracking-[-0.02em]">
            {detail.title}
          </h2>
          <div className="mt-2 flex flex-wrap items-center gap-3 text-xs text-muted-foreground">
            <StatusLabel status={detail.verification_status} />
            <span>{detail.access_scope.replaceAll("_", " ")}</span>
            <span>v{detail.version}</span>
            <span>{detail.chunk_count} chunks</span>
            <span>Updated {formatRelative(detail.updated_at)}</span>
          </div>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button
            size="sm"
            variant="outline"
            onClick={() => onFeedback("confirm")}
            disabled={isMutating}
          >
            <CheckCircle2 aria-hidden="true" />
            Confirm
          </Button>
          <Button size="sm" variant="outline" onClick={onCorrect} disabled={isMutating}>
            <Pencil aria-hidden="true" />
            Correct
          </Button>
          <Button
            size="sm"
            variant="outline"
            onClick={() => onFeedback("outdated")}
            disabled={isMutating}
          >
            <Clock3 aria-hidden="true" />
            Outdated
          </Button>
          <Button size="sm" variant="ghost" onClick={onDelete} disabled={isMutating}>
            <Trash2 aria-hidden="true" />
            Delete
          </Button>
        </div>
      </div>

      {detail.summary ? (
        <p className="border-l-2 border-primary/40 pl-3 text-sm leading-6">{detail.summary}</p>
      ) : null}
      <p className="whitespace-pre-wrap text-sm leading-7">{detail.content}</p>

      <dl className="grid gap-4 border-t pt-4 sm:grid-cols-3">
        <KeyValue label="Source">{detail.source}</KeyValue>
        <KeyValue label="Created">{formatRelative(detail.created_at)}</KeyValue>
        <KeyValue label="Verified">
          {detail.last_verified_at ? formatRelative(detail.last_verified_at) : "Not verified"}
        </KeyValue>
      </dl>

      {detail.tags.length ? (
        <div className="flex flex-wrap gap-1.5">
          {detail.tags.map((tag) => (
            <span
              key={tag}
              className="border px-2 py-0.5 font-mono text-[9px] uppercase tracking-[0.1em] text-muted-foreground"
            >
              {tag}
            </span>
          ))}
        </div>
      ) : null}

      <div className="grid gap-5 lg:grid-cols-2">
        <Panel className="p-4">
          <SectionHeading title="Versions" description="Every correction preserves a snapshot." />
          <div className="mt-3 space-y-2">
            {detail.versions.length === 0 ? (
              <p className="text-xs text-muted-foreground">No versions recorded.</p>
            ) : (
              detail.versions.map((version) => (
                <div key={version.id} className="border px-3 py-2">
                  <div className="flex items-center justify-between gap-2 text-xs">
                    <span className="font-medium">Version {version.version}</span>
                    <span className="text-muted-foreground">
                      {formatRelative(version.created_at)}
                    </span>
                  </div>
                  <p className="mt-1 line-clamp-2 text-xs text-muted-foreground">
                    {version.change_reason || "Snapshot"}
                  </p>
                </div>
              ))
            )}
          </div>
        </Panel>
        <Panel className="p-4">
          <SectionHeading
            title="Feedback"
            description="Human corrections and verification notes."
          />
          <div className="mt-3 space-y-2">
            {detail.feedback.length === 0 ? (
              <p className="text-xs text-muted-foreground">No feedback yet.</p>
            ) : (
              detail.feedback.map((item) => (
                <div key={item.id} className="border px-3 py-2">
                  <div className="flex items-center justify-between gap-2 text-xs">
                    <span className="font-medium">{item.feedback_type.replaceAll("_", " ")}</span>
                    <span className="text-muted-foreground">{formatRelative(item.created_at)}</span>
                  </div>
                  {item.note ? (
                    <p className="mt-1 text-xs text-muted-foreground">{item.note}</p>
                  ) : null}
                </div>
              ))
            )}
          </div>
        </Panel>
      </div>
    </div>
  );
}

export function MemoryPage() {
  const queryClient = useQueryClient();
  const [query, setQuery] = useState("");
  const [mode, setMode] = useState<MemorySearchMode>("hybrid");
  const [memoryType, setMemoryType] = useState<MemoryType | "">("");
  const [verification, setVerification] = useState<MemoryVerificationStatus | "">("");
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [createOpen, setCreateOpen] = useState(false);
  const [uploadOpen, setUploadOpen] = useState(false);
  const [correctionOpen, setCorrectionOpen] = useState(false);

  const stats = useQuery({ queryKey: ["memory", "stats"], queryFn: fetchMemoryStats });
  const search = useQuery({
    queryKey: ["memory", "search", query, mode, memoryType, verification],
    queryFn: () =>
      searchMemory({ q: query, mode, memoryType, verificationStatus: verification }),
  });
  const detail = useQuery({
    queryKey: ["memory", "detail", selectedId],
    queryFn: () => fetchMemoryDetail(selectedId as string),
    enabled: Boolean(selectedId),
  });

  const feedbackMutation = useMutation({
    mutationFn: ({
      recordId,
      type,
    }: {
      recordId: string;
      type: "confirm" | "outdated" | "incorrect";
    }) => addMemoryFeedback(recordId, { feedback_type: type }),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ["memory"] }),
  });
  const deleteMutation = useMutation({
    mutationFn: (recordId: string) => deleteMemoryRecord(recordId),
    onSuccess: () => {
      setSelectedId(null);
      void queryClient.invalidateQueries({ queryKey: ["memory"] });
    },
  });

  const records = search.data?.results.map((item) => item.record) ?? [];
  const selectedRecord = detail.data ?? records.find((record) => record.id === selectedId) ?? null;

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Layer 12 · Organizational memory"
        title="Organizational memory"
        description="What the organization knows, why it knows it and how it was verified. Copilot, Companion and AI Workforce retrieve from this store."
        actions={
          <>
            <Button variant="outline" onClick={() => setUploadOpen(true)}>
              <FileUp aria-hidden="true" />
              Ingest document
            </Button>
            <Button onClick={() => setCreateOpen(true)}>
              <Plus aria-hidden="true" />
              Add memory
            </Button>
          </>
        }
        meta={
          <span className="inline-flex items-center gap-2 font-mono text-[10px] uppercase tracking-[0.12em] text-muted-foreground">
            <ShieldCheck className="size-3.5" aria-hidden="true" />
            Tenant-scoped · permission-filtered retrieval
          </span>
        }
      />

      <MetricStrip
        metrics={[
          {
            label: "Records",
            value: String(stats.data?.total ?? "—"),
            detail: "Visible memory records",
            tone: "info",
          },
          {
            label: "Verified",
            value: String(stats.data?.verified ?? "—"),
            detail: "Human-confirmed",
            tone: "ok",
          },
          {
            label: "Unverified",
            value: String(stats.data?.unverified ?? "—"),
            detail: "Needs review",
            tone: "warning",
          },
          {
            label: "Outdated",
            value: String(stats.data?.outdated ?? "—"),
            detail: "May mislead if reused",
            tone: "critical",
          },
        ]}
      />

      <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_minmax(0,1.2fr)]">
        <Panel className="min-h-[34rem]">
          <div className="border-b p-4">
            <div className="relative">
              <Search
                className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground"
                aria-hidden="true"
              />
              <input
                className={cn(inputClass, "pl-9")}
                placeholder="Search memory…"
                value={query}
                onChange={(event) => setQuery(event.target.value)}
              />
            </div>
            <div className="mt-3 grid gap-2 sm:grid-cols-3">
              <select
                className={inputClass}
                value={mode}
                onChange={(event) => setMode(event.target.value as MemorySearchMode)}
                aria-label="Search mode"
              >
                {SEARCH_MODES.map((item) => (
                  <option key={item.value} value={item.value}>
                    {item.label}
                  </option>
                ))}
              </select>
              <select
                className={inputClass}
                value={memoryType}
                onChange={(event) => setMemoryType(event.target.value as MemoryType | "")}
                aria-label="Memory type"
              >
                <option value="">All types</option>
                {MEMORY_TYPES.map((item) => (
                  <option key={item.value} value={item.value}>
                    {item.label}
                  </option>
                ))}
              </select>
              <select
                className={inputClass}
                value={verification}
                onChange={(event) =>
                  setVerification(event.target.value as MemoryVerificationStatus | "")
                }
                aria-label="Verification status"
              >
                <option value="">All statuses</option>
                {VERIFICATION.map((item) => (
                  <option key={item.value} value={item.value}>
                    {item.label}
                  </option>
                ))}
              </select>
            </div>
          </div>

          <div className="divide-y">
            {search.isLoading ? <LoadingState rows={5} className="p-4" /> : null}
            {search.isError ? (
              <ErrorState
                className="m-4"
                title="Memory could not be loaded"
                description={search.error instanceof Error ? search.error.message : undefined}
                onRetry={() => void search.refetch()}
              />
            ) : null}
            {!search.isLoading && !search.isError && records.length === 0 ? (
              <EmptyState
                icon={Brain}
                title="No memory matched"
                description="Add a fact, decision or procedure, or ingest a document."
                action={<Button onClick={() => setCreateOpen(true)}>Add memory</Button>}
              />
            ) : null}
            {records.map((record) => (
              <button
                key={record.id}
                type="button"
                onClick={() => setSelectedId(record.id)}
                className={cn(
                  "block w-full px-4 py-3 text-left transition-colors hover:bg-muted/40",
                  selectedId === record.id && "bg-muted/60",
                )}
              >
                <div className="flex items-start justify-between gap-3">
                  <div className="min-w-0">
                    <p className="truncate text-sm font-medium">{record.title}</p>
                    <p className="mt-1 line-clamp-2 text-xs leading-5 text-muted-foreground">
                      {record.summary || record.content}
                    </p>
                  </div>
                  <span className="shrink-0 font-mono text-[9px] uppercase tracking-[0.1em] text-muted-foreground">
                    {record.memory_type.replaceAll("_", " ")}
                  </span>
                </div>
                <div className="mt-2 flex flex-wrap items-center gap-2 text-[10px] text-muted-foreground">
                  <StatusLabel status={record.verification_status} />
                  <span>{record.access_scope.replaceAll("_", " ")}</span>
                  <span>v{record.version}</span>
                  <span>{formatRelative(record.updated_at)}</span>
                </div>
              </button>
            ))}
          </div>
        </Panel>

        <Panel className="min-h-[34rem] p-5">
          {!selectedRecord ? (
            <EmptyState
              icon={Brain}
              title="Select a memory record"
              description="Read the source, verification history and human feedback before reusing a conclusion."
            />
          ) : detail.isLoading ? (
            <LoadingState rows={4} />
          ) : detail.isError ? (
            <ErrorState
              title="This memory record could not be loaded"
              description={detail.error instanceof Error ? detail.error.message : undefined}
              onRetry={() => void detail.refetch()}
            />
          ) : detail.data ? (
            <DetailPanel
              detail={detail.data}
              isMutating={feedbackMutation.isPending || deleteMutation.isPending}
              onFeedback={(type) => feedbackMutation.mutate({ recordId: detail.data.id, type })}
              onCorrect={() => setCorrectionOpen(true)}
              onDelete={() => {
                if (window.confirm("Delete this memory record?")) {
                  deleteMutation.mutate(detail.data.id);
                }
              }}
            />
          ) : (
            <div className="flex items-center gap-2 text-xs text-muted-foreground">
              <StatusLabel status={selectedRecord.verification_status} />
              Loading the selected memory…
            </div>
          )}
        </Panel>
      </div>

      <RecordDialog open={createOpen} onOpenChange={setCreateOpen} onCreated={setSelectedId} />
      <UploadDialog open={uploadOpen} onOpenChange={setUploadOpen} onCreated={setSelectedId} />
      <CorrectionDialog
        key={detail.data?.id ?? "none"}
        open={correctionOpen}
        onOpenChange={setCorrectionOpen}
        record={detail.data ?? null}
      />
    </div>
  );
}
