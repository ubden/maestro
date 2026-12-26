// bekleyenler_sayfa.test.mjs — Bekleyenler şeridi ve sohbet kartı (etkileşimli sohbet 4. aşama, Paket F; 2026-12-14): static/bekleyenler.js,
// gorevler.js'in rozeti ve konsol.js köprüsü. Sahte DOM, sahte fetch, sahte localStorage:
//   kaynak     innerHTML yok, içe aktarım yok, fetch yalnız görev uçlarına; konsol.js köprüsü tek satır; index.html sırası
//   saf        şerit parçaları, kart koşulu, satır rotası, satır düğmeleri, istek gövdesi, sonuç iletisi
//   kart       yalnız bağlanınca / 30 dk gizli kaldıktan sonra görünür olunca, toplam > 0 ve imza son görülenden farklıysa; yerinde
//              güncelleme (tek kart); "Gizle" imza değişene dek; sıfıra inince kalkar; yeniden bağlanınca görünen kart geri gelir;
//              Ortak okunmadan bağlanınca ilk olayda bir daha bakılır; --yayinla başlıklı kart (imza ve Gizle beklenmez)
//   bağlantı   #onaylar/onay, #onaylar/devir, #gorev/G-n (açık modül varsa doğrudan); kalıp dışı kimliğe bağlantı ve düğme yok
//   düğmeler   Başlat (/soz, yalnız eylem adı), Gizle (/gizle), İncelemeyi kapat (/kapat); çift tıklama tek istek; 403 / 409 / ağ iletisi
//   güvenlik   satır metni ham: DOM'da öğe doğmaz, öznitelikte yok; masa kipinde hiçbir şey; rozet Görevler düğmesinde
// node --test bekleyenler_sayfa.test.mjs
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const KOK = new URL('../pi/panel/static/', import.meta.url);
const oku = (ad) => readFileSync(new URL(ad, KOK), 'utf8');
const yorumsuz = (s) => s.replace(/\/\*[\s\S]*?\*\//g, '').replace(/(^|[^:'"`\\])\/\/[^\n]*/g, '$1');
const KAYNAK = oku('bekleyenler.js'), KONSOL = oku('konsol.js'), HTML = oku('index.html');
if (typeof globalThis.CustomEvent !== 'function') globalThis.CustomEvent = class extends Event { constructor(t, o) { super(t); this.detail = o && o.detail; } };

// ---------------------------------------------------------------------------------------------------- sahte DOM (gorevler_sayfa.test.mjs ile aynı)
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
  uyar(s) { return s.startsWith('.') ? this.className.split(' ').includes(s.slice(1)) : this.tagName === s; }
  querySelectorAll(s) { const l = []; const gez = (d) => { for (const c of d.children) { if (c.uyar(s)) l.push(c); gez(c); } }; gez(this); return l; }
  querySelector(s) { return this.querySelectorAll(s)[0] || null; }
}
const idBul = (kok, id) => { for (const c of kok.children) { if (c.id === id) return c; const d = idBul(c, id); if (d) return d; } return null; };
const hepsi = (kok) => { const l = []; const gez = (d) => { for (const c of d.children) { l.push(c); gez(c); } }; gez(kok); return l; };
const sinifli = (kok, s) => kok.querySelectorAll('.' + s);
const bekle = () => new Promise((r) => setTimeout(r, 0));

const ISTEK = [], YANIT = [];                       // sahte fetch: istekler; YANIT: {uc (adres parçası), status, bekle, ag}
globalThis.fetch = async (url, init = {}) => {
  ISTEK.push({ url, init, govde: init.body ? JSON.parse(init.body) : undefined });
  const i = YANIT.findIndex((y) => String(url).includes(y.uc || ''));
  const y = i >= 0 ? YANIT.splice(i, 1)[0] : init.method === 'POST' ? { status: 200, json: { tamam: true, sirada: 0 } } : { status: 404, json: {} };
  if (y.bekle) await y.bekle;
  if (y.ag) throw new TypeError('Failed to fetch');
  return { ok: y.status >= 200 && y.status < 300, status: y.status, json: async () => y.json || {} };
};
const postlar = () => ISTEK.filter((x) => x.init.method === 'POST');
function depo() { const m = new Map(); return { m, getItem: (k) => (m.has(k) ? m.get(k) : null), setItem: (k, v) => { m.set(k, String(v)); } }; }

let sayac = 0;
async function sayfa({ masa = false, ls = depo(), gorevlerYok = false, ekle = {} } = {}) {
  await bekle(); await bekle();
  const e = (ad, id, ek) => Object.assign(new Dugum(ad), id ? { id } : {}, ek || {});
  const body = e('body'); body._bagli = true;
  const header = e('header'), onay = e('button', 'onaylarAc'), ayar = e('button', 'ayarAc');
  header.append(onay, ayar);
  const orta = e('main', null, { className: 'orta' }), sahne = e('div', 'sahne'), ajanlar = e('div', 'ajanlar');
  orta.append(sahne, e('div', 'gorevYuva'));
  const konsol = e('section', 'konsol'), akis = e('div', 'akis'), giris = e('form', 'giris'), yazi = e('textarea', 'yazi', { value: '' });
  giris.append(yazi); konsol.append(akis, ajanlar, giris);
  const sesli = e('input', 'sesliYanit', { checked: false }), tts = e('select', 'aTts', { value: '' });
  body.append(header, orta, konsol, sesli, tts);
  const doc = { documentElement: { dataset: masa ? { masa: '1' } : {} }, head: new Dugum('head'), body, activeElement: null, _olay: {}, hidden: false,
    createElement: (ad) => new Dugum(ad), createElementNS: (_, ad) => new Dugum(ad), createTextNode: (m) => new Dugum('#text', m),
    getElementById: (id) => idBul(body, id), querySelector: (s) => (s === 'header' ? header : null),
    addEventListener(t, f) { (this._olay[t] ||= []).push(f); } };
  globalThis.document = doc;
  const loc = { hash: '', pathname: '/', search: '' }, w = new EventTarget();
  Object.assign(w, { location: loc, history: { replaceState: (_, __, u) => { loc.hash = String(u).startsWith('#') ? String(u) : ''; } },
    matchMedia: () => ({ matches: false, addEventListener() {} }), maestroEkart: { bid: () => '3fa9c2d1e0b7' }, localStorage: ls }, ekle);
  globalThis.window = w;
  ISTEK.length = 0; YANIT.length = 0;
  const G = gorevlerYok ? null : await import('../pi/panel/static/gorevler.js?s=' + (++sayac));
  const B = await import('../pi/panel/static/bekleyenler.js?s=' + (++sayac));
  return { G, B, doc, w, body, orta, akis, yazi, sesli, tts, ls, serit: idBul(body, 'bekleyenlerSerit'), ust: idBul(body, 'gorevlerAc') };
}
const yay = (detail) => window.dispatchEvent(new CustomEvent('maestro-gorev', { detail }));
const SIMDI = Math.floor(Date.now() / 1000);
const IMZA = 'a1b2c3d4e5f60718', IMZA2 = '0f1e2d3c4b5a6978', IMZA3 = '9999888877776666';
function ozet(ek = {}) {
  return { imza: IMZA, toplam: 3, oneri: 1, metin: '2 onay · 1 görev · 1 öneri', onay: { yerel: 1, posta: 0, ortak: 1, ortak_hata: '' }, devir: 0,
    gorev: { girdi: ['G-12'], inceleme: [], oneri: ['G-15'] }, okunamadi: [], an: SIMDI,
    satirlar: [{ tur: 'yerel', id: 'req-1', metin: 'Bash · Geçici klasörü sil' }, { tur: 'ortak', id: 'O-17', metin: 'feride · Ekim ekstresi' },
      { tur: 'gorev', id: 'G-12', durum: 'girdi', metin: 'SEO çalışması' }, { tur: 'gorev', id: 'G-15', durum: 'oneri', metin: 'Yedek denetimi' }], ...ek };
}
const SIFIR = (ek = {}) => ozet({ imza: IMZA3, toplam: 0, oneri: 0, metin: 'bekleyen yok', onay: { yerel: 0, posta: 0, ortak: 0, ortak_hata: '' },
  gorev: { girdi: [], inceleme: [], oneri: [] }, satirlar: [], ...ek });
const liste = (b, baglanti = true) => ({ t: 'gorev_liste', gorevler: [], bekleyenler: b, baglanti, an: SIMDI });
const olay = (b, ek = {}) => ({ t: 'bekleyenler', baslik: '', ...b, ...ek });
const kartlar = (akis) => sinifli(akis, 'bk-kart');
const kart = (akis) => kartlar(akis)[0];
function gorunurluk(doc, gizli) { doc.hidden = gizli; for (const f of doc._olay.visibilitychange || []) f.call(doc, { type: 'visibilitychange' }); }
function zaman(fark) { const g = Date.now; Date.now = () => g() + fark; return () => { Date.now = g; }; }

// ---------------------------------------------------------------------------------------------------- kaynak
test('kaynak: innerHTML yok, içe aktarım yok, fetch yalnız görev uçlarına; konsol.js köprüsü tek satır; index.html sırası', () => {
  assert.doesNotMatch(KAYNAK, /innerHTML|outerHTML|insertAdjacentHTML/, 'kaynakta (yorum dahil) HTML basan API geçmez');
  const s = yorumsuz(KAYNAK);
  assert.doesNotMatch(s, /\beval\(|new Function|document\.write|srcdoc|setAttribute\('href'|\.src\s*=/);
  assert.doesNotMatch(s, /^\s*import\s/m, 'durağan içe aktarım yok');
  assert.doesNotMatch(s, /X-Maestro-Yerel|Bearer|'\/api\/gorev'|\/api\/kart|\/api\/posta|\/api\/ortak|Notification|speechSynthesis|new Audio|\.play\(/,
    'yerel anahtar, CLI ucu, kart / posta / Ortak ucu, bildirim ve ses yok');
  assert.deepEqual([...new Set([...s.matchAll(/fetch\(\s*([^,)]+)/g)].map((m) => m[1].trim()))], ["'/api/gorevler/' + id + '/' + EYLEM[ad].uc"]);
  assert.match(s, /headers: \{ 'Content-Type': 'application\/json', 'X-Maestro-Posta': '1' \}/, 'kapı: gorevler.js ile aynı başlık');
  assert.ok(KAYNAK.split('\n').length <= 300, 'bekleyenler.js küçük kalır');
  assert.match(KONSOL, /^ {4}case 'bekleyenler': gorevOlay\(o\); break;/m, 'köprü: masada yayılmayan gorevOlay');
  assert.equal((KONSOL.match(/bekleyenler/g) || []).length, 2, 'konsol.js\'e yalnız köprü satırı');
  const i = (ad) => HTML.indexOf(`<script type="module" src="${ad}"></script>`);
  assert.ok(i('gorevler.js') > 0 && i('gorevler.js') < i('bekleyenler.js') && i('bekleyenler.js') < i('konsol.js'), 'gorevler.js → bekleyenler.js → konsol.js');
});

// ---------------------------------------------------------------------------------------------------- saf
test('saf: şerit parçaları, kart koşulu, satır rotası ve düğmeleri, istek gövdesi, sonuç iletisi', async () => {
  const { B } = await sayfa();
  assert.deepEqual(B.parcalar(ozet()).map((p) => [p.yazi, p.rota]), [['2 onay', '#onaylar/onay'], ['1 görev', '#gorev'], ['1 öneri', '#gorev']]);
  assert.deepEqual(B.parcalar(ozet({ devir: 2, onay: { yerel: 1, posta: 0, ortak: 0, ortak_hata: 'okunamadı' }, okunamadi: ['ortak', 'x'] })).map((p) => [p.yazi, p.rota]),
    [['1 onay', ''], ['2 devir', '#onaylar/devir'], ['1 görev', '#gorev'], ['1 öneri', '#gorev'], ['Ortak onayları okunamadı', '']], 'yerel kart Ortak penceresine bağlanmaz');
  assert.equal(B.parcalar(ozet({ onay: { ortak_hata: 'bekleniyor' }, okunamadi: ['ortak'] })).at(-1).yazi, 'Ortak onayları okunuyor');
  assert.deepEqual(B.parcalar(SIFIR()), []);
  assert.deepEqual(B.parcalar({ ...SIFIR(), onay: { yerel: 0, posta: 0, ortak: 0, ortak_hata: '', ortak_kapali: true } }), [], 'Ortak bu kurulumda kapalı: uyarı satırı yok');
  assert.deepEqual([B.kartGerek(ozet(), ''), B.kartGerek(ozet(), IMZA), B.kartGerek(SIFIR(), ''), B.kartGerek({ toplam: 3, imza: 'x' }, ''), B.kartGerek(null, '')],
    [true, false, false, false, false]);
  const r = (tur, id, durum) => B.satirBag({ tur, id, durum });
  assert.deepEqual([r('ortak', 'O-17'), r('devir', 'ABC-39'), r('gorev', 'G-12', 'girdi'), r('gorev', 'G-12', 'oneri'), r('yerel', 'r1'), r('posta', 't_0123456789'),
    r('ortak', 'O-17"><x'), r('gorev', '../x', 'girdi'), r('gorev', 'G-12', 'bitti'), r('devir', 'javascript:x')],
  ['#onaylar/onay', '#onaylar/devir', '#gorev/G-12', '#gorev/G-12', '', '', '', '', '', '']);
  assert.deepEqual([B.satirEylemleri({ tur: 'gorev', id: 'G-1', durum: 'oneri' }), B.satirEylemleri({ tur: 'gorev', id: 'G-1', durum: 'inceleme' }),
    B.satirEylemleri({ tur: 'gorev', id: 'G-1', durum: 'girdi' }), B.satirEylemleri({ tur: 'gorev', id: 'G-1x', durum: 'oneri' })], [['baslat', 'gizle'], ['kapat'], [], []]);
  assert.deepEqual(B.istekGovdesi('baslat', { b: '3fa9c2d1e0b7', sesli: true, tts: 'eleven_v4' }), { eylem: 'baslat', b: '3fa9c2d1e0b7', sesli: true, tts_model: 'eleven_v4' });
  assert.deepEqual(B.istekGovdesi('baslat', { b: '<x>', tts: 'x' }), { eylem: 'baslat', b: '', sesli: false }, 'istemci cümle yollamaz; bozuk b boş');
  assert.deepEqual([B.istekGovdesi('gizle'), B.istekGovdesi('kapat')], [{}, {}]);
  assert.deepEqual([200, 403, 409, 429, 500, 0].map((d) => B.sonucYazi('baslat', d).hata), [false, true, true, true, true, true]);
  assert.equal(B.sonucYazi('gizle', 200).yazi, 'Tamam');
});

// ---------------------------------------------------------------------------------------------------- şerit ve rozet
test('şerit: Görevler panelinin üstünde, özet gelene dek gizli, "Bekleyen yok"; rozet Görevler düğmesinde (toplam)', async () => {
  const { orta, serit, ust } = await sayfa();
  assert.deepEqual(orta.children.map((d) => d.id), ['sahne', 'bekleyenlerSerit', 'gorevler', 'gorevYuva']);
  assert.equal(serit.hidden, true);
  yay(liste(SIFIR()));
  assert.equal(serit.hidden, false);
  assert.deepEqual(serit.children.map((d) => d.textContent), ['Bekleyenler', 'Bekleyen yok']);
  const rozet = sinifli(ust, 'ag-rozet')[0];
  assert.equal(rozet.hidden, true, 'toplam 0: rozet yok');
  yay(olay(ozet()));
  assert.deepEqual(serit.children.map((d) => [d.tagName, d.textContent, d.href]), [['span', 'Bekleyenler', undefined], ['a', '2 onay', '#onaylar/onay'],
    ['a', '1 görev', '#gorev'], ['a', '1 öneri', '#gorev']]);
  assert.deepEqual([rozet.hidden, rozet.textContent, rozet.dataset.durum], [false, '3', 'bekliyor'], 'rozet: Bekleyenler toplamı');
  assert.match(ust.title, /Bekleyenler: 2 onay · 1 görev · 1 öneri$/);
  const s2 = await sayfa({ gorevlerYok: true });
  assert.deepEqual(s2.orta.children.map((d) => d.id), ['sahne', 'bekleyenlerSerit', 'gorevYuva'], 'gorevler.js yoksa da şerit sahnede kalır');
});

// ---------------------------------------------------------------------------------------------------- kart koşulları
test('kart: bağlanınca, toplam > 0 ve imza bu tarayıcıda görülmemişse; olay tek başına kart çıkarmaz; imza localStorage\'a', async () => {
  const ls = depo();
  let s = await sayfa({ ls });
  yay(olay(ozet()));
  assert.equal(kartlar(s.akis).length, 0, 'bağlanma / görünürlük anı değil: yalnız şerit');
  yay(liste(ozet(), false));
  assert.equal(kartlar(s.akis).length, 0, 'toplu liste yenilemesi (arşiv temizliği) bağlanma anı değil');
  yay(liste(ozet()));
  assert.equal(kartlar(s.akis).length, 1);
  assert.equal(ls.m.get(s.B.ANAHTAR), IMZA);
  assert.equal(s.akis.scrollTop, 1000, 'yeni kart görünsün');
  s = await sayfa({ ls });                           // aynı tarayıcıda yeniden yükleme: imza görüldü
  yay(liste(ozet()));
  assert.equal(kartlar(s.akis).length, 0, 'aynı küme ikinci kez çıkmaz');
  yay(liste(ozet({ imza: IMZA2 })));
  assert.equal(kartlar(s.akis).length, 1, 'küme değişti: çıkar');
  s = await sayfa({ ls: depo() });
  yay(liste(SIFIR()));
  assert.equal(kartlar(s.akis).length, 0, 'toplam 0: kart yok');
  yay(liste(SIFIR({ imza: IMZA2, oneri: 1, gorev: { girdi: [], inceleme: [], oneri: ['G-15'] } })));
  assert.equal(kartlar(s.akis).length, 0, 'yalnız öneri: kendiliğinden kart yok (yorgunluk)');
});

test('kart: 30 dk gizli kaldıktan sonra görünür olunca; daha kısa gizlilikte çıkmaz', async () => {
  const s = await sayfa();
  yay(liste(SIFIR()));
  gorunurluk(s.doc, true);
  yay(olay(ozet()));
  let geri = zaman(29 * 60 * 1000);
  gorunurluk(s.doc, false);
  geri();
  assert.equal(kartlar(s.akis).length, 0, '29 dk: çıkmaz');
  gorunurluk(s.doc, true);
  geri = zaman(31 * 60 * 1000);
  gorunurluk(s.doc, false);
  geri();
  assert.equal(kartlar(s.akis).length, 1, '31 dk: çıkar');
  assert.equal(s.ls.m.get(s.B.ANAHTAR), IMZA);
});

test('kart: yerinde güncellenir (tek kart, aynı düğüm); sıfıra inince kendiliğinden kalkar', async () => {
  const s = await sayfa();
  yay(liste(ozet()));
  const k = kart(s.akis);
  s.akis.append(new Dugum('div'));                   // sohbet sürdü
  yay(olay(ozet({ imza: IMZA2, toplam: 4, metin: '3 onay · 1 görev · 1 öneri', onay: { yerel: 1, posta: 1, ortak: 1, ortak_hata: '' },
    satirlar: [...ozet().satirlar, { tur: 'posta', id: 't_0123456789', metin: 'Teklif yanıtı' }] })));
  assert.equal(kartlar(s.akis).length, 1);
  assert.equal(kart(s.akis), k, 'aynı düğüm, yerinde');
  assert.equal(s.akis.children.indexOf(k), 0, 'yer değiştirmez');
  assert.equal(sinifli(k, 'bk-ozet')[0].textContent, '3 onay · 1 görev · 1 öneri');
  assert.ok(sinifli(k, 'bk-satir').some((d) => d.dataset.tur === 'posta'));
  assert.equal(s.ls.m.get(s.B.ANAHTAR), IMZA2, 'görünen güncelleme görüldü sayılır');
  yay(olay(SIFIR()));
  assert.equal(kartlar(s.akis).length, 0, 'sıfır: kalktı');
  yay(olay(ozet({ imza: IMZA })));
  assert.equal(kartlar(s.akis).length, 0, 'kalkan kart olayla geri gelmez');
});

test('Gizle: imza değişene dek saklar; aynı imzayla bağlanınca çıkmaz, değişince çıkar', async () => {
  const ls = depo();
  let s = await sayfa({ ls });
  yay(liste(ozet()));
  const g = sinifli(kart(s.akis), 'bk-gizle')[0];
  assert.equal(g.textContent, 'Gizle');
  g.click();
  assert.equal(kartlar(s.akis).length, 0);
  assert.equal(ls.m.get(s.B.ANAHTAR), IMZA);
  yay(olay(ozet({ imza: IMZA2 })));
  assert.equal(kartlar(s.akis).length, 0, 'gizlenen kart olayla geri gelmez');
  yay(liste(ozet({ imza: IMZA2 })));
  assert.equal(kartlar(s.akis).length, 1, 'yeniden bağlanınca: imza değişmiş');
  sinifli(kart(s.akis), 'bk-gizle')[0].click();
  s = await sayfa({ ls });
  yay(liste(ozet({ imza: IMZA2 })));
  assert.equal(kartlar(s.akis).length, 0, 'yeni sayfada da gizli (localStorage)');
});

test('yeniden bağlanma: görünen kart geçmiş yeniden çizilince geri gelir; Ortak okunmadan bağlanınca ilk olayda bakılır', async () => {
  let s = await sayfa();
  yay(liste(ozet()));
  s.akis.textContent = '';                           // konsol.js 'gecmis': akış yeniden çizilir
  yay(liste(ozet()));
  assert.equal(kartlar(s.akis).length, 1, 'imza aynı olsa da görünen kart geri gelir');
  s = await sayfa();
  yay(liste(SIFIR({ onay: { yerel: 0, posta: 0, ortak: 0, ortak_hata: 'bekleniyor' }, okunamadi: ['ortak'] })));
  assert.equal(kartlar(s.akis).length, 0);
  yay(olay(ozet({ imza: IMZA2 })));
  assert.equal(kartlar(s.akis).length, 1, 'Ortak okununca gelen ilk olay bağlanma anı sayılır');
  s = await sayfa();
  yay(liste(SIFIR({ onay: { yerel: 0, posta: 0, ortak: 0, ortak_hata: 'bekleniyor' }, okunamadi: ['ortak'] })));
  const geri = zaman(31000);
  yay(olay(ozet({ imza: IMZA2 })));
  geri();
  assert.equal(kartlar(s.akis).length, 0, '30 sn sonra gelen olay bağlanma anı değil');
});

test('yayın (--yayinla): başlıklı kart; imza görülmüş ya da gizlenmiş olsa da; tekrar ikinci kart çıkarmaz; yalnız öneri de olur', async () => {
  const ls = depo();
  ls.setItem('maestro.bekleyenler.imza', IMZA);
  const s = await sayfa({ ls });
  yay(liste(ozet()));
  assert.equal(kartlar(s.akis).length, 0);
  yay(olay(ozet(), { baslik: 'Günaydın', yayin: true }));
  assert.equal(kartlar(s.akis).length, 1);
  assert.equal(sinifli(kart(s.akis), 'bk-baslik')[0].textContent, 'Günaydın');
  yay(olay(ozet(), { baslik: 'Günaydın', yayin: true }));
  assert.equal(kartlar(s.akis).length, 1, 'aynı komut yinelenince ikinci kart yok');
  yay(olay(ozet({ imza: IMZA2 })));
  assert.equal(sinifli(kart(s.akis), 'bk-baslik')[0].textContent, 'Günaydın', 'yerinde güncellemede başlık kalır');
  sinifli(kart(s.akis), 'bk-gizle')[0].click();
  yay(olay(SIFIR({ imza: IMZA3, oneri: 1, gorev: { girdi: [], inceleme: [], oneri: ['G-15'] }, satirlar: [{ tur: 'gorev', id: 'G-15', durum: 'oneri', metin: 'x' }] }),
    { baslik: 'Günaydın', yayin: true }));
  assert.equal(kartlar(s.akis).length, 1, 'açık istek: Gizle beklenmez; yalnız öneri de başlıklı kartta');
  yay(olay(SIFIR(), { baslik: 'Günaydın', yayin: true }));
  assert.equal(kartlar(s.akis).length, 0, 'hiçbir şey yoksa kart yok');
  yay(olay(ozet({ imza: IMZA2 }), { baslik: '', yayin: true }));
  assert.deepEqual([kartlar(s.akis).length, sinifli(kart(s.akis), 'bk-baslik')[0].textContent], [1, 'Bekleyenler'], 'başlığı atılan kart yine çıkar, başlıksız');
});

// ---------------------------------------------------------------------------------------------------- bağlantılar ve düğmeler
test('bağlantılar: sabit rotalar; açık modül varsa doğrudan açar; kalıp dışı kimliğe bağlantı yok', async () => {
  const acilan = [];
  const s = await sayfa({ ekle: { maestroOnaylar: { ac: (x) => acilan.push(['onaylar', x]) } } });
  s.w.maestroPosta = { odakla: (t) => acilan.push(['posta', t]) };
  yay(liste(ozet({ devir: 1, toplam: 5, onay: { yerel: 1, posta: 1, ortak: 1, ortak_hata: '' }, satirlar: [...ozet().satirlar, { tur: 'devir', id: 'ABC-39', metin: 'Devir' },
    { tur: 'posta', id: 't_0123456789', metin: 'Teklif' }, { tur: 'ortak', id: 'O-1"><img', metin: 'kötü' }, { tur: 'gorev', id: 'G-1/../soz', durum: 'oneri', metin: 'kötü' }] })));
  const k = kart(s.akis), a = k.querySelectorAll('a');
  assert.deepEqual(a.map((x) => [x.textContent, x.href]), [['Aç', '#onaylar/onay'], ['Aç', '#gorev/G-12'], ['Aç', '#gorev/G-15'], ['Aç', '#onaylar/devir']]);
  const e = a[0].click();
  assert.deepEqual([acilan.at(-1), e.defaultPrevented], [['onaylar', 'onay'], true]);
  a[3].click();
  assert.deepEqual(acilan.at(-1), ['onaylar', 'devir']);
  const gAc = []; s.w.maestroGorevler = { ac: (id) => gAc.push(id) };
  a[1].click();
  assert.deepEqual(gAc, ['G-12']);
  delete s.w.maestroGorevler;
  assert.equal(a[2].click().defaultPrevented, false, 'modül yoksa adres (hashchange) yedeği');
  sinifli(k, 'bk-ac').find((d) => d.textContent === 'Önizleme').click();
  assert.deepEqual(acilan.at(-1), ['posta', 't_0123456789']);
  const kotu = sinifli(k, 'bk-satir').filter((d) => /kötü/.test(d.textContent));
  assert.equal(kotu.length, 2);
  for (const d of kotu) assert.equal(hepsi(d).filter((x) => x.tagName === 'a' || x.tagName === 'button').length, 0, 'bağlantı ve düğme yok');
  assert.equal(sinifli(k, 'bk-no').map((d) => d.textContent).join(','), 'O-17,G-12,G-15,ABC-39', 'yerel / posta kimliği ve kalıp dışı kimlik gösterilmez');
});

test('düğmeler: Başlat /soz (yalnız eylem adı), Gizle /gizle, İncelemeyi kapat /kapat; çift tıklama tek istek; 403 iletisi', async () => {
  const s = await sayfa();
  s.sesli.checked = true; s.tts.value = 'eleven_v4';
  yay(liste(ozet({ gorev: { girdi: ['G-12'], inceleme: ['G-9'], oneri: ['G-15'] }, toplam: 4,
    satirlar: [...ozet().satirlar, { tur: 'gorev', id: 'G-9', durum: 'inceleme', metin: 'Rapor' }] })));
  const dg = (ad, id) => sinifli(kart(s.akis), 'bk-eylem').find((d) => d.dataset.eylem === ad && d.getAttribute('aria-label').startsWith(id));
  assert.deepEqual(sinifli(kart(s.akis), 'bk-eylem').map((d) => [d.getAttribute('aria-label'), d.dataset.eylem]),
    [['G-15: Başlat', 'baslat'], ['G-15: Gizle', 'gizle'], ['G-9: İncelemeyi kapat', 'kapat']], 'girdi görevinde düğme yok');
  let birak; const kapi = new Promise((r) => { birak = r; });
  YANIT.push({ uc: '/soz', status: 200, bekle: kapi });
  dg('baslat', 'G-15').click();
  dg('baslat', 'G-15').click();
  assert.equal(dg('baslat', 'G-15').disabled, true, 'istek sürerken kilitli');
  birak(); await bekle(); await bekle();
  assert.equal(postlar().length, 1, 'çift tıklama tek istek');
  assert.deepEqual([postlar()[0].url, postlar()[0].govde], ['/api/gorevler/G-15/soz', { eylem: 'baslat', b: '3fa9c2d1e0b7', sesli: true, tts_model: 'eleven_v4' }]);
  assert.equal(postlar()[0].init.headers['X-Maestro-Posta'], '1');
  assert.match(kart(s.akis).textContent, /İletildi; Maestro sırası gelince başlar/);
  YANIT.push({ uc: '/gizle', status: 403 });
  dg('gizle', 'G-15').click(); await bekle(); await bekle();
  assert.deepEqual([postlar()[1].url, postlar()[1].govde], ['/api/gorevler/G-15/gizle', {}]);
  assert.match(kart(s.akis).textContent, /Bu tarayıcıdan gönderilemedi/);
  YANIT.push({ uc: '/kapat', ag: true });
  dg('kapat', 'G-9').click(); await bekle(); await bekle();
  assert.equal(postlar()[2].url, '/api/gorevler/G-9/kapat');
  assert.match(kart(s.akis).textContent, /Bağlantı kurulamadı/);
  yay(olay(ozet({ imza: IMZA2 })));                  // G-9 listeden düştü: iletisi de kalkar
  assert.doesNotMatch(kart(s.akis).textContent, /Bağlantı kurulamadı/);
});

// ---------------------------------------------------------------------------------------------------- güvenlik ve masa
test('XSS: satır metni ve başlık ham metin; DOM\'da öğe doğmaz, özniteliğe girmez', async () => {
  const s = await sayfa();
  const kotu = '<img src=x onerror=alert(1)><script>alert(2)</script>[x](javascript:alert(3))';
  yay(olay(ozet({ metin: '<b>x</b>' }), { baslik: '<svg onload=alert(4)>', yayin: true }));
  yay(olay(ozet({ imza: IMZA2, satirlar: ozet().satirlar.map((x) => ({ ...x, metin: kotu })) })));
  const k = kart(s.akis);
  assert.equal(sinifli(k, 'bk-baslik')[0].textContent, '<svg onload=alert(4)>');
  assert.equal(sinifli(k, 'bk-metin').filter((d) => d.textContent === kotu).length, 4);
  for (const d of [...hepsi(k), ...hepsi(s.serit)]) {
    assert.ok(['div', 'span', 'ul', 'li', 'a', 'button'].includes(d.tagName), 'beklenmeyen öğe: ' + d.tagName);
    for (const v of Object.values(d._oz)) assert.doesNotMatch(v, /alert|<|javascript/);
    if (d.tagName === 'a') assert.match(d.href, /^#(onaylar\/(onay|devir)|gorev(\/G-[1-9][0-9]*)?)$/);
  }
});

test('masa kipinde hiçbir şey çizilmez, olaylar yok sayılır', async () => {
  const s = await sayfa({ masa: true });
  assert.equal(s.serit, null);
  assert.equal(document.head.children.length, 0, 'stil eklenmez');
  for (const o of [liste(ozet()), olay(ozet(), { yayin: true, baslik: 'Günaydın' })]) { yay(o); s.B.isle(o); }
  assert.equal(kartlar(s.akis).length, 0);
  assert.equal(s.ls.m.size, 0);
});

test('bozuk özet ve olaylar sayfayı bozmaz', async () => {
  const s = await sayfa();
  for (const b of [null, 'x', [1], {}, { imza: 'kısa', toplam: 1 }, { imza: IMZA, toplam: -1 }, { imza: IMZA, toplam: '3' }]) {
    assert.doesNotThrow(() => { yay(liste(b)); yay(olay(b || {})); });
  }
  assert.equal(s.serit.hidden, true, 'geçersiz özet çizilmez');
  assert.doesNotThrow(() => yay(liste(ozet({ satirlar: [null, 5, 'x', { tur: 'bilinmeyen' }, { tur: 'gorev', id: 'G-1', durum: 'bitti' }], gorev: 'x', onay: null, okunamadi: 'x' }))));
  assert.equal(kartlar(s.akis).length, 1);
  assert.equal(sinifli(kart(s.akis), 'bk-satir').filter((d) => !/^\+/.test(d.textContent)).length, 0, 'tanınmayan satır çizilmez');
});
