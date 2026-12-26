// etiket.js — Maestro konsolu sohbetinde "@" ile Engine ajanı etiketleme (2026-12-10).
// Yazma kutusunda "@" yazınca ajan seçici açılır (liste /api/ortak/ofis anlık görüntüsünden; 60 sn bellekte; yazdıkça süzülür:
// Türkçe harf duyarsız, ad / soyad / unvan / bölüm; ok tuşları + Enter / Tab seçer, Esc kapatır). Seçilen ad metne "@Ad Soyad" olarak
// girer; metindeki bilinen adlar kutunun üstünde çip olarak görünür (ajan anahtarı addan çözülür: adlar ekipte tekildir).
// Gönderimde iki yol (Ayarlar → Genel → "@ etiketi"; varsayılan `dogrudan`):
//   doğrudan  ileti TEK bir ajan etiketiyle BAŞLIYORSA Maestro'ya hiç gitmez: POST /api/ortak/ajan-gorev (sahibinin kapısı) görevi açar;
//             sohbete modelsiz bir kart düşer (görev bağlantısı, "Ofiste aç", canlı durum, ajanın son yorumu).
//             Ekli ileti de doğrudan gider (2026-12-10): ekler önce panelin deposuna, oradan Kütüphane'ye aktarılır; görev gövdesine tutamaçları yazılır.
//   ipucu     etiket ortadaysa, birden çok ajan varsa ya da ayar `ipucu` ise ileti Maestro'ya gider; ajan anahtarları
//             `etiketler` alanıyla yollanır ve panel modelin okuyacağı [etiketler: …] satırını KENDİSİ kurar.
// Doğrudan yol sahibinin doğrulanmış oturumu değilse (403) ileti olağan yoldan Maestro'ya gider ve bu söylenir.
// Yalnız klavye: sesle yazımda etiket uydurulmaz. Bütün metinler textContent ile basılır; ajan yorumu mdCiz ile (güvenli çizici).
// Aynı seçici "#" ile hızlı belge çağırmada da kullanılır (2026-12-10): `kur({belge})` bir sağlayıcı alır (ek-kutuphane.js: baglam, liste,
// ara, satir, sec, kapandi). "#" kipinde eşleşen belge yoksa seçici SESSİZCE kapalı kalır (#kanal gibi metin olduğu gibi gider).

// ====================================================================================================== saf kısım (DOM yok)
const HARF = { 'ı': 'i', 'İ': 'i', 'I': 'i', 'ş': 's', 'Ş': 's', 'ğ': 'g', 'Ğ': 'g', 'ü': 'u', 'Ü': 'u', 'ö': 'o', 'Ö': 'o', 'ç': 'c', 'Ç': 'c', 'â': 'a', 'î': 'i', 'û': 'u' };
export function duz(s) { return String(s == null ? '' : s).replace(/[ıİIşŞğĞüÜöÖçÇâîû]/g, (c) => HARF[c]).toLowerCase(); }   // uzunluğu KORUR (konumlar kaymaz)
const HARF_MI = /[\p{L}\p{N}_]/u;
export function kisileriHazirla(liste) {                 // ofis kişileri → [{key, ad, unvan, bolum, avatar, durum, d: düz ad}], uzun ad önce
  const l = [];
  for (const k of Array.isArray(liste) ? liste : []) {
    if (!k || !/^[a-z0-9][a-z0-9._-]{0,39}$/.test(String(k.key || '')) || l.some((x) => x.key === k.key)) continue;
    const ad = String(k.ad || k.key).replace(/\s+/g, ' ').trim().slice(0, 60);
    l.push({ key: k.key, ad, unvan: String(k.unvan || '').slice(0, 60), bolum: String(k.bolum || '').slice(0, 30), durum: String(k.durum || '').slice(0, 20), engine_id: /^[0-9a-f-]{8,40}$/.test(String(k.engine_id || '')) ? k.engine_id : '',
      avatar: /^https:\/\/[^\s"'<>]+$/.test(String(k.avatar_url || '')) ? k.avatar_url : '', d: duz(ad) });
  }
  return l.sort((a, b) => b.ad.length - a.ad.length || a.ad.localeCompare(b.ad, 'tr'));
}
export function ajanSuz(kisiler, sorgu, azami = 8) {     // seçici: ad başı > soyad / sözcük başı > unvan / bölüm / anahtar içinde
  const q = duz(sorgu).trim(), l = [];
  for (const k of kisiler || []) {
    const sozcukler = k.d.split(' ');
    const puan = !q ? 1 : k.d.startsWith(q) ? 4 : sozcukler.some((w) => w.startsWith(q)) ? 3 : k.key.startsWith(q) ? 3 : k.d.includes(q) ? 2 : (duz(k.unvan).includes(q) || duz(k.bolum).includes(q)) ? 1 : 0;
    if (puan) l.push([puan, k]);
  }
  return l.sort((a, b) => b[0] - a[0] || a[1].ad.localeCompare(b[1].ad, 'tr')).slice(0, azami).map((x) => x[1]);
}
export function etiketBaglami(metin, imlec) {            // imleç bir "@sorgu" içinde mi → {bas, sorgu}; değilse null
  metin = String(metin || ''); const sol = metin.slice(0, imlec), i = sol.lastIndexOf('@');
  if (i < 0 || (i > 0 && !/\s/.test(sol[i - 1]))) return null;                 // "@" satır başında ya da boşluktan sonra (e-posta adresi değil)
  const sorgu = sol.slice(i + 1);
  if (sorgu.length > 30 || /[\n@]/.test(sorgu) || /\s\s/.test(sorgu) || sorgu.split(' ').length > 3 || /^\s/.test(sorgu)) return null;
  return { bas: i, sorgu };
}
export function etiketEkle(metin, bag, ad, imlec) {      // "@sor|" → "@Ad Soyad |"
  const son = metin.slice(imlec), ek = '@' + ad + (son.startsWith(' ') ? '' : ' ');
  return { metin: metin.slice(0, bag.bas) + ek + son, imlec: bag.bas + ek.length + (son.startsWith(' ') ? 1 : 0) };
}
// Metindeki bilinen etiketler: [{key, ad, bas, son}]. Önce tam ad ("@Ad Soyad", uzun ad önce; Türkçe harf ve büyük-küçük duyarsız: elle yazılmış
// "@ad soyad" / "@Ad SOYAD" seçiciden seçilmiş gibi çözülür). Tam ad yoksa elle yazılmış İLK AD ya da anahtar ("@ad"), yalnız TEKİL eşleşmede;
// iki kişi eşleşiyorsa etiket çözülmez (seçici açık kalır, sahibi seçer).
export function etiketleriBul(metin, kisiler) {
  metin = String(metin || ''); const d = duz(metin), l = [];
  for (let i = d.indexOf('@'); i >= 0; i = d.indexOf('@', i + 1)) {
    if (i > 0 && HARF_MI.test(metin[i - 1])) continue;
    const k = (kisiler || []).find((x) => d.startsWith(x.d, i + 1) && !HARF_MI.test(metin[i + 1 + x.d.length] || ' '));
    if (k) { l.push({ key: k.key, ad: k.ad, bas: i, son: i + 1 + k.d.length }); i += k.d.length; continue; }
    const soz = ((/^[\p{L}\p{N}][\p{L}\p{N}_.-]*/u.exec(d.slice(i + 1)) || [''])[0]).replace(/[.-]+$/, '');
    const aday = soz ? (kisiler || []).filter((x) => x.d.split(' ')[0] === soz || x.key === soz) : [];
    if (aday.length === 1) { l.push({ key: aday[0].key, ad: aday[0].ad, bas: i, son: i + 1 + soz.length }); i += soz.length; }
  }
  return l;
}
// Gönderim kararı. ayar: 'dogrudan' | 'ipucu'. ekVar: iletide dosya eki var mı (karar değişmez: ekli ileti de doğrudan gider; ekler Kütüphane'ye aktarılır).
export function gonderimKarari(metin, kisiler, ayar, ekVar) {
  metin = String(metin || ''); const e = etiketleriBul(metin, kisiler), anahtarlar = [...new Set(e.map((x) => x.key))].slice(0, 5);
  if (!e.length) return { yol: 'yok', etiketler: [] };
  const govde = metin.slice(e[0].son).replace(/^[\s,:;-]+/, '').trim();
  if (ayar !== 'ipucu' && anahtarlar.length === 1 && e.length === 1 && metin.slice(0, e[0].bas).trim() === '' && govde.length >= 2 && govde.length <= 4000)
    return { yol: 'dogrudan', ajan: e[0].key, ad: e[0].ad, metin: govde, etiketler: anahtarlar, ekli: !!ekVar };
  return { yol: 'ipucu', etiketler: anahtarlar };
}
const DURUM_ADI = { backlog: 'sırada', todo: 'sırada', in_progress: 'çalışıyor', in_review: 'incelemede', blocked: 'takıldı', done: 'bitti', cancelled: 'iptal edildi' };
export function durumYazi(d) { return DURUM_ADI[String(d || '')] || (d ? String(d).replace(/_/g, ' ') : 'açıldı'); }
export const durumBitti = (d) => d === 'done' || d === 'cancelled';
export function ayarOku(v) { return v === 'ipucu' ? 'ipucu' : 'dogrudan'; }
// Ortak 0.5.20 devir kartı: panelin devir kaydının durumu ("kapandi": kayıt listeden düştü, devir Ortak'ta kapandı) ve kart başlığı.
const DEVIR_DURUM = { sirada: 'sırada', calisiyor: 'çalışıyor', hesap_siniri: 'hesap sınırında', bekliyor: 'bekliyor', birakildi: 'bırakıldı', kapali: 'otomatik kapalı', kapandi: 'kapandı' };
export function devirDurumYazi(d) { return Object.prototype.hasOwnProperty.call(DEVIR_DURUM, String(d || '')) ? DEVIR_DURUM[d] : 'bekliyor'; }
export const GOREV_KALIP = /^[A-Z][A-Z0-9]{1,9}-\d{1,7}$/;
export function devirBaslik(d) { d = d || {}; return `${String(d.ad || 'Ekip').slice(0, 30)} işi Maestro'ya devretti · ${GOREV_KALIP.test(String(d.gorev || '')) ? d.gorev : '?'}`; }
// Engine olay satırının bağlantıları (panelin sistem_mesaj alanları): görev bağlantısı yalnız geçerli tanıtıcı + https adres; "Onaylar" yalnız
// onay bekleyen / beceri kartı olayında. Dönüş: [{metin, href} | {metin, hash}].
export function olayBaglari(o) {
  o = o || {};
  const l = [];
  if (GOREV_KALIP.test(String(o.gorev || '')) && /^https:\/\/[^\s"'<>]+$/.test(String(o.gorev_url || ''))) l.push({ metin: 'Görevi aç ↗', href: o.gorev_url });
  if (o.engine === 'onay_bekliyor' || o.engine === 'beceri_kart') l.push({ metin: 'Onaylar', hash: '#onaylar' });
  return l;
}
export { onayNedenYazi, icRozet, rozetAnahtari, yanitRozeti } from './md.js';
// Devir oturumunun ajan penceresi ve onun araç olayları (panel: devir_oturumu, kimlik "devir-<ms>"): sahibinin akan yanıtını bölmez.
export function devirPencereOlayi(o) {
  return !!o && (/^devir-\d+$/.test(String(o.id || '')) || /^devir-\d+$/.test(String(o.ust || '')));
}
// Devirler panosunu yeniden çektiren olay (2026-12-13; yalnız panelin yapısal alanları): yeni devir kartı (sistem_mesaj.devir), devir
// durum satırı (sistem_mesaj.devir_degisti: kapandı, bitti, bırakıldı), devir oturumunun penceresi açıldı (çalışıyor). Oturumun kendi
// araç olayları, pencere kapanışı (ardından durum satırı gelir) ve düz satırlar sayılmaz.
export function devirDegisimOlayi(o) {
  if (!o) return false;
  if (o.t === 'sistem_mesaj') return !!(o.devir && typeof o.devir === 'object') || o.devir_degisti === true;
  return o.t === 'arac' && !o.ust && /^devir-\d+$/.test(String(o.id || ''));
}
// Devir durumu listede mi: liste kart çizildikten SONRA alınmışsa ve kayıt yoksa devir kapanmıştır; liste alınamadıysa bilinmez (null).
export function devirListedeDurum(j, gorev, listeAn, kartAn) {
  if (!j || !Array.isArray(j.devirler)) return null;
  const k = j.devirler.find((x) => x && x.gorev === gorev);
  return k ? { durum: String(k.durum || ''), neden: String(k.neden || '') } : listeAn > kartAn ? { durum: 'kapandi', neden: '' } : null;
}

// ====================================================================================================== sayfa
const STIL = `
.etk-serit{position:absolute;left:0;right:0;bottom:calc(100% + 6px);display:flex;flex-direction:column;gap:6px;pointer-events:none;z-index:6}
.etk-serit>*{pointer-events:auto}
.etk-cipler{display:flex;flex-wrap:wrap;gap:6px}
.etk-cipler:empty{display:none}
.etk-cip{display:inline-flex;align-items:center;gap:6px;height:26px;padding:0 10px 0 3px;border:1px solid var(--vurgu-orta);border-radius:999px;background:color-mix(in srgb,var(--yuzey-2) 86%,var(--vurgu));font:500 12.5px/1 var(--yazi-ust);color:var(--metin);white-space:nowrap}
.etk-cip small{color:var(--metin-3);font-size:11px}
.etk-yuz{position:relative;flex:none;display:grid;place-items:center;width:20px;height:20px;border-radius:50%;background:var(--yuzey-3);overflow:hidden;font:600 9px/1 var(--yazi-ust);color:var(--metin-2)}
.etk-yuz img{position:absolute;inset:0;width:100%;height:100%;object-fit:cover}
.etk-secici{align-self:flex-start;width:min(360px,100%);max-height:min(320px,46dvh);overflow-y:auto;padding:5px;border:1px solid var(--cizgi-2);border-radius:12px;background:var(--yuzey-1);box-shadow:0 14px 40px rgba(0,0,0,.55);scrollbar-width:thin}
.etk-secici[hidden]{display:none}
.etk-secenek{display:grid;grid-template-columns:30px minmax(0,1fr) auto;align-items:center;gap:10px;width:100%;min-height:44px;padding:5px 8px;border:0;border-radius:8px;background:none;color:var(--metin);text-align:left;cursor:pointer}
.etk-secenek[aria-selected=true]{background:var(--vurgu-zayif);box-shadow:inset 2px 0 0 var(--vurgu)}
.etk-secenek .etk-yuz{width:30px;height:30px;font-size:11px}
.etk-secenek b{display:block;font:600 13.5px/1.25 var(--yazi-ust);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.etk-secenek small{display:block;font-size:11.5px;color:var(--metin-3);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.etk-nokta{width:8px;height:8px;border-radius:50%;background:var(--metin-3)}
.etk-nokta[data-durum=calisiyor]{background:var(--iyi)}.etk-nokta[data-durum=bekliyor],.etk-nokta[data-durum=soru]{background:var(--uyari)}.etk-nokta[data-durum=hata],.etk-nokta[data-durum=takildi]{background:var(--hata)}
.etk-bos{padding:10px 12px;font-size:12.5px;color:var(--metin-3)}
.msj.etk-kart{display:flex;flex-direction:column;gap:8px;max-width:min(560px,100%);padding:var(--a-4);border:1px solid var(--cizgi-2);border-radius:var(--r-3);background:var(--yuzey-1);text-align:left;white-space:normal}
.etk-kart-ust{display:flex;align-items:center;gap:10px;min-width:0}
.etk-kart-ust .etk-yuz{width:32px;height:32px;font-size:12px}
.etk-kart-ust div{min-width:0;display:flex;flex-direction:column}
.etk-kart-ust b{font:600 14px/1.3 var(--yazi-ust);color:var(--metin)}
.etk-kart-ust small{font-size:12px;color:var(--metin-3);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.etk-durum{display:inline-flex;align-items:center;gap:6px;margin-left:auto;padding:4px 9px;border-radius:999px;background:var(--yuzey-3);font:600 11.5px/1 var(--yazi-ust);color:var(--metin-2);white-space:nowrap}
.etk-durum[data-durum=in_progress]{color:var(--vurgu);background:var(--vurgu-zayif)}.etk-durum[data-durum=done]{color:var(--iyi)}.etk-durum[data-durum=blocked],.etk-durum[data-durum=hata]{color:var(--hata);background:var(--hata-zayif)}
.etk-kart-dugmeler{display:flex;flex-wrap:wrap;gap:8px}
.etk-kart-dugmeler a,.etk-kart-dugmeler button{display:inline-flex;align-items:center;min-height:var(--dokunma);padding:0 12px;border:1px solid var(--cizgi-2);border-radius:8px;background:var(--yuzey-2);font:500 12.5px/1 var(--yazi-ust);color:var(--metin);text-decoration:none;cursor:pointer}
.etk-kart-dugmeler a:hover,.etk-kart-dugmeler button:hover{border-color:var(--cizgi-3);background:var(--yuzey-3)}
.etk-kart-not{font-size:11.5px;color:var(--metin-3)}
.etk-yorum{padding:8px 10px;border-left:2px solid var(--vurgu-orta);border-radius:0 8px 8px 0;background:var(--yuzey-2);font-size:13px}
.etk-yorum>small{display:block;margin-bottom:4px;font-size:11.5px;color:var(--metin-3)}
.etk-devir .etk-durum[data-durum=calisiyor]{color:var(--vurgu);background:var(--vurgu-zayif)}.etk-devir .etk-durum[data-durum=kapandi]{color:var(--iyi)}
.msj.sis a.sisBag{color:var(--vurgu);text-decoration:none;white-space:nowrap}.msj.sis a.sisBag:hover{text-decoration:underline}
.etk-devir .etk-durum[data-durum=birakildi],.etk-devir .etk-durum[data-durum=hesap_siniri]{color:var(--uyari);background:var(--uyari-zayif)}
`;
const basHarf = (ad) => String(ad || '').trim().split(/\s+/).slice(0, 2).map((x) => [...x][0] || '').join('').toLocaleUpperCase('tr') || '?';

function h(etiket, oz, ...cocuk) {
  const e = document.createElement(etiket);
  for (const [a, d] of Object.entries(oz || {})) { if (d == null || d === false) continue; if (a === 'class') e.className = d; else if (a === 'on') for (const [o, f] of Object.entries(d)) e.addEventListener(o, f); else e.setAttribute(a, d === true ? '' : d); }
  for (const c of cocuk.flat()) if (c != null && c !== false) e.append(c.nodeType ? c : document.createTextNode(String(c)));
  return e;
}
function yuz(k) {
  const y = h('span', { class: 'etk-yuz', 'aria-hidden': 'true' }, basHarf(k.ad));
  if (k.avatar) { const g = document.createElement('img'); g.alt = ''; g.loading = 'lazy'; g.referrerPolicy = 'no-referrer'; g.addEventListener('error', () => g.remove()); g.src = k.avatar; y.append(g); }
  return y;
}
const D = { kisiler: [], an: 0, sozu: null, bildir: null };
export async function kisileriGetir(taze) {              // ofis anlık görüntüsü (60 sn bellek; hata olursa eldeki liste)
  if (!taze && D.kisiler.length && Date.now() - D.an < 60000) return D.kisiler;
  if (!D.sozu) D.sozu = (async () => {
    try {
      const r = await fetch('/api/ortak/ofis', { credentials: 'same-origin', headers: { Accept: 'application/json' } }), j = r.ok ? await r.json() : null;
      if (j && Array.isArray(j.kisiler)) { D.kisiler = kisileriHazirla(j.kisiler); D.an = Date.now(); if (D.bildir) D.bildir(D.kisiler); }
    } catch { /* ofise ulaşılamadı: seçici "liste alınamadı" der */ }
    D.sozu = null; return D.kisiler;
  })();
  return D.sozu;
}

// Sohbete düşen modelsiz görev kartı: "<ajan> ajanına iletildi · ABC-1" + bağlantılar + canlı durum + ajanın son yorumu.
export function gorevKarti(s, kisi, mdCiz) {
  const durum = h('span', { class: 'etk-durum', role: 'status' }, 'iletildi'), alt = h('small', null, s.baslik || '');
  const yorum = h('div', { class: 'etk-yorum', hidden: true }, h('small'), h('div', { class: 'md' }));
  const kart = h('div', { class: 'msj sis etk-kart', 'data-gorev': s.gorev },
    h('div', { class: 'etk-kart-ust' }, yuz(kisi || { ad: s.ad }), h('div', null, h('b', null, `${s.ad} adlı ajana iletildi · ${s.gorev}${s.yeni === false ? ' (zaten açıktı)' : ''}`), alt), durum),
    yorum,
    h('small', { class: 'etk-kart-not' }, [s.ekler && s.ekler.length ? s.ekler.length + ' ek Kütüphane\'ye aktarıldı' : '', s.ek_hata && s.ek_hata.length ? 'ek aktarılamadı: ' + s.ek_hata.join(', ') : '',
      'Maestro\'ya da haber verildi'].filter(Boolean).join(' · ')),
    h('div', { class: 'etk-kart-dugmeler' }, /^https:\/\//.test(s.gorev_url || '') ? h('a', { href: s.gorev_url, target: '_blank', rel: 'noopener noreferrer' }, 'Görevi aç ↗') : null,
      h('button', { type: 'button', on: { click: () => { location.hash = '#ofis/ajan/' + s.ajan; } } }, 'Ofiste aç')));
  let n = 0, z = 0;
  const yokla = async () => {
    if (!kart.isConnected) return;
    n++;
    try {
      const r = await fetch('/api/ortak/ajan-gorev/' + s.gorev, { credentials: 'same-origin', cache: 'no-store' }), j = r.ok ? await r.json() : null;
      if (j && j.tamam) {
        durum.textContent = durumYazi(j.durum); durum.dataset.durum = j.durum || '';
        if (j.son_yorum && j.son_yorum.govde) {
          yorum.hidden = false; yorum.firstChild.textContent = (j.son_yorum.yazan || s.ad) + ' · son yorum';
          const govde = j.son_yorum.govde + (j.son_yorum.govde.length >= 400 ? '…' : '');
          if (yorum.dataset.govde !== govde) { yorum.dataset.govde = govde; try { mdCiz(yorum.lastChild, govde); } catch { yorum.lastChild.textContent = govde; } }
        }
        if (durumBitti(j.durum)) return;
      }
    } catch { /* geçici ağ hatası: sonraki yoklamada */ }
    if (n < 150) z = setTimeout(yokla, document.hidden ? 30000 : n < 20 ? 6000 : 15000);     // ~30 dk; sonra kart olduğu gibi kalır
  };
  z = setTimeout(yokla, 2500);
  kart.durdur = () => clearTimeout(z);
  return kart;
}

// Sohbete düşen devir kartı (Ortak 0.5.20 maestro_devir; panelin sistem_mesaj olayındaki "devir" alanı): "<ajan> işi Maestro'ya devretti · ABC-1",
// canlı durum, "Görevi aç ↗" ve Onaylar → Devirler. Ajanın metni (ad, başlık) yalnız textContent; bağlantı yalnız panelin kurduğu https adres.
// Durum /api/ortak/devir listesinden okunur: bütün kartlar tek isteği paylaşır (4 sn bellek); kayıt düşünce "kapandı" yazılır, yoklama durur.
const DV = { j: null, an: 0, sozu: null };
async function devirListesi() {
  if (DV.j && Date.now() - DV.an < 4000) return { j: DV.j, an: DV.an };
  if (!DV.sozu) DV.sozu = (async () => {
    try {
      const r = await fetch('/api/ortak/devir', { credentials: 'same-origin', cache: 'no-store', headers: { Accept: 'application/json' } }), j = r.ok ? await r.json() : null;
      if (j && j.tamam && Array.isArray(j.devirler)) { DV.j = j; DV.an = Date.now(); }
    } catch { /* geçici ağ hatası: eldeki liste */ }
    DV.sozu = null; return { j: DV.j, an: DV.an };
  })();
  return DV.sozu;
}
export function devirKarti(d) {
  d = d || {};
  const kartAn = Date.now(), gorev = GOREV_KALIP.test(String(d.gorev || '')) ? d.gorev : '';
  const durum = h('span', { class: 'etk-durum', role: 'status', 'data-durum': d.durum || '' }, devirDurumYazi(d.durum)), neden = h('small', { class: 'etk-kart-not', hidden: true });
  const kart = h('div', { class: 'msj sis etk-kart etk-devir', 'data-gorev': gorev },
    h('div', { class: 'etk-kart-ust' }, yuz({ ad: d.ad }), h('div', null, h('b', null, devirBaslik(d)), d.baslik ? h('small', null, String(d.baslik)) : null), durum),
    neden,
    h('small', { class: 'etk-kart-not' }, 'Ana oturumda yürütmek için sohbete yazın; otomatik devir oturumu yalnız okur ve sonucu ajana yazar.'),
    h('div', { class: 'etk-kart-dugmeler' }, /^https:\/\//.test(d.gorev_url || '') ? h('a', { href: d.gorev_url, target: '_blank', rel: 'noopener noreferrer' }, 'Görevi aç ↗') : null,
      h('button', { type: 'button', on: { click: () => { if (location.hash === '#onaylar/devir' && window.maestroOnaylar) window.maestroOnaylar.ac('devir'); else location.hash = '#onaylar/devir'; } } }, 'Devirler')));
  let n = 0, z = 0;
  const yokla = async () => {
    if (!kart.isConnected || !gorev) return;
    n++;
    const { j, an } = await devirListesi(), s = devirListedeDurum(j, gorev, an, kartAn);
    if (s) {
      durum.textContent = devirDurumYazi(s.durum); durum.dataset.durum = s.durum;
      neden.textContent = s.neden; neden.hidden = !s.neden;
      if (s.durum === 'kapandi') return;
    }
    if (n < 150) z = setTimeout(yokla, document.hidden ? 30000 : n < 20 ? 6000 : 15000);     // ~30 dk; sonra kart olduğu gibi kalır
  };
  z = setTimeout(yokla, 1500);
  kart.durdur = () => clearTimeout(z);
  return kart;
}

export function kur(o) {                                  // o: {yazi, form, ekle(dugum), msj(sinif, metin), mdCiz, ajanlariBildir, ayar(), belge?, belgeGoster?}
  const { yazi, form } = o;
  if (!yazi || !form || form.querySelector('.etk-serit')) return null;
  document.head.append(h('style', null, STIL));
  D.bildir = o.ajanlariBildir || null;
  const cipler = h('div', { class: 'etk-cipler', 'aria-live': 'polite' }), secici = h('div', { class: 'etk-secici', role: 'listbox', id: 'etkSecici', 'aria-label': 'Ajan seç', hidden: true });
  form.append(h('div', { class: 'etk-serit' }, secici, cipler));
  yazi.setAttribute('aria-controls', 'etkSecici'); yazi.setAttribute('aria-autocomplete', 'list');
  let bag = null, liste = [], secili = 0, kip = '@';       // kip: '@' ajan | '#' belge (o.belge sağlayıcısı)
  const kapat = () => { bag = null; secici.hidden = true; yazi.removeAttribute('aria-activedescendant'); };
  function ciplerCiz() {
    const e = etiketleriBul(yazi.value, D.kisiler), gorulen = new Set();
    cipler.replaceChildren(...e.filter((x) => !gorulen.has(x.key) && gorulen.add(x.key)).map((x) => { const k = D.kisiler.find((y) => y.key === x.key); return h('span', { class: 'etk-cip', title: k.unvan || '' }, yuz(k), k.ad, k.unvan ? h('small', null, k.unvan) : null); }));
  }
  function seciciCiz() {
    if (!bag) return kapat();
    if (kip === '#') {                                     // belge: satırı sağlayıcı çizer; eşleşen yoksa seçici görünmez (bağlam durur: sonuç gelince açılır)
      liste = o.belge.liste(bag.sorgu); secili = Math.min(secili, Math.max(0, liste.length - 1));
      secici.hidden = !liste.length; secici.setAttribute('aria-label', o.belge.ad || 'Belge seç');
      if (!liste.length) { secici.replaceChildren(); yazi.removeAttribute('aria-activedescendant'); return; }
      secici.replaceChildren(...liste.map((k, i) => h('button', { type: 'button', class: 'etk-secenek etk-belge', role: 'option', id: 'etkS' + i, 'aria-selected': String(i === secili), tabindex: '-1',
        on: { pointerdown: (e) => e.preventDefault(), click: () => sec(i) } }, o.belge.satir(k))));
      yazi.setAttribute('aria-activedescendant', 'etkS' + secili);
      const s = secici.children[secili]; if (s && s.scrollIntoView) s.scrollIntoView({ block: 'nearest' });
      return;
    }
    liste = ajanSuz(D.kisiler, bag.sorgu); secili = Math.min(secili, Math.max(0, liste.length - 1));
    secici.hidden = false; secici.setAttribute('aria-label', 'Ajan seç');
    if (!liste.length) { secici.replaceChildren(h('div', { class: 'etk-bos' }, D.kisiler.length ? 'Bu adla ajan yok' : 'Ajan listesi alınıyor…')); return; }
    secici.replaceChildren(...liste.map((k, i) => h('button', { type: 'button', class: 'etk-secenek', role: 'option', id: 'etkS' + i, 'aria-selected': String(i === secili), tabindex: '-1',
      on: { pointerdown: (e) => e.preventDefault(), click: () => sec(i) } }, yuz(k), h('span', null, h('b', null, k.ad), h('small', null, [k.unvan, k.bolum].filter(Boolean).join(' · '))), h('span', { class: 'etk-nokta', 'data-durum': k.durum, title: k.durum }))));
    yazi.setAttribute('aria-activedescendant', 'etkS' + secili);
    const s = secici.children[secili]; if (s && s.scrollIntoView) s.scrollIntoView({ block: 'nearest' });
  }
  function sec(i) {
    const k = liste[i]; if (!k || !bag) return;
    const y = kip === '#' ? o.belge.sec(k, bag, yazi.value, yazi.selectionStart) : etiketEkle(yazi.value, bag, k.ad, yazi.selectionStart);   // '#': belge çipe döner, "#…" metinden silinir
    yazi.value = y.metin; yazi.setSelectionRange(y.imlec, y.imlec); kapat(); ciplerCiz();
    yazi.dispatchEvent(new Event('input', { bubbles: true })); yazi.focus();
  }
  function guncelle() {
    const odak = document.activeElement === yazi, b = odak ? etiketBaglami(yazi.value, yazi.selectionStart) : null;
    if (b && !(etiketleriBul(yazi.value.slice(0, yazi.selectionStart), D.kisiler).some((x) => x.bas === b.bas && x.son === yazi.selectionStart))) {
      if (!bag || kip !== '@') secili = 0;
      kip = '@'; bag = b; seciciCiz();
      if (!D.kisiler.length || Date.now() - D.an > 60000) kisileriGetir().then(() => { if (bag && kip === '@') seciciCiz(); ciplerCiz(); });
    } else {
      const d = odak && o.belge ? o.belge.baglam(yazi.value, yazi.selectionStart) : null;       // "#sorgu": Kütüphane'den hızlı belge
      if (d) {
        if (!bag || kip !== '#' || bag.sorgu !== d.sorgu) secili = 0;
        kip = '#'; bag = d; seciciCiz();
        o.belge.ara(d.sorgu, () => { if (bag && kip === '#') seciciCiz(); });
      } else kapat();
    }
    ciplerCiz();
  }
  yazi.addEventListener('input', guncelle);
  yazi.addEventListener('click', guncelle);
  yazi.addEventListener('keyup', (e) => { if (['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(e.key)) guncelle(); });
  yazi.addEventListener('blur', () => setTimeout(() => { if (document.activeElement !== yazi) kapat(); }, 150));
  yazi.addEventListener('keydown', (e) => {                // seçici açıkken oklar / Enter / Tab / Esc seçicinindir (konsolun Enter = gönder kuralından ÖNCE)
    if (!bag || secici.hidden || e.isComposing) return;
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { if (!liste.length) return; e.preventDefault(); e.stopImmediatePropagation(); secili = (secili + (e.key === 'ArrowDown' ? 1 : liste.length - 1)) % liste.length; seciciCiz(); }
    else if ((e.key === 'Enter' && !e.shiftKey) || e.key === 'Tab') { if (!liste.length) { kapat(); return; } e.preventDefault(); e.stopImmediatePropagation(); sec(secili); }
    else if (e.key === 'Escape') { e.preventDefault(); e.stopImmediatePropagation(); if (kip === '#' && o.belge.kapandi) o.belge.kapandi(bag); kapat(); }   // '#': aynı konumda yeniden açılmaz
  }, true);
  const bos = () => { kapat(); cipler.replaceChildren(); };
  (window.requestIdleCallback || ((f) => setTimeout(f, 1500)))(() => kisileriGetir());     // yanıtlardaki @Ad çipleri için liste baştan hazır olsun

  // Gönderim: {islendi: true} → ileti doğrudan iletildi (Maestro'ya gitmez); {islendi: false, etiketler} → Maestro'ya ipucuyla gider
  // balon: konsolun Enter'da çizdiği iyimser balon (varsa yenisi çizilmez). Kural: gönderim kararı BELLEKTEKİ listeyle verilir, ağ beklenmez;
  // liste boşsa ileti hemen Maestro'ya gider ve etiketi panel çözer ({coz: true}); liste arkada tazelenir.
  async function gonder(metin, ekVar, belgeler, balon) {  // belgeler: Kütüphane'den eklenen artefakt kimlikleri (doğrudan yolda görev gövdesine panel yazar)
    if (!String(metin).includes('@')) return { islendi: false, etiketler: [] };
    const kisiler = D.kisiler;
    if (!kisiler.length || Date.now() - D.an > 60000) kisileriGetir(true);
    if (!kisiler.length) return { islendi: false, etiketler: [], coz: true };
    const karar = gonderimKarari(metin, kisiler, ayarOku(o.ayar && o.ayar()), ekVar);
    if (karar.yol !== 'dogrudan') return { islendi: false, etiketler: karar.etiketler };
    let r = null, j = {}, ekler = [];
    if (karar.ekli) {                                      // ekli doğrudan görev: ekler önce panelin deposuna (olağan ek yükleme yolu), oradan Kütüphane'ye
      if (!o.ekleriYukle) return { islendi: false, etiketler: karar.etiketler };
      try { ekler = await o.ekleriYukle(); } catch (err) { o.msj('sis h', 'dosya yüklenemedi: ' + err.message + ' · İleti gönderilmedi.'); return { islendi: true, hata: true }; }
    }
    try {
      r = await fetch('/api/ortak/ajan-gorev', { method: 'POST', credentials: 'same-origin', cache: 'no-store', headers: { 'Content-Type': 'application/json', 'X-Maestro-Posta': '1' },
        body: JSON.stringify({ ajan: karar.ajan, metin: karar.metin, belgeler: Array.isArray(belgeler) && belgeler.length ? belgeler : undefined, ekler: ekler.length ? ekler : undefined }) });
      j = await r.json().catch(() => ({}));
    } catch { r = null; }
    if (r && r.ok && j.tamam && j.gorev) {
      if (!balon) { balon = o.msj('ben', metin.trim()); if (o.belgeGoster && Array.isArray(j.belgeler)) o.belgeGoster(balon, j.belgeler); }
      if (o.ekKayit && j.ek_yollar && typeof j.ek_yollar === 'object') for (const [y, id] of Object.entries(j.ek_yollar)) o.ekKayit(y, id);   // ek zaten Kütüphane'de: balonda "kaydet" değil "aç"
      if (ekler.length) { if (o.ekGoster) o.ekGoster(balon, ekler); if (o.eklerTemizle) o.eklerTemizle(); }
      o.ekle(gorevKarti(j, kisiler.find((k) => k.key === karar.ajan), o.mdCiz));
      bos(); return { islendi: true };
    }
    if (r && r.status === 403) { o.msj('sis', 'Doğrudan görev yalnız sahibinin doğrulanmış oturumundan verilir; ileti Maestro\'ya gönderildi.'); return { islendi: false, etiketler: karar.etiketler }; }
    o.msj('sis h', 'Görev iletilemedi: ' + ((j && j.neden) || (r ? 'HTTP ' + r.status : 'panele ulaşılamadı')) + ' · İleti gönderilmedi; yeniden deneyin ya da etiketi kaldırıp Maestro\'ya yazın.');
    return { islendi: true, hata: true };
  }
  return { gonder, bos, guncelle };
}
