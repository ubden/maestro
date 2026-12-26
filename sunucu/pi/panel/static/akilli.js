// akilli.js — akıllı eylemler (etkileşimli sohbet 2. aşama, paket 2C; 2026-12-14). Sıfır token, sunucu yok, ağ isteği yok.
// Bağlanış: konsol.js kapanmış her Maestro yanıt balonu için bir kez 'maestro-balon' {balon, md} yayar; balonun .md kabı burada
// yerinde işlenir. Olay yalnız konsolun kendi balonunda doğar: Engine sohbeti (ofis.js), Kütüphane (kt/gor-metin.js) ve @görev
// kartı (etiket.js) mdCiz'i doğrudan çağırır, olay yaymaz; masa penceresinde ne olay yayılır ne bu modül dinler. Akış sırasında
// çalışmaz (olay balon kapanınca gelir). Yinelenen çağrı bir şey eklemez: işlenmiş düğüm işaretlidir, çip sayısı ve değerler kaptan
// okunur (md.js yeniden çizerse yalnız yeni düğümler işlenir). Çipler md.js'in blok düğümlerinin İÇİNE girer: .md kabının çocuk
// sayısı değişmez (mdCiz'in blok eşlemesi bozulmaz).
// Tanıyıcılar (saf; sunucu/posta/akilli.test.mjs ve akilli_ornekleri.json):
//   telefon   kitaplıksız. Önce maskelenir: IBAN, T.C. kimlik no, tarih, saat, IP, UUID, sipariş / fatura / takip no, tutar, sürüm,
//             koordinat. Sonra aday: + ya da 00 ile E.164 (8-15 hane; +90 tam 12 hane ve geçerli önek), 0 ile 11 hane ve geçerli TR
//             öneki (5xx, 850, 800, 82 sabit hat alan kodu), DE 01[5-7]…, ayraçlı 5xx xxx xx xx; bitişik 10 hane (ve ayraçlı sabit
//             hat) yalnız yakında tel / telefon / gsm / cep / whatsapp sözcüğü varsa.
//   e-posta   olağan adres; ssh / scp / sftp / rsync ardından gelen, ':' ile biten, git@ ve URL içindeki user@ hariç.
//   komut     .g-kod (kapanmış, katlanmamış, ≤ 2000 karakter): powershell|pwsh|ps1|cmd|bat → Windows; bash|sh|zsh|shell|console →
//             Linux / macOS; etiketsiz yalnız ≤ 5 satır ve istem ($ , PS>) ya da bilinen ilk sözcük varsa. Cihazlar 'maestro-ag'.
//   bağlantı  yalnız g-baglanti satırı ve paragrafta tek başına duran https adres ("Pencerede göster").
// Çip giriş kutusunu (#yazi) hazır sözle DOLDURUR, input olayı yollar, odaklar; GÖNDERMEZ. Kutuda yazı varsa silinmez: söz yeni
// satırda sona eklenir (aynı söz zaten varsa eklenmez). Söze balondan yalnız ayrıştırılmış değer girer: numara rakamlardan yeniden
// kurulur, adres izinli karakterlerle, komut denetim / çift yön / sıfır genişlik karakterleri atılarak ve çiti kıramayacak uzunlukta
// çitle, URL yalnız https. Telefon şemalı bağlantı açılmaz. Çip yazısı CSS'tedir (attr(data-etiket)): kopyalanan metne ve
// textContent'e girmez; erişilebilir ad aria-label. HTML yorumlanmaz: yalnız createElement / createTextNode / textContent.
const MASA = typeof document !== 'undefined' && !!document.documentElement && document.documentElement.dataset.masa === '1';

export const SINIR = { cip: 8, komutKarakter: 2000, etiketsizSatir: 5, bolum: 20000, cihaz: 32, cihazAd: 64 };

// ====================================================================================================== saf kısım (DOM yok)
// Denetim, çift yön, sıfır genişlik ve görünmez biçim karakterleri (Unicode etiket karakterleri dahil) söze girmez.
const GORUNMEZ = /[\u0000-\u0008\u000B\u000C\u000E-\u001F\u007F-\u009F\u00AD\u034F\u061C\u115F\u1160\u17B4\u17B5\u180B-\u180F\u200B-\u200F\u202A-\u202E\u2060-\u206F\u3164\uFE00-\uFE0F\uFEFF\uFFA0\uFFF9-\uFFFB\u{E0000}-\u{E007F}\u{E0100}-\u{E01EF}]/gu;
export function temizle(s, cokSatir) {                       // cokSatir: \n ve \t kalır (komut); değilse boşluğa döner
  const t = String(s == null ? '' : s).replace(/\r\n?|[\u2028\u2029]/g, '\n').replace(GORUNMEZ, '');
  return cokSatir ? t : t.replace(/[\n\t]+/g, ' ');
}

// ---- telefon
const TR_ALAN = new Set(('212 216 222 224 226 228 232 236 242 246 248 252 256 258 262 264 266 272 274 276 282 284 286 288 '
  + '312 318 322 324 326 328 332 338 342 344 346 348 352 354 356 358 362 364 366 368 370 372 374 376 378 380 382 384 386 388 '
  + '412 414 416 422 424 426 428 432 434 436 438 442 446 452 454 456 458 462 464 466 472 474 476 478 482 484 486 488').split(' '));
export function trGecerli(u) {                               // 0'sız 10 haneli TR numarası: GSM 5xx, 850, 800 ya da sabit hat alan kodu
  return /^\d{10}$/.test(u) && (u[0] === '5' || u.startsWith('850') || u.startsWith('800') || TR_ALAN.has(u.slice(0, 3)));
}
const trNo = (u) => ({ e164: '+90' + u, gosterim: '+90 ' + u.slice(0, 3) + ' ' + u.slice(3, 6) + ' ' + u.slice(6, 8) + ' ' + u.slice(8) });
const deNo = (u) => ({ e164: '+49' + u, gosterim: '+49 ' + u });

// Maskeler: her düzenli ifadenin SON grubu maskelenen parçadır ve eşleşmenin sonudur (önündeki sınır karakteri maskelenmez).
// Geri izleme kuralı (2026-12-14 dar tur): örtüşen sınıflarda yan yana sınırsız niceleyici ve iç içe belirsiz yıldız YOK; sözcük eki
// en çok 24 harf, boşluk en çok 8 karakter, boşluk dizileri araya bir simge girmeden yan yana gelmez. Süre girdiyle doğrusal.
const SB = String.raw`(?:^|[^\p{L}\p{N}])`;                 // sözcük başı
const BOS = String.raw`\s{0,8}`;
const NO = String.raw`(?:no\.?|numaras[ıi]\p{L}{0,8}|numara|nr\.?|kodu|id)(?![\p{L}])`;
const DEGER = String.raw`(#?(?=[\p{L}\p{N}]{0,40}\p{N})[\p{L}\p{N}]{1,40}(?:[ \u00a0\-\/.](?=[\p{L}\p{N}]{0,40}\p{N})[\p{L}\p{N}]{1,40}){0,8})`;
// GÜÇLÜ sözcükten sonra gelen rakamlı değer her zaman maskelenir; ZAYIF sözcük yalnız "no / numarası / kodu / id" ile ("Müşteri 0532…",
// "Rezervasyon: 0212…", "Kargo firması: 0850…" telefondur).
const GUCLU = String.raw`(?:sipari[şs]|fatura|takip|dekont|referans|order|invoice|tracking|pnr|poli[çc]e|barkod|imei|iban|vkn|tckn|mersis|sicil|plaka)`;
const ZAYIF = String.raw`(?:m[üu][şs]teri|abone|ba[şs]vuru|talep|bilet|ilan|i[şs]lem|dosya|[üu]r[üu]n|hesap|kimlik|vergi|s[öo]zle[şs]me|kay[ıi]t|protokol|evrak|belge|seri|ref|kargo|rezervasyon|t\.?\s?c\.?)`;
const SAYI = String.raw`[-+]?(?:\d{1,3}(?:[., \u00a0]\d{3}){1,6}|\d+)(?:[.,]\d{1,2})?`;
const ipv4 = (g) => g.split(/[/:]/)[0].split('.').every((x) => Number(x) <= 255);
const ipv6 = (g) => (g.match(/:/g) || []).length >= 2 && /[0-9a-f]{2}/i.test(g) && (g.includes('::') || g.split(':').length >= 4);
const ibanBoy = (g) => { const n = g.replace(/[^A-Za-z0-9]/g, '').length; return n >= 15 && n <= 34; };
const tcDegil = (g, s, bas) => !/(?:\+|(?:^|\D)00)\d{1,3}[ \u00a0\-]?$/.test(s.slice(Math.max(0, bas - 7), bas));   // +49 151… E.164'tür
const MASKELER = [
  ['iban', new RegExp(SB + String.raw`([A-Z]{2}[ ]?\d{2}(?:[ \u00a0]?[A-Z0-9]{4}){2,7}(?:[ \u00a0]?[A-Z0-9]{1,4})?)(?![\p{L}\p{N}])`, 'giu'), ibanBoy],
  ['uuid', /([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})/gi],
  ['ip', /(?:^|[^\d.])((?:\d{1,3}\.){3}\d{1,3}(?:\/\d{1,2}|:\d{1,5})?)(?!\d|\.\d)/g, ipv4],
  ['ip', new RegExp(String.raw`(?:^|[^\p{L}\p{N}:])((?:[0-9a-f]{0,4}:){2,7}[0-9a-f]{0,4})(?![\p{L}\p{N}:])`, 'giu'), ipv6],
  ['tarih', /(?:^|[^\d.\/-])(\d{1,2}[.\/-]\d{1,2}[.\/-](?:\d{4}|\d{2}))(?!\d|[.\/-]\d)/g],
  ['tarih', /(?:^|[^\d.\/-])(\d{4}[.\/-]\d{1,2}[.\/-]\d{1,2}(?:[T ]\d{1,2}:\d{2}(?::\d{2}(?:[.,]\d+)?)?(?:Z|[+-]\d{2}:?\d{2})?)?)(?!\d)/g],
  ['saat', /(?:^|[^\d:])(\d{1,2}:\d{2}(?::\d{2})?)(?![\d:])/g],
  ['saat', new RegExp(String.raw`(?:^|[^\p{L}])saat` + BOS + String.raw`(\d{1,2}[.:]\d{2})`, 'giu')],
  ['tc', new RegExp(String.raw`(?:^|[^\p{L}\p{N}+])([1-9]\d{10})(?!\p{N})`, 'gu'), tcDegil],
  ['siparis', new RegExp(SB + GUCLU + String.raw`\p{L}{0,24}(?:['’]\p{L}{0,24})?` + BOS + '(?:' + NO + BOS + String.raw`)?(?:[:#.]` + BOS + ')?' + DEGER, 'giu')],
  ['siparis', new RegExp(SB + ZAYIF + String.raw`\p{L}{0,24}` + BOS + NO + BOS + String.raw`(?:[:#.]` + BOS + ')?' + DEGER, 'giu')],
  ['siparis', new RegExp(String.raw`(?:^|[^\p{L}\p{N}&])(#\p{N}[\p{N}\-]{3,})`, 'gu')],
  ['tutar', new RegExp(String.raw`([₺$€£]\s?` + SAYI + ')', 'gu')],
  ['tutar', new RegExp(SB + String.raw`((?:TL|TRY|USD|EUR|GBP|CHF)\s?` + SAYI + ')', 'giu')],
  ['tutar', new RegExp(String.raw`(?:^|[^\p{N}.,])(` + SAYI + String.raw`\s?(?:[₺$€£]|(?:TL|TRY|USD|EUR|GBP|CHF|lira|euro|avro|dolar)(?![\p{L}])))`, 'giu')],
  ['surum', new RegExp(SB + String.raw`(v\d+(?:\.\d+)+(?:[-+][0-9A-Za-z.]+)?)`, 'giu')],
  ['surum', new RegExp(SB + String.raw`(?:s[üu]r[üu]m\p{L}{0,24}|versiyon\p{L}{0,24}|version|release|build|rev\.?)` + BOS + String.raw`(?:[:#]` + BOS + String.raw`)?(v?\d+(?:[.\-]\d+)*)`, 'giu')],
  ['surum', new RegExp(String.raw`(?:^|[^\p{L}\p{N}.])(\d{1,2}\.\d{1,3}\.\d{1,5}(?:\.\d{1,6})?)(?!\p{N}|\.\p{N})`, 'gu')],
  ['koordinat', /(?:^|[^\d.])([-+]?\d{1,3}\.\d{3,15}\s{0,8},\s{0,8}[-+]?\d{1,3}\.\d{3,15})/g],
  ['koordinat', /(\d{1,3}\s?°\s?\d{1,2}\s?['′]\s?(?:\d{1,2}(?:[.,]\d+)?\s?(?:["″]|'')\s?)?[NSEWKGDB]?)/gu],
];
export function maskeler(metin) {                            // [{tur, bas, son}] (konuma göre)
  const s = String(metin || '').replace(/İ/g, 'i'), l = [];   // "SİPARİŞ NO": İ büyük-küçük katlamasında i olmaz (uzunluk aynı)
  for (const [tur, re, sina] of MASKELER) {
    re.lastIndex = 0; let m;
    while ((m = re.exec(s))) {
      const g = m[m.length - 1], son = m.index + m[0].length, bas = son - (g ? g.length : 0);
      if (g && (!sina || sina(g, s, bas))) l.push({ tur, bas, son });
      if (!m[0].length) re.lastIndex++;
    }
  }
  return l.sort((a, b) => a.bas - b.bas || b.son - a.son);
}
const MASKE = '\u0001';
function maskele(s) {                                        // maskeli parçalar aynı uzunlukta MASKE karakteri olur (konumlar UTF-16, korunur)
  const d = s.split('');
  for (const k of maskeler(s)) for (let i = k.bas; i < k.son; i++) d[i] = MASKE;
  return d.join('');
}

// Aday: isteğe bağlı + / 00, sonra rakam grupları (ayraç: boşluk, nokta, tire; parantez yalnız (0), (3-4 hane)). Sınırlar elle denetlenir.
const TEL_ADAY = /(?:(?:\+|00)[ \u00a0]?)?(?:\((?:0|\d{3,4})\)|\d{1,6})(?:[ \u00a0\u202f\u2009.\-\u2010\u2011]?(?:\((?:0|\d{3,4})\)|\d{1,6})){0,9}/g;
const ONCE_RED = /[\p{L}\p{N}_@#/\\=&%~^|\u0001+*$€₺£]/u, SONRA_RED = /[\p{L}\p{N}_@/\\%\u0001]/u;
const TEL_SOZ = String.raw`(?:tel|telefon\p{L}*|gsm|cep|cebi\p{L}*|whatsapp\p{L}*)(?![\p{L}])`;
const TEL_SOZ_ONCE = new RegExp(String.raw`(?:^|[^\p{L}])` + TEL_SOZ, 'iu'), TEL_SOZ_SONRA = new RegExp(String.raw`^[\s(:\-–,]*` + TEL_SOZ, 'iu');
export function telCoz(ham) {                                // aday metni → {e164, gosterim, sozcuk?} | null
  let s = String(ham || '').trim(), arti = '';
  if (s[0] === '+') { arti = '+'; s = s.slice(1).trim(); } else if (s.startsWith('00')) { arti = '00'; s = s.slice(2).trim(); }
  const g = s.match(/\(\d+\)|\d+/g) || [], ayracli = /\D/.test(s);
  if (!g.length) return null;
  if (arti) {
    const i = g.indexOf('(0)'); if (i > 0) g.splice(i, 1);                 // +49 (0)151 …: ülke kodundan sonraki ulusal önek
    const h = g.join('').replace(/\D/g, '');
    if (arti === '00' && (!ayracli || h.length < 10)) return null;          // bitişik 00… sıra numarası olabilir
    if (h.startsWith('90')) { let u = h.slice(2); if (u.length === 11 && u[0] === '0') u = u.slice(1); return trGecerli(u) ? trNo(u) : null; }
    if (h.startsWith('49')) { let u = h.slice(2); if (u[0] === '0') u = u.slice(1); return /^[1-9]\d{5,12}$/.test(u) ? deNo(u) : null; }
    return /^[1-9]\d{7,14}$/.test(h) ? { e164: '+' + h, gosterim: '+' + h } : null;
  }
  const h = g.join('').replace(/\D/g, '');
  if (h[0] === '0') {
    if (h.length === 11 && trGecerli(h.slice(1))) return trNo(h.slice(1));
    return /^01[5-7]\d{8,9}$/.test(h) ? deNo(h.slice(1)) : null;          // DE cep: 015x / 016x / 017x
  }
  if (h.length !== 10 || !trGecerli(h)) return null;
  const duzen = g.map((x) => x.replace(/\D/g, '').length).join('-'), gruplu = ayracli && (duzen === '3-3-2-2' || duzen === '3-3-4');
  if (h[0] === '5' && gruplu) return trNo(h);                                // ayraçlı 5xx xxx xx xx
  return !ayracli || gruplu ? { ...trNo(h), sozcuk: true } : null;            // bitişik 10 hane / ayraçlı sabit hat: yalnız sözcükle
}
export function telBul(metin) {                              // [{tur:'tel', bas, son, e164, gosterim}]
  const s = String(metin || '');
  if (!/\d/.test(s)) return [];
  const m = maskele(s), l = [];
  TEL_ADAY.lastIndex = 0; let a;
  while ((a = TEL_ADAY.exec(m))) {
    const bas = a.index, son = bas + a[0].length, o1 = m[bas - 1] || '', o2 = m[bas - 2] || '', s1 = m[son] || '', s2 = m[son + 1] || '';
    if (o1 && (ONCE_RED.test(o1) || (/[.,\-]/.test(o1) && /[\p{L}\p{N}]/u.test(o2)))) continue;
    if (s1 && (SONRA_RED.test(s1) || (/[.,\-:]/.test(s1) && /[\p{L}\p{N}]/u.test(s2)))) continue;   // 10:30, 0532….pdf
    const t = telCoz(a[0]);
    if (!t) continue;
    if (t.sozcuk && !TEL_SOZ_ONCE.test(s.slice(Math.max(0, bas - 30), bas)) && !TEL_SOZ_SONRA.test(s.slice(son, son + 16))) continue;
    l.push({ tur: 'tel', bas, son, e164: t.e164, gosterim: t.gosterim });
  }
  return l;
}

// ---- e-posta
const EPOSTA = /[A-Za-z0-9._%+-]{1,64}@(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.){1,8}[A-Za-z]{2,24}/g;
const DOSYA = new Set(('png jpg jpeg gif svg webp ico bmp tif tiff heic avif js mjs cjs ts tsx jsx css scss less html htm json yaml yml toml ini '
  + 'lock log txt md py rb go rs java kt php sh ps1 bat cmd exe dll so zip tar gz tgz xz bz2 7z rar pdf doc docx xls xlsx ppt pptx csv '
  + 'mp3 mp4 wav mov avi mkv webm ogg woff woff2 ttf otf map wasm').split(' '));
// ssh / scp / … ardından mı: önek boşlukla biter; sondan geriye her sözcük ya kabuk komutuyla biter (önünde sözcük başı ya da ; & | ( ` $)
// ya da seçenek (-x), sayı ya da yol (/ . ~ :) sözcüğüdür. Düzenli ifade değil döngü: süre önekle doğrusal (iç içe yıldız yok).
const KABUK = ['ssh', 'scp', 'sftp', 'rsync', 'mosh', 'sshfs'];
export function kabukArdi(onek) {
  const s = String(onek || '');
  if (!/\s/.test(s.slice(-1))) return false;
  const l = s.split(/\s+/);
  for (let i = l.length - 1; i >= 0; i--) {
    const w = l[i], k = w.toLowerCase();
    if (!w) continue;
    if (KABUK.some((c) => k.endsWith(c) && (k.length === c.length || ';&|(`$'.includes(k[k.length - c.length - 1])))) return true;
    if (!(w[0] === '-' || /^\d+$/.test(w) || /[/.~:]/.test(w))) return false;
  }
  return false;
}
export function epostaBul(metin) {                           // [{tur:'eposta', bas, son, adres}]
  const s = String(metin || ''), l = [];
  if (!s.includes('@')) return l;
  EPOSTA.lastIndex = 0; let m;
  while ((m = EPOSTA.exec(s))) {
    const bas = m.index, son = bas + m[0].length, at = m[0].indexOf('@'), yerel = m[0].slice(0, at), alan = m[0].slice(at + 1).toLowerCase();
    const o = s[bas - 1] || '', s1 = s[son] || '', s2 = s[son + 1] || '';
    if (o && /[\p{L}\p{N}._%+\-@/\\]/u.test(o)) continue;                   // daha uzun bir dizinin parçası ya da yol
    if (s1 && (/[\p{L}\p{N}\-_@:/\\]/u.test(s1) || (s1 === '.' && /[\p{L}\p{N}]/u.test(s2)))) continue;   // ':' ile biten (scp, git@…:)
    if (/^\.|\.$|\.\./.test(yerel) || yerel.toLowerCase() === 'git') continue;
    if (DOSYA.has(alan.slice(alan.lastIndexOf('.') + 1))) continue;        // logo@2x.png
    let i = bas; while (i > 0 && bas - i < 200 && !/[\s<>"'([]/.test(s[i - 1])) i--;
    if (s.slice(i, bas).includes('://')) continue;                           // URL içindeki user@
    if (kabukArdi(s.slice(Math.max(s.lastIndexOf('\n', bas - 1) + 1, bas - 160), bas))) continue;   // ssh / scp / rsync ardından
    l.push({ tur: 'eposta', bas, son, adres: yerel + '@' + alan });
  }
  return l;
}
export function varliklar(metin) { return [...telBul(metin), ...epostaBul(metin)].sort((a, b) => a.bas - b.bas); }

// ---- komut bloğu
const WIN_DIL = new Set(['powershell', 'pwsh', 'ps1', 'cmd', 'bat']), UNIX_DIL = new Set(['bash', 'sh', 'zsh', 'shell', 'console']);
const UNIX_SOZ = new Set(('sudo systemctl journalctl apt apt-get dnf yum pacman brew ls cat grep chmod chown df du tail head ssh scp rsync uname '
  + 'crontab ufw service mkdir rm cp mv tar unzip kill pkill free top htop lsblk mount umount find which export source nano vim wget dig').split(' '));
const WIN_SOZ = new Set('winget choco scoop ipconfig netsh sc.exe reg dism sfc wsl tasklist taskkill robocopy wmic schtasks cls powershell pwsh'.split(' '));
const ORTAK_SOZ = new Set('git docker kubectl npm npx node python python3 pip pip3 ping curl code terraform gh az gcloud aws nslookup'.split(' '));
const PS_FIIL = new Set(('Get Set New Remove Add Start Stop Restart Test Invoke Import Export Enable Disable Install Uninstall Update Clear Copy Move '
  + 'Rename Out Write Read Select Where ForEach Sort Measure Format ConvertTo ConvertFrom Convert Resolve Wait Register Unregister Show Find '
  + 'Expand Compress Join Split Mount Dismount Suspend Resume Repair Reset Push Pop Enter Exit Grant Revoke Unblock Block Protect Unprotect '
  + 'Publish Save Send Receive Connect Disconnect Lock Unlock Checkpoint Restore Backup Optimize Request Sync Limit Group Compare Initialize '
  + 'Edit Open Close Search Undo Merge Deny Confirm Debug Trace Use Watch Approve Assert Complete Deploy Build').split(' '));
const psKomutu = (w) => { const m = /^([A-Z][A-Za-z]+)-[A-Z][A-Za-z0-9]+$/.exec(w); return !!m && PS_FIIL.has(m[1]); };
export function dilTemiz(dil) { const d = String(dil || '').trim().toLowerCase(); return /^[a-z0-9][a-z0-9+#._-]{0,19}$/.test(d) ? d : ''; }
export function komutDili(dil, metin) {                      // → {os: 'windows'|'unix'|'hepsi', dil} | null
  const d = String(dil || '').trim().toLowerCase();
  if (d) return WIN_DIL.has(d) ? { os: 'windows', dil: d } : UNIX_DIL.has(d) ? { os: 'unix', dil: d } : null;
  const satirlar = String(metin || '').replace(/\r\n?/g, '\n').trimEnd().split('\n');   // trimEnd: /\s+$/ uzun boşlukta ikinci derece
  if (!satirlar.some((x) => x.trim()) || satirlar.length > SINIR.etiketsizSatir) return null;
  for (const x of satirlar) {
    if (/^\s*PS(?: [A-Za-z]:\\[^>\n]*)?>\s?\S/.test(x) || /^\s*[A-Za-z]:\\[^>\n]*>\s?\S/.test(x)) return { os: 'windows', dil: '' };
    if (/^\s*\$ \S/.test(x) || /^\s*[\w.-]+@[\w.-]+:[^$\n]*\$ \S/.test(x)) return { os: 'unix', dil: '' };
  }
  const ilk = satirlar.find((x) => x.trim()).trim().split(/\s+/)[0], k = ilk.toLowerCase();
  if (UNIX_SOZ.has(k) || /^\.\/\S/.test(ilk)) return { os: 'unix', dil: '' };
  if (WIN_SOZ.has(k) || psKomutu(ilk)) return { os: 'windows', dil: '' };
  return ORTAK_SOZ.has(k) ? { os: 'hepsi', dil: '' } : null;
}
export function cit(kod, dil) {                              // içerikteki en uzun ters tırnak dizisinden uzun çit: blok çiti kıramaz
  const k = String(kod), en = Math.max(2, ...(k.match(/`+/g) || []).map((x) => x.length)), c = '`'.repeat(en + 1);
  return c + dilTemiz(dil) + '\n' + k + '\n' + c;
}

// ---- hazır sözler (tasarım 2.7; birebir). Geçersiz değer → '' (kutuya bir şey konmaz).
export function hazirSoz(tur, deger, ek) {
  const d = temizle(deger, tur === 'komut');
  if (tur === 'tel') return /^\+[1-9][0-9 ]{6,20}$/.test(d) ? d + ' numarasına WhatsApp yaz: ' : '';
  if (tur === 'eposta') return /^[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9.-]{3,253}$/.test(d) ? d + ' adresine e-posta yaz: ' : '';
  if (tur === 'bag') return /^https:\/\/[^\s<>"'`\\]{1,1990}$/i.test(d) ? 'Bunu pencerede göster: ' + d : '';
  if (tur === 'komut') {
    const kod = d.trimEnd(), ad = temizle(ek && ek.ad, false).replace(/\s+/g, ' ').trim().slice(0, SINIR.cihazAd);
    if (!kod.trim() || kod.length > SINIR.komutKarakter || !ad) return '';
    return 'Bu komutu ' + ad + ' üzerinde çalıştır:\n' + cit(kod, ek && ek.dil);
  }
  return '';
}

// ---- cihazlar ('maestro-ag' → ag_liste; yeni uç yok)
let AG = null;                                               // null: liste henüz gelmedi
const SISTEM = { windows: 'Windows', linux: 'Linux', darwin: 'macOS' };
function cihazCoz(a) {
  if (!a || typeof a !== 'object' || a.durum === 'iptal') return null;
  const b = a.bilgi && typeof a.bilgi === 'object' ? a.bilgi : {}, sistem = SISTEM[b.os];
  if (!sistem || b.android || /^tv-/.test(String(a.surum || ''))) return null;   // televizyon / Android ajanı komut çalıştırmaz
  const id = typeof a.id === 'string' && /^aj_[0-9a-f]{12}$/.test(a.id) ? a.id : '';
  const ad = temizle(typeof a.ad === 'string' && a.ad.trim() ? a.ad : id, false).replace(/\s+/g, ' ').trim().slice(0, SINIR.cihazAd);
  return ad ? { id, ad, sistem, os: b.os === 'windows' ? 'windows' : 'unix', cevrimici: a.cevrimici === true, varsayilan: a.varsayilan === true } : null;
}
export function cihazlar(os) {                               // os: windows | unix | hepsi → [{id, ad, sistem, os, cevrimici, varsayilan}]
  const l = (AG || []).filter((c) => os === 'hepsi' || c.os === os), say = new Map(), k = (c) => c.ad.toLocaleLowerCase('tr');
  for (const c of l) say.set(k(c), (say.get(k(c)) || 0) + 1);
  return l.map((c) => ({ ...c, ad: say.get(k(c)) > 1 && c.id ? c.ad + ' (' + c.id + ')' : c.ad }))
    .sort((a, b) => (b.varsayilan - a.varsayilan) || (b.cevrimici - a.cevrimici) || a.ad.localeCompare(b.ad, 'tr'));
}
function agAl(o) { if (o && o.t === 'ag_liste') AG = (Array.isArray(o.ajanlar) ? o.ajanlar : []).map(cihazCoz).filter(Boolean).slice(0, 64); }

// ====================================================================================================== giriş kutusu
export function kutuyaKoy(soz) {                             // doldurur, input yollar, odaklar; GÖNDERMEZ. Kutudaki yazı silinmez.
  const yazi = soz && typeof document !== 'undefined' && document.getElementById ? document.getElementById('yazi') : null;
  if (!yazi) return false;
  const eski = String(yazi.value || '');
  if (!eski.includes(soz)) yazi.value = eski.trim() ? eski.trimEnd() + '\n' + soz : soz;
  try { yazi.dispatchEvent(new Event('input', { bubbles: true })); } catch (e) { /* olay yoksa yalnız değer */ }
  try { yazi.focus(); const n = yazi.value.length; yazi.setSelectionRange(n, n); } catch (e) { /* odak yoksa da değer kutuda */ }
  return true;
}

// ====================================================================================================== DOM
const ad = (d) => String((d && d.tagName) || '').toUpperCase();
const sinifta = (d, s) => !!(d && d.classList && d.classList.contains(s));
const cocuklar = (d) => Array.from((d && d.childNodes) || []);
function bul(kok, f) { for (const c of cocuklar(kok)) if (c.nodeType === 1) { if (f(c)) return c; const x = bul(c, f); if (x) return x; } return null; }
function her(kok, f) { for (const c of cocuklar(kok)) if (c.nodeType === 1) { f(c); her(c, f); } }
const ATLA = new Set(['CODE', 'PRE', 'A', 'BUTTON', 'SCRIPT', 'STYLE', 'TEXTAREA', 'INPUT', 'SELECT', 'OPTION', 'SVG', 'MATH', 'IMG', 'VIDEO',
  'AUDIO', 'IFRAME', 'CANVAS', 'TEMPLATE', 'KBD', 'SAMP']);
const BLOK = new Set(['P', 'LI', 'TD', 'TH', 'H1', 'H2', 'H3', 'H4', 'H5', 'H6', 'DT', 'DD', 'BLOCKQUOTE', 'DIV', 'FIGCAPTION', 'FIGURE', 'SUMMARY',
  'DETAILS', 'UL', 'OL', 'TABLE', 'TR', 'SECTION', 'HR', 'BR']);
const bizim = (d) => sinifta(d, 'ak-varlik') || sinifta(d, 'ak-menu') || sinifta(d, 'ak-pencere-satir') || !!(d.dataset && d.dataset.ak);

function topla(kap) {                                        // metin bölümleri (blok başına; atlanan öğe sınır olur), kod blokları, bağlantılar
  const t = { bolumler: [], kodlar: [], baglar: [] };
  let sira = 0, b = null;
  const yeni = () => { b = { metin: '', parca: [], sira: sira++ }; t.bolumler.push(b); };
  const sinir = () => { if (b.metin && !b.metin.endsWith(MASKE)) b.metin += MASKE; };
  const gez = (d) => {
    for (const c of cocuklar(d)) {
      if (c.nodeType === 3) { const v = String(c.data == null ? '' : c.data); b.parca.push({ dugum: c, bas: b.metin.length, uzun: v.length }); b.metin += v; continue; }
      if (c.nodeType !== 1) continue;
      const a = ad(c);
      if (sinifta(c, 'g-kod')) { t.kodlar.push({ k: c, sira: sira++ }); yeni(); continue; }   // kod bloğu içi metin taranmaz
      if (bizim(c)) { sinir(); continue; }
      if (a === 'A') { t.baglar.push({ a: c, sira: sira++ }); sinir(); continue; }
      if (ATLA.has(a)) { sinir(); continue; }
      const blok = BLOK.has(a);
      if (blok) yeni();
      gez(c);
      if (blok) yeni();
    }
  };
  yeni(); gez(kap);
  return t;
}
function kodBlogu(k) {                                       // .g-kod → {os, dil, kod} | null (akan, katlı ya da uzun blok yok)
  if (sinifta(k, 'akan') || sinifta(k, 'katli') || bul(k, (d) => sinifta(d, 'g-kod-katla'))) return null;
  const pre = bul(k, (d) => ad(d) === 'PRE');
  if (!pre) return null;
  const kod = temizle(pre.textContent, true).trimEnd(), dil = String((pre.dataset && pre.dataset.dil) || '');
  if (!kod.trim() || kod.length > SINIR.komutKarakter) return null;
  const kd = komutDili(dil, kod);
  return kd ? { os: kd.os, dil: dilTemiz(dil), kod } : null;
}
function bagAdresi(a) {                                      // yalnız g-baglanti satırı ya da paragrafta tek başına duran https adres
  if (a.dataset && a.dataset.akIslendi) return '';
  const h = String((a.getAttribute && a.getAttribute('href')) || '');
  if (!/^https:\/\//i.test(h) || !hazirSoz('bag', h)) return '';
  if (sinifta(a, 'g-baglanti')) return h;
  const ust = a.parentNode;
  if (!ust || !['P', 'LI'].includes(ad(ust)) || a.className || String(a.textContent || '').trim() !== h) return '';
  return cocuklar(ust).every((c) => c === a || (c.nodeType === 3 && !String(c.data || '').trim())) ? h : '';
}

function dugme(tur, deger, etiket, aciklama, soz) {          // yazısız düğme: görünen ad CSS'te (attr(data-etiket)), erişilebilir ad aria-label
  const b = document.createElement('button');
  b.type = 'button'; b.className = 'ak-cip ak-' + tur;
  b.dataset.ak = tur; b.dataset.deger = deger; b.dataset.etiket = etiket;
  b.setAttribute('aria-label', aciklama); b.title = aciklama + ' · giriş kutusuna koyar, göndermez';
  b.addEventListener('click', (e) => { if (e && e.preventDefault) e.preventDefault(); kutuyaKoy(soz()); });
  return b;
}
function sar(p, l) {                                         // bir metin düğümündeki varlıklar: [önce][span.ak-varlik(metin + çip)][sonra]
  const t = p.dugum, ust = t.parentNode, v = String(t.data == null ? '' : t.data), yeni = [];
  if (!ust) return 0;
  let i = 0, n = 0;
  for (const a of l.sort((x, y) => x.bas - y.bas)) {
    const b = a.bas - p.bas, s = a.son - p.bas;
    if (b < i) continue;
    if (b > i) yeni.push(document.createTextNode(v.slice(i, b)));
    const k = document.createElement('span'); k.className = 'ak-varlik'; k.dataset.tur = a.tur;
    k.append(document.createTextNode(v.slice(b, s)), a.tur === 'tel'
      ? dugme('tel', a.e164, 'WhatsApp', a.gosterim + ' numarasına WhatsApp yaz', () => hazirSoz('tel', a.gosterim))
      : dugme('eposta', a.adres.toLowerCase(), 'E-posta', a.adres + ' adresine e-posta yaz', () => hazirSoz('eposta', a.adres)));
    yeni.push(k); i = s; n++;
  }
  if (!n) return 0;
  if (i < v.length) yeni.push(document.createTextNode(v.slice(i)));
  for (const x of yeni) ust.insertBefore(x, t);
  ust.removeChild(t);
  return n;
}
const OS_AD = { windows: 'Windows', unix: 'Linux ya da macOS', hepsi: 'Windows, Linux ya da macOS' };
let menuNo = 0;
function komutCipi(a) {                                      // başlık şeridine "Şurada çalıştır…"; cihaz menüsü tıklanınca pre'nin önüne
  const k = a.k, yer = bul(k, (d) => sinifta(d, 'g-kod-dugmeler')), ust = bul(k, (d) => sinifta(d, 'g-kod-ust')), pre = bul(k, (d) => ad(d) === 'PRE');
  const t = document.createElement('button');
  t.type = 'button'; t.className = 'g-kod-dugme ak-calistir';
  t.dataset.ak = 'komut'; t.dataset.deger = ''; t.dataset.etiket = 'Şurada çalıştır…';
  t.setAttribute('aria-label', 'Bu komutu bir cihazda çalıştır: cihaz seç'); t.setAttribute('aria-expanded', 'false');
  t.title = 'Cihaz seçin; komut giriş kutusuna konur, gönderilmez';
  let menu = null;
  const kapat = (odak) => { if (!menu) return; menu.hidden = true; t.setAttribute('aria-expanded', 'false'); if (odak) t.focus(); };
  const esc = (e) => { if (e && e.key === 'Escape' && menu && !menu.hidden) { if (e.preventDefault) e.preventDefault(); kapat(true); } };
  t.addEventListener('click', () => {
    if (menu && !menu.hidden) return kapat(false);
    if (!menu) {
      menu = document.createElement('div'); menu.className = 'ak-menu'; menu.id = 'akMenu' + (++menuNo); menu.hidden = true;
      menu.setAttribute('role', 'group'); menu.setAttribute('aria-label', 'Komutun çalışacağı cihaz');
      menu.addEventListener('keydown', esc); t.setAttribute('aria-controls', menu.id);
      k.insertBefore(menu, pre && pre.parentNode === k ? pre : null);
    }
    menuDoldur(menu, a, kapat);
    menu.hidden = false; t.setAttribute('aria-expanded', 'true');
    const ilk = bul(menu, (d) => ad(d) === 'BUTTON' && !d.disabled);
    if (ilk) ilk.focus();
  });
  t.addEventListener('keydown', esc);
  if (yer) yer.insertBefore(t, yer.firstChild || null); else if (ust) ust.append(t); else k.insertBefore(t, pre && pre.parentNode === k ? pre : null);
  k.dataset.akIslendi = '1';
  return true;
}
function menuDoldur(menu, a, kapat) {
  const l = cihazlar(a.os).slice(0, SINIR.cihaz), ogeler = [];
  if (!l.length) {
    const p = document.createElement('p'); p.className = 'ak-menu-not';
    p.dataset.etiket = AG === null ? 'Cihaz listesi henüz gelmedi.' : 'Listede uygun cihaz yok (' + OS_AD[a.os] + ').';
    p.setAttribute('role', 'note'); p.setAttribute('aria-label', p.dataset.etiket); ogeler.push(p);
  }
  for (const c of l) {
    const b = document.createElement('button');
    b.type = 'button'; b.className = 'ak-cihaz'; b.dataset.cihaz = c.id || c.ad;
    b.dataset.etiket = c.ad + (a.os === 'hepsi' ? ' · ' + c.sistem : '') + (c.cevrimici ? '' : ' · çevrimdışı');
    if (c.cevrimici) {
      b.setAttribute('aria-label', 'Bu komutu ' + c.ad + ' üzerinde çalıştır (giriş kutusuna koyar, göndermez)');
      b.addEventListener('click', () => { kutuyaKoy(hazirSoz('komut', a.kod, { ad: c.ad, dil: a.dil })); kapat(false); });
    } else { b.disabled = true; b.setAttribute('aria-label', c.ad + ': çevrimdışı, seçilemez'); }
    ogeler.push(b);
  }
  menu.replaceChildren(...ogeler);
}

const STIL = `
.md .ak-varlik[data-tur=tel]{white-space:nowrap}
.md .ak-cip{display:inline-block;margin:0 0 0 .35em;padding:0 .55em;height:1.6em;line-height:1.5em;vertical-align:.08em;border:1px solid var(--g-cizgi,rgba(238,241,251,.10));border-radius:var(--r-1,8px);background:var(--g-zemin);color:var(--g-metin-2);font:600 .72em/1.5 var(--yazi-ust,system-ui,sans-serif);letter-spacing:.02em;white-space:nowrap;cursor:pointer;user-select:none;-webkit-user-select:none;transition:color .15s,border-color .15s,background .15s}
.md .ak-cip::before,.md .ak-calistir::before,.md .ak-cihaz::before,.md .ak-menu-not::before{content:attr(data-etiket)}
.md .ak-cip:hover{color:var(--g-vurgu,#00D4FF);border-color:currentColor;background:var(--g-zemin-2,#151936)}
.md .ak-cip:focus-visible,.md .ak-cihaz:focus-visible{outline:2px solid var(--g-vurgu,#00D4FF);outline-offset:1px}
.md .ak-calistir{white-space:nowrap;user-select:none;-webkit-user-select:none}
.md .ak-menu{display:flex;flex-wrap:wrap;align-items:center;gap:6px;padding:8px 10px;border-bottom:1px solid var(--g-cizgi,rgba(238,241,251,.10));
  background:var(--g-zemin-2,#151936);user-select:none;-webkit-user-select:none}
.md .ak-menu[hidden]{display:none}
.md .ak-cihaz{min-height:var(--dokunma,40px);padding:0 12px;border:1px solid var(--g-cizgi,rgba(238,241,251,.10));border-radius:8px;background:var(--g-zemin,#0E1124);color:var(--g-metin,#EEF1FB);font:inherit;font-size:.86em;white-space:nowrap;cursor:pointer}
.md .ak-cihaz:hover{border-color:var(--g-vurgu,#00D4FF)}
.md .ak-cihaz:disabled{opacity:.45;cursor:default;border-style:dashed}
.md .ak-menu-not{margin:0;font-size:.84em;color:var(--g-metin-3,#7A829E)}
.md .ak-pencere-satir{display:flex;justify-content:flex-end;padding:0 14px 8px;margin-top:-4px;user-select:none;-webkit-user-select:none}
.md .ak-pencere-satir+.g-baglanti{border-top:1px solid var(--g-cizgi,rgba(238,241,251,.10))}
@media (pointer:coarse){.md .ak-cip{min-height:var(--dokunma,40px);min-width:var(--dokunma,40px);height:auto;padding:0 .8em}.md .ak-cihaz{min-height:40px}}
@media (max-width:520px){.md .ak-menu{padding:8px}.md .ak-cihaz{flex:1 1 auto}}
@media (prefers-reduced-motion:reduce){.md .ak-cip{transition:none}}
`;
let stilVar = false;
function stilEkle() {                                        // ilk çipte bir kez (olay gelmeden sayfaya hiçbir şey eklenmez)
  if (stilVar || MASA || !document.head) return;
  stilVar = true;
  const s = document.createElement('style'); s.textContent = STIL; document.head.append(s);
}

// Kap içinde (code, pre, a, button, .g-kod içi metin dışında) tanıyıcıları uygular; eklenen çip sayısını döner. Balon başına en çok
// SINIR.cip çip (öncelik belge sırasıyla telefon, e-posta, komut; bağlantı kalan paydan). Aynı değer bir kez.
export function uygula(kap) {
  if (MASA || !kap || kap.nodeType !== 1 || typeof document === 'undefined') return 0;
  const gorulen = new Set();
  let onceki = 0;
  her(kap, (d) => { if (ad(d) === 'BUTTON' && d.dataset && d.dataset.ak) { onceki++; gorulen.add(d.dataset.ak + ':' + String(d.dataset.deger || '').toLowerCase()); } });
  const pay = SINIR.cip - onceki;
  if (pay <= 0) return 0;
  const t = topla(kap), aday = [];
  for (const b of t.bolumler) {
    if (!b.metin || b.metin.length > SINIR.bolum || !/[\d@]/.test(b.metin)) continue;
    for (const v of varliklar(b.metin)) { const p = b.parca.find((x) => x.bas <= v.bas && v.son <= x.bas + x.uzun); if (p) aday.push({ ...v, p, sira: b.sira }); }   // birden çok düğüme yayılan eşleşme sarılmaz
  }
  for (const k of t.kodlar) { if (!(k.k.dataset && k.k.dataset.akIslendi)) { const b = kodBlogu(k.k); if (b) aday.push({ tur: 'komut', ...b, k: k.k, sira: k.sira, bas: 0 }); } }
  aday.sort((x, y) => x.sira - y.sira || x.bas - y.bas);
  const secilen = [];
  for (const a of aday) {
    if (secilen.length >= pay) break;
    const deger = a.tur === 'tel' ? a.e164 : a.tur === 'eposta' ? a.adres.toLowerCase() : '';
    if (deger) { if (gorulen.has(a.tur + ':' + deger.toLowerCase())) continue; gorulen.add(a.tur + ':' + deger.toLowerCase()); }
    secilen.push(a);
  }
  let n = 0;
  const dugumler = new Map();
  for (const a of secilen) if (a.p) { if (!dugumler.has(a.p)) dugumler.set(a.p, []); dugumler.get(a.p).push(a); }
  for (const [p, l] of dugumler) n += sar(p, l);
  for (const a of secilen) if (a.tur === 'komut' && komutCipi(a)) n++;
  for (const { a } of t.baglar) {
    if (n >= pay) break;
    const h = bagAdresi(a);
    if (!h || gorulen.has('bag:' + h.toLowerCase()) || !a.parentNode) continue;
    gorulen.add('bag:' + h.toLowerCase());
    const c = dugme('bag', h, 'Pencerede göster', 'Bu bağlantıyı pencerede göster', () => hazirSoz('bag', h));
    if (sinifta(a, 'g-baglanti')) { const s = document.createElement('div'); s.className = 'ak-pencere-satir'; s.append(c); a.parentNode.insertBefore(s, a.nextSibling); }
    else a.parentNode.insertBefore(c, a.nextSibling);
    a.dataset.akIslendi = '1'; n++;
  }
  if (n) stilEkle();
  return n;
}

if (!MASA && typeof window !== 'undefined' && typeof window.addEventListener === 'function') {
  window.addEventListener('maestro-balon', (e) => { const d = (e && e.detail) || {}; if (d.md) { try { uygula(d.md); } catch (h) { console.warn('akıllı eylem:', h); } } });
  window.addEventListener('maestro-ag', (e) => { try { agAl(e && e.detail); } catch (h) { /* bozuk liste: eldeki kalır */ } });
}
