// Maestro TV · Tanı: WebView'ın bu televizyonda ne yapabildiğini ölçer ve sonucu merkeze yollar (uygulama köprüsü →
// bilgi.android.tani): WebView sürümü, WebGL ve Web Audio davranışı, ses çökmesi ilk kurulumda burada görülür.
// Kumanda: sol/sağ düğme seçer, Seç çalıştırır, Menü ya da Geri kapatır.
// Başta uygulama sürümü (versionCode, derleme türü, imza özetinin son 8 hanesi). "Aygıtlar" bölümü: ses girişleri, kameralar,
// USB aygıtları, sistem özellikleri (izinsiz yoklama, uygulamadan) ve kumandayla başlatılan iki deneme:
// "Mikrofonu dene" kumandanın mikrofon tuşunu dener (10 sn içinde basılı tutup konuşun: bekleme, basılı kalma, ilk parça, akış,
// düzey; canlı düzey çubuğu), "Kamerayı dene" tek karenin parlaklığını ölçer. "Dinleme" satırı asıl dinlemenin durumu ve son
// bas-konuş sözlerinin ölçümleridir (yoklama.dinleme). Ses ve görüntü saklanmaz, gönderilmez; merkeze yalnız ölçüm gider
// (bilgi.android.yoklama).
const K = window.MaestroTv || null;
const $ = (id) => document.getElementById(id);
const S = {};                                       // sonuçlar (merkeze giden özet)
const satirlar = new Map();

function kopru(ad, ...a) { try { return K && typeof K[ad] === 'function' ? K[ad](...a) : null; } catch (e) { return null; } }
function json(s) { try { return s ? JSON.parse(s) : null; } catch { return null; } }
function bekle(ms) { return new Promise((r) => setTimeout(r, ms)); }
function zamanAsimi(p, ms, ad) { return Promise.race([p, new Promise((_, r) => setTimeout(() => r(new Error(ad + ': zaman aşımı')), ms))]); }

function satir(anahtar, ad, durum, metin, kap = 'sonuclar', sonra = null) {   // durum: iyi | kotu | uyari | bekle
  let tr = satirlar.get(anahtar);
  if (!tr) {
    tr = document.createElement('tr');
    tr.dataset.k = anahtar;
    for (let i = 0; i < 3; i++) tr.append(document.createElement('td'));
    const once = sonra && satirlar.get(sonra);         // yeni satır verilen satırın hemen altına (ör. ayar satırları)
    if (once && once.parentNode === $(kap)) once.after(tr); else $(kap).append(tr);
    satirlar.set(anahtar, tr);
  }
  tr.className = durum + (tr.dataset.ek ? ' ' + tr.dataset.ek : '');
  tr.children[0].textContent = { iyi: '✓', kotu: '✗', uyari: '!', bekle: '…' }[durum] || '';
  tr.children[1].textContent = ad;
  tr.children[2].textContent = metin;
}

// ---------- 1. cihaz ve uygulama (köprüden; gizli değer yok) ----------
function cihaz() {
  const b = json(kopru('bilgi')) || {}, a = b.android || {}, d = json(kopru('durum')) || {};
  const wv = a.webview || {}, e = a.ekran || {};
  S.cihaz = { model: a.model, yapi: a.yapi, sdk: a.sdk, abi: a.abi, keystore: a.keystore, webview: { paket: wv.paket, surum: wv.surum } };
  satir('cihaz', 'Cihaz', a.model ? 'iyi' : 'uyari', [a.uretici, a.model, a.yapi && '(' + a.yapi + ')'].filter(Boolean).join(' ') || 'köprü yok (tarayıcıda açıldı)');
  satir('android', 'Android', a.sdk ? 'iyi' : 'uyari', a.sdk ? `Android ${a.android} · SDK ${a.sdk} · ABI ${(a.abi || []).join(', ')}` : '–');
  satir('ekranbilgi', 'Ekran', e.genislik ? 'iyi' : 'uyari', e.genislik ? `${e.genislik}×${e.yukseklik} · ${e.yogunluk} dpi · ${e.yenileme ? Math.round(e.yenileme) + ' Hz' : ''}` : '–');
  satir('webview', 'WebView', wv.paket ? 'iyi' : 'uyari', wv.paket ? `${wv.paket} ${wv.surum || ''}` : '–');
  satir('keystore', 'Keystore', a.keystore === 'donanim' ? 'iyi' : a.keystore === 'yazilim' ? 'uyari' : 'bekle', a.keystore || '–');
  const izin = d.izinler ? `masa ${d.izinler.masa ? 'açık' : 'KAPALI'}` : 'izin bilinmiyor';
  satir('merkez', 'Merkez', d.durum === 'bagli' ? 'iyi' : 'kotu',
    d.kayitli ? `${d.durum || '?'} · ${d.ad || ''} (${d.ajan_id || ''}) · ${izin}${d.son_hata ? ' · ' + d.son_hata : ''}` : 'eşleştirilmemiş');
  S.merkez = { durum: d.durum, kayitli: !!d.kayitli, izin_masa: d.izinler ? d.izinler.masa : null, bilet_hata: d.bilet_hata || '' };
  // sürüm: "Maestro TV 1.2.3 · kod 4 · yayın imzası · imza …1a2b3c4d"
  const yayin = a.derleme ? a.derleme === 'yayin' : !d.deneme_imzasi;
  $('surum').textContent = a.uygulama || d.surum ? ['Maestro TV ' + (a.uygulama || String(d.surum).replace(/^tv-/, '')),
    a.surum_kodu ? 'kod ' + a.surum_kodu : '', yayin ? 'yayın imzası' : 'deneme imzası', a.imza ? 'imza …' + String(a.imza).slice(-8) : ''].filter(Boolean).join(' · ') : '';
  $('zaman').textContent = '';
}

// ---------- 2. sayfa / UA ----------
function sayfa() {
  const ua = navigator.userAgent, m = ua.match(/Chrome\/([\d.]+)/);
  S.ua = ua.slice(0, 240); S.chrome = m ? m[1] : null;
  S.ekran = { css: [innerWidth, innerHeight], oran: devicePixelRatio, cekirdek: navigator.hardwareConcurrency || null, bellek: navigator.deviceMemory || null };
  const ana = m ? +m[1].split('.')[0] : 0;
  satir('ua', 'Chromium', ana >= 90 ? 'iyi' : ana ? 'uyari' : 'kotu', (m ? m[1] : 'bilinmiyor') + (/; wv\)/.test(ua) ? ' · Android WebView' : '') +
    ((ua.match(/\(([^)]*)\)/) || [])[1] ? ' · ' + ua.match(/\(([^)]*)\)/)[1] : ''));   // tam UA merkeze gider (S.ua)
  satir('css', 'Sayfa ölçüsü', 'iyi', `${innerWidth}×${innerHeight} CSS px · oran ${devicePixelRatio} · ${S.ekran.cekirdek || '?'} çekirdek`);
}

// ---------- 3. WebGL ----------
function webgl() {
  const o = { var: false };
  try {
    const c = document.createElement('canvas');
    let gl = c.getContext('webgl2'); o.surum = gl ? 2 : 0;
    if (!gl) { gl = c.getContext('webgl') || c.getContext('experimental-webgl'); o.surum = gl ? 1 : 0; }
    if (gl) {
      o.var = true;
      const d = gl.getExtension('WEBGL_debug_renderer_info');
      o.cizici = String(d ? gl.getParameter(d.UNMASKED_RENDERER_WEBGL) : gl.getParameter(gl.RENDERER));
      o.satici = String(d ? gl.getParameter(d.UNMASKED_VENDOR_WEBGL) : gl.getParameter(gl.VENDOR));
      o.dokuEnBuyuk = gl.getParameter(gl.MAX_TEXTURE_SIZE);
      o.yazilim = /swiftshader|llvmpipe|software/i.test(o.cizici);
      const k = gl.getExtension('WEBGL_lose_context'); if (k) k.loseContext();
    }
    const c2 = document.createElement('canvas');
    o.yavasUyari = !c2.getContext('webgl', { failIfMajorPerformanceCaveat: true }) && o.var;
  } catch (e) { o.hata = String(e && e.message || e).slice(0, 160); }
  S.webgl = o;
  satir('webgl', 'WebGL', o.var && !o.yazilim ? 'iyi' : o.var ? 'uyari' : 'kotu',
    o.var ? `WebGL ${o.surum} · ${o.cizici} · ${o.satici} · doku ${o.dokuEnBuyuk}${o.yavasUyari ? ' · tarayıcı "yavaş" diyor' : ''}` : 'YOK: çekirdek 2B çizilir' + (o.hata ? ' (' + o.hata + ')' : ''));
}

// ---------- 4. Web Audio ----------
let ac = null;
function wav(sn = 0.25, hz = 660) {                 // küçük PCM WAV (decodeAudioData yolunu sınar)
  const oran = 22050, n = Math.floor(oran * sn), b = new ArrayBuffer(44 + n * 2), v = new DataView(b);
  const yaz = (o, s) => { for (let i = 0; i < s.length; i++) v.setUint8(o + i, s.charCodeAt(i)); };
  yaz(0, 'RIFF'); v.setUint32(4, 36 + n * 2, true); yaz(8, 'WAVEfmt '); v.setUint32(16, 16, true); v.setUint16(20, 1, true); v.setUint16(22, 1, true);
  v.setUint32(24, oran, true); v.setUint32(28, oran * 2, true); v.setUint16(32, 2, true); v.setUint16(34, 16, true); yaz(36, 'data'); v.setUint32(40, n * 2, true);
  for (let i = 0; i < n; i++) v.setInt16(44 + i * 2, Math.sin(i / oran * hz * 2 * Math.PI) * 8000 * Math.min(1, (n - i) / 800), true);
  return b;
}
async function ses(calSesi) {
  const o = {};
  try {
    const A = window.AudioContext || window.webkitAudioContext;
    if (!A) throw new Error('AudioContext yok');
    if (!ac) { ac = new A(); o.ilkDurum = ac.state; }
    if (ac.state === 'suspended') { try { await zamanAsimi(ac.resume(), 1500, 'resume'); } catch {} }
    o.durum = ac.state; o.ornekleme = ac.sampleRate;
    o.gecikme = Math.round(((ac.baseLatency || 0) + (ac.outputLatency || 0)) * 1000);
    o.mp3 = document.createElement('audio').canPlayType('audio/mpeg') || 'hayır';
    const t0 = performance.now(), tampon = await ac.decodeAudioData(wav());
    o.cozme_ms = Math.round(performance.now() - t0);
    if (calSesi) {
      kopru('sesBasladi');
      const g = ac.createGain(); g.gain.value = 0.25; g.connect(ac.destination);
      const osc = ac.createOscillator(); osc.frequency.value = 440; osc.connect(g);
      const bas = ac.currentTime; osc.start(); osc.stop(bas + 0.6);
      const k = ac.createBufferSource(); k.buffer = tampon; k.connect(g); k.start(bas + 0.7);
      await bekle(1100);
      o.ilerledi = ac.currentTime - bas > 0.5;
      kopru('sesBitti');
    }
  } catch (e) { o.hata = String(e && e.message || e).slice(0, 160); }
  S.ses = Object.assign(S.ses || {}, o);
  const iyi = !o.hata && o.durum === 'running';
  satir('ses', 'Web Audio', iyi ? 'iyi' : o.hata ? 'kotu' : 'uyari',
    o.hata ? o.hata : `ilk ${S.ses.ilkDurum || '?'} → ${o.durum} · ${o.ornekleme} Hz · gecikme ${o.gecikme} ms · mp3 ${o.mp3} · WAV çözme ${o.cozme_ms} ms` +
      (calSesi ? (o.ilerledi ? ' · deneme sesi çaldı (duydunuz mu?)' : ' · SES İLERLEMEDİ') : (o.durum !== 'running' ? ' · jestsiz açılmadı: Seç tuşuyla "Ses denemesi"' : '')));
}

// ---------- 5-6. WebSocket: yerel yankı ve panel ----------
function wsAdres(goreli) { const u = new URL(goreli, location.href); u.protocol = u.protocol === 'https:' ? 'wss:' : 'ws:'; return u.href; }
function wsDene(adres, gonder) {
  return new Promise((coz) => {
    const t0 = performance.now(); let w;
    const bitir = (o) => { try { w.close(); } catch {} coz(o); };
    const zaman = setTimeout(() => bitir({ ok: false, hata: 'zaman aşımı' }), 8000);
    try { w = new WebSocket(adres); } catch (e) { clearTimeout(zaman); return coz({ ok: false, hata: String(e.message || e) }); }
    w.binaryType = 'arraybuffer';
    w.onopen = () => { if (gonder) w.send(gonder); };
    w.onmessage = (m) => { clearTimeout(zaman); bitir({ ok: true, ms: Math.round(performance.now() - t0), ilk: typeof m.data === 'string' ? m.data.slice(0, 60) : 'ikili' }); };
    w.onclose = (e) => { clearTimeout(zaman); coz({ ok: false, hata: 'kapandı ' + e.code }); };
  });
}
async function websocket() {
  const y = await wsDene(wsAdres('yanki'), 'maestro-yanki');
  S.ws_yerel = y;
  satir('wsyerel', 'WebSocket (yerel)', y.ok ? 'iyi' : 'kotu', y.ok ? `yankı ${y.ms} ms` : y.hata);
  const p = await wsDene(wsAdres('../ws?tv=1'), null);
  const d = json(kopru('durum')) || {};
  S.ws_panel = Object.assign(p, { bilet_hata: d.bilet_hata || '' });
  satir('wspanel', 'WebSocket (panel)', p.ok ? 'iyi' : 'kotu', p.ok ? `masa tüneli açık · ilk ileti ${p.ms} ms` :
    `${p.hata}${d.bilet_hata ? ' · bilet: ' + d.bilet_hata : ''} (eşleştirme ve masa izni gerekir)`);
}

// ---------- 7. HTTP tüneli ----------
async function http() {
  const t0 = performance.now();
  try {
    const r = await zamanAsimi(fetch('../api/durum', { cache: 'no-store' }), 10000, 'api/durum');
    S.http = { durum: r.status, ms: Math.round(performance.now() - t0) };
    satir('http', 'HTTP (masa tüneli)', r.ok ? 'iyi' : 'kotu', `api/durum ${r.status} · ${S.http.ms} ms`);
  } catch (e) { S.http = { hata: String(e.message || e) }; satir('http', 'HTTP (masa tüneli)', 'kotu', S.http.hata); }
}

// ---------- 8. kare hızı: 2B tuval ve three.js ----------
function kareOlc(ms, ciz) {
  return new Promise((coz) => {
    let n = 0, en = 0, son = 0; const bas = performance.now();
    (function adim(s) { ciz(s); n++; if (son) en = Math.max(en, s - son); son = s; if (s - bas < ms) requestAnimationFrame(adim); else coz({ fps: Math.round(n * 10000 / (s - bas)) / 10, en_uzun_ms: Math.round(en) }); })(bas);
  });
}
async function tuval() {
  const c = $('sahne'), g = c.getContext('2d');
  const o = await kareOlc(3000, (s) => {
    g.fillStyle = '#0A0F1F'; g.fillRect(0, 0, c.width, c.height);
    for (let i = 0; i < 160; i++) { g.strokeStyle = `hsla(${190 + i % 70},100%,60%,.6)`; g.beginPath(); g.arc(320, 180, 20 + i, s / 400 + i, s / 400 + i + 1.2); g.stroke(); }
  });
  S.tuval = o;
  satir('tuval', 'Kare hızı (2B)', o.fps >= 40 ? 'iyi' : o.fps >= 24 ? 'uyari' : 'kotu', `${o.fps} kare/sn · en uzun kare ${o.en_uzun_ms} ms`);
}
async function three() {
  if (!S.webgl || !S.webgl.var) { S.three = { atlandi: 'webgl yok' }; satir('three', 'three.js çekirdeği', 'uyari', 'atlandı (WebGL yok)'); return; }
  let o = {};
  try {
    const THREE = await zamanAsimi(import('../three.module.min.js'), 15000, 'three.js');
    const eski = $('sahne'), c = document.createElement('canvas'); c.id = 'sahne'; c.width = 640; c.height = 360; eski.replaceWith(c);
    const r = new THREE.WebGLRenderer({ canvas: c, antialias: false, alpha: true, powerPreference: 'low-power' });
    r.setPixelRatio(Math.min(devicePixelRatio, 1.5)); r.setSize(640, 360, false);
    const sahne = new THREE.Scene(), kamera = new THREE.PerspectiveCamera(42, 16 / 9, 0.1, 100); kamera.position.z = 8;
    const n = 1200, p = new Float32Array(n * 3);
    for (let i = 0; i < n; i++) { const a = Math.random() * 6.283, u = Math.random() * 2 - 1, s = Math.sqrt(1 - u * u), rr = 1.3 + Math.random() * 1.6; p.set([rr * s * Math.cos(a), rr * u, rr * s * Math.sin(a)], i * 3); }
    const geo = new THREE.BufferGeometry(); geo.setAttribute('position', new THREE.BufferAttribute(p, 3));
    const noktalar = new THREE.Points(geo, new THREE.PointsMaterial({ color: 0x00d4ff, size: 0.05, transparent: true, opacity: 0.85, blending: THREE.AdditiveBlending, depthWrite: false }));
    sahne.add(noktalar);
    for (let i = 0; i < 3; i++) { const h = new THREE.Mesh(new THREE.TorusGeometry(1.2 + i * 0.5, 0.012, 6, 128), new THREE.MeshBasicMaterial({ color: i === 2 ? 0x7c3aed : 0x00d4ff })); h.rotation.x = 1.2 + i * 0.3; sahne.add(h); }
    o = await kareOlc(4000, (s) => { noktalar.rotation.y = s / 1500; sahne.children.forEach((x, i) => { if (i) x.rotation.z = s / (900 + i * 300); }); r.render(sahne, kamera); });
    o.webgl2 = r.capabilities.isWebGL2;
    r.dispose();
  } catch (e) { o = { hata: String(e && e.message || e).slice(0, 160) }; }
  S.three = o;
  satir('three', 'three.js çekirdeği', o.hata ? 'kotu' : o.fps >= 40 ? 'iyi' : o.fps >= 24 ? 'uyari' : 'kotu',
    o.hata ? o.hata + ' (three.js masa tünelinden gelir)' : `${o.fps} kare/sn · en uzun kare ${o.en_uzun_ms} ms · WebGL${o.webgl2 ? '2' : '1'}`);
}

// ---------- 9. aygıtlar: yalnız yoklama, hiçbir özellik açılmaz ----------
const DB = (v) => (v == null ? '–' : String(v).replace('.', ',') + ' dBFS');
const SAY = (v) => String(v).replace('.', ',');
function ozellikMetni(o) {
  const ad = { mikrofon: 'mikrofon', kamera: 'kamera', kamera_harici: 'harici kamera', usb_host: 'USB host' };
  return Object.keys(ad).map((k) => ad[k] + (o && o[k] ? ' var' : ' YOK')).join(' · ');
}
function sesGirisMetni(g) {
  if (g.hata) return 'okunamadı: ' + g.hata;
  const h = Array.isArray(g.hizlar) ? g.hizlar : [], k = Array.isArray(g.kanallar) ? g.kanallar : [];
  return (g.ad || g.tur) + ' (' + [g.tur + (g.usb ? ', USB' : ''), h.length ? (h.length > 1 ? Math.min(...h) + '–' + Math.max(...h) : h[0]) + ' Hz' : '',
    k.length ? k.join('/') + ' kanal' : ''].filter(Boolean).join(', ') + ')';
}
function kameraMetni(k) { return [k.kimlik, k.yon, k.en_buyuk, k.duzey ? 'düzey ' + k.duzey : '', k.fps_en_cok ? k.fps_en_cok + ' kare/sn' : '', k.hata].filter(Boolean).join(' '); }
function usbMetni(u) {
  if (u.hata) return 'okunamadı: ' + u.hata;
  return [[u.uretici, u.urun].filter(Boolean).join(' '), u.vid + ':' + u.pid, (u.siniflar || []).length ? '[' + u.siniflar.join(', ') + ']' : ''].filter(Boolean).join(' ');
}
function aygitAdi(a) { return !a ? '' : typeof a === 'string' ? a : (a.ad || a.tur || '') + (a.usb ? ' (USB)' : ''); }
function denemeSatiri(d, tur) {                    // {durum, metin}
  if (!d) return { durum: 'bekle', metin: 'yapılmadı (düğmeyle başlatılır)' };
  if (d.calisiyor) return { durum: 'bekle', metin: 'çalışıyor…' };
  const geri = d.izin_sonra === 'geri_alindi' ? ' · izin kayıttan sonra GERİ ALINDI' : '';
  if (d.sonuc === 'tamam' && tur === 'kamera') return { durum: 'iyi', metin: [d.cozunurluk, 'parlaklık %' + SAY(d.parlaklik_yuzde), d.en_buyuk ? 'en çok ' + d.en_buyuk : '', d.yon].filter(Boolean).join(' · ') };
  if (d.sonuc === 'tamam' && d.sure_ms != null) return { durum: 'iyi', metin: ['tuşa ' + d.bekleme_ms + ' ms sonra basıldı', 'basılı ' + d.sure_ms + ' ms',
    d.akis_yuzde != null ? 'akış %' + d.akis_yuzde : '', 'tepe ' + DB(d.tepe_dbfs), d.ilk_parca != null ? 'ilk parça ' + d.ilk_parca : '',
    d.bitis === 'sifir' ? 'bırakınca sıfır' : d.bitis === 'veri_kesildi' ? 'bırakınca veri kesildi' : (d.bitis || ''), d.aygit || ''].filter(Boolean).join(' · ') + geri };
  if (d.sonuc === 'tamam') return { durum: 'iyi', metin: ['tepe ' + DB(d.tepe_dbfs), 'ortalama ' + DB(d.ortalama_dbfs), aygitAdi(d.aygit), d.hiz ? d.hiz + ' Hz' : ''].filter(Boolean).join(' · ') + geri };
  if (d.sonuc === 'tus_basilmadi') return { durum: 'uyari', metin: 'mikrofon tuşundan ses gelmedi (10 sn): tuşa basılı tutup konuşun' + geri };
  if (d.sonuc === 'kisa') return { durum: 'uyari', metin: 'çok kısa basış (' + d.sure_ms + ' ms): basılı tutup bir cümle söyleyin' + geri };
  if (d.sonuc === 'sessiz') return { durum: 'uyari', metin: (d.ad || d.ayar ? (d.ad || d.ayar) + ': ' : '') + 'kayıt sessiz (tepe ' + DB(d.tepe_dbfs) + '): bu ayar ses vermiyor' + geri };
  return { durum: 'kotu', metin: (d.hata || d.sonuc || 'olmadı') + geri + (d.adb ? ' · elle: ' + d.adb : '') };
}
function aygitlar() {                               // uygulamanın yoklaması (izin gerektirmeyen okuma) + son denemeler
  const y = json(kopru('yoklama'));
  if (!y || !Object.keys(y).length) { satir('a_oz', 'Özellikler', 'uyari', 'köprü yok (tarayıcıda açıldı)', 'aygitlar'); return; }
  const oz = y.ozellikler || {}, ses = y.ses_girisleri || [], kam = y.kameralar || [], usb = y.usb || [], iz = y.izinler || {};
  satir('a_oz', 'Özellikler', oz.mikrofon || oz.kamera ? 'iyi' : 'uyari', ozellikMetni(oz), 'aygitlar');
  satir('a_iz', 'İzinler', iz.mikrofon === 'verildi' || iz.kamera === 'verildi' ? 'iyi' : 'bekle', 'mikrofon ' + (iz.mikrofon || '?') + ' · kamera ' + (iz.kamera || '?'), 'aygitlar');
  satir('a_ses', 'Ses girişleri', ses.some((g) => g.usb) ? 'iyi' : ses.length ? 'uyari' : 'kotu', ses.length ? ses.map(sesGirisMetni).join(' · ') : 'yok', 'aygitlar');
  satir('a_kam', 'Kameralar', kam.length ? 'iyi' : 'kotu', kam.length ? kam.map(kameraMetni).join(' · ') : 'yok (Camera2 listesi boş)' + (y.kamera_hata ? ' · ' + y.kamera_hata : ''), 'aygitlar');
  satir('a_usb', 'USB', usb.length ? 'iyi' : 'uyari', usb.length ? usb.map(usbMetni).join(' · ') : 'takılı aygıt yok', 'aygitlar');
  const si = y.ses_isleme || {};
  satir('a_sis', 'Ses işleme', si.aec ? 'iyi' : 'uyari', 'yankı giderici (AEC) ' + (si.aec ? 'var' : 'YOK') + ' · gürültü bastırma ' + (si.ns ? 'var' : 'yok') +
    ' · kazanç ' + (si.agc ? 'var' : 'yok'), 'aygitlar');
  dinlemeCanli(y.dinleme);
  denemeGoster('mikrofon_denemesi', y.mikrofon_denemesi);
  denemeGoster('kamera_denemesi', y.kamera_denemesi);
}
function denemeGoster(ad, d) {
  const kam = ad === 'kamera_denemesi', s = denemeSatiri(d, kam ? 'kamera' : 'mikrofon');
  satir(kam ? 'a_dkam' : 'a_dmik', kam ? 'Kamera denemesi' : 'Mikrofon denemesi', s.durum, s.metin, 'aygitlar');
}
// ---------- dinleme (bas-konuş) ----------
function dinlemeCanli(d) {
  if (!d) { satir('a_dcanli', 'Dinleme', 'bekle', 'bilgi yok', 'aygitlar'); return; }
  const s = d.sayac || {};
  satir('a_dcanli', 'Dinleme', d.mikrofon ? 'iyi' : 'bekle',
    [d.mikrofon ? 'mikrofon hazır (kumandanın tuşu)' : 'mikrofon kapalı' + (d.neden ? ' · ' + d.neden : ''), d.acik === false ? 'etkin uç kapalı' : d.ben ? 'etkin uç bu TV' : 'etkin uç başka yerde',
      d.aygit ? 'aygıt ' + d.aygit : '', 'basış ' + (s.bas || 0) + ' · söz ' + (s.soz || 0) + ' · red ' + (s.red || 0) + ' · araya ' + (s.kes || 0),
      d.son_hata ? 'son hata: ' + d.son_hata : ''].filter(Boolean).join(' · '), 'aygitlar');
  (d.bas_konus || []).slice(-3).forEach((b, i) => satir('a_dbk' + i, '  bas-konuş ' + (b.an || ''), b.sonuc === 'gonderildi' ? 'iyi' : 'uyari',
    [b.sonuc, b.sure_ms != null ? 'basılı ' + b.sure_ms + ' ms' : '', b.ilk_kismi_ms != null ? 'ilk döküm ' + b.ilk_kismi_ms + ' ms' : '',
      b.kesin_ms != null ? 'kesinleşme ' + b.kesin_ms + ' ms' : '', b.etkin_bekleme_ms != null ? 'etkin uç ' + b.etkin_bekleme_ms + ' ms' : '',
      b.tepe_dbfs != null ? 'tepe ' + DB(b.tepe_dbfs) : '', b.araya_girdi ? 'araya girdi' : ''].filter(Boolean).join(' · '), 'aygitlar'));
}
// Canlı düzey çubuğu: -70 dBFS (seçim eşiği) boş, -10 dBFS dolu; eşiğin altı sarı.
let duzeyGizle = 0;
function duzeyGoster(o) {
  clearTimeout(duzeyGizle);
  const t = o && o.tepe_dbfs != null ? +o.tepe_dbfs : null, oran = t == null ? 0 : Math.max(0, Math.min(1, (t + 70) / 60));
  $('duzey').hidden = false;
  $('duzeyAyar').textContent = (o && o.ayar) || 'mikrofon';
  $('duzeyCubuk').style.width = Math.round(oran * 100) + '%';
  $('duzeyCubuk').classList.toggle('az', t == null || t < -70);
  $('duzeyYazi').textContent = DB(t);
  duzeyGizle = setTimeout(() => { $('duzey').hidden = true; }, 4000);
}
window.taniOlay = (o) => {                          // uygulamadan dönen sonuçlar (TaniEtkinligi.sayfaya)
  if (!o || typeof o.t !== 'string') return;
  if (o.t === 'mikrofon_basladi') denemeGoster('mikrofon_denemesi', { calisiyor: true });
  else if (o.t === 'kamera_basladi') denemeGoster('kamera_denemesi', { calisiyor: true });
  else if (o.t === 'mikrofon_denemesi' || o.t === 'kamera_denemesi') { S[o.t] = o.sonuc; denemeGoster(o.t, o.sonuc); $('zaman').textContent = ''; setTimeout(aygitlar, 300); }
  else if (o.t === 'mikrofon_bekliyor') { denemeGoster('mikrofon_denemesi', { calisiyor: true, metin: (o.sonuc || {}).metin }); $('zaman').textContent = 'TUŞA BASIP KONUŞUN'; }
  else if (o.t === 'mikrofon_basildi') denemeGoster('mikrofon_denemesi', { calisiyor: true, metin: 'dinliyorum… bırakınca biter' });
  else if (o.t === 'mikrofon_duzey') duzeyGoster(Object.assign({ ayar: 'kumanda' }, o.sonuc || {}));
};
// ---------- çalıştırma ve gönderme ----------
function gunluk() { const g = json(kopru('gunluk')); $('gunluk').textContent = Array.isArray(g) ? g.slice(-18).join('\n') : ''; }
async function hepsi() {
  satirlar.clear(); $('sonuclar').textContent = ''; $('aygitlar').textContent = '';
  S.zaman = new Date().toISOString();
  cihaz(); sayfa(); webgl();
  aygitlar();
  await ses(false);
  await websocket();
  await http();
  await tuval();
  await three();
  const ozet = JSON.stringify(S);
  kopru('taniSonucu', ozet.length > 16000 ? JSON.stringify({ zaman: S.zaman, kirpildi: true, webgl: S.webgl, ses: S.ses, three: S.three, ws_panel: S.ws_panel }) : ozet);
  $('zaman').textContent = K ? 'sonuç merkeze yollandı' : 'köprü yok';
  gunluk();
}

// ---------- kumanda: düğmeler arasında sol/sağ, Seç çalıştırır ----------
const dugmeler = [...document.querySelectorAll('#dugmeler button')];
let secili = 0;
function sec(i) { secili = (i + dugmeler.length) % dugmeler.length; dugmeler.forEach((d, k) => d.classList.toggle('sec', k === secili)); }
async function calistir(is) {
  if (is === 'yeniden') await hepsi();
  else if (is === 'ses') { await ses(true); kopru('taniSonucu', JSON.stringify(S)); }
  else if (is === 'mikrofon') { if (K) { denemeGoster('mikrofon_denemesi', { calisiyor: true }); kopru('mikrofonDene'); } }
  else if (is === 'kamera') { if (K) { denemeGoster('kamera_denemesi', { calisiyor: true }); kopru('kameraDene'); } }
  else if (is === 'eslestir') kopru('eslestir');
  else if (is === 'kapat') kopru('kapat');
}
addEventListener('keydown', (e) => {
  if (e.key === 'ArrowRight' || e.key === 'ArrowDown') { sec(secili + 1); e.preventDefault(); }
  else if (e.key === 'ArrowLeft' || e.key === 'ArrowUp') { sec(secili - 1); e.preventDefault(); }
  else if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); calistir(dugmeler[secili].dataset.is); }
});
dugmeler.forEach((d, i) => d.addEventListener('click', () => { sec(i); calistir(d.dataset.is); }));
sec(0);
setInterval(gunluk, 3000);
hepsi();
