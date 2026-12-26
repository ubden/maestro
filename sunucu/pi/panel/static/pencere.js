// Maestro gösterim pencereleri: Maestro'nun (maestro-goster) ya da kullanıcının açtığı, sürüklenebilir ve boyutlanabilir pencereler.
// Türler: gorsel, video, ses (2026-12-02: ses dosyası), tablo, grafik, formul, metin, html. Birden çok pencere aynı anda açık kalabilir.
// Ses ucu televizyonken (ya da "bunu televizyonda göster" / maestro-goster --tv) aynı pencere televizyonda da gösterilir (tv.js panosu).
// Sunucudan gelen olaylar konsol.js tarafından 'maestro-pencere' olayıyla iletilir: pencere_ac | pencere_kapat | pencereler.
const NS = 'http://www.w3.org/2000/svg';
const el = (ad, sinif, metin) => { const e = document.createElement(ad); if (sinif) e.className = sinif; if (metin != null) e.textContent = metin; return e; };
const svg = (ad, oz = {}) => { const e = document.createElementNS(NS, ad); for (const k in oz) e.setAttribute(k, oz[k]); return e; };
const dar = () => matchMedia('(max-width: 720px)').matches;
// Renkler index.html :root'tan okunur (tek yer): grafik dizisi --grafik-1..8, eksen ve yazı metin/çizgi değerleri.
const tok = (ad) => getComputedStyle(document.documentElement).getPropertyValue(ad).trim();
const RENKLER = Array.from({ length: 8 }, (_, i) => '--grafik-' + (i + 1));   // değerler çizim anında tok() ile okunur
const grafikRengi = (i) => tok(RENKLER[i % RENKLER.length]) || '#00D4FF';

const stil = document.createElement('style');
stil.textContent = `
.mp-katman{position:fixed;inset:0 auto auto 0;z-index:500}
.mp{position:fixed;display:flex;flex-direction:column;min-width:240px;min-height:140px;max-width:calc(100vw - 12px);max-height:calc(100dvh - 12px);
  background:var(--yuzey-1);border:1px solid var(--cizgi-2);border-radius:var(--r-4);box-shadow:var(--golge);
  color:var(--metin);font:var(--fs-3)/1.5 var(--yazi-govde);resize:both;overflow:hidden;animation:mpBelir 180ms var(--egri)}
.mp.odak{border-color:var(--vurgu-orta)}
.mp.tam{left:6px!important;top:6px!important;width:calc(100vw - 12px)!important;height:calc(100dvh - 12px)!important;resize:none}
@keyframes mpBelir{from{opacity:0;transform:translateY(6px)}to{opacity:1;transform:none}}
.mp-bas{display:flex;flex-wrap:wrap;align-items:center;gap:var(--a-2);padding:6px 6px 6px var(--a-3);border-bottom:1px solid var(--cizgi);cursor:grab;user-select:none;touch-action:none;flex:none;background:var(--yuzey-0)}
.mp-bas:active{cursor:grabbing}
.mp-tur{font:600 var(--fs-1) var(--yazi-ust);letter-spacing:var(--harf-etiket);text-transform:uppercase;color:var(--vurgu);flex:none}
.mp-ad{flex:1 1 8ch;min-width:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;font:600 var(--fs-4)/1.3 var(--yazi-baslik)}
.mp-bas button{flex:none;width:var(--dokunma);height:var(--dokunma);margin:0;border:1px solid transparent;background:none;color:var(--metin-2);font:15px/1 var(--yazi-govde);cursor:pointer;border-radius:var(--r-1)}
.mp-bas button:hover{color:var(--metin);background:var(--yuzey-3)}
.mp-bas button.kapat:hover{color:var(--hata);border-color:var(--hata-orta)}
.mp-bas button:focus-visible{outline:2px solid var(--vurgu);outline-offset:-2px}
.mp-arac{display:flex;gap:2px;flex:none}
.mp-bas .mp-arac button:disabled{opacity:.35;cursor:default;background:none}
.mp-ipucu{color:var(--metin-3,var(--metin-2));font-style:italic}
.mp-govde{flex:1;min-height:0;overflow:auto;position:relative;scrollbar-width:thin}
.mp-alt{flex:none;padding:6px var(--a-3);border-top:1px solid var(--cizgi);font-size:var(--fs-2);color:var(--metin-2);display:flex;gap:var(--a-3);align-items:center;flex-wrap:wrap}
.mp-alt a{color:var(--vurgu);text-decoration:none}.mp-alt a:hover{text-decoration:underline}
.mp-alt button{background:none;border:1px solid var(--cizgi-2);border-radius:var(--r-1);color:var(--metin-2);font:var(--fs-2) var(--yazi-govde);padding:3px var(--a-2);cursor:pointer}
.mp-alt button:hover{color:var(--metin);border-color:var(--cizgi-3)}
.mp-gorsel{display:flex;align-items:center;justify-content:center;min-height:100%;background:var(--zemin);cursor:zoom-in}
.mp-gorsel img{max-width:100%;max-height:100%;object-fit:contain;display:block}
.mp-gorsel.gercek{display:block;cursor:zoom-out}.mp-gorsel.gercek img{max-width:none;max-height:none}
.mp-video{width:100%;height:100%;background:#000;display:block;border:0}
.mp-ses{display:flex;flex-direction:column;justify-content:center;gap:var(--a-2);min-height:100%;padding:var(--a-3) var(--a-4)}
.mp-ses audio{width:100%}
.mp-cerceve{width:100%;height:100%;border:0;background:#fff;display:block}
.mp-metin{padding:var(--a-3) var(--a-4);overflow-wrap:anywhere}
.mp-metin h1,.mp-metin h2,.mp-metin h3{font-family:var(--yazi-ust);color:var(--metin);margin:.9em 0 .4em;line-height:1.25}.mp-metin h1{font-size:1.35em}.mp-metin h2{font-size:1.18em}.mp-metin h3{font-size:1.05em}
.mp-metin :first-child{margin-top:0}.mp-metin p{margin:.5em 0}.mp-metin ul,.mp-metin ol{margin:.4em 0;padding-left:1.4em}
.mp-metin code{font:var(--fs-2) var(--yazi-mono);background:var(--yuzey-3);padding:1px 5px;border-radius:4px}
.mp-metin pre{background:var(--zemin);border:1px solid var(--cizgi);border-radius:var(--r-1);padding:var(--a-2) var(--a-3);overflow:auto;margin:.6em 0}.mp-metin pre code{background:none;padding:0;white-space:pre}
.mp-metin blockquote{border-left:2px solid var(--vurgu);margin:.5em 0;padding:.1em 0 .1em .8em;color:var(--metin-2)}
.mp-metin a{color:var(--vurgu)}
.mp-tablo-ust{position:sticky;top:0;z-index:2;display:flex;gap:var(--a-2);padding:6px var(--a-2);background:var(--yuzey-1);border-bottom:1px solid var(--cizgi)}
.mp-tablo-ust input{flex:1;min-width:0;background:var(--yuzey-2);border:1px solid var(--cizgi-2);border-radius:var(--r-1);color:inherit;font:var(--fs-2) var(--yazi-govde);padding:4px var(--a-2)}
.mp table{border-collapse:collapse;width:100%;font-size:var(--fs-3)}
.mp th,.mp td{padding:6px var(--a-3);border-bottom:1px solid var(--cizgi);text-align:left;vertical-align:top}
.mp td.sayi,.mp th.sayi{text-align:right;font-variant-numeric:tabular-nums}
.mp th{position:sticky;top:0;background:var(--yuzey-2);color:var(--metin-2);font:600 var(--fs-2) var(--yazi-ust);cursor:pointer;white-space:nowrap;user-select:none}
.mp .mp-tablo-ust + table th{top:37px}
.mp tbody tr:nth-child(even){background:rgba(238,241,251,.025)}.mp tbody tr:hover{background:var(--yuzey-3)}
.mp-grafik{padding:var(--a-2) var(--a-3) var(--a-1);height:100%;display:flex;flex-direction:column}.mp-grafik svg{flex:1;min-height:0;width:100%}
.mp-gosterge{display:flex;gap:var(--a-3);flex-wrap:wrap;font-size:var(--fs-2);padding:4px 2px;color:var(--metin-2)}.mp-gosterge i{display:inline-block;width:9px;height:9px;margin-right:5px;border-radius:2px}
.mp-formul{padding:18px var(--a-4);display:flex;flex-direction:column;gap:14px;align-items:center;justify-content:center;min-height:100%}
.mp-formul math{font-size:1.55em}.mp-formul .ham{font:var(--fs-2) var(--yazi-mono);color:var(--metin-2);overflow-wrap:anywhere}
.mp-not{color:var(--metin-2);font-size:var(--fs-2);text-align:center}
.mp-cubuk{position:fixed;left:10px;bottom:calc(44px + var(--alt-pay,0px));z-index:480;display:none;gap:var(--a-2);align-items:center;padding:5px 6px 5px var(--a-3);background:var(--yuzey-1);border:1px solid var(--cizgi-2);
  border-radius:var(--r-2);font-size:var(--fs-2);color:var(--metin-2)}
.mp-cubuk.var{display:flex}.mp-cubuk button{min-height:var(--dokunma);background:none;border:1px solid var(--cizgi-2);border-radius:var(--r-1);color:var(--metin);font:var(--fs-2) var(--yazi-govde);padding:4px var(--a-2);cursor:pointer}
.msjek img,#akis img{cursor:zoom-in}
@media (max-width:760px){
  .mp{left:6px!important;right:6px;width:auto!important;top:auto!important;bottom:calc(6px + env(safe-area-inset-bottom));height:min(72dvh,620px)!important;resize:none}
  /* içeriği kısa olan türler içerik kadar yer kaplar */
  .mp.mp-t-tablo,.mp.mp-t-metin,.mp.mp-t-formul{height:auto!important;max-height:min(72dvh,620px)}
  .mp.tam{height:calc(100dvh - 12px - env(safe-area-inset-top) - env(safe-area-inset-bottom))!important;max-height:none}
  .mp-bas button{width:40px;height:40px;font-size:18px}
  /* pencereler üst üste açıldığı için sayaç ve "tümünü kapat" üstte, pencerelerin önünde durur */
  .mp-cubuk{left:50%;right:auto;bottom:auto;top:calc(8px + var(--ust-yuk,0px) + env(safe-area-inset-top));transform:translateX(-50%);z-index:501;white-space:nowrap;box-shadow:var(--golge);background:var(--zemin);border-color:var(--vurgu-orta)}
  .mp-cubuk button{padding:6px 12px}
}
@media (prefers-reduced-motion:reduce){.mp{animation:none}}
`;
document.head.append(stil);

const acik = new Map();          // id -> { kok, p, yerel }
const katman = el('div', 'mp-katman');  // Gösterimler kendi aralarında öne gelir, Terminal ve postanın altında kalır.
document.body.append(katman);
let zSira = 0, basamak = 0;
const cubuk = el('div', 'mp-cubuk');
const cubukYazi = el('span'); const cubukDugme = el('button', null, 'tümünü kapat');
cubuk.append(cubukYazi, cubukDugme); document.body.append(cubuk);
cubukDugme.addEventListener('click', () => hepsiniKapat(true));
const cubukGuncelle = () => { cubuk.classList.toggle('var', acik.size > 1); cubukYazi.textContent = acik.size + ' pencere'; };

const BOYUT = { kucuk: [380, 300], orta: [620, 460], buyuk: [940, 660] };
const TUR_AD = { gorsel: 'görsel', video: 'video', ses: 'ses', tablo: 'tablo', grafik: 'grafik', formul: 'formül', metin: 'not', html: 'sayfa',
  kamera: 'canlı', nobet: 'nöbet' };

function odakla(kayit) { for (const k of acik.values()) k.kok.classList.remove('odak'); kayit.kok.classList.add('odak'); kayit.kok.style.zIndex = ++zSira; }
function sinirla(kok) {
  const r = kok.getBoundingClientRect();
  kok.style.left = Math.min(Math.max(6 - r.width + 90, r.left), innerWidth - 90) + 'px';
  kok.style.top = Math.min(Math.max(6, r.top), innerHeight - 40) + 'px';
}

// ---------- içerik çizicileri ----------
function guvenliAdres(u) { try { const a = new URL(u, location.href); return ['http:', 'https:'].includes(a.protocol) ? a.href : null; } catch { return null; } }

function cizGorsel(g, p, alt) {
  const kutu = el('div', 'mp-gorsel'); const img = el('img'); img.src = p.kaynak; img.alt = p.baslik || 'görsel'; img.draggable = false;
  kutu.append(img); kutu.addEventListener('click', () => kutu.classList.toggle('gercek')); g.append(kutu);
  const a = el('a', null, 'yeni sekmede aç'); a.href = p.kaynak; a.target = '_blank'; a.rel = 'noopener'; alt.append(a);
}
function cizVideo(g, p, alt) {
  if (p.yt || p.vimeo) {
    const f = el('iframe', 'mp-video');
    f.src = p.yt ? `https://www.youtube-nocookie.com/embed/${encodeURIComponent(p.yt)}?autoplay=1&rel=0${p.baslangic ? '&start=' + (p.baslangic | 0) : ''}` : `https://player.vimeo.com/video/${encodeURIComponent(p.vimeo)}?autoplay=1`;
    f.allow = 'autoplay; encrypted-media; picture-in-picture; fullscreen'; f.allowFullscreen = true; f.referrerPolicy = 'strict-origin-when-cross-origin';
    g.append(f);
  } else {
    const v = el('video', 'mp-video'); v.src = p.kaynak; v.controls = true; v.autoplay = true; v.playsInline = true; g.append(v);
  }
  g.style.overflow = 'hidden';
}
function cizSes(g, p, alt) {                                           // ses dosyası (gelen/*.mp3 ...): oynatıcı denetimleriyle
  const kutu = el('div', 'mp-ses'), a = el('audio'); a.src = p.kaynak; a.controls = true; a.autoplay = true; a.preload = 'auto';
  kutu.append(a); g.append(kutu);
  const b = el('a', null, 'yeni sekmede aç'); b.href = p.kaynak; b.target = '_blank'; b.rel = 'noopener'; alt.append(b);
}
function sayiMi(x) { return typeof x === 'number' || (typeof x === 'string' && /^\s*[-+]?[\d.,]+\s*(%|₺|TL|€|\$|GB|MB|ms|sn)?\s*$/i.test(x) && /\d/.test(x)); }
function sayiDeger(x) { if (typeof x === 'number') return x; const s = String(x).replace(/[^\d.,-]/g, ''); return parseFloat(/,\d{1,2}$/.test(s) ? s.replace(/\./g, '').replace(',', '.') : s.replace(/,/g, '')); }
function tabloKur(sutunlar, satirlar) {
  const t = el('table'), bas = el('thead'), tr = el('tr'), gov = el('tbody');
  const sayisal = sutunlar.map((_, i) => satirlar.length > 0 && satirlar.every((r) => r[i] == null || r[i] === '' || sayiMi(r[i])));
  let sira = { i: -1, yon: 1 }, veri = satirlar.slice(), suzgec = '';
  const doldur = () => {
    gov.textContent = '';
    for (const r of veri) {
      if (suzgec && !r.some((h) => String(h ?? '').toLocaleLowerCase('tr').includes(suzgec))) continue;
      const s = el('tr'); sutunlar.forEach((_, i) => s.append(el('td', sayisal[i] ? 'sayi' : null, r[i] == null ? '' : String(r[i])))); gov.append(s);
    }
  };
  sutunlar.forEach((ad, i) => {
    const th = el('th', sayisal[i] ? 'sayi' : null, String(ad));
    th.addEventListener('click', () => {
      sira = { i, yon: sira.i === i ? -sira.yon : 1 };
      veri.sort((a, b) => sira.yon * (sayisal[i] ? (sayiDeger(a[i]) || 0) - (sayiDeger(b[i]) || 0) : String(a[i] ?? '').localeCompare(String(b[i] ?? ''), 'tr', { numeric: true })));
      for (const h of tr.children) h.textContent = h.textContent.replace(/ [▲▼]$/, ''); th.textContent += sira.yon > 0 ? ' ▲' : ' ▼'; doldur();
    });
    tr.append(th);
  });
  bas.append(tr); t.append(bas, gov); doldur();
  return { t, suz: (s) => { suzgec = s.toLocaleLowerCase('tr'); doldur(); } };
}
function cizTablo(g, p, alt) {
  const sutunlar = p.sutunlar || [], satirlar = p.satirlar || [];
  const { t, suz } = tabloKur(sutunlar, satirlar);
  if (satirlar.length > 12) { const ust = el('div', 'mp-tablo-ust'), gir = el('input'); gir.placeholder = 'süz…'; gir.addEventListener('input', () => suz(gir.value)); ust.append(gir); g.append(ust); }
  g.append(t);
  alt.append(el('span', null, `${satirlar.length} satır · ${sutunlar.length} sütun`));
  const kop = el('button', null, 'CSV kopyala');
  kop.addEventListener('click', async () => { const kac = (h) => /[",\n;]/.test(String(h ?? '')) ? '"' + String(h).replace(/"/g, '""') + '"' : String(h ?? '');
    try { await navigator.clipboard.writeText([sutunlar, ...satirlar].map((r) => r.map(kac).join(';')).join('\n')); kop.textContent = 'kopyalandı'; setTimeout(() => { kop.textContent = 'CSV kopyala'; }, 1500); } catch {} });
  alt.append(kop);
}
const kisaSayi = (v) => { const a = Math.abs(v); return a >= 1e9 ? (v / 1e9).toFixed(1).replace(/\.0$/, '') + ' Mr' : a >= 1e6 ? (v / 1e6).toFixed(1).replace(/\.0$/, '') + ' Mn' : a >= 1e4 ? (v / 1e3).toFixed(0) + ' B' : Number.isInteger(v) ? String(v) : v.toLocaleString('tr-TR', { maximumFractionDigits: 2 }); };
function cizGrafik(g, p) {
  const kutu = el('div', 'mp-grafik'); g.append(kutu); g.style.overflow = 'hidden';
  const etiketler = p.etiketler || [], seriler = (p.seriler || []).map((s, i) => ({ ad: s.ad || 'seri ' + (i + 1), veri: (s.veri || []).map(Number), renk: grafikRengi(i) }));
  const tur = p.grafik || 'cubuk', birim = p.birim ? ' ' + p.birim : '';
  const W = 720, H = 400, s = svg('svg', { viewBox: `0 0 ${W} ${H}`, preserveAspectRatio: 'xMidYMid meet' });
  const yazi = (x, y, t, oz = {}) => { const e = svg('text', { x, y, fill: tok('--metin-2'), 'font-size': 12, 'font-family': tok('--yazi-govde'), ...oz }); e.textContent = t; s.append(e); return e; };
  if (tur === 'pasta' || tur === 'halka') {
    const veri = (seriler[0] || { veri: [] }).veri, top = veri.reduce((a, b) => a + Math.max(0, b), 0) || 1, cx = 210, cy = 200, r = 160; let a0 = -Math.PI / 2;
    veri.forEach((v, i) => {
      const a1 = a0 + (Math.max(0, v) / top) * Math.PI * 2, buyuk = a1 - a0 > Math.PI ? 1 : 0, renk = grafikRengi(i);
      const d = veri.length === 1 ? `M ${cx - r} ${cy} a ${r} ${r} 0 1 0 ${2 * r} 0 a ${r} ${r} 0 1 0 ${-2 * r} 0` : `M ${cx} ${cy} L ${cx + r * Math.cos(a0)} ${cy + r * Math.sin(a0)} A ${r} ${r} 0 ${buyuk} 1 ${cx + r * Math.cos(a1)} ${cy + r * Math.sin(a1)} Z`;
      const dilim = svg('path', { d, fill: renk, stroke: tok('--yuzey-1'), 'stroke-width': 2, opacity: .9 }); const b = svg('title'); b.textContent = `${etiketler[i] ?? i + 1}: ${kisaSayi(v)}${birim} (%${(v / top * 100).toFixed(1)})`; dilim.append(b); s.append(dilim);
      const ly = 40 + i * 24; if (ly < H - 10) { s.append(svg('rect', { x: 420, y: ly - 10, width: 12, height: 12, fill: renk, rx: 2 })); yazi(440, ly, `${String(etiketler[i] ?? i + 1).slice(0, 22)}  ${kisaSayi(v)}${birim}  %${(v / top * 100).toFixed(0)}`, { fill: tok('--metin') }); }
      a0 = a1;
    });
    if (tur === 'halka') s.append(svg('circle', { cx, cy, r: 84, fill: tok('--yuzey-1') }));
    kutu.append(s); return;
  }
  const tum = seriler.flatMap((x) => x.veri).filter(Number.isFinite), enB = Math.max(0, ...tum), enK = Math.min(0, ...tum);
  const adim = (() => { const a = (enB - enK || 1) / 5, us = Math.pow(10, Math.floor(Math.log10(a))), n = a / us; return (n <= 1 ? 1 : n <= 2 ? 2 : n <= 5 ? 5 : 10) * us; })();
  const ust = Math.ceil(enB / adim) * adim, alt = Math.floor(enK / adim) * adim, sol = 62, sag = W - 14, tepe = 14, taban = H - 48;
  const Y = (v) => taban - ((v - alt) / (ust - alt || 1)) * (taban - tepe), n = Math.max(1, etiketler.length), bw = (sag - sol) / n;
  for (let v = alt; v <= ust + adim / 2; v += adim) { s.append(svg('line', { x1: sol, x2: sag, y1: Y(v), y2: Y(v), stroke: tok('--cizgi') })); yazi(sol - 8, Y(v) + 4, kisaSayi(Math.round(v * 1e6) / 1e6), { 'text-anchor': 'end' }); }
  const atla = Math.ceil(n / 12);
  etiketler.forEach((e, i) => { if (i % atla === 0) yazi(sol + bw * (i + .5), taban + 18, String(e).slice(0, 14), { 'text-anchor': 'middle' }); });
  if (tur === 'cizgi' || tur === 'alan') {
    for (const se of seriler) {
      const nokta = se.veri.map((v, i) => [sol + bw * (i + .5), Y(v)]);
      if (tur === 'alan') s.append(svg('path', { d: `M ${nokta[0][0]} ${Y(0)} ` + nokta.map((q) => `L ${q[0]} ${q[1]}`).join(' ') + ` L ${nokta[nokta.length - 1][0]} ${Y(0)} Z`, fill: se.renk, opacity: .16 }));
      s.append(svg('path', { d: nokta.map((q, i) => (i ? 'L' : 'M') + ` ${q[0]} ${q[1]}`).join(' '), fill: 'none', stroke: se.renk, 'stroke-width': 2.2, 'stroke-linejoin': 'round' }));
      nokta.forEach((q, i) => { const c = svg('circle', { cx: q[0], cy: q[1], r: n > 40 ? 1.5 : 3.2, fill: se.renk }); const b = svg('title'); b.textContent = `${se.ad} · ${etiketler[i] ?? i + 1}: ${kisaSayi(se.veri[i])}${birim}`; c.append(b); s.append(c); });
    }
  } else {
    const gw = bw * .72, tek = gw / Math.max(1, seriler.length);
    seriler.forEach((se, si) => se.veri.forEach((v, i) => {
      const x = sol + bw * i + (bw - gw) / 2 + tek * si, y = Math.min(Y(v), Y(0)), h = Math.max(1, Math.abs(Y(v) - Y(0)));
      const c = svg('rect', { x, y, width: Math.max(1, tek - 2), height: h, fill: se.renk, opacity: .88, rx: 1.5 }); const b = svg('title'); b.textContent = `${se.ad} · ${etiketler[i] ?? i + 1}: ${kisaSayi(v)}${birim}`; c.append(b); s.append(c);
      if (n * seriler.length <= 14) yazi(x + (tek - 2) / 2, y - 5, kisaSayi(v), { 'text-anchor': 'middle', fill: tok('--metin'), 'font-size': 11 });
    }));
  }
  s.append(svg('line', { x1: sol, x2: sag, y1: Y(0), y2: Y(0), stroke: tok('--cizgi-3') }));
  kutu.append(s);
  if (seriler.length > 1 || p.birim) { const go = el('div', 'mp-gosterge'); for (const se of seriler) { const o = el('span'), i = el('i'); i.style.background = se.renk; o.append(i, se.ad); go.append(o); } if (p.birim) go.append(el('span', null, 'birim: ' + p.birim)); kutu.append(go); }
}
// Formül süzgeci (pencere.js ve tv.js'te AYNI metin; sınama: pencere_arac.test.mjs). latex2mathml \text{} içindeki HTML'i çözüp ham
// yazabiliyor. Bu yüzden belgedeki HER öğe MathML ad alanında, HER öznitelik bu listede olmalı; `form` yalnız <mo>'da anlamlıdır (HTML
// form bağı değil). Uymayan formül hiç çizilmez, ham LaTeX olarak yazılır.
const MATHML_AD = 'http://www.w3.org/1998/Math/MathML';
const MATHML_OZ = new Set(('xmlns display displaystyle scriptlevel mathvariant mathcolor mathbackground mathsize stretchy symmetric fence separator ' +
  'form lspace rspace minsize maxsize movablelimits accent accentunder linethickness columnalign rowalign columnspacing rowspacing columnlines ' +
  'rowlines notation width height depth voffset linebreak largeop side').split(' '));
function mathmlUygun(ogeler) {                          // ogeler: ayrıştırılan belgedeki bütün öğeler (html, head, body dışında)
  return ogeler.length > 0 && ogeler[0].localName === 'math' && ogeler.every((d) => d.namespaceURI === MATHML_AD &&
    [...d.attributes].every((a) => MATHML_OZ.has(a.name) && (a.name !== 'form' || (d.localName === 'mo' && /^(?:prefix|infix|postfix)$/.test(a.value)))));
}
function mathmlDugum(metin) {                           // temiz <math> öğesi ya da null (ham LaTeX yazılır)
  const belge = new DOMParser().parseFromString(String(metin || ''), 'text/html'), kabuk = [belge.documentElement, belge.head, belge.body];
  const ogeler = [...belge.querySelectorAll('*')].filter((d) => !kabuk.includes(d));
  if (!mathmlUygun(ogeler)) return null;
  const m = document.importNode(ogeler[0], true); m.setAttribute('display', 'block');
  return m;
}
function cizFormul(g, p) {
  const kutu = el('div', 'mp-formul');
  for (const f of p.formuller || []) kutu.append((f.mathml && mathmlDugum(f.mathml)) || el('div', 'ham', f.latex || ''));
  if (p.not) kutu.append(el('div', 'mp-not', p.not));
  g.append(kutu);
}
function satirIci(metin, hedef) {                                       // **kalın**, *eğik*, `kod`, [ad](adres)
  const kalip = /(`[^`]+`)|(\*\*[^*]+\*\*)|(\*[^*\s][^*]*\*)|(\[[^\]]+\]\([^)\s]+\))/g; let son = 0, m;
  while ((m = kalip.exec(metin))) {
    if (m.index > son) hedef.append(metin.slice(son, m.index));
    const t = m[0];
    if (m[1]) hedef.append(el('code', null, t.slice(1, -1)));
    else if (m[2]) hedef.append(el('strong', null, t.slice(2, -2)));
    else if (m[3]) hedef.append(el('em', null, t.slice(1, -1)));
    else { const q = t.match(/^\[([^\]]+)\]\(([^)\s]+)\)$/), u = guvenliAdres(q[2]); if (u) { const a = el('a', null, q[1]); a.href = u; a.target = '_blank'; a.rel = 'noopener'; hedef.append(a); } else hedef.append(q[1]); }
    son = m.index + t.length;
  }
  if (son < metin.length) hedef.append(metin.slice(son));
}
function cizMetin(g, p) {
  const kutu = el('div', 'mp-metin'), satirlar = String(p.metin || '').replace(/\r/g, '').split('\n'); let i = 0;
  while (i < satirlar.length) {
    const s = satirlar[i];
    if (/^```/.test(s)) { const kod = []; i++; while (i < satirlar.length && !/^```/.test(satirlar[i])) kod.push(satirlar[i++]); i++; const pre = el('pre'); pre.append(el('code', null, kod.join('\n'))); kutu.append(pre); continue; }
    const b = s.match(/^(#{1,3})\s+(.*)$/); if (b) { const h = el('h' + b[1].length); satirIci(b[2], h); kutu.append(h); i++; continue; }
    if (/^\s*\|.*\|\s*$/.test(s) && /^\s*\|?[\s:|-]+\|[\s:|-]*$/.test(satirlar[i + 1] || '')) {
      const hucre = (x) => x.trim().replace(/^\||\|$/g, '').split('|').map((h) => h.trim()); const sut = hucre(s), sat = []; i += 2;
      while (i < satirlar.length && /^\s*\|.*\|\s*$/.test(satirlar[i])) sat.push(hucre(satirlar[i++]));
      kutu.append(tabloKur(sut, sat).t); continue;
    }
    if (/^\s*([-*•]|\d+[.)])\s+/.test(s)) { const sirali = /^\s*\d+[.)]\s+/.test(s), l = el(sirali ? 'ol' : 'ul'); while (i < satirlar.length && /^\s*([-*•]|\d+[.)])\s+/.test(satirlar[i])) { const li = el('li'); satirIci(satirlar[i].replace(/^\s*([-*•]|\d+[.)])\s+/, ''), li); l.append(li); i++; } kutu.append(l); continue; }
    if (/^>\s?/.test(s)) { const q = el('blockquote'); const par = []; while (i < satirlar.length && /^>\s?/.test(satirlar[i])) par.push(satirlar[i++].replace(/^>\s?/, '')); satirIci(par.join(' '), q); kutu.append(q); continue; }
    if (!s.trim()) { i++; continue; }
    const par = []; while (i < satirlar.length && satirlar[i].trim() && !/^(#{1,3}\s|```|>\s?|\s*([-*•]|\d+[.)])\s+)/.test(satirlar[i])) par.push(satirlar[i++]);
    const pe = el('p'); satirIci(par.join(' '), pe); kutu.append(pe);
  }
  g.append(kutu);
}
// Sayfa (html) penceresi: yalıtılmış çerçeve (sandbox YALNIZ allow-scripts): panelin çerezlerine, DOM'una ve ağ kimliğine erişemez.
// Araç çubuğu (2026-12-13): Geri, İleri, Yenile, Yeni sekmede aç.
//  - Geri / İleri çerçeve İÇİ gezinmedir (çapa, #): içeriğin sonuna eklenen küçük betik kendi yığınını tutar ve location.replace ile
//    gider. history.back / go hiç çağrılmaz (ortak oturum geçmişi konsolun kendisini sayfadan çıkarabilir). replace'e MUTLAK adres
//    (about:srcdoc#…) verilir: srcdoc belgesinde göreli "#x" panelin taban adresine çözülür ve çerçeveye paneli yüklerdi.
//  - Çerçeve başka bir belgeye (siteye) gitmişse betik orada yoktur, yoklamaya yanıt gelmez: Geri / İleri pasif kalır; Yenile her
//    zaman baştaki içeriği yeni bir çerçeveyle yükler.
//  - Çerçeveden gelen iletiye güvenilmez: yalnız kaynağı bu çerçeve, kökeni 'null' (yalıtılmış), türü ve belirteci tutan
//    {olay:'durum', geri, ileri} okunur ve yalnız iki düğmenin etkinliğini değiştirir. Panele başka komut yolu yok.
//  - Yeni sekme: panelin kaynağında boş bir kabuk (about:blank, opener kesilir) içinde AYNI yalıtılmış çerçeve; blob: / data: adresi
//    kullanılmaz (blob: panelin kaynağını miras alır: içerik konsolun kaynağında çalışırdı).
//  - Sayfa dışarı veri gönderemez (yalitCsp): fetch, XHR, WebSocket ve form gönderimi kapalı, <base> yok. Dış görsel, stil ve betik
//    yüklenmeye devam eder (sayfalar CDN'den grafik kitaplığı alabiliyor).
const SAYFA_CSP = '<meta http-equiv="Content-Security-Policy" content="connect-src \'none\'; form-action \'none\'; base-uri \'none\'">';
// Politika sayfadaki her şeyden ÖNCE gelir. Belge <!doctype> ile (önünde yalnız boşluk ya da yorum) başlıyorsa hemen ardına, yoksa en başa
// konur: iki hâlde de <head> içine düşer. Yorumun bittiği yer tarayıcıyla aynı okunur ("<!-->" boş yorumdur, "--!>" de bitirir); emin
// olunamayan başlangıçta en başa konur (en kötü sonuç eski biçim kipidir, politikasız içerik değil).
function yalitCsp(html) {
  const s = String(html || ''), al = (k, i) => { k.lastIndex = i; const m = k.exec(s); return m ? i + m[0].length : -1; };
  let i = 0;
  for (;;) {
    i = al(/[\t\n\f\r ]*/y, i);
    const j = al(/<!--(?!-?>)[\s\S]*?--!?>/y, i);
    if (j < 0) break;
    i = j;
  }
  const d = al(/<!doctype[^>]*>/iy, i), yer = d < 0 ? 0 : d;
  return s.slice(0, yer) + SAYFA_CSP + s.slice(yer);
}
const CERCEVE_TUR = 'maestro-cerceve';
const cerceveler = new Set();                                            // { f, belirtec, durum }
const belirtecUret = () => Array.from(crypto.getRandomValues(new Uint8Array(12)), (b) => b.toString(16).padStart(2, '0')).join('');
function cerceveBetigi(belirtec, kaynak) {                              // çerçevenin İÇİNDE çalışır (yalıtılmış kökende)
  const j = (x) => JSON.stringify(String(x)).replace(/</g, '\\u003c');
  return '<script>(()=>{const B=' + j(belirtec) + ',K=' + j(kaynak) + ',T=' + j(CERCEVE_TUR) + ';let y=[location.hash],i=0,ben=false;' +
    'const d=()=>{try{parent.postMessage({tur:T,belirtec:B,olay:"durum",geri:i>0,ileri:i<y.length-1},K)}catch(e){}};' +
    'const u=(h)=>location.href.replace(/#.*$/,"")+(h||"#");' +
    'const git=(h)=>{if(location.hash===h){d();return}ben=true;location.replace(u(h))};' +
    'addEventListener("hashchange",()=>{if(ben){ben=false;d();return}y=y.slice(0,i+1);y.push(location.hash);i=y.length-1;d()});' +
    // Sayfa içi bağlantı ("#…"): srcdoc'ta göreli "#x" panelin adresine çözülür ve çerçeveye paneli yükler. Tıklama yakalanır,
    // aynı mutlak adrese (about:srcdoc#…) gidilir; yığına tek kez hashchange ekler, kaydırmayı tarayıcı yapar ("#", "#top": baş).
    // Yalnız birincil düğme, değiştirici tuşsuz; target / download taşıyan ve "#" ile başlamayan bağlantıya dokunulmaz.
    'addEventListener("click",(e)=>{if(e.defaultPrevented||e.button!==0||e.metaKey||e.ctrlKey||e.shiftKey||e.altKey)return;' +
    'const a=e.target&&e.target.closest?e.target.closest("a[href],area[href]"):null;' +
    'if(!a||a.hasAttribute("target")||a.hasAttribute("download"))return;const h=a.getAttribute("href");' +
    'if(!h||h[0]!=="#")return;e.preventDefault();location.replace(u(h))});' +
    'addEventListener("message",(e)=>{const m=e.data;if(e.source!==parent||e.origin!==K||!m||m.tur!==T)return;' +
    'if(m.komut==="yokla")d();else if(m.belirtec!==B)return;else if(m.komut==="geri"&&i>0)git(y[--i]);' +
    'else if(m.komut==="ileri"&&i<y.length-1)git(y[++i])})})()</' + 'script>';
}
window.addEventListener('message', (e) => {
  const m = e.data;
  if (!m || typeof m !== 'object' || m.tur !== CERCEVE_TUR || m.olay !== 'durum' || e.origin !== 'null') return;
  for (const k of cerceveler) {
    if (!k.f.isConnected) { cerceveler.delete(k); continue; }
    if (e.source === k.f.contentWindow && m.belirtec === k.belirtec) k.durum(m.geri === true, m.ileri === true);
  }
});
function yeniSekme(html, baslik) {
  let w = null;
  try {
    w = window.open('', '_blank');
    if (!w) return false;
    w.opener = null;
    const d = w.document, st = d.createElement('style'), f = d.createElement('iframe');
    d.title = baslik || 'Sayfa';
    st.textContent = 'html,body{margin:0;height:100%;background:#fff}iframe{border:0;width:100%;height:100%;display:block}';
    f.setAttribute('sandbox', 'allow-scripts'); f.referrerPolicy = 'no-referrer'; f.title = baslik || 'Sayfa'; f.srcdoc = yalitCsp(html);
    d.head.append(st); d.body.append(f);
    return true;
  } catch { try { if (w) w.close(); } catch {} return false; }
}
function cizHtml(g, p, alt, arac) {
  const html = String(p.html || ''), kayit = { f: null, belirtec: '', durum: null };
  const dugme = (simge, ad, is) => { const b = el('button', 'mp-arac-d', simge); b.type = 'button'; b.title = ad; b.setAttribute('aria-label', ad); b.addEventListener('click', is); return b; };
  const komut = (k, belirtecli = true) => { const w = kayit.f && kayit.f.contentWindow; if (w) w.postMessage(belirtecli ? { tur: CERCEVE_TUR, belirtec: kayit.belirtec, komut: k } : { tur: CERCEVE_TUR, komut: k }, '*'); };
  const geri = dugme('←', 'Geri', () => komut('geri')), ileri = dugme('→', 'İleri', () => komut('ileri'));
  kayit.durum = (gv, iv) => { geri.disabled = !gv; ileri.disabled = !iv; };
  const yukle = () => {
    cerceveler.delete(kayit); if (kayit.f) kayit.f.remove();
    const f = el('iframe', 'mp-cerceve'); f.setAttribute('sandbox', 'allow-scripts'); f.referrerPolicy = 'no-referrer'; f.title = p.baslik || 'Sayfa';
    kayit.f = f; kayit.belirtec = belirtecUret(); kayit.durum(false, false);
    f.addEventListener('load', () => { if (kayit.f !== f) return; kayit.durum(false, false); komut('yokla', false); });   // her yeni belgede: bizim betik yanıtlarsa açılır
    f.srcdoc = yalitCsp(html) + cerceveBetigi(kayit.belirtec, location.origin);
    cerceveler.add(kayit); g.append(f);
  };
  const yenile = dugme('↻', 'Yenile', yukle);
  const sekme = dugme('↗', 'Yeni sekmede aç', () => { if (!yeniSekme(html, p.baslik)) sekme.title = 'Yeni sekme açılamadı (açılır pencere engellenmiş olabilir)'; });
  if (arac) arac.append(geri, ileri, yenile, sekme);
  yukle(); g.style.overflow = 'hidden';
}
// ---------- TV ikinci aşama (2026-12-02): salon kamerası (canlı) ve nöbet olayları ----------
// Kareler yalnız sahibin doğrulanmış isteğiyle gelir: POST + X-Maestro-Posta (panel Cloudflare Access belirtecini ve sahibin
// e-postasını denetler); <img> adresle değil, blob ile çizilir. Kayıt yok: canlı pencere kapanınca kamera da kapanır.
// Canlı izleme PIN'i (2026-12-06): panel girişinin ÜSTÜNE ek koruma. PIN doğruysa panel kısa ömürlü belirteç verir; belirteç yalnız
// bellekte tutulur (sayfa yenilenince PIN yeniden sorulur) ve yalnız canlı kare isteğine eklenir. PIN hiçbir yere kaydedilmez.
let KAMERA_BELIRTEC = '';
function kameraIste(yol, govde) {
  const h = { 'Content-Type': 'application/json', 'X-Maestro-Posta': '1' };
  if (KAMERA_BELIRTEC && yol === '/api/tv/kamera/kare') h['X-Kamera-Belirtec'] = KAMERA_BELIRTEC;
  return fetch(yol, { method: 'POST', headers: h, body: JSON.stringify(govde || {}) });
}
function pinSor(kutu, devam) {
  const f = el('form', 'mp-pin'), not = el('div', 'mp-pin-not', 'Canlı izleme için PIN girin'), gir = el('input'), dugme = el('button', null, 'Aç');
  gir.type = 'password'; gir.inputMode = 'numeric'; gir.autocomplete = 'off'; gir.maxLength = 8; gir.placeholder = 'PIN'; gir.setAttribute('aria-label', 'Kamera PIN');
  dugme.type = 'submit'; f.append(not, gir, dugme); kutu.append(f); gir.focus();
  f.addEventListener('submit', async (e) => {
    e.preventDefault(); const pin = gir.value.trim(); gir.value = ''; if (!pin) return; dugme.disabled = true;
    try {
      const r = await kameraIste('/api/tv/kamera/pin', { pin }), j = await r.json().catch(() => ({}));
      if (r.status === 200 && j.belirtec) { KAMERA_BELIRTEC = j.belirtec; f.remove(); devam(); return; }
      not.textContent = j.neden === 'kilitli' ? 'Çok fazla yanlış deneme; ' + Math.max(1, Math.ceil((j.kalan_sn || 0) / 60)) + ' dk sonra yeniden deneyin'
        : j.neden === 'pin_yanlis' ? 'PIN yanlış (' + j.kalan_deneme + ' hakkınız kaldı)'
        : j.neden === 'pin_kapali' ? 'PIN doğrulaması kapalı: sunucudaki PIN dosyası okunamıyor' : 'PIN doğrulanamadı (erişim)';
    } catch { not.textContent = 'Bağlantı yok'; }
    dugme.disabled = false; gir.focus();
  });
}
function cizKamera(g, p, alt) {
  const kutu = el('div', 'mp-kamera'), img = el('img'), rozet = el('span', 'mp-canli', 'CANLI'), durum = el('span', 'mp-kamera-durum', 'bağlanıyor…');
  img.alt = p.baslik || 'canlı görüntü'; img.draggable = false;
  kutu.append(img, rozet); g.append(kutu); alt.append(durum);
  let n = -1, url = null, bitti = false, bosT = 0, takildi = false;
  const aralik = Math.max(200, Math.round(1000 / Math.min(5, Math.max(1, +p.fps || 3))));
  const dongu = async () => {
    if (bitti) return;
    if (!kutu.isConnected) {                         // pencere henüz sayfaya eklenmedi (ilk çizim) ya da kapandı
      if (takildi) { if (url) URL.revokeObjectURL(url); return; }
      setTimeout(dongu, 100); return;
    }
    takildi = true;
    try {
      const r = await kameraIste('/api/tv/kamera/kare', { n });
      if (r.status === 200) {
        const b = await r.blob(), u = URL.createObjectURL(b);
        img.src = u; if (url) URL.revokeObjectURL(url); url = u;
        n = +(r.headers.get('X-Kare-No') || n + 1); bosT = 0;
        durum.textContent = 'kare ' + n + ' · ' + new Date().toLocaleTimeString('tr-TR');
      } else if (r.status === 204) {
        if (++bosT > 20) durum.textContent = 'kare bekleniyor…';
      } else if (r.status === 410) {
        bitti = true; rozet.classList.add('bitti'); rozet.textContent = 'KAPANDI'; durum.textContent = 'canlı görüntü kapandı'; return;
      } else if (r.status === 403) {
        const j = await r.json().catch(() => ({}));
        if (j.neden === 'pin_gerekli') { KAMERA_BELIRTEC = ''; durum.textContent = 'PIN gerekli'; pinSor(kutu, dongu); return; }   // belirteç süresi doldu
        bitti = true; durum.textContent = 'yalnız sahibin konsolunda (erişim doğrulanamadı)'; return;
      }
    } catch { durum.textContent = 'bağlantı yok, yeniden deneniyor…'; }
    setTimeout(dongu, aralik);
  };
  if (p.pin && !KAMERA_BELIRTEC) { durum.textContent = 'PIN bekleniyor'; pinSor(kutu, dongu); } else dongu();
}
function cizNobet(g, p, alt) {                                      // nöbet olayları: saat, kısa not, küçük kareler (tıklayınca büyür)
  const kap = el('div', 'mp-nobet');
  const olaylar = Array.isArray(p.olaylar) ? p.olaylar.slice(0, 60) : [];
  if (!olaylar.length) kap.append(el('div', 'mp-nobet-bos', 'Kayıtlı nöbet olayı yok.'));
  for (const o of olaylar) {
    const s = el('div', 'mp-nobet-olay'), ust = el('div', 'mp-nobet-ust');
    ust.append(el('b', null, o.saat || ''), el('span', null, o.not || 'hareket'));
    const kareler = el('div', 'mp-nobet-kareler');
    for (const ad of (Array.isArray(o.kareler) ? o.kareler.slice(0, 3) : [])) {
      const img = el('img'); img.alt = 'nöbet karesi ' + (o.saat || ''); img.loading = 'lazy'; img.draggable = false;
      kameraIste('/api/tv/nobet/kare', { ad }).then((r) => (r.ok ? r.blob() : null)).then((b) => { if (b) img.src = URL.createObjectURL(b); }).catch(() => {});
      img.addEventListener('click', () => img.classList.toggle('buyuk'));
      kareler.append(img);
    }
    s.append(ust, kareler); kap.append(s);
  }
  g.append(kap);
  if (p.ozet) alt.append(el('span', null, p.ozet));
}
const CIZICI = { gorsel: cizGorsel, video: cizVideo, ses: cizSes, tablo: cizTablo, grafik: cizGrafik, formul: cizFormul, metin: cizMetin, html: cizHtml,
  kamera: cizKamera, nobet: cizNobet };

// ---------- pencere yaşam döngüsü ----------
function ac(p, yerel = false) {
  if (!p || !p.id || !CIZICI[p.tur]) return null;
  const eski = acik.get(p.id);
  const kok = eski ? eski.kok : el('div', 'mp');
  if (!eski) {
    const [w, h] = BOYUT[p.boyut] || (p.tur === 'formul' ? [520, 260] : p.tur === 'video' ? [760, 470] : p.tur === 'ses' ? [460, 190] : BOYUT.orta);
    const gw = Math.min(w, innerWidth - 24), gh = Math.min(h, innerHeight - 24);
    kok.style.width = gw + 'px'; kok.style.height = gh + 'px';
    const kay = (basamak++ % 7) * 30;
    kok.style.left = Math.max(8, Math.min(innerWidth - gw - 8, (innerWidth - gw) / 2 + kay - 60)) + 'px';
    kok.style.top = Math.max(8, Math.min(innerHeight - gh - 8, (innerHeight - gh) / 2 + kay - 70)) + 'px';
    if (p.boyut === 'tam') kok.classList.add('tam');
  }
  kok.textContent = ''; kok.dataset.id = p.id;
  for (const c of [...kok.classList]) if (c.startsWith('mp-t-')) kok.classList.remove(c);
  kok.classList.add('mp-t-' + p.tur);
  const bas = el('div', 'mp-bas'), gov = el('div', 'mp-govde'), alt = el('div', 'mp-alt'), arac = el('span', 'mp-arac');
  const buyut = el('button', null, '▢'), kapatD = el('button', 'kapat', '✕'); buyut.title = 'Büyüt / küçült'; kapatD.title = 'Kapat (Esc)';
  bas.append(el('span', 'mp-tur', TUR_AD[p.tur] || p.tur), el('span', 'mp-ad', p.baslik || ''), arac, buyut, kapatD);
  kok.append(bas, gov, alt);
  const kayit = { kok, p, yerel };
  try { CIZICI[p.tur](gov, p, alt, arac); } catch (e) { gov.append(el('div', 'mp-metin', 'içerik gösterilemedi: ' + e.message)); }
  if (!arac.childNodes.length) arac.remove();
  if (p.baglanti) {
    const u = guvenliAdres(p.baglanti), goruntu = p.tur === 'gorsel';   // maestro-goster sayfa: sitenin ekran görüntüsü (canlı değil)
    if (u) { const a = el('a', null, 'kaynağı aç ↗'); a.href = u; a.target = '_blank'; a.rel = 'noopener'; alt.prepend(a); }
    if (goruntu) { const i = el('span', 'mp-ipucu', 'ekran görüntüsü'); i.title = 'Bu, sayfanın bir ekran görüntüsüdür; canlı sayfa “kaynağı aç ↗” ile yeni sekmede açılır.'; alt.prepend(i); }
  }
  if (p.not && p.tur !== 'formul') alt.append(el('span', null, p.not));
  if (!alt.childNodes.length) alt.remove();
  buyut.addEventListener('click', () => kok.classList.toggle('tam'));
  bas.addEventListener('dblclick', (e) => { if (e.target.tagName !== 'BUTTON') kok.classList.toggle('tam'); });
  kapatD.addEventListener('click', () => kapat(p.id, true));
  kok.addEventListener('pointerdown', () => odakla(kayit), true);
  bas.addEventListener('pointerdown', (e) => {                         // sürükleme
    if (e.target.tagName === 'BUTTON' || kok.classList.contains('tam') || dar()) return;
    const r = kok.getBoundingClientRect(), dx = e.clientX - r.left, dy = e.clientY - r.top; bas.setPointerCapture(e.pointerId);
    const kaydir = (o) => { kok.style.left = Math.min(Math.max(90 - r.width, o.clientX - dx), innerWidth - 90) + 'px'; kok.style.top = Math.min(Math.max(4, o.clientY - dy), innerHeight - 36) + 'px'; };
    const birak = () => { bas.removeEventListener('pointermove', kaydir); bas.removeEventListener('pointerup', birak); bas.removeEventListener('pointercancel', birak); };
    bas.addEventListener('pointermove', kaydir); bas.addEventListener('pointerup', birak); bas.addEventListener('pointercancel', birak);
  });
  if (!eski) katman.append(kok);
  acik.set(p.id, kayit); odakla(kayit); cubukGuncelle();
  return p.id;
}
function kapat(id, bildir = false) {
  const k = acik.get(id); if (!k) return;
  k.kok.remove(); acik.delete(id); cubukGuncelle();
  if (bildir && !k.yerel) fetch('/api/pencere-kapat', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ id }) }).catch(() => {});
  const son = [...acik.values()].sort((a, b) => (+b.kok.style.zIndex || 0) - (+a.kok.style.zIndex || 0))[0]; if (son) odakla(son);
}
function hepsiniKapat(bildir = false) {
  const sunucuda = [...acik.values()].some((k) => !k.yerel);
  for (const id of [...acik.keys()]) kapat(id, false);
  if (bildir && sunucuda) fetch('/api/pencere-kapat', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ hepsi: true }) }).catch(() => {});
}

// sunucudan gelenler
window.addEventListener('maestro-pencere', (e) => {
  const o = e.detail || {};
  if (o.t === 'pencere_ac') ac(o.p);
  else if (o.t === 'pencere_kapat') { if (o.hepsi) hepsiniKapat(false); else kapat(o.id, false); }
  else if (o.t === 'tv_nobet_durum') nobetRozeti(o);   // TV ikinci aşama: nöbet kipi rozeti
  else if (o.t === 'pencereler') {
    const gelen = new Set((o.liste || []).map((p) => p.id));
    for (const [id, k] of [...acik]) if (!k.yerel && !gelen.has(id)) kapat(id, false);
    for (const p of o.liste || []) if (!acik.has(p.id)) ac(p);
  }
});
// sohbetteki görsele tıklayınca pencerede aç (yalnız bu cihazda)
document.addEventListener('click', (e) => {
  const g = e.target.closest && e.target.closest('.msjek img, #akis img');
  if (!g || g.closest('.mp')) return;
  e.preventDefault();
  ac({ id: 'y-' + g.src, tur: 'gorsel', baslik: decodeURIComponent(g.src.split('/').pop() || 'görsel').replace(/^\d{8}-\d{6}-/, ''), kaynak: g.src, boyut: 'buyuk' }, true);
});
document.addEventListener('keydown', (e) => {
  if (e.key !== 'Escape' || !acik.size || document.querySelector('dialog[open]')) return;
  const ust = [...acik.entries()].sort((a, b) => (+b[1].kok.style.zIndex || 0) - (+a[1].kok.style.zIndex || 0))[0];
  if (ust) { e.preventDefault(); kapat(ust[0], true); }
});
addEventListener('resize', () => { for (const k of acik.values()) if (!k.kok.classList.contains('tam')) sinirla(k.kok); });

window.maestroPencere = { ac, kapat, hepsiniKapat, liste: () => [...acik.values()].map((k) => ({ id: k.p.id, tur: k.p.tur, baslik: k.p.baslik, yerel: k.yerel })) };

// TV ikinci aşama: konsolda belirgin "nöbet kipi" rozeti (sağ üst); tıklayınca kayıtlar (maestro-tv-nobet olaylar ile aynı pencere)
const rozet = el('button', 'mp-nobet-rozet');
rozet.type = 'button'; rozet.hidden = true; rozet.title = 'Nöbet kayıtları';
document.body.append(rozet);
function nobetRozeti(o) {
  const acik = o && (o.durum === 'acik' || o.durum === 'duraklatildi');
  rozet.hidden = !acik;
  if (!acik) return;
  rozet.classList.toggle('durdu', o.durum === 'duraklatildi');
  rozet.textContent = (o.durum === 'duraklatildi' ? 'NÖBET DURAKLATILDI' : 'NÖBET KİPİ AÇIK') + (o.olay ? ' · ' + o.olay + ' olay' : '');
  if (o.olay && o.son_olay) rozet.title = 'Son hareket ' + new Date(o.son_olay * 1000).toLocaleTimeString('tr-TR', { hour: '2-digit', minute: '2-digit' });
}
rozet.addEventListener('click', () => kameraIste('/api/tv/nobet/ac-kayitlar', {}).catch(() => {}));

// TV ikinci aşama: canlı kamera ve nöbet pencerelerinin görünüşü
stil.textContent += `
.mp-kamera{position:relative;width:100%;height:100%;display:flex;align-items:center;justify-content:center;background:#000;border-radius:8px;overflow:hidden}
.mp-kamera img{max-width:100%;max-height:100%;object-fit:contain;display:block}
.mp-kamera img:not([src]){display:none}
.mp-canli{position:absolute;left:10px;top:10px;padding:3px 10px 3px 22px;border-radius:999px;background:rgba(5,6,15,.72);color:#fff;font:700 11px/1.6 system-ui,sans-serif;letter-spacing:.14em}
.mp-canli::before{content:"";position:absolute;left:9px;top:50%;width:8px;height:8px;margin-top:-4px;border-radius:50%;background:currentColor;animation:mpCanli 1.2s ease-in-out infinite}
.mp-canli.bitti::before{background:#68708F;box-shadow:none;animation:none}
@keyframes mpCanli{50%{opacity:.3}}
.mp-kamera-durum{opacity:.75;font-variant-numeric:tabular-nums}
.mp-pin{position:absolute;inset:0;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:10px;background:rgba(0,0,0,.82);z-index:2}
.mp-pin-not{font-size:13px;opacity:.85;text-align:center;padding:0 12px}
.mp-pin input{width:120px;text-align:center;font-size:20px;letter-spacing:6px;padding:8px;border-radius:8px;border:1px solid rgba(255,255,255,.3);background:rgba(255,255,255,.08);color:#fff}
.mp-pin button{padding:7px 22px;border-radius:8px;border:0;background:#3aa0ff;color:#fff;font-size:14px;cursor:pointer}
.mp-pin button:disabled{opacity:.5}
.mp-nobet{display:flex;flex-direction:column;gap:10px;padding:4px 2px;overflow:auto;height:100%}
.mp-nobet-bos{opacity:.7;padding:12px}
.mp-nobet-olay{border:1px solid rgba(239,68,68,.28);border-radius:10px;padding:8px 10px;background:rgba(239,68,68,.05)}
.mp-nobet-ust{display:flex;gap:10px;align-items:baseline;margin-bottom:6px}
.mp-nobet-ust b{font-variant-numeric:tabular-nums;color:#FCA5A5}
.mp-nobet-kareler{display:flex;gap:6px;flex-wrap:wrap}
.mp-nobet-kareler img{width:128px;height:72px;object-fit:cover;border-radius:6px;cursor:zoom-in;background:#000}
.mp-nobet-kareler img.buyuk{width:100%;height:auto;max-height:60vh;object-fit:contain;cursor:zoom-out}
.mp-nobet-rozet{position:fixed;top:calc(10px + var(--ust-yuk,0px));right:120px;z-index:501;display:flex;align-items:center;gap:8px;padding:6px 14px 6px 26px;border-radius:999px;
  min-height:var(--dokunma);border:1px solid var(--hata-orta);background:var(--yuzey-0);color:var(--hata);font:600 var(--fs-2)/1.4 var(--yazi-ust);letter-spacing:var(--harf-etiket);cursor:pointer;box-shadow:var(--golge)}
.mp-nobet-rozet::before{content:"";position:absolute;left:11px;top:50%;width:9px;height:9px;margin-top:-4.5px;border-radius:50%;background:currentColor;animation:mpCanli 1.4s ease-in-out infinite}
.mp-nobet-rozet.durdu{border-color:var(--uyari-orta);color:var(--uyari)}
.mp-nobet-rozet.durdu::before{animation:none}
.mp-nobet-rozet[hidden]{display:none}
@media (prefers-reduced-motion:reduce){.mp-canli::before,.mp-nobet-rozet::before{animation:none}}
`;
