// ek_kutuphane.test.mjs — sohbete Kütüphane'den belge ekleme (2026-12-10): ek-kutuphane.js'in saf bölümü + gönderim yolu kuralı.
//   seçici görünüm modeli (son kullanılanlar, koleksiyon, çoklu seçim ≤ 10), satır / çip modeli, son kullanılanlar (yalnız kimlik + başlık),
//   servis sorgusu, "dosyayı da gönder" uygunluğu, gönderim kurulumu (yalnız kimlik listesi), "#" tetikleme kuralları (Markdown başlığı,
//   rakam, C#, URL, Slack kanalı, Esc ile kapatılan konum), "#…" parçasının metinden silinmesi;
//   gönderim yolu: balon Enter'da senkron çizilir (ilk `await`ten önce), etiket kararı bellekteki listeyle verilir (ağ beklenmez).
// Çalıştırma: node --test sunucu/posta/ek_kutuphane.test.mjs
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const K = await import('../pi/panel/static/ek-kutuphane.js');
const oku = (ad) => readFileSync(new URL('../pi/panel/static/' + ad, import.meta.url), 'utf8');
const SIMDI = Date.parse('2026-12-10T12:00:00+03:00');
const id = (n) => 'a_' + String(n).padStart(16, '0');
const PDF = { id: id(1), baslik: 'Aralık  tahsilat\nraporu', tur: 'belge-pdf', gorunum: 'pdf', bicim: 'pdf', surum: 2, sayfa: 3, boyut: 49840, guncelleme: '2026-12-10T09:00:00+03:00',
  onizleme_url: `/api/ortak/kutuphane/${id(1)}/onizleme?surum=2`, durum: 'yayinda' };
const GORSEL = { id: id(2), baslik: 'Logo', tur: 'gorsel', gorunum: 'gorsel', bicim: 'png', surum: 1, boyut: 20000, onizleme_url: 'https://kotu.example/x.webp' };
const KOL = { id: id(3), baslik: 'Çınar sözleşmeleri', tur: 'koleksiyon', gorunum: 'agac', surum: 5, sayfa: 9 };
const VIDEO = { id: id(4), baslik: 'Tanıtım', tur: 'diger', gorunum: 'video', bicim: 'mp4', surum: 1, boyut: 9e6 };

test('satır modeli: tür adı, sürüm, sayfa, zaman; önizleme yalnız panelin vekil yolundan; koleksiyonda sürüm yok', () => {
  const m = K.satirModeli(PDF, SIMDI);
  assert.deepEqual([m.baslik, m.tur, m.surum, m.alt, m.koleksiyon], ['Aralık tahsilat raporu', 'PDF', 'v2', 'PDF · v2 · 3 sayfa · 3 sa önce', false]);
  assert.equal(m.onizleme, PDF.onizleme_url);
  assert.equal(K.satirModeli(GORSEL, SIMDI).onizleme, '', 'yabancı adres küçük resim olmaz');
  const k = K.satirModeli(KOL, SIMDI);
  assert.deepEqual([k.koleksiyon, k.surum, k.alt, k.simge], [true, '', 'Koleksiyon', 'klasor']);
  assert.equal(K.satirModeli(VIDEO, SIMDI).tur, 'Video', 'bilinmeyen türde görünümün adı');
  assert.deepEqual([K.satirModeli({ id: id(9), baslik: 'yalnız başlık' }, SIMDI).alt, K.satirModeli({ id: id(9) }, SIMDI).baslik], ['', 'Adsız belge'], 'son kullanılan: yalnız kimlik + başlık');
  for (const bozuk of [null, {}, { id: 'a_123' }, { id: '../' + id(1) }, 'a']) assert.equal(K.satirModeli(bozuk, SIMDI), null);
});

test('çoklu seçim: en çok 10; doluyken yenisi eklenmez, seçili olan kaldırılabilir', () => {
  let s = [];
  for (let i = 1; i <= 10; i++) s = K.secimDegistir(s, id(i)).secili;
  assert.equal(s.length, 10);
  const dolu = K.secimDegistir(s, id(11));
  assert.deepEqual([dolu.degisti, dolu.dolu, dolu.secili.length], [false, true, 10]);
  const cikar = K.secimDegistir(s, id(3));
  assert.deepEqual([cikar.degisti, cikar.secili.length, cikar.secili.includes(id(3))], [true, 9, false]);
  assert.deepEqual(K.secimDegistir([id(1)], 'bozuk'), { secili: [id(1)], degisti: false, dolu: false });
  assert.deepEqual(K.secimDegistir(['bozuk', id(1)], id(2)).secili, [id(1), id(2)], 'bozuk kimlik listede kalmaz');
  assert.equal(K.AZAMI, 10);
});

test('son kullanılanlar: yalnız kimlik + başlık saklanır; en yeni başta, yinelenen bir kez, en çok 8; bozuk kayıt atılır', () => {
  const s = K.sonlarEkle([{ id: id(1), baslik: 'eski' }], [PDF, GORSEL]);
  assert.deepEqual(s, [{ id: id(2), baslik: 'Logo' }, { id: id(1), baslik: 'Aralık tahsilat raporu' }]);
  assert.deepEqual(Object.keys(s[0]), ['id', 'baslik'], 'tür, önizleme adresi, özet saklanmaz');
  assert.equal(K.sonlarEkle(s, Array.from({ length: 12 }, (_, i) => ({ id: id(20 + i), baslik: 'b' + i }))).length, K.SON_AZAMI);
  assert.deepEqual(K.sonlarOku('[{"id":"' + id(5) + '","baslik":"x","gizli":1},{"id":"kotu"},7,null,{"id":"' + id(5) + '"}]'), [{ id: id(5), baslik: 'x' }]);
  for (const bozuk of ['{', 'null', '"a"', undefined, null, 5]) assert.deepEqual(K.sonlarOku(bozuk), []);
});

test('servis sorgusu: arama, tür çipi (görünüm ya da tür), koleksiyon, limit', () => {
  const q = (s) => Object.fromEntries(new URLSearchParams(K.sorguKur(s).slice(1)));
  assert.deepEqual(q({ sorgu: '  teklif   2026 ' }), { q: 'teklif 2026', limit: '40' });
  assert.deepEqual(q({ tur: 'pdf' }), { gorunum: 'pdf', limit: '40' });
  assert.deepEqual(q({ tur: 'koleksiyon' }), { tur: 'koleksiyon', limit: '40' });
  assert.deepEqual(q({ tur: 'uydurma', koleksiyon: { id: id(3), baslik: 'x' }, limit: 8 }), { koleksiyon: id(3), limit: '8' });
  assert.deepEqual(q({ koleksiyon: { id: '../x' } }), { limit: '40' });
  assert.deepEqual(K.TURLER.map((t) => t.ad), ['Tümü', 'PDF', 'Görsel', 'Tablo', 'Metin', 'Video', 'Koleksiyon']);
});

test('seçici modeli: kök liste (son kullanılanlar önce, yinelenmeden), seçim sayacı, dolu', () => {
  const m = K.seciciModeli({ kartlar: [PDF, GORSEL, KOL], sonlar: [{ id: id(2), baslik: 'eski ad' }, { id: id(7), baslik: 'Listede olmayan' }], secili: [id(1)], sorgu: '', tur: '', koleksiyon: null }, SIMDI);
  assert.deepEqual([m.baslik, m.geri, m.bos], ['Kütüphaneden ekle', false, '']);
  assert.deepEqual(m.bolumler.map((b) => [b.ad, b.satirlar.map((s) => s.id)]), [['Son kullanılanlar', [id(2), id(7)]], ['Kütüphane', [id(1), id(3)]]]);
  assert.equal(m.bolumler[0].satirlar[0].baslik, 'Logo', 'son kullanılan listede de varsa güncel kartı gösterilir');
  assert.deepEqual(m.duz.map((s) => [s.id, s.secili, s.son]), [[id(2), false, true], [id(7), false, true], [id(1), true, false], [id(3), false, false]]);
  assert.deepEqual([m.sayac, m.ekle, m.ekleEtkin, m.dolu], ['1 / 10 seçildi', 'Ekle (1)', true, false]);
  const dolu = K.seciciModeli({ kartlar: [PDF, GORSEL], secili: Array.from({ length: 10 }, (_, i) => id(i + 2)) }, SIMDI);
  assert.deepEqual(dolu.duz.map((s) => [s.id, s.secili, s.engelli]), [[id(1), false, true], [id(2), true, false]], 'doluyken seçilmemiş satır engelli, seçili olan kaldırılabilir');
  assert.deepEqual([dolu.dolu, dolu.sayac], [true, '10 / 10 seçildi']);
});

test('seçici modeli: arama / tür süzgecinde son kullanılanlar yok; koleksiyon içi (geri, başlık); boş durumlar', () => {
  const sonlar = [{ id: id(2), baslik: 'Logo' }];
  const a = K.seciciModeli({ kartlar: [PDF], sonlar, secili: [], sorgu: 'rapor' }, SIMDI);
  assert.deepEqual(a.bolumler.map((b) => b.ad), [''], 'aramada tek düz liste');
  assert.deepEqual(K.seciciModeli({ kartlar: [PDF], sonlar, secili: [], tur: 'pdf' }, SIMDI).duz.map((s) => s.id), [id(1)]);
  const k = K.seciciModeli({ kartlar: [PDF], sonlar, secili: [], koleksiyon: { id: id(3), baslik: 'Çınar sözleşmeleri' } }, SIMDI);
  assert.deepEqual([k.baslik, k.geri, k.duz.length, k.bolumler[0].ad], ['Çınar sözleşmeleri', true, 1, '']);
  const bos = (d) => K.seciciModeli({ kartlar: [], secili: [], ...d }, SIMDI).bos;
  assert.deepEqual([bos({ yukleniyor: true }), bos({ sorgu: 'zzz' }), bos({ tur: 'video' }), bos({ koleksiyon: { id: id(3), baslik: 'x' } }), bos({}), bos({ hata: 'Panele ulaşılamadı' })],
    ['Yükleniyor…', 'Eşleşen belge yok', 'Eşleşen belge yok', 'Bu koleksiyon boş', 'Kütüphane boş', 'Panele ulaşılamadı']);
  assert.deepEqual([k.ekle, k.ekleEtkin, k.sayac], ['Ekle', false, 'En çok 10 belge']);
});

test('"dosyayı da gönder": yalnız görsel ve 10 MB\'a kadar PDF', () => {
  assert.equal(K.dosyaGonderilebilir(PDF), 'pdf');
  assert.equal(K.dosyaGonderilebilir(GORSEL), 'gorsel');
  assert.equal(K.dosyaGonderilebilir({ ...PDF, boyut: K.DOSYA_AZAMI }), 'pdf');
  for (const k of [{ ...PDF, boyut: K.DOSYA_AZAMI + 1 }, { ...PDF, boyut: 0 }, { ...PDF, boyut: null }, VIDEO, KOL, { ...PDF, bicim: 'docx' }, { ...GORSEL, bicim: 'svg' }, { id: id(1), baslik: 'kartsız' }, null])
    assert.equal(K.dosyaGonderilebilir(k), '', JSON.stringify(k));
  assert.equal(K.dosyaAdi(PDF), 'aralik-tahsilat-raporu.pdf');
  assert.equal(K.dosyaAdi({ baslik: '../../etc/passwd', bicim: 'jpeg' }), 'etc-passwd.jpg');
  assert.equal(K.dosyaAdi({ baslik: '   ', bicim: 'png' }), 'belge.png');
});

test('gönderim kurulumu: tarayıcı yalnız kimlik listesi yollar (başlık / tür gitmez); en çok 10, yinelenmez; dosya yalnız uygun ve işaretli çipte', () => {
  const cipler = [{ id: id(1), baslik: 'x', kart: PDF, dosya: true }, { id: id(2), baslik: 'y', kart: GORSEL, dosya: false }, { id: id(1), kart: PDF, dosya: true }, { id: 'bozuk' }, null,
    { id: id(4), kart: VIDEO, dosya: true }, { id: id(3), kart: null, dosya: true }];
  const g = K.gonderimKur('  şuna bak  ', cipler);
  assert.deepEqual(g, { metin: 'şuna bak', belgeler: [id(1), id(2), id(4), id(3)], dosyalar: [id(1)] });
  assert.ok(g.belgeler.every((x) => typeof x === 'string' && /^a_[0-9a-f]{16}$/.test(x)));
  assert.equal(K.gonderimKur('', Array.from({ length: 14 }, (_, i) => ({ id: id(i + 1) }))).belgeler.length, 10);
  assert.deepEqual(K.gonderimKur(null, null), { metin: '', belgeler: [], dosyalar: [] });
  assert.deepEqual(K.gonderimKur('düz ileti', []), { metin: 'düz ileti', belgeler: [], dosyalar: [] }, 'belgesiz iletide ek alan yok');
});

test('"#" tetikler: "#" + en az bir harf, satır başında ya da boşluktan sonra', () => {
  const b = (m, i) => K.diyezBaglami(m, i == null ? m.length : i);
  assert.deepEqual(b('#t'), { bas: 0, sorgu: 't' });
  assert.deepEqual(b('şuna bak #teklif'), { bas: 9, sorgu: 'teklif' });
  assert.deepEqual(b('bak #aralık rap'), { bas: 4, sorgu: 'aralık rap' }, 'iki sözcüklü başlık aranabilir');
  assert.deepEqual(b('satır\n#Çağrı'), { bas: 6, sorgu: 'Çağrı' });
  assert.deepEqual(b('#q4-rapor_v2.1'), { bas: 0, sorgu: 'q4-rapor_v2.1' });
  assert.deepEqual(b('#genel-kanal'), { bas: 0, sorgu: 'genel-kanal' }, 'Slack kanalı kalıbı aranır; eşleşen belge yoksa seçici görünmez (aşağıdaki sınama)');
  assert.deepEqual(b('#teklif sonrası', 7), { bas: 0, sorgu: 'teklif' }, 'imleç sorgunun sonunda');
});

test('"#" tetiklemez: Markdown başlığı, rakam, boşluk, sözcük ortası (C#), URL, noktalama, uzun / çok sözcüklü metin', () => {
  const b = (m, i) => K.diyezBaglami(m, i == null ? m.length : i);
  for (const m of ['#', '# ', '# Başlık', '## Alt başlık', 'metin\n# Başlık', '#1', '#12 numaralı iş', '#-x', '#_x', 'C#', 'C# dili', 'F#m akoru', 'a#b', 'https://ornek.com/sayfa#bolum',
    'bkz. https://maestro.ornek.com/#kutuphane/a_0000000000000001', '(#teklif', '#teklif,', '#teklif: şu', '#teklif) ve', '#a  b', '#bir iki üç dört', '#' + 'a'.repeat(41), '#teklif\nsonra', '#a#b', '#a @arda', 'düz metin', ''])
    assert.equal(b(m), null, JSON.stringify(m));
  assert.equal(b('C# ve #rapor', 2), null, 'imleç C#\'ın sonunda');
  assert.deepEqual(b('C# ve #rapor'), { bas: 6, sorgu: 'rapor' }, 'aynı satırdaki geçerli "#" yine çalışır');
});

test('"#": Esc ile kapatılan konum yeniden açılmaz; "#" silinince konum serbest kalır', () => {
  assert.equal(K.diyezBaglami('bak #tek', 8, 4), null, 'Esc ile kapatıldı: aynı konumda yazmaya devam edilse de açılmaz');
  assert.equal(K.diyezBaglami('bak #teklif mektubu', 19, 4), null);
  assert.deepEqual(K.diyezBaglami('bak #tek ve #rap', 16, 4), { bas: 12, sorgu: 'rap' }, 'başka konumdaki "#" açılır');
  assert.equal(K.diyezKapali('bak #tek', 4), 4);
  assert.equal(K.diyezKapali('bak tek', 4), -1, '"#" silindi');
  assert.equal(K.diyezKapali('', 4), -1);
  assert.equal(K.diyezKapali('bak #tek', -1), -1);
  assert.deepEqual(K.diyezBaglami('bak #tek', 8, K.diyezKapali('bak tek', 4)), { bas: 4, sorgu: 'tek' });
});

test('"#": eşleşen belge yoksa liste boş kalır (seçici sessizce kapalı) ve uzantısı yeniden aranmaz', () => {
  assert.deepEqual(K.diyezListe([], [], 'genel-kanal'), [], '#genel-kanal: gösterilecek satır yok → seçici açılmaz, metin olduğu gibi kalır');
  assert.equal(K.aramaGerekli('genel-kanal', ''), true);
  assert.equal(K.aramaGerekli('genel-kanal kanalına', 'genel-kanal'), false, 'boş dönen sorgunun uzantısı servise sorulmaz');
  assert.equal(K.aramaGerekli('GENEL-KANAL k', 'genel-kanal'), false);
  assert.equal(K.aramaGerekli('ge', 'genel-kanal'), true, 'sorgu kısalınca yeniden aranır');
  assert.equal(K.aramaGerekli('teklif', 'genel-kanal'), true);
  assert.equal(K.aramaGerekli('  ', ''), false);
  const etiket = oku('etiket.js');
  assert.match(etiket, /secici\.hidden = !liste\.length/, '"#" kipinde boş liste seçiciyi gizler ("belge yok" satırı çizilmez)');
  assert.match(etiket, /if \(!bag \|\| secici\.hidden \|\| e\.isComposing\) return;/, 'seçici gizliyken Enter / Tab / Esc yazma kutusunundur (ileti olağan gider)');
});

test('"#" listesi: son kullanılanlar önce (başlığı sorguyu içeren), sonra servis sonuçları; yinelenmez, en çok 8', () => {
  const sonlar = [{ id: id(2), baslik: 'Logo taslağı' }, { id: id(1), baslik: 'Aralık tahsilat raporu' }];
  assert.deepEqual(K.diyezListe(sonlar, [KOL, PDF], 'ARALIK').map((k) => k.id), [id(1), id(3)], 'Türkçe harf duyarsız; koleksiyon da listelenir');
  assert.equal(K.diyezListe(sonlar, [KOL, PDF], 'aralik')[0].surum, 2, 'son kullanılanın güncel kartı kullanılır (küçük resim, sürüm)');
  assert.deepEqual(K.diyezListe(sonlar, [], 'logo').map((k) => k.id), [id(2)], 'servis yanıtı gelmeden son kullanılanlar görünür');
  assert.deepEqual(K.diyezListe(sonlar, [GORSEL, { id: 'bozuk' }, null], 'zzz').map((k) => k.id), [id(2)]);
  assert.equal(K.diyezListe([], Array.from({ length: 20 }, (_, i) => ({ id: id(i + 1), baslik: 'b' })), 'b').length, 8);
});

test('"#": seçilen belge çipe döner ve "#…" metinden silinir', () => {
  const sil = (m, i) => { const bag = K.diyezBaglami(m, i == null ? m.length : i); return K.diyezSil(m, bag, i == null ? m.length : i); };
  assert.deepEqual(sil('#teklif'), { metin: '', imlec: 0 });
  assert.deepEqual(sil('şuna bak #teklif'), { metin: 'şuna bak ', imlec: 9 });
  assert.deepEqual(sil('bak #tek şuna', 8), { metin: 'bak şuna', imlec: 4 }, 'çift boşluk kalmaz');
  assert.deepEqual(sil('#tek şuna', 4), { metin: 'şuna', imlec: 0 });
  assert.deepEqual(sil('satır\n#rap'), { metin: 'satır\n', imlec: 6 });
});

test('"#" seçicisi "@" ile aynı bileşen: konsol sağlayıcıyı etiket.js\'e verir; ayrı bir açılır liste yok', () => {
  const konsol = oku('konsol.js'), etiket = oku('etiket.js'), ek = oku('ek-kutuphane.js');
  assert.ok(/etiketKur\(\{[\s\S]{0,400}?belge: EKB \? EKB\.diyez : null/.test(konsol), 'konsol "#" sağlayıcısını etiket.js seçicisine verir');
  assert.match(etiket, /kip === '#'/);
  assert.match(etiket, /o\.belge\.kapandi\(bag\)/, 'Esc sağlayıcıya bildirilir (aynı konumda yeniden açılmaz)');
  assert.equal((ek.match(/role: 'listbox'/g) || []).length, 1, 'ek-kutuphane.js\'te tek liste kutusu var: ＋ menüsünün seçici penceresi');
  assert.match(ek, /}, 200\);/, 'servis araması 200 ms gecikmeli');
});

test('gönderim yolu: balon Enter\'da senkron çizilir (işleyicideki ilk `await`ten önce) ve yankıyla eşlenir', () => {
  const konsol = oku('konsol.js');
  const bas = konsol.indexOf("$('giris').addEventListener('submit'"), son = konsol.indexOf('let etkGidiyor', bas);
  assert.ok(bas > 0 && son > bas);
  const govde = konsol.slice(bas, son).replace(/\/\/.*$/gm, ''), balon = govde.indexOf('yerelBalon('), bekle = govde.search(/\bawait\b/);
  assert.ok(balon > 0, 'gönderim işleyicisi iyimser balonu çizer');
  assert.ok(bekle > balon, 'balon, işleyicideki ilk await\'ten ÖNCE çizilir (hiçbir ağ isteği balonu bekletmez)');
  assert.ok(govde.indexOf("yazi.value = ''") < bekle, 'yazma kutusu da beklemeden boşalır');
  assert.doesNotMatch(govde.slice(0, balon), /fetch\(|kisileriGetir|dosyalariAl/, 'balondan önce ağ isteği yok');
  assert.match(konsol, /yankiBalonu\(o, gecmis\) \|\| msj\('ben'/, 'panelin yankısı bekleyen balonla eşleşir: çift balon çizilmez');
  assert.match(konsol, /cid: \(!sesli \|\| ek\?\.basKonus\) && ek && ek\.cid \? ek\.cid : undefined/);
  assert.match(konsol, /case 'hata': if \([^{]*else if \(!gecmis && o\.cid\) \{ yerelGeriAl\(o\.cid\);/, 'reddedilen ileti (kuyruk dolu) balonu geri alır');
});

test('gönderim yolu: düz iletide ek istek yok; etiket kararı bellekteki listeyle (ağ beklenmez)', () => {
  const konsol = oku('konsol.js'), etiket = oku('etiket.js');
  const bas = konsol.indexOf("$('giris').addEventListener('submit'"), govde = konsol.slice(bas, konsol.indexOf('let etkGidiyor', bas)).replace(/\/\/.*$/gm, '');
  assert.match(govde, /if \(ETK && m\.includes\('@'\)\)/, 'etiket yolu yalnız "@" içeren iletide');
  assert.match(govde, /if \(eb\.dosyalar\.length\)/, 'belge dosyası yalnız "dosyayı da gönder" açıkken alınır');
  assert.doesNotMatch(govde.replace(/if \(ETK && m\.includes\('@'\)\) \{[\s\S]*?\n  \}/, '').replace(/if \(eb\.dosyalar\.length\) \{[\s\S]*?\n  \}/, ''), /fetch\(/, 'düz ileti yolunda fetch yok');
  const g = etiket.slice(etiket.indexOf('async function gonder('), etiket.indexOf('return { gonder, bos, guncelle }'));
  assert.doesNotMatch(g.split('const karar')[0], /await/, 'gönderim kararından önce beklenen iş yok (ofis listesi beklenmez)');
  assert.match(g, /if \(!kisiler\.length\) return \{ islendi: false, etiketler: \[\], coz: true \};/, 'liste boşsa ileti hemen gider, etiketi panel çözer');
  assert.match(g, /if \(!String\(metin\)\.includes\('@'\)\) return \{ islendi: false, etiketler: \[\] \};/);
});

// REGRESYON (canlı senaryo sınaması, 2026-12-10): "Kütüphaneye kaydet" aynı ek için her tıklamada yeni belge açıyordu (servis tekil yüklemede içerik
// eşlemesi yapmaz); doğrudan "@" görevinde zaten aktarılmış ekte ve Kütüphane'DEN gelen "dosyayı da gönder" dosyasında da "kaydet" deniyordu.
test('sohbet eki → Kütüphane kimliği eşlemesi: bilinen ekte düğme "kaydet" değil "aç"', () => {
  const A1 = 'a_00000000000000a1', A2 = 'a_00000000000000b2';
  assert.deepEqual(K.ekKayitOku(null), {}); assert.deepEqual(K.ekKayitOku('bozuk{'), {}); assert.deepEqual(K.ekKayitOku('[1]'), {});
  assert.deepEqual(K.ekKayitOku(JSON.stringify({ 'gelen/a.pdf': A1, '../etc/passwd': A1, 'gelen/b.pdf': 'kimlik değil', 'gelen/c d.pdf': A2, 'gelen/e.pdf': 5 })), { 'gelen/a.pdf': A1 }, 'kalıp dışı yol / kimlik atılır');
  let h = K.ekKayitEkle({}, 'gelen/a.pdf', A1);
  h = K.ekKayitEkle(h, 'gelen/b.pdf', A2);
  assert.deepEqual(h, { 'gelen/a.pdf': A1, 'gelen/b.pdf': A2 });
  assert.deepEqual(Object.keys(K.ekKayitEkle(h, 'gelen/a.pdf', A2)), ['gelen/b.pdf', 'gelen/a.pdf'], 'yinelenen yol sona taşınır (güncel kimlikle)');
  assert.deepEqual(K.ekKayitEkle(h, '/etc/passwd', A1), h, 'geçersiz yol yazılmaz'); assert.deepEqual(K.ekKayitEkle(h, 'gelen/x.pdf', 'x'), h, 'geçersiz kimlik yazılmaz');
  let cok = {}; for (let i = 0; i < K.EK_KAYIT_AZAMI + 25; i++) cok = K.ekKayitEkle(cok, 'gelen/d' + i + '.pdf', A1);
  assert.equal(Object.keys(cok).length, K.EK_KAYIT_AZAMI, 'en çok EK_KAYIT_AZAMI kayıt');
  assert.equal(Object.keys(cok)[0], 'gelen/d25.pdf', 'en eskiler düşer');
  const ek = oku('ek-kutuphane.js'), et = oku('etiket.js'), ko = oku('konsol.js');
  assert.match(ek, /let id = ekKayit\[yol\] \|\| '';\s*\n\s*if \(id\) \{ dugme\.dataset\.durum = 'tamam';[^\n]*'Kütüphanede · aç'/, 'bilinen ek: düğme doğrudan "aç"');
  assert.match(ek, /id = s\.id; kayitYaz\(yol, id\);/, 'kaydedilen ek eşlemeye yazılır (sayfa yenilense de yeniden "kaydet" denmez)');
  assert.match(ek, /f\.artefakt = id;/, '"dosyayı da gönder" dosyası geldiği belgeyi taşır');
  assert.match(ko, /if \(EKB && e\.dosya && e\.dosya\.artefakt\) EKB\.kayitYaz\(e\.yol, e\.dosya\.artefakt\);/, 'yüklenince yol → kimlik yazılır');
  assert.match(et, /o\.ekKayit && j\.ek_yollar[^\n]*o\.ekKayit\(y, id\);[^\n]*\n\s*if \(ekler\.length\) \{ if \(o\.ekGoster\)/, 'doğrudan görevde eşleme balon çizilmeden ÖNCE yazılır');
  assert.match(ko, /ekKayit: \(yol, id\) => \{ if \(EKB\) EKB\.kayitYaz\(yol, id\); \}/);
});

// REGRESYON (canlı senaryo sınaması, 2026-12-10): balondaki artefakt kartında video ve koleksiyon "DOSYA" etiketiyle görünüyordu.
test('sohbet kartı: video ve koleksiyon kendi tür adıyla etiketlenir', async () => {
  const M = await import('../pi/panel/static/md.js');
  assert.deepEqual(['video-mp4', 'video', 'koleksiyon', 'belge-pdf', 'diger'].map((t) => M.ARTEFAKT_TUR[t] && M.ARTEFAKT_TUR[t].ad), ['Video', 'Video', 'Koleksiyon', 'PDF', 'Dosya']);
  for (const t of Object.values(M.ARTEFAKT_TUR)) assert.ok(t.ad && t.renk && t.simge, 'her türün adı, rengi ve simgesi var');
});
