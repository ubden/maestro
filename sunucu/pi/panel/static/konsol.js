// Maestro konsolu: yazılı + sesli sohbet, ajan pencereleri.
// ?masa=1: PC'deki saydam "masa" penceresi kipi (Aşama 7.4; index.html başta <html data-masa="1"> koyar). Ayrıntı dosyanın
// sonundaki "masa kipi" bölümünde ve ajan/MASA-TASARIM.md'de.
import { mdCiz, ajanlariBildir, oneriSil, onayNedenYazi, onayMetni, ONAY_KISA, icRozet, rozetAnahtari, yanitRozeti, GENEL, genelUygula, saatBasligi } from './md.js';
const MASA = document.documentElement.dataset.masa === '1';
// Masa tünelinde etiket seçicisi ve ek kütüphanesi sunulmaz.
let etiketKur, devirKarti, olayBaglari, devirPencereOlayi, devirDegisimOlayi, ekKutuphaneKur, basKonusKur;
if (!MASA) {
  const [etiketler, ekler, basKonus] = await Promise.all([import('./etiket.js'), import('./ek-kutuphane.js'), import('./bas-konus.js')]);
  ({ kur: etiketKur, devirKarti, olayBaglari, devirPencereOlayi, devirDegisimOlayi } = etiketler);
  ekKutuphaneKur = ekler.kur; basKonusKur = basKonus.basKonusKur;
}
const $ = (id) => document.getElementById(id);
const K = window.maestroCekirdek || (window.maestroCekirdek = { mod: 'bos', seviye: 0 });
const akis = $('akis'), ajanlar = $('ajanlar'), yazi = $('yazi'), canli = $('canli');
const sakla = (k, v) => { try { v === undefined ? 0 : localStorage.setItem(k, v); return localStorage.getItem(k); } catch { return null; } };

let ws, mesgul = false, acikMsj = null, sonYanit = null, yenidenMs = 1000;
let mikSeviye = 0, ayarAcik = false;
// Birincil işaretçisi parmak olan cihazda (telefon, tablet) konuşma bas konuştur (2026-12-28; bas-konus.js): mikrofon yalnız düğme basılıyken
// açılır; sürekli dinleme, uyandırma sözü ve alkış orada çalışmaz. Ayarlardan kapatılırsa cihaz bilgisayar gibi dinler.
const DOKUNMATIK = !MASA && matchMedia('(pointer: coarse)').matches;
const TELEFON = DOKUNMATIK && Math.min(screen.width, screen.height) < 600;   // ekran klavyesi: Enter yeni satır, gönderince klavye kapanır
const basKonusAcik = () => DOKUNMATIK && sakla('maestro.basKonus') !== '0';
const BASKONUS = { kur: null, uc: false, giden: new Map(), donen: new Map(), kilit: null, ucT: null, sonAn: 0, kesildi: false };
// Konuşma modu durumu. durum: kapali | uyku ("Maestro" bekleniyor) | dinliyor | duyuyor | anliyor | dusunuyor | konusuyor
const SES = { durum: 'kapali', onceki: 'dinliyor', vad: null, stt: null, token: null, tokenZaman: 0, halka: [], konusma: false, akisBitis: 0,
  uykuT: null, kesinT: null, segment: 0, kesinSeg: -1, yanit: '', soylenen: '', kilit: null, gizliT: null, yukleniyor: false,
  uyandirma: !MASA && sakla('maestro.uyandirma') !== '0', isaret: sakla('maestro.isaret') !== '0',   // masada "Maestro" denmez
  birikim: '', gonderT: null, bekleme: sakla('maestro.bekleme') || 'normal',
  mikId: sakla('maestro.mik') || '', mikAd: '', akim: null, tepe: 0, sessizT: null, sessizUyari: false };
function sesAcik() { return SES.durum !== 'kapali'; }
const pencere = new Map();   // tool_use id -> { el, cik, t0, ajan }

function etiket(ust, alt, ipucu = false) {
  K.etiket = ust;
  K.etiketSon = ipucu ? performance.now() + 4000 : 0;
  if (!document.documentElement.dataset.holo) {
    $('cekirdek').textContent = ust;
    if (alt !== undefined) $('cekirdekAlt').textContent = alt;
  }
  if (MASA) masaDurumYaz(ust);
}
// Çekirdeğe kısa olay (app.js'te patlama, dalga, renk çakması): uyan | yanit | tamam | hata | ajan (tur) | onay | soz.
// Olay yoluyla: app.js açılmadıysa (WebGL yok) sessizce boşa gider.
let partiYuk = null;
function partiOlay(o) { if (MASA) return; (partiYuk = partiYuk || import('./parti.js')).then(() => window.dispatchEvent(new CustomEvent('maestro-parti', { detail: o }))).catch(() => { partiYuk = null; }); }
function cekirdekOlay(tur, ek) {
  if (tur === 'yanit') K.yaziliYanit = true;
  if (['soz', 'tamam', 'hata'].includes(tur)) K.yaziliYanit = false;
  if (tur === 'hata') {
    K.hataMetni = ek?.metin || 'Hata / Error';
    K.hataSon = performance.now() + 4000;
  }
  try { window.dispatchEvent(new CustomEvent('maestro-cekirdek', { detail: { tur, ...(ek || {}) } })); } catch {}
}
// Görev defteri (3. aşama, 2026-12-14): olaylar gorevler.js'e (masada yok); odak: seçili görev bir sonraki yazılı söze `gorev` alanıyla (tek iletilik)
function gorevOlay(d) { if (!MASA) window.dispatchEvent(new CustomEvent('maestro-gorev', { detail: d })); }
function gorevOdagi() { try { const k = window.maestroGorevler ? window.maestroGorevler.odakAl() : ''; return typeof k === 'string' && /^G-[1-9][0-9]{0,8}$/.test(k) ? k : undefined; } catch { return undefined; } }
function mod(m) {
  if (sesAcik() && (m === 'dusunuyor' || m === 'konusuyor')) { clearTimeout(SES.uykuT); pencereGoster(0); sesDurum(m); return; }
  K.mod = m;
  if (m === 'dusunuyor') etiket('düşünüyor');
  else if (m === 'konusuyor') etiket('konuşuyor');
}
function durumYaz(t) { $('konsolDurum').textContent = t; }
function asagi() { if (akis.dataset.gecmisOkunuyor !== '1') akis.scrollTop = akis.scrollHeight; }
function msj(sinif, metin, sesli) {
  const d = document.createElement('div');
  d.className = 'msj ' + sinif;
  if (sesli) { const s = document.createElement('span'); s.className = 'mikS'; s.textContent = typeof sesli === 'string' ? sesli : 'SES'; s.dataset.rozet = rozetAnahtari(s.textContent); d.append(s); }
  d.append(document.createTextNode(metin));
  akis.append(d); asagi();
  return d;
}
// Engine olay satırının bağlantıları (2026-12-13; panelin sistem_mesaj alanları, etiket.js olayBaglari): "Görevi aç ↗" yalnız panelin kurduğu
// https adres, onay bekleyen / beceri kartı olayında "Onaylar". Masada yok.
function iletiSaati(balon, saniye) {
  if (MASA || !Number.isFinite(saniye)) return;
  const tarih = new Date(saniye * 1000);
  const saat = document.createElement('time');
  saat.className = 'ileti-saati';
  saat.dateTime = tarih.toISOString();
  saat.textContent = tarih.toLocaleTimeString([], {hour: '2-digit', minute: '2-digit'});
  saat.title = tarih.toLocaleString();
  balon.append(saat);
}

function satirBaglari(d, o) {
  if (MASA) return d;
  for (const b of olayBaglari(o)) {
    const a = document.createElement('a'); a.className = 'sisBag'; a.textContent = b.metin;
    if (b.href) { a.href = b.href; a.target = '_blank'; a.rel = 'noopener noreferrer'; }
    else { a.href = b.hash; a.addEventListener('click', (e) => { if (location.hash === b.hash && window.maestroOnaylar) { e.preventDefault(); window.maestroOnaylar.ac(); } }); }
    d.append(' · ', a);
  }
  return d;
}

// ---------- sohbet etiketleri (2026-12-03 gece, sahibinin isteği: "hangi ses çıkışından geldiğini ya da hangi mikrofondan
// gittiğini minikçe etiketlersek analiz kolay olur") ----------
// Sözün altında geldiği yol ("Salon TV ekranı · kumanda", "konsol", "Ana PC", "SENSEI", yazıyla, Slack), yanıtın altında sesin
// çaldığı yer ("Salon TV ekranı", "konsol", "ses yok · yalnız yazı", SENSEI sesi). Panelin kullanici.giris ve bitti.ses alanları;
// eski iletilerde alan yoksa etiket yok.
const ETK_SVG = {
  mik: '<path d="M12 3a3 3 0 0 1 3 3v5a3 3 0 0 1-6 0V6a3 3 0 0 1 3-3z"/><path d="M5 11a7 7 0 0 0 14 0M12 18v3"/>',
  yazi: '<rect x="3" y="6" width="18" height="12" rx="2"/><path d="M7 10h.01M11 10h.01M15 10h.01M7 14h10"/>',
  ses: '<path d="M4 9v6h4l5 4V5L8 9H4z"/><path d="M16 9a4 4 0 0 1 0 6"/>',
  yok: '<path d="M4 9v6h4l5 4V5L8 9H4z"/><path d="M17 9l4 6M21 9l-4 6"/>',
};
function etiketEkle(balon, tur, metin) {
  if (!balon || !metin) return;
  const e = document.createElement('div'); e.className = 'msjEtiket';
  e.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">' + (ETK_SVG[tur] || '') + '</svg>';
  e.append(document.createTextNode(metin)); balon.append(e);
}
function girisYazi(g) { return !g ? '' : g.tur === 'slack' ? 'Slack' : (g.yer || '') + (g.ek ? ' · ' + g.ek : '') + (g.tur === 'yazi' ? ' · yazıyla' : ''); }
function sesYazi(s) { return !s ? '' : s.yok ? 'ses yok · yalnız yazı' : (s.yerler || []).join(' + ') + (s.karakter === 'sensei' ? ' · SENSEI sesi' : ''); }
function girisEtiketi(balon, g) { if (g) etiketEkle(balon, g.tur === 'mik' ? 'mik' : 'yazi', girisYazi(g)); }
function sesEtiketi(balon, s) { if (s && balon && !balon.querySelector('.msjEtiket')) etiketEkle(balon, s.yok ? 'yok' : 'ses', sesYazi(s)); }

// ---------- iyimser balon (2026-12-10): sahibinin sözü Enter'da ANINDA çizilir; hiçbir ağ isteği balonu bekletmez ----------
// Balon gönderimden ÖNCE, senkron çizilir ve bir `cid` ile sunucuya gider; panelin `kullanici` yankısı aynı `cid` ile gelince yeni balon
// çizilmez, bekleyen balon tamamlanır (ekler, giriş etiketi). Yankı başka sayfadan / Slack'ten / masadan geldiyse (cid yok) olağan çizilir.
const BEKLEYEN = new Map();                          // cid -> {balon, metin}
export function cidUret(rastgele = Math.random) { let s = ''; while (s.length < 12) s += Math.floor(rastgele() * 36 ** 6).toString(36); return s.slice(0, 12); }
function yerelBalon(metin, belgeler, ekVar, cid = cidUret()) {
  const balon = msj('ben bekliyor', metin || (ekVar || !(belgeler && belgeler.length) ? 'Ekteki dosyaya bak.' : 'Ekteki belgeye bak.'));
  if (EKB) EKB.belgeGoster(balon, belgeler);
  BEKLEYEN.set(cid, { balon, metin });
  return { cid, balon };
}
function yerelTamam(cid) { const y = BEKLEYEN.get(cid); DUR.birak(cid); if (!y) return null; BEKLEYEN.delete(cid); y.balon.classList.remove('bekliyor'); return y.balon; }
function yerelGeriAl(cid) {                          // ileti gitmedi: balon kalkar, metin yazma kutusuna döner (kutu boşsa)
  const y = BEKLEYEN.get(cid); DUR.birak(cid); if (!y) return;
  BEKLEYEN.delete(cid); y.balon.remove();
  if (!yazi.value && y.metin) { yazi.value = y.metin; girisDurum(); }
}
function yerelIptal(cid) {                           // sıradaki söz iptal edildi (Durdur, çarpı, başka sekme): balon kalır, metni görünür
  const y = BEKLEYEN.get(cid); DUR.birak(cid); if (!y) return;
  BEKLEYEN.delete(cid); y.balon.classList.remove('bekliyor'); y.balon.classList.add('iptal');
  const e = document.createElement('div'); e.className = 'msjEtiket'; e.textContent = 'iptal edildi'; y.balon.append(e);
}

// DUR-SAF-BAS (saf: sayfa durumuna dokunmaz, bağımlılıklar `d` ile gelir; node'da sınanır: sunucu/posta/dur_sayfa.test.mjs)
// Durdur ve sıradaki sözü iptal (2026-12-14). Düğme yalnız görünür bir tur sürerken görünür (boşta ve iç turda: beceri / rutin gizli);
// tek tık, onay sorusu yok: {t: 'dur'} gider, tur bitene dek "Durduruluyor…" kilitli kalır (panel "bos" derse çözülür). Panelin
// `sirada` dediği sözün balonunda çarpı: {t: 'sira_iptal', cid}. Escape yalnız giriş kutusu BOŞKEN, menü ya da pencere açık değilken en
// son sıraya giren sözü iptal ettirir ve metni kutuya döner; ek menüsü açıksa yalnız menüyü kapatır. Escape çalışan turu ASLA durdurmaz.
// d: {dugme, yolla(o) → gitti mi, el(etiket) → yeni öğe, geriAl(cid): balon kalkar ve metin kutuya, isaretle(cid): balon "iptal edildi"}
function durKur(d) {
  const sira = new Map();                            // cid -> {balon, carpi}: panel sırada dedi; yankı, iptal ya da geç gelene dek
  const escGeri = new Set();                         // Escape ile iptali istenen cid'ler (iptal gelince metin kutuya döner)
  let gidiyor = false, gorunur = false;
  function ciz() {
    d.dugme.hidden = !gorunur;
    d.dugme.disabled = gidiyor;
    d.dugme.setAttribute('aria-label', gidiyor ? 'Durduruluyor…' : 'Durdur');
    d.dugme.title = gidiyor ? 'Durduruluyor…' : 'Durdur: süren işi ve sıradaki sözlerimi durdurur';
    d.dugme.classList.toggle('durduruluyor', gidiyor);
  }
  function birak(cid) {
    const s = sira.get(cid);
    escGeri.delete(cid);
    if (!s) return null;
    sira.delete(cid); s.carpi.remove(); s.balon.classList.remove('sirada');
    return s;
  }
  ciz();
  return {
    durum(acik, turVar, ic) { gorunur = !!acik && !!turVar && !ic; if (!acik) gidiyor = false; ciz(); },
    tikla() { if (gidiyor || !gorunur || !d.yolla({ t: 'dur' })) return false; gidiyor = true; ciz(); return true; },
    yanit(o) { if (o && o.durum === 'bos') { gidiyor = false; ciz(); } },   // durduruluyor / zaten: tur bitene dek kilitli
    bitti() { gidiyor = false; ciz(); },
    sirada(cid, balon) {
      if (!balon || sira.has(cid)) return false;
      const c = d.el('button');
      c.type = 'button'; c.className = 'siraIptal'; c.textContent = '✕';
      c.setAttribute('aria-label', 'Sıradaki sözü iptal et'); c.title = 'Sıradaki sözü iptal et';
      c.addEventListener('click', () => { if (!c.disabled && d.yolla({ t: 'sira_iptal', cid })) c.disabled = true; });
      balon.classList.add('sirada'); balon.append(c);
      sira.set(cid, { balon, carpi: c });
      return true;
    },
    birak,
    iptalOlay(o) {                                   // panelin {t: 'sira_iptal', cid, durum: iptal | gec}
      if (!o || typeof o.cid !== 'string') return;
      const geri = escGeri.has(o.cid);
      birak(o.cid);
      if (o.durum !== 'iptal') return;               // gec: söz başlamış ya da yok; yankısı gelince balon olağan tamamlanır
      if (geri) d.geriAl(o.cid); else d.isaretle(o.cid);
    },
    tus(e, k) {                                      // k: {kutu, menuAcik, pencereAcik} → 'menu' | 'iptal' | false
      if (!e || e.key !== 'Escape' || e.isComposing) return false;
      if (k.menuAcik) return 'menu';
      if (k.kutu !== '' || k.pencereAcik) return false;
      const son = [...sira.keys()].reverse().find((c) => !escGeri.has(c) && !sira.get(c).carpi.disabled);
      if (!son || !d.yolla({ t: 'sira_iptal', cid: son })) return false;
      escGeri.add(son); sira.get(son).carpi.disabled = true;
      return 'iptal';
    },
    sayi() { return sira.size; },
  };
}
// DUR-SAF-SON
const DUR = durKur({ dugme: $('dur'), el: (a) => document.createElement(a), isaretle: (cid) => yerelIptal(cid),
  geriAl: (cid) => { if (yazi.value) yerelIptal(cid); else yerelGeriAl(cid); },   // kutuya bu arada yazıldıysa metin kaybolmasın: balon kalır
  yolla: (o) => { if (!ws || ws.readyState !== 1) return false; ws.send(JSON.stringify(o)); return true; } });
$('dur').addEventListener('click', () => { if (DUR.tikla()) { sesiKes(); durumYaz('durduruluyor…'); } });   // kendi sesi hemen; öbür uçları panel susturur
function yankiBalonu(o, gecmis) {                    // panelin yankısı bekleyen balonla eşleşiyorsa onu döndürür (sohbetin sonuna alınır: sıra sunucununki)
  const b = !gecmis && o.cid ? yerelTamam(o.cid) : null;
  if (o.cid && BASKONUS.donen.has(o.cid)) basKonusUlasmis(o.cid);
  if (b && b !== akis.lastElementChild) { akis.append(b); asagi(); }
  if (b && o.metin && b.firstChild && b.firstChild.nodeType === 3) b.firstChild.nodeValue = o.metin;
  return b;
}

function ekGoster(balon, ekler) {                    // gönderilen mesajın altında küçük önizleme ya da dosya adı
  if (MASA || !ekler || !ekler.length) return;       // masada /gelen/* tünelden açılmaz (görsel istenmez)
  const kutu = document.createElement('div'); kutu.className = 'msjek';
  for (const yol of ekler) {
    if (/\.(jpe?g|png|webp|gif)$/i.test(yol)) { const g = document.createElement('img'); g.src = '/' + yol; g.alt = 'ek'; g.loading = 'lazy'; kutu.append(g); }
    else { const s = document.createElement('span'); s.textContent = yol.replace(/^gelen\/\d{8}-\d{6}-/, ''); kutu.append(s); }
    const kaydet = EKB && EKB.kaydetDugmesi(yol);     // ters yön: sohbete yüklenen dosyayı Kütüphane'ye kaydet (sahibinin kapısı)
    if (kaydet) kutu.append(kaydet);
  }
  balon.append(kutu);
}

// ---------- ajan / araç pencereleri ----------
function pencereAc(o) {
  const ust = o.ust && pencere.get(o.ust);
  if (ust && ust.ajan) {                       // alt ajanın araç çağrısı: kendi penceresinde satır
    satirEkle(ust, `▸ ${o.ad} ${o.ozet}`);
    pencere.set(o.id, { ust });
    return;
  }
  const el = document.createElement('div');
  el.className = 'ajan' + (o.ajan ? ' ajanli' : '');
  const bas = document.createElement('div'); bas.className = 'bas';
  const nokta = document.createElement('i'), ad = document.createElement('span'), sure = document.createElement('em');
  ad.textContent = o.ajan ? (o.tur || 'alt ajan') : o.ad;
  bas.append(nokta, ad, sure);
  const oz = document.createElement('div'); oz.className = 'oz'; oz.textContent = o.ozet || '';
  const cik = document.createElement('div'); cik.className = 'cik';
  el.append(bas, oz, cik);
  ajanlar.append(el);
  pencere.set(o.id, { el, cik, sure, t0: performance.now(), ajan: !!o.ajan, metin: null });
  while (ajanlar.children.length > 8) ajanlar.firstChild.remove();
}
function satirEkle(p, metin, sinif) {
  if (!p.cik) return;
  const d = document.createElement('div'); if (sinif) d.className = sinif; d.textContent = metin;
  p.cik.append(d); p.metin = null;
  while (p.cik.children.length > 6) p.cik.firstChild.remove();
}
function pencereKapat(o) {
  const p = pencere.get(o.id);
  if (!p) return;
  if (p.ust) { if (o.hata) satirEkle(p.ust, '✕ ' + o.ozet); return; }
  p.el.classList.add(o.hata ? 'hata' : 'bitti');
  p.sure.textContent = ((performance.now() - p.t0) / 1000).toFixed(1) + ' sn' + (p.ek || '');
  if (o.ozet) satirEkle(p, o.ozet, 'm');
  p.bitis = performance.now();
  setTimeout(() => { if (p.el.isConnected && ajanlar.children.length > 3) p.el.remove(); }, p.ajan ? 45000 : 12000);
}
setInterval(() => { for (const p of pencere.values()) if (p.el && !p.bitis) p.sure.textContent = Math.round((performance.now() - p.t0) / 1000) + ' sn' + (p.ek || ''); }, 1000);

// ---------- onay kapısı: bu bağlantının Cloudflare Access doğrulaması (sunucu bağlanınca 'erisim' olayıyla bildirir) ----------
// Onay vermek ve otomatik onayı açmak yalnız doğrulanmış bağlantıdan kabul edilir; reddetmek ve kapatmak her zaman.
// Doğrulama bağlanırken sunulan belirtecin süresi (bitis = exp) dolana kadar geçerlidir. Süresi dolmuş bağlantıda Onayla'ya
// basılınca konsol önce Access oturumunun hâlâ geçerli olup olmadığını yokluyor (aynı kaynaklı HEAD /, yönlendirme izlenmez):
// geçerliyse (ör. başka bir sekme oturumu tazelemiş) yeniden bağlanır, yeni belirteçle kararı BİR KEZ, 20 sn içinde yeniden
// gönderir; kart kaybolmaz (geçmişten yeniden çizilir). Oturum bittiyse çalışan bağlantıya dokunmaz, kartı yeniden yanıtlanabilir
// bırakır ve "sayfayı yenileyin" der (yenileme Cloudflare girişinden geçip yeni belirteç alır).
const ERISIM = { dogrulandi: false, bitis: 0, yapilandirildi: true, neden: '', tekrar: null, sonYeniden: 0, hata: 0 };
const TEKRAR_MS = 20000;
const erisimDoldu = () => ERISIM.bitis > 0 && Date.now() / 1000 >= ERISIM.bitis - 5;
let erisimKutu = null;
function erisimUyari(metin, yenile) {
  if (!erisimKutu) {
    erisimKutu = document.createElement('div'); erisimKutu.className = 'msj sis h'; erisimKutu.setAttribute('role', 'status');
    erisimKutu.style.cssText = 'align-self:stretch;margin:0 0 8px;padding:8px 12px;border:1px solid var(--hata-orta);border-radius:var(--r-2);background:var(--hata-zayif);text-align:left;line-height:1.5';
    akis.parentNode.insertBefore(erisimKutu, akis);
  }
  erisimKutu.textContent = metin || ''; erisimKutu.hidden = !metin;
  if (metin && yenile) {
    const b = document.createElement('button'); b.type = 'button'; b.textContent = 'Sayfayı yenile';
    b.style.cssText = 'margin-left:8px;padding:4px 10px;font:inherit;background:transparent;color:inherit;border:1px solid currentColor;border-radius:var(--r-1);cursor:pointer';
    b.addEventListener('click', () => location.reload());
    erisimKutu.append(' ', b);
  }
}
const OTURUM_DOLDU = 'Oturumun doğrulama süresi doldu: onay vermek için sayfayı yenileyin (Cloudflare yeniden giriş isteyebilir). Bekleyen kart kaybolmaz.';
function izinKapali() { return !ERISIM.yapilandirildi; }
// Sürüm (2026-12-02 ikinci sınama, Y3): panel güncellenince konsol KENDİLİĞİNDEN YENİLENMEZ (sahibi yazarken sayfa gitmesin);
// küçük, sakin bir "yeni sürüm var · yenile" düğmesi çıkar. Masa penceresi her açılışta taze yüklenir (bu olayı masa tüketir).
const KONSOL_SURUM = (document.querySelector('meta[name="maestro-surum"]') || {}).content || '';
function surumGoster(o) {
  const b = $('surumYeni');
  if (b) b.hidden = !(KONSOL_SURUM && o && typeof o.konsol === 'string' && o.konsol && o.konsol !== KONSOL_SURUM);
}
if ($('surumYeni')) $('surumYeni').addEventListener('click', () => location.reload());
function erisimGoster(o) {
  Object.assign(ERISIM, { dogrulandi: !!o.dogrulandi, bitis: o.bitis || 0, yapilandirildi: o.yapilandirildi !== false, neden: o.neden || '', hata: 0 });
  otoYaz();
  for (const x of onaylar.values()) { if (!x.gonderildi) x.izin.disabled = izinYok(x); }
  if (izinKapali()) erisimUyari('Onaylar kapalı: Cloudflare Access ayarı eksik (/etc/maestro/ops.env: MAESTRO_CF_TAKIM, MAESTRO_CF_AUD, MAESTRO_SAHIP_EPOSTA). Ayarlanana kadar onay verilemez ve otomatik onay açılamaz; kartlar yalnız reddedilebilir.');
  else if (!ERISIM.dogrulandi) erisimUyari('Bu bağlantı Cloudflare Access ile doğrulanmadı' + (ERISIM.neden ? ' (' + ERISIM.neden + ')' : '') + ': bu sekmeden onay verilemez, otomatik onay açılamaz; yalnız reddedebilirsiniz.', true);
  else erisimUyari('');
  const t = ERISIM.tekrar;                                             // yeniden bağlanmadan önce verilen karar
  if (!t) return;
  if (Date.now() - t.zaman > TEKRAR_MS || !ERISIM.dogrulandi || erisimDoldu() || !ws || ws.readyState !== 1) { tekrarBirak(); return; }
  ERISIM.tekrar = null;
  if (t.m.t === 'onay_yanit') {
    const x = onaylar.get(t.m.id);                 // geçmişten yeniden çizilen kart; yoksa bu arada yanıtlanmış
    if (x) { x.gonderildi = true; x.izin.disabled = x.ret.disabled = true; x.durum.textContent = ''; ws.send(JSON.stringify(t.m)); }
  } else ws.send(JSON.stringify(t.m));
}
function tekrarBirak() {                           // bekleyen kararı bırak: kart yeniden yanıtlanabilir, anahtar gerçek durumu gösterir
  const t = ERISIM.tekrar; ERISIM.tekrar = null;
  if (t && t.m.t === 'onay_yanit') {
    const x = onaylar.get(t.m.id);
    if (x) { x.gonderildi = false; x.izin.disabled = izinYok(x); x.ret.disabled = false; x.durum.textContent = 'onay için sayfayı yenileyin'; }
  }
  if (t && t.m.t === 'oto_onay') otoYaz();
  erisimUyari(OTURUM_DOLDU, true);
}
function yenidenBaglan() {                         // aynı sayfada yeni WebSocket: Cloudflare güncel belirteci ekler
  ERISIM.sonYeniden = Date.now();
  const eski = ws; ws = null;
  if (eski) { eski.onclose = null; eski.onmessage = null; try { eski.close(); } catch {} }
  yenidenMs = 1000; baglan();
}
async function oturumTazele(m, durumEl) {          // Access oturumu geçerliyse yeniden bağlan, değilse bağlantıya dokunma
  ERISIM.tekrar = { m, zaman: Date.now() };
  if (durumEl) durumEl.textContent = 'oturum denetleniyor…';
  let canli = false;
  try { const r = await fetch('./', { method: 'HEAD', cache: 'no-store', credentials: 'same-origin', redirect: 'manual' }); canli = r.ok && r.type !== 'opaqueredirect'; } catch {}
  if (!ERISIM.tekrar) return;
  if (canli) yenidenBaglan(); else tekrarBirak();
}
function kararGonder(m, durumEl) {                // izin/oto açma: belirteç süresi geçmişse önce oturumu tazele
  if (!ws || ws.readyState !== 1) return false;
  if ((m.karar === 'izin' || m.acik === true) && erisimDoldu()) {
    if (ERISIM.tekrar || Date.now() - ERISIM.sonYeniden < 30000) { erisimUyari(OTURUM_DOLDU, true); return false; }
    oturumTazele(m, durumEl); return true;
  }
  ws.send(JSON.stringify(m)); return true;
}
function onayReddi(o) {                            // sunucu onay_yanit/izin ya da oto_onay/açık'ı kabul etmedi
  if (o.t === 'oto_red') {
    if (o.yeniden) erisimUyari(OTURUM_DOLDU, true);
    else msj('sis h', o.metin || 'Otomatik onay isteği reddedildi.');
    return;
  }
  const m = { t: 'onay_yanit', id: o.id, karar: 'izin' };
  const x = o.id ? onaylar.get(o.id) : null;
  if (o.yeniden && !ERISIM.tekrar && Date.now() - ERISIM.sonYeniden > 30000) { oturumTazele(m, x && x.durum); return; }
  if (x) { x.gonderildi = false; x.izin.disabled = izinYok(x); x.ret.disabled = false; x.durum.textContent = o.metin || 'onay verilemedi'; }
  else msj('sis h', o.metin || 'otomatik onay açılamadı');
  if (o.yeniden) erisimUyari(OTURUM_DOLDU, true);
}

// ---------- onay kartları ----------
const onaylar = new Map();
// Kartın gövdesi (konsol ve masa): metin kısaltılmışsa "Tümünü göster"e basılana dek `gorundu` false kalır, Onayla kapalıdır.
function onayGovdesi(o, acilinca) {
  const m = onayMetni(o), g = { gorundu: !m.uzun || !!o.oto, dugumler: [] };
  const pre = document.createElement('pre'); pre.textContent = m.uzun ? m.metin.slice(0, ONAY_KISA) + ' …' : m.metin; g.dugumler.push(pre);
  if (m.uyari && !o.oto) { const u = document.createElement('div'); u.className = 'oa h'; u.textContent = m.uyari; g.dugumler.push(u); }
  if (!g.gorundu) {
    const t = document.createElement('button'); t.type = 'button'; t.className = 'tumu'; t.textContent = `Tümünü göster (${m.uzunluk.toLocaleString('tr-TR')} karakter)`;
    t.addEventListener('click', () => { pre.textContent = m.metin; pre.classList.add('tam'); pre.tabIndex = 0; t.remove(); g.gorundu = true; acilinca(); pre.focus(); });
    g.dugumler.push(t);
  }
  return g;
}
function izinYok(x) { return izinKapali() || !x.govde.gorundu; }
function onayKarti(o) {
  const onceki = onaylar.get(o.id);
  // Geçmiş yeniden çizilirken eski kart akıştan ayrılmış olabilir.
  const k = onceki && onceki.k.isConnected ? onceki.k : document.createElement('div');
  if (k.isConnected && k.classList.contains('oto') === !!o.oto) return;
  k.className = 'onay' + (o.oto ? ' oto' : '');
  const nd = o.oto ? '' : onayNedenYazi(o.neden);   // otomatik onay açıkken kart neden çıktı (panelin "neden" alanı; 2026-12-13)
  const b = document.createElement('div'); b.className = 'ob'; b.textContent = (o.oto ? 'Otomatik onay · ' : 'Onay gerekiyor · ') + o.arac + (nd ? ' · ' + nd : '');
  const a = document.createElement('div'); a.className = 'oa'; a.textContent = o.aciklama ? "Maestro'nun açıklaması: " + o.aciklama : '';
  const govde = onayGovdesi(o, () => { if (!x.gonderildi) izin.disabled = izinYok(x); });
  const d = document.createElement('div'); d.className = 'od';
  const izin = document.createElement('button'), ret = document.createElement('button'), durum = document.createElement('span');
  izin.type = ret.type = 'button'; izin.className = 'izin'; ret.className = 'ret'; izin.textContent = 'Onayla'; ret.textContent = 'Reddet';
  const x = { k, izin, ret, durum, govde, gonderildi: false };
  izin.disabled = izinYok(x);
  const yanit = (karar) => { if (kararGonder({ t: 'onay_yanit', id: o.id, karar }, durum)) { x.gonderildi = true; izin.disabled = ret.disabled = true; } };
  izin.addEventListener('click', () => yanit('izin'));
  ret.addEventListener('click', () => yanit('ret'));
  if (o.oto) d.append(durum); else d.append(izin, ret, durum);
  k.replaceChildren(b, ...govde.dugumler); if (o.aciklama) k.append(a); k.append(d);
  if (!k.isConnected) akis.append(k);
  asagi();
  onaylar.set(o.id, x);
  K.onay = onaylar.size;                         // çekirdek: bekleyen kart varken kehribar dikkat nabzı
}
const ONAY_KAYNAK = { slack: "Slack'ten", bildirim: 'Bildirimden', 'masa-ses': 'Masadan sesle', 'masa-el': 'Masadan elle' };
function onayKapat(o) {
  const x = onaylar.get(o.id);
  if (!x) return;
  x.izin.remove(); x.ret.remove();
  x.k.classList.add(o.karar === 'izin' || o.karar === 'oto' ? 'verildi' : 'reddedildi');
  x.k.classList.toggle('oto', o.karar === 'oto');
  const kim = ONAY_KAYNAK[o.kaynak];
  x.durum.textContent = o.karar === 'oto' ? '' : o.karar === 'izin' ? (kim ? kim + ' onaylandı' : 'Onaylandı') : o.karar === 'sure' ? 'Süre doldu, reddedildi'
    : o.karar === 'kapandi' ? 'Oturum kapandı' : o.karar === 'beklemiyor' ? 'Artık beklemiyor' : o.karar === 'iptal' ? 'Durduruldu, iptal edildi'
    : (kim ? kim + ' reddedildi' : 'Reddedildi');
  onaylar.delete(o.id);
  K.onay = onaylar.size;
}

function kartEsitle(l) {                          // panelin bekleyen kart listesi (2026-12-02 gece): listede olmayan kart kalkar
  const ids = new Set((Array.isArray(l) ? l : []).map(String));
  for (const id of [...onaylar.keys()]) if (!ids.has(id)) onayKapat({ id, karar: 'beklemiyor' });
}

// Claude abonelik kullanımı: Claude Code'un bildirdiği pencereler (haftalık, 5 saatlik)
const PENCERE = { five_hour: '5 saatlik sınır', seven_day: 'Haftalık sınır', seven_day_opus: 'Haftalık Opus sınırı', seven_day_sonnet: 'Haftalık Sonnet sınırı', seven_day_overage_included: 'Haftalık (ek kullanım dahil)' };
function kullanimGoster(k) {
  const kutu = $('aKullanim');
  const girdiler = Object.entries((k && k.pencereler) || {});
  kutu.textContent = '';
  if (!girdiler.length) { const s = document.createElement('small'); s.textContent = 'Henüz veri yok; ilk yanıttan sonra görünür.'; kutu.append(s); $('kullanimRozet').hidden = true; return; }
  let enYuksek = 0;
  for (const [ad, w] of girdiler.sort((a, b) => (a[0].length - b[0].length))) {
    const y = Math.round(w.oran * 100); enYuksek = Math.max(enYuksek, ad.includes('overage') ? 0 : y);
    const d = document.createElement('div'); d.className = 'kul';
    const ust = document.createElement('div'), a = document.createElement('span'), b = document.createElement('b');
    a.textContent = PENCERE[ad] || ad; b.textContent = '% ' + y;
    ust.append(a, b);
    const c = document.createElement('div'); c.className = 'cubuk'; const i = document.createElement('i'); i.style.width = Math.min(100, y) + '%'; i.className = y >= 90 ? 'kotu' : y >= 75 ? 'uyari' : ''; c.append(i);
    const s = document.createElement('small');
    s.textContent = w.sifirlanma ? new Date(w.sifirlanma * 1000).toLocaleString('tr-TR', { day: 'numeric', month: 'long', hour: '2-digit', minute: '2-digit' }) + ' sıfırlanır' : '';
    d.append(ust, c, s); kutu.append(d);
  }
  if (k.ek_kullanim) { const s = document.createElement('small'); s.className = 'h'; s.textContent = 'Ek (ücretli) kullanım devrede.'; kutu.append(s); }
  const r = $('kullanimRozet');
  r.hidden = enYuksek < 75; r.textContent = '% ' + enYuksek; r.className = 'kullanim ' + (enYuksek >= 90 ? 'kotu' : 'uyari');
}
$('aModel').addEventListener('change', (e) => { if (ws && ws.readyState === 1) ws.send(JSON.stringify({ t: 'model', model: e.target.value })); });

// otomatik onay anahtarı: durum sunucuda tutulur, seçtiğiniz süre dolunca kendiliğinden kapanır
// İpucu (2026-12-13): panelin "oto" olayındaki kapsam (dar | genis: MAESTRO_OTO_KAPSAM) ve uzakta (sor | gec: MAESTRO_OTO_UZAKTA) alanlarından.
// Alanlar YALNIZ BİLGİDİR: kararı panel (izin_istegi) verir, sayfa bunlardan karar çıkarmaz. Alan yoksa ya da tanınmazsa yansız metin
// (index.html'deki varsayılanla aynı). Altyapı betiği kartları Ortak'ındır, bu anahtardan etkilenmez; Slack'ten sorulduklarını söyleyen
// cümle, panel Slack'in bu kurulumda kapalı olduğunu bildirirse (slack: false) yazılmaz.
// OTO-SAF-BAS (saf: node'da sınanır: sunucu/posta/oto_ipucu.test.mjs)
const OTO_IPUCU = {
  bas: 'Açıkken komutlar sorulmadan çalışır ve arayüz kırmızıya döner; seçtiğiniz süre dolunca kendiliğinden kapanır.',
  dar: 'Başkasına giden mesajlar (Slack, Chatwoot, sosyal medya …), altyapı değişiklikleri ve televizyona uygulama kurma yine sorulur.',
  genis_sor: 'Altyapı değişiklikleri de siz başındayken sorulmadan çalışır. Başında sayılırsınız: görünür bir '
    + "konsol sekmesi ya da onay verebilen bir masa penceresi açıksa ya da iş az önce konuştuğunuz televizyondan veya SENSEI'den geldiyse. "
    + "Slack'ten gelen işte ve başında değilken yine sorulur.",
  genis_gec: 'Altyapı değişiklikleri de sorulmadan çalışır; siz başında değilken de.',
  dis: 'Dışarıya giden mesaj, yayın ve beceri değişikliği her zaman sorulur.',
  genis_tv: "Televizyondan verilen işte Chatwoot'a yazma ve televizyona uygulama kurma yine sorulur.",
  yansiz: 'Başkasına giden mesajların ve altyapı değişikliklerinin yine sorulup sorulmadığı panelin ayarına bağlıdır.',
  koruma: 'Onay kapısına, kimliklere ve anahtarlara dokunan işler hiçbir ayarda sorulmadan çalışmaz.',
  altyapi: "Altyapı betiği kartları bu anahtardan etkilenmez: her zaman Slack'ten sorulur.",
};
function otoIpucu(o) {                              // → anahtarın açıklaması (başlıksız; title'da "Otomatik onay: " öne eklenir)
  const k = o && o.kapsam, u = o && o.uzakta, T = OTO_IPUCU;
  const orta = k === 'dar' ? [T.dar] : k === 'genis' && u === 'sor' ? [T.genis_sor, T.dis, T.genis_tv] : k === 'genis' && u === 'gec' ? [T.genis_gec, T.dis, T.genis_tv] : [T.yansiz];
  return [T.bas, ...orta, T.koruma, ...(o && o.slack === false ? [] : [T.altyapi])].join(' ');
}
// OTO-SAF-SON
let otoBitis = 0, otoBaslangic = 0, otoDakika = 0, otoZamanlayici = 0;
function otoGoster(o) {
  const pencere = $('otoSurePencere');
  if (pencere.open) {
    const baslangic = pencere.dataset.baslangic;
    if (baslangic ? !o.acik || Number(baslangic) !== o.baslangic || otoDakika !== o.dakika : o.acik) pencere.close();
  }
  otoBaslangic = o.baslangic || 0;
  otoDakika = o.dakika || 0;
  otoBitis = o.acik ? performance.now() + o.kalan * 1000 : 0;
  clearTimeout(otoZamanlayici);
  if (o.acik) otoZamanlayici = setTimeout(otoYaz, o.kalan * 1000);
  $('otoOnay').checked = o.acik;
  const ipucu = otoIpucu(o), etiketE = $('otoOnay').closest('label'), not = $('aOtoNot');
  if (etiketE) etiketE.title = 'Otomatik onay: ' + ipucu;
  if (not) not.textContent = ipucu + ' Yalnız doğrulanmış sahibin oturumundan açılır.';
  otoYaz();
}
function otoYaz() {
  const kalan = Math.max(0, Math.ceil((otoBitis - performance.now()) / 60000));
  const acik = kalan > 0;
  $('otoOnay').disabled = !acik && !ERISIM.dogrulandi;
  $('otoUzat').hidden = !(acik && otoDakika > 0 && otoDakika < 720 && ERISIM.dogrulandi && !MASA);
  const rozet = $('otoRozet');
  rozet.disabled = $('otoOnay').disabled;
  rozet.setAttribute('aria-checked', String(acik));
  rozet.textContent = acik ? `Oto onay · ${kalan} dk` : 'Oto onay';
  if (!acik && $('otoOnay').checked) $('otoOnay').checked = false;
  if (window.maestroTema) window.maestroTema(acik ? 'kirmizi' : 'mavi');   // otomatik onay açıkken arayüz kırmızıya döner
}
function otoDurumSor() {
  if (otoDakika && !document.hidden && ws && ws.readyState === 1) ws.send(JSON.stringify({ t: 'oto_durum' }));
}
setInterval(() => { otoYaz(); otoDurumSor(); }, 30000);
document.addEventListener('visibilitychange', otoDurumSor);
window.addEventListener('pageshow', otoDurumSor);
function otoSureSec(uzat) {
  const secim = $('otoDakika'), pencere = $('otoSurePencere');
  for (const secenek of secim.options) secenek.disabled = uzat && Number(secenek.value) <= otoDakika;
  secim.value = uzat ? Array.from(secim.options).find(o => !o.disabled).value : '120';
  pencere.dataset.baslangic = uzat ? String(otoBaslangic) : '';
  $('otoSureBaslik').textContent = uzat ? 'Otomatik onay süresini uzat' : 'Otomatik onayı aç';
  $('otoSureUygula').textContent = uzat ? 'Uzat' : 'Aç';
  pencere.showModal();
}
$('otoOnay').addEventListener('change', (e) => {
  if (e.target.checked) {
    e.target.checked = false;
    otoSureSec(false);
  } else {
    // Sunucu kapandığını bildirene kadar her iki anahtar da açık gösterir.
    e.target.checked = true;
    kararGonder({ t: 'oto_onay', acik: false });
  }
});
$('otoUzat').addEventListener('click', () => otoSureSec(true));
$('otoVazgec').addEventListener('click', () => $('otoSurePencere').close());
$('otoSureForm').addEventListener('submit', (e) => {
  e.preventDefault();
  const pencere = $('otoSurePencere'), baslangic = pencere.dataset.baslangic;
  const istek = { t: 'oto_onay', acik: true, dakika: Number($('otoDakika').value) };
  if (baslangic) istek.baslangic = Number(baslangic);
  if (kararGonder(istek)) pencere.close();
  else msj('sis h', 'Otomatik onay isteği iletilemedi.');
});
$('otoRozet').addEventListener('click', () => $('otoOnay').click());

// ---------- ses çalma ----------
// Zincir: kaynak → sesKazanc (araya girmede kısma/sönüm) → analiz → çıkış. Çalan parçanın başlığı (sira, soru, söylenen metin)
// ve başlama anı tutulur: kesintide çalma konumu (sıra + oran + ms) sunucuya "kes" iletisiyle gider (2026-12-01; sunucu duyulan
// yere kadar kırpar ve bir sonraki söze "söylenmemiş kısım" notunu ekler).
let ac, analiz, sesKazanc, sesKuyruk = [], calan = null, bekleyenSes = null, sesBitince = null;
const CALMA = { baslik: null, bas: 0, sure: 0, turIlk: null, sonSoru: false, sonBitis: -1e9 };
function sesBaglami() {
  if (!ac) {
    ac = new (window.AudioContext || window.webkitAudioContext)();
    analiz = ac.createAnalyser(); analiz.fftSize = 256; analiz.connect(ac.destination);
    sesKazanc = ac.createGain(); sesKazanc.connect(analiz);
  }
  if (ac.state === 'suspended' || ac.state === 'interrupted') ac.resume().catch(() => {});   // interrupted: iOS'ta arama sonrası
  return ac;
}
async function sesEkle(buf, baslik) {
  try {
    const ses = await sesBaglami().decodeAudioData(buf);
    // masa kapanırken (veda, Aşama 8.3) çözümü yolda olan başka ses çalınmaz; yalnız veda
    if (MASA && (MASA_D.kapandi || MASA_D.birak) && !(MASA_D.birak && baslik && baslik.masa === 'soyle' && baslik.kod === 'veda')) return;
    if (BASKONUS.kur?.basili()) {                  // kullanıcı düğmeye basmış konuşuyor: yolda olan yanıt sesi mikrofona karışmaz, kesinti sayılır
      if (!BASKONUS.kesildi) { BASKONUS.kesildi = true; kesGonder('yeni_soz'); }
      return;
    }
    if (baslik && baslik.soz) SES.soylenen = (SES.soylenen + ' ' + baslik.soz).slice(-3000);   // yankı denetimi: sese giden metin
    sesKuyruk.push({ ses, baslik: baslik || {} });
    if (!calan) sesCal();
  } catch (e) { msj('sis h', 'ses çözülemedi: ' + e.message); }
}
function calmaBildir(olay) {                     // çalma başı/sonu panele: masada onayın yankı denetimi, her yerde mikrofon kapısı (2026-12-02)
  if (MASA) return masaTts(olay);
  if (ws && ws.readyState === 1) ws.send(JSON.stringify({ t: 'masa_tts', olay, an: performance.now() }));
}
function sesCal() {
  const p = sesKuyruk.shift();
  if (calan) { CALMA.sonSoru = !!(CALMA.baslik && CALMA.baslik.soru); CALMA.sonBitis = performance.now(); }
  if (!p) { if (calan) calmaBildir('bitti'); calan = null; CALMA.baslik = null; arayaUygula(ARAYA.makine && ARAYA.makine.oynat(false, performance.now())); if (MASA && MASA_D.birak && MASA_D.birak.ses) { MASA_D.birak.bitir(); return; } if (!mesgul) bosaDon(); return; }
  if (!calan) calmaBildir('basladi');               // yankı denetimi ve mikrofon kapısı: çalma aralığı sunucuya bildirilir
  const ilk = !calan;
  calan = ac.createBufferSource(); calan.buffer = p.ses; calan.connect(sesKazanc);
  calan.onended = sesCal;
  CALMA.baslik = p.baslik; CALMA.bas = ac.currentTime; CALMA.sure = p.ses.duration;
  if (CALMA.turIlk == null && p.baslik.sira >= 0) CALMA.turIlk = performance.now();
  if (ilk) { sesKazanc.gain.cancelScheduledValues(ac.currentTime); sesKazanc.gain.setValueAtTime(1, ac.currentTime); }
  if (ARAYA.makine) arayaUygula(ARAYA.makine.oynat(true, performance.now(), !!p.baslik.soru));
  mod('konusuyor'); calan.start();
}
function sesiKes() {
  sesKuyruk = [];
  if (calan) { calan.onended = null; try { calan.stop(); } catch {} calan = null; CALMA.baslik = null; calmaBildir('bitti'); }
  if (ARAYA.makine) ARAYA.makine.oynat(false, performance.now());
  if (sesKazanc) { try { sesKazanc.gain.cancelScheduledValues(ac.currentTime); sesKazanc.gain.setValueAtTime(1, ac.currentTime); } catch {} }
}
function calmaKonumu() {                         // çalan parçanın sırası ve konumu; çalmıyorsa sıradaki parçanın başı
  if (calan && CALMA.baslik && CALMA.baslik.sira >= 0) {
    const ms = Math.max(0, (ac.currentTime - CALMA.bas) * 1000);
    return { sira: CALMA.baslik.sira, ms: Math.round(ms), oran: CALMA.sure > 0 ? Math.min(1, ms / 1000 / CALMA.sure) : 0 };
  }
  const p = sesKuyruk.find((x) => x.baslik && x.baslik.sira >= 0);
  return p ? { sira: p.baslik.sira, ms: 0, oran: 0 } : {};
}
function kesGonder(neden, tepkiMs) {             // sözü kesildi: konumu (ses durmadan önce) sunucuya bildir
  if (!ws || ws.readyState !== 1) return;
  const m = { t: 'kes', neden, ...calmaKonumu() };
  if (Number.isFinite(tepkiMs)) { m.tepki_ms = Math.round(tepkiMs); if (CALMA.turIlk != null) m.erken = performance.now() - tepkiMs - CALMA.turIlk <= 1500; }
  ws.send(JSON.stringify(m));
}
function sesKis(kis) {                           // araya girme: şüphede %25'e (80 ms), geri alınca tam ses (300 ms)
  if (!sesKazanc) return;
  const s = ARAYA.ayar ? ARAYA.ayar.sure : { kis_oran: 0.25, kis_rampa_ms: 80, acma_rampa_ms: 300 }, t = ac.currentTime, g = sesKazanc.gain;
  g.cancelScheduledValues(t); g.setValueAtTime(g.value, t);
  g.linearRampToValueAtTime(kis ? s.kis_oran : 1, t + (kis ? s.kis_rampa_ms : s.acma_rampa_ms) / 1000);
}
function sesiSondur() {                          // doğrulanmış kesinti: kısa sönümle dur (kuyruk hemen boşalır)
  sesKuyruk = [];
  if (!calan || !sesKazanc) return sesiKes();
  const ms = ARAYA.ayar ? ARAYA.ayar.sure.dur_sonum_ms : 120, t = ac.currentTime, g = sesKazanc.gain;
  g.cancelScheduledValues(t); g.setValueAtTime(g.value, t); g.linearRampToValueAtTime(0.0001, t + ms / 1000);
  const c = calan; calan.onended = null;
  setTimeout(() => { if (calan === c) sesiKes(); }, ms + 10);
}
function sesKesildiyse(neden) {                  // yeni söz gönderilirken ses çalıyorsa: bu da kesintidir (konumla bildirilir)
  if (calan || sesKuyruk.length) kesGonder(neden);
  sesiKes();
}
function bosaDon() { K.seviye = 0; if (sesAcik()) takipPenceresi(); else K.mod = 'bos'; }
const frek = new Uint8Array(128);
(function olc() {
  if (calan && analiz) { analiz.getByteFrequencyData(frek); let s = 0; for (let i = 2; i < 48; i++) s += frek[i]; K.seviye = Math.min(1, s / 46 / 150); }
  else if (sesAcik() && SES.durum !== 'dusunuyor') K.seviye = Math.max(mikSeviye, alkisParlama());
  else K.seviye = 0;
  if (ayarAcik) { $('aMikC').style.width = (sesAcik() ? Math.round(mikSeviye * 100) : 0) + '%'; $('aMikDurum').textContent = !sesAcik() ? '' : (SES.olasilik || 0) > 0.5 ? 'konuşma algılanıyor' : mikSeviye > 0.03 ? 'ses var' : 'sessiz'; }
  requestAnimationFrame(olc);
})();

// ---------- Duygu tonu: patronun cümlesine göre çekirdek rengi (app.js K.duygu'yu ~8 sn uygular) ----------
// Hafif sezgi: Türkçe kök sözcükler + ünlem/soru/büyük harf. Ağ yok, model yok.
const DUYGU_SOZ = {
  nese: ['tesekkur', 'sagol', 'sag ol', 'eyvallah', 'mersi', 'harika', 'super', 'mukemmel', 'muhtesem', 'bravo', 'aferin', 'tebrik',
    'helal', 'efsane', 'guzel', 'sevindim', 'sevindir', 'mutlu', 'cok iyi', 'enfes', 'kusursuz', 'eline saglik', 'ellerine saglik', 'iyi is'],
  ofke: ['sinir', 'kizgin', 'kizdim', 'kiziyorum', 'ofke', 'berbat', 'rezalet', 'sacma', 'bikt', 'yeter artik', 'aptal', 'salak',
    'lanet', 'kahretsin', 'hala bekli', 'hala olmadi', 'hala calismiyor', 'nerede kaldi', 'ne zaman bitecek', 'yine mi', 'yine olmadi', 'hic calismiyor', 'rezil'],
  uzuntu: ['uzgun', 'uzul', 'uzucu', 'maalesef', 'endise', 'kaygi', 'korku', 'korkuyor', 'mutsuz', 'yorgun', 'keske', 'tedirgin',
    'stres', 'moralim', 'sikinti', 'kotu hab', 'yalniz hiss', 'dertli', 'canim sikk'],
  heyecan: ['heyecan', 'yasasin', 'oley', 'hadi bakalim', 'haydi', 'sabirsiz', 'coskulu', 'muthis', 'bomba', 'nihayet', 'sonunda oldu', 'baslayalim'],
  saskinlik: ['vay', 'hayret', 'sasir', 'inanilmaz', 'inanamiyorum', 'ciddi misin', 'gercekten mi', 'nasil yani', 'oha', 'hadi canim', 'yok artik', 'olamaz'],
};
function duyguBul(ham) {
  if (!ham || typeof ham !== 'string') return null;
  const t = ham.toLocaleLowerCase('tr').replace(/sınır/g, 'hudut').replace(/[çğıöşüâîû]/g, (c) => 'cgiosuaiu'['çğıöşüâîû'.indexOf(c)]);
  const p = { nese: 0, ofke: 0, uzuntu: 0, heyecan: 0, saskinlik: 0 };
  for (const d in DUYGU_SOZ) for (const s of DUYGU_SOZ[d]) {
    const r = new RegExp('(^|[^a-z])' + s.replace(/ /g, '\\s+') + '[a-z]*(\\s+[a-z]+)?', 'g');
    for (const m of t.matchAll(r)) {
      // "hiç güzel değil", "harika değil": olumluyu olumsuzlar
      if (d === 'nese' && /\s(degil|olmamis|olmadi)\b/.test(m[0])) { p.ofke += 0.6; continue; }
      p[d] += 1;
    }
  }
  const harf = ham.replace(/[^A-Za-zÇĞİÖŞÜçğıöşü]/g, ''), buyuk = ham.replace(/[^A-ZÇĞİÖŞÜ]/g, '').length;
  const bagiriyor = harf.length >= 6 && buyuk / harf.length > 0.6;
  const unlem = (ham.match(/!/g) || []).length;
  if (/\?!|!\?/.test(ham)) p.saskinlik += 1.5;
  if (bagiriyor) { if (p.nese || p.heyecan) p.heyecan += 1.5; else p.ofke += 1.5; }
  let en = null, deger = 0;
  for (const d in p) if (p[d] > deger) { en = d; deger = p[d]; }
  if (!en && unlem >= 2) en = 'heyecan';                 // anahtar sözcük yok ama çoklu ünlem
  return en;                                             // null = sakin/nötr: tema rengi
}
window.maestroDuygu = duyguBul;

// ---------- genel ayar (saat dilimleri, ana bilgisayarın adı; md.js GENEL) ----------
// Son değer tarayıcıda da durur (gizli değildir): sayfa açılırken ilk ileti gelene dek saatler doğru dilimde yazılsın.
function genelAl(o, yerelden) {
  if (!genelUygula(o)) return;
  if (!yerelden) sakla('maestro.genel', JSON.stringify({ saat_dilimi: GENEL.saat, is_saat_dilimi: GENEL.is, ana_pc: GENEL.ana_pc }));
  $('saat').title = saatBasligi(GENEL.saat);
  for (const e of document.querySelectorAll('[data-genel="ana_pc"]')) e.textContent = GENEL.ana_pc;
  window.dispatchEvent(new CustomEvent('maestro-genel'));
}
try { genelAl(JSON.parse(sakla('maestro.genel') || 'null'), true); } catch { /* bozuk kayıt: ilk iletiyle düzelir */ }

// ---------- WebSocket ----------
let turKarakter = null;                          // süren turu yanıtlayan karakter (hitapla devir; 'sensei' ise yanıt rozetli)
let turIc = null;                                // süren tur panelin iç turu mu (kullanici.ic: beceri / rutin; yanıt da rozetli, 2026-12-13)
const bilgi = $('konsolBilgi');
let bilgiIstek = 0, profilAcik = false;
function bilgiAc(baslik) {
  $('bilgiBaslik').textContent = baslik;
  $('bilgiDurum').textContent = 'Yükleniyor… / Loading…';
  $('bilgiIcerik').replaceChildren();
  if (!bilgi.open) bilgi.showModal();
}
function bilgiDugme(metin, tikla) {
  const b = document.createElement('button');
  b.type = 'button'; b.className = 'kisayol'; b.textContent = metin;
  b.addEventListener('click', tikla);
  $('bilgiIcerik').append(b);
}
async function gecmisAc(id, baslik) {
  const istek = ++bilgiIstek;
  profilAcik = false;
  bilgiAc(baslik || 'Geçmiş / History');
  try {
    const r = await fetch('api/sohbet/gecmis' + (id ? '/' + encodeURIComponent(id) : ''), {
      method: 'POST', headers: {'X-Maestro-Posta': '1'}, cache: 'no-store', redirect: 'error'
    });
    if (!r.ok) throw new Error();
    const veri = await r.json();
    if (istek !== bilgiIstek || !bilgi.open) return;
    $('bilgiDurum').textContent = '';
    if (id) {
      bilgiDugme('← Sohbetler / Conversations', () => gecmisAc());
      for (const o of veri.iletiler) {
        const satir = document.createElement('article');
        const rol = document.createElement('strong');
        rol.textContent = o.t === 'kullanici' ? 'Siz / You' : 'Maestro';
        satir.append(rol, document.createTextNode('\n' + o.metin));
        iletiSaati(satir, o.saat);
        $('bilgiIcerik').append(satir);
      }
    } else {
      if (!veri.sohbetler.length) $('bilgiDurum').textContent = 'Kayıtlı sohbet yok / No saved conversations';
      for (const sohbet of veri.sohbetler) {
        bilgiDugme(new Date(sohbet.saat * 1000).toLocaleString() + ' · ' + sohbet.baslik,
          () => gecmisAc(sohbet.id, sohbet.baslik));
      }
    }
  } catch {
    if (istek === bilgiIstek && bilgi.open) $('bilgiDurum').textContent = 'Geçmiş alınamadı / History unavailable';
  }
}
function partiDugmesi(acik) {
  if (MASA) return;
  const b = $('partiKip');
  b.setAttribute('aria-pressed', String(!!acik));
  b.title = acik ? 'Partiyi durdur / Stop party' : 'Partiyi başlat / Start party';
}
if (!MASA) {
  bilgi.addEventListener('close', () => { bilgiIstek++; $('bilgiIcerik').replaceChildren(); });
  $('gecmisAc').addEventListener('click', () => gecmisAc());
  $('profilAc').addEventListener('click', () => {
    bilgiIstek++;
    profilAcik = true;
    bilgiAc('Profil / Profile');
    if (ws?.readyState === 1 && ERISIM.dogrulandi && !erisimDoldu()) ws.send(JSON.stringify({t: 'profil'}));
    else $('bilgiDurum').textContent = 'Oturumu yenileyin / Refresh your session';
  });
  $('partiKip').addEventListener('click', () => {
    if (ws?.readyState === 1) ws.send(JSON.stringify({t: 'parti_kip',
      islem: $('partiKip').getAttribute('aria-pressed') === 'true' ? 'kapat' : 'ac'}));
  });
}
function olay(o, gecmis) {
  if (o.genel) genelAl(o.genel);
  if (sesUcuOlay(o)) return;                      // tek ses ucu ve mikrofon kapısı (2026-12-02; konsol ve masa)
  if (MASA && masaOlay(o, gecmis)) return;        // masa kipinde masaya özel ve masada gösterilmeyen olaylar
  if (!MASA && !gecmis && devirDegisimOlayi(o)) window.dispatchEvent(new CustomEvent('maestro-devir'));   // açık Devirler panosu yenilenir (onaylar.js)
  switch (o.t) {
    case 'gecmis': akis.textContent = ''; for (const e of o.olaylar) olay(e, true); mesgul = o.mesgul; arayuz(); balonlariBitir(); break;
    case 'kullanici': { clearTimeout(SES.yanitBekleT); SES.yanit = ''; SES.soylenen = ''; CALMA.turIlk = null; acikMsj = null; turKarakter = o.karakter || null; turIc = o.ic || null; turYanit = false; const b = yankiBalonu(o, gecmis) || msj('ben', o.metin, o.kart ? 'KART' : o.masa ? 'MASA' : o.slack ? 'SLACK' : icRozet(o.ic) || o.sesli); iletiSaati(b, o.saat); ekGoster(b, o.ekler); if (EKB && !b.querySelector('.msjbelge')) EKB.belgeGoster(b, o.belgeler); girisEtiketi(b, o.giris); if (o.gorev) gorevOlay({ t: 'kullanici', gorev: o.gorev, balon: b }); } if (!gecmis) { mesgul = true;
      const eylem = o.gorev?.eylem;
      if (!o.ic && !o.kart && (!eylem || eylem === 'yorum')) {
        K.duygu = duyguBul(o.metin); K.duyguT = performance.now();
      }
      mod('dusunuyor'); arayuz(); cekirdekOlay('soz'); } break;
    case 'asistan': if (gecmis) { const d = msj('o', '', yanitRozeti(o.karakter, o.ic)); d._ham = String(o.metin || ''); mdYaz(d); iletiSaati(d, o.saat); sesEtiketi(d, o.ses); } break;   // hitapla devir: SENSEI'nin yanıtı rozetli; iç turun yanıtı BECERİ / RUTİN
    case 'gecis': msj('sis gecis', o.metin); break;   // "ses ve dinleme: konsol → Salon TV ekranı"
    case 'dusunuyor': mod('dusunuyor'); break;
    case 'kendiliginden':                      // tur dışında gelen yanıt: arka plan işi bitti, başka oturumdan mesaj geldi vb.
      acikMsj = null; turKarakter = null; turIc = null; turYanit = false; msj('sis', 'Maestro devam ediyor');
      if (!gecmis) { mesgul = true; mod('dusunuyor'); arayuz(); }
      break;
    case 'delta': {                              // yeni balonun başındaki ayraç boşluğu (sunucu blokları ayırır) yazılmaz
      const yeni = !acikMsj;
      if (yeni) { acikMsj = sonYanit = msj('o', '', yanitRozeti(turKarakter, turIc)); acikMsj._ham = ''; }
      acikMsj._ham = (acikMsj._ham || '') + (yeni ? o.metin.replace(/^\s+/, '') : o.metin);
      mdYaz(acikMsj); if (yeni) iletiSaati(acikMsj, o.saat); SES.yanit = (SES.yanit + o.metin).slice(-4000); asagi();
      if (!turYanit && o.metin.trim()) { turYanit = true; cekirdekOlay('yanit'); }   // turun ilk yanıt metni
      break;
    }
    case 'araya_ayar': arayaAyarla(o.araya); break;   // üç kademeli araya girme: listeler ve kip (tek kaynak masa.py)
    case 'arac': if (!devirPencereOlayi(o)) acikMsj = null; if (!gecmis) { pencereAc(o); if (o.ajan) cekirdekOlay('ajan', { ajan: o.tur || '' }); } break;
    case 'orkestra': window.dispatchEvent(new CustomEvent('maestro-orkestra', { detail: o })); orkestraPencereleri(o); break;   // app.js: Orkestra bölümü, uydular
    case 'arac_sonuc': if (!gecmis) pencereKapat(o); break;
    case 'ajan_metin': {
      const p = pencere.get(o.ust);
      if (p && p.cik) { if (!p.metin) { p.metin = document.createElement('div'); p.metin.className = 'm'; p.cik.append(p.metin); while (p.cik.children.length > 6) p.cik.firstChild.remove(); } p.metin.textContent = (p.metin.textContent + o.metin).slice(-220); }
      break;
    }
    case 'gorev': { const p = pencere.get(o.id); if (p && p.el) { p.ek = ` · ${o.arac} araç · ${(o.jeton / 1000).toFixed(1)}k`; } break; }
    case 'ara': acikMsj = null; break;
    case 'onay': acikMsj = null; onayKarti(o); if (!gecmis) { K.mod = 'dusunuyor'; etiket('onayınızı bekliyor'); if (!o.oto) cekirdekOlay('onay'); } break;
    case 'onay_sonuc': onayKapat(o); break;
    case 'kart_esitle': kartEsitle(o.kartlar); break;   // 2026-12-02 gece: listede olmayan kart kalkar (bayat kart kalmaz)
    case 'masa_surum': surumGoster(o); break;           // panel güncellendi: sayfa kendiliğinden yenilenmez (Y3), işaret çıkar
    case 'onay_red': case 'oto_red': onayReddi(o); break;
    case 'erisim': erisimGoster(o); if (!MASA) { $('partiKip').disabled = !o.dogrulandi; partiDugmesi(o.parti); } break;
    case 'konsol_red':
      if (!MASA && o.istek === 'profil' && bilgi.open && profilAcik) $('bilgiDurum').textContent = o.metin;
      else if (!MASA) msj('sis h', o.metin);
      break;
    case 'profil':
      if (!MASA && bilgi.open && profilAcik) {
        const ad = String(o.eposta || '').split('@')[0].split(/[._-]+/).filter(Boolean);
        $('profilHarf').textContent = ad.slice(0, 2).map(parca => parca[0].toLocaleUpperCase('tr')).join('') || 'P';
        $('bilgiDurum').textContent = 'Doğrulanmış kimlik / Verified identity: ' + o.eposta;
        $('bilgiIcerik').textContent = (o.etkin ? 'Bu cihaz etkin / Active device' : 'Bu cihaz pasif / Inactive device')
          + ' · ' + (o.dinleyebilir ? 'Dinleyebilir / Can listen' : 'Dinleme kapalı / Listening off');
      }
      break;
    case 'oto': otoGoster(o); break;
    case 'model': $('aModel').value = o.model; msj('sis', 'sohbet modeli: ' + o.model); break;
    case 'kullanim': kullanimGoster(o); break;
    case 'yedek': window.dispatchEvent(new CustomEvent('maestro-yedek', { detail: o })); break;   // API yedeği rozeti ve ayar bölümü (yedek.js)
    case 'ses': bekleyenSes = o; break;
    case 'bitti':
      if (sonYanit) {                              // yanıtta adı geçen üretilmiş/yüklenmiş görselleri göster
        sesEtiketi(sonYanit, o.ses);                 // yanıtın sesi nerede çaldı
        const yollar = [...new Set((sonYanit.textContent.match(/gelen\/[A-Za-z0-9._-]+\.(?:png|jpe?g|webp|gif)/gi) || []))];
        if (yollar.length && !sonYanit.querySelector('.msjek')) ekGoster(sonYanit, yollar);
        sonYanit = null; asagi();
      }
      clearTimeout(SES.yanitBekleT); mesgul = false; acikMsj = null; turKarakter = null; turIc = null; DUR.bitti(); arayuz();
      cekirdekOlay(o.hata ? 'hata' : 'tamam');
      balonlariBitir();                            // turun yanıt balonları kapandı (akilli.js: maestro-balon)
      if (o.kendiliginden && document.hidden) document.title = '● Maestro: yeni yanıt';
      if (o.arkaplan) msj('sis', o.arkaplan + ' arka plan işi sürüyor; sonuç gelince burada görünecek');
      $('sayac').textContent = `ilk ${o.ilk ?? '–'} sn · toplam ${o.sure} sn` + (o.tts_karakter ? ` · ${o.tts_karakter} krk ses` : '');
      if (!calan && !sesKuyruk.length) bosaDon();
      break;
    case 'uyan_sonuc': yuSonuc(o); break;
    case 'pencere_ac': case 'pencere_kapat': case 'pencereler': case 'tv_nobet_durum':   // gösterim pencereleri ve nöbet rozeti (pencere.js)
      window.dispatchEvent(new CustomEvent('maestro-pencere', { detail: o })); break;
    case 'posta_ac': case 'posta_durum': case 'posta_kapat': case 'posta_liste': window.dispatchEvent(new CustomEvent('maestro-posta', { detail: o })); break;   // posta onayı (posta.js)
    case 'ekart': case 'ekart_liste': if (o.t === 'ekart' && !o.g) acikMsj = null; if (!MASA) window.dispatchEvent(new CustomEvent('maestro-ekart', { detail: { ...o, gecmis: !!gecmis } })); break;   // eylem kartları (ekart.js; 2026-12-14): oluşturma yanıt balonunu böler, güncelleme bölmez
    case 'ag_liste': case 'ag_olay': window.dispatchEvent(new CustomEvent('maestro-ag', { detail: o })); break;   // cihaz ajanları (ag.js)
    case 'gorev_liste': case 'gorev_durum': gorevOlay(o); break;   // Görevler paneli (gorevler.js)
    case 'bekleyenler': gorevOlay(o); break;   // Bekleyenler şeridi ve kartı (bekleyenler.js; 4. aşama), Görevler rozeti
    case 'gorev_satir': { const d = msj('sis', 'Görev ' + o.id + (o.baslik ? ' · ' + o.baslik : '')); if (typeof o.id === 'string' && /^G-[1-9][0-9]{0,8}$/.test(o.id)) d.dataset.gorev = o.id; gorevOlay({ ...o, dugum: d, gecmis: !!gecmis }); break; }   // düz yedek satır; gorevler.js çipe çevirir
    case 'ara_soz': msj('sis', o.metin); SES.yanit += ' ' + o.metin; asagi(); break;   // uzun işte "devam ediyorum" cümlesi
    case 'parti': if (!gecmis) { partiDugmesi(o.acik || o.hedef === 'tv'); partiOlay(o); } break;   // parti modu (2026-12-07): müzik + ekolayzer (parti.js, ilk olayda yüklenir)
    case 'dur': DUR.yanit(o); if (o.durum === 'bos') arayuz(); break;   // Durdur'un yanıtı (2026-12-14): bos → düğme çözülür
    case 'sirada': DUR.sirada(o.cid, (BEKLEYEN.get(o.cid) || {}).balon); break;   // söz sırada: balonda iptal çarpısı
    case 'sira_iptal': DUR.iptalOlay(o); break;      // iptal (bütün sekmeler) ya da geç (söz başlamış)
    case 'soz_var': { const y = BEKLEYEN.get(o.cid); if (y) { BEKLEYEN.delete(o.cid); DUR.birak(o.cid); y.balon.remove(); } kapiNot('Sözünüz ulaşmış'); if (!mesgul && !calan && !sesKuyruk.length) bosaDon(); break; }   // aynı cid ikinci kez geldi: ilki sohbette ya da sırada
    case 'hata': if (!gecmis && BASKONUS.giden.has(o.cid)) basKonusGeri(o.cid); else if (!gecmis && o.cid) { yerelGeriAl(o.cid); if (!mesgul && !calan && !sesKuyruk.length) bosaDon(); arayuz(); } msj('sis h', o.metin); if (!gecmis) { cekirdekOlay('hata', { metin: o.metin }); DUR.bitti(); } break;   // hata yolunda `bitti` gelmeyebilir: Durdur kilidi çözülür
    case 'sistem': durumYaz(o.metin); break;
    case 'sistem_mesaj': if (o.devir && !MASA) { akis.append(devirKarti(o.devir)); asagi(); } else satirBaglari(msj('sis', o.metin), o); break;   // Ortak 0.5.20: devir kartı (etiket.js); Engine satırında bağlantılar
    case 'sifirlandi': akis.textContent = ''; ajanlar.textContent = ''; pencere.clear(); onaylar.clear(); K.onay = 0; DUR.bitti(); msj('sis', 'sohbet sıfırlandı'); break;
  }
}
// Bağlanınca gelen ilk orkestra hâlinde süren alt ajanların pencereleri yeniden açılır (sayfa yenilendi; geçmişteki 'arac'
// olayları pencere açmaz). Geçen süre sunucudan: pencerenin sayacı ajanın gerçek başlangıcından sayar.
let orkestraIlk = true, turYanit = false;
function orkestraPencereleri(o) {
  if (!orkestraIlk || MASA) return;
  orkestraIlk = false;
  for (const s of (o && Array.isArray(o.suren) ? o.suren : [])) {
    if (!s || typeof s.id !== 'string' || pencere.has(s.id)) continue;
    pencereAc({ id: s.id, ajan: true, tur: s.tur || '', ozet: s.ozet || '' });
    const p = pencere.get(s.id);
    if (p && p.el) p.t0 = performance.now() - Math.max(0, +s.gecen || 0) * 1000;
  }
}
function baglan() {
  const s = ws = new WebSocket((location.protocol === 'https:' ? 'wss://' : 'ws://') + location.host + '/ws');
  let acildi = false;
  s.binaryType = 'arraybuffer';
  s.onopen = () => { acildi = true; yenidenMs = 1000; orkestraIlk = true; window.maestroAcilisBitir?.(); durumYaz('hazır'); arayuz(); s.send(JSON.stringify({ t: 'gorunur', v: !document.hidden })); if (MASA) masaMerhaba(s); ucMerhaba(); };
  s.onmessage = (e) => {
    if (typeof e.data !== 'string') { if (bekleyenSes) { const b = bekleyenSes; bekleyenSes = null; sesEkle(e.data, b); } return; }
    try { olay(JSON.parse(e.data)); } catch (err) { console.error(err); }
  };
  s.onclose = () => {
    // Access oturumu bittiyse el sıkışma Cloudflare'de kalır (yönlendirme): bekleyen karar hemen bırakılır (kart yeniden
    // yanıtlanabilir); art arda açılamayan bağlantı + süresi geçmiş belirteç → yeniden giriş için sayfa yenilenmeli
    if (MASA && masaKapandiMi()) { durumYaz('kapandı'); return; }   // masa kapatıldı: yeniden bağlanılmaz
    if (!acildi && ERISIM.tekrar) tekrarBirak();
    else if (!acildi && ++ERISIM.hata >= 3 && erisimDoldu()) erisimUyari(OTURUM_DOLDU, true);
    if (!MASA) { $('profilHarf').textContent = 'P'; $('partiKip').disabled = true; if (bilgi.open) bilgi.close(); }
    for (const c of [...BASKONUS.giden.keys()]) basKonusGeri(c);
    durumYaz('bağlantı koptu'); arayuz(); setTimeout(baglan, yenidenMs); yenidenMs = Math.min(15000, yenidenMs * 2);
  };
}
function arayuz() {
  const acik = ws?.readyState === 1;
  K.bagli = acik;
  if (!acik || !mesgul) K.yaziliYanit = false;
  $('gonder').disabled = !acik || $('giris').dataset.bos === '1';
  DUR.durum(acik && !MASA, mesgul, turIc);          // Durdur: yalnız görünür tur sürerken (iç tur ve masa penceresi hariç)
  durumYaz(!acik ? 'bağlantı yok' : mesgul ? 'çalışıyor' : sesAcik() ? 'konuşma modu' : 'hazır');
}
// ---------- ekler: fotoğraf çekme, dosya yükleme, yapıştırma ----------
const EKLER = [];                                   // { dosya, ad, url (önizleme), yol (yüklendikten sonra) }
let EKB = null;                                     // Kütüphane'den eklenen belgeler (ek-kutuphane.js; masa kipinde yok)
function eklerCiz() {
  const kutu = $('ekler'); kutu.textContent = '';
  EKLER.forEach((e, i) => {
    const c = document.createElement('span'); c.className = 'ekcip';
    if (e.url) { const g = document.createElement('img'); g.src = e.url; g.alt = ''; c.append(g); }
    const ad = document.createElement('b'); ad.textContent = e.ad; c.append(ad);
    const sil = document.createElement('button'); sil.type = 'button'; sil.textContent = '✕'; sil.setAttribute('aria-label', e.ad + ' ekini kaldır');
    sil.addEventListener('click', () => { EKLER.splice(i, 1); eklerCiz(); });
    c.append(sil); kutu.append(c);
  });
  kutu.hidden = !EKLER.length;
  girisDurum();
}
// Metin ya da ek yokken gönder görünür, ancak etkin değildir.
function girisDurum() {
  const bos = !yazi.value.trim() && !EKLER.length && !EKB?.sayi();
  $('giris').dataset.bos = bos ? '1' : '0';
  $('gonder').disabled = bos || ws?.readyState !== 1;
}
// "+" menüsü: Dosya ekle (#ekBtn) ve Fotoğraf çek (#kameraBtn). Öğenin kendi tıklaması dosya seçiciyi açar, sonra menü kapanır;
// Escape ve dışarı tıklama kapatır, oklar öğeler arasında dolaşır.
const ekMenu = $('ekMenu'), ekMenuBtn = $('ekMenuBtn');
function ekMenuAc(ac, odak) {
  ekMenu.hidden = !ac; ekMenuBtn.setAttribute('aria-expanded', ac ? 'true' : 'false');
  if (ac) ekMenu.querySelector('button').focus(); else if (odak) ekMenuBtn.focus();
}
ekMenuBtn.addEventListener('click', () => ekMenuAc(ekMenu.hidden));
ekMenu.addEventListener('click', (e) => { if (e.target.closest('button')) ekMenuAc(false); });
ekMenu.addEventListener('keydown', (e) => {
  const l = [...ekMenu.querySelectorAll('button')], i = l.indexOf(document.activeElement);
  if (e.key === 'Escape') { e.preventDefault(); ekMenuAc(false, true); }
  else if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); l[(i + (e.key === 'ArrowDown' ? 1 : l.length - 1)) % l.length].focus(); }
  else if (e.key === 'Tab') ekMenuAc(false);
});
document.addEventListener('pointerdown', (e) => { if (!ekMenu.hidden && !e.target.closest('.ek-menu-kap')) ekMenuAc(false); });
async function kucult(dosya) {                       // büyük fotoğrafları yüklemeden önce küçült: hız ve kota
  if (!/^image\/(jpeg|png|webp)$/.test(dosya.type) || dosya.size < 400000) return dosya;
  try {
    const bit = await createImageBitmap(dosya), olcek = Math.min(1, 1600 / Math.max(bit.width, bit.height));
    const tuval = document.createElement('canvas'); tuval.width = Math.round(bit.width * olcek); tuval.height = Math.round(bit.height * olcek);
    tuval.getContext('2d').drawImage(bit, 0, 0, tuval.width, tuval.height);
    const blob = await new Promise((r) => tuval.toBlob(r, 'image/jpeg', 0.86));
    return blob ? new File([blob], dosya.name.replace(/\.\w+$/, '') + '.jpg', { type: 'image/jpeg' }) : dosya;
  } catch { return dosya; }
}
function ekEkle(dosyalar) {
  for (const d of dosyalar) {
    if (EKLER.length >= 8) { msj('sis h', 'en çok 8 dosya eklenebilir'); break; }
    const ad = d.name || ('foto-' + Date.now() + '.jpg');
    EKLER.push({ dosya: d, ad, url: d.type.startsWith('image/') ? URL.createObjectURL(d) : null, yol: null });
  }
  eklerCiz();
}
async function ekleriYukle() {
  for (const e of EKLER) {
    if (e.yol) continue;
    const d = await kucult(e.dosya);
    const r = await fetch('api/yukle', { method: 'POST', headers: { 'X-Dosya-Adi': encodeURIComponent(d.name || e.ad), 'Content-Type': 'application/octet-stream' }, body: d });
    const j = await r.json().catch(() => ({}));
    if (!r.ok || !j.yol) throw new Error(j.hata || ('yükleme başarısız (HTTP ' + r.status + ')'));
    e.yol = j.yol;
    if (EKB && e.dosya && e.dosya.artefakt) EKB.kayitYaz(e.yol, e.dosya.artefakt);   // "dosyayı da gönder": dosya Kütüphane'den geldi
  }
  return EKLER.map((e) => e.yol);
}
for (const id of ['dosyaSec', 'kameraSec']) $(id).addEventListener('change', (e) => { ekEkle(e.target.files); e.target.value = ''; });
$('ekBtn').addEventListener('click', () => $('dosyaSec').click());
$('kameraBtn').addEventListener('click', () => $('kameraSec').click());
if ($('ekKutBtn')) $('ekKutBtn').addEventListener('click', () => { if (EKB) EKB.ac(); });   // "Kütüphaneden ekle" (ek-kutuphane.js)
yazi.addEventListener('paste', (e) => { const d = [...(e.clipboardData?.files || [])]; if (d.length) { e.preventDefault(); ekEkle(d); } });
addEventListener('dragover', (e) => e.preventDefault());
addEventListener('drop', (e) => { e.preventDefault(); if (e.dataTransfer?.files?.length) ekEkle(e.dataTransfer.files); });

function gonder(metin, sesli, ekler = [], kapi = '', etiketler = null, belgeler = null, ek = null) {   // ek: {cid, coz} (iyimser balon; "@" sunucuda çözülsün)
  metin = metin.trim();
  if (sesli || !belgeler || !belgeler.length) belgeler = null;      // Kütüphane'den eklenen belgeler yalnız yazılı iletide gider
  if ((!metin && !ekler.length && !belgeler) || !ws || ws.readyState !== 1) return false;
  sesKesildiyse('yeni_soz');                     // Maestro konuşurken yeni söz: kesinti (duyulmayan kısım nota girer)
  if (sesli || $('sesliYanit').checked) sesBaglami();
  // mik: söz mikrofondan mı (yazılı söz mikrofon kapısına girmez); soz_once_ms: sözün başından/sonundan bu yana ms (2026-12-02)
  // kapi: sayfanın kapı kararı (kes | cevap | sahip; söz zaten ayıklandı, panel yeniden sınıflamaz)
  ws.send(JSON.stringify({ t: 'kullanici', metin, ekler, sesli: sesli || $('sesliYanit').checked, mik: !!sesli,
    soz_once_ms: sesli ? sozOnce(true) : undefined, bas_konus: ek && ek.basKonus ? true : undefined, kapi: kapi || undefined, tts_model: $('aTts').value || undefined,
    etiketler: !sesli && etiketler && etiketler.length ? etiketler : undefined,   // "@" ile etiketlenen ajan anahtarları (etiket.js; panel ipucu satırını kurar)
    belgeler: belgeler || undefined,               // Kütüphane'den eklenen artefakt kimlikleri (ek-kutuphane.js; tutamaç ve bağlam satırını panel kurar)
    cid: (!sesli || ek?.basKonus) && ek && ek.cid ? ek.cid : undefined, etiket_coz: !sesli && ek && ek.coz ? true : undefined,
    gorev: !sesli ? gorevOdagi() : undefined }));   // Görevler paneli: seçili görevin kimliği (panel kısa kayıt satırını ekler)
  if (ek && ek.cid && !mesgul && !sesAcik()) { K.mod = 'dusunuyor'; etiket('düşünüyor'); durumYaz('gönderildi'); }   // yankıyı beklemeden: "Maestro düşünüyor"
  if (sesli) {                                    // güvenlik: söz gitti ama ne tur başladı ne ret geldi → dinlemeye dön (takılma olmasın)
    clearTimeout(SES.yanitBekleT);
    SES.yanitBekleT = setTimeout(() => { if (SES.durum === 'dusunuyor' && !mesgul) { kapiNot('Yanıt gelmedi; dinliyorum.'); geriDon(); } }, YANIT_BEKLE_MS);
  }
  return true;
}
const YANIT_BEKLE_MS = 9000;
function sozOnce(sifirla) {                       // [başından, sonundan] bu yana ms: panelin saatine göreli (saat farkı yok)
  const n = performance.now(), bas = SES.birikimBas || SES.sozBas || n, bit = SES.sozBit && SES.sozBit >= bas ? SES.sozBit : n;
  if (sifirla) SES.birikimBas = 0;
  return [Math.max(0, Math.round(n - bas)), Math.max(0, Math.round(n - bit))];
}
async function eklerleGonder(metin, sesli, kapi = '', etiketler = null, belgeler = null, ek = null) {   // bekleyen ekleri yükleyip mesajla birlikte gönderir
  let yollar = [];
  if (EKLER.length) {
    durumYaz('yükleniyor');
    try { yollar = await ekleriYukle(); } catch (err) { msj('sis h', 'dosya yüklenemedi: ' + err.message); arayuz(); return false; }
  }
  const tamam = gonder(metin, sesli, yollar, kapi, etiketler, belgeler, ek);
  if (tamam) { EKLER.forEach((e) => e.url && URL.revokeObjectURL(e.url)); EKLER.length = 0; eklerCiz(); }
  arayuz();
  return tamam;
}

// Yazarken ses kipi (2026-12-06): "sesli konuş" → yanıtlar seslendirilir (etkin uçta: SENSEI/TV/konsol); "yazılı konuş", "tamam sus"
// → yalnız yazı. Tam eşleşme, Claude'a gitmez. Düz "sus"/"sessiz ol" yalnız sesli yanıt AÇIKKEN kip komutudur (kapalıyken söz sunucuya gider:
// alarm susturma gibi yerel komutlar çalışsın).
export function sesKipKomutu(metin, sesliAcik) {
  const d = String(metin || '').toLocaleLowerCase('tr').replace(/ç/g, 'c').replace(/ğ/g, 'g').replace(/ı/g, 'i').replace(/ö/g, 'o')
    .replace(/ş/g, 's').replace(/ü/g, 'u').replace(/[^a-z0-9 ]+/g, ' ').replace(/\s+/g, ' ').trim();
  const t = d.split(' ').filter((w) => !['maestro', 'sensei', 'tamam', 'lutfen', 'artik', 'simdi', 'hadi', 'peki'].includes(w)).join(' ');
  if (/^(benimle |bundan sonra |bana )?(sesli|sesle) (konus|konusalim|konusur musun|konusabilir misin|cevap ver|yanit ver|yanitla|cevapla|devam et|mod|kip|yanit ac|yaniti ac)$/.test(t)) return 'ac';
  if (/^(benimle |bundan sonra |bana )?(yazili|yazi ile|yaziyla|yazarak) (konus|konusalim|konusur musun|cevap ver|yanit ver|yanitla|cevapla|devam et|mod|kip)$/.test(t)
    || /^(sadece|yalnizca|yalniz) (yazi|yazili)( konus| cevap ver| yanit ver| devam et)?$/.test(t)
    || /^(sesi kapat|sesli yaniti kapat|sesli yanit kapat|sesli kipi kapat|sesli modu kapat)$/.test(t)) return 'kapat';
  if (sesliAcik && /^(sus|sessiz ol|sessiz kal|konusma|sesi kes)$/.test(t)) return 'kapat';
  return null;
}
function sesKipUygula(k) {
  const kutu = $('sesliYanit');
  kutu.checked = k === 'ac'; sakla('maestro.sesli', kutu.checked ? '1' : '0');
  if (k !== 'ac') { try { sesKesildiyse('sus'); } catch (e) { /* ses yoksa yazı kipi yine geçer */ } }
  msj('sis', k === 'ac' ? 'Sesli yanıt açık: yazdıklarına sesle de cevap vereceğim (etkin dinleme ucunda).' : 'Yazılı kip: bundan sonra yalnız yazıyla cevap veririm. Sesli için "sesli konuş" yaz.');
}
$('giris').addEventListener('submit', async (e) => {
  e.preventDefault(); const m = yazi.value;
  const k = sesKipKomutu(m, $('sesliYanit').checked);
  if (k) { msj('ben', m.trim()); sesKipUygula(k); yazi.value = ''; yazi.style.height = ''; girisDurum(); return; }
  if (etkGidiyor) return;
  // Kütüphane'den eklenen belgeler (ek-kutuphane.js): yalnız kimlik listesi gider (senkron; ağ isteği yok).
  const eb = EKB ? EKB.gonderim(m) : { belgeler: [], dosyalar: [] };
  if (!m.trim() && !EKLER.length && !eb.belgeler.length) return;
  if (!ws || ws.readyState !== 1) { arayuz(); return; }       // bağlantı yok: metin kutuda kalır
  // Kural: balon Enter'da ANINDA (senkron) çizilir ve kutu boşalır; aşağıdaki hiçbir bekleyiş (ek yükleme, belge dosyası, doğrudan görev) balonu
  // geciktirmez. Düz iletide (etiket, belge, ek yok) bu işleyicide hiç `await` edilen ağ isteği yoktur: tek iş WebSocket'e yazmaktır.
  const donen = [...BASKONUS.donen].find(([, metin]) => metin === m.trim())?.[0];   // yankısı gelmeyen söz: aynı cid, panel iki kez işlemez
  const y = yerelBalon(m.trim(), eb.belgeler, EKLER.length > 0, donen);
  BASKONUS.donen.clear();                           // sonradan yazılan aynı söz ("evet") yeni bir iletidir: eski kimlikle gitmez
  yazi.value = ''; yazi.style.height = ''; girisDurum();
  if (TELEFON) yazi.blur();                         // klavye kapanır: yanıt ekranın tamamında okunur
  const bitti = () => { if (EKB) { EKB.bos(); EKB.diyez.sifirla(); } girisDurum(); if (ETK) ETK.bos(); };
  if (eb.dosyalar.length) {                           // "dosyayı da gönder" açık çipler: dosya biletle alınıp ek kuyruğuna konur
    etkGidiyor = true; durumYaz('belge alınıyor');
    try { ekEkle(await EKB.dosyalariAl(eb.dosyalar)); } catch (err) { yerelGeriAl(y.cid); msj('sis h', 'Belgenin dosyası alınamadı: ' + err.message + ' · İleti gönderilmedi; "dosyayı da gönder" seçimini kaldırıp yeniden deneyin.'); return; } finally { etkGidiyor = false; arayuz(); }
  }
  // "@Ajan …" (etiket.js): tek ajan etiketiyle başlayan ileti doğrudan o ajana görev olur (Maestro'ya gitmez); öbür etiketler ipucu olarak gider.
  // Etiketler BELLEKTEKİ ajan listesinden çözülür (ağ beklenmez); liste boşsa ileti yine hemen gider ve "@Ad" panelde çözülür (etiket_coz).
  let etiketler = null, coz = false;
  if (ETK && m.includes('@')) {
    etkGidiyor = true;
    let eg = null;
    try { eg = await ETK.gonder(m, EKLER.length > 0, eb.belgeler, y.balon); } catch (err) { eg = { islendi: false, etiketler: [] }; } finally { etkGidiyor = false; }
    if (eg.islendi) { if (eg.hata) yerelGeriAl(y.cid); else { yerelTamam(y.cid); bitti(); } return; }
    etiketler = eg.etiketler; coz = !!eg.coz;
  }
  if (await eklerleGonder(m, false, '', etiketler, eb.belgeler, { cid: y.cid, coz })) bitti(); else yerelGeriAl(y.cid);
});
let etkGidiyor = false;
if (!MASA && $('ekBelgeler')) EKB = ekKutuphaneKur({ yazi, kutu: $('ekBelgeler'), degisti: girisDurum, msj });
const ETK = MASA ? null : etiketKur({ yazi, form: $('giris'), ekle: (d) => { akis.append(d); asagi(); }, msj, mdCiz, ajanlariBildir, ayar: () => sakla('maestro.etiket'),
  belge: EKB ? EKB.diyez : null, belgeGoster: EKB ? EKB.belgeGoster : null,
  ekleriYukle, ekGoster, ekKayit: (yol, id) => { if (EKB) EKB.kayitYaz(yol, id); }, eklerTemizle: () => { EKLER.forEach((e) => e.url && URL.revokeObjectURL(e.url)); EKLER.length = 0; eklerCiz(); } });   // ekli doğrudan "@" görevi
if ($('aEtiket')) { $('aEtiket').value = sakla('maestro.etiket') === 'ipucu' ? 'ipucu' : 'dogrudan'; $('aEtiket').addEventListener('change', (e) => sakla('maestro.etiket', e.target.value === 'ipucu' ? 'ipucu' : 'dogrudan')); }
yazi.addEventListener('keydown', (e) => { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing && (!TELEFON || e.ctrlKey || e.metaKey)) { e.preventDefault(); $('giris').requestSubmit(); } });
// ACIK-PENCERE-BAS: Escape'i başkası kullanıyorsa sıraya dokunulmaz: modal pencere (ayarlar, onaylar, Kütüphane, ajanlar: <dialog open>),
// gösterim pencereleri (pencere.js Escape'le kapatır), posta önizlemesi (posta.js), telefonda sistem çekmecesi (duzen.js Escape'le kapatır).
// Okunamazsa açık sayılır (emin değilsek sıraya dokunmayız).
function acikPencere(belge = document, pen = window) {
  try {
    return !!belge.querySelector('dialog[open]') || !!(pen.maestroPencere && pen.maestroPencere.liste().length)
      || !!(pen.maestroPosta && pen.maestroPosta.liste().length) || !!(pen.maestroDuzen && pen.maestroDuzen.durum().cekmece)
      || !!(pen.maestroGorevler && pen.maestroGorevler.acik());   // açık görev ayrıntısı / görev çekmecesi (gorevler.js Escape'le kapatır)
  } catch { return true; }
}
// ACIK-PENCERE-SON
yazi.addEventListener('keydown', (e) => {           // Escape (2026-12-14): boş kutuda en son sıradaki sözü geri al; turu DURDURMAZ (DUR.tus)
  const r = DUR.tus(e, { kutu: yazi.value, menuAcik: !ekMenu.hidden, pencereAcik: acikPencere() });
  if (r === 'menu') { e.preventDefault(); ekMenuAc(false, true); } else if (r) e.preventDefault();
});
yazi.addEventListener('input', () => { if (!yazi.value.trim()) BASKONUS.donen.clear(); yazi.style.height = ''; yazi.style.height = Math.min(146, yazi.scrollHeight) + 'px'; girisDurum(); });
girisDurum();
$('sifirla').addEventListener('click', () => { sesiKes(); ws && ws.readyState === 1 && ws.send(JSON.stringify({ t: 'sifirla' })); ayar.close(); });
$('sesliYanit').checked = sakla('maestro.sesli') === '1';
$('sesliYanit').addEventListener('change', (e) => sakla('maestro.sesli', e.target.checked ? '1' : '0'));

// ---------- ayarlar penceresi ----------
const ayar = $('ayarlar');
async function ayarYukle() {
  try {
    const j = await (await fetch('api/ayar', { cache: 'no-store' })).json();
    if (j.genel) genelAl(j.genel);
    $('aSes').textContent = j.ses_hata || j.ses;
    $('aSes').classList.toggle('h', !!j.ses_hata);
    const ms = $('aModel');
    if (!ms.options.length) for (const m of j.modeller) { const o = document.createElement('option'); o.value = m.id; o.textContent = m.ad; ms.append(o); }
    ms.value = j.model;
    kullanimGoster(j.kullanim);
    const tam = j.izin === 'bypassPermissions';
    $('aIzin').textContent = tam ? 'tam yetki' : 'onaylı';
    $('aIzinAlt').textContent = tam ? 'Komutlar sorulmadan çalışır' : 'Müdahale gerektiren her komut sohbette onayınıza sunulur';
    const sec = $('aTts');
    if (!sec.options.length) {
      for (const m of j.tts_modeller) { const o = document.createElement('option'); o.value = m.id; o.textContent = m.ad; sec.append(o); }
      sec.value = sakla('maestro.tts') || j.tts_model;
      if (!sec.value) sec.value = j.tts_model;
    }
    if (j.kota && j.kota.sinir) {
      const kalan = j.kota.sinir - j.kota.kullanilan, y = Math.round((100 * j.kota.kullanilan) / j.kota.sinir);
      $('aKota').textContent = `${kalan.toLocaleString('tr-TR')} karakter kaldı (${j.kota.plan})`;
      $('aKotaC').style.width = y + '%';
      $('aKotaC').className = y >= 90 ? 'kotu' : y >= 75 ? 'uyari' : '';
      $('aYenileme').textContent = j.kota.yenileme ? new Date(j.kota.yenileme * 1000).toLocaleDateString('tr-TR') + ' tarihinde yenilenir' : '';
    } else $('aKota').textContent = 'okunamadı';
    $('aOturum').textContent = (j.oturum_karakter || 0).toLocaleString('tr-TR') + ' karakter';
  } catch { $('aKota').textContent = 'okunamadı'; }
}
// Ayarlar sayfasını ayarlar.js açar, kapatır ve gezdirir (bölümler, arama, #ayarlar/<bölüm>); açılınca veriler burada tazelenir.
// ayarlar.js yüklenemediyse (eski önbellek) pencere eski yoldan açılır: bütün bölümler alt alta görünür.
window.addEventListener('maestro-ayarlar', (e) => { const acik = !!(e.detail && e.detail.acik); if (acik && !ayarAcik) { ayarYukle(); mikListele(); } ayarAcik = acik; });
if (!window.maestroAyarlar) {
  $('ayarAc').addEventListener('click', () => { ayar.showModal(); ayarAcik = true; ayarYukle(); mikListele(); });
  $('ayarKapat').addEventListener('click', () => ayar.close());
}
ayar.addEventListener('close', () => { ayarAcik = false; });
setTimeout(() => { if (ayar.open && !ayarAcik) { ayarAcik = true; mikListele(); } }, 0);   // adresle (#ayarlar/…) bu dosyadan önce açılmış olabilir
ayar.addEventListener('click', (e) => { if (e.target === ayar) ayar.close(); });   // dışına tıklayınca kapat
$('aTts').addEventListener('change', (e) => sakla('maestro.tts', e.target.value));
window.addEventListener('maestro-ayar-degisti', () => { if (!MASA) ayarYukle(); });   // Kurulum bölümünde kaydedilen ayar (kurulum.js)
if (!MASA) ayarYukle();   // seçili modeli sayfa açılır açılmaz yükle (masada /api/ayar tünelden açılmaz; ayar masadan değişmez)
if (!MASA && !window.maestroAyarlar && location.hash === '#ayarlar') ayar.showModal();

// ---------- konuşma modu: yerel ses algılama (Silero VAD) + gerçek zamanlı tanıma (ElevenLabs Scribe) ----------
// Akış: mikrofon hep yerelde dinlenir (ücretsiz). Konuşma algılanınca tanıma servisi açılır ve son yarım saniye de gönderilir.
// "Maestro" diye seslenince uyanır; yanıttan sonra TAKIP_MS boyunca seslenmeden devam edilebilir, sonra uykuya döner.
const TAKIP_MS = 10000, AKIS_KUYRUK_MS = 1300;
const ETIKET = { dinliyor: 'dinliyorum', duyuyor: 'sizi duyuyorum', anliyor: 'anlıyorum', dusunuyor: 'düşünüyor', konusuyor: 'konuşuyor' };
const b64 = (i16) => { const u = new Uint8Array(i16.buffer); let x = ''; for (let i = 0; i < u.length; i += 8192) x += String.fromCharCode.apply(null, u.subarray(i, i + 8192)); return btoa(x); };
const sade = (x) => x.toLocaleLowerCase('tr').replace(/[^a-zçğıöşü0-9\s]/g, ' ').split(/\s+/).filter(Boolean);
const UYAN = /^[\s"'“”.,!?-]*(?:(?:hey|ey|hay|merhaba|selam)[\s,]+)?(?:ma[ey]?[ae]?st+[rı]*o+|mayestro|maistro|mastro)[\s.,!?:;'’-]*/i;

function sesDurum(d) {
  SES.durum = d; document.body.dataset.ses = d;
  if (MASA) masaIsaret();
  if (SES.gunluk) console.log('[ses] durum', d);
  K.mod = d === 'anliyor' ? 'dusunuyor' : d === 'kapali' || d === 'pasif' ? 'bos' : d;
  if (d === 'uyku') etiket(SES.uyandirma ? '“Maestro” ile uyanır' : 'dinliyorum');
  else if (d === 'pasif') etiket(ucYazi(), undefined, true);          // etkin uç başka yerde (2026-12-02 gece)
  else if (ETIKET[d]) etiket(ETIKET[d]);
  $('mik').setAttribute('aria-pressed', d === 'kapali' || d === 'pasif' ? 'false' : 'true');
  arayuz();
}
function canliYaz(t) { canli.textContent = t; canli.hidden = !t; if (MASA && t) masaDuyulan(t); }
function pencereGoster(ms) {                    // takip penceresinin kalan süresi: çekirdeğin altında kısalan çizgi
  const e = $('pencere');
  e.style.transition = 'none'; e.style.transform = 'scaleX(1)'; e.hidden = !ms;
  if (ms) { void e.offsetWidth; e.style.transition = `transform ${ms}ms linear`; e.style.transform = 'scaleX(0)'; }
}
function isaret(tur) {                          // kısa ses işaretleri; Maestro konuşurken çalmaz
  if (!SES.isaret || calan) return;
  const c = sesBaglami(), t = c.currentTime;
  const notalar = { uyan: [[660, 0, 0.07], [880, 0.08, 0.1]], gonder: [[540, 0, 0.07]], uyku: [[500, 0, 0.07], [380, 0.08, 0.11]], hata: [[220, 0, 0.18]] }[tur] || [];
  for (const [f, bas, sure] of notalar) {
    const o = c.createOscillator(), g = c.createGain();
    o.type = 'sine'; o.frequency.value = f;
    g.gain.setValueAtTime(0.0001, t + bas); g.gain.linearRampToValueAtTime(0.07, t + bas + 0.012); g.gain.exponentialRampToValueAtTime(0.0001, t + bas + sure);
    o.connect(g).connect(c.destination); o.start(t + bas); o.stop(t + bas + sure + 0.03);
  }
}
// Maestro konuşurken sözünü YALNIZ bu ifadeler keser; başka hiçbir ses (kendi yankısı, ortam konuşması) kesmez.
const DUR_SOZ = ['maestro', 'mayestro', 'maistro', 'dur', 'hayır', 'tamam', 'yeter', 'sus', 'kes', 'bekle', 'stop'];
const DUR_OBEK = ['bir dakika', 'bir saniye', 'yeter artık', 'tamam yeter', 'dur bir'];
function adSozcugu(w) { return w.startsWith('maestro') || w === 'mayestro' || w === 'maistro'; }
function yanitMetni() { return SES.yanit + ' ' + SES.soylenen; }   // yazılan + sese giden metin (2026-12-01: "yüzde yirmi" ≠ "%20")
function durIfadesi(t) {
  const k = sade(t);
  if (!k.length) return false;
  const yanit = new Set(sade(yanitMetni()));       // aynı sözcük Maestro'nun o anki yanıtında geçiyorsa yankı olabilir: sayma
  // Adıyla seslenmek keser; ama Maestro'nun kendi yanıtında adı geçiyorsa ve duyulan söz o yanıtın tekrarıysa (hoparlörden
  // mikrofona kaçan ses) kesmez (2026-12-01: yankı denetimi olmadan "Maestro" geçen her söz kesiyordu).
  if (k.some(adSozcugu)) return ![...yanit].some(adSozcugu) || !yanki(t);
  if (k.length > 4) return false;                    // uzun cümle araya girme değildir (büyük olasılıkla yankı ya da ortam sesi)
  const m = k.join(' ');
  const bulunan = DUR_SOZ.filter((w) => k.includes(w)).concat(DUR_OBEK.filter((o) => m.includes(o)));
  if (!bulunan.length) return false;
  return bulunan.some((w) => !w.split(' ').every((x) => yanit.has(x)));
}
function yalnizDur(t) {                              // söz yalnız durdurma/seslenme sözcüklerinden mi oluşuyor?
  const k = sade(t);
  return k.length > 0 && k.length <= 5 && k.every((w) => DUR_SOZ.includes(w) || w.startsWith('maestro') || ['bir', 'dakika', 'saniye', 'artık', 'lütfen', 'ya'].includes(w));
}
function yanki(t) {                             // tanınan söz Maestro'nun o an söylediği metin mi? (hoparlörden mikrofona kaçan ses)
  const a = sade(t), b = new Set(sade(yanitMetni()));
  if (!a.length || !b.size) return false;
  let n = 0; for (const k of a) if (b.has(k)) n++;
  return n / a.length >= 0.6;
}

async function tokenAl() {
  const j = await (await fetch('api/stt-token', { method: 'POST' })).json();
  if (!j.token) throw new Error(j.hata || 'anahtar alınamadı');
  SES.token = j.token; SES.tokenZaman = Date.now();
}
async function sttToken() {                     // belirteç tek kullanımlık: sıradakini şimdiden hazırla
  if (!SES.token || Date.now() - SES.tokenZaman > 12 * 60000) await tokenAl();
  const token = SES.token; SES.token = null;
  tokenAl().catch(() => {});
  return token;
}
async function sttAc() {
  if (SES.stt) return;
  const bag = SES.stt = { ws: null, acik: false, kuyruk: [] };     // bağlantı kurulurken gelen ses burada bekler
  try {
    const token = await sttToken();
    if (SES.stt !== bag) return;
    const q = new URLSearchParams({ model_id: 'scribe_v3_live', token, audio_format: 'pcm_16000', language_code: 'tr', commit_strategy: 'turn_prediction', vad_silence_threshold_secs: '1.5' });
    const w = bag.ws = new WebSocket('wss://api.elevenlabs.io/v1/speech-to-text/realtime?' + q);
    w.onopen = () => { bag.acik = true; for (const m of bag.kuyruk) w.send(m); bag.kuyruk = []; };
    w.onmessage = (e) => { try { sttOlay(JSON.parse(e.data)); } catch (err) { console.error(err); } };
    w.onclose = () => { if (SES.stt === bag) SES.stt = null; };
  } catch (e) {
    if (SES.stt === bag) SES.stt = null;
    msj('sis h', 'konuşma tanıma açılamadı: ' + e.message); isaret('hata');
  }
}
function sttKapat() { const x = SES.stt; SES.stt = null; try { x && x.ws && x.ws.close(); } catch {} }
function sttYolla(i16, kesinle) {
  const x = SES.stt; if (!x) return;
  const m = JSON.stringify({ message_type: 'input_audio_chunk', audio_base_64: b64(i16), commit: !!kesinle, sample_rate: 16000 });
  if (x.acik) { if (x.ws.readyState === 1) x.ws.send(m); } else if (x.kuyruk.length < 700) x.kuyruk.push(m);
}

function kare(olasilik, f) {                    // her ~32 ms'lik mikrofon karesi
  SES.kareSay = (SES.kareSay || 0) + 1;
  let top = 0; for (let i = 0; i < f.length; i += 4) top += f[i] * f[i];
  const rms = Math.sqrt(top / (f.length / 4)), hedef = Math.min(1, rms * 9);
  mikSeviye += (hedef - mikSeviye) * (hedef > mikSeviye ? 0.6 : 0.14);      // hızlı yükselir, yavaş söner
  if (rms > SES.tepe) SES.tepe = rms;             // ham tepe: tam dijital sessizliği (sanal ya da kapalı aygıt) ayırt etmek için
  SES.olasilik = olasilik.isSpeech;
  const i16 = new Int16Array(f.length);
  for (let i = 0; i < f.length; i++) { const v = Math.max(-1, Math.min(1, f[i])); i16[i] = v < 0 ? v * 32768 : v * 32767; }
  if (YU.topla) { if (YU.kareler.length < 600) YU.kareler.push(i16); }
  else if (SES.konusma || performance.now() < SES.akisBitis) sttYolla(i16);
  else { SES.halka.push(i16); if (SES.halka.length > 16) SES.halka.shift(); }   // son ~0,5 sn: ilk hece kaybolmasın
  if (arayaAcik()) arayaUygula(ARAYA.makine.kare(olasilik.isSpeech > 0.5, performance.now()));   // şüphe: ≥120 ms konuşma → kıs
}
function konusmaBasladi() {
  if (ucPasif()) { SES.konusma = false; return; }   // etkin uç başka yerde: tanıma açılmaz, uyandırma sözü aranmaz (yalnız yerel düzey)
  SES.konusma = true; SES.segment++;
  SES.sozBas = performance.now(); SES.sozBit = 0;   // masada sesle onayın aralığı (yankı denetimi)
  if (MASA) masaEtkinlik();
  clearTimeout(SES.kesinT); clearTimeout(SES.uykuT); clearTimeout(SES.gonderT); pencereGoster(0);
  if (SES.durum === 'uyku' && SES.uyandirma && YU.acik) {   // bekleme: önce yerelde "Maestro" denmiş mi bak
    yuBasla(); SES.onceki = 'uyku'; sesDurum('duyuyor'); return;
  }
  yuBirak();
  sttAc(); for (const k of SES.halka) sttYolla(k); SES.halka = [];
  if (SES.durum === 'uyku' || SES.durum === 'dinliyor' || SES.durum === 'anliyor') {
    if (SES.durum !== 'anliyor') SES.onceki = SES.durum;
    sesDurum('duyuyor');
  }
}
function geriDon() { canliYaz(''); if (ucPasif()) return sesDurum('pasif'); if (SES.onceki === 'uyku') { sesDurum('uyku'); sttKapat(); } else takipPenceresi(); }
function konusmaYanlis() {                      // çok kısa ses: konuşma değil
  if (ucPasif()) { SES.konusma = false; return; }
  if (YU.topla && YU.seg === SES.segment) { yuBirak(); SES.konusma = false; if (SES.durum === 'duyuyor') sesDurum('uyku'); return; }
  SES.konusma = false; SES.akisBitis = performance.now() + 300;
  if (SES.durum === 'duyuyor') bosDon();
}
function konusmaBitti() {
  if (ucPasif()) { SES.konusma = false; return; }
  SES.sozBit = performance.now();
  if (YU.topla && YU.seg === SES.segment) { SES.konusma = false; YU.bitti = true; yuSor(); return; }   // yerel karar bekleniyor
  if (YU.red === SES.segment) {                 // yerelde "Maestro" duyulmadı: sessizce beklemeye dön
    SES.konusma = false; YU.red = -1;
    if (SES.durum === 'duyuyor') { sesDurum('uyku'); etiket('duydum · “Maestro” ile başlarsanız dinlerim', undefined, true); clearTimeout(SES.ipucuT); SES.ipucuT = setTimeout(() => { if (SES.durum === 'uyku') sesDurum('uyku'); }, 3500); }
    return;
  }
  SES.konusma = false; SES.akisBitis = performance.now() + AKIS_KUYRUK_MS;
  const seg = SES.segment;
  if (SES.durum === 'duyuyor') sesDurum('anliyor');
  clearTimeout(SES.kesinT);
  SES.kesinT = setTimeout(() => {               // tanıma servisi turu kendisi kapatmadıysa biz kapatırız
    if (SES.kesinSeg !== seg && SES.stt) sttYolla(new Int16Array(1600), true);
    SES.kesinT = setTimeout(() => { if (SES.durum === 'anliyor') bosDon(); }, 2600);
  }, 450);
}
function sttOlay(m) {
  const tur = m.message_type;
  if (SES.gunluk) console.log('[ses] stt', tur, m.text || '');
  if (tur === 'partial_transcript') {
    const t = (m.text || '').trim();
    if (!t) return;
    if (arayaAcik() && (calan || sesKuyruk.length || ARAYA.makine.durum !== 'bos')) {   // üç kademe: kıs, doğrula, geri al
      ARAYA.makine.yanit(yanitMetni());
      arayaUygula(ARAYA.makine.ara(t, performance.now()));
      if (ARAYA.makine.durum === 'kesildi') canliYaz(t);
      return;
    }
    if (arayaHitap() && (calan || sesKuyruk.length)) {   // hitap kipi (varsayılan): yalnız durdurma sözü ve hitap keser, ses kısılmaz
      const r = kapiKarar(t, yerelSoru(), yanitMetni(), arayaHitapAyar());
      if (r.karar === 'yalniz_dur' || r.karar === 'kes' || r.karar === 'cevap') {
        SES.kesSoru = yerelSoru(); kesGonder('dur_sozu'); sesiKes();
        SES.durduruldu = true; SES.onceki = 'dinliyor'; sesDurum('duyuyor'); canliYaz(t);
      }
      return;
    }
    if (calan || sesKuyruk.length) {            // eski kip: Maestro konuşurken yalnız durdurma ifadesi sözünü keser
      if (durIfadesi(t)) {
        kesGonder('dur_sozu'); sesiKes();
        SES.durduruldu = true; SES.onceki = 'dinliyor'; sesDurum('duyuyor'); canliYaz(t);
      }
      return;
    }
    // uykudayken yalnız "Maestro" ile başlayan söz ekrana yazılır; ortamdaki başka konuşmalar gösterilmez
    if ((SES.durum === 'duyuyor' || SES.durum === 'anliyor') && !(SES.onceki === 'uyku' && SES.uyandirma && !UYAN.test(t))) canliYaz((SES.birikim ? SES.birikim + ' ' : '') + t);
  } else if (tur === 'committed_transcript') {
    SES.kesinSeg = SES.segment; clearTimeout(SES.kesinT);
    kesin((m.text || '').trim());
  } else if (/error/i.test(tur || '')) {
    msj('sis h', 'konuşma tanıma: ' + (m.error || m.message || tur)); sttKapat(); isaret('hata');
    if (SES.durum === 'duyuyor' || SES.durum === 'anliyor') geriDon();
  }
}
function kesin(t) {                             // tanıma servisi bir sözü kesinleştirdi
  if (SES.alkisSeg === SES.segment) { SES.alkisSeg = -1; if (SES.durum === 'anliyor') geriDon(); return; }   // çift alkışın kendisi
  const dinlemede = SES.durum === 'duyuyor' || SES.durum === 'anliyor' || SES.durum === 'dinliyor' || SES.durum === 'uyku';
  if (t.length < 2) { if (SES.durum === 'anliyor') bosDon(); return; }
  let adresli = '';                               // kapıdan geçen söz: hitaptan sonrası / cevap (uyku kuralına takılmaz)
  if (uzakKapi() && ARAYA.ayar) {                 // başka uçta (televizyonda) Maestro konuşuyor: mikrofon kapısı (2026-12-02)
    // Önce Maestro'nun metniyle hizalanan sözcükler çıkarılır; kalanda durdurma sözü/hitap varsa uzaktaki ses durur ve
    // hitaptan sonrası tur olur, soru çalarken kısa cevap geçer; gerisi sessizce atılır (MAESTRO_KAPI_KIP=hitap). Panel
    // yerel komutu ("buraya dön") ayrıca tanıyabilir: atılan söz sessizce panele sorulur, sayfanın durumu değişmez.
    const r = kapiKarar(t, UCU.soru, yanitMetni(), ARAYA.ayar);
    if (SES.gunluk) console.log('[ses] kapı', r.karar, r.toplam, r.cikarilan, r.kalan, t);
    if (r.karar === 'yalniz_dur') { uzakKes('soz'); canliYaz(''); SES.onceki = 'dinliyor'; takipPenceresi(); return; }
    if (r.karar === 'kes' || r.karar === 'cevap') { uzakKes('soz'); adresli = r.karar; t = r.metin || t; }
    else if (r.karar === 'sahip') { adresli = 'sahip'; t = r.metin || t; }   // icerik kipi: söz gidecekse uzaktaki ses aşağıda durur
    else {
      const uykuda0 = SES.durum === 'uyku' || SES.onceki === 'uyku';
      if (!uykuda0 && ws && ws.readyState === 1) ws.send(JSON.stringify({ t: 'kullanici', metin: t, sesli: true, mik: true, kapi_sor: true, soz_once_ms: sozOnce(false) }));
      canliYaz(''); if (SES.durum === 'duyuyor' || SES.durum === 'anliyor') bosDon(); return;
    }
  }
  if (arayaHitap() && (calan || sesKuyruk.length) && !SES.durduruldu) {   // hitap kipi, kendi sesimiz çalarken (kısmi döküm kesmediyse)
    const r = kapiKarar(t, yerelSoru(), yanitMetni(), arayaHitapAyar());
    if (r.karar !== 'yalniz_dur' && r.karar !== 'kes' && r.karar !== 'cevap') return;   // sıradan söz Maestro'yu bölmez
    kesGonder('dur_sozu'); sesiKes();
    return hitapSonuc(r);
  }
  if (arayaAcik() && (calan || sesKuyruk.length || ARAYA.makine.durum !== 'bos')) {
    // Üç kademe (2026-12-01): kesen söz yeni tur olur (başındaki kesme/hitap sözleri atılır), soru çalarken "evet" cevap olarak
    // çalma bitince gider, geri bildirim / yankı / tek belirsiz sözcük yok sayılır. Kararı ARAYA.makine verir (arayaUygula).
    if (MASA && MASA_D.kamera && ARAYA.makine.durum === 'kesildi' && komutEslesir(t, MASA_D.komut.el_dur)) masaElDur('dur sözü');
    ARAYA.makine.yanit(yanitMetni());
    arayaUygula(ARAYA.makine.kesin(t, performance.now()));
    return;
  }
  if (calan || sesKuyruk.length || SES.durum === 'konusuyor') {    // eski kip: durdurma ifadesi değilse yok say
    if (!durIfadesi(t)) return;
    kesGonder('dur_sozu'); sesiKes();
    SES.durduruldu = true;
  }
  if (SES.durduruldu) {                         // söz kesildi: yalnız "dur/tamam/Maestro" dendiyse dinlemeye geç, bir şey gönderme
    SES.durduruldu = false;
    if (MASA && MASA_D.kamera && komutEslesir(t, MASA_D.komut.el_dur)) masaElDur('dur sözü');   // kamera açıkken "dur" el kontrolünü de durdurur
    if (arayaHitap()) return hitapSonuc(kapiKarar(t, SES.kesSoru, yanitMetni(), arayaHitapAyar()));   // hitaptan sonrası ya da cevap tur olur
    const u = t.match(UYAN), devam = u ? t.slice(u[0].length).trim() : '';
    if (yalnizDur(t) || devam.length < 2 || yalnizDur(devam)) { canliYaz(''); SES.onceki = 'dinliyor'; takipPenceresi(); return; }
    canliYaz(''); isaret('gonder'); SES.onceki = 'dinliyor'; sesDurum('dusunuyor');   // "Maestro, şunu yap" gibi: kalan kısım yeni istek
    eklerleGonder(devam, true).then((tamam) => { if (!tamam) geriDon(); });
    return;
  }
  if (MASA && masaSoz(t)) { canliYaz(''); SES.onceki = 'dinliyor'; takipPenceresi(); return; }   // onay/ret/kapat sözü: Maestro'ya gitmez
  if (!dinlemede && !adresli && yanki(t)) return;   // düşünürken duyulan kendi sesi
  const m = t.match(UYAN), kalan = m ? t.slice(m[0].length).trim() : t;
  const uykuda = SES.durum === 'uyku' || (SES.onceki === 'uyku' && (SES.durum === 'duyuyor' || SES.durum === 'anliyor'));
  if (adresli === 'kes' || adresli === 'cevap') {  // kapıdan hitapla ya da cevap olarak geçti: uyku kuralı aranmaz
    if (uykuda) cekirdekOlay('uyan');
    SES.onceki = 'dinliyor';
    if (kalan.length < 2) { canliYaz(''); takipPenceresi(); return; }
    SES.birikimKapi = adresli; biriktir(kalan); return;
  }
  if (uykuda && SES.uyandirma && !m) {          // bize söylenmedi: yok say, ama duyduğumuzu ve nasıl başlanacağını göster
    canliYaz(''); sesDurum('uyku'); sttKapat();
    etiket('duydum · “Maestro” ile başlarsanız dinlerim', undefined, true); clearTimeout(SES.ipucuT); SES.ipucuT = setTimeout(() => { if (SES.durum === 'uyku') sesDurum('uyku'); }, 3500);
    return;
  }
  if (uykuda && m) cekirdekOlay('uyan');         // uyandırma sözü (yerel tanıyıcı da söylediyse app.js ikinciyi yutar)
  SES.onceki = 'dinliyor';
  if (kalan.length < 2) { if (SES.birikim) return gonderimiKur(); canliYaz(''); isaret('uyan'); takipPenceresi(); return; }   // yalnız "Maestro" dendi: dinlemeye geç
  if (adresli === 'sahip') { uzakKes('soz'); SES.birikimKapi = 'sahip'; }   // icerik kipi: Maestro'ya giden söz uzaktaki sesi keser
  biriktir(kalan);                               // hemen gönderme: devam edebilir
}
// Hitap kipi (2026-12-02 akşam; MAESTRO_ARAYA_GIRME=hitap, varsayılan): Maestro bu sayfanın hoparlöründen konuşurken yalnız
// durdurma sözü ve hitap keser (liste araya ayarının dur_hitap + hitap alanında, tek kaynak masa.py); ses kısılmaz. Kesildikten
// sonra hitaptan sonrası ya da sorunun cevabı tur olur; yalnız "dur/tamam/yeter" ise tur yok (söylenmemiş kısım notu kesGonder'le).
function arayaHitap() { return !!ARAYA.ayar && ARAYA.ayar.kip === 'hitap' && sesAcik(); }
function arayaHitapAyar() { return { ...ARAYA.ayar, kapi: { ...(ARAYA.ayar.kapi || {}), kip: 'hitap' } }; }
function yerelSoru() { return !!(CALMA.baslik && CALMA.baslik.soru) || (CALMA.sonSoru && performance.now() - CALMA.sonBitis < 10000); }
function hitapSonuc(r) {
  canliYaz(''); SES.onceki = 'dinliyor';
  if ((r.karar === 'kes' || r.karar === 'cevap') && (r.metin || '').length >= 2) {
    isaret('gonder'); sesDurum('dusunuyor');
    eklerleGonder(r.metin, true, r.karar).then((tamam) => { if (!tamam) geriDon(); });
    return;
  }
  takipPenceresi();
}
// ---------- Üç kademeli araya girme (2026-12-01; belgeler/arastirma/dogal-konusma.md B2; yalnız bu tarayıcı yolu: yankı giderme var) ----------
// Maestro konuşurken kullanıcı konuşursa: (1) şüphe: VAD ≥ 120 ms konuşma → ses %25'e kısılır (80 ms), akış sürer; (2) doğrulama:
// döküm kesme sözü / hitap, en az iki sözcük ve hepsi geri bildirim değil, ya da 1200 ms'yi aşan liste dışı konuşma → kısa
// sönümle dur, "kes" + çalma konumu sunucuya, söz yeni tur; (3) geri alma: yalnız geri bildirim ("hı hı"), sözcüksüz ses ya da
// boş döküm → ~1,2 sn sonra ses 300 ms'de geri açılır, kaldığı yerden sürer. Soru çalarken "evet / hayır / tamam" CEVAPTIR:
// ses kesilmez (soru zaten son cümle), çalma bitince yanıt olarak gider. İlk koruma: Maestro konuşmaya başladıktan sonraki
// ilk ~3 sn (MAESTRO_ARAYA_ILK_SN) yalnız açık durdurma sözü ("dur", "sus", "yeter"…) ve hitap ("Maestro", "Sensei") keser;
// çift alkış bu makineye girmez, ilk koruma onun yolunu değiştirmez. Kip ve listeler sunucudan (araya_ayar / masa_durum;
// TEK KAYNAK masa.py, MAESTRO_ARAYA_GIRME=eski|uc_kademe); gelmeden eski kural (DUR_SOZ) geçerlidir. Saf karar mantığı
// ARAYA-SAF bölümünde (Node ile sınanır); burada yalnız sesin kısılması, durması ve iletiler.
const ARAYA = { ayar: null, makine: null, tikT: null };
function arayaAyarla(a) {
  if (!a || typeof a !== 'object' || !Array.isArray(a.kesme) || !a.sure) return;
  ARAYA.ayar = a;
  ARAYA.makine = a.kip === 'uc_kademe' ? arayaMakine(a) : null;
  clearInterval(ARAYA.tikT); ARAYA.tikT = ARAYA.makine ? setInterval(() => arayaUygula(ARAYA.makine.tik(performance.now())), 100) : null;
}
function arayaAcik() { return !!ARAYA.makine && sesAcik(); }
function arayaBildir(olay) { if (ws && ws.readyState === 1) ws.send(JSON.stringify({ t: 'araya', olay })); }
function arayaUygula(eylemler) {
  for (const e of eylemler || []) {
    if (SES.gunluk) console.log('[ses] araya', e.tur, e.metin || '');
    if (e.tur === 'kis') { sesKis(true); arayaBildir('kis'); }
    else if (e.tur === 'ac') { sesKis(false); arayaBildir('ac'); }
    else if (e.tur === 'kesinti') { kesGonder('soz', e.tepki); sesiSondur(); SES.onceki = 'dinliyor'; sesDurum('duyuyor'); }
    else if (e.tur === 'gonder') {                // kesen söz ya da sorunun cevabı: olağan söz yolundan (masada yerel sözler önce)
      if (MASA && masaSoz(e.metin)) { canliYaz(''); SES.onceki = 'dinliyor'; takipPenceresi(); continue; }
      SES.onceki = 'dinliyor'; biriktir(e.metin);
    }
  }
}
function mdYaz(d) {                               // Maestro yanıtı Markdown olarak çizilir (md.js; akışta kare başına en çok bir kez)
  if (!d._md) { d._md = document.createElement('div'); d._md.className = 'md'; d.append(d._md); }
  if (d._mdBekliyor) return;
  d._mdBekliyor = true;
  requestAnimationFrame(() => {
    d._mdBekliyor = false;
    try { mdCiz(d._md, ekranMetni(d._ham)); } catch (e) { d._md.textContent = ekranMetni(d._ham); }
    if (d._son) balonYay(d);
    asagi();
  });
}
// Kapanmış Maestro yanıt balonu (2026-12-14, 2. aşama): bir kez 'maestro-balon' {balon, md}; akilli.js .md kabını yerinde işler. Olay yalnız
// konsolun kendi balonunda doğar (Engine sohbeti, Kütüphane, @görev kartı yaymaz) ve masa penceresinde hiç yayılmaz.
function balonYay(d) { if (!MASA && !d._balon) { d._balon = true; window.dispatchEvent(new CustomEvent('maestro-balon', { detail: { balon: d, md: d._md } })); } }
function balonlariBitir() {                        // geçmiş çizildi ya da tur bitti: açık yanıt balonları kapanır (çizim bekliyorsa çizimden sonra)
  for (const d of akis.querySelectorAll('.msj.o')) if (d._ham !== undefined && !d._son) { d._son = true; if (!d._mdBekliyor) balonYay(d); }
}
function ekranMetni(s) {                         // [[EKRAN]] etiketleri ekranda gösterilmez; içerik satır başında, normal metin
  return String(s || '').replace(/\[\[\s*\/?\s*EKRAN\s*\]\]/gi, '\n').replace(/\[\[[^\]\n]{0,8}$/, '').replace(/\n{3,}/g, '\n\n');
}
// ---------- tek etkin ses ucu ve mikrofon kapısı (2026-12-02) ----------
// Ses ucu televizyonken ("televizyona geç") turun sesi YALNIZ televizyonda çalar; bu sayfa altyazıyı gösterir, sesi çalmaz
// ve başlıkta "ses: televizyon" yazar. Başka bir uçta (televizyon, başka sekme) Maestro konuşurken ya da kuyruk payında bu
// mikrofonun duyduğu söz Maestro'nun kendi sesi sayılır: yalnız açık durdurma sözü ve hitap ("dur", "sus", "Maestro",
// "Sensei"…) keser (uzaktaki ses durur; kalan söz tur olur), soru çalarken kısa cevap ("evet") geçer, gerisi yok sayılır.
// Çift alkış da uzaktaki sesi keser. Kapının durumu panelden (masa_kapi: kalan süre bu sayfanın saatiyle sayılır); karar tek
// kaynaktan (kapiSinifla ↔ masa.kapi_sinifla) ve panel aynı kararı ayrıca verir (eski sayfa ve SENSEI istemcisi için de).
const UCU = { hedef: 'cihaz', ad: '', kapiBitis: 0, soru: false, uc: '' };
function uzakKapi() { return performance.now() < UCU.kapiBitis; }
function sesUcuGoster() {
  const tv = UCU.hedef === 'televizyon', e = $('sesUcu');
  if (e) { e.hidden = !tv; e.title = tv ? 'Maestro\'nun sesi televizyondan çıkıyor' + (UCU.ad ? ' (' + UCU.ad + ')' : '') + '; dönüş: “buraya dön”' : ''; }
  // 2026-12-03 gece: televizyon bas-konuş; ses ve dinleme çoğunlukla birlikte televizyonda: tek satır
  if ($('sesUcuYazi')) $('sesUcuYazi').textContent = UC.tur === 'televizyon' ? 'ses ve dinleme: televizyon · kumanda tuşu' : 'ses: televizyon';
  const m = document.querySelector('.masa-isaret [data-ad="tv"]'); if (m) m.hidden = !tv;
}
function uzakKes(neden) {                         // durdurma sözü ya da çift alkış: başka uçtaki (televizyondaki) ses durur
  if (ws && ws.readyState === 1) ws.send(JSON.stringify({ t: 'kes', neden: neden || 'uzak' }));
}
function kapiNot(metin) {                         // panel sözü yok saydı: kısa, sakin not (sesli uyarı yok)
  if (!metin) return;
  if (MASA) { masaSoylenen(metin, 'uyari'); return; }
  etiket(metin.length > 48 ? 'Duyamadım, Maestro konuşuyordu' : metin, undefined, true);
  clearTimeout(SES.ipucuT); SES.ipucuT = setTimeout(() => { if (SES.durum === 'dinliyor' || SES.durum === 'uyku') sesDurum(SES.durum); }, 3500);
}
const KAPI_ACIK_UCSUZ_MS = 20000;                 // "bitti" beklenen kapı en çok bu kadar kapalı sayılır (panel yeniden bildirir)
function kapiGosterge() {                         // başka uç konuşurken küçük ve sakin gösterge: sahibi neden beklediğini bilsin
  const k = uzakKapi(), yazi = 'Maestro ' + (UCU.uc === 'televizyon' ? 'televizyonda' : UCU.uc ? UCU.uc + ' üzerinde' : 'başka cihazda') + ' konuşuyor';
  const e = $('kapiGos'); if (e) { e.hidden = !k; if (k && e.textContent !== yazi) e.textContent = yazi; }
  const m = document.querySelector('.masa-isaret [data-ad="kapi"]'); if (m) { m.hidden = !k; m.title = yazi; }
}
setInterval(kapiGosterge, 400);
// ---------- etkin uç: konuşma ve dinleme aynı cihazda (2026-12-02 gece) ----------
// Sahibinin kararı: "aynı anda sadece biri dinler." Panel tek etkin ucu tutar (masa_etkin_uc; "ben": bu sayfa mı). Bu sayfa
// etkin uç değilken (televizyon, Ana PC ya da başka sekme dinliyorsa; ya da kimse) konuşma tanıma bağlantısı AÇILMAZ ve
// "Maestro" uyandırma sözü aranmaz: mikrofon yalnız yerel düzey göstergesi ve çift alkış içindir. Yerel uyandırma (mikrofon
// düğmesi, çekirdeğe dokunma, çift alkış; masa penceresinin açılması) bu sayfayı etkin uç yapar. Mikrofon düğmesiyle kapatmak
// dinlemeyi bırakır (kimse dinlemez). Panel ayarı kapalıysa (acik:false) bugünkü davranış.
const UC = { acik: false, ben: false, uc: null, ad: '', tur: null, neden: '', etkinIdi: false, bekleyen: null, kimlik: '' };
UC.kimlik = (() => {
  let k = '';
  try { k = sessionStorage.getItem('maestro.uc') || ''; } catch {}
  if (!/^k_[0-9a-f]{10}$/.test(k)) {
    const r = new Uint8Array(5); crypto.getRandomValues(r);
    k = 'k_' + Array.from(r, (b) => b.toString(16).padStart(2, '0')).join('');
    try { sessionStorage.setItem('maestro.uc', k); } catch {}
  }
  return k;
})();
function ucPasif() { return UC.acik && !UC.ben; }          // etkin uç başka yerde (ya da boş): bu sayfada tanıma kapalı
function ucYolla(m) { if (ws && ws.readyState === 1) { ws.send(JSON.stringify({ t: 'uc', ...m })); return true; } return false; }
function ucDinleyebilir() { return BASKONUS.uc || sesAcik() && !SES.yukleniyor && !(MASA && (MASA_D.kapandi || masaMikEl)); }
function ucMerhaba() {
  ucYolla({ islem: 'merhaba', surum: 1, tur: MASA ? 'masa' : 'konsol', kimlik: MASA ? undefined : UC.kimlik,
    dinleyebilir: ucDinleyebilir(), neden: ucDinleyebilir() ? '' : 'konusma_kapali', etkin_idi: UC.etkinIdi });
  if (UC.bekleyen) { const b = UC.bekleyen; UC.bekleyen = null; ucAl(b.neden, b.guclu); }
}
function ucDurum() { ucYolla({ islem: 'durum', dinleyebilir: ucDinleyebilir(), neden: ucDinleyebilir() ? '' : 'konusma_kapali' }); }
function ucAl(neden, guclu = true) {               // yerel uyandırma (güçlü) ya da açılış (zayıf): bağlantı yoksa açılınca gider
  // 2026-12-02 (gerçek kullanım): panel konsolu "dinleyemez" sanıp her isteği reddediyordu; güncel durum isteğin içinde de gider.
  if (!ucYolla({ islem: 'al', neden, guclu, dinleyebilir: ucDinleyebilir() })) UC.bekleyen = { neden, guclu };
}
function ucBirak(neden) { if (UC.acik && UC.ben) ucYolla({ islem: 'birak', neden }); }
function ucYeri() {                                // "dinleme: televizyon" gibi kısa ad
  if (!UC.uc) return '';
  return UC.tur === 'televizyon' ? 'televizyon (kumanda tuşu)' : UC.tur === 'konsol' ? 'başka konsol' : (UC.ad || 'başka cihaz');
}
function ucYazi() { return UC.uc ? 'dinleme: ' + ucYeri() + ' · buraya almak için dokunun' : 'dinleme kapalı · dinlemem için dokunun'; }
function ucGoster() {
  const p = ucPasif(), e = $('dinlemeYeri');
  const tvSes = typeof UCU !== 'undefined' && UCU.hedef === 'televizyon';
  const birlikte = UC.tur === 'televizyon' && tvSes;   // "ses ve dinleme: televizyon" satırında
  if (e) { e.hidden = !p || birlikte; e.textContent = UC.uc ? 'dinleme: ' + ucYeri() : 'dinleme kapalı'; }
  if (tvSes) sesUcuGoster();
  const m = document.querySelector('.masa-isaret [data-ad="dinleme"]');
  if (m) { m.hidden = !p; m.textContent = UC.uc ? 'DİNLEME: ' + (UC.tur === 'televizyon' ? 'TV' : ucYeri().toLocaleUpperCase('tr')) : 'DİNLEME YOK'; }
  if (p && SES.durum === 'pasif') etiket(ucYazi(), undefined, true);
}
function pasifeGec() {                             // başka uç dinliyor: tanıma ve uyandırma kapanır, mikrofon yalnız yerel
  clearTimeout(SES.uykuT); clearTimeout(SES.kesinT); clearTimeout(SES.gonderT); clearTimeout(SES.ipucuT);
  yuBirak(); sttKapat(); SES.birikim = ''; SES.birikimKapi = ''; SES.konusma = false; SES.halka = []; SES.akisBitis = 0;
  canliYaz(''); pencereGoster(0);
  if (SES.durum === 'dusunuyor') SES.onceki = 'pasif'; else sesDurum('pasif');
}
function etkinOl() {                               // bu sayfa etkin uç oldu: yerel uyandırmayla ya da sözle dinlemeye; düşerek geldiyse beklemeye
  if (!sesAcik()) return;
  if (/^(gitti|yeniden|eski|baslangic)/.test(UC.neden)) { SES.onceki = 'uyku'; sesDurum('uyku'); return; }
  isaret('uyan'); cekirdekOlay('uyan'); takipPenceresi();
}
function etkinUcOlay(o) {
  const oncePasif = ucPasif();
  UC.acik = !!o.acik; UC.ben = !!o.ben; UC.uc = o.uc || null; UC.ad = String(o.ad || '').slice(0, 60);
  UC.tur = o.tur || null; UC.neden = String(o.neden || '');
  if (UC.acik) UC.etkinIdi = UC.ben;
  if (sesAcik() && !SES.yukleniyor) {
    if (ucPasif() && !oncePasif) pasifeGec();
    else if (!ucPasif() && oncePasif) etkinOl();
  }
  ucGoster();
}
function sesUcuOlay(o) {                          // true: olay burada tüketildi (konsol ve masa)
  switch (o.t) {
    case 'masa_etkin_uc': etkinUcOlay(o); return true;
    case 'masa_etkin_uc_red': if (o.metin) kapiNot(o.metin); return true;
    case 'masa_uc_kapat':                         // "mikrofonu kapat" (2026-12-03 gece, sahibinin kararı): konuşma kapanır, dinleme bırakılır
      if (sesAcik()) { sakla('maestro.sesKapali', '1'); ucBirak('mik_kapat'); konusmaKapat('mikrofon sözle kapatıldı'); }
      return true;
    case 'masa_uc_ac':                            // geçiş (2026-12-03 gece): "konsola / Ana PC'ye geç" denince konuşma uzaktan açılır
      if (!sesAcik()) { SES.ucIstek = 'gecis'; konusmaAc(); } else ucDurum();   // tarayıcı izin/etkileşim isterse açılamaz: panel gerçeği söyler
      return true;
    case 'masa_ses_ucu':
      UCU.hedef = o.hedef === 'televizyon' ? 'televizyon' : 'cihaz'; UCU.ad = String(o.ad || '').slice(0, 60); sesUcuGoster();
      ucGoster();                                 // ses de televizyona geçtiyse ayrı "dinleme: televizyon" çipi kalkar (iki çip sahne şeridini taşırıyordu)
      return true;
    case 'masa_kapi':
      UCU.kapiBitis = !o.kapali ? 0 : performance.now() + (o.kalan_ms == null ? KAPI_ACIK_UCSUZ_MS : Math.max(0, +o.kalan_ms || 0));
      UCU.soru = !!o.soru; UCU.uc = String(o.uc || '');
      kapiGosterge();
      return true;
    case 'masa_ses_kes': sesiKes(); return true;   // başka uçta söylenen "dur": bu sayfanın çalan sesi de durur
    case 'masa_kapi_red':                         // gönderilen söz tur olmadı (panelin kapısı ya da yankı süzgeci): dinlemeye dön
      clearTimeout(SES.yanitBekleT);
      if (!o.sessiz) kapiNot(o.metin);
      if (o.neden === 'etkin_uc') basKonusGeri([...BASKONUS.giden.keys()].find((c) => BEKLEYEN.has(c)));   // yanıtlar sırayla gelir: en eski yankısız söz
      if (SES.durum === 'dusunuyor' && !mesgul) geriDon();
      return true;
  }
  return false;
}
// ---------- Yerel uyandırma: bekleme halinde ses ElevenLabs'e gitmez ----------
// Uykudayken duyulan söz önce bellekte toplanır; ilk ~1,8 saniyesi Pi'deki yerel tanıyıcıya sorulur (panel → maestro-uyan).
// "Maestro" duyulduysa toplanan ses ElevenLabs'e aktarılır ve olağan akış sürer; duyulmadıysa ses atılır.
const YU = { acik: !MASA && sakla('maestro.yerelUyan') !== '0', topla: false, kareler: [], seg: -1, soruldu: false, bitti: false, red: -1, zaman: null, uyarildi: false };
function yuBasla() {
  YU.topla = true; YU.kareler = SES.halka; SES.halka = []; YU.seg = SES.segment; YU.soruldu = false; YU.bitti = false;
  clearTimeout(YU.zaman); YU.zaman = setTimeout(yuSor, 1500);
}
function yuBirak() { YU.topla = false; YU.kareler = []; clearTimeout(YU.zaman); }
function yuSor() {
  if (YU.soruldu || !YU.topla) return;
  YU.soruldu = true; clearTimeout(YU.zaman);
  if (SES.onceki !== 'uyku') return yuBirak();   // bu arada başka yoldan uyandı (çift alkış)
  if (!ws || ws.readyState !== 1) return yuSonuc({ seg: YU.seg, hata: 'bağlantı yok' });
  const n = Math.min(YU.kareler.length, 57);      // 57 kare ≈ 1,8 sn
  let uz = 0; for (let i = 0; i < n; i++) uz += YU.kareler[i].length;
  const hepsi = new Int16Array(uz); let p = 0;
  for (let i = 0; i < n; i++) { hepsi.set(YU.kareler[i], p); p += YU.kareler[i].length; }
  ws.send(JSON.stringify({ t: 'uyan_ses', seg: YU.seg, pcm: b64(hepsi) }));
  YU.zaman = setTimeout(() => yuSonuc({ seg: YU.seg, hata: 'zaman aşımı' }), 4000);
}
function yuSonuc(o) {
  if (o.seg !== YU.seg || !YU.topla) return;
  const kareler = YU.kareler; yuBirak();
  if (SES.gunluk) console.log('[ses] yerel', o.hata ? 'hata ' + o.hata : (o.var ? 'UYANDI' : 'değil'), o.sure || '', o.metin || '');
  if (SES.onceki !== 'uyku' || (SES.durum !== 'duyuyor' && SES.durum !== 'uyku')) return;
  if (o.hata && !YU.uyarildi) { YU.uyarildi = true; msj('sis h', 'Yerel uyandırma tanıyıcısı yanıt vermedi (' + o.hata + '); bu söz ElevenLabs ile denetlendi.'); }
  if (!o.hata && !o.var) {                        // bize söylenmedi: ses atılır, hiçbir yere gitmez
    YU.red = YU.seg;
    if (!SES.konusma) sesDurum('uyku');
    return;
  }
  if (o.var) cekirdekOlay('uyan');                // "Maestro" yerelde duyuldu
  sttAc(); for (const kr of kareler) sttYolla(kr);  // uyandı: toplanan sesi baştan aktar
  if (YU.bitti) {                                 // söz bu arada bitmişse kesinleştirmeyi biz kurarız
    const seg = SES.segment;
    SES.akisBitis = performance.now() + AKIS_KUYRUK_MS; sesDurum('anliyor');
    clearTimeout(SES.kesinT);
    SES.kesinT = setTimeout(() => {
      if (SES.kesinSeg !== seg && SES.stt) sttYolla(new Int16Array(1600), true);
      SES.kesinT = setTimeout(() => { if (SES.durum === 'anliyor') bosDon(); }, 2600);
    }, 700);
  }                                               // sürüyorsa kare() artık doğrudan yollar; söz bitince olağan yol işler
}

// ---------- Söz biriktirme: duraksama, sözün bittiği anlamına gelmez ----------
// Kesinleşen söz hemen gönderilmez; kısa bir süre beklenir. Bu sürede konuşmaya devam edilirse yeni söz öncekine eklenir.
// Cümle yarım görünüyorsa (virgül, bağlaç, nokta yok) daha uzun beklenir.
const BEKLEME = { hizli: [500, 1500], normal: [1100, 2800], sabirli: [2000, 4500] };   // [tamamlanmış cümle, yarım cümle] ms
const BAGLAC = ['ve', 'veya', 'ya', 'ama', 'fakat', 'ancak', 'çünkü', 'yani', 'ki', 'ile', 'için', 'gibi', 'de', 'da', 'hem', 'şey', 'hani',
  'mesela', 'örneğin', 'ayrıca', 'bir', 'sonra', 'eğer', 'ise', 'diye', 'kadar', 'daha', 'şu', 'bu', 'o', 'bide', 'birde', 'hatta', 'aynı', 'zamanda', 'ee', 'ıı'];
function yarim(t) {
  const s = t.trim();
  if (/[,;:…\-]$/.test(s) || /\.\.+$/.test(s)) return true;
  const w = sade(s);
  if (!w.length || BAGLAC.includes(w[w.length - 1])) return true;
  return !/[.!?]$/.test(s);
}
function biriktir(soz) {
  if (!SES.birikim) SES.birikimBas = SES.sozBas || performance.now();   // birikimin ilk sözünün başı (mikrofon kapısı)
  SES.birikim = (SES.birikim ? SES.birikim + ' ' : '') + soz;
  canliYaz(SES.birikim + ' …'); sesDurum('anliyor');
  gonderimiKur();
}
function gonderimiKur() {
  clearTimeout(SES.gonderT);
  // hâlâ konuşuluyor: söz bitince yeniden kurulur. Başka uçta Maestro konuşurken ses algılayıcı onu da konuşma sayar (sahibin
  // sözü televizyon susana dek bekliyordu, çekirdek "düşünüyor"da kalıyordu): o sırada döküm kesinleşmesine güvenilir.
  if ((SES.konusma && !uzakKapi()) || !SES.birikim) return;
  const b = BEKLEME[SES.bekleme] || BEKLEME.normal;
  SES.gonderT = setTimeout(birikimiGonder, yarim(SES.birikim) ? b[1] : b[0]);
}
function birikimiGonder() {
  if ((SES.konusma && !uzakKapi()) || !SES.birikim) return;
  const soz = SES.birikim, kapi = SES.birikimKapi || ''; SES.birikim = ''; SES.birikimKapi = '';
  if (SES.gunluk) console.log('[ses] gonderildi', soz);
  canliYaz(''); isaret('gonder'); sesDurum('dusunuyor');
  eklerleGonder(soz, true, kapi).then((tamam) => { if (!tamam) geriDon(); });
}
function bosDon() { if (SES.birikim) gonderimiKur(); else geriDon(); }   // boş/yanlış algılama: bekleyen söz varsa onu gönderime bırak

function takipPenceresi() {                     // seslenmeden konuşulabilen süre; dolunca uykuya döner
  if (ucPasif()) { pencereGoster(0); sesDurum('pasif'); return; }   // etkin uç başka yerde (2026-12-02 gece)
  sesDurum('dinliyor'); SES.onceki = 'dinliyor';
  clearTimeout(SES.uykuT); pencereGoster(TAKIP_MS);
  SES.uykuT = setTimeout(() => {
    if (SES.durum !== 'dinliyor' || SES.konusma) return;
    isaret('uyku'); pencereGoster(0); sesDurum('uyku'); SES.onceki = 'uyku'; sttKapat();
  }, TAKIP_MS);
}
// ---------- çift alkışla uyanma ----------
// ALKIS-BAS (saf algılayıcı; tarayıcıya bağımlı değil, node'da sınanır)
// Girdi: yüksek geçiren süzgeçten geçmiş ~10 ms'lik bloğun RMS'i ve zaman damgası (ms). Çıktı: null | 'vurus' | 'cift'.
// Patlama: önceki ~100 ms'nin ortalamasına göre `oran` kat sıçrama, en geç 20 ms'de tepeye çıkma, en çok 120 ms sürme.
// İki vuruş arasında ya da sonrasında patlama dışı yüksek ses (konuşma) gelirse dizi iptal olur.
// Çift: iki patlama 200-900 ms arayla, ilkinden önce 600 ms ve ikincisinden sonra 350 ms başka patlama yok (yazma, konuşma, üçlü vuruş elenir).
function alkisAlgilayici(ayar) {
  const A = Object.assign({ hassasiyet: 8, enKisaAra: 180, enUzunAra: 1100, patlamaUzun: 180, tepeyeKadar: 45, oncesiSessiz: 500, sonraSessiz: 350, konusmaEsik: 0.95 }, ayar);
  let taban = 0.001, gecmis = [], p = null, vurus = [], sonOlay = -1e9, bitis = -1e9, yuksek = 0;
  const esik = () => { const h = Math.max(1, Math.min(10, A.hassasiyet)); return { oran: 12 * Math.pow(0.85, h - 1), enAz: 0.05 * Math.pow(0.75, h - 1) }; };
  function onSeviye(t) {                          // [t-120, t-20] ms aralığının ortalaması
    let top = 0, n = 0;
    for (const [z, r] of gecmis) if (z >= t - 120 && z <= t - 20) { top += r; n++; }
    return Math.max(taban, n ? top / n : 0);
  }
  function kabul(bas, tepe) {                     // geçerli bir patlama: diziye ekle
    const onceki = sonOlay; sonOlay = bas;
    if (vurus.length === 2) { vurus = []; return null; }                  // ikinciden sonra bir vuruş daha: üçlü ya da yazma
    if (vurus.length === 1) {
      const ara = bas - vurus[0].t, benzer = Math.max(tepe, vurus[0].tepe) / Math.min(tepe, vurus[0].tepe) <= 8;
      if (ara >= A.enKisaAra && ara <= A.enUzunAra && benzer) { vurus.push({ t: bas, tepe }); return 'vurus'; }
      if (ara < A.enKisaAra) { vurus = []; return null; }
    }
    if (bas - onceki < A.oncesiSessiz) { vurus = []; return null; }       // hemen öncesinde başka patlama: dizi değil, gürültü
    vurus = [{ t: bas, tepe }]; return 'vurus';
  }
  return {
    sifirla() { p = null; vurus = []; gecmis = []; sonOlay = -1e9; bitis = -1e9; yuksek = 0; },
    get ayar() { return A; },
    adim(rms, t, ek = {}) {
      let sonuc = null;
      const { oran, enAz } = esik();
      if (!p) {
        const on = onSeviye(t);
        if (rms >= enAz && rms >= on * oran) p = { bas: t, tepe: rms, tepeT: t, on, ret: !!ek.engel || (ek.konusma || 0) > A.konusmaEsik };
        else {
          taban += (rms - taban) * (rms > taban ? 0.02 : 0.1);              // ortam düzeyi: yavaş yükselir, hızlı iner
          yuksek = vurus.length && t - bitis > 60 && rms > Math.max(vurus[vurus.length - 1].tepe * 0.25, taban * 3) ? yuksek + 1 : 0;
          if (yuksek >= 3) { vurus = []; sonOlay = t; yuksek = 0; }   // vuruşlar arası ~30 ms süren ses (konuşma): dizi iptal; kuyruk payı 60 ms
        }
      } else {
        if (rms > p.tepe) { p.tepe = rms; p.tepeT = t; }
        if (ek.engel || (ek.konusma || 0) > A.konusmaEsik) p.ret = true;
        if (rms < Math.max(p.tepe * 0.15, p.on * 2)) {                     // patlama bitti
          const sure = t - p.bas, b = p; p = null; bitis = t;
          if (b.ret || sure > A.patlamaUzun || b.tepeT - b.bas > A.tepeyeKadar) { vurus = []; sonOlay = b.bas; }
          else sonuc = kabul(b.bas, b.tepe);
        } else if (t - p.bas > A.patlamaUzun * 2.5) { vurus = []; sonOlay = t; p.ret = true; }   // uzun süren ses (konuşma, müzik)
      }
      gecmis.push([t, rms]); while (gecmis.length && gecmis[0][0] < t - 200) gecmis.shift();
      if (!p && vurus.length === 1 && t - vurus[0].t > A.enUzunAra) vurus = [];
      if (!p && vurus.length === 2 && t - vurus[1].t >= A.sonraSessiz + A.patlamaUzun) { vurus = []; sonOlay = t; return 'cift'; }
      return sonuc;
    },
  };
}
// ALKIS-SON
// Tarayıcı tarafı: uyku kipinde mikrofon akışından yüksek geçiren süzgeç + AnalyserNode, ~10 ms'de bir RMS.
// masada alkışı tepsideki dinleyici duyar (ajan/ses); sayfadaki algılayıcı kapalı
const ALKIS = { acik: !MASA && sakla('maestro.alkis') !== '0', hassasiyet: Math.min(10, Math.max(1, +sakla('maestro.alkisH') || 8)), kaynak: null, akim: null, zaman: null, buf: null, t: 0, sonTus: -1e9, alg: null };
ALKIS.alg = alkisAlgilayici({ hassasiyet: ALKIS.hassasiyet });
document.addEventListener('keydown', () => { ALKIS.sonTus = performance.now(); }, true);
document.addEventListener('pointerdown', () => { ALKIS.sonTus = performance.now(); }, true);
function alkisBagla() {                          // mikrofon akışı değişince (aç, aygıt değiştir) düğümleri yeniden kur
  if (!SES.akim || ALKIS.akim === SES.akim) return;
  alkisCoz();
  try {
    const c = sesBaglami(), kaynak = c.createMediaStreamSource(SES.akim), hp = c.createBiquadFilter(), an = c.createAnalyser(), sus = c.createGain();
    hp.type = 'highpass'; hp.frequency.value = 1800; hp.Q.value = 0.7;
    an.fftSize = 512; an.smoothingTimeConstant = 0; sus.gain.value = 0;
    kaynak.connect(hp).connect(an).connect(sus).connect(c.destination);   // sessiz çıkış: düğüm her tarayıcıda işlensin diye
    ALKIS.kaynak = kaynak; ALKIS.akim = SES.akim; ALKIS.an = an; ALKIS.buf = new Float32Array(an.fftSize);
    ALKIS.zaman = setInterval(alkisAdim, 10);
  } catch (e) { console.warn('alkış algılama kurulamadı', e); }
}
function alkisCoz() {
  clearInterval(ALKIS.zaman); ALKIS.zaman = null;
  try { ALKIS.kaynak && ALKIS.kaynak.disconnect(); } catch {}
  ALKIS.kaynak = null; ALKIS.akim = null; ALKIS.an = null; ALKIS.alg.sifirla();
}
function alkisAdim() {
  const uykuda = SES.durum === 'uyku' || SES.durum === 'pasif' || (SES.onceki === 'uyku' && SES.durum === 'duyuyor');
  // uzaktaki (televizyondaki) ses çalarken de dinlenir: çift alkış onu keser (2026-12-02)
  if (!ALKIS.acik || !ALKIS.an || !(uykuda || uzakKapi()) || calan || document.hidden) { if (ALKIS.t) { ALKIS.alg.sifirla(); ALKIS.t = 0; } return; }
  const b = ALKIS.buf; ALKIS.an.getFloatTimeDomainData(b);
  let top = 0; for (let i = 0; i < b.length; i++) top += b[i] * b[i];
  const t = ALKIS.t = performance.now();
  const r = ALKIS.alg.adim(Math.sqrt(top / b.length), t, { konusma: SES.olasilik || 0, engel: t - ALKIS.sonTus < 300 });
  if (r === 'vurus') { SES.alkisT = t; SES.alkisGuc = 0.55; if (SES.gunluk) console.log('[ses] alkış'); }
  else if (r === 'cift') alkislaUyan();
}
function alkislaUyan() {                          // "Maestro" demekle aynı yol: dinlemeye geç
  SES.alkisT = performance.now(); SES.alkisGuc = 1;
  if (ucPasif()) { ucAl('alkis'); return; }        // yerel uyandırma: dinleme buraya gelir (etkinOl dinlemeye geçirir)
  if (SES.gunluk) console.log('[ses] çift alkış: uyanıyor');
  if (uzakKapi()) uzakKes('alkis');               // televizyonda (başka uçta) Maestro konuşuyordu: susar
  SES.alkisSeg = SES.konusma ? SES.segment : -1;  // alkış VAD'yi tetiklediyse o segmentin dökümü istek sayılmaz
  clearTimeout(SES.ipucuT); canliYaz(''); SES.onceki = 'dinliyor'; isaret('uyan'); cekirdekOlay('uyan'); takipPenceresi();
}
function alkisParlama() { const g = (performance.now() - (SES.alkisT || -1e9)) / 280; return g < 1 ? (SES.alkisGuc || 0) * (1 - g) : 0; }   // çekirdek nabzına kısa sıçrama

// ---------- mikrofon aygıtı: seçim, sanal aygıtı atlama, "ses gelmiyor" uyarısı ----------
const SANAL = /steam streaming|virtual|vb-audio|cable|stereo mix|voicemeeter|ndi|obs/i;
// Masa kipi (2026-12-01): konsolda seçilen alkış mikrofonu sayfanın mikrofonuna da uygulanır. Tarayıcının aygıt kimliği
// Windows'unkinden farklıdır; eşleme ada göredir (mikEslestir). Seçim kaldırılınca yalnız bu yolla uygulanan aygıt geri alınır.
async function masaMikCoz() {
  const ad = MASA_D.mik && MASA_D.mik.ad;
  if (!ad) {
    if (MASA_D.mikBizden && SES.mikId === MASA_D.mikBizden) SES.mikId = '';
    MASA_D.mikBizden = ''; return;
  }
  try {
    const id = mikEslestir(await navigator.mediaDevices.enumerateDevices(), ad);
    if (id) { SES.mikId = MASA_D.mikBizden = id; MASA_D.mikBulundu = true; }
  } catch {}
}
async function masaMikAyarla(m) {
  const yeni = m && typeof m === 'object' ? { kimlik: String(m.kimlik || ''), ad: String(m.ad || '') } : null;
  if (MASA_D.mikVar && JSON.stringify(yeni) === JSON.stringify(MASA_D.mik)) return;
  MASA_D.mik = yeni; MASA_D.mikVar = true; MASA_D.mikBulundu = false;
  const once = SES.mikId;
  await masaMikCoz();
  if (SES.mikId !== once) mikYenidenBaslat();     // dinleme sürüyorsa yeni aygıtla; sürmüyorsa sonraki açılış kullanır
}
async function mikAkisi() {
  const temel = { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true };
  if (MASA_D.mikVar) await masaMikCoz();          // etiketler izinden önce boş olabilir; aşağıda akış açılınca yeniden denenir
  let akim;
  try { akim = await navigator.mediaDevices.getUserMedia({ audio: SES.mikId ? { ...temel, deviceId: { exact: SES.mikId } } : temel }); }
  catch (e) { if (!SES.mikId) throw e; SES.mikId = ''; sakla('maestro.mik', ''); akim = await navigator.mediaDevices.getUserMedia({ audio: temel }); }   // kayıtlı aygıt çıkarılmış
  if (MASA_D.mikVar && MASA_D.mik && MASA_D.mik.ad && !MASA_D.mikBulundu) {
    await masaMikCoz();                           // akış açıldı: etiketler artık okunur
    const simdiki = akim.getAudioTracks()[0]?.getSettings?.().deviceId;
    if (MASA_D.mikBulundu && SES.mikId && simdiki !== SES.mikId) {
      try {
        const yeni = await navigator.mediaDevices.getUserMedia({ audio: { ...temel, deviceId: { exact: SES.mikId } } });
        akim.getTracks().forEach((t) => t.stop()); akim = yeni;
      } catch { SES.mikId = ''; }                 // seçili aygıt açılamadı: varsayılan akış sürer
    }
  }
  if (!SES.mikId) {                                 // seçim yapılmamışsa: varsayılan sanal bir aygıtsa gerçek mikrofona geç
    const ad = akim.getAudioTracks()[0]?.label || '';
    if (SANAL.test(ad)) {
      const gercek = (await navigator.mediaDevices.enumerateDevices()).find((d) => d.kind === 'audioinput' && d.label && !SANAL.test(d.label) && !['default', 'communications'].includes(d.deviceId));
      if (gercek) {
        akim.getTracks().forEach((t) => t.stop());
        akim = await navigator.mediaDevices.getUserMedia({ audio: { ...temel, deviceId: { exact: gercek.deviceId } } });
        SES.mikId = gercek.deviceId; sakla('maestro.mik', gercek.deviceId);
        msj('sis', `varsayılan mikrofon sanal bir aygıttı (${ad}); “${gercek.label}” seçildi`);
      }
    }
  }
  SES.akim = akim; SES.mikAd = akim.getAudioTracks()[0]?.label || 'bilinmeyen mikrofon';
  alkisBagla(); mikListele();
  return akim;
}
async function mikListele() {
  const sec = $('aMik');
  try {
    const aygitlar = (await navigator.mediaDevices.enumerateDevices()).filter((d) => d.kind === 'audioinput' && d.label && !['default', 'communications'].includes(d.deviceId));
    sec.textContent = '';
    const o = document.createElement('option'); o.value = ''; o.textContent = aygitlar.length ? 'Tarayıcının varsayılanı' : 'Konuşma modunu bir kez açınca listelenir'; sec.append(o);
    for (const d of aygitlar) { const e = document.createElement('option'); e.value = d.deviceId; e.textContent = d.label + (SANAL.test(d.label) ? ' (sanal)' : ''); sec.append(e); }
    sec.value = aygitlar.some((d) => d.deviceId === SES.mikId) ? SES.mikId : '';
  } catch {}
  $('aMikAd').textContent = SES.mikAd ? 'Kullanılan: ' + SES.mikAd : 'Konuşma modu kapalı';
}
async function mikYenidenBaslat() {                 // aygıt değişince çalışan dinlemeyi yeni aygıtla başlat
  if (!sesAcik() || !SES.vad) return;
  try { SES.vad.pause(); await SES.vad.start(); sessizlikBekcisi(); } catch (e) { msj('sis h', 'mikrofon değiştirilemedi: ' + e.message); }
}
$('aYerel').checked = YU.acik;
$('aYerel').addEventListener('change', (e) => { YU.acik = e.target.checked; sakla('maestro.yerelUyan', e.target.checked ? '1' : '0'); yuBirak(); });
$('aBekleme').value = SES.bekleme;
$('aBekleme').addEventListener('change', (e) => { SES.bekleme = e.target.value; sakla('maestro.bekleme', SES.bekleme); });
$('aMik').addEventListener('change', (e) => { SES.mikId = e.target.value; sakla('maestro.mik', SES.mikId); mikYenidenBaslat(); });
navigator.mediaDevices?.addEventListener?.('devicechange', mikListele);
function sessizlikBekcisi() {
  // Gürültü bastırma açıkken gerçek mikrofon da sessizlikte tam sıfır verir; bu yüzden sessizlik arıza sayılmaz.
  // Yalnız şu durumda, bir kez uyarılır: mod açıldığından beri aygıttan TEK BİR örnek bile gelmediyse (sanal ya da ölü aygıt).
  clearTimeout(SES.sessizT); SES.tepe = 0;
  SES.sessizT = setTimeout(() => {
    if (!sesAcik() || SES.tepe > 0.00001) return;
    etiket('mikrofondan sinyal gelmiyor', undefined, true);
    msj('sis h', `Mikrofondan şimdiye kadar hiç sinyal gelmedi (${SES.mikAd}). Konuşmayı denediyseniz Ayarlar → Mikrofon bölümünden başka bir aygıt seçin.`);
  }, 60000);
}

const VAD_SURUM = '2';                              // static/vad/ dosyaları değişince sw.js'teki eşiyle birlikte artırılır
const betik = (src) => new Promise((tamam, hata) => { const e = document.createElement('script'); e.src = src; e.onload = tamam; e.onerror = () => hata(new Error(src + ' yüklenemedi')); document.head.append(e); });
async function konusmaAc() {
  if (sesAcik() || SES.yukleniyor || basKonusAcik()) return;   // telefonda mikrofonu yalnız basılı düğme açar
  SES.yukleniyor = true;
  const mik = $('mik');
  try {
    sesBaglami();
    if (navigator.audioSession) { try { navigator.audioSession.type = 'play-and-record'; } catch {} }
    etiket('mikrofon hazırlanıyor', undefined, true);
    if (!window.vad) { await betik('vad/ort.wasm.min.js?v=' + VAD_SURUM); await betik('vad/bundle.min.js?v=' + VAD_SURUM); }
    if (!SES.vad) {
      SES.vad = await window.vad.MicVAD.new({
        model: 'v5', baseAssetPath: '/vad/', onnxWASMBasePath: '/vad/',
        positiveSpeechThreshold: 0.5, negativeSpeechThreshold: 0.35, redemptionMs: 800, minSpeechMs: 200, preSpeechPadMs: 300,
        getStream: mikAkisi, resumeStream: mikAkisi,
        onFrameProcessed: kare, onSpeechStart: konusmaBasladi, onSpeechEnd: konusmaBitti, onVADMisfire: konusmaYanlis,
      });
    }
    if (basKonusAcik()) { SES.yukleniyor = false; sesDurum('kapali'); return etiket('çekirdek hazır'); }   // yükleme sürerken bas konuş açıldı
    await SES.vad.start();
    if (basKonusAcik()) { SES.vad.pause(); SES.yukleniyor = false; sesDurum('kapali'); return etiket('çekirdek hazır'); }
    if (!UC.acik) tokenAl().catch(() => {});        // etkin uç açıkken belirteç dinleme başlayınca alınır (boşuna harcanmaz)
    try { SES.kilit = await navigator.wakeLock?.request('screen'); } catch {}
    mik.classList.remove('hata');
    // etkin uç (2026-12-02 gece): elle açış ve masa penceresi güçlü üstlenme (yerel uyandırma), kendiliğinden açılış zayıf
    const istek = SES.ucIstek; SES.ucIstek = '';
    SES.yukleniyor = false;
    ucDurum(); ucAl(istek || 'acilis', !!istek);
    if (ucPasif()) { pasifeGec(); sessizlikBekcisi(); return; }
    isaret('uyan'); cekirdekOlay('uyan'); takipPenceresi(); sessizlikBekcisi();
  } catch (e) {
    mik.classList.add('hata'); sesDurum('kapali'); etiket('mikrofon açılamadı', undefined, true);
    msj('sis h', 'mikrofon açılamadı: ' + (e.name === 'NotAllowedError' ? 'tarayıcıda mikrofon izni verilmedi; adres çubuğundaki simgeden izin verip yeniden deneyin' : e.name === 'NotFoundError' ? 'mikrofon bulunamadı' : e.message));
  }
  SES.yukleniyor = false;
}
function konusmaKapat(neden, ucBildirme) {     // ucBildirme: teknik yeniden başlatma, etkin uç bırakılmaz
  if (!sesAcik()) return;
  clearTimeout(SES.uykuT); clearTimeout(SES.kesinT); clearTimeout(SES.sessizT); clearTimeout(SES.gonderT); SES.birikim = ''; yuBirak();
  try { SES.vad && SES.vad.pause(); } catch {}
  alkisCoz();
  SES.mikAd = ''; $('aMikAd').textContent = 'Konuşma modu kapalı';
  sttKapat(); SES.konusma = false; SES.halka = []; mikSeviye = 0;
  try { SES.kilit && SES.kilit.release(); } catch {} SES.kilit = null;
  pencereGoster(0); canliYaz(''); isaret('uyku');
  sesDurum('kapali'); etiket('çekirdek hazır');
  if (!ucBildirme) ucDurum();                    // etkin uçsa panel dinlemeyi önceki uca düşürür (2026-12-02 gece)
  if (neden) msj('sis', neden);
}
// Elle açıp kapatma tercihi hatırlanır: kapatılmadıkça uygulama her açılışta dinlemeye başlar ("Her zaman dinle").
const MIK_DENETIMLER = 'button,a,select,input,textarea,label,[role="button"]';
function mikDugme() {
  if (basKonusAcik()) {
    if (document.documentElement.dataset.gorunum === 'odak') $('odakAc').click();   // konuşma düğmesi sohbet görünümündedir
    BASKONUS.kur?.ipucu('Konuşmak için alttaki düğmeye basılı tutun');
    return;
  }
  if (SUREKLI.dokunBekle?.()) return;            // açık mikrofon isteği bekleyen ilk etkileşimi de karşılar
  if (sesAcik() && ucPasif()) { ucAl('dugme'); return; }   // etkin uç başka yerde: dinleme buraya gelir (2026-12-02 gece)
  if (sesAcik()) { sakla('maestro.sesKapali', '1'); ucBirak('dugme'); konusmaKapat(); }
  else { sakla('maestro.sesKapali', '0'); SES.ucIstek = 'dugme'; konusmaAc(); }
}
$('mik').addEventListener('click', (e) => { if (!basKonusAcik() || !e.isTrusted) mikDugme(); });   // bas konuşta düğmenin olayları bas-konus.js'te
$('sahne').addEventListener('click', (e) => {
  if (e.target.closest(MIK_DENETIMLER)) return;
  mikDugme();
});
for (const [id, alan] of [['aUyan', 'uyandirma'], ['aIsaret', 'isaret']]) {
  $(id).checked = SES[alan];
  $(id).addEventListener('change', (e) => { SES[alan] = e.target.checked; sakla('maestro.' + alan, e.target.checked ? '1' : '0'); if (SES.durum === 'uyku') sesDurum('uyku'); });
}
$('aAlkis').checked = ALKIS.acik;
$('aAlkis').addEventListener('change', (e) => { ALKIS.acik = e.target.checked; sakla('maestro.alkis', e.target.checked ? '1' : '0'); ALKIS.alg.sifirla(); });
$('aAlkisH').value = ALKIS.hassasiyet; $('aAlkisHD').textContent = ALKIS.hassasiyet;
$('aAlkisH').addEventListener('input', (e) => { ALKIS.hassasiyet = ALKIS.alg.ayar.hassasiyet = +e.target.value; $('aAlkisHD').textContent = e.target.value; sakla('maestro.alkisH', e.target.value); });
document.addEventListener('visibilitychange', async () => {
  clearTimeout(SES.gizliT);
  if (document.hidden) { if (sesAcik() && !SUREKLI.acik) SES.gizliT = setTimeout(() => konusmaKapat('sekme arka planda kaldığı için mikrofon kapandı'), 90000); }
  else {
    if (sesAcik() && !SES.kilit) { try { SES.kilit = await navigator.wakeLock?.request('screen'); } catch {} }
    surekliDenetle();                            // telefon arka planda mikrofonu durdurmuş olabilir: geri gelince canlandır
  }
});
// ---------- Her zaman dinle: uygulama açılınca mikrofon kendiliğinden açılır, elle kapatılana kadar açık kalır ----------
const SUREKLI = { acik: sakla('maestro.surekli') !== '0', dokunBekle: null, denetT: null };
let masaMikEl = false;                            // masa kipi (2026-12-01): mikrofon el işaretiyle kapatıldı; "her zaman dinle" yeniden açmaz
const surekliIstiyor = () => !basKonusAcik() && SUREKLI.acik && sakla('maestro.sesKapali') !== '1' && !masaMikEl;
async function yenidenKur() {                     // askıda kalmış ses bağlamını bırakıp sıfırdan başlat
  if (sesAcik()) konusmaKapat(undefined, true);
  try { SES.vad && SES.vad.destroy && SES.vad.destroy(); } catch {}
  SES.vad = null;
  await konusmaAc();
}
function dokunBekle() {                           // tarayıcı, dokunuş olmadan ses başlatmaya izin vermedi
  if (SUREKLI.dokunBekle) return;
  if (!sesAcik()) etiket('dinlemek için bir kez dokunun', undefined, true);
  const baslat = (e) => {
    // Yazı alanına dokunuş etkileşimdir: yalnız ses bağlamının kilidini açar, mikrofonu açmaz (6ae7093).
    if (e && e.target.closest?.('input,textarea,select')) sesBaglami();
    // Sahnenin ve mikrofon düğmelerinin kendi click dinleyicileri var.
    if (e && e.target.closest?.(MIK_DENETIMLER + ',#sahne')) return;
    removeEventListener('pointerdown', baslat, true); removeEventListener('keydown', baslat, true);
    SUREKLI.dokunBekle = null;
    if (!surekliIstiyor()) return false;
    yenidenKur();
    return true;
  };
  SUREKLI.dokunBekle = baslat;
  addEventListener('pointerdown', baslat, true); addEventListener('keydown', baslat, true);
}
async function surekliBaslat() {
  if (!surekliIstiyor() || sesAcik() || SES.yukleniyor) return;
  let izin = 'bilinmiyor';
  try { izin = (await navigator.permissions.query({ name: 'microphone' })).state; } catch {}
  if (izin === 'denied') return;
  if (izin !== 'granted') return dokunBekle();    // izin penceresi kendiliğinden açılmasın: ilk dokunuşta sorulur
  await konusmaAc();
  surekliDenetle();
}
function surekliDenetle() {                       // mod açık görünüyor ama mikrofondan kare akmıyorsa düzelt
  clearTimeout(SUREKLI.denetT);
  if (!surekliIstiyor() || document.hidden) return;
  const once = SES.kareSay || 0;
  SUREKLI.denetT = setTimeout(async () => {
    if (!surekliIstiyor() || document.hidden || SES.yukleniyor) return;
    if (!sesAcik()) return surekliBaslat();
    if ((SES.kareSay || 0) > once) return;        // akıyor: sorun yok
    if (navigator.userActivation && !navigator.userActivation.hasBeenActive) return dokunBekle();
    await yenidenKur();
    const sonra = SES.kareSay || 0;
    setTimeout(() => { if (sesAcik() && (SES.kareSay || 0) === sonra) dokunBekle(); }, 2500);
  }, 2500);
}
$('aSurekli').checked = SUREKLI.acik;
$('aSurekli').addEventListener('change', (e) => {
  SUREKLI.acik = e.target.checked; sakla('maestro.surekli', e.target.checked ? '1' : '0');
  if (SUREKLI.acik) { sakla('maestro.sesKapali', '0'); surekliBaslat(); }
});
// ---------- bas konuş (bas-konus.js; telefon ve tablet) ----------
function yaziyaKoy(metin) {                       // gönderilemeyen ya da yarım kalan söz: kullanıcı düzeltip gönderir
  yazi.value = (yazi.value.trim() ? yazi.value.trimEnd() + ' ' : '') + metin;
  yazi.dispatchEvent(new Event('input'));
}
// Gönderilen söz, yazılı iletideki gibi balonunu hemen çizer ve cid ile gider. Yankısı gelmezse (soket uykuda ölmüş, kuyruk dolu, uç
// değişmiş) balon kalkar ve söz yazı kutusuna döner.
function basKonusGeri(cid, not) {                 // BASKONUS.giden: cid → süre (her sözün kendi süresi vardır; ikinci söz birincininkini iptal etmez)
  const y = BEKLEYEN.get(cid);
  clearTimeout(BASKONUS.giden.get(cid)); BASKONUS.giden.delete(cid);
  if (!y || y.balon.classList.contains('sirada')) return false;   // yankılandı ya da panel sırada dedi
  BEKLEYEN.delete(cid); DUR.birak(cid); y.balon.remove(); yaziyaKoy(y.metin);
  BASKONUS.donen.set(cid, y.metin);
  if (not) kapiNot(not);
  if (!mesgul && !calan && !sesKuyruk.length) bosaDon();
  return true;
}
function basKonusUlasmis(cid) {                     // kutuya dönen sözün yankısı geç geldi: ikinci kez gönderilmesin
  const metin = BASKONUS.donen.get(cid); BASKONUS.donen.delete(cid);
  if (yazi.value.includes(metin)) { yazi.value = yazi.value.replace(metin, () => '').trim(); yazi.dispatchEvent(new Event('input')); }
  kapiNot('Sözünüz ulaşmış');
}
// Basınca bu sayfa etkin uç olur (yanıtın sesi telefondan çıksın); yanıt bitip 8 sn geçince dinleme önceki cihaza döner:
// telefon cepteyken evdeki cihaz "Maestro" sözünü yine duyar. Panel, telefon araya girmeden önceki sırayı geri kurar (panel.py uc_telefon).
function basKonusIzle() {
  clearTimeout(BASKONUS.ucT);
  BASKONUS.ucT = setTimeout(() => {
    if (BASKONUS.kur.suruyor() || mesgul || calan || sesKuyruk.length) BASKONUS.sonAn = performance.now();
    if (performance.now() - BASKONUS.sonAn < 8000) return basKonusIzle();
    if (BASKONUS.uc) { BASKONUS.uc = false; if (!ucDinleyebilir()) ucYolla({ islem: 'durum', dinleyebilir: false, neden: 'telefon' }); }
    try { BASKONUS.kilit && BASKONUS.kilit.release(); } catch {} BASKONUS.kilit = null;
  }, 1000);
}
function basKonusYaz() {
  if (basKonusAcik()) document.documentElement.dataset.basKonus = '1'; else delete document.documentElement.dataset.basKonus;
  const m = $('mik'), ad = basKonusAcik() ? 'Bas konuş: basılı tutup konuşun, bırakınca gönderilir' : 'Konuşma modu';
  m.setAttribute('aria-label', ad); m.title = basKonusAcik() ? ad : 'Konuşma modu: aç, sonra “Maestro” diye seslen';
}
if (DOKUNMATIK) {
  BASKONUS.kur = basKonusKur({
    dugme: $('mik'), panel: $('bkPanel'), acik: basKonusAcik, token: sttToken, mikId: () => SES.mikId, yaziyaKoy,
    engel: () => (ws && ws.readyState === 1 ? '' : 'Bağlantı yok; yeniden bağlanınca deneyin'),
    basla: () => { BASKONUS.kesildi = false; if (uzakKapi()) uzakKes('soz'); sesKesildiyse('yeni_soz'); sesBaglami(); },   // Maestro hemen susar: mikrofona karışmasın
    basili: () => {
      BASKONUS.uc = true; ucAl('telefon'); BASKONUS.sonAn = performance.now(); basKonusIzle();
      if (!BASKONUS.kilit) navigator.wakeLock?.request('screen').then((k) => { BASKONUS.kilit = k; }).catch(() => {});
    },
    bitti: () => { if (BASKONUS.uc) { BASKONUS.sonAn = performance.now(); basKonusIzle(); } },
    gonder: async (metin, bas, bit) => {
      SES.birikimBas = bas; SES.sozBit = bit; BASKONUS.sonAn = performance.now();
      sesBaglami(); isaret('gonder');
      const { cid, balon } = yerelBalon(metin, null, EKLER.length > 0);
      if (await eklerleGonder(metin, true, '', null, null, { basKonus: true, cid })) {
        BASKONUS.giden.set(cid, setTimeout(() => basKonusGeri(cid, 'Sözünüz ulaşmadı; yazı kutusunda'), YANIT_BEKLE_MS));   // ancak sokete yazıldıktan sonra: ek yüklenirken kopan bağlantı sözü ikilemez
        return true;
      }
      BEKLEYEN.delete(cid); balon.remove();
      return false;                               // söz gitmedi: modül yazı kutusuna koyar ve söyler
    },
  });
  addEventListener('pointerup', () => { if (ac && ac.state !== 'running') sesBaglami(); }, true);   // iOS sesi parmak kalkınca açar: yanıt duyulsun
  $('aBasKonusSatir').hidden = false; $('aBasKonus').checked = basKonusAcik();
  $('aBasKonus').addEventListener('change', (e) => {
    sakla('maestro.basKonus', e.target.checked ? '1' : '0'); basKonusYaz();
    if (basKonusAcik()) konusmaKapat(); else { BASKONUS.kur.vazgec(); surekliBaslat(); }
  });
  basKonusYaz();
  // Düğmeye dokununca yazı kutusu odağını yitirmez: klavye kapanıp yerleşim kaydığı için dokunuş boşa gitmesin.
  document.querySelectorAll('#gonder,#dur').forEach((d) => d.addEventListener('mousedown', (e) => e.preventDefault()));
}
if (TELEFON) yazi.enterKeyHint = 'enter';
if (MASA) { /* masa: dinleme pencere açılınca başlar (tercih ve izin penceresi yok); masaBaslat() dosyanın sonunda */ }
else if (location.hash === '#konus') { SES.gunluk = true; konusmaAc(); }
else if (location.hash === '#surekli') { SES.gunluk = true; surekliBaslat(); }   // sınama: günlükle
else setTimeout(surekliBaslat, 600);   // sınama: sayfa açılır açılmaz konuşma modu + konsol günlüğü

document.addEventListener('visibilitychange', () => { if (!document.hidden) document.title = 'Maestro'; });

// ---------- uygulama (PWA): yükleme, bildirimler, rozet ----------
const UYG = { kayit: null, istem: null };
document.addEventListener('visibilitychange', () => {
  if (ws && ws.readyState === 1) ws.send(JSON.stringify({ t: 'gorunur', v: !document.hidden }));
  if (!document.hidden && navigator.clearAppBadge) navigator.clearAppBadge().catch(() => {});
});
const yuklu = () => matchMedia('(display-mode: standalone)').matches || navigator.standalone === true;
function yukleGoster() {
  const d = $('aYukle'), n = $('aYukleNot');
  if (yuklu()) { d.hidden = true; n.textContent = 'Uygulama olarak çalışıyor.'; }
  else if (UYG.istem) { d.hidden = false; n.textContent = 'Kendi penceresi ve simgesiyle açılır.'; }
  else { d.hidden = true; n.textContent = /iphone|ipad/i.test(navigator.userAgent) ? 'iPhone: Paylaş düğmesi → “Ana Ekrana Ekle”.' : 'Tarayıcı menüsünden “Uygulamayı yükle” ya da “Ana ekrana ekle”.'; }
}
addEventListener('beforeinstallprompt', (e) => { e.preventDefault(); UYG.istem = e; yukleGoster(); });
addEventListener('appinstalled', () => { UYG.istem = null; yukleGoster(); msj('sis', 'Maestro uygulama olarak yüklendi'); });
$('aYukle').addEventListener('click', async () => { if (!UYG.istem) return; UYG.istem.prompt(); await UYG.istem.userChoice; UYG.istem = null; yukleGoster(); });
const b64url = (x) => Uint8Array.from(atob(x.replace(/-/g, '+').replace(/_/g, '/').padEnd(Math.ceil(x.length / 4) * 4, '=')), (c) => c.charCodeAt(0));
async function bildirimDurum() {
  const kutu = $('aBildirim'), n = $('aBildirimNot'), dene = $('aBildirimDene');
  if (!UYG.kayit || !('PushManager' in window)) { kutu.disabled = true; n.textContent = /iphone|ipad/i.test(navigator.userAgent) ? 'iPhone’da önce uygulamayı Ana Ekrana ekleyin.' : 'Bu tarayıcı bildirimi desteklemiyor.'; return; }
  const abone = await UYG.kayit.pushManager.getSubscription();
  kutu.checked = !!abone && Notification.permission === 'granted'; dene.hidden = !kutu.checked;
  n.textContent = Notification.permission === 'denied' ? 'Tarayıcı ayarlarından bildirim izni kapatılmış.' : 'Uygulama kapalıyken yanıtlar ve onay istekleri bildirilir.';
}
$('aBildirim').addEventListener('change', async (e) => {
  try {
    if (e.target.checked) {
      if ((await Notification.requestPermission()) !== 'granted') throw new Error('izin verilmedi');
      const { anahtar } = await (await fetch('api/push-anahtar', { cache: 'no-store' })).json();
      const abone = await UYG.kayit.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: b64url(anahtar) });
      await fetch('api/push-abone', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(abone) });
    } else {
      const abone = await UYG.kayit.pushManager.getSubscription();
      if (abone) { await fetch('api/push-sil', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(abone) }); await abone.unsubscribe(); }
    }
  } catch (err) { msj('sis h', 'bildirim ayarı değişmedi: ' + err.message); }
  bildirimDurum();
});
$('aBildirimDene').addEventListener('click', async () => {
  const j = await (await fetch('api/push-dene', { method: 'POST' })).json();
  $('aBildirimNot').textContent = j.gonderilen ? `Deneme bildirimi ${j.gonderilen} cihaza gönderildi.` : 'Gönderilemedi; kayıtlı cihaz yok.';
});
if (MASA) { /* masa: servis çalışanı (/sw.js), bildirim ve yükleme yok; /sw.js ve /api/push-* tünelden açılmaz */ }
else if ('serviceWorker' in navigator) navigator.serviceWorker.register('/sw.js').then((r) => { UYG.kayit = r; bildirimDurum(); }).catch(() => bildirimDurum());
else bildirimDurum();
if (!MASA) yukleGoster();

// ---------- masa kipi (?masa=1): PC'deki saydam pencere (Aşama 7.4) ----------
// Pencere (ajan/masa, WebView2) bu sayfayı tepsi vekilinin önekli adresinden açar; istekler merkezin masa tünelinden panele
// gider ve panel bağlantıyı "masa" sayar (ajanın kimliğiyle). Masada yalnız çekirdek, altyazı (duyulan + söylenen), bekleyen
// onay kartı ve durum işaretleri görünür; sohbet geçmişi, ayarlar, ekler, bildirimler, pencereler, posta ve ajan görünümü
// YOKTUR (o uçlar tünelde 404). Sunucu masaya yalnız izinli olayları yollar ve yalnız izinli iletileri kabul eder.
// Onay: sıradan kart sesle (“onaylıyorum”, kart sesle okunduktan ve Maestro'nun sesi bittikten sonra) ya da Onayla düğmesiyle;
// posta gönderimi (izin kartı ya da maestro-mail taslağı, kimliği "posta:<tid>") de sesle ve elle onaylanır (sahibin
// 2026-11-30 kararı): alıcı, gönderen kutu ve konu sesle eksiksiz okunduktan sonra posta sözlüğüyle, Onayla daha uzun kapalı
// (sunucunun bekle_ms'i); taslağın gövdesinden yalnız kısa düz metin parçası görünür (HTML hiçbir zaman, metin textContent ile).
// Sunucu kapatma anahtarıyla (MAESTRO_MASA_POSTA=0) postayı masaya kapatabilir: o zaman kartta Onayla yoktur.
// "Her zaman sor" kartları masadan onaylanamaz (yalnız Reddet). Karar sunucuda verilir (panel.py, masa.py).
// MASA-SAF-BAS (saf işlevler; tarayıcıya bağımlı değil, node'da sınanır: sunucu/posta/masa_sayfa.test.mjs; Python karşılığı
// sunucu/pi/panel/masa.py, ortak örnekler sunucu/posta/masa_ornekleri.json)
const MASA_TR_ASCII = { 'ç': 'c', 'ğ': 'g', 'ı': 'i', 'ö': 'o', 'ş': 's', 'ü': 'u', 'â': 'a', 'î': 'i', 'û': 'u' };
function sozDuzle(s) {                          // masa.soz_duzle ile birebir: NFC, Türkçe büyük/küçük harf, ASCII, noktalama boşluk
  s = String(s ?? '').normalize('NFC').replace(/I/g, 'ı').replace(/İ/g, 'i').toLowerCase().replace(/̇/g, '');
  s = s.replace(/[çğıöşüâîû]/g, (c) => MASA_TR_ASCII[c]).replace(/[^\p{L}\p{N}]+/gu, ' ');
  return s.split(' ').filter(Boolean).join(' ');
}
function sozEslesir(soz, sozluk) {              // düzlenmiş söz sözlükteki bir girdiye TAM eşit mi (fazla sözcük ya da olumsuz ek olmaz)
  const d = sozDuzle(soz);
  return !!d && (sozluk || []).some((x) => sozDuzle(x) === d);
}
function yankiVar(bas, bit, araliklar, kuyruk) { // masa.yanki_var: söz Maestro'nun sesinin çaldığı aralıkla (kuyruk dahil) örtüşüyor mu
  const sayi = (x) => typeof x === 'number' && Number.isFinite(x) && x >= 0 && x < 1e12;
  if (!sayi(bas) || !sayi(bit) || bit < bas) return true;
  for (const [b, e] of araliklar || []) if (bas <= (e == null ? Infinity : e + kuyruk) && bit >= b) return true;
  return false;
}
// Aşama 8.3 yerel sözleri ("bilgisayarı bırak", "kamera ile kontrolü aç/kapat"): masa.komut_duzle / komut_eslesir / komut_bul
// ile birebir. Söz listeleri burada YOK: tek kaynak masa.py (masa_durum.komut_sozleri). Baştaki/sondaki hitap ve nezaket birer
// kez atılır, sonra TAM eşitlik (cümlenin içinde geçmesi yetmez).
const MASA_HITAP = ['hey maestro', 'maestro', 'mayestro', 'maistro', 'mastro'], MASA_NEZAKET = ['lutfen'];
const MASA_DOLGU = ['hadi', 'haydi', 'tamam', 'peki', 'simdi', 'artik', 'bakalim', 'o zaman', 'ana pc de', 'ana pcde', 'ana pc den', 'bu bilgisayarda', 'bilgisayarda', 'pcde', 'pc de'];   // masa.DOLGULAR ile aynı
// Sondaki rica eki yalın emre iner ("açar mısın" → "aç"); masa.EYLEM_KUYRUKLARI ile aynı olmalı.
const MASA_KUYRUK = [['acabilir misin', 'ac'], ['acar misin', 'ac'], ['acarmisin', 'ac'], ['acsana', 'ac'], ['acalim', 'ac'], ['kapatabilir misin', 'kapat'], ['kapatir misin', 'kapat'], ['kapatirmisin', 'kapat'], ['kapatsana', 'kapat'], ['kapatalim', 'kapat'], ['birakabilir misin', 'birak'], ['birakir misin', 'birak'], ['birakirmisin', 'birak'], ['biraksana', 'birak'], ['verir misin', 'ver'], ['verirmisin', 'ver'], ['acabilir misiniz', 'ac'], ['acar misiniz', 'ac'], ['acin', 'ac'], ['aciver', 'ac'], ['kapatabilir misiniz', 'kapat'], ['kapatir misiniz', 'kapat'], ['kapatin', 'kapat'], ['kapativer', 'kapat'], ['birakabilir misiniz', 'birak'], ['birakir misiniz', 'birak'], ['birakin', 'birak'], ['birakiver', 'birak']];
function kenarAt(k, adaylar, bastan) {
  for (const a of [...adaylar].sort((x, y) => y.split(' ').length - x.split(' ').length)) {
    const p = a.split(' ');
    if (k.length > p.length && (bastan ? k.slice(0, p.length) : k.slice(-p.length)).join(' ') === p.join(' ')) return [bastan ? k.slice(p.length) : k.slice(0, -p.length), true];
  }
  return [k, false];
}
function komutDuzle(s) {
  let k = sozDuzle(s).split(' ').filter(Boolean);
  for (const bastan of [true, false]) {
    let kalan = [MASA_HITAP, MASA_NEZAKET, MASA_DOLGU], degisti = true;
    while (degisti && kalan.length) {
      degisti = false;
      for (const grup of [...kalan]) { const [y, at] = kenarAt(k, grup, bastan); k = y; if (at) { kalan = kalan.filter((g) => g !== grup); degisti = true; } }
    }
  }
  for (const [kalip, yalin] of MASA_KUYRUK) {
    const p = kalip.split(' ');
    if (k.length > p.length && k.slice(-p.length).join(' ') === kalip) { k = k.slice(0, -p.length).concat(yalin); break; }
  }
  return k.join(' ');
}
function komutEslesir(soz, sozluk) { const d = komutDuzle(soz); return !!d && (sozluk || []).some((x) => komutDuzle(x) === d); }
function komutBul(soz, komutlar) {              // "birak" | "kamera_ac" | "kamera_kapat" | "el_dur" | null (masa.KOMUT_SIRASI)
  for (const ad of ['birak', 'kamera_ac', 'kamera_kapat', 'el_dur']) if (komutEslesir(soz, (komutlar || {})[ad])) return ad;
  return null;
}
// Konsolda seçilen alkış mikrofonunun (2026-12-01; Windows aygıt adı) tarayıcıdaki karşılığı: enumerateDevices listesinden
// etiketi ada uyan audioinput'un deviceId'si ('' = uyan yok, tarayıcının varsayılanı). Chromium USB aygıtın etiketine
// " (vvvv:pppp)" ekler; 'default' ve 'communications' sözde aygıtları atlanır. Önce tam eşitlik, sonra eksiz, sonra harf duyarsız.
function mikEslestir(aygitlar, ad) {
  const hedef = String(ad ?? '').trim();
  if (!hedef || !Array.isArray(aygitlar)) return '';
  const gercek = aygitlar.filter((d) => d && d.kind === 'audioinput' && d.label && !['default', 'communications'].includes(d.deviceId));
  const yalin = (l) => String(l).replace(/\s*\([0-9a-f]{4}:[0-9a-f]{4}\)\s*$/i, '').trim();
  const d = gercek.find((x) => x.label.trim() === hedef) || gercek.find((x) => yalin(x.label) === hedef)
    || gercek.find((x) => yalin(x.label).toLocaleLowerCase('tr') === hedef.toLocaleLowerCase('tr'));
  return d ? d.deviceId : '';
}
// MASA-SAF-SON
// ARAYA-SAF-BAS (saf: tarayıcıya ve sayfa durumuna dokunmaz, MASA-SAF'taki sozDuzle'yi kullanır; node'da sınanır:
// sunucu/posta/araya_sayfa.test.mjs; sınıflamanın Python karşılığı masa.araya_sinifla, ortak örnekler araya_ornekleri.json)
function arayaParcala(k, ogeler) {               // sözcük dizisi listedeki (çok sözcüklü olabilen) öğelere bütünüyle bölünüyor mu
  const duz = [...new Set((ogeler || []).map((x) => sozDuzle(x)).filter(Boolean))].map((x) => x.split(' ')).sort((a, b) => b.length - a.length);
  const sonuc = []; let i = 0;
  while (i < k.length) {
    const o = duz.find((p) => p.every((w, j) => k[i + j] === w));
    if (!o) return null;
    sonuc.push(o.join(' ')); i += o.length;
  }
  return sonuc;
}
function arayaIcerir(k, oge) {
  const o = sozDuzle(oge).split(' ').filter(Boolean);
  for (let i = 0; o.length && i + o.length <= k.length; i++) if (o.every((w, j) => k[i + j] === w)) return true;
  return false;
}
function arayaSinifla(metin, soru, yanit, a) {   // masa.araya_sinifla ile birebir: kes | cevap | geri_bildirim | yanki | belirsiz | bos
  const k = sozDuzle(metin).split(' ').filter(Boolean);
  if (!k.length) return 'bos';
  const y = new Set(sozDuzle(yanit || '').split(' ').filter(Boolean));
  const yanki = y.size > 0 && k.filter((w) => y.has(w)).length / k.length >= a.sure.yanki_oran;
  const hitap = (a.hitap || []).map((h) => sozDuzle(h).split(' ').filter(Boolean)).filter((h) => h.length);
  if (hitap.some((h) => arayaIcerir(k, h.join(' ')))) return hitap.some((h) => h.every((w) => y.has(w))) && yanki ? 'yanki' : 'kes';
  if (yanki && k.length >= 2) return 'yanki';
  if (soru && k.length <= 3 && arayaParcala(k, a.cevap) !== null) return 'cevap';
  for (const s of a.kesme || []) if (arayaIcerir(k, s) && !sozDuzle(s).split(' ').every((w) => y.has(w))) return 'kes';
  const p = arayaParcala(k, a.geri_bildirim);
  if (p !== null && k.length <= 3 && p.length <= 2) {
    const sozcuksuz = new Set((a.sozcuksuz || []).map((x) => sozDuzle(x)));
    return p.length === 2 && p[0] === p[1] && !sozcuksuz.has(p[0]) ? 'kes' : 'geri_bildirim';
  }
  if (yanki) return 'yanki';
  return k.length >= 2 ? 'kes' : 'belirsiz';
}
function arayaDurdurur(metin, yanit, a) {       // ilk korumada da kesen söz: açık durdurma sözü ya da hitap (o anki yanıtta geçmiyorsa)
  const k = sozDuzle(metin).split(' ').filter(Boolean);
  const y = new Set(sozDuzle(yanit || '').split(' ').filter(Boolean));
  return [...(a.durdur || []), ...(a.hitap || [])].some((s) => arayaIcerir(k, s) && !sozDuzle(s).split(' ').every((w) => y.has(w)));
}
// Mikrofon kapısı (2026-12-02; tek etkin ses ucu): başka bir uçta (televizyonda) Maestro'nun sesi çalarken duyulan söz. Python
// karşılığı masa.kapi_sinifla / masa.yanki_sozu_mu, ortak örnekler sunucu/posta/kapi_ornekleri.json (kapi_sayfa.test.mjs).
function kapiSinifla(metin, soru, yanit, a) {    // yalniz_dur | kes | cevap | yanki | bos
  const k = sozDuzle(metin).split(' ').filter(Boolean);
  if (!k.length) return 'bos';
  const y = new Set(sozDuzle(yanit || '').split(' ').filter(Boolean));
  const ogeler = [...(a.durdur || []), ...(a.hitap || [])];
  if (soru && k.length <= 3 && arayaParcala(k, a.cevap) !== null) return 'cevap';   // 2026-12-02 akşam: "tamam" hem durdurur hem cevaptır
  if (ogeler.some((s) => arayaIcerir(k, s) && !sozDuzle(s).split(' ').every((w) => y.has(w)))) {
    return arayaParcala(k, [...ogeler, ...(a.kesme || []), 'lütfen']) !== null ? 'yalniz_dur' : 'kes';
  }
  return 'yanki';
}
function yankiSozu(metin, yanit, soru, a) {      // içerik süzgeci: söz son seslendirilen metinle yüksek oranda örtüşüyor mu
  const s = a.yanki_suzgec || { en_az: 2, tek_oran: 0.7, ikili_oran: 0.5 };
  const k = sozDuzle(metin).split(' ').filter(Boolean), ys = sozDuzle(yanit || '').split(' ').filter(Boolean);
  const y = new Set(ys);
  if ([...(a.durdur || []), ...(a.hitap || [])].some((o) => arayaIcerir(k, o) && !sozDuzle(o).split(' ').every((w) => y.has(w)))) return false;
  if (soru && k.length <= 3 && arayaParcala(k, a.cevap) !== null) return false;
  // masa.yanki_sozu_mu (2026-12-02 ikinci sınama, Y2): sözcüklerle ya da birimlerle ("Saat 15.20" = "Saat üç yirmi iki")
  return yankiOrtusur(k, ys, s) || yankiOrtusur(kapiBirimler(metin).map((b) => b[0]), kapiBirimler(yanit || '').map((b) => b[0]), s);
}
function yankiOrtusur(k, ys, s) {
  if (k.length < Math.max(2, s.en_az | 0) || !ys.length) return false;
  const y = new Set(ys);
  const tek = k.filter((w) => y.has(w)).length / k.length;
  const yi = new Set(ys.slice(1).map((w, i) => ys[i] + ' ' + w));
  const ik = k.slice(1).map((w, i) => k[i] + ' ' + w);
  const oran = ik.filter((p) => yi.has(p)).length / ik.length;
  return k.length === 2 ? tek === 1 && oran === 1 : tek >= s.tek_oran && oran >= s.ikili_oran;
}
// Kapının içerik kipi (2026-12-02 akşam): tanınan söz çoğu zaman karışımdır (televizyondan gelen Maestro sözcükleri + odadaki
// konuşma). Maestro'nun son metniyle sıra korumalı, bulanık hizalanan sözcükler çıkarılır; kalan anlamlıysa sahibin sözüdür.
// Python karşılığı masa.kapi_ayir / masa.kapi_karar (kapi_ornekleri.json "karar").
const KAPI_SAYI = new Set(['sifir', 'bir', 'iki', 'uc', 'dort', 'bes', 'alti', 'yedi', 'sekiz', 'dokuz', 'on', 'yirmi', 'otuz', 'kirk',
  'elli', 'altmis', 'yetmis', 'seksen', 'doksan', 'yuz', 'bin', 'milyon', 'milyar', 'bucuk', 'yuzde', 'virgul', 'nokta']);
function sozOzgun(s) {                           // masa.soz_duzle_ozgun: sozDuzle ile sözcük sözcük hizalı özgün sözcükler
  return String(s ?? '').normalize('NFC').replace(/̇/g, '').replace(/[^\p{L}\p{N}]+/gu, ' ').split(' ').filter(Boolean);
}
function kapiBirimler(metin) {                   // [[düzlenmiş, [özgün…]]]; art arda sayılar tek birim ('#')
  const oz = sozOzgun(metin), d = sozDuzle(metin).split(' ').filter(Boolean), l = [];
  for (let i = 0; i < Math.min(d.length, oz.length); i++) {
    let x = d[i];
    if (/^\d+$/.test(x) || KAPI_SAYI.has(x)) {
      if (l.length && l[l.length - 1][0] === '#') { l[l.length - 1][1].push(oz[i]); continue; }
      x = '#';
    }
    l.push([x, [oz[i]]]);
  }
  return l;
}
function kapiBirFark(a, b) {
  if (Math.abs(a.length - b.length) > 1) return false;
  let i = 0;
  while (i < Math.min(a.length, b.length) && a[i] === b[i]) i++;
  if (a.length === b.length) return a.slice(i + 1) === b.slice(i + 1);
  return a.length > b.length ? a.slice(i + 1) === b.slice(i) : a.slice(i) === b.slice(i + 1);
}
function kapiBenzer(a, b) {                      // masa._kapi_benzer: en çok 3 harflik sözcük yalnız kendisine eşit (Y1: "bu" ≠ "buraya")
  if (a === b) return true;
  if (a === '#' || b === '#') return false;
  const k = Math.min(a.length, b.length);
  if (k <= 3) return false;
  let p = 0;
  while (p < k && a[p] === b[p]) p++;
  return p >= Math.min(4, k) || (k >= 4 && kapiBirFark(a, b));
}
function yanitBirimleri(yanit) {                 // masa._yanit_birimleri: cümleler ayrı birimlenir; [birimler, cümle sonu konumları]
  const y = [], sonlar = new Set();
  for (const c of String(yanit ?? '').split(/(?<=[.!?…])\s+/)) {
    const b = kapiBirimler(c).map((x) => x[0]);
    if (b.length) { y.push(...b); sonlar.add(y.length - 1); }
  }
  return [y, sonlar];
}
function kapiAyir(metin, yanit) {                // [birimler, 0 kaldı | 1 tek eşleşme (çoğu eşleşti) | 2 art arda eşleşme]
  const u = kapiBirimler(metin), y = yanitBirimleri(yanit)[0], n = u.length, m = y.length;
  if (!n || !m) return [u, u.map(() => 0), u.map(() => -1), u.map(() => false)];
  const L = Array.from({ length: n + 1 }, () => new Array(m + 1).fill(0));
  for (let i = n - 1; i >= 0; i--) for (let j = m - 1; j >= 0; j--) L[i][j] = kapiBenzer(u[i][0], y[j]) ? L[i + 1][j + 1] + 1 : Math.max(L[i + 1][j], L[i][j + 1]);
  const es = new Array(n).fill(-1);
  let i = 0, j = 0;
  while (i < n && j < m) {
    if (kapiBenzer(u[i][0], y[j]) && L[i][j] === L[i + 1][j + 1] + 1) { es[i] = j; i++; j++; }
    else if (L[i + 1][j] >= L[i][j + 1]) i++;
    else j++;
  }
  const cok = es.filter((x) => x >= 0).length * 2 >= n;
  return [u, es.map((x, q) => x < 0 ? 0 : ((q > 0 && es[q - 1] >= 0 && es[q - 1] === x - 1) || (q + 1 < n && es[q + 1] >= 0 && es[q + 1] === x + 1)) ? 2 : cok ? 1 : 0), es,
    es.map((x, q) => x >= 0 && u[q][0] === y[x])];
}
// masa.yanki_maskesi (2026-12-02 sınaması, H2): tur metninden yalnız yankıya gerçekten benzeyen diziler çıkar: art arda en az
// 4 birim hizalanan KESİNTİSİZ dizi ve ya sözün başında (önünde yalnız mırıltı) ya da diziler sözün en az %60'ını kaplıyor.
// Şüphede silinmez ("bu gece", "şu an" sahibin sözünde kalır).
function kapiMaske(u, es, onemsiz, enAz = 4, kaplama = 0.6, cumleSonu = null, tam = null) {
  const n = u.length, diziler = [];
  for (let i = 0; i < n;) {
    if (es[i] < 0) { i++; continue; }
    let j = i, esle = 1;
    for (;;) {                                     // tek tanıma hatası: arada bir birim değişmiş/eklenmiş, Maestro'da bir birim yutulmuş
      const k = j + 1 < n && es[j + 1] >= 0 ? j + 1 : j + 2;
      const atlama = k < n && es[k] >= 0 && k - j + es[k] - es[j] > 2;   // atlamalı adım yalnız iki yanı tam eşleşenler arasında
      if (k < n && es[k] >= 0 && es[k] - es[j] > 0 && es[k] - es[j] <= 2 && (!atlama || !tam || (tam[j] && tam[k]))) { j = k; esle++; } else break;
    }
    if (esle >= enAz && (!cumleSonu || cumleSonu.has(es[j]) || cumleSonu.has(es[j] + 1))) diziler.push([i, j]);
    i = j + 1;
  }
  const sil = new Array(n).fill(false);
  if (!diziler.length) return sil;
  let secilen = diziler;
  if (diziler.reduce((t, [i, j]) => t + j - i + 1, 0) < kaplama * n) {
    let bas = 0;
    while (bas < n && es[bas] < 0 && onemsiz.has(u[bas][0])) bas++;
    secilen = diziler.filter((d) => d[0] <= bas).slice(0, 1);
  }
  for (const [i, j] of secilen) for (let q = i; q <= j; q++) sil[q] = true;
  return sil;
}
function kapiOgeler(ogeler) {
  const s = new Set(), l = [];
  for (const x of ogeler) { const d = sozDuzle(x); if (d && !s.has(d)) { s.add(d); l.push(d.split(' ')); } }
  return l.sort((p, q) => q.length - p.length);
}
function kapiOgeBul(kn, i, duz) {
  for (const o of duz) if (o.every((w, q) => kn[i + q] === w)) return o.length;
  return 0;
}
function kapiHitapSonrasi(kn, ko, ogeler, kesme, izin) { // masa._hitap_sonrasi (izin: hitap yalnız kararda da kalan sözcükte başlar)
  const duz = kapiOgeler(ogeler), atla = kapiOgeler([...ogeler, ...kesme, 'lütfen']);
  if (izin && izin.length !== kn.length) izin = null;
  for (let i = 0; i < kn.length; i++) {
    const n = !izin || izin[i] ? kapiOgeBul(kn, i, duz) : 0;
    if (n) {
      let j = i + n;
      while (j < kn.length) { const m = kapiOgeBul(kn, j, atla); if (!m) break; j += m; }
      if (j < kn.length) return ko.slice(j).join(' ');
      break;
    }
  }
  const l = [];
  for (let i = 0; i < kn.length;) { const n = kapiOgeBul(kn, i, atla); if (n) i += n; else { l.push(ko[i]); i++; } }
  return l.join(' ');
}
function kapiKarar(metin, soru, yanit, a) {      // {karar: yalniz_dur|kes|sahip|cevap|yanki|bos, metin (tur olacak), toplam, cikarilan, kalan, kip, tur_aday, tur_cikarilan}
  const ka = a.kapi || { kip: 'hitap', en_az: 4, oran: 0.5, dizi: 3 }, toplam = sozOzgun(metin).length;
  const onemsiz = new Set([...(a.geri_bildirim || []), ...(a.sozcuksuz || [])].flatMap((x) => sozDuzle(x).split(' ').filter(Boolean)));
  const [u, cik, es, tam] = kapiAyir(metin, yanit), kalan = u.filter((b, q) => !cik[q]), sil = kapiMaske(u, es, onemsiz, 4, 0.6, null, tam);
  const ko = kalan.flatMap((b) => b[1]), kn = sozDuzle(ko.join(' ')).split(' ').filter(Boolean);
  const to = u.filter((b, q) => !sil[q]).flatMap((b) => b[1]), tn = sozDuzle(to.join(' ')).split(' ').filter(Boolean);
  const yset = new Set(sozDuzle(yanit || '').split(' ').filter(Boolean));
  const tz = u.flatMap((b, q) => sil[q] ? [] : b[1].map((w) => !cik[q] || !yset.has(sozDuzle(w))));   // hitap başı olabilir mi (Y1)
  const cikarilan = u.reduce((t, b, q) => t + (cik[q] ? b[1].length : 0), 0);
  const r = { metin: '', toplam, cikarilan, kalan: toplam - cikarilan, kip: ka.kip === 'icerik' ? 'icerik' : 'hitap',
    tur_aday: sil.some(Boolean) ? to.join(' ') : String(metin ?? '').split(/\s+/).filter(Boolean).join(' '), tur_cikarilan: u.reduce((t, b, q) => t + (sil[q] ? b[1].length : 0), 0) };
  if (!u.length) return { ...r, karar: 'bos' };
  const ogeler = [...(a.dur_hitap || a.durdur || []), ...(a.hitap || [])], kesme = a.kesme || [];   // hitap kuralının listesi
  if (soru && kn.length && kn.length <= 3 && arayaParcala(kn, a.cevap) !== null) return { ...r, karar: 'cevap', metin: ko.join(' ') };
  const kd = sozDuzle(metin).split(' ').filter(Boolean);
  const butun = ogeler.some((s) => arayaIcerir(kd, s) && !sozDuzle(s).split(' ').every((w) => yset.has(w)));   // Y1: bütünde, yankıda yoksa
  if ((kn.length && ogeler.some((s) => arayaIcerir(kn, s))) || butun) {
    const tur = kapiHitapSonrasi(tn, to, ogeler, kesme, tz);
    if (arayaParcala(kn.length ? kn : kd, [...ogeler, ...kesme, 'lütfen']) !== null || sozDuzle(tur).split(' ').filter(Boolean).every((w) => onemsiz.has(w))) return { ...r, karar: 'yalniz_dur' };
    return { ...r, karar: 'kes', metin: tur };
  }
  if (r.kip === 'icerik') {
    const onemli = kalan.filter((b) => !onemsiz.has(b[0])).length;
    let dizi = 0, en = 0;
    for (const c of cik) { dizi = c ? 0 : dizi + 1; en = Math.max(en, dizi); }
    if (onemli >= (ka.en_az | 0) && (onemli / u.length >= +ka.oran || en >= (ka.dizi | 0))) return { ...r, karar: 'sahip', metin: to.join(' ') };
  }
  return { ...r, karar: 'yanki' };
}
function arayaKalan(metin, a) {                  // kesen sözün yeni tur olacak kısmı: baştaki kesme ve hitap sözleri atılır
  const at = new Set([...(a.kesme || []), ...(a.hitap || []), 'lütfen'].map((x) => sozDuzle(x)));
  const t = String(metin || '').trim().split(/\s+/).filter(Boolean);
  let i = 0;
  while (i < t.length) {
    let n = Math.min(3, t.length - i);
    for (; n >= 1; n--) if (at.has(sozDuzle(t.slice(i, i + n).join(' ')))) break;
    if (!n) break;
    i += n;
  }
  return t.slice(i).join(' ').replace(/^[\s,.;:!?-]+/, '');
}
// Durum makinesi: bos → suphe (kıs) → kesildi (dur) | bos (geri aç). Olaylar ve dönen eylemler ({tur: kis|ac|kesinti|gonder, an,
// tepki, metin}): oynat(acik, an, soru), kare(konusma, an) (~32 ms VAD karesi), ara(metin, an) (ara döküm), kesin(metin, an)
// (kesinleşen döküm), tik(an) (100 ms). Süreler ayar.sure'den (masa.ARAYA_SURELER).
// İlk koruma (2026-12-01): asistanın konuşması başladıktan (ses çalmıyorken gelen ilk parça; ilk_bosluk_ms'den kısa parça arası
// aynı konuşma) sonraki ilk_koruma_ms içinde sıradan ses kısmaz, uzun konuşma kesmez, cevap beklenmez; yalnız açık durdurma
// sözü ya da hitap (arayaDurdurur) keser. ilk_koruma_ms 0: kapalı. Çift alkış bu makineye girmez (koruma onu etkilemez).
function arayaMakine(ayar) {
  const a = ayar, S = { oynuyor: false, soru: false, durum: 'bos', konusmaBas: null, sonKonusma: -1e9, supheAn: 0, sinif: null, cevap: null, yanit: '',
    basla: -1e9, sonBitis: -1e9 };
  const kes = (an) => { S.durum = 'kesildi'; S.cevap = null; return [{ tur: 'kesinti', an, tepki: Math.max(0, an - (S.konusmaBas == null ? S.supheAn : S.konusmaBas)) }]; };
  const suphe = (an) => { S.durum = 'suphe'; S.supheAn = an; S.sinif = null; return [{ tur: 'kis', an }]; };
  const korumada = (an) => (a.sure.ilk_koruma_ms || 0) > 0 && an - S.basla < a.sure.ilk_koruma_ms;
  function ilkKes(metin, an) {                  // ilk korumada: yalnız açık durdurma sözü ya da hitap (yankı değilse) keser
    if (arayaSinifla(metin, S.soru, S.yanit, a) !== 'kes' || !arayaDurdurur(metin, S.yanit, a)) return [];
    return (S.durum === 'bos' ? suphe(an) : []).concat(kes(an));
  }
  function sinifla(metin, an, kesin) {
    const s = S.sinif = arayaSinifla(metin, S.soru, S.yanit, a);
    if (s === 'kes') return kes(an);
    if (s === 'cevap') { if (kesin) S.cevap = metin; return []; }
    if (s === 'belirsiz' && S.konusmaBas != null && an - S.konusmaBas >= a.sure.uzun_ms) return kes(an);
    return [];
  }
  return {
    get durum() { return S.durum; },
    yanit(m) { S.yanit = String(m || ''); },
    oynat(acik, an, soru) {
      if (acik) {
        if (!S.oynuyor && an - S.sonBitis >= (a.sure.ilk_bosluk_ms ?? 1000)) S.basla = an;   // konuşmanın başı: ilk koruma buradan
        S.oynuyor = true; S.soru = !!soru; if (S.durum === 'kesildi') S.durum = 'bos'; return [];
      }
      if (S.oynuyor) S.sonBitis = an;
      S.oynuyor = false;
      const e = [];
      if (S.durum === 'suphe') { S.durum = 'bos'; e.push({ tur: 'ac', an }); }   // ses kendiliğinden bitti: kısık kalmasın
      if (S.cevap) { e.push({ tur: 'gonder', an, metin: S.cevap }); S.cevap = null; }
      return e;
    },
    kare(konusma, an) {
      if (konusma) { if (S.konusmaBas == null) S.konusmaBas = an; S.sonKonusma = an; } else if (an - S.sonKonusma > 200) S.konusmaBas = null;
      if (!S.oynuyor || korumada(an)) return [];
      if (S.durum === 'bos' && S.konusmaBas != null && an - S.konusmaBas >= a.sure.suphe_ms) return suphe(an);
      if (S.durum === 'suphe' && S.sinif === 'belirsiz' && S.konusmaBas != null && an - S.konusmaBas >= a.sure.uzun_ms) return kes(an);
      return [];
    },
    ara(metin, an) {
      if (S.durum === 'kesildi' || !S.oynuyor) return [];
      if (korumada(an)) return ilkKes(metin, an);
      return (S.durum === 'bos' ? suphe(an) : []).concat(sinifla(metin, an, false));
    },
    kesin(metin, an) {
      if (S.durum === 'kesildi') { S.durum = 'bos'; const k = arayaKalan(metin, a); return k.length >= 2 ? [{ tur: 'gonder', an, metin: k }] : []; }
      if (!S.oynuyor) return [];
      if (korumada(an)) return ilkKes(metin, an);
      return (S.durum === 'bos' ? suphe(an) : []).concat(sinifla(metin, an, true));
    },
    tik(an) {
      if (S.durum === 'suphe' && an - S.supheAn >= a.sure.geri_ms && (S.konusmaBas == null || an - S.sonKonusma >= 300)) { S.durum = 'bos'; return [{ tur: 'ac', an }]; }
      return [];
    },
  };
}
// ARAYA-SAF-SON
const MASA_D = { onay: ['onaylıyorum', 'evet onaylıyorum', 'onayla', 'evet onayla', 'onay veriyorum'], ret: ['reddet', 'reddediyorum', 'hayır reddet', 'iptal et', 'vazgeç'],
  kapat: ['kapat', 'kapan', 'masayı kapat'], postaSoz: null /* null: onay sözlüğü (sunucunun varsayılanı) */, sessizlikSn: 60,
  kartlar: new Map(), postaBilgi: new Map(), nonce: '', karsilandi: false, kapandi: false, sessizT: null, duyT: null, soyT: null, tts: [], isaret: '',
  komut: {} /* Aşama 8.3 yerel sözleri: yalnız masa_durum'dan (tek kaynak masa.py) */, veda: '', birak: null, kamera: false, kameraT: null,
  // 2026-12-01: konsolda seçilen alkış mikrofonu (masa_durum.mikrofon; null: Windows varsayılanı). mikVar: masa_durum geldi;
  // mikBizden: bu seçimden uygulanan tarayıcı aygıt kimliği (yalnız o geri alınır); mikBulundu: etiketle eşleşti.
  mik: null, mikVar: false, mikBizden: '', mikBulundu: false };
const MASA_KUYRUK_MS = 800, MASA_EL_BEKLE_MS = 1200;     // sunucuyla aynı yankı kuyruğu; Onayla bu süre kapalı (okumadan basılmasın)
const MASA_VEDA_BEKLE_MS = 3000, MASA_VEDA_EN_COK_MS = 8000;   // veda sesi bu sürede gelmezse / en çok bu sürede kapanır (ajan 10 sn bekler)
const MASA_KAMERA_SESSIZLIK_SN = 600;           // kamera açıkken sessizlikle kapanma en erken 10 dk (el kontrolü konuşmadan kullanılır)
const masaHost = (t, veri) => { try { window.chrome?.webview?.postMessage({ t, tur: t, veri: veri || {} }); } catch { /* pencere dışı: işlem yok */ } };
function masaKapandiMi() { return MASA_D.kapandi; }
function masaYolla(m) { if (ws && ws.readyState === 1) { ws.send(JSON.stringify(m)); return true; } return false; }
function masaDurumYaz(t) { const e = $('masaDurum'); if (e) e.textContent = t || ''; }
function masaSatir(id, metin, sinif) {
  const e = $(id); if (!e) return;
  e.textContent = metin || ''; e.className = 'masa-satir' + (sinif ? ' ' + sinif : ''); e.hidden = !metin;
}
function masaDuyulan(t) {                       // duyulan: canlı döküm ve gönderilen söz
  masaSatir('masaDuyulan', t);
  clearTimeout(MASA_D.duyT); MASA_D.duyT = setTimeout(() => masaSatir('masaDuyulan', ''), 7000);
  masaEtkinlik();
}
function masaSoylenen(t, sinif) {               // söylenen: Maestro'nun yanıtının son kısmı, karşılama, ara söz, hata
  const m = String(t || ''), kisa = m.length > 220 ? '…' + m.slice(-219) : m;
  masaSatir('masaSoylenen', kisa, sinif);
  clearTimeout(MASA_D.soyT); if (m && !mesgul && !calan) MASA_D.soyT = setTimeout(() => masaSatir('masaSoylenen', ''), 9000);
  masaEtkinlik();
}
// Göstergesi (2026-12-11): Maestro bu bilgisayarda tarayıcı kaydı alırken (maestro-ogren) pencerenin üstünde
// kırmızı "● Kayıt" rozeti ve kalan süre. Süre ajanda zorlanır (kendiliğinden biter); rozet yalnız gösterir. Metin textContent ile.
function masaKayit(o) {
  let e = $('masaKayit');
  clearInterval(MASA_D.kayitT);
  if (!o || o.durum !== 'basladi') { if (e) e.remove(); return; }
  if (!e) {
    e = document.createElement('div'); e.id = 'masaKayit'; e.setAttribute('role', 'status');
    e.style.cssText = 'position:fixed;top:8px;left:50%;transform:translateX(-50%);z-index:2147483000;padding:6px 14px;border-radius:999px;' +
      'background:#b3261e;color:#fff;font:600 13px/1.3 system-ui,sans-serif;box-shadow:0 2px 10px rgba(0,0,0,.35);pointer-events:none;white-space:nowrap';
    document.body.append(e);
  }
  const bitis = Date.parse(o.bitis || ''), ad = String(o.ad || '').slice(0, 40);
  const yaz = () => {
    const kalan = Number.isFinite(bitis) ? Math.max(0, Math.round((bitis - Date.now()) / 1000)) : 0;
    e.textContent = '● Maestro öğreniyor · ' + ad + (Number.isFinite(bitis) ? ' · ' + Math.floor(kalan / 60) + ':' + String(kalan % 60).padStart(2, '0') : '');
    if (Number.isFinite(bitis) && kalan <= 0) { clearInterval(MASA_D.kayitT); setTimeout(() => masaKayit(null), 5000); }
  };
  yaz(); MASA_D.kayitT = setInterval(yaz, 1000);
  masaEtkinlik();
}
function masaEkran(metin) {                     // ekran kartı (2026-12-01): bağlantı, kimlik, komut sesle okunmaz, burada görünür
  const e = $('masaEkran'); if (!e) return;
  const m = String(metin || '').trim();
  if (!m) { e.hidden = true; e.textContent = ''; return; }
  e.textContent = e.hidden || !e.textContent ? m : (e.textContent + '\n' + m).slice(-4000);   // metin yalnız textContent ile
  e.hidden = false;
  clearTimeout(MASA_D.ekranT); MASA_D.ekranT = setTimeout(() => masaEkran(''), 120000);
  masaEtkinlik();
}
let masaYanit = '';
function masaIsaret() {                         // mikrofon / kamera / el işaretleri (kamera ve el: ajanın masa_kamera_durum'u)
  const mik = sesAcik(), d = { mik, kamera: !!MASA_D.kamera, el: !!MASA_D.kamera, mik_el: masaMikEl };
  for (const [ad, acik] of Object.entries(d)) { const e = document.querySelector(`.masa-isaret [data-ad="${ad}"]`); if (e) e.classList.toggle('acik', acik); }
  const m = document.querySelector('.masa-isaret [data-ad="mik"]');   // el işaretiyle kapalı: açıkça yazılır (alkış dinleyicisi ajanda sürer)
  if (m) { m.textContent = masaMikEl ? 'MİK KAPALI (el)' : 'MİK'; m.title = masaMikEl ? 'Konuşma tanımaya ses gitmiyor; çift alkış yine dinleniyor' : 'Mikrofon'; }
  const imza = JSON.stringify(d);
  if (imza !== MASA_D.isaret) { MASA_D.isaret = imza; masaHost('masa_isaret', d); }
}
// Bindirme (2026-12-01): kamera açıkken el işaretiyle (başparmak aşağı/yukarı, halka "Mikrofon") mikrofon. Kapalıyken STT'ye ses
// gitmez; çift alkış dinleyicisi ajanın kendi yakalamasıdır, sürer. Panel yalnız günlüğe yazar (masa_mik).
function masaMik(acik, neden) {
  if (MASA_D.kapandi || MASA_D.birak) return;
  if (!acik) {
    if (masaMikEl) return;
    masaMikEl = true; ucBirak('el'); konusmaKapat(); masaDurumYaz('MİK KAPALI (el) · alkış dinleniyor');
  } else {
    if (!masaMikEl && sesAcik()) return;
    masaMikEl = false; SES.ucIstek = 'el'; konusmaAc().then(masaIsaret);
    masaDurumYaz('mikrofon açık'); setTimeout(() => { if (!masaMikEl && !MASA_D.kapandi) masaDurumYaz(MASA_D.kamera ? 'kamera açık' : ''); }, 2500);
  }
  masaYolla({ t: 'masa_mik', acik: !!acik, neden: String(neden || 'el').slice(0, 16) });
  masaIsaret(); masaEtkinlik();
}
function masaTts(olay) { const an = performance.now(); if (olay === 'bitti') { const s = MASA_D.tts[MASA_D.tts.length - 1]; if (s && s[1] == null) s[1] = an; } else { MASA_D.tts.push([an, null]); MASA_D.tts.splice(0, Math.max(0, MASA_D.tts.length - 64)); } masaYolla({ t: 'masa_tts', olay, an }); masaEtkinlik(); }
function masaEtkinlik() {                       // sessizlik süresi dolunca pencere kapanır; Maestro çalışırken ya da konuşurken kapanmaz
  clearTimeout(MASA_D.sessizT);
  if (MASA_D.kapandi) return;
  // Kamera (el kontrolü) açıkken kişi konuşmadan fareyi elle sürebilir: sessizlik süresi uzar (en az MASA_KAMERA_SESSIZLIK_SN);
  // yine de sınırlıdır: kamera sürekli açık beklemez, pencereyle birlikte kapanır.
  const sn = MASA_D.kamera ? Math.max(MASA_D.sessizlikSn, MASA_KAMERA_SESSIZLIK_SN) : MASA_D.sessizlikSn;
  MASA_D.sessizT = setTimeout(() => { if (mesgul || calan || sesKuyruk.length || SES.konusma) masaEtkinlik(); else masaKapat('sessizlik'); }, sn * 1000);
}
function masaMerhaba(s) {                       // her bağlantıda: sunucu karşılamayı (ilk açılışta) ve bekleyen kartların okumasını yollar
  const r = new Uint8Array(12); crypto.getRandomValues(r);
  MASA_D.nonce = Array.from(r, (b) => b.toString(16).padStart(2, '0')).join('');
  s.send(JSON.stringify({ t: 'masa_merhaba', nonce: MASA_D.nonce, karsilama: !MASA_D.karsilandi }));
}
function masaKapat(neden, vedali) {             // "kapat" sözü, sessizlik ya da vedanın sonu: dinleme durur, pencere sahibine (Go, 7.5) haber verilir
  if (MASA_D.kapandi) return;
  MASA_D.kapandi = true; clearTimeout(MASA_D.sessizT); clearTimeout(MASA_D.kameraT);
  sesiKes(); konusmaKapat();
  masaYolla({ t: 'masa_kapat', neden });
  if (!vedali) masaSoylenen('Görüşmek üzere.');
  masaHost('masa_kapat', { neden });
  setTimeout(() => { try { ws && ws.close(1000, 'masa_kapat'); } catch {} }, 300);
}
// Aşama 8.3 (sahibin 2026-11-30 kararı): bilgisayara dokunmadan kapatma ve kamera sözleri. Bu sözler Maestro'ya GİTMEZ.
function masaBirak(neden) {                     // "bilgisayarı bırak" sözü ya da (ajandan) ikinci çift alkış: kısa veda (altyazı + ses), sonra kapanış
  if (MASA_D.kapandi || MASA_D.birak) return;
  const b = MASA_D.birak = { neden, ses: false, bitti: false, t1: null, t2: null };
  b.bitir = () => { if (b.bitti) return; b.bitti = true; clearTimeout(b.t1); clearTimeout(b.t2); masaKapat(neden, true); };
  clearTimeout(MASA_D.sessizT);
  sesiKes(); konusmaKapat();                    // mikrofon hemen bırakılır, Maestro'nun o anki sözü kesilir
  masaKameraIste(false, 'birak');               // kamera da hemen kapanır (karar ajanda)
  masaSoylenen(MASA_D.veda || 'Görüşmek üzere.'); masaDurumYaz('kontrol sizde');
  if (!masaYolla({ t: 'masa_soyle', kod: 'veda' })) { b.bitir(); return; }   // bağlantı yok: sessiz kapanış
  b.t1 = setTimeout(() => { if (!b.ses) b.bitir(); }, MASA_VEDA_BEKLE_MS);     // veda sesi gelmedi
  b.t2 = setTimeout(b.bitir, MASA_VEDA_EN_COK_MS);
}
function masaKameraIste(ac, neden) {            // "kamera ile kontrolü aç/kapat": kamera yalnız açık pencerede ve sesle açılır; karar ajanda (Go)
  masaHost('masa_kamera', { ac: !!ac, neden: neden || 'soz' });
  clearTimeout(MASA_D.kameraT);
  if (neden === 'birak') return;
  MASA_D.kameraT = setTimeout(() => masaKameraDurum({ acik: false, durum: 'yok' }), 2000);   // ajan yanıtlamazsa (eski sürüm): kamera yok
}
function masaKameraDurum(v) {                   // ajanın masa_kamera_durum'u: KAMERA/EL işareti ve kısa sesli yanıt (sabit cümle)
  clearTimeout(MASA_D.kameraT);
  const d = v && v.durum, sus = MASA_D.birak || MASA_D.kapandi;
  if (d === 'aciliyor' || d === 'hazirlaniyor') {   // açılış sürüyor (ilk açılışta el takibi dosyaları indirilir); işaret henüz yanmaz
    masaDurumYaz(d === 'aciliyor' ? 'kamera açılıyor…' : 'el takibi dosyaları indiriliyor…');
    if (d === 'hazirlaniyor' && !sus) masaYolla({ t: 'masa_soyle', kod: 'kamera_hazirlaniyor' });
    return;
  }
  MASA_D.kamera = !!(v && v.acik); masaIsaret(); masaEtkinlik();
  if (!MASA_D.kamera && masaMikEl) masaMik(true, 'kamera');   // el işareti kameradan gelir: kamera kapanınca mikrofon geri açılır (yoksa yalnız alkış kalırdı)
  if (d === 'acik') masaDurumYaz('kamera açık · el kontrolü beklemede (açık avuç)');
  else if (d === 'hata') masaDurumYaz('kamera açılamadı' + (v.neden ? ': ' + String(v.neden).slice(0, 90) : ''));
  else if (d === 'kapali' || d === 'yok') masaDurumYaz('');
  else if (d === 'izin_yok') masaDurumYaz('kamera ile kontrol bu cihazda kapalı (konsoldan)');   // el izni merkezden kapalı (2026-12-01)
  const kod = { yok: 'kamera_yok', acik: 'kamera_acildi', kapali: 'kamera_kapandi', hata: 'kamera_hata', izin_yok: 'kamera_izin_yok' }[d];
  if (kod && !sus) masaYolla({ t: 'masa_soyle', kod });
}
function masaElDur(neden) {                     // kamera açıkken "dur": el kontrolü BEKLEME'ye, düğmeler bırakılır (kamera açık kalır; karar ajanda)
  masaHost('masa_el', { dur: true, neden: neden || 'dur sözü' });
  masaSoylenen('El kontrolü beklemede. Yeniden: yumruk yapın ya da eli çekin, sonra açık avuç.');
  masaEtkinlik();
}
function masaKomut(k) {                         // yerel söz: bırak (vedayla), kapat, kamera aç/kapat, (kamera açıkken) dur
  if (k === 'birak') masaBirak('birak');
  else if (k === 'kapat') masaKapat('soz');
  else if (k === 'el_dur') masaElDur('dur sözü');
  else { masaKameraIste(k === 'kamera_ac'); masaEtkinlik(); }
}
function masaKartSec(uyar) {                    // sesli karar hangi karta: koşula uyan, bitmemiş en son kart
  const l = [...MASA_D.kartlar.values()].filter((x) => !x.bitti && uyar(x));
  return l[l.length - 1] || null;
}
function masaPostaSoz() { return MASA_D.postaSoz || MASA_D.onay; }
function masaSoz(t) {                           // tanınan söz masa işi mi: yerel söz (bırak, kapat, kamera, dur), sesle onay ya da ret (true: Maestro'ya gitmez)
  let k = komutBul(t, MASA_D.komut) || (komutEslesir(t, MASA_D.kapat) ? 'kapat' : null);
  if (k === 'el_dur' && !MASA_D.kamera) k = null;   // "dur" yalnız kamera açıkken yerel; değilse eskisi gibi (Maestro'ya gider)
  if (k) {                                      // Maestro'nun sesiyle örtüşen yerel söz (yankı) yok sayılır; yine de Maestro'ya gitmez
    // Durdurmak her zaman güvenlidir: "dur" yankı denetimine takılmaz (yanlışlıkla durmak zararsız).
    if (k !== 'el_dur' && yankiVar(SES.sozBas, SES.sozBit || performance.now(), MASA_D.tts, MASA_KUYRUK_MS)) masaSoylenen('Maestro konuşurken duyulan söz yok sayıldı; ses bitince yeniden söyleyebilirsiniz.', 'uyari');
    else masaKomut(k);
    return true;
  }
  const onaySoz = sozEslesir(t, MASA_D.onay), postaSoz = sozEslesir(t, masaPostaSoz());
  const onay = onaySoz || postaSoz, ret = !onay && sozEslesir(t, MASA_D.ret);
  if (!onay && !ret) return false;
  // posta kartı yalnız posta sözlüğüyle, öbürleri yalnız onay sözlüğüyle onaylanır (sunucu da aynı sözlükle denetler)
  const x = onay ? masaKartSec((y) => y.o.masa.ses && (y.o.masa.tur === 'posta' ? postaSoz : onaySoz)) : masaKartSec(() => true);
  if (!x) {
    if (onay && masaKartSec(() => true)) { masaSoylenen('Bu iş bu sözle sesle onaylanamaz; ayrıntı kartın notunda.', 'uyari'); return true; }
    return false;                               // bekleyen kart yok: söz Maestro'ya gider
  }
  const yanki = yankiVar(SES.sozBas, SES.sozBit || performance.now(), MASA_D.tts, MASA_KUYRUK_MS);
  if (onay && (yanki || !x.okundu)) { masaKartNot(x, yanki ? 'Ses bitince yeniden söyleyebilirsiniz.' : 'Kart okunuyor; sesle onay okuma bitince alınır.'); return true; }
  if (onay && x.eksik) { masaKartNot(x, 'Özet sesle tam okunmadı; sesle onaylanamaz, ekrandaki Onayla düğmesi kullanılabilir.'); return true; }
  masaYolla({ t: 'onay_yanit', id: x.o.id, karar: onay ? 'izin' : 'ret', kaynak: 'ses', soz: t, ozet: x.o.ozet, ses_bas: SES.sozBas, ses_bit: SES.sozBit || performance.now(),
    soz_once_ms: sozOnce(false) });              // panelin saatiyle söz aralığı: başka uçta çalan sesle örtüşen sesli onay reddedilir (2026-12-02)
  masaKartNot(x, onay ? 'Sesle onay gönderildi…' : 'Sesle ret gönderildi…');
  return true;
}
function masaKartNot(x, metin) { x.not.textContent = metin || ''; x.not.hidden = !metin; }
function masaDugmeler(x, acik) { for (const btn of x.k.querySelectorAll('.od button')) btn.disabled = !acik || (btn === x.izin && !(x.izinHazir && x.metin.gorundu)); }
function masaAlan(ad, deger) {                  // "Kime: ..." satırı; metin yalnız textContent ile (içerik modelden gelir)
  const e = document.createElement('div'); e.className = 'masa-alan';
  const b = document.createElement('b'); b.textContent = ad; e.append(b, document.createTextNode(String(deger ?? '')));
  return e;
}
function masaListe(l) { const a = (Array.isArray(l) ? l : []).map(String).filter(Boolean); return a.slice(0, 6).join(', ') + (a.length > 6 ? ` (+${a.length - 6})` : ''); }
function masaPostaAlanlari(p, govde) {          // posta kartının gövdesi: kimden, kime, bilgi, gizli, konu, (taslakta) gövde parçası
  const l = [masaAlan('Kimden', p.kutu || 'karttan okunamadı'), masaAlan('Kime', masaListe(p.kime) || 'karttan okunamadı')];
  if (Array.isArray(p.bilgi) && p.bilgi.length) l.push(masaAlan('Bilgi', masaListe(p.bilgi)));
  if (Array.isArray(p.gizli) && p.gizli.length) l.push(masaAlan('Gizli', masaListe(p.gizli)));
  l.push(masaAlan('Konu', p.konu == null ? 'karttan okunamadı' : (p.konu || '(konu yok)')));
  if (govde !== undefined) { const g = document.createElement('div'); g.className = 'masa-govde-parca'; g.textContent = govde || '(gövde boş)'; l.push(g); }
  return l;
}
function masaKart(o) {                          // bekleyen onay kartı (izin kartı ya da posta taslağı): Onayla yalnız kural elle onaya izin veriyorsa; Reddet her zaman
  const kutu = $('masaKart'); if (!kutu || !o.masa || typeof o.id !== 'string') return;
  const eski = MASA_D.kartlar.get(o.id);
  if (eski && eski.o.ozet === o.ozet) return;
  if (eski) eski.k.remove();
  const taslak = o.t === 'masa_posta';
  const k = document.createElement('div'); k.className = 'onay masa-onay' + (taslak ? ' masa-posta' : ''); k.dataset.tur = o.masa.tur;
  const b = document.createElement('div'); b.className = 'ob'; b.textContent = taslak ? 'Posta onayı bekliyor' : 'Onay gerekiyor · ' + o.arac;
  const govde = [];
  let metin = { gorundu: true };
  if (taslak) {
    govde.push(...masaPostaAlanlari(o, o.govde));
    const ek = [o.ek_sayisi ? o.ek_sayisi + ' ek' : '', o.uyari_sayisi ? o.uyari_sayisi + ' uyarı (konsolda ayrıntı)' : ''].filter(Boolean).join(' · ');
    if (ek) govde.push(masaAlan('Ek', ek));
  } else {
    if (o.posta) govde.push(...masaPostaAlanlari(o.posta));
    metin = onayGovdesi(o, () => { masaEtkinlik(); if (!x.bitti && !x.yollandi) masaDugmeler(x, true); }); govde.push(...metin.dugumler);
    const a = document.createElement('div'); a.className = 'oa'; a.textContent = o.aciklama ? "Maestro'nun açıklaması: " + o.aciklama : ''; a.hidden = !o.aciklama; govde.push(a);
  }
  const bilgi = document.createElement('div'); bilgi.className = 'masa-bilgi'; bilgi.textContent = o.masa.not || '';
  const d = document.createElement('div'); d.className = 'od';
  const not = document.createElement('div'); not.className = 'masa-not'; not.hidden = true; not.setAttribute('role', 'status');
  const x = { o, k, not, okundu: false, eksik: false, bitti: false, izin: null, izinHazir: false, metin, yollandi: false };
  const yanit = (karar, e) => {
    if (!e.isTrusted || x.bitti) return;          // yalnız gerçek tıklama (betikle üretilen tıklama sayılmaz)
    if (masaYolla({ t: 'onay_yanit', id: o.id, karar, kaynak: 'el', ozet: o.ozet })) { masaKartNot(x, 'gönderildi…'); x.yollandi = true; masaDugmeler(x, false); setTimeout(() => { x.yollandi = false; if (!x.bitti) masaDugmeler(x, true); }, 2500); }
    masaEtkinlik();
  };
  if (o.masa.el) {
    const bekle = Number.isFinite(o.masa.bekle_ms) && o.masa.bekle_ms > MASA_EL_BEKLE_MS ? Math.min(o.masa.bekle_ms, 31000) : MASA_EL_BEKLE_MS;
    const izin = x.izin = document.createElement('button'); izin.type = 'button'; izin.className = 'izin'; izin.textContent = 'Onayla'; izin.disabled = true;
    setTimeout(() => { x.izinHazir = true; if (!x.bitti && !x.yollandi) izin.disabled = !metin.gorundu; }, bekle);
    izin.addEventListener('click', (e) => yanit('izin', e)); d.append(izin);
  }
  const ret = document.createElement('button'); ret.type = 'button'; ret.className = 'ret'; ret.textContent = 'Reddet';
  ret.addEventListener('click', (e) => yanit('ret', e)); d.append(ret);
  k.append(b, ...govde, bilgi, d, not); kutu.append(k);
  MASA_D.kartlar.set(o.id, x);
  K.onay = masaBekleyenKart();                   // çekirdek: kehribar dikkat nabzı
  etiket('onayınızı bekliyor'); masaEtkinlik(); cekirdekOlay('onay');
}
function masaBekleyenKart() { return [...MASA_D.kartlar.values()].filter((y) => !y.bitti).length; }
function masaKartBitir(x, metin, verildi) {
  x.bitti = true; K.onay = masaBekleyenKart(); for (const btn of x.k.querySelectorAll('button')) btn.remove();
  masaKartNot(x, metin); x.k.classList.add(verildi ? 'verildi' : 'reddedildi');
  setTimeout(() => { x.k.remove(); if (MASA_D.kartlar.get(x.o.id) === x) MASA_D.kartlar.delete(x.o.id); }, 4000);
}
function masaKartEsitle(l) {                     // panelin bekleyen kart listesi: listede olmayan masa kartı kapanır (2026-12-02 gece)
  const ids = new Set((Array.isArray(l) ? l : []).map(String));
  for (const [id, x] of [...MASA_D.kartlar]) {
    if (x.bitti || ids.has(id)) continue;
    if (id.startsWith('posta:')) masaPosta({ t: 'masa_posta', id, tid: id.slice(6), durum: 'kapandi' });
    else masaKartKapat({ id, karar: 'beklemiyor' });
  }
}
function masaKartKapat(o) {
  const x = MASA_D.kartlar.get(o.id); if (!x) return;
  const kim = ONAY_KAYNAK[o.kaynak], verildi = o.karar === 'izin' || o.karar === 'oto';
  masaKartBitir(x, verildi ? (kim ? kim + ' onaylandı' : 'Onaylandı') : o.karar === 'sure' ? 'Süre doldu, reddedildi'
    : o.karar === 'kapandi' ? 'Oturum kapandı' : o.karar === 'beklemiyor' ? 'Artık beklemiyor' : o.karar === 'iptal' ? 'Durduruldu, iptal edildi'
    : (kim ? kim + ' reddedildi' : 'Reddedildi'), verildi);
}
const MASA_POSTA_SONUC = { gonderildi: 'Gönderildi', vazgecildi: 'Taslaktan vazgeçildi (silindi)', degisti: 'Taslak değişti; yeni hâli okunacak',
  hata: 'Gönderilemedi', belirsiz: 'Gönderim sonucu belirsiz; konsoldan denetleyin', kapandi: 'Önizleme kapandı', masada_reddedildi: 'Masadan gönderilmedi; taslak duruyor' };
function masaPostaBilgi(o) {                    // masadan posta onayı kapalıyken (MAESTRO_MASA_POSTA=0): yalnız bilgi satırı, düğme yok
  const kutu = $('masaKart'); if (!kutu || !/^t_[0-9a-f]{10}$/.test(o.tid || '')) return;
  let e = MASA_D.postaBilgi.get(o.tid);
  if (o.durum && o.durum !== 'bekliyor') { if (e) { e.remove(); MASA_D.postaBilgi.delete(o.tid); } return; }
  if (o.masa) return;
  if (!e) { e = document.createElement('div'); e.className = 'onay masa-onay masa-posta'; MASA_D.postaBilgi.set(o.tid, e); kutu.append(e); }
  e.textContent = '';
  const b = document.createElement('div'); b.className = 'ob'; b.textContent = 'Posta onayı bekliyor' + (o.konu ? ' · ' + o.konu : '');
  const n = document.createElement('div'); n.className = 'masa-bilgi'; n.textContent = o.not || 'Posta gönderimi konsoldan ya da Slack\'ten onaylanır.';
  e.append(b, n); masaEtkinlik();
}
function masaPosta(o) {                         // posta taslağı: kart (masadan onay açıksa) ya da bilgi satırı; durum değişiklikleri
  if (!/^t_[0-9a-f]{10}$/.test(o.tid || '')) return;
  const x = typeof o.id === 'string' ? MASA_D.kartlar.get(o.id) : null;
  if (o.durum === 'bekliyor' && o.masa && o.ozet) { masaPostaBilgi({ tid: o.tid, durum: 'kapandi' }); masaKart(o); return; }
  if (!x) { masaPostaBilgi(o); return; }
  if (x.bitti) return;
  if (o.durum === 'bekliyor') { masaDugmeler(x, true); masaKartNot(x, o.durum_not || ''); return; }   // işlem yapılamadı (meşgul): yeniden denenebilir
  if (o.durum === 'gonderiliyor' || o.durum === 'isleniyor') { masaDugmeler(x, false); masaKartNot(x, 'Gönderiliyor…'); return; }
  const metin = MASA_POSTA_SONUC[o.durum] || 'Artık geçerli değil';
  masaKartBitir(x, metin + (o.durum_not && o.durum !== 'gonderildi' ? ' · ' + o.durum_not : ''), o.durum === 'gonderildi');
}
function masaOlay(o, gecmis) {                  // true: olay burada tüketildi (konsolun olağan işleyişine gitmez)
  if (MASA_D.birak || MASA_D.kapandi) {         // kapanırken (veda, Aşama 8.3) yalnız veda sesi işlenir; yanıt, kart ve sesleri gösterilmez
    if (o.t === 'ses' && MASA_D.birak && !MASA_D.kapandi && o.masa === 'soyle' && o.kod === 'veda') { MASA_D.birak.ses = true; return false; }
    if (o.t === 'masa_soylenemedi' && o.kod === 'veda' && MASA_D.birak) MASA_D.birak.bitir();
    return true;
  }
  switch (o.t) {
    case 'masa_durum':
      for (const [a, k] of [['onay_sozleri', 'onay'], ['ret_sozleri', 'ret'], ['kapat_sozleri', 'kapat'], ['posta_sozleri', 'postaSoz']]) if (Array.isArray(o[a]) && o[a].length) MASA_D[k] = o[a].map(String);
      if (o.komut_sozleri && typeof o.komut_sozleri === 'object') for (const [ad, l] of Object.entries(o.komut_sozleri)) if (Array.isArray(l)) MASA_D.komut[ad] = l.map(String);
      if (typeof o.veda === 'string') MASA_D.veda = o.veda;
      if (o.sessizlik_sn > 0) MASA_D.sessizlikSn = +o.sessizlik_sn;
      arayaAyarla(o.araya);                       // üç kademeli araya girme (2026-12-01; tek kaynak masa.py)
      if ('mikrofon' in o) masaMikAyarla(o.mikrofon);   // konsolda seçilen alkış mikrofonu (2026-12-01)
      masaEtkinlik(); return true;
    case 'masa_komut':                            // Maestro'nun yerel komutu (maestro-masa; 2026-12-02 akşam): sesle söylenmiş gibi işlenir
      if (['birak', 'kamera_ac', 'kamera_kapat', 'el_dur'].includes(o.komut)) {
        if (o.komut === 'el_dur' && !MASA_D.kamera) masaSoylenen('El kontrolü zaten kapalı.', 'uyari');
        else masaKomut(o.komut);                  // izin ve ajan desteği yerel yoldakiyle aynı denetlenir
      }
      return true;
    case 'masa_kayit': masaKayit(o); return true;          // göstererek öğretme (2026-12-11): görünür kayıt göstergesi + kalan süre
    case 'masa_ekran': masaEkran(o.metin); return true;   // [[EKRAN]] bloğu / sesle okunmayan ayrıntı: altyazının altında kart
    case 'masa_soylendi': if (o.kod !== 'veda' && o.metin) masaSoylenen(o.metin); return true;   // vedanın altyazısı zaten yazıldı
    case 'masa_soylenemedi': return true;
    case 'masa_sira': if (o.n > 0) etiket('sırada · ' + Math.min(+o.n, 9)); return true;   // Maestro meşgul: söz sırada (2026-12-01)
    case 'masa_cift': if (!o.kazandi && o.metin) masaSoylenen(o.metin, 'uyari'); return true;   // aynı söz başka cihazda da duyuldu: tek tur orada
    case 'masa_karsilama': if (o.nonce === MASA_D.nonce && o.metin) { MASA_D.karsilandi = true; masaSoylenen(o.metin); } return true;
    case 'masa_kart_okundu': {
      const x = MASA_D.kartlar.get(o.id);
      if (x) {
        x.okundu = true; x.eksik = x.o.masa.tur === 'posta' && o.tam === false;
        const soz = (x.o.masa.tur === 'posta' ? masaPostaSoz() : MASA_D.onay)[0] || 'onaylıyorum';
        if (x.o.masa.ses) masaKartNot(x, x.eksik ? 'Özet sesle tam okunmadı (bir kısmı ekranda); sesle onay yok, ekrandaki Onayla düğmesi kullanılabilir.' : 'Sesle onay “' + soz + '” sözüyle alınır.');
      }
      if (o.metin) masaSoylenen(o.metin); return true;
    }
    case 'masa_kart_okunamadi': { const x = MASA_D.kartlar.get(o.id); if (x && x.o.masa.ses) masaKartNot(x, 'Kart sesle okunamadı (seslendirme yok); düğmeyi kullanın.'); return true; }
    case 'masa_onay_red': { const x = MASA_D.kartlar.get(o.id); if (x) { masaKartNot(x, o.metin || 'onay kabul edilmedi'); if (!x.bitti) masaDugmeler(x, true); } else masaSoylenen(o.metin, 'uyari'); return true; }
    case 'masa_posta': masaPosta(o); return true;
    case 'onay': if (!gecmis && !o.oto) masaKart(o); return true;
    case 'onay_sonuc': masaKartKapat(o); if (!MASA_D.kartlar.size || [...MASA_D.kartlar.values()].every((x) => x.bitti)) etiket(mesgul ? 'düşünüyor' : 'dinliyorum'); return true;
    case 'kullanici': masaYanit = ''; masaDuyulan(o.metin + (o.giris ? '  ·  ' + girisYazi(o.giris) : '')); masaSoylenen(''); masaEkran(''); return false;
    case 'gecis': masaSoylenen(o.metin); return true;
    case 'delta': masaYanit = (masaYanit + o.metin).slice(-600); masaSoylenen(oneriSil(masaYanit)); return false;   // öneri çipleri masada yok: ham çit de görünmez
    case 'kendiliginden': masaYanit = ''; return false;
    case 'ara_soz': masaSoylenen(o.metin); return false;
    case 'hata': masaSoylenen(o.metin, 'hata'); return false;
    case 'bitti': if (o.ses && $('masaSoylenen') && $('masaSoylenen').textContent) $('masaSoylenen').textContent += '  ·  ' + sesYazi(o.ses);
      masaEtkinlik(); clearTimeout(MASA_D.soyT); MASA_D.soyT = setTimeout(() => masaSatir('masaSoylenen', ''), 9000); return false;
    case 'kart_esitle': masaKartEsitle(o.kartlar); return false;   // panelin bekleyen kart listesi (konsol yolu da işler)
    case 'gecmis': case 'dusunuyor': case 'ses': case 'oto': case 'sistem': case 'sifirlandi': return false;
  }
  return true;                                  // masada gösterilmeyen her olay (pencere, posta, ajan, kullanım, model, erişim ...)
}
function masaBaslat() {                         // sayfa masa kipinde açıldı: düzeni kur, dinlemeyi başlat
  const kok = $('masa'), cekirdek = $('masaCekirdek');
  if (kok) kok.hidden = false;
  if (cekirdek && $('sahne')) cekirdek.append($('sahne'));   // çekirdek animasyonu şeridin içine (app.js boyutu kendisi izler)
  masaIsaret(); masaEtkinlik();
  SES.ucIstek = 'pencere';                        // pencerenin açılması yerel uyandırmadır (çift alkış, tepsi, kısayol)
  konusmaAc().then(masaIsaret);
  masaHost('masa_yetenek', { birak: true, kamera: true });   // Aşama 8.3: ajan ikinci çift alkışta vedayı sayfaya bırakır
  window.chrome?.webview?.addEventListener?.('message', (e) => {
    const m = e.data || {}, t = m.t || m.tur, v = m.veri || {};
    if (t === 'masa_ac' && MASA_D.kapandi) location.reload();
    else if (t === 'masa_ac' && ucPasif()) ucAl('pencere');                   // açık pencere yeniden istendi: dinleme buraya
    else if (t === 'masa_birak' && ucPasif()) ucAl('alkis');                  // dinleme başka yerdeyken çift alkış: kapatma değil, buraya al
    else if (t === 'masa_birak') masaBirak(v.neden === 'alkis' ? 'alkis' : 'ajan');   // ikinci çift alkış (ajan kurala baktı)
    else if (t === 'masa_kamera_durum') masaKameraDurum(v);
    else if (t === 'masa_mik') masaMik(!!v.acik, v.neden);                   // el işareti (2026-12-01)
    else if (t === 'masa_etkinlik' && MASA_D.kamera) masaEtkinlik();         // el etkin: sessizlikle kapanma ertelenir
  });
  // Pencere gizlenirse (masa_kapat'sız) mikrofon açık kalmasın: 1,5 sn gizli kalırsa masa kapanır (bekleme sırasında ses cihazdan çıkmaz).
  let gizliT = null;
  document.addEventListener('visibilitychange', () => {
    clearTimeout(gizliT);
    if (document.hidden && !MASA_D.kapandi) gizliT = setTimeout(() => { if (document.hidden) masaKapat('gizlendi'); }, 1500);
  });
}

if (MASA) masaBaslat();
baglan();
