// terminal.js — Konsolun içinde Terminal penceresi (2026-12-10). Başlıktaki "Terminal" bağlantısı artık konsoldan çıkmaz:
// tarayıcı terminali (maestro-terminal servisi: ttyd, 127.0.0.1:7681, taban yol /terminal; kalıcı tmux oturumu) konsolun
// üstünde yüzen bir pencerede açılır. Pencere taşınır, boyutlanır, büyür / eski hâline döner, boyutunu hatırlar; bağlantı
// durumunu gösterir; "yeni sekmede aç" her zaman durur (Ctrl / orta tık da yeni sekmede açar). Telefonda tam ekran sayfadır
// ve altında tuş satırı vardır (Esc, Tab, Ctrl, oklar …: ttyd'nin kendi tuş satırı yok). Adres: #terminal.
//
// YAKLAŞIM VE GÜVENLİK (neden çerçeve, neden vekil değil):
//   * Terminal konsolla AYNI kaynaktadır (aynı ana makine, /terminal/ yolu; Cloudflare tüneli bu yolu ttyd'ye yollar) ve AYNI
//     Cloudflare Access uygulamasının arkasındadır. Bu yüzden pencere yalnızca aynı kaynaklı bir <iframe src="/terminal/">'dir:
//     yeni bir sunucu yolu, vekil ya da belirteç YOKTUR; panel (panel.py) terminale hiç dokunmaz. Terminalin kimlik
//     doğrulaması değişmedi: her istek ve WebSocket yine Access'ten (sahibin oturumu) geçer.
//   * ttyd X-Frame-Options / frame-ancestors göndermez; aynı kaynakta çerçeve sorunsuzdur ve Access çerezi birinci taraf
//     olarak gider (SameSite sorunu yok).
//   * Terminal tam kabuk erişimidir (Claude tam yetki kipinde açılır). Maestro'nun kendi oturumu ona ulaşamamalıdır: ttyd'nin
//     yerel adresi (:7681), /terminal/ws ve /terminal/token, ttyd ikilisi, maestro-terminal betiği ve "terminal" tmux oturumu
//     panelin HER_ZAMAN_KORUMA kalıbındadır (hiçbir ayarda otomatik onaylanmaz) ve Claude Code deny listesi eklentisindedir
//     (calisma-alani/ek/izinler.ek.json). Masa / televizyon bağlantı sınıfı /terminal/ alamaz (masa.http_izinli).
//   * Bu dosya terminale YALNIZ tarayıcıda, sahibin kendi oturumunda dokunur: çerçevenin içindeki ttyd nesnesinden bağlantı
//     durumunu okur ve tuş satırındaki tuşu terminalin girdisine yazar (sahibin kendi dokunuşu). Sunucuya bir şey eklemez.
// Odak: terminal odaktayken tuşlar çerçevenin belgesine gider (konsol kısayolları görmez). Konsol kodu odağı kendiliğinden
// başka yere taşırsa (kullanıcı dokunuşu olmadan) odak terminale geri verilir. Pencere çubuğundaki tuş vuruşları konsola
// sızmaz; Esc pencereyi KAPATMAZ (kapatma yalnız ✕ ile; oturum açıksa onay ister. Pencere kapanınca tmux oturumu sürer).

// ====================================================================================================== saf kısım (DOM yok)
// TERMINAL-SAF-BAS (node'da sınanır: sunucu/posta/terminal_sayfa.test.mjs)
export const TERMINAL_YOLU = '/terminal/';
export const YOKLAMA_YOLU = '/terminal/token';          // ttyd'nin belirteç ucu: oturum açmaz, yalnız "ayakta mı" yoklaması
export const KAYIT_ANAHTARI = 'maestro.terminal';
export const VARSAYILAN_BOYUT = { g: 960, y: 600 };
export const EN_AZ_BOYUT = { g: 380, y: 260 };
const KENAR = 8;

// Kayıtlı yer/boyutu ekrana sığdırır: {x, y, g, yuk, buyuk}. Kayıt yoksa ya da bozuksa ortalanmış varsayılan boyut.
export function yerlesim(kayit, ekran) {
  const eg = Math.max(320, Math.floor((ekran && ekran.g) || 1280)), ey = Math.max(320, Math.floor((ekran && ekran.y) || 800));
  const k = kayit && typeof kayit === 'object' ? kayit : {};
  const sayi = (v, yedek) => (typeof v === 'number' && isFinite(v) ? v : yedek);
  const sinir = (v, alt, ust) => Math.min(Math.max(v, alt), Math.max(alt, ust));
  const g = Math.round(sinir(sayi(k.g, VARSAYILAN_BOYUT.g), Math.min(EN_AZ_BOYUT.g, eg - 2 * KENAR), eg - 2 * KENAR));
  const yuk = Math.round(sinir(sayi(k.yuk, VARSAYILAN_BOYUT.y), Math.min(EN_AZ_BOYUT.y, ey - 2 * KENAR), ey - 2 * KENAR));
  const x = Math.round(sinir(sayi(k.x, (eg - g) / 2), KENAR, eg - g - KENAR));
  const y = Math.round(sinir(sayi(k.y, (ey - yuk) / 2), KENAR, ey - yuk - KENAR));
  return { x, y, g, yuk, buyuk: k.buyuk === true };
}

// Yoklama (YOKLAMA_YOLU isteği; yönlendirme izlenmez) sonucundan servis durumu:
//   hazir (2xx) | oturum (Access girişe yönlendirdi ya da 401/403) | kapali (ttyd yanıt vermiyor: 404, 5xx) | ag (istek gitmedi)
export function yoklamaSonucu(y) {
  if (!y || y.hata) return 'ag';
  if (y.tur === 'opaqueredirect' || y.durum === 401 || y.durum === 403 || (y.durum >= 300 && y.durum < 400)) return 'oturum';
  if (y.tamam === true || (y.durum >= 200 && y.durum < 300)) return 'hazir';
  return 'kapali';
}

// ttyd'nin kendi katman yazısından bağlantı hâli: 'yeniden' (kendiliğinden yeniden bağlanıyor) | 'bitti' (oturum kapandı;
// Enter ile yeniden bağlanır) | '' (katman yok ya da boyut bildirimi gibi başka bir yazı).
export function katmanHali(metin) {
  const m = String(metin || '');
  if (/Press\s.*to\s+Reconnect/i.test(m)) return 'bitti';
  if (/Reconnecting|Connection Closed/i.test(m)) return 'yeniden';
  return '';
}

// Pencerenin durumu: çerçevenin (cerceve: yukleniyor | bagli | yeniden | bitti | yabanci | erisilemez) ve yoklamanın
// (servis: hazir | oturum | kapali | ag | bilinmiyor) birleşimi. Çıktı: {ad, metin, sinif: iyi | uyari | kotu | soluk,
// ortu (terminalin üstünü örten açıklama gerekir mi), oturumAcik (kapatırken onay sorulur mu)}.
// Çerçevedeki terminal bağlıyken (WebSocket açık) tek bir kötü yoklama onu örtmez: çalışan terminal yoklamadan daha güvenilirdir.
export function pencereDurumu(cerceve, servis) {
  if (cerceve === 'bagli' && (servis === 'kapali' || servis === 'oturum')) return { ad: 'bagli', metin: 'bağlı', sinif: 'iyi', ortu: false, oturumAcik: true };
  if (servis === 'oturum' || cerceve === 'erisilemez') return { ad: 'oturum', metin: 'oturum doğrulanamadı', sinif: 'kotu', ortu: true, oturumAcik: false };
  if (servis === 'kapali') return { ad: 'kapali', metin: 'terminal servisi yanıt vermiyor', sinif: 'kotu', ortu: true, oturumAcik: false };
  if (servis === 'ag') return { ad: 'ag', metin: 'bağlantı yok · yeniden deneniyor', sinif: 'kotu', ortu: cerceve !== 'bagli', oturumAcik: cerceve === 'bagli' };
  if (cerceve === 'bagli') return { ad: 'bagli', metin: 'bağlı', sinif: 'iyi', ortu: false, oturumAcik: true };
  if (cerceve === 'yeniden') return { ad: 'yeniden', metin: 'bağlantı koptu · yeniden bağlanıyor', sinif: 'uyari', ortu: false, oturumAcik: true };
  if (cerceve === 'bitti') return { ad: 'bitti', metin: 'oturum kapandı · Enter ile yeniden bağlan', sinif: 'uyari', ortu: false, oturumAcik: false };
  if (cerceve === 'yabanci') return { ad: 'yabanci', metin: 'terminal sayfası açılamadı', sinif: 'kotu', ortu: true, oturumAcik: false };
  return { ad: 'yukleniyor', metin: 'bağlanıyor', sinif: 'soluk', ortu: false, oturumAcik: false };
}
const ORTU_METNI = {
  oturum: 'Cloudflare Access oturumu doğrulanamadı (süresi dolmuş olabilir). Terminali yeni sekmede açıp giriş yapın, sonra “Yeniden bağlan” deyin.',
  kapali: 'Terminal servisi (maestro-terminal) yanıt vermiyor. Bekçi yeniden başlatmayı dener; birkaç saniye sonra “Yeniden bağlan” deyin. Sürerse: systemctl --user status maestro-terminal',
  ag: 'Sunucuya ulaşılamıyor. Bağlantı gelince terminal kendiliğinden yeniden bağlanır.',
  yabanci: 'Terminal sayfası beklenen biçimde açılmadı. “Yeniden bağlan” deyin ya da yeni sekmede açın.',
};
export const ortuMetni = (ad) => ORTU_METNI[ad] || '';

// Tuş satırı (telefon): ad, etiket, erişilebilir ad. `yapisik`: basınca kilitlenir, sonraki tuşa uygulanır (Ctrl).
export const TUSLAR = [
  { ad: 'esc', etiket: 'Esc', ipucu: 'Escape' },
  { ad: 'tab', etiket: 'Tab', ipucu: 'Tab' },
  { ad: 'ctrl', etiket: 'Ctrl', ipucu: 'Ctrl: sonraki tuşla birlikte basılır', yapisik: true },
  { ad: 'sol', etiket: '←', ipucu: 'Sol ok' },
  { ad: 'asagi', etiket: '↓', ipucu: 'Aşağı ok' },
  { ad: 'yukari', etiket: '↑', ipucu: 'Yukarı ok' },
  { ad: 'sag', etiket: '→', ipucu: 'Sağ ok' },
  { ad: 'ctrl-c', etiket: '^C', ipucu: 'Ctrl+C (kes)' },
  { ad: 'boru', etiket: '|', ipucu: 'Dikey çizgi' },
  { ad: 'bolu', etiket: '/', ipucu: 'Bölü' },
  { ad: 'tire', etiket: '-', ipucu: 'Tire' },
  { ad: 'tilde', etiket: '~', ipucu: 'Tilde' },
];
const OK_HARFI = { yukari: 'A', asagi: 'B', sag: 'C', sol: 'D' };
const DUZ_TUS = { esc: '\x1b', tab: '\t', 'ctrl-c': '\x03', boru: '|', bolu: '/', tire: '-', tilde: '~' };
// Ctrl + karakter → denetim karakteri (a-z, @ [ \ ] ^ _ ve boşluk); karşılığı yoksa ''.
export function ctrlKarakteri(h) {
  const c = String(h || '');
  if (c.length !== 1) return '';
  if (c === ' ') return '\x00';
  const k = c.toUpperCase().charCodeAt(0);
  return k >= 64 && k <= 95 ? String.fromCharCode(k - 64) : c === '?' ? '\x7f' : '';
}
// Tuşun terminale yazılacak dizisi. secenek: {ctrl (yapışık Ctrl kilitli), uygulamaImleci (DECCKM: oklar ESC O x)}.
export function tusDizisi(ad, secenek) {
  const s = secenek || {};
  if (OK_HARFI[ad]) return s.ctrl ? '\x1b[1;5' + OK_HARFI[ad] : '\x1b' + (s.uygulamaImleci ? 'O' : '[') + OK_HARFI[ad];
  if (!(ad in DUZ_TUS)) return '';
  const d = DUZ_TUS[ad];
  return s.ctrl && d.length === 1 && ctrlKarakteri(d) ? ctrlKarakteri(d) : d;
}
// Terminal bağlantısı mı (yeni sekme isteği değilse pencerede açılır): href tam olarak /terminal/ olmalı.
export function terminalBaglantisi(href, olay) {
  if (href !== TERMINAL_YOLU) return false;
  const o = olay || {};
  return !(o.ctrlKey || o.metaKey || o.shiftKey || o.altKey || (typeof o.button === 'number' && o.button !== 0) || o.hedef === '_blank');
}
// TERMINAL-SAF-SON

// ====================================================================================================== sayfa (tarayıcı)
function kur() {
  const el = (ad, sinif, metin) => { const e = document.createElement(ad); if (sinif) e.className = sinif; if (metin != null) e.textContent = metin; return e; };
  const stil = document.createElement('style');
  stil.textContent = `
.tm-pencere{position:fixed;z-index:600;display:flex;flex-direction:column;min-width:0;border:1px solid var(--cizgi-2);border-radius:var(--r-4);background:var(--yuzey-1);color:var(--metin);
  box-shadow:var(--golge);overflow:hidden;outline:none}
.tm-pencere[hidden]{display:none}
.tm-pencere[data-odak="1"]{border-color:var(--vurgu-orta)}
.tm-pencere[data-buyuk="1"]{inset:8px!important;width:auto!important;height:auto!important}
.tm-ust{flex:none;display:flex;align-items:center;gap:var(--a-2);min-height:48px;padding:0 var(--a-2) 0 var(--a-4);background:var(--yuzey-0);border-bottom:1px solid var(--cizgi);cursor:grab;user-select:none;touch-action:none}
.tm-pencere[data-buyuk="1"] .tm-ust{cursor:default}
.tm-ust>svg{flex:none;color:var(--vurgu)}
.tm-baslik{margin:0;font:600 var(--fs-4)/1 var(--yazi-baslik);color:var(--metin);white-space:nowrap}
.tm-durum{display:inline-flex;align-items:center;gap:6px;min-width:0;height:24px;padding:0 9px;border-radius:999px;background:var(--yuzey-3);color:var(--metin-2);
  font:500 var(--fs-2)/1 var(--yazi-ust);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.tm-durum::before{content:"";flex:none;width:7px;height:7px;border-radius:50%;background:var(--metin-3)}
.tm-durum[data-sinif=iyi]{color:var(--iyi);background:var(--iyi-zayif)}.tm-durum[data-sinif=iyi]::before{background:var(--iyi)}
.tm-durum[data-sinif=uyari]{color:var(--uyari);background:var(--uyari-zayif)}.tm-durum[data-sinif=uyari]::before{background:var(--uyari);animation:tm-nabiz 1.1s ease-in-out infinite}
.tm-durum[data-sinif=kotu]{color:var(--hata);background:var(--hata-zayif)}.tm-durum[data-sinif=kotu]::before{background:var(--hata)}
.tm-durum[data-sinif=soluk]::before{animation:tm-nabiz 1.1s ease-in-out infinite}
@keyframes tm-nabiz{50%{opacity:.25}}
.tm-bosluk{flex:1 1 0;min-width:0}
.tm-d{display:inline-grid;place-items:center;flex:none;width:var(--dokunma);height:var(--dokunma);padding:0;border:0;border-radius:var(--r-2);background:none;color:var(--metin-2);cursor:pointer;text-decoration:none;
  transition:background var(--sure) var(--egri),color var(--sure) var(--egri)}
.tm-d:hover{background:var(--yuzey-3);color:var(--metin)}
.tm-d[aria-pressed=true]{color:var(--vurgu);background:var(--vurgu-zayif)}
.tm-d.tm-kapat:hover{background:var(--hata-zayif);color:var(--hata)}
.tm-onay{flex:none;display:flex;flex-wrap:wrap;align-items:center;gap:var(--a-2) var(--a-3);padding:var(--a-2) var(--a-4);background:var(--uyari-zayif);border-bottom:1px solid var(--uyari-orta);font-size:var(--fs-3);line-height:1.45;color:var(--metin)}
.tm-onay[hidden]{display:none}
.tm-onay span{flex:1 1 260px;min-width:0}
.tm-onay b{color:var(--uyari)}
.tm-btn{display:inline-flex;align-items:center;justify-content:center;min-height:var(--dokunma);padding:0 var(--a-3);border:1px solid var(--cizgi-2);border-radius:var(--r-2);background:transparent;color:var(--metin);
  font:500 var(--fs-3)/1 var(--yazi-ust);cursor:pointer;white-space:nowrap;text-decoration:none}
.tm-btn:hover{background:var(--yuzey-3);border-color:var(--cizgi-3)}
.tm-btn.ana{background:var(--vurgu);border-color:var(--vurgu);color:var(--vurgu-ustu);font-weight:600}
.tm-govde{position:relative;flex:1 1 0;min-height:0;background:var(--yuzey-1)}
.tm-cerceve{display:block;width:100%;height:100%;border:0;background:var(--yuzey-1)}
.tm-pencere[data-surukle] .tm-cerceve{pointer-events:none}
.tm-ortu{position:absolute;inset:0;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:var(--a-3);padding:var(--a-5);text-align:center;background:var(--yuzey-0)}
.tm-ortu[hidden]{display:none}
.tm-ortu b{font:600 var(--fs-5)/1.3 var(--yazi-baslik);color:var(--metin)}
.tm-ortu p{margin:0;max-width:52ch;font-size:var(--fs-3);line-height:1.55;color:var(--metin-2);overflow-wrap:anywhere}
.tm-ortu div{display:flex;flex-wrap:wrap;gap:var(--a-2);justify-content:center}
.tm-tuslar{flex:none;display:flex;gap:6px;padding:6px max(6px,env(safe-area-inset-right)) calc(6px + env(safe-area-inset-bottom)) max(6px,env(safe-area-inset-left));background:var(--yuzey-1);border-top:1px solid var(--cizgi);
  overflow-x:auto;scrollbar-width:none;touch-action:pan-x}
.tm-tuslar[hidden]{display:none}
.tm-tuslar::-webkit-scrollbar{display:none}
.tm-tus{flex:1 0 auto;min-width:42px;height:40px;padding:0 10px;border:1px solid var(--cizgi-2);border-radius:var(--r-2);background:var(--yuzey-2);color:var(--metin);font:500 var(--fs-3)/1 var(--yazi-mono);cursor:pointer;
  user-select:none;-webkit-user-select:none;touch-action:manipulation}
.tm-tus:active{background:var(--yuzey-3)}
.tm-tus[aria-pressed=true]{background:var(--vurgu);border-color:var(--vurgu);color:var(--vurgu-ustu)}
.tm-tut{position:absolute;right:0;bottom:0;width:20px;height:20px;cursor:nwse-resize;touch-action:none;z-index:3}
.tm-tut::after{content:"";position:absolute;right:4px;bottom:4px;width:9px;height:9px;border-right:2px solid var(--cizgi-3);border-bottom:2px solid var(--cizgi-3);border-radius:0 0 3px 0}
.tm-tut:hover::after{border-color:var(--vurgu)}
.tm-pencere[data-buyuk="1"] .tm-tut{display:none}
.tm-canli{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0)}
header a.kisayol[href="/terminal/"][aria-expanded=true]{border-color:var(--vurgu-orta);color:var(--vurgu)}
html[data-tm-surukle],html[data-tm-surukle] *{user-select:none!important}
@media (max-width:760px){
  .tm-pencere,.tm-pencere[data-buyuk="1"]{inset:0!important;width:100vw!important;height:100dvh!important;border:0;border-radius:0}
  .tm-pencere[data-gk]{height:var(--tm-gk)!important;bottom:auto!important;top:var(--tm-gk-ust)!important}
  .tm-ust{cursor:default;padding:env(safe-area-inset-top) max(4px,env(safe-area-inset-right)) 0 max(var(--a-3),env(safe-area-inset-left));min-height:calc(48px + env(safe-area-inset-top))}
  .tm-d{width:40px;height:40px}
  .tm-buyut,.tm-tut{display:none}
  .tm-durum{max-width:42vw}
}
@media (prefers-reduced-motion:reduce){.tm-durum::before{animation:none!important}}
`;
  document.head.append(stil);

  const sakla = (v) => { try { if (v !== undefined) localStorage.setItem(KAYIT_ANAHTARI, JSON.stringify(v)); return JSON.parse(localStorage.getItem(KAYIT_ANAHTARI) || 'null'); } catch { return null; } };
  const telefon = () => window.matchMedia('(max-width:760px)').matches;
  const kaba = () => window.matchMedia('(pointer:coarse)').matches;
  const ekran = () => ({ g: window.innerWidth, y: window.innerHeight });
  const svg = (yol, boyut) => `<svg viewBox="0 0 24 24" width="${boyut || 17}" height="${boyut || 17}" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">${yol}</svg>`;
  const dugme = (sinif, yol, ad) => { const d = el('button', 'tm-d ' + sinif); d.type = 'button'; d.innerHTML = svg(yol); d.title = ad; d.setAttribute('aria-label', ad); return d; };

  const S = { acik: false, cerceve: 'yukleniyor', servis: 'bilinmiyor', yuklendi: false, ctrl: false, odakta: false, sonDokunus: 0, olcekDeneme: 0, yoklamaT: 0, izleT: 0, durumAd: '', kayit: sakla() || {} };

  // ---------- pencere ----------
  const pencere = el('section', 'tm-pencere'); pencere.hidden = true; pencere.id = 'terminalPencere'; pencere.tabIndex = -1;
  pencere.setAttribute('role', 'dialog'); pencere.setAttribute('aria-labelledby', 'tmBaslik');
  const ust = el('div', 'tm-ust');
  const simge = el('span'); simge.innerHTML = svg('<rect x="3" y="4.5" width="18" height="15" rx="2.5"/><path d="M7.5 10l3 2.5-3 2.5M13 15h4"/>', 18); simge.style.cssText = 'display:inline-flex;color:var(--vurgu)';
  const baslik = el('h2', 'tm-baslik', 'Terminal'); baslik.id = 'tmBaslik';
  const durum = el('span', 'tm-durum', 'bağlanıyor'); durum.setAttribute('role', 'status'); durum.dataset.sinif = 'soluk';
  const yenidenD = dugme('tm-yeniden', '<path d="M20 11a8 8 0 1 0-2.3 6.2"/><path d="M20 4.5V11h-6.5"/>', 'Yeniden bağlan (terminal sayfasını yeniden yükler; tmux oturumu sürer)');
  const tusD = dugme('tm-tus-ac', '<rect x="2.5" y="6" width="19" height="12" rx="2"/><path d="M6.5 10h.01M10 10h.01M13.5 10h.01M17 10h.01M7.5 14h9"/>', 'Tuş satırı (Esc, Tab, Ctrl, oklar)');
  const sekmeD = el('a', 'tm-d tm-sekme'); sekmeD.href = TERMINAL_YOLU; sekmeD.target = '_blank'; sekmeD.rel = 'noopener';
  sekmeD.innerHTML = svg('<path d="M14 4.5h5.5V10M19 5l-8 8"/><path d="M18.5 14v4a1.5 1.5 0 0 1-1.5 1.5H6A1.5 1.5 0 0 1 4.5 18V7A1.5 1.5 0 0 1 6 5.5h4"/>');
  sekmeD.title = 'Yeni sekmede aç'; sekmeD.setAttribute('aria-label', 'Terminali yeni sekmede aç');
  const buyutD = dugme('tm-buyut', '<rect x="4.5" y="4.5" width="15" height="15" rx="2"/>', 'Büyüt');
  const kapatD = dugme('tm-kapat', '<path d="M6 6l12 12M18 6L6 18"/>', 'Kapat');
  ust.append(simge, baslik, durum, el('span', 'tm-bosluk'), yenidenD, tusD, sekmeD, buyutD, kapatD);
  const onay = el('div', 'tm-onay'); onay.hidden = true; onay.setAttribute('role', 'alertdialog'); onay.setAttribute('aria-label', 'Terminali kapat');
  const onayYazi = el('span'); onayYazi.append(el('b', null, 'Terminal oturumu açık. '), 'Pencereyi kapatmak oturumu sonlandırmaz: Maestro\'nun cihazında (tmux) sürer, yeniden açınca kaldığı yerden devam eder. Kapatılsın mı?');
  const onayKapat = el('button', 'tm-btn ana', 'Pencereyi kapat'), onayVaz = el('button', 'tm-btn', 'Vazgeç'); onayKapat.type = onayVaz.type = 'button';
  onay.append(onayYazi, onayKapat, onayVaz);
  const govde = el('div', 'tm-govde');
  let cerceve = null;
  const ortu = el('div', 'tm-ortu'); ortu.hidden = true;
  const ortuBaslik = el('b'), ortuYazi = el('p'), ortuD = el('div');
  const ortuYeniden = el('button', 'tm-btn ana', 'Yeniden bağlan'); ortuYeniden.type = 'button';
  const ortuSekme = el('a', 'tm-btn', 'Yeni sekmede aç'); ortuSekme.href = TERMINAL_YOLU; ortuSekme.target = '_blank'; ortuSekme.rel = 'noopener';
  ortuD.append(ortuYeniden, ortuSekme); ortu.append(ortuBaslik, ortuYazi, ortuD);
  govde.append(ortu);
  const tuslar = el('div', 'tm-tuslar'); tuslar.setAttribute('role', 'toolbar'); tuslar.setAttribute('aria-label', 'Terminal tuşları');
  const tusDugmeleri = new Map();
  for (const t of TUSLAR) {
    const d = el('button', 'tm-tus', t.etiket); d.type = 'button'; d.dataset.tus = t.ad; d.title = t.ipucu; d.setAttribute('aria-label', t.ipucu);
    if (t.yapisik) d.setAttribute('aria-pressed', 'false');
    tuslar.append(d); tusDugmeleri.set(t.ad, d);
  }
  const tut = el('div', 'tm-tut'); tut.title = 'Boyutlandır';
  const canli = el('div', 'tm-canli'); canli.setAttribute('aria-live', 'polite');
  pencere.append(ust, onay, govde, tuslar, tut, canli);
  document.body.append(pencere);

  // ---------- yer ve boyut ----------
  function yerlestir() {
    const y = yerlesim(S.kayit, ekran());
    pencere.style.left = y.x + 'px'; pencere.style.top = y.y + 'px'; pencere.style.width = y.g + 'px'; pencere.style.height = y.yuk + 'px';
    if (y.buyuk) pencere.dataset.buyuk = '1'; else delete pencere.dataset.buyuk;
    buyutD.title = y.buyuk ? 'Eski boyuta dön' : 'Büyüt'; buyutD.setAttribute('aria-label', buyutD.title); buyutD.setAttribute('aria-pressed', String(y.buyuk));
    buyutD.innerHTML = svg(y.buyuk ? '<rect x="4.5" y="8.5" width="11" height="11" rx="1.5"/><path d="M8.5 8.5v-3a1 1 0 0 1 1-1h9a1 1 0 0 1 1 1v9a1 1 0 0 1-1 1h-3"/>' : '<rect x="4.5" y="4.5" width="15" height="15" rx="2"/>');
    return y;
  }
  function kaydet(degisen) { S.kayit = { ...S.kayit, ...degisen }; sakla(S.kayit); }
  function buyut(ac) { kaydet({ buyuk: typeof ac === 'boolean' ? ac : !(S.kayit.buyuk === true) }); yerlestir(); odakVer(); }
  // Taşıma (başlık çubuğu) ve boyutlandırma (sağ alt köşe): işaretçi yakalanır; çerçeve bu sırada işaretçi olayı almaz.
  function surukle(tutamak, kip) {
    tutamak.addEventListener('pointerdown', (e) => {
      if (e.button !== 0 || telefon() || S.kayit.buyuk === true || (kip === 'tasi' && e.target.closest('.tm-d, .tm-btn, a, button'))) return;
      e.preventDefault();
      const bas = yerlesim(S.kayit, ekran()), x0 = e.clientX, y0 = e.clientY;
      let son = bas;
      pencere.dataset.surukle = kip; document.documentElement.dataset.tmSurukle = '1';
      try { tutamak.setPointerCapture(e.pointerId); } catch { /* yakalanamadı */ }
      const oynat = (o) => {
        const dx = o.clientX - x0, dy = o.clientY - y0;
        son = yerlesim(kip === 'tasi' ? { ...bas, x: bas.x + dx, y: bas.y + dy } : { ...bas, g: bas.g + dx, yuk: bas.yuk + dy }, ekran());
        pencere.style.left = son.x + 'px'; pencere.style.top = son.y + 'px'; pencere.style.width = son.g + 'px'; pencere.style.height = son.yuk + 'px';
      };
      const bitir = () => {
        tutamak.removeEventListener('pointermove', oynat); tutamak.removeEventListener('pointerup', bitir); tutamak.removeEventListener('pointercancel', bitir);
        delete pencere.dataset.surukle; delete document.documentElement.dataset.tmSurukle;
        kaydet({ x: son.x, y: son.y, g: son.g, yuk: son.yuk }); odakVer();
      };
      tutamak.addEventListener('pointermove', oynat); tutamak.addEventListener('pointerup', bitir); tutamak.addEventListener('pointercancel', bitir);
    });
  }
  surukle(ust, 'tasi'); surukle(tut, 'boyut');
  ust.addEventListener('dblclick', (e) => { if (!e.target.closest('.tm-d, a, button') && !telefon()) buyut(); });
  buyutD.addEventListener('click', () => buyut());
  window.addEventListener('resize', () => { if (S.acik) { yerlestir(); klavyeyeUy(); } });
  // Telefon: ekran klavyesi açılınca pencere görünen alana iner (tuş satırı klavyenin hemen üstünde kalır).
  function klavyeyeUy() {
    const vv = window.visualViewport;
    if (!S.acik || !vv || !telefon()) { delete pencere.dataset.gk; return; }
    pencere.dataset.gk = '1'; pencere.style.setProperty('--tm-gk', Math.round(vv.height) + 'px'); pencere.style.setProperty('--tm-gk-ust', Math.round(vv.offsetTop) + 'px');
  }
  if (window.visualViewport) { window.visualViewport.addEventListener('resize', klavyeyeUy); window.visualViewport.addEventListener('scroll', klavyeyeUy); }

  // ---------- terminal (çerçeve) ----------
  const terminalNesnesi = () => { try { return cerceve && cerceve.contentWindow ? cerceve.contentWindow.term || null : null; } catch { return null; } };
  function cerceveKur() {
    if (cerceve) cerceve.remove();
    S.yuklendi = false; S.cerceve = 'yukleniyor'; S.olcekDeneme = 0;
    cerceve = el('iframe', 'tm-cerceve'); cerceve.title = 'Terminal (Maestro\'nun cihazı)'; cerceve.setAttribute('allow', 'clipboard-read; clipboard-write');
    cerceve.addEventListener('load', () => { S.yuklendi = true; iceBaglan(); izle(); if (S.odakta || !document.activeElement || document.activeElement === document.body || pencere.contains(document.activeElement)) odakVer(); });
    cerceve.src = TERMINAL_YOLU;
    govde.insertBefore(cerceve, ortu);
  }
  function odakVer() {
    if (!S.acik || !cerceve) return;
    S.odakta = true; pencere.dataset.odak = '1';
    try { cerceve.focus({ preventScroll: true }); const t = terminalNesnesi(); if (t && typeof t.focus === 'function') t.focus(); else cerceve.contentWindow.focus(); } catch { /* başka kaynak: yalnız çerçeve odaklanır */ }
  }
  // Çerçevenin içi (aynı kaynak): yapışık Ctrl için bir sonraki tuşu / girdiyi yakalar; tıklama pencereyi öne alır.
  function iceBaglan() {
    let d = null;
    try { d = cerceve.contentDocument; } catch { d = null; }
    if (!d) return;
    d.addEventListener('pointerdown', () => { S.odakta = true; pencere.dataset.odak = '1'; }, true);
    d.addEventListener('keydown', (e) => {
      if (!S.ctrl || e.isComposing || e.ctrlKey || e.metaKey || e.altKey || e.key.length !== 1) return;
      const k = ctrlKarakteri(e.key);
      if (!k) return;
      e.preventDefault(); e.stopPropagation(); yaz(k); ctrlAyarla(false);
    }, true);
    d.addEventListener('beforeinput', (e) => {       // ekran klavyeleri tuş olayı yerine girdi olayı yollar
      if (!S.ctrl || e.inputType !== 'insertText' || typeof e.data !== 'string' || e.data.length !== 1) return;
      const k = ctrlKarakteri(e.data);
      if (!k) return;
      e.preventDefault(); e.stopPropagation(); yaz(k); ctrlAyarla(false);
    }, true);
  }
  // Terminalin girdisine yazar (kullanıcının kendi tuşu gibi): xterm'in input() yöntemi, yoksa çekirdeğin veri olayı.
  function yaz(veri) {
    const t = terminalNesnesi();
    if (!t || !veri) return false;
    try {
      if (typeof t.input === 'function') t.input(veri, true);
      else if (t._core && t._core.coreService && typeof t._core.coreService.triggerDataEvent === 'function') t._core.coreService.triggerDataEvent(veri, true);
      else return false;
      return true;
    } catch { return false; }
  }
  function ctrlAyarla(acik) { S.ctrl = !!acik; tusDugmeleri.get('ctrl').setAttribute('aria-pressed', String(S.ctrl)); }
  function tusBas(ad) {
    if (ad === 'ctrl') { ctrlAyarla(!S.ctrl); return; }
    const t = terminalNesnesi(), uyg = !!(t && t.modes && t.modes.applicationCursorKeysMode);
    const tamam = yaz(tusDizisi(ad, { ctrl: S.ctrl, uygulamaImleci: uyg }));
    if (S.ctrl) ctrlAyarla(false);
    if (!tamam) { canli.textContent = ''; canli.textContent = 'Tuş gönderilemedi: terminal bağlı değil.'; }
  }
  // Tuş satırı odağı terminalden almaz (ekran klavyesi kapanmasın): basış pointerdown'da işlenir, varsayılan engellenir.
  tuslar.addEventListener('pointerdown', (e) => {
    const d = e.target.closest('.tm-tus');
    if (!d) return;
    e.preventDefault(); tusBas(d.dataset.tus);
  });
  tuslar.addEventListener('click', (e) => { const d = e.target.closest('.tm-tus'); if (d && e.detail === 0) tusBas(d.dataset.tus); });   // klavyeyle (Enter / boşluk) basış
  function tusSatiri(goster) {
    const acik = typeof goster === 'boolean' ? goster : (typeof S.kayit.tuslar === 'boolean' ? S.kayit.tuslar : kaba() || telefon());
    tuslar.hidden = !acik; tusD.setAttribute('aria-pressed', String(acik));
    if (!acik && S.ctrl) ctrlAyarla(false);
  }
  tusD.addEventListener('click', () => { kaydet({ tuslar: tuslar.hidden }); tusSatiri(); odakVer(); });

  // ---------- bağlantı durumu ----------
  function cerceveHali() {
    if (!cerceve || !S.yuklendi) return 'yukleniyor';
    let d = null, w = null;
    try { w = cerceve.contentWindow; d = cerceve.contentDocument; if (w && w.location) void w.location.href; } catch { return 'erisilemez'; }   // başka kaynağa yönlendi (Access girişi)
    if (!d || !w) return 'erisilemez';
    const t = w.term;
    if (!t) return 'yabanci';
    let hal = '';
    try {                                            // ttyd'nin katmanı: terminal öğesinin doğrudan çocuğu, mutlak konumlu <div>
      const kok = t.element || d.querySelector('.xterm');
      for (const c of (kok ? kok.children : [])) if (c.tagName === 'DIV' && c.style && c.style.position === 'absolute' && !c.classList.length) { hal = katmanHali(c.textContent) || hal; }
    } catch { /* yapı değişmiş: katman okunamadı */ }
    return hal || 'bagli';
  }
  async function yokla() {
    let y;
    try {
      const r = await fetch(YOKLAMA_YOLU, { credentials: 'same-origin', cache: 'no-store', redirect: 'manual' });
      y = { tur: r.type, durum: r.status, tamam: r.ok };
    } catch { y = { hata: true }; }
    if (!S.acik) return;
    const once = S.servis; S.servis = yoklamaSonucu(y);
    // servis geri geldiyse (kapalıydı / ağ yoktu / oturum yoktu) ve çerçevedeki terminal bağlı değilse sayfayı kendiliğinden
    // yeniden yükle: tmux oturumu kalıcıdır, kaldığı yerden bağlanır. Servis hep ayaktayken biten oturum (exit) yeniden AÇILMAZ.
    if (S.servis === 'hazir' && once !== 'hazir' && once !== 'bilinmiyor' && ['yabanci', 'erisilemez', 'bitti', 'yeniden'].includes(cerceveHali())) cerceveKur();
    izle();
  }
  // Çizim ölçeği: çerçeve ilk çizildiğinde cihazın piksel oranı sonradan değişirse (yakınlaştırma, başka ekrana taşıma) xterm'in
  // tuvali eski oranda kalabilir (yazı iki kat büyük ve kesik görünür). Tuvalin gerçek genişliği beklenenden farklıysa yazı boyutu
  // bir kez dürtülür (xterm'in açık ayarı; tuvali yeniden ölçtürür). Yükleme başına en çok üç kez.
  function olcekDuzelt() {
    const t = terminalNesnesi();
    if (!t || !t.options || !t.element || S.olcekDeneme >= 3) return;
    try {
      const c = [...t.element.querySelectorAll('canvas')].find((x) => x.style && x.style.width), oran = cerceve.contentWindow.devicePixelRatio || 1;
      if (!c) return;
      const beklenen = parseFloat(c.style.width) * oran;
      if (beklenen > 0 && Math.abs(c.width - beklenen) / beklenen > 0.04) { S.olcekDeneme++; const f = t.options.fontSize; t.options.fontSize = f + 1; t.options.fontSize = f; }
    } catch { /* xterm yapısı değişmiş: dokunma */ }
  }
  function izle() {
    if (!S.acik) return;
    S.cerceve = cerceveHali();
    if (S.cerceve === 'bagli') olcekDuzelt();
    const p = pencereDurumu(S.cerceve, S.servis);
    durum.textContent = p.metin; durum.dataset.sinif = p.sinif; durum.title = ortuMetni(p.ad) || p.metin;
    ortu.hidden = !p.ortu;
    if (p.ortu) { ortuBaslik.textContent = p.metin.charAt(0).toLocaleUpperCase('tr-TR') + p.metin.slice(1); ortuYazi.textContent = ortuMetni(p.ad); }
    if (p.ad !== S.durumAd) { S.durumAd = p.ad; pencere.dataset.durum = p.ad; canli.textContent = 'Terminal: ' + p.metin; window.dispatchEvent(new CustomEvent('maestro-terminal', { detail: { acik: true, durum: p.ad } })); }
    return p;
  }
  function yenidenBaglan() { S.servis = 'bilinmiyor'; cerceveKur(); izle(); yokla(); }
  yenidenD.addEventListener('click', yenidenBaglan);
  ortuYeniden.addEventListener('click', yenidenBaglan);

  // ---------- aç / kapat ----------
  const baglantilar = () => [...document.querySelectorAll('a[href="/terminal/"]')].filter((a) => !pencere.contains(a));
  function ac() {
    for (const d of document.querySelectorAll('dialog[open]')) { try { d.close(); } catch { /* kapanmadı */ } }   // kipsel pencere (Ayarlar) terminalin üstünde kalmasın
    if (S.acik) { odakVer(); return; }
    S.acik = true; S.servis = 'bilinmiyor'; S.durumAd = ''; onay.hidden = true;
    pencere.hidden = false; yerlestir(); tusSatiri(); klavyeyeUy();
    cerceveKur(); izle(); yokla();
    clearInterval(S.izleT); clearInterval(S.yoklamaT);
    S.izleT = setInterval(izle, 1000); S.yoklamaT = setInterval(() => { if (!document.hidden) yokla(); }, 6000);
    for (const a of baglantilar()) a.setAttribute('aria-expanded', 'true');
    if (location.hash !== '#terminal') history.replaceState(null, '', location.pathname + location.search + '#terminal');
    odakVer();
  }
  function kapat(zorla) {
    if (!S.acik) return;
    if (!zorla && pencereDurumu(cerceveHali(), S.servis).oturumAcik) { onay.hidden = false; onayKapat.focus(); return; }   // oturum açık: açık onay
    S.acik = false; S.odakta = false; clearInterval(S.izleT); clearInterval(S.yoklamaT);
    pencere.hidden = true; onay.hidden = true; delete pencere.dataset.odak; delete pencere.dataset.gk; ctrlAyarla(false);
    if (cerceve) { cerceve.remove(); cerceve = null; }     // WebSocket kapanır; tmux oturumu cihazda sürer
    for (const a of baglantilar()) a.removeAttribute('aria-expanded');
    if (location.hash === '#terminal') history.replaceState(null, '', location.pathname + location.search);
    window.dispatchEvent(new CustomEvent('maestro-terminal', { detail: { acik: false, durum: 'kapandi' } }));
    const b = document.querySelector('header a.kisayol[href="/terminal/"]'); if (b) try { b.focus({ preventScroll: true }); } catch { /* odak alınamadı */ }
  }
  kapatD.addEventListener('click', () => kapat(false));
  onayKapat.addEventListener('click', () => kapat(true));
  onayVaz.addEventListener('click', () => { onay.hidden = true; odakVer(); });

  // Bağlantılar (başlık, Ayarlar → Cihazlar): düz tık pencerede açar; Ctrl / orta tık / "yeni sekmede aç" tarayıcıya kalır.
  document.addEventListener('click', (e) => {
    const a = e.target && e.target.closest ? e.target.closest('a[href]') : null;
    if (!a || pencere.contains(a) || !terminalBaglantisi(a.getAttribute('href'), { ctrlKey: e.ctrlKey, metaKey: e.metaKey, shiftKey: e.shiftKey, altKey: e.altKey, button: e.button, hedef: a.target })) return;
    e.preventDefault(); ac();
  });

  // ---------- odak ve tuşlar ----------
  // Pencere çubuğundaki tuş vuruşları konsolun kısayollarına (Esc ile pencere / çekmece kapatma …) sızmaz. Esc terminali kapatmaz;
  // yalnız açık kapatma onayını geri alır.
  pencere.addEventListener('keydown', (e) => {
    e.stopPropagation();
    if (e.key === 'Escape') { e.preventDefault(); if (!onay.hidden) { onay.hidden = true; } odakVer(); }
  });
  pencere.addEventListener('pointerdown', (e) => { pencere.dataset.odak = '1'; if (!e.target.closest('.tm-d, .tm-btn, .tm-tus, a, button')) S.odakta = true; }, true);
  // Kullanıcının konsola kendi dokunuşu / tuşu: odak bilerek konsola geçti.
  const disDokunus = (e) => { if (S.acik && !pencere.contains(e.target)) { S.sonDokunus = performance.now(); S.odakta = false; delete pencere.dataset.odak; } };
  document.addEventListener('pointerdown', disDokunus, true);
  document.addEventListener('keydown', (e) => { if (S.acik && !pencere.contains(e.target)) S.sonDokunus = performance.now(); }, true);
  window.addEventListener('blur', () => { if (S.acik && cerceve && document.activeElement === cerceve) { S.odakta = true; pencere.dataset.odak = '1'; } });
  // Terminal odaktayken konsol kodu odağı kendiliğinden başka yere taşırsa (kullanıcı dokunuşu yokken) terminale geri ver.
  document.addEventListener('focusin', (e) => {
    if (!S.acik || !S.odakta || pencere.contains(e.target) || e.target === cerceve) return;
    if (performance.now() - S.sonDokunus < 900 || document.querySelector('dialog[open]')) { S.odakta = false; delete pencere.dataset.odak; return; }
    setTimeout(() => { if (S.acik && S.odakta) odakVer(); }, 0);
  }, true);

  window.addEventListener('hashchange', () => { if (location.hash === '#terminal') ac(); });
  window.maestroTerminal = { ac, kapat, yenidenBaglan, tus: tusBas, durum: () => ({ acik: S.acik, cerceve: S.cerceve, servis: S.servis, durum: S.durumAd, ctrl: S.ctrl, odakta: S.odakta, tuslar: !tuslar.hidden, yer: yerlesim(S.kayit, ekran()) }) };
  if (location.hash === '#terminal') ac();
}
if (typeof document !== 'undefined' && typeof window !== 'undefined' && document.body && document.documentElement.dataset.masa !== '1') kur();
