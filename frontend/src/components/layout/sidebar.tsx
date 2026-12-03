import { Bot, Boxes, BrainCircuit, DatabaseZap, LayoutDashboard, Workflow } from "lucide-react";
import { NavLink } from "react-router-dom";

import { Badge } from "@/components/ui/badge";
import { cn } from "@/lib/utils";

const NAV_ITEMS = [
  { to: "/", label: "Overview", icon: LayoutDashboard, end: true },
  { to: "/modules", label: "Modules", icon: Boxes, end: false },
];

const PLANNED_ITEMS = [
  { label: "Agents", icon: Bot },
  { label: "Workflows", icon: Workflow },
  { label: "Memory", icon: DatabaseZap },
];

export function Brand() {
  return (
    <div className="flex items-center gap-3">
      <span className="flex size-9 items-center justify-center rounded-lg bg-primary text-primary-foreground shadow-sm">
        <BrainCircuit className="size-5" aria-hidden="true" />
      </span>
      <span className="leading-tight">
        <span className="block text-sm font-semibold tracking-tight">Humisense</span>
        <span className="block text-xs text-muted-foreground">Industrial AI OS</span>
      </span>
    </div>
  );
}

export function Sidebar() {
  return (
    <aside className="sticky top-0 hidden h-screen flex-col gap-6 border-r bg-sidebar px-4 py-5 md:flex">
      <Brand />

      <nav className="flex flex-col gap-1" aria-label="Primary">
        {NAV_ITEMS.map((item) => (
          <NavLink
            key={item.to}
            to={item.to}
            end={item.end}
            className={({ isActive }) =>
              cn(
                "flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium transition-colors",
                isActive
                  ? "bg-sidebar-accent text-sidebar-accent-foreground"
                  : "text-muted-foreground hover:bg-sidebar-accent/60 hover:text-sidebar-accent-foreground",
              )
            }
          >
            <item.icon className="size-4" aria-hidden="true" />
            {item.label}
          </NavLink>
        ))}
      </nav>

      <div className="flex flex-col gap-2">
        <p className="px-3 text-[11px] font-semibold uppercase tracking-widest text-muted-foreground">
          Coming next
        </p>
        {PLANNED_ITEMS.map((item) => (
          <div
            key={item.label}
            className="flex items-center gap-3 rounded-lg px-3 py-2 text-sm text-muted-foreground/70"
          >
            <item.icon className="size-4" aria-hidden="true" />
            <span className="flex-1">{item.label}</span>
            <Badge variant="outline" className="text-[10px]">
              Soon
            </Badge>
          </div>
        ))}
      </div>

      <div className="mt-auto rounded-lg border bg-background/60 p-3 text-xs text-muted-foreground">
        <p className="font-medium text-foreground">Modular monolith</p>
        <p className="mt-1">Frontend and API are deployed independently.</p>
        <p className="mt-2 font-mono text-[10px]">v0.1.0</p>
      </div>
    </aside>
  );
}
