// Telefonda ve tablette bas konuş (2026-12-28): static/bas-konus.js'in saf bölümü ve konsol.js bağları.
// Çalıştırma: node --test bas_konus.test.mjs   (sunucu/posta içinde). Tarayıcıdaki akış: onizleme_duman.py bas_konus().
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const oku = (ad) => readFileSync(new URL("../pi/panel/static/" + ad, import.meta.url), "utf8");
const KAYNAK = oku("bas-konus.js"), KONSOL = oku("konsol.js"), HTML = oku("index.html"), CSS = oku("ayarlar.css");
const B = await import("data:text/javascript," + encodeURIComponent(KAYNAK));

test("bırakma kararı: kısa dokunuş göndermez, iptal her şeyden önce gelir, kesilen söz yazıya düşer", () => {
  const k = (x) => B.birakKarari({ sure: 1500, kare: true, iptal: false, kesildi: false, ...x });
  assert.equal(k({}), "gonder");
  assert.equal(k({ sure: B.BK.KISA_MS - 1 }), "kisa");
  assert.equal(k({ sure: B.BK.KISA_MS }), "gonder");
  assert.equal(k({ iptal: true }), "iptal");
  assert.equal(k({ iptal: true, kesildi: true }), "iptal");
  assert.equal(k({ kesildi: true }), "yaz", "arama gelmesi, ekranın kapanması: söz kaybolmaz ama kendiliğinden gitmez");
  assert.equal(k({ kare: false }), "hazir", "izin penceresi beklenirken bırakıldı");
  assert.equal(k({ kare: false, sure: 100 }), "kisa");
});

test("indirgeyici: 48, 44,1 ve 8 kHz'den 16 kHz'e süre korunur; parça sınırı sonucu değiştirmez", () => {
  for (const hiz of [48000, 44100, 16000, 8000]) {
    const ses = Float32Array.from({ length: hiz }, (_, i) => Math.sin(i / 40) * 0.5);
    const tek = B.indirgeyici(hiz)(ses);
    assert.ok(Math.abs(tek.length - 16000) <= 1, `${hiz}: ${tek.length}`);
    const parcali = B.indirgeyici(hiz), l = [];
    for (let i = 0; i < ses.length; i += 128) l.push(...parcali(ses.subarray(i, i + 128)));
    assert.deepEqual(l, [...tek], hiz + ": 128 örneklik karelerle aynı sonuç");
  }
  const taskin = B.indirgeyici(16000)(Float32Array.of(2, -2));
  assert.deepEqual([...taskin], [32767, -32768], "taşan örnek kırpılır");
});

test("döküm birleştirme ve süre yazısı", () => {
  assert.equal(B.metinBirlestir(["Yarın saat onda", " "], "toplantı kur "), "Yarın saat onda toplantı kur");
  assert.equal(B.metinBirlestir([], ""), "");
  assert.equal(B.sureYazi(0), "0:00");
  assert.equal(B.sureYazi(65400), "1:05");
});

test("konsol bağları: yalnız dokunmatik cihaz, sürekli dinleme orada kapalı, söz bas_konus ile gider", () => {
  assert.match(KONSOL, /const DOKUNMATIK = !MASA && matchMedia\('\(pointer: coarse\)'\)\.matches;/);
  assert.match(KONSOL, /const basKonusAcik = \(\) => DOKUNMATIK && sakla\('maestro\.basKonus'\) !== '0';/, "varsayılan açık, ayardan kapanır");
  assert.match(KONSOL, /const surekliIstiyor = \(\) => !basKonusAcik\(\) && /);
  assert.match(KONSOL, /async function konusmaAc\(\) \{\n  if \([^\n]*\|\| basKonusAcik\(\)\) return;/, "mikrofonu yalnız basılı düğme açar");
  assert.match(KONSOL, /bas_konus: ek && ek\.basKonus \? true : undefined/);
  assert.match(KONSOL, /BASKONUS\.metin && o\.neden === 'etkin_uc'\) \{ yaziyaKoy\(BASKONUS\.metin\)/, "etkin uç reddinde söz yazıya döner");
  assert.match(KONSOL, /ucYolla\(\{ islem: 'durum', dinleyebilir: false, neden: 'bas_konus' \}\)/, "dinleme önceki cihaza geri verilir");
});

test("sayfa ve stil: düğme basılı tutmaya uygun, döküm paneli yerleşimi kaydırmaz, Enter telefonda yeni satır", () => {
  for (const ad of ["durum", "sure", "metin", "ipucu"]) assert.match(HTML, new RegExp(`id="bkPanel"[^]*data-bk="${ad}"[^]*</form>`), ad);
  assert.match(HTML, /<span class="mik-yazi">Basılı tutup konuşun<\/span>/);
  assert.match(HTML, /id="aBasKonusSatir" hidden/, "ayar satırı yalnız dokunmatikte görünür");
  assert.match(CSS, /html\[data-bas-konus\] #giris #mik\{touch-action:none;user-select:none;-webkit-user-select:none;-webkit-touch-callout:none/);
  assert.match(CSS, /\.bk-panel\{position:absolute;/);
  assert.match(KONSOL, /e\.key === 'Enter' && !e\.shiftKey && !e\.isComposing && \(!TELEFON \|\| e\.ctrlKey \|\| e\.metaKey\)/);
});
