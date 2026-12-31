// 재방문할 때 저장해 둔 첫 화면을 바로 띄우고, 뒤에서 새 버전을 확인한다.
// 문제가 생기면 이 파일을 self.registration.unregister()만 남겨 게시하면 꺼진다.
const CACHE = 'archive-v1';
const HOME = new URL('./', self.location).href;
const assetsIn = text => [...new Set(text.match(/assets\/(?:fonts\/[\w-]+-core-\w+\.woff2|vendor\/[\w./-]+?\.(?:js|css))/g) || [])];

async function store(cache, response, text) {
  const wanted = assetsIn(text).map(p => new URL(p, HOME).href);
  await Promise.all(wanted.map(async u => { if (!await cache.match(u)) await cache.add(u); }));
  await cache.put(HOME, response);
  for (const req of await cache.keys())
    if (/\/assets\/(fonts\/[\w-]+-core-|vendor\/)/.test(req.url) && !wanted.includes(req.url)) await cache.delete(req);
}

self.addEventListener('install', event => event.waitUntil((async () => {
  const cache = await caches.open(CACHE);
  const response = await fetch(HOME, {cache: 'no-cache'});
  if (!response.ok) throw new Error('home ' + response.status);
  await store(cache, response.clone(), await response.text());
  await self.skipWaiting();
})()));

self.addEventListener('activate', event => event.waitUntil((async () => {
  for (const key of await caches.keys()) if (key.startsWith('archive-') && key !== CACHE) await caches.delete(key);
  await self.clients.claim();
})()));

async function refresh(cached, clientId) {
  const response = await fetch(HOME, {cache: 'no-cache'});
  if (!response.ok) return;
  const [fresh, old] = await Promise.all([response.clone().text(), cached.text()]);
  if (fresh === old) return;
  await store(await caches.open(CACHE), response, fresh);
  (await self.clients.get(clientId))?.postMessage('archive-updated');
}

self.addEventListener('fetch', event => {
  const {request} = event;
  if (request.method !== 'GET') return;
  const url = new URL(request.url);
  const page = url.origin + url.pathname;
  if (request.mode === 'navigate' && (page === HOME || page === HOME + 'index.html')) {
    event.respondWith((async () => {
      const cached = await (await caches.open(CACHE)).match(HOME);
      if (!cached) return fetch(request);
      event.waitUntil(refresh(cached.clone(), event.resultingClientId).catch(() => {}));
      return cached;
    })());
  } else if (page.startsWith(HOME + 'assets/fonts/') || page.startsWith(HOME + 'assets/vendor/')) {
    event.respondWith((async () => {
      const cache = await caches.open(CACHE);
      const hit = await cache.match(page);
      if (hit) return hit;
      const response = await fetch(request);
      if (response.status === 200) event.waitUntil(cache.put(page, response.clone()));
      return response;
    })());
  }
});
