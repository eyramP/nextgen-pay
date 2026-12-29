"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { PageTitle } from "@/components/auth-form";
import { Button, buttonVariants } from "@/components/ui/button";
import { ApiError, get, postFor } from "@/lib/api";
import { NETWORKS, type Receipt } from "@/lib/checkout";
import { cedis } from "@/lib/money";

const CHECK_EVERY_MS = 2000;

const FAILED = {
  declined: "The payment was declined on your phone.",
  insufficient_funds: "There wasn't enough money in your wallet.",
  no_answer: "The payment wasn't approved in time.",
  not_sent: "The request didn't reach your network.",
};

const TITLES = {
  paid: "Paid",
  failed: "Not paid",
  pending: "Waiting for your approval",
};

function explain(receipt: Receipt): string {
  if (receipt.status === "paid") {
    return `${receipt.shop.business_name} has your payment.`;
  }
  if (receipt.status === "failed") {
    return `${FAILED[receipt.failure_reason ?? "declined"]} You haven't been charged.`;
  }
  if (receipt.simulated_phone) return "Answer on the simulated phone below.";
  return `We asked ${NETWORKS[receipt.channel]} to charge ${receipt.customer_phone}. This page updates by itself.`;
}

/** Ghana keeps UTC all year */
const time = new Intl.DateTimeFormat("en-GB", {
  dateStyle: "medium",
  timeStyle: "short",
  timeZone: "UTC",
});

export function LiveReceipt({ first }: { first: Receipt }) {
  const [receipt, setReceipt] = useState(first);
  const [error, setError] = useState("");
  const [answering, setAnswering] = useState(false);
  const { id, status } = receipt;

  // An answer that was on its way can arrive late. A finished payment stays finished
  const update = (latest: Receipt) =>
    setReceipt((now) => (now.status === "pending" ? latest : now));

  useEffect(() => {
    if (status !== "pending") return;
    let stopped = false;
    let timer: ReturnType<typeof setTimeout>;
    async function check() {
      try {
        const latest = await get<Receipt>(`/receipts/${id}`);
        if (stopped) return;
        update(latest);
        setError("");
      } catch {
        if (stopped) return;
        setError("We can't check your payment right now. Still trying…");
      }
      timer = setTimeout(check, CHECK_EVERY_MS);
    }
    timer = setTimeout(check, CHECK_EVERY_MS);
    return () => {
      stopped = true;
      clearTimeout(timer);
    };
  }, [id, status]);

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
        <PageTitle title={TITLES[status]}>{explain(receipt)}</PageTitle>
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
            {NETWORKS[receipt.channel]}: pay {cedis(receipt.amount)} to{" "}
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

      {error && (
        <p role="alert" className="text-sm text-destructive">
          {error}
        </p>
      )}

      <Details receipt={receipt} />

      {status === "failed" && (
        <Link
          href={`/pay/${receipt.shop.code}`}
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
    ["With", `${NETWORKS[receipt.channel]}, ${receipt.customer_phone}`],
    ["Date", time.format(new Date(receipt.completed_at ?? receipt.created_at))],
    ["Reference", receipt.id],
  ].filter(([, value]) => value);
  return (
    <div className="flex flex-col gap-3 rounded-lg bg-card p-5 text-card-foreground">
      <p className="text-4xl font-extrabold tracking-tight wrap-anywhere">
        {cedis(receipt.amount)}
      </p>
      <dl className="flex flex-col gap-2 text-sm">
        {rows.map(([name, value]) => (
          <div key={name}>
            <dt className="text-muted-foreground">{name}</dt>
            <dd className="font-medium wrap-anywhere">{value}</dd>
          </div>
        ))}
      </dl>
    </div>
  );
}
