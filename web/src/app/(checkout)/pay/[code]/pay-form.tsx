"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useMemo, useState } from "react";

import { AuthForm, Field } from "@/components/auth-form";
import { buttonVariants } from "@/components/ui/button";
import { ApiError, get, postFor } from "@/lib/api";
import {
  CHANNELS,
  keyFor,
  lastAttempt,
  nextStep,
  rememberReceipt,
  saveAttempt,
  typedAmount,
  type Order,
  type Receipt,
  type Shop,
} from "@/lib/checkout";
import { cedis, pesewas } from "@/lib/money";
import type { PublicRequest } from "@/lib/requests";
import { useInBrowser } from "@/lib/use-in-browser";

type To = {
  shop: Shop;
  /** When the shop asked for an exact amount */
  request?: PublicRequest;
};

/** Fills the form in again after a failed payment, a refresh or the back button */
export function PayForm({ shop, request }: To) {
  const { code } = request ?? shop;
  const inBrowser = useInBrowser();
  const last = useMemo(
    () => (inBrowser ? lastAttempt(code)?.order : undefined),
    [inBrowser, code],
  );
  // Starts over only when there is something to fill in, or it would wipe what
  // someone typed while the page was still loading
  return (
    <Form
      key={last ? "again" : "first"}
      shop={shop}
      request={request}
      last={last}
    />
  );
}

function Form({ shop, request, last }: To & { last?: Order }) {
  const router = useRouter();
  const [typed, setTyped] = useState("");
  const [paidBefore, setPaidBefore] = useState<{
    receipt: Receipt;
    order: Order;
  }>();
  const [open, setOpen] = useState<Receipt>();
  const showAmount = useCallback((field: HTMLInputElement | null) => {
    if (field) setTyped(field.value);
  }, []);
  const [channel, setChannel] = useState(last?.channel ?? "mtn");
  // Also when it was chosen before the page was ready
  const showChannel = useCallback((field: HTMLInputElement | null) => {
    if (field?.checked) setChannel(field.value);
  }, []);
  const byCard = channel === "card";
  const label = request ? request.amount : pesewas(typed);
  const { code } = request ?? shop;

  async function pay(order: Order, fresh = false) {
    const ask = (fresh: boolean) =>
      postFor<Receipt>(
        `/${request ? "requests" : "shops"}/${code}/payments`,
        order,
        { "Idempotency-Key": keyFor(code, order, fresh) },
      );
    const before = lastAttempt(code);
    let receipt: Receipt;
    try {
      receipt = await ask(fresh);
    } catch (e) {
      if (!(e instanceof ApiError) || e.status !== 409 || !before?.receipt) throw e;
      // Nothing was started, so the attempt before this one is still the last
      saveAttempt(code, before);
      const mine = await get<Receipt>(`/receipts/${before.receipt}`);
      if (mine.status !== "pending") throw e;
      setOpen(mine);
      return;
    }
    // This order failed before, so this is a new try
    if (receipt.status === "failed") receipt = await ask(true);
    rememberReceipt(code, receipt.id);
    // A request can't be paid again, so there is nothing to ask
    if (receipt.status === "paid" && !request) {
      setPaidBefore({ receipt, order });
    } else {
      router.push(nextStep(receipt));
    }
  }

  if (open) {
    return (
      <div className="flex flex-col gap-5">
        <p role="status" className="text-lg">
          You already started paying this. Finish that payment first, or decline
          or cancel it to pay another way.
        </p>
        <Link
          href={nextStep(open)}
          // This page is kept, so it must be ready for a new try
          onClick={() => setOpen(undefined)}
          className={buttonVariants({ className: "h-11" })}
        >
          Go on with that payment
        </Link>
      </div>
    );
  }

  if (paidBefore) {
    return (
      <PaidBefore
        receipt={paidBefore.receipt}
        payAgain={() => pay(paidBefore.order, true)}
      />
    );
  }

  return (
    <AuthForm
      submit={label ? `Pay ${cedis(label)}` : "Pay"}
      onSend={(fields) =>
        pay({
          amount: request ? request.amount : typedAmount(fields.amount),
          channel: fields.channel,
          customer_phone: fields.customer_phone,
          description: request ? request.note : fields.description,
        })
      }
    >
      {!request && (
        <Field
          label="Amount in cedis (GHS)"
          name="amount"
          inputMode="decimal"
          autoComplete="off"
          placeholder="0.00"
          defaultValue={last ? String(last.amount / 100) : undefined}
          // The field itself keeps the amount, also when typed before the page was
          // ready. This copy is only for the button
          ref={showAmount}
          onChange={(event) => setTyped(event.target.value)}
          className="h-14 text-2xl font-bold placeholder:font-normal md:text-2xl"
        />
      )}
      <fieldset className="flex flex-col gap-2">
        <legend className="mb-2 text-sm font-medium">Pay with</legend>
        <div className="grid grid-cols-2 gap-2">
          {Object.entries(CHANNELS).map(([value, name]) => (
            <label
              key={value}
              className="flex min-h-14 cursor-pointer items-center justify-center rounded-lg border border-input px-2 text-center text-sm font-medium has-checked:bg-primary has-checked:text-primary-foreground has-focus-visible:ring-3 has-focus-visible:ring-ring/50"
            >
              <input
                type="radio"
                name="channel"
                value={value}
                required
                defaultChecked={(last?.channel ?? "mtn") === value}
                ref={showChannel}
                onChange={() => setChannel(value)}
                className="sr-only"
              />
              {name}
            </label>
          ))}
        </div>
      </fieldset>
      {/* Only hidden, so a number that was typed is still there after a change of mind */}
      <div hidden={byCard}>
        <Field
          label="Mobile money number"
          name="customer_phone"
          type="tel"
          autoComplete="tel"
          maxLength={20}
          placeholder="024 412 3456"
          defaultValue={last?.customer_phone}
          disabled={byCard}
        />
      </div>
      {byCard && (
        <p className="text-sm text-muted-foreground">
          You choose your card on the card company&apos;s own page. We never see
          its number.
        </p>
      )}
      {!request && (
        <Field
          label="What is it for? (optional)"
          name="description"
          required={false}
          autoComplete="off"
          maxLength={140}
          defaultValue={last?.description}
        />
      )}
    </AuthForm>
  );
}

function PaidBefore({
  receipt,
  payAgain,
}: {
  receipt: Receipt;
  payAgain: () => Promise<void>;
}) {
  return (
    <div className="flex flex-col gap-5">
      <p role="status" className="text-lg">
        You already paid {cedis(receipt.amount)} here a moment ago, so we
        haven&apos;t charged you again.
      </p>
      <Link
        href={`/receipt/${receipt.id}`}
        className={buttonVariants({ className: "h-11" })}
      >
        See the receipt
      </Link>
      <AuthForm
        submit={`Pay ${cedis(receipt.amount)} again`}
        variant="outline"
        onSend={payAgain}
      />
    </div>
  );
}
