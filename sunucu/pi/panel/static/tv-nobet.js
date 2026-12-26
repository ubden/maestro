// tv-nobet.js — TV ikinci aşama (2026-12-02): "Nöbetçi" görünümü (Tesla Sentry benzeri) ve kamera göstergesi.
//
// Sahibinin sözü: "Nöbet kipini aç deyince arayüzde de Tesla gibi Nöbetçi açılsın; bir nevi arayüzde nöbet kipine geçtiğini
// belirtmiş olsun." Panel "tv_nobet" olayıyla durumu yollar (acik | duraklatildi | kapali, olay sayısı, son olay, başlangıç);
// uygulama (0.3.0) kamera durumunu (maestroTvKamera) ve nöbetteki küçük önizlemeyi (maestroTvNobetKare: cihazdaki düşük
// çözünürlüklü kare; panele gitmez) verir. Görünüm: sakin mavi çekirdek yerine yavaş nabız atan kırmızı "göz", büyük
// "NÖBET KİPİ AÇIK" ve ne zamandan beri, köşede kameranın önizlemesi ve "son hareket", hareket anında ekran kısa süre parlar.
// Hareketsiz 2 dakikada ekran kararır (salon karanlıkta parlamasın). Kamera açıkken (anlık/canlı/nöbet) ekranda HER ZAMAN
// gösterge vardır. Kumanda: Geri görünümü küçültür (nöbet sürer, köşede rozet), Seç büyütür; kumandadan nöbet KAPATILMAZ
// (sesle ya da konsoldan). Ubden logosu yok; marka renkleri + nöbet için kırmızı.

// TV-NOBET-SAF-BAS
export const TV_NOBET_KARART_MS = 120000;
const iki = (n) => String(n).padStart(2, '0');
// Saat üst şeridin saatiyle aynı dilimde (2026-12-03 gerçek cihaz: Fire TV'nin WebView'ı başka saat diliminde, "22:29" yerine
// "16:29'dan beri" yazıyordu).
// Dilim ve ana bilgisayarın adı panelden gelir (/ws ilk iletisi: `genel`); gelmediyse cihazın dilimi.
export const TV_GENEL = { saat: undefined, ana_pc: 'Ana PC' };
export function tvGenelAl(o) {                       // panelin `genel` alanı; bilinmeyen dilim yok sayılır
  if (!o || typeof o !== 'object') return;
  let saat = typeof o.saat_dilimi === 'string' && o.saat_dilimi ? o.saat_dilimi : undefined;
  try { new Intl.DateTimeFormat('tr-TR', { timeZone: saat }); } catch (e) { saat = undefined; }
  TV_GENEL.saat = saat; TV_GENEL.ana_pc = (typeof o.ana_pc === 'string' && o.ana_pc.trim().slice(0, 60)) || 'Ana PC';
}
export function tvNobetSaat(an) {                    // an: epoch saniye ya da ms
  if (!an) return '';
  const d = new Date(an > 1e12 ? an : an * 1000);
  try {
    const p = new Intl.DateTimeFormat('tr-TR', { hour: '2-digit', minute: '2-digit', hourCycle: 'h23', timeZone: TV_GENEL.saat }).formatToParts(d);
    const s = (t) => (p.find((x) => x.type === t) || {}).value;
    if (s('hour') && s('minute')) return iki(+s('hour') % 24) + ':' + s('minute');
  } catch (e) { /* Intl yoksa cihazın saati */ }
  return iki(d.getHours()) + ':' + iki(d.getMinutes());
}
export function tvNobetSure(baslangic, simdi) {      // "21:04'ten beri · 2 sa 13 dk" (Türkçe ek: saatin son hecesine göre)
  if (!baslangic) return '';
  const b = baslangic > 1e12 ? baslangic : baslangic * 1000, s = simdi > 1e12 ? simdi : simdi * 1000;
  const dk = Math.max(0, Math.round((s - b) / 60000)), sa = Math.floor(dk / 60);
  const saat = tvNobetSaat(baslangic);
  const kac = sa ? sa + ' sa ' + (dk % 60) + ' dk' : dk + ' dk';
  return saat + tvSaatEki(saat) + ' beri · ' + kac;
}
// "21:04'ten", "21:20'den", "21:00'den", "10:30'dan": saat okunuşunun son sözcüğüne göre ayrılma eki (ünlü/ünsüz uyumu)
const BIRLER = { 1: "'den", 2: "'den", 3: "'ten", 4: "'ten", 5: "'ten", 6: "'dan", 7: "'den", 8: "'den", 9: "'dan" };
const ONLAR = { 0: "'dan", 1: "'dan", 2: "'den", 3: "'dan", 4: "'tan", 5: "'den" };
export function tvSaatEki(saat) {
  const m = /^(\d\d):(\d\d)$/.exec(String(saat || ''));
  if (!m) return "'den";
  const parca = m[2] === '00' ? m[1] : m[2];
  return parca[1] !== '0' ? BIRLER[parca[1]] : ONLAR[parca[0]];
}
export function tvNobetSonMetni(olay, sonAn) {
  if (!olay) return 'Hareket yok';
  return 'Son hareket ' + tvNobetSaat(sonAn) + ' · ' + olay + ' olay';
}
export function tvNobetBaslik(durum) {
  return durum === 'duraklatildi' ? 'NÖBET DURAKLATILDI' : 'NÖBET KİPİ AÇIK';
}
export function tvKameraEtiketi(j) {                 // gösterge yazısı: hangi kip(ler) açık
  const k = Array.isArray(j && j.kipler) ? j.kipler : [];
  if (k.includes('canli')) return 'kamera · canlı';
  if (k.includes('goruntu')) return 'kamera · fotoğraf';
  if (k.includes('nobet')) return 'nöbet';
  return 'kamera açık';
}
// TV-NOBET-SAF-SON

// api: { $(id), kumandaBildir(), basSigdir(), uyari(m) }
export function nobetKur(api) {
  const N = { durum: 'kapali', olay: 0, son: 0, baslangic: 0, neden: '', kucuk: false, kamera: null, parlaT: 0, karartT: 0, saatT: 0,
    sonKare: 0 };
  const $ = api.$;
  function ciz() {
    const acik = N.durum !== 'kapali';
    document.body.classList.toggle('nobet-acik', acik && !N.kucuk);
    document.body.classList.toggle('nobet-kucuk', acik && N.kucuk);
    $('nobet').dataset.d = N.durum;
    $('nobetBaslik').textContent = tvNobetBaslik(N.durum);
    $('nobetSure').textContent = N.durum === 'duraklatildi' ? (N.neden || 'kamera beklemede') : tvNobetSure(N.baslangic, Date.now());
    $('nobetSon').textContent = tvNobetSonMetni(N.olay, N.son);
    clearInterval(N.saatT);
    if (acik) N.saatT = setInterval(() => { $('nobetSure').textContent = N.durum === 'duraklatildi' ? (N.neden || '') : tvNobetSure(N.baslangic, Date.now()); }, 30000);
    karartmaKur();
    api.kumandaBildir();
  }
  function karartmaKur() {                             // hareketsiz 2 dk: ekran kararır (parlaklık); hareket ya da tuş açar
    clearTimeout(N.karartT);
    document.body.classList.remove('nobet-karart');
    if (N.durum === 'kapali' || N.kucuk) return;
    N.karartT = setTimeout(() => document.body.classList.add('nobet-karart'), TV_NOBET_KARART_MS);
  }
  function parla() {                                   // hareket anı: kırmızı çerçeve ve "HAREKET" kısa süre
    const e = $('nobet');
    e.classList.remove('parla'); void e.offsetWidth; e.classList.add('parla');
    clearTimeout(N.parlaT); N.parlaT = setTimeout(() => e.classList.remove('parla'), 2600);
    karartmaKur();
  }
  function gosterge() {                                // kamera açıkken her zaman (nöbet görünümünde köşedeki önizlemenin etiketi)
    const j = N.kamera, acik = !!(j && j.acik);
    const kucukNobet = N.durum !== 'kapali' && N.kucuk;
    $('kameraGosterge').hidden = !(acik || kucukNobet) || (N.durum !== 'kapali' && !N.kucuk);
    $('kameraGostergeYazi').textContent = kucukNobet ? (N.durum === 'duraklatildi' ? 'nöbet duraklatıldı' : 'nöbet') : tvKameraEtiketi(j);
    $('nobetRozetSayi').textContent = kucukNobet && N.olay ? String(N.olay) : '';
    api.basSigdir();
    $('nobetOnizleme').classList.toggle('canli', acik);
    if (!acik) { $('nobetKare').removeAttribute('src'); }
  }
  return {
    olay(o) {                                          // panelin tv_nobet olayı
      const once = N.durum;
      N.durum = ['acik', 'duraklatildi', 'kapali'].includes(o.durum) ? o.durum : 'kapali';
      N.olay = +o.olay || 0; N.son = o.son_olay || 0; N.baslangic = o.baslangic || 0; N.neden = String(o.neden || '');
      if (once === 'kapali' && N.durum !== 'kapali') N.kucuk = false;
      if (N.durum === 'kapali' && N.kamera && N.kamera.pi) N.kamera = null;   // Pi önizlemesi nöbetle biter
      ciz(); gosterge();
      if (o.hareket) parla();
    },
    kamera(j) {                                        // uygulamanın kamera durumu (gösterge; nöbetteki hareket hemen)
      if (!j || typeof j !== 'object') return;
      N.kamera = j;
      const n = j.nobet || {};
      if (n.hareket && N.durum !== 'kapali') parla();
      gosterge();
    },
    kare(d) {                                          // önizleme (yalnız nöbet görünümünde; data:image/jpeg)
      if (typeof d !== 'string' || !d.startsWith('data:image/jpeg;base64,') || N.durum === 'kapali') return;
      const now = Date.now();
      if (now - N.sonKare < 300) return;
      N.sonKare = now;
      $('nobetKare').src = d;
    },
    piKare(d) {                                        // kamera Maestro Pi'de: panel saniyede bir küçük kare yollar
      if (N.durum === 'kapali') return;
      if (!N.kamera || !N.kamera.acik) { N.kamera = { acik: true, kipler: ['nobet'], pi: true }; gosterge(); }
      this.kare(d);
    },
    acik: () => N.durum !== 'kapali' && !N.kucuk,
    tus(ad) {
      if (N.durum === 'kapali') return false;
      if (N.kucuk) { if (ad === 'sec') { N.kucuk = false; ciz(); gosterge(); return true; } return false; }
      if (ad === 'geri') { N.kucuk = true; ciz(); gosterge(); return true; }
      karartmaKur();
      if (ad === 'sec' || ad === 'yukari' || ad === 'asagi' || ad === 'sol' || ad === 'sag') {
        api.uyari('Nöbet kipi sürüyor · Geri: küçült · kapatmak için sesle "nöbeti bırak" deyin');
        return true;
      }
      return true;
    },
  };
}
