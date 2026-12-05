import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Fingerprint,
  KeyRound,
  Laptop,
  LockKeyhole,
  Mail,
  ShieldCheck,
  ShieldOff,
  Trash2,
} from "lucide-react";
import QRCode from "qrcode";
import { useEffect, useState } from "react";

import { Dialog } from "@/components/shell/dialog";
import { Panel, SectionHeading } from "@/components/shell/presentation";
import { Button } from "@/components/ui/button";
import {
  activateMfa,
  deletePasskey,
  disableMfa,
  enrollMfa,
  fetchMfaStatus,
  fetchPasskeys,
  fetchSessions,
  regenerateRecoveryCodes,
  requestEmailVerification,
  revokeSession,
  type MfaEnrollment,
  type Passkey,
} from "@/lib/api/auth";
import { createPasskey, passkeysSupported } from "@/lib/passkeys";
import { useAuth } from "@/providers/auth-provider";

function RecoveryCodes({ codes }: { codes: string[] }) {
  return (
    <div className="space-y-3">
      <p className="text-sm leading-6 text-muted-foreground">
        These codes are shown once. Store them somewhere safe; each code can be used one time if you
        lose your authenticator.
      </p>
      <div className="grid grid-cols-2 gap-2 border bg-muted/30 p-3 font-mono text-xs">
        {codes.map((code) => (
          <span key={code}>{code}</span>
        ))}
      </div>
    </div>
  );
}

export function SecurityPanel() {
  const { session, me } = useAuth();
  const queryClient = useQueryClient();
  const [setupOpen, setSetupOpen] = useState(false);
  const [password, setPassword] = useState("");
  const [enrollment, setEnrollment] = useState<MfaEnrollment | null>(null);
  const [qrDataUrl, setQrDataUrl] = useState<string | null>(null);
  const [code, setCode] = useState("");
  const [recoveryCodes, setRecoveryCodes] = useState<string[] | null>(null);
  const [reauthOpen, setReauthOpen] = useState(false);
  const [reauthAction, setReauthAction] = useState<"disable" | "regenerate">("disable");
  const [reauthPassword, setReauthPassword] = useState("");
  const [reauthCode, setReauthCode] = useState("");
  const [useRecoveryCode, setUseRecoveryCode] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [passkeyOpen, setPasskeyOpen] = useState(false);
  const [passkeyName, setPasskeyName] = useState("This device");
  const [passkeyPassword, setPasskeyPassword] = useState("");
  const [passkeyError, setPasskeyError] = useState<string | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<Passkey | null>(null);
  const [deletePassword, setDeletePassword] = useState("");

  const statusQuery = useQuery({
    queryKey: ["mfa-status"],
    queryFn: fetchMfaStatus,
    enabled: Boolean(session),
  });
  const sessionsQuery = useQuery({
    queryKey: ["auth-sessions"],
    queryFn: fetchSessions,
    enabled: Boolean(session),
  });
  const passkeysQuery = useQuery({
    queryKey: ["passkeys"],
    queryFn: fetchPasskeys,
    enabled: Boolean(session),
  });

  useEffect(() => {
    if (!enrollment) {
      setQrDataUrl(null);
      return;
    }
    let active = true;
    QRCode.toDataURL(enrollment.otpauth_uri, { margin: 1, width: 220 })
      .then((url) => {
        if (active) setQrDataUrl(url);
      })
      .catch(() => {
        if (active) setQrDataUrl(null);
      });
    return () => {
      active = false;
    };
  }, [enrollment]);

  const enrollMutation = useMutation({
    mutationFn: () => enrollMfa(password),
    onSuccess: (result) => {
      setEnrollment(result);
      setPassword("");
      setError(null);
    },
    onError: (caught: Error) => setError(caught.message),
  });

  const activateMutation = useMutation({
    mutationFn: () => activateMfa(code),
    onSuccess: async (result) => {
      setSetupOpen(false);
      setEnrollment(null);
      setCode("");
      setRecoveryCodes(result.recovery_codes);
      setNotice("Two-step verification is enabled.");
      await queryClient.invalidateQueries({ queryKey: ["mfa-status"] });
      await me().catch(() => undefined);
    },
    onError: (caught: Error) => setError(caught.message),
  });

  const reauthMutation = useMutation<
    { recovery_codes: string[] } | void,
    Error,
    void
  >({
    mutationFn: () =>
      reauthAction === "disable"
        ? disableMfa({
            password: reauthPassword,
            code: useRecoveryCode ? "" : reauthCode,
            recovery_code: useRecoveryCode ? reauthCode : undefined,
          })
        : regenerateRecoveryCodes({
            password: reauthPassword,
            code: useRecoveryCode ? "" : reauthCode,
            recovery_code: useRecoveryCode ? reauthCode : undefined,
          }),
    onSuccess: async (result) => {
      setReauthOpen(false);
      setReauthPassword("");
      setReauthCode("");
      if (reauthAction === "disable") {
        setNotice("Two-step verification is disabled.");
      } else if (result && typeof result === "object" && "recovery_codes" in result) {
        setRecoveryCodes(result.recovery_codes);
      }
      await queryClient.invalidateQueries({ queryKey: ["mfa-status"] });
      await me().catch(() => undefined);
    },
    onError: (caught: Error) => setError(caught.message),
  });

  const revokeMutation = useMutation({
    mutationFn: (sessionId: string) => revokeSession(sessionId),
    onSuccess: async () => {
      setNotice("Session revoked.");
      await queryClient.invalidateQueries({ queryKey: ["auth-sessions"] });
    },
    onError: (caught: Error) => setError(caught.message),
  });

  const passkeyMutation = useMutation({
    mutationFn: () => createPasskey(passkeyPassword, passkeyName.trim() || "Passkey"),
    onSuccess: async () => {
      setPasskeyOpen(false);
      setPasskeyPassword("");
      setPasskeyName("This device");
      setNotice("Passkey registered.");
      await queryClient.invalidateQueries({ queryKey: ["passkeys"] });
    },
    onError: (caught: Error) => setPasskeyError(caught.message),
  });

  const deletePasskeyMutation = useMutation({
    mutationFn: (item: Passkey) => deletePasskey(item.id, deletePassword),
    onSuccess: async () => {
      setDeleteTarget(null);
      setDeletePassword("");
      setNotice("Passkey removed.");
      await queryClient.invalidateQueries({ queryKey: ["passkeys"] });
    },
    onError: (caught: Error) => setError(caught.message),
  });

  const verificationMutation = useMutation({
    mutationFn: requestEmailVerification,
    onSuccess: () => setNotice("Verification email queued. Check your inbox."),
    onError: (caught: Error) => setError(caught.message),
  });

  const status = statusQuery.data;
  const requiredByOrganization = session?.organization.mfa_required ?? false;

  return (
    <div className="space-y-6">
      <Panel>
        <div className="flex flex-wrap items-center justify-between gap-3 px-4 py-4 sm:px-5">
          <div>
            <p className="text-sm font-medium">Email verification</p>
            <p className="mt-1 text-xs text-muted-foreground">
              {session?.user.email_verified_at
                ? `Verified ${new Date(session.user.email_verified_at).toLocaleDateString()}.`
                : "Your email address is not verified yet."}
            </p>
          </div>
          <div className="flex items-center gap-2">
            <Mail className="size-4 text-muted-foreground" aria-hidden="true" />
            <Button
              variant="outline"
              size="sm"
              disabled={Boolean(session?.user.email_verified_at) || verificationMutation.isPending}
              onClick={() => verificationMutation.mutate()}
            >
              {verificationMutation.isPending ? "Queueing…" : "Resend verification"}
            </Button>
          </div>
        </div>
      </Panel>

      <Panel>
        <div className="flex flex-wrap items-center justify-between gap-3 border-b px-4 py-4 sm:px-5">
          <SectionHeading
            title="Two-step verification"
            description="TOTP authenticator with one-time recovery codes. Required for privileged actions."
          />
          <ShieldCheck className="size-5 text-muted-foreground" aria-hidden="true" />
        </div>
        {requiredByOrganization && !status?.enabled ? (
          <p className="border-b border-warning/30 bg-warning/5 px-4 py-2 text-xs text-warning-foreground dark:text-warning sm:px-5">
            Your organization requires MFA. Enroll now to protect your account.
          </p>
        ) : null}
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
        {statusQuery.isLoading ? (
          <p className="px-4 py-5 text-xs text-muted-foreground sm:px-5">Loading MFA status…</p>
        ) : null}
        <div className="flex flex-wrap items-center justify-between gap-3 px-4 py-5 sm:px-5">
          <div>
            <p className="text-sm font-medium">{status?.enabled ? "Enabled" : "Not enabled"}</p>
            <p className="mt-1 text-xs text-muted-foreground">
              {status?.enabled
                ? `Authenticator active${status.enabled_at ? ` since ${new Date(status.enabled_at).toLocaleDateString()}` : ""}.`
                : "Add a second factor before handling approvals or organization settings."}
            </p>
          </div>
          <div className="flex flex-wrap gap-2">
            {status?.enabled ? (
              <>
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => {
                    setReauthAction("regenerate");
                    setUseRecoveryCode(false);
                    setReauthCode("");
                    setReauthOpen(true);
                  }}
                >
                  <KeyRound aria-hidden="true" />
                  New recovery codes
                </Button>
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => {
                    setReauthAction("disable");
                    setUseRecoveryCode(false);
                    setReauthCode("");
                    setReauthOpen(true);
                  }}
                >
                  <ShieldOff aria-hidden="true" />
                  Disable
                </Button>
              </>
            ) : (
              <Button
                size="sm"
                onClick={() => {
                  setSetupOpen(true);
                  setEnrollment(null);
                  setPassword("");
                  setCode("");
                  setError(null);
                }}
              >
                <ShieldCheck aria-hidden="true" />
                Set up MFA
              </Button>
            )}
          </div>
        </div>
      </Panel>

      <Panel>
        <div className="flex flex-wrap items-center justify-between gap-3 border-b px-4 py-4 sm:px-5">
          <SectionHeading
            title="Active sessions"
            description="Every browser or device holding a refresh token for your account."
          />
          <Laptop className="size-5 text-muted-foreground" aria-hidden="true" />
        </div>
        {sessionsQuery.isLoading ? (
          <p className="px-4 py-5 text-xs text-muted-foreground sm:px-5">Loading sessions…</p>
        ) : null}
        <div className="divide-y">
          {(sessionsQuery.data ?? []).map((item) => (
            <div
              key={item.id}
              className="flex flex-wrap items-center justify-between gap-3 px-4 py-4 sm:px-5"
            >
              <div>
                <p className="text-sm font-medium">
                  {item.user_agent ? item.user_agent.slice(0, 80) : "Unknown client"}
                  {item.id === session?.sessionId ? (
                    <span className="ml-2 border bg-muted px-1.5 py-0.5 text-[9px] uppercase tracking-[0.1em] text-muted-foreground">
                      This session
                    </span>
                  ) : null}
                </p>
                <p className="mt-1 font-mono text-[10px] text-muted-foreground">
                  {item.ip_address ?? "unknown IP"} ·{" "}
                  {item.last_used_at
                    ? `last used ${new Date(item.last_used_at).toLocaleString()}`
                    : "never used"}
                </p>
              </div>
              <Button
                variant="outline"
                size="sm"
                disabled={item.id === session?.sessionId || revokeMutation.isPending}
                onClick={() => revokeMutation.mutate(item.id)}
              >
                Revoke
              </Button>
            </div>
          ))}
        </div>
      </Panel>

      <Panel>
        <div className="flex flex-wrap items-center justify-between gap-3 border-b px-4 py-4 sm:px-5">
          <SectionHeading
            title="Passkeys"
            description="Phishing-resistant sign-in with a device biometric or security key."
          />
          <Fingerprint className="size-5 text-muted-foreground" aria-hidden="true" />
        </div>
        <div className="divide-y">
          {(passkeysQuery.data ?? []).map((item) => (
            <div
              key={item.id}
              className="flex flex-wrap items-center justify-between gap-3 px-4 py-4 sm:px-5"
            >
              <div>
                <p className="text-sm font-medium">{item.name}</p>
                <p className="mt-1 text-xs text-muted-foreground">
                  Added {new Date(item.created_at).toLocaleDateString()}
                  {item.last_used_at
                    ? ` · last used ${new Date(item.last_used_at).toLocaleDateString()}`
                    : " · not used yet"}
                </p>
              </div>
              <Button
                variant="outline"
                size="sm"
                onClick={() => {
                  setDeleteTarget(item);
                  setDeletePassword("");
                }}
              >
                <Trash2 aria-hidden="true" />
                Remove
              </Button>
            </div>
          ))}
        </div>
        <div className="flex flex-wrap items-center justify-between gap-3 px-4 py-4 sm:px-5">
          <p className="text-xs text-muted-foreground">
            {passkeysSupported()
              ? "Passkeys satisfy MFA and can be used from the sign-in screen."
              : "This browser does not expose the WebAuthn API."}
          </p>
          <Button
            size="sm"
            disabled={!passkeysSupported()}
            onClick={() => {
              setPasskeyError(null);
              setPasskeyPassword("");
              setPasskeyOpen(true);
            }}
          >
            <Fingerprint aria-hidden="true" />
            Add passkey
          </Button>
        </div>
      </Panel>

      <Dialog
        open={setupOpen}
        onOpenChange={setSetupOpen}
        title={enrollment ? "Scan and confirm" : "Set up two-step verification"}
        description={
          enrollment
            ? "Scan the QR code with an authenticator app, then enter the 6-digit code it shows."
            : "Confirm your password to start enrollment."
        }
        footer={
          enrollment ? (
            <>
              <Button variant="ghost" onClick={() => setSetupOpen(false)}>
                Cancel
              </Button>
              <Button
                onClick={() => activateMutation.mutate()}
                disabled={code.length !== 6 || activateMutation.isPending}
              >
                {activateMutation.isPending ? "Verifying…" : "Enable MFA"}
              </Button>
            </>
          ) : (
            <>
              <Button variant="ghost" onClick={() => setSetupOpen(false)}>
                Cancel
              </Button>
              <Button
                onClick={() => enrollMutation.mutate()}
                disabled={!password || enrollMutation.isPending}
              >
                {enrollMutation.isPending ? "Starting…" : "Continue"}
              </Button>
            </>
          )
        }
      >
        {enrollment ? (
          <div className="space-y-4">
            <div className="flex justify-center border bg-white p-4">
              {qrDataUrl ? (
                <img src={qrDataUrl} alt="Authenticator QR code" className="size-52" />
              ) : (
                <p className="py-16 text-xs text-muted-foreground">Generating QR code…</p>
              )}
            </div>
            <div className="border bg-muted/30 p-3">
              <p className="text-[10px] uppercase tracking-[0.12em] text-muted-foreground">
                Manual setup key
              </p>
              <p className="mt-1 break-all font-mono text-xs">{enrollment.secret}</p>
            </div>
            <label className="block">
              <span className="mb-1.5 block text-xs font-medium">6-digit code</span>
              <input
                inputMode="numeric"
                autoComplete="one-time-code"
                maxLength={6}
                value={code}
                onChange={(event) => setCode(event.target.value.replace(/\D/g, ""))}
                className="h-10 w-full border bg-card px-3 font-mono text-sm tracking-[0.3em] outline-none"
                placeholder="000000"
              />
            </label>
          </div>
        ) : (
          <label className="block">
            <span className="mb-1.5 block text-xs font-medium">Current password</span>
            <span className="flex h-10 items-center gap-2 border bg-card px-3">
              <LockKeyhole className="size-3.5 text-muted-foreground" aria-hidden="true" />
              <input
                type="password"
                autoComplete="current-password"
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                className="h-full w-full bg-transparent text-sm outline-none"
              />
            </span>
          </label>
        )}
      </Dialog>

      <Dialog
        open={reauthOpen}
        onOpenChange={setReauthOpen}
        title={reauthAction === "disable" ? "Disable two-step verification" : "Generate new recovery codes"}
        description="Re-authenticate with your password and a current authenticator or recovery code."
        footer={
          <>
            <Button variant="ghost" onClick={() => setReauthOpen(false)}>
              Cancel
            </Button>
            <Button
              onClick={() => reauthMutation.mutate()}
              disabled={!reauthPassword || !reauthCode || reauthMutation.isPending}
            >
              {reauthMutation.isPending ? "Verifying…" : "Confirm"}
            </Button>
          </>
        }
      >
        <div className="space-y-4">
          <label className="block">
            <span className="mb-1.5 block text-xs font-medium">Password</span>
            <input
              type="password"
              autoComplete="current-password"
              value={reauthPassword}
              onChange={(event) => setReauthPassword(event.target.value)}
              className="h-10 w-full border bg-card px-3 text-sm outline-none"
            />
          </label>
          <label className="block">
            <span className="mb-1.5 block text-xs font-medium">
              {useRecoveryCode ? "Recovery code" : "Authenticator code"}
            </span>
            <input
              value={reauthCode}
              onChange={(event) => setReauthCode(event.target.value)}
              className="h-10 w-full border bg-card px-3 font-mono text-sm outline-none"
              placeholder={useRecoveryCode ? "Recovery code" : "000000"}
            />
          </label>
          <button
            type="button"
            className="text-xs text-muted-foreground underline-offset-4 hover:underline"
            onClick={() => {
              setUseRecoveryCode((value) => !value);
              setReauthCode("");
            }}
          >
            {useRecoveryCode ? "Use an authenticator code" : "Use a recovery code"}
          </button>
        </div>
      </Dialog>

      <Dialog
        open={passkeyOpen}
        onOpenChange={setPasskeyOpen}
        title="Register a passkey"
        description="Confirm your password, then approve the prompt from your device."
        footer={
          <>
            <Button variant="ghost" onClick={() => setPasskeyOpen(false)}>
              Cancel
            </Button>
            <Button
              onClick={() => passkeyMutation.mutate()}
              disabled={!passkeyPassword || passkeyMutation.isPending}
            >
              {passkeyMutation.isPending ? "Waiting for device…" : "Register"}
            </Button>
          </>
        }
      >
        <div className="space-y-4">
          {passkeyError ? (
            <p role="alert" className="border border-destructive/30 bg-destructive/5 px-3 py-2 text-xs text-destructive">
              {passkeyError}
            </p>
          ) : null}
          <label className="block">
            <span className="mb-1.5 block text-xs font-medium">Passkey name</span>
            <input
              value={passkeyName}
              onChange={(event) => setPasskeyName(event.target.value)}
              className="h-10 w-full border bg-card px-3 text-sm outline-none"
              maxLength={120}
            />
          </label>
          <label className="block">
            <span className="mb-1.5 block text-xs font-medium">Current password</span>
            <input
              type="password"
              autoComplete="current-password"
              value={passkeyPassword}
              onChange={(event) => setPasskeyPassword(event.target.value)}
              className="h-10 w-full border bg-card px-3 text-sm outline-none"
            />
          </label>
        </div>
      </Dialog>

      <Dialog
        open={deleteTarget !== null}
        onOpenChange={(open) => {
          if (!open) setDeleteTarget(null);
        }}
        title="Remove passkey"
        description="Confirm your password to remove this credential."
        footer={
          <>
            <Button variant="ghost" onClick={() => setDeleteTarget(null)}>
              Cancel
            </Button>
            <Button
              variant="destructive"
              onClick={() => deleteTarget && deletePasskeyMutation.mutate(deleteTarget)}
              disabled={!deletePassword || deletePasskeyMutation.isPending}
            >
              {deletePasskeyMutation.isPending ? "Removing…" : "Remove passkey"}
            </Button>
          </>
        }
      >
        <label className="block">
          <span className="mb-1.5 block text-xs font-medium">Current password</span>
          <input
            type="password"
            autoComplete="current-password"
            value={deletePassword}
            onChange={(event) => setDeletePassword(event.target.value)}
            className="h-10 w-full border bg-card px-3 text-sm outline-none"
          />
        </label>
      </Dialog>

      <Dialog
        open={recoveryCodes !== null}
        onOpenChange={(open) => {
          if (!open) setRecoveryCodes(null);
        }}
        title="Recovery codes"
        description="Store these codes before closing this dialog."
        footer={<Button onClick={() => setRecoveryCodes(null)}>I have stored them</Button>}
      >
        {recoveryCodes ? <RecoveryCodes codes={recoveryCodes} /> : null}
      </Dialog>
    </div>
  );
}
