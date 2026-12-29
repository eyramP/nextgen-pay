"use client";

import { useRouter } from "next/navigation";
import { useRef, useState, type ReactNode } from "react";
import { flushSync } from "react-dom";

import { Button } from "@/components/ui/button";
import { ApiError, getSignedIn } from "@/lib/api";
import { cedis } from "@/lib/money";
import type { NextPayout, PayoutPage } from "@/lib/payouts";
import { weekdayAndDate } from "@/lib/time";
import { usePolling } from "@/lib/use-polling";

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
  path,
  hasAccount,
  first,
  firstNext,
  children,
}: {
  path: string;
  hasAccount: boolean;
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
  const rows = useRef<HTMLUListElement>(null);

  function failed(e: unknown, message: string) {
    if (e instanceof ApiError && (e.status === 403 || e.status === 404)) {
      // No longer in this team, so ask again which shops to show
      router.refresh();
    }
    setError(message);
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
      failed(e, "We can't check your payouts right now. Still trying…");
    }
  }

  usePolling(check, CHECK_EVERY_MS);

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
      failed(e, "We couldn't load more payouts.");
    } finally {
      setLoadingMore(false);
    }
  }

  return (
    <>
      <Upcoming payout={upcoming} hasAccount={hasAccount} />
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
              <PayoutRow key={payout.id} payout={payout} path={path} />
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
  payout: { day, amount, smallest },
  hasAccount,
}: {
  payout: NextPayout;
  hasAccount: boolean;
}) {
  const enough = amount >= smallest;
  return (
    <div className="rounded-lg bg-card p-5 text-card-foreground">
      <h3 className="font-medium">
        {hasAccount && enough ? "Next payout" : "Waiting to be paid out"}
      </h3>
      <p className="text-5xl font-extrabold tracking-tight wrap-anywhere">
        {cedis(amount)}
      </p>
      <p>
        {!hasAccount
          ? "It goes out on the first working day after a payout account is added."
          : enough
            ? `${weekdayAndDate(day)} at 7:00 am, with anything else you're paid before midnight the day before.`
            : amount === 0
              ? "Nothing yet. What customers pay you today goes out on the next working day."
              : `Payouts start at ${cedis(smallest)}. Less than that waits and is added to the next one.`}
      </p>
    </div>
  );
}
