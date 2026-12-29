export type PayoutAccount = {
  id: string;
  institution_name: string;
  /** Partly hidden, like 024 ••• 3456 */
  number: string;
  holder_name: string;
  simulated: boolean;
};

export type PayoutFailure = "account" | "provider" | "not_sent";

export const WHY_FAILED: Record<PayoutFailure, string> = {
  account: "The account couldn't receive the money.",
  provider: "Something went wrong at the company that sends the money.",
  not_sent: "It didn't reach the company that sends the money.",
};

export type Payout = {
  id: string;
  amount: number;
  /** What customers paid. amount = sales - fees + left_over */
  sales: number;
  fees: number;
  left_over: number;
  status: "waiting" | "sending" | "paid" | "failed";
  failure_reason: PayoutFailure | null;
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

export type NextPayout = {
  day: string;
  amount: number;
  smallest: number;
  /** Stopped: it couldn't receive a payout, until the owner confirms it again */
  account: "none" | "ready" | "stopped";
  /** The latest payout, if it failed */
  failed: { amount: number; reason: PayoutFailure } | null;
  /** The total of payouts that wait for a check */
  waiting: number;
};

export type PayoutAccountPage = {
  account: PayoutAccount | null;
  banks: { code: string; name: string }[];
};

export const payoutAccountPath = (merchantId: string) =>
  `/merchants/${merchantId}/payout-account`;

export const payoutsPath = (merchantId: string) =>
  `/merchants/${merchantId}/payouts`;

export const nextPayoutPath = (merchantId: string) =>
  `${payoutsPath(merchantId)}/next`;
