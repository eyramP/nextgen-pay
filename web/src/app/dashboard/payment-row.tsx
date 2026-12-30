import { cn } from "cn";
import { Fragment } from "react";

import { CHANNELS, paidFrom } from "@/lib/checkout";
import { cedis } from "@/lib/money";
import { statusText, whyNotPaid, type Payment } from "@/lib/payments";
import type { Shop } from "@/lib/refunds";
import { dateAndTime, shortDateAndTime } from "@/lib/time";

import { Refunds } from "./refunds";
import { DetailRows, Row } from "./row";

/** One payment in a list. Pressing it opens the details. */
export function PaymentRow({
  payment,
  shop,
  justPaid = false,
  startOpen,
}: {
  payment: Payment;
  shop: Shop;
  justPaid?: boolean;
  startOpen?: boolean;
}) {
  const { status } = payment;
  const about = [
    shortDateAndTime(payment.completed_at ?? payment.created_at),
    payment.customer_phone && CHANNELS[payment.channel],
    payment.description && paidFrom(payment),
  ].filter(Boolean);
  return (
    <Row
      className={cn(justPaid && "animate-just-paid")}
      title={payment.description || paidFrom(payment)}
      about={about.map((part, i) => (
        <Fragment key={i}>
          {i > 0 && " · "}
          <span className="whitespace-nowrap">{part}</span>
        </Fragment>
      ))}
      amount={cedis(payment.amount)}
      counts={status === "paid"}
      status={statusText(payment)}
      failed={status === "failed"}
      startOpen={startOpen}
      whenOpen={status === "paid" && <Refunds payment={payment} shop={shop} />}
    >
      <Details payment={payment} />
    </Row>
  );
}

function Details({ payment }: { payment: Payment }) {
  const { status, amount, fee, customer_phone } = payment;
  const rows = [
    ["Amount", cedis(amount)],
    // Nothing is taken from a payment that failed
    ...(status === "failed"
      ? [["Why it wasn't paid", whyNotPaid(payment)]]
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
  return <DetailRows rows={rows} />;
}
