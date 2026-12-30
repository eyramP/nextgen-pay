"use client";

import { cn } from "cn";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useRef, useState, type ReactNode, type Ref } from "react";
import { flushSync } from "react-dom";

import { Button, buttonVariants } from "@/components/ui/button";
import { ApiError, getSignedIn, postSignedIn } from "@/lib/api";
import { cedis } from "@/lib/money";
import type { Hold, NextPayout, PayoutPage } from "@/lib/payouts";
import type { Shop } from "@/lib/refunds";
import { weekdayAndDate } from "@/lib/time";
import { usePolling } from "@/lib/use-polling";

import { Message } from "../message";
import { PayoutProblems } from "../payout-messages";
import { PayoutRow } from "./payout-row";

const CHECK_EVERY_MS = 5000;

/** The payouts by their id, so a newer answer replaces an older one */
function merged(shown: PayoutPage, latest: PayoutPage): PayoutPage {
  const known = new Set(latest.payouts.map(({ id }) => id));
  const older = shown.payouts.filter(({ id }) => !known.has(id));
  return {
    payouts: [...latest.payouts, ...older],
    next: older.length ? shown.next : latest.next,
  };
}

/** What goes out next and what went out before, kept up to date while it is open */
export function LivePayouts({
  shop,
  path,
  useAgainPath,
  first,
  firstNext,
  children,
}: {
  shop: Shop;
  path: string;
  /** Only for the owner */
  useAgainPath: string | null;
  first: PayoutPage;
  firstNext: NextPayout;
  /** The account, which goes between the two */
  children: ReactNode;
}) {
  const router = useRouter();
  const [upcoming, setUpcoming] = useState(firstNext);
  const [list, setList] = useState(first);
  const [error, setError] = useState("");
  const [loadingMore, setLoadingMore] = useState(false);
  const [starting, setStarting] = useState(false);
  const [startError, setStartError] = useState("");
  const heading = useRef<HTMLHeadingElement>(null);
  const rows = useRef<HTMLUListElement>(null);

  /** No longer in this team, so ask again which shops to show */
  function refreshIfGone(e: unknown) {
    if (e instanceof ApiError && (e.status === 403 || e.status === 404)) {
      router.refresh();
    }
  }

  async function check() {
    try {
      const [next, latest] = await Promise.all([
        getSignedIn<NextPayout>(`${path}/next`),
        getSignedIn<PayoutPage>(path),
      ]);
      setUpcoming(next);
      setList((shown) => merged(shown, latest));
      setError("");
    } catch (e) {
      refreshIfGone(e);
      setError("We can't check your payouts right now. Still trying…");
    }
  }

  usePolling(check, CHECK_EVERY_MS);

  async function useAgain() {
    setStarting(true);
    setStartError("");
    try {
      await postSignedIn(useAgainPath!);
      flushSync(() =>
        setUpcoming((payout) => ({ ...payout, account: "ready" })),
      );
      // The button is gone now, and this says when the money goes out
      heading.current?.focus();
    } catch (e) {
      refreshIfGone(e);
      setStartError("That didn't work. Please try again.");
    } finally {
      setStarting(false);
    }
  }

  async function loadMore() {
    setLoadingMore(true);
    try {
      const more = await getSignedIn<PayoutPage>(`${path}?before=${list.next}`);
      const shown = rows.current?.children.length ?? 0;
      flushSync(() =>
        setList((list) => ({
          payouts: [...list.payouts, ...more.payouts],
          next: more.next,
        })),
      );
      // The button may be gone now, so go on from the first new payout
      rows.current?.children[shown]
        ?.querySelector("summary")
        ?.focus({ preventScroll: true });
      setError("");
    } catch (e) {
      refreshIfGone(e);
      setError("We couldn't load more payouts.");
    } finally {
      setLoadingMore(false);
    }
  }

  return (
    <>
      {upcoming.paused && (
        <Message
          title="Your payouts are paused"
          text="The money stays in your balance until the shop can continue. What was already on its way still arrives."
        >
          <Link
            href="/dashboard"
            className={cn(buttonVariants({ variant: "outline" }), "h-11 px-4")}
          >
            Read more on Home
          </Link>
        </Message>
      )}
      <PayoutProblems payout={upcoming} isOwner={useAgainPath !== null}>
        {useAgainPath && (
          <div>
            <Button
              className="h-11 px-4"
              disabled={starting}
              onClick={useAgain}
            >
              {starting ? "One moment…" : "It's solved, use it again"}
            </Button>
            {startError && (
              <p role="alert" className="mt-2 text-destructive">
                {startError}
              </p>
            )}
          </div>
        )}
      </PayoutProblems>
      <Upcoming payout={upcoming} heading={heading} />
      {upcoming.hold.amount > 0 && <Held hold={upcoming.hold} />}
      {children}
      {error && (
        <div role="alert" className="flex flex-wrap items-center gap-3">
          <p className="text-destructive">{error}</p>
          <Button variant="outline" className="h-11 px-4" onClick={check}>
            Try again
          </Button>
        </div>
      )}
      <div>
        <h3 className="mb-2 text-xl font-bold">Past payouts</h3>
        {list.payouts.length ? (
          <ul ref={rows} className="divide-y border-y">
            {list.payouts.map((payout) => (
              <PayoutRow
                key={payout.id}
                payout={payout}
                path={path}
                shop={shop}
              />
            ))}
          </ul>
        ) : (
          <p className="text-muted-foreground">
            None yet. They appear here by themselves.
          </p>
        )}
        {list.next && (
          <Button
            variant="outline"
            className="mt-3 h-11 px-4"
            disabled={loadingMore}
            onClick={loadMore}
          >
            {loadingMore ? "Loading…" : "Show more"}
          </Button>
        )}
      </div>
    </>
  );
}

function Upcoming({
  payout: { day, amount, smallest, account, paused },
  heading,
}: {
  payout: NextPayout;
  heading: Ref<HTMLHeadingElement>;
}) {
  const enough = amount >= smallest;
  return (
    <div className="rounded-lg bg-card p-5 text-card-foreground">
      <h3 ref={heading} tabIndex={-1} className="font-medium outline-none">
        {account === "ready" && enough && !paused
          ? "Next payout"
          : "Waiting to be paid out"}
      </h3>
      <p className="text-5xl font-extrabold tracking-tight wrap-anywhere">
        {cedis(amount)}
      </p>
      <p>
        {paused
          ? "It goes out with the first payout after the shop can continue."
          : account === "none"
            ? "It goes out on the first working day after a payout account is added."
            : account === "stopped"
              ? "It goes out in the first payout after the account works again or is changed."
              : enough
                ? `${weekdayAndDate(day)} at 7:00 am, with anything else you're paid before midnight the day before.`
                : amount === 0
                  ? "Nothing yet. What customers pay you today goes out on the next working day."
                  : `Payouts start at ${cedis(smallest)}. Less than that waits and is added to the next one.`}
      </p>
    </div>
  );
}

function Held({
  hold: { amount, releases, percent, days, new_shop_days },
}: {
  hold: Hold;
}) {
  return (
    <div className="flex flex-col gap-3">
      <div>
        <h3 className="text-xl font-bold">{cedis(amount)} is held for now</h3>
        <p>
          In a new shop&apos;s first {new_shop_days} days, or until we approve
          it as a registered business, we hold {percent}% of each payment for{" "}
          {days} days. That&apos;s in case a customer wants their money back.
          It&apos;s still yours.
        </p>
      </div>
      <dl className="divide-y border-y">
        {releases.map(({ day, amount }) => (
          <div key={day} className="flex justify-between gap-4 px-2 py-2">
            <dt>Goes out from {weekdayAndDate(day)}</dt>
            <dd className="shrink-0 font-medium">{cedis(amount)}</dd>
          </div>
        ))}
      </dl>
    </div>
  );
}
