"use client";

import { useEffect, useEffectEvent, useRef, useState } from "react";

import { AuthForm, Field } from "@/components/auth-form";
import { Button } from "@/components/ui/button";
import { ApiError, getSignedIn, postSignedIn } from "@/lib/api";
import { newKey, paidFrom } from "@/lib/checkout";
import { cedis, pesewas } from "@/lib/money";
import type { Payment } from "@/lib/payments";
import {
  canRefund,
  refundsPath,
  type Refund,
  type RefundList,
  type Shop,
} from "@/lib/refunds";
import { dateAndTime } from "@/lib/time";
import { usePolling } from "@/lib/use-polling";

import { DetailRows } from "./row";
import { StepTitle } from "./step-title";

const CHECK_EVERY_MS = 3000;

const STATUSES = {
  sending: "On its way",
  refunded: "Refunded",
  failed: "Failed",
};

const WHY_FAILED = {
  account: "The customer's wallet or card couldn't receive the money.",
  provider: "Something went wrong at the company that sends the money.",
  not_sent: "It didn't reach the company that sends the money.",
};

/** The refunds of a paid payment, and the steps to make one */
export function Refunds({ payment, shop }: { payment: Payment; shop: Shop }) {
  const path = refundsPath(shop, payment.id);
  const [list, setList] = useState<RefundList>();
  const [error, setError] = useState("");
  const [refunding, setRefunding] = useState(false);
  // The button that was pressed is gone after the last step, so the title takes the focus
  const [justMade, setJustMade] = useState(false);

  // Which request is the latest. Replies to older ones are out of date
  const requests = useRef(0);

  function load() {
    const request = ++requests.current;
    return getSignedIn<RefundList>(path).then(
      (latest) => {
        if (request !== requests.current) return;
        setList(latest);
        setError("");
      },
      () => {
        if (request !== requests.current) return;
        setError("We can't check the refunds of this payment right now.");
      },
    );
  }

  // Also when someone else made one, or one failed
  const latestLoad = useEffectEvent(load);
  useEffect(() => {
    void latestLoad();
  }, [payment.refunded]);
  usePolling(
    load,
    CHECK_EVERY_MS,
    !!list?.refunds.some(({ status }) => status === "sending"),
  );

  if (refunding && list) {
    return (
      <Steps
        payment={payment}
        path={path}
        most={list.refundable}
        onTry={load}
        onDone={(made) => {
          setRefunding(false);
          setJustMade(made);
        }}
      />
    );
  }

  const Title = justMade ? StepTitle : "h4";
  return (
    <div className="mb-4 flex flex-col gap-3 px-2">
      {!!list?.refunds.length && (
        <>
          <Title className="font-bold outline-none">Refunds</Title>
          <ul className="flex flex-col gap-3">
            {list.refunds.map((refund) => (
              <li key={refund.id}>
                <One refund={refund} />
              </li>
            ))}
          </ul>
        </>
      )}
      {error && (
        <div role="alert" className="flex flex-wrap items-center gap-3">
          <p className="text-destructive">{error}</p>
          <Button variant="outline" className="h-11 px-4" onClick={load}>
            Try again
          </Button>
        </div>
      )}
      {canRefund(shop) && !!list?.refundable && (
        <Button
          variant="outline"
          className="h-11 self-start px-4"
          onClick={() => setRefunding(true)}
        >
          {list.refundable < payment.amount ? "Refund more" : "Refund"}
        </Button>
      )}
    </div>
  );
}

function One({ refund }: { refund: Refund }) {
  const { status, completed_at } = refund;
  const rows = [
    [STATUSES[status], cedis(refund.amount)],
    [
      "Why it failed",
      status === "failed" &&
        `${WHY_FAILED[refund.failure_reason ?? "provider"]} The money is back in your balance.`,
    ],
    ["Made by", refund.made_by],
    ["Started", dateAndTime(refund.created_at)],
    [
      status === "failed" ? "Ended" : "Arrived",
      completed_at && dateAndTime(completed_at),
    ],
    ["Kind", refund.simulated && "Simulated. No real money moved."],
  ].filter((row): row is [string, string] => Boolean(row[1]));
  return <DetailRows rows={rows} className="mx-0 mb-0" />;
}

function Steps({
  payment,
  path,
  most,
  onTry,
  onDone,
}: {
  payment: Payment;
  path: string;
  /** Pesewas that can still be refunded */
  most: number;
  /** After every try, because a lost reply can still mean a refund */
  onTry: () => Promise<void>;
  onDone: (made: boolean) => void;
}) {
  const [typed, setTyped] = useState((most / 100).toFixed(2));
  const [amount, setAmount] = useState<number>();
  // Kept for the same amount, so trying again after a lost reply refunds once
  const tried = useRef({ amount: 0, key: "" });

  if (amount === undefined) {
    return (
      <div className="mx-2 mb-4 flex flex-col gap-4">
        <StepTitle>Refund this payment</StepTitle>
        <AuthForm
          submit="Continue"
          onSend={async (fields) => {
            const asked = pesewas(fields.amount);
            setTyped(fields.amount);
            if (!asked) {
              throw new ApiError(
                "Enter the amount in cedis, like 50 or 50.00.",
              );
            }
            if (asked > most) {
              throw new ApiError(`You can refund up to ${cedis(most)}.`);
            }
            const least = Math.min(100, most);
            if (asked < least) {
              throw new ApiError(`The smallest refund is ${cedis(least)}.`);
            }
            setAmount(asked);
          }}
        >
          <Field
            label="Amount in cedis"
            hint={`Up to ${cedis(most)}`}
            name="amount"
            inputMode="decimal"
            autoComplete="off"
            defaultValue={typed}
          />
        </AuthForm>
        <Button variant="ghost" className="h-11" onClick={() => onDone(false)}>
          Don&apos;t refund
        </Button>
      </div>
    );
  }

  return (
    <div className="mx-2 mb-4 flex flex-col gap-4">
      <StepTitle>Refund {cedis(amount)}?</StepTitle>
      <DetailRows
        className="mx-0 mb-0"
        rows={[
          ["The customer gets", `${cedis(amount)} on ${paidFrom(payment)}`],
          ["Leaves your balance", cedis(amount)],
          ["Our fee", `${cedis(payment.fee)}, which is not returned`],
        ]}
      />
      <p>You can&apos;t cancel a refund once it&apos;s on its way.</p>
      <AuthForm
        submit={`Refund ${cedis(amount)}`}
        onSend={async () => {
          if (tried.current.amount !== amount) {
            tried.current = { amount, key: newKey() };
          }
          try {
            await postSignedIn(
              path,
              { amount },
              { "Idempotency-Key": tried.current.key },
            );
          } finally {
            await onTry();
          }
          onDone(true);
        }}
      />
      <Button
        variant="ghost"
        className="h-11"
        onClick={() => setAmount(undefined)}
      >
        Go back
      </Button>
    </div>
  );
}
