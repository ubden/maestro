// tembel.js — büyük pencere modüllerini İLK YÜKLEMEDEN çıkarır (2026-12-10 v5). Kütüphane (kutuphane.js ≈ 100 KB + görüntüleyicileri),
// Terminal (terminal.js ≈ 37 KB) ve Ayarlar → Bağlantılar → Sağlayıcılar (saglayici.js ≈ 17 KB) artık sayfa açılırken İNDİRİLMEZ; ilk kez
// GEREKTİĞİNDE import() ile yüklenir:
//   Kütüphane   başlıktaki "Kütüphane" düğmesi · #kutuphane / #kutuphane/<id> adresi · window.maestroKutuphane.ac() / .yukle() / .suz()
//   Terminal    "Terminal" bağlantısına düz tık · #terminal adresi · window.maestroTerminal.ac()
//   Sağlayıcı   Ayarlar penceresi açılınca ("maestro-ayarlar" olayı) ya da #ayarlar / #mcp adresi
//   Kurulum     Ayarlar → Kurulum bölümü açılınca ya da #ayarlar/kurulum adresi (kurulum.js)
// Bu dosya yalnız YER TUTUCUDUR: düğmeyi modülün çizeceği biçimde ve yerde çizer, modül yüklenince düğmeyi ona bırakır (modül var olan
// #kutuphaneAc düğmesini devralır). Modül yüklenemezse (ağ) düğme yeniden denenebilir kalır ve sahibine söylenir. Masa kipinde (?masa=1)
// hiçbir şey kurulmaz (o modüller masada zaten çalışmıyordu).
// Ofis (ofis.js) ve Ajanlar (ag.js) tembel DEĞİLDİR: başlık sayaçları ve "Altyapı" kartı açılışta onların verisini ister.
export const TERMINAL_YOLU = '/terminal/';                // terminal.js ile aynı (sınama: terminal_sayfa.test.mjs)
export const MODUL = { kutuphane: './kutuphane.js', terminal: './terminal.js', saglayici: './saglayici.js', kurulum: './kurulum.js' };
export function rotaModulu(hash) {                       // adres → yüklenecek modül ('' = yok)
  const h = String(hash || '');
  if (/^#kutuphane(?:\/(?:a_[0-9a-f]{16})?)?\/?$/.test(h)) return 'kutuphane';
  if (h === '#terminal') return 'terminal';
  if (h === '#ayarlar/kurulum') return 'kurulum';
  if (/^#(?:ayarlar(?:\/[a-z-]{1,24})?|mcp)$/.test(h)) return 'saglayici';
  return '';
}
export function terminalTiki(href, olay) {               // düz tık mı (Ctrl / orta tık / yeni sekme tarayıcıya kalır); terminal.js terminalBaglantisi ile aynı kural
  if (href !== TERMINAL_YOLU) return false;
  const o = olay || {};
  return !(o.ctrlKey || o.metaKey || o.shiftKey || o.altKey || (typeof o.button === 'number' && o.button !== 0) || o.hedef === '_blank');
}
// Yükleyici: aynı modül bir kez istenir; hata olursa söz silinir (yeniden denenebilir). `ice`: import işlevi (sınamada sahte).
export function yukleyici(ice) {
  const soz = {}, yuklu = {};
  const yukle = (ad) => {
    if (!MODUL[ad]) return Promise.reject(new Error('bilinmeyen modül'));
    return soz[ad] || (soz[ad] = Promise.resolve().then(() => ice(MODUL[ad])).then((m) => { yuklu[ad] = true; return m; }, (e) => { delete soz[ad]; throw e; }));
  };
  return { yukle, yuklu: (ad) => !!yuklu[ad], istendi: (ad) => !!soz[ad] };
}

function kur() {
  const Y = yukleyici((yol) => import(yol));
  const NS = 'http://www.w3.org/2000/svg';
  const duyur = (metin) => { try { window.dispatchEvent(new CustomEvent('maestro-tembel', { detail: { metin } })); } catch { /* */ } };

  // ---------- Kütüphane: yer tutucu düğme (kutuphane.js'teki düğmeyle aynı işaretleme; modül bunu devralır) ----------
  const dugme = document.createElement('button');
  dugme.className = 'kisayol ag-dugme kt-dugme'; dugme.type = 'button'; dugme.id = 'kutuphaneAc';
  dugme.title = 'Kütüphane: üretilen belgeler ve dosyalar'; dugme.setAttribute('aria-label', 'Kütüphane');
  const svg = document.createElementNS(NS, 'svg'), yol = document.createElementNS(NS, 'path');
  for (const [a, d] of Object.entries({ viewBox: '0 0 24 24', fill: 'none', stroke: 'currentColor', 'stroke-width': '1.8', 'stroke-linecap': 'round', 'stroke-linejoin': 'round', 'aria-hidden': 'true' })) svg.setAttribute(a, d);
  yol.setAttribute('d', 'M4 4v16M4 20h16M8 6v11M12 9v8M16 5l3.5 11.5'); svg.append(yol);
  const yazi = document.createElement('span'); yazi.className = 'ag-yazi'; yazi.textContent = 'Kütüphane';
  dugme.append(svg, yazi);
  const ust = document.querySelector('header'), once = document.getElementById('ofisAc') || document.getElementById('onaylarAc') || document.getElementById('agAc'), ayar = document.getElementById('ayarAc');
  if (once) once.after(dugme); else if (ayar && ust) ust.insertBefore(dugme, ayar); else if (ust) ust.append(dugme);

  async function kutuphane(is) {                           // modülü yükle, sonra gerçek arayüzle `is`i çalıştır
    dugme.setAttribute('aria-busy', 'true');
    try {
      await Y.yukle('kutuphane');
      const k = window.maestroKutuphane;
      return k && k !== vekil && typeof is === 'function' ? is(k) : undefined;
    } catch {
      dugme.title = 'Kütüphane yüklenemedi; bağlantıyı denetleyip yeniden deneyin'; duyur('Kütüphane yüklenemedi; bağlantıyı denetleyip yeniden deneyin.');
      return undefined;
    } finally { dugme.removeAttribute('aria-busy'); }
  }
  // Modül yüklenene dek aynı adlı vekil: md.js / ek-kutuphane.js / otomasyon `maestroKutuphane.ac(id)` çağırabilir. kutuphane.js yüklenince bunun üstüne yazar.
  const vekil = { tembel: true, ac: (id) => kutuphane((k) => k.ac(id || '')), yukle: () => kutuphane((k) => k.yukle()), suz: (g) => kutuphane((k) => k.suz(g)), sekme: (id) => kutuphane((k) => k.sekme(id)),
    durum: () => ({ acik: false, belge: '', surum: 0, gorunum: '', kart: 0, toplam: 0, hata: '', suzgec: '', yuklenmedi: true }) };
  window.maestroKutuphane = vekil;
  dugme.addEventListener('click', () => { if (!Y.yuklu('kutuphane')) kutuphane((k) => k.ac('')); });      // yüklendikten sonra tıklamayı modülün kendi dinleyicisi karşılar
  const isit = () => { if (!Y.istendi('kutuphane')) Y.yukle('kutuphane').catch(() => {}); };              // düğmeye yaklaşınca (fare / odak / dokunuş) önceden indir: tık beklemez
  for (const o of ['pointerenter', 'focus', 'touchstart']) dugme.addEventListener(o, isit, { passive: true, once: true });

  // ---------- Terminal: bağlantıya düz tık ----------
  async function terminal() {
    try { await Y.yukle('terminal'); const t = window.maestroTerminal; if (t && typeof t.ac === 'function') t.ac(); return true; }
    catch { duyur('Terminal penceresi yüklenemedi; bağlantı yeni sekmede açılıyor.'); return false; }
  }
  document.addEventListener('click', (e) => {
    if (Y.yuklu('terminal') || e.defaultPrevented) return;                                                  // yüklendiyse terminal.js'in kendi dinleyicisi karşılar
    const a = e.target && e.target.closest ? e.target.closest('a[href]') : null;
    if (!a || !terminalTiki(a.getAttribute('href'), { ctrlKey: e.ctrlKey, metaKey: e.metaKey, shiftKey: e.shiftKey, altKey: e.altKey, button: e.button, hedef: a.target })) return;
    e.preventDefault();
    terminal().then((tamam) => { if (!tamam) window.open(TERMINAL_YOLU, '_blank', 'noopener'); });
  });
  window.maestroTerminal = { tembel: true, ac: () => terminal(), durum: () => ({ acik: false, yuklenmedi: true }) };

  // ---------- Sağlayıcılar: Ayarlar açılınca ----------
  const saglayici = () => { if (document.getElementById('ayMcp') && !Y.istendi('saglayici')) Y.yukle('saglayici').catch(() => {}); };
  // ---------- Kurulum: yalnız kendi bölümü (ya da ayar araması) açılınca ----------
  const kurulum = () => { const y = document.getElementById('ayKurulum'); if (y && !Y.istendi('kurulum')) Y.yukle('kurulum').catch(() => { y.textContent = 'Kurulum ekranı yüklenemedi; bağlantıyı denetleyip bölümü yeniden açın.'; }); };
  window.addEventListener('maestro-ayarlar', (e) => { const d = e.detail || {}; if (d.acik) saglayici(); if (d.acik && (d.bolum === 'kurulum' || d.bolum === '*')) kurulum(); });

  // ---------- adres ----------
  function rota() {
    const m = rotaModulu(location.hash);
    if (m === 'saglayici') saglayici();
    else if (m === 'kurulum') kurulum();
    else if (m && !Y.istendi(m)) Y.yukle(m).catch(() => { if (m === 'kutuphane') kutuphane(); });       // modül kendi açılışında adresi okur ve pencereyi açar
  }
  window.addEventListener('hashchange', rota);
  rota();
  window.maestroTembel = { yuklu: (ad) => Y.yuklu(ad), istendi: (ad) => Y.istendi(ad), yukle: (ad) => Y.yukle(ad) };
}
if (typeof document !== 'undefined' && typeof window !== 'undefined' && document.body && document.documentElement.dataset.masa !== '1') kur();
