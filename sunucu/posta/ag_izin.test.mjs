// ag_izin.test.mjs — konsoldaki ajan kartının izin anahtarları (ag.js IZIN-SAF bölümü, 2026-12-01): Konuşma / Dinleme / El,
// değerin merkezin satırından okunması (eski merkez: açık), "yalnız yönetilir" işareti ve cihazdaki masa durumunun kısa yazısı.
// Adlar panelin (masa.IZIN_ADLARI) ve merkezin (protokol.AjanIzinleri) adlarıyla aynı olmalı.
// Çalıştırma: node --test sunucu/posta/ag_izin.test.mjs   (test_panel_masa.py, node varsa bunu da koşar)
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const AG = readFileSync(new URL("../pi/panel/static/ag.js", import.meta.url), "utf8");
const MASA = readFileSync(new URL("../pi/panel/masa.py", import.meta.url), "utf8");

function safBolum() {
  const bas = AG.indexOf("// IZIN-SAF-BAS"), son = AG.indexOf("// IZIN-SAF-SON");
  assert.ok(bas > 0 && son > bas, "ag.js'te IZIN-SAF işaretleri bulunamadı");
  const kod = AG.slice(AG.indexOf("\n", bas) + 1, son);
  assert.doesNotMatch(kod, /\b(document|window|fetch|D\.|innerHTML|localStorage)\b/, "saf bölüm tarayıcıya ya da sayfa durumuna dokunmamalı");
  return new Function(`"use strict";\n${kod}\nreturn { IZINLER, masaUygun, izinDegerleri, izinAnahtarlari, yalnizYonetilir, masaDurumYazisi, mikrofonSecenekleri, mikrofonDurumu };`)();
}
const { IZINLER, izinDegerleri, izinAnahtarlari, yalnizYonetilir, masaDurumYazisi, mikrofonSecenekleri, mikrofonDurumu } = safBolum();

const windows = (ek = {}) => ({ id: "aj_0123456789ab", ad: "Ana PC", cevrimici: true, durum: "etkin", bilgi: { os: "windows" }, ...ek });
const linux = (ek = {}) => ({ id: "aj_bbbbbbbbbbbb", ad: "SENSEI", cevrimici: true, durum: "etkin", bilgi: { os: "linux", yetenekler: ["masa_yerel"] }, ...ek });

test("adlar panelin ve merkezin adlarıyla aynı", () => {
  assert.deepEqual(IZINLER.map((z) => z.ad), ["masa", "dinleme", "el", "ogretme"]);
  const m = MASA.match(/IZIN_ADLARI = \(([^)]*)\)/);
  assert.ok(m, "masa.IZIN_ADLARI bulunamadı");
  assert.deepEqual(m[1].split(",").map((x) => x.trim().replace(/^"|"$/g, "")).filter(Boolean), IZINLER.map((z) => z.ad));
  assert.equal(IZINLER.find((z) => z.ad === "masa").etiket, "Konuşma");
});

test("değer merkezin satırından; alan yoksa (eski merkez) açık; bool olmayan kapalı", () => {
  assert.deepEqual(izinDegerleri(windows()), { masa: true, dinleme: true, el: true, ogretme: false }, "eski merkez (öğretme yine kapalı)");
  assert.deepEqual(izinDegerleri(windows({ izinler: { masa: true, dinleme: false, el: false } })), { masa: true, dinleme: false, el: false, ogretme: false });
  assert.deepEqual(izinDegerleri(windows({ izinler: { masa: "evet" } })), { masa: false, dinleme: false, el: false, ogretme: false }, "bozuk değer açılmaz");
  assert.equal(izinDegerleri(windows({ izinler: { masa: true, ogretme: true } })).ogretme, true);
});

test("anahtarlar: Konuşma her ajanda, Dinleme ve El yalnız masa penceresi olan ajanda", () => {
  assert.deepEqual(izinAnahtarlari(windows({ izinler: { masa: false, dinleme: true, el: false } })).map((s) => [s.ad, s.acik]),
    [["masa", false], ["dinleme", true], ["el", false], ["ogretme", false]]);
  assert.deepEqual(izinAnahtarlari(linux({ izinler: { masa: true, dinleme: false, el: false } })).map((s) => [s.ad, s.acik]), [["masa", true]]);
  assert.deepEqual(izinAnahtarlari(linux({ bilgi: { os: "linux", yetenekler: ["masa"] } })).map((s) => s.ad), ["masa", "dinleme", "el"], "masa yeteneği");
  assert.deepEqual(izinAnahtarlari(linux({ bilgi: { os: "linux", yetenekler: ["tarayici"] } })).map((s) => s.ad), ["masa", "ogretme"], "tarayici yeteneği (2026-12-11)");
});

test("yalnız yönetilir: yalnız Konuşma kapalıyken", () => {
  assert.equal(yalnizYonetilir(windows({ izinler: { masa: false, dinleme: true, el: true } })), true);
  assert.equal(yalnizYonetilir(windows({ izinler: { masa: true, dinleme: false, el: false } })), false);
  assert.equal(yalnizYonetilir(windows()), false, "eski merkez");
});

test("cihazdaki masa durumu: dinliyor / yerelde duraklatıldı / merkezden kapalı", () => {
  const m = (masa, ek = {}) => windows({ bilgi: { os: "windows", masa }, ...ek });
  assert.equal(masaDurumYazisi(m({ durum: "dinliyor" })), "dinliyor");
  assert.equal(masaDurumYazisi(m({ durum: "duraklatildi", yerel_duraklat: true })), "yerelde duraklatıldı");
  assert.equal(masaDurumYazisi(m({ durum: "izin_kapali" })), "merkezden kapalı");
  assert.equal(masaDurumYazisi(m({ durum: "konsol_kapali" })), "merkezden kapalı", "dinleme izni kapalı");
  assert.equal(masaDurumYazisi(m({ durum: "izin_kapali", yerel_duraklat: true })), "merkezden kapalı · yerelde de duraklatılmış",
    "yerel tercih merkez izninden ayrı görünür");
  assert.equal(masaDurumYazisi(m({ durum: "pencere", kamera: true })), "pencere açık · kamera açık");
  assert.equal(masaDurumYazisi(m({ durum: "mikrofon_sessiz", mikrofon_sessiz: true })), "mikrofon ses vermiyor", "2026-12-01");
  assert.equal(masaDurumYazisi(m({ durum: "pencere", mikrofon_sessiz: true })), "pencere açık · mikrofon ses vermiyor");
  assert.equal(masaDurumYazisi(m({ durum: "yeni_bir_durum" })), "yeni bir durum", "bilinmeyen kod okunur biçimde");
  assert.equal(masaDurumYazisi(m({ durum: "dinliyor" }, { cevrimici: false })), "", "çevrimdışı ajanda eski durum gösterilmez");
  assert.equal(masaDurumYazisi(linux()), "", "Linux'ta bilgi.masa yok");
});

// Alkış mikrofonu (2026-12-01): seçenekler ajanın bildirdiği kayıt aygıtlarından; seçim panelde; takılı olmayan seçim ayrı seçenek.
const DIZI = { ad: "Mikrofon Dizisi (Intel® Smart Sound)", kimlik: "{0.0.1.00000000}.{aaaa}", varsayilan: true };
const C920 = { ad: "Mikrofon (HD Pro Webcam C920)", kimlik: "{0.0.1.00000000}.{bbbb}" };
const mikAjan = (masa, ek = {}) => windows({ bilgi: { os: "windows", masa }, ...ek });

test("alkış mikrofonu seçenekleri: Windows varsayılanı + bildirilen aygıtlar", () => {
  const a = mikAjan({ durum: "dinliyor", mikrofonlar: [DIZI, C920, { ad: "bozuk" }, null, { kimlik: 5, ad: "x" }] });
  const s = mikrofonSecenekleri(a, undefined);
  assert.deepEqual(s.secenekler.map((o) => [o.deger, o.etiket]), [
    ["", "Windows varsayılanı (şu an: Mikrofon Dizisi (Intel® Smart Sound))"],
    [DIZI.kimlik, "Mikrofon Dizisi (Intel® Smart Sound) · varsayılan"],
    [C920.kimlik, "Mikrofon (HD Pro Webcam C920)"]], "bozuk satırlar atlanır");
  assert.equal(s.secili, "");
  assert.deepEqual(s.secenekler[2].secim, { kimlik: C920.kimlik, ad: C920.ad }, "seçilince panele giden");
  assert.equal(s.secenekler[0].secim, null, "Windows varsayılanı: null");
  // seçili aygıt kimlikle (büyük/küçük harf duyarsız) ya da adla bulunur
  assert.equal(mikrofonSecenekleri(a, { kimlik: C920.kimlik.toUpperCase(), ad: "" }).secili, C920.kimlik);
  assert.equal(mikrofonSecenekleri(a, { kimlik: "{0.0.1.00000000}.{cccc}", ad: C920.ad }).secili, C920.kimlik, "USB başka porta: kimlik değişti");
  // takılı olmayan seçim ayrı seçenek; seçilemez (yok)
  const y = mikrofonSecenekleri(a, { kimlik: "{x}", ad: "Mikrofon (USB)" });
  assert.equal(y.secili, "{x}");
  assert.deepEqual(y.secenekler.at(-1), { deger: "{x}", etiket: "Mikrofon (USB) (takılı değil)", secim: { kimlik: "{x}", ad: "Mikrofon (USB)" }, yok: true });
  assert.equal(mikrofonSecenekleri(a, { kimlik: "", ad: "Mikrofon (USB)" }).secili, "ad:Mikrofon (USB)");
  // liste yoksa (eski ajan, Linux): yalnız Windows varsayılanı (+ seçim)
  assert.deepEqual(mikrofonSecenekleri(windows(), null).secenekler.map((o) => o.etiket), ["Windows varsayılanı"]);
  // çevrimdışı ajanın son listesi de kullanılır
  assert.equal(mikrofonSecenekleri(mikAjan({ mikrofonlar: [C920] }, { cevrimici: false }), C920).secili, C920.kimlik);
});

test("cihazdaki mikrofon: dinlenen aygıt, yedek ve 'ses vermiyor' uyarısı (tepsiyle aynı metin)", () => {
  assert.deepEqual(mikrofonDurumu(mikAjan({ durum: "dinliyor", mikrofon_adi: C920.ad })), { yazi: "Cihazda dinlenen: " + C920.ad, uyari: "" });
  assert.deepEqual(mikrofonDurumu(mikAjan({ durum: "dinliyor", mikrofon_adi: DIZI.ad, mikrofon_yedek: true })),
    { yazi: "Cihazda dinlenen: " + DIZI.ad + " · seçili mikrofon takılı değil, Windows varsayılanı dinleniyor", uyari: "" });
  assert.deepEqual(mikrofonDurumu(mikAjan({ durum: "mikrofon_sessiz", mikrofon_adi: DIZI.ad, mikrofon_sessiz: true })),
    { yazi: "Cihazda dinlenen: " + DIZI.ad, uyari: "Mikrofon ses vermiyor: " + DIZI.ad + ". Kapak kapalı ya da mikrofon tuşu kapalı olabilir." });
  assert.deepEqual(mikrofonDurumu(mikAjan({ mikrofon_sessiz: true }, { cevrimici: false })), { yazi: "", uyari: "" }, "çevrimdışı: eski durum gösterilmez");
  assert.deepEqual(mikrofonDurumu(linux()), { yazi: "", uyari: "" });
});
