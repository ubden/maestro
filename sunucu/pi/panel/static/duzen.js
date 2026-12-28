// Konsol kabuğu: iki sütun, sistem çekmecesi, gezinme ve sohbet denetimleri.
// ====================================================================================================== saf kısım (DOM yok)
// DUZEN-SAF-BAS (node'da sınanır: sunucu/posta/duzen_sayfa.test.mjs)
export const KONSOL_EN_AZ = 360;            // px: sohbet sütunu bundan dar olmaz (giriş kutusu ve onay kartları sığsın)
export const ORTA_EN_AZ = 200;              // px: çekirdek sütununa bırakılan en az yer
export const VARSAYILAN_ORAN = 0.38;        // sohbetin iç genişliğe oranı
export const ADIM = 24, BUYUK_ADIM = 96;    // px: ok tuşu / Shift+ok

export function kip(genislik) {             // telefon / orta / geniş eşikleri
  const g = Number(genislik) || 0;
  return g <= 760 ? 'telefon' : g <= 1180 ? 'orta' : 'genis';
}
// Sohbet ve sahne tek bir sütun aralığını paylaşır.
export function sinirlar(ic, bosluk) {
  ic = Math.max(0, Number(ic) || 0);
  const bos = Math.max(0, Number(bosluk) || 0);
  const enAz = Math.min(KONSOL_EN_AZ, Math.max(0, Math.floor(ic)));
  const enCok = Math.max(enAz, Math.floor(ic - bos - ORTA_EN_AZ));
  return { enAz, enCok, varsayilan: Math.min(enCok, Math.max(enAz, Math.round(ic * VARSAYILAN_ORAN))) };
}
export function kistir(px, s) {             // istenen genişlik → sınırların içinde tam sayı; geçersizse varsayılan
  const v = Number(px);
  if (!Number.isFinite(v)) return s.varsayilan;
  return Math.min(s.enCok, Math.max(s.enAz, Math.round(v)));
}
export function oranCoz(v) {                // saklanan metin → oran (0,2–0,95) ya da null (yok / bozuk: varsayılan kullanılır)
  if (v == null || v === '') return null;
  const n = Number(String(v).replace(',', '.'));
  return Number.isFinite(n) && n >= 0.2 && n <= 0.95 ? n : null;
}
export function oranYaz(px, ic) {           // genişlik → saklanacak oran metni (dört hane)
  const n = Number(px) / Number(ic);
  return Number.isFinite(n) && n > 0 ? String(Math.round(Math.min(0.95, Math.max(0.2, n)) * 10000) / 10000) : '';
}
export function genislik(oran, s, ic) {     // saklanan oran (ya da null) + sınırlar → uygulanacak genişlik
  return oran == null ? s.varsayilan : kistir(oran * ic, s);
}
// Eski yan sütun tercihi ölçü şeridi ve orkestra bandının yoğunluğunu belirler.
export function solDarMi(kayit) { return kayit === 'dar'; }
// Ayırıcıda klavye: sohbet sağda olduğundan Sol ok sohbeti GENİŞLETİR. Dönüş: yeni genişlik ya da null (tuş bizim değil).
export function tusla(tus, shift, simdi, s) {
  const a = shift ? BUYUK_ADIM : ADIM;
  if (tus === 'ArrowLeft') return kistir(simdi + a, s);
  if (tus === 'ArrowRight') return kistir(simdi - a, s);
  if (tus === 'Home') return s.enCok;
  if (tus === 'End') return s.enAz;
  if (tus === 'Enter' || tus === ' ') return s.varsayilan;
  return null;
}
// Ray sayaçları: /api/durum yanıtı (app.js "maestro-durum") + altyapı listesindeki uyarı sayısı → [{ad, etiket, deger, duzey, ipucu}]
export function rayOgeleri(d, altyapiUyari) {
  const veriVar = d != null && altyapiUyari != null;
  d = d && typeof d === 'object' ? d : {};
  const yuzde = (v) => (Number.isFinite(v) ? Math.round(v) : null), esik = (v, u, k) => (v == null ? '' : v >= k ? 'kotu' : v >= u ? 'uyari' : '');
  const cpu = d.cpu == null ? null : yuzde(Number(d.cpu)), b = d.bellek || {};
  const kullanilanAlan = alan => Number.isFinite(alan?.toplam) && alan.toplam > 0 &&
    Number.isFinite(alan.bos) && alan.bos >= 0 && alan.bos <= alan.toplam ? alan.toplam - alan.bos : null;
  const kullanilan = kullanilanAlan(b);
  const bel = kullanilan == null ? null : yuzde(100 * kullanilan / b.toplam);
  const sic = d.sicaklik == null ? null : yuzde(Number(d.sicaklik));
  const diskKullanilan = kullanilanAlan(d.disk);
  const disk = diskKullanilan == null ? null : yuzde(100 * diskKullanilan / d.disk.toplam);
  const uyari = Math.max(0, Number(altyapiUyari) || 0);
  const gucUyarisi = Boolean(d.guc && d.guc !== '0x0');
  return [
    { ad: 'cpu', etiket: 'İşlemci', ornek: cpu, deger: cpu == null ? '–' : cpu + '%', duzey: esik(cpu, 70, 90), ipucu: 'İşlemci' + (cpu == null ? '' : ' yüzde ' + cpu) },
    { ad: 'bellek', etiket: 'Bellek', ornek: bel, saglik: kullanilan != null && kullanilan / b.toplam >= .9 ? 'Bellek yüksek / High memory' : '', deger: bel == null ? '–' : (kullanilan / 1024).toLocaleString('tr-TR', {maximumFractionDigits: 1}) + ' GB', duzey: esik(bel, 75, 90), ipucu: 'Bellek' + (bel == null ? '' : ' yüzde ' + bel) },
    { ad: 'disk', etiket: 'Disk', ornek: disk, deger: disk == null ? '–' : disk + '%', duzey: esik(disk, 75, 90), ipucu: disk == null ? 'Disk' : 'Disk yüzde ' + disk },
    { ad: 'sicaklik', etiket: 'Sıcaklık', ornek: sic, saglik: d.sicaklik >= 75 ? 'Sıcaklık yüksek / High temperature' : '', deger: sic == null ? '–' : sic + '°C', duzey: esik(sic, 65, 77), ipucu: 'Sıcaklık' + (sic == null ? '' : ' ' + sic + ' derece') },
    { ad: 'altyapi', etiket: 'Altyapı', saglik: gucUyarisi ? 'Güç uyarısı / Power warning' : '', deger: !veriVar ? '–' : uyari ? uyari + ' uyarı' : 'tamam', duzey: !veriVar ? '' : uyari ? 'uyari' : 'iyi', ipucu: !veriVar ? 'Altyapı verisi bekleniyor' : uyari ? 'Altyapıda ' + uyari + ' uyarı' : 'Altyapı sorunsuz' },
  ];
}
// Tek örnek de şeridin iki ucuna ulaşır. Dar dalgalanmalarda en az beş birimlik ölçek kullanılır.
export function kivilcimNoktalari(dizi) {
  if (dizi.length < 2) return '0,20 75,20';
  const alt = Math.min(...dizi), aralik = Math.max(5, Math.max(...dizi) - alt);
  return dizi.map((n, i) => Math.round(75 * i / (dizi.length - 1)) + ',' + Math.round(20 - 18 * (n - alt) / aralik)).join(' ');
}
// Telefonda klavye açılınca görünür alan (visualViewport) küçülür ama 100dvh küçülmez: kabuk görünür alanın yüksekliğini ve
// kaymasını alır, yazma kutusu klavyenin üstünde kalır. Telefon dışında, yakınlaştırmada (scale ≠ 1) ya da ölçü yoksa null (100dvh).
export function gorunurOlcu(genislik, vv) {
  if (kip(genislik) !== 'telefon' || !vv) return null;
  const yuk = Math.round(Number(vv.height)), olcek = Number(vv.scale) || 1;
  if (!(yuk > 0) || Math.abs(olcek - 1) > 0.01) return null;
  return { yuk: yuk + 'px', ust: Math.max(0, Math.round(Number(vv.offsetTop) || 0)) + 'px' };
}
// DUZEN-SAF-SON

// ====================================================================================================== sayfa (tarayıcı)
const ANAHTAR = { konsol: 'maestro.duzen.konsol', sol: 'maestro.duzen.sol', okuma: 'maestro.duzen.okuma' };
function kur() {
  const kok = document.documentElement, $ = (id) => document.getElementById(id);
  const kabuk = document.querySelector('.kabuk'), konsol = $('konsol'), ayirici = $('ayirici'), sol = $('sol'), dugme = $('solDugme'), okumaD = $('okumaDugme');
  if (!kabuk || !konsol || !ayirici || !sol) return;
  const oku = (k) => { try { return localStorage.getItem(k); } catch { return null; } };
  const yaz = (k, v) => { try { if (v == null || v === '') localStorage.removeItem(k); else localStorage.setItem(k, v); } catch { /* özel pencere: yalnız bu oturumda geçerli */ } };
  const hucreler = new Map();
  for (const dugme of document.querySelectorAll('.ray-oge')) {
    hucreler.set(dugme.dataset.ad, { dugme, deger: dugme.querySelector('b'),
      cizgi: dugme.querySelector('polyline'), dolgu: dugme.querySelector('polygon'), gecmis: [] });
    dugme.addEventListener('click', dugme.dataset.ad === 'altyapi' ? () => window.maestroAjanlar?.ac() : () => cekmece(true));
  }
  const altBilgi = $('altBilgi'), alt = altBilgi.parentNode, solRay = $('solRay'), orta = solRay.parentNode, sayac = $('sayac'), sayacYeri = sayac?.parentNode;
  let acan = null;
  const D = { oran: oranCoz(oku(ANAHTAR.konsol)), px: 0, s: { enAz: 0, enCok: 0, varsayilan: 0 }, ic: 0, kip: 'genis', surukle: null, son: null };
  const solDar = () => kok.dataset.sol === 'dar', okumaAcik = () => kok.dataset.okuma !== '0', cekmeceAcik = () => kok.dataset.cekmece === '1';
  const duyur = () => window.dispatchEvent(new CustomEvent('maestro-duzen', { detail: durum() }));
  function durum() { return { kip: D.kip, genislik: D.px, varsayilan: D.s.varsayilan, enAz: D.s.enAz, enCok: D.s.enCok, ozel: D.oran != null, solDar: solDar(), okuma: okumaAcik(), cekmece: cekmeceAcik() || !!kok.dataset.gorunum }; }

  // ---------- sohbet genişliği ----------
  function olc() {
    const cs = getComputedStyle(kabuk);
    D.kip = kip(window.innerWidth);
    D.ic = kabuk.clientWidth - (parseFloat(cs.paddingLeft) || 0) - (parseFloat(cs.paddingRight) || 0);
    const bosluk = parseFloat(cs.columnGap) || 0;
    D.s = sinirlar(D.ic, bosluk);
  }
  function boya(px) {
    D.px = px;
    kabuk.style.setProperty('--konsol-gen', px + 'px');
    ayirici.setAttribute('aria-valuemin', String(D.s.enAz)); ayirici.setAttribute('aria-valuemax', String(D.s.enCok)); ayirici.setAttribute('aria-valuenow', String(px));
    ayirici.setAttribute('aria-valuetext', 'Sohbet ' + px + ' piksel' + (D.oran == null && !D.surukle ? ' (varsayılan)' : ''));   // sürüklenirken ve bırakılınca artık varsayılan değildir
  }
  function solEsitle() {
    const dar = solDarMi(oku(ANAHTAR.sol));
    if (dar === solDar()) return;
    if (dar) kok.dataset.sol = 'dar'; else delete kok.dataset.sol;
    rayCiz();
  }
  // ---------- telefonda klavye: kabuk görünür alana oturur (index.html telefon bloğu --gorunur-yuk / --gorunur-ust okur) ----------
  const vv = window.visualViewport;
  function gorunurYaz() {
    const o = gorunurOlcu(window.innerWidth, vv);
    if (o && vv.height <= 600) kok.dataset.yazmaAlani = vv.height <= 360 ? 'dar' : 'kisa';
    else delete kok.dataset.yazmaAlani;
    if (o) { kok.style.setProperty('--gorunur-yuk', o.yuk); kok.style.setProperty('--gorunur-ust', o.ust); }
    else { kok.style.removeProperty('--gorunur-yuk'); kok.style.removeProperty('--gorunur-ust'); }
  }
  let gorunurT = 0;
  const gorunurSikistir = () => { cancelAnimationFrame(gorunurT); gorunurT = requestAnimationFrame(gorunurYaz); };
  if (vv) { vv.addEventListener('resize', gorunurSikistir); vv.addEventListener('scroll', gorunurSikistir); }
  function uygula() {
    solEsitle(); olc(); gorunurYaz();
    // Telefonda ölçü şeridi ve alt bilgi Sistem çekmecesine geçer (sohbete yer kalsın); geniş ekranda yerlerine döner.
    const telefon = D.kip === 'telefon', mobil = $('mobilBilgi'), bilgiYeri = telefon ? mobil : alt;
    if (altBilgi.parentNode !== bilgiYeri) bilgiYeri.append(altBilgi);
    if (solRay.parentNode !== (telefon ? mobil : orta)) { if (telefon) mobil.prepend(solRay); else orta.append(solRay); }
    if (sayac && sayac.parentNode !== (telefon ? mobil : sayacYeri)) { if (telefon) mobil.append(sayac); else sayacYeri.insertBefore(sayac, $('yanitSure')); }   // yanıt süresi satırı yazma kutusunun altında yer tutmasın
    if (D.kip === 'telefon') { kabuk.style.removeProperty('--konsol-gen'); D.px = 0; dugmeYaz(); duyur(); return; }
    boya(genislik(D.oran, D.s, D.ic)); dugmeYaz(); duyur();
  }
  function ayarla(px, kaydet) {               // elle ayar (sürükleme, klavye)
    olc(); if (D.kip === 'telefon') return;
    const v = kistir(px, D.s); boya(v);
    if (kaydet) { D.oran = oranCoz(oranYaz(v, D.ic)); yaz(ANAHTAR.konsol, oranYaz(v, D.ic)); duyur(); }
  }
  function sifirla() { D.oran = null; yaz(ANAHTAR.konsol, ''); uygula(); }

  ayirici.addEventListener('pointerdown', (e) => {
    if (e.button !== 0 && e.pointerType === 'mouse') return;
    e.preventDefault(); olc();
    D.surukle = { sag: konsol.getBoundingClientRect().right, kayma: e.clientX - konsol.getBoundingClientRect().left };
    try { ayirici.setPointerCapture(e.pointerId); } catch { /* */ }
    kok.dataset.surukle = '1';
  });
  ayirici.addEventListener('pointermove', (e) => { if (D.surukle) boya(kistir(D.surukle.sag - (e.clientX - D.surukle.kayma), D.s)); });
  const birak = (e) => {
    if (!D.surukle) return;
    D.surukle = null; delete kok.dataset.surukle;
    try { ayirici.releasePointerCapture(e.pointerId); } catch { /* */ }
    ayarla(D.px, true);
    boya(D.px);                                // erişilebilir metin kaydedilen oranla yeniden yazılır ("(varsayılan)" kalmasın; 2026-12-10)
  };
  ayirici.addEventListener('pointerup', birak); ayirici.addEventListener('pointercancel', birak);
  ayirici.addEventListener('dblclick', (e) => { e.preventDefault(); sifirla(); });
  ayirici.addEventListener('keydown', (e) => {
    if (e.altKey || e.ctrlKey || e.metaKey) return;
    olc(); const v = tusla(e.key, e.shiftKey, D.px || D.s.varsayilan, D.s);
    if (v == null) return;
    e.preventDefault();
    if (e.key === 'Enter' || e.key === ' ') sifirla(); else ayarla(v, true);
  });
  // Geçiş boyunca sütunları kullanılabilir ene uyarla, saklanan oranı koru.
  new ResizeObserver(() => {
    if (kip(window.innerWidth) !== 'genis' || D.surukle) return;
    olc(); boya(genislik(D.oran, D.s, D.ic));
  }).observe(kabuk);
  let boyutT = 0;
  window.addEventListener('resize', () => { cancelAnimationFrame(boyutT); boyutT = requestAnimationFrame(() => { if (D.kip !== kip(window.innerWidth) && cekmeceAcik()) cekmece(false); uygula(); }); });

  // ---------- Sistem çekmecesi ve şerit yoğunluğu ----------
  function dugmeYaz() {
    if (!dugme) return;
    dugme.setAttribute('aria-expanded', String(cekmeceAcik()));
    $('bant').setAttribute('aria-expanded', String(cekmeceAcik()));
  }
  function solAyarla(dar) {
    if (dar) kok.dataset.sol = 'dar'; else delete kok.dataset.sol;
    yaz(ANAHTAR.sol, dar ? 'dar' : 'acik');
    rayCiz(); uygula(); dugmeYaz();
  }
  function cekmece(ac) {
    if (ac === cekmeceAcik()) return;
    if (ac) { acan = document.activeElement; kok.dataset.cekmece = '1'; }
    else delete kok.dataset.cekmece;
    const ortulu = ac && kip(window.innerWidth) !== 'genis';
    $('cekmeceOrt').hidden = !ortulu;
    sol.setAttribute('aria-modal', String(ortulu));
    for (const alan of kabuk.children) {
      if (alan !== sol && alan !== $('cekmeceOrt')) alan.inert = ortulu;
    }
    if (ac) $('cekmeceKapat').focus();
    else if (acan?.isConnected) acan.focus();
    dugmeYaz(); duyur();
  }
  dugme.addEventListener('click', () => cekmece(!cekmeceAcik()));
  $('bant').addEventListener('click', () => cekmece(true));
  $('cekmeceOrt').addEventListener('click', () => cekmece(false));
  $('cekmeceKapat').addEventListener('click', () => cekmece(false));

  function gorunum(ad) {
    if (ad) kok.dataset.gorunum = ad;
    else delete kok.dataset.gorunum;
    yaz('maestro.duzen.genis', ad === 'genis' ? '1' : '');
    $('odakAc').setAttribute('aria-pressed', String(ad === 'odak'));
    $('genisAc').setAttribute('aria-pressed', String(ad === 'genis'));
    duyur();
  }
  for (const [id, ad] of [['odakAc', 'odak'], ['genisAc', 'genis']]) {
    $(id).addEventListener('click', () => gorunum(kok.dataset.gorunum === ad ? '' : ad));
  }
  // Odak hangi katmandaysa Escape orada tüketilir. Belgedeki pencere ve
  // görev işleyicileri, aynı tuşla arka plandaki bir pencereyi kapatmamalı.
  function gorunumuKapat(e) {
    if (e.key !== 'Escape' || e.isComposing || e.defaultPrevented || document.querySelector('dialog[open]')) return;
    if (cekmeceAcik() && sol.contains(e.target)) cekmece(false);
    else if (kok.dataset.gorunum && !cekmeceAcik()) {
      const dugme = $(kok.dataset.gorunum === 'odak' ? 'odakAc' : 'genisAc');
      gorunum(''); dugme.focus();
    } else return;
    e.preventDefault();
    e.stopPropagation();
  }
  kabuk.addEventListener('keydown', gorunumuKapat);

  function rayCiz(ornek = false) {
    // Bütün altyapı satırları sayılır (Tünel, Terminal, Güç, Yedek, Takas ve ağ özeti); ışığı iyi ya da soluk olmayan satır uyarıdır.
    // Ağ özeti hiç gelmese de temel satırlar sayılır: sayaç "bekleniyor"da takılı kalmaz.
    const satirlar = [...document.querySelectorAll('#altyapi li')];
    const uyarilar = satirlar.filter(li => li.querySelector('.n:not(.iyi):not(.soluk)'))
      .map(li => li.querySelector('.ad').textContent + ': ' + li.querySelector('.deger').textContent);
    for (const o of rayOgeleri(D.son, satirlar.length ? uyarilar.length : null)) {
      const hucre = hucreler.get(o.ad);
      hucre.deger.textContent = o.saglik ? o.deger + ' ⚠' : o.deger;
      hucre.dugme.dataset.duzey = o.saglik && o.duzey !== 'kotu' ? 'uyari' : o.duzey;
      const ozet = [o.ipucu, o.saglik].filter(Boolean).join(' · ');
      hucre.dugme.title = o.ad === 'altyapi' ? [ozet, ...uyarilar].join('\n') : ozet;
      hucre.dugme.setAttribute('aria-label', [o.etiket, o.deger, o.saglik].filter(Boolean).join(' '));
      if (!ornek || !hucre.cizgi || !Number.isFinite(o.ornek)) continue;
      hucre.gecmis.push(o.ornek);
      if (hucre.gecmis.length > 24) hucre.gecmis.shift();
      const noktalar = kivilcimNoktalari(hucre.gecmis);
      hucre.cizgi.setAttribute('points', noktalar);
      hucre.dolgu.setAttribute('points', noktalar + ' 75,22 0,22');
    }
  }
  window.addEventListener('maestro-durum', (e) => { D.son = e.detail; rayCiz(true); });
  new MutationObserver(() => rayCiz()).observe($('altyapi'), { childList: true, subtree: true, attributes: true });

  function bantYaz() {
    const uyeler = [...$('uyeler').querySelectorAll('.uye:not(.bos-liste)')];
    $('bantSayi').textContent = uyeler.filter(u => u.classList.contains('calisiyor')).length + '/' + uyeler.length;
    $('bantUyeler').replaceChildren(...uyeler.map(u => {
      const ad = document.createElement('span');
      const calisiyor = u.classList.contains('calisiyor');
      ad.textContent = u.querySelector('b')?.textContent || '';
      if (calisiyor) { ad.className = 'calisiyor'; ad.append(' · çalışıyor'); }
      ad.prepend($('uyeSimge').content.cloneNode(true));
      ad.title = u.title; return ad;
    }));
  }
  new MutationObserver(bantYaz).observe($('uyeler'), { childList: true });
  bantYaz();

  if (typeof PerformanceObserver !== 'undefined' && PerformanceObserver.supportedEntryTypes?.includes('resource')) {
    const sureler = [];
    new PerformanceObserver(liste => {
      for (const kayit of liste.getEntries()) {
        if (!new URL(kayit.name).pathname.endsWith('/api/durum') || !(kayit.duration > 0)) continue;
        sureler.push(kayit.duration);
        if (sureler.length > 5) sureler.shift();
        const sirali = [...sureler].sort((a, b) => a - b), orta = Math.floor(sirali.length / 2);
        const ortanca = (sirali[orta] + sirali[Math.floor((sirali.length - 1) / 2)]) / 2;
        $('yanitSure').textContent = Math.round(ortanca) + ' ms';
      }
    }).observe({ type: 'resource', buffered: true });
  }

  const gezinme = $('gezinme');
  const rotalar = { merkezAc: '', agAc: 'ajanlar', gorevlerAc: 'gorev', ofisAc: 'ofis', kutuphaneAc: 'kutuphane' };
  function etkinYaz() {
    const rota = location.hash.slice(1).split('/')[0];
    for (const [id, yol] of Object.entries(rotalar)) {
      if (yol === rota) $(id)?.setAttribute('aria-current', 'page');
      else $(id)?.removeAttribute('aria-current');
    }
  }
  function gezinmeKur() {
    const onay = $('onaylarAc');
    if (onay && onay.parentNode !== gezinme.parentNode) gezinme.after(onay);
    const dugmeler = Object.keys(rotalar).map($);
    const gelen = dugmeler.filter(Boolean);
    if (gelen.some((d, i) => gezinme.children[i] !== d)) gezinme.append(...gelen);
    if (dugmeler.every(Boolean)) { kok.dataset.gezinme = 'hazir'; gozlem.disconnect(); }
    etkinYaz();
  }
  const gozlem = new MutationObserver(gezinmeKur);
  function gezinmeBaslat() {
    gozlem.observe(gezinme.parentNode, { childList: true, subtree: true });
    gezinmeKur();
  }
  if (document.readyState === 'loading' || (document.readyState === 'interactive' && !performance.getEntriesByType('navigation')[0]?.domContentLoadedEventStart)) {
    document.addEventListener('DOMContentLoaded', gezinmeBaslat, { once: true });
  } else gezinmeBaslat();
  window.addEventListener('hashchange', etkinYaz);
  document.addEventListener('close', () => requestAnimationFrame(etkinYaz), true);
  document.addEventListener('click', () => requestAnimationFrame(etkinYaz));
  // Modüller paneli açarken adresi replaceState ile yazar (hashchange yayılmaz).
  new MutationObserver(etkinYaz).observe(document.body, { subtree: true, attributes: true, attributeFilter: ['open', 'aria-expanded'] });
  $('merkezAc').addEventListener('click', () => {
    for (const d of document.querySelectorAll('dialog[open]')) d.close();
    window.maestroPencere?.hepsiniKapat(true);
    for (const d of document.querySelectorAll('.pm .pm-bas .kapat')) d.click();
    window.maestroGorevler?.kapat(); cekmece(false); gorunum('');
    history.replaceState(null, '', location.pathname + location.search);
    etkinYaz(); $('merkezAc').focus(); $('sahne').scrollIntoView({ block: 'nearest' });
  });
  $('yeniSohbet').addEventListener('click', () => {
    if (window.confirm('Sohbet geçmişi temizlensin mi? / Clear this conversation?')) $('sifirla').click();
  });
  const durumYaz = () => {
    $('dinlemeAc').setAttribute('aria-pressed', $('mik').getAttribute('aria-pressed') || 'false');
    $('dinlemeAc').disabled = $('mik').disabled;
    if (!kok.dataset.holo) {
      $('sahneDurum').textContent = [$('cekirdek').textContent, $('cekirdekAlt').textContent.trim()].filter(Boolean).join(' · ');
      const kip = window.maestroCekirdek?.mod;
      const ad = ({ bos: 'Hazır', dusunuyor: 'Düşünme', konusuyor: 'Konuşma', duyuyor: 'Duyuyor', dinliyor: 'Dinliyor', uyku: 'Beklemede' })[kip];
      $('webglKip').textContent = ad || '';
      $('webglKip').hidden = !ad;
    }
  };
  const durumGozlem = new MutationObserver(durumYaz);
  durumGozlem.observe($('cekirdek').parentNode, { childList: true, subtree: true, characterData: true });
  durumGozlem.observe($('konsolDurum'), { childList: true, subtree: true });
  durumGozlem.observe(document.body, { attributes: true, attributeFilter: ['data-ses'] });
  durumGozlem.observe($('mik'), { attributes: true, attributeFilter: ['aria-pressed', 'disabled'] });
  $('dinlemeAc').addEventListener('click', () => $('mik').click());
  durumYaz();
  if (oku('maestro.duzen.genis') === '1') {
    gorunum('genis');
    if (document.activeElement === document.body) $('genisAc').focus({ preventScroll: true });
  }

  const akis = $('akis'), altaIn = $('altaIn');
  // Geçmiş yalnız kullanıcı YUKARI kaydırınca okunuyor sayılır (2026-12-28). Kaydırma olayı geç gelir: o arada yanıt uzarsa ya da klavye açılıp
  // akış kısalırsa "dipte değil" görünür; eskiden bu da yukarı kaydırma sayılıyor, sohbet son iletiyi izlemeyi bırakıyordu.
  // Yavaş kaydırmada kare başına bir pikselden az gidilir: en son dipteki yere göre ölçülür, önceki kareye göre değil.
  let sonUst = 0;
  function kaydirmaYaz() {
    if (!akis.clientHeight) return;
    const dipte = akis.scrollHeight - akis.clientHeight - akis.scrollTop <= 8, yukari = akis.scrollTop < sonUst - 8;
    if (dipte) akis.dataset.gecmisOkunuyor = '0';
    else if (yukari) akis.dataset.gecmisOkunuyor = '1';
    else if (akis.dataset.gecmisOkunuyor !== '1' && akis.scrollTop >= sonUst) akis.scrollTop = akis.scrollHeight;
    if (dipte) sonUst = Math.max(0, akis.scrollHeight - akis.clientHeight); else if (yukari || akis.scrollTop > sonUst) sonUst = akis.scrollTop;
    altaIn.hidden = akis.dataset.gecmisOkunuyor !== '1';
  }
  akis.addEventListener('scroll', kaydirmaYaz, { passive: true });
  altaIn.addEventListener('click', () => {
    akis.focus({ preventScroll: true });
    akis.scrollTop = akis.scrollHeight;
    kaydirmaYaz();
  });
  new ResizeObserver(() => {
    if (akis.dataset.gecmisOkunuyor !== '1') akis.scrollTop = akis.scrollHeight;
    kaydirmaYaz();
  }).observe(akis);

  // ---------- geniş okuma ----------
  function okumaAyarla(acik) {
    if (acik) delete kok.dataset.okuma; else kok.dataset.okuma = '0';
    yaz(ANAHTAR.okuma, acik ? '' : '0');
    if (okumaD) okumaD.setAttribute('aria-pressed', String(acik));
    duyur();
  }
  if (okumaD) { okumaD.setAttribute('aria-pressed', String(okumaAcik())); okumaD.addEventListener('click', () => okumaAyarla(!okumaAcik())); }

  rayCiz(); uygula(); dugmeYaz();
  window.maestroDuzen = { durum, sifirla, solDar: (v) => solAyarla(!!v), okuma: (v) => okumaAyarla(!!v), cekmece: (v) => cekmece(!!v), uygula };
}
if (typeof document !== 'undefined' && typeof window !== 'undefined' && document.body && document.documentElement.dataset.masa !== '1') kur();
