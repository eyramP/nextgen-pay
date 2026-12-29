export type Shop = { code: string; business_name: string };

export type Receipt = {
  id: string;
  shop: Shop;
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

/** Long enough for a refresh or the back button, short enough for a second visit */
const REPEAT_MINUTES = 10;

type Attempt = { key: string; at: number; order: Order };

const storageName = (code: string) => `pay:${code}`;

/** The last payment tried at this shop in this tab */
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
  try {
    sessionStorage.setItem(
      storageName(code),
      JSON.stringify({ key, at: Date.now(), order }),
    );
  } catch {
    // Storage is blocked. A payment still works, only the repeat check is weaker
  }
  return key;
}
