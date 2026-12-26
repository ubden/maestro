// Maestro service worker: bildirimler + ağır dosyaların (three.js, ses algılama modeli) önbelleği.
// Sayfanın kendisi önbelleğe alınmaz: Cloudflare Access oturumu ve güncellemeler her zaman ağdan gelir.
// Dosya sürümü adrestedir (?v=): app.js three.js'i, konsol.js VAD_SURUM ile ses algılama betiklerini böyle ister. Ses kitaplığı
// yanındaki dosyaları (model, wasm) sürümsüz adresten ister; onların önbellek anahtarına aynı sürüm burada eklenir. Dosya değişince
// sürüm artırılır: yeni anahtar ağdan ("no-cache": sunucuya sorularak) dolar, aynı dosyanın eski sürümü önbellekten silinir.
const SURUM = 'maestro-v2', VAD_SURUM = '2';
self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', (e) => e.waitUntil((async () => {
  for (const k of await caches.keys()) if (k !== SURUM) await caches.delete(k);
  await self.clients.claim();
})()));
self.addEventListener('fetch', (e) => {
  const u = new URL(e.request.url);
  if (e.request.method !== 'GET' || u.origin !== location.origin) return;
  if (u.pathname !== '/three.module.min.js' && !u.pathname.startsWith('/vad/') && !u.pathname.startsWith('/mermaid-')) return;
  e.respondWith((async () => {
    if (u.pathname.startsWith('/vad/') && !u.searchParams.has('v')) u.searchParams.set('v', VAD_SURUM);
    const c = await caches.open(SURUM), h = await c.match(u.href);
    if (h) return h;
    const r = await fetch(e.request, { cache: 'no-cache' });
    if (r.ok && r.type === 'basic') {
      const kopya = r.clone();
      e.waitUntil((async () => {
        await c.put(u.href, kopya);
        for (const k of await c.keys()) if (k.url !== u.href && new URL(k.url).pathname === u.pathname) await c.delete(k);
      })().catch(() => {}));                               // yer yoksa önbelleksiz sürer
    }
    return r;
  })());
});
self.addEventListener('push', (e) => {
  let d = {};
  try { d = e.data.json(); } catch {}
  e.waitUntil((async () => {
    await self.registration.showNotification(d.baslik || 'Maestro', {
      body: d.metin || '', icon: '/pwa/ikon-192.png', badge: '/pwa/rozet-96.png', lang: 'tr',
      tag: d.etiket || 'maestro', renotify: true, requireInteraction: !!(d.onay || d.kart), data: { url: d.url || '/', id: d.id || null },
      actions: d.onay && d.id ? [{ action: 'izin', title: 'Onayla' }, { action: 'ret', title: 'Reddet' }] : [],
    });
    if (self.navigator.setAppBadge) self.navigator.setAppBadge().catch(() => {});
  })());
});
self.addEventListener('notificationclick', (e) => {
  e.notification.close();
  const { id } = e.notification.data || {};
  if (id && (e.action === 'izin' || e.action === 'ret')) {
    // Onay yalnız Cloudflare Access ile doğrulanmış istekten kabul edilir: oturum bittiyse ya da kart artık beklemiyorsa
    // sessiz kalmaz, patrona karar iletilmedi diye ayrı bir bildirim gösterilir.
    const iletilmedi = (neden) => self.registration.showNotification('Karar iletilmedi', {
      body: typeof neden === 'string' && neden ? neden.slice(0, 180) : 'Oturum doğrulanamadı ya da istek artık beklemiyor. Konsolu açıp yanıtlayın.', icon: '/pwa/ikon-192.png',
      badge: '/pwa/rozet-96.png', lang: 'tr', tag: 'maestro-onay-iletilmedi', data: { url: '/' } });
    e.waitUntil(fetch('/api/onay', {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, credentials: 'same-origin', redirect: 'manual',
      body: JSON.stringify({ id, karar: e.action }),
    }).then(async (r) => {
      const j = (await r.json().catch(() => null)) || {};
      if (!r.ok || j.tamam !== true) await iletilmedi(j.neden);
    }).catch(() => iletilmedi()));
    return;
  }
  e.waitUntil((async () => {
    const pencereler = await self.clients.matchAll({ type: 'window', includeUncontrolled: true });
    for (const p of pencereler) if (new URL(p.url).pathname === '/') return p.focus();
    return self.clients.openWindow(e.notification.data.url || '/');
  })());
});
