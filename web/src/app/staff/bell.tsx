"use client";

import { useRef, useState, useSyncExternalStore } from "react";

import { BellPopover } from "@/components/bell-popover";
import { NewsMessage } from "@/components/news-message";
import { getSignedIn } from "@/lib/api";
import type { BellLine } from "@/lib/news";
import { TO_DO_PAGE } from "@/lib/staff";
import {
  BELL_PATH,
  forget,
  see,
  seenHere,
  type StaffBell,
} from "@/lib/staff-bell";
import { usePolling } from "@/lib/use-polling";

const CHECK_EVERY_MS = 15_000;
const MOST_LINES = 10;

const idsOf = (lines: BellLine[]) => lines.map(({ id }) => id);
const isNew = (line: BellLine) => line.new && !seenHere.now().has(line.id);

/** What waits for this person. Opening it, or the To do page, clears the number */
export function Bell({ first }: { first: BellLine[] | null }) {
  const [waiting, setWaiting] = useState(first);
  const [open, setOpen] = useState(false);
  // While it is open, when nothing may move under someone's finger
  const [shown, setShown] = useState<BellLine[] | null>(null);
  const [fresh, setFresh] = useState<ReadonlySet<string>>(new Set());
  const [failed, setFailed] = useState(!first);
  const [arrived, setArrived] = useState<BellLine[]>([]);
  // Read after a reply arrives
  const isOpen = useRef(false);
  const known = useRef(first);
  const seen = useSyncExternalStore(
    seenHere.subscribe,
    seenHere.now,
    seenHere.onServer,
  );

  async function check() {
    let latest: BellLine[];
    try {
      latest = (await getSignedIn<StaffBell>(BELL_PATH)).news;
    } catch {
      setFailed(true);
      return;
    }
    setFailed(false);
    // A message would pass by unseen behind it, so tell it at the next check
    if (document.querySelector("dialog[open]")) return;
    const there = new Set(idsOf(latest));
    const before = known.current;
    known.current = latest;
    setWaiting(latest);
    if (before) {
      forget(idsOf(before).filter((id) => !there.has(id)));
      const was = new Set(idsOf(before));
      const came = latest.filter((line) => isNew(line) && !was.has(line.id));
      setArrived((all) => [...came, ...all.filter(({ id }) => there.has(id))]);
    }
    if (isOpen.current) show(latest);
  }

  function show(latest: BellLine[]) {
    const added = latest.filter(isNew);
    setFresh((before) => new Set([...before, ...idsOf(added)]));
    setShown((before) => {
      if (!before) {
        const old = latest.filter((line) => !added.includes(line));
        return [...added, ...old].slice(0, MOST_LINES);
      }
      const there = new Set(idsOf(before));
      return [...added.filter(({ id }) => !there.has(id)), ...before];
    });
    void see(idsOf(latest));
  }

  usePolling(check, CHECK_EVERY_MS);

  function change(open: boolean) {
    isOpen.current = open;
    setOpen(open);
    setArrived([]); // they are in the list
    setShown(null);
    if (!open) return;
    setFresh(new Set());
    if (waiting) show(waiting);
    else void check();
  }

  const count = open
    ? 0
    : (waiting ?? []).filter((line) => line.new && !seen.has(line.id)).length;
  return (
    <>
      <BellPopover
        count={count}
        open={open}
        change={change}
        lines={shown ?? undefined}
        fresh={fresh}
        empty="Nothing is waiting for you."
        failed={failed}
        again={check}
        all={{ href: TO_DO_PAGE, name: "Open To do" }}
      />
      <NewsMessage
        // Not once To do shows them
        arrived={arrived.filter(({ id }) => !seen.has(id))}
        all={TO_DO_PAGE}
        hidden={open}
        close={() => setArrived([])}
      />
    </>
  );
}
