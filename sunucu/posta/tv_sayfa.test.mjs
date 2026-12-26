// tv_sayfa.test.mjs — TV kipi sayfası (static/tv.js, TV-SAF bölümü): WebSocket adresi ve beyanı, [[EKRAN]] metni,
// altyazı kırpması, salt okunur kart (onay ve posta), sonuç metni, bekleme. Sayfanın göndermemesi gerekenler de denetlenir
// (onay_yanit, kullanici, masa_merhaba, gorunur: televizyon yalnız gösterir).
// Çalıştırma: node --test sunucu/posta/tv_sayfa.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const TV = readFileSync(new URL("../pi/panel/static/tv.js", import.meta.url), "utf8");
const HTML = readFileSync(new URL("../pi/panel/static/tv.html", import.meta.url), "utf8");
const GRAFANA = readFileSync(new URL("../pi/panel/static/tv-grafana.js", import.meta.url), "utf8");   // TV ikinci aşama

function safBolum() {
  const bas = TV.indexOf("// TV-SAF-BAS"), son = TV.indexOf("// TV-SAF-SON");
  assert.ok(bas >= 0 && son > bas, "tv.js'te TV-SAF işaretleri bulunamadı");
  const kod = TV.slice(TV.indexOf("\n", bas) + 1, son);
  assert.doesNotMatch(kod, /\b(document|window|fetch|localStorage|WebSocket\()/, "saf bölüm tarayıcıya dokunmamalı");
  return new Function(`"use strict";\n${kod}\nreturn { tvWsAdresi, tvEkranMetni, tvSonParca, tvKart, tvSonucMetni, tvSure, tvKapanisMetni, tvBekleme, TV_BILET_HATA,
    tvOgeSuz, tvPanoBirlestir, tvPanoDuzeni, tvGrafikOlcek, tvKisaSayi, tvMetinBloklari, tvMedyaMi, TV_PANO_SURE, TV_PANO_EN_COK,
    tvYerlesimCoz, tvOynananlariAyikla, tvSahneAnahtari, tvSeritEtiketi, tvSurumSatiri, tvDuzenSec, tvKisalt,
    tvSatirSayisi, tvEnAzGenislik, tvTabloPlani, tvGenisMi, tvSayfaSuresi, TV_TABLO, TV_SAYFA_MS, tvSigdir, tvAltyaziBaslangiclari,
    tvDinlemeRozeti, tvMikrofonAcik, tvGirisYazi, tvDuzeyOrani };`)();
}
const S = safBolum();

test("WebSocket önekli kökte, yalnız gösterir beyanıyla ve ekrandaki sayfa olarak (2026-12-02: sayfa=1)", () => {
  assert.equal(S.tvWsAdresi("http://127.0.0.1:41234/abcDEF_-/"), "ws://127.0.0.1:41234/abcDEF_-/ws?tv=1&sayfa=1");
  assert.equal(S.tvWsAdresi("https://maestro.ornek.com/"), "wss://maestro.ornek.com/ws?tv=1&sayfa=1");
  assert.match("tv=1&sayfa=1", /^[A-Za-z0-9._~=&-]+$/, "sorgu tünel kuralına uyar (TunelKurallari.sorguGecerli)");
});

test("EKRAN etiketleri gösterilmez, yarım etiket kırpılır", () => {
  assert.equal(S.tvEkranMetni("[[EKRAN]]https://a.b/c[[/EKRAN]]"), "https://a.b/c");
  assert.equal(S.tvEkranMetni("satır\n\n\n\nsatır [[EK"), "satır\n\nsatır");
});

test("altyazı son parçası sözcük ortasından başlamaz", () => {
  const uzun = "bir ".repeat(200) + "son cümle burada.";
  const p = S.tvSonParca(uzun, 60);
  assert.ok(p.startsWith("…") && p.endsWith("son cümle burada."));
  assert.equal(S.tvSonParca("  kısa   metin "), "kısa metin");
});

test("altyazı kutuya sığan metinle cümle başından başlar; sayı ile birimi ayrılmaz (ikinci sınama K1/Y8)", () => {
  // t17'deki gerçek yanıt: kutu (3 satır) taşan üst satırları kesiyordu ve görünen ilk satır "GB, yani yaklaşık…" idi
  const t17 = "Pi'nin diski 58,4 GB, bunun 8,9 GB'ı dolu, yani yüzde 15,2. Bellek toplam 7,9 GB; şu an 1,6 GB kullanılıyor, yani yaklaşık yüzde 20,3. Kullanılabilir bellek 6,3 GB, takas alanı hiç kullanılmamış. İşlemci 58,2 derece, yavaşlama sınırının epey altında.";
  for (const n of [260, 200, 150, 120, 90, 60]) {
    const p = S.tvSigdir(t17, (x) => x.length <= n);
    assert.ok(p.length <= n || p === "…" + t17.slice(t17.lastIndexOf(" ") + 1), `${n}: sığmalı: ${p}`);
    assert.match(p, /^(?:…(?:Pi'nin|Bellek|Kullanılabilir|İşlemci|şu an|yani|takas|yavaşlama)|Pi'nin)/, `${n}: cümle ya da yan cümle başı: ${p}`);
    assert.doesNotMatch(p, /^…(?:GB|derece|virgül|\d)/, `${n}: birim ya da sayı ortası olmaz: ${p}`);
  }
  // t05: "…yüzden oraya…" (gösterim açıkken iki satır)
  const t05 = 'Altı rutinin hepsini tabloya koydum. Hiçbirinin zamanlaması yok, hepsi sözle başlıyor; o yüzden oraya "sözle" ve 90 saniyelik süre sınırını yazdım. Film modu ile toplantıya hazırla\'da birer adım da kapalı.';
  assert.equal(S.tvSigdir(t05, (x) => x.length <= 120), "…Film modu ile toplantıya hazırla'da birer adım da kapalı.");
  assert.equal(S.tvSigdir(t05, (x) => x.length <= 200), "…Hiçbirinin zamanlaması yok, hepsi sözle başlıyor; o yüzden oraya \"sözle\" ve 90 saniyelik süre sınırını yazdım. Film modu ile toplantıya hazırla'da birer adım da kapalı.");
  assert.equal(S.tvSigdir("Kısa yanıt.", () => true), "Kısa yanıt.", "sığıyorsa dokunulmaz");
  // noktalamasız uzun cümle: sözcük başı, ama sayı ile birimi ve sayı öbeği bölünmez
  const u = "kök bölümde elli sekiz virgül dört gigabaytın sekiz virgül dokuz gigabaytı dolu ve saat 03.41 yedeği her gece yüzde 16 daha fazla yer kaplıyor";
  const b = S.tvAltyaziBaslangiclari(u).sozcuk.map((i) => u.slice(i).split(" ")[0]);
  for (const yasak of ["virgül", "dört", "gigabaytın", "gigabaytı", "03.41", "16"]) assert.ok(!b.includes(yasak), yasak);
  const bas = new Set(S.tvAltyaziBaslangiclari(u).sozcuk);
  assert.ok(!bas.has(u.indexOf("sekiz virgül dört")), "elli | sekiz bölünmez");
  assert.ok(bas.has(u.indexOf("sekiz virgül dokuz")), "yeni sayı öbeğinin başı sınırdır");
  for (const izin of ["elli", "dolu", "saat", "yedeği", "yüzde", "daha"]) assert.ok(b.includes(izin), izin);
  const s2 = S.tvAltyaziBaslangiclari("Disk 8,9 GB dolu, yüzde 16; işlemci 58,2 derece.");
  assert.deepEqual(s2.yan.map((i) => "Disk 8,9 GB dolu, yüzde 16; işlemci 58,2 derece.".slice(i, i + 5)), ["yüzde", "işlem"], "rakam arası virgül yan cümle değil");
  const TV = readFileSync(new URL("../pi/panel/static/tv.js", import.meta.url), "utf8");
  assert.match(TV, /function altyaziSigdir\(\) \{[\s\S]{0,400}getBoundingClientRect\(\)\.height <= enCok \+ 1/, "taşma kutunun görünen yüksekliğiyle ölçülür (yukarı taşma scrollHeight'e girmez)");
  assert.match(TV, /if \(T\.altyazi\) altyaziSigdir\(\);/, "gösterim açılıp kapanınca yeniden sığdırılır");
});

test("altyazı cümle ya da yan cümle sınırında başlar, sayı bölünmez (2026-12-02 sınaması K1)", () => {
  const on = "Pi'nin diski yüzde on sekiz dolu, bellek iyi durumda. ";
  // gerçek vaka: "sekiz virgül dokuz gigabayt" kesimde bölünüyordu
  const m = on + "Disk elli dokuz gigabaytlık, şu an sekiz virgül dokuz gigabayt dolu ve yedekler tamam.";
  const p = S.tvSonParca(m, 70);
  assert.ok(!/^…dokuz gigabayt/.test(p), p);
  assert.ok(/^…(?:Disk|şu an|sekiz virgül dokuz)/.test(p), p);
  const c = "Birinci cümle uzun bir açıklama içeriyor ve devam ediyor. İkinci cümle kısa.";
  assert.equal(S.tvSonParca(c, 40), "…İkinci cümle kısa.", "kesimden sonraki ilk cümle başı");
  const y = "x".repeat(10) + " bir iki üç dört beş altı yedi, sekiz dokuz on bir iki üç dört beş altı yedi sekiz";
  assert.match(S.tvSonParca(y, 60), /^…sekiz dokuz on/, "yan cümle sınırı (virgül)");
  const r = "Toplam 1.234,5 lira ve fazlası burada yazıyor";
  assert.ok(!S.tvSonParca(r, 36).startsWith("…5 lira"), "rakam arasındaki virgül sınır değil");
  const n = "kelime ".repeat(30) + "sonuç yüz yirmi üç bin dört yüz elli altı adet";
  const q = S.tvSonParca(n, 30);
  assert.ok(q.startsWith("…yüz yirmi üç") || q.startsWith("…sonuç"), q);
});

test("kart: onay salt okunur, otomatik onaylanan gelmez, posta özeti", () => {
  const k = S.tvKart({ t: "onay", id: "r1", arac: "Bash", aciklama: "dosyaları listele", komut: "ls -la", kalan: 117.4, masa: { tur: "siradan" } });
  assert.deepEqual(k, { id: "r1", tur: "kart", ust: "Onay bekliyor", baslik: "Bash", aciklama: "dosyaları listele", komut: "ls -la", kalan: 117 });
  assert.equal(S.tvKart({ t: "onay", id: "r2", oto: true }), null);
  assert.equal(S.tvKart({ t: "onay", id: "r3", masa: { tur: "her_zaman" } }).ust, "Konsoldan onaylanır");
  const p = S.tvKart({ t: "masa_posta", id: "posta:t1", durum: "bekliyor", konu: "Teklif", kime: ["a@b.com", "c@d.com"], govde: "Merhaba" });
  assert.equal(p.tur, "posta");
  assert.equal(p.aciklama, "Alıcı: a@b.com, c@d.com");
  assert.equal(S.tvKart({ t: "masa_posta", id: "posta:t1", durum: "gonderildi" }), null);
  assert.equal(S.tvKart({ t: "onay" }), null);
});

test("sonuç ve kapanış metinleri", () => {
  assert.deepEqual(S.tvSonucMetni({ karar: "izin" }), { metin: "Onaylandı", ret: false });
  assert.deepEqual(S.tvSonucMetni({ karar: "ret" }), { metin: "Reddedildi", ret: true });
  assert.equal(S.tvSure(125), "2:05");
  assert.match(S.tvKapanisMetni(4011, "masa_izin_yok"), /masa\) iznini açın/);
  assert.match(S.tvKapanisMetni(1006, ""), /ulaşılamadı/);
  for (let i = 0; i < 20; i++) { const b = S.tvBekleme(i); assert.ok(b >= 800 && b <= 36000, String(b)); }
});

test("sayfa yalnız gösterir: onay, söz, karşılama ve görünürlük göndermez", () => {
  const gonderilen = [...TV.matchAll(/send\(JSON\.stringify\(\{\s*t:\s*'([a-z_]+)'/g)].map((m) => m[1]);
  assert.deepEqual([...new Set(gonderilen)], ["masa_tts"]);
  // TV ikinci aşama (2026-12-02): sayfa ayrıca yalnız iki dar ileti yollar (panelde tv_asama2.SAYFA_GELEN): kumandayla pencere
  // kapatma ve Grafana panosunun durumu. Başka her ileti panele panele() ile gitmez.
  const dar = [...TV.matchAll(/panele\(\{\s*t:\s*'([a-z_]+)'/g), ...GRAFANA.matchAll(/gonder\(\{\s*t:\s*'([a-z_]+)'/g)].map((m) => m[1]);
  assert.deepEqual([...new Set(dar)].sort(), ["tv_pano_durum", "tv_pencere_kapat"]);
  assert.equal((TV.match(/T\.ws\.send\(/g) || []).length, 2, "panele giden iki yol: masa_tts ve panele()");
  const kod = TV.replace(/\/\/[^\n]*/g, "");          // yorumlar sözleşmeyi anlatır; denetim kodda
  for (const yasak of ["onay_yanit", "masa_merhaba", "gorunur", "getUserMedia", "innerHTML", "t: 'kullanici'"]) {
    assert.ok(!kod.includes(yasak), yasak);
  }
  assert.ok(HTML.includes('<base href="../">') && HTML.includes('src="masa/tv.js"'));
  assert.doesNotMatch(HTML, /<script(?![^>]*\bsrc=)[^>]*>/, "satır içi betik olmamalı");
  assert.doesNotMatch(HTML, /<(button|input|textarea)\b/, "televizyon sayfasında onay düğmesi ya da yazı alanı olmamalı");
});

// ---------------------------------------------------------------------------------------------------- gösterim panosu (2026-12-02)
const TOK = "masa/tv/medya/" + "a".repeat(24);

test("gösterim öğesi süzülür: yalnız panelin belirteçli adresi, bilinmeyen tür kart olur", () => {
  assert.deepEqual(S.tvOgeSuz({ id: "g1", tur: "gorsel", baslik: "Logo", kaynak: TOK, mime: "image/png" }),
    { id: "g1", tur: "gorsel", baslik: "Logo", not: "", kaynak: TOK, mime: "image/png" });
  for (const kotu of ["https://ornek.com/a.png", "/gelen/a.png", "masa/tv/medya/../x", "masa/tv/medya/kisa", "javascript:alert(1)"]) {
    const o = S.tvOgeSuz({ id: "g2", tur: "video", kaynak: kotu });
    assert.equal(o.tur, "yok", kotu);
    assert.equal(o.asil, "video");
  }
  assert.equal(S.tvOgeSuz({ id: "h", tur: "html", html: "<script>" }).tur, "yok");
  assert.equal(S.tvOgeSuz({ id: "y", tur: "yok", asil: "video", neden: "YouTube videosu bu ekranda oynamıyor." }).neden, "YouTube videosu bu ekranda oynamıyor.");
  assert.equal(S.tvOgeSuz({ tur: "gorsel" }), null, "kimliksiz öğe yok sayılır");
  assert.equal(S.tvOgeSuz({ id: "gr", tur: "grafik", seriler: [] }).tur, "yok", "boş grafik kart olur");
  const t = S.tvOgeSuz({ id: "t", tur: "tablo", sutunlar: Array(12).fill("s"), satirlar: Array(50).fill(["1"]), toplam: 50 });
  assert.equal(t.sutunlar.length, 8);
  assert.equal(t.satirlar.length, 30);
  assert.equal(t.toplam, 50);
});

test("pano: birleştirme (aynı kimlik yerinde, en çok 4), düzen (medya sırayla, durağanlar 2x2 ızgara)", () => {
  const o = (id, tur) => ({ id, tur });
  assert.deepEqual(S.tvPanoBirlestir([o("a", "gorsel"), o("b", "tablo")], [o("b", "grafik"), o("c", "metin")]).map((x) => x.id + x.tur),
    ["agorsel", "bgrafik", "cmetin"]);
  assert.deepEqual(S.tvPanoBirlestir([o("1"), o("2"), o("3"), o("4")], [o("5")], 4).map((x) => x.id), ["2", "3", "4", "5"]);
  assert.equal(S.tvPanoBirlestir(Array.from({ length: 12 }, (_, i) => o(String(i))), [o("y")]).length, 12, "sınır panelinkiyle aynı (12)");
  const d = S.tvPanoDuzeni([o("g", "gorsel"), o("t", "tablo"), o("v", "video"), o("s", "ses"), o("gr", "grafik")]);
  assert.deepEqual(d.map((x) => [x.tur, x.ogeler.map((y) => y.id)]), [["izgara", ["g", "t"]], ["medya", ["v"]], ["medya", ["s"]], ["izgara", ["gr"]]]);
  assert.deepEqual(S.tvPanoDuzeni([]), []);
  assert.deepEqual(S.tvPanoDuzeni([o("a", "grafik"), o("b", "tablo"), o("c", "metin")]).map((x) => x.ogeler.length), [2, 1],
    "10 ayakta yan yana en çok iki durağan öğe; fazlası sırayla");
  assert.equal(S.TV_PANO_SURE.durgun, undefined, "2026-12-02 gece: durağan pano sayfada kendiliğinden kapanmaz (kapanış panelden)");
});

test("pano kümesi (2026-12-02 gece): panelin yerleşimi çözülür, medya ayrı sahnede, eksik öğe kaybolmaz, oynamış video dönmez", () => {
  const o = (id, tur, ek = {}) => ({ id, tur, baslik: id.toUpperCase(), ...ek });
  const ogeler = [o("t", "tablo"), o("m", "metin"), o("g", "grafik")];
  const y = { ad: "sirali", sahneler: [{ duzen: "tek", ogeler: ["t"], tek_basina: true }, { duzen: "yan_yana", ogeler: ["m", "g"], tek_basina: false }] };
  const s = S.tvYerlesimCoz(ogeler, y);
  assert.deepEqual(s.map((x) => [x.tur, x.duzen, x.ogeler.map((z) => z.id), x.tekBasina]), [["izgara", "tek", ["t"], true], ["izgara", "yan_yana", ["m", "g"], false]]);
  // panelin düzeni öğe sayısıyla tutmuyorsa sayıdan seçilir; bilinmeyen kimlik atlanır; yerleşimde olmayan öğe sona eklenir
  const s2 = S.tvYerlesimCoz([...ogeler, o("x", "gorsel")], { sahneler: [{ duzen: "izgara_2x2", ogeler: ["t", "m", "yok"] }] });
  assert.deepEqual(s2.map((x) => [x.duzen, x.ogeler.map((z) => z.id)]), [["yan_yana", ["t", "m"]], ["yan_yana", ["g", "x"]]]);
  assert.deepEqual(S.tvYerlesimCoz(ogeler, null).flatMap((x) => x.ogeler.map((z) => z.id)).sort(), ["g", "m", "t"], "yerleşim yoksa yedek düzen");
  // medya panelin sahnesinde başka öğeyle gelse de kendi sahnesinde (bir kez oynar)
  const v = o("v", "video", { kaynak: "masa/tv/medya/" + "b".repeat(24) });
  const s3 = S.tvYerlesimCoz([v, o("m", "metin")], { sahneler: [{ duzen: "yan_yana", ogeler: ["v", "m"] }] });
  assert.deepEqual(s3.map((x) => [x.tur, x.duzen, x.ogeler[0].id]), [["izgara", "tek", "m"], ["medya", "tek", "v"]]);
  assert.deepEqual(S.tvOynananlariAyikla(s3, new Map([["v", v.kaynak]])).map((x) => x.tur), ["izgara"]);
  assert.equal(S.tvOynananlariAyikla(s3, new Map([["v", "masa/tv/medya/başka"]])).length, 2, "aynı kimlik yeni dosyayla yeniden oynar");
  assert.deepEqual([1, 2, 3, 4, 5].map(S.tvDuzenSec), ["tek", "yan_yana", "ana_iki", "izgara_2x2", "izgara_2x2"]);
  assert.equal(S.TV_PANO_EN_COK, 12, "panelin GOSTERIM_EN_COK'uyla aynı");
  assert.notEqual(S.tvSahneAnahtari(s[0]), S.tvSahneAnahtari({ ...s[0], ogeler: [{ ...s[0].ogeler[0], baslik: "yeni" }] }), "içerik değişince yeniden çizilir");
});

test("alt şerit: '1/3 · Tablo: …', öbür pencerelerin başlıkları, görünenler vurgulu; sürüm satırı", () => {
  const o = (id, tur, baslik) => ({ id, tur, baslik });
  const l = [o("t", "tablo", "Haftalık beslenme programı"), o("m", "metin", "Alışveriş"), o("g", "grafik", "")];
  const e = S.tvSeritEtiketi(l, { duzen: "tek", ogeler: [l[0]] });
  assert.equal(e.sol, "1/3 · Tablo: Haftalık beslenme programı");
  assert.deepEqual(e.cipler.map((c) => [c.tur, c.metin, c.acik]), [["Tablo", "Haftalık beslenme programı", true], ["Not", "Alışveriş", false], ["Grafik", "Grafik", false]]);
  assert.equal(S.tvSeritEtiketi(l, { duzen: "yan_yana", ogeler: [l[1], l[2]] }).sol, "2–3/3 · yan yana");
  assert.equal(S.tvSeritEtiketi(l, { duzen: "yan_yana", ogeler: [l[0], l[2]] }).sol, "1, 3/3 · yan yana");
  assert.ok(S.tvSeritEtiketi([o("u", "metin", "x".repeat(80))], { duzen: "tek", ogeler: [] }).cipler[0].metin.endsWith("…"), "uzun başlık görünür '…' ile kısalır");
  assert.equal(S.tvSurumSatiri({ surum: "tv-0.1.2", deneme_imzasi: false }, "3fa2c1d9e0b1a2c3"), "Maestro TV 0.1.2 · sayfa 3fa2c1d");
  assert.equal(S.tvSurumSatiri({ surum: "tv-0.1.2", deneme_imzasi: true }, ""), "Maestro TV 0.1.2 (deneme)");
  assert.equal(S.tvSurumSatiri(null, "abc"), "sayfa abc", "tarayıcıda (köprü yok) yalnız sayfa");
  assert.match(HTML, /<div class="surum" id="surum"/);
  assert.match(HTML, /id="panoSerit"/);
  assert.match(TV, /surumYaz\(\);\ncekirdekKur\(\)/);
});

test("grafik ölçeği ve kısa sayı (konsolla aynı yuvarlama), not blokları (HTML yok)", () => {
  assert.deepEqual(S.tvGrafikOlcek([{ veri: [12, 18, 7] }]), { alt: 0, ust: 20, adim: 5 });
  assert.deepEqual(S.tvGrafikOlcek([{ veri: [-3, 9] }]), { alt: -5, ust: 10, adim: 5 });
  assert.equal(S.tvKisaSayi(1250000), "1.3 Mn");
  assert.equal(S.tvKisaSayi(42), "42");
  const b = S.tvMetinBloklari(["# Başlık", "", "Bir **kalın** paragraf [bağ](https://x.y).", "- bir", "- iki", "```", "kod <b>", "```", "> alıntı"].join("\n"));
  assert.deepEqual(b, [{ tur: "h1", metin: "Başlık" }, { tur: "p", metin: "Bir kalın paragraf bağ." }, { tur: "ul", ogeler: ["bir", "iki"] },
    { tur: "kod", metin: "kod <b>" }, { tur: "alinti", metin: "alıntı" }]);
});

test("pano: Maestro konuşurken video kısılır, yeni turda kapanmaz, başka cihazdaki 'dur' bu sesi keser", () => {
  assert.match(TV, /if \(!calan\) \{ tts\('basladi'\); panoKis\(true\); \}/);
  assert.match(TV, /tts\('bitti'\); panoKis\(false\);/);
  // 2026-12-02 gece: yeni tur ve sıfırlama gösterimi KAPATMAZ (konsoldaki gösterim pencereleri de kapanmaz; pencere.js'te tur kuralı yok)
  const kullanici = TV.slice(TV.indexOf("case 'kullanici':"), TV.indexOf("case 'masa_ses_ucu':"));
  assert.ok(kullanici.length > 0 && !kullanici.includes("panoKapat"), "yeni tur gösterimi kapatmaz");
  assert.doesNotMatch(TV, /case 'sifirlandi':[^\n]*panoKapat/);
  const PENCERE = readFileSync(new URL("../pi/panel/static/pencere.js", import.meta.url), "utf8");
  assert.doesNotMatch(PENCERE, /'kullanici'|'sifirlandi'/, "konsolun pencereleri de turda kapanmaz (kural eşit)");
  assert.match(TV, /case 'masa_ses_kes': sesiKes\(\)/);
  assert.match(TV, /case 'masa_gosterim': panoGuncelle\(o\)/);
  assert.match(HTML, /id="pano"/);
  assert.match(HTML, /id="sesBurada"[^>]*hidden/);
});

test("bayat kart ve altyazı kalmaz (2026-12-02 gece): panelin kart listesiyle eşitlenir", () => {
  const TV = readFileSync(new URL("../pi/panel/static/tv.js", import.meta.url), "utf8");
  const KONSOL = readFileSync(new URL("../pi/panel/static/konsol.js", import.meta.url), "utf8");
  assert.match(TV, /case 'kart_esitle': kartEsitle\(o\.kartlar\)/, "TV: listede olmayan kart kalkar");
  assert.match(TV, /function kartEsitle\(l\) \{[\s\S]{0,200}if \(!ids\.has\(id\)\) kartKapat\(id, null\)/);
  assert.match(TV, /T\.temizT = setTimeout\(\(\) => \{ if \(!calan && !T\.mesgul\) soylenen\(''\); \}, Math\.max\(0, TV_ALTYAZI_TEMIZ_MS - ms\)\)/, "soluk altyazı temizlenir");
  // 2026-12-02 sınaması (K2): yazılı turda da 20 sn tam görünür, sonra solar (görünmez olmaz), bitişten 45 sn'de silinir
  assert.match(TV, /const TV_ALTYAZI_TAM_MS = 20000;/);
  assert.match(TV, /const TV_ALTYAZI_TEMIZ_MS = 45000;/);
  assert.doesNotMatch(TV, /soluklastir\(12000\)/);
  const HTMLT = readFileSync(new URL("../pi/panel/static/tv.html", import.meta.url), "utf8");
  assert.match(HTMLT, /#soylenen\.soluk\{opacity:\.42\}/, "soluk: okunur ama geri planda");
  assert.match(TV, /Date\.now\(\) - T\.sonOlay > TV_BAYAT_MS/, "kaybolan 'bitti' düşünüyor durumunu sonsuza dek tutmaz");
  assert.match(KONSOL, /case 'kart_esitle': kartEsitle\(o\.kartlar\); break;/, "konsol onay kartları da eşitlenir");
  assert.match(KONSOL, /case 'kart_esitle': masaKartEsitle\(o\.kartlar\); return false;/, "masa penceresinin kartları da");
});

// ---------------------------------------------------------------------------------------------------- tablo yerleşimi (2026-12-02)
// Gerçek cihazda görüldü: 4 sütunlu tablo sağdan kesiliyor, hücreler "…" ile kısalıyordu. Kural: taşmaz, kesilmez;
// sütunlar içeriğe göre, hücre en çok 3 satır, gerekirse yazı küçülür (14 px'e dek), yine sığmazsa sayfalara bölünür.
const OLC = (m, kalin) => [...String(m)].reduce((t, h) => t + (h === " " ? 28 : kalin ? 60 : 55), 0);   // 100 px'te sahte ölçü
const GUN = ["Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar"];
const UZUN = "Tavuk sote 90 / 70 g, 6 / 5 yk bulgur pilavı, ayran ve mevsim salatası";
function tablo(sutun, satir, hucre = UZUN) {
  return { sutunlar: ["Gün", ...Array.from({ length: sutun - 1 }, (_, i) => "Öğün " + (i + 1))],
    satirlar: Array.from({ length: satir }, (_, i) => [GUN[i % 7], ...Array.from({ length: sutun - 1 }, () => hucre)]) };
}
function denetle(t, p, W, H) {                     // her sayfa ekrana sığar, her hücre en az bir sayfada, satır sınırı korunur
  const A = S.TV_TABLO, gorulen = new Set();
  const Hs = p.sayfalar.length > 1 ? H - A.sayfaSeridi : H;
  for (const s of p.sayfalar) {
    assert.ok(s.genislik.reduce((a, b) => a + b, 0) <= W + 0.5, "genişlik taşmaz");
    let yuk = 0;
    for (const [satirlar, f, kalin, sinir] of [[[t.sutunlar], p.baslikYazi, true, A.baslikSatir], [s.satirlar.map((r) => t.satirlar[r]), p.yazi, false, A.govdeSatir]]) {
      for (const r of satirlar) {
        let en = 1;
        s.sutunlar.forEach((j, x) => {
          const n = S.tvSatirSayisi(r[j], ((s.genislik[x] - 2 * A.dolguX) * A.pay * 100) / f, OLC, kalin);
          assert.ok(n <= sinir, `hücre ${n} satır (en çok ${sinir}): ${r[j]}`);
          en = Math.max(en, n);
        });
        yuk += Math.ceil(en * f * A.aralik + 2 * A.dolguY + A.cizgi);
      }
    }
    assert.ok(yuk <= Hs + 0.5 || s.satirlar.length === 1, `sayfa yüksekliği ${yuk} > ${Hs}`);
    for (const r of s.satirlar) for (const j of s.sutunlar) gorulen.add(r + ":" + j);
  }
  for (let r = 0; r < t.satirlar.length; r++) for (let j = 0; j < t.sutunlar.length; j++) assert.ok(gorulen.has(r + ":" + j), `hücre ${r}:${j} hiçbir sayfada yok`);
}

test("satır sayısı: sözcük kaydırma, satırdan uzun sözcük bölünür, en az genişlik satır sınırına uyar", () => {
  assert.equal(S.tvSatirSayisi("bir iki üç", 1000, OLC), 1);
  assert.equal(S.tvSatirSayisi("bir iki üç", 170, OLC), 3);
  assert.equal(S.tvSatirSayisi("a".repeat(40), 1000, OLC), 3, "uzun sözcük harf harf");
  assert.equal(S.tvSatirSayisi("", 100, OLC), 1);
  for (const n of [1, 2, 3]) assert.ok(S.tvSatirSayisi(UZUN, S.tvEnAzGenislik(UZUN, n, OLC), OLC) <= n);
});

test("tablo: küçük tablo tek sayfada büyük yazıyla; sığmayan önce küçülür", () => {
  const kucuk = { sutunlar: ["Sunucu", "CPU %"], satirlar: [["srv1", "14"], ["srv2", "9"]] };
  const p = S.tvTabloPlani(kucuk, 830, 284, OLC);
  assert.equal(p.sayfalar.length, 1);
  assert.equal(p.yazi, S.TV_TABLO.yazilar[0]);
  denetle(kucuk, p, 830, 284);
  const orta = tablo(4, 5, "Mercimek çorbası 1 kase, köfte");
  const q = S.tvTabloPlani(orta, 830, 284, OLC);
  assert.equal(q.sayfalar.length, 1, "küçülerek tek sayfaya sığar");
  assert.ok(q.yazi < S.TV_TABLO.yazilar[0] && q.yazi >= 14);
  denetle(orta, q, 830, 284);
});

test("tablo: 4, 6, 8 sütun ve 7, 20 satır: hiçbir şey taşmaz ya da kaybolmaz, gerekirse sayfalanır", () => {
  for (const [sutun, satir] of [[4, 7], [6, 7], [8, 7], [4, 20], [8, 20]]) {
    for (const [W, H] of [[830, 284], [391, 225], [535, 254]]) {        // tam sahne, yan yana, onay kartı yanında
      const t = tablo(sutun, satir), p = S.tvTabloPlani(t, W, H, OLC);
      assert.ok(p.yazi >= 14, "okunaklılık sınırı");
      denetle(t, p, W, H);
      if (p.sutunGrubu > 1) assert.ok(p.sayfalar.every((s) => s.sutunlar[0] === 0), "ilk sütun her sütun grubunda yinelenir");
    }
  }
  const p = S.tvTabloPlani(tablo(8, 7), 830, 284, OLC);
  assert.ok(p.sayfalar.length > 1 && p.sutunGrubu > 1, "8 geniş sütun tek sayfaya sığmaz: sütun grupları");
});

test("tablo: sığmayan tek hücre bile kesilmez (satır sınırı aşılır, sayfa satırı tek başına taşır)", () => {
  const t = { sutunlar: ["Gün", "Not"], satirlar: [["Pzt", "kelime ".repeat(60)]] };
  const p = S.tvTabloPlani(t, 200, 120, OLC);
  const s = p.sayfalar[0];
  assert.deepEqual(s.sutunlar, [0, 1]);
  assert.ok(s.genislik.reduce((a, b) => a + b, 0) <= 200.5);
});

test("pano: geniş/uzun öğe kendi sahnesinde (yan yana sıkışmaz); sayfa süresi okuma payıyla sınırlı", () => {
  const genis = S.tvOgeSuz({ id: "t", tur: "tablo", ...tablo(4, 7) });
  const dar = S.tvOgeSuz({ id: "d", tur: "tablo", sutunlar: ["a", "b"], satirlar: [["1", "2"]] });
  assert.equal(S.tvGenisMi(genis), true);
  assert.equal(S.tvGenisMi(dar), false);
  assert.equal(S.tvGenisMi({ tur: "metin", metin: "x".repeat(900) }), true);
  const d = S.tvPanoDuzeni([dar, genis, { id: "g", tur: "grafik", seriler: [{ veri: [1] }] }, { id: "m", tur: "metin", metin: "kısa" }]);
  assert.deepEqual(d.map((x) => x.ogeler.map((o) => o.id)), [["d"], ["t"], ["g", "m"]]);
  const M = S.TV_SAYFA_MS;
  assert.equal(S.tvSayfaSuresi(0), M.en_az);
  assert.equal(S.tvSayfaSuresi(1000), M.en_cok);
  assert.equal(S.tvSayfaSuresi(28), M.taban + 28 * M.hucre);
});

test("gösterim: kırpılan hücre sayılır, uzun başlık görünür '…' ile biter, 'tamamı konsolda' yalnız kırpılınca", () => {
  const t = S.tvOgeSuz({ id: "t", tur: "tablo", baslik: "b".repeat(130), sutunlar: ["a", "c".repeat(90)], satirlar: [["1", "d".repeat(300)]], kirpik: 2 });
  assert.equal(t.kirpik, 2 + 2);
  assert.equal(t.satirlar[0][1].length, 240);
  assert.equal(t.baslik.length, 120);
  assert.ok(t.baslik.endsWith("…"));
  const tam = S.tvOgeSuz({ id: "k", tur: "tablo", sutunlar: ["a"], satirlar: [["1"]] });
  assert.equal(tam.kirpik, 0);
  assert.equal(tam.toplam, 1);
  assert.match(TV, /if \(o\.kirpik > 0\) ek\.push/);
  assert.match(TV, /return ek\.length \? ek\.join\(', '\) \+ '; tamamı konsolda' : '';/);
  assert.doesNotMatch(HTML, /text-overflow:ellipsis/, "televizyonda sessiz '…' kesmesi yok");
  assert.equal(S.tvOgeSuz({ id: "m", tur: "metin", metin: "x".repeat(7000) }).kirpik, true);
});

test("dinleme rozeti (0.4.0 bas-konuş, 2026-12-03 gece): mikrofon kumandanın tuşu; basılıyken dinliyorum + düzey", () => {
  const ben = { acik: true, ben: true, uc: "ajan:aj_000000000001", tur: "televizyon", ad: "Salon TV ekranı" };
  assert.deepEqual(S.tvDinlemeRozeti(ben, { durum: "hazir" }), { d: "dinliyor", yazi: "kumandayla konuşun", ipucu: "mikrofon tuşunu basılı tutun" });
  const r = S.tvDinlemeRozeti(ben, { durum: "duyuyor", duzey: -35 });
  assert.equal(r.d, "duyuyor"); assert.equal(r.yazi, "dinliyorum"); assert.ok(r.duzey > 0.4 && r.duzey < 0.6, "düzey çubuğu");
  assert.deepEqual(S.tvDinlemeRozeti(ben, { durum: "anliyor" }), { d: "duyuyor", yazi: "anlıyorum" });
  assert.deepEqual(S.tvDinlemeRozeti(ben, { durum: "kapali", neden: "izin_yok" }), { d: "kapali", yazi: "dinleyemiyorum: mikrofon izni yok", ipucu: "Seç: izin ver" });
  assert.deepEqual(S.tvDinlemeRozeti(ben, { durum: "kapali", neden: "not:Söz panele gönderilemedi." }), { d: "bekliyor", yazi: "mikrofon açılıyor" },
    "kısa not rozete yazılmaz (uyarı olarak görünür)");
  const pc = { acik: true, ben: false, uc: "ajan:aj_0123456789ab", tur: "masa", ad: "Ana PC" };
  assert.deepEqual(S.tvDinlemeRozeti(pc, { durum: "hazir" }), { d: "baska", yazi: "dinleme: Ana PC", ipucu: "mikrofon tuşuyla buraya" },
    "başka cihaz dinliyor ama tuşa basmak dinlemeyi televizyona alır");
  assert.deepEqual(S.tvDinlemeRozeti(pc, null), { d: "baska", yazi: "dinleme: Ana PC", ipucu: "" }, "eski uygulama: ipucu yok");
  assert.deepEqual(S.tvDinlemeRozeti({ acik: true, ben: false, uc: null }, { durum: "hazir" }), { d: "kapali", yazi: "dinleme kapalı", ipucu: "mikrofon tuşuyla konuşun" });
  assert.equal(S.tvDinlemeRozeti({ acik: true, ben: false, uc: null }, null), null, "eski uygulama ve kimse dinlemiyor: rozet yok");
  assert.equal(S.tvDinlemeRozeti({ acik: false }, { durum: "hazir" }), null, "etkin uç kapalı: rozet yok");
  assert.doesNotMatch(TV, /Seç: dinle|Seç: buraya|Seç: yeniden dene/, "Seç artık dinlemeyi açıp kapatmaz");
  assert.match(HTML, /id="dinleme"[^>]*hidden/, "rozet varsayılan gizli");
  assert.doesNotMatch(TV, /t: 'kullanici'|t: "kullanici"|t: 'uc'/, "sayfa söz ve uç iletisi göndermez (yerli dinleme bağlantısı gönderir)");
});

test("üst şerit (2026-12-02 gece, gerçek cihazda taştı): tek birleşik durum hapı, sürüm alt köşede, mikrofon simgesine yer", () => {
  const bas = HTML.slice(HTML.indexOf("<header>"), HTML.indexOf("</header>"));
  assert.match(bas, /<div class="durum" id="durum"[^]*id="dinleme"[^]*id="sesBurada"/, "dinleme ve ses burada durum hapının içinde");
  assert.doesNotMatch(bas, /id="surum"/, "sürüm şeritte değil");
  assert.match(HTML, /<\/header>\s*<div class="surum" id="surum"/, "sürüm şeridin dışında (alt köşe)");
  assert.match(HTML, /\.surum\{position:fixed;left:var\(--pay-x\);bottom:/);
  assert.match(HTML, /body\.mik-acik header\{padding-right:var\(--mik-pay\)\}/, "dinlerken saat sistem mikrofon simgesinden kaçar");
  assert.doesNotMatch(HTML, /@keyframes nabiz\{0%/, "durum noktasının nabzı ezilmez (tek nabiz tanımı)");
  const ben = { acik: true, ben: true, uc: "ajan:aj_000000000001" };
  assert.equal(S.tvMikrofonAcik(ben, { durum: "hazir" }), true);
  assert.equal(S.tvMikrofonAcik(ben, { durum: "duyuyor" }), true);
  assert.equal(S.tvMikrofonAcik(ben, { durum: "kapali", neden: "izin_yok" }), false);
  assert.equal(S.tvMikrofonAcik({ acik: true, ben: false, uc: null }, { durum: "hazir" }), true, "0.4.0: etkin uç olmasa da kayıt açık");
  assert.equal(S.tvMikrofonAcik(ben, null), false);
  assert.match(TV, /h\.classList\.add\('sikisik'\)[^]*tam\.slice\(0, n\)\.trimEnd\(\) \+ '…'/, "sığmazsa önce kısalır, ad görünür … ile");
});

test("sohbet etiketi (2026-12-03 gece): sözün geldiği yer altyazıda", () => {
  assert.equal(S.tvGirisYazi({ tur: "mik", yer: "Salon TV ekranı", ek: "kumanda" }), "Salon TV ekranı · kumanda");
  assert.equal(S.tvGirisYazi({ tur: "yazi", yer: "konsol" }), "konsol · yazıyla");
  assert.equal(S.tvGirisYazi({ tur: "slack", yer: "Slack" }), "Slack");
  assert.equal(S.tvGirisYazi(null), "");
  assert.match(TV, /duyulan\(o\.metin, tvGirisYazi\(o\.giris\)\)/);
});
