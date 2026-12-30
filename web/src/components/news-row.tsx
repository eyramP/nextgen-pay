import { cn } from "cn";
import Link from "next/link";

import type { BellLine } from "@/lib/news";
import { shortDateAndTime } from "@/lib/time";

/** One notification, in the bell and in the full list */
export function NewsRow({
  line,
  fresh,
  close,
}: {
  line: BellLine;
  fresh: boolean;
  /** Closes the bell */
  close?: () => void;
}) {
  const about = [
    shortDateAndTime(line.created_at),
    line.shop,
    line.simulated && "Simulated",
  ].filter(Boolean);
  return (
    <li>
      <Link
        href={line.path}
        // Loading a shop early would count as opening it, for our staff
        prefetch={false}
        onClick={close}
        className={cn(
          "flex min-h-14 items-center gap-3 px-4 py-3 outline-none hover:bg-muted focus-visible:ring-3 focus-visible:ring-ring/50 focus-visible:ring-inset dark:hover:bg-teal-700",
          fresh && "bg-accent text-accent-foreground dark:bg-teal-700",
        )}
      >
        <span className="min-w-0 grow">
          <span className={cn("block", fresh ? "font-bold" : "font-medium")}>
            {line.title}
          </span>
          {line.text && <span className="block text-sm">{line.text}</span>}
          <span className="block text-sm text-muted-foreground wrap-anywhere">
            {about.join(" · ")}
          </span>
        </span>
        {fresh && <span className="shrink-0 text-sm font-bold">New</span>}
      </Link>
    </li>
  );
}
