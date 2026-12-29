import type { Me } from "./session";

export type Refund = {
  id: string;
  amount: number;
  status: "sending" | "refunded" | "failed";
  failure_reason: "account" | "provider" | "not_sent" | null;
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
