// sw_onbellek.test.mjs — service worker'ın ağır dosya önbelleği (static/sw.js) ve dosya sürümleri: sürüm adrestedir (?v=), sürümsüz
// istenen ses algılama dosyalarına aynı sürüm anahtarda eklenir, sürüm değişince eski kopya silinir, öbür adreslere karışılmaz.
// Çalıştırma: node --test sunucu/posta/sw_onbellek.test.mjs
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const oku = (ad) => readFileSync(new URL('../pi/panel/static/' + ad, import.meta.url), 'utf8');
const SW = oku('sw.js'), KOKEN = 'https://konsol.ornek';
const vadSurum = (k) => /VAD_SURUM = '([0-9a-z.]+)'/.exec(k)[1];

function isci(depo = new Map()) {
  const olay = {}, ag = [];
  const onbellek = (ad) => { if (!depo.has(ad)) depo.set(ad, new Map()); const m = depo.get(ad);
    return { match: async (u) => m.get(u), put: async (u, r) => { m.set(u, r); }, keys: async () => [...m.keys()].map((url) => ({ url })), delete: async (k) => m.delete(k.url) }; };
  const g = { self: { addEventListener: (t, f) => { olay[t] = f; }, skipWaiting() {}, clients: { claim: async () => {} }, registration: {} }, location: { origin: KOKEN }, URL,
    caches: { open: async (ad) => onbellek(ad), keys: async () => [...depo.keys()], delete: async (ad) => depo.delete(ad) },
    fetch: async (r, s) => { ag.push([r.url, s && s.cache]); return { ok: g.durum < 400, type: 'basic', no: ag.length, clone() { return this; } }; }, durum: 200 };
  new Function(...Object.keys(g).filter((a) => a !== 'durum'), SW)(...Object.entries(g).filter(([a]) => a !== 'durum').map(([, d]) => d));
  const iste = async (yol, method = 'GET') => { let y = null; const bekle = []; olay.fetch({ request: { url: new URL(yol, KOKEN).href, method }, respondWith: (p) => { y = p; }, waitUntil: (p) => bekle.push(p) }); const r = y && await y; await Promise.all(bekle); return r; };
  const etkin = async () => { let p; olay.activate({ waitUntil: (x) => { p = x; } }); await p; };
  return { iste, etkin, ag, depo, durum: (d) => { g.durum = d; } };
}
const anahtarlar = (i) => [...i.depo.values()].flatMap((m) => [...m.keys()]).map((u) => u.slice(KOKEN.length)).sort();

test('ses algılama dosyası: sürümsüz istek sürümlü anahtarla saklanır, ikinci istek ağa çıkmaz', async () => {
  const i = isci(), v = vadSurum(SW);
  await i.iste('/vad/silero_vad_v5.onnx'); await i.iste('/vad/silero_vad_v5.onnx'); await i.iste('/vad/bundle.min.js?v=' + v); await i.iste('/vad/bundle.min.js?v=' + v);
  assert.deepEqual(i.ag, [[KOKEN + '/vad/silero_vad_v5.onnx', 'no-cache'], [KOKEN + '/vad/bundle.min.js?v=' + v, 'no-cache']], 'ilk istek sunucuya sorularak');
  assert.deepEqual(anahtarlar(i), ['/vad/bundle.min.js?v=' + v, '/vad/silero_vad_v5.onnx?v=' + v]);
});

test('sürüm değişince yeni dosya alınır, aynı dosyanın eski sürümü silinir; öbür dosyalar kalır', async () => {
  const i = isci();
  await i.iste('/three.module.min.js?v=1'); await i.iste('/mermaid-11.17.2.min.js'); await i.iste('/three.module.min.js?v=2');
  assert.equal(i.ag.length, 3); assert.deepEqual(anahtarlar(i), ['/mermaid-11.17.2.min.js', '/three.module.min.js?v=2']);
});

test('eski önbellek etkinleşince silinir; hatalı yanıt saklanmaz; öbür adreslere ve yazma isteklerine karışılmaz', async () => {
  const i = isci(new Map([['maestro-v1', new Map([[KOKEN + '/vad/bundle.min.js', {}]])]]));
  await i.etkin(); assert.equal(i.depo.has('maestro-v1'), false);
  i.durum(500); await i.iste('/vad/bundle.min.js'); assert.deepEqual(anahtarlar(i), []);
  for (const y of ['/', '/konsol.js', '/api/durum', 'https://baska.ornek/vad/x.js']) assert.equal(await i.iste(y), null, y);
  assert.equal(await i.iste('/vad/x.js', 'POST'), null);
});

test('sürüm tek yerden: konsol.js ile sw.js aynı VAD sürümünü taşır; app.js three.js\'i sürümle ister', () => {
  const K = oku('konsol.js');
  assert.equal(vadSurum(K), vadSurum(SW));
  assert.equal((K.match(/betik\('vad\/[a-z.]+\.js\?v=' \+ VAD_SURUM\)/g) || []).length, 2); assert.doesNotMatch(K, /betik\('vad\/[^?']+'\)/);
  assert.match(oku('app.js'), /^import \* as THREE from '\.\/three\.module\.min\.js\?v=\d+';/);
});
