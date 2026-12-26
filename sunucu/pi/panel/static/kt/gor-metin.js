// gor-metin.js — Kütüphane "metin" görünümü (tembel modül): düz metin, kod, json, yaml, md, log; salt okunur.
// Satır numaraları (CSS sayacı), satır kaydırma düğmesi, arama, sözdizimi vurgusu (highlight.js 11.11.1, yerel, yalnız gerektiğinde),
// Markdown için "işlenmiş / kaynak" (konsolun kendi mdCiz'i), JSON için biçimleme. Boyut sınırı: ilk 2 MB / ilk 5000 satır gösterilir.
// GÜVENLİK: dosya içeriği HİÇBİR yerde innerHTML ile basılmaz. highlight.js'in HTML çıktısı kullanılmaz; ayrıştırma ağacı
// (belirteçler) gezilip her parça METİN DÜĞÜMÜ olarak eklenir, yalnız sınıf adları (hljs-…) bizden gelir.
export const AZAMI_BAYT = 2 * 1024 * 1024, AZAMI_SATIR = 5000, VURGU_SINIR = 400 * 1024;
const HLJS = './v/highlight-11.11.1/';
export function sinifAdi(kapsam) {                       // "title.function" → "hljs-title function_" (highlight.js'in kendi kuralı); dil kapsamı → ''
  const s = String(kapsam || '');
  if (!s || s.startsWith('language:') || !/^[A-Za-z0-9_.-]{1,60}$/.test(s)) return '';
  const p = s.split('.');
  return ['hljs-' + p[0], ...p.slice(1).map((x, i) => x + '_'.repeat(i + 1))].join(' ');
}
export function satirlaraBol(kok) {                      // belirteç ağacı → satırlar: [[{m: metin, s: sınıf}]] (satır sonları ağacın her derinliğinde bölünür)
  const satirlar = [[]];
  const yuru = (d, sinif) => {
    for (const c of (d && d.children) || []) {
      if (typeof c === 'string') { const p = c.split('\n'); p.forEach((m, i) => { if (i) satirlar.push([]); if (m) satirlar[satirlar.length - 1].push({ m, s: sinif }); }); }
      else if (c && typeof c === 'object') yuru(c, [sinif, sinifAdi(c.scope)].filter(Boolean).join(' '));
    }
  };
  yuru(kok, '');
  return satirlar;
}
export function duzSatirlar(metin) { return String(metin).split('\n').map((m) => (m ? [{ m, s: '' }] : [])); }
export function kirp(metin, azami = AZAMI_SATIR) {       // ilk N satır; {metin, satir, kesik}
  let i = -1, n = 0;
  while (n < azami && (i = metin.indexOf('\n', i + 1)) >= 0) n++;
  return i >= 0 && n >= azami ? { metin: metin.slice(0, i), satir: n, kesik: true } : { metin, satir: n + 1, kesik: false };
}
export function aramaBul(satirlar, sorgu, azami = 2000) {  // [{satir, bas, son}] (büyük/küçük harfe bakmaz); satirlar: düz metin dizisi
  const q = String(sorgu || '').toLocaleLowerCase('tr'), l = [];
  if (!q) return l;
  for (let i = 0; i < satirlar.length && l.length < azami; i++) {
    const s = satirlar[i].toLocaleLowerCase('tr'); let k = -1;
    if (s.length !== satirlar[i].length) continue;                       // harf katlama uzunluğu değiştirdiyse (İ → i̇) konumlar kayar: o satır atlanır
    while ((k = s.indexOf(q, k + 1)) >= 0 && l.length < azami) l.push({ satir: i, bas: k, son: k + q.length });
  }
  return l;
}
async function oku(url) {                                // akıştan en çok AZAMI_BAYT okur (fazlası indirilmez); {metin, kesik, durum}
  const r = await fetch(url, { credentials: 'same-origin', cache: 'no-store' });
  if (!r.ok || !r.body) return { metin: '', kesik: false, durum: r.status };
  const okur = r.body.getReader(), parca = []; let n = 0, kesik = false;
  for (;;) {
    const { done, value } = await okur.read(); if (done) break;
    if (n + value.length > AZAMI_BAYT) { parca.push(value.subarray(0, AZAMI_BAYT - n)); n = AZAMI_BAYT; kesik = true; okur.cancel().catch(() => {}); break; }
    parca.push(value); n += value.length;
  }
  const b = new Uint8Array(n); let k = 0; for (const p of parca) { b.set(p, k); k += p.length; }
  return { metin: new TextDecoder('utf-8', { fatal: false }).decode(b).replace(/\r\n?/g, '\n').replace(/^﻿/, ''), kesik, durum: 200 };
}
let hljsSozu = null;
export async function vurgula(metin, dil) {                     // → belirteç satırları ya da null (dil yok / kitaplık yüklenemedi / ağaç okunamadı)
  if (!dil || metin.length > VURGU_SINIR) return null;
  try {
    hljsSozu = hljsSozu || import(HLJS + 'highlight.min.js').then((m) => m.default);
    const hljs = await hljsSozu;
    if (!hljs.getLanguage(dil) && (dil === 'dockerfile' || dil === 'powershell')) hljs.registerLanguage(dil, (await import(HLJS + dil + '.min.js')).default);
    if (!hljs.getLanguage(dil)) return null;
    const s = hljs.highlight(metin, { language: dil, ignoreIllegals: true }), kok = s && s._emitter && s._emitter.rootNode;
    return kok && Array.isArray(kok.children) ? satirlaraBol(kok) : null;
  } catch { hljsSozu = null; return null; }
}

export async function ac(c) {
  const { h, kok } = c;
  let bitti = false, sar = false, kip = 'kaynak', satirDugum = [], duz = [], es = [], esNo = -1;
  let ham = null;
  if (typeof c.kaynak.metin === 'function') {             // metin sunucuda hazır (dosyadan çıkarılmış / OCR metni): adres yok
    try { ham = { metin: String(await c.kaynak.metin()).replace(/\r\n?/g, '\n'), kesik: false, durum: 200 }; } catch (e) { c.ileti('Metin açılamadı', String(e.message || e)); return null; }
  } else {
    let url = '';
    try { url = await c.kaynak.url(); } catch (e) { c.ileti('Metin açılamadı', String(e.message || e)); return null; }
    try { ham = await oku(url); } catch { ham = { metin: '', kesik: false, durum: 0 }; }
  }
  if (!c.gecerli()) return null;
  if (ham.durum !== 200) { c.ileti('Metin açılamadı', ham.durum === 403 ? 'Bağlantının süresi doldu; belgeyi yeniden açın.' : 'Dosya okunamadı (HTTP ' + ham.durum + ').'); return null; }
  const bicim = String(c.kaynak.bicim || '').toLowerCase(), md = bicim === 'md' || /\.(md|markdown)$/i.test(c.kaynak.ad), dil = c.kaynak.dil || (md ? 'markdown' : '');
  let metin = ham.metin, bicimli = false;
  if ((dil === 'json' || bicim === 'json') && !ham.kesik && metin.length < 1024 * 1024 && !metin.includes('\n', metin.indexOf('\n') + 1)) {   // tek / iki satırlık JSON: okunur hâle getir
    try { metin = JSON.stringify(JSON.parse(metin), null, 2); bicimli = true; } catch { /* geçerli JSON değil: olduğu gibi */ }
  }
  const k = kirp(metin), kesik = ham.kesik || k.kesik;
  metin = k.metin; duz = metin.split('\n');

  const kod = h('div', { class: 'kt-kod', role: 'document', tabindex: '0', 'aria-label': 'Dosya içeriği' });
  const islenmis = h('div', { class: 'kt-md-kap', hidden: true }, h('div', { class: 'md' }));
  const ara = h('input', { type: 'search', class: 'kt-ara kt-kod-ara', placeholder: 'Metinde ara', 'aria-label': 'Metinde ara', autocomplete: 'off', spellcheck: 'false', maxlength: '200' });
  const sayac = h('span', { class: 'kt-arac-bilgi', 'aria-live': 'polite' });
  const dugme = (ad, baslik, is, basili) => h('button', { type: 'button', class: 'kt-hap', title: baslik, 'aria-pressed': basili == null ? null : String(basili), on: { click: is } }, ad);
  const sarD = dugme('Satır kaydır', 'Uzun satırları kaydır', () => { sar = !sar; kod.classList.toggle('kt-sar', sar); sarD.setAttribute('aria-pressed', String(sar)); }, false);
  const kipD = md ? dugme('İşlenmiş', 'Markdown: işlenmiş / kaynak', () => kipSec(kip === 'kaynak' ? 'islenmis' : 'kaynak'), false) : null;
  const kopya = navigator.clipboard ? dugme('Kopyala', 'Gösterilen metni panoya kopyala', async () => { try { await navigator.clipboard.writeText(metin); kopya.textContent = 'Kopyalandı'; } catch { kopya.textContent = 'Kopyalanamadı'; } setTimeout(() => { kopya.textContent = 'Kopyala'; }, 1600); }) : null;
  const bilgi = h('span', { class: 'kt-arac-bilgi' }, [duz.length + ' satır', dil && dil !== 'markdown' ? dil : '', bicimli ? 'biçimlendi' : ''].filter(Boolean).join(' · '));
  const uyari = kesik ? h('div', { class: 'kt-kesik', role: 'note' }, h('span', null, `İlk ${duz.length.toLocaleString('tr-TR')} satır gösteriliyor${ham.kesik ? ' (dosyanın ilk 2 MB\'ı)' : ''}. Tamamı için dosyayı indirin.`),
    h('button', { type: 'button', class: 'kt-btn', on: { click: () => c.indir() } }, 'İndir')) : null;
  kok.replaceChildren(...[h('div', { class: 'kt-arac kt-arac-ust' }, h('label', { class: 'kt-ara-kutu' }, c.simge('ara'), ara), sayac, kipD, sarD, kopya, bilgi), uyari, kod, islenmis].filter(Boolean));

  function satirCiz(satirlar) {                           // her satır bir <div>; parçalar metin düğümü (vurgulu parça <span class="hljs-…">)
    const f = document.createDocumentFragment(); satirDugum = [];
    for (const s of satirlar) {
      const d = document.createElement('div'); d.className = 'kt-satir';
      for (const p of s) { if (p.s) { const e = document.createElement('span'); e.className = p.s; e.textContent = p.m; d.append(e); } else d.append(document.createTextNode(p.m)); }
      if (!s.length) d.append(document.createTextNode(''));
      satirDugum.push(d); f.append(d);
    }
    kod.replaceChildren(f);
    kod.style.setProperty('--kt-hane', String(String(satirlar.length).length));
  }
  satirCiz(duzSatirlar(metin));
  vurgula(metin, dil).then((s) => { if (s && !bitti && c.gecerli() && s.length === duz.length) { satirCiz(s); if (ara.value) aramaYap(); } });

  // ---- arama: eşleşmeler CSS Custom Highlight ile boyanır (DOM değişmez); yoksa eşleşen satır işaretlenir ----
  const VURGU = typeof CSS !== 'undefined' && CSS.highlights && typeof Highlight === 'function';
  function aralik(e) {                                    // satır içi konum → Range (satırın metin düğümleri gezilir)
    const y = document.createTreeWalker(satirDugum[e.satir], NodeFilter.SHOW_TEXT), r = document.createRange(); let n = 0, d, bas = false;
    while ((d = y.nextNode())) {
      const u = d.nodeValue.length;
      if (!bas && e.bas < n + u) { r.setStart(d, e.bas - n); bas = true; }
      if (bas && e.son <= n + u) { r.setEnd(d, e.son - n); return r; }
      n += u;
    }
    return null;
  }
  function aramaTemizle() { if (VURGU) { CSS.highlights.delete('kt-ara'); CSS.highlights.delete('kt-ara-secili'); } kod.querySelectorAll('.kt-eslesme,.kt-eslesme-secili').forEach((d) => d.classList.remove('kt-eslesme', 'kt-eslesme-secili')); }
  function aramaYap() {
    aramaTemizle(); es = aramaBul(duz, ara.value.trim()); esNo = es.length ? 0 : -1;
    if (VURGU && es.length) CSS.highlights.set('kt-ara', new Highlight(...es.map(aralik).filter(Boolean)));
    else es.forEach((e) => satirDugum[e.satir].classList.add('kt-eslesme'));
    git(0, true);
  }
  function git(yon, ilk) {
    if (!es.length) { sayac.textContent = ara.value.trim() ? 'eşleşme yok' : ''; return; }
    if (!ilk) esNo = (esNo + yon + es.length) % es.length;
    const e = es[esNo], d = satirDugum[e.satir];
    kod.querySelectorAll('.kt-eslesme-secili').forEach((x) => x.classList.remove('kt-eslesme-secili')); d.classList.add('kt-eslesme-secili');
    if (VURGU) { const r = aralik(e); if (r) CSS.highlights.set('kt-ara-secili', new Highlight(r)); }
    d.scrollIntoView({ block: 'center', inline: 'nearest' });
    sayac.textContent = `${esNo + 1} / ${es.length}${es.length >= 2000 ? '+' : ''}`;
  }
  let araZ = 0;
  ara.addEventListener('input', () => { clearTimeout(araZ); araZ = setTimeout(() => { if (kip !== 'kaynak') kipSec('kaynak'); aramaYap(); }, 160); });
  ara.addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); if (es.length) git(e.shiftKey ? -1 : 1); } else if (e.key === 'Escape' && ara.value) { e.stopPropagation(); e.preventDefault(); ara.value = ''; aramaYap(); } });
  function kipSec(yeni) {
    kip = yeni; kod.hidden = kip !== 'kaynak'; islenmis.hidden = kip === 'kaynak'; sarD.hidden = kip !== 'kaynak';
    if (kipD) { kipD.setAttribute('aria-pressed', String(kip === 'islenmis')); }
    if (kip === 'islenmis' && !islenmis.dataset.cizildi) { islenmis.dataset.cizildi = '1'; try { c.mdCiz(islenmis.firstChild, metin); } catch { islenmis.firstChild.textContent = metin; } }
  }
  if (md && !c.gor.dil) kipSec('islenmis');
  return () => { bitti = true; clearTimeout(araZ); aramaTemizle(); };
}
