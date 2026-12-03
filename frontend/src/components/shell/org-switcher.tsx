import { Check, ChevronsUpDown, Factory } from "lucide-react";
import { useEffect, useRef, useState } from "react";

import { cn } from "@/lib/utils";

interface OrganizationOption {
  id: string;
  name: string;
  site: string;
  plan: string;
}

export function OrgSwitcher({
  organizations,
  value,
  onChange,
}: {
  organizations: OrganizationOption[];
  value: OrganizationOption;
  onChange: (organization: OrganizationOption) => void;
}) {
  const [open, setOpen] = useState(false);
  const rootRef = useRef<HTMLDivElement>(null);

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
    <div ref={rootRef} className="relative hidden lg:block">
      <button
        type="button"
        onClick={() => setOpen((current) => !current)}
        className="flex h-9 items-center gap-2 border bg-card px-2.5 text-left text-sm transition-colors hover:bg-muted/50"
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-label={`Organization: ${value.name}`}
      >
        <span className="flex size-6 items-center justify-center bg-foreground text-background">
          <Factory className="size-3.5" aria-hidden="true" />
        </span>
        <span className="max-w-36 truncate text-xs font-medium">{value.name}</span>
        <ChevronsUpDown className="size-3 text-muted-foreground" aria-hidden="true" />
      </button>
      {open ? (
        <div
          className="panel-enter absolute right-0 top-[calc(100%+0.5rem)] z-50 w-72 border bg-popover p-1.5 shadow-xl"
          role="listbox"
          aria-label="Switch organization"
        >
          <p className="px-2 py-1.5 font-mono text-[10px] uppercase tracking-[0.14em] text-muted-foreground">
            Organizations
          </p>
          {organizations.map((organization) => (
            <button
              key={organization.id}
              type="button"
              role="option"
              aria-selected={organization.id === value.id}
              onClick={() => {
                onChange(organization);
                setOpen(false);
              }}
              className={cn(
                "flex w-full items-start gap-2.5 px-2 py-2 text-left transition-colors hover:bg-muted",
                organization.id === value.id && "bg-muted/70",
              )}
            >
              <span className="mt-0.5 flex size-6 shrink-0 items-center justify-center border bg-background font-mono text-[10px]">
                {organization.name.slice(0, 2).toUpperCase()}
              </span>
              <span className="min-w-0 flex-1">
                <span className="block truncate text-sm font-medium">{organization.name}</span>
                <span className="block truncate text-xs text-muted-foreground">{organization.site}</span>
              </span>
              {organization.id === value.id ? (
                <Check className="mt-1 size-3.5 text-primary" aria-hidden="true" />
              ) : null}
            </button>
          ))}
          <div className="mt-1 border-t px-2 py-2 text-[11px] text-muted-foreground">
            Tenant scope is derived from your signed session.
          </div>
        </div>
      ) : null}
    </div>
  );
}
