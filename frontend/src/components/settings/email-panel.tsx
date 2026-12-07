import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Mail, RotateCcw, ServerCog } from "lucide-react";
import { useEffect, useState } from "react";

import { Dialog } from "@/components/shell/dialog";
import { Panel, SectionHeading, StatusLabel } from "@/components/shell/presentation";
import { Button } from "@/components/ui/button";
import {
  fetchEmailOutbox,
  fetchEmailOutboxStats,
  retryEmailOutbox,
  stepUp,
  updateOrganizationEmailSettings,
} from "@/lib/api/auth";
import { useAuth } from "@/providers/auth-provider";

interface EmailForm {
  smtp_enabled: boolean;
  smtp_host: string;
  smtp_port: number;
  smtp_username: string;
  smtp_password: string;
  clear_smtp_password: boolean;
  smtp_use_tls: boolean;
  smtp_use_ssl: boolean;
  email_from_address: string;
  email_from_name: string;
  brand_name: string;
  brand_primary_color: string;
  brand_logo_url: string;
}

const EMPTY_FORM: EmailForm = {
  smtp_enabled: false,
  smtp_host: "",
  smtp_port: 587,
  smtp_username: "",
  smtp_password: "",
  clear_smtp_password: false,
  smtp_use_tls: true,
  smtp_use_ssl: false,
  email_from_address: "",
  email_from_name: "",
  brand_name: "",
  brand_primary_color: "#111111",
  brand_logo_url: "",
};

export function EmailPanel() {
  const { session, me } = useAuth();
  const queryClient = useQueryClient();
  const [form, setForm] = useState<EmailForm>(EMPTY_FORM);
  const [stepUpOpen, setStepUpOpen] = useState(false);
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  useEffect(() => {
    if (!session) return;
    const organization = session.organization;
    setForm({
      smtp_enabled: organization.smtp_enabled,
      smtp_host: organization.smtp_host ?? "",
      smtp_port: organization.smtp_port,
      smtp_username: organization.smtp_username ?? "",
      smtp_password: "",
      clear_smtp_password: false,
      smtp_use_tls: organization.smtp_use_tls,
      smtp_use_ssl: organization.smtp_use_ssl,
      email_from_address: organization.email_from_address ?? "",
      email_from_name: organization.email_from_name ?? "",
      brand_name: organization.brand_name ?? "",
      brand_primary_color: organization.brand_primary_color ?? "#111111",
      brand_logo_url: organization.brand_logo_url ?? "",
    });
  }, [session]);

  const statsQuery = useQuery({
    queryKey: ["email-outbox-stats"],
    queryFn: fetchEmailOutboxStats,
    enabled: Boolean(session),
    refetchInterval: 30_000,
  });
  const outboxQuery = useQuery({
    queryKey: ["email-outbox"],
    queryFn: fetchEmailOutbox,
    enabled: Boolean(session),
    refetchInterval: 30_000,
  });

  const saveMutation = useMutation({
    mutationFn: async () => {
      await stepUp({ password, code: code || undefined });
      return updateOrganizationEmailSettings({
        smtp_enabled: form.smtp_enabled,
        smtp_host: form.smtp_host || null,
        smtp_port: form.smtp_port,
        smtp_username: form.smtp_username || null,
        smtp_password: form.smtp_password || undefined,
        clear_smtp_password: form.clear_smtp_password,
        smtp_use_tls: form.smtp_use_tls,
        smtp_use_ssl: form.smtp_use_ssl,
        email_from_address: form.email_from_address || null,
        email_from_name: form.email_from_name || null,
        brand_name: form.brand_name || null,
        brand_primary_color: form.brand_primary_color || null,
        brand_logo_url: form.brand_logo_url || null,
      });
    },
    onSuccess: async () => {
      setStepUpOpen(false);
      setPassword("");
      setCode("");
      setError(null);
      setNotice("Email and branding settings saved.");
      await me().catch(() => undefined);
      await queryClient.invalidateQueries({ queryKey: ["email-outbox-stats"] });
    },
    onError: (caught: Error) => setError(caught.message),
  });

  const retryMutation = useMutation({
    mutationFn: (id: string) => retryEmailOutbox(id),
    onSuccess: async () => {
      setNotice("Email delivery queued for retry.");
      await queryClient.invalidateQueries({ queryKey: ["email-outbox"] });
      await queryClient.invalidateQueries({ queryKey: ["email-outbox-stats"] });
    },
    onError: (caught: Error) => setError(caught.message),
  });

  const stats = statsQuery.data;

  return (
    <div className="space-y-6">
      <Panel>
        <div className="flex flex-wrap items-center justify-between gap-3 border-b px-4 py-4 sm:px-5">
          <SectionHeading
            title="Email delivery"
            description="Transactional outbox health and tenant SMTP relay."
          />
          <ServerCog className="size-5 text-muted-foreground" aria-hidden="true" />
        </div>
        {notice ? (
          <p className="border-b border-success/30 bg-success/5 px-4 py-2 text-xs text-success sm:px-5">
            {notice}
          </p>
        ) : null}
        {error ? (
          <p role="alert" className="border-b border-destructive/30 bg-destructive/5 px-4 py-2 text-xs text-destructive sm:px-5">
            {error}
          </p>
        ) : null}
        <div className="grid gap-3 px-4 py-5 sm:grid-cols-4 sm:px-5">
          {[
            { label: "Pending", value: stats?.pending ?? 0 },
            { label: "Sent", value: stats?.sent ?? 0 },
            { label: "Failed", value: stats?.failed ?? 0 },
            { label: "Total", value: stats?.total ?? 0 },
          ].map((item) => (
            <div key={item.label} className="border bg-muted/20 p-3">
              <p className="eyebrow text-muted-foreground">{item.label}</p>
              <p className="mt-1 font-display text-xl">{item.value}</p>
            </div>
          ))}
        </div>
        <div className="divide-y border-t">
          {(outboxQuery.data ?? []).slice(0, 12).map((item) => (
            <div
              key={item.id}
              className="flex flex-wrap items-center justify-between gap-3 px-4 py-3 sm:px-5"
            >
              <div className="min-w-0">
                <p className="truncate text-sm font-medium">{item.subject}</p>
                <p className="mt-0.5 truncate text-xs text-muted-foreground">
                  {item.recipient_email} · {item.template} · attempt {item.attempts}/
                  {item.max_attempts}
                </p>
                {item.last_error ? (
                  <p className="mt-1 truncate font-mono text-[10px] text-destructive">
                    {item.last_error}
                  </p>
                ) : null}
              </div>
              <div className="flex items-center gap-2">
                <StatusLabel status={item.status} />
                {item.status === "failed" ? (
                  <Button
                    variant="outline"
                    size="sm"
                    disabled={retryMutation.isPending}
                    onClick={() => retryMutation.mutate(item.id)}
                  >
                    <RotateCcw aria-hidden="true" />
                    Retry
                  </Button>
                ) : null}
              </div>
            </div>
          ))}
          {outboxQuery.data?.length === 0 ? (
            <p className="px-4 py-5 text-xs text-muted-foreground sm:px-5">
              No transactional email has been queued yet.
            </p>
          ) : null}
        </div>
      </Panel>

      <Panel>
        <div className="flex flex-wrap items-center justify-between gap-3 border-b px-4 py-4 sm:px-5">
          <SectionHeading
            title="Tenant SMTP and branding"
            description="Optional per-organization relay. Credentials are encrypted at rest."
          />
          <Mail className="size-5 text-muted-foreground" aria-hidden="true" />
        </div>
        <div className="grid gap-4 px-4 py-5 sm:grid-cols-2 sm:px-5">
          <label className="flex items-center gap-3 border p-3 text-sm">
            <input
              type="checkbox"
              checked={form.smtp_enabled}
              onChange={(event) => setForm({ ...form, smtp_enabled: event.target.checked })}
            />
            Use tenant SMTP relay
          </label>
          <label className="flex items-center gap-3 border p-3 text-sm">
            <input
              type="checkbox"
              checked={form.clear_smtp_password}
              onChange={(event) =>
                setForm({ ...form, clear_smtp_password: event.target.checked })
              }
            />
            Clear stored SMTP password
          </label>
          {[
            ["SMTP host", "smtp_host", "smtp.example.com"],
            ["SMTP username", "smtp_username", "mailer@example.com"],
            ["From address", "email_from_address", "no-reply@example.com"],
            ["From name", "email_from_name", "Example Plant"],
            ["Brand name", "brand_name", "Example Plant"],
            ["Brand logo URL", "brand_logo_url", "https://example.com/logo.png"],
          ].map(([label, key, placeholder]) => (
            <label key={key} className="block">
              <span className="eyebrow text-muted-foreground">{label}</span>
              <input
                value={String(form[key as keyof EmailForm] ?? "")}
                onChange={(event) => setForm({ ...form, [key]: event.target.value })}
                className="mt-2 h-10 w-full border bg-background px-3 text-sm outline-none focus:border-primary"
                placeholder={placeholder}
              />
            </label>
          ))}
          <label className="block">
            <span className="eyebrow text-muted-foreground">SMTP port</span>
            <input
              type="number"
              min={1}
              max={65535}
              value={form.smtp_port}
              onChange={(event) => setForm({ ...form, smtp_port: Number(event.target.value) })}
              className="mt-2 h-10 w-full border bg-background px-3 text-sm outline-none focus:border-primary"
            />
          </label>
          <label className="block">
            <span className="eyebrow text-muted-foreground">SMTP password</span>
            <input
              type="password"
              autoComplete="new-password"
              value={form.smtp_password}
              onChange={(event) => setForm({ ...form, smtp_password: event.target.value })}
              className="mt-2 h-10 w-full border bg-background px-3 text-sm outline-none focus:border-primary"
              placeholder="Leave blank to keep the stored password"
            />
          </label>
          <label className="block">
            <span className="eyebrow text-muted-foreground">Brand color</span>
            <input
              type="color"
              value={form.brand_primary_color || "#111111"}
              onChange={(event) => setForm({ ...form, brand_primary_color: event.target.value })}
              className="mt-2 h-10 w-full border bg-background px-1"
            />
          </label>
          <div className="flex flex-col gap-2">
            <label className="flex items-center gap-3 text-sm">
              <input
                type="checkbox"
                checked={form.smtp_use_tls}
                onChange={(event) =>
                  setForm({ ...form, smtp_use_tls: event.target.checked, smtp_use_ssl: false })
                }
              />
              STARTTLS
            </label>
            <label className="flex items-center gap-3 text-sm">
              <input
                type="checkbox"
                checked={form.smtp_use_ssl}
                onChange={(event) =>
                  setForm({ ...form, smtp_use_ssl: event.target.checked, smtp_use_tls: false })
                }
              />
              Implicit SSL
            </label>
          </div>
        </div>
        <div className="flex flex-wrap items-center justify-between gap-3 border-t px-4 py-4 sm:px-5">
          <p className="text-[11px] leading-5 text-muted-foreground">
            SMTP changes require recent re-authentication. Without a tenant relay, the platform
            sender is used.
          </p>
          <Button
            onClick={() => {
              setError(null);
              setPassword("");
              setCode("");
              setStepUpOpen(true);
            }}
          >
            Save email settings
          </Button>
        </div>
      </Panel>

      <Dialog
        open={stepUpOpen}
        onOpenChange={setStepUpOpen}
        title="Confirm email settings change"
        description="Re-authenticate to change the tenant mail relay."
        footer={
          <>
            <Button variant="ghost" onClick={() => setStepUpOpen(false)}>
              Cancel
            </Button>
            <Button
              onClick={() => saveMutation.mutate()}
              disabled={!password || saveMutation.isPending}
            >
              {saveMutation.isPending ? "Saving…" : "Save settings"}
            </Button>
          </>
        }
      >
        <div className="space-y-4">
          {error ? (
            <p role="alert" className="border border-destructive/30 bg-destructive/5 px-3 py-2 text-xs text-destructive">
              {error}
            </p>
          ) : null}
          <label className="block">
            <span className="mb-1.5 block text-xs font-medium">Current password</span>
            <input
              type="password"
              autoComplete="current-password"
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              className="h-10 w-full border bg-card px-3 text-sm outline-none"
            />
          </label>
          <label className="block">
            <span className="mb-1.5 block text-xs font-medium">
              Authenticator code <span className="font-normal text-muted-foreground">(if MFA is enabled)</span>
            </span>
            <input
              inputMode="numeric"
              maxLength={6}
              value={code}
              onChange={(event) => setCode(event.target.value.replace(/\D/g, ""))}
              className="h-10 w-full border bg-card px-3 font-mono text-sm outline-none"
              placeholder="000000"
            />
          </label>
        </div>
      </Dialog>
    </div>
  );
}
