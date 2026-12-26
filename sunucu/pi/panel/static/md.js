// md.js — konsol sohbetinde Maestro yanıtlarının zengin gösterimi (2026-12-06 Markdown; 2026-12-10 gösterim blokları).
// Yazım biçimi: standart Markdown + ```mermaid + küçük bir çitli blok kümesi (kartlar, cubuk, baglantilar, kaynaklar; 2026-12-14:
// adimlar, ilerleme, durum; yalnız gösterim, tıklanınca bir şey yapmaz) +
// alıntı içinde [!NOT] / [!UYARI] / [!İPUCU] / [!AYRINTI]. Bilinmeyen blok olağan kod bloğu kalır (Slack ve ses yolunda
// düz Markdown bozulmaz). Stil: gosterim.css (.md kabı, g-* bileşenleri; başka sayfalar da kullanabilir).
// Güvenlik: model çıktısı ve alıntılanan dış içerik çizilir. innerHTML YOK (her şey createElement/createTextNode), ham HTML
// geçmez, bağlantı yalnız http/https/mailto, görsel yalnız izinli kaynak (yerel /gelen /paylas /pwa, data:image, https; uzak
// görsel dokununca yüklenir: adresle veri sızdırma kapalı), şema Mermaid "strict" + yönergeler ayıklanır + SVG süzülür,
// boyutlar sınırlıdır (SINIR). Akış: metin her karede baştan çözülür ama DOM blok blok eşlenir; değişmeyen blok aynı
// düğümde kalır (titreme yok, şema/görsel yeniden yüklenmez); kapanmamış çit olağan kod bloğu olarak görünür.
// Artefakt tutamaçları (2026-12-10, Kütüphane): metindeki `artefakt:a_<16 onaltılı>` ve konsol derin bağlantısı
// (…/#kutuphane/a_…) önizleme kartına dönüşür; kart panelin /api/ortak/kutuphane/<id>/kart ucundan görününce istenir (küçük
// bellek), tıklanınca Kütüphane görüntüleyicisi yerinde açılır (yeni sekme yok). Yarım tutamaç (akış) düz metindir; kart
// alınamazsa düz çip kalır. Bu dosya başka modülü DURAĞAN içe almaz: masa bağlantısının izin listesinde yalnız /md.js vardır.
// Görev çipi (2026-12-14, 3. aşama Paket E): `[metin](gorev://G-12)` görev defterindeki başlıkla çipe döner (globalThis.maestroGorevler,
// gorevler.js); bağlantı DEĞİL düğmedir (gorev:// hiçbir yerde href olmaz), bilinmeyen kimlik düz metin, bozuk adres hiç tanınmaz.
// Tek istisna kod bloğu vurgusudur (2026-12-14): kt/gor-metin.js tembel import() ile, yalnız masa dışında ve ilk uygun blokta.
// Yanıt sonu öneri çipleri (2026-12-14, 4. aşama Paket G): ```oneri bloğu (satır başına bir söz) yalnız yanıtın SON bloğuysa, kapanmışsa
// ve konsolun kendi yanıt balonundaysa çip olur; tıklama yalnız BOŞ giriş kutusunu doldurur, GÖNDERMEZ. Masada, iç içe blokta ve açık
// onay / eylem kartı ya da posta önizlemesi varken çizilmez; ortadaki ve yarım blok hiç görünmez (ne çip ne kod bloğu).

// Otomatik onay açıkken kart neden yine çıktı (panel izin_istegi "neden"): kart başlığındaki kısa ad; bilinmeyen kod yazılmaz.
const ONAY_NEDEN = { koruma: 'onay kapısı korunur', tv_her_zaman: 'televizyon turu', her_zaman: 'her zaman sorulur', oto_disi: 'giden ileti / altyapı',
  dis_ileti: 'dışarıya ileti / yayın', beceri: 'beceri değişikliği', surum: 'güncelleme / imza', betik: 'betiğin içeriği görülemedi', uzakta: 'başında değilsiniz', sinirli_tur: 'masa turu' };
export function onayNedenYazi(n) { return Object.prototype.hasOwnProperty.call(ONAY_NEDEN, String(n || '')) ? ONAY_NEDEN[n] : ''; }
// Onay kartının metni: panelin `gosterim` alanı onaylanınca çalışacak girdinin tamamıdır; `komut` 3000 karakterde kesilen kısa satırdır ve
// yalnız gosterim yollamayan eski panelde kullanılır. Uzun metin önce kısaltılmış gösterilir: `uzun` iken "Tümünü göster"e basılmadan
// Onayla açılmaz. Görünmeyen ve yön değiştiren karakterler yazıya çevrilir, komut olduğundan başka görünmesin.
export const ONAY_KISA = 3000;
const GIZLI_KARAKTER = /[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f-\u009f\u061c\u200b-\u200f\u2028-\u202e\u2060-\u206f\ufeff]/g;
const gizliYazi = (c) => '⟦U+' + c.codePointAt(0).toString(16).toUpperCase().padStart(4, '0') + '⟧';
export function onayMetni(o) {
  const tam = typeof o.gosterim === 'string' && o.gosterim !== '', ham = tam ? o.gosterim : String(o.komut ?? '');
  const uzunluk = Number.isFinite(o.uzunluk) ? Math.max(o.uzunluk, ham.length) : ham.length;
  const kesik = tam ? o.kesik === true || uzunluk > ham.length : ham.length >= ONAY_KISA;
  const metin = ham.replace(GIZLI_KARAKTER, gizliYazi), sayi = (n) => n.toLocaleString('tr-TR');
  const uyari = [kesik ? (tam ? `Metnin ilk ${sayi(ham.length)} karakteri gösterilebiliyor, tamamı ${sayi(uzunluk)} karakter.` : 'Metnin tamamı gösterilemiyor.') : '',
    metin !== ham ? 'Metinde görünmeyen karakter var; ⟦U+…⟧ olarak yazıldı.' : ''].filter(Boolean).join(' ');
  return { metin, uzun: metin.length > ONAY_KISA, uzunluk, uyari };
}
// İç turun rozeti (panelin kullanici.ic alanı): beceri revize turu / rutin adımı; başka değer rozet vermez.
export function icRozet(ic) { return ic === 'beceri' ? 'BECERİ' : ic === 'rutin' ? 'RUTİN' : ''; }
// Yanıt balonunun rozeti (2026-12-13): SENSEI'nin yanıtı "SENSEI"; iç turun yanıtı (girdisi gibi) "BECERİ" / "RUTİN"; olağan yanıt rozetsiz.
export function yanitRozeti(karakter, ic) { return karakter === 'sensei' ? 'SENSEI' : icRozet(ic) || undefined; }
// Rozetin CSS anahtarı (data-rozet): sabit ASCII. "BECERİ".toLowerCase() "beceri̇" (U+0307) verir, CSS kuralı tutmaz.
const ROZET_ANAHTAR = { 'BECERİ': 'beceri', 'RUTİN': 'rutin' };
export function rozetAnahtari(ad) {
  const a = String(ad || '');
  return Object.prototype.hasOwnProperty.call(ROZET_ANAHTAR, a) ? ROZET_ANAHTAR[a] : a.toLowerCase();
}

export const SINIR = { blok: 400, tabloSatir: 200, tabloSutun: 12, kart: 6, cubuk: 12, baglanti: 12, kaynak: 12, gorsel: 12,
  semaKarakter: 6000, semaSatir: 120, veriGorsel: 2_000_000, derinlik: 3,
  artefaktBlok: 4, artefakt: 12,
  adim: 12, ilerleme: 8, durum: 3, oneri: 3, oneriKarakter: 60,
  kodKatla: 24, kodVurguKarakter: 20_000, kodVurguSatir: 400, vurguBellek: 50 };
export const MERMAID_YOL = '/mermaid-11.17.2.min.js';   // sabit sürüm, yerelden; yalnız ilk şemada yüklenir
const UZAK_GORSEL_OTOMATIK = false;                     // false: https görsel dokununca yüklenir

// Panelin verdiği genel ayar (/ws ilk iletisi ve /api/ayar: `genel`): saat = konsol saatinin dilimi, is = görev, posta ve belge
// saatlerinin dilimi (tanımsız: tarayıcının dilimi), ana_pc = ana bilgisayarın adı. Bu dosyayı içe almayan modüller aynı nesneyi
// globalThis.maestroGenel'den, çizim anında okur (ayrı bir modül dosyası masanın izin listesinde olmazdı).
export const GENEL = globalThis.maestroGenel || (globalThis.maestroGenel = { saat: undefined, is: undefined, ana_pc: 'Ana PC' });
export function genelUygula(o) {                        // değişti mi; bilinmeyen dilim yok sayılır (yanlış ayar saatleri bozmaz)
  if (!o || typeof o !== 'object') return false;
  const dilim = (x) => { if (typeof x !== 'string' || !x) return undefined; try { new Intl.DateTimeFormat('tr-TR', { timeZone: x }); return x; } catch { return undefined; } };
  const saat = dilim(o.saat_dilimi), yeni = { saat, is: dilim(o.is_saat_dilimi) || saat, ana_pc: (typeof o.ana_pc === 'string' && o.ana_pc.trim().slice(0, 60)) || 'Ana PC' };
  const degisti = Object.keys(yeni).some((k) => GENEL[k] !== yeni[k]);
  Object.assign(GENEL, yeni);
  return degisti;
}
export function saatBasligi(dilim) {                    // saatin ipucu: "Türkiye saati / Istanbul time"; dilim yoksa cihazın saati
  if (!dilim) return 'Bu cihazın saati / Local time';
  const p = new Intl.DateTimeFormat('tr-TR', { timeZone: dilim, timeZoneName: 'shortGeneric' }).formatToParts(new Date()).find((x) => x.type === 'timeZoneName');
  return ((p && p.value) || dilim).replace(/ Saati$/, ' saati') + ' / ' + dilim.split('/').pop().replace(/_/g, ' ') + ' time';
}

// ====================================================================================================== saf kısım (DOM yok)
const duz = (s) => String(s || '').toLocaleLowerCase('tr').replace(/[çğıöşüâîû]/g, (h) => ({ ç: 'c', ğ: 'g', ı: 'i', ö: 'o', ş: 's', ü: 'u', â: 'a', î: 'i', û: 'u' })[h]).trim();

export function guvenliAdres(u) {                       // http / https / mailto; değilse ''
  const s = String(u || '').trim();
  if (!s || s.length > 2000 || /[\s<>"'`\\\u0000-\u001f\u007f]/.test(s)) return '';
  return /^(https?:\/\/[^/?#@]+([/?#]|$)|mailto:[^@]+@[^@]+$)/i.test(s) ? s : '';
}
export function gorselAdres(u) {                        // {tur:'yerel'|'veri'|'uzak', adres} | null
  const s = String(u || '').trim();
  let m = /^\/?((?:gelen|paylas)\/[A-Za-z0-9._-]+\.(?:png|jpe?g|webp|gif)|pwa\/[A-Za-z0-9._-]+\.(?:png|jpe?g|webp|gif|svg))$/i.exec(s);
  if (m && !m[1].includes('..')) return { tur: 'yerel', adres: '/' + m[1] };
  if (/^data:image\/(?:png|jpeg|webp|gif);base64,[A-Za-z0-9+/]+=*$/.test(s)) return s.length <= SINIR.veriGorsel ? { tur: 'veri', adres: s } : null;
  if (/^https:\/\//i.test(s) && guvenliAdres(s)) return { tur: 'uzak', adres: s };
  return null;
}
export function siteAdi(adres) {                        // "https://www.anthropic.com/x" → "anthropic.com"
  const m = /^[a-z]+:\/\/([^/?#:]+)/i.exec(String(adres || ''));
  return m ? m[1].replace(/^www\./i, '').toLowerCase() : String(adres || '').replace(/^mailto:/i, '');
}

// ---- artefakt tutamacı ve kart modeli (saf) ----
export const ARTEFAKT_YOL = '/api/ortak/kutuphane/';
const A_KIMLIK = /^a_[0-9a-f]{16}$/;
const A_TUTAMAC = /^artefakt:(a_[0-9a-f]{16})$/, A_DERIN = /^https?:\/\/[^\s/?#@]+\/(?:\?[^\s#]*)?#kutuphane\/(a_[0-9a-f]{16})$/i;
export function artefaktKimligi(s) {                     // "artefakt:a_…" | "https://…/#kutuphane/a_…" | "a_…" → "a_…" | ''
  s = String(s || '').trim();
  const m = A_TUTAMAC.exec(s) || A_DERIN.exec(s);
  return m ? m[1] : A_KIMLIK.test(s) ? s : '';
}
export function artefaktBul(metin) {                     // metindeki tam tutamaçlar, sırayla ve yinelenmeden (yarım olan sayılmaz)
  const l = [], re = /(?:\bartefakt:|#kutuphane\/)(a_[0-9a-f]{16})(?![0-9A-Za-z_])/g; let m;
  while ((m = re.exec(String(metin || '')))) if (!l.includes(m[1])) l.push(m[1]);
  return l;
}
export const ARTEFAKT_TUR = { 'belge-pdf': { ad: 'PDF', renk: 'pdf', simge: 'belge' }, 'belge-docx': { ad: 'Word', renk: 'docx', simge: 'belge' },
  'tablo-xlsx': { ad: 'Excel', renk: 'xlsx', simge: 'tablo' }, 'sayfa-html': { ad: 'HTML', renk: 'html', simge: 'sayfa' }, 'tasarim-html': { ad: 'Tasarım', renk: 'html', simge: 'sayfa' },
  gorsel: { ad: 'Görsel', renk: 'gorsel', simge: 'gorsel' }, diger: { ad: 'Dosya', renk: 'diger', simge: 'belge' },
  // 2026-12-10: video ve koleksiyon kartı "DOSYA" etiketiyle çıkıyordu (seçicide "Video" yazarken)
  'video-mp4': { ad: 'Video', renk: 'diger', simge: 'belge' }, video: { ad: 'Video', renk: 'diger', simge: 'belge' }, koleksiyon: { ad: 'Koleksiyon', renk: 'diger', simge: 'belge' } };
export function boyutYazi(n) {                           // 49840 → "49 KB"; 1258291 → "1,2 MB"; geçersiz → ''
  n = Number(n); if (!Number.isFinite(n) || n < 0) return '';
  if (n < 1024) return n + ' B';
  if (n < 1024 * 1024) return Math.max(1, Math.round(n / 1024)) + ' KB';
  return (Math.round(n / 1024 / 1024 * 10) / 10).toLocaleString('tr-TR') + ' MB';
}
export function goreliZaman(iso, simdi) {                // "az önce" | "12 dk önce" | "3 sa önce" | "dün" | "4 gün önce" | "09.12.2026"
  const t = Date.parse(iso || ''); if (!Number.isFinite(t)) return '';
  const dk = Math.floor((simdi - t) / 60000);
  if (dk < 1) return 'az önce'; if (dk < 60) return dk + ' dk önce'; if (dk < 1440) return Math.floor(dk / 60) + ' sa önce';
  const gun = Math.floor(dk / 1440); if (gun === 1) return 'dün'; if (gun < 30) return gun + ' gün önce';
  const p = Object.fromEntries(new Intl.DateTimeFormat('tr-TR', { timeZone: GENEL.is, day: '2-digit', month: '2-digit', year: 'numeric' }).formatToParts(new Date(t)).map((x) => [x.type, x.value]));
  return `${p.day}.${p.month}.${p.year}`;
}
const basHarfler = (ad) => String(ad || '').trim().split(/\s+/).slice(0, 2).map((x) => [...x][0] || '').join('').toLocaleUpperCase('tr') || '?';
export function artefaktKartModeli(k, simdi) {            // servis kartı → gösterim modeli (her alan düz metin); geçersiz kart → null
  if (!k || typeof k !== 'object' || !A_KIMLIK.test(String(k.id || ''))) return null;
  const tur = ARTEFAKT_TUR[k.tur] || ARTEFAKT_TUR.diger, a = k.ajan && typeof k.ajan === 'object' ? k.ajan : {};
  const oniz = String(k.onizleme_url || ''), surum = Number.isInteger(k.surum) && k.surum > 0 ? k.surum : 1, sayfa = Number.isInteger(k.sayfa) && k.sayfa > 0 ? k.sayfa : 0;
  const ajanAd = String(a.ad || a.key || '').slice(0, 60);
  return { id: k.id, baslik: String(k.baslik || 'Adsız belge').slice(0, 200), tur: k.tur in ARTEFAKT_TUR ? k.tur : 'diger', turAdi: tur.ad, turRenk: tur.renk, simge: tur.simge,
    turUzun: String(k.tur_adi || tur.ad).slice(0, 40),
    ajan: { key: String(a.key || ''), ad: ajanAd, basHarf: basHarfler(ajanAd), avatar: /^https:\/\/[^\s"'<>]+$/.test(String(a.avatar_url || '')) ? a.avatar_url : '' },
    sirket: String(k.sirket || '').slice(0, 80), surum, surumYazi: 'v' + surum, zaman: goreliZaman(k.guncelleme, simdi), zamanTam: String(k.guncelleme || ''),
    boyut: boyutYazi(k.boyut), sayfa: sayfa ? sayfa + ' sayfa' : '', onizleme: oniz.startsWith(ARTEFAKT_YOL + k.id + '/onizleme') ? oniz : '',
    arsiv: k.durum === 'arsiv', ozet: String(k.ozet || '').slice(0, 400), etiketler: (Array.isArray(k.etiketler) ? k.etiketler : []).filter((x) => typeof x === 'string' && x).slice(0, 8).map((x) => x.slice(0, 40)),
    gorev: /^[A-Z][A-Z0-9]{1,9}-\d{1,7}$/.test(String(k.gorev || '')) ? k.gorev : '', gorevUrl: /^https:\/\/[^\s"'<>]+$/.test(String(k.gorev_url || '')) ? k.gorev_url : '',
    bicimler: (Array.isArray(k.bicimler) ? k.bicimler : []).filter((x) => /^[a-z0-9]{2,5}$/.test(String(x))).slice(0, 6) };
}
export function artefaktAltYazi(m) {                      // "Maestro · v2 · 12 dk önce"
  return [m.ajan.ad, m.surumYazi, m.zaman].filter(Boolean).join(' · ');
}

// Satır içi: `kod`, (kaynak çipleri), ![görsel](…), **kalın**, ~~çizili~~, [metin](adres), çıplak https://…, *eğik* / _eğik_
const BAG_H = String.raw`\[[^\]\n]+\]\(https?:\/\/[^\s)]+\)`;
const SATIR_ICI = new RegExp([
  '(`[^`\\n]+`)',
  `(\\(\\s*${BAG_H}(?:\\s*[,;·]\\s*${BAG_H})*\\s*\\))`,
  '(!\\[[^\\]\\n]*\\]\\([^\\s)]+\\))',
  '(\\*\\*[^*\\n]+?\\*\\*)',
  '(~~[^~\\n]+?~~)',
  '(\\[[^\\]\\n]+\\]\\((?:https?:\\/\\/|mailto:)[^\\s)]+\\))',
  '(https?:\\/\\/[^\\s<>()]+[^\\s<>().,;:!?\'"])',
  '(\\*[^*\\s][^*\\n]*?\\*)',
  '(\\b_[^_\\s][^_\\n]*?_\\b)',
  '(\\bartefakt:a_[0-9a-f]{16}(?![0-9A-Za-z_]))',
  '(\\[@[^\\]\\n]{1,60}\\]\\(agent:\\/\\/[A-Za-z0-9._-]{1,64}\\))',
  '(\\[[^\\]\\n]{1,200}\\]\\(gorev:\\/\\/G-[1-9][0-9]{0,8}\\))',   // görev anması (3. aşama): SON seçenek, öbür grupların numarası kaymaz
].join('|'), 'g');
// ---- ajan etiketi (2026-12-10): `[@Ad Soyad](agent://kimlik)` ya da bilinen bir ajanın `@Ad Soyad` yazımı çipe döner. Liste konsoldan
// gelir (etiket.js → ajanlariBildir; md.js modül içe almaz). Bilinmeyen ad düz metin kalır; akışta ad tamamlanınca çipe döner.
let AJANLAR = [];                                         // [{key, ad, avatar, d, id}] uzun ad önce
const AJAN_HARF = { 'ı': 'i', 'İ': 'i', 'I': 'i', 'ş': 's', 'Ş': 's', 'ğ': 'g', 'Ğ': 'g', 'ü': 'u', 'Ü': 'u', 'ö': 'o', 'Ö': 'o', 'ç': 'c', 'Ç': 'c', 'â': 'a', 'î': 'i', 'û': 'u' };
const ajanDuz = (s) => String(s || '').replace(/[ıİIşŞğĞüÜöÖçÇâîû]/g, (c) => AJAN_HARF[c]).toLowerCase();
export function ajanlariBildir(liste) {
  AJANLAR = (Array.isArray(liste) ? liste : []).filter((k) => k && /^[a-z0-9][a-z0-9._-]{0,39}$/.test(String(k.key || '')) && k.ad).slice(0, 200)
    .map((k) => ({ key: k.key, ad: String(k.ad).slice(0, 60), avatar: /^https:\/\/[^\s"'<>]+$/.test(String(k.avatar || '')) ? k.avatar : '', d: ajanDuz(k.ad), id: String(k.engine_id || '') }))
    .sort((a, b) => b.ad.length - a.ad.length);
}
const AJAN_SINIR = /[\p{L}\p{N}_]/u;
function ajanBol(v) {                                     // düz metin → [metin | ajan] parçaları (bilinen "@Ad Soyad" yazımları)
  if (!AJANLAR.length || !v.includes('@')) return null;
  const d = ajanDuz(v), l = []; let son = 0;
  for (let i = d.indexOf('@'); i >= 0; i = d.indexOf('@', i + 1)) {
    if (i > 0 && AJAN_SINIR.test(v[i - 1])) continue;
    const k = AJANLAR.find((x) => d.startsWith(x.d, i + 1) && !AJAN_SINIR.test(v[i + 1 + x.d.length] || ' '));
    if (!k) continue;
    if (i > son) l.push({ t: 'metin', v: v.slice(son, i) });
    l.push({ t: 'ajan', key: k.key, ad: k.ad, avatar: k.avatar }); son = i + 1 + k.d.length; i = son - 1;
  }
  if (!l.length) return null;
  if (son < v.length) l.push({ t: 'metin', v: v.slice(son) });
  return l;
}
const bagCoz = (s) => { const k = /^\[([^\]]+)\]\((.+)\)$/.exec(s); return k ? { ad: k[1], adres: guvenliAdres(k[2]) } : null; };
export function mdSatirIci(metin, derinlik = 0) {
  metin = String(metin == null ? '' : metin);
  if (derinlik > 4) return [{ t: 'metin', v: metin }];
  const cikti = [], re = new RegExp(SATIR_ICI.source, 'g'); let son = 0, m;   // her çağrıya ayrı sayaç (özyineleme)
  const yaz = (v) => { if (v) { const o = cikti[cikti.length - 1]; if (o && o.t === 'metin') o.v += v; else cikti.push({ t: 'metin', v }); } };
  while ((m = re.exec(metin))) {
    yaz(metin.slice(son, m.index));
    const s = m[0];
    if (m[1]) { const a = artefaktKimligi(s.slice(1, -1)); cikti.push(a ? { t: 'artefakt', id: a } : { t: 'kod', v: s.slice(1, -1) }); }
    else if (m[2]) {
      const o = (s.match(new RegExp(BAG_H, 'g')) || []).map(bagCoz).filter((b) => b && b.adres);
      if (o.length) cikti.push({ t: 'cipler', o }); else yaz(s);
    } else if (m[3]) { const k = /^!\[([^\]]*)\]\((.+)\)$/.exec(s); cikti.push({ t: 'gorsel', alt: k[1], adres: k[2] }); }
    else if (m[4]) cikti.push({ t: 'kalin', c: mdSatirIci(s.slice(2, -2), derinlik + 1) });
    else if (m[5]) cikti.push({ t: 'cizili', c: mdSatirIci(s.slice(2, -2), derinlik + 1) });
    else if (m[6]) { const b = bagCoz(s), a = b && artefaktKimligi(b.adres); if (a) cikti.push({ t: 'artefakt', id: a, ad: b.ad }); else if (b && b.adres) cikti.push({ t: 'bag', v: b.ad, adres: b.adres }); else yaz(s); }
    else if (m[7]) { const a = guvenliAdres(s), k = artefaktKimligi(s); if (k) cikti.push({ t: 'artefakt', id: k }); else if (a) cikti.push({ t: 'bag', v: s, adres: a }); else yaz(s); }
    else if (m[10]) cikti.push({ t: 'artefakt', id: s.slice(9) });
    else if (m[11]) { const k = /^\[@([^\]]+)\]\(agent:\/\/(.+)\)$/.exec(s), a = k && AJANLAR.find((x) => x.key === k[2] || (x.id && x.id === k[2]) || x.d === ajanDuz(k[1].trim()));
      if (a) cikti.push({ t: 'ajan', key: a.key, ad: a.ad, avatar: a.avatar }); else yaz(k ? '@' + k[1] : s); }
    else if (m[12]) { const k = /^\[([^\]]+)\]\(gorev:\/\/(G-[1-9][0-9]{0,8})\)$/.exec(s); cikti.push({ t: 'gorev', id: k[2], ad: k[1] }); }   // kimliği yalnız tam kalıp
    else cikti.push({ t: 'egik', c: mdSatirIci(s.slice(1, -1), derinlik + 1) });
    son = m.index + s.length;
  }
  yaz(metin.slice(son));
  if (!AJANLAR.length) return cikti;
  return cikti.flatMap((p) => (p.t === 'metin' && ajanBol(p.v)) || [p]);
}

const hucreler = (s) => { const h = [], t = s.trim().replace(/^\|/, '').replace(/\|$/, ''); let b = '', kod = false;
  for (let i = 0; i < t.length; i++) { const c = t[i];
    if (c === '\\' && t[i + 1] === '|') { b += '|'; i++; } else if (c === '`') { kod = !kod; b += c; } else if (c === '|' && !kod) { h.push(b.trim()); b = ''; } else b += c; }
  h.push(b.trim()); return h; };
const TABLO_AYRAC = /^\s*\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?\s*$/;
const LISTE = /^(\s*)([-*•]|\d{1,3}[.)])\s+(.*)$/;
const CIT_AC = /^\s*(`{3,})\s*([^\s`]*)\s*([^`]*)$/;
const BLOK_ADI = { mermaid: 'sema', sema: 'sema', diyagram: 'sema', kartlar: 'kartlar', kart: 'kartlar', cards: 'kartlar',
  cubuk: 'cubuk', cubuklar: 'cubuk', bar: 'cubuk', bars: 'cubuk', baglantilar: 'baglantilar', baglanti: 'baglantilar', links: 'baglantilar',
  kaynaklar: 'kaynaklar', kaynak: 'kaynaklar', sources: 'kaynaklar',
  adimlar: 'adimlar', adim: 'adimlar', ilerleme: 'ilerleme', durum: 'durum',   // yeni üç blokta İngilizce ad yok (üçüncü tarafın aynı adlı kod bloğu çevrilmez)
  oneri: 'oneri' };                                                             // yanıt sonu öneri satırları (4. aşama; yalnız Türkçe ad)
const NOT_TURU = { not: 'not', note: 'not', bilgi: 'not', info: 'not', uyari: 'uyari', warning: 'uyari', dikkat: 'uyari', caution: 'uyari',
  ipucu: 'ipucu', tip: 'ipucu', onemli: 'onemli', important: 'onemli', ayrinti: 'ayrinti', ayrintilar: 'ayrinti', detay: 'ayrinti', details: 'ayrinti' };
export const NOT_BASLIK = { not: 'Not', uyari: 'Uyarı', ipucu: 'İpucu', onemli: 'Önemli', ayrinti: 'Ayrıntı' };
const alanlar = (s) => s.replace(/^\s*[-*•]\s+/, '').split('|').map((x) => x.trim());
const satirlari = (v) => String(v || '').split('\n').map((s) => s.trim()).filter(Boolean);

export function sayiCoz(s) {                             // "1.234,5" "0.042" "$0,17" "420 ms" "%12" → sayı | NaN
  const m = /[-−]?\d[\d.,]*/.exec(String(s || '')); if (!m) return NaN;
  let t = m[0].replace('−', '-').replace(/[.,]+$/, '');
  if (/^-?[1-9]\d{0,2}(\.\d{3})+(,\d+)?$/.test(t)) t = t.replace(/\./g, '').replace(',', '.');
  else if (/^-?\d{1,3}(,\d{3})+(\.\d+)?$/.test(t)) t = t.replace(/,/g, '');
  else t = t.replace(',', '.');
  return Number(t);
}
export function kartlarCoz(v) {                          // etiket | değer | alt yazı
  const o = [];
  for (const s of satirlari(v)) { const a = alanlar(s); if (a.length >= 2 && a[1]) o.push({ etiket: a[0], deger: a[1], alt: a.slice(2).join(' · ') }); }
  return o.length ? o.slice(0, SINIR.kart) : null;
}
export function cubukCoz(v, baslik) {                    // ad | değer | birim [*]  +  not: …  +  iyi: düşük|yüksek  (+ çizgisiz satır: başlık)
  const c = { baslik: String(baslik || '').trim(), not: '', iyi: '', o: [] };
  for (const s of satirlari(v)) {
    const k = /^(not|iyi|baslik|başlık)\s*:\s*(.*)$/i.exec(s);
    if (k) { const ad = duz(k[1]); if (ad === 'not') c.not = k[2]; else if (ad === 'iyi') c.iyi = /^(d|az|k|low|min)/.test(duz(k[2])) ? 'dusuk' : 'yuksek'; else c.baslik = k[2]; continue; }
    if (!s.includes('|')) { if (!c.o.length && !c.baslik) c.baslik = s.replace(/^#+\s*/, ''); continue; }
    let vurgu = false; const a = alanlar(s).map((x) => { if (/\*$/.test(x) && !/\*\*$/.test(x)) { vurgu = true; return x.slice(0, -1).trim(); } return x; });
    if (/^\*\*.+\*\*$/.test(a[0])) vurgu = true;
    const deger = sayiCoz(a[1]); if (!a[0] || !Number.isFinite(deger)) continue;
    c.o.push({ ad: a[0].replace(/^\*\*(.*)\*\*$/, '$1'), deger, yazi: [a[1], a[2] || ''].filter(Boolean).join(' '), vurgu });
  }
  if (!c.o.length) return null;
  c.o = c.o.slice(0, SINIR.cubuk);
  if (c.iyi && !c.o.some((x) => x.vurgu)) { const d = c.o.map((x) => x.deger), hedef = c.iyi === 'dusuk' ? Math.min(...d) : Math.max(...d); c.o.find((x) => x.deger === hedef).vurgu = true; }
  if (c.iyi && !c.not) c.not = c.iyi === 'dusuk' ? 'düşük olan daha iyi' : 'yüksek olan daha iyi';
  const enb = Math.max(...c.o.map((x) => Math.abs(x.deger))) || 1;
  for (const x of c.o) x.oran = Math.max(2, Math.round(Math.abs(x.deger) / enb * 1000) / 10);
  return c;
}
export function baglantilarCoz(v) {                      // simge | başlık | açıklama | adres   (simge ve açıklama isteğe bağlı)
  const o = [];
  for (const s of satirlari(v)) {
    const a = alanlar(s), i = a.findLastIndex((x) => guvenliAdres(x)); if (i < 0) continue;
    const adres = guvenliAdres(a[i]), on = a.slice(0, i).filter(Boolean); let simge = '';
    if (on.length > 1 && [...on[0]].length <= 4 && !/^[\p{L}\p{N}]{3,}$/u.test(on[0])) simge = on.shift();
    o.push({ simge, baslik: on[0] || siteAdi(adres), aciklama: on.slice(1).join(' · '), adres });
  }
  return o.length ? o.slice(0, SINIR.baglanti) : null;
}
export function kaynaklarCoz(v) {                        // ad | adres   ya da   adres   ya da   [ad](adres)
  const o = [];
  for (const s of satirlari(v)) {
    const b = /\[([^\]]+)\]\(([^\s)]+)\)/.exec(s);
    if (b) { const adres = guvenliAdres(b[2]); if (adres) o.push({ ad: b[1], adres }); continue; }
    const a = alanlar(s), i = a.findLastIndex((x) => guvenliAdres(x)); if (i < 0) continue;
    o.push({ ad: a.slice(0, i).filter(Boolean).join(' ') || siteAdi(a[i]), adres: guvenliAdres(a[i]) });
  }
  return o.length ? o.slice(0, SINIR.kaynak) : null;
}

// Adımlar, ilerleme, durum özeti (2026-12-14, etkileşimli sohbet 1. aşama): yalnız gösterim, eylem yok. Satır kuralı cubukCoz'unki:
// `|` içermeyen ilk satır (bloğun başlığı yoksa) başlıktır; sonraki çizgisiz satırlar yok sayılır. Durum alanı sözcük ya da simgedir.
const alanAnahtari = (s) => duz(String(s || '').replace(/[*`_]/g, '')).replace(/️/g, '');
const ADIM_DURUM = { tamam: 'tamam', bitti: 'tamam', ok: 'tamam', tamamlandi: 'tamam', done: 'tamam', '✓': 'tamam', '✔': 'tamam', '✅': 'tamam', '☑': 'tamam',
  suruyor: 'suruyor', calisiyor: 'suruyor', devam: 'suruyor', 'devam ediyor': 'suruyor', running: 'suruyor', '⏳': 'suruyor', '▶': 'suruyor', '🔄': 'suruyor',
  bekliyor: 'bekliyor', sirada: 'bekliyor', pending: 'bekliyor', '○': 'bekliyor', '⏸': 'bekliyor',
  hata: 'hata', basarisiz: 'hata', failed: 'hata', error: 'hata', '✗': 'hata', '✘': 'hata', '❌': 'hata',
  atlandi: 'atlandi', skipped: 'atlandi', '⏭': 'atlandi' };
export function adimDurumu(s) { const k = alanAnahtari(s); return Object.hasOwn(ADIM_DURUM, k) ? ADIM_DURUM[k] : ''; }   // 'tamam'|'suruyor'|'bekliyor'|'hata'|'atlandi'|''
// Satırlar → alan dizileri. Tablo alışkanlığı hoş görülür: baştaki / sondaki tek `|` atılır, ayraç satırı (yalnız - : | ve boşluk)
// ve ilk satırdaki alan adları başlığı (ör. `durum | başlık | sonuç`) atlanır.
const blokAlanlari = (s) => alanlar(String(s).replace(/^\s*\|\s*/, '').replace(/\s*\|\s*$/, ''));
function blokSatirlari(v, c, adlar) {
  const l = [];
  for (const s of satirlari(v)) {
    if (/^[\s|:-]+$/.test(s)) continue;
    if (!s.includes('|')) { if (!l.length && !c.baslik) c.baslik = s.replace(/^#+\s*/, ''); continue; }
    const a = blokAlanlari(s);
    if (!l.length && a.length === adlar.length && a.every((x, i) => alanAnahtari(x) === adlar[i])) continue;
    l.push(a);
  }
  return l;
}
export function adimlarCoz(v, baslik) {                  // durum | başlık | sonuç   (ilk alan durum değilse: başlık | sonuç, durum "bekliyor")
  const c = { baslik: String(baslik || '').trim(), o: [], fazla: 0 };
  for (const a of blokSatirlari(v, c, ['durum', 'baslik', 'sonuc'])) {
    const d = adimDurumu(a[0]), [durum, ad, kalan] = d ? [d, a[1], a.slice(2)] : ['bekliyor', a[0], a.slice(1)];
    if (ad) c.o.push({ durum, baslik: ad, sonuc: kalan.filter(Boolean).join(' · ') });
  }
  if (!c.o.length) return null;
  c.fazla = Math.max(0, c.o.length - SINIR.adim); c.o = c.o.slice(0, SINIR.adim);
  return c;
}
const YUZDE_SOZ = { bitti: 100, tamam: 100, tamamlandi: 100, done: 100, hata: -1, basarisiz: -1, failed: -1, error: -1 };
export function yuzdeCoz(s) {                            // "60" "%60" "3/5" "bitti" "hata" → {yuzde: 0-100 | null, durum} | null (anlık görüntü; canlı değil)
  const k = alanAnahtari(s), soz = Object.hasOwn(YUZDE_SOZ, k) ? YUZDE_SOZ[k] : 0;
  if (soz === -1) return { yuzde: null, durum: 'hata' };
  const kesir = /^[^\d]*(\d[\d.,]*)\s*\/\s*(\d[\d.,]*)/.exec(String(s || ''));   // "3/5" kesirdir, yüzde değil: orana çevrilir (3/5 → 60)
  const n = soz === 100 ? 100 : kesir ? (sayiCoz(kesir[2]) > 0 ? sayiCoz(kesir[1]) / sayiCoz(kesir[2]) * 100 : NaN) : sayiCoz(s);
  if (!Number.isFinite(n)) return null;
  // 100'ün altı hiçbir zaman %100 ya da "tamam" görünmez: aşağı yuvarlanır (en çok 99; 0 < n < 1 → 1); durum gerçek değerden
  const y = n >= 100 ? 100 : n <= 0 ? 0 : Math.min(99, Math.max(1, Math.floor(n)));
  return { yuzde: y, durum: n >= 100 ? 'tamam' : n <= 0 ? 'bekliyor' : 'suruyor' };
}
export function ilerlemeCoz(v, baslik) {                 // ad | iş | yüzde   (iki alan: ad | yüzde); yüzdesi çözülemeyen satır atlanır
  const c = { baslik: String(baslik || '').trim(), o: [], fazla: 0 };
  for (const a of blokSatirlari(v, c, ['ad', 'is', 'yuzde'])) {
    const y = yuzdeCoz(a.length >= 3 ? a[2] : a[1]);
    if (a[0] && y) c.o.push({ ad: a[0], is: a.length >= 3 ? a[1] : '', ...y });
  }
  if (!c.o.length) return null;
  c.fazla = Math.max(0, c.o.length - SINIR.ilerleme); c.o = c.o.slice(0, SINIR.ilerleme);
  return c;
}
const DURUM_TUR = { iyi: 'iyi', saglikli: 'iyi', ok: 'iyi', good: 'iyi', yesil: 'iyi', '✅': 'iyi', '🟢': 'iyi',
  uyari: 'uyari', warning: 'uyari', warn: 'uyari', dikkat: 'uyari', sari: 'uyari', '⚠': 'uyari', '🟡': 'uyari',
  kritik: 'kritik', critical: 'kritik', hata: 'kritik', error: 'kritik', kirmizi: 'kritik', '❌': 'kritik', '🔴': 'kritik' };
export const DURUM_AD = { iyi: 'İyi', uyari: 'Uyarı', kritik: 'Kritik' };
export function durumCoz(v, baslik) {                    // tür | sayı | etiket   (tür başına tek satır; sayısı çözülemeyen ya da türü bilinmeyen satır atlanır)
  const c = { baslik: String(baslik || '').trim(), o: [] };
  for (const a of blokSatirlari(v, c, ['tur', 'sayi', 'etiket'])) {
    const k = alanAnahtari(a[0]), tur = Object.hasOwn(DURUM_TUR, k) ? DURUM_TUR[k] : '';
    if (!tur || c.o.some((x) => x.tur === tur) || !Number.isFinite(sayiCoz(a[1]))) continue;
    c.o.push({ tur, sayi: a[1], etiket: a.slice(2).filter(Boolean).join(' · ') });
  }
  return c.o.length ? { ...c, o: c.o.slice(0, SINIR.durum) } : null;
}

// Yanıt sonu öneri satırları (2026-12-14, 4. aşama Paket G). Satır = patronun yazacağı kısa söz; çipte görünen ile kutuya giden AYNIDIR
// (gizli yük yok, `|` ile ikinci alan yok). Satır önce NFKC ile normalleşir (tam genişlik harf düz harfe döner; çipte de o hâli görünür).
// İlk SINIR.oneri dolu satır alınır (fazlası atılır); baştaki madde işareti atılır, boşluk tekleşir; SINIR.oneriKarakter'i aşan satır
// KESİLMEZ, atılır (kesik öneri yanlış söz olur). Çizilmeyen satırlar: onay / ret / eylem sözü geçen (çip açık bir soruya hazır yanıt
// değildir: CLAUDE.md "söylemediği sözü ağzına koymam"), bağlantı, komut, köşeli ya da açılı ayraç, kart / görev kimliği ve `eylem:`, `|`,
// Latin dışı harf (Kiril, Yunan benzerleri), birleşen im, görünmez / yön denetim karakteri içeren. Şüphede atılır: çip yalnız öneridir.
const ONAY_EK = String.raw`(?:[ae](?:l[iu]m|y[iu]m)|[iu]n(?:[iu]z)?|[iu]yor\p{L}*|[aeiu]r(?:[iu]m|[iu]z)?|s[ae]n[ae]|[ae]bil\p{L}*|[iu][ln]?s[iu]n|[dt][iu][mkr]?|m[ae]l[iu]\p{L}*|[iu]ver\p{L}*)?`;
// İlk sözcük kuralı (ünlemler ve kısa onaylar): peki, aynen, olsun, devam, yap… yalnız satırın başında.
const ONAY_SOZ = new RegExp(String.raw`^(?:(?:evet|hayir|onay|kabul|vazgec)\p{L}*|peki|aynen|olsun|ok|okey|okay|(?:gonder|yap|sil|tamam|olur)` + ONAY_EK
  + String.raw`|devam(?=[^\p{L}\p{N}]*$)|devam\s+e[dt]` + ONAY_EK + String.raw`)(?![\p{L}\p{N}])`, 'u');
// Yüksek riskli kökler (gözden geçirme şartı 1): satırın HERHANGİ bir sözcüğünün başında geçerse (ek almış biçimler dahil) satır atılır.
// `her`: kökten sonra ne gelirse gelsin; `ekli`: yalnız fiil çekimiyle (kurum / kural / kurul, silah / silindir, iletişim, tamamını, olursa
// geçer); `tam`: yalnız tam sözcük (İngilizce ekleriyle); taşı (taşıt geçer), uygula (uygulama geçer); `obek`: çok sözcüklü kalıp, son
// sözcüğü fiil çekimiyle (ileti: "WhatsApp'tan yaz", "e-posta at"; yönelme hâlinden sonra "yaz": "Müşteriye yaz"; "Özet yaz" geçer).
export const ONERI_KOK = {
  her: ['onay', 'kabul', 'redd', 'iptal', 'vazgec', 'evet', 'hayir', 'gonder', 'yolla', 'postala', 'kaldir', 'ode', 'havale', 'transfer', 'bagis',
    'siparis', 'satin\\s+al', 'para\\p{L}*\\s+cek', 'yayinla', 'paylas', 'kapat', 'durdur', 'baslat', 'aktar', 'degistir', 'guncelle', 'kaydet',
    'onar', 'sifirla', 'temizle', 'bosalt', 'formatla', 'deploy', 'restart', 'reboot', 'approve', 'confirm'],
  ekli: ['kur', 'sil', 'ilet', 'tamam', 'olur'],
  tam: ['red', 'ret', 'yes', 'no', 'ok', 'okay', 'okey', 'send(?:s|ing)?', 'delete[ds]?', 'pay(?:s|ing)?', 'cancel(?:l?ed|l?ing|s)?'],
  obek: ['(?:yayin|canli)\\p{L}*\\s+al', '(?:yetki|erisim|izin)\\p{L}*\\s+ver', 'rol\\p{L}*\\s+(?:\\p{L}+\\s+){0,2}ata\\p{L}*',
    "(?:whatsapp|e-?posta|mail|sms|tweet|mesaj)[\\p{L}'’]*\\s+(?:\\p{L}+\\s+)?(?:at|yaz)", "\\p{L}+['’]?y?[ae]\\s+yaz"] };
const RISK = new RegExp(String.raw`(?:^|[^\p{L}\p{N}])(?:` + ONERI_KOK.her.join('|') + String.raw`|tasi(?!t)|uygula(?!m)|(?:` + ONERI_KOK.ekli.join('|') + ')' + ONAY_EK
  + String.raw`(?![\p{L}\p{N}])|(?:` + ONERI_KOK.tam.join('|') + String.raw`)(?![\p{L}\p{N}])|(?:` + ONERI_KOK.obek.join('|') + ')' + ONAY_EK + String.raw`(?![\p{L}\p{N}]))`, 'u');
const nfkc = (s) => String(s == null ? '' : s).normalize('NFKC');
export function onaySozu(s) {                            // "Evet, gönder" "Lütfen onaylıyorum" "Taslağı gönder" "Kurun" → true; "Kurum imzasını göster" → false
  const d = duz(nfkc(s));
  return ONAY_SOZ.test(d.replace(/^[^\p{L}\p{N}]+/u, '')) || RISK.test(d);
}
const ONERI_YASAK = new RegExp([
  String.raw`[a-z][a-z0-9+.-]*:\/\/|\bwww\.|mailto:|artefakt:|\]\(`,                     // bağlantı
  String.raw`[\u0060|]|\$\(|&&|^(?:[$#>/]|sudo\s)|\bmaestro-[a-z]|(?:^|\s)--?[a-z]`,    // komut, kod (ters tırnak), `|` (ikinci alan / boru)
  String.raw`[[\]\u00ab\u00bb\u2039\u203a\u3008-\u300f\u3010\u3011\uff3b\uff3d]`,          // köşeli, açılı, tam genişlikli ayraç
  String.raw`(?:^|[^\p{L}\p{N}])(?:eylem\s*:|[kgo]-\d)`,                       // etikete benzeyen: `eylem:`, K-1, G-3, O-17
  String.raw`\p{M}|(?=\p{L})\P{Script=Latin}`,                                // Latin dışı harf, birleşen im
  String.raw`[\u0000-\u001f\u007f-\u009f\u00ad\u061c\u180e\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufeff\ufff9-\ufffb\u{e0000}-\u{e007f}]`,   // görünmez, yön denetimi
].join('|'), 'iu');
export function oneriCoz(v) {                             // ```oneri gövdesi → [söz] (boş olabilir)
  const o = [];
  for (const ham of satirlari(v).slice(0, SINIR.oneri)) {
    const s = nfkc(ham).replace(/^(?:[-*•]|\d{1,2}[.)])\s+/, '').replace(/\s+/g, ' ').trim();
    if (!/\p{L}/u.test(s) || [...s].length > SINIR.oneriKarakter || ONERI_YASAK.test(s) || onaySozu(s) || o.includes(s)) continue;   // harfsiz (👍 ✅ !!! 1): hazır yanıt
    o.push(s);
  }
  return o;
}
export function oneriSil(metin) {                         // düz metin yüzeyi (masa altyazısı): ```oneri bloğu kapanışıyla çıkar; akışta yarımsa sona dek
  const s = String(metin || '').replace(/\r\n?/g, '\n').split('\n'), l = [];
  for (let i = 0; i < s.length; i++) {
    const c = CIT_AC.exec(s[i]);
    if (!c || BLOK_ADI[duz(c[2])] !== 'oneri') { l.push(s[i]); continue; }
    const kapa = new RegExp('^\\s*`{' + c[1].length + ',}\\s*$');
    while (i + 1 < s.length && !kapa.test(s[i + 1])) i++;
    i++;                                                  // kapanış satırı da gider
  }
  return l.join('\n');
}

// Tablo hücreleri: ✓ ✗ — simgeleri her zaman; evet/hayır sözleri yalnız "mantıksal" sütunda (başlığı ? ile biten ya da bütün
// hücreleri evet/hayır olan sütun). Sayı sütunu sağa yaslanır (ayraç satırındaki hizalama önce gelir).
const IS_EVET = /^(?:✅|✓|✔|☑|🟢)\uFE0F?$/u, IS_HAYIR = /^(?:❌|✗|✘|✕|✖|×|🔴)\uFE0F?$/u, IS_YOK = /^(?:—|–|-|−)$/, IS_KISMI = /^(?:~|≈|🟡|⚠)\uFE0F?$/u;
const SOZ = { evet: 'evet', var: 'evet', yes: 'evet', true: 'evet', dogru: 'evet', hayir: 'hayir', yok: 'hayir', no: 'hayir', false: 'hayir', yanlis: 'hayir', kismen: 'kismi', kismi: 'kismi', sinirli: 'kismi', partial: 'kismi' };
const yalin = (h) => String(h || '').replace(/^\*\*(.*)\*\*$/, '$1').trim();
export function hucreSimgesi(h, mantiksal) {              // 'evet' | 'hayir' | 'yok' | 'kismi' | ''
  const s = yalin(h);
  if (IS_EVET.test(s)) return 'evet'; if (IS_HAYIR.test(s)) return 'hayir'; if (IS_YOK.test(s)) return 'yok'; if (IS_KISMI.test(s)) return 'kismi';
  return mantiksal ? (SOZ[duz(s)] || '') : '';
}
const SAYI_HUCRE = /^[+\-−~≈<>]?\s*[$€₺£%]?\s*\d[\d.,\s]*\s*(?:%|[A-Za-zçğıöşüÇĞİÖŞÜµ₺$€£°/]{1,8})?$/;
export function tabloBilgisi(bas, satir, hiza = []) {     // sütun başına {hiza, mantiksal}
  return bas.map((b, k) => {
    const dolu = satir.map((s) => yalin(s[k])).filter((h) => h && !IS_YOK.test(h));
    const mantiksal = /\?\s*(\*\*)?$/.test(b) || (dolu.length > 0 && dolu.every((h) => hucreSimgesi(h, true)) && dolu.some((h) => SOZ[duz(h)]));
    const sayi = dolu.length > 0 && dolu.every((h) => SAYI_HUCRE.test(h));
    return { hiza: hiza[k] || (sayi ? 'sag' : ''), mantiksal };
  });
}

// Bloklar: baslik | kod{dil,v,kapali} | sema | kartlar | cubuk | baglantilar | kaynaklar | adimlar | ilerleme | durum | cizgi | liste | tablo{bas,hiza,satir}
//          | alinti{v} | not{tur,baslik,v} | ayrinti{baslik,v} | p | oneri{o} (yalnız son blok)
export function mdBloklar(metin) {
  const satirlar = String(metin || '').replace(/\r\n?/g, '\n').split('\n'), b = [];
  const tabloBasi = (i) => satirlar[i].includes('|') && i + 1 < satirlar.length && TABLO_AYRAC.test(satirlar[i + 1]) && satirlar[i + 1].includes('-');
  let i = 0;
  while (i < satirlar.length && b.length < SINIR.blok) {
    const s = satirlar[i];
    if (!s.trim()) { i++; continue; }
    const cit = CIT_AC.exec(s);
    if (cit) {
      const g = [], kapa = new RegExp('^\\s*`{' + cit[1].length + ',}\\s*$'), son = i === satirlar.length - 1; i++;
      while (i < satirlar.length && !kapa.test(satirlar[i])) g.push(satirlar[i++]);
      const kapali = i < satirlar.length; i++;         // kapanış akışta henüz gelmemiş olabilir
      // öneri satırları: yalnız kapanmış blok; yarımı (adı "o", "on", "one", "oner" diye yazılmakta olan son çit satırı dahil) ne çip ne kod
      // bloğu olur. Adsız son çit satırı (```) eskisi gibi yarım kod bloğudur: ad gelince kalkar.
      if (BLOK_ADI[duz(cit[2])] === 'oneri' || (son && cit[2] && 'oneri'.startsWith(duz(cit[2])))) { if (kapali) b.push({ t: 'oneri', o: oneriCoz(g.join('\n')) }); continue; }
      const v = g.join('\n'), tur = kapali ? BLOK_ADI[duz(cit[2])] : null;
      let ozel = null;
      if (tur === 'sema') ozel = v.trim() && v.length <= SINIR.semaKarakter && g.length <= SINIR.semaSatir && !semaGorselli(v) ? { t: 'sema', v } : null;
      else if (tur === 'kartlar') { const o = kartlarCoz(v); ozel = o && { t: 'kartlar', o }; }
      else if (tur === 'cubuk') { const c = cubukCoz(v, cit[3]); ozel = c && { t: 'cubuk', ...c }; }
      else if (tur === 'baglantilar') { const o = baglantilarCoz(v); ozel = o && { t: 'baglantilar', o }; }
      else if (tur === 'kaynaklar') { const o = kaynaklarCoz(v); ozel = o && { t: 'kaynaklar', o }; }
      else if (tur === 'adimlar') { const c = adimlarCoz(v, cit[3]); ozel = c && { t: 'adimlar', ...c }; }
      else if (tur === 'ilerleme') { const c = ilerlemeCoz(v, cit[3]); ozel = c && { t: 'ilerleme', ...c }; }
      else if (tur === 'durum') { const c = durumCoz(v, cit[3]); ozel = c && { t: 'durum', ...c }; }
      b.push(ozel || { t: 'kod', dil: cit[2], v, kapali }); continue;
    }
    const bas = /^(#{1,6})\s+(.*?)\s*#*$/.exec(s);
    if (bas) { b.push({ t: 'baslik', d: bas[1].length, v: bas[2] }); i++; continue; }
    if (/^\s*([-*_])\s*(\1\s*){2,}$/.test(s)) { b.push({ t: 'cizgi' }); i++; continue; }
    if (tabloBasi(i)) {
      const basliklar = hucreler(s).slice(0, SINIR.tabloSutun), sat = [];
      const hiza = hucreler(satirlar[i + 1]).map((h) => (/^:-+:$/.test(h) ? 'orta' : /-:$/.test(h) ? 'sag' : /^:-/.test(h) ? 'sol' : ''));
      i += 2;
      while (i < satirlar.length && satirlar[i].includes('|') && satirlar[i].trim()) sat.push(hucreler(satirlar[i++]));
      b.push({ t: 'tablo', bas: basliklar, hiza, satir: sat }); continue;
    }
    if (LISTE.test(s)) {
      const o = [], sirali = /^\s*\d/.test(s);
      while (i < satirlar.length) {
        const m = LISTE.exec(satirlar[i]);
        if (m) {
          const is = /^\[([ xX])\]\s+(.*)$/.exec(m[3]), oge = { d: Math.min(3, Math.floor(m[1].replace(/\t/g, '  ').length / 2)), v: is ? is[2] : m[3] };
          if (is) oge.is = is[1] === ' ' ? 'bos' : 'tamam';
          o.push(oge); i++;
        } else if (satirlar[i].trim() && /^\s{2,}/.test(satirlar[i]) && o.length && !CIT_AC.test(satirlar[i])) { o[o.length - 1].v += '\n' + satirlar[i].trim(); i++; }
        else break;
      }
      b.push({ t: 'liste', sirali, o }); continue;
    }
    if (/^\s*>\s?/.test(s)) {
      const g = [];
      while (i < satirlar.length && /^\s*>\s?/.test(satirlar[i])) g.push(satirlar[i++].replace(/^\s*>\s?/, ''));
      let m = /^\s*\[!([^\]\n]{1,20})\]([+-]?)\s*(.*)$/.exec(g[0]), tur = m && NOT_TURU[duz(m[1])];
      if (tur) { b.push({ t: tur === 'ayrinti' ? 'ayrinti' : 'not', tur, baslik: m[3].trim(), v: g.slice(1).join('\n') }); continue; }
      m = /^\*\*([^*\n]{2,12}?)\s*:?\s*\*\*\s*:?\s*(.*)$/.exec(g[0]); tur = m && NOT_TURU[duz(m[1])];
      if (tur && tur !== 'ayrinti') { b.push({ t: 'not', tur, baslik: '', v: [m[2], ...g.slice(1)].join('\n').trim() }); continue; }
      b.push({ t: 'alinti', v: g.join('\n') }); continue;
    }
    const g = [];
    while (i < satirlar.length && satirlar[i].trim() && !CIT_AC.test(satirlar[i]) && !/^#{1,6}\s/.test(satirlar[i])
      && !LISTE.test(satirlar[i]) && !/^\s*>\s?/.test(satirlar[i]) && !tabloBasi(i)) g.push(satirlar[i++]);
    if (g.length) b.push({ t: 'p', v: g.join('\n') }); else i++;
  }
  for (let k = b.length - 2; k >= 0; k--) if (b[k].t === 'oneri') b.splice(k, 1);   // öneri yalnız SON blokken: ortadaki hiç görünmez
  return b;
}

export function semaKaynagi(v) {                         // yönergeler (%%{init}%%), ön bilgi ve tıklama satırları ayıklanır
  let s = String(v || ''), once;
  do { once = s; s = s.replace(/%%\{[\s\S]*?\}%%/g, ''); } while (s !== once);   // iç içe yazılan yönerge ayıklanınca yenisi doğmasın
  return s.replace(/^\s*---\n[\s\S]*?\n---\s*\n/, '').split('\n').filter((x) => !/^\s*(click|href|callback)\b/i.test(x)).join('\n').trim();
}
// Mermaid'in görsel düğümü (A@{ img: "https://…" }) resmi çizim SIRASINDA, svgSuz çalışmadan yükler: dokunmadan dış adrese istek çıkar.
// "@{" sonrasında img geçen (ya da ters eğik çizgiyle adı gizlenebilecek) şema hiç çizilmez, kod bloğu olarak kalır.
export function semaGorselli(v) {
  if (!String(v || '').includes('@')) return false;     // olağan şema: akışta her karede çalışır, kısa yol
  const s = semaKaynagi(v), i = s.indexOf('@{');
  return i >= 0 && /\bimg\b|\\/i.test(s.slice(i));
}

// ====================================================================================================== DOM
function el(ad, sinif, metin) { const e = document.createElement(ad); if (sinif) e.className = sinif; if (metin != null) e.textContent = metin; return e; }
const SVG_AD = 'http://www.w3.org/2000/svg';
function simge(yollar, sinif) {                           // 24×24 çizgi simge
  const s = document.createElementNS(SVG_AD, 'svg');
  s.setAttribute('viewBox', '0 0 24 24'); s.setAttribute('fill', 'none'); s.setAttribute('stroke', 'currentColor'); s.setAttribute('stroke-width', '2.2');
  s.setAttribute('stroke-linecap', 'round'); s.setAttribute('stroke-linejoin', 'round'); s.setAttribute('aria-hidden', 'true'); if (sinif) s.setAttribute('class', sinif);
  for (const d of [].concat(yollar)) { const p = document.createElementNS(SVG_AD, 'path'); p.setAttribute('d', d); s.append(p); }
  return s;
}
const YOL = { evet: 'M5 12.5l4.5 4.5L19 7.5', hayir: ['M6.5 6.5l11 11', 'M17.5 6.5l-11 11'], yok: 'M7 12h10', kismi: 'M5 13c2.5-3.5 4.5-3.5 7 0s4.5 3.5 7 0',
  dis: ['M8 16L16 8', 'M9.5 8H16v6.5'], not: ['M12 11v5', 'M12 7.6v.2', 'M12 3a9 9 0 100 18 9 9 0 000-18z'], uyari: ['M12 9v4.5', 'M12 16.8v.2', 'M10.3 4.2L2.9 17a2 2 0 001.7 3h14.8a2 2 0 001.7-3L13.7 4.2a2 2 0 00-3.4 0z'],
  ipucu: ['M9.5 18h5', 'M10.5 21h3', 'M12 3a6 6 0 00-3.6 10.8c.7.6 1.1 1.3 1.1 2.2h5c0-.9.4-1.6 1.1-2.2A6 6 0 0012 3z'], onemli: ['M12 7v6', 'M12 16.4v.2', 'M12 3a9 9 0 100 18 9 9 0 000-18z'],
  gorsel: ['M4 6a2 2 0 012-2h12a2 2 0 012 2v12a2 2 0 01-2 2H6a2 2 0 01-2-2z', 'M4 16l4.5-4.5 4 4L15 13l5 5', 'M15 9.2v.1'],
  belge: ['M7 3h7l5 5v11a2 2 0 01-2 2H7a2 2 0 01-2-2V5a2 2 0 012-2z', 'M14 3v5h5', 'M9 13h6', 'M9 17h4'], tablo: ['M4 5h16v14H4z', 'M4 10h16', 'M4 14.5h16', 'M10 5v14'],
  sayfa: ['M4 5h16v14H4z', 'M4 9h16', 'M9.5 13l-2 2 2 2', 'M14.5 13l2 2-2 2'], ok: 'M9 6l6 6-6 6' };
const IKON_AD = { evet: 'var', hayir: 'yok', yok: 'geçerli değil', kismi: 'kısmen' };
function ikon(tur, ad, yol) { const s = el('span', 'g-ikon ' + tur); s.setAttribute('role', 'img'); s.setAttribute('aria-label', ad || IKON_AD[tur] || tur); s.append(simge(yol || YOL[tur])); return s; }
const DAIRE = 'M12 3a9 9 0 100 18 9 9 0 000-18z';
const ADIM_YOL = { tamam: [DAIRE, 'M8.2 12.3l2.6 2.6 5-5.2'], suruyor: ['M12 3a9 9 0 109 9', 'M12 11.9v.2'], bekliyor: [DAIRE],
  hata: [DAIRE, 'M9.4 9.4l5.2 5.2', 'M14.6 9.4l-5.2 5.2'], atlandi: [DAIRE, 'M8.5 12h7'] };
export const ADIM_AD = { tamam: 'tamamlandı', suruyor: 'sürüyor', bekliyor: 'bekliyor', hata: 'hata', atlandi: 'atlandı' };
const DURUM_YOL = { iyi: ADIM_YOL.tamam, uyari: YOL.uyari, kritik: ['M8.5 3h7L21 8.5v7L15.5 21h-7L3 15.5v-7z', 'M9.6 9.6l4.8 4.8', 'M14.4 9.6l-4.8 4.8'] };

function bagDugum(adres, sinif) { const a = el('a', sinif); a.href = adres; a.target = '_blank'; a.rel = 'noopener noreferrer nofollow'; return a; }
function cip(k) {
  const a = bagDugum(k.adres, 'g-cip'), ad = String(k.ad || siteAdi(k.adres)).slice(0, 40);
  a.title = k.adres; a.append(el('span', 'g-cip-harf', ([...siteAdi(k.adres)][0] || '?').toLocaleUpperCase('tr')), el('span', 'g-cip-ad', ad));
  return a;
}
function cipler(o, gorunen, blok) {                       // ilk `gorunen` çip + "+N" (dokununca kalanlar açılır)
  const kap = el(blok ? 'div' : 'span', 'g-kaynaklar' + (blok ? ' blok' : ''));
  o = o.slice(0, SINIR.kaynak);
  o.forEach((k, i) => { const c = cip(k); if (i >= gorunen) c.classList.add('g-cip-gizli'); kap.append(c); });
  if (o.length > gorunen) {
    const d = el('button', 'g-cip g-cip-fazla', '+' + (o.length - gorunen)); d.type = 'button'; d.title = 'Diğer kaynaklar';
    d.addEventListener('click', () => { kap.classList.add('acik'); d.remove(); }); kap.append(d);
  }
  return kap;
}

let isik = null;
export function isikAc(adres, alt) {                      // görsel büyütme (tek katman; Esc ya da dokunuş kapatır)
  isikKapat();
  isik = el('div', 'g-isik'); isik.setAttribute('role', 'dialog'); isik.setAttribute('aria-label', alt || 'Görsel'); isik.tabIndex = -1;
  const g = el('img'); g.src = adres; g.alt = alt || ''; g.referrerPolicy = 'no-referrer';
  const k = el('button', 'g-isik-kapat', '×'); k.type = 'button'; k.setAttribute('aria-label', 'Kapat');
  isik.append(g, k); if (alt) isik.append(el('div', 'g-isik-alt', alt));
  isik.addEventListener('click', isikKapat);
  document.addEventListener('keydown', isikTus, true);
  document.body.append(isik); try { isik.focus(); } catch (e) { /* odak yoksa da açık kalır */ }
}
function isikTus(e) { if (e.key === 'Escape') { e.stopPropagation(); isikKapat(); } }
function isikKapat() { if (isik) { isik.remove(); isik = null; document.removeEventListener('keydown', isikTus, true); } }

function gorselDugum(p, ctx) {
  const g = gorselAdres(p.adres);
  if (!g || ctx.gorsel >= SINIR.gorsel) {                 // izinsiz kaynak ya da sınır: görsel yüklenmez
    const a = guvenliAdres(p.adres);
    if (a) { const b = bagDugum(a); b.textContent = p.alt || siteAdi(a); return b; }
    return document.createTextNode(p.alt ? '[görsel: ' + p.alt + ']' : '[görsel]');
  }
  ctx.gorsel++;
  const d = el('button', 'g-gorsel'); d.type = 'button'; d.title = p.alt || 'Görsel';
  const im = el('img'); im.alt = p.alt || ''; im.loading = 'lazy'; im.decoding = 'async'; im.referrerPolicy = 'no-referrer';
  im.addEventListener('error', () => { d.classList.add('hata'); d.replaceChildren(document.createTextNode('Görsel yüklenemedi')); d.disabled = true; });
  const yukle = () => { im.src = g.adres; d.classList.remove('uzak'); d.replaceChildren(im); d._acik = true; };
  d.addEventListener('click', () => { if (d._acik) isikAc(g.adres, p.alt); else yukle(); });
  if (g.tur === 'uzak' && !UZAK_GORSEL_OTOMATIK) {
    d.classList.add('uzak'); d.append(simge(YOL.gorsel), el('span', 'g-gorsel-ad', p.alt || 'Görsel'), el('span', 'g-gorsel-site', siteAdi(g.adres) + ' · göstermek için dokun'));
  } else yukle();
  return d;
}

function ic(hedef, parcalar, ctx, bagIci) {               // satır içi tarifleri DOM'a
  for (const p of typeof parcalar === 'string' ? mdSatirIci(parcalar) : parcalar) {
    if (p.t === 'metin') hedef.append(document.createTextNode(p.v));
    else if (p.t === 'kod') hedef.append(el('code', null, p.v));
    else if (p.t === 'bag') { if (bagIci) hedef.append(document.createTextNode(p.v)); else { const a = bagDugum(p.adres); ic(a, mdSatirIci(p.v, 3), ctx, true); hedef.append(a); } }
    else if (p.t === 'gorsel') hedef.append(bagIci ? document.createTextNode(p.alt) : gorselDugum(p, ctx));
    else if (p.t === 'cipler') hedef.append(bagIci ? document.createTextNode('') : cipler(p.o, 1, false));
    else if (p.t === 'artefakt') hedef.append(bagIci ? document.createTextNode(p.ad || 'belge') : artefaktCip(p, ctx));
    else if (p.t === 'ajan') hedef.append(bagIci ? document.createTextNode('@' + p.ad) : ajanCip(p));
    else if (p.t === 'gorev') hedef.append(bagIci ? document.createTextNode(p.ad) : gorevCip(p));
    else { const e = el(p.t === 'kalin' ? 'strong' : p.t === 'cizili' ? 's' : 'em'); ic(e, p.c, ctx, bagIci); hedef.append(e); }
  }
}

// ---- artefakt kartı ve çipi (Kütüphane) ----
const kartBellek = new Map();                             // id -> Promise<kart | {yok:true} | null>
export function artefaktKartGetir(id) {
  if (!kartBellek.has(id)) {
    const s = (async () => {
      try {
        const r = await fetch(ARTEFAKT_YOL + id + '/kart', { credentials: 'same-origin', headers: { Accept: 'application/json' } });
        if (r.status === 404) return { yok: true };
        const j = r.ok ? await r.json() : null;
        return j && j.kart && j.kart.id === id ? j.kart : null;
      } catch (e) { return null; }
    })();
    kartBellek.set(id, s);
    s.then((k) => { if (!k || k.yok) setTimeout(() => { if (kartBellek.get(id) === s) kartBellek.delete(id); }, 30000); });   // hata kalıcı değil: sonra yeniden denenir
    if (kartBellek.size > 200) kartBellek.delete(kartBellek.keys().next().value);
  }
  return kartBellek.get(id);
}
export function artefaktBellekSil(id) { if (id) kartBellek.delete(id); else kartBellek.clear(); }   // yeni sürüm / arşiv sonrası (kutuphane.js)
function artefaktAc(id) {                                  // Kütüphane görüntüleyicisi yerinde açılır; sayfa yoksa (örnek sayfa) adres çubuğu
  const k = globalThis.maestroKutuphane;
  if (k && typeof k.ac === 'function') k.ac(id);
  else { try { location.hash = '#kutuphane/' + id; } catch (e) { /* adres çubuğu yoksa dokunuş boşa gider */ } }
}
const kisaKimlik = (id) => id.slice(0, 6) + '…' + id.slice(-4);
function gorunenceGetir(dugum, id, uygula) {               // kart görünür olunca istenir (geçmişte onlarca kart tek tek yüklenmesin)
  const basla = () => artefaktKartGetir(id).then(uygula, () => uygula(null));
  if (typeof IntersectionObserver === 'function') {
    const g = new IntersectionObserver((kayit) => { if (kayit.some((x) => x.isIntersecting)) { g.disconnect(); basla(); } }, { rootMargin: '200px' });
    g.observe(dugum);
  } else basla();
}
export function artefaktKart(id, ad) {                     // sabit ölçülü kart: yüklenirken iskelet, sonra önizleme + başlık + tür · ajan · sürüm · zaman
  const d = el('button', 'g-artefakt'), oniz = el('span', 'g-artefakt-oniz'), metin = el('span', 'g-artefakt-metin'), ok = el('span', 'g-artefakt-ok');
  const baslik = el('span', 'g-artefakt-baslik', ad || 'Belge'), alt = el('span', 'g-artefakt-alt'), tur = el('span', 'g-artefakt-tur', 'belge'), ayrinti = el('span', 'g-artefakt-ayrinti', kisaKimlik(id));
  d.type = 'button'; d.dataset.durum = 'bekliyor'; d.dataset.artefakt = id; d.title = 'Kütüphanede aç';
  oniz.append(simge(YOL.belge)); ok.append(simge(YOL.ok)); alt.append(tur, ayrinti); metin.append(baslik, alt); d.append(oniz, metin, ok);
  d.addEventListener('click', () => artefaktAc(id));
  gorunenceGetir(d, id, (k) => {
    const m = k && !k.yok ? artefaktKartModeli(k, Date.now()) : null;
    if (!m) { d.dataset.durum = k && k.yok ? 'yok' : 'hata'; ayrinti.textContent = (k && k.yok ? 'bulunamadı · ' : 'önizleme alınamadı · ') + kisaKimlik(id); return; }
    d.dataset.durum = 'hazir'; d.dataset.tur = m.turRenk; d.title = m.baslik + ' · Kütüphanede aç';
    baslik.textContent = m.baslik; tur.textContent = m.turAdi; ayrinti.textContent = artefaktAltYazi(m) + (m.arsiv ? ' · arşivde' : '');
    oniz.replaceChildren(simge(YOL[m.simge] || YOL.belge));
    if (m.onizleme) {
      const g = el('img'); g.alt = ''; g.loading = 'lazy'; g.decoding = 'async'; g.referrerPolicy = 'no-referrer';
      g.addEventListener('error', () => g.remove()); g.src = m.onizleme; oniz.append(g);
    }
  });
  return d;
}
function ajanCip(p) {                                      // portreli küçük çip; tıklayınca Ofis'te ajan kartı
  const d = el('button', 'g-ajan-cip'), y = el('span', 'g-ajan-yuz', [...p.ad][0] || '?');
  d.type = 'button'; d.dataset.ajan = p.key; d.title = p.ad + ' · Ofiste aç';
  if (p.avatar) { const g = el('img'); g.alt = ''; g.loading = 'lazy'; g.decoding = 'async'; g.referrerPolicy = 'no-referrer'; g.addEventListener('error', () => g.remove()); g.src = p.avatar; y.append(g); }
  d.append(y, el('span', null, p.ad));
  d.addEventListener('click', () => { try { location.hash = '#ofis/ajan/' + p.key; } catch (e) { /* adres çubuğu yoksa dokunuş boşa gider */ } });
  return d;
}
// ---- görev çipi (3. aşama, Paket E): başlık ve durum YALNIZ görev defterinden (bağlantı metnine güvenilmez; metin yalnız kimlikse de
// başlık gösterilir). Bilinen kimlik görevi açan düğme (href yok); bilinmeyen kimlik düz metin (bağlantı metni). Liste sonradan gelir ya da
// değişirse gorevler.js 'maestro-gorevler' yayar: canlı çipler yerinde yenilenir (düğüm kalır, odak kaybolmaz).
export const GOREV_DURUM = { oneri: 'önerildi', suruyor: 'sürüyor', girdi: 'girdi bekliyor', inceleme: 'incelemeye hazır', durduruldu: 'durduruldu', bitti: 'bitti', vazgecildi: 'vazgeçildi' };
const GOREV_DUGUM = new Set();                             // canlı çip kapları (kopan düğüm yenilemede atılır)
export function gorevBilgisi(id) {                         // {baslik, durum} | null (bilinmiyor ya da gorevler.js yok: masa, örnek sayfa)
  const g = globalThis.maestroGorevler;
  if (!g || typeof g.baslik !== 'function') return null;
  try {
    const k = typeof g.al === 'function' ? g.al(id) : null, b = g.baslik(id);
    if (!k && !(typeof b === 'string' && b)) return null;
    const d = k && k.gorunum && typeof k.gorunum.durum === 'string' ? k.gorunum.durum : k && typeof k.durum === 'string' ? k.durum : '';
    return { baslik: typeof b === 'string' ? b : '', durum: Object.hasOwn(GOREV_DURUM, d) ? d : '' };
  } catch (e) { return null; }
}
function gorevAc(id) {
  const g = globalThis.maestroGorevler;
  if (g && typeof g.ac === 'function') g.ac(id);
  else { try { location.hash = '#gorev/' + id; } catch (e) { /* adres çubuğu yoksa dokunuş boşa gider */ } }
}
function gorevCipCiz(k) {
  const { id, ad } = k._gorev, b = gorevBilgisi(id);
  if (!b) { if (k._tur !== 'metin') { k._tur = 'metin'; k._cip = null; k.replaceChildren(document.createTextNode(ad)); } return; }
  let c = k._cip;
  if (!c) {
    c = el('button', 'g-gorev-cip'); c.type = 'button'; c.title = 'Görevi aç · ' + id;
    const n = el('span', 'g-gorev-nokta'); n.setAttribute('aria-hidden', 'true');
    c._ad = el('span', 'g-gorev-ad'); c._durum = el('span', 'g-gorev-durum');
    c.append(n, c._ad, c._durum, el('span', 'g-gorev-no', id));
    c.addEventListener('click', () => gorevAc(id));
    k._cip = c; k._tur = 'cip'; k.replaceChildren(c);
  }
  c._ad.textContent = b.baslik || ad;
  c._durum.textContent = b.durum ? ' · ' + GOREV_DURUM[b.durum] : '';
  c.dataset.durum = b.durum;
}
function gorevCip(p) {
  const k = el('span', 'g-gorev');
  k.dataset.gorev = p.id;                                  // Görevler panelinin "Sohbeti aç"ı bu işareti arar
  k._gorev = { id: p.id, ad: p.ad };
  if (GOREV_DUGUM.size > 500) for (const d of GOREV_DUGUM) if (d.isConnected === false) GOREV_DUGUM.delete(d);
  GOREV_DUGUM.add(k);
  gorevCipCiz(k);
  return k;
}
export function gorevCipleriYenile() {
  for (const k of GOREV_DUGUM) {
    if (k.isConnected === false) { GOREV_DUGUM.delete(k); continue; }
    try { gorevCipCiz(k); } catch (e) { /* tek çip bozulsa da öbürleri */ }
  }
}
if (typeof globalThis.addEventListener === 'function') globalThis.addEventListener('maestro-gorevler', () => gorevCipleriYenile());
function artefaktCip(p, ctx) {                             // satır içi çip: simge + başlık (gelince) · sürüm
  const d = el('button', 'g-artefakt-cip'), ad = el('span', 'g-artefakt-cip-ad', p.ad || 'belge');
  d.type = 'button'; d.dataset.artefakt = p.id; d.title = 'Kütüphanede aç · ' + kisaKimlik(p.id);
  d.append(simge(YOL.belge), ad);
  d.addEventListener('click', () => artefaktAc(p.id));
  if (ctx) { ctx.artefaktlar = ctx.artefaktlar || []; if (!ctx.artefaktlar.includes(p.id)) ctx.artefaktlar.push(p.id); }
  gorunenceGetir(d, p.id, (k) => {
    const m = k && !k.yok ? artefaktKartModeli(k, Date.now()) : null;
    if (!m) { if (k && k.yok) d.dataset.durum = 'yok'; return; }
    d.replaceChildren(simge(YOL[m.simge] || YOL.belge), ad); if (!p.ad) ad.textContent = m.baslik; d.append(el('span', 'g-artefakt-cip-surum', m.surumYazi));
  });
  return d;
}
function artefaktKartlari(idler, ctx) {                    // kart sırası (blok başına ve ileti başına sınırlı; aşan çip olarak kalır)
  const kap = el('div', 'g-artefaktlar');
  ctx.kartli = ctx.kartli || [];
  for (const id of idler.slice(0, SINIR.artefaktBlok)) { if ((ctx.kart || 0) >= SINIR.artefakt) break; ctx.kart = (ctx.kart || 0) + 1; ctx.kartli.push(id); kap.append(artefaktKart(id)); }
  return kap;
}
const YALNIZ_TUTAMAC = (p) => p.some((x) => x.t === 'artefakt') && p.every((x) => x.t === 'artefakt' || (x.t === 'metin' && /^[\s.,;:·•—–-]*$/.test(x.v)));
function tekBasinaTutamaclar(bloklar) {                    // kendi satırında duran tutamaçlar: aynı belge cümle içinde de geçiyorsa kart bir kez çizilir
  const l = [];
  for (const b of bloklar) if (b.t === 'p' && b.v.includes('artefakt')) { const p = mdSatirIci(b.v); if (YALNIZ_TUTAMAC(p)) for (const x of p) if (x.t === 'artefakt' && !l.includes(x.id)) l.push(x.id); }
  return l;
}

async function kopyala(metin, dugme) {
  let tamam = false;
  try { await navigator.clipboard.writeText(metin); tamam = true; } catch (e) {
    try { const t = el('textarea'); t.value = metin; t.style.position = 'fixed'; t.style.opacity = '0'; document.body.append(t); t.select(); tamam = document.execCommand('copy'); t.remove(); } catch (e2) { /* pano yok */ }
  }
  dugme.textContent = tamam ? 'Kopyalandı' : 'Kopyalanamadı';
  setTimeout(() => { dugme.textContent = 'Kopyala'; }, 1600);
}
// ---- kod bloğu (2026-12-14, etkileşimli sohbet 1B): okunur dil adı, "Kaydır", "Kopyala" (ham metin), 24 satır üstünde katlama,
// sözdizimi vurgusu. Vurgu Kütüphane'nin yerel highlight.js'iyle (kt/gor-metin.js `vurgula`; yeni kitaplık yok) ve TEMBEL: modül
// yalnız kapanmış, dil etiketi bilinen, sınır altı ve görünür ilk blokta import() ile istenir; masa penceresinde hiç denenmez
// (masanın izin listesinde /kt/ yok). Otomatik dil sezgisi yok. Çizim belirteç satırlarından metin düğümüyle; sınıf adı yalnız
// hljs-… (bizim süzgecimizden). Vurgu başarısızsa (kitaplık yok, satır ya da metin uyuşmadı) blok düz metin kalır.
const KOD_DIL = { bash: 'bash', sh: 'bash', zsh: 'bash', shell: 'bash', console: 'bash', powershell: 'powershell', ps1: 'powershell', pwsh: 'powershell',
  python: 'python', py: 'python', javascript: 'javascript', js: 'javascript', mjs: 'javascript', typescript: 'typescript', ts: 'typescript',
  yaml: 'yaml', yml: 'yaml', xml: 'xml', html: 'xml', svg: 'xml', ini: 'ini', toml: 'ini', json: 'json', css: 'css', scss: 'scss', less: 'less', sql: 'sql',
  diff: 'diff', go: 'go', rust: 'rust', java: 'java', kotlin: 'kotlin', c: 'c', cpp: 'cpp', csharp: 'csharp', php: 'php', ruby: 'ruby', lua: 'lua', perl: 'perl',
  swift: 'swift', r: 'r', markdown: 'markdown', md: 'markdown', dockerfile: 'dockerfile', makefile: 'makefile', graphql: 'graphql',
  cmd: '', bat: '' };                                     // cmd / bat: derlemede dil yok, yalnız etiket
const KOD_AD = { bash: 'Bash', sh: 'Shell', zsh: 'Zsh', shell: 'Shell', console: 'Konsol', powershell: 'PowerShell', ps1: 'PowerShell', pwsh: 'PowerShell',
  python: 'Python', py: 'Python', javascript: 'JavaScript', js: 'JavaScript', mjs: 'JavaScript', typescript: 'TypeScript', ts: 'TypeScript', yaml: 'YAML', yml: 'YAML',
  xml: 'XML', html: 'HTML', svg: 'SVG', ini: 'INI', toml: 'TOML', json: 'JSON', css: 'CSS', scss: 'SCSS', less: 'Less', sql: 'SQL', diff: 'Diff', go: 'Go', rust: 'Rust',
  java: 'Java', kotlin: 'Kotlin', c: 'C', cpp: 'C++', csharp: 'C#', php: 'PHP', ruby: 'Ruby', lua: 'Lua', perl: 'Perl', swift: 'Swift', r: 'R', markdown: 'Markdown',
  md: 'Markdown', dockerfile: 'Dockerfile', makefile: 'Makefile', graphql: 'GraphQL', cmd: 'CMD', bat: 'Batch' };
export function dilCoz(etiket) {                          // "ps1" → {ad: 'PowerShell', dil: 'powershell'}; bilinmeyen → {ad: etiket, dil: ''}; boş → {ad: 'kod', dil: ''}
  const e = String(etiket || '').trim(), k = e.toLowerCase();
  if (!e) return { ad: 'kod', dil: '' };
  return Object.hasOwn(KOD_DIL, k) ? { ad: KOD_AD[k], dil: KOD_DIL[k] } : { ad: e.slice(0, 24), dil: '' };
}
export function vurguDili(b) {                            // blok vurgulanacaksa highlight.js dil adı, değilse '' (masa denetimi ayrı: kodDugum)
  const v = String(b && b.v != null ? b.v : ''), dil = dilCoz(b && b.dil).dil;
  if (!b || b.kapali === false || !dil || v.length > SINIR.kodVurguKarakter || v.split('\n').length > SINIR.kodVurguSatir) return '';
  return dil;
}
const HLJS_SINIF = /^hljs-[A-Za-z0-9_-]{1,40}$/;
export function vurguSatirlari(s, metin) {                // vurgulayıcı çıktısı → [[{m, s}]] (sınıf yalnız hljs-…) | null (metin birebir değilse)
  if (!Array.isArray(s) || s.length !== String(metin).split('\n').length) return null;
  const l = [];
  for (const satir of s) {
    if (!Array.isArray(satir)) return null;
    const p = [];
    for (const x of satir) {
      if (!x || typeof x.m !== 'string' || x.m.includes('\n')) return null;
      p.push({ m: x.m, s: String(x.s || '').split(/\s+/).filter((c) => HLJS_SINIF.test(c)).join(' ') });
    }
    l.push(p);
  }
  return l.map((x) => x.map((y) => y.m).join('')).join('\n') === metin ? l : null;
}
let vurguModulu = null;
async function yerelVurgu(metin, dil) {                   // kt/gor-metin.js (Kütüphane ile aynı modül örneği; highlight.js onun içinde tembel)
  if (!vurguModulu) vurguModulu = import(new URL('./kt/gor-metin.js', import.meta.url).href).catch((e) => { vurguModulu = null; throw e; });
  const m = await vurguModulu;
  return typeof m.vurgula === 'function' ? m.vurgula(metin, dil) : null;
}
let vurgulayici = yerelVurgu;
const vurguBellek = new Map(), vurguSuren = new Map();   // dil + metin → satırlar (en çok SINIR.vurguBellek) | sürmekte olan istek
export function vurgulayiciAyarla(fn) { vurgulayici = typeof fn === 'function' ? fn : yerelVurgu; vurguBellek.clear(); vurguSuren.clear(); }   // sınama için; null: yerel
function vurguAl(metin, dil) {
  const a = dil + '\u0000' + metin;
  let s = vurguSuren.get(a);
  if (!s) {
    s = (async () => {
      await null;                                         // `s` atanmadan önce hiçbir satır çalışmaz
      let l = null;
      try { l = vurguSatirlari(await vurgulayici(metin, dil), metin); } catch (e) { l = null; }   // kitaplık yüklenemedi / reddetti: düz metin kalır
      if (l) { vurguBellek.delete(a); vurguBellek.set(a, l); while (vurguBellek.size > SINIR.vurguBellek) vurguBellek.delete(vurguBellek.keys().next().value); }
      if (vurguSuren.get(a) === s) vurguSuren.delete(a);
      return l;
    })();
    vurguSuren.set(a, s);
  }
  return s;
}
const masada = () => { try { return document.documentElement.dataset.masa === '1'; } catch (e) { return false; } };
function gorununce(dugum, is, pay) {                       // görünene kadar bekler (geçmişte onlarca blok bir anda işlenmesin); gözlemci yoksa hemen
  if (typeof IntersectionObserver === 'function') {
    const g = new IntersectionObserver((kayit) => { if (kayit.some((x) => x.isIntersecting)) { g.disconnect(); is(); } }, { rootMargin: pay });
    g.observe(dugum);
  } else is();
}
function kodDugum(b) {
  const v = String(b.v == null ? '' : b.v), satirlar = v.split('\n'), kapali = b.kapali !== false, d = dilCoz(b.dil);
  const k = el('div', kapali ? 'g-kod' : 'g-kod akan'), ust = el('div', 'g-kod-ust'), dugmeler = el('span', 'g-kod-dugmeler');
  const sar = el('button', 'g-kod-dugme g-kod-sar', 'Kaydır'), kopya = el('button', 'g-kod-dugme g-kopya', 'Kopyala'), pre = el('pre'), code = el('code');
  sar.type = 'button'; sar.title = 'Uzun satırları kaydır'; sar.setAttribute('aria-pressed', 'false');
  sar.addEventListener('click', () => { const ac = sar.getAttribute('aria-pressed') !== 'true'; sar.setAttribute('aria-pressed', String(ac)); if (ac) k.classList.add('sar'); else k.classList.remove('sar'); });
  kopya.type = 'button'; kopya.title = 'Kodu panoya kopyala'; kopya.addEventListener('click', () => kopyala(v, kopya));   // her zaman ham metnin tamamı
  if (b.dil) pre.dataset.dil = b.dil;
  pre.tabIndex = 0; pre.append(code); dugmeler.append(sar, kopya); ust.append(el('span', 'g-kod-dil', d.ad), dugmeler); k.append(ust, pre);
  const katli = kapali && satirlar.length > SINIR.kodKatla;
  let acik = !katli, vurgulu = null;
  const ciz = () => {
    const n = acik ? satirlar.length : SINIR.kodKatla;
    if (!vurgulu) { code.textContent = acik ? v : satirlar.slice(0, n).join('\n'); return; }
    const l = [];
    vurgulu.slice(0, n).forEach((s, i) => { if (i) l.push(document.createTextNode('\n')); for (const p of s) l.push(p.s ? el('span', p.s, p.m) : document.createTextNode(p.m)); });
    code.replaceChildren();
    for (let i = 0; i < l.length; i += 1000) code.append(...l.slice(i, i + 1000));
  };
  if (katli) {
    const t = el('button', 'g-kod-katla'), yaz = () => {
      t.textContent = acik ? 'Daralt' : 'Tümünü göster (' + satirlar.length + ' satır)'; t.setAttribute('aria-expanded', String(acik));
      if (acik) k.classList.remove('katli'); else k.classList.add('katli');
    };
    t.type = 'button'; t.addEventListener('click', () => { acik = !acik; yaz(); ciz(); }); yaz(); k.append(t);
  }
  ciz();
  const dil = masada() ? '' : vurguDili(b);
  if (dil) {
    const hazir = vurguBellek.get(dil + '\u0000' + v);
    if (hazir) { vurgulu = hazir; k.dataset.vurgu = dil; ciz(); }
    else gorununce(k, () => { vurguAl(v, dil).then((s) => { if (s) { vurgulu = s; k.dataset.vurgu = dil; ciz(); } }).catch(() => { /* çizim hatası: düz metin kalır */ }); }, '200px');
  }
  return k;
}
function tabloDugum(b, ctx) {
  const sar = el('div', 'g-tablo'), t = el('table'), th = el('thead'), tb = el('tbody'), tr = el('tr');
  const satir = b.satir.slice(0, SINIR.tabloSatir), bilgi = tabloBilgisi(b.bas, satir, b.hiza);
  b.bas.forEach((h, k) => { const e = el('th'); e.scope = 'col'; if (bilgi[k].mantiksal) e.className = 'g-orta'; else if (bilgi[k].hiza) e.className = 'g-' + bilgi[k].hiza; ic(e, h, ctx); tr.append(e); });
  th.append(tr);
  for (const s of satir) {
    const r = el('tr'), dolu = s.filter((h) => h);
    if (dolu.length > 1 && dolu.every((h) => /^\*\*.+\*\*$/.test(h))) r.className = 'g-kalin';
    for (let k = 0; k < b.bas.length; k++) {
      const e = el('td'), h = s[k] || '', tur = hucreSimgesi(h, bilgi[k].mantiksal), on = !tur && /^(\S+)\s+(.+)$/.exec(h), onTur = on ? hucreSimgesi(on[1], false) : '';
      if (tur) { e.className = 'g-orta'; e.append(ikon(tur)); }
      else if (onTur && onTur !== 'yok') { e.append(ikon(onTur), document.createTextNode(' ')); ic(e, on[2], ctx); }
      else { if (bilgi[k].hiza) e.className = 'g-' + bilgi[k].hiza; ic(e, h, ctx); }
      r.append(e);
    }
    tb.append(r);
  }
  t.append(th, tb); sar.append(t);
  if (b.satir.length > satir.length) sar.append(el('div', 'g-tablo-not', '… ' + (b.satir.length - satir.length) + ' satır daha (gösterilmiyor)'));
  return sar;
}
function listeDugum(b, ctx) {
  const kok = el(b.sirali ? 'ol' : 'ul'), yigin = [kok];
  for (const o of b.o) {
    while (yigin.length - 1 > o.d) yigin.pop();
    while (yigin.length - 1 < o.d) { const alt = el(b.sirali ? 'ol' : 'ul'), ust = yigin[yigin.length - 1]; (ust.lastElementChild || ust).append(alt); yigin.push(alt); }
    const li = el('li'); if (o.is) { li.className = 'g-is'; li.append(ikon(o.is === 'tamam' ? 'evet' : 'yok'), document.createTextNode(' ')); }
    ic(li, o.v, ctx); yigin[yigin.length - 1].append(li);
  }
  return kok;
}
function kartlarDugum(b) {
  const k = el('div', 'g-kartlar');
  for (const o of b.o) { const c = el('div', 'g-kart'); c.append(el('div', 'g-kart-etiket', o.etiket), el('div', 'g-kart-deger', o.deger)); if (o.alt) c.append(el('div', 'g-kart-alt', o.alt)); k.append(c); }
  return k;
}
function cubukDugum(b) {
  const f = el('figure', 'g-cubuk');
  if (b.baslik) f.append(el('div', 'g-cubuk-baslik', b.baslik));
  const liste = el('div', 'g-cubuk-liste');
  for (const o of b.o) {
    const s = el('div', 'g-cubuk-satir' + (o.vurgu ? ' vurgu' : '')), iz = el('div', 'g-cubuk-iz'), dolu = el('div', 'g-cubuk-dolu');
    dolu.style.width = o.oran + '%'; iz.append(dolu); s.append(el('div', 'g-cubuk-ad', o.ad), iz, el('div', 'g-cubuk-deger', o.yazi)); liste.append(s);
  }
  f.append(liste); if (b.not) f.append(el('figcaption', 'g-cubuk-not', b.not));
  return f;
}
function baglantilarDugum(b) {
  const k = el('div', 'g-baglantilar');
  for (const o of b.o) {
    const a = bagDugum(o.adres, 'g-baglanti'), m = el('span', 'g-baglanti-metin');
    m.append(el('span', 'g-baglanti-baslik', o.baslik)); m.append(el('span', 'g-baglanti-aciklama', o.aciklama || siteAdi(o.adres)));
    const ok = el('span', 'g-baglanti-ok'); ok.append(simge(YOL.dis));
    a.append(el('span', 'g-baglanti-simge', o.simge || ([...siteAdi(o.adres)][0] || '?').toLocaleUpperCase('tr')), m, ok); k.append(a);
  }
  return k;
}
const fazlaNotu = (n, ad, sinif) => el('div', sinif, '… ' + n + ' ' + ad + ' daha (gösterilmiyor)');
function adimlarDugum(b) {                                 // durum simgesi (metin karşılıklı) + başlık + tek satır sonuç
  const k = el('div', 'g-adimlar'), ol = el('ol', 'g-adimlar-liste');
  if (b.baslik) k.append(el('div', 'g-adimlar-baslik', b.baslik));
  for (const o of b.o) {
    const li = el('li', 'g-adim'), m = el('span', 'g-adim-metin');
    li.dataset.durum = o.durum; m.append(el('span', 'g-adim-baslik', o.baslik)); if (o.sonuc) m.append(el('span', 'g-adim-sonuc', o.sonuc));
    li.append(ikon(o.durum, ADIM_AD[o.durum], ADIM_YOL[o.durum]), m); ol.append(li);
  }
  k.append(ol); if (b.fazla) k.append(fazlaNotu(b.fazla, 'adım', 'g-adimlar-not'));
  return k;
}
let ilerlemeNo = 0;
function ilerlemeDugum(b) {                                // anlık görüntü: ad · iş, yüzde yazısı, ilerleme çubuğu (role=progressbar)
  const f = el('figure', 'g-ilerleme'), liste = el('div', 'g-ilerleme-liste');
  if (b.baslik) f.append(el('div', 'g-ilerleme-baslik', b.baslik));
  for (const o of b.o) {
    const s = el('div', 'g-ilerleme-satir'), ust = el('div', 'g-ilerleme-ust'), iz = el('div', 'g-ilerleme-iz'), dolu = el('div', 'g-ilerleme-dolu'), hata = o.yuzde == null;
    s.dataset.durum = o.durum; ust.append(el('span', 'g-ilerleme-ad', o.ad)); if (o.is) ust.append(el('span', 'g-ilerleme-is', o.is));
    ust.id = 'g-ilerleme-' + (++ilerlemeNo);              // çubuğun adı satırın yazısından gelir (model metni özniteliğe yazılmaz)
    iz.setAttribute('role', 'progressbar'); iz.setAttribute('aria-labelledby', ust.id); iz.setAttribute('aria-valuemin', '0'); iz.setAttribute('aria-valuemax', '100');
    if (!hata) iz.setAttribute('aria-valuenow', String(o.yuzde));
    iz.setAttribute('aria-valuetext', hata ? 'hata' : 'yüzde ' + o.yuzde);
    dolu.style.width = (hata ? 100 : o.yuzde) + '%'; iz.append(dolu);
    s.append(ust, el('div', 'g-ilerleme-deger', hata ? 'hata' : '%' + o.yuzde), iz); liste.append(s);
  }
  f.append(liste); if (b.fazla) f.append(fazlaNotu(b.fazla, 'satır', 'g-ilerleme-not'));
  return f;
}
function durumDugum(b) {                                   // renk tek gösterge değil: tür simgesi ve tür adı da yazılır
  const k = el('div', 'g-durum'), liste = el('div', 'g-durum-liste');
  if (b.baslik) k.append(el('div', 'g-durum-baslik', b.baslik));
  for (const o of b.o) {
    const d = el('div', 'g-durum-oge'), tur = el('div', 'g-durum-tur');
    d.dataset.tur = o.tur; tur.append(simge(DURUM_YOL[o.tur]), el('span', null, DURUM_AD[o.tur]));
    d.append(tur, el('div', 'g-durum-sayi', o.sayi)); if (o.etiket) d.append(el('div', 'g-durum-etiket', o.etiket));
    liste.append(d);
  }
  k.append(liste);
  return k;
}
// ---- öneri çipleri (4. aşama Paket G). Açık kart: onay (izin) kartı (konsol.js K.onay), açık eylem kartı (ekart.js) ya da onay bekleyen
// posta önizlemesi (posta.js). Durum okunamazsa "var" sayılır (çip çizilmez / kutu doldurulmaz).
const POSTA_ACIK = new Set(['bekliyor', 'gonderiliyor', 'isleniyor']);
export function acikKartVar() {
  try {
    const g = globalThis, k = g.maestroCekirdek, e = g.maestroEkart, p = g.maestroPosta;
    if (k && Number(k.onay) > 0) return true;
    if (e && typeof e.kartlar === 'function' && (e.kartlar() || []).some((x) => x && x.durum === 'acik')) return true;
    return !!(p && typeof p.liste === 'function' && (p.liste() || []).some((x) => x && POSTA_ACIK.has(x.durum)));
  } catch (h) { return true; }
}
function oneriYeri(kap) {                                  // yalnız konsolun kendi yanıt balonu (#akis > .msj.o > .md); Engine sohbeti, Kütüphane, kart yorumu değil
  try { const b = kap && kap.parentNode; return !!(b && b.classList && b.classList.contains('msj') && b.classList.contains('o') && b.parentNode && b.parentNode.id === 'akis'); }
  catch (h) { return false; }
}
function oneriIpucu(k, metin) {                            // kısa ipucu (yalnız yazı; 3,5 sn sonra silinir)
  let s = k._ipucu;
  if (!s) { s = k._ipucu = el('span', 'g-oneri-ipucu'); s.setAttribute('role', 'status'); k.append(s); }
  s.textContent = metin; clearTimeout(s._t);
  s._t = setTimeout(() => { s.textContent = ''; }, 3500); if (s._t && typeof s._t.unref === 'function') s._t.unref();
}
// Giriş kutusunu (#yazi) doldurur, input yollar, odaklar; GÖNDERMEZ. Kutuda yazı varsa ya da açık kart yanıt bekliyorsa hiçbir şey yapmaz
// (üzerine yazmaz, sona eklemez), ipucu gösterir.
function oneriKoy(soz, k) {
  const y = typeof document.getElementById === 'function' ? document.getElementById('yazi') : null;
  if (!y) return false;
  if (acikKartVar()) { oneriIpucu(k, 'Açık kart yanıt bekliyor; öneri kutuya konmadı.'); return false; }
  if (String(y.value || '').trim()) { oneriIpucu(k, 'Giriş kutusunda yazı var; öneri kutuya konmadı.'); return false; }
  y.value = soz;
  try { y.dispatchEvent(new Event('input', { bubbles: true })); } catch (h) { /* olay yoksa yalnız değer */ }
  try { y.focus(); y.setSelectionRange(soz.length, soz.length); } catch (h) { /* odak yoksa da değer kutuda */ }
  return true;
}
let oneriSon = null;                                       // { kap, g }: çiplerin durduğu son konsol yanıt balonu
function oneriEskiyiKaldir(kap) {                          // yeni konsol yanıt balonu çizilince öncekinin çipleri DOM'dan kalkar (geçmiş yüklemesi dahil)
  if (!oneriSon || oneriSon.kap === kap || !oneriYeri(kap)) return;
  const g = oneriSon.g; oneriSon = null;
  g.hidden = true; g.replaceChildren();                    // düğüm yerinde kalır (blok eşlemesi bozulmaz), içi boşalır
}
function oneriDugum(b, ctx, derinlik) {
  const k = el('div', 'g-oneri');
  if (!b.o.length || derinlik > 0 || masada() || !oneriYeri(ctx.kap) || acikKartVar()) { k.hidden = true; return k; }
  k.setAttribute('role', 'group'); k.setAttribute('aria-label', 'Önerilen sonraki adımlar');
  for (const s of b.o) {
    const c = el('button', 'g-oneri-cip', s);              // yazı yalnız textContent; öznitelikte model metni yok
    c.type = 'button'; c.title = 'Giriş kutusuna koyar, göndermez';
    c.addEventListener('click', () => oneriKoy(s, k));
    k.append(c);
  }
  oneriSon = { kap: ctx.kap, g: k };
  return k;
}
function notDugum(b, ctx, derinlik) {
  const k = el('div', 'g-not'), bas = el('div', 'g-not-baslik'), govde = el('div', 'g-not-govde');
  k.dataset.tur = b.tur; bas.append(simge(YOL[b.tur] || YOL.not)); const ad = el('span'); ic(ad, b.baslik || NOT_BASLIK[b.tur], ctx); bas.append(ad);
  bloklariCiz(govde, mdBloklar(b.v), ctx, derinlik + 1); k.append(bas); if (b.v.trim()) k.append(govde);
  return k;
}
function ayrintiDugum(b, ctx, derinlik) {
  const k = el('details', 'g-ayrinti'), o = el('summary'), govde = el('div', 'g-ayrinti-govde');
  ic(o, b.baslik || NOT_BASLIK.ayrinti, ctx); bloklariCiz(govde, mdBloklar(b.v), ctx, derinlik + 1); k.append(o, govde);
  return k;
}

// ---- şema (Mermaid; yalnız ilk şemada yüklenir, sırayla çizilir) ----
let mermaidSoz = null, semaNo = 0, semaKuyruk = Promise.resolve();
const renk = (ad, yedek) => { try { return getComputedStyle(document.documentElement).getPropertyValue(ad).trim() || yedek; } catch (e) { return yedek; } };
function mermaidYukle() {
  if (!mermaidSoz) mermaidSoz = new Promise((tamam, hata) => {
    const s = el('script'); s.src = MERMAID_YOL; s.async = true;
    s.addEventListener('error', () => { mermaidSoz = null; s.remove(); hata(new Error('şema kitaplığı yüklenemedi')); });
    s.addEventListener('load', () => {
      try {
        const m = window.mermaid, metin = renk('--metin', '#f1f5f6'), y2 = renk('--yuzey-2', '#181d22'), y3 = renk('--yuzey-3', '#22282e');
        m.initialize({ startOnLoad: false, securityLevel: 'strict', suppressErrorRendering: true, maxTextSize: SINIR.semaKarakter + 500, maxEdges: 300,
          htmlLabels: false, flowchart: { htmlLabels: false, useMaxWidth: true, curve: 'basis', padding: 14, nodeSpacing: 36, rankSpacing: 44 },
          theme: 'base', fontFamily: "Inter, system-ui, -apple-system, 'Segoe UI', sans-serif",
          themeVariables: { darkMode: true, background: renk('--zemin', '#090c0f'), fontSize: '14px', primaryColor: y3, primaryTextColor: metin, primaryBorderColor: '#4a545c',
            secondaryColor: y2, secondaryTextColor: metin, secondaryBorderColor: '#343c43', tertiaryColor: renk('--yuzey-1', '#101316'), tertiaryTextColor: metin, tertiaryBorderColor: '#272d31',
            lineColor: '#98a3ab', textColor: metin, mainBkg: y3, nodeBorder: '#4a545c', clusterBkg: renk('--yuzey-1', '#101316'), clusterBorder: '#272d31', titleColor: renk('--metin-2', '#abb4bd'),
            edgeLabelBackground: y2, noteBkgColor: y2, noteTextColor: metin, noteBorderColor: '#343c43', actorBkg: y3, actorBorder: '#4a545c', actorTextColor: metin, signalColor: '#98a3ab', signalTextColor: metin,
            labelBoxBkgColor: y2, labelBoxBorderColor: '#343c43', labelTextColor: metin, loopTextColor: metin, activationBkgColor: y2, activationBorderColor: '#4a545c', sequenceNumberColor: '#090c0f',
            pie1: '#6fe8ff', pie2: '#c9aaff', pie3: '#69ebc7', pie4: '#ffcd75', pie5: '#81bbff', pie6: '#ff8f8a', pieTitleTextColor: metin, pieSectionTextColor: '#090c0f', pieLegendTextColor: metin, pieStrokeColor: '#090c0f', pieOuterStrokeColor: '#272d31' } });
        tamam(m);
      } catch (e) { hata(e); }
    });
    document.head.append(s);
  });
  return mermaidSoz;
}
const SVG_YASAK = new Set(['script', 'iframe', 'object', 'embed', 'audio', 'video', 'link', 'meta', 'base', 'form', 'input', 'button', 'textarea', 'select', 'image', 'img', 'animate', 'set', 'animatetransform', 'animatemotion', 'handler', 'listener']);
const FO_IZINLI = new Set(['div', 'span', 'p', 'br', 'b', 'strong', 'i', 'em', 'code', 'tspan']);
export function svgSuz(kok) {                             // Mermaid çıktısına ikinci süzgeç (Mermaid kendi içinde de DOMPurify kullanır)
  const hepsi = [kok, ...kok.querySelectorAll('*')];
  for (const e of hepsi) {
    const ad = String(e.localName || e.tagName || '').toLowerCase();
    const fo = ad !== 'foreignobject' && e.closest && e.closest('foreignObject');
    if (SVG_YASAK.has(ad) || (fo && !FO_IZINLI.has(ad))) { e.remove(); continue; }
    for (const a of [...(e.attributes || [])]) {
      const n = a.name.toLowerCase(), v = String(a.value || '');
      if (n.startsWith('on') || /^\s*(javascript|data|vbscript):/i.test(v) || (n === 'style' && /url\s*\(|expression|@import/i.test(v))) e.removeAttribute(a.name);
      else if (n === 'href' || n === 'xlink:href' || n === 'src') { if (!(v.startsWith('#') || (ad === 'a' && guvenliAdres(v)))) e.removeAttribute(a.name); }
    }
    if (ad === 'a') { e.setAttribute('target', '_blank'); e.setAttribute('rel', 'noopener noreferrer nofollow'); }
    if (ad === 'style') e.textContent = String(e.textContent || '').replace(/@import[^;]*;?/gi, '').replace(/url\s*\([^)]*\)/gi, 'none');
  }
  return kok;
}
function semaBoya(svg) {                                  // alt grafikler (subgraph) sırayla marka renklerine boyanır; düğüm, içinde durduğu grubun rengini alır
  const kumeler = [...svg.querySelectorAll('g.cluster')].map((g) => ({ g, k: g.getBoundingClientRect() })).filter((x) => x.k.width > 0)
    .sort((a, b) => (Math.abs(a.k.top - b.k.top) > 8 ? a.k.top - b.k.top : a.k.left - b.k.left));
  kumeler.forEach((x, i) => x.g.setAttribute('data-kume', String(i % 4 + 1)));
  if (!kumeler.length) return;
  for (const n of svg.querySelectorAll('g.node')) {
    const r = n.getBoundingClientRect(), x = r.left + r.width / 2, y = r.top + r.height / 2;
    const ic_ = kumeler.filter((c) => x >= c.k.left && x <= c.k.right && y >= c.k.top && y <= c.k.bottom).sort((a, b) => a.k.width * a.k.height - b.k.width * b.k.height)[0];
    if (ic_) n.setAttribute('data-kume', ic_.g.getAttribute('data-kume'));
  }
}
async function semaCiz(kap, kaynak) {
  try {
    const m = await mermaidYukle(), { svg } = await m.render('g-sema-' + (++semaNo), semaKaynagi(kaynak));
    let d = new DOMParser().parseFromString(svg, 'image/svg+xml'), kok = d.documentElement;
    if (!kok || String(kok.localName).toLowerCase() !== 'svg' || d.querySelector('parsererror')) { d = new DOMParser().parseFromString(svg, 'text/html'); kok = d.querySelector('svg'); }
    if (!kok) throw new Error('boş şema');
    const s = document.importNode(svgSuz(kok), true); s.removeAttribute('height'); s.setAttribute('role', 'img');
    const en = Number((/([\d.]+)\s+[\d.]+\s*$/.exec(s.getAttribute('viewBox') || '') || [])[1]) || 0;
    if (en) s.style.minWidth = Math.round(Math.min(en, 620)) + 'px';   // dar ekranda küçülmez, yatay kayar
    kap.replaceChildren(s); kap.parentNode.classList.add('hazir');
    try { semaBoya(s); } catch (e) { /* renklendirme süs: şema yine görünür */ }
  } catch (e) {
    for (const k of document.querySelectorAll('[id^="dg-sema-"],#dg-sema-' + semaNo)) k.remove();
    const f = kap.parentNode; if (!f) return;
    f.classList.add('hata'); f.replaceChildren(el('div', 'g-sema-not', 'Şema çizilemedi; kaynağı:'), kodDugum({ dil: 'mermaid', v: kaynak }));
  }
}
function semaDugum(b) {
  const f = el('figure', 'g-sema'), kap = el('div', 'g-sema-ic'); kap.append(el('div', 'g-sema-bekle', 'Şema çiziliyor…')); f.append(kap);
  const basla = () => { semaKuyruk = semaKuyruk.then(() => semaCiz(kap, b.v)); };
  if (typeof IntersectionObserver === 'function') {       // görünene kadar bekle (geçmiş yüklenirken onlarca şema çizilmesin)
    const g = new IntersectionObserver((kayit) => { if (kayit.some((k) => k.isIntersecting)) { g.disconnect(); basla(); } }, { rootMargin: '300px' });
    g.observe(f);
  } else basla();
  return f;
}

function blokDugum(b, ctx, derinlik) {
  switch (b.t) {
    case 'baslik': { const e = el('h' + Math.min(6, b.d + 2)); ic(e, b.v, ctx); return e; }
    case 'kod': return kodDugum(b);
    case 'sema': return semaDugum(b);
    case 'kartlar': return kartlarDugum(b);
    case 'cubuk': return cubukDugum(b);
    case 'baglantilar': return baglantilarDugum(b);
    case 'kaynaklar': return cipler(b.o, 4, true);
    case 'adimlar': return adimlarDugum(b);
    case 'ilerleme': return ilerlemeDugum(b);
    case 'durum': return durumDugum(b);
    case 'oneri': return oneriDugum(b, ctx, derinlik);
    case 'cizgi': return el('hr');
    case 'liste': return listeDugum(b, ctx);
    case 'tablo': return tabloDugum(b, ctx);
    case 'not': return derinlik < SINIR.derinlik ? notDugum(b, ctx, derinlik) : el('blockquote', null, b.v);
    case 'ayrinti': return derinlik < SINIR.derinlik ? ayrintiDugum(b, ctx, derinlik) : el('blockquote', null, b.v);
    case 'alinti': { const e = el('blockquote'); if (derinlik < SINIR.derinlik) bloklariCiz(e, mdBloklar(b.v), ctx, derinlik + 1); else e.textContent = b.v; return e; }
    default: {
      const e = el('p'), p = mdSatirIci(b.v);
      const art = [...new Set(p.filter((x) => x.t === 'artefakt').map((x) => x.id))];
      if (art.length && (ctx.kart || 0) < SINIR.artefakt) {   // belge atfı: yalnız tutamaçsa kartlar; cümle içindeyse çip + altında kart (belge başına tek kart)
        const yeni = art.filter((id) => !(ctx.kartli || []).includes(id));
        if (YALNIZ_TUTAMAC(p)) { if (yeni.length) return artefaktKartlari(yeni, ctx); }
        else {
          const alta = yeni.filter((id) => !(ctx.tekBasina || []).includes(id));
          if (alta.length) { const sar = el('div', 'g-artefakt-sar'); ic(e, p, ctx); sar.append(e, artefaktKartlari(alta, ctx)); return sar; }
        }
      }
      if (p.length && p.every((x) => x.t === 'gorsel' || (x.t === 'metin' && !x.v.trim()))) e.className = 'g-gorseller';
      ic(e, e.className ? p.filter((x) => x.t === 'gorsel') : p, ctx); return e;
    }
  }
}
function bloklariCiz(hedef, bloklar, ctx, derinlik) { for (const b of bloklar) hedef.append(blokDugum(b, ctx, derinlik)); }

export function mdCiz(kap, metin) {                       // kap: .md kabı. Değişmeyen blokların düğümü yerinde kalır (akışta titreme yok)
  const bloklar = mdBloklar(metin), ctx = { gorsel: 0, kartli: [], kart: 0, tekBasina: null, kap }, yeni = [];
  if (String(metin || '').includes('artefakt')) ctx.tekBasina = tekBasinaTutamaclar(bloklar);
  oneriEskiyiKaldir(kap);
  let eski = kap._g || [];
  if (eski.length !== kap.children.length) { kap.replaceChildren(); eski = []; }   // kap dışarıdan değişmiş: baştan
  bloklar.forEach((b, i) => {
    const art = ctx.tekBasina && JSON.stringify(b).includes('artefakt');   // kart kararı önceki bloklara ve kendi satırındaki tutamaçlara bağlı: anahtara girer
    const a = JSON.stringify(b) + (ctx.gorsel >= SINIR.gorsel ? '|sinir' : '') + (art ? '|' + ctx.kartli.join(',') + '|' + ctx.tekBasina.join(',') : ''), onceki = eski[i];
    if (onceki && onceki.a === a) { ctx.gorsel += onceki.n; ctx.kartli.push(...onceki.k); ctx.kart += onceki.k.length; yeni.push(onceki); return; }
    const n0 = ctx.gorsel, k0 = ctx.kartli.length, d = blokDugum(b, ctx, 0);
    if (onceki) kap.replaceChild(d, onceki.d); else kap.append(d);
    yeni.push({ a, d, n: ctx.gorsel - n0, k: ctx.kartli.slice(k0) });
  });
  for (let i = bloklar.length; i < eski.length; i++) eski[i].d.remove();
  kap._g = yeni;
}
