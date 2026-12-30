export type PayoutAccount = {
  id: string;
  institution_name: string;
  /** Partly hidden, like 024 ••• 3456 */
  number: string;
  holder_name: string;
  simulated: boolean;
  /** Null when it is used already */
  starts_at: string | null;
};

export type PayoutFailure = "account" | "provider" | "not_sent" | "refused";

export const PAYOUT_STATUSES = {
  waiting: "Waiting for a check",
  sending: "On its way",
  paid: "Paid out",
  failed: "Failed",
};

export const WHY_FAILED: Record<PayoutFailure, string> = {
  account: "The account couldn't receive the money.",
  provider: "Something went wrong at the company that sends the money.",
  not_sent: "It didn't reach the company that sends the money.",
  refused: "We checked it and didn't send it.",
};

export type Payout = {
  id: string;
  amount: number;
  /** What customers paid. amount = sales - fees - refunds - held_back + released + left_over */
  sales: number;
  fees: number;
  refunds: number;
  /** Part of these payments that waits, and what waited from earlier ones */
  held_back: number;
  released: number;
  /** Came back from payouts and refunds that failed */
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

/** What is held for a new shop, and why */
export type Hold = {
  amount: number;
  /** The first payday each part can go out on */
  releases: { day: string; amount: number }[];
  percent: number;
  days: number;
  new_shop_days: number;
};

export type NextPayout = {
  day: string;
  amount: number;
  smallest: number;
  /** Stopped: it couldn't receive a payout, until the owner confirms it again */
  account: "none" | "ready" | "stopped";
  /** By our staff. Nothing goes out until the shop can continue */
  paused: boolean;
  /** The latest payout, if it failed */
  failed: { amount: number; reason: PayoutFailure } | null;
  hold: Hold;
  /** The total of payouts that wait for a check */
  waiting: number;
};

export type PayoutAccountPage = {
  account: PayoutAccount | null;
  /** The one that takes over later */
  change: PayoutAccount | null;
  banks: { code: string; name: string }[];
};

export const payoutAccountPath = (merchantId: string) =>
  `/merchants/${merchantId}/payout-account`;

export const payoutsPath = (merchantId: string) =>
  `/merchants/${merchantId}/payouts`;

export const nextPayoutPath = (merchantId: string) =>
  `${payoutsPath(merchantId)}/next`;
