import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { KeyRound, PlugZap, RefreshCw, Trash2 } from "lucide-react";
import { useState } from "react";

import { ErrorState, LoadingState } from "@/components/shell/states";
import { Button } from "@/components/ui/button";
import {
  createProvider,
  deleteProvider,
  fetchProviders,
  fetchUsage,
  testProvider,
  updateProvider,
  type LlmProviderName,
} from "@/lib/api/ai";
import { formatRelative } from "@/lib/format";

const DEFAULTS: Record<LlmProviderName, string> = {
  openai: "gpt-4.1-mini",
  anthropic: "claude-sonnet-4-20250514",
  groq: "llama-3.3-70b-versatile",
  gemini: "gemini-2.0-flash",
};

export function AiPanel() {
  const queryClient = useQueryClient();
  const providersQuery = useQuery({ queryKey: ["llm-providers"], queryFn: fetchProviders, retry: false });
  const usageQuery = useQuery({ queryKey: ["llm-usage"], queryFn: () => fetchUsage(30), retry: false });
  const [provider, setProvider] = useState<LlmProviderName>("openai");
  const [model, setModel] = useState(DEFAULTS.openai);
  const [apiKey, setApiKey] = useState("");
  const [error, setError] = useState<string | null>(null);

  const refresh = () => {
    void queryClient.invalidateQueries({ queryKey: ["llm-providers"] });
    void queryClient.invalidateQueries({ queryKey: ["llm-usage"] });
  };
  const createMutation = useMutation({
    mutationFn: () => createProvider({ provider, model, api_key: apiKey || undefined, is_default: (providersQuery.data?.length ?? 0) === 0 }),
    onSuccess: () => { setApiKey(""); setError(null); refresh(); },
    onError: (mutationError) => setError(mutationError instanceof Error ? mutationError.message : "Provider could not be saved."),
  });
  const testMutation = useMutation({
    mutationFn: (id: string) => testProvider(id),
    onSuccess: refresh,
    onError: (mutationError) => setError(mutationError instanceof Error ? mutationError.message : "Provider test failed."),
  });
  const deleteMutation = useMutation({
    mutationFn: (id: string) => deleteProvider(id),
    onSuccess: refresh,
    onError: (mutationError) => setError(mutationError instanceof Error ? mutationError.message : "Provider could not be removed."),
  });
  const defaultMutation = useMutation({
    mutationFn: (id: string) => updateProvider(id, { is_default: true }),
    onSuccess: refresh,
  });

  return (
    <div className="space-y-6">
      <div className="border bg-card">
        <div className="border-b px-4 py-4 sm:px-5">
          <h2 className="font-display text-base font-semibold">AI providers</h2>
          <p className="mt-1 text-xs text-muted-foreground">Provider credentials are encrypted at rest and never returned by the API.</p>
        </div>
        <div className="space-y-4 px-4 py-5 sm:px-5">
          {error ? <ErrorState title="Provider action failed" description={error} /> : null}
          <div className="grid gap-4 sm:grid-cols-3">
            <label className="block">
              <span className="eyebrow text-muted-foreground">Provider</span>
              <select value={provider} onChange={(event) => { const next = event.target.value as LlmProviderName; setProvider(next); setModel(DEFAULTS[next]); }} className="mt-2 h-10 w-full border bg-background px-3 text-sm">
                <option value="openai">OpenAI</option>
                <option value="anthropic">Anthropic Claude</option>
                <option value="groq">Groq</option>
                <option value="gemini">Google Gemini</option>
              </select>
            </label>
            <label className="block">
              <span className="eyebrow text-muted-foreground">Model</span>
              <input value={model} onChange={(event) => setModel(event.target.value)} className="mt-2 h-10 w-full border bg-background px-3 font-mono text-xs" />
            </label>
            <label className="block">
              <span className="eyebrow text-muted-foreground">API key</span>
              <input type="password" value={apiKey} onChange={(event) => setApiKey(event.target.value)} placeholder="Stored encrypted" className="mt-2 h-10 w-full border bg-background px-3 text-sm" />
            </label>
          </div>
          <Button onClick={() => createMutation.mutate()} disabled={!model.trim() || createMutation.isPending}>
            <PlugZap aria-hidden="true" />Add provider
          </Button>
        </div>
      </div>

      <div className="border bg-card">
        <div className="flex items-center justify-between border-b px-4 py-4 sm:px-5">
          <div><h2 className="font-display text-base font-semibold">Configured providers</h2><p className="mt-1 text-xs text-muted-foreground">Health checks run on demand and from the scheduled provider-health task.</p></div>
          <Button variant="outline" size="sm" onClick={refresh}><RefreshCw aria-hidden="true" />Refresh</Button>
        </div>
        {providersQuery.isLoading ? <div className="p-4"><LoadingState rows={3} /></div> : null}
        {providersQuery.isError ? <div className="p-4"><ErrorState title="Providers unavailable" description={providersQuery.error instanceof Error ? providersQuery.error.message : "The API is unreachable."} /></div> : null}
        <div className="divide-y">
          {providersQuery.data?.map((item) => (
            <div key={item.id} className="flex flex-wrap items-center justify-between gap-3 px-4 py-4 sm:px-5">
              <div>
                <p className="text-sm font-medium">{item.provider} · {item.model} {item.is_default ? <span className="ml-2 border border-primary/30 px-1.5 py-0.5 font-mono text-[9px] uppercase text-primary">default</span> : null}</p>
                <p className="mt-1 flex items-center gap-2 text-[11px] text-muted-foreground"><KeyRound className="size-3" aria-hidden="true" />{item.has_api_key ? "Key stored" : "No key"} · {item.last_health_status ?? "not checked"}{item.last_health_at ? ` · ${formatRelative(item.last_health_at)}` : ""}</p>
              </div>
              <div className="flex gap-2">
                {!item.is_default ? <Button size="sm" variant="outline" onClick={() => defaultMutation.mutate(item.id)}>Make default</Button> : null}
                <Button size="sm" variant="outline" onClick={() => testMutation.mutate(item.id)} disabled={testMutation.isPending}>Test</Button>
                <Button size="sm" variant="outline" onClick={() => deleteMutation.mutate(item.id)} disabled={deleteMutation.isPending} aria-label={`Delete ${item.provider}`}><Trash2 aria-hidden="true" /></Button>
              </div>
            </div>
          ))}
          {providersQuery.data?.length === 0 ? <p className="px-4 py-6 text-sm text-muted-foreground sm:px-5">No providers configured. Add one to enable agents.</p> : null}
        </div>
      </div>

      <div className="border bg-card">
        <div className="border-b px-4 py-4 sm:px-5"><h2 className="font-display text-base font-semibold">Usage · last 30 days</h2></div>
        <div className="divide-y">
          {usageQuery.data?.map((row) => (
            <div key={`${row.provider}-${row.model}`} className="flex items-center justify-between gap-3 px-4 py-3 text-xs sm:px-5">
              <span className="font-medium">{row.provider} · {row.model}</span>
              <span className="font-mono text-muted-foreground">{row.requests} req · {row.total_tokens.toLocaleString()} tokens · ${(row.cost_micros / 1_000_000).toFixed(4)}</span>
            </div>
          ))}
          {usageQuery.data?.length === 0 ? <p className="px-4 py-6 text-sm text-muted-foreground sm:px-5">No usage recorded yet.</p> : null}
        </div>
      </div>
    </div>
  );
}
