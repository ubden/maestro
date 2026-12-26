// el-sayfa.mjs — masa penceresindeki el kontrolu sayfasi: kamera (ya da
// ?kaynak=sentetik), MediaPipe Hand Landmarker (VIDEO kipi, GPU temsilcisi,
// olmazsa CPU; her kamera karesi requestVideoFrameCallback ile bir kez),
// cizim, gostergeler, ayar paneli ve Go ile ileti. Karar mantigi
// el-mantik.mjs'dedir. Goruntu, kare ya da el noktasi Go'ya YOLLANMAZ:
// yalniz durum, imlec hedefi, eylemler ve sureler.

import {
  IslemHatti, Olcer, BAGLANTILAR, DURUM, ayarDuzelt, eylemOzeti, kirp, kavramaBirakma, etkinElSayisi, elOzellikleri,
  Kalibrasyon, KISAYOLLAR, halkaOgeleri, ikiElGerekli, N, cihazlarAyarla, cihazHedefiGosteriliyor, cihazAdlari, TUT_FIRLAT_YONLER,
  tutFirlatEtkin, TUT_FIRLAT_GORELI_NEDEN,
} from "./el-mantik.mjs";
import { Bindirme } from "./el-bindirme.mjs";
import { CiftElIpucu, CIFT_EL_IPUCU, imlecKipi, bindirmeMutlak, hologramEslemesi, ekranaDusenBolge } from "./bindirme.mjs";
import {
  parlaklik, ortalamaParlaklik, kameraAdayi, kameraKarari, sonrakiKamera, kisaAd, OLCUM_KARE, EN_COK_DENEME,
  elOlcusu, UzaklikIpucu, UZAKLIK_METNI,
} from "./kamera.mjs";

const q = new URLSearchParams(location.search);
const KAYNAK = q.get("kaynak") === "sentetik" ? "sentetik" : "kamera";
const wv = window.chrome && window.chrome.webview;
const yolla = (t, veri) => { if (wv) wv.postMessage({ t, veri }); };
const $ = (id) => document.getElementById(id);
const GORUNEN = { BEKLEME: "BEKLEME", ETKIN: "ETKİN", DURAKLADI: "DURAKLADI" };
// Tarayici deposu (yalniz kullanici kolayligi: rozetin yeri, kart gosterildi
// mi). Erisilemezse (profil yok) sessizce yok sayilir.
const saklaOku = (k) => { try { return localStorage.getItem(k); } catch (_) { return null; } };
const saklaYaz = (k, v) => { try { localStorage.setItem(k, v); } catch (_) { /* yok say */ } };

// Bindirme: tam ekran hologram. gorunum: "bindirme" | "pencere".
let bd = null, gorunum = "pencere", sonImlec = null, kamBoyut = { genislik: 640, yukseklik: 360 }, onizlemeAcik = false, gosteri = null;
const ciftIpucu = new CiftElIpucu();
// Kamera secimi: kameralar enumerateDevices'tan; secim ad ile
// (kamera_adi) kalici, bossa otomatik (karanlik kamera atlanir). Uzaklik
// ipucu: el cok yakin / cok uzak.
let kameralar = [], kameraDegisiyor = false;
const uzaklik = new UzaklikIpucu();

let ayar = null, tanimlar = [], ekran = null, kip = "alistirma", hat = null, kisayollar = {}, kaynakEtiketi = "";
let landmarker = null, durdu = false, kareNo = 0, sonTs = 0, sonSunulan = null, kameraIzi = null, izIlk = null;
let hariciFareBitis = 0, kontrolAcik = true, sonDurum = DURUM.BEKLEME, sonDurumZaman = performance.now();
let ipucuMetni = "Açık avuç 0,4 sn: başlat · yumruk: duraklat · gerçek fare: 2 sn durur";
const gonderilen = new Map();
const olc = { yakalama: new Olcer(), model: new Olcer(), toplam: new Olcer(), gidis_donus: new Olcer(), go_isleme: new Olcer() };
const sayac = { kare: 0, kamera: 0, atlanan: 0, eylem: 0, elKare: 0, baslangic: performance.now(), pencere: [], kameraPencere: [] };
const durumSure = { BEKLEME: 0, ETKIN: 0, DURAKLADI: 0 };
const uretilen = [];

function webglBilgisi(gl) {
  if (!gl) return { webgl: false, cizici: "", uretici: "" };
  const ek = gl.getExtension("WEBGL_debug_renderer_info");
  return { webgl: true, cizici: ek ? gl.getParameter(ek.UNMASKED_RENDERER_WEBGL) : gl.getParameter(gl.RENDERER),
    uretici: ek ? gl.getParameter(ek.UNMASKED_VENDOR_WEBGL) : gl.getParameter(gl.VENDOR) };
}

// ------------------------------------------------------------ Go iletileri
if (wv) {
  wv.addEventListener("message", (e) => {
    const m = e.data || {};
    switch (m.t) {
      case "baslat": baslat(m.veri).catch(hata => hataBildir("baslat", hata)); break;
      case "ack": {
        const t = gonderilen.get(m.veri.n);
        if (t !== undefined) { olc.gidis_donus.ekle(performance.now() - t); olc.go_isleme.ekle(m.veri.go_us / 1000); gonderilen.delete(m.veri.n); }
        // Go'nun okudugu gercek imlec: goreli kip ETKIN'e giriste ve donuslerde buradan baslar.
        if (hat && m.veri.imlec) hat.imlecBildir(m.veri.imlec);
        if (m.veri.imlec) sonImlec = m.veri.imlec;
        break;
      }
      case "durum": goDurumu(m.veri); break;
      case "sina_dur": durdu = true; $("ipucu").textContent = "SINAMA: sayfa kare yollamayı kesti"; break;
      case "bekle": bekle(m.veri || {}); break;
      case "bilgi": $("panelIleti").textContent = (m.veri && m.veri.metin) || ""; break;
      case "kapaniyor": kapanisHazirla(); break;
      case "kisayol_sonuc": kisayolSonucu(m.veri || {}); break;
      // Asama 13.8: firlatma hedefleri ve gonderim sonucu.
      case "cihazlar": cihazlarGeldi(m.veri || {}); break;
      case "firlat_sonuc": firlatSonucu(m.veri || {}); break;
      // Bindirme: masa penceresinin mikrofonu (el isaretiyle kapatilir/acilir).
      case "mik_durum": if (bd) bd.mikDurumu(m.veri || {}); break;
      // Bindirme: tam ekran Direct3D uygulamasi onde (Go): cizim durur.
      case "bindirme_gizle": if (bd) bd.gizle(!!(m.veri && m.veri.gizli)); break;
      case "kart_goster": if (bd && gorunum === "bindirme") bd.kartGoster(ayar, (m.veri && m.veri.ms) || undefined); break;
      // Gorunum canli degisince Go pencerenin (yeni) monitorunu bildirir:
      // mutlak esleme ve imlec cevirisi o monitore gore.
      case "ekran": ekranGuncelle(m.veri); break;
    }
  });
}

function ekranGuncelle(v) {
  if (!v || !v.monitor || !hat) return;
  ekran = v;
  hat.denetleyici.ekranAyarla({ ...v.monitor, sanal: v.sanal });
  if (bd) bd.ekranAyarla(v);
}

// bekle: Go'nun "dur" sozu (Asama 8.3, kurulu urun; masa penceresinin
// masa_el iletisi): el kontrolu BEKLEME'ye alinir, basili dugme birakilir.
// Yeniden: yumruk ya da eli kadrajdan cekip acik avuc (el-mantik beklet).
let bekleT = null;
function bekle(v) {
  if (!hat) return;
  hat.denetleyici.beklet();
  const ip = $("ipucu");
  ip.textContent = "DUR: el kontrolü beklemede · yeniden: yumruk yapın ya da eli çekin, sonra açık avuç";
  ip.classList.add("uyari");
  clearTimeout(bekleT);
  bekleT = setTimeout(() => { ip.classList.remove("uyari"); ip.textContent = ipucuMetni; }, 6000);
  if (v.neden) yolla("el_beklendi", { neden: String(v.neden).slice(0, 32) });
}

// Asama 13: Go'nun kisayol sonucu (yapildi / alistirma / reddedildi) alt
// satirda kisa sure ve onizlemede simgeyle gosterilir.
let kisayolT = null, sonKisayol = null;
function kisayolSonucu(v) {
  const ip = $("ipucu");
  const ad = v.etiket || KISAYOLLAR[v.ad] || v.ad || "?";
  ip.textContent = v.tamam ? (v.kip === "alistirma" ? "ALIŞTIRMA: " + ad + " (gönderilmedi)" : "✓ " + ad) : "✗ " + ad + " — " + (v.neden || "yapılmadı");
  ip.classList.toggle("uyari", !v.tamam);
  sonKisayol = { metin: (v.tamam ? "✓ " : "✗ ") + ad, iyi: !!v.tamam, bitis: performance.now() + 1200 };
  if (bd && gorunum === "bindirme") bd.flas(v.tamam ? (v.kip === "alistirma" ? "ALIŞTIRMA: " + ad : "✓ " + ad) : "✗ " + ad + " — " + (v.neden || "yapılmadı"), !!v.tamam, v.tamam ? 1300 : 3500);
  clearTimeout(kisayolT);
  kisayolT = setTimeout(() => { ip.classList.remove("uyari"); ip.textContent = ipucuMetni; }, v.tamam ? 2000 : 5000);
}

// Asama 13.8: cihazlar arasi firlatma. Hedefler Go'dan (merkez) gelir; ana
// halka acilinca yeniden istenir (en cok 3 sn'de bir). Cihazlar alt halkasi
// gercek hedefleri gosterirken gelen liste, secim elin altinda kaymasin diye
// halka kapanana dek bekletilir (yer tutucunun yerine hemen konur).
let bekleyenCihazlar = null, sonCihazIstegi = -1e9;
function cihazHalkasiAcik() {
  const h = hat && hat.denetleyici && hat.denetleyici.halka;
  return !!(h && h.menu === "cihazlar");
}
function cihazlarGeldi(v) {
  if (cihazHalkasiAcik() && cihazHedefiGosteriliyor()) { bekleyenCihazlar = v; return; }
  bekleyenCihazlar = null;
  cihazlarAyarla(v.hedefler || [], v.neden || "");
  firlatYonDugmeleri();
}
// Tut ve firlat (13.8): ⚙'deki yon satirlari: "—" + bilinen cihaz adlari
// (klavye yok: dugmeler). Secim hemen dosyaya yazilir (kamera secimi gibi).
const YON_OKU = { sag: "→", sol: "←", yukari: "↑", asagi: "↓" };
function firlatYonDugmeleri() {
  const kapali = !tutFirlatEtkin(ayar); // goreli kip: devre disi (degerleriYaz ile ayni kural)
  for (const yon of TUT_FIRLAT_YONLER) {
    const ad = "firlat_" + yon, kutu = $("a_" + ad);
    if (!kutu) continue;
    kutu.textContent = "";
    const secili = ayar[ad] || "";
    const adlar = cihazAdlari();
    if (secili && !adlar.includes(secili)) adlar.push(secili); // listede olmayan (cevrimdisi) atama da gorunsun
    for (const c of ["", ...adlar]) {
      const d = document.createElement("button");
      d.textContent = c || "—"; d.title = c ? c + " (" + YON_OKU[yon] + ")" : "atanmamış";
      d.dataset.deger = c; d.disabled = kapali;
      d.classList.toggle("secili", secili === c);
      d.addEventListener("click", () => { ayarDegisti(ad, c); yolla("ayar_kaydet", { ayar }); firlatYonDugmeleri(); });
      kutu.append(d);
    }
  }
}
// firlatOlayi: el-mantik'in tut ve firlat olaylari (aday, iptal, gonder,
// yon atanmamis, cihaz listede yok) ekranda.
function firlatOlayi(o) {
  if (!o) return;
  const ok = YON_OKU[o.yon] || "";
  let m = null, iyi = true, sure = 1800;
  if (o.tur === "aday") { m = "📤 " + ok + " " + o.ad + " · " + (o.sure / 1000).toFixed(1).replace(".", ",") + " sn içinde gider · iptal: eli aç, yeniden yumruk"; sure = o.sure + 300; }
  else if (o.tur === "iptal") { m = "✗ 📤 " + o.ad + ": fırlatma iptal"; iyi = false; }
  else if (o.tur === "gonder") { m = "📤 " + o.ad + ": gönderiliyor…"; }
  else if (o.tur === "yok") { m = "📤 " + ok + " yönüne cihaz atanmamış (⚙ Fırlatma yönü)"; iyi = false; sure = 4000; }
  else if (o.tur === "listede_yok") { m = "📤 " + o.ad + " şu an listede yok (çevrimdışı?)"; iyi = false; sure = 4000; }
  if (!m) return;
  if (bd && gorunum === "bindirme") { if (o.tur === "aday") bd.balon(m, sure); else bd.flas(m, iyi, sure); }
  else $("ipucu").textContent = m;
  if (o.tur === "aday") cihazlarIste(); // liste tazelensin (gonderimden once)
}
function cihazlarIste() {
  const t = performance.now();
  if (t - sonCihazIstegi < 3000) return;
  sonCihazIstegi = t;
  yolla("cihazlar_iste", {});
}
let firlatT = null;
function firlatSonucu(v) {
  const ip = $("ipucu");
  const ad = v.hedef_ad || "cihaz";
  const metin = v.tamam ? (v.kip === "alistirma" ? "ALIŞTIRMA: 📤 " + ad + " (gönderilmedi)" : "📤 " + ad + ": " + (v.ozet || "gönderildi"))
    : "✗ 📤 " + ad + " — " + (v.neden || "gönderilmedi");
  ip.textContent = metin;
  ip.classList.toggle("uyari", !v.tamam);
  // Uzun neden (televizyonda izin penceresi talimati) okunacak kadar kalir.
  const hataSure = Math.min(12000, Math.max(6000, 40 * metin.length));
  if (bd && gorunum === "bindirme") bd.flas(metin, !!v.tamam, v.tamam ? 2500 : hataSure);
  clearTimeout(firlatT);
  firlatT = setTimeout(() => { ip.classList.remove("uyari"); ip.textContent = ipucuMetni; }, v.tamam ? 3000 : hataSure);
}

function hataBildir(asama, hata) {
  const ileti = (hata && (hata.name ? hata.name + ": " : "") + (hata.message || String(hata))) || "bilinmeyen";
  $("olcum").textContent = "HATA (" + asama + "): " + ileti;
  yolla("el_hata", { asama, ileti });
}

function goDurumu(v) {
  kontrolAcik = !!v.kontrol;
  if (hat && v.imlec) hat.imlecBildir(v.imlec);
  hariciFareBitis = v.fare_ms > 0 ? performance.now() + v.fare_ms : 0;
  const panelDegisti = $("panel").hidden === !!v.panel;
  $("panel").hidden = !v.panel;
  $("cark").classList.toggle("acik", !!v.panel);
  $("rbCark").classList.toggle("acik", !!v.panel);
  if (bd && gorunum === "bindirme") bd.panelAc(!!v.panel);
  hariciUygula();
  // Panel acilip kapaninca pencere boyutu degisir: serit yeniden bildirilir.
  if (panelDegisti) requestAnimationFrame(() => bolgeBildir(true));
}

// ------------------------------------------------------------ ust dugmeler
// Pencere tiklama geciren katmandir; Go imleci izler ve imlec bu seridin
// ustundeyken pencereyi tiklanabilir yapar. Serit yeri CSS pikselidir; Go
// pencere kosesi + CSS × DPR ile ekran pikseline cevirir. Bindirmede
// tiklanabilir bolgeler rozet ve ayar panelidir (el-bindirme.mjs).
let sonBolge = "";
function bolgeBildir(zorla) {
  if (gorunum === "bindirme") { if (bd) bd.bolgeBildir(zorla); return; }
  const r = $("araclar").getBoundingClientRect();
  const v = { x: r.left, y: r.top, genislik: r.width, yukseklik: r.height, dpr: devicePixelRatio };
  const j = JSON.stringify(v);
  if (!zorla && j === sonBolge) return;
  sonBolge = j;
  yolla("dugme_bolgesi", v);
}
$("cark").addEventListener("click", () => yolla("panel_degistir", {}));
$("kapatUst").addEventListener("click", () => yolla("el_kapat", {}));
$("rbCark").addEventListener("click", () => yolla("panel_degistir", {}));
$("rbKapat").addEventListener("click", () => yolla("el_kapat", {}));
$("rbOnizle").addEventListener("click", () => onizlemeDegistir(!onizlemeAcik));
$("kartDugme").addEventListener("click", () => { if (bd && gorunum === "bindirme") bd.kartGoster(ayar); });

// gorunumUygula: el_gorunum'u sayfaya uygular (bindirme: tam ekran hologram,
// rozet; pencere: eski kutu). Pencerenin boyutunu ve tiklama kipini Go,
// ayar_degisti'de ayni ayardan uygular.
function gorunumUygula() {
  const yeni = ayar && ayar.el_gorunum === "bindirme" ? "bindirme" : "pencere";
  gorunum = yeni;
  if (!bd) return;
  bd.ayarla(ayar);
  bd.etkin(yeni === "bindirme");
  onizlemeDegistir(onizlemeAcik);
  if (yeni === "bindirme") bd.panelAc(!$("panel").hidden);
  sonBolge = "";
  requestAnimationFrame(() => bolgeBildir(true));
}
// onizlemeDegistir (bindirme): kucuk kamera onizlemesi rozetin yaninda.
function onizlemeDegistir(acik) {
  onizlemeAcik = !!acik;
  if (bd) bd.onizlemeAc(onizlemeAcik);
  if (!onizlemeAcik || gorunum !== "bindirme") return;
  $("iskelet").getContext("2d").clearRect(0, 0, 640, 360);
}

// halkaIc (bindirme halka menusu): sayfanin kendi isleri. Ayar degisiklikleri
// kalici olsun diye hemen "Dosyaya kaydet"le ayni yoldan yazilir (Go dogrular).
function halkaIc(ic, ayarAdi) {
  if (ic === "kart") { if (bd && gorunum === "bindirme") bd.kartGoster(ayar); return; }
  if (ic === "kalibrasyon") { kalibrasyonBaslat(); return; }
  if (ic === "kamera") { kameraDegistir(sonrakiKamera(kameralar, ayar.kamera_adi)); return; }
  let ad = null, deger = null;
  if (ic === "ayar" && ayarAdi && ayarAdi in ayar) { ad = ayarAdi; deger = ayar[ad] === "acik" ? "kapali" : "acik"; }
  else if (ic === "imlec_kipi") {
    // Gecerli gorunumun imlec kipi: mutlak ↔ goreli.
    ad = gorunum === "bindirme" ? "bindirme_imlec_kipi" : "imlec_kipi";
    deger = imlecKipi(ayar) === "mutlak" ? "goreli" : "mutlak";
  }
  if (!ad) return;
  ayarDegisti(ad, deger);
  yolla("ayar_kaydet", { ayar });
  const t = tanimlar.find(x => x.ad === ad);
  const metin = (t ? t.etiket : ad) + ": " + ({ acik: "açık", kapali: "kapalı", mutlak: "mutlak (imleç elin üstünde)", goreli: "göreli" }[deger] || deger);
  if (bd && gorunum === "bindirme") bd.flas("⚙ " + metin, true, 1800);
  else { $("ipucu").textContent = "⚙ " + metin; }
}
window.addEventListener("resize", () => bolgeBildir(false));
// DPR degisimi (pencere baska olcekli monitore gecti) ve yerlesim kaymasi icin.
setInterval(() => bolgeBildir(false), 500);

// kisayolMetni, kaydedilen kisayollari okunur yazar ("": hic yok).
const kisayolMetni = (ad) => (kisayollar[ad] || []).join(" ya da ");

function kisayollariYaz() {
  const kapat = kisayollar.kapat || [], panel = kisayollar.panel || [];
  const satir = $("kisayolSatiri");
  satir.classList.toggle("yok", kapat.length === 0);
  if (kapat.length === 0) {
    satir.textContent = "AÇ/KAPA KISAYOLU YOK — durdurmak: gerçek fareyi oynatın ya da ✕" +
      (panel.length ? " · Ayarlar: " + panel[0] : " · Ayarlar: ⚙");
  } else {
    satir.textContent = "Aç/kapa: " + kapat[0] + " · Ayarlar: " + (panel.length ? panel[0] + " ya da ⚙" : "⚙ (kısayol yok)");
  }
  $("panelKisayol").textContent = "Kısayollar — el kontrolü aç/kapa: " + (kisayolMetni("kapat") || "YOK") +
    "\nayar paneli: " + (kisayolMetni("panel") || "yok") + " · ⚙ düğmesi · ✕ kapatır";
}

function hariciUygula() {
  if (!hat) return;
  const fare = performance.now() < hariciFareBitis;
  hat.denetleyici.hariciAyarla({ fare, kapali: !kontrolAcik });
  const u = $("uyari");
  if (!kontrolAcik) {
    u.hidden = false; u.className = "kapali";
    u.textContent = "EL KONTROLÜ KAPALI — açmak için " + ((kisayollar.kapat || [])[0] || "kısayol yok; ✕ ile çıkın");
  } else if (fare) {
    u.hidden = false; u.className = "";
    u.textContent = "GERÇEK FARE — el kontrolü " + ((hariciFareBitis - performance.now()) / 1000).toFixed(1).replace(".", ",") + " sn duraklatıldı";
  } else u.hidden = true;
}

// ------------------------------------------------------------ baslangic
async function baslat(v) {
  ayar = v.ayar; tanimlar = v.tanimlar; ekran = v.ekran; kip = v.kip; kisayollar = v.kisayollar || {};
  hat = new IslemHatti(ayar, { ...ekran.monitor, sanal: ekran.sanal });
  if (v.imlec) hat.imlecBildir(v.imlec);
  $("kip").textContent = kip === "gercek" ? "GERÇEK GİRDİ" : "ALIŞTIRMA";
  $("kip").classList.toggle("gercek", kip === "gercek");
  ipucuMetni = typeof v.ipucu === "string" && v.ipucu ? v.ipucu.slice(0, 160) : ipucuMetni;
  $("ipucu").textContent = ipucuMetni;
  kisayollariYaz();
  paneliKur(v.ayar_dosya);
  esikleriCiz();
  // Bindirme: tam ekran hologram (el_gorunum); Go pencereyi ayni ayara gore
  // monitoru kaplayacak bicimde kurdu.
  bd = new Bindirme({ $, yolla, saklaOku, saklaYaz });
  bd.ekranAyarla(ekran);
  $("rbKip").textContent = kip === "gercek" ? "" : "ALIŞTIRMA";
  gorunumUygula();
  if (v.mik) bd.mikDurumu(v.mik);
  hariciUygula();
  setInterval(istatistikYolla, 2000);
  setInterval(hariciUygula, 100);
  if (KAYNAK === "sentetik") return sentetikBaslat(v.senaryo || "kare");
  return kameraBaslat();
}

// ilkKart: bindirmede ilk acilista (bu profilde) hareket karti bir kez.
function ilkKart() {
  if (!bd || gorunum !== "bindirme" || saklaOku("maestro.el.kart")) return;
  saklaYaz("maestro.el.kart", "1");
  bd.kartGoster(ayar);
}

// ------------------------------------------------------------ kamera secimi
// akisAc: kamera akisi (deviceId verilirse o kamera). Kare hizini kollayan
// istek (loş isikta surucu pozlamayi uzatip kareyi dusurmesin): once
// frameRate.min ile, olmazsa yalniz ideal 30.
async function akisAc(deviceId) {
  const temel = { width: { ideal: 640 }, height: { ideal: 360 }, ...(deviceId ? { deviceId: { exact: deviceId } } : {}) };
  let akis = null, kisit = "yok";
  if (ayar.kamera_en_az_fps > 0) {
    try {
      akis = await navigator.mediaDevices.getUserMedia({ audio: false, video: { ...temel, frameRate: { ideal: 30, min: ayar.kamera_en_az_fps } } });
      kisit = "min " + ayar.kamera_en_az_fps;
    } catch (e) { kisit = "min " + ayar.kamera_en_az_fps + " reddedildi (" + e.name + ")"; }
  }
  if (!akis) akis = await navigator.mediaDevices.getUserMedia({ audio: false, video: { ...temel, frameRate: { ideal: 30 } } });
  return { akis, kisit };
}
async function kameraListesi() {
  try {
    return (await navigator.mediaDevices.enumerateDevices()).filter(d => d.kind === "videoinput" && d.deviceId).map(d => ({ deviceId: d.deviceId, label: d.label || "" }));
  } catch (_) { return []; }
}
// parlaklikOlc: videonun ilk OLCUM_KARE karesinin ortanca parlakligi (32x18
// kucultulmus; goruntu sayfadan cikmaz, saklanmaz).
async function parlaklikOlc(video) {
  const c = document.createElement("canvas"); c.width = 32; c.height = 18;
  const x = c.getContext("2d", { willReadFrequently: true }), l = [];
  for (let i = 0; i < OLCUM_KARE; i++) {
    await new Promise(r => { const z = setTimeout(r, 400); video.requestVideoFrameCallback(() => { clearTimeout(z); r(); }); });
    try { x.drawImage(video, 0, 0, 32, 18); l.push(parlaklik(x.getImageData(0, 0, 32, 18).data)); } catch (_) { /* kare yok */ }
  }
  return ortalamaParlaklik(l);
}
// kameraSec: varsayilan kamerayla acar (izin ve kamera adlari), kayitli
// kamera (kamera_adi) varsa ona gecer; otomatikte karanlik (kapagi kapali)
// kamerayi atlayip sonrakini dener (en cok EN_COK_DENEME). Hepsi karanliksa en
// parlagi, uyariyla.
async function kameraSec(video) {
  let { akis, kisit } = await akisAc(null);
  kameralar = await kameraListesi();
  kameraDugmeleri();
  const { adaylar, kayitliBulundu } = kameraAdayi(kameralar, ayar.kamera_adi);
  const olcumler = [];
  let mevcut = akis.getVideoTracks()[0].getSettings().deviceId || "";
  let hedef = kayitliBulundu ? adaylar[0].deviceId : mevcut;
  const gec = async (id) => {
    akis.getTracks().forEach(t => t.stop());
    ({ akis, kisit } = await akisAc(id));
    mevcut = akis.getVideoTracks()[0].getSettings().deviceId || id;
    video.srcObject = akis; await video.play();
  };
  video.srcObject = akis; await video.play();
  for (let deneme = 0; deneme <= EN_COK_DENEME; deneme++) {
    if (hedef && hedef !== mevcut) await gec(hedef);
    const p = await parlaklikOlc(video);
    olcumler.push({ deviceId: mevcut, label: akis.getVideoTracks()[0].label || "", parlaklik: p });
    const k = kameraKarari(adaylar.length ? adaylar : [{ deviceId: mevcut, label: "" }], olcumler, !kayitliBulundu);
    if (k.dene) { hedef = k.dene; continue; }
    if (k.sec && k.sec !== mevcut) await gec(k.sec);
    return { akis, kisit, uyari: k.uyari || null, atlanan: k.atlanan || [], olcumler, kayitliBulundu, istenen: ayar.kamera_adi || "" };
  }
  return { akis, kisit, uyari: null, atlanan: [], olcumler, kayitliBulundu, istenen: ayar.kamera_adi || "" };
}
// kameraUyarisi: secimin sonucu kullaniciya (balon/ipucu) ve gunluge.
function kameraUyarisi(s) {
  const ad = kisaAd(s.akis.getVideoTracks()[0].label, 40);
  const notlar = [];
  if (s.istenen && !s.kayitliBulundu) notlar.push("Kayıtlı kamera bulunamadı (" + kisaAd(s.istenen, 30) + "); otomatik seçildi: " + ad);
  if (s.atlanan && s.atlanan.length) notlar.push("Karanlık görüntü veren kamera atlandı: " + s.atlanan.map(a => kisaAd(a, 28)).join(", "));
  if (s.uyari === "karanlik") notlar.push("Kamera görüntüsü karanlık (" + ad + "): kapak, örtü ya da ışık?");
  for (const n of notlar) yolla("el_not", { konu: "kamera", ileti: n }); // gunluk
  if (!notlar.length) return;
  const metin = notlar.join(" · ");
  if (bd && gorunum === "bindirme") bd.balon("📷 " + metin, 7000);
  else { $("ipucu").textContent = "📷 " + metin; setTimeout(() => { $("ipucu").textContent = ipucuMetni; }, 7000); }
}
// kameraDegistir: ⚙ listesi ya da halka "Kamera" dilimi. Ayar kalici (ad
// ile); akis yeniden secilir (bos ad: otomatik).
async function kameraDegistir(ad) {
  ayarDegisti("kamera_adi", ad || "");
  yolla("ayar_kaydet", { ayar });
  if (KAYNAK !== "kamera" || kameraDegisiyor) return;
  kameraDegisiyor = true;
  try {
    const video = $("video");
    if (video.srcObject) video.srcObject.getTracks().forEach(t => t.stop());
    const s = await kameraSec(video);
    kameraIzi = s.akis.getVideoTracks()[0];
    kamBoyut = { genislik: video.videoWidth || 640, yukseklik: video.videoHeight || 360 };
    kameraUyarisi(s);
    const m = "📷 Kamera: " + (ad ? kisaAd(kameraIzi.label, 30) : "otomatik (" + kisaAd(kameraIzi.label, 24) + ")");
    if (bd && gorunum === "bindirme") bd.flas(m, true, 1800); else $("panelIleti").textContent = m;
  } catch (e) { hataBildir("kamera_degistir", e); }
  kameraDegisiyor = false;
}
// kameraDugmeleri: ayar panelindeki kamera listesi (Otomatik + adlar).
function kameraDugmeleri() {
  const kutu = $("a_kamera_adi");
  if (!kutu) return;
  kutu.textContent = "";
  for (const k of [{ label: "" }, ...kameralar.filter(k => k.label)]) {
    const d = document.createElement("button");
    d.textContent = k.label ? kisaAd(k.label, 26) : "Otomatik"; d.title = k.label || "Karanlık kamerayı atlayan otomatik seçim";
    d.dataset.deger = k.label;
    d.classList.toggle("secili", (ayar.kamera_adi || "") === k.label);
    d.addEventListener("click", () => kameraDegistir(k.label));
    kutu.append(d);
  }
}

async function kameraBaslat() {
  const video = $("video");
  $("kaynakEtiket").textContent = "kamera";
  const t0 = performance.now();
  const vision = await import("/varlik/vision_bundle.mjs");
  const tModul = performance.now();
  const dosyalar = await vision.FilesetResolver.forVisionTasks("/varlik/wasm");
  const secim = await kameraSec(video);
  const akis = secim.akis, kisit = secim.kisit;
  const iz = akis.getVideoTracks()[0];
  kameraIzi = iz;
  kameraUyarisi(secim);
  const yet = iz.getCapabilities ? iz.getCapabilities() : {};
  let pozlama = "otomatik";
  if (ayar.kamera_pozlama === "elle") {
    if (yet.exposureMode && yet.exposureMode.includes("manual")) {
      try {
        await iz.applyConstraints({ advanced: [{ exposureMode: "manual", exposureTime: ayar.kamera_pozlama_suresi }] });
        pozlama = "elle " + ayar.kamera_pozlama_suresi;
      } catch (e) { pozlama = "elle reddedildi (" + e.name + ")"; }
    } else pozlama = "elle desteklenmiyor";
  } else if (iz.getSettings().exposureMode === "manual" && yet.exposureMode && yet.exposureMode.includes("continuous")) {
    // Kamera surucusu elle pozlamayi oturumlar arasinda saklar (onceki
    // "elle" calismasindan kalmis olabilir): otomatik kipte geri alinir.
    try { await iz.applyConstraints({ advanced: [{ exposureMode: "continuous" }] }); pozlama = "otomatiğe döndürüldü"; }
    catch (e) { pozlama = "otomatiğe döndürülemedi (" + e.name + ")"; }
  }
  const ka = iz.getSettings();
  const yetenek = {
    kare_hizi: yet.frameRate ? [yet.frameRate.min, yet.frameRate.max] : null,
    pozlama_kipleri: yet.exposureMode || null, pozlama_suresi: yet.exposureTime ? [yet.exposureTime.min, yet.exposureTime.max] : null,
    pozlama_telafisi: yet.exposureCompensation ? [yet.exposureCompensation.min, yet.exposureCompensation.max] : null,
    ayar: { kare_hizi: ka.frameRate, pozlama_kipi: ka.exposureMode, pozlama_suresi: ka.exposureTime }, pozlama,
    secim: { otomatik: !secim.kayitliBulundu, uyari: secim.uyari || null, olcum: secim.olcumler.map(m => ({ kamera: m.label, parlaklik: Math.round(m.parlaklik) })),
      kamera_sayisi: kameralar.length },
  };
  await new Promise(r => video.requestVideoFrameCallback(() => r()));
  const secenek = (delegate, canvas) => ({
    // Iki el hareketlerinden biri aciksa iki el izlenir (Asama 13).
    baseOptions: { modelAssetPath: "/varlik/hand_landmarker.task", delegate }, runningMode: "VIDEO", numHands: etkinElSayisi(ayar),
    minHandDetectionConfidence: ayar.guven_esigi, minHandPresenceConfidence: ayar.guven_esigi, minTrackingConfidence: ayar.guven_esigi,
    ...(canvas ? { canvas } : {}),
  });
  let temsilci = "GPU", gpuHata = "", cizici = "";
  const tModel = performance.now();
  const gpuTuval = new OffscreenCanvas(1, 1);
  try {
    landmarker = await vision.HandLandmarker.createFromOptions(dosyalar, secenek("GPU", gpuTuval));
    // Isinma karesi; zaman damgasi kaydedilir (MediaPipe artan damga ister).
    sonTs = Math.round(performance.now());
    landmarker.detectForVideo(video, sonTs);
    cizici = webglBilgisi(gpuTuval.getContext("webgl2")).cizici;
  } catch (e) {
    gpuHata = (e && e.message) || String(e);
    try { if (landmarker) landmarker.close(); } catch (_) { /* yok say */ }
    temsilci = "CPU";
    landmarker = await vision.HandLandmarker.createFromOptions(dosyalar, secenek("CPU"));
  }
  const tHazir = performance.now();
  kamBoyut = { genislik: video.videoWidth || ka.width || 640, yukseklik: video.videoHeight || ka.height || 360 };
  ilkKart();
  kaynakEtiketi = "kamera · " + temsilci;
  $("kaynakEtiket").textContent = kaynakEtiketi;
  yolla("el_hazir", {
    kaynak: "kamera", temsilci, gpu_hata: gpuHata, cizici, el_sayisi: etkinElSayisi(ayar),
    wasm_ms: +(tModul - t0).toFixed(1), model_ms: +(tHazir - tModel).toFixed(1), mediapipe: "@mediapipe/tasks-vision",
    kamera: { etiket: iz.label, genislik: ka.width || video.videoWidth, yukseklik: ka.height || video.videoHeight, kare_hizi: ka.frameRate || 0, kisit, yetenek },
  });
  sayac.baslangic = performance.now();
  video.requestVideoFrameCallback(kareGeldi);
}

// Her sunulan kamera karesi bir kez islenir (rVFC); isleme yavaslarsa
// tarayici aradaki kareleri atlar ve presentedFrames farkindan sayilir.
function kareGeldi(simdi, meta) {
  if (durdu) return;
  const video = $("video");
  video.requestVideoFrameCallback(kareGeldi);
  const tIslem = performance.now();
  sayac.kamera++;
  sayac.kameraPencere.push(tIslem);
  if (sonSunulan !== null && meta.presentedFrames > sonSunulan + 1) sayac.atlanan += meta.presentedFrames - sonSunulan - 1;
  sonSunulan = meta.presentedFrames;
  const tYakalama = meta.captureTime || meta.presentationTime || simdi;
  const ts = Math.max(sonTs + 1, Math.round(tYakalama));
  sonTs = ts;
  let s;
  try { s = landmarker.detectForVideo(video, ts); } catch (e) { hataBildir("detectForVideo", e); return; }
  const tSonuc = performance.now();
  const W = video.videoWidth, H = video.videoHeight;
  const eller = (s.landmarks || []).map((lm, i) => ({
    lm, dunya: s.worldLandmarks && s.worldLandmarks[i], genislik: W, yukseklik: H,
    el: s.handedness && s.handedness[i] && s.handedness[i][0] ? s.handedness[i][0].categoryName : "",
  }));
  isle(tYakalama, eller, { yakalama: tIslem - tYakalama, model: tSonuc - tIslem });
}

// ------------------------------------------------------------ kalibrasyon (8.3a)
// Kalibrasyon surerken el kontrolu calismaz: Go'ya BEKLEME, hedefsiz ve
// eylemsiz kare gider (bekci beslenir, basili dugme birakilir). Bitince
// onerilen esikler araliklara cekilip uygulanir; kalici olmasi icin
// "Dosyaya kaydet". Basarisizsa ayar degismez.
let kalib = null, kalibSonuc = null;
function kalibrasyonBaslat() {
  if (!hat) return;
  hat.denetleyici.beklet();
  kalib = new Kalibrasyon();
  kalibSonuc = null;
  $("panelIleti").textContent = "Kalibrasyon: önizlemedeki yönergeyi izleyin.";
}
function kalibrasyonAdimi(t, eller) {
  const iz = hat.izleyici.guncelle(t, eller, ayar.kayip_ms, ayar.el_tercihi);
  const d = kalib.ilerle(t, iz.birincil ? elOzellikleri(iz.birincil, ayar) : null);
  if (d.bitti) {
    kalib = null;
    const s = d.sonuc;
    if (s.tamam) {
      ayar = ayarDuzelt({ ...ayar, ...s.ayar }, tanimlar, "");
      ayarUygula("");
      const a = ayar;
      kalibSonuc = { metin: "KALİBRASYON TAMAM", bitis: performance.now() + 4000 };
      $("panelIleti").textContent = `Kalibrasyon tamam: kapanma ${a.kapanma}, açılma ${a.acilma}, yaklaşma ${a.yaklasma}, ` +
        `kıvrık ${a.kivrik_oran}, açık ${a.acik_oran}. Kalıcı olması için "Dosyaya kaydet". Yeniden başlatmak: açık avuç.`;
    } else {
      kalibSonuc = { metin: "KALİBRASYON OLMADI", bitis: performance.now() + 4000 };
      $("panelIleti").textContent = "Kalibrasyon olmadı: " + s.neden + " — ayar değişmedi; ışığı ve uzaklığı düzeltip yineleyin.";
    }
  }
  return { cikti: { durum: DURUM.BEKLEME, el: !!iz.birincil, eller: iz.eller.length, birincil: iz.birincilKimlik, hedef: null, eylemler: [], gosterge: { kalibrasyon: d } }, izleme: iz };
}

function isle(t, eller, gecikme) {
  hariciUygula();
  const { cikti, izleme } = kalib ? kalibrasyonAdimi(t, eller) : hat.adim(t, eller);
  const n = ++kareNo;
  const tGonder = performance.now();
  const toplam = KAYNAK === "kamera" ? tGonder - t : tGonder - gecikme.uretim;
  const veri = {
    n, durum: cikti.durum, el: cikti.el, eller: cikti.eller, birincil: cikti.birincil || 0, hedef: cikti.hedef,
    eylemler: cikti.eylemler, poz: cikti.gosterge.poz || "", harici: cikti.gosterge.harici || "", basili: cikti.gosterge.basili || "", kip: imlecKipi(ayar), kavrama: !!cikti.gosterge.kavrama, kenar: !!cikti.gosterge.kenar,
    gecikme: { yakalama_ms: +(gecikme.yakalama || 0).toFixed(2), model_ms: +(gecikme.model || 0).toFixed(2), toplam_ms: +toplam.toFixed(2) },
  };
  yolla("el_kare", veri);
  gonderilen.set(n, tGonder);
  if (gonderilen.size > 120) gonderilen.delete(gonderilen.keys().next().value);
  sayac.kare++;
  sayac.pencere.push(tGonder);
  if (eller.length) sayac.elKare++;
  sayac.eylem += cikti.eylemler.length;
  for (const e of cikti.eylemler) uretilen.push(e);
  if (KAYNAK === "kamera") { olc.yakalama.ekle(gecikme.yakalama); olc.model.ekle(gecikme.model); }
  olc.toplam.ekle(toplam);
  durumSay(cikti.durum);
  gosterge(cikti);
  const g = cikti.gosterge || {};
  if (g.gecis === "HALKA_SECIM" && g.ic) halkaIc(g.ic, g.ayarAdi);
  // Asama 13.8: ana halka acilinca hedefleri tazele; secilen hedefe gonderim
  // suruyor yazisi (sonucu Go'nun firlat_sonuc'u yazar).
  if (g.gecis === "HALKA") cihazlarIste();
  if (g.gecis === "HALKA_SECIM" && g.firlat) {
    const m = "📤 " + (g.hedefAd || "cihaz") + ": gönderiliyor…";
    if (bd && gorunum === "bindirme") bd.flas(m, true, 1500); else $("ipucu").textContent = m;
  }
  if (bekleyenCihazlar && !cihazHalkasiAcik()) cihazlarGeldi(bekleyenCihazlar);
  if (g.firlatOlay) firlatOlayi(g.firlatOlay);
  if (gorunum === "bindirme" && bd) {
    bd.rozetGuncelle(cikti.durum, cikti.eller, kip);
    bd.ciz(izleme, cikti, { imlec: sonImlec, kamera: kamBoyut });
    if (onizlemeAcik) ciz(izleme, cikti);
  } else ciz(izleme, cikti);
  // Uzaklik ipucu: el kameraya cok yakin (kadraji kapliyor ya da
  // kenardan tasiyor) ya da cok uzak. Kalibrasyonda gosterilmez.
  if (!kalib) {
    const olcu = eller.map(elOlcusu).filter(Boolean).sort((a, b) => b.olcuPx - a.olcuPx)[0] || null;
    const u = uzaklik.adim(t, olcu);
    if (u) {
      if (bd && gorunum === "bindirme") bd.balon("↔ " + UZAKLIK_METNI[u], 4500);
      else { $("ipucu").textContent = "↔ " + UZAKLIK_METNI[u]; setTimeout(() => { $("ipucu").textContent = ipucuMetni; }, 4500); }
      yolla("el_not", { konu: "uzaklik", ileti: UZAKLIK_METNI[u] }); // gunluk: kac kez gosterildi
    }
  }
  // Cift el hareketleri kapaliyken iki el gorununce bir kez ipucu.
  if (ciftIpucu.adim(t, izleme.eller.filter(e => e.onayli).length, ikiElGerekli(ayar))) {
    if (bd && gorunum === "bindirme") bd.balon(CIFT_EL_IPUCU, 6000);
    else { $("ipucu").textContent = CIFT_EL_IPUCU; setTimeout(() => { $("ipucu").textContent = ipucuMetni; }, 6000); }
  }
}

function durumSay(d) {
  const simdi = performance.now();
  durumSure[sonDurum] += simdi - sonDurumZaman;
  sonDurum = d; sonDurumZaman = simdi;
}

// ------------------------------------------------------------ sentetik
async function sentetikBaslat(ad) {
  const { SENARYOLAR, senaryoKareleri } = await import("/sentetik.mjs");
  const tani = SENARYOLAR[ad];
  if (!tani) { hataBildir("senaryo", new Error("bilinmeyen senaryo " + ad)); return; }
  const s = tani(ekran.monitor, ayar); // goreli kipte kamera uzayinda kare ve beklenen yol
  const kareler = senaryoKareleri(s.bolumler, ayar, ekran.monitor);
  $("video").hidden = true;
  $("kaynakEtiket").textContent = "SENTETİK · " + ad;
  kamBoyut = { genislik: 640, yukseklik: 360 };
  // Gosteri senaryolari (masa-dene el --bindirme --sentetik gosteri_*):
  // hareket karti, mikrofon durumu (masa yok: yalniz gorunum) gibi sayfa
  // durumlari senaryodan gelir. Girdi yoktur (alistirma).
  gosteri = s.gosteri || null;
  if (gosteri && gosteri.kart && bd && gorunum === "bindirme") setTimeout(() => bd.kartGoster(ayar, gosteri.kartMs || 7000), gosteri.kartGecikme || 0);
  if (gosteri && gosteri.onizleme) onizlemeDegistir(true);
  yolla("senaryo", { ad, beklenen: s.beklenen, kare: s.kare || null, goreli: s.goreli || null });
  yolla("el_hazir", { kaynak: "sentetik", temsilci: "", model_ms: 0, wasm_ms: 0, el_sayisi: ayar.el_sayisi, kamera: { etiket: "sentetik", genislik: 640, yukseklik: 360, kare_hizi: 30 } });
  sayac.baslangic = performance.now();
  const t0 = performance.now();
  let i = 0;
  const adimla = () => {
    if (durdu) return;
    if (i >= kareler.length) { yolla("senaryo_bitti", { ad, uretilen: eylemOzeti(uretilen), kare: i }); istatistikYolla(); return; }
    const k = kareler[i++];
    sayac.kamera++;
    isle(k.t, k.eller || (k.el ? [k.el] : []), { yakalama: 0, model: 0, uretim: performance.now() }); // Asama 13: iki elli kareler
    const sonraki = i < kareler.length ? t0 + kareler[i].t : performance.now();
    setTimeout(adimla, Math.max(0, sonraki - performance.now()));
  };
  adimla();
}

// ------------------------------------------------------------ cizim
function ciz(izleme, cikti) {
  const c = $("iskelet"), x = c.getContext("2d");
  x.clearRect(0, 0, c.width, c.height);
  // Rahat bolge: goreli kipte kavramanin bittigi ic dikdortgen, mutlakta
  // ekrana eslenen ic dikdortgen (onizleme aynali: sol/sag kenar paylari
  // aynali goruntunun sol/sagidir; bindirmede hologram eslemesinin bolgesi).
  const g = cikti && cikti.gosterge ? cikti.gosterge : {};
  let r;
  if (imlecKipi(ayar) === "goreli") { const k = kavramaBirakma(ayar); r = [k, k, 1 - k, 1 - k]; }
  else if (bindirmeMutlak(ayar)) {
    const W = window.innerWidth || 1920, H = window.innerHeight || 1080;
    const b = ekranaDusenBolge(hologramEslemesi(ayar, kamBoyut.genislik, kamBoyut.yukseklik, W, H), W, H);
    r = [b.u0, b.v0, b.u1, b.v1];
  } else r = [ayar.kenar_sol, ayar.kenar_ust, 1 - ayar.kenar_sag, 1 - ayar.kenar_alt];
  x.setLineDash([10, 8]); x.lineWidth = 2; x.strokeStyle = "rgba(87,182,255,.55)";
  x.strokeRect(r[0] * c.width, r[1] * c.height, (r[2] - r[0]) * c.width, (r[3] - r[1]) * c.height);
  x.setLineDash([]);
  if (g.kenar || g.kavrama) {
    x.lineWidth = 10; x.strokeStyle = g.kavrama ? "rgba(242,179,61,.9)" : "rgba(255,90,79,.8)";
    x.strokeRect(5, 5, c.width - 10, c.height - 10);
    x.font = "bold 26px Segoe UI"; x.fillStyle = x.strokeStyle;
    x.fillText(g.kavrama ? "KAVRAMA — eli ortaya getir" : "KENARA YAKIN", 18, c.height - 18);
  }
  for (const e of izleme.eller) {
    const p = e.el.lm.map(l => [(1 - l.x) * c.width, l.y * c.height]); // aynali onizleme
    const renk = e.birincil ? ({ ETKIN: "#2fd48a", DURAKLADI: "#f2b33d" }[sonDurum] || "#cfd6e2") : "rgba(160,170,185,.6)";
    x.strokeStyle = renk; x.fillStyle = renk; x.lineWidth = e.birincil ? 3 : 2;
    x.beginPath();
    for (const [a, b] of BAGLANTILAR) { x.moveTo(p[a][0], p[a][1]); x.lineTo(p[b][0], p[b][1]); }
    x.stroke();
    for (const q of p) { x.beginPath(); x.arc(q[0], q[1], e.birincil ? 4 : 3, 0, 2 * Math.PI); x.fill(); }
    x.font = "16px Segoe UI"; x.fillText((e.birincil ? "● " : "") + "#" + e.kimlik, p[0][0] + 6, p[0][1] + 18);
    if (e.birincil) hareketCiz(x, c, p, g);
  }
  ortakCiz(x, c, cikti, g);
}

// hareketCiz (Asama 8.3a / 13): birincil elin ustunde canli geri bildirim:
// sinir kutusu (kutu kipi), cimdik halkasi (uclar yaklastikca dolar, basinca
// yesil; "SÜRÜKLE" hazirken), halka menu (aday: dolan yay; acik: dilimler,
// secili dilim vurgulu, merkez iptal), iki el kilidi.
function hareketCiz(x, c, p, g) {
  const W = c.width, H = c.height;
  if (ayar.kenar_olcusu === "kutu" && g.kutu) {
    x.setLineDash([4, 6]); x.lineWidth = 1.5; x.strokeStyle = g.kenar ? "rgba(255,90,79,.9)" : "rgba(207,214,226,.45)";
    x.strokeRect((1 - g.kutu.sag) * W, g.kutu.ust * H, (g.kutu.sag - g.kutu.sol) * W, (g.kutu.alt - g.kutu.ust) * H);
    x.setLineDash([]);
  }
  // Cimdik halkasi: basparmak ile isaret ucunun ortasinda.
  if (g.cimdikSol !== null && g.cimdikSol !== undefined) {
    const m = [(p[N.BAS_UC][0] + p[N.ISARET_UC][0]) / 2, (p[N.BAS_UC][1] + p[N.ISARET_UC][1]) / 2];
    const dolu = kirp((ayar.yaklasma - g.cimdikSol) / Math.max(1e-6, ayar.yaklasma - ayar.kapanma), 0, 1);
    x.lineWidth = 5;
    x.strokeStyle = "rgba(255,255,255,.18)"; x.beginPath(); x.arc(m[0], m[1], 16, 0, 2 * Math.PI); x.stroke();
    x.strokeStyle = g.basili ? "#2fd48a" : g.bekleyen ? "#57b6ff" : dolu > 0 ? "#f2b33d" : "transparent";
    x.beginPath(); x.arc(m[0], m[1], 16, -Math.PI / 2, -Math.PI / 2 + 2 * Math.PI * (g.basili || g.bekleyen ? 1 : dolu)); x.stroke();
    if (g.surukHazir) { x.font = "bold 18px Segoe UI"; x.fillStyle = "#57b6ff"; x.fillText("SÜRÜKLE", m[0] + 22, m[1] + 6); }
  }
  const h = g.halka;
  if (h && h.durum === "aday" && g.capa) {
    const cx = g.capa.u * W, cy = g.capa.v * H;
    x.lineWidth = 6; x.strokeStyle = "#57b6ff";
    x.beginPath(); x.arc(cx, cy, 34, -Math.PI / 2, -Math.PI / 2 + 2 * Math.PI * (h.ilerleme || 0)); x.stroke();
  } else if (h && (h.durum === "acik" || h.durum === "bekle") && h.merkez) {
    // Pencere kipinde (eski kucuk onizleme) halka onizlemede; bindirmede ekranda buyuk.
    const ogeler = halkaOgeleri(h.menu), n = ogeler.length, d = 360 / n;
    const cx = h.merkez.u * W, cy = h.merkez.v * H, r = Math.max(h.r * W, 18), R = r * 2.6;
    x.fillStyle = "rgba(4,6,10,.55)"; x.beginPath(); x.arc(cx, cy, R, 0, 2 * Math.PI); x.fill();
    for (let i = 0; i < n; i++) {
      const a0 = (i * d - d / 2 - 90) * Math.PI / 180, a1 = (i * d + d / 2 - 90) * Math.PI / 180;
      x.beginPath(); x.moveTo(cx + r * Math.cos(a0), cy + r * Math.sin(a0)); x.arc(cx, cy, R, a0, a1); x.arc(cx, cy, r, a1, a0, true); x.closePath();
      x.fillStyle = h.secili === i ? "rgba(87,182,255,.75)" : "rgba(255,255,255,.08)"; x.fill();
      x.strokeStyle = "rgba(255,255,255,.35)"; x.lineWidth = 1.5; x.stroke();
      if (!ogeler[i]) continue;
      const am = (i * d - 90) * Math.PI / 180, rm = (r + R) / 2;
      x.font = "22px Segoe UI Emoji, Segoe UI"; x.fillStyle = "#fff"; x.textAlign = "center"; x.textBaseline = "middle";
      x.fillText(ogeler[i].simge, cx + rm * Math.cos(am), cy + rm * Math.sin(am));
    }
    const sec = h.secili >= 0 ? ogeler[h.secili] : null;
    x.font = "bold 18px Segoe UI"; x.fillStyle = h.durum === "bekle" ? "#cfd6e2" : sec ? "#cfd6e2" : "#ff5a4f";
    x.fillText(h.durum === "bekle" ? "çimdikle, seç" : sec ? sec.ad : "iptal", cx, cy + R + 16);
    x.textAlign = "start"; x.textBaseline = "alphabetic";
  }
  if (g.kilit) { x.font = "bold 20px Segoe UI"; x.fillStyle = "#57b6ff"; x.fillText("İKİ EL", p[0][0] + 6, p[0][1] + 40); }
}

// ortakCiz: iki el hareketi (eller arasi cizgi, tur, ilerleme), savurma ve
// kisayol sonucu flasi, kalibrasyon katmani.
let flas = null;
function ortakCiz(x, c, cikti, g) {
  const W = c.width, H = c.height, simdi = performance.now();
  const ik = g.ikiEl;
  if (ik && ik.noktalar && ik.noktalar.length === 2) {
    const [a, b] = ik.noktalar.map(n => [n.u * W, n.v * H]);
    x.lineWidth = ik.durum === "etkin" ? 5 : 3; x.setLineDash(ik.durum === "aday" ? [8, 8] : []);
    x.strokeStyle = ik.durum === "etkin" ? "#57b6ff" : "rgba(87,182,255,.6)";
    x.beginPath(); x.moveTo(a[0], a[1]); x.lineTo(b[0], b[1]); x.stroke(); x.setLineDash([]);
    const m = [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2];
    const etiket = { yakinlastir: "🔍 " + (ik.adim > 0 ? "+" : "") + (ik.adim ?? ""), pencere: "⤢ pencere", tasi: "✊ taşı" }[ik.tur] || "";
    x.font = "bold 22px Segoe UI Emoji, Segoe UI"; x.fillStyle = "#fff"; x.textAlign = "center";
    x.fillText(etiket, m[0], m[1] - 14);
    if (ik.durum === "aday") {
      x.lineWidth = 5; x.strokeStyle = "#57b6ff";
      x.beginPath(); x.arc(m[0], m[1] + 14, 14, -Math.PI / 2, -Math.PI / 2 + 2 * Math.PI * (ik.ilerleme || 0)); x.stroke();
    }
    x.textAlign = "start";
  }
  if (g.gecis === "FIRLAT" || g.gecis === "SALLAMA" || g.gecis === "HALKA_SECIM") {
    const ne = g.gecis === "FIRLAT" ? (g.savurma && g.savurma.yon === "sol" ? "⇠ önceki uygulama" : "⇢ sonraki uygulama")
      : g.gecis === "SALLAMA" ? "👋 masaüstü" : "◎ " + (KISAYOLLAR[g.secim] || g.secim);
    flas = { metin: ne, bitis: simdi + 900 };
  }
  for (const f of [flas, sonKisayol, kalibSonuc]) {
    if (!f || simdi > f.bitis) continue;
    x.font = "bold 30px Segoe UI Emoji, Segoe UI"; x.fillStyle = f === sonKisayol && !f.iyi ? "#ff5a4f" : "#ffffff";
    x.textAlign = "center"; x.fillText(f.metin, W / 2, f === flas ? H * 0.2 : f === sonKisayol ? H * 0.32 : H * 0.5); x.textAlign = "start";
  }
  const k = g.kalibrasyon;
  if (k && !k.bitti) {
    x.fillStyle = "rgba(4,6,10,.55)"; x.fillRect(0, H * 0.62, W, H * 0.38);
    x.font = "bold 24px Segoe UI"; x.fillStyle = "#fff";
    x.fillText(`KALİBRASYON ${k.adim + 1}/3`, 16, H * 0.62 + 32);
    x.font = "22px Segoe UI"; x.fillText(k.yonerge + (k.ad === "cimdik" ? ` (${k.dongu}/3)` : ""), 16, H * 0.62 + 64);
    x.fillStyle = "rgba(255,255,255,.15)"; x.fillRect(16, H - 26, W - 32, 10);
    x.fillStyle = "#57b6ff"; x.fillRect(16, H - 26, (W - 32) * (k.ilerleme || 0), 10);
  }
}

function cubuk(id, oran, durum) {
  const el = $(id), d = el.querySelector(".dolgu");
  d.style.width = oran === null || oran === undefined ? "0" : (kirp(1 - oran, 0, 1) * 100).toFixed(1) + "%";
  el.classList.toggle("yaklasiyor", durum === "yaklasiyor");
  el.classList.toggle("basili", durum === "kapali");
}

function esikleriCiz() {
  for (const id of ["cubukSol", "cubukSag"]) {
    const el = $(id);
    el.querySelector(".kapanma").style.left = (kirp(1 - ayar.kapanma, 0, 1) * 100) + "%";
    el.querySelector(".acilma").style.left = (kirp(1 - ayar.acilma, 0, 1) * 100) + "%";
  }
}

let sonGosterge = 0;
function gosterge(c) {
  const d = $("durum");
  d.textContent = GORUNEN[c.durum] || c.durum;
  d.dataset.durum = c.durum;
  const r = $("rozet");
  r.hidden = c.durum === DURUM.BEKLEME;
  r.dataset.durum = c.durum;
  r.textContent = c.durum === DURUM.DURAKLADI ? "EL KONTROLÜ DURAKLADI" : "EL KONTROLÜ AÇIK";
  const g = c.gosterge, den = hat.denetleyici;
  cubuk("cubukSol", g.cimdikSol, den.sol.durum);
  // Sag tik cubugu secilen parmagi gosterir ("uzun"da ayri cimdik yok).
  cubuk("cubukSag", ayar.sag_tik === "yuzuk" ? g.cimdikYuzuk : ayar.sag_tik === "uzun" ? null : g.cimdikSag, den.sag.durum);
  $("baslatma").firstElementChild.style.width = ((g.baslatma || 0) * 100).toFixed(0) + "%";
  const simdi = performance.now();
  yorgunlukDenetle(simdi, c);
  if (simdi - sonGosterge < 250) return;
  sonGosterge = simdi;
  const poz = { acik: "açık avuç", yumruk: "yumruk", iki: "iki parmak", diger: "diğer" }[g.poz] || "el yok";
  const ik = g.ikiEl, ikEtiket = ik ? " · İKİ EL " + ({ yakinlastir: "yakınlaştırma", pencere: "pencere", tasi: "taşıma" }[ik.tur] || "") + " " + ik.durum : "";
  $("poz").textContent = (g.kalibrasyon ? "KALİBRASYON" : (imlecKipi(ayar) === "goreli" ? "göreli" : "mutlak")) + " · " + poz +
    (g.basili ? " · BASILI " + g.basili : g.bekleyen ? " · çimdik (tık/uzun)" : "") + (g.surukHazir ? " · SÜRÜKLE hazır" : "") +
    (g.kaydirma ? " · KAYDIRMA" : "") + (g.halka ? " · HALKA " + g.halka.durum : "") + ikEtiket +
    (g.kavrama ? " · KAVRAMA: eli ortala" : g.kenar ? " · KENAR" : "") + (g.donuk ? " · donuk" : "") + " · el " + (c.eller || 0);
  const s = (o) => o.ozet();
  const fps = pencereHizi(sayac.pencere);
  const kfps = pencereHizi(sayac.kameraPencere);
  const isikAz = KAYNAK === "kamera" && sayac.kameraPencere.length > 10 && kfps > 0 && kfps < 20;
  $("kaynakEtiket").textContent = kaynakEtiketi + (KAYNAK === "kamera" ? " · " + kfps.toFixed(0) + " fps" : "") + (isikAz ? " · IŞIK AZ" : "");
  $("kaynakEtiket").classList.toggle("uyari", isikAz);
  const y = s(olc.yakalama), m = s(olc.model), t = s(olc.toplam), r2 = s(olc.gidis_donus);
  $("olcum").textContent = `${fps.toFixed(1)} kare/sn` + (sayac.atlanan ? ` · atlanan ${sayac.atlanan}` : "") +
    (KAYNAK === "kamera" ? `\nkamera→işlem ${y.ort.toFixed(1)} ms · model ${m.ort.toFixed(1)} ms` : "") +
    `\nkamera→Go ${t.ort.toFixed(1)} ms (p95 ${t.p95.toFixed(1)})\ngidiş-dönüş ${r2.ort.toFixed(2)} ms`;
}

// yorgunlukDenetle ("gorilla arm"; Hincapie-Ramos ve ark., Consumed
// Endurance, CHI 2014): kol uzun sure yuksekte calisinca omuz cabuk yorulur;
// en az yoran, dirsek bukuk ve el bel–gogus hizasindadir. ETKIN'de el 3
// dakikadir karenin ust ucte birinde ise alt satirda 10 sn ipucu (en cok 5
// dakikada bir). Eylem yok, yalniz hatirlatma.
let yuksekBas = null, yorgunlukSon = -Infinity;
function yorgunlukDenetle(simdi, c) {
  const capa = c.gosterge && c.gosterge.capa;
  if (c.durum !== DURUM.ETKIN || !capa || capa.v > 0.33) { yuksekBas = null; return; }
  if (yuksekBas === null) yuksekBas = simdi;
  if (simdi - yuksekBas < 180000 || simdi - yorgunlukSon < 300000) return;
  yorgunlukSon = simdi;
  const ip = $("ipucu");
  ip.textContent = "Kol yorulmasın: dirseği bükün, eli bel–göğüs hizasına indirin (göreli kipte küçük hareket yeter) · yumruk: dinlen";
  setTimeout(() => { ip.textContent = ipucuMetni; }, 10000);
}

function pencereHizi(l) {
  const simdi = performance.now();
  while (l.length && simdi - l[0] > 2000) l.shift();
  return l.length < 2 ? 0 : (l.length - 1) / ((l[l.length - 1] - l[0]) / 1000);
}

// kapanisHazirla: elle pozlama acildiysa kamerayi otomatige dondurur (surucu
// ayari saklar; baska uygulamalar karanlik goruntu almasin), sonra Go'ya
// "kapanmaya_hazir" der.
async function kapanisHazirla() {
  durdu = true;
  let sonuc = "dokunulmadı";
  try {
    if (kameraIzi && kameraIzi.getSettings().exposureMode === "manual") {
      await kameraIzi.applyConstraints({ advanced: [{ exposureMode: "continuous" }] });
      sonuc = "otomatiğe döndürüldü";
    }
  } catch (e) { sonuc = "döndürülemedi: " + e.name; }
  yolla("kapanmaya_hazir", { pozlama: sonuc });
}

// izIstatistigi: MediaStreamTrack.stats (Chromium): kameranin urettigi
// (toplam) ve sayfaya ulasan (teslim) kare hizi; rVFC hiziyla karsilastirilir
// (kamera mi yavas, sunum mu yavas).
function izIstatistigi() {
  if (!kameraIzi || !kameraIzi.stats) return null;
  const s = kameraIzi.stats, simdi = performance.now();
  if (!izIlk) { izIlk = { t: simdi, teslim: s.deliveredFrames, toplam: s.totalFrames, atilan: s.discardedFrames }; return null; }
  const sn = (simdi - izIlk.t) / 1000;
  if (sn <= 0) return null;
  return { teslim_fps: +((s.deliveredFrames - izIlk.teslim) / sn).toFixed(2), toplam_fps: +((s.totalFrames - izIlk.toplam) / sn).toFixed(2),
    atilan: s.discardedFrames - izIlk.atilan };
}

function istatistikYolla() {
  durumSay(sonDurum);
  const gecikme = {};
  for (const [k, o] of Object.entries(olc)) gecikme[k] = o.ozet();
  yolla("el_istatistik", {
    sure_sn: +((performance.now() - sayac.baslangic) / 1000).toFixed(2), kare: sayac.kare, fps: +pencereHizi(sayac.pencere).toFixed(2),
    kamera_fps: +(sayac.kamera / Math.max(0.001, (performance.now() - sayac.baslangic) / 1000)).toFixed(2), atlanan: sayac.atlanan,
    iz: izIstatistigi(),
    gecikme, durumlar: Object.fromEntries(Object.entries(durumSure).map(([k, v]) => [k, Math.round(v)])), eylem: sayac.eylem, el_kare: sayac.elKare,
    cimdik: hat ? hat.denetleyici.cimdikIstat() : null, // 8.3a: gunlukte tik istatistigi
  });
}

// ------------------------------------------------------------ panel
let ayarZamanlayici = null;
function paneliKur(dosya) {
  const kap = $("kaydiricilar");
  kap.textContent = "";
  for (const t of tanimlar) {
    const satir = document.createElement("div");
    satir.className = "ayar" + (t.grup === "gelismis" ? " gelismis" : "");
    satir.title = t.aciklama || "";
    satir.dataset.ad = t.ad;
    if (t.tur === "metin" && t.ad === "kamera_adi") {
      // Kamera listesi: dugmeler (kameralar bilinince doldurulur).
      satir.classList.add("secim", "kamera");
      const lab = document.createElement("label"), kutu = document.createElement("div");
      lab.textContent = t.etiket; kutu.className = "secenekler"; kutu.id = "a_" + t.ad;
      satir.append(lab, kutu); kap.append(satir);
      continue;
    }
    if (t.tur === "metin" && t.ad.startsWith("firlat_")) {
      // Tut ve firlat yonu: cihaz adlari dugme (firlatYonDugmeleri doldurur).
      satir.classList.add("secim");
      const lab = document.createElement("label"), kutu = document.createElement("div");
      lab.textContent = t.etiket; kutu.className = "secenekler"; kutu.id = "a_" + t.ad;
      satir.append(lab, kutu); kap.append(satir);
      continue;
    }
    if (t.tur === "metin") continue;
    if (t.tur === "secim") {
      // Acilir liste odaksiz pencerede guvenilmez: secenekler dugme.
      satir.classList.add("secim");
      const lab = document.createElement("label"), kutu = document.createElement("div");
      lab.textContent = t.etiket; kutu.className = "secenekler"; kutu.id = "a_" + t.ad;
      for (const sec of t.secenekler) {
        const d = document.createElement("button");
        d.textContent = sec; d.dataset.deger = sec;
        d.addEventListener("click", () => ayarDegisti(t.ad, sec));
        kutu.append(d);
      }
      satir.append(lab, kutu);
      kap.append(satir);
      continue;
    }
    const lab = document.createElement("label"), cik = document.createElement("output"), gir = document.createElement("input");
    lab.textContent = t.etiket;
    gir.type = "range"; gir.min = t.en_az; gir.max = t.en_cok; gir.step = t.adim; gir.value = ayar[t.ad]; gir.id = "a_" + t.ad;
    cik.id = "c_" + t.ad;
    gir.addEventListener("input", () => ayarDegisti(t.ad, Number(gir.value)));
    satir.append(lab, cik, gir);
    kap.append(satir);
  }
  degerleriYaz();
  kameraDugmeleri();
  firlatYonDugmeleri();
  $("gelismis").addEventListener("change", (e) => $("panel").classList.toggle("gelismis", e.target.checked));
  $("kopyala").onclick = () => { yolla("ayar_kopyala", { ayar }); $("panelIleti").textContent = "Ayar JSON'u panoya kopyalanıyor (Go)…"; };
  $("kaydet").disabled = !dosya;
  $("kaydet").title = dosya ? dosya : "--ayar ile dosya verilmedi";
  $("kaydet").onclick = () => { yolla("ayar_kaydet", { ayar }); $("panelIleti").textContent = "Kaydediliyor: " + dosya; };
  $("sifirla").onclick = () => {
    for (const t of tanimlar) ayar[t.ad] = t.varsayilan;
    ayarUygula("");
  };
  $("kapat").onclick = () => yolla("el_kapat", {});
  $("kalibre").onclick = () => kalibrasyonBaslat();
}

function degerleriYaz() {
  for (const t of tanimlar) {
    if (t.tur === "metin") {
      const k = $("a_" + t.ad);
      if (k) for (const d of k.children) d.classList.toggle("secili", (d.dataset.deger || "") === (ayar[t.ad] || ""));
      continue;
    }
    if (t.tur === "secim") {
      for (const d of $("a_" + t.ad).children) d.classList.toggle("secili", d.dataset.deger === ayar[t.ad]);
      continue;
    }
    $("a_" + t.ad).value = ayar[t.ad];
    const ondalik = t.adim >= 1 ? 0 : Math.min(3, String(t.adim).split(".")[1].length);
    $("c_" + t.ad).textContent = Number(ayar[t.ad]).toFixed(ondalik).replace(".", ",") + (t.birim && t.birim.length <= 3 ? " " + t.birim : "");
  }
  // Imlec kipi gorunume gore iki ayardir: yalniz gecerli olani gosterilir.
  const bindirmede = ayar.el_gorunum === "bindirme";
  for (const [ad, gizli] of [["imlec_kipi", bindirmede], ["bindirme_imlec_kipi", !bindirmede]]) {
    const s = document.querySelector(`#kaydiricilar .ayar[data-ad="${ad}"]`);
    if (s) s.hidden = gizli;
  }
  // Tut ve firlat yalniz mutlak imlec kipinde (0.7.18): goreli kipte satirlar
  // devre disi, nedeni yazili (ayarin kendisi korunur; mutlaga donunce gecerli).
  const kapali = !tutFirlatEtkin(ayar);
  for (const s of document.querySelectorAll('#kaydiricilar .ayar[data-ad="hareket_tut_firlat"], #kaydiricilar .ayar[data-ad^="firlat_"], #kaydiricilar .ayar[data-ad="tut_firlat_ms"]')) {
    s.classList.toggle("devre-disi", kapali);
    for (const d of s.querySelectorAll("button, input")) d.disabled = kapali;
    const t = tanimlar.find(x => x.ad === s.dataset.ad);
    s.title = kapali ? "Tut ve fırlat " + TUT_FIRLAT_GORELI_NEDEN : (t && t.aciklama) || "";
    if (s.dataset.ad === "hareket_tut_firlat") {
      let n = s.querySelector(".neden");
      if (!n) { n = document.createElement("small"); n.className = "neden"; s.append(n); }
      n.textContent = kapali ? "Göreli imleçte kapalı: " + TUT_FIRLAT_GORELI_NEDEN + ". İmleç kipini mutlak yapın." : "";
      n.hidden = !kapali;
    }
  }
}

function ayarDegisti(ad, deger) {
  ayar = ayarDuzelt({ ...ayar, [ad]: deger }, tanimlar, ad);
  ayarUygula(ad);
  // Gecerli imlec kipi, capasi ya da eslemesi degisebilir (gorunum bindirme ↔ pencere).
  if (ad === "imlec_kipi" || ad === "bindirme_imlec_kipi" || ad === "el_gorunum" || ad === "imlec_capasi") hat.denetleyici.kipDegisti();
}

function ayarUygula(ad) {
  ayar = ayarDuzelt(ayar, tanimlar, ad);
  hat.ayarla(ayar);
  degerleriYaz();
  esikleriCiz();
  if (bd) bd.ayarla(ayar);
  if (ad === "el_gorunum" || ad === "") gorunumUygula();
  if (landmarker && (ad === "el_sayisi" || ad === "guven_esigi" || ad === "" || ad === "el_gorunum" || ad.startsWith("hareket_"))) {
    landmarker.setOptions({ numHands: etkinElSayisi(ayar), minHandDetectionConfidence: ayar.guven_esigi,
      minHandPresenceConfidence: ayar.guven_esigi, minTrackingConfidence: ayar.guven_esigi }).catch(e => hataBildir("setOptions", e));
  }
  clearTimeout(ayarZamanlayici);
  ayarZamanlayici = setTimeout(() => yolla("ayar_degisti", { ayar }), 150);
}

// ------------------------------------------------------------ yukleme
window.addEventListener("load", () => {
  const c = document.createElement("canvas");
  const gpu = webglBilgisi(c.getContext("webgl2") || c.getContext("webgl"));
  yolla("el_yuklendi", { kaynak: KAYNAK, guvenli: window.isSecureContext, dpr: devicePixelRatio, gpu,
    rvfc: "requestVideoFrameCallback" in HTMLVideoElement.prototype });
  bolgeBildir(true);
});
