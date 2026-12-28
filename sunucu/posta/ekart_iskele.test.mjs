// ekart_iskele.test.mjs — eylem kartlarının arayüz iskelesi (etkileşimli sohbet 2. aşama, paket 2A; 2026-12-14): konsol.js köprüleri
// (maestro-ekart, maestro-balon, KART rozeti; masada yok), index.html modül satırları, ekart.js'in kart çizimi (yalnız textContent,
// bilinmeyen tür genel karta düşer ve sayfayı bozmaz, ekle / güncelle / uzlaştır; 2B'den beri düğmeli: tıklama ve yanıt isteği
// ekart_sayfa.test.mjs'te), masa kipinde modüllerin dinlememesi (akilli.js davranışı akilli.test.mjs'te). node --test ekart_iskele.test.mjs
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { execFileSync } from 'node:child_process';

const KOK = new URL('../pi/panel/static/', import.meta.url);
const oku = (ad) => readFileSync(new URL(ad, KOK), 'utf8');
const yorumsuz = (s) => s.replace(/\/\*[\s\S]*?\*\//g, '').replace(/(^|[^:'"`\\])\/\/[^\n]*/g, '$1');

// ---------------------------------------------------------------------------------------------------- sahte DOM
class Dugum {
  constructor(ad, metin) {
    this.tagName = ad; this.childNodes = []; this.parentNode = null; this._oz = {}; this.dataset = {}; this.className = ''; this.scrollTop = 0;
    if (ad === '#text') this._metin = String(metin);
  }
  get children() { return this.childNodes.filter((c) => c.tagName !== '#text'); }
  get textContent() { return this.tagName === '#text' ? this._metin : this.childNodes.map((c) => c.textContent).join(''); }
  set textContent(v) { for (const c of this.childNodes) c.parentNode = null; this.childNodes = v === '' || v == null ? [] : [Object.assign(new Dugum('#text', v), { parentNode: this })]; }
  get isConnected() { let d = this; while (d.parentNode) d = d.parentNode; return d._bagli === true; }
  get scrollHeight() { return 1000; }
  set innerHTML(v) { throw new Error('innerHTML kullanıldı: ' + v); }
  append(...l) { for (let n of l) { if (typeof n === 'string') n = new Dugum('#text', n); if (n.parentNode) n.remove(); n.parentNode = this; this.childNodes.push(n); } }
  remove() { const p = this.parentNode; if (p) { p.childNodes = p.childNodes.filter((c) => c !== this); this.parentNode = null; } }
  setAttribute(a, v) { this._oz[a] = String(v); } getAttribute(a) { return this._oz[a] ?? null; }
  addEventListener() {}                                     // 2B: kart düğmeleri (tıklama ekart_sayfa.test.mjs'te sınanır)
  querySelectorAll(s) {
    const sinif = s.startsWith('.') ? s.slice(1) : null; const l = [];
    const gez = (d) => { for (const c of d.children) { if (sinif ? c.className.split(' ').includes(sinif) : c.tagName === s) l.push(c); gez(c); } };
    gez(this); return l;
  }
}
const sinifli = (kok, s) => kok.querySelectorAll('.' + s);
function sayfa(masa = false) {
  const akis = new Dugum('div'); akis._bagli = true;
  globalThis.document = { documentElement: { dataset: masa ? { masa: '1' } : {} }, head: new Dugum('head'),
    createElement: (ad) => new Dugum(ad), createTextNode: (m) => new Dugum('#text', m), getElementById: (id) => (id === 'akis' ? akis : null) };
  globalThis.window = new EventTarget();
  if (typeof globalThis.CustomEvent !== 'function') globalThis.CustomEvent = class extends Event { constructor(t, o) { super(t); this.detail = o && o.detail; } };
  return akis;
}
const yay = (ad, detail) => window.dispatchEvent(new CustomEvent(ad, { detail }));
const KART = { id: 'K-12', an: '9f3a1c2e', tur: 'secim', durum: 'acik', zaman: 1765700000, bitis: 1765703600, yanit: null,
  icerik: { soru: 'Kalan 40 kayıt ne olsun?', secenekler: [{ e: 'Sil', a: 'geri alınamaz' }, { e: 'Arşivle' }, { e: 'Dokunma' }], oner: 2, coklu: false } };

// ---------------------------------------------------------------------------------------------------- kaynak: köprüler ve modül satırları
test('konsol.js köprüleri: maestro-ekart, KART rozeti, maestro-balon (masada yok), durağan içe aktarım yok', () => {
  const k = oku('konsol.js');
  assert.match(k, /case 'ekart': case 'ekart_liste': if \(o\.t === 'ekart' && !o\.g\) acikMsj = null; if \(!MASA\) window\.dispatchEvent\(new CustomEvent\('maestro-ekart', \{ detail: \{ \.\.\.o, gecmis: !!gecmis \} \}\)\);/,
    'oluşturma açık yanıt balonunu böler, güncelleme bölmez; olay masada yayılmaz');
  assert.match(k, /msj\('ben', o\.metin, o\.kart \? 'KART' : o\.masa \? 'MASA' : o\.slack \? 'SLACK' : icRozet\(o\.ic\) \|\| o\.sesli\)/, 'rozet yalnız panelin kullanici.kart alanından');
  assert.match(k, /function balonYay\(d\) \{ if \(!MASA && !d\._balon\) \{ d\._balon = true; window\.dispatchEvent\(new CustomEvent\('maestro-balon', \{ detail: \{ balon: d, md: d\._md \} \}\)\); \} \}/,
    'balon olayı bir kez ve masada yok');
  assert.match(k, /case 'gecmis': akis\.textContent = ''; for \(const e of o\.olaylar\) olay\(e, true\); mesgul = o\.mesgul; arayuz\(\); balonlariBitir\(\); break;/, 'geçmiş çizilince balonlar kapanır');
  assert.match(k, /cekirdekOlay\(o\.hata \? 'hata' : 'tamam'\);\n\s+balonlariBitir\(\);/, 'tur bitince balonlar kapanır');
  assert.match(k, /if \(d\._son\) balonYay\(d\);/, 'akıştaki balon çizimden sonra yayılır');
  const ice = k.match(/^import (?!\s*\().*$/gm);
  assert.deepEqual(ice.map((s) => s.match(/from '(.+)'/)[1]), ['./md.js'], 'yeni durağan içe aktarım yok (masa izin listesi)');
  assert.doesNotMatch(yorumsuz(k), /['"`]\.?\/?(?:ekart|akilli)\.js/, 'konsol.js yeni modülleri yüklemez (index.html yükler)');
});

test('konsol.js: masa kipinde erişilebilen dinamik modüller masa izin listesindedir', () => {
  const kaynak = oku('konsol.js');
  // Yalnız korumadan hemen sonraki düz ifadeleri ayır. Yeni bir blok veya dal başlarsa masada da denetlenir.
  const normalBaslangic = /^if\s*\(\s*!MASA\s*\)\s*\{([^{}]*)/m;
  const erkenDonus = /^function partiOlay\(\w+\)\s*\{\s*if\s*\(\s*MASA\s*\)\s*return\s*;[^{};]*/m;
  const normalKod = kaynak.match(normalBaslangic)?.[1] || '';
  const masaKodu = kaynak.replace(normalBaslangic, '').replace(erkenDonus, '');

  function hedefler(kod) {
    const yollar = [];
    // Her çağrı bir hedef vermeli. Hesaplanan hedefi atlamak izin denetimini etkisiz bırakır.
    const cagri = /\bimport(?:\s|\/\*[\s\S]*?\*\/|\/\/[^\n]*\n)*\(/g;
    for (const eslesme of kod.matchAll(cagri)) {
      const arguman = kod.slice(eslesme.index + eslesme[0].length);
      const hedef = /^\s*(['"`])((?:\.\.?\/|\/(?!\/))[\w./-]+)\1\s*\)/.exec(arguman);
      assert.ok(hedef, 'Dinamik modülün yolu sabit ve yerel olmalı: ' + arguman.split('\n')[0]);
      yollar.push(hedef[2]);
    }
    return yollar;
  }

  const yalnizKonsol = ['./bas-konus.js', './ek-kutuphane.js', './etiket.js'];
  assert.deepEqual(hedefler(normalKod).sort(), yalnizKonsol, 'üç modül normal kipte yüklenir');
  assert.deepEqual(hedefler(kaynak).filter((yol) => yalnizKonsol.includes(yol)).sort(), yalnizKonsol,
    'bu modüller başka yerde yüklenmez');

  const yollar = hedefler(masaKodu).map((yol) => new URL(yol, 'https://masa.invalid/konsol.js').pathname);
  if (yollar.length) {
    const sonuc = execFileSync('python3', ['-B', '-c', [
      'import json, sys',
      'from masa import http_izinli',
      'print(json.dumps([yol for yol in sys.argv[1:] if not http_izinli("GET", yol)]))',
    ].join('\n'), ...yollar], { cwd: new URL('../', KOK), encoding: 'utf8' });
    assert.deepEqual(JSON.parse(sonuc), [], 'Masa izin listesi dışında dinamik modül');
  }
});

test('index.html: iki modül satırı konsol.js\'ten önce, KART rozetinin stili (sürüm grubu: test_panel_ekart)', () => {
  const h = oku('index.html');
  const i = (s) => h.indexOf(s);
  for (const ad of ['ekart.js', 'akilli.js']) {
    assert.ok(i(`<script type="module" src="${ad}"></script>`) > 0, ad);
    assert.ok(i(`<script type="module" src="${ad}"></script>`) < i('<script type="module" src="konsol.js"></script>'), ad + ' konsol.js\'ten önce (olay dinleyicisi hazır)');
  }
  assert.match(h, /\.mikS\[data-rozet=kart\]\{/);
});

test('kaynak: HTML basmaz, servise doğrudan gitmez', () => {
  for (const ad of ['ekart.js', 'akilli.js']) {
    const s = yorumsuz(oku(ad));
    assert.doesNotMatch(s, /\.innerHTML|outerHTML|insertAdjacentHTML|\beval\(|new Function|document\.write/, ad);
    assert.doesNotMatch(s, /\/api\/v1\/|Bearer|X-Maestro-Yerel/, ad);
    assert.doesNotMatch(s, /^\s*import\s/m, ad + ' durağan içe aktarım yapmaz');
  }
});

// ---------------------------------------------------------------------------------------------------- ekart.js: genel kart
const akis = sayfa(false);
const E = await import('../pi/panel/static/ekart.js');
const kartlar = () => sinifli(akis, 'ekart');

test('oluşturma: seçim kartı (tür, soru, seçenek düğmeleri, önerilen, durum satırı); sözleşme', () => {
  yay('maestro-ekart', { t: 'ekart', k: KART, gecmis: false });
  const [d] = kartlar();
  assert.ok(d, 'kart akışa eklendi');
  assert.equal(d.dataset.id, 'K-12'); assert.equal(d.dataset.tur, 'secim'); assert.equal(d.dataset.durum, 'acik');
  assert.equal(sinifli(d, 'ekart-tur')[0].textContent, 'Maestro soruyor');
  assert.equal(sinifli(d, 'ekart-soru')[0].textContent, 'Kalan 40 kayıt ne olsun?');
  assert.deepEqual(sinifli(d, 'ekart-secenek').map((x) => x.textContent), ['Silgeri alınamaz', 'ArşivleÖnerilen', 'Dokunma']);
  assert.ok(sinifli(d, 'ekart-secenek')[1].className.includes('oner'));
  assert.equal(d.querySelectorAll('button').length, 3, '2B: seçenekler gerçek düğme (tıklama: ekart_sayfa.test.mjs)');
  assert.equal(sinifli(d, 'ekart-durum')[0].getAttribute('role'), 'status');
  assert.equal(akis.scrollTop, 1000, 'canlı kart görünür');
  const S = window.maestroEkart;
  assert.equal(typeof S.CIZICI, 'object'); assert.equal(S.al('K-12').an, '9f3a1c2e'); assert.equal(S.kartlar().length, 1); assert.equal(S.bid(), '');
});

test('güncelleme yerinde: durum, seçilen; liste uzlaştırması ve bağlantı kimliği', () => {
  yay('maestro-ekart', { t: 'ekart', g: 1, k: { ...KART, durum: 'yanitlandi', yanit: { s: [2], zaman: 1765700123, kaynak: 'konsol' } }, gecmis: false });
  assert.equal(kartlar().length, 1, 'yeni kart eklenmedi');
  const d = kartlar()[0];
  assert.equal(d.dataset.durum, 'yanitlandi');
  assert.equal(sinifli(d, 'ekart-durum')[0].textContent, 'Yanıtlandı');
  assert.ok(sinifli(d, 'ekart-secenek')[1].className.includes('secili'));
  assert.equal(sinifli(d, 'ekart-secenek')[1].getAttribute('aria-pressed'), 'true', 'seçilen işaretli (2B)');
  yay('maestro-ekart', { t: 'ekart_liste', b: '3fa9c2d1e0b7', gecmis: true, kartlar: [
    { ...KART, durum: 'yanitlandi', yanit: { s: [2], zaman: 1, kaynak: 'konsol' } },
    { ...KART, id: 'K-13', an: '00aa11bb', tur: 'oneri', icerik: { cipler: ['Kısalt'] } },
    { ...KART, id: 'K-14', an: '00aa11cc', durum: 'gecti' }] });
  assert.equal(window.maestroEkart.bid(), '3fa9c2d1e0b7');
  assert.deepEqual(kartlar().map((x) => x.dataset.id), ['K-12', 'K-13'], 'geçmişten düşmüş açık kart sona eklenir; akışta olmayan kapanmış kart eklenmez');
  akis.textContent = '';                                    // konsol.js: geçmiş yeniden çiziliyor / sohbet sıfırlandı
  yay('maestro-ekart', { t: 'ekart', g: 1, k: { ...KART, id: 'K-13', an: '00aa11bb', tur: 'oneri', durum: 'gecti', icerik: { cipler: ['Kısalt'] } } });
  assert.equal(kartlar().length, 0, 'akışta olmayan kapanmış kartın güncellemesi kart çizmez');
  yay('maestro-ekart', { t: 'ekart', k: KART, gecmis: true });
  assert.equal(kartlar().length, 1, 'geçmişten gelen oluşturma yeniden çizilir');
});

test('bilinmeyen tür ve bozuk olay sayfayı bozmaz; metin yalnız textContent', () => {
  const once = kartlar().length;
  for (const o of [null, 7, 'x', {}, { t: 'ekart' }, { t: 'ekart', k: null }, { t: 'ekart', k: { id: 'K-0', an: 'a', tur: 'secim' } },
    { t: 'ekart', k: { id: 'K-1"><img>', an: 'a', tur: 'x' } }, { t: 'ekart', k: { id: 'K-50', an: 5, tur: 'secim' } }, { t: 'ekart_liste', kartlar: 'x' }])
    assert.doesNotThrow(() => yay('maestro-ekart', o));
  assert.equal(kartlar().length, once, 'geçersiz kart çizilmez');
  const kotu = '<img src=x onerror=alert(1)>';
  yay('maestro-ekart', { t: 'ekart', k: { id: 'K-77', an: 'abcdef01', tur: 'garip_tur', durum: 'tuhaf', icerik: { soru: kotu, secenekler: 'liste değil', not: { x: 1 } } } });
  const d = kartlar().find((x) => x.dataset.id === 'K-77');
  assert.ok(d, 'bilinmeyen tür genel kartla çizilir');
  assert.equal(sinifli(d, 'ekart-tur')[0].textContent, 'Kart');
  assert.equal(sinifli(d, 'ekart-durum')[0].textContent, 'tuhaf');
  assert.equal(sinifli(d, 'ekart-soru')[0].textContent, kotu, 'HTML metin olarak kalır');
  assert.equal(d.querySelectorAll('img').length, 0);
  yay('maestro-ekart', { t: 'ekart', k: { id: 'K-78', an: 'abcdef02', tur: 'bekle', durum: 'yanitlandi', yanit: { s: [2] },
    icerik: { baslik: 'Tarayıcıda oturum açma', not: 'Pi\'de', adres: 'javascript:alert(1)' } } });
  const b = kartlar().find((x) => x.dataset.id === 'K-78');
  assert.equal(sinifli(b, 'ekart-tur')[0].textContent, 'Bekliyorum');
  assert.equal(sinifli(b, 'ekart-durum')[0].textContent, 'Vazgeçildi');
  assert.equal(b.querySelectorAll('a').length, 0, 'javascript: adresi bağlantı olmaz (2B: yalnız https)');
  assert.deepEqual(E.kartSatirlari({ tur: 'constructor', icerik: { cipler: [1, null, 'x'] }, durum: '__proto__' }).ogeler.map((o) => o.metin), ['1', '', 'x']);
  assert.equal(E.kartSatirlari(undefined).baslik, 'Kart');
});

test('dış çizici yalnız bilinmeyen türde (yerleşik türler donmuş); hata verirse genel karta düşer', () => {
  const S = window.maestroEkart;
  S.CIZICI.oneri = (k, kok) => { kok.textContent = 'özel: ' + k.icerik.cipler.join(','); };
  yay('maestro-ekart', { t: 'ekart', k: { ...KART, id: 'K-90', an: 'abcdef03', tur: 'oneri', icerik: { cipler: ['Kısalt', 'Uzat'] } } });
  assert.equal(kartlar().find((x) => x.dataset.id === 'K-90').querySelectorAll('button').length, 2, 'yerleşik oneri çizicisinin yerini alamaz');
  delete S.CIZICI.oneri;
  S.CIZICI.ozel = (k, kok) => { kok.textContent = 'özel: ' + k.icerik.cipler.join(','); };
  yay('maestro-ekart', { t: 'ekart', k: { ...KART, id: 'K-92', an: 'abcdef05', tur: 'ozel', icerik: { cipler: ['Kısalt', 'Uzat'] } } });
  assert.equal(kartlar().find((x) => x.dataset.id === 'K-92').textContent, 'özel: Kısalt,Uzat');
  S.CIZICI.ozel = () => { throw new Error('bozuk çizici'); };
  yay('maestro-ekart', { t: 'ekart', k: { ...KART, id: 'K-91', an: 'abcdef04', tur: 'ozel', icerik: { cipler: ['Kısalt'] } } });
  assert.equal(sinifli(kartlar().find((x) => x.dataset.id === 'K-91'), 'ekart-tur')[0].textContent, 'Kart');
  delete S.CIZICI.ozel;
});

test('masa kipinde modüller dinlemez ve stil eklemez', async () => {
  const masaAkis = sayfa(true);
  await import('../pi/panel/static/ekart.js?masa');
  await import('../pi/panel/static/akilli.js?masa');
  yay('maestro-ekart', { t: 'ekart', k: KART });
  assert.equal(sinifli(masaAkis, 'ekart').length, 0);
  assert.equal(document.head.childNodes.length, 0);
});
