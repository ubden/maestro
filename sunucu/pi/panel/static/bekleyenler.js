// bekleyenler.js — "Bekleyenler" şeridi ve sohbet kartı (etkileşimli sohbet 4. aşama; 2026-12-14).
// Veri panelin MODELSİZ özetidir (gorev_panel.bekleyenler_ozeti); olaylar konsol.js'ten 'maestro-gorev'
// CustomEvent'iyle gelir (masa penceresinde hiç gelmez):
//   {t: 'gorev_liste', bekleyenler: özet, baglanti}      baglanti: true yalnız konsol bağlanınca (kartın tetiği); toplu yenileme değil
//   {t: 'bekleyenler', ...özet, baslik, yayin?: true}    imza değişince; yayin: `maestro-gorev bekleyenler --yayinla` (başlıklı kart)
// özet = {imza (16 hane), toplam, oneri, metin, onay: {yerel, posta, ortak, ortak_hata, ortak_kapali?}, devir, gorev: {girdi, inceleme, oneri}, okunamadi,
//   satirlar: [{tur: yerel|posta|ortak|devir|gorev, id, metin, durum?}]}. Satır metinleri dış kaynaklıdır (konu, ajan adı): yalnız
//   textContent; özniteliğe ve adrese girmez. Bağlantılar sabit rotalardır (#onaylar/onay, #onaylar/devir, #gorev/G-n).
// Yerleşim: Görevler panelinin üstünde her zaman sayı şeridi (rozet gorevler.js'te, aynı olaydan). Sohbette TEK kart, yerinde güncellenir;
//   yalnız konsol bağlanınca ya da 30 dk gizli kaldıktan sonra görünür olunca, toplam > 0 ve imza bu tarayıcıda son görülenden (localStorage)
//   farklıysa çıkar. "Gizle" imza değişene dek saklar; sıfıra inince kart kendiliğinden kalkar. Bildirim, ses yok.
// Satır düğmeleri: önerilen görev Başlat (POST /api/gorevler/G-n/soz {eylem: baslat}: gorevler.js'in etiketli söz yolu) / Gizle (modelsiz
//   işaret /gizle); incelemeye hazır görev "İncelemeyi kapat" (modelsiz /kapat). Kapı gorevler.js ile aynı (X-Maestro-Posta: 1, aynı kaynak).
// Masa kipinde ve televizyonda çizilmez. Bu dosya hiçbir modülü içe almaz; stilini kendi ekler.
const MASA = typeof document !== 'undefined' && !!document.documentElement && document.documentElement.dataset.masa === '1';
const KIMLIK = /^G-[1-9][0-9]{0,8}$/;
const ORTAK_NO = /^O-[1-9][0-9]{0,11}$/;
const DEVIR = /^[A-Z][A-Z0-9]{1,9}-[0-9]{1,7}$/;
const POSTA_TID = /^t_[0-9a-f]{10}$/;
const IMZA = /^[0-9a-f]{16}$/;
export const ANAHTAR = 'maestro.bekleyenler.imza';
export const SURE = { gizli: 30 * 60 * 1000, ertele: 30000, istek: 15000 };   // ms: gizli kalma eşiği; Ortak'ı bekleme; POST zaman aşımı
const has = (o, a) => !!o && typeof o === 'object' && Object.prototype.hasOwnProperty.call(o, a);
const metin = (x) => (typeof x === 'string' ? x : x == null ? '' : String(x));
const dizi = (x) => (Array.isArray(x) ? x : []);
const sayi = (x) => (Number.isInteger(x) && x >= 0 ? x : 0);
const nesne = (x) => (x && typeof x === 'object' && !Array.isArray(x) ? x : {});

// ====================================================================================================== saf kısım (DOM yok)
// BK-SAF-BAS (node'da sınanır: sunucu/posta/bekleyenler_sayfa.test.mjs)
export const KAYNAK_AD = { yerel: 'Onay kartları', posta: 'Posta önizlemeleri', ortak: 'Ortak onayları', devir: 'Devirler', gorev: 'Görevler' };
export const SATIR_AD = { yerel: 'Onay kartı', posta: 'Posta', ortak: 'Ortak onayı', devir: 'Devir', girdi: 'Girdi bekliyor', inceleme: 'İncelemeye hazır', oneri: 'Önerilen' };
export const EYLEM = {
  baslat: { yazi: 'Başlat', uc: 'soz', ipucu: 'Maestro bu öneriyi başlatır' },
  gizle: { yazi: 'Gizle', uc: 'gizle', ipucu: 'Öneri kapanır; Maestro\'ya söz gitmez' },
  kapat: { yazi: 'İncelemeyi kapat', uc: 'kapat', ipucu: 'Gördüm: görev biter; Maestro\'ya yalnız sonraki turda kısa not gider' },
};
export function gecerli(o) { return !!o && typeof o === 'object' && IMZA.test(metin(o.imza)) && Number.isInteger(o.toplam) && o.toplam >= 0; }
export function sayilar(o) {
  const on = nesne(o && o.onay), g = nesne(o && o.gorev);
  return { yerel: sayi(on.yerel), posta: sayi(on.posta), ortak: sayi(on.ortak), onay: sayi(on.yerel) + sayi(on.posta) + sayi(on.ortak), devir: sayi(o && o.devir),
    gorev: dizi(g.girdi).length + dizi(g.inceleme).length, girdi: dizi(g.girdi).length, inceleme: dizi(g.inceleme).length, oneri: sayi(o && o.oneri),
    toplam: sayi(o && o.toplam), ortakHata: metin(on.ortak_hata), okunamadi: dizi(o && o.okunamadi).filter((x) => has(KAYNAK_AD, x)) };
}
function okunamadiYazi(ad, s) { return KAYNAK_AD[ad] + (ad === 'ortak' && s.ortakHata === 'bekleniyor' ? ' okunuyor' : ' okunamadı'); }
export function parcalar(o) {                        // şerit: [{yazi, rota, uyari}]; rota sabit adres ya da ''
  const s = sayilar(o), l = [];
  if (s.onay) l.push({ yazi: s.onay + ' onay', rota: s.ortak ? '#onaylar/onay' : '' });
  if (s.devir) l.push({ yazi: s.devir + ' devir', rota: '#onaylar/devir' });
  if (s.gorev) l.push({ yazi: s.gorev + ' görev', rota: '#gorev' });
  if (s.oneri) l.push({ yazi: s.oneri + ' öneri', rota: '#gorev' });
  for (const ad of s.okunamadi) l.push({ yazi: okunamadiYazi(ad, s), rota: '', uyari: true });
  return l;
}
export function kartGerek(o, gorulen) { return gecerli(o) && o.toplam > 0 && metin(o.imza) !== metin(gorulen); }
export function satirTuru(x) { return x && x.tur === 'gorev' ? (has(SATIR_AD, x.durum) && ['girdi', 'inceleme', 'oneri'].includes(x.durum) ? x.durum : '') : (x && has(KAYNAK_AD, x.tur) && x.tur !== 'gorev' ? x.tur : ''); }
export function satirBag(x) {                        // satırın sabit rotası; kimlik kalıba uymuyorsa bağlantı yok
  const id = metin(x && x.id), t = satirTuru(x);
  if (t === 'ortak' && ORTAK_NO.test(id)) return '#onaylar/onay';
  if (t === 'devir' && DEVIR.test(id)) return '#onaylar/devir';
  if (['girdi', 'inceleme', 'oneri'].includes(t) && KIMLIK.test(id)) return '#gorev/' + id;
  return '';
}
export function satirEylemleri(x) {
  const t = satirTuru(x);
  if (!KIMLIK.test(metin(x && x.id))) return [];
  return t === 'oneri' ? ['baslat', 'gizle'] : t === 'inceleme' ? ['kapat'] : [];
}
export function istekGovdesi(ad, s = {}) {           // Başlat: yalnız eylemin adı ve bağlantı / ses seçimi (cümleyi panel kurar); işaretler boş gövde
  if (ad !== 'baslat') return {};
  const g = { eylem: 'baslat', b: /^([0-9a-f]{12})?$/.test(metin(s.b)) ? metin(s.b) : '', sesli: s.sesli === true };
  if (g.sesli && /^[A-Za-z0-9_.-]{1,64}$/.test(metin(s.tts))) g.tts_model = s.tts;
  return g;
}
export function sonucYazi(ad, durum) {               // durum: HTTP kodu, 0 ağ / zaman aşımı
  if (durum >= 200 && durum < 300) return { yazi: ad === 'baslat' ? 'İletildi; Maestro sırası gelince başlar' : 'Tamam', hata: false };
  if (durum === 403) return { yazi: 'Bu tarayıcıdan gönderilemedi (doğrulama yok); Görevler panelinden deneyin.', hata: true };
  if (durum === 409) return { yazi: 'Görevin durumu değişmiş ya da aynı istek az önce gitti.', hata: true };
  if (durum === 429) return { yazi: 'Maestro meşgul (kuyruk dolu); birazdan yeniden deneyin.', hata: true };
  return { yazi: durum ? 'Yapılamadı (HTTP ' + durum + ')' : 'Bağlantı kurulamadı; yeniden deneyin.', hata: true };
}
// BK-SAF-SON

// ====================================================================================================== sayfa (tarayıcı)
const D = { ozet: null, kart: null, kartAcik: false, gizlendi: false, baslik: '', gizliAn: 0, ertele: 0, gorulen: '', istek: new Set(), ileti: new Map() };
let SERIT = null;
const $ = (id) => (typeof document !== 'undefined' ? document.getElementById(id) : null);
function el(ad, sinif, yazi) { const e = document.createElement(ad); if (sinif) e.className = sinif; if (yazi != null) e.textContent = yazi; return e; }
function dugme(yazi, sinif, odak, fn) {
  const b = el('button', sinif, yazi);
  b.type = 'button';
  if (odak) b.dataset.odak = odak;
  b.addEventListener('click', (e) => { if (b.disabled) return; fn(e); });
  return b;
}
function git(rota) {                                 // açık pencere modülü varsa doğrudan (adres zaten aynıysa da açılır); yoksa adres
  try {
    const o = /^#onaylar\/(onay|devir)$/.exec(rota), g = /^#gorev(?:\/(G-[1-9][0-9]{0,8}))?$/.exec(rota);
    if (o && window.maestroOnaylar && typeof window.maestroOnaylar.ac === 'function') { window.maestroOnaylar.ac(o[1]); return true; }
    if (g && window.maestroGorevler && typeof window.maestroGorevler.ac === 'function') { window.maestroGorevler.ac(g[1] || ''); return true; }
  } catch { /* adres yedeği */ }
  return false;
}
function baglanti(yazi, rota, sinif, odak) {
  const a = el('a', sinif, yazi);
  a.href = rota;
  if (odak) a.dataset.odak = odak;
  a.addEventListener('click', (e) => { if (git(rota) && e && typeof e.preventDefault === 'function') e.preventDefault(); });
  return a;
}
function gorulenOku() { try { const v = window.localStorage.getItem(ANAHTAR); return v == null ? D.gorulen : metin(v); } catch { return D.gorulen; } }
function gorulenYaz(v) { D.gorulen = metin(v); try { window.localStorage.setItem(ANAHTAR, D.gorulen); } catch { /* özel kip: yalnız bu sayfa */ } }

// ---------------------------------------------------------------------------------------------------- şerit
function seritCiz() {
  if (!SERIT) return;
  const o = D.ozet;
  SERIT.hidden = !o;
  if (!o) return;
  const l = parcalar(o).map((p, i) => (p.rota ? baglanti(p.yazi, p.rota, 'bk-parca', 's:' + i) : el('span', 'bk-parca' + (p.uyari ? ' uyari' : ''), p.yazi)));
  SERIT.replaceChildren(el('span', 'bk-serit-ad', 'Bekleyenler'), ...(l.length ? l : [el('span', 'bk-yok', 'Bekleyen yok')]));
  SERIT.title = 'Bekleyenler: ' + metin(o.metin);
}

// ---------------------------------------------------------------------------------------------------- kart
function satirCiz(x, ul) {
  const t = satirTuru(x), id = metin(x.id), li = el('li', 'bk-satir');
  li.dataset.tur = t;
  li.append(el('span', 'bk-tur', SATIR_AD[t]));
  if (ORTAK_NO.test(id) || KIMLIK.test(id) || (t === 'devir' && DEVIR.test(id))) li.append(el('span', 'bk-no', id));
  li.append(el('span', 'bk-metin', metin(x.metin)));
  const rota = satirBag(x), ara = el('span', 'bk-eylemler');
  if (rota) ara.append(baglanti('Aç', rota, 'bk-ac', 'a:' + t + ':' + id));
  const p = typeof window !== 'undefined' ? window.maestroPosta : null;
  if (t === 'posta' && POSTA_TID.test(id) && p && typeof p.odakla === 'function') ara.append(dugme('Önizleme', 'bk-ac', 'p:' + id, () => p.odakla(id)));
  for (const ad of satirEylemleri(x)) {
    const b = dugme(EYLEM[ad].yazi, 'bk-eylem' + (ad === 'baslat' ? ' ana' : ''), 'e:' + id + ':' + ad, () => eylem(id, ad));
    b.dataset.eylem = ad; b.title = EYLEM[ad].ipucu; b.setAttribute('aria-label', id + ': ' + EYLEM[ad].yazi);
    if (D.istek.has(id)) b.disabled = true;
    ara.append(b);
  }
  if (ara.childNodes.length) li.append(ara);
  const m = D.ileti.get(id);
  if (m) { const s = el('div', 'bk-ileti' + (m.hata ? ' hata' : ''), m.yazi); s.setAttribute('role', 'status'); li.append(s); }
  ul.append(li);
}
function kartCiz() {
  const k = D.kart, o = D.ozet;
  if (!k || !o) return;
  const a = typeof document !== 'undefined' ? document.activeElement : null;
  let odak = '';
  for (let d = a; d && !odak; d = d.parentNode) if (d === k) odak = a.dataset && a.dataset.odak ? a.dataset.odak : '';
  const bas = el('div', 'bk-bas');
  const gizle = dugme('Gizle', 'bk-gizle', 'gizle', gizleBas);
  gizle.title = 'Bu küme değişene dek gizle'; gizle.setAttribute('aria-label', 'Bekleyenler kartını gizle');
  bas.append(el('span', 'bk-baslik', D.baslik || 'Bekleyenler'), el('span', 'bk-ozet', metin(o.metin)), gizle);
  const ul = el('ul', 'bk-satirlar'), s = sayilar(o), gorulen = {};
  const satirlar = dizi(o.satirlar).filter((x) => x && typeof x === 'object' && satirTuru(x));
  for (const x of satirlar) { satirCiz(x, ul); gorulen[satirTuru(x)] = (gorulen[satirTuru(x)] || 0) + 1; }
  for (const [t, n, rota] of [['yerel', s.yerel, ''], ['posta', s.posta, ''], ['ortak', s.ortak, '#onaylar/onay'], ['devir', s.devir, '#onaylar/devir'],
    ['girdi', s.girdi, '#gorev'], ['inceleme', s.inceleme, '#gorev'], ['oneri', s.oneri, '#gorev']]) {
    const fazla = n - (gorulen[t] || 0);
    if (fazla <= 0) continue;
    const li = el('li', 'bk-satir bk-fazla'), yazi = '+' + fazla + ' ' + SATIR_AD[t].toLocaleLowerCase('tr-TR');
    li.append(rota ? baglanti(yazi, rota, 'bk-ac', 'f:' + t) : el('span', 'bk-metin', yazi));
    ul.append(li);
  }
  for (const ad of s.okunamadi) { const li = el('li', 'bk-satir bk-uyari', okunamadiYazi(ad, s)); li.setAttribute('role', 'status'); ul.append(li); }
  k.replaceChildren(bas, ul);
  if (odak) {                                        // yerinde güncelleme odağı kaybettirmez (düğmenin kararlı data-odak anahtarı)
    const bul = (d) => { for (const c of d.children || []) { if (c.dataset && c.dataset.odak === odak) return c; const r = bul(c); if (r) return r; } return null; };
    const h = bul(k);
    if (h && typeof h.focus === 'function') { try { h.focus(); } catch { /* */ } }
  }
}
function kartGoster() {
  const akis = $('akis');
  if (!akis || !D.ozet) return false;
  const yeni = !D.kart || !D.kart.isConnected;
  if (yeni) { D.kart = el('div', 'bk-kart'); D.kart.setAttribute('role', 'group'); D.kart.setAttribute('aria-label', 'Bekleyenler'); }
  kartCiz();
  if (yeni) {
    akis.append(D.kart);
    if (akis.dataset.gecmisOkunuyor !== '1') akis.scrollTop = akis.scrollHeight;
  }
  D.kartAcik = true; D.gizlendi = false;
  gorulenYaz(D.ozet.imza);
  return true;
}
function kartKaldir() { if (D.kart) D.kart.remove(); D.kart = null; D.kartAcik = false; }
function gizleBas() { if (D.ozet) gorulenYaz(D.ozet.imza); kartKaldir(); D.gizlendi = true; }
function kartta() { return !!(D.kart && D.kart.isConnected); }
function tetikle() { if (!kartta() && kartGerek(D.ozet, gorulenOku())) { D.baslik = ''; kartGoster(); } }

// ---------------------------------------------------------------------------------------------------- satır düğmeleri
async function eylem(id, ad) {
  if (!KIMLIK.test(id) || !has(EYLEM, ad) || D.istek.has(id)) return;
  D.istek.add(id); D.ileti.set(id, { yazi: 'İşleniyor…', hata: false });
  kartCiz();
  let durum = 0;
  const ab = typeof AbortController === 'function' ? new AbortController() : null, za = ab ? setTimeout(() => ab.abort(), SURE.istek) : null;
  try {
    const e = $('sesliYanit'), t = $('aTts'), w = window.maestroEkart;
    const govde = istekGovdesi(ad, { b: w && typeof w.bid === 'function' ? w.bid() : '', sesli: !!(e && e.checked === true), tts: t ? t.value : '' });
    const r = await fetch('/api/gorevler/' + id + '/' + EYLEM[ad].uc, { method: 'POST', credentials: 'same-origin', cache: 'no-store',
      headers: { 'Content-Type': 'application/json', 'X-Maestro-Posta': '1' }, body: JSON.stringify(govde), signal: ab ? ab.signal : undefined });
    durum = r && Number.isInteger(r.status) ? r.status : 0;
  } catch { durum = 0; } finally { clearTimeout(za); }
  D.istek.delete(id); D.ileti.set(id, sonucYazi(ad, durum));
  kartCiz();
}

// ---------------------------------------------------------------------------------------------------- olaylar
function al(o, tetik) {
  if (!gecerli(o)) return;
  D.ozet = o;
  const idler = new Set(dizi(o.satirlar).map((x) => metin(x && x.id)));
  for (const id of [...D.ileti.keys()]) if (!idler.has(id) && !D.istek.has(id)) D.ileti.delete(id);   // kalkan satırın iletisi kalmaz
  seritCiz();
  const s = sayilar(o);
  if (tetik === 'yayin') {                           // açık istek (sabah rutini): başlıklı kart; imza ve "Gizle" beklenmez, tek kart yerinde
    D.baslik = metin(o.baslik).slice(0, 40) || 'Bekleyenler';
    if (s.toplam + s.oneri > 0) kartGoster(); else kartKaldir();
    return;
  }
  if (kartta()) {                                    // görünen kart yerinde güncellenir; sıfıra inince kalkar
    if (s.toplam > 0 || (D.baslik && s.oneri > 0)) { kartCiz(); gorulenYaz(o.imza); } else kartKaldir();
    return;
  }
  if (tetik === 'baglanti') {
    if (D.kartAcik && !D.gizlendi && s.toplam > 0) { kartGoster(); return; }   // yeniden bağlanma: görünen kart geçmişle silindi
    D.kartAcik = false;
    tetikle();
    D.ertele = !kartta() && s.ortakHata === 'bekleniyor' ? Date.now() : 0;      // Ortak henüz okunmadı: ilk olayda bir daha bakılır
  } else if (D.ertele && Date.now() - D.ertele < SURE.ertele) { D.ertele = 0; tetikle(); }
}
export function isle(o) {
  if (!o || typeof o !== 'object' || MASA || typeof document === 'undefined') return;
  if (o.t === 'gorev_liste') al(o.bekleyenler, o.baglanti === true ? 'baglanti' : 'olay');
  else if (o.t === 'bekleyenler') al(o, o.yayin === true ? 'yayin' : 'olay');
}
function gorunurluk() {                              // 30 dk gizli kalan sekme görünür olunca: bağlanmış gibi bakılır (imza kuralı aynen)
  if (document.hidden) { D.gizliAn = Date.now(); return; }
  const an = D.gizliAn;
  D.gizliAn = 0;
  if (an && Date.now() - an >= SURE.gizli) tetikle();
}

// ---------------------------------------------------------------------------------------------------- kurulum
const STIL = `
.bk-serit{flex:none;display:flex;align-items:center;flex-wrap:wrap;gap:var(--a-1) var(--a-3);min-height:32px;padding:var(--a-1) var(--a-3);border:1px solid var(--cizgi);
  border-radius:var(--r-3);background:var(--yuzey-1);font-size:var(--fs-2);color:var(--metin-2)}
.bk-serit[hidden],.bk-kart [hidden]{display:none!important}
.bk-serit-ad{font:600 var(--fs-1)/1.2 var(--yazi-ust);letter-spacing:var(--harf-etiket);text-transform:uppercase;color:var(--metin-2)}
.bk-parca{color:var(--uyari);text-decoration:none;font-weight:600}
a.bk-parca:hover{text-decoration:underline}
.bk-parca.uyari{color:var(--hata);font-weight:500}
.bk-yok{color:var(--metin-3)}
.bk-kart{align-self:stretch;border:1px solid var(--cizgi-2);border-left:3px solid var(--uyari);border-radius:var(--r-3);background:var(--yuzey-2);padding:var(--a-3);margin:var(--a-2) 0;color:var(--metin);font:var(--fs-3)/1.5 var(--yazi-govde);max-width:100%;overflow-wrap:anywhere}
.bk-bas{display:flex;align-items:center;flex-wrap:wrap;gap:var(--a-2)}
.bk-baslik{font:600 var(--fs-3) var(--yazi-ust);color:var(--uyari)}
.bk-ozet{color:var(--metin-2);font-size:var(--fs-2)}
.bk-gizle{margin-left:auto}
.bk-satirlar{list-style:none;margin:var(--a-2) 0 0;padding:0;display:flex;flex-direction:column;gap:var(--a-1)}
.bk-satir{display:flex;flex-wrap:wrap;align-items:baseline;gap:0 var(--a-2);font-size:var(--fs-2)}
.bk-tur{font:600 10px/1.5 var(--yazi-ust);letter-spacing:var(--harf-etiket);text-transform:uppercase;color:var(--metin-3)}
.bk-satir[data-tur=girdi] .bk-tur,.bk-satir[data-tur=inceleme] .bk-tur{color:var(--uyari)}
.bk-no{font-family:var(--yazi-mono);color:var(--metin-3)}
.bk-metin{min-width:0;flex:1 1 12em;color:var(--metin)}
.bk-eylemler{display:inline-flex;flex-wrap:wrap;gap:var(--a-1)}
.bk-ac{color:var(--vurgu)}
.bk-uyari{color:var(--hata)}
.bk-ileti{flex-basis:100%;color:var(--metin-2)}
.bk-ileti.hata{color:var(--hata)}
.bk-kart button{font:inherit;color:var(--metin);cursor:pointer;min-height:var(--dokunma);padding:0 var(--a-2);border:1px solid var(--cizgi-2);border-radius:var(--r-2);background:var(--yuzey-1)}
.bk-kart button.ana{border-color:var(--vurgu-orta);background:var(--vurgu-zayif)}
.bk-kart button:disabled{cursor:default;opacity:.5}
.bk-kart button.bk-ac{border:0;background:none;padding:0}
.bk-kart button:focus-visible,.bk-kart a:focus-visible,.bk-serit a:focus-visible{outline:2px solid var(--vurgu);outline-offset:2px}
@media (max-width:720px){.bk-kart button{min-height:44px}}
`;
function kur() {
  const stil = el('style');
  stil.textContent = STIL;
  document.head.append(stil);
  const hedef = $('gorevler') || $('gorevYuva') || $('ajanlar');
  if (hedef && hedef.parentNode) {
    SERIT = el('div', 'bk-serit'); SERIT.id = 'bekleyenlerSerit'; SERIT.hidden = true;
    SERIT.setAttribute('role', 'group'); SERIT.setAttribute('aria-label', 'Bekleyenler');
    hedef.parentNode.insertBefore(SERIT, hedef);
  }
  window.addEventListener('maestro-gorev', (e) => { try { isle(e.detail); } catch (h) { console.warn('bekleyenler:', h); } });
  if (typeof document.addEventListener === 'function') document.addEventListener('visibilitychange', gorunurluk);
}

if (!MASA && typeof document !== 'undefined' && typeof window !== 'undefined') kur();
