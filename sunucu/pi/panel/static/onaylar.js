// Maestro · "Onaylar ve kurallar" penceresi (2026-12-09). Engine ajanlarının sahibinden beklediği kararlar ve öğrenilmiş
// kurallar; veri Ubden Ortak servisindedir, sayfa yalnız panelin /api/ortak/* vekil uçlarıyla konuşur (belirteç panelde kalır).
// Beş sekme: Bekleyen onaylar (Onayla / Reddet / Revize iste / Bu tür artık oto onaylı; gövde açılınca okunur, gizli değerler
// serviste maskelenmiş gelir) · Oto onaylılar (kural listesi, Kapat; kapalılar isteğe bağlı, soluk) · Yollar (öneri / onaylı /
// emekli; Onayla / Reddet / Emekli et) · Devirler (Ortak 0.5.20: Maestro'ya devredilen görevler, panelin yerel kaydı; Şimdi başlat /
// Bırak) · Kullanım (servisin haftalık özeti, düz metin).
// Durumu değiştiren istekler ajan yazma uçlarıyla aynı kapıdan geçer (X-Maestro-Posta: 1 + Cloudflare Access belirteci; panel
// sahibin e-postasını doğrular). Her karar ikinci bir tıklama ister (aynı kartta "Emin misiniz" satırı). Pencere açıkken liste
// 60 sn'de bir yenilenir; açık bir karar satırı ya da süren istek varken yeniden çizilmez (yazılan not silinmesin).
// #onaylar, #onaylar/oto, #onaylar/yollar, #onaylar/devir, #onaylar/kullanim ile açılır. Görünüm: index.html :root değişkenleri ve ag.js'in
// pencere sınıfları (ag-pencere, ag-btn, ag-kart, ag-etiket, ag-not, ag-bos, ag-uyari, ag-cikti); burada renk tanımlanmaz.
const el = (ad, sinif, metin) => { const e = document.createElement(ad); if (sinif) e.className = sinif; if (metin != null) e.textContent = metin; return e; };
const dugmeYap = (metin, sinif) => { const b = el('button', 'ag-btn' + (sinif ? ' ' + sinif : ''), metin); b.type = 'button'; return b; };
const YAZ = { 'Content-Type': 'application/json', 'X-Maestro-Posta': '1' };
const MASA = document.documentElement.dataset.masa === '1';
const ORTAK_KAPALI = 'Ortak bu kurulumda bağlı değil; isteğe bağlıdır.';   // panel yanıtında kapali: true (arıza değil): rozet sakin, yenileme yok

// OY-SAF-BAS (saf: tablo ve metin; node'da sınanır: sunucu/posta/onaylar_sayfa.test.mjs)
const SEKMELER = [['onay', 'Bekleyen onaylar'], ['oto', 'Oto onaylılar'], ['yollar', 'Yollar'], ['devir', 'Devirler'], ['kullanim', 'Kullanım']];
const TUR_ADI = { 'bilgi-sorma': 'bilgi sorma', 'odeme-hatirlatma': 'ödeme hatırlatma', 'ekstre-yaniti': 'ekstre yanıtı', 'tahakkuk-iletme': 'tahakkuk iletme',
  teklif: 'teklif', genel: 'genel' };
const YOL_DURUM = { oneri: 'öneri', onayli: 'onaylı', emekli: 'emekli', reddedildi: 'reddedildi' };
const dizi = (v) => (Array.isArray(v) ? v.filter((x) => typeof x === 'string' && x) : []);
function sureYazi(iso, simdi) {                    // "az önce" | "12 dk" | "3 sa" | "4 gün"; geçersiz tarih: ''
  const t = Date.parse(iso || '');
  if (!Number.isFinite(t)) return '';
  const dk = Math.max(0, Math.floor((simdi - t) / 60000));
  return dk < 1 ? 'az önce' : dk < 60 ? dk + ' dk' : dk < 1440 ? Math.floor(dk / 60) + ' sa' : Math.floor(dk / 1440) + ' gün';
}
function tarihYazi(iso) {                          // "09.12 14:05" (iş saat dilimi); yoksa ''
  const t = Date.parse(iso || '');
  if (!Number.isFinite(t)) return '';
  const p = Object.fromEntries(new Intl.DateTimeFormat('tr-TR', { timeZone: globalThis.maestroGenel?.is, day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit', hour12: false })
    .formatToParts(new Date(t)).map((x) => [x.type, x.value]));
  return `${p.day}.${p.month} ${p.hour}:${p.minute}`;
}
function bayraklar(o) {                            // karttaki etiketler: dış / para / taahhüt ("gizli değer" nedenlerden okunur)
  const l = [];
  if (o.dis) l.push('dış');
  if (o.para) l.push('para');
  if (o.taahhut) l.push('taahhüt');
  if (dizi(o.nedenler).some((n) => /gizli/i.test(n))) l.push('gizli değer');
  return l;
}
function otoAcilabilir(o) { return o.tur !== 'yol' && o.tur !== 'beceri' && !o.taahhut && !bayraklar(o).includes('gizli değer'); }   // servis de böyle karar verir
// Ortak 0.5.13 kaza koruması: uyarılı beceri kartı (inceleme "uygulanabilir" değil / sınama düzgün bitmedi / bütçe-süre aşıldı). Servis `ihtar` alanını verir;
// düz "Onayla" yok, Revize öne çıkar, onay ikinci adımda kutu işaretlenince `zorla: true` ile gider. Masada onay düğmesi hiç çizilmez.
function ihtarDugmeleri(o, masa) {
  if (!o || !o.ihtar) return ['onayla', 'reddet', 'revize'];
  return masa ? ['revize', 'reddet'] : ['revize', 'reddet', 'yine-de-onayla'];
}
// Kart türü (2026-12-13): Ortak'ın `tur` alanı (posta | yol | beceri | whatsapp | gizli | altyapi; konsol/onay listesi olduğu gibi gelir) → etiket,
// düğmeler, gösterilen alanlar (posta: alıcılar, bilgi, kutu, tür · alici: yalnız alıcı · '': hiçbiri), karar metinleri ({no} kartın numarası) ve
// alt not. Tabloda olmayan tür (ya da `tur` yok) bugünkü posta kartı gibi çizilir. `karar: false`: konsoldan HİÇBİR karar isteği gitmez
// (Ortak 0.5.18: altyapı betiği kartı yalnız Slack'ten karara bağlanır; konsol denemesi ret alır, Slack kartına not düşer). WhatsApp ve gizli değer
// kartında oto kural yok (servis `oto` kararını reddeder). Uyarılı beceri kartının düğmeleri ihtarDugmeleri'nden gelir.
const KART_TURU = {
  posta: { etiket: '', dugmeler: ['onayla', 'reddet', 'revize', 'oto'], alanlar: 'posta', karar: true, govdeAcik: false, not: '',
    onay: '{no} onaylansın mı? Servis bu taslağı alıcılara HEMEN gönderir; geri alınamaz.',
    ret: "{no} reddedilsin mi? Taslak Silinmiş Öğeler'e taşınır, ileti gönderilmez.",
    revize: '{no} için revize: not ajanın görevine yazılır, ileti gönderilmez.' },
  yol: { etiket: 'yol önerisi', dugmeler: ['onayla', 'reddet', 'revize'], alanlar: '', karar: true, govdeAcik: false, not: '',
    onay: '{no}: yol önerisi onaylansın mı? Yol görevlere eklenmeye başlar.',
    ret: '{no}: yol önerisi reddedilsin mi?',
    revize: '{no} için revize: not ajanın görevine yazılır, ileti gönderilmez.' },
  beceri: { etiket: 'beceri önerisi', dugmeler: ['onayla', 'reddet', 'revize'], alanlar: '', karar: true, govdeAcik: false, not: '',
    onay: "{no}: beceri yayınlansın mı? Engine'e yüklenir, hedef ajana eklenir, kataloğa commit'lenir.",
    ret: '{no}: beceri önerisi reddedilsin mi? Yayınlanmaz.',
    revize: "{no} için revize: not Maestro'ya gider, yeni sürüm hatta yeniden incelenip sınanır." },
  whatsapp: { etiket: 'WhatsApp', dugmeler: ['onayla', 'reddet', 'revize'], alanlar: 'alici', karar: true, govdeAcik: false, not: '',
    onay: '{no} onaylansın mı? WhatsApp mesajı alıcıya HEMEN gönderilir; geri alınamaz.',
    ret: '{no} reddedilsin mi? WhatsApp mesajı gönderilmez.',
    revize: '{no} için revize: not ajanın görevine yazılır, mesaj gönderilmez.' },
  gizli: { etiket: 'gizli değer', dugmeler: ['onayla', 'reddet', 'revize'], alanlar: '', karar: true, govdeAcik: false, not: '',
    onay: "{no} onaylansın mı? Değişiklik Infisical'e HEMEN uygulanır (yazma ya da silme).",
    ret: "{no} reddedilsin mi? Infisical'e dokunulmaz, bekleyen değer silinir.",
    revize: "{no} için revize: not ajanın görevine yazılır; Infisical'e dokunulmaz, bekleyen değer silinir." },
  altyapi: { etiket: 'altyapı betiği', dugmeler: [], alanlar: '', karar: false, govdeAcik: true,
    not: "Yalnız Slack'ten karara bağlanır: Onayla ve Reddet Slack'teki kartta. Burada yalnız görünür.", onay: '', ret: '', revize: '' },
};
const PLAN_DURUM = { zamanlandi: 'Zamanlandı', gonderiliyor: 'Gönderiliyor', teslim_belirsiz: 'Teslim doğrulaması bekleniyor' };
function saatSecilebilir(o) {
  return o.tur === 'posta' && o.durum === 'bekliyor' && o.zamanlama_acik === true;
}
function kartDuruyor(o, liste) {                      // tutmayan karar: kart aynı sürümle bekliyorsa soru (seçilen saat, not) açık kalır
  return !!o && liste.some((x) => x.id === o.id && x.surum === o.surum && x.durum === o.durum);
}
// Seçilen gönderim saatini Ortak kendi sabit dilimiyle okur (onay_zamani.py). Buradaki etiket konsolun ayarına DEĞİL ona bağlıdır:
// yanlış dilim yazarsa ileti yanlış saatte gider. Ortak dilimi değişirse burası da değişir.
const GONDERIM_DILIMI = 'Europe/Berlin', GONDERIM_YERI = GONDERIM_DILIMI.split('/').pop();
function gonderimZamani(iso) {
  const an = Date.parse(iso || '');
  if (!Number.isFinite(an)) return '';
  return new Intl.DateTimeFormat('tr-TR', { timeZone: GONDERIM_DILIMI, dateStyle: 'medium', timeStyle: 'short' }).format(an) + ' (' + GONDERIM_YERI + ')';
}
function kartTuru(o) {
  const t = o && typeof o.tur === 'string' && Object.prototype.hasOwnProperty.call(KART_TURU, o.tur) ? o.tur : 'posta';
  return { ...KART_TURU[t], tur: t, dugmeler: [...KART_TURU[t].dugmeler] };
}
function yolEylemleri(y) { return y.durum === 'oneri' ? ['onayla', 'reddet'] : y.durum === 'onayli' ? ['emekli'] : []; }
function sekmeAdi(hash) {                          // "#onaylar/oto" -> "oto"; pencereyle ilgisizse null
  const m = /^#onaylar(?:\/(oto|yollar|devir|kullanim))?$/.exec(hash || '');
  return m ? (m[1] || 'onay') : null;
}
// Devirler (Ortak 0.5.20): durum adları, kayda göre düğmeler (çalışan oturumda yok; bırakılan yalnız yeniden başlatılır; tanıtıcı kalıba
// uymuyorsa hiç yok: adres tanıtıcıdan kurulur), bekleme süresi ve özellik kapalıyken üstteki tek satır.
const DEVIR_DURUM = { sirada: 'sırada', calisiyor: 'çalışıyor', hesap_siniri: 'hesap sınırında', bekliyor: 'bekliyor', birakildi: 'bırakıldı', kapali: 'otomatik kapalı' };
function devirEylemleri(k) {
  if (!k || !/^[A-Z][A-Z0-9]{1,9}-\d{1,7}$/.test(String(k.gorev || '')) || k.durum === 'calisiyor') return [];
  return k.durum === 'birakildi' ? ['baslat'] : ['baslat', 'birak'];
}
function devirBekleme(k, simdi) {                  // "3 sa bekliyor": devrin açıldığı an (Ortak), yoksa panelin kaydı aldığı an
  const an = Number(k && k.an), iso = (k && k.acildi) || (an > 0 ? new Date(an * 1000).toISOString() : '');
  const s = sureYazi(iso, simdi);
  return s ? s + ' bekliyor' : '';
}
function devirUstSatir(j) { return j && j.acik === false ? "Otomatik devir kapalı: devirler burada bekler, 'Şimdi başlat' ile tek tek yürütülür." : ''; }
// OY-SAF-SON
export { SEKMELER, sureYazi, tarihYazi, bayraklar, otoAcilabilir, yolEylemleri, sekmeAdi, ihtarDugmeleri, DEVIR_DURUM, devirEylemleri, devirBekleme, devirUstSatir };
export { KART_TURU, kartTuru };

const stil = document.createElement('style');
stil.textContent = `
.ag-rozet[data-durum=bekliyor]{color:var(--uyari);background:var(--uyari-zayif)}
dialog.oy-pencere{width:min(820px,calc(100vw - 24px));border-radius:var(--r-4)}
.oy-pencere .panel h2{gap:var(--a-2);font-size:var(--fs-6)}
.oy-pencere .kapat{margin-left:auto}
.oy-sekmeler{display:flex;gap:var(--a-1);margin:0 0 var(--a-4);padding:var(--a-1);border:1px solid var(--cizgi);border-radius:var(--r-2);background:var(--yuzey-0);overflow-x:auto;scrollbar-width:none}
.oy-sekme{display:inline-flex;align-items:center;gap:var(--a-2);min-height:var(--dokunma);padding:0 var(--a-3);border:1px solid transparent;border-radius:var(--r-1);
  background:none;color:var(--metin-2);font:500 var(--fs-3)/1 var(--yazi-ust);white-space:nowrap;cursor:pointer;transition:color var(--sure) var(--egri),border-color var(--sure) var(--egri)}
.oy-sekme:hover{color:var(--metin)}
.oy-sekme[aria-selected=true]{color:var(--vurgu);border-color:var(--vurgu-orta);background:var(--vurgu-zayif)}
.oy-sekme:focus-visible{outline:2px solid var(--vurgu);outline-offset:-2px}
.oy-pano{display:flex;flex-direction:column;gap:var(--a-3)}
.oy-pano[hidden]{display:none}
.oy-arac{display:flex;align-items:center;gap:var(--a-3);flex-wrap:wrap;font-size:var(--fs-2);color:var(--metin-3)}
.oy-arac label{display:inline-flex;align-items:center;gap:var(--a-2);cursor:pointer;color:var(--metin-2)}
.oy-arac input{accent-color:var(--vurgu)}
.oy-arac .ag-btn{margin-left:auto}
.oy-no{font:500 var(--fs-2) var(--yazi-mono);color:var(--metin-3);font-variant-numeric:tabular-nums}
.oy-konu{margin-top:var(--a-1);font:600 var(--fs-4)/1.4 var(--yazi-govde);color:var(--metin);overflow-wrap:anywhere}
.oy-alan{display:grid;grid-template-columns:72px minmax(0,1fr);gap:2px var(--a-3);margin-top:var(--a-2);font-size:var(--fs-3);color:var(--metin-2)}
.oy-alan dt{color:var(--metin-3)}
.oy-alan dd{margin:0;overflow-wrap:anywhere}
.oy-alan a{color:var(--vurgu);text-decoration:none}
.oy-alan a:hover{text-decoration:underline}
.oy-kart .ag-duzen{margin-top:var(--a-3)}
.oy-kart .ag-cikti{margin-top:var(--a-3)}
.oy-kart .ag-cikti pre{max-height:320px;font-size:var(--fs-2);color:var(--metin)}
.oy-kart ol{margin:var(--a-2) 0 0;padding-left:var(--a-5);font-size:var(--fs-3);color:var(--metin)}
.oy-kart[data-soluk="1"]>.ag-bas,.oy-kart[data-soluk="1"]>.oy-konu,.oy-kart[data-soluk="1"]>.oy-alan{opacity:.5}
.oy-sor{flex-basis:100%;display:flex;flex-wrap:wrap;align-items:center;gap:var(--a-2);padding:var(--a-3);border:1px solid var(--cizgi-2);border-radius:var(--r-2);background:var(--yuzey-1)}
.oy-sor p{flex-basis:100%;margin:0;font-size:var(--fs-3);color:var(--metin)}
.oy-sor textarea{flex-basis:100%;min-height:72px;padding:var(--a-2) var(--a-3);resize:vertical;line-height:1.45}
.oy-sonuc{margin:0 0 var(--a-2);font-size:var(--fs-3)}
.oy-ihtar{margin:0 0 var(--a-2);padding:var(--a-2) var(--a-3);border:1px solid var(--hata-orta);border-left-width:4px;border-radius:var(--r-2);background:var(--hata-zayif);
  color:var(--hata);font:600 var(--fs-3)/1.45 var(--yazi-govde);overflow-wrap:anywhere}
.oy-ihtar small{display:block;margin-top:2px;font-weight:400;color:var(--metin-2)}
.oy-sor label.oy-onay-kutu{flex-basis:100%;display:flex;gap:var(--a-2);align-items:flex-start;font-size:var(--fs-3);color:var(--metin);cursor:pointer}
.oy-sor label.oy-onay-kutu input{margin-top:3px;accent-color:var(--hata)}
.oy-metin{margin:0;padding:var(--a-3) var(--a-4);border:1px solid var(--cizgi);border-radius:var(--r-2);background:var(--zemin);font:var(--fs-2)/1.6 var(--yazi-mono);color:var(--metin);
  white-space:pre-wrap;overflow-wrap:anywhere}
@media (max-width:560px){.oy-alan{grid-template-columns:1fr}.oy-alan dt{margin-top:var(--a-1)}}
`;
document.head.append(stil);

// ---------- durum ----------
const D = { onaylar: [], planlar: [], kurallar: [], yollar: [], kullanim: null, yuklendi: false, erisim: null, kapali: false, neden: '', zaman: 0, devir: null, devirHata: '' };
const G = { sekme: 'onay', kapalilar: false, acik: new Set(), govde: new Map(), mesgul: 0, soru: null };   // acik: "onay:3" / "yol:7"

async function istek(yol, govde) {
  let r = null, j = {};
  try {
    r = await fetch(yol, { method: govde ? 'POST' : 'GET', credentials: 'same-origin', cache: 'no-store', headers: govde ? YAZ : {}, body: govde ? JSON.stringify(govde) : undefined });
    j = await r.json().catch(() => ({}));
  } catch { return { tamam: false, erisim: false, neden: 'panele ulaşılamadı; bağlantıyı denetleyin' }; }
  return r.ok && j.tamam !== false ? j : { ...j, tamam: false, neden: j.neden || ('HTTP ' + r.status) };
}

async function yenile(kullanimTaze) {
  const kullanimGerek = G.sekme === 'kullanim' && pencere.open;
  const [o, k, y, u, dv] = await Promise.all([istek('/api/ortak/onay?durum=acik'), istek('/api/ortak/oto-onay'), istek('/api/ortak/yol'),
    kullanimGerek ? istek('/api/ortak/kullanim' + (kullanimTaze ? '?taze=1' : '')) : null, istek('/api/ortak/devir')]);
  if (dv.tamam) D.devir = dv;                         // devirler panelin yerel kaydıdır: Ortak'a erişimi (D.erisim) etkilemez
  D.devirHata = dv.tamam ? '' : dv.neden;
  const hata = [o, k, y, u].find((x) => x && !x.tamam);
  if (o.tamam) { D.onaylar = o.onaylar || []; D.planlar = o.planlar || []; }
  if (k.tamam) D.kurallar = k.kurallar || [];
  if (y.tamam) D.yollar = y.yollar || [];
  if (u && u.tamam) D.kullanim = u;
  D.kapali = !!hata && hata.kapali === true;
  if (D.kapali) Object.assign(D, { onaylar: [], planlar: [], kurallar: [], yollar: [], kullanim: null, yuklendi: false, zaman: 0 });
  D.erisim = D.kapali ? null : !hata; D.neden = hata ? hata.neden : '';
  if (o.tamam && k.tamam && y.tamam) { D.yuklendi = true; D.zaman = Date.now(); }
  ciz();
}

// ---------- başlık düğmesi (Ajanlar'ın yanında) ----------
const dugme = el('button', 'kisayol ag-dugme'); dugme.type = 'button'; dugme.id = 'onaylarAc';
const rozet = el('span', 'ag-rozet', '–');
dugme.append(el('span', 'ag-yazi', 'Onaylar'), rozet);
{
  const ust = document.querySelector('header'), ag = document.getElementById('agAc'), ayar = document.getElementById('ayarAc');
  if (ag) ag.after(dugme); else if (ayar) ust.insertBefore(dugme, ayar); else if (ust) ust.append(dugme);
}

// ---------- pencere ----------
const pencere = el('dialog', 'ayarlar ag-pencere oy-pencere'); pencere.setAttribute('aria-labelledby', 'oyBaslik');
const govde = el('div', 'panel');
const baslik = el('h2'); baslik.id = 'oyBaslik'; baslik.tabIndex = -1; baslik.autofocus = true;
const say = el('span', 'ag-say'), kapatD = el('button', 'kapat'); kapatD.type = 'button'; kapatD.setAttribute('aria-label', 'Kapat'); kapatD.innerHTML = '&#10005;';
baslik.append(el('span', 'ag-baslik-yazi', 'Onaylar ve kurallar'), say, kapatD);
const uyariKutu = el('div', 'ag-uyari'); uyariKutu.hidden = true; uyariKutu.setAttribute('role', 'status');
const canliNot = el('div', 'ag-canli'); canliNot.setAttribute('aria-live', 'polite');
const sekmeler = el('div', 'oy-sekmeler'); sekmeler.setAttribute('role', 'tablist');
const SEKME = {};
for (const [ad, yazi] of SEKMELER) {
  const d = el('button', 'oy-sekme'); d.type = 'button'; d.id = 'oySekme-' + ad; d.setAttribute('role', 'tab'); d.setAttribute('aria-controls', 'oyPano-' + ad);
  const sayi = el('span', 'ag-rozet'); sayi.hidden = true;
  d.append(el('span', null, yazi), sayi);
  const pano = el('div', 'oy-pano'); pano.id = 'oyPano-' + ad; pano.setAttribute('role', 'tabpanel'); pano.setAttribute('aria-labelledby', d.id); pano.hidden = true;
  d.addEventListener('click', () => sekmeSec(ad));
  sekmeler.append(d);
  SEKME[ad] = { d, sayi, pano };
}
const sonuc = el('div', 'ag-not oy-sonuc'); sonuc.setAttribute('role', 'status');   // son kararın sonucu (kart listeden düşse de görünür)
govde.append(baslik, uyariKutu, sekmeler, sonuc, ...SEKMELER.map(([ad]) => SEKME[ad].pano), canliNot);
pencere.append(govde);
document.body.append(pencere);

function sekmeSec(ad) {
  G.sekme = SEKME[ad] ? ad : 'onay';
  for (const [a] of SEKMELER) { SEKME[a].d.setAttribute('aria-selected', String(a === G.sekme)); SEKME[a].d.tabIndex = a === G.sekme ? 0 : -1; SEKME[a].pano.hidden = a !== G.sekme; }
  soruKapat(); sonuc.textContent = '';
  if (G.sekme === 'kullanim' && !D.kullanim && !D.kapali) yenile(); else ciz();
}
function ac(sekme) {
  if (!pencere.open) pencere.showModal();
  sekmeSec(sekme || 'onay');
  yenile();
}
dugme.addEventListener('click', () => ac());
kapatD.addEventListener('click', () => pencere.close());
pencere.addEventListener('click', (e) => { if (e.target === pencere) pencere.close(); });
pencere.addEventListener('close', () => { soruKapat(); if (sekmeAdi(location.hash)) history.replaceState(null, '', location.pathname + location.search); });

// ---------- karar satırı: her eylem ikinci tıklama ister; revize not alır ----------
function soruKapat() { if (G.soru) { G.soru.kutu.remove(); G.soru = null; } }
function sor(k, metin, dugmeMetni, sinif, yap, girdiTuru, onayKutusu) {
  soruKapat();
  const kutu = el('div', 'oy-sor'), not = girdiTuru === true ? el('textarea', 'ag-girdi') : null, evet = dugmeYap(dugmeMetni, sinif), vaz = dugmeYap('Vazgeç');
  kutu.append(el('p', null, metin));
  const saat = girdiTuru === 'saat' ? el('input', 'ag-girdi') : null;
  if (saat) {
    saat.type = 'datetime-local'; saat.required = true;
    const etiket = el('label', null, 'Gönderim zamanı (' + GONDERIM_DILIMI + ') ');
    etiket.append(saat); kutu.append(etiket);
  }
  if (not) { not.maxLength = 2000; not.placeholder = 'Ajana gidecek not (zorunlu)'; not.setAttribute('aria-label', 'Revize notu'); kutu.append(not); }
  if (onayKutusu) {                                   // ikinci adım: kutu işaretlenmeden "Evet" kapalı (uyarılı kart; Enter ile kaza onayı olmasın)
    const etiket = el('label', 'oy-onay-kutu'), cb = el('input'); cb.type = 'checkbox';
    etiket.append(cb, el('span', null, onayKutusu)); kutu.append(etiket);
    evet.disabled = true; cb.addEventListener('change', () => { evet.disabled = !cb.checked; });
  }
  kutu.append(evet, vaz);
  vaz.addEventListener('click', () => { soruKapat(); ciz(); });
  evet.addEventListener('click', async () => {
    const n = not ? not.value.trim() : '';
    if (not && !n) { k.not.className = 'ag-not'; k.not.textContent = 'Not boş olamaz.'; not.focus(); return; }
    if (saat && !saat.reportValidity()) return;
    evet.disabled = vaz.disabled = true; G.mesgul++;
    k.not.className = 'ag-not ipucu'; k.not.textContent = 'gönderiliyor…';
    const j = await yap(saat ? saat.value : n);
    G.mesgul--;
    const yazi = j.tamam ? (String(j.metin || '').split('\n')[0] || 'Yapıldı.') : (saat && j.degisti ? 'Zamanlanmadı: ' : '') + (j.neden || 'yapılamadı');
    canliNot.textContent = yazi;
    if (j.tamam) { soruKapat(); await yenile(); }     // kart listeden düşebilir: sonuç başlığın altında da görünsün
    else {                                            // neden kartın içinde görünür; yalnız üstteki satır, liste kaydırılmışken fark edilmiyordu
      k.not.className = 'ag-not'; k.not.textContent = yazi;
      await yenile();
      if (kartDuruyor(k.kayit, D.onaylar)) { evet.disabled = vaz.disabled = false; sonuc.textContent = ''; (saat || not || vaz).focus(); return; }
      soruKapat(); ciz();
    }
    sonuc.className = 'ag-not' + (j.tamam ? ' iyi' : ''); sonuc.textContent = yazi;
  });
  k.eylem.append(kutu); G.soru = { kutu };
  (saat || not || (onayKutusu ? vaz : evet)).focus();
}

// ---------- kartlar ----------
function alan(dl, ad, deger) {                        // deger: metin | Node | boş (satır yazılmaz)
  if (deger == null || deger === '') return;
  const dd = el('dd'); dd.append(deger);
  dl.append(el('dt', null, ad), dd);
}
function gorevBagi(ad, url) {
  if (!ad) return null;
  if (!/^https:\/\//.test(url || '')) return ad;
  const a = el('a', null, ad); a.href = url; a.target = '_blank'; a.rel = 'noopener';
  return a;
}
function kartIskelet(no, ad, etiketler, sag) {
  const k = { kok: el('div', 'ag-kart oy-kart'), bas: el('div', 'ag-bas'), eylem: el('div', 'ag-duzen'), not: el('div', 'ag-not') };
  k.kok.setAttribute('role', 'listitem');
  k.bas.append(el('span', 'oy-no', no), el('span', 'ag-ad', ad || '–'));
  for (const [yazi, uyari] of etiketler) k.bas.append(el('span', 'ag-etiket' + (uyari ? ' ag-yalniz' : ''), yazi));
  k.bas.append(el('span', 'ag-durum', sag || ''));
  k.kok.append(k.bas);
  return k;
}
function acKapa(k, anahtar, acikYazi, kapaliYazi, doldur) {   // gövde / adımlar: açık kalanlar yenilemede de açık
  const d = dugmeYap(G.acik.has(anahtar) ? acikYazi : kapaliYazi), kutu = el('div', 'ag-cikti'); kutu.hidden = !G.acik.has(anahtar);
  d.setAttribute('aria-expanded', String(G.acik.has(anahtar)));
  d.addEventListener('click', () => {
    const acik = !G.acik.has(anahtar);
    if (acik) G.acik.add(anahtar); else G.acik.delete(anahtar);
    kutu.hidden = !acik; d.textContent = acik ? acikYazi : kapaliYazi; d.setAttribute('aria-expanded', String(acik));
    if (acik) doldur(kutu);
  });
  if (G.acik.has(anahtar)) doldur(kutu);
  k.eylem.append(d);
  return kutu;
}

function onayKarti(o) {
  const tt = kartTuru(o), beceri = tt.tur === 'beceri', no = 'O-' + o.id, ih = beceri && o.ihtar && typeof o.ihtar === 'object' ? o.ihtar : null;
  const yazi = (s) => String(s || '').split('{no}').join(no);
  const k = kartIskelet(no, o.isteyen, [...(tt.etiket ? [[tt.etiket, false]] : []), ...(ih ? [['uyarılı', true]] : []),
    ...bayraklar(o).filter((b) => b !== tt.etiket).map((b) => [b, true])], PLAN_DURUM[o.durum] || sureYazi(o.olusturma, Date.now()) + ' bekliyor');
  k.kayit = o;
  k.bas.lastChild.title = tarihYazi(o.olusturma);
  if (ih) {                                           // kartın İLK satırı: kırmızı uyarı (hüküm + bulgu sayısı)
    const u = el('div', 'oy-ihtar', String(ih.ozet || 'UYARI'));
    u.setAttribute('role', 'alert');
    u.append(el('small', null, MASA ? 'Bu kart masadan onaylanamaz; konsoldan ya da Slack’ten onaylayın. Önerilen: Revize iste.'
      : 'Önerilen: Revize iste. Onay yalnız ikinci adımda, uyarıyı okuduğunu işaretleyerek.'));
    k.kok.prepend(u);
  }
  const dl = el('dl', 'oy-alan');
  if (tt.alanlar === 'posta') {
    alan(dl, 'Alıcılar', dizi(o.kime).join(', ') || '–');
    alan(dl, 'Bilgi', dizi(o.bilgi).join(', '));
    alan(dl, 'Kutu', o.kutu);
    alan(dl, 'Tür', TUR_ADI[o.kategori] || o.kategori);
  } else if (tt.alanlar === 'alici') alan(dl, 'Alıcı', dizi(o.kime).join(', ') || '–');
  alan(dl, 'Görev', gorevBagi(o.gorev, o.gorev_url));
  alan(dl, 'Neden', dizi(o.nedenler).join('; '));
  if (PLAN_DURUM[o.durum]) alan(dl, 'Gönderim', gonderimZamani(o.gonderim_zamani));
  if (o.surum > 1) alan(dl, 'Sürüm', String(o.surum));
  k.kok.append(el('div', 'oy-konu', o.konu || '(konu yok)'), dl, k.eylem);
  const govdeDoldur = async (hedef) => {               // yalnız okuma (GET); gövde servis tarafında maskeli gelir
    const anahtar = o.id + ':' + o.surum;
    if (!G.govde.has(anahtar)) {
      hedef.replaceChildren(el('pre', null, 'yükleniyor…'));
      const j = await istek('/api/ortak/onay/' + o.id);
      if (!j.tamam) { hedef.replaceChildren(el('pre', null, 'Gövde okunamadı: ' + j.neden)); return; }
      G.govde.set(anahtar, j.govde_var ? (j.govde || '(gövde boş)') : '(servis gövdeyi döndürmedi)');
    }
    hedef.replaceChildren(el('pre', null, G.govde.get(anahtar)));
  };
  let kutu;
  if (tt.govdeAcik) { kutu = el('div', 'ag-cikti'); govdeDoldur(kutu); }          // altyapı betiği: gövde baştan açık, gizle düğmesi yok
  else kutu = acKapa(k, 'onay:' + o.id, 'Gövdeyi gizle', 'Gövdeyi göster', govdeDoldur);
  if (!tt.karar) {                                    // karar konsoldan verilmez: düğme yok, istek yolu da yok; yalnız not
    k.not.className = 'ag-not ipucu'; k.not.textContent = tt.not;
    k.eylem.append(k.not); k.kok.append(kutu);
    return k.kok;
  }
  const karar = (ne, zorla) => (girdi) => istek('/api/ortak/onay/karar', { id: o.id, karar: ne, surum: o.surum,
    ...(ne === 'zamanla' ? { gonderim_zamani: girdi } : { notu: girdi }), ...(zorla ? { zorla: true } : {}) });
  if (o.durum !== 'bekliyor') {
    if (o.durum === 'zamanlandi' && o.tur === 'posta') {
      const iptal = dugmeYap('Zamanlamayı iptal et');
      iptal.addEventListener('click', () => sor(k, no + ' bekleyen onaylara geri alınsın mı?', 'Evet, iptal et', 'ana', karar('zaman_iptal')));
      k.eylem.append(iptal);
    }
    k.eylem.append(k.not); k.kok.append(kutu);
    return k.kok;
  }
  const eylemler = ih ? ihtarDugmeleri(o, MASA) : tt.dugmeler.filter((e) => e !== 'oto');
  const onaylaD = dugmeYap(ih ? String(ih.dugme || 'Yine de onayla') : saatSecilebilir(o) ? 'Şimdi gönder' : 'Onayla', ih ? '' : 'ana'), reddetD = dugmeYap('Reddet', 'tehlikeli'),
    revizeD = dugmeYap('Revize iste', ih ? 'ana' : '');
  if (ih) onaylaD.addEventListener('click', () => sor(k, `${ih.ozet}. ${no} yine de onaylansın mı? Beceri inceleme bulgularına rağmen yayınlanır (Engine + katalog). Önerilen yol: Revize iste.`,
    'Evet, yine de onayla', '', karar('onayla', true), false, 'Uyarıyı okudum; bulgulara rağmen yayınlansın.'));
  else onaylaD.addEventListener('click', () => sor(k, yazi(tt.onay), 'Evet, onayla', 'ana', karar('onayla')));
  reddetD.addEventListener('click', () => sor(k, yazi(tt.ret), 'Evet, reddet', 'tehlikeli ana', karar('reddet')));
  revizeD.addEventListener('click', () => sor(k, yazi(tt.revize), 'Revize iste', 'ana', karar('revize'), true));
  const dugmeler = { onayla: onaylaD, 'yine-de-onayla': onaylaD, reddet: reddetD, revize: revizeD };
  if (saatSecilebilir(o)) {
    const sec = dugmeYap('Saat seç');
    sec.addEventListener('click', () => sor(k, no + ' seçtiğiniz ' + GONDERIM_YERI + ' saatinde gönderilsin mi?', 'Gönderimi zamanla', 'ana', karar('zamanla'), 'saat'));
    dugmeler.saat = sec; eylemler.splice(1, 0, 'saat');
  }
  k.eylem.append(...eylemler.map((e) => dugmeler[e]));
  if (tt.dugmeler.includes('oto')) {
    const otoD = dugmeYap('Bu tür artık oto onaylı'), kuralOlur = otoAcilabilir(o);
    otoD.title = kuralOlur ? 'Onaylar ve bu ajan + bu alıcı kümesi + bu tür için oto onay kuralı açar' : 'Taahhüt ya da gizli değer içeren istekte ileti gider ama kural açılmaz';
    otoD.addEventListener('click', () => sor(k, kuralOlur
      ? `${no} onaylansın ve kural açılsın mı? Bundan sonra ${o.isteyen || 'bu ajan'} → ${dizi(o.kime).concat(dizi(o.bilgi)).join(', ') || 'bu alıcılar'} (${TUR_ADI[o.kategori] || o.kategori}) postası sorulmadan gider.`
      : `${no} onaylansın mı? İleti HEMEN gönderilir; taahhüt ya da gizli değer içerdiği için kural AÇILMAZ.`, 'Evet, onayla', 'ana', karar('oto')));
    k.eylem.append(otoD);
  }
  k.eylem.append(k.not); k.kok.append(kutu);
  return k.kok;
}

function kuralKarti(r) {
  const k = kartIskelet('#' + r.id, r.ajan, [[TUR_ADI[r.kategori] || r.kategori, false]], r.etkin ? 'açık' : 'kapalı');
  if (!r.etkin) k.kok.dataset.soluk = '1'; else k.kok.dataset.durum = 'cevrimici';
  const dl = el('dl', 'oy-alan');
  alan(dl, 'Alıcılar', dizi(r.alicilar).join(', ') || '–');
  alan(dl, 'Açan', [r.olusturan, tarihYazi(r.olusturma)].filter(Boolean).join(' · '));
  alan(dl, 'Kullanım', `${r.kullanim || 0} kez` + (r.son_kullanim ? ` · son ${tarihYazi(r.son_kullanim)}` : ''));
  alan(dl, 'Son ileti', r.son_ileti);
  alan(dl, 'Bitiş', r.bitis);
  if (!r.etkin) alan(dl, 'Kapatan', [r.kapatan, tarihYazi(r.kapanma)].filter(Boolean).join(' · '));
  k.kok.append(dl);
  if (r.etkin) {
    const d = dugmeYap('Kapat', 'tehlikeli');
    d.addEventListener('click', () => sor(k, `#${r.id} kapatılsın mı? ${r.ajan} ajanının bu alıcılara bu türdeki postası yeniden onayınıza gelir.`, 'Evet, kapat', 'tehlikeli ana',
      () => istek('/api/ortak/oto-onay/kapat', { id: r.id })));
    k.eylem.append(d);
    if (r.bitis) {                                    // bitiş günü olan kural: süresiz yapılabilir (gün koymak servis ucunda var, pencerede henüz yok)
      const b = dugmeYap('Bitişi kaldır');
      b.addEventListener('click', () => sor(k, `#${r.id} süresiz olsun mu? Bitiş günü (${r.bitis}) kalkar.`, 'Evet, süresiz yap', 'ana',
        () => istek('/api/ortak/oto-onay/bitis', { id: r.id, bitis: null })));
      k.eylem.append(b);
    }
    k.eylem.append(k.not); k.kok.append(k.eylem);
  } else {
    const d = dugmeYap('Yeniden aç');
    d.addEventListener('click', () => sor(k, `#${r.id} yeniden açılsın mı? ${r.ajan} ajanının bu alıcılara bu türdeki postası yine sormadan gider.`, 'Evet, yeniden aç', 'ana',
      () => istek('/api/ortak/oto-onay/ac', { id: r.id })));
    k.eylem.append(d, k.not); k.kok.append(k.eylem);
  }
  return k.kok;
}

function devirKarti(x) {
  const uyari = x.durum === 'birakildi' || x.durum === 'hesap_siniri';
  const k = kartIskelet(x.gorev, x.ajan_gorunen || x.ajan, [[DEVIR_DURUM[x.durum] || x.durum || 'bekliyor', uyari]], devirBekleme(x, Date.now()));
  if (x.durum === 'birakildi') k.kok.dataset.soluk = '1'; else if (x.durum === 'calisiyor') k.kok.dataset.durum = 'cevrimici';
  if (x.acildi) k.bas.lastChild.title = tarihYazi(x.acildi);
  const dl = el('dl', 'oy-alan'), son = Number(x.son);
  alan(dl, 'Görev', gorevBagi(x.gorev, x.gorev_url));
  alan(dl, 'Neden', x.neden);
  alan(dl, 'Deneme', `${Number(x.deneme) || 0}/${Number(x.deneme_sinir) || 2}` + (x.elle ? ' · elle başlatıldı' : '') + (son > 0 ? ' · son ' + tarihYazi(new Date(son * 1000).toISOString()) : ''));
  k.kok.append(el('div', 'oy-konu', x.baslik || '(başlık yok)'), dl, k.eylem);
  const eylemler = devirEylemleri(x);
  if (eylemler.includes('baslat')) {
    const d = dugmeYap('Şimdi başlat', 'ana');
    d.addEventListener('click', () => sor(k, `${x.gorev} şimdi başlatılsın mı? Maestro ayrı, kısıtlı bir oturumda görevi okur ve sonucu ajana yazar; yazma, gönderme gibi adımları yapmaz, sonuçta belirtir. Günlük sınır ve hesap sınırı geçerlidir.`,
      'Evet, başlat', 'ana', () => istek('/api/ortak/devir/' + x.gorev + '/baslat', {})));
    k.eylem.append(d);
  }
  if (eylemler.includes('birak')) {
    const d = dugmeYap('Bırak', 'tehlikeli');
    d.addEventListener('click', () => sor(k, `${x.gorev} bırakılsın mı? Listeden kalkar, Maestro bu devri kendiliğinden denemez; Ortak'taki devir açık kalır, Engine'e bir şey gitmez.`,
      'Evet, bırak', 'tehlikeli ana', () => istek('/api/ortak/devir/' + x.gorev + '/birak', {})));
    k.eylem.append(d);
  }
  k.eylem.append(el('div', 'ag-not', 'Ana oturumda yürütmek için sohbete yazın.'), k.not);
  return k.kok;
}

function yolKarti(y) {
  const k = kartIskelet('#' + y.id, y.baslik, [[YOL_DURUM[y.durum] || y.durum, y.durum === 'oneri']], `${y.kullanim || 0} kullanım`);
  if (y.durum === 'emekli' || y.durum === 'reddedildi') k.kok.dataset.soluk = '1'; else if (y.durum === 'onayli') k.kok.dataset.durum = 'cevrimici';
  const dl = el('dl', 'oy-alan');
  alan(dl, 'Tetik', y.tetik);
  alan(dl, 'Sahip ajan', y.sahip_ajan || '–');
  alan(dl, 'Öneren', [y.oneren, tarihYazi(y.olusturma)].filter(Boolean).join(' · '));
  alan(dl, 'Görev', gorevBagi(y.kaynak_gorev, y.gorev_url));
  if (y.son_kullanim) alan(dl, 'Son kullanım', tarihYazi(y.son_kullanim));
  k.kok.append(dl, k.eylem);
  const kutu = acKapa(k, 'yol:' + y.id, 'Adımları gizle', `Adımlar (${dizi(y.adimlar).length})`, (hedef) => {
    const ol = el('ol'), ek = el('dl', 'oy-alan');
    for (const a of dizi(y.adimlar)) ol.append(el('li', null, a));
    alan(ek, 'Sözcükler', dizi(y.sozcukler).join(', '));
    alan(ek, 'Araçlar', dizi(y.araclar).join(', '));
    alan(ek, 'Dikkat', y.tuzaklar); alan(ek, 'Üslup', y.uslup); alan(ek, 'Muhatap', y.muhatap); alan(ek, 'Not', y.notu);
    hedef.replaceChildren(ol, ek);
  });
  const eylemler = yolEylemleri(y);
  if (eylemler.includes('onayla')) {
    const d = dugmeYap('Onayla', 'ana');
    d.addEventListener('click', () => sor(k, `Yol #${y.id} onaylansın mı? Eşleşen görevlere eklenmeye başlar.`, 'Evet, onayla', 'ana', () => istek('/api/ortak/yol/karar', { id: y.id, karar: 'onayla', surum: y.onay_surum == null ? undefined : y.onay_surum })));
    k.eylem.append(d);
  }
  if (eylemler.includes('reddet')) {
    const d = dugmeYap('Reddet', 'tehlikeli');
    d.addEventListener('click', () => sor(k, `Yol #${y.id} reddedilsin mi?`, 'Evet, reddet', 'tehlikeli ana', () => istek('/api/ortak/yol/karar', { id: y.id, karar: 'reddet' })));
    k.eylem.append(d);
  }
  if (eylemler.includes('emekli')) {
    const d = dugmeYap('Emekli et', 'tehlikeli');
    d.addEventListener('click', () => sor(k, `Yol #${y.id} emekli edilsin mi? Artık görevlere eklenmez ve aramada çıkmaz.`, 'Evet, emekli et', 'tehlikeli ana', () => istek('/api/ortak/yol/emekli', { id: y.id })));
    k.eylem.append(d);
  }
  k.eylem.append(k.not); k.kok.append(kutu);
  return k.kok;
}

// ---------- çizim ----------
function liste(kayitlar, kart, bosYazi) {
  if (!kayitlar.length) return [el('div', 'ag-bos', D.yuklendi ? bosYazi : D.erisim === false ? 'Liste alınamadı.' : 'yükleniyor…')];
  const l = el('div', 'ag-liste'); l.setAttribute('role', 'list'); l.append(...kayitlar.map(kart));
  return [l];
}
function acikDevirler() { const dv = D.devir; return dv && Array.isArray(dv.devirler) ? dv.devirler.filter((x) => !x.gizli) : []; }
function kapaliCiz() {                                // Ortak kapalı: her sekmede tek cümle; panelin yerel devir kaydı varsa o yine görünür
  const devirler = acikDevirler();
  for (const [ad] of SEKMELER) { SEKME[ad].sayi.hidden = true; SEKME[ad].pano.replaceChildren(el('div', 'ag-bos', ORTAK_KAPALI)); }
  if (devirler.length) SEKME.devir.pano.replaceChildren(...liste(devirler, devirKarti, ''));
}
function rozetYaz(r, n, vurgulu) { r.hidden = !D.yuklendi; r.textContent = String(n); r.dataset.durum = vurgulu && n > 0 ? 'bekliyor' : 'sifir'; }
function ciz() {
  const n = D.onaylar.length, yok = D.erisim === false;
  rozet.textContent = yok && !D.yuklendi ? '!' : D.yuklendi ? String(n) : '–';
  rozet.dataset.durum = yok && !D.yuklendi ? 'yok' : n > 0 ? 'bekliyor' : 'sifir';
  const baslikYazi = yok && !D.yuklendi ? 'Onaylar: Ortak servis yanıt vermiyor' : D.yuklendi ? `Onaylar: ${n} bekleyen` : D.kapali ? 'Onaylar: Ortak bağlı değil' : 'Onaylar';
  dugme.title = baslikYazi; dugme.setAttribute('aria-label', baslikYazi);
  if (!pencere.open || G.mesgul || G.soru) return;     // açık karar satırı / süren istek: yeniden çizme
  say.textContent = D.zaman ? 'güncellendi ' + tarihYazi(new Date(D.zaman).toISOString()).slice(6) : '';
  uyariKutu.hidden = !yok;
  if (yok) { uyariKutu.replaceChildren('Ubden Ortak servisine ulaşılamıyor: ' + D.neden, el('small', null, D.yuklendi ? 'Aşağıdaki liste son bilinen durumdur; kararlar şu an gönderilemeyebilir.' : 'Bir dakika içinde yeniden denenir.')); }
  if (D.kapali) { kapaliCiz(); return; }
  const oneri = D.yollar.filter((y) => y.durum === 'oneri').length, acikKural = D.kurallar.filter((r) => r.etkin);
  rozetYaz(SEKME.onay.sayi, n, true); rozetYaz(SEKME.oto.sayi, acikKural.length); rozetYaz(SEKME.yollar.sayi, oneri, true); SEKME.kullanim.sayi.hidden = true;
  SEKME.onay.pano.replaceChildren(...liste(D.onaylar, onayKarti, 'Bekleyen onay yok. Ajanların onay bekleyen istekleri (posta, WhatsApp, gizli değer, altyapı betiği, yol ve beceri önerileri) burada görünür.'));

  if (D.planlar.length) SEKME.onay.pano.append(el('h3', null, 'Zamanlanmış gönderimler'), ...liste(D.planlar, onayKarti, ''));

  const arac = el('div', 'oy-arac'), kutu = el('input'), etiket = el('label'); kutu.type = 'checkbox'; kutu.checked = G.kapalilar;
  kutu.addEventListener('change', () => { G.kapalilar = kutu.checked; ciz(); });
  etiket.append(kutu, `Kapalı kuralları göster (${D.kurallar.length - acikKural.length})`); arac.append(etiket);
  SEKME.oto.pano.replaceChildren(arac, ...liste(G.kapalilar ? D.kurallar : acikKural, kuralKarti,
    D.kurallar.length ? 'Açık kural yok.' : 'Oto onay kuralı yok. Bir onay isteğinde “Bu tür artık oto onaylı” ile açılır.'));

  SEKME.yollar.pano.replaceChildren(...liste(D.yollar, yolKarti, 'Yol kaydı yok. Ajanlar yinelenen işler için kısayol önerdiğinde burada görünür.'));

  const dv = D.devir, devirler = acikDevirler(), ust = devirUstSatir(dv), dArac = el('div', 'oy-arac');
  SEKME.devir.sayi.hidden = !dv; SEKME.devir.sayi.textContent = String(devirler.length); SEKME.devir.sayi.dataset.durum = devirler.length ? 'bekliyor' : 'sifir';
  if (dv && dv.gunluk) dArac.append(`Bugün ${Number(dv.gunluk.n) || 0}/${Number(dv.gunluk.sinir) || 0} otomatik oturum` + (dv.hesap ? ' · hesap sınırda: ' + dv.hesap : '')
    + (dv.ortak_hata ? ' · Ortak listesi alınamadı: ' + dv.ortak_hata : ''));
  SEKME.devir.pano.replaceChildren(...(ust ? [el('div', 'ag-not', ust)] : []), dArac, ...(devirler.length ? liste(devirler, devirKarti, '')
    : [el('div', 'ag-bos', dv ? "Bekleyen devir yok. Engine ajanları bir görevi Maestro'ya devrettiğinde burada görünür." : D.devirHata ? 'Devir listesi alınamadı: ' + D.devirHata : 'yükleniyor…')]));

  const kArac = el('div', 'oy-arac'), kYenile = dugmeYap('Yenile');
  kArac.append(D.kullanim ? 'Son 7 gün · hesaplandı ' + tarihYazi(D.kullanim.zaman) : '', kYenile);
  kYenile.addEventListener('click', () => { kYenile.disabled = true; yenile(true); });
  SEKME.kullanim.pano.replaceChildren(kArac, D.kullanim ? el('pre', 'oy-metin', D.kullanim.metin || '(özet boş)')
    : el('div', 'ag-bos', D.erisim === false ? 'Kullanım özeti alınamadı.' : 'yükleniyor…'));
}

if (!MASA) {
  setInterval(() => { if (pencere.open && !document.hidden && !D.kapali) yenile(); }, 60000);        // pencere açıkken 60 sn'de bir
  document.addEventListener('visibilitychange', () => { if (!document.hidden && !D.kapali && Date.now() - D.zaman > 60000) yenile(); });   // rozet: sekmeye dönünce
  window.addEventListener('hashchange', () => { const s = sekmeAdi(location.hash); if (s) ac(s); });
  // Devir olayı (konsol.js 'maestro-devir', 2026-12-13: yeni devir, durum satırı, oturum açıldı): açık pencere listeyi yeniden çeker; kapanan
  // devrin satırı ve düğmeleri kalmaz. Art arda gelen olaylar tek yenilemede toplanır. Kapalı pencere açılınca zaten yeniler (ac).
  let devirT = null;
  window.addEventListener('maestro-devir', () => { if (!pencere.open) return; clearTimeout(devirT); devirT = setTimeout(() => yenile(), 250); });
  const s = sekmeAdi(location.hash);
  if (s) ac(s); else yenile();
}

window.maestroOnaylar = { ac, bekleyen: () => D.onaylar.length };
