import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { KeyRound, PlugZap, RefreshCw, Trash2 } from "lucide-react";
import { useState } from "react";

import { ErrorState, LoadingState } from "@/components/shell/states";
import { Button } from "@/components/ui/button";
import {
  createProvider,
  createRoutingPolicy,
  deleteProvider,
  deleteRoutingPolicy,
  fetchModels,
  fetchProviders,
  fetchRoutingPolicies,
  fetchUsage,
  fetchUsageEvents,
  rotateProviderKey,
  testProvider,
  updateProvider,
  type LlmOperationType,
  type LlmProvider,
  type LlmProviderName,
} from "@/lib/api/ai";
import { formatRelative } from "@/lib/format";

const DEFAULTS: Record<LlmProviderName, string> = {
  openai: "gpt-4.1-mini",
  anthropic: "claude-sonnet-4-20250514",
  groq: "llama-3.3-70b-versatile",
  gemini: "gemini-2.0-flash",
};

const OPERATIONS: LlmOperationType[] = [
  "general_conversation",
  "industrial_investigation",
  "complex_reasoning",
  "structured_extraction",
  "task_planning",
  "summarization",
  "report_generation",
];

function ProviderOptions() {
  return (
    <>
      <option value="openai">OpenAI</option>
      <option value="anthropic">Anthropic Claude</option>
      <option value="groq">Groq</option>
      <option value="gemini">Google Gemini</option>
    </>
  );
}

export function AiPanel() {
  const queryClient = useQueryClient();
  const providersQuery = useQuery({ queryKey: ["llm-providers"], queryFn: fetchProviders, retry: false });
  const modelsQuery = useQuery({ queryKey: ["llm-models"], queryFn: fetchModels, retry: false });
  const policiesQuery = useQuery({ queryKey: ["llm-routing-policies"], queryFn: fetchRoutingPolicies, retry: false });
  const usageQuery = useQuery({ queryKey: ["llm-usage"], queryFn: () => fetchUsage(30), retry: false });
  const eventsQuery = useQuery({ queryKey: ["llm-usage-events"], queryFn: () => fetchUsageEvents(30, 25), retry: false });
  const [provider, setProvider] = useState<LlmProviderName>("openai");
  const [model, setModel] = useState(DEFAULTS.openai);
  const [apiKey, setApiKey] = useState("");
  const [allowedModels, setAllowedModels] = useState("");
  const [maxOutputTokens, setMaxOutputTokens] = useState("");
  const [temperature, setTemperature] = useState("");
  const [timeoutSeconds, setTimeoutSeconds] = useState("");
  const [maxRetries, setMaxRetries] = useState("");
  const [retryBaseDelay, setRetryBaseDelay] = useState("");
  const [retryMaxDelay, setRetryMaxDelay] = useState("");
  const [monthlyTokenLimit, setMonthlyTokenLimit] = useState("");
  const [inputCost, setInputCost] = useState("");
  const [outputCost, setOutputCost] = useState("");
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editModel, setEditModel] = useState("");
  const [editAllowedModels, setEditAllowedModels] = useState("");
  const [editMaxOutput, setEditMaxOutput] = useState("");
  const [editTemperature, setEditTemperature] = useState("");
  const [editTimeout, setEditTimeout] = useState("");
  const [editMaxRetries, setEditMaxRetries] = useState("");
  const [editRetryBaseDelay, setEditRetryBaseDelay] = useState("");
  const [editRetryMaxDelay, setEditRetryMaxDelay] = useState("");
  const [editMonthlyLimit, setEditMonthlyLimit] = useState("");
  const [editInputCost, setEditInputCost] = useState("");
  const [editOutputCost, setEditOutputCost] = useState("");
  const [editEnabled, setEditEnabled] = useState(true);
  const [rotateKeys, setRotateKeys] = useState<Record<string, string>>({});
  const [operationType, setOperationType] = useState<LlmOperationType>("general_conversation");
  const [policyProvider, setPolicyProvider] = useState<LlmProviderName>("openai");
  const [policyModel, setPolicyModel] = useState("");
  const [fallbackProvider, setFallbackProvider] = useState<LlmProviderName | "">("");
  const [allowFallback, setAllowFallback] = useState(false);
  const [sensitive, setSensitive] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const refresh = () => {
    void queryClient.invalidateQueries({ queryKey: ["llm-providers"] });
    void queryClient.invalidateQueries({ queryKey: ["llm-models"] });
    void queryClient.invalidateQueries({ queryKey: ["llm-routing-policies"] });
    void queryClient.invalidateQueries({ queryKey: ["llm-usage"] });
    void queryClient.invalidateQueries({ queryKey: ["llm-usage-events"] });
  };
  const startEdit = (item: LlmProvider) => {
    const retry = item.retry_policy ?? {};
    setEditingId(item.id);
    setEditModel(item.model);
    setEditAllowedModels(item.allowed_models.join(", "));
    setEditMaxOutput(item.max_output_tokens ? String(item.max_output_tokens) : "");
    setEditTemperature(item.temperature !== null ? String(item.temperature) : "");
    setEditTimeout(item.timeout_seconds !== null ? String(item.timeout_seconds) : "");
    setEditMaxRetries(retry.max_retries !== undefined ? String(retry.max_retries) : "");
    setEditRetryBaseDelay(
      retry.retry_base_delay_seconds !== undefined ? String(retry.retry_base_delay_seconds) : "",
    );
    setEditRetryMaxDelay(
      retry.retry_max_delay_seconds !== undefined ? String(retry.retry_max_delay_seconds) : "",
    );
    setEditMonthlyLimit(item.monthly_token_limit ? String(item.monthly_token_limit) : "");
    setEditInputCost(String(item.input_cost_per_million));
    setEditOutputCost(String(item.output_cost_per_million));
    setEditEnabled(item.enabled);
  };
  const retryPolicy = (
    retries: string,
    baseDelay: string,
    maximumDelay: string,
  ): Record<string, number> => ({
    ...(retries ? { max_retries: Number(retries) } : {}),
    ...(baseDelay ? { retry_base_delay_seconds: Number(baseDelay) } : {}),
    ...(maximumDelay ? { retry_max_delay_seconds: Number(maximumDelay) } : {}),
  });
  const createMutation = useMutation({
    mutationFn: () =>
      createProvider({
        provider,
        model,
        api_key: apiKey || undefined,
        is_default: (providersQuery.data?.length ?? 0) === 0,
        allowed_models: allowedModels.split(",").map((item) => item.trim()).filter(Boolean),
        max_output_tokens: maxOutputTokens ? Number(maxOutputTokens) : undefined,
        temperature: temperature ? Number(temperature) : undefined,
        timeout_seconds: timeoutSeconds ? Number(timeoutSeconds) : undefined,
        retry_policy: retryPolicy(maxRetries, retryBaseDelay, retryMaxDelay),
        monthly_token_limit: monthlyTokenLimit ? Number(monthlyTokenLimit) : undefined,
        input_cost_per_million: inputCost ? Number(inputCost) : undefined,
        output_cost_per_million: outputCost ? Number(outputCost) : undefined,
      }),
    onSuccess: () => {
      setApiKey("");
      setAllowedModels("");
      setMaxOutputTokens("");
      setTemperature("");
      setTimeoutSeconds("");
      setMaxRetries("");
      setRetryBaseDelay("");
      setRetryMaxDelay("");
      setMonthlyTokenLimit("");
      setInputCost("");
      setOutputCost("");
      setError(null);
      refresh();
    },
    onError: (mutationError) => setError(mutationError instanceof Error ? mutationError.message : "Provider could not be saved."),
  });
  const updateMutation = useMutation({
    mutationFn: ({ id, input }: { id: string; input: Record<string, unknown> }) =>
      updateProvider(id, input),
    onSuccess: () => {
      setEditingId(null);
      setError(null);
      refresh();
    },
    onError: (mutationError) => setError(mutationError instanceof Error ? mutationError.message : "Provider could not be updated."),
  });
  const saveEdit = (id: string) => {
    updateMutation.mutate({
      id,
      input: {
        model: editModel.trim(),
        allowed_models: editAllowedModels
          .split(",")
          .map((entry) => entry.trim())
          .filter(Boolean),
        max_output_tokens: editMaxOutput ? Number(editMaxOutput) : null,
        temperature: editTemperature ? Number(editTemperature) : null,
        timeout_seconds: editTimeout ? Number(editTimeout) : null,
        retry_policy: retryPolicy(editMaxRetries, editRetryBaseDelay, editRetryMaxDelay),
        monthly_token_limit: editMonthlyLimit ? Number(editMonthlyLimit) : null,
        input_cost_per_million: Number(editInputCost || 0),
        output_cost_per_million: Number(editOutputCost || 0),
        enabled: editEnabled,
      },
    });
  };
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
  const rotateMutation = useMutation({
    mutationFn: ({ id, key }: { id: string; key: string }) => rotateProviderKey(id, key),
    onSuccess: (_, variables) => {
      setRotateKeys((current) => ({ ...current, [variables.id]: "" }));
      setError(null);
      refresh();
    },
    onError: (mutationError) => setError(mutationError instanceof Error ? mutationError.message : "API key could not be rotated."),
  });
  const createPolicyMutation = useMutation({
    mutationFn: () =>
      createRoutingPolicy({
        operation_type: operationType,
        provider: policyProvider,
        model: policyModel || undefined,
        fallback_chain: fallbackProvider ? [{ provider: fallbackProvider }] : [],
        allow_fallback: allowFallback,
        sensitive,
      }),
    onSuccess: () => {
      setPolicyModel("");
      setFallbackProvider("");
      setAllowFallback(false);
      setSensitive(false);
      setError(null);
      refresh();
    },
    onError: (mutationError) => setError(mutationError instanceof Error ? mutationError.message : "Routing policy could not be saved."),
  });
  const deletePolicyMutation = useMutation({
    mutationFn: (id: string) => deleteRoutingPolicy(id),
    onSuccess: refresh,
    onError: (mutationError) => setError(mutationError instanceof Error ? mutationError.message : "Routing policy could not be removed."),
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
                <ProviderOptions />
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
          <div className="grid gap-4 sm:grid-cols-4">
            <label className="block">
              <span className="eyebrow text-muted-foreground">Allowed models</span>
              <input value={allowedModels} onChange={(event) => setAllowedModels(event.target.value)} placeholder="Comma separated; defaults to model" className="mt-2 h-10 w-full border bg-background px-3 font-mono text-xs" />
            </label>
            <label className="block">
              <span className="eyebrow text-muted-foreground">Max output tokens</span>
              <input type="number" min="1" value={maxOutputTokens} onChange={(event) => setMaxOutputTokens(event.target.value)} className="mt-2 h-10 w-full border bg-background px-3 text-sm" />
            </label>
            <label className="block">
              <span className="eyebrow text-muted-foreground">Temperature</span>
              <input type="number" min="0" max="2" step="0.1" value={temperature} onChange={(event) => setTemperature(event.target.value)} className="mt-2 h-10 w-full border bg-background px-3 text-sm" />
            </label>
            <label className="block">
              <span className="eyebrow text-muted-foreground">Timeout (seconds)</span>
              <input type="number" min="1" max="600" value={timeoutSeconds} onChange={(event) => setTimeoutSeconds(event.target.value)} className="mt-2 h-10 w-full border bg-background px-3 text-sm" />
            </label>
          </div>
          <div className="grid gap-4 sm:grid-cols-3">
            <label className="block">
              <span className="eyebrow text-muted-foreground">Max retries</span>
              <input type="number" min="0" max="5" value={maxRetries} onChange={(event) => setMaxRetries(event.target.value)} placeholder="2" className="mt-2 h-10 w-full border bg-background px-3 text-sm" />
            </label>
            <label className="block">
              <span className="eyebrow text-muted-foreground">Retry base delay (s)</span>
              <input type="number" min="0" step="0.1" value={retryBaseDelay} onChange={(event) => setRetryBaseDelay(event.target.value)} placeholder="0.5" className="mt-2 h-10 w-full border bg-background px-3 text-sm" />
            </label>
            <label className="block">
              <span className="eyebrow text-muted-foreground">Retry max delay (s)</span>
              <input type="number" min="0" step="0.1" value={retryMaxDelay} onChange={(event) => setRetryMaxDelay(event.target.value)} placeholder="5" className="mt-2 h-10 w-full border bg-background px-3 text-sm" />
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
          {providersQuery.data?.map((item) => {
            const capability = modelsQuery.data?.find((entry) => entry.provider_config_id === item.id);
            return (
              <div key={item.id}>
                <div className="flex flex-wrap items-center justify-between gap-3 px-4 py-4 sm:px-5">
                  <div>
                    <p className="text-sm font-medium">{item.provider} · {item.model} {item.is_default ? <span className="ml-2 border border-primary/30 px-1.5 py-0.5 font-mono text-[9px] uppercase text-primary">default</span> : null}{!item.enabled ? <span className="ml-2 border px-1.5 py-0.5 font-mono text-[9px] uppercase text-muted-foreground">disabled</span> : null}</p>
                    <p className="mt-1 flex items-center gap-2 text-[11px] text-muted-foreground"><KeyRound className="size-3" aria-hidden="true" />{item.has_api_key ? "Key stored" : "No key"} · {item.last_health_status ?? "not checked"}{item.last_health_at ? ` · ${formatRelative(item.last_health_at)}` : ""}</p>
                    <p className="mt-1 text-[11px] text-muted-foreground">{item.allowed_models.join(", ") || item.model}{capability ? ` · stream ${capability.model_info.supports_streaming ? "yes" : "no"} · structured ${capability.model_info.supports_structured_output ? "yes" : "no"}` : ""}{item.consecutive_failures ? ` · ${item.consecutive_failures} failures` : ""}{item.circuit_open_until ? " · circuit open" : ""}</p>
                  </div>
                  <div className="flex flex-wrap gap-2">
                    {!item.is_default ? <Button size="sm" variant="outline" onClick={() => defaultMutation.mutate(item.id)}>Make default</Button> : null}
                    <Button size="sm" variant="outline" onClick={() => startEdit(item)}>Edit</Button>
                    <input type="password" value={rotateKeys[item.id] ?? ""} onChange={(event) => setRotateKeys((current) => ({ ...current, [item.id]: event.target.value }))} placeholder="New key" className="h-9 w-32 border bg-background px-2 text-xs" />
                    <Button size="sm" variant="outline" onClick={() => rotateMutation.mutate({ id: item.id, key: rotateKeys[item.id] ?? "" })} disabled={!rotateKeys[item.id]?.trim() || rotateMutation.isPending}>Rotate key</Button>
                    <Button size="sm" variant="outline" onClick={() => testMutation.mutate(item.id)} disabled={testMutation.isPending}>Test</Button>
                    <Button size="sm" variant="outline" onClick={() => deleteMutation.mutate(item.id)} disabled={deleteMutation.isPending} aria-label={`Delete ${item.provider}`}><Trash2 aria-hidden="true" /></Button>
                  </div>
                </div>
                {editingId === item.id ? (
                  <div className="space-y-3 border-t bg-muted/20 px-4 py-4 sm:px-5">
                    <div className="grid gap-3 sm:grid-cols-4">
                      <label className="block">
                        <span className="eyebrow text-muted-foreground">Model</span>
                        <input value={editModel} onChange={(event) => setEditModel(event.target.value)} className="mt-2 h-9 w-full border bg-background px-3 font-mono text-xs" />
                      </label>
                      <label className="block">
                        <span className="eyebrow text-muted-foreground">Allowed models</span>
                        <input value={editAllowedModels} onChange={(event) => setEditAllowedModels(event.target.value)} placeholder="Comma separated" className="mt-2 h-9 w-full border bg-background px-3 font-mono text-xs" />
                      </label>
                      <label className="block">
                        <span className="eyebrow text-muted-foreground">Max output tokens</span>
                        <input type="number" min="1" value={editMaxOutput} onChange={(event) => setEditMaxOutput(event.target.value)} className="mt-2 h-9 w-full border bg-background px-3 text-sm" />
                      </label>
                      <label className="block">
                        <span className="eyebrow text-muted-foreground">Temperature</span>
                        <input type="number" min="0" max="2" step="0.1" value={editTemperature} onChange={(event) => setEditTemperature(event.target.value)} className="mt-2 h-9 w-full border bg-background px-3 text-sm" />
                      </label>
                    </div>
                    <div className="grid gap-3 sm:grid-cols-4">
                      <label className="block">
                        <span className="eyebrow text-muted-foreground">Timeout (seconds)</span>
                        <input type="number" min="1" max="600" value={editTimeout} onChange={(event) => setEditTimeout(event.target.value)} className="mt-2 h-9 w-full border bg-background px-3 text-sm" />
                      </label>
                      <label className="block">
                        <span className="eyebrow text-muted-foreground">Max retries</span>
                        <input type="number" min="0" max="5" value={editMaxRetries} onChange={(event) => setEditMaxRetries(event.target.value)} className="mt-2 h-9 w-full border bg-background px-3 text-sm" />
                      </label>
                      <label className="block">
                        <span className="eyebrow text-muted-foreground">Retry base delay (s)</span>
                        <input type="number" min="0" step="0.1" value={editRetryBaseDelay} onChange={(event) => setEditRetryBaseDelay(event.target.value)} className="mt-2 h-9 w-full border bg-background px-3 text-sm" />
                      </label>
                      <label className="block">
                        <span className="eyebrow text-muted-foreground">Retry max delay (s)</span>
                        <input type="number" min="0" step="0.1" value={editRetryMaxDelay} onChange={(event) => setEditRetryMaxDelay(event.target.value)} className="mt-2 h-9 w-full border bg-background px-3 text-sm" />
                      </label>
                    </div>
                    <div className="grid gap-3 sm:grid-cols-3">
                      <label className="block">
                        <span className="eyebrow text-muted-foreground">Monthly token limit</span>
                        <input type="number" min="1" value={editMonthlyLimit} onChange={(event) => setEditMonthlyLimit(event.target.value)} placeholder="Unlimited" className="mt-2 h-9 w-full border bg-background px-3 text-sm" />
                      </label>
                      <label className="block">
                        <span className="eyebrow text-muted-foreground">Input cost / 1M</span>
                        <input type="number" min="0" step="0.0001" value={editInputCost} onChange={(event) => setEditInputCost(event.target.value)} className="mt-2 h-9 w-full border bg-background px-3 text-sm" />
                      </label>
                      <label className="block">
                        <span className="eyebrow text-muted-foreground">Output cost / 1M</span>
                        <input type="number" min="0" step="0.0001" value={editOutputCost} onChange={(event) => setEditOutputCost(event.target.value)} className="mt-2 h-9 w-full border bg-background px-3 text-sm" />
                      </label>
                    </div>
                    <div className="flex flex-wrap items-center gap-4 text-xs">
                      <label className="flex items-center gap-2"><input type="checkbox" checked={editEnabled} onChange={(event) => setEditEnabled(event.target.checked)} />Enabled</label>
                      <Button size="sm" onClick={() => saveEdit(item.id)} disabled={!editModel.trim() || updateMutation.isPending}>Save changes</Button>
                      <Button size="sm" variant="outline" onClick={() => setEditingId(null)}>Cancel</Button>
                    </div>
                  </div>
                ) : null}
              </div>
            );
          })}
          {providersQuery.data?.length === 0 ? <p className="px-4 py-6 text-sm text-muted-foreground sm:px-5">No providers configured. Add one to enable agents.</p> : null}
        </div>
      </div>

      <div className="border bg-card">
        <div className="border-b px-4 py-4 sm:px-5">
          <h2 className="font-display text-base font-semibold">Routing policies</h2>
          <p className="mt-1 text-xs text-muted-foreground">Fallback is opt-in. Sensitive operations cannot automatically switch providers.</p>
        </div>
        <div className="space-y-4 px-4 py-5 sm:px-5">
          <div className="grid gap-4 sm:grid-cols-4">
            <label className="block">
              <span className="eyebrow text-muted-foreground">Operation</span>
              <select value={operationType} onChange={(event) => setOperationType(event.target.value as LlmOperationType)} className="mt-2 h-10 w-full border bg-background px-3 text-sm">
                {OPERATIONS.map((operation) => <option key={operation} value={operation}>{operation.replaceAll("_", " ")}</option>)}
              </select>
            </label>
            <label className="block">
              <span className="eyebrow text-muted-foreground">Primary provider</span>
              <select value={policyProvider} onChange={(event) => setPolicyProvider(event.target.value as LlmProviderName)} className="mt-2 h-10 w-full border bg-background px-3 text-sm">
                <ProviderOptions />
              </select>
            </label>
            <label className="block">
              <span className="eyebrow text-muted-foreground">Model override</span>
              <input value={policyModel} onChange={(event) => setPolicyModel(event.target.value)} placeholder="Provider default" className="mt-2 h-10 w-full border bg-background px-3 font-mono text-xs" />
            </label>
            <label className="block">
              <span className="eyebrow text-muted-foreground">Fallback provider</span>
              <select value={fallbackProvider} onChange={(event) => setFallbackProvider(event.target.value as LlmProviderName | "")} className="mt-2 h-10 w-full border bg-background px-3 text-sm">
                <option value="">None</option>
                <ProviderOptions />
              </select>
            </label>
          </div>
          <div className="flex flex-wrap items-center gap-4 text-xs">
            <label className="flex items-center gap-2"><input type="checkbox" checked={allowFallback} onChange={(event) => setAllowFallback(event.target.checked)} />Allow automatic fallback</label>
            <label className="flex items-center gap-2"><input type="checkbox" checked={sensitive} onChange={(event) => setSensitive(event.target.checked)} />Sensitive operation</label>
            <Button size="sm" onClick={() => createPolicyMutation.mutate()} disabled={createPolicyMutation.isPending || (sensitive && allowFallback)}>Add policy</Button>
          </div>
          {policiesQuery.isError ? <ErrorState title="Routing policies unavailable" description={policiesQuery.error instanceof Error ? policiesQuery.error.message : "The API is unreachable."} /> : null}
          <div className="divide-y border">
            {policiesQuery.data?.map((policy) => (
              <div key={policy.id} className="flex flex-wrap items-center justify-between gap-3 px-3 py-3 text-xs">
                <div>
                  <p className="font-medium">{policy.operation_type.replaceAll("_", " ")} → {policy.provider}{policy.model ? ` · ${policy.model}` : ""}</p>
                  <p className="mt-1 text-muted-foreground">{policy.allow_fallback ? `Fallback: ${policy.fallback_chain.map((item) => item.provider).join(", ") || "none configured"}` : "No automatic fallback"}{policy.sensitive ? " · sensitive" : ""}</p>
                </div>
                <Button size="sm" variant="outline" onClick={() => deletePolicyMutation.mutate(policy.id)} disabled={deletePolicyMutation.isPending} aria-label={`Delete ${policy.operation_type} policy`}><Trash2 aria-hidden="true" /></Button>
              </div>
            ))}
            {policiesQuery.data?.length === 0 ? <p className="px-3 py-4 text-sm text-muted-foreground">No routing policies. Requests use the default provider without fallback.</p> : null}
          </div>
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

      <div className="border bg-card">
        <div className="border-b px-4 py-4 sm:px-5"><h2 className="font-display text-base font-semibold">Recent gateway events</h2></div>
        <div className="divide-y">
          {eventsQuery.data?.map((event) => (
            <div key={event.id} className="flex flex-wrap items-center justify-between gap-3 px-4 py-3 text-xs sm:px-5">
              <span className="font-medium">{event.provider} · {event.request_type} · {event.status}{event.provider_changed ? " · fallback" : ""}</span>
              <span className="font-mono text-muted-foreground">{event.duration_ms} ms · {event.total_tokens} tokens{event.error_category ? ` · ${event.error_category}` : ""}</span>
            </div>
          ))}
          {eventsQuery.data?.length === 0 ? <p className="px-4 py-6 text-sm text-muted-foreground sm:px-5">No gateway events recorded yet.</p> : null}
        </div>
      </div>
    </div>
  );
}
