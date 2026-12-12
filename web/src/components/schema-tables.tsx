"use client";

import { useState } from "react";
import { ChevronRight, Table2 } from "lucide-react";

import { cn } from "@/lib/utils";

/** Collapsible list of tables and their columns. */
export function SchemaTables({
  tables,
  defaultOpen = true,
  className,
}: {
  tables: Record<string, string[]>;
  defaultOpen?: boolean;
  className?: string;
}) {
  const names = Object.keys(tables).sort();
  const [open, setOpen] = useState<Record<string, boolean>>(() =>
    Object.fromEntries(names.map((n) => [n, defaultOpen])),
  );

  if (!names.length) {
    return <p className="text-muted-foreground text-sm">No tables found.</p>;
  }

  return (
    <ul className={cn("space-y-1", className)}>
      {names.map((name) => {
        const isOpen = open[name] ?? defaultOpen;
        const cols = tables[name] ?? [];
        return (
          <li key={name}>
            <button
              type="button"
              onClick={() => setOpen((s) => ({ ...s, [name]: !isOpen }))}
              className="hover:bg-accent flex w-full items-center gap-1.5 rounded-md px-1.5 py-1 text-left text-sm font-medium"
              aria-expanded={isOpen}
            >
              <ChevronRight className={cn("text-muted-foreground size-3.5 transition-transform", isOpen && "rotate-90")} />
              <Table2 className="text-primary size-3.5" />
              <span className="truncate font-mono">{name}</span>
              <span className="text-muted-foreground ml-auto text-xs font-normal">{cols.length}</span>
            </button>
            {isOpen && (
              <ul className="border-border mt-0.5 mb-1 ml-[18px] border-l pl-3">
                {cols.map((col) => (
                  <li key={col} className="text-muted-foreground truncate py-0.5 font-mono text-xs">
                    {col}
                  </li>
                ))}
              </ul>
            )}
          </li>
        );
      })}
    </ul>
  );
}
