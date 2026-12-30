"use client";

import { useState } from "react";

import { Button } from "@/components/ui/button";
import { ApiError, getSignedIn } from "@/lib/api";
import { cedis } from "@/lib/money";
import type { PaymentPage } from "@/lib/payments";
import { PAYOUT_STATUSES, WHY_FAILED, type Payout } from "@/lib/payouts";
import type { Shop } from "@/lib/refunds";
import { dateAndTime } from "@/lib/time";

import { PaymentRow } from "../payment-row";
import { DetailRows, Row } from "../row";

/** One payout in a list. Pressing it shows how it was made up, and its payments. */
export function PayoutRow({
  payout,
  path,
  shop,
}: {
  payout: Payout;
  path: string;
  shop: Shop;
}) {
  const { status, sales, fees, refunds, held_back, released, left_over } =
    payout;
  const rows = [
    [
      "Why it failed",
      status === "failed" &&
        `${WHY_FAILED[payout.failure_reason ?? "provider"]} The money is back in your balance.`,
    ],
    [
      "Why it waits",
      status === "waiting" &&
        "We check large payouts before we send them. The money is set aside for you, and goes to the account you use when we send it.",
    ],
    ["Customers paid", cedis(sales)],
    ["Our fees", cedis(-fees)],
    ["Refunds", refunds > 0 && cedis(-refunds)],
    ["Held back", held_back > 0 && cedis(-held_back)],
    ["Released from earlier", released > 0 && cedis(released)],
    ["Came back to your balance", left_over !== 0 && cedis(left_over)],
    ["Payout", cedis(payout.amount)],
    [
      payout.failure_reason === "refused"
        ? "Was meant for"
        : status === "waiting"
          ? "Your account when it started"
          : "Sent to",
      `${payout.institution_name}, ${payout.number}`,
    ],
    ["Started", dateAndTime(payout.created_at)],
    [
      status === "paid" ? "Paid out" : "Ended",
      payout.completed_at && dateAndTime(payout.completed_at),
    ],
    ["Reference", payout.id],
    ["Kind", payout.simulated && "Simulated. No real money moved."],
  ].filter((row): row is [string, string] => Boolean(row[1]));
  return (
    <Row
      title={dateAndTime(payout.created_at)}
      about={`${payout.institution_name}, ${payout.number}`}
      amount={cedis(payout.amount)}
      counts={status === "paid"}
      status={PAYOUT_STATUSES[status]}
      failed={status === "failed"}
    >
      <DetailRows rows={rows} />
      {sales > 0 && (
        <Payments path={`${path}/${payout.id}/payments`} shop={shop} />
      )}
    </Row>
  );
}

function Payments({ path, shop }: { path: string; shop: Shop }) {
  const [list, setList] = useState<PaymentPage>();
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  async function load() {
    setLoading(true);
    setError("");
    try {
      const more = await getSignedIn<PaymentPage>(
        list?.next ? `${path}?before=${list.next}` : path,
      );
      setList({
        payments: [...(list?.payments ?? []), ...more.payments],
        next: more.next,
      });
    } catch (e) {
      if (!(e instanceof ApiError)) throw e;
      setError("We couldn't load the payments.");
    } finally {
      setLoading(false);
    }
  }

  const more = !list || list.next;
  return (
    <div className="mb-4 px-2">
      {list && (
        <>
          <h4 className="font-bold">Payments in this payout</h4>
          <ul className="divide-y">
            {list.payments.map((payment) => (
              <PaymentRow key={payment.id} payment={payment} shop={shop} />
            ))}
          </ul>
        </>
      )}
      {error && (
        <p role="alert" className="mb-2 text-destructive">
          {error}
        </p>
      )}
      {more && (
        <Button
          variant="outline"
          className="mt-2 h-11 px-4"
          disabled={loading}
          onClick={load}
        >
          {loading
            ? "Loading…"
            : error
              ? "Try again"
              : list
                ? "Show more"
                : "Show its payments"}
        </Button>
      )}
    </div>
  );
}
