// kutuphane_v5.test.mjs — Kütüphane v5 (2026-12-10) saf bölümleri:
//   SAHİBİNİN ŞİKÂYETİ (regresyon): içe alınmış zip ana ızgarada koleksiyon kartıyla TEK kart; kartta "kaynak: <ad>.zip" + özgün arşivi indir.
//   İçe alma iptali ("iptal ediliyor" durumu), koleksiyonun hali (Ortak 0.5.3 `durum.hal`: üyesiz koleksiyon "işleniyor"da kalmaz),
//   ölçünün birimi (3B: mm; çizim: dosyanın birimi; birim yoksa "birimsiz").
// Çalıştırma: node --test sunucu/posta/kutuphane_v5.test.mjs
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const KOK = new URL('../pi/panel/static/', import.meta.url);
globalThis.document = { createElement: () => ({}), createElementNS: () => ({}), createTextNode: (m) => String(m), head: {}, addEventListener() {}, removeEventListener() {} };   // body yok: sayfa kurulmaz
const KT = await import('../pi/panel/static/kutuphane.js');
const M3 = await import('../pi/panel/static/kt/gor-model3d.js');
const kaynak = (ad) => readFileSync(new URL(ad, KOK), 'utf8');
const A = (n) => 'a_' + String(n).padStart(16, '0');
const IS = (durum, ek) => ({ is: 7, durum, arsiv: A(1), koleksiyon: A(2), sayim: { toplam: 41, islenen: 12, atlanan: 0, yinelenen: 0, hatali: 0, bekleyen: 29 }, icerik: { uye: 12, yuzde: 29, bitti: false }, ...ek });

test('REGRESYON (tek kart): koleksiyon kartının kaynak arşivi → "kaynak: <ad>.zip" satırının verisi', () => {
  assert.deepEqual(KT.kaynakArsiv({ kaynak_arsiv: { id: A(1), ad: 'k51ryyg3o6.zip', boyut: 141278, bicim: 'zip', durum: 'yayinda' } }), { id: A(1), ad: 'k51ryyg3o6.zip', boyut: '138 KB', arsivde: false });
  assert.equal(KT.kaynakArsiv({ kaynak_arsiv: { id: A(1), ad: ' a\n b.zip ', durum: 'arsiv' } }).ad, 'a b.zip');
  assert.equal(KT.kaynakArsiv({ kaynak_arsiv: { id: A(1), durum: 'arsiv' } }).arsivde, true);
  assert.equal(KT.kaynakArsiv({ kaynak_arsiv: { id: A(1) } }).ad, 'arşiv', 'ad yoksa genel ad');
  for (const kotu of [null, {}, { kaynak_arsiv: null }, { kaynak_arsiv: 'a_1' }, { kaynak_arsiv: { id: '../x' } }, { kaynak_arsiv: { id: 'a_zz' } }]) assert.equal(KT.kaynakArsiv(kotu), null);
});

test('tek kart: sayfa kaynak satırını ve indirme eylemini çizer; arşivin ayrı kartı için özel çizim yok', () => {
  const s = kaynak('kutuphane.js');
  assert.match(s, /'kaynak: ' \+ ka\.ad/, 'kartta "kaynak: <ad>" satırı');
  assert.match(s, /kaynakIndir\(ka, e\.currentTarget\)/, 'kartta özgün arşivi indir');
  assert.match(s, /biletAl\(ka\.id, \{ amac: 'indir' \}\)/, 'indirme sahibinin kapısından (bilet)');
  assert.match(s, /e\.stopPropagation\(\); kaynakIndir/, 'indir düğmesi kartı açmaz');
  const k = kaynak('kt/gor-koleksiyon.js');
  assert.match(k, /c\.uyeAc\(ka\.id\)/, 'koleksiyon sayfasında kaynağı aç (geri düğmesi koleksiyona döner)');
  assert.match(k, /c\.kaynakIndir\(ka, e\.currentTarget\)/, 'koleksiyon sayfasında özgün arşivi indir');
  assert.ok(!/innerHTML/.test(k + s.split('// ====================================================================================================== sayfa')[1]), 'dosya adı innerHTML ile basılmaz');
});

test('koleksiyon özetinden dosya sayısı ve türler (iş bilinmiyorsa)', () => {
  assert.deepEqual(KT.kolOzet({ ozet: 'koleksiyon | 7 belge: step 1, ai 1, cdr 1, dxf 1, eps 1, pdf 1, svg 1 | klasörler: (kök) 7 | 0 pasaj' }), { uye: 7, turler: [['step', 1], ['ai', 1], ['cdr', 1], ['dxf', 1], ['eps', 1]] });
  assert.deepEqual(KT.kolOzet({ ozet: 'koleksiyon | 0 belge' }), { uye: 0, turler: [] });
  assert.deepEqual(KT.kolOzet({ ozet: '12 belge: pdf 12' }), { uye: 12, turler: [['pdf', 12]] });
  assert.equal(KT.kolOzet({ ozet: 'kod | JSON 118 B' }), null);
  assert.equal(KT.kolOzet(null), null);
});

test('REGRESYON (hal): üyesiz, açık işi olmayan koleksiyon "işleniyor" yazmaz', () => {
  const h = (is, d, iptal) => KT.kolHali(is, d, iptal);
  // Ortak 0.5.3: servisin hali geçerli
  assert.deepEqual(h(IS('iptal'), { uye: 0, bitti: true, hal: 'iptal' }), { hal: 'iptal', yazi: 'içe alma iptal edildi · koleksiyon boş', acik: false, yuzde: 100, uye: 0 });
  assert.equal(h(IS('iptal'), { uye: 5, bitti: true, hal: 'iptal' }).yazi, 'içe alma iptal edildi · 5 dosya kaldı');
  assert.equal(h(null, { uye: 0, bitti: true, hal: 'bos' }).yazi, 'koleksiyon boş');
  assert.deepEqual(h(IS('tamam'), { uye: 41, bitti: true, yuzde: 100, hal: 'tamam' }), { hal: 'tamam', yazi: 'içe alındı', acik: false, yuzde: 100, uye: 41 });
  assert.equal(h(null, { uye: 3, bitti: true, hal: 'tamam' }).yazi, '', 'içe almasız (elle kurulan) koleksiyonda durum yazısı yok');
  assert.deepEqual(h(IS('tamam'), { uye: 41, bitti: false, yuzde: 62.4, hal: 'isleniyor' }), { hal: 'isleniyor', yazi: 'içerik işleniyor · %62', acik: false, yuzde: 62, uye: 41 });
  // eski servis (hal yok): işin durumundan / sayımdan; canlı bulgu: iptal edilen içe almanın boş koleksiyonu sonsuza dek "İçerik işleniyor · 0 dosya" diyordu
  for (const d of [{ uye: 0, bitti: false, yuzde: 0 }, { uye: 0, bitti: true }, { uye: 0 }, {}]) {
    assert.equal(h(IS('iptal'), d).hal, 'iptal');
    assert.notEqual(h(null, d).hal, 'isleniyor', JSON.stringify(d));
    assert.notEqual(h(IS('tamam', { icerik: { uye: 0 } }), d).hal, 'isleniyor');
  }
  assert.equal(h(IS('tamam'), { uye: 0, bitti: false }).hal, 'bos');
  assert.equal(h(IS('tamam'), { uye: 9, bitti: false, yuzde: 40 }).hal, 'isleniyor');
  assert.equal(h(IS('tamam'), { uye: 9, bitti: true }).hal, 'tamam');
  assert.equal(h(IS('hata', { hata: 'depo dolu' }), { uye: 2 }).yazi, 'içe alma hatası: depo dolu');
  assert.deepEqual(h(null, null), { hal: '', yazi: '', acik: false, yuzde: 100, uye: 0 }, 'iş de durum da yok: yazı yok');
  assert.equal(h(null, { uye: 4, hal: '<b>' }).hal, 'isleniyor', 'tanınmayan hal yok sayılır');
});

test('iptal: açık iş → "iptal ediliyor" durumu, iş kapanınca hal iptal', () => {
  const acik = KT.kolHali(IS('isleniyor'), IS('isleniyor').icerik, false);
  assert.deepEqual([acik.hal, acik.yazi, acik.acik, acik.yuzde], ['aliniyor', 'içe alınıyor', true, 29]);
  const ed = KT.kolHali(IS('isleniyor'), IS('isleniyor').icerik, true);
  assert.deepEqual([ed.hal, ed.yazi, ed.acik, ed.yuzde], ['iptal-ediliyor', 'iptal ediliyor…', true, 29]);
  assert.equal(KT.kolHali(IS('onay-bekliyor'), null, false).hal, 'onay');
  assert.equal(KT.kolHali(IS('sirada'), null, true).hal, 'iptal-ediliyor', 'sırada bekleyen iş de iptal edilebilir');
  assert.equal(KT.kolHali(IS('iptal'), { uye: 0 }, true).hal, 'iptal', 'iş kapandı: "iptal ediliyor" biter');
  const s = kaynak('kutuphane.js');
  assert.match(s, /S\.iptal\.add\(no\)/); assert.match(s, /S\.iptal\.delete\(n\)/, 'iş kapanınca istek işareti silinir');
  assert.match(s, /E\.isSerit\.hidden = !acik_\.length \|\| !E\.gor\.hidden/, 'süren içe almalar araç çubuğunun altında (kart sayfada olmasa da iptal edilebilir)');
  assert.match(s, /value: ediliyor \? null : String\(hl\.yuzde\)/, 'iptal ediliyorken çubuk belirsiz');
  assert.match(s, /'İçe almayı iptal et', 'iptal', ' kt-hap-iptal', ediliyor\)/, 'iptal ediliyorken düğme kapalı');
  assert.match(s, /ice-alma\/\$\{no\}\/\$\{ne\}/, 'iptal panelin kapılı ucundan');
  const k = kaynak('kt/gor-koleksiyon.js');
  assert.match(k, /iptalNo = no; durumCiz\(\)/); assert.match(k, /hl\.hal === 'isleniyor' : /, 'boş / iptal edilmiş koleksiyon yoklanmaz');
});

test('ölçü birimiyle yazılır: 3B mm, çizim dosyanın birimi, bilinmiyorsa "birimsiz"', () => {
  const STEP = { en: 3.505, boy: 3.81, parca_sayisi: 1, ucgen_sayisi: 4944, yukseklik_mm: 0.382, birim: 'mm', en_mm: 3.505, boy_mm: 3.81 };
  assert.equal(KT.olcuYazi(STEP), '3,5 × 3,81 × 0,382 mm', 'STEP: milimetre (eskiden "0,0035 × 0,0038 × 0,00038" birimsizdi)');
  assert.equal(KT.olcuYazi(STEP, { x: 0.0035, y: 0.00038, z: 0.0038, birim: 'm' }), '3,5 × 3,81 × 0,382 mm', 'servis ölçümü sahne kutusunun önünde');
  assert.equal(KT.olcuYazi({ en: 3.505, boy: 3.81, yukseklik_mm: 0.382, birim: 'mm' }), '3,5 × 3,81 × 0,382 mm', '0.5.1 ikizi (en_mm yok, birim mm)');
  assert.equal(KT.olcuYazi({ en: 5.241, boy: 4.245, birim: 'inç', katman_sayisi: 3 }), '5,24 × 4,25 inç', 'DXF: dosyanın birimi (canlı kart)');
  assert.equal(KT.olcuYazi({ en: 200, boy: 1250.44 }), '200 × 1.250,4 (birimsiz)');
  assert.equal(KT.olcuYazi({ en: 2, boy: 3, birim: '<img>' }), '2 × 3 (birimsiz)', 'tanınmayan birim yazılmaz');
  assert.equal(KT.olcuYazi(null, { x: 0.089, y: 0.0097, z: 0.097, birim: 'm' }), '89 × 9,7 × 97 mm', 'glTF metredir: mm\'ye çevrilir');
  assert.equal(KT.olcuYazi({ ucgen_sayisi: 10 }, { x: 12, y: 5, z: 7.25, birim: '' }), '12 × 5 × 7,25 (birimsiz)', 'STL / OBJ birimsiz');
  assert.equal(KT.olcuYazi({ genislik: 1254, yukseklik: 1254 }), '');
  assert.equal(KT.olcuYazi(null, null), ''); assert.equal(KT.olcuYazi({}, { x: 0, y: 0, z: 0 }), '');
  const c = { olcuYazi: KT.olcuYazi, kart: { olcum: STEP } };
  assert.equal(M3.olcuSatiri(c, 'glb', { x: 0.0035, y: 0.00038, z: 0.0038 }), '3,5 × 3,81 × 0,382 mm');
  assert.equal(M3.olcuSatiri({ ...c, ic: true }, 'glb', { x: 0.0035, y: 0.00038, z: 0.0038 }), '3,5 × 0,38 × 3,8 mm', 'arşiv içindeki giriş: kartın ölçümü arşive aittir, sahne kutusu kullanılır');
  assert.equal(M3.olcuSatiri({ olcuYazi: KT.olcuYazi, kart: {} }, 'stl', { x: 10, y: 20, z: 30 }), '10 × 20 × 30 (birimsiz)');
  assert.match(M3.olcuSatiri({}, 'glb', { x: 1, y: 2, z: 3 }), /birimsiz/, 'eski çekirdek: yine de çıplak sayı yok');
  assert.ok(!/boyut\.x, boyut\.y, boyut\.z\]\.map\(\(x\) => Number\(x\.toPrecision\(3\)\)\)\.join\(' × '\)}`/.test(kaynak('kt/gor-model3d.js')), 'birimsiz eski satır kalmadı');
});

test('REGRESYON (telefon): koleksiyon sayfası bilgi panelinin üstüne binmez; dar kartta rozetler çakışmaz', () => {
  const g = kaynak('kt/gor.css'), dar = g.slice(g.lastIndexOf('@media (max-width:820px){'));
  assert.match(dar, /\.kt-sahne\[data-gor=koleksiyon\]\{height:auto;min-height:0;max-height:none\}/, 'koleksiyon sahnesi içeriği kadar uzar');
  assert.match(dar, /\.kt-sahne\[data-gor=koleksiyon\] \.kt-kol,\.kt-sahne\[data-gor=koleksiyon\] \.kt-kol-govde\{flex:none\}/,
    'yüksekliği içerikten gelen sahnede esnek (taban 0) kutu 0 px\'e çökmez (canlı bulgu: sahne 0 px, ızgara bilgi panelinin üstünde)');
  const c = kaynak('kutuphane.css');
  assert.match(c, /\.kt-kol-oniz \.kt-tur\{max-width:calc\(100% - 104px\);overflow:hidden\}/);
  assert.match(c, /\.kt-kaynak-ad\{flex:1 1 0;min-width:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis\}/, 'uzun arşiv adı kartı taşırmaz');
  assert.match(c, /@media \(max-width:820px\)\{\.kt-is\{padding:8px 12px\}/, 'içe alma şeridi telefonda alt alta');
});
