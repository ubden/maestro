// bindirme.mjs — tam ekran el bindirmesinin (hologram) SAF islevleri: kamera
// karesinin ekrana eslenmesi (iskelet ve mutlak imlec icin tek kaynak),
// imlecin bindirme koordinatina cevrilmesi, buyuk
// halka menunun geometrisi, rozet yerlesimi, cift el ipucu ve hareket karti.
// DOM yok; sayfa (el-bindirme.mjs) ve Node sinamalari (bindirme.test.mjs)
// ayni modulu kullanir.
//
// Esleme kurali (kadraj → ekran): kamera goruntusu AYNALI olarak bindirmenin
// (monitorun) tamamina yayilir. Kadraj orani ile ekran orani birbirinden en
// cok %20 farkliysa (16:9 kamera → 16:9 / 16:10 / 3:2 ekran) eksenler ayri
// olceklenir ("esnet"): kadrajin dort kenari ekranin dort kenarina tam oturur;
// el kadrajdan cikarken iskelet de tam o anda ekrandan cikar ve goreli kipin
// kenar kavramasi (kenar_bandi, kadrajin kenar payi) ekranin kenar bandina
// denk gelir. Bedeli en cok %20 dikey/yatay uzama (16:10'da %11, 3:2'de
// %18,5; iskelet cizimi icin goze batmaz). Fark daha buyukse (4:3 kamera →
// 16:9 ekran) uzama rahatsiz eder: tek olcek, kisa kenar tam dolar, uzun
// kenarin tasan kismi kirpilir ("kapla"); iskelet ekrandan, el kadrajdan
// cikmadan biraz ONCE cikar (hicbir zaman ekranda kalip kaybolmaz). "Sigdir"
// (kenarlarda bos bant) bilerek secilmedi: el kadrajdan cikarken iskelet
// ekranin ortasinda kaybolurdu.

export const ESNETME_SINIRI = 1.2;

// eslemeKurali: kamera (piksel) ve ekran (CSS pikseli) boyutlarindan esleme.
// Donus: { tur: "esnet" | "kapla", sx, sy, ox, oy, fark } — ekran x = ox +
// (1 - u) * sx, y = oy + v * sy (u, v: kamera noktasi, normal, AYNASIZ).
export function eslemeKurali(kamW, kamH, ekW, ekH) {
  const kw = kamW > 0 ? kamW : 640, kh = kamH > 0 ? kamH : 360, w = ekW > 0 ? ekW : 1, h = ekH > 0 ? ekH : 1;
  const r = (w / h) / (kw / kh), fark = Math.max(r, 1 / r);
  if (fark <= ESNETME_SINIRI + 1e-9) return { tur: "esnet", sx: w, sy: h, ox: 0, oy: 0, fark };
  const s = Math.max(w / kw, h / kh), sx = kw * s, sy = kh * s;
  return { tur: "kapla", sx, sy, ox: (w - sx) / 2, oy: (h - sy) / 2, fark };
}

// kameradanEkrana: MediaPipe noktasi ({x, y}: normal, aynasiz) → bindirme
// CSS pikseli (aynali: el saga gidince iskelet saga gider).
export function kameradanEkrana(p, e) { return { x: e.ox + (1 - p.x) * e.sx, y: e.oy + p.y * e.sy }; }

// aynaliKameradanEkrana: aynali normal kamera noktasi ({u, v}; sayfanin
// gostergeleri boyledir: capa, halka merkezi) → bindirme CSS pikseli.
export function aynaliKameradanEkrana(n, e) { return { x: e.ox + n.u * e.sx, y: e.oy + n.v * e.sy }; }

// ekrandanAynaliKameraya: aynaliKameradanEkrana'nin tersi (bindirme pikseli
// → aynali normal kamera noktasi {u, v}; sentetik senaryolar ve onizleme).
export function ekrandanAynaliKameraya(p, e) { return { u: (p.x - e.ox) / (e.sx || 1), v: (p.y - e.oy) / (e.sy || 1) }; }

// Imlec kipi ve mutlak esleme: bindirmede
// varsayilan MUTLAK: imlec elin hologramdaki yerine (imlec capasi: 0.7.18'den
// beri basparmak ucu ile isaret ucunun ortasi, avucun kati cercevesinden;
// "avuc"ta isaret koku + avuc ortasi; ikisi de cimdikte oynamaz) gider. El kadrajdan tasmadan
// kenarlara ulasilsin diye kadrajin her kenarindan bindirme_kenar_payi
// kadari kullanilmaz, ic bolge eslemenin (esnet/kapla) tamamina yayilir. Bu
// olcek iskelet cizimine de AYNEN uygulanir: imlec ile iskeletin capasi ust
// uste kalir (tek kaynak: hologramEslemesi; Denetleyici imleci, el-bindirme
// iskeleti bununla esler). Goreli kipte pay 0 (eski kural: kadraj kenari =
// ekran kenari, kenar kavramasi ekranin kenar bandina denk gelir). Pencere
// gorunumunde imlec_kipi gecerlidir (varsayilan goreli; mutlakta eski kenar
// paylari ve kazanc), bindirmede bindirme_imlec_kipi (varsayilan mutlak):
// eski surumlerin kaydettigi dosyalarda imlec_kipi "goreli" yazilidir, ayri
// ad bindirmeye kendi varsayilanini getirir.
export const BINDIRME_EN_COK_PAY = 0.3;

// imlecKipi: gecerli imlec kipi ("mutlak" | "goreli"; tanimsiz: mutlak,
// Denetleyici'nin eski kurali).
export function imlecKipi(a) {
  const k = a && a.el_gorunum === "bindirme" ? a.bindirme_imlec_kipi : a && a.imlec_kipi;
  return k === "goreli" ? "goreli" : "mutlak";
}

// bindirmeMutlak: bindirmede mutlak kip (imlec = elin hologramdaki yeri).
export function bindirmeMutlak(a) { return !!a && a.el_gorunum === "bindirme" && imlecKipi(a) === "mutlak"; }

// eslemePayi: hologram eslemesinin yan (ve alt) kenar payi (bindirmede
// mutlak kipte bindirme_kenar_payi, [0, BINDIRME_EN_COK_PAY]; oteki
// durumlarda 0).
const payKirp = (v) => { const p = Number(v); return Number.isFinite(p) ? Math.min(Math.max(p, 0), BINDIRME_EN_COK_PAY) : 0; };
export function eslemePayi(a) {
  if (!bindirmeMutlak(a)) return 0;
  return payKirp(a.bindirme_kenar_payi);
}

// eslemePaylari (0.7.18): { yan, ust, alt }. Imlec parmak ucu capasindaysa
// (imlec_capasi "parmak", varsayilan) ust pay bindirme_ust_payi'dir (ekranin
// ust kenarina uzanan elin parmaklari kadraj icinde kalsin: capanin ustunde
// ~0,15-0,18 kadraj yuksekligi parmak var), alt bindirme_kenar_payi, yan
// bindirme_kenar_payi + PARMAK_YAN_EK (capa basparmak tarafinda: yan kenarda
// avucun serce tarafi ~0,055 kadraj tasiyordu). Varsayilanlarla (0,15 / 0,2 /
// 0,1) yatay ve dikey olcek esittir: iskelet uzamaz. "avuc"ta dort kenar
// ayni (eski kural).
export const PARMAK_YAN_EK = 0.05;
export function eslemePaylari(a) {
  const p = eslemePayi(a);
  if (!bindirmeMutlak(a) || a.imlec_capasi === "avuc") return { yan: p, ust: p, alt: p };
  return { yan: payKirp(p + PARMAK_YAN_EK), ust: payKirp(a.bindirme_ust_payi), alt: p };
}

// payliEsleme: eslemeKurali + kenar paylari: aynali u = yan → eslemenin sol
// kenari (ox), u = 1 - yan → sag kenari (ox + sx); v = ust → ust kenari (oy),
// v = 1 - alt → alt kenari. pay sayi ise dort kenar ayni (olcek 1/(1-2p),
// merkez yerinde, oran korunur). Ust ve alt farkliysa dikey olcek
// 1/(1-ust-alt) (iskelet dikeyde o kadar uzar; imlec ve iskelet yine ust uste).
export function payliEsleme(kamW, kamH, ekW, ekH, pay = 0) {
  const e = eslemeKurali(kamW, kamH, ekW, ekH);
  const p = pay && typeof pay === "object" ? { yan: payKirp(pay.yan), ust: payKirp(pay.ust), alt: payKirp(pay.alt) } : { yan: payKirp(pay), ust: payKirp(pay), alt: payKirp(pay) };
  if (!(p.yan > 0 || p.ust > 0 || p.alt > 0)) return { ...e, pay: 0 };
  const sx = e.sx / (1 - 2 * p.yan), sy = e.sy / (1 - p.ust - p.alt);
  const s = { ...e, sx, sy, ox: e.ox - p.yan * sx, oy: e.oy - p.ust * sy, pay: p.yan };
  if (p.ust !== p.yan || p.alt !== p.yan) { s.payUst = p.ust; s.payAlt = p.alt; }
  return s;
}

// hologramEslemesi: TEK KAYNAK. Kamera karesi (kamW x kamH) → ekW x ekH
// (iskelet: bindirmenin CSS pikseli; imlec: monitorun fiziksel pikseli —
// esleme dogrusal oldugundan ikisi DPR carpaniyla ayni yere duser).
export function hologramEslemesi(a, kamW, kamH, ekW, ekH) { return payliEsleme(kamW, kamH, ekW, ekH, eslemePaylari(a)); }

// ekranaDusenBolge: eslemenin ekrana dusen kamera bolgesi (aynali normal,
// [0,1]'e kirpilmis): onizlemedeki "ekrana eslenen ic dikdortgen".
export function ekranaDusenBolge(e, ekW, ekH) {
  const a = ekrandanAynaliKameraya({ x: 0, y: 0 }, e), b = ekrandanAynaliKameraya({ x: ekW, y: ekH }, e);
  const k = (v) => Math.min(Math.max(v, 0), 1);
  return { u0: k(a.u), v0: k(a.v), u1: k(b.u), v1: k(b.v) };
}

// ekrandakiImlec: Go'nun bildirdigi imlec (sanal ekran, fiziksel piksel) →
// bindirme CSS pikseli. monitor: bindirmenin kapladigi monitor (fiziksel
// piksel, sol ust kose); dpr: sayfanin devicePixelRatio'su. Bindirme penceresi
// monitorun tamamini kapladigi icin pencere istemci alani = monitor.
export function ekrandakiImlec(n, monitor, dpr) {
  const d = dpr > 0 ? dpr : 1;
  return { x: (n.x - monitor.sol) / d, y: (n.y - monitor.ust) / d };
}

// HALKA_ORANI: buyuk halkanin capi / ekran yuksekligi (%35-45
// arasi). halkaCapi en az 260 CSS pikseli (kucuk ekranlarda okunur kalsin).
export const HALKA_ORANI = 0.4;
export function halkaCapi(ekW, ekH, oran = HALKA_ORANI) {
  return Math.max(260, Math.min(ekH * oran, ekW * 0.9, ekH * 0.9));
}

// halkaYeri: halkanin merkezi; halka butunuyle ekranda kalsin diye merkez
// kenarlardan (yaricap + pay) iceri cekilir.
export function halkaYeri(merkez, cap, ekW, ekH, pay = 12) {
  const r = cap / 2 + pay;
  const kirpE = (v, a, b) => (a > b ? (a + b) / 2 : Math.min(Math.max(v, a), b));
  return { x: kirpE(merkez.x, r, ekW - r), y: kirpE(merkez.y, r, ekH - r) };
}

// dilimAcilari: n dilimin acilari (radyan, ekran: 0 = yukari, saat yonunde;
// canvas acisi = derece - 90). el-mantik halkaSektoru ile ayni bolumleme.
export function dilimAcilari(n) {
  const d = 360 / n, l = [];
  for (let i = 0; i < n; i++) {
    const rad = (x) => (x - 90) * Math.PI / 180;
    l.push({ a0: rad(i * d - d / 2), a1: rad(i * d + d / 2), orta: rad(i * d) });
  }
  return l;
}

// kenarlar: elin sinir kutusu (normal, AYNASIZ) kadrajin kenar bandina
// girdiyse hangi EKRAN kenarlari (aynali: kutunun aynasiz solu ekranin sagi).
export function kenarlar(kutu, bant) {
  if (!kutu || !(bant > 0)) return { sol: false, sag: false, ust: false, alt: false };
  return { sag: kutu.sol < bant, sol: 1 - kutu.sag < bant, ust: kutu.ust < bant, alt: 1 - kutu.alt < bant };
}

// rozetYeri: rozetin (surukleme sonrasi ya da kayitli) yeri ekranda tamamen
// gorunur kalacak bicimde kirpilir. Yer yoksa calisma alaninin (gorev
// cubugunun ustu; alt: calisma alaninin alt siniri) sag alti: eski el
// kutusunun yeri. Sag ust BILEREK secilmedi: tam ekran pencerelerin kapat/
// buyut dugmeleri oradadir ve rozet imlec ustundeyken tiklamayi kendisi alir.
export const ROZET_PAY = 12;
export function rozetYeri(yer, w, h, ekW, ekH, alt = ekH) {
  const a = Number.isFinite(alt) && alt > h && alt <= ekH ? alt : ekH;
  if (!yer || !Number.isFinite(yer.x) || !Number.isFinite(yer.y)) return { x: Math.max(ROZET_PAY, ekW - w - ROZET_PAY), y: Math.max(0, a - h - ROZET_PAY) };
  return { x: Math.min(Math.max(yer.x, 0), Math.max(0, ekW - w)), y: Math.min(Math.max(yer.y, 0), Math.max(0, ekH - h)) };
}

// panelYeri: ayar paneli rozetin altina (yer yoksa ustune), saga hizali.
export function panelYeri(rozet, rw, rh, pw, ph, ekW, ekH, pay = 8) {
  let x = rozet.x + rw - pw, y = rozet.y + rh + pay;
  if (y + ph > ekH - pay) y = Math.max(pay, rozet.y - ph - pay);
  x = Math.min(Math.max(x, pay), Math.max(pay, ekW - pw - pay));
  return { x, y };
}

// CiftElIpucu: cift el hareketleri kapaliyken iki onayli el (ayni anda)
// GORUNUR_MS gorulunce BIR KEZ ipucu ("Çift el kapalı: halka menü → El
// ayarları"). Hareketlerden biri aciksa hic gosterilmez.
export const CIFT_EL_GORUNUR_MS = 600;
export class CiftElIpucu {
  constructor() { this.gosterildi = false; this.bas = null; }
  adim(t, onayliEl, ikiElAcik) {
    if (this.gosterildi || ikiElAcik || onayliEl < 2) { this.bas = null; return false; }
    if (this.bas === null) this.bas = t;
    if (t - this.bas < CIFT_EL_GORUNUR_MS) return false;
    this.gosterildi = true;
    return true;
  }
}
export const CIFT_EL_IPUCU = "Çift el hareketleri kapalı: halka menü (başparmak+yüzük tut) → ⚙ El ayarları";

// hareketKarti: hangi el sekli ne yapar (ilk acilista ve ⚙ → Hareketler'de
// KART_MS gosterilir; 13.8'den beri halkanin ↖ dilimi "Cihazlar"). Kapali
// hareketler gosterilmez.
export const KART_MS = 8000;
export function hareketKarti(a) {
  const l = [
    { simge: "🖐", baslik: "Açık avuç 0,4 sn", aciklama: "başlat (ETKİN)" },
    { simge: "✊", baslik: "Yumruk", aciklama: "duraklat · eli taşı" },
    { simge: "🤏", baslik: "Başparmak + işaret", aciklama: "tık · tut: sürükle · iki kez: çift tık" },
    { simge: "🖖", baslik: a && a.sag_tik === "yuzuk" ? "Başparmak + yüzük" : a && a.sag_tik === "uzun" ? "Çimdiği uzun tut" : "Başparmak + orta", aciklama: "sağ tık" },
    { simge: "✌", baslik: "İki parmak", aciklama: "kaydır (el yukarı/aşağı)" },
  ];
  if (!a || a.hareket_halka === "acik") l.push({ simge: "◎", baslik: a && a.halka_tetik === "uclu" ? "Üç parmak birleşik, tut" : "Başparmak + yüzük, tut", aciklama: "halka menü · yöne kaydır, bırak" });
  if (!a || a.mik_isareti === "acik") {
    l.push({ simge: "👎", baslik: "Başparmak aşağı, tut", aciklama: "mikrofonu kapat" }, { simge: "👍", baslik: "Başparmak yukarı, tut", aciklama: "mikrofonu aç" });
  }
  if (a && a.hareket_yakinlastir === "acik") l.push({ simge: "🔍", baslik: "İki el çimdik", aciklama: "aç/yaklaştır: yakınlaştır" });
  if (a && a.hareket_pencere === "acik") l.push({ simge: "⤢", baslik: "İki açık avuç", aciklama: "hızla aç: pencereyi büyüt" });
  if (a && a.hareket_tasi === "acik") l.push({ simge: "✊✊", baslik: "İki yumruk", aciklama: "pencereyi tut ve taşı" });
  if (a && a.hareket_firlat === "acik") l.push({ simge: "⇢", baslik: "Avucu savur", aciklama: "uygulama değiştir" });
  if (a && a.hareket_sallama === "acik") l.push({ simge: "👋", baslik: "El salla", aciklama: "masaüstünü göster" });
  // Tut ve firlat yalniz mutlak imlec kipinde (0.7.18; el-mantik tutFirlatEtkin).
  if (a && a.hareket_tut_firlat === "acik" && imlecKipi(a) === "mutlak") l.push({ simge: "✊⇢", baslik: "Yumruğu tut, hızla savur", aciklama: "o yöndeki cihaza gönder · iptal: aç, yeniden yumruk" });
  return l;
}

// RENKLER: bindirme renkleri (RGB). ana: birincil el, ikinci: oteki el.
// Kehribar: surukleme (basili dugme); her renkte ayni.
export const RENKLER = Object.freeze({
  camgobegi: { ana: [0, 212, 255], ikinci: [124, 58, 237] },   // Ubden marka: Cyan + Violet (varsayılan)
  yesil: { ana: [16, 185, 129], ikinci: [150, 210, 255] },     // Emerald
  mor: { ana: [190, 140, 255], ikinci: [255, 140, 210] },
  beyaz: { ana: [235, 242, 255], ikinci: [170, 190, 215] },
});
export const KEHRIBAR = [245, 158, 11];                       // Amber (sürükleme)
export const HATA = [217, 119, 122];                           // panelin hata rengi (kapat, mikrofon kapalı)

// durumParlakligi: ETKIN parlak (1), BEKLEME soluk (0,45), DURAKLADI (0,6);
// ayardaki parlaklikla carpilir.
export function durumParlakligi(durum, parlaklik) {
  const p = Number.isFinite(parlaklik) ? Math.min(Math.max(parlaklik, 0.05), 1) : 0.85;
  return p * ({ ETKIN: 1, DURAKLADI: 0.6 }[durum] ?? 0.45);
}

// renk: [r,g,b] + alfa → CSS rgba.
export const rgba = (c, a) => `rgba(${c[0]},${c[1]},${c[2]},${Math.min(Math.max(a, 0), 1).toFixed(3)})`;

// bolgeGenislet: tiklanabilir bolge (CSS pikseli) her yonde pay kadar
// genisletilir (rozet suruklenirken imlec bolgeden kacmasin).
export function bolgeGenislet(b, pay, ekW, ekH) {
  const x = Math.max(0, b.x - pay), y = Math.max(0, b.y - pay);
  return { x, y, w: Math.min(ekW, b.x + b.w + pay) - x, h: Math.min(ekH, b.y + b.h + pay) - y };
}
