import type { Receipt } from "./checkout";
import { weekdayAndDate } from "./time";

export type Payment = Pick<
  Receipt,
  | "id"
  | "amount"
  | "channel"
  | "customer_phone"
  | "description"
  | "status"
  | "failure_reason"
  | "created_at"
  | "completed_at"
  | "simulated"
> & { fee: number };

export const PERIODS = {
  today: "Today",
  last_7_days: "Last 7 days",
  this_month: "This month",
  last_month: "Last month",
};

export type Period = keyof typeof PERIODS;

/** What Home shows: a period, or one day like 2026-12-29 */
export type View = string;

export type Home = {
  period: Period | null;
  day: string | null;
  total: number;
  count: number;
  payments: Payment[];
  newest_paid: Payment | null;
  today: string;
  /** The first day of the month in the calendar */
  month: string;
  /** Only the days with sales */
  days: { day: string; total: number }[];
};

const isPeriod = (view: View): view is Period => view in PERIODS;

export const viewOf = (home: Home): View => home.period ?? home.day ?? "";

export const viewName = (view: View) =>
  isPeriod(view) ? PERIODS[view] : weekdayAndDate(view);

export const homePath = (merchantId: string, view: View) =>
  `/merchants/${merchantId}/home?${isPeriod(view) ? "period" : "day"}=${view}`;
