// Runs in the browser, also when no page of ours is open. It shows what the API sends
// through Firebase (see backend/app/notifications/firebase.py) and opens the right page.

const HOME = "/dashboard";

/** Only our own pages, whatever the message says */
function pageOf(path) {
  const url = new URL(String(path), self.location.origin);
  const known = url.pathname === HOME || url.pathname.startsWith(`${HOME}/`);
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
    self.registration.showNotification(news.title ?? "Something happened", {
      body: news.body ?? "Open the dashboard to see it.",
      tag: news.tag,
      icon: "/icon-192.png",
      data: { path: news.path ?? HOME },
    }),
  );
});

async function open(href) {
  const pages = await self.clients.matchAll({
    type: "window",
    includeUncontrolled: true,
  });
  // Never moves a page that shows something else: a refund may be half filled in
  const same = pages.find((page) => page.url === href);
  return same ? same.focus() : self.clients.openWindow(href);
}

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  event.waitUntil(open(pageOf(event.notification.data?.path)));
});
