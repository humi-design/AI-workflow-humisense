import { Bell, Menu, Search, Sparkles } from "lucide-react";
import { useLocation } from "react-router-dom";

import { useShell } from "@/components/layout/shell-context";
import { OrgSwitcher } from "@/components/shell/org-switcher";
import { ProfileMenu } from "@/components/shell/profile-menu";
import { Button } from "@/components/ui/button";
import { useNotifications } from "@/lib/hooks/use-workspace-data";
import { navItemForPath } from "@/lib/navigation";
import { useAuth } from "@/providers/auth-provider";

export function Topbar({ onOpenMobileNav }: { onOpenMobileNav: () => void }) {
  const { pathname } = useLocation();
  const { organization, organizations, setOrganization, openSearch, openNotifications, openCompanion } = useShell();
  const { session, logout } = useAuth();
  const notifications = useNotifications();
  const unread = notifications.data.filter((notification) => notification.unread).length;
  const current = navItemForPath(pathname);
  if (!session) return null;
  const name = session.user.full_name?.trim() || session.user.email.split("@")[0];
  const user = {
    name,
    role: session.roles.length > 0 ? session.roles.join(", ") : "Member",
    initials: name
      .split(/\s+/)
      .map((part) => part[0])
      .slice(0, 2)
      .join("")
      .toUpperCase(),
    email: session.user.email,
  };

  return (
    <header className="sticky top-0 z-40 border-b bg-background/88 backdrop-blur-xl supports-[backdrop-filter]:bg-background/76">
      <div className="flex h-16 items-center gap-3 px-4 sm:px-6 lg:px-8">
        <Button
          variant="ghost"
          size="icon"
          className="md:hidden"
          onClick={onOpenMobileNav}
          aria-label="Open navigation"
        >
          <Menu aria-hidden="true" />
        </Button>

        <div className="min-w-0 flex-1">
          <p className="font-mono text-[9px] uppercase tracking-[0.16em] text-muted-foreground">
            {organization.name} · {organization.site.split(" · ")[0]}
          </p>
          <p className="mt-0.5 truncate font-display text-sm font-semibold tracking-tight">
            {current?.label ?? "Workspace"}
          </p>
        </div>

        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={openSearch}
            className="hidden h-9 w-52 items-center gap-2 border bg-card px-3 text-left text-xs text-muted-foreground transition-colors hover:bg-muted/50 xl:flex"
            aria-label="Search the workspace"
          >
            <Search className="size-3.5" aria-hidden="true" />
            <span className="flex-1">Search</span>
            <span className="border px-1.5 py-0.5 font-mono text-[9px]">⌘K</span>
          </button>
          <Button
            variant="ghost"
            size="icon"
            className="xl:hidden"
            onClick={openSearch}
            aria-label="Search the workspace"
          >
            <Search aria-hidden="true" />
          </Button>

          <Button
            variant="outline"
            size="sm"
            onClick={() => openCompanion(current?.label)}
            className="hidden sm:inline-flex"
          >
            <Sparkles className="text-primary" aria-hidden="true" />
            Companion
          </Button>
          <Button
            variant="ghost"
            size="icon"
            className="sm:hidden"
            onClick={() => openCompanion(current?.label)}
            aria-label="Open AI Companion"
          >
            <Sparkles aria-hidden="true" />
          </Button>

          <button
            type="button"
            onClick={openNotifications}
            className="relative flex size-9 items-center justify-center border bg-card text-muted-foreground transition-colors hover:bg-muted/50 hover:text-foreground"
            aria-label={`Notifications${unread ? `, ${unread} unread` : ""}`}
          >
            <Bell className="size-4" aria-hidden="true" />
            {unread > 0 ? (
              <span className="absolute right-1.5 top-1.5 flex size-4 items-center justify-center rounded-full bg-primary font-mono text-[8px] font-medium text-primary-foreground">
                {unread > 9 ? "9+" : unread}
              </span>
            ) : null}
          </button>

          <OrgSwitcher organizations={organizations} value={organization} onChange={setOrganization} />
          <ProfileMenu user={user} onLogout={() => void logout()} />
        </div>
      </div>
    </header>
  );
}
