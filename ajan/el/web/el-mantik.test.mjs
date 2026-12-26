// el-mantik.test.mjs — saf islevlerin Node sinamalari (tarayici gerekmez).
// Calistirma: node --test ajan/el/web/el-mantik.test.mjs
// (Go sinamasi ajan/el/el_test.go, node varsa bunu da kosar.)
//
// Sinamalar GONDERILEN VARSAYILANLARA DAYANMAZ: her sinama kullandigi
// ayarlari SABIT'ten (ya da kendi ekleriyle) alir; ayar-tanim.json'daki
// varsayilanlar inceltilince sinama kirilmaz. Varsayilanlari yalniz
// "Varsayılanlar ..." sinamasi denetler (aralikta mi, kurallara uygun mu).

import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import {
  TekEuro, alfa, eslestir, eslestirTers, oluBolge, Cimdik, elOzellikleri, elMakul, ElIzleyici, IslemHatti,
  DURUM, ayarDuzelt, eylemOzeti, Olcer, capaNoktasi, goreliKazanc, kavramaBirakma,
} from "./el-mantik.mjs";
import { POZLAR, elUret, karistir, senaryoKareleri, SENARYOLAR, tohumlu, goreliBeklenen } from "./sentetik.mjs";

const TANIM = JSON.parse(readFileSync(new URL("./ayar-tanim.json", import.meta.url), "utf8"));
const VARSAYILAN = Object.fromEntries(TANIM.map(t => [t.ad, t.varsayilan]));
// SABIT: sinamalarin dayandigi butun ayarlar, acikca.
const SABIT = {
  imlec_kipi: "mutlak",
  kenar_sol: 0.2, kenar_sag: 0.2, kenar_ust: 0.2, kenar_alt: 0.2, kazanc: 1.0,
  min_kesim: 1.0, beta: 0.03, d_kesim: 1.0, olu_bolge_kamera: 1.0, olu_bolge_px: 4, hareket_esigi: 30,
  goreli_kazanc: 1.5, goreli_en_kazanc: 10, goreli_diz: 120, goreli_us: 1.2, kenar_bandi: 0.1,
  kapanma: 0.28, acilma: 0.40, yaklasma: 0.55, sicrama_ms: 30, birakma_ms: 90, dondurma_ms: 120, kopma_px: 25,
  cift_tik_ms: 300, kayma_ms: 120, baslat_ms: 400, devam_ms: 200, yumruk_ms: 200, kaydirma_ms: 150, kaydirma_hizi: 3,
  kayip_birak_ms: 500, kayip_ms: 1500, acik_oran: 1.55, kivrik_oran: 1.15, el_sayisi: 1, hiz_siniri_px: 300,
  guven_esigi: 0.65, fare_duraklatma_ms: 2000, yumusatma: "acik", kamera_en_az_fps: 24, kamera_pozlama: "otomatik", kamera_pozlama_suresi: 300,
  // Asama 8.3a / 13: bu dosyadaki sinamalar eski (tek el) davranisi sinar;
  // yeni hareketler el-hareket.test.mjs'de.
  hareket_halka: "kapali", hareket_yakinlastir: "kapali", hareket_pencere: "kapali", hareket_tasi: "kapali",
  hareket_firlat: "kapali", hareket_sallama: "kapali", sag_tik: "orta", surukleme: "kopma", el_tercihi: "ilk", kenar_olcusu: "capa",
  uzun_tik_ms: 800, surukleme_bekle_ms: 350, halka_tetik: "yuzuk", halka_ms: 500, iki_el_ms: 300, yakinlastirma_adimi: 0.15,
  // Bindirme: gorunum sayfanin isidir; mikrofon isareti bu dosyada kapali.
  el_gorunum: "pencere", bindirme_saydamlik: 0.85, bindirme_renk: "camgobegi", bindirme_monitor: "imlec", mik_isareti: "kapali", mik_ms: 800, kamera_adi: "",
  // Bindirme mutlak imleci (bu dosyada gorunum pencere: imlec_kipi gecerli).
  bindirme_imlec_kipi: "mutlak", bindirme_kenar_payi: 0.1,
  imlec_capasi: "avuc", bindirme_ust_payi: 0.2, // 0.7.18: eski sinamalar avuc capasiyla; parmak ucu ayri sinanir
  hareket_tut_firlat: "kapali", firlat_sag: "", firlat_sol: "", firlat_yukari: "", firlat_asagi: "", tut_firlat_ms: 1500,
};
const AYAR = { ...VARSAYILAN, ...SABIT };
const GORELI = { ...AYAR, imlec_kipi: "goreli", min_kesim: 0.5 };
const KIPLER = [["mutlak", AYAR], ["goreli", GORELI]];
const EKRAN = { sol: 0, ust: 0, genislik: 1920, yukseklik: 1080 };
const yakin = (a, b, e, ileti) => assert.ok(Math.abs(a - b) <= e, `${ileti ?? ""} ${a} ≈ ${b} (±${e})`);
const uz = (a, b) => Math.hypot(a.x - b.x, a.y - b.y);

// kos: kare dizisini IslemHatti'ndan gecirir. goImlec: Go'nun bildirdigi
// gercek imlec (goreli kip ondan baslar); kanca: her kareden once. Go gibi,
// hedef degisince imleci oraya goturmus sayip geri bildirir.
function kos(kareler, ayar = AYAR, ekran = EKRAN, kanca = null, goImlec = { x: 960, y: 540 }) {
  const h = new IslemHatti(ayar, ekran);
  if (goImlec) h.imlecBildir(goImlec);
  const ciktilar = [], eylemler = [];
  let onceki = null;
  for (const k of kareler) {
    if (kanca) kanca(k.t, h);
    const eller = Array.isArray(k.eller) ? k.eller : (k.el ? [k.el] : []);
    const { cikti } = h.adim(k.t, eller);
    if (cikti.hedef && (!onceki || onceki.x !== cikti.hedef.x || onceki.y !== cikti.hedef.y)) h.imlecBildir(cikti.hedef);
    if (cikti.hedef) onceki = cikti.hedef;
    ciktilar.push({ t: k.t, ...cikti });
    for (const e of cikti.eylemler) eylemler.push({ t: k.t, e, hedef: cikti.hedef });
  }
  return { ciktilar, eylemler, ozet: eylemOzeti(eylemler.map(x => x.e)), h };
}

function senaryo(ad, ayar = AYAR, ekran = EKRAN, sec = {}) {
  const s = SENARYOLAR[ad](ekran, ayar);
  return { s, ...kos(senaryoKareleri(s.bolumler, ayar, ekran, sec), ayar, ekran) };
}

const hedefler = (c, t0 = -Infinity, t1 = Infinity) => c.filter(o => o.hedef && o.t >= t0 && o.t < t1).map(o => o.hedef);
const aralik = (h) => Math.max(Math.max(...h.map(p => p.x)) - Math.min(...h.map(p => p.x)), Math.max(...h.map(p => p.y)) - Math.min(...h.map(p => p.y)));

// ------------------------------------------------------------ varsayilanlar
test("Varsayılanlar: tanım aralığında, seçenekte; kapanma < açılma < yaklaşma", () => {
  for (const t of TANIM) {
    if (t.tur === "secim") assert.ok(t.secenekler.includes(t.varsayilan), t.ad);
    else if (t.tur === "metin") assert.ok(typeof t.varsayilan === "string" && t.en_cok > 0, t.ad); // kamera adi (bos: otomatik)
    else assert.ok(t.en_az <= t.varsayilan && t.varsayilan <= t.en_cok && t.adim > 0, t.ad);
  }
  const v = VARSAYILAN;
  assert.ok(v.kapanma < v.acilma && v.acilma < v.yaklasma);
  assert.ok(v.goreli_kazanc <= v.goreli_en_kazanc && v.kivrik_oran < v.acik_oran && v.kayip_birak_ms <= v.kayip_ms);
  assert.ok(v.kenar_sol + v.kenar_sag <= 0.9 && v.kenar_ust + v.kenar_alt <= 0.9);
  // SABIT butun tanimlari kapsamali (yeni ayar eklenince sinamalar onu acikca secsin).
  assert.deepEqual(TANIM.map(t => t.ad).filter(a => !(a in SABIT)), []);
});

// ------------------------------------------------------------ One Euro
test("One Euro: bağımsız Python uygulamasının değerleri", () => {
  // python: alpha(c,te)=1/(1+1/(2*pi*c*te)); turev onceki HAM degerden.
  const ts = [0, 0.033, 0.066, 0.1, 0.15, 0.2, 0.3], xs = [0, 1, 1, 2, 5, 5, 4];
  const bek1 = [0, 0.239688436, 0.413665149, 0.866985615, 2.905681288, 3.846635959, 3.92339681];
  const bek2 = [0, 0.100092985, 0.189220903, 0.383041306, 1.162860653, 1.781455099, 2.34476604];
  for (const [p, bek] of [[[1.0, 0.1, 1.0], bek1], [[0.5, 0.007, 1.0], bek2]]) {
    const f = new TekEuro(...p);
    xs.forEach((x, i) => yakin(f.suz(x, ts[i]), bek[i], 1e-8, `adım ${i}`));
  }
  yakin(alfa(1, 0.1), 0.3858695450950375, 1e-12);
});

test("One Euro: ilk örnek aynen, aynı zaman damgası çıktıyı değiştirmez", () => {
  const f = new TekEuro(1, 0, 1);
  assert.equal(f.suz(5, 1), 5);
  const a = f.suz(6, 1.1);
  assert.equal(f.suz(100, 1.1), a);
  assert.equal(f.suz(100, 1.0), a);
});

// ------------------------------------------------------------ esleme
test("Eşleme: aynalı, kenar payları, kazanç, kırpma, ters eşleme", () => {
  const a = AYAR;
  const o = eslestir({ x: 0.5, y: 0.5 }, a, EKRAN);
  yakin(o.x, 959.5, 1e-9); yakin(o.y, 539.5, 1e-9);
  // Ham goruntude solda (x kucuk) olan el, aynali goruntude sagdadir.
  assert.ok(eslestir({ x: 0.3, y: 0.5 }, a, EKRAN).x > 1500);
  // Ic dikdortgenin koseleri (aynali sol ust = ham x 0.8, y 0.2) monitorun koselerine.
  const su = eslestir({ x: 0.8, y: 0.2 }, a, EKRAN);
  yakin(su.x, 0, 1e-9); yakin(su.y, 0, 1e-9);
  const sa = eslestir({ x: 0.2, y: 0.8 }, a, EKRAN);
  yakin(sa.x, 1919, 1e-9); yakin(sa.y, 1079, 1e-9);
  // Disari kirpilir.
  assert.deepEqual(eslestir({ x: 1.0, y: 0.0 }, a, EKRAN), { x: 0, y: 0 });
  assert.deepEqual(eslestir({ x: -1, y: 2 }, a, EKRAN), { x: 1919, y: 1079 });
  // Kazanc 2: ic dikdortgenin ortasina 0.25 uzaklik kenara varir.
  const k = { ...a, kazanc: 2 };
  yakin(eslestir({ x: 0.35, y: 0.5 }, k, EKRAN).x, 1919, 1e-9);
  // Eksi kokenli monitor ve ters esleme.
  const m = { sol: -1920, ust: -200, genislik: 1920, yukseklik: 1200 };
  for (const p of [{ x: -1500, y: 100 }, { x: -10, y: 900 }, { x: -960, y: 400 }]) {
    const q = eslestir(eslestirTers(p, a, m), a, m);
    yakin(q.x, p.x, 1e-6); yakin(q.y, p.y, 1e-6);
  }
});

test("Ölü bölge: tasma, sıçrama yok", () => {
  let o = oluBolge(null, { x: 10, y: 10 }, 4);
  assert.deepEqual(o, { x: 10, y: 10 });
  assert.equal(oluBolge(o, { x: 13, y: 10 }, 4), o);
  o = oluBolge(o, { x: 20, y: 10 }, 4);
  assert.deepEqual(o, { x: 16, y: 10 });
});

// ------------------------------------------------------------ cimdik
test("Çimdik: gecikmeli eşik ve sıçrama önleme", () => {
  const c = new Cimdik(AYAR);
  const olaylar = [];
  const adim = (r, t, ek) => { const o = c.adim(r, t, ek); if (o) olaylar.push([o, t]); };
  // Kapanma esigi altina tek karelik dalis: kapanmaz.
  adim(1.0, 0); adim(0.2, 33); adim(0.5, 66); adim(0.2, 100); adim(0.6, 133);
  assert.deepEqual(olaylar, []);
  // Kapanma ile acilma arasinda titreme (0.30–0.38): durum degismez.
  adim(0.2, 200); adim(0.2, 233);
  assert.deepEqual(olaylar, [["bas", 233]]);
  for (let i = 0; i < 20; i++) adim(i % 2 ? 0.30 : 0.38, 266 + i * 33);
  assert.equal(olaylar.length, 1);
  // Acilma esiginin ustune tek kare: birakmaz (birakma_ms = 90 ms).
  adim(0.5, 1000); adim(0.3, 1033); adim(0.5, 1066); adim(0.5, 1100);
  assert.equal(olaylar.length, 1);
  adim(0.5, 1133); adim(0.5, 1166);
  assert.deepEqual(olaylar[1], ["birak", 1166]);
  assert.equal(c.durum, "yaklasiyor");
  adim(0.9, 1200);
  assert.equal(c.durum, "acik");
});

test("Çimdik: hızlı elde açılma eşiği gevşer", () => {
  const c = new Cimdik(AYAR);
  c.adim(0.1, 0); c.adim(0.1, 40);
  assert.equal(c.durum, "kapali");
  // 0.48 > acilma (0.40) ama < 0.40 + 0.15: hizli elde birakmaz.
  for (let t = 100; t < 400; t += 33) assert.equal(c.adim(0.48, t, 0.15), null);
  assert.equal(c.durum, "kapali");
  let o = null;
  for (let t = 400; t < 600 && !o; t += 33) o = c.adim(0.48, t, 0);
  assert.equal(o, "birak");
});

// ------------------------------------------------------------ duruslar
test("Duruşlar: her el, ayna, dönme, yalnız görüntü noktası", () => {
  const bek = { acik: "acik", yumruk: "yumruk", iki: "iki", cimdik_sol: "diger", cimdik_sag: "diger" };
  for (const [poz, b] of Object.entries(bek)) {
    for (const ayna of [false, true]) {
      for (const aci of [-25, 0, 25]) {
        const el = elUret({ poz, ayna, aci, capa: { x: 0.4, y: 0.55 } });
        for (const e of [el, { ...el, dunya: undefined }]) {
          const f = elOzellikleri(e, AYAR);
          assert.equal(f.poz, b, `${poz} ayna=${ayna} açı=${aci} dünya=${!!e.dunya}`);
          if (poz === "cimdik_sol") assert.ok(f.cimdikSol < AYAR.kapanma && f.cimdikSag > AYAR.acilma);
          if (poz === "cimdik_sag") assert.ok(f.cimdikSag < AYAR.kapanma);
          if (poz === "yumruk") assert.ok(f.cimdikSol < AYAR.kapanma, "yumrukta oran tek başına çimdik gibi görünür (kapı gerekli)");
        }
      }
    }
  }
});

test("Çapa noktası çimdikte oynamaz; üretilen el istenen çapada", () => {
  const capa = { x: 0.37, y: 0.61 };
  for (const poz of Object.keys(POZLAR)) {
    const c = capaNoktasi(elUret({ poz, capa }).lm);
    yakin(c.x, capa.x, 1e-9); yakin(c.y, capa.y, 1e-9);
  }
});

test("Hayalet el süzgeci", () => {
  assert.equal(elMakul(elUret({ poz: "acik" })).makul, true);
  assert.equal(elMakul(elUret({ poz: "yumruk", ayna: true, aci: 30 })).makul, true);
  const kucuk = elUret({ poz: "acik", olcekPx: 2 });
  assert.deepEqual([elMakul(kucuk).makul, elMakul(kucuk).neden], [false, "küçük"]);
  // Avuc eni bozuk (kokler ust uste): insan eli degil.
  const bozuk = elUret({ poz: "acik" });
  bozuk.dunya = bozuk.dunya.map((p, i) => ([5, 9, 13, 17].includes(i) ? { ...bozuk.dunya[9] } : p));
  assert.deepEqual([elMakul(bozuk).makul, elMakul(bozuk).neden], [false, "oran"]);
});

// ------------------------------------------------------------ el izleyici
test("El izleyici: kararlı kimlik, ikinci el imleci sürmez, 3 kare onay", () => {
  const iz = new ElIzleyici();
  const sag = (x) => elUret({ poz: "acik", capa: { x, y: 0.5 } });
  const sol = (x) => elUret({ poz: "acik", capa: { x, y: 0.5 }, ayna: true });
  let r = iz.guncelle(0, [sag(0.6)], 1500);
  assert.equal(r.birincil, null, "1. kare onaysız");
  r = iz.guncelle(33, [sag(0.61)], 1500);
  assert.equal(r.birincil, null, "2. kare onaysız");
  r = iz.guncelle(66, [sag(0.62)], 1500);
  assert.ok(r.birincil, "3. kare onaylı");
  const k = r.birincilKimlik;
  // Ikinci el girer; dizi sirasi her karede degisir.
  for (let i = 0; i < 30; i++) {
    const a = sag(0.62 + i * 0.002), b = sol(0.3 - i * 0.002);
    r = iz.guncelle(100 + i * 33, i % 2 ? [a, b] : [b, a], 1500);
    assert.equal(r.birincilKimlik, k);
    assert.equal(capaNoktasi(r.birincil.lm).x.toFixed(4), (0.62 + i * 0.002).toFixed(4));
  }
  assert.equal(r.eller.length, 2);
  assert.equal(r.eller.filter(e => e.birincil).length, 1);
  // Birincil el bir sure kaybolur: imlec ikinci ele GECMEZ (unutma suresince).
  r = iz.guncelle(1200, [sol(0.24)], 1500);
  assert.equal(r.birincilKimlik, k); assert.equal(r.birincil, null);
  // Unutma suresi dolunca ikinci el birincil olur.
  r = iz.guncelle(2800, [sol(0.24)], 1500);
  assert.notEqual(r.birincilKimlik, k); assert.ok(r.birincil);
  // Tek kare goren hayalet iz silinir.
  const iz2 = new ElIzleyici();
  iz2.guncelle(0, [sag(0.5)], 1500);
  assert.equal(iz2.guncelle(33, [], 1500).eller.length, 0);
  assert.equal(iz2.izler.length, 0);
});

// ------------------------------------------------------------ durum makinesi (iki kip)
const ACIK = (ms, nokta) => ({ ms, poz: "acik", nokta });
const KACIK = (ms, capa, capa2) => ({ ms, poz: "acik", capa: capa2 ? [capa, capa2] : capa });

for (const [kip, ayar] of KIPLER) {
  test(`[${kip}] Başlatma: açık avuç ~0,4 sn tutulunca ETKİN, öncesi BEKLEME`, () => {
    const c = { x: 960, y: 540 };
    const { ciktilar } = kos(senaryoKareleri([ACIK(1000, c)], ayar, EKRAN), ayar);
    const ilk = ciktilar.find(o => o.durum === DURUM.ETKIN);
    // 3 kare izleyici onayi (66 ms) + 400 ms.
    assert.ok(ilk.t >= 400 + 66 && ilk.t <= 400 + 66 + 34, `ilk ETKİN ${ilk.t}`);
    assert.ok(ciktilar.filter(o => o.t < ilk.t).every(o => o.durum === DURUM.BEKLEME && o.hedef === null));
    // Acik avuc 0.3 sn tutulup birakilirsa baslamaz.
    const kisa = kos(senaryoKareleri([ACIK(350, c), { ms: 100, poz: "yumruk", nokta: c }, ACIK(300, c)], ayar, EKRAN), ayar);
    assert.ok(kisa.ciktilar.every(o => o.durum === DURUM.BEKLEME));
  });

  test(`[${kip}] Yumruk asla tık değildir (geçişler, gürültü, dönme, ayna)`, () => {
    const c = { x: 900, y: 500 };
    let toplam = 0;
    for (const ms of [33, 67, 100, 150, 250, 400]) {
      for (const sec of [{}, { ayna: true }, { aci: 20 }, { aci: -20, ayna: true }, { gurultu: 0.8, ortak: 1, tohum: ms }]) {
        const bolumler = [ACIK(700, c)];
        for (let i = 0; i < 3; i++) {
          bolumler.push({ ms, poz: ["acik", "yumruk"], nokta: c }, { ms: 300, poz: "yumruk", nokta: c },
            { ms, poz: ["yumruk", "acik"], nokta: c }, ACIK(600, c));
        }
        // Yumrugu cok kisa tutmak (DURAKLADI'ya gecmeden) de tik olmaz.
        bolumler.push({ ms, poz: ["acik", "yumruk"], nokta: c }, { ms: 100, poz: "yumruk", nokta: c }, { ms, poz: ["yumruk", "acik"], nokta: c });
        const { eylemler, ciktilar } = kos(senaryoKareleri(bolumler, ayar, EKRAN, sec), ayar);
        assert.deepEqual(eylemler.map(x => x.e), [], `geçiş ${ms} ms ${JSON.stringify(sec)}`);
        assert.ok(ciktilar.some(o => o.durum === DURUM.DURAKLADI));
        toplam++;
      }
    }
    assert.equal(toplam, 30);
  });

  test(`[${kip}] Duraklamışken çimdik tık yapmaz; açık avuçla yeniden başlar`, () => {
    const c = { x: 700, y: 400 };
    const { eylemler, ciktilar } = kos(senaryoKareleri([
      ACIK(700, c), { ms: 150, poz: ["acik", "yumruk"], nokta: c }, { ms: 400, poz: "yumruk", nokta: c },
      { ms: 150, poz: ["yumruk", "cimdik_sol"], nokta: c }, { ms: 400, poz: "cimdik_sol", nokta: c },
      { ms: 150, poz: ["cimdik_sol", "acik"], nokta: c }, ACIK(600, c)], ayar, EKRAN), ayar);
    assert.deepEqual(eylemler, []);
    assert.equal(ciktilar.at(-1).durum, DURUM.ETKIN);
  });

  test(`[${kip}] El kaybolunca: düğme ~0,5 sn'de bırakılır, 1,5 sn'de BEKLEME`, () => {
    const c = { x: 960, y: 540 };
    const { eylemler, ciktilar } = kos(senaryoKareleri([ACIK(700, c), { ms: 150, poz: ["acik", "cimdik_sol"], nokta: c },
      { ms: 300, poz: "cimdik_sol", nokta: c }, { ms: 2000, el: false }], ayar, EKRAN), ayar);
    assert.deepEqual(eylemler.map(x => x.e.t), ["bas", "birak"]);
    const kayip = 700 + 150 + 300;
    yakin(eylemler[1].t - kayip, 500, 34, "bırakma");
    const bekleme = ciktilar.find(o => o.t > kayip && o.durum === DURUM.BEKLEME);
    yakin(bekleme.t - kayip, 1500, 34, "BEKLEME");
    // Kisa kayip (0.3 sn): durum ve dugme korunur.
    const k2 = kos(senaryoKareleri([ACIK(700, c), { ms: 150, poz: ["acik", "cimdik_sol"], nokta: c },
      { ms: 100, poz: "cimdik_sol", nokta: c }, { ms: 300, el: false }, { ms: 200, poz: "cimdik_sol", nokta: c }], ayar, EKRAN), ayar);
    assert.deepEqual(k2.eylemler.map(x => x.e.t), ["bas"]);
    assert.equal(k2.ciktilar.at(-1).durum, DURUM.ETKIN);
  });

  test(`[${kip}] "dur" (beklet): düğme bırakılır, BEKLEME; açık avuç yeniden başlatmaz, önce yumruk ya da el kadraj dışı`, () => {
    const c = { x: 960, y: 540 };
    // ETKIN + basili cimdik, sonra beklet; el acilir ve 3 sn acik kalir: BEKLEME surer.
    const bolumler = [ACIK(700, c), { ms: 150, poz: ["acik", "cimdik_sol"], nokta: c }, { ms: 300, poz: "cimdik_sol", nokta: c },
      { ms: 150, poz: ["cimdik_sol", "acik"], nokta: c }, ACIK(3000, c), { ms: 150, poz: ["acik", "yumruk"], nokta: c },
      { ms: 200, poz: "yumruk", nokta: c }, { ms: 150, poz: ["yumruk", "acik"], nokta: c }, ACIK(800, c)];
    const kareler = senaryoKareleri(bolumler, ayar, EKRAN);
    let birakilan = null;
    const bekletAni = 700 + 150 + 200; // cimdik basiliyken
    const { ciktilar, eylemler } = kos(kareler, ayar, EKRAN, (t, h) => {
      if (birakilan === null && t >= bekletAni) birakilan = h.denetleyici.beklet();
    });
    assert.deepEqual(birakilan.map(e => e.t + ":" + e.d), ["birak:sol"], "basılı düğme bırakılır");
    assert.deepEqual(eylemler.map(x => x.e.t), ["bas"], "beklet sonrası sayfa yeniden basmaz");
    const yumruk = 700 + 150 + 300 + 150 + 3000;
    assert.ok(ciktilar.filter(o => o.t >= bekletAni && o.t < yumruk).every(o => o.durum === DURUM.BEKLEME && o.hedef === null),
      "el açılıp açık dururken BEKLEME sürer");
    assert.equal(ciktilar.at(-1).durum, DURUM.ETKIN, "yumruktan sonra açık avuç yeniden başlatır");
    // El kadrajdan cekilip (>= BEKLET_KAYIP_MS) donunce de baslatir; tek karelik kopma yetmez.
    const k2 = senaryoKareleri([ACIK(700, c), ACIK(500, c), { ms: 34, el: false }, ACIK(1000, c), { ms: 400, el: false }, ACIK(800, c)], ayar, EKRAN);
    let b2 = false;
    const r2 = kos(k2, ayar, EKRAN, (t, h) => { if (!b2 && t >= 900) { b2 = true; h.denetleyici.beklet(); } });
    assert.ok(r2.ciktilar.filter(o => o.t >= 900 && o.t < 700 + 500 + 34 + 1000 + 400).every(o => o.durum === DURUM.BEKLEME),
      "kısa kopmadan sonra açık avuç başlatmaz");
    assert.equal(r2.ciktilar.at(-1).durum, DURUM.ETKIN, "el çekilip dönünce açık avuç başlatır");
  });

  test(`[${kip}] Hızlı sürüklemede bulanık kareler düşürmez`, () => {
    const a = { x: 400, y: 500 }, b = { x: 1600, y: 500 };
    const kareler = senaryoKareleri([ACIK(700, a), { ms: 150, poz: ["acik", "cimdik_sol"], nokta: a }, { ms: 200, poz: "cimdik_sol", nokta: a },
      { ms: 400, poz: "cimdik_sol", nokta: [a, b] }, { ms: 300, poz: "cimdik_sol", nokta: b }], ayar, EKRAN);
    // Hizli bolumde (3000 px/sn) her 4 karenin ikisinde uclar bulaniyor: oran 0.50.
    const bulanik = (k, i) => {
      if (!k.el || k.t < 1050 || k.t > 1400 || i % 4 > 1) return k;
      const yerel = karistir(POZLAR.cimdik_sol, POZLAR.acik, 0.4);
      return { ...k, el: elUret({ yerel, capa: capaNoktasi(k.el.lm) }) };
    };
    const bk = kareler.map(bulanik);
    assert.ok(bk.find(k => k.t > 1100 && k.t < 1400 && k.el && elOzellikleri(k.el, ayar).cimdikSol > ayar.acilma), "bulanık kare oran eşiği aşmalı");
    const { eylemler, ciktilar } = kos(bk, ayar);
    assert.deepEqual(eylemler.map(x => x.e.t), ["bas"], "sürükleme düşmemeli");
    assert.ok(uz(ciktilar.at(-1).hedef, ciktilar.find(o => o.t > 900 && o.hedef).hedef) > 200, "sürükleme imleci taşımalı");
  });

  test(`[${kip}] Dış duraklatma: gerçek fare ve ana anahtar`, () => {
    const c = { x: 960, y: 540 };
    const kareler = senaryoKareleri([ACIK(700, c), { ms: 150, poz: ["acik", "cimdik_sol"], nokta: c }, { ms: 1500, poz: "cimdik_sol", nokta: c },
      { ms: 150, poz: ["cimdik_sol", "acik"], nokta: c }, ACIK(1000, c)], ayar, EKRAN);
    const { eylemler, ciktilar } = kos(kareler, ayar, EKRAN, (t, h) => {
      if (t >= 1100 && t < 1300) h.denetleyici.hariciAyarla({ fare: true });
      if (t >= 1300) h.denetleyici.hariciAyarla({ fare: false });
    });
    assert.deepEqual(eylemler.map(x => x.e.t), ["bas"], "gerçek fare: Go bırakır, sayfa yeniden basmaz");
    assert.ok(ciktilar.filter(o => o.t >= 1100 && o.t < 1300).every(o => o.hedef === null && o.gosterge.harici === "fare"));
    assert.equal(ciktilar.at(-1).durum, DURUM.ETKIN);
    const k = kos(kareler, ayar, EKRAN, (t, h) => { if (t >= 1100) h.denetleyici.hariciAyarla({ kapali: true }); });
    assert.deepEqual(k.eylemler.map(x => x.e.t), ["bas", "birak"]);
    assert.ok(k.ciktilar.filter(o => o.t >= 1100).every(o => o.durum === DURUM.BEKLEME && o.hedef === null));
  });

  test(`[${kip}] İki el: ikinci el imlece ve tıklara etki etmez`, () => {
    const c = { x: 1300, y: 500 }, d = { x: 500, y: 500 };
    const tekil = senaryoKareleri([ACIK(800, c), ACIK(1000, c)], ayar, EKRAN);
    const ikinci = senaryoKareleri([ACIK(800, d), { ms: 150, poz: ["acik", "cimdik_sol"], nokta: d }, { ms: 300, poz: "cimdik_sol", nokta: d },
      { ms: 150, poz: ["cimdik_sol", "acik"], nokta: d }, { ms: 400, poz: "yumruk", nokta: d }], ayar, EKRAN, { ayna: true });
    const kareler = tekil.map((k, i) => ({ t: k.t, eller: i < 10 ? [k.el] : (i % 2 ? [k.el, ikinci[i].el] : [ikinci[i].el, k.el]) }));
    const { eylemler, ciktilar } = kos(kareler, { ...ayar, el_sayisi: 2 });
    assert.deepEqual(eylemler, []);
    assert.ok(ciktilar.at(-1).eller === 2 && ciktilar.at(-1).durum === DURUM.ETKIN);
    // Mutlakta imlec birincil elin yerinde; gorelide el durdugu icin Go'nun imlecinde.
    assert.ok(uz(ciktilar.at(-1).hedef, kip === "mutlak" ? c : { x: 960, y: 540 }) <= 8);
  });
}

// ------------------------------------------------------------ tam senaryo
// 0.7.18: tam senaryo iki imlec capasiyla da (avuc ve parmak ucu: imlec
// senaryonun noktalarinda; tik, cift tik, surukleme, sag tik, kaydirma ve
// yumruk ayni eylemleri ayni yerlerde verir).
for (const sec of [{}, { ayna: true }, { aci: 15 }, { aci: -15, ayna: true }, { gurultu: 0.4, ortak: 0.6, tohum: 3 }, { capasi: "parmak" }, { capasi: "parmak", aci: -15, ayna: true }, { capasi: "parmak", gurultu: 0.4, ortak: 0.6, tohum: 3 }]) {
  test(`[mutlak] Tam senaryo: eylem dizisi ve konumlar ${JSON.stringify(sec)}`, () => {
    const ayar = { ...AYAR, imlec_capasi: sec.capasi || "avuc" };
    for (const ekran of [EKRAN, { sol: -1920, ust: -300, genislik: 1920, yukseklik: 1080 }]) {
      const { s, ozet, eylemler, ciktilar } = senaryo("tam", ayar, ekran, sec);
      assert.deepEqual(ozet, s.beklenen);
      const n = s.noktalar, dug = eylemler.filter(x => x.e.t !== "tekerlek");
      const tol = sec.ortak || sec.gurultu ? 14 : 11; // tasma gecikmesi (+ gurultulu senaryoda gurultunun kendisi)
      // Tik: el cimdik sirasinda 18 px kaydi; tik A'ya yakin (tasma gecikmesi:
      // kamera tasmasi ~5,4 px + ekran tasmasi 4 px), bas ve birak ayni yerde.
      assert.ok(uz(dug[0].hedef, n.A) <= tol, `tık A'dan ${uz(dug[0].hedef, n.A).toFixed(1)} px`);
      assert.deepEqual(dug[1].hedef, dug[0].hedef);
      // Cift tik: dort olay ayni noktada, B'ye yakin; iki bas arasi < 500 ms (Windows cift tik suresi).
      for (const i of [2, 3, 4, 5]) assert.deepEqual(dug[i].hedef, dug[2].hedef);
      assert.ok(uz(dug[2].hedef, n.B) <= tol);
      assert.ok(dug[4].t - dug[2].t < 500, `çift tık arası ${dug[4].t - dug[2].t} ms`);
      // Surukleme: D0'da bas, D1 yakininda birak.
      assert.ok(uz(dug[6].hedef, n.D0) <= tol, `sürükleme başı D0dan ${uz(dug[6].hedef, n.D0).toFixed(1)} px`);
      assert.ok(uz(dug[7].hedef, n.D1) <= 16, `bırakma D1'den ${uz(dug[7].hedef, n.D1).toFixed(1)} px`);
      // Sag tik R'de.
      assert.ok(uz(dug[8].hedef, n.R) <= tol && uz(dug[9].hedef, n.R) <= tol);
      // Kaydirma: once eksi (el yukari), sonra arti; buyukluk ~150 px * 3.
      const tk = eylemler.filter(x => x.e.t === "tekerlek");
      const eksi = tk.filter(x => x.e.dy < 0).reduce((a, x) => a + x.e.dy, 0);
      const arti = tk.filter(x => x.e.dy > 0).reduce((a, x) => a + x.e.dy, 0);
      // (ters donuste tasmalar ~9 px * 3 yutar)
      assert.ok(eksi <= -340 && eksi >= -470, `eksi toplam ${eksi}`);
      assert.ok(arti >= 340 && arti <= 470, `artı toplam ${arti}`);
      assert.ok(tk.every(x => x.hedef.x === tk[0].hedef.x && x.hedef.y === tk[0].hedef.y), "kaydırırken imleç donuk");
      // Yumruk: DURAKLADI goruldu ve sonra yeniden ETKIN; sonda BEKLEME.
      const durumlar = ciktilar.map(o => o.durum).filter((d, i, l) => i === 0 || l[i - 1] !== d);
      assert.deepEqual(durumlar, ["BEKLEME", "ETKIN", "DURAKLADI", "ETKIN", "BEKLEME"]);
      assert.ok(ciktilar.every(o => o.hedef === null || ekran.sol <= o.hedef.x && o.hedef.x < ekran.sol + ekran.genislik));
    }
  });

  test(`[goreli] Tam senaryo: eylemler aynı, tık yerinde, kaydırma iki kipte aynı ${JSON.stringify(sec)}`, () => {
    const { s, ozet, eylemler, ciktilar } = senaryo("tam", GORELI, EKRAN, sec);
    assert.deepEqual(ozet, s.beklenen);
    const dug = eylemler.filter(x => x.e.t !== "tekerlek");
    // Tik ve sag tik: bas ve birak ayni yerde; cift tikte dort olay ayni yerde.
    assert.deepEqual(dug[1].hedef, dug[0].hedef);
    for (const i of [2, 3, 4, 5]) assert.deepEqual(dug[i].hedef, dug[2].hedef);
    assert.ok(dug[4].t - dug[2].t < 500);
    assert.deepEqual(dug[9].hedef, dug[8].hedef);
    // Surukleme imleci tasidi (el ~46 kamera px yavasca oynadi: ~1,5 kat, eksi kopma).
    assert.ok(uz(dug[7].hedef, dug[6].hedef) > 30, `sürükleme ${uz(dug[7].hedef, dug[6].hedef).toFixed(0)} px`);
    // Kaydirma mutlak eslemeyle olculur: iki kipte ayni.
    const tk = eylemler.filter(x => x.e.t === "tekerlek");
    const eksi = tk.filter(x => x.e.dy < 0).reduce((a, x) => a + x.e.dy, 0);
    assert.ok(eksi <= -340 && eksi >= -470, `eksi toplam ${eksi}`);
    // Tik oncesi el 12 px kaydi: tiktan sonra imlec tikin yerinden surer (gerisin geri kaymaz).
    const sonra = ciktilar.find(o => o.t > dug[1].t + 400 && o.hedef);
    assert.ok(sonra, "tıktan sonra hedef");
    const durumlar = ciktilar.map(o => o.durum).filter((d, i, l) => i === 0 || l[i - 1] !== d);
    assert.deepEqual(durumlar, ["BEKLEME", "ETKIN", "DURAKLADI", "ETKIN", "BEKLEME"]);
  });
}

test("[mutlak] Kare senaryosu: eylem yok, imleç kareyi izler", () => {
  const { s, eylemler, ciktilar } = senaryo("kare");
  assert.deepEqual(eylemler, []);
  const h = hedefler(ciktilar, 1500);
  const kx = Math.min(...h.map(p => p.x)), bx = Math.max(...h.map(p => p.x));
  const ky = Math.min(...h.map(p => p.y)), by = Math.max(...h.map(p => p.y));
  for (const [g, b] of [[kx, s.kare.sol], [bx, s.kare.sag], [ky, s.kare.ust], [by, s.kare.alt]]) yakin(g, b, 8, "kare sınırı");
});

test("[mutlak] Duran el: titreme imleci oynatmaz (süzgeç + ölü bölgeler)", () => {
  const c = { x: 960, y: 540 };
  const { ciktilar } = kos(senaryoKareleri([ACIK(3000, c)], AYAR, EKRAN, { gurultu: 1.0, tohum: 11 }));
  assert.ok(aralik(hedefler(ciktilar, 1200)) <= 3, `duran elde imleç aralığı ${aralik(hedefler(ciktilar, 1200))} px`);
});

// ------------------------------------------------------------ goreli kip
test("[goreli] Gürültülü duran el (15 fps, 5 sn) imleci HİÇ oynatmaz", () => {
  for (const sec of [{ gurultu: 1.5 }, { gurultu: 0.5, ortak: 1.5, ilinti: 0.5 }, { gurultu: 1.5, ortak: 1.5, ilinti: 0.8 }]) {
    for (const tohum of [1, 2, 3]) {
      const k = senaryoKareleri([KACIK(6000, { x: 0.5, y: 0.5 })], GORELI, EKRAN, { fps: 15, tohum, ...sec });
      const { ciktilar } = kos(k, GORELI, EKRAN, null, { x: 700, y: 300 });
      const h = hedefler(ciktilar);
      assert.ok(h.length >= 70, `ETKİN kare ${h.length}`);
      assert.ok(h.every(p => p.x === 700 && p.y === 300), `${JSON.stringify(sec)} tohum ${tohum}: imleç ${aralik(h)} px oynadı`);
    }
  }
});

test("[goreli] Hızlanma eğrisi: yavaş el ince, hızlı el uzak", () => {
  const a = GORELI;
  assert.equal(goreliKazanc(10, a), a.goreli_kazanc);
  assert.equal(goreliKazanc(a.goreli_diz, a), a.goreli_kazanc);
  yakin(goreliKazanc(2 * a.goreli_diz, a), a.goreli_kazanc * Math.pow(2, a.goreli_us), 1e-12);
  assert.equal(goreliKazanc(1e6, a), a.goreli_en_kazanc);
  // Ayni 64 kamera px'lik el yolu: 2 sn'de (yavas) ve 0,15 sn'de (hizli).
  const A = { x: 0.55, y: 0.5 }, B = { x: 0.45, y: 0.5 };
  const yol = (ms) => {
    const { ciktilar } = kos(senaryoKareleri([KACIK(900, A), KACIK(ms, A, B), KACIK(800, B)], GORELI, EKRAN, { fps: 30 }), GORELI);
    const h = hedefler(ciktilar);
    return uz(h.at(-1), h[0]);
  };
  const yavas = yol(2000), hizli = yol(150);
  // Yavas: ~(64 - tasma 3) * 1.5; hizli: kat kat fazla.
  assert.ok(yavas > 75 && yavas < 100, `yavaş ${yavas.toFixed(0)} px`);
  assert.ok(hizli > 3 * yavas, `hızlı ${hizli.toFixed(0)} px, yavaş ${yavas.toFixed(0)} px`);
});

test("[goreli] Yumrukla kavrama: bütün ekran ve çoklu ekran ulaşılır, kenarda kırpılır", () => {
  // Uc monitor: sanal ekran -1920..3839; imlecin eslendigi monitor ortadaki.
  const ekran = { ...EKRAN, sanal: { sol: -1920, ust: 0, genislik: 5760, yukseklik: 1080 } };
  const S = { x: 0.62, y: 0.5 }, E = { x: 0.38, y: 0.5 }; // aynali: S'den E'ye el saga
  const bolumler = [KACIK(800, S)];
  // Hizli savur, dur; yumruk yap (DURAKLADI), yumrukla eli geri getir,
  // ac (devam_ms), yeniden savur.
  for (let i = 0; i < 6; i++) {
    bolumler.push(KACIK(120, S, E), KACIK(200, E), { ms: 150, poz: ["acik", "yumruk"], capa: E }, { ms: 250, poz: "yumruk", capa: E },
      { ms: 300, poz: "yumruk", capa: [E, S] }, { ms: 100, poz: ["yumruk", "acik"], capa: S }, KACIK(300, S));
  }
  const { ciktilar, eylemler } = kos(senaryoKareleri(bolumler, GORELI, ekran), GORELI, ekran);
  assert.deepEqual(eylemler, []);
  const h = hedefler(ciktilar);
  assert.equal(Math.max(...h.map(p => p.x)), 3839, "sağdaki monitörün kenarına varıldı ve kırpıldı");
  // Yumruk-donus arasinda (el geri gelirken) imlec geri gitmedi: yol tekduze artan.
  for (let i = 1; i < h.length; i++) assert.ok(h[i].x >= h[i - 1].x, `geri kaydı: ${h[i - 1].x} → ${h[i].x}`);
});

test("[goreli] Kenar kavraması: el kenara yaklaşınca imleç durur, ortalanınca sıçramadan sürer", () => {
  const a = GORELI, sinir = kavramaBirakma(a);
  const M = { x: 0.5, y: 0.5 }, K = { x: 1 - 0.05, y: 0.5 }; // aynali u = 0.05: sol kenar bandinda
  const { ciktilar } = kos(senaryoKareleri([KACIK(900, M), KACIK(600, M, K), KACIK(300, K), KACIK(900, K, M), KACIK(300, M),
    KACIK(400, M, { x: 0.45, y: 0.5 }), KACIK(300, { x: 0.45, y: 0.5 })], a, EKRAN, { fps: 30 }), a);
  const kav = ciktilar.filter(o => o.gosterge && o.gosterge.kavrama);
  assert.ok(kav.length > 10, "kavrama görülmeli");
  // Kavrama suresince imlec yerinde.
  assert.equal(aralik(kav.map(o => o.hedef)), 0, "kavramada imleç oynamamalı");
  // Kavrama, el rahat bolgeye donunce biter; o anda sicrama yok.
  const bitis = ciktilar.findIndex((o, i) => i > 0 && ciktilar[i - 1].gosterge.kavrama && !o.gosterge.kavrama);
  assert.ok(bitis > 0);
  assert.ok(ciktilar[bitis].gosterge.capa.u >= sinir - 0.02, `bitiş u=${ciktilar[bitis].gosterge.capa.u}`);
  assert.ok(uz(ciktilar[bitis].hedef, ciktilar[bitis - 1].hedef) <= 1, "kavrama bitince sıçrama");
  // Sonra el saga gidince imlec yine saga gider.
  assert.ok(ciktilar.at(-1).hedef.x > ciktilar[bitis].hedef.x + 20);
});

test("[goreli] Başlangıç ve dönüşler Go'nun gerçek imlecinden; sıçrama yok", () => {
  const M = { x: 0.5, y: 0.5 }, M2 = { x: 0.4, y: 0.45 };
  // Zaman cizelgesi (ms): 0-1200 acik; 1200-1350 yumruga; 1350-1750 yumrukla
  // M→M2; 1750-1850 acilir; 1850-2450 acik; 2450-3050 el yok; 3050-4550 acik
  // (3600-3800 gercek fare duraklamasi).
  const bolumler = [KACIK(900, M), KACIK(300, M), { ms: 150, poz: ["acik", "yumruk"], capa: M }, { ms: 400, poz: "yumruk", capa: [M, M2] },
    { ms: 100, poz: ["yumruk", "acik"], capa: M2 }, KACIK(600, M2), { ms: 600, el: false }, KACIK(1500, M)];
  const { ciktilar } = kos(senaryoKareleri(bolumler, GORELI, EKRAN), GORELI, EKRAN, (t, h) => {
    if (t < 100) h.imlecBildir({ x: 100, y: 200 });
    if (t > 1400 && t < 1700) h.imlecBildir({ x: 1500, y: 900 }); // kullanici yumruktayken fareyle oynatti
    if (t > 2600 && t < 3000) h.imlecBildir({ x: 50, y: 1000 }); // el yokken oynatti
    if (t > 3600 && t < 3800) { h.denetleyici.hariciAyarla({ fare: true }); h.imlecBildir({ x: 1234, y: 567 }); }
    if (t >= 3800) h.denetleyici.hariciAyarla({ fare: false });
  }, null);
  const ilk = ciktilar.find(o => o.durum === DURUM.ETKIN && o.hedef);
  assert.deepEqual(ilk.hedef, { x: 100, y: 200 }, "ETKİN'e girişte Go'nun imleci");
  assert.ok(ciktilar.some(o => o.t > 1400 && o.t < 1850 && o.durum === DURUM.DURAKLADI), "yumrukta DURAKLADI");
  const donus = ciktilar.find(o => o.t > 1850 && o.durum === DURUM.ETKIN && o.hedef);
  assert.deepEqual(donus.hedef, { x: 1500, y: 900 }, "yumruktan dönüşte Go'nun imleci");
  const gorunus = ciktilar.find(o => o.t >= 3050 && o.durum === DURUM.ETKIN && o.hedef && o.el);
  assert.deepEqual(gorunus.hedef, { x: 50, y: 1000 }, "el yeniden görününce Go'nun imleci");
  const fareSonra = ciktilar.find(o => o.t >= 3800 && o.hedef);
  assert.deepEqual(fareSonra.hedef, { x: 1234, y: 567 }, "gerçek fare duraklamasından sonra Go'nun imleci");
  // Her donusten sonra el durdugu surece imlec yerinde (sicrama yok).
  for (const [t0, t1] of [[donus.t, 2450], [gorunus.t, 3600], [fareSonra.t, 4550]]) {
    assert.equal(aralik(hedefler(ciktilar, t0, t1)), 0, `${t0}-${t1}`);
  }
});

test("[goreli] Çimdik: tık donduğu yerde, sonra imleç tıkın yerinden sürer (geri kaymaz)", () => {
  const M = { x: 0.5, y: 0.5 }, K = { x: 0.5, y: 0.53 }; // cimdikte el ~11 kamera px asagi kayar
  const { eylemler, ciktilar } = kos(senaryoKareleri([KACIK(1000, M), { ms: 150, poz: ["acik", "cimdik_sol"], capa: [M, K] },
    { ms: 100, poz: "cimdik_sol", capa: K }, { ms: 150, poz: ["cimdik_sol", "acik"], capa: K }, KACIK(800, K)], GORELI, EKRAN), GORELI);
  assert.deepEqual(eylemler.map(x => x.e.t), ["bas", "birak"]);
  const once = ciktilar.find(o => o.t > 900 && o.hedef).hedef;
  assert.ok(uz(eylemler[0].hedef, once) <= 2, `tık ${uz(eylemler[0].hedef, once).toFixed(1)} px kaydı`);
  assert.deepEqual(eylemler[1].hedef, eylemler[0].hedef);
  assert.deepEqual(ciktilar.at(-1).hedef, eylemler[0].hedef, "tıktan sonra imleç yerinde kalmalı");
});

test("[goreli] Kare senaryosu kapanır (imleç başladığı yere döner)", () => {
  const s = SENARYOLAR.kare(EKRAN, GORELI);
  assert.ok(s.goreli && s.kare);
  const g = s.kare.sag - s.kare.sol, y = s.kare.alt - s.kare.ust;
  assert.ok(g > 150 && y > 150 && Math.abs(g - y) / g < 0.15, `kare ${g}x${y}`);
  assert.ok(s.goreli.kapanma <= 12, `kapanma ${s.goreli.kapanma.toFixed(1)} px`);
  // Gurultuyle de kapanir.
  const b = goreliBeklenen(s.bolumler, GORELI, EKRAN, { gurultu: 0.5, ortak: 0.8, tohum: 4 });
  assert.ok(b.kapanma <= 15, `gürültülü kapanma ${b.kapanma.toFixed(1)} px`);
});

// ------------------------------------------------------------ yardimcilar
test("Ayar düzeltme: aralık, seçim ve ayarlar arası kurallar", () => {
  const tanim = (ad) => TANIM.find(t => t.ad === ad);
  let a = ayarDuzelt({ ...AYAR, kapanma: 0.5 }, TANIM, "kapanma");
  assert.ok(a.kapanma < a.acilma && a.acilma < a.yaklasma);
  assert.equal(a.kapanma, 0.5);
  a = ayarDuzelt({ ...AYAR, acilma: 0.2 }, TANIM, "acilma");
  assert.ok(a.kapanma < 0.2 && a.acilma === 0.2);
  a = ayarDuzelt({ ...AYAR, kenar_sol: 0.45, kenar_sag: 0.45 + 0.1 }, TANIM, "kenar_sol");
  assert.ok(a.kenar_sol + a.kenar_sag <= 0.9 + 1e-9 && a.kenar_sol === 0.45);
  a = ayarDuzelt({ ...AYAR, beta: 99, el_sayisi: 1.6 }, TANIM, "beta");
  assert.equal(a.beta, tanim("beta").en_cok); assert.equal(a.el_sayisi, 2);
  a = ayarDuzelt({ ...AYAR, imlec_kipi: "yarim" }, TANIM, "imlec_kipi");
  assert.equal(a.imlec_kipi, tanim("imlec_kipi").varsayilan);
  a = ayarDuzelt({ ...AYAR, goreli_kazanc: 6, goreli_en_kazanc: 3 }, TANIM, "goreli_kazanc");
  assert.ok(a.goreli_kazanc === 6 && a.goreli_en_kazanc === 6);
});

test("Eylem özeti ve ölçer", () => {
  assert.deepEqual(eylemOzeti([{ t: "bas", d: "sol" }, { t: "tekerlek", dy: -10 }, { t: "tekerlek", dy: -20 }, { t: "tekerlek", dy: 30 }, { t: "birak", d: "sol" }, { t: "zoom" }]),
    ["bas:sol", "tekerlek-", "tekerlek+", "birak:sol", "zoom"]);
  const o = new Olcer(100);
  for (let i = 1; i <= 100; i++) o.ekle(i);
  assert.deepEqual(o.ozet(), { ort: 50.5, p95: 96, en: 100, n: 100 });
  assert.equal(typeof tohumlu(1)(), "number");
});
