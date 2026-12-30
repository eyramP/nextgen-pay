"use client";

import { cn } from "cn";
import { X } from "lucide-react";
import Link from "next/link";
import { useEffect, useEffectEvent, useRef, useState } from "react";

import { Button } from "@/components/ui/button";
import { inShort, type BellLine } from "@/lib/news";

const SHOWN_FOR_MS = 6000;
/** Room for a message at the top, with some space around it */
const TOP_PX = 150;

/** Says on the page what arrived while it was open. A problem stays until it is closed */
export function NewsMessage({
  arrived,
  all,
  hidden,
  close,
}: {
  arrived: BellLine[];
  /** The page that opens when it is more than one */
  all: string;
  /** They are in the open list already, so only screen readers hear it */
  hidden: boolean;
  close: () => void;
}) {
  const news = arrived.length ? inShort(arrived, all) : undefined;
  const about =
    news && [news.shop, news.simulated && "Simulated"].filter(Boolean);
  return (
    <>
      <div role="status" className="sr-only">
        {/* Another one with the same words is said again */}
        {news && (
          <p key={arrived[0].id}>
            {`${news.title}. ${news.text} ${about?.join(". ")}`}
          </p>
        )}
      </div>
      {news && !hidden && (
        <OnThePage
          latest={arrived[0].id}
          stays={arrived.some(({ problem }) => problem)}
          close={close}
        >
          <Link
            href={news.path}
            // As in the list
            prefetch={false}
            onClick={close}
            className="min-w-0 grow rounded-md px-3 py-2 outline-none focus-visible:ring-3 focus-visible:ring-ring/50"
          >
            <span className="block font-bold wrap-anywhere">{news.title}</span>
            {news.text && <span className="block text-sm">{news.text}</span>}
            {!!about?.length && (
              <span className="block text-sm text-muted-foreground wrap-anywhere">
                {about.join(" · ")}
              </span>
            )}
          </Link>
        </OnThePage>
      )}
    </>
  );
}

function OnThePage({
  latest,
  stays,
  close,
  children,
}: {
  latest: string;
  stays: boolean;
  close: () => void;
  children: React.ReactNode;
}) {
  const [held, setHeld] = useState(false);
  const atTop = useTypingBelow();
  const box = useRef<HTMLDivElement>(null);
  const cameFrom = useRef<Element>(null);

  const timeIsUp = useEffectEvent(close);
  useEffect(() => {
    if (stays || held) return;
    const timer = setTimeout(() => timeIsUp(), SHOWN_FOR_MS);
    return () => clearTimeout(timer);
  }, [latest, stays, held]);

  return (
    <div
      ref={box}
      className={cn(
        "fixed inset-x-3 z-20 flex items-start gap-1 rounded-lg border bg-popover p-2 text-popover-foreground shadow-lg motion-safe:animate-in motion-safe:fade-in sm:left-auto sm:w-96",
        atTop
          ? "top-3"
          : "bottom-[calc(4.25rem+env(safe-area-inset-bottom))] sm:bottom-5",
      )}
      // Someone is reading it. A touch leaves no mouse behind
      onPointerEnter={(e) => e.pointerType === "mouse" && setHeld(true)}
      onPointerLeave={() => setHeld(false)}
      onFocus={(e) => {
        if (!box.current?.contains(e.relatedTarget)) {
          cameFrom.current = e.relatedTarget;
        }
        setHeld(true);
      }}
      onBlur={() => setHeld(false)}
    >
      {children}
      <Button
        variant="ghost"
        className="size-11 shrink-0"
        aria-label="Close this message"
        onClick={() => {
          // Back to where the keyboard was, because this button goes away
          if (cameFrom.current instanceof HTMLElement) cameFrom.current.focus();
          close();
        }}
      >
        <X aria-hidden="true" className="size-5" />
      </Button>
    </div>
  );
}

/** Whether someone types so low on the page that a message would be in the way there. On
 * a phone the keyboard covers that part too. */
function useTypingBelow() {
  const [below, setBelow] = useState(false);
  useEffect(() => {
    function look() {
      const field = document.activeElement;
      setBelow(
        !!field?.matches("input:not([type=checkbox]), textarea, select") &&
          field.getBoundingClientRect().top > TOP_PX,
      );
    }
    look();
    // A field that loses the focus still has it during focusout
    const later = () => setTimeout(look);
    document.addEventListener("focusin", look);
    document.addEventListener("focusout", later);
    window.addEventListener("scroll", look, { passive: true });
    window.addEventListener("resize", look);
    return () => {
      document.removeEventListener("focusin", look);
      document.removeEventListener("focusout", later);
      window.removeEventListener("scroll", look);
      window.removeEventListener("resize", look);
    };
  }, []);
  return below;
}
