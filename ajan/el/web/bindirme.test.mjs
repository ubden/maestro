// bindirme.test.mjs — tam ekran el bindirmesinin saf islevleri (esleme,
// imlec cevirisi, halka geometrisi, rozet ve panel yerlesimi, cift el
// ipucu, hareket karti). Calistirma: node --test ajan/el/web/bindirme.test.mjs
// (Go sinamasi ajan/el/el_test.go, node varsa bunu da kosar.)

import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import {
  eslemeKurali, kameradanEkrana, aynaliKameradanEkrana, ekrandakiImlec, halkaCapi, halkaYeri, dilimAcilari, kenarlar,
  rozetYeri, panelYeri, CiftElIpucu, CIFT_EL_GORUNUR_MS, hareketKarti, durumParlakligi, bolgeGenislet, ESNETME_SINIRI,
  payliEsleme, hologramEslemesi, imlecKipi, bindirmeMutlak, eslemePayi, ekrandanAynaliKameraya, ekranaDusenBolge, BINDIRME_EN_COK_PAY,
} from "./bindirme.mjs";
import { halkaSektoru, eslestirAyna, eslestir, capaNoktasi, HALKA_MENU, IslemHatti, imlectenCapaya, eylemOzeti } from "./el-mantik.mjs";
import { elUret, senaryoKareleri, SENARYOLAR } from "./sentetik.mjs";

const TANIM = JSON.parse(readFileSync(new URL("./ayar-tanim.json", import.meta.url), "utf8"));
const VARSAYILAN = Object.fromEntries(TANIM.map(t => [t.ad, t.varsayilan]));
const yakin = (a, b, e = 1e-6, ileti = "") => assert.ok(Math.abs(a - b) <= e, `${ileti} ${a} ≈ ${b}`);

test("Eşleme: 16:9 kamera 16:9 / 16:10 / 3:2 ekranda esnetilir; dört köşe ekranın dört köşesi (aynalı)", () => {
  for (const [w, h] of [[1920, 1080], [2560, 1600], [1504, 1003], [1280, 800]]) {
    const e = eslemeKurali(640, 360, w, h);
    assert.equal(e.tur, "esnet", `${w}x${h}`);
    assert.ok(e.fark <= ESNETME_SINIRI);
    // Aynali: kameranin solu (x=0) ekranin sagi.
    const sol = kameradanEkrana({ x: 0, y: 0 }, e), sag = kameradanEkrana({ x: 1, y: 1 }, e);
    yakin(sol.x, w); yakin(sol.y, 0); yakin(sag.x, 0); yakin(sag.y, h);
    // Kadrajdan cikan nokta ekrandan da cikar (ayni anda).
    assert.ok(kameradanEkrana({ x: -0.001, y: 0.5 }, e).x > w && kameradanEkrana({ x: 1.001, y: 0.5 }, e).x < 0);
    assert.ok(kameradanEkrana({ x: 0.5, y: -0.001 }, e).y < 0 && kameradanEkrana({ x: 0.5, y: 1.001 }, e).y > h);
  }
});

test("Eşleme: oran farkı %20'den büyükse kaplar (tek ölçek, taşan kenar kırpılır); iskelet elden önce çıkar, ekranda kalıp kaybolmaz", () => {
  const e = eslemeKurali(640, 480, 1920, 1080); // 4:3 kamera, 16:9 ekran
  assert.equal(e.tur, "kapla");
  yakin(e.sx, 1920); yakin(e.sy, 1440); yakin(e.ox, 0); yakin(e.oy, -180);
  // Yatay kenarlar tam; dikeyde kadrajin ust %12,5'i ekranin ustunde (kirpik).
  yakin(kameradanEkrana({ x: 1, y: 0.5 }, e).x, 0);
  assert.ok(kameradanEkrana({ x: 0.5, y: 0.1 }, e).y < 0, "kırpılan bant ekranın dışında");
  // Kadrajdaki her nokta ya ekranda ya ekranin disinda; kadrajin disindaki hicbir nokta ekranda degil.
  for (const y of [-0.01, 1.01]) { const p = kameradanEkrana({ x: 0.5, y }, e); assert.ok(p.y < 0 || p.y > 1080); }
  // Dikey kamera (telefon gibi) yatay ekranda da kaplar.
  assert.equal(eslemeKurali(360, 640, 1920, 1080).tur, "kapla");
  // Kayitsiz kamera boyutu: 640x360 sayilir.
  assert.equal(eslemeKurali(0, 0, 1920, 1080).tur, "esnet");
});

test("Eşleme: aynalı gösterge noktası ile MediaPipe noktası aynı yere düşer; mutlak kipte paylar sıfırken çapa = imleç", () => {
  const e = eslemeKurali(640, 360, 1920, 1080);
  const el = elUret({ capa: { x: 0.37, y: 0.61 } });
  const c = capaNoktasi(el.lm);
  const a = kameradanEkrana(c, e), b = aynaliKameradanEkrana({ u: 1 - c.x, v: c.y }, e);
  yakin(a.x, b.x, 1e-9); yakin(a.y, b.y, 1e-9);
  // Mutlak kipin eslemesi (kenar paylari 0, kazanc 1) bindirmeyle ayni: imlec capanin uzerinde.
  const ayar = { kenar_sol: 0, kenar_sag: 0, kenar_ust: 0, kenar_alt: 0, kazanc: 1 };
  const m = eslestirAyna(1 - c.x, c.y, ayar, { sol: 0, ust: 0, genislik: 1921, yukseklik: 1081 });
  yakin(m.x, a.x, 1e-6); yakin(m.y, a.y, 1e-6);
});

test("İmleç: sanal ekran fiziksel pikseli → bindirme CSS pikseli (çok monitör, eksi koordinat, DPI)", () => {
  assert.deepEqual(ekrandakiImlec({ x: 960, y: 540 }, { sol: 0, ust: 0 }, 1), { x: 960, y: 540 });
  // Soldaki monitor (-2560..0), %150 olcek: 2560x1600 fiziksel = 1706,7x1066,7 CSS.
  const p = ekrandakiImlec({ x: -1280, y: 800 }, { sol: -2560, ust: 0 }, 1.5);
  yakin(p.x, 853.333, 1e-3); yakin(p.y, 533.333, 1e-3);
  // Ustteki monitor (eksi y), %125.
  const q = ekrandakiImlec({ x: 100, y: -500 }, { sol: 0, ust: -1200 }, 1.25);
  yakin(q.x, 80); yakin(q.y, 560);
  // Gecersiz dpr: 1.
  assert.deepEqual(ekrandakiImlec({ x: 10, y: 20 }, { sol: 0, ust: 0 }, 0), { x: 10, y: 20 });
});

test("Büyük halka: çap ekran yüksekliğinin %40'ı (%35-45 aralığında), en az 260; ekrana sığar", () => {
  for (const h of [720, 1080, 1440, 1600]) {
    const c = halkaCapi(h * 16 / 9, h);
    assert.ok(c >= 0.35 * h && c <= 0.45 * h, `${h}: ${c}`);
  }
  assert.equal(halkaCapi(800, 500), 260);
  // Kenardaki el: halka iceri cekilir, butunuyle ekranda.
  const cap = halkaCapi(1920, 1080), y = halkaYeri({ x: 5, y: 1075 }, cap, 1920, 1080);
  assert.ok(y.x - cap / 2 >= 0 && y.y + cap / 2 <= 1080 && y.x >= cap / 2 && y.y <= 1080 - cap / 2);
  assert.deepEqual(halkaYeri({ x: 960, y: 540 }, cap, 1920, 1080), { x: 960, y: 540 });
});

test("Büyük halka: dilim açıları el-mantik'in yön dilimiyle aynı (8 ve 4 dilim)", () => {
  for (const n of [4, 8]) {
    dilimAcilari(n).forEach((d, i) => {
      // canvas acisi (0 = sag, saat yonu) → ekran yonu (dx, dy).
      const dx = Math.cos(d.orta), dy = Math.sin(d.orta);
      assert.equal(halkaSektoru(dx * 100, dy * 100, -1, n), i, `n=${n} dilim ${i}`);
      yakin(d.a1 - d.a0, 2 * Math.PI / n, 1e-9);
    });
  }
  assert.equal(HALKA_MENU.ana.length, 8);
});

test("Kenar parlaması: aynasız kutunun solu ekranın sağı", () => {
  assert.deepEqual(kenarlar({ sol: 0.02, ust: 0.3, sag: 0.4, alt: 0.8 }, 0.05), { sol: false, sag: true, ust: false, alt: false });
  assert.deepEqual(kenarlar({ sol: 0.5, ust: 0.01, sag: 0.99, alt: 0.99 }, 0.05), { sol: true, sag: false, ust: true, alt: true });
  assert.deepEqual(kenarlar(null, 0.05), { sol: false, sag: false, ust: false, alt: false });
  assert.deepEqual(kenarlar({ sol: 0, ust: 0, sag: 1, alt: 1 }, 0), { sol: false, sag: false, ust: false, alt: false });
});

test("Rozet ve panel: ekranda kalır; kayıt yoksa sağ üst; yer yoksa panel rozetin üstüne", () => {
  // Varsayilan: gorev cubugunun ustu, sag alt (sag ust degil: pencerelerin kapat dugmesi orada).
  assert.deepEqual(rozetYeri(null, 300, 36, 1920, 1080, 1032), { x: 1920 - 300 - 12, y: 1032 - 36 - 12 });
  assert.deepEqual(rozetYeri(null, 300, 36, 1920, 1080), { x: 1608, y: 1080 - 48 });
  assert.deepEqual(rozetYeri(null, 300, 36, 1920, 1080, NaN), { x: 1608, y: 1032 });
  assert.deepEqual(rozetYeri({ x: 5000, y: -40 }, 300, 36, 1920, 1080), { x: 1620, y: 0 });
  assert.deepEqual(rozetYeri({ x: 100, y: 200 }, 300, 36, 1920, 1080), { x: 100, y: 200 });
  const ust = panelYeri({ x: 1600, y: 10 }, 300, 36, 420, 600, 1920, 1080);
  assert.ok(ust.y > 10 + 36 && ust.x + 420 <= 1920);
  const alt = panelYeri({ x: 1600, y: 1000 }, 300, 36, 420, 600, 1920, 1080);
  assert.ok(alt.y + 600 <= 1000, "panel rozetin üstüne açılmalı");
  const b = bolgeGenislet({ x: 5, y: 10, w: 100, h: 30 }, 20, 1920, 1080);
  assert.deepEqual(b, { x: 0, y: 0, w: 125, h: 60 });
});

test("Çift el ipucu: kapalıyken iki el 0,6 sn görününce BİR KEZ; açıkken hiç; tek elde hiç", () => {
  let i = new CiftElIpucu(), n = 0;
  for (let t = 0; t < 3000; t += 33) if (i.adim(t, 2, false)) n++;
  assert.equal(n, 1);
  i = new CiftElIpucu(); n = 0;
  for (let t = 0; t < CIFT_EL_GORUNUR_MS - 50; t += 33) if (i.adim(t, 2, false)) n++;
  for (let t = 0; t < 3000; t += 33) if (i.adim(t, 1, false)) n++;
  assert.equal(n, 0, "kısa görünen ikinci el ipucu verdi");
  i = new CiftElIpucu(); n = 0;
  for (let t = 0; t < 3000; t += 33) if (i.adim(t, 2, true)) n++;
  assert.equal(n, 0, "çift el açıkken ipucu");
});

test("Hareket kartı: mikrofon işaretleri ve halka varsayılanda var; kapalı iki el hareketleri yok, açılınca var", () => {
  const k = hareketKarti(VARSAYILAN).map(o => o.aciklama);
  assert.ok(k.includes("mikrofonu kapat") && k.includes("mikrofonu aç"));
  assert.ok(k.some(s => s.startsWith("halka menü")));
  assert.ok(!k.some(s => s.includes("yakınlaştır")));
  const k2 = hareketKarti({ ...VARSAYILAN, hareket_yakinlastir: "acik", mik_isareti: "kapali" }).map(o => o.aciklama);
  assert.ok(k2.some(s => s.includes("yakınlaştır")) && !k2.includes("mikrofonu kapat"));
  assert.ok(hareketKarti(VARSAYILAN).length <= 12, "kart kalabalık");
  // Tut ve firlat (0.7.18): yalniz mutlak imlec kipinde kartta.
  const tf = { ...VARSAYILAN, hareket_tut_firlat: "acik" };
  assert.ok(hareketKarti(tf).some(o => o.simge === "✊⇢"), "mutlak (bindirme varsayılanı)");
  assert.ok(!hareketKarti({ ...tf, bindirme_imlec_kipi: "goreli" }).some(o => o.simge === "✊⇢"), "göreli");
});

test("Parlaklık: ETKİN parlak, BEKLEME soluk; ayar çarpanı sınırlı", () => {
  assert.ok(durumParlakligi("ETKIN", 0.85) > durumParlakligi("DURAKLADI", 0.85));
  assert.ok(durumParlakligi("DURAKLADI", 0.85) > durumParlakligi("BEKLEME", 0.85));
  assert.equal(durumParlakligi("ETKIN", 5), 1);
  assert.equal(durumParlakligi("ETKIN", NaN), 0.85);
});

// ------------------------------------------------------------ mutlak imlec (bindirme)
// Bindirmede imlec elin TAM oldugu yere gider.
// BM: bindirmede mutlak; sinamanin dayandigi ayarlar acikca (varsayilan
// degerlere dayanmaz; el-mantik.test.mjs SABIT'i gibi).
const BM = {
  ...VARSAYILAN, el_gorunum: "bindirme", bindirme_imlec_kipi: "mutlak", bindirme_kenar_payi: 0.1,
  imlec_capasi: "avuc", bindirme_ust_payi: 0.2, // 0.7.18: eski sinamalar avuc capasiyla (parmak ucu asagida)
  hareket_tut_firlat: "kapali", firlat_sag: "", firlat_sol: "", firlat_yukari: "", firlat_asagi: "", tut_firlat_ms: 1500, imlec_kipi: "goreli",
  kenar_sol: 0.2, kenar_sag: 0.2, kenar_ust: 0.2, kenar_alt: 0.2, kazanc: 1.0,
  min_kesim: 0.5, beta: 0.03, d_kesim: 1.0, olu_bolge_kamera: 2, olu_bolge_px: 0, hareket_esigi: 30,
  goreli_kazanc: 1.5, goreli_en_kazanc: 10, goreli_diz: 120, goreli_us: 1.2, kenar_bandi: 0.05,
  kapanma: 0.28, acilma: 0.40, yaklasma: 0.55, sicrama_ms: 30, birakma_ms: 90, dondurma_ms: 120, kopma_px: 25,
  cift_tik_ms: 300, kayma_ms: 120, baslat_ms: 400, devam_ms: 200, yumruk_ms: 200, kaydirma_ms: 150, kaydirma_hizi: 3,
  kayip_birak_ms: 500, kayip_ms: 1500, acik_oran: 1.55, kivrik_oran: 1.15, el_sayisi: 1,
  hareket_halka: "kapali", hareket_yakinlastir: "kapali", hareket_pencere: "kapali", hareket_tasi: "kapali",
  hareket_firlat: "kapali", hareket_sallama: "kapali", sag_tik: "orta", surukleme: "kopma", el_tercihi: "ilk", kenar_olcusu: "capa",
  uzun_tik_ms: 800, surukleme_bekle_ms: 350, mik_isareti: "kapali",
};
const EK = { sol: 0, ust: 0, genislik: 1920, yukseklik: 1080 };
const uz = (a, b) => Math.hypot(a.x - b.x, a.y - b.y);
const art = (p, dx, dy) => ({ x: p.x + dx, y: p.y + dy });
// kosB: kareleri IslemHatti'ndan gecirir (Go gibi hedefi imlece geri bildirir).
function kosB(kareler, ayar = BM, ekran = EK, goImlec = { x: ekran.sol + 40, y: ekran.ust + 40 }, kanca = null) {
  const h = new IslemHatti(ayar, { ...ekran, sanal: ekran });
  if (goImlec) h.imlecBildir(goImlec);
  const ciktilar = [], eylemler = [];
  let onceki = null;
  for (const k of kareler) {
    if (kanca) kanca(k.t, h);
    const { cikti } = h.adim(k.t, k.eller || (k.el ? [k.el] : []));
    if (cikti.hedef && (!onceki || onceki.x !== cikti.hedef.x || onceki.y !== cikti.hedef.y)) h.imlecBildir(cikti.hedef);
    if (cikti.hedef) onceki = cikti.hedef;
    ciktilar.push({ t: k.t, ...cikti, kare: k.el || null });
    for (const e of cikti.eylemler) eylemler.push({ t: k.t, e, hedef: cikti.hedef });
  }
  return { ciktilar, eylemler, ozet: eylemOzeti(eylemler.map(x => x.e)), h };
}

test("Mutlak (bindirme) eşleme: kadrajın iç bölgesi (kenar payı) ekranın tamamı, aynalı, merkez yerinde; pay 0 eski kural, pay sınırlı", () => {
  for (const [w, h] of [[1920, 1080], [2560, 1600], [1280, 800], [1504, 1003]]) {
    const e0 = eslemeKurali(640, 360, w, h), e = payliEsleme(640, 360, w, h, 0.1);
    // Aynali: MediaPipe x = 0,9 (kameranin sagi) → aynali u = 0,1 → ekranin SOLU.
    const su = kameradanEkrana({ x: 0.9, y: 0.1 }, e), sa = kameradanEkrana({ x: 0.1, y: 0.9 }, e);
    yakin(su.x, 0, 1e-6, "sol üst x"); yakin(su.y, 0, 1e-6, "sol üst y"); yakin(sa.x, w, 1e-6, "sağ alt x"); yakin(sa.y, h, 1e-6, "sağ alt y");
    const m = kameradanEkrana({ x: 0.5, y: 0.5 }, e);
    yakin(m.x, w / 2, 1e-6); yakin(m.y, h / 2, 1e-6);
    yakin(e.sx, e0.sx / 0.8, 1e-6); yakin(e.sy, e0.sy / 0.8, 1e-6);
    // Kadrajin kenari (pay kadar disarisi) ekranin disinda: imlec koseye el kadrajdan tasmadan varir.
    const k = kameradanEkrana({ x: 1, y: 0 }, e);
    assert.ok(k.x < -0.09 * w && k.y < -0.09 * h, `kadraj köşesi ${JSON.stringify(k)}`);
  }
  assert.deepEqual(payliEsleme(640, 360, 1920, 1080, 0), { ...eslemeKurali(640, 360, 1920, 1080), pay: 0 });
  assert.equal(payliEsleme(640, 360, 1920, 1080, 0.9).pay, BINDIRME_EN_COK_PAY);
  assert.equal(payliEsleme(640, 360, 1920, 1080, -1).pay, 0);
  assert.equal(payliEsleme(640, 360, 1920, 1080, NaN).pay, 0);
});

test("Mutlak (bindirme) eşleme: farklı kadraj/ekran oranları (kapla, dikey kamera, geniş ekran); ters eşleme; ekrana düşen bölge", () => {
  for (const [kw, kh, w, h] of [[640, 480, 1920, 1080], [640, 360, 2560, 1080], [360, 640, 1920, 1080], [1280, 720, 1920, 1200], [640, 360, 1920, 1080]]) {
    const e0 = eslemeKurali(kw, kh, w, h), e = payliEsleme(kw, kh, w, h, 0.1), ad = `${kw}x${kh}→${w}x${h}`;
    assert.equal(e.tur, e0.tur, ad);
    if (e.tur === "kapla") yakin(e.sx / kw, e.sy / kh, 1e-9, ad + " tek ölçek");
    const m = aynaliKameradanEkrana({ u: 0.5, v: 0.5 }, e);
    yakin(m.x, w / 2, 1e-6, ad); yakin(m.y, h / 2, 1e-6, ad);
    // Ic bolge, paysiz eslemenin (esnet/kapla) kenarlarina oturur.
    const a = aynaliKameradanEkrana({ u: 0.1, v: 0.1 }, e), b = aynaliKameradanEkrana({ u: 0.9, v: 0.9 }, e);
    yakin(a.x, e0.ox, 1e-6, ad); yakin(a.y, e0.oy, 1e-6, ad); yakin(b.x, e0.ox + e0.sx, 1e-6, ad); yakin(b.y, e0.oy + e0.sy, 1e-6, ad);
    // Ekrana dusen bolge kadrajin her kenarindan en az pay kadar iceride.
    const bo = ekranaDusenBolge(e, w, h);
    assert.ok(bo.u0 >= 0.1 - 1e-9 && bo.v0 >= 0.1 - 1e-9 && bo.u1 <= 0.9 + 1e-9 && bo.v1 <= 0.9 + 1e-9, ad + " " + JSON.stringify(bo));
    for (const p of [{ x: 0, y: 0 }, { x: w, y: h }, { x: w * 0.3, y: h * 0.7 }]) {
      const q = aynaliKameradanEkrana(ekrandanAynaliKameraya(p, e), e);
      yakin(q.x, p.x, 1e-6, ad + " ters"); yakin(q.y, p.y, 1e-6, ad + " ters");
    }
  }
  // Paysiz 4:3 kamera, 16:9 ekran: dikeyde %12,5 kirpik.
  assert.deepEqual(ekranaDusenBolge(eslemeKurali(640, 480, 1920, 1080), 1920, 1080), { u0: 0, v0: 0.125, u1: 1, v1: 0.875 });
  // imlectenCapaya: eksi koordinatli monitorde de ileri eslemenin tersi (sentetik senaryolar).
  const mon = { sol: -2560, ust: -200, genislik: 2560, yukseklik: 1600 };
  const e = hologramEslemesi(BM, 640, 360, mon.genislik, mon.yukseklik);
  for (const p of [{ x: -2560, y: -200 }, { x: -1, y: 1399 }, { x: -1000, y: 500 }]) {
    const c = imlectenCapaya(p, BM, mon), q = kameradanEkrana(c, e);
    yakin(mon.sol + q.x, p.x, 1e-6); yakin(mon.ust + q.y, p.y, 1e-6);
  }
});

test("İmleç kipi: bindirmede varsayılan mutlak, pencerede göreli; eski dosyanın imlec_kipi'si bindirmeyi etkilemez; pay yalnız bindirme-mutlakta", () => {
  assert.equal(VARSAYILAN.el_gorunum, "bindirme");
  assert.equal(VARSAYILAN.bindirme_imlec_kipi, "mutlak");
  assert.equal(VARSAYILAN.imlec_kipi, "goreli");
  assert.equal(imlecKipi(VARSAYILAN), "mutlak"); assert.ok(bindirmeMutlak(VARSAYILAN));
  assert.equal(imlecKipi({ ...VARSAYILAN, el_gorunum: "pencere" }), "goreli");
  // Eski surumun kaydettigi dosya: imlec_kipi "goreli" yazili, bindirme_imlec_kipi yok (varsayilan alir).
  assert.equal(imlecKipi({ ...VARSAYILAN, imlec_kipi: "goreli" }), "mutlak");
  assert.equal(imlecKipi({ ...VARSAYILAN, bindirme_imlec_kipi: "goreli" }), "goreli");
  assert.equal(imlecKipi({ ...VARSAYILAN, el_gorunum: "pencere", imlec_kipi: "mutlak" }), "mutlak");
  assert.ok(VARSAYILAN.bindirme_kenar_payi >= 0.05 && VARSAYILAN.bindirme_kenar_payi <= 0.15, "kenar payı ~%8-10");
  assert.equal(eslemePayi(VARSAYILAN), VARSAYILAN.bindirme_kenar_payi);
  assert.equal(eslemePayi({ ...VARSAYILAN, bindirme_imlec_kipi: "goreli" }), 0);
  assert.equal(eslemePayi({ ...VARSAYILAN, el_gorunum: "pencere", imlec_kipi: "mutlak" }), 0);
  // Goreli bindirmede hologram eskisi gibi: kadraj kenari = ekran kenari (kenar kavramasi, isin).
  assert.deepEqual(hologramEslemesi({ ...VARSAYILAN, bindirme_imlec_kipi: "goreli" }, 640, 360, 1920, 1080), { ...eslemeKurali(640, 360, 1920, 1080), pay: 0 });
});

test("Tek kaynak: imleç (Denetleyici, fiziksel piksel) iskeletin çapasının üstünde; DPI ve eksi koordinatlı monitörde sapma ≤ ölü bölge", () => {
  const duraklar = [{ x: 0.5, y: 0.55 }, { x: 0.3, y: 0.4 }, { x: 0.72, y: 0.7 }, { x: 0.15, y: 0.2 }, { x: 0.86, y: 0.84 }];
  const bol = [{ ms: 300, el: false }, { ms: 1200, poz: "acik", capa: duraklar[0] }];
  const bitis = [1500];
  for (let i = 1; i < duraklar.length; i++) {
    bol.push({ ms: 500, poz: "acik", capa: [duraklar[i - 1], duraklar[i]] }, { ms: 900, poz: "acik", capa: duraklar[i] });
    bitis.push(bitis[bitis.length - 1] + 1400);
  }
  for (const [mon, dpr] of [[EK, 1], [{ sol: -2560, ust: 0, genislik: 2560, yukseklik: 1600 }, 1.5], [{ sol: 0, ust: -1200, genislik: 1920, yukseklik: 1200 }, 1.25]]) {
    for (const olu of [2, 0]) {
      const a = { ...BM, olu_bolge_kamera: olu };
      const css = hologramEslemesi(a, 640, 360, mon.genislik / dpr, mon.yukseklik / dpr); // iskeletin eslemesi (el-bindirme)
      const olcek = css.sx / 640; // CSS pikseli / kamera pikseli
      const { ciktilar } = kosB(senaryoKareleri(bol, a, mon), a, mon);
      bitis.forEach((tb, i) => {
        const o = ciktilar.filter(c => c.t < tb && c.kare && c.hedef).at(-1);
        assert.ok(o && o.durum === "ETKIN", `durak ${i}`);
        const m = ekrandakiImlec(o.hedef, mon, dpr), c = kameradanEkrana(capaNoktasi(o.kare.lm), css);
        // Ilk durak: el bastan beri duruyor → yalniz yuvarlama. Sonrakiler: ölü bölge (kamera px) × ölçek.
        const sinir = i === 0 ? 1 : olu * olcek + 1.5;
        assert.ok(uz(m, c) <= sinir, `${JSON.stringify(mon)} dpr ${dpr} ölü ${olu} durak ${i}: sapma ${uz(m, c).toFixed(2)} px > ${sinir.toFixed(2)}`);
        assert.ok(o.gosterge.kip === "mutlak");
      });
    }
  }
});

test("Mutlak (bindirme): köşelere el kadrajdan taşmadan (yatayda) ulaşılır; imleç monitöre kırpılır", () => {
  const mon = { sol: -1920, ust: -300, genislik: 1920, yukseklik: 1080 }, c = { x: mon.sol + 960, y: mon.ust + 540 };
  const koseler = [[mon.sol, mon.ust, -20, -20], [mon.sol + 1919, mon.ust, 20, -20], [mon.sol, mon.ust + 1079, -20, 20], [mon.sol + 1919, mon.ust + 1079, 20, 20]];
  for (const [x, y, dx, dy] of koseler) {
    const hedef = { x: x + dx, y: y + dy }; // kosenin biraz otesi (ölü bölge payi)
    const capa = imlectenCapaya(hedef, BM, mon);
    assert.ok(capa.x > 0.05 && capa.x < 0.95 && capa.y > 0.05 && capa.y < 0.95, `çapa kadrajın içinde: ${JSON.stringify(capa)}`);
    const { ciktilar } = kosB(senaryoKareleri([{ ms: 300, el: false }, { ms: 700, poz: "acik", nokta: c }, { ms: 700, poz: "acik", nokta: [c, hedef] },
      { ms: 900, poz: "acik", nokta: hedef }], BM, mon), BM, mon);
    const o = ciktilar.filter(k => k.hedef && k.kare).at(-1);
    assert.deepEqual(o.hedef, { x, y }, `köşe ${x},${y}`);
    // Yatayda elin butun noktalari kadrajda (dikeyde parmaklar ust kenarda tasabilir: gercek kamerayla denenecek).
    assert.ok(o.kare.lm.every(p => p.x >= 0 && p.x <= 1), "el yatayda kadrajdan taştı");
  }
});

test("Mutlak (bindirme): tam senaryo — tık gösterilen yere, çimdik boyunca imleç donuk (sabitleme), sürükleme, kaydırma yönü", () => {
  for (const mon of [EK, { sol: -1920, ust: -300, genislik: 1920, yukseklik: 1080 }]) {
    // el-mantik.test.mjs "[mutlak] Tam senaryo" ile ayni suzgec ve tasma (tolerans ayni).
    const a = { ...BM, min_kesim: 1.0, olu_bolge_kamera: 1, olu_bolge_px: 4 };
    const s = SENARYOLAR.tam(mon);
    const { ozet, eylemler, ciktilar } = kosB(senaryoKareleri(s.bolumler, a, mon), a, mon);
    assert.deepEqual(ozet, s.beklenen);
    const n = s.noktalar, dug = eylemler.filter(x => x.e.t !== "tekerlek");
    assert.ok(uz(dug[0].hedef, n.A) <= 11, `tık A'dan ${uz(dug[0].hedef, n.A).toFixed(1)} px`);
    assert.deepEqual(dug[1].hedef, dug[0].hedef, "bas ve bırak aynı yerde");
    // Bas ile birak arasi (el 18 px kaydi) imlec hic oynamadi.
    const ara = ciktilar.filter(o => o.t >= dug[0].t && o.t <= dug[1].t && o.hedef);
    assert.ok(ara.every(o => o.hedef.x === dug[0].hedef.x && o.hedef.y === dug[0].hedef.y), "çimdikte imleç oynadı");
    for (const i of [2, 3, 4, 5]) assert.deepEqual(dug[i].hedef, dug[2].hedef);
    assert.ok(uz(dug[2].hedef, n.B) <= 11);
    assert.ok(uz(dug[6].hedef, n.D0) <= 11 && uz(dug[7].hedef, n.D1) <= 16, "sürükleme");
    assert.ok(uz(dug[8].hedef, n.R) <= 11 && uz(dug[9].hedef, n.R) <= 11, "sağ tık");
    const tk = eylemler.filter(x => x.e.t === "tekerlek");
    assert.ok(tk.some(x => x.e.dy < 0) && tk.some(x => x.e.dy > 0) && tk.every(x => x.hedef.x === tk[0].hedef.x && x.hedef.y === tk[0].hedef.y));
    assert.ok(ciktilar.every(o => o.hedef === null || (mon.sol <= o.hedef.x && o.hedef.x < mon.sol + mon.genislik)));
  }
});

test("Mutlak (bindirme): 'tut' sürüklemede kısa çimdik — imleç yaklaşmadan bırakmaya donuk, tık gösterilen yere; sonra ele döner", () => {
  const a = { ...BM, surukleme: "tut" }, P = { x: 700, y: 400 };
  const { ozet, eylemler, ciktilar } = kosB(senaryoKareleri([
    { ms: 300, el: false }, { ms: 1000, poz: "acik", nokta: P },
    { ms: 150, poz: ["acik", "cimdik_sol"], nokta: [P, art(P, 0, 12)] }, { ms: 100, poz: "cimdik_sol", nokta: [art(P, 0, 12), art(P, 6, 18)] },
    { ms: 150, poz: ["cimdik_sol", "acik"], nokta: [art(P, 6, 18), art(P, 4, 10)] }, { ms: 300, poz: "acik", nokta: art(P, 4, 10) },
    { ms: 300, poz: "acik", nokta: [art(P, 4, 10), art(P, 120, 60)] }, { ms: 900, poz: "acik", nokta: art(P, 120, 60) },
  ], a, EK), a, EK);
  assert.deepEqual(ozet, ["bas:sol", "birak:sol"]);
  const [bas, birak] = eylemler;
  assert.ok(uz(bas.hedef, P) <= 11, `tık P'den ${uz(bas.hedef, P).toFixed(1)} px`);
  assert.deepEqual(birak.hedef, bas.hedef);
  assert.ok(ciktilar.filter(o => o.t >= bas.t && o.t <= birak.t).every(o => o.hedef && o.hedef.x === bas.hedef.x && o.hedef.y === bas.hedef.y));
  // Cimdik bitince imlec yine elin ustunde (yeni yer, ölü bölge payi icinde).
  const son = ciktilar.filter(o => o.hedef && o.kare).at(-1);
  assert.ok(uz(son.hedef, art(P, 120, 60)) <= 2 * 3.75 + 1.5, `son ${JSON.stringify(son.hedef)}`);
});

test("Kip değişimi (bindirme): mutlak → göreli imleç sıçramaz (Go'nun imlecinden); göreli → mutlak ele döner; pencere görünümü eski eşleme", () => {
  const C = { x: 0.5, y: 0.55 };
  const bol = [{ ms: 300, el: false }, { ms: 4300, poz: "acik", capa: C }];
  const css = hologramEslemesi(BM, 640, 360, 1920, 1080), elde = kameradanEkrana(C, css);
  let degisti = 0;
  const kanca = (t, h) => {
    if (t >= 1500 && degisti === 0) { h.ayarla({ ...BM, bindirme_imlec_kipi: "goreli" }); h.denetleyici.kipDegisti(); h.imlecBildir({ x: 300, y: 200 }); degisti = 1; }
    if (t >= 3000 && degisti === 1) { h.ayarla({ ...BM }); h.denetleyici.kipDegisti(); degisti = 2; }
  };
  const { ciktilar } = kosB(senaryoKareleri(bol, BM, EK), BM, EK, { x: 40, y: 40 }, kanca);
  const once = ciktilar.filter(o => o.t < 1500 && o.hedef).at(-1);
  assert.ok(uz(once.hedef, elde) <= 1, "mutlak: imleç elin üstünde");
  const goreli = ciktilar.filter(o => o.t >= 1500 && o.t < 3000 && o.hedef);
  assert.ok(goreli.length > 10 && goreli.every(o => o.gosterge.kip === "goreli"));
  assert.ok(goreli.every(o => o.hedef.x === 300 && o.hedef.y === 200), "göreli: Go'nun imlecinden, duran elde sıçrama yok");
  const geri = ciktilar.filter(o => o.t >= 3200 && o.hedef).at(-1);
  assert.ok(geri.gosterge.kip === "mutlak" && uz(geri.hedef, elde) <= 1, "mutlak: imleç yeniden elin üstünde");
  // Pencere gorunumunde mutlak eski eslemeyle (kenar paylari, kazanc), hologram eslemesiyle degil.
  const p = { ...BM, el_gorunum: "pencere", imlec_kipi: "mutlak" }, D = { x: 0.3, y: 0.35 };
  const r = kosB(senaryoKareleri([{ ms: 300, el: false }, { ms: 1500, poz: "acik", capa: D }], p, EK), p, EK);
  const son = r.ciktilar.filter(o => o.hedef && o.kare).at(-1), beklenen = eslestir(capaNoktasi(son.kare.lm), p, EK);
  assert.ok(uz(son.hedef, beklenen) <= 1, `pencere: ${JSON.stringify(son.hedef)} ≈ ${JSON.stringify(beklenen)}`);
  assert.ok(uz(son.hedef, kameradanEkrana(D, css)) > 50, "pencere görünümü hologram eşlemesini kullanmamalı");
});

test("Mutlak (bindirme): kare senaryosu — imleç verilen ekran karesini izler (sentetik ters eşleme ile)", () => {
  const s = SENARYOLAR.kare(EK, BM);
  const { eylemler, ciktilar } = kosB(senaryoKareleri(s.bolumler, BM, EK), BM, EK);
  assert.deepEqual(eylemler, []);
  const h = ciktilar.filter(o => o.hedef && o.t >= 1500).map(o => o.hedef);
  const kx = Math.min(...h.map(p => p.x)), bx = Math.max(...h.map(p => p.x)), ky = Math.min(...h.map(p => p.y)), by = Math.max(...h.map(p => p.y));
  for (const [g, b] of [[kx, s.kare.sol], [bx, s.kare.sag], [ky, s.kare.ust], [by, s.kare.alt]]) yakin(g, b, 8, "kare sınırı");
});
