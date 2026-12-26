// gor-gorsel.js — Kütüphane "gorsel" görünümü (tembel modül): yakınlaştırma / kaydırma, sığdır / %100, saydam zemin için dama deseni,
// ölçü bilgisi. Görsel YALNIZ <img> ile gösterilir (SVG dahil: o bağlamda betik çalışmaz, dış kaynak yüklenmez; satır içi SVG yok).
// SVG'de servisin temizlenmiş ikizi (svgt) kullanılır; özgün dosya yalnız indirilir.
const ENK = 0.02, ENB = 32;
export function sigdir(gw, gh, kw, kh, bosluk = 24) {    // görseli alana sığdıran ölçek (büyütmez) ve ortalayan kayma
  if (!(gw > 0 && gh > 0 && kw > 0 && kh > 0)) return { olcek: 1, x: 0, y: 0 };
  const olcek = Math.min(1, Math.max(ENK, Math.min((kw - bosluk) / gw, (kh - bosluk) / gh)));
  return { olcek, x: (kw - gw * olcek) / 2, y: (kh - gh * olcek) / 2 };
}
export function yakinlas(d, carpan, px, py) {            // (px, py) alan noktasını yerinde tutarak ölçekle
  const olcek = Math.min(ENB, Math.max(ENK, d.olcek * carpan)), k = olcek / d.olcek;
  return { olcek, x: px - (px - d.x) * k, y: py - (py - d.y) * k };
}
export function sinirla(d, gw, gh, kw, kh) {             // görsel alandan büsbütün çıkmasın (en az 40 px görünür kalır)
  const w = gw * d.olcek, hh = gh * d.olcek, pay = 40;
  return { olcek: d.olcek, x: Math.min(kw - pay, Math.max(pay - w, d.x)), y: Math.min(kh - pay, Math.max(pay - hh, d.y)) };
}

export function zeminSec(ipucu, alt, ic) {               // 'beyaz' | 'saydam': servis ipucu → sınıf (cad / vektor) → saydam
  if (ipucu === 'beyaz' || ipucu === 'saydam') return ipucu;
  return !ic && (alt === 'cad' || alt === 'vektor') ? 'beyaz' : 'saydam';
}
export async function ac(c) {
  const { h, kok } = c;
  let bitti = false, d = { olcek: 1, x: 0, y: 0 }, sigdirildi = true, gw = 0, gh = 0;   // gw × gh: çizim ölçüsü (vektörde 1200 px'e ölçeklenmiş)
  const im = h('img', { class: 'kt-gorsel-im', alt: c.ic ? c.kaynak.ad : (c.kart.baslik || 'Görsel'), draggable: 'false', decoding: 'async' });
  const alan = h('div', { class: 'kt-gorsel-alan', tabindex: '0', 'data-oklar': '1', 'aria-label': 'Görsel: fare tekerleği ya da + / − ile yakınlaş, sürükleyerek kaydır' }, im);
  const bilgi = h('span', { class: 'kt-arac-bilgi' }, 'yükleniyor…');
  const dugme = (ad, baslik, is) => h('button', { type: 'button', class: 'kt-hap', title: baslik, on: { click: is } }, ad);
  const olc = () => [alan.clientWidth, alan.clientHeight];
  // Çizim ikizinde (DXF / CDR → SVG) gerçek ölçü servisin ölçümünden, BİRİMİYLE (v5): "5,24 × 4,25 inç"; piksel oranı ölçü değildir.
  const cizim = !c.ic && c.kart && (c.kart.alt === 'cad' || c.kart.alt === 'vektor') && typeof c.olcuYazi === 'function' ? c.olcuYazi(c.kart.olcum && (c.kart.olcum.birim || c.kart.olcum.en_mm) ? c.kart.olcum : null) : '';
  const uygula = () => { im.style.transform = `translate(${Math.round(d.x)}px,${Math.round(d.y)}px) scale(${d.olcek})`;
    bilgi.textContent = gw ? [(gw === im.naturalWidth ? `${gw} × ${gh} px` : cizim ? 'çizim ' + cizim : `vektör · oran ${im.naturalWidth}:${im.naturalHeight}`), `%${Math.round(d.olcek * 100)}`].join(' · ') : '';
    kok.dataset.olcu = cizim; };
  const sigdirYap = () => { const [kw, kh] = olc(); d = sigdir(gw, gh, kw, kh); sigdirildi = true; uygula(); };
  const olcekle = (carpan, px, py) => { const [kw, kh] = olc(); d = sinirla(yakinlas(d, carpan, px == null ? kw / 2 : px, py == null ? kh / 2 : py), gw, gh, kw, kh); sigdirildi = false; uygula(); };
  const tam = () => { const [kw, kh] = olc(); d = { olcek: 1, x: (kw - gw) / 2, y: (kh - gh) / 2 }; d = sinirla(d, gw, gh, kw, kh); sigdirildi = false; uygula(); };
  // Zemin: çizim ikizleri (DXF / CDR → SVG) saydam zeminde siyah çizgidir, koyu konsolda görünmez: beyaz kart üstünde gösterilir. Servis `zemin` ipucu
  // verdiyse o; vermediyse CAD / vektör sınıfında beyaz. Düğme beyaz ↔ saydam (damalı) arasında değiştirir.
  im.dataset.zemin = zeminSec(c.zemin, c.kart && c.kart.alt, c.ic);
  const zeminD = dugme('Zemin: ' + (im.dataset.zemin === 'beyaz' ? 'beyaz' : 'saydam'), 'Zemini değiştir (beyaz / saydam)', () => { im.dataset.zemin = im.dataset.zemin === 'beyaz' ? 'saydam' : 'beyaz'; zeminD.textContent = 'Zemin: ' + (im.dataset.zemin === 'beyaz' ? 'beyaz' : 'saydam'); });
  kok.replaceChildren(alan, h('div', { class: 'kt-arac' }, dugme('Sığdır', 'Alana sığdır (0)', sigdirYap), dugme('%100', 'Gerçek boyut (1)', tam), dugme('−', 'Uzaklaş (−)', () => olcekle(1 / 1.25)), dugme('+', 'Yakınlaş (+)', () => olcekle(1.25)), zeminD, bilgi));

  alan.addEventListener('wheel', (e) => { if (!im.naturalWidth) return; e.preventDefault(); const r = alan.getBoundingClientRect(); olcekle(Math.exp(-e.deltaY * (e.ctrlKey ? 0.01 : 0.0018)), e.clientX - r.left, e.clientY - r.top); }, { passive: false });
  const isaret = new Map(); let ilkAra = 0;
  alan.addEventListener('pointerdown', (e) => { alan.setPointerCapture(e.pointerId); isaret.set(e.pointerId, [e.clientX, e.clientY]); ilkAra = 0; alan.classList.add('kt-tutuldu'); });
  alan.addEventListener('pointermove', (e) => {
    const once = isaret.get(e.pointerId); if (!once || !im.naturalWidth) return;
    isaret.set(e.pointerId, [e.clientX, e.clientY]);
    const [kw, kh] = olc();
    if (isaret.size === 1) { d = sinirla({ olcek: d.olcek, x: d.x + e.clientX - once[0], y: d.y + e.clientY - once[1] }, gw, gh, kw, kh); sigdirildi = false; uygula(); return; }
    const [a, b] = [...isaret.values()], ara = Math.hypot(a[0] - b[0], a[1] - b[1]), r = alan.getBoundingClientRect();   // iki parmak: kıstırma
    if (ilkAra) olcekle(ara / ilkAra, (a[0] + b[0]) / 2 - r.left, (a[1] + b[1]) / 2 - r.top);
    ilkAra = ara;
  });
  const birak = (e) => { isaret.delete(e.pointerId); ilkAra = 0; if (!isaret.size) alan.classList.remove('kt-tutuldu'); };
  alan.addEventListener('pointerup', birak); alan.addEventListener('pointercancel', birak);
  alan.addEventListener('dblclick', (e) => { const r = alan.getBoundingClientRect(); if (sigdirildi || d.olcek < 1) { tam(); if (d.olcek === 1) olcekle(1, e.clientX - r.left, e.clientY - r.top); } else sigdirYap(); });
  alan.addEventListener('keydown', (e) => {
    const adim = 60, [kw, kh] = olc(), kay = (x, y) => { d = sinirla({ olcek: d.olcek, x: d.x + x, y: d.y + y }, gw, gh, kw, kh); sigdirildi = false; uygula(); };
    const is = { '+': () => olcekle(1.25), '=': () => olcekle(1.25), '-': () => olcekle(1 / 1.25), 0: sigdirYap, 1: tam, ArrowLeft: () => kay(adim, 0), ArrowRight: () => kay(-adim, 0), ArrowUp: () => kay(0, adim), ArrowDown: () => kay(0, -adim) }[e.key];
    if (is && !e.ctrlKey && !e.metaKey && !e.altKey) { e.preventDefault(); is(); }
  });
  const gozlem = typeof ResizeObserver === 'function' ? new ResizeObserver(() => { if (im.naturalWidth && sigdirildi) sigdirYap(); }) : null; if (gozlem) gozlem.observe(alan);

  let url = '';
  try { url = await c.kaynak.url(); } catch (e) { c.ileti('Görsel açılamadı', String(e.message || e)); return null; }
  if (bitti) return null;
  await new Promise((tamam) => { im.addEventListener('load', tamam, { once: true }); im.addEventListener('error', tamam, { once: true }); im.src = url; });
  if (!im.naturalWidth) { c.ileti('Görsel yüklenemedi', 'Dosya bozuk olabilir ya da tarayıcı bu biçimi çizemiyor; indirip açabilirsiniz.'); return null; }
  const vektor = !!(c.gor && c.gor.vektor) || /\.svg$/i.test(c.kaynak.ad || ''), k = vektor ? 1200 / Math.max(im.naturalWidth, im.naturalHeight) : 1;   // SVG'nin doğal ölçüsü keyfîdir: geniş çizilir
  gw = Math.round(im.naturalWidth * k); gh = Math.round(im.naturalHeight * k); im.style.width = gw + 'px'; im.style.height = gh + 'px';
  sigdirYap();
  return () => { bitti = true; if (gozlem) gozlem.disconnect(); im.removeAttribute('src'); };
}
