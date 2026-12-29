import { cn } from "cn";
import { ChevronDown } from "lucide-react";
import { Fragment } from "react";

import { CHANNELS, paidFrom } from "@/lib/checkout";
import { cedis } from "@/lib/money";
import { STATUSES, type Payment } from "@/lib/payments";
import { dateAndTime, shortDateAndTime } from "@/lib/time";

const FAILED = {
  declined: "The customer declined it.",
  cancelled: "The customer cancelled it.",
  insufficient_funds: "There wasn't enough money in the customer's wallet.",
  no_answer: "The customer didn't answer in time.",
  not_sent: "The request didn't reach the customer's network.",
};

const CARD_FAILED = {
  ...FAILED,
  declined: "The card was declined.",
  insufficient_funds: "There wasn't enough money on the customer's card.",
  no_answer: "The customer didn't choose a card in time.",
  not_sent: "The payment didn't reach the card company.",
};

/** One payment in a list. Pressing it opens the details. */
export function PaymentRow({
  payment,
  justPaid = false,
}: {
  payment: Payment;
  justPaid?: boolean;
}) {
  const { status } = payment;
  const about = [
    shortDateAndTime(payment.completed_at ?? payment.created_at),
    payment.customer_phone && CHANNELS[payment.channel],
    payment.description && paidFrom(payment),
  ].filter(Boolean);
  return (
    <li className={cn(justPaid && "animate-just-paid")}>
      <details className="group">
        <summary className="flex cursor-pointer list-none items-center justify-between gap-4 px-2 py-3 outline-none focus-visible:ring-3 focus-visible:ring-ring/50 [&::-webkit-details-marker]:hidden">
          <span className="min-w-0">
            <span className="block font-medium wrap-anywhere">
              {payment.description || paidFrom(payment)}
            </span>
            <span className="block text-sm text-muted-foreground">
              {about.map((part, i) => (
                <Fragment key={i}>
                  {i > 0 && " · "}
                  <span className="whitespace-nowrap">{part}</span>
                </Fragment>
              ))}
            </span>
          </span>
          <span className="flex shrink-0 items-center gap-2">
            <span className="text-right">
              <span
                className={cn(
                  "block font-bold",
                  status !== "paid" && "font-medium text-muted-foreground",
                )}
              >
                {cedis(payment.amount)}
              </span>
              <span
                className={cn(
                  "block text-sm",
                  status === "failed"
                    ? "text-destructive"
                    : "text-muted-foreground",
                )}
              >
                {STATUSES[status]}
              </span>
            </span>
            <ChevronDown
              aria-hidden="true"
              className="size-5 text-muted-foreground group-open:rotate-180"
            />
          </span>
        </summary>
        <Details payment={payment} />
      </details>
    </li>
  );
}

function Details({ payment }: { payment: Payment }) {
  const { status, amount, fee, customer_phone } = payment;
  const reasons = payment.channel === "card" ? CARD_FAILED : FAILED;
  const rows = [
    ["Amount", cedis(amount)],
    // Nothing is taken from a payment that failed
    ...(status === "failed"
      ? [["Why it wasn't paid", reasons[payment.failure_reason ?? "declined"]]]
      : [
          ["Our fee", cedis(fee)],
          [
            status === "paid" ? "You get" : "You get, once it's paid",
            cedis(amount - fee),
          ],
        ]),
    customer_phone
      ? ["Customer", `${customer_phone}, ${CHANNELS[payment.channel]}`]
      : ["Way to pay", paidFrom(payment)],
    ["Note", payment.description],
    ["Started", dateAndTime(payment.created_at)],
    [
      status === "paid" ? "Paid" : "Ended",
      payment.completed_at && dateAndTime(payment.completed_at),
    ],
    ["Reference", payment.id],
    ["Kind", payment.simulated && "Simulated. No real money moved."],
  ].filter((row): row is [string, string] => Boolean(row[1]));
  return (
    <dl className="mx-2 mb-4 grid gap-x-8 gap-y-3 rounded-lg bg-card p-4 text-sm text-card-foreground sm:grid-cols-2">
      {rows.map(([name, value]) => (
        <div key={name}>
          <dt className="text-muted-foreground">{name}</dt>
          <dd className="font-medium wrap-anywhere">{value}</dd>
        </div>
      ))}
    </dl>
  );
}
