import { get, post, postFor, postSignedIn } from "./api";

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
  | "account_changed"
  | "shop_paused"
  | "terms_changed"
  | "business_checked";

export type KindChoice = { kind: Kind; on: boolean; always_on: boolean };

export const KINDS: Record<Kind, string> = {
  payment_received: "Payment received",
  payout_sent: "Payout sent",
  payout_problem: "Payout failed or waiting for a check",
  refund_failed: "Refund failed",
  account_changed: "Payout account changed",
  shop_paused: "Shop paused, or can continue",
  terms_changed: "Your fee or limits changed",
  business_checked: "Your business papers were checked",
};

export const choicesPath = (merchantId: string) =>
  `/merchants/${merchantId}/notifications`;

/** What this browser can do, and what the person chose in it */
export type DeviceState = "impossible" | "iphone" | "blocked" | "off" | "on";

const WORKER = "/notifications-worker.js";
const STORAGE = "notifications";
const CHANGED = "notifications-changed";

/** What Firebase called this browser when the choice was made */
type Saved = { user: string; id: string };
type Followed = { payment: string; id: string };

function read<T>(name: string): T | null {
  try {
    return JSON.parse(localStorage.getItem(name) ?? "null");
  } catch {
    return null; // storage is blocked
  }
}

function write(name: string, value: object | null) {
  try {
    if (value) localStorage.setItem(name, JSON.stringify(value));
    else localStorage.removeItem(name);
  } catch {
    // Works until the page is closed
  }
  window.dispatchEvent(new Event(CHANGED));
}

const saved = () => read<Saved>(STORAGE);
const save = (value: Saved | null) => write(STORAGE, value);

const FOLLOWED = "followed-payments";
/** Older ones are long finished */
const REMEMBER = 50;

const followed = () => read<Followed[]>(FOLLOWED) ?? [];

/** Apple only allows it in a site that was added to the Home Screen */
function isAppleTab(): boolean {
  const mobile =
    /iPhone|iPad|iPod/.test(navigator.userAgent) ||
    // An iPad says it is a Mac
    (/Macintosh/.test(navigator.userAgent) && navigator.maxTouchPoints > 1);
  return mobile && !window.matchMedia("(display-mode: standalone)").matches;
}

function browserState(chosen: boolean): DeviceState {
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
  return Notification.permission === "granted" && chosen ? "on" : "off";
}

export const deviceState = (user: string) =>
  browserState(saved()?.user === user);

/** For a customer, about one payment */
export const followState = (payment: string) =>
  browserState(followed().some((f) => f.payment === payment));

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
    write(FOLLOWED, null); // the API knows them by the old one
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

/** Call it from a press on a button: browsers ignore the question otherwise */
async function allowed(): Promise<boolean> {
  const answer = await Notification.requestPermission();
  if (answer === "granted") return true;
  window.dispatchEvent(new Event(CHANGED));
  return false;
}

async function tellApi(user: string, keys: FirebaseKeys) {
  const id = await installationId(keys);
  await postSignedIn("/notifications/devices", { installation_id: id });
  save({ user, id });
}

export async function turnOn(user: string, keys: FirebaseKeys) {
  if (await allowed()) await tellApi(user, keys);
}

const followersPath = (payment: string) => `/receipts/${payment}/followers`;

export async function follow(payment: string, keys: FirebaseKeys) {
  if (!(await allowed())) return;
  const id = await installationId(keys);
  await postFor(followersPath(payment), { installation_id: id });
  const others = followed().filter((f) => f.payment !== payment);
  write(FOLLOWED, [{ payment, id }, ...others].slice(0, REMEMBER));
}

/** Leaves the browser itself alone: it may listen for a shop or other payments too */
export async function unfollow(payment: string) {
  const mine = followed().find((f) => f.payment === payment);
  if (mine) {
    await postFor(`${followersPath(payment)}/forget`, {
      installation_id: mine.id,
    });
  }
  write(
    FOLLOWED,
    followed().filter((f) => f.payment !== payment),
  );
}

/** After blocking and allowing again nothing arrives, so don't say that it does */
export async function checkFollowing() {
  if (!followed().length) return;
  const worker = await navigator.serviceWorker?.getRegistration(WORKER);
  if (!(await worker?.pushManager.getSubscription())) write(FOLLOWED, null);
}

/** Runs when a notification about this page arrives while it is open */
export function onNews(heard: () => void) {
  const listen = ({ data }: MessageEvent) => {
    if (data?.news === window.location.pathname) heard();
  };
  navigator.serviceWorker?.addEventListener("message", listen);
  return () => navigator.serviceWorker?.removeEventListener("message", listen);
}

/** Nothing arrives in this browser any more, whatever the API still knows. Turning it on
 * again starts over. */
async function silence() {
  save(null);
  write(FOLLOWED, null);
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
