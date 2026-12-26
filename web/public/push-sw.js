/* Agora browser notifications (Web Push). Registered only after the member clicks "Turn on browser notifications".
 * Payload from services/agora/modules/notifications/webpush.py: {title, body, kind, item_id}. The body is generic
 * unless the member chose to include message text. No caching, no fetch handling: this worker only shows pushes. */
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (event) => event.waitUntil(self.clients.claim()));

self.addEventListener("push", (event) => {
  let data = {};
  try {
    data = event.data ? event.data.json() : {};
  } catch {
    data = {};
  }
  const title = typeof data.title === "string" && data.title ? data.title : "Agora";
  const body = typeof data.body === "string" && data.body ? data.body : "Open Agora to see it.";
  event.waitUntil(
    self.registration.showNotification(title, {
      body,
      icon: "/icon-192.png",
      badge: "/icon-192.png",
      tag: typeof data.item_id === "string" ? data.item_id : undefined,
      data: { url: typeof data.item_id === "string" ? `/notifications?open=${encodeURIComponent(data.item_id)}` : "/notifications" },
    }),
  );
});

// The browser replaced the subscription: keep one with the same server key. The app reports it the next time it opens
// (lib/api/notifyprefs.ts refreshBrowserPush); this worker holds no sign-in to do it with.
self.addEventListener("pushsubscriptionchange", (event) => {
  const options = event.oldSubscription && event.oldSubscription.options;
  if (event.newSubscription || !options) return;
  event.waitUntil(self.registration.pushManager.subscribe(options).catch(() => undefined));
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const url = (event.notification.data && event.notification.data.url) || "/";
  event.waitUntil(
    self.clients.matchAll({ type: "window", includeUncontrolled: true }).then((wins) => {
      for (const w of wins) {
        if (new URL(w.url).origin === self.location.origin && "focus" in w) {
          w.navigate(url);
          return w.focus();
        }
      }
      return self.clients.openWindow(url);
    }),
  );
});
