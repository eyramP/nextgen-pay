"use client";

import { useId, type ReactNode } from "react";

import { CHANNELS, paidFrom } from "@/lib/checkout";
import { cedis } from "@/lib/money";
import {
  statusText,
  whyNotPaid,
  type Payment,
  type PaymentPage,
} from "@/lib/payments";
import {
  PAYOUT_STATUSES,
  WHY_FAILED,
  type Payout,
  type PayoutPage,
} from "@/lib/payouts";
import { REFUND_STATUSES, WHY_REFUND_FAILED } from "@/lib/refunds";
import {
  whatHappened,
  type LogLine,
  type LogPage,
  type ShopRefund,
  type ShopRefunds,
} from "@/lib/staff";
import { dateAndTime } from "@/lib/time";

import { PagedList } from "./paged-list";

const MONEY = "lg:grid lg:grid-cols-[10rem_8rem_1.2fr_1.2fr_1.6fr] lg:gap-x-6";

type ListProps<Page> = { path: string; first: Page };

export function Section({
  title,
  children,
}: {
  title: string;
  children: ReactNode;
}) {
  const id = useId();
  return (
    <section aria-labelledby={id} className="flex flex-col gap-3">
      <h2 id={id} className="text-xl font-bold">
        {title}
      </h2>
      {children}
    </section>
  );
}

function When({ at }: { at: string }) {
  return (
    <time
      dateTime={at}
      className="block text-sm text-muted-foreground lg:text-base"
    >
      {dateAndTime(at)}
    </time>
  );
}

/** What it is, with less important things below it */
function Cell({ children, more }: { children: ReactNode; more?: ReactNode }) {
  return (
    <div className="min-w-0 wrap-anywhere">
      <p>{children}</p>
      {more && <p className="text-sm text-muted-foreground">{more}</p>}
    </div>
  );
}

function Reference({ id }: { id: string }) {
  return (
    <p className="text-sm wrap-anywhere text-muted-foreground lg:leading-6">
      <span className="lg:sr-only">Reference </span>
      {id}
    </p>
  );
}

const simulated = (one: { simulated: boolean }) => one.simulated && "Simulated";

export function Payments({ path, first }: ListProps<PaymentPage>) {
  return (
    <Section title="Payments">
      <PagedList<PaymentPage, Payment>
        path={path}
        first={first}
        itemsOf={(page) => page.payments}
        heads={["Started", "Amount", "Status", "Customer", "Reference"]}
        columns={MONEY}
        empty="No payments yet."
      >
        {(payment) => (
          <>
            <When at={payment.created_at} />
            <Cell
              more={payment.status !== "failed" && `Fee ${cedis(payment.fee)}`}
            >
              <b>{cedis(payment.amount)}</b>
            </Cell>
            <Cell more={payment.status === "failed" && whyNotPaid(payment)}>
              {statusText(payment)}
              {payment.refunded > 0 &&
                payment.refunded < payment.amount &&
                `, ${cedis(payment.refunded)}`}
            </Cell>
            <Cell more={simulated(payment)}>
              {paidFrom(payment)}
              {payment.customer_phone && `, ${CHANNELS[payment.channel]}`}
            </Cell>
            <Reference id={payment.id} />
          </>
        )}
      </PagedList>
    </Section>
  );
}

export function Payouts({ path, first }: ListProps<PayoutPage>) {
  return (
    <Section title="Payouts">
      <PagedList<PayoutPage, Payout>
        path={path}
        first={first}
        itemsOf={(page) => page.payouts}
        heads={["Started", "Amount", "Status", "Account", "Reference"]}
        columns={MONEY}
        empty="No payouts yet."
      >
        {(payout) => (
          <>
            <When at={payout.created_at} />
            <Cell>
              <b>{cedis(payout.amount)}</b>
            </Cell>
            <Cell
              more={payout.failure_reason && WHY_FAILED[payout.failure_reason]}
            >
              {PAYOUT_STATUSES[payout.status]}
            </Cell>
            <Cell more={simulated(payout)}>
              {payout.institution_name}, {payout.number}
            </Cell>
            <Reference id={payout.id} />
          </>
        )}
      </PagedList>
    </Section>
  );
}

export function Refunds({ path, first }: ListProps<ShopRefunds>) {
  return (
    <Section title="Refunds">
      <PagedList<ShopRefunds, ShopRefund>
        path={path}
        first={first}
        itemsOf={(page) => page.refunds}
        heads={["Started", "Amount", "Status", "Customer", "Payment"]}
        columns={MONEY}
        empty="No refunds yet."
      >
        {(refund) => (
          <>
            <When at={refund.created_at} />
            <Cell>
              <b>{cedis(refund.amount)}</b>
            </Cell>
            <Cell
              more={
                refund.failure_reason &&
                WHY_REFUND_FAILED[refund.failure_reason]
              }
            >
              {REFUND_STATUSES[refund.status]}
              {refund.made_by && `, by ${refund.made_by}`}
            </Cell>
            <Cell more={simulated(refund)}>{paidFrom(refund)}</Cell>
            <Reference id={refund.payment_id} />
          </>
        )}
      </PagedList>
    </Section>
  );
}

export function Activity({ path, first }: ListProps<LogPage>) {
  return (
    <Section title="What our staff did">
      <PagedList<LogPage, LogLine>
        path={path}
        first={first}
        itemsOf={(page) => page.lines}
        heads={["When", "Who", "What"]}
        columns="lg:grid lg:grid-cols-[10rem_1fr_2fr] lg:gap-x-6"
        empty="Nothing yet."
      >
        {(line) => (
          <>
            <When at={line.at} />
            <p className="font-medium wrap-anywhere">
              {line.by ?? "Command on the server"}
            </p>
            <p className="wrap-anywhere">{whatHappened(line)}</p>
          </>
        )}
      </PagedList>
    </Section>
  );
}
