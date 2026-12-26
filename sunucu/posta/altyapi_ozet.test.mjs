// altyapi_ozet.test.mjs — kenar çubuğunun "Altyapı" özeti (ag.js SURUM-SAF bölümü: ajanOzeti, altyapiSatirlari) ve app.js'teki
// bağlantısı. Ajan rozet kuralı ag_surum.test.mjs'te sınanan surumRozeti'dir; burada o kuralın üstündeki özet satırı: sayılar ve
// rozet durumları → satır metni + durum sınıfı. Kural yeniden yazılmaz: ajanOzeti surumRozeti/guncellemeSutunu'nu çağırır.
// Çalıştırma: node --test sunucu/posta/altyapi_ozet.test.mjs   (test_panel_ag.py, node varsa bunu da koşar)
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const KOK = new URL("../pi/panel/static/", import.meta.url);
const AG = readFileSync(new URL("ag.js", KOK), "utf8");
const APP = readFileSync(new URL("app.js", KOK), "utf8");
const INDEX = readFileSync(new URL("index.html", KOK), "utf8");

function safBolum() {
  const bas = AG.indexOf("// SURUM-SAF-BAS"), son = AG.indexOf("// SURUM-SAF-SON");
  assert.ok(bas > 0 && son > bas, "ag.js'te SURUM-SAF işaretleri bulunamadı");
  const kod = AG.slice(AG.indexOf("\n", bas) + 1, son);
  assert.doesNotMatch(kod, /\b(document|window|fetch|D\.|innerHTML)\b/, "saf bölüm tarayıcıya ya da sayfa durumuna dokunmamalı");
  return new Function(`"use strict";\n${kod}\nreturn { surumRozeti, guncellemeSutunu, ajanOzeti, altyapiSatirlari };`)();
}
const { surumRozeti, ajanOzeti, altyapiSatirlari } = safBolum();

const B = { var: true, surum: "0.4.4", sira: 7 };
const ajan = (surum, g, ek = {}) => ({ ad: "Ana PC", surum, cevrimici: true, durum: "etkin", bilgi: g === undefined ? {} : { guncelleme: g }, ...ek });
const GUNCEL = (ek) => ajan("0.4.4", { kip: "servis", durum: "guncel" }, ek);

// [açıklama, ajanlar, yayındaki bildirim, metin, durum sınıfı, ipucu]
const AJAN_TABLO = [
  ["ajan yok", [], B, "0/0", "soluk", ""],
  ["liste yok (bozuk veri)", undefined, B, "0/0", "soluk", ""],
  ["hepsi çevrimiçi ve güncel: normal", [GUNCEL(), GUNCEL()], B, "2/2", "iyi", ""],
  ["biri çevrimdışı (aynı sürümde): soluk, ipucu yok", [GUNCEL(), GUNCEL({ cevrimici: false })], B, "1/2", "soluk", ""],
  ["hepsi çevrimdışı", [GUNCEL({ cevrimici: false }), GUNCEL({ cevrimici: false })], B, "0/2", "soluk", ""],
  ["iptal edilen ajan sayılmaz", [GUNCEL(), GUNCEL({ cevrimici: false, durum: "iptal" })], B, "1/1", "iyi", ""],
  ["güncelleniyor", [GUNCEL(), ajan("0.4.3", { kip: "servis", durum: "uygulaniyor", hedef_surum: "0.4.4" })], B, "2/2", "iyi", "1 ajan güncelleniyor"],
  ["ertelendi de güncelleniyor sayılır", [ajan("0.4.3", { kip: "servis", durum: "ertelendi" })], B, "1/1", "iyi", "1 ajan güncelleniyor"],
  ["çevrimdışı ve eski sürümde", [GUNCEL(), ajan("0.4.3", { kip: "servis", durum: "guncel" }, { cevrimici: false })], B, "1/2", "soluk", "1 ajan eski sürümde (çevrimdışı)"],
  ["iki ajan eski sürümde ve çevrimdışı", [ajan("0.4.3", { kip: "servis", durum: "guncel" }, { cevrimici: false }), ajan("0.4.2", undefined, { cevrimici: false })], B, "0/2", "soluk",
    "2 ajan eski sürümde (çevrimdışı)"],
  ["geri alındı: uyarı rengi", [GUNCEL(), ajan("0.4.3", { kip: "servis", durum: "geri_alindi", son_hata: "x" })], B, "2/2", "uyari", "1 ajan güncelleme başarısız"],
  ["reddedildi: uyarı rengi", [ajan("0.4.3", { kip: "servis", durum: "reddedildi" })], B, "1/1", "uyari", "1 ajan güncelleme başarısız"],
  ["hata, çevrimdışı: yine uyarı (öne çıkan hata)", [ajan("0.4.3", { kip: "servis", durum: "hata" }, { cevrimici: false })], B, "0/1", "uyari", "1 ajan güncelleme başarısız"],
  ["onay bekliyor", [ajan("0.4.4", { kip: "servis", durum: "onay_bekliyor" })], B, "1/1", "iyi", "1 ajan güncelleme onay bekliyor"],
  ["elle kurulacak (eski ajan)", [ajan("0.3.0")], B, "1/1", "iyi", "1 ajan güncelleme var (elle)"],
  ["konsol kipi", [ajan("0.4.3", { kip: "konsol", durum: "var" })], B, "1/1", "iyi", "1 ajan güncelleme var (elle)"],
  ["güncelleme kapalı: ipucu yok", [ajan("0.4.3", { kip: "servis", kapali: true, durum: "kapali" })], B, "1/1", "iyi", ""],
  ["televizyon uygulaması (tv-0.1.0) güncelleme sayımına girmez", [GUNCEL(), { ...ajan("tv-0.1.0"), bilgi: { os: "android" } }], { var: true, surum: "0.4.4" },
    "2/2", "iyi", ""],
  ["çevrimdışı televizyon 'eski sürümde' sayılmaz", [GUNCEL(), { ...ajan("tv-0.1.0", undefined, { cevrimici: false }), bilgi: { os: "android" } }], B, "1/2", "soluk", ""],
  ["yayındaki sürüm bilinmiyor: karşılaştırma yok", [ajan("0.4.3"), ajan("0.2.0", undefined, { cevrimici: false })], null, "1/2", "soluk", ""],
  ["karışık: başarısız + güncelleniyor + eski; sıra sabit", [
    ajan("0.4.3", { kip: "servis", durum: "uygulaniyor" }), ajan("0.4.3", { kip: "servis", durum: "hata" }), ajan("0.4.3", { kip: "servis", durum: "guncel" }, { cevrimici: false }),
    ajan("0.4.3", { kip: "servis", durum: "uygulaniyor" })], B, "3/4", "uyari",
    "1 ajan güncelleme başarısız, 2 ajan güncelleniyor, 1 ajan eski sürümde (çevrimdışı)"],
];

test("ajan satırı: sayılar ve rozet durumları → metin, durum sınıfı, ipucu", () => {
  for (const [ad, liste, b, metin, sinif, ipucu] of AJAN_TABLO) {
    const o = ajanOzeti(liste, b);
    assert.deepEqual({ metin: o.metin, sinif: o.sinif, ipucu: o.ipucu }, { metin, sinif, ipucu }, ad);
  }
});

test("özet, rozetle aynı kuralı kullanır: kırmızı rozet ⇔ uyarı sınıfı", () => {
  const durumlar = ["guncel", "uygulaniyor", "ertelendi", "var", "kapali", "reddedildi", "hata", "onay_bekliyor", "geri_alindi"];
  for (const d of durumlar) for (const surum of ["0.4.4", "0.4.3"]) for (const cevrimici of [true, false]) for (const b of [B, null]) {
    const a = ajan(surum, { kip: "servis", durum: d, kapali: d === "kapali" }, { cevrimici });
    const kirmizi = surumRozeti(a, b).renk === "kirmizi";
    assert.equal(ajanOzeti([a], b).sinif === "uyari", kirmizi, `${d}/${surum}/${cevrimici}/${!!b}`);
  }
});

// ---- tam özet (panelin /api/ag/ozet yanıtı) → satırlar
const AJ = (liste = [GUNCEL(), GUNCEL({ cevrimici: false })]) => ({ cevrimici: liste.filter((a) => a.cevrimici).length, toplam: liste.length, liste });
const OZET = (ek = {}) => ({ tamam: true, merkez: { erisim: true, surum: "0.4.4", neden: "" }, yayinda: { var: true, surum: "0.4.4", sira: 7 }, panel: "0123456789ab", ajan: AJ(),
  masa: { baglanti: 0, ajanlar: [], posta: true, slack_dinleyici: true }, ...ek });
const kisa = (o) => altyapiSatirlari(o).map((s) => [s.ad, s.deger, s.sinif, !!s.tikla]);

test("özet satırları: her durum için ad, değer, sınıf, tıklanabilirlik", () => {
  const TABLO = [
    ["sağlıklı, masa yok", OZET(), [
      ["Yayındaki sürüm", "0.4.4", "iyi", false], ["Merkez", "0.4.4", "iyi", false], ["Panel", "0123456789ab", "iyi", false], ["Ajanlar", "1/2", "soluk", true],
      ["Masa", "bağlantı yok", "soluk", false], ["Masa postası", "açık", "iyi", false], ["Slack", "bağlı", "iyi", false]]],
    ["hepsi çevrimiçi, güncelleniyor ipucu satırı", OZET({ ajan: AJ([GUNCEL(), ajan("0.4.3", { kip: "servis", durum: "uygulaniyor" })]) }), [
      ["Yayındaki sürüm", "0.4.4", "iyi", false], ["Merkez", "0.4.4", "iyi", false], ["Panel", "0123456789ab", "iyi", false], ["Ajanlar", "2/2", "iyi", true],
      ["Güncelleme", "1 ajan güncelleniyor", "soluk", true], ["Masa", "bağlantı yok", "soluk", false], ["Masa postası", "açık", "iyi", false], ["Slack", "bağlı", "iyi", false]]],
    ["güncelleme başarısız: uyarı hem ajan hem ipucu satırında", OZET({ ajan: AJ([GUNCEL(), ajan("0.4.3", { kip: "servis", durum: "geri_alindi" })]) }), [
      ["Yayındaki sürüm", "0.4.4", "iyi", false], ["Merkez", "0.4.4", "iyi", false], ["Panel", "0123456789ab", "iyi", false], ["Ajanlar", "2/2", "uyari", true],
      ["Güncelleme", "1 ajan güncelleme başarısız", "uyari", true], ["Masa", "bağlantı yok", "soluk", false], ["Masa postası", "açık", "iyi", false], ["Slack", "bağlı", "iyi", false]]],
    ["merkez ulaşılamıyor: yayın yok, ajanlar bilinmiyor, geri kalanı durur", OZET({ merkez: { erisim: false, surum: null, neden: "merkez yanıt vermiyor" }, yayinda: null, ajan: null }), [
      ["Merkez", "ulaşılamıyor", "kotu", false], ["Panel", "0123456789ab", "iyi", false], ["Ajanlar", "bilinmiyor", "soluk", true],
      ["Masa", "bağlantı yok", "soluk", false], ["Masa postası", "açık", "iyi", false], ["Slack", "bağlı", "iyi", false]]],
    ["merkez açık ama geçerli yayın yok", OZET({ yayinda: null }), [
      ["Yayındaki sürüm", "yok", "soluk", false], ["Merkez", "0.4.4", "iyi", false], ["Panel", "0123456789ab", "iyi", false], ["Ajanlar", "1/2", "soluk", true],
      ["Masa", "bağlantı yok", "soluk", false], ["Masa postası", "açık", "iyi", false], ["Slack", "bağlı", "iyi", false]]],
    ["yayın bildiriminin süresi dolmuş", OZET({ yayinda: { var: true, surum: "0.4.4", suresi_doldu: true } }), [
      ["Yayındaki sürüm", "0.4.4", "uyari", false], ["Merkez", "0.4.4", "iyi", false], ["Panel", "0123456789ab", "iyi", false], ["Ajanlar", "1/2", "soluk", true],
      ["Masa", "bağlantı yok", "soluk", false], ["Masa postası", "açık", "iyi", false], ["Slack", "bağlı", "iyi", false]]],
    ["açık masa bağlantıları (aynı ad tekrarlanmaz); posta kapalı, Slack yok: ikisi de soluk", OZET({ masa: { baglanti: 2, ajanlar: ["Ana PC", "Ana PC"], posta: false, slack_dinleyici: false } }), [
      ["Yayındaki sürüm", "0.4.4", "iyi", false], ["Merkez", "0.4.4", "iyi", false], ["Panel", "0123456789ab", "iyi", false], ["Ajanlar", "1/2", "soluk", true],
      ["Masa", "2 açık (Ana PC)", "iyi", false], ["Masa postası", "kapalı", "soluk", false], ["Slack", "bağlı değil", "soluk", false]]],
    ["masa postası açık ama Slack dinleyicisi yok: uyarı (onay reddedilir)", OZET({ masa: { baglanti: 1, ajanlar: ["Ana PC", "Pi"], posta: true, slack_dinleyici: false } }), [
      ["Yayındaki sürüm", "0.4.4", "iyi", false], ["Merkez", "0.4.4", "iyi", false], ["Panel", "0123456789ab", "iyi", false], ["Ajanlar", "1/2", "soluk", true],
      ["Masa", "1 açık (Ana PC, Pi)", "iyi", false], ["Masa postası", "açık", "iyi", false], ["Slack", "bağlı değil", "uyari", false]]],
    ["panel işareti yok", OZET({ panel: "" }), [
      ["Yayındaki sürüm", "0.4.4", "iyi", false], ["Merkez", "0.4.4", "iyi", false], ["Ajanlar", "1/2", "soluk", true],
      ["Masa", "bağlantı yok", "soluk", false], ["Masa postası", "açık", "iyi", false], ["Slack", "bağlı", "iyi", false]]],
  ];
  for (const [ad, o, beklenen] of TABLO) assert.deepEqual(kisa(o), beklenen, ad);
  for (const kotu of [null, undefined, 5, "x", {}, { merkez: null }]) assert.deepEqual(altyapiSatirlari(kotu), [], String(kotu));
});

test("ipuçları (title) boş değil ve tıklanabilir satırlar yalnız ajan satırları", () => {
  for (const s of altyapiSatirlari(OZET({ ajan: AJ([ajan("0.4.3", { kip: "servis", durum: "hata" })]) }))) {
    assert.ok(s.ipucu && !s.ipucu.includes("undefined"), s.ad);
    assert.equal(s.tikla, s.ad === "Ajanlar" || s.ad === "Güncelleme", s.ad);
  }
});

test("app.js: yalnız konsolda ve yalnız panelin özet ucuna istek, metin yalnız textContent, tıklama Ajanlar penceresini açar", () => {
  assert.match(APP, /const MASA = document\.documentElement\.dataset\.masa === '1';/);
  assert.match(APP, /if \(MASA \|\| ozetBekliyor\) return;/, "masa kipinde özet isteği yok");
  assert.match(APP, /if \(!MASA\) import\('\.\/ag\.js'\)/, "masa kipinde ag.js'ten özet işlevi bile alınmaz");
  assert.equal((APP.match(/fetch\('api\/ag\/ozet'/g) || []).length, 1, "tek istek yeri");
  assert.equal((APP.match(/fetch\('api\/ag\//g) || []).length, 1, "başka ajan ucuna istek yok");
  assert.match(APP, /fetch\('api\/ag\/ozet'/);
  const bas = APP.indexOf("function ozetYaz"), son = APP.indexOf("let hata = 0;");
  assert.ok(bas > 0 && son > bas);
  const bolum = APP.slice(bas, son);
  assert.doesNotMatch(bolum, /innerHTML|insertAdjacentHTML|outerHTML/);
  assert.match(bolum, /window\.maestroAjanlar\.ac\(\)/);
  assert.match(APP, /ozetYaz\(ul\); if \(ozetSirasi\(buTur\)\) ozetCek\(\);/, "cek içinde; özet OZET_HER yoklamada bir istenir (2026-12-10: 5 sn yerine 15 sn)");
  assert.equal((APP.match(/setInterval/g) || []).length, 1, "ikinci bir zamanlayıcı yok");
  for (const sinif of ["iyi", "soluk", "uyari"]) assert.match(INDEX, new RegExp("\\.n\\." + sinif + "\\{"), "stil: " + sinif);
  assert.match(AG, /window\.maestroAjanlar = \{ ac,/);
});

// Ölçüm / REGRESYON (2026-12-10): açık her sekme, gizliyken de, 5 sn'de bir /api/durum + /api/ag/ozet istiyordu (dakikada 24 istek).
test("app.js: gizli sekmede yoklama seyrelir, altyapı özeti üç yoklamada bir istenir, sekmeye dönünce hemen tazelenir", () => {
  const m = /export const YOKLAMA_MS = (\d+), GIZLI_HER = (\d+), OZET_HER = (\d+);\s*\nexport function yoklamaSirasi\(say, gizli, masa\) \{([^\n]*?)\}[^\n]*\nexport function ozetSirasi\(say\) \{([^\n]*?)\}/.exec(APP);
  assert.ok(m, "yoklama kuralı saf işlevlerde");
  const [YOKLAMA_MS, GIZLI_HER, OZET_HER] = [m[1], m[2], m[3]].map(Number);
  const yoklamaSirasi = new Function("GIZLI_HER", "say", "gizli", "masa", m[4]).bind(null, GIZLI_HER), ozetSirasi = new Function("OZET_HER", "say", m[5]).bind(null, OZET_HER);
  assert.deepEqual([YOKLAMA_MS, GIZLI_HER, OZET_HER], [5000, 6, 3]);
  const say = (gizli, masa) => Array.from({ length: 24 }, (_, i) => yoklamaSirasi(i + 1, gizli, masa)).filter(Boolean).length;     // iki dakika
  assert.deepEqual([say(false, false), say(true, false), say(true, true)], [24, 4, 24], "görünür: 5 sn'de bir; gizli: 30 sn'de bir; masa penceresi seyreltilmez");
  assert.equal(Array.from({ length: 24 }, (_, i) => ozetSirasi(i)).filter(Boolean).length, 8, "özet 15 sn'de bir");
  assert.equal(ozetSirasi(0), true, "ilk yoklamada özet istenir");
  assert.match(APP, /setInterval\(\(\) => \{ if \(yoklamaSirasi\(\+\+tik, document\.hidden, MASA\)\) cek\(\); \}, YOKLAMA_MS\);/);
  assert.match(APP, /document\.addEventListener\('visibilitychange', \(\) => \{ if \(!document\.hidden && !MASA\) cek\(\); \}\);/, "sekmeye dönünce bekletmeden tazele");
  assert.match(APP, /const buTur = cekSay\+\+;/); assert.match(APP, /ozetYaz\(ul\); if \(ozetSirasi\(buTur\)\) ozetCek\(\);/);
  assert.ok(!/setInterval\(cek, 5000\)/.test(APP), "koşulsuz 5 sn'lik yoklama kalmadı");
});
