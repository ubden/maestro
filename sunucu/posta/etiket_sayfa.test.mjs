// etiket_sayfa.test.mjs — sohbette "@" ile Engine ajanı etiketleme (2026-12-10): etiket.js'in saf bölümü + md.js ajan çipi.
//   seçici süzme (Türkçe harf duyarsız; ad / soyad / unvan / bölüm), imleçteki "@sorgu", etiketi metne ekleme, metindeki etiketler,
//   gönderim kararı ("tek etiketle başlıyor mu": doğrudan | ipucu | yok), durum adları; md.js: [@Ad](agent://…) ve @Ad çipi, akış, bilinmeyen ad.
// Çalıştırma: node --test sunucu/posta/etiket_sayfa.test.mjs
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const E = await import('../pi/panel/static/etiket.js');
const MD = await import('../pi/panel/static/md.js');
const OFIS = [{ key: 'arda', ad: 'Arda Çığır', unvan: 'CEO', bolum: 'yonetim', avatar_url: 'https://ortak.ornek.com/genel/avatar/arda.jpg', engine_id: '00000000-0000-4000-8000-000000000001', durum: 'bos' },
  { key: 'bora', ad: 'Bora TUNÇ', unvan: 'Accounting & Finance Manager', bolum: 'finans', avatar_url: 'javascript:alert(1)', durum: 'calisiyor' },
  { key: 'eda', ad: 'Eda ARMAN', unvan: 'Designer', bolum: 'tasarim' }, { key: 'isin', ad: 'Işın ÇAĞ', unvan: 'İK Uzmanı', bolum: 'insan' }, { key: 'arda2', ad: 'Arda', unvan: 'Stajyer', bolum: 'teknoloji' },
  { key: '../x', ad: 'Kötü' }, null, { key: 'arda', ad: 'Yinelenen' }];
const K = E.kisileriHazirla(OFIS);

test('kişiler: geçersiz / yinelenen atılır, uzun ad önce, güvensiz portre adresi atılır', () => {
  assert.deepEqual(K.map((k) => k.key), ['arda', 'bora', 'eda', 'isin', 'arda2']);
  assert.equal(K.find((k) => k.key === 'bora').avatar, '');
  assert.equal(K.find((k) => k.key === 'arda').avatar, 'https://ortak.ornek.com/genel/avatar/arda.jpg');
  assert.equal(K.find((k) => k.key === 'isin').d, 'isin cag');
  assert.deepEqual(E.kisileriHazirla(null), []);
});

test('seçici: süzme (Türkçe harf duyarsız; ad başı > soyad > unvan / bölüm)', () => {
  const ad = (q) => E.ajanSuz(K, q).map((k) => k.key);
  assert.deepEqual(ad(''), ['arda2', 'arda', 'bora', 'eda', 'isin'], 'boş sorgu: hepsi, ada göre');
  assert.deepEqual(ad('ar'), ['arda2', 'arda', 'eda'], 'ad başı önce; soyadı "ar" ile başlayan sonra');
  assert.deepEqual(ad('ISIN'), ['isin']);
  assert.deepEqual(ad('ışın ç'), ['isin']);
  assert.deepEqual(ad('cigir'), ['arda'], 'soyadla, ç / ğ / ı yazmadan');
  assert.deepEqual(ad('finans'), ['bora'], 'bölümle');
  assert.deepEqual(ad('ceo'), ['arda'], 'unvanla');
  assert.deepEqual(ad('zzz'), []);
  assert.equal(E.ajanSuz(K, '', 2).length, 2);
});

test('imleçteki etiket: "@" satır başında ya da boşluktan sonra; e-posta adresi ve uzun / çok sözcüklü metin değil', () => {
  const b = (m, i) => E.etiketBaglami(m, i == null ? m.length : i);
  assert.deepEqual(b('@'), { bas: 0, sorgu: '' });
  assert.deepEqual(b('@ar'), { bas: 0, sorgu: 'ar' });
  assert.deepEqual(b('selam @Arda Y'), { bas: 6, sorgu: 'Arda Y' });
  assert.deepEqual(b('a\n@bo'), { bas: 2, sorgu: 'bo' });
  assert.equal(b('deniz@ornek.com'), null, 'e-posta adresi seçici açmaz');
  assert.equal(b('@arda çığır şu işi yap'), null, 'üç sözcükten uzun: artık etiket değil');
  assert.equal(b('@ar\nyeni satır'), null);
  assert.equal(b('@ arda'), null);
  assert.equal(b('merhaba'), null);
  assert.deepEqual(b('@ar ve @bo', 3), { bas: 0, sorgu: 'ar' }, 'imlecin bulunduğu etiket');
  assert.deepEqual(E.etiketEkle('@ar şu işi yap', { bas: 0, sorgu: 'ar' }, 'Arda Çığır', 3), { metin: '@Arda Çığır şu işi yap', imlec: 12 });
  assert.deepEqual(E.etiketEkle('bak @bo', { bas: 4, sorgu: 'bo' }, 'Bora TUNÇ', 7), { metin: 'bak @Bora TUNÇ ', imlec: 15 });
});

test('metindeki etiketler: bilinen adlar (uzun ad önce), harf duyarsız, sözcük sınırı', () => {
  const e = (m) => E.etiketleriBul(m, K).map((x) => x.key + ':' + m.slice(x.bas, x.son));
  assert.deepEqual(e('@Arda Çığır raporu hazırla'), ['arda:@Arda Çığır']);
  assert.deepEqual(e('@arda cigir ve @BORA TUNÇ'), ['arda:@arda cigir', 'bora:@BORA TUNÇ']);
  assert.deepEqual(e('@Arda bak'), ['arda2:@Arda'], 'yalnız "Arda": o adı taşıyan ajan');
  assert.deepEqual(e('@Arda Çığırlar'), ['arda2:@Arda'], 'ad sözcük ortasında bitemez: uzun ad eşleşmez, kısa ad eşleşir');
  assert.deepEqual(e('deniz@Arda Çığır'), [], 'önünde harf varsa etiket değil');
  assert.deepEqual(e('@Kimse @ @@'), []);
  assert.deepEqual(e('@Işın Çağ, @isin cag.'), ['isin:@Işın Çağ', 'isin:@isin cag']);
  assert.deepEqual(E.etiketleriBul('@Arda', []), []);
});

test('elle yazılmış ad: büyük harfli soyad, küçük harf, yalnız ilk ad / anahtar (tekil eşleşme); iki eşleşme çözülmez', () => {
  const KK = E.kisileriHazirla([{ key: 'ceyda', ad: 'Ceyda SOLMAZ', unvan: 'Muhasebe', bolum: 'finans' }, { key: 'derya', ad: 'Derya ŞAHİN', unvan: 'Tahsilat', bolum: 'finans' },
    { key: 'ali', ad: 'Ali Kaya' }, { key: 'ali2', ad: 'Ali Demir' }]);
  const e = (m) => E.etiketleriBul(m, KK).map((x) => x.key + ':' + m.slice(x.bas, x.son));
  assert.deepEqual(e('@Ceyda SOLMAZ Zeta firmasına e-posta at'), ['ceyda:@Ceyda SOLMAZ'], 'soyadı büyük harfle elle yazılmış');
  assert.deepEqual(e('@ceyda solmaz bak'), ['ceyda:@ceyda solmaz']);
  assert.deepEqual(e('@CEYDA SOLMAZ bak'), ['ceyda:@CEYDA SOLMAZ']);
  assert.deepEqual(e('@Ceyda Solmaz, bak'), ['ceyda:@Ceyda Solmaz']);
  assert.deepEqual(e('@ceyda şuna bak'), ['ceyda:@ceyda'], 'yalnız ilk ad: ekipte tek Ceyda var');
  assert.deepEqual(e('@Ceyda, şuna bak'), ['ceyda:@Ceyda']);
  assert.deepEqual(e('@derya ve @DERYA ŞAHİN'), ['derya:@derya', 'derya:@DERYA ŞAHİN'], 'Türkçe harf duyarsız');
  assert.deepEqual(e('@ali şuna bak'), [], 'iki Ali var: belirsiz etiket çözülmez (seçici açık kalır)');
  assert.deepEqual(e('@Ali Kaya şuna bak'), ['ali:@Ali Kaya']);
  assert.deepEqual(e('@ali2 şuna bak'), ['ali2:@ali2'], 'anahtarla');
  assert.deepEqual(e('@ceydanur bak'), [], 'ilk ad sözcüğün tamamı olmalı');
  assert.deepEqual(e('bilgi@ceyda.example'), [], 'e-posta adresi etiket değil');
  const k = E.gonderimKarari('@Ceyda SOLMAZ Zeta firmasından ilgili konuştuğun kişiye e-posta ile konuyu bildir', KK, 'dogrudan', true);
  assert.deepEqual([k.yol, k.ajan, k.ekli], ['dogrudan', 'ceyda', true], 'tek etiketle başlayan EKLİ ileti doğrudan Ceyda\'ye gider');
  assert.equal(E.gonderimKarari('@ali şuna bak', KK, 'dogrudan', false).yol, 'yok', 'belirsiz ad: doğrudan gitmez');
  const src = readFileSync(new URL('../pi/panel/static/etiket.js', import.meta.url), 'utf8');
  assert.match(src, /ekler = await o\.ekleriYukle\(\)/, 'ekli doğrudan görevde ekler önce panelin deposuna yüklenir');
  assert.match(src, /ek aktarılamadı: /, 'kart aktarılamayan eki söyler');
  assert.match(src, /Maestro\\'ya da haber verildi/, 'kart Maestro\'ya haber verildiğini söyler');
});

test('gönderim kararı: tek etiketle BAŞLAYAN ileti doğrudan; ötekiler ipucu', () => {
  const k = (m, ayar = 'dogrudan', ek = false) => { const r = E.gonderimKarari(m, K, ayar, ek); return [r.yol, r.ajan || '', r.metin || '', r.etiketler.join(',')]; };
  assert.deepEqual(k('@Arda Çığır Aralık tahsilat raporunu hazırla.'), ['dogrudan', 'arda', 'Aralık tahsilat raporunu hazırla.', 'arda']);
  assert.deepEqual(k('  @arda cigir: şunu yap'), ['dogrudan', 'arda', 'şunu yap', 'arda'], 'baştaki boşluk ve ayraç atılır');
  assert.deepEqual(k('@Arda Çığır, raporu hazırla', 'ipucu'), ['ipucu', '', '', 'arda'], 'ayar ipucu: her zaman Maestro\'ya');
  assert.deepEqual(k('Raporu @Arda Çığır hazırlasın'), ['ipucu', '', '', 'arda'], 'etiket ortada');
  assert.deepEqual(k('@Arda Çığır ve @Bora TUNÇ birlikte baksın'), ['ipucu', '', '', 'arda,bora'], 'birden çok ajan');
  assert.deepEqual(k('@Arda Çığır şunu yap, sonra @Arda Çığır bana yaz'), ['ipucu', '', '', 'arda'], 'aynı ajan iki kez: metin belirsiz');
  assert.deepEqual(k('@Arda Çığır'), ['ipucu', '', '', 'arda'], 'gövdesiz etiket görev olmaz');
  assert.deepEqual(k('@Arda Çığır x'), ['ipucu', '', '', 'arda'], 'tek harf görev olmaz');
  assert.deepEqual(k('@Arda Çığır ekteki dosyaya bak', 'dogrudan', true), ['dogrudan', 'arda', 'ekteki dosyaya bak', 'arda'], 'ekli ileti de doğrudan o ajana gider (ekler Kütüphane\'ye aktarılır)');
  assert.equal(E.gonderimKarari('@Arda Çığır ekteki dosyaya bak', K, 'dogrudan', true).ekli, true);
  assert.equal(E.gonderimKarari('@Arda Çığır ekteki dosyaya bak', K, 'dogrudan', false).ekli, false);
  assert.deepEqual(k('@Arda Çığır ekteki dosyaya bak', 'ipucu', true), ['ipucu', '', '', 'arda'], 'ayar ipucu ise ekli ileti de Maestro\'ya');
  assert.deepEqual(k('@Arda Çığır ' + 'a'.repeat(4001)), ['ipucu', '', '', 'arda'], '4000 karakter üstü doğrudan gitmez');
  assert.deepEqual(k('@Kimse şunu yap'), ['yok', '', '', '']);
  assert.deepEqual(k('e-posta deniz@ornek.com'), ['yok', '', '', '']);
  assert.deepEqual(k(''), ['yok', '', '', '']);
  assert.deepEqual([E.ayarOku('ipucu'), E.ayarOku('dogrudan'), E.ayarOku(null), E.ayarOku('x')], ['ipucu', 'dogrudan', 'dogrudan', 'dogrudan'], 'varsayılan doğrudan');
});

test('durum adları ve bitiş', () => {
  assert.deepEqual(['todo', 'in_progress', 'in_review', 'blocked', 'done', 'cancelled', 'yeni_durum', ''].map(E.durumYazi), ['sırada', 'çalışıyor', 'incelemede', 'takıldı', 'bitti', 'iptal edildi', 'yeni durum', 'açıldı']);
  assert.deepEqual([E.durumBitti('done'), E.durumBitti('cancelled'), E.durumBitti('in_progress')], [true, true, false]);
});

test('devir kartı (Ortak 0.5.20): durum adları, başlık, listedeki durum', () => {
  assert.deepEqual(['sirada', 'calisiyor', 'hesap_siniri', 'bekliyor', 'birakildi', 'kapali', 'kapandi', 'bilinmeyen', ''].map(E.devirDurumYazi),
    ['sırada', 'çalışıyor', 'hesap sınırında', 'bekliyor', 'bırakıldı', 'otomatik kapalı', 'kapandı', 'bekliyor', 'bekliyor']);
  assert.equal(E.devirBaslik({ ad: 'Gökhan', gorev: 'ABC-12' }), "Gökhan işi Maestro'ya devretti · ABC-12");
  assert.equal(E.devirBaslik({ gorev: 'ABC-12' }), "Ekip işi Maestro'ya devretti · ABC-12");
  assert.equal(E.devirBaslik({ ad: '<img src=x onerror=alert(1)>', gorev: 'ABC-12"><b>' }), "<img src=x onerror=alert(1)> işi Maestro'ya devretti · ?",
    'ad yalnız metin (textContent ile basılır), kalıba uymayan tanıtıcı yazılmaz');
  assert.equal(E.devirBaslik({ ad: 'x'.repeat(40), gorev: 'ABC-1' }), 'x'.repeat(30) + " işi Maestro'ya devretti · ABC-1", 'ad 30 karakterle sınırlı');
  const j = { tamam: true, devirler: [{ gorev: 'ABC-12', durum: 'bekliyor', neden: 'günlük sınır doldu (10)' }] };
  assert.deepEqual(E.devirListedeDurum(j, 'ABC-12', 2000, 1000), { durum: 'bekliyor', neden: 'günlük sınır doldu (10)' });
  assert.deepEqual(E.devirListedeDurum(j, 'ABC-13', 2000, 1000), { durum: 'kapandi', neden: '' }, 'kart çizildikten sonra alınan listede yok: kapandı');
  assert.equal(E.devirListedeDurum(j, 'ABC-13', 900, 1000), null, 'kart çizilmeden önce alınmış liste: bilinmez (yeni devir henüz yok olabilir)');
  assert.equal(E.devirListedeDurum(null, 'ABC-12', 2000, 1000), null, 'liste alınamadı: bilinmez');
  const src = readFileSync(new URL('../pi/panel/static/etiket.js', import.meta.url), 'utf8');
  assert.match(src, /fetch\('\/api\/ortak\/devir'/, "durum panelin yerel listesinden (Ortak'a doğrudan değil)");
  const k = readFileSync(new URL('../pi/panel/static/konsol.js', import.meta.url), 'utf8');
  assert.match(k, /o\.devir && !MASA\) \{ akis\.append\(devirKarti\(o\.devir\)\)/, 'devir kartı yalnız konsolda; masada satır');
});

test('olay satırı bağlantıları, onay kartı nedeni, iç tur rozeti (yalnız panelin alanlarından)', () => {
  assert.deepEqual(E.olayBaglari({ engine: 'gorev_bitti', gorev: 'ABC-7', gorev_url: 'https://engine.ornek.com/ABC/issues/ABC-7' }),
    [{ metin: 'Görevi aç ↗', href: 'https://engine.ornek.com/ABC/issues/ABC-7' }]);
  assert.deepEqual(E.olayBaglari({ engine: 'onay_bekliyor', gorev: 'ABC-7', gorev_url: 'https://engine.ornek.com/ABC/issues/ABC-7' }).map((b) => b.metin), ['Görevi aç ↗', 'Onaylar']);
  assert.deepEqual(E.olayBaglari({ engine: 'beceri_kart' }), [{ metin: 'Onaylar', hash: '#onaylar' }]);
  assert.deepEqual(E.olayBaglari({ engine: 'gorev_bitti', gorev: 'ABC-7', gorev_url: 'javascript:alert(1)' }), [], 'yalnız https');
  assert.deepEqual(E.olayBaglari({ gorev: 'ABC-7"><b>', gorev_url: 'https://engine.ornek.com/x' }), [], 'kalıba uymayan tanıtıcı');
  assert.deepEqual(E.olayBaglari({ gorev: 'ABC-7', gorev_url: 'https://x" onmouseover="a' }), [], 'adreste tırnak / boşluk yok');
  assert.deepEqual(E.olayBaglari({ metin: 'düz sistem satırı' }), []);
  assert.deepEqual(E.olayBaglari(null), []);
  assert.deepEqual(['koruma', 'tv_her_zaman', 'her_zaman', 'oto_disi', 'uzakta', 'sinirli_tur', '', 'bilinmeyen', 'constructor', '__proto__'].map(E.onayNedenYazi),
    ['onay kapısı korunur', 'televizyon turu', 'her zaman sorulur', 'giden ileti / altyapı', 'başında değilsiniz', 'masa turu', '', '', '', '']);
  assert.deepEqual(['beceri', 'rutin', '', 'slack', undefined].map(E.icRozet), ['BECERİ', 'RUTİN', '', '', '']);
  assert.equal(E.devirDurumYazi('constructor'), 'bekliyor', 'bilinmeyen durum adı nesne özelliğine düşmez');
  const k = readFileSync(new URL('../pi/panel/static/konsol.js', import.meta.url), 'utf8');
  assert.match(k, /o\.slack \? 'SLACK' : icRozet\(o\.ic\) \|\| o\.sesli/, 'rozet yalnız panelin kullanici.ic alanından');
  assert.match(k, /const nd = o\.oto \? '' : onayNedenYazi\(o\.neden\)/, 'neden yalnız sorulan kartın başlığında');
  assert.match(k, /satirBaglari\(msj\('sis', o\.metin\), o\)/);
});

test('rozet anahtarı ASCII, devir penceresi olayı sahibinin yanıtını bölmez', () => {
  assert.deepEqual(['BECERİ', 'RUTİN', 'MASA', 'SLACK', 'SENSEI', 'SES', '', undefined, 'constructor'].map(E.rozetAnahtari),
    ['beceri', 'rutin', 'masa', 'slack', 'sensei', 'ses', '', '', 'constructor']);
  assert.ok(['beceri', 'rutin'].every((k) => /^[a-z]+$/.test(E.rozetAnahtari(k === 'beceri' ? 'BECERİ' : 'RUTİN'))), 'U+0307 yok');
  assert.deepEqual([{ id: 'devir-1734000000000' }, { id: 'toolu_01', ust: 'devir-1734000000000' }, { id: 'toolu_01', ust: 'ana' }, { id: 'devirx-1' },
    { id: 'devir-1; x' }, { ust: null }, null].map(E.devirPencereOlayi), [true, true, false, false, false, false, false]);
  const k = readFileSync(new URL('../pi/panel/static/konsol.js', import.meta.url), 'utf8');
  assert.match(k, /case 'arac': if \(!devirPencereOlayi\(o\)\) acikMsj = null;/, 'devir oturumunun araç olayı açık yanıt balonunu kapatmaz');
  assert.match(k, /s\.dataset\.rozet = rozetAnahtari\(s\.textContent\)/);
  const h = readFileSync(new URL('../pi/panel/static/index.html', import.meta.url), 'utf8');
  assert.match(h, /\.mikS\[data-rozet=beceri\],\.mikS\[data-rozet=rutin\]\{/, 'BECERİ / RUTİN rozetinin CSS kuralı');
});

test('devir olayı açık Devirler panosunu yeniler (2026-12-13): yalnız panelin yapısal alanları; geçmişten değil', () => {
  const evet = [{ t: 'sistem_mesaj', metin: '↪️ Engine · Gökhan işi devretti', devir: { gorev: 'ABC-12' } },
    { t: 'sistem_mesaj', metin: '↪️ Devir · ABC-227 kapandı: Ortak\'ta artık açık değil', devir_degisti: true },
    { t: 'arac', id: 'devir-1765600000000', ust: null, ad: 'Devir' }];
  const hayir = [{ t: 'sistem_mesaj', metin: '↪️ Devir · ABC-227 kapandı' }, { t: 'sistem_mesaj', metin: 'x', devir_degisti: 'evet' },
    { t: 'sistem_mesaj', metin: 'x', devir: 'ABC-1' }, { t: 'arac', id: 'toolu_01', ust: 'devir-1765600000000' },
    { t: 'arac_sonuc', id: 'devir-1765600000000' }, { t: 'arac', id: 'devirx-1' }, { t: 'delta', metin: 'devir' }, null];
  assert.deepEqual(evet.map(E.devirDegisimOlayi), [true, true, true]);
  assert.deepEqual(hayir.map(E.devirDegisimOlayi), hayir.map(() => false), 'düz satır metni, oturumun araç olayları, pencere kapanışı sayılmaz');
  const k = readFileSync(new URL('../pi/panel/static/konsol.js', import.meta.url), 'utf8');
  assert.match(k, /if \(!MASA && !gecmis && devirDegisimOlayi\(o\)\) window\.dispatchEvent\(new CustomEvent\('maestro-devir'\)\);/, 'geçmiş yeniden çizilirken yenileme yok');
  const p = readFileSync(new URL('../pi/panel/static/onaylar.js', import.meta.url), 'utf8');
  assert.match(p, /window\.addEventListener\('maestro-devir', \(\) => \{ if \(!pencere\.open\) return;/, 'yalnız açık pencere yenilenir');
});

test('iç turun yanıtı da rozetli (2026-12-13: beceri revize yanıtı olağan Maestro iletisi gibi görünüyordu)', () => {
  assert.deepEqual([['maestro', 'beceri'], [null, 'rutin'], ['sensei', 'beceri'], ['sensei', null], [null, null], [undefined, 'slack'], [null, 'constructor']]
    .map(([k, i]) => E.yanitRozeti(k, i)), ['BECERİ', 'RUTİN', 'SENSEI', 'SENSEI', undefined, undefined, undefined]);
  const k = readFileSync(new URL('../pi/panel/static/konsol.js', import.meta.url), 'utf8');
  assert.match(k, /turKarakter = o\.karakter \|\| null; turIc = o\.ic \|\| null;/, 'turun iç tur alanı kullanici olayından (panelin alanı)');
  assert.match(k, /acikMsj = sonYanit = msj\('o', '', yanitRozeti\(turKarakter, turIc\)\)/, 'canlı yanıt balonu rozetli');
  assert.match(k, /case 'asistan': if \(gecmis\) \{ const d = msj\('o', '', yanitRozeti\(o\.karakter, o\.ic\)\)/, 'geçmişten çizilen yanıt rozetli');
  assert.equal((k.match(/turKarakter = null; turIc = null;/g) || []).length, 2, 'kendiliğinden turda ve tur bitince sıfırlanır');
});

test('md.js: ajan çipi ([@Ad](agent://…), @Ad), bilinmeyen ad düz metin, akışta yarım ad', () => {
  const p = (m) => MD.mdSatirIci(m).map((x) => (x.t === 'ajan' ? '<' + x.key + '>' : x.t === 'metin' ? x.v : '[' + x.t + ']')).join('');
  MD.ajanlariBildir([]);
  assert.equal(p('İşi @Arda Çığır yapacak'), 'İşi @Arda Çığır yapacak', 'liste yokken hiçbir şey değişmez');
  assert.equal(p('[@Arda Çığır](agent://arda) bakıyor'), '@Arda Çığır bakıyor', 'bilinmeyen ajan bağlantısı düz metne iner (agent:// tıklanabilir olmaz)');
  MD.ajanlariBildir(K);
  assert.equal(p('İşi @Arda Çığır yapacak, @bora tunç denetleyecek.'), 'İşi <arda> yapacak, <bora> denetleyecek.');
  assert.equal(p('[@Arda Çığır](agent://arda) bakıyor'), '<arda> bakıyor');
  assert.equal(p('[@Patron](agent://00000000-0000-4000-8000-000000000001)'), '<arda>', 'Engine kimliğiyle de çözülür');
  assert.equal(p('[@Kimse](agent://yok) ve @Kimse'), '@Kimse ve @Kimse', 'bilinmeyen ad düz metin');
  assert.equal(p('**@Eda ARMAN** tasarladı'), '[kalin] tasarladı');
  assert.deepEqual(MD.mdSatirIci('**@Eda ARMAN**')[0].c.map((x) => x.t), ['ajan'], 'kalın içinde de çip');
  assert.equal(p('`@Arda Çığır`'), '[kod]', 'kod içinde çip yok');
  assert.equal(p('deniz@Arda Çığır'), 'deniz@Arda Çığır');
  for (const yarim of ['@', '@A', '@Ard', '[@Arda Çığır](agent://ar', '[@Arda'])
    assert.doesNotThrow(() => p('Görev ' + yarim), yarim);
  assert.equal(p('Görev @Ard'), 'Görev @Ard', 'akışta yarım ad düz metin');
  assert.equal(p('Görev @Arda'), 'Görev <arda2>', 'tamamlanan ad çipe döner (kısa adlı ajan varsa o)');
  assert.equal(p('Görev @Arda Çığır'), 'Görev <arda>');
  MD.ajanlariBildir([{ key: 'x', ad: 'A', avatar: 'javascript:alert(1)' }]);
  assert.equal(MD.mdSatirIci('@A')[0].avatar, '', 'güvensiz portre adresi çipe girmez');
  MD.ajanlariBildir([]);
});

test('kaynak: sayfa servise doğrudan gitmez, HTML basmaz; md.js durağan içe almaz', () => {
  const s = readFileSync(new URL('../pi/panel/static/etiket.js', import.meta.url), 'utf8').replace(/(^|[^:'"`\\])\/\/[^\n]*/g, '$1');
  assert.doesNotMatch(s, /\.innerHTML|insertAdjacentHTML|\beval\(|\/api\/v1\/|Bearer/);
  assert.match(s, /'X-Maestro-Posta': '1'/, 'doğrudan görev sahibinin kapısından');
  assert.match(s, /\/api\/ortak\/ajan-gorev/);
  assert.doesNotMatch(s, /SpeechRecognition|mikrofon/i, 'sesle yazımda etiket yok: yalnız klavye');
  assert.doesNotMatch(readFileSync(new URL('../pi/panel/static/md.js', import.meta.url), 'utf8'), /^\s*import\s/m);
  const k = readFileSync(new URL('../pi/panel/static/konsol.js', import.meta.url), 'utf8');
  assert.match(k, /etiketler: !sesli && etiketler && etiketler\.length \? etiketler : undefined/, 'sesli sözde etiket gönderilmez');
});
