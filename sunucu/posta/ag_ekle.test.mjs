// ag_ekle.test.mjs — "Ajan ekle" penceresinin kurulum komutları (ag.js komutlar, kodGoster). S3 varsa iki komut merkezin kurulum betiğini
// indirir; panel `s3: false` bildirirse merkez ajanı dağıtamaz: README'deki elle kurulum yolu (son sürüm sayfası + kur / servis-kur) gösterilir.
// Çalıştırma: node --test sunucu/posta/ag_ekle.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const AG = readFileSync(new URL("../pi/panel/static/ag.js", import.meta.url), "utf8");
const bul = (a, b) => { const i = AG.indexOf(a), j = AG.indexOf(b, i); assert.ok(i > 0 && j > i, a); return AG.slice(i, j); };
class Oge {
  constructor(ad, sinif, metin) { this.ad = ad; this.sinif = sinif || ""; this.cocuk = metin == null ? [] : [metin]; this.oz = {}; }
  append(...l) { this.cocuk.push(...l); }
  setAttribute(a, v) { this.oz[a] = v; }
  addEventListener(t, f) { this[t] = f; }
  set textContent(v) { this.cocuk = v ? [v] : []; }
  get textContent() { return this.cocuk.map((c) => (typeof c === "string" ? c : c.textContent)).join(""); }
  hepsi(ad) { return this.cocuk.flatMap((c) => (typeof c === "string" ? [] : [...(c.ad === ad ? [c] : []), ...c.hepsi(ad)])); }
}
const el = (ad, sinif, metin) => new Oge(ad, sinif, metin);
const ekleBolum = el("div"), kopyalanan = [];
const { komutlar, kodGoster } = new Function("el", "dugmeYap", "ekleBolum", "E", "kopyala", "ekleForm", "ekleKapat", "sureYaz", "setInterval", "clearInterval",
  `"use strict";\n${bul("function komutlar(j)", "async function panoya")}\n${bul("function kodGoster(j)", "function sureYaz()")}\nreturn { komutlar, kodGoster };`)(
  el, (m) => el("button", "", m), ekleBolum, {}, (m) => kopyalanan.push(m), () => {}, () => {}, () => {}, () => 0, () => {});
const KOD = { tamam: true, kod: "7K3M9QXA", merkez: "https://maestro.ornek.com/pwa/ajan", ad: "Ofis PC", indir: "", gecerlilik: "" };
const S3LU = [
  "& ([scriptblock]::Create((irm https://maestro.ornek.com/pwa/ajan/kur.ps1))) -Kod 7K3M9QXA -Merkez https://maestro.ornek.com/pwa/ajan",
  "curl -fsSL https://maestro.ornek.com/pwa/ajan/kur.sh | sudo sh -s -- --kod 7K3M9QXA --merkez https://maestro.ornek.com/pwa/ajan"];
const SAYFA = "https://github.com/ubden/maestro/releases/latest";

test("S3 varsa (ya da alanı bilmeyen eski panelde) pencere bugünkü gibi: iki komut ve açıklama birebir", () => {
  for (const j of [{ ...KOD, s3: true }, KOD]) {
    assert.deepEqual(komutlar(j).map((k) => [k.baslik, k.metin]), [["Windows · Yönetici olarak açılmış PowerShell", S3LU[0]], ["Linux (Raspberry dahil) · terminal", S3LU[1]]]);
    kodGoster(j);
    assert.deepEqual(ekleBolum.hepsi("pre").map((x) => x.textContent), S3LU);
    assert.deepEqual(ekleBolum.hepsi("p").map((x) => x.textContent), ['Komut istemciyi merkezden indirir, kurar ve bu kodla kaydeder. Windows\'ta PowerShell\'i "Yönetici olarak çalıştır" ile açın.']);
    assert.deepEqual(ekleBolum.hepsi("a"), []);
  }
});

test("S3 yoksa README'deki yol: son sürüm sayfası, kod ve merkez doldurulmuş kur / servis-kur --guncelleme-kapali", () => {
  const j = { ...KOD, s3: false, surum_sayfasi: SAYFA };
  kodGoster(j);
  const [win, linux] = ekleBolum.hepsi("pre").map((x) => x.textContent);
  assert.equal(win, ".\\maestro-ajan-istemci-<sürüm>-windows-amd64.exe kur --merkez https://maestro.ornek.com/pwa/ajan --kod 7K3M9QXA --guncelleme-kapali");
  assert.equal(linux, "chmod +x maestro-ajan-istemci-<sürüm>-linux-amd64\nsudo ./maestro-ajan-istemci-<sürüm>-linux-amd64 servis-kur --merkez https://maestro.ornek.com/pwa/ajan --kod 7K3M9QXA --kullanici \"$USER\" --guncelleme-kapali");
  assert.doesNotMatch(ekleBolum.textContent, /kur\.ps1|kur\.sh|merkezden indirir/, "merkezin sunamayacağı betik gösterilmez");
  assert.match(ekleBolum.textContent, /<sürüm> yerine/);
  assert.match(ekleBolum.textContent, /arm64/);
  const [a, ...baska] = ekleBolum.hepsi("a");
  assert.deepEqual([a.href, a.target, a.rel, baska.length], [SAYFA, "_blank", "noopener noreferrer", 0]);
  for (const d of ekleBolum.hepsi("button").filter((x) => x.textContent === "Kopyala")) d.click();
  assert.deepEqual(kopyalanan, [win, linux], "Kopyala gösterilen komutu verir");
  // README ile aynı seçenekler (ad dışında: ad kodla birlikte merkezdedir)
  const oku = readFileSync(new URL("../../README.tr.md", import.meta.url), "utf8");
  for (const [ad, k] of [["kur", win], ["servis-kur", linux.split("\n")[1]]]) {
    const satir = oku.split("\n").find((s) => new RegExp(`maestro-ajan-istemci-<sürüm>\\S+ ${ad} `).test(s));
    const sade = (s) => s.replace(/https:\S+/, "M").replace(/--kod \S+/, "--kod K").replace(/ --ad "[^"]*"/, "");
    assert.equal(sade(k), sade(satir), ad);
  }
});

test("komuta giren değerler yanıt gösterilmeden önce kalıptan geçer; sürüm sayfası da", () => {
  const f = bul("function ekleForm(not)", "function komutlar(j)");
  assert.match(f, /if \(!KOD_RE\.test\(j\.kod \|\| ''\) \|\| !ADRES_RE\.test\(j\.merkez \|\| ''\) \|\| \(j\.indir && !ADRES_RE\.test\(j\.indir\)\)\s*\|\| \(j\.s3 === false && !ADRES_RE\.test\(j\.surum_sayfasi \|\| ''\)\)\) \{[^}]*return; \}\s*kodGoster\(j\);/);
  assert.doesNotMatch(AG, /github\.com/, "dış adres konsol kodunda durmaz, panelin yanıtından gelir");
});
