"use client";

import { Popover } from "@base-ui/react/popover";
import { cn } from "cn";
import { Bell as BellIcon } from "lucide-react";
import Link from "next/link";
import { useRef, useState } from "react";

import { Button } from "@/components/ui/button";
import {
  countText,
  getNews,
  seeNews,
  type News,
  type NewsLine,
} from "@/lib/news";
import { shortDateAndTime } from "@/lib/time";
import { usePolling } from "@/lib/use-polling";

const CHECK_EVERY_MS = 10_000;
const NOTHING: ReadonlySet<string> = new Set();

/** What happened in someone's shops. Opening it clears the number */
export function Bell({ first }: { first: News | null }) {
  const [news, setNews] = useState(first);
  const [failed, setFailed] = useState(!first);
  const [open, setOpen] = useState(false);
  // Those that were new when they were shown, for as long as the list is open
  const [fresh, setFresh] = useState(NOTHING);
  // Read after a reply arrives, when the list may have been closed
  const isOpen = useRef(false);
  const saving = useRef(false);
  const timesSeen = useRef(0);

  /** Nothing moves while someone reads: what is new goes on top of what was there */
  function show(latest: News) {
    const reading = isOpen.current;
    setNews((before) => {
      if (!reading || !before) return latest;
      const there = new Set(before.news.map(({ id }) => id));
      const added = latest.news.filter(
        ({ id, new: is }) => is && !there.has(id),
      );
      return { ...latest, news: [...added, ...before.news] };
    });
  }

  async function check() {
    if (saving.current) return;
    const seen = timesSeen.current;
    try {
      const latest = await getNews();
      // Seen while it was on its way, so this can still have the old number
      if (seen !== timesSeen.current) return;
      show(latest);
      setFailed(false);
      if (isOpen.current) await see(latest);
    } catch {
      setFailed(true);
    }
  }

  async function see(latest: News) {
    const { up_to } = latest;
    if (!latest.new || !up_to || saving.current) return;
    const shown = latest.news.filter((line) => line.new).map(({ id }) => id);
    setFresh((before) => new Set([...before, ...shown]));
    // At once, also when the list is closed before the reply
    show({ ...latest, new: 0 });
    saving.current = true;
    timesSeen.current++;
    try {
      show(await seeNews(up_to));
    } catch {
      // The next check brings the number back, or tries again while it is open
    } finally {
      saving.current = false;
    }
  }

  usePolling(check, CHECK_EVERY_MS);

  function change(open: boolean) {
    isOpen.current = open;
    setOpen(open);
    if (!open) {
      void check(); // puts everything in its own place again
      return;
    }
    setFresh(NOTHING);
    if (news) void see(news);
    else void check();
  }

  const count = open ? 0 : (news?.new ?? 0);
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
          <Popover.Popup className="flex max-h-(--available-height) w-[min(24rem,calc(100vw-1.5rem))] flex-col overflow-y-auto rounded-lg border bg-popover text-popover-foreground shadow-lg outline-none">
            <Popover.Title className="px-4 pt-4 pb-2 text-xl font-bold">
              Notifications
            </Popover.Title>
            {failed && <Problem again={check} />}
            {news && !news.news.length && (
              <p className="px-4 pt-1 pb-5">
                Nothing yet. When something happens in your business, it shows
                here.
              </p>
            )}
            {!!news?.news.length && (
              <ul className="divide-y pb-1">
                {news.news.map((line) => (
                  <Line
                    key={line.id}
                    line={line}
                    fresh={fresh.has(line.id)}
                    close={() => change(false)}
                  />
                ))}
              </ul>
            )}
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

function Line({
  line,
  fresh,
  close,
}: {
  line: NewsLine;
  fresh: boolean;
  close: () => void;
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
