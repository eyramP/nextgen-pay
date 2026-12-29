export type PayoutAccount = {
  id: string;
  institution_name: string;
  /** Partly hidden, like 024 ••• 3456 */
  number: string;
  holder_name: string;
  simulated: boolean;
};

export type Payout = {
  id: string;
  amount: number;
  /** What customers paid. amount = sales - fees + left_over */
  sales: number;
  fees: number;
  left_over: number;
  status: "sending" | "paid" | "failed";
  failure_reason: "account" | "provider" | "not_sent" | null;
  created_at: string;
  completed_at: string | null;
  institution_name: string;
  number: string;
  simulated: boolean;
};

export type PayoutPage = {
  payouts: Payout[];
  /** Send this as before to get the next page */
  next: string | null;
};

export type NextPayout = { day: string; amount: number; smallest: number };

export type PayoutAccountPage = {
  account: PayoutAccount | null;
  banks: { code: string; name: string }[];
};

export const payoutAccountPath = (merchantId: string) =>
  `/merchants/${merchantId}/payout-account`;

export const payoutsPath = (merchantId: string) =>
  `/merchants/${merchantId}/payouts`;
