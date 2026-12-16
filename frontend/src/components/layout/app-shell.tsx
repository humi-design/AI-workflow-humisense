import { useCallback, useEffect, useMemo, useState } from "react";
import { Outlet, useLocation } from "react-router-dom";

import { CompanionConversation } from "@/components/companion/companion-conversation";
import { Sidebar } from "@/components/layout/sidebar";
import { MiniAssistant } from "@/components/mini/mini-assistant";
import {
  ShellContext,
  type CompanionOpenContext,
  type WorkspaceOrganization,
} from "@/components/layout/shell-context";
import { Topbar } from "@/components/layout/topbar";
import { SlideOver } from "@/components/shell/dialog";
import { NotificationPanel } from "@/components/shell/notification-panel";
import { SearchDialog } from "@/components/shell/search-dialog";
import { useAuth } from "@/providers/auth-provider";

function CompanionPanel({
  open,
  onClose,
  context,
  conversationId,
  onConversationCreated,
}: {
  open: boolean;
  onClose: () => void;
  context?: CompanionOpenContext;
  conversationId?: string;
  onConversationCreated: (conversationId: string) => void;
}) {
  const contextRef = typeof context === "object" ? context : undefined;
  const contextLabel =
    typeof context === "string"
      ? context
      : contextRef?.label ?? (contextRef ? `${contextRef.type} ${contextRef.id}` : undefined);
  return (
    <SlideOver
      open={open}
      onClose={onClose}
      title="AI Companion"
      description={
        contextLabel
          ? `Context: ${contextLabel}. Ask for a summary, a decision brief or a next step.`
          : "A personal operating companion across work, assets and approvals."
      }
      width="max-w-lg"
    >
      <CompanionConversation
        contextLabel={contextLabel}
        contextRef={contextRef}
        conversationId={conversationId}
        onConversationCreated={onConversationCreated}
        compact
      />
    </SlideOver>
  );
}

export function AppShell() {
  const { pathname } = useLocation();
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const [notificationsOpen, setNotificationsOpen] = useState(false);
  const [searchOpen, setSearchOpen] = useState(false);
  const [companionOpen, setCompanionOpen] = useState(false);
  const [companionContext, setCompanionContext] = useState<CompanionOpenContext | undefined>();
  const [companionConversationId, setCompanionConversationId] = useState<string | undefined>();
  const { session, switchOrganization } = useAuth();

  useEffect(() => {
    setMobileNavOpen(false);
  }, [pathname]);

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        setSearchOpen(true);
      }
    };
    document.addEventListener("keydown", onKeyDown);
    return () => document.removeEventListener("keydown", onKeyDown);
  }, []);

  const openCompanion = useCallback((context?: CompanionOpenContext) => {
    setCompanionContext(context);
    setCompanionOpen(true);
  }, []);

  const organization = useMemo<WorkspaceOrganization | null>(() => {
    if (!session) return null;
    return {
      id: session.organization.id,
      name: session.organization.name,
      slug: session.organization.slug,
    };
  }, [session]);

  const organizations = useMemo<WorkspaceOrganization[]>(() => {
    if (!session) return [];
    return session.memberships.map((membership) => ({
      id: membership.organization_id,
      name: membership.organization_name || membership.organization_slug,
      slug: membership.organization_slug,
    }));
  }, [session]);

  const setOrganization = useCallback(
    (next: WorkspaceOrganization) => {
      void switchOrganization(next.id).catch(() => undefined);
    },
    [switchOrganization],
  );

  const value = useMemo(
    () => ({
      organization: organization ?? { id: "", name: "", slug: "" },
      organizations,
      setOrganization,
      openSearch: () => setSearchOpen(true),
      openNotifications: () => setNotificationsOpen(true),
      openCompanion,
      closeCompanion: () => setCompanionOpen(false),
    }),
    [openCompanion, organization, organizations, setOrganization],
  );

  if (!session || !organization) {
    return null;
  }

  return (
    <ShellContext.Provider value={value}>
      <div className="min-h-screen bg-background">
        <div className="md:grid md:grid-cols-[17rem_1fr]">
          <Sidebar mobileOpen={mobileNavOpen} onClose={() => setMobileNavOpen(false)} />
          <div className="flex min-h-screen flex-col">
            <Topbar onOpenMobileNav={() => setMobileNavOpen(true)} />
            <main className="app-canvas flex-1">
              <div key={pathname} className="page-enter mx-auto w-full max-w-[1600px] px-4 py-6 sm:px-6 lg:px-8 lg:py-8">
                <Outlet />
              </div>
            </main>
            <footer className="flex flex-wrap items-center justify-between gap-2 border-t px-4 py-3 font-mono text-[9px] uppercase tracking-[0.12em] text-muted-foreground sm:px-6 lg:px-8">
              <span>Humisense Brain · Industrial intelligence operating system</span>
              <span>API v1 · Modular monolith</span>
            </footer>
          </div>
        </div>
      </div>

      <NotificationPanel open={notificationsOpen} onClose={() => setNotificationsOpen(false)} />
      <SearchDialog open={searchOpen} onOpenChange={setSearchOpen} />
      <CompanionPanel
        open={companionOpen}
        onClose={() => setCompanionOpen(false)}
        context={companionContext}
        conversationId={companionConversationId}
        onConversationCreated={setCompanionConversationId}
      />
      <MiniAssistant
        key={`${session.organization.id}:${session.user.id}`}
        organizationId={session.organization.id}
        userId={session.user.id}
      />
    </ShellContext.Provider>
  );
}
