// kutuphane.js — Maestro konsolu "Kütüphane" penceresi (2026-12-10): ajanların ve Maestro'nun ürettiği / yüklenen dosyalar (artefaktlar).
// Veri Ubden Ortak servisindedir; sayfa yalnız panelin vekil uçlarıyla konuşur (belirteç panelde kalır):
//   GET  /api/ortak/kutuphane            liste (gorunum, sirket, ajan, q, sayfa, durum)  } aynı kaynak
//   GET  /api/ortak/kutuphane/<id>       ayrıntı + sürümler + notlar                     }
//   GET  /api/ortak/kutuphane/<id>/onizleme?surum=   küçük görsel (tarayıcı önbelleğinde) }
//   POST /api/ortak/kutuphane/<id>/bilet            içerik / indirme / arşivden tek dosya bileti } sahibinin kapısı (X-Maestro-Posta: 1 +
//   POST /api/ortak/kutuphane/<id>/liste | arsivle | geri-al | yorum | render-iptal              } Cloudflare Access belirteci)
//   POST /api/ortak/kutuphane/yukleme …             parçalı yükleme (kt/yukle.js)                }
//   GET  /api/ortak/kutuphane/<id>/icerik | indir | dosya ?bilet=…   dosya akışı (yalnız biletle; Range iletilir)
// Görüntüleyici konsolun İÇİNDE açılır. Konsol 13 GÖRÜNÜM bilir (pdf, gorsel, video, ses, metin, tablo, agac, html, posta, model3d,
// harita, kitap, kart): her görünümün görüntüleyicisi static/kt/ altında ayrı bir ES
// modülüdür ve ilk kez gerektiğinde import() ile yüklenir (ilk sayfa yüklemesine 0 bayt). Tablo ve tarayıcının kendi PDF
// görüntüleyicisi (çerçeve) çekirdektedir. Güvenilmeyen içerik yalnız korumalı çerçevede (sandbox; allow-same-origin HİÇ yok) ya da
// çalışmayan ortam olarak (<img>, <video>, <audio>, metin düğümü) gösterilir; dosya içeriği hiçbir yerde innerHTML ile basılmaz.
// #kutuphane ve #kutuphane/<id> ile açılır. Stil: kutuphane.css (kt-*) + görüntüleyiciler için kt/gor.css (tembel).
import { ARTEFAKT_TUR, artefaktKartModeli, artefaktBellekSil, boyutYazi, goreliZaman, mdCiz } from './md.js';

// ====================================================================================================== saf kısım (DOM yok)
export const BICIM_ADI = { pdf: 'PDF', docx: 'Word', xlsx: 'Excel', html: 'HTML', png: 'PNG', jpg: 'JPEG', webp: 'WebP', gif: 'GIF', avif: 'AVIF', svg: 'SVG', mp4: 'MP4', webm: 'WebM', mov: 'MOV',
  mp3: 'MP3', wav: 'WAV', ogg: 'OGG', m4a: 'M4A', flac: 'FLAC', zip: 'ZIP', tar: 'TAR', tgz: 'TAR.GZ', glb: 'GLB', gltf: 'glTF', stl: 'STL', obj: 'OBJ', csv: 'CSV', txt: 'Metin', md: 'Markdown', json: 'JSON',
  pptx: 'PowerPoint', vtt: 'Altyazı' };
const KIMLIK = /^a_[0-9a-f]{16}$/;
// Görünüm kaydı: ad (çip, rozet), renk (data-tur), simge, modul (kt/<modul>.js; null = çekirdekte çizilir), asama (2 = görüntüleyicisi sonraki aşamada: kart gösterilir).
export const GORUNUM = {
  pdf: { ad: 'Belge', renk: 'pdf', simge: 'belge', modul: null },
  gorsel: { ad: 'Görsel', renk: 'gorsel', simge: 'gorsel', modul: 'gor-gorsel' },
  video: { ad: 'Video', renk: 'video', simge: 'video', modul: 'gor-video' },
  ses: { ad: 'Ses', renk: 'ses', simge: 'ses', modul: 'gor-ses' },
  metin: { ad: 'Metin', renk: 'metin', simge: 'kod', modul: 'gor-metin' },
  tablo: { ad: 'Tablo', renk: 'xlsx', simge: 'tablo', modul: null },
  agac: { ad: 'Arşiv', renk: 'arsiv', simge: 'arsiv', modul: 'gor-agac' },
  html: { ad: 'Sayfa', renk: 'html', simge: 'sayfa', modul: 'gor-html' },
  model3d: { ad: '3B model', renk: 'model', simge: 'kup', modul: 'gor-model3d' },
  posta: { ad: 'E-posta', renk: 'posta', simge: 'zarf', modul: 'gor-posta' },
  harita: { ad: 'Harita', renk: 'diger', simge: 'harita', modul: 'gor-kart', asama: 2 },
  kitap: { ad: 'Kitap', renk: 'diger', simge: 'kitap', modul: 'gor-kart', asama: 2 },
  kart: { ad: 'Dosya', renk: 'diger', simge: 'belge', modul: 'gor-kart' },
};
export const GORUNUMLER = Object.keys(GORUNUM);
const TUR_GORUNUM = { 'belge-pdf': 'pdf', 'belge-docx': 'pdf', 'tablo-xlsx': 'tablo', 'sayfa-html': 'html', 'tasarim-html': 'html', gorsel: 'gorsel', 'video-mp4': 'video' };
const UZANTI = {                                         // uzantı → görünüm (arşiv girişleri ve `gorunum` vermeyen eski servis için)
  gorsel: 'png jpg jpeg gif webp avif svg bmp ico', video: 'mp4 webm mov m4v', ses: 'mp3 wav ogg oga opus m4a flac aac', model3d: 'glb gltf stl obj',
  metin: 'txt log md markdown rst json jsonl yaml yml toml ini cfg conf env xml html htm css scss less js mjs cjs ts tsx jsx vue svelte py rb php go rs java kt cs c h cpp hpp swift sh bash zsh ps1 bat cmd sql ' +
    'csv tsv diff patch tex bib srt vtt dockerfile makefile gitignore tf lua r pl',
};
const UZANTI_GORUNUM = Object.fromEntries(Object.entries(UZANTI).flatMap(([g, l]) => l.split(' ').map((u) => [u, g])));
const DIL = { js: 'javascript', mjs: 'javascript', cjs: 'javascript', jsx: 'javascript', ts: 'typescript', tsx: 'typescript', py: 'python', rb: 'ruby', sh: 'bash', bash: 'bash', zsh: 'bash', ps1: 'powershell',
  yml: 'yaml', yaml: 'yaml', md: 'markdown', markdown: 'markdown', htm: 'xml', html: 'xml', xml: 'xml', svg: 'xml', vue: 'xml', svelte: 'xml', json: 'json', jsonl: 'json', css: 'css', scss: 'scss', less: 'less',
  sql: 'sql', go: 'go', rs: 'rust', java: 'java', kt: 'kotlin', cs: 'csharp', c: 'c', h: 'c', cpp: 'cpp', hpp: 'cpp', php: 'php', swift: 'swift', toml: 'ini', ini: 'ini', cfg: 'ini', conf: 'ini', env: 'ini',
  diff: 'diff', patch: 'diff', dockerfile: 'dockerfile', makefile: 'makefile', lua: 'lua', r: 'r', pl: 'perl', tex: 'latex', bat: 'dos', cmd: 'dos', tf: 'ini' };
export function uzanti(ad) {                             // "a/B.TXT" → "txt"; ".env" → "env"; "Dockerfile" → "dockerfile"; uzantısız → ''
  const s = String(ad || '').toLowerCase().split(/[\\/]/).pop(), i = s.lastIndexOf('.');
  return i >= 0 ? s.slice(i + 1) : (/^(dockerfile|makefile)$/.test(s) ? s : '');
}
export function uzantiGorunum(ad) { return UZANTI_GORUNUM[uzanti(ad)] || 'kart'; }      // uzantının TARAYICIDA doğrudan açılan görünümü (medya, metin); ötekiler 'kart'
// ---- Arşiv girişi ve ikiz planı (2026-12-10 düzeltmesi: PDF / Excel / Word / e-posta / çizim girişleri "çevrimiçi açılamıyor" kartına düşüyordu).
// Sunucuda hazırlanarak açılan uzantılar (ızgara, PDF / GLB / SVG ikizi, döküm): arşiv içe alındıysa koleksiyonun ÜYE artefaktından açılır.
const SUNUCU = { tablo: 'xlsx xlsm xls ods', belge: 'docx doc pptx ppt odt odp rtf', cizim: 'stp step igs iges dxf dwg ai cdr eps ps', arsiv: 'zip tar tgz gz 7z rar', ileti: 'msg' };
const SUNUCU_SINIF = Object.fromEntries(Object.entries(SUNUCU).flatMap(([g, l]) => l.split(' ').map((u) => [u, g])));
export const SUNUCU_NEDEN = { tablo: 'Excel tablosu sunucuda ızgaraya çevrilerek açılır.', belge: 'Ofis belgesi sunucuda PDF ikizine dönüştürülerek açılır.',
  cizim: 'Bu çizim / model biçimi sunucuda bir ikize (GLB, SVG ya da PDF) dönüştürülerek açılır; servis bu ikizleri Ubden Ortak 0.5.1 ile üretmeye başlayacak (o zamana dek belge olur, önizlemesi "yakında" görünür).', arsiv: 'İç içe arşivin dökümünü sunucu çıkarır.', ileti: 'Outlook iletisi (.msg) sunucuda ayrıştırılır.' };
const GIRIS_SIMGE = { pdf: 'pdf', eml: 'posta', msg: 'posta', xlsx: 'tablo', xlsm: 'tablo', xls: 'tablo', ods: 'tablo', csv: 'tablo', tsv: 'tablo', docx: 'pdf', doc: 'pdf', pptx: 'pdf', ppt: 'pdf', odt: 'pdf', odp: 'pdf', rtf: 'pdf',
  zip: 'agac', tar: 'agac', tgz: 'agac', gz: 'agac', '7z': 'agac', rar: 'agac', stp: 'model3d', step: 'model3d', igs: 'model3d', iges: 'model3d', dxf: 'gorsel', dwg: 'gorsel', ai: 'gorsel', cdr: 'gorsel', eps: 'gorsel', ps: 'gorsel' };
export function girisSimgesi(ad) { const u = uzanti(ad); return UZANTI_GORUNUM[u] || GIRIS_SIMGE[u] || 'kart'; }   // ağaçtaki simge / renk (görünüm kaydındaki ad)
const IS_ACIK = ['tahmin', 'onay-bekliyor', 'sirada', 'isleniyor'];
// Arşivdeki bir giriş nasıl açılır. uye: {id, gorunum, …} (arşiv içe alındıysa o girişin üye artefaktı) | null; is: arşivin içe alma işi | null.
//   {tur: 'yerel', gorunum}        giriş baytlarından, üst düzey artefaktla AYNI görüntüleyiciyle (pdf, gorsel, video, ses, metin, model3d, posta)
//   {tur: 'uye', uye}              üye artefaktın görüntüleyicisiyle (ızgara, PDF ikizi, iç içe arşiv, çizim ikizi)
//   {tur: 'eylem', durum, neden}   henüz açılamaz ama ÇIKMAZ değil: 'ice-al' (İçe al ve aç) | 'hazirlaniyor' | 'onay' | 'uye-yok'; her durumda indirilebilir
// Hiçbir uzantı için "çevrimiçi açılamıyor" çıkmazı dönmez.
export function girisPlani(ad, uye, is) {
  const u = uzanti(ad), uid = uye && KIMLIK.test(uye.id || '') ? uye.id : '', sinif = SUNUCU_SINIF[u] || '';
  const yerel = u === 'pdf' ? 'pdf' : u === 'eml' ? 'posta' : (UZANTI_GORUNUM[u] || '');
  if ((u === 'csv' || u === 'tsv') && uid && uye.gorunum === 'tablo') return { tur: 'uye', gorunum: 'tablo', uye: uid, sinif: 'tablo' };
  if (yerel) return { tur: 'yerel', gorunum: yerel, uye: uid, sinif: '' };
  if (uid) return { tur: 'uye', gorunum: GORUNUMLER.includes(uye.gorunum) ? uye.gorunum : 'kart', uye: uid, sinif };
  if (u === 'ai') return { tur: 'yerel', gorunum: 'pdf', uye: '', sinif: 'cizim', pdfImza: true };          // Illustrator dosyası çoğu kez PDF uyumludur: imza (%PDF) tutarsa PDF görüntüleyicide
  const d = is && typeof is === 'object' ? String(is.durum || '') : '';
  const durum = d === 'onay-bekliyor' ? 'onay' : IS_ACIK.includes(d) ? 'hazirlaniyor' : d === 'tamam' ? 'uye-yok' : 'ice-al';
  return { tur: 'eylem', durum, sinif, uye: '', neden: SUNUCU_NEDEN[sinif] || (u ? `".${u}" uzantısı tarayıcıda doğrudan gösterilemiyor; içe alınınca servis türünü içerikten tanır.` : 'Uzantısız dosyanın türünü servis içerikten tanır.') };
}
// Önizleme ikizi: hangi biçimden hangi hedef beklenir (servisin dönüştürme hedefleri arasından ilk uyan seçilir).
const ONIZLEME_HEDEF = { stp: ['glb'], step: ['glb'], igs: ['glb'], iges: ['glb'], dxf: ['svg', 'pdf'], dwg: ['svg', 'pdf'], ai: ['pdf'], cdr: ['svg', 'pdf'], eps: ['svg', 'pdf'], ps: ['pdf'] };
export function onizlemeHedefi(bicim, hedefler) {
  const b = String(bicim || '').toLowerCase(), l = Array.isArray(hedefler) ? hedefler : [];
  return (ONIZLEME_HEDEF[b] || ['pdf', 'png', 'jpg']).find((x) => l.includes(x)) || '';
}
// "Önizleme" durumu (çıkmaz kart yerine): kart = artefakt kartı (icerik.ikiz), s = /donusum yanıtı ({tamam, hedefler, isler, isci, kuyruk}) | null (henüz okunmadı).
//   {durum: 'hazirlaniyor' | 'urun' | 'olustur' | 'hata' | 'yakinda' | 'bekle' | 'acilamaz', baslik, metin, hedef?, is?, urun?}
export function hazirlaDurumu(kart, s) {
  const k = kart || {}, b = String(k.bicim || '').toLowerCase(), ic = k.icerik && typeof k.icerik === 'object' ? k.icerik : {}, ad = b ? '.' + b : 'bu biçim';
  const beklenen = (ONIZLEME_HEDEF[b] || []).map((x) => x.toUpperCase()).join(' / ');
  const on = k.onizleme && typeof k.onizleme === 'object' ? k.onizleme : null;      // Ortak 0.5.1: {durum, neden?, tur?, istenebilir?}
  if (on && (on.durum === 'sirada' || on.durum === 'isleniyor')) return { durum: 'hazirlaniyor', ikiz: true, baslik: 'Önizleme hazırlanıyor', metin: 'Servis bu dosyanın önizleme ikizini üretiyor (' + (on.durum === 'sirada' ? 'sırada' : 'işleniyor') + (on.tur ? ', ' + String(on.tur).toUpperCase() : '') + '); hazır olunca burada açılır.' };
  if (on && on.durum === 'yok' && on.istenebilir === true) return { durum: 'olustur', ikiz: true, hedef: String(on.tur || ''), baslik: 'Önizleme henüz üretilmedi', metin: (on.neden ? String(on.neden).slice(0, 240) + '. ' : '') + 'Önizleme ikizi istenince üretilir; yeni belge açılmaz.' };
  if (on && on.durum === 'yok' && on.neden) return { durum: 'yakinda', baslik: 'Bu dosya çevrimiçi önizlenemiyor', metin: String(on.neden).slice(0, 240) };
  // PDF ikizi HAZIR ama kart görünümüne düşüldü: tarayıcının yerleşik PDF görüntüleyicisi yok (telefon tarayıcıları). "Önizleme oluştur" DENMEZ
  // (ikiz zaten var; dönüştürme gereksiz bir kopya belge açardı): indirip cihazın PDF okuyucusunda açılır (canlı bulgu, 2026-12-10: .ai / .eps üyesi).
  if (on && on.durum === 'hazir' && k.gorunum === 'pdf' && (Array.isArray(k.ikizler) ? k.ikizler : Object.keys(k.ikizler || {})).includes('pdf'))
    return { durum: 'acilamaz', baslik: 'Önizleme hazır; bu tarayıcıda PDF görüntüleyici yok', metin: `${ad} dosyasının PDF önizlemesi üretilmiş durumda, ancak bu tarayıcının yerleşik PDF görüntüleyicisi yok. Dosyayı indirip cihazınızın PDF okuyucusunda açabilirsiniz; yeniden dönüştürmeye gerek yok.` };
  if (ic.ikiz === 'sirada' || ic.ikiz === 'isleniyor') return { durum: 'hazirlaniyor', baslik: 'Önizleme hazırlanıyor', metin: 'Servis bu dosyanın ikizini üretiyor (' + (ic.ikiz === 'sirada' ? 'dönüştürme sırada' : 'dönüştürülüyor') + '); hazır olunca burada açılır.' };
  if (!s) return { durum: 'bekle', baslik: 'Önizleme durumu okunuyor…', metin: '' };
  const isler = Array.isArray(s.isler) ? s.isler : [], acik = isler.find((i) => i && (i.durum === 'sirada' || i.durum === 'isleniyor'));
  const yol = (i) => (Array.isArray(i.yol) && i.yol.length ? i.yol.join(' → ') : '');
  if (acik) return { durum: 'hazirlaniyor', is: acik, baslik: 'Önizleme hazırlanıyor', metin: [acik.durum === 'sirada' ? 'dönüştürme sırada' : 'dönüştürülüyor', yol(acik),
    s.kuyruk && s.kuyruk.sirada > 1 ? `kuyrukta ${s.kuyruk.sirada} iş` : '', s.isci === false ? 'dönüştürme işçisi şu an bağlı değil: iş sırada bekler' : ''].filter(Boolean).join(' · ') };
  const hedef = s.tamam === false ? '' : onizlemeHedefi(b, s.hedefler);
  const biten = isler.find((i) => i && i.durum === 'tamam' && Array.isArray(i.urunler) && i.urunler.some((u) => KIMLIK.test(u.id || '')) && (!hedef || i.yol[i.yol.length - 1] === hedef || i.urunler.some((u) => u.bicim === hedef)));
  if (biten) return { durum: 'urun', is: biten, urun: biten.urunler.find((u) => KIMLIK.test(u.id || '')).id, baslik: 'Önizleme hazır', metin: [yol(biten), 'dönüştürülen kopya ayrı bir belge olarak açılır'].filter(Boolean).join(' · ') };
  const hatali = ic.ikiz === 'hata' ? String(ic.hata || ic.ikiz_hata || '').slice(0, 200) : (isler[0] && isler[0].durum === 'hata' ? String(isler[0].hata || '').slice(0, 200) : '');
  if (hedef) return { durum: hatali ? 'hata' : 'olustur', hedef, baslik: hatali ? 'Önizleme oluşturulamadı' : 'Önizleme henüz oluşturulmadı',
    metin: hatali ? 'Neden: ' + hatali + '. Yeniden deneyebilirsiniz.' : `${ad} dosyası ${hedef.toUpperCase()} kopyasına dönüştürülerek açılır; kopya Kütüphane'ye ayrı bir belge olarak eklenir.` };
  if (s.tamam === false) return { durum: 'yakinda', baslik: 'Önizleme oluşturulamıyor', metin: 'Dönüştürme seçenekleri okunamadı: ' + String(s.neden || 'servis yanıt vermedi').slice(0, 200) };
  if (hatali) return { durum: 'hata', hedef: '', baslik: 'Önizleme oluşturulamadı', metin: 'Neden: ' + hatali };
  return { durum: 'yakinda', baslik: 'Bu tür için önizleme henüz yok', metin: beklenen ? `Servis ${ad} dosyasından ${beklenen} ikizi üretmeyi henüz desteklemiyor (Ubden Ortak 0.5.1 ile gelecek). İkiz gelince bu dosya kendiliğinden görüntüleyicide açılır.`
    : (ic.durum === 'yok' && ic.not ? 'Servis: ' + String(ic.not).slice(0, 200) + '. ' : '') + `Servisin ${ad} için ürettiği bir görünüm ya da dönüştürme hedefi yok.` };
}
export function tekRenkMi(rgba, esik = 8) {              // küçük resmin pikselleri (RGBA) tek renk mi: parlaklık aralığı eşiğin altındaysa "boş sayfa"
  if (!rgba || rgba.length < 4) return false;
  let enk = 255, enb = 0;
  for (let i = 0; i + 3 < rgba.length; i += 4) { const p = rgba[i + 3] < 8 ? 255 : (rgba[i] * 299 + rgba[i + 1] * 587 + rgba[i + 2] * 114) / 1000; if (p < enk) enk = p; if (p > enb) enb = p; if (enb - enk > esik) return false; }
  return true;
}
// Boş sayfa denetimi hangi PDF'e uygulanır: küçük resmi olan, tek sayfalı (ya da sayfa sayısı bilinmeyen) belge. (PDF uyumlu kaydedilmiş Illustrator
// dosyasının PDF bölümü çoğu kez BOŞ çizilir; servis onu düz PDF sayar, dosya adı da .pdf olur: uzantıdan ayırt edilemez.)
export function bosDenetlenir(gor, surum, kart) {
  const d = ((surum && surum.dosyalar) || []).find((x) => x && x.bicim === (gor && gor.bicim)) || {}, sayfa = Number(d.sayfa || (kart && kart.sayfa)) || 0;
  return !!(gor && gor.id === 'pdf' && surum && surum.onizleme_url && sayfa <= 1);
}
export function pdfImzali(bayt) {                        // ilk 1 KB içinde "%PDF-" (Illustrator .ai dosyasının PDF uyumlu kaydı)
  const b = bayt instanceof Uint8Array ? bayt : new Uint8Array(bayt || 0), n = Math.min(b.length - 4, 1024);
  for (let i = 0; i < n; i++) if (b[i] === 0x25 && b[i + 1] === 0x50 && b[i + 2] === 0x44 && b[i + 3] === 0x46 && b[i + 4] === 0x2d) return true;
  return false;
}
export function icerikDurumu(ic) {                       // kart.icerik → yan paneldeki satırlar: {dizin, ocr, ocrVar, bekliyor}
  const i = ic && typeof ic === 'object' ? ic : {}, o = i.ocr && typeof i.ocr === 'object' ? i.ocr : {}, n = (v) => (Number.isFinite(v) && v > 0 ? v : 0);
  const dizin = { tamam: 'dizinde', 'ocr-bekliyor': 'dizinde, OCR sürüyor', yok: 'metin yok', hata: 'hata' }[i.durum] || (i.durum ? String(i.durum) : 'sırada');
  const ayr = [n(i.parca) ? n(i.parca) + ' pasaj' : '', i.dil && i.dil !== '?' ? String(i.dil).toUpperCase() : '', i.kismi ? 'kısmi' : ''].filter(Boolean).join(' · ');
  const gerek = n(o.gerek);
  return { dizin: [dizin, ayr].filter(Boolean).join(' · '), not: String(i.hata || i.not || '').slice(0, 240), ocrVar: gerek > 0, bekliyor: i.durum === 'ocr-bekliyor' || n(o.bekleyen) > 0,
    ocr: gerek ? [`${gerek} taranmış sayfa`, n(o.yerel) ? n(o.yerel) + ' yerel OCR' : '', n(o.openai) ? n(o.openai) + ' görsel okuma' : '', n(o.bekleyen) ? n(o.bekleyen) + ' bekliyor' : ''].filter(Boolean).join(' · ') : '' };
}
export function isOzeti(is) {                            // içe alma işi → {acik, yuzde, yazi, sayim} (koleksiyon kartı ve sayfası)
  if (!is || typeof is !== 'object') return null;
  const s = is.sayim || {}, k = is.icerik || {}, n = (v) => (Number.isFinite(v) && v > 0 ? v : 0), acik = IS_ACIK.includes(is.durum);
  const biten = n(s.islenen) + n(s.yinelenen) + n(s.atlanan) + n(s.hatali), yuzde = acik ? (n(s.toplam) ? Math.min(99, Math.floor(biten / n(s.toplam) * 100)) : 0) : (Number.isFinite(k.yuzde) ? Math.max(0, Math.min(100, Math.round(k.yuzde))) : 100);
  const ad = { tahmin: 'hazırlanıyor', 'onay-bekliyor': 'onayınızı bekliyor', sirada: 'sırada', isleniyor: 'içe alınıyor', tamam: 'tamamlandı', iptal: 'iptal edildi', hata: 'hata' }[is.durum] || '';
  return { acik, onay: is.durum === 'onay-bekliyor', durum: ad, yuzde, sayim: `toplam ${n(s.toplam)} · işlenen ${n(s.islenen)} · atlanan ${n(s.atlanan) + n(s.yinelenen)} · hatalı ${n(s.hatali)} · OCR bekleyen ${n(s.ocr_bekleyen)}`,
    kalan: n(s.bekleyen), hata: String(is.hata || '').slice(0, 200) };
}
export function tahminYazi(t) {                          // maliyet tahmini → cümle ('' = tahmin yok)
  if (!t || typeof t !== 'object' || !Number.isFinite(t.toplam_usd)) return '';
  const usd = (v) => (v < 0.01 ? '< 0,01' : v.toFixed(2).replace('.', ',')) + ' USD';
  return [`Tahmini maliyet ${usd(t.toplam_usd)}` + (Number.isFinite(t.toplam_usd_en_cok) && t.toplam_usd_en_cok > t.toplam_usd ? ` (en çok ${usd(t.toplam_usd_en_cok)})` : ''),
    Number.isFinite(t.dosya) ? `${t.dosya} dosya` : '', Number.isFinite(t.ocr_sayfa_en_cok) && t.ocr_sayfa_en_cok > 0 ? `görsel okuma en çok ${t.ocr_sayfa_en_cok} sayfa` : '',
    Number.isFinite(t.kalan_aylik_usd) ? `bu ay kalan sınır ${usd(t.kalan_aylik_usd)}` : ''].filter(Boolean).join(' · ');
}
export function dilBul(ad, ipucu) {                      // vurgulama dili (highlight.js adı); bilinmiyorsa ''
  const i = String(ipucu || '').toLowerCase();
  return /^[a-z0-9+#-]{1,20}$/.test(i) && i !== 'text' ? (DIL[i] || i) : (DIL[uzanti(ad)] || '');
}
export function gorunumBul(k) {                          // kart → 13 görünümden biri. Servis verdiyse o; yoksa tür → içerik türü → uzantı
  if (!k || typeof k !== 'object') return 'kart';
  if (GORUNUMLER.includes(k.gorunum)) return k.gorunum;
  if (TUR_GORUNUM[k.tur]) return TUR_GORUNUM[k.tur];
  const m = String(k.mime || '').toLowerCase();
  if (m.startsWith('video/')) return 'video';
  if (m.startsWith('audio/')) return 'ses';
  if (m.startsWith('image/')) return 'gorsel';
  if (m === 'application/pdf') return 'pdf';
  if (m.startsWith('model/')) return 'model3d';
  if (m.startsWith('text/')) return 'metin';
  const u = UZANTI_GORUNUM[String(k.bicim || '').toLowerCase()] || UZANTI_GORUNUM[uzanti(k.ad)];
  return u || 'kart';                                    // zip / tar: dökümü servis üretir; `gorunum` gelmediyse (eski servis) yalnız kart
}
// Korumalı çerçevenin sandbox özniteliği. Betik yalnız servisin betikli saydığı türde (ham tasarım / yüklenen HTML, site zip);
// allow-same-origin, allow-top-navigation, allow-popups, allow-forms HİÇBİR durumda verilmez.
const SANDBOX_IZINLI = ['allow-scripts', 'allow-pointer-lock'];
export function sandboxSec(o) {
  const l = [];
  if (o && o.alt === 'site-zip') l.push('allow-scripts', 'allow-pointer-lock');
  else if (o && (o.tur === 'tasarim-html' || o.betikli === true)) l.push('allow-scripts');
  return l.filter((x) => SANDBOX_IZINLI.includes(x)).join(' ');
}
export function sureYazi(sn) {                           // 75 → "1:15"; 3725 → "1:02:05"; geçersiz → ''
  if (sn == null || sn === '') return '';
  sn = Number(sn); if (!Number.isFinite(sn) || sn < 0) return '';
  sn = Math.round(sn); const s = Math.floor(sn / 3600), d = Math.floor(sn % 3600 / 60), k = sn % 60, iki = (n) => String(n).padStart(2, '0');
  return s ? `${s}:${iki(d)}:${iki(k)}` : `${d}:${iki(k)}`;
}
export function yolGecerli(yol) {                        // arşiv giriş yolu (panel ve servis de denetler): göreli, `.` / `..` bölümsüz, ters bölüsüz
  if (typeof yol !== 'string' || !yol || yol.length > 600 || yol.startsWith('/') || /[\\\x00-\x1f\x7f]/.test(yol)) return false;
  const p = yol.split('/');
  return p.length <= 12 && p.every((b) => b && b !== '.' && b !== '..' && b.length <= 240 && b === b.trim()) && !/^[A-Za-z]:/.test(p[0]);
}
export function agacKur(girisler) {                      // [{yol, boyut}] → iç içe ağaç; klasörler önce, adlar Türkçe sırayla; klasör boyutu ve dosya sayısı toplanır
  const kok = { ad: '', yol: '', klasor: true, boyut: 0, sayi: 0, cocuklar: [] }, dizin = new Map([['', kok]]);
  for (const g of Array.isArray(girisler) ? girisler : []) {
    if (!g || !yolGecerli(g.yol)) continue;
    const p = g.yol.split('/'), boyut = Number.isFinite(g.boyut) && g.boyut > 0 ? g.boyut : 0, zincir = [kok]; let ust = kok, yol = '';
    for (let i = 0; i < p.length - 1; i++) {
      yol += (yol ? '/' : '') + p[i];
      let d = dizin.get(yol);
      if (!d) { d = { ad: p[i], yol, klasor: true, boyut: 0, sayi: 0, cocuklar: [] }; dizin.set(yol, d); ust.cocuklar.push(d); }
      ust = d; zincir.push(d);
    }
    ust.cocuklar.push({ ad: p[p.length - 1], yol: g.yol, klasor: false, boyut, sifreli: !!g.sifreli });
    for (const d of zincir) { d.boyut += boyut; d.sayi += 1; }
  }
  const sirala = (d) => { d.cocuklar.sort((a, b) => (b.klasor - a.klasor) || a.ad.localeCompare(b.ad, 'tr', { numeric: true })); d.cocuklar.forEach((c) => c.klasor && sirala(c)); };
  sirala(kok);
  return kok;
}
export function parcalar(boyut, parcaBoyu) {             // parçalı yükleme: [{no, bas, son}] (son hariç)
  const l = []; if (!(boyut > 0) || !(parcaBoyu > 0)) return l;
  for (let bas = 0, no = 1; bas < boyut; bas += parcaBoyu, no++) l.push({ no, bas, son: Math.min(boyut, bas + parcaBoyu) });
  return l;
}
export function komsu(kartlar, id, yon) {                // görüntüleyicide ← / →: listede önceki / sonraki artefaktın kimliği ('' = yok)
  const i = (kartlar || []).findIndex((k) => k && k.id === id);
  const k = i < 0 ? null : kartlar[i + (yon < 0 ? -1 : 1)];
  return k && KIMLIK.test(k.id || '') ? k.id : '';
}
export function cipler(sayilar, kartlar) {               // tür çipleri: görünüm kaydı sırasıyla; sayı servisten (yoksa yüklenen kartlardan, sayısız)
  const yerel = {}; for (const k of kartlar || []) { const g = gorunumBul(k); yerel[g] = (yerel[g] || 0) + 1; }
  const kaynak = sayilar && typeof sayilar === 'object' ? sayilar : null;
  return GORUNUMLER.filter((g) => ((kaynak || yerel)[g] || 0) > 0).map((g) => ({ deger: g, ad: GORUNUM[g].ad, sayi: kaynak ? kaynak[g] : null }));
}
export function renderDurumu(k) {                        // kartın render işi → {acik, durum, yazi}; iş yoksa / bittiyse acik=false
  const r = k && k.render && typeof k.render === 'object' ? k.render : null, d = r ? String(r.durum || '') : '';
  const yazi = { sirada: 'sırada', isleniyor: 'işleniyor', hata: 'render hatası', iptal: 'iptal edildi' }[d] || '';
  return { acik: d === 'sirada' || d === 'isleniyor', durum: d, yazi, hata: r && d === 'hata' ? String(r.hata || '').slice(0, 200) : '' };
}
export function rotaCoz(hash) {                         // "#kutuphane" | "#kutuphane/a_…" → {id}; ilgisizse null
  const m = /^#kutuphane(?:\/(a_[0-9a-f]{16}))?\/?$/.exec(String(hash || ''));
  return m ? { id: m[1] || '' } : null;
}
export function rotaYaz(id) { return '#kutuphane' + (KIMLIK.test(id || '') ? '/' + id : ''); }
export function sorguKur(s) {                           // süzgeç → "?gorunum=…&q=…" (boş alan yazılmaz; ilk sayfa yazılmaz)
  const p = new URLSearchParams(), q = String(s.q || '').replace(/\s+/g, ' ').trim().slice(0, 120), sirket = String(s.sirket || '').trim().slice(0, 80);
  if (s.tur in ARTEFAKT_TUR) p.set('tur', s.tur);
  if (GORUNUMLER.includes(s.gorunum)) p.set('gorunum', s.gorunum);
  if (sirket) p.set('sirket', sirket);
  if (/^[a-z0-9][a-z0-9._-]{0,39}$/.test(s.ajan || '')) p.set('ajan', s.ajan);
  if (q) p.set('q', q);
  if (s.arsiv) p.set('durum', 'arsiv');
  if (Number.isInteger(s.sayfa) && s.sayfa > 1) p.set('sayfa', String(s.sayfa));
  const y = p.toString();
  return y ? '?' + y : '';
}
export function suzgecDolu(s) { return !!(s.tur || s.gorunum || s.sirket || s.ajan || String(s.q || '').trim() || s.arsiv); }
export function kartlariBirlestir(eski, yeni) {         // sayfalar üst üste: kimliği yinelenen kart bir kez (yenisi geçerli), sıra korunur
  const c = new Map();
  for (const k of [...eski, ...yeni]) if (k && KIMLIK.test(k.id || '')) c.set(k.id, k);
  return [...c.values()];
}
export function secenekler(onceki, kartlar, turler) {   // süzgeç seçenekleri birikir (süzünce seçenek kaybolmasın)
  const s = { turler: [], sirketler: [...(onceki && onceki.sirketler || [])], ajanlar: [...(onceki && onceki.ajanlar || [])] };
  for (const [tur, b] of Object.entries(ARTEFAKT_TUR)) { const n = Number(turler && turler[tur]) || 0; if (n > 0) s.turler.push({ deger: tur, ad: b.ad, sayi: n }); }
  for (const k of kartlar || []) {
    const sirket = String(k.sirket || '').trim(), a = k.ajan || {};
    if (sirket && !s.sirketler.includes(sirket)) s.sirketler.push(sirket);
    if (a.key && !s.ajanlar.some((x) => x.key === a.key)) s.ajanlar.push({ key: String(a.key), ad: String(a.ad || a.key) });
  }
  s.sirketler.sort((a, b) => a.localeCompare(b, 'tr')); s.ajanlar.sort((a, b) => a.ad.localeCompare(b.ad, 'tr'));
  return s;
}
// Sürümün konsolda açılabilen görünümleri (sekmeler). pdfVar: tarayıcının kendi PDF görüntüleyicisi var mı; dar: telefon yerleşimi.
// Her öğe: {id: görünüm kaydındaki ad (ya da 'onizleme'), ad, bicim: biletle istenecek dosya biçimi, betikli?, site?}.
const GORSEL_BICIM = ['png', 'jpg', 'webp', 'gif', 'avif'], VIDEO_BICIM = ['mp4', 'webm', 'mov'], SES_BICIM = ['mp3', 'wav', 'ogg', 'm4a', 'flac'], MODEL_BICIM = ['glb', 'gltf', 'stl', 'obj'];
export function gorunumler(ayrinti, surum, pdfVar, dar) {
  const kart = (ayrinti && ayrinti.kart) || null, tur = (kart && kart.tur) || 'diger', dosyalar = (surum && surum.dosyalar) || [], var_ = (b) => dosyalar.some((d) => d.bicim === b);
  const disa = (ayrinti && Array.isArray(ayrinti.disa_aktarim) ? ayrinti.disa_aktarim : []), l = [];
  const asil = dosyalar[0] || {}, alt = (kart && kart.alt) || '', bul = (liste) => dosyalar.find((d) => liste.includes(d.bicim));
  const ikiz = (b) => ((surum && Array.isArray(surum.ikizler) ? surum.ikizler : []).some((x) => x && x.bicim === b)) || (kart && Array.isArray(kart.ikizler) && kart.ikizler.includes(b));
  const g = kart ? gorunumBul({ ...kart, bicim: kart.bicim || asil.bicim, mime: kart.mime || asil.mime }) : 'kart';
  const htmlAsil = tur === 'sayfa-html' || tur === 'tasarim-html';
  if (g === 'tablo') { if (var_('xlsx')) l.push({ id: 'tablo', ad: 'Tablo', bicim: 'xlsx' }); else if (var_('csv')) l.push({ id: 'tablo', ad: 'Tablo', bicim: 'izgara' }); }
  if (g === 'gorsel') {
    const d = bul(GORSEL_BICIM);
    if (ikiz('svgt')) l.push({ id: 'gorsel', ad: 'Görsel', bicim: 'svgt', vektor: true });      // temizlenmiş SVG ikizi (yalnız <img>)
    else if (d) l.push({ id: 'gorsel', ad: 'Görsel', bicim: d.bicim });
  }
  if (g === 'video') l.push({ id: 'video', ad: 'Video', bicim: (bul(VIDEO_BICIM) || {}).bicim || 'mp4' });   // sürümü henüz olmayan (render bekleyen) video da buradan açılır
  if (g === 'ses' && bul(SES_BICIM)) l.push({ id: 'ses', ad: 'Ses', bicim: bul(SES_BICIM).bicim });
  if (g === 'model3d' && bul(MODEL_BICIM)) l.push({ id: 'model3d', ad: '3B', bicim: bul(MODEL_BICIM).bicim });
  if (g === 'html' && alt === 'site-zip') l.push({ id: 'html', ad: 'Site', bicim: '', site: true, betikli: true }, { id: 'agac', ad: 'Dosyalar', bicim: '' });
  if (tur === 'koleksiyon' || alt === 'koleksiyon') l.push({ id: 'koleksiyon', ad: 'Koleksiyon', bicim: '' });
  else if (g === 'agac') l.push({ id: 'agac', ad: 'Dosyalar', bicim: '' });
  // İkiz öncelikli seçim (0.5.1 hazırlığı): servis bu dosya için bir ikiz ürettiyse görüntüleyici ONUNLA açılır (GLB → 3B, SVG / görsel → görsel, PDF → PDF aşağıda).
  if (!l.some((x) => x.id === 'model3d') && ikiz('glb')) l.push({ id: 'model3d', ad: '3B', bicim: 'glb' });
  if (!l.some((x) => x.id === 'gorsel')) {
    const gi = ['svgt', 'svg'].find(ikiz) || GORSEL_BICIM.find((b) => ikiz(b) && !var_(b));
    if (gi && (g !== 'gorsel' || gi !== 'svg')) l.push({ id: 'gorsel', ad: 'Görsel', bicim: gi, vektor: gi === 'svgt' || gi === 'svg' });
  }
  if (alt === 'eposta' && asil.bicim === 'eml') l.push({ id: 'posta', ad: 'E-posta', bicim: 'eml' });
  if (g === 'metin') { if (ikiz('metin') && !['txt', 'md', 'json', 'csv'].includes(asil.bicim)) l.push({ id: 'metin', ad: 'Metin', bicim: 'metin' }); else if (asil.bicim) l.push({ id: 'metin', ad: l.some((x) => x.id === 'posta') ? 'Kaynak' : 'Metin', bicim: asil.bicim }); }
  if (asil.bicim === 'ai' && !var_('pdf') && !ikiz('pdf') && pdfVar) l.push({ id: 'pdf', ad: 'PDF', bicim: 'ai', imza: true });   // PDF uyumlu .ai: imza tutarsa ikizi beklemeden
  if ((var_('pdf') || ikiz('pdf')) && pdfVar) l.push({ id: 'pdf', ad: 'PDF', bicim: 'pdf' });   // ikiz: ofis belgesinin PDF ikizi
  if (alt !== 'site-zip' && (var_('html') || (!htmlAsil && g === 'pdf' && disa.includes('html') && (!pdfVar || dar || !var_('pdf'))))) {
    l.push({ id: 'html', ad: htmlAsil ? 'Sayfa' : 'Okuma görünümü', bicim: 'html', betikli: tur === 'tasarim-html' });
    if (htmlAsil && var_('html')) l.push({ id: 'metin', ad: 'Kaynak', bicim: 'html', dil: 'xml' });
  }
  if (g === 'pdf' && ikiz('metin') && !l.some((x) => x.id === 'metin')) l.push({ id: 'metin', ad: 'Metin', bicim: 'metin' });   // ofis belgesinin düz metin ikizi
  const ic = (kart && kart.icerik && typeof kart.icerik === 'object') ? kart.icerik : {};
  if (g === 'pdf' && ic.parca > 0 && ic.ocr && ic.ocr.gerek > 0 && !l.some((x) => x.id === 'metin')) l.push({ id: 'metin', ad: 'Okunan metin', bicim: '', okunan: true });   // taranmış PDF: OCR metni
  if (!l.length) l.push(kart && !['pdf', 'tablo', 'html', 'gorsel'].includes(g) ? { id: 'kart', ad: 'Bilgi', bicim: '' } : { id: 'onizleme', ad: 'Önizleme', bicim: '' });
  let varsayilan = l[0].id;
  if (htmlAsil && l.some((x) => x.id === 'html')) varsayilan = 'html';
  else if (dar && g === 'pdf' && l.some((x) => x.id === 'html')) varsayilan = 'html';   // telefonda akan metin PDF'ten rahat okunur
  return { liste: l, varsayilan, gorunum: g };
}
const TUREV = ['kisa', 'svgt', 'liste', 'metin', 'poster'];        // türev dosyalar (kısa önizleme, temiz SVG, arşiv dökümü, düz metin) indirme listesine girmez
export function indirmeler(surum, disa) {               // sürümdeki dosyalar + istenince üretilecek biçimler
  const l = ((surum && surum.dosyalar) || []).filter((d) => /^[a-z0-9]{2,5}$/.test(d.bicim || '') && !TUREV.includes(d.bicim)).map((d) => ({ bicim: d.bicim, ad: BICIM_ADI[d.bicim] || d.bicim.toUpperCase(), boyut: boyutYazi(d.boyut),
    bayt: Number(d.boyut) || 0, depo: !!d.s3, hazir: true }));
  for (const b of Array.isArray(disa) ? disa : []) if (/^[a-z0-9]{2,5}$/.test(b) && !TUREV.includes(b) && !l.some((x) => x.bicim === b)) l.push({ bicim: b, ad: BICIM_ADI[b] || b.toUpperCase(), boyut: '', bayt: 0, depo: false, hazir: false });
  return l;
}
const SAYI_HUCRE = /^[+\-−]?\s*[$€₺£%]?\s*\d[\d.,\s]*\s*(?:%|[A-Za-zçğıöşüÇĞİÖŞÜ₺$€£]{1,5})?$/;
export function izgaraModeli(j) {                       // servisin JSON ızgarası → tablo modeli (her hücre metin); geçersizse null
  if (!j || typeof j !== 'object' || j.bicim !== 'izgara' || !Array.isArray(j.sutunlar) || !Array.isArray(j.satirlar)) return null;
  const hucre = (v) => (v == null ? '' : String(v).slice(0, 2000));
  const sutunlar = j.sutunlar.slice(0, 60).map((s) => ({ ad: hucre(s && typeof s === 'object' ? s.ad : s), sag: !!(s && s.hiza === 'sag') }));
  const satirlar = j.satirlar.slice(0, 1000).map((r) => sutunlar.map((_, i) => hucre(Array.isArray(r) ? r[i] : '')));
  sutunlar.forEach((s, i) => { if (!s.sag) { const dolu = satirlar.map((r) => r[i]).filter(Boolean); s.sag = dolu.length > 0 && dolu.every((x) => SAYI_HUCRE.test(x)); } });
  const n = Number.isInteger(j.satir_sayisi) && j.satir_sayisi >= 0 ? j.satir_sayisi : satirlar.length;
  return { ad: hucre(j.ad), sayfalar: (Array.isArray(j.sayfalar) ? j.sayfalar : []).slice(0, 20).map(hucre), sutunlar, satirlar,
    toplam: Array.isArray(j.toplam) ? sutunlar.map((_, i) => hucre(j.toplam[i])) : null, satirSayisi: n, kesik: n > satirlar.length };
}
export function tarihSaat(iso) {                        // "09.12.2026 22:00" (iş saat dilimi); geçersiz → ''
  const t = Date.parse(iso || ''); if (!Number.isFinite(t)) return '';
  const p = Object.fromEntries(new Intl.DateTimeFormat('tr-TR', { timeZone: globalThis.maestroGenel?.is, day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit', hour12: false })
    .formatToParts(new Date(t)).map((x) => [x.type, x.value]));
  return `${p.day}.${p.month}.${p.year} ${p.hour}:${p.minute}`;
}
export function surumSatiri(s, simdi) {                 // sürüm listesindeki satır
  const y = (s && s.yazar) || {};
  return { no: s.surum, etiket: 'v' + s.surum, zaman: goreliZaman(s.olusturma, simdi), zamanTam: tarihSaat(s.olusturma), yazar: String(y.ad || y.key || ''), notu: String(s.notu || '').slice(0, 300) };
}
export function notSonucu(j) {                          // yorum yanıtı → sahibine söylenecek cümle
  if (!j || !j.tamam) return (j && j.neden) || 'Not gönderilemedi.';
  return j.goreve_yazildi && j.gorev ? `Not kaydedildi ve ${j.gorev} görevine yazıldı. Ajan düzeltince yeni sürüm burada görünür.`
    : 'Not kaydedildi. Bu belgenin bağlı görevi yok; ajan kendiliğinden uyarılmadı.';
}
export function sayacYazi(toplam, suzgecli) { return toplam === 0 ? (suzgecli ? 'eşleşen belge yok' : 'belge yok') : toplam + ' belge'; }
export const ICE_ALMA_ROZET = { iceriliyor: 'içe alınıyor', alindi: 'içe alındı', alinmadi: 'içe alınmadı' };   // Ortak 0.5.8 arşiv kartı rozeti
export function kartEtiketi(k) {                        // kartın tür rozeti: bilinen belge türünde eski ad (PDF, Word, Excel…), ötekilerde görünümün adı
  if (k && k.tur === 'koleksiyon') return { ad: 'Koleksiyon', renk: 'arsiv', simge: 'klasor', gorunum: 'agac' };
  const g = gorunumBul(k), b = GORUNUM[g], eski = k && k.tur in ARTEFAKT_TUR && k.tur !== 'diger' ? ARTEFAKT_TUR[k.tur] : null;
  return eski ? { ad: eski.ad, renk: eski.renk, simge: eski.simge, gorunum: g } : { ad: k && k.alt === 'site-zip' ? 'Site' : k && k.alt === 'vektor' ? 'Vektör' : b.ad, renk: b.renk, simge: b.simge, gorunum: g };
}
// ---- v5 (2026-12-10): arşiv + koleksiyon TEK kart, koleksiyonun içe alma hali, ölçünün birimi.
// Koleksiyon kartının / sayfasının kaynak arşivi (panelin `kaynak_arsiv` alanı: {id, ad, boyut, bicim, durum}) → {id, ad, boyut, arsivde} | null.
export function kaynakArsiv(k) {
  const a = k && k.kaynak_arsiv;
  if (!a || typeof a !== 'object' || !KIMLIK.test(a.id || '')) return null;
  return { id: a.id, ad: String(a.ad || 'arşiv').replace(/\s+/g, ' ').trim().slice(0, 180) || 'arşiv', boyut: boyutYazi(a.boyut), arsivde: a.durum === 'arsiv' };
}
export function kolOzet(k) {                             // koleksiyon kartının özetinden dosya sayısı ve türler (içe alma işi bilinmiyorsa): "koleksiyon | 7 belge: step 1, ai 1 | …"
  const m = /(?:^|\|)\s*(\d{1,6}) belge(?::\s*([^|]*))?/.exec(String((k && k.ozet) || ''));
  if (!m) return null;
  const turler = String(m[2] || '').split(',').map((x) => /^\s*([a-z0-9]{1,6}) (\d{1,6})\s*$/i.exec(x)).filter(Boolean).map((x) => [x[1].toLowerCase(), Number(x[2])]);
  return { uye: Number(m[1]), turler: turler.slice(0, 5) };
}
// Koleksiyonun içe alma hali (kart ve sayfa). is: içe alma işi | null; d: koleksiyonun `durum` nesnesi ({uye, bitti, yuzde, hal}; kartta işin `icerik`i) | null;
// iptalIstendi: sahibi "İptal"e bastı, servis işi henüz kapatmadı. Servisin `hal` alanı (Ortak 0.5.3: isleniyor | tamam | iptal | bos) varsa o geçerlidir;
// yoksa işin durumundan ve sayımdan türetilir. Üyesiz, açık işi olmayan koleksiyon HİÇBİR durumda "işleniyor" yazmaz.
//   → {hal: 'iptal-ediliyor' | 'onay' | 'aliniyor' | 'isleniyor' | 'tamam' | 'iptal' | 'bos' | 'hata' | '', yazi, acik, yuzde, uye}
const HALLER = ['isleniyor', 'tamam', 'iptal', 'bos'];
export function kolHali(is, d, iptalIstendi) {
  const o = isOzeti(is), k = d && typeof d === 'object' ? d : {}, n = (v) => (Number.isFinite(v) && v > 0 ? v : 0), uye = n(k.uye);
  if (o && o.acik) {
    if (iptalIstendi) return { hal: 'iptal-ediliyor', yazi: 'iptal ediliyor…', acik: true, yuzde: o.yuzde, uye };
    return { hal: o.onay ? 'onay' : 'aliniyor', yazi: o.durum, acik: true, yuzde: o.yuzde, uye };
  }
  let hal = HALLER.includes(k.hal) ? k.hal : '';
  if (!hal) {                                            // eski servis (0.5.2 ve öncesi): işin durumu ve sayım
    if (is && is.durum === 'iptal') hal = 'iptal';
    else if (is && is.durum === 'hata') hal = 'hata';
    else if (!uye) hal = d || is ? 'bos' : '';           // üyesiz + açık iş yok: "işleniyor" DEĞİL
    else hal = k.bitti === true ? 'tamam' : 'isleniyor';
  }
  const yuzde = hal === 'isleniyor' ? Math.max(0, Math.min(99, Math.round(n(k.yuzde)))) : 100;
  const yazi = { isleniyor: 'içerik işleniyor · %' + yuzde, tamam: is ? 'içe alındı' : '', iptal: 'içe alma iptal edildi' + (uye ? ` · ${uye} dosya kaldı` : ' · koleksiyon boş'), bos: 'koleksiyon boş',
    hata: 'içe alma hatası' + (o && o.hata ? ': ' + o.hata : '') }[hal] || '';
  return { hal, yazi, acik: false, yuzde, uye };
}
// Ölçü satırı (3B model, çizim). olcum: kartın `olcum` alanı (Ortak 0.5.3: STEP / IGES {birim: "mm", en_mm, boy_mm, yukseklik_mm}; DXF {en, boy, birim});
// kutu: {x, y, z, birim: 'm' | ''} sahneden ölçülen sınır kutusu (servis ölçümü yoksa: glTF metredir → mm'ye çevrilir; STL / OBJ birimsizdir).
// Sayı HER ZAMAN birimiyle yazılır; birim bilinmiyorsa "birimsiz" denir (0,0035 × 0,0038 gibi çıplak sayı kalmaz). Ölçü yoksa ''.
export function olcuYazi(olcum, kutu) {
  const o = olcum && typeof olcum === 'object' ? olcum : {}, var_ = (v) => Number.isFinite(v) && v > 0;
  const yaz = (v) => (v >= 100 ? Math.round(v * 10) / 10 : Number(v.toPrecision(3))).toLocaleString('tr-TR', { maximumFractionDigits: 4 });
  const dizi = (l) => l.filter(var_).map(yaz).join(' × ');
  if (var_(o.en_mm) && var_(o.boy_mm)) return dizi([o.en_mm, o.boy_mm, o.yukseklik_mm]) + ' mm';
  if (var_(o.en) && var_(o.boy)) {
    const b = /^[A-Za-zçğıöşüÇĞİÖŞÜ"'µ]{1,10}$/.test(String(o.birim || '')) ? String(o.birim) : '';
    return dizi([o.en, o.boy, b === 'mm' ? o.yukseklik_mm : NaN]) + (b ? ' ' + b : ' (birimsiz)');
  }
  const k = kutu && typeof kutu === 'object' ? kutu : null;
  if (!k || ![k.x, k.y, k.z].some(var_)) return '';
  if (k.birim === 'm') return dizi([k.x * 1000, k.y * 1000, k.z * 1000]) + ' mm';
  return dizi([k.x, k.y, k.z]) + ' (birimsiz)';
}

// ====================================================================================================== sayfa (tarayıcı)
export const SIMGE = { belge: 'M7 3h7l5 5v11a2 2 0 01-2 2H7a2 2 0 01-2-2V5a2 2 0 012-2zM14 3v5h5M9 13h6M9 17h4', tablo: 'M4 5h16v14H4zM4 10h16M4 14.5h16M10 5v14',
  sayfa: 'M4 5h16v14H4zM4 9h16M9.5 13l-2 2 2 2M14.5 13l2 2-2 2', gorsel: 'M4 6a2 2 0 012-2h12a2 2 0 012 2v12a2 2 0 01-2 2H6a2 2 0 01-2-2zM4 16l4.5-4.5 4 4L15 13l5 5',
  raf: 'M4 4v16M4 20h16M8 6v11M12 9v8M16 5l3.5 11.5', geri: 'M15 6l-6 6 6 6', ileri: 'M9 6l6 6-6 6', indir: 'M12 4v11M7 11l5 5 5-5M5 20h14', ara: 'M11 4a7 7 0 105 12l4 4M11 4a7 7 0 017 7',
  video: 'M4 6h12v12H4zM16 10l4-2.5v9L16 14', ses: 'M9 18V6l10-2v12M9 18a2.5 2.5 0 11-5 0 2.5 2.5 0 015 0zM19 16a2.5 2.5 0 11-5 0 2.5 2.5 0 015 0z', kod: 'M8.5 8L4 12l4.5 4M15.5 8l4.5 4-4.5 4M13.5 5l-3 14',
  arsiv: 'M4 5h16v4H4zM5.5 9v10h13V9M10 13h4', kup: 'M12 3l8 4.5v9L12 21l-8-4.5v-9zM4 7.5l8 4.5 8-4.5M12 12v9', zarf: 'M4 6h16v12H4zM4 7l8 6 8-6', harita: 'M9 4L4 6v14l5-2 6 2 5-2V4l-5 2zM9 4v14M15 6v14',
  kitap: 'M5 4h9a4 4 0 014 4v12H9a4 4 0 01-4-4zM5 16a4 4 0 014-4h9', yukle: 'M12 16V5M7 9l5-5 5 5M5 20h14', oynat: 'M8 5v14l11-7z', dur: 'M8 5v14M16 5v14', klasor: 'M3 7a2 2 0 012-2h4l2 2h8a2 2 0 012 2v8a2 2 0 01-2 2H5a2 2 0 01-2-2z',
  ok: 'M9 6l6 6-6 6', tam: 'M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5', yenile: 'M20 11a8 8 0 10-2.3 5.7M20 4v7h-7', kapat: 'M6 6l12 12M18 6L6 18' };

function kur() {
  const NS = 'http://www.w3.org/2000/svg', YAZ = { 'Content-Type': 'application/json', 'X-Maestro-Posta': '1' };
  const MASA = document.documentElement.dataset.masa === '1';
  const dar = () => matchMedia('(max-width:820px)').matches;
  const pdfVar = () => navigator.pdfViewerEnabled !== false;
  function h(etiket, oz, ...cocuk) {
    const e = document.createElement(etiket);
    for (const [a, d] of Object.entries(oz || {})) {
      if (d == null || d === false) continue;
      if (a === 'class') e.className = d; else if (a === 'on') for (const [o, f] of Object.entries(d)) e.addEventListener(o, f);
      else e.setAttribute(a, d === true ? '' : d);
    }
    for (const c of cocuk.flat()) if (c != null && c !== false) e.append(c.nodeType ? c : document.createTextNode(String(c)));
    return e;
  }
  function simge(ad, sinif) {
    const s = document.createElementNS(NS, 'svg'), p = document.createElementNS(NS, 'path');
    for (const [a, d] of Object.entries({ viewBox: '0 0 24 24', fill: 'none', stroke: 'currentColor', 'stroke-width': '1.8', 'stroke-linecap': 'round', 'stroke-linejoin': 'round', 'aria-hidden': 'true' })) s.setAttribute(a, d);
    if (sinif) s.setAttribute('class', sinif);
    p.setAttribute('d', SIMGE[ad] || SIMGE.belge); s.append(p); return s;
  }
  async function istek(yol, govde) {
    let r = null, j = {};
    try {
      r = await fetch(yol, { method: govde ? 'POST' : 'GET', credentials: 'same-origin', cache: 'no-store', headers: govde ? YAZ : {}, body: govde ? JSON.stringify(govde) : undefined });
      j = await r.json().catch(() => ({}));
    } catch { return { tamam: false, erisim: false, http: 0, neden: 'Panele ulaşılamadı; bağlantıyı denetle.' }; }
    return r.ok && j.tamam !== false ? { ...j, tamam: true, http: r.status } : { ...j, tamam: false, http: r.status, neden: j.neden || ('HTTP ' + r.status) };
  }
  function avatar(a, sinif) {
    const k = h('span', { class: sinif + ' kt-avatar', 'aria-hidden': 'true' }, a.basHarf);
    if (a.avatar) { const g = document.createElement('img'); g.alt = ''; g.decoding = 'async'; g.loading = 'lazy'; g.referrerPolicy = 'no-referrer'; g.addEventListener('error', () => g.remove()); g.src = a.avatar; k.append(g); }
    return k;
  }
  let stilSozu = null;
  function gorStili() {                                   // görüntüleyici stilleri: ilk görüntüleyici / yükleme penceresi açılırken (bir kez)
    if (!stilSozu) stilSozu = new Promise((tamam) => { const l = h('link', { rel: 'stylesheet', href: '/kt/gor.css' }); l.addEventListener('load', tamam); l.addEventListener('error', tamam); document.head.append(l); });
    return stilSozu;
  }
  const modul = (ad) => /^[a-z0-9-]{3,24}$/.test(ad || '') ? Promise.all([import('./kt/' + ad + '.js'), gorStili()]).then((x) => x[0]) : Promise.reject(new Error('modül adı'));
  async function biletAl(id, govde) {                     // {tamam, url, …}; url yalnız bu artefaktın vekil yolunda olabilir
    const j = await istek(`/api/ortak/kutuphane/${id}/bilet`, govde);
    return j.tamam && typeof j.url === 'string' && j.url.startsWith(`/api/ortak/kutuphane/${id}/`) ? j : { ...j, tamam: false };
  }
  const kapiNotu = (j, ne) => (j.http === 403 ? ne + ' yalnız sahibinin doğrulanmış oturumunda: ' + (j.neden || '') + ' · Konsolu maestro adresinden, kendi hesabınızla açın.' : (j.neden || 'yapılamadı'));

  // ---------- durum ----------
  const S = { suzgec: { tur: '', gorunum: '', sirket: '', ajan: '', q: '', arsiv: false }, kartlar: [], sayfa: 0, sayfaSayisi: 0, toplam: 0, turler: {}, gorunumSayi: null, sunucuGorunum: false, secenek: null,
    yukleniyor: false, hata: '', no: 0, okundu: false, isler: [], isZ: 0, isNo: 0, iptal: new Set() };
  const V = { id: '', ayrinti: null, surum: 0, gorunum: '', no: 0, tabloSayfa: 0, zamanlayici: 0, enSon: 0, notGidiyor: false, onay: '', kapat: null, ust: [], kol: null, donKapat: null, ocrGidiyor: false };
  const gorunenKartlar = () => (S.suzgec.gorunum && !S.sunucuGorunum ? S.kartlar.filter((k) => gorunumBul(k) === S.suzgec.gorunum) : S.kartlar);

  // ---------- başlık düğmesi ----------
  // Modül tembel yüklenir (tembel.js, v5): başlıkta yer tutucu düğme zaten vardır, o devralınır; yoksa (doğrudan yüklenmişse) burada çizilir.
  const dugme = document.getElementById('kutuphaneAc') || h('button', { class: 'kisayol ag-dugme kt-dugme', type: 'button', id: 'kutuphaneAc', title: 'Kütüphane: üretilen belgeler ve dosyalar', 'aria-label': 'Kütüphane' }, simge('raf'), h('span', { class: 'ag-yazi' }, 'Kütüphane'));
  dugme.title = 'Kütüphane: üretilen belgeler ve dosyalar';

  // ---------- pencere iskeleti ----------
  const pencere = h('dialog', { class: 'kt-pencere', 'aria-labelledby': 'ktBaslik' });
  const E = {};
  E.baslik = h('h2', { id: 'ktBaslik', tabindex: '-1' }, 'Kütüphane');
  E.sayac = h('span', { class: 'kt-sayac' }, '');
  E.ara = h('input', { type: 'search', class: 'kt-ara', placeholder: 'Belgelerde ara', 'aria-label': 'Belgelerde ara', autocomplete: 'off', enterkeyhint: 'search', maxlength: '120' });
  E.sirket = h('select', { class: 'kt-secim', 'aria-label': 'Şirket' });
  E.ajan = h('select', { class: 'kt-secim', 'aria-label': 'Hazırlayan' });
  E.arsiv = h('button', { type: 'button', class: 'kt-hap', 'aria-pressed': 'false', title: 'Arşive alınmış belgeleri göster' }, 'Arşiv');
  E.temizle = h('button', { type: 'button', class: 'kt-hap kt-temizle', hidden: true }, 'Süzgeçleri temizle');
  E.yukle = h('button', { type: 'button', class: 'kt-btn kt-yukle-dugme', title: 'Dosya yükle (sürükleyip bırakabilirsiniz)', on: { click: () => yukleAc() } }, simge('yukle'), h('span', null, 'Yükle'));
  E.kapat = h('button', { class: 'kt-kapat', type: 'button', 'aria-label': 'Kütüphane penceresini kapat', title: 'Kapat', on: { click: () => pencere.close() } }, '×');
  E.bantYazi = h('span');
  E.bant = h('div', { class: 'kt-bant', role: 'status', hidden: true }, E.bantYazi, h('button', { type: 'button', on: { click: () => listeOku(true) } }, 'Yeniden dene'));
  E.isSerit = h('div', { class: 'kt-is-serit', role: 'status', 'aria-label': 'Süren içe almalar', hidden: true });
  E.cipler = h('div', { class: 'kt-cipler', role: 'toolbar', 'aria-label': 'Türe göre süz', hidden: true });
  E.izgara = h('div', { class: 'kt-izgara', role: 'list' });
  E.bos = h('div', { class: 'kt-bos', hidden: true });
  E.daha = h('div', { class: 'kt-daha' });
  E.birak = h('div', { class: 'kt-birak', hidden: true }, simge('yukle'), h('b', null, 'Yüklemek için bırakın'), h('span', null, 'Dosyanın türü içeriğinden tanınır.'));
  E.liste = h('div', { class: 'kt-liste' }, E.cipler, E.izgara, E.bos, E.daha, E.birak);
  E.gor = h('div', { class: 'kt-gor', hidden: true });
  E.duyuru = h('div', { class: 'kt-gizli', role: 'status', 'aria-live': 'polite' });
  E.suzgec = h('div', { class: 'kt-suzgec', role: 'search' }, h('label', { class: 'kt-ara-kutu' }, simge('ara'), E.ara), E.sirket, E.ajan, E.arsiv, E.temizle);
  E.ust = h('div', { class: 'kt-ust' }, E.baslik, E.sayac, E.suzgec, E.yukle, E.kapat);
  E.sayfa = h('div', { class: 'kt-sayfa' }, E.ust, E.bant, E.isSerit, E.liste, E.gor);
  pencere.append(E.sayfa, E.duyuru);
  const acik = () => pencere.open;

  // ---------- liste ----------
  function secimDoldur(sel, ilk, l, secili) {
    sel.replaceChildren(h('option', { value: '' }, ilk), ...l.map((o) => h('option', { value: o.deger, selected: o.deger === secili }, o.ad)));
    sel.value = l.some((o) => o.deger === secili) ? secili : '';
    sel.hidden = l.length === 0 && !secili;
  }
  function suzgecCiz() {
    const s = S.secenek || { turler: [], sirketler: [], ajanlar: [] }, f = S.suzgec;
    secimDoldur(E.sirket, 'Tüm şirketler', s.sirketler.map((x) => ({ deger: x, ad: x })), f.sirket);
    secimDoldur(E.ajan, 'Tüm hazırlayanlar', s.ajanlar.map((a) => ({ deger: a.key, ad: a.ad })), f.ajan);
    E.arsiv.setAttribute('aria-pressed', String(f.arsiv));
    E.temizle.hidden = !suzgecDolu(f);
    const l = cipler(S.gorunumSayi, S.kartlar);
    if (f.gorunum && !l.some((c) => c.deger === f.gorunum)) l.push({ deger: f.gorunum, ad: GORUNUM[f.gorunum].ad, sayi: null });
    E.cipler.hidden = l.length < 2 && !f.gorunum;
    const cip = (deger, ad, sayi, sim) => h('button', { type: 'button', class: 'kt-cip', 'aria-pressed': String(f.gorunum === deger), 'data-tur': deger ? GORUNUM[deger].renk : null,
      on: { click: () => { S.suzgec.gorunum = f.gorunum === deger ? '' : deger; listeOku(true); } } }, sim ? simge(sim) : null, ad, sayi != null ? h('small', null, String(sayi)) : null);
    E.cipler.replaceChildren(cip('', 'Tümü', null, ''), ...l.map((c) => cip(c.deger, c.ad, c.sayi, GORUNUM[c.deger].simge)));
  }
  const HOVER = typeof matchMedia === 'function' && matchMedia('(hover:hover) and (pointer:fine)').matches;
  function kisaOnizleme(dugum, oniz, k) {                 // kart üstünde kısa, sessiz video önizlemesi (fareyle üzerine gelince; biletle)
    let z = 0, v = null, no = 0;
    const birak = () => { clearTimeout(z); no++; if (v) { v.pause(); v.removeAttribute('src'); v.load(); v.remove(); v = null; } };
    dugum.addEventListener('pointerenter', () => { clearTimeout(z); const n = ++no; z = setTimeout(async () => {
      const b = await biletAl(k.id, { amac: 'icerik', surum: k.surum, bicim: 'kisa' });
      if (n !== no || !b.tamam || !dugum.isConnected) return;
      v = h('video', { class: 'kt-kisa', muted: true, loop: true, playsinline: true, preload: 'auto', 'aria-hidden': 'true', tabindex: '-1', disablepictureinpicture: true });
      v.muted = true; v.addEventListener('error', birak); v.src = b.url; oniz.append(v); v.play().catch(() => {});
    }, 380); });
    dugum.addEventListener('pointerleave', birak); dugum.addEventListener('click', birak);
  }
  // Koleksiyon kartı (0.5.0): üye sayısı, tür dağılımı; içe alma sürerken ilerleme çubuğu + sayım + iptal / onay.
  // İptal: düğmeye basılınca iş "iptal ediliyor" durumuna geçer (ilerleme çubuğu belirsiz, düğme kapalı) ve servis işi kapatana dek öyle kalır;
  // iş kapanınca liste yeniden okunur (iptal edilen ÜYESİZ koleksiyonu servis arşive alır: kart listeden kalkar, zip yeniden tek başına arşiv kartı olur).
  async function isIslem(no, ne, dugme) {
    if (dugme) dugme.disabled = true;
    if (ne === 'iptal') { S.iptal.add(no); isSeritCiz(); if (E.gor.hidden) listeCiz(); E.duyuru.textContent = 'İçe alma iptal ediliyor…'; }
    const j = await istek(`/api/ortak/kutuphane/ice-alma/${no}/${ne}`, {});
    if (!j.tamam) { S.iptal.delete(no); S.hata = kapiNotu(j, ne === 'onayla' ? 'Onay' : 'İptal'); listeCiz(); }
    await isleriOku(); if (j.tamam && ne === 'iptal') { E.duyuru.textContent = 'İçe alma iptal edildi.'; listeOku(true); }
  }
  async function isleriOku() {
    clearTimeout(S.isZ); const no = ++S.isNo;
    const j = await istek('/api/ortak/kutuphane/ice-alma');
    if (no !== S.isNo) return;
    const once = S.isler.filter((i) => isOzeti(i).acik).map((i) => i.is).join(',');
    if (j.tamam && Array.isArray(j.isler)) S.isler = j.isler.filter((i) => i && Number.isInteger(i.is));
    const acik_ = S.isler.filter((i) => isOzeti(i).acik), simdi = acik_.map((i) => i.is).join(',');
    for (const n of [...S.iptal]) if (!acik_.some((i) => i.is === n)) S.iptal.delete(n);      // iş kapandı: "iptal ediliyor" biter
    isSeritCiz();
    if (acik() && E.gor.hidden) { if (once && once !== simdi) listeOku(true); else if (S.kartlar.some((k) => k.tur === 'koleksiyon')) listeCiz(); }
    if (acik_.length && acik()) S.isZ = setTimeout(isleriOku, S.iptal.size ? 1500 : 4000);
  }
  const isDugme = (is, ad, ne, sinif, kapali) => h('button', { type: 'button', class: 'kt-hap' + (sinif || ''), disabled: kapali || null, on: { click: (e) => { e.stopPropagation(); isIslem(is.is, ne, e.currentTarget); } } }, ad);
  function isIlerleme(is, hl, sinif) {                     // açık içe almanın ilerlemesi: çubuk + sayım + (onay) + iptal; iptal istenince belirsiz çubuk ve "iptal ediliyor…"
    const o = isOzeti(is), ediliyor = hl.hal === 'iptal-ediliyor', s = is.sayim || {}, n = (v) => (Number.isFinite(v) && v > 0 ? v : 0);
    const sayim = sinif === 'kt-kol-ilerleme' ? `${n(s.islenen) + n(s.yinelenen) + n(s.atlanan) + n(s.hatali)} / ${n(s.toplam)} dosya` + (n(s.hatali) ? ` · hatalı ${n(s.hatali)}` : '') : o.sayim;   // kartta kısa sayım, şeritte tamamı
    return h('span', { class: sinif, role: 'status', 'data-hal': hl.hal, title: o.sayim }, h('progress', { max: '100', value: ediliyor ? null : String(hl.yuzde), 'aria-label': ediliyor ? 'İçe alma iptal ediliyor' : 'İçe alma ilerlemesi' }),
      h('small', null, (ediliyor ? 'iptal ediliyor…' : hl.yazi) + ' · ' + sayim), !ediliyor && o.onay && tahminYazi(is.tahmin) ? h('small', null, tahminYazi(is.tahmin)) : null,
      h('span', { class: 'kt-dugmeler' }, !ediliyor && o.onay ? isDugme(is, 'Onayla', 'onayla', ' kt-hap-birincil') : null, isDugme(is, ediliyor ? 'İptal ediliyor…' : 'İçe almayı iptal et', 'iptal', ' kt-hap-iptal', ediliyor)));
  }
  function isSeritCiz() {                                  // araç çubuğunun altında: süren içe almalar (koleksiyon kartı sayfada / süzgeçte olmasa da iptal edilebilir)
    const acik_ = S.isler.filter((i) => isOzeti(i).acik).slice(0, 3);
    E.isSerit.hidden = !acik_.length || !E.gor.hidden;
    E.isSerit.replaceChildren(...acik_.map((is) => {
      const k = S.kartlar.find((x) => x.id === is.koleksiyon) || null, hl = kolHali(is, is.icerik, S.iptal.has(is.is)), ka = k ? kaynakArsiv(k) : null;
      const ad = h(k ? 'button' : 'span', k ? { type: 'button', class: 'kt-bag kt-is-ad', title: 'Koleksiyonu aç', on: { click: () => gorAc(k.id) } } : { class: 'kt-is-ad' }, k ? String(k.baslik || 'Koleksiyon').slice(0, 80) : 'İçe alma #' + is.is);
      return h('div', { class: 'kt-is', 'data-is': String(is.is) }, simge('klasor'), ad, ka ? h('small', { class: 'kt-is-kaynak' }, ka.ad) : null, isIlerleme(is, hl, 'kt-is-ilerleme'));
    }));
  }
  async function kaynakIndir(ka, dugme) {                  // özgün arşivi indir (biletle; arşiv kartı listede olmasa da)
    if (dugme) dugme.disabled = true;
    const b = await biletAl(ka.id, { amac: 'indir' });
    if (dugme) dugme.disabled = false;
    if (!b.tamam) { const n = kapiNotu(b, 'İndirme'); if (E.gor.hidden) { S.hata = n; listeCiz(); } else bilgiNotu(n, true); return false; }
    const a = h('a', { href: b.url, download: '', rel: 'noopener', hidden: true });
    document.body.append(a); a.click(); a.remove();
    E.duyuru.textContent = 'İndiriliyor: ' + ka.ad;
    return true;
  }
  function kaynakSatiri(ka) {                              // koleksiyon kartında: "kaynak: <ad>.zip" + özgün arşivi indir
    return h('span', { class: 'kt-kart-kaynak', title: 'Bu koleksiyon ' + ka.ad + ' arşivinin içe alınmasıyla oluştu' + (ka.arsivde ? ' (arşiv dosyası arşivde)' : '') }, simge('arsiv'),
      h('span', { class: 'kt-kaynak-ad' }, 'kaynak: ' + ka.ad),
      h('button', { type: 'button', class: 'kt-kaynak-indir', title: 'Özgün arşivi indir' + (ka.boyut ? ' (' + ka.boyut + ')' : ''), 'aria-label': 'Özgün arşivi indir: ' + ka.ad,
        on: { click: (e) => { e.stopPropagation(); kaynakIndir(ka, e.currentTarget); }, keydown: (e) => e.stopPropagation() } }, simge('indir')));
  }
  function kolKartDugum(k, m) {
    const is = S.isler.find((i) => i.koleksiyon === k.id) || null, oz = kolOzet(k), hl = kolHali(is, is && is.icerik, !!is && S.iptal.has(is.is)), ka = kaynakArsiv(k);
    const turler = is && is.tahmin && is.tahmin.tur && Object.keys(is.tahmin.tur).length ? Object.entries(is.tahmin.tur).sort((a, b) => b[1] - a[1]).slice(0, 5) : (oz ? oz.turler : []);
    const uye = is && is.icerik && Number.isFinite(is.icerik.uye) ? is.icerik.uye : (oz ? oz.uye : null);
    const oniz = h('span', { class: 'kt-oniz kt-kol-oniz', 'data-gor': 'agac' }, simge('klasor', 'kt-oniz-simge'), h('span', { class: 'kt-tur' }, simge('klasor'), 'Koleksiyon'),
      uye != null ? h('span', { class: 'kt-surum' }, uye + ' dosya') : null, turler.length ? h('span', { class: 'kt-kol-turler' }, turler.map(([u, a]) => h('span', null, `${u.toUpperCase()} ${a}`))) : null);
    if (m.arsiv) oniz.append(h('span', { class: 'kt-arsiv-rozet' }, 'arşiv'));
    const ilerleme = hl.acik ? isIlerleme(is, hl, 'kt-kol-ilerleme') : null;
    const d = h('div', { class: 'kt-kart kt-kol-kart', role: 'listitem', tabindex: '0', 'data-tur': 'arsiv', 'data-id': m.id, 'data-hal': hl.hal || null, title: m.baslik, on: { click: () => gorAc(m.id),
      keydown: (e) => { if (e.target === d && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); gorAc(m.id); } } } }, oniz,
      h('span', { class: 'kt-kart-govde' }, h('span', { class: 'kt-kart-baslik' }, m.baslik),
        h('span', { class: 'kt-kart-ajan' }, avatar(m.ajan, 'kt-kucuk'), h('span', { class: 'kt-ajan-ad' }, m.ajan.ad || '—'), m.sirket ? h('span', { class: 'kt-sirket' }, m.sirket) : null),
        h('span', { class: 'kt-kart-alt', title: tarihSaat(m.zamanTam) }, [!hl.acik ? hl.yazi : '', m.zaman].filter(Boolean).join(' · ')), ka ? kaynakSatiri(ka) : null, ilerleme));
    return d;
  }
  function eslesmeSatiri(k) {                               // Ortak 0.5.8: aramada içerikte eşleşen pasajdan kısa alıntı (metin olarak; belge verisidir)
    const es = k && k.eslesme;
    if (!es || typeof es.metin !== 'string' || !es.metin.trim()) return null;
    return h('span', { class: 'kt-kart-eslesme', title: 'İçerikte eşleşti' + (es.konum ? ' (' + es.konum + ')' : '') }, es.konum ? h('b', null, es.konum + ': ') : null, es.metin);
  }
  function kartDugum(k) {
    const m = artefaktKartModeli(k, Date.now()); if (!m) return null;
    if (k.tur === 'koleksiyon') return kolKartDugum(k, m);
    const e = kartEtiketi(k), r = renderDurumu(k), sure = k.sure > 0 ? sureYazi(k.sure) : '';
    const oniz = h('span', { class: 'kt-oniz', 'data-gor': e.gorunum }, simge(e.simge, 'kt-oniz-simge'));
    if (m.onizleme) { const g = document.createElement('img'); g.alt = ''; g.loading = 'lazy'; g.decoding = 'async'; g.addEventListener('error', () => g.remove()); g.src = m.onizleme; oniz.append(g); }
    oniz.append(h('span', { class: 'kt-tur' }, simge(e.simge), e.ad), h('span', { class: 'kt-surum', title: m.surum + '. sürüm' }, k.surum === 0 ? 'yeni' : m.surumYazi));
    if (m.arsiv) oniz.append(h('span', { class: 'kt-arsiv-rozet' }, 'arşiv'));
    else if (ICE_ALMA_ROZET[k.ice_alma]) oniz.append(h('span', { class: 'kt-arsiv-rozet kt-ice-rozet', 'data-durum': k.ice_alma, title: 'Arşivin içe alma durumu (Ortak 0.5.8: yüklenen arşiv kendiliğinden içe alınır)' }, ICE_ALMA_ROZET[k.ice_alma]));
    else if (KIMLIK.test(k.koleksiyon || '')) oniz.append(h('span', { class: 'kt-arsiv-rozet kt-uye-rozet', title: 'Bir koleksiyonun üyesi' + (k.koleksiyon_yol ? ': ' + String(k.koleksiyon_yol).slice(0, 200) : '') }, 'koleksiyonda'));
    else if (r.yazi) oniz.append(h('span', { class: 'kt-arsiv-rozet kt-render-rozet', 'data-durum': r.durum }, r.yazi));
    if (sure && (e.gorunum === 'video' || e.gorunum === 'ses')) oniz.append(h('span', { class: 'kt-sure' }, e.gorunum === 'video' ? simge('oynat') : null, sure));
    const d = h('button', { class: 'kt-kart', type: 'button', role: 'listitem', 'data-tur': e.renk, 'data-id': m.id, title: m.baslik, on: { click: () => gorAc(m.id) } }, oniz,
      h('span', { class: 'kt-kart-govde' }, h('span', { class: 'kt-kart-baslik' }, m.baslik),
        h('span', { class: 'kt-kart-ajan' }, avatar(m.ajan, 'kt-kucuk'), h('span', { class: 'kt-ajan-ad' }, m.ajan.ad || '—'), m.sirket ? h('span', { class: 'kt-sirket' }, m.sirket) : null),
        h('span', { class: 'kt-kart-alt', title: tarihSaat(m.zamanTam) }, [m.zaman, m.boyut].filter(Boolean).join(' · '), m.sayfa ? h('span', { class: 'kt-genis' }, ' · ' + m.sayfa) : null),
        KIMLIK.test(k.koleksiyon_id || '') ? h('span', { class: 'kt-kart-kaynak', title: 'Bu arşiv içe alındı; koleksiyonu ' + (k.koleksiyon_durum === 'arsiv' ? 'arşivde' : 'yayında') }, simge('klasor'),
          h('span', { class: 'kt-kaynak-ad' }, 'içe alındı: ' + String(k.koleksiyon_baslik || 'koleksiyon').slice(0, 80) + (k.koleksiyon_durum === 'arsiv' ? ' (arşivde)' : ''))) : null,
        eslesmeSatiri(k)));
    if (HOVER && k.kisa === true && e.gorunum === 'video') kisaOnizleme(d, oniz, k);
    return d;
  }
  function listeCiz() {
    const kartlar = gorunenKartlar(), yerelSuzgec = S.suzgec.gorunum && !S.sunucuGorunum;
    E.sayac.textContent = S.okundu ? (yerelSuzgec ? kartlar.length + ' / ' + sayacYazi(S.toplam, false) : sayacYazi(S.toplam, suzgecDolu(S.suzgec))) : '';
    E.bant.hidden = !S.hata || !E.gor.hidden; E.bantYazi.textContent = S.hata;
    E.izgara.replaceChildren(...kartlar.map(kartDugum).filter(Boolean));
    const kaldi = S.sayfa < S.sayfaSayisi, bos = S.okundu && !S.hata && kartlar.length === 0 && !(yerelSuzgec && kaldi);
    E.bos.hidden = !bos;
    if (bos) {
      const suz = suzgecDolu(S.suzgec);
      E.bos.replaceChildren(simge('raf', 'kt-bos-simge'), h('p', { class: 'kt-bos-baslik' }, suz ? 'Bu süzgeçlere uyan belge yok' : 'Henüz belge yok'),
        h('p', null, suz ? 'Aramayı ya da süzgeçleri değiştirin.' : 'Ajanlar ve Maestro bir dosya (belge, tablo, video, ses, görsel…) ürettiğinde ya da siz yüklediğinizde burada görünür.'),
        suz ? h('button', { type: 'button', class: 'kt-btn', on: { click: temizle } }, 'Süzgeçleri temizle') : null);
    }
    E.daha.replaceChildren(...(S.yukleniyor ? [h('span', { class: 'kt-yukleniyor' }, 'yükleniyor…')] : kaldi ? [h('button', { type: 'button', class: 'kt-btn', on: { click: () => listeOku(false) } }, 'Daha fazla göster')] : []));
    suzgecCiz();
    if (yerelSuzgec && kaldi && kartlar.length < 12 && !S.yukleniyor) listeOku(false);      // eski servis: süzgeç yüklenen kartlara uygulanır; az kaldıysa sonraki sayfa da okunur
  }
  async function listeOku(bastan) {
    if (!bastan && (S.yukleniyor || S.sayfa >= S.sayfaSayisi)) return;
    const no = ++S.no, sayfa = bastan ? 1 : S.sayfa + 1;
    S.yukleniyor = true; if (bastan && !S.okundu) E.daha.replaceChildren(h('span', { class: 'kt-yukleniyor' }, 'yükleniyor…'));
    const j = await istek('/api/ortak/kutuphane' + sorguKur({ ...S.suzgec, gorunum: S.sunucuGorunum ? S.suzgec.gorunum : '', sayfa }));
    if (no !== S.no) return;
    S.yukleniyor = false;
    if (!j.tamam) { S.hata = j.neden || 'Liste alınamadı.'; if (bastan) { S.okundu = true; } listeCiz(); return; }
    S.hata = ''; S.okundu = true;
    S.kartlar = kartlariBirlestir(bastan ? [] : S.kartlar, Array.isArray(j.kartlar) ? j.kartlar : []);
    S.sayfa = j.sayfa || sayfa; S.sayfaSayisi = j.sayfa_sayisi || 0; S.toplam = j.toplam || 0; S.turler = j.turler || {};
    S.sunucuGorunum = !!(j.gorunumler && typeof j.gorunumler === 'object'); S.gorunumSayi = S.sunucuGorunum ? j.gorunumler : null;
    S.secenek = secenekler(S.secenek, S.kartlar, S.turler);
    listeCiz();
    if (bastan) { E.liste.scrollTop = 0; isleriOku(); }
  }
  function temizle() { S.suzgec = { tur: '', gorunum: '', sirket: '', ajan: '', q: '', arsiv: false }; E.ara.value = ''; listeOku(true); }
  let araZ = 0;
  E.ara.addEventListener('input', () => { clearTimeout(araZ); araZ = setTimeout(() => { S.suzgec.q = E.ara.value; listeOku(true); }, 300); });
  for (const [sel, alan] of [[E.sirket, 'sirket'], [E.ajan, 'ajan']]) sel.addEventListener('change', () => { S.suzgec[alan] = sel.value; listeOku(true); });
  E.arsiv.addEventListener('click', () => { S.suzgec.arsiv = !S.suzgec.arsiv; listeOku(true); });
  E.temizle.addEventListener('click', temizle);
  if (typeof IntersectionObserver === 'function') new IntersectionObserver((k) => { if (k.some((x) => x.isIntersecting) && acik() && E.gor.hidden) listeOku(false); }, { root: E.liste, rootMargin: '400px' }).observe(E.daha);

  // ---------- yükleme (kt/yukle.js; tembel) ----------
  async function yukleAc(dosyalar, koleksiyon) {         // koleksiyon: {id, baslik} → dosyalar var olan koleksiyona EKLENİR
    try {
      const m = await modul('yukle');
      m.ac({ h, simge, istek, boyutYazi, parcalar, pencere, GORUNUM, dosyalar: dosyalar ? [...dosyalar] : [], YAZ, koleksiyon: koleksiyon || null,
        bitti: (j) => { artefaktBellekSil(j.id); if (!j.toplu) listeOku(true); E.duyuru.textContent = 'Yüklendi: ' + (j.baslik || 'dosya'); }, yenile: () => listeOku(true), ac: (id) => gorAc(id) });
    } catch { S.hata = 'Yükleme penceresi açılamadı.'; listeCiz(); }
  }
  let surukle = 0;
  const dosyaMi = (e) => !!(e.dataTransfer && [...(e.dataTransfer.types || [])].includes('Files'));
  pencere.addEventListener('dragenter', (e) => { if (!dosyaMi(e) || !E.gor.hidden) return; e.preventDefault(); surukle++; E.birak.hidden = false; });
  pencere.addEventListener('dragover', (e) => { if (dosyaMi(e) && E.gor.hidden) { e.preventDefault(); e.dataTransfer.dropEffect = 'copy'; } });
  pencere.addEventListener('dragleave', () => { surukle = Math.max(0, surukle - 1); if (!surukle) E.birak.hidden = true; });
  pencere.addEventListener('drop', (e) => { surukle = 0; E.birak.hidden = true; if (!dosyaMi(e) || !E.gor.hidden) return; e.preventDefault(); if (e.dataTransfer.files.length) yukleAc(e.dataTransfer.files); });

  // ---------- görüntüleyici ----------
  const G = {};
  G.geriYazi = h('span', null, 'Kütüphane');
  G.geri = h('button', { type: 'button', class: 'kt-geri', on: { click: () => geriGit() } }, simge('geri'), G.geriYazi);
  G.baslik = h('h3', { class: 'kt-gor-baslik', tabindex: '-1' });
  G.tur = h('span', { class: 'kt-tur' });
  G.sekmeler = h('div', { class: 'kt-sekmeler', role: 'tablist', 'aria-label': 'Görünüm' });
  G.onceki = h('button', { type: 'button', class: 'kt-gez', title: 'Önceki (←)', 'aria-label': 'Önceki belge', on: { click: () => gez(-1) } }, simge('geri'));
  G.sonraki = h('button', { type: 'button', class: 'kt-gez', title: 'Sonraki (→)', 'aria-label': 'Sonraki belge', on: { click: () => gez(1) } }, simge('ileri'));
  G.sahne = h('div', { class: 'kt-sahne' });
  G.bilgi = h('aside', { class: 'kt-bilgi', 'aria-label': 'Belge bilgisi' });
  G.kapat = h('button', { class: 'kt-kapat', type: 'button', 'aria-label': 'Kütüphane penceresini kapat', title: 'Kapat', on: { click: () => pencere.close() } }, '×');
  E.gor.append(h('div', { class: 'kt-gor-ust' }, G.geri, G.tur, G.baslik, G.sekmeler, h('span', { class: 'kt-gezgin' }, G.onceki, G.sonraki), G.kapat), h('div', { class: 'kt-gor-govde' }, G.sahne, G.bilgi));
  const gorGoster = (ac_) => { E.gor.hidden = !ac_; E.liste.hidden = ac_; E.ust.hidden = ac_; if (ac_) E.bant.hidden = true; else E.bant.hidden = !S.hata; isSeritCiz(); };
  const SURUMSUZ = { surum: 0, dosyalar: [], ikizler: [], onizleme_url: null };
  const secilenSurum = () => (V.ayrinti ? V.ayrinti.surumler.find((s) => s.surum === V.surum) || V.ayrinti.surumler[0] || SURUMSUZ : null);
  function gorBirak() { const k = V.kapat; V.kapat = null; if (typeof k === 'function') { try { k(); } catch { /* görüntüleyici kapanırken hata: sahne zaten değişiyor */ } } }
  function gezCiz() { const l = gorunenKartlar(); G.onceki.disabled = !komsu(l, V.id, -1); G.sonraki.disabled = !komsu(l, V.id, 1); }
  function gez(yon) { const id = komsu(gorunenKartlar(), V.id, yon); if (id) gorAc(id); }
  function iletiKoy(kok, baslik, metin, onizleme) {
    const k = h('div', { class: 'kt-ileti' });
    if (onizleme) { const g = document.createElement('img'); g.alt = 'Belgenin ilk sayfası'; g.className = 'kt-ileti-oniz'; g.src = onizleme; g.addEventListener('error', () => g.remove()); k.append(g); }
    k.append(h('p', { class: 'kt-ileti-baslik' }, baslik), metin ? h('p', null, metin) : null);
    kok.replaceChildren(k);
  }
  const sahneIleti = (baslik, metin, onizleme) => iletiKoy(G.sahne, baslik, metin, onizleme);
  const EK_MODUL = { koleksiyon: 'gor-koleksiyon', onizleme: 'gor-kart' };       // 13 görünümün dışındaki sahneler (koleksiyon sayfası, "önizleme" durumu)
  const biletIcin = (id, surum) => (amac, bicim, ek) => biletAl(id, { amac, ...(surum ? { surum } : {}), ...(bicim ? { bicim } : {}), ...(ek || {}) });
  const bilet = (amac, bicim, ek) => biletIcin(V.id, V.surum)(amac, bicim, ek);
  // Tarayıcının kendi PDF görüntüleyicisi (çerçeve). o: {url: async () => adres, baslik, imza?: baytlar "%PDF" ile başlıyorsa blob ile aç (PDF uyumlu .ai;
  // içerik türü pdf olmayan giriş), indir?}. Dönüş: kapatma işlevi | null; `false` = PDF değil (çağıran başka duruma düşer).
  async function pdfAc(kok, o, gecerli) {
    let url = '';
    try { url = await o.url(); } catch (e) { if (gecerli()) iletiKoy(kok, 'Belge açılamadı', String((e && e.message) || e).slice(0, 300)); return null; }
    if (!gecerli()) return null;
    const cerceve = (adres) => { const c = document.createElement('iframe'); c.className = 'kt-cerceve'; c.title = (o.baslik || 'Belge') + ' · PDF'; c.referrerPolicy = 'no-referrer'; c.src = adres + '#view=FitH'; kok.replaceChildren(c); };
    if (!o.imza) { cerceve(url); return null; }
    let bayt = null;
    try { const r = await fetch(url, { credentials: 'same-origin', cache: 'no-store' }); if (r.ok && Number(r.headers.get('Content-Length') || 0) <= 64 * 1024 * 1024) bayt = new Uint8Array(await r.arrayBuffer()); } catch { bayt = null; }
    if (!gecerli()) return null;
    if (!bayt || !pdfImzali(bayt)) return false;
    const adres = URL.createObjectURL(new Blob([bayt], { type: 'application/pdf' }));
    cerceve(adres);
    return () => URL.revokeObjectURL(adres);
  }
  function kucukResimBos(url) {                            // servisin ilk sayfa küçük resmi tek renk mi (yüklenemezse: bilinmiyor → false)
    return new Promise((tamam) => {
      const im = new Image(); let bitti = false; const son = (v) => { if (!bitti) { bitti = true; tamam(v); } };
      im.onload = () => { try { const t = document.createElement('canvas'); t.width = 48; t.height = 48; const x = t.getContext('2d', { willReadFrequently: true }); x.fillStyle = '#fff'; x.fillRect(0, 0, 48, 48); x.drawImage(im, 0, 0, 48, 48); son(tekRenkMi(x.getImageData(0, 0, 48, 48).data)); } catch { son(false); } };
      im.onerror = () => son(false); setTimeout(() => son(false), 6000); im.src = url;
    });
  }
  function baglam(kok, gor, gecerli, s, a, id) {           // görüntüleyici modülüne verilen bağlam (modüller birbirini ve çekirdeği içe almaz)
    const asil = s.dosyalar.find((d) => d.bicim === gor.bicim) || s.dosyalar[0] || {}, bilet_ = biletIcin(id, s.surum), gecer = () => gecerli() && kok.isConnected;
    return { kok, h, simge, boyutYazi, sureYazi, tarihSaat, mdCiz, GORUNUM, uzantiGorunum, dilBul, sandboxSec, agacKur, yolGecerli, gorunumBul, kartEtiketi,
      girisPlani, girisSimgesi, hazirlaDurumu, isOzeti, tahminYazi, icerikDurumu, uzanti, SUNUCU_NEDEN, BICIM_ADI, kolHali, kaynakArsiv, olcuYazi, kaynakIndir,
      id, kart: a.kart, ayrinti: a, surum: s, gor, dar: dar(), pdfVar: pdfVar(), zemin: a.kart.zemin || '', onizleme: s.onizleme_url || a.kart.onizleme_url || '', gecerli: gecer,
      kaynak: { ad: asil.ad || a.kart.baslik || '', bicim: gor.bicim || asil.bicim || '', mime: asil.mime || '', boyut: Number(asil.boyut) || 0, sure: Number(asil.sure || a.kart.sure) || 0,
        dil: gor.dil || dilBul(asil.ad, a.kart.dil_ipucu), url: async () => { const b = await bilet_('icerik', gor.bicim); if (!b.tamam) throw new Error(kapiNotu(b, 'İçerik')); return b.url; },
        ...(gor.okunan ? { metin: async () => { const j = await istek(`/api/ortak/kutuphane/${id}/okunan`, {}); if (!j.tamam) throw new Error(kapiNotu(j, 'Okunan metin')); return String(j.metin || ''); } } : {}) },
      bilet: bilet_, istek, modul, indir: (bicim) => indirBicim(bicim || asil.bicim, false, 0, id, s.surum), tazele: () => (id === V.id ? ayrintiOku(false) : null), git: (x) => gorAc(x),
      uyeAc: (x) => gorAc(x, false, { icten: true }), uyeGom: (hedef, x, g2) => uyeGom(hedef, x, g2 || gecer), pdfAc: (hedef, o, g2) => pdfAc(hedef, o, g2 || gecer),
      kardesler: () => gorunenKartlar().filter((k) => gorunumBul(k) === gorunumBul(a.kart)),
      not: (metin, hata) => bilgiNotu(metin, hata), kapiNotu, kirlet: () => { S.kirli = true; }, yukle: (kol) => { S.kirli = true; return yukleAc(null, kol); },
      ileti: (baslik, metin) => kok.replaceChildren(h('div', { class: 'kt-ileti' }, h('p', { class: 'kt-ileti-baslik' }, baslik), metin ? h('p', null, metin) : null)) };
  }
  // Bir artefakt sürümünün seçili görünümünü `kok` içine çizer (ana sahne VE arşiv içindeki üye önizlemesi aynı yoldan geçer). Dönüş: kapatma işlevi | null.
  async function icerikCiz(kok, o) {
    const { id, a, s, gor, gecerli } = o, bilet_ = biletIcin(id, s.surum), oniz = s.onizleme_url || '';
    kok.replaceChildren(h('div', { class: 'kt-ileti' }, h('p', { class: 'kt-yukleniyor' }, 'belge açılıyor…')));
    const kapiIletisi = (b) => iletiKoy(kok, b.http === 403 ? 'İçerik yalnız sahibinin doğrulanmış oturumunda açılır' : 'Belge açılamadı', (b.neden || '') + (b.http === 403 ? ' · Konsolu maestro adresinden, kendi hesabınızla açın.' : ''), oniz);
    if (gor.id === 'tablo') {                                             // çekirdekte: JSON ızgara
      let sayfa = 0, yenilendi = false;
      const oku = async (url) => {
        let j = null, durum = 0;
        try { const r = await fetch(`${url}&sayfa=${sayfa}&satir=500`, { credentials: 'same-origin', cache: 'no-store' }); durum = r.status; j = await r.json(); } catch { j = null; }
        if (!gecerli()) return;
        if (durum === 403 && !yenilendi) { yenilendi = true; const b = await bilet_('icerik', gor.bicim); if (gecerli()) { if (b.tamam) oku(b.url); else kapiIletisi(b); } return; }   // biletin süresi doldu: yenisiyle
        const m = izgaraModeli(j);
        if (!m) return iletiKoy(kok, 'Tablo gösterilemedi', (j && j.neden) || 'Dosyayı indirip açabilirsiniz.');
        tabloCiz(kok, m, sayfa, (i) => { sayfa = i; oku(url); });
      };
      const b = await bilet_('icerik', gor.bicim);
      if (!gecerli()) return null;
      if (!b.tamam) { kapiIletisi(b); return null; }
      await oku(b.url);
      return null;
    }
    const kartaDus = async (ek) => { const m = await modul('gor-kart'); if (!gecerli()) return null; const ic = h('div', { class: 'kt-gor-kok', 'data-gor': 'kart' }); kok.replaceChildren(ic); return m.ac({ ...baglam(ic, { id: 'kart', ad: 'Önizleme', bicim: '' }, gecerli, s, a, id), ekNot: ek || '' }); };
    if (gor.id === 'pdf' && !o.bosGec && bosDenetlenir(gor, s, a.kart) && await kucukResimBos(s.onizleme_url)) {      // ilk sayfa tek renk çiziliyor: boş çerçeve yerine eylem
      if (!gecerli()) return null;
      try { const m = await modul('gor-kart'); if (!gecerli()) return null; const ic = h('div', { class: 'kt-gor-kok', 'data-gor': 'kart' }); kok.replaceChildren(ic);
        return await m.ac({ ...baglam(ic, { id: 'kart', ad: 'Önizleme', bicim: gor.bicim }, gecerli, s, a, id), onizleme: '', bos: { yineAc: () => icerikCiz(kok, { ...o, bosGec: true }) } }); } catch { /* kart açılamadıysa PDF'in kendisi */ }
    }
    if (!gecerli()) return null;
    if (gor.id === 'pdf') {                                               // çekirdekte: tarayıcının kendi PDF görüntüleyicisi
      const k = await pdfAc(kok, { baslik: a.kart.baslik, imza: gor.imza === true, url: async () => { const b = await bilet_('icerik', gor.bicim); if (!b.tamam) throw new Error(kapiNotu(b, 'İçerik')); return b.url; } }, gecerli);
      if (k === false && gecerli()) { try { return await kartaDus('Bu dosya PDF uyumlu kaydedilmemiş (ilk baytları %PDF değil); doğrudan açılamadı.'); } catch { iletiKoy(kok, 'Dosya görüntülenemedi', '', oniz); return null; } }
      return k || null;
    }
    const kayit = GORUNUM[gor.id] || null, ad = EK_MODUL[gor.id] || (kayit && kayit.modul) || '';
    let m = null;
    try { m = await modul(ad); } catch { m = null; }
    if (!gecerli()) return null;
    if (!m || typeof m.ac !== 'function') { iletiKoy(kok, 'Görüntüleyici yüklenemedi', 'Sayfayı yenileyip yeniden deneyin; dosyayı sağdaki düğmelerle indirebilirsiniz.', oniz); return null; }
    const ic = h('div', { class: 'kt-gor-kok', 'data-gor': gor.id });
    kok.replaceChildren(ic);
    try { return await m.ac(baglam(ic, gor, gecerli, s, a, id)); } catch (e) { if (gecerli()) iletiKoy(kok, 'Dosya görüntülenemedi', String((e && e.message) || e).slice(0, 300), oniz); return null; }
  }
  // Koleksiyon ÜYESİNİ (başka bir artefaktı) verilen kutuya, kendi varsayılan görüntüleyicisiyle çizer (arşiv ağacında Excel / Word / çizim girişi).
  async function uyeGom(kok, uid, gecerli) {
    kok.replaceChildren(h('div', { class: 'kt-ileti' }, h('p', { class: 'kt-yukleniyor' }, 'üye belge açılıyor…')));
    const j = await istek('/api/ortak/kutuphane/' + uid);
    if (!gecerli()) return null;
    if (!j.tamam || !j.kart || !Array.isArray(j.surumler)) { iletiKoy(kok, j.kod === 'yok' ? 'Üye belge bulunamadı' : 'Üye belge açılamadı', j.neden || ''); return null; }
    const s = j.surumler[0] || SURUMSUZ, g = gorunumler(j, s, pdfVar(), dar()), gor = g.liste.find((x) => x.id === g.varsayilan) || g.liste[0];
    return icerikCiz(kok, { id: uid, a: j, s, gor, gecerli });
  }
  function tabloCiz(kok, m, secili, sayfaSec) {
    const t = h('table', { class: 'kt-tablo' }), bas = h('tr', null, m.sutunlar.map((s) => h('th', { scope: 'col', class: s.sag ? 'kt-sag' : null }, s.ad)));
    const govde = h('tbody', null, m.satirlar.map((r) => h('tr', null, r.map((v, i) => h('td', { class: m.sutunlar[i].sag ? 'kt-sag' : null }, v)))));
    t.append(h('thead', null, bas), govde);
    if (m.toplam) t.append(h('tfoot', null, h('tr', null, m.toplam.map((v, i) => h('td', { class: m.sutunlar[i].sag ? 'kt-sag' : null }, v)))));
    const sekmeler = m.sayfalar.length > 1 ? h('div', { class: 'kt-sayfalar', role: 'tablist', 'aria-label': 'Sayfalar' }, m.sayfalar.map((ad, i) =>
      h('button', { type: 'button', role: 'tab', 'aria-selected': String(i === secili), on: { click: () => sayfaSec(i) } }, ad))) : null;
    kok.replaceChildren(h('div', { class: 'kt-tablo-kap' }, h('div', { class: 'kt-tablo-kaydir' }, t),
      h('div', { class: 'kt-tablo-alt' }, sekmeler, h('span', { class: 'kt-tablo-not' }, m.kesik ? `ilk ${m.satirlar.length} satır gösteriliyor (toplam ${m.satirSayisi}); tamamı için indirin` : `${m.satirSayisi} satır`))));
  }
  async function sahneCiz() {
    const no = ++V.no, s = secilenSurum(), a = V.ayrinti; if (!s || !a) return;
    gorBirak();
    const g = gorunumler(a, s, pdfVar(), dar()), gor = g.liste.find((x) => x.id === V.gorunum) || g.liste.find((x) => x.id === g.varsayilan);
    V.gorunum = gor.id; G.sahne.dataset.gor = gor.id;
    G.sekmeler.replaceChildren(...(g.liste.length > 1 ? g.liste.map((x) => h('button', { type: 'button', role: 'tab', 'aria-selected': String(x === gor), on: { click: () => { V.gorunum = x.id; V.tabloSayfa = 0; sahneCiz(); } } }, x.ad)) : []));
    const kapat = await icerikCiz(G.sahne, { id: V.id, a, s, gor, gecerli: () => no === V.no });
    if (no === V.no) V.kapat = kapat; else if (typeof kapat === 'function') { try { kapat(); } catch { /* */ } }
  }
  async function indirBicim(bicim, depo, bayt, id, surum) {
    const b = await biletIcin(id || V.id, id ? surum : V.surum)('indir', bicim);
    if (!b.tamam) { bilgiNotu(b.http === 403 ? 'İndirme yalnız sahibinin doğrulanmış oturumunda yapılır: ' + (b.neden || '') : (b.neden || 'İndirilemedi.'), true); return false; }
    const a = h('a', { href: b.url + (depo && bayt > 20 * 1024 * 1024 ? '&yonlendir=1' : ''), download: '', rel: 'noopener', hidden: true });
    document.body.append(a); a.click(); a.remove();
    return true;
  }
  async function indir(d, dugum) {
    const eski = dugum.textContent; dugum.disabled = true; dugum.textContent = d.hazir ? 'hazırlanıyor…' : 'üretiliyor…';
    const tamam = await indirBicim(d.bicim, d.depo, d.bayt);
    dugum.disabled = false; dugum.textContent = eski;
    if (tamam && !d.hazir) setTimeout(() => ayrintiOku(true), 4000);       // üretilen biçim sürüme eklendi: listeyi tazele
  }
  function bilgiNotu(metin, hata) { G.not.textContent = metin || ''; G.not.dataset.tur = hata ? 'hata' : 'bilgi'; G.not.hidden = !metin; if (metin) E.duyuru.textContent = metin; }
  G.not = h('p', { class: 'kt-not', role: 'status', hidden: true });
  G.metin = h('textarea', { class: 'kt-metin', rows: '3', maxlength: '2000', placeholder: 'Ör. "Özet bölümündeki oranı %91 yap, tabloya Aralık satırını ekle."', 'aria-label': 'Sahip notu' });
  function bilgiCiz() {
    const a = V.ayrinti, s = secilenSurum(); if (!a || !s) return;
    const m = artefaktKartModeli(a.kart, Date.now()), simdi = Date.now(), yazi = G.metin.value, e = kartEtiketi(a.kart), asil = s.dosyalar[0] || {};
    G.baslik.textContent = m.baslik; G.tur.replaceChildren(simge(e.simge), e.ad); G.tur.dataset.tur = e.renk; E.gor.dataset.tur = e.renk;
    const satir = (ad, deger) => (deger ? h('div', { class: 'kt-alan' }, h('span', null, ad), deger.nodeType ? deger : h('b', null, deger)) : null);
    const gorev = m.gorev ? (m.gorevUrl ? h('a', { href: m.gorevUrl, target: '_blank', rel: 'noopener noreferrer' }, m.gorev + ' ↗') : h('b', null, m.gorev)) : null;
    const ko = a.kart.olcum && typeof a.kart.olcum === 'object' ? a.kart.olcum : {};
    const olcu = asil.genislik && asil.yukseklik ? `${asil.genislik} × ${asil.yukseklik} px` : (ko.birim || ko.en_mm ? olcuYazi(ko) : '');      // çizim / 3B: servisin ölçümü, birimiyle (mm, inç)
    const kunye = h('section', { class: 'kt-bolum' },
      h('div', { class: 'kt-kim' }, avatar(m.ajan, 'kt-orta'), h('div', null, h('b', null, m.ajan.ad || '—'), h('small', null, [m.turUzun, m.sirket].filter(Boolean).join(' · ')))),
      m.arsiv ? h('p', { class: 'kt-not', 'data-tur': 'uyari' }, 'Bu belge arşivde.') : null,
      a.kart.uyari ? h('p', { class: 'kt-not', 'data-tur': 'uyari' }, String(a.kart.uyari).slice(0, 300)) : null,
      satir('Güncelleme', tarihSaat(a.kart.guncelleme)), satir('Oluşturma', tarihSaat(a.olusturma)), satir('Süre', (asil.sure || a.kart.sure) > 0 ? sureYazi(asil.sure || a.kart.sure) : ''), satir('Ölçü', olcu),
      satir('Görev', gorev), satir('Cari', a.kart.cari), satir('Şablon', a.sablon), satir('Saklama', a.bitis ? tarihSaat(a.bitis) + ' tarihine kadar' : ''));
    const kol = KIMLIK.test(a.kart.koleksiyon || '') ? a.kart.koleksiyon : '', koleksiyonMu = a.kart.tur === 'koleksiyon';
    if (kol && (!V.kol || V.kol.id !== kol)) {                           // üyesi olduğu koleksiyonun başlığı (bir kez okunur)
      V.kol = { id: kol, baslik: '' };
      istek(`/api/ortak/kutuphane/${kol}/kart`).then((j) => { if (V.kol && V.kol.id === kol && j.tamam && j.kart) { V.kol.baslik = String(j.kart.baslik || '').slice(0, 200); if (!E.gor.hidden && V.ayrinti) bilgiCiz(); } });
    }
    const uyelikB = kol ? h('section', { class: 'kt-bolum kt-uyelik' }, h('h4', null, 'Koleksiyon'),
      h('p', { class: 'kt-ozet' }, 'Bu dosya koleksiyonun üyesi: ', h('button', { type: 'button', class: 'kt-bag', on: { click: () => gorAc(kol, false, { icten: true }) } }, (V.kol && V.kol.baslik) || 'koleksiyonu aç')),
      a.kart.koleksiyon_yol ? h('small', { class: 'kt-aciklama' }, String(a.kart.koleksiyon_yol).slice(0, 300)) : null) : null;
    const icd = icerikDurumu(a.kart.icerik), icVar = !koleksiyonMu && a.kart.icerik && typeof a.kart.icerik === 'object' && Object.keys(a.kart.icerik).length > 0;
    const ocrBekle = V.onay === 'ocr';
    const icerikB = icVar ? h('section', { class: 'kt-bolum' }, h('h4', null, 'İçerik dizini ve OCR'), satir('Dizin', icd.dizin), satir('OCR', icd.ocr || (icd.bekliyor ? 'sürüyor' : '')),
      icd.not ? h('small', { class: 'kt-aciklama' }, icd.not) : null,
      icd.ocrVar ? h('div', { class: 'kt-dugmeler' }, h('button', { type: 'button', class: 'kt-btn' + (ocrBekle ? ' kt-tehlike' : ''), disabled: V.ocrGidiyor, on: { click: ocrYeniden } },
        V.ocrGidiyor ? 'yeniden okunuyor…' : ocrBekle ? 'Emin misiniz? Görsel okuma ücretlidir' : 'Yüksek kaliteyle yeniden oku')) : null,
      icd.ocrVar ? h('small', { class: 'kt-aciklama' }, 'Taranmış sayfalar görsel okumayla (OpenAI; sayfa başına ücretli, sağlayıcı tavanına sayılır) yeniden okunur ve hafıza dizini yenilenir.') : null) : null;
    const donB = !koleksiyonMu && a.surumler.length && gorunumBul(a.kart) !== 'agac' ? G.don : null;
    const ozet = s.ozet || m.ozet, hazir = typeof a.kart.hazir_ozet === 'string' && a.kart.hazir_ozet.trim() ? a.kart.hazir_ozet : '';   // 0.5.8: hazır özet üstte, künye altında
    const ozetB = ozet || hazir || m.etiketler.length ? h('section', { class: 'kt-bolum' }, h('h4', null, 'Hafıza özeti'), hazir ? h('p', { class: 'kt-ozet kt-hazir-ozet' }, hazir) : null,
      ozet ? (hazir ? h('small', { class: 'kt-aciklama' }, ozet) : h('p', { class: 'kt-ozet' }, ozet)) : null,
      m.etiketler.length ? h('div', { class: 'kt-etiketler' }, m.etiketler.map((x) => h('span', { class: 'kt-etiket' }, x))) : null) : null;
    const surumB = a.surumler.length ? h('section', { class: 'kt-bolum' }, h('h4', null, 'Sürümler'), h('div', { class: 'kt-surumler', role: 'listbox', 'aria-label': 'Sürümler' }, a.surumler.map((x) => {
      const r = surumSatiri(x, simdi);
      return h('button', { type: 'button', role: 'option', class: 'kt-surum-satir', 'aria-selected': String(x.surum === s.surum), title: r.zamanTam, on: { click: () => { if (V.surum !== x.surum) { V.surum = x.surum; V.tabloSayfa = 0; bilgiCiz(); sahneCiz(); } } } },
        h('b', null, r.etiket), h('span', null, [r.zaman, r.yazar].filter(Boolean).join(' · ')), r.notu ? h('small', null, r.notu) : null);
    }))) : null;
    const son = a.surumler[0] && a.surumler[0].surum === s.surum, inenler = indirmeler(s, son ? a.disa_aktarim : []);
    const indirB = inenler.length ? h('section', { class: 'kt-bolum' }, h('h4', null, 'İndir' + (son ? '' : ' (v' + s.surum + ')')), h('div', { class: 'kt-dugmeler' }, inenler.map((d) => {
      const b = h('button', { type: 'button', class: 'kt-btn', title: d.hazir ? d.ad + ' dosyasını indir' : d.ad + ' biçimi üretilir ve bu sürüme eklenir' }, simge('indir'), d.hazir ? `${d.ad}${d.boyut ? ' · ' + d.boyut : ''}` : `${d.ad} olarak dışa aktar`);
      b.addEventListener('click', () => indir(d, b)); return b;
    }))) : null;
    const notlar = Array.isArray(a.notlar) ? a.notlar.filter((n) => n && typeof n.metin === 'string').slice(-20).reverse() : [];
    const gonder = h('button', { type: 'button', class: 'kt-btn kt-birincil', disabled: V.notGidiyor, on: { click: notGonder } }, V.notGidiyor ? 'gönderiliyor…' : 'Notu gönder');
    const sonNo = a.surumler[0] ? a.surumler[0].surum : 0;
    const notB = h('section', { class: 'kt-bolum' }, h('h4', null, 'Sahip notu'),
      h('small', { class: 'kt-aciklama' }, m.gorev ? `Not ${m.gorev} görevine yazılır; belgeyi hazırlayan ajan düzeltir ve yeni sürüm (v${sonNo + 1}) burada görünür.` : 'Not belgeye ve hafıza kaydına eklenir. Bu belgenin bağlı görevi yok: ajan kendiliğinden uyarılmaz.'),
      G.metin, h('div', { class: 'kt-dugmeler' }, gonder), G.not,
      notlar.length ? h('ul', { class: 'kt-notlar' }, notlar.map((n) => h('li', null, h('p', null, n.metin), h('small', null, [tarihSaat(n.tarih), n.surum ? 'v' + n.surum : '', String(n.kaynak || '').replace(/^konsol:.*/, 'sahip')].filter(Boolean).join(' · '))))) : null);
    const islem = m.arsiv ? 'geri-al' : 'arsivle', bekleyen = V.onay === islem;
    const arsivB = h('section', { class: 'kt-bolum kt-son' }, h('button', { type: 'button', class: 'kt-btn' + (bekleyen ? ' kt-tehlike' : ''), on: { click: () => durumDegistir(islem) } },
      bekleyen ? (m.arsiv ? 'Emin misiniz? Arşivden geri al' : 'Emin misiniz? Arşive al') : (m.arsiv ? 'Arşivden geri al' : 'Arşive al')),
      h('small', { class: 'kt-aciklama' }, m.arsiv ? 'Belge yeniden listede görünür.' : 'Belge listeden kalkar; dosyaları ve sürümleri silinmez, geri alınabilir.'),
      // Ortak 0.5.9: KALICI silme (geri alınamaz): önce kuru özet, sonra belge adını yazarak onay
      h('button', { type: 'button', class: 'kt-btn kt-sil', disabled: V.silGidiyor, on: { click: silBaslat } }, V.silGidiyor ? 'okunuyor…' : 'Kalıcı olarak sil'),
      h('small', { class: 'kt-aciklama' }, 'Bütün sürümler, dosyalar, hafıza kaydı ve vektörler silinir. Geri alınamaz.'));
    G.bilgi.replaceChildren(...[kunye, uyelikB, ozetB, icerikB, surumB, indirB, donB, notB, arsivB].filter(Boolean));
    G.metin.value = yazi;
    gezCiz();
  }
  async function ocrYeniden() {
    if (V.onay !== 'ocr') { V.onay = 'ocr'; bilgiCiz(); setTimeout(() => { if (V.onay === 'ocr') { V.onay = ''; if (!E.gor.hidden && V.ayrinti) bilgiCiz(); } }, 6000); return; }
    V.onay = ''; V.ocrGidiyor = true; bilgiCiz();
    const id = V.id, j = await istek(`/api/ortak/kutuphane/${id}/metin`, { kalite: 'yuksek' });
    V.ocrGidiyor = false; if (id !== V.id) return;
    artefaktBellekSil(id); await ayrintiOku(true);
    bilgiNotu(j.tamam ? 'Yeniden okundu: ' + (j.metin || 'içerik dizini yenilendi') : kapiNotu(j, 'Yeniden okuma'), !j.tamam);
  }
  // "Dönüştür" (kt/donustur.js; tembel): yan panelde açılır bölüm; hedefler ve hazır ayarlar servisten gelir, çıktı yeni artefakt olarak açılır.
  G.donGovde = h('div', { class: 'kt-don-govde' });
  G.don = h('details', { class: 'kt-bolum kt-don' }, h('summary', null, 'Dönüştür'), G.donGovde);
  function donBirak() { const k = V.donKapat; V.donKapat = null; if (typeof k === 'function') { try { k(); } catch { /* */ } } G.don.open = false; G.donGovde.replaceChildren(); }
  G.don.addEventListener('toggle', async () => {
    if (!G.don.open || V.donKapat || !V.ayrinti) return;
    const id = V.id; V.donKapat = () => {};
    G.donGovde.replaceChildren(h('small', { class: 'kt-yukleniyor' }, 'seçenekler okunuyor…'));
    try {
      const m = await modul('donustur');
      if (id !== V.id || !G.don.open) return;
      V.donKapat = m.ac({ kok: G.donGovde, h, simge, istek, id, kart: V.ayrinti.kart, BICIM_ADI, kapiNotu, gecerli: () => id === V.id && G.don.open, ac: (x) => gorAc(x, false, { icten: true }), not: bilgiNotu, kirlet: () => { S.kirli = true; } }) || (() => {});
    } catch { G.donGovde.replaceChildren(h('small', { class: 'kt-aciklama' }, 'Dönüştürme bölümü yüklenemedi.')); V.donKapat = null; }
  });
  async function notGonder() {
    const metin = G.metin.value.trim();
    if (metin.length < 2) { bilgiNotu('Önce notu yazın.', true); return; }
    V.notGidiyor = true; bilgiCiz();
    const j = await istek(`/api/ortak/kutuphane/${V.id}/yorum`, { metin });
    V.notGidiyor = false;
    if (j.tamam) G.metin.value = '';
    await ayrintiOku(true);
    bilgiNotu(j.http === 403 ? 'Not yalnız sahibinin doğrulanmış oturumundan gönderilir: ' + (j.neden || '') : notSonucu(j), !j.tamam);
  }
  async function durumDegistir(islem) {
    if (V.onay !== islem) { V.onay = islem; bilgiCiz(); setTimeout(() => { if (V.onay === islem) { V.onay = ''; if (!E.gor.hidden) bilgiCiz(); } }, 6000); return; }
    V.onay = '';
    const j = await istek(`/api/ortak/kutuphane/${V.id}/${islem}`, {});
    artefaktBellekSil(V.id);
    await ayrintiOku(true); listeOku(true);
    const ka = j.tamam && j.kaynak && typeof j.kaynak === 'object' ? j.kaynak : null;      // koleksiyonla birlikte kaynak arşivi de aynı duruma getirildi (tek kart tek birim)
    if (ka && KIMLIK.test(ka.id || '')) artefaktBellekSil(ka.id);
    const ek = ka ? (ka.tamam ? ` Kaynak arşivi (${String(ka.ad || 'arşiv').slice(0, 120)}) de ${islem === 'arsivle' ? 'arşive alındı' : 'geri alındı'}.` : ` Kaynak arşivi (${String(ka.ad || 'arşiv').slice(0, 120)}) aynı duruma getirilemedi; "Arşivi aç" ile ayrıca deneyin.`) : '';
    bilgiNotu(j.tamam ? (islem === 'arsivle' ? (ka ? 'Koleksiyon arşive alındı.' : 'Belge arşive alındı.') + ek : (ka ? 'Koleksiyon arşivden geri alındı.' : 'Belge arşivden geri alındı.') + ek) : (j.http === 403 ? 'Bu işlem yalnız sahibinin doğrulanmış oturumundan yapılır: ' : '') + (j.neden || 'yapılamadı'), !j.tamam);
  }
  // ---- Kalıcı silme (Ortak 0.5.9): kuru özet → onay penceresi (belge adını yazdırır; kanıt varsa ikinci onay; koleksiyonda üyeler seçeneği)
  async function silBaslat() {
    const id = V.id, ad = (V.ayrinti && V.ayrinti.kart && V.ayrinti.kart.baslik) || id;
    V.silGidiyor = true; bilgiCiz();
    const k = await istek(`/api/ortak/kutuphane/${id}/sil`, { kuru: true });
    V.silGidiyor = false; bilgiCiz();
    if (id !== V.id) return;
    if (!k.tamam) { bilgiNotu(kapiNotu(k, 'Silme özeti'), true); return; }
    const sayi = (n, b) => `${Number(n) || 0} ${b}`;
    const yaz = h('input', { type: 'text', class: 'kt-girdi', autocomplete: 'off', spellcheck: 'false', 'aria-label': 'Onay için belge adı', placeholder: ad });
    const uyeKutu = k.koleksiyon_uyesi ? h('input', { type: 'checkbox', checked: true }) : null;
    const kanitKutu = k.kanit ? h('input', { type: 'checkbox' }) : null;
    const sil = h('button', { type: 'button', class: 'kt-btn kt-sil', disabled: true }, 'Kalıcı olarak sil');
    const vazgec = h('button', { type: 'button', class: 'kt-btn' }, 'Vazgeç');
    const durum = h('small', { class: 'kt-aciklama', role: 'status' });
    const uygun = () => { sil.disabled = yaz.value.trim() !== String(ad).trim() || (kanitKutu && !kanitKutu.checked); };
    yaz.addEventListener('input', uygun); if (kanitKutu) kanitKutu.addEventListener('change', uygun);
    const d = h('dialog', { class: 'kt-sil-pencere', 'aria-labelledby': 'ktSilBaslik' },
      h('h3', { id: 'ktSilBaslik' }, 'Bu işlem geri alınamaz'),
      h('p', null, h('b', null, ad)),
      h('ul', { class: 'kt-sil-sayilar' }, [sayi(k.artefakt, 'belge'), sayi(k.surum, 'sürüm'), `${sayi(k.dosya, 'dosya')} (${k.boyut || '0 B'})`, sayi(k.pasaj, 'hafıza pasajı'),
        sayi(k.vektor, 'vektör'), sayi(k.bagli_gorev, 'bağlı görev'), k.dokum_bagi ? sayi(k.dokum_bagi, 'eski döküm bağı (döküm kalır, bağ kopar)') : ''].filter(Boolean).map((x) => h('li', null, x))),
      k.uyari ? h('p', { class: 'kt-sil-uyari' }, k.uyari) : null,
      kanitKutu ? h('label', { class: 'kt-sil-onay' }, kanitKutu, ' Kanıt olarak kullanıldığını biliyorum; yine de sil') : null,
      uyeKutu ? h('label', { class: 'kt-sil-onay' }, uyeKutu, ` Koleksiyonun ${k.koleksiyon_uyesi} üyesini de sil`) : null,
      h('label', { class: 'kt-sil-yaz' }, 'Onaylamak için belge adını yazın:', yaz), durum, h('div', { class: 'kt-dugmeler' }, vazgec, sil));
    const kapat = () => { try { d.close(); } catch { /* */ } d.remove(); };
    vazgec.addEventListener('click', kapat); d.addEventListener('cancel', kapat);
    sil.addEventListener('click', async () => {
      sil.disabled = true; vazgec.disabled = true; durum.textContent = 'siliniyor…';
      const j = await istek(`/api/ortak/kutuphane/${id}/sil`, { kuru: false, onay: id, uyeler: uyeKutu ? uyeKutu.checked : true, kanit_onay: kanitKutu ? kanitKutu.checked : false });
      if (!j.tamam || !j.silindi) { durum.textContent = kapiNotu(j, 'Silme'); vazgec.disabled = false; uygun(); return; }
      kapat(); artefaktBellekSil(id); gorKapat(); listeOku(true);
      E.duyuru.textContent = 'Kalıcı olarak silindi: ' + ad + (j.metin ? ' (' + j.metin + ')' : '');
    });
    (pencere.open ? pencere : document.body).append(d); d.showModal(); yaz.focus();
  }
  async function ayrintiOku(sessiz) {
    const id = V.id; if (!id) return;
    const j = await istek('/api/ortak/kutuphane/' + id);
    if (id !== V.id || E.gor.hidden) return;
    const bekleyen = j.tamam && j.kart && Array.isArray(j.surumler) && !j.surumler.length && (renderDurumu(j.kart).durum || gorunumBul(j.kart) === 'video');   // henüz çizilmemiş video / kart
    if (!j.tamam || !j.kart || !Array.isArray(j.surumler) || (!j.surumler.length && !bekleyen)) {
      if (sessiz && V.ayrinti) return;
      V.ayrinti = null; G.baslik.textContent = 'Belge'; G.tur.replaceChildren(); G.sekmeler.replaceChildren(); G.bilgi.replaceChildren(); gorBirak();
      sahneIleti(j.kod === 'yok' ? 'Belge bulunamadı' : 'Belge açılamadı', j.neden || ''); return;
    }
    const enSon = j.surumler.length ? j.surumler[0].surum : 0, yeniSurum = V.ayrinti && enSon > V.enSon, sondaydi = !V.ayrinti || V.surum === V.enSon;
    V.ayrinti = j; V.enSon = enSon;
    if (!j.surumler.some((s) => s.surum === V.surum) || (yeniSurum && sondaydi)) { V.surum = enSon; V.tabloSayfa = 0; bilgiCiz(); sahneCiz(); if (yeniSurum) { artefaktBellekSil(id); bilgiNotu(`Yeni sürüm geldi: v${enSon}.`); } }
    else { bilgiCiz(); if (!sessiz) sahneCiz(); else if (yeniSurum) bilgiNotu(`Yeni sürüm var: v${enSon} (sürümlerden seçin).`); }
  }
  function geriGit() { const u = V.ust.length ? V.ust[V.ust.length - 1] : null; if (u) gorAc(u.id, false, { ust: V.ust.slice(0, -1) }); else gorKapat(); }
  function gorAc(id, rotaDokunma, o) {                    // o.icten: bir belgenin içinden (arşiv girişi, koleksiyon üyesi) açıldı → geri düğmesi üst belgeye döner (en çok 4 düzey)
    const ust = o && Array.isArray(o.ust) ? o.ust : (o && o.icten && V.id && V.id !== id ? [...V.ust, { id: V.id, baslik: G.baslik.textContent || 'Belge' }].slice(-4) : []);
    gorBirak(); donBirak();
    V.ust = ust; G.geriYazi.textContent = ust.length ? String(ust[ust.length - 1].baslik).slice(0, 32) : 'Kütüphane'; G.geri.title = ust.length ? 'Geri: ' + ust.map((x) => x.baslik).join(' › ') : 'Kütüphane listesine dön';
    V.id = id; V.ayrinti = null; V.surum = 0; V.gorunum = ''; V.tabloSayfa = 0; V.onay = ''; V.no++; G.metin.value = ''; G.not.hidden = true;
    gorGoster(true);
    G.baslik.textContent = 'Belge açılıyor…'; G.tur.replaceChildren(); G.sekmeler.replaceChildren(); G.bilgi.replaceChildren(); G.sahne.replaceChildren(h('div', { class: 'kt-ileti' }, h('p', { class: 'kt-yukleniyor' }, 'yükleniyor…')));
    gezCiz();
    if (!rotaDokunma) rotaGuncelle();
    clearInterval(V.zamanlayici); V.zamanlayici = setInterval(() => { if (acik() && !E.gor.hidden && !document.hidden && !V.notGidiyor) ayrintiOku(true); }, 30000);
    try { G.baslik.focus({ preventScroll: true }); } catch { /* odak yoksa da açık */ }
    return ayrintiOku(false);
  }
  function gorKapat(rotaDokunma) {
    clearInterval(V.zamanlayici); gorBirak(); donBirak(); V.id = ''; V.ayrinti = null; V.no++; V.ust = [];
    gorGoster(false); G.sahne.replaceChildren();
    if (!rotaDokunma) rotaGuncelle();
    if (!S.okundu || S.kirli) { S.kirli = false; listeOku(true); }      // içe alma / dönüştürme yeni belge açtıysa liste tazelenir
  }
  // ← / →: önceki / sonraki belge. Yazı alanında, kaydırıcıda, oynatıcıda ya da okları kendisi kullanan görüntüleyicide (data-oklar) dokunulmaz.
  pencere.addEventListener('keydown', (e) => {
    if (E.gor.hidden || e.defaultPrevented || e.altKey || e.ctrlKey || e.metaKey || e.shiftKey || (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight')) return;
    const t = e.target;
    if (t && t.closest && t.closest('input,textarea,select,video,audio,[contenteditable],[data-oklar],dialog.kt-yukle')) return;
    e.preventDefault(); gez(e.key === 'ArrowLeft' ? -1 : 1);
  });

  // ---------- açma / kapama / adres ----------
  function rotaGuncelle() { if (acik()) { const y = rotaYaz(V.id); if (location.hash !== y) history.replaceState(null, '', location.pathname + location.search + y); } }
  async function ac(id) {
    if (!pencere.isConnected) document.body.append(pencere);
    if (!pencere.open) { pencere.showModal(); }
    if (id && KIMLIK.test(id)) { if (V.id !== id || E.gor.hidden) { if (!S.okundu) listeOku(true); await gorAc(id); } else rotaGuncelle(); }
    else { if (!E.gor.hidden) gorKapat(true); rotaGuncelle(); await listeOku(true); try { E.baslik.focus({ preventScroll: true }); } catch { /* */ } }
  }
  pencere.addEventListener('close', () => { clearInterval(V.zamanlayici); clearTimeout(S.isZ); gorBirak(); donBirak(); V.ust = []; V.id = ''; V.no++; gorGoster(false); G.sahne.replaceChildren();
    if (rotaCoz(location.hash)) history.replaceState(null, '', location.pathname + location.search); });
  pencere.addEventListener('cancel', (e) => { if (document.fullscreenElement) return; if (!E.gor.hidden) { e.preventDefault(); geriGit(); } });   // Esc: önce belge (üst belgeye / listeye), sonra pencere
  dugme.addEventListener('click', () => ac(''));
  document.addEventListener('visibilitychange', () => { if (!document.hidden && acik() && !E.gor.hidden) ayrintiOku(true); });
  let genislik = innerWidth, boyutZ = 0;
  addEventListener('resize', () => { if (innerWidth === genislik) return; const once = genislik <= 820; genislik = innerWidth; clearTimeout(boyutZ);
    boyutZ = setTimeout(() => { if (acik() && !E.gor.hidden && V.ayrinti && once !== (genislik <= 820) && !document.fullscreenElement) sahneCiz(); }, 200); });

  if (!MASA) {
    const ust = document.querySelector('header'), ofis = document.getElementById('ofisAc'), onay = document.getElementById('onaylarAc'), ag = document.getElementById('agAc'), ayar = document.getElementById('ayarAc');
    const once = ofis || onay || ag;
    if (dugme.isConnected) { /* tembel.js yerleştirdi */ } else if (once) once.after(dugme); else if (ayar && ust) ust.insertBefore(dugme, ayar); else if (ust) ust.append(dugme);
    window.addEventListener('hashchange', () => { const r = rotaCoz(location.hash); if (r) ac(r.id); });
    const r = rotaCoz(location.hash);
    if (r) ac(r.id);
  }
  if (document.getElementById('ayMcp') && !window.maestroTembel) import('./saglayici.js').catch(() => {});      // Ayarlar → Bağlantılar → Sağlayıcılar (kendi bölümünü kurar); tembel.js varsa Ayarlar açılınca o yükler
  window.maestroKutuphane = { ac: (id) => ac(id || ''), yukle: () => yukleAc(), durum: () => ({ acik: acik(), belge: V.id, surum: V.surum, gorunum: V.gorunum, kart: S.kartlar.length, toplam: S.toplam, hata: S.hata, suzgec: S.suzgec.gorunum }),
    suz: (g) => { S.suzgec.gorunum = GORUNUMLER.includes(g) ? g : ''; return listeOku(true); }, sekme: (id) => { V.gorunum = id; return sahneCiz(); } };
}
if (typeof document !== 'undefined' && typeof window !== 'undefined' && document.body) kur();
