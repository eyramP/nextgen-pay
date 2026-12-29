"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useRef, useState } from "react";
import { flushSync } from "react-dom";

import { Button, buttonVariants } from "@/components/ui/button";
import { ApiError, getSignedIn } from "@/lib/api";
import { chime } from "@/lib/chime";
import { cedis } from "@/lib/money";
import {
  homePath,
  PERIODS,
  viewName,
  viewOf,
  type Home,
  type View,
} from "@/lib/payments";
import type { Me } from "@/lib/session";
import { usePolling } from "@/lib/use-polling";

import { PaymentRow } from "./payment-row";
import { SalesCalendar } from "./sales-calendar";
import { SoundSwitch } from "./sound-switch";

const CHECK_EVERY_MS = 4000;

function GetPaidLink({ children }: { children: string }) {
  return (
    <Link
      href="/dashboard/get-paid"
      className={buttonVariants({ className: "h-11 px-5" })}
    >
      {children}
    </Link>
  );
}

export function LiveHome({
  merchant,
  canTakePayments,
  first,
}: {
  merchant: Me["merchants"][number];
  canTakePayments: boolean;
  first: Home;
}) {
  const router = useRouter();
  const [view, setView] = useState(viewOf(first));
  const [home, setHome] = useState(first);
  const [justPaid, setJustPaid] = useState<string[]>([]);
  const [news, setNews] = useState("");
  const [error, setError] = useState("");
  // What is on screen now, and which request is the latest
  const shown = useRef(first);
  const requests = useRef(0);
  const heading = useRef<HTMLHeadingElement>(null);

  async function load(view: View) {
    const request = ++requests.current;
    try {
      const next = await getSignedIn<Home>(
        homePath(merchant.merchant_id, view),
      );
      if (request !== requests.current) return;
      announce(shown.current, next);
      shown.current = next;
      setHome(next);
      setError("");
    } catch (e) {
      if (request !== requests.current) return;
      if (e instanceof ApiError && (e.status === 403 || e.status === 404)) {
        // No longer in this team, so ask again which shops to show
        router.refresh();
      }
      setError("We can't check your payments right now. Still trying…");
    }
  }

  function announce(before: Home, next: Home) {
    const newest = next.newest_paid;
    if (newest && newest.id !== before.newest_paid?.id) {
      setNews(`${cedis(newest.amount)} received from ${newest.customer_phone}`);
      chime();
    }
    if (viewOf(before) !== viewOf(next)) return;
    const known = new Set(
      before.payments.filter((p) => p.status === "paid").map((p) => p.id),
    );
    const paid = next.payments
      .filter((p) => p.status === "paid" && !known.has(p.id))
      .map((p) => p.id);
    if (paid.length) setJustPaid(paid);
  }

  usePolling(() => load(view), CHECK_EVERY_MS);

  function choose(view: View) {
    setView(view);
    setError("");
    setJustPaid([]); // or old ones light up again when their list returns
    void load(view);
  }

  function chooseDay(day: string) {
    flushSync(() => choose(day));
    // The total is above the calendar, often out of sight on a phone
    heading.current?.focus();
  }

  const loaded = viewOf(home) === view;
  const isNew = !home.newest_paid && !home.payments.length;

  const problem = error && (
    <div role="alert" className="flex flex-wrap items-center gap-3">
      <p className="text-destructive">{error}</p>
      <Button variant="outline" className="h-11 px-4" onClick={() => load(view)}>
        Try again
      </Button>
    </div>
  );

  return (
    <section className="flex flex-col gap-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-3xl font-extrabold tracking-tight wrap-anywhere">
            {merchant.business_name}
          </h1>
          <p className="text-muted-foreground capitalize">{merchant.role}</p>
        </div>
        <SoundSwitch />
      </div>
      <p role="status" className="sr-only">
        {news}
      </p>

      {isNew && problem}
      {isNew ? (
        <div className="flex flex-col items-start gap-4 rounded-lg bg-card p-5 text-card-foreground">
          {canTakePayments ? (
            <>
              <h2 className="text-xl font-bold">Get your first payment</h2>
              <ol className="list-decimal pl-5">
                <li>Show your code to a customer, or send them the link.</li>
                <li>They pay on their own phone, without an account.</li>
                <li>Come back here. The payment appears by itself.</li>
              </ol>
              <GetPaidLink>Show your code</GetPaidLink>
            </>
          ) : (
            <>
              <h2 className="text-xl font-bold">No payments yet</h2>
              <p>The first one appears here by itself.</p>
            </>
          )}
        </div>
      ) : (
        <>
          <div role="group" aria-label="Period" className="grid grid-cols-4 gap-2 sm:flex">
            {Object.entries(PERIODS).map(([value, name]) => (
              <Button
                key={value}
                variant={view === value ? "default" : "outline"}
                aria-pressed={view === value}
                className="h-auto min-h-11 px-2 text-sm whitespace-normal sm:px-4"
                onClick={() => choose(value)}
              >
                {name}
              </Button>
            ))}
          </div>

          <div className="flex flex-wrap items-end justify-between gap-4 rounded-lg bg-card p-5 text-card-foreground">
            <div>
              <h2
                ref={heading}
                tabIndex={-1}
                className="scroll-mt-5 font-medium outline-none"
              >
                {viewName(view)}
              </h2>
              {loaded ? (
                <>
                  <p className="text-5xl font-extrabold tracking-tight wrap-anywhere">
                    {cedis(home.total)}
                  </p>
                  <p className="text-muted-foreground">
                    {home.count === 1 ? "1 payment" : `${home.count} payments`}
                  </p>
                </>
              ) : (
                !error && <p role="status">Loading your payments…</p>
              )}
            </div>
            {canTakePayments && <GetPaidLink>Take a payment</GetPaidLink>}
          </div>

          {problem}
          {loaded && (
            <div>
              <h2 className="mb-2 text-xl font-bold">Latest payments</h2>
              {home.payments.length ? (
                <ul className="divide-y border-y">
                  {home.payments.map((payment) => (
                    <PaymentRow
                      key={payment.id}
                      payment={payment}
                      justPaid={justPaid.includes(payment.id)}
                    />
                  ))}
                </ul>
              ) : (
                <p className="text-muted-foreground">
                  No payments {home.day ? "on this day" : "in this period"}.
                </p>
              )}
            </div>
          )}
          {home.newest_paid && (
            <SalesCalendar home={home} chosen={view} onChoose={chooseDay} />
          )}
        </>
      )}
    </section>
  );
}
