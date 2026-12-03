import { Boxes, LayoutDashboard, Moon, Sun } from "lucide-react";
import { NavLink, useLocation } from "react-router-dom";

import { Brand } from "@/components/layout/sidebar";
import { Button } from "@/components/ui/button";
import { useTheme } from "@/providers/theme-provider";
import { cn } from "@/lib/utils";

const TITLES: Record<string, string> = {
  "/": "System overview",
  "/modules": "Platform modules",
};

export function Topbar() {
  const { pathname } = useLocation();
  const { theme, toggleTheme } = useTheme();

  return (
    <header className="sticky top-0 z-10 border-b bg-background/80 backdrop-blur supports-[backdrop-filter]:bg-background/60">
      <div className="flex h-14 items-center justify-between gap-4 px-4 sm:px-6 lg:px-8">
        <div className="flex items-center gap-3">
          <div className="md:hidden">
            <Brand />
          </div>
          <h1 className="hidden text-sm font-semibold tracking-tight md:block">
            {TITLES[pathname] ?? "Humisense Brain"}
          </h1>
        </div>

        <div className="flex items-center gap-2">
          <span className="hidden text-xs text-muted-foreground sm:inline">API v1</span>
          <Button
            variant="ghost"
            size="icon"
            onClick={toggleTheme}
            aria-label={theme === "dark" ? "Switch to light theme" : "Switch to dark theme"}
          >
            {theme === "dark" ? (
              <Sun className="size-4" aria-hidden="true" />
            ) : (
              <Moon className="size-4" aria-hidden="true" />
            )}
          </Button>
        </div>
      </div>

      <nav
        className="flex gap-1 border-t px-2 py-2 md:hidden"
        aria-label="Primary mobile navigation"
      >
        {[
          { to: "/", label: "Overview", icon: LayoutDashboard, end: true },
          { to: "/modules", label: "Modules", icon: Boxes, end: false },
        ].map((item) => (
          <NavLink
            key={item.to}
            to={item.to}
            end={item.end}
            className={({ isActive }) =>
              cn(
                "flex flex-1 items-center justify-center gap-2 rounded-md px-3 py-1.5 text-sm font-medium",
                isActive
                  ? "bg-secondary text-secondary-foreground"
                  : "text-muted-foreground",
              )
            }
          >
            <item.icon className="size-4" aria-hidden="true" />
            {item.label}
          </NavLink>
        ))}
      </nav>
    </header>
  );
}
