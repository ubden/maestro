// ag_ayrinti.test.mjs — Ajanlar penceresinin ayrıntı görünümü (ag.js AYRINTI-SAF bölümü, 2026-12-01 marka düzeni): yetenek
// grupları ve okunur adlar, liste satırının izin özeti (K/D/E), cihazın bildirdiği yerel durum ve zaman çizgisi metni.
// AYRINTI-SAF, IZIN-SAF'a dayanır: ikisi birlikte ayrı bir kapsamda çalıştırılır.
// Çalıştırma: node --test sunucu/posta/ag_ayrinti.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const AG = readFileSync(new URL("../pi/panel/static/ag.js", import.meta.url), "utf8");
function bolum(bas, son) {
  const i = AG.indexOf(bas), j = AG.indexOf(son);
  assert.ok(i > 0 && j > i, `ag.js'te ${bas} / ${son} işaretleri bulunamadı`);
  const kod = AG.slice(AG.indexOf("\n", i) + 1, j);
  assert.doesNotMatch(kod, /\b(document|window|fetch|D\.|innerHTML|localStorage)\b/, "saf bölüm tarayıcıya ya da sayfa durumuna dokunmamalı");
  return kod;
}
const { YETENEK_GRUPLARI, yetenekGruplari, izinOzeti, izinYerelDurum, olayMetni, ELLE_KALDIRMA, kaldirmaDurumu } = new Function(`"use strict";
${bolum("// IZIN-SAF-BAS", "// IZIN-SAF-SON")}
${bolum("// AYRINTI-SAF-BAS", "// AYRINTI-SAF-SON")}
return { YETENEK_GRUPLARI, yetenekGruplari, izinOzeti, izinYerelDurum, olayMetni, ELLE_KALDIRMA, kaldirmaDurumu };`)();

const windows = (ek = {}) => ({ id: "aj_0123456789ab", ad: "Ofis PC", cevrimici: true, durum: "etkin",
  bilgi: { os: "windows", yetenekler: ["kabuk", "claude", "ekran", "girdi", "kisayol", "wol", "izin"] }, ...ek });
const linux = (ek = {}) => ({ id: "aj_bbbbbbbbbbbb", ad: "Atölye Pi", cevrimici: true, durum: "etkin",
  bilgi: { os: "linux", yetenekler: ["kabuk", "tv", "tv_parcali", "masa_yerel"] }, ...ek });

test("yetenekler: sabit grup sırası, okunur adlar, boş grup yok, bilinmeyen ad Diğer'de olduğu gibi", () => {
  assert.deepEqual(YETENEK_GRUPLARI.map((g) => g.ad), ["komut", "ekran", "dosya", "ag", "tv", "ses", "diger"]);
  const g = yetenekGruplari(windows({ bilgi: { os: "windows", yetenekler: ["kisayol", "kabuk", "yeni_bir_sey", "kabuk", "izin"] } }));
  assert.deepEqual(g.map((x) => [x.ad, x.ogeler.map((o) => o.etiket)]),
    [["komut", ["Kabuk komutu"]], ["ekran", ["Kısayollar"]], ["diger", ["İzin çerçevesi", "yeni_bir_sey"]]]);
  assert.deepEqual(yetenekGruplari(linux()).map((x) => x.ad), ["komut", "tv", "ses"]);
  assert.deepEqual(yetenekGruplari({ bilgi: {} }), []);
  assert.deepEqual(yetenekGruplari(null), []);
});

test("izin özeti: harfler aynı sırada; Linux'ta D, E ve Ö uygun değil; eski merkez açık sayılır (öğretme kapalı)", () => {
  assert.deepEqual(izinOzeti(windows({ izinler: { masa: false, dinleme: true, el: false } })).map((z) => [z.harf, z.acik, z.uygun]),
    [["K", false, true], ["D", true, true], ["E", false, true], ["Ö", false, true]]);
  assert.deepEqual(izinOzeti(linux()).map((z) => [z.harf, z.acik, z.uygun]), [["K", true, true], ["D", true, false], ["E", true, false], ["Ö", false, false]]);
  assert.equal(izinOzeti(windows())[0].etiket, "Maestro'ya konuşma");
});

test("yerel durum: yalnız çevrimiçi ve bilgi.masa varken; duraklatma ve kamera ayrı yazılır", () => {
  assert.deepEqual(izinYerelDurum(linux()), { masa: "", dinleme: "", el: "", ogretme: "" });
  assert.deepEqual(izinYerelDurum(windows({ cevrimici: false, bilgi: { os: "windows", masa: { durum: "dinliyor", dinleme: true } } })), { masa: "", dinleme: "", el: "", ogretme: "" });
  const d = izinYerelDurum(windows({ bilgi: { os: "windows", masa: { durum: "dinliyor", dinleme: true, mikrofon: true } } }));
  assert.deepEqual(d, { masa: "Cihazda: dinliyor", dinleme: "Cihazda: mikrofon dinliyor", el: "Cihazda: kamera kapalı", ogretme: "" });
  const k = izinYerelDurum(windows({ bilgi: { os: "windows", masa: { durum: "pencere", kamera: true, yerel_duraklat: true } } }));
  assert.equal(k.dinleme, "Cihazda: yerelde duraklatıldı (tepsiden)");
  assert.equal(k.el, "Cihazda: kamera açık");
  assert.equal(izinYerelDurum(windows({ bilgi: { os: "windows", masa: { durum: "izin_kapali" } } })).masa, "Cihazda: merkezden kapalı");
});

test("zaman çizgisi: Türkçe büyük harf, görev sonucu, kopuş nedeni, izin özeti; renk sınıfı", () => {
  assert.deepEqual(olayMetni({ olay: "gorev_bitti", tur: "kabuk", kod: 0 }), { metin: "Görev bitti (kabuk)", tur: "iyi" });
  assert.deepEqual(olayMetni({ olay: "gorev_bitti", tur: "kabuk", kod: 2 }), { metin: "Görev bitti (kabuk): çıkış 2", tur: "hata" });
  assert.deepEqual(olayMetni({ olay: "izin_degisti", neden: "masa:kapali,el:acik" }), { metin: "İzinleri değişti (konuşma kapalı, el kontrolü açık)", tur: "" });
  assert.deepEqual(olayMetni({ olay: "ajan_beklenmedik_koptu", neden: "nabiz_yok" }), { metin: "Beklenmedik şekilde koptu (nabız gelmedi)", tur: "hata" });
  assert.equal(olayMetni({ olay: "koptu" }).tur, "uyari");
  assert.equal(olayMetni({ olay: "yeni_olay" }).metin, "Yeni_olay");
  assert.deepEqual(olayMetni(null), { metin: "", tur: "" });
});

test("kaldır ve iptal et: uzaktan yalnız çevrimiçi ve kendini_kaldir bildiren ajanda; değilse elle adımlar (2026-12-11)", () => {
  const y = ["kabuk", "kendini_kaldir"];
  assert.deepEqual(kaldirmaDurumu(windows({ bilgi: { os: "windows", yetenekler: y } })), { uzaktan: true, neden: "", metin: "", elle: ELLE_KALDIRMA.windows });
  const kapali = kaldirmaDurumu(windows({ cevrimici: false, bilgi: { os: "windows", yetenekler: y } }));
  assert.equal(kapali.uzaktan, false); assert.equal(kapali.neden, "cevrimdisi"); assert.match(kapali.metin, /çevrimdışı/);
  assert.equal(kapali.elle.kabuk, "Yönetici PowerShell");
  const eski = kaldirmaDurumu(linux({ surum: "0.7.21" }));
  assert.equal(eski.neden, "yetenek_yok"); assert.match(eski.metin, /0\.7\.21/); assert.equal(eski.elle, ELLE_KALDIRMA.linux);
  assert.equal(kaldirmaDurumu({ ...windows(), durum: "iptal" }).neden, "iptal");
  assert.equal(kaldirmaDurumu({ id: "tv_1", cevrimici: false, bilgi: { os: "android" } }).elle, null, "bilinmeyen tür için adım uydurulmaz");
  assert.equal(kaldirmaDurumu(null).uzaktan, false);
  // Elle adımlar kod istemez, sabit yolları siler; Windows servisi Stop'u kabul etmediği için devre dışı + süreç sonlandırma
  const w = ELLE_KALDIRMA.windows.satirlar.join("\n"), l = ELLE_KALDIRMA.linux.satirlar.join("\n");
  assert.ok(w.indexOf("start= disabled") < w.indexOf("Stop-Process") && w.indexOf("Stop-Process") < w.indexOf("sc.exe delete MaestroAjan"), "sıra: devre dışı → sonlandır → sil");
  for (const p of ['"Maestro Ajan (giden)"', '"Maestro Ajan (gelen)"', 'C:\\Program Files\\Maestro', 'C:\\ProgramData\\Maestro']) assert.ok(w.includes(p), p);
  for (const p of ["disable --now maestro-ajan", "/var/lib/maestro-ajan", "/usr/local/bin/maestro-ajan-istemci", "daemon-reload"]) assert.ok(l.includes(p), p);
  assert.doesNotMatch(w + l, /--kod|KOD/, "elle adımlar kod istemez");
});

test("zaman çizgisi: kaldırıldı olayı (ayrılmadıysa açıklamalı)", () => {
  assert.deepEqual(olayMetni({ olay: "kaldirildi", neden: "ayrildi" }), { metin: "Cihazdan kaldırıldı", tur: "hata" });
  assert.match(olayMetni({ olay: "kaldirildi", neden: "ayrilmadi" }).metin, /ayrılmadı; kimlik yine iptal edildi/);
  assert.deepEqual(yetenekGruplari(windows({ bilgi: { os: "windows", yetenekler: ["kendini_kaldir"] } })).map((g) => g.ogeler.map((o) => o.etiket)), [["Uzaktan kaldırma"]]);
});
