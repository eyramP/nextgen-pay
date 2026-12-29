"use client";

import { useRouter } from "next/navigation";
import { useRef, useState, type ReactNode } from "react";

import { Button, buttonVariants } from "@/components/ui/button";
import { ApiError, getSignedIn } from "@/lib/api";
import { chime } from "@/lib/chime";
import { cedis } from "@/lib/money";
import { homePath, PERIODS, type Home, type Period } from "@/lib/payments";
import type { Me } from "@/lib/session";
import { usePolling } from "@/lib/use-polling";

import { PaymentRow } from "./payment-row";
import { SoundSwitch } from "./sound-switch";

const CHECK_EVERY_MS = 4000;

/** In a new tab, so this page stays open and the payment can arrive on it */
function PayPageLink({ code, children }: { code: string; children: ReactNode }) {
  return (
    <a
      href={`/pay/${code}`}
      target="_blank"
      className={buttonVariants({ className: "h-11 px-5" })}
    >
      {children}
      <span className="sr-only"> (opens in a new tab)</span>
    </a>
  );
}

export function LiveHome({
  merchant,
  first,
}: {
  merchant: Me["merchants"][number];
  first: Home;
}) {
  const router = useRouter();
  const [period, setPeriod] = useState<Period>(first.period);
  const [home, setHome] = useState(first);
  const [justPaid, setJustPaid] = useState<string[]>([]);
  const [news, setNews] = useState("");
  const [error, setError] = useState("");
  // What is on screen now, and which request is the latest
  const shown = useRef(first);
  const requests = useRef(0);

  async function load(period: Period) {
    const request = ++requests.current;
    try {
      const next = await getSignedIn<Home>(
        homePath(merchant.merchant_id, period),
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
    if (before.period !== next.period) return;
    const known = new Set(
      before.payments.filter((p) => p.status === "paid").map((p) => p.id),
    );
    const paid = next.payments
      .filter((p) => p.status === "paid" && !known.has(p.id))
      .map((p) => p.id);
    if (paid.length) setJustPaid(paid);
  }

  usePolling(() => load(period), CHECK_EVERY_MS);

  function choose(period: Period) {
    setPeriod(period);
    setError("");
    setJustPaid([]); // or old ones light up again when their list returns
    void load(period);
  }

  const isNew = !home.newest_paid && !home.payments.length;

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

      {isNew ? (
        <div className="flex flex-col items-start gap-4 rounded-lg bg-card p-5 text-card-foreground">
          <h2 className="text-xl font-bold">Get your first payment</h2>
          <ol className="list-decimal pl-5">
            <li>Open your payment page.</li>
            <li>Send its link to a customer. They don&apos;t need an account.</li>
            <li>Keep this page open. The payment appears here by itself.</li>
          </ol>
          <PayPageLink code={merchant.code}>Open your payment page</PayPageLink>
        </div>
      ) : (
        <>
          <div role="group" aria-label="Period" className="grid grid-cols-4 gap-2 sm:flex">
            {Object.entries(PERIODS).map(([value, name]) => (
              <Button
                key={value}
                variant={period === value ? "default" : "outline"}
                aria-pressed={period === value}
                className="h-auto min-h-11 px-2 text-sm whitespace-normal sm:px-4"
                onClick={() => choose(value as Period)}
              >
                {name}
              </Button>
            ))}
          </div>

          {home.period === period ? (
            <>
              <div className="flex flex-wrap items-end justify-between gap-4 rounded-lg bg-card p-5 text-card-foreground">
                <div>
                  <h2 className="font-medium">{PERIODS[period]}</h2>
                  <p className="text-5xl font-extrabold tracking-tight wrap-anywhere">
                    {cedis(home.total)}
                  </p>
                  <p className="text-muted-foreground">
                    {home.count === 1 ? "1 payment" : `${home.count} payments`}
                  </p>
                </div>
                <PayPageLink code={merchant.code}>Take a payment</PayPageLink>
              </div>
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
                    No payments in this period.
                  </p>
                )}
              </div>
            </>
          ) : (
            !error && <p role="status">Loading your payments…</p>
          )}
        </>
      )}

      {error && (
        <div role="alert" className="flex flex-wrap items-center gap-3">
          <p className="text-destructive">{error}</p>
          <Button variant="outline" className="h-11 px-4" onClick={() => load(period)}>
            Try again
          </Button>
        </div>
      )}
    </section>
  );
}
