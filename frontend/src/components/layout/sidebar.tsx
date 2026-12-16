import { X } from "lucide-react";
import { NavLink } from "react-router-dom";

import { StatusIndicator } from "@/components/shell/status-indicator";
import { getAccessToken } from "@/lib/api/session";
import { useInboxPoll } from "@/lib/hooks/use-inbox";
import { NAV_SECTIONS } from "@/lib/navigation";
import { cn } from "@/lib/utils";

export function Brand({ compact = false }: { compact?: boolean }) {
  return (
    <div className="flex items-center gap-3">
      <span className="relative flex size-9 shrink-0 items-center justify-center border border-sidebar-border bg-sidebar-accent">
        <span className="font-display text-[11px] font-bold tracking-[-0.08em] text-sidebar-foreground">HS</span>
        <span className="absolute -right-px -top-px size-2 bg-sidebar-primary" aria-hidden="true" />
      </span>
      {compact ? null : (
        <span className="leading-tight">
          <span className="block font-display text-sm font-semibold tracking-[-0.02em] text-sidebar-foreground">
            Humisense
          </span>
          <span className="mt-0.5 block font-mono text-[9px] uppercase tracking-[0.16em] text-sidebar-foreground/45">
            Industrial AI OS
          </span>
        </span>
      )}
    </div>
  );
}

function SidebarContent({ onNavigate }: { onNavigate?: () => void }) {
  const live = Boolean(getAccessToken());
  const inboxPoll = useInboxPoll();
  const inboxCount =
    inboxPoll.data?.counts.needs_attention ?? inboxPoll.data?.counts.all ?? 0;
  return (
    <>
      <div className="flex items-center justify-between">
        <Brand />
        {onNavigate ? (
          <button
            type="button"
            onClick={onNavigate}
            className="flex size-8 items-center justify-center border border-sidebar-border text-sidebar-foreground/60 transition-colors hover:bg-sidebar-accent hover:text-sidebar-foreground"
            aria-label="Close navigation"
          >
            <X className="size-4" aria-hidden="true" />
          </button>
        ) : null}
      </div>

      <nav className="mt-8 flex flex-1 flex-col gap-7" aria-label="Primary navigation">
        {NAV_SECTIONS.map((section) => (
          <div key={section.label}>
            <p className="px-3 font-mono text-[9px] font-medium uppercase tracking-[0.18em] text-sidebar-foreground/35">
              {section.label}
            </p>
            <div className="mt-2 space-y-0.5">
              {section.items.map((item) => (
                <NavLink
                  key={item.to}
                  to={item.to}
                  end={item.end}
                  onClick={onNavigate}
                  className={({ isActive }) =>
                    cn(
                      "group relative flex items-center gap-3 px-3 py-2.5 text-[13px] font-medium transition-colors",
                      isActive
                        ? "bg-sidebar-accent text-sidebar-foreground"
                        : "text-sidebar-foreground/58 hover:bg-sidebar-accent/60 hover:text-sidebar-foreground",
                    )
                  }
                >
                  {({ isActive }) => (
                    <>
                      {isActive ? (
                        <span className="absolute inset-y-0 left-0 w-0.5 bg-sidebar-primary" aria-hidden="true" />
                      ) : null}
                      <item.icon
                        className={cn(
                          "size-4 shrink-0 transition-colors",
                          isActive
                            ? "text-sidebar-primary"
                            : "text-sidebar-foreground/45 group-hover:text-sidebar-foreground/75",
                        )}
                        aria-hidden="true"
                      />
                      <span className="flex-1">{item.label}</span>
                      {item.to === "/inbox" && inboxCount > 0 ? (
                        <span className="rounded-sm border border-sidebar-border px-1.5 py-0.5 font-mono text-[9px] text-sidebar-foreground/55">
                          {inboxCount > 99 ? "99+" : inboxCount}
                        </span>
                      ) : null}
                    </>
                  )}
                </NavLink>
              ))}
            </div>
          </div>
        ))}
      </nav>

      <div className="mt-6 border-t border-sidebar-border pt-4">
        <div className="flex items-center justify-between gap-2 px-1">
          <span className="font-mono text-[9px] uppercase tracking-[0.14em] text-sidebar-foreground/35">
            Environment
          </span>
          <StatusIndicator
            tone={live ? "ok" : "warning"}
            label={live ? "Live API" : "Signed out"}
            className="text-[9px] text-sidebar-foreground/55"
          />
        </div>
        <div className="mt-3 grid grid-cols-2 gap-px border border-sidebar-border bg-sidebar-border">
          <div className="bg-sidebar px-2.5 py-2">
            <p className="font-mono text-[9px] uppercase tracking-wider text-sidebar-foreground/35">API</p>
            <p className="mt-1 text-[11px] text-sidebar-foreground/75">v1</p>
          </div>
          <div className="bg-sidebar px-2.5 py-2">
            <p className="font-mono text-[9px] uppercase tracking-wider text-sidebar-foreground/35">Data</p>
            <p className="mt-1 text-[11px] text-sidebar-foreground/75">MySQL 8</p>
          </div>
        </div>
        <p className="mt-3 px-1 font-mono text-[9px] uppercase tracking-[0.12em] text-sidebar-foreground/30">
          Humisense Brain · 0.3.0
        </p>
      </div>
    </>
  );
}

export function Sidebar({ mobileOpen, onClose }: { mobileOpen: boolean; onClose: () => void }) {
  return (
    <>
      <aside className="sidebar-grid sticky top-0 hidden h-screen flex-col border-r border-sidebar-border bg-sidebar px-4 py-5 md:flex">
        <SidebarContent />
      </aside>

      {mobileOpen ? (
        <div className="fixed inset-0 z-[60] md:hidden">
          <div className="absolute inset-0 bg-foreground/45 backdrop-blur-[2px]" onClick={onClose} aria-hidden="true" />
          <aside className="sidebar-grid relative flex h-full w-[18rem] max-w-[86vw] flex-col border-r border-sidebar-border bg-sidebar px-4 py-5 shadow-2xl">
            <SidebarContent onNavigate={onClose} />
          </aside>
        </div>
      ) : null}
    </>
  );
}
