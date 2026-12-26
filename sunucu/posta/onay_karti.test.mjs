// onay_karti.test.mjs — onay kartında onaylanacak metnin tamamı görünmeden Onayla açılmaz (konsol, masa), bildirim kart bekledikçe durur.
import test from 'node:test';
import assert from 'node:assert/strict';
import vm from 'node:vm';
import { readFileSync } from 'node:fs';
import { onayMetni, onayNedenYazi, ONAY_KISA } from '../pi/panel/static/md.js';

const oku = (ad) => readFileSync(new URL('../pi/panel/static/' + ad, import.meta.url), 'utf8');
const KONSOL = oku('konsol.js');
const parca = (bas, son) => { const i = KONSOL.indexOf(bas), j = KONSOL.indexOf(son, i); assert.ok(i >= 0 && j > i, bas); return KONSOL.slice(i, j); };

class Oge {
  constructor(ad) { this.ad = ad; this.cocuk = []; this.dinle = {}; this.textContent = ''; this.className = ''; this.dataset = {}; this.isConnected = false; this.ust = null;
    const s = new Set(); this.classList = { add: (...a) => a.forEach((x) => s.add(x)), contains: (x) => s.has(x) || this.className.split(' ').includes(x), toggle: (x, v) => (v ? s.add(x) : s.delete(x)) }; }
  append(...l) { for (const x of l) { x.ust = this; x.isConnected = true; this.cocuk.push(x); } }
  replaceChildren(...l) { this.cocuk = []; this.append(...l); }
  remove() { if (this.ust) this.ust.cocuk = this.ust.cocuk.filter((x) => x !== this); this.ust = null; }
  addEventListener(t, f) { this.dinle[t] = f; }
  setAttribute() {} focus() {}
  tikla(e = { isTrusted: true }) { if (!this.disabled) this.dinle.click(e); }
  bul(f) { return this.cocuk.flatMap((x) => [...(f(x) ? [x] : []), ...x.bul(f)]); }
  querySelectorAll() { return this.bul((x) => x.ad === 'button' && x.ust.className === 'od'); }
}
const dugme = (k, metin) => k.bul((x) => x.ad === 'button' && x.textContent.startsWith(metin))[0];

function sayfa() {
  const akis = new Oge('div'), masaKutu = new Oge('div'), giden = [], zaman = [];
  const o = vm.createContext({ document: { createElement: (ad) => new Oge(ad) }, akis, asagi() {}, K: {}, onayNedenYazi, onayMetni, ONAY_KISA, giden, zaman,
    ERISIM: { yapilandirildi: true }, kararGonder: (m) => { giden.push(m); return true; }, masaYolla: (m) => { giden.push(m); return true; }, $: () => masaKutu,
    setTimeout: (f, ms) => zaman.push([f, ms]), MASA_D: { kartlar: new Map() }, MASA_EL_BEKLE_MS: 800, masaEtkinlik() {}, etiket() {}, cekirdekOlay() {},
    masaKartNot() {}, masaPostaAlanlari: () => [], masaAlan: () => new Oge('div') });
  vm.runInContext('function izinKapali() { return !ERISIM.yapilandirildi; }\n' + parca('const onaylar = new Map();', 'const ONAY_KAYNAK')
    + parca('function masaDugmeler(', '\n') + '\n' + parca('function masaKart(o)', 'function masaBekleyenKart(') + 'function masaBekleyenKart() { return 0; }\n', o);
  return { o, akis, masaKutu, giden, zaman, kart: (x) => { o.onayKarti(x); return akis.cocuk.at(-1); }, masa: (x) => { o.masaKart(x); return masaKutu.cocuk.at(-1); } };
}
const UZUN = 'echo iyi\n'.repeat(400) + 'rm -rf /srv/ornek';

test('kart metni: gosterim esastır; kesik, eksik ve görünmeyen karakter söylenir', () => {
  assert.deepEqual(onayMetni({ komut: 'ls', gosterim: 'ls\ntimeout: 5', uzunluk: 13, kesik: false }), { metin: 'ls\ntimeout: 5', uzun: false, uzunluk: 13, uyari: '' });
  const u = onayMetni({ komut: UZUN.slice(0, 3000), gosterim: UZUN, uzunluk: UZUN.length, kesik: false });
  assert.ok(u.uzun && u.metin.endsWith('rm -rf /srv/ornek') && u.uyari === '');
  assert.match(onayMetni({ gosterim: 'a'.repeat(20000), uzunluk: 45000, kesik: true }).uyari, /ilk 20\.000 karakteri.*45\.000/);
  assert.match(onayMetni({ gosterim: 'abc', uzunluk: 9 }).uyari, /tamamı 9 karakter/, 'uzunluk tutmuyorsa kesik sayılır');
  assert.equal(onayMetni({ komut: 'a'.repeat(3000) }).uyari, 'Metnin tamamı gösterilemiyor.', 'gosterim yollamayan panel');
  assert.deepEqual([onayMetni({ komut: 'ls' }).metin, onayMetni({}).metin], ['ls', '']);
  const g = onayMetni({ gosterim: 'cp a b\u202e txt.exe\u200b\r\n\tson' });
  assert.equal(g.metin, 'cp a b⟦U+202E⟧ txt.exe⟦U+200B⟧\r\n\tson');
  assert.match(g.uyari, /görünmeyen karakter/);
  assert.deepEqual(['surum', 'betik'].map(onayNedenYazi), ['güncelleme / imza', 'betiğin içeriği görülemedi']);
});

test('konsol kartı: uzun metin açılmadan Onayla kapalı, Reddet açık; kısa metinde Onayla hemen açık', () => {
  const s = sayfa(), k = s.kart({ id: 'a', arac: 'Bash', komut: UZUN.slice(0, 3000), gosterim: UZUN, uzunluk: UZUN.length });
  const pre = k.bul((x) => x.ad === 'pre')[0];
  assert.ok(dugme(k, 'Onayla').disabled && !dugme(k, 'Reddet').disabled);
  assert.ok(!pre.textContent.includes('rm -rf') && pre.textContent.endsWith(' …'));
  vm.runInContext('for (const x of onaylar.values()) if (!x.gonderildi) x.izin.disabled = izinYok(x);', s.o);
  assert.ok(dugme(k, 'Onayla').disabled, 'erişim bilgisi gelince de kapalı kalır');
  dugme(k, 'Tümünü göster').tikla();
  assert.equal(pre.textContent, UZUN);
  assert.ok(!dugme(k, 'Onayla').disabled && !dugme(k, 'Tümünü göster'));
  dugme(k, 'Onayla').tikla();
  assert.deepEqual({ ...s.giden[0] }, { t: 'onay_yanit', id: 'a', karar: 'izin' });
  assert.ok(!dugme(s.kart({ id: 'b', arac: 'Bash', komut: 'ls', gosterim: 'ls', uzunluk: 2 }), 'Onayla').disabled);
  s.o.ERISIM.yapilandirildi = false;
  const c = s.kart({ id: 'c', arac: 'Bash', komut: 'x', gosterim: UZUN, uzunluk: UZUN.length });
  dugme(c, 'Tümünü göster').tikla();
  assert.ok(dugme(c, 'Onayla').disabled, 'erişim ayarı yoksa metin görünse de kapalı');
  const oto = s.kart({ id: 'd', arac: 'Bash', oto: true, komut: 'x', gosterim: UZUN, uzunluk: UZUN.length });
  assert.ok(!dugme(oto, 'Tümünü göster') && !dugme(oto, 'Onayla'));
});

test('masa kartı: bekleme dolsa da uzun metin açılmadan Onayla kapalı; gönderilirken açılmaz', () => {
  const s = sayfa(), masa = { tur: 'izin', el: true, not: '' };
  const k = s.masa({ id: 'a', ozet: '1', arac: 'Bash', komut: 'x', gosterim: UZUN, uzunluk: UZUN.length, masa });
  s.zaman.shift()[0]();
  assert.ok(dugme(k, 'Onayla').disabled);
  dugme(k, 'Tümünü göster').tikla();
  assert.ok(!dugme(k, 'Onayla').disabled);
  dugme(k, 'Onayla').tikla({ isTrusted: false });
  assert.equal(s.giden.length, 0, 'betikle tıklama sayılmaz');
  dugme(k, 'Onayla').tikla();
  assert.ok(s.giden.length === 1 && dugme(k, 'Onayla').disabled);
  const k2 = s.masa({ id: 'b', ozet: '2', arac: 'Bash', komut: 'x', gosterim: UZUN, uzunluk: UZUN.length, masa });
  dugme(k2, 'Tümünü göster').tikla();
  assert.ok(dugme(k2, 'Onayla').disabled, 'metin açıldı, bekleme dolmadı');
  s.zaman.at(-1)[0]();
  assert.ok(!dugme(k2, 'Onayla').disabled);
});

test('bildirim: kart bekliyorsa kendiliğinden kapanmaz; reddedilen kararın nedeni yazılır', async () => {
  const isle = {}, gosterilen = []; let yanit;
  const self = { addEventListener: (t, f) => { isle[t] = f; }, navigator: {}, registration: { showNotification: async (b, s) => { gosterilen.push([b, s]); } }, location: { origin: 'https://konsol.ornek' } };
  vm.runInContext(oku('sw.js'), vm.createContext({ self, caches: {}, URL, fetch: async () => yanit, clients: {} }));
  const bekle = async (t, e) => { let p; isle[t]({ ...e, waitUntil: (x) => { p = x; } }); await p; };
  for (const [d, kalici, eylem] of [[{ onay: true, kart: true, id: 'a' }, true, 2], [{ onay: false, kart: true, id: 'a' }, true, 0], [{ metin: 'x' }, false, 0]]) {
    await bekle('push', { data: { json: () => d } });
    assert.deepEqual([gosterilen.at(-1)[1].requireInteraction, gosterilen.at(-1)[1].actions.length], [kalici, eylem]);
  }
  const tikla = () => bekle('notificationclick', { action: 'izin', notification: { close() {}, data: { id: 'a' } } });
  yanit = { ok: true, json: async () => ({ tamam: false, neden: 'Komutun tamamı bildirimde görünmüyor, konsoldan yanıtlayın' }) };
  await tikla();
  assert.match(gosterilen.at(-1)[1].body, /tamamı bildirimde görünmüyor/);
  yanit = { ok: false, json: async () => { throw new Error('html'); } };
  await tikla();
  assert.match(gosterilen.at(-1)[1].body, /Oturum doğrulanamadı/);
  const n = gosterilen.length; yanit = { ok: true, json: async () => ({ tamam: true }) };
  await tikla();
  assert.equal(gosterilen.length, n);
});
