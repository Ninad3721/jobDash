// Makes the app installable. Everything comes from the network, so data and code are never stale.
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (e) => e.waitUntil(self.clients.claim()));
self.addEventListener("fetch", (e) => {
  if (e.request.mode !== "navigate") return;
  e.respondWith(fetch(e.request).catch(() => new Response(
    '<!doctype html><meta name="viewport" content="width=device-width"><title>Offline</title><body style="font:16px system-ui;padding:3rem 1.5rem"><h1>You are offline</h1><p>JobDash needs a connection to your server. Check that it is running, then reload.</p>',
    { headers: { "Content-Type": "text/html" } })));
});
