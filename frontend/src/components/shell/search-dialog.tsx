import { useQuery } from "@tanstack/react-query";
import { ArrowUpRight, Search } from "lucide-react";
import { useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";

import { Dialog } from "@/components/shell/dialog";
import { fetchWorkItems, mapWorkItem } from "@/lib/api/domain";
import { getAccessToken } from "@/lib/api/session";
import { NAV_ITEMS } from "@/lib/navigation";
import { cn } from "@/lib/utils";

export function SearchDialog({ open, onOpenChange }: { open: boolean; onOpenChange: (open: boolean) => void }) {
  const [query, setQuery] = useState("");
  const navigate = useNavigate();
  const token = getAccessToken();
  const normalized = query.trim().toLowerCase();
  const workItemsQuery = useQuery({
    queryKey: ["search-work-items", token],
    queryFn: fetchWorkItems,
    enabled: Boolean(token),
    retry: false,
  });

  const pages = useMemo(
    () =>
      NAV_ITEMS.filter(
        (item) =>
          !normalized ||
          item.label.toLowerCase().includes(normalized) ||
          item.description.toLowerCase().includes(normalized),
      ),
    [normalized],
  );
  const work = useMemo(
    () =>
      (workItemsQuery.data ?? [])
        .map(mapWorkItem)
        .filter(
          (item) =>
            !normalized ||
            item.title.toLowerCase().includes(normalized) ||
            item.code.toLowerCase().includes(normalized) ||
            item.category.toLowerCase().includes(normalized),
        )
        .slice(0, 5),
    [normalized, workItemsQuery.data],
  );

  const go = (href: string) => {
    onOpenChange(false);
    setQuery("");
    navigate(href);
  };

  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title="Search the workspace"
      description="Jump to a surface, or find a work item by title, code or category."
      size="lg"
    >
      <label className="relative flex h-11 items-center border bg-background">
        <span className="sr-only">Search the workspace</span>
        <Search className="pointer-events-none absolute left-3 size-4 text-muted-foreground" aria-hidden="true" />
        <input
          autoFocus
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          placeholder="Search pages and work items…"
          className="h-11 w-full bg-transparent pl-10 pr-4 text-sm outline-none placeholder:text-muted-foreground/70"
        />
        <span className="mr-3 hidden border px-1.5 py-0.5 font-mono text-[9px] text-muted-foreground sm:block">ESC</span>
      </label>

      <div className="mt-4 grid gap-5">
        <section>
          <p className="eyebrow text-muted-foreground">Surfaces</p>
          <div className="mt-2 grid gap-1 sm:grid-cols-2">
            {pages.map((item) => (
              <button
                key={item.to}
                type="button"
                onClick={() => go(item.to)}
                className="flex items-center gap-2.5 border border-transparent px-2 py-2 text-left transition-colors hover:border-border hover:bg-muted/50"
              >
                <item.icon className="size-4 text-muted-foreground" aria-hidden="true" />
                <span className="min-w-0 flex-1">
                  <span className="block text-sm font-medium">{item.label}</span>
                  <span className="block truncate text-xs text-muted-foreground">{item.description}</span>
                </span>
                <ArrowUpRight className="size-3 text-muted-foreground" aria-hidden="true" />
              </button>
            ))}
          </div>
          {pages.length === 0 ? <p className="mt-2 text-sm text-muted-foreground">No matching surfaces.</p> : null}
        </section>

        <section>
          <p className="eyebrow text-muted-foreground">Work items</p>
          <div className="mt-2 divide-y border">
            {work.map((item) => (
              <button
                key={item.id}
                type="button"
                onClick={() => go(`/inbox?item=${encodeURIComponent(`work_item:${item.id}`)}`)}
                className={cn("flex w-full items-center gap-3 px-3 py-2.5 text-left transition-colors hover:bg-muted/50")}
              >
                <span className="font-mono text-[10px] text-muted-foreground">{item.code}</span>
                <span className="min-w-0 flex-1 truncate text-sm">{item.title}</span>
                <span className="hidden font-mono text-[10px] uppercase tracking-wider text-muted-foreground sm:block">
                  {item.status.replaceAll("_", " ")}
                </span>
              </button>
            ))}
            {work.length === 0 ? (
              <p className="px-3 py-6 text-center text-sm text-muted-foreground">No matching work items.</p>
            ) : null}
          </div>
        </section>
      </div>
    </Dialog>
  );
}
