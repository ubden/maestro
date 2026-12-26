// Maestro · "Ofis" penceresi (2026-12-10): Engine ajanlarının canlı ofisi.
// Veri Ubden Ortak 0.4.7'dedir; sayfa yalnız panelin /api/ortak/ofis* vekil uçlarıyla konuşur (belirteç panelde kalır):
//   GET  /api/ortak/ofis (?taze=1)            anlık görüntü (ilk açılış, sifirla, olay sonrası, sekme yeniden görününce, 60 sn güvenlik ağı)
//   GET  /api/ortak/ofis/akis?sonra=<imleç>   olaylar + özet; pencere AÇIK ve sekme GÖRÜNÜR iken 5 sn'de bir (hata: 15 sn, 30 sn)
//   GET  /api/ortak/ofis/ajan/<ad>            kart (açılışta + 30 sn); sohbet iletileri bu yanıtta YOKTUR
//   POST /api/ortak/ofis/ajan/<ad>/mesajlar   sohbeti oku   } ikisi de sahibinin kapısından geçer (X-Maestro-Posta: 1 + Cloudflare Access
//   POST /api/ortak/ofis/ajan/<ad>/mesaj      ileti yaz     } belirteci; panel e-postayı doğrular ve `kaynak`ı kendisi kurar)
// Üç görünüm (Ofis sahnesi / Şema / Liste), üst özet hapları (süzgeç), yan sütun (şimdi listeleri ya da ajan kartı: Durum | Sohbet).
// Ajan yanıtları zengin gösterimle basılır (md.js mdCiz: DOM kurar, HTML yorumlamaz); öbür bütün veri alanları textContent'tir.
// Canlandırma yalnız opacity / transform (ofis.css); prefers-reduced-motion'da kapalı. #ofis, #ofis/sema, #ofis/liste,
// #ofis/ajan/<ad>[/sohbet] ile açılır. Başlık düğmesi: "Ofis" + çalışan sayısı (+ seni bekleyen varsa amber sayı; title "<ajan> bir kararınızı bekliyor").
// Proaktif (2026-12-17): hapların altında dikkat şeridi (seni bekleyen > düşen > 45 dk+ takılı), masa üstü kartı (fare / odak / dokunuş), masa durum ışığı.
import { mdCiz } from './md.js';

// OF-SAF-BAS (saf: düzen, metin, olay ve imleç mantığı; node'da sınanır: sunucu/posta/ofis_sayfa.test.mjs)
const DURUM = { calisiyor: 'Çalışıyor', bos: 'Boşta', bekliyor: 'Bekliyor', sahibini_bekliyor: 'Seni bekliyor', dustu: 'Koşu düştü', duraklatildi: 'Duraklatıldı', bilinmiyor: 'Bilinmiyor' };
const HAPLAR = [['calisiyor', 'calisan', 'Çalışan'], ['sahibini_bekliyor', 'sahibini_bekleyen', 'Seni bekleyen'], ['dustu', 'dusen', 'Düşen'], ['bekliyor', 'bekleyen', 'Bekleyen'],
  ['duraklatildi', 'duraklatilan', 'Duraklatılan'], ['bos', 'bos', 'Boşta'], ['bilinmiyor', 'bilinmeyen', 'Bilinmeyen']];
const ETIKETLI = new Set(['sahibini_bekliyor', 'dustu', 'calisiyor']);
const CANLI_MASA = 8, OLAY_CANLI = 3, PORTRE_EN_AZ = 256, METIN_SINIR = 2000;
const yazi = (v) => (typeof v === 'string' ? v : v == null ? '' : String(v));
function ilkAd(k) { return yazi(k && (k.ad || k.key)).trim().split(/\s+/)[0] || '?'; }
function basHarf(k) { return yazi(k && (k.ad || k.key)).trim().split(/\s+/).map((x) => x[0] || '').join('').slice(0, 2).toLocaleUpperCase('tr-TR') || '?'; }
function duzAd(k) {                                    // "Ad SOYAD" → "Ad Soyad"
  const p = yazi(k && (k.ad || k.key)).trim().split(/\s+/);
  return [p[0], ...p.slice(1).map((x) => x.charAt(0) + x.slice(1).toLowerCase())].join(' ');
}
function sureYazi(sn) {
  if (sn == null || !Number.isFinite(sn)) return '';
  sn = Math.max(0, Math.floor(sn));
  return sn < 60 ? sn + ' sn' : sn < 3600 ? Math.floor(sn / 60) + ' dk' : Math.floor(sn / 3600) + ' sa ' + Math.floor(sn % 3600 / 60) + ' dk';
}
function saatYazi(z) {                                 // "19:42" (iş saat dilimi); geçersizse ''
  const t = Date.parse(z || '');
  if (!Number.isFinite(t)) return '';
  const p = Object.fromEntries(new Intl.DateTimeFormat('tr-TR', { timeZone: globalThis.maestroGenel?.is, hour: '2-digit', minute: '2-digit', hour12: false }).formatToParts(new Date(t)).map((x) => [x.type, x.value]));
  return `${p.hour}:${p.minute}`;
}
function binlik(n) { n = Number(n) || 0; return n >= 1000 ? (n / 1000).toFixed(n >= 100000 ? 0 : 1).replace('.', ',') + ' B' : String(n); }
function sureHesapla(is, sunucuSimdi) {                // süren işin saniyesi: başlangıçtan (sunucu saatine göre); yoksa servisin verdiği
  if (!is) return null;
  const t = Date.parse(is.basladi || '');
  return Number.isFinite(t) && Number.isFinite(sunucuSimdi) ? Math.max(0, Math.floor((sunucuSimdi - t) / 1000)) : (is.sure_sn == null ? null : is.sure_sn);
}

// Aynı koordinatlar tuvaldeki odayı ve klavyeyle ulaşılabilen koltuklarını yerleştirir.
function sahnePlani(bolumler, genislik) {
  const aralik = 16, cift = genislik >= 720, en = Math.floor((genislik - (cift ? aralik : 0)) / (cift ? 2 : 1));
  const sutun = Math.max(1, Math.floor((en - 20) / 108)), adim = (en - 20) / sutun;
  const odalar = [];
  let y = 0, satirBoyu = 0;
  for (const b of bolumler || []) {
    if (!b || !Array.isArray(b.kisiler) || !b.kisiler.length) continue;
    const sag = cift && odalar.length % 2 === 1;
    if (!sag && odalar.length) { y += satirBoyu + aralik; satirBoyu = 0; }
    const x = sag ? en + aralik : 0, boy = 44 + Math.ceil(b.kisiler.length / sutun) * 104;
    const koltuklar = b.kisiler.map((key, i) => ({
      key, x: x + 10 + (i % sutun + 0.5) * adim, y: y + 36 + Math.floor(i / sutun) * 104, en: Math.floor(adim - 8)
    }));
    odalar.push({ ad: b.ad || b.id, x, y, en, boy, koltuklar });
    satirBoyu = Math.max(satirBoyu, boy);
  }
  return { odalar, en: genislik, boy: y + satirBoyu };
}
function sahneDurumRengi(durum) {
  return '--d-' + (Object.hasOwn(DURUM, durum) ? durum : 'bilinmiyor');
}

// Kat üstü etiket: görev numarası (+ çalışıyorsa süre; ölçek 0,8'in altındaysa süre atılır). Etiketi olmayan durumlarda null.
function etiketMetni(k, olcek, sunucuSimdi, gecici, an) {
  if (gecici && gecici.bitis > an) return { ana: gecici.ana, sure: '' };
  if (!k || !k.is || !ETIKETLI.has(k.durum)) return null;
  const ana = k.is.gorev === 'sohbet' ? 'sohbet' : yazi(k.is.gorev);
  if (!ana) return null;
  const sn = k.durum === 'calisiyor' && olcek >= 0.8 ? sureHesapla(k.is, sunucuSimdi) : null;
  return { ana, sure: sn == null ? '' : sureYazi(sn) };
}
function ozetSay(kisiler) {
  const o = { toplam: 0, calisan: 0, bekleyen: 0, sahibini_bekleyen: 0, dusen: 0, duraklatilan: 0, bos: 0, bilinmeyen: 0 };
  const alan = Object.fromEntries(HAPLAR.map(([d, a]) => [d, a]));
  for (const k of kisiler || []) { o.toplam++; o[alan[k.durum] || 'bilinmeyen']++; }
  return o;
}
function saglayiciYazi(x) {
  const neden = { sinir: 'sınır hatası', kimlik: 'kimlik hatası', zaman: 'zaman aşımı' }[x && x.neden] || 'hata';
  return `${yazi(x && x.ad) || 'Sağlayıcı'}: son koşu ${neden}${x && x.zaman ? ' ' + saatYazi(x.zaman) : ''}`;
}
// Anlık görüntü → görünüm modeli: haplar (sayı 0 ise yalnız "Çalışan" kalır), uyarılar (sağlayıcı sağlığı, Engine), yan sütun grupları
// (önem sırası: seni bekleyen → düşen → çalışan), başlık sayacı.
function gorunumModeli(v) {
  const kisiler = (v && Array.isArray(v.kisiler)) ? v.kisiler : [], ozet = (v && v.ozet) || ozetSay(kisiler), engine = (v && v.engine) || {};
  const haplar = HAPLAR.map(([d, alan, ad]) => ({ d, ad, n: Number(ozet[alan]) || 0 })).filter((x) => x.n > 0 || x.d === 'calisiyor');
  const uyarilar = ((v && v.saglayici) || []).map((x) => ({ tur: 'saglayici', metin: saglayiciYazi(x) }));
  if (engine.durum === 'bayat') uyarilar.push({ tur: 'bayat', metin: 'Engine yanıt vermiyor · son bilgi ' + saatYazi(v && v.zaman) });
  const kapali = engine.durum === 'hata' || engine.durum === 'kapali';
  const al = (d) => kisiler.filter((k) => k.durum === d);
  return { haplar, uyarilar, kapali, engineMetin: kapali ? (yazi(engine.metin) || (engine.durum === 'kapali' ? 'Engine bağlantısı kapalı.' : 'Engine okunamıyor.')) : '',
    gruplar: { bekleyen: al('sahibini_bekliyor'), dusen: al('dustu'), calisan: al('calisiyor') },
    sayac: { calisan: Number(ozet.calisan) || 0, bekleyen: Number(ozet.sahibini_bekleyen) || 0, toplam: Number(ozet.toplam) || kisiler.length } };
}
function sayacYazi(s) {                                // başlık düğmesinin açıklaması
  if (!s) return 'Ofis';
  return `Ofis: ${s.calisan} çalışıyor` + (s.bekleyen ? `, ${s.bekleyen} seni bekliyor` : '');
}

// Akış olayını kişi haritasına uygular (K değişir). Olay yaklaşık bir ön görünümdür; sayfa hemen ardından anlık görüntüyü yeniden okur.
// Dönüş: {kisi, canlandir: basladi|bitti|dustu|soru|durum|null, yenile, duyuru (ekran okuyucu cümlesi | null), satir ("Son olaylar" | null)}.
function olayUygula(K, o) {
  const r = { kisi: null, canlandir: null, yenile: false, duyuru: null, satir: null, bitti: null };
  if (!o || typeof o !== 'object') return r;
  if (o.tur === 'yenile') { r.yenile = true; return r; }
  const k = K[o.kisi];
  if (!k) { r.yenile = true; return r; }
  r.kisi = k.key;
  const ad = ilkAd(k), gorev = yazi(o.gorev), satir = (ek) => { r.satir = { zaman: o.zaman || '', kisi: k.key, ad, metin: ek }; };
  k.rozet = k.rozet || { soru: 0, dustu: false };
  if (o.tur === 'kosu_basladi') {
    k.durum = 'calisiyor';
    k.is = { gorev: gorev || null, baslik: yazi(o.baslik), adim: gorev === 'sohbet' ? 'sahibiyle sohbet ediyor' : 'çalışıyor', adim_kaynak: 'kosu', basladi: o.zaman || null, sure_sn: 0 };
    r.canlandir = 'basladi'; satir(' başladı: ' + (gorev || 'koşu'));
  } else if (o.tur === 'kosu_bitti') {
    if (k.durum === 'calisiyor') { k.durum = 'bos'; k.is = null; }
    r.canlandir = 'bitti'; r.bitti = gorev || null; satir((o.sonuc === 'iptal' ? ' koşusu iptal edildi: ' : ' bitirdi: ') + (gorev || 'koşu'));
  } else if (o.tur === 'kosu_dustu') {
    k.durum = 'dustu'; k.rozet.dustu = true;
    k.is = { ...(k.is || {}), gorev: gorev || (k.is && k.is.gorev) || null, baslik: (k.is && k.is.baslik) || '', adim: 'koşu düştü' + (o.neden ? ' · ' + yazi(o.neden) : ''), adim_kaynak: 'kosu', sure_sn: null };
    r.canlandir = 'dustu'; r.duyuru = `${ad} koşusu düştü${gorev ? ': ' + gorev : ''}`; satir(' koşusu düştü: ' + (gorev || 'koşu') + (o.neden ? ' (' + yazi(o.neden) + ')' : ''));
  } else if (o.tur === 'soru') {
    k.rozet.soru = (Number(k.rozet.soru) || 0) + 1;
    if (k.durum !== 'calisiyor' && k.durum !== 'duraklatildi') { k.durum = 'sahibini_bekliyor'; k.is = { ...(k.is || {}), gorev: gorev || null, baslik: yazi(o.soru) || (k.is && k.is.baslik) || '', adim: 'kararını bekliyor', adim_kaynak: 'durum', basladi: null, sure_sn: null }; }
    r.canlandir = 'soru'; r.duyuru = `${ad} sana soruyor${gorev ? ': ' + gorev : ''}`; satir(' sana soruyor: ' + (gorev || yazi(o.soru)));
  } else if (o.tur === 'durum') {
    if (o.yeni in DURUM) { k.durum = o.yeni; if (o.yeni === 'bos' || o.yeni === 'duraklatildi' || o.yeni === 'bilinmiyor') k.is = null; }
    r.canlandir = 'durum'; satir(' → ' + (DURUM[o.yeni] || yazi(o.yeni)));
  } else r.yenile = true;                              // tanınmayan olay türü: anlık görüntüyü yeniden oku
  return r;
}
// İmleç: yanıt `sifirla` diyorsa, imleç vermiyorsa ya da imlecin ön eki (servisin açılış kimliği) değiştiyse anlık görüntü baştan okunur.
function imlecIsle(onceki, yanit) {
  const yeni = yanit && typeof yanit.imlec === 'string' ? yanit.imlec : '';
  const onEk = (x) => String(x || '').split('-')[0];
  return { imlec: yeni, sifirla: !!(yanit && yanit.sifirla) || !yeni || (!!onceki && onEk(onceki) !== onEk(yeni)) };
}
const yoklamaAraligi = (hata) => (hata >= 6 ? 30000 : hata >= 3 ? 15000 : 5000);

// Sohbet: iletileri kimliğe göre birleştirir (sıra korunur; yeni gelen sona); sifirla ise gelen liste eskisinin yerini alır.
function iletiBirlestir(mevcut, gelen, sifirla) {
  const liste = sifirla ? [] : (mevcut || []).slice(), yer = new Map(liste.map((m, i) => [m.id, i]));
  for (const m of gelen || []) {
    if (!m || m.id == null) continue;
    if (yer.has(m.id)) liste[yer.get(m.id)] = m; else { yer.set(m.id, liste.length); liste.push(m); }
  }
  return liste;
}
// Sohbet sekmesinin uyarısı (kişi satırından): Engine yok → kapalı; duraklatılmış / günlük koşu sınırı dolu → ileti bekler.
function sohbetUyarisi(k, engineDurum) {
  if (engineDurum === 'hata' || engineDurum === 'kapali') return { tur: 'hata', kapali: true, metin: 'Engine yanıt vermiyor; sohbet şu an kapalı.' };
  if (!k) return null;
  const b = k.bugun || {}, ad = ilkAd(k);
  if (k.durum === 'duraklatildi') return { tur: 'uyari', kapali: false, metin: `${ad} duraklatılmış; iletin o yeniden açılınca işlenir.` };
  if (b.sinir && b.kosu >= b.sinir) return { tur: 'uyari', kapali: false, metin: `${ad} bugün ${b.kosu}/${b.sinir} koşu yaptı; iletin yarın işlenir.` };
  return null;
}
// Gönderim / okuma hatası → gösterilecek satır. geriAl: metin yazı alanına geri konur (balon kaldırılır); değilse balon kırmızı kalır.
function sohbetHatasi(j, durum) {
  const kod = j && j.kod, neden = yazi(j && j.neden), ayrinti = yazi(j && j.ayrinti);
  if (durum === 429 || kod === 'hiz') return { tur: 'hiz', geriAl: true, metin: /sınırı doldu/.test(ayrinti) ? 'Çok hızlı, biraz bekle: ileti sınırı doldu (5 dakikada en çok 20 ileti).' : 'Çok hızlı, biraz bekle.' };
  if (durum === 403) return { tur: 'kapi', geriAl: false, metin: 'Sohbet yalnız sahibinin oturumuyla açılır' + (neden ? ' (' + neden + ').' : '.') };
  if (kod === 'servis_yok' || (j && j.erisim === false) || durum >= 500 || !durum) return { tur: 'servis', geriAl: false, metin: neden || 'Ofis servisine ulaşılamıyor.' };
  if (kod === 'ajan_yok' || durum === 404) return { tur: 'ajan', geriAl: false, metin: neden || 'Bu ajan bulunamadı.' };
  return { tur: 'diger', geriAl: false, metin: neden || 'Gönderilemedi.' };
}
// Adres çubuğu: "#ofis", "#ofis/sema", "#ofis/liste", "#ofis/ajan/emre", "#ofis/ajan/emre/sohbet"; başka pencerenin adresi → null.
function rotaCoz(hash) {
  const m = /^#ofis(?:\/(sema|liste)|\/ajan\/([a-z0-9][a-z0-9._-]{0,39})(\/sohbet)?)?$/.exec(hash || '');
  return m ? { gorunum: m[1] || null, ajan: m[2] || null, sekme: m[3] ? 'sohbet' : 'durum' } : null;
}
function rotaYaz(g) { return '#ofis' + (g.ajan ? '/ajan/' + g.ajan + (g.sekme === 'sohbet' ? '/sohbet' : '') : g.gorunum && g.gorunum !== 'ofis' ? '/' + g.gorunum : ''); }

// Proaktif uyarılar (1. faz): dikkat şeridi, başlık cümlesi, masa üstü kartı. Yalnız anlık görüntüdeki alanlar: durum, is.{gorev, baslik, adim, basladi, sure_sn}.
const TAKILI_SN = 45 * 60, DIKKAT_EN_COK = 5, KART_METIN = 140;
function kirp(s, n) { s = yazi(s).replace(/\s+/g, ' ').trim(); return s.length > n ? s.slice(0, n - 1).trimEnd() + '…' : s; }
function isYazi(is) { return !is ? '' : is.gorev === 'sohbet' ? 'sohbet' : [yazi(is.gorev), yazi(is.baslik)].filter(Boolean).join(' · '); }
// Anlık görüntüde düşme nedeni ayrı alan değildir: servis ve olayUygula onu işin adımına "koşu düştü · <neden>" diye yazar.
function dusmeNedeni(k) { const m = /^koşu düştü · (.+)$/.exec(yazi(k && k.is && k.is.adim).trim()); return m ? m[1] : ''; }
// Engine nedeni ham (çoğu İngilizce, "diğer: " önekli) gelir. Bilinenleri Türkçeleştirir; yeniden atama iptali arıza değildir (bilgi: gri satır).
const NEDEN_CEVIRI = [[/before issue reassignment|reassign/i, 'iş başka ajana devredildi', true], [/cancel+ed|aborted/i, 'iptal edildi', true],
  [/rate.?limit|usage limit|weekly limit|quota/i, 'abonelik sınırı'], [/time.?out|timed out/i, 'zaman aşımı'], [/network|connection|econn/i, 'bağlantı hatası'], [/provider|upstream|bad gateway|50[234]/i, 'sağlayıcı beklenmedik yanıt verdi']];
function nedenCoz(n) {
  const ham = yazi(n).replace(/^diğer:\s*/i, '').trim(), b = NEDEN_CEVIRI.find(([d]) => d.test(ham));
  if (b) return { metin: b[1], bilgi: Boolean(b[2]) };
  // Tanınmayan neden Türkçe harf taşımıyorsa (çoğu sağlayıcı iletisi İngilizce) ham metin gösterilmez; Türkçe neden olduğu gibi kalır.
  return { metin: !ham ? '' : /[çğıöşüÇĞİÖŞÜ]/.test(ham) ? kirp(ham, 60) : 'beklenmeyen hata', bilgi: false };
}
// Şerit satırları: seni bekleyen (kişi başına) > düşen (aynı nedendekiler tek satır) > takılı (≥ 45 dk aynı işte, uzundan kısaya).
// En çok 5 satır; fazlası son satırda "+n uyarı daha" (düğmesiz). Satır: {tur, anahtarlar, metin, ek}.
function dikkatSatirlari(kisiler, sunucuSimdi) {
  const l = (Array.isArray(kisiler) ? kisiler : []).filter((k) => k && k.key), satirlar = [], neden = new Map(), takili = [];
  for (const k of l) {
    if (k.durum === 'sahibini_bekliyor') satirlar.push({ tur: 'bekleyen', anahtarlar: [k.key], metin: `${ilkAd(k)} kararınızı bekliyor`, ek: isYazi(k.is) });
    else if (k.durum === 'dustu') { const n = nedenCoz(dusmeNedeni(k)), a = (n.bilgi ? '1' : '0') + n.metin; if (!neden.has(a)) neden.set(a, [n, []]); neden.get(a)[1].push(k); }
    else if (k.durum === 'calisiyor') { const sn = sureHesapla(k.is, sunucuSimdi); if (sn != null && sn >= TAKILI_SN) takili.push([sn, k]); }
  }
  const bilgi = [];
  for (const [n, g] of neden.values()) {
    const ek = g.length === 1 ? isYazi(g[0].is) : g.map(ilkAd).join(', '), kim = g.length === 1 ? ilkAd(g[0]) : `${g.length} ajan`;
    if (n.bilgi) bilgi.push({ tur: 'bilgi', anahtarlar: g.map((k) => k.key), metin: `${kim}: ${n.metin}`, ek });
    else satirlar.push({ tur: 'dusen', anahtarlar: g.map((k) => k.key),
      metin: (g.length === 1 ? `${kim} koşusu düştü` : `${g.length} ajanın koşusu düştü`) + (n.metin ? ': ' + n.metin : ''), ek });
  }
  for (const [sn, k] of takili.sort((a, b) => b[0] - a[0])) satirlar.push({ tur: 'takili', anahtarlar: [k.key], metin: `${ilkAd(k)} ${sureYazi(sn)} aynı işte`, ek: isYazi(k.is) });
  satirlar.push(...bilgi);
  if (satirlar.length <= DIKKAT_EN_COK) return satirlar;
  const kalan = satirlar.length - DIKKAT_EN_COK + 1;
  return [...satirlar.slice(0, DIKKAT_EN_COK - 1), { tur: 'diger', anahtarlar: [], metin: `+${kalan} uyarı daha`, ek: '' }];
}
function bekleyenCumlesi(n, adlar) {                   // "<ajan> bir kararınızı bekliyor" | "3 ajan kararınızı bekliyor" | ''
  n = Number(n) || 0;
  if (n <= 0) return '';
  return n === 1 && Array.isArray(adlar) && adlar.length === 1 ? `${adlar[0]} bir kararınızı bekliyor` : `${n} ajan kararınızı bekliyor`;
}
function baslikYazi(s, adlar) {                        // başlık düğmesinin title / aria-label'ı
  const c = s ? bekleyenCumlesi(s.bekleyen, adlar) : '';
  return c ? `Ofis: ${s.calisan} çalışıyor. ${c}` : sayacYazi(s);
}
// Masa üstü kartı: ad, durum, iş, süre (yalnız çalışanda), son cümle (işin adımı; yoksa son olay), en çok 140 karakter.
function masaKarti(k, sunucuSimdi, sonOlay) {
  const d = k && Object.hasOwn(DURUM, k.durum) ? k.durum : 'bilinmiyor', sn = d === 'calisiyor' ? sureHesapla(k.is, sunucuSimdi) : null;
  return { ad: yazi(k && (k.ad || k.key)), durum: DURUM[d], is: isYazi(k && k.is), sure: sn == null ? '' : sureYazi(sn), son: kirp((k && k.is && k.is.adim) || sonOlay, KART_METIN) };
}
// Kartın yeri: hedefin üstünde ortalı; üstte yer yoksa altında; ekran kenarından en az 8 px içeride.
function ipucuYeri(r, en, boy, ekranEn, ekranBoy) {
  const b = 8, sinirla = (v, a, z) => Math.max(a, Math.min(v, z));
  const x = sinirla(r.left + r.width / 2 - en / 2, b, ekranEn - en - b);
  let y = r.top - boy - 6, alt = false;
  if (y < b) { y = r.top + r.height + 6; alt = true; }
  return { x: Math.round(x), y: Math.round(sinirla(y, b, ekranBoy - boy - b)), alt };
}
// OF-SAF-SON
export { DURUM, HAPLAR, ilkAd, basHarf, duzAd, sureYazi, saatYazi, binlik, sureHesapla, sahnePlani, sahneDurumRengi, etiketMetni,
  ozetSay, gorunumModeli, sayacYazi, olayUygula, imlecIsle, yoklamaAraligi, iletiBirlestir, sohbetUyarisi, sohbetHatasi, rotaCoz, rotaYaz,
  kirp, dusmeNedeni, dikkatSatirlari, bekleyenCumlesi, baslikYazi, masaKarti, ipucuYeri };

// ---------- DOM yardımcıları (bütün veri metni textContent ile basılır) ----------
const MASA = document.documentElement.dataset.masa === '1';
const YAZ = { 'Content-Type': 'application/json', 'X-Maestro-Posta': '1' };
const ORTAK_KAPALI = 'Ortak bu kurulumda bağlı değil; isteğe bağlıdır.';   // panel yanıtında kapali: true (arıza değil): rozet sakin, yoklama yok
const durgun = () => matchMedia('(prefers-reduced-motion:reduce)').matches;
const telefon = () => matchMedia('(max-width:820px)').matches;
const renk = (d) => 'var(' + sahneDurumRengi(d) + ')';
function h(etiket, oz, ...cocuk) {
  const e = document.createElement(etiket);
  for (const [a, d] of Object.entries(oz || {})) {
    if (d == null || d === false) continue;
    if (a === 'class') e.className = d; else if (a === 'on') for (const [o, f] of Object.entries(d)) e.addEventListener(o, f);
    else if (a === 'style') e.style.cssText = d; else e.setAttribute(a, d === true ? '' : d);
  }
  for (const c of cocuk.flat()) if (c != null && c !== false) e.append(c.nodeType ? c : document.createTextNode(String(c)));
  return e;
}
function yuz(k, sinif) {                               // portre: baş harfler hep altta; resim gelmezse ya da servis nötr silueti (küçük görsel) döndürürse baş harfler kalır
  const kutu = h('span', { class: sinif + ' of-yuz-kutu', 'aria-hidden': 'true' }, basHarf(k));
  if (/^https:\/\//.test(k.avatar_url || '')) {
    const g = new Image(); g.alt = ''; g.decoding = 'async'; g.referrerPolicy = 'no-referrer'; g.draggable = false;
    g.addEventListener('error', () => g.remove());
    g.addEventListener('load', () => { if (g.naturalWidth < PORTRE_EN_AZ) g.remove(); });
    g.src = k.avatar_url; kutu.append(g);
  }
  return kutu;
}
function bag(metin, adres, sinif) {                    // yalnız https bağlantı; değilse düz metin
  if (!/^https:\/\//.test(adres || '')) return h('span', { class: sinif }, metin);
  return h('a', { class: sinif, href: adres, target: '_blank', rel: 'noopener noreferrer' }, metin + ' ↗');
}
async function istek(yol, govde) {
  let r = null, j = {};
  try {
    r = await fetch(yol, { method: govde ? 'POST' : 'GET', credentials: 'same-origin', cache: 'no-store', headers: govde ? YAZ : {}, body: govde ? JSON.stringify(govde) : undefined });
    j = await r.json().catch(() => ({}));
  } catch { return { tamam: false, erisim: false, http: 0, neden: 'Panele ulaşılamadı; bağlantıyı denetle.' }; }
  return r.ok && j.tamam !== false ? { ...j, tamam: true, http: r.status } : { ...j, tamam: false, http: r.status, neden: j.neden || ('HTTP ' + r.status) };
}

// ---------- durum ----------
const D = { v: null, K: {}, imlec: '', fark: 0, sonTam: 0, sonBasari: 0, hata: 0, baglanti: 'bekliyor', neden: '', olaylar: [], arka: null, arkaHata: false };
const G = { gorunum: 'ofis', secili: null, sekme: 'durum', suzgec: null, kart: null, kartKimin: null, gecici: new Map(), imza: {}, canli: 0 };
const S = { ajan: null, mesajlar: [], bekleyen: [], imlec: null, yaziyor: false, uyanma: 0, durum: 'bos', neden: '', not: null, dugum: new Map(), sayac: 0 };
const Z = { akis: 0, kart: 0, sohbet: 0, saniye: 0, tur: 0 };
const sunucuSimdi = () => Date.now() - D.fark;
const acik = () => pencere.open;
const etkin = () => pencere.open && !document.hidden;

// ---------- başlık düğmesi (Onaylar'ın yanında): Ofis + çalışan sayısı (+ seni bekleyen) ----------
const dugme = h('button', { class: 'kisayol ag-dugme of-dugme', type: 'button', id: 'ofisAc' });
dugme.innerHTML = '<svg class="of-ikon" viewBox="0 0 24 24" width="16" height="16" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3 21 7.5 12 12 3 7.5z"/><path d="M3 12.5 12 17l9-4.500M3 17l9 4.500 9-4.500"/></svg>';
const rozetC = h('span', { class: 'ag-rozet' }, '–'), rozetB = h('span', { class: 'ag-rozet', 'data-durum': 'bekleyen', hidden: true });
dugme.append(h('span', { class: 'ag-yazi' }, 'Ofis'), rozetC, rozetB);
function dugmeCiz() {
  const sy = D.v ? gorunumModeli(D.v).sayac : D.arka;
  const yok = !sy && (D.arkaHata || D.baglanti === 'yok');
  rozetC.textContent = sy ? String(sy.calisan) : yok ? '!' : '–';
  rozetC.dataset.durum = sy ? (sy.calisan > 0 ? 'calisan' : 'sifir') : yok ? 'yok' : 'sifir';
  rozetB.hidden = !(sy && sy.bekleyen > 0); rozetB.textContent = sy ? String(sy.bekleyen) : '';
  const adlar = D.v ? gorunumModeli(D.v).gruplar.bekleyen.map(ilkAd) : [];
  const t = sy ? baslikYazi(sy, adlar) : yok ? 'Ofis: servis yanıt vermiyor' : D.baglanti === 'kapali' ? 'Ofis: Ortak bağlı değil' : 'Ofis';
  dugme.title = t; dugme.setAttribute('aria-label', t);
}

// ---------- pencere iskeleti ----------
const pencere = h('dialog', { class: 'of-pencere', 'aria-labelledby': 'ofBaslik' });
const E = {};
E.baslik = h('h2', { id: 'ofBaslik', tabindex: '-1' }, 'Ofis');
E.canliYazi = h('span', null, 'bağlanıyor');
E.canli = h('span', { class: 'of-canli', title: 'Pencere açıkken 5 saniyede bir yenilenir', 'data-durum': 'bayat' }, h('i'), E.canliYazi);
E.ozet = h('div', { class: 'of-ozet', role: 'group', 'aria-label': 'Durum özeti (süzmek için seç)' });
E.gorunum = h('div', { class: 'of-gorunum', role: 'tablist', 'aria-label': 'Görünüm' },
  [['ofis', 'Ofis'], ['sema', 'Şema'], ['liste', 'Liste']].map(([g, ad]) => h('button', { type: 'button', role: 'tab', 'data-g': g, 'aria-selected': String(g === 'ofis'), on: { click: () => gorunumSec(g) } }, ad)));
E.kapat = h('button', { class: 'of-kapat', type: 'button', 'aria-label': 'Ofis penceresini kapat', title: 'Kapat', on: { click: () => pencere.close() } }, '×');
E.bantYazi = h('span');
E.bant = h('div', { class: 'of-bant', role: 'status', hidden: true }, E.bantYazi, h('button', { type: 'button', on: { click: () => { D.sonTam = 0; tamOku(true); } } }, 'Yeniden dene'));
const karma = h('div', { class: 'of-karma' });
E.sema = h('div', { class: 'of-sema', 'aria-label': 'Organizasyon şeması' });
E.liste = h('div', { class: 'of-liste' });
E.bos = h('div', { class: 'of-yukleniyor' }, 'yükleniyor…');
E.sahne = h('div', { class: 'of-sahne', role: 'main' }, E.bos, karma, E.sema, E.liste);
E.ozetler = h('div', { class: 'of-ozetler' });
E.kart = h('section', { class: 'of-kart', 'aria-live': 'polite' });
E.yan = h('div', { class: 'of-yan', role: 'complementary', 'aria-label': 'Ayrıntı' }, E.ozetler, E.kart);
E.duyuru = h('div', { class: 'of-gizli', role: 'status', 'aria-live': 'polite' });
E.dikkat = h('div', { class: 'of-dikkat', role: 'region', 'aria-label': 'Dikkat gerektirenler', hidden: true });
E.ipucu = h('div', { class: 'of-ipucu', id: 'ofIpucu', role: 'tooltip', hidden: true });
E.sayfa = h('div', { class: 'of-sayfa', 'data-gorunum': 'ofis' }, h('div', { class: 'of-ust' }, E.baslik, E.canli, E.ozet, E.gorunum, E.kapat), E.dikkat, E.bant, h('div', { class: 'of-govde' }, E.sahne, E.yan), E.ipucu);
pencere.append(E.sayfa, E.duyuru);

const sahne = { imza: '', plan: null, masalar: new Map(), hatlar: [], saat: 0, sonKare: -Infinity, hizliSon: 0 };
function sahneKur(plan) {
  const odak = karma.contains(document.activeElement) && document.activeElement.dataset.ajan;
  const tuval = () => h('canvas', { width: plan.en, height: plan.boy, 'aria-hidden': 'true' });
  const zemin = tuval(), ag = tuval();
  sahne.zemin = zemin.getContext('2d');
  sahne.plan = plan; sahne.ag = ag.getContext('2d'); sahne.masalar.clear();
  const kat = document.createDocumentFragment();
  kat.append(zemin, ag);
  for (const oda of plan.odalar) {
    const grup = h('section', { 'aria-label': oda.ad });
    grup.append(h('h3', { style: `left:${oda.x + 12}px;top:${oda.y + 8}px;width:${oda.en - 24}px` }, oda.ad + ' · ' + oda.koltuklar.length));
    for (const yer of oda.koltuklar) {
      const key = yer.key, m = h('button', { type: 'button', class: 'of-koltuk', 'data-ajan': key,
        style: `left:${yer.x}px;top:${yer.y}px;width:${yer.en}px`, on: { click: e => koltukTik(key, e),
          pointerenter: e => { if (e.pointerType === 'mouse') ipucuGoster(key); },
          pointerleave: e => { if (e.pointerType === 'mouse' && I.key === key && !e.currentTarget.matches(':focus-visible')) ipucuGizle(); },
          focus: e => { if (e.currentTarget.matches(':focus-visible')) ipucuGoster(key); }, blur: () => { if (I.key === key) ipucuGizle(); },
          pointerdown: e => basBasla(key, e), pointerup: basBitir, pointercancel: basBitir, contextmenu: e => { if (I.dokunma) e.preventDefault(); } } });
      const ad = h('b'), durum = h('small'), is = h('small'), sure = h('span', { class: 'of-sayi' });
      m.append(ad, durum, h('span', { class: 'of-koltuk-is' }, is, sure));
      sahne.masalar.set(key, { m, ad, durum, is, sure, yer, oda, portre: null });
      grup.append(m);
    }
    kat.append(grup);
  }
  karma.style.height = plan.boy + 'px';
  karma.replaceChildren(kat);
  if (odak && sahne.masalar.has(odak)) sahne.masalar.get(odak).m.focus({ preventScroll: true });
}
function sahneZemini() {
  const c = sahne.zemin, stil = getComputedStyle(pencere);
  const renkAl = ad => stil.getPropertyValue(ad).trim();
  sahne.renkler = Object.fromEntries(Object.keys(DURUM).map(d => [d, renkAl(sahneDurumRengi(d))]));
  if (!c) return;
  for (const oda of sahne.plan.odalar) {
    c.fillStyle = renkAl('--yuzey-0'); c.fillRect(oda.x, oda.y, oda.en, oda.boy);
    c.strokeStyle = renkAl('--cizgi-2'); c.strokeRect(oda.x + .5, oda.y + .5, oda.en - 1, oda.boy - 1);
    c.fillStyle = renkAl('--yuzey-2');
    for (const yer of oda.koltuklar) c.fillRect(yer.x - yer.en / 2, yer.y + 88, yer.en, 4);
  }
}
function sahneGuncelle() {
  if (!D.v || !etkin() || G.gorunum !== 'ofis' || !karma.clientWidth) return;
  const bolumler = (D.v.bolumler || []).filter(Boolean).map(b => ({ ...b, kisiler: (b.kisiler || []).filter(key => Object.hasOwn(D.K, key)) }));
  const imza = JSON.stringify([karma.clientWidth, bolumler.map(b => [b.id, b.ad, b.kisiler])]);
  const yerDegisti = imza !== sahne.imza, tema = document.documentElement.dataset.tema;
  if (yerDegisti) { sahne.imza = imza; sahneKur(sahnePlani(bolumler, karma.clientWidth)); }
  if (yerDegisti || sahne.tema !== tema) { sahne.tema = tema; sahneZemini(); }
  const metin = (e, y) => { if (e.textContent !== y) e.textContent = y; };
  const oz = (e, a, v) => { if (e.getAttribute(a) !== v) e.setAttribute(a, v); };
  const hatlar = [], ingilizce = document.documentElement.lang.startsWith('en');
  const durumEn = { bos: 'Idle', calisiyor: 'Working', bekliyor: 'Waiting', sahibini_bekliyor: 'Needs you', dustu: 'Run failed', duraklatildi: 'Paused', bilinmiyor: 'Unknown' };
  const simdi = sunucuSimdi();
  for (const [key, masa] of sahne.masalar) {
    const k = D.K[key], d = Object.hasOwn(DURUM, k.durum) ? k.durum : 'bilinmiyor', secili = key === G.secili;
    const { m, yer, oda } = masa;
    const portre = JSON.stringify([k.avatar_url, basHarf(k)]);
    if (masa.portre !== portre) {
      const yeni = yuz(k, 'of-koltuk-yuz');
      if (masa.yuz) masa.yuz.replaceWith(yeni); else m.prepend(yeni);
      masa.portre = portre; masa.yuz = yeni;
    }
    const etiket = etiketMetni(k, 1, simdi, G.gecici.get(key), Date.now());
    const durum = ingilizce ? durumEn[d] : DURUM[d], rozet = k.rozet || {};
    const ek = d === 'calisiyor' ? [rozet.soru > 0 && '?', rozet.dustu && '!'].filter(Boolean).join(' ') : '';
    const aciklama = d === 'calisiyor' ? [
      rozet.soru > 0 && (ingilizce ? 'Has an open question for you' : 'Sana açık sorusu var'),
      rozet.dustu && (ingilizce ? 'Has a failed run' : 'Düşen koşusu var')
    ].filter(Boolean).join(' · ') : '';
    metin(masa.ad, ilkAd(k)); metin(masa.durum, [durum, ek].filter(Boolean).join(' · '));
    metin(masa.is, etiket?.ana || '');
    metin(masa.sure, etiket?.sure || '');
    if (etiket?.sure) oz(masa.sure, 'data-sure', key); else masa.sure.removeAttribute('data-sure');
    const bilgi = [k.ad || key, k.unvan, durum, aciklama, k.is?.gorev, k.is?.baslik].filter(Boolean).join(' · ');
    oz(m, 'aria-label', bilgi); oz(m, 'aria-pressed', String(secili));   // title yok: üstteki kart onun yerini alır
    if (m.dataset.durum !== d) { m.dataset.durum = d; m.style.setProperty('--r', renk(d)); }
    m.toggleAttribute('data-yonetici', !!k.yonetici);
    m.classList.toggle('of-soluk', !!G.suzgec && d !== G.suzgec);
    if (secili || d === 'calisiyor' || d === 'sahibini_bekliyor' || d === 'dustu')
      hatlar.push({ yer, oda, renk: sahne.renkler[d], calisiyor: d === 'calisiyor' });
  }
  sahne.hatlar = hatlar;
  sahneZamanla();
  if (I.key) ipucuCiz();
}

// ---------- masa üstü kartı: fare üstüne gelince / klavye odağında; dokunmatikte ilk dokunuş (ya da uzun basma) gösterir, ikincisi açar ----------
const I = { key: null, dokunulan: null, dokunma: false, yut: false, saat: 0 };
function ipucuGoster(key) {                            // kart başka masaya geçerken eski masanın açıklama bağı kalkar (tek masa ofIpucu'ya bağlı)
  if (I.key && I.key !== key) sahne.masalar.get(I.key)?.m.removeAttribute('aria-describedby');
  I.key = key; ipucuCiz();
}
function ipucuGizle() {
  if (I.key) sahne.masalar.get(I.key)?.m.removeAttribute('aria-describedby');
  I.key = null; I.dokunulan = null; E.ipucu.hidden = true;
}
function ipucuCiz() {
  const k = D.K[I.key], masa = sahne.masalar.get(I.key);
  if (!k || !masa || !masa.m.isConnected || G.gorunum !== 'ofis' || !acik()) { ipucuGizle(); return; }
  const son = D.olaylar.find((o) => o.kisi === I.key), t = masaKarti(k, sunucuSimdi(), son ? son.ad + son.metin : '');
  E.ipucu.style.setProperty('--r', renk(k.durum));
  E.ipucu.replaceChildren(h('b', null, t.ad), h('span', { class: 'of-ipucu-durum' }, h('i'), t.durum, t.sure ? [' · ', h('span', { class: 'of-sayi', 'data-sure': k.key }, t.sure)] : null),
    t.is ? h('p', null, t.is) : null, t.son ? h('p', { class: 'of-ipucu-son' }, t.son) : null);
  E.ipucu.hidden = false;
  masa.m.setAttribute('aria-describedby', 'ofIpucu');
  const y = ipucuYeri(masa.m.getBoundingClientRect(), E.ipucu.offsetWidth, E.ipucu.offsetHeight, innerWidth, innerHeight);
  E.ipucu.style.transform = `translate(${y.x}px,${y.y}px)`;
}
function basBasla(key, e) {
  I.dokunma = e.pointerType !== 'mouse'; clearTimeout(I.saat);
  if (I.dokunma) I.saat = setTimeout(() => { I.yut = true; ipucuGoster(key); I.dokunulan = key; }, 450);
}
function basBitir() { clearTimeout(I.saat); }
function koltukTik(key, e) {
  if (I.dokunma && e.detail > 0) {                     // klavyeyle tıklama (detail 0) hep açar
    if (I.yut) { I.yut = false; return; }              // uzun basmanın bırakılışı açmaz
    if (I.dokunulan !== key) { ipucuGoster(key); I.dokunulan = key; return; }
  }
  ipucuGizle(); kartiAc(key, e.currentTarget);
}
pencere.addEventListener('scroll', ipucuGizle, { capture: true, passive: true });
pencere.addEventListener('pointerdown', (e) => { if (I.key && !e.target.closest('.of-koltuk')) ipucuGizle(); }, true);
function sahneZamanla() {
  clearTimeout(sahne.saat);
  if (!sahne.ag || !etkin() || G.gorunum !== 'ofis' || (telefon() && G.secili)) return;
  const an = performance.now(), aralik = an < sahne.hizliSon ? 1000 / 30 : 1000 / 12;
  sahne.saat = setTimeout(sahneCiz, Math.max(0, Math.ceil(sahne.sonKare + aralik - an)));
}
function sahneCiz() {
  if (!etkin() || G.gorunum !== 'ofis' || (telefon() && G.secili)) return;
  const an = performance.now(), c = sahne.ag, hareket = !durgun();
  sahne.sonKare = an;
  c.clearRect(0, 0, sahne.plan.en, sahne.plan.boy);
  let canli = 0;
  for (const { yer, oda, renk: boya, calisiyor } of sahne.hatlar) {
    const x = oda.x + 5, y = yer.y + 92;
    c.strokeStyle = boya; c.globalAlpha = .45;
    c.beginPath(); c.moveTo(x, oda.y + 28); c.lineTo(x, y); c.lineTo(yer.x, y); c.stroke();
    if (hareket && calisiyor && canli < CANLI_MASA) {
      canli++;
      c.globalAlpha = .9; c.fillStyle = boya;
      c.fillRect(x + ((an / 1800 + canli / CANLI_MASA) % 1) * (yer.x - x), y - 1, 3, 3);
    }
  }
  c.globalAlpha = 1;
  if (canli) sahneZamanla();
}
new ResizeObserver(() => {
  if (karma.clientWidth !== sahne.plan?.en) sahneGuncelle();
}).observe(karma);
addEventListener('tema', sahneGuncelle);
matchMedia('(prefers-reduced-motion:reduce)').addEventListener('change', sahneZamanla);

function isaretle() {
  sahneGuncelle();
  for (const d of E.sema.querySelectorAll('.of-dugum')) d.setAttribute('aria-pressed', String(d.dataset.ajan === G.secili));
  for (const t of E.liste.querySelectorAll('tbody tr')) t.setAttribute('aria-selected', String(t.dataset.ajan === G.secili));
}
function canlandir(r) {
  if (!r.kisi) return;
  if (r.canlandir === 'bitti' && r.bitti) {
    const etiket = { ana: '✓ ' + r.bitti, bitis: Date.now() + 4000 };
    G.gecici.set(r.kisi, etiket);
    setTimeout(() => {
      if (G.gecici.get(r.kisi) !== etiket) return;
      G.gecici.delete(r.kisi);
      sahneGuncelle();
    }, 4000);
  }
  if (durgun()) return;
  if (G.gorunum === 'ofis') { sahne.hizliSon = performance.now() + 1200; sahneGuncelle(); }
  if (r.canlandir === 'soru') { const hap = E.ozet.querySelector('[data-d=sahibini_bekliyor]'); if (hap) { hap.classList.remove('of-parla'); void hap.offsetWidth; hap.classList.add('of-parla'); } }
}

// ---------- üst şerit ve yan sütun ----------
function ustCiz() {
  const g = D.v ? gorunumModeli(D.v) : null;
  const durum = D.baglanti === 'yok' ? 'yok' : !D.v || (D.v.engine && D.v.engine.durum !== 'tamam') ? 'bayat' : 'tamam';
  E.canli.dataset.durum = durum;
  E.canliYazi.textContent = D.baglanti === 'yok' ? 'bağlantı yok, yeniden deneniyor' : D.baglanti === 'kapali' ? 'bağlı değil' : D.sonBasari ? 'canlı · ' + saatYazi(new Date(D.sonBasari).toISOString()) : 'bağlanıyor';
  if (!g) return;
  const imza = JSON.stringify([g.haplar, g.uyarilar, G.suzgec]);
  if (G.imza.ust !== imza) {
    G.imza.ust = imza;
    E.ozet.replaceChildren(...g.haplar.map((x) => h('button', { class: 'of-hap', type: 'button', 'data-d': x.d, style: '--r:' + renk(x.d), 'aria-pressed': String(G.suzgec === x.d),
      on: { click: () => { G.suzgec = G.suzgec === x.d ? null : x.d; ustCiz(); isaretle(); } } }, h('i'), x.ad, h('b', { class: 'of-sayi' }, String(x.n)))),
    ...g.uyarilar.map((u) => h('span', { class: 'of-hap of-uyari', role: 'status', 'data-tur': u.tur }, '⚠ ' + u.metin)));
  }
  dikkatCiz();
  E.bant.hidden = !g.kapali; E.bantYazi.textContent = g.kapali ? g.engineMetin + ' Masalar son bilinen hâliyle gösterilmiyor; sohbet kapalı.' : '';
}
function dikkatCiz() {                                 // hapların altındaki ince şerit; yalnız dikkat gerektiren durum varsa görünür
  const l = dikkatSatirlari(D.v && D.v.kisiler, sunucuSimdi()), imza = JSON.stringify(l);
  if (G.imza.dikkat === imza) return;
  G.imza.dikkat = imza;
  E.dikkat.hidden = !l.length;
  E.dikkat.replaceChildren(...l.map((s) => {
    const key = s.anahtarlar[0], k = key && D.K[key];
    return h('div', { class: 'of-dikkat-satir', 'data-tur': s.tur }, h('i', { 'aria-hidden': 'true' }), h('span', { class: 'of-dikkat-metin' }, h('b', null, s.metin), s.ek ? h('span', null, s.ek) : null),
      k ? h('button', { type: 'button', 'data-ajan': key, 'aria-label': ilkAd(k) + ' kartını aç', on: { click: (e) => kartiAc(key, e.currentTarget) } }, 'Aç') : null);
  }));
}
function satir(k, alt, sag, sureli) {
  return h('button', { class: 'of-satir', type: 'button', 'data-ajan': k.key, style: '--r:' + renk(k.durum), on: { click: e => kartiAc(k.key, e.currentTarget) } }, yuz(k, 'of-y'),
    h('span', { class: 'of-m' }, h('b', null, ilkAd(k) + (k.is && k.is.gorev ? ' · ' + k.is.gorev : '')), h('span', null, alt || '')), h('span', { class: 'of-z of-sayi', 'data-sure': sureli ? k.key : null }, sag || ''));
}
function yanCiz() {
  if (!D.v) return;
  const g = gorunumModeli(D.v).gruplar, simdi = sunucuSimdi();
  const imza = JSON.stringify([['bekleyen', 'dusen', 'calisan'].map((a) => g[a].map((k) => [k.key, k.is && k.is.gorev, k.is && k.is.baslik, k.is && k.is.adim])), D.olaylar.length && D.olaylar[0]]);
  if (G.imza.yan === imza) return;
  G.imza.yan = imza;
  const blok = (baslik, l, altf, sagf, sureli) => (l.length ? h('div', { class: 'of-blok' }, h('h3', null, baslik + ' · ' + l.length), l.map((k) => satir(k, altf(k), sagf(k), sureli))) : null);
  E.ozetler.replaceChildren(...[
    blok('Seni bekleyenler', g.bekleyen, (k) => (k.is && k.is.baslik) || 'kararını bekliyor', () => 'karar'),
    blok('Düşen koşular', g.dusen, (k) => (k.is && k.is.adim) || 'koşu düştü', (k) => saatYazi(k.is && k.is.basladi)),
    blok('Şu an çalışanlar', g.calisan, (k) => (k.is && k.is.baslik) || '', (k) => sureYazi(sureHesapla(k.is, simdi)), true),
    g.calisan.length ? null : h('div', { class: 'of-blok' }, h('h3', null, 'Şu an çalışanlar'), h('p', { class: 'of-bos-not' }, 'Şu an çalışan yok. Bekleyen iş olan ajanlar uyandığında burada görünür.')),
    h('div', { class: 'of-blok' }, h('h3', null, 'Son olaylar'), D.olaylar.length
      ? h('ul', { class: 'of-akis' }, D.olaylar.map((o) => h('li', null, h('time', null, saatYazi(o.zaman)), h('span', null, h('b', null, o.ad), o.metin))))
      : h('p', { class: 'of-bos-not' }, 'Henüz olay yok. Pencere açıkken başlayan, biten ve düşen koşular burada birikir.')),
  ].filter(Boolean));
}

// ---------- şema ve liste ----------
function semaCiz() {
  if (!D.v || G.gorunum !== 'sema') return;
  const kisiler = D.v.kisiler, imza = JSON.stringify(kisiler.map((k) => [k.key, k.amir, k.durum, k.is && k.is.gorev]));
  if (G.imza.sema === imza) return;
  G.imza.sema = imza;
  const alt = (a) => kisiler.filter((k) => k.amir === a).sort((x, y) => Number(!!y.yonetici) - Number(!!x.yonetici));
  const dugum = (k) => h('button', { class: 'of-dugum', type: 'button', 'data-ajan': k.key, style: '--r:' + renk(k.durum), 'aria-pressed': String(k.key === G.secili), on: { click: e => kartiAc(k.key, e.currentTarget) } }, yuz(k, 'of-y'),
    h('span', null, h('b', null, duzAd(k)), h('span', null, (DURUM[k.durum] || DURUM.bilinmiyor) + (k.is && k.is.gorev ? ' · ' + k.is.gorev : ''))));
  const gorulen = new Set();
  const dal = (k, derinlik) => { gorulen.add(k.key); const c = alt(k.key).filter((x) => !gorulen.has(x.key)); return h('li', null, dugum(k), c.length ? h('ul', { class: derinlik >= 1 ? 'of-dik' : '' }, c.map((x) => dal(x, derinlik + 1))) : null); };
  const kokler = kisiler.filter((k) => !k.amir || !D.K[k.amir]);
  E.sema.replaceChildren(h('ul', null, kokler.map((k) => dal(k, 0))));
}
function listeCiz() {
  if (!D.v || G.gorunum !== 'liste') return;
  const kisiler = D.v.kisiler, imza = JSON.stringify(kisiler.map((k) => [k.key, k.durum, k.is && k.is.gorev, k.is && k.is.baslik, k.bugun]));
  if (G.imza.liste === imza) return;
  G.imza.liste = imza;
  const bolum = Object.fromEntries((D.v.bolumler || []).map((b) => [b.id, b.ad]));
  E.liste.replaceChildren(h('table', null, h('thead', null, h('tr', null, ['Ajan', 'Durum', 'İş', 'Model', 'Bölüm'].map((x) => h('th', { scope: 'col' }, x)), h('th', { class: 'of-sag', scope: 'col' }, 'Bugün'))),
    h('tbody', null, kisiler.map((k) => { const b = k.bugun || {}; return h('tr', { 'data-ajan': k.key, 'aria-selected': String(k.key === G.secili), on: { click: e => kartiAc(k.key, e.currentTarget) } },
      h('td', null, h('button', { type: 'button' }, ilkAd(k))), h('td', null, h('i', { class: 'of-nokta', style: '--r:' + renk(k.durum) }), DURUM[k.durum] || DURUM.bilinmiyor),
      h('td', null, k.is ? (k.is.gorev || '') + ' · ' + (k.is.baslik || '') : '—'), h('td', null, k.model || ''), h('td', null, bolum[k.bolum] || ''),
      h('td', { class: 'of-sag of-sayi' }, (b.kosu || 0) + (b.sinir ? ' / ' + b.sinir : ''))); }))));
}
function gorunumSec(g, sessiz) {
  G.gorunum = ['ofis', 'sema', 'liste'].includes(g) ? g : 'ofis';
  E.sayfa.dataset.gorunum = G.gorunum;
  for (const b of E.gorunum.children) b.setAttribute('aria-selected', String(b.dataset.g === G.gorunum));
  if (G.gorunum === 'ofis') sahneGuncelle(); else { clearTimeout(sahne.saat); ipucuGizle(); }
  semaCiz(); listeCiz();
  if (!sessiz) rotaGuncelle();
}

// ---------- ajan kartı ----------
function kartKur(k) {                                  // iskelet bir kez kurulur; Durum panosu yeniden dolar, sohbet panosu yerinde güncellenir
  E.kart.replaceChildren(); E.kart.style.setProperty('--r', renk(k.durum));
  E.kDurumHap = h('span', { class: 'of-durum-hap' }, h('i'), DURUM[k.durum] || DURUM.bilinmiyor);
  const amir = k.amir ? D.K[k.amir] : null, bolum = (D.v.bolumler || []).find((b) => b.id === k.bolum);
  E.kart.append(h('div', { class: 'of-kart-ust' }, yuz(k, 'of-y'),
    h('div', null, h('h3', null, k.ad || k.key), h('p', null, k.unvan || ''), h('p', null, (bolum ? bolum.ad : '') + (amir ? ' · amiri ' + ilkAd(amir) : '')), E.kDurumHap),
    h('button', { class: 'of-kapat', type: 'button', 'aria-label': 'Kartı kapat', on: { click: () => sec(null) } }, '×')));
  E.kSekmeler = h('div', { class: 'of-sekmeler', role: 'tablist' }, [['durum', 'Durum'], ['sohbet', 'Sohbet']].map(([ad, y]) => h('button', { role: 'tab', type: 'button', 'data-s': ad, on: { click: () => sekmeSec(ad) } }, y)));
  E.pDurum = h('div', { class: 'of-pano', role: 'tabpanel' });
  E.iletiler = h('div', { class: 'of-iletiler', role: 'log', 'aria-label': ilkAd(k) + ' ile sohbet' });
  E.sNot = h('p', { class: 'of-sohbet-not', hidden: true, role: 'status' });
  E.alan = h('textarea', { rows: '1', maxlength: String(METIN_SINIR), placeholder: ilkAd(k) + "'e yaz…", 'aria-label': 'İleti', enterkeyhint: 'send' });
  E.gonder = h('button', { type: 'submit' }, 'Gönder');
  E.sayac = h('small', null);
  const sayacYaz = () => { E.sayac.textContent = `Enter gönderir · Shift+Enter yeni satır · ${E.alan.value.length} / ${METIN_SINIR} · her ileti ajanı uyandırır (bir koşu) · /new Engine'de oturumu sıfırlar`; };
  E.alan.addEventListener('input', sayacYaz); sayacYaz();
  E.alan.addEventListener('keydown', (e) => { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); yolla(); } });
  E.pSohbet = h('div', { class: 'of-pano of-sohbet', role: 'tabpanel' }, E.iletiler, E.sNot, h('form', { class: 'of-yaz', on: { submit: (e) => { e.preventDefault(); yolla(); } } }, E.alan, E.gonder, E.sayac));
  E.kart.append(E.kSekmeler, E.pDurum, E.pSohbet);
}
function durumCiz() {
  const k = D.K[G.secili]; if (!k || !E.pDurum) return;
  const ek = G.kartKimin === k.key && G.kart ? G.kart : null, b = k.bugun || {}, simdi = sunucuSimdi();
  E.kart.style.setProperty('--r', renk(k.durum)); E.kDurumHap.lastChild.textContent = DURUM[k.durum] || DURUM.bilinmiyor;
  const p = [];
  if (k.is) {
    const sn = k.durum === 'calisiyor' ? sureHesapla(k.is, simdi) : null;
    p.push(h('div', { class: 'of-is' }, k.is.gorev && k.is.gorev !== 'sohbet' ? bag(k.is.gorev, k.is.baglanti, 'of-g') : h('span', { class: 'of-g' }, k.is.gorev || ''),
      h('p', { class: 'of-b' }, k.is.baslik || ''), h('p', { class: 'of-a' }, (k.is.adim || '') + (sn != null ? ' · ' : ''), sn != null ? h('span', { class: 'of-sayi', 'data-sure': k.key }, sureYazi(sn)) : null)));
  } else p.push(h('p', { class: 'of-bos-not' }, k.not || 'Şu an üzerinde iş yok.'));
  const oran = b.sinir ? Math.min(100, Math.round(100 * (b.kosu || 0) / b.sinir)) : 0;
  p.push(h('dl', { class: 'of-olcu' },
    h('div', null, h('dt', null, 'Bugün koşu'), h('dd', { class: 'of-sayi' }, String(b.kosu || 0), h('small', null, b.sinir ? ' / ' + b.sinir : '')), h('div', { class: 'of-cubuk' }, h('i', { style: `width:${oran}%`, 'data-dolu': oran >= 80 }))),
    h('div', null, h('dt', null, 'Token'), h('dd', { class: 'of-sayi' }, binlik(b.token))),
    h('div', null, h('dt', null, 'Soru'), h('dd', { class: 'of-sayi' }, String((k.rozet && k.rozet.soru) || 0)))));
  p.push(h('p', { class: 'of-kv' }, 'Model ', h('b', null, k.model || '?'), ' · havuz ', h('b', null, k.havuz || '?'), k.hesap ? [' · hesap ', h('b', null, k.hesap)] : null));
  if (ek && /^https:\/\//.test(ek.baglanti || '')) p.push(h('p', { class: 'of-kv' }, bag("Engine'de aç", ek.baglanti)));
  const sorular = (ek && ek.sorular) || [];
  if (sorular.length) {
    p.push(h('h4', null, 'Sana açık sorular'));
    for (const q of sorular) p.push(h('div', { class: 'of-soru' }, h('b', null, q.gorev || ''), ' ', q.soru || q.baslik || '', h('small', null, 'Karar Onaylar penceresinde ya da Slack kartında verilir; burada yalnız gösterilir.')));
  }
  const gorevler = ek ? (ek.gorevler || []) : (k.son_gorevler || []), nokta = { tamam: 'var(--iyi)', dustu: 'var(--hata)', suruyor: 'var(--cyan)' };
  if (gorevler.length) {
    p.push(h('h4', null, 'Son görevler'));
    p.push(h('table', { class: 'of-tablo' }, h('tbody', null, gorevler.map((g) => h('tr', null,
      h('td', null, /^https:\/\//.test(g.baglanti || '') ? h('a', { href: g.baglanti, target: '_blank', rel: 'noopener noreferrer' }, g.gorev || '') : (g.gorev || '')),
      h('td', null, h('i', { class: 'of-nokta', style: '--r:' + (nokta[g.sonuc] || 'var(--metin-3)') }), g.baslik || '',
        /^[A-Z][A-Z0-9]{1,9}-\d{1,7}$/.test(g.gorev || '') ? h('button', { class: 'of-zaman-ac', type: 'button', title: 'Zaman çizelgesi (kara kutu)', 'aria-label': (g.gorev || '') + ' zaman çizelgesi',
          on: { click: () => zamanAc(g.gorev) } }, '⏱') : null),
      h('td', { class: 'of-sayi' }, g.sure_sn != null ? sureYazi(g.sure_sn) + ' · ' + binlik(g.token) : saatYazi(g.zaman || g.son)))))));
  }
  if (G.zaman) p.push(zamanCiz());
  const kosular = (ek && ek.bugun_kosular) || [];
  if (kosular.length) {
    p.push(h('h4', null, 'Bugünkü koşular · ' + kosular.length));
    p.push(h('table', { class: 'of-tablo' }, h('tbody', null, kosular.map((r) => h('tr', null, h('td', null, saatYazi(r.basladi)),
      h('td', null, h('i', { class: 'of-nokta', style: '--r:' + (nokta[r.sonuc] || 'var(--metin-3)') }), (r.gorev || 'koşu') + (r.neden ? ' · ' + r.neden : '')),
      h('td', { class: 'of-sayi' }, (r.sure_sn != null ? sureYazi(r.sure_sn) : 'sürüyor') + (r.token ? ' · ' + binlik(r.token) : '')))))));
  }
  if (!ek) p.push(h('p', { class: 'of-bos-not', style: 'margin-top:12px' }, G.kartHata ? 'Kart ayrıntısı alınamadı: ' + G.kartHata : 'ayrıntı yükleniyor…'));
  const kaydir = E.pDurum.scrollTop; E.pDurum.replaceChildren(...p); E.pDurum.scrollTop = kaydir;
}
// Görev kara kutusu (Ortak 0.5.12, /api/ortak/gorev/<id>/zaman): eylem, onay, koşu, maliyet, render / dönüşüm, sağlayıcı ve olay izleri tek çizelgede.
// Metinler VERİDİR (ajan yorumu, araç özeti); yalnız metin olarak basılır.
const ZAMAN_KAYNAK = { engine: 'Engine', eylem: 'Eylem', onay: 'Onay', ortak: 'Ortak', render: 'Render', donusum: 'Dönüşüm', artefakt: 'Belge', saglayici: 'Sağlayıcı', maestro: 'Maestro' };
async function zamanAc(gorev) {
  if (G.zaman && G.zaman.gorev === gorev) { G.zaman = null; durumCiz(); return; }
  G.zaman = { gorev, veri: null, hata: '' }; durumCiz();
  const j = await istek('/api/ortak/gorev/' + encodeURIComponent(gorev) + '/zaman');
  if (!G.zaman || G.zaman.gorev !== gorev) return;
  if (j.tamam) G.zaman.veri = j; else G.zaman.hata = j.neden || 'okunamadı';
  durumCiz();
}
function zamanCiz() {
  const z = G.zaman, v = z.veri;
  const ust = h('h4', null, 'Zaman çizelgesi · ' + z.gorev, h('button', { class: 'of-zaman-ac', type: 'button', 'aria-label': 'Çizelgeyi kapat', on: { click: () => { G.zaman = null; durumCiz(); } } }, '×'));
  if (!v) return h('div', { class: 'of-zaman' }, ust, h('p', { class: 'of-bos-not' }, z.hata ? 'Okunamadı: ' + z.hata : 'yükleniyor…'));
  const m = v.maliyet || {}, say = v.sayim || {};
  const ozet = h('p', { class: 'of-kv' }, (v.gorev && v.gorev.durum ? 'Durum ' : ''), v.gorev && v.gorev.durum ? h('b', null, v.gorev.durum) : null,
    ' · koşu ', h('b', null, String(m.runCount || (v.kosular || []).length || 0)), ' · taze ', h('b', null, binlik(m.taze)), ' · önbellek ', h('b', null, binlik(m.cachedInputTokens)),
    m.costCents ? [' · ', h('b', null, (m.costCents / 100).toFixed(2) + ' $')] : null,
    ' · ', Object.keys(say).map((k) => (ZAMAN_KAYNAK[k] || k) + ' ' + say[k]).join(', '));
  const satirlar = (v.olaylar || []).slice(-150).map((o) => h('tr', null, h('td', null, saatYazi(o.zaman)),
    h('td', null, h('b', null, (ZAMAN_KAYNAK[o.kaynak] || o.kaynak) + ' · ' + (o.tur || '')), ' ', o.ozet || '', o.pencere ? h('small', null, ' (koşu penceresinde)') : null),
    h('td', { class: 'of-sayi' }, (o.kim || '') + (o.sonuc && o.sonuc !== 'tamam' ? ' · ' + o.sonuc : ''))));
  return h('div', { class: 'of-zaman' }, ust, ozet, (v.uyari || []).length ? h('p', { class: 'of-bos-not' }, v.uyari.join(' · ')) : null,
    satirlar.length ? h('table', { class: 'of-tablo' }, h('tbody', null, satirlar)) : h('p', { class: 'of-bos-not' }, 'İz yok.'));
}
async function kartOku() {
  clearTimeout(Z.kart);
  const ad = G.secili; if (!ad || !etkin()) return;
  const j = await istek('/api/ortak/ofis/ajan/' + encodeURIComponent(ad));
  if (G.secili !== ad) return;
  if (j.tamam) { G.kart = j; G.kartKimin = ad; G.kartHata = ''; if (j.kisi && D.K[ad]) Object.assign(D.K[ad], j.kisi); } else G.kartHata = j.neden;
  durumCiz(); sohbetNotu();
  if (etkin()) Z.kart = setTimeout(kartOku, 30000);
}
function sekmeSec(ad, sessiz) {
  G.sekme = ad === 'sohbet' ? 'sohbet' : 'durum';
  if (!E.kSekmeler) return;
  for (const b of E.kSekmeler.children) b.setAttribute('aria-selected', String(b.dataset.s === G.sekme));
  E.pDurum.hidden = G.sekme !== 'durum'; E.pSohbet.hidden = G.sekme !== 'sohbet';
  clearTimeout(Z.sohbet);
  if (G.sekme === 'sohbet') { sohbetCiz(true); sohbetOku(); if (!telefon()) E.alan.focus({ preventScroll: true }); }
  if (!sessiz) rotaGuncelle();
}
let kartiAcan = null;
function kartiAc(key, kaynak) {
  const alan = kaynak.closest('.of-karma,.of-sema,.of-liste,.of-ozetler,.of-dikkat');
  kartiAcan = { key, alan };
  sec(key);
}
function kartOdagi() {
  const alan = kartiAcan?.alan;
  const oge = alan?.querySelector('[data-ajan="' + CSS.escape(kartiAcan.key) + '"]');
  const dugme = oge?.matches('button') ? oge : oge?.querySelector('button');
  const hedef = dugme?.getClientRects().length && D.K[kartiAcan.key] ? dugme : E.gorunum.querySelector('[aria-selected=true]');
  hedef.focus();
  kartiAcan = null;
}
function sec(anahtar, sekme, sessiz) {
  const yeni = anahtar && D.K[anahtar] ? anahtar : null;
  if (yeni !== G.secili) {
    G.secili = yeni; G.kart = null; G.kartKimin = null; G.kartHata = '';
    clearTimeout(Z.kart); clearTimeout(Z.sohbet);
    Object.assign(S, { ajan: yeni, mesajlar: [], bekleyen: [], imlec: null, yaziyor: false, uyanma: 0, durum: 'bos', neden: '', not: null, dugum: new Map() });
    E.yan.classList.toggle('of-acik', !!yeni);
    if (yeni) {
      kartKur(D.K[yeni]); durumCiz();
      sekmeSec(sekme || 'durum', true);
      E.kart.querySelector('.of-kapat').focus();
      kartOku();
    } else {
      E.kart.replaceChildren(); E.pDurum = E.kSekmeler = null; G.sekme = 'durum';
      if (acik()) kartOdagi();
    }
  } else if (yeni && sekme) sekmeSec(sekme, true);
  isaretle();
  if (!sessiz) rotaGuncelle();
}

// ---------- özel sohbet (sahibi ↔ ajan): okuma ve yazma sahibinin kapısından geçer ----------
function iletiDugumu(m) {
  if (m.kimden === 'ajan') {
    const md = h('div', { class: 'md' });
    try { mdCiz(md, yazi(m.metin)); } catch { md.textContent = yazi(m.metin); }
    return h('div', { class: 'of-ileti of-ajan' }, md, h('span', { class: 'of-alt' }, saatYazi(m.zaman), m.kirpildi ? [' · kırpıldı; ', G.kart && /^https:\/\//.test(G.kart.baglanti || '') ? h('a', { href: G.kart.baglanti, target: '_blank', rel: 'noopener noreferrer' }, "devamı Engine'de ↗") : "devamı Engine'de"] : null));
  }
  if (m.kimden === 'sistem') return h('div', { class: 'of-ileti of-sistem' }, yazi(m.metin));
  return h('div', { class: 'of-ileti of-sahip' }, yazi(m.metin), h('time', null, saatYazi(m.zaman)));
}
function sohbetNotu() {                                // yazı alanının üstündeki satır: kapı / servis hatası > son gönderim hatası > günlük sınır, duraklatma
  if (!E.sNot || !G.secili) return;
  const k = D.K[G.secili], u = sohbetUyarisi(k, D.v && D.v.engine && D.v.engine.durum);
  const n = S.durum === 'kapali' || S.durum === 'hata' ? { tur: 'hata', metin: S.neden } : S.not || u;
  E.sNot.hidden = !n; if (n) { E.sNot.dataset.tur = n.tur === 'uyari' ? 'uyari' : 'hata'; E.sNot.textContent = n.metin; }
  const kapali = (u && u.kapali) || S.durum === 'kapali';
  E.alan.disabled = kapali; E.gonder.disabled = kapali;
}
function sohbetCiz(dibe) {
  if (!E.iletiler || !G.secili) return;
  const kap = E.iletiler, k = D.K[G.secili], dipte = dibe || kap.scrollHeight - kap.scrollTop - kap.clientHeight < 60;
  const istenen = [];
  for (const m of S.mesajlar) {
    const anahtar = 'm:' + m.id, imza = yazi(m.metin).length + '|' + (m.kirpildi ? 1 : 0);
    let d = S.dugum.get(anahtar);
    if (!d || d._imza !== imza) { d = iletiDugumu(m); d._imza = imza; S.dugum.set(anahtar, d); }
    istenen.push(d);
  }
  for (const b of S.bekleyen) {
    const d = h('div', { class: 'of-ileti of-sahip', 'data-durum': b.durum }, b.metin, h('span', { class: 'of-alt' }, b.durum === 'hata' ? [b.neden || 'gönderilemedi', h('button', { class: 'of-yeniden', type: 'button', on: { click: () => { S.bekleyen = S.bekleyen.filter((x) => x !== b); yolla(b.metin); } } }, 'yeniden dene'),
      h('button', { class: 'of-yeniden', type: 'button', on: { click: () => { S.bekleyen = S.bekleyen.filter((x) => x !== b); sohbetCiz(); } } }, 'sil')] : 'gönderiliyor…'));
    istenen.push(d);
  }
  if (!istenen.length) istenen.push(h('p', { class: 'of-bos-not' }, S.durum === 'yukleniyor' || S.durum === 'bos' ? 'sohbet yükleniyor…' : S.durum === 'kapali' || S.durum === 'hata' ? 'Sohbet okunamadı.'
    : `${ilkAd(k)} ile henüz konuşma yok. İlk iletin ajanı uyandırır (bir koşu harcar).`));
  const yaziyor = S.yaziyor || S.uyanma > Date.now();
  if (yaziyor) istenen.push(h('div', { class: 'of-yaziyor' }, ilkAd(k) + ' yazıyor…'));
  // değişiklik yoksa DOM'a dokunulmaz (seçim ve kaydırma bozulmaz); değişmeyen balonun düğümü aynı kalır (zengin gösterim yeniden kurulmaz)
  const imza = JSON.stringify([S.mesajlar.map((m) => [m.id, yazi(m.metin).length]), S.bekleyen.map((b) => [b.yerel, b.durum]), yaziyor, S.durum]);
  if (kap._imza !== imza || kap._ajan !== G.secili) { kap._imza = imza; kap._ajan = G.secili; kap.replaceChildren(...istenen); }
  if (dipte) kap.scrollTop = kap.scrollHeight;
  sohbetNotu();
}
async function sohbetOku() {
  clearTimeout(Z.sohbet);
  const ad = G.secili;
  if (!ad || G.sekme !== 'sohbet' || !etkin()) return;
  if (S.durum === 'bos') { S.durum = 'yukleniyor'; sohbetCiz(); }
  const j = await istek('/api/ortak/ofis/ajan/' + encodeURIComponent(ad) + '/mesajlar', { sonra: S.imlec || '' });
  if (G.secili !== ad || G.sekme !== 'sohbet') return;
  let bekle = 3000;
  if (j.tamam) {
    const onceki = S.mesajlar.length, sonAjan = (l) => l.filter((m) => m.kimden === 'ajan').length;
    const yeni = iletiBirlestir(S.mesajlar, j.mesajlar, !!j.sifirla || S.durum !== 'tamam');
    if (sonAjan(yeni) > sonAjan(S.mesajlar) && S.durum === 'tamam') S.uyanma = 0;      // ajan yanıtladı: "yazıyor" beklentisi biter
    S.mesajlar = yeni; S.imlec = j.imlec || (yeni.length ? yeni[yeni.length - 1].id : null); S.yaziyor = !!j.yaziyor; S.durum = 'tamam'; S.neden = '';
    sohbetCiz(yeni.length !== onceki);
  } else {
    const g = sohbetHatasi(j, j.http);
    S.durum = g.tur === 'kapi' ? 'kapali' : 'hata'; S.neden = g.metin; S.yaziyor = false;
    bekle = g.tur === 'kapi' ? 30000 : 10000;          // kapı kapalıysa (oturum yok) seyrek yeniden dene
    sohbetCiz();
  }
  if (etkin() && G.secili === ad && G.sekme === 'sohbet') Z.sohbet = setTimeout(sohbetOku, bekle);
}
async function yolla(yeniden) {
  const ad = G.secili, metin = (typeof yeniden === 'string' ? yeniden : E.alan.value).trim();
  if (!ad || !metin || E.gonder.disabled) return;
  if (typeof yeniden !== 'string') { E.alan.value = ''; E.alan.dispatchEvent(new Event('input')); }
  const b = { yerel: ++S.sayac, metin, durum: 'gonderiliyor' };
  S.bekleyen.push(b); S.not = null; sohbetCiz(true);     // iyimser: balon hemen görünür
  const j = await istek('/api/ortak/ofis/ajan/' + encodeURIComponent(ad) + '/mesaj', { metin });
  if (G.secili !== ad) return;
  if (j.tamam) {
    S.bekleyen = S.bekleyen.filter((x) => x !== b);
    if (j.mesaj && j.mesaj.id != null) S.mesajlar = iletiBirlestir(S.mesajlar, [j.mesaj]);
    if (S.durum !== 'tamam') { S.durum = 'tamam'; S.neden = ''; }
    S.uyanma = Date.now() + 25000;                       // ajan uyanana dek "yazıyor"
    sohbetCiz(true);
    clearTimeout(Z.sohbet); Z.sohbet = setTimeout(sohbetOku, 1500);
    setTimeout(() => { if (G.secili === ad) sohbetCiz(); }, 25500);
  } else {
    const g = sohbetHatasi(j, j.http);
    if (g.geriAl) { S.bekleyen = S.bekleyen.filter((x) => x !== b); if (!E.alan.value) { E.alan.value = metin; E.alan.dispatchEvent(new Event('input')); } S.not = { tur: 'hata', metin: g.metin }; }
    else { b.durum = 'hata'; b.neden = g.metin; if (g.tur === 'kapi') { S.durum = 'kapali'; S.neden = g.metin; } }
    E.duyuru.textContent = g.metin;
    sohbetCiz(true);
  }
}

// ---------- yoklama ----------
function veriAl(j) {
  D.v = j; D.K = Object.fromEntries((j.kisiler || []).filter((k) => k && k.key).map((k) => [k.key, k]));
  D.imlec = typeof j.imlec === 'string' ? j.imlec : ''; D.sonTam = D.sonBasari = Date.now(); D.hata = 0; D.baglanti = 'tamam'; D.neden = '';
  const t = Date.parse(j.zaman || ''); D.fark = Number.isFinite(t) ? Date.now() - t : 0;
  if (G.secili && !D.K[G.secili]) sec(null, null, true);
  ciz();
}
function hataIsle(j) {
  const kapali = j.kapali === true;
  D.hata++; D.baglanti = kapali ? 'kapali' : 'yok'; D.neden = j.neden || '';
  ustCiz(); dugmeCiz();
  if (!D.v && kapali) E.bos.replaceChildren(ORTAK_KAPALI);
  else if (!D.v) E.bos.replaceChildren(D.neden || 'Ofis servisine ulaşılamıyor.', h('br'), 'Yeniden deneniyor…');
}
async function tamOku(taze) {
  const j = await istek('/api/ortak/ofis' + (taze ? '?taze=1' : ''));
  if (!j.tamam) { hataIsle(j); return false; }
  veriAl(j); return true;
}
async function akisOku() {
  const j = await istek('/api/ortak/ofis/akis?sonra=' + encodeURIComponent(D.imlec));
  if (!j.tamam) { hataIsle(j); return; }
  D.hata = 0; D.baglanti = 'tamam'; D.sonBasari = Date.now();
  const i = imlecIsle(D.imlec, j);
  D.imlec = i.imlec;
  const olaylar = Array.isArray(j.olaylar) ? j.olaylar.slice().sort((a, b) => (Number(a.id) || 0) - (Number(b.id) || 0)) : [];
  if (i.sifirla) { await tamOku(); return; }
  if (!olaylar.length) { if (j.ozet && D.v) D.v.ozet = j.ozet; ustCiz(); dugmeCiz(); return; }
  const sonuclar = olaylar.map((o) => olayUygula(D.K, o));
  for (const r of sonuclar) { if (r.satir) D.olaylar.unshift(r.satir); if (r.duyuru) E.duyuru.textContent = r.duyuru; }
  D.olaylar.length = Math.min(D.olaylar.length, 30);
  D.v.ozet = j.ozet || ozetSay(D.v.kisiler);
  ciz();
  sonuclar.filter((r) => r.canlandir).slice(-OLAY_CANLI).forEach(canlandir);   // aynı anda en çok 3 olay canlandırılır
  await tamOku();                                        // olay yaklaşık ön görünümdür: kesin durum anlık görüntüden
  if (G.secili && sonuclar.some((r) => r.kisi === G.secili)) kartOku();
}
async function dongu() {
  const tur = ++Z.tur; clearTimeout(Z.akis);
  if (!etkin()) return;
  if (!D.v || !D.imlec || Date.now() - D.sonTam > 60000) await tamOku(); else await akisOku();
  if (tur === Z.tur && etkin() && D.baglanti !== 'kapali') Z.akis = setTimeout(dongu, yoklamaAraligi(D.hata));
}
function sureleriYaz() {                               // saniyede bir yalnız süre metinleri (azaltılmış harekette dakikada bir)
  if (!etkin() || !D.v) return;
  const simdi = sunucuSimdi();
  for (const e of pencere.querySelectorAll('[data-sure]')) { const k = D.K[e.dataset.sure]; if (k && k.durum === 'calisiyor' && k.is) { const y = sureYazi(sureHesapla(k.is, simdi)); if (e.textContent !== y) e.textContent = y; } }
}
function ciz() {
  E.bos.hidden = !!D.v;
  ustCiz(); dugmeCiz();
  if (!D.v || !acik()) return;
  if (G.gorunum === 'ofis') sahneGuncelle(); else isaretle();
  yanCiz(); semaCiz(); listeCiz();
  if (G.secili) { durumCiz(); sohbetNotu(); }
}
async function arkaOku() {                             // pencere kapalıyken başlık sayacı: dakikada bir, yalnız özet
  if (acik() || document.hidden || D.baglanti === 'kapali') return;
  const j = await istek('/api/ortak/ofis/akis?sonra=' + encodeURIComponent(D.imlec));
  if (j.tamam && j.ozet) { D.arka = { calisan: Number(j.ozet.calisan) || 0, bekleyen: Number(j.ozet.sahibini_bekleyen) || 0 }; D.arkaHata = false; if (D.v) D.v.ozet = j.ozet; }
  else if (j.kapali === true) { D.baglanti = 'kapali'; D.arkaHata = false; }
  else D.arkaHata = true;
  dugmeCiz();
}

// ---------- açma / kapama / adres ----------
function rotaGuncelle() { if (acik()) { const y = rotaYaz({ gorunum: G.gorunum, ajan: G.secili, sekme: G.sekme }); if (location.hash !== y) history.replaceState(null, '', location.pathname + location.search + y); } }
async function ac(rota) {
  if (!pencere.isConnected) document.body.append(pencere);
  if (!pencere.open) { pencere.showModal(); E.baslik.focus({ preventScroll: true }); }
  if (rota && rota.gorunum) gorunumSec(rota.gorunum, true);
  G.imza = {};                                           // pencere kapalıyken genişlik değişmiş olabilir: baştan çiz
  D.sonTam = 0;
  clearInterval(Z.saniye); Z.saniye = setInterval(sureleriYaz, durgun() ? 60000 : 1000);
  if (D.v) ciz();
  await dongu();
  if (rota && rota.ajan && D.K[rota.ajan]) sec(rota.ajan, rota.sekme, true);
  rotaGuncelle();
}
function durdur() { clearTimeout(sahne.saat); Z.tur++; for (const a of ['akis', 'kart', 'sohbet']) clearTimeout(Z[a]); clearInterval(Z.saniye); }
pencere.addEventListener('close', () => { durdur(); ipucuGizle(); if (rotaCoz(location.hash)) history.replaceState(null, '', location.pathname + location.search); dugmeCiz(); });
pencere.addEventListener('cancel', (e) => { if (G.secili) { e.preventDefault(); sec(null); } });   // Esc: önce kart, sonra pencere
dugme.addEventListener('click', () => ac());
document.addEventListener('visibilitychange', () => {
  if (document.hidden) { clearTimeout(sahne.saat); for (const a of ['akis', 'kart', 'sohbet']) clearTimeout(Z[a]); return; }
  sahneZamanla();
  if (acik()) { D.sonTam = 0; dongu(); if (G.secili) { kartOku(); if (G.sekme === 'sohbet') sohbetOku(); } } else if (!MASA && Date.now() - D.sonBasari > 60000) arkaOku();
});
if (window.visualViewport) visualViewport.addEventListener('resize', () => { E.yan.style.setProperty('--of-yukseklik', visualViewport.height + 'px'); if (E.iletiler && G.sekme === 'sohbet') E.iletiler.scrollTop = E.iletiler.scrollHeight; });

if (!MASA) {
  const ust = document.querySelector('header'), onay = document.getElementById('onaylarAc'), ag = document.getElementById('agAc'), ayar = document.getElementById('ayarAc');
  if (onay) onay.after(dugme); else if (ag) ag.after(dugme); else if (ayar && ust) ust.insertBefore(dugme, ayar); else if (ust) ust.append(dugme);
  dugmeCiz();
  setInterval(arkaOku, 60000);
  window.addEventListener('hashchange', () => { const r = rotaCoz(location.hash); if (r) ac(r).then(() => { if (!r.ajan && G.secili) sec(null, null, true); }); });
  const r = rotaCoz(location.hash);
  if (r) ac(r); else arkaOku();
}

window.maestroOfis = { ac, durum: () => ({ acik: acik(), yuklendi: !!D.v, kisi: Object.keys(D.K).length, secili: G.secili, gorunum: G.gorunum, baglanti: D.baglanti }) };
