// el-mantik.mjs — el hareketiyle fare denetiminin SAF islevleri (DOM yok,
// saat disaridan verilir). Sayfa (el-sayfa.mjs), sentetik kaynak
// (sentetik.mjs) ve Node sinamalari (el-mantik.test.mjs) ayni modulu kullanir.
//
// Akis (her kare):
//   MediaPipe elleri → ElIzleyici (kararli el kimligi, birincil el)
//   → birincil elin ozellikleri (parmak oranlari, cimdik oranlari, duruş)
//   → imlec capasi (0.7.18 varsayilan "parmak": basparmak ucu ile isaret
//     ucunun ortasinda gorunur ama avucun kati cercevesinden hesaplanir,
//     parmak bukulmesi oynatmaz; "avuc": isaret koku + avuc ortasi, eski)
//     → aynali kamera pikseli → One Euro (gercek kare
//     zamanlari) → kamera uzayinda tasma (duran el imleci oynatmaz)
//   → mutlak esleme (pencere: kenar paylari, kazanc; bindirme: iskeletle
//     ayni hologramEslemesi) ya da goreli (hiza bagli kazancla delta,
//     kavrama) → dondurma / cozulme → hedef piksel
//   → Denetleyici durum makinesi → eylemler (bas/birak/tekerlek).
// Ayar adlari web/ayar-tanim.json ile aynidir.

import { hologramEslemesi, aynaliKameradanEkrana, ekrandanAynaliKameraya, imlecKipi, bindirmeMutlak } from "./bindirme.mjs";

export const N = Object.freeze({
  BILEK: 0, BAS_CMC: 1, BAS_MCP: 2, BAS_IP: 3, BAS_UC: 4,
  ISARET_MCP: 5, ISARET_PIP: 6, ISARET_DIP: 7, ISARET_UC: 8,
  ORTA_MCP: 9, ORTA_PIP: 10, ORTA_DIP: 11, ORTA_UC: 12,
  YUZUK_MCP: 13, YUZUK_PIP: 14, YUZUK_DIP: 15, YUZUK_UC: 16,
  SERCE_MCP: 17, SERCE_PIP: 18, SERCE_DIP: 19, SERCE_UC: 20,
});

export const DURUM = Object.freeze({ BEKLEME: "BEKLEME", ETKIN: "ETKIN", DURAKLADI: "DURAKLADI" });

// El iskeleti (cizim icin): MediaPipe HAND_CONNECTIONS ile ayni.
export const BAGLANTILAR = Object.freeze([
  [0, 1], [1, 2], [2, 3], [3, 4], [0, 5], [5, 6], [6, 7], [7, 8], [5, 9], [9, 10], [10, 11], [11, 12],
  [9, 13], [13, 14], [14, 15], [15, 16], [13, 17], [0, 17], [17, 18], [18, 19], [19, 20],
]);

const YENI_EL_MS = 150;     // el yeniden gorununce bu sure cimdik baslamaz (izleme oturuyor)
const KAYDIRMA_PARCA = 10;  // tekerlek bu birimin katlariyla yollanir (120 = bir centik)
// BEKLET_KAYIP_MS: "dur" (beklet) sonrasi el bu kadar kadraj disinda kalirsa
// yeni acik avuc yeniden baslatabilir (tek karelik izleme kopmasi saymaz).
export const BEKLET_KAYIP_MS = 300;

export const kirp = (v, a, b) => Math.min(Math.max(v, a), b);

// ---------------------------------------------------------------- One Euro
// Casiez, Roussel, Vogel (CHI 2012). Turev, ozgun C++ uygulamasindaki gibi
// bir onceki HAM degerden alinir.
export function alfa(kesimHz, teSn) {
  const tau = 1 / (2 * Math.PI * kesimHz);
  return 1 / (1 + tau / teSn);
}

export class TekEuro {
  constructor(minKesim = 1, beta = 0, dKesim = 1) { this.ayarla(minKesim, beta, dKesim); this.sifirla(); }
  ayarla(minKesim, beta, dKesim) { this.minKesim = minKesim; this.beta = beta; this.dKesim = dKesim; }
  sifirla() { this.ham = null; this.suzulmus = null; this.turev = 0; this.t = null; }
  suz(x, tSn) {
    if (this.t === null) { this.ham = x; this.suzulmus = x; this.turev = 0; this.t = tSn; return x; }
    if (!(tSn > this.t)) return this.suzulmus; // ayni ya da geri giden zaman
    const te = tSn - this.t;
    const turevHam = (x - this.ham) / te;
    this.turev += alfa(this.dKesim, te) * (turevHam - this.turev);
    const kesim = this.minKesim + this.beta * Math.abs(this.turev);
    this.suzulmus += alfa(kesim, te) * (x - this.suzulmus);
    this.ham = x; this.t = tSn;
    return this.suzulmus;
  }
}

// ---------------------------------------------------------------- geometri
export function uzaklik(a, b) { return Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]); }

// noktalar: MediaPipe noktalarini ({x,y,z}) olcekli [x,y,z] dizisine cevirir.
export function noktalar(lm, sx = 1, sy = 1, sz = 1) { return lm.map(p => [p.x * sx, p.y * sy, (p.z || 0) * sz]); }

// capaNoktasi: goruntu (normal, aynasiz) koordinatinda isaret parmagi koku
// ile avuc ortasinin (bilek + dort parmak koku) ortalamasi. Cimdikte parmak
// uclari oynar, bu nokta oynamaz.
export function capaNoktasi(lm) {
  const avuc = [N.BILEK, N.ISARET_MCP, N.ORTA_MCP, N.YUZUK_MCP, N.SERCE_MCP];
  let ax = 0, ay = 0;
  for (const i of avuc) { ax += lm[i].x; ay += lm[i].y; }
  ax /= avuc.length; ay /= avuc.length;
  return { x: (lm[N.ISARET_MCP].x + ax) / 2, y: (lm[N.ISARET_MCP].y + ay) / 2 };
}

// ---------------------------------------------------------------- imlec capasi
// Imlec capasi (0.7.18): capa avuc ortasindayken ekranin ustune uzaninca
// imlec hedefe varmadan parmaklar kadrajdan cikiyordu. imlec_capasi:
//   "parmak" (varsayilan): imlec BASPARMAK UCU ILE ISARET PARMAGI UCUNUN
//     ORTASINDA gorunur (cimdikte uclarin bulustugu yer: tutma noktasi), ama
//     yeri parmak uclarindan degil AVUCUN KATI CERCEVESINDEN hesaplanir:
//     imlec = avuc capasi + olcu × (ofset.x × ex + ofset.y × ey). ex, ey avucun
//     eksenleri (ey: bilek → orta parmak koku; ex: serce koku → isaret koku,
//     ey'ye dik: basparmak tarafi), olcu bilek–orta kok uzakligi (goruntu
//     pikseli). Ofset yalniz el ACIK ve uclar birbirinden uzakken (cimdige,
//     sag tika, halkaya yaklasmiyor) gercek uc ortasindan yavasca ogrenilir
//     (PARMAK_OFSET_TAU_MS); baska her durusta (cimdik, yumruk, iki parmak,
//     halka, basparmak isareti) donar. Boylece parmak bukulmesi imleci HIC
//     oynatmaz (yalnız avucun yer degistirmesi), titreme avuc noktalarininki
//     kadardir (parmak ucu noktalari MediaPipe'ta en titrek olanlardir).
//     Neden yalniz uc ortasi degil: cimdikte ortasi az kayar ama yumruga,
//     iki parmaga, halkaya gecerken basparmak ucu cm'lerce oynar; yalniz
//     isaret ucu ise cimdikte ~5 cm (ekranda ~200 px) kayardi.
//   "avuc": eski davranis (capaNoktasi).
// Ofset el olcusu birimindedir (uzakliktan bagimsiz) ve el tarafindan
// bagimsizdir (ex hep basparmak tarafina bakar).
export const PARMAK_OFSETI = Object.freeze({ x: 0.4204, y: 0.3500 }); // sentetik acik el (sentetik.mjs POZLAR.acik): uc ortasi
export const PARMAK_OFSET_TAU_MS = 400;
// PARMAK_ONAY_MS: olcum ancak el bu kadar sure daha notr acik kalirsa
// ogrenilir; arada bir hareket (cimdik, halka, yumruk) baslarsa son olcumler
// atilir (hareketin baslangicinda basparmak oynar: imlece gecmesin).
export const PARMAK_ONAY_MS = 300;
// Ogrenme titreme getirmesin diye ofset her karede olcume kaymaz: onayli
// olcumler PARMAK_BLOK'luk obeklerde ortalanir; obek ortalamasi hedeften
// PARMAK_OFSET_ESIK'ten (el olcusu) fazla ayriliyorsa hedef o olur (el bicimi
// gercekten farkli), yoksa hedef degismez (duran elde imlec hic oynamaz).
// Ofset hedefe yalniz notr acik elde, PARMAK_OFSET_TAU_MS ile kayar.
export const PARMAK_BLOK = 20, PARMAK_OFSET_ESIK = 0.06;

// avucCercevesi: avucun kati cercevesi (goruntu pikseli: W, H olcegiyle).
export function avucCercevesi(lm, W = 1, H = 1) {
  const g = (i) => ({ x: lm[i].x * W, y: lm[i].y * H });
  const b = g(N.BILEK), o = g(N.ORTA_MCP), is = g(N.ISARET_MCP), s = g(N.SERCE_MCP);
  const olcu = Math.hypot(o.x - b.x, o.y - b.y) || 1e-9;
  const ey = { x: (o.x - b.x) / olcu, y: (o.y - b.y) / olcu };
  let ex = { x: is.x - s.x, y: is.y - s.y };
  const iz = ex.x * ey.x + ex.y * ey.y;
  ex = { x: ex.x - iz * ey.x, y: ex.y - iz * ey.y };
  const n = Math.hypot(ex.x, ex.y);
  ex = n > 1e-9 ? { x: ex.x / n, y: ex.y / n } : { x: -ey.y, y: ey.x };
  const c = capaNoktasi(lm);
  return { a: { x: c.x * W, y: c.y * H }, ex, ey, olcu };
}

// parmakCapasi: avuc cercevesi + ofset → goruntu noktasi (normal, aynasiz).
export function parmakCapasi(lm, ofset = PARMAK_OFSETI, W = 1, H = 1) {
  const f = avucCercevesi(lm, W, H);
  return { x: (f.a.x + f.olcu * (ofset.x * f.ex.x + ofset.y * f.ey.x)) / W, y: (f.a.y + f.olcu * (ofset.x * f.ex.y + ofset.y * f.ey.y)) / H };
}

// parmakOfsetiOlc: gercek basparmak ucu–isaret ucu ortasinin avuc
// cercevesindeki ofseti (el olcusu biriminde).
export function parmakOfsetiOlc(lm, W = 1, H = 1) {
  const f = avucCercevesi(lm, W, H);
  const dx = (lm[N.BAS_UC].x + lm[N.ISARET_UC].x) / 2 * W - f.a.x, dy = (lm[N.BAS_UC].y + lm[N.ISARET_UC].y) / 2 * H - f.a.y;
  return { x: (dx * f.ex.x + dy * f.ex.y) / f.olcu, y: (dx * f.ey.x + dy * f.ey.y) / f.olcu };
}

// parmakOfsetiOgrenilir: ofset yalniz notr acik elde ogrenilir: uclar
// basparmaktan uzak (acik elde ~1,2-1,5 el olcusu; cimdik, sag tik, halka
// tetigi baslarken basparmak ucu yaklasir: PARMAK_OGRENME_ORANI'nin altinda
// ogrenme durur, yaklasma esiginden once).
export const PARMAK_OGRENME_ORANI = 0.8;
export function parmakOfsetiOgrenilir(f, a) {
  const e = Math.max(PARMAK_OGRENME_ORANI, a.yaklasma);
  return f.poz === "acik" && f.cimdikSol > e && f.cimdikSag > e && f.cimdikYuzuk > e;
}

// elOzellikleri: el = { lm (goruntu, normal), dunya? (metre), genislik, yukseklik }.
// Oranlar el olcusune (bilek–orta parmak koku) boluner: uzakliga ve el
// boyuna bagli degildir. Dunya noktalari varsa (MediaPipe worldLandmarks:
// metrik, donmeye dayanikli) onlar, yoksa goruntu noktalari piksele
// olceklenerek kullanilir.
export function elOzellikleri(el, ayar) {
  const p = el.dunya ? noktalar(el.dunya) : noktalar(el.lm, el.genislik || 1, el.yukseklik || 1, el.genislik || 1);
  const bilek = p[N.BILEK];
  const olcu = uzaklik(bilek, p[N.ORTA_MCP]) || 1e-9;
  const oran = (uc, kok) => uzaklik(bilek, p[uc]) / (uzaklik(bilek, p[kok]) || 1e-9);
  const parmak = { isaret: oran(N.ISARET_UC, N.ISARET_MCP), orta: oran(N.ORTA_UC, N.ORTA_MCP),
    yuzuk: oran(N.YUZUK_UC, N.YUZUK_MCP), serce: oran(N.SERCE_UC, N.SERCE_MCP) };
  const acik = {}, kivrik = {};
  for (const k of Object.keys(parmak)) { acik[k] = parmak[k] >= ayar.acik_oran; kivrik[k] = parmak[k] <= ayar.kivrik_oran; }
  const cimdikSol = uzaklik(p[N.BAS_UC], p[N.ISARET_UC]) / olcu;
  const cimdikSag = uzaklik(p[N.BAS_UC], p[N.ORTA_UC]) / olcu;
  // Asama 13: basparmak–yuzuk (halka menu ya da sag tik secenegi) ve isaret–orta
  // uclari arasi (uclu cimdik: basparmak + isaret + orta bir arada).
  const cimdikYuzuk = uzaklik(p[N.BAS_UC], p[N.YUZUK_UC]) / olcu;
  const ucluOran = uzaklik(p[N.ISARET_UC], p[N.ORTA_UC]) / olcu;
  const basParmakSerbest = cimdikSol > ayar.acilma && cimdikSag > ayar.acilma;
  let poz = "diger";
  const kivrikSayi = ["isaret", "orta", "yuzuk", "serce"].filter(k => kivrik[k]).length;
  // Bindirme: basparmak yukari / asagi (mikrofon isareti). Yumruktan
  // ONCE bakilir: dort parmak kivrik ama basparmak uzanmis ve dikey; yoksa yumruk.
  const bas = basParmakYonu(el, p, olcu, kivrikSayi, kivrik);
  if (acik.isaret && acik.orta && acik.yuzuk && acik.serce && basParmakSerbest) poz = "acik";
  else if (bas) poz = bas;
  else if (kivrik.isaret && kivrik.orta && kivrik.yuzuk && kivrik.serce) poz = "yumruk";
  else if (acik.isaret && acik.orta && kivrik.yuzuk && kivrik.serce && basParmakSerbest) poz = "iki";
  // Goruntudeki sinir kutusu (normal, aynasiz) ve el olcusu (kamera pikseli).
  const W = el.genislik || 1, H = el.yukseklik || 1;
  let ks = Infinity, ku = Infinity, kg = -Infinity, ka = -Infinity;
  for (const q of el.lm) { ks = Math.min(ks, q.x); kg = Math.max(kg, q.x); ku = Math.min(ku, q.y); ka = Math.max(ka, q.y); }
  const olcuPx = Math.hypot((el.lm[N.BILEK].x - el.lm[N.ORTA_MCP].x) * W, (el.lm[N.BILEK].y - el.lm[N.ORTA_MCP].y) * H);
  return { olcu, parmak, acik, kivrik, kivrikSayi, cimdikSol, cimdikSag, cimdikYuzuk, ucluOran, poz, capa: capaNoktasi(el.lm),
    kutu: { sol: ks, ust: ku, sag: kg, alt: ka }, olcuPx };
}

// basParmakYonu (mikrofon isareti; MediaPipe Gesture Recognizer'in hazir
// siniflari Thumb_Up / Thumb_Down ile ayni duruslar, kendi kuralimizla):
// "bas_yukari" | "bas_asagi" | null. Kosullar (hepsi): isaret parmagi ve en az
// uc parmak kivrik (yumruk); basparmak ucu isaret kokunden el olcusunun en az
// yarisi uzakta (uzanmis; yumrukta uc isaretin orta bogumunun ustundedir);
// basparmagin MCP→uc yonu goruntude dikeyden en cok 40 derece sapar; ve uc,
// elin dikeyde en uc noktasidir (otekilerden en az 0,15 el olcusu
// otede): dik duran yumrukta en ustte parmak bogumlari, en altta bilek vardir.
// Yan tutulan basparmak ("otostop") ve yumruk boylece ayrilir.
export function basParmakYonu(el, p, olcu, kivrikSayi, kivrik) {
  if (kivrikSayi < 3 || !kivrik.isaret) return null;
  if (uzaklik(p[N.BAS_UC], p[N.ISARET_MCP]) / olcu < 0.5) return null;
  const W = el.genislik || 1, H = el.yukseklik || 1, lm = el.lm;
  const g = (i) => [lm[i].x * W, lm[i].y * H];
  const m = g(N.BAS_MCP), u = g(N.BAS_UC), dx = u[0] - m[0], dy = u[1] - m[1];
  if (Math.hypot(dx, dy) < 1e-6 || Math.abs(dx) > Math.abs(dy) * Math.tan(40 * Math.PI / 180)) return null;
  const olcuPx = Math.hypot((lm[N.BILEK].x - lm[N.ORTA_MCP].x) * W, (lm[N.BILEK].y - lm[N.ORTA_MCP].y) * H) || 1;
  const pay = 0.15 * olcuPx;
  let enUst = Infinity, enAlt = -Infinity;
  for (let i = 0; i < lm.length; i++) {
    if (i === N.BAS_UC || i === N.BAS_IP) continue;
    const y = lm[i].y * H;
    enUst = Math.min(enUst, y); enAlt = Math.max(enAlt, y);
  }
  if (dy < 0 && u[1] < enUst - pay) return "bas_yukari";
  if (dy > 0 && u[1] > enAlt + pay) return "bas_asagi";
  return null;
}

// yumrukBenzeri: dort parmaktan en az ucu kivrik ya da yumruk (yumrukta
// basparmak isaret ucuna degiyor; cimdik ve hareket sayilmaz). Basparmak
// yukari/asagi da yumruk benzeridir (cimdik baslamaz).
export function yumrukBenzeri(f) { return f.kivrikSayi >= 3 || f.poz === "yumruk"; }

// cimdikNoktasi: basparmak ucu ile isaret ucunun ortasi (aynali kamera pikseli).
export function cimdikNoktasi(el) {
  const W = el.genislik || 640, H = el.yukseklik || 360, a = el.lm[N.BAS_UC], b = el.lm[N.ISARET_UC];
  return { x: (1 - (a.x + b.x) / 2) * W, y: ((a.y + b.y) / 2) * H };
}

// capaPx: capa noktasi, aynali kamera pikseli.
export function capaPx(el, f) {
  const W = el.genislik || 640, H = el.yukseklik || 360, c = f ? f.capa : capaNoktasi(el.lm);
  return { x: (1 - c.x) * W, y: c.y * H };
}

// ---------------------------------------------------------------- Asama 13
// Adlandirilmis kisayollar: el hareketleri yalniz bunlari uretir (serbest
// klavye yazimi yok). Go'da el.KisayolAdlari ile ayni (Go sinamasi denetler).
// kamera_kapat ic istir: Go el kontrolunu kapatir (klavye girdisi yok).
// Bindirme: ses_sessiz, medya_onceki, pencere_kucult (kumandanin
// genel kisayollari) ve ic kisayollar mikrofon_kapat / mikrofon_ac /
// mikrofon_degistir (Go masa penceresinin mikrofonunu birakir ya da geri
// acar; klavye girdisi yok).
export const KISAYOLLAR = Object.freeze({
  ses_ac: "Ses +", ses_kis: "Ses −", ses_sessiz: "Sessiz (aç/kapa)", medya_oynat_duraklat: "Oynat / duraklat", medya_sonraki: "Sonraki parça",
  medya_onceki: "Önceki parça", uygulama_degistir: "Uygulama değiştir", masaustu_goster: "Masaüstünü göster", pencere_tam_ekran: "Pencereyi büyüt",
  pencere_geri: "Pencereyi geri al", pencere_kucult: "Pencereyi küçült", pencere_tasi: "Pencereyi taşı", yakinlastir: "Yakınlaştır", uzaklastir: "Uzaklaştır",
  kamera_kapat: "Kamerayı kapat", mikrofon_kapat: "Mikrofonu kapat", mikrofon_ac: "Mikrofonu aç", mikrofon_degistir: "Mikrofon aç/kapa",
});

// HALKA_MENU (bindirme): iki duzeyli halka (Kurtenbach ve Buxton
// 1993: dilim sayisi en cok 8, derinlik en cok 2 iken uzman secimi hizli ve
// hatasi %10'un altinda). Her halkada dilim 0 yukari, saat yonunde esit
// araliklarla; ana halka ve "El ayarlari" 8, otekiler 4 dilim (yukari, sag,
// asagi, sol: pusula yonleri en hizli ve en az hatali olanlardir). Oge
// turleri: kisayol (yaprak; Go'ya "kisayol" eylemi), alt (alt halkayi acar),
// ic (sayfanin kendi isi: hareket karti, kalibrasyon, ayar ac/kapa, kamera,
// imlec kipi; Go'ya eylem gitmez), geri (ana halkaya doner). null: bos dilim.
export const HALKA_MENU = Object.freeze({
  ana: Object.freeze([
    { id: "ses", simge: "🔊", ad: "Ses", alt: "ses" },
    { id: "medya", simge: "⏯", ad: "Medya", alt: "medya" },
    { id: "gecis", simge: "⧉", ad: "Uygulama", alt: "gecis" },
    { id: "pencere", simge: "▣", ad: "Pencere", alt: "pencere" },
    { id: "mikrofon", simge: "🎙", ad: "Mikrofon", kisayol: "mikrofon_degistir" },
    { id: "kamera", simge: "✕", ad: "Kamerayı kapat", kisayol: "kamera_kapat" },
    { id: "ayarlar", simge: "⚙", ad: "El ayarları", alt: "ayarlar" },
    // Asama 13.8: "Cihazlar" alt halkasi (firlatma hedefleri merkezden gelir;
    // cihazHalkasi). Hareket karti (eski "?" dilimi) ilk acilista ve
    // ⚙ → Hareketler'den acilir.
    { id: "cihazlar", simge: "📤", ad: "Cihazlar", alt: "cihazlar" },
  ]),
  // Yer tutucu: asil ogeler cihazlarAyarla ile gelir (halkaOgeleri).
  cihazlar: Object.freeze([
    { id: "cihaz_yok", simge: "…", ad: "Yükleniyor", bilgi: true },
    null,
    null,
    { id: "geri", simge: "↩", ad: "Geri", geri: true },
  ]),
  ses: Object.freeze([
    { id: "ses_ac", simge: "🔊", ad: "Ses +", kisayol: "ses_ac" },
    { id: "ses_sessiz", simge: "🔇", ad: "Sessiz", kisayol: "ses_sessiz" },
    { id: "ses_kis", simge: "🔉", ad: "Ses −", kisayol: "ses_kis" },
    { id: "geri", simge: "↩", ad: "Geri", geri: true },
  ]),
  medya: Object.freeze([
    { id: "oynat", simge: "⏯", ad: "Oynat / duraklat", kisayol: "medya_oynat_duraklat" },
    { id: "sonraki", simge: "⏭", ad: "Sonraki", kisayol: "medya_sonraki" },
    { id: "onceki", simge: "⏮", ad: "Önceki", kisayol: "medya_onceki" },
    { id: "geri", simge: "↩", ad: "Geri", geri: true },
  ]),
  gecis: Object.freeze([
    { id: "masaustu", simge: "🖥", ad: "Masaüstü", kisayol: "masaustu_goster" },
    { id: "sonraki_uyg", simge: "⇢", ad: "Sonraki uyg.", kisayol: "uygulama_degistir", yon: "sonraki" },
    { id: "onceki_uyg", simge: "⇠", ad: "Önceki uyg.", kisayol: "uygulama_degistir", yon: "onceki" },
    { id: "geri", simge: "↩", ad: "Geri", geri: true },
  ]),
  pencere: Object.freeze([
    { id: "buyut", simge: "⤢", ad: "Büyüt", kisayol: "pencere_tam_ekran" },
    { id: "eski", simge: "⤡", ad: "Eski boyut", kisayol: "pencere_geri" },
    { id: "kucult", simge: "▁", ad: "Küçült", kisayol: "pencere_kucult" },
    { id: "geri", simge: "↩", ad: "Geri", geri: true },
  ]),
  ayarlar: Object.freeze([
    { id: "iki_yakin", simge: "🔍", ad: "Çift el: yakınlaştır", ic: "ayar", ayar: "hareket_yakinlastir" },
    { id: "iki_pencere", simge: "⤢", ad: "Çift el: pencere", ic: "ayar", ayar: "hareket_pencere" },
    { id: "iki_tasi", simge: "✊", ad: "Çift el: tut-taşı", ic: "ayar", ayar: "hareket_tasi" },
    { id: "savurma", simge: "⇢", ad: "Savurma", ic: "ayar", ayar: "hareket_firlat" },
    { id: "sallama", simge: "👋", ad: "Sallama", ic: "ayar", ayar: "hareket_sallama" },
    { id: "kalibre", simge: "◎", ad: "Kalibrasyon", ic: "kalibrasyon" },
    // Ayarlar halkasi 8 dilimle dolu: Geri yerine Kamera (kamera secimi halkadan da yapilir). Ana
    // halkaya donmek icin: yumruk (kapatir) ve yeniden ac.
    { id: "kamera_sec", simge: "📷", ad: "Kamera", ic: "kamera" },
    // Imlec kipi (bindirmede mutlak varsayilan, goreli
    // secilebilir). Halka dolu oldugundan "Sağ / sol el"in yerine; el
    // tercihi ⚙ gelismis'te kalir.
    { id: "imlec", simge: "🎯", ad: "İmleç kipi", ic: "imlec_kipi" },
  ]),
});
// Cihazlar alt halkasi (Asama 13.8): ogeler merkezin firlatma hedefleridir
// (sayfa Go'nun "cihazlar" iletisiyle cihazlarAyarla cagirir). 3 hedefe dek
// 4 dilim (yukari, sag, asagi + sol Geri), 7'ye dek 8 dilim (son dilim Geri);
// fazlasi alinmaz. Hedef yoksa tek bilgi dilimi ("Cihaz yok" ya da neden).
// Oge: { id, simge, ad, firlat: hedef kimligi, kabul } — secilince Go'ya
// { t: "firlat", hedef, hareket: "halka" } eylemi gider; icerigi Go toplar.
export const CIHAZ_HALKA_EN_COK = 7;
export function cihazHalkasi(hedefler, neden) {
  const l = (Array.isArray(hedefler) ? hedefler : []).filter(h => h && typeof h.id === "string" && /^(aj|tv)_[0-9a-f]{12}$/.test(h.id))
    .slice(0, CIHAZ_HALKA_EN_COK)
    .map((h, i) => ({ id: "cihaz_" + i, simge: h.tur === "tv" ? "📺" : "💻", ad: String(h.ad || h.id).slice(0, 24), firlat: h.id,
      kabul: Array.isArray(h.kabul) ? h.kabul.slice(0, 3) : [] }));
  const geri = { id: "geri", simge: "↩", ad: "Geri", geri: true };
  if (l.length === 0) {
    const ad = neden ? "Liste alınamadı" : (hedefler ? "Cihaz yok" : "Yükleniyor");
    return Object.freeze([{ id: "cihaz_yok", simge: neden ? "✗" : "…", ad, bilgi: true, neden: neden || "" }, null, null, geri]);
  }
  if (l.length <= 3) {
    while (l.length < 3) l.push(null);
    return Object.freeze([...l, geri]);
  }
  while (l.length < 7) l.push(null);
  return Object.freeze([...l, geri]);
}
let cihazOgeleri = HALKA_MENU.cihazlar, cihazListesi = [];
// cihazlarAyarla, Go'dan gelen hedefleri alt halkaya koyar; yerinde bir
// hedef listesi gosterilirken cagrilirsa (secim elin altinda kaymasin)
// sayfa bunu halka kapanana dek erteler (gercekHedefVar).
export function cihazlarAyarla(hedefler, neden) {
  cihazListesi = (Array.isArray(hedefler) ? hedefler : []).filter(h => h && typeof h.id === "string" && /^(aj|tv)_[0-9a-f]{12}$/.test(h.id));
  cihazOgeleri = cihazHalkasi(hedefler, neden);
  return cihazOgeleri;
}
// firlatHedefiBul (tut ve firlat): yon ayarindaki ada uyan hedef (once tam,
// sonra tek parca eslesmesi; Turkce harf duyarsiz). Yoksa null.
const adDuz = (s) => String(s || "").trim().toLocaleLowerCase("tr-TR");
export function firlatHedefiBul(ad) {
  const d = adDuz(ad);
  if (!d) return null;
  const tam = cihazListesi.filter(h => adDuz(h.ad) === d);
  if (tam.length === 1) return tam[0];
  const parca = cihazListesi.filter(h => adDuz(h.ad).includes(d));
  return tam.length === 0 && parca.length === 1 ? parca[0] : null;
}
export const cihazAdlari = () => cihazListesi.map(h => String(h.ad || ""));
export const cihazHedefiGosteriliyor = () => cihazOgeleri.some(o => o && o.firlat);
// halkaOgeleri: menu kimliginin ogeleri (bilinmeyen: ana).
export const halkaOgeleri = (menu) => menu === "cihazlar" ? cihazOgeleri : (HALKA_MENU[menu] || HALKA_MENU.ana);
// HALKA_ALT_MS: alt halkasi olan dilimde (cimdik tutulurken) el bu kadar
// sabit kalinca alt halka acilir (hiyerarsik isaretleme menusunun
// "duraklayinca alt menu"su; birakmadan ikinci duzeye gecilir).
export const HALKA_ALT_MS = 350;

// Iki el hareketleri ve izlenecek el sayisi: biri aciksa MediaPipe 2 el izler.
// Bindirme kipinde de iki el izlenir (ikinci elin iskeleti cizilir, cift el
// ipucu icin ikinci el gorulmeli; model suresi ~2 kat).
export const IKI_EL_HAREKETLERI = Object.freeze(["hareket_yakinlastir", "hareket_pencere", "hareket_tasi"]);
export function ikiElGerekli(a) { return IKI_EL_HAREKETLERI.some(k => a[k] === "acik"); }
export function etkinElSayisi(a) {
  return Math.max(Math.round(a.el_sayisi || 1), ikiElGerekli(a) || a.el_gorunum === "bindirme" ? 2 : 1);
}

// halkaDurusu: halka menunun tetik durusu. yuzuk: basparmak–yuzuk ucu
// kapanma esiginin altinda ve uc cimdikten en yakini; uclu: basparmak,
// isaret ve orta uclari bir arada. Yumruk benzeri el hic tetiklemez.
export function halkaDurusu(f, a) {
  if (a.hareket_halka !== "acik" || yumrukBenzeri(f)) return false;
  if (a.halka_tetik === "uclu") return f.cimdikSol < a.kapanma && f.cimdikSag < a.kapanma && f.ucluOran < 0.4;
  return f.cimdikYuzuk < a.kapanma && f.cimdikYuzuk < f.cimdikSol && f.cimdikYuzuk < f.cimdikSag;
}
// halkaBirakildi: tetik durusu acildi mi (acilma esigi; gecikmeli esik).
export function halkaBirakildi(f, a) {
  if (a.halka_tetik === "uclu") return f.cimdikSol > a.acilma || f.cimdikSag > a.acilma;
  return f.cimdikYuzuk > a.acilma;
}
// halkaSektoru: merkezden (dx, dy; aynali kamera pikseli, y asagi) yon
// dilimi: 0 yukari, saat yonunde, n esit dilim. onceki >= 0 ise dilim siniri
// 8 derece gecikmeli (sinirda titremesin).
export function halkaSektoru(dx, dy, onceki = -1, n = 6) {
  const dilim = 360 / n;
  let aci = Math.atan2(dx, -dy) * 180 / Math.PI;
  if (aci < 0) aci += 360;
  if (onceki >= 0 && onceki < n) {
    const fark = Math.abs(((aci - onceki * dilim + 540) % 360) - 180);
    if (fark <= dilim / 2 + 8) return onceki;
  }
  return Math.floor(((aci + dilim / 2) % 360) / dilim);
}

// ---------------------------------------------------------------- mikrofon isareti
// MikIsareti (bindirme): basparmak ASAGI mik_ms (800) tutulunca
// "mikrofon_kapat", basparmak YUKARI tutulunca "mikrofon_ac". El sabit
// olmali (pencere hizi kucuk; savrulurken gecen basparmak sayilmaz), durus
// her karede ayni kalmali (bozulursa sure bastan). Tetiklendikten sonra
// durus birakilip (en az 300 ms baska durus ya da el yok) yeniden
// yapilmadikca tekrarlamaz; ayrica 1,5 sn dinlenme. Yumruk (basparmak
// sarili) ve yan basparmak bu durus degildir (basParmakYonu).
export const MIK_DINLENME_MS = 1500, MIK_BIRAK_MS = 300;
export class MikIsareti {
  constructor() { this.sifirla(); this.sonTetik = -Infinity; }
  sifirla() { this.poz = null; this.bas = null; this.bekleBirak = false; this.birakBas = null; }
  // adim: t (ms), poz (elOzellikleri.poz ya da null: el yok), sabit (el
  // kipirdamiyor), a (ayar). Donus: { eylem?: kisayol adi, gosterge }.
  adim(t, poz, sabit, a) {
    if (a.mik_isareti !== "acik") { this.sifirla(); return { gosterge: null }; }
    const durus = poz === "bas_asagi" || poz === "bas_yukari" ? poz : null;
    if (this.bekleBirak) {
      if (durus) { this.birakBas = null; return { gosterge: { durum: "tamam", yon: durus === "bas_asagi" ? "kapat" : "ac", ilerleme: 1 } }; }
      if (this.birakBas === null) this.birakBas = t;
      if (t - this.birakBas >= MIK_BIRAK_MS) this.bekleBirak = false;
      return { gosterge: null };
    }
    if (!durus || t - this.sonTetik < MIK_DINLENME_MS) { this.poz = null; this.bas = null; return { gosterge: null }; }
    if (durus !== this.poz || !sabit) { this.poz = durus; this.bas = t; }
    const ilerleme = kirp((t - this.bas) / Math.max(1, a.mik_ms), 0, 1);
    const yon = durus === "bas_asagi" ? "kapat" : "ac";
    if (ilerleme >= 1) {
      this.sonTetik = t; this.bekleBirak = true; this.birakBas = null; this.poz = null; this.bas = null;
      return { eylem: yon === "kapat" ? "mikrofon_kapat" : "mikrofon_ac", gosterge: { durum: "tamam", yon, ilerleme: 1 } };
    }
    return { gosterge: { durum: "aday", yon, ilerleme } };
  }
}

// eslestir: capa (goruntu, normal, aynasiz) → ekran pikseli. Goruntu
// aynalanir (el saga → imlec saga), kenar paylari disindaki ic dikdortgen
// monitorun tamamina eslenir, kazanc ic dikdortgenin ortasina gore buyutur.
export function eslestir(capa, ayar, ekran) { return eslestirAyna(1 - capa.x, capa.y, ayar, ekran, true); }

// eslestirAyna: aynali normal kamera koordinati (u: 0 sol, 1 sag) → ekran
// pikseli; kirpma false ise ic dikdortgenin disi monitorun disina tasar
// (kaydirma ve hiz olcumu icin).
export function eslestirAyna(u0, v0, ayar, ekran, kirpma = true) {
  const gx = 1 - ayar.kenar_sol - ayar.kenar_sag, gy = 1 - ayar.kenar_ust - ayar.kenar_alt;
  let u = 0.5 + ((u0 - ayar.kenar_sol) / gx - 0.5) * ayar.kazanc;
  let v = 0.5 + ((v0 - ayar.kenar_ust) / gy - 0.5) * ayar.kazanc;
  if (kirpma) { u = kirp(u, 0, 1); v = kirp(v, 0, 1); }
  return { x: ekran.sol + u * (ekran.genislik - 1), y: ekran.ust + v * (ekran.yukseklik - 1) };
}

// eslestirTers: ekran pikseli → capa (kirpma olmayan bolgede eslestir'in tersi).
export function eslestirTers(nokta, ayar, ekran) {
  const gx = 1 - ayar.kenar_sol - ayar.kenar_sag, gy = 1 - ayar.kenar_ust - ayar.kenar_alt;
  const u = 0.5 + ((nokta.x - ekran.sol) / (ekran.genislik - 1) - 0.5) / ayar.kazanc;
  const v = 0.5 + ((nokta.y - ekran.ust) / (ekran.yukseklik - 1) - 0.5) / ayar.kazanc;
  return { x: 1 - (ayar.kenar_sol + u * gx), y: ayar.kenar_ust + v * gy };
}

// imlectenCapaya: ekran pikseli → capa (goruntu, normal, aynasiz): gecerli
// mutlak eslemenin tersi (bindirmede mutlak kipte hologramEslemesi, kamera
// kamW x kamH; oteki durumlarda eslestirTers). Sentetik senaryolar kullanir.
export function imlectenCapaya(nokta, ayar, ekran, kamW = 640, kamH = 360) {
  if (!bindirmeMutlak(ayar)) return eslestirTers(nokta, ayar, ekran);
  const e = hologramEslemesi(ayar, kamW, kamH, ekran.genislik, ekran.yukseklik);
  const n = ekrandanAynaliKameraya({ x: nokta.x - ekran.sol, y: nokta.y - ekran.ust }, e);
  return { x: 1 - n.u, y: n.v };
}

// oluBolge: tasma (leash). Cikti, yeni noktayi en cok r piksel geriden
// izler: duran eldeki titreme imleci oynatmaz, sicrama olmaz.
export function oluBolge(onceki, yeni, r) {
  if (!onceki) return { x: yeni.x, y: yeni.y };
  const dx = yeni.x - onceki.x, dy = yeni.y - onceki.y, d = Math.hypot(dx, dy);
  if (d <= r) return onceki;
  const k = (d - r) / d;
  return { x: onceki.x + dx * k, y: onceki.y + dy * k };
}

// metinKirp (metin ayari, bindirme: kamera adi): denetim karakterleri atilir,
// UTF-8 olarak en cok n bayt (Go'nun Denetle'siyle ayni sinir).
export function metinKirp(s, n) {
  let o = "", b = 0;
  for (const c of String(s).replace(/[\u0000-\u001f\u007f-\u009f]/g, "")) {
    const u = new TextEncoder().encode(c).length;
    if (b + u > n) break;
    o += c; b += u;
  }
  return o;
}

// ayarDuzelt: kaydiricilardan gelen ayari tanim araliklarina ve ayarlar
// arasi kurallara (Go'daki Denetle ile ayni) uyacak bicimde duzeltir.
export function ayarDuzelt(ayar, tanimlar, degisen) {
  const a = { ...ayar };
  for (const t of tanimlar) {
    if (t.tur === "secim") { if (!t.secenekler.includes(a[t.ad])) a[t.ad] = t.varsayilan; continue; }
    if (t.tur === "metin") { a[t.ad] = typeof a[t.ad] === "string" ? metinKirp(a[t.ad], t.en_cok) : t.varsayilan; continue; }
    const v = Number(a[t.ad]);
    a[t.ad] = Number.isFinite(v) ? kirp(v, t.en_az, t.en_cok) : t.varsayilan;
  }
  if (a.goreli_kazanc > a.goreli_en_kazanc) {
    if (degisen === "goreli_en_kazanc") a.goreli_kazanc = a.goreli_en_kazanc; else a.goreli_en_kazanc = a.goreli_kazanc;
  }
  a.el_sayisi = Math.round(a.el_sayisi);
  const ad = (k) => tanimlar.find(t => t.ad === k);
  const e = 0.01;
  // Degisen ayar korunur, oteki itilir.
  if (degisen === "acilma" || degisen === "yaklasma") {
    if (a.kapanma >= a.acilma) a.kapanma = Math.max(ad("kapanma").en_az, a.acilma - e);
    if (a.yaklasma <= a.acilma) a.acilma = Math.max(a.kapanma + e, a.yaklasma - e);
  } else {
    if (a.acilma <= a.kapanma) a.acilma = Math.min(ad("acilma").en_cok, a.kapanma + e);
    if (a.yaklasma <= a.acilma) a.yaklasma = Math.min(ad("yaklasma").en_cok, a.acilma + e);
  }
  const ciftKirp = (x, y) => { if (a[x] + a[y] > 0.9) { if (degisen === y) a[x] = 0.9 - a[y]; else a[y] = 0.9 - a[x]; } };
  ciftKirp("kenar_sol", "kenar_sag");
  ciftKirp("kenar_ust", "kenar_alt");
  if (a.kivrik_oran >= a.acik_oran) {
    if (degisen === "kivrik_oran") a.acik_oran = Math.min(ad("acik_oran").en_cok, a.kivrik_oran + 0.05);
    else a.kivrik_oran = Math.max(ad("kivrik_oran").en_az, a.acik_oran - 0.05);
  }
  if (a.kayip_birak_ms > a.kayip_ms) {
    if (degisen === "kayip_ms") a.kayip_birak_ms = a.kayip_ms; else a.kayip_ms = a.kayip_birak_ms;
  }
  // Asama 13: yuzuk parmagi ayni anda sag tik ve halka tetigi olamaz; sag
  // tik sectiyse halka uclu tetige gecer (ya da tersi).
  if (a.sag_tik === "yuzuk" && a.halka_tetik === "yuzuk") {
    if (degisen === "halka_tetik") a.sag_tik = "orta"; else a.halka_tetik = "uclu";
  }
  // Uzun tutma sag tiki surukleme hazirligindan sonra gelmeli (yoksa
  // surukleme hic baslamaz).
  if (a.uzun_tik_ms < a.surukleme_bekle_ms + 100) {
    if (degisen === "surukleme_bekle_ms") a.uzun_tik_ms = Math.min(ad("uzun_tik_ms").en_cok, a.surukleme_bekle_ms + 100);
    else a.surukleme_bekle_ms = Math.max(ad("surukleme_bekle_ms").en_az, a.uzun_tik_ms - 100);
  }
  return a;
}

// ---------------------------------------------------------------- cimdik
// Gecikmeli esik (kapanma < acilma) ve sicrama onleme: kapanma esigi
// sicrama_ms, acilma esigi birakma_ms boyunca asilmis kalmadikca durum
// degismez. ekEsik, acilma esigine eklenir (el hizliyken parmaklar bulanir,
// uclar arasi uzaklik sisiyor: surukleme dusmesin). "yaklasiyor": oran
// yaklasma esiginin altinda ama henuz kapanmadi (imlec bu anda donar).
export class Cimdik {
  constructor(ayar) { this.ayar = ayar; this.sifirla(); }
  sifirla() { this.durum = "acik"; this.aday = null; }
  adim(oran, t, ekEsik = 0) {
    const a = this.ayar;
    if (this.durum === "kapali") {
      if (oran > a.acilma + ekEsik) {
        if (this.aday === null) this.aday = t;
        if (t - this.aday >= a.birakma_ms) { this.aday = null; this.durum = oran < a.yaklasma ? "yaklasiyor" : "acik"; return "birak"; }
      } else this.aday = null;
      return null;
    }
    if (oran < a.kapanma) {
      if (this.aday === null) this.aday = t;
      if (t - this.aday >= a.sicrama_ms) { this.aday = null; this.durum = "kapali"; return "bas"; }
      this.durum = "yaklasiyor";
      return null;
    }
    this.aday = null;
    this.durum = oran < a.yaklasma ? "yaklasiyor" : "acik";
    return null;
  }
}

// ---------------------------------------------------------------- el izleyici
// elMakul: hayalet el suzgeci. Goruntude cok kucuk (bilek–orta kok < 24 px:
// ~2 m'den uzak) ya da avuc eni / avuc boyu orani insan eline benzemeyen
// eller atilir (dunya noktalari varsa onlarla: donmeye dayanikli).
export const EN_KUCUK_EL_PX = 24;
export function elMakul(el) {
  const W = el.genislik || 1, H = el.yukseklik || 1;
  const g = (i) => [el.lm[i].x * W, el.lm[i].y * H, 0];
  const olcuPx = uzaklik(g(N.BILEK), g(N.ORTA_MCP));
  if (!(olcuPx >= EN_KUCUK_EL_PX)) return { makul: false, neden: "küçük", olcuPx };
  const p = el.dunya ? noktalar(el.dunya) : noktalar(el.lm, W, H, W);
  const oran = uzaklik(p[N.ISARET_MCP], p[N.SERCE_MCP]) / (uzaklik(p[N.BILEK], p[N.ORTA_MCP]) || 1e-9);
  if (!(oran >= 0.35 && oran <= 1.2)) return { makul: false, neden: "oran", olcuPx, oran };
  return { makul: true, olcuPx, oran };
}

// ElIzleyici, MediaPipe'in her karede verdigi elleri (dizi sirasi kararsiz)
// kararli kimliklere baglar: bir onceki capa noktasina (isaret koku + avuc
// ortasi; bilege yakin, cimdikte oynamaz) en yakin iz eslenir. El etiketi
// ("Left"/"Right") aynali goruntude guvenilmez (belgeler celisiyor): yalniz
// iki aday esit uzakliktayken hafif bir ayirt edicidir, hicbir mantik ona
// dayanmaz. Yeni iz ust uste 3 kare gorulmeden onaylanmaz (birincil olamaz).
// Birincil el, iz yasadikca birincil kalir; imleci yalniz o surer. Oteki
// eller veri modelinde durur (cizilir; iki el hareketleri, Asama 13) ama
// imlece etki etmez. Iz, unutma suresi gorulmezse silinir.
//
// Kimlik korunumu (Asama 13): eslemede izin son konumu yerine hizindan
// ongorulen konumu kullanilir (sabit hiz; en cok 150 ms ileri). Birbirinin
// onunden gecen (kesisen) iki el kimligini degistirmez. Tercih ("sag",
// "sol"; Asama 8.3a): birincil secilirken iki onayli el gorunuyorsa aynali
// goruntude sagdaki (kullanicinin sag eli) ya da soldaki secilir; tek el
// gorunuyorsa o el surer (tercih zorunluluk degildir). Birincil, izi
// yasadikca degismez.
export const ONAY_KARE = 3;
export class ElIzleyici {
  constructor() { this.izler = []; this.sonraki = 1; this.birincil = null; this.elenen = 0; }
  sifirla() { this.izler = []; this.birincil = null; }
  guncelle(t, eller, unutmaMs, tercih = "ilk") {
    const ESIK = 0.25, ETIKET_CEZA = 0.03;
    const makul = (eller || []).filter(e => elMakul(e).makul);
    this.elenen += (eller || []).length - makul.length;
    const adaylar = makul.map(e => ({ e, capa: capaNoktasi(e.lm) }));
    const ciftler = [];
    for (const iz of this.izler) {
      const ileri = Math.min(Math.max(t - iz.son, 0), 150);
      const ox = iz.capa.x + (iz.v ? iz.v.x * ileri : 0), oy = iz.capa.y + (iz.v ? iz.v.y * ileri : 0);
      for (let i = 0; i < adaylar.length; i++) {
        const d = Math.hypot(adaylar[i].capa.x - ox, adaylar[i].capa.y - oy) +
          (adaylar[i].e.el && iz.etiket && adaylar[i].e.el !== iz.etiket ? ETIKET_CEZA : 0);
        if (d < ESIK) ciftler.push({ iz, i, d });
      }
    }
    ciftler.sort((a, b) => a.d - b.d);
    const kullanilan = new Set(), eslenen = new Set();
    for (const c of ciftler) {
      if (kullanilan.has(c.i) || eslenen.has(c.iz)) continue;
      kullanilan.add(c.i); eslenen.add(c.iz);
      c.iz.ardisik = c.iz.el ? c.iz.ardisik + 1 : 1;
      if (c.iz.ardisik >= ONAY_KARE) c.iz.onayli = true;
      const yeni = adaylar[c.i].capa, dt = t - c.iz.son;
      if (c.iz.el && dt > 0) {
        const v = { x: (yeni.x - c.iz.capa.x) / dt, y: (yeni.y - c.iz.capa.y) / dt };
        c.iz.v = c.iz.v ? { x: 0.5 * c.iz.v.x + 0.5 * v.x, y: 0.5 * c.iz.v.y + 0.5 * v.y } : v;
      } else c.iz.v = null; // kayiptan donen iz: eski hiz gecersiz
      Object.assign(c.iz, { capa: yeni, son: t, el: adaylar[c.i].e, etiket: adaylar[c.i].e.el || c.iz.etiket });
    }
    for (const iz of this.izler) if (!eslenen.has(iz)) { iz.el = null; iz.ardisik = 0; }
    for (let i = 0; i < adaylar.length; i++) {
      if (kullanilan.has(i)) continue;
      this.izler.push({ kimlik: this.sonraki++, capa: adaylar[i].capa, son: t, ilk: t, el: adaylar[i].e, etiket: adaylar[i].e.el || "",
        ardisik: 1, onayli: ONAY_KARE <= 1, v: null });
    }
    // Onaysiz iz bir kare kaybolunca silinir; onayli iz unutma suresince yasar.
    this.izler = this.izler.filter(iz => iz.el || (iz.onayli && t - iz.son < unutmaMs));
    if (this.birincil !== null && !this.izler.some(iz => iz.kimlik === this.birincil)) this.birincil = null;
    if (this.birincil === null) {
      const gorunen = this.izler.filter(iz => iz.el && iz.onayli).sort((a, b) => a.ilk - b.ilk || a.kimlik - b.kimlik);
      if (gorunen.length >= 2 && (tercih === "sag" || tercih === "sol")) {
        // Aynali goruntude kullanicinin sag eli saga duser (1 - x buyuk).
        gorunen.sort((a, b) => tercih === "sag" ? a.capa.x - b.capa.x : b.capa.x - a.capa.x);
      }
      if (gorunen.length) this.birincil = gorunen[0].kimlik;
    }
    const b = this.izler.find(iz => iz.kimlik === this.birincil);
    return {
      birincil: b && b.el ? b.el : null,
      birincilKimlik: this.birincil,
      eller: this.izler.filter(iz => iz.el).map(iz => ({ kimlik: iz.kimlik, etiket: iz.etiket, onayli: iz.onayli, birincil: iz.kimlik === this.birincil, el: iz.el })),
      elenen: this.elenen,
    };
  }
}

// ---------------------------------------------------------------- denetleyici
// Durumlar: BEKLEME (imlec oynamaz) → acik avuc baslat_ms → ETKIN (imlec
// birincil eli izler, cimdikler tiklar) → yumruk yumruk_ms → DURAKLADI
// (imlec donuk, tik yok) → acik avuc devam_ms → ETKIN. El kayip_birak_ms
// gorulmezse basili dugme birakilir, kayip_ms gorulmezse BEKLEME (yeniden
// acik avuc gerekir). Gercek fare (Go) ya da kisayol (ana anahtar) dis
// duraklatmadir.
//
// El konumu (iki kipte ortak): capa → aynali kamera pikseli → One Euro
// (gercek kare zamanlariyla).
//   mutlak: konum kamera uzayinda tasinir (olu_bolge_kamera), kenar
//           paylari ve kazancla monitore eslenir (+ ekran tasmasi
//           olu_bolge_px); donmus imlec cozulunce kayarak yetisir.
//           Bindirmede (bindirme_imlec_kipi, varsayilan mutlak) esleme
//           kenar paylari/kazanc degil, iskeletin cizildigi
//           hologramEslemesi'dir (bindirme_kenar_payi): imlec elin
//           hologramdaki capasinin ustundedir. Hiz ve kaydirma olcusu
//           (mutlakL) her kipte eski eslemeyle kalir (davranis degismez).
//   goreli: hareket kapisi: konumun 200 ms'lik penceredeki hizi
//           hareket_esigi'ni (kamera px/sn) asinca imlec oynamaya baslar,
//           yarisinin altina inince durur; kapi kapaliyken dayanak el ile
//           birlikte sessizce yurur: duran eldeki titreme (ilintili olsa da)
//           imlece hic gecmez, birikip kaymaz. Kapi acikken konumun kare
//           basina degisimi hiza bagli kazancla (yavas el: goreli_kazanc,
//           hizli el: goreli_en_kazanc'a dek) imleci bulundugu yerden
//           kaydirir; imlec sanal ekrana (butun monitorler) kirpilir. Kavrama (fareyi kaldirmak gibi): el karenin kenarina
//           yaklasinca (kenar_bandi), yumrukta ya da el kaybolunca imlec
//           yerinde kalir; el serbestce rahat bolgeye (kenardan
//           kenar_bandi+0,2 iceri) getirilir, sonra kaldigi yerden surer.
//           ETKIN'e giriste, yumruktan donuste, el yeniden gorununce ve
//           gercek fare duraklamasindan sonra imlec konumu Go'nun bildirdigi
//           GERCEK imlecten alinir (imlecBildir).
//
// Asama 8.3a / 13 eklemeleri (her biri ayarla acilir/kapanir):
//   - kenar_olcusu "kutu": kavrama, capa noktasi yerine elin sinir kutusu
//     kenara yaklasinca (parmaklar kadrajdan tasmadan once) baslar.
//   - sag_tik: "orta" (basparmak–orta), "yuzuk" (basparmak–yuzuk) ya da
//     "uzun" (sol cimdigi uzun_tik_ms kipirdamadan tut: sag tik; basma,
//     birakma, surukleme ya da uzun tutma belli olana dek ertelenir).
//   - surukleme "tut": cimdik surukleme_bekle_ms kipirdamadan tutulmadikca
//     imlec tam donuk kalir (hizli tik surukleme olmaz); "kopma": eski
//     davranis (temas yerinden kopma_px uzaklasinca surukleme).
//   - halka menu: tetik durusu (halka_tetik) sabit el ile halka_ms tutulunca
//     halka acilir (imlec donar); el yone kayar, durus birakilinca secilen
//     dilimin kisayolu; merkezde birakma, yumruk, el kaybi, 6 sn: iptal.
//   - savurma (fırlat) ve sallama: acik avucla hizli yatay savurma uygulama
//     degistirir, el sallama masaustunu gosterir; goreli kipte savurmanin
//     imleci kaydirdigi yol geri alinir.
//   - kilit (IkiEl): iki el hareketi adayken/etkinken imlec donar, yeni
//     basma, yumruk, kaydirma ve halka yoktur; kilit kalkinca parmaklar
//     acilmadan basma olmaz.
//   - cimdik istatistigi (gunluk icin): basma orani, en dusuk oran, sure,
//     basiliyken elin kaymasi.
export const HALKA_ZAMAN_MS = 6000;
export class Denetleyici {
  constructor(ayar, ekran) {
    this.ayar = { ...ayar };
    this.euroX = new TekEuro(); this.euroY = new TekEuro();
    this.sol = new Cimdik(this.ayar); this.sag = new Cimdik(this.ayar);
    this.harici = { fare: false, kapali: false };
    this.goImlec = null;
    this.yeniAvucBekle = false; // beklet'ten ("dur") sonra acik avuc once birakilmali
    this.savurma = new Savurma();
    // Asama 13.8: tut ve firlat (geri sayim durum gecislerinden etkilenmez).
    this.tutFirlat = new TutFirlat(); this.firlatBekleyen = null; this.firlatOlay = null;
    this.mik = new MikIsareti(); this.mikG = null;
    // 0.7.18: parmak ucu imlecinin avuc cercevesindeki ofseti (ogrenilir; el
    // kaybinda sifirlanmaz: ayni kullanicinin el bicimi).
    this.parmakOfset = { ...PARMAK_OFSETI };
    this.istat = { sayi: 0, oranBas: 0, enDusuk: 0, sure: 0, kayma: 0, surukleme: 0, uzunSag: 0 };
    this.istatAktif = null;
    this.sanalGecmis = [];
    this.kamW = 640; this.kamH = 360;
    this.ekranAyarla(ekran);
    this.ayarla(ayar);
    this._sifirla(DURUM.BEKLEME);
    this.sonT = null;
    this.sanal = null;
    this.oncekiFare = false;
  }
  ayarla(ayar) {
    Object.assign(this.ayar, ayar);
    for (const e of [this.euroX, this.euroY]) e.ayarla(this.ayar.min_kesim, this.ayar.beta, this.ayar.d_kesim);
  }
  // ekran: imlecin eslendigi monitor {sol,ust,genislik,yukseklik} ve
  // istege bagli sanal ekran (butun monitorler; goreli kipte imlec buna kirpilir).
  ekranAyarla(ekran) {
    this.ekran = { sol: ekran.sol, ust: ekran.ust, genislik: ekran.genislik, yukseklik: ekran.yukseklik };
    this.sanalEkran = ekran.sanal ? { ...ekran.sanal } : { ...this.ekran };
    this._konumSifirla();
  }
  hariciAyarla(h) { Object.assign(this.harici, h); }
  // beklet: "dur" sozu (Asama 8.3, kurulu urun): basili dugme birakilir,
  // durum BEKLEME olur. Yeniden baslamak icin once yumruk yapilmali ya da el
  // kadrajdan en az BEKLET_KAYIP_MS cekilmeli, sonra acik avuc baslat_ms
  // tutulmali: "dur" dendiginde acik duran (ya da sonra acilan) avuc kontrolu
  // kendiliginden geri almaz. Donus: birakma eylemleri (Go dugmeleri zaten
  // birakir; sayfa da basili saymaz).
  beklet() {
    const ey = [];
    this._birak(ey);
    this._sifirla(DURUM.BEKLEME);
    this.yeniAvucBekle = true;
    return ey;
  }
  // kipDegisti: imlec kipi canli degisince dondurma/gecis/kaydirma birakilir;
  // goreli kip bir sonraki karede Go'nun imlecinden baslar (sicrama yok).
  kipDegisti() {
    const ey = [];
    this._birak(ey);
    if (!tutFirlatEtkin(this.ayar)) this._firlatIptal(); // goreli kipte tut ve firlat yok
    const d = this.durum;
    this._serbestBirak();
    this.durum = d;
    this.mutlakL = null; this.bindirmeL = null;
    return ey;
  }
  // imlecBildir: Go'nun okudugu gercek imlec (her ack'te).
  imlecBildir(n) { if (n && Number.isFinite(n.x) && Number.isFinite(n.y)) this.goImlec = { x: n.x, y: n.y }; }
  // goreli: gecerli imlec kipi (bindirmede bindirme_imlec_kipi, pencerede imlec_kipi).
  goreli() { return imlecKipi(this.ayar) === "goreli"; }

  _konumSifirla() {
    this.euroX.sifirla(); this.euroY.sifirla();
    this.kam = null; this.suzulmus = null; this.mutlakL = null; this.bindirmeL = null; this.oncekiKam = null; this.yenidenTemel = true; this.kavrama = false;
    this.gecmis = []; this.hareket = false; this.sanalGecmis = [];
    this.parmakKuyruk = []; // el yeniden gorundu: kayiptan onceki olcumler onaylanmadi
    this.savurma.sifirla();
  }
  _sifirla(durum) {
    this.durum = durum;
    this.acikBas = null; this.yumrukBas = null; this.kayipBas = null; this.elGorunme = null; this.acilmaBekle = false;
    this._serbestBirak();
  }
  // Imlecin ETKIN'e ozgu durumu: dondurma, gecis, cimdik, kaydirma, halka,
  // ertelenmis basma.
  _serbestBirak() {
    this.hedef = null; this.donuk = null; this.donukNeden = null; this.ofset = null;
    this.basili = null; this.basZaman = null; this.kopmaRef = null; this.tikBitis = null;
    this.kaydirma = null; this.kaydirmaAday = null; this.kaydirmaCikis = null; this.oncekiMutlak = null;
    this.yenidenTemel = true; this.kavrama = false;
    this.halka = null; this.bekleyenBas = null; this.surukHazir = false; this.surukIptal = false; this.istatAktif = null;
    this.savurma.sifirla();
    this.sol.sifirla(); this.sag.sifirla();
  }
  _birak(ey) {
    if (this.basili) ey.push({ t: "birak", d: this.basili });
    this.basili = null; this.basZaman = null; this.bekleyenBas = null; this.istatAktif = null; this.sol.sifirla(); this.sag.sifirla();
  }
  // _basiliAday: basili dugme ya da (sag_tik "uzun") ertelenmis sol basma.
  _basiliAday() { return this.basili || (this.bekleyenBas ? "sol" : null); }
  // mesgul: birincil el bir iste (basili, ertelenmis basma, kaydirma ya da
  // acik halka): iki el hareketi baslamaz.
  mesgul() { return !!(this._basiliAday() || this.kaydirma || this.halkaAcik()); }
  // halkaAcik: halka gorunur (cimdik tutulurken "acik" ya da alt halka
  // birakilinca yeniden cimdik bekleyen "bekle").
  halkaAcik() { return !!(this.halka && (this.halka.durum === "acik" || this.halka.durum === "bekle")); }

  // cimdikIstat: gunluk icin tik istatistigi ozeti (ortalamalar).
  cimdikIstat() {
    const s = this.istat, n = s.sayi || 1, y = (v, b = 3) => +(v / n).toFixed(b);
    return { sayi: s.sayi, oran_bas_ort: y(s.oranBas), en_dusuk_ort: y(s.enDusuk), sure_ort_ms: y(s.sure, 0), kayma_ort_px: y(s.kayma, 1),
      surukleme: s.surukleme, uzun_sag: s.uzunSag };
  }
  _istatBas(t, oran) { this.istatAktif = { t, oranBas: oran, enDusuk: oran }; }
  _istatIzle(oran) { if (this.istatAktif && Number.isFinite(oran)) this.istatAktif.enDusuk = Math.min(this.istatAktif.enDusuk, oran); }
  _istatBirak(t, serbest, suruklendi) {
    const s = this.istatAktif;
    if (!s) return;
    this.istatAktif = null;
    const i = this.istat;
    i.sayi++; i.oranBas += s.oranBas; i.enDusuk += s.enDusuk; i.sure += t - s.t;
    if (this.kopmaRef && serbest) i.kayma += Math.hypot(serbest.x - this.kopmaRef.x, serbest.y - this.kopmaRef.y);
    if (suruklendi) i.surukleme++;
  }
  // Goreli kipte imlecin son ~700 ms'lik yolu (savurmanin kaydirdigi imlec geri alinir).
  _sanalKaydet(t) {
    if (!this.sanal) return;
    this.sanalGecmis.push({ t, x: this.sanal.x, y: this.sanal.y });
    while (this.sanalGecmis.length > 1 && this.sanalGecmis[0].t < t - 700) this.sanalGecmis.shift();
  }
  _sanalGeri(tHedef) {
    for (const e of this.sanalGecmis) if (e.t >= tHedef) return { x: e.x, y: e.y };
    return this.sanalGecmis.length ? { ...this.sanalGecmis[0] } : null;
  }
  _dondur(nokta, neden) { if (!this.donuk) this.donuk = { x: nokta.x, y: nokta.y }; this.donukNeden = neden; }
  _coz(serbest) {
    if (this.goreli()) {
      // Goreli: imlec donmus yerinden surer; donukken yapilan el hareketi atilir.
      if (this.donuk) this.sanal = { x: this.donuk.x, y: this.donuk.y };
    } else if (this.donuk && this.ayar.kayma_ms > 0) this.ofset = { x: this.donuk.x - serbest.x, y: this.donuk.y - serbest.y };
    this.donuk = null; this.donukNeden = null;
  }
  _cikti(el, f, hedef, ey, ek = {}) {
    return {
      durum: this.durum, el: !!el, hedef: hedef ? { x: Math.round(hedef.x), y: Math.round(hedef.y) } : null, eylemler: ey,
      gosterge: {
        poz: f ? f.poz : null, cimdikSol: f ? f.cimdikSol : null, cimdikSag: f ? f.cimdikSag : null,
        donuk: !!this.donuk, donukNeden: this.donukNeden, kaydirma: !!this.kaydirma, basili: this.basili,
        baslatma: this.acikBas === null || !f ? 0 : kirp((this.sonT - this.acikBas) / (this.durum === DURUM.DURAKLADI ? this.ayar.devam_ms : this.ayar.baslat_ms), 0, 1),
        kenar: !!(f && this.kenarda), kavrama: this.kavrama, kip: imlecKipi(this.ayar), hareket: this.hareket,
        capa: this.kamNormal || null,
        kutu: f ? f.kutu : null, cimdikYuzuk: f ? f.cimdikYuzuk : null,
        bekleyen: !!this.bekleyenBas, surukHazir: !!(this._basiliAday() && this.surukHazir),
        halka: this.halka ? this._halkaGosterge(this.sonT) : null,
        mik: this.mikG,
        firlat: this.firlatBekleyen ? { ad: this.firlatBekleyen.ad, yon: this.firlatBekleyen.yon, sure: this.firlatBekleyen.sure,
          kalan: Math.max(0, Math.round(this.firlatBekleyen.bitis - this.sonT)) } : null,
        firlatOlay: this._firlatOlayAl(),
        ...ek,
      },
    };
  }

  // _imlecCapasi: imlecin izledigi el noktasi (goruntu, normal, aynasiz):
  // imlec_capasi "avuc"ta capaNoktasi, "parmak"ta (varsayilan) avuc
  // cercevesi + ogrenilen ofset (yukarida "imlec capasi").
  _imlecCapasi(el, f, dt) {
    const a = this.ayar;
    if (a.imlec_capasi === "avuc") return f.capa;
    const W = el.genislik || 640, H = el.yukseklik || 360, t = this.sonT;
    const q = this.parmakKuyruk || (this.parmakKuyruk = []);
    const o = parmakOfsetiOgrenilir(f, a) ? parmakOfsetiOlc(el.lm, W, H) : null;
    // Makul aralik disi (bozuk nokta) olcum de hareket gibi kuyrugu bosaltir.
    const notr = !!o && o.x >= 0 && o.x <= 1.2 && o.y >= -0.2 && o.y <= 1.4 && dt > 0;
    if (notr) q.push({ t, o });
    else q.length = 0;
    // PARMAK_ONAY_MS'den eski (ardindan el notr kalmis) olcumler obege girer.
    const b = this.parmakBlok || (this.parmakBlok = { n: 0, x: 0, y: 0 });
    while (q.length && t - q[0].t >= PARMAK_ONAY_MS) {
      const s = q.shift();
      b.n++; b.x += s.o.x; b.y += s.o.y;
      if (b.n >= PARMAK_BLOK) {
        const m = { x: b.x / b.n, y: b.y / b.n }, h = this.parmakHedef || PARMAK_OFSETI;
        if (Math.hypot(m.x - h.x, m.y - h.y) > PARMAK_OFSET_ESIK) this.parmakHedef = m;
        b.n = 0; b.x = 0; b.y = 0;
      }
    }
    const h = this.parmakHedef, p = this.parmakOfset;
    if (h && notr && (h.x !== p.x || h.y !== p.y)) {
      const k = 1 - Math.exp(-dt / PARMAK_OFSET_TAU_MS);
      this.parmakOfset = Math.hypot(h.x - p.x, h.y - p.y) < 1e-4 ? { ...h } : { x: p.x + (h.x - p.x) * k, y: p.y + (h.y - p.y) * k };
    }
    return parmakCapasi(el.lm, this.parmakOfset, W, H);
  }

  // _konum: el konumunu kamera uzayinda suzer ve tasir; mutlak eslemeyi
  // (kaydirma ve hiz icin iki kipte de) gunceller. capa: imlecin izledigi
  // nokta (_imlecCapasi).
  _konum(t, el, f, capa = f.capa) {
    const a = this.ayar, W = el.genislik || 640, H = el.yukseklik || 360;
    const kx = (1 - capa.x) * W, ky = capa.y * H; // aynali kamera pikseli
    const sx = this.euroX.suz(kx, t / 1000), sy = this.euroY.suz(ky, t / 1000);
    this.suzulmus = { x: sx, y: sy };
    this.gecmis.push({ t, x: sx, y: sy });
    while (this.gecmis.length > 1 && this.gecmis[0].t < t - 260) this.gecmis.shift();
    this.kam = oluBolge(this.kam, this.suzulmus, a.olu_bolge_kamera);
    this.kamNormal = { u: this.kam.x / W, v: this.kam.y / H };
    this.kamW = W; this.kamH = H;
    const u = sx / W, v = sy / H;
    // kutu (8.3a): elin sinir kutusunun kenara uzakligi; capa: capa noktasinin.
    const k = f.kutu;
    const mesafe = a.kenar_olcusu === "kutu" && k ? Math.min(k.sol, 1 - k.sag, k.ust, 1 - k.alt) : Math.min(u, 1 - u, v, 1 - v);
    this.kenarda = a.kenar_bandi > 0 && mesafe < a.kenar_bandi;
    this.kenarMesafe = mesafe;
    const m = eslestirAyna(this.kamNormal.u, this.kamNormal.v, a, this.ekran, false);
    this.mutlakL = oluBolge(this.mutlakL, m, a.olu_bolge_px);
    // Bindirmede mutlak: imlec, iskeletin cizildigi eslemeyle (monitorun
    // fiziksel pikseli; iskelet ayni eslemeyi CSS pikselinde kullanir).
    if (bindirmeMutlak(a)) {
      const ek = this.ekran, e = hologramEslemesi(a, W, H, ek.genislik, ek.yukseklik);
      const p = aynaliKameradanEkrana(this.kamNormal, e);
      this.bindirmeL = oluBolge(this.bindirmeL, { x: ek.sol + p.x, y: ek.ust + p.y }, a.olu_bolge_px);
    } else this.bindirmeL = null;
  }

  // pencereHizi: suzulmus konumun son ~200 ms'deki yer degistirmesinden hiz
  // (kamera px/sn). Gurultunun yer degistirmesi pencereyle buyumez, gercek
  // hareketinki buyur: kare basina turevden cok daha az gurultulu.
  _pencereHizi(t) {
    const g = this.gecmis, son = g[g.length - 1];
    let eski = g[0];
    for (const e of g) { if (e.t >= t - 200 - 1) { eski = e; break; } }
    if (!son || !eski || son.t - eski.t <= 0) return 0;
    return Math.hypot(son.x - eski.x, son.y - eski.y) / (son.t - eski.t) * 1000;
  }

  // _goreliIlerle (yalniz ETKIN): hareket kapisi aciksa suzulmus kamera
  // konumunun degisimini hiza bagli kazancla imlece ekler.
  _goreliIlerle(t, dt) {
    const a = this.ayar, k = this.suzulmus;
    if (this.yenidenTemel || !this.oncekiKam || !this.sanal) {
      const m = this.ekran;
      if (this.goImlec) this.sanal = { ...this.goImlec };
      else if (!this.sanal) this.sanal = { x: m.sol + (m.genislik - 1) / 2, y: m.ust + (m.yukseklik - 1) / 2 };
      this.sanal = this._sanalKirp(this.sanal);
      this.oncekiKam = { ...k }; this.yenidenTemel = false; this.hareket = false;
      this.gecmis = this.gecmis.slice(-1);
      return;
    }
    if (this.kavrama) {
      if (this.kenarMesafe >= kavramaBirakma(a)) this.kavrama = false;
      this.oncekiKam = { ...k };
      return;
    }
    if (this.kenarda) { this.kavrama = true; this.oncekiKam = { ...k }; return; }
    const ph = this._pencereHizi(t);
    if (!this.hareket && ph >= a.hareket_esigi) this.hareket = true;
    else if (this.hareket && ph < a.hareket_esigi / 2) this.hareket = false;
    if (!this.hareket) { this.oncekiKam = { ...k }; return; } // dayanak el ile yurur: birikme yok
    const dx = k.x - this.oncekiKam.x, dy = k.y - this.oncekiKam.y;
    this.oncekiKam = { ...k };
    if (dx === 0 && dy === 0) return;
    const hiz = Math.hypot(dx, dy) / Math.max(dt > 0 ? dt : 1000 / 15, 1) * 1000; // kamera px/sn
    const g = goreliKazanc(hiz, a);
    this.sanal = this._sanalKirp({ x: this.sanal.x + dx * g, y: this.sanal.y + dy * g });
  }
  _sanalKirp(n) {
    const e = this.sanalEkran;
    return { x: kirp(n.x, e.sol, e.sol + e.genislik - 1), y: kirp(n.y, e.ust, e.ust + e.yukseklik - 1) };
  }

  // adim: t (ms, artan, gercek kare zamani), el (birincil el ya da null),
  // kilit (IkiEl: iki el hareketi adayken/etkinken birincil el kilitlenir).
  adim(t, el, kilit = false) {
    const a = this.ayar, ey = [];
    const dt = this.sonT === null ? 0 : Math.max(0, t - this.sonT);
    this.sonT = t;
    if (this.harici.kapali) {
      this._firlatIptal(); // el kontrolu kapandi: bekleyen firlatma gitmez
      this._birak(ey);
      if (this.durum !== DURUM.BEKLEME) this._sifirla(DURUM.BEKLEME);
      this.acikBas = null;
      this.mik.sifirla(); this.mikG = null;
      return this._cikti(el, null, null, ey, { harici: "kapali" });
    }
    if (!el) {
      this.mikG = this.mik.adim(t, null, false, a).gosterge;
      if (this.kayipBas === null) this.kayipBas = t;
      const kayip = t - this.kayipBas;
      // beklet'ten sonra el kadrajdan cekildi: yeni acik avuc baslatabilir.
      if (this.yeniAvucBekle && kayip >= BEKLET_KAYIP_MS) this.yeniAvucBekle = false;
      // El kaybi: acik halka ve ertelenmis basma iptal (eylem yok); savurma unutulur.
      if (this.halka) { this.halka = null; this.acilmaBekle = true; } // donuk "halka" kalir; el donunce cozulur
      if (this.bekleyenBas) { this.bekleyenBas = null; this.istatAktif = null; this.sol.sifirla(); this.sag.sifirla(); }
      this.savurma.sifirla(); this.tutFirlat.sifirla();
      // Tut ve firlat: el atistan sonra kadrajdan cikabilir; geri sayim surer.
      this._firlatZamani(t, ey);
      this.acikBas = null; this.yumrukBas = null; this.kaydirmaAday = null; this.elGorunme = null;
      if (this.basili && kayip >= a.kayip_birak_ms) this._birak(ey);
      if (this.durum !== DURUM.BEKLEME && kayip >= a.kayip_ms) { this._birak(ey); this._sifirla(DURUM.BEKLEME); }
      const hedef = this.durum === DURUM.ETKIN ? (this.donuk || this.hedef) : null;
      return this._cikti(el, null, hedef, ey, { kayip });
    }
    if (this.kayipBas !== null || this.elGorunme === null) {
      // El (yeniden) goruldu: suzgec ve tasma eski konumdan kaymasin, goreli
      // kip yeni konumdan (Go'nun imlecinden) baslasin.
      this._konumSifirla();
    }
    this.kayipBas = null;
    if (this.elGorunme === null) this.elGorunme = t;
    const f = elOzellikleri(el, a);
    f.imlecCapa = this._imlecCapasi(el, f, dt);
    this._konum(t, el, f, f.imlecCapa);
    // Mikrofon isareti (bindirme): her durumda (BEKLEME, ETKIN, DURAKLADI;
    // "dur" beklerken de) calisir: fare girdisi degildir. Ana anahtar
    // kapaliyken yukarida doner.
    const mk = this.mik.adim(t, f.poz, this._pencereHizi(t) < Math.max(60, 3 * a.hareket_esigi), a);
    this.mikG = mk.gosterge;
    if (mk.eylem) ey.push({ t: "kisayol", ad: mk.eylem });

    if (this.harici.fare) {
      this._firlatIptal(); // gercek fare: sahibi baska bir is yapiyor
      // Go basili dugmeyi zaten birakti ve girdiyi engelliyor; burada da unutulur.
      const kalan = this.durum;
      this._serbestBirak();
      this.durum = kalan; this.acikBas = null; this.yumrukBas = null;
      // Duraklama bitince el hala cimdikliyse yeniden basilmaz: once acilmali.
      this.acilmaBekle = true;
      this.oncekiFare = true;
      return this._cikti(el, f, null, ey, { harici: "fare" });
    }
    if (this.oncekiFare) { this.oncekiFare = false; this.yenidenTemel = true; } // kullanici imleci oynatmis olabilir
    // Asama 13.8: tut ve firlat (yumrugu tutup hizla savur): ETKIN ve
    // DURAKLADI'da; geri sayim surerken eli acip yeniden yumruk iptal eder.
    if (a.hareket_tut_firlat === "acik" || this.firlatBekleyen) this._tutFirlat(t, f, ey, kilit);
    if (this.durum !== DURUM.ETKIN) {
      const sure = this.durum === DURUM.DURAKLADI ? a.devam_ms : a.baslat_ms;
      if (this.yeniAvucBekle) {
        // beklet ("dur"): acik avuc baslatmaz; once yumruk ya da el kadrajdan
        // cekilmeli (kasitli yeniden baslatma).
        if (f.poz === "yumruk") this.yeniAvucBekle = false;
        this.acikBas = null;
        return this._cikti(el, f, null, ey, { beklet: true });
      }
      if (f.poz === "acik") {
        if (this.acikBas === null) this.acikBas = t;
        if (t - this.acikBas >= sure) {
          this.durum = DURUM.ETKIN; this.acikBas = null; this._serbestBirak();
          if (this.goreli()) { this._goreliIlerle(t, dt); this.hedef = { ...this.sanal }; }
          else this.hedef = this._mutlakSerbest();
          return this._cikti(el, f, this.hedef, ey, { gecis: "ETKIN" });
        }
      } else this.acikBas = null;
      return this._cikti(el, f, null, ey);
    }
    let serbest;
    if (this.goreli()) { this._goreliIlerle(t, dt); serbest = this.sanal; } else serbest = this._mutlakSerbest();
    return this._etkin(t, dt, el, f, serbest, ey, kilit);
  }

  // ---------------------------------------------------------------- tut ve firlat
  // _tutFirlat: atis algilaninca yonun ayarindaki cihaz (firlat_<yon>) aday
  // olur ve tut_firlat_ms geri sayilir (hedef adi ekranda); sure dolunca
  // { t: "firlat", hedef, hareket: "savurma" }. Eli acip yeniden yumruk
  // ("geri tut") iptal eder. Yon atanmamissa ya da cihaz listede yoksa
  // yalniz bildirilir (firlatOlay), eylem yok.
  _tutFirlat(t, f, ey, kilit) {
    const a = this.ayar, b = this.firlatBekleyen;
    if (b) {
      if (f.poz !== "yumruk") b.acildi = true;
      else if (b.acildi) { this._firlatIptal(); return; }
      this._firlatZamani(t, ey);
      return;
    }
    // 0.7.18: tut ve firlat yalniz MUTLAK
    // imlec kipinde. Goreli kipte yumruk "kavrama"dir (fareyi kaldirmak
    // gibi): eli hizla tasimak savurma sayilip yanlis cihaza gonderebilirdi.
    if (a.hareket_tut_firlat !== "acik" || !tutFirlatEtkin(a) || this.durum === DURUM.BEKLEME || this.halka || kilit || this.basili || this.yeniAvucBekle) {
      this.tutFirlat.sifirla();
      return;
    }
    const s = this.tutFirlat.adim(t, this.suzulmus, f.poz === "yumruk", this.kamW, this.kamH);
    if (!s) return;
    const ad = String(a["firlat_" + s.yon] || "").trim();
    if (!ad) { this.firlatOlay = { tur: "yok", yon: s.yon }; return; }
    const h = firlatHedefiBul(ad);
    if (!h) { this.firlatOlay = { tur: "listede_yok", yon: s.yon, ad }; return; }
    const sure = kirp(Number(a.tut_firlat_ms) || 1500, 300, 5000);
    this.firlatBekleyen = { hedef: h.id, ad: String(h.ad || ad).slice(0, 40), yon: s.yon, bitis: t + sure, sure, acildi: false };
    this.firlatOlay = { tur: "aday", ad: this.firlatBekleyen.ad, yon: s.yon, sure };
  }
  _firlatZamani(t, ey) {
    const b = this.firlatBekleyen;
    if (!b || t < b.bitis) return;
    this.firlatBekleyen = null;
    ey.push({ t: "firlat", hedef: b.hedef, hareket: "savurma" });
    this.firlatOlay = { tur: "gonder", ad: b.ad, yon: b.yon, hedef: b.hedef };
  }
  _firlatIptal() {
    const b = this.firlatBekleyen;
    if (!b) return;
    this.firlatBekleyen = null;
    this.tutFirlat.sifirla();
    this.firlatOlay = { tur: "iptal", ad: b.ad, yon: b.yon };
  }
  _firlatOlayAl() { const o = this.firlatOlay; this.firlatOlay = null; return o; }

  // ---------------------------------------------------------------- halka
  _halkaGosterge(t) {
    const h = this.halka;
    if (!h) return null;
    const W = this.kamW || 640, H = this.kamH || 360;
    const menu = h.menu || "ana";
    const g = { durum: h.durum, menu, ogeler: halkaOgeleri(menu).map(o => o ? o.id : null), n: halkaOgeleri(menu).length, secili: h.secili ?? -1 };
    if (h.durum === "aday") g.ilerleme = kirp((t - h.bas) / Math.max(1, this.ayar.halka_ms), 0, 1);
    if (h.dwell && h.dwell.dilim >= 0) g.alt_ilerleme = kirp((t - h.dwell.t) / HALKA_ALT_MS, 0, 1);
    if (h.merkez) { g.merkez = { u: h.merkez.x / W, v: h.merkez.y / H }; g.r = h.r / W; }
    return g;
  }
  _halkaYaklasiyor(f) {
    const a = this.ayar;
    if (a.hareket_halka !== "acik" || yumrukBenzeri(f)) return false;
    if (a.halka_tetik === "uclu") return f.cimdikSol < a.yaklasma && f.cimdikSag < a.yaklasma && f.ucluOran < 0.6;
    return f.cimdikYuzuk < a.yaklasma && f.cimdikYuzuk < f.cimdikSol && f.cimdikYuzuk < f.cimdikSag;
  }
  // _halkaAdim (halka acik ya da bekle): yon secimi; birakmada yaprak secilir
  // (kisayol eylemi ya da sayfanin ic isi), alt halkali dilimde alt halka
  // "bekle"de acilir (yeniden tetik durusu: cimdik); cimdik tutulurken alt
  // halkali dilimde HALKA_ALT_MS sabit kalmak alt halkayi hemen (cimdikli)
  // acar. Yumruk, sure (her duzeyde HALKA_ZAMAN_MS), el kaybi: iptal.
  _halkaAdim(t, el, f, ey) {
    const a = this.ayar, h = this.halka;
    const kapat = (gecis, ek = {}) => {
      this.halka = null; this.acilmaBekle = true; // donukNeden "halka" kalir: sonraki karede cozulur
      this.hedef = { ...this.donuk };
      return this._cikti(el, f, this.hedef, ey, { gecis, ...ek });
    };
    const altAc = (menu, cimdikli) => {
      this.halka = { durum: cimdikli ? "acik" : "bekle", menu, bas: t, merkez: { ...this.suzulmus }, r: h.r, secili: -1, birakAday: null, dwell: null };
      this.hedef = { ...this.donuk };
      return this._cikti(el, f, this.hedef, ey, { gecis: "HALKA_ALT", alt: menu });
    };
    if (f.poz === "yumruk" || t - h.bas > HALKA_ZAMAN_MS) return kapat("HALKA_IPTAL");
    if (h.durum === "bekle") {
      // Alt halka gorunur, el acik: tetik durusu yeniden kapaninca secim baslar
      // (merkez o anki el; elin acikken gezinmesi secimi etkilemez).
      if (halkaDurusu(f, a)) {
        this.halka = { ...h, durum: "acik", bas: t, merkez: { ...this.suzulmus }, secili: -1, birakAday: null, dwell: null, bekledi: true };
      }
      this.hedef = { ...this.donuk };
      return this._cikti(el, f, this.hedef, ey);
    }
    const ogeler = halkaOgeleri(h.menu);
    const dx = this.suzulmus.x - h.merkez.x, dy = this.suzulmus.y - h.merkez.y;
    h.secili = Math.hypot(dx, dy) < h.r ? -1 : halkaSektoru(dx, dy, h.secili, ogeler.length);
    const oge = h.secili >= 0 ? ogeler[h.secili] : null;
    if (halkaBirakildi(f, a)) {
      if (h.birakAday === null) h.birakAday = t;
      if (t - h.birakAday >= a.birakma_ms) {
        // Alt halkada merkezde ilk birakma iptal degil: alt halka "bekle"de
        // kalir (duraklayip acan kisi secmeden birakabilir); ikinci kez iptal.
        if (!oge && h.menu !== "ana" && !h.bekledi) return altAc(h.menu, false);
        if (!oge) return kapat("HALKA_IPTAL");
        if (oge.alt) return altAc(oge.alt, false);
        if (oge.geri) return altAc("ana", false);
        if (oge.kisayol) ey.push(oge.yon ? { t: "kisayol", ad: oge.kisayol, yon: oge.yon } : { t: "kisayol", ad: oge.kisayol });
        if (oge.firlat) ey.push({ t: "firlat", hedef: oge.firlat, hareket: "halka" }); // Asama 13.8
        return kapat("HALKA_SECIM", { secim: oge.id, menu: h.menu, ic: oge.ic || null, ayarAdi: oge.ayar || null, firlat: oge.firlat || null, hedefAd: oge.firlat ? oge.ad : null });
      }
    } else h.birakAday = null;
    // Duraklayinca alt halka: cimdik tutulurken alt halkali dilimde el sabit.
    if (oge && (oge.alt || oge.geri) && h.birakAday === null) {
      const sabit = this._pencereHizi(t) < Math.max(60, 3 * a.hareket_esigi);
      if (!h.dwell || h.dwell.dilim !== h.secili || !sabit) h.dwell = { dilim: h.secili, t };
      else if (t - h.dwell.t >= HALKA_ALT_MS) return altAc(oge.alt || "ana", true);
    } else h.dwell = null;
    this.hedef = { ...this.donuk };
    return this._cikti(el, f, this.hedef, ey);
  }

  _mutlakSerbest() {
    const e = this.ekran, l = this.bindirmeL || this.mutlakL;
    return { x: kirp(l.x, e.sol, e.sol + e.genislik - 1), y: kirp(l.y, e.ust, e.ust + e.yukseklik - 1) };
  }

  _etkin(t, dt, el, f, serbest, ey, kilit = false) {
    const a = this.ayar;
    // Hiz (cimdik birakma toleransi) ve kaydirma, iki kipte de mutlak
    // eslemenin ekran pikseliyle olculur (kipten bagimsiz davranis).
    const ml = this.mutlakL;
    const hiz = this.oncekiMutlak && dt > 0 ? Math.hypot(ml.x - this.oncekiMutlak.x, ml.y - this.oncekiMutlak.y) / (dt / 1000) : 0;
    this.oncekiMutlak = { x: ml.x, y: ml.y };
    if (this.goreli()) this._sanalKaydet(t);

    // 0) Iki el kilidi (IkiEl): imlec donar; basma, yumruk, kaydirma, halka,
    // savurma yok. Kalkinca imlec cozulur, parmaklar acilmadan basma olmaz.
    if (kilit && !this._basiliAday() && !this.kaydirma) {
      this._dondur(this.hedef || serbest, "iki_el");
      this.yumrukBas = null; this.kaydirmaAday = null; this.halka = null; this.savurma.sifirla();
      this.sol.sifirla(); this.sag.sifirla();
      this.acilmaBekle = true;
      this.hedef = { ...this.donuk };
      return this._cikti(el, f, this.hedef, ey, { kilit: true });
    }
    if ((this.donukNeden === "iki_el" && !kilit) || (this.donukNeden === "halka" && !this.halka)) {
      this._coz(serbest);
      if (this.goreli()) serbest = this.sanal;
    }
    // Halka acik: yalniz yon secimi ve birakma.
    if (this.halkaAcik()) return this._halkaAdim(t, el, f, ey);

    // 1) Yumruk → DURAKLADI (dugme basili degilken).
    if (!this._basiliAday() && !this.kaydirma && f.poz === "yumruk") {
      if (this.yumrukBas === null) this.yumrukBas = t;
      if (t - this.yumrukBas >= a.yumruk_ms) {
        this._serbestBirak(); this.durum = DURUM.DURAKLADI; this.yumrukBas = null;
        return this._cikti(el, f, null, ey, { gecis: "DURAKLADI" });
      }
    } else this.yumrukBas = null;

    // 1b) Mikrofon isareti (basparmak yukari/asagi) tutulurken imlec donar
    // (durusa gecerken el kayar); durus bitince cozulur. Tik zaten yok
    // (yumruk benzeri el cimdik baslatmaz).
    const basDurusu = f.poz === "bas_yukari" || f.poz === "bas_asagi";
    if (basDurusu && !this._basiliAday() && !this.kaydirma) this._dondur(this.hedef || serbest, "mik");
    else if (this.donukNeden === "mik") { this._coz(serbest); if (this.goreli()) serbest = this.sanal; }

    // 2) Kaydirma: iki parmak (isaret + orta acik, yuzuk + serce kivrik,
    // basparmak serbest). Imlec donar, dikey el hareketi tekerlek olur.
    if (this.kaydirma) {
      if (f.poz !== "iki") {
        if (this.kaydirmaCikis === null) this.kaydirmaCikis = t;
        if (t - this.kaydirmaCikis >= a.kaydirma_ms) { this.kaydirma = null; this.kaydirmaCikis = null; this._coz(serbest); }
      } else this.kaydirmaCikis = null;
      if (this.kaydirma) {
        const dy = ml.y - this.kaydirma.sonY;
        this.kaydirma.sonY = ml.y;
        this.kaydirma.birikim += dy * a.kaydirma_hizi;
        const parca = Math.trunc(this.kaydirma.birikim / KAYDIRMA_PARCA) * KAYDIRMA_PARCA;
        if (parca !== 0) { this.kaydirma.birikim -= parca; ey.push({ t: "tekerlek", dy: parca, dx: 0 }); }
        this.hedef = { ...this.donuk };
        return this._cikti(el, f, this.hedef, ey);
      }
    } else if (!this._basiliAday() && f.poz === "iki") {
      if (this.kaydirmaAday === null) { this.kaydirmaAday = t; this._dondur(this.hedef || serbest, "kaydirma"); }
      if (t - this.kaydirmaAday >= a.kaydirma_ms) {
        this.kaydirma = { sonY: ml.y, birikim: 0 }; this.kaydirmaAday = null; this.kaydirmaCikis = null;
        this.sol.sifirla(); this.sag.sifirla();
        this.hedef = { ...this.donuk };
        return this._cikti(el, f, this.hedef, ey, { gecis: "KAYDIRMA" });
      }
    } else if (this.kaydirmaAday !== null) {
      this.kaydirmaAday = null;
      if (this.donukNeden === "kaydirma") this._coz(serbest);
    }
    if (this.goreli()) serbest = this.sanal; // _coz goreli kipte sanal'i yeniden temellendirebilir

    // 2b) Halka menu adayi: tetik durusu sabit elle halka_ms tutulur (imlec
    // donar, tik yok); el oynarsa sure yeniden baslar; durus bozulursa iptal.
    if (!this._basiliAday() && !this.kaydirma && this.kaydirmaAday === null && halkaDurusu(f, a)) {
      const sabit = this._pencereHizi(t) < Math.max(60, 3 * a.hareket_esigi);
      if (!this.halka) { this.halka = { durum: "aday", bas: t, secili: -1 }; this._dondur(this.hedef || serbest, "halka"); }
      else if (!sabit) this.halka.bas = t;
      this.sol.sifirla(); this.sag.sifirla();
      this.hedef = { ...this.donuk };
      if (t - this.halka.bas >= a.halka_ms) {
        this.halka = { durum: "acik", menu: "ana", bas: t, merkez: { ...this.suzulmus }, r: Math.max(18, 0.45 * f.olcuPx), secili: -1, birakAday: null, dwell: null };
        return this._cikti(el, f, this.hedef, ey, { gecis: "HALKA" });
      }
      return this._cikti(el, f, this.hedef, ey);
    } else if (this.halka && this.halka.durum === "aday") {
      this.halka = null; this.acilmaBekle = true; // tetik durusundan cikan parmaklar tik yapmasin
      if (this.donukNeden === "halka") { this._coz(serbest); if (this.goreli()) serbest = this.sanal; }
    }

    // 2c) Savurma (fırlat) ve sallama: acik avuc, basili/kaydirma yokken.
    if ((a.hareket_firlat === "acik" || a.hareket_sallama === "acik") && !this._basiliAday() && !this.kaydirma && this.kaydirmaAday === null) {
      const s = this.savurma.adim(t, this.suzulmus, f.poz === "acik", this.kamW, a);
      if (s) {
        if (this.goreli()) {
          // Savurma imleci hizla kaydirdi: savurmadan onceki yerine geri.
          const geri = this._sanalGeri(t - 500);
          if (geri) this.sanal = this._sanalKirp(geri);
          this.sanalGecmis = [];
          serbest = this.sanal;
        }
        if (this.donuk && this.donukNeden !== "basili") this._coz(serbest);
        ey.push(s.tur === "salla" ? { t: "kisayol", ad: "masaustu_goster" } : { t: "kisayol", ad: "uygulama_degistir", yon: s.yon === "sag" ? "sonraki" : "onceki" });
        this.hedef = { ...serbest };
        return this._cikti(el, f, this.hedef, ey, { gecis: s.tur === "salla" ? "SALLAMA" : "FIRLAT", savurma: s });
      }
    }

    // 3) Cimdikler: yalniz en yakin aday ilerler (sol: basparmak–isaret,
    // sag: basparmak–orta ya da sag_tik "yuzuk"te basparmak–yuzuk; "uzun"da
    // sag cimdik yok). Oran tek basina guvenilmez: yumrukta basparmak
    // isaret ucuna degiyor. Bu yuzden dort parmaktan en az ucu kivriksa
    // (yumruk benzeri) ya da cimdigin parmagi kivriksa cimdik BASLAMAZ;
    // yeni gorunen elde, halka tetigine yaklasirken de baslamaz. Basiliyken
    // bu kapilar uygulanmaz (birakma yalniz acilma esigiyle olur).
    const yeni = t - this.elGorunme < YENI_EL_MS;
    const sagYuzuk = a.sag_tik === "yuzuk";
    const sagOran = sagYuzuk ? f.cimdikYuzuk : f.cimdikSag;
    let rSol = f.cimdikSol, rSag = a.sag_tik === "uzun" ? Infinity : sagOran;
    const basAday = this._basiliAday();
    if (basAday === "sol") rSag = Infinity;
    else if (basAday === "sag") rSol = Infinity;
    else {
      if (this.acilmaBekle && f.cimdikSol > a.acilma && f.cimdikSag > a.acilma && (!sagYuzuk || f.cimdikYuzuk > a.acilma)) this.acilmaBekle = false;
      const kapali = yumrukBenzeri(f) || yeni || this.kaydirmaAday !== null || this.acilmaBekle || this._halkaYaklasiyor(f);
      if (kapali || f.kivrik.isaret) rSol = Infinity;
      if (kapali || (sagYuzuk ? f.kivrik.yuzuk : f.kivrik.orta)) rSag = Infinity;
      if (rSol <= rSag) rSag = Infinity; else rSol = Infinity;
    }
    this._istatIzle(basAday === "sag" ? sagOran : f.cimdikSol);
    // Hizli elde (bulanik parmaklar) acilma esigi gevser: 800 px/sn'de 0,
    // 2800 px/sn ve ustunde +0,15.
    const ekEsik = kirp((hiz - 800) / 2000, 0, 1) * 0.15;
    const olaySol = this.sol.adim(rSol, t, ekEsik), olaySag = this.sag.adim(rSag, t, ekEsik);
    const olay = olaySol ? { tur: olaySol, d: "sol" } : olaySag ? { tur: olaySag, d: "sag" } : null;
    const aday = basAday ? null : (rSol !== Infinity ? this.sol : rSag !== Infinity ? this.sag : null);

    if (olay && olay.tur === "bas") {
      this._dondur(this.hedef || serbest, "basili");
      this.basZaman = t; this.kopmaRef = { ...serbest }; this.tikBitis = null;
      this.surukHazir = a.surukleme !== "tut"; this.surukIptal = false;
      this._istatBas(t, olay.d === "sol" ? f.cimdikSol : sagOran);
      if (olay.d === "sol" && a.sag_tik === "uzun") this.bekleyenBas = { t, sagYapildi: false };
      else { this.basili = olay.d; ey.push({ t: "bas", d: olay.d }); }
    } else if (olay && olay.tur === "birak") {
      if (this.bekleyenBas) {
        // "uzun" kipte kisa cimdik: tik simdi (bas + birak, ayni noktada).
        if (!this.bekleyenBas.sagYapildi) ey.push({ t: "bas", d: "sol" }, { t: "birak", d: "sol" });
        this.bekleyenBas = null;
      } else ey.push({ t: "birak", d: olay.d });
      const tik = this.donukNeden === "basili";
      this._istatBirak(t, serbest, !tik);
      this.basili = null; this.basZaman = null;
      if (tik) { this.donukNeden = "tik"; this.tikBitis = t + a.cift_tik_ms; }
    } else if (basAday) {
      const uzak = Math.hypot(serbest.x - this.kopmaRef.x, serbest.y - this.kopmaRef.y) > a.kopma_px;
      // "uzun": kipirdamadan uzun_tik_ms tutulan sol cimdik sag tiktir.
      const b = this.bekleyenBas;
      if (b && !b.sagYapildi && this.donuk && !uzak && t - this.basZaman >= a.uzun_tik_ms) {
        ey.push({ t: "bas", d: "sag" }, { t: "birak", d: "sag" });
        b.sagYapildi = true; this.istat.uzunSag++;
      }
      // "tut": surukleme ancak cimdik surukleme_bekle_ms kipirdamadan
      // tutulduktan sonra hazirdir; daha once oynayan cimdik tiktir (imlec
      // birakmaya dek donuk kalir).
      if (!this.surukHazir && !this.surukIptal) {
        if (uzak) this.surukIptal = true;
        else if (t - this.basZaman >= a.surukleme_bekle_ms) this.surukHazir = true;
      }
      // Surukleme: temasin dondurma suresi gectikten sonra el temas anindaki
      // yerinden kopma_px uzaklasirsa imlec cozulur. Ertelenmis basma once bu
      // karede (imlec hala temas noktasinda) yollanir, imlec sonraki karede cozulur.
      if (this.donuk && this.surukHazir && !(b && b.sagYapildi) && t - this.basZaman >= a.dondurma_ms && uzak) {
        if (b) { this.bekleyenBas = null; this.basili = "sol"; ey.push({ t: "bas", d: "sol" }); }
        else this._coz(serbest);
      }
    } else {
      const yaklasiyor = aday && aday.durum === "yaklasiyor";
      if (this.donukNeden === "tik") {
        // Tiktan sonra cift_tik_ms boyunca imlec yerinde kalir (ikinci cimdik
        // ayni yere duser: cift tik); el belirgin uzaklasirsa hemen cozulur.
        const uzak = this.kopmaRef && Math.hypot(serbest.x - this.kopmaRef.x, serbest.y - this.kopmaRef.y) > a.kopma_px;
        if (uzak) this._coz(serbest);
        else if (t >= this.tikBitis) { if (yaklasiyor) this.donukNeden = "yaklasma"; else this._coz(serbest); }
      } else if (yaklasiyor) {
        this._dondur(this.hedef || serbest, "yaklasma");
      } else if (this.donukNeden === "yaklasma") {
        this._coz(serbest);
      }
    }
    if (this.goreli()) serbest = this.sanal;

    // 4) Hedef: donuk nokta; goreli kipte imlec; mutlakta serbest + sonen
    // gecis ofseti.
    let hedef;
    if (this.donuk) hedef = this.donuk;
    else if (this.goreli()) hedef = this.sanal;
    else if (this.ofset) {
      const k = a.kayma_ms > 0 ? Math.exp(-dt / a.kayma_ms) : 0;
      this.ofset = { x: this.ofset.x * k, y: this.ofset.y * k };
      if (Math.hypot(this.ofset.x, this.ofset.y) < 0.5) this.ofset = null;
      hedef = this.ofset ? { x: serbest.x + this.ofset.x, y: serbest.y + this.ofset.y } : serbest;
    } else hedef = serbest;
    this.hedef = { x: hedef.x, y: hedef.y };
    return this._cikti(el, f, this.hedef, ey);
  }
}

// kavramaBirakma: goreli kipte kavrama, el karenin kenarina bu uzakliktan
// (normal) daha iceri, yani rahat bolgeye donunce biter (sayfa bunu cizer).
// kutu kipinde olculen elin sinir kutusudur (kutu kareye sigmali: esik dar).
export function kavramaBirakma(a) {
  return a.kenar_olcusu === "kutu" ? Math.min(0.3, a.kenar_bandi * 2 + 0.02) : Math.min(0.45, a.kenar_bandi + 0.2);
}

// goreliKazanc: el hizina (kamera px/sn) bagli kazanc (ekran px / kamera px).
// Diz altinda sabit (ince is), ustunde hizin usuyle artar, en yuksek
// kazancta durur.
export function goreliKazanc(hiz, a) {
  return Math.min(a.goreli_en_kazanc, a.goreli_kazanc * Math.pow(Math.max(1, hiz / a.goreli_diz), a.goreli_us));
}

// ---------------------------------------------------------------- savurma
// Savurma (Asama 13): birincil elin aynali kamera konumu (suzulmus) ve
// durusu (acik avuc mu). Yalniz acik avuc sayilir; atistan sonra 900 ms
// dinlenme (donus hareketi yok sayilir).
//   firlat: son 300 ms'de yatay yer degistirme >= 0,3 W, dikey <= 0,6 x yatay,
//           hiz >= 1,1 W/sn ve savurmadan onceki 250 ms'de el sakin (< 0,06 W):
//           surekli gezinme ya da imleci uzaga atma savurma sayilmaz (goreli
//           kipte 0,3 W'lik hizli hareket imleci zaten ekranin disina atardi).
//   salla:  son 1,4 sn'de en az 4 yatay vurus (her biri >= 0,07 W, gecikmeli
//           donum 0,05 W), dikey yayilma <= 0,3 W, net yer degistirme <= 0,25 W.
export const SAVURMA_DINLENME_MS = 900;
export class Savurma {
  constructor() { this.g = []; this.sonAtis = -Infinity; }
  sifirla() { this.g = []; }
  adim(t, n, acik, W, a) {
    if (!n) return null;
    this.g.push({ t, x: n.x, y: n.y, acik });
    while (this.g.length && this.g[0].t < t - 1600) this.g.shift();
    if (t - this.sonAtis < SAVURMA_DINLENME_MS) return null;
    const s = (a.hareket_sallama === "acik" && this._salla(t, W)) || (a.hareket_firlat === "acik" && this._firlat(t, W)) || null;
    if (s) { this.sonAtis = t; this.g = []; }
    return s;
  }
  _firlat(t, W) {
    const p = this.g.filter(e => e.t >= t - 300);
    if (p.length < 3 || !p.every(e => e.acik)) return null;
    const e0 = p[0], en = p[p.length - 1], dx = en.x - e0.x, dy = en.y - e0.y, sure = en.t - e0.t;
    if (sure <= 0 || Math.abs(dx) < 0.3 * W || Math.abs(dy) > 0.6 * Math.abs(dx)) return null;
    if (Math.abs(dx) / sure * 1000 < 1.1 * W) return null;
    const once = this.g.filter(e => e.t >= e0.t - 250 && e.t < e0.t);
    if (once.length < 2) return null; // gecmis yok: karar verilmez
    // Sakinlik: savurmadan onceki butun noktalar 0,06 W'lik bir kutuda (gidip
    // gelen el, net yer degistirmesi kucuk olsa da sakin sayilmaz).
    const xs = once.map(e => e.x), ys = once.map(e => e.y);
    if (Math.max(...xs) - Math.min(...xs) > 0.06 * W || Math.max(...ys) - Math.min(...ys) > 0.06 * W) return null;
    return { tur: "firlat", yon: dx > 0 ? "sag" : "sol" };
  }
  _salla(t, W) {
    const p = this.g.filter(e => e.t >= t - 1400);
    if (p.length < 8 || !p.every(e => e.acik)) return null;
    const h = 0.05 * W;
    let yon = 0, uc = p[0].x;
    const uclar = [p[0].x];
    for (const e of p) {
      if (yon === 0) {
        if (Math.abs(e.x - uc) > h) { yon = e.x > uc ? 1 : -1; uc = e.x; }
        continue;
      }
      if (yon === 1) { if (e.x > uc) uc = e.x; else if (uc - e.x > h) { uclar.push(uc); yon = -1; uc = e.x; } }
      else { if (e.x < uc) uc = e.x; else if (e.x - uc > h) { uclar.push(uc); yon = 1; uc = e.x; } }
    }
    uclar.push(uc);
    let vurus = 0;
    for (let i = 1; i < uclar.length; i++) if (Math.abs(uclar[i] - uclar[i - 1]) >= 0.07 * W) vurus++;
    const ys = p.map(e => e.y), dikey = Math.max(...ys) - Math.min(...ys);
    if (vurus < 4 || dikey > 0.3 * W || Math.abs(p[p.length - 1].x - p[0].x) > 0.25 * W) return null;
    return { tur: "salla", vurus };
  }
}

// ---------------------------------------------------------------- tut ve firlat
// TutFirlat (Asama 13.8): yumruk ("tut") once TUT_FIRLAT_SAKIN_MS sakin
// (0,05 W x 0,05 H kutusunda) tutulur, sonra son 300 ms'de baskin eksende
// >= 0,3 (W ya da H'ye oranla) yer degistirme, hiz >= 1,2 (oran/sn), oteki
// eksen <= 0,6 x baskin: yon sag | sol | yukari | asagi (aynali goruntude
// ekran yonu). Yumruk duraklattigi icin bu sirada fare girdisi yoktur
// (surukleme ile karismaz); atistan sonra SAVURMA_DINLENME_MS dinlenme.
// tutFirlatEtkin: tut ve firlat gecerli imlec kipinde calisir mi (yalniz
// mutlak; 0.7.18). Ayarin kendisi (hareket_tut_firlat) ayrica acik olmali.
export const TUT_FIRLAT_GORELI_NEDEN = "yalnız mutlak imleç kipinde çalışır (göreli kipte yumrukla eli taşımak fırlatma sayılabilirdi)";
export function tutFirlatEtkin(a) { return imlecKipi(a) === "mutlak"; }

export const TUT_FIRLAT_SAKIN_MS = 400;
export const TUT_FIRLAT_YONLER = Object.freeze(["sag", "sol", "yukari", "asagi"]);
export class TutFirlat {
  constructor() { this.g = []; this.sonAtis = -Infinity; }
  sifirla() { this.g = []; }
  adim(t, n, yumruk, W, H) {
    if (!n || !W || !H) { this.g = []; return null; }
    this.g.push({ t, x: n.x, y: n.y, yumruk });
    while (this.g.length && this.g[0].t < t - 1200) this.g.shift();
    if (t - this.sonAtis < SAVURMA_DINLENME_MS) return null;
    const p = this.g.filter(e => e.t >= t - 300);
    if (p.length < 3 || !p.every(e => e.yumruk)) return null;
    const e0 = p[0], en = p[p.length - 1], sure = en.t - e0.t;
    if (sure <= 0) return null;
    const ox = (en.x - e0.x) / W, oy = (en.y - e0.y) / H;
    const yatay = Math.abs(ox) >= Math.abs(oy), d = yatay ? Math.abs(ox) : Math.abs(oy), diger = yatay ? Math.abs(oy) : Math.abs(ox);
    if (d < 0.3 || diger > 0.6 * d || d / sure * 1000 < 1.2) return null;
    const once = this.g.filter(e => e.t >= e0.t - TUT_FIRLAT_SAKIN_MS && e.t < e0.t);
    if (once.length < 3 || !once.every(e => e.yumruk) || e0.t - once[0].t < 0.8 * TUT_FIRLAT_SAKIN_MS) return null;
    const xs = once.map(e => e.x), ys = once.map(e => e.y);
    if (Math.max(...xs) - Math.min(...xs) > 0.05 * W || Math.max(...ys) - Math.min(...ys) > 0.05 * H) return null;
    this.sonAtis = t; this.g = [];
    return { yon: yatay ? (ox > 0 ? "sag" : "sol") : (oy > 0 ? "asagi" : "yukari") };
  }
}

// ---------------------------------------------------------------- iki el
// IkiEl (Asama 13): iki onayli el AYNI durusu iki_el_ms kararli tutunca
// hareket etkinlesir; aday ve etkinken (ve birincil el bir cimdige/yumruga
// yaklasirken oteki el de ayni durusa yaklasiyorsa) birincil el kilitlenir
// (Denetleyici: imlec donar, basma ve yumrukla duraklatma yok).
//   yakinlastir: iki cimdik; cimdik noktalari arasi uzaklik D (baslangic D0);
//                ln(D/D0) her ln(1 + yakinlastirma_adimi) degisiminde bir
//                centik yakinlastir/uzaklastir (Go: Ctrl + tekerlek); kare basina
//                en cok 2 centik; cimdiklerden biri acilinca ya da el kaybolunca biter.
//   pencere:     iki acik avuc; avuclar arasi uzaklik 1,5 katina cikar ve iki el
//                zit yonlere (her biri >= 0,04 W) giderse pencereyi buyut;
//                0,65'ine inerse geri al. Hareket basina tek eylem; 1,5 sn'de
//                olmazsa eylemsiz biter.
//   tasi:        iki yumruk: avuclarin ortak yer degistirmesi (kamera → ekran
//                olcegi) on plandaki pencereyi tasir; yumruklardan biri acilinca biter.
// Bitince iki el de durustan cikana dek yeniden baslamaz (tek hareket, tek
// eylem). Yalniz ETKIN'de; birincil el bir isteyken (basili, kaydirma, halka)
// baslamaz. El kaybi IKI_EL_KAYIP_MS'e dek tolere edilir.
export const IKI_EL_KAYIP_MS = 200;
const uz2 = (a, b) => Math.hypot(a.x - b.x, a.y - b.y);
export class IkiEl {
  constructor(ayar) { this.ayar = ayar; this.sifirla(); }
  ayarla(a) { this.ayar = a; }
  sifirla() { this.durum = "yok"; this.tur = null; this.adayBas = null; this.kayipBas = null; this.cikis = null; this.e = null; this.son = null; this.bitisNeden = null; }
  _poz(f) {
    const a = this.ayar;
    if (yumrukBenzeri(f)) return f.poz === "yumruk" ? "yumruk" : "kivrik";
    if (f.cimdikSol < a.kapanma) return "cimdik";
    if (f.poz === "acik") return "acik";
    if (f.cimdikSol < a.yaklasma && !f.kivrik.orta && !f.kivrik.yuzuk) return "yaklasiyor";
    return "diger";
  }
  _tur(pb, pd) {
    const a = this.ayar;
    if (pb === "cimdik" && pd === "cimdik" && a.hareket_yakinlastir === "acik") return "yakinlastir";
    if (pb === "acik" && pd === "acik" && a.hareket_pencere === "acik") return "pencere";
    if (pb === "yumruk" && pd === "yumruk" && a.hareket_tasi === "acik") return "tasi";
    return null;
  }
  // _onKilit: iki el birlikte bir hareketin durusuna yaklasiyor: birincil
  // elin kendi isi (tik, yumrukla duraklatma) baslamasin.
  _onKilit(pb, pd) {
    const a = this.ayar, cim = (p) => p === "cimdik" || p === "yaklasiyor", yum = (p) => p === "yumruk" || p === "kivrik";
    return (a.hareket_yakinlastir === "acik" && cim(pb) && cim(pd)) || (a.hareket_tasi === "acik" && yum(pb) && pd === "yumruk");
  }
  _gosterge(t) {
    if (this.durum === "yok" || !this.son) return null;
    const { nb, nd, W, H } = this.son, nok = this.tur === "yakinlastir" ? [nb.p, nd.p] : [nb.c, nd.c];
    const g = { tur: this.tur, durum: this.durum, noktalar: nok.map(n => ({ u: n.x / W, v: n.y / H })) };
    if (this.durum === "aday") g.ilerleme = kirp((t - this.adayBas) / Math.max(1, this.ayar.iki_el_ms), 0, 1);
    if (this.e && this.e.oran !== undefined) g.oran = +this.e.oran.toFixed(3);
    if (this.e && this.tur === "yakinlastir") g.adim = this.e.adim;
    if (this.durum === "bitti") g.neden = this.bitisNeden;
    return g;
  }
  adim(t, iz, den) {
    const a = this.ayar, bos = { kilit: false, eylemler: [], gosterge: null };
    if (!ikiElGerekli(a) || den.durum !== DURUM.ETKIN) { if (this.durum !== "yok") this.sifirla(); return bos; }
    const gorunen = iz.eller.filter(e => e.onayli);
    const b = gorunen.find(e => e.birincil), d = gorunen.find(e => !e.birincil);
    if (!b || !d) {
      if (this.durum !== "yok") {
        if (this.kayipBas === null) this.kayipBas = t;
        if (t - this.kayipBas < IKI_EL_KAYIP_MS) return { kilit: true, eylemler: [], gosterge: this._gosterge(t) };
      }
      this.sifirla();
      return bos;
    }
    this.kayipBas = null;
    if (this.durum !== "etkin" && this.durum !== "bitti" && den.mesgul()) { this.sifirla(); return bos; }
    const fb = elOzellikleri(b.el, a), fd = elOzellikleri(d.el, a);
    const pb = this._poz(fb), pd = this._poz(fd);
    const W = b.el.genislik || 640, H = b.el.yukseklik || 360;
    this.son = { nb: { c: capaPx(b.el, fb), p: cimdikNoktasi(b.el) }, nd: { c: capaPx(d.el, fd), p: cimdikNoktasi(d.el) }, W, H,
      kazanc: (den.ekran.genislik || 1920) / W };
    if (this.durum === "etkin") return this._etkin(t, fb, fd, pb, pd);
    if (this.durum === "bitti") {
      if (this._tur(pb, pd) === this.tur) return { kilit: true, eylemler: [], gosterge: this._gosterge(t) };
      this.sifirla();
      return bos;
    }
    const tur = this._tur(pb, pd);
    if (!tur) {
      this.durum = "yok"; this.tur = null; this.adayBas = null;
      return { kilit: this._onKilit(pb, pd), eylemler: [], gosterge: null };
    }
    const { nb: yb, nd: yd } = this.son;
    if (this.tur !== tur || this.durum !== "aday") {
      this.tur = tur; this.adayBas = t; this.durum = "aday"; this.adayRef = { b: { ...yb.c }, d: { ...yd.c } };
    } else if (uz2(yb.c, this.adayRef.b) > 0.04 * W || uz2(yd.c, this.adayRef.d) > 0.04 * W) {
      // Kararlilik: eller duruşta ama kipirdiyor: sure yeniden baslar (once dur, sonra hareket et).
      this.adayBas = t; this.adayRef = { b: { ...yb.c }, d: { ...yd.c } };
    }
    if (t - this.adayBas >= a.iki_el_ms) {
      const { nb, nd } = this.son;
      this.durum = "etkin"; this.cikis = null;
      if (tur === "yakinlastir") this.e = { D0: Math.max(uz2(nb.p, nd.p), 1), adim: 0, oran: 1 };
      else if (tur === "pencere") this.e = { D0: Math.max(uz2(nb.c, nd.c), 1), bas: t, b0: { ...nb.c }, d0: { ...nd.c }, oran: 1 };
      else this.e = { m: { x: (nb.c.x + nd.c.x) / 2, y: (nb.c.y + nd.c.y) / 2 }, birikim: { x: 0, y: 0 } };
      this.e.m0 = this.e.m;
    }
    return { kilit: true, eylemler: [], gosterge: this._gosterge(t) };
  }
  _etkin(t, fb, fd, pb, pd) {
    const a = this.ayar, { nb, nd, W, kazanc } = this.son, ey = [];
    const bitir = (neden) => { this.durum = "bitti"; this.bitisNeden = neden; return { kilit: true, eylemler: ey, gosterge: this._gosterge(t) }; };
    const surdur = (bozuk, ms) => {
      if (!bozuk) { this.cikis = null; return false; }
      if (this.cikis === null) this.cikis = t;
      return t - this.cikis >= ms;
    };
    if (this.tur === "yakinlastir") {
      if (surdur(fb.cimdikSol > a.acilma || fd.cimdikSol > a.acilma, a.birakma_ms)) return bitir("bırakıldı");
      const D = uz2(nb.p, nd.p);
      this.e.oran = D / this.e.D0;
      const hedef = Math.trunc(Math.log(Math.max(D, 1) / this.e.D0) / Math.log(1 + a.yakinlastirma_adimi));
      const fark = hedef - this.e.adim;
      if (fark !== 0 && this.cikis === null) {
        const n = Math.min(Math.abs(fark), 2), yon = Math.sign(fark);
        ey.push({ t: "kisayol", ad: yon > 0 ? "yakinlastir" : "uzaklastir", adim: n });
        this.e.adim += yon * n;
      }
    } else if (this.tur === "pencere") {
      if (surdur(!(pb === "acik" && pd === "acik"), 150)) return bitir("duruş bozuldu");
      const oran = uz2(nb.c, nd.c) / this.e.D0;
      this.e.oran = oran;
      const hb = nb.c.x - this.e.b0.x, hd = nd.c.x - this.e.d0.x;
      const zit = hb * hd < 0 && Math.min(Math.abs(hb), Math.abs(hd)) >= 0.04 * W;
      // Hiz: avuclar arasi yatay acikligin son 150 ms'deki degisimi (W/sn);
      // yavas kayma (dinlenen eller) sayilmaz, hizli acma/kapama sayilir.
      const g = (this.e.gecmis = this.e.gecmis || []);
      g.push({ t, s: Math.abs(nb.c.x - nd.c.x) });
      while (g.length > 1 && g[0].t < t - 150) g.shift();
      const hiz = g.length > 1 && g[g.length - 1].t > g[0].t ? (g[g.length - 1].s - g[0].s) / (g[g.length - 1].t - g[0].t) * 1000 / W : 0;
      if (zit && oran >= 1.5 && hiz >= 0.5) { ey.push({ t: "kisayol", ad: "pencere_tam_ekran" }); return bitir("büyütüldü"); }
      if (zit && oran <= 0.65 && hiz <= -0.5) { ey.push({ t: "kisayol", ad: "pencere_geri" }); return bitir("geri alındı"); }
      if (t - this.e.bas > 1500) return bitir("süre doldu");
    } else if (this.tur === "tasi") {
      if (surdur(!(pb === "yumruk" && pd === "yumruk"), 150)) return bitir("bırakıldı");
      const m = { x: (nb.c.x + nd.c.x) / 2, y: (nb.c.y + nd.c.y) / 2 };
      const onceki = this.e.m;
      this.e.m = { x: 0.6 * onceki.x + 0.4 * m.x, y: 0.6 * onceki.y + 0.4 * m.y }; // yumruk noktalari titrer
      if (this.cikis === null) {
        this.e.birikim.x += (this.e.m.x - onceki.x) * kazanc;
        this.e.birikim.y += (this.e.m.y - onceki.y) * kazanc;
      }
      const ix = Math.trunc(this.e.birikim.x), iy = Math.trunc(this.e.birikim.y);
      if (Math.abs(ix) >= 2 || Math.abs(iy) >= 2) {
        ey.push({ t: "kisayol", ad: "pencere_tasi", dx: ix, dy: iy });
        this.e.birikim.x -= ix; this.e.birikim.y -= iy;
      }
      this.e.oran = Math.hypot(this.e.m.x - this.e.m0.x, this.e.m.y - this.e.m0.y) / W;
    }
    return { kilit: true, eylemler: ey, gosterge: this._gosterge(t) };
  }
}

// ---------------------------------------------------------------- kalibrasyon
// Kalibrasyon (8.3a): kisiye ozel esikler. Adimlar: acik avuc (1,5 sn),
// cimdik (en az 3 kez birlestir-ayir; en cok 8 sn), yumruk (1,5 sn). Yalniz
// birincil elin karesi sayilir (elsiz kare yok sayilir). Sonuc: kapanma,
// acilma, yaklasma (acik avuctaki basparmak–isaret orani ile cimdikteki en
// dusuk oranin arasi: %35, %55, %80) ve kivrik_oran, acik_oran (yumruktaki en
// uzun parmak orani ile acik avuctaki en kisa parmak oraninin arasi: %35,
// %70). Ayirt edilemeyen olcum (dar aralik, cimdik yok) basarisizdir; ayar
// degismez. Uygulamadan once ayarDuzelt araliklara ve sira kurallarina ceker.
export const KALIBRASYON_ADIMLARI = Object.freeze([
  { ad: "acik", yonerge: "Elinizi açın: parmaklar ayrık, avuç kameraya dönük", ms: 1500 },
  { ad: "cimdik", yonerge: "Başparmakla işaret parmağını 3 kez birleştirip ayırın", ms: 8000 },
  { ad: "yumruk", yonerge: "Yumruk yapın", ms: 1500 },
]);
const yuzdelik = (l, p) => { const s = [...l].sort((a, b) => a - b); return s[Math.min(s.length - 1, Math.max(0, Math.round(p * (s.length - 1))))]; };
const yuvarla2 = (v) => Math.round(v * 100) / 100;
export class Kalibrasyon {
  constructor() {
    this.adim = 0; this.bas = null; this.bitti = false; this.sonuc = null;
    this.veri = { acik: [], acikCimdik: [], cimdik: [], yumruk: [] };
    this.dongu = 0; this.kapali = false; this.son = null;
  }
  durum() {
    const ad = KALIBRASYON_ADIMLARI[Math.min(this.adim, KALIBRASYON_ADIMLARI.length - 1)];
    const gecen = this.bas === null || this.son === null ? 0 : this.son - this.bas;
    return { adim: this.adim, ad: ad.ad, yonerge: ad.yonerge, ilerleme: this.bitti ? 1 : kirp(gecen / ad.ms, 0, 1), dongu: this.dongu,
      bitti: this.bitti, sonuc: this.sonuc };
  }
  // ilerle: t (ms), f: birincil elin ozellikleri (elOzellikleri) ya da null.
  ilerle(t, f) {
    if (this.bitti) return this.durum();
    this.son = t;
    const ad = KALIBRASYON_ADIMLARI[this.adim].ad;
    if (f) {
      if (this.bas === null) this.bas = t;
      const parmaklar = [f.parmak.isaret, f.parmak.orta, f.parmak.yuzuk, f.parmak.serce];
      if (ad === "acik") { this.veri.acik.push(Math.min(...parmaklar)); this.veri.acikCimdik.push(f.cimdikSol); }
      else if (ad === "yumruk") this.veri.yumruk.push(Math.max(...parmaklar));
      else {
        this.veri.cimdik.push(f.cimdikSol);
        // Dongu sayimi: acik avuc oranina gore gecikmeli esik (%45 kapali, %75 acik).
        const acikC = this.veri.acikCimdik.length ? yuzdelik(this.veri.acikCimdik, 0.5) : 1;
        if (!this.kapali && f.cimdikSol < 0.45 * acikC) this.kapali = true;
        else if (this.kapali && f.cimdikSol > 0.75 * acikC) { this.kapali = false; this.dongu++; }
      }
    }
    const gecen = this.bas === null ? 0 : t - this.bas;
    const n = ad === "acik" ? this.veri.acik.length : ad === "yumruk" ? this.veri.yumruk.length : this.veri.cimdik.length;
    const tamam = ad === "cimdik" ? (this.dongu >= 3 && gecen >= 1500) || gecen >= KALIBRASYON_ADIMLARI[this.adim].ms
      : gecen >= KALIBRASYON_ADIMLARI[this.adim].ms && n >= 10;
    if (tamam) {
      this.adim++; this.bas = null;
      if (this.adim >= KALIBRASYON_ADIMLARI.length) { this.bitti = true; this.sonuc = this._hesapla(); }
    }
    return this.durum();
  }
  _hesapla() {
    const v = this.veri;
    if (v.acik.length < 10 || v.cimdik.length < 10 || v.yumruk.length < 10) return { tamam: false, neden: "yeterli kare yok (el görünmedi)" };
    const acikC = yuzdelik(v.acikCimdik, 0.5), kapaliC = yuzdelik(v.cimdik, 0.05);
    const acikP = yuzdelik(v.acik, 0.1), kivrikP = yuzdelik(v.yumruk, 0.9);
    const olcum = { acik_cimdik: yuvarla2(acikC), kapali_cimdik: yuvarla2(kapaliC), acik_parmak: yuvarla2(acikP), kivrik_parmak: yuvarla2(kivrikP), dongu: this.dongu };
    const aC = acikC - kapaliC, aP = acikP - kivrikP;
    if (this.dongu < 1 || aC < 0.25) return { tamam: false, neden: "çimdik ayırt edilemedi", olcum };
    if (aP < 0.2) return { tamam: false, neden: "açık avuç ile yumruk ayırt edilemedi", olcum };
    return {
      tamam: true, olcum,
      ayar: { kapanma: yuvarla2(kapaliC + 0.35 * aC), acilma: yuvarla2(kapaliC + 0.55 * aC), yaklasma: yuvarla2(kapaliC + 0.8 * aC),
        kivrik_oran: yuvarla2(kivrikP + 0.35 * aP), acik_oran: yuvarla2(kivrikP + 0.7 * aP) },
    };
  }
}

// ---------------------------------------------------------------- hat
// IslemHatti: sayfanin ve sinamalarin ayni bilesimi kullanmasi icin
// ElIzleyici + IkiEl + Denetleyici. eller: o karede gorulen butun eller
// (MediaPipe sirasiyla); imleci yalniz birincil el surer. IkiEl,
// Denetleyici'den ONCE calisir (birincil eli kilitleyebilir) ve onun bir
// onceki karedeki durumunu okur.
export class IslemHatti {
  constructor(ayar, ekran) {
    this.izleyici = new ElIzleyici(); this.denetleyici = new Denetleyici(ayar, ekran);
    this.ikiEl = new IkiEl(this.denetleyici.ayar); // ayni nesne: ayarla yerinde gunceller
  }
  ayarla(ayar) { this.denetleyici.ayarla(ayar); }
  imlecBildir(n) { this.denetleyici.imlecBildir(n); }
  adim(t, eller) {
    const a = this.denetleyici.ayar;
    const iz = this.izleyici.guncelle(t, eller, a.kayip_ms, a.el_tercihi);
    const ik = this.ikiEl.adim(t, iz, this.denetleyici);
    const cikti = this.denetleyici.adim(t, iz.birincil, ik.kilit);
    if (ik.eylemler.length) cikti.eylemler.push(...ik.eylemler);
    cikti.gosterge.ikiEl = ik.gosterge;
    cikti.eller = iz.eller.length; cikti.birincil = iz.birincilKimlik; cikti.elenen = iz.elenen;
    return { cikti, izleme: iz };
  }
}

// ---------------------------------------------------------------- olcum
// Olcer: son n degerin ortalamasi, p95 ve en buyugu.
export class Olcer {
  constructor(n = 300) { this.n = n; this.d = []; }
  ekle(v) { if (Number.isFinite(v)) { this.d.push(v); if (this.d.length > this.n) this.d.shift(); } }
  ozet() {
    if (!this.d.length) return { ort: 0, p95: 0, en: 0, n: 0 };
    const s = [...this.d].sort((a, b) => a - b);
    const ort = s.reduce((a, b) => a + b, 0) / s.length;
    return { ort: +ort.toFixed(2), p95: +s[Math.min(s.length - 1, Math.floor(s.length * 0.95))].toFixed(2), en: +s[s.length - 1].toFixed(2), n: s.length };
  }
}

// eylemOzeti: Go'daki el.EylemOzeti ile ayni kural. Kisayol "kisayol:<ad>"
// (uygulama_degistir "kisayol:uygulama_degistir:<yon>"); ust uste ayni
// surekli kisayol (yakinlastir, uzaklastir, pencere_tasi) teke iner.
const SUREKLI_KISAYOL = new Set(["yakinlastir", "uzaklastir", "pencere_tasi"]);
export function eylemOzeti(l) {
  const o = [];
  for (const e of l) {
    let s;
    if (e.t === "bas" || e.t === "birak") s = e.t + ":" + e.d;
    else if (e.t === "tekerlek") {
      if (!e.dy) continue;
      s = e.dy < 0 ? "tekerlek-" : "tekerlek+";
      if (o.length && o[o.length - 1] === s) continue;
    } else if (e.t === "kisayol") {
      s = "kisayol:" + e.ad + (e.yon ? ":" + e.yon : "");
      if (SUREKLI_KISAYOL.has(e.ad) && o.length && o[o.length - 1] === s) continue;
    } else if (e.t === "firlat") s = "firlat:" + e.hedef + ":" + e.hareket; // Asama 13.8 (halka | savurma)
    else s = e.t;
    o.push(s);
  }
  return o;
}
