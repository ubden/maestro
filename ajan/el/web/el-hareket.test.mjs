// el-hareket.test.mjs — Asama 8.3a iyilestirmeleri ve Asama 13 hareket dili
// (halka menu, iki el, savurma, sallama, sag tik secenekleri, surukleme,
// kenar kutusu, el tercihi, kimlik korunumu, kalibrasyon) icin Node
// sinamalari. Sentetik 21 noktali el dizileriyle; her hareket icin olumlu ve
// en az iki olumsuz (benzer ama tetiklememesi gereken) dizi.
// Calistirma: node --test ajan/el/web/el-hareket.test.mjs
// (Go sinamasi ajan/el/el_test.go, node varsa bunu da kosar.)

import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import {
  IslemHatti, ElIzleyici, DURUM, ayarDuzelt, eylemOzeti, elOzellikleri, halkaSektoru, HALKA_MENU, KISAYOLLAR,
  etkinElSayisi, ikiElGerekli, Kalibrasyon, KALIBRASYON_ADIMLARI, Savurma, kavramaBirakma, MikIsareti, basParmakYonu,
  cihazHalkasi, cihazlarAyarla, CIHAZ_HALKA_EN_COK, TutFirlat, firlatHedefiBul, tutFirlatEtkin,
  N, parmakCapasi, parmakOfsetiOlc, PARMAK_OFSETI, imlectenCapaya,
} from "./el-mantik.mjs";
import { POZLAR, elUret, karistir, senaryoKareleri, SENARYOLAR, HAREKET_HEPSI, tohumlu } from "./sentetik.mjs";
import { hologramEslemesi, kameradanEkrana, eslemePaylari } from "./bindirme.mjs";

const TANIM = JSON.parse(readFileSync(new URL("./ayar-tanim.json", import.meta.url), "utf8"));
const VARSAYILAN = Object.fromEntries(TANIM.map(t => [t.ad, t.varsayilan]));
// SABIT: bu dosyanin dayandigi butun ayarlar, acikca (varsayilanlar inceltilince
// sinamalar kirilmasin).
const SABIT = {
  imlec_kipi: "mutlak",
  kenar_sol: 0.2, kenar_sag: 0.2, kenar_ust: 0.2, kenar_alt: 0.2, kazanc: 1.0,
  min_kesim: 1.0, beta: 0.03, d_kesim: 1.0, olu_bolge_kamera: 1.0, olu_bolge_px: 4, hareket_esigi: 30,
  goreli_kazanc: 1.5, goreli_en_kazanc: 10, goreli_diz: 120, goreli_us: 1.2, kenar_bandi: 0.05,
  kapanma: 0.28, acilma: 0.40, yaklasma: 0.55, sicrama_ms: 30, birakma_ms: 90, dondurma_ms: 120, kopma_px: 25,
  cift_tik_ms: 300, kayma_ms: 120, baslat_ms: 400, devam_ms: 200, yumruk_ms: 200, kaydirma_ms: 150, kaydirma_hizi: 3,
  kayip_birak_ms: 500, kayip_ms: 1500, acik_oran: 1.55, kivrik_oran: 1.15, el_sayisi: 1, hiz_siniri_px: 300,
  guven_esigi: 0.65, fare_duraklatma_ms: 2000, yumusatma: "acik", kamera_en_az_fps: 24, kamera_pozlama: "otomatik", kamera_pozlama_suresi: 300,
  hareket_halka: "acik", hareket_yakinlastir: "kapali", hareket_pencere: "kapali", hareket_tasi: "kapali",
  hareket_firlat: "kapali", hareket_sallama: "kapali", sag_tik: "orta", surukleme: "kopma", el_tercihi: "ilk", kenar_olcusu: "capa",
  uzun_tik_ms: 800, surukleme_bekle_ms: 350, halka_tetik: "yuzuk", halka_ms: 500, iki_el_ms: 300, yakinlastirma_adimi: 0.15,
  el_gorunum: "pencere", bindirme_saydamlik: 0.85, bindirme_renk: "camgobegi", bindirme_monitor: "imlec", mik_isareti: "acik", mik_ms: 800, kamera_adi: "",
  bindirme_imlec_kipi: "mutlak", bindirme_kenar_payi: 0.1,
  imlec_capasi: "avuc", bindirme_ust_payi: 0.2, // 0.7.18: eski sinamalar avuc capasiyla; parmak ucu ayri sinanir
  hareket_tut_firlat: "kapali", firlat_sag: "", firlat_sol: "", firlat_yukari: "", firlat_asagi: "", tut_firlat_ms: 1500,
};
const AYAR = { ...VARSAYILAN, ...SABIT };
const GORELI = { ...AYAR, imlec_kipi: "goreli", min_kesim: 0.5 };
const HEPSI = { ...AYAR, ...HAREKET_HEPSI };
const EKRAN = { sol: 0, ust: 0, genislik: 1920, yukseklik: 1080 };
const W = 640, H = 360;

// kos: kare dizisini IslemHatti'ndan gecirir (Go gibi hedefi imlece geri bildirir).
function kos(kareler, ayar = AYAR, ekran = EKRAN, goImlec = { x: 960, y: 540 }) {
  const h = new IslemHatti(ayar, ekran);
  if (goImlec) h.imlecBildir(goImlec);
  const ciktilar = [], eylemler = [];
  let onceki = null;
  for (const k of kareler) {
    const eller = Array.isArray(k.eller) ? k.eller : (k.el ? [k.el] : []);
    const { cikti, izleme } = h.adim(k.t, eller);
    if (cikti.hedef && (!onceki || onceki.x !== cikti.hedef.x || onceki.y !== cikti.hedef.y)) h.imlecBildir(cikti.hedef);
    if (cikti.hedef) onceki = cikti.hedef;
    ciktilar.push({ t: k.t, ...cikti, izleme });
    for (const e of cikti.eylemler) eylemler.push({ t: k.t, e, hedef: cikti.hedef });
  }
  return { ciktilar, eylemler, ozet: eylemOzeti(eylemler.map(x => x.e)), h };
}
const kare = (bolumler, ayar = AYAR, sec = {}) => senaryoKareleri(bolumler, ayar, EKRAN, sec);
const gecisler = (c) => c.map(o => o.gosterge.gecis).filter(Boolean);
const tikYok = (ozet) => assert.ok(!ozet.some(s => s.startsWith("bas:") || s.startsWith("birak:")), "tık olmamalı: " + ozet.join(","));
const C = { x: 0.5, y: 0.55 };
const BASLA = [{ ms: 300, el: false }, { ms: 600, poz: "acik", capa: C }]; // ETKIN

// ------------------------------------------------------------ ayarlar
test("Varsayılanlar: yeni ayarlar aralıkta; düşük riskli olan açık, ötekiler kapalı", () => {
  assert.deepEqual(TANIM.map(t => t.ad).filter(a => !(a in SABIT)), []);
  assert.equal(VARSAYILAN.hareket_halka, "acik");
  for (const k of ["hareket_yakinlastir", "hareket_pencere", "hareket_tasi", "hareket_firlat", "hareket_sallama"]) assert.equal(VARSAYILAN[k], "kapali", k);
  assert.equal(VARSAYILAN.sag_tik, "orta");
  assert.equal(VARSAYILAN.surukleme, "tut");
  assert.equal(VARSAYILAN.kenar_olcusu, "kutu");
  assert.ok(VARSAYILAN.uzun_tik_ms >= VARSAYILAN.surukleme_bekle_ms + 100);
  // Bindirme (varsayilan gorunum) iki eli izler (ikinci elin iskeleti, cift el
  // ipucu; model suresi ~2 kat). Eski pencere kipinde iki el hareketi
  // kapaliyken tek el izlenir.
  assert.equal(VARSAYILAN.el_gorunum, "bindirme");
  assert.equal(etkinElSayisi(VARSAYILAN), 2);
  assert.equal(etkinElSayisi({ ...VARSAYILAN, el_gorunum: "pencere" }), 1);
  assert.equal(ikiElGerekli(HEPSI), true);
  assert.equal(etkinElSayisi({ ...VARSAYILAN, el_gorunum: "pencere", hareket_tasi: "acik" }), 2);
  // Mikrofon isareti varsayilan acik, tutma 0,8 sn.
  assert.equal(VARSAYILAN.mik_isareti, "acik"); assert.equal(VARSAYILAN.mik_ms, 800);
});

test("Ayar düzeltme: yüzük parmağı aynı anda sağ tık ve halka tetiği olamaz; uzun tık sürükleme hazırlığından sonra", () => {
  let a = ayarDuzelt({ ...AYAR, sag_tik: "yuzuk", halka_tetik: "yuzuk" }, TANIM, "sag_tik");
  assert.equal(a.sag_tik, "yuzuk"); assert.equal(a.halka_tetik, "uclu");
  a = ayarDuzelt({ ...AYAR, sag_tik: "yuzuk", halka_tetik: "yuzuk" }, TANIM, "halka_tetik");
  assert.equal(a.halka_tetik, "yuzuk"); assert.equal(a.sag_tik, "orta");
  a = ayarDuzelt({ ...AYAR, uzun_tik_ms: 400, surukleme_bekle_ms: 600 }, TANIM, "uzun_tik_ms");
  assert.equal(a.uzun_tik_ms, 400); assert.ok(a.surukleme_bekle_ms <= 300);
  a = ayarDuzelt({ ...AYAR, uzun_tik_ms: 400, surukleme_bekle_ms: 600 }, TANIM, "surukleme_bekle_ms");
  assert.equal(a.surukleme_bekle_ms, 600); assert.ok(a.uzun_tik_ms >= 700);
});

test("Kısayol adları: halka menüsünün her öğesi geçerli; dilimler ≤ 8, yukarıdan saat yönünde", () => {
  for (const [ad, l] of Object.entries(HALKA_MENU)) {
    assert.ok(l.length <= 8 && l.length >= 4, ad);
    for (const o of l) {
      if (!o) continue;
      const tur = ["kisayol", "alt", "ic", "geri", "bilgi", "firlat"].filter(k => o[k]);
      assert.equal(tur.length, 1, `${ad}/${o.id} tek türde olmalı`);
      if (o.kisayol) assert.ok(o.kisayol in KISAYOLLAR, o.kisayol);
      if (o.alt) assert.ok(o.alt in HALKA_MENU, o.alt);
      if (o.ayar) assert.ok(o.ayar in VARSAYILAN, o.ayar);
    }
  }
  // Ana halka: istenen yedi iş ve (Aşama 13.8) "Cihazlar"; alt halkalar "Geri" taşır.
  assert.deepEqual(HALKA_MENU.ana.map(o => o.id), ["ses", "medya", "gecis", "pencere", "mikrofon", "kamera", "ayarlar", "cihazlar"]);
  for (const ad of ["ses", "medya", "gecis", "pencere", "cihazlar"]) assert.ok(HALKA_MENU[ad].some(o => o && o.geri), ad);
  // El ayarları alt halkası: çift el (üç hareket), savurma, sallama, kalibrasyon, kamera, imleç kipi.
  const ay = HALKA_MENU.ayarlar.filter(o => o && !o.geri);
  assert.deepEqual(ay.map(o => o.ayar || o.ic).sort(), ["imlec_kipi", "hareket_firlat", "hareket_pencere", "hareket_sallama", "hareket_tasi", "hareket_yakinlastir", "kalibrasyon", "kamera"].sort());
  assert.equal(halkaSektoru(0, -50), 0); assert.equal(halkaSektoru(50, -29), 1); assert.equal(halkaSektoru(50, 29), 2);
  assert.equal(halkaSektoru(0, 50), 3); assert.equal(halkaSektoru(-50, 29), 4); assert.equal(halkaSektoru(-50, -29), 5);
  // Gecikmeli sinir: 30 derece sinirinin 5 derece otesi onceki dilimde kalir, 10 derece otesi gecer.
  const r = (d) => [Math.sin(d * Math.PI / 180) * 100, -Math.cos(d * Math.PI / 180) * 100];
  assert.equal(halkaSektoru(...r(35), 0), 0); assert.equal(halkaSektoru(...r(40), 0), 1);
  // 8 ve 4 dilim: pusula yönleri.
  for (let i = 0; i < 8; i++) assert.equal(halkaSektoru(...r(i * 45 + 5), -1, 8), i, `8 dilim ${i}`);
  for (let i = 0; i < 4; i++) assert.equal(halkaSektoru(...r(i * 90 - 30), -1, 4), i, `4 dilim ${i}`);
  assert.equal(halkaSektoru(...r(45 + 22.5 + 5), 1, 8), 1, "8 dilimde gecikmeli sınır"); assert.equal(halkaSektoru(...r(45 + 22.5 + 10), 1, 8), 2);
  assert.deepEqual(eylemOzeti([{ t: "kisayol", ad: "yakinlastir", adim: 1 }, { t: "kisayol", ad: "yakinlastir", adim: 2 },
    { t: "kisayol", ad: "uygulama_degistir", yon: "onceki" }, { t: "kisayol", ad: "ses_ac" }, { t: "kisayol", ad: "ses_ac" }]),
  ["kisayol:yakinlastir", "kisayol:uygulama_degistir:onceki", "kisayol:ses_ac", "kisayol:ses_ac"]);
});

test("Duruşlar: halka ve üçlü çimdik ayırt edilir; yumruk ve açık avuç halka değildir", () => {
  const f = (poz) => elOzellikleri(elUret({ poz }), AYAR);
  const h = f("halka_yuzuk"), u = f("uclu"), y = f("yumruk"), a = f("acik"), c = f("cimdik_sol");
  assert.ok(h.cimdikYuzuk < 0.1 && h.cimdikSol > 0.7 && h.cimdikSag > 0.7, JSON.stringify([h.cimdikYuzuk, h.cimdikSol, h.cimdikSag]));
  assert.equal(h.kivrikSayi, 0);
  assert.ok(u.cimdikSol < 0.12 && u.cimdikSag < 0.12 && u.ucluOran < 0.2);
  assert.ok(y.kivrikSayi >= 3 && a.cimdikYuzuk > 0.8);
  assert.ok(c.cimdikYuzuk > c.cimdikSol, "sol çimdikte en yakın uç işaret");
});

// ------------------------------------------------------------ halka menu (bindirme: iki duzey)
// yon: kamera uzayinda (aynasiz) C'den a derece (0 yukari, saat yonunde) px uzaklik.
const yon = (a, px = 80, m = C) => ({ x: m.x - Math.sin(a * Math.PI / 180) * px / W, y: m.y - Math.cos(a * Math.PI / 180) * px / H });
const AC = [{ ms: 150, poz: ["acik", "halka_yuzuk"], capa: C }, { ms: 700, poz: "halka_yuzuk", capa: C }]; // halka acilir (ana)
// sec: tetik tutuluyken hedefe git, kisa dur (dwell'den kisa), birak.
const sec = (a, m = C, px = 80) => { const h = yon(a, px, m); return [{ ms: 250, poz: "halka_yuzuk", capa: [m, h] }, { ms: 120, poz: "halka_yuzuk", capa: h },
  { ms: 150, poz: ["halka_yuzuk", "acik"], capa: h }, { ms: 300, poz: "acik", capa: h }]; };
// yeniden: bekleyen alt halkada tetik yeniden kapanir (merkez o anki el).
const yeniden = (m) => [{ ms: 150, poz: ["acik", "halka_yuzuk"], capa: m }, { ms: 150, poz: "halka_yuzuk", capa: m }];

for (const [kip, ayar] of [["mutlak", AYAR], ["goreli", GORELI]]) {
  test(`[${kip}] Halka: Ses'te duraklayınca alt halka, Ses + seçilir; merkezde bırakma iptal; tık yok; imleç donuk`, () => {
    const s = SENARYOLAR.halka(EKRAN, ayar);
    const { ozet, ciktilar } = kos(kare(s.bolumler, ayar), ayar);
    assert.deepEqual(ozet, s.beklenen);
    const g = gecisler(ciktilar);
    assert.deepEqual(g.filter(x => x.startsWith("HALKA")), ["HALKA", "HALKA_ALT", "HALKA_SECIM", "HALKA", "HALKA_IPTAL"]);
    const acik = ciktilar.find(o => o.gosterge.halka && o.gosterge.halka.durum === "acik");
    assert.ok(acik && acik.gosterge.halka.merkez.u > 0 && acik.gosterge.halka.r > 0 && acik.gosterge.halka.n === 8 && acik.gosterge.halka.menu === "ana");
    const alt = ciktilar.find(o => o.gosterge.halka && o.gosterge.halka.menu === "ses");
    assert.ok(alt && alt.gosterge.halka.n === 4, "Ses alt halkası 4 dilim");
    // Duraklarken alt halkanin ilerlemesi gosterilir.
    assert.ok(ciktilar.some(o => o.gosterge.halka && o.gosterge.halka.alt_ilerleme > 0.5));
    // Halka gorunurken (ana + alt, her acilis kendi icinde) imlec donuk.
    let grup = null, gruplar = 0;
    for (const o of ciktilar) {
      const gor = o.gosterge.halka && (o.gosterge.halka.durum === "acik" || o.gosterge.halka.durum === "bekle");
      if (!gor) { grup = null; continue; }
      if (!grup) { grup = o.hedef; gruplar++; continue; }
      assert.ok(o.hedef.x === grup.x && o.hedef.y === grup.y, "halka açıkken imleç oynadı");
    }
    assert.equal(gruplar, 2);
  });
}

test("Halka: ana halkanın yaprakları (mikrofon, kamerayı kapat) tek hareketle; sol yukarı Cihazlar alt halkasını açar", () => {
  let r = kos(kare([...BASLA, ...AC, ...sec(180)]));
  assert.deepEqual(r.ozet, ["kisayol:mikrofon_degistir"], "aşağı: mikrofon");
  r = kos(kare([...BASLA, ...AC, ...sec(225)]));
  assert.deepEqual(r.ozet, ["kisayol:kamera_kapat"], "sol aşağı: kamerayı kapat");
  r = kos(kare([...BASLA, ...AC, ...sec(315)]));
  assert.deepEqual(r.ozet, [], "sol yukarı: Cihazlar (alt halka; Go'ya eylem yok)");
  assert.ok(r.ciktilar.some(o => o.gosterge.halka && o.gosterge.halka.menu === "cihazlar" && o.gosterge.halka.durum === "bekle"));
});

// Asama 13.8: cihazlar arasi firlatma (halka > Cihazlar).
test("Cihazlar alt halkası: 3 hedefe dek 4, 7'ye dek 8 dilim, son dilim Geri; boşken bilgi dilimi; geçersiz kimlik atılır", () => {
  const h = (n, tur = "ajan") => Array.from({ length: n }, (_, i) => ({ id: (tur === "tv" ? "tv_" : "aj_") + String(i).padStart(12, "0"), ad: "Cihaz " + i, tur, kabul: ["baglanti"] }));
  let l = cihazHalkasi(h(2));
  assert.equal(l.length, 4); assert.ok(l[0].firlat && l[1].firlat && l[2] === null && l[3].geri);
  l = cihazHalkasi([...h(4), ...h(1, "tv")]);
  assert.equal(l.length, 8); assert.equal(l.filter(o => o && o.firlat).length, 5); assert.ok(l[7].geri);
  assert.equal(l[4].simge, "📺");
  l = cihazHalkasi(h(12));
  assert.equal(l.filter(o => o && o.firlat).length, CIHAZ_HALKA_EN_COK);
  l = cihazHalkasi([{ id: "aj_../x", ad: "kötü" }, { id: "AJ_000000000001" }]);
  assert.ok(l[0].bilgi && l[0].ad === "Cihaz yok" && l[3].geri);
  assert.equal(cihazHalkasi(null)[0].ad, "Yükleniyor");
  assert.equal(cihazHalkasi([], "merkez yanıt vermedi")[0].ad, "Liste alınamadı");
});

test("Cihazlar: hedef seçilince firlat eylemi (halka); bilgi dilimi ve Geri eylem üretmez", () => {
  const hedefler = [{ id: "aj_0000000000a1", ad: "Ofis PC", tur: "ajan", kabul: ["baglanti", "metin", "dosya"] },
    { id: "aj_0000000000a2", ad: "Salon Pi", tur: "ajan", kabul: ["dosya"] }, { id: "tv_0000000000b1", ad: "Salon TV", tur: "tv", kabul: ["baglanti"] }];
  cihazlarAyarla(hedefler);
  try {
    const g = yon(315);
    const bek = ["firlat:aj_0000000000a1:halka", "firlat:aj_0000000000a2:halka", "firlat:tv_0000000000b1:halka"];
    [0, 90, 180].forEach((a, i) => {
      const r = kos(kare([...BASLA, ...AC, ...sec(315), ...yeniden(g), ...sec(a, g)]));
      assert.deepEqual(r.ozet, [bek[i]], `dilim ${i}`);
      const s = r.ciktilar.find(o => o.gosterge.gecis === "HALKA_SECIM");
      assert.ok(s && s.gosterge.firlat === hedefler[i].id && s.gosterge.hedefAd === hedefler[i].ad);
      tikYok(r.ozet);
    });
    // Geri (sol): ana halka bekler, eylem yok.
    const rg = kos(kare([...BASLA, ...AC, ...sec(315), ...yeniden(g), ...sec(270, g)]));
    assert.deepEqual(rg.ozet, []);
    cihazlarAyarla([]); // hedef yok: bilgi dilimi
    const rb = kos(kare([...BASLA, ...AC, ...sec(315), ...yeniden(g), ...sec(0, g)]));
    assert.deepEqual(rb.ozet, [], "bilgi dilimi eylem üretmez");
  } finally {
    cihazlarAyarla(null);
  }
});

test("Halka: bırakınca alt halka bekler; yeniden çimdik + yön + bırak her alt öğeyi seçer", () => {
  const beklenen = {
    ses: [["kisayol:ses_ac"], ["kisayol:ses_sessiz"], ["kisayol:ses_kis"]],
    medya: [["kisayol:medya_oynat_duraklat"], ["kisayol:medya_sonraki"], ["kisayol:medya_onceki"]],
    gecis: [["kisayol:masaustu_goster"], ["kisayol:uygulama_degistir:sonraki"], ["kisayol:uygulama_degistir:onceki"]],
    pencere: [["kisayol:pencere_tam_ekran"], ["kisayol:pencere_geri"], ["kisayol:pencere_kucult"]],
  };
  const grupAci = { ses: 0, medya: 45, gecis: 90, pencere: 135 };
  for (const [grup, l] of Object.entries(beklenen)) {
    l.forEach((oz, i) => {
      const g = yon(grupAci[grup]);
      const r = kos(kare([...BASLA, ...AC, ...sec(grupAci[grup]), ...yeniden(g), ...sec(i * 90, g)]));
      assert.deepEqual(r.ozet, oz, `${grup} ${i}`);
      const gc = gecisler(r.ciktilar);
      assert.ok(gc.includes("HALKA_ALT") && gc.includes("HALKA_SECIM"), gc.join(","));
      tikYok(r.ozet);
    });
  }
});

test("Halka: El ayarları alt halkası (8 dilim) sayfanın işlerini seçer (kamera dahil); Geri öbür alt halkalardan ana halkaya döner", () => {
  // Geri (ses alt halkasinin solu): ana halka bekler.
  const gs = yon(0), rg = kos(kare([...BASLA, ...AC, ...sec(0), ...yeniden(gs), ...sec(270, gs)]));
  assert.ok(rg.ciktilar.some(o => o.gosterge.halka && o.gosterge.halka.menu === "ana" && o.gosterge.halka.durum === "bekle"), "geri: ana halka bekler");
  assert.deepEqual(rg.ozet, []);
  const g = yon(270); // sol: El ayarlari
  const icler = HALKA_MENU.ayarlar.map(o => o && (o.ayar || o.ic || (o.geri ? "geri" : null)));
  for (let i = 0; i < 8; i++) {
    const r = kos(kare([...BASLA, ...AC, ...sec(270), ...yeniden(g), ...sec(i * 45, g)]));
    if (icler[i] === "geri") {
      assert.ok(r.ciktilar.some(o => o.gosterge.halka && o.gosterge.halka.menu === "ana" && o.gosterge.halka.durum === "bekle"), "geri: ana halka bekler");
      assert.deepEqual(r.ozet, []);
      continue;
    }
    const s = r.ciktilar.find(o => o.gosterge.gecis === "HALKA_SECIM");
    assert.ok(s, `dilim ${i} seçilmedi`);
    assert.equal(s.gosterge.ayarAdi || s.gosterge.ic, icler[i], `dilim ${i}`);
    assert.deepEqual(r.ozet, [], "ayar işleri Go'ya gitmez");
  }
});

test("Halka: alt halkada merkezde ilk bırakma beklemeye alır, ikinci iptal eder; yumruk bekleyen halkayı kapatır", () => {
  // Ses'te duraklayip alt halka (cimdikli) acilir, hic kipirdamadan birakilir: bekle.
  const ust = yon(0);
  let r = kos(kare([...BASLA, ...AC, { ms: 250, poz: "halka_yuzuk", capa: [C, ust] }, { ms: 600, poz: "halka_yuzuk", capa: ust },
    { ms: 150, poz: ["halka_yuzuk", "acik"], capa: ust }, { ms: 300, poz: "acik", capa: ust }]));
  assert.ok(r.ciktilar.at(-1).gosterge.halka && r.ciktilar.at(-1).gosterge.halka.durum === "bekle", "alt halka bekliyor");
  assert.deepEqual(r.ozet, []);
  // Yeniden cimdik, merkezde birakma: iptal.
  r = kos(kare([...BASLA, ...AC, { ms: 250, poz: "halka_yuzuk", capa: [C, ust] }, { ms: 600, poz: "halka_yuzuk", capa: ust },
    { ms: 150, poz: ["halka_yuzuk", "acik"], capa: ust }, { ms: 300, poz: "acik", capa: ust }, ...yeniden(ust),
    { ms: 150, poz: ["halka_yuzuk", "acik"], capa: ust }, { ms: 300, poz: "acik", capa: ust }]));
  assert.ok(gecisler(r.ciktilar).includes("HALKA_IPTAL")); assert.deepEqual(r.ozet, []);
  // Bekleyen alt halka + yumruk: iptal.
  r = kos(kare([...BASLA, ...AC, ...sec(0), { ms: 200, poz: ["acik", "yumruk"], capa: ust }, { ms: 300, poz: "yumruk", capa: ust }]));
  assert.ok(gecisler(r.ciktilar).includes("HALKA_IPTAL")); assert.ok(!r.ozet.some(s => s.startsWith("kisayol")));
});

test("Halka olumsuz: kısa tutma açmaz; oynayan el açmaz; yumruk iptal eder; kapalıyken hiçbir şey; hiçbirinde tık yok", () => {
  // 1) halka_ms'den kisa (300 ms) tutma.
  let r = kos(kare([...BASLA, { ms: 150, poz: ["acik", "halka_yuzuk"], capa: C }, { ms: 250, poz: "halka_yuzuk", capa: C },
    { ms: 150, poz: ["halka_yuzuk", "acik"], capa: C }, { ms: 500, poz: "acik", capa: C }]));
  assert.deepEqual(r.ozet, []); assert.ok(!gecisler(r.ciktilar).includes("HALKA"));
  // 2) Tetik durusu ama el surekli geziniyor (sabit degil).
  const yol = []; for (let i = 0; i < 6; i++) yol.push({ ms: 250, poz: "halka_yuzuk", capa: [{ x: 0.4 + (i % 2) * 0.2, y: 0.55 }, { x: 0.4 + ((i + 1) % 2) * 0.2, y: 0.55 }] });
  r = kos(kare([...BASLA, { ms: 150, poz: ["acik", "halka_yuzuk"], capa: C }, { ms: 50, poz: "halka_yuzuk", capa: { x: 0.4, y: 0.55 } }, ...yol,
    { ms: 150, poz: ["halka_yuzuk", "acik"], capa: C }]));
  assert.deepEqual(r.ozet, []); assert.ok(!gecisler(r.ciktilar).includes("HALKA"), "oynayan elde halka açıldı");
  // 3) Acik halka, yon secili, yumrukla iptal: eylem yok.
  const ust = { x: C.x, y: C.y - 0.25 };
  r = kos(kare([...BASLA, ...AC, { ms: 300, poz: "halka_yuzuk", capa: [C, ust] }, { ms: 200, poz: ["halka_yuzuk", "yumruk"], capa: ust }, { ms: 400, poz: "yumruk", capa: ust }]));
  assert.ok(gecisler(r.ciktilar).includes("HALKA_IPTAL"));
  assert.ok(!r.ozet.some(s => s.startsWith("kisayol")), r.ozet.join(","));
  // 4) Halka kapali: ayni dizi hicbir sey uretmez (yuzuk cimdigi tik degil).
  const s = SENARYOLAR.halka(EKRAN, AYAR);
  r = kos(kare(s.bolumler), { ...AYAR, hareket_halka: "kapali" });
  assert.deepEqual(r.ozet, []);
  // 5) El halka acikken kaybolur: eylem yok, imlec sonra cozulur.
  r = kos(kare([...BASLA, ...AC, { ms: 300, poz: "halka_yuzuk", capa: [C, ust] }, { ms: 400, el: false }, { ms: 600, poz: "acik", capa: C }]));
  assert.ok(!r.ozet.some(s => s.startsWith("kisayol")));
  // 6) Alt halkali dilimden gecip (durmadan) yapragina gitmek alt halka acmaz: mikrofon secilir.
  r = kos(kare([...BASLA, ...AC, { ms: 200, poz: "halka_yuzuk", capa: [C, yon(90)] }, { ms: 200, poz: "halka_yuzuk", capa: [yon(90), yon(180)] },
    { ms: 120, poz: "halka_yuzuk", capa: yon(180) }, { ms: 150, poz: ["halka_yuzuk", "acik"], capa: yon(180) }, { ms: 300, poz: "acik", capa: yon(180) }]));
  assert.deepEqual(r.ozet, ["kisayol:mikrofon_degistir"]);
});

test("Halka üçlü tetik: üçlü çimdiğe geçerken sol tık olmaz, halka açılır ve seçer", () => {
  const ayar = { ...AYAR, halka_tetik: "uclu" };
  const alt = yon(180);
  const { ozet, ciktilar } = kos(kare([...BASLA, { ms: 150, poz: ["acik", "uclu"], capa: C }, { ms: 700, poz: "uclu", capa: C },
    { ms: 300, poz: "uclu", capa: [C, alt] }, { ms: 120, poz: "uclu", capa: alt }, { ms: 150, poz: ["uclu", "acik"], capa: alt },
    { ms: 500, poz: "acik", capa: alt }], ayar), ayar);
  assert.deepEqual(ozet, ["kisayol:mikrofon_degistir"]);
  assert.ok(gecisler(ciktilar).includes("HALKA"));
  // Ayni ayarla olagan sol tik hala calisir (orta parmak uzakta: belirsizlik yok).
  const t = kos(kare([...BASLA, { ms: 150, poz: ["acik", "cimdik_sol"], capa: C }, { ms: 100, poz: "cimdik_sol", capa: C },
    { ms: 150, poz: ["cimdik_sol", "acik"], capa: C }, { ms: 400, poz: "acik", capa: C }], ayar), ayar);
  assert.deepEqual(t.ozet, ["bas:sol", "birak:sol"]);
});

// ------------------------------------------------------------ mikrofon isareti (bindirme)
test("Mikrofon işareti: duruşlar ayırt edilir (başparmak yukarı/aşağı; yumruk ve yan başparmak değil)", () => {
  const f = (poz, aci = 0) => elOzellikleri(elUret({ poz, aci }), AYAR);
  assert.equal(f("bas_yukari").poz, "bas_yukari");
  assert.equal(f("bas_asagi").poz, "bas_asagi");
  assert.equal(f("yumruk").poz, "yumruk");
  assert.notEqual(f("otostop").poz, "bas_yukari"); assert.notEqual(f("otostop").poz, "bas_asagi");
  // Dik duran yumruk her donuste (±90 dahil) basparmak isareti sayilmaz.
  for (const aci of [-90, -45, 0, 45, 90, 180]) {
    const p = f("yumruk", aci).poz;
    assert.ok(p !== "bas_yukari" && p !== "bas_asagi", `yumruk ${aci}°: ${p}`);
  }
  // Acik avuc, cimdik, iki parmak: hicbiri.
  for (const poz of ["acik", "cimdik_sol", "iki", "halka_yuzuk"]) assert.ok(!/^bas_/.test(f(poz).poz), poz);
  // 20 derece egik basparmak hala sayilir; yumruk benzeri (cimdik baslamaz).
  assert.equal(f("bas_yukari", 20).poz, "bas_yukari");
  assert.ok(f("bas_asagi").kivrikSayi >= 3);
});

for (const [kip, ayar] of [["mutlak", AYAR], ["goreli", GORELI]]) {
  test(`[${kip}] Mikrofon işareti: başparmak aşağı tut → kapat, yukarı tut → aç; tık yok, duraklama yok`, () => {
    const s = SENARYOLAR.mik(EKRAN, ayar);
    const { ozet, ciktilar } = kos(kare(s.bolumler, ayar), ayar);
    assert.deepEqual(ozet, s.beklenen);
    assert.ok(!gecisler(ciktilar).includes("DURAKLADI"), "başparmak işareti yumruk sayıldı");
    assert.ok(ciktilar.some(o => o.gosterge.mik && o.gosterge.mik.durum === "aday" && o.gosterge.mik.ilerleme > 0.4 && o.gosterge.mik.yon === "kapat"));
    // Isaret tutulurken imlec donuk.
    const tut = ciktilar.filter(o => o.gosterge.mik && o.gosterge.mik.durum === "aday" && o.hedef);
    assert.ok(tut.length > 5 && tut.every(o => o.hedef.x === tut[0].hedef.x && o.hedef.y === tut[0].hedef.y) || kip === "goreli");
  });
}

test("Mikrofon işareti olumsuz: yumruk, geçerken başparmak, savrulan başparmak, yan başparmak, ayar kapalı", () => {
  // 1) Yumruk 1,2 sn: DURAKLADI olur, mikrofon kisayolu yok.
  let r = kos(kare([...BASLA, { ms: 200, poz: ["acik", "yumruk"], capa: C }, { ms: 1200, poz: "yumruk", capa: C }, { ms: 300, poz: ["yumruk", "acik"], capa: C }]));
  assert.ok(!r.ozet.some(s => s.includes("mikrofon")), r.ozet.join(",")); assert.ok(gecisler(r.ciktilar).includes("DURAKLADI"));
  // 2) Gecerken basparmak: 400 ms (mik_ms 800'den kisa).
  r = kos(kare([...BASLA, { ms: 150, poz: ["acik", "bas_asagi"], capa: C }, { ms: 400, poz: "bas_asagi", capa: C }, { ms: 150, poz: ["bas_asagi", "acik"], capa: C }, { ms: 400, poz: "acik", capa: C }]));
  assert.deepEqual(r.ozet, []);
  // 3) Basparmak asagi ama el surekli savruluyor (sabit degil).
  const yol = []; for (let i = 0; i < 6; i++) yol.push({ ms: 200, poz: "bas_asagi", capa: [{ x: 0.35 + (i % 2) * 0.3, y: 0.55 }, { x: 0.35 + ((i + 1) % 2) * 0.3, y: 0.55 }] });
  r = kos(kare([...BASLA, { ms: 150, poz: ["acik", "bas_asagi"], capa: { x: 0.35, y: 0.55 } }, ...yol, { ms: 150, poz: ["bas_asagi", "acik"], capa: C }]));
  assert.deepEqual(r.ozet, [], "savrulan başparmak tetikledi");
  // 4) Yan basparmak ("otostop") 1,2 sn.
  r = kos(kare([...BASLA, { ms: 150, poz: ["acik", "otostop"], capa: C }, { ms: 1200, poz: "otostop", capa: C }, { ms: 150, poz: ["otostop", "acik"], capa: C }]));
  assert.ok(!r.ozet.some(s => s.includes("mikrofon")), r.ozet.join(","));
  // 5) Ayar kapali: ayni senaryo hicbir sey uretmez.
  const s = SENARYOLAR.mik(EKRAN, AYAR);
  r = kos(kare(s.bolumler), { ...AYAR, mik_isareti: "kapali" });
  assert.deepEqual(r.ozet, []);
  // 6) Tutmaya devam: tek tetik (yeniden yapmadan ikinci kez olmaz).
  r = kos(kare([...BASLA, { ms: 150, poz: ["acik", "bas_asagi"], capa: C }, { ms: 3500, poz: "bas_asagi", capa: C }, { ms: 150, poz: ["bas_asagi", "acik"], capa: C }]));
  assert.deepEqual(r.ozet, ["kisayol:mikrofon_kapat"]);
});

test("Mikrofon işareti BEKLEME'de ve DURAKLADI'da da çalışır (fare girdisi değil); el kontrolü kapalıyken çalışmaz", () => {
  // BEKLEME (acik avuc yok): dogrudan basparmak asagi.
  let r = kos(kare([{ ms: 300, el: false }, { ms: 1200, poz: "bas_asagi", capa: C }, { ms: 300, el: false }]));
  assert.deepEqual(r.ozet, ["kisayol:mikrofon_kapat"]);
  // Ana anahtar kapali (Go'nun kisayolu): hicbir sey.
  const h = new IslemHatti(AYAR, EKRAN);
  h.denetleyici.hariciAyarla({ kapali: true });
  const ey = [];
  for (const k of kare([{ ms: 1500, poz: "bas_asagi", capa: C }])) ey.push(...h.adim(k.t, [k.el]).cikti.eylemler);
  assert.deepEqual(ey, []);
  // Saf sinif: dinlenme ve birakma.
  const m = new MikIsareti(), a = { mik_isareti: "acik", mik_ms: 800 };
  let t = 0, e = [];
  const adim = (poz, ms) => { for (const s = t; t < s + ms; t += 33) { const x = m.adim(t, poz, true, a); if (x.eylem) e.push(x.eylem); } };
  adim("bas_asagi", 900); adim(null, 100); adim("bas_asagi", 900);
  assert.deepEqual(e, ["mikrofon_kapat"], "300 ms bırakmadan yeniden tetiklendi");
  adim(null, 2000); adim("bas_yukari", 900);
  assert.deepEqual(e, ["mikrofon_kapat", "mikrofon_ac"]);
});

// ------------------------------------------------------------ sag tik secenekleri
test("Sağ tık 'uzun': kıpırdamadan uzun tutma sağ tık, kısa çimdik sol tık, tut-ve-sürükle sol sürükleme", () => {
  const ayar = { ...AYAR, sag_tik: "uzun", surukleme: "tut" };
  let r = kos(kare([...BASLA, { ms: 150, poz: ["acik", "cimdik_sol"], capa: C }, { ms: 1100, poz: "cimdik_sol", capa: C },
    { ms: 150, poz: ["cimdik_sol", "acik"], capa: C }, { ms: 400, poz: "acik", capa: C }], ayar), ayar);
  assert.deepEqual(r.ozet, ["bas:sag", "birak:sag"]);
  r = kos(kare([...BASLA, { ms: 150, poz: ["acik", "cimdik_sol"], capa: C }, { ms: 100, poz: "cimdik_sol", capa: C },
    { ms: 150, poz: ["cimdik_sol", "acik"], capa: C }, { ms: 400, poz: "acik", capa: C }], ayar), ayar);
  assert.deepEqual(r.ozet, ["bas:sol", "birak:sol"]);
  // Orta parmak cimdigi bu kipte hicbir sey yapmaz.
  r = kos(kare([...BASLA, { ms: 150, poz: ["acik", "cimdik_sag"], capa: C }, { ms: 150, poz: "cimdik_sag", capa: C },
    { ms: 150, poz: ["cimdik_sag", "acik"], capa: C }, { ms: 400, poz: "acik", capa: C }], ayar), ayar);
  assert.deepEqual(r.ozet, []);
  // Tut (450 ms) ve surukle: sol bas temas noktasinda, imlec sonra yurur; sag tik yok.
  const D1 = { x: C.x - 0.15, y: C.y };
  r = kos(kare([...BASLA, { ms: 150, poz: ["acik", "cimdik_sol"], capa: C }, { ms: 450, poz: "cimdik_sol", capa: C },
    { ms: 500, poz: "cimdik_sol", capa: [C, D1] }, { ms: 300, poz: "cimdik_sol", capa: D1 }, { ms: 150, poz: ["cimdik_sol", "acik"], capa: D1 },
    { ms: 300, poz: "acik", capa: D1 }], ayar), ayar);
  assert.deepEqual(r.ozet, ["bas:sol", "birak:sol"]);
  const bas = r.eylemler.find(x => x.e.t === "bas"), birak = r.eylemler.find(x => x.e.t === "birak");
  assert.ok(Math.hypot(birak.hedef.x - bas.hedef.x, birak.hedef.y - bas.hedef.y) > 100, "sürükleme imleci taşımadı");
});

test("Sağ tık 'yuzuk': başparmak + yüzük sağ tık; orta parmak çimdiği bir şey yapmaz", () => {
  const ayar = ayarDuzelt({ ...AYAR, sag_tik: "yuzuk" }, TANIM, "sag_tik");
  assert.equal(ayar.halka_tetik, "uclu");
  let r = kos(kare([...BASLA, { ms: 150, poz: ["acik", "halka_yuzuk"], capa: C }, { ms: 120, poz: "halka_yuzuk", capa: C },
    { ms: 150, poz: ["halka_yuzuk", "acik"], capa: C }, { ms: 400, poz: "acik", capa: C }], ayar), ayar);
  assert.deepEqual(r.ozet, ["bas:sag", "birak:sag"]);
  r = kos(kare([...BASLA, { ms: 150, poz: ["acik", "cimdik_sag"], capa: C }, { ms: 150, poz: "cimdik_sag", capa: C },
    { ms: 150, poz: ["cimdik_sag", "acik"], capa: C }, { ms: 400, poz: "acik", capa: C }], ayar), ayar);
  assert.deepEqual(r.ozet, []);
});

// ------------------------------------------------------------ surukleme "tut"
for (const [kip, temel] of [["mutlak", AYAR], ["goreli", GORELI]]) {
  test(`[${kip}] Sürükleme 'tut': hemen oynayan çimdik tıktır (imleç donuk), tutup oynayan sürükler`, () => {
    const ayar = { ...temel, surukleme: "tut" };
    const D1 = { x: C.x - 0.15, y: C.y };
    // Hemen oynayan: imlec bas'tan birak'a dek ayni yerde.
    let r = kos(kare([...BASLA, { ms: 150, poz: ["acik", "cimdik_sol"], capa: C }, { ms: 60, poz: "cimdik_sol", capa: C },
      { ms: 300, poz: "cimdik_sol", capa: [C, D1] }, { ms: 150, poz: ["cimdik_sol", "acik"], capa: D1 }, { ms: 300, poz: "acik", capa: D1 }], ayar), ayar);
    assert.deepEqual(r.ozet, ["bas:sol", "birak:sol"]);
    const tb = r.eylemler.find(x => x.e.t === "bas").t, tk = r.eylemler.find(x => x.e.t === "birak").t;
    const h = r.ciktilar.filter(o => o.t >= tb && o.t <= tk).map(o => o.hedef);
    assert.ok(h.every(p => p.x === h[0].x && p.y === h[0].y), "hızlı tıkta imleç sürüklendi");
    // Ayni dizi "kopma" kipinde surukler (eski davranis).
    r = kos(kare([...BASLA, { ms: 150, poz: ["acik", "cimdik_sol"], capa: C }, { ms: 60, poz: "cimdik_sol", capa: C },
      { ms: 300, poz: "cimdik_sol", capa: [C, D1] }, { ms: 150, poz: ["cimdik_sol", "acik"], capa: D1 }, { ms: 300, poz: "acik", capa: D1 }], { ...ayar, surukleme: "kopma" }), { ...ayar, surukleme: "kopma" });
    const b2 = r.eylemler.find(x => x.e.t === "bas"), k2 = r.eylemler.find(x => x.e.t === "birak");
    assert.ok(Math.hypot(k2.hedef.x - b2.hedef.x, k2.hedef.y - b2.hedef.y) > 50, "kopma kipinde sürükleme olmadı");
    // Tutup (400 ms) oynayan surukler; gosterge "surukHazir" yanar.
    r = kos(kare([...BASLA, { ms: 150, poz: ["acik", "cimdik_sol"], capa: C }, { ms: 400, poz: "cimdik_sol", capa: C },
      { ms: 400, poz: "cimdik_sol", capa: [C, D1] }, { ms: 200, poz: "cimdik_sol", capa: D1 }, { ms: 150, poz: ["cimdik_sol", "acik"], capa: D1 },
      { ms: 300, poz: "acik", capa: D1 }], ayar), ayar);
    const b3 = r.eylemler.find(x => x.e.t === "bas"), k3 = r.eylemler.find(x => x.e.t === "birak");
    assert.ok(Math.hypot(k3.hedef.x - b3.hedef.x, k3.hedef.y - b3.hedef.y) > 50, "tutulan çimdik sürüklemedi");
    assert.ok(r.ciktilar.some(o => o.gosterge.surukHazir));
  });
}

// ------------------------------------------------------------ kenar kutusu
test("Kenar kutusu: avuç ortada ama parmaklar kenarda → kavrama (kutu); capa kipinde değil", () => {
  const ust = { x: 0.5, y: 0.3 }; // parmak uclari ~0,03'te
  for (const [olcu, bek] of [["kutu", true], ["capa", false]]) {
    const ayar = { ...GORELI, kenar_olcusu: olcu, kenar_bandi: 0.05 };
    const { ciktilar } = kos(kare([...BASLA, { ms: 400, poz: "acik", capa: [C, ust] }, { ms: 300, poz: "acik", capa: ust }], ayar), ayar);
    const son = ciktilar[ciktilar.length - 1];
    assert.equal(son.gosterge.kenar, bek, olcu);
    assert.ok(son.gosterge.kutu.ust < 0.05, "kutu üstü");
  }
  assert.ok(kavramaBirakma({ kenar_olcusu: "kutu", kenar_bandi: 0.05 }) < kavramaBirakma({ kenar_olcusu: "capa", kenar_bandi: 0.05 }));
});

// ------------------------------------------------------------ el tercihi ve kimlik
test("El tercihi: iki el birlikte görününce sağ / sol / ilk", () => {
  const sagEl = elUret({ poz: "acik", capa: { x: 0.3, y: 0.5 } }), solEl = elUret({ poz: "acik", capa: { x: 0.7, y: 0.5 }, ayna: true });
  for (const [tercih, sira, bekX] of [["sag", [solEl, sagEl], 0.3], ["sol", [sagEl, solEl], 0.7], ["ilk", [solEl, sagEl], null]]) {
    const iz = new ElIzleyici();
    let son;
    for (let i = 0; i < 4; i++) son = iz.guncelle(i * 33, sira, 1500, tercih);
    const b = son.eller.find(e => e.birincil);
    assert.ok(b, tercih);
    if (bekX !== null) assert.equal(b.el, bekX === 0.3 ? sagEl : solEl, tercih);
    else assert.equal(b.el, sira[0], "ilk: MediaPipe sırasında ilk gelen (aynı karede doğanlarda)");
  }
});

test("Kimlik korunumu: birbirinin önünden geçen iki el kimliğini değiştirmez", () => {
  const iz = new ElIzleyici();
  const kimlikA = new Set(), kimlikB = new Set();
  for (let i = 0; i <= 24; i++) {
    const s = i / 24, ax = 0.3 + 0.4 * s, bx = 0.7 - 0.4 * s;
    const A = elUret({ poz: "acik", capa: { x: ax, y: 0.5 } }), B = elUret({ poz: "acik", capa: { x: bx, y: 0.515 } }); // ayni etiket
    const sira = i % 2 ? [A, B] : [B, A]; // MediaPipe sirasi kararsiz
    const r = iz.guncelle(i * 33, sira, 1500);
    if (i < 3) continue;
    for (const e of r.eller) {
      if (e.el === A) kimlikA.add(e.kimlik); else kimlikB.add(e.kimlik);
    }
  }
  assert.equal(kimlikA.size, 1, "A kimliği değişti: " + [...kimlikA]);
  assert.equal(kimlikB.size, 1, "B kimliği değişti: " + [...kimlikB]);
  assert.notDeepEqual([...kimlikA], [...kimlikB]);
});

// ------------------------------------------------------------ iki el: yakinlastirma
const S0 = { x: 0.38, y: 0.55 }, L0 = { x: 0.62, y: 0.55 };
const ikisi = (ms, pozS, pozL, sc, lc) => ({ ms, eller: [{ poz: pozS, capa: sc }, { poz: pozL, capa: lc, ayna: true }] });
const IKI_BASLA = [{ ms: 300, el: false }, { ms: 600, poz: "acik", capa: S0 }, ikisi(300, "acik", "acik", S0, L0)];

for (const [kip, temel] of [["mutlak", AYAR], ["goreli", GORELI]]) {
  test(`[${kip}] İki el yakınlaştırma: senaryo yakınlaştırır ve uzaklaştırır; tık yok; imleç donuk`, () => {
    const ayar = { ...temel, hareket_yakinlastir: "acik" };
    const s = SENARYOLAR.iki_el(EKRAN, ayar);
    const { ozet, ciktilar, eylemler } = kos(kare(s.bolumler, ayar), ayar);
    assert.deepEqual(ozet, s.beklenen);
    const ileri = eylemler.filter(x => x.e.ad === "yakinlastir").reduce((t, x) => t + x.e.adim, 0);
    const geri = eylemler.filter(x => x.e.ad === "uzaklastir").reduce((t, x) => t + x.e.adim, 0);
    assert.ok(ileri >= 2 && ileri <= 4 && geri === ileri, `${ileri} ileri, ${geri} geri`);
    const etkin = ciktilar.filter(o => o.gosterge.ikiEl && o.gosterge.ikiEl.durum === "etkin");
    assert.ok(etkin.length > 10);
    assert.ok(etkin.every(o => o.hedef.x === etkin[0].hedef.x && o.hedef.y === etkin[0].hedef.y), "iki el hareketinde imleç oynadı");
  });
}

test("İki el yakınlaştırma olumsuz: yalnız birincil çimdik tık olur; kısa çift çimdik hiçbir şey; kapalıyken eski davranış", () => {
  const ayar = { ...AYAR, hareket_yakinlastir: "acik" };
  // 1) Oteki el acik avuc: birincilin cimdigi olagan tik.
  let r = kos(kare([...IKI_BASLA, ikisi(150, ["acik", "cimdik_sol"], "acik", S0, L0), ikisi(100, "cimdik_sol", "acik", S0, L0),
    ikisi(150, ["cimdik_sol", "acik"], "acik", S0, L0), ikisi(400, "acik", "acik", S0, L0)], ayar), ayar);
  assert.deepEqual(r.ozet, ["bas:sol", "birak:sol"]);
  // 2) Iki cimdik 200 ms (< iki_el_ms) ve birakma: ne yakinlastirma ne tik.
  r = kos(kare([...IKI_BASLA, ikisi(150, ["acik", "cimdik_sol"], ["acik", "cimdik_sol"], S0, L0), ikisi(120, "cimdik_sol", "cimdik_sol", S0, L0),
    ikisi(150, ["cimdik_sol", "acik"], ["cimdik_sol", "acik"], S0, L0), ikisi(500, "acik", "acik", S0, L0)], ayar), ayar);
  assert.deepEqual(r.ozet, []);
  // 3) Uzaklik degismeden (ikisi birlikte kayar) tutulan cift cimdik: yakinlastirma yok.
  const kay = (p) => ({ x: p.x - 0.1, y: p.y });
  r = kos(kare([...IKI_BASLA, ikisi(150, ["acik", "cimdik_sol"], ["acik", "cimdik_sol"], S0, L0), ikisi(400, "cimdik_sol", "cimdik_sol", S0, L0),
    ikisi(400, "cimdik_sol", "cimdik_sol", [S0, kay(S0)], [L0, kay(L0)]), ikisi(150, ["cimdik_sol", "acik"], ["cimdik_sol", "acik"], kay(S0), kay(L0))], ayar), ayar);
  assert.deepEqual(r.ozet, []);
  // 4) Hareket kapali: senaryo eski davranisla birincilin cimdigini tik (surukleme) yapar, kisayol yok.
  const s = SENARYOLAR.iki_el(EKRAN, AYAR);
  r = kos(kare(s.bolumler), AYAR);
  assert.ok(!r.ozet.some(x => x.startsWith("kisayol")));
  assert.ok(r.ozet.includes("bas:sol"));
});

// ------------------------------------------------------------ iki el: pencere
test("İki el pencere: avuçları yana açmak büyütür, birleştirmek geri alır", () => {
  const ayar = { ...AYAR, hareket_pencere: "acik" };
  const yakinS = { x: 0.44, y: 0.55 }, yakinL = { x: 0.56, y: 0.55 }, uzakS = { x: 0.24, y: 0.55 }, uzakL = { x: 0.76, y: 0.55 };
  const dizi = (s0, l0, s1, l1) => kare([{ ms: 300, el: false }, { ms: 600, poz: "acik", capa: s0 }, ikisi(500, "acik", "acik", s0, l0),
    ikisi(300, "acik", "acik", [s0, s1], [l0, l1]), ikisi(400, "acik", "acik", s1, l1), { ms: 400, poz: "acik", capa: s1 }], ayar);
  let r = kos(dizi(yakinS, yakinL, uzakS, uzakL), ayar);
  assert.deepEqual(r.ozet, ["kisayol:pencere_tam_ekran"]);
  r = kos(dizi(uzakS, uzakL, { x: 0.4, y: 0.55 }, { x: 0.6, y: 0.55 }), ayar);
  assert.deepEqual(r.ozet, ["kisayol:pencere_geri"]);
});

test("İki el pencere olumsuz: birlikte kayan avuçlar, yavaş açma, kısa tutma hiçbir şey yapmaz", () => {
  const ayar = { ...AYAR, hareket_pencere: "acik" };
  const yS = { x: 0.44, y: 0.55 }, yL = { x: 0.56, y: 0.55 };
  // 1) Iki avuc ayni yone kayar (uzaklik sabit).
  let r = kos(kare([{ ms: 300, el: false }, { ms: 600, poz: "acik", capa: yS }, ikisi(500, "acik", "acik", yS, yL),
    ikisi(300, "acik", "acik", [yS, { x: 0.24, y: 0.55 }], [yL, { x: 0.36, y: 0.55 }]), ikisi(400, "acik", "acik", { x: 0.24, y: 0.55 }, { x: 0.36, y: 0.55 })], ayar), ayar);
  assert.deepEqual(r.ozet, []);
  // 2) Yavas acma (2,5 sn; hareket 1,5 sn'de suresi dolar).
  r = kos(kare([{ ms: 300, el: false }, { ms: 600, poz: "acik", capa: yS }, ikisi(500, "acik", "acik", yS, yL),
    ikisi(2500, "acik", "acik", [yS, { x: 0.24, y: 0.55 }], [yL, { x: 0.76, y: 0.55 }])], ayar), ayar);
  assert.deepEqual(r.ozet, []);
  // 3) Avuclar iki_el_ms'den kisa (200 ms) yan yana, hemen acilir.
  r = kos(kare([{ ms: 300, el: false }, { ms: 600, poz: "acik", capa: yS }, ikisi(200, "acik", "acik", yS, yL),
    ikisi(250, "acik", "acik", [yS, { x: 0.24, y: 0.55 }], [yL, { x: 0.76, y: 0.55 }])], ayar), ayar);
  assert.deepEqual(r.ozet, []);
});

// ------------------------------------------------------------ iki el: tut ve tasi
test("İki el tut ve taşı: iki yumruk birlikte gezince pencere taşınır (toplam ≈ el yolu × ekran/kamera)", () => {
  const ayar = { ...AYAR, hareket_tasi: "acik" };
  const sag = (p) => ({ x: p.x - 0.1, y: p.y + 0.05 }); // aynasiz x azalir: kullanicinin sagi
  const { ozet, eylemler, ciktilar } = kos(kare([...IKI_BASLA, ikisi(150, ["acik", "yumruk"], ["acik", "yumruk"], S0, L0),
    ikisi(400, "yumruk", "yumruk", S0, L0), ikisi(500, "yumruk", "yumruk", [S0, sag(S0)], [L0, sag(L0)]), ikisi(500, "yumruk", "yumruk", sag(S0), sag(L0)),
    ikisi(150, ["yumruk", "acik"], ["yumruk", "acik"], sag(S0), sag(L0)), ikisi(300, "acik", "acik", sag(S0), sag(L0))], ayar), ayar);
  assert.deepEqual(ozet, ["kisayol:pencere_tasi"]);
  const dx = eylemler.reduce((t, x) => t + (x.e.dx || 0), 0), dy = eylemler.reduce((t, x) => t + (x.e.dy || 0), 0);
  yakin(dx, 0.1 * W * 3, 12, "dx"); yakin(dy, 0.05 * H * 3, 12, "dy");
  assert.ok(!ciktilar.some(o => o.durum === DURUM.DURAKLADI), "iki yumruk tek el duraklatması sayıldı");
});

test("İki el taşı olumsuz: tek yumruk duraklatır; kısa çift yumruk ve kapalı ayar taşımaz", () => {
  const ayar = { ...AYAR, hareket_tasi: "acik" };
  // 1) Tek yumruk (oteki acik): DURAKLADI, tasima yok.
  let r = kos(kare([...IKI_BASLA, ikisi(150, ["acik", "yumruk"], "acik", S0, L0), ikisi(400, "yumruk", "acik", S0, L0)], ayar), ayar);
  assert.deepEqual(r.ozet, []); assert.ok(r.ciktilar.some(o => o.durum === DURUM.DURAKLADI));
  // 2) Iki yumruk 200 ms ve acilma.
  r = kos(kare([...IKI_BASLA, ikisi(100, ["acik", "yumruk"], ["acik", "yumruk"], S0, L0), ikisi(150, "yumruk", "yumruk", S0, L0),
    ikisi(150, ["yumruk", "acik"], ["yumruk", "acik"], S0, L0), ikisi(400, "acik", "acik", S0, L0)], ayar), ayar);
  assert.ok(!r.ozet.some(x => x.startsWith("kisayol")));
  // 3) Ayar kapali: iki yumruk tasimaz (birincil duraklar).
  r = kos(kare([...IKI_BASLA, ikisi(150, ["acik", "yumruk"], ["acik", "yumruk"], S0, L0), ikisi(800, "yumruk", "yumruk", [S0, { x: 0.28, y: 0.55 }], [L0, { x: 0.52, y: 0.55 }])]));
  assert.ok(!r.ozet.some(x => x.startsWith("kisayol")));
});

// ------------------------------------------------------------ savurma ve sallama
for (const [kip, temel] of [["mutlak", AYAR], ["goreli", GORELI]]) {
  test(`[${kip}] Savurma ve sallama: senaryo sonraki uygulama ve masaüstü üretir; tık yok`, () => {
    const ayar = { ...temel, ...HAREKET_HEPSI };
    const s = SENARYOLAR.savurma(EKRAN, ayar);
    const { ozet, ciktilar } = kos(kare(s.bolumler, ayar), ayar);
    assert.deepEqual(ozet, s.beklenen);
    if (kip === "goreli") {
      // Savurmanin kaydirdigi imlec geri alinir: savurmadan sonraki hedef baslangica yakin.
      const i = ciktilar.findIndex(o => o.gosterge.gecis === "FIRLAT");
      const once = ciktilar.slice(0, i).filter(o => o.hedef).pop();
      const ileri = ciktilar.slice(0, i).reduce((m, o) => (o.hedef ? Math.max(m, Math.hypot(o.hedef.x - once.hedef.x, o.hedef.y - once.hedef.y)) : m), 0);
      const sonra = ciktilar[i].hedef, bas = ciktilar.slice(0, i).filter(o => o.hedef && o.t < ciktilar[i].t - 450).pop().hedef;
      assert.ok(Math.hypot(sonra.x - bas.x, sonra.y - bas.y) < 40, `imleç geri alınmadı (${JSON.stringify(sonra)} / ${JSON.stringify(bas)}, ileri ${ileri})`);
    }
  });
}

test("Savurma olumsuz: yavaş hareket, sürekli gezinen el, yumrukla savurma ve kapalı ayar uygulama değiştirmez", () => {
  const ayar = { ...AYAR, hareket_firlat: "acik" };
  const sag = { x: 0.12, y: 0.55 };
  // 1) Ayni mesafe 1 sn'de (yavas).
  let r = kos(kare([...BASLA, { ms: 400, poz: "acik", capa: C }, { ms: 1000, poz: "acik", capa: [C, sag] }, { ms: 500, poz: "acik", capa: sag }], ayar), ayar);
  assert.deepEqual(r.ozet, []);
  // 2) El zaten hizla gidip geliyor (sakin baslangic yok), sonra hizli savurma.
  const gez = []; for (let i = 0; i < 4; i++) gez.push({ ms: 150, poz: "acik", capa: [{ x: 0.5 + (i % 2) * 0.12, y: 0.55 }, { x: 0.5 + ((i + 1) % 2) * 0.12, y: 0.55 }] });
  r = kos(kare([...BASLA, ...gez, { ms: 200, poz: "acik", capa: [C, sag] }, { ms: 500, poz: "acik", capa: sag }], ayar), ayar);
  assert.ok(!r.ozet.some(x => x.startsWith("kisayol:uygulama")), r.ozet.join(","));
  // 3) Iki parmak durusuyla (acik avuc degil; kaydirma) hizli savurma: kisayol yok.
  r = kos(kare([...BASLA, { ms: 400, poz: "acik", capa: C }, { ms: 60, poz: ["acik", "iki"], capa: C }, { ms: 300, poz: "iki", capa: C },
    { ms: 200, poz: "iki", capa: [C, sag] }, { ms: 300, poz: "iki", capa: sag }], ayar), ayar);
  assert.ok(!r.ozet.some(x => x.startsWith("kisayol")));
  // 4) Ayar kapali: senaryo hicbir kisayol uretmez.
  const s = SENARYOLAR.savurma(EKRAN, AYAR);
  r = kos(kare(s.bolumler), AYAR);
  assert.deepEqual(r.ozet, []);
});

test("Sallama olumsuz: iki vuruş, yer değiştiren zikzak ve dikey sallama masaüstünü göstermez", () => {
  const ayar = { ...AYAR, hareket_sallama: "acik" };
  const sv = new Savurma();
  const kos2 = (noktalar) => { sv.sifirla(); sv.sonAtis = -Infinity; let s = null; noktalar.forEach((n, i) => { s = s || sv.adim(i * 33, n, true, W, ayar); }); return s; };
  const zik = (n, gen, kay = 0, dikey = false) => {
    const l = []; for (let i = 0; i < 20; i++) l.push({ x: 320, y: 200 }); // sakin
    for (let v = 0; v < n; v++) for (let k = 0; k < 5; k++) {
      const s = (v % 2 ? 1 - k / 5 : k / 5) * gen;
      l.push(dikey ? { x: 320, y: 200 + s } : { x: 320 + s + kay * (v * 5 + k), y: 200 });
    }
    return l;
  };
  assert.ok(kos2(zik(6, 80)), "olumlu (6 vuruş) tetiklemeli");
  assert.equal(kos2(zik(2, 80)), null, "iki vuruş");
  assert.equal(kos2(zik(6, 80, 9)), null, "yer değiştiren zikzak");
  assert.equal(kos2(zik(6, 80, 0, true)), null, "dikey sallama");
});

// ------------------------------------------------------------ kalibrasyon
// kalibrasyonKos: kullanici ekrandaki yonergeye uyar: her kare, kalibrasyonun
// o anki adimina gore uret(adim, i) ile uretilir (null: el yok). En cok 20 sn.
function kalibrasyonKos(uret) {
  const k = new Kalibrasyon();
  let d = k.durum(), adim = -1, i = 0;
  for (let t = 0; t < 20000 && !d.bitti; t += 33) {
    if (d.ad !== (adim === -1 ? null : KALIBRASYON_ADIMLARI[adim].ad)) { adim = KALIBRASYON_ADIMLARI.findIndex(a => a.ad === d.ad); i = 0; }
    const y = uret(d.ad, i++);
    d = k.ilerle(t, y === null ? null : elOzellikleri(elUret({ yerel: y }), AYAR));
  }
  return d;
}
// cimdikDongusu: 1,2 sn'lik dongu: 300 ms kapan, 300 ms tut, 300 ms ac, 300 ms acik.
const cimdikDongusu = (i) => {
  const ms = (i * 33) % 1200;
  if (ms < 300) return karistir(POZLAR.acik, POZLAR.cimdik_sol, ms / 300);
  if (ms < 600) return POZLAR.cimdik_sol;
  if (ms < 900) return karistir(POZLAR.cimdik_sol, POZLAR.acik, (ms - 600) / 300);
  return POZLAR.acik;
};
test("Kalibrasyon: açık avuç, üç çimdik, yumruk → sıralı ve aralıkta eşikler; bu eşiklerle tık çalışır", () => {
  const d = kalibrasyonKos((ad, i) => ad === "acik" ? POZLAR.acik : ad === "yumruk" ? POZLAR.yumruk : cimdikDongusu(i));
  assert.ok(d.bitti && d.sonuc.tamam, JSON.stringify(d.sonuc));
  const a = d.sonuc.ayar;
  assert.ok(a.kapanma < a.acilma && a.acilma < a.yaklasma, JSON.stringify(a));
  assert.ok(a.kivrik_oran < a.acik_oran);
  assert.ok(d.sonuc.olcum.dongu >= 3);
  const duz = ayarDuzelt({ ...AYAR, ...a }, TANIM, "");
  for (const k of Object.keys(a)) yakin(duz[k], a[k], 0.011, k); // olcum araliklar icinde
  // Kalibre esiklerle: tik calisir, yumruk tik degildir.
  const r = kos(kare([...BASLA, { ms: 150, poz: ["acik", "cimdik_sol"], capa: C }, { ms: 100, poz: "cimdik_sol", capa: C },
    { ms: 150, poz: ["cimdik_sol", "acik"], capa: C }, { ms: 300, poz: "acik", capa: C }, { ms: 200, poz: ["acik", "yumruk"], capa: C },
    { ms: 300, poz: "yumruk", capa: C }], duz), duz);
  assert.deepEqual(r.ozet, ["bas:sol", "birak:sol"]);
  assert.equal(KALIBRASYON_ADIMLARI.length, 3);
});

test("Kalibrasyon olumsuz: çimdik yapılmazsa, el görünmezse ya da yumruk açık avuçtan ayrılmazsa başarısız (ayar önerilmez)", () => {
  let d = kalibrasyonKos((ad) => ad === "yumruk" ? POZLAR.yumruk : POZLAR.acik);
  assert.ok(d.bitti && !d.sonuc.tamam && !d.sonuc.ayar, JSON.stringify(d.sonuc));
  assert.match(d.sonuc.neden, /çimdik/);
  d = kalibrasyonKos((ad) => ad === "acik" ? POZLAR.acik : null);
  assert.equal(d.bitti, false, "elsiz kareler adımı bitirmemeli (süre eldeki ilk kareden başlar)");
  assert.equal(d.ad, "cimdik");
  d = kalibrasyonKos((ad, i) => ad === "cimdik" ? cimdikDongusu(i) : POZLAR.acik);
  assert.ok(d.bitti && !d.sonuc.tamam && !d.sonuc.ayar);
  assert.match(d.sonuc.neden, /yumruk/);
});

// ------------------------------------------------------------ istatistik
test("Çimdik istatistiği: tık sayısı, sürükleme, oranlar", () => {
  const s = SENARYOLAR.tam(EKRAN, AYAR);
  const { h } = kos(senaryoKareleri(s.bolumler, AYAR, EKRAN), AYAR);
  const i = h.denetleyici.cimdikIstat();
  assert.equal(i.sayi, 5); // 4 sol (tik, cift tik x2, surukleme) + 1 sag
  assert.equal(i.surukleme, 1);
  assert.ok(i.en_dusuk_ort > 0 && i.en_dusuk_ort <= i.oran_bas_ort && i.oran_bas_ort < AYAR.kapanma);
  assert.ok(i.sure_ort_ms > 30);
});

function yakin(a, b, e, ileti) { assert.ok(Math.abs(a - b) <= e, `${ileti ?? ""} ${a} ≈ ${b} (±${e})`); }

// ------------------------------------------------------------ tut ve firlat (Asama 13.8)
const SALON = { id: "tv_0000000000b1", ad: "Salon TV", tur: "tv", kabul: ["baglanti"] };
const OFIS = { id: "aj_0000000000a1", ad: "Ofis PC", tur: "ajan", kabul: ["baglanti", "metin", "dosya"] };
const TF = { ...AYAR, hareket_tut_firlat: "acik", firlat_sag: "Salon TV", firlat_yukari: "ofis", tut_firlat_ms: 1000 };
// atis: yumruk sakin tutulur (tut), sonra a dereceye (0 yukari, 90 sag) px hizla.
const atis = (a, px = 260, ms = 180, m = C) => [{ ms: 300, poz: ["acik", "yumruk"], capa: m }, { ms: 500, poz: "yumruk", capa: m },
  { ms, poz: "yumruk", capa: [m, yon(a, px, m)] }];
const sonra = (bolumler) => bolumler; // okunurluk

test("Tut ve fırlat: yumruğu tut, sağa savur → geri sayım, sonra fırlat (savurma); tık yok", () => {
  cihazlarAyarla([OFIS, SALON]);
  try {
    const son = yon(90, 260);
    const r = kos(kare([...BASLA, ...atis(90), ...sonra([{ ms: 300, poz: "yumruk", capa: son }, { ms: 1200, poz: "acik", capa: son }])], TF), TF);
    assert.deepEqual(r.ozet, ["firlat:tv_0000000000b1:savurma"]);
    tikYok(r.ozet);
    const aday = r.ciktilar.find(o => o.gosterge.firlatOlay && o.gosterge.firlatOlay.tur === "aday");
    assert.ok(aday && aday.gosterge.firlatOlay.ad === "Salon TV" && aday.gosterge.firlatOlay.yon === "sag");
    assert.ok(r.ciktilar.some(o => o.gosterge.firlat && o.gosterge.firlat.kalan > 0 && o.gosterge.firlat.ad === "Salon TV"), "geri sayım gösterilir");
    assert.ok(r.ciktilar.some(o => o.gosterge.firlatOlay && o.gosterge.firlatOlay.tur === "gonder"));
    // yukari: parca eslesmesi ("ofis" → Ofis PC); el atistan sonra kadrajdan cikar: geri sayim surer
    const r2 = kos(kare([...BASLA, ...atis(0, 160), { ms: 1300, el: false }], TF), TF);
    assert.deepEqual(r2.ozet, ["firlat:aj_0000000000a1:savurma"]);
  } finally { cihazlarAyarla(null); }
});

test("Tut ve fırlat olumsuz: iptal (aç + yeniden yumruk), yavaş, sakin olmayan, açık avuçla, atanmamış yön, kapalı ayar, BEKLEME", () => {
  cihazlarAyarla([OFIS, SALON]);
  try {
    const son = yon(90, 260);
    // iptal: el acilip yeniden yumruk
    let r = kos(kare([...BASLA, ...atis(90), { ms: 250, poz: "acik", capa: son }, { ms: 400, poz: "yumruk", capa: son }, { ms: 1200, poz: "acik", capa: son }], TF), TF);
    assert.deepEqual(r.ozet, [], "iptal edildi");
    assert.ok(r.ciktilar.some(o => o.gosterge.firlatOlay && o.gosterge.firlatOlay.tur === "iptal"));
    // yavas tasima (yumrukla eli tasimak): firlatma degil
    r = kos(kare([...BASLA, ...atis(90, 260, 900), { ms: 1200, poz: "acik", capa: son }], TF), TF);
    assert.deepEqual(r.ozet, [], "yavaş");
    // sakin degil: yumruk yapar yapmaz savur
    r = kos(kare([...BASLA, { ms: 200, poz: ["acik", "yumruk"], capa: C }, { ms: 180, poz: "yumruk", capa: [C, son] }, { ms: 1200, poz: "acik", capa: son }], TF), TF);
    assert.deepEqual(r.ozet, [], "sakin başlangıç yok");
    // acik avucla savurma (Savurma kapali): firlatma degil
    r = kos(kare([...BASLA, { ms: 500, poz: "acik", capa: C }, { ms: 180, poz: "acik", capa: [C, son] }, { ms: 1200, poz: "acik", capa: son }], TF), TF);
    assert.ok(!r.ozet.some(x => x.startsWith("firlat")), "açık avuç: " + r.ozet.join(","));
    // atanmamis yon (sol): yalniz bildirilir
    r = kos(kare([...BASLA, ...atis(270), { ms: 1200, poz: "acik", capa: yon(270, 260) }], TF), TF);
    assert.deepEqual(r.ozet, []);
    assert.ok(r.ciktilar.some(o => o.gosterge.firlatOlay && o.gosterge.firlatOlay.tur === "yok" && o.gosterge.firlatOlay.yon === "sol"));
    // ayar kapali
    r = kos(kare([...BASLA, ...atis(90), { ms: 1200, poz: "acik", capa: son }], { ...TF, hareket_tut_firlat: "kapali" }), { ...TF, hareket_tut_firlat: "kapali" });
    assert.deepEqual(r.ozet, []);
    // BEKLEME (el kontrolu baslamadan): yok
    r = kos(kare([{ ms: 300, el: false }, ...atis(90), { ms: 1200, poz: "acik", capa: son }], TF), TF);
    assert.deepEqual(r.ozet, []);
    // 0.7.18: goreli imlec kipinde (pencere ve bindirme) tut ve firlat yok:
    // yumrukla eli hizla tasimak "kavrama"dir; aday bile olusmaz.
    for (const g of [{ ...TF, imlec_kipi: "goreli" }, { ...TF, el_gorunum: "bindirme", bindirme_imlec_kipi: "goreli" }]) {
      assert.equal(tutFirlatEtkin(g), false);
      r = kos(kare([...BASLA, ...atis(90), { ms: 1200, poz: "acik", capa: son }], g), g);
      assert.deepEqual(r.ozet.filter(x => x.startsWith("firlat")), [], "göreli kip");
      assert.ok(!r.ciktilar.some(o => o.gosterge.firlatOlay || o.gosterge.firlat), "göreli kipte aday/geri sayım yok");
    }
    assert.equal(tutFirlatEtkin(TF), true);
    assert.equal(tutFirlatEtkin({ ...TF, el_gorunum: "bindirme", bindirme_imlec_kipi: "mutlak", imlec_kipi: "goreli" }), true);
    // listede olmayan cihaz
    cihazlarAyarla([OFIS]);
    r = kos(kare([...BASLA, ...atis(90), { ms: 1200, poz: "acik", capa: son }], TF), TF);
    assert.deepEqual(r.ozet, []);
    assert.ok(r.ciktilar.some(o => o.gosterge.firlatOlay && o.gosterge.firlatOlay.tur === "listede_yok"));
  } finally { cihazlarAyarla(null); }
});

test("TutFirlat saf: dört yön; çapraz ve kısa atış sayılmaz; hedef adı eşleşmesi", () => {
  const dene = (dx, dy, ms = 180) => {
    const tf = new TutFirlat();
    let r = null;
    for (let t = 0; t <= 600; t += 33) r = tf.adim(t, { x: 320, y: 180 }, true, 640, 360) || r;
    for (let t = 633, i = 1; t <= 633 + ms; t += 33, i++) {
      const k = Math.min(1, (t - 600) / ms);
      r = tf.adim(t, { x: 320 + dx * k, y: 180 + dy * k }, true, 640, 360) || r;
    }
    return r && r.yon;
  };
  assert.equal(dene(250, 0), "sag"); assert.equal(dene(-250, 0), "sol");
  assert.equal(dene(0, -150), "yukari"); assert.equal(dene(0, 150), "asagi");
  assert.equal(dene(200, 180), null, "çapraz");
  assert.equal(dene(120, 0), null, "kısa");
  assert.equal(dene(250, 0, 600), null, "yavaş");
  cihazlarAyarla([OFIS, SALON, { id: "aj_0000000000a2", ad: "Salon PC", tur: "ajan", kabul: ["dosya"] }]);
  try {
    assert.equal(firlatHedefiBul("salon tv").id, SALON.id);
    assert.equal(firlatHedefiBul("SALON"), null, "belirsiz parça");
    assert.equal(firlatHedefiBul("OFİS").id, OFIS.id);
    assert.equal(firlatHedefiBul(""), null);
  } finally { cihazlarAyarla(null); }
});

// ------------------------------------------------------------ imlec capasi: parmak ucu (0.7.18)
// Capa avuctayken ekranin ustune uzaninca parmaklar kadrajdan cikiyordu. Imlec basparmak
// ucu ile isaret ucunun ortasinda gorunur ama avucun kati cercevesinden
// hesaplanir: parmak bukulmesi imleci oynatmaz.
const BP = { ...AYAR, el_gorunum: "bindirme", bindirme_imlec_kipi: "mutlak", imlec_capasi: "parmak", bindirme_kenar_payi: 0.1, bindirme_ust_payi: 0.2, hareket_halka: "acik", mik_isareti: "kapali" };
const BA = { ...BP, imlec_capasi: "avuc" };
const ucOrtasi = (lm) => ({ x: (lm[N.BAS_UC].x + lm[N.ISARET_UC].x) / 2, y: (lm[N.BAS_UC].y + lm[N.ISARET_UC].y) / 2 });
const yerelLm = (p) => p.map(([x, y]) => ({ x, y }));
const mesafe = (a, b) => Math.hypot(a.x - b.x, a.y - b.y);
const pxMesafe = (a, b) => Math.hypot((a.x - b.x) * W, (a.y - b.y) * H);

test("Parmak ucu çapası: varsayılan; sentetik açık elde uç ortası; avuç çerçevesine bağlı (her duruşta aynı yer); dönme, ayna, ölçek", () => {
  assert.equal(VARSAYILAN.imlec_capasi, "parmak");
  assert.ok(VARSAYILAN.bindirme_ust_payi >= 0.15 && VARSAYILAN.bindirme_ust_payi <= 0.25);
  const c = parmakCapasi(yerelLm(POZLAR.acik));
  assert.ok(mesafe(c, ucOrtasi(yerelLm(POZLAR.acik))) < 0.01, "açık elde uç ortası (cm)");
  const o = parmakOfsetiOlc(yerelLm(POZLAR.acik));
  assert.ok(Math.abs(o.x - PARMAK_OFSETI.x) < 1e-3 && Math.abs(o.y - PARMAK_OFSETI.y) < 1e-3, JSON.stringify(o));
  // Avuc noktalari her durusta ayni: capa cimdikte, yumrukta, iki parmakta, halkada yerinde.
  for (const p of ["cimdik_sol", "cimdik_sag", "yumruk", "iki", "halka_yuzuk", "uclu", "bas_yukari"]) {
    const d = p === "bas_yukari" ? null : parmakCapasi(yerelLm(POZLAR[p]));
    if (d) assert.ok(mesafe(d, c) < 1e-9, p);
  }
  // Goruntude: donme, ayna (sol el), olcek: imlec yine uc ortasinda.
  for (const sec of [{}, { aci: 25 }, { ayna: true }, { olcekPx: 16 }, { aci: -30, ayna: true }]) {
    const el = elUret({ poz: "acik", ...sec });
    assert.ok(pxMesafe(parmakCapasi(el.lm, PARMAK_OFSETI, W, H), ucOrtasi(el.lm)) < 0.05, JSON.stringify(sec));
  }
  // elUret capaTuru "parmak": verilen capa imlec capasidir.
  const el = elUret({ poz: "cimdik_sol", capa: { x: 0.3, y: 0.4 }, capaTuru: "parmak", aci: 10 });
  assert.ok(pxMesafe(parmakCapasi(el.lm, PARMAK_OFSETI, W, H), { x: 0.3, y: 0.4 }) < 1e-6);
});

test("Parmak ucu imleci (bindirme, mutlak): hologramda uç ortasının üstünde; çimdik, yavaş çimdik, sağ tık, yumruk, iki parmak, halka imleci kaydırmaz", () => {
  const css = hologramEslemesi(BP, W, H, EKRAN.genislik, EKRAN.yukseklik);
  for (const [poz, ms] of [["cimdik_sol", 150], ["cimdik_sol", 400], ["cimdik_sag", 150], ["yumruk", 200], ["iki", 150], ["halka_yuzuk", 150]]) {
    for (const sec of [{}, { aci: -20, ayna: true }]) {
      const tut = poz === "halka_yuzuk" ? 700 : 400; // halka halka_ms (500) tutulunca acilir
      const k = kare([{ ms: 300, el: false }, { ms: 1200, poz: "acik", capa: C }, { ms, poz: ["acik", poz], capa: C }, { ms: tut, poz, capa: C },
        { ms: 150, poz: [poz, "acik"], capa: C }, { ms: 600, poz: "acik", capa: C }], BP, sec);
      const r = kos(k, BP);
      const once = r.ciktilar.filter(o => o.t < 1500 && o.hedef).at(-1), kareOnce = k.filter(x => x.t < 1500 && x.el).at(-1);
      // Duran acik elde imlec hologramdaki uc ortasinin ustunde (DPR 1: fiziksel = CSS).
      assert.ok(mesafe(once.hedef, kameradanEkrana(ucOrtasi(kareOnce.el.lm), css)) <= 1.5, `${poz} ${JSON.stringify(sec)}: imleç uç ortasından ${mesafe(once.hedef, kameradanEkrana(ucOrtasi(kareOnce.el.lm), css)).toFixed(1)} px`);
      let enCok = 0;
      for (const o of r.ciktilar) if (o.t >= 1500 && o.t < 1500 + ms + tut + 150 && o.hedef) enCok = Math.max(enCok, mesafe(o.hedef, once.hedef));
      assert.ok(enCok <= 1, `${poz} ${ms} ms ${JSON.stringify(sec)}: imleç ${enCok.toFixed(1)} px kaydı`);
      if (poz === "cimdik_sol" || poz === "cimdik_sag") {
        const bas = r.eylemler.find(x => x.e.t === "bas");
        assert.ok(bas && mesafe(bas.hedef, once.hedef) <= 1, `${poz}: tık nişandan ${bas && mesafe(bas.hedef, once.hedef).toFixed(1)} px`);
      }
      if (poz === "yumruk") assert.ok(r.ciktilar.some(o => o.durum === DURUM.DURAKLADI));
      if (poz === "halka_yuzuk") assert.ok(r.ciktilar.some(o => o.gosterge.halka && o.gosterge.halka.merkez), "halka açıldı");
    }
  }
});

test("Parmak ucu imleci: gürültülü duran elde titreme avuç çapasına yakın (uçlar avuçtan titrek); gürültülü çimdikte tık yerinde", () => {
  const sec = { gurultu: 1.5, uc: 2.5, ortak: 1.0, ilinti: 0.6, tohum: 5 };
  // Ayni el (avuc capasi C'de) iki capayla; dort tohumun ortalamasi (olu bolge
  // esiginde kucuk sapmalar tohuma gore oynar).
  const sapma = (ayar) => {
    let top = 0;
    for (const tohum of [5, 6, 7, 8]) {
      const k = senaryoKareleri([{ ms: 300, el: false }, { ms: 5600, poz: "acik", capa: C }], { ...ayar, imlec_capasi: "avuc" }, EKRAN, { ...sec, tohum });
      const c = kos(k, ayar).ciktilar.filter(o => o.t > 1200 && o.hedef);
      const m = { x: c.reduce((s, o) => s + o.hedef.x, 0) / c.length, y: c.reduce((s, o) => s + o.hedef.y, 0) / c.length };
      top += Math.sqrt(c.reduce((s, o) => s + mesafe(o.hedef, m) ** 2, 0) / c.length);
    }
    return top / 4;
  };
  const avuc = sapma(BA), parmak = sapma(BP), ham = (() => {
    // Karsilastirma: uc ortasi dogrudan (kati cerceve olmadan) imlec olsaydi.
    const a = { ...BP };
    let top = 0;
    for (const tohum of [5, 6, 7, 8]) {
      const h = new IslemHatti(a, EKRAN);
      h.denetleyici._imlecCapasi = (el) => ucOrtasi(el.lm);
      h.imlecBildir({ x: 960, y: 540 });
      const c = [];
      for (const kk of senaryoKareleri([{ ms: 300, el: false }, { ms: 5600, poz: "acik", capa: C }], { ...a, imlec_capasi: "avuc" }, EKRAN, { ...sec, tohum })) {
        const { cikti } = h.adim(kk.t, kk.el ? [kk.el] : []);
        if (cikti.hedef) h.imlecBildir(cikti.hedef);
        if (kk.t > 1200 && cikti.hedef) c.push(cikti.hedef);
      }
      const m = { x: c.reduce((s, o) => s + o.x, 0) / c.length, y: c.reduce((s, o) => s + o.y, 0) / c.length };
      top += Math.sqrt(c.reduce((s, o) => s + mesafe(o, m) ** 2, 0) / c.length);
    }
    return top / 4;
  })();
  assert.ok(parmak <= avuc * 2 + 0.5 && parmak <= 2.5, `parmak ${parmak.toFixed(2)} px, avuç ${avuc.toFixed(2)} px, ham uç ortası ${ham.toFixed(2)} px`);
  assert.ok(parmak < ham, `katı çerçeve ham uç ortasından az titremeli: ${parmak.toFixed(2)} / ${ham.toFixed(2)} px`);
  const r = kos(kare([{ ms: 300, el: false }, { ms: 1200, poz: "acik", capa: C }, { ms: 150, poz: ["acik", "cimdik_sol"], capa: C }, { ms: 300, poz: "cimdik_sol", capa: C },
    { ms: 150, poz: ["cimdik_sol", "acik"], capa: C }, { ms: 500, poz: "acik", capa: C }], BP, sec), BP);
  const once = r.ciktilar.filter(o => o.t < 1500 && o.hedef).at(-1), bas = r.eylemler.find(x => x.e.t === "bas");
  assert.ok(bas && mesafe(bas.hedef, once.hedef) <= 3, `tık nişandan ${bas && mesafe(bas.hedef, once.hedef).toFixed(1)} px`);
});

test("Kenar payı (parmak ucu): imleç ekranın üst kenarındayken parmaklar kadrajda; altta avuç kökleri kadrajda; avuçta üstte parmaklar dışarıdaydı", () => {
  const p = eslemePaylari(BP);
  assert.ok(Math.abs(p.yan - 0.15) < 1e-9 && p.ust === 0.2 && p.alt === 0.1, JSON.stringify(p));
  assert.deepEqual(eslemePaylari(BA), { yan: 0.1, ust: 0.1, alt: 0.1 }, "avuç: eski simetrik pay");
  // Varsayilanlarla olcek yatayda ve dikeyde esit (iskelet uzamaz).
  const e = hologramEslemesi(BP, W, H, EKRAN.genislik, EKRAN.yukseklik);
  assert.ok(Math.abs(e.sx / W - e.sy / H) < 1e-9, `ölçek ${e.sx / W} / ${e.sy / H}`);
  const yerles = (ayar, nokta) => {
    const capa = imlectenCapaya(nokta, ayar, EKRAN);
    return elUret({ poz: "acik", capa, capaTuru: ayar.imlec_capasi === "parmak" ? "parmak" : "avuc" });
  };
  const ust = yerles(BP, { x: 960, y: 0 });
  const enUst = Math.min(...ust.lm.map(q => q.y));
  assert.ok(enUst >= 0, `üstte parmak ucu kadraj dışında: ${enUst.toFixed(3)}`);
  const alt = yerles(BP, { x: 960, y: 1079 });
  assert.ok(Math.max(alt.lm[N.ISARET_MCP].y, alt.lm[N.SERCE_MCP].y, alt.lm[N.ORTA_MCP].y) <= 1, "altta avuç kökleri kadrajda");
  const eski = yerles(BA, { x: 960, y: 0 });
  assert.ok(Math.min(...eski.lm.map(q => q.y)) < -0.1, "avuç çapasında üstte parmaklar kadraj dışındaydı");
  // Sol ve sag kenar: imlec kenarda iken el (iki elde de serce tarafi) kadrajda.
  for (const x of [0, 1919]) {
    for (const ayna of [false, true]) {
      const capa = imlectenCapaya({ x, y: 540 }, BP, EKRAN), y = elUret({ poz: "acik", capa, capaTuru: "parmak", ayna });
      assert.ok(y.lm.every(q => q.x >= -0.01 && q.x <= 1.01), `yan kenar ${x} ${ayna ? "sol el" : "sağ el"}: ${Math.min(...y.lm.map(q => q.x)).toFixed(3)}–${Math.max(...y.lm.map(q => q.x)).toFixed(3)}`);
    }
  }
});

test("Parmak ucu ofseti öğrenilir: başka biçimli elde imleç ~3 sn'de gerçek uç ortasına gelir, sonra duran elde oynamaz; çimdikte kaymaz", () => {
  // Basparmagi daha icerde, isareti biraz uzun bir el (bulusma noktasi uc ortasina yakin).
  const acik = POZLAR.acik.map(q => [...q]);
  acik[N.BAS_UC] = [-4.6, 7.0, -1.0]; acik[N.BAS_IP] = [-4.0, 5.6, -0.9]; acik[N.ISARET_UC] = [-3.4, 15.8, 0];
  const cimdik = POZLAR.cimdik_sol.map(q => [...q]);
  cimdik[N.BAS_UC] = [-4.2, 10.9, -3.3]; cimdik[N.ISARET_UC] = [-4.1, 11.3, -3.4];
  const kareler = [];
  let t = 0;
  for (const b of [{ ms: 300, el: false }, { ms: 6000, yerel: acik }, { ms: 300, gecis: [acik, cimdik] }, { ms: 300, yerel: cimdik }, { ms: 200, gecis: [cimdik, acik] }, { ms: 600, yerel: acik }]) {
    const n = Math.round(b.ms / (1000 / 30));
    for (let i = 0; i < n; i++, t += 1000 / 30) {
      if (b.el === false) { kareler.push({ t, el: null }); continue; }
      const yerel = b.gecis ? karistir(b.gecis[0], b.gecis[1], n > 1 ? i / (n - 1) : 1) : b.yerel;
      kareler.push({ t, el: elUret({ yerel, capa: C }) });
    }
  }
  const r = kos(kareler, BP);
  const css = hologramEslemesi(BP, W, H, EKRAN.genislik, EKRAN.yukseklik);
  const fark = (tt) => {
    const i = r.ciktilar.findLastIndex(o => o.t <= tt && o.hedef);
    return mesafe(r.ciktilar[i].hedef, kameradanEkrana(ucOrtasi(kareler[i].el.lm), css));
  };
  assert.ok(fark(1000) > 40, `öğrenmeden önce varsayılan ofset farklı: ${fark(1000).toFixed(1)} px`);
  assert.ok(fark(4000) <= 12, `öğrendikten sonra uç ortasından ${fark(4000).toFixed(1)} px`);
  const sakin = r.ciktilar.filter(o => o.t > 4000 && o.t < 6250 && o.hedef);
  assert.ok(sakin.every(o => o.hedef.x === sakin[0].hedef.x && o.hedef.y === sakin[0].hedef.y), "öğrendikten sonra duran elde imleç oynamamalı");
  let adim = 0;
  for (let i = 1; i < r.ciktilar.length; i++) if (r.ciktilar[i].hedef && r.ciktilar[i - 1].hedef && r.ciktilar[i].t < 6250) adim = Math.max(adim, mesafe(r.ciktilar[i].hedef, r.ciktilar[i - 1].hedef));
  assert.ok(adim <= 6, `öğrenirken imleç sıçradı: ${adim.toFixed(1)} px`);
  const nisan = sakin.at(-1).hedef, bas = r.eylemler.find(x => x.e.t === "bas");
  assert.ok(bas && mesafe(bas.hedef, nisan) <= 1, `çimdik nişandan ${bas && mesafe(bas.hedef, nisan).toFixed(1)} px`);
});
