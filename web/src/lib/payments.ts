import type { Receipt } from "./checkout";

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

export type Home = {
  period: Period;
  total: number;
  count: number;
  payments: Payment[];
  newest_paid: Payment | null;
};

export const homePath = (merchantId: string, period: Period) =>
  `/merchants/${merchantId}/home?period=${period}`;
