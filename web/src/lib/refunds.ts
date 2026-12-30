import type { Payment } from "./payments";
import type { Me } from "./session";

export type RefundFailure = "account" | "provider" | "not_sent";

export const REFUND_STATUSES = {
  sending: "On its way",
  refunded: "Refunded",
  failed: "Failed",
};

export const WHY_REFUND_FAILED: Record<RefundFailure, string> = {
  account: "The customer's wallet or card couldn't receive the money.",
  provider: "Something went wrong at the company that sends the money.",
  not_sent: "It didn't reach the company that sends the money.",
};

/** For Home */
export type FailedRefund = Pick<
  Payment,
  "customer_phone" | "card_brand" | "card_last4"
> & {
  id: string;
  payment_id: string;
  amount: number;
  payment_amount: number;
  failure_reason: RefundFailure;
};

export type Refund = {
  id: string;
  amount: number;
  status: "sending" | "refunded" | "failed";
  failure_reason: RefundFailure | null;
  created_at: string;
  completed_at: string | null;
  /** Null when their account is gone */
  made_by: string | null;
  simulated: boolean;
};

export type RefundList = {
  refunds: Refund[];
  /** The most that can still be refunded, if the balance allows it */
  refundable: number;
};

export type Shop = Me["merchants"][number];

export const canRefund = (shop: Shop) => shop.permissions.includes("refund");

export const refundsPath = (shop: Shop, paymentId: string) =>
  `/merchants/${shop.merchant_id}/payments/${paymentId}/refunds`;
