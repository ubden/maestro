// gor-model3d.js — Kütüphane "model3d" görünümü (tembel modül): glb / gltf / stl / obj.
// three.js 0.187.0 (MIT; yerel: kt/v/three-0.187.0, yalnız bu görünüm açılınca ve yalnız gereken yükleyiciyle indirilir).
// Yörünge denetimi, kendiliğinden kadraj, ızgara, ışık ön ayarları, tel kafes, üçgen / köşe sayısı. Sahne yalnız değişince
// çizilir (sürekli döngü yok). Zayıf cihazda (Raspberry Pi, az bellek, WebGL yok, büyük dosya) önce küçük resim ve "yine de aç" gösterilir.
// GÜVENLİK: model baytları fetch ile ArrayBuffer olarak okunur ve yükleyicinin parse() işlevine verilir; modelin gösterdiği DIŞ
// adresler (doku, .bin) YÜKLENMEZ (yalnız data: / blob:). Boyut sınırı: 80 MB.
export const AZAMI_BAYT = 80 * 1024 * 1024;
const T = './v/three-0.187.0/', J = T + 'examples/jsm/';
export function dusukGuc(nav, boyut) {                   // 3B görünüm bu cihazda / dosyada ağır mı → neden ('' = değil)
  const ua = String((nav && nav.userAgent) || ''), cekirdek = Number(nav && nav.hardwareConcurrency) || 0, bellek = Number(nav && nav.deviceMemory) || 0;
  if (/Linux (aarch64|armv\d+l)/i.test(ua) && !/Android/i.test(ua)) return 'Bu cihaz (Raspberry Pi sınıfı) 3B çizimde zorlanabilir.';
  if (bellek && bellek <= 2) return 'Cihazın belleği az; 3B görünüm ağır gelebilir.';
  if (cekirdek && cekirdek <= 2) return 'Cihazın işlemcisi zayıf; 3B görünüm ağır gelebilir.';
  if (boyut > 25 * 1024 * 1024) return 'Model büyük (' + Math.round(boyut / 1048576) + ' MB); açılması zaman alabilir.';
  return '';
}
export function kadraj(enBuyukBoyut, fovDerece) {        // modeli kadraja sığdıran kamera uzaklığı
  const b = enBuyukBoyut > 0 ? enBuyukBoyut : 1;
  return b / (2 * Math.tan((fovDerece * Math.PI / 180) / 2)) * 2;
}
export const ISIKLAR = { studyo: { ad: 'Stüdyo', ortam: 0.55, ana: 2.2, dolgu: 0.7 }, gun: { ad: 'Gün ışığı', ortam: 0.9, ana: 3.2, dolgu: 0.2 }, duz: { ad: 'Düz', ortam: 2.6, ana: 0, dolgu: 0 } };
const guvenliAdres = (u) => (/^(data:|blob:)/i.test(String(u)) ? u : 'data:application/octet-stream;base64,');   // dış kaynak yüklenmez

export function olcuSatiri(c, bicim, boyut) {             // "3,5 × 3,81 × 0,382 mm" | "… (birimsiz)" | ''
  const kutu = { x: boyut.x, y: boyut.y, z: boyut.z, birim: bicim === 'glb' || bicim === 'gltf' ? 'm' : '' };
  if (typeof c.olcuYazi === 'function') return c.olcuYazi(c.ic ? null : c.kart && c.kart.olcum, kutu);
  return [boyut.x, boyut.y, boyut.z].map((x) => Number(x.toPrecision(3))).join(' × ') + ' (birimsiz)';
}
async function baytOku(url) {
  const r = await fetch(url, { credentials: 'same-origin', cache: 'no-store' });
  if (!r.ok) throw new Error(r.status === 403 ? 'Bağlantının süresi doldu; belgeyi yeniden açın.' : 'Model okunamadı (HTTP ' + r.status + ').');
  if (Number(r.headers.get('Content-Length')) > AZAMI_BAYT) throw new Error('Model 80 MB sınırını aşıyor; indirip masaüstü bir programla açın.');
  const b = await r.arrayBuffer();
  if (b.byteLength > AZAMI_BAYT) throw new Error('Model 80 MB sınırını aşıyor; indirip masaüstü bir programla açın.');
  return b;
}

export async function ac(c) {
  const { h, kok } = c;
  let kapali = false, ic = null;
  const baslat = async () => { const k = await yukle(c); if (kapali) { if (k) k(); } else ic = k; };
  const neden = dusukGuc(navigator, c.kaynak.boyut);
  if (neden) {                                           // zayıf cihaz / büyük dosya: önce küçük resim, istenirse açılır
    const g = c.onizleme ? h('img', { class: 'kt-ileti-oniz', alt: 'Modelin küçük resmi', src: c.onizleme }) : c.simge('kup', 'kt-bos-simge');
    if (g.tagName === 'IMG') g.addEventListener('error', () => g.remove());
    kok.replaceChildren(h('div', { class: 'kt-ileti' }, g, h('p', { class: 'kt-ileti-baslik' }, '3B görünüm kapalı başladı'), h('p', null, neden + ' İsterseniz yine de açabilir ya da dosyayı indirebilirsiniz.'),
      h('div', { class: 'kt-dugmeler' }, h('button', { type: 'button', class: 'kt-btn kt-birincil', on: { click: baslat } }, 'Yine de aç'), h('button', { type: 'button', class: 'kt-btn', on: { click: () => c.indir() } }, 'İndir'))));
  } else await baslat();
  return () => { kapali = true; if (ic) ic(); };
}
async function yukle(c) {
  const { h, kok } = c;
  let bitti = false;
  kok.replaceChildren(h('div', { class: 'kt-ileti' }, h('p', { class: 'kt-yukleniyor' }, '3B görüntüleyici yükleniyor…')));
  const bicim = String(c.kaynak.bicim || '').toLowerCase();
  let THREE, OrbitControls, veri;
  try {
    [THREE, { OrbitControls }, veri] = await Promise.all([import(T + 'build/three.module.min.js'), import(J + 'controls/OrbitControls.js'), c.kaynak.url().then(baytOku)]);
  } catch (e) { if (c.gecerli()) c.ileti('3B model açılamadı', String((e && e.message) || e).slice(0, 300)); return null; }
  if (!c.gecerli()) return null;

  let nesne = null;
  try {
    if (bicim === 'stl') {
      const { STLLoader } = await import(J + 'loaders/STLLoader.js'), geo = new STLLoader().parse(veri);
      if (!geo.getAttribute('normal')) geo.computeVertexNormals();
      nesne = new THREE.Mesh(geo, new THREE.MeshStandardMaterial({ color: 0xb8c0d8, metalness: 0.1, roughness: 0.62, vertexColors: !!geo.getAttribute('color') }));
    } else if (bicim === 'obj') {
      const { OBJLoader } = await import(J + 'loaders/OBJLoader.js');
      nesne = new OBJLoader().parse(new TextDecoder('utf-8').decode(veri));
      nesne.traverse((o) => { if (o.isMesh) o.material = new THREE.MeshStandardMaterial({ color: 0xb8c0d8, metalness: 0.1, roughness: 0.62 }); });
    } else {
      const { GLTFLoader } = await import(J + 'loaders/GLTFLoader.js'), yonetici = new THREE.LoadingManager();
      yonetici.setURLModifier(guvenliAdres);
      const gltf = await new Promise((tamam, hata) => new GLTFLoader(yonetici).parse(veri, '', tamam, hata));
      nesne = gltf.scene || (gltf.scenes && gltf.scenes[0]);
    }
  } catch (e) {
    if (c.gecerli()) c.ileti('Model çözülemedi', /draco|meshopt|ktx2|basis/i.test(String(e && e.message)) ? 'Model sıkıştırılmış (Draco / Meshopt / KTX2); bu görüntüleyici sıkıştırılmış modelleri açmıyor. Dosyayı indirin.' : 'Dosya bozuk ya da desteklenmeyen bir alt biçimde. İndirip masaüstü bir programla açabilirsiniz.');
    return null;
  }
  veri = null;
  if (!nesne || !c.gecerli()) { if (c.gecerli()) c.ileti('Modelde gösterilecek sahne yok', ''); return null; }

  let cizici = null;
  try { cizici = new THREE.WebGLRenderer({ antialias: true, alpha: false, powerPreference: 'low-power' }); } catch { cizici = null; }
  if (!cizici) { c.ileti('Bu tarayıcıda WebGL kapalı', '3B görünüm için WebGL gerekir. Dosyayı indirebilirsiniz.'); return null; }
  cizici.setPixelRatio(Math.min(2, devicePixelRatio || 1)); cizici.setClearColor(0x101326, 1);
  const sahne = new THREE.Scene(), kamera = new THREE.PerspectiveCamera(45, 1, 0.01, 1000);
  const kutu = new THREE.Box3().setFromObject(nesne), boyut = kutu.getSize(new THREE.Vector3()), merkez = kutu.getCenter(new THREE.Vector3());
  const enb = Math.max(boyut.x, boyut.y, boyut.z) || 1;
  nesne.position.sub(merkez); nesne.position.y += boyut.y / 2;                  // model zemine oturur, yatayda ortalanır
  sahne.add(nesne);
  const izgara = new THREE.GridHelper(enb * 4, 20, 0x5b6488, 0x2a3050); sahne.add(izgara);
  const ortam = new THREE.HemisphereLight(0xffffff, 0x3a4060, 1), ana = new THREE.DirectionalLight(0xffffff, 1), dolgu = new THREE.DirectionalLight(0xbfd0ff, 1);
  ana.position.set(1.2, 2, 1.6).multiplyScalar(enb); dolgu.position.set(-1.5, 0.8, -1).multiplyScalar(enb); sahne.add(ortam, ana, dolgu);
  const denetim = new OrbitControls(kamera, cizici.domElement); denetim.enableDamping = true; denetim.dampingFactor = 0.12;
  let ucgen = 0, kose = 0;
  nesne.traverse((o) => { if (o.isMesh && o.geometry) { const g = o.geometry, p = g.getAttribute('position'); if (p) { kose += p.count; ucgen += Math.floor((g.index ? g.index.count : p.count) / 3); } } });

  const tuvalKutu = h('div', { class: 'kt-model-alan', 'data-oklar': '1' }); tuvalKutu.append(cizici.domElement);
  // Ölçü BİRİMİYLE yazılır (v5): servis ölçümü varsa o (STEP / IGES: mm); yoksa sahne kutusu (glTF metredir → mm; STL / OBJ birimsiz).
  const olcu = olcuSatiri(c, bicim, boyut);
  const bilgi = h('span', { class: 'kt-arac-bilgi', title: olcu ? 'Ölçü: ' + olcu : null }, [`${ucgen.toLocaleString('tr-TR')} üçgen`, `${kose.toLocaleString('tr-TR')} köşe`, olcu].filter(Boolean).join(' · '));
  kok.dataset.olcu = olcu;
  const isikSec = h('select', { class: 'kt-secim', 'aria-label': 'Işık' }, Object.entries(ISIKLAR).map(([k, v]) => h('option', { value: k }, v.ad)));
  let tel = false, izgaraAcik = true, istendi = false;
  const ciz = () => { if (istendi || bitti) return; istendi = true; requestAnimationFrame(() => { istendi = false; if (bitti) return; denetim.update(); cizici.render(sahne, kamera); }); };
  const dugme = (ad, baslik, is, basili) => { const b = h('button', { type: 'button', class: 'kt-hap', title: baslik, 'aria-pressed': basili == null ? null : String(basili) }, ad); b.addEventListener('click', () => is(b)); return b; };
  function isik(ad) { const p = ISIKLAR[ad] || ISIKLAR.studyo; ortam.intensity = p.ortam; ana.intensity = p.ana; dolgu.intensity = p.dolgu; ciz(); }
  function bak() { const u = kadraj(enb, kamera.fov); kamera.position.set(u * 0.75, boyut.y / 2 + u * 0.45, u * 0.85); kamera.near = enb / 200; kamera.far = enb * 60; kamera.updateProjectionMatrix();
    denetim.target.set(0, boyut.y / 2, 0); denetim.minDistance = enb / 20; denetim.maxDistance = enb * 20; denetim.update(); ciz(); }
  kok.replaceChildren(tuvalKutu, h('div', { class: 'kt-arac' },
    dugme('Kadraja al', 'Görünümü sıfırla', bak),
    dugme('Tel kafes', 'Tel kafes görünümü', (b) => { tel = !tel; b.setAttribute('aria-pressed', String(tel)); nesne.traverse((o) => { if (o.isMesh) for (const m of [].concat(o.material)) if (m) m.wireframe = tel; }); ciz(); }, false),
    dugme('Izgara', 'Zemin ızgarası', (b) => { izgaraAcik = !izgaraAcik; izgara.visible = izgaraAcik; b.setAttribute('aria-pressed', String(izgaraAcik)); ciz(); }, true), isikSec, bilgi));
  isikSec.addEventListener('change', () => isik(isikSec.value));
  denetim.addEventListener('change', ciz);
  const boyutla = () => { const en = tuvalKutu.clientWidth, boy = tuvalKutu.clientHeight; if (!en || !boy) return; cizici.setSize(en, boy, false); kamera.aspect = en / boy; kamera.updateProjectionMatrix(); ciz(); };
  const gozlem = typeof ResizeObserver === 'function' ? new ResizeObserver(boyutla) : null; if (gozlem) gozlem.observe(tuvalKutu);
  cizici.domElement.addEventListener('webglcontextlost', (e) => { e.preventDefault(); if (!bitti) c.not('3B çizim bağlamı kayboldu; görünümü yeniden açın.', true); });
  boyutla(); isik('studyo'); bak();
  kok.dataset.hazir = '1';
  return () => {
    bitti = true; if (gozlem) gozlem.disconnect(); denetim.dispose();
    sahne.traverse((o) => { if (o.geometry) o.geometry.dispose(); for (const m of [].concat(o.material || [])) { if (!m) continue; for (const v of Object.values(m)) if (v && v.isTexture) v.dispose(); m.dispose(); } });
    cizici.dispose(); try { cizici.forceContextLoss(); } catch { /* */ }
  };
}
