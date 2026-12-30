"use client";

import { useEffect, useEffectEvent, useRef, useState } from "react";

import { Dialog } from "@/components/dialog";
import { SignOutButton } from "@/components/sign-out-button";
import { Button } from "@/components/ui/button";
import { ApiError, getSignedIn, postSignedIn } from "@/lib/api";

type TimeLeft = { seconds_left: number; can_stay: boolean };

const WARN_SECONDS = 120;
/** Asks the API a little before, as another tab may have been used meanwhile */
const CHECK_SECONDS = WARN_SECONDS + 5;
const CHECK_EVERY_MS = 10_000;
const TELL_EVERY_MS = 60_000;
/** What a person does, and never the page by itself */
const USE = ["pointerdown", "keydown", "wheel"] as const;

function leave() {
  const { pathname, search } = window.location;
  // A full page load, so nothing about shops stays on the screen or in memory
  window.location.replace(
    `/login?next=${encodeURIComponent(pathname + search)}`,
  );
}

const minutes = (seconds: number) =>
  `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;

/** Tells the API that someone is using the page, and warns before it signs them out */
export function StaySignedIn() {
  const [left, setLeft] = useState<number | null>(null);
  const [canStay, setCanStay] = useState(true);
  const [read, setRead] = useState(false);
  const [failed, setFailed] = useState(false);
  const endsAt = useRef(Infinity);
  const checkedAt = useRef(0);
  const toldAt = useRef(0);

  const secondsLeft = () =>
    Math.max(0, Math.ceil((endsAt.current - Date.now()) / 1000));

  async function ask(reply: Promise<TimeLeft>): Promise<boolean> {
    try {
      const { seconds_left, can_stay } = await reply;
      endsAt.current = Date.now() + seconds_left * 1000;
      setCanStay(can_stay);
      show();
      return true;
    } catch (e) {
      const signedOut =
        e instanceof ApiError && (e.status === 401 || e.status === 403);
      if (signedOut || secondsLeft() === 0) leave();
      return false;
    }
  }

  function check() {
    checkedAt.current = Date.now();
    void ask(getSignedIn<TimeLeft>("/staff/session"));
  }

  function tellUsed() {
    toldAt.current = Date.now();
    return ask(postSignedIn<TimeLeft>("/staff/session/used"));
  }

  function show() {
    const seconds = secondsLeft();
    setLeft(seconds <= WARN_SECONDS ? seconds : null);
  }

  const tick = useEffectEvent(() => {
    // Timers stop while a computer sleeps, so this looks at the clock. It also asks
    // again when the first question got no answer
    if (
      (endsAt.current === Infinity || secondsLeft() <= CHECK_SECONDS) &&
      Date.now() - checkedAt.current >= CHECK_EVERY_MS
    ) {
      check();
    }
    show();
  });
  const used = useEffectEvent(() => {
    // Once the warning shows, only its button counts
    if (left === null && Date.now() - toldAt.current >= TELL_EVERY_MS) {
      void tellUsed();
    }
  });
  const start = useEffectEvent(check);

  useEffect(() => {
    const first = setTimeout(() => start());
    const timer = setInterval(() => tick(), 1000);
    const heard = () => used();
    for (const name of USE) {
      window.addEventListener(name, heard, { capture: true, passive: true });
    }
    return () => {
      clearTimeout(first);
      clearInterval(timer);
      for (const name of USE) {
        window.removeEventListener(name, heard, { capture: true });
      }
    };
  }, []);

  async function stay() {
    setFailed(false);
    if (!(await tellUsed())) setFailed(true);
  }

  if (left === null || (!canStay && read)) return null;
  return canStay ? (
    <Dialog key="unused" title="Are you still there?" urgent onClose={stay}>
      <p>
        You haven&apos;t used this page for a while. You&apos;ll be signed out
        in <Countdown seconds={left} />.
      </p>
      {failed && (
        <p role="alert" className="text-destructive">
          We couldn&apos;t keep you signed in. Please try again.
        </p>
      )}
      <div className="flex flex-wrap gap-3">
        <Button className="h-11 px-4" onClick={stay}>
          Stay signed in
        </Button>
        <SignOutButton />
      </div>
    </Dialog>
  ) : (
    <Dialog
      key="too-long"
      title="Please sign in again soon"
      urgent
      onClose={() => setRead(true)}
    >
      <p>
        You&apos;ve been signed in for a long time, so you&apos;ll be signed out
        in <Countdown seconds={left} />. Finish what you&apos;re doing first.
      </p>
      <Button className="h-11 self-start px-4" onClick={() => setRead(true)}>
        OK
      </Button>
    </Dialog>
  );
}

function Countdown({ seconds }: { seconds: number }) {
  return (
    <span role="timer" className="font-bold tabular-nums">
      {minutes(seconds)}
    </span>
  );
}
