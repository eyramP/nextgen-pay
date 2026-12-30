"use client";

import { cn } from "cn";
import { ChevronDown } from "lucide-react";
import { useState, type ReactNode } from "react";

/** Money in a list. Pressing it opens the details. */
export function Row({
  title,
  about,
  amount,
  counts,
  status,
  failed,
  className,
  children,
  whenOpen,
  startOpen = false,
}: {
  title: ReactNode;
  about: ReactNode;
  amount: string;
  /** Whether the money has moved */
  counts: boolean;
  status: string;
  failed: boolean;
  className?: string;
  children: ReactNode;
  /** Details that load by themselves, so only while they are looked at */
  whenOpen?: ReactNode;
  startOpen?: boolean;
}) {
  const [open, setOpen] = useState(startOpen);
  return (
    <li className={className}>
      <details
        open={startOpen}
        onToggle={(event) => setOpen(event.currentTarget.open)}
      >
        <summary className="flex cursor-pointer list-none items-center justify-between gap-4 px-2 py-3 outline-none focus-visible:ring-3 focus-visible:ring-ring/50 [&::-webkit-details-marker]:hidden">
          <span className="min-w-0">
            <span className="block font-medium wrap-anywhere">{title}</span>
            <span className="block text-sm text-muted-foreground">{about}</span>
          </span>
          <span className="flex shrink-0 items-center gap-2">
            <span className="text-right">
              <span
                className={cn(
                  "block font-bold",
                  !counts && "font-medium text-muted-foreground",
                )}
              >
                {amount}
              </span>
              <span
                className={cn(
                  "block text-sm",
                  failed ? "text-destructive" : "text-muted-foreground",
                )}
              >
                {status}
              </span>
            </span>
            <ChevronDown
              aria-hidden="true"
              className="size-5 text-muted-foreground in-[details[open]>summary]:rotate-180"
            />
          </span>
        </summary>
        {children}
        {open && whenOpen}
      </details>
    </li>
  );
}

export function DetailRows({
  rows,
  className,
}: {
  rows: [string, string][];
  className?: string;
}) {
  return (
    <dl
      className={cn(
        "mx-2 mb-4 grid gap-x-8 gap-y-3 rounded-lg bg-card p-4 text-sm text-card-foreground sm:grid-cols-2",
        className,
      )}
    >
      {rows.map(([name, value]) => (
        <div key={name}>
          <dt className="text-muted-foreground">{name}</dt>
          <dd className="font-medium wrap-anywhere">{value}</dd>
        </div>
      ))}
    </dl>
  );
}
