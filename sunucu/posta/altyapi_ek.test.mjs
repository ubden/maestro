// altyapi_ek.test.mjs — kenar çubuğu "Altyapı" listesinin üç satırı (2026-12-13): app.js'in ALTYAPI-EK-SAF bölümü (yasYazi,
// altyapiEkSatirlari). Panelin /api/durum alanları ortak / kanarya / pi_kodu → satır metni + durum sınıfı + ipucu. Sunucu tarafı
// (dosya okuma, sızıntı, masa) test_panel_arayuz_bilgi.py'de.
// Çalıştırma: node --test sunucu/posta/altyapi_ek.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const APP = readFileSync(new URL("../pi/panel/static/app.js", import.meta.url), "utf8");
const i = APP.indexOf("// ALTYAPI-EK-SAF-BAS"), j = APP.indexOf("// ALTYAPI-EK-SAF-SON");
assert.ok(i > 0 && j > i, "app.js'te ALTYAPI-EK-SAF işaretleri bulunamadı");
const kod = APP.slice(APP.indexOf("\n", i) + 1, j);
assert.doesNotMatch(kod, /\b(document|window|fetch|localStorage|innerHTML|export)\b/, "saf bölüm sayfaya dokunmamalı");
const { yasYazi, altyapiEkSatirlari, istegeBagliSatirlar, yedekSatiri, takasSatiri } = new Function(`"use strict";\n${kod}\nreturn { yasYazi, altyapiEkSatirlari, istegeBagliSatirlar, yedekSatiri, takasSatiri };`)();
const kisa = (d) => altyapiEkSatirlari(d).map((s) => [s.ad, s.deger, s.sinif]);

test("yaş yazısı", () => {
  assert.deepEqual([0, 59, 60, 3599, 3600, 86399, 86400, 200000].map(yasYazi),
    ["az önce", "az önce", "1 dk önce", "59 dk önce", "1 sa önce", "23 sa önce", "1 gün önce", "2 gün önce"]);
  for (const x of [undefined, null, "5", -1, NaN, Infinity]) assert.equal(yasYazi(x), "", String(x));
});

test("alan yok, bozuk ya da tanınmaz: üç satır da 'bilinmiyor' (soluk); sayfa kırılmaz", () => {
  const B = [["Ortak", "bilinmiyor", "soluk"], ["Kanarya", "bilinmiyor", "soluk"], ["Pi kodu", "bilinmiyor", "soluk"]];
  for (const d of [undefined, null, {}, { ortak: 5, kanarya: "x", pi_kodu: [] }, { ortak: { durum: "?" }, kanarya: { durum: "bilinmiyor" }, pi_kodu: { durum: "bilinmiyor" } },
    { kanarya: { durum: "tamam" } }, { kanarya: { durum: "dusen", gecen: "1", toplam: 2 } }])
    assert.deepEqual(kisa(d), B, JSON.stringify(d));
});

test("Ortak satırı: tamam, eski, ulaşılamıyor", () => {
  assert.deepEqual(kisa({ ortak: { durum: "tamam", yas_sn: 20 } })[0], ["Ortak", "az önce", "iyi"]);
  assert.deepEqual(kisa({ ortak: { durum: "eski", yas_sn: 900 } })[0], ["Ortak", "15 dk önce", "uyari"]);
  assert.deepEqual(kisa({ ortak: { durum: "ulasilamiyor", yas_sn: 7200 } })[0], ["Ortak", "ulaşılamıyor", "kotu"]);
  assert.match(altyapiEkSatirlari({ ortak: { durum: "ulasilamiyor", yas_sn: 7200 } })[0].ipucu, /son başarılı çekim: 2 sa önce/);
  assert.match(altyapiEkSatirlari({ ortak: { durum: "ulasilamiyor" } })[0].ipucu, /son başarılı çekim: yok/);
});

test("Ortak bu kurulumda kapalıysa satır soluk 'bağlı değil': uyarı sayılmaz", () => {
  const [s] = altyapiEkSatirlari({ ortak: { durum: "kapali" } });
  assert.deepEqual([s.ad, s.deger, s.sinif], ["Ortak", "bağlı değil", "soluk"]);
  assert.match(s.ipucu, /isteğe bağlıdır/);
});

test("Kanarya satırı: güncel, düşen denetim (adıyla), eski", () => {
  assert.deepEqual(kisa({ kanarya: { durum: "tamam", gecen: 11, toplam: 11, dusen: [], yas_sn: 130 } })[1], ["Kanarya", "11/11 · 2 dk önce", "iyi"]);
  assert.deepEqual(kisa({ kanarya: { durum: "dusen", gecen: 10, toplam: 11, dusen: ["Slack dinleyicisi"], yas_sn: 30 } })[1], ["Kanarya", "10/11 · Slack dinleyicisi", "uyari"]);
  const iki = altyapiEkSatirlari({ kanarya: { durum: "dusen", gecen: 9, toplam: 11, dusen: ["Hafıza", "bilinmeyen denetim"], yas_sn: 30 } })[1];
  assert.deepEqual([iki.deger, iki.sinif], ["9/11 · Hafıza +1", "uyari"]);
  assert.equal(iki.ipucu, "Son turda düşen: Hafıza, bilinmeyen denetim (az önce)");
  assert.deepEqual(kisa({ kanarya: { durum: "eski", gecen: 11, toplam: 11, yas_sn: 7200 } })[1], ["Kanarya", "eski · 2 sa önce", "uyari"]);
});

test("Kanarya satırı: süre yetmediği için atlanan denetim düşen sayılmaz", () => {
  const yalniz = altyapiEkSatirlari({ kanarya: { durum: "atlandi", gecen: 9, toplam: 11, dusen: [], atlanan: 2, yas_sn: 30 } })[1];
  assert.deepEqual([yalniz.ad, yalniz.deger, yalniz.sinif], ["Kanarya", "9/11 · 2 denetlenemedi · az önce", "uyari"], "yalnız atlanan");
  assert.equal(yalniz.ipucu, "Son turda 2 denetim süre yetmediği için atlandı; düşen yok (az önce)");
  const ikisi = altyapiEkSatirlari({ kanarya: { durum: "dusen", gecen: 8, toplam: 11, dusen: ["Slack dinleyicisi"], atlanan: 2, yas_sn: 30 } })[1];
  assert.deepEqual([ikisi.deger, ikisi.sinif], ["8/11 · Slack dinleyicisi", "uyari"], "düşen + atlanan: değer metni değişmez");
  assert.equal(ikisi.ipucu, "Son turda düşen: Slack dinleyicisi (az önce) · 2 denetim atlandı");
  const eski = altyapiEkSatirlari({ kanarya: { durum: "dusen", gecen: 10, toplam: 11, dusen: ["Slack dinleyicisi"], yas_sn: 30 } })[1];
  assert.equal(eski.ipucu, "Son turda düşen: Slack dinleyicisi (az önce)", "eski biçim (atlanan alanı yok): ipucu aynen");
  for (const x of ["2", null, NaN, -1, 1.5, true, [2]]) {
    const d = altyapiEkSatirlari({ kanarya: { durum: "dusen", gecen: 10, toplam: 11, dusen: ["Slack dinleyicisi"], atlanan: x, yas_sn: 30 } })[1];
    assert.equal(d.ipucu, "Son turda düşen: Slack dinleyicisi (az önce)", "atlanan sayı değil: 0 sayılır (" + String(x) + ")");
    assert.equal(altyapiEkSatirlari({ kanarya: { durum: "atlandi", gecen: 9, toplam: 11, atlanan: x } })[1].deger, "9/11 · 0 denetlenemedi", String(x));
  }
  assert.deepEqual(kisa({ kanarya: { durum: "atlandi", atlanan: 2 } })[1], ["Kanarya", "bilinmiyor", "soluk"], "sayı yoksa bilinmiyor");
});

test("Pi kodu satırı: commit · son fark · yeniden başlatma", () => {
  const P = (ek) => kisa({ pi_kodu: { durum: "tamam", commit: "a833f17", fark: "guncel", bekleyen: false, hata_isareti: false, fark_yas_sn: 600, ...ek } })[2];
  assert.deepEqual(P(), ["Pi kodu", "a833f17 · güncel", "iyi"]);
  assert.deepEqual(P({ fark: "yeni_var" }), ["Pi kodu", "a833f17 · depoda yeni var", "soluk"]);
  assert.deepEqual(P({ fark: "pi_farkli" }), ["Pi kodu", "a833f17 · Pi'de farklı", "soluk"]);
  assert.deepEqual(P({ fark: "hata" }), ["Pi kodu", "a833f17 · fark alınamadı", "uyari"]);
  assert.deepEqual(P({ fark: null }), ["Pi kodu", "a833f17 · fark bakılmadı", "soluk"]);
  assert.deepEqual(P({ bekleyen: true }), ["Pi kodu", "a833f17 · güncel · yeniden başlatma bekliyor", "uyari"]);
  assert.deepEqual(P({ hata_isareti: true }), ["Pi kodu", "a833f17 · HATA durumu", "uyari"]);
  assert.deepEqual(P({ commit: null }), ["Pi kodu", "– · güncel", "iyi"]);
  assert.deepEqual(P({ commit: "<b>x</b>" }), ["Pi kodu", "– · güncel", "iyi"], "commit biçimi dışındaki metin yazılmaz");
  assert.match(altyapiEkSatirlari({ pi_kodu: { durum: "tamam", commit: "a833f17", fark: "guncel", fark_yas_sn: 600 } })[2].ipucu, /son fark: güncel \(10 dk önce\)/);
});

test("Tünel ve Terminal: hiç kurulmamışsa soluk 'kurulmadı'; kurulu olup çalışmayan eskisi gibi uyarı", () => {
  const S = (tunel, terminal) => istegeBagliSatirlar({ tunel, servis: { "maestro-terminal": terminal } });         // [ad, iyi, değer, soluk]
  assert.deepEqual(S("active", "active"), [["Tünel", true, "açık", false], ["Terminal", true, "hazır", false]]);
  assert.deepEqual(S("kurulmadi", "kurulmadi"), [["Tünel", false, "kurulmadı", true], ["Terminal", false, "kurulmadı", true]]);
  for (const [t, yazi] of [["inactive", "inactive"], ["failed", "failed"], ["activating", "activating"], ["", "kapalı"], [undefined, "kapalı"]])
    assert.deepEqual(S(t, t), [["Tünel", false, yazi, false], ["Terminal", false, "kapalı", false]], String(t));
  assert.match(APP, /for \(const s of istegeBagliSatirlar\(d\)\) satir\(ul, \.\.\.s\);\n\s*satir\(ul, 'Güç'/, "iki satır listenin başında");
  assert.match(APP, /'n' \+ \(iyi \? ' iyi' : soluk \? ' soluk' : ''\)/, "soluk satır alt çubuktaki uyarı sayısına girmez (duzen.js .n:not(.iyi):not(.soluk))");
});

test("Yedek: açılıştan beri alınmamışsa soluk, yeşil 'tamam' değil; alınmışsa zamanı, düşmüşse uyarı", () => {
  assert.deepEqual(yedekSatiri({ sonuc: "success", zaman: "Thu 2026-12-24 03:44:22 CET" }), ["Yedek", true, "2026-12-24 03:44:22 CET", false]);
  assert.deepEqual(yedekSatiri({ sonuc: "success", zaman: "Thu 2026-01-15 03:10:00 +03" }), ["Yedek", true, "2026-01-15 03:10", false]);
  for (const zaman of ["", undefined]) assert.deepEqual(yedekSatiri({ sonuc: "success", zaman }), ["Yedek", false, "açılıştan beri alınmadı", true]);
  for (const sonuc of ["exit-code", "?"]) assert.deepEqual(yedekSatiri({ sonuc, zaman: "" }), ["Yedek", false, "bekliyor", false], sonuc);
  assert.match(APP, /satir\(ul, \.\.\.yedekSatiri\(d\.yedek\)\);/);
});

test("Takas satırı: 500 MB'ı geçse de kullanılabilir bellek yeterliyse uyarı değildir", () => {
  const T = 8000;
  assert.deepEqual(takasSatiri({ toplam: T, bos: 5900, takas: 652 }), ["Takas", true, "652 MB"]);
  for (const [bos, takas, iyi] of [[100, 499, true], [100, 500, false], [1200, 500, true], [1199, 2000, false]])
    assert.equal(takasSatiri({ toplam: T, bos, takas })[1], iyi, `${bos}/${takas}`);
  assert.match(APP, /if \(d\.bellek\.takas > 0\) satir\(ul, \.\.\.takasSatiri\(d\.bellek\)\);/);
});

test("app.js: satırlar Takas'tan sonra, özetten önce; yalnız textContent", () => {
  assert.match(APP, /for \(const s of altyapiEkSatirlari\(d\)\) ekSatirYaz\(ul, s\);\n\s*ozetYaz\(ul\); if \(ozetSirasi\(buTur\)\) ozetCek\(\);/);
  const y = APP.slice(APP.indexOf("function ekSatirYaz"), APP.indexOf("// ---------- Orkestra"));
  assert.doesNotMatch(y, /innerHTML|insertAdjacentHTML|outerHTML/);
  assert.match(y, /v\.textContent = s\.deger/);
  for (const s of altyapiEkSatirlari({})) assert.ok(s.ipucu && !s.ipucu.includes("undefined"), s.ad);
});
