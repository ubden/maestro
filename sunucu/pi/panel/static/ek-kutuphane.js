// ek-kutuphane.js — sohbete Kütüphane'den belge ekleme (2026-12-10).
//   ＋ menüsü → "Kütüphaneden ekle": küçük seçici (servis araması, tür çipleri, son kullanılanlar, koleksiyon içinde gezinme, çoklu seçim ≤ 10).
//   Yazma kutusunda "#" + harf: etiket.js'in "@" seçicisiyle AYNI bileşende hızlı belge araması (bu modül yalnız veri sağlayıcısını verir).
// Seçilen belge yazma kutusunun üstünde artefakt çipi olur. Gönderimde dosyanın KENDİSİ Maestro'ya yüklenmez: tarayıcı yalnız kimlik listesi
// yollar (`belgeler: [a_…]`); tutamaçları ve modelin okuyacağı `[ekli belgeler: …]` satırını PANEL kendi okuduğu karttan kurar. İstisna: çipte
// "dosyayı da gönder" açıksa (yalnız görsel ve ≤ 10 MB PDF) dosya biletle alınır ve olağan ek yükleme yoluna konur.
// Ters yön: sohbete bilgisayardan yüklenmiş ekin altında "Kütüphaneye kaydet" (panel dosyayı kendi ek deposundan okur; sahibinin kapısı).
// Bütün metinler textContent ile basılır; son kullanılanlar bu tarayıcıda yalnız kimlik + başlık olarak saklanır.
import { duz } from './etiket.js';
import { goreliZaman, artefaktKart, artefaktKartGetir } from './md.js';

// ====================================================================================================== saf kısım (DOM yok)
export const AZAMI = 10, SON_AZAMI = 8, DOSYA_AZAMI = 10 * 1024 * 1024, SON_ANAHTAR = 'maestro.ekb.son';
const KIMLIK = /^a_[0-9a-f]{16}$/;
export const TURLER = [{ anahtar: '', ad: 'Tümü' }, { anahtar: 'pdf', ad: 'PDF', gorunum: 'pdf' }, { anahtar: 'gorsel', ad: 'Görsel', gorunum: 'gorsel' },
  { anahtar: 'tablo', ad: 'Tablo', gorunum: 'tablo' }, { anahtar: 'metin', ad: 'Metin', gorunum: 'metin' }, { anahtar: 'video', ad: 'Video', gorunum: 'video' },
  { anahtar: 'koleksiyon', ad: 'Koleksiyon', tur: 'koleksiyon' }];
const TUR_ADI = { 'belge-pdf': 'PDF', 'belge-docx': 'Word', 'tablo-xlsx': 'Excel', 'sayfa-html': 'HTML', 'tasarim-html': 'Tasarım', gorsel: 'Görsel', 'video-mp4': 'Video', video: 'Video', koleksiyon: 'Koleksiyon' };
const GORUNUM_ADI = { pdf: 'PDF', gorsel: 'Görsel', video: 'Video', ses: 'Ses', metin: 'Metin', tablo: 'Tablo', agac: 'Arşiv', html: 'Sayfa', posta: 'E-posta', model3d: '3B model', harita: 'Harita', kitap: 'Kitap', kart: 'Dosya' };
const SIMGE_ADI = { gorsel: 'gorsel', video: 'video', tablo: 'tablo', koleksiyon: 'klasor' };
const tam = (v) => (Number.isInteger(v) && v > 0 ? v : 0);
const kirp = (v, n) => String(v == null ? '' : v).replace(/\s+/g, ' ').trim().slice(0, n);

export function turAdi(k) { return (k && (TUR_ADI[k.tur] || GORUNUM_ADI[k.gorunum])) || 'Dosya'; }
// Kart (servis ya da yalnız {id, baslik}) → satır / çip modeli; kimliği bozuksa null. Her alan düz metin.
export function satirModeli(k, simdi) {
  if (!k || typeof k !== 'object' || !KIMLIK.test(String(k.id || ''))) return null;
  const koleksiyon = k.tur === 'koleksiyon', surum = tam(k.surum), sayfa = tam(k.sayfa), oniz = String(k.onizleme_url || ''), bilinen = !!(k.tur || k.gorunum);
  const zaman = k.guncelleme ? goreliZaman(k.guncelleme, simdi == null ? Date.now() : simdi) : '';
  return { id: k.id, baslik: kirp(k.baslik, 200) || 'Adsız belge', tur: bilinen ? turAdi(k) : '', koleksiyon, surum: !koleksiyon && surum ? 'v' + surum : '',
    simge: koleksiyon ? 'klasor' : SIMGE_ADI[k.gorunum] || SIMGE_ADI[k.tur] || 'belge', zaman,
    alt: [bilinen ? turAdi(k) : '', !koleksiyon && surum ? 'v' + surum : '', !koleksiyon && sayfa ? sayfa + ' sayfa' : '', zaman].filter(Boolean).join(' · '),
    onizleme: oniz.startsWith('/api/ortak/kutuphane/' + k.id + '/onizleme') ? oniz : '', arsiv: k.durum === 'arsiv' };
}
// Çoklu seçim: kimlik listesi (sıra = seçim sırası). Doluyken yeni seçim eklenmez; seçili olan her zaman kaldırılabilir.
export function secimDegistir(secili, id, azami = AZAMI) {
  const l = (Array.isArray(secili) ? secili : []).filter((x) => KIMLIK.test(x));
  if (!KIMLIK.test(String(id || ''))) return { secili: l, degisti: false, dolu: l.length >= azami };
  if (l.includes(id)) return { secili: l.filter((x) => x !== id), degisti: true, dolu: false };
  if (l.length >= azami) return { secili: l, degisti: false, dolu: true };
  return { secili: [...l, id], degisti: true, dolu: l.length + 1 >= azami };
}
// Son kullanılanlar (localStorage): YALNIZ kimlik + başlık; bozuk kayıt sessizce atılır.
export function sonlarOku(ham) {
  let l = ham;
  if (typeof ham === 'string') { try { l = JSON.parse(ham); } catch { l = []; } }
  const c = [];
  for (const x of Array.isArray(l) ? l : []) {
    if (!x || typeof x !== 'object' || !KIMLIK.test(String(x.id || '')) || c.some((y) => y.id === x.id)) continue;
    c.push({ id: x.id, baslik: kirp(x.baslik, 120) || 'Adsız belge' });
    if (c.length >= SON_AZAMI) break;
  }
  return c;
}
export function sonlarEkle(sonlar, kartlar) {             // en yeni başa; yinelenen bir kez; en çok SON_AZAMI
  const yeni = sonlarOku((Array.isArray(kartlar) ? kartlar : []).slice().reverse());
  return sonlarOku([...yeni, ...sonlarOku(sonlar).filter((x) => !yeni.some((y) => y.id === x.id))]);
}
export function sorguKur(s) {                              // seçici durumu → "?q=…&gorunum=…&koleksiyon=…&limit=…"
  const p = new URLSearchParams(), t = TURLER.find((x) => x.anahtar && x.anahtar === s.tur), q = kirp(s.sorgu, 120);
  if (q) p.set('q', q);
  if (t && t.gorunum) p.set('gorunum', t.gorunum);
  if (t && t.tur) p.set('tur', t.tur);
  if (s.koleksiyon && KIMLIK.test(String(s.koleksiyon.id || s.koleksiyon))) p.set('koleksiyon', s.koleksiyon.id || s.koleksiyon);
  p.set('limit', String(tam(s.limit) || 40));
  return '?' + p.toString();
}
// Seçicinin görünüm modeli. d: {kartlar, sonlar, secili, sorgu, tur, koleksiyon: {id, baslik} | null, yukleniyor, hata}
export function seciciModeli(d, simdi) {
  const secili = (d.secili || []).filter((x) => KIMLIK.test(x)), dolu = secili.length >= AZAMI, sorgu = kirp(d.sorgu, 120);
  const kartlar = (d.kartlar || []).map((k) => satirModeli(k, simdi)).filter(Boolean);
  const duzSatir = (m, son) => ({ ...m, son: !!son, secili: secili.includes(m.id), engelli: dolu && !secili.includes(m.id) });
  const bolumler = [];
  let sonlar = [];
  if (!sorgu && !d.tur && !d.koleksiyon) {
    sonlar = sonlarOku(d.sonlar).map((s) => kartlar.find((k) => k.id === s.id) || satirModeli(s, simdi)).filter(Boolean);
    if (sonlar.length) bolumler.push({ ad: 'Son kullanılanlar', satirlar: sonlar.map((m) => duzSatir(m, true)) });
  }
  const kalan = kartlar.filter((k) => !sonlar.some((s) => s.id === k.id));
  if (kalan.length) bolumler.push({ ad: d.koleksiyon ? '' : sonlar.length ? 'Kütüphane' : '', satirlar: kalan.map((m) => duzSatir(m, false)) });
  const duzListe = bolumler.flatMap((b) => b.satirlar);
  const bos = duzListe.length ? '' : d.hata ? String(d.hata) : d.yukleniyor ? 'Yükleniyor…' : sorgu || d.tur ? 'Eşleşen belge yok' : d.koleksiyon ? 'Bu koleksiyon boş' : 'Kütüphane boş';
  return { baslik: d.koleksiyon ? kirp(d.koleksiyon.baslik, 120) || 'Koleksiyon' : 'Kütüphaneden ekle', geri: !!d.koleksiyon, bolumler, duz: duzListe, bos, dolu,
    sayac: secili.length ? `${secili.length} / ${AZAMI} seçildi` : `En çok ${AZAMI} belge`, ekle: secili.length ? `Ekle (${secili.length})` : 'Ekle', ekleEtkin: secili.length > 0 };
}
// "Dosyayı da gönder": yalnız görsel ve ≤ 10 MB PDF (panelin ek yükleme yolunun kabul ettiği uzantılar). → 'gorsel' | 'pdf' | ''
const DOSYA_BICIM = { png: 'gorsel', jpg: 'gorsel', jpeg: 'gorsel', webp: 'gorsel', gif: 'gorsel', pdf: 'pdf' };
export function dosyaGonderilebilir(k) {
  if (!k || typeof k !== 'object' || k.tur === 'koleksiyon') return '';
  const t = DOSYA_BICIM[String(k.bicim || '')] || '', boyut = Number(k.boyut);
  return t && Number.isFinite(boyut) && boyut > 0 && boyut <= DOSYA_AZAMI ? t : '';
}
export function dosyaAdi(k) {                              // "Q4 Raporu / son" + pdf → "q4-raporu-son.pdf"
  const kok = duz(kirp(k && k.baslik, 60)).replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '') || 'belge';
  return kok + '.' + (String((k && k.bicim) || 'bin') === 'jpeg' ? 'jpg' : String((k && k.bicim) || 'bin'));
}
// Gönderim: çipler → {metin, belgeler (kimlik; en çok 10, yinelenmez), dosyalar ("dosyayı da gönder" açık ve uygun olanlar)}
export function gonderimKur(metin, cipler) {
  const belgeler = [], dosyalar = [];
  for (const c of Array.isArray(cipler) ? cipler : []) {
    if (!c || !KIMLIK.test(String(c.id || '')) || belgeler.includes(c.id) || belgeler.length >= AZAMI) continue;
    belgeler.push(c.id);
    if (c.dosya && dosyaGonderilebilir(c.kart)) dosyalar.push(c.id);
  }
  return { metin: String(metin || '').trim(), belgeler, dosyalar };
}

// ---- "#" ile hızlı belge çağırma (saf kurallar) ----
// İmleç bir "#sorgu" içinde mi → {bas, sorgu}; değilse null. Tetiklemez: "# başlık" (Markdown), "#" ardından rakam / boşluk, sözcük
// ortasındaki "#" (C#), URL içindeki "#" (önünde boşluk yok), Esc ile kapatılan konum (`kapali`). Sorgu: harfle başlar; harf, rakam, - _ . ve tek boşluk.
export function diyezBaglami(metin, imlec, kapali = -1) {
  metin = String(metin || ''); const sol = metin.slice(0, imlec), i = sol.lastIndexOf('#');
  if (i < 0 || i === kapali || (i > 0 && !/\s/.test(sol[i - 1]))) return null;
  const sorgu = sol.slice(i + 1);
  if (!/^\p{L}/u.test(sorgu) || sorgu.length > 40 || !/^[\p{L}\p{N} ._-]+$/u.test(sorgu) || / {2}/.test(sorgu) || sorgu.split(' ').length > 3) return null;
  return { bas: i, sorgu };
}
export function diyezKapali(metin, kapali) { return kapali >= 0 && String(metin || '')[kapali] === '#' ? kapali : -1; }   // "#" silindiyse konum serbest kalır
export function diyezSil(metin, bag, imlec) {              // "bak #tek| şuna" → "bak | şuna" (seçilen belge çipe döner; "#…" metinden çıkar)
  metin = String(metin || ''); let son = metin.slice(imlec);
  const bas = metin.slice(0, bag.bas);
  if ((!bas || /\s$/.test(bas)) && son.startsWith(' ')) son = son.slice(1);
  return { metin: bas + son, imlec: bas.length };
}
// Boş dönen sorgunun uzantısı yeniden aranmaz ("#kanal adına" → servis bir kez sorulur, seçici kapalı kalır).
export function aramaGerekli(sorgu, bosOnek) { const s = duz(sorgu).trim(); return !!s && !(bosOnek && s.startsWith(duz(bosOnek).trim())); }
export function diyezListe(sonlar, kartlar, sorgu, azami = 8) {   // son kullanılanlar önce (başlığı sorguyu içeren), sonra servis sonuçları
  const q = duz(sorgu).trim(), l = [];
  for (const s of sonlarOku(sonlar)) if (!q || duz(s.baslik).includes(q)) l.push((kartlar || []).find((k) => k && k.id === s.id) || s);
  for (const k of kartlar || []) if (k && KIMLIK.test(String(k.id || '')) && !l.some((x) => x.id === k.id)) l.push(k);
  return l.slice(0, azami);
}

// ====================================================================================================== sayfa
const STIL = `
.ekb-cip{padding-right:2px}
.ekb-cip .ekb-kucuk{position:relative;flex:none;display:grid;place-items:center;width:30px;height:34px;border-radius:var(--r-1);overflow:hidden;background:var(--yuzey-3);color:var(--metin-2)}
.ekb-cip .ekb-kucuk img{position:absolute;inset:0;width:100%;height:100%;object-fit:cover;object-position:top;background:#fff;border-radius:0}
.ekb-cip small{color:var(--metin-3);font-size:11px;white-space:nowrap}
.ekb-cip .ekb-dosya{display:inline-flex;align-items:center;gap:4px;min-height:var(--dokunma);padding:0 8px;border:1px solid var(--cizgi-2);border-radius:var(--r-1);font:500 11px/1 var(--yazi-ust);color:var(--metin-2);white-space:nowrap}
.ekb-cip .ekb-dosya:hover{color:var(--metin);border-color:var(--cizgi-3)}
.ekb-cip .ekb-dosya[aria-pressed=true]{color:var(--vurgu-ustu,#fff);background:var(--vurgu);border-color:var(--vurgu)}
.ekb-cip button:focus-visible{outline:2px solid var(--vurgu);outline-offset:1px}
.ekb-pencere{width:min(560px,calc(100vw - 32px));max-width:none;height:min(640px,calc(100dvh - 48px));max-height:none;padding:0;border:1px solid var(--cizgi-2);border-radius:16px;background:var(--yuzey-1);color:var(--metin);box-shadow:0 24px 70px rgba(0,0,0,.6);overflow:hidden}
.ekb-pencere::backdrop{background:rgba(3,4,10,.62)}
.ekb-ic{display:flex;flex-direction:column;height:100%;min-height:0}
.ekb-ust{display:flex;align-items:center;gap:8px;padding:12px 12px 8px 16px}
.ekb-ust h3{flex:1;min-width:0;margin:0;font:600 16px/1.3 var(--yazi-ust);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.ekb-dugme{display:grid;place-items:center;flex:none;width:36px;height:36px;padding:0;border:0;border-radius:50%;background:transparent;color:var(--metin-2);cursor:pointer}
.ekb-dugme[hidden]{display:none}
.ekb-dugme:hover{background:var(--yuzey-3);color:var(--metin)}
.ekb-pencere button:focus-visible,.ekb-liste:focus-visible{outline:2px solid var(--vurgu);outline-offset:1px}
.ekb-ara{display:flex;align-items:center;gap:8px;margin:0 16px;padding:0 12px;height:42px;border:1px solid var(--cizgi-2);border-radius:10px;background:var(--yuzey-2);color:var(--metin-3)}
.ekb-ara:focus-within{border-color:var(--vurgu)}
.ekb-ara input,.ekb-ara input:focus,.ekb-ara input:focus-visible{flex:1;min-width:0;height:100%;padding:0;border:0;border-radius:0;background:transparent;box-shadow:none;color:var(--metin);font:400 14.5px/1 var(--yazi-ust);outline:none}
.ekb-ara input::-webkit-search-cancel-button{filter:invert(.7)}
.ekb-turler{display:flex;gap:6px;padding:10px 16px 8px;overflow-x:auto;scrollbar-width:none}
.ekb-turler::-webkit-scrollbar{display:none}
.ekb-tur{flex:none;height:30px;padding:0 12px;border:1px solid var(--cizgi-2);border-radius:999px;background:transparent;color:var(--metin-2);font:500 12.5px/1 var(--yazi-ust);cursor:pointer;white-space:nowrap}
.ekb-tur:hover{color:var(--metin);border-color:var(--cizgi-3)}
.ekb-tur[aria-pressed=true]{background:var(--vurgu-zayif);border-color:var(--vurgu-orta);color:var(--metin)}
.ekb-liste{flex:1;min-height:0;overflow-y:auto;padding:2px 8px 8px;scrollbar-width:thin;outline-offset:-2px}
.ekb-bolum{padding:10px 8px 4px;font:600 11px/1 var(--yazi-ust);letter-spacing:.06em;text-transform:uppercase;color:var(--metin-3)}
.ekb-satir{display:grid;grid-template-columns:22px 40px minmax(0,1fr) auto;align-items:center;gap:10px;min-height:56px;padding:5px 8px;border-radius:10px;cursor:pointer}
.ekb-satir:hover{background:var(--yuzey-2)}
.ekb-satir[data-etkin]{background:var(--vurgu-zayif);box-shadow:inset 2px 0 0 var(--vurgu)}
.ekb-satir[aria-disabled=true]{opacity:.45;cursor:not-allowed}
.ekb-kutu{display:grid;place-items:center;width:20px;height:20px;border:1.5px solid var(--cizgi-3);border-radius:6px;color:transparent}
.ekb-satir[aria-selected=true] .ekb-kutu{background:var(--vurgu);border-color:var(--vurgu);color:var(--vurgu-ustu,#fff)}
.ekb-oniz{position:relative;display:grid;place-items:center;width:40px;height:46px;border-radius:6px;overflow:hidden;background:var(--yuzey-3);color:var(--metin-2)}
.ekb-oniz img{position:absolute;inset:0;width:100%;height:100%;object-fit:cover;object-position:top;background:#fff}
.ekb-yazi{min-width:0}
.ekb-yazi b{display:block;font:600 13.5px/1.3 var(--yazi-ust);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.ekb-yazi small{display:block;margin-top:2px;font-size:11.5px;color:var(--metin-3);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.ekb-gir{display:inline-flex;align-items:center;gap:2px;height:32px;padding:0 6px 0 10px;border:1px solid var(--cizgi-2);border-radius:8px;background:var(--yuzey-2);color:var(--metin-2);font:500 12px/1 var(--yazi-ust);cursor:pointer}
.ekb-gir:hover{color:var(--metin);border-color:var(--cizgi-3)}
.ekb-bos{padding:36px 16px;text-align:center;font-size:13px;color:var(--metin-3)}
.ekb-alt{display:flex;align-items:center;gap:8px;padding:10px 16px calc(10px + env(safe-area-inset-bottom,0px));border-top:1px solid var(--cizgi-2);background:var(--yuzey-1)}
.ekb-alt span{flex:1;min-width:0;font-size:12px;color:var(--metin-3)}
.ekb-alt span[data-dolu]{color:var(--uyari,#F5A524)}
.ekb-alt kbd{display:inline-block;padding:1px 5px;border:1px solid var(--cizgi-2);border-radius:4px;font:500 10.5px/1.4 var(--yazi-ust);color:var(--metin-2)}
.ekb-btn{height:36px;padding:0 16px;border:1px solid var(--cizgi-2);border-radius:10px;background:var(--yuzey-2);color:var(--metin);font:600 13px/1 var(--yazi-ust);cursor:pointer}
.ekb-btn:hover{border-color:var(--cizgi-3)}
.ekb-btn.ekb-birincil{background:var(--vurgu);border-color:var(--vurgu);color:var(--vurgu-ustu,#fff)}
.ekb-btn:disabled{opacity:.45;cursor:default}
.etk-belge{grid-template-columns:30px minmax(0,1fr)!important}
.etk-belge .ekb-oniz{width:30px;height:36px}
.msjbelge{display:flex;flex-direction:column;gap:6px;margin-top:6px;text-align:left;white-space:normal}
.msjbelge .g-artefaktlar,.msjbelge .g-artefakt{margin:0}
.msjek .ekb-kaydet{display:inline-flex;align-items:center;gap:5px;min-height:var(--dokunma);padding:0 9px;border:1px solid var(--cizgi-2);border-radius:var(--r-1);background:var(--yuzey-1);color:var(--metin-2);font:500 11.5px/1 var(--yazi-ust);cursor:pointer;white-space:nowrap}
.msjek .ekb-kaydet:hover:not(:disabled){color:var(--metin);border-color:var(--cizgi-3)}
.msjek .ekb-kaydet:disabled{cursor:default;opacity:.7}
.msjek .ekb-kaydet[data-durum=tamam]{color:var(--iyi);border-color:color-mix(in srgb,var(--iyi) 45%,transparent);opacity:1;cursor:pointer}
.msjek .ekb-kaydet[data-durum=hata]{color:var(--hata)}
@media (max-width:760px){
  .ekb-pencere{width:100%;height:min(86dvh,720px);margin:auto 0 0;border-radius:18px 18px 0 0;border-width:1px 0 0}
  .ekb-ust{padding-top:16px}
  .ekb-ust::before{content:"";position:absolute;top:6px;left:50%;width:38px;height:4px;margin-left:-19px;border-radius:2px;background:var(--cizgi-3)}
  .ekb-satir{min-height:60px}
  .ekb-alt kbd,.ekb-ipucu{display:none}
  .ekb-btn{height:42px}
}
`;
const YOL = { belge: 'M7 3h7l5 5v11a2 2 0 01-2 2H7a2 2 0 01-2-2V5a2 2 0 012-2zM14 3v5h5M9 13h6M9 17h4', gorsel: 'M4 5h16v14H4zM4 16l4.5-4.5 3.5 3.5 3-3 5 5M9 9.5h.01', video: 'M4 6h12v12H4zM16 10l4-2.5v9L16 14',
  tablo: 'M4 5h16v14H4zM4 10h16M4 14.5h16M10 5v14', klasor: 'M3 7a2 2 0 012-2h4l2 2.5h8a2 2 0 012 2V17a2 2 0 01-2 2H5a2 2 0 01-2-2z', ara: 'M11 4.5a6.5 6.5 0 100 13 6.5 6.5 0 000-13zM16 16l4.5 4.5',
  geri: 'M15 5l-7 7 7 7', ileri: 'M9 5l7 7-7 7', kapat: 'M6 6l12 12M18 6L6 18', onay: 'M5 12.5l4.5 4.5L19 7.5', atac: 'M20.5 11.5L12 20a5.2 5.2 0 01-7.4-7.4l8.8-8.8a3.5 3.5 0 015 5l-8.7 8.7a1.8 1.8 0 01-2.5-2.5l7.9-7.9',
  kitaplik: 'M5 4v16M9 4v16M13 5l5 14M4 20h16' };
function svg(ad, boy = 18) {
  const s = document.createElementNS('http://www.w3.org/2000/svg', 'svg'), p = document.createElementNS('http://www.w3.org/2000/svg', 'path');
  s.setAttribute('viewBox', '0 0 24 24'); s.setAttribute('width', boy); s.setAttribute('height', boy); s.setAttribute('aria-hidden', 'true'); s.setAttribute('fill', 'none');
  s.setAttribute('stroke', 'currentColor'); s.setAttribute('stroke-width', ad === 'onay' ? '2.6' : '1.8'); s.setAttribute('stroke-linecap', 'round'); s.setAttribute('stroke-linejoin', 'round');
  p.setAttribute('d', YOL[ad] || YOL.belge); s.append(p); return s;
}
function h(etiket, oz, ...cocuk) {
  const e = document.createElement(etiket);
  for (const [a, d] of Object.entries(oz || {})) { if (d == null || d === false) continue; if (a === 'class') e.className = d; else if (a === 'on') for (const [o, f] of Object.entries(d)) e.addEventListener(o, f); else e.setAttribute(a, d === true ? '' : d); }
  for (const c of cocuk.flat()) if (c != null && c !== false) e.append(c.nodeType ? c : document.createTextNode(String(c)));
  return e;
}
function kucukResim(m, sinif) {                              // küçük resim; yoksa / yüklenemezse tür simgesi
  const k = h('span', { class: sinif, 'aria-hidden': 'true' }, svg(m.simge, 18));
  if (m.onizleme) { const g = document.createElement('img'); g.alt = ''; g.loading = 'lazy'; g.decoding = 'async'; g.referrerPolicy = 'no-referrer'; g.addEventListener('error', () => g.remove()); g.src = m.onizleme; k.append(g); }
  return k;
}
const sakla = (v) => { try { if (v !== undefined) localStorage.setItem(SON_ANAHTAR, v); return localStorage.getItem(SON_ANAHTAR); } catch { return null; } };
// Sohbet eki → Kütüphane kimliği eşlemesi (2026-12-10 canlı bulgu: aynı ek için "Kütüphaneye kaydet" her tıklamada YENİ bir belge açıyordu; doğrudan
// "@" görevinde Kütüphane'ye zaten aktarılmış ekte ve "dosyayı da gönder" ile Kütüphane'DEN gelen dosyada da düğme "kaydet" diyordu). Eşleme bu
// tarayıcıda saklanır (en çok EK_KAYIT_AZAMI kayıt; eskiler düşer): bilinen ekte düğme doğrudan "Kütüphanede · aç" olur.
export const EK_KAYIT_ANAHTAR = 'maestro.ek.kutuphane', EK_KAYIT_AZAMI = 200;
export function ekKayitOku(ham) {                           // localStorage metni → {yol: kimlik} (bozuk / kalıp dışı kayıt atılır)
  let j = null; try { j = JSON.parse(ham || '{}'); } catch { j = null; }
  const c = {};
  if (j && typeof j === 'object' && !Array.isArray(j)) for (const [y, id] of Object.entries(j)) if (/^gelen\/[A-Za-z0-9._-]{1,140}$/.test(y) && typeof id === 'string' && KIMLIK.test(id)) c[y] = id;
  return c;
}
export function ekKayitEkle(harita, yol, id, azami = EK_KAYIT_AZAMI) {   // yeni eşleme sona eklenir; sınır aşılınca en eskiler düşer → yeni sözlük
  if (!/^gelen\/[A-Za-z0-9._-]{1,140}$/.test(String(yol || '')) || !KIMLIK.test(String(id || ''))) return harita || {};
  const l = Object.entries(harita || {}).filter(([y]) => y !== yol); l.push([yol, id]);
  return Object.fromEntries(l.slice(-azami));
}
async function listeAl(sorgu, sinyal) {                      // GET /api/ortak/kutuphane?… → {kartlar} | {hata}
  try {
    const r = await fetch('/api/ortak/kutuphane' + sorgu, { credentials: 'same-origin', cache: 'no-store', headers: { Accept: 'application/json' }, signal: sinyal });
    const j = await r.json().catch(() => null);
    if (r.ok && j && Array.isArray(j.kartlar)) return { kartlar: j.kartlar };
    return { hata: (j && j.neden) || 'Kütüphane listesi alınamadı (HTTP ' + r.status + ')' };
  } catch (e) { return e && e.name === 'AbortError' ? { iptal: true } : { hata: 'Panele ulaşılamadı' }; }
}
async function kapiIstek(yol, govde) {                       // sahibinin kapısındaki POST → {tamam, …, http}
  try {
    const r = await fetch(yol, { method: 'POST', credentials: 'same-origin', cache: 'no-store', headers: { 'Content-Type': 'application/json', 'X-Maestro-Posta': '1' }, body: JSON.stringify(govde || {}) });
    const j = await r.json().catch(() => ({}));
    return { ...(j && typeof j === 'object' ? j : {}), tamam: r.ok && !!j && j.tamam !== false, http: r.status };
  } catch { return { tamam: false, http: 0, neden: 'Panele ulaşılamadı' }; }
}

export function kur(o) {                                     // o: {yazi, kutu (çip kabı), degisti(), msj(sinif, metin)}
  const { yazi, kutu } = o;
  if (!yazi || !kutu || kutu.dataset.ekb) return null;
  kutu.dataset.ekb = '1';
  document.head.append(h('style', null, STIL));
  let C = [];                                                // çipler: {id, baslik, kart | null, dosya}
  let sonlar = sonlarOku(sakla());
  const sonlaraYaz = (kartlar) => { sonlar = sonlarEkle(sonlar, kartlar); sakla(JSON.stringify(sonlar)); };
  const ekKayitHam = () => { try { return localStorage.getItem(EK_KAYIT_ANAHTAR); } catch { return null; } };
  let ekKayit = ekKayitOku(ekKayitHam());
  const kayitYaz = (yol, id) => { ekKayit = ekKayitEkle(ekKayitOku(ekKayitHam()), yol, id); try { localStorage.setItem(EK_KAYIT_ANAHTAR, JSON.stringify(ekKayit)); } catch { /* özel pencere: yalnız bu oturumda */ } };

  // ------------------------------------------------------------------ çipler
  function ciplerCiz() {
    kutu.replaceChildren(...C.map((c) => {
      const m = satirModeli(c.kart || c) || { baslik: c.baslik, simge: 'belge', onizleme: '', surum: '', koleksiyon: false }, tur = dosyaGonderilebilir(c.kart);
      const dosya = tur ? h('button', { type: 'button', class: 'ekb-dosya', 'aria-pressed': String(!!c.dosya), title: 'Açıkken dosyanın kendisi de Maestro\'ya yüklenir (yalnız görsel ve 10 MB\'a kadar PDF). Kapalıyken yalnız tutamaç gider.',
        on: { click: () => { c.dosya = !c.dosya; ciplerCiz(); } } }, svg('atac', 12), 'dosyayı da gönder') : null;
      return h('span', { class: 'ekcip ekb-cip', 'data-artefakt': c.id, title: m.baslik }, kucukResim(m, 'ekb-kucuk'), h('b', null, m.baslik), h('small', null, m.koleksiyon ? 'koleksiyon' : m.surum), dosya,
        h('button', { type: 'button', 'aria-label': m.baslik + ' belgesini kaldır', on: { click: () => { C = C.filter((x) => x !== c); ciplerCiz(); yazi.focus(); } } }, '✕'));
    }));
    kutu.hidden = !C.length;
    if (o.degisti) o.degisti();
  }
  function kartTamamla(c) {                                  // yalnız kimlik + başlıkla eklenen çipin kartı sonradan gelir (küçük resim, sürüm)
    if (c.kart) return;
    artefaktKartGetir(c.id).then((k) => { if (k && !k.yok && C.includes(c)) { c.kart = k; c.baslik = kirp(k.baslik, 200) || c.baslik; ciplerCiz(); } }, () => {});
  }
  function ekle(kartlar) {                                   // kart ya da {id, baslik} → çip (yinelenen eklenmez; en çok AZAMI)
    let dolu = false;
    for (const k of Array.isArray(kartlar) ? kartlar : [kartlar]) {
      if (!k || !KIMLIK.test(String(k.id || '')) || C.some((c) => c.id === k.id)) continue;
      if (C.length >= AZAMI) { dolu = true; break; }
      const c = { id: k.id, baslik: kirp(k.baslik, 200) || 'Adsız belge', kart: k.tur || k.gorunum ? k : null, dosya: false };
      C.push(c); kartTamamla(c);
    }
    if (dolu && o.msj) o.msj('sis h', `Bir iletiye en çok ${AZAMI} belge eklenebilir.`);
    sonlaraYaz(C);
    ciplerCiz();
  }
  const bos = () => { C = []; ciplerCiz(); };

  // ------------------------------------------------------------------ seçici penceresi (＋ menüsü → "Kütüphaneden ekle")
  let acik = null;
  function ac() {
    if (acik && acik.isConnected) return;
    const S = { kartlar: [], sonlar, secili: C.map((c) => c.id), sorgu: '', tur: '', koleksiyon: null, yukleniyor: true, hata: '' };
    const bilinen = new Map(C.map((c) => [c.id, c.kart || { id: c.id, baslik: c.baslik }]));
    let etkin = -1, model = null, sira = 0, denetim = null, bekle = 0;
    const baslik = h('h3', { id: 'ekbBaslik' }), geri = h('button', { type: 'button', class: 'ekb-dugme', 'aria-label': 'Koleksiyondan çık, listeye dön', hidden: true }, svg('geri'));
    const ara = h('input', { type: 'search', placeholder: 'Belge ara', 'aria-label': 'Kütüphanede ara', autocomplete: 'off', spellcheck: 'false', enterkeyhint: 'search', 'aria-controls': 'ekbListe' });
    const turler = h('div', { class: 'ekb-turler', role: 'group', 'aria-label': 'Tür' }, TURLER.map((t) => h('button', { type: 'button', class: 'ekb-tur', 'aria-pressed': String(t.anahtar === ''), 'data-tur': t.anahtar,
      on: { click: () => { S.tur = t.anahtar; yukle(); } } }, t.ad)));
    const liste = h('div', { class: 'ekb-liste', id: 'ekbListe', role: 'listbox', tabindex: '0', 'aria-multiselectable': 'true', 'aria-label': 'Belgeler' });
    const sayac = h('span', { role: 'status' }), ekleD = h('button', { type: 'button', class: 'ekb-btn ekb-birincil' }, 'Ekle'), vazgec = h('button', { type: 'button', class: 'ekb-btn' }, 'Vazgeç');
    const d = h('dialog', { class: 'ekb-pencere', 'aria-labelledby': 'ekbBaslik' }, h('div', { class: 'ekb-ic' },
      h('div', { class: 'ekb-ust' }, geri, baslik, h('button', { type: 'button', class: 'ekb-dugme', 'aria-label': 'Kapat', on: { click: () => kapat() } }, svg('kapat'))),
      h('label', { class: 'ekb-ara' }, svg('ara', 16), ara), turler, liste, h('div', { class: 'ekb-alt' }, sayac, vazgec, ekleD)));

    function ciz() {
      model = seciciModeli(S, Date.now());
      baslik.textContent = model.baslik; geri.hidden = !model.geri;
      for (const b of turler.children) b.setAttribute('aria-pressed', String(b.dataset.tur === S.tur));
      etkin = Math.max(model.duz.length ? 0 : -1, Math.min(etkin, model.duz.length - 1));
      const dugumler = []; let n = 0;
      for (const b of model.bolumler) {
        if (b.ad) dugumler.push(h('div', { class: 'ekb-bolum', role: 'presentation' }, b.ad));
        for (const s of b.satirlar) {
          const i = n++;
          dugumler.push(h('div', { class: 'ekb-satir', role: 'option', id: 'ekbS' + i, 'aria-selected': String(s.secili), 'aria-disabled': s.engelli ? 'true' : null, 'data-etkin': i === etkin ? true : null, 'data-id': s.id,
            on: { click: (e) => { etkin = i; if (e.target.closest('.ekb-gir')) gir(s); else sec(s); } } },
            h('span', { class: 'ekb-kutu', 'aria-hidden': 'true' }, svg('onay', 14)), kucukResim(s, 'ekb-oniz'), h('span', { class: 'ekb-yazi' }, h('b', null, s.baslik), h('small', null, s.alt || (s.son ? 'son kullanılan' : ''))),
            s.koleksiyon ? h('button', { type: 'button', class: 'ekb-gir', tabindex: '-1', 'aria-label': s.baslik + ' koleksiyonunu aç' }, 'Aç', svg('ileri', 14)) : null));
        }
      }
      if (!dugumler.length) dugumler.push(h('div', { class: 'ekb-bos', role: 'status' }, model.bos));
      liste.replaceChildren(...dugumler);
      if (etkin >= 0) liste.setAttribute('aria-activedescendant', 'ekbS' + etkin); else liste.removeAttribute('aria-activedescendant');
      sayac.replaceChildren(model.sayac, h('span', { class: 'ekb-ipucu' }, '  ·  ', h('kbd', null, 'Boşluk'), ' seç  ', h('kbd', null, 'Enter'), ' ekle'));
      if (model.dolu) sayac.dataset.dolu = ''; else delete sayac.dataset.dolu;
      ekleD.textContent = model.ekle; ekleD.disabled = !model.ekleEtkin;
      const e = liste.querySelector('[data-etkin]'); if (e && e.scrollIntoView) e.scrollIntoView({ block: 'nearest' });
    }
    async function yukle() {
      const no = ++sira; if (denetim) denetim.abort();
      denetim = new AbortController(); S.yukleniyor = true; S.hata = ''; ciz();
      const s = await listeAl(sorguKur(S), denetim.signal);
      if (no !== sira || s.iptal) return;
      S.yukleniyor = false; S.kartlar = s.kartlar || []; S.hata = s.hata || ''; etkin = S.kartlar.length || model.duz.length ? 0 : -1;
      for (const k of S.kartlar) if (k && KIMLIK.test(String(k.id || ''))) bilinen.set(k.id, k);
      ciz();
    }
    function sec(s) {                                        // seçimi değiştir (doluysa yeni seçim eklenmez)
      if (!s) return false;
      const y = secimDegistir(S.secili, s.id);
      S.secili = y.secili; ciz();
      return y.degisti;
    }
    function gir(s) { if (!s || !s.koleksiyon) return; S.koleksiyon = { id: s.id, baslik: s.baslik }; S.sorgu = ''; ara.value = ''; S.tur = ''; etkin = 0; S.kartlar = []; yukle(); liste.focus(); }
    function cik() { if (!S.koleksiyon) return false; S.koleksiyon = null; S.sorgu = ''; ara.value = ''; etkin = 0; S.kartlar = []; yukle(); return true; }
    function onayla() {
      const kartlar = S.secili.map((id) => bilinen.get(id) || sonlar.find((x) => x.id === id)).filter(Boolean);
      const eski = new Map(C.map((c) => [c.id, c]));
      C = kartlar.slice(0, AZAMI).map((k) => eski.get(k.id) || { id: k.id, baslik: kirp(k.baslik, 200) || 'Adsız belge', kart: k.tur || k.gorunum ? k : null, dosya: false });
      C.forEach(kartTamamla); sonlaraYaz(C); ciplerCiz(); kapat();
    }
    function kapat() { clearTimeout(bekle); if (denetim) denetim.abort(); sira++; if (d.open) d.close(); d.remove(); acik = null; yazi.focus(); }
    function tus(e) {
      const satir = model && etkin >= 0 ? model.duz[etkin] : null, listede = document.activeElement === liste, arada = document.activeElement === ara;
      if (e.key === 'Tab') {                                 // odak tuzağı
        const l = [...d.querySelectorAll('button:not([disabled]):not([hidden]):not([tabindex="-1"]),input,[tabindex="0"]')].filter((x) => x.offsetParent !== null), i = l.indexOf(document.activeElement);
        if (!l.length) return;
        if (e.shiftKey && i <= 0) { e.preventDefault(); l[l.length - 1].focus(); } else if (!e.shiftKey && i === l.length - 1) { e.preventDefault(); l[0].focus(); }
        return;
      }
      if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); if (S.secili.length) onayla(); return; }
      if (!listede && !arada) return;
      if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
        if (!model.duz.length) return;
        e.preventDefault();
        if (arada) { if (e.key === 'ArrowDown') { liste.focus(); ciz(); } return; }
        if (e.key === 'ArrowUp' && etkin <= 0) { ara.focus(); return; }
        etkin = Math.max(0, Math.min(model.duz.length - 1, etkin + (e.key === 'ArrowDown' ? 1 : -1))); ciz();
      } else if (listede && (e.key === 'Home' || e.key === 'End')) { e.preventDefault(); etkin = e.key === 'Home' ? 0 : model.duz.length - 1; ciz(); }
      else if (listede && e.key === ' ') { e.preventDefault(); sec(satir); }
      else if (e.key === 'Enter' && !e.isComposing) {
        e.preventDefault();
        if (arada && S.secili.length) return onayla();        // arama kutusunda Enter: seçim varsa yalnız onu ekler (etkin satır kendiliğinden eklenmez)
        if (satir && satir.koleksiyon && !satir.secili) return gir(satir);
        if (satir && !satir.secili) sec(satir);
        if (S.secili.length) onayla();
      } else if (listede && e.key === 'ArrowRight') { if (satir && satir.koleksiyon) { e.preventDefault(); gir(satir); } }
      else if (listede && (e.key === 'ArrowLeft' || e.key === 'Backspace')) { if (cik()) e.preventDefault(); }
      else if (listede && e.key.length === 1 && !e.ctrlKey && !e.metaKey && !e.altKey) ara.focus();   // yazmaya başlayınca arama kutusuna geç
    }
    ara.addEventListener('input', () => { S.sorgu = ara.value; clearTimeout(bekle); bekle = setTimeout(yukle, 200); });
    geri.addEventListener('click', () => { cik(); ara.focus(); });
    ekleD.addEventListener('click', onayla); vazgec.addEventListener('click', kapat);
    d.addEventListener('keydown', tus);
    d.addEventListener('cancel', (e) => { e.preventDefault(); kapat(); });
    d.addEventListener('click', (e) => { if (e.target === d) kapat(); });      // arka plana dokunuş
    document.body.append(d); acik = d;
    d.showModal(); ara.focus(); yukle();
  }

  // ------------------------------------------------------------------ "#" sağlayıcısı (etiket.js'in seçicisi çizer ve klavyeyi yönetir)
  const DZ = { kapali: -1, bosOnek: '', son: { sorgu: null, kartlar: [] }, bekle: 0, sira: 0 };
  const diyez = {
    ad: 'Belge seç',
    baglam(metin, imlec) { DZ.kapali = diyezKapali(metin, DZ.kapali); if (!metin.includes('#')) DZ.bosOnek = ''; return diyezBaglami(metin, imlec, DZ.kapali); },
    liste(sorgu) {                                           // şu an gösterilecekler: son kullanılanlar + (sorgunun ya da önekinin) servis sonuçları
      const q = duz(sorgu).trim(), s = DZ.son.sorgu != null && q.startsWith(DZ.son.sorgu) ? DZ.son.kartlar.filter((k) => q === DZ.son.sorgu || duz(k.baslik).includes(q)) : [];
      return diyezListe(sonlar, s, sorgu);
    },
    ara(sorgu, bildir) {                                     // servis araması (200 ms gecikme); sonuç gelince bildir()
      clearTimeout(DZ.bekle); const q = duz(sorgu).trim(), no = ++DZ.sira;
      if (q === DZ.son.sorgu || !aramaGerekli(sorgu, DZ.bosOnek)) return;
      DZ.bekle = setTimeout(async () => {
        const s = await listeAl(sorguKur({ sorgu, limit: 8 }));
        if (no !== DZ.sira || !s.kartlar) return;
        DZ.son = { sorgu: q, kartlar: s.kartlar.filter((k) => k && KIMLIK.test(String(k.id || ''))) };
        if (!DZ.son.kartlar.length) DZ.bosOnek = sorgu;       // eşleşen yok: seçici sessizce kapalı kalır, uzantısı yeniden sorulmaz
        bildir();
      }, 200);
    },
    satir(k) { const m = satirModeli(k, Date.now()); return [kucukResim(m, 'ekb-oniz'), h('span', null, h('b', null, m.baslik), h('small', null, m.alt || 'son kullanılan'))]; },
    sec(k, bag, metin, imlec) { clearTimeout(DZ.bekle); DZ.sira++; ekle([k]); return diyezSil(metin, bag, imlec); },
    kapandi(bag) { clearTimeout(DZ.bekle); DZ.sira++; DZ.kapali = bag ? bag.bas : -1; },
    sifirla() { clearTimeout(DZ.bekle); DZ.sira++; DZ.kapali = -1; DZ.bosOnek = ''; },
  };

  // ------------------------------------------------------------------ gönderim
  async function dosyalariAl(idler) {                       // "dosyayı da gönder": biletle indirilen dosyalar (File[]); hata → Error
    const dosyalar = [];
    for (const id of idler) {
      const c = C.find((x) => x.id === id); if (!c || !c.kart) continue;
      const b = await kapiIstek(`/api/ortak/kutuphane/${id}/bilet`, { amac: 'icerik', surum: tam(c.kart.surum) || undefined, bicim: c.kart.bicim });
      if (!b.tamam || typeof b.url !== 'string' || !b.url.startsWith('/api/ortak/kutuphane/' + id + '/')) throw new Error(b.http === 403 ? 'dosya yalnız sahibinin doğrulanmış oturumundan alınır' : b.neden || 'bilet alınamadı');
      const r = await fetch(b.url, { credentials: 'same-origin', cache: 'no-store' });
      if (!r.ok) throw new Error('HTTP ' + r.status);
      const veri = await r.blob();
      if (!veri.size || veri.size > DOSYA_AZAMI) throw new Error('dosya boş ya da 10 MB\'tan büyük');
      const f = new File([veri], dosyaAdi(c.kart), { type: veri.type || (c.kart.bicim === 'pdf' ? 'application/pdf' : 'image/' + c.kart.bicim) });
      f.artefakt = id;                                        // Kütüphane'den geldi: yüklenince yol → kimlik eşlemesi yazılır (yeniden "kaydet" denmez)
      dosyalar.push(f);
      c.dosya = false;                                        // dosya artık ek kuyruğunda: yeniden indirilmez
    }
    ciplerCiz();
    return dosyalar;
  }

  // ------------------------------------------------------------------ balon: artefakt kartları ve "Kütüphaneye kaydet"
  function belgeGoster(balon, idler) {                       // sahibinin balonunda md.js'in artefakt kartı
    const l = [...new Set((Array.isArray(idler) ? idler : []).filter((x) => typeof x === 'string' && KIMLIK.test(x)))].slice(0, AZAMI);
    if (!balon || !l.length) return;
    balon.append(h('div', { class: 'msjbelge md' }, l.map((id) => artefaktKart(id))));
  }
  function kaydetDugmesi(yol) {                              // sohbete yüklenmiş ek ("gelen/…") → Kütüphane (panel dosyayı kendi deposundan okur)
    if (!/^gelen\/[A-Za-z0-9._-]+$/.test(String(yol || ''))) return null;
    const dugme = h('button', { type: 'button', class: 'ekb-kaydet', title: 'Bu dosyayı Kütüphane\'ye kaydet' }, svg('kitaplik', 13), 'Kütüphaneye kaydet');
    let id = ekKayit[yol] || '';
    if (id) { dugme.dataset.durum = 'tamam'; dugme.title = 'Kütüphanede aç'; dugme.lastChild.textContent = 'Kütüphanede · aç'; }   // bu ek zaten Kütüphane'de
    dugme.addEventListener('click', async () => {
      if (id) { const k = globalThis.maestroKutuphane; if (k && typeof k.ac === 'function') k.ac(id); else location.hash = '#kutuphane/' + id; return; }
      dugme.disabled = true; dugme.dataset.durum = 'suruyor'; dugme.lastChild.textContent = 'kaydediliyor…';
      const s = await kapiIstek('/api/ortak/kutuphane/sohbet-eki', { yol });
      dugme.disabled = false;
      if (s.tamam && KIMLIK.test(String(s.id || ''))) { id = s.id; kayitYaz(yol, id); dugme.dataset.durum = 'tamam'; dugme.title = 'Kütüphanede aç'; dugme.lastChild.textContent = s.yinelenen ? 'Kütüphanede vardı · aç' : 'Kütüphaneye kaydedildi · aç'; sonlaraYaz([{ id: s.id, baslik: s.baslik }]); return; }
      dugme.dataset.durum = 'hata'; dugme.lastChild.textContent = 'kaydedilemedi · yeniden dene';
      dugme.title = s.http === 403 ? 'Kütüphaneye kayıt yalnız sahibinin doğrulanmış oturumundan yapılır.' : s.neden || 'Kaydedilemedi';
    });
    return dugme;
  }
  ciplerCiz();
  return { ac, ekle, bos, diyez, belgeGoster, kaydetDugmesi, kayitYaz, dosyalariAl, sayi: () => C.length, gonderim: (metin) => gonderimKur(metin, C) };
}
