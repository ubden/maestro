// gor-posta.js — Kütüphane "posta" görünümü (tembel modül): e-posta iletisi (.eml; RFC 5322 / MIME), salt okunur.
// Servis ayrıştırılmış ileti JSON'u vermediği için (0.5.0: yalnız ham kaynak) ileti TARAYICIDA, tutucu bir ayrıştırıcıyla okunur:
// başlıklar (Kimden, Kime, Bilgi, Tarih, Konu), gövde (önce düz metin), ek listesi. Güvenlik:
//   · ham içerik HİÇBİR yerde innerHTML ile basılmaz; başlıklar ve düz gövde metin düğümüdür
//   · HTML gövde yalnız istenirse, sandbox'ı BOŞ (betik yok, kaynak opak) bir çerçevede ve uzak içerik kapalı CSP ile (default-src 'none';
//     görsel yalnız data:) gösterilir; bağlantılar tıklanamaz (çerçeve gezinemez); düz gövdesi olmayan iletide HTML'in etiketleri atılarak metin çıkarılır
//   · ekler bellekteki baytlardan, uzantısına göre üst düzey görüntüleyicilerle açılır (görsel, PDF, metin, iç içe .eml; en çok 3 düzey);
//     ekin bildirdiği içerik türüne güvenilmez (tür tablodan gelir), HTML / SVG / JS eki çalıştırılmaz
// Sınırlar: ileti 25 MB, 200 parça, 12 iç içe düzey.
export const AZAMI_BAYT = 25 * 1024 * 1024, AZAMI_PARCA = 200, AZAMI_DERINLIK = 12, AZAMI_IC = 3;
// Baytlar → "ikili dize" (her karakter bir bayt, 0–255). TextDecoder('latin1') KULLANILMAZ: WHATWG kodlama standardında "latin1" etiketi
// windows-1252'dir ve 0x80–0x9F baytlarını başka karakterlere çevirir (0x9F → U+0178); 8bit / ikili aktarılan UTF-8 gövdede ğ, ş, Ğ, Ş, Ü, Ö, Ç
// bozuluyordu (canlı bulgu, 2026-12-10).
export function ikiliDize(b) { let s = ''; for (let i = 0; i < b.length; i += 8192) s += String.fromCharCode.apply(null, b.subarray(i, i + 8192)); return s; }
const cozucu = (ad) => { try { return new TextDecoder(String(ad || 'utf-8').trim().toLowerCase().replace(/^(us-ascii|ascii)$/, 'utf-8').replace(/^iso-8859-9$/, 'windows-1254'), { fatal: false }); } catch { return new TextDecoder('utf-8', { fatal: false }); } };
const bayt = (s) => { const b = new Uint8Array(s.length); for (let i = 0; i < s.length; i++) b[i] = s.charCodeAt(i) & 255; return b; };   // "ikili dize" (latin1) → baytlar
export function b64Coz(s) {                              // base64 → baytlar (bozuk karakterler atılır); çözülemezse boş
  try { const t = atob(String(s).replace(/[^A-Za-z0-9+/]/g, '')); return bayt(t); } catch { return new Uint8Array(0); }
}
export function qpCoz(s, baslik) {                       // quoted-printable (başlıkta "_" boşluktur) → baytlar
  let t = String(s); if (baslik) t = t.replace(/_/g, ' '); else t = t.replace(/=\r?\n/g, '');
  return bayt(t.replace(/=([0-9A-Fa-f]{2})/g, (_, x) => String.fromCharCode(parseInt(x, 16))));
}
export function baslikCoz(v) {                           // RFC 2047 "=?utf-8?B?…?=" sözcükleri → metin; komşu kodlu sözcükler arasındaki boşluk atılır
  return String(v == null ? '' : v).replace(/(=\?[^?\s]+\?[bBqQ]\?[^?\s]*\?=)\s+(?==\?[^?\s]+\?[bBqQ]\?)/g, '$1')
    .replace(/=\?([^?\s]+)\?([bBqQ])\?([^?\s]*)\?=/g, (_, kume, tur, veri) => cozucu(kume.split('*')[0]).decode(/b/i.test(tur) ? b64Coz(veri) : qpCoz(veri, true)))
    .replace(/[\x00-\x08\x0b-\x1f\x7f]/g, ' ').replace(/\s+/g, ' ').trim().slice(0, 2000);
}
export function basliklar(metin) {                       // başlık bloğu (ikili dize) → {ad (küçük harf): [değer…]}; katlanmış satırlar birleştirilir
  const c = {}, satirlar = String(metin).split(/\r?\n/), l = [];
  for (const s of satirlar) { if (/^[ \t]/.test(s) && l.length) l[l.length - 1] += ' ' + s.trim(); else l.push(s); }
  for (const s of l.slice(0, 400)) { const i = s.indexOf(':'); if (i <= 0) continue; const ad = s.slice(0, i).trim().toLowerCase(); if (!/^[a-z0-9-]{1,60}$/.test(ad)) continue; (c[ad] = c[ad] || []).push(s.slice(i + 1).trim()); }
  return c;
}
export function parametreler(v) {                        // 'text/plain; charset="utf-8"; name*=UTF-8''ad%20.pdf' → {deger: 'text/plain', charset: 'utf-8', name: 'ad .pdf'}
  const p = String(v || '').split(';'), c = { deger: p[0].trim().toLowerCase() };
  for (const x of p.slice(1)) {
    const i = x.indexOf('='); if (i < 0) continue;
    let ad = x.slice(0, i).trim().toLowerCase(), d = x.slice(i + 1).trim().replace(/^"(.*)"$/, '$1');
    if (ad.endsWith('*')) { ad = ad.slice(0, -1); const m = /^([^']*)'[^']*'(.*)$/.exec(d); try { d = m ? cozucu(m[1] || 'utf-8').decode(bayt(unescape(m[2]))) : decodeURIComponent(d); } catch { /* olduğu gibi */ } }
    else d = baslikCoz(d);
    ad = ad.replace(/\*\d+$/, '');                       // name*0, name*1: parçalı parametre (sırayla eklenir)
    if (/^[a-z0-9-]{1,30}$/.test(ad)) c[ad] = (c[ad] && ad !== 'deger' ? c[ad] : '') + d;
  }
  return c;
}
function govdeCoz(govde, kodlama) {                      // aktarım kodlaması → baytlar
  const k = String(kodlama || '').trim().toLowerCase();
  return k === 'base64' ? b64Coz(govde) : k === 'quoted-printable' ? qpCoz(govde, false) : bayt(govde);
}
// Ham ileti (Uint8Array | ikili dize) → {basliklar: {kimden, kime, bilgi, yanit, tarih, konu}, metin, html, ekler: [{ad, tur, boyut, bayt, satirIci}], parca, kesik}
export function ileti(ham, derinlik = 0) {
  const s = typeof ham === 'string' ? ham : ikiliDize(ham.subarray(0, AZAMI_BAYT));
  const c = { basliklar: {}, metin: '', html: '', ekler: [], parca: 0, kesik: typeof ham !== 'string' && ham.length > AZAMI_BAYT };
  const yuru = (blok, d) => {
    if (c.parca >= AZAMI_PARCA || d > AZAMI_DERINLIK) { c.kesik = true; return; }
    c.parca++;
    const m = /\r?\n\r?\n/.exec(blok), bas = basliklar(m ? blok.slice(0, m.index) : blok), govde = m ? blok.slice(m.index + m[0].length) : '';
    const tur = parametreler((bas['content-type'] || ['text/plain'])[0]), yer = parametreler((bas['content-disposition'] || [''])[0]);
    if (d === 0) {
      const ham8 = (v) => { if (!/[\x80-\xff]/.test(v) || /[^\x00-\xff]/.test(v)) return v; try { return new TextDecoder('utf-8', { fatal: true }).decode(bayt(v)); } catch { return cozucu('windows-1254').decode(bayt(v)); } };   // kodlanmamış 8 bitlik başlık
      const al = (ad) => baslikCoz(ham8((bas[ad] || []).join(', ')));
      c.basliklar = { kimden: al('from'), kime: al('to'), bilgi: al('cc'), yanit: al('reply-to'), tarih: al('date'), konu: al('subject') };
    }
    if (tur.deger.startsWith('multipart/') && tur.boundary) {
      const sinir = '--' + tur.boundary, p = govde.split(new RegExp('(?:^|\\r?\\n)' + sinir.replace(/[.*+?^${}()|[\]\\]/g, '\\$&') + '(?:--)?[ \\t]*(?:\\r?\\n|$)'));
      for (const x of p.slice(1)) if (x.trim()) yuru(x, d + 1);
      return;
    }
    const veri = govdeCoz(govde, (bas['content-transfer-encoding'] || [''])[0]), ad = String(yer.filename || tur.name || '').replace(/[\\/\x00-\x1f]/g, '_').trim().slice(0, 200);
    const ek = yer.deger === 'attachment' || (ad && !tur.deger.startsWith('text/')) || (!tur.deger.startsWith('text/') && !tur.deger.startsWith('multipart/'));
    if (ek) { if (veri.length) c.ekler.push({ ad: ad || ('ek-' + (c.ekler.length + 1) + (tur.deger === 'message/rfc822' ? '.eml' : '')), tur: tur.deger.slice(0, 80), boyut: veri.length, bayt: veri, satirIci: yer.deger === 'inline' }); return; }
    const yazi = cozucu(tur.charset).decode(veri).replace(/\r\n?/g, '\n');
    if (tur.deger === 'text/html') { if (!c.html) c.html = yazi.slice(0, 2 * 1024 * 1024); }
    else if (!c.metin) c.metin = yazi.slice(0, 2 * 1024 * 1024);
    else c.metin += '\n\n' + yazi.slice(0, 200000);
  };
  yuru(s, derinlik);
  return c;
}
const UZ_TUR = { png: 'image/png', jpg: 'image/jpeg', jpeg: 'image/jpeg', gif: 'image/gif', webp: 'image/webp', avif: 'image/avif', bmp: 'image/bmp', pdf: 'application/pdf', mp3: 'audio/mpeg', wav: 'audio/wav', ogg: 'audio/ogg', m4a: 'audio/mp4',
  mp4: 'video/mp4', webm: 'video/webm' };
export function ekPlani(ad) {                            // ekin açılışı: {gorunum: 'gorsel' | 'pdf' | 'metin' | 'posta' | 'ses' | 'video' | '', tur: blob içerik türü}; '' = yalnız indirilir
  const u = String(ad || '').toLowerCase().split('.').pop();
  if (u === 'eml') return { gorunum: 'posta', tur: 'application/octet-stream' };
  if (u === 'pdf') return { gorunum: 'pdf', tur: 'application/pdf' };
  if (UZ_TUR[u]) return { gorunum: UZ_TUR[u].startsWith('image/') ? 'gorsel' : UZ_TUR[u].startsWith('audio/') ? 'ses' : 'video', tur: UZ_TUR[u] };
  if (/^(txt|log|md|csv|tsv|json|xml|yaml|yml|ini|html|htm|css|js|py|sql|ics|vcf|svg)$/.test(u)) return { gorunum: 'metin', tur: 'text/plain' };   // HTML / SVG / JS eki kaynak metin olarak
  return { gorunum: '', tur: 'application/octet-stream' };
}
// HTML gövdenin korumalı çerçeve belgesi: uzak içerik kapalı (yalnız gömülü data: görseli ve satır içi stil), betik / form / gezinme yok.
export function htmlBelgesi(html) {
  return '<!doctype html><html><head><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="default-src \'none\'; img-src data:; style-src \'unsafe-inline\'; font-src data:; form-action \'none\'; base-uri \'none\'">'
    + '<base target="_self"><style>html{color-scheme:light}body{margin:16px;font:14px/1.5 system-ui,sans-serif;color:#111;background:#fff;overflow-wrap:anywhere}img{max-width:100%;height:auto}a{pointer-events:none;color:#1a56db}</style></head><body>'
    + String(html) + '</body></html>';
}
const VARLIK = { amp: '&', lt: '<', gt: '>', quot: '"', apos: "'", nbsp: ' ', ouml: 'ö', uuml: 'ü', ccedil: 'ç', Ouml: 'Ö', Uuml: 'Ü', Ccedil: 'Ç', hellip: '…', ndash: '–', mdash: '—', rsquo: '’', lsquo: '‘', rdquo: '”', ldquo: '“', euro: '€' };
export function htmldenMetin(html) {                     // HTML gövdeden düz metin: etiketler ATILIR (ayrıştırıcı / DOM kullanılmaz, hiçbir şey çalışmaz); yalnız okunacak yazı kalır
  return String(html).replace(/<!--[\s\S]*?-->/g, '').replace(/<(script|style|head|template|noscript|title)\b[\s\S]*?<\/\1\s*>/gi, '')
    .replace(/<br\s*\/?>/gi, '\n').replace(/<\/(p|div|tr|li|h[1-6]|blockquote|table)\s*>/gi, '\n').replace(/<[^>]{0,2000}>/g, '')
    .replace(/&#(\d{1,7});/g, (_, n) => { try { return String.fromCodePoint(Number(n)); } catch { return ''; } }).replace(/&#x([0-9a-f]{1,6});/gi, (_, n) => { try { return String.fromCodePoint(parseInt(n, 16)); } catch { return ''; } })
    .replace(/&([A-Za-z]{2,8});/g, (m, ad) => (ad in VARLIK ? VARLIK[ad] : m))
    .replace(/[ \t\u00a0]+/g, ' ').replace(/ ?\n ?/g, '\n').replace(/\n{3,}/g, '\n\n').trim();
}

async function baytOku(url) {
  const r = await fetch(url, { credentials: 'same-origin', cache: 'no-store' });
  if (!r.ok) throw new Error(r.status === 403 ? 'Bağlantının süresi doldu; belgeyi yeniden açın.' : 'İleti okunamadı (HTTP ' + r.status + ').');
  return new Uint8Array(await r.arrayBuffer());
}

export async function ac(c) {
  const { h, simge, kok } = c;
  let bitti = false, icKapat = null; const adresler = [];
  const birak = () => { const k = icKapat; icKapat = null; if (typeof k === 'function') { try { k(); } catch { /* */ } } };
  let ham = c.kaynak.bayt || null;                       // iç içe ileti: baytlar üst iletiden gelir
  if (!ham) { try { ham = await baytOku(await c.kaynak.url()); } catch (e) { c.ileti('E-posta açılamadı', String((e && e.message) || e).slice(0, 300)); return null; } }
  if (!c.gecerli()) return null;
  let m = null;
  try { m = ileti(ham); } catch { m = null; }
  if (!m || (!m.basliklar.kimden && !m.basliklar.konu && !m.metin && !m.html)) { c.ileti('Bu dosya e-posta olarak okunamadı', 'Kaynağını "Kaynak" sekmesinden görebilir ya da dosyayı indirebilirsiniz.'); return null; }
  const b = m.basliklar, derinlik = Number(c.postaDerinlik) || 0;
  const alan = (ad, deger) => (deger ? [h('dt', null, ad), h('dd', null, deger)] : []);
  let tarih = b.tarih; const t = Date.parse(b.tarih || ''); if (Number.isFinite(t)) tarih = c.tarihSaat(new Date(t).toISOString()) || b.tarih;
  const ust = h('div', { class: 'kt-posta-ust' }, h('h4', { class: 'kt-posta-konu' }, b.konu || '(konu yok)'),
    h('dl', { class: 'kt-posta-alanlar' }, ...alan('Kimden', b.kimden), ...alan('Kime', b.kime), ...alan('Bilgi', b.bilgi), ...alan('Yanıt', b.yanit), ...alan('Tarih', tarih)));
  const duz = m.metin || (m.html ? htmldenMetin(m.html) : ''), govde = h('div', { class: 'kt-posta-govde' });
  const metinD = h('pre', { class: 'kt-posta-metin', tabindex: '0' }, duz || '(ileti gövdesi boş)');
  const kipler = m.html ? h('div', { class: 'kt-sekmeler kt-posta-kip', role: 'tablist', 'aria-label': 'Gövde görünümü' }) : null;
  function kipSec(kip) {
    if (kipler) for (const d of kipler.children) d.setAttribute('aria-selected', String(d.dataset.kip === kip));
    if (kip === 'html') {
      const f = document.createElement('iframe'); f.className = 'kt-cerceve kt-kagit kt-posta-html'; f.title = 'İleti gövdesi (HTML, korumalı)'; f.referrerPolicy = 'no-referrer';
      f.setAttribute('sandbox', ''); f.setAttribute('allow', ''); f.srcdoc = htmlBelgesi(m.html);       // sandbox boş: betik yok, form yok, gezinme yok, kaynak opak
      govde.replaceChildren(h('small', { class: 'kt-aciklama' }, 'HTML gövde korumalı çerçevede; uzak görseller ve bağlantılar kapalı.'), f);
    } else govde.replaceChildren(metinD);
  }
  if (kipler) kipler.append(...[['metin', 'Metin'], ['html', 'HTML görünümü']].map(([k, ad]) => h('button', { type: 'button', role: 'tab', 'data-kip': k, 'aria-selected': String(k === 'metin'), on: { click: () => kipSec(k) } }, ad)));
  kipSec('metin');

  // ---- ekler: bellekteki baytlardan, uzantıya göre görüntüleyiciyle (içerik türü tablodan); ötekiler yalnız iner
  const ekGovde = h('div', { class: 'kt-posta-ek-govde', hidden: true });
  const blob = (e, tur) => { const u = URL.createObjectURL(new Blob([e.bayt], { type: tur })); adresler.push(u); return u; };
  function ekIndir(e) { const a = h('a', { href: blob(e, 'application/octet-stream'), download: e.ad, rel: 'noopener', hidden: true }); document.body.append(a); a.click(); a.remove(); }
  async function ekAc(e) {
    birak();
    const p = ekPlani(e.ad), kapatD = h('button', { type: 'button', class: 'kt-hap', on: { click: () => { birak(); ekGovde.hidden = true; ekGovde.replaceChildren(); } } }, 'Eki kapat');
    const ic = h('div', { class: 'kt-gor-kok kt-ic', 'data-gor': p.gorunum || 'kart' });
    ekGovde.hidden = false;
    ekGovde.replaceChildren(h('div', { class: 'kt-agac-bas' }, h('span', { class: 'kt-agac-yol' }, e.ad), h('button', { type: 'button', class: 'kt-btn', on: { click: () => ekIndir(e) } }, simge('indir'), 'Eki indir'), kapatD), ic);
    const bos = (baslik, metin) => ic.replaceChildren(h('div', { class: 'kt-ileti' }, h('p', { class: 'kt-ileti-baslik' }, baslik), metin ? h('p', null, metin) : null));
    if (!p.gorunum) return bos('Bu ek konsolda açılmıyor', 'Eki indirip kendi programıyla açabilirsiniz (ofis belgeleri Kütüphane\'ye yüklenince önizlenir).');
    if (p.gorunum === 'posta' && derinlik >= AZAMI_IC) return bos('İç içe ileti sınırı', 'Daha derindeki iletiyi indirip açabilirsiniz.');
    const gecerli = () => !bitti && c.gecerli() && ic.isConnected, url = async () => blob(e, p.tur);
    try {
      if (p.gorunum === 'pdf') { if (c.pdfVar === false) return bos('Bu tarayıcıda PDF görüntüleyici yok', 'Eki indirip açabilirsiniz.'); icKapat = await c.pdfAc(ic, { url, baslik: e.ad }, gecerli); return; }
      const mod = await c.modul((c.GORUNUM[p.gorunum] || c.GORUNUM.kart).modul);
      if (!gecerli()) return;
      icKapat = await mod.ac({ ...c, kok: ic, ic: true, postaDerinlik: derinlik + 1, gor: { id: p.gorunum, ad: e.ad, bicim: e.ad.toLowerCase().split('.').pop() }, onizleme: '', gecerli, kardesler: () => [], indir: () => ekIndir(e),
        kaynak: { ad: e.ad, bicim: e.ad.toLowerCase().split('.').pop(), mime: p.tur, boyut: e.boyut, sure: 0, dil: c.dilBul(e.ad), url, ...(p.gorunum === 'posta' ? { bayt: e.bayt } : {}) },
        ileti: bos });
    } catch (x) { if (gecerli()) bos('Ek görüntülenemedi', String((x && x.message) || x).slice(0, 300)); }
  }
  const ekler = m.ekler.length ? h('section', { class: 'kt-posta-ekler', 'aria-label': 'Ekler' }, h('h5', null, m.ekler.length + ' ek'),
    h('div', { class: 'kt-posta-ek-liste' }, m.ekler.slice(0, 60).map((e) => { const p = ekPlani(e.ad);
      return h('button', { type: 'button', class: 'kt-posta-ek', title: p.gorunum ? e.ad + ' · aç' : e.ad + ' · indir', on: { click: () => (p.gorunum ? ekAc(e) : ekIndir(e)) } },
        simge(p.gorunum === 'gorsel' ? 'gorsel' : p.gorunum === 'posta' ? 'zarf' : p.gorunum === 'metin' ? 'kod' : p.gorunum ? 'belge' : 'indir'), h('span', null, e.ad), h('small', null, c.boyutYazi(e.boyut))); }))) : null;
  kok.replaceChildren(h('div', { class: 'kt-posta', tabindex: '0' }, ust, m.kesik ? h('div', { class: 'kt-kesik', role: 'note' }, 'İleti çok büyük ya da çok parçalı: bir bölümü gösteriliyor. Tamamı için dosyayı indirin.') : null, kipler, govde, ekler, ekGovde));
  return () => { bitti = true; birak(); for (const u of adresler) URL.revokeObjectURL(u); };
}
