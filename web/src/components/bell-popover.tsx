"use client";

import { Popover } from "@base-ui/react/popover";
import { cn } from "cn";
import { Bell as BellIcon } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { NewsRow } from "@/components/news-row";
import { Button, buttonVariants } from "@/components/ui/button";
import { countText, type BellLine } from "@/lib/news";

/** The bell with its number, and the list that opens below it */
export function BellPopover({
  count,
  open,
  change,
  lines,
  fresh,
  empty,
  failed,
  again,
  all,
}: {
  count: number;
  open: boolean;
  change: (open: boolean) => void;
  /** Undefined until they loaded */
  lines: BellLine[] | undefined;
  /** Those that were new when they were shown */
  fresh: ReadonlySet<string>;
  /** What it says without any */
  empty: string;
  failed: boolean;
  again: () => Promise<void>;
  /** The page with all of them */
  all: { href: string; name: string };
}) {
  return (
    <Popover.Root open={open} onOpenChange={change}>
      <Popover.Trigger
        render={<Button variant="ghost" className="relative size-11" />}
        aria-label={
          count ? `Notifications, ${countText(count)} new` : "Notifications"
        }
      >
        <BellIcon aria-hidden="true" className="size-6" />
        {count > 0 && (
          <span className="absolute top-0.5 left-1/2 min-w-5 rounded-full bg-primary px-1 text-center text-xs leading-5 text-primary-foreground ring-2 ring-background">
            {countText(count)}
          </span>
        )}
      </Popover.Trigger>
      <Popover.Portal>
        <Popover.Positioner
          align="end"
          sideOffset={8}
          collisionPadding={12}
          // Always below the bell. A long list scrolls
          collisionAvoidance={{ side: "none", fallbackAxisSide: "none" }}
          className="z-20"
        >
          <Popover.Popup className="flex max-h-(--available-height) w-[min(24rem,calc(100vw-1.5rem))] flex-col scroll-pb-12 overflow-y-auto rounded-lg border bg-popover text-popover-foreground shadow-lg outline-none">
            <Popover.Title className="px-4 pt-4 pb-2 text-xl font-bold">
              Notifications
            </Popover.Title>
            {failed && <Problem again={again} />}
            {lines && !lines.length && (
              <p className="px-4 pt-1 pb-5">{empty}</p>
            )}
            {!!lines?.length && (
              <ul className="divide-y pb-1">
                {lines.map((line) => (
                  <NewsRow
                    key={line.id}
                    line={line}
                    fresh={fresh.has(line.id)}
                    close={() => change(false)}
                  />
                ))}
              </ul>
            )}
            <Link
              href={all.href}
              onClick={() => change(false)}
              className={cn(
                buttonVariants({ variant: "ghost" }),
                "sticky bottom-0 h-12 shrink-0 rounded-none border-0 border-t border-border bg-popover font-bold focus-visible:ring-inset",
              )}
            >
              {all.name}
            </Link>
          </Popover.Popup>
        </Popover.Positioner>
      </Popover.Portal>
    </Popover.Root>
  );
}

function Problem({ again }: { again: () => Promise<void> }) {
  const [busy, setBusy] = useState(false);
  return (
    <div className="flex flex-col items-start gap-3 px-4 pt-1 pb-5">
      <p role="alert">We can&apos;t load your notifications right now.</p>
      <Button
        variant="outline"
        className="h-11 px-4"
        aria-disabled={busy}
        onClick={async () => {
          if (busy) return;
          setBusy(true);
          await again();
          setBusy(false);
        }}
      >
        {busy ? "One moment…" : "Try again"}
      </Button>
    </div>
  );
}
