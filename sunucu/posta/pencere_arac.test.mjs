// pencere_arac.test.mjs — konsoldaki sayfa (html) penceresinin araç çubuğu (2026-12-13; pencere.js cizHtml): Geri, İleri, Yenile,
// Yeni sekmede aç. pencere.js sahte DOM'da olduğu gibi çalıştırılır. Sınanan: düğmeler (Türkçe title / aria-label, klavye için
// button), yenilemenin içeriği yeni çerçeveyle baştan yüklemesi, sandbox'ın yalnız allow-scripts kalması, çerçeveden gelen iletinin
// denetimi (kaynak, köken, tür, belirteç; yalnız düğme durumu), geçmişin (history) hiç çağrılmaması, yeni sekmenin blob: değil
// yalıtılmış çerçeveli kabuk olması, çerçeve içi betiğin kendi yığını ve ekran görüntüsü penceresinin ipucu.
// Çalıştırma: node --test sunucu/posta/pencere_arac.test.mjs
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const KAYNAK = readFileSync(new URL('../pi/panel/static/pencere.js', import.meta.url), 'utf8');
const KOKEN = 'https://konsol.ornek';

// ---------------------------------------------------------------------------------------------------- sahte DOM
class Dugum {
  constructor(ad, metin) {
    this.tagName = String(ad).toUpperCase(); this.childNodes = []; this.parentNode = null; this._oz = {}; this._olay = {}; this.dataset = {}; this.style = {};
    this.className = ''; this._metin = ad === '#text' ? String(metin) : '';
    const d = this, s = () => d.className.split(' ').filter(Boolean);
    this.classList = { add: (...c) => { d.className = [...new Set([...s(), ...c])].join(' '); }, remove: (...c) => { d.className = s().filter((x) => !c.includes(x)).join(' '); },
      contains: (c) => s().includes(c), toggle: (c, z) => { const v = z === undefined ? !s().includes(c) : !!z; if (v) d.classList.add(c); else d.classList.remove(c); return v; },
      [Symbol.iterator]: () => s()[Symbol.iterator]() };
    if (ad === 'iframe') this.contentWindow = { gelen: [], postMessage(m, o) { this.gelen.push([m, o]); } };
  }
  get children() { return this.childNodes.filter((c) => c.tagName !== '#TEXT'); }
  get isConnected() { let d = this; while (d.parentNode) d = d.parentNode; return !!d._kok; }
  get textContent() { return this.tagName === '#TEXT' ? this._metin : this.childNodes.map((c) => c.textContent).join(''); }
  set textContent(v) { for (const c of this.childNodes) c.parentNode = null; this.childNodes = v === '' || v == null ? [] : [Object.assign(new Dugum('#text', v), { parentNode: this })]; }
  append(...l) { for (let n of l) { if (typeof n === 'string') n = new Dugum('#text', n); if (n.parentNode) n.remove(); n.parentNode = this; this.childNodes.push(n); } }
  prepend(...l) { for (let n of l.reverse()) { if (typeof n === 'string') n = new Dugum('#text', n); if (n.parentNode) n.remove(); n.parentNode = this; this.childNodes.unshift(n); } }
  remove() { const p = this.parentNode; if (p) { p.childNodes = p.childNodes.filter((c) => c !== this); this.parentNode = null; } }
  setAttribute(a, v) { this._oz[a] = String(v); } getAttribute(a) { return this._oz[a] ?? null; } removeAttribute(a) { delete this._oz[a]; }
  addEventListener(t, f) { (this._olay[t] ||= []).push(f); }
  olay(t, e = {}) { for (const f of this._olay[t] || []) f({ target: this, preventDefault() {}, ...e }); }
  tikla() { assert.ok(!this.disabled, 'pasif düğmeye tıklanmaz'); this.olay('click'); }
  getBoundingClientRect() { return { left: 0, top: 0, width: 100, height: 100 }; }
}
const hepsi = (k) => [k, ...k.children.flatMap(hepsi)];
const sinifli = (k, s) => hepsi(k).filter((d) => d.className.split(' ').includes(s));
const etiketli = (k, ad) => hepsi(k).filter((d) => d.tagName === ad.toUpperCase());

function ortam(ek = {}) {
  const belge = () => { const b = { head: Object.assign(new Dugum('head'), { _kok: true }), body: Object.assign(new Dugum('body'), { _kok: true }), title: '' };
    b.createElement = (ad) => new Dugum(ad); b.createElementNS = (_, ad) => new Dugum(ad); b.importNode = (d) => d; return b; };
  const document = Object.assign(belge(), { documentElement: new Dugum('html'), addEventListener() {}, querySelector: () => null });
  const acilan = [], fetchler = [], bloblar = [], tarih = [];
  const pencere = { _olay: {}, addEventListener(t, f) { (this._olay[t] ||= []).push(f); }, open: (u, h) => { const w = { document: belge(), opener: 'konsol', kapandi: false, close() { this.kapandi = true; } }; acilan.push({ u, h, w }); return pencere.openSonuc === undefined ? w : pencere.openSonuc; } };
  class SahteURL extends URL { static createObjectURL(b) { bloblar.push(b); return 'blob:' + KOKEN + '/1'; } static revokeObjectURL() {} }
  const history = new Proxy({}, { get: (_, ad) => { tarih.push(String(ad)); return () => {}; } });
  const g = { document, window: pencere, matchMedia: () => ({ matches: false }), getComputedStyle: () => ({ getPropertyValue: () => '' }), innerWidth: 1280, innerHeight: 900,
    addEventListener() {}, location: { href: KOKEN + '/', origin: KOKEN }, fetch: (...a) => { fetchler.push(a); return Promise.resolve({ ok: true, json: async () => ({}) }); },
    crypto: globalThis.crypto, setTimeout, URL: SahteURL, DOMParser: class {}, history, ...ek };
  new Function(...Object.keys(g), '"use strict";\n' + KAYNAK)(...Object.values(g));
  const ileti = (e) => { for (const f of pencere._olay.message || []) f(e); };
  return { document, P: pencere.maestroPencere, pencere, acilan, fetchler, bloblar, tarih, ileti };
}

const GOVDE = '<title>t</title><h1 id="ust">Merhaba</h1><a href="#alt">alta</a><p id="alt">alt</p>', HTML = '<!doctype html>' + GOVDE;
const CSP = '<meta http-equiv="Content-Security-Policy" content="connect-src \'none\'; form-action \'none\'; base-uri \'none\'">';
const YALITILMIS = '<!doctype html>' + CSP + GOVDE;       // çerçeveye giden belge: politika <!doctype>'ın hemen ardında, gerisi aynen
function htmlAc(o, p = {}) {
  o.P.ac({ id: 'h1', tur: 'html', html: HTML, baslik: 'Deneme', ...p });
  const kok = sinifli(o.document.body, 'mp-t-html')[0], bas = sinifli(kok, 'mp-bas')[0], gov = sinifli(kok, 'mp-govde')[0];
  const dugmeler = sinifli(bas, 'mp-arac')[0].children;
  return { kok, bas, gov, d: Object.fromEntries(dugmeler.map((b) => [b.getAttribute('aria-label'), b])), dugmeler, f: () => etiketli(gov, 'iframe')[0] };
}
const belirtec = (f) => /const B="([0-9a-f]{24})"/.exec(f.srcdoc)[1];
const durumIletisi = (f, ek = {}) => ({ data: { tur: 'maestro-cerceve', belirtec: belirtec(f), olay: 'durum', geri: true, ileri: true }, source: f.contentWindow, origin: 'null', ...ek });

// ---------------------------------------------------------------------------------------------------- sınamalar
test('araç çubuğu: dört düğme başlıkta, Türkçe title ve aria-label, klavyeyle erişilir (button), başta Geri / İleri pasif', () => {
  const o = ortam(), w = htmlAc(o);
  assert.deepEqual(w.dugmeler.map((b) => [b.tagName, b.type, b.getAttribute('aria-label'), b.title, b.textContent]),
    [['BUTTON', 'button', 'Geri', 'Geri', '←'], ['BUTTON', 'button', 'İleri', 'İleri', '→'], ['BUTTON', 'button', 'Yenile', 'Yenile', '↻'], ['BUTTON', 'button', 'Yeni sekmede aç', 'Yeni sekmede aç', '↗']]);
  const sira = w.bas.children.map((c) => c.className || c.textContent);
  assert.deepEqual(sira, ['mp-tur', 'mp-ad', 'mp-arac', '▢', 'kapat'], 'araçlar başlıkta, büyüt / kapat düğmelerinden önce');
  assert.equal(w.d.Geri.disabled, true); assert.equal(w.d['İleri'].disabled, true);
  assert.equal(w.d.Yenile.disabled, undefined); assert.equal(w.d['Yeni sekmede aç'].disabled, undefined);
});

test('çerçeve: sandbox yalnız allow-scripts, içerik aynen ve sonunda çerçeve betiği; yüklenince belirteçsiz yoklama', () => {
  const o = ortam(), w = htmlAc(o), f = w.f();
  assert.equal(f.getAttribute('sandbox'), 'allow-scripts');
  assert.equal(f.referrerPolicy, 'no-referrer');
  assert.ok(f.srcdoc.startsWith(YALITILMIS), 'içerik başta, değişmeden (doctype yerinde), politikasıyla');
  assert.match(f.srcdoc.slice(YALITILMIS.length), /^<script>[\s\S]*<\/script>$/);
  assert.ok(f.srcdoc.includes(JSON.stringify(KOKEN)), 'betik iletiyi yalnız konsolun kökenine yollar');
  f.olay('load');
  assert.deepEqual(f.contentWindow.gelen, [[{ tur: 'maestro-cerceve', komut: 'yokla' }, '*']], 'yoklama belirteç taşımaz');
});

test('çerçeveden gelen durum: yalnız doğru kaynak, köken, tür ve belirteç; yalnız düğme durumu değişir', () => {
  const o = ortam(), w = htmlAc(o), f = w.f(), { Geri, ['İleri']: Ileri } = w.d;
  const kotu = [durumIletisi(f, { source: {} }), durumIletisi(f, { origin: KOKEN }), durumIletisi(f, { origin: 'https://kotu.ornek' }),
    { ...durumIletisi(f), data: { ...durumIletisi(f).data, belirtec: 'f'.repeat(24) } }, { ...durumIletisi(f), data: { ...durumIletisi(f).data, tur: 'baska' } },
    { ...durumIletisi(f), data: { ...durumIletisi(f).data, olay: 'komut', komut: 'kapat', calistir: 'fetch("/api/onay")' } },
    { ...durumIletisi(f), data: 'maestro-cerceve durum' }, { ...durumIletisi(f), data: null }];
  for (const e of kotu) { o.ileti(e); assert.equal(Geri.disabled, true, JSON.stringify(e.data)); assert.equal(Ileri.disabled, true); }
  o.ileti({ ...durumIletisi(f), data: { ...durumIletisi(f).data, geri: 'true', ileri: 1 } });
  assert.equal(Geri.disabled, true, 'yalnız gerçek true'); assert.equal(Ileri.disabled, true);
  o.ileti(durumIletisi(f, { data: { ...durumIletisi(f).data, ileri: false } }));
  assert.equal(Geri.disabled, false); assert.equal(Ileri.disabled, true);
  assert.deepEqual([o.fetchler, o.acilan, o.tarih], [[], [], []], 'çerçevenin iletisi panelde hiçbir iş yaptırmaz');
  Geri.tikla();
  assert.deepEqual(f.contentWindow.gelen.at(-1), [{ tur: 'maestro-cerceve', belirtec: belirtec(f), komut: 'geri' }, '*']);
  assert.deepEqual(o.tarih, [], 'history hiç çağrılmaz');
  f.olay('load');                                         // çerçeve başka bir belgeye gitti: düğmeler pasif, yanıt gelmezse öyle kalır
  assert.equal(Geri.disabled, true); assert.equal(Ileri.disabled, true);
});

test('Yenile: içeriği yeni çerçeveyle baştan yükler; sandbox aynı, belirteç yeni, eski çerçevenin iletisi yok sayılır', () => {
  const o = ortam(), w = htmlAc(o), eski = w.f(), eskiB = belirtec(eski);
  o.ileti(durumIletisi(eski));
  assert.equal(w.d.Geri.disabled, false);
  w.d.Yenile.tikla();
  const yeni = w.f();
  assert.notEqual(yeni, eski); assert.equal(eski.isConnected, false); assert.equal(etiketli(w.gov, 'iframe').length, 1);
  assert.equal(yeni.getAttribute('sandbox'), 'allow-scripts');
  assert.ok(yeni.srcdoc.startsWith(YALITILMIS)); assert.notEqual(belirtec(yeni), eskiB);
  assert.equal(w.d.Geri.disabled, true, 'yenilenince düğmeler baştan pasif');
  o.ileti(durumIletisi(eski)); o.ileti({ ...durumIletisi(yeni), source: eski.contentWindow });
  assert.equal(w.d.Geri.disabled, true, 'eski çerçeve düğmeleri açamaz');
  o.ileti(durumIletisi(yeni));
  assert.equal(w.d.Geri.disabled, false);
});

test('Yeni sekmede aç: panelin kaynağında boş kabuk + aynı yalıtılmış çerçeve; blob: / data: yok, opener kesilir', () => {
  const o = ortam(), w = htmlAc(o);
  w.d['Yeni sekmede aç'].tikla();
  assert.equal(o.acilan.length, 1);
  const { u, h, w: yeni } = o.acilan[0];
  assert.deepEqual([u, h], ['', '_blank']);
  assert.equal(yeni.opener, null);
  const f = etiketli(yeni.document.body, 'iframe');
  assert.equal(f.length, 1);
  assert.equal(f[0].getAttribute('sandbox'), 'allow-scripts');
  assert.equal(f[0].srcdoc, YALITILMIS, 'içerik yalnız yalıtılmış çerçevede, aynı politikayla; kabuğa HTML yazılmaz');
  assert.equal(yeni.document.title, 'Deneme');
  assert.deepEqual(o.bloblar, []);
  assert.equal(etiketli(yeni.document.body, 'script').length + etiketli(yeni.document.head, 'script').length, 0);
  const o2 = ortam(), w2 = htmlAc(o2);
  o2.pencere.openSonuc = null;                            // açılır pencere engellendi
  w2.d['Yeni sekmede aç'].tikla();
  assert.match(w2.d['Yeni sekmede aç'].title, /açılamadı/);
});

test('kaynak: sandbox izni genişlemez, geçmiş çağrılmaz, blob adresi html penceresinde yok', () => {
  assert.doesNotMatch(KAYNAK, /allow-same-origin|allow-top-navigation|allow-popups|allow-forms/);
  assert.doesNotMatch(KAYNAK, /history\.(back|go|forward)\s*\(/);
  const bolum = KAYNAK.slice(KAYNAK.indexOf("const CERCEVE_TUR"), KAYNAK.indexOf('// ---------- TV ikinci aşama'));
  assert.ok(bolum.length > 500);
  assert.doesNotMatch(bolum, /createObjectURL|blob:|data:text|document\.write|innerHTML/);
  assert.equal((KAYNAK.match(/setAttribute\('sandbox', '([^']*)'\)/g) || []).length, 2);
  for (const m of KAYNAK.matchAll(/setAttribute\('sandbox', '([^']*)'\)/g)) assert.equal(m[1], 'allow-scripts');
});

test('çerçeve içi betik: kendi yığını, location.replace ile gider, history yok; yalnız konsol kökenine ve doğru belirteçle', () => {
  const o = ortam(), f = htmlAc(o).f(), B = belirtec(f), kod = /<script>([\s\S]*)<\/script>$/.exec(f.srcdoc)[1];
  const c = { hash: '', giden: [], degisim: [], dinle: {} };
  const ates = (t, e) => { for (const g of c.dinle[t] || []) g(e); };
  const location = { get hash() { return c.hash; }, get href() { return 'about:srcdoc' + c.hash; },
    replace(u) {                                          // srcdoc'ta göreli "#x" panelin taban adresine çözülür: yalnız mutlak srcdoc adresi
      c.degisim.push(u); assert.ok(u.startsWith('about:srcdoc#'), 'mutlak srcdoc adresi bekleniyordu: ' + u);
      const h = u.slice('about:srcdoc'.length), y = h === '#' ? '' : h; if (y !== c.hash) { c.hash = y; ates('hashchange', {}); } } };
  const parent = { postMessage(m, k) { c.giden.push([m, k]); } };
  new Function('location', 'parent', 'addEventListener', 'history', '"use strict";' + kod)(location, parent, (t, g) => (c.dinle[t] ||= []).push(g),
    new Proxy({}, { get: () => assert.fail('history kullanılmamalı') }));
  const son = () => { const [m, k] = c.giden.at(-1); assert.equal(k, KOKEN); assert.equal(m.belirtec, B); return [m.geri, m.ileri]; };
  const komut = (k, ek = {}) => ates('message', { data: { tur: 'maestro-cerceve', belirtec: B, komut: k }, source: parent, origin: KOKEN, ...ek });
  c.hash = '#alt'; ates('hashchange', {});                 // sayfa içi bağlantı
  assert.deepEqual(son(), [true, false]);
  c.hash = '#ust'; ates('hashchange', {});
  komut('geri'); assert.equal(c.hash, '#alt'); assert.deepEqual(son(), [true, true]);
  komut('geri'); assert.equal(c.hash, ''); assert.deepEqual(son(), [false, true]);
  komut('ileri'); assert.equal(c.hash, '#alt'); assert.deepEqual(son(), [true, true]);
  assert.deepEqual(c.degisim, ['about:srcdoc#alt', 'about:srcdoc#', 'about:srcdoc#alt'], 'gezinme yalnız location.replace, mutlak adresle');
  const n = c.giden.length;
  komut('geri', { origin: 'https://kotu.ornek' }); komut('geri', { source: {} });
  ates('message', { data: { tur: 'maestro-cerceve', belirtec: 'x', komut: 'geri' }, source: parent, origin: KOKEN });
  assert.equal(c.hash, '#alt'); assert.equal(c.giden.length, n, 'yanlış köken / kaynak / belirteç yok sayılır');
  ates('message', { data: { tur: 'maestro-cerceve', komut: 'yokla' }, source: parent, origin: KOKEN });
  assert.equal(c.giden.length, n + 1, 'yoklamaya durum');
});

test('çerçeve içi betik: sayfa içi bağlantı tıklaması yakalanır (srcdoc\'ta "#x" panelin adresine çözülür); öbür bağlantılara dokunulmaz', () => {
  const o = ortam(), f = htmlAc(o).f(), B = belirtec(f), kod = /<script>([\s\S]*)<\/script>$/.exec(f.srcdoc)[1];
  assert.match(kod, /addEventListener\("click"/); assert.match(kod, /preventDefault\(\)/);
  const c = { hash: '', giden: [], degisim: [], dinle: {} };
  const ates = (t, e) => { for (const g of c.dinle[t] || []) g(e); };
  const location = { get hash() { return c.hash; }, get href() { return 'about:srcdoc' + c.hash; },
    replace(u) { c.degisim.push(u); assert.ok(u.startsWith('about:srcdoc#'), 'mutlak srcdoc adresi bekleniyordu: ' + u);
      const h = u.slice('about:srcdoc'.length), y = h === '#' ? '' : h; if (y !== c.hash) { c.hash = y; ates('hashchange', {}); } } };
  const parent = { postMessage(m, k) { c.giden.push([m, k]); } };
  new Function('location', 'parent', 'addEventListener', 'history', '"use strict";' + kod)(location, parent, (t, g) => (c.dinle[t] ||= []).push(g),
    new Proxy({}, { get: () => assert.fail('history kullanılmamalı') }));
  const son = () => { const [m, k] = c.giden.at(-1); assert.equal(k, KOKEN); assert.equal(m.belirtec, B); return [m.geri, m.ileri]; };
  const komut = (k) => ates('message', { data: { tur: 'maestro-cerceve', belirtec: B, komut: k }, source: parent, origin: KOKEN });
  const baglanti = (oz, etiket = 'a') => ({ tagName: etiket.toUpperCase(), getAttribute: (a) => (a in oz ? oz[a] : null), hasAttribute: (a) => a in oz });
  const tikla = (a, ek = {}) => {                         // tıklanan öğe bağlantının içindeki bir yazı (span) olabilir
    const e = { target: { closest: (s) => (s === 'a[href],area[href]' && a && 'href' in a.oz ? a.el : null) }, button: 0, metaKey: false, ctrlKey: false,
      shiftKey: false, altKey: false, defaultPrevented: false, preventDefault() { this.defaultPrevented = true; }, ...ek };
    const once = c.degisim.length; ates('click', e); return { engellendi: e.defaultPrevented, gidilen: c.degisim.slice(once) };
  };
  const a = (oz, etiket) => ({ oz, el: baglanti(oz, etiket) });
  assert.deepEqual(tikla(a({ href: '#iki' })), { engellendi: true, gidilen: ['about:srcdoc#iki'] });
  assert.equal(c.hash, '#iki'); assert.deepEqual(son(), [true, false], 'durum: geri açık');
  const n = c.giden.length;
  assert.deepEqual(tikla(a({ href: '#iki' })), { engellendi: true, gidilen: ['about:srcdoc#iki'] }, 'aynı çapaya yeniden: yine gidilir (kaydırma)');
  assert.equal(c.giden.length, n, 'hash değişmedi: yığın büyümez, durum yeniden yollanmaz');
  komut('geri'); assert.equal(c.hash, ''); assert.deepEqual(son(), [false, true], 'yığın tam 2 öğe: bir Geri başa döner');
  komut('ileri'); assert.equal(c.hash, '#iki'); assert.deepEqual(son(), [true, false]);
  for (const [oz, ek, ad] of [[{ href: 'https://ornek.com/' }, {}, 'dış site'], [{ href: 'sayfa2.html#iki' }, {}, 'göreli yol'],
    [{ href: '#iki', target: '_blank' }, {}, 'target'], [{ href: '#iki', target: '_self' }, {}, 'target (her değer)'], [{ href: '#iki', download: '' }, {}, 'download'],
    [{ href: '#iki' }, { ctrlKey: true }, 'Ctrl'], [{ href: '#iki' }, { metaKey: true }, 'Meta'], [{ href: '#iki' }, { shiftKey: true }, 'Shift'],
    [{ href: '#iki' }, { altKey: true }, 'Alt'], [{ href: '#iki' }, { button: 1 }, 'orta düğme'], [{ href: '#iki' }, { defaultPrevented: true }, 'sayfa kendisi engellemiş'],
    [{ name: 'capa' }, {}, 'href yok'], [{ href: '' }, {}, 'boş href']]) {
    const r = tikla(a(oz), ek);
    assert.deepEqual(r.gidilen, [], ad); assert.equal(r.engellendi, !!ek.defaultPrevented, ad + ': dokunulmaz');
  }
  assert.deepEqual(tikla(a({ href: '#' })).gidilen, ['about:srcdoc#'], '"#": başa'); assert.equal(c.hash, '');
  assert.deepEqual(tikla(a({ href: '#top' })).gidilen, ['about:srcdoc#top'], '"#top": tarayıcı başa kaydırır');
  assert.deepEqual(tikla(a({ href: '#bolge' }, 'area')).gidilen, ['about:srcdoc#bolge'], 'area[href]');
  assert.deepEqual(tikla(null).gidilen, [], 'bağlantı dışı tıklama');
});

test('ekran görüntüsü penceresi (maestro-goster sayfa: gorsel + baglanti): araç çubuğu yok, ipucu var; öbür türlerde araç yok', () => {
  const o = ortam();
  o.P.ac({ id: 'g1', tur: 'gorsel', kaynak: '/gelen/tarayici-1.png', baglanti: 'https://ornek.com/', baslik: 'Örnek' });
  const kok = sinifli(o.document.body, 'mp-t-gorsel')[0];
  assert.equal(sinifli(kok, 'mp-arac').length, 0);
  const alt = sinifli(kok, 'mp-alt')[0];
  assert.deepEqual(alt.children.map((c) => c.textContent), ['ekran görüntüsü', 'kaynağı aç ↗', 'yeni sekmede aç']);
  assert.match(sinifli(alt, 'mp-ipucu')[0].title, /ekran görüntüsü/);
  o.P.ac({ id: 'g2', tur: 'gorsel', kaynak: '/gelen/resim.png', baslik: 'Resim' });
  assert.equal(sinifli(sinifli(o.document.body, 'mp-t-gorsel').find((k) => k.dataset.id === 'g2'), 'mp-ipucu').length, 0, 'sıradan görselde ipucu yok');
  o.P.ac({ id: 't1', tur: 'tablo', sutunlar: ['a'], satirlar: [[1]] });
  assert.equal(sinifli(sinifli(o.document.body, 'mp-t-tablo')[0], 'mp-arac').length, 0);
});

test('yalitCsp: politika sayfadaki her şeyden önce gelir; <!doctype> yerinde kalır', () => {
  const y = new Function(KAYNAK.slice(KAYNAK.indexOf('const SAYFA_CSP'), KAYNAK.indexOf('const CERCEVE_TUR')) + '\nreturn yalitCsp;')();
  for (const bas of ['<!doctype html>', '<!DOCTYPE HTML PUBLIC "-//W3C//DTD HTML 4.01//EN">', '\n  <!doctype html>', '<!-- not -->\n<!doctype html>', '<!--a--><!--b--!> <!doctype html>', '<!----><!doctype html>'])
    assert.equal(y(bas + '<p>x</p>'), bas + CSP + '<p>x</p>', bas);
  // Emin olunamayan ya da doctype'sız başlangıç: en başa. Yorum gibi görünen ama tarayıcının erken bitirdiği parça politikanın önüne betik sokamaz.
  for (const h of ['', '<p>x</p>', '<html><head><script>1</script>', '<script>1</script><!doctype html>', '<!--><script>1</script>--><!doctype html>', '<!---><script>1</script>--><!doctype html>',
    '<!--a--><script>1</script><!--b--><!doctype html>', '<!--a--!><script>1</script>--><!doctype html>', '\u00a0<!doctype html>', '\ufeff<!doctype html>', '<!-- bitmeyen <!doctype html>', '<!doctype html'])
    assert.equal(y(h), CSP + h, h);
  assert.equal(y(null), CSP);
  assert.equal((KAYNAK.match(/\.srcdoc = /g) || []).length, 2); assert.equal((KAYNAK.match(/\.srcdoc = yalitCsp\(html\)/g) || []).length, 2, 'iki çerçeve de politikalı');
});

// ---------------------------------------------------------------------------------------------------- formül (MathML süzgeci)
const MML = 'http://www.w3.org/1998/Math/MathML', XHTML = 'http://www.w3.org/1999/xhtml', SVGAD = 'http://www.w3.org/2000/svg';
const og = (ad, oz = {}, ns = MML) => Object.assign(new Dugum(ad), { localName: ad, namespaceURI: ns, attributes: Object.entries(oz).map(([name, value]) => ({ name, value })) });
function ayristirici(ogeler) {                            // DOMParser yerine: belge = html, head, body + verilen öğeler (belge sırası)
  return class { parseFromString() { const k = ['html', 'head', 'body'].map((a) => og(a, {}, XHTML)); return { documentElement: k[0], head: k[1], body: k[2], querySelectorAll: () => [...k, ...ogeler] }; } };
}
function formulCiz(ogeler, latex = '\\text{x}') {
  const o = ortam({ DOMParser: ayristirici(ogeler) });
  o.P.ac({ id: 'f1', tur: 'formul', formuller: [{ latex, mathml: '<math>…</math>' }] });
  const k = sinifli(o.document.body, 'mp-formul')[0];
  return { ham: sinifli(k, 'ham').map((d) => d.textContent), math: etiketli(k, 'math') };
}
test('formül: yalnız MathML ad alanı ve izinli öznitelik; uymayan formül ham LaTeX olarak yazılır', () => {
  const iyi = formulCiz([og('math', { xmlns: MML, display: 'inline' }), og('mrow'), og('mo', { form: 'prefix', stretchy: 'false', fence: 'true' }), og('mstyle', { mathcolor: 'red', displaystyle: 'true', scriptlevel: '0' }), og('mtable', { columnalign: 'left', rowlines: 'solid' })]);
  assert.equal(iyi.math.length, 1); assert.deepEqual(iyi.ham, []); assert.equal(iyi.math[0].getAttribute('display'), 'block');
  const kotu = {
    'HTML düğmesi (form bağı)': [og('math'), og('mtext'), og('button', { form: 'otoSureForm' }, XHTML)], 'label': [og('math'), og('mtext'), og('label', { for: 'x' }, XHTML)],
    'meta refresh': [og('math'), og('mtext'), og('meta', { 'http-equiv': 'refresh', content: '0;url=https://a.ornek' }, XHTML)], 'video poster': [og('math'), og('mtext'), og('video', { poster: 'https://a.ornek/x.png' }, XHTML)],
    'svg': [og('math'), og('annotation-xml', {}), og('svg', {}, SVGAD)], 'math dışına taşan HTML': [og('math'), og('mi'), og('b', {}, XHTML)], 'math ilk değil': [og('p', {}, XHTML), og('math')],
    'form mo dışında': [og('math'), og('mi', { form: 'prefix' })], 'form değeri': [og('math'), og('mo', { form: 'otoSureForm' })],
    'olay': [og('math', { onclick: 'x()' })], 'href': [og('math'), og('mrow', { href: 'javascript:1' })], 'xlink:href': [og('math'), og('mrow', { 'xlink:href': '#' })], 'style': [og('math'), og('mi', { style: 'position:fixed' })],
    'id': [og('math'), og('mi', { id: 'izin' })], 'class': [og('math'), og('mi', { class: 'kapat' })], 'boş': [],
  };
  for (const [ad, l] of Object.entries(kotu)) assert.deepEqual(formulCiz(l, 'a^2'), { ham: ['a^2'], math: [] }, ad);
});
test('formül: dönüştürücünün gerçek çıktısındaki öğe ve öznitelikler geçer', () => {       // latex2mathml ile 15 formülden toplandı
  const GERCEK = ['math@display=inline', `math@xmlns=${MML}`, 'menclose@notation=box', 'mfrac@linethickness=0', 'mo@accent=true', 'mo@fence=true', 'mo@form=postfix', 'mo@form=prefix',
    'mo@maxsize=2.047em', 'mo@minsize=2.047em', 'mo@stretchy=false', 'mover@accent=true', 'mspace@linebreak=newline', 'mspace@width=0.167em', 'mstyle@mathcolor=red', 'mtd@columnalign=left'];
  for (const x of GERCEK) {
    const [, ad, oz, deger] = x.match(/^(\w+)@(\w+)=(.*)$/);
    const l = ad === 'math' ? [og('math', { [oz]: deger })] : [og('math'), og(ad, { [oz]: deger })];
    assert.equal(formulCiz(l).math.length, 1, x);
  }
});
test('formül süzgeci konsolda ve televizyonda aynı metindir', () => {
  const TV = readFileSync(new URL('../pi/panel/static/tv.js', import.meta.url), 'utf8');
  const al = (k) => { const i = k.indexOf('// Formül süzgeci'); assert.ok(i > 0); return k.slice(i, k.indexOf('function cizFormul', i)); };
  assert.equal(al(TV), al(KAYNAK));
  for (const k of [TV, KAYNAK]) { assert.equal((k.match(/new DOMParser/g) || []).length, 1); assert.equal((k.match(/mathmlDugum\(f\.mathml\)/g) || []).length, 1); }
});
