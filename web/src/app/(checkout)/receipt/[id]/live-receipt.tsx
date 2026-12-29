"use client";

import Link from "next/link";
import { useEffect, useEffectEvent, useState } from "react";

import { PageTitle } from "@/components/auth-form";
import { Button, buttonVariants } from "@/components/ui/button";
import { ApiError, get, postFor } from "@/lib/api";
import { CHANNELS, paidFrom, type Receipt } from "@/lib/checkout";
import { cedis } from "@/lib/money";
import { onNews, type FirebaseKeys } from "@/lib/notifications";
import { dateAndTime } from "@/lib/time";
import { usePolling } from "@/lib/use-polling";

import { TellMe } from "./tell-me";

const CHECK_EVERY_MS = 2000;

const FAILED = {
  declined: "The payment was declined on your phone.",
  cancelled: "The payment was cancelled.",
  insufficient_funds: "There wasn't enough money in your wallet.",
  no_answer: "The payment wasn't approved in time.",
  not_sent: "The request didn't reach your network.",
};

const CARD_FAILED = {
  declined: "Your card was declined.",
  cancelled: "You cancelled the payment.",
  insufficient_funds: "There wasn't enough money on your card.",
  no_answer: "No card was chosen in time.",
  not_sent: "The payment didn't reach the card company.",
};

const TITLES = {
  paid: "Paid",
  failed: "Not paid",
  pending: "Waiting for your approval",
};

const refundedOf = ({ refunds }: Receipt) =>
  refunds.reduce((sum, { amount }) => sum + amount, 0);

function title(receipt: Receipt): string {
  if (receipt.simulated_card) return "Waiting for your card";
  const back = refundedOf(receipt);
  if (!back) return TITLES[receipt.status];
  return back === receipt.amount ? "Refunded" : "Partly refunded";
}

function explain(receipt: Receipt): string {
  if (receipt.status === "paid") {
    const back = refundedOf(receipt);
    if (back) {
      return `${receipt.shop.business_name} gave you ${back === receipt.amount ? "all your money" : cedis(back)} back.`;
    }
    return `${receipt.shop.business_name} has your payment.`;
  }
  const byCard = receipt.channel === "card";
  if (receipt.status === "failed") {
    return `${(byCard ? CARD_FAILED : FAILED)[receipt.failure_reason ?? "declined"]} You haven't been charged.`;
  }
  if (receipt.simulated_phone) return "Answer on the simulated phone below.";
  if (receipt.simulated_card) return "You haven't chosen a card yet.";
  if (byCard) {
    return "We're waiting for the card company. This page updates by itself.";
  }
  return `We asked ${CHANNELS[receipt.channel]} to charge ${receipt.customer_phone}. This page updates by itself.`;
}

export function LiveReceipt({
  first,
  keys,
}: {
  first: Receipt;
  /** Null without notifications */
  keys: FirebaseKeys | null;
}) {
  const [receipt, setReceipt] = useState(first);
  const [error, setError] = useState("");
  const [answering, setAnswering] = useState(false);
  const { id, status } = receipt;

  // An answer that was on its way can arrive late. A finished payment stays finished
  const update = (latest: Receipt) =>
    setReceipt((now) => (now.status === "pending" ? latest : now));

  usePolling(
    async () => {
      try {
        update(await get<Receipt>(`/receipts/${id}`));
        setError("");
      } catch {
        setError("We can't check your payment right now. Still trying…");
      }
    },
    CHECK_EVERY_MS,
    status === "pending",
  );

  // Like a refund, when this page is still open
  const refresh = useEffectEvent(async () => {
    try {
      const latest = await get<Receipt>(`/receipts/${id}`);
      if (latest.status !== "pending") setReceipt(latest);
    } catch {
      // The notification said it, and opening the receipt again shows it
    }
  });
  useEffect(() => onNews(() => void refresh()), []);

  async function answer(approve: boolean) {
    setAnswering(true);
    try {
      update(
        await postFor<Receipt>(`/receipts/${id}/simulated-phone`, { approve }),
      );
      setError("");
    } catch (e) {
      if (!(e instanceof ApiError)) throw e;
      setError(e.message);
    } finally {
      setAnswering(false);
    }
  }

  return (
    <>
      <div role="status">
        <PageTitle title={title(receipt)}>{explain(receipt)}</PageTitle>
      </div>

      {receipt.simulated_phone && (
        <section
          aria-labelledby="phone"
          className="flex flex-col gap-4 rounded-2xl border-4 border-foreground bg-background p-5"
        >
          <h2 id="phone" className="text-sm font-bold">
            Simulated phone · {receipt.customer_phone}
          </h2>
          <p className="text-lg wrap-anywhere">
            {CHANNELS[receipt.channel]}: pay {cedis(receipt.amount)} to{" "}
            {receipt.shop.business_name}?
          </p>
          <div className="grid grid-cols-2 gap-3">
            <Button
              variant="outline"
              className="h-12"
              disabled={answering}
              onClick={() => answer(false)}
            >
              Decline
            </Button>
            <Button
              className="h-12"
              disabled={answering}
              onClick={() => answer(true)}
            >
              Approve
            </Button>
          </div>
          <p className="text-sm text-muted-foreground">
            Never type your mobile money PIN on a web page.
          </p>
        </section>
      )}

      {receipt.simulated_card && (
        <Link
          href={`/card/${id}`}
          className={buttonVariants({ className: "h-11" })}
        >
          Choose a card
        </Link>
      )}

      {/* A check that fails late says nothing about a finished payment */}
      {error && status === "pending" && (
        <p role="alert" className="text-sm text-destructive">
          {error}
        </p>
      )}

      <Details receipt={receipt} />

      {keys && receipt.can_change && (
        <TellMe payment={id} keys={keys} paid={status === "paid"} />
      )}

      {status === "failed" && (
        <Link
          href={
            receipt.request
              ? `/request/${receipt.request}`
              : `/pay/${receipt.shop.code}`
          }
          className={buttonVariants({ className: "h-11" })}
        >
          Try again
        </Link>
      )}
      {status === "paid" && (
        <Button
          variant="outline"
          className="h-11 print:hidden"
          onClick={() => window.print()}
        >
          Save or print receipt
        </Button>
      )}
    </>
  );
}

function Details({ receipt }: { receipt: Receipt }) {
  const rows = [
    ["Shop", receipt.shop.business_name],
    ["For", receipt.description],
    [
      "With",
      receipt.customer_phone
        ? `${CHANNELS[receipt.channel]}, ${receipt.customer_phone}`
        : paidFrom(receipt),
    ],
    ["Date", dateAndTime(receipt.completed_at ?? receipt.created_at)],
    ...receipt.refunds.map(({ amount, completed_at }) => [
      "Refunded",
      `${cedis(amount)}, ${dateAndTime(completed_at)}`,
    ]),
    ["Reference", receipt.id],
  ].filter(([, value]) => value);
  return (
    <div className="flex flex-col gap-3 rounded-lg bg-card p-5 text-card-foreground">
      <p className="text-4xl font-extrabold tracking-tight wrap-anywhere">
        {cedis(receipt.amount)}
      </p>
      <dl className="flex flex-col gap-2 text-sm">
        {rows.map(([name, value], i) => (
          <div key={i}>
            <dt className="text-muted-foreground">{name}</dt>
            <dd className="font-medium wrap-anywhere">{value}</dd>
          </div>
        ))}
      </dl>
    </div>
  );
}
