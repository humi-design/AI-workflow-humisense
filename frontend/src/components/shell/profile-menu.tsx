import { ChevronDown, LogIn, Moon, Settings2, Sun } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";

import { useTheme } from "@/providers/theme-provider";
import { cn } from "@/lib/utils";

interface ProfileUser {
  name: string;
  role: string;
  initials: string;
  email: string;
}

export function ProfileMenu({ user }: { user: ProfileUser }) {
  const [open, setOpen] = useState(false);
  const rootRef = useRef<HTMLDivElement>(null);
  const { theme, toggleTheme } = useTheme();

  useEffect(() => {
    if (!open) return;
    const onPointerDown = (event: MouseEvent) => {
      if (!rootRef.current?.contains(event.target as Node)) setOpen(false);
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") setOpen(false);
    };
    document.addEventListener("mousedown", onPointerDown);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("mousedown", onPointerDown);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [open]);

  return (
    <div ref={rootRef} className="relative">
      <button
        type="button"
        onClick={() => setOpen((current) => !current)}
        className="flex h-9 items-center gap-2 border bg-card pl-1 pr-2 transition-colors hover:bg-muted/50"
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label={`Profile menu for ${user.name}`}
      >
        <span className="flex size-7 items-center justify-center bg-primary font-mono text-[10px] font-medium text-primary-foreground">
          {user.initials}
        </span>
        <span className="hidden max-w-28 truncate text-xs font-medium sm:block">{user.name}</span>
        <ChevronDown className="size-3 text-muted-foreground" aria-hidden="true" />
      </button>
      {open ? (
        <div className="panel-enter absolute right-0 top-[calc(100%+0.5rem)] z-50 w-64 border bg-popover p-1.5 shadow-xl" role="menu">
          <div className="border-b px-2.5 py-2.5">
            <p className="text-sm font-medium">{user.name}</p>
            <p className="text-xs text-muted-foreground">{user.role}</p>
            <p className="mt-1 truncate font-mono text-[10px] text-muted-foreground">{user.email}</p>
          </div>
          <Link
            to="/settings"
            onClick={() => setOpen(false)}
            className="mt-1 flex items-center gap-2 px-2.5 py-2 text-sm text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
            role="menuitem"
          >
            <Settings2 className="size-3.5" aria-hidden="true" />
            Workspace settings
          </Link>
          <button
            type="button"
            onClick={() => {
              toggleTheme();
              setOpen(false);
            }}
            className="flex w-full items-center gap-2 px-2.5 py-2 text-left text-sm text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
            role="menuitem"
          >
            {theme === "dark" ? <Sun className="size-3.5" aria-hidden="true" /> : <Moon className="size-3.5" aria-hidden="true" />}
            Switch to {theme === "dark" ? "light" : "dark"} theme
          </button>
          <div className="mt-1 border-t pt-1">
            <button
              type="button"
              disabled
              className={cn(
                "flex w-full cursor-not-allowed items-center gap-2 px-2.5 py-2 text-left text-sm text-muted-foreground/60",
              )}
              title="Authentication arrives in the next layer."
              role="menuitem"
            >
              <LogIn className="size-3.5" aria-hidden="true" />
              Sign in
              <span className="ml-auto font-mono text-[9px] uppercase tracking-wider">Next layer</span>
            </button>
          </div>
        </div>
      ) : null}
    </div>
  );
}
