// gorevler.js — Görevler paneli (etkileşimli sohbet 3. aşama, 2026-12-14).
// Veri panelin görev defteridir (gorev_panel.py). Olaylar konsol.js'ten 'maestro-gorev' CustomEvent'iyle gelir (masa penceresinde hiç gelmez):
//   {t: 'gorev_liste', gorevler: [kayıt], bekleyenler, an}   bağlanınca yetkili liste (etkin görevler; arşiv ayrı uçtan)
//   {t: 'bekleyenler', toplam, metin, …}                     4. aşama özeti (bekleyenler.js çizer): burada yalnız başlık düğmesinin rozeti
//   {t: 'gorev_durum', gorev: kayıt}                          değişen görev (geçmişe yazılmaz)
//   {t: 'gorev_satir', id, olay, baslik, dugum, gecmis}        sohbet satırı: konsol.js düz yedek satırı (dugum) basar; burada görevi açan çipe döner
//   {t: 'kullanici', gorev: {id, eylem} | {id, odak}, balon}     sözün balonu: "GÖREV G-12" rozeti
// kayıt = gd.disa_aktar: ham kayıt + gorunum {durum, bayat, bayat_duzey, ilerleme {tamam, toplam}, simdiki, bekleyen, calisan, acik_alt}.
// Kayıt metinleri (başlık, özet, sonuç, adım, bekleme, geçmiş) modelin ya da üçüncü tarafın HAM metnidir: yalnız textContent; özniteliğe ve
// bağlantıya girmez. Yüzde gösterilmez: ilerleme "2/4 adım" ve adım dilimleri; ajan satırında gerçek veri (süre, araç, jeton).
// Düğmeler (tasarım 1.6; geçerlilik panelin gd.SOZ_GECERLI / GECIS'iyle aynı): iş başlatan / durduran / değiştiren düğme etiketli sözdür:
//   POST /api/gorevler/{id}/soz {eylem, metin (yalnız yorum), b, sesli, tts_model?}; etiketi ve cümleyi PANEL kurar, istemci cümle yollamaz.
//   Kayıt işaretleri modelsizdir: POST /api/gorevler/{id}/{arsivle|geri-al|gizle|kapat}. Kapı ekart.js'in yanıt isteğiyle aynı
//   (X-Maestro-Posta: 1, aynı kaynak). İstek sürerken düğmeler kilitli (çift tıklama tek istek); 409 / 429 kart içinde kısa satır; 403'te
//   "bu tarayıcıdan gönderilemedi" ve eşdeğer söz giriş kutusuna yazılır (GÖNDERİLMEZ; görev odağıyla).
// Odak: ayrıntısı açılan görev seçilidir; giriş kutusunun üstünde "G-12 hakkında ×". konsol.js bir sonraki yazılı söze `gorev: "G-12"`
//   koyar (odakAl: tek iletilik). Escape ayrıntıdan listeye döner, listede çekmeceyi kapatır; konsol.js acikPencere bu modülün acik()'ını sorar (sıradaki söze dokunulmaz).
// Rota: #gorev (liste), #gorev/G-12 (ayrıntı; yenilemede aynı görev, bilinmeyen kimlikte sessizce liste). Telefonda (≤760 px, duzen.js'in
//   telefon kipi) bölüm tam ekran çekmecedir. md.js'in gorev:// çipi başlığı window.maestroGorevler'den alır; liste değişince
//   'maestro-gorevler' olayı çipleri yeniler. Bu dosya hiçbir modülü içe almaz; stilini kendi ekler.
const MASA = typeof document !== 'undefined' && !!document.documentElement && document.documentElement.dataset.masa === '1';
export const KIMLIK = /^G-[1-9][0-9]{0,8}$/;
const ENGINE_NO = /^[A-Z][A-Z0-9]{1,9}-[1-9][0-9]{0,6}$/;   // Engine görevi: şirketin ön eki + numara (panelin /api/ortak/ajan-gorev ucuyla aynı kalıp)
const has = (o, a) => !!o && typeof o === 'object' && Object.prototype.hasOwnProperty.call(o, a);
const metin = (x) => (typeof x === 'string' ? x : x == null ? '' : String(x));
const dizi = (x) => (Array.isArray(x) ? x : []);
const tam = (x) => (Number.isInteger(x) && x >= 0 ? x : 0);
const kopya = (g) => { try { return JSON.parse(JSON.stringify(g)); } catch { return null; } };

// ====================================================================================================== saf kısım (DOM yok)
// GOREV-SAF-BAS (node'da sınanır: sunucu/posta/gorevler_sayfa.test.mjs)
export const DURUM_AD = { oneri: 'Önerildi', suruyor: 'Sürüyor', girdi: 'Girdi bekliyor', inceleme: 'İncelemeye hazır', durduruldu: 'Durduruldu',
  bitti: 'Bitti', vazgecildi: 'Vazgeçildi' };
export const ADIM_AD = { sirada: 'sırada', suruyor: 'sürüyor', bekliyor: 'bekliyor', tamam: 'tamam', hata: 'hata', atlandi: 'atlandı' };
const ADIM_SIMGE = { sirada: '○', suruyor: '◐', bekliyor: '‖', tamam: '✓', hata: '✕', atlandi: '↷' };
export const KOSU_AD = { suruyor: 'çalışıyor', tamam: 'bitti', hata: 'hata', koptu: 'koptu' };
export const GRUPLAR = [['bekleyen', 'Sizi bekleyen'], ['suruyor', 'Sürüyor'], ['oneri', 'Önerilen'], ['durduruldu', 'Durduruldu'], ['gecmis', 'Geçmiş']];
const GRUP = { girdi: 'bekleyen', inceleme: 'bekleyen', suruyor: 'suruyor', oneri: 'oneri', durduruldu: 'durduruldu', bitti: 'gecmis', vazgecildi: 'gecmis' };
export const SATIR_OLAY = { acildi: 'Yeni görev', oneri: 'Önerilen görev', girdi: 'Girdi bekliyor', inceleme: 'İncelemeye hazır', bitti: 'Görev bitti' };
// Etiketli söz: görünen durum (gorunum.durum) → düğme. Sıra çizim sırasıdır; yorum en sonda (işaretlerden sonra).
export const SOZ = {
  baslat: { yazi: 'Başlat', durum: ['oneri'], ipucu: 'Maestro bu öneriyi başlatır' },
  surdur: { yazi: 'Sürdür', durum: ['girdi', 'durduruldu'], ipucu: 'Maestro görevi sürdürür' },
  durdur: { yazi: 'Durdur', durum: ['suruyor', 'girdi'], ipucu: 'Maestro sıradaki adıma geçmez; süren alt ajan kendi işini bitirir. Süren turu kesmez.' },
  bitir: { yazi: 'Tamamla', durum: ['suruyor', 'girdi'], ipucu: 'Maestro görevi tamamlayıp kapatır' },
  vazgec: { yazi: 'Vazgeç', durum: ['suruyor', 'girdi', 'durduruldu'], ipucu: 'Maestro süren işi bırakır ve görevi kapatır' },
  yorum: { yazi: 'Yorum yaz', durum: ['oneri', 'suruyor', 'girdi', 'inceleme', 'durduruldu', 'bitti', 'vazgecildi'], ipucu: 'Yorumunuz bu görevin etiketiyle Maestro\'ya gider' },
};
// Modelsiz kayıt işareti: kayıt durumu (g.durum) → düğme; geri-al yalnız arşivdeki görevde.
export const ISARET = {
  kapat: { yazi: 'İncelemeyi kapat', kayit: ['inceleme'], ipucu: 'Gördüm: görev biter; Maestro\'ya yalnız sonraki turda kısa not gider' },
  gizle: { yazi: 'Öneriyi gizle', kayit: ['oneri'], ipucu: 'Öneri kapanır; Maestro\'ya söz gitmez' },
  arsivle: { yazi: 'Arşivle', kayit: ['bitti', 'vazgecildi'], ipucu: 'Görev arşive taşınır' },
  'geri-al': { yazi: 'Arşivden çıkar', kayit: [], ipucu: 'Görev Geçmiş\'e döner' },
};
export const ILETI = { iletiliyor: 'İletiliyor…', isleniyor: 'İşleniyor…', iletildi: 'İletildi; Maestro sırası gelince yanıtlar', sirada: (n) => `İletildi; önünde ${n} iş var`,
  kapi: 'Bu tarayıcıdan gönderilemedi (doğrulama yok).', kapiSoz: 'Eşdeğer söz giriş kutusuna yazıldı; gözden geçirip gönderin.',
  kapiIsaret: 'Sayfayı yenileyip yeniden deneyin.', mesgul: 'Maestro meşgul (kuyruk dolu); birazdan yeniden deneyin.', ag: 'Bağlantı kurulamadı; yeniden deneyin.',
  yok: 'Görev bulunamadı.', altAcik: 'İncelemeyi kapatmak için önce açık alt görevler kapanmalı: ', sohbetYok: 'Sohbette bu göreve ait satır yok; yazdığınız ilk söz bu görevle gider.',
  zaman: 'Yanıt gelmedi; durumu görev kartından izleyin, gerekirse yeniden deneyin.' };
export const SURE = { istek: 15000, ileti: 8000 };   // ms: POST zaman aşımı; başarı iletisinin en uzun ömrü (sonraki görev olayında daha önce kalkar)
// 403'te giriş kutusuna yazılan eşdeğer söz (etiketsiz; sahibi olağan sözle gönderir). Kayıt metni (başlık) girmez: görev odağı kayıt satırını panel ekler.
const ESDEGER = { baslat: 'görevini başlat.', surdur: 'görevini sürdür.', durdur: 'görevini durdur; sıradaki adıma geçme.', bitir: 'görevini tamamlayıp kapat.',
  vazgec: 'görevinden vazgeçtim; süren işi bırak ve görevi kapat.' };

export function gecerli(g) { return !!g && typeof g === 'object' && KIMLIK.test(metin(g.id)) && typeof g.baslik === 'string' && has(DURUM_AD, g.durum); }
export function gorunen(g) {                         // görünen durum (kayıtta suruyor iken bekleyen bir şey varsa "girdi")
  const d = g && g.gorunum && typeof g.gorunum.durum === 'string' ? g.gorunum.durum : metin(g && g.durum);
  return has(DURUM_AD, d) ? d : '';
}
export function grupAdi(g) { return GRUP[gorunen(g)] || 'gecmis'; }
const no = (g) => Number(metin(g.id).slice(2)) || 0;
export function grupla(l) {                          // {bekleyen, suruyor, oneri, durduruldu, gecmis}: her grupta en son güncellenen önce
  const o = Object.fromEntries(GRUPLAR.map(([a]) => [a, []]));
  for (const g of dizi(l)) if (gecerli(g) && !g.arsiv) o[grupAdi(g)].push(g);
  for (const k in o) o[k].sort((a, b) => (tam(b.guncellendi) - tam(a.guncellendi)) || (no(b) - no(a)));
  return o;
}
export function ilerleme(g) {                        // {tamam, toplam}: görünümden; yoksa adımlardan (tamam + atlandı)
  const i = g && g.gorunum && g.gorunum.ilerleme;
  if (i && Number.isInteger(i.tamam) && Number.isInteger(i.toplam)) return { tamam: Math.max(0, i.tamam), toplam: Math.max(0, i.toplam) };
  const a = dizi(g && g.adimlar);
  return { tamam: a.filter((x) => x && (x.durum === 'tamam' || x.durum === 'atlandi')).length, toplam: a.length };
}
export function ilerlemeYazi(g) { const i = ilerleme(g); return i.toplam ? `${Math.min(i.tamam, i.toplam)}/${i.toplam} adım` : ''; }
export function sureYazi(sn) {                       // 12 sn · 3 dk 12 sn · 2 sa 5 dk
  sn = Math.max(0, Math.floor(Number(sn) || 0));
  if (sn < 60) return sn + ' sn';
  const dk = Math.floor(sn / 60);
  if (dk < 60) return dk + ' dk' + (sn % 60 ? ' ' + (sn % 60) + ' sn' : '');
  return Math.floor(dk / 60) + ' sa' + (dk % 60 ? ' ' + (dk % 60) + ' dk' : '');
}
export function onceYazi(an, simdi) {                // az önce · 12 dk önce · 19 sa. önce · 3 gün önce
  const t = Number(an), s = Number(simdi);
  if (!Number.isFinite(t) || t <= 0 || !Number.isFinite(s)) return '';
  const dk = Math.max(0, Math.floor((s - t) / 60));
  return dk < 1 ? 'az önce' : dk < 60 ? dk + ' dk önce' : dk < 1440 ? Math.floor(dk / 60) + ' sa. önce' : Math.floor(dk / 1440) + ' gün önce';
}
export function durumSatiri(g, simdi) {             // "Durduruldu · 19 sa. önce güncellendi"
  const o = onceYazi(g && g.guncellendi, simdi);
  return [DURUM_AD[gorunen(g)] || '', o ? o + ' güncellendi' : ''].filter(Boolean).join(' · ');
}
export function bayatYazi(g) {
  const d = g && g.gorunum ? metin(g.gorunum.bayat_duzey) : '';
  return d === 'rozet' ? 'güncellenmedi' : d === 'durdur' ? 'uzun süredir güncellenmedi' : '';
}
export function bekleyenYazi(x) {                  // gorunum.bekleyen öğesi → satır (metin ham: yalnız textContent)
  if (!x || typeof x !== 'object') return '';
  if (x.tur === 'bekle') return (Number.isInteger(x.adim) ? 'Adım ' + x.adim + ' bekliyor' : 'Bekliyor') + (x.metin ? ': ' + metin(x.metin) : '');
  if (x.tur === 'engine_engel') return 'Engine görevi ' + metin(x.id) + " engellendi; Engine'de girdi bekliyor";
  if (x.tur === 'devir') return 'Açık devir: ' + metin(x.id);
  if (x.tur === 'kart') return 'Yanıt bekleyen kart: ' + metin(x.id);
  if (x.tur === 'ortak_onay') return 'Ortak onayı ' + metin(x.id) + (x.gorev ? ' (' + metin(x.gorev) + ')' : '');
  if (x.tur === 'yerel_onay') return 'Onay kartı bekliyor';
  return '';
}
// Görünen duruma göre düğmeler → {dugmeler: [{ad, tur: 'soz'|'isaret', yazi, ipucu, uc}], not}. not: gizlenen düğmenin nedeni.
export function dugmeTablosu(g) {
  if (!gecerli(g)) return { dugmeler: [], not: '' };
  const uc = (s) => '/api/gorevler/' + g.id + '/' + s;
  if (g.arsiv) return { dugmeler: [{ ad: 'geri-al', tur: 'isaret', yazi: ISARET['geri-al'].yazi, ipucu: ISARET['geri-al'].ipucu, uc: uc('geri-al') }], not: '' };
  const d = gorunen(g), l = [];
  let not = '';
  for (const [ad, s] of Object.entries(SOZ)) if (ad !== 'yorum' && s.durum.includes(d)) l.push({ ad, tur: 'soz', yazi: s.yazi, ipucu: s.ipucu, uc: uc('soz') });
  for (const [ad, s] of Object.entries(ISARET)) {
    if (!s.kayit.includes(g.durum)) continue;
    const acikAlt = ad === 'kapat' ? dizi(g.gorunum && g.gorunum.acik_alt).filter((x) => KIMLIK.test(metin(x))) : [];
    if (acikAlt.length) { not = ILETI.altAcik + acikAlt.join(', '); continue; }   // panel 409 verirdi: düğme yok, neden görünür
    l.push({ ad, tur: 'isaret', yazi: s.yazi, ipucu: s.ipucu, uc: uc(ad) });
  }
  if (SOZ.yorum.durum.includes(d)) l.push({ ad: 'yorum', tur: 'soz', yazi: SOZ.yorum.yazi, ipucu: SOZ.yorum.ipucu, uc: uc('soz') });
  return { dugmeler: l, not };
}
// /soz gövdesi: istemciden yalnız eylemin adı (yorumda sahibin metni), bağlantı kimliği ve ses seçimi. Etiket ve cümle panelindir.
export function sozGovdesi(eylem, yorum, s = {}) {
  const g = { eylem: metin(eylem), b: /^([0-9a-f]{12})?$/.test(metin(s.b)) ? metin(s.b) : '', sesli: s.sesli === true };
  if (eylem === 'yorum') g.metin = metin(yorum);
  if (g.sesli && /^[A-Za-z0-9_.-]{1,64}$/.test(metin(s.tts))) g.tts_model = s.tts;
  return g;
}
export function esdegerSoz(id, eylem, yorum) { return eylem === 'yorum' ? metin(yorum).trim() : has(ESDEGER, eylem) && KIMLIK.test(metin(id)) ? id + ' ' + ESDEGER[eylem] : ''; }
export function rotaCoz(h) {                         // "#gorev" | "#gorev/G-12" → {id} ('' liste); başka adres null; bozuk kimlik → liste
  const m = /^#gorev(?:\/(.*))?$/.exec(metin(h));
  return m ? { id: KIMLIK.test(metin(m[1])) ? m[1] : '' } : null;
}
// GOREV-SAF-SON

// ====================================================================================================== sayfa (tarayıcı)
const D = { gorevler: new Map(), arsiv: new Map(), arsivYuklendi: false, ilk: false, fark: 0, acik: false, cekmece: false, ayrinti: '', odak: '',
  rota: null, gecmisAcik: false, adimGizli: new Set(), tarihceAcik: new Set(), tarihce: null, satirlar: new Set(), x: new Map(), imza: '', sureler: [],
  bk: null, bkYazi: '' };   // bk: Bekleyenler toplamı (rozet; yoksa sizi bekleyen görev sayısı), bkYazi: özetin sayı satırı (ipucu)
// gorevler / arsiv: kimlik → {g, alindi}; adimGizli / tarihceAcik: görev başına açık-kapalı (yeniden çizimde korunur); satirlar: sohbetteki görev satırları
const $ = (id) => (typeof document !== 'undefined' ? document.getElementById(id) : null);
const simdi = () => Date.now() / 1000 + D.fark;
const kayit = (id) => (D.gorevler.get(id) || D.arsiv.get(id) || {}).g || null;
const alindi = (id) => (D.gorevler.get(id) || D.arsiv.get(id) || {}).alindi || Date.now() / 1000;
const telefon = () => { try { return !!(window.matchMedia && window.matchMedia('(max-width:760px)').matches); } catch { return false; } };
const govdeAcik = () => (telefon() ? D.cekmece : D.acik);
function xAl(id) {                                   // görevin istemci durumu (istek, ileti, yorum formu, Engine canlı durumu)
  let x = D.x.get(id);
  if (!x) { x = { istekte: false, ileti: '', hata: false, son: null, yorumAcik: false, yorumMetin: '', engine: new Map() }; D.x.set(id, x); }
  return x;
}
function el(ad, sinif, yazi) { const e = document.createElement(ad); if (sinif) e.className = sinif; if (yazi != null) e.textContent = yazi; return e; }
function kilitle(b, k) { b.disabled = !!k; b.setAttribute('aria-disabled', k ? 'true' : 'false'); }
function dugme(yazi, sinif, odak, fn) {
  const b = el('button', sinif, yazi);
  b.type = 'button';
  if (odak) b.dataset.odak = odak;
  b.addEventListener('click', (e) => { if (b.disabled || b.getAttribute('aria-disabled') === 'true') return; fn(e); });
  return b;
}
function simge(yollar) {                             // sabit çizgi simge (veri değil)
  const s = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  for (const [a, v] of [['viewBox', '0 0 24 24'], ['width', '16'], ['height', '16'], ['fill', 'none'], ['stroke', 'currentColor'], ['stroke-width', '1.8'],
    ['stroke-linecap', 'round'], ['stroke-linejoin', 'round'], ['aria-hidden', 'true']]) s.setAttribute(a, v);
  for (const d of yollar) { const p = document.createElementNS('http://www.w3.org/2000/svg', 'path'); p.setAttribute('d', d); s.append(p); }
  return s;
}

// ---------------------------------------------------------------------------------------------------- olaylar
function koy(g, an) {
  if (!gecerli(g)) return false;
  if (g.arsiv) { D.gorevler.delete(g.id); if (D.arsivYuklendi || D.ayrinti === g.id) D.arsiv.set(g.id, { g, alindi: an }); else D.arsiv.delete(g.id); }
  else { D.arsiv.delete(g.id); D.gorevler.set(g.id, { g, alindi: an }); }
  return true;
}
function temizle() {                                 // kaybolan görevin ayrıntısı kalmaz; odak yalnız etkin (arşivde olmayan) görevde
  if (D.ayrinti && !kayit(D.ayrinti)) D.ayrinti = '';
  if (D.odak && !D.gorevler.has(D.odak)) D.odak = '';
}
function iletiSil(id) {                              // başarı iletisi kalıcı değil: o görevin sonraki olayında kalkar
  const x = D.x.get(id);
  if (!x || !x.gecici) return false;
  x.ileti = ''; x.gecici = false;
  return true;
}
export function isle(o) {
  if (!o || typeof o !== 'object' || MASA || typeof document === 'undefined') return;
  const an = Date.now() / 1000;
  if (o.t === 'gorev_liste' || o.t === 'bekleyenler') {   // rozet: Bekleyenler toplamı (yalnız tam sayı; tuhaf özet yok sayılır)
    const b = o.t === 'bekleyenler' ? o : o.bekleyenler, v = !!b && typeof b === 'object' && Number.isInteger(b.toplam) && b.toplam >= 0;
    D.bk = v ? b.toplam : null; D.bkYazi = v ? metin(b.metin).slice(0, 120) : '';
    if (o.t === 'bekleyenler') { ciz(); return; }
  }
  if (o.t === 'gorev_liste') {
    D.gorevler = new Map();
    for (const g of dizi(o.gorevler)) if (gecerli(g) && !g.arsiv) D.gorevler.set(g.id, { g, alindi: an });
    if (Number.isFinite(o.an) && o.an > 0) D.fark = o.an - an;
    D.ilk = true;
    temizle();
    if (D.rota) { const r = D.rota; D.rota = null; rotaUygula(r); }
  } else if (o.t === 'gorev_durum') { if (!koy(o.gorev, an)) return; temizle(); iletiSil(o.gorev.id); }
  else if (o.t === 'gorev_satir') { satirCiz(o); if (iletiSil(metin(o.id))) ciz(); return; }
  else if (o.t === 'kullanici') { rozetKoy(o); return; }
  else return;
  ciz();
  cipleriYenile();
}
function satirCiz(o) {                               // konsol.js'in düz yedek satırı → "Yeni görev · [G-12 SEO çalışması]" (tıklanınca görevi açar)
  const d = o.dugum, id = metin(o.id);
  if (!d || typeof d.append !== 'function' || !KIMLIK.test(id)) return;
  d.textContent = '';
  d.classList.add('gv-satir');
  d.dataset.gorev = id;
  const b = dugme(null, 'gv-satir-cip', '', () => ac(id));
  b.title = 'Görevi aç';
  d._gorevSatir = { id, baslik: metin(o.baslik), ad: el('span', 'gv-satir-ad') };   // başlık defterden (güncel); defterde yoksa olaydaki
  b.append(el('span', 'gv-satir-no', id), d._gorevSatir.ad);
  d.append(el('span', 'gv-satir-olay', has(SATIR_OLAY, o.olay) ? SATIR_OLAY[o.olay] : 'Görev'), b);
  D.satirlar.add(d);
  satirAdi(d);
}
function satirAdi(d) { const s = d._gorevSatir, g = kayit(s.id); s.ad.textContent = (g && g.baslik) || s.baslik || s.id; }
function satirlariYenile() { for (const d of D.satirlar) { if (d.isConnected === false) D.satirlar.delete(d); else satirAdi(d); } }
function rozetKoy(o) {                               // görev sözünün balonu: "GÖREV G-12" (ekart'ın KART rozeti emsali)
  const b = o.balon, id = metin(o.gorev && typeof o.gorev === 'object' ? o.gorev.id : o.gorev);
  if (!b || typeof b.prepend !== 'function' || !KIMLIK.test(id) || b._gorevRozet) return;
  b._gorevRozet = true;
  b.dataset.gorev = id;
  const s = el('span', 'mikS', 'GÖREV ' + id);
  s.dataset.rozet = 'gorev';
  b.prepend(s);
}
function cipleriYenile() {                           // md.js gorev:// çipleri: başlık / durum değişince bir kez
  let imza = '';
  for (const [id, r] of [...D.gorevler, ...D.arsiv]) imza += id + '\u0000' + r.g.baslik + '\u0000' + gorunen(r.g) + '\u0001';
  if (imza === D.imza) return;
  D.imza = imza;
  satirlariYenile();
  try { window.dispatchEvent(new CustomEvent('maestro-gorevler')); } catch { /* olay yoksa çipler sonraki çizimde */ }
}

// ---------------------------------------------------------------------------------------------------- açma, kapatma, rota, odak
function rotaYaz() {                                 // ciz'in sonunda: yalnız görev rotasını yazar / siler; başka pencerelerin adresine dokunmaz
  if (D.rota) return;                                // ilk liste gelmeden adres korunur (yenilemede aynı görev)
  try {
    const h = metin(window.location.hash), bizim = !h || rotaCoz(h);
    const yeni = govdeAcik() ? (D.ayrinti ? '#gorev/' + D.ayrinti : '#gorev') : '';
    if (!bizim || h === yeni) return;
    window.history.replaceState(null, '', yeni || window.location.pathname + window.location.search);
  } catch { /* adres çubuğu yoksa durum yine bellekte */ }
}
function panelAc() { if (telefon()) D.cekmece = true; else D.acik = true; }
function ackapa() {                                  // başlık düğmesi ve şerit: aç / kapat (kapanınca seçili görev kalır)
  if (!govdeAcik()) { panelAc(); ciz(true); return; }
  cekmeceKapat();
}
export async function ac(id) {                       // dışa açık: id yoksa liste; bilinmeyen kimlik panelden sorulur, yoksa sessizce liste
  if (MASA || !BOLUM) return false;
  id = metin(id);
  if (id && !KIMLIK.test(id)) id = '';
  if (id && !kayit(id)) {
    try {
      const r = await fetch('/api/gorevler/' + id, { credentials: 'same-origin', cache: 'no-store' });
      const j = r.ok ? await r.json() : null;
      if (j && gecerli(j.gorev) && j.gorev.id === id) { if (j.gorev.arsiv) D.arsiv.set(id, { g: j.gorev, alindi: Date.now() / 1000 }); else koy(j.gorev, Date.now() / 1000); }
    } catch { /* ağ yok: liste */ }
    if (!kayit(id)) id = '';
  }
  panelAc();
  if (id !== D.ayrinti) { const eski = D.ayrinti; D.ayrinti = id; if (!id && D.odak === eski) D.odak = ''; }
  if (id && D.gorevler.has(id)) D.odak = id;         // seçili (etkin) görev: sonraki yazılı söz bu görevle gider (tek iletilik)
  ciz(true);
  return !!id;
}
function listeye() { if (D.odak === D.ayrinti) D.odak = ''; D.ayrinti = ''; ciz(true); }
export function kapat() {                            // dışa açık: ayrıntı ve panel kapanır
  if (MASA || !BOLUM) return;
  if (D.odak === D.ayrinti) D.odak = '';
  D.ayrinti = ''; D.acik = false; D.cekmece = false;
  ciz();
}
function cekmeceKapat() {                            // çekmece kapanır, seçili görev (ve odak) kalır: sahibi sohbete yazabilsin
  D.acik = false; D.cekmece = false; ciz();
  try { if (USTD) USTD.focus(); } catch { /* */ }
}
function rotaUygula(r) {
  if (!D.ilk) { D.rota = r; return; }                // liste gelmeden bilinmeyen sayılmaz
  ac(r.id);
}
export function acik() { return !!BOLUM && !MASA && govdeAcik(); }
function ustKatmanBaska() {                          // konsol.js acikPencere ile aynı öncelik: modal → gösterim penceresi → posta önizlemesi → görev
  try {
    const p = window.maestroPencere, q = window.maestroPosta;
    return !!(typeof document.querySelector === 'function' && document.querySelector('dialog[open]')) || !!(p && p.liste().length) || !!(q && q.liste().length);
  } catch { return true; }                           // okunamazsa: emin değilsek kapatmayız
}
function odakCiz() {
  if (!ODAK) return;
  const r = D.gorevler.get(D.odak), g = r ? r.g : null;   // arşive giden / listeden düşen görevin göstergesi kalmaz
  if (D.odak && !g) D.odak = '';
  ODAK.hidden = !D.odak;
  ODAK_NO.textContent = D.odak ? D.odak + ' hakkında' : '';
  ODAK_AD.textContent = g ? g.baslik : '';
}
function odakAl() { const k = D.odak; D.odak = ''; odakCiz(); return k; }
function yaziyaKoy(s) {                              // ekart.js duzenle emsali: kutudaki yazı silinmez, başına eklenir; GÖNDERİLMEZ
  const y = $('yazi');
  if (!y || !s) return false;
  const v = typeof y.value === 'string' ? y.value : '';
  y.value = !v.trim() ? s : v.startsWith(s) ? v : s + ' ' + v;
  try { y.dispatchEvent(new Event('input', { bubbles: true })); } catch { /* olay yoksa yalnız değer */ }
  try { y.focus(); const n = y.value.length; y.setSelectionRange(n, n); } catch { /* */ }
  return true;
}
function sohbetiAc(id) {                             // sohbette bu göreve ait son satıra kaydırır; yoksa görevi odak yapar ve söyler
  if (D.gorevler.has(id)) D.odak = id;
  const akis = $('akis');
  let son = null;
  try { for (const d of akis ? akis.querySelectorAll('[data-gorev]') : []) if (d.dataset && d.dataset.gorev === id) son = d; } catch { son = null; }
  if (telefon()) D.cekmece = false;
  if (son) {
    try { son.scrollIntoView({ block: 'center', behavior: 'smooth' }); } catch { /* */ }
    son.classList.add('gv-vurgu');
    const t = setTimeout(() => son.classList.remove('gv-vurgu'), 1600);
    if (t && typeof t.unref === 'function') t.unref();
  } else { const x = xAl(id); x.ileti = ILETI.sohbetYok; x.hata = false; }
  ciz();
  const y = $('yazi');
  try { if (y) y.focus(); } catch { /* */ }
}
function gezin(adim) {                               // ‹ › : açık görevler arasında (listedeki sırayla)
  const l = gezinti(), i = l.indexOf(D.ayrinti);
  if (i < 0 || l.length < 2) return;
  const id = l[(i + adim + l.length) % l.length];
  D.ayrinti = id; D.odak = id;
  ciz(true);
}
function gezinti() { const o = grupla([...D.gorevler.values()].map((r) => r.g)); return [...o.bekleyen, ...o.suruyor, ...o.oneri, ...o.durduruldu].map((g) => g.id); }

// ---------------------------------------------------------------------------------------------------- istekler
function sesliAcik() { const e = $('sesliYanit'); return !!(e && e.checked === true); }
function ttsModel() { const e = $('aTts'); return e && typeof e.value === 'string' ? e.value : ''; }
function bid() { try { const e = window.maestroEkart; return e && typeof e.bid === 'function' ? metin(e.bid()) : ''; } catch { return ''; } }
async function istek(g, b, yorum) {                  // b: dugmeTablosu öğesi. Görev başına tek istek; durum yalnız sunucunun olayıyla değişir
  const x = xAl(g.id);
  if (x.istekte) return { gitti: false, durum: 0 };
  if (b.ad === 'yorum' && !metin(yorum).trim()) return { gitti: false, durum: 0 };
  x.istekte = true; x.ileti = b.tur === 'soz' ? ILETI.iletiliyor : ILETI.isleniyor; x.hata = false; x.gecici = false;
  ciz();
  const govde = b.tur === 'soz' ? sozGovdesi(b.ad, yorum, { b: bid(), sesli: sesliAcik(), tts: ttsModel() }) : {};
  const ab = typeof AbortController === 'function' ? new AbortController() : null;   // zaman aşımı: kart kilitli kalmasın
  const za = ab ? setTimeout(() => ab.abort(), SURE.istek) : null;
  let r = null, j = {}, asim = false;
  try {
    r = await fetch(b.uc, { method: 'POST', credentials: 'same-origin', cache: 'no-store', headers: { 'Content-Type': 'application/json', 'X-Maestro-Posta': '1' },
      body: JSON.stringify(govde), signal: ab ? ab.signal : undefined });
    j = await r.json().catch(() => ({}));
  } catch { r = null; asim = !!(ab && ab.signal.aborted); } finally { clearTimeout(za); }
  x.istekte = false;
  sonucIsle(g, x, b, r, j && typeof j === 'object' ? j : {}, yorum);
  if (asim) x.ileti = ILETI.zaman;
  ciz();
  duyur(x.ileti);
  return { gitti: !!(r && r.ok), durum: r ? r.status : 0 };
}
function sonucIsle(g, x, b, r, j, yorum) {
  const neden = metin(j.metin || j.neden).slice(0, 200);
  x.hata = true;
  if (!r) { x.ileti = ILETI.ag; return; }
  if (r.ok) {
    x.hata = false;
    if (b.tur === 'soz') {
      x.ileti = Number.isInteger(j.sirada) && j.sirada > 0 ? ILETI.sirada(j.sirada) : ILETI.iletildi;
      x.son = { ad: b.ad, an: Date.now() };          // panel aynı sözü 5 sn içinde yinelemez: düğme de o süre kilitli
      const t = setTimeout(() => ciz(), 5100);
      if (t && typeof t.unref === 'function') t.unref();
      if (b.ad === 'yorum') { x.yorumAcik = false; x.yorumMetin = ''; }
    } else {
      x.ileti = neden || 'Tamam';
      if (gecerli(j.gorev) && j.gorev.id === g.id) { koy(j.gorev, Date.now() / 1000); temizle(); cipleriYenile(); }
    }
    x.gecici = true;                                 // başarı iletisi: sonraki görev olayında ya da en geç SURE.ileti sonra kalkar
    const ileti = x.ileti, t2 = setTimeout(() => { if (x.gecici && x.ileti === ileti) { x.ileti = ''; x.gecici = false; ciz(); } }, SURE.ileti);
    if (t2 && typeof t2.unref === 'function') t2.unref();
    return;
  }
  if (r.status === 403) {                            // kapı: doğrulanmamış tarayıcı. Söz düğmesinin eşdeğeri kutuya (gönderilmez), görev odağıyla
    if (b.tur === 'soz' && yaziyaKoy(esdegerSoz(g.id, b.ad, yorum))) {
      x.ileti = ILETI.kapi + ' ' + ILETI.kapiSoz;
      if (D.gorevler.has(g.id)) D.odak = g.id;
      if (b.ad === 'yorum') { x.yorumAcik = false; x.yorumMetin = ''; }
    }
    else x.ileti = ILETI.kapi + ' ' + ILETI.kapiIsaret;
  } else if (r.status === 429) x.ileti = ILETI.mesgul;
  else if (r.status === 404) x.ileti = ILETI.yok;
  else x.ileti = (b.tur === 'soz' ? 'Gönderilmedi' : 'Yapılamadı') + (neden ? ': ' + neden : ` (HTTP ${r.status})`);
}
function duyur(s) { if (CANLI) CANLI.textContent = s || ''; }
async function arsivYukle() {
  try {
    const r = await fetch('/api/gorevler?arsiv=1', { credentials: 'same-origin', cache: 'no-store' }), j = r.ok ? await r.json() : null;
    if (!j || !Array.isArray(j.gorevler)) throw new Error('liste');
    D.arsiv = new Map();
    for (const g of j.gorevler) if (gecerli(g) && g.arsiv) D.arsiv.set(g.id, { g, alindi: Date.now() / 1000 });
    D.arsivYuklendi = true;
    cipleriYenile();
  } catch { duyur('Arşiv alınamadı.'); }
  ciz();
}
const ENGINE_DURUM = { backlog: 'bekleme listesinde', todo: 'yapılacak', in_progress: 'sürüyor', in_review: 'incelemede', blocked: 'engellendi', done: 'bitti', cancelled: 'iptal' };
async function engineDurum(id, no) {                 // ayrıntı açılınca bir kez (30 sn bellek): Engine görevinin durumu ve "Görevi aç ↗"
  const x = xAl(id), e = x.engine.get(no);
  if (e && (e.bekliyor || Date.now() - e.an < 30000)) return;
  x.engine.set(no, { bekliyor: true, an: Date.now() });
  let v = { durum: '', url: '', an: Date.now() };
  try {
    const r = await fetch('/api/ortak/ajan-gorev/' + no, { credentials: 'same-origin', cache: 'no-store' }), j = r.ok ? await r.json() : null;
    if (j && j.tamam) v = { durum: metin(j.durum).slice(0, 24), url: /^https:\/\/[^\s"'<>]+$/.test(metin(j.gorev_url)) ? j.gorev_url : '', an: Date.now() };
  } catch { /* durum okunamadı: bağ yine görünür */ }
  x.engine.set(no, v);
  if (D.ayrinti === id) ciz();
}

// ---------------------------------------------------------------------------------------------------- çizim
function nokta(d) { const s = el('span', 'gv-nokta'); s.setAttribute('aria-hidden', 'true'); s.dataset.durum = d; return s; }
function dilimler(g) {                               // parçalı adım çubuğu: her adım bir dilim, renk adımın durumu (yüzde yok)
  const a = dizi(g.adimlar).filter((x) => x && typeof x === 'object');
  if (!a.length) return null;
  const k = el('div', 'gv-dilimler');
  k.setAttribute('role', 'img');
  k.setAttribute('aria-label', ilerlemeYazi(g) + ' tamam');
  for (const x of a.slice(0, 20)) { const s = el('span', 'gv-dilim'); s.dataset.durum = has(ADIM_AD, x.durum) ? x.durum : 'sirada'; k.append(s); }
  return k;
}
function rozetler(g, kap) {
  const d = gorunen(g), b = bayatYazi(g);
  const r = el('span', 'gv-rozet', DURUM_AD[d] || '');
  r.dataset.durum = d;
  kap.append(r);
  const i = ilerlemeYazi(g);
  if (i) kap.append(el('span', 'gv-ilerleme', i));
  if (b) { const s = el('span', 'gv-bayat', b); s.title = g.gorunum.bayat_duzey === 'durdur' ? '72 saattir güncelleme yok' : '24 saattir güncelleme yok'; kap.append(s); }
}
function kosuSatiri(c, id, uzun) {                   // çok ajanlı kart (1.7): ad, iş, durum, geçen süre, araç (ve jeton); gerçek veri
  const li = el('li', 'gv-kosu');
  const d = has(KOSU_AD, c.durum) ? c.durum : 'suruyor';
  li.dataset.durum = d;
  const ust = el('div', 'gv-kosu-ust');
  ust.append(nokta(d), el('span', 'gv-kosu-ad', metin(c.ad) || 'alt ajan'), el('span', 'gv-kosu-is', metin(c.is)));
  const alt = el('div', 'gv-kosu-alt');
  const gecen = tam(c.gecen), sure = el('span', 'gv-kosu-sure', sureYazi(gecen));
  if (d === 'suruyor') D.sureler.push([sure, gecen, alindi(id)]);
  alt.append(el('span', 'gv-kosu-durum', KOSU_AD[d]), sure, el('span', 'gv-kosu-arac', tam(c.arac) + ' araç'));
  if (uzun && tam(c.jeton)) alt.append(el('span', 'gv-kosu-jeton', (tam(c.jeton) / 1000).toFixed(1) + 'k jeton'));
  li.append(ust, alt);
  if (d === 'suruyor') { const s = el('span', 'gv-kosu-serit'); s.setAttribute('aria-hidden', 'true'); li.append(s); }
  return li;
}
function kosular(g, uzun) {
  let l = dizi(g.gorunum && g.gorunum.calisan).filter((c) => c && typeof c === 'object');
  if (!uzun) l = l.filter((c) => c.durum === 'suruyor');
  if (!l.length) return null;
  const ul = el('ul', 'gv-kosular');
  ul.setAttribute('aria-label', 'Çalışan koşular');
  for (const c of l.slice(0, uzun ? 20 : 3)) ul.append(kosuSatiri(c, g.id, uzun));
  if (!uzun && l.length > 3) ul.append(el('li', 'gv-fazla', '+' + (l.length - 3) + ' koşu'));
  return ul;
}
function simdikiAdim(g) {
  const n = g.gorunum && Number.isInteger(g.gorunum.simdiki) ? g.gorunum.simdiki : 0, a = n ? dizi(g.adimlar)[n - 1] : null;
  return a && typeof a === 'object' ? a : null;
}
function kartCiz(g) {                                // liste kartı
  const li = el('li', 'gv-kart'), d = gorunen(g);
  li.dataset.id = g.id; li.dataset.durum = d;
  const bas = dugme(null, 'gv-kart-bas', 'k:' + g.id, () => ac(g.id));
  bas.append(nokta(d), el('span', 'gv-kart-ad', g.baslik), el('span', 'gv-no', g.id));
  const alt = el('div', 'gv-kart-alt');
  rozetler(g, alt);
  li.append(bas, alt);
  const dl = dilimler(g);
  if (dl) li.append(dl);
  const a = simdikiAdim(g);
  if (a && !g.arsiv && !['bitti', 'vazgecildi'].includes(g.durum)) li.append(el('div', 'gv-simdiki', 'Şimdi: ' + a.no + '. ' + metin(a.baslik) + ' · ' + (ADIM_AD[a.durum] || '')));
  const bk = dizi(g.gorunum && g.gorunum.bekleyen).map(bekleyenYazi).filter(Boolean);
  if (bk.length && grupAdi(g) === 'bekleyen') li.append(el('div', 'gv-bekleyen-kisa', bk[0] + (bk.length > 1 ? ' (+' + (bk.length - 1) + ')' : '')));
  const k = kosular(g, false);
  if (k) li.append(k);
  return li;
}
function listeCiz() {
  const o = grupla([...D.gorevler.values()].map((r) => r.g)), parca = [];
  let hic = true;
  for (const [ad, yazi] of GRUPLAR) {
    if (ad === 'gecmis') continue;
    if (!o[ad].length) continue;
    hic = false;
    const kap = el('section', 'gv-grup'), h = el('h4', 'gv-grup-bas');
    kap.dataset.grup = ad;
    h.append(el('span', null, yazi), el('span', 'gv-say', String(o[ad].length)));
    const ul = el('ul', 'gv-kartlar');
    for (const g of o[ad]) ul.append(kartCiz(g));
    kap.append(h, ul);
    parca.push(kap);
  }
  if (hic) parca.push(el('div', 'gv-bos', 'Açık görev yok.'));
  const gk = el('section', 'gv-grup gv-gecmis');
  gk.dataset.grup = 'gecmis';
  const t = dugme(`Geçmiş (${o.gecmis.length})`, 'gv-gecmis-dugme', 'gecmis', () => { D.gecmisAcik = !D.gecmisAcik; ciz(); });
  t.setAttribute('aria-expanded', String(D.gecmisAcik));
  gk.append(t);
  if (D.gecmisAcik) {
    const ul = el('ul', 'gv-kartlar');
    for (const g of o.gecmis) ul.append(kartCiz(g));
    gk.append(o.gecmis.length ? ul : el('div', 'gv-bos', 'Son 7 günde kapanan görev yok.'));
    if (!D.arsivYuklendi) gk.append(dugme('Arşivi göster', 'gv-ikincil', 'arsiv', arsivYukle));
    else {
      const ar = [...D.arsiv.values()].map((r) => r.g).sort((a, b) => no(b) - no(a)), ua = el('ul', 'gv-kartlar');
      for (const g of ar) ua.append(kartCiz(g));
      gk.append(el('h5', 'gv-arsiv-bas', 'Arşiv'), ar.length ? ua : el('div', 'gv-bos', 'Arşiv boş.'));
    }
  }
  parca.push(gk);
  return parca;
}
function adimSatiri(a) {
  const li = el('li', 'gv-adim'), d = has(ADIM_AD, a.durum) ? a.durum : 'sirada';
  li.dataset.durum = d;
  const s = el('span', 'gv-simge', ADIM_SIMGE[d]);
  s.setAttribute('role', 'img'); s.setAttribute('aria-label', ADIM_AD[d]);
  const m = el('div', 'gv-adim-metin');
  m.append(el('span', 'gv-adim-baslik', (Number.isInteger(a.no) ? a.no + '. ' : '') + metin(a.baslik)));
  const ek = d === 'bekliyor' ? metin(a.bekle) : metin(a.sonuc);
  if (ek) m.append(el('span', 'gv-adim-sonuc', (d === 'bekliyor' ? 'Bekliyor: ' : '') + ek));
  const b = a.bag && typeof a.bag === 'object' ? a.bag : null;
  if (b) m.append(el('span', 'gv-adim-bag', (b.tur === 'arkaplan' ? 'arka plan işi' : 'alt ajan') + (b.ad ? ' ' + metin(b.ad) : '') + ' · ' + (KOSU_AD[b.durum] || metin(b.durum))));
  li.append(s, m);
  return li;
}
function gorevBagi(id, sinif) {                      // alt / üst görev satırı: biliniyorsa açan düğme, değilse yazı
  const g = kayit(id);
  if (!g) return el('span', sinif, id);
  const b = dugme(null, sinif, 'g:' + id, () => ac(id));
  b.append(nokta(gorunen(g)), el('span', 'gv-no', id), el('span', null, ' ' + g.baslik + ' · ' + (DURUM_AD[gorunen(g)] || '')));
  return b;
}
function baglarCiz(g) {
  const l = dizi(g.baglar).filter((b) => b && typeof b === 'object');
  if (!l.length) return null;
  const ul = el('ul', 'gv-baglar'), x = xAl(g.id);
  l.forEach((b, i) => {
    const li = el('li', 'gv-bag'), id = metin(b.id), adim = Number.isInteger(b.adim) ? ' · adım ' + b.adim : '';
    if (b.tur === 'engine') {
      li.append(el('span', 'gv-bag-tur', 'Engine görevi'), el('span', 'gv-no', id + adim));
      if (b.engel) li.append(el('span', 'gv-bayat', 'engellendi'));
      const e = ENGINE_NO.test(id) ? x.engine.get(id) : null;
      if (e && e.durum) li.append(el('span', 'gv-bag-durum', ENGINE_DURUM[e.durum] || e.durum));
      if (e && e.url) { const a = el('a', 'gv-bag-ac', 'Görevi aç ↗'); a.href = e.url; a.target = '_blank'; a.rel = 'noopener noreferrer'; a.dataset.odak = 'bag:' + i; li.append(a); }
      if (ENGINE_NO.test(id) && D.ayrinti === g.id) engineDurum(g.id, id);
    } else if (b.tur === 'devir') {
      li.append(el('span', 'gv-bag-tur', 'Devir'), el('span', 'gv-no', id + adim));
      const a = el('a', 'gv-bag-ac', 'Devirler'); a.href = '#onaylar/devir'; a.dataset.odak = 'bag:' + i; li.append(a);
    } else li.append(el('span', 'gv-bag-tur', b.tur === 'kart' ? 'Kart' : metin(b.tur)), el('span', 'gv-no', id + adim));
    ul.append(li);
  });
  return ul;
}
const KIM_AD = { maestro: 'Maestro', panel: 'Panel', sahip: 'Siz' };
function tarihYazi(an) {
  const t = Number(an);
  if (!Number.isFinite(t) || t <= 0) return '';
  try {
    const p = Object.fromEntries(new Intl.DateTimeFormat('tr-TR', { timeZone: globalThis.maestroGenel?.is, day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit', hour12: false })
      .formatToParts(new Date(t * 1000)).map((x) => [x.type, x.value]));
    return `${p.day}.${p.month} ${p.hour}:${p.minute}`;
  } catch { return ''; }
}
function ayrintiCiz(g) {
  const x = xAl(g.id), d = gorunen(g), parca = [], l = gezinti(), i = l.indexOf(g.id);
  const ust = el('div', 'gv-ayrinti-ust');
  const geri = dugme('‹ Görevler', 'gv-geri', 'geri', listeye);
  geri.setAttribute('aria-label', 'Görev listesine dön');
  ust.append(geri);
  if (i >= 0 && l.length > 1) {
    const nav = el('div', 'gv-nav');
    nav.setAttribute('role', 'group'); nav.setAttribute('aria-label', 'Açık görevler arasında gezin');
    const o = dugme('‹', 'gv-nav-d', 'onceki', () => gezin(-1)), s = dugme('›', 'gv-nav-d', 'sonraki', () => gezin(1));
    o.setAttribute('aria-label', 'Önceki görev'); s.setAttribute('aria-label', 'Sonraki görev');
    nav.append(o, el('span', 'gv-nav-yazi', (i + 1) + '/' + l.length), s);
    ust.append(nav);
  }
  parca.push(ust);
  const h = el('h3', 'gv-baslik', g.baslik);
  h.tabIndex = -1; h.dataset.odak = 'baslik';
  parca.push(h);
  const r = el('div', 'gv-kart-alt');
  r.append(el('span', 'gv-no', g.id + (g.arsiv ? ' · arşivde' : '')));
  rozetler(g, r);
  parca.push(r, el('div', 'gv-durum-satiri', durumSatiri(g, simdi())));
  if (g.ozet) parca.push(el('p', 'gv-ozet', metin(g.ozet)));
  if (g.neden && ['durduruldu', 'vazgecildi'].includes(g.durum)) parca.push(el('div', 'gv-not', 'Neden: ' + (g.neden === 'bayat' ? '72 saat güncellenmedi' : metin(g.neden))));
  if (g.sonuc) parca.push(el('div', 'gv-not', 'Sonuç: ' + metin(g.sonuc)));
  const bk = dizi(g.gorunum && g.gorunum.bekleyen).map(bekleyenYazi).filter(Boolean);
  if (bk.length) { const ul = el('ul', 'gv-bekleyen'); ul.setAttribute('aria-label', 'Sizi bekleyen'); for (const s of bk) ul.append(el('li', null, s)); parca.push(ul); }
  const dl = dilimler(g);
  if (dl) parca.push(dl);
  const k = kosular(g, true);
  if (k) parca.push(k);
  const { dugmeler: db, not } = dugmeTablosu(g), kutu = el('div', 'gv-dugmeler');
  kutu.setAttribute('role', 'group'); kutu.setAttribute('aria-label', 'Görev eylemleri');
  const yedek = $('yedekRozet'), ucretli = !!(yedek && !yedek.hidden);
  for (const b of db) {
    const bt = dugme(b.yazi, 'gv-dugme' + (b.tur === 'isaret' ? ' isaret' : '') + (b.ad === 'durdur' || b.ad === 'vazgec' ? ' dikkat' : ''), 'e:' + b.ad, () => {
      if (b.ad === 'yorum') { x.yorumAcik = !x.yorumAcik; ciz(); if (x.yorumAcik) odakla('yorum'); return; }
      istek(g, b);
    });
    bt.dataset.eylem = b.ad;
    bt.title = b.ipucu + (b.tur === 'soz' && ucretli ? ' · API yedeği açık: bu tur ücretli' : '');
    if (b.ad === 'yorum') bt.setAttribute('aria-expanded', String(x.yorumAcik));
    kilitle(bt, x.istekte || (x.son && x.son.ad === b.ad && b.ad !== 'yorum' && Date.now() - x.son.an < 5000));
    kutu.append(bt);
  }
  if (db.length) parca.push(kutu);
  if (not) parca.push(el('div', 'gv-not', not));
  if (x.yorumAcik && db.some((b) => b.ad === 'yorum')) parca.push(yorumFormu(g, x, db.find((b) => b.ad === 'yorum')));
  const ileti = el('div', 'gv-ileti' + (x.hata ? ' hata' : ''), x.ileti);
  ileti.setAttribute('role', 'status');
  parca.push(ileti);
  const ara = el('div', 'gv-ara');
  const gizli = D.adimGizli.has(g.id), adimlar = dizi(g.adimlar).filter((a) => a && typeof a === 'object');
  ara.append(dugme('Sohbeti aç', 'gv-ikincil', 'sohbet', () => sohbetiAc(g.id)));
  if (adimlar.length) {
    const t = dugme(gizli ? 'Adımları göster' : 'Adımları gizle', 'gv-ikincil', 'adimlar', () => { if (gizli) D.adimGizli.delete(g.id); else D.adimGizli.add(g.id); ciz(); });
    t.setAttribute('aria-expanded', String(!gizli));
    ara.append(t);
  }
  parca.push(ara);
  if (adimlar.length && !gizli) { const ol = el('ol', 'gv-adimlar'); for (const a of adimlar) ol.append(adimSatiri(a)); parca.push(ol); }
  const alt = dizi(g.alt).filter((a) => KIMLIK.test(metin(a)));
  if (alt.length) { const ul = el('ul', 'gv-altlar'); ul.setAttribute('aria-label', 'Alt görevler'); for (const a of alt) { const li = el('li'); li.append(gorevBagi(a, 'gv-alt')); ul.append(li); } parca.push(el('h4', 'gv-grup-bas', 'Alt görevler'), ul); }
  if (KIMLIK.test(metin(g.ust))) { const u = el('div', 'gv-ust-gorev', 'Üst görev: '); u.append(gorevBagi(g.ust, 'gv-alt')); parca.push(u); }
  const bg = baglarCiz(g);
  if (bg) parca.push(el('h4', 'gv-grup-bas', 'Bağlar'), bg);
  const gc = dizi(g.gecmis).filter((e) => e && typeof e === 'object');
  if (gc.length) {
    const det = el('details', 'gv-tarihce'), ol = el('ol'), sm = el('summary', null, 'Geçmiş (' + gc.length + ')');
    det.open = D.tarihceAcik.has(g.id);              // açık / kapalı görev başına tutulur: canlı güncellemede kapanmaz
    det.addEventListener('toggle', () => { if (det.open) D.tarihceAcik.add(g.id); else D.tarihceAcik.delete(g.id); });
    D.tarihce = { id: g.id, det };
    sm.dataset.odak = 'tarihce';
    det.append(sm);
    for (const e of gc.slice(-50).reverse()) ol.append(el('li', null, [tarihYazi(e.an), KIM_AD[e.kim] || metin(e.kim), metin(e.olay)].filter(Boolean).join(' · ')));
    det.append(ol);
    parca.push(det);
  }
  return parca;
}
function yorumFormu(g, x, b) {
  const f = el('div', 'gv-yorum'), t = el('textarea', 'gv-yorum-kutu');
  t.rows = 3; t.maxLength = 2000; t.value = x.yorumMetin; t.dataset.odak = 'yorum';
  t.placeholder = 'Maestro\'ya bu görev hakkında yorum';
  t.setAttribute('aria-label', g.id + ' için yorum');
  const gonder = dugme('Gönder', 'gv-dugme', 'yorum-gonder', () => istek(g, b, x.yorumMetin));
  const vaz = dugme('Vazgeç', 'gv-ikincil', 'yorum-vazgec', () => { x.yorumAcik = false; x.yorumMetin = ''; ciz(); odakla('e:yorum'); });
  kilitle(gonder, x.istekte || !x.yorumMetin.trim());
  t.addEventListener('input', () => { x.yorumMetin = metin(t.value); kilitle(gonder, x.istekte || !x.yorumMetin.trim()); });
  t.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && (e.ctrlKey || e.metaKey) && !e.isComposing) { e.preventDefault(); gonder.click(); }
    else if (e.key === 'Escape' && !e.isComposing) { e.preventDefault(); e.stopPropagation(); vaz.click(); }
  });
  const d = el('div', 'gv-dugmeler');
  d.append(gonder, vaz);
  f.append(t, d);
  return f;
}
function bul(kok, fn) { for (const c of kok.children || []) { if (fn(c)) return c; const d = bul(c, fn); if (d) return d; } return null; }
function odakla(anahtar) {                           // anahtar: data-odak değeri ya da süzgeç
  const fn = typeof anahtar === 'function' ? anahtar : (k) => k === anahtar;
  const h = GOVDE && bul(GOVDE, (d) => !!(d.dataset && d.dataset.odak && fn(d.dataset.odak)));
  if (h && typeof h.focus === 'function') { try { h.focus({ preventScroll: true }); } catch { /* */ } }
}
function ozetYazi(o) {
  const p = [[o.bekleyen.length, 'sizi bekliyor'], [o.suruyor.length, 'sürüyor'], [o.oneri.length, 'önerilen'], [o.durduruldu.length, 'durduruldu']]
    .filter(([n]) => n).map(([n, s]) => n + ' ' + s);
  return p.join(' · ') || 'Açık görev yok';
}
function ciz(odaklan) {
  if (!BOLUM) return;
  const o = grupla([...D.gorevler.values()].map((r) => r.g)), bekleyen = o.bekleyen.length, rz = D.bk === null ? bekleyen : D.bk;
  ROZET.textContent = String(rz); ROZET.hidden = !rz; ROZET.dataset.durum = rz ? 'bekliyor' : 'sifir';
  const oz = ozetYazi(o);
  USTD.title = 'Görevler: ' + oz + (D.bkYazi ? ' · Bekleyenler: ' + D.bkYazi : '');
  USTD.setAttribute('aria-label', 'Görevler' + (bekleyen ? ', ' + bekleyen + ' sizi bekliyor' : '') + (D.bk ? ', toplam ' + D.bk + ' bekleyen' : ''));
  SERIT_OZET.textContent = oz;
  const etkin = D.gorevler.size > 0, acikG = govdeAcik();
  BOLUM.hidden = !(etkin || D.acik || D.cekmece);
  if (D.acik) BOLUM.dataset.acik = '1'; else delete BOLUM.dataset.acik;
  if (D.cekmece) BOLUM.dataset.cekmece = '1'; else delete BOLUM.dataset.cekmece;
  SERIT_D.setAttribute('aria-expanded', String(acikG));
  USTD.setAttribute('aria-expanded', String(acikG));
  GOVDE.hidden = !acikG;
  const a = typeof document !== 'undefined' ? document.activeElement : null;
  let anahtar = '';
  for (let d = a; d && GOVDE && !anahtar; d = d.parentNode) if (d === GOVDE) anahtar = a.dataset && a.dataset.odak ? a.dataset.odak : '';
  const kay = GOVDE.scrollTop, secim = anahtar === 'yorum' && a ? [a.selectionStart, a.selectionEnd, a.selectionDirection, a.scrollTop] : null;
  const t = D.tarihce;                               // sayfadaki son hâl (toggle olayı yetişmeden çizilirse de) korunur
  if (t) { if (t.det.open) D.tarihceAcik.add(t.id); else D.tarihceAcik.delete(t.id); }
  D.sureler = []; D.tarihce = null;
  const g = D.ayrinti ? kayit(D.ayrinti) : null;
  GOVDE.dataset.gorunum = g ? 'ayrinti' : 'liste';
  GOVDE.replaceChildren(...(acikG ? (g ? ayrintiCiz(g) : listeCiz()) : []));
  if (odaklan && acikG) odakla(g ? 'baslik' : (k) => k.startsWith('k:') || k === 'gecmis');
  else if (anahtar) {                                // odak her etkileşimli öğenin kararlı data-odak anahtarıyla geri gelir
    odakla(anahtar);
    const y = document.activeElement;
    if (secim && y && y.dataset && y.dataset.odak === 'yorum') { try { y.setSelectionRange(secim[0], secim[1], secim[2] || 'none'); y.scrollTop = secim[3] || 0; } catch { /* */ } }
  }
  if (!odaklan) GOVDE.scrollTop = kay;
  odakCiz();
  rotaYaz();
  saatKur();
}
let saat = null;
function saatKur() {                                 // çalışan koşunun geçen süresi saniyede bir (yalnız görünür panelde)
  const gerek = D.sureler.length > 0 && govdeAcik();
  if (gerek && !saat && typeof setInterval === 'function') {
    saat = setInterval(() => {
      const t = Date.now() / 1000;
      for (const [s, gecen, an] of D.sureler) s.textContent = sureYazi(gecen + Math.max(0, t - an));
      if (!D.sureler.length || !govdeAcik()) saatKur();
    }, 1000);
    if (saat && typeof saat.unref === 'function') saat.unref();
  } else if (!gerek && saat) { clearInterval(saat); saat = null; }
}

// ---------------------------------------------------------------------------------------------------- kurulum
let BOLUM = null, GOVDE = null, SERIT_D = null, SERIT_OZET = null, USTD = null, ROZET = null, CANLI = null, ODAK = null, ODAK_NO = null, ODAK_AD = null;
const STIL = `
.gv{flex:0 1 auto;min-height:0;display:flex;flex-direction:column;background:var(--yuzey-1);border:1px solid var(--cizgi);border-radius:var(--r-3);overflow:hidden}
.gv[hidden],.gv [hidden]{display:none!important}
@media not all and (max-width:760px){
  .gv[data-acik="1"]{position:fixed;inset:var(--ust-yuk,0px) auto 0 0;z-index:45;width:min(440px,48vw);border-radius:0 var(--r-3) var(--r-3) 0;box-shadow:var(--golge)}
  .gv[data-acik="1"] .gv-kapat{display:grid;margin:0}
}
.gv-serit{background:var(--yuzey-0);flex:none;display:flex;align-items:center;gap:var(--a-1);padding-right:var(--a-1)}
.gv-serit-dugme{flex:1;min-width:0;display:flex;align-items:center;gap:var(--a-3);min-height:var(--dokunma);padding:0 var(--a-3);border:0;background:none;color:var(--metin-2);
  cursor:pointer;text-align:left;font:600 var(--fs-1)/1.2 var(--yazi-ust);letter-spacing:var(--harf-etiket);text-transform:uppercase}
.gv .gv-serit-dugme{color:var(--metin-2);font:600 var(--fs-1)/1.2 var(--yazi-ust)}.gv .gv-serit-dugme:hover{color:var(--metin)}
.gv-serit-ozet{min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font:500 var(--fs-2) var(--yazi-govde);letter-spacing:0;text-transform:none;color:var(--metin-3)}
.gv-serit-ok{margin-left:auto;flex:none;font-size:var(--fs-5);transition:transform var(--sure) var(--egri)}
.gv-serit-dugme[aria-expanded=true] .gv-serit-ok{transform:rotate(180deg)}
.gv-kapat{display:none}
.gv:has(.gv-govde:not([hidden])) .gv-serit{border-bottom:1px solid var(--cizgi-2)}
.gv-govde{flex:1 1 auto;min-height:0;overflow-y:auto;padding:0 var(--a-3) var(--a-3);scrollbar-width:thin;scrollbar-color:var(--cizgi-2) transparent;font-size:var(--fs-3)}
.gv button{font:inherit;color:inherit;cursor:pointer}
.gv button:focus-visible,.gv a:focus-visible,.gv textarea:focus-visible,.gv-satir-cip:focus-visible,.gv-odak button:focus-visible{outline:2px solid var(--vurgu);outline-offset:2px}
.gv button:disabled{cursor:default;opacity:.5}
.gv-grup{margin-top:var(--a-2)}
.gv-grup-bas{display:flex;align-items:center;gap:var(--a-2);margin:var(--a-3) 0 var(--a-2);font:600 var(--fs-1)/1.3 var(--yazi-ust);letter-spacing:var(--harf-etiket);text-transform:uppercase;color:var(--metin-2)}
.gv-say{font:500 var(--fs-2) var(--yazi-govde);letter-spacing:0;color:var(--metin-3)}
.gv-kartlar,.gv-kosular,.gv-baglar,.gv-altlar,.gv-bekleyen{list-style:none;margin:0;padding:0;display:flex;flex-direction:column;gap:var(--a-2)}
.gv-kart{border:1px solid var(--cizgi);border-left:2px solid var(--cizgi-2);border-radius:var(--r-2);background:var(--yuzey-2);padding:var(--a-3)}
.gv-kart[data-durum=girdi],.gv-kart[data-durum=inceleme]{border-left-color:var(--uyari)}
.gv-kart[data-durum=suruyor]{border-left-color:var(--vurgu)}
.gv-kart-bas{display:flex;align-items:center;gap:var(--a-2);width:100%;min-height:var(--dokunma);padding:0;border:0;background:none;text-align:left;font-weight:600}
.gv-kart-ad{flex:1;min-width:0;overflow-wrap:anywhere}
.gv-no{font:500 var(--fs-2) var(--yazi-mono);color:var(--metin-3);white-space:nowrap}
.gv-kart-alt{display:flex;flex-wrap:wrap;align-items:center;gap:var(--a-2);margin-top:2px;color:var(--metin-2);font-size:var(--fs-2)}
.gv-nokta{flex:none;width:8px;height:8px;border-radius:50%;background:var(--metin-3)}
.gv-nokta[data-durum=suruyor]{background:var(--vurgu)}.gv-nokta[data-durum=girdi],.gv-nokta[data-durum=inceleme]{background:var(--uyari)}
.gv-nokta[data-durum=bitti],.gv-nokta[data-durum=tamam]{background:var(--iyi)}.gv-nokta[data-durum=hata],.gv-nokta[data-durum=koptu]{background:var(--hata)}
.gv-rozet{padding:1px 6px;border:1px solid var(--cizgi-2);border-radius:var(--r-1);font:600 10px/1.5 var(--yazi-ust);letter-spacing:var(--harf-etiket);text-transform:uppercase}
.gv-rozet[data-durum=girdi],.gv-rozet[data-durum=inceleme]{border-color:var(--uyari-orta);color:var(--uyari)}
.gv-rozet[data-durum=suruyor]{border-color:var(--vurgu-orta);color:var(--vurgu)}
.gv-bayat{padding:1px 6px;border-radius:var(--r-1);background:var(--uyari-zayif);color:var(--uyari);font:600 10px/1.5 var(--yazi-ust)}
.gv-ilerleme{font-variant-numeric:tabular-nums}
.gv-dilimler{display:flex;gap:3px;margin-top:var(--a-2)}
.gv-dilim{flex:1;height:5px;border-radius:3px;background:color-mix(in srgb,var(--metin) 10%,transparent)}
.gv-dilim[data-durum=tamam]{background:var(--iyi)}.gv-dilim[data-durum=suruyor]{background:var(--vurgu)}.gv-dilim[data-durum=bekliyor]{background:var(--uyari)}
.gv-dilim[data-durum=hata]{background:var(--hata)}.gv-dilim[data-durum=atlandi]{background:var(--metin-3)}
.gv-simdiki,.gv-bekleyen-kisa,.gv-durum-satiri,.gv-not{margin-top:var(--a-1);color:var(--metin-2);font-size:var(--fs-2);overflow-wrap:anywhere}
.gv-bekleyen-kisa,.gv-bekleyen li{color:var(--uyari)}
.gv-kosular{margin-top:var(--a-2);gap:var(--a-1)}
.gv-kosu{position:relative;padding:var(--a-1) var(--a-2);border:1px solid var(--cizgi);border-radius:var(--r-1);overflow:hidden;font-size:var(--fs-2)}
.gv-kosu-ust{display:flex;align-items:center;gap:var(--a-2);min-width:0}
.gv-kosu-ad{font-weight:600;color:var(--metin)}
.gv-kosu-is{min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;color:var(--metin-2)}
.gv-kosu-alt{display:flex;flex-wrap:wrap;gap:var(--a-2);color:var(--metin-3);font-variant-numeric:tabular-nums}
.gv-kosu-serit{position:absolute;left:0;bottom:0;width:40%;height:2px;background:linear-gradient(90deg,transparent,var(--vurgu),transparent);animation:gvSerit 1.4s linear infinite}
@keyframes gvSerit{from{transform:translateX(-100%)}to{transform:translateX(250%)}}
@media (max-width:760px){.gv button:is(.gv-gecmis-dugme,.gv-ikincil,.gv-geri,.gv-nav-d){min-height:var(--dokunma)}.gv button.gv-nav-d{min-width:var(--dokunma)}}
@media (prefers-reduced-motion:reduce){.gv-kosu-serit{animation:none}.gv-serit-ok{transition:none}}
.gv-fazla{color:var(--metin-3);font-size:var(--fs-2)}
.gv-bos{padding:var(--a-3) 0;color:var(--metin-3)}
.gv-gecmis-dugme,.gv-ikincil,.gv-geri,.gv-nav-d{min-height:32px;padding:0 var(--a-3);border:1px solid var(--cizgi-2);border-radius:var(--r-2);background:transparent;color:var(--metin-2)}
.gv-gecmis-dugme{width:100%;text-align:left;border-style:dashed}
.gv-ikincil:hover:not(:disabled),.gv-geri:hover,.gv-nav-d:hover,.gv-gecmis-dugme:hover{background:var(--yuzey-3);color:var(--metin)}
.gv-arsiv-bas{margin:var(--a-3) 0 var(--a-2);color:var(--metin-3);font:600 var(--fs-1) var(--yazi-ust);letter-spacing:var(--harf-etiket);text-transform:uppercase}
.gv-ayrinti-ust{display:flex;align-items:center;gap:var(--a-2);margin-top:var(--a-2)}
.gv-nav{margin-left:auto;display:flex;align-items:center;gap:var(--a-1)}
.gv-nav-d{min-width:32px;padding:0}
.gv-nav-yazi{font-variant-numeric:tabular-nums;color:var(--metin-3);min-width:3em;text-align:center}
.gv-baslik{margin:var(--a-3) 0 var(--a-1);font:600 var(--fs-5)/1.3 var(--yazi-baslik);color:var(--metin);overflow-wrap:anywhere;outline:none}
.gv-ozet{margin:var(--a-2) 0 0;color:var(--metin);line-height:1.5;overflow-wrap:anywhere;white-space:pre-wrap}
.gv-bekleyen{margin-top:var(--a-2);gap:2px;font-size:var(--fs-2)}
.gv-dugmeler{display:flex;flex-wrap:wrap;gap:var(--a-2);margin-top:var(--a-3)}
.gv-dugme{min-height:var(--dokunma);padding:0 var(--a-3);border:1px solid var(--vurgu-orta);border-radius:var(--r-2);background:var(--vurgu-zayif);color:var(--metin);font-weight:600}
.gv-dugme:hover:not(:disabled){border-color:var(--vurgu)}
.gv-dugme.dikkat{border-color:var(--hata-orta);background:var(--hata-zayif)}
.gv-dugme.isaret{border-color:var(--cizgi-2);background:transparent;font-weight:500}
.gv-yorum{margin-top:var(--a-2)}
.gv-yorum-kutu{width:100%;min-height:72px;padding:var(--a-2) var(--a-3);border:1px solid var(--cizgi-2);border-radius:var(--r-2);background:var(--yuzey-2);color:var(--metin);font:inherit;resize:vertical}
.gv-ileti{margin-top:var(--a-2);color:var(--metin-2);font-size:var(--fs-2)}
.gv-ileti:empty{display:none}
.gv-ileti.hata{color:var(--hata)}
.gv-ara{display:flex;flex-wrap:wrap;gap:var(--a-2);margin-top:var(--a-3)}
.gv-adimlar{list-style:none;margin:var(--a-2) 0 0;padding:0}
.gv-adim{display:flex;gap:var(--a-2);padding:var(--a-1) 0;border-top:1px solid var(--cizgi)}
.gv-adim:first-child{border-top:0}
.gv-simge{flex:none;width:1.3em;text-align:center;color:var(--metin-3)}
.gv-adim[data-durum=tamam] .gv-simge{color:var(--iyi)}.gv-adim[data-durum=suruyor] .gv-simge{color:var(--vurgu)}
.gv-adim[data-durum=bekliyor] .gv-simge{color:var(--uyari)}.gv-adim[data-durum=hata] .gv-simge{color:var(--hata)}
.gv-adim-metin{display:flex;flex-direction:column;min-width:0}
.gv-adim-baslik{color:var(--metin);overflow-wrap:anywhere}
.gv-adim[data-durum=atlandi] .gv-adim-baslik{text-decoration:line-through;color:var(--metin-3)}
.gv-adim-sonuc,.gv-adim-bag{color:var(--metin-3);font-size:var(--fs-2);overflow-wrap:anywhere}
.gv-adim[data-durum=bekliyor] .gv-adim-sonuc{color:var(--uyari)}
.gv-alt{display:inline-flex;align-items:center;gap:var(--a-2);padding:0;border:0;background:none;text-align:left;color:var(--metin);overflow-wrap:anywhere}
.gv-ust-gorev{margin-top:var(--a-3);color:var(--metin-2);font-size:var(--fs-2)}
.gv-bag{display:flex;flex-wrap:wrap;align-items:center;gap:var(--a-2);font-size:var(--fs-2)}
.gv-bag-tur{color:var(--metin-2)}.gv-bag-durum{color:var(--metin)}
.gv-bag-ac{color:var(--vurgu)}
.gv-tarihce{margin-top:var(--a-3);color:var(--metin-2);font-size:var(--fs-2)}
.gv-tarihce summary{cursor:pointer;min-height:32px;display:flex;align-items:center}
.gv-tarihce ol{margin:var(--a-1) 0 0;padding-left:var(--a-5)}
.gv-tarihce li{overflow-wrap:anywhere}
.gv-canli{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0)}
.msj.sis.gv-satir{display:flex;align-items:center;justify-content:center;flex-wrap:wrap;gap:var(--a-2)}
.gv-satir-olay{font:600 10px/1.5 var(--yazi-ust);letter-spacing:var(--harf-etiket);text-transform:uppercase;color:var(--metin-3)}
.gv-satir-cip{display:inline-flex;align-items:center;gap:var(--a-2);max-width:100%;min-height:28px;padding:2px var(--a-3);border:1px solid var(--vurgu-orta);border-radius:999px;
  background:var(--yuzey-2);color:var(--metin);font:500 var(--fs-2)/1.3 var(--yazi-govde);cursor:pointer}
.gv-satir-cip:hover{border-color:var(--vurgu)}
.gv-satir-no{font-family:var(--yazi-mono);color:var(--metin-3)}
.gv-satir-ad{min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.gv-vurgu{outline:2px solid var(--vurgu);outline-offset:3px;border-radius:var(--r-2)}
.mikS[data-rozet=gorev]{border-color:var(--uyari-orta);color:var(--uyari)}
.gv-odak{display:flex;align-items:center;gap:var(--a-2);margin-top:var(--a-2);padding:2px var(--a-1) 2px var(--a-3);border:1px solid var(--vurgu-orta);border-radius:999px;
  background:var(--vurgu-zayif);font-size:var(--fs-2);color:var(--metin);align-self:flex-start;max-width:100%}
.gv-odak[hidden]{display:none}
.gv-odak-no{font-weight:600;white-space:nowrap}
.gv-odak-ad{min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;color:var(--metin-2)}
.gv-odak button{display:grid;place-items:center;width:28px;height:28px;padding:0;border:0;border-radius:50%;background:none;color:var(--metin-2);cursor:pointer}
.gv-odak button:hover{background:var(--yuzey-3);color:var(--metin)}
@media (max-width:760px){
  .gv[data-acik="1"]{max-height:none}
  .gv:not([data-cekmece="1"]) .gv-govde{display:none}
  .gv[data-cekmece="1"]{position:fixed;inset:0;z-index:45;max-height:none;border:0;border-radius:0;background:var(--zemin);
    padding:env(safe-area-inset-top) env(safe-area-inset-right) env(safe-area-inset-bottom) env(safe-area-inset-left)}
  .gv[data-cekmece="1"] .gv-kapat{display:grid;margin:0}
  .gv-dugme{flex:1 1 auto;min-height:44px}
}
`;
function kur() {
  const yuva = $('gorevYuva') || $('ajanlar'), orta = yuva && yuva.parentNode;
  if (!orta) return;
  const stil = el('style');
  stil.textContent = STIL;
  document.head.append(stil);
  BOLUM = el('section', 'gv'); BOLUM.id = 'gorevler'; BOLUM.setAttribute('aria-label', 'Görevler'); BOLUM.hidden = true;
  const serit = el('div', 'gv-serit');
  SERIT_D = dugme(null, 'gv-serit-dugme', 'serit', ackapa);
  SERIT_D.setAttribute('aria-controls', 'gorevlerGovde');
  SERIT_OZET = el('span', 'gv-serit-ozet');
  const ok = el('span', 'gv-serit-ok', '⌄'); ok.setAttribute('aria-hidden', 'true');
  SERIT_D.append(el('span', null, 'Görevler'), SERIT_OZET, ok);
  const kapatD = dugme('✕', 'kapat gv-kapat', '', cekmeceKapat);
  kapatD.setAttribute('aria-label', 'Görevleri kapat');
  serit.append(SERIT_D, kapatD);
  GOVDE = el('div', 'gv-govde'); GOVDE.id = 'gorevlerGovde'; GOVDE.hidden = true;
  GOVDE.addEventListener('keydown', (e) => {         // ok tuşları: ayrıntıda görevler arasında (yazı alanında değil)
    const t = e.target && e.target.tagName ? String(e.target.tagName).toLowerCase() : '';
    if (!D.ayrinti || e.altKey || e.ctrlKey || e.metaKey || t === 'textarea' || t === 'input') return;
    if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') { e.preventDefault(); gezin(e.key === 'ArrowLeft' ? -1 : 1); }
  });
  CANLI = el('div', 'gv-canli'); CANLI.setAttribute('role', 'status'); CANLI.setAttribute('aria-live', 'polite');
  BOLUM.append(serit, GOVDE, CANLI);
  orta.insertBefore(BOLUM, yuva);
  USTD = el('button', 'kisayol ag-dugme gv-ust'); USTD.type = 'button'; USTD.id = 'gorevlerAc';
  USTD.setAttribute('aria-controls', 'gorevler'); USTD.setAttribute('aria-expanded', 'false');
  ROZET = el('span', 'ag-rozet', '0'); ROZET.hidden = true;
  USTD.append(simge(['M9 6h11', 'M9 12h11', 'M9 18h11', 'M4 5.5l1 1 2-2', 'M4 11.5l1 1 2-2', 'M4 17.5l1 1 2-2']), el('span', 'ag-yazi', 'Görevler'), ROZET);
  USTD.addEventListener('click', ackapa);
  const onay = $('onaylarAc'), ayar = $('ayarAc'), ust = typeof document.querySelector === 'function' ? document.querySelector('header') : null;
  if (onay && onay.parentNode) onay.parentNode.insertBefore(USTD, onay.nextSibling || null);
  else if (ayar && ayar.parentNode) ayar.parentNode.insertBefore(USTD, ayar);
  else if (ust) ust.append(USTD);
  const giris = $('giris');
  if (giris && giris.parentNode) {                   // odak göstergesi: giriş kutusunun hemen üstünde
    ODAK = el('div', 'gv-odak'); ODAK.hidden = true; ODAK.setAttribute('role', 'status');
    ODAK_NO = el('span', 'gv-odak-no'); ODAK_AD = el('span', 'gv-odak-ad');
    const x = dugme('✕', '', 'odak-kaldir', () => { D.odak = ''; odakCiz(); try { $('yazi').focus(); } catch { /* */ } });
    x.setAttribute('aria-label', 'Görev odağını kaldır'); x.title = 'Söz görev kaydı olmadan gider';
    ODAK.append(ODAK_NO, ODAK_AD, x);
    giris.parentNode.insertBefore(ODAK, giris);
  }
  document.addEventListener('keydown', (e) => {      // Escape: açık ayrıntı → liste → çekmece kapalı. Yalnız en üst katman bizimse
    if (e.key !== 'Escape' || e.isComposing || e.defaultPrevented || !govdeAcik() || ustKatmanBaska()) return;
    e.preventDefault();
    if (D.ayrinti) listeye();
    else cekmeceKapat();
  });
  window.addEventListener('maestro-gorev', (e) => { try { isle(e.detail); } catch (h) { console.warn('gorevler:', h); } });
  window.addEventListener('hashchange', () => { const r = rotaCoz(window.location.hash); if (r) rotaUygula(r); });
  try { const m = window.matchMedia && window.matchMedia('(max-width:760px)'); if (m && m.addEventListener) m.addEventListener('change', () => { if (!telefon()) D.cekmece = false; ciz(); }); } catch { /* */ }
  const r = rotaCoz(window.location && window.location.hash);
  if (r) D.rota = r;                                 // ilk liste gelince uygulanır (yenilemede aynı görev)
  ciz();
}

if (!MASA && typeof document !== 'undefined' && typeof window !== 'undefined') {
  kur();
  if (BOLUM) {
    window.maestroGorevler = Object.freeze({
      liste: () => [...D.gorevler.values()].map((r) => kopya(r.g)),
      al: (id) => { const g = kayit(metin(id)); return g ? kopya(g) : null; },
      baslik: (id) => { const g = kayit(metin(id)); return g ? g.baslik : ''; },
      ac, kapat, acik,
      odak: () => D.odak,
      odakAl,
    });
  }
}
