// ag_kisayol.test.mjs — konsoldaki ajan kartının "Kısayollar" satırı (ag.js KISAYOL-SAF bölümü): düğme tablosu, yeteneğe
// göre süzme ve sonuç metni. Tablodaki adlar panelin kabul ettikleriyle (panel.py AG_KISAYOL) aynı olmalı.
// Çalıştırma: node --test sunucu/posta/ag_kisayol.test.mjs   (test_panel_ag.py, node varsa bunu da koşar)
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const AG = readFileSync(new URL("../pi/panel/static/ag.js", import.meta.url), "utf8");
const PANEL = readFileSync(new URL("../pi/panel/panel.py", import.meta.url), "utf8");

function safBolum() {
  const bas = AG.indexOf("// KISAYOL-SAF-BAS"), son = AG.indexOf("// KISAYOL-SAF-SON");
  assert.ok(bas > 0 && son > bas, "ag.js'te KISAYOL-SAF işaretleri bulunamadı");
  const kod = AG.slice(AG.indexOf("\n", bas) + 1, son);
  assert.doesNotMatch(kod, /\b(document|window|fetch|D\.|innerHTML|localStorage)\b/, "saf bölüm tarayıcıya ya da sayfa durumuna dokunmamalı");
  return new Function(`"use strict";\n${kod}\nreturn { KISAYOLLAR, kisayolDugmeleri, kisayolSonucMetni };`)();
}
const { KISAYOLLAR, kisayolDugmeleri, kisayolSonucMetni } = safBolum();

const ajan = (yetenekler, ek = {}) => ({ id: "aj_0123456789ab", ad: "Ana PC", cevrimici: true, durum: "etkin", bilgi: { os: "windows", yetenekler }, ...ek });
const YENI = ["kabuk", "oturum", "ekran", "pencere", "girdi", "kisayol"];

test("tablo panelin izin listesiyle aynı", () => {
  const blok = PANEL.slice(PANEL.indexOf("AG_KISAYOL = {"), PANEL.indexOf("}\nAG_KISAYOL_ARALIK"));
  const panelAdlari = [...blok.matchAll(/^\s+"([a-z_]+)": \(/gm)].map((m) => m[1]);
  assert.deepEqual(KISAYOLLAR.map((k) => k.ad), panelAdlari);
  for (const k of KISAYOLLAR) {
    assert.ok(k.etiket && k.ipucu, k.ad);
    assert.match(blok, new RegExp(`"${k.ad}": \\("[a-z_]+", [^\\n]*"${k.yetenek}"\\)`), "aynı yetenek: " + k.ad);
  }
  assert.ok(["kilitle", "ekran_goruntusu", "masaustu_goster", "medya_oynat_duraklat", "ses_kis", "ses_ac", "ses_sessiz", "uygulama_degistir", "ekran_kapat"]
    .every((a) => KISAYOLLAR.some((k) => k.ad === a)));
});

test("düğmeler yalnız yeteneği bildiren çevrimiçi ajanda", () => {
  assert.equal(kisayolDugmeleri(ajan(YENI)).length, KISAYOLLAR.length);
  assert.deepEqual(kisayolDugmeleri(ajan(["kabuk", "oturum"])), [], "eski Windows ajanı (kisayol yok)");
  assert.deepEqual(kisayolDugmeleri(ajan(["kabuk", "dosya"], { bilgi: { os: "linux", yetenekler: ["kabuk", "dosya"] } })), [], "Linux");
  assert.deepEqual(kisayolDugmeleri(ajan(YENI, { cevrimici: false })), [], "çevrimdışı");
  assert.deepEqual(kisayolDugmeleri(ajan(YENI, { durum: "iptal" })), [], "iptal");
  assert.deepEqual(kisayolDugmeleri(null), []);
  assert.deepEqual(kisayolDugmeleri({ cevrimici: true }), [], "bilgisi olmayan ajan");
  const ekransiz = kisayolDugmeleri(ajan(["oturum", "kisayol"])).map((k) => k.ad);
  assert.ok(!ekransiz.includes("ekran_goruntusu") && ekransiz.includes("kilitle") && ekransiz.includes("ses_ac"));
  const kilitsiz = kisayolDugmeleri(ajan(["kisayol", "ekran"])).map((k) => k.ad);
  assert.ok(!kilitsiz.includes("kilitle") && kilitsiz.includes("ekran_goruntusu"));
});

test("sonuç metni", () => {
  const ok = (ad, sonuc) => kisayolSonucMetni(ad, { tamam: true, kisayol: ad, sonuc });
  assert.deepEqual(ok("ses_ac", { ad: "ses_ac", yontem: "api", ses: { seviye: 42, sessiz: false } }), { durum: "tamam", metin: "Ses: 42" });
  assert.deepEqual(ok("ses_sessiz", { yontem: "api", ses: { seviye: 42, sessiz: true } }), { durum: "tamam", metin: "Ses: sessiz (42)" });
  assert.deepEqual(ok("kilitle", {}), { durum: "tamam", metin: "Oturum kilitlendi." });
  assert.deepEqual(ok("ekran_goruntusu", { genislik: 1920, yukseklik: 540, boyut: 412000, monitor_sayisi: 2 }),
    { durum: "tamam", metin: "Ekran görüntüsü: 1920×540 · 402 KB · 2 monitör" });
  assert.deepEqual(ok("ekran_goruntusu", { genislik: 1280, yukseklik: 720, boyut: 2097152, monitor_sayisi: 1 }), { durum: "tamam", metin: "Ekran görüntüsü: 1280×720 · 2.0 MB" });
  assert.deepEqual(ok("medya_oynat_duraklat", { yontem: "tus" }), { durum: "tamam", metin: "Oynat/duraklat: tamam (tuş)" });
  assert.deepEqual(ok("masaustu_goster", { yontem: "api", not: "kabuk ToggleDesktop" }), { durum: "tamam", metin: "Masaüstü: tamam · kabuk ToggleDesktop" });
  assert.deepEqual(kisayolSonucMetni("ses_ac", { tamam: false, kod: "hiz_siniri", neden: "çok sık; 2 sn sonra" }), { durum: "hata", metin: "Ses +: Çok sık; biraz bekleyin." });
  assert.deepEqual(kisayolSonucMetni("kilitle", { tamam: false, neden: "merkez yanıt vermiyor" }), { durum: "hata", metin: "Kilitle: merkez yanıt vermiyor" });
  assert.deepEqual(kisayolSonucMetni("ekran_kapat", null), { durum: "hata", metin: "Ekranı kapat: yapılamadı" });
  assert.deepEqual(kisayolSonucMetni("bilinmeyen", { tamam: false }), { durum: "hata", metin: "bilinmeyen: yapılamadı" });
});
