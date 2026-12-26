// kutuphane_gor.test.mjs — Kütüphane görüntüleyicileri (2026-12-10): kutuphane.js'in görünüm kaydı ve static/kt/ modüllerinin saf bölümleri.
//   kayıt        görünüm eşlemesi (servisin `gorunum` alanı, yoksa tür / içerik türü / uzantı), her görünümün modül dosyası ve ac() dışa aktarımı
//   güvenlik     sandbox özniteliği seçimi (allow-same-origin hiç yok), giriş yolu denetimi (dizin dışına çıkış), site adresi doğrulaması,
//                kaynakta innerHTML / eval yok, vurgulama metin düğümü parçaları üretir (highlight.js gerçek kitaplıkla)
//   bilet        görüntüleyici içeriği yalnız bağlamın verdiği biletli adresten alır (html çerçevesi, arşiv girişi, yükleme uçları)
//   modüller     video (hız, kısayol, kuyruk), ses (tepe, çalma sırası), görsel (sığdır / yakınlaş), metin (satır, arama, kırpma), arşiv ağacı,
//                3B (zayıf cihaz, kadraj), kart, yükleme (parça planı, etiket)
// Çalıştırma: node --test sunucu/posta/kutuphane_gor.test.mjs
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, existsSync } from 'node:fs';

const KOK = new URL('../pi/panel/static/', import.meta.url);
globalThis.document = { createElement: () => ({}), createElementNS: () => ({}), createTextNode: (m) => String(m), head: {}, addEventListener() {}, removeEventListener() {} };   // body yok: sayfa kurulmaz
globalThis.maestroGenel = { saat: 'Europe/Istanbul', is: 'Europe/Istanbul', ana_pc: 'Ana PC' };   // beklenen saatler bu dilimde: makinenin dilimine bağlı kalmasın
const KT = await import('../pi/panel/static/kutuphane.js');
const yukle = (ad) => import('../pi/panel/static/kt/' + ad + '.js');
const [VIDEO, SES, GORSEL, METIN, HTML, AGAC, MODEL, KART, YUKLE] = await Promise.all(['gor-video', 'gor-ses', 'gor-gorsel', 'gor-metin', 'gor-html', 'gor-agac', 'gor-model3d', 'gor-kart', 'yukle'].map(yukle));
const kaynak = (ad) => readFileSync(new URL(ad, KOK), 'utf8');
const yorumsuz = (s) => s.replace(/\/\*[\s\S]*?\*\//g, '').replace(/(^|[^:'"`\\])\/\/[^\n]*/g, '$1');
const BELIRTEC = 'a_0000000000000077.1.6953a0b0.' + 'A'.repeat(43);

// ==================================================================================================== görünüm kaydı
test('kayıt: 13 görünüm, her birinin modülü var ve ac() dışa aktarır', async () => {
  assert.deepEqual(KT.GORUNUMLER, ['pdf', 'gorsel', 'video', 'ses', 'metin', 'tablo', 'agac', 'html', 'model3d', 'posta', 'harita', 'kitap', 'kart'].sort((a, b) => KT.GORUNUMLER.indexOf(a) - KT.GORUNUMLER.indexOf(b)));
  assert.equal(KT.GORUNUMLER.length, 13);
  for (const [g, k] of Object.entries(KT.GORUNUM)) {
    assert.ok(k.ad && k.renk && KT.SIMGE[k.simge], g + ': ad, renk ve simge');
    if (k.modul === null) { assert.ok(['pdf', 'tablo'].includes(g), g + ' çekirdekte çizilir'); continue; }
    assert.match(k.modul, /^[a-z0-9-]{3,24}$/);
    assert.ok(existsSync(new URL('kt/' + k.modul + '.js', KOK)), 'modül dosyası: ' + k.modul);
    assert.equal(typeof (await yukle(k.modul)).ac, 'function', k.modul + '.ac');
  }
  for (const g of ['harita', 'kitap']) assert.deepEqual([KT.GORUNUM[g].modul, KT.GORUNUM[g].asama], ['gor-kart', 2], g + ': görüntüleyicisi sonraki aşamada, şimdilik kart');
  assert.deepEqual([KT.GORUNUM.posta.modul, KT.GORUNUM.posta.asama], ['gor-posta', undefined], 'e-posta görüntüleyicisi var (0.5.0)');
  assert.equal(typeof YUKLE.ac, 'function');
});

test('kayıt: görünüm servisten gelir; yoksa tür, içerik türü ve uzantıdan türetilir', () => {
  const g = KT.gorunumBul;
  assert.equal(g({ gorunum: 'model3d', tur: 'belge-pdf' }), 'model3d', 'servisin dediği geçerli');
  assert.equal(g({ gorunum: 'uydurma', tur: 'belge-pdf' }), 'pdf', 'bilinmeyen görünüm yok sayılır');
  for (const [k, beklenen] of [[{ tur: 'belge-pdf' }, 'pdf'], [{ tur: 'belge-docx' }, 'pdf'], [{ tur: 'tablo-xlsx' }, 'tablo'], [{ tur: 'sayfa-html' }, 'html'], [{ tur: 'tasarim-html' }, 'html'],
    [{ tur: 'gorsel' }, 'gorsel'], [{ tur: 'video-mp4' }, 'video'], [{ tur: 'diger', mime: 'audio/mpeg' }, 'ses'], [{ tur: 'diger', mime: 'video/webm' }, 'video'], [{ tur: 'diger', mime: 'image/svg+xml' }, 'gorsel'],
    [{ tur: 'diger', mime: 'model/gltf-binary' }, 'model3d'], [{ tur: 'diger', mime: 'text/plain' }, 'metin'], [{ tur: 'diger', mime: 'application/pdf' }, 'pdf'], [{ tur: 'diger', bicim: 'stl' }, 'model3d'],
    [{ tur: 'diger', bicim: 'wav' }, 'ses'], [{ tur: 'diger', ad: 'betik.PY' }, 'metin'], [{ tur: 'diger', bicim: 'zip' }, 'kart'], [{ tur: 'diger', bicim: 'exe' }, 'kart'], [{}, 'kart'], [null, 'kart'], ['x', 'kart']])
    assert.equal(g(k), beklenen, JSON.stringify(k));
  assert.equal(g({ tur: 'diger', bicim: 'zip' }), 'kart', 'arşiv dökümünü servis üretir: `gorunum` gelmediyse (eski servis) ağaç açılmaz');
});

test('kayıt: sekmeler (video, ses, vektör, arşiv, site, 3B, metin ikizi, csv, render bekleyen video)', () => {
  const a = (kart, disa = []) => ({ kart: { id: 'a_0000000000000011', tur: 'diger', ...kart }, disa_aktarim: disa }), s = (dosyalar, ikizler = []) => ({ surum: 1, dosyalar: dosyalar.map((b) => ({ bicim: b })), ikizler: ikizler.map((b) => ({ bicim: b })) });
  const g = (x, y) => { const r = KT.gorunumler(x, y, true, false); return r.liste.map((v) => v.id + ':' + v.bicim).join(' ') + ' | ' + r.varsayilan; };
  assert.equal(g(a({ tur: 'video-mp4', gorunum: 'video' }), s(['mp4', 'vtt'])), 'video:mp4 | video');
  assert.equal(g(a({ gorunum: 'video' }), { surum: 0, dosyalar: [], ikizler: [] }), 'video:mp4 | video', 'sürümü henüz olmayan video da video görünümünde (render durumu) açılır');
  assert.equal(g(a({ gorunum: 'ses' }), s(['wav'])), 'ses:wav | ses');
  assert.equal(g(a({ tur: 'gorsel', gorunum: 'gorsel', alt: 'vektor' }), s(['svg'], ['svgt'])), 'gorsel:svgt | gorsel', 'SVG: temizlenmiş ikiz gösterilir, özgün dosya değil');
  assert.equal(KT.gorunumler(a({ tur: 'gorsel', gorunum: 'gorsel', alt: 'vektor' }), s(['svg']), true, false).liste[0].id, 'onizleme', 'temiz ikizi olmayan SVG görüntüleyicide açılmaz');
  assert.equal(g(a({ gorunum: 'agac', alt: 'arsiv' }), s(['zip'], ['liste'])), 'agac: | agac');
  assert.equal(g(a({ gorunum: 'html', alt: 'site-zip' }), s(['zip'], ['liste'])), 'html: agac: | html');
  const site = KT.gorunumler(a({ gorunum: 'html', alt: 'site-zip' }), s(['zip']), true, false).liste[0];
  assert.deepEqual([site.site, site.betikli, site.ad], [true, true, 'Site']);
  assert.equal(g(a({ gorunum: 'model3d' }), s(['glb'])), 'model3d:glb | model3d');
  assert.equal(g(a({ gorunum: 'metin', alt: 'kod' }), s(['txt'])), 'metin:txt | metin');
  assert.equal(g(a({ gorunum: 'metin', alt: 'belge' }), s(['docx'], ['metin'])), 'metin:metin | metin', 'ofis belgesi düz metin ikiziyle açılır');
  assert.equal(g(a({ gorunum: 'tablo' }), s(['csv'])), 'tablo:izgara | tablo', 'CSV servisin ızgara ucundan');
  assert.equal(g(a({ gorunum: 'kart', alt: 'cad' }), s(['dxf'])), 'kart: | kart');
  for (const x of ['posta', 'harita', 'kitap']) assert.equal(g(a({ gorunum: x }), s(['bin'])), 'kart: | kart', x + ': şimdilik kart');
  assert.equal(g(a({ tur: 'tasarim-html', gorunum: 'html', alt: 'html-sayfa' }), s(['html'])), 'html:html metin:html | html', 'yüklenen HTML: korumalı sayfa + kaynak');
  assert.equal(g(a({ tur: 'belge-pdf', gorunum: 'pdf', alt: 'pdf' }), s(['pdf'])), 'pdf:pdf | pdf');
  assert.equal(KT.gorunumler(a({ tur: 'belge-pdf', gorunum: 'pdf' }), s(['pdf']), false, true).liste[0].id, 'onizleme', 'PDF görüntüleyicisi yoksa önizleme + indirme');
});

test('kayıt: kart rozeti, çipler, süre, render durumu, komşu', () => {
  assert.deepEqual(KT.kartEtiketi({ tur: 'belge-pdf' }), { ad: 'PDF', renk: 'pdf', simge: 'belge', gorunum: 'pdf' }, 'bilinen belge türü eski adını korur');
  assert.equal(KT.kartEtiketi({ tur: 'video-mp4' }).ad, 'Video');
  assert.equal(KT.kartEtiketi({ tur: 'diger', gorunum: 'html', alt: 'site-zip' }).ad, 'Site');
  assert.equal(KT.kartEtiketi({ tur: 'gorsel', gorunum: 'gorsel', alt: 'vektor' }).ad, 'Görsel');
  assert.equal(KT.kartEtiketi({ tur: 'diger', gorunum: 'gorsel', alt: 'vektor' }).ad, 'Vektör');
  const kartlar = [{ id: 'a_0000000000000001', tur: 'belge-pdf' }, { id: 'a_0000000000000002', tur: 'video-mp4' }, { id: 'a_0000000000000003', tur: 'belge-docx' }];
  assert.deepEqual(KT.cipler(null, kartlar), [{ deger: 'pdf', ad: 'Belge', sayi: null }, { deger: 'video', ad: 'Video', sayi: null }], 'eski servis: çipler yüklenen kartlardan, sayısız');
  assert.deepEqual(KT.cipler({ ses: 2, video: 1, uydurma: 9, kart: 0 }, kartlar), [{ deger: 'video', ad: 'Video', sayi: 1 }, { deger: 'ses', ad: 'Ses', sayi: 2 }], 'yeni servis: sayılar servisten, kayıt sırasıyla');
  assert.deepEqual([KT.sureYazi(15), KT.sureYazi(75.4), KT.sureYazi(3725), KT.sureYazi(0), KT.sureYazi(-1), KT.sureYazi('x'), KT.sureYazi(null)], ['0:15', '1:15', '1:02:05', '0:00', '', '', '']);
  assert.deepEqual(KT.renderDurumu({ render: { durum: 'isleniyor' } }), { acik: true, durum: 'isleniyor', yazi: 'işleniyor', hata: '' });
  assert.deepEqual(KT.renderDurumu({ render: { durum: 'hata', hata: 'bellek' } }), { acik: false, durum: 'hata', yazi: 'render hatası', hata: 'bellek' });
  assert.deepEqual([KT.renderDurumu({ render: { durum: 'tamam' } }).yazi, KT.renderDurumu({}).acik, KT.renderDurumu(null).durum], ['', false, '']);
  assert.deepEqual([KT.komsu(kartlar, 'a_0000000000000002', 1), KT.komsu(kartlar, 'a_0000000000000002', -1), KT.komsu(kartlar, 'a_0000000000000003', 1), KT.komsu(kartlar, 'a_0000000000000001', -1), KT.komsu(kartlar, 'yok', 1), KT.komsu(null, 'x', 1)],
    ['a_0000000000000003', 'a_0000000000000001', '', '', '', '']);
  assert.equal(KT.sorguKur({ gorunum: 'video', q: ' a  b ' }), '?gorunum=video&q=a+b');
  assert.equal(KT.sorguKur({ gorunum: '../x', tur: 'uydurma' }), '', 'kalıp dışı görünüm sorguya yazılmaz');
  assert.equal(KT.suzgecDolu({ gorunum: 'ses' }), true);
});

// ==================================================================================================== güvenlik
test('güvenlik: sandbox özniteliği (betik yalnız betikli türde; allow-same-origin hiçbir girdide yok)', () => {
  assert.equal(KT.sandboxSec({ tur: 'sayfa-html' }), '', 'üretilen sayfa: betik kapalı');
  assert.equal(KT.sandboxSec({ tur: 'belge-pdf', alt: 'pdf' }), '', 'okuma görünümü: betik kapalı');
  assert.equal(KT.sandboxSec({ tur: 'tasarim-html' }), 'allow-scripts');
  assert.equal(KT.sandboxSec({ tur: 'diger', betikli: true }), 'allow-scripts');
  assert.equal(KT.sandboxSec({ tur: 'diger', betikli: 'true' }), '', 'yalnız gerçek true');
  assert.equal(KT.sandboxSec({ alt: 'site-zip' }), 'allow-scripts allow-pointer-lock');
  for (const kotu of [null, undefined, {}, { tur: 'allow-same-origin' }, { alt: 'allow-same-origin allow-top-navigation' }, { betikli: 'allow-same-origin' }, { tur: 'tasarim-html', alt: 'allow-same-origin', sandbox: 'allow-same-origin allow-forms' }])
    assert.doesNotMatch(KT.sandboxSec(kotu), /same-origin|top-navigation|popups|forms|modals|downloads/, JSON.stringify(kotu));
  for (const ad of ['kutuphane.js', ...readdirKt()]) {
    const s = yorumsuz(kaynak(ad));
    assert.doesNotMatch(s, /allow-same-origin|allow-top-navigation|allow-popups|allow-forms/, ad + ': tehlikeli sandbox izni yok');
    // Tek ayrıcalık: e-posta görüntüleyicisinin HTML gövde çerçevesi (yalnız orada `srcdoc`; aynı satırda sandbox BOŞ ayarlanır: betik, form, gezinme yok; belge uzak içeriği kapatan CSP taşır)
    const posta = ad === 'kt/gor-posta.js';
    if (posta) { assert.equal((s.match(/\.srcdoc/g) || []).length, 1); assert.match(s, /setAttribute\('sandbox', ''\);[^\n]*\.srcdoc = htmlBelgesi\(/); assert.match(s, /default-src \\'none\\'/); }
    assert.doesNotMatch(posta ? s.replace('.srcdoc = htmlBelgesi(', '') : s, /\.innerHTML|\.outerHTML|insertAdjacentHTML|document\.write|\beval\(|new Function\(|\.srcdoc|createContextualFragment|DOMParser/, ad + ': içerik HTML olarak basılmaz / çalıştırılmaz');
  }
});
function readdirKt() { return ['gor-video', 'gor-ses', 'gor-gorsel', 'gor-metin', 'gor-html', 'gor-agac', 'gor-model3d', 'gor-kart', 'yukle', 'gor-posta', 'gor-koleksiyon', 'donustur'].map((x) => 'kt/' + x + '.js'); }

test('güvenlik: giriş yolu denetimi (dizin dışına çıkış, mutlak yol, ters bölü, denetim karakteri)', () => {
  for (const iyi of ['a.txt', 'src/ana.py', 'bos adli dosya (1).txt', 'türkçe/ş.txt', '%2e%2e/x', '.gizli/.env', 'a/b/c/d/e/f/g/h/i/j/k/l'])
    assert.equal(KT.yolGecerli(iyi), true, iyi);
  for (const kotu of ['', '/etc/passwd', '../x', 'a/../b', 'a/./b', 'a//b', 'a\\b', 'C:/Windows', 'a/\u0000b', 'a\nb', ' a', 'a /b', 'a/', '.', '..', 'a/' + 'b'.repeat(241), 'x'.repeat(601), 'a/b/c/d/e/f/g/h/i/j/k/l/m', null, 7, ['a'], {}])
    assert.equal(KT.yolGecerli(kotu), false, JSON.stringify(kotu));
});

test('güvenlik: site adresi yalnız servisin belirteçli kökünden kurulur', () => {
  const site = { url: `https://ortak.ornek.com/genel/site/${BELIRTEC}/`, giris: 'index.html', kok: '' };
  assert.equal(HTML.siteAdresi(site), site.url + 'index.html');
  assert.equal(HTML.siteAdresi({ ...site, kok: 'site/', giris: 'site/index.html' }, 'site/alt/sayfa 1.html'), site.url + 'alt/sayfa%201.html', 'kök altındaki göreli yol, kodlanmış');
  assert.equal(HTML.siteAdresi({ ...site, url: `/api/ortak/kutuphane/site/${BELIRTEC}/` }), `/api/ortak/kutuphane/site/${BELIRTEC}/index.html`, 'panelin çerezsiz vekili (göreli)');
  for (const kotu of [`http://127.0.0.1:8787/genel/site/${BELIRTEC}/`, `//kotu.example/api/ortak/kutuphane/site/${BELIRTEC}/`, `/api/ortak/kutuphane/site/${BELIRTEC}/../`, `/api/ortak/kutuphane/${BELIRTEC}/`, `/api/ortak/kutuphane/site/kisa/`])
    assert.equal(HTML.siteAdresi({ ...site, url: kotu }), '', kotu);
  for (const kotu of [{ ...site, url: 'javascript:alert(1)' }, { ...site, url: 'https://kotu.example/' }, { ...site, url: site.url + 'x/' }, { ...site, url: site.url.replace('/genel/', '/../genel/') }, { ...site, url: site.url.slice(0, -1) },
    { ...site, url: `https://a.b/genel/site/${BELIRTEC}/?x=1` }, { ...site, url: `https://kullanici:parola@a.b/genel/site/${BELIRTEC}/` }, { ...site, url: null }, null])
    assert.equal(HTML.siteAdresi(kotu), '', JSON.stringify(kotu && kotu.url));
  for (const giris of ['../x.html', 'a/../../x.html', '/mutlak.html', 'a\\b.html', 'a//b.html'])
    assert.equal(HTML.siteAdresi(site, giris), '', giris);
  assert.equal(HTML.siteAdresi({ ...site, kok: 'site/', giris: 'site/index.html' }, 'baska/x.html'), '', 'kök dışındaki giriş açılmaz');
  assert.deepEqual(HTML.sayfalar([{ yol: 'index.html' }, { yol: 'alt/a.HTM' }, { yol: 'stil.css' }, { yol: 7 }, null], ''), ['index.html', 'alt/a.HTM']);
  assert.deepEqual(HTML.sayfalar([{ yol: 'site/index.html' }, { yol: 'dis.html' }], 'site/'), ['site/index.html']);
  assert.deepEqual(HTML.CIHAZLAR.map((d) => [d.id, d.en]), [['tam', 0], ['tablet', 820], ['telefon', 390]]);
});

// ---- sahte DOM (yalnız görüntüleyicilerin kullandığı kadar) ----
class Oge {
  constructor(ad) { this.tagName = String(ad).toUpperCase(); this.oz = {}; this.cocuk = []; this.dataset = {}; this.style = { setProperty() {} }; this.olay = {}; this.className = ''; this.hidden = false; this.isConnected = true;
    this.classList = { add() {}, remove() {}, toggle() {} }; }
  setAttribute(a, v) { this.oz[a] = String(v); } getAttribute(a) { return a in this.oz ? this.oz[a] : null; }
  append(...l) { this.cocuk.push(...l.flat().filter((x) => x != null && x !== false)); } replaceChildren(...l) { this.cocuk = []; this.append(...l); }
  addEventListener(t, f) { (this.olay[t] ||= []).push(f); } removeEventListener() {} closest() { return null; } remove() {}
  get children() { return this.cocuk.filter((x) => x instanceof Oge); }
  bul(f, l = []) { for (const c of this.children) { if (f(c)) l.push(c); c.bul(f, l); } return l; }
  get textContent() { return this.cocuk.map((x) => (x instanceof Oge ? x.textContent : String(x))).join(''); } set textContent(v) { this.cocuk = v ? [String(v)] : []; }
}
function h(etiket, oz, ...cocuk) { const e = new Oge(etiket); for (const [a, d] of Object.entries(oz || {})) { if (d == null || d === false) continue; if (a === 'class') e.className = d; else if (a === 'on') for (const [o, f] of Object.entries(d)) e.addEventListener(o, f); else e.setAttribute(a, d === true ? '' : d); } e.append(...cocuk.flat()); return e; }
function baglam(ek) {
  const cagri = [];
  const c = { kok: new Oge('div'), h, simge: () => new Oge('svg'), boyutYazi: (n) => n + ' B', sureYazi: KT.sureYazi, tarihSaat: KT.tarihSaat, GORUNUM: KT.GORUNUM, uzantiGorunum: KT.uzantiGorunum, dilBul: KT.dilBul, sandboxSec: KT.sandboxSec,
    agacKur: KT.agacKur, yolGecerli: KT.yolGecerli, gorunumBul: KT.gorunumBul, girisPlani: KT.girisPlani, girisSimgesi: KT.girisSimgesi, isOzeti: KT.isOzeti, tahminYazi: KT.tahminYazi, hazirlaDurumu: KT.hazirlaDurumu,
    icerikDurumu: KT.icerikDurumu, pdfVar: true, uyeAc: (x) => cagri.push(['uyeAc', x]), uyeGom: async (k, x) => { cagri.push(['uyeGom', x]); return null; }, pdfAc: async (k, o) => { cagri.push(['pdfAc', await o.url(), !!o.imza]); return null; }, id: 'a_0000000000000077', kart: { id: 'a_0000000000000077', baslik: 'Örnek', tur: 'diger' }, ayrinti: {}, surum: { surum: 3, dosyalar: [], ikizler: [] }, gor: { id: 'html', ad: 'Sayfa', bicim: 'html' },
    dar: false, onizleme: '', gecerli: () => true, cagri, kapiNotu: (j) => j.neden || 'kapı', not() {}, indir: () => cagri.push(['indir']), tazele() {}, git() {}, kardesler: () => [],
    kaynak: { ad: 'x.html', bicim: 'html', boyut: 10, sure: 0, dil: '', url: async () => { cagri.push(['kaynak.url']); return '/api/ortak/kutuphane/a_0000000000000077/icerik?bilet=B1'; } },
    bilet: async (amac, bicim, e) => { cagri.push(['bilet', amac, bicim, e]); return { tamam: true, url: '/api/ortak/kutuphane/a_0000000000000077/' + amac + '?bilet=B2' }; },
    istek: async (yol, govde) => { cagri.push(['istek', yol, govde]); return { tamam: false, http: 404, neden: 'yok' }; }, modul: async (ad) => yukle(ad),
    ileti(b, m) { cagri.push(['ileti', b, m]); }, ...ek };
  return c;
}
globalThis.document = { ...globalThis.document, createElement: (ad) => new Oge(ad), fullscreenElement: null, body: null };

test('bilet: HTML çerçevesi içeriği yalnız biletli adresten alır; sandbox her zaman ayarlıdır', async () => {
  for (const [kart, gor, beklenen] of [[{ tur: 'sayfa-html' }, { id: 'html', ad: 'Sayfa', bicim: 'html', betikli: false }, ''], [{ tur: 'tasarim-html' }, { id: 'html', ad: 'Sayfa', bicim: 'html', betikli: true }, 'allow-scripts'],
    [{ tur: 'belge-pdf' }, { id: 'html', ad: 'Okuma görünümü', bicim: 'html', betikli: false }, '']]) {
    const c = baglam({ kart: { id: 'a_0000000000000077', baslik: 'S', ...kart }, gor });
    await HTML.ac(c);
    const f = c.kok.bul((x) => x.tagName === 'IFRAME');
    assert.equal(f.length, 1);
    assert.equal(f[0].getAttribute('sandbox'), beklenen, kart.tur + ': sandbox özniteliği HER durumda vardır (boş = en kısıtlı)');
    assert.equal(f[0].src, '/api/ortak/kutuphane/a_0000000000000077/icerik?bilet=B1', 'adres biletten');
    assert.equal(f[0].referrerPolicy, 'no-referrer');
    assert.deepEqual(c.cagri.map((x) => x[0]), ['kaynak.url']);
  }
});

test('bilet: site çerçevesi döküm yanıtındaki doğrulanmış adresten; kapı / eski servis iletisi', async () => {
  const site = { url: `/api/ortak/kutuphane/site/${BELIRTEC}/`, giris: 'index.html', kok: '', sure: 1800 };
  let c = baglam({ gor: { id: 'html', ad: 'Site', bicim: '', site: true, betikli: true }, istek: async (yol, govde) => { c.cagri.push(['istek', yol, govde]); return { tamam: true, site, girisler: [{ yol: 'index.html' }, { yol: 'alt/b.html' }, { yol: 'uyg.js' }] }; } });
  await HTML.ac(c);
  let f = c.kok.bul((x) => x.tagName === 'IFRAME')[0];
  assert.equal(f.src, site.url + 'index.html');
  assert.equal(f.getAttribute('sandbox'), 'allow-scripts allow-pointer-lock');
  assert.deepEqual(c.cagri[0], ['istek', '/api/ortak/kutuphane/a_0000000000000077/liste', { surum: 3 }], 'döküm sahibinin kapısından (POST), açık sürümle');
  assert.equal(c.kok.bul((x) => x.tagName === 'OPTION').length, 2, 'giriş seçici: sitedeki HTML sayfaları');
  c = baglam({ gor: { id: 'html', ad: 'Site', bicim: '', site: true, betikli: true }, istek: async () => ({ tamam: true, site: { ...site, url: 'https://kotu.example/' }, girisler: [] }) });
  await HTML.ac(c);
  assert.equal(c.kok.bul((x) => x.tagName === 'IFRAME').length, 0, 'doğrulanamayan adres çerçeveye verilmez');
  assert.match(c.kok.textContent, /doğrulanamadı/);
  c = baglam({ gor: { id: 'html', ad: 'Site', bicim: '', site: true, betikli: true } });   // varsayılan istek: 404
  await HTML.ac(c);
  assert.match(c.kok.textContent, /0\.4\.10/);
});

test('bilet: arşiv ağacı dökümü kapıdan alır; giriş bileti yola bağlıdır; betikli giriş kaynak olarak açılır', async () => {
  const girisler = [{ yol: 'src/ana.py', boyut: 17 }, { yol: 'sayfa.html', boyut: 30 }, { yol: 'veri/tablo.bin', boyut: 5 }, { yol: '../kacak.txt', boyut: 1 }];
  const c = baglam({ gor: { id: 'agac', ad: 'Dosyalar', bicim: '' }, istek: async (yol, govde) => { c.cagri.push(['istek', yol, govde]); return { tamam: true, bicim: 'zip', giris_sayisi: 3, toplam_boyut: 52, tek_giris_acilir: true, girisler, not: '' }; } });
  let acilan = null;
  c.modul = async (ad) => ({ ac: async (ic) => { acilan = { ad, ic }; return null; } });
  await AGAC.ac(c);
  assert.deepEqual(c.cagri[0], ['istek', '/api/ortak/kutuphane/a_0000000000000077/liste', { surum: 3 }]);
  const satirlar = c.kok.bul((x) => x.className.includes('kt-agac-satir'));
  assert.ok(!c.kok.textContent.includes('kacak'), 'dizin dışına çıkan giriş ağaca girmez');
  const tikla = async (ad) => { const b = c.kok.bul((x) => x.className.includes('kt-agac-satir') && x.textContent.includes(ad))[0]; assert.ok(b, ad); b.olay.click[0](); await new Promise((r) => setTimeout(r, 5)); };
  assert.ok(satirlar.length >= 4);
  await tikla('sayfa.html');
  assert.equal(acilan.ad, 'gor-metin', 'HTML girişi çalıştırılmaz: kaynak metin olarak açılır');
  assert.equal(await acilan.ic.kaynak.url(), '/api/ortak/kutuphane/a_0000000000000077/dosya?bilet=B2');
  assert.deepEqual(c.cagri[c.cagri.length - 1], ['bilet', 'dosya', null, { yol: 'sayfa.html' }], 'giriş bileti: amaç dosya + yol');
  await tikla('ana.py');
  assert.deepEqual([acilan.ad, acilan.ic.kaynak.dil, acilan.ic.ic, acilan.ic.kaynak.yol], ['gor-metin', 'python', true, 'src/ana.py']);
  await tikla('tablo.bin');
  assert.equal(acilan.ad, 'gor-kart', 'tanınmayan giriş: önizleme durumu (içe al ve aç / indir)');
  assert.equal(acilan.ic.eylem.durum, 'ice-al', 'çıkmaz kart değil: eylem durumu');
  const d = baglam({ gor: { id: 'agac', ad: 'Dosyalar', bicim: '' } });
  await AGAC.ac(d);
  assert.match(d.cagri.find((x) => x[0] === 'ileti')[2], /0\.4\.10/, 'eski servis: açıklayıcı ileti');
});

// ==================================================================================================== modüllerin saf bölümleri
test('uzantı → görüntüleyici ve vurgulama dili', () => {
  for (const [ad, g] of [['a.PNG', 'gorsel'], ['logo.svg', 'gorsel'], ['k.mp4', 'video'], ['s.flac', 'ses'], ['m.glb', 'model3d'], ['m.STL', 'model3d'], ['index.html', 'metin'], ['uyg.js', 'metin'], ['Dockerfile', 'metin'],
    ['.env', 'metin'], ['veri.csv', 'metin'], ['rapor.pdf', 'kart'], ['x.exe', 'kart'], ['adsiz', 'kart'], ['a/b.c/d', 'kart'], ['', 'kart']]) assert.equal(KT.uzantiGorunum(ad), g, ad);
  assert.equal(KT.uzantiGorunum('sayfa.html'), 'metin', 'arşivdeki HTML çalıştırılmaz: kaynak olarak');
  for (const [ad, ipucu, dil] of [['a.py', '', 'python'], ['a.txt', 'python', 'python'], ['a.ts', '', 'typescript'], ['a.yml', '', 'yaml'], ['a.html', '', 'xml'], ['a.txt', 'text', ''], ['a.txt', '', ''], ['Dockerfile', '', 'dockerfile'],
    ['a.json', 'json', 'json'], ['a.x', '<script>', ''], ['a.sh', 'bash', 'bash']]) assert.equal(KT.dilBul(ad, ipucu), dil, ad + ' ' + ipucu);
});

test('video: hız basamakları, kısayollar (oklar gezinmeye ayrılmış), kuyruk sırası', () => {
  assert.deepEqual([VIDEO.hizDegis(1, 1), VIDEO.hizDegis(1, -1), VIDEO.hizDegis(2, 1), VIDEO.hizDegis(0.5, -1), VIDEO.hizDegis(1.3, 1)], [1.25, 0.75, 2, 0.5, 1.25]);
  assert.deepEqual(['k', ' ', 'j', 'L', 'm', 'f', 'p', '<', '>', '5'].map(VIDEO.kisayol), ['oynat', 'oynat', 'geri', 'ileri', 'sessiz', 'tam', 'pip', 'yavas', 'hizli', 'yuzde5']);
  for (const t of ['ArrowLeft', 'ArrowRight', 'Enter', 'a', '', null]) assert.equal(VIDEO.kisayol(t), '', String(t));
  const isler = [{ id: 'c', durum: 'sirada' }, { id: 'b', durum: 'sirada' }, { id: 'x', durum: 'tamam' }, { id: 'a', durum: 'isleniyor' }];   // yeniden eskiye
  assert.deepEqual([VIDEO.kuyrukYazi(isler, 'a'), VIDEO.kuyrukYazi(isler, 'b'), VIDEO.kuyrukYazi(isler, 'c'), VIDEO.kuyrukYazi(isler, 'x'), VIDEO.kuyrukYazi(null, 'a')], ['sıradaki iş bu', 'önünde 1 iş var', 'önünde 2 iş var', '', '']);
});

test('ses klavyesi: sarma sınırları, oynatma, sessiz ve tam ekran; girişler ve belge gezinmesi korunur', () => {
  let oynatma = 0, tamEkran = 0;
  const ses = { currentTime: 5, duration: 12, muted: false };
  const oynaticiDugmesi = { closest: () => null };
  const metinGirisi = { closest: (secici) => secici.includes('input:not([type=range])') ? metinGirisi : null };
  const kok = { contains: (hedef) => [oynaticiDugmesi, metinGirisi].includes(hedef), requestFullscreen: async () => { tamEkran++; } };
  function bas(key, ek = {}) {
    let tutuldu = false;
    SES.oynatmaTusu({ key, target: oynaticiDugmesi, preventDefault() { tutuldu = true; }, ...ek }, ses, kok, () => { oynatma++; });
    return tutuldu;
  }
  assert.ok(bas('J')); assert.equal(ses.currentTime, 0);
  assert.ok(bas('l')); assert.ok(bas('l')); assert.equal(ses.currentTime, 12);
  ses.duration = NaN; assert.equal(bas('j'), false);
  assert.ok(bas('K')); assert.ok(bas(' ')); assert.equal(oynatma, 2);
  assert.ok(bas('M')); assert.equal(ses.muted, true);
  assert.ok(bas('f')); assert.equal(tamEkran, 1);
  assert.equal(bas('ArrowRight'), false);
  assert.equal(bas('k', { ctrlKey: true }), false);
  assert.equal(bas('k', { target: metinGirisi }), false, 'odak içerideki metin girişindeyken yazı yazılır');
  assert.equal(oynatma, 2);
  const geriDugmesi = { closest: (secici) => secici === 'button,a' ? geriDugmesi : null };
  for (const key of ['k', 'f', ' ']) assert.equal(bas(key, { target: geriDugmesi }), false);
  assert.equal(tamEkran, 1);
  assert.equal(oynatma, 2);
});

test('ses: dalga tepeleri ve çalma sırası', () => {
  const kanal = new Float32Array(1000); for (let i = 0; i < 1000; i++) kanal[i] = i < 500 ? 0.25 : -0.5;
  const t = SES.tepeler(kanal, 10);
  assert.equal(t.length, 10);
  assert.deepEqual([t[0], t[9]], [0.5, 1], 'en yüksek tepe 1 olacak biçimde ölçeklenir');
  assert.deepEqual([SES.tepeler(null, 10), SES.tepeler(new Float32Array(0), 10), SES.tepeler(kanal, 0)], [[], [], []]);
  assert.deepEqual(SES.tepeler(new Float32Array(100), 4), [0, 0, 0, 0], 'sessiz dosya');
  const l = [{ id: 'a' }, { id: 'b' }, { id: 'c' }, null, {}];
  assert.deepEqual([SES.sira(l, 'b').onceki, SES.sira(l, 'b').sonraki, SES.sira(l, 'a').onceki, SES.sira(l, 'c').sonraki, SES.sira(l, 'yok').sonraki, SES.sira(null, 'a').liste.length], ['a', 'c', '', '', '', 0]);
});

test('görsel: sığdırma, imleç altını koruyan yakınlaştırma, sınır', () => {
  assert.deepEqual(GORSEL.sigdir(2000, 1000, 1024, 524), { olcek: 0.5, x: 12, y: 12 });
  assert.deepEqual(GORSEL.sigdir(100, 50, 1000, 500), { olcek: 1, x: 450, y: 225 }, 'küçük görsel büyütülmez, ortalanır');
  assert.deepEqual(GORSEL.sigdir(0, 0, 100, 100), { olcek: 1, x: 0, y: 0 });
  const d = GORSEL.yakinlas({ olcek: 1, x: 0, y: 0 }, 2, 100, 50);
  assert.deepEqual(d, { olcek: 2, x: -100, y: -50 }, 'imlecin altındaki nokta yerinde kalır');
  assert.equal(GORSEL.yakinlas({ olcek: 30, x: 0, y: 0 }, 4, 0, 0).olcek, 32, 'üst sınır');
  assert.equal(GORSEL.yakinlas({ olcek: 0.03, x: 0, y: 0 }, 0.1, 0, 0).olcek, 0.02, 'alt sınır');
  assert.deepEqual(GORSEL.sinirla({ olcek: 1, x: 5000, y: -5000 }, 400, 300, 800, 600), { olcek: 1, x: 760, y: -260 }, 'görsel alandan büsbütün çıkamaz');
});

test('metin: sınıf adı, belirteç ağacı → satırlar (metin düğümü parçaları), kırpma, arama', () => {
  assert.deepEqual(['keyword', 'title.function', 'title.class.inherited', 'language:xml', '', 'a"b', '<img>'].map(METIN.sinifAdi), ['hljs-keyword', 'hljs-title function_', 'hljs-title class_ inherited__', '', '', '', '']);
  const agac = { children: ['a = ', { scope: 'string', children: ['"x\ny"'] }, '\n', { scope: 'keyword', children: ['if'] }, ' ', { scope: 'title.function', children: [{ scope: 'built_in', children: ['f'] }] }, '\n'] };
  assert.deepEqual(METIN.satirlaraBol(agac), [[{ m: 'a = ', s: '' }, { m: '"x', s: 'hljs-string' }], [{ m: 'y"', s: 'hljs-string' }], [{ m: 'if', s: 'hljs-keyword' }, { m: ' ', s: '' }, { m: 'f', s: 'hljs-title function_ hljs-built_in' }], []]);
  assert.deepEqual(METIN.duzSatirlar('a\n\nb'), [[{ m: 'a', s: '' }], [], [{ m: 'b', s: '' }]]);
  assert.deepEqual(METIN.kirp('a\nb\nc', 2), { metin: 'a\nb', satir: 2, kesik: true });
  assert.deepEqual(METIN.kirp('a\nb\nc', 3), { metin: 'a\nb\nc', satir: 3, kesik: false });
  assert.deepEqual(METIN.kirp('tek', 5), { metin: 'tek', satir: 1, kesik: false });
  assert.equal(METIN.kirp(Array.from({ length: 9000 }, (_, i) => 'satır ' + i).join('\n')).satir, METIN.AZAMI_SATIR);
  assert.deepEqual(METIN.aramaBul(['Merhaba dünya', 'DÜNYA dünya', ''], 'dünya'), [{ satir: 0, bas: 8, son: 13 }, { satir: 1, bas: 0, son: 5 }, { satir: 1, bas: 6, son: 11 }]);
  assert.deepEqual([METIN.aramaBul(['a'], ''), METIN.aramaBul([], 'a')], [[], []]);
  assert.equal(METIN.aramaBul(Array(50).fill('aaaa'), 'a', 20).length, 20, 'eşleşme sayısı sınırlı');
  assert.deepEqual([METIN.AZAMI_BAYT, METIN.AZAMI_SATIR], [2 * 1024 * 1024, 5000]);
});

test('metin: gerçek highlight.js ağacı satırlara bölünür; içerik birebir korunur, HTML üretilmez', async () => {
  const hljs = (await import('../pi/panel/static/kt/v/highlight-11.11.1/highlight.min.js')).default;
  const kod = 'def f(x):\n    """<img src=x onerror=alert(1)>\n    çok satırlı"""\n    return "<script>" + str(x)  # </div>\n';
  const s = hljs.highlight(kod, { language: 'python', ignoreIllegals: true });
  assert.ok(s._emitter && s._emitter.rootNode && Array.isArray(s._emitter.rootNode.children), 'kitaplığın ayrıştırma ağacı okunabiliyor (sürüm 11.11.1)');
  const satirlar = METIN.satirlaraBol(s._emitter.rootNode);
  assert.equal(satirlar.map((l) => l.map((p) => p.m).join('')).join('\n'), kod, 'parçalar birleşince özgün metin (kaçışsız, eksiksiz)');
  assert.equal(satirlar.length, kod.split('\n').length);
  const siniflar = new Set(satirlar.flat().map((p) => p.s).filter(Boolean).flatMap((x) => x.split(' ')));
  assert.ok(siniflar.has('hljs-keyword') && siniflar.has('hljs-string') && siniflar.has('hljs-comment'), [...siniflar].join(','));
  for (const sn of siniflar) assert.match(sn, /^[A-Za-z0-9_-]+$/, 'sınıf adı yalnız güvenli karakter: ' + sn);
  for (const dil of ['dockerfile', 'powershell']) assert.equal(typeof (await import('../pi/panel/static/kt/v/highlight-11.11.1/' + dil + '.min.js')).default, 'function', dil);
  for (const dil of ['javascript', 'typescript', 'json', 'yaml', 'xml', 'css', 'bash', 'sql', 'markdown', 'go', 'rust', 'java', 'csharp', 'php', 'ini', 'diff']) assert.ok(hljs.getLanguage(dil), dil);
});

test('arşiv ağacı: klasörler önce, boyut ve sayı toplanır, bozuk yol atılır', () => {
  const a = KT.agacKur([{ yol: 'z.txt', boyut: 5 }, { yol: 'src/b.py', boyut: 10 }, { yol: 'src/alt/c.py', boyut: 30 }, { yol: 'src/a.py', boyut: 20, sifreli: true }, { yol: 'Şekil 10.png', boyut: 1 }, { yol: 'Şekil 2.png', boyut: 1 },
    { yol: '../x', boyut: 999 }, { yol: 'a//b', boyut: 999 }, null, { yol: 7 }, { yol: 'eksi.bin', boyut: -4 }]);
  assert.deepEqual([a.boyut, a.sayi], [67, 7]);
  assert.deepEqual(a.cocuklar.map((c) => c.ad), ['src', 'eksi.bin', 'Şekil 2.png', 'Şekil 10.png', 'z.txt'], 'klasör önce; adlar Türkçe ve sayısal sırayla');
  const src = a.cocuklar[0];
  assert.deepEqual([src.klasor, src.yol, src.boyut, src.sayi, src.cocuklar.map((c) => c.ad)], [true, 'src', 60, 3, ['alt', 'a.py', 'b.py']]);
  assert.deepEqual([src.cocuklar[0].yol, src.cocuklar[0].boyut, src.cocuklar[1].sifreli, src.cocuklar[1].yol], ['src/alt', 30, true, 'src/a.py']);
  assert.deepEqual([KT.agacKur(null).cocuklar, KT.agacKur([]).sayi], [[], 0]);
  assert.deepEqual([...AGAC.acikKlasorler(a, 7)].sort(), ['src', 'src/alt'], 'küçük arşiv: bütün klasörler açık');
  assert.deepEqual([...AGAC.acikKlasorler(a, 500)], ['src'], 'büyük arşiv: yalnız ilk düzey');
});

test('3B: zayıf cihaz yedeği, kadraj, ışık ön ayarları', () => {
  const pi = { userAgent: 'Mozilla/5.0 (X11; Linux aarch64) AppleWebKit/537.36 Chrome/156.0 Safari/537.36', hardwareConcurrency: 4, deviceMemory: 8 };
  assert.match(MODEL.dusukGuc(pi, 1000), /Raspberry/, 'Pi: önce küçük resim + "yine de aç"');
  assert.equal(MODEL.dusukGuc({ userAgent: 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/156', hardwareConcurrency: 16, deviceMemory: 8 }, 1000), '');
  assert.equal(MODEL.dusukGuc({ userAgent: 'Mozilla/5.0 (Linux; Android 15; Pixel 9) aarch64 Chrome/156 Mobile', hardwareConcurrency: 8, deviceMemory: 8 }, 1000), '', 'telefon Pi sayılmaz');
  assert.match(MODEL.dusukGuc({ userAgent: 'x', hardwareConcurrency: 8, deviceMemory: 2 }, 1000), /belleği/);
  assert.match(MODEL.dusukGuc({ userAgent: 'x', hardwareConcurrency: 2 }, 1000), /işlemcisi/);
  assert.match(MODEL.dusukGuc({ userAgent: 'x', hardwareConcurrency: 8 }, 30 * 1024 * 1024), /büyük \(30 MB\)/);
  assert.equal(MODEL.dusukGuc(null, 0), '');
  assert.ok(Math.abs(MODEL.kadraj(2, 45) - 2 / (2 * Math.tan(Math.PI / 8)) * 2) < 1e-9);
  assert.ok(MODEL.kadraj(0, 45) > 0);
  assert.deepEqual(Object.keys(MODEL.ISIKLAR), ['studyo', 'gun', 'duz']);
  assert.equal(MODEL.AZAMI_BAYT, 80 * 1024 * 1024);
  const s = yorumsuz(kaynak('kt/gor-model3d.js'));
  assert.match(s, /setURLModifier\(guvenliAdres\)/, 'modelin gösterdiği dış adresler yüklenmez');
  assert.match(s, /\.parse\(/, 'yükleyiciler bayt / metin alır (adres değil)');
  assert.doesNotMatch(s, /\.load\(\s*url|loadAsync/, 'yükleyiciye adres verilmez');
  for (const ad of ['build/three.module.min.js', 'build/three.core.min.js', 'examples/jsm/controls/OrbitControls.js', 'examples/jsm/loaders/GLTFLoader.js', 'examples/jsm/loaders/STLLoader.js', 'examples/jsm/loaders/OBJLoader.js',
    'examples/jsm/utils/BufferGeometryUtils.js', 'examples/jsm/utils/SkeletonUtils.js', 'LICENSE.txt']) assert.ok(existsSync(new URL('kt/v/three-0.187.0/' + ad, KOK)), ad);
  for (const ad of ['controls/OrbitControls.js', 'loaders/GLTFLoader.js', 'loaders/STLLoader.js', 'loaders/OBJLoader.js', 'utils/BufferGeometryUtils.js', 'utils/SkeletonUtils.js'])
    assert.doesNotMatch(kaynak('kt/v/three-0.187.0/examples/jsm/' + ad), /from 'three';/, ad + ': çıplak içe aktarım göreli yola çevrilmiş (import map gerekmez)');
  assert.match(kaynak('kt/v/three-0.187.0/build/three.module.min.js'), /REVISION|187/);
});

test('kart: üst veri satırları (boş alan yazılmaz) ve yükleme yardımcıları', () => {
  const c = { ic: false, kart: { tur_adi: 'CAD çizimi', olcum: { ucgen_sayisi: 1200 } }, kaynak: { bicim: 'dxf', boyut: 2048 }, surum: { dosyalar: [{ ad: 'plan.dxf', bicim: 'dxf', mime: 'application/octet-stream', boyut: 2048, sha256: 'ab'.repeat(32) }] },
    ayrinti: { olusturma: '2026-12-10T10:00:00+03:00' }, boyutYazi: (n) => n + ' B', sureYazi: KT.sureYazi, tarihSaat: KT.tarihSaat };
  const s = Object.fromEntries(KART.kartSatirlari(c));
  assert.deepEqual([s.Dosya, s.Tür, s.Biçim, s.Boyut, s.Geometri, s['SHA-256'], s.Oluşturma], ['plan.dxf', 'CAD çizimi', 'DXF', '2048 B', '1.200 üçgen', 'ab'.repeat(32), '10.12.2026 10:00']);
  assert.ok(!('Sayfa' in s) && !('Süre' in s));
  const ic = Object.fromEntries(KART.kartSatirlari({ ...c, ic: true, kaynak: { ad: 'veri.bin', bicim: 'bin', boyut: 5 } }));
  assert.deepEqual(ic, { Dosya: 'veri.bin', Biçim: 'BIN', Boyut: '5 B' }, 'arşiv girişi: yalnız ad, biçim, boyut');
  assert.deepEqual(KT.parcalar(20, 8), [{ no: 1, bas: 0, son: 8 }, { no: 2, bas: 8, son: 16 }, { no: 3, bas: 16, son: 20 }]);
  assert.deepEqual([KT.parcalar(8, 8).length, KT.parcalar(0, 8).length, KT.parcalar(5, 0).length, KT.parcalar(1, 8)[0].son], [1, 0, 0, 1]);
  assert.deepEqual([YUKLE.basliktanAd('Q4 rapor_son.pdf'), YUKLE.basliktanAd('arsiv.tar.gz'), YUKLE.basliktanAd('.env'), YUKLE.basliktanAd('')], ['Q4 rapor son', 'arsiv.tar', 'Adsız dosya', 'Adsız dosya']);
  assert.deepEqual(YUKLE.etiketCoz(' rapor, 2026 ;rapor,, uzun  etiket \n x'), ['rapor', '2026', 'uzun etiket', 'x']);
  assert.equal(YUKLE.etiketCoz(Array.from({ length: 30 }, (_, i) => 'e' + i).join(',')).length, 12);
  assert.deepEqual([YUKLE.yuzde(0, 10), YUKLE.yuzde(5, 10), YUKLE.yuzde(10, 10), YUKLE.yuzde(11, 10), YUKLE.yuzde(1, 0)], [0, 50, 100, 100, 0]);
  const y = yorumsuz(kaynak('kt/yukle.js'));
  assert.match(y, /'X-Maestro-Posta': '1'/, 'parça ve iptal istekleri kapı başlığını taşır');
  assert.match(y, /\/api\/ortak\/kutuphane\/yukleme/);
  assert.doesNotMatch(y, /\/api\/v1\/|Authorization|Bearer/, 'sayfa servise doğrudan gitmez, belirteç taşımaz');
});

test('tembel yükleme: kutuphane.js görüntüleyicileri ve kitaplıkları durağan içe almaz', () => {
  const s = kaynak('kutuphane.js');
  assert.deepEqual([...s.matchAll(/^import .*$/gm)].map((m) => m[0].replace(/\{[^}]*\}/, '{…}')), ["import {…} from './md.js';"], 'tek durağan içe aktarım md.js');
  assert.match(s, /import\('\.\/kt\/' \+ ad \+ '\.js'\)/, 'görüntüleyiciler import() ile');
  assert.match(s, /\/kt\/gor\.css/, 'görüntüleyici stili de tembel');
  for (const ad of readdirKt()) {
    const m = kaynak(ad);
    assert.doesNotMatch(m, /^import /m, ad + ': durağan içe aktarım yok (kitaplık yalnız gerektiğinde)');
    assert.doesNotMatch(yorumsuz(m), /https?:\/\/(?!www\.w3\.org|\[)/, ad + ': dış adres yok (kalıp içindeki https://[…] sayılmaz)');
  }
  assert.match(kaynak('kt/gor-metin.js'), /import\(HLJS \+ 'highlight\.min\.js'\)/);
  assert.match(kaynak('kt/gor-model3d.js'), /import\(T \+ 'build\/three\.module\.min\.js'\)/);
});
