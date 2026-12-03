import { ChevronDown, Search, X } from "lucide-react";
import type { ReactNode } from "react";

import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

export function FilterBar({
  children,
  onReset,
  activeCount = 0,
  className,
}: {
  children: ReactNode;
  onReset?: () => void;
  activeCount?: number;
  className?: string;
}) {
  return (
    <div className={cn("flex flex-col gap-3 border-b pb-4 lg:flex-row lg:items-center lg:justify-between", className)}>
      <div className="flex flex-1 flex-wrap items-center gap-2">{children}</div>
      {onReset ? (
        <Button
          type="button"
          variant="ghost"
          size="sm"
          onClick={onReset}
          disabled={activeCount === 0}
          className="self-start text-muted-foreground"
        >
          <X aria-hidden="true" />
          Clear filters
          {activeCount > 0 ? (
            <span className="ml-1 rounded-sm bg-muted px-1.5 py-0.5 font-mono text-[10px]">{activeCount}</span>
          ) : null}
        </Button>
      ) : null}
    </div>
  );
}

export function SearchField({
  value,
  onChange,
  placeholder = "Search",
  label = "Search",
  className,
}: {
  value: string;
  onChange: (value: string) => void;
  placeholder?: string;
  label?: string;
  className?: string;
}) {
  return (
    <label className={cn("relative flex h-9 w-full min-w-[14rem] items-center sm:w-64", className)}>
      <span className="sr-only">{label}</span>
      <Search className="pointer-events-none absolute left-3 size-3.5 text-muted-foreground" aria-hidden="true" />
      <input
        value={value}
        onChange={(event) => onChange(event.target.value)}
        placeholder={placeholder}
        className="h-9 w-full border bg-card pl-9 pr-3 text-sm outline-none transition-colors placeholder:text-muted-foreground/70 focus:border-primary"
      />
      {value ? (
        <button
          type="button"
          onClick={() => onChange("")}
          className="absolute right-2.5 text-muted-foreground transition-colors hover:text-foreground"
          aria-label="Clear search"
        >
          <X className="size-3.5" aria-hidden="true" />
        </button>
      ) : null}
    </label>
  );
}

export function FilterSelect({
  value,
  onChange,
  options,
  label,
  className,
}: {
  value: string;
  onChange: (value: string) => void;
  options: Array<{ value: string; label: string }>;
  label: string;
  className?: string;
}) {
  return (
    <label className={cn("relative flex h-9 items-center", className)}>
      <span className="sr-only">{label}</span>
      <select
        value={value}
        onChange={(event) => onChange(event.target.value)}
        className="h-9 appearance-none border bg-card pl-3 pr-8 text-sm outline-none transition-colors focus:border-primary"
        aria-label={label}
      >
        {options.map((option) => (
          <option key={option.value} value={option.value}>
            {option.label}
          </option>
        ))}
      </select>
      <ChevronDown className="pointer-events-none absolute right-2.5 size-3.5 text-muted-foreground" aria-hidden="true" />
    </label>
  );
}
