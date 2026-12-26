// sentetik.mjs — kamerasiz, belirlenimci el akisi. 21 noktalik yapay el
// duruslari (sag el, avuc kameraya donuk; birim cm, bilek orijin, +y
// parmaklara, eksi z kameraya dogru), bunlardan MediaPipe bicimli goruntu ve
// dunya noktalari, ve senaryolar. Sayfa ?kaynak=sentetik ile kamera ve
// MediaPipe yerine bunu kullanir; Node sinamalari da ayni dosyayi kullanir.

import { N, imlectenCapaya, IslemHatti, parmakCapasi } from "./el-mantik.mjs";
import { imlecKipi } from "./bindirme.mjs";

// KAMERA_BOLUMU: senaryo bolumleri "capa" (kamera) alanini da tanir.
export const KAMERA_BOLUMU = true;

const ACIK_PARMAKLAR = {
  isaret: [[-2.3, 8.2, 0], [-2.8, 11.2, 0], [-3.1, 13.2, 0], [-3.3, 15.0, 0]],
  orta: [[-0.5, 8.6, 0], [-0.5, 11.9, 0], [-0.5, 14.1, 0], [-0.5, 16.0, 0]],
  yuzuk: [[1.3, 8.1, 0], [1.6, 11.1, 0], [1.8, 13.1, 0], [2.0, 14.8, 0]],
  serce: [[2.9, 7.1, 0], [3.5, 9.4, 0], [3.9, 10.9, 0], [4.2, 12.3, 0]],
};
const KIVRIK_PARMAKLAR = {
  isaret: [[-2.3, 8.2, 0], [-2.6, 10.0, -2.0], [-2.5, 8.9, -3.6], [-2.3, 7.3, -3.0]],
  orta: [[-0.5, 8.6, 0], [-0.5, 10.4, -2.1], [-0.5, 9.2, -3.8], [-0.5, 7.6, -3.2]],
  yuzuk: [[1.3, 8.1, 0], [1.5, 9.8, -2.0], [1.5, 8.6, -3.5], [1.4, 7.1, -3.0]],
  serce: [[2.9, 7.1, 0], [3.3, 8.6, -1.8], [3.2, 7.6, -3.0], [3.0, 6.4, -2.6]],
};
const BAS = {
  acik: [[-2.0, 1.8, -0.5], [-3.6, 3.2, -0.8], [-5.0, 4.3, -1.0], [-6.3, 5.2, -1.1]],
  // Yumrukta basparmak isaret ve orta parmagin orta bogumlarinin ustunde:
  // isaret ucuna ~2 cm (oran ~0.23 < kapanma). Kivrik isaret parmagi
  // cimdigi engeller; bu duruş, yumrugun tik sayilmadigini sinar.
  yumruk: [[-2.0, 1.8, -0.5], [-3.2, 3.6, -1.5], [-3.0, 5.6, -3.2], [-1.2, 6.2, -4.2]],
  cimdikSol: [[-2.0, 1.8, -0.5], [-3.6, 3.6, -1.2], [-4.6, 6.6, -2.4], [-4.5, 9.6, -3.3]],
  cimdikSag: [[-2.0, 1.8, -0.5], [-3.4, 3.8, -1.3], [-3.6, 7.0, -2.6], [-2.6, 10.0, -3.6]],
  iki: [[-2.0, 1.8, -0.5], [-3.0, 3.8, -1.5], [-2.2, 5.8, -3.0], [-0.6, 6.8, -3.6]],
};

function kur(bas, p) { return [[0, 0, 0], ...bas, ...p.isaret, ...p.orta, ...p.yuzuk, ...p.serce]; }

// dondur: yerel durusu goruntu duzleminde dondurur (derece; artı: saat
// yonunun tersi, yerel +y goruntude yukari).
function dondur(p, aci) {
  const r = aci * Math.PI / 180, c = Math.cos(r), s = Math.sin(r);
  return p.map(([x, y, z]) => [x * c - y * s, x * s + y * c, z]);
}
// Basparmak yana uzanmis yumruk ("otostop"; yerel -x basparmak tarafi):
// dort parmak kivrik, basparmak duz. -90 derece dondurulunce basparmak
// YUKARI (Thumb_Up), +90 derecede ASAGI (Thumb_Down) bakar.
const OTOSTOP = kur([[-2.0, 1.8, -0.5], [-3.8, 2.6, -0.8], [-5.6, 3.1, -1.0], [-7.2, 3.5, -1.1]], KIVRIK_PARMAKLAR);

export const POZLAR = Object.freeze({
  acik: kur(BAS.acik, ACIK_PARMAKLAR),
  yumruk: kur(BAS.yumruk, KIVRIK_PARMAKLAR),
  cimdik_sol: kur(BAS.cimdikSol, { ...ACIK_PARMAKLAR,
    isaret: [[-2.3, 8.2, 0], [-3.0, 10.9, -1.0], [-3.9, 11.2, -2.6], [-4.4, 10.2, -3.4]] }),
  cimdik_sag: kur(BAS.cimdikSag, { ...ACIK_PARMAKLAR,
    orta: [[-0.5, 8.6, 0], [-1.0, 11.4, -1.1], [-1.8, 11.6, -2.8], [-2.4, 10.5, -3.6]] }),
  iki: kur(BAS.iki, { isaret: ACIK_PARMAKLAR.isaret, orta: ACIK_PARMAKLAR.orta, yuzuk: KIVRIK_PARMAKLAR.yuzuk, serce: KIVRIK_PARMAKLAR.serce }),
  // Asama 13. Halka tetigi (yuzuk): basparmak ucu egilmis yuzuk parmaginin
  // ucunda, oteki parmaklar acik (basparmak–yuzuk ~0,04, otekiler ~0,87).
  halka_yuzuk: kur([[-2.0, 1.8, -0.5], [-2.8, 3.9, -1.5], [-1.8, 7.0, -3.0], [0.2, 9.5, -3.7]], { ...ACIK_PARMAKLAR,
    yuzuk: [[1.3, 8.1, 0], [1.4, 10.6, -1.2], [1.0, 10.8, -2.8], [0.4, 9.8, -3.6]] }),
  // Uclu cimdik: basparmak, isaret ve orta uclari bir arada (~0,08 / 0,09 / 0,12).
  uclu: kur([[-2.0, 1.8, -0.5], [-3.4, 3.8, -1.3], [-3.0, 7.0, -2.6], [-2.1, 10.0, -3.3]], { ...ACIK_PARMAKLAR,
    isaret: [[-2.3, 8.2, 0], [-3.0, 10.9, -1.0], [-3.1, 11.4, -2.6], [-2.6, 10.4, -3.4]],
    orta: [[-0.5, 8.6, 0], [-0.9, 11.4, -1.1], [-1.3, 11.6, -2.8], [-1.6, 10.6, -3.5]] }),
  // Bindirme: mikrofon isareti duruslari ve olumsuz ornegi (yan basparmak).
  bas_yukari: dondur(OTOSTOP, -90),
  bas_asagi: dondur(OTOSTOP, 90),
  otostop: OTOSTOP,
});

// karistir: iki durusun dogrusal ara durusu (s: 0 → a, 1 → b).
export function karistir(a, b, s) { return a.map((p, i) => p.map((v, k) => v + (b[i][k] - v) * s)); }

// tohumlu: belirlenimci rastgele sayi (mulberry32).
export function tohumlu(tohum) {
  let a = tohum >>> 0;
  return () => {
    a = (a + 0x6D2B79F5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function normal(rastgele) {
  const u = Math.max(rastgele(), 1e-12), v = rastgele();
  return Math.sqrt(-2 * Math.log(u)) * Math.cos(2 * Math.PI * v);
}

// elUret: yerel durustan MediaPipe bicimli el. capa: goruntu (normal,
// aynasiz) koordinatinda isaret koku + avuc ortasi noktasi; olcekPx: cm
// basina piksel (640 genislikte ~60 cm gorus alani icin ~11); aci: goruntu
// duzleminde donme (derece); ayna: sol el; gurultu: piksel cinsinden
// standart sapma (her noktaya ayri titreme); ortak: butun ele ayni eklenen
// kayma (piksel; MediaPipe'in gercek titremesi cogunlukla budur: capa
// ortalamasinda sonmez).
// capaTuru (0.7.18): "avuc" (varsayilan) capa avuc capasidir (capaNoktasi);
// "parmak" capa imlec capasidir (el-mantik parmakCapasi, PARMAK_OFSETI: acik
// elde basparmak ucu ile isaret ucunun ortasi; avuc noktalari butun
// duruslarda ayni oldugundan her durusta ayni yer). uc: parmak ucu ve uc
// eklemi noktalarinin titreme carpani (MediaPipe'ta uclar avuctan titrektir;
// olcum icin; 1: hepsi ayni).
const UC_NOKTALARI = new Set([N.BAS_UC, N.ISARET_UC, N.ORTA_UC, N.YUZUK_UC, N.SERCE_UC]);
const UC_EKLEMLERI = new Set([N.BAS_IP, N.ISARET_DIP, N.ORTA_DIP, N.YUZUK_DIP, N.SERCE_DIP]);
export function elUret({ poz = "acik", yerel = null, capa = { x: 0.5, y: 0.5 }, olcekPx = 11, aci = 0, ayna = false,
  genislik = 640, yukseklik = 360, gurultu = 0, rastgele = null, ortak = { x: 0, y: 0 }, capaTuru = "avuc", uc = 1 } = {}) {
  let p = (yerel || POZLAR[poz]).map(([x, y, z]) => [ayna ? -x : x, y, z]);
  if (aci) {
    const r = aci * Math.PI / 180, c = Math.cos(r), s = Math.sin(r);
    p = p.map(([x, y, z]) => [x * c - y * s, x * s + y * c, z]);
  }
  let ax = 0, ay = 0;
  if (capaTuru === "parmak") {
    // Yerel (cm, +y yukari) ile goruntu arasi benzerlik donusumudur: avuc
    // cercevesindeki ofset ikisinde ayni noktaya duser.
    const c = parmakCapasi(p.map(([x, y]) => ({ x, y })));
    ax = c.x; ay = c.y;
  } else {
    const avuc = [N.BILEK, N.ISARET_MCP, N.ORTA_MCP, N.YUZUK_MCP, N.SERCE_MCP];
    for (const i of avuc) { ax += p[i][0]; ay += p[i][1]; }
    ax = (p[N.ISARET_MCP][0] + ax / avuc.length) / 2;
    ay = (p[N.ISARET_MCP][1] + ay / avuc.length) / 2;
  }
  const rnd = rastgele || tohumlu(1);
  const cx = capa.x * genislik + ortak.x, cy = capa.y * yukseklik + ortak.y;
  const lm = p.map(([x, y, z], i) => {
    let X = cx + (x - ax) * olcekPx, Y = cy - (y - ay) * olcekPx;
    if (gurultu > 0) {
      const g = gurultu * (UC_NOKTALARI.has(i) ? uc : UC_EKLEMLERI.has(i) ? (1 + uc) / 2 : 1);
      X += normal(rnd) * g; Y += normal(rnd) * g;
    }
    return { x: X / genislik, y: Y / yukseklik, z: (z * olcekPx) / genislik };
  });
  const m = p[N.ORTA_MCP];
  const dunya = p.map(([x, y, z]) => ({ x: (x - m[0]) / 100, y: -(y - m[1]) / 100, z: z / 100 }));
  return { lm, dunya, genislik, yukseklik, el: ayna ? "Left" : "Right" };
}

// senaryoKareleri: bolumlerden kare dizisi. Bolum: { ms, el: false } (el
// yok) ya da { ms, poz: "acik" | ["acik", "cimdik_sol"] (gecis), ve
// nokta: {x,y} | [{x,y}, {x,y}] (EKRAN pikseli; gecerli mutlak eslemenin
// tersiyle capaya cevrilir: imlectenCapaya) YA DA capa: {x,y} | [..]
// (kamera, normal, aynasiz) }.
// gurultu: her noktaya ayri (px std); ortak: butun ele ayni, kareler arasi
// ilintili (ilinti) titreme (px std). Her karede { t (ms), el | null }.
// Asama 13: bolum { ms, eller: [{ poz, capa, ayna? }, ...] } birden cok el
// uretir (yalniz capa ile; kare { t, eller }); ilk el MediaPipe sirasinda
// ilktir (birincil secimi izleyicinindir).
// capa ve nokta (0.7.18): ayarin imlec_capasi "parmak" ise imlec capasidir
// (imlec senaryodaki noktaya duser), yoksa avuc capasi (eski senaryolar).
// uc: parmak ucu titreme carpani (elUret).
export function senaryoKareleri(bolumler, ayar, ekran, { fps = 30, ayna = false, aci = 0, gurultu = 0, ortak = 0, ilinti = 0.5, tohum = 7, olcekPx = 11, uc = 1 } = {}) {
  const kareler = [], adim = 1000 / fps, rnd = tohumlu(tohum);
  const capaTuru = ayar && ayar.imlec_capasi === "parmak" ? "parmak" : "avuc";
  const o = { x: 0, y: 0 }, yeni = Math.sqrt(1 - ilinti * ilinti);
  const ara = (v, s) => Array.isArray(v) ? [v[0], v[1]] : [v, v];
  let t0 = 0, n = 0;
  for (const b of bolumler) {
    const son = t0 + b.ms;
    for (; n * adim < son - 1e-9; n++) {
      const t = n * adim, s = b.ms > 0 ? (t - t0) / b.ms : 1;
      if (b.el === false) { kareler.push({ t, el: null }); continue; }
      if (b.eller) {
        kareler.push({ t, eller: b.eller.map(h => {
          const [pa, pb] = ara(h.poz), [ca, cb] = ara(h.capa);
          return elUret({ yerel: karistir(POZLAR[pa], POZLAR[pb], s), capa: { x: ca.x + (cb.x - ca.x) * s, y: ca.y + (cb.y - ca.y) * s },
            aci, ayna: h.ayna ?? false, gurultu, rastgele: rnd, olcekPx, capaTuru, uc });
        }) });
        continue;
      }
      const [pa, pb] = Array.isArray(b.poz) ? b.poz : [b.poz, b.poz];
      const yerel = karistir(POZLAR[pa], POZLAR[pb], s);
      let capa;
      if (b.capa) {
        const [ca, cb] = Array.isArray(b.capa) ? b.capa : [b.capa, b.capa];
        capa = { x: ca.x + (cb.x - ca.x) * s, y: ca.y + (cb.y - ca.y) * s };
      } else {
        const [na, nb] = Array.isArray(b.nokta) ? b.nokta : [b.nokta, b.nokta];
        capa = imlectenCapaya({ x: na.x + (nb.x - na.x) * s, y: na.y + (nb.y - na.y) * s }, ayar, ekran);
      }
      if (ortak > 0) { o.x = ilinti * o.x + yeni * normal(rnd) * ortak; o.y = ilinti * o.y + yeni * normal(rnd) * ortak; }
      kareler.push({ t, el: elUret({ yerel, capa, aci, ayna, gurultu, rastgele: rnd, olcekPx, ortak: { x: o.x, y: o.y }, capaTuru, uc }) });
    }
    t0 = son;
  }
  return kareler;
}

const art = (p, dx, dy) => ({ x: p.x + dx, y: p.y + dy });

// goreliBeklenen: goreli kipte senaryonun imlec yolunu, imlec monitor
// ortasindan baslayarak benzetir: yolun sinirlari ve kapanma (son nokta ile
// ilk nokta arasi). Go, gercek yolu bununla karsilastirir.
export function goreliBeklenen(bolumler, ayar, ekran, sec = {}) {
  const h = new IslemHatti(ayar, ekran);
  const bas = { x: ekran.sol + (ekran.genislik - 1) / 2, y: ekran.ust + (ekran.yukseklik - 1) / 2 };
  h.imlecBildir(bas);
  let ilk = null, son = null, sol = Infinity, ust = Infinity, sag = -Infinity, alt = -Infinity;
  for (const k of senaryoKareleri(bolumler, ayar, ekran, sec)) {
    const c = h.adim(k.t, k.el ? [k.el] : []).cikti;
    if (!c.hedef) continue;
    ilk = ilk || c.hedef; son = c.hedef;
    sol = Math.min(sol, c.hedef.x); sag = Math.max(sag, c.hedef.x); ust = Math.min(ust, c.hedef.y); alt = Math.max(alt, c.hedef.y);
  }
  return { bas, ilk, son, sol, ust, sag, alt, kapanma: ilk && son ? Math.hypot(son.x - ilk.x, son.y - ilk.y) : NaN };
}

// SENARYOLAR: ad → (ekran, ayar) → { bolumler, beklenen (eylem ozeti), kare? }.
export const SENARYOLAR = {
  // Hic cimdik yok; gercek kipte imlecin izledigi senaryo (tik yok).
  // mutlak: ekran ortasinda 200x200 px kare, iki tur. goreli: el kamerada
  // 100x100 px kareyi (kenar basina 0,5 sn) iki tur cizer; imlec bulundugu
  // yerden ayni bicimde (hiza bagli kazancla buyuyerek) gidip baslangica doner.
  kare(ekran, ayar) {
    if (ayar && imlecKipi(ayar) === "goreli") {
      const cx = 0.5, cy = 0.5, yx = 50 / 640, yy = 50 / 360;
      const k = [{ x: cx + yx, y: cy - yy }, { x: cx - yx, y: cy - yy }, { x: cx - yx, y: cy + yy }, { x: cx + yx, y: cy + yy }];
      const bolumler = [{ ms: 300, el: false }, { ms: 900, poz: "acik", capa: k[0] }];
      for (let tur = 0; tur < 2; tur++) {
        for (let i = 0; i < 4; i++) bolumler.push({ ms: 500, poz: "acik", capa: [k[i], k[(i + 1) % 4]] }, { ms: 300, poz: "acik", capa: k[(i + 1) % 4] });
      }
      bolumler.push({ ms: 1800, el: false });
      const b = goreliBeklenen(bolumler, ayar, ekran);
      return { bolumler, beklenen: [], kare: { sol: b.sol, ust: b.ust, sag: b.sag, alt: b.alt }, goreli: { bas: b.bas, kapanma: b.kapanma } };
    }
    const c = { x: ekran.sol + ekran.genislik / 2, y: ekran.ust + ekran.yukseklik / 2 };
    const k = [art(c, -100, -100), art(c, 100, -100), art(c, 100, 100), art(c, -100, 100)];
    const bolumler = [{ ms: 300, el: false }, { ms: 900, poz: "acik", nokta: k[0] }];
    for (let tur = 0; tur < 2; tur++) {
      for (let i = 0; i < 4; i++) {
        bolumler.push({ ms: 700, poz: "acik", nokta: [k[i], k[(i + 1) % 4]] }, { ms: 300, poz: "acik", nokta: k[(i + 1) % 4] });
      }
    }
    bolumler.push({ ms: 1800, el: false });
    return { bolumler, beklenen: [], kare: { sol: c.x - 100, ust: c.y - 100, sag: c.x + 100, alt: c.y + 100 } };
  },

  // Butun hareketler: tik (cimdik sirasinda el kayar), cift tik, surukleme,
  // sag tik, iki parmakla yukari/asagi kaydirma, yumrukla duraklatma (ve
  // duraklamisken cimdik: tik YOK), acik avucla yeniden baslama, el kaybi.
  tam(ekran) {
    const c = { x: ekran.sol + ekran.genislik / 2, y: ekran.ust + ekran.yukseklik / 2 };
    const A = art(c, -200, 0), B = art(c, -100, 0), D0 = art(c, 0, -100), D1 = art(D0, 250, 0), R = art(c, 150, 100);
    const bolumler = [
      { ms: 300, el: false },
      { ms: 600, poz: "acik", nokta: c },
      { ms: 400, poz: "acik", nokta: [c, A] }, { ms: 250, poz: "acik", nokta: A },
      // tik: olusurken 12 px, temasta 6 px kayar (imlec A'da kalmali)
      { ms: 150, poz: ["acik", "cimdik_sol"], nokta: [A, art(A, 0, 12)] },
      { ms: 100, poz: "cimdik_sol", nokta: [art(A, 0, 12), art(A, 0, 18)] },
      { ms: 150, poz: ["cimdik_sol", "acik"], nokta: [art(A, 0, 18), art(A, 0, 10)] },
      { ms: 500, poz: "acik", nokta: [art(A, 0, 10), B] }, { ms: 250, poz: "acik", nokta: B },
      // cift tik
      { ms: 100, poz: ["acik", "cimdik_sol"], nokta: B }, { ms: 70, poz: "cimdik_sol", nokta: B },
      { ms: 100, poz: ["cimdik_sol", "acik"], nokta: B },
      { ms: 100, poz: ["acik", "cimdik_sol"], nokta: B }, { ms: 70, poz: "cimdik_sol", nokta: B },
      { ms: 100, poz: ["cimdik_sol", "acik"], nokta: B },
      { ms: 500, poz: "acik", nokta: [B, D0] }, { ms: 250, poz: "acik", nokta: D0 },
      // surukleme D0 → D1
      { ms: 150, poz: ["acik", "cimdik_sol"], nokta: D0 }, { ms: 200, poz: "cimdik_sol", nokta: D0 },
      { ms: 600, poz: "cimdik_sol", nokta: [D0, D1] }, { ms: 300, poz: "cimdik_sol", nokta: D1 },
      { ms: 150, poz: ["cimdik_sol", "acik"], nokta: D1 },
      { ms: 600, poz: "acik", nokta: [D1, R] }, { ms: 300, poz: "acik", nokta: R },
      // sag tik
      { ms: 150, poz: ["acik", "cimdik_sag"], nokta: R }, { ms: 120, poz: "cimdik_sag", nokta: R },
      { ms: 150, poz: ["cimdik_sag", "acik"], nokta: R }, { ms: 500, poz: "acik", nokta: R },
      // kaydirma: el yukari (tekerlek-, dogal yon), sonra asagi (tekerlek+)
      { ms: 150, poz: ["acik", "iki"], nokta: R }, { ms: 300, poz: "iki", nokta: R },
      { ms: 500, poz: "iki", nokta: [R, art(R, 0, -150)] }, { ms: 200, poz: "iki", nokta: art(R, 0, -150) },
      { ms: 500, poz: "iki", nokta: [art(R, 0, -150), R] },
      { ms: 150, poz: ["iki", "acik"], nokta: R }, { ms: 500, poz: "acik", nokta: R },
      // yumruk: DURAKLADI; duraklamisken cimdik tik yapmaz
      { ms: 200, poz: ["acik", "yumruk"], nokta: R }, { ms: 400, poz: "yumruk", nokta: R },
      { ms: 200, poz: ["yumruk", "cimdik_sol"], nokta: R }, { ms: 200, poz: "cimdik_sol", nokta: R },
      { ms: 200, poz: ["cimdik_sol", "acik"], nokta: R },
      { ms: 700, poz: "acik", nokta: R },
      { ms: 1800, el: false },
    ];
    return {
      bolumler,
      beklenen: ["bas:sol", "birak:sol", "bas:sol", "birak:sol", "bas:sol", "birak:sol", "bas:sol", "birak:sol",
        "bas:sag", "birak:sag", "tekerlek-", "tekerlek+"],
      noktalar: { A, B, D0, D1, R },
    };
  },

  // Cimdigi tutup birakmaz (bekci ve kapanis sinamasi icin).
  basili(ekran) {
    const c = { x: ekran.sol + ekran.genislik / 2, y: ekran.ust + ekran.yukseklik / 2 };
    return {
      bolumler: [{ ms: 300, el: false }, { ms: 600, poz: "acik", nokta: c },
        { ms: 150, poz: ["acik", "cimdik_sol"], nokta: c }, { ms: 60000, poz: "cimdik_sol", nokta: c }],
      beklenen: ["bas:sol"],
    };
  },

  // Asama 13 / bindirme (kamera uzayinda; iki kipte ayni). Ayar: hareket_halka
  // acik (varsayilan), halka_tetik yuzuk. Halka acilir; el yukari (Ses) gider
  // ve DURAKLAR (alt halka cimdik tutulurken acilir), alt halkada yeniden
  // yukari (Ses +), birakilir. Ikinci kez acilip merkezde birakilir (iptal:
  // eylem yok). Tik yok. (Aynasiz x: kullanicinin sagi kucuk x.)
  halka() {
    const c = { x: 0.5, y: 0.55 }, ust = { x: 0.5, y: 0.35 }, ust2 = { x: 0.5, y: 0.15 };
    return {
      bolumler: [
        { ms: 300, el: false }, { ms: 600, poz: "acik", capa: c },
        { ms: 150, poz: ["acik", "halka_yuzuk"], capa: c }, { ms: 700, poz: "halka_yuzuk", capa: c },
        { ms: 300, poz: "halka_yuzuk", capa: [c, ust] }, { ms: 600, poz: "halka_yuzuk", capa: ust },
        { ms: 300, poz: "halka_yuzuk", capa: [ust, ust2] }, { ms: 200, poz: "halka_yuzuk", capa: ust2 },
        { ms: 150, poz: ["halka_yuzuk", "acik"], capa: ust2 }, { ms: 500, poz: "acik", capa: ust2 },
        { ms: 150, poz: ["acik", "halka_yuzuk"], capa: ust }, { ms: 700, poz: "halka_yuzuk", capa: ust },
        { ms: 150, poz: ["halka_yuzuk", "acik"], capa: ust }, { ms: 500, poz: "acik", capa: ust },
        { ms: 1800, el: false },
      ],
      beklenen: ["kisayol:ses_ac"],
    };
  },

  // Bindirme: mikrofon isareti. ETKIN'de basparmak asagi ~1,1 sn (kapat),
  // acik avuc, basparmak yukari ~1,1 sn (ac). Tik yok.
  mik() {
    const c = { x: 0.5, y: 0.55 };
    return {
      bolumler: [
        { ms: 300, el: false }, { ms: 600, poz: "acik", capa: c },
        { ms: 200, poz: ["acik", "bas_asagi"], capa: c }, { ms: 1100, poz: "bas_asagi", capa: c },
        { ms: 200, poz: ["bas_asagi", "acik"], capa: c }, { ms: 600, poz: "acik", capa: c },
        { ms: 200, poz: ["acik", "bas_yukari"], capa: c }, { ms: 1100, poz: "bas_yukari", capa: c },
        { ms: 200, poz: ["bas_yukari", "acik"], capa: c }, { ms: 500, poz: "acik", capa: c },
        { ms: 1800, el: false },
      ],
      beklenen: ["kisayol:mikrofon_kapat", "kisayol:mikrofon_ac"],
    };
  },

  // Gosteri (masa-dene el --bindirme --sentetik gosteri_halka; ekran
  // goruntusu icin): iki el gorunur, birincil el ETKIN olur, halka acilir ve
  // el sag uste ("Medya") gidip orada ~3 sn bekler (cimdik tutulu; alt
  // halkaya gecmemesi icin el hafifce kipirdar). Eylem yok.
  gosteri_halka() {
    const s = { x: 0.62, y: 0.6 }, l = { x: 0.3, y: 0.62 }, sagUst = { x: 0.62 - 0.11, y: 0.6 - 0.11 };
    const ikisi = (ms, poz, sc, lc) => ({ ms, eller: [{ poz, capa: sc }, { poz: "acik", capa: lc, ayna: true }] });
    const titre = [];
    const yan = { x: sagUst.x + 0.06, y: sagUst.y };
    for (let i = 0; i < 8; i++) titre.push(ikisi(250, "halka_yuzuk", [sagUst, yan], l), ikisi(250, "halka_yuzuk", [yan, sagUst], l));
    return {
      bolumler: [
        { ms: 200, el: false }, ikisi(700, "acik", s, l), ikisi(150, ["acik", "halka_yuzuk"], s, l), ikisi(700, "halka_yuzuk", s, l),
        ikisi(300, "halka_yuzuk", [s, sagUst], l), ...titre, { ms: 1000, el: false },
      ],
      beklenen: [],
      gosteri: { onizleme: false },
    };
  },

  // Gosteri: hareket karti (ilk acilis gibi), iki el; birincil el basparmak
  // asagi tutar (mikrofon gostergesi dolar). Masa yok: mikrofon durumunu
  // deneme komutu kendisi geri bildirir (gosterim).
  gosteri_kart() {
    const s = { x: 0.7, y: 0.62 }, l = { x: 0.28, y: 0.6 };
    const ikisi = (ms, poz, sc, lc, poz2 = "acik") => ({ ms, eller: [{ poz, capa: sc }, { poz: poz2, capa: lc, ayna: true }] });
    return {
      bolumler: [
        { ms: 200, el: false }, ikisi(800, "acik", s, l), ikisi(200, ["acik", "bas_asagi"], s, l), ikisi(1400, "bas_asagi", s, l),
        ikisi(300, ["bas_asagi", "acik"], s, l), ikisi(6000, "acik", s, l), { ms: 800, el: false },
      ],
      beklenen: ["kisayol:mikrofon_kapat"],
      gosteri: { kart: true, kartMs: 9000, kartGecikme: 2600 },
    };
  },

  // Iki el yakinlastirma (ayar: hareket_yakinlastir acik). Birincil (sag) el
  // once ETKIN olur; sol el gelir; iki cimdik ~0,4 sn; eller acilir
  // (yakinlastir) ve geri gelir (uzaklastir); cimdikler acilir. Tik yok.
  iki_el() {
    const s0 = { x: 0.38, y: 0.55 }, l0 = { x: 0.62, y: 0.55 }, s1 = { x: 0.28, y: 0.55 }, l1 = { x: 0.72, y: 0.55 };
    const ikisi = (ms, poz, sc, lc) => ({ ms, eller: [{ poz, capa: sc }, { poz, capa: lc, ayna: true }] });
    return {
      bolumler: [
        { ms: 300, el: false }, { ms: 600, poz: "acik", capa: s0 },
        ikisi(300, "acik", s0, l0), ikisi(150, ["acik", "cimdik_sol"], s0, l0), ikisi(450, "cimdik_sol", s0, l0),
        ikisi(500, "cimdik_sol", [s0, s1], [l0, l1]), ikisi(200, "cimdik_sol", s1, l1),
        ikisi(500, "cimdik_sol", [s1, s0], [l1, l0]), ikisi(150, ["cimdik_sol", "acik"], s0, l0), ikisi(500, "acik", s0, l0),
        { ms: 400, poz: "acik", capa: s0 }, { ms: 1800, el: false },
      ],
      beklenen: ["kisayol:yakinlastir", "kisayol:uzaklastir"],
    };
  },

  // Savurma ve sallama (ayar: hareket_firlat ve hareket_sallama acik). Sakin
  // acik avuc saga savrulur (sonraki uygulama), sonra el sallanir (masaustu).
  savurma() {
    const c = { x: 0.5, y: 0.55 }, sag = { x: 0.12, y: 0.55 }; // aynasiz x kuculur: kullanicinin sagi
    const v = [{ x: 0.24, y: 0.55 }, { x: 0.12, y: 0.55 }]; // sallama: 0,12 W'lik vuruslar
    const salla = [];
    for (let i = 0; i < 6; i++) salla.push({ ms: 150, poz: "acik", capa: [i === 0 ? sag : v[(i + 1) % 2], v[i % 2]] });
    return {
      bolumler: [
        { ms: 300, el: false }, { ms: 600, poz: "acik", capa: c }, { ms: 400, poz: "acik", capa: c },
        { ms: 200, poz: "acik", capa: [c, sag] }, { ms: 1100, poz: "acik", capa: sag },
        ...salla, { ms: 1100, poz: "acik", capa: v[1] }, { ms: 1800, el: false },
      ],
      beklenen: ["kisayol:uygulama_degistir:sonraki", "kisayol:masaustu_goster"],
    };
  },
};

// HAREKET_HEPSI: sentetik gosterim ve sinamalar icin butun Asama 13
// hareketleri acik (masa-dene el --hareketler hepsi ile ayni).
export const HAREKET_HEPSI = Object.freeze({
  hareket_halka: "acik", hareket_yakinlastir: "acik", hareket_pencere: "acik", hareket_tasi: "acik", hareket_firlat: "acik", hareket_sallama: "acik",
});
