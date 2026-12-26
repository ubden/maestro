// kamera.test.mjs — kamera secimi (karanlik kamerayi atlama, ad ile kalici
// secim) ve el uzakligi ipucu (cok yakin / cok uzak) icin sentetik sinamalar.
// Calistirma: node --test ajan/el/web/kamera.test.mjs
// (Go sinamasi ajan/el/el_test.go, node varsa bunu da kosar.)

import { test } from "node:test";
import assert from "node:assert/strict";
import {
  parlaklik, ortalamaParlaklik, karanlikMi, kameraAdayi, kameraKarari, sonrakiKamera, kisaAd, KARANLIK_ESIK,
  elOlcusu, uzaklikDurumu, UzaklikIpucu, UZAKLIK, UZAKLIK_METNI,
} from "./kamera.mjs";
import { elUret } from "./sentetik.mjs";

// Kapagi kapali dizustu duzeni: harici kamera kullaniliyor,
// dizustunun kamerasi kapak kapali (simsiyah).
const DAHILI = { deviceId: "d1", label: "Integrated Camera (1234:0001)" };
const HARICI = { deviceId: "d2", label: "Ornek USB Webcam (1234:5678)" };
const IR = { deviceId: "d3", label: "Integrated IR Camera" };

test("Parlaklık: RGBA ortalaması (luma) ve ortanca; siyah kare karanlık", () => {
  const siyah = new Uint8ClampedArray(32 * 18 * 4), gri = new Uint8ClampedArray(32 * 18 * 4).fill(120);
  assert.equal(parlaklik(siyah), 0);
  assert.ok(Math.abs(parlaklik(gri) - 120) < 1e-6);
  assert.equal(ortalamaParlaklik([0, 90, 95, 100, 2]), 90, "tek siyah kare ortancayı bozmaz");
  assert.ok(Number.isNaN(ortalamaParlaklik([])));
  assert.equal(karanlikMi(3), true); assert.equal(karanlikMi(KARANLIK_ESIK + 1), false); assert.equal(karanlikMi(NaN), false);
});

test("Otomatik seçim: varsayılan (dahili, simsiyah) atlanır, harici seçilir; IR en sonda", () => {
  const { adaylar, kayitliBulundu } = kameraAdayi([IR, DAHILI, HARICI], "");
  assert.equal(kayitliBulundu, false);
  assert.deepEqual(adaylar.map(c => c.deviceId), ["d1", "d2", "d3"], "IR en sona");
  // 1) Varsayilan dahili kamera acildi: simsiyah → sonraki dene.
  let k = kameraKarari(adaylar, [{ deviceId: "d1", label: DAHILI.label, parlaklik: 1.2 }], true);
  assert.deepEqual(k, { dene: "d2" });
  // 2) Harici aydinlik: secilir, dahili atlandi diye bildirilir.
  k = kameraKarari(adaylar, [{ deviceId: "d1", label: DAHILI.label, parlaklik: 1.2 }, { deviceId: "d2", label: HARICI.label, parlaklik: 88 }], true);
  assert.equal(k.sec, "d2"); assert.equal(k.uyari, null); assert.deepEqual(k.atlanan, [DAHILI.label]);
  // 3) Ilk acilan zaten aydinliksa hemen o (yalniz bir olcum).
  k = kameraKarari(adaylar, [{ deviceId: "d2", label: HARICI.label, parlaklik: 60 }], true);
  assert.equal(k.sec, "d2");
});

test("Otomatik seçim: hepsi karanlıksa en parlağı ve 'karanlık' uyarısı; en çok 3 deneme", () => {
  const adaylar = kameraAdayi([DAHILI, HARICI, IR], "").adaylar;
  let k = kameraKarari(adaylar, [{ deviceId: "d1", parlaklik: 1 }, { deviceId: "d2", parlaklik: 7 }], true);
  assert.deepEqual(k, { dene: "d3" });
  k = kameraKarari(adaylar, [{ deviceId: "d1", parlaklik: 1 }, { deviceId: "d2", parlaklik: 7 }, { deviceId: "d3", parlaklik: 4 }], true);
  assert.equal(k.sec, "d2"); assert.equal(k.uyari, "karanlik");
  // Tek kamera, karanlik.
  k = kameraKarari([DAHILI], [{ deviceId: "d1", parlaklik: 2 }], true);
  assert.equal(k.sec, "d1"); assert.equal(k.uyari, "karanlik");
  assert.deepEqual(kameraKarari([], [], true), { sec: null, uyari: "kamera yok" });
});

test("Kayıtlı kamera: ad ile (tam ya da içeren) önce; karanlık olsa da seçilir (uyarıyla); bulunamazsa otomatik", () => {
  let r = kameraAdayi([DAHILI, HARICI], HARICI.label);
  assert.equal(r.kayitliBulundu, true); assert.equal(r.adaylar[0].deviceId, "d2");
  r = kameraAdayi([DAHILI, HARICI], "ornek usb");
  assert.equal(r.kayitliBulundu, true); assert.equal(r.adaylar[0].deviceId, "d2", "büyük/küçük harf duyarsız içerme");
  // Kayitli (bilerek secilmis) kamera karanlik: secilir, uyari.
  r = kameraAdayi([DAHILI, HARICI], DAHILI.label);
  const k = kameraKarari(r.adaylar, [{ deviceId: "d1", parlaklik: 0.5 }], false);
  assert.equal(k.sec, "d1"); assert.equal(k.uyari, "karanlik");
  // Bulunamayan ad (kamera cikarildi): otomatik sira.
  r = kameraAdayi([DAHILI, HARICI], "Başka Kamera");
  assert.equal(r.kayitliBulundu, false); assert.equal(r.adaylar.length, 2);
});

test("Halka 'Kamera' dilimi: otomatik → kameralar → otomatik; kısa ad", () => {
  const l = [DAHILI, HARICI];
  assert.equal(sonrakiKamera(l, ""), DAHILI.label);
  assert.equal(sonrakiKamera(l, DAHILI.label), HARICI.label);
  assert.equal(sonrakiKamera(l, HARICI.label), "");
  assert.equal(sonrakiKamera(l, "çıkarılmış kamera"), "");
  assert.equal(sonrakiKamera([], ""), "");
  assert.equal(kisaAd(HARICI.label), "Ornek USB Webcam");
  assert.ok(kisaAd("Çok çok uzun bir kamera adı burada", 12).length <= 12);
});

// ------------------------------------------------------------ uzaklik
// olcekPx: cm basina kamera pikseli (sentetik el: bilek–orta kok 8,6 cm).
// ~11: 40-70 cm (olcu ~95 px = 0,26 H); ~32: ~15 cm (olcu ~275 px); ~3: ~2 m.
const el = (olcekPx, capa = { x: 0.5, y: 0.5 }) => elUret({ poz: "acik", olcekPx, capa });

test("Uzaklık durumu: 40-70 cm uygun; 10-15 cm yakın (kadrajı kaplar/taşar); ~2 m uzak", () => {
  const uygun = elOlcusu(el(11)), yakin = elOlcusu(el(32)), uzak = elOlcusu(el(3));
  assert.equal(uzaklikDurumu(uygun), null, JSON.stringify(uygun));
  assert.equal(uzaklikDurumu(yakin), "yakin", JSON.stringify(yakin));
  assert.equal(uzaklikDurumu(uzak), "uzak", JSON.stringify(uzak));
  // Orta boy ama kadraj kenarindan tasan el (yakinda kenara kayan): yakin.
  const tasan = elOlcusu(el(20, { x: 0.93, y: 0.5 }));
  assert.ok(tasan.tasma >= UZAKLIK.tasma); assert.equal(uzaklikDurumu(tasan), "yakin");
  // Uygun uzaklikta kenara yakin ama tasmayan el: ipucu yok (kavrama zaten var).
  assert.equal(uzaklikDurumu(elOlcusu(el(11, { x: 0.8, y: 0.5 }))), null);
  assert.equal(elOlcusu({ lm: [] }), null);
});

function kos(kareler) {
  const u = new UzaklikIpucu(), cik = [];
  for (const [t, o] of kareler) { const d = u.adim(t, o); if (d) cik.push([t, d]); }
  return cik;
}
const dizi = (t0, ms, o, adim = 33) => { const l = []; for (let t = t0; t < t0 + ms; t += adim) l.push([t, o]); return l; };

test("Uzaklık ipucu: yakın 1,2 sn sürünce bir kez; uzak 1,5 sn sürünce; kısa süreli yok; 15 sn'de bir", () => {
  const yakin = elOlcusu(el(32)), uygun = elOlcusu(el(11)), uzak = elOlcusu(el(3));
  // Olumlu: 2 sn yakin → bir ipucu (~1,2 sn'de).
  let c = kos(dizi(0, 2000, yakin));
  assert.equal(c.length, 1); assert.equal(c[0][1], "yakin"); assert.ok(c[0][0] >= UZAKLIK.YAKIN_MS && c[0][0] < UZAKLIK.YAKIN_MS + 100);
  // Olumsuz: yakinliga 0,8 sn girip cikan el (gecerken) → yok.
  c = kos([...dizi(0, 800, yakin), ...dizi(800, 3000, uygun), ...dizi(3800, 800, yakin)]);
  assert.deepEqual(c, []);
  // Olumsuz: 40-70 cm'de 10 sn → yok.
  assert.deepEqual(kos(dizi(0, 10000, uygun)), []);
  // Uzak: 2 sn → bir ipucu.
  c = kos(dizi(0, 2000, uzak));
  assert.deepEqual(c.map(x => x[1]), ["uzak"]);
  // Siklik: 20 sn boyunca yakin → 15 sn'de bir (2 kez: ~1,2 sn ve ~16,2 sn).
  c = kos(dizi(0, 20000, yakin));
  assert.equal(c.length, 2); assert.ok(c[1][0] - c[0][0] >= UZAKLIK.IPUCU_ARALIK_MS);
});

test("Uzaklık ipucu: kadrajı kaplayan el kenarda kaybolursa (takip koptu) yakın; küçük el kaybolursa yok", () => {
  const yakin = elOlcusu(el(32)), uygun = elOlcusu(el(11));
  // Buyuk el 0,5 sn gorunur (YAKIN_MS'den kisa), sonra takip kopar (el yok) 0,6 sn.
  let c = kos([...dizi(0, 500, yakin), ...dizi(500, 600, null)]);
  assert.deepEqual(c.map(x => x[1]), ["yakin"]);
  // Uygun boy el kaybolur (kadrajdan cikti): ipucu yok.
  c = kos([...dizi(0, 500, uygun), ...dizi(500, 2000, null)]);
  assert.deepEqual(c, []);
  // Buyuk el kisa kayip (0,2 sn) ve geri: henuz yok (KAYIP_MS 0,4 sn).
  c = kos([...dizi(0, 300, yakin), ...dizi(300, 200, null), ...dizi(500, 300, uygun)]);
  assert.deepEqual(c, []);
  assert.ok(UZAKLIK_METNI.yakin.includes("uzaklaştırın") && UZAKLIK_METNI.uzak.includes("yaklaşın"));
});
