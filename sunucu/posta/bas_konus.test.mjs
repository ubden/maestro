// Telefonda ve tablette bas konuş (2026-12-28): static/bas-konus.js'in saf bölümü ve konsol.js bağları.
// Çalıştırma: node --test bas_konus.test.mjs   (sunucu/posta içinde). Tarayıcıdaki akış: onizleme_duman.py bas_konus().
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { setTimeout as bekle } from "node:timers/promises";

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
  assert.match(KONSOL, /if \(o\.neden === 'etkin_uc' && BASKONUS\.giden\.has\(o\.cid\)\) basKonusGeri\(o\.cid\);/, "etkin uç reddinde söz yazı kutusuna döner");
  assert.match(KONSOL, /BASKONUS\.giden\.has\(o\.cid\)\) basKonusGeri\(o\.cid\);/, "kuyruk doluysa da");
  assert.match(KONSOL, /s\.onclose = \(\) => \{[^]{0,1100}basKonusGeri\(c\);/, "bağlantı koparsa da");
  assert.match(KONSOL, /addEventListener\('input', \(\) => \{ if \(!yazi\.value\.trim\(\)\) BASKONUS\.donen\.clear\(\);/, "kutu boşaltılınca eski kimlik unutulur: sonradan yazılan aynı söz yeni iletidir");
  assert.match(KONSOL, /if \(!ucDinleyebilir\(\)\) ucYolla\(\{ islem: 'durum', dinleyebilir: false, neden: 'telefon' \}\)/, "dinleme önceki cihaza geri verilir");
});

// Yük altında da şaşmasın diye sabit süre değil koşul beklenir.
async function dek(kosul, ne, enCok = 4000) { const son = performance.now() + enCok; while (!kosul()) { if (performance.now() > son) assert.fail("beklenen olmadı: " + ne); await bekle(2); } }

// Modülün akışı: sahte tarayıcı, gerçek zamanlayıcılar (süreler kısaltılır).
async function sahne(ayar, is) {
  Object.assign(B.BK, { KISA_MS: 15, KUYRUK_MS: 2, SON_MS: 60, BEKLE: [4, 8, 12], ...ayar.sure });
  const oge = () => { const o = { dinleyen: {}, dataset: {}, hidden: true, textContent: "", style: { setProperty() {}, removeProperty() {} }, setAttribute() {}, setPointerCapture() {},
    parca: {}, querySelector(s) { return this.parca[s] ||= oge(); }, addEventListener(t, f) { (this.dinleyen[t] ||= []).push(f); },
    olay(t, e = {}) { for (const f of this.dinleyen[t] || []) f({ button: 0, pointerId: 1, clientY: 500, preventDefault() {}, ...e }); } }; return o; };
  const iz = { durdu: 0 }, kareler = [], soketler = [], giden = [], yazi = [];
  let kareGel = null;
  const sakla = {};
  const kur = (ad, v) => { sakla[ad] = Object.getOwnPropertyDescriptor(globalThis, ad); Object.defineProperty(globalThis, ad, { value: v, configurable: true, writable: true }); };
  kur("document", oge()); kur("addEventListener", () => {});
  kur("navigator", { mediaDevices: { getUserMedia: async () => { await bekle(ayar.akisMs || 0); return { getTracks: () => [{ stop: () => iz.durdu++ }], getAudioTracks: () => [{}] }; } } });
  kur("window", { MediaStreamTrackProcessor: class { readable = { getReader: () => ({ read: () => new Promise((t) => { const v = kareler.shift(); if (v) t({ value: v }); else kareGel = (k) => t({ value: k }); }) }) }; } });
  kur("WebSocket", class { constructor() { this.readyState = 0; this.i = soketler.push(this); setTimeout(() => { if (ayar.kopuk?.(this.i)) return this.onclose?.(); this.readyState = 1; this.onopen?.(); }, 1); }
    send(m) { const j = JSON.parse(m); ayar.gelen?.(j, (o) => setTimeout(() => this.onmessage?.({ data: JSON.stringify(o) }), 1), this); } close() {} });
  const kare = () => { const k = { numberOfFrames: 1600, sampleRate: 16000, copyTo: (f) => f.fill(0.1), close() {} }; if (kareGel) { const g = kareGel; kareGel = null; g(k); } else kareler.push(k); };
  const dugme = oge(), panel = oge();
  const m = B.basKonusKur({ dugme, panel, acik: () => true, engel: () => "", basla() {}, basili: () => { iz.basili = (iz.basili || 0) + 1; }, bitti() {}, token: async () => "t", mikId: () => "",
    gonder: async (x) => { giden.push(x); return true; }, yaziyaKoy: (x) => yazi.push(x) });
  try { await is({ dugme, panel, m, iz, kare, soketler, giden, yazi }); } finally { for (const [ad, t] of Object.entries(sakla)) if (t) Object.defineProperty(globalThis, ad, t); else delete globalThis[ad]; }
}

test("mikrofon: ses karesi gelmeden bırakılınca ve betikle tıklanınca açık kalmaz", async () => {
  await sahne({}, async ({ dugme, iz, giden }) => {
    dugme.olay("pointerdown"); await dek(() => iz.basili, "basılı"); await bekle(5); dugme.olay("pointerup"); await dek(() => iz.durdu, "mikrofon kapanışı");
    assert.equal(iz.durdu, 1, "akış geldi, kare gelmedi: iz durdurulur");
    dugme.olay("click", { detail: 0, isTrusted: false }); await bekle(20);
    assert.equal(iz.durdu, 1); assert.notEqual(dugme.dataset.bk, "hazirlik", "click() mikrofon açmaz");
    assert.deepEqual(giden, []);
  });
  await sahne({ akisMs: 400 }, async ({ dugme, iz }) => {
    dugme.olay("pointerdown"); await dek(() => iz.basili, "basılı"); dugme.olay("pointerup"); assert.equal(iz.durdu, 0, "akış daha gelmedi"); await dek(() => iz.durdu, "geç gelen akışın kapanışı");
    assert.equal(iz.durdu, 1, "izin geç geldi: akış gelir gelmez kapanır");
  });
});

test("kopan tanıma bağlantısı beklemeyle yeniden kurulur, söz tam gider", async () => {
  let ses = 0;
  await sahne({ kopuk: (i) => i <= 3, gelen: (j, yolla) => { if (j.commit) yolla({ message_type: "committed_transcript", text: "tam söz" }); else ses++; } }, async ({ dugme, kare, giden, yazi, soketler }) => {
    dugme.olay("pointerdown"); await bekle(2); for (let i = 0; i < 4; i++) { kare(); await bekle(1); }
    await dek(() => ses >= 4, "bellekteki sesin yeniden gidişi"); dugme.olay("pointerup"); await dek(() => giden.length || yazi.length, "sonuç");
    assert.equal(soketler.length, 4); assert.ok(ses >= 4, "bellekteki ses yeniden gider: " + ses);
    assert.deepEqual([giden, yazi], [["tam söz"], []]);
  });
});

test("son döküm gelmezse yarım söz gönderilmez, yazı kutusuna düşer", async () => {
  await sahne({ gelen: (j, yolla) => { if (!j.commit) yolla({ message_type: "partial_transcript", text: "Ali'ye teklifi gönder" }); } }, async ({ dugme, panel, kare, giden, yazi, iz }) => {
    dugme.olay("pointerdown"); await dek(() => iz.basili, "basılı"); kare(); await dek(() => panel.parca['[data-bk="metin"]']?.textContent, "kısmi döküm"); dugme.olay("pointerup"); await dek(() => giden.length || yazi.length, "sonuç");
    assert.deepEqual([giden, yazi], [[], ["Ali'ye teklifi gönder"]]);
    assert.equal(iz.durdu, 1);
  });
});

test("tanıma hatasında kısmi döküm komut olarak gitmez: yeniden denenir, olmazsa yazı kutusuna düşer", async () => {
  const kismi = (j, yolla, w) => { if (!j.commit) yolla({ message_type: "partial_transcript", text: "Ali'ye teklifi gönder" }); };
  for (const kurtul of [true, false]) {
    let kesin = 0;
    await sahne({ sure: { SON_MS: 400 }, gelen: (j, yolla) => {
      if (!j.commit) return kismi(j, yolla);
      if (kurtul && ++kesin === 2) return yolla({ message_type: "committed_transcript", text: "Ali'ye teklifi gönderme" });
      yolla({ message_type: "rate_limited", error: "yoğun" });
    } }, async ({ dugme, panel, kare, giden, yazi }) => {
      dugme.olay("pointerdown"); await bekle(20); kare(); await dek(() => panel.parca['[data-bk="metin"]']?.textContent, "kısmi döküm");
      dugme.olay("pointerup"); await dek(() => giden.length || yazi.length, "sonuç");
      assert.deepEqual([giden, yazi], kurtul ? [["Ali'ye teklifi gönderme"], []] : [[], ["Ali'ye teklifi gönder"]]);
    });
  }
});

test("art arda iki basış: düşen ilk sözün uyarısı ikincisi bitince görünür", async () => {
  await sahne({ sure: { SON_MS: 120 }, gelen: (j, yolla, w) => { if (j.commit && w.i === 2) yolla({ message_type: "committed_transcript", text: "ikinci söz" }); } }, async ({ dugme, panel, iz, kare, giden }) => {
    dugme.olay("pointerdown"); await dek(() => iz.basili === 1, "ilk basış"); kare(); await bekle(5); dugme.olay("pointerup"); await bekle(10);
    dugme.olay("pointerdown"); await dek(() => iz.basili === 2, "ikinci basış"); kare(); await bekle(250);
    assert.notEqual(panel.dataset.durum, "ipucu", "konuşurken uyarı araya girmez");
    dugme.olay("pointerup"); await dek(() => giden.length, "ikinci söz");
    await dek(() => /Önceki söz: .*çevrilemedi/.test(panel.parca['[data-bk="durum"]'].textContent), "geciken uyarı");
    assert.deepEqual(giden, ["ikinci söz"]);
  });
});

test("sayfa ve stil: düğme basılı tutmaya uygun, döküm paneli yerleşimi kaydırmaz, Enter telefonda yeni satır", () => {
  for (const ad of ["durum", "sure", "metin", "ipucu"]) assert.match(HTML, new RegExp(`id="bkPanel"[^]*data-bk="${ad}"[^]*</form>`), ad);
  assert.match(HTML, /<span class="mik-yazi">Basılı tutup konuşun<\/span>/);
  assert.match(HTML, /id="aBasKonusSatir" hidden/, "ayar satırı yalnız dokunmatikte görünür");
  assert.match(CSS, /html\[data-bas-konus\] #giris #mik\{touch-action:none;user-select:none;-webkit-user-select:none;-webkit-touch-callout:none/);
  assert.match(CSS, /\.bk-panel\{position:absolute;/);
  assert.match(KONSOL, /e\.key === 'Enter' && !e\.shiftKey && !e\.isComposing && \(!TELEFON \|\| e\.ctrlKey \|\| e\.metaKey\)/);
});
