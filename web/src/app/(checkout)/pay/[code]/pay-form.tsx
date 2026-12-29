"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useMemo, useState } from "react";

import { AuthForm, Field } from "@/components/auth-form";
import { buttonVariants } from "@/components/ui/button";
import { postFor } from "@/lib/api";
import {
  keyFor,
  lastAttempt,
  NETWORKS,
  rememberReceipt,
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
  const showAmount = useCallback((field: HTMLInputElement | null) => {
    if (field) setTyped(field.value);
  }, []);
  const label = request ? request.amount : pesewas(typed);
  const { code } = request ?? shop;

  async function pay(order: Order, fresh = false) {
    const ask = (fresh: boolean) =>
      postFor<Receipt>(
        `/${request ? "requests" : "shops"}/${code}/payments`,
        order,
        { "Idempotency-Key": keyFor(code, order, fresh) },
      );
    let receipt = await ask(fresh);
    // This order failed before, so this is a new try
    if (receipt.status === "failed") receipt = await ask(true);
    rememberReceipt(code, receipt.id);
    // A request can't be paid again, so there is nothing to ask
    if (receipt.status === "paid" && !request) {
      setPaidBefore({ receipt, order });
    } else {
      router.push(`/receipt/${receipt.id}`);
    }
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
        <div className="grid grid-cols-3 gap-2">
          {Object.entries(NETWORKS).map(([channel, name]) => (
            <label
              key={channel}
              className="flex min-h-14 cursor-pointer items-center justify-center rounded-lg border border-input px-2 text-center text-sm font-medium has-checked:bg-primary has-checked:text-primary-foreground has-focus-visible:ring-3 has-focus-visible:ring-ring/50"
            >
              <input
                type="radio"
                name="channel"
                value={channel}
                required
                defaultChecked={(last?.channel ?? "mtn") === channel}
                className="sr-only"
              />
              {name}
            </label>
          ))}
        </div>
      </fieldset>
      <Field
        label="Mobile money number"
        name="customer_phone"
        type="tel"
        autoComplete="tel"
        maxLength={20}
        placeholder="024 412 3456"
        defaultValue={last?.customer_phone}
      />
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
