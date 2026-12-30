import type { Receipt } from "./checkout";
import type { Business } from "./papers";
import type { FailedRefund } from "./refunds";
import { weekdayAndDate, weekdayAndFullDate } from "./time";

export type Payment = Pick<
  Receipt,
  | "id"
  | "amount"
  | "channel"
  | "customer_phone"
  | "card_brand"
  | "card_last4"
  | "description"
  | "status"
  | "failure_reason"
  | "created_at"
  | "completed_at"
  | "simulated"
> & {
  fee: number;
  /** With refunds on their way but not failed ones */
  refunded: number;
};

export const PERIODS = {
  today: "Today",
  last_7_days: "Last 7 days",
  last_30_days: "Last 30 days",
  last_90_days: "Last 90 days",
  last_12_months: "Last 12 months",
};

export type Period = keyof typeof PERIODS;

export const STATUSES = {
  paid: "Paid",
  pending: "Waiting",
  failed: "Not paid",
};

export type Status = keyof typeof STATUSES;

export function statusText({ status, amount, refunded }: Payment): string {
  if (!refunded) return STATUSES[status];
  return refunded === amount ? "Refunded" : "Partly refunded";
}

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

export function whyNotPaid({ channel, failure_reason }: Payment): string {
  const reasons = channel === "card" ? CARD_FAILED : FAILED;
  return reasons[failure_reason ?? "declined"];
}

export type PaymentPage = {
  payments: Payment[];
  /** Send this as before to get the next page */
  next: string | null;
};

export const PAGE_SIZE = 25;

export function paymentsPath({
  shop,
  ...filter
}: {
  shop: string;
  period?: Period;
  status?: Status;
  limit?: number;
  before?: string | null;
}) {
  const query = new URLSearchParams({ limit: String(PAGE_SIZE) });
  for (const [name, value] of Object.entries(filter)) {
    if (value) query.set(name, String(value));
  }
  return `/merchants/${shop}/payments?${query}`;
}

export const paymentPath = (shop: string, id: string) =>
  `/merchants/${shop}/payments/${id}`;

/** The latest payments, followed by the older ones that were loaded before */
export function withLatest(
  shown: PaymentPage,
  latest: PaymentPage,
): PaymentPage {
  const last = shown.payments.findIndex(
    (p) => p.id === latest.payments.at(-1)?.id,
  );
  // Without an overlap there may be some in between, so start over from the latest
  if (!latest.next || last < 0 || last === shown.payments.length - 1)
    return latest;
  return {
    payments: [...latest.payments, ...shown.payments.slice(last + 1)],
    next: shown.next,
  };
}

/** What Home shows: a period, or one day like 2026-12-29 */
export type View = string;

/** By our staff. What was already started goes on */
export type ShopPause = {
  level: "payouts" | "all";
  /** Only for the owner, and not always */
  reason: string | null;
  at: string;
  support_email: string;
};

export type Home = {
  pause: ShopPause | null;
  /** Only for the owner */
  business: Business | null;
  period: Period | null;
  day: string | null;
  total: number;
  count: number;
  /** Refunds made in this period, without failed ones */
  refunded: number;
  refund_count: number;
  /** Only for those who can refund */
  failed_refunds: FailedRefund[];
  payments: Payment[];
  newest_paid: Payment | null;
  /** The calendar has nothing before this day */
  first_paid_on: string | null;
  today: string;
  /** The first day of the month in the calendar */
  month: string;
  /** Only the days with sales */
  days: { day: string; total: number }[];
};

const isPeriod = (view: View): view is Period => view in PERIODS;

export const viewOf = (home: Home): View => home.period ?? home.day ?? "";

/** A day from another year is shown with its year */
export function viewName(view: View, today: string): string {
  if (isPeriod(view)) return PERIODS[view];
  const thisYear = view.slice(0, 4) === today.slice(0, 4);
  return thisYear ? weekdayAndDate(view) : weekdayAndFullDate(view);
}

/** Without a month, the calendar shows the month of the day, or this month */
export const homePath = (merchantId: string, view: View, month?: string) =>
  `/merchants/${merchantId}/home?${isPeriod(view) ? "period" : "day"}=${view}${month ? `&month=${month}` : ""}`;
