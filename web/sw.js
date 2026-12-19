// Service worker del visor: permite instalar la app y abrirla sin conexión.
// Siempre intenta primero la red (para mostrar el boletín más reciente) y, si no hay
// conexión, usa la última copia guardada. Las imágenes de la UCO no se guardan.
const CACHE = 'boletin-uco-v1';
const BASE = ['./', 'index.html', 'boletines.json', 'eventos.json', 'manifest.webmanifest',
  'icono-192.png', 'icono-512.png', 'favicon.png'];

self.addEventListener('install', e => {
  e.waitUntil(caches.open(CACHE).then(c => c.addAll(BASE)).then(() => self.skipWaiting()));
});

self.addEventListener('activate', e => {
  e.waitUntil(caches.keys()
    .then(ks => Promise.all(ks.filter(k => k !== CACHE).map(k => caches.delete(k))))
    .then(() => self.clients.claim()));
});

self.addEventListener('fetch', e => {
  const url = new URL(e.request.url);
  if (e.request.method !== 'GET' || url.origin !== location.origin) return;
  e.respondWith(
    fetch(e.request, {cache: 'no-cache'})
      .then(r => {
        if (r.ok) { const copia = r.clone(); caches.open(CACHE).then(c => c.put(e.request, copia)); }
        return r;
      })
      .catch(() => caches.match(e.request, {ignoreSearch: true}).then(r => r || caches.match('index.html')))
  );
});
