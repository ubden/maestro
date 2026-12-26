// kutuphane_050.test.mjs — Kütüphane 0.5.0 (2026-12-10): arşiv girişlerinin görüntüleyici seçimi, önizleme durumu, e-posta, koleksiyon, dönüştürme,
// toplu yükleme ve sağlayıcı ayarlarının saf bölümleri.
//   REGRESYON (sahibinin bildirimi): arşivdeki ve tek tek yüklenmiş pdf / xlsx / docx / eml / stp / ai / cdr / dxf / eps "Bu tür çevrimiçi açılamıyor"
//   çıkmazına DÜŞMEZ: ya gerçek bir görüntüleyiciye ya da eyleme dönük bir duruma (İçe al ve aç, önizleme oluştur, hazırlanıyor, yakında + neden) çözülür.
//   REGRESYON (site): canlı 0.5.0 `liste` yanıt biçimiyle (belirtec + yol + adres: null) site adresi doğrulanır.
// Çalıştırma: node --test sunucu/posta/kutuphane_050.test.mjs
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const KOK = new URL('../pi/panel/static/', import.meta.url);
globalThis.document = { createElement: () => ({}), createElementNS: () => ({}), createTextNode: (m) => String(m), head: {}, addEventListener() {}, removeEventListener() {} };   // body yok: sayfa kurulmaz
globalThis.maestroGenel = { saat: 'Europe/Istanbul', is: 'Europe/Istanbul', ana_pc: 'Ana PC' };   // beklenen saatler bu dilimde: makinenin dilimine bağlı kalmasın
const KT = await import('../pi/panel/static/kutuphane.js');
const yukle = (ad) => import('../pi/panel/static/kt/' + ad + '.js');
const [AGAC, KART, POSTA, KOL, DON, YUKLE, HTML] = await Promise.all(['gor-agac', 'gor-kart', 'gor-posta', 'gor-koleksiyon', 'donustur', 'yukle', 'gor-html'].map(yukle));
const SG = await import('../pi/panel/static/saglayici.js');
const kaynak = (ad) => readFileSync(new URL(ad, KOK), 'utf8');
const yorumsuz = (s) => s.replace(/\/\*[\s\S]*?\*\//g, '').replace(/(^|[^:'"`\\])\/\/[^\n]*/g, '$1');
const UYE = (id, gorunum, ek) => ({ id, gorunum, alt: '', bicim: '', baslik: 'üye', icerik: {}, ...ek });
const A = (n) => 'a_' + String(n).padStart(16, '0');
const BILDIRILEN = ['banka-ekstresi-2026-03.pdf', 'tahsilat-listesi-2026-Q1.xlsx', 'sozlesme.docx', 'davet.eml', 'parca.stp', 'logo.ai', 'cizim.cdr', 'plan.dxf', 'afis.eps'];

// ==================================================================================================== regresyon: çıkmaz kart yok
test('REGRESYON: bildirilen dokuz uzantı arşivde çıkmaz karta düşmez (içe alınmış, alınmamış, içe alma sürerken)', () => {
  for (const ad of BILDIRILEN) {
    for (const [uye, is] of [[null, null], [UYE(A(1), 'pdf'), { durum: 'tamam' }], [null, { durum: 'isleniyor' }], [null, { durum: 'onay-bekliyor' }], [null, { durum: 'tamam' }]]) {
      const p = KT.girisPlani(ad, uye, is);
      assert.ok(['yerel', 'uye', 'eylem'].includes(p.tur), ad);
      if (p.tur === 'yerel') assert.ok(['pdf', 'posta'].includes(p.gorunum), ad + ': gerçek görüntüleyici (' + p.gorunum + ')');
      if (p.tur === 'uye') assert.equal(p.uye, A(1), ad + ': üye belgeden açılır');
      if (p.tur === 'eylem') { assert.ok(['ice-al', 'hazirlaniyor', 'onay', 'uye-yok'].includes(p.durum), ad); assert.ok(p.neden.length > 20, ad + ': neden yazılı'); }
      assert.notEqual(p.gorunum, 'kart-cikmaz');
    }
  }
  const g = (ad, uye, is) => { const p = KT.girisPlani(ad, uye, is); return [p.tur, p.tur === 'eylem' ? p.durum : p.gorunum]; };
  assert.deepEqual(g('a.pdf', null, null), ['yerel', 'pdf'], 'PDF girişi: tarayıcının PDF görüntüleyicisi (içe alma gerekmez)');
  assert.deepEqual(g('a.eml', null, null), ['yerel', 'posta'], 'e-posta: istemcide ayrıştırılır');
  assert.deepEqual(g('a.xlsx', null, null), ['eylem', 'ice-al'], 'Excel: içe alınmadıysa "İçe al ve aç"');
  assert.deepEqual(g('a.xlsx', UYE(A(2), 'tablo'), null), ['uye', 'tablo'], 'Excel: üye belgenin ızgarası');
  assert.deepEqual(g('a.docx', UYE(A(3), 'pdf'), null), ['uye', 'pdf'], 'Word: üye belgenin PDF ikizi');
  assert.deepEqual(g('a.docx', null, { durum: 'isleniyor' }), ['eylem', 'hazirlaniyor']);
  assert.deepEqual(g('a.docx', null, { durum: 'onay-bekliyor' }), ['eylem', 'onay']);
  assert.deepEqual(g('a.docx', null, { durum: 'tamam' }), ['eylem', 'uye-yok'], 'içe alındı ama bu giriş atlandı: neden söylenir');
  assert.deepEqual(g('a.ai', null, null), ['yerel', 'pdf'], '.ai: PDF imzası sınanır');
  assert.equal(KT.girisPlani('a.ai', null, null).pdfImza, true);
  assert.deepEqual(g('a.ai', UYE(A(4), 'kart'), null), ['uye', 'kart'], '.ai üyesi varsa üyeden (ikiz ya da önizleme durumu)');
  for (const ad of ['a.stp', 'a.cdr', 'a.dxf', 'a.eps']) { assert.deepEqual(g(ad, null, null), ['eylem', 'ice-al'], ad); assert.match(KT.girisPlani(ad, null, null).neden, /ikize|dönüştürülerek/); }
  assert.deepEqual(g('ic.zip', UYE(A(5), 'agac'), null), ['uye', 'agac'], 'iç içe arşiv: üyenin kendi ağacı');
  assert.deepEqual(g('veri.csv', UYE(A(6), 'tablo'), null), ['uye', 'tablo'], 'CSV: üye varsa ızgara');
  assert.deepEqual(g('veri.csv', null, null), ['yerel', 'metin'], 'CSV: üye yoksa metin');
  assert.deepEqual(g('a.png', UYE(A(7), 'gorsel'), null).concat(KT.girisPlani('a.png', UYE(A(7), 'gorsel'), null).uye), ['yerel', 'gorsel', A(7)], 'görsel yerelde açılır; üye bağlantısı durur');
  assert.deepEqual(g('bilinmeyen.xyz', null, null), ['eylem', 'ice-al']);
  assert.deepEqual(g('a.xlsx', { id: 'bozuk' }, null), ['eylem', 'ice-al'], 'bozuk üye kimliği yok sayılır');
  for (const [ad, s] of [['a.pdf', 'pdf'], ['a.xlsx', 'tablo'], ['a.docx', 'pdf'], ['a.eml', 'posta'], ['a.zip', 'agac'], ['a.stp', 'model3d'], ['a.dxf', 'gorsel'], ['a.png', 'gorsel'], ['a.bin', 'kart']]) assert.equal(KT.girisSimgesi(ad), s, ad);
});

test('REGRESYON: hiçbir modülde çıkmaz ileti kalmadı; önizleme durumu her zaman eylem ya da neden verir', () => {
  for (const ad of ['kutuphane.js', 'kt/gor-kart.js', 'kt/gor-agac.js', 'kt/gor-posta.js', 'kt/gor-koleksiyon.js']) {
    const s = yorumsuz(kaynak(ad));
    assert.doesNotMatch(s, /çevrimiçi açılamıyor|Bu biçim konsolda açılamıyor/, ad);
  }
  const kart = (bicim, ek) => ({ id: A(9), bicim, icerik: {}, ikizler: [], ...ek });
  const bos = { tamam: true, hedefler: [], hazir_ayarlar: [], isler: [], isci: true, kuyruk: { sirada: 0, isleniyor: 0 } };
  for (const b of ['stp', 'ai', 'cdr', 'dxf', 'eps']) {
    const d = KT.hazirlaDurumu(kart(b), bos);
    assert.equal(d.durum, 'yakinda', b); assert.match(d.metin, /0\.5\.1/, b + ': neden (ikiz 0.5.1 ile)'); assert.match(d.metin, new RegExp('\\.' + b), b);
  }
  assert.equal(KT.hazirlaDurumu(kart('stp'), null).durum, 'bekle');
  assert.deepEqual([KT.hazirlaDurumu(kart('stp', { icerik: { ikiz: 'sirada' } }), null).durum, KT.hazirlaDurumu(kart('dxf', { icerik: { ikiz: 'isleniyor' } }), bos).durum], ['hazirlaniyor', 'hazirlaniyor'], 'ikiz kuyruktaysa: hazırlanıyor');
  assert.deepEqual((({ durum, hedef }) => [durum, hedef])(KT.hazirlaDurumu(kart('stp'), { ...bos, hedefler: ['pdf', 'glb'] })), ['olustur', 'glb'], 'stp → GLB');
  assert.deepEqual((({ durum, hedef }) => [durum, hedef])(KT.hazirlaDurumu(kart('dxf'), { ...bos, hedefler: ['pdf', 'svg'] })), ['olustur', 'svg']);
  assert.deepEqual((({ durum, hedef }) => [durum, hedef])(KT.hazirlaDurumu(kart('ai'), { ...bos, hedefler: ['png', 'pdf'] })), ['olustur', 'pdf']);
  assert.deepEqual((({ durum, hedef }) => [durum, hedef])(KT.hazirlaDurumu(kart('odt'), { ...bos, hedefler: ['pdf'] })), ['olustur', 'pdf'], 'bilinmeyen biçim: pdf / png / jpg sırası');
  const acik = KT.hazirlaDurumu(kart('stp'), { ...bos, hedefler: ['glb'], isler: [{ is: 3, durum: 'isleniyor', yol: ['stp', 'glb'], urunler: [] }] });
  assert.deepEqual([acik.durum, /stp → glb/.test(acik.metin)], ['hazirlaniyor', true], 'açık iş: rota ile');
  const biten = KT.hazirlaDurumu(kart('stp'), { ...bos, hedefler: ['glb'], isler: [{ is: 3, durum: 'tamam', yol: ['stp', 'glb'], urunler: [{ id: A(8), bicim: 'glb' }] }] });
  assert.deepEqual([biten.durum, biten.urun], ['urun', A(8)]);
  const hata = KT.hazirlaDurumu(kart('stp', { icerik: { ikiz: 'hata', hata: 'dönüştürücü çöktü' } }), { ...bos, hedefler: ['glb'] });
  assert.deepEqual([hata.durum, hata.hedef, /dönüştürücü çöktü/.test(hata.metin)], ['hata', 'glb', true]);
  assert.match(KT.hazirlaDurumu(kart('stp'), { tamam: false, neden: 'servis yok', isler: [] }).metin, /servis yok/);
  assert.equal(KT.hazirlaDurumu(kart('stp'), { ...bos, isci: false, hedefler: ['glb'], isler: [{ is: 1, durum: 'sirada', yol: ['stp', 'glb'], urunler: [] }] }).metin.includes('işçisi şu an bağlı değil'), true);
  // arşiv girişinin eylem durumları
  for (const [d, dugmeler] of [['ice-al', ['ice-al']], ['hazirlaniyor', ['iptal']], ['onay', ['onayla', 'iptal']], ['uye-yok', []], ['desteksiz', []]]) {
    const x = KART.girisDurumu({ durum: d, neden: 'Excel tablosu sunucuda ızgaraya çevrilerek açılır.', is: { durum: 'içe alınıyor', sayim: 'toplam 3', yuzde: 40 }, tahmin: 'Tahmini maliyet 0,50 USD' });
    assert.deepEqual(x.dugmeler, dugmeler, d); assert.ok(x.baslik && x.metin.length > 30, d);
  }
  assert.match(KART.girisDurumu({ durum: 'onay', tahmin: 'Tahmini maliyet 0,50 USD' }).metin, /0,50 USD/, 'onay: maliyet tahmini gösterilir');
  assert.equal(KART.girisDurumu({ durum: 'hazirlaniyor', is: { yuzde: 40, sayim: 's', durum: 'x' } }).ilerleme, 40);
});

test('REGRESYON: görüntüleyici seçimi servisin ikizlerine bakar (GLB → 3B, SVG → görsel, PDF → PDF), .ai imza yolu, e-posta, koleksiyon, okunan metin', () => {
  const a = (kart) => ({ kart: { id: A(1), ...kart }, disa_aktarim: [] }), s = (dosyalar, ikizler = []) => ({ surum: 1, dosyalar: dosyalar.map((b) => ({ bicim: b })), ikizler: ikizler.map((b) => ({ bicim: b })) });
  const g = (kart, dosyalar, ikizler, pdfVar = true, dar = false) => KT.gorunumler(a(kart), s(dosyalar, ikizler), pdfVar, dar).liste.map((x) => [x.id, x.bicim]);
  assert.deepEqual(g({ gorunum: 'kart', alt: 'cad', bicim: 'stp' }, ['stp'], ['glb'])[0], ['model3d', 'glb'], 'stp + GLB ikizi → 3B');
  assert.deepEqual(g({ gorunum: 'kart', bicim: 'dxf' }, ['dxf'], ['svg'])[0], ['gorsel', 'svg'], 'dxf + SVG ikizi → görsel');
  assert.deepEqual(g({ gorunum: 'kart', bicim: 'cdr' }, ['cdr'], ['pdf'])[0], ['pdf', 'pdf'], 'cdr + PDF ikizi → PDF');
  assert.deepEqual(g({ gorunum: 'kart', bicim: 'eps' }, ['eps'], ['svgt', 'pdf']).map((x) => x[0]), ['gorsel', 'pdf']);
  assert.deepEqual(g({ gorunum: 'kart', bicim: 'psd' }, ['psd'], ['png'])[0], ['gorsel', 'png'], 'görsel ikizi');
  assert.deepEqual(KT.gorunumler(a({ gorunum: 'kart', bicim: 'stp', ikizler: ['glb'] }), s(['stp']), true, false).liste[0].id, 'model3d', 'ikiz adı karttan da okunur');
  const ai = KT.gorunumler(a({ gorunum: 'kart', bicim: 'ai' }), s(['ai']), true, false).liste[0];
  assert.deepEqual([ai.id, ai.bicim, ai.imza], ['pdf', 'ai', true], '.ai: ikizi beklemeden PDF imzasıyla');
  assert.deepEqual(g({ gorunum: 'kart', bicim: 'ai' }, ['ai'], ['pdf'])[0], ['pdf', 'pdf'], '.ai: PDF ikizi varsa onunla');
  assert.equal(KT.gorunumler(a({ gorunum: 'kart', bicim: 'ai' }), s(['ai']), false, true).liste[0].id, 'kart', 'PDF görüntüleyicisi yoksa önizleme durumu');
  for (const b of ['stp', 'cdr', 'dxf', 'eps']) assert.deepEqual(g({ gorunum: 'kart', bicim: b }, [b], []), [['kart', '']], b + ': ikiz yoksa önizleme durumu (eylem), çıkmaz değil');
  assert.deepEqual(g({ gorunum: 'metin', alt: 'eposta', bicim: 'eml' }, ['eml']), [['posta', 'eml'], ['metin', 'eml']], 'e-posta: görüntüleyici + kaynak');
  assert.equal(KT.gorunumler(a({ gorunum: 'metin', alt: 'eposta', bicim: 'eml' }), s(['eml']), true, false).liste[1].ad, 'Kaynak');
  assert.deepEqual(g({ tur: 'koleksiyon', gorunum: 'agac', alt: 'koleksiyon' }, ['json']), [['koleksiyon', '']], 'koleksiyon sayfası');
  assert.deepEqual(g({ tur: 'belge-pdf', gorunum: 'pdf', icerik: { parca: 1, ocr: { gerek: 2 } } }, ['pdf']).map((x) => x[0]), ['pdf', 'metin'], 'taranmış PDF: okunan metin sekmesi');
  assert.equal(KT.gorunumler(a({ tur: 'belge-pdf', gorunum: 'pdf', icerik: { parca: 1, ocr: { gerek: 2 } } }), s(['pdf']), true, false).liste[1].okunan, true);
  assert.deepEqual(g({ tur: 'belge-pdf', gorunum: 'pdf', icerik: { parca: 5, ocr: { gerek: 0 } } }, ['pdf']).map((x) => x[0]), ['pdf'], 'metin katmanlı PDF: ek sekme yok');
  assert.deepEqual(g({ tur: 'belge-docx', gorunum: 'pdf', alt: 'belge' }, ['docx'], ['metin', 'pdf']).map((x) => x[0]), ['pdf', 'metin'], 'Word üyesi: PDF ikizi + metin');
  assert.deepEqual(g({ tur: 'tablo-xlsx', gorunum: 'tablo' }, ['xlsx'], ['pdf']).map((x) => x[0]), ['tablo', 'pdf'], 'Excel üyesi: ızgara + PDF ikizi');
  assert.deepEqual(KT.kartEtiketi({ tur: 'koleksiyon', gorunum: 'agac' }).ad, 'Koleksiyon');
  assert.equal(KT.pdfImzali(new TextEncoder().encode('%PDF-1.5\n…')), true);
  assert.equal(KT.pdfImzali(new TextEncoder().encode('\n%!PS-Adobe-3.0\n%%Creator: Illustrator' + ' '.repeat(40) + '%PDF-1.4')), true, 'imza ilk 1 KB içinde aranır');
  assert.deepEqual([KT.pdfImzali(new TextEncoder().encode('%!PS-Adobe-3.0 EPSF')), KT.pdfImzali(new Uint8Array(0)), KT.pdfImzali(null)], [false, false, false]);
  assert.deepEqual([KT.onizlemeHedefi('stp', ['pdf', 'glb']), KT.onizlemeHedefi('STP', ['pdf']), KT.onizlemeHedefi('xyz', ['jpg', 'png']), KT.onizlemeHedefi('ai', null)], ['glb', '', 'png', '']);
});

// ==================================================================================================== arşiv ağacı (modül, sahte bağlam)
class Oge {
  constructor(etiket) { this.tagName = String(etiket).toUpperCase(); this.cocuk = []; this.oz = {}; this.olay = {}; this.className = ''; this.dataset = {}; this.style = { setProperty() {} }; this.hidden = false; this.isConnected = true; this.classList = { add() {}, remove() {}, toggle() {} }; }
  setAttribute(a, d) { this.oz[a] = String(d); if (a === 'hidden') this.hidden = true; } getAttribute(a) { return a in this.oz ? this.oz[a] : null; } removeAttribute(a) { delete this.oz[a]; }
  append(...l) { this.cocuk.push(...l.flat().filter((x) => x != null && x !== false)); } replaceChildren(...l) { this.cocuk = []; this.append(...l); }
  addEventListener(t, f) { (this.olay[t] ||= []).push(f); } removeEventListener() {} remove() {}
  get children() { return this.cocuk.filter((x) => x instanceof Oge); }
  bul(f, l = []) { for (const c of this.children) { if (f(c)) l.push(c); c.bul(f, l); } return l; }
  get textContent() { return this.cocuk.map((x) => (x instanceof Oge ? x.textContent : String(x))).join(''); } set textContent(v) { this.cocuk = v ? [String(v)] : []; }
}
function h(etiket, oz, ...cocuk) { const e = new Oge(etiket); for (const [a, d] of Object.entries(oz || {})) { if (d == null || d === false) continue; if (a === 'class') e.className = d; else if (a === 'on') for (const [o, f] of Object.entries(d)) e.addEventListener(o, f); else e.setAttribute(a, d === true ? '' : d); } e.append(...cocuk.flat()); return e; }
globalThis.document = { ...globalThis.document, createElement: (ad) => new Oge(ad), body: null };

test('REGRESYON: arşiv ağacında pdf / xlsx / docx / eml / çizim girişleri görüntüleyiciye ya da eyleme gider (çıkmaz kart açılmaz)', async () => {
  const girisler = BILDIRILEN.map((ad, i) => ({ yol: 'Klasor/' + ad, boyut: 100 + i })).concat([{ yol: 'Klasor/ic.zip', boyut: 9 }]);
  const kur = async (uyelik) => {
    const cagri = [], acilan = [];
    const c = { kok: new Oge('div'), h, simge: () => new Oge('svg'), boyutYazi: (n) => n + ' B', GORUNUM: KT.GORUNUM, uzantiGorunum: KT.uzantiGorunum, dilBul: KT.dilBul, agacKur: KT.agacKur, yolGecerli: KT.yolGecerli,
      girisPlani: KT.girisPlani, girisSimgesi: KT.girisSimgesi, isOzeti: KT.isOzeti, tahminYazi: KT.tahminYazi, pdfVar: true, id: A(1), surum: { surum: 1 }, gecerli: () => true, kapiNotu: (j) => j.neden || 'kapı', not() {}, ileti() {},
      bilet: async (amac, bicim, e) => { cagri.push(['bilet', amac, e]); return { tamam: true, url: '/api/ortak/kutuphane/' + A(1) + '/dosya?bilet=B' }; },
      istek: async (yol, govde) => { cagri.push(['istek', yol, govde]); if (yol.endsWith('/liste')) return { tamam: true, bicim: 'zip', giris_sayisi: girisler.length, tek_giris_acilir: true, girisler, not: '' };
        if (yol.endsWith('/uyelik')) return { tamam: true, ...uyelik() }; if (yol.endsWith('/ice-al')) return { tamam: true, is: { is: 7, durum: 'isleniyor', sayim: { toplam: 10, islenen: 2 } } }; return { tamam: false, http: 404 }; },
      modul: async (ad) => ({ ac: async (ic) => { acilan.push({ ad, ic }); return null; } }),
      uyeAc: (x) => acilan.push({ ad: 'uyeAc', id: x }), uyeGom: async (k, x) => { acilan.push({ ad: 'uyeGom', id: x }); return null; },
      pdfAc: async (k, o) => { const url = await o.url(); if (o.imza && c.aiPdfDegil) return false; acilan.push({ ad: 'pdfAc', url, imza: !!o.imza }); return null; } };
    await AGAC.ac(c);
    const tikla = async (ad) => { acilan.length = 0; const b = c.kok.bul((x) => x.className.includes('kt-agac-satir') && x.textContent.includes(ad))[0]; assert.ok(b, ad); b.olay.click[0](); await new Promise((r) => setTimeout(r, 8)); return acilan[acilan.length - 1]; };
    return { c, cagri, tikla };
  };
  // (1) içe alınmamış arşiv
  let { c, cagri, tikla } = await kur(() => ({ destek: true, is: null, koleksiyon: null, uyeler: {} }));
  let s = await tikla('banka-ekstresi-2026-03.pdf');
  assert.deepEqual([s.ad, s.imza], ['pdfAc', false], 'PDF girişi: tarayıcının PDF görüntüleyicisi, giriş biletiyle');
  assert.deepEqual(cagri[cagri.length - 1], ['bilet', 'dosya', { yol: 'Klasor/banka-ekstresi-2026-03.pdf' }]);
  s = await tikla('davet.eml'); assert.equal(s.ad, 'gor-posta', 'e-posta görüntüleyicisi');
  s = await tikla('logo.ai'); assert.deepEqual([s.ad, s.imza], ['pdfAc', true], '.ai: PDF imzası sınanarak');
  c.aiPdfDegil = true; s = await tikla('logo.ai'); assert.deepEqual([s.ad, s.ic.eylem.durum], ['gor-kart', 'ice-al'], 'PDF uyumlu olmayan .ai: eylem durumu'); assert.match(s.ic.eylem.neden, /PDF uyumlu kaydedilmemiş/);
  for (const ad of ['tahsilat-listesi-2026-Q1.xlsx', 'sozlesme.docx', 'parca.stp', 'cizim.cdr', 'plan.dxf', 'afis.eps', 'ic.zip']) {
    s = await tikla(ad);
    assert.deepEqual([s.ad, s.ic.ic, s.ic.eylem.durum, typeof s.ic.eylem.yap], ['gor-kart', true, 'ice-al', 'function'], ad + ': "İçe al ve aç" eylemi');
    assert.ok(s.ic.eylem.neden.length > 20, ad);
  }
  await s.ic.eylem.yap('ice-al');                          // İçe al ve aç → kapılı POST; durum "hazırlanıyor"a döner
  assert.ok(cagri.some((x) => x[0] === 'istek' && x[1].endsWith('/' + A(1) + '/ice-al')), 'içe alma sahibinin kapısından istenir');
  // (2) içe alınmış arşiv: sunucuda hazırlanan türler ÜYE belgeden
  const uyeler = { 'Klasor/tahsilat-listesi-2026-Q1.xlsx': UYE(A(2), 'tablo'), 'Klasor/sozlesme.docx': UYE(A(3), 'pdf'), 'Klasor/parca.stp': UYE(A(4), 'kart'), 'Klasor/ic.zip': UYE(A(5), 'agac'), 'Klasor/banka-ekstresi-2026-03.pdf': UYE(A(6), 'pdf') };
  ({ c, cagri, tikla } = await kur(() => ({ destek: true, is: { is: 1, durum: 'tamam' }, koleksiyon: { id: A(9), baslik: 'Koleksiyon' }, uyeler })));
  assert.deepEqual(await tikla('tahsilat-listesi-2026-Q1.xlsx'), { ad: 'uyeGom', id: A(2) }, 'Excel: üyenin ızgarası pano içinde');
  assert.deepEqual(await tikla('sozlesme.docx'), { ad: 'uyeGom', id: A(3) }, 'Word: üyenin PDF ikizi');
  assert.deepEqual(await tikla('parca.stp'), { ad: 'uyeGom', id: A(4) }, 'çizim: üyenin ikizi / önizleme durumu');
  assert.deepEqual(await tikla('ic.zip'), { ad: 'uyeAc', id: A(5) }, 'iç içe arşiv: kendi ağacıyla açılır (geri düğmesi üst arşive döner)');
  assert.equal((await tikla('banka-ekstresi-2026-03.pdf')).ad, 'pdfAc', 'PDF yine yerelde; üye "Belgeyi aç" düğmesindedir');
  s = await tikla('cizim.cdr'); assert.deepEqual([s.ad, s.ic.eylem.durum], ['gor-kart', 'uye-yok'], 'içe alındı ama bu giriş atlandı');
  assert.match(c.kok.textContent, /İçe alındı: Koleksiyon/);
  // (3) eski servis (içe alma yok)
  ({ c, cagri, tikla } = await kur(() => ({ destek: false, is: null, koleksiyon: null, uyeler: {} })));
  s = await tikla('sozlesme.docx'); assert.equal(s.ic.eylem.durum, 'desteksiz');
});

// ==================================================================================================== site (canlı 0.5.0 yanıtı)
test('REGRESYON: site adresi canlı 0.5.0 döküm biçimiyle doğrulanır (belirteç: a_ + 16 hex . 1 hane . 8 hex . 43 base64url)', () => {
  const belirtec = 'a_0000000000000002.1.6953a0b0.' + 'Ab-_'.repeat(10) + 'xyz';
  const panelden = { url: `/api/ortak/kutuphane/site/${belirtec}/`, giris: 'index.html', kok: '', sure: 1800 };      // panelin `liste` vekilinin çevirdiği biçim
  assert.equal(HTML.siteAdresi(panelden, 'index.html'), panelden.url + 'index.html');
  assert.equal(HTML.siteAdresi(panelden, ''), panelden.url + 'index.html', 'giriş verilmezse sitenin girişi');
  assert.equal(HTML.siteAdresi({ ...panelden, kok: 'site/', giris: 'site/index.html' }, 'site/alt/b.html'), panelden.url + 'alt/b.html');
  // servisin HAM yanıtı (panel / sayfa sürümü uyuşmazlığında sayfaya böyle ulaşabilir): kök, doğrulanan belirteçten panelin vekil yoluna kurulur
  const ham = { giris: 'index.html', kok: '', belirtec, yol: `/genel/site/${belirtec}/`, adres: null, gecerlilik_sn: 1800 };
  assert.equal(HTML.siteAdresi(ham, 'index.html'), `/api/ortak/kutuphane/site/${belirtec}/index.html`);
  assert.equal(HTML.siteNedeni(ham, 'index.html'), '');
  for (const [kotu, neden] of [[{ ...ham, belirtec: belirtec + '/../x' }, /belirteç yok/], [{ ...panelden, url: 'https://kotu.example/' }, /kalıpta değil/], [{ ...panelden, url: panelden.url + '../' }, /kalıpta değil/],
    [{ ...panelden, kok: 'site/' }, /kökünün dışında/], [null, /site bilgisi yok/], [{ ...panelden, giris: '' }, /belirtilmemiş/]]) {
    assert.equal(HTML.siteAdresi(kotu, kotu && kotu.giris), '', JSON.stringify(kotu).slice(0, 60));
    assert.match(HTML.siteNedeni(kotu, kotu && kotu.giris), neden, 'neden iletide yazılır');
  }
  assert.equal(HTML.siteAdresi(panelden, '../kacak.html'), '');
  assert.match(kaynak('kt/gor-html.js'), /c\.kart\.durum === 'arsiv' \? 'Bu site arşivde'/, 'arşivdeki site boş çerçeve yerine nedenini söyler');
});

// ==================================================================================================== e-posta
const EML = ['From: =?UTF-8?B?QXnFn2UgWcSxbG1heg==?= <ayse@ornek.com>', 'To: Can <deniz@ornek.com>,', '\t=?iso-8859-9?Q?=DEule?= <sule@ornek.com>', 'Cc: muhasebe@ornek.com', 'Date: Tue, 03 Feb 2026 09:15:00 +0300',
  'Subject: =?UTF-8?Q?Toplant=C4=B1_daveti:_b=C3=BCt=C3=A7e?=', ' =?UTF-8?Q?_g=C3=B6r=C3=BC=C5=9Fmesi?=', 'MIME-Version: 1.0', 'Content-Type: multipart/mixed; boundary="SINIR.1"', '',
  '--SINIR.1', 'Content-Type: multipart/alternative; boundary=ic', '', '--ic', 'Content-Type: text/plain; charset=utf-8', 'Content-Transfer-Encoding: quoted-printable', '',
  'Merhaba,=0A=C3=87ar=C5=9Famba 14:00 uygun mu?', '--ic', 'Content-Type: text/html; charset="utf-8"', 'Content-Transfer-Encoding: base64', '',
  Buffer.from('<p>Merhaba</p><script>alert(1)</script><img src="https://iz.example/p.gif"><a href="https://x.example">tıkla</a>', 'utf8').toString('base64'), '--ic--',
  '--SINIR.1', "Content-Type: application/pdf; name*=UTF-8''b%C3%BCt%C3%A7e%20plan%C4%B1.pdf", 'Content-Disposition: attachment', 'Content-Transfer-Encoding: base64', '', Buffer.from('%PDF-1.4 ek').toString('base64'),
  '--SINIR.1', 'Content-Type: text/html; name="sayfa.html"', 'Content-Disposition: attachment; filename="../../sayfa.html"', '', '<script>alert(2)</script>', '--SINIR.1--', ''].join('\r\n');

test('e-posta: başlıklar (RFC 2047), gövde (önce düz metin), ekler; HTML gövde yalnız korumalı belge olarak', () => {
  const m = POSTA.ileti(new TextEncoder().encode(EML));
  assert.deepEqual(m.basliklar, { kimden: 'Ayşe Yılmaz <ayse@ornek.com>', kime: 'Can <deniz@ornek.com>, Şule <sule@ornek.com>', bilgi: 'muhasebe@ornek.com', yanit: '', tarih: 'Tue, 03 Feb 2026 09:15:00 +0300', konu: 'Toplantı daveti: bütçe görüşmesi' });
  assert.equal(m.metin, 'Merhaba,\nÇarşamba 14:00 uygun mu?');
  assert.match(m.html, /<script>alert\(1\)<\/script>/, 'HTML gövde ham durur (yalnız korumalı çerçeveye verilir)');
  assert.deepEqual(m.ekler.map((e) => [e.ad, e.boyut]), [['bütçe planı.pdf', 11], ['.._.._sayfa.html', 25]], 'ek adları (RFC 2231) çözülür; yol ayırıcıları temizlenir');
  assert.equal(new TextDecoder().decode(m.ekler[0].bayt), '%PDF-1.4 ek');
  assert.deepEqual(POSTA.ekPlani('bütçe planı.pdf'), { gorunum: 'pdf', tur: 'application/pdf' });
  assert.deepEqual(POSTA.ekPlani('sayfa.html'), { gorunum: 'metin', tur: 'text/plain' }, 'HTML eki çalıştırılmaz: kaynak metin');
  assert.deepEqual(POSTA.ekPlani('resim.SVG').gorunum, 'metin', 'SVG eki kaynak olarak');
  assert.deepEqual([POSTA.ekPlani('ileti.eml').gorunum, POSTA.ekPlani('a.png').tur, POSTA.ekPlani('a.docx').gorunum, POSTA.ekPlani('a.exe').gorunum], ['posta', 'image/png', '', '']);
  const b = POSTA.htmlBelgesi(m.html);
  assert.match(b, /Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'/, 'uzak içerik kapalı (script-src yok → betik de kapalı)');
  assert.doesNotMatch(b.slice(0, b.indexOf('<body>')), /script-src|connect-src|https?:/);
  assert.equal(POSTA.htmldenMetin(m.html), 'Merhaba\ntıkla', 'HTML → düz metin: betik içeriği ve etiketler atılır');
  assert.equal(POSTA.htmldenMetin('<style>p{}</style><p>A &amp; B&nbsp;&#231;&#x15F; &uuml;</p><br><div>C</div>'), 'A & B çş ü\n\nC');
  // tek parçalı, düz ileti ve bozuk girdiler
  const duz = POSTA.ileti(new TextEncoder().encode('From: a@b.c\nSubject: Kısa\n\nGövde satırı\nİkinci'));
  assert.deepEqual([duz.basliklar.kimden, duz.basliklar.konu, duz.metin, duz.ekler.length], ['a@b.c', 'Kısa', 'Gövde satırı\nİkinci', 0]);
  const yalnizHtml = POSTA.ileti(new TextEncoder().encode('Subject: x\nContent-Type: text/html\n\n<b>Kalın</b> yazı'));
  assert.deepEqual([yalnizHtml.metin, POSTA.htmldenMetin(yalnizHtml.html)], ['', 'Kalın yazı']);
  assert.doesNotThrow(() => POSTA.ileti(new Uint8Array([0, 255, 13, 10, 13, 10, 1, 2])));
  assert.equal(POSTA.ileti('Content-Type: multipart/mixed; boundary=x\n\n' + '--x\nContent-Type: text/plain\n\na\n'.repeat(500)).kesik, true, 'parça sınırı');
  assert.deepEqual([POSTA.baslikCoz('=?utf-8?q?a=5Fb?= c'), POSTA.baslikCoz('düz'), POSTA.baslikCoz(null), POSTA.baslikCoz('=?bozuk-küme?B?QQ==?=')], ['a_b c', 'düz', '', 'A']);
  assert.deepEqual(POSTA.parametreler('Text/Plain; charset="UTF-8"; name=a.txt'), { deger: 'text/plain', charset: 'UTF-8', name: 'a.txt' });
});

// ==================================================================================================== koleksiyon, içe alma, dönüştürme
test('koleksiyon: klasör ağacı, süzgeç, tür sayıları, üye rozeti; iş özeti ve maliyet tahmini', () => {
  const u = [{ id: A(1), baslik: 'banka-ekstresi', yol: 'Finans/2026/banka-ekstresi.pdf', gorunum: 'pdf', icerik: { durum: 'tamam', ocr: { gerek: 0 } } }, { id: A(2), baslik: 'bütçe', yol: 'Finans/2026/butce.xlsx', gorunum: 'tablo', icerik: { durum: 'tamam', ikiz: 'tamam' } },
    { id: A(3), baslik: 'fatura', yol: 'Finans/Faturalar/fatura.pdf', gorunum: 'pdf', icerik: { durum: 'ocr-bekliyor', ocr: { gerek: 1, bekleyen: 1 } } }, { id: A(4), baslik: 'İzin yönergesi', yol: 'IK/izin.docx', gorunum: 'pdf', icerik: { ikiz: 'sirada' } },
    { id: A(5), baslik: 'kökte', yol: 'kokte.txt', gorunum: 'metin', icerik: { durum: 'yok' } }];
  assert.deepEqual(KOL.klasorler(u).map((k) => [k.yol, k.derinlik, k.sayi]), [['Finans', 0, 3], ['Finans/2026', 1, 2], ['Finans/Faturalar', 1, 1], ['IK', 0, 1]]);
  assert.deepEqual(KOL.suz(u, { klasor: 'Finans' }).map((x) => x.id), [A(1), A(2), A(3)]);
  assert.deepEqual(KOL.suz(u, { klasor: 'Finans', gorunum: 'pdf', q: 'FATURA' }).map((x) => x.id), [A(3)]);
  assert.deepEqual(KOL.suz(u, { q: 'izin yönergesi' }).map((x) => x.id), [A(4)], 'Türkçe harf katlaması');
  assert.deepEqual(KOL.suz(u, { klasor: 'Fin' }), [], 'klasör öneki tam bölüm olmalı');
  assert.deepEqual(KOL.turSayilari(u), { pdf: 3, tablo: 1, metin: 1 });
  assert.deepEqual(u.map((x) => KOL.uyeRozeti(x).tur), ['', '', 'bekle', 'bekle', '']);
  assert.deepEqual([KOL.uyeRozeti({ icerik: { durum: 'hata' } }).tur, KOL.uyeRozeti({ icerik: { durum: 'tamam', ocr: { gerek: 2 } } }).yazi, KOL.uyeRozeti({}).yazi], ['hata', 'OCR 2 sayfa', 'sırada']);
  const is = { is: 4, durum: 'isleniyor', sayim: { toplam: 100, islenen: 40, yinelenen: 3, atlanan: 7, hatali: 1, bekleyen: 49, ocr_bekleyen: 5 }, icerik: { yuzde: 12 } };
  const o = KT.isOzeti(is);
  assert.deepEqual([o.acik, o.yuzde, o.durum, o.onay], [true, 51, 'içe alınıyor', false]);
  assert.equal(o.sayim, 'toplam 100 · işlenen 40 · atlanan 10 · hatalı 1 · OCR bekleyen 5');
  assert.deepEqual([KT.isOzeti({ ...is, durum: 'tamam', icerik: { yuzde: 100 } }).acik, KT.isOzeti({ ...is, durum: 'onay-bekliyor' }).onay, KT.isOzeti(null)], [false, true, null]);
  assert.equal(KT.tahminYazi({ toplam_usd: 0.003038, toplam_usd_en_cok: 0.008663, dosya: 42, ocr_sayfa_en_cok: 15, kalan_aylik_usd: 4.9932 }), 'Tahmini maliyet < 0,01 USD (en çok < 0,01 USD) · 42 dosya · görsel okuma en çok 15 sayfa · bu ay kalan sınır 4,99 USD');
  assert.deepEqual([KT.tahminYazi(null), KT.tahminYazi({}), KT.tahminYazi({ toplam_usd: 12.5 })], ['', '', 'Tahmini maliyet 12,50 USD']);
  const ic = KT.icerikDurumu({ durum: 'tamam', parca: 1, dil: '?', ocr: { gerek: 2, yerel: 2, openai: 0, bekleyen: 0 }, not: '2 sayfada metin katmanı yok (OCR gerekir)' });
  assert.deepEqual([ic.dizin, ic.ocr, ic.ocrVar, ic.bekliyor], ['dizinde · 1 pasaj', '2 taranmış sayfa · 2 yerel OCR', true, false]);
  assert.deepEqual([KT.icerikDurumu({}).dizin, KT.icerikDurumu({ durum: 'ocr-bekliyor', ocr: { gerek: 3, bekleyen: 3 } }).bekliyor, KT.icerikDurumu(null).ocrVar], ['sırada', true, false]);
});

test('dönüştürme: rota yazısı, iş satırı; yükleme: koleksiyon adı ve yolu, 100 dosya sınırı', () => {
  assert.equal(DON.rotaYazi({ yol: ['docx', 'pdf', 'jpg'] }), 'DOCX → PDF → JPG');
  assert.deepEqual((({ acik, urun, yazi }) => [acik, urun, yazi])(DON.isSatiri({ durum: 'tamam', yol: ['docx', 'pdf'], urunler: [{ id: A(7) }] })), [false, A(7), 'DOCX → PDF · hazır']);
  assert.deepEqual((({ acik, urun }) => [acik, urun])(DON.isSatiri({ durum: 'sirada', yol: [], urunler: [] })), [true, '']);
  assert.match(DON.isSatiri({ durum: 'hata', yol: ['stp', 'glb'], hata: 'çevirici yok', urunler: [] }).yazi, /hata · çevirici yok/);
  assert.equal(DON.isSatiri({ durum: 'tamam', yol: ['pdf', 'png'], urunler: [{ id: 'kotu' }] }).urun, '', 'bozuk ürün kimliği açılmaz');
  assert.ok(YUKLE.AZAMI_DOSYA >= 100, 'bir seferde 100 dosya bırakılabilir');
  assert.equal(YUKLE.koleksiyonAdi([{ name: 'a.pdf' }, { name: 'b.pdf' }], new Date(2026, 11, 10, 14, 5)), 'Yükleme 10.12.2026 14:05');
  assert.equal(YUKLE.koleksiyonAdi([{ name: 'a.pdf', webkitRelativePath: 'Mart/a.pdf' }, { name: 'b.pdf', webkitRelativePath: 'Mart/alt/b.pdf' }]), 'Mart');
  assert.deepEqual([YUKLE.koleksiyonYolu({ name: 'a.pdf' }), YUKLE.koleksiyonYolu({ name: 'b.pdf', webkitRelativePath: 'Mart/alt/b.pdf' })], ['a.pdf', 'alt/b.pdf']);
  const y = yorumsuz(kaynak('kt/yukle.js'));
  assert.match(y, /koleksiyon: kolId \|\| kolAd\.value\.trim\(\)/, 'ilk dosya koleksiyonu adıyla açar, sonrakiler kimliğiyle ekler');
  assert.match(y, /hata: 'Yeniden dene'/, 'hatalı dosya tek başına yeniden denenir');
});

// ==================================================================================================== sağlayıcı ayarları
test('sağlayıcılar: görünüm modeli ve anahtar alanının güvenliği', () => {
  assert.deepEqual([SG.usdYazi(0.01085982), SG.usdYazi(12.5), SG.usdYazi(0), SG.usdYazi('x')], ['0,0109', '12,50', '0', '0']);
  assert.deepEqual([SG.oranYuzde(5, 20), SG.oranYuzde(30, 20), SG.oranYuzde(1, null), SG.oranYuzde(0.0109, 20)], [25, 100, 0, 0.1]);
  assert.deepEqual(SG.anahtarYazi({ var: true, son4: 'Ab12', kaynak: 'ortam', dogrulama: '2026-12-10T03:31:31+03:00' }), { var: true, yazi: 'anahtar var · …Ab12 · dağıtımla geldi (Infisical) · son doğrulama 10.12.2026 03:31' });
  assert.deepEqual([SG.anahtarYazi({ var: false }).yazi, SG.anahtarYazi(null).var, SG.anahtarYazi({ var: true, kaynak: 'konsol' }).yazi], ['anahtar yok', false, 'anahtar var · konsoldan döndürüldü · henüz doğrulanmadı']);
  assert.deepEqual([SG.anahtarGecerli('sk-' + 'a'.repeat(30)), SG.anahtarGecerli('kisa'), SG.anahtarGecerli('bosluk var ' + 'a'.repeat(30)), SG.anahtarGecerli('a'.repeat(401)), SG.anahtarGecerli(null), SG.anahtarGecerli('  sk-' + 'a'.repeat(30) + ' ')], [true, false, false, false, false, true]);
  assert.deepEqual([SG.tavanCoz('20', 5000), SG.tavanCoz('12,5', 5000), SG.tavanCoz('', 5000), SG.tavanCoz('-1', 5000), SG.tavanCoz('5001', 5000), SG.tavanCoz('abc', 5000), SG.tavanCoz('0', 1000)], [20, 12.5, null, null, null, null, 0]);
  const s = (ek) => ({ etkin: true, anahtar: { var: true }, sinir: { aylik_usd: 20, gunluk_usd: 5 }, harcama: { ay_usd: 1, bugun_usd: 0.1 }, ...ek });
  assert.deepEqual([SG.durumCipi(s()).tur, SG.durumCipi(s({ anahtar: { var: false } })).tur, SG.durumCipi(s({ etkin: false })).tur, SG.durumCipi(s({ harcama: { ay_usd: 17, bugun_usd: 0 } })).tur, SG.durumCipi(s({ harcama: { ay_usd: 1, bugun_usd: 5 } })).yazi],
    ['tamam', 'hata', 'kapali', 'uyari', 'tavan doldu']);
  assert.match(SG.sinaNotu('openai'), /USD/); assert.match(SG.sinaNotu('elevenlabs'), /ücretsiz/);
  const k = yorumsuz(kaynak('saglayici.js'));
  assert.doesNotMatch(k, /localStorage|sessionStorage|indexedDB|document\.cookie|console\.(log|debug|info)|\.innerHTML|location\.(hash|search|href)\s*=/, 'anahtar tarayıcı deposuna / adrese / günlüğe yazılamaz');
  assert.match(k, /type: 'password'[^\n]*autocomplete: 'new-password'/, 'parola türünde alan, otomatik doldurma kapalı');
  assert.match(k, /const deger = alan\.value\.trim\(\); alan\.value = '';\s*\n\s*if \(!anahtarGecerli\(deger\)\)/, 'alan, istek gönderilmeden ÖNCE boşaltılır');
  assert.equal((k.match(/\/anahtar`, \{ deger \}/g) || []).length, 1, 'değer tek bir yerde, tek bir isteğe konur');
  assert.match(k, /'X-Maestro-Posta': '1'/, 'yazan uçlar sahibinin kapısından');
  assert.doesNotMatch(k, /\/api\/(?!ortak\/saglayici)[a-z]/, 'sağlayıcı sayfası yalnız kendi vekil uçlarıyla konuşur (Maestro oturumuna / WebSocket\'e ileti yok)');
  assert.doesNotMatch(k, /WebSocket|maestroGonder|sohbet/);
});

// ==================================================================================================== v4 (canlı tarayıcı denemesi, 2026-12-10)
const GORSEL = await yukle('gor-gorsel');
test('v4 REGRESYON: boş çizilen PDF (.ai) algısı, servis önizleme durumu, beyaz zemin', () => {
  const beyaz = new Uint8ClampedArray(48 * 48 * 4).fill(255), cizgili = beyaz.slice(); cizgili[400] = 0; cizgili[401] = 0; cizgili[402] = 0;
  const saydam = new Uint8ClampedArray(64).fill(0);
  assert.deepEqual([KT.tekRenkMi(beyaz), KT.tekRenkMi(cizgili), KT.tekRenkMi(saydam), KT.tekRenkMi(null), KT.tekRenkMi(new Uint8ClampedArray(2))], [true, false, true, false, false], 'tek renk küçük resim = boş sayfa');
  const s1 = { surum: 1, onizleme_url: '/api/ortak/kutuphane/' + A(1) + '/onizleme?surum=1', dosyalar: [{ bicim: 'pdf', sayfa: null }] };
  assert.equal(KT.bosDenetlenir({ id: 'pdf', bicim: 'pdf' }, s1, {}), true, 'küçük resmi olan, sayfa sayısı bilinmeyen PDF denetlenir');
  assert.equal(KT.bosDenetlenir({ id: 'pdf', bicim: 'pdf' }, { ...s1, dosyalar: [{ bicim: 'pdf', sayfa: 12 }] }, {}), false, 'çok sayfalı belgede ilk sayfa boş olabilir: denetlenmez');
  assert.equal(KT.bosDenetlenir({ id: 'pdf', bicim: 'pdf' }, { ...s1, onizleme_url: null }, {}), false);
  assert.equal(KT.bosDenetlenir({ id: 'gorsel', bicim: 'png' }, s1, {}), false);
  const kart = yorumsuz(kaynak('kt/gor-kart.js'));
  assert.match(kart, /Önizleme boş göründü/); assert.match(kart, /Yine de PDF olarak aç/);
  assert.match(kart, /\['svg', 'png', 'jpg', 'webp'\]\.find/, 'boş PDF için önizleme pdf DIŞI bir biçime dönüştürülür');
  assert.match(yorumsuz(kaynak('kutuphane.js')), /bosDenetlenir\(gor, s, a\.kart\) && await kucukResimBos\(s\.onizleme_url\)/, 'PDF çerçevesinden ÖNCE denetlenir');
  // servisin `onizleme` alanı (0.5.1)
  const k = (o, ek) => ({ id: A(2), bicim: 'stp', icerik: {}, ikizler: [], onizleme: o, ...ek });
  assert.deepEqual((({ durum, ikiz }) => [durum, ikiz])(KT.hazirlaDurumu(k({ durum: 'sirada', tur: 'glb' }), null)), ['hazirlaniyor', true]);
  const iste = KT.hazirlaDurumu(k({ durum: 'yok', neden: 'henüz üretilmedi', istenebilir: true, tur: 'glb' }), null);
  assert.deepEqual([iste.durum, iste.ikiz, iste.hedef, /henüz üretilmedi/.test(iste.metin)], ['olustur', true, 'glb', true], '"Önizleme oluştur": servisin ikiz ucu');
  const yok = KT.hazirlaDurumu(k({ durum: 'yok', neden: 'DWG çevrimiçi açılamıyor; DXF olarak kaydedip yükleyin', istenebilir: false }), null);
  assert.deepEqual([yok.durum, yok.metin], ['yakinda', 'DWG çevrimiçi açılamıyor; DXF olarak kaydedip yükleyin'], 'servisin nedeni AYNEN gösterilir');
  assert.match(kart, /kutuphane\/\$\{c\.id\}\/ikiz`/);
  // zemin
  assert.deepEqual([GORSEL.zeminSec('beyaz', '', false), GORSEL.zeminSec('saydam', 'cad', false), GORSEL.zeminSec('', 'cad', false), GORSEL.zeminSec(null, 'vektor', false), GORSEL.zeminSec('', 'gorsel', false), GORSEL.zeminSec('', 'vektor', true), GORSEL.zeminSec('beyaz', '', true)],
    ['beyaz', 'saydam', 'beyaz', 'beyaz', 'saydam', 'saydam', 'beyaz'], 'servis ipucu → sınıf (cad / vektör) → saydam');
  assert.match(kaynak('kt/gor.css'), /\.kt-gorsel-im\[data-zemin=beyaz\]\{background:#fff/);
  assert.match(yorumsuz(kaynak('kt/gor-gorsel.js')), /Zemini değiştir/);
  // arşiv girişi durumları
  for (const [d, dugmeler] of [['ikiz-bekle', ['ice-al']], ['neden', ['ice-al']], ['takildi', ['iptal']]]) {
    const x = KART.girisDurumu({ durum: d, neden: 'DWG açılamıyor.', iceAl: true, tur: 'glb', is: { sayim: 'toplam 7 · işlenen 0', yuzde: 0, durum: 'sırada' } });
    assert.deepEqual(x.dugmeler, dugmeler, d); assert.ok(x.metin.length > 20, d);
  }
  assert.match(KART.girisDurumu({ durum: 'takildi', is: { sayim: 's', yuzde: 0 } }).metin, /60 saniyedir ilerleme yok/);
  assert.match(KART.girisDurumu({ durum: 'uye-yok', is: { sayim: 'toplam 7 · işlenen 0 · atlanan 7' } }).metin, /atlanan 7/);
  assert.deepEqual(KART.girisDurumu({ durum: 'neden', neden: 'x', iceAl: false }).dugmeler, [], '"İçe al" ikinci seçenek: yalnız mümkünse');
});

test('v4 REGRESYON: içe alınmamış arşivde çizim girişi giriş ikiziyle açılır; yinelenen girişler var olan belgeye gider; durum satırı yer kaplar', async () => {
  const girisler = [{ yol: 'cizim.dxf', boyut: 5, gorunum: 'gorsel', onizleme: { durum: 'hazir', tur: 'svg', ikiz: true } }, { yol: 'parca.stp', boyut: 5, gorunum: 'kart', onizleme: { durum: 'yok', istenebilir: true, tur: 'glb', neden: 'henüz üretilmedi' } },
    { yol: 'eski.dwg', boyut: 5, gorunum: 'kart', onizleme: { durum: 'yok', istenebilir: false, neden: 'DWG çevrimiçi açılamıyor' } }, { yol: 'afis.eps', boyut: 5, gorunum: 'pdf', onizleme: { durum: 'hazir', tur: 'pdf', ikiz: true } },
    { yol: 'var.cdr', boyut: 5, gorunum: 'gorsel', uye: A(4), alt: 'vektor', onizleme: { durum: 'hazir' } }, { yol: 'yinelenen.cdr', boyut: 5 }];
  const cagri = [], acilan = [];
  let uyelik = { destek: true, is: null, koleksiyon: null, uyeler: {} };
  const c = { kok: new Oge('div'), h, simge: () => new Oge('svg'), boyutYazi: (n) => n + ' B', GORUNUM: KT.GORUNUM, uzantiGorunum: KT.uzantiGorunum, dilBul: KT.dilBul, agacKur: KT.agacKur, yolGecerli: KT.yolGecerli,
    girisPlani: KT.girisPlani, girisSimgesi: KT.girisSimgesi, isOzeti: KT.isOzeti, tahminYazi: KT.tahminYazi, pdfVar: true, id: A(1), surum: { surum: 1 }, gecerli: () => true, kapiNotu: (j) => j.neden || 'kapı', not() {}, ileti() {},
    bilet: async (amac, bicim, e) => { cagri.push(['bilet', amac, e]); return { tamam: true, url: '/api/ortak/kutuphane/' + A(1) + '/dosya?bilet=B' + (e.ikiz ? '-ikiz' : '') }; },
    istek: async (yol, govde) => { cagri.push(['istek', yol, govde]);
      if (yol.endsWith('/liste')) return { tamam: true, bicim: 'zip', giris_sayisi: girisler.length, tek_giris_acilir: true, giris_ikiz: true, ice_alindi: false, girisler, not: '' };
      if (yol.endsWith('/uyelik')) return { tamam: true, ...uyelik };
      if (yol.endsWith('/giris-ikiz')) return { tamam: true, yol: govde.yol, uye: null, gorunum: 'model3d', onizleme: { durum: 'hazir', tur: 'glb', ikiz: true } };
      return { tamam: false, http: 404 }; },
    modul: async (ad) => ({ ac: async (ic) => { acilan.push({ ad, ic }); return null; } }),
    uyeAc: (x) => acilan.push({ ad: 'uyeAc', id: x }), uyeGom: async (k, x) => { acilan.push({ ad: 'uyeGom', id: x }); return null; },
    pdfAc: async (k, o) => { acilan.push({ ad: 'pdfAc', url: await o.url() }); return null; } };
  await AGAC.ac(c);
  const kol = c.kok.bul((x) => x.className === 'kt-agac-kol')[0];
  assert.ok(kol && kol.hidden === false && kol.textContent.length > 0, 'koleksiyon durum satırı baştan yer kaplar (ağaç sonradan kaymaz)');
  assert.match(kaynak('kt/gor.css'), /\.kt-agac-kol\{[^}]*height:26px/);
  const tikla = async (ad) => { acilan.length = 0; const b = c.kok.bul((x) => x.className.includes('kt-agac-satir') && x.textContent.includes(ad))[0]; assert.ok(b, ad); b.olay.click[0](); await new Promise((r) => setTimeout(r, 10)); return acilan[acilan.length - 1]; };
  let s = await tikla('cizim.dxf');
  assert.deepEqual([s.ad, s.ic.gor.bicim, s.ic.gor.vektor, s.ic.zemin], ['gor-gorsel', 'svg', true, 'beyaz'], 'hazır SVG ikizi görsel görüntüleyicide, beyaz zeminde');
  assert.equal(await s.ic.kaynak.url(), '/api/ortak/kutuphane/' + A(1) + '/dosya?bilet=B-ikiz');
  assert.deepEqual(cagri[cagri.length - 1], ['bilet', 'dosya', { yol: 'cizim.dxf', ikiz: true }], 'ikiz, yola bağlı biletle');
  s = await tikla('parca.stp');
  assert.ok(cagri.some((x) => x[0] === 'istek' && x[1].endsWith('/giris-ikiz') && x[2].yol === 'parca.stp'), 'üretilmemiş ikiz istenir (arşiv içe alınmadan)');
  assert.deepEqual([s.ad, s.ic.kaynak.bicim], ['gor-model3d', 'glb'], 'GLB ikizi 3B görüntüleyicide');
  assert.equal(c.kok.bul((x) => x.tagName === 'BUTTON' && x.textContent === 'İçe al')[0].hidden, false, '"İçe al" ikinci seçenek olarak durur');
  s = await tikla('eski.dwg');
  assert.deepEqual([s.ad, s.ic.eylem.durum, s.ic.eylem.neden], ['gor-kart', 'neden', 'DWG çevrimiçi açılamıyor'], 'üretilemeyen: servisin nedeni + indir');
  s = await tikla('afis.eps'); assert.deepEqual([s.ad, s.url.endsWith('B-ikiz')], ['pdfAc', true], 'PDF ikizi PDF görüntüleyicide');
  assert.deepEqual(await tikla('var.cdr'), { ad: 'uyeGom', id: A(4) }, 'dökümdeki `uye` (aynı içerik zaten bir belgede) önce gelir');
  s = await tikla('yinelenen.cdr'); assert.equal(s.ic.eylem.durum, 'ice-al');
  // iş "yinelenen 7, işlenen 0" ile bitti: panel yinelenen girişi var olan belgeye eşler → çıkmaz değil, belge açılır
  uyelik = { destek: true, is: { is: 5, durum: 'tamam', sayim: { toplam: 7, yinelenen: 7, islenen: 0 } }, koleksiyon: { id: A(8), baslik: 'k' }, uyeler: { 'yinelenen.cdr': { id: A(6), gorunum: null, alt: '', yinelenen: true } } };
  await s.ic.eylem.yap('ice-al');                         // (sahte servis 404 döner; önemli olan üyeliğin yeniden okunması)
  assert.deepEqual(await tikla('yinelenen.cdr'), { ad: 'uyeGom', id: A(6) });
  uyelik = { destek: true, is: { is: 5, durum: 'tamam', sayim: { toplam: 7, yinelenen: 7 } }, koleksiyon: { id: A(8), baslik: 'k' }, uyeler: {} };
  const y = (ad) => KT.girisPlani(ad, null, uyelik.is);
  assert.deepEqual([y('x.cdr').tur, y('x.cdr').durum], ['eylem', 'uye-yok'], 'iş bitti, belge bulunamadı: "hazırlanıyor"da KALMAZ, nedeni yazar');
  assert.match(yorumsuz(kaynak('kt/gor-agac.js')), /TAKILMA_MS = 60000/, 'ilerleme yoksa 60 sn sonra durum açıklanır');
});

// REGRESYON (canlı senaryo sınaması, 2026-12-10): 8bit aktarılan UTF-8 gövdede 0x80–0x9F baytı taşıyan harfler (ğ ş Ğ Ş Ü Ö Ç) bozuluyordu:
// TextDecoder('latin1') WHATWG'de windows-1252'dir. Baytlar artık birebir "ikili dize"ye çevrilir.
test('e-posta: 8bit UTF-8 gövde ve başlıkta Türkçe harfler bozulmaz (0x80–0x9F baytları)', () => {
  const harfler = 'ğüşıöç ĞÜŞİÖÇ â î û €';
  const eml = `From: Ayşe Öğüt <ayse@ornek.invalid>\r\nSubject: Şükrü'nün Çağrısı\r\nContent-Type: text/plain; charset=utf-8\r\nContent-Transfer-Encoding: 8bit\r\n\r\nTürkçe harfler: ${harfler}.\r\n`;
  const m = POSTA.ileti(new TextEncoder().encode(eml));
  assert.equal(m.metin.trim(), `Türkçe harfler: ${harfler}.`);
  assert.equal(m.basliklar.konu, "Şükrü'nün Çağrısı", 'kodlanmamış 8 bitlik başlık');
  assert.equal(m.basliklar.kimden, 'Ayşe Öğüt <ayse@ornek.invalid>');
  const hepsi = new Uint8Array(256).map((_, i) => i), d = POSTA.ikiliDize(hepsi);
  assert.equal(d.length, 256);
  for (let i = 0; i < 256; i++) assert.equal(d.charCodeAt(i), i, 'bayt ' + i + ' birebir');
  assert.equal(POSTA.ikiliDize(new Uint8Array(20000).fill(0x9f)).length, 20000, 'büyük dizi parça parça çevrilir');
  const cok = POSTA.ileti(new TextEncoder().encode(`Content-Type: multipart/mixed; boundary="S"\r\n\r\n--S\r\nContent-Type: text/plain; charset=windows-1254\r\nContent-Transfer-Encoding: 8bit\r\n\r\n`));
  assert.equal(cok.metin, '', 'boş parça sorun çıkarmaz');
  const w1254 = new Uint8Array([...new TextEncoder().encode('Content-Type: text/plain; charset=windows-1254\r\n\r\n'), 0xf0, 0xfe, 0xdd, 0xde, 0x9f]);   // ğ ş İ Ş + 0x9F (Ÿ)
  assert.equal(POSTA.ileti(w1254).metin, 'ğşİŞŸ', 'windows-1254 gövde: 0x9F de doğru çözülür');
  assert.ok(!/TextDecoder\('latin1'\)\s*[;.]/.test(yorumsuz(kaynak('kt/gor-posta.js'))), 'latin1 çözücü geri gelmedi');
});

// REGRESYON (canlı senaryo sınaması, 2026-12-10): PDF ikizi hazır olan .ai / .eps belgesi PDF görüntüleyicisi olmayan tarayıcıda (telefon) kart
// görünümüne düşünce "Önizleme henüz oluşturulmadı · Önizleme oluştur (PDF)" deniyordu (gereksiz kopya belge açar). Artık durum `acilamaz`: indir.
test('önizleme durumu: PDF ikizi hazır ama görüntüleyici yoksa "oluştur" denmez', () => {
  const ai = { id: A(7), bicim: 'ai', gorunum: 'pdf', ikizler: ['pdf'], onizleme: { durum: 'hazir' }, icerik: {} };
  const secenek = { tamam: true, hedefler: ['pdf', 'svg', 'png'], isler: [], isci: true };
  for (const s of [null, secenek]) {
    const d = KT.hazirlaDurumu(ai, s);
    assert.equal(d.durum, 'acilamaz'); assert.match(d.baslik, /PDF görüntüleyici yok/); assert.match(d.metin, /\.ai dosyasının PDF önizlemesi/); assert.equal(d.hedef, undefined);
  }
  assert.equal(KT.hazirlaDurumu({ ...ai, ikizler: { pdf: '/x' } }, secenek).durum, 'acilamaz', 'ikizler sözlük de olabilir (servis biçimi)');
  assert.equal(KT.hazirlaDurumu({ ...ai, ikizler: [], onizleme: null }, secenek).durum, 'olustur', 'ikiz yoksa eski yol: dönüştürme önerilir');
  assert.equal(KT.hazirlaDurumu({ ...ai, onizleme: { durum: 'yok', istenebilir: true, tur: 'pdf' } }, secenek).durum, 'olustur');
  assert.equal(KT.hazirlaDurumu({ ...ai, gorunum: 'kart' }, secenek).durum, 'olustur', 'görünüm pdf değilse dokunulmaz');
  assert.match(yorumsuz(kaynak('kt/gor-kart.js')), /l\.push\(indirD\(!l\.length/, 'eylem düğmesi olmayan durumda İndir birincil düğmedir');
});

// REGRESYON (canlı senaryo sınaması, 2026-12-10): "kuru plan" isteği gerçek iş açıyordu (panel `kuru` alanını iletmiyordu) ve menüde plan adımı yoktu.
test('dönüştürme: hedefe tıklanınca önce kuru plan istenir; iş "Dönüştür" ile açılır, "Vazgeç" hiçbir şey açmaz', async () => {
  assert.equal(DON.planYazi({ yol: ['png', 'jpg'], aciklama: 'png → jpg (Pillow)', tahmini_sn: 2.24, tahmin_kaynagi: 'geçmiş 12 iş', isci: true, cok_cikti: false, not: null }), 'png → jpg (Pillow) · tahmini 2,2 sn (geçmiş 12 iş)');
  assert.equal(DON.planYazi({ yol: ['docx', 'pdf', 'png'], aciklama: '', tahmini_sn: 41.6, isci: false, cok_cikti: true, not: 'sayfa başına bir görsel' }),
    'DOCX → PDF → PNG · tahmini 42 sn · birden çok dosya üretir · dönüştürme işçisi şu an bağlı değil: iş sırada bekler · sayfa başına bir görsel');
  assert.equal(DON.planYazi(null), ''); assert.equal(DON.planYazi({ yol: [], tahmini_sn: null }), '');
  const istekler = [];
  const dugum = (etiket, oz, ...cocuk) => ({ etiket, oz: oz || {}, dataset: {}, cocuk: cocuk.flat().filter((x) => x != null && x !== false), get metin() { return this.cocuk.map((x) => (typeof x === 'string' ? x : x.metin)).join(''); } });
  const kok = { cocuklar: [], replaceChildren(...l) { this.cocuklar = l; } };
  const bul = (d, kosul, l = []) => { for (const x of Array.isArray(d) ? d : d.cocuk || []) { if (typeof x !== 'object') continue; if (kosul(x)) l.push(x); bul(x, kosul, l); } return l; };
  const dugmeler = () => bul(kok.cocuklar, (x) => x.etiket === 'button');
  const c = { h: dugum, kok, id: A(9), gecerli: () => true, BICIM_ADI: {}, kapiNotu: (j) => j.neden || 'hata', kirlet() {}, ac() {},
    istek: async (yol, govde) => { istekler.push([yol.split('/').pop(), govde || null]);
      if (yol.endsWith('/donusum')) return { tamam: true, bicim: 'png', hedefler: ['jpg'], hazir_ayarlar: [], pdf_islemleri: [], isci: true, kuyruk: { sirada: 0, isleniyor: 0 }, isler: [] };
      if (govde && govde.kuru) return { tamam: true, kuru: true, plan: { yol: ['png', 'jpg'], aciklama: 'png → jpg (Pillow)', tahmini_sn: 0.4, tahmin_kaynagi: 'kaba tahmin', isci: true, cok_cikti: false } };
      return { tamam: true, is: { is: 5, durum: 'tamam', yol: ['png', 'jpg'], urunler: [{ id: A(10), bicim: 'jpg' }] } }; } };
  const kapat = DON.ac(c);
  await new Promise((r) => setTimeout(r, 5));
  dugmeler().find((x) => x.metin === 'JPG').oz.on.click();
  await new Promise((r) => setTimeout(r, 5));
  assert.deepEqual(istekler.filter((x) => x[0] === 'donustur'), [['donustur', { hedef: 'jpg', kuru: true }]], 'ilk tık yalnız kuru plan ister');
  const planKutusu = bul(kok.cocuklar, (x) => x.oz.class === 'kt-don-plan')[0];
  assert.match(planKutusu.metin, /Plan \(iş açılmadı\): png → jpg \(Pillow\) · tahmini 0,4 sn \(kaba tahmin\)/);
  dugmeler().find((x) => x.metin === 'Vazgeç').oz.on.click();
  assert.equal(bul(kok.cocuklar, (x) => x.oz.class === 'kt-don-plan').length, 0, 'Vazgeç planı kapatır');
  assert.equal(istekler.filter((x) => x[0] === 'donustur').length, 1, 'Vazgeç istek atmaz');
  dugmeler().find((x) => x.metin === 'JPG').oz.on.click();
  await new Promise((r) => setTimeout(r, 5));
  dugmeler().find((x) => x.metin === 'Dönüştür: JPG').oz.on.click();
  await new Promise((r) => setTimeout(r, 5));
  assert.deepEqual(istekler.filter((x) => x[0] === 'donustur').pop(), ['donustur', { hedef: 'jpg' }], 'iş kuru alanı OLMADAN açılır');
  kapat();
});

// REGRESYON (canlı senaryo sınaması, 2026-12-10): girişleri doğrudan açılan (txt, pdf, eml, görsel) arşivde "İçe al" düğmesi hiç görünmüyordu
// (yalnız önizleme ikizi yolunda açılıyordu); iptal edilmiş, koleksiyonu boş kalan içe alma da konsoldan yeniden başlatılamıyordu.
test('arşiv: "İçe al" doğrudan açılan girişte de sunulur; boş kalan iptal / hata sonrası yeniden denenebilir', () => {
  const f = AGAC.iceAlSunulur;
  assert.equal(f({ destek: true, is: null, koleksiyon: null, uyeler: {} }, false), true, 'içe alınmamış arşiv');
  assert.equal(f({ destek: true, is: { durum: 'sirada' }, koleksiyon: null, uyeler: {} }, true), false, 'iş sürerken sunulmaz');
  assert.equal(f({ destek: false, is: null, koleksiyon: null, uyeler: {} }, false), false, 'servis desteklemiyorsa sunulmaz');
  assert.equal(f({ destek: true, is: { durum: 'tamam' }, koleksiyon: { id: A(1) }, uyeler: { 'a.txt': { id: A(2) } } }, false), false, 'içe alınmış arşiv');
  assert.equal(f({ destek: true, is: { durum: 'iptal' }, koleksiyon: { id: A(1) }, uyeler: {} }, false), true, 'iptal edildi, koleksiyon boş: yeniden denenir');
  assert.equal(f({ destek: true, is: { durum: 'hata' }, koleksiyon: { id: A(1) }, uyeler: {} }, false), true);
  assert.equal(f({ destek: true, is: { durum: 'iptal' }, koleksiyon: { id: A(1) }, uyeler: { 'a.txt': { id: A(2) } } }, false), false, 'üyesi olan koleksiyon yeniden açılmaz (yinelenen kopya olmasın)');
  assert.equal(f(null, false), false);
  const k = yorumsuz(kaynak('kt/gor-agac.js'));
  assert.equal((k.match(/seciliTur = 'yerel'; iceAlSun\(\);/g) || []).length, 2, 'PDF ve öbür yerel görüntüleyici dalları düğmeyi sunar');
  assert.match(k, /ikizGoster = async \(tur\) => \{[^}]*iceAlSun\(\);/, 'ikiz yolu da aynı kuralı kullanır');
  assert.match(k, /iceAl: !p\.iceAlYok && iceAlSunulur\(uyelik, isAcik\(\)\)/, 'karttaki "İçe al ve aç" da aynı kural');
});
