// Shows the notifications that the hourly job sends, and opens the sailing when tapped.
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", e => e.waitUntil(self.clients.claim()));
self.addEventListener("push", e => {
  let d = {};
  try { d = e.data.json(); } catch {}
  e.waitUntil(self.registration.showNotification(d.title || "לוח הפלגות", {
    body: d.body || "יש עדכון בלוח ההפלגות", icon: "icon-512.png", lang: "he", dir: "rtl",
    silent: !!d.quiet, data: { url: d.url }
  }));
});
self.addEventListener("notificationclick", e => {
  e.notification.close();
  const url = (e.notification.data || {}).url || "";
  e.waitUntil(self.clients.openWindow(url.startsWith("https://sailor.co.il/") ? url : self.registration.scope));
});
