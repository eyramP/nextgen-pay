import type { Shop } from "./checkout";

type Status = "waiting" | "paid" | "expired" | "cancelled";

/** A shop asks for an exact amount, which can be paid once */
export type AmountRequest = {
  id: string;
  code: string;
  amount: number;
  note: string;
  status: Status;
  created_at: string;
  expires_at: string;
};

export type RequestList = { requests: AmountRequest[]; more: boolean };

/** What a customer sees */
export type PublicRequest = Pick<
  AmountRequest,
  "code" | "amount" | "note" | "status"
> & { shop: Shop };

export const REQUESTS_AT_FIRST = 20;

export const requestsPath = (merchantId: string, limit = REQUESTS_AT_FIRST) =>
  `/merchants/${merchantId}/requests?limit=${limit}`;
