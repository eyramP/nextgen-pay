import { ApiError } from "./api";
import { cedis, pesewas } from "./money";

export type Shop = { code: string; business_name: string };

export type Receipt = {
  id: string;
  shop: Shop;
  /** The code of the request for an exact amount that this pays */
  request: string | null;
  amount: number;
  channel: keyof typeof NETWORKS;
  customer_phone: string;
  description: string;
  status: "pending" | "paid" | "failed";
  failure_reason:
    | "declined"
    | "insufficient_funds"
    | "no_answer"
    | "not_sent"
    | null;
  created_at: string;
  completed_at: string | null;
  simulated: boolean;
  simulated_phone: boolean;
};

export const NETWORKS = {
  mtn: "MTN MoMo",
  telecel: "Telecel Cash",
  at: "AT Money",
};

export type Order = {
  amount: number;
  channel: string;
  customer_phone: string;
  description: string;
};

const SMALLEST = 100;

/** Pesewas, or an error that says what to type */
export function typedAmount(typed: string): number {
  const amount = pesewas(typed);
  if (amount === null) {
    throw new ApiError("Enter the amount in cedis, like 50 or 50.00.");
  }
  if (amount < SMALLEST) {
    throw new ApiError(`The smallest payment is ${cedis(SMALLEST)}.`);
  }
  return amount;
}

/** Long enough for a refresh or the back button, short enough for a second visit */
const REPEAT_MINUTES = 10;

type Attempt = { key: string; at: number; order: Order; receipt?: string };

const storageName = (code: string) => `pay:${code}`;

/** The last payment tried in this tab, by the code of the shop or request */
export function lastAttempt(code: string): Attempt | null {
  try {
    const saved = JSON.parse(sessionStorage.getItem(storageName(code)) ?? "null");
    const age = Date.now() - saved?.at;
    return age < REPEAT_MINUTES * 60_000 ? saved : null;
  } catch {
    return null; // storage is blocked, or not ours
  }
}

/** The same key for the same order, so sending it twice charges once */
export function keyFor(code: string, order: Order, fresh = false): string {
  const last = lastAttempt(code);
  if (!fresh && last && JSON.stringify(last.order) === JSON.stringify(order)) {
    return last.key;
  }
  // Not crypto.randomUUID, which is missing on a phone that opens the app over Wi-Fi
  const key = Array.from(crypto.getRandomValues(new Uint8Array(16)), (byte) =>
    byte.toString(16).padStart(2, "0"),
  ).join("");
  save(code, { key, at: Date.now(), order });
  return key;
}

export function rememberReceipt(code: string, receipt: string) {
  const last = lastAttempt(code);
  if (last) save(code, { ...last, receipt });
}

function save(code: string, attempt: Attempt) {
  try {
    sessionStorage.setItem(storageName(code), JSON.stringify(attempt));
  } catch {
    // Storage is blocked. A payment still works, only the repeat check is weaker
  }
}
