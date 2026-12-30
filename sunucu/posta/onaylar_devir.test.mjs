// onaylar_devir.test.mjs — açık Devirler panosu devir olayında kendini yeniler (2026-12-13; onaylar.js 'maestro-devir' dinleyicisi,
// köprü konsol.js + etiket.js devirDegisimOlayi). Canlıda: sohbete "↪️ Devir · ABC-227 kapandı" düştü, açık pano eski satırı
// "Şimdi başlat" / "Bırak" düğmeleriyle göstermeye devam etti; sekme yeniden seçilince düzeldi.
// onaylar.js sahte DOM'da bütünüyle yüklenir (sahte fetch; 60 sn'lik yenileme kurulmaz).
// Çalıştırma: node --test sunucu/posta/onaylar_devir.test.mjs
import { test } from 'node:test';
import assert from 'node:assert/strict';

// ---------------------------------------------------------------------------------------------------- sahte DOM (kutuphane_sayfa.test.mjs kalıbı)
class Dugum {
  constructor(ad, metin) {
    this.tagName = ad; this.childNodes = []; this.parentNode = null; this._oz = {}; this._olay = {}; this.dataset = {}; this.className = '';
    this.hidden = false; this.open = false; if (ad === '#text') this._metin = String(metin);
  }
  get children() { return this.childNodes.filter((c) => c.tagName !== '#text'); }
  get lastChild() { return this.childNodes[this.childNodes.length - 1] || null; }
  get textContent() { return this.tagName === '#text' ? this._metin : this.childNodes.map((c) => c.textContent).join(''); }
  set textContent(v) { for (const c of this.childNodes) c.parentNode = null; this.childNodes = v === '' || v == null ? [] : [Object.assign(new Dugum('#text', v), { parentNode: this })]; }
  set innerHTML(v) { this.textContent = String(v); }
  append(...l) { for (let n of l) { if (n == null) continue; if (typeof n === 'string') n = new Dugum('#text', n); if (n.parentNode) n.remove(); n.parentNode = this; this.childNodes.push(n); } }
  prepend(...l) { const eski = this.childNodes; this.childNodes = []; this.append(...l); this.childNodes.push(...eski); }
  remove() { const p = this.parentNode; if (p) { p.childNodes = p.childNodes.filter((c) => c !== this); this.parentNode = null; } }
  replaceChildren(...l) { this.textContent = ''; this.append(...l); }
  setAttribute(a, v) { this._oz[a] = String(v); } getAttribute(a) { return this._oz[a] ?? null; }
  addEventListener(t, f) { (this._olay[t] ||= []).push(f); }
  focus() {}
  showModal() { this.open = true; }
  close() { this.open = false; for (const f of this._olay.close || []) f({}); }
  hepsi() { const l = []; const gez = (d) => { for (const c of d.children) { l.push(c); gez(c); } }; gez(this); return l; }
}
const govde = new Dugum('body'), baslik = new Dugum('header');
globalThis.document = { createElement: (ad) => new Dugum(ad), head: new Dugum('head'), body: govde, documentElement: { dataset: {} }, hidden: false,
  querySelector: (s) => (s === 'header' ? baslik : null), getElementById: () => null, addEventListener() {} };
globalThis.window = new EventTarget();
globalThis.location = { hash: '', pathname: '/', search: '' };
globalThis.history = { replaceState() {} };
const gercekSetInterval = globalThis.setInterval;
globalThis.setInterval = () => 0;                            // pencerenin 60 sn'lik yenilemesi sınama sürecini açık tutmasın

const DEVIR = { gorev: 'ABC-227', gorev_url: 'https://engine.ornek.com/ABC/issues/ABC-227', ajan: 'gokhan', ajan_gorunen: 'Gökhan Demir', baslik: 'Fatura eşleme',
  durum: 'sirada', neden: '', deneme: 0, deneme_sinir: 2, son: 0, an: 1765600000, acildi: '', elle: false };
let devirler = [DEVIR], onaylar = [], planlar = [], kararYaniti = { tamam: true };
const kararlar = [];
const istekler = [];
globalThis.fetch = async (yol, secenek) => {
  yol = String(yol); istekler.push(yol);
  if (yol === '/api/ortak/onay/karar') kararlar.push(JSON.parse(secenek.body));
  const j = yol === '/api/ortak/onay?durum=acik' ? { tamam: true, onaylar, planlar }
    : yol === '/api/ortak/onay/karar' ? kararYaniti : yol === '/api/ortak/oto-onay' ? { tamam: true, kurallar: [] }
    : yol === '/api/ortak/yol' ? { tamam: true, yollar: [] } : yol === '/api/ortak/devir' ? { tamam: true, acik: false, gunluk: { n: 0, sinir: 3 }, devirler: [...devirler] }
      : { tamam: false, neden: 'bilinmeyen uç' };
  return { ok: true, status: 200, json: async () => j };
};
await import('../pi/panel/static/onaylar.js');
globalThis.setInterval = gercekSetInterval;

const bekle = (ms) => new Promise((r) => setTimeout(r, ms));
const pencere = govde.children.find((d) => d.tagName === 'dialog');
const pano = () => pencere.hepsi().find((d) => d.id === 'oyPano-devir');
const dugmeler = () => pano().hepsi().filter((d) => d.tagName === 'button').map((d) => d.textContent);
const devirIstegi = () => istekler.filter((y) => y === '/api/ortak/devir').length;
const devirOlayi = () => window.dispatchEvent(new CustomEvent('maestro-devir'));

test('açık pano: devir kapanınca liste yeniden çekilir, satır ve düğmeler kalmaz', async () => {
  window.maestroOnaylar.ac('devir');
  await bekle(30);
  assert.ok(pencere.open);
  assert.match(pano().textContent, /ABC-227/);
  assert.deepEqual(dugmeler(), ['Şimdi başlat', 'Bırak'], 'açık devrin düğmeleri');
  devirler = [];                                             // devir Ortak'ta kapandı; panel kaydı düşürdü, sohbete satır yazdı
  const once = devirIstegi();
  devirOlayi();
  await bekle(400);
  assert.equal(devirIstegi(), once + 1, 'liste yeniden çekildi (var olan yenile yolu)');
  assert.doesNotMatch(pano().textContent, /ABC-227/, 'kapanan devrin satırı kalmadı');
  assert.deepEqual(dugmeler(), [], "'Şimdi başlat' / 'Bırak' kalmadı");
  assert.match(pano().textContent, /Bekleyen devir yok/);
});

test('sahibinin bıraktığı devir listede ve sayaçta görünmez; deneme sınırıyla bırakılan kalır', async () => {
  devirler = [{ ...DEVIR, durum: 'birakildi', neden: 'sahibi bıraktı', gizli: true }];
  devirOlayi();
  await bekle(400);
  assert.doesNotMatch(pano().textContent, /ABC-227/);
  assert.match(pano().textContent, /Bekleyen devir yok/);
  devirler = [{ ...DEVIR, durum: 'birakildi', neden: '2 denemede bitmedi', gizli: false }];
  devirOlayi();
  await bekle(400);
  assert.match(pano().textContent, /ABC-227/);
});

test('art arda olaylar tek yenilemede toplanır; durum değişikliği (çalışıyor) da çizilir', async () => {
  devirler = [{ ...DEVIR, gorev: 'ABC-228', durum: 'calisiyor' }];
  const once = devirIstegi();
  devirOlayi(); devirOlayi(); devirOlayi();
  await bekle(400);
  assert.equal(devirIstegi(), once + 1);
  assert.match(pano().textContent, /ABC-228/);
  assert.match(pano().textContent, /çalışıyor/);
  assert.deepEqual(dugmeler(), [], 'çalışan oturumda düğme yok');
});

test('pencere kapalıyken olay istek yapmaz (açılınca zaten yenilenir)', async () => {
  pencere.close();
  const once = istekler.length;
  devirOlayi();
  await bekle(400);
  assert.equal(istekler.length, once);
});

test('posta kartı saatli kararı Berlin dakikasıyla iletir, planlanan kart yalnız iptal edilebilir', async () => {
  const kart = { tur: 'posta', id: 1, surum: 3, durum: 'bekliyor' };
  const alan = () => pencere.hepsi().find(d => d.id === 'oyPano-onay');
  const bul = ad => alan().hepsi().find(d => d.tagName === 'button' && d.textContent === ad);
  const tikla = ad => bul(ad)._olay.click[0]();
  const goster = async () => { window.maestroOnaylar.ac('onay'); await bekle(0); };
  for (const destek of [{}, { zamanlama_acik: false }]) {
    onaylar = [{ ...kart, ...destek }]; await goster();
    assert.ok(bul('Onayla')); assert.equal(bul('Saat seç'), undefined);
  }
  onaylar = [{ ...kart, zamanlama_acik: true }]; await goster();
  assert.ok(bul('Şimdi gönder')); await tikla('Saat seç');
  const saat = alan().hepsi().find(d => d.type === 'datetime-local');
  saat.reportValidity = () => Boolean(saat.value);
  await tikla('Gönderimi zamanla');
  assert.equal(kararlar.length, 0);
  saat.value = '2030-07-15T09:30'; await tikla('Gönderimi zamanla');
  assert.deepEqual(kararlar[0], { id: 1, surum: 3, karar: 'zamanla', gonderim_zamani: saat.value });
  onaylar = []; planlar = [{ ...kart, surum: 4, durum: 'zamanlandi', gonderim_zamani: '2030-07-15T07:30:00Z' }];
  await goster();
  assert.equal(window.maestroOnaylar.bekleyen(), 0);
  assert.match(alan().textContent, /09:30 \(Berlin\)/);
  assert.equal(bul('Şimdi gönder'), undefined); assert.equal(bul('Onayla'), undefined);
  await tikla('Zamanlamayı iptal et'); await tikla('Evet, iptal et');
  assert.deepEqual(kararlar[1], { id: 1, surum: 4, karar: 'zaman_iptal', notu: '' });
  for (const durum of ['gonderiliyor', 'teslim_belirsiz']) {
    planlar[0].durum = durum; await goster();
    assert.equal(bul('Zamanlamayı iptal et'), undefined); assert.equal(bul('Onayla'), undefined);
  }
});

test('tutmayan saat: neden kartın içinde kalır, seçilen saat kaybolmaz; kart değiştiyse soru kapanır', async () => {
  const kart = { tur: 'posta', id: 7, surum: 1, durum: 'bekliyor', zamanlama_acik: true };
  const alan = () => pencere.hepsi().find((d) => d.id === 'oyPano-onay');
  const bul = (ad) => alan().hepsi().find((d) => d.tagName === 'button' && d.textContent === ad);
  const saatKutusu = () => alan().hepsi().find((d) => d.type === 'datetime-local');
  const satir = () => pencere.hepsi().find((d) => d._oz.role === 'status' && d.className.startsWith('ag-not')).textContent;   // sekmelerin altındaki sonuç satırı
  onaylar = [{ ...kart }]; planlar = [];
  window.maestroOnaylar.ac('onay'); await bekle(0);
  await bul('Saat seç')._olay.click[0]();
  const saat = saatKutusu();
  saat.reportValidity = () => true; saat.value = '2030-07-15T09:30';
  kararYaniti = { tamam: false, degisti: true, neden: 'ek onaylı kopyada korunamıyor' };
  await bul('Gönderimi zamanla')._olay.click[0]();
  assert.match(alan().textContent, /Zamanlanmadı: ek onaylı kopyada korunamıyor/, 'neden kartın içinde');
  assert.equal(saatKutusu(), saat, 'saat kutusu ve seçim duruyor');
  assert.equal(bul('Gönderimi zamanla').disabled, false, 'yeniden denenebilir');
  assert.equal(satir(), '', 'aynı neden iki yerde yazılmaz');
  onaylar = [{ ...kart, surum: 2 }];
  await bul('Gönderimi zamanla')._olay.click[0]();
  assert.equal(saatKutusu(), undefined, 'kart yenilendi: eski sürümün sorusu kapanır');
  assert.match(satir(), /Zamanlanmadı: ek onaylı kopyada korunamıyor/);
  await bul('Saat seç')._olay.click[0]();
  const yeni = saatKutusu(); yeni.reportValidity = () => true; yeni.value = '2030-07-15T09:30';
  kararYaniti = { tamam: true, metin: 'O-7 zamanlandı' }; onaylar = [];
  await bul('Gönderimi zamanla')._olay.click[0]();
  assert.equal(satir(), 'O-7 zamanlandı');
});
