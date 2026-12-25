self.addEventListener("push", (event) => {
  const { title, body, key } = event.data.json();
  event.waitUntil(
    self.registration.showNotification(title, {
      body,
      tag: key,
      icon: "icon.png",
    }),
  );
});
self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  event.waitUntil(clients.openWindow(self.registration.scope + "#alerts"));
});
