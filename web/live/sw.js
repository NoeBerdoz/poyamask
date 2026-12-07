// The earlier prototype page registered a service worker at /sw.js. The page served now has none:
// this one deletes the prototype's page cache and unregisters itself. The model files, kept by
// the worker in their own cache after their SHA-256 check, stay.
//
// Part of NoeBerdoz/poyamask#148.

self.addEventListener('install', () => self.skipWaiting());

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) => Promise.all(keys.filter((key) => key.startsWith('pii-page-')).map((key) => caches.delete(key))))
      .then(() => self.registration.unregister()),
  );
});
