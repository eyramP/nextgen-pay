"use client";

import { cn } from "cn";
import { Bell } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useRef, useState } from "react";
import { flushSync } from "react-dom";

import { Button, buttonVariants } from "@/components/ui/button";
import { ApiError, getSignedIn } from "@/lib/api";
import { chime } from "@/lib/chime";
import { paidFrom } from "@/lib/checkout";
import { cedis } from "@/lib/money";
import {
  homePath,
  PERIODS,
  viewName,
  viewOf,
  type Home,
  type View,
} from "@/lib/payments";
import type { NextPayout } from "@/lib/payouts";
import type { Me } from "@/lib/session";
import { usePolling } from "@/lib/use-polling";

import { Choices } from "./choices";
import { FailedRefunds } from "./failed-refunds";
import { HomePayouts } from "./home-payouts";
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
  canManagePayouts,
  canGetNotifications,
  firstPayout,
  first,
}: {
  merchant: Me["merchants"][number];
  canTakePayments: boolean;
  canManagePayouts: boolean;
  canGetNotifications: boolean;
  /** Null for those who don't see payouts */
  firstPayout: NextPayout | null;
  first: Home;
}) {
  const router = useRouter();
  const [view, setView] = useState(viewOf(first));
  // The month in the calendar, once someone went to another one
  const [month, setMonth] = useState<string>();
  const [home, setHome] = useState(first);
  const [justPaid, setJustPaid] = useState<string[]>([]);
  const [news, setNews] = useState("");
  const [error, setError] = useState("");
  // What is on screen now, and which request is the latest
  const shown = useRef(first);
  const requests = useRef(0);
  const heading = useRef<HTMLHeadingElement>(null);

  async function load(view: View, month?: string) {
    const request = ++requests.current;
    try {
      const next = await getSignedIn<Home>(
        homePath(merchant.merchant_id, view, month),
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
      setNews(`${cedis(newest.amount)} received from ${paidFrom(newest)}`);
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

  usePolling(() => load(view, month), CHECK_EVERY_MS);

  function choose(view: View) {
    setView(view);
    setMonth(undefined);
    setError("");
    setJustPaid([]); // or old ones light up again when their list returns
    void load(view);
  }

  function chooseDay(day: string) {
    flushSync(() => choose(day));
    // The total is above the calendar, often out of sight on a phone
    heading.current?.focus();
  }

  function chooseMonth(month: string) {
    setMonth(month);
    setError("");
    void load(view, month);
  }

  const loaded = viewOf(home) === view;
  const monthLoaded = !month || home.month === month;
  const isNew = !home.newest_paid && !home.payments.length;

  const problem = error && (
    <div role="alert" className="flex flex-wrap items-center gap-3">
      <p className="text-destructive">{error}</p>
      <Button
        variant="outline"
        className="h-11 px-4"
        onClick={() => load(view, month)}
      >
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
        <div className="flex flex-wrap items-center gap-3">
          {canGetNotifications && (
            <Link
              href="/dashboard/notifications"
              className={cn(
                buttonVariants({ variant: "outline" }),
                "h-11 gap-2 px-4",
              )}
            >
              <Bell aria-hidden="true" />
              Notifications
            </Link>
          )}
          <SoundSwitch />
        </div>
      </div>
      <p role="status" className="sr-only">
        {news}
      </p>

      {firstPayout && home.newest_paid && (
        <HomePayouts
          merchantId={merchant.merchant_id}
          isOwner={canManagePayouts}
          first={firstPayout}
        />
      )}

      <FailedRefunds refunds={home.failed_refunds} />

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
          <Choices
            label="Period"
            options={PERIODS}
            chosen={view}
            onChoose={choose}
            className="grid grid-cols-3 sm:flex"
          />

          <div className="flex flex-wrap items-end justify-between gap-4 rounded-lg bg-card p-5 text-card-foreground">
            <div>
              <h2
                ref={heading}
                tabIndex={-1}
                className="scroll-mt-5 font-medium outline-none"
              >
                {viewName(view, home.today)}
              </h2>
              {loaded ? (
                <>
                  <p className="text-5xl font-extrabold tracking-tight wrap-anywhere">
                    {cedis(home.total)}
                  </p>
                  <p className="text-muted-foreground">
                    {home.count === 1 ? "1 payment" : `${home.count} payments`}
                  </p>
                  {home.refund_count > 0 && (
                    <p className="font-medium">
                      {cedis(home.refunded)} refunded in{" "}
                      {home.refund_count === 1
                        ? "1 refund"
                        : `${home.refund_count} refunds`}
                    </p>
                  )}
                </>
              ) : (
                !error && <p role="status">Loading your payments…</p>
              )}
            </div>
            {canTakePayments && <GetPaidLink>Take a payment</GetPaidLink>}
          </div>

          {monthLoaded && problem}
          {loaded && (
            <div>
              <h2 className="mb-2 text-xl font-bold">Latest payments</h2>
              {home.payments.length ? (
                <ul className="divide-y border-y">
                  {home.payments.map((payment) => (
                    <PaymentRow
                      key={payment.id}
                      payment={payment}
                      shop={merchant}
                      justPaid={justPaid.includes(payment.id)}
                    />
                  ))}
                </ul>
              ) : (
                <p className="text-muted-foreground">
                  No payments {home.day ? "on this day" : "in this period"}.
                </p>
              )}
              <Link
                href="/dashboard/payments"
                className="inline-flex min-h-11 items-center font-medium underline underline-offset-4"
              >
                See all payments
              </Link>
            </div>
          )}
          {home.newest_paid && (
            <SalesCalendar
              home={home}
              chosen={view}
              onChoose={chooseDay}
              month={month ?? home.month}
              onChooseMonth={chooseMonth}
            />
          )}
          {/* Next to the arrows that were pressed */}
          {!monthLoaded && problem}
        </>
      )}
    </section>
  );
}
