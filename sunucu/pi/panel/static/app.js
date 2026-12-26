import * as THREE from './three.module.min.js?v=2';   // ?v=: dosya değişince artırılır (önbellek: sw.js)

// =====================================================================================================================
// Çekirdek (reaktör, 2026-12-01): ortadaki "yapay zekâ beyni". Durumlar belirgin biçimde ayrışır:
//   bos (dinlenme)    yavaş nefes, sakin yörüngede parçacıklar
//   uyku / bağlı değil  sönük, çok yavaş; bağlı değilken arada titrer
//   dinliyor / duyuyor  parçacıklar ve dalgalar İÇE çekilir; hız ve sıklık mikrofon düzeyiyle (K.seviye) artar
//   dusunuyor         parçacıklar yassı bir girdaba toplanır, halkalar hızlanır, çekirdekten kabuğa enerji yayları
//   konusuyor         parlama ses düzeyiyle atar, ses tepelerinde DIŞA dalga, parçacıklar dışa akar
//   onay bekleme      kehribar renk, dikkat nabzı ve aralıklı dalga (K.onay > 0)
//   otomatik onay     kırmızı tema, daha hızlı ve "saldırgan": çıtırdayan yaylar, kalp atışı gibi parlama
// Olaylarda kısa patlamalar ('maestro-cekirdek' olayı, konsol.js): uyan, yanit, tamam, hata, ajan, onay, soz.
// Uydular orkestranın üyeleridir (alt ajan tanımları); çalışan üyenin uydusu dolar ve çekirdekle arasında enerji ışını akar.
// Başarım: parçacık sayısı cihaza göre (dokunmatik, çekirdek sayısı, masa), kare süresi ölçülür ve gerekirse azaltılır;
// sekme gizliyken ya da çekirdek ekranda değilken çizim durur; prefers-reduced-motion'da sade sürüm (akış, dalga, yay yok).
// Kütüphane: yalnız three.js (r160, yerel). Son işlem (bloom) yok: ışıma eklemeli harmanlanan ışık dokularıyla.
// =====================================================================================================================
const HOLO = document.documentElement.dataset.holo === '1';
const MASA = document.documentElement.dataset.masa === '1';
const kap = document.getElementById('sahne');
const hareketSorgu = matchMedia('(prefers-reduced-motion: reduce)');
let azHareket = hareketSorgu.matches;
const dokunmatik = matchMedia('(pointer: coarse)').matches || innerWidth < 760;
const islemci = navigator.hardwareConcurrency || 4;
// Bütçe: akım parçacığı, hale noktası, iç toz, piksel oranı üst sınırı
const BUTCE = MASA ? { akim: 220, hale: 260, toz: 220, oran: 1.5 }
  : dokunmatik ? { akim: islemci >= 8 ? 700 : 420, hale: 520, toz: 360, oran: 1.75 }
  : { akim: islemci >= 8 ? 1500 : 950, hale: 900, toz: 520, oran: 2 };

const renderer = HOLO ? null : new THREE.WebGLRenderer({ antialias: !dokunmatik, alpha: true, powerPreference: 'low-power' });
if (renderer) {
  renderer.setPixelRatio(Math.min(devicePixelRatio, BUTCE.oran));
  kap.prepend(renderer.domElement);
}
const sahne = new THREE.Scene();
const kamera = new THREE.PerspectiveCamera(42, 1, 0.1, 100);
kamera.position.set(0, 0, 8.2);

// Marka renkleri (index.html :root ile aynı): iyi Cyan, uyarı Amber, hata #D9777A, duyuyor Emerald, SENSEI Violet; uyku Cyan'ın koyu tonu.
const RENK = { iyi: new THREE.Color('#00D4FF'), uyari: new THREE.Color('#F59E0B'), kotu: new THREE.Color('#D9777A'), duy: new THREE.Color('#10B981'),
  uyku: new THREE.Color('#0B5A6E'), sensei: new THREE.Color('#7C3AED'), beyaz: new THREE.Color('#FFFFFF'),
  kopuk: new THREE.Color('#D9777A').lerp(new THREE.Color('#3A3F55'), 0.6) };   // bağlı değil: soluk, griye çalan hata tonu
const TEMA = { mavi: [getComputedStyle(document.documentElement).getPropertyValue('--cekirdek').trim() || '#00D4FF', '#0B5A6E'], kirmizi: ['#D9777A', '#6E3436'] };
let saldirgan = false;                             // otomatik onay açık: kırmızı ve hızlı
function temaUygula(t) { const x = TEMA[t] || TEMA.mavi; RENK.iyi.set(x[0]); RENK.uyku.set(x[1]); saldirgan = t === 'kirmizi'; }
window.addEventListener('tema', e => temaUygula(e.detail));
try { temaUygula(localStorage.getItem('maestroTema')); } catch { temaUygula('mavi'); }
// duygu renkleri; nötr/sakin = null (tema rengi)
const DUYGU = { nese: new THREE.Color('#ffc93c'), ofke: new THREE.Color('#ff2e3a'), uzuntu: new THREE.Color('#6b5bff'), heyecan: new THREE.Color('#ff8a1e'), saskinlik: new THREE.Color('#c8fbff') };
const DUYGU_SN = 8000;
const renk = RENK.iyi.clone(), ciz_ = new THREE.Color(), sicak = new THREE.Color(), flasRenk = new THREE.Color();
let hedefRenk = RENK.kotu, etkinlik = 0.15, hedefEtkinlik = 0.15;
// konsol.js buradan çekirdeği sürer: mod = bos | uyku | dinliyor | duyuyor | dusunuyor | konusuyor, seviye = 0..1 (ses düzeyi),
// onay = bekleyen kart sayısı, duygu/duyguT = son sözün tonu
const K = (window.maestroCekirdek = window.maestroCekirdek || { mod: 'bos', seviye: 0 });
let seviye = 0;

// ---------- ışık dokuları (tuvalde bir kez üretilir) ----------
function isikDokusu(boyut, duraklar) {
  const c = document.createElement('canvas'); c.width = c.height = boyut;
  const g = c.getContext('2d'), r = boyut / 2, gr = g.createRadialGradient(r, r, 0, r, r, r);
  for (const [k, a] of duraklar) gr.addColorStop(k, `rgba(255,255,255,${a})`);
  g.fillStyle = gr; g.fillRect(0, 0, boyut, boyut);
  return new THREE.CanvasTexture(c);
}
const DOKU_ISIK = isikDokusu(128, [[0, 1], [0.12, 0.8], [0.32, 0.28], [0.62, 0.07], [1, 0]]);
const DOKU_NOKTA = isikDokusu(32, [[0, 1], [0.35, 0.65], [1, 0]]);

const ekle = { transparent: true, blending: THREE.AdditiveBlending, depthWrite: false };
const boyali = [];                                 // tema rengini izleyen malzemeler (her karede renk yazılır)
const cizgiMat = (op) => { const m = new THREE.LineBasicMaterial({ color: renk, opacity: op, ...ekle }); boyali.push(m); return m; };

// ---------- çekirdek: dış kafes, iç kristal, iç toz, enerji yayları ----------
const cekirdek = new THREE.Group();
sahne.add(cekirdek);
const kafes = new THREE.LineSegments(new THREE.WireframeGeometry(new THREE.IcosahedronGeometry(1.25, 1)), cizgiMat(0.5));
const ic = new THREE.LineSegments(new THREE.WireframeGeometry(new THREE.OctahedronGeometry(0.62, 0)), cizgiMat(0.95));
cekirdek.add(kafes, ic);
function noktaKure(n, r, sapma, boyut, opak) {
  const p = new Float32Array(n * 3);
  for (let i = 0; i < n; i++) {
    const u = Math.random() * 2 - 1, t = Math.random() * Math.PI * 2, s = Math.sqrt(1 - u * u), rr = r + (Math.random() - 0.5) * sapma;
    p.set([rr * s * Math.cos(t), rr * u, rr * s * Math.sin(t)], i * 3);
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.BufferAttribute(p, 3));
  const m = new THREE.PointsMaterial({ color: renk, size: boyut, map: DOKU_NOKTA, opacity: opak, sizeAttenuation: true, ...ekle });
  boyali.push(m);
  return new THREE.Points(g, m);
}
const toz = noktaKure(BUTCE.toz, 0.36, 0.3, 0.05, 0.95);
const hale = noktaKure(BUTCE.hale, 2.9, 1.6, 0.03, 0.45);
cekirdek.add(toz);
sahne.add(hale);

// sıcak öz ve ışıma: eklemeli ışık dokuları (son işlem yerine)
const parlama = new THREE.Sprite(new THREE.SpriteMaterial({ map: DOKU_ISIK, color: renk, opacity: 0.4, ...ekle }));
const oz = new THREE.Sprite(new THREE.SpriteMaterial({ map: DOKU_ISIK, color: 0xffffff, opacity: 0.5, ...ekle }));
parlama.scale.setScalar(3.4); oz.scale.setScalar(1);
boyali.push(parlama.material);
sahne.add(parlama, oz);

// enerji yayları: çekirdekten kabuğa kırık çizgiler (düşünürken, alt ajan başlarken, otomatik onayda çıtırtı)
const YAY_N = 5, YAY_P = 9;
const yayKonum = new Float32Array(YAY_N * (YAY_P - 1) * 6);
const yayGeo = new THREE.BufferGeometry();
yayGeo.setAttribute('position', new THREE.BufferAttribute(yayKonum, 3).setUsage(THREE.DynamicDrawUsage));
const yayMat = new THREE.LineBasicMaterial({ color: 0xffffff, opacity: 0, ...ekle });
const yaylar = new THREE.LineSegments(yayGeo, yayMat);
cekirdek.add(yaylar);
const _a = new THREE.Vector3(), _b = new THREE.Vector3(), _d = new THREE.Vector3(), _p = new THREE.Vector3(), _q = new THREE.Vector3();
function rastgeleYon(v) { const u = Math.random() * 2 - 1, t = Math.random() * Math.PI * 2, s = Math.sqrt(1 - u * u); return v.set(s * Math.cos(t), u, s * Math.sin(t)); }
function yayUret(n) {
  let k = 0;
  for (let a = 0; a < n; a++) {
    rastgeleYon(_d); _a.copy(_d).multiplyScalar(0.22 + Math.random() * 0.15);
    _b.copy(_d).add(rastgeleYon(_q).multiplyScalar(0.45)).normalize().multiplyScalar(1.05 + Math.random() * 0.25);
    let onceki = _p.copy(_a);
    for (let i = 1; i < YAY_P; i++) {
      const f = i / (YAY_P - 1), sap = Math.sin(f * Math.PI) * 0.22;
      _q.copy(_a).lerp(_b, f).add(rastgeleYon(_d).multiplyScalar(i === YAY_P - 1 ? 0 : sap * Math.random()));
      yayKonum.set([onceki.x, onceki.y, onceki.z, _q.x, _q.y, _q.z], k); k += 6;
      onceki = _p.copy(_q);
    }
  }
  yayGeo.setDrawRange(0, n * (YAY_P - 1) * 2);
  yayGeo.attributes.position.needsUpdate = true;
}

// ---------- halkalar: kesik yaylar + çentikli ölçek halkası ----------
function yay(r, bas, uz, opak) {
  const pts = [];
  const adim = Math.max(8, Math.round(uz * 40));
  for (let i = 0; i <= adim; i++) { const a = bas + (uz * i) / adim; pts.push(new THREE.Vector3(Math.cos(a) * r, Math.sin(a) * r, 0)); }
  return new THREE.Line(new THREE.BufferGeometry().setFromPoints(pts), cizgiMat(opak));
}
function halka(r, parcalar, opak) {
  const g = new THREE.Group();
  for (const [b, u] of parcalar) g.add(yay(r, b, u, opak));
  return g;
}
function centik(r, n, boy) {
  const pts = [];
  for (let i = 0; i < n; i++) {
    const a = (i / n) * Math.PI * 2, b = i % 5 === 0 ? boy * 2.2 : boy;
    pts.push(new THREE.Vector3(Math.cos(a) * r, Math.sin(a) * r, 0), new THREE.Vector3(Math.cos(a) * (r + b), Math.sin(a) * (r + b), 0));
  }
  return new THREE.LineSegments(new THREE.BufferGeometry().setFromPoints(pts), cizgiMat(0.42));
}
const halkalar = [
  { o: halka(1.75, [[0, 1.9], [2.3, 1.2], [3.9, 2.0]], 0.85), hiz: 0.5, eksen: [1.15, 0.2, 0] },
  { o: halka(2.05, [[0.4, 2.6], [3.6, 1.7]], 0.55), hiz: -0.34, eksen: [-0.5, 0.9, 0.3] },
  { o: halka(2.4, [[0, 0.9], [1.4, 0.5], [2.5, 2.2], [5.2, 0.8]], 0.45), hiz: 0.22, eksen: [0.25, -0.6, 1.0] },
  { o: centik(2.72, 120, 0.05), hiz: -0.08, eksen: [0, 0, 0] },
];
for (const h of halkalar) { h.o.rotation.set(...h.eksen); sahne.add(h.o); }

// ---------- akım: durumla yön değiştiren parçacık alanı (içe: dinleme, girdap: düşünme, dışa: konuşma) ----------
const AKIM_N = BUTCE.akim, R_IC = 0.55, R_DIS = 3.4;
const akimKonum = new Float32Array(AKIM_N * 3), akimRenk = new Float32Array(AKIM_N * 3);
const A = { r: new Float32Array(AKIM_N), th: new Float32Array(AKIM_N), u: new Float32Array(AKIM_N), k: new Float32Array(AKIM_N), ev: new Float32Array(AKIM_N), f: new Float32Array(AKIM_N) };
function akimYenile(i, r) {
  A.th[i] = Math.random() * Math.PI * 2; A.u[i] = (Math.random() * 2 - 1) * 0.92;
  A.r[i] = r;
}
for (let i = 0; i < AKIM_N; i++) {
  A.k[i] = 0.55 + Math.random() * 0.9; A.ev[i] = 1.45 + Math.pow(Math.random(), 0.8) * 1.85; A.f[i] = Math.random() * 6.28;
  akimYenile(i, A.ev[i]);
}
const akimGeo = new THREE.BufferGeometry();
akimGeo.setAttribute('position', new THREE.BufferAttribute(akimKonum, 3).setUsage(THREE.DynamicDrawUsage));
akimGeo.setAttribute('color', new THREE.BufferAttribute(akimRenk, 3).setUsage(THREE.DynamicDrawUsage));
const akim = new THREE.Points(akimGeo, new THREE.PointsMaterial({ size: 0.065, map: DOKU_NOKTA, vertexColors: true, opacity: 1, sizeAttenuation: true, ...ekle }));
sahne.add(akim);
let aktifN = AKIM_N;
K.kalite = { parcacik: AKIM_N, dusurme: 0 };          // tanılama: konsolda maestroCekirdek.kalite

// ---------- dalgalar: yüzü kameraya dönük genişleyen (dışa) ya da daralan (içe) halkalar ----------
const dalgaGeo = new THREE.RingGeometry(0.972, 1, 112);
const dalgalar = [];
for (let i = 0; i < 9; i++) {
  const m = new THREE.Mesh(dalgaGeo, new THREE.MeshBasicMaterial({ color: 0xffffff, opacity: 0, side: THREE.DoubleSide, ...ekle }));
  m.visible = false; sahne.add(m);
  dalgalar.push({ m, aktif: false, t: 0, sure: 1, r0: 1, r1: 3, op: 0.5, renk: new THREE.Color(), tema: false });
}
const bekleyenDalga = [];
function dalga(r, o = {}) {                       // r: THREE.Color ya da null (o anki çekirdek rengi)
  if (azHareket) return;
  const d = dalgalar.find((x) => !x.aktif) || dalgalar.reduce((a, b) => (a.t / a.sure > b.t / b.sure ? a : b));
  Object.assign(d, { aktif: true, t: 0, sure: o.sure || 1.1, r0: o.r0 ?? 1.15, r1: o.r1 ?? 3.6, op: o.op ?? 0.55, tema: !r });
  if (r) d.renk.copy(r);
  d.m.visible = true;
}
function dalgaSonra(ms, r, o) { bekleyenDalga.push({ an: performance.now() + ms, r, o }); }

// ---------- uydular: orkestra üyeleri ----------
const uyduGeo = new THREE.OctahedronGeometry(0.075, 0);
let uydular = [];                                  // { ad, sensei, gecici, dolu, m, isin, atim, faz, parla }
let bekleyenParla = null;                          // uydusu henüz kurulmamış ajan için parlama (orkestra olayı az sonra gelir)
function uyduKur(liste) {
  const eski = new Map(uydular.map((u) => [u.ad, u]));
  const yeni = [];
  liste.forEach((x, i) => {
    let u = eski.get(x.ad);
    if (u) eski.delete(x.ad);
    else {
      const m = new THREE.Mesh(uyduGeo, new THREE.MeshBasicMaterial({ color: renk, opacity: 0.2, wireframe: true, ...ekle }));
      const isin = new THREE.Line(new THREE.BufferGeometry().setFromPoints([new THREE.Vector3(), new THREE.Vector3()]), new THREE.LineBasicMaterial({ color: renk, opacity: 0, ...ekle }));
      const atim = new THREE.Sprite(new THREE.SpriteMaterial({ map: DOKU_ISIK, color: renk, opacity: 0, ...ekle }));
      atim.scale.setScalar(0.32); isin.visible = atim.visible = false;
      sahne.add(m, isin, atim);
      u = { ad: x.ad, m, isin, atim, faz: 0, parla: 0, olcek: 1 };
    }
    Object.assign(u, { sensei: !!x.sensei, gecici: !!x.gecici, dolu: !!x.dolu, faz: (i / Math.max(1, liste.length)) * Math.PI * 2 });
    if (bekleyenParla && performance.now() - bekleyenParla.an < 2000 && (u.ad === bekleyenParla.ad || (u.gecici && u.ad.startsWith('gecici:' + bekleyenParla.ad + ':')))) { u.parla = 1; bekleyenParla = null; }
    yeni.push(u);
  });
  for (const u of eski.values()) {                 // listeden çıkan uydu
    for (const o of [u.m, u.isin, u.atim]) { sahne.remove(o); o.material.dispose(); }
    u.isin.geometry.dispose();
  }
  uydular = yeni;
}
function uyduBul(ad) {
  ad = String(ad || '').toLowerCase();
  return uydular.find((u) => u.ad === ad) || uydular.find((u) => u.gecici && u.ad.startsWith('gecici:' + ad + ':'));
}

function boyutla() {
  if (HOLO) return;
  const w = Math.max(1, kap.clientWidth), h = Math.max(1, kap.clientHeight);
  renderer.setSize(w, h, false);
  kamera.aspect = w / h;
  kamera.position.z = Math.max(8.4, 9.2 / kamera.aspect);   // dar kutuda da uydular kadraja sığsın
  kamera.updateProjectionMatrix();
}
new ResizeObserver(boyutla).observe(kap);
boyutla();

// ---------- olaylar: kısa patlamalar ----------
const S = { e: 0.3, vr: 0, vt: 0.16, yassi: 1, parlak: 0.5, donus: 0.35, yay: 0, sald: 0 };   // yumuşatılmış durum parametreleri
let patlama = 0, itki = 0, flasG = 0, sars = 0, yayPatla = 0, yayT = 0, dalgaT = 0, sonTepe = 0, ortSeviye = 0, titre = 0;
const sonOlay = {};
function flas(r, g) { flasRenk.copy(r || RENK.beyaz); flasG = Math.max(flasG, g); }
function patla(tur, d) {
  const an = performance.now();
  if (an - (sonOlay[tur] || -1e9) < 900) return;   // aynı olay iki yoldan gelirse (yerel uyandırma + döküm) bir kez
  sonOlay[tur] = an;
  if (tur === 'uyan') { flas(RENK.duy, 0.85); itki -= 2.2; patlama += 0.7; dalga(RENK.duy, { r0: 3.5, r1: 1.05, sure: 0.5, op: 0.5 }); dalgaSonra(420, RENK.duy, { r0: 1.1, r1: 3.8, sure: 0.9, op: 0.6 }); }
  else if (tur === 'yanit') { flas(null, 0.45); itki += 1.6; patlama += 0.55; dalga(null, { r0: 1.15, r1: 3.9, sure: 1.0, op: 0.6 }); }
  else if (tur === 'tamam') { flas(RENK.duy, 0.4); patlama += 0.3; dalga(RENK.duy, { r0: 1.2, r1: 3.2, sure: 1.3, op: 0.4 }); }
  else if (tur === 'hata') { flas(RENK.kotu, 1); sars = 1; itki += 2.6; patlama += 0.9; yayPatla = Math.max(yayPatla, 0.5); dalga(RENK.kotu, { r0: 1.1, r1: 4, sure: 0.75, op: 0.8 }); }
  else if (tur === 'onay') { flas(RENK.uyari, 0.6); patlama += 0.4; dalga(RENK.uyari, { r0: 1.15, r1: 3.4, sure: 1.2, op: 0.6 }); }
  else if (tur === 'soz') { itki -= 1.1; patlama += 0.2; dalga(null, { r0: 3.4, r1: 1.1, sure: 0.65, op: 0.3 }); }
  else if (tur === 'ajan') {
    const ad = String((d && d.ajan) || '').toLowerCase(), u = uyduBul(ad), sensei = ad === 'sensei';
    if (u) u.parla = 1; else bekleyenParla = { ad, an };
    flas(sensei ? RENK.sensei : null, 0.35); patlama += 0.45; yayPatla = Math.max(yayPatla, 0.8);
    dalga(sensei ? RENK.sensei : null, { r0: 1.1, r1: 2.7, sure: 0.8, op: 0.5 });
  }
}
window.addEventListener('maestro-cekirdek', (e) => { const d = e.detail || {}; if (d.tur) patla(d.tur, d); });

// Durum → hedef parametreler. e: enerji, vr: radyal akış (− içe, + dışa), vt: dönme, yassi: girdap basıklığı, parlak: parçacık,
// donus: kafes ve halka hızı, yay: enerji yayı yoğunluğu.
const KIP = {
  bos:       { e: 0.30, vr: 0,     vt: 0.16, yassi: 1,    parlak: 0.50, donus: 0.35, yay: 0 },
  uyku:      { e: 0.12, vr: 0,     vt: 0.05, yassi: 1,    parlak: 0.22, donus: 0.12, yay: 0 },
  dinliyor:  { e: 0.42, vr: -0.22, vt: 0.24, yassi: 1,    parlak: 0.72, donus: 0.55, yay: 0 },
  duyuyor:   { e: 0.62, vr: -0.45, vt: 0.32, yassi: 1,    parlak: 0.92, donus: 0.85, yay: 0 },
  dusunuyor: { e: 0.82, vr: 0,     vt: 1.25, yassi: 0.3,  parlak: 0.88, donus: 2.4,  yay: 0.7 },
  konusuyor: { e: 0.60, vr: 0.3,   vt: 0.28, yassi: 0.85, parlak: 0.68, donus: 0.7,  yay: 0 },
  onay:      { e: 0.48, vr: 0,     vt: 0.14, yassi: 1,    parlak: 0.62, donus: 0.45, yay: 0 },
  kopuk:     { e: 0.10, vr: 0,     vt: 0.04, yassi: 1,    parlak: 0.18, donus: 0.10, yay: 0 },
};
const H = { ...KIP.bos };
function hedefler() {
  const bagliDegil = hedefRenk === RENK.kotu;
  const onayda = (K.onay || 0) > 0 && (K.mod === 'dusunuyor' || K.mod === 'bos');
  const k = bagliDegil && (K.mod === 'bos' || K.mod === 'uyku') ? 'kopuk' : onayda ? 'onay' : KIP[K.mod] ? K.mod : 'bos';
  Object.assign(H, KIP[k]);
  if (k === 'dinliyor' || k === 'duyuyor') { H.vr -= seviye * 2.2; H.e += seviye * 0.35; H.parlak += seviye * 0.3; }
  if (k === 'konusuyor') { H.vr += seviye * 2.6; H.e += seviye * 0.4; H.parlak += seviye * 0.5; }
  H.e += etkinlik * 0.12; H.donus += etkinlik * 0.6;
  if (saldirgan && k !== 'kopuk') { H.e += 0.2; H.parlak += 0.2; H.vt *= 1.6; H.donus *= 1.7; H.yay = Math.max(H.yay, 0.3); }
  return k;
}

// ---------- çizim döngüsü (gizliyken ve ekran dışındayken durur) ----------
let t = 0, icAci = 0, son = performance.now(), calisiyor = false, rafId = 0, gorunur = true;
const OLC = { n: 0, top: 0, bas: performance.now(), dusur: 0 };
function baslat() {
  if (HOLO || calisiyor || document.hidden || !gorunur) return;
  calisiyor = true; son = performance.now(); OLC.bas = son; OLC.n = OLC.top = 0;
  rafId = requestAnimationFrame(ciz);
}
function durdur() { calisiyor = false; cancelAnimationFrame(rafId); }
document.addEventListener('visibilitychange', () => (document.hidden ? durdur() : baslat()));
if ('IntersectionObserver' in window) new IntersectionObserver((g) => { gorunur = g.some((x) => x.isIntersecting); if (gorunur) baslat(); else durdur(); }).observe(kap);
hareketSorgu.addEventListener?.('change', (e) => { azHareket = e.matches; });

function olcVeAyarla(ham, simdi) {                 // ortalama kare süresi uzunsa parçacıkları azalt (en çok üç kez)
  if (simdi - OLC.bas < 2500 || ham > 250) return;
  OLC.top += ham; OLC.n++;
  if (OLC.n < 90) return;
  const ort = OLC.top / OLC.n; OLC.n = OLC.top = 0;
  if (ort > 24 && OLC.dusur < 3) {
    OLC.dusur++;
    aktifN = Math.max(120, Math.floor(aktifN * 0.62)); akimGeo.setDrawRange(0, aktifN);
    hale.geometry.setDrawRange(0, Math.floor(hale.geometry.attributes.position.count * (OLC.dusur >= 2 ? 0.5 : 0.75)));
    if (OLC.dusur >= 2 && renderer.getPixelRatio() > 1) { renderer.setPixelRatio(1); boyutla(); }
    K.kalite = { parcacik: aktifN, dusurme: OLC.dusur, ort_ms: Math.round(ort) };
  }
}

function akimGuncelle(dt, zaman, r0, g0, b0) {
  const vr = S.vr + itki, vt = S.vt, yassi = S.yassi, parlak = S.parlak * (0.75 + patlama * 0.25);
  const akar = !azHareket && Math.abs(vr) > 0.03, sikis = 1 - (1 - S.yassi) * 0.25;
  for (let i = 0; i < aktifN; i++) {
    let r = A.r[i];
    const k = A.k[i];
    if (!azHareket) {
      if (akar) {
        r += vr * k * dt;
        if (vr < 0 && r < R_IC) akimYenile(i, r = R_DIS - Math.random() * 0.5);
        else if (vr > 0 && r > R_DIS) akimYenile(i, r = R_IC + Math.random() * 0.3);
      } else r += (A.ev[i] * sikis - r) * Math.min(1, dt * 0.8);
      A.r[i] = r;
      A.th[i] += (vt * k * dt) / Math.max(0.75, r * 0.55);
    }
    const u = A.u[i], s = Math.sqrt(1 - u * u), th = A.th[i], j = i * 3;
    akimKonum[j] = r * s * Math.cos(th); akimKonum[j + 1] = r * u * yassi; akimKonum[j + 2] = r * s * Math.sin(th);
    const kenar = Math.min(1, (r - R_IC) / 0.45) * Math.min(1, (R_DIS + 0.1 - r) / 0.7);
    const a = Math.max(0, kenar) * parlak * (0.6 + 0.4 * Math.sin(A.f[i] + zaman * 2.2 * k));
    akimRenk[j] = r0 * a; akimRenk[j + 1] = g0 * a; akimRenk[j + 2] = b0 * a;
  }
  akimGeo.attributes.position.needsUpdate = true;
  akimGeo.attributes.color.needsUpdate = true;
}

function ciz(simdi) {
  if (!calisiyor) return;
  rafId = requestAnimationFrame(ciz);
  const ham = simdi - son, dt = Math.min(0.05, ham / 1000);
  son = simdi;
  olcVeAyarla(ham, simdi);
  etkinlik += (hedefEtkinlik - etkinlik) * Math.min(1, dt * 1.5);
  seviye += (Math.max(K.seviye, K.parti || 0) - seviye) * Math.min(1, dt * 14);   // K.parti: parti modunda bas düzeyi (parti.js)
  const kip = hedefler();
  const yum = Math.min(1, dt * 2.6);
  for (const a in H) S[a] += (H[a] - S[a]) * (a === 'vr' ? Math.min(1, dt * 4) : yum);
  S.sald += ((saldirgan ? 1 : 0) - S.sald) * Math.min(1, dt * 2);
  const sn = simdi / 1000;

  // renk: duyuyor yeşil > duygu tonu > onay kehribar > uyku > durum rengi; olay çakması üstte
  const dGecen = K.duygu ? simdi - (K.duyguT || 0) : Infinity, duygu = dGecen < DUYGU_SN ? DUYGU[K.duygu] : null;
  const hedef = K.mod === 'duyuyor' ? RENK.duy : duygu || (kip === 'onay' ? RENK.uyari : kip === 'kopuk' ? RENK.kopuk : K.mod === 'uyku' ? RENK.uyku : hedefRenk);
  const hizR = K.mod === 'duyuyor' ? 9 : duygu ? 3 : dGecen < DUYGU_SN + 3000 ? 0.7 : 2.4;
  renk.lerp(hedef, Math.min(1, dt * hizR));
  flasG *= Math.exp(-dt / 0.35); patlama *= Math.exp(-dt / 0.6); itki *= Math.exp(-dt / 0.45); sars *= Math.exp(-dt / 0.3); yayPatla *= Math.exp(-dt / 0.5);
  ciz_.copy(renk).lerp(flasRenk, Math.min(1, flasG));
  for (const m of boyali) m.color.copy(ciz_);

  // nefes ve titreme
  const nefesF = kip === 'onay' ? 0.8 : kip === 'uyku' || kip === 'kopuk' ? 0.12 : saldirgan ? 1.1 : 0.22;
  const nefes = azHareket ? 0 : Math.sin(sn * Math.PI * 2 * nefesF) * (kip === 'onay' ? 0.05 : saldirgan ? 0.045 : 0.03);
  if (kip === 'kopuk' && !azHareket && Math.random() < dt * 0.6) titre = 1;   // bağlı değil: arada sönüp yanar
  titre *= Math.exp(-dt / 0.12);
  const sonuk = 1 - titre * 0.7;

  const hiz = azHareket ? 0.08 : S.donus * (1 + S.sald * 0.3);
  t += dt * hiz;
  const sarsinti = azHareket ? 0 : sars;
  icAci += dt * (azHareket ? 0.1 : S.yay * 2.2);    // düşünürken iç kristal ayrıca hızlanır (birikimli açı: geçişte sıçramaz)
  kafes.rotation.y = t * 0.5; kafes.rotation.x = t * 0.21 + (azHareket ? 0 : (Math.random() - 0.5) * 0.05 * S.sald);
  ic.rotation.y = -t * 1.3 - icAci; ic.rotation.z = t * 0.8;
  toz.rotation.y = t * 0.9;
  hale.rotation.y = t * 0.05; hale.rotation.x = Math.sin(t * 0.1) * 0.1;
  kafes.material.opacity = (0.28 + S.e * 0.4) * sonuk;
  ic.material.opacity = (0.6 + S.e * 0.4) * sonuk;
  toz.material.opacity = (0.45 + S.e * 0.5) * sonuk;
  hale.material.opacity = (0.22 + S.e * 0.3) * sonuk;
  toz.scale.setScalar(1 + seviye * 1.6 + patlama * 0.4);
  cekirdek.scale.setScalar(1 + nefes + seviye * 0.32 + patlama * 0.1);
  for (const h of halkalar) h.o.rotateZ(dt * h.hiz * (0.4 + S.donus * 1.1));

  // ışıma: enerji, ses düzeyi ve patlamayla
  parlama.material.opacity = Math.min(0.95, (0.16 + S.e * 0.42 + seviye * 0.3 + patlama * 0.35 + nefes * 1.2) * sonuk);
  parlama.scale.setScalar(2.9 + S.e * 1.3 + seviye * 1.5 + patlama * 1.1 + nefes * 6);
  sicak.copy(ciz_).lerp(RENK.beyaz, 0.55);
  oz.material.color.copy(sicak);
  oz.material.opacity = Math.min(1, (0.22 + S.e * 0.45 + seviye * 0.45 + patlama * 0.5) * sonuk);
  oz.scale.setScalar(0.75 + S.e * 0.35 + seviye * 0.9 + patlama * 0.45);

  // akım parçacıkları
  akimGuncelle(dt, sn, ciz_.r, ciz_.g, ciz_.b);

  // enerji yayları
  const yayG = azHareket ? 0 : Math.min(1, S.yay + yayPatla);
  if (yayG > 0.04) {
    yayT -= dt;
    if (yayT <= 0) { yayUret(Math.max(1, Math.round(1 + yayG * (YAY_N - 1) * Math.random()))); yayT = 0.06 + Math.random() * (saldirgan ? 0.1 : 0.14); }
    yayMat.color.copy(sicak);
    yayMat.opacity = yayG * (0.35 + Math.random() * 0.6) * (saldirgan && S.yay < 0.5 ? (Math.random() < 0.35 ? 1 : 0.15) : 1);
    yaylar.visible = true;
  } else yaylar.visible = false;

  // dalgalar: dinlerken içe (düzeyle sıklaşır), konuşurken ses tepesinde dışa, onayda aralıklı kehribar
  if (!azHareket) {
    dalgaT -= dt;
    ortSeviye += (seviye - ortSeviye) * Math.min(1, dt * 2);
    if ((kip === 'dinliyor' || kip === 'duyuyor') && dalgaT <= 0) {
      dalga(K.mod === 'duyuyor' ? RENK.duy : null, { r0: 3.5, r1: 1.05, sure: 0.9 - seviye * 0.3, op: 0.16 + seviye * 0.5 });
      dalgaT = (kip === 'duyuyor' ? 0.55 : 1.1) * (1 - seviye * 0.55);
    } else if (kip === 'konusuyor' && seviye > 0.22 && seviye > ortSeviye + 0.08 && sn - sonTepe > 0.22) {
      sonTepe = sn; dalga(null, { r0: 1.15, r1: 3.6 + seviye, sure: 0.9, op: 0.25 + seviye * 0.5 });
    } else if (kip === 'onay' && dalgaT <= 0) { dalga(RENK.uyari, { r0: 1.2, r1: 3.2, sure: 1.5, op: 0.35 }); dalgaT = 2.4; }
    else if (saldirgan && kip === 'bos' && dalgaT <= 0) { dalga(null, { r0: 1.15, r1: 3.2, sure: 0.7, op: 0.32 }); dalgaT = 1.1; }   // alarm kalp atışı
    for (let i = bekleyenDalga.length - 1; i >= 0; i--) if (simdi >= bekleyenDalga[i].an) { const b = bekleyenDalga.splice(i, 1)[0]; dalga(b.r, b.o); }
  }
  for (const d of dalgalar) {
    if (!d.aktif) continue;
    d.t += dt;
    const f = Math.min(1, d.t / d.sure), e = 1 - Math.pow(1 - f, 2.2);
    d.m.scale.setScalar(d.r0 + (d.r1 - d.r0) * e);
    d.m.material.color.copy(d.tema ? ciz_ : d.renk);
    d.m.material.opacity = d.op * (d.r1 > d.r0 ? 1 - f : Math.sin(f * Math.PI)) * sonuk;
    if (f >= 1) { d.aktif = false; d.m.visible = false; }
  }

  // uydular: yörünge; çalışan üye dolu, büyük ve çekirdeğe ışınla bağlı; SENSEI Violet
  for (const u of uydular) {
    const a = u.faz + t * 0.55, r = 3.25;
    u.m.position.set(Math.cos(a) * r, Math.sin(a * 0.9) * 0.55, Math.sin(a) * r * 0.55);
    u.m.rotation.x = u.m.rotation.y = t * 2 + (u.dolu ? sn * 2 : 0);
    u.parla *= Math.exp(-dt / 0.7);
    const urenk = u.sensei ? RENK.sensei : ciz_;
    u.m.material.color.copy(urenk).lerp(RENK.beyaz, u.parla * 0.6);
    u.m.material.opacity += ((u.dolu ? 1 : 0.16) - u.m.material.opacity) * Math.min(1, dt * 3);
    u.m.material.wireframe = !u.dolu;
    u.olcek += ((u.dolu ? 1.9 + (azHareket ? 0 : Math.sin(sn * 5 + u.faz) * 0.18) : 1) + u.parla * 1.4 - u.olcek) * Math.min(1, dt * 6);
    u.m.scale.setScalar(u.olcek);
    u.isin.visible = u.atim.visible = u.dolu;
    if (u.dolu) {
      _a.copy(u.m.position).normalize().multiplyScalar(1.3);
      const p = u.isin.geometry.attributes.position;
      p.setXYZ(0, _a.x, _a.y, _a.z); p.setXYZ(1, u.m.position.x, u.m.position.y, u.m.position.z); p.needsUpdate = true;
      u.isin.material.color.copy(urenk);
      u.isin.material.opacity = (0.22 + S.e * 0.25 + u.parla * 0.5) * (azHareket ? 1 : 0.75 + Math.random() * 0.25);
      const f = azHareket ? 0.5 : (sn * 0.9 + u.faz) % 1;   // ışın boyunca çekirdekten uyduya akan enerji
      u.atim.position.copy(_a).lerp(u.m.position, f);
      u.atim.material.color.copy(urenk).lerp(RENK.beyaz, 0.35);
      u.atim.material.opacity = Math.sin(f * Math.PI) * 0.9;
    }
  }

  kamera.position.x = sarsinti ? (Math.random() - 0.5) * sarsinti * 0.12 : 0;
  kamera.position.y = sarsinti ? (Math.random() - 0.5) * sarsinti * 0.12 : 0;
  renderer.render(sahne, kamera);
}
baslat();

// ---------- HUD verisi ----------
const $ = (id) => document.getElementById(id);
const metin = (id, v) => { const e = $(id); if (e) e.textContent = v; };
function cubuk(id, yuzde, uyari, kotu) {
  const e = $(id);
  e.style.width = Math.max(0, Math.min(100, yuzde)) + '%';
  e.className = yuzde >= kotu ? 'kotu' : yuzde >= uyari ? 'uyari' : '';
}
function sure(sn) {
  const g = Math.floor(sn / 86400), s = Math.floor((sn % 86400) / 3600), d = Math.floor((sn % 3600) / 60);
  return g ? `${g}g ${s}s` : s ? `${s}s ${d}dk` : `${d}dk`;
}
function satir(ul, ad, iyi, deger, soluk) {
  const li = document.createElement('li');
  const n = document.createElement('span'); n.className = 'n' + (iyi ? ' iyi' : soluk ? ' soluk' : '');
  const a = document.createElement('span'); a.className = 'ad'; a.textContent = ad;
  const d = document.createElement('span'); d.className = 'deger'; d.textContent = deger;
  li.append(n, a, d); ul.append(li);
}
// Altyapı listesinin üç satırı (2026-12-13): Ortak (Engine olay çekimi), Kanarya (son tur), Pi kodu (maestro-guncelle). Panel /api/durum'da
// yalnız sayı, yaş ve sabit ad / durum gönderir (masaya hiç); burada da yalnız sabit metinle yazılır. Alan yoksa ya da tanınmazsa "bilinmiyor".
// ALTYAPI-EK-SAF-BAS (saf: node'da sınanır: sunucu/posta/altyapi_ek.test.mjs)
const EK_FARK = { guncel: 'güncel', yeni_var: 'depoda yeni var', pi_farkli: "Pi'de farklı", hata: 'fark alınamadı' };
function yasYazi(sn) {
  if (typeof sn !== 'number' || !Number.isFinite(sn) || sn < 0) return '';
  return sn < 60 ? 'az önce' : sn < 3600 ? Math.floor(sn / 60) + ' dk önce' : sn < 86400 ? Math.floor(sn / 3600) + ' sa önce' : Math.floor(sn / 86400) + ' gün önce';
}
function altyapiEkSatirlari(d) {                      // → [{ad, deger, sinif: iyi | uyari | kotu | soluk, ipucu}]
  const nesne = (x) => (x && typeof x === 'object' ? x : {});
  const o = nesne(d && d.ortak), k = nesne(d && d.kanarya), p = nesne(d && d.pi_kodu), s = [];
  const oy = yasYazi(o.yas_sn), ky = yasYazi(k.yas_sn);
  s.push(o.durum === 'tamam' ? { ad: 'Ortak', deger: oy || 'bağlı', sinif: 'iyi', ipucu: 'Engine olaylarının son başarılı çekimi: ' + (oy || 'bilinmiyor') }
    : o.durum === 'eski' ? { ad: 'Ortak', deger: oy || 'eski', sinif: 'uyari', ipucu: 'Engine olaylarının son başarılı çekimi: ' + oy + ' (5 dakikadan eski)' }
    : o.durum === 'ulasilamiyor' ? { ad: 'Ortak', deger: 'ulaşılamıyor', sinif: 'kotu', ipucu: 'Engine olay çekimi hata veriyor; son başarılı çekim: ' + (oy || 'yok') }
    : o.durum === 'kapali' ? { ad: 'Ortak', deger: 'bağlı değil', sinif: 'soluk', ipucu: 'Ortak bu kurulumda bağlı değil; isteğe bağlıdır.' }
    : { ad: 'Ortak', deger: 'bilinmiyor', sinif: 'soluk', ipucu: 'Engine olay çekimi henüz yapılmadı' });
  const sayi = Number.isInteger(k.gecen) && Number.isInteger(k.toplam) && k.toplam > 0 ? k.gecen + '/' + k.toplam : '';
  const dusen = (Array.isArray(k.dusen) ? k.dusen : []).filter((x) => typeof x === 'string').map((x) => x.slice(0, 40));
  const atlanan = Number.isInteger(k.atlanan) && k.atlanan > 0 ? k.atlanan : 0;   // tur süresi yetmediği için denetlenemeyen (düşen değil)
  s.push(k.durum === 'tamam' && sayi ? { ad: 'Kanarya', deger: sayi + (ky ? ' · ' + ky : ''), sinif: 'iyi', ipucu: 'Son tur: bütün denetimler geçti (' + (ky || '?') + ')' }
    : k.durum === 'dusen' && sayi ? { ad: 'Kanarya', deger: sayi + ' · ' + (dusen[0] || 'bilinmeyen denetim') + (dusen.length > 1 ? ' +' + (dusen.length - 1) : ''), sinif: 'uyari',
      ipucu: 'Son turda düşen: ' + (dusen.join(', ') || 'bilinmeyen denetim') + (ky ? ' (' + ky + ')' : '') + (atlanan ? ' · ' + atlanan + ' denetim atlandı' : '') }
    : k.durum === 'atlandi' && sayi ? { ad: 'Kanarya', deger: sayi + ' · ' + atlanan + ' denetlenemedi' + (ky ? ' · ' + ky : ''), sinif: 'uyari',
      ipucu: 'Son turda ' + atlanan + ' denetim süre yetmediği için atlandı; düşen yok (' + (ky || '?') + ')' }
    : k.durum === 'eski' ? { ad: 'Kanarya', deger: 'eski · ' + (ky || '?'), sinif: 'uyari', ipucu: 'Son tur ' + (ky || '?') + '; kanarya zamanlayıcısı çalışmıyor olabilir' }
    : { ad: 'Kanarya', deger: 'bilinmiyor', sinif: 'soluk', ipucu: 'Kanarya sonucu okunamadı (hiç çalışmadı ya da dosya yok)' });
  if (p.durum !== 'tamam') s.push({ ad: 'Pi kodu', deger: 'bilinmiyor', sinif: 'soluk', ipucu: 'Güncelleyicinin durum dosyası okunamadı' });
  else {
    const commit = typeof p.commit === 'string' && /^[0-9a-f]{7}$/.test(p.commit) ? p.commit : '–';
    const fark = p.hata_isareti === true ? 'HATA durumu' : EK_FARK[p.fark] || 'fark bakılmadı', fy = yasYazi(p.fark_yas_sn);
    const bek = p.bekleyen === true;
    s.push({ ad: 'Pi kodu', deger: commit + ' · ' + fark + (bek ? ' · yeniden başlatma bekliyor' : ''),
      sinif: p.hata_isareti === true || p.fark === 'hata' || bek ? 'uyari' : p.fark === 'guncel' ? 'iyi' : 'soluk',
      ipucu: 'Kurulu commit ' + commit + ' · son fark: ' + fark + (fy ? ' (' + fy + ')' : '') + (bek ? ' · yeniden başlatma bekliyor' : '') });
  }
  return s;
}
function istegeBagliSatirlar(d) {                     // → satir() değerleri [ad, iyi, değer, soluk]; "kurulmadi": hiç kurulmamış, uyarı değil (panel.py birim_hali)
  const t = d.tunel, w = d.servis['maestro-terminal'];
  return [['Tünel', t === 'active', t === 'active' ? 'açık' : t === 'kurulmadi' ? 'kurulmadı' : t || 'kapalı', t === 'kurulmadi'],
    ['Terminal', w === 'active', w === 'active' ? 'hazır' : w === 'kurulmadi' ? 'kurulmadı' : 'kapalı', w === 'kurulmadi']];
}
function takasSatiri(b) {                             // uzun açık kalan makinede takasta soğuk sayfa birikir; sorun ancak kullanılabilir bellek de azsa vardır
  return ['Takas', b.takas < 500 || b.bos >= b.toplam * 0.15, b.takas + ' MB'];
}
function yedekSatiri(y) {                             // çalışmamış birime de systemd "success" der: kanıt bitiş zamanıdır; o da Pi yeniden başlayınca silinir
  const zaman = (y.zaman || '').replace(/^\w+ /, '').replace(/:\d\d \+\d+$/, '');
  return y.sonuc !== 'success' ? ['Yedek', false, 'bekliyor', false] : zaman ? ['Yedek', true, zaman, false] : ['Yedek', false, 'açılıştan beri alınmadı', true];
}
// ALTYAPI-EK-SAF-SON
function ekSatirYaz(ul, s) {
  const li = document.createElement('li'); li.title = s.ipucu || '';
  const n = document.createElement('span'); n.className = 'n' + (s.sinif === 'kotu' ? '' : ' ' + s.sinif);
  const a = document.createElement('span'); a.className = 'ad'; a.textContent = s.ad;
  const v = document.createElement('span'); v.className = 'deger'; v.textContent = s.deger;
  li.append(n, a, v); ul.append(li);
}

// ---------- Orkestra: üyeler ve çalışan alt ajanlar (panelin orkestra_durumu; durumla ve WebSocket olayıyla gelir) ----------
// Sunucu hâli "zaman" ile damgalar: geç gelen durum yanıtı WebSocket'ten gelmiş yeni hâlin üstüne yazmaz. Metin yalnız textContent.
const ORK = { zaman: 0, uyeler: [], suren: [], alinma: performance.now(), sayacT: null };
function orkestraAl(o) {
  if (!o || typeof o !== 'object' || !Array.isArray(o.suren)) return;
  const z = +o.zaman || 0;
  if (z && z < ORK.zaman) return;
  if (z) ORK.zaman = z;
  if (Array.isArray(o.uyeler)) ORK.uyeler = o.uyeler.filter((u) => u && typeof u.ad === 'string');
  ORK.suren = o.suren.filter((s) => s && typeof s.id === 'string');
  if (HOLO) K.ajan = ORK.suren.length;
  ORK.alinma = performance.now();
  orkestraCiz();
  uyduKur(uyduListesi());
}
window.addEventListener('maestro-orkestra', (e) => orkestraAl(e.detail));
// Bu modül sayfada öbürlerini bekletmeden (async) yüklenir: konsol.js ondan ÖNCE çalışıp durum yayımlamış olabilir. index.html'deki küçük tampon
// son orkestra ve tema olayını tutar; burada bir kez uygulanır (tv.html'de tampon yoktur: hiçbir şey yapılmaz).
{ const ilk = window.maestroIlkOlay || {};
  if (document.documentElement.getAttribute('data-tema') === 'kirmizi' || ilk.tema === 'kirmizi') temaUygula(ilk.tema || 'kirmizi');
  if (ilk['maestro-orkestra']) orkestraAl(ilk['maestro-orkestra']); }
const kucuk = (s) => String(s || '').toLowerCase();
function uyduListesi() {
  const l = ORK.uyeler.map((u) => ({ ad: kucuk(u.ad), sensei: kucuk(u.ad) === 'sensei', dolu: ORK.suren.some((s) => kucuk(s.uye) === kucuk(u.ad)) }));
  for (const s of ORK.suren) if (!s.uye || !l.some((x) => x.ad === kucuk(s.uye))) l.push({ ad: 'gecici:' + kucuk(s.tur) + ':' + s.id, gecici: true, sensei: kucuk(s.uye || s.tur) === 'sensei', dolu: true });
  return l.slice(0, 10);
}
function sureYaz(sn) {
  sn = Math.max(0, Math.round(sn));
  const d = Math.floor(sn / 60);
  return d >= 60 ? `${Math.floor(d / 60)}s ${d % 60}dk` : `${d}:${String(sn % 60).padStart(2, '0')}`;
}
function orkestraCiz() {
  const ul = $('uyeler');
  if (MASA || !ul) return;
  ul.textContent = '';
  const satirlar = ORK.uyeler.map((u) => ({ ad: u.etiket || u.ad, rol: u.rol || '', model: u.model || '', sensei: kucuk(u.ad) === 'sensei',
    ipucu: [u.aciklama, u.model && 'model: ' + u.model].filter(Boolean).join(' · '), calisan: ORK.suren.filter((s) => kucuk(s.uye) === kucuk(u.ad)) }));
  for (const s of ORK.suren) if (!s.uye || !ORK.uyeler.some((u) => kucuk(u.ad) === kucuk(s.uye))) satirlar.push({ ad: s.etiket || s.tur || 'alt ajan', rol: '', model: '', gecici: true, calisan: [s] });
  let calisanSayi = 0;
  for (const r of satirlar) {
    const c = r.calisan, li = document.createElement('li');
    li.className = 'uye' + (c.length ? ' calisiyor' : '') + (r.sensei ? ' sensei' : '') + (r.gecici ? ' gecici' : '');
    const nokta = document.createElement('i'), govde = document.createElement('div'), b = document.createElement('b'), k = document.createElement('small'), em = document.createElement('em');
    b.textContent = r.ad;
    if (c.length) {
      calisanSayi += c.length;
      const enUzun = c.reduce((a, s) => (s.gecen > a.gecen ? s : a), c[0]);
      k.textContent = enUzun.ozet || (enUzun.arkaplan ? 'arka planda çalışıyor' : 'çalışıyor');
      em.dataset.baz = String(+enUzun.gecen || 0); em.dataset.n = String(c.length);
      em.textContent = (c.length > 1 ? c.length + ' × ' : '') + sureYaz(+enUzun.gecen || 0);
      li.title = c.map((s) => (s.arkaplan ? 'arka plan · ' : '') + (s.ozet || s.tur || 'alt ajan')).join('\n');
    } else { k.textContent = r.rol; em.textContent = r.model; li.title = r.ipucu; }
    govde.append(b, k); li.append(nokta, govde, em); ul.append(li);
  }
  if (!satirlar.length) {
    const li = document.createElement('li'); li.className = 'uye bos-liste';
    const govde = document.createElement('div'), k = document.createElement('small');
    k.textContent = 'Alt ajan tanımı okunamadı (~/maestro/.claude/agents).';
    govde.append(k); li.append(document.createElement('i'), govde, document.createElement('em')); ul.append(li);
  }
  metin('orkS', calisanSayi ? calisanSayi + ' çalışıyor' : ORK.uyeler.length ? ORK.uyeler.length + ' üye' : '');
  sayacKur();
}
function sayacKur() {                              // çalışan satırların süresi saniyede bir (yalnız çalışan varken)
  clearTimeout(ORK.sayacT);
  if (!ORK.suren.length || MASA) return;
  ORK.sayacT = setTimeout(() => {
    const gecen = (performance.now() - ORK.alinma) / 1000;
    for (const e of document.querySelectorAll('#uyeler em[data-baz]')) e.textContent = (+e.dataset.n > 1 ? e.dataset.n + ' × ' : '') + sureYaz(+e.dataset.baz + gecen);
    sayacKur();
  }, 1000);
}

// Altyapı özeti (yayındaki sürüm, merkez, panel, ajanlar, masa): panelin /api/ag/ozet ucu, durumla aynı aralıkta (panel merkeze
// en çok 30 sn'de bir gider). Masa kipinde (?masa=1) kenar çubuğu yok: istek de yok. Satır kuralı ag.js'te (altyapiSatirlari).
let altyapiSatirlari = null, ozet = null, ozetHata = 0, ozetBekliyor = false;
if (!MASA) import('./ag.js').then((m) => { altyapiSatirlari = m.altyapiSatirlari; ozetYaz($('altyapi')); }).catch(() => {});   // ag.js açılmazsa yalnız bu satırlar görünmez
function ozetYaz(ul) {
  for (const e of ul.querySelectorAll('li[data-ozet]')) e.remove();
  if (!ozet || !altyapiSatirlari) return;
  for (const s of altyapiSatirlari(ozet)) {
    const li = document.createElement('li'); li.dataset.ozet = s.sinif; li.title = s.ipucu || '';
    const n = document.createElement('span'); n.className = 'n' + (s.sinif === 'kotu' ? '' : ' ' + s.sinif);
    const a = document.createElement('span'); a.className = 'ad'; a.textContent = s.ad;
    const d = document.createElement('span'); d.className = 'deger'; d.textContent = s.deger;
    li.append(n, a, d);
    if (s.tikla) {
      const ac = () => { if (window.maestroAjanlar) window.maestroAjanlar.ac(); };
      li.classList.add('tikla'); li.tabIndex = 0; li.setAttribute('role', 'button');
      li.addEventListener('click', ac);
      li.addEventListener('keydown', (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); ac(); } });
    }
    ul.append(li);
  }
}
// Alt bilgideki sürüm: merkezin sürümü (Maestro'nun yayındaki sürümü); panelin yapı işareti ipucunda.
function surumYaz(j) {
  const e = $('surumYazi'); if (!e) return;
  const m = j && j.merkez && j.merkez.erisim === true && j.merkez.surum ? String(j.merkez.surum) : '';
  e.textContent = m ? 'Maestro ' + m : 'Maestro';
  e.title = [m && 'merkez ' + m, j && j.panel && 'panel ' + j.panel].filter(Boolean).join(' · ');
}
async function ozetCek() {
  if (MASA || ozetBekliyor) return;
  ozetBekliyor = true;
  try {
    const r = await fetch('api/ag/ozet', { cache: 'no-store', credentials: 'same-origin' });
    if (!r.ok) throw new Error('HTTP ' + r.status);
    const j = await r.json();
    if (!j || !j.merkez) throw new Error('beklenmeyen yanıt');
    ozet = j; ozetHata = 0;
    surumYaz(j);
  } catch { if (++ozetHata >= 2) ozet = null; }
  finally { ozetBekliyor = false; }
  ozetYaz($('altyapi'));
}

// Yoklama düzeni (2026-12-10 ölçümü: açık her sekme, GİZLİYKEN de, 5 sn'de bir /api/durum + /api/ag/ozet istiyordu: dakikada 24 istek).
//   görünür sekme  durum 5 sn'de bir, altyapı özeti OZET_HER yoklamada bir (15 sn)
//   gizli sekme    GIZLI_HER yoklamada bir (30 sn); sekme yeniden görünür olunca hemen tazelenir. Masa penceresi (MASA) seyreltilmez.
export const YOKLAMA_MS = 5000, GIZLI_HER = 6, OZET_HER = 3;
export function yoklamaSirasi(say, gizli, masa) { return masa || !gizli || say % GIZLI_HER === 0; }   // bu tikte durum istensin mi
export function ozetSirasi(say) { return say % OZET_HER === 0; }
let cekSay = 0;
let hata = 0;
async function cek() {
  const buTur = cekSay++;                                // özet sırası bu yoklamanın sayısına bakar
  try {
    const r = await fetch('api/durum', { cache: 'no-store' });
    if (!r.ok) throw new Error('HTTP ' + r.status);
    const d = await r.json();
    hata = 0;
    const calisiyorMu = d.servis['maestro-panel'] === 'active';
    const sicaklik = d.sicaklik ?? 0, gucSorun = d.guc && d.guc !== '0x0';
    const belY = 100 * (1 - d.bellek.bos / d.bellek.toplam), disY = 100 * (1 - d.disk.bos / d.disk.toplam);
    orkestraAl(d.orkestra);
    const calisanAjan = ORK.suren.length;

    if (!MASA) {
      const simdi = new Date();
      metin('saat', simdi.toLocaleTimeString('tr-TR', { timeZone: globalThis.maestroGenel?.saat, hour12: false }));
      metin('tarih', simdi.toLocaleDateString('tr-TR', { timeZone: globalThis.maestroGenel?.saat, day: '2-digit', month: '2-digit', year: 'numeric' }));
      metin('calisma', sure(d.calisma_sn));
      $('isik').className = 'isik' + (calisiyorMu ? ' iyi' : '');
      metin('durumYazi', calisiyorMu ? 'çevrimiçi' : 'servis kapalı');

      metin('cpuD', d.cpu.toFixed(0) + ' %'); cubuk('cpuC', d.cpu, 70, 90);
      metin('belD', `${((d.bellek.toplam - d.bellek.bos) / 1024).toFixed(1)} / ${(d.bellek.toplam / 1024).toFixed(1)} GB`); cubuk('belC', belY, 75, 90);
      metin('disD', `${d.disk.toplam - d.disk.bos} / ${d.disk.toplam} GB`); cubuk('disC', disY, 75, 90);
      metin('sicD', d.sicaklik == null ? '–' : sicaklik.toFixed(1) + ' °C'); cubuk('sicC', (sicaklik - 30) * 100 / 55, 64, 86);

      const ul = $('altyapi'); ul.textContent = '';
      for (const s of istegeBagliSatirlar(d)) satir(ul, ...s);
      satir(ul, 'Güç', !gucSorun, gucSorun ? 'uyarı ' + d.guc : 'sorunsuz');
      satir(ul, ...yedekSatiri(d.yedek));
      if (d.bellek.takas > 0) satir(ul, ...takasSatiri(d.bellek));
      for (const s of altyapiEkSatirlari(d)) ekSatirYaz(ul, s);
      ozetYaz(ul); if (ozetSirasi(buTur)) ozetCek();   // son bilinen özet hemen (yanıp sönmesin); yenisi OZET_HER yoklamada bir gelir, yerinde değişir

      // claude süreçleri: orkestradan ayrı, küçük satır
      const sx = $('surecS'), surecler = d.surecler || [];
      if (sx) {
        sx.textContent = surecler.length ? `${surecler.length} süreç · ${surecler.reduce((a, x) => a + x.mb, 0)} MB` : 'süreç yok';
        sx.title = surecler.map((x) => `${(x.komut || 'claude').replace(/^claude\s*/, '') || 'claude'} · ${x.mb} MB · ${sure(x.sn)}`).join('\n');
      }
    }

    hedefEtkinlik = Math.min(1, Math.max(d.cpu / 100, calisanAjan * 0.2) + 0.12);
    if (d.konsol) window.dispatchEvent(new CustomEvent('maestro-durum', { detail: d }));
    hedefRenk = !calisiyorMu ? RENK.kotu : (sicaklik >= 75 || gucSorun || belY >= 90) ? RENK.uyari : RENK.iyi;
    if (HOLO) {
      K.eksik = 0;
      K.servisAcik = calisiyorMu;
      K.yuk = d.yuk.toFixed(2);
    } else {
      if (K.mod === 'bos') metin('cekirdek', !calisiyorMu ? 'çekirdek bağlı değil' : calisanAjan ? 'orkestra çalışıyor' : 'çekirdek hazır');
      metin('cekirdekAlt', calisiyorMu ? `${calisanAjan ? calisanAjan + ' alt ajan çalışıyor' : 'orkestra hazır'} · yük ${d.yuk.toFixed(2)}` : 'servis bekleniyor');
    }
    metin('not', 'canlı');
  } catch (e) {
    if (++hata >= 2) {
      if (!MASA) { $('isik').className = 'isik'; metin('durumYazi', 'veri yok'); }
      hedefRenk = RENK.kotu; hedefEtkinlik = 0.05;
      if (HOLO) K.eksik = hata;
      else { metin('cekirdek', 'bağlantı kesildi'); metin('cekirdekAlt', 'yeniden deneniyor'); }
      metin('not', 'veri yok');
    }
  }
}
cek();
let tik = 0;
setInterval(() => { if (yoklamaSirasi(++tik, document.hidden, MASA)) cek(); }, YOKLAMA_MS);
document.addEventListener('visibilitychange', () => { if (!document.hidden && !MASA) cek(); });   // sekmeye dönünce bekletmeden tazele
