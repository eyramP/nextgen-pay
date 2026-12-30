// Runs in the browser, also when no page of ours is open. It shows what the API sends
// through Firebase (see backend/app/notifications/firebase.py) and opens the right page.

const HOME = "/dashboard";
const RECEIPT = "/receipt/";

/** Only our own pages, whatever the message says */
function pageOf(path) {
  const url = new URL(String(path), self.location.origin);
  const known =
    url.pathname === HOME ||
    url.pathname.startsWith(`${HOME}/`) ||
    url.pathname.startsWith(RECEIPT);
  return url.origin === self.location.origin && known
    ? url.href
    : new URL(HOME, self.location.origin).href;
}

self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (event) =>
  event.waitUntil(self.clients.claim()),
);

self.addEventListener("push", (event) => {
  let news = {};
  try {
    news = event.data.json().data ?? {};
  } catch {
    // Browsers insist that something is shown for every message
  }
  event.waitUntil(
    Promise.all([
      self.registration.showNotification(news.title ?? "Something happened", {
        body: news.body ?? "Press to see it.",
        tag: news.tag,
        icon: "/icon-192.png",
        data: { path: news.path ?? HOME },
      }),
      tellPages(news.path),
    ]),
  );
});

const openPages = () =>
  self.clients.matchAll({ type: "window", includeUncontrolled: true });

/** So a page about the same thing can show it too */
async function tellPages(path) {
  for (const page of await openPages()) page.postMessage({ news: path });
}

async function open(href) {
  const pages = await openPages();
  // Never moves a page that shows something else: a refund may be half filled in
  const same = pages.find((page) => page.url === href);
  return same ? same.focus() : self.clients.openWindow(href);
}

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  event.waitUntil(open(pageOf(event.notification.data?.path)));
});
