/* Service worker MerchandBlock.
   Volontairement minimal : AUCUNE donnée de compte (factures, clients, ventes...) n'est
   mise en cache, pour ne jamais montrer les données d'un utilisateur à un autre sur le même
   appareil. On met en cache seulement : les fichiers /static/ (CSS, JS, images) et une page
   "hors connexion" affichée quand le réseau est coupé. */
const VERSION = 'v1';
const STATIC_CACHE = 'mb-static-' + VERSION;
const OFFLINE_CACHE = 'mb-offline-' + VERSION;
const OFFLINE_URL = '/offline.html';

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(OFFLINE_CACHE)
      .then((cache) => cache.addAll([OFFLINE_URL, '/icon-192.png']))
      .then(() => self.skipWaiting())
  );
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(
        keys.filter((k) => k !== STATIC_CACHE && k !== OFFLINE_CACHE).map((k) => caches.delete(k))
      ))
      .then(() => self.clients.claim())
  );
});

self.addEventListener('fetch', (event) => {
  const req = event.request;
  if (req.method !== 'GET') return;                       // formulaires, API : jamais touchés
  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;        // CDN, Cloudflare, etc. : jamais touchés

  // Pages : réseau d'abord ; si coupé, page hors connexion (rien n'est stocké).
  if (req.mode === 'navigate') {
    event.respondWith(fetch(req).catch(() => caches.match(OFFLINE_URL)));
    return;
  }

  // Fichiers statiques : rapides depuis le cache, mis à jour en arrière-plan.
  if (url.pathname.startsWith('/static/')) {
    event.respondWith(
      caches.open(STATIC_CACHE).then((cache) =>
        cache.match(req).then((cached) => {
          const network = fetch(req).then((res) => {
            if (res.ok) cache.put(req, res.clone());
            return res;
          }).catch(() => cached);
          return cached || network;
        })
      )
    );
  }
});
