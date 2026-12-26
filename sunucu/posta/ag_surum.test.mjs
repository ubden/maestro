// ag_surum.test.mjs — konsoldaki "Ajanlar" penceresinin sürüm rozeti (ag.js SURUM-SAF bölümü): merkezin güncelleme
// durumundan (bilgi.guncelleme + /yerel/surum bildirimi) rozet. guncellemeSutunu, `maestro-ajan liste`'nin GÜNCELLEME
// sütunuyla (sunucu/komut/guncelle.go guncellemeSutunu) birebir aynı metni vermeli; tablo o işlevin dallarından yazıldı.
// Çalıştırma: node --test sunucu/posta/ag_surum.test.mjs   (test_panel_ag.py, node varsa bunu da koşar)
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const AG = readFileSync(new URL("../pi/panel/static/ag.js", import.meta.url), "utf8");

function safBolum() {
  const bas = AG.indexOf("// SURUM-SAF-BAS"), son = AG.indexOf("// SURUM-SAF-SON");
  assert.ok(bas > 0 && son > bas, "ag.js'te SURUM-SAF işaretleri bulunamadı");
  const kod = AG.slice(AG.indexOf("\n", bas) + 1, son);
  assert.doesNotMatch(kod, /\b(document|window|fetch|D\.|innerHTML)\b/, "saf bölüm tarayıcıya ya da sayfa durumuna dokunmamalı");
  return new Function(`"use strict";\n${kod}\nreturn { guncellemeSutunu, surumRozeti };`)();
}
const { guncellemeSutunu, surumRozeti } = safBolum();

const B = { var: true, surum: "0.4.4", sira: 7 };
const ajan = (surum, g, ek = {}) => ({ id: "aj_0123456789ab", ad: "Ana PC", surum, cevrimici: true, durum: "etkin", bilgi: g === undefined ? {} : { guncelleme: g }, ...ek });

// [açıklama, ajan, bildirim, GÜNCELLEME sütunu (Go ile aynı), rozet rengi, rozet metni, neden]
const TABLO = [
  ["güncel", ajan("0.4.4", { kip: "servis", durum: "guncel" }), B, "güncel", "yesil", "güncel", ""],
  ["güncel, eski ajan (guncelleme alanı yok)", ajan("0.4.4"), B, "güncel", "yesil", "güncel", ""],
  ["sürüm aynı, son denetimde hata kalmış: sütun güncel der", ajan("0.4.4", { kip: "servis", durum: "hata", son_hata: "S3'e ulaşılamadı" }), B, "güncel", "yesil", "güncel", ""],
  ["onay bekliyor", ajan("0.4.4", { kip: "servis", durum: "onay_bekliyor" }), B, "onay bekliyor", "sari", "onay bekliyor", ""],
  ["güncelleniyor", ajan("0.4.3", { kip: "servis", durum: "uygulaniyor", hedef_surum: "0.4.4" }), B, "→ 0.4.4", "sari", "güncelleniyor → 0.4.4", ""],
  ["ertelendi", ajan("0.4.3", { kip: "servis", durum: "ertelendi" }), B, "→ 0.4.4 (ertelendi)", "sari", "güncelleniyor → 0.4.4 (ertelendi)", ""],
  ["elle kur (eski ajan)", ajan("0.3.0"), B, "→ 0.4.4 (elle kur)", "sari", "güncelleme var → 0.4.4 (elle kur)", ""],
  ["konsol kipi", ajan("0.4.3", { kip: "konsol", durum: "var" }), B, "→ 0.4.4 (konsol kipi)", "sari", "güncelleme var → 0.4.4 (konsol kipi)", ""],
  ["geri alındı", ajan("0.4.3", { kip: "servis", durum: "geri_alindi", son_hata: "sağlık denetimi geçmedi" }), B, "→ 0.4.4 (geri_alindi)", "kirmizi",
    "güncelleme başarısız → 0.4.4 (geri alındı)", "sağlık denetimi geçmedi"],
  ["reddedildi", ajan("0.4.3", { kip: "servis", durum: "reddedildi", son_hata: "imza doğrulanmadı" }), B, "→ 0.4.4 (reddedildi)", "kirmizi",
    "güncelleme başarısız → 0.4.4 (reddedildi)", "imza doğrulanmadı"],
  ["hata", ajan("0.4.3", { kip: "servis", durum: "hata", son_hata: "indirilemedi" }), B, "→ 0.4.4 (hata)", "kirmizi", "güncelleme başarısız → 0.4.4 (hata)", "indirilemedi"],
  ["güncelleme kapalı", ajan("0.4.3", { kip: "servis", kapali: true, durum: "kapali" }), B, "kapalı", "gri", "güncelleme kapalı", ""],
  ["çevrimdışı", ajan("0.4.3", { kip: "servis", durum: "guncel" }, { cevrimici: false }), B, "→ 0.4.4", "gri", "çevrimdışı (son sürüm 0.4.3)", ""],
  ["çevrimdışı ve geri alınmış: hata öne çıkar", ajan("0.4.3", { kip: "servis", durum: "geri_alindi", son_hata: "x" }, { cevrimici: false }), B, "→ 0.4.4 (geri_alindi)",
    "kirmizi", "güncelleme başarısız → 0.4.4 (geri alındı) · çevrimdışı", "x"],
  ["iptal", ajan("0.4.1", undefined, { cevrimici: false, durum: "iptal" }), B, "→ 0.4.4 (elle kur)", "gri", "iptal · son sürüm 0.4.1", ""],
  ["bildirim yok, durum yok", ajan("0.4.3"), { var: false, hata: "imza tutmuyor" }, "-", "gri", "güncelleme durumu yok", ""],
  ["bildirim yok, ajan güncel diyor", ajan("0.4.3", { kip: "servis", durum: "guncel" }), null, "guncel", "yesil", "güncel", ""],
  ["bildirim yok, ajan hata", ajan("0.4.3", { kip: "servis", durum: "hata", son_hata: "bildirim alınamadı" }), null, "hata", "kirmizi", "güncelleme başarısız (hata)", "bildirim alınamadı"],
  ["bildirim yok, onay bekliyor", ajan("0.4.4", { kip: "servis", durum: "onay_bekliyor" }), undefined, "onay_bekliyor", "sari", "onay bekliyor", ""],
  ["bildirim yok, uygulanıyor", ajan("0.4.3", { kip: "servis", durum: "uygulaniyor" }), null, "uygulaniyor", "sari", "güncelleniyor", ""],
  // televizyon uygulaması (2026-12-02): sürümü ayrı akış, "güncelleme var" denmez
  ["televizyon uygulaması", { ...ajan("tv-0.1.0"), bilgi: { os: "android", android: { uygulama: "0.1.0" } } }, { var: true, surum: "0.7.18" },
    "ayrı (tv kur)", "gri", "uygulama tv-0.1.0 · ayrı güncellenir (tv kur)", ""],
  ["televizyon uygulaması (yalnız sürüm öneki)", ajan("tv-0.1.1"), B, "ayrı (tv kur)", "gri", "uygulama tv-0.1.1 · ayrı güncellenir (tv kur)", ""],
  ["televizyon uygulaması çevrimdışı", { ...ajan("tv-0.1.0", undefined, { cevrimici: false }), bilgi: { os: "android" } }, B, "ayrı (tv kur)", "gri",
    "çevrimdışı (son sürüm tv-0.1.0)", ""],
];

test("GÜNCELLEME sütunu ve rozet: her güncelleme durumu için tablo", () => {
  for (const [ad, a, b, sutun, renk, metin, neden] of TABLO) {
    assert.equal(guncellemeSutunu(a, b), sutun, ad + " (sütun)");
    assert.deepEqual(surumRozeti(a, b), { renk, metin, neden }, ad + " (rozet)");
  }
});

test("bütün durum adları kapsanıyor (protokol/asama4.go)", () => {
  const durumlar = ["guncel", "uygulaniyor", "ertelendi", "var", "kapali", "reddedildi", "hata", "onay_bekliyor", "geri_alindi"];
  for (const d of durumlar) {
    for (const b of [B, null]) {
      for (const surum of ["0.4.4", "0.4.3"]) {
        const r = surumRozeti(ajan(surum, { kip: "servis", durum: d, kapali: d === "kapali" }), b);
        assert.ok(["yesil", "sari", "gri", "kirmizi"].includes(r.renk), `${d}/${surum}/${!!b}: ${r.renk}`);
        assert.ok(r.metin && !r.metin.includes("undefined"), `${d}/${surum}/${!!b}: ${r.metin}`);
      }
    }
  }
});

test("metin yalnız textContent ile yazılır (ag.js sürüm bölümleri)", () => {
  const bas = AG.indexOf("function surumlerYaz"), son = AG.indexOf("function ciz()");
  assert.ok(bas > 0 && son > bas);
  assert.doesNotMatch(AG.slice(bas, son), /innerHTML|insertAdjacentHTML|outerHTML/);
  const kart = AG.slice(AG.indexOf("const rz = surumRozeti"), AG.indexOf("const kilit = durum"));
  assert.match(kart, /textContent/);
  assert.doesNotMatch(kart, /innerHTML/);
});
