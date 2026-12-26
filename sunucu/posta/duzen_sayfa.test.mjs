// duzen_sayfa.test.mjs — konsol yerleşiminin saf bölümü (static/duzen.js DUZEN-SAF): sayfa kipi, sohbet genişliğinin sınırları,
// kıstırma, saklanan oranın çözülmesi / yazılması, ayırıcının klavye adımları, ray sayaçları. Geniş ekranda varsayılan düzenin
// sohbete iç genişliğin yüzde 38'ini verdiği de burada sınanır.
// Çalıştırma: node --test sunucu/posta/duzen_sayfa.test.mjs
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const KAYNAK = readFileSync(new URL("../pi/panel/static/duzen.js", import.meta.url), "utf8");
const D = await import("../pi/panel/static/duzen.js");
// index.html: kabuk yan boşluğu clamp(12px, 1.6vw, 24px), sütun aralığı 12 px
const ic = (genislik) => genislik - 2 * Math.min(24, Math.max(12, 0.016 * genislik));

test("kip: telefon / orta / geniş eşikleri index.html ortam sorgularıyla aynı", () => {
  assert.deepEqual([320, 390, 760].map(D.kip), ["telefon", "telefon", "telefon"]);
  assert.deepEqual([761, 1024, 1180].map(D.kip), ["orta", "orta", "orta"]);
  assert.deepEqual([1181, 1440, 1920, 3840].map(D.kip), ["genis", "genis", "genis", "genis"]);
  assert.equal(D.kip(undefined), "telefon");
  const html = readFileSync(new URL("../pi/panel/static/index.html", import.meta.url), "utf8");
  assert.match(html, /@media \(max-width:1180px\)/); assert.match(html, /@media \(max-width:760px\)/);
});

test("sınırlar: en az sohbet, çekirdeğe kalan en az yer, varsayılan oran", () => {
  const s = D.sinirlar(1394, 12);
  assert.deepEqual(s, { enAz: 360, enCok: 1394 - 12 - 200, varsayilan: Math.round(1394 * 0.38) });
  assert.deepEqual(D.sinirlar(1000, 12), { enAz: 360, enCok: 788, varsayilan: 380 });
  assert.deepEqual(D.sinirlar(500, 12), { enAz: 360, enCok: 360, varsayilan: 360 });
  assert.deepEqual(D.sinirlar(300, 12), { enAz: 300, enCok: 300, varsayilan: 300 });
  assert.deepEqual(D.sinirlar(NaN, "x"), { enAz: 0, enCok: 0, varsayilan: 0 });
});

test("iki sütunda sohbet yüzde 38, en az 360 piksel; sahneye en az 200 piksel kalır", () => {
  for (const g of [761, 1024, 1180, 1440, 1600, 1920, 2560]) {
    const s = D.sinirlar(ic(g), 12), px = D.genislik(null, s, ic(g));
    assert.equal(px, Math.max(360, Math.round(ic(g) * 0.38)));
    assert.ok(ic(g) - 12 - px >= D.ORTA_EN_AZ);
  }
});

test("kıstırma ve saklanan oran", () => {
  const s = { enAz: 360, enCok: 900, varsayilan: 800 };
  assert.deepEqual([100, 360, 512.6, 900, 5000].map((v) => D.kistir(v, s)), [360, 360, 513, 900, 900]);
  for (const kotu of [NaN, undefined, "abc", Infinity]) assert.equal(D.kistir(kotu, s), 800, String(kotu));
  assert.equal(D.oranCoz("0.62"), 0.62); assert.equal(D.oranCoz("0,5"), 0.5);
  for (const kotu of [null, "", "abc", "0", "0.1", "1", "1.5", "-0.4", "NaN"]) assert.equal(D.oranCoz(kotu), null, String(kotu));
  assert.equal(D.oranYaz(700, 1400), "0.5");
  assert.equal(D.oranYaz(864.3, 1394), "0.62");
  assert.equal(D.oranYaz(5000, 1000), "0.95", "saklanan oran sınırlı");
  assert.equal(D.oranYaz(10, 1000), "0.2");
  for (const [px, i] of [[0, 1000], [100, 0], ["x", 1000]]) assert.equal(D.oranYaz(px, i), "", `${px}/${i}`);
  // gidiş dönüş: sürüklenen genişlik saklanır, sonraki açılışta aynı ekranda aynı genişlik gelir; başka ekranda sınırlara oturur
  const buyuk = D.sinirlar(1872, 12), kucuk = D.sinirlar(1000, 12);
  const oran = D.oranCoz(D.oranYaz(1550, 1872));
  assert.ok(Math.abs(D.genislik(oran, buyuk, 1872) - 1550) <= 1);
  assert.equal(D.genislik(oran, kucuk, 1000), kucuk.enCok, "dar ekranda üst sınıra kıstırılır (çekirdek kaybolmaz)");
  assert.equal(D.genislik(null, kucuk, 1000), kucuk.varsayilan, "kayıt yoksa varsayılan");
  assert.equal(D.genislik(D.oranCoz("0.2"), kucuk, 1000), 360, "çok küçük oran alt sınıra kıstırılır");
});

test("ayırıcıda klavye: sol ok genişletir, sağ ok daraltır, baş/son uçlar, Enter varsayılan", () => {
  const s = { enAz: 360, enCok: 900, varsayilan: 800 };
  assert.equal(D.tusla("ArrowLeft", false, 500, s), 500 + D.ADIM);
  assert.equal(D.tusla("ArrowRight", false, 500, s), 500 - D.ADIM);
  assert.equal(D.tusla("ArrowLeft", true, 500, s), 500 + D.BUYUK_ADIM);
  assert.equal(D.tusla("ArrowLeft", true, 890, s), 900, "üst sınırı aşmaz");
  assert.equal(D.tusla("ArrowRight", true, 380, s), 360, "alt sınırın altına inmez");
  assert.equal(D.tusla("Home", false, 500, s), 900); assert.equal(D.tusla("End", false, 500, s), 360);
  assert.equal(D.tusla("Enter", false, 500, s), 800); assert.equal(D.tusla(" ", false, 500, s), 800);
  for (const t of ["ArrowUp", "ArrowDown", "Tab", "a", "Escape"]) assert.equal(D.tusla(t, false, 500, s), null, t);
});

test("ölçü şeridi yalnız kaydedilmiş dar tercih ile daralır", () => {
  assert.deepEqual(["genis", "orta", "telefon"].map((k) => D.solDarMi("dar", k)), [true, true, true]);
  assert.deepEqual(["genis", "orta", "telefon"].map((k) => D.solDarMi("acik", k)), [false, false, false]);
  for (const kayit of [null, "", undefined, "bozuk"]) assert.deepEqual(["genis", "orta", "telefon"].map((k) => D.solDarMi(kayit, k)), [false, false, false], String(kayit));
});

test("ray sayaçları: işlemci, bellek, disk, sıcaklık, altyapı", () => {
  const d = { cpu: 23.4, bellek: { toplam: 8000, bos: 2000 }, sicaklik: 79.6, disk: { toplam: 200, bos: 10 } };
  const r = D.rayOgeleri(d, 1);
  assert.deepEqual(r.map((x) => [x.ad, x.deger, x.duzey]), [["cpu", "23%", ""], ["bellek", "5,9 GB", "uyari"], ["disk", "95%", "kotu"], ["sicaklik", "80°C", "kotu"], ["altyapi", "1 uyarı", "uyari"]]);
  assert.match(r[1].ipucu, /yüzde 75/);
  assert.match(r[2].ipucu, /Disk yüzde 95/);
  assert.equal(D.rayOgeleri({disk: {toplam: 100, bos: null}}, 0)[2].ornek, null);
  assert.equal(D.rayOgeleri({disk: {toplam: 100, bos: 0}}, 0)[2].ornek, 100);
  const bos = D.rayOgeleri(null, 0);
  assert.deepEqual(bos.map((x) => x.deger), ["–", "–", "–", "–", "–"]);
  assert.deepEqual(bos.map((x) => x.duzey), ["", "", "", "", ""]);
  assert.equal(D.rayOgeleri({ cpu: 95 }, 0)[0].duzey, "kotu");
  assert.ok(r.every((x) => x.etiket && x.ipucu));
  assert.equal(D.rayOgeleri({bellek: {toplam: 1000, bos: 104}}, 0)[1].saglik, "");
  assert.ok(D.rayOgeleri({bellek: {toplam: 1000, bos: 100}}, 0)[1].saglik);
  const sicak = D.rayOgeleri({ ...d, guc: "0x1", bellek: { toplam: 100, bos: 8 } }, 1);
  assert.deepEqual(sicak.filter(x => x.saglik).map(x => x.ad), ["bellek", "sicaklik", "altyapi"]);
  assert.ok(!bos.some(x => x.saglik));
});

test("kıvılcım ilk örnekte tüm eni kaplar, yeni örnekte iki ucu bağlar", () => {
  assert.equal(D.kivilcimNoktalari([]), "0,20 75,20");
  assert.equal(D.kivilcimNoktalari([18]), "0,20 75,20");
  assert.equal(D.kivilcimNoktalari([18, 23, 18]), "0,20 38,2 75,20");
});

test("saf bölüm tarayıcıya dokunmaz; durum yalnız bu tarayıcıda saklanır", () => {
  const i = KAYNAK.indexOf("// DUZEN-SAF-BAS"), j = KAYNAK.indexOf("// DUZEN-SAF-SON");
  assert.ok(i > 0 && j > i);
  assert.doesNotMatch(KAYNAK.slice(i, j), /\b(document|window|localStorage|fetch)\b/);
  for (const anahtar of ["maestro.duzen.konsol", "maestro.duzen.sol", "maestro.duzen.okuma"]) assert.ok(KAYNAK.includes(`'${anahtar}'`), anahtar);
  assert.match(KAYNAK, /addEventListener\('dblclick'/, "çift tık varsayılana döndürür");
  assert.match(KAYNAK, /setPointerCapture/);
  assert.match(KAYNAK, /dataset\.masa !== '1'\) kur\(\)/, "masa kipinde kurulmaz");
  assert.doesNotMatch(KAYNAK, /\bfetch\(|WebSocket/, "sunucuya istek atmaz");
  const html = readFileSync(new URL("../pi/panel/static/index.html", import.meta.url), "utf8");
  assert.match(html, /localStorage\.getItem\('maestro\.duzen\.sol'\)/, "daraltılmış sütun boyamadan önce uygulanır");
  assert.match(html, /if\(s==='dar'\)/, "baştaki betik solDarMi ile aynı kuralı uygular");
  assert.match(html, /localStorage\.getItem\('maestro\.duzen\.okuma'\)==='0'/);
});

// Telefon yerleşimi (2026-12-16): telefonda sohbet akışı neredeyse görünmüyordu (sayfa kayıyor, sahne, kipler, bant ve
// ölçü şeridi ekranın çoğunu alıyordu). Kural kaynağı: index.html ve ayarlar.css'in telefon bloğu.
test("telefon: sohbet önceliği, akış 390×844 ekranda yüksekliğin en az yarısı", () => {
  const html = readFileSync(new URL("../pi/panel/static/index.html", import.meta.url), "utf8");
  const css = readFileSync(new URL("../pi/panel/static/ayarlar.css", import.meta.url), "utf8");
  const blok = (metin) => { const i = metin.indexOf("@media (max-width:760px){"); return metin.slice(i, metin.indexOf("\n}", i)); };   // ilk telefon bloğu: kabuk
  const tel = blok(html), telCss = blok(css);
  assert.match(tel, /\.kabuk\{height:var\(--gorunur-yuk,100dvh\);margin-top:var\(--gorunur-ust,0px\);min-height:0;display:flex;flex-direction:column;overflow:hidden;/, "sayfa kaymaz, kabuk görünür alan (yoksa ekran) yüksekliğinde esnek kolon");
  assert.match(tel, /\.konsol\{flex:1 1 0;min-height:0;/, "sohbet kalan yüksekliğin tamamını alır");
  assert.match(tel, /\.kabuk>\.orta\{flex:none\}/);
  assert.match(html, /\n\.akis\{flex:1 1 0;min-height:0;overflow-y:auto;/, "akış kendi içinde kayar");
  assert.doesNotMatch(tel + KAYNAK, /--sohbet-ustu|html,body\{height:auto\}/, "eski kayan sayfa düzeni kalktı");
  assert.match(telCss, /\n\s*#bant\{display:none\}/, "bant telefonda yer kaplamaz");
  assert.match(KAYNAK, /mobil\.prepend\(solRay\)/, "ölçü şeridi telefonda Sistem çekmecesine taşınır");
  assert.match(KAYNAK, /orta\.append\(solRay\)/, "geniş ekranda yerine döner");
  assert.match(telCss, /body:has\(#yazi:focus\) #gezinme/, "klavye açıkken alt gezinme gizlenir");
  // Yükseklik bütçesi (CSS px). Kaynaktan okunanlar: sahne şeridinin tavanı, yazma kutusu, alt gezinme. Ölçülenler (önizleme, 390 px):
  // başlık tek satır 62, sohbet başlığı 44, alt satır (sayaç) 24, kabuk üst boşluğu 10, iki kabuk aralığı 8 + orta aralığı 4.
  const serit = Number(telCss.match(/\.sahne-cerceve\{display:grid;[^}]*max-height:min\(30dvh,(\d+)px\)/)[1]);
  assert.ok(serit <= 0.3 * 844, "sahne şeridi ekranın %30'unu geçmez");
  const kutu = Number(tel.match(/\.giris textarea\{height:(\d+)px/)[1]) + 2 * 4 + 2 + 4;   // yazı alanı + iç boşluk + kenar + üst pay
  const gezinme = Number(html.match(/--gezinme-yuk:(\d+)px/)[1]);
  const akis = 844 - (62 + serit + 4 + 2 * 8 + 10 + 44 + kutu + 24 + gezinme);
  assert.ok(akis >= 0.5 * 844, "akış " + akis + " px");
});

// Chromium ölçümü: 390×844'te akış 464 px (kabuk yükü 844 − 464 = 380 px), 360×740'ta 360 px (hedef ≥ 370).
// Sahne şeridi içeriğe göre ~96 px, tavanın (128) altında; kısa telefonda kazanç kabuk aralıklarından ve üst boşluklardan gelir.
// 2026-12-17: sahnenin üst denetimleri (dinleme yeri, odak, ses çipi) üçüncü satıra indi; şerit ~120 px,
// tavan 144. Önizlemede 360×740'ta akış ~385 px ölçüldü (görüntüden).
test("kısa telefon: 360×740'ta akış en az 370 px", () => {
  const html = readFileSync(new URL("../pi/panel/static/index.html", import.meta.url), "utf8");
  const kisa = html.match(/\n@media \(max-width:760px\) and \(max-height:(\d+)px\)\{(.*)\}\n/);
  assert.ok(kisa && Number(kisa[1]) >= 740, "kısa telefon bloğu 740 px yüksekliği kapsar");
  const k = kisa[2];
  assert.match(k, /\.kabuk\{gap:var\(--a-1\);/); assert.match(k, /padding-top:max\(6px,/); assert.match(k, /header\{padding-bottom:var\(--a-1\)\}/);
  const kazanc = 2 * (8 - 4) + (10 - 6) + (12 - 4);   // iki kabuk aralığı (başlık|orta|sohbet), kabuk üst boşluğu, başlık alt boşluğu
  assert.ok(740 - (380 - kazanc) >= 370, "akış " + (740 - (380 - kazanc)) + " px");
  assert.doesNotMatch(k, /#[0-9a-f]{3,8}\b|rgba?\(/i, "sabit renk yok");
});

// 2026-12-17 (390 px ve 1280 px görüntüleri): kip simgesi "Oto onay" yazısına biniyor, ses çipi kesiliyor,
// sohbet başlığı yatay kayıyor; kırmızı temada 1280 px'te üst çubuk taşıyıp profil düğmesini kesiyordu.
test("telefon sahnesi ve sohbet başlığı taşmaz; kırmızı temada geniş üst çubuk sığar", () => {
  const css = readFileSync(new URL("../pi/panel/static/ayarlar.css", import.meta.url), "utf8");
  assert.match(css, /grid-template-areas:"holo durum rozet" "holo kip kip" "ust ust ust"/, "üst denetimler kendi satırında, tam genişlikte");
  assert.match(css, /\.sahne-ust\{grid-area:ust;[^}]*min-width:0;overflow-x:auto/);
  assert.match(css, /\.durum-baslik>\.kabuk-simge\{flex:none;/, "kip simgesi büzülüp yazının üstüne taşmaz");
  const kirmizi = css.match(/@media \(min-width:1181px\) and \(max-width:1360px\)\{([^]*?)\n\}/);
  assert.ok(kirmizi, "1181-1360 px kırmızı tema bloğu");
  assert.match(kirmizi[1], /:root\[data-tema=kirmizi\] header #durumYazi,:root\[data-tema=kirmizi\] header \.otoAnahtar \.uzun\{display:none\}/);
  assert.match(kirmizi[1], /:root\[data-tema=kirmizi\] header \.otoAnahtar \.kisa\{display:inline\}/);
});

// Chromium ölçümü (2026-12-17): (1) API rozeti + "yeni sürüm" + "konuşma modu" birlikteyken sohbet başlığı 320/360/390 px'te
// 78/38/8 px yatay taşıyordu; (2) oto onay açık, televizyon hem ses hem dinleme ucuyken çip satırı 390 px'te 198 px taşıyordu.
// Satır modeli: daralmayan öğelerin toplamı (sabit genişlikler) satırın iç genişliğine sığmalı; daralan öğeler (min-width:0) 0 sayılır.
// Ölçüler önizlemeden (2026-12-17): kabuk yatay iç boşluğu 2×12, "Sohbet" yazısı ~52 px (pay ile 60), düğme telefonda var(--dokunma) = 44,
// başlık aralığı var(--a-1) = 4; sahne çerçevesi kenarı 2×1, üst satırın yatay iç boşluğu 2×4.
test("telefon: sohbet başlığı ve televizyon çipi 320, 360, 390 px'te yatay taşmaz", () => {
  const html = readFileSync(new URL("../pi/panel/static/index.html", import.meta.url), "utf8");
  const css = readFileSync(new URL("../pi/panel/static/ayarlar.css", import.meta.url), "utf8");
  const js = readFileSync(new URL("../pi/panel/static/konsol.js", import.meta.url), "utf8");
  const tel = css.slice(css.indexOf("@media (max-width:760px){"));
  const dokunma = Number(html.match(/\n:root\{--alt-yuk:50px;--dokunma:(\d+)px\}/)[1]), a1 = Number(html.match(/--a-1:(\d+)px/)[1]);
  assert.ok(dokunma >= 44, "telefonda dokunma hedefi en az 44 px");
  // (1) başlık: durum ve rozet kalan yeri alır, üçü de üç noktayla kısalır; rozet ve sürüm uyarısı görünürken ikinci satıra iner.
  assert.match(tel, /#konsol \.sohbet-bas\{flex-wrap:wrap;/, "başlık sarabilir");
  assert.match(tel, /#konsol \.sohbet-bas>:is\(#konsolDurum,#yedekRozet,#surumYeni\)\{min-width:0;overflow:hidden;white-space:nowrap;text-overflow:ellipsis\}/);
  assert.match(tel, /#konsol \.sohbet-bas>:is\(#konsolDurum,#yedekRozet\)\{flex:1 1 0\}/, "durum ve rozet satır kırmaz, kalan yeri alır");
  assert.match(tel, /#konsol \.sohbet-bas>#surumYeni\{flex-shrink:1\}/);
  assert.match(tel, /#konsol \.sohbet-bas:has\(>#yedekRozet:not\(\[hidden\]\),>#surumYeni:not\(\[hidden\]\)\)::after\{content:"";order:1;flex-basis:100%\}/, "rozetler ikinci satırda");
  assert.match(tel, /#konsol \.sohbet-bas>:is\(#yedekRozet,#surumYeni\)\{order:2\}/);
  const bas = html.match(/<h2 class="sohbet-bas">([^]*?)<\/h2>/)[1];
  const daralan = new Set(["konsolDurum", "yedekRozet", "surumYeni"]);
  const sabit = [...bas.matchAll(/<button[^>]*\bid="(\w+)"/g)].map((m) => m[1]).filter((id) => !daralan.has(id));
  assert.deepEqual(sabit, ["okumaDugme", "genisAc", "gecmisAc", "yeniSohbet"], "başlıkta daralmayan öğeler yalnız dört düğme");
  assert.match(css, /#odakAc,#konsol \.sohbet-bas \.kisayol\{[^}]*min-width:40px;min-height:40px/);
  assert.match(css, /#konsol \.okuma-dugme\{height:var\(--dokunma\);width:var\(--dokunma\);/);
  const satir1 = 60 + sabit.length * dokunma + (1 + sabit.length) * a1;   // "Sohbet" + düğmeler + aralıklar (durum 0'a kadar daralır)
  // (2) çip satırı tek satır kalır; uzun çip daralıp kendi içinde sarar; ses de televizyondaysa ayrı dinleme çipi kalkar.
  assert.match(tel, /\.sahne-ust\{grid-area:ust;[^}]*flex-wrap:nowrap;min-width:0;overflow-x:auto/);
  assert.match(tel, /\.sahne-ust>:is\(\.sesUcu,\.kapiGos\)\{flex-shrink:1;min-width:0;white-space:normal\}/, "uzun çip daralır ve sarar");
  assert.match(js, /case 'masa_ses_ucu':\s*[^\n]*sesUcuGoster\(\);\n\s*ucGoster\(\);/, "ses ucu değişince dinleme çipi yeniden değerlendirilir");
  assert.match(js, /const birlikte = UC\.tur === 'televizyon' && tvSes;/);
  const satir2 = dokunma;   // daralmayan tek öğe: odak düğmesi (#mikCanli mikrofon açıkken ~60 px; o da sığar)
  for (const en of [320, 360, 390]) {
    const ic = en - 2 * 12;
    assert.ok(satir1 <= ic, `${en} px: sohbet başlığı ${satir1} > ${ic}`);
    assert.ok(satir2 + 60 + a1 <= ic - 2 - 2 * a1, `${en} px: çip satırı`);
  }
});

test("klavye: kabuk görünür alana oturur, telefon dışında ve yakınlaştırmada değişken yazılmaz", () => {
  assert.deepEqual(D.gorunurOlcu(390, { height: 563.6, offsetTop: 0, scale: 1 }), { yuk: "564px", ust: "0px" }, "844 − 280 klavye");
  assert.deepEqual(D.gorunurOlcu(360, { height: 460, offsetTop: 41.4, scale: 1 }), { yuk: "460px", ust: "41px" }, "iOS kaydırması hesaba katılır");
  assert.deepEqual(D.gorunurOlcu(360, { height: 460, offsetTop: -3 }), { yuk: "460px", ust: "0px" });
  for (const g of [761, 1024, 1440]) assert.equal(D.gorunurOlcu(g, { height: 500, offsetTop: 0, scale: 1 }), null, "masaüstünde yazılmaz " + g);
  assert.equal(D.gorunurOlcu(390, null), null, "visualViewport yok: 100dvh");
  assert.equal(D.gorunurOlcu(390, { height: 300, offsetTop: 0, scale: 2 }), null, "yakınlaştırmada kabuk küçülmez");
  for (const kotu of [0, NaN, undefined, "x"]) assert.equal(D.gorunurOlcu(390, { height: kotu }), null, String(kotu));
  assert.match(KAYNAK, /vv\.addEventListener\('resize', gorunurSikistir\); vv\.addEventListener\('scroll', gorunurSikistir\)/);
  assert.match(KAYNAK, /requestAnimationFrame\(gorunurYaz\)/, "olaylar kare başına bir kez işlenir");
  assert.match(KAYNAK, /removeProperty\('--gorunur-yuk'\)/, "telefondan çıkınca değişken kalkar");
  const css = readFileSync(new URL("../pi/panel/static/ayarlar.css", import.meta.url), "utf8");
  assert.match(css, /\n\s*html\[data-gorunum\] \.kabuk\{height:var\(--gorunur-yuk,100dvh\)\}/, "geniş görünümde de yazma kutusu klavyenin üstünde");
});

// Yazı alanı dış kutunun içinde ayrı bir kutu gibi duruyordu (kendi odak çerçevesi; kırmızı temada doygun kırmızı).
test("yazma kutusu tek parça: kenarsız saydam yazı alanı, odak halkası yalnız dış kutuda", () => {
  const html = readFileSync(new URL("../pi/panel/static/index.html", import.meta.url), "utf8");
  const css = readFileSync(new URL("../pi/panel/static/ayarlar.css", import.meta.url), "utf8");
  assert.match(html, /\n\.giris textarea\{[^}]*background:transparent;border:0;/);
  assert.match(html, /\n\.giris textarea:focus-visible\{outline:none\}/, "yazı alanının kendi çerçevesi yok");
  const odak = html.match(/\n\.giris:focus-within\{([^}]*)\}/)[1];
  assert.match(odak, /outline:1px solid var\(--vurgu-zayif\)/, "klavye odağı dış kutuda görünür (zorlanmış renklerde de)");
  assert.doesNotMatch(odak, /var\(--vurgu\)[;)]|box-shadow/, "doygun vurgu ya da kalın hale yok");
  assert.match(css, /\n#giris textarea\{grid-row:1;grid-column:1\/-1;width:100%\}/, "yazı alanı kutunun tam genişliği");
  assert.match(css, /\n#konsol \.giris\{[^}]*margin-inline:var\(--a-1\)\}/, "kutu kenarları akışın metin sütunuyla hizalı");
  assert.match(html, /\n\.akis\{[^}]*padding:var\(--a-2\) var\(--a-1\);/);
});

// REGRESYON (canlı senaryo sınaması, 2026-12-10): ayırıcı ilk kez sürüklenip bırakıldıktan sonra aria-valuetext "Sohbet 664 piksel (varsayılan)" kalıyordu
// (oran bırakınca kaydediliyor ama metin yeniden yazılmıyordu).
test('ayırıcı: sürüklenince ve bırakılınca erişilebilir metinde "(varsayılan)" kalmaz', async () => {
  const { readFileSync } = await import('node:fs');
  const k = readFileSync(new URL('../pi/panel/static/duzen.js', import.meta.url), 'utf8');
  assert.match(k, /\(D\.oran == null && !D\.surukle \? ' \(varsayılan\)' : ''\)/);
  assert.match(k, /ayarla\(D\.px, true\);\s*\n\s*boya\(D\.px\);/, 'bırakınca metin kaydedilen oranla yeniden yazılır');
});

// Ölçü (önizleme, 2026-12-22): 320-1920 px arasında 21 genişlik, çekmece açık ve kapalı, iki tema: üst çubuk tek satır, taşma 0.
test("üst çubuk: dar dizüstünde ve Sistem çekmecesi açıkken kısalır, tablette simgeler gizlenir", () => {
  const css = readFileSync(new URL("../pi/panel/static/ayarlar.css", import.meta.url), "utf8");
  const sorgu = (bas) => { const i = css.indexOf(bas); assert.ok(i >= 0, bas); return css.slice(i, css.indexOf("\n}", i)); };
  assert.match(sorgu("@media (min-width:1181px) and (max-width:1260px){"), /header #durumYazi,header \.otoAnahtar \.uzun\{display:none\}/);
  assert.match(sorgu("@media (min-width:1181px) and (max-width:1720px){"), /html\[data-cekmece\] header #durumYazi/);
  assert.match(sorgu("@media (min-width:1181px) and (max-width:1560px){"), /html\[data-cekmece\] header \.marka \.urun\{display:none\}/);
  assert.match(sorgu("@media (min-width:761px) and (max-width:980px){"), /header #gezinme \.kisayol>svg,#sahneKip \[data-kip\]>svg\{display:none\}/);
});
