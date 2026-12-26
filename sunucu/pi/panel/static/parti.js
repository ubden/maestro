// Parti modu (2026-12-07): "Maestro, parti modunu aç". Panel 'parti' olayını yollar (maestro-parti komutu → /api/parti);
// bu modül parçayı çalar ve çekirdeğin çevresine ekolayzer çizer: dairesel çubuklar (bas üstte, tiz altta, aynalı),
// tepe noktaları, dalga halkası, vuruşta genişleyen halkalar, altta yatay dalga. Çekirdeğin kendisi K.parti ile basa göre
// atar (app.js: seviye = max(K.seviye, K.parti)). Maestro konuşurken ya da dinlerken müzik kısılır.
// Konsolda (konsol.js) ve televizyonda (tv.js) aynı dosya; ikisi de olayı 'maestro-parti' penceresi olayıyla iletir.
// Konsolda hologram bayrağı varken parça şeridi yerine "Şimdi çalıyor" cam kartı kurulur (#sahne'nin kardeşi, Ek A-2);
// TV ve hologramsız konsol bugünkü şeridi kullanır.
// Parça adresleri: konsol "muzik/parti/<ad>", televizyon "masa/tv/medya/<belirteç>" (panelin verdiği; başka adres çalınmaz).
const K = (window.maestroCekirdek = window.maestroCekirdek || { mod: 'bos', seviye: 0 });
const kap = document.getElementById('sahne');
const TV = !!document.getElementById('pano');
const ADRES = /^(muzik\/parti\/[A-Za-z0-9._-]{1,120}|masa\/tv\/medya\/[A-Za-z0-9_-]{16,64})$/;
const N = 72;                                        // yarım dairedeki çubuk sayısı (aynayla 144)
const P = { acik: false, liste: [], sira: 0, hata: 0 };
let ses = null, ac = null, analiz = null, kazanc = null, frek = null, dalga = null, bant = null;
let tuval = null, cx = null, serit = null, dugme = null, raf = 0, sonKazanc = -1, dugmeT = 0;
const yum = new Float32Array(N), tepe = new Float32Array(N);
let basOrt = 0.2, vurus = 0, sonVurus = 0, ton = 188, halkalar = [], donus = 0, son = 0, kart = null;
const SVG = 'http://www.w3.org/2000/svg';
const SIMGE = { duraklat: 'M7 5h3.5v14H7zM13.5 5H17v14h-3.5z', surdur: 'M8 5v14l11-7z', sonraki: 'M6 5v14l9-7zM16 5h2.5v14H16z', kapat: 'M7 7l10 10M17 7L7 17' };
const azalt = window.matchMedia ? matchMedia('(prefers-reduced-motion: reduce)') : { matches: false };

function stil() {
  if (document.getElementById('partiStil')) return;
  const s = document.createElement('style'); s.id = 'partiStil';
  s.textContent = '.parti-tuval{position:absolute;inset:0;width:100%;height:100%;display:block;pointer-events:none}'
    + '.parti-serit{position:absolute;left:12px;top:10px;z-index:3;display:flex;align-items:center;gap:8px;padding:4px 10px;border-radius:999px;'
    + 'font:600 11px/1.4 system-ui,sans-serif;letter-spacing:.08em;color:#e9fbff;background:rgba(5,6,15,.55);border:1px solid rgba(0,212,255,.35)}'
    + '.parti-serit b{font-weight:500;letter-spacing:0;opacity:.8}'
    + '.parti-serit button,.parti-baslat{font:inherit;color:inherit;background:none;border:0;cursor:pointer;padding:0 2px}'
    + '.parti-baslat{position:absolute;left:50%;top:50%;transform:translate(-50%,-50%);z-index:4;padding:10px 18px;border-radius:999px;'
    + 'font:600 14px/1.2 system-ui,sans-serif;color:#05060f;background:#00d4ff;border:0}'
    + '.parti-kart:has(>.parti-baslat){flex-wrap:wrap}'
    + '.parti-kart>.parti-baslat{position:static;transform:none;flex:none;width:100%;padding:8px 14px;font-size:13px;white-space:nowrap}';
  document.head.append(s);
}

function sesKur() {
  if (ses) return;
  ses = new Audio(); ses.preload = 'auto';
  ses.addEventListener('ended', sonraki);
  ses.addEventListener('playing', () => { P.hata = 0; dugmeKaldir(); });
  ses.addEventListener('play', kartDurumu); ses.addEventListener('pause', kartDurumu);
  ses.addEventListener('error', () => { if (!P.acik) return; if (++P.hata > P.liste.length * 2) return kapat(); setTimeout(sonraki, 1200); });
  const S = window.AudioContext || window.webkitAudioContext;
  if (!S) return;
  try {
    ac = new S();
    const k = ac.createMediaElementSource(ses);
    kazanc = ac.createGain(); analiz = ac.createAnalyser(); analiz.fftSize = 2048; analiz.smoothingTimeConstant = 0.76;
    k.connect(kazanc); kazanc.connect(analiz); analiz.connect(ac.destination);
    frek = new Uint8Array(analiz.frequencyBinCount); dalga = new Uint8Array(analiz.fftSize);
    const hz = ac.sampleRate / analiz.fftSize, alt = 35, ust = 13000;
    bant = [];
    for (let i = 0; i < N; i++) {                    // logaritmik bantlar: bas ayrıntılı, tiz toplu
      const b0 = Math.max(1, Math.floor(alt * Math.pow(ust / alt, i / N) / hz));
      bant.push([b0, Math.min(frek.length, Math.max(b0 + 1, Math.ceil(alt * Math.pow(ust / alt, (i + 1) / N) / hz)))]);
    }
  } catch { ac = analiz = kazanc = null; }
}

function el(ad, sinif, metin) { const e = document.createElement(ad); if (sinif) e.className = sinif; if (metin) e.textContent = metin; return e; }
function simge(d) {
  const s = document.createElementNS(SVG, 'svg'), p = document.createElementNS(SVG, 'path');
  s.setAttribute('viewBox', '0 0 24 24'); s.setAttribute('aria-hidden', 'true'); p.setAttribute('d', d); s.append(p); return s;
}
function kartDugme(eylem, ad, is) {
  const b = el('button', 'parti-dugme'); b.type = 'button'; b.dataset.eylem = eylem;
  b.setAttribute('aria-label', ad); b.title = ad; b.append(simge(SIMGE[eylem])); b.addEventListener('click', is); return b;
}
function kartKur() {                                   // konsol: sahnenin üstünde, #sahne'nin DIŞINDA (tıklaması mikrofona gitmez)
  const yuva = el('div', 'parti-yuva'), kok = el('section', 'parti-kart');
  kok.setAttribute('aria-label', 'Şimdi çalıyor');
  const kapak = el('canvas', 'parti-kapak'); kapak.width = kapak.height = 88; kapak.setAttribute('aria-hidden', 'true');
  const dalgaS = el('span', 'parti-dalga'); dalgaS.setAttribute('aria-hidden', 'true'); dalgaS.append(el('i'), el('i'), el('i'));
  const ust = el('div', 'parti-ust'), sira = el('span', 'parti-sira'), ad = el('b', 'parti-ad'), bilgi = el('div', 'parti-bilgi'), bas = el('div', 'parti-bas');
  ust.append(el('span', 'parti-etiket', 'Çalıyor'), dalgaS, sira); bilgi.append(ust, ad); bas.append(kapak, bilgi);
  const ilerle = el('div', 'parti-ilerle'), dolu = el('i');
  ilerle.setAttribute('role', 'progressbar'); ilerle.setAttribute('aria-label', 'Parça ilerlemesi');
  ilerle.setAttribute('aria-valuemin', '0'); ilerle.setAttribute('aria-valuemax', '100'); ilerle.append(dolu);
  const durdur = kartDugme('duraklat', 'Duraklat', duraklat), dugmeler = el('div', 'parti-dugmeler'), alt = el('div', 'parti-alt'), sure = el('span', 'parti-sure', '0:00');
  dugmeler.append(durdur, kartDugme('sonraki', 'Sonraki parça', sonraki), kartDugme('kapat', 'Partiyi durdur', () => {
    kapat(); const d = document.getElementById('dinlemeAc'); if (d) d.focus();
  }));
  alt.append(sure, dugmeler); kok.append(bas, ilerle, alt); yuva.append(kok);
  kap.before(yuva);
  kart = { yuva, kok, ad, sira, ilerle, dolu, sure, durdur, kx: kapak.getContext('2d'), saniye: -1, oran: -1, denetT: 0, kirmizi: false, cizildi: false };
}
function duraklat() {
  if (!ses || !P.acik) return;
  if (!ses.paused) { ses.pause(); return; }
  if (ac) ac.resume().catch(() => {});
  const r = ses.play(); if (r && r.catch) r.catch(() => {});
}
function kartDurumu() {
  if (!kart) return;
  const d = ses.paused, ad = d ? 'Sürdür' : 'Duraklat';
  kart.kok.toggleAttribute('data-durdu', d);
  kart.durdur.setAttribute('aria-label', ad); kart.durdur.title = ad;
  kart.durdur.querySelector('path').setAttribute('d', SIMGE[d ? 'surdur' : 'duraklat']);
}
const sureYaz = (sn) => Math.floor(sn / 60) + ':' + String(Math.floor(sn % 60)).padStart(2, '0');
function kartCiz(t) {
  const top = ses.duration, an = ses.currentTime || 0, sn = Math.floor(an), bilinir = isFinite(top) && top > 0;
  if (sn !== kart.saniye) {
    kart.saniye = sn;
    kart.sure.textContent = sureYaz(sn) + (bilinir ? ' / ' + sureYaz(top) : '');
    kart.ilerle.setAttribute('aria-valuenow', String(bilinir ? Math.round(100 * an / top) : 0));
  }
  const oran = bilinir ? Math.min(1, an / top) : 0;
  if (Math.abs(oran - kart.oran) > 0.001) { kart.oran = oran; kart.dolu.style.transform = 'scaleX(' + oran.toFixed(4) + ')'; }
  if (t >= kart.denetT) {                              // saniyede bir: cam (kademe >= 2) ve oto onay kırmızısı
    kart.denetT = t + 1000;
    const q = K.holo ? K.holo.olcum().kademe : 0, oto = document.getElementById('otoOnay');
    kart.kok.toggleAttribute('data-cam', q >= 2);
    kart.kirmizi = !!(oto && oto.checked);
  }
  if (azalt.matches && kart.cizildi) return;          // hareketi azalt: mini ekolayzer tek kare kalır
  kart.cizildi = true;
  const c = kart.kx, W = 88, taban = K.partiSes && K.partiSes.ton != null ? K.partiSes.ton : ton;
  c.clearRect(0, 0, W, W);
  for (let i = 0; i < 8; i++) {                       // kapak yok: parti tonuyla canlı mini ekolayzer
    let v = 0; for (let j = 0; j < 9; j++) v += yum[i * 9 + j]; v = Math.min(1, v / 9 * 1.6);
    const h = 6 + v * 66;
    c.fillStyle = kart.kirmizi ? `hsl(358,60%,${58 + 20 * v}%)` : `hsl(${Math.round(taban + i * 45) % 360},92%,${60 + 18 * v}%)`;
    c.fillRect(8 + i * 9.5, (W - h) / 2, 6, h);
  }
}

function gorselKur() {
  if (serit || kart || !kap) return;
  stil();
  if (!K.holo) {
    tuval = document.createElement('canvas'); tuval.className = 'parti-tuval'; cx = tuval.getContext('2d');
    const ilk = kap.querySelector('canvas');           // çekirdeğin tuvalinin hemen üstü; pencere ve pano bunun da üstünde kalır
    if (ilk) ilk.after(tuval); else kap.prepend(tuval);
  }
  if (!TV && document.documentElement.dataset.holo === '1' && kap.parentElement) kartKur();
  else {
    serit = document.createElement('div'); serit.className = 'parti-serit';
    const ad = document.createElement('b'); serit.append('PARTİ MODU', ad);
    if (!TV) { const x = document.createElement('button'); x.type = 'button'; x.textContent = '✕'; x.title = 'Bu cihazda kapat'; x.addEventListener('click', kapat); serit.append(x); }
    kap.append(serit);
  }
  son = performance.now(); raf = requestAnimationFrame(ciz);
}

function dugmeGoster() {                              // tarayıcı kendiliğinden çalmaya izin vermedi: bir dokunuş gerekir
  if (dugme || !P.acik || !kap) return;
  dugme = document.createElement('button'); dugme.type = 'button'; dugme.className = 'parti-baslat'; dugme.textContent = '▶  Parti modunu başlat';
  dugme.addEventListener('click', () => { if (ac) ac.resume().catch(() => {}); const r = ses.play(); if (r && r.catch) r.catch(() => {}); });
  (kart ? kart.kok : kap).append(dugme);              // konsolda kartın içinde kendi satırı (telefonda kartı örtmesin)
}
function dugmeKaldir() { if (ac && ac.state !== 'running') return; if (dugme) { dugme.remove(); dugme = null; } }

function cal() {
  if (!P.acik || !P.liste.length) return;
  const p = P.liste[P.sira % P.liste.length];
  if (serit) serit.querySelector('b').textContent = '· ' + p.ad;
  if (kart) { kart.ad.textContent = kart.ad.title = p.ad; kart.sira.textContent = (P.sira % P.liste.length + 1) + '/' + P.liste.length; kart.saniye = -1; }
  ses.src = new URL(p.kaynak, document.baseURI).href;
  if (ac && ac.state === 'suspended') ac.resume().catch(() => {});
  const r = ses.play(); if (r && r.catch) r.catch(() => dugmeGoster());
  clearTimeout(dugmeT); dugmeT = setTimeout(() => { if (P.acik && (ses.paused || (ac && ac.state !== 'running'))) dugmeGoster(); }, 1500);
}
function sonraki() { if (!P.acik) return; P.sira++; cal(); }

function ac_(o) {
  if (!kap) return;
  if (!TV && document.visibilityState !== 'visible') return;      // arka plandaki sekme / cepteki telefon çalmaz
  const liste = (Array.isArray(o.parcalar) ? o.parcalar : []).filter((p) => p && ADRES.test(String(p.kaynak || '')))
    .map((p) => ({ kaynak: String(p.kaynak), ad: String(p.ad || '').replace(/\.[A-Za-z0-9]+$/, '').slice(0, 60) }));
  if (!liste.length) return;
  P.liste = liste; P.sira = 0; P.hata = 0; P.acik = true;
  sesKur();
  if (!K.partiSes) K.partiSes = {baslangic:performance.now(), bas:0, dalga:null, vuruslar:[]};
  K.partiBant = yum;
  if (K.holo) { K.holo.bantlar(yum,K.partiSes); K.holo.ayarla({parti:true}); }
  gorselKur();
  if (kazanc) { kazanc.gain.cancelScheduledValues(ac.currentTime); kazanc.gain.setValueAtTime(1, ac.currentTime); sonKazanc = 1; } else ses.volume = 1;
  cal();
}

function kapat() {
  if (!P.acik) return;
  K.partiBant = K.partiSes = null;
  if (K.holo) { K.holo.bantlar(null); K.holo.ayarla({parti:false}); }
  P.acik = false; K.parti = 0; clearTimeout(dugmeT);
  if (kazanc && ac.state === 'running') kazanc.gain.setTargetAtTime(0, ac.currentTime, 0.1);
  const s = ses; setTimeout(() => { if (!P.acik && s) { s.pause(); s.removeAttribute('src'); s.load(); } }, kazanc ? 420 : 0);
  cancelAnimationFrame(raf); raf = 0;
  for (const e of [tuval, serit, dugme, kart && kart.yuva]) if (e) e.remove();
  tuval = cx = serit = dugme = kart = null; halkalar = []; yum.fill(0); tepe.fill(0);
}

function ciz(t) {
  raf = requestAnimationFrame(ciz);
  const dt = Math.min(0.05, Math.max(0.001, (t - son) / 1000)); son = t;

  if (dugme && ses && !ses.paused && (!ac || ac.state === 'running')) { dugme.remove(); dugme = null; }   // çalmaya başladı
  const caliyor = analiz && ses && !ses.paused;
  if (caliyor) {
    analiz.getByteFrequencyData(frek);
    for (let i = 0; i < N; i++) {
      let m = 0; for (let b = bant[i][0]; b < bant[i][1]; b++) if (frek[b] > m) m = frek[b];
      const v = Math.pow(m / 255, 1.35) * (0.8 + 0.45 * i / N);   // tizler doğal olarak zayıf: biraz yükselt
      yum[i] += (v - yum[i]) * (v > yum[i] ? 0.6 : 0.16);
    }
  } else for (let i = 0; i < N; i++) yum[i] *= 0.9;
  let bas = 0; for (let i = 0; i < 7; i++) bas += yum[i]; bas /= 7;
  basOrt += (bas - basOrt) * Math.min(1, dt * 1.2);
  if (bas > 0.4 && bas > basOrt * 1.2 && t - sonVurus > 210) {    // vuruş: bas, kendi ortalamasının belirgin üstünde
    if (K.holo) {
      K.partiSes.vuruslar.push(t);
      if (K.partiSes.vuruslar.length > 6) K.partiSes.vuruslar.shift();
    } else {
      halkalar.push({ r: 1, a: 0.55 }); if (halkalar.length > 6) halkalar.shift();
    }
    sonVurus = t; vurus = 1; ton = (ton + 28) % 360;
  }
  vurus *= Math.exp(-dt / 0.18);
  K.parti = P.acik ? Math.min(1, bas * 0.75 + vurus * 0.4) : 0;

  const hedef = K.mod === 'konusuyor' || K.mod === 'duyuyor' ? 0.2 : 1;   // Maestro konuşurken / patronu duyarken müzik kısılır
  if (hedef !== sonKazanc && P.acik) { sonKazanc = hedef; if (kazanc) kazanc.gain.setTargetAtTime(hedef, ac.currentTime, 0.15); else if (ses) ses.volume = hedef; }

  if (kart && ses) kartCiz(t);
  if (K.holo) {
    if (caliyor) analiz.getByteTimeDomainData(dalga);
    K.partiSes.dalga = caliyor ? dalga : null;
    K.partiSes.bas = K.parti;
    // Parti, hologram betiğinden önce başladıysa eski çizim katmanını bırak.
    if (tuval) { tuval.remove(); tuval = cx = null; }
    return;
  }
  const w = tuval.clientWidth, h = tuval.clientHeight, o = TV ? 1 : Math.min(2, window.devicePixelRatio || 1);
  if (!w || !h) return;
  if (tuval.width !== Math.round(w * o) || tuval.height !== Math.round(h * o)) { tuval.width = Math.round(w * o); tuval.height = Math.round(h * o); }
  cx.setTransform(o, 0, 0, o, 0, 0); cx.clearRect(0, 0, w, h);
  if (caliyor) analiz.getByteTimeDomainData(dalga);
  const xm = w / 2, ym = h / 2, m = Math.min(w, h), R = m * (0.3 + vurus * 0.012), uz = m * 0.17;
  donus += dt * 0.05;
  cx.globalCompositeOperation = 'lighter'; cx.lineCap = 'round';

  for (const hk of halkalar) {                        // vuruş halkaları
    hk.r += dt * 1.3; hk.a *= Math.exp(-dt / 0.45);
    cx.beginPath(); cx.arc(xm, ym, R * hk.r, 0, Math.PI * 2);
    cx.strokeStyle = `hsla(${ton},95%,65%,${hk.a.toFixed(3)})`; cx.lineWidth = 2; cx.stroke();
  }

  if (caliyor) {                                      // dalga halkası (zaman alanı)
    const adim = Math.floor(dalga.length / 180), r0 = R * 0.9;
    cx.beginPath();
    for (let j = 0; j <= 180; j++) {
      const a = (j % 180) / 180 * Math.PI * 2 - donus * 2, r = r0 + (dalga[(j % 180) * adim] - 128) / 128 * m * 0.05;
      const x = xm + Math.cos(a) * r, y = ym + Math.sin(a) * r; if (j) cx.lineTo(x, y); else cx.moveTo(x, y);
    }
    cx.strokeStyle = `hsla(${(ton + 170) % 360},90%,72%,0.65)`; cx.lineWidth = 1.5; cx.stroke();
  }

  cx.lineWidth = Math.max(2, Math.PI * R / N * 0.6);  // çubuklar ve tepe noktaları
  for (let i = 0; i < N; i++) {
    tepe[i] = Math.max(tepe[i] - dt * 0.4, yum[i]);
    const boy = 3 + yum[i] * uz * (1 + vurus * 0.15), tb = 8 + tepe[i] * uz * (1 + vurus * 0.15), renk = (ton + i / N * 150) % 360;
    for (const yon of [-1, 1]) {
      const a = -Math.PI / 2 + yon * (i + 0.5) / N * Math.PI + donus, c = Math.cos(a), s = Math.sin(a);
      cx.beginPath(); cx.moveTo(xm + c * R, ym + s * R); cx.lineTo(xm + c * (R + boy), ym + s * (R + boy));
      cx.strokeStyle = `hsla(${renk},95%,${55 + yum[i] * 20}%,${0.55 + yum[i] * 0.45})`; cx.stroke();
      cx.beginPath(); cx.arc(xm + c * (R + tb), ym + s * (R + tb), 1.3, 0, Math.PI * 2);
      cx.fillStyle = `hsla(${renk},100%,82%,0.8)`; cx.fill();
    }
  }

  if (caliyor) {                                      // altta yatay dalga
    const y0 = h - m * 0.07, adim = Math.floor(dalga.length / 160);
    cx.beginPath();
    for (let j = 0; j <= 160; j++) { const y = y0 + (dalga[Math.min(dalga.length - 1, j * adim)] - 128) / 128 * m * 0.06; if (j) cx.lineTo(j / 160 * w, y); else cx.moveTo(0, y); }
    cx.strokeStyle = `hsla(${(ton + 60) % 360},90%,65%,0.35)`; cx.lineWidth = 1.5; cx.stroke();
  }
  cx.globalCompositeOperation = 'source-over';
}

window.addEventListener('maestro-parti', (e) => { const o = e.detail || {}; if (o.acik) ac_(o); else kapat(); });
