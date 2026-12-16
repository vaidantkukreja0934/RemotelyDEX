// RemotelyDEX Service Worker — caches static shell assets only, NEVER /api/ or /ws/
const CACHE = 'rdx-shell-v104-r8';
const SHELL = ['/', '/manifest.webmanifest', '/assets/app.css', '/assets/app.js', '/assets/e2ee.js', '/assets/wall.js'];

self.addEventListener('install', ev => {
  ev.waitUntil(caches.open(CACHE).then(c => c.addAll(SHELL)).catch(() => {}));
  self.skipWaiting();
});

self.addEventListener('activate', ev => {
  ev.waitUntil(
    caches.keys().then(keys => Promise.all(keys.filter(k => k !== CACHE).map(k => caches.delete(k))))
  );
  self.clients.claim();
});

self.addEventListener('fetch', ev => {
  const url = new URL(ev.request.url);
  if (ev.request.method !== 'GET') return;
  if (url.pathname.startsWith('/api/') || url.pathname.startsWith('/ws/') || url.pathname.startsWith('/relay/') || url.pathname.startsWith('/r/')) {
    return; // Never cache API, WebSocket, or relay endpoints
  }
  ev.respondWith(
    fetch(ev.request).catch(() => caches.match(ev.request).then(r => r || caches.match('/')))
  );
});
