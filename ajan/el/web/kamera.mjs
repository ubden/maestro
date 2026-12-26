// kamera.mjs — kamera secimi ve el uzakligi ipucunun SAF islevleri (DOM
// yok; sayfa el-sayfa.mjs ve Node sinamalari kamera.test.mjs ayni modulu
// kullanir). Dayandigi iki durum: bilgisayarda iki kamera var (harici
// kullaniliyor, dizustunun kendi kamerasi kapak kapali oldugu icin simsiyah);
// el kameraya cok yakin tutuluyor (10-15 cm; takip 40-70 cm ister).

// ---------------------------------------------------------------- kamera secimi
// KARANLIK_ESIK: ilk karelerin ortalama parlakligi (0-255, BT.601 luma) bunun
// altindaysa kamera "karanlik" sayilir (kapali kapak ya da ortu: ~0-5; loş
// oda bile genelde 25+). OLCUM_KARE: karar icin olculen kare sayisi.
export const KARANLIK_ESIK = 12, OLCUM_KARE = 8, EN_COK_DENEME = 3;

// parlaklik: RGBA piksel dizisinin (getImageData) ortalama lumasi.
export function parlaklik(veri) {
  let t = 0, n = 0;
  for (let i = 0; i + 2 < veri.length; i += 4) { t += 0.299 * veri[i] + 0.587 * veri[i + 1] + 0.114 * veri[i + 2]; n++; }
  return n ? t / n : 0;
}

// ortalamaParlaklik: kare parlakliklarinin ortancasi (tek bir siyah kare,
// ornegin akisin ilk karesi, karari bozmasin).
export function ortalamaParlaklik(l) {
  const s = (l || []).filter(Number.isFinite).sort((a, b) => a - b);
  return s.length ? s[Math.floor(s.length / 2)] : NaN;
}

export const karanlikMi = (p) => Number.isFinite(p) && p < KARANLIK_ESIK;

// kameraAdayi: denenecek kameralar sirasiyla. cihazlar: [{deviceId, label}]
// (enumerateDevices videoinput). kayitli (ayar kamera_adi) varsa: ad tam
// eslesen (yoksa buyuk/kucuk harf duyarsiz iceren) once; kizilotesi (IR)
// kameralar (Windows Hello) en sona: el takibi renkli goruntu ister.
export function kameraAdayi(cihazlar, kayitli) {
  const l = (cihazlar || []).filter(c => c && c.deviceId);
  const ir = (c) => /\bIR\b|infrared|kızılötesi/i.test(c.label || "");
  const sira = [...l.filter(c => !ir(c)), ...l.filter(ir)];
  const ad = (kayitli || "").trim();
  if (!ad) return { adaylar: sira, kayitliBulundu: false };
  let k = sira.find(c => c.label === ad);
  if (!k) k = sira.find(c => (c.label || "").toLowerCase().includes(ad.toLowerCase()));
  if (!k) return { adaylar: sira, kayitliBulundu: false };
  return { adaylar: [k, ...sira.filter(c => c !== k)], kayitliBulundu: true };
}

// kameraKarari: olculen kameralara gore karar. olcumler: [{deviceId, label,
// parlaklik}] (deneme sirasiyla). otomatik: kayitli kamera yok (ya da
// bulunamadi); kayitli kamera karanlik olsa da kullanilir (uyari ile).
// Donus: { sec: deviceId, uyari? } ya da { dene: deviceId } (sonraki aday).
export function kameraKarari(adaylar, olcumler, otomatik) {
  const o = olcumler || [];
  const son = o[o.length - 1];
  if (!son) return adaylar.length ? { dene: adaylar[0].deviceId } : { sec: null, uyari: "kamera yok" };
  if (!otomatik) return { sec: son.deviceId, uyari: karanlikMi(son.parlaklik) ? "karanlik" : null };
  const aydinlik = o.find(m => !karanlikMi(m.parlaklik));
  if (aydinlik) return { sec: aydinlik.deviceId, uyari: null, atlanan: o.filter(m => karanlikMi(m.parlaklik)).map(m => m.label) };
  const denenmis = new Set(o.map(m => m.deviceId));
  const sonraki = adaylar.find(c => !denenmis.has(c.deviceId));
  if (sonraki && o.length < EN_COK_DENEME) return { dene: sonraki.deviceId };
  const en = o.reduce((a, b) => ((b.parlaklik || 0) > (a.parlaklik || 0) ? b : a));
  return { sec: en.deviceId, uyari: "karanlik", atlanan: [] };
}

// sonrakiKamera (halka menu "Kamera" dilimi): otomatik → 1. kamera → 2. ...
// → otomatik. kayitli: su anki kamera_adi ("" otomatik). Donus: yeni ad.
export function sonrakiKamera(cihazlar, kayitli) {
  const l = (cihazlar || []).map(c => c.label).filter(Boolean);
  if (!l.length) return "";
  const i = l.indexOf(kayitli || "");
  return i < 0 ? (kayitli ? "" : l[0]) : i + 1 < l.length ? l[i + 1] : "";
}

// kisaAd: kamera adinin kisa hali (USB kimligi "(046d:0825)" atilir).
export function kisaAd(ad, n = 22) {
  const s = String(ad || "").replace(/\s*\([0-9a-f]{4}:[0-9a-f]{4}\)\s*$/i, "").trim();
  return s.length > n ? s.slice(0, n - 1) + "…" : s;
}

// ---------------------------------------------------------------- uzaklik ipucu
// elOlcusu: MediaPipe eli (lm: normal, aynasiz; genislik, yukseklik) →
// bilek–orta parmak koku uzunlugu (kamera pikseli), sinir kutusunun eni/boyu
// (kadraja orani) ve kadraj kenarina degen/tasan nokta sayisi.
export function elOlcusu(el) {
  const W = el.genislik || 640, H = el.yukseklik || 360, lm = el.lm || [];
  if (lm.length < 21) return null;
  let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity, tasma = 0;
  for (const p of lm) {
    x0 = Math.min(x0, p.x); x1 = Math.max(x1, p.x); y0 = Math.min(y0, p.y); y1 = Math.max(y1, p.y);
    if (p.x < 0.01 || p.x > 0.99 || p.y < 0.01 || p.y > 0.99) tasma++;
  }
  const olcuPx = Math.hypot((lm[0].x - lm[9].x) * W, (lm[0].y - lm[9].y) * H);
  return { olcuPx, olcuOran: olcuPx / H, kutuEn: x1 - x0, kutuBoy: y1 - y0, tasma, H };
}

// Esikler (kadraj yuksekligine oran; 40-70 cm'de bilek–orta kok ~0,2-0,35 H):
// YAKIN: olcu > 0,45 H (~25 cm'den yakin) ya da kutu kadrajin %85'inden
// uzun / %60'indan genis ya da en az 3 nokta kenara degiyor/tasiyor; UZAK:
// olcu < 0,1 H (~1,3 m'den uzak). Kosul YAKIN_MS / UZAK_MS surmeli; ayni
// ipucu en cok IPUCU_ARALIK_MS'de bir. Kayip: buyuk ya da tasan el
// KAYIP_MS'den uzun kaybolursa (takip kenarda kopar) yakin sayilir.
export const UZAKLIK = Object.freeze({ yakinOran: 0.45, uzakOran: 0.1, kutuBoy: 0.85, kutuEn: 0.6, tasma: 3,
  YAKIN_MS: 1200, UZAK_MS: 1500, KAYIP_MS: 400, IPUCU_ARALIK_MS: 15000 });
export const UZAKLIK_METNI = Object.freeze({
  yakin: "Elinizi biraz uzaklaştırın (kameradan 40–70 cm)",
  uzak: "Biraz yaklaşın (kameradan 40–70 cm)",
});

export function uzaklikDurumu(o) {
  if (!o) return null;
  if (o.olcuOran > UZAKLIK.yakinOran || o.kutuBoy > UZAKLIK.kutuBoy || o.kutuEn > UZAKLIK.kutuEn || o.tasma >= UZAKLIK.tasma) return "yakin";
  if (o.olcuOran < UZAKLIK.uzakOran) return "uzak";
  return null;
}

export class UzaklikIpucu {
  constructor() { this.durum = null; this.bas = null; this.son = { yakin: -Infinity, uzak: -Infinity }; this.sonOlcu = null; this.kayipBas = null; }
  // adim: t (ms), olcu (elOlcusu ya da null: el yok). Donus: "yakin" | "uzak" | null (gosterilecek ipucu).
  adim(t, olcu) {
    if (!olcu) {
      // Buyuk/tasan el kayboldu: takip kenarda koptu (cok yakin).
      if (this.sonOlcu && uzaklikDurumu(this.sonOlcu) === "yakin" || (this.sonOlcu && this.sonOlcu.olcuOran > UZAKLIK.yakinOran * 0.75)) {
        if (this.kayipBas === null) this.kayipBas = t;
        if (t - this.kayipBas >= UZAKLIK.KAYIP_MS) { this.sonOlcu = null; this.kayipBas = null; return this._ver(t, "yakin"); }
      } else this.kayipBas = null;
      this.durum = null; this.bas = null;
      return null;
    }
    this.sonOlcu = olcu; this.kayipBas = null;
    const d = uzaklikDurumu(olcu);
    if (d !== this.durum) { this.durum = d; this.bas = t; return null; }
    if (!d) return null;
    if (t - this.bas >= (d === "yakin" ? UZAKLIK.YAKIN_MS : UZAKLIK.UZAK_MS)) { this.bas = t; return this._ver(t, d); }
    return null;
  }
  _ver(t, d) {
    if (t - this.son[d] < UZAKLIK.IPUCU_ARALIK_MS) return null;
    this.son[d] = t;
    return d;
  }
}
