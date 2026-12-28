// gorevler_sayfa.test.mjs — Görevler paneli (etkileşimli sohbet 3. aşama, Paket D; 2026-12-14): static/gorevler.js + konsol.js köprüsü.
// Sahte DOM ve sahte fetch:
//   saf        gruplar ve sıralama, düğme tablosu (panelin gd.SOZ_GECERLI / GECIS'iyle karşılaştırılır), metinler, rota, söz gövdesi
//   panel      boşken yer kaplamaz; gruplar, kart alanları ("2/4 adım", bayat rozeti, çalışan koşular; yüzde yok); ayrıntı (adımlar, alt
//              görev, bağlar, geçmiş); ‹ 1/3 › ve ok tuşları; rota (#gorev/G-n, bilinmeyen kimlik, arşiv, başka adres)
//   düğmeler   her düğmenin ucu ve gövdesi (istemci cümle yollamaz); çift tıklama tek istek; 409 / 429 / ağ / 404 kart içinde; 403'te
//              ileti + eşdeğer söz giriş kutusuna (gönderilmez); kayıt işaretleri modelsiz
//   olaylar    gorev_liste / gorev_durum / gorev_satir / kullanici rozeti; bekleyenler dolu gelirse çökmez; bozuk olaylar
//   güvenlik   kayıt metni ham: DOM'da öğe doğmaz, öznitelikte yok, metin aynen; kaynakta innerHTML yok
//   konsol     köprü (masada yok), odak (WS iletisinde gorev, tek iletilik), Escape önceliği (sıradaki söze dokunulmaz); telefon çekmecesi; masa
// node --test gorevler_sayfa.test.mjs
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const KOK = new URL('../pi/panel/static/', import.meta.url);
const oku = (ad) => readFileSync(new URL(ad, KOK), 'utf8');
const yorumsuz = (s) => s.replace(/\/\*[\s\S]*?\*\//g, '').replace(/(^|[^:'"`\\])\/\/[^\n]*/g, '$1');
const KONSOL = oku('konsol.js'), HTML = oku('index.html'), KAYNAK = oku('gorevler.js');
const DEFTER = readFileSync(new URL('../pi/panel/gorev_defteri.py', import.meta.url), 'utf8');
if (typeof globalThis.CustomEvent !== 'function') globalThis.CustomEvent = class extends Event { constructor(t, o) { super(t); this.detail = o && o.detail; } };

// ---------------------------------------------------------------------------------------------------- sahte DOM
class Dugum {
  constructor(ad, metin) {
    this.tagName = ad; this.childNodes = []; this.parentNode = null; this._oz = {}; this._olay = {}; this.dataset = {}; this.className = '';
    this.scrollTop = 0; this.style = {}; this.hidden = false; this.disabled = false; this.title = '';
    if (ad === '#text') this._metin = String(metin);
    const d = this; const l = () => d.className.split(' ').filter(Boolean);
    this.classList = { add: (...s) => { d.className = [...new Set([...l(), ...s])].join(' '); }, remove: (...s) => { d.className = l().filter((x) => !s.includes(x)).join(' '); },
      contains: (s) => l().includes(s), toggle: (s, z) => { const v = z === undefined ? !l().includes(s) : !!z; if (v) d.classList.add(s); else d.classList.remove(s); return v; } };
  }
  get children() { return this.childNodes.filter((c) => c.tagName !== '#text'); }
  get firstChild() { return this.childNodes[0] || null; }
  get nextSibling() { const p = this.parentNode; return p ? p.childNodes[p.childNodes.indexOf(this) + 1] || null : null; }
  get textContent() { return this.tagName === '#text' ? this._metin : this.childNodes.map((c) => c.textContent).join(''); }
  set textContent(v) { for (const c of this.childNodes) c.parentNode = null; this.childNodes = v === '' || v == null ? [] : [Object.assign(new Dugum('#text', v), { parentNode: this })]; }
  get isConnected() { let d = this; while (d.parentNode) d = d.parentNode; return d._bagli === true; }
  get scrollHeight() { return 1000; }
  set innerHTML(v) { throw new Error('innerHTML kullanıldı: ' + v); }
  set outerHTML(v) { throw new Error('outerHTML kullanıldı: ' + v); }
  insertAdjacentHTML() { throw new Error('insertAdjacentHTML kullanıldı'); }
  _al(n) { if (typeof n === 'string') n = new Dugum('#text', n); if (n.parentNode) n.remove(); n.parentNode = this; return n; }
  append(...l) { for (const n of l) this.childNodes.push(this._al(n)); }
  prepend(...l) { this.childNodes.unshift(...l.map((n) => this._al(n))); }
  insertBefore(n, ref) { n = this._al(n); const i = ref ? this.childNodes.indexOf(ref) : -1; if (i < 0) this.childNodes.push(n); else this.childNodes.splice(i, 0, n); return n; }
  replaceChildren(...l) { this.textContent = ''; this.append(...l); }
  remove() { const p = this.parentNode; if (p) { p.childNodes = p.childNodes.filter((c) => c !== this); this.parentNode = null; } }
  setAttribute(a, v) { this._oz[a] = String(v); } getAttribute(a) { return this._oz[a] ?? null; } removeAttribute(a) { delete this._oz[a]; }
  addEventListener(t, f) { (this._olay[t] ||= []).push(f); }
  dispatchEvent(e) { for (const f of this._olay[e.type] || []) f.call(this, e); return true; }
  click() { const e = { type: 'click', target: this, defaultPrevented: false, preventDefault() { this.defaultPrevented = true; } }; this.dispatchEvent(e); return e; }
  focus() { globalThis.document.activeElement = this; }
  setSelectionRange(a, b, c) { this._secim = [a, b, c]; Object.assign(this, { selectionStart: a, selectionEnd: b, selectionDirection: c }); }
  scrollIntoView(o) { this._kaydir = o || {}; }
  uyar(s) { return s.startsWith('.') ? this.className.split(' ').includes(s.slice(1)) : s === '[data-gorev]' ? 'gorev' in this.dataset : this.tagName === s; }
  querySelectorAll(s) { const l = []; const gez = (d) => { for (const c of d.children) { if (c.uyar(s)) l.push(c); gez(c); } }; gez(this); return l; }
  querySelector(s) { return this.querySelectorAll(s)[0] || null; }
}
const idBul = (kok, id) => { for (const c of kok.children) { if (c.id === id) return c; const d = idBul(c, id); if (d) return d; } return null; };
const hepsi = (kok) => { const l = []; const gez = (d) => { for (const c of d.children) { l.push(c); gez(c); } }; gez(kok); return l; };
const sinifli = (kok, s) => kok.querySelectorAll('.' + s);
const bekle = () => new Promise((r) => setTimeout(r, 0));

const ISTEK = [], YANIT = [];                       // sahte fetch: istekler; YANIT: {uc (adres parçası), status, json, bekle, ag}
globalThis.fetch = async (url, init = {}) => {
  ISTEK.push({ url, init, govde: init.body ? JSON.parse(init.body) : undefined });
  const i = YANIT.findIndex((y) => String(url).includes(y.uc || ''));
  const y = i >= 0 ? YANIT.splice(i, 1)[0] : /\/api\/ortak\/ajan-gorev\//.test(url) ? { status: 200, json: { tamam: true, durum: 'in_progress', gorev_url: 'https://engine.example/ABC/issues/ABC-41' } }
    : init.method === 'POST' ? { status: 200, json: { tamam: true, sirada: 0 } } : { status: 404, json: { tamam: false, metin: 'yok' } };
  if (y.bekle) await y.bekle;
  if (y.asili) await new Promise((_, red) => { if (init.signal) init.signal.addEventListener('abort', () => red(new DOMException('iptal', 'AbortError'))); });   // yanıt hiç gelmez
  if (y.ag) throw new TypeError('Failed to fetch');
  return { ok: y.status >= 200 && y.status < 300, status: y.status, json: async () => y.json || {} };
};
const postlar = () => ISTEK.filter((x) => x.init.method === 'POST');

let sayac = 0;
async function sayfa({ masa = false, telefon = false, hash = '' } = {}) {
  await bekle(); await bekle();                      // önceki sayfanın süren işi (Engine durumu) eski genel nesnelerde bitsin
  const e = (ad, id, ek) => Object.assign(new Dugum(ad), id ? { id } : {}, ek || {});
  const body = e('body'); body._bagli = true;
  const header = e('header'), onay = e('button', 'onaylarAc'), ayar = e('button', 'ayarAc');
  header.append(onay, ayar);
  const orta = e('main', null, { className: 'orta' }), sahne = e('div', 'sahne'), ajanlar = e('div', 'ajanlar');
  orta.append(sahne, ajanlar);
  const konsol = e('section', 'konsol'), akis = e('div', 'akis'), giris = e('form', 'giris'), yazi = e('textarea', 'yazi', { value: '' });
  giris.append(yazi); konsol.append(akis, giris);
  const sesli = e('input', 'sesliYanit', { checked: false }), tts = e('select', 'aTts', { value: '' }), yedek = e('button', 'yedekRozet', { hidden: true });
  body.append(header, orta, konsol, sesli, tts, yedek);
  const doc = { documentElement: { dataset: masa ? { masa: '1' } : {} }, head: new Dugum('head'), body, activeElement: null, _olay: {}, dialogAcik: false,
    createElement: (ad) => new Dugum(ad), createElementNS: (_, ad) => new Dugum(ad), createTextNode: (m) => new Dugum('#text', m),
    getElementById: (id) => idBul(body, id), querySelector: (s) => (s === 'dialog[open]' ? (doc.dialogAcik ? {} : null) : s === 'header' ? header : null),
    addEventListener(t, f) { (this._olay[t] ||= []).push(f); } };
  globalThis.document = doc;
  const loc = { hash, pathname: '/', search: '' }, w = new EventTarget();
  w._telefon = telefon;
  Object.assign(w, { location: loc, history: { replaceState: (_, __, u) => { loc.hash = String(u).startsWith('#') ? String(u) : ''; } },
    matchMedia: () => ({ get matches() { return w._telefon; }, addEventListener() {} }), maestroEkart: { bid: () => '3fa9c2d1e0b7' } });
  globalThis.window = w;
  ISTEK.length = 0; YANIT.length = 0;
  const G = await import('../pi/panel/static/gorevler.js?s=' + (++sayac));
  const bolum = idBul(body, 'gorevler');
  return { G, doc, w, body, header, orta, akis, yazi, giris, sesli, tts, yedek, M: w.maestroGorevler, bolum, govde: bolum && idBul(bolum, 'gorevlerGovde'),
    ust: idBul(body, 'gorevlerAc'), odak: sinifli(konsol, 'gv-odak')[0] };
}
const yay = (detail) => window.dispatchEvent(new CustomEvent('maestro-gorev', { detail }));
function tus(hedef, key, ek = {}) {                  // keydown kabarcığı: hedef → üstler → document
  const e = { type: 'keydown', key, target: hedef, isComposing: false, altKey: false, ctrlKey: false, metaKey: false, defaultPrevented: false, _dur: false,
    preventDefault() { this.defaultPrevented = true; }, stopPropagation() { this._dur = true; }, ...ek };
  for (let d = hedef; d && !e._dur; d = d.parentNode) for (const f of d._olay.keydown || []) f.call(d, e);
  if (!e._dur) for (const f of document._olay.keydown || []) f.call(document, e);
  return e;
}
const eylemler = (kok) => sinifli(kok, 'gv-dugme').filter((d) => d.dataset.eylem).map((d) => d.dataset.eylem);
const eylemDugmesi = (kok, ad) => sinifli(kok, 'gv-dugme').find((d) => d.dataset.eylem === ad);
const ileti = (kok) => sinifli(kok, 'gv-ileti')[0];
const kartlar = (kok) => sinifli(kok, 'gv-kart');

// ---------------------------------------------------------------------------------------------------- örnek kayıtlar (gd.disa_aktar biçimi)
const SIMDI = Math.floor(Date.now() / 1000);
function gorev(id, durum, ek = {}) {
  const { gorunum = {}, ...alan } = ek;
  const g = { surum: 1, id, baslik: 'Görev ' + id, ozet: '', durum, neden: '', bekle: '', sonuc: '', ust: null, alt: [], arsiv: false, adimlar: [], baglar: [], kosular: [],
    kaynak: { tur: 'konsol', an: SIMDI - 3600 }, acildi: SIMDI - 3600, guncellendi: SIMDI - 600, bitti: 0, gecmis: [], ...alan };
  g.gorunum = { durum, bayat: false, bayat_duzey: '', ilerleme: { tamam: 0, toplam: g.adimlar.length }, simdiki: null, bekleyen: [], calisan: [], acik_alt: [], ...gorunum };
  return g;
}
const SEO = () => gorev('G-12', 'suruyor', { baslik: 'SEO çalışması', ozet: 'ornek.com için teknik tarama ve düzeltme listesi.', guncellendi: SIMDI - 19 * 3600,
  adimlar: [{ no: 1, baslik: 'Site taraması', durum: 'tamam', sonuc: '214 sayfa, 9 kırık bağlantı' }, { no: 2, baslik: 'Search Console verisi', durum: 'tamam', sonuc: '' },
    { no: 3, baslik: 'Rakip taraması', durum: 'suruyor', bag: { tur: 'ajan', id: 'toolu_01', ad: 'arastirma', bas: SIMDI - 12, bitis: 0, arac: 3, jeton: 0, durum: 'suruyor' } },
    { no: 4, baslik: 'Düzeltme listesi', durum: 'bekliyor', bekle: 'Search Console bağlantısı bekleniyor' }],
  baglar: [{ tur: 'engine', id: 'ABC-41', adim: 4 }, { tur: 'devir', id: 'ABC-39' }, { tur: 'kart', id: 'K-3' }], alt: ['G-13'],
  gecmis: [{ an: SIMDI - 3600, kim: 'maestro', olay: 'adım 1 tamam' }, { an: SIMDI - 12, kim: 'panel', olay: 'adım 3 alt ajana bağlandı' }],
  gorunum: { durum: 'girdi', bayat: true, bayat_duzey: 'rozet', ilerleme: { tamam: 2, toplam: 4 }, simdiki: 3, bekleyen: [{ tur: 'bekle', adim: 4, metin: 'Search Console bağlantısı bekleniyor' }],
    calisan: [{ id: 'toolu_01', tur: 'ajan', ad: 'arastirma', is: 'Rakip taraması', adim: 3, durum: 'suruyor', gecen: 12, arac: 3, jeton: 0 },
      { id: 'toolu_02', tur: 'ajan', ad: 'kod', is: 'Düzeltme listesi', adim: 4, durum: 'tamam', gecen: 192, arac: 14, jeton: 5200 }] } });
const ALT = () => gorev('G-13', 'suruyor', { baslik: 'Rakip listesi', ust: 'G-12' });
const liste = (gorevler, ek = {}) => ({ t: 'gorev_liste', gorevler, bekleyenler: {}, an: SIMDI, ...ek });
async function acikPanel(gorevler, sec) {            // liste gelmiş, panel açık (masaüstü), isteğe bağlı ayrıntı
  const s = await sayfa();
  yay(liste(gorevler));
  s.ust.click();
  if (sec) await s.M.ac(sec);
  return s;
}

// ---------------------------------------------------------------------------------------------------- kaynak
test('kaynak: innerHTML yok, durağan içe aktarım yok, yalnız panelin görev uçları; konsol.js köprüsü küçük ve masada yok', () => {
  assert.doesNotMatch(KAYNAK, /innerHTML|outerHTML|insertAdjacentHTML/, 'kaynakta (yorum dahil) HTML basan API geçmez');
  const s = yorumsuz(KAYNAK);
  assert.doesNotMatch(s, /\beval\(|new Function|document\.write|srcdoc/);
  assert.doesNotMatch(s, /^\s*import\s/m, 'durağan içe aktarım yok');
  assert.doesNotMatch(s, /X-Maestro-Yerel|Bearer|'\/api\/gorev'|\/api\/kart|\/api\/posta/, 'yerel anahtar, CLI ucu, kart / posta ucu yok');
  assert.deepEqual([...new Set([...s.matchAll(/fetch\(\s*([^,)]+)/g)].map((m) => m[1].trim()))].sort(),
    ["'/api/gorevler/' + id", "'/api/gorevler?arsiv=1'", "'/api/ortak/ajan-gorev/' + no", 'b.uc'].sort(), 'fetch yalnız bu adreslere');
  assert.match(s, /headers: \{ 'Content-Type': 'application\/json', 'X-Maestro-Posta': '1' \}/, 'kapı: ekart.js yanıt isteğinin başlığı');
  assert.ok(KAYNAK.split('\n').length <= 950, 'gorevler.js ≤ ~900 satır (gözden geçirme turuyla 950 tavan)');
  assert.deepEqual(KONSOL.match(/^import .*$/gm).map((x) => x.match(/from '(.+)'/)[1]), ['./md.js'], 'konsol.js\'e yeni durağan içe aktarım yok');
  assert.doesNotMatch(yorumsuz(KONSOL), /['"`]\.?\/?gorevler\.js/, 'konsol.js gorevler.js\'i yüklemez (index.html yükler)');
  assert.match(KONSOL, /function gorevOlay\(d\) \{ if \(!MASA\) window\.dispatchEvent\(new CustomEvent\('maestro-gorev', \{ detail: d \}\)\); \}/, 'köprü masada yayılmaz');
  assert.match(KONSOL, /case 'gorev_liste': case 'gorev_durum': gorevOlay\(o\); break;/);
  assert.match(KONSOL, /case 'gorev_satir': \{ const d = msj\('sis', 'Görev ' \+ o\.id \+ \(o\.baslik \? ' · ' \+ o\.baslik : ''\)\); if \(typeof o\.id === 'string' && \/\^G-\[1-9\]\[0-9\]\{0,8\}\$\/\.test\(o\.id\)\) d\.dataset\.gorev = o\.id; gorevOlay\(\{ \.\.\.o, dugum: d, gecmis: !!gecmis \}\); break; \}/,
    'düz yedek satır (metin düğümü); data-gorev yalnız kalıba uyan kimlikle; düğüm gorevler.js\'e');
  assert.match(KONSOL, /girisEtiketi\(b, o\.giris\); if \(o\.gorev\) gorevOlay\(\{ t: 'kullanici', gorev: o\.gorev, balon: b \}\); \}/, 'görev sözünün balonu');
  assert.match(KONSOL, /msj\('ben', o\.metin, o\.kart \? 'KART' : o\.masa \? 'MASA' : o\.slack \? 'SLACK' : icRozet\(o\.ic\) \|\| o\.sesli\)/, 'var olan rozet zinciri değişmedi');
  const g = KONSOL.slice(KONSOL.indexOf('function gonder('), KONSOL.indexOf('const YANIT_BEKLE_MS'));
  assert.match(g, /cid: \(!sesli \|\| ek\?\.basKonus\) && ek && ek\.cid \? ek\.cid : undefined, etiket_coz: !sesli && ek && ek\.coz \? true : undefined,\n\s+gorev: !sesli \? gorevOdagi\(\) : undefined \}\)\);/,
    'odak yalnız yazılı sözde, WS iletisinin `gorev` alanında');
  assert.ok(g.indexOf('gorevOdagi()') > g.indexOf("ws.readyState !== 1) return false;"), 'odak bağlantı denetiminden sonra tüketilir (gitmeyen söz odağı yemez)');
  assert.ok(HTML.indexOf('<script type="module" src="gorevler.js"></script>') > HTML.indexOf('<script type="module" src="akilli.js"></script>'));
  assert.ok(HTML.indexOf('<script type="module" src="gorevler.js"></script>') < HTML.indexOf('<script type="module" src="konsol.js"></script>'), 'konsol.js\'ten önce (dinleyici hazır)');
});

// ---------------------------------------------------------------------------------------------------- saf kurallar
test('saf: gruplar (sizi bekleyen, sürüyor, önerilen, durduruldu, geçmiş) ve sıralama; arşiv ve bozuk kayıt dışarıda', async () => {
  const { G } = await sayfa();
  const l = [gorev('G-1', 'suruyor', { guncellendi: SIMDI - 100 }), gorev('G-2', 'suruyor', { gorunum: { durum: 'girdi' } }), gorev('G-3', 'inceleme', { guncellendi: SIMDI - 10 }),
    gorev('G-4', 'oneri'), gorev('G-5', 'durduruldu'), gorev('G-6', 'bitti', { guncellendi: SIMDI - 50 }), gorev('G-7', 'vazgecildi', { guncellendi: SIMDI - 90 }),
    gorev('G-8', 'suruyor', { guncellendi: SIMDI - 5 }), gorev('G-9', 'bitti', { arsiv: true }), { id: 'G-0', baslik: 'x', durum: 'suruyor' }, { id: 'x' }, null,
    { id: 'G-10', baslik: 5, durum: 'suruyor' }, { id: 'G-11', baslik: 'y', durum: 'tuhaf' }];
  const o = G.grupla(l);
  const k = (a) => a.map((g) => g.id);
  assert.deepEqual(G.GRUPLAR.map(([a, y]) => [a, y]), [['bekleyen', 'Sizi bekleyen'], ['suruyor', 'Sürüyor'], ['oneri', 'Önerilen'], ['durduruldu', 'Durduruldu'], ['gecmis', 'Geçmiş']]);
  assert.deepEqual([k(o.bekleyen), k(o.suruyor), k(o.oneri), k(o.durduruldu), k(o.gecmis)], [['G-3', 'G-2'], ['G-8', 'G-1'], ['G-4'], ['G-5'], ['G-6', 'G-7']],
    'görünen durumla (kayıtta suruyor, görünen girdi → sizi bekleyen); grupta en son güncellenen önce');
  assert.equal(G.grupAdi(gorev('G-1', 'suruyor', { gorunum: { durum: 'girdi' } })), 'bekleyen');
  assert.equal(G.gorunen({ id: 'G-1', durum: 'suruyor' }), 'suruyor', 'görünüm yoksa kayıt durumu');
});

test('saf: düğme tablosu panelin geçerlilik kurallarıyla birebir (gd.SOZ_GECERLI, gd.GECIS)', async () => {
  const { G } = await sayfa();
  const blok = DEFTER.slice(DEFTER.indexOf('SOZ_GECERLI = {'), DEFTER.indexOf('SOZ_ETIKET_RE'));
  const durumlar = [...DEFTER.match(/^DURUMLAR = \(([^)]*)\)/m)[1].matchAll(/"(\w+)"/g)].map((m) => m[1]);
  const py = Object.fromEntries([...blok.matchAll(/"(\w+)": (\{[^}]*\}|set\(DURUMLAR\))/g)].map(([, a, v]) => [a, v === 'set(DURUMLAR)' ? durumlar : [...v.matchAll(/"(\w+)"/g)].map((m) => m[1])]));
  assert.deepEqual(Object.keys(py).sort(), Object.keys(G.SOZ).sort(), 'aynı eylemler');
  for (const a of Object.keys(py)) assert.deepEqual([...G.SOZ[a].durum].sort(), [...py[a]].sort(), a + ': görünen durumlar');
  for (const a of ['kapat', 'gizle', 'arsivle']) {
    const m = new RegExp(`^\\s+"${a}": \\{([^}]*)\\}`, 'm').exec(DEFTER.slice(DEFTER.indexOf('GECIS = {')));
    assert.deepEqual([...G.ISARET[a].kayit].sort(), [...m[1].matchAll(/"(\w+)"/g)].map((x) => x[1]).sort(), a + ': kayıt durumları');
  }
  const t = (g) => G.dugmeTablosu(g).dugmeler.map((b) => b.ad);
  const TABLO = [
    [gorev('G-1', 'oneri'), ['baslat', 'gizle', 'yorum']],
    [gorev('G-1', 'suruyor'), ['durdur', 'bitir', 'vazgec', 'yorum']],
    [gorev('G-1', 'girdi'), ['surdur', 'durdur', 'bitir', 'vazgec', 'yorum']],
    [gorev('G-1', 'suruyor', { gorunum: { durum: 'girdi' } }), ['surdur', 'durdur', 'bitir', 'vazgec', 'yorum']],
    [gorev('G-1', 'inceleme'), ['kapat', 'yorum']],
    [gorev('G-1', 'durduruldu'), ['surdur', 'vazgec', 'yorum']],
    [gorev('G-1', 'bitti'), ['arsivle', 'yorum']],
    [gorev('G-1', 'vazgecildi'), ['arsivle', 'yorum']],
    [gorev('G-1', 'bitti', { arsiv: true }), ['geri-al']],
    [gorev('G-1', 'vazgecildi', { arsiv: true }), ['geri-al']],
  ];
  for (const [g, b] of TABLO) assert.deepEqual(t(g), b, g.durum + '/' + g.gorunum.durum + (g.arsiv ? '/arşiv' : ''));
  assert.ok(!t(gorev('G-1', 'bitti')).includes('durdur'), 'bitmiş görevde Durdur yok');
  const acikAlt = G.dugmeTablosu(gorev('G-1', 'inceleme', { gorunum: { acik_alt: ['G-14', '../x'] } }));
  assert.deepEqual(acikAlt.dugmeler.map((b) => b.ad), ['yorum'], 'açık alt görevde "İncelemeyi kapat" gizli (panel 409 verirdi)');
  assert.equal(acikAlt.not, 'İncelemeyi kapatmak için önce açık alt görevler kapanmalı: G-14');
  for (const [g] of TABLO) for (const b of G.dugmeTablosu(g).dugmeler)
    assert.equal(b.uc, b.tur === 'soz' ? '/api/gorevler/G-1/soz' : '/api/gorevler/G-1/' + b.ad, b.ad + ' ucu');
  assert.deepEqual(G.dugmeTablosu({ id: 'G-0', baslik: 'x', durum: 'suruyor' }).dugmeler, []);
  assert.deepEqual(Object.fromEntries(Object.entries(G.SOZ).map(([a, s]) => [a, s.yazi])),
    { baslat: 'Başlat', surdur: 'Sürdür', durdur: 'Durdur', bitir: 'Tamamla', vazgec: 'Vazgeç', yorum: 'Yorum yaz' });
  assert.match(G.SOZ.durdur.ipucu, /sıradaki adıma geçmez; süren alt ajan kendi işini bitirir/, 'Durdur\'un dürüst ipucu (tasarım 1.6)');
});

test('saf: metinler (ilerleme, süre, önce, durum satırı, bekleyen), rota, söz gövdesi, eşdeğer söz', async () => {
  const { G } = await sayfa();
  assert.equal(G.ilerlemeYazi(SEO()), '2/4 adım');
  assert.equal(G.ilerlemeYazi(gorev('G-1', 'suruyor', { adimlar: [{ durum: 'tamam' }, { durum: 'atlandi' }, { durum: 'sirada' }], gorunum: { ilerleme: undefined } })), '2/3 adım', 'görünüm yoksa adımlardan');
  assert.equal(G.ilerlemeYazi(gorev('G-1', 'suruyor')), '', 'adımsız görevde yok');
  assert.deepEqual([0, 12, 59, 60, 192, 3600, 3660 + 5, 7500].map(G.sureYazi), ['0 sn', '12 sn', '59 sn', '1 dk', '3 dk 12 sn', '1 sa', '1 sa 1 dk', '2 sa 5 dk']);
  assert.deepEqual([[SIMDI - 20, 'az önce'], [SIMDI - 720, '12 dk önce'], [SIMDI - 19 * 3600, '19 sa. önce'], [SIMDI - 3 * 86400, '3 gün önce'], [0, '']].map(([a, b]) => [G.onceYazi(a, SIMDI), b]),
    [['az önce', 'az önce'], ['12 dk önce', '12 dk önce'], ['19 sa. önce', '19 sa. önce'], ['3 gün önce', '3 gün önce'], ['', '']]);
  assert.equal(G.durumSatiri(gorev('G-1', 'durduruldu', { guncellendi: SIMDI - 19 * 3600 }), SIMDI), 'Durduruldu · 19 sa. önce güncellendi');
  assert.deepEqual([{ tur: 'bekle', adim: 2, metin: 'SC bağlantısı' }, { tur: 'bekle', adim: null, metin: 'onay' }, { tur: 'engine_engel', id: 'ABC-41' }, { tur: 'devir', id: 'ABC-39' },
    { tur: 'kart', id: 'K-3' }, { tur: 'ortak_onay', id: 'O-17', gorev: 'ABC-41' }, { tur: 'yerel_onay', id: 'x' }, { tur: 'bilinmeyen' }, null].map(G.bekleyenYazi),
  ['Adım 2 bekliyor: SC bağlantısı', 'Bekliyor: onay', "Engine görevi ABC-41 engellendi; Engine'de girdi bekliyor", 'Açık devir: ABC-39', 'Yanıt bekleyen kart: K-3',
    'Ortak onayı O-17 (ABC-41)', 'Onay kartı bekliyor', '', '']);
  for (const [h, b] of [['#gorev', { id: '' }], ['#gorev/G-12', { id: 'G-12' }], ['#gorev/G-12abc', { id: '' }], ['#gorev/../x', { id: '' }], ['#gorev/G-0', { id: '' }],
    ['#gorev/G-1234567890', { id: '' }], ['#gorevler', null], ['#onaylar', null], ['', null], [null, null]]) assert.deepEqual(G.rotaCoz(h), b, String(h));
  assert.deepEqual(G.sozGovdesi('durdur', 'yok sayılır', { b: '3fa9c2d1e0b7', sesli: false, tts: 'eleven_v4' }), { eylem: 'durdur', b: '3fa9c2d1e0b7', sesli: false });
  assert.deepEqual(G.sozGovdesi('yorum', 'bağladım', { b: 'KÖTÜ', sesli: true, tts: 'eleven_v4' }), { eylem: 'yorum', b: '', sesli: true, metin: 'bağladım', tts_model: 'eleven_v4' });
  assert.deepEqual(G.sozGovdesi('durdur', '', { sesli: true, tts: 'a b"c' }), { eylem: 'durdur', b: '', sesli: true }, 'bozuk ses modeli gitmez');
  assert.equal(G.esdegerSoz('G-12', 'durdur'), 'G-12 görevini durdur; sıradaki adıma geçme.');
  assert.equal(G.esdegerSoz('G-12', 'baslat'), 'G-12 görevini başlat.');
  assert.equal(G.esdegerSoz('G-12', 'yorum', '  bağladım  '), 'bağladım');
  assert.equal(G.esdegerSoz('G-0', 'durdur'), '');
  for (const a of ['baslat', 'surdur', 'durdur', 'bitir', 'vazgec']) assert.doesNotMatch(G.esdegerSoz('G-12', a), /\[|\]/, 'eşdeğer söz etiketsizdir');
});

// ---------------------------------------------------------------------------------------------------- panel
test('boşken panel yer kaplamaz: yalnız başlıkta düğme; görev gelince tek satırlık şerit; açılınca liste', async () => {
  const { bolum, govde, ust, header, orta, M } = await sayfa();
  assert.ok(bolum && ust, 'bölüm ve başlık düğmesi kuruldu');
  assert.equal(header.childNodes.indexOf(ust), 1, 'Onaylar düğmesinin hemen ardında');
  assert.deepEqual(orta.children.map((d) => d.id), ['sahne', 'gorevler', 'ajanlar'], 'sohbetin yanındaki sütunda, çekirdek ile ajan pencereleri arasında');
  assert.equal(bolum.hidden, true, 'liste gelmeden gizli');
  yay(liste([]));
  assert.equal(bolum.hidden, true, 'boş listede gizli');
  const rozet = sinifli(ust, 'ag-rozet')[0];
  assert.equal(rozet.hidden, true);
  assert.equal(ust.getAttribute('aria-expanded'), 'false');
  yay(liste([SEO(), gorev('G-1', 'suruyor')]));
  assert.equal(bolum.hidden, false, 'görev var: şerit');
  assert.equal(govde.hidden, true, 'kapalı: yalnız şerit');
  assert.equal(sinifli(bolum, 'gv-serit-ozet')[0].textContent, '1 sizi bekliyor · 1 sürüyor');
  assert.deepEqual([rozet.hidden, rozet.textContent, rozet.dataset.durum], [false, '1', 'bekliyor'], 'rozet: sizi bekleyen sayısı');
  ust.click();
  assert.equal(bolum.dataset.acik, '1');
  assert.equal(govde.hidden, false);
  assert.equal(ust.getAttribute('aria-expanded'), 'true');
  assert.equal(kartlar(govde).length, 2);
  assert.equal(window.location.hash, '#gorev', 'rota');
  assert.equal(M.acik(), true, 'liste açıkken Escape çekmeceye gider');
  ust.click();
  assert.equal(govde.hidden, true);
  assert.equal(window.location.hash, '', 'kapanınca rota silinir');
  yay(liste([]));
  assert.equal(bolum.hidden, true, 'son görev de gidince yine yer kaplamaz');
});

test('liste: gruplar ve kart alanları ("2/4 adım", dilimler, bayat rozeti, şimdiki adım, çalışan koşular); yüzde yok', async () => {
  const { govde, bolum } = await acikPanel([SEO(), gorev('G-1', 'suruyor', { guncellendi: SIMDI - 30 }), gorev('G-4', 'oneri'), gorev('G-5', 'durduruldu'), gorev('G-6', 'bitti')]);
  assert.deepEqual(sinifli(govde, 'gv-grup').map((d) => d.dataset.grup), ['bekleyen', 'suruyor', 'oneri', 'durduruldu', 'gecmis']);
  assert.deepEqual(sinifli(govde, 'gv-grup-bas').map((d) => d.textContent), ['Sizi bekleyen1', 'Sürüyor1', 'Önerilen1', 'Durduruldu1']);
  assert.deepEqual(kartlar(govde).map((d) => d.dataset.id), ['G-12', 'G-1', 'G-4', 'G-5'], 'geçmiş kapalı');
  const k = kartlar(govde)[0];
  assert.equal(sinifli(k, 'gv-kart-ad')[0].textContent, 'SEO çalışması');
  assert.equal(sinifli(k, 'gv-rozet')[0].textContent, 'Girdi bekliyor');
  assert.equal(sinifli(k, 'gv-ilerleme')[0].textContent, '2/4 adım');
  assert.equal(sinifli(k, 'gv-bayat')[0].textContent, 'güncellenmedi', 'bayat rozeti (bayat_duzey)');
  const dl = sinifli(k, 'gv-dilimler')[0];
  assert.deepEqual(sinifli(dl, 'gv-dilim').map((d) => d.dataset.durum), ['tamam', 'tamam', 'suruyor', 'bekliyor'], 'her adım bir dilim');
  assert.deepEqual([dl.getAttribute('role'), dl.getAttribute('aria-label')], ['img', '2/4 adım tamam']);
  assert.equal(sinifli(k, 'gv-simdiki')[0].textContent, 'Şimdi: 3. Rakip taraması · sürüyor');
  assert.equal(sinifli(k, 'gv-bekleyen-kisa')[0].textContent, 'Adım 4 bekliyor: Search Console bağlantısı bekleniyor');
  const ko = sinifli(k, 'gv-kosu');
  assert.equal(ko.length, 1, 'listede yalnız çalışan koşu');
  assert.deepEqual(['gv-kosu-ad', 'gv-kosu-is', 'gv-kosu-durum', 'gv-kosu-sure', 'gv-kosu-arac'].map((s) => sinifli(ko[0], s)[0].textContent), ['arastirma', 'Rakip taraması', 'çalışıyor', '12 sn', '3 araç']);
  assert.equal(sinifli(ko[0], 'gv-kosu-serit').length, 1, 'çalışan koşuda belirsiz etkinlik şeridi');
  assert.equal(sinifli(k, 'gv-kart-bas')[0].tagName, 'button', 'kart başlığı gerçek düğme');
  assert.doesNotMatch(bolum.textContent, /%|yüzde/i, 'yüzde gösterilmez');
  const gecmis = sinifli(govde, 'gv-gecmis-dugme')[0];
  assert.equal(gecmis.textContent, 'Geçmiş (1)');
  assert.equal(gecmis.getAttribute('aria-expanded'), 'false');
  gecmis.click();
  assert.deepEqual(kartlar(govde).map((d) => d.dataset.id), ['G-12', 'G-1', 'G-4', 'G-5', 'G-6']);
  YANIT.push({ uc: '/api/gorevler?arsiv=1', status: 200, json: { tamam: true, gorevler: [gorev('G-2', 'bitti', { arsiv: true }), gorev('G-3', 'suruyor')], an: SIMDI } });
  sinifli(govde, 'gv-ikincil').find((d) => d.textContent === 'Arşivi göster').click();
  await bekle(); await bekle();
  assert.equal(ISTEK.at(-1).url, '/api/gorevler?arsiv=1');
  assert.equal(sinifli(govde, 'gv-arsiv-bas')[0].textContent, 'Arşiv');
  assert.deepEqual(kartlar(govde).map((d) => d.dataset.id).slice(-1), ['G-2'], 'arşiv yalnız arşivdeki kayıtlar');
});

test('ayrıntı: başlık, durum satırı, özet, bekleyen, dilimler, koşular, adımlar, alt görev, bağlar (Engine canlı durum), geçmiş; adımları gizle', async () => {
  const { govde, M } = await acikPanel([SEO(), ALT()]);
  kartlar(govde)[0].querySelector('.gv-kart-bas').click();
  assert.equal(govde.dataset.gorunum, 'ayrinti');
  assert.equal(window.location.hash, '#gorev/G-12');
  const h = sinifli(govde, 'gv-baslik')[0];
  assert.equal(h.textContent, 'SEO çalışması');
  assert.equal(document.activeElement, h, 'açılınca odak başlıkta');
  assert.equal(sinifli(govde, 'gv-durum-satiri')[0].textContent, 'Girdi bekliyor · 19 sa. önce güncellendi');
  assert.equal(sinifli(govde, 'gv-ozet')[0].textContent, 'ornek.com için teknik tarama ve düzeltme listesi.');
  assert.deepEqual(sinifli(govde, 'gv-bekleyen')[0].children.map((d) => d.textContent), ['Adım 4 bekliyor: Search Console bağlantısı bekleniyor']);
  const ko = sinifli(govde, 'gv-kosu');
  assert.equal(ko.length, 2, 'ayrıntıda bütün koşular');
  assert.deepEqual(['gv-kosu-ad', 'gv-kosu-durum', 'gv-kosu-sure', 'gv-kosu-arac', 'gv-kosu-jeton'].map((s) => sinifli(ko[1], s)[0].textContent), ['kod', 'bitti', '3 dk 12 sn', '14 araç', '5.2k jeton']);
  const a = sinifli(govde, 'gv-adim');
  assert.deepEqual(a.map((d) => d.dataset.durum), ['tamam', 'tamam', 'suruyor', 'bekliyor']);
  assert.deepEqual(a.map((d) => sinifli(d, 'gv-simge')[0].getAttribute('aria-label')), ['tamam', 'tamam', 'sürüyor', 'bekliyor'], 'simgenin metin karşılığı');
  assert.equal(sinifli(a[0], 'gv-adim-sonuc')[0].textContent, '214 sayfa, 9 kırık bağlantı');
  assert.equal(sinifli(a[2], 'gv-adim-bag')[0].textContent, 'alt ajan arastirma · çalışıyor');
  assert.equal(sinifli(a[3], 'gv-adim-sonuc')[0].textContent, 'Bekliyor: Search Console bağlantısı bekleniyor');
  const alt = sinifli(govde, 'gv-alt')[0];
  assert.equal(alt.tagName, 'button');
  assert.equal(alt.textContent, 'G-13 Rakip listesi · Sürüyor');
  await bekle(); await bekle();
  assert.ok(ISTEK.some((x) => x.url === '/api/ortak/ajan-gorev/ABC-41' && !x.init.method), 'Engine bağının canlı durumu (aynı kaynak GET), yalnız ayrıntı açıkken');
  assert.ok(!ISTEK.some((x) => /ABC-39|K-3/.test(x.url)), 'devir ve kart bağı sorulmaz');
  const b = sinifli(govde, 'gv-bag');
  assert.deepEqual(b.map((d) => sinifli(d, 'gv-bag-tur')[0].textContent), ['Engine görevi', 'Devir', 'Kart']);
  assert.equal(sinifli(b[0], 'gv-bag-durum')[0].textContent, 'sürüyor');
  const ea = sinifli(b[0], 'gv-bag-ac')[0];
  assert.deepEqual([ea.tagName, ea.href, ea.target, ea.rel, ea.textContent], ['a', 'https://engine.example/ABC/issues/ABC-41', '_blank', 'noopener noreferrer', 'Görevi aç ↗']);
  assert.equal(sinifli(b[1], 'gv-bag-ac')[0].href, '#onaylar/devir');
  const tc = sinifli(govde, 'gv-tarihce')[0];
  assert.equal(tc.tagName, 'details');
  assert.deepEqual(tc.querySelectorAll('li').map((d) => d.textContent.split(' · ').slice(1)), [['Panel', 'adım 3 alt ajana bağlandı'], ['Maestro', 'adım 1 tamam']], 'en yeni önce');
  const gizle = sinifli(govde, 'gv-ikincil').find((d) => d.textContent === 'Adımları gizle');
  gizle.click();
  assert.equal(sinifli(govde, 'gv-adim').length, 0);
  assert.equal(sinifli(govde, 'gv-ikincil').find((d) => d.dataset.odak === 'adimlar').textContent, 'Adımları göster');
  alt.click();
  assert.equal(sinifli(govde, 'gv-baslik')[0].textContent, 'Rakip listesi', 'alt görev açılır');
  assert.equal(sinifli(govde, 'gv-ust-gorev')[0].textContent, 'Üst görev: G-12 SEO çalışması · Girdi bekliyor');
  sinifli(govde, 'gv-geri')[0].click();
  assert.equal(govde.dataset.gorunum, 'liste');
  assert.equal(window.location.hash, '#gorev');
  assert.ok(M, 'dışa açık nesne');
  const s2 = await sayfa();
  YANIT.push({ uc: 'ajan-gorev', status: 200, json: { tamam: true, durum: 'done', gorev_url: 'javascript:alert(1)' } });
  yay(liste([gorev('G-20', 'suruyor', { baglar: [{ tur: 'engine', id: 'ABC-7' }, { tur: 'engine', id: '../x' }] })]));
  s2.ust.click();
  await s2.M.ac('G-20');
  await bekle(); await bekle();
  assert.equal(sinifli(s2.govde, 'gv-bag-durum')[0].textContent, 'bitti');
  assert.equal(sinifli(s2.govde, 'gv-bag-ac').length, 0, 'https olmayan adres bağlantı olmaz');
  assert.deepEqual(ISTEK.filter((x) => /ajan-gorev/.test(x.url)).map((x) => x.url), ['/api/ortak/ajan-gorev/ABC-7'], 'kalıba uymayan bağ sorulmaz');
});

test('‹ 1/3 › gezinme ve ok tuşları (açık görevler, listedeki sırayla); tek açık görevde ve geçmişte yok', async () => {
  const l = [gorev('G-3', 'inceleme', { guncellendi: SIMDI - 10 }), gorev('G-8', 'suruyor', { guncellendi: SIMDI - 5 }), gorev('G-1', 'suruyor', { guncellendi: SIMDI - 100 }), gorev('G-6', 'bitti')];
  const { govde, M } = await acikPanel(l, 'G-8');
  const yazi = () => sinifli(govde, 'gv-nav-yazi')[0].textContent, baslik = () => sinifli(govde, 'gv-baslik')[0].textContent;
  assert.equal(yazi(), '2/3');
  const [onceki, sonraki] = sinifli(govde, 'gv-nav-d');
  assert.deepEqual([onceki.getAttribute('aria-label'), sonraki.getAttribute('aria-label')], ['Önceki görev', 'Sonraki görev']);
  sonraki.click();
  assert.deepEqual([yazi(), baslik(), window.location.hash, M.odak()], ['3/3', 'Görev G-1', '#gorev/G-1', 'G-1'], 'gezinince rota ve odak izler');
  sinifli(govde, 'gv-nav-d')[1].click();
  assert.equal(yazi(), '1/3', 'başa sarar');
  tus(sinifli(govde, 'gv-geri')[0], 'ArrowLeft');
  assert.equal(yazi(), '3/3', 'sol ok önceki');
  tus(sinifli(govde, 'gv-geri')[0], 'ArrowRight');
  assert.equal(yazi(), '1/3', 'sağ ok sonraki');
  await M.ac('G-6');
  assert.equal(sinifli(govde, 'gv-nav').length, 0, 'kapanmış görevde gezinme yok');
  const t = await acikPanel([gorev('G-1', 'suruyor')], 'G-1');
  assert.equal(sinifli(t.govde, 'gv-nav').length, 0, 'tek açık görevde gezinme yok');
});

test('rota: #gorev/G-n liste gelince açılır; bilinmeyen kimlik sessizce liste; arşivdeki kimlik panelden; başka adrese dokunulmaz', async () => {
  let s = await sayfa({ hash: '#gorev/G-12' });
  assert.equal(window.location.hash, '#gorev/G-12', 'liste gelmeden adres korunur');
  yay(liste([SEO()]));
  assert.deepEqual([s.govde.hidden, s.govde.dataset.gorunum, sinifli(s.govde, 'gv-baslik')[0].textContent, window.location.hash, s.M.odak()], [false, 'ayrinti', 'SEO çalışması', '#gorev/G-12', 'G-12'],
    'yenilemede aynı görev');
  s = await sayfa({ hash: '#gorev/G-99' });
  yay(liste([SEO()]));
  await bekle(); await bekle();
  assert.equal(ISTEK.at(-1).url, '/api/gorevler/G-99', 'bilinmeyen kimlik panelden sorulur (arşivde olabilir)');
  assert.deepEqual([s.govde.dataset.gorunum, window.location.hash, s.M.odak()], ['liste', '#gorev', ''], '404: sessizce liste');
  s = await sayfa({ hash: '#gorev/G-9' });
  YANIT.push({ uc: '/api/gorevler/G-9', status: 200, json: { tamam: true, gorev: gorev('G-9', 'bitti', { arsiv: true, baslik: 'Eski iş' }) } });
  yay(liste([SEO()]));
  await bekle(); await bekle();
  assert.equal(sinifli(s.govde, 'gv-baslik')[0].textContent, 'Eski iş');
  assert.deepEqual(eylemler(s.govde), ['geri-al'], 'arşivdeki görevde yalnız "Arşivden çıkar"');
  s = await sayfa({ hash: '#gorev/G-12abc' });
  yay(liste([SEO()]));
  assert.deepEqual([s.govde.dataset.gorunum, window.location.hash], ['liste', '#gorev'], 'bozuk kimlik: liste');
  s = await sayfa();
  yay(liste([SEO()]));
  window.location.hash = '#gorev/G-12';
  window.dispatchEvent(new Event('hashchange'));
  assert.equal(sinifli(s.govde, 'gv-baslik')[0].textContent, 'SEO çalışması', 'adres değişince açılır');
  window.location.hash = '#onaylar';
  window.dispatchEvent(new Event('hashchange'));
  yay({ t: 'gorev_durum', gorev: SEO() });
  assert.equal(window.location.hash, '#onaylar', 'başka pencerenin adresine dokunulmaz');
});

// ---------------------------------------------------------------------------------------------------- düğmeler
test('düğmeler: etiketli söz ucu ve gövdesi (istemci cümle yollamaz); çift tıklama tek istek; istek sürerken kilitli; aynı söz 5 sn kilitli', async () => {
  const { govde, sesli, tts } = await acikPanel([gorev('G-1', 'suruyor')], 'G-1');
  assert.deepEqual(eylemler(govde), ['durdur', 'bitir', 'vazgec', 'yorum']);
  assert.deepEqual(sinifli(govde, 'gv-dugme').map((d) => [d.tagName, d.type, d.textContent]), [['button', 'button', 'Durdur'], ['button', 'button', 'Tamamla'], ['button', 'button', 'Vazgeç'], ['button', 'button', 'Yorum yaz']]);
  assert.equal(sinifli(govde, 'gv-dugmeler')[0].getAttribute('role'), 'group');
  let birak; const kapi = new Promise((r) => { birak = r; });
  YANIT.push({ uc: '/soz', status: 200, json: { tamam: true, sirada: 1 }, bekle: kapi });
  eylemDugmesi(govde, 'durdur').click();
  eylemDugmesi(govde, 'durdur').click();
  eylemDugmesi(govde, 'bitir').click();
  await bekle();
  assert.equal(postlar().length, 1, 'üç tıklamada tek istek');
  const { url, init, govde: g } = postlar()[0];
  assert.equal(url, '/api/gorevler/G-1/soz');
  assert.deepEqual([init.method, init.credentials, init.cache], ['POST', 'same-origin', 'no-store']);
  assert.deepEqual(init.headers, { 'Content-Type': 'application/json', 'X-Maestro-Posta': '1' });
  assert.deepEqual(g, { eylem: 'durdur', b: '3fa9c2d1e0b7', sesli: false }, 'yalnız eylemin adı (etiketi ve cümleyi panel kurar)');
  assert.doesNotMatch(init.body, /\[görev|Patron|metin|G-1/, 'gövdede etiket, cümle, kimlik yok');
  assert.ok(sinifli(govde, 'gv-dugme').every((d) => d.disabled && d.getAttribute('aria-disabled') === 'true'), 'istek sürerken bütün düğmeler kilitli');
  assert.equal(ileti(govde).textContent, 'İletiliyor…');
  birak(); await bekle(); await bekle();
  assert.equal(ileti(govde).textContent, 'İletildi; önünde 1 iş var');
  assert.equal(ileti(govde).getAttribute('role'), 'status');
  assert.equal(eylemDugmesi(govde, 'durdur').disabled, true, 'aynı söz 5 sn kilitli (panelin yineleme penceresi)');
  assert.equal(eylemDugmesi(govde, 'bitir').disabled, false, 'öbür düğmeler açılır');
  sesli.checked = true; tts.value = 'eleven_v4';
  eylemDugmesi(govde, 'bitir').click(); await bekle(); await bekle();
  assert.deepEqual(postlar().at(-1).govde, { eylem: 'bitir', b: '3fa9c2d1e0b7', sesli: true, tts_model: 'eleven_v4' }, 'sesli yanıt ve model');
  assert.equal(ileti(govde).textContent, 'İletildi; Maestro sırası gelince yanıtlar');
  assert.equal(sinifli(govde, 'gv-baslik')[0].textContent, 'Görev G-1', 'iyimser güncelleme yok: durum sunucu olayıyla değişir');
  assert.deepEqual(eylemler(govde), ['durdur', 'bitir', 'vazgec', 'yorum']);
});

test('düğmeler: her görünen durumda her düğmenin ucu ve gövdesi; kayıt işaretleri modelsiz (gövde {}), yanıttaki görev uygulanır', async () => {
  const durumlar = [['G-1', 'oneri'], ['G-2', 'suruyor'], ['G-3', 'girdi'], ['G-4', 'inceleme'], ['G-5', 'durduruldu'], ['G-6', 'bitti'], ['G-7', 'vazgecildi']];
  for (const [id, durum] of durumlar) {
    const { govde, G } = await acikPanel([gorev(id, durum)], id);
    for (const b of G.dugmeTablosu(gorev(id, durum)).dugmeler) {
      if (b.ad === 'yorum') continue;
      const n = postlar().length;
      eylemDugmesi(govde, b.ad).click(); await bekle(); await bekle();
      assert.equal(postlar().length, n + 1, id + ' ' + b.ad);
      const x = postlar().at(-1);
      if (b.tur === 'soz') { assert.equal(x.url, `/api/gorevler/${id}/soz`); assert.deepEqual(x.govde, { eylem: b.ad, b: '3fa9c2d1e0b7', sesli: false }, id + ' ' + b.ad); }
      else { assert.equal(x.url, `/api/gorevler/${id}/${b.ad}`); assert.deepEqual(x.govde, {}, id + ' ' + b.ad + ': modelsiz'); }
      assert.equal(x.init.headers['X-Maestro-Posta'], '1');
    }
  }
  const { govde, M } = await acikPanel([gorev('G-6', 'bitti')], 'G-6');
  YANIT.push({ uc: '/arsivle', status: 200, json: { tamam: true, metin: 'G-6 arşivlendi', gorev: gorev('G-6', 'bitti', { arsiv: true }) } });
  eylemDugmesi(govde, 'arsivle').click(); await bekle(); await bekle();
  assert.equal(ileti(govde).textContent, 'G-6 arşivlendi');
  assert.deepEqual(eylemler(govde), ['geri-al'], 'arşivdeki görev: yalnız Arşivden çıkar');
  assert.deepEqual(M.liste(), [], 'etkin listeden çıktı');
  eylemDugmesi(govde, 'geri-al').click(); await bekle(); await bekle();
  assert.equal(postlar().at(-1).url, '/api/gorevler/G-6/geri-al');
  const i = await acikPanel([gorev('G-4', 'inceleme', { gorunum: { acik_alt: ['G-14'] } })], 'G-4');
  assert.deepEqual(eylemler(i.govde), ['yorum'], '"İncelemeyi kapat" gizli');
  assert.equal(sinifli(i.govde, 'gv-not')[0].textContent, 'İncelemeyi kapatmak için önce açık alt görevler kapanmalı: G-14', 'nedeni görünür');
});

test('yorum: form açılır, boşken gönderilmez, metin yalnız yorumda gider; başarıda form kapanır', async () => {
  const { govde } = await acikPanel([gorev('G-2', 'girdi')], 'G-2');
  const d = eylemDugmesi(govde, 'yorum');
  assert.equal(d.getAttribute('aria-expanded'), 'false');
  d.click();
  const t = sinifli(govde, 'gv-yorum-kutu')[0];
  assert.ok(t, 'form');
  assert.equal(document.activeElement, t, 'odak yazı alanında');
  assert.equal(t.maxLength, 2000);
  const gonder = () => sinifli(govde, 'gv-yorum')[0].querySelectorAll('button')[0];
  assert.equal(gonder().disabled, true, 'boşken kapalı');
  gonder().click(); await bekle();
  assert.equal(postlar().length, 0);
  t.value = '   '; t.dispatchEvent({ type: 'input' });
  assert.equal(gonder().disabled, true, 'yalnız boşluk da boştur');
  t.value = 'Bağladım, devam et <b>x</b>'; t.dispatchEvent({ type: 'input' });
  assert.equal(gonder().disabled, false);
  tus(t, 'Enter', { ctrlKey: true });
  await bekle(); await bekle();
  assert.equal(postlar().length, 1, 'Ctrl+Enter gönderir');
  assert.deepEqual(postlar()[0].govde, { eylem: 'yorum', b: '3fa9c2d1e0b7', sesli: false, metin: 'Bağladım, devam et <b>x</b>' });
  assert.equal(sinifli(govde, 'gv-yorum').length, 0, 'başarıda form kapanır');
  eylemDugmesi(govde, 'yorum').click();
  const t2 = sinifli(govde, 'gv-yorum-kutu')[0];
  t2.value = 'yarım'; t2.dispatchEvent({ type: 'input' });
  yay({ t: 'gorev_durum', gorev: gorev('G-2', 'girdi', { baslik: 'Yeni başlık' }) });
  assert.equal(sinifli(govde, 'gv-yorum-kutu')[0].value, 'yarım', 'canlı güncelleme yazılan yorumu silmez');
  const e = tus(sinifli(govde, 'gv-yorum-kutu')[0], 'Escape');
  assert.equal(e._dur, true);
  assert.equal(sinifli(govde, 'gv-yorum').length, 0, 'Escape yorum formunu kapatır, ayrıntı açık kalır');
  assert.equal(govde.dataset.gorunum, 'ayrinti');
});

test('409 / 429 / 404 / ağ hatası: kart içinde kısa satır; düğmeler yeniden açılır', async () => {
  const { govde } = await acikPanel([gorev('G-1', 'suruyor')], 'G-1');
  for (const [y, beklenen] of [[{ status: 409, json: { tamam: false, metin: 'aynı istek az önce sıraya girdi' } }, 'Gönderilmedi: aynı istek az önce sıraya girdi'],
    [{ status: 409, json: { tamam: false, metin: 'G-1 bitti: Durdur geçerli değil' } }, 'Gönderilmedi: G-1 bitti: Durdur geçerli değil'],
    [{ status: 429, json: { tamam: false, metin: 'kuyruk dolu, önceki iş bitsin' } }, 'Maestro meşgul (kuyruk dolu); birazdan yeniden deneyin.'],
    [{ status: 404, json: { tamam: false, metin: 'G-1 yok' } }, 'Görev bulunamadı.'], [{ ag: true }, 'Bağlantı kurulamadı; yeniden deneyin.'],
    [{ status: 500, json: {} }, 'Gönderilmedi (HTTP 500)']]) {
    YANIT.push({ uc: '/soz', ...y });
    eylemDugmesi(govde, 'vazgec').click(); await bekle(); await bekle();
    assert.equal(ileti(govde).textContent, beklenen);
    assert.ok(ileti(govde).classList.contains('hata'));
    assert.ok(sinifli(govde, 'gv-dugme').every((d) => !d.disabled), 'hatadan sonra düğmeler açık');
  }
  const k = await acikPanel([gorev('G-6', 'bitti')], 'G-6');
  YANIT.push({ uc: '/arsivle', status: 409, json: { tamam: false, metin: 'G-6 arşivde' } });
  eylemDugmesi(k.govde, 'arsivle').click(); await bekle(); await bekle();
  assert.equal(ileti(k.govde).textContent, 'Yapılamadı: G-6 arşivde');
});

test('403 (kapı): "bu tarayıcıdan gönderilemedi"; eşdeğer söz giriş kutusuna yazılır, GÖNDERİLMEZ, görev odağı konur; işarette yalnız ileti', async () => {
  const { govde, yazi, odak, M } = await acikPanel([gorev('G-1', 'suruyor')], 'G-1');
  M.odakAl();
  YANIT.push({ uc: '/soz', status: 403, json: { tamam: false, neden: 'oturum doğrulanmadı' } });
  eylemDugmesi(govde, 'durdur').click(); await bekle(); await bekle();
  assert.match(ileti(govde).textContent, /^Bu tarayıcıdan gönderilemedi \(doğrulama yok\)\. Eşdeğer söz giriş kutusuna yazıldı/);
  assert.equal(yazi.value, 'G-1 görevini durdur; sıradaki adıma geçme.');
  assert.equal(document.activeElement, yazi, 'kutu odakta');
  assert.equal(postlar().length, 1, 'yeniden istek yok, söz gönderilmedi');
  assert.deepEqual([odak.hidden, M.odak()], [false, 'G-1'], 'görev odağıyla: panel kayıt satırını ekler');
  yazi.value = 'şunu da ekle';
  YANIT.push({ uc: '/soz', status: 403, json: {} });
  eylemDugmesi(govde, 'bitir').click(); await bekle(); await bekle();
  assert.equal(yazi.value, 'G-1 görevini tamamlayıp kapat. şunu da ekle', 'kutudaki yazı silinmez');
  yazi.value = '';
  eylemDugmesi(govde, 'yorum').click();
  const t = sinifli(govde, 'gv-yorum-kutu')[0];
  t.value = 'Hesabı bağladım'; t.dispatchEvent({ type: 'input' });
  YANIT.push({ uc: '/soz', status: 403, json: {} });
  sinifli(govde, 'gv-yorum')[0].querySelectorAll('button')[0].click(); await bekle(); await bekle();
  assert.equal(yazi.value, 'Hesabı bağladım', 'yorumun eşdeğeri kendi metni');
  const k = await acikPanel([gorev('G-6', 'bitti')], 'G-6');
  YANIT.push({ uc: '/arsivle', status: 403, json: {} });
  eylemDugmesi(k.govde, 'arsivle').click(); await bekle(); await bekle();
  assert.equal(ileti(k.govde).textContent, 'Bu tarayıcıdan gönderilemedi (doğrulama yok). Sayfayı yenileyip yeniden deneyin.');
  assert.equal(k.yazi.value, '', 'modelsiz işaretin kutuya düşen sözü yok');
});

// ---------------------------------------------------------------------------------------------------- olaylar
test('olaylar: gorev_durum ekler / günceller / arşive alır; gorev_satir görevi açan çipe döner; kullanici balonuna GÖREV rozeti', async () => {
  const { govde, akis, M, w } = await acikPanel([gorev('G-1', 'suruyor')]);
  let cip = 0;
  w.addEventListener('maestro-gorevler', () => cip++);
  yay({ t: 'gorev_durum', gorev: SEO() });
  assert.deepEqual(kartlar(govde).map((d) => d.dataset.id), ['G-12', 'G-1'], 'yeni görev eklendi');
  assert.equal(cip, 1, 'md.js çipleri yenilensin');
  yay({ t: 'gorev_durum', gorev: SEO() });
  assert.equal(cip, 1, 'başlık / durum değişmedikçe yeniden yayılmaz');
  yay({ t: 'gorev_durum', gorev: { ...SEO(), baslik: 'SEO (yeni)' } });
  assert.equal(sinifli(kartlar(govde)[0], 'gv-kart-ad')[0].textContent, 'SEO (yeni)');
  assert.equal(cip, 2);
  yay({ t: 'gorev_durum', gorev: gorev('G-1', 'bitti', { arsiv: true }) });
  assert.deepEqual(M.liste().map((g) => g.id), ['G-12'], 'arşive giden görev listeden çıkar');
  const d = Object.assign(new Dugum('div'), { className: 'msj sis' });
  d.append('Görev G-12 · SEO (yeni)'); d.dataset.gorev = 'G-12'; akis.append(d);
  yay({ t: 'gorev_satir', id: 'G-12', olay: 'acildi', baslik: 'SEO (yeni)', dugum: d, gecmis: false });
  assert.ok(d.classList.contains('gv-satir'));
  assert.equal(sinifli(d, 'gv-satir-olay')[0].textContent, 'Yeni görev');
  const b = sinifli(d, 'gv-satir-cip')[0];
  assert.deepEqual([b.tagName, b.type, b.textContent, b.href], ['button', 'button', 'G-12SEO (yeni)', undefined], 'bağlantı değil, düğme');
  for (const [olay, yazi] of [['inceleme', 'İncelemeye hazır'], ['girdi', 'Girdi bekliyor'], ['bitti', 'Görev bitti'], ['oneri', 'Önerilen görev'], ['tuhaf', 'Görev']]) {
    const x = new Dugum('div'); x.append('yedek'); yay({ t: 'gorev_satir', id: 'G-12', olay, baslik: 'b', dugum: x });
    assert.equal(sinifli(x, 'gv-satir-olay')[0].textContent, yazi, olay);
  }
  b.click();
  assert.deepEqual([govde.dataset.gorunum, sinifli(govde, 'gv-baslik')[0].textContent], ['ayrinti', 'SEO (yeni)'], 'tıklanınca görev açılır');
  const bozuk = new Dugum('div'); bozuk.append('Görev x');
  yay({ t: 'gorev_satir', id: '../x', olay: 'acildi', baslik: 'b', dugum: bozuk });
  assert.equal(bozuk.textContent, 'Görev x', 'bozuk kimlikte yedek satır olduğu gibi');
  const balon = Object.assign(new Dugum('div'), { className: 'msj ben' }); balon.append('Görev G-12 · Durdur');
  yay({ t: 'kullanici', gorev: { id: 'G-12', eylem: 'durdur' }, balon });
  yay({ t: 'kullanici', gorev: { id: 'G-12', eylem: 'durdur' }, balon });
  const r = sinifli(balon, 'mikS');
  assert.equal(r.length, 1, 'tek rozet');
  assert.deepEqual([balon.firstChild, r[0].textContent, r[0].dataset.rozet, balon.dataset.gorev], [r[0], 'GÖREV G-12', 'gorev', 'G-12']);
  const odakli = new Dugum('div'); odakli.append('bunu hızlandır');
  yay({ t: 'kullanici', gorev: { id: 'G-12', odak: true }, balon: odakli });
  assert.equal(sinifli(odakli, 'mikS')[0].textContent, 'GÖREV G-12', 'odaklı söz de rozetli');
  const kotu = new Dugum('div');
  yay({ t: 'kullanici', gorev: { id: '<img>' }, balon: kotu });
  assert.equal(kotu.children.length, 0);
});

test('bekleyenler dolu ya da tuhaf gelirse çökmez; bozuk olaylar ve alanlar sayfayı bozmaz', async () => {
  const { govde, M } = await acikPanel([]);
  [{ onay: { yerel: 1, posta: 0 }, gorev: { girdi: ['G-1'], inceleme: ['G-9'] }, devir: 2 }, null, 'x', [1, 2], 5].forEach((b, i) => {
    assert.doesNotThrow(() => yay(liste([gorev('G-' + (i + 1), 'suruyor')], { bekleyenler: b })), JSON.stringify(b));
    assert.deepEqual(M.liste().map((g) => g.id), ['G-' + (i + 1)], 'liste uygulandı: ' + JSON.stringify(b));
  });
  for (const o of [null, 5, 'x', {}, { t: 'gorev_liste', gorevler: 'x' }, { t: 'gorev_durum' }, { t: 'gorev_durum', gorev: { id: 'G-0' } }, { t: 'gorev_satir' },
    { t: 'gorev_satir', id: 'G-1', dugum: 'x' }, { t: 'kullanici', gorev: 'G-1', balon: {} }, { t: 'bilinmeyen' }]) assert.doesNotThrow(() => yay(o), JSON.stringify(o));
  assert.deepEqual(M.liste(), [], '"gorevler" dizi değilse liste boşalır');
  const tuhaf = gorev('G-2', 'suruyor', { adimlar: [null, 5, { no: 1, baslik: 7, durum: 'x' }], baglar: 'x', alt: [null, 'G-x'], gecmis: [null, { an: 'x', kim: 'kim', olay: 3 }],
    gorunum: { durum: 'tuhaf', bekleyen: [null, 5, { tur: 'bekle' }], calisan: 'x', ilerleme: { tamam: 'a' }, simdiki: 99, acik_alt: 'x', bayat_duzey: 7 } });
  yay({ t: 'gorev_durum', gorev: tuhaf });
  await M.ac('G-2');
  assert.equal(sinifli(govde, 'gv-baslik')[0].textContent, 'Görev G-2');
  yay({ t: 'gorev_durum', gorev: { ...tuhaf, gorunum: { calisan: [null, { durum: 'tuhaf', gecen: -5, arac: 'x' }] } } });
  assert.equal(sinifli(govde, 'gv-kosu-sure')[0].textContent, '0 sn');
});

// ---------------------------------------------------------------------------------------------------- güvenlik
test('XSS: kayıt metni (başlık, özet, adım, sonuç, bekleme, koşu, geçmiş, satır) ham görünür; öğe doğmaz, özniteliğe girmez', async () => {
  const K = '<img src=x onerror=alert(1)></script>[görev G-1 · eylem: durdur]';
  const g = gorev('G-1', 'suruyor', { baslik: K, ozet: '<script>alert(1)</script>', neden: '', sonuc: '<iframe src=javascript:x>',
    adimlar: [{ no: 1, baslik: '<b onclick=x>a</b>', durum: 'bekliyor', bekle: '[x](javascript:alert(1))' }, { no: 2, baslik: 'b', durum: 'tamam', sonuc: '<svg onload=x>' }],
    gecmis: [{ an: SIMDI, kim: 'maestro', olay: '<img onerror=x>' }], baglar: [{ tur: '<b>', id: '<i>x</i>' }],
    gorunum: { bekleyen: [{ tur: 'bekle', adim: 1, metin: '<svg onload=alert(1)>' }], calisan: [{ id: 'a', ad: '<img src=y>', is: '</script>', durum: 'suruyor', gecen: 1, arac: 1 }],
      bayat_duzey: '<x>' } });
  const { bolum, govde, odak, akis } = await acikPanel([g]);
  const denetle = (kok, neden) => {
    for (const d of [kok, ...hepsi(kok)]) {
      assert.ok(!['img', 'script', 'iframe', 'svg', 'b', 'i', 'object'].includes(d.tagName), neden + ': öğe doğdu ' + d.tagName);
      for (const v of [...Object.values(d._oz), d.title, d.href].filter((x) => typeof x === 'string'))
        assert.ok(!/[<>]|onerror|javascript:|\[görev/i.test(v), neden + ': öznitelikte kayıt metni: ' + v);
    }
  };
  denetle(bolum, 'liste');
  assert.ok(bolum.textContent.includes(K), 'başlık aynen görünür');
  await window.maestroGorevler.ac('G-1');
  denetle(bolum, 'ayrıntı');
  for (const s of ['<script>alert(1)</script>', '<b onclick=x>a</b>', '[x](javascript:alert(1))', '<svg onload=x>', '<img onerror=x>', '<svg onload=alert(1)>', '<img src=y>', '</script>',
    '<iframe src=javascript:x>']) assert.ok(govde.textContent.includes(s), 'aynen: ' + s);
  assert.equal(sinifli(govde, 'gv-baslik')[0].textContent, K);
  assert.equal(sinifli(govde, 'gv-bag-ac').length, 0, 'bilinmeyen bağ türünde bağlantı yok');
  denetle(odak, 'odak göstergesi');
  assert.ok(odak.textContent.includes(K));
  const d = new Dugum('div'); d.append('yedek'); akis.append(d);
  yay({ t: 'gorev_satir', id: 'G-1', olay: 'acildi', baslik: K, dugum: d });
  denetle(d, 'sohbet satırı');
  assert.ok(d.textContent.includes(K));
});

// ---------------------------------------------------------------------------------------------------- odak, Escape, konsol köprüsü
test('odak: ayrıntı açılınca "G-n hakkında"; × kaldırır; konsol.js odağı yazılı sözün `gorev` alanına koyar ve tüketir (tek iletilik)', async () => {
  const { govde, odak, M, w, yazi } = await acikPanel([SEO(), gorev('G-1', 'suruyor')]);
  assert.equal(odak.hidden, true, 'liste: odak yok');
  assert.equal(odak.parentNode.children.indexOf(odak) + 1, odak.parentNode.children.indexOf(idBul(document.body, 'giris')), 'giriş kutusunun hemen üstünde');
  await M.ac('G-12');
  assert.deepEqual([odak.hidden, sinifli(odak, 'gv-odak-no')[0].textContent, sinifli(odak, 'gv-odak-ad')[0].textContent], [false, 'G-12 hakkında', 'SEO çalışması']);
  const x = odak.querySelectorAll('button')[0];
  assert.equal(x.getAttribute('aria-label'), 'Görev odağını kaldır');
  x.click();
  assert.deepEqual([odak.hidden, M.odak(), document.activeElement], [true, '', yazi]);
  assert.equal(govde.dataset.gorunum, 'ayrinti', '× yalnız odağı kaldırır');
  await M.ac('G-1');
  const kaynak = KONSOL.match(/^function gorevOdagi\(\) \{.*\}$/m)[0];
  const gorevOdagi = new Function('window', `"use strict";\n${kaynak}\nreturn gorevOdagi;`)(w);
  assert.equal(gorevOdagi(), 'G-1', 'WS iletisinin gorev alanı');
  assert.equal(gorevOdagi(), undefined, 'tek iletilik: ikinci sözde yok');
  assert.equal(odak.hidden, true);
  assert.equal(new Function('window', `"use strict";\n${kaynak}\nreturn gorevOdagi;`)({})(), undefined, 'gorevler.js yoksa alan yok');
  await M.ac('G-12');
  sinifli(govde, 'gv-geri')[0].click();
  assert.equal(M.odak(), '', 'listeye dönünce odak kalkar');
  await M.ac('G-12');
  yay(liste([gorev('G-1', 'suruyor')]));
  assert.deepEqual([M.odak(), govde.dataset.gorunum], ['', 'liste'], 'kaybolan görevin odağı ve ayrıntısı kalmaz');
});

test('Sohbeti aç: bu göreve ait son satıra kaydırır ve vurgular; yoksa odak + ileti', async () => {
  const { govde, akis, yazi, M } = await acikPanel([SEO(), gorev('G-1', 'suruyor')], 'G-12');
  const satirlar = [1, 2, 3].map((i) => { const d = new Dugum('div'); d.append('s' + i); d.dataset.gorev = i === 3 ? 'G-1' : 'G-12'; akis.append(d); return d; });
  M.odakAl();
  sinifli(govde, 'gv-ikincil').find((d) => d.textContent === 'Sohbeti aç').click();
  assert.equal(satirlar[1]._kaydir.block, 'center', 'son G-12 satırı');
  assert.equal(satirlar[0]._kaydir, undefined);
  assert.ok(satirlar[1].classList.contains('gv-vurgu'));
  assert.deepEqual([document.activeElement, M.odak()], [yazi, 'G-12'], 'giriş kutusu odakta, görev odağı');
  await M.ac('G-1');
  satirlar[2].dataset = {};
  sinifli(govde, 'gv-ikincil').find((d) => d.textContent === 'Sohbeti aç').click();
  assert.equal(ileti(govde).textContent, 'Sohbette bu göreve ait satır yok; yazdığınız ilk söz bu görevle gider.');
  assert.equal(M.odak(), 'G-1');
});

test('Escape önceliği: açık ayrıntı Escape ile kapanır, sıradaki söze dokunulmaz (konsol.js acikPencere); pencere / modal açıkken dokunmaz', async () => {
  const bolumAl = (bas, son) => KONSOL.slice(KONSOL.indexOf('\n', KONSOL.indexOf(bas)) + 1, KONSOL.indexOf(son));
  const { acikPencere } = new Function(`"use strict";\nconst document = undefined, window = undefined;\n${bolumAl('// ACIK-PENCERE-BAS', '// ACIK-PENCERE-SON')}\nreturn { acikPencere };`)();
  const { durKur } = new Function(`"use strict";\n${bolumAl('// DUR-SAF-BAS', '// DUR-SAF-SON')}\nreturn { durKur };`)();
  const giden = [];
  const DUR = durKur({ dugme: new Dugum('button'), el: (a) => new Dugum(a), yolla: (o) => { giden.push(o); return true; }, geriAl() {}, isaretle() {} });
  DUR.sirada('aaaa0001', new Dugum('div'));
  const { govde, yazi, ust, M, w, doc } = await acikPanel([SEO()], 'G-12');
  assert.equal(M.acik(), true);
  assert.equal(acikPencere(doc, w), true, 'konsol.js açık görev ayrıntısını görür');
  const ESC = { key: 'Escape', isComposing: false };
  assert.equal(DUR.tus(ESC, { kutu: '', menuAcik: false, pencereAcik: acikPencere(doc, w) }), false, 'giriş kutusundaki Escape sırayı iptal etmez');
  const e = tus(yazi, 'Escape');
  assert.equal(e.defaultPrevented, true);
  assert.equal(govde.dataset.gorunum, 'liste', 'ayrıntı kapandı');
  assert.deepEqual(giden, [], 'sıradaki söz iptal edilmedi');
  assert.equal(DUR.tus(ESC, { kutu: '', menuAcik: false, pencereAcik: acikPencere(doc, w) }), false, 'liste açıkken sıra korunur');
  assert.equal(tus(yazi, 'Escape').defaultPrevented, true);
  assert.equal(govde.hidden, true);
  assert.equal(doc.activeElement, ust);
  assert.deepEqual(giden, [], 'liste kapanırken iptal gönderilmez');
  assert.deepEqual([M.acik(), acikPencere(doc, w)], [false, false], 'çekmece kapandıktan sonra Escape sıraya gider');
  assert.equal(DUR.tus(ESC, { kutu: '', menuAcik: false, pencereAcik: acikPencere(doc, w) }), 'iptal');
  await M.ac('G-12');
  doc.dialogAcik = true;
  tus(yazi, 'Escape');
  assert.equal(govde.dataset.gorunum, 'ayrinti', 'modal açıkken ayrıntı kapanmaz');
  doc.dialogAcik = false;
  tus(yazi, 'Escape', { defaultPrevented: true });
  assert.equal(govde.dataset.gorunum, 'ayrinti', 'başka modül (pencere.js) Escape\'i aldıysa dokunmaz');
  tus(yazi, 'Escape', { isComposing: true });
  assert.equal(govde.dataset.gorunum, 'ayrinti', 'yazım (IME) sürerken dokunmaz');
  assert.equal(acikPencere(doc, { maestroGorevler: { acik: () => { throw new Error('x'); } } }), true, 'okunamazsa açık sayılır');
});

test('telefon (≤760 px): tam ekran çekmece; kapatınca seçili görev ve odak kalır; Escape önce ayrıntıyı, sonra çekmeceyi kapatır', async () => {
  const { bolum, govde, ust, M, yazi } = await sayfa({ telefon: true });
  yay(liste([SEO(), gorev('G-1', 'suruyor')]));
  assert.deepEqual([bolum.hidden, govde.hidden, bolum.dataset.cekmece], [false, true, undefined], 'kapalı: şerit');
  ust.click();
  assert.deepEqual([bolum.dataset.cekmece, bolum.dataset.acik, govde.hidden, M.acik()], ['1', undefined, false, true], 'çekmece açık; Escape çekmeceye');
  kartlar(govde)[0].querySelector('.gv-kart-bas').click();
  assert.equal(govde.dataset.gorunum, 'ayrinti');
  const kapat = sinifli(bolum, 'gv-kapat')[0];
  assert.deepEqual([kapat.tagName, kapat.getAttribute('aria-label')], ['button', 'Görevleri kapat']);
  kapat.click();
  assert.deepEqual([bolum.dataset.cekmece, govde.hidden, M.odak(), M.acik(), document.activeElement], [undefined, true, 'G-12', false, ust], 'sohbete yazmak için kapanır; odak kalır');
  assert.equal(window.location.hash, '', 'kapalı çekmecede rota yok');
  ust.click();
  assert.equal(govde.dataset.gorunum, 'ayrinti', 'yeniden açınca aynı görev');
  tus(yazi, 'Escape');
  assert.deepEqual([govde.dataset.gorunum, bolum.dataset.cekmece], ['liste', '1'], 'ilk Escape: ayrıntı');
  tus(yazi, 'Escape');
  assert.equal(bolum.dataset.cekmece, undefined, 'ikinci Escape: çekmece');
  assert.match(KAYNAK, /@media \(max-width:760px\)\{[\s\S]*\.gv\[data-cekmece="1"\]\{position:fixed;inset:0;/, 'çekmece tam ekran (duzen.js telefon kipi)');
  assert.match(KAYNAK, /\.gv:not\(\[data-cekmece="1"\]\) \.gv-govde\{display:none\}/, 'telefonda gövde yalnız çekmecede');
});

test('masa kipinde hiçbir şey çizilmez; dışa açık nesne yok; olaylar yok sayılır', async () => {
  const { body, akis, w, G } = await sayfa({ masa: true });
  assert.equal(idBul(body, 'gorevler'), null);
  assert.equal(idBul(body, 'gorevlerAc'), null);
  assert.equal(w.maestroGorevler, undefined);
  assert.equal(document.head.children.length, 0, 'stil eklenmez');
  const d = new Dugum('div'); d.append('Görev G-1 · x'); akis.append(d);
  for (const o of [liste([SEO()]), { t: 'gorev_satir', id: 'G-1', olay: 'acildi', baslik: 'x', dugum: d }]) { yay(o); G.isle(o); }
  assert.equal(d.textContent, 'Görev G-1 · x');
  assert.equal(await G.ac('G-12'), false);
});

test('window.maestroGorevler: liste / al kopyadır, baslik, ac, kapat; donmuş', async () => {
  const { M, govde, bolum } = await acikPanel([SEO()]);
  assert.ok(Object.isFrozen(M));
  assert.deepEqual(Object.keys(M).sort(), ['ac', 'acik', 'al', 'baslik', 'kapat', 'liste', 'odak', 'odakAl'].sort());
  const l = M.liste(); l[0].baslik = 'değişti';
  const a = M.al('G-12'); a.gorunum.durum = 'bitti';
  assert.equal(M.baslik('G-12'), 'SEO çalışması', 'dışarı yalnız kopya');
  assert.equal(M.al('G-12').gorunum.durum, 'girdi');
  assert.deepEqual([M.al('G-99'), M.baslik('G-99'), M.baslik(null), M.al({})], [null, '', '', null]);
  await M.ac('G-12');
  assert.equal(govde.dataset.gorunum, 'ayrinti');
  M.kapat();
  assert.deepEqual([govde.hidden, bolum.dataset.acik, M.odak(), window.location.hash], [true, undefined, '', '']);
});

// ---------------------------------------------------------------------------------------------------- gözden geçirme turu (B-1 ve küçükler)
const ETKILESIMLI = ['button', 'a', 'summary', 'textarea', 'input', 'select'];
const tarihce = (kok) => sinifli(kok, 'gv-tarihce')[0];
const durumYolla = (g, n = 1) => { for (let i = 0; i < n; i++) yay({ t: 'gorev_durum', gorev: g }); };

test('B-1: Geçmiş açıkken canlı güncelleme kapatmaz; açık / kapalı görev başına; odak summary ve bağlantıda kalır', async () => {
  const B = () => gorev('G-30', 'suruyor', { baslik: 'Öbür', gecmis: [{ an: SIMDI - 5, kim: 'maestro', olay: 'adım 1 tamam' }] });
  const { govde, M } = await acikPanel([SEO(), B()], 'G-12');
  await bekle(); await bekle();
  assert.equal(tarihce(govde).open, false, 'ilk açılışta kapalı');
  tarihce(govde).open = true; tarihce(govde).dispatchEvent({ type: 'toggle' });
  durumYolla(SEO(), 2);
  assert.equal(tarihce(govde).open, true, 'iki gorev_durum sonra hâlâ açık');
  const yeni = tarihce(govde);
  yeni.open = false;                                 // toggle olayı yetişmeden çizim: sayfadaki son hâl esas
  durumYolla(SEO());
  assert.equal(tarihce(govde).open, false);
  tarihce(govde).open = true;
  await M.ac('G-30');
  assert.equal(tarihce(govde).open, false, 'başka görevin durumu kendisine ait');
  await M.ac('G-12');
  assert.equal(tarihce(govde).open, true, 'geri dönünce G-12 açık kalmış');
  const sm = tarihce(govde).querySelector('summary');
  assert.equal(sm.dataset.odak, 'tarihce');
  sm.focus();
  durumYolla(SEO(), 2);
  assert.ok(document.activeElement !== sm && document.activeElement.tagName === 'summary' && document.activeElement.isConnected, 'odak yeni summary\'de');
  await bekle(); await bekle();
  const ac = sinifli(govde, 'gv-bag-ac')[0];
  ac.focus();
  durumYolla(SEO());
  assert.deepEqual([document.activeElement.tagName, document.activeElement.textContent, document.activeElement.isConnected], ['a', 'Görevi aç ↗', true], 'odak "Görevi aç ↗" bağlantısında');
  sinifli(govde, 'gv-bag-ac')[1].focus();
  durumYolla(SEO());
  assert.equal(document.activeElement.textContent, 'Devirler');
  sinifli(govde, 'gv-nav-d')[1].focus();
  durumYolla(SEO());
  assert.equal(document.activeElement.getAttribute('aria-label'), 'Sonraki görev', 'gezinme oku');
  const anahtarlar = hepsi(govde).filter((d) => ETKILESIMLI.includes(d.tagName)).map((d) => d.dataset.odak);
  assert.ok(anahtarlar.length >= 12 && anahtarlar.every(Boolean), 'ayrıntıdaki her etkileşimli öğenin data-odak anahtarı var: ' + anahtarlar);
  assert.equal(new Set(anahtarlar).size, anahtarlar.length, 'anahtarlar tekil');
  eylemDugmesi(govde, 'yorum').click();
  const t = sinifli(govde, 'gv-yorum-kutu')[0];
  t.value = 'yarım yorum'; t.dispatchEvent({ type: 'input' });
  Object.assign(t, { selectionStart: 2, selectionEnd: 7, selectionDirection: 'backward', scrollTop: 30 });
  durumYolla(SEO(), 2);
  const t2 = document.activeElement;
  assert.ok(t2 !== t && t2.dataset.odak === 'yorum');
  assert.deepEqual([t2.value, t2._secim, t2.scrollTop], ['yarım yorum', [2, 7, 'backward'], 30], 'metin, seçim ve kaydırma korunur');
  const ls = await acikPanel([SEO(), gorev('G-6', 'bitti')]);
  sinifli(ls.govde, 'gv-gecmis-dugme')[0].click();
  YANIT.push({ uc: '/api/gorevler?arsiv=1', status: 200, json: { tamam: true, gorevler: [gorev('G-2', 'bitti', { arsiv: true })] } });
  sinifli(ls.govde, 'gv-ikincil').find((d) => d.textContent === 'Arşivi göster').click();
  await bekle(); await bekle();
  const lk = hepsi(ls.govde).filter((d) => ETKILESIMLI.includes(d.tagName)).map((d) => d.dataset.odak);
  assert.ok(lk.every(Boolean) && new Set(lk).size === lk.length, 'listede de: ' + lk);
});

test('kaçan bozmalar: biçim dışı kimlik istek atmaz; eski düğüme ikinci tık ikinci istek doğurmaz; gorevOdagi biçim dışını koymaz', async () => {
  const { govde, M, w } = await acikPanel([gorev('G-1', 'suruyor')]);
  for (const id of ['../x', 'G-0', 'G-12abc', 'G-1234567890', '/api/gorevler', 'G-12/soz']) {
    const n = ISTEK.length;
    assert.equal(await M.ac(id), false, id);
    assert.equal(ISTEK.length, n, 'istek yok: ' + id);
    assert.equal(govde.dataset.gorunum, 'liste');
  }
  await M.ac('G-1');
  const eski = eylemDugmesi(govde, 'durdur');
  let birak; const kapi = new Promise((r) => { birak = r; });
  YANIT.push({ uc: '/soz', status: 200, json: { tamam: true }, bekle: kapi });
  eski.click();
  assert.notEqual(eylemDugmesi(govde, 'durdur'), eski, 'yeniden çizildi');
  eski.click(); eski.click();                       // çizimden önceki düğüm hâlâ açık: koruma istekte
  await bekle();
  assert.equal(postlar().length, 1);
  birak(); await bekle(); await bekle();
  const kaynak = KONSOL.match(/^function gorevOdagi\(\) \{.*\}$/m)[0];
  for (const v of ['../x', 'G-0', 'G-12abc', '<img src=x>', ' G-1', 'G-1\n', 5, null, {}, ['G-1']]) {
    const f = new Function('window', `"use strict";\n${kaynak}\nreturn gorevOdagi;`)({ maestroGorevler: { odakAl: () => v } });
    assert.equal(f(), undefined, 'WS iletisine girmez: ' + JSON.stringify(v));
  }
  const f = new Function('window', `"use strict";\n${kaynak}\nreturn gorevOdagi;`)(w);
  assert.deepEqual([f(), f()], ['G-1', undefined], 'geçerli odak bir kez');
});

test('başarı iletisi kalıcı değil: o görevin sonraki gorev_durum / gorev_satir olayında ya da süre dolunca kalkar; hata iletisi kalır', async () => {
  const { govde, akis, G } = await acikPanel([gorev('G-1', 'suruyor'), gorev('G-2', 'suruyor')], 'G-1');
  eylemDugmesi(govde, 'bitir').click(); await bekle(); await bekle();
  assert.equal(ileti(govde).textContent, 'İletildi; Maestro sırası gelince yanıtlar');
  durumYolla(gorev('G-2', 'suruyor'));
  assert.equal(ileti(govde).textContent, 'İletildi; Maestro sırası gelince yanıtlar', 'başka görevin olayı silmez');
  durumYolla(gorev('G-1', 'suruyor'));
  assert.equal(ileti(govde).textContent, '', 'kendi gorev_durum olayında kalkar');
  eylemDugmesi(govde, 'vazgec').click(); await bekle(); await bekle();
  const d = new Dugum('div'); d.append('x'); akis.append(d);
  yay({ t: 'gorev_satir', id: 'G-1', olay: 'girdi', baslik: 'x', dugum: d });
  assert.equal(ileti(govde).textContent, '', 'gorev_satir olayında kalkar');
  G.SURE.ileti = 300;                              // yük altında da ilk bakış süreden önce olsun
  eylemDugmesi(govde, 'durdur').click(); await bekle(); await bekle();
  assert.match(ileti(govde).textContent, /^İletildi/);
  await new Promise((r) => setTimeout(r, 400));
  assert.equal(ileti(govde).textContent, '', 'en geç süre dolunca');
  YANIT.push({ uc: '/soz', status: 429, json: {} });
  eylemDugmesi(govde, 'bitir').click(); await bekle(); await bekle();
  durumYolla(gorev('G-1', 'suruyor'));
  await new Promise((r) => setTimeout(r, 400));
  assert.equal(ileti(govde).textContent, 'Maestro meşgul (kuyruk dolu); birazdan yeniden deneyin.', 'hata iletisi olayla ve süreyle kalkmaz');
});

test('POST zaman aşımı: yanıt gelmezse "yanıt gelmedi" ve düğmeler yeniden açılır; istek iptal sinyaliyle gider', async () => {
  const { govde, G } = await acikPanel([gorev('G-1', 'suruyor'), gorev('G-6', 'bitti')], 'G-1');
  G.SURE.istek = 30;
  YANIT.push({ uc: '/soz', asili: true });
  eylemDugmesi(govde, 'durdur').click();
  await bekle();
  assert.ok(sinifli(govde, 'gv-dugme').every((d) => d.disabled), 'istek sürerken kilitli');
  assert.ok(postlar()[0].init.signal, 'istek iptal sinyali taşır');
  await new Promise((r) => setTimeout(r, 80));
  assert.equal(ileti(govde).textContent, 'Yanıt gelmedi; durumu görev kartından izleyin, gerekirse yeniden deneyin.');
  assert.ok(ileti(govde).classList.contains('hata'));
  assert.ok(sinifli(govde, 'gv-dugme').every((d) => !d.disabled), 'düğmeler yeniden açık');
  await G.ac('G-6');
  YANIT.push({ uc: '/arsivle', asili: true });
  eylemDugmesi(govde, 'arsivle').click();
  await new Promise((r) => setTimeout(r, 80));
  assert.equal(ileti(govde).textContent, 'Yanıt gelmedi; durumu görev kartından izleyin, gerekirse yeniden deneyin.', 'kayıt işaretinde de');
});

test('odak göstergesi: arşive giden ya da listeden düşen görevde kalkar; arşivdeki görev odak olmaz', async () => {
  const { odak, M, govde } = await acikPanel([gorev('G-6', 'bitti'), gorev('G-1', 'suruyor')], 'G-6');
  assert.deepEqual([odak.hidden, M.odak()], [false, 'G-6']);
  durumYolla(gorev('G-6', 'bitti', { arsiv: true }));
  assert.deepEqual([odak.hidden, M.odak(), govde.dataset.gorunum], [true, '', 'ayrinti'], 'arşive gitti: ayrıntı kalır, odak kalkar');
  await M.ac('G-6');
  assert.equal(M.odak(), '', 'arşivdeki görev açılınca odak olmaz');
  await M.ac('G-1');
  YANIT.push({ uc: '/soz', status: 200, json: { tamam: true } });
  yay(liste([gorev('G-6', 'bitti', { arsiv: true })]));
  assert.deepEqual([odak.hidden, M.odak()], [true, ''], 'listeden düşen görev');
  const k = await acikPanel([gorev('G-6', 'bitti')], 'G-6');
  YANIT.push({ uc: '/arsivle', status: 200, json: { tamam: true, metin: 'G-6 arşivlendi', gorev: gorev('G-6', 'bitti', { arsiv: true }) } });
  eylemDugmesi(k.govde, 'arsivle').click(); await bekle(); await bekle();
  assert.deepEqual([k.odak.hidden, k.M.odak()], [true, ''], 'Arşivle yanıtıyla da');
});

test('Escape: gösterim penceresi ya da posta önizlemesi açıkken görev ayrıntısı kapanmaz (tek Escape tek katman)', async () => {
  const { govde, yazi, w, doc } = await acikPanel([SEO()], 'G-12');
  const ACIK = KONSOL.slice(KONSOL.indexOf('\n', KONSOL.indexOf('// ACIK-PENCERE-BAS')) + 1, KONSOL.indexOf('// ACIK-PENCERE-SON'));
  const { acikPencere } = new Function(`"use strict";\nconst document = undefined, window = undefined;\n${ACIK}\nreturn { acikPencere };`)();
  for (const [ad, nesne] of [['maestroPencere', { liste: () => [{ id: 'p1' }] }], ['maestroPosta', { liste: () => [{ tid: 't_1' }] }]]) {
    w[ad] = nesne;
    assert.equal(acikPencere(doc, w), true);
    tus(yazi, 'Escape');
    assert.equal(govde.dataset.gorunum, 'ayrinti', ad + ' açıkken ayrıntı kapanmaz (o katmanı kendi modülü kapatır)');
    delete w[ad];
  }
  w.maestroPencere = { liste: () => { throw new Error('x'); } };
  tus(yazi, 'Escape');
  assert.equal(govde.dataset.gorunum, 'ayrinti', 'okunamazsa dokunmaz');
  w.maestroPencere = { liste: () => [] }; w.maestroPosta = { liste: () => [] };
  tus(yazi, 'Escape');
  assert.equal(govde.dataset.gorunum, 'liste', 'üstte yalnız görev ayrıntısı varken kapanır');
});

test('sohbet satırı defterdeki güncel başlığı gösterir (çiplerle aynı yoldan); defterde yoksa olaydaki başlık', async () => {
  const { akis, M } = await acikPanel([]);
  const satir = (id, baslik) => { const d = new Dugum('div'); d.append('yedek'); akis.append(d); yay({ t: 'gorev_satir', id, olay: 'acildi', baslik, dugum: d }); return d; };
  const a = satir('G-12', 'Eski ad'), b = satir('G-99', 'Yalnız olayda');
  const ad = (d) => sinifli(d, 'gv-satir-ad')[0].textContent;
  assert.deepEqual([ad(a), ad(b)], ['Eski ad', 'Yalnız olayda'], 'liste gelmeden olaydaki başlık');
  yay(liste([{ ...SEO(), baslik: 'SEO (güncel)' }]));
  assert.deepEqual([ad(a), ad(b)], ['SEO (güncel)', 'Yalnız olayda']);
  durumYolla({ ...SEO(), baslik: 'SEO (yeniden adlandı)' });
  assert.equal(ad(a), 'SEO (yeniden adlandı)', 'başlık değişince yerinde');
  const c = satir('G-12', 'Olaydaki ad');
  assert.equal(ad(c), 'SEO (yeniden adlandı)', 'yeni satır da defterden');
  yay(liste([]));
  assert.equal(ad(a), 'Eski ad', 'defterden düşünce olaydaki başlık');
  assert.ok(M);
});
