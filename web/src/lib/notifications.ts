import { get, post, postSignedIn } from "./api";

export type FirebaseKeys = {
  project_id: string;
  api_key: string;
  app_id: string;
  sender_id: string;
  vapid_key: string;
};

/** Null when notifications are not switched on for the whole site */
export type NotificationConfig = { firebase: FirebaseKeys | null };

export const CONFIG_PATH = "/notifications/config";

export type Kind =
  | "payment_received"
  | "payout_sent"
  | "payout_problem"
  | "refund_failed"
  | "account_changed";

export type KindChoice = { kind: Kind; on: boolean; always_on: boolean };

export const KINDS: Record<Kind, string> = {
  payment_received: "Payment received",
  payout_sent: "Payout sent",
  payout_problem: "Payout failed or waiting for a check",
  refund_failed: "Refund failed",
  account_changed: "Payout account changed",
};

export const choicesPath = (merchantId: string) =>
  `/merchants/${merchantId}/notifications`;

/** What this browser can do, and what the person chose in it */
export type DeviceState = "impossible" | "iphone" | "blocked" | "off" | "on";

const WORKER = "/notifications-worker.js";
const STORAGE = "notifications";
const CHANGED = "notifications-changed";

type Saved = { user: string; id: string };

function saved(): Saved | null {
  try {
    return JSON.parse(localStorage.getItem(STORAGE) ?? "null");
  } catch {
    return null; // storage is blocked
  }
}

function save(value: Saved | null) {
  try {
    if (value) localStorage.setItem(STORAGE, JSON.stringify(value));
    else localStorage.removeItem(STORAGE);
  } catch {
    // Works until the page is closed
  }
  window.dispatchEvent(new Event(CHANGED));
}

/** Apple only allows it in a site that was added to the Home Screen */
function isAppleTab(): boolean {
  const mobile =
    /iPhone|iPad|iPod/.test(navigator.userAgent) ||
    // An iPad says it is a Mac
    (/Macintosh/.test(navigator.userAgent) && navigator.maxTouchPoints > 1);
  return mobile && !window.matchMedia("(display-mode: standalone)").matches;
}

export function deviceState(user: string): DeviceState {
  if (!window.isSecureContext) return "impossible";
  if (isAppleTab()) return "iphone";
  if (
    !("serviceWorker" in navigator) ||
    !("PushManager" in window) ||
    !("Notification" in window)
  ) {
    return "impossible";
  }
  if (Notification.permission === "denied") return "blocked";
  return Notification.permission === "granted" && saved()?.user === user
    ? "on"
    : "off";
}

/** The permission can also change in the browser's own settings */
export function onDeviceChange(changed: () => void) {
  window.addEventListener(CHANGED, changed);
  window.addEventListener("focus", changed);
  return () => {
    window.removeEventListener(CHANGED, changed);
    window.removeEventListener("focus", changed);
  };
}

async function installationId(keys: FirebaseKeys): Promise<string> {
  // Only loaded for those who want notifications
  const [
    { getApps, initializeApp },
    { deleteInstallations, getInstallations },
    { getMessaging, onRegistered, register },
  ] = await Promise.all([
    import("firebase/app"),
    import("firebase/installations"),
    import("firebase/messaging"),
  ]);
  const app =
    getApps()[0] ??
    initializeApp({
      projectId: keys.project_id,
      apiKey: keys.api_key,
      appId: keys.app_id,
      messagingSenderId: keys.sender_id,
    });
  await navigator.serviceWorker.register(WORKER, { updateViaCache: "none" });
  const worker = await navigator.serviceWorker.ready;
  if (!(await worker.pushManager.getSubscription())) {
    // Blocked and allowed again, for example. Firebase would trust what it remembers
    // for a week, and nothing would arrive. A new installation makes it start over.
    await deleteInstallations(getInstallations(app)).catch(() => {});
  }
  const messaging = getMessaging(app);
  let id = "";
  const stop = onRegistered(messaging, (registered: string) => {
    id = registered;
  });
  try {
    await register(messaging, {
      vapidKey: keys.vapid_key,
      serviceWorkerRegistration: worker,
    });
  } finally {
    stop();
  }
  if (!id) throw new Error("Firebase gave no installation");
  return id;
}

async function tellApi(user: string, keys: FirebaseKeys) {
  const id = await installationId(keys);
  await postSignedIn("/notifications/devices", { installation_id: id });
  save({ user, id });
}

/** Call it from a press on a button: browsers ignore the question otherwise */
export async function turnOn(user: string, keys: FirebaseKeys) {
  const answer = await Notification.requestPermission();
  if (answer === "granted") await tellApi(user, keys);
  else window.dispatchEvent(new Event(CHANGED));
}

/** Nothing arrives in this browser any more, whatever the API still knows. Turning it on
 * again starts over. */
async function silence() {
  save(null);
  try {
    const worker = await navigator.serviceWorker.getRegistration(WORKER);
    await (await worker?.pushManager.getSubscription())?.unsubscribe();
  } catch {
    // Not possible in this browser, so nothing arrived either
  }
}

export async function turnOff() {
  const id = saved()?.id;
  if (id) {
    await postSignedIn("/notifications/devices/forget", {
      installation_id: id,
    });
  }
  await silence();
}

/** Firebase can rename a browser, so tell the API on each visit */
export async function keepOn(user: string) {
  const before = saved();
  if (!before) return;
  // Someone else signed in here, and the one before never signed out
  if (before.user !== user) return silence();
  if (deviceState(user) !== "on") return;
  const { firebase } = await get<NotificationConfig>(CONFIG_PATH);
  if (firebase) await tellApi(user, firebase);
}

/** The next person here must not see this one's messages */
export async function signOut() {
  await post("/auth/logout");
  if (saved()) await silence();
}
