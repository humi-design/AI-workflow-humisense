import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { KeyRound, Mail, RotateCw, ShieldOff, UserPlus, UsersRound } from "lucide-react";
import { useState } from "react";

import { Dialog } from "@/components/shell/dialog";
import { Panel, SectionHeading, StatusLabel } from "@/components/shell/presentation";
import { Button } from "@/components/ui/button";
import { inviteMember, type AuthMembership, type Invitation } from "@/lib/api/auth";
import {
  assignMemberRole,
  listInvitations,
  listMembers,
  listRoles,
  removeMember,
  removeMemberRole,
  resendInvitation,
  resetMemberMfa,
  revokeInvitation,
  unlockMember,
  updateMember,
} from "@/lib/api/members";
import { useAuth } from "@/providers/auth-provider";

function emailTone(status: string | null): string {
  if (status === "failed") return "failed";
  if (status === "sent") return "sent";
  return "queued";
}

function EmailStatus({ status }: { status: string | null }) {
  if (!status) return null;
  return (
    <span className="ml-2 font-mono text-[9px] uppercase tracking-[0.1em] text-muted-foreground">
      email {status}
    </span>
  );
}

export function MembersPanel() {
  const { session } = useAuth();
  const queryClient = useQueryClient();
  const canManage = session?.permissions.includes("user.manage") ?? false;
  const canManageRoles = session?.permissions.includes("role.manage") ?? false;
  const [inviteOpen, setInviteOpen] = useState(false);
  const [inviteEmail, setInviteEmail] = useState("");
  const [inviteRole, setInviteRole] = useState("");
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const membersQuery = useQuery({
    queryKey: ["members"],
    queryFn: listMembers,
    enabled: Boolean(session),
  });
  const rolesQuery = useQuery({
    queryKey: ["roles"],
    queryFn: listRoles,
    enabled: Boolean(session) && (canManageRoles || canManage),
  });
  const invitationsQuery = useQuery({
    queryKey: ["invitations"],
    queryFn: listInvitations,
    enabled: Boolean(session) && canManage,
  });

  const invalidate = async () => {
    await queryClient.invalidateQueries({ queryKey: ["members"] });
    await queryClient.invalidateQueries({ queryKey: ["invitations"] });
  };

  const inviteMutation = useMutation({
    mutationFn: () => inviteMember(inviteEmail, inviteRole || undefined),
    onSuccess: async (invitation: Invitation) => {
      setInviteOpen(false);
      setInviteEmail("");
      setInviteRole("");
      setNotice(
        invitation.email_status === "failed"
          ? "Invitation created, but email delivery failed. Resend it from the invitation list."
          : "Invitation queued for delivery.",
      );
      await invalidate();
    },
    onError: (caught: Error) => setError(caught.message),
  });

  const statusMutation = useMutation({
    mutationFn: ({ member, status }: { member: AuthMembership; status: "active" | "suspended" }) =>
      updateMember(member.id, status),
    onSuccess: async () => {
      setNotice("Membership updated.");
      await invalidate();
    },
    onError: (caught: Error) => setError(caught.message),
  });

  const removeMutation = useMutation({
    mutationFn: (member: AuthMembership) => removeMember(member.id),
    onSuccess: async () => {
      setNotice("Member removed from the organization.");
      await invalidate();
    },
    onError: (caught: Error) => setError(caught.message),
  });

  const roleMutation = useMutation({
    mutationFn: ({ member, roleId }: { member: AuthMembership; roleId: string }) =>
      assignMemberRole(member.id, roleId),
    onSuccess: async () => {
      setNotice("Role assigned.");
      await invalidate();
    },
    onError: (caught: Error) => setError(caught.message),
  });

  const removeRoleMutation = useMutation({
    mutationFn: ({ member, roleId }: { member: AuthMembership; roleId: string }) =>
      removeMemberRole(member.id, roleId),
    onSuccess: async () => {
      setNotice("Role removed.");
      await invalidate();
    },
    onError: (caught: Error) => setError(caught.message),
  });

  const unlockMutation = useMutation({
    mutationFn: (member: AuthMembership) => unlockMember(member.id),
    onSuccess: async () => {
      setNotice("Sign-in lock cleared.");
      await invalidate();
    },
    onError: (caught: Error) => setError(caught.message),
  });

  const resetMfaMutation = useMutation({
    mutationFn: (member: AuthMembership) => resetMemberMfa(member.id),
    onSuccess: async () => {
      setNotice("MFA reset. The member must enroll again after signing in.");
      await invalidate();
    },
    onError: (caught: Error) => setError(caught.message),
  });

  const resendMutation = useMutation({
    mutationFn: (invitation: Invitation) => resendInvitation(invitation.id),
    onSuccess: async () => {
      setNotice("Invitation re-queued with a fresh one-time token.");
      await invalidate();
    },
    onError: (caught: Error) => setError(caught.message),
  });

  const revokeMutation = useMutation({
    mutationFn: (invitation: Invitation) => revokeInvitation(invitation.id),
    onSuccess: async () => {
      setNotice("Invitation revoked.");
      await invalidate();
    },
    onError: (caught: Error) => setError(caught.message),
  });

  const members = membersQuery.data ?? [];
  const roles = rolesQuery.data ?? [];
  const invitations = (invitationsQuery.data ?? []).filter(
    (invitation) => invitation.status === "pending",
  );
  const roleName = (slug: string) => roles.find((role) => role.slug === slug)?.name ?? slug;

  if (!canManage) {
    return (
      <Panel>
        <div className="border-b px-4 py-4 sm:px-5">
          <SectionHeading title="Members & access" description="People inside the organization boundary." />
        </div>
        <p className="px-4 py-5 text-sm text-muted-foreground sm:px-5">
          Your current role cannot manage members. Ask an organization administrator for the
          <span className="font-mono"> user.manage </span> permission.
        </p>
      </Panel>
    );
  }

  return (
    <div className="space-y-6">
      <Panel>
        <div className="flex flex-wrap items-center justify-between gap-3 border-b px-4 py-4 sm:px-5">
          <SectionHeading title="Members & access" description="People inside the organization boundary." />
          <Button size="sm" onClick={() => setInviteOpen(true)}>
            <UserPlus aria-hidden="true" />
            Invite member
          </Button>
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
        {membersQuery.isLoading ? (
          <p className="px-4 py-5 text-xs text-muted-foreground sm:px-5">Loading members…</p>
        ) : null}
        {membersQuery.error ? (
          <p role="alert" className="px-4 py-5 text-xs text-destructive sm:px-5">
            {membersQuery.error.message}
          </p>
        ) : null}
        <div className="divide-y">
          {members.map((member) => {
            const isSelf = member.user_id === session?.user.id;
            const hasAdminRole = member.roles.includes("owner") || member.roles.includes("admin");
            return (
              <div key={member.id} className="flex flex-col gap-3 px-4 py-4 sm:px-5">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div className="flex items-start gap-3">
                    <span className="flex size-8 items-center justify-center border bg-muted/40 font-mono text-[9px]">
                      {(member.full_name ?? member.email).slice(0, 2).toUpperCase()}
                    </span>
                    <div>
                      <p className="text-sm font-medium">
                        {member.full_name ?? member.email}
                        {isSelf ? <span className="ml-2 text-[10px] text-muted-foreground">you</span> : null}
                      </p>
                      <p className="font-mono text-[10px] text-muted-foreground">{member.email}</p>
                      <div className="mt-2 flex flex-wrap items-center gap-1.5">
                        {member.roles.map((role) => (
                          <span key={role} className="inline-flex items-center gap-1 border px-1.5 py-0.5 font-mono text-[9px] uppercase tracking-[0.08em]">
                            {roleName(role)}
                            {canManageRoles ? (
                              <button
                                type="button"
                                aria-label={`Remove ${roleName(role)} role`}
                                className="text-muted-foreground hover:text-destructive"
                                onClick={() => {
                                  const target = roles.find((item) => item.slug === role);
                                  if (target) removeRoleMutation.mutate({ member, roleId: target.id });
                                }}
                              >
                                ×
                              </button>
                            ) : null}
                          </span>
                        ))}
                      </div>
                    </div>
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    <StatusLabel status={member.status} />
                    {canManageRoles && !hasAdminRole ? (
                      <select
                        aria-label={`Assign role to ${member.email}`}
                        defaultValue=""
                        className="h-8 border bg-card px-2 text-xs outline-none"
                        onChange={(event) => {
                          if (event.target.value) {
                            roleMutation.mutate({ member, roleId: event.target.value });
                            event.target.value = "";
                          }
                        }}
                      >
                        <option value="">Assign role…</option>
                        {roles
                          .filter((role) => !member.roles.includes(role.slug))
                          .map((role) => (
                            <option key={role.id} value={role.id}>
                              {role.name}
                            </option>
                          ))}
                      </select>
                    ) : null}
                    {member.status === "active" ? (
                      <Button
                        variant="outline"
                        size="sm"
                        disabled={isSelf}
                        onClick={() => statusMutation.mutate({ member, status: "suspended" })}
                      >
                        Suspend
                      </Button>
                    ) : (
                      <Button
                        variant="outline"
                        size="sm"
                        onClick={() => statusMutation.mutate({ member, status: "active" })}
                      >
                        Activate
                      </Button>
                    )}
                    <Button
                      variant="outline"
                      size="sm"
                      onClick={() => unlockMutation.mutate(member)}
                      title="Clear failed sign-in lock"
                    >
                      <KeyRound aria-hidden="true" />
                      Unlock
                    </Button>
                    <Button
                      variant="outline"
                      size="sm"
                      onClick={() => {
                        if (window.confirm(`Reset MFA for ${member.email}?`)) {
                          resetMfaMutation.mutate(member);
                        }
                      }}
                    >
                      <ShieldOff aria-hidden="true" />
                      Reset MFA
                    </Button>
                    <Button
                      variant="ghost"
                      size="sm"
                      disabled={isSelf || hasAdminRole}
                      title={hasAdminRole ? "Remove the administrator role first" : undefined}
                      onClick={() => {
                        if (window.confirm(`Remove ${member.email} from the organization?`)) {
                          removeMutation.mutate(member);
                        }
                      }}
                    >
                      Remove
                    </Button>
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      </Panel>

      <Panel>
        <div className="flex items-center justify-between border-b px-4 py-4 sm:px-5">
          <SectionHeading title="Pending invitations" description="One-time links. Resend creates a new token." />
          <Mail className="size-4 text-muted-foreground" aria-hidden="true" />
        </div>
        {invitations.length === 0 ? (
          <p className="px-4 py-5 text-xs text-muted-foreground sm:px-5">No pending invitations.</p>
        ) : (
          <div className="divide-y">
            {invitations.map((invitation) => (
              <div key={invitation.id} className="flex flex-wrap items-center justify-between gap-3 px-4 py-3 sm:px-5">
                <div>
                  <p className="text-sm">{invitation.email}</p>
                  <p className="mt-0.5 text-[10px] text-muted-foreground">
                    expires {new Date(invitation.expires_at).toLocaleString()}
                    <EmailStatus status={invitation.email_status} />
                  </p>
                </div>
                <div className="flex items-center gap-2">
                  <StatusLabel status={emailTone(invitation.email_status)} />
                  <Button variant="outline" size="sm" onClick={() => resendMutation.mutate(invitation)}>
                    <RotateCw aria-hidden="true" />
                    Resend
                  </Button>
                  <Button variant="ghost" size="sm" onClick={() => revokeMutation.mutate(invitation)}>
                    Revoke
                  </Button>
                </div>
              </div>
            ))}
          </div>
        )}
      </Panel>

      <Dialog
        open={inviteOpen}
        onOpenChange={setInviteOpen}
        title="Invite a member"
        description="The invitation is queued in the durable email outbox. Delivery failures are shown here and can be retried."
        footer={
          <>
            <Button variant="ghost" onClick={() => setInviteOpen(false)}>
              Cancel
            </Button>
            <Button
              onClick={() => inviteMutation.mutate()}
              disabled={!inviteEmail || inviteMutation.isPending}
            >
              <UsersRound aria-hidden="true" />
              {inviteMutation.isPending ? "Inviting…" : "Send invitation"}
            </Button>
          </>
        }
      >
        <div className="space-y-4">
          <label className="block">
            <span className="mb-1.5 block text-xs font-medium">Email</span>
            <input
              type="email"
              required
              value={inviteEmail}
              onChange={(event) => setInviteEmail(event.target.value)}
              className="h-10 w-full border bg-card px-3 text-sm outline-none"
              placeholder="teammate@company.com"
            />
          </label>
          <label className="block">
            <span className="mb-1.5 block text-xs font-medium">Role</span>
            <select
              value={inviteRole}
              onChange={(event) => setInviteRole(event.target.value)}
              className="h-10 w-full border bg-card px-3 text-sm outline-none"
            >
              <option value="">Default member role</option>
              {roles
                .filter((role) => role.slug !== "owner" && role.slug !== "superadmin")
                .map((role) => (
                  <option key={role.id} value={role.id}>
                    {role.name}
                  </option>
                ))}
            </select>
          </label>
        </div>
      </Dialog>
    </div>
  );
}
