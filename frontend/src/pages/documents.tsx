import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Archive,
  BookOpen,
  Download,
  FileText,
  History,
  Plus,
  Search,
  Upload,
} from "lucide-react";
import { useState } from "react";

import { Dialog, SlideOver } from "@/components/shell/dialog";
import { FilterSelect, SearchField } from "@/components/shell/filter-bar";
import { PageHeader } from "@/components/shell/page-header";
import { MetricStrip, Panel, SectionHeading, StatusLabel } from "@/components/shell/presentation";
import { EmptyState, ErrorState, LoadingState } from "@/components/shell/states";
import { Button } from "@/components/ui/button";
import {
  archiveDocument,
  createKnowledge,
  downloadDocument,
  fetchDocumentVersions,
  fetchDocuments,
  fetchKnowledge,
  updateKnowledge,
  uploadDocument,
  uploadDocumentVersion,
  type ApiDocument,
  type ApiKnowledgeRecord,
  type KnowledgeStatus,
} from "@/lib/api/documents";
import { formatDate, formatRelative } from "@/lib/format";
import { cn } from "@/lib/utils";

type Tab = "library" | "knowledge";

function bytes(value: number | null): string {
  if (!value) return "0 B";
  if (value < 1024) return `${value} B`;
  if (value < 1024 * 1024) return `${(value / 1024).toFixed(1)} KB`;
  return `${(value / (1024 * 1024)).toFixed(1)} MB`;
}

function UploadDialog({
  open,
  onClose,
  onUploaded,
}: {
  open: boolean;
  onClose: () => void;
  onUploaded: () => void;
}) {
  const [file, setFile] = useState<File | null>(null);
  const [title, setTitle] = useState("");
  const [documentType, setDocumentType] = useState("procedure");
  const [error, setError] = useState<string | null>(null);
  const mutation = useMutation({
    mutationFn: () => {
      if (!file) throw new Error("Choose a document first.");
      return uploadDocument({ file, title: title || undefined, documentType });
    },
    onSuccess: () => {
      onUploaded();
      onClose();
      setFile(null);
      setTitle("");
    },
    onError: (mutationError) => setError(mutationError instanceof Error ? mutationError.message : "Upload failed."),
  });
  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        if (!next) onClose();
      }}
      title="Upload document"
      description="Allowed: PDF, DOCX, XLSX, CSV, TXT, PNG and JPEG. Files are validated and stored outside the public web root."
      footer={
        <>
          <Button variant="outline" onClick={onClose}>Cancel</Button>
          <Button onClick={() => mutation.mutate()} disabled={!file || mutation.isPending}>
            <Upload aria-hidden="true" />
            {mutation.isPending ? "Uploading…" : "Upload"}
          </Button>
        </>
      }
    >
      <div className="space-y-4">
        {error ? <ErrorState title="Upload failed" description={error} /> : null}
        <label className="block">
          <span className="eyebrow text-muted-foreground">File *</span>
          <input
            type="file"
            accept=".pdf,.docx,.xlsx,.csv,.txt,.png,.jpg,.jpeg"
            onChange={(event) => setFile(event.target.files?.[0] ?? null)}
            className="mt-2 block w-full border bg-background p-3 text-sm"
          />
          {file ? <span className="mt-1 block text-xs text-muted-foreground">{file.name} · {bytes(file.size)}</span> : null}
        </label>
        <label className="block">
          <span className="eyebrow text-muted-foreground">Title</span>
          <input value={title} onChange={(event) => setTitle(event.target.value)} placeholder="Use the filename if blank" className="mt-2 h-10 w-full border bg-background px-3 text-sm" />
        </label>
        <label className="block">
          <span className="eyebrow text-muted-foreground">Document type</span>
          <select value={documentType} onChange={(event) => setDocumentType(event.target.value)} className="mt-2 h-10 w-full border bg-background px-3 text-sm">
            {["procedure", "register", "drawing", "report", "policy", "note"].map((item) => <option key={item}>{item}</option>)}
          </select>
        </label>
      </div>
    </Dialog>
  );
}

function VersionPanel({
  document,
  onClose,
  onChanged,
}: {
  document: ApiDocument | null;
  onClose: () => void;
  onChanged: () => void;
}) {
  const [file, setFile] = useState<File | null>(null);
  const [error, setError] = useState<string | null>(null);
  const versionsQuery = useQuery({
    queryKey: ["document-versions", document?.id],
    queryFn: () => fetchDocumentVersions(document!.id),
    enabled: Boolean(document),
  });
  const versionMutation = useMutation({
    mutationFn: () => {
      if (!document || !file) throw new Error("Choose a file first.");
      return uploadDocumentVersion(document.id, file);
    },
    onSuccess: () => {
      onChanged();
      setFile(null);
      void versionsQuery.refetch();
    },
    onError: (mutationError) => setError(mutationError instanceof Error ? mutationError.message : "Version upload failed."),
  });
  return (
    <SlideOver open={Boolean(document)} onClose={onClose} title={document?.title ?? "Document"} description="Version history and download controls." width="max-w-lg">
      <div className="space-y-5 p-5">
        <div className="border p-4">
          <p className="eyebrow text-muted-foreground">Current version</p>
          <p className="mt-2 text-sm">{String(document?.metadata_json.version ?? 1)} · {document?.mime_type ?? "unknown"} · {bytes(document?.size_bytes ?? null)}</p>
          <div className="mt-3 flex gap-2">
            <Button size="sm" variant="outline" onClick={() => document && void downloadDocument(document.id)}>
              <Download aria-hidden="true" /> Download current
            </Button>
            <Button size="sm" variant="ghost" onClick={() => document && void downloadDocument(document.id, Number(document.metadata_json.version ?? 1))}>
              <History aria-hidden="true" /> Download selected
            </Button>
          </div>
        </div>
        {versionsQuery.isLoading ? <LoadingState rows={2} /> : null}
        {versionsQuery.data?.map((version) => (
          <div key={version.version} className="flex items-center justify-between gap-3 border px-4 py-3">
            <div>
              <p className="text-sm font-medium">v{version.version} · {version.original_filename}</p>
              <p className="mt-1 text-[11px] text-muted-foreground">{formatDate(version.uploaded_at)} · {bytes(version.size_bytes)}</p>
            </div>
            <Button size="sm" variant="outline" onClick={() => document && void downloadDocument(document.id, version.version)}>
              <Download aria-hidden="true" />
            </Button>
          </div>
        ))}
        <div className="border-t pt-4">
          <p className="eyebrow text-muted-foreground">Upload new version</p>
          {error ? <p className="mt-2 text-xs text-destructive">{error}</p> : null}
          <input type="file" onChange={(event) => setFile(event.target.files?.[0] ?? null)} className="mt-2 block w-full text-xs" />
          <Button className="mt-3" size="sm" onClick={() => versionMutation.mutate()} disabled={!file || versionMutation.isPending}>
            Upload version
          </Button>
        </div>
      </div>
    </SlideOver>
  );
}

function KnowledgeDialog({
  record,
  open,
  onClose,
  onSaved,
}: {
  record: ApiKnowledgeRecord | null;
  open: boolean;
  onClose: () => void;
  onSaved: () => void;
}) {
  const [title, setTitle] = useState(record?.title ?? "");
  const [content, setContent] = useState(record?.content ?? "");
  const [summary, setSummary] = useState(record?.summary ?? "");
  const [knowledgeType, setKnowledgeType] = useState(record?.knowledge_type ?? "playbook");
  const [tags, setTags] = useState((record?.tags ?? []).join(", "));
  const [status, setStatus] = useState<KnowledgeStatus>(record?.status ?? "active");
  const [error, setError] = useState<string | null>(null);
  const mutation = useMutation({
    mutationFn: () => {
      const payload = {
        title,
        content,
        summary: summary || undefined,
        knowledgeType,
        tags: tags.split(",").map((item) => item.trim()).filter(Boolean),
        status,
      };
      return record ? updateKnowledge(record.id, payload) : createKnowledge(payload);
    },
    onSuccess: () => {
      onSaved();
      onClose();
    },
    onError: (mutationError) => setError(mutationError instanceof Error ? mutationError.message : "Knowledge record could not be saved."),
  });
  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        if (!next) onClose();
      }}
      title={record ? "Edit knowledge record" : "New knowledge record"}
      description="Knowledge is tenant scoped and becomes available to authorized retrieval services."
      size="lg"
      footer={
        <>
          <Button variant="outline" onClick={onClose}>Cancel</Button>
          <Button onClick={() => mutation.mutate()} disabled={!title.trim() || !content.trim() || mutation.isPending}>Save record</Button>
        </>
      }
    >
      <div className="space-y-4">
        {error ? <ErrorState title="Not saved" description={error} /> : null}
        <label className="block"><span className="eyebrow text-muted-foreground">Title *</span><input value={title} onChange={(event) => setTitle(event.target.value)} className="mt-2 h-10 w-full border bg-background px-3 text-sm" /></label>
        <div className="grid gap-4 sm:grid-cols-2">
          <label className="block"><span className="eyebrow text-muted-foreground">Type</span><select value={knowledgeType} onChange={(event) => setKnowledgeType(event.target.value)} className="mt-2 h-10 w-full border bg-background px-3 text-sm">{["playbook", "policy", "lesson", "procedure", "reference"].map((item) => <option key={item}>{item}</option>)}</select></label>
          <label className="block"><span className="eyebrow text-muted-foreground">Status</span><select value={status} onChange={(event) => setStatus(event.target.value as KnowledgeStatus)} className="mt-2 h-10 w-full border bg-background px-3 text-sm">{["draft", "active", "archived"].map((item) => <option key={item}>{item}</option>)}</select></label>
        </div>
        <label className="block"><span className="eyebrow text-muted-foreground">Tags</span><input value={tags} onChange={(event) => setTags(event.target.value)} placeholder="temperature, line-3" className="mt-2 h-10 w-full border bg-background px-3 text-sm" /></label>
        <label className="block"><span className="eyebrow text-muted-foreground">Summary</span><input value={summary} onChange={(event) => setSummary(event.target.value)} className="mt-2 h-10 w-full border bg-background px-3 text-sm" /></label>
        <label className="block"><span className="eyebrow text-muted-foreground">Content *</span><textarea value={content} onChange={(event) => setContent(event.target.value)} rows={8} className="mt-2 w-full border bg-background px-3 py-2 text-sm" /></label>
      </div>
    </Dialog>
  );
}

export function DocumentsPage() {
  const queryClient = useQueryClient();
  const [tab, setTab] = useState<Tab>("library");
  const [documentQuery, setDocumentQuery] = useState("");
  const [documentType, setDocumentType] = useState("");
  const [knowledgeQuery, setKnowledgeQuery] = useState("");
  const [knowledgeTag, setKnowledgeTag] = useState("");
  const [uploadOpen, setUploadOpen] = useState(false);
  const [versionDocument, setVersionDocument] = useState<ApiDocument | null>(null);
  const [knowledgeDialog, setKnowledgeDialog] = useState<{ open: boolean; record: ApiKnowledgeRecord | null }>({ open: false, record: null });

  const documentsQuery = useQuery({
    queryKey: ["documents", documentQuery, documentType],
    queryFn: () => fetchDocuments({ q: documentQuery || undefined, documentType: documentType || undefined }),
  });
  const knowledgeQueryResult = useQuery({
    queryKey: ["knowledge", knowledgeQuery, knowledgeTag],
    queryFn: () => fetchKnowledge({ q: knowledgeQuery || undefined, tag: knowledgeTag || undefined }),
  });

  const invalidate = () => {
    void queryClient.invalidateQueries({ queryKey: ["documents"] });
    void queryClient.invalidateQueries({ queryKey: ["knowledge"] });
  };
  const archiveMutation = useMutation({
    mutationFn: archiveDocument,
    onSuccess: invalidate,
  });

  const documents = documentsQuery.data ?? [];
  const knowledge = knowledgeQueryResult.data ?? [];
  const available = documents.filter((document) => document.status === "available").length;
  const searchable = documents.filter((document) => Boolean(document.metadata_json.searchable)).length;
  const activeKnowledge = knowledge.filter((record) => record.status === "active").length;
  const types = Array.from(new Set(documents.map((document) => document.document_type))).sort();

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Knowledge / Documents"
        title="Documents & knowledge"
        description="Upload operational documents, track versions and publish tenant-scoped knowledge for people and authorized AI retrieval."
        actions={
          <>
            <Button variant="outline" onClick={() => setKnowledgeDialog({ open: true, record: null })}><BookOpen aria-hidden="true" />New knowledge</Button>
            <Button onClick={() => setUploadOpen(true)}><Plus aria-hidden="true" />Upload document</Button>
          </>
        }
      />

      <MetricStrip
        metrics={[
          { label: "Documents", value: String(documents.length), detail: `${available} available`, tone: "ok" },
          { label: "Searchable text", value: String(searchable), detail: "Extracted and indexed", tone: searchable > 0 ? "ok" : "warning" },
          { label: "Knowledge records", value: String(knowledge.length), detail: `${activeKnowledge} active`, tone: "ok" },
          { label: "Tenant scope", value: "Enforced", detail: "Every query is organization scoped", tone: "ok" },
        ]}
      />

      <div className="flex gap-1 border-b">
        {(["library", "knowledge"] as Tab[]).map((item) => (
          <button key={item} type="button" onClick={() => setTab(item)} className={cn("border-b-2 px-4 py-2.5 text-sm capitalize", tab === item ? "border-primary text-foreground" : "border-transparent text-muted-foreground")}>
            {item}
          </button>
        ))}
      </div>

      {tab === "library" ? (
        <Panel>
          <div className="flex flex-col gap-3 border-b px-4 py-4 lg:flex-row lg:items-center lg:justify-between">
            <SectionHeading title="Document library" description="Validated files, processing status and version history." />
            <div className="flex flex-wrap gap-2">
              <SearchField value={documentQuery} onChange={setDocumentQuery} placeholder="Search title or source" />
              <FilterSelect value={documentType} onChange={setDocumentType} label="Filter by document type" options={[{ value: "", label: "All types" }, ...types.map((type) => ({ value: type, label: type }))]} />
            </div>
          </div>
          {documentsQuery.isLoading ? <LoadingState rows={4} /> : null}
          {documentsQuery.isError ? <ErrorState title="Documents unavailable" description={documentsQuery.error instanceof Error ? documentsQuery.error.message : undefined} onRetry={() => void documentsQuery.refetch()} /> : null}
          {!documentsQuery.isLoading && !documentsQuery.isError && documents.length === 0 ? (
            <EmptyState title="No documents match" description="Upload a document or change the search filter." action={<Button onClick={() => setUploadOpen(true)}>Upload document</Button>} icon={FileText} />
          ) : null}
          <div className="divide-y">
            {documents.map((document) => (
              <div key={document.id} className="flex flex-col gap-3 px-4 py-4 sm:flex-row sm:items-center sm:justify-between">
                <div className="flex min-w-0 items-start gap-3">
                  <span className="flex size-9 shrink-0 items-center justify-center border bg-muted/40"><FileText className="size-4 text-muted-foreground" aria-hidden="true" /></span>
                  <div className="min-w-0">
                    <p className="truncate text-sm font-medium">{document.title}</p>
                    <p className="mt-1 text-xs text-muted-foreground">
                      {document.document_type} · {document.mime_type ?? "unknown"} · {bytes(document.size_bytes)} · v{String(document.metadata_json.version ?? 1)}
                    </p>
                    <p className="mt-1 font-mono text-[9px] uppercase tracking-[0.1em] text-muted-foreground">
                      {document.metadata_json.simulated ? "SIMULATED · " : ""}
                      {document.metadata_json.extraction_status ? String(document.metadata_json.extraction_status) : "pending"} · updated {formatRelative(document.updated_at)}
                    </p>
                  </div>
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  <StatusLabel status={document.status} />
                  <Button size="sm" variant="outline" onClick={() => void downloadDocument(document.id)}><Download aria-hidden="true" />Download</Button>
                  <Button size="sm" variant="ghost" onClick={() => setVersionDocument(document)}><History aria-hidden="true" />Versions</Button>
                  <Button size="sm" variant="ghost" onClick={() => archiveMutation.mutate(document.id)} disabled={archiveMutation.isPending}><Archive aria-hidden="true" />Archive</Button>
                </div>
              </div>
            ))}
          </div>
        </Panel>
      ) : null}

      {tab === "knowledge" ? (
        <div className="space-y-6">
          <Panel>
            <div className="flex flex-col gap-3 border-b px-4 py-4 lg:flex-row lg:items-center lg:justify-between">
              <SectionHeading title="Knowledge search" description="Search titles, content and summaries. Results stay inside the current organization." action={<Search className="size-4 text-muted-foreground" aria-hidden="true" />} />
              <div className="flex flex-wrap gap-2">
                <SearchField value={knowledgeQuery} onChange={setKnowledgeQuery} placeholder="Search knowledge" />
                <input value={knowledgeTag} onChange={(event) => setKnowledgeTag(event.target.value)} placeholder="Filter by tag" className="h-9 w-40 border bg-card px-3 text-sm" />
              </div>
            </div>
            {knowledgeQueryResult.isLoading ? <LoadingState rows={4} /> : null}
            {knowledgeQueryResult.isError ? <ErrorState title="Knowledge unavailable" description={knowledgeQueryResult.error instanceof Error ? knowledgeQueryResult.error.message : undefined} onRetry={() => void knowledgeQueryResult.refetch()} /> : null}
            {!knowledgeQueryResult.isLoading && knowledge.length === 0 ? <EmptyState title="No knowledge records" description="Create a record or change the search." action={<Button onClick={() => setKnowledgeDialog({ open: true, record: null })}>New knowledge</Button>} icon={BookOpen} /> : null}
            <div className="divide-y">
              {knowledge.map((record) => (
                <button key={record.id} type="button" onClick={() => setKnowledgeDialog({ open: true, record })} className="block w-full px-4 py-4 text-left transition-colors hover:bg-muted/40">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <p className="text-sm font-medium">{record.title}</p>
                    <div className="flex items-center gap-2"><StatusLabel status={record.status} /><span className="font-mono text-[9px] uppercase tracking-[0.1em] text-muted-foreground">v{record.version}</span></div>
                  </div>
                  <p className="mt-1 line-clamp-2 text-xs leading-5 text-muted-foreground">{record.summary ?? record.content}</p>
                  <p className="mt-2 font-mono text-[9px] uppercase tracking-[0.1em] text-muted-foreground">
                    {record.knowledge_type} · {record.source} · {record.tags.join(", ") || "no tags"}
                  </p>
                </button>
              ))}
            </div>
          </Panel>
        </div>
      ) : null}

      <UploadDialog open={uploadOpen} onClose={() => setUploadOpen(false)} onUploaded={invalidate} />
      <VersionPanel document={versionDocument} onClose={() => setVersionDocument(null)} onChanged={invalidate} />
      {knowledgeDialog.open ? (
        <KnowledgeDialog record={knowledgeDialog.record} open onClose={() => setKnowledgeDialog({ open: false, record: null })} onSaved={invalidate} />
      ) : null}
    </div>
  );
}
