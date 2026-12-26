package masadenet

// BolgeSecicisi, masa sayfasinda tiklanabilir sayilan ogelerin CSS
// secicisidir (BolgeBetigi). Panelin konsol sayfasi (sunucu/pi/panel/static,
// Asama 7.4) masa kipinde onay kartlarini #masaKart icinde .onay.masa-onay
// (posta bilgisi .masa-posta) olarak, dugmeleri kartin .od kutusunda
// <button> olarak cizer. Panel ileride acik bir isaret koyabilir:
// data-masa-tiklanir ozniteligi olan her oge de tiklanabilir sayilir
// (sayfa degisince bu seciciye bagli kalmamak icin onerilen yol).
const BolgeSecicisi = `#masa .onay, #masa button, [data-masa-tiklanir]`

// BolgeBetigi, masa penceresine belge olusturulurken eklenen betiktir
// (masa.Ayar.BelgeBetikleri): masa kipindeki (<html data-masa="1">)
// sayfada BolgeSecicisi'ne uyan gorunur ogelerin dikdortgenlerini (CSS
// pikseli, gorunume kirpilmis) pencere sahibine {t:"masa_bolge",
// veri:{dpr, bolgeler:[{x,y,w,h}]}} olarak yollar; yalniz degisince ve kare
// basina en cok bir kez. DOM degisimi (kart geldi, dugme kalkti), pencere
// boyutu ve 500 ms'lik yoklama (CSS gecisleri) tetikler. Pencere tiklama
// gecirgendir; imlec bu bolgelerin ustundeyken tiklanabilir olur
// (masa.Pencere.TiklanabilirBolgeler). Sayfanin dosyalari degismez.
const BolgeBetigi = `(() => {
  if (window.top !== window) return;
  const SECICI = ` + "`" + BolgeSecicisi + "`" + `, EN_COK = 24;
  let son = '', bekliyor = false;
  const hesapla = () => {
    bekliyor = false;
    if (document.documentElement.dataset.masa !== '1') return;
    const l = [];
    for (const e of document.querySelectorAll(SECICI)) {
      if (l.length >= EN_COK) break;
      const r = e.getBoundingClientRect();
      if (r.width < 1 || r.height < 1) continue;
      const s = getComputedStyle(e);
      if (s.visibility === 'hidden' || s.display === 'none' || s.pointerEvents === 'none') continue;
      const x = Math.max(0, r.left), y = Math.max(0, r.top), x2 = Math.min(innerWidth, r.right), y2 = Math.min(innerHeight, r.bottom);
      if (x2 <= x || y2 <= y) continue;
      l.push({ x: Math.floor(x), y: Math.floor(y), w: Math.ceil(x2 - Math.floor(x)), h: Math.ceil(y2 - Math.floor(y)) });
    }
    const m = JSON.stringify(l) + '|' + devicePixelRatio;
    if (m === son) return;
    son = m;
    try { window.chrome.webview.postMessage({ t: 'masa_bolge', veri: { dpr: devicePixelRatio, bolgeler: l } }); } catch (e) {}
  };
  const planla = () => { if (!bekliyor) { bekliyor = true; requestAnimationFrame(hesapla); } };
  const kur = () => {
    new MutationObserver(planla).observe(document.documentElement, { subtree: true, childList: true, attributes: true, attributeFilter: ['hidden', 'class', 'style', 'disabled'] });
    addEventListener('resize', planla);
    setInterval(planla, 500);
    planla();
  };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', kur, { once: true }); else kur();
})();`

// SesBetigi (Asama 8.3 karari), masa penceresine belge olusturulurken
// eklenen betiktir: sayfanin hoparlorden ses calip calmadigini (Web Audio
// kaynak dugumleri: Maestro'nun sesi, karsilama, isaret sesleri; sessiz
// olmayan <audio>/<video>) pencere sahibine {t:"masa_ses", veri:{caliyor}}
// olarak yalniz degisince yollar. Pencere acikken cift alkisla kapatma, ses
// calarken ve sustuktan hemen sonra sayilmaz (AlkisKurali): Maestro'nun
// kendi sesi alkis sanilmasin. Sayfanin dosyalarina ve davranisina
// dokunmaz (AudioScheduledSourceNode.start yalniz gozlenir); 'ended' gelmezse
// (baglam kapandi) dugum tampon suresi + 2 sn sonra bitmis sayilir.
const SesBetigi = `(() => {
  if (window.top !== window || window.__maestroSes) return;
  window.__maestroSes = 1;
  const wv = window.chrome && window.chrome.webview;
  if (!wv) return;
  const acik = new Set();
  let son = false;
  const bildir = () => {
    const c = acik.size > 0;
    if (c === son) return;
    son = c;
    try { wv.postMessage({ t: 'masa_ses', veri: { caliyor: c } }); } catch (e) {}
  };
  const bitti = (n) => { if (acik.delete(n)) bildir(); };
  const S = window.AudioScheduledSourceNode;
  if (S && S.prototype && typeof S.prototype.start === 'function') {
    const bas = S.prototype.start;
    S.prototype.start = function (...a) {
      const r = bas.apply(this, a);
      try {
        const n = this;
        acik.add(n); bildir();
        n.addEventListener('ended', () => bitti(n), { once: true });
        const b = n.buffer, sure = b && isFinite(b.duration) && !n.loop ? b.duration : 30;
        const ctx = n.context, gecikme = ctx && typeof a[0] === 'number' ? Math.max(0, a[0] - ctx.currentTime) : 0;
        setTimeout(() => bitti(n), (gecikme + sure + 2) * 1000);
      } catch (e) {}
      return r;
    };
  }
  const medya = (e) => {
    const m = e.target;
    if (!m || !(m instanceof HTMLMediaElement)) return;
    if (e.type === 'playing' && !m.muted && m.volume > 0) { acik.add(m); bildir(); } else bitti(m);
  };
  for (const t of ['playing', 'pause', 'ended', 'emptied', 'volumechange']) document.addEventListener(t, medya, true);
})();`

// IcerikPolitikasi, yerel vekilin masa sayfasinin her yanitina ekledigi
// Content-Security-Policy'dir (masavekil.Ayar.IcerikPolitikasi): alt
// kaynaklar (betik, resim, fetch, WebSocket, iframe, isci) yalniz vekilin
// kendi kokenine ve konusma tanimanin ElevenLabs adresine gidebilir. Gerekce:
// vekilin oturum cerezi 127.0.0.1'in her portuna gider; baska bir yerel
// porta istek cerezi sizdirirdi (pencere ust duzey gezintiyi ayrica keser).
// Konsol sayfasinin ihtiyaclari: satir ici betik ve stil (index.html),
// WebAssembly (onnxruntime, VAD), blob isciler, data:/blob: resim ve ses.
const IcerikPolitikasi = "default-src 'self'; " +
	"script-src 'self' 'unsafe-inline' 'unsafe-eval' 'wasm-unsafe-eval' blob:; " +
	"style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; media-src 'self' data: blob:; font-src 'self' data:; " +
	"connect-src 'self' blob: data: https://api.elevenlabs.io wss://api.elevenlabs.io; " +
	"worker-src 'self' blob:; frame-src 'none'; object-src 'none'; base-uri 'none'; form-action 'none'"

// TaniBetigi (Asama 7.5 duzeltmesi), masa penceresine belge olusturulurken
// eklenen tani betigidir: sayfanin betiklerinden once calisir (sayfa
// Cloudflare Rocket Loader gibi bir ara katmanca degistirilmis olsa bile) ve
// pencere sahibine {t:"masa_tani", veri:{tur, ileti}} yollar: belge yuklenince
// masa kipinin acilip acilmadigi ve betik turleri, 8 sn sonra sayfanin
// durum yazisi, yakalanmamis hatalar, yuklenemeyen kaynaklar, CSP
// engelleri, console.error/warn, WebSocket acilis/hata/kapanis (kodla) ve
// basarisiz fetch istekleri. Sayfa basina en cok 80 ileti, her biri en cok
// 300 harf; adreslerin sorgusu ve parcasi atilir, vekilin gizli oneki
// "<önek>" olur. Pencere sahibi iletileri masa gunlugune yazar
// (TaniGunlugu). Sayfanin dosyalari ve davranisi degismez (WebSocket ve
// fetch yalniz gozlenir).
const TaniBetigi = `(() => {
  if (window.top !== window || window.__maestroTani) return;
  window.__maestroTani = 1;
  const wv = window.chrome && window.chrome.webview;
  if (!wv) return;
  const onek = location.pathname.split('/')[1] || '';
  let kalan = 80;
  const gizle = (s) => {
    s = String(s == null ? '' : s);
    if (onek.length >= 16) s = s.split(onek).join('<önek>');
    return s.replace(/([?#])[^\s"'<>]*/g, '$1…').slice(0, 300);
  };
  const yolla = (tur, ileti) => {
    if (kalan <= 0) return;
    kalan--;
    try { wv.postMessage({ t: 'masa_tani', veri: { tur, ileti: gizle(ileti) } }); } catch (e) {}
  };
  const masaKipi = () => document.documentElement.dataset.masa === '1' ? 'açık' : 'KAPALI (sayfanın satır içi betiği çalışmadı)';
  document.addEventListener('DOMContentLoaded', () => {
    const turler = [...new Set([...document.scripts].map((s) => s.type || 'klasik'))].join(', ');
    yolla('yuklendi', 'belge yüklendi; masa kipi ' + masaKipi() + '; ' + document.scripts.length + ' betik (tür: ' + turler + ')');
  }, { once: true });
  setTimeout(() => {
    const d = document.getElementById('masaDurum') || document.getElementById('durumYazi');
    yolla('durum', '8 sn sonra: masa kipi ' + masaKipi() + '; durum yazısı: ' + (d ? JSON.stringify((d.textContent || '').trim().slice(0, 80)) : '(yok)'));
  }, 8000);
  addEventListener('error', (e) => {
    const h = e.target;
    if (h && h !== window && (h.src || h.href)) yolla('kaynak', (h.tagName || '').toLowerCase() + ' yüklenemedi: ' + (h.src || h.href));
    else yolla('hata', (e.message || 'hata') + ' @ ' + (e.filename || '') + ':' + (e.lineno || 0));
  }, true);
  addEventListener('unhandledrejection', (e) => {
    const r = e.reason;
    yolla('soz', r && (r.stack || r.message) || String(r));
  });
  document.addEventListener('securitypolicyviolation', (e) => yolla('csp', e.violatedDirective + ' engelledi: ' + e.blockedURI));
  for (const ad of ['error', 'warn']) {
    const ilk = console[ad];
    console[ad] = function (...a) {
      try { yolla('konsol.' + ad, a.map((x) => x instanceof Error ? (x.stack || x.message) : typeof x === 'object' ? JSON.stringify(x) : String(x)).join(' ')); } catch (e) {}
      return ilk.apply(this, a);
    };
  }
  const W = window.WebSocket;
  if (W) {
    window.WebSocket = new Proxy(W, {
      construct(t, args, yeni) {
        const s = Reflect.construct(t, args, yeni);
        const u = gizle(args[0]);
        const t0 = Date.now();
        s.addEventListener('open', () => yolla('ws', 'açıldı: ' + u));
        s.addEventListener('error', () => yolla('ws', 'hata: ' + u));
        s.addEventListener('close', (e) => yolla('ws', 'kapandı: ' + u + ' (kod ' + e.code + (e.reason ? ', ' + e.reason : '') + ', ' + Math.round((Date.now() - t0) / 1000) + ' sn)'));
        return s;
      },
    });
  }
  const F = window.fetch;
  if (F) {
    window.fetch = function (...a) {
      const u = gizle(a[0] && a[0].url || a[0]);
      return F.apply(this, a).then((r) => { if (!r.ok) yolla('fetch', r.status + ' ' + u); return r; },
        (e) => { yolla('fetch', 'başarısız: ' + u + ': ' + (e && e.message)); throw e; });
    };
  }
})();`
