import { ApiError } from "./api";
import { cedis, pesewas } from "./money";

export type Shop = {
  code: string;
  business_name: string;
  takes_payments: boolean;
};

export type Receipt = {
  id: string;
  shop: Shop;
  /** The code of the request for an exact amount that this pays */
  request: string | null;
  amount: number;
  channel: Channel;
  /** Not for a card */
  customer_phone: string | null;
  /** Known once the customer has chosen a card */
  card_brand: string | null;
  card_last4: string | null;
  description: string;
  status: "pending" | "paid" | "failed";
  failure_reason:
    | "declined"
    | "cancelled"
    | "insufficient_funds"
    | "no_answer"
    | "not_sent"
    | null;
  created_at: string;
  completed_at: string | null;
  /** Only those that have arrived, newest first */
  refunds: { amount: number; completed_at: string }[];
  /** Something new can still happen, so it is worth hearing about */
  can_change: boolean;
  simulated: boolean;
  simulated_phone: boolean;
  /** Still has to choose a card on the simulated card page */
  simulated_card: boolean;
};

export const NETWORKS = {
  mtn: "MTN MoMo",
  telecel: "Telecel Cash",
  at: "AT Money",
};

export const CHANNELS = { ...NETWORKS, card: "Card" };

export type Channel = keyof typeof CHANNELS;

const BRANDS: Record<string, string> = { visa: "Visa", mastercard: "Mastercard" };

/** The phone number or card, like "Visa ending 4242" */
export function paidFrom(
  payment: Pick<Receipt, "customer_phone" | "card_brand" | "card_last4">,
): string {
  const { customer_phone, card_brand, card_last4 } = payment;
  if (customer_phone) return customer_phone;
  if (!card_last4) return "Card";
  return `${BRANDS[card_brand ?? ""] ?? "Card"} ending ${card_last4}`;
}

export type Order = {
  amount: number;
  channel: string;
  customer_phone?: string;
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

/** For the Idempotency-Key header, so sending something twice counts once */
export const newKey = () =>
  // Not crypto.randomUUID, which is missing on a phone that opens the app over Wi-Fi
  Array.from(crypto.getRandomValues(new Uint8Array(16)), (byte) =>
    byte.toString(16).padStart(2, "0"),
  ).join("");

/** The same key for the same order, so sending it twice charges once */
export function keyFor(code: string, order: Order, fresh = false): string {
  const last = lastAttempt(code);
  if (!fresh && last && JSON.stringify(last.order) === JSON.stringify(order)) {
    return last.key;
  }
  const key = newKey();
  saveAttempt(code, { key, at: Date.now(), order });
  return key;
}

export function rememberReceipt(code: string, receipt: string) {
  const last = lastAttempt(code);
  if (last) saveAttempt(code, { ...last, receipt });
}

/** Where a customer goes on with a payment */
export const nextStep = ({ id, simulated_card }: Receipt) =>
  `/${simulated_card ? "card" : "receipt"}/${id}`;

export function saveAttempt(code: string, attempt: Attempt) {
  try {
    sessionStorage.setItem(storageName(code), JSON.stringify(attempt));
  } catch {
    // Storage is blocked. A payment still works, only the repeat check is weaker
  }
}
