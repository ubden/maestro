// akilli.test.mjs — akıllı eylemler (etkileşimli sohbet 2. aşama, paket 2C; 2026-12-14): static/akilli.js.
//   tablo      akilli_ornekleri.json: telefon / e-posta / komut dili, pozitif ve negatif (yanlış pozitif 0), maskeler
//   DOM        balon md.js mdCiz ile çizilir, 'maestro-balon' ile işlenir: code / pre / a / button / .g-kod içi atlanır; yinelenen
//              çağrıda değişmez; balon başına en çok 8 çip; aynı değer bir kez; bağlantı kalan paydan; kopyalanan metinde çip yazısı yok
//   eylem      hazır söz dizgileri birebir; çip kutuyu doldurur, input yollar, odaklar, GÖNDERMEZ; kutudaki yazı silinmez; cihaz menüsü
//              ('maestro-ag'); çit kırma; denetim / çift yön / sıfır genişlik karakterleri atılır
//   kapalılık  masada hiçbir şey; olay yayılmadan DOM değişmez; olay yalnız konsol.js'te yayılır (Engine sohbeti, Kütüphane, @görev
//              kartı yaymaz); kaynakta innerHTML ve ağ çağrısı yok
// Çalıştırma: node --test sunucu/posta/akilli.test.mjs
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, readdirSync } from 'node:fs';
import { spawnSync } from 'node:child_process';

const KOK = new URL('../pi/panel/static/', import.meta.url);
const oku = (ad) => readFileSync(new URL(ad, KOK), 'utf8');
const yorumsuz = (s) => s.replace(/\/\*[\s\S]*?\*\//g, '').replace(/(^|[^:'"`\\])\/\/[^\n]*/g, '$1');
const ORNEK = JSON.parse(readFileSync(new URL('./akilli_ornekleri.json', import.meta.url), 'utf8'));

// ---------------------------------------------------------------------------------------------------- sahte DOM
class Dugum extends EventTarget {
  constructor(ad, metin) {
    super();
    this.nodeType = ad === '#text' ? 3 : 1; this.tagName = ad === '#text' ? '#text' : String(ad).toUpperCase();
    this.childNodes = []; this.parentNode = null; this._oz = {}; this.dataset = {}; this.style = { setProperty() {} }; this.className = '';
    if (ad === '#text') this._metin = String(metin);
    const d = this;
    this.classList = { add: (...s) => { d.className = [...new Set([...d.className.split(' ').filter(Boolean), ...s])].join(' '); },
      remove: (...s) => { d.className = d.className.split(' ').filter((x) => x && !s.includes(x)).join(' '); },
      contains: (s) => d.className.split(' ').includes(s), toggle: (s, v) => { (v ?? !d.classList.contains(s)) ? d.classList.add(s) : d.classList.remove(s); } };
  }
  get data() { return this._metin; } set data(v) { this._metin = String(v); }
  get children() { return this.childNodes.filter((c) => c.nodeType === 1); }
  get firstChild() { return this.childNodes[0] || null; }
  get lastElementChild() { const c = this.children; return c[c.length - 1] || null; }
  get nextSibling() { const p = this.parentNode; if (!p) return null; return p.childNodes[p.childNodes.indexOf(this) + 1] || null; }
  get textContent() { return this.nodeType === 3 ? this._metin : this.childNodes.map((c) => c.textContent).join(''); }
  set textContent(v) { for (const c of this.childNodes) c.parentNode = null; this.childNodes = v === '' || v == null ? [] : [Object.assign(new Dugum('#text', v), { parentNode: this })]; }
  set innerHTML(v) { throw new Error('innerHTML kullanıldı: ' + v); }
  get href() { return this._oz.href ?? ''; } set href(v) { this._oz.href = String(v); }
  get id() { return this._oz.id ?? ''; } set id(v) { this._oz.id = String(v); }
  append(...l) { for (let n of l) { if (typeof n === 'string') n = new Dugum('#text', n); if (n.parentNode) n.remove(); n.parentNode = this; this.childNodes.push(n); } }
  appendChild(n) { this.append(n); return n; }
  insertBefore(n, ref) {
    if (ref == null) { this.append(n); return n; }
    const i = this.childNodes.indexOf(ref); assert.ok(i >= 0, 'insertBefore: ref çocuk değil');
    if (n.parentNode) n.remove();
    n.parentNode = this; this.childNodes.splice(this.childNodes.indexOf(ref), 0, n); return n;
  }
  removeChild(c) { assert.equal(c.parentNode, this, 'removeChild: çocuk değil'); c.remove(); return c; }
  remove() { const p = this.parentNode; if (p) { p.childNodes = p.childNodes.filter((c) => c !== this); this.parentNode = null; } }
  replaceChildren(...l) { this.textContent = ''; this.append(...l); }
  replaceChild(yeni, eski) { const i = this.childNodes.indexOf(eski); assert.ok(i >= 0); if (yeni.parentNode) yeni.remove(); eski.parentNode = null; yeni.parentNode = this; this.childNodes[i] = yeni; }
  setAttribute(a, v) { this._oz[a] = String(v); } getAttribute(a) { return this._oz[a] ?? null; } removeAttribute(a) { delete this._oz[a]; } hasAttribute(a) { return a in this._oz; }
  focus() { BELGE.activeElement = this; }
  querySelectorAll(s) { const l = []; const gez = (d) => { for (const c of d.children) { if (s === '*' || c.tagName === s.toUpperCase() || (s[0] === '.' && c.classList.contains(s.slice(1)))) l.push(c); gez(c); } }; gez(this); return l; }
}
let BELGE;
function belgeKur(masa = false) {
  const body = new Dugum('body'), head = new Dugum('head');
  const bulId = (d, id) => { for (const c of d.children) { if (c.id === id) return c; const x = bulId(c, id); if (x) return x; } return null; };
  BELGE = { documentElement: { dataset: masa ? { masa: '1' } : {} }, head, body, activeElement: null,
    createElement: (ad) => new Dugum(ad), createElementNS: (_, ad) => new Dugum(ad), createTextNode: (m) => new Dugum('#text', m),
    getElementById: (id) => bulId(body, id), addEventListener() {}, removeEventListener() {} };
  globalThis.document = BELGE;
  globalThis.window = new EventTarget();
  return BELGE;
}
const AG_CAGRI = [];
globalThis.fetch = (...a) => { AG_CAGRI.push(['fetch', a]); return Promise.reject(new Error('ağ yok')); };
globalThis.WebSocket = class { constructor(...a) { AG_CAGRI.push(['WebSocket', a]); } };
globalThis.XMLHttpRequest = class { constructor() { AG_CAGRI.push(['XMLHttpRequest']); } };

belgeKur(false);
const MD = await import('../pi/panel/static/md.js');
MD.vurgulayiciAyarla(async () => null);                     // vurgu kitaplığı yüklenmez (md_kod.test.mjs ayrıca sınar)
const A = await import('../pi/panel/static/akilli.js');
const ANA_PENCERE = window;

// sayfa: giriş formu (#giris), kutu (#yazi), sohbet akışı
const GONDERIM = [], GIRDI = [];
const form = new Dugum('form'); form.id = 'giris';
form.requestSubmit = () => GONDERIM.push('requestSubmit'); form.submit = () => GONDERIM.push('submit');
form.addEventListener('submit', () => GONDERIM.push('submit-olayi'));
const yazi = new Dugum('textarea'); yazi.id = 'yazi'; yazi.value = ''; yazi.setSelectionRange = (a, b) => { yazi._secim = [a, b]; };
yazi.addEventListener('input', () => GIRDI.push(yazi.value));
yazi.addEventListener('keydown', (e) => GONDERIM.push('keydown:' + e.key));
form.append(yazi);
const akis = new Dugum('div'); akis.id = 'akis';
BELGE.body.append(akis, form);

const yay = (ad, detail) => window.dispatchEvent(new CustomEvent(ad, { detail }));
const tikla = (d) => d.dispatchEvent(new Event('click'));
const tus = (d, key) => { const e = new Event('keydown'); Object.defineProperty(e, 'key', { value: key }); d.dispatchEvent(e); };
const hepsi = (kok) => [kok, ...kok.querySelectorAll('*')];
const sinifli = (kok, s) => hepsi(kok).filter((d) => d.nodeType === 1 && d.classList.contains(s));
const cipler = (kok) => hepsi(kok).filter((d) => d.tagName === 'BUTTON' && d.dataset.ak);
function balon(metin, yayma = false) {                       // konsolun yanıt balonu: div.msj.o > div.md (mdCiz)
  const b = new Dugum('div'); b.className = 'msj o'; const md = new Dugum('div'); md.className = 'md'; b.append(md); akis.append(b);
  MD.mdCiz(md, metin);
  if (!yayma) yay('maestro-balon', { balon: b, md });
  return md;
}
function serilestir(d) {
  if (d.nodeType === 3) return JSON.stringify(d.data);
  return '<' + d.tagName + ' c=' + JSON.stringify(d.className) + ' d=' + JSON.stringify(d.dataset) + ' o=' + JSON.stringify(d._oz)
    + (d.hidden ? ' gizli' : '') + (d.disabled ? ' kapali' : '') + '>' + d.childNodes.map(serilestir).join('') + '</' + d.tagName + '>';
}
const kutuSifirla = (v = '') => { yazi.value = v; GIRDI.length = 0; BELGE.activeElement = null; };
const tekrarsiz = (l) => [...new Set(l)];

// ---------------------------------------------------------------------------------------------------- örnek tablosu (saf)
test('örnek tablosu: en az 60 pozitif ve 60 negatif örnek; her sınıf var', () => {
  const poz = ORNEK.telefon.pozitif.length + ORNEK.eposta.pozitif.length + ORNEK.komut.pozitif.length;
  const neg = ORNEK.telefon.negatif.length + ORNEK.eposta.negatif.length + ORNEK.komut.negatif.length;
  assert.ok(poz >= 60, 'pozitif ' + poz); assert.ok(neg >= 60, 'negatif ' + neg);
  assert.ok(ORNEK.telefon.pozitif.length >= 60 && ORNEK.telefon.negatif.length >= 60, 'telefon tek başına da 60 / 60');
  const nedenler = new Set(ORNEK.telefon.negatif.map((x) => x.neden));
  for (const n of ['iban', 'tc', 'tarih', 'saat', 'ip', 'uuid', 'siparis', 'fatura', 'takip', 'tutar', 'surum', 'koordinat', 'kisa', 'uzun']) assert.ok(nedenler.has(n), 'negatif sınıfı: ' + n);
});

test('telefon: bütün pozitif örnekler birebir (normalleştirilmiş E.164)', () => {
  const hata = [];
  for (const o of ORNEK.telefon.pozitif) { const l = A.telBul(o.metin).map((x) => x.e164); if (JSON.stringify(l) !== JSON.stringify(o.beklenen)) hata.push(o.metin + ' → ' + JSON.stringify(l)); }
  assert.deepEqual(hata, []);
});

test('telefon: bütün negatif örnekler eşleşmez (yanlış pozitif 0)', () => {
  const hata = ORNEK.telefon.negatif.filter((o) => A.telBul(o.metin).length).map((o) => o.neden + ': ' + o.metin + ' → ' + A.telBul(o.metin).map((x) => x.e164));
  assert.deepEqual(hata, []);
});

test('telefon: gösterim ve sözcük koşulu', () => {
  assert.deepEqual(A.telBul('Ara: 0532 123 45 67').map((x) => [x.gosterim, x.bas, x.son]), [['+90 532 123 45 67', 5, 19]]);
  assert.equal(A.telBul('+49 (0)151 12345678')[0].gosterim, '+49 15112345678');
  assert.equal(A.telBul('+1 415 555 2671')[0].gosterim, '+14155552671');
  assert.equal(A.telCoz('5321234567').sozcuk, true, 'bitişik 10 hane yalnız sözcükle');
  assert.equal(A.telCoz('532 123 45 67').sozcuk, undefined, 'ayraçlı 5xx sözcüksüz');
  assert.equal(A.telBul('Bu, uzun bir cümlenin ortasında geçen ve telefonla ilgisi otuz karakterden uzak 5321234567').length, 0, 'sözcük 30 karakterden uzakta');
  for (const k of ['212', '216', '312', '232', '488', '850', '800', '532', '505']) assert.ok(A.trGecerli(k + '1234567'), k);
  for (const k of ['111', '213', '400', '900', '600', '999']) assert.ok(!A.trGecerli(k + '1234567'), k);
});

test('maskeler: her tür tanınır (önce maskelenir, sonra aranır)', () => {
  const tur = (s, parca) => { const b = s.indexOf(parca), e = b + parca.length; return A.maskeler(s).filter((m) => m.bas <= b && e <= m.son).map((m) => m.tur); };
  for (const [s, parca, t] of [
    ['IBAN TR33 0006 1005 1978 6457 8413 26', 'TR33 0006 1005 1978 6457 8413 26', 'iban'], ['x DE89370400440532013000 y', 'DE89370400440532013000', 'iban'],
    ['T.C. 12345678901', '12345678901', 'tc'], ['14.12.2026', '14.12.2026', 'tarih'], ['2026-12-14T10:30:00Z', '2026-12-14T10:30:00Z', 'tarih'],
    ['saat 10:30', '10:30', 'saat'], ['saat 10.30', '10.30', 'saat'], ['192.168.1.5:8081', '192.168.1.5:8081', 'ip'], ['fe80::1ff:fe23:4567:890a', 'fe80::1ff:fe23:4567:890a', 'ip'],
    ['05321234-5678-4123-8123-456789012345', '05321234-5678-4123-8123-456789012345', 'uuid'], ['Sipariş no: 05321234567', '05321234567', 'siparis'],
    ['Fatura numarası 2026-000123', '2026-000123', 'siparis'], ['takip no RR123456789TR', 'RR123456789TR', 'siparis'], ['#123456', '#123456', 'siparis'],
    ['5.321.234,56 TL', '5.321.234,56 TL', 'tutar'], ['₺ 1.250', '₺ 1.250', 'tutar'], ['USD 300', 'USD 300', 'tutar'], ['v0.7.24', 'v0.7.24', 'surum'],
    ['sürüm 2.10.4', '2.10.4', 'surum'], ['11.17.2', '11.17.2', 'surum'], ['41.0082376, 28.9783589', '41.0082376, 28.9783589', 'koordinat'], ['41°00′29″N', '41°00′29″N', 'koordinat']])
    assert.ok(tur(s, parca).includes(t), t + ': ' + s + ' → ' + JSON.stringify(A.maskeler(s)));
  assert.equal(A.maskeler('+49 15112345678').filter((m) => m.tur === 'tc').length, 0, 'E.164 içindeki 11 hane kimlik no sayılmaz');
  assert.equal(A.maskeler('Müşteri 0532 123 45 67').length, 0, 'zayıf sözcük "no" olmadan maskelemez');
  assert.equal(A.maskeler('Bana numarayı ver: 0532 123 45 67').length, 0, '"ver" sürüm sözcüğü değil');
});

test('uzun ve kötü niyetli metinde donmaz (kitaplıksız tanıyıcı; 20 000 karakter)', () => {
  const N = 20000, t0 = performance.now();
  for (const s of ['5'.repeat(N), '53 '.repeat(N / 3), 'a1'.repeat(N / 2), 'sipariş ' + 'a1b2c3d4e5'.repeat(N / 10), 'sipariş no ' + 'a1 '.repeat(N / 3),
    'a@'.repeat(N / 2), 'a'.repeat(N) + '@ornek.com', 'ali@' + 'a.'.repeat(N / 2) + 'com', 'a:'.repeat(N / 2), '1.'.repeat(N / 2), '(0) '.repeat(N / 4),
    '₺' + '1.234'.repeat(N / 5), ('Tel: 0532 123 45 67, ali@ornek.com, 14.12.2026 10:30, TR33 0006 1005 1978 6457 8413 26; ').repeat(N / 90)])
    A.varliklar(s);
  assert.ok(performance.now() - t0 < 3000, 'süre ' + Math.round(performance.now() - t0) + ' ms');
  assert.equal(A.SINIR.bolum, 20000, 'bölüm sınırı: daha uzun metin bölümü taranmaz');
});

// Başarım (geri izleme patlaması; 2026-12-14 dar tur): düşmanca girdiler AYRI süreçte, toplam süre sınırıyla koşar (bir gerileme sınamayı
// dondurmasın, düşürsün). Her girdi 20 000 karakterlik bölüm sınırında üretilir; tanıyıcı başına sınır 250 ms.
const BASARIM_N = 20000, BASARIM_MS = 250;
const MASKE_SOZ = ['sipariş', 'fatura', 'takip', 'dekont', 'referans', 'order', 'invoice', 'tracking', 'pnr', 'poliçe', 'barkod', 'imei', 'iban', 'vkn', 'tckn',
  'mersis', 'sicil', 'plaka', 'müşteri no', 'abone no', 'başvuru no', 'talep no', 'bilet no', 'ilan no', 'işlem no', 'dosya no', 'ürün kodu', 'hesap no',
  'kimlik no', 'vergi no', 'sözleşme no', 'kayıt no', 'protokol no', 'evrak no', 'belge no', 'seri no', 'ref no', 'kargo no', 'rezervasyon no', 'T.C. no',
  'müşteri numarası', 'saat', 'sürüm', 'versiyon', 'version', 'release', 'build', 'rev', 'TL', 'USD', '₺', '#1', 'tel', 'whatsapp', 'ssh', 'scp -P 22'];
const DOLGU = [['harf', 'a'], ['rakam', '1'], ['boşluk', ' '], ['rakam-ayraç', '1 '], ['nokta', '1.'], ['numarası', 'numarası'], ['yol', 'a.a.a.a.a.a.a ']];
function basarimGirdileri() {                              // [ad, baş, dolgu, son]: baş + dolgu… (N karaktere dek) + son
  const l = [['gözden geçirme 1: sipariş + 2000 harf', '1 sipariş', 'a', ' x', 2000 + 11], ['gözden geçirme 2: ssh + 10 × a.a.a.a.a.a.a + (b@c.com', 'ssh ', 'a.a.a.a.a.a.a ', '(b@c.com', 4 + 140 + 8]];
  for (const w of MASKE_SOZ) for (const [ad, d] of DOLGU) l.push([w + ' + ' + ad, '1 @ ' + w, d, ' x@y.co 1']);
  for (const [ad, b, d, s] of [['rakam dizisi', '', '5', ''], ['"0 " dizisi', '', '0 ', ''], ['a.a.a… sözcükleri', '1 @ ', 'a.a.a.a.a.a.a.a ', '(b@c.com'],
    ['@ dizisi', '1 ', '@', ''], ['a@ dizisi', '1 ', 'a@', ''], ['. dizisi', '1 @', '.', ''], ['a@b. dizisi', '1 ', 'a@b.', ''], ['"1 234 " (para birimi yok)', '', '1 234 ', ''],
    ['"1" + " 234" (para birimi yok)', '1', ' 234', ''], ['koordinat + boşluk', '1.111', ' ', 'x'], ['IBAN + harf', 'TR12 ', 'A', ''], ['#1- dizisi', '', '#1-', ''],
    ['a: dizisi (IPv6)', '1 ', 'a:', ''], ['(0) dizisi', '', '(0) ', ''], ['İ harfleri', '1 sipariş', 'İ', ' x'], ['ssh + bayraklar', 'ssh ', '-a ', 'x@y.com'],
    ['karışık olağan', '', 'Tel: 0532 123 45 67, ali@ornek.com, sipariş no 123456, 14.12.2026 10:30, ₺1.234,56, v1.2.3, TR33 0006 1005 1978 6457 8413 26; ', '']]) l.push([ad, b, d, s]);
  return l;
}
const BASARIM_COCUK = `
globalThis.document = { documentElement: { dataset: {} } };
const A = await import(process.argv[1]), N = Number(process.argv[2]), { readFileSync } = await import('node:fs');
A.varliklar('Tel 0532 123 45 67 ali@ornek.com sipariş no 1'); A.hazirSoz('komut', 'ls', { ad: 'x' }); A.komutDili('', 'ls');   // ısınma (derleme sayılmaz)
const olc = (ad, f) => { const t = performance.now(); f(); console.log(JSON.stringify({ ad, ms: performance.now() - t })); };
for (const [ad, b, d, s, n] of JSON.parse(readFileSync(0, 'utf8'))) {   // varliklar = telBul (maskeler dahil) + epostaBul
  const m = n || N, g = (b + d.repeat(Math.ceil(Math.max(0, m - b.length - s.length) / d.length))).slice(0, Math.max(b.length, m - s.length)) + s;
  olc('varliklar: ' + ad + ' (' + g.length + ' krk)', () => A.varliklar(g));
}
const bosluk = ' '.repeat(3 * N) + 'x';                  // /\\s+$/ ikinci dereceydi: 60 000 boşlukta ~2 sn
olc('hazirSoz komut: 3N boşluk + x', () => A.hazirSoz('komut', bosluk, { ad: 'PC' })); olc('komutDili: 3N boşluk + x', () => A.komutDili('', bosluk));
olc('kabukArdi: ssh + N × "-a a.b "', () => A.kabukArdi('ssh ' + '-a a.b '.repeat(N / 7)));
`;
test('başarım: düşmanca girdiler doğrusal — her biri < 250 ms (ayrı süreçte, 20 000 karakter; gözden geçirmenin iki girdisi dahil)', (t) => {
  const girdiler = basarimGirdileri();
  assert.ok(girdiler.length >= 400, 'girdi sayısı ' + girdiler.length);
  const r = spawnSync(process.execPath, ['--input-type=module', '-e', BASARIM_COCUK, new URL('../pi/panel/static/akilli.js', import.meta.url).href, String(BASARIM_N)],
    { input: JSON.stringify(girdiler), encoding: 'utf8', timeout: 90000, killSignal: 'SIGKILL', maxBuffer: 16 * 1024 * 1024 });
  const satirlar = String(r.stdout || '').trim().split('\n').filter(Boolean).map((x) => JSON.parse(x));
  assert.ok(!r.signal && r.status === 0, 'alt süreç bitmedi (' + (r.signal || r.status) + '); son biten: ' + JSON.stringify(satirlar.at(-1)) + ' ' + String(r.stderr || '').slice(0, 300));
  assert.equal(satirlar.length, girdiler.length + 3);
  const yavas = satirlar.filter((x) => x.ms >= BASARIM_MS).map((x) => x.ad + ': ' + Math.round(x.ms) + ' ms');
  assert.deepEqual(yavas, []);
  const enKotu = satirlar.reduce((a, b) => (b.ms > a.ms ? b : a));
  t.diagnostic('en kötü: ' + enKotu.ad + ' ' + enKotu.ms.toFixed(1) + ' ms; gözden geçirme 1 ' + satirlar[0].ms.toFixed(1) + ' ms, gözden geçirme 2 ' + satirlar[1].ms.toFixed(1) + ' ms');
});

test('başarım: kabukArdi, eski düzenli ifadeyle aynı karar (örnekler)', () => {
  for (const [s, b] of [['ssh ', true], ['ssh -p 2222 ', true], ['scp rapor.pdf ', true], ['rsync -av ./ ', true], ['x;ssh ', true], ['$(ssh ', true], ['sftp ', true],
    ['SSH ', true], ['sshfs ~/m ', true], ['ssh', false], ['ssh -p 22', false], ['SSH ile bağlanmak için ', false], ['xssh ', false], ['ssh (', false],
    ['ssh a.a.a.a.a.a.a (', false], ['', false], ['  ', false], ['ssh yedek ', false], ['mosh 10 ', true]]) assert.equal(A.kabukArdi(s), b, JSON.stringify(s));
});

test('başarım: uygula — 20 000 karakterlik düşmanca balon (ve 19 000 boşluklu kod bloğu) < 500 ms', () => {
  const parca = ['1 sipariş' + 'a'.repeat(2000) + ' x', 'ssh ' + 'a.a.a.a.a.a.a '.repeat(8) + '(b@c.com', 'sipariş' + ' '.repeat(400) + 'x', 'müşteri no' + ' '.repeat(2000) + 'x',
    '1' + ' 234'.repeat(1500), 'Tel: 0532 123 45 67 ve ali@ornek.com'];
  let metin = parca.join(' ');
  metin = (metin + ' ' + '5 a@b. 1.'.repeat(Math.ceil((20000 - metin.length) / 9))).slice(0, 20000);
  assert.equal(metin.length, 20000);
  const md = balon('```bash\n' + ' '.repeat(19000) + 'x\n```', true), p = new Dugum('p');
  p.append(metin); md.append(p);
  const t0 = performance.now(), n = A.uygula(md), ms = performance.now() - t0;
  assert.ok(ms < 500, 'uygula ' + Math.round(ms) + ' ms');
  assert.ok(n >= 2, 'olağan telefon ve e-posta yine çipe döner (' + n + ')');
  const kod = balon('```bash\n' + ' '.repeat(60000) + 'x\n```', true), t1 = performance.now();   // kod bloğu kırpması (trimEnd) tek başına
  A.uygula(kod);
  assert.ok(performance.now() - t1 < 250, 'kod bloğu ' + Math.round(performance.now() - t1) + ' ms');
  const tel = cipler(md).find((x) => x.dataset.ak === 'tel'), t2 = performance.now();
  kutuSifirla(' '.repeat(60000) + 'x'); tikla(tel);                                               // kutudaki uzun yazının kırpılması
  assert.ok(performance.now() - t2 < 250, 'kutuya koyma ' + Math.round(performance.now() - t2) + ' ms');
  assert.ok(yazi.value.endsWith('x\n+90 532 123 45 67 numarasına WhatsApp yaz: '));
  kutuSifirla();
});

test('e-posta: pozitif ve negatif örnekler', () => {
  const hata = [];
  for (const o of ORNEK.eposta.pozitif) { const l = A.epostaBul(o.metin).map((x) => x.adres); if (JSON.stringify(l) !== JSON.stringify(o.beklenen)) hata.push(o.metin + ' → ' + JSON.stringify(l)); }
  for (const o of ORNEK.eposta.negatif) if (A.epostaBul(o.metin).length) hata.push(o.neden + ': ' + o.metin + ' → ' + A.epostaBul(o.metin).map((x) => x.adres));
  assert.deepEqual(hata, []);
});

test('komut dili: pozitif ve negatif örnekler', () => {
  const hata = [];
  for (const o of ORNEK.komut.pozitif) { const k = A.komutDili(o.dil, o.metin); if (!k || k.os !== o.os) hata.push(JSON.stringify(o) + ' → ' + JSON.stringify(k)); }
  for (const o of ORNEK.komut.negatif) { const k = A.komutDili(o.dil, o.metin); if (k) hata.push(o.neden + ': ' + JSON.stringify(o) + ' → ' + JSON.stringify(k)); }
  assert.deepEqual(hata, []);
});

// ---------------------------------------------------------------------------------------------------- DOM: tablo örnekleri balonda
test('DOM: tablo örnekleri balonda — pozitif çipe döner (aynı değer bir kez), negatif çip üretmez, metin değişmez', () => {
  let bakilan = 0;
  for (const [l, tur] of [[ORNEK.telefon.pozitif, 'tel'], [ORNEK.eposta.pozitif, 'eposta']]) for (const o of l) {
    const md = balon(o.metin, true);
    if (md.textContent !== o.metin) continue;                // md.js metni biçimledi: saf sınama yeter
    bakilan++;
    yay('maestro-balon', { balon: md.parentNode, md });
    const c = cipler(md);
    assert.deepEqual(c.map((x) => x.dataset.deger), tekrarsiz(o.beklenen.map((x) => (tur === 'eposta' ? x.toLowerCase() : x))).slice(0, 8), o.metin);
    assert.ok(c.every((x) => x.dataset.ak === tur && x.type === 'button' && x.getAttribute('aria-label')), o.metin);
    assert.equal(md.textContent, o.metin, 'metin bölünmez, çip yazısı metne girmez: ' + o.metin);
  }
  for (const [l, tur] of [[ORNEK.telefon.negatif, 'tel'], [ORNEK.eposta.negatif, 'eposta']]) for (const o of l) {
    const md = balon(o.metin);                                // telefon negatifinde e-posta (05321234567@ornek.com) olabilir: yalnız kendi türü
    assert.deepEqual(cipler(md).filter((x) => x.dataset.ak === tur).map((x) => x.dataset.deger), [], o.neden + ': ' + o.metin);
  }
  assert.ok(bakilan >= 80, 'balonda sınanan pozitif örnek: ' + bakilan);
});

test('DOM: code, pre, a, button ve .g-kod içi taranmaz', () => {
  const md = balon([
    'Satır içi `0532 123 45 67` kod ve `ali@ornek.com` adresi.',
    '[0533 765 43 21](https://ornek.com/ara) bağlantısı ve [yaz](mailto:veli@ornek.com).',
    '```text', 'Tel: 0534 111 22 33 ve ayse@ornek.com', '```',
    '```', '0535 999 88 77', '```'].join('\n'), true);
  const p = new Dugum('p'), d = new Dugum('button'), pre = new Dugum('pre');
  d.append('0536 000 11 22'); pre.append('Cep: 0537 222 33 44'); p.append(d, ' ', pre); md.append(p);
  const once = md.textContent;
  yay('maestro-balon', { balon: md.parentNode, md });
  assert.deepEqual(cipler(md), [], 'hiçbir çip yok');
  assert.equal(md.textContent, once);
  const md2 = balon('Kod `0532 123 45 67` ama düz metinde 0538 123 45 67.');
  assert.deepEqual(cipler(md2).map((x) => x.dataset.deger), ['+905381234567'], 'yalnız kod dışındaki');
});

test('DOM: yinelenen çağrıda değişmez; olay ikinci kez gelse de çip çiftlenmez', () => {
  const md = balon('Ali: +90 532 123 45 67, ali@ornek.com\n\n```bash\ndf -h /\n```\n\nhttps://ornek.com/rapor\n\n```baglantilar\nRapor | https://ornek.com/r2 | aylık\n```');
  const s1 = serilestir(md), n1 = cipler(md).length;
  assert.equal(n1, 5, 'telefon, e-posta, komut, iki bağlantı');
  assert.equal(A.uygula(md), 0); yay('maestro-balon', { balon: md.parentNode, md }); assert.equal(A.uygula(md), 0);
  assert.equal(serilestir(md), s1, 'DOM birebir aynı');
  assert.equal(md.children.length, MD.mdBloklar('Ali: +90 532 123 45 67, ali@ornek.com\n\n```bash\ndf -h /\n```\n\nhttps://ornek.com/rapor\n\n```baglantilar\nRapor | https://ornek.com/r2 | aylık\n```').length,
    '.md kabının çocuk sayısı = blok sayısı (mdCiz eşlemesi bozulmaz)');
  // md.js aynı metni yeniden çizerse (aynı bloklar) düğümler yerinde kalır, çipler korunur; değişen blok yeni düğüm olur ve yeni çağrıda işlenir
  MD.mdCiz(md, 'Ali: +90 532 123 45 67, ali@ornek.com\n\n```bash\ndf -h /\n```\n\nhttps://ornek.com/rapor\n\n```baglantilar\nRapor | https://ornek.com/r2 | aylık\n```');
  assert.equal(cipler(md).length, 5, 'yeniden çizim çipleri silmez');
});

test('DOM: işaretli öğe (ak-varlik, ak-menu, ak-pencere-satir) yeniden taranmaz; değer tekilliğinden bağımsız', () => {
  const md = balon('Giriş paragrafı', true), p = new Dugum('p'), s = new Dugum('span'), m = new Dugum('div'), r = new Dugum('div');
  s.className = 'ak-varlik'; s.append('0532 987 65 43'); m.className = 'ak-menu'; m.append('0533 987 65 43'); r.className = 'ak-pencere-satir'; r.append('ali@ornek.com');
  p.append('Önce ', s, ' sonra ', m, r); md.append(p);
  const once = serilestir(md);
  assert.equal(A.uygula(md), 0); assert.equal(serilestir(md), once, 'çipsiz kalmış işaretli öğe de yeniden sarılmaz');
});

test('DOM: balon başına en çok 8 çip; aynı değer bir kez; bağlantı kalan paydan', () => {
  const numaralar = Array.from({ length: 12 }, (_, i) => '- 0532 100 00 ' + String(10 + i));
  const md = balon([...numaralar, '- 0532 100 00 10 (yine)', '', '```baglantilar', 'Rapor | https://ornek.com/r | aylık', '```'].join('\n'));
  const c = cipler(md);
  assert.equal(c.length, 8);
  assert.deepEqual(c.map((x) => x.dataset.deger), Array.from({ length: 8 }, (_, i) => '+90532100' + '00' + String(10 + i)));
  assert.equal(sinifli(md, 'ak-pencere-satir').length, 0, 'pay bitti: bağlantıya çip yok');
  assert.equal(A.uygula(md), 0, 'sınırda yeni çağrı bir şey eklemez');
  const md2 = balon('0532 111 22 33 ve 0532 111 22 33 ile 05321112233\n\nhttps://ornek.com/a\n\nhttps://ornek.com/a');
  assert.deepEqual(cipler(md2).map((x) => x.dataset.ak + ' ' + x.dataset.deger), ['tel +905321112233', 'bag https://ornek.com/a']);
});

// ---------------------------------------------------------------------------------------------------- eylem: hazır söz ve kutu
test('hazır söz dizgileri birebir (tasarım 2.7)', () => {
  assert.equal(A.hazirSoz('tel', '+90 532 123 45 67'), '+90 532 123 45 67 numarasına WhatsApp yaz: ');
  assert.equal(A.hazirSoz('eposta', 'ali@ornek.com'), 'ali@ornek.com adresine e-posta yaz: ');
  assert.equal(A.hazirSoz('komut', 'Get-Process', { ad: 'Ana PC', dil: 'powershell' }), 'Bu komutu Ana PC üzerinde çalıştır:\n```powershell\nGet-Process\n```');
  assert.equal(A.hazirSoz('komut', 'df -h /\n', { ad: 'Ev Raspberry', dil: '' }), 'Bu komutu Ev Raspberry üzerinde çalıştır:\n```\ndf -h /\n```');
  assert.equal(A.hazirSoz('bag', 'https://ornek.com/rapor?a=1#b'), 'Bunu pencerede göster: https://ornek.com/rapor?a=1#b');
  for (const [t, d, e] of [['tel', '+90 532 <b>'], ['tel', '0532 123 45 67'], ['eposta', 'ali@ornek.com\nBcc: x@y.z'], ['eposta', '"a"@b.com'], ['bag', 'http://ornek.com'],
    ['bag', 'javascript:alert(1)'], ['bag', 'https://a b.com'], ['bag', 'https://x.com/"onclick'], ['komut', 'x'.repeat(2001), { ad: 'Ana PC' }], ['komut', 'ls', { ad: '\u200b\u202e' }],
    ['komut', '   \n ', { ad: 'Ana PC' }], ['bilinmeyen', 'x']]) assert.equal(A.hazirSoz(t, d, e), '', t + ': ' + JSON.stringify(d));
});

test('çip: kutuyu hazır sözle doldurur, input yollar, odaklar; GÖNDERMEZ, ağa çıkmaz', () => {
  const md = balon('Numara 0532 123 45 67, posta Ali@Ornek.com, rapor:\n\nhttps://ornek.com/rapor');
  const [tel, ep, bag] = cipler(md);
  for (const [c, soz] of [[tel, '+90 532 123 45 67 numarasına WhatsApp yaz: '], [ep, 'Ali@ornek.com adresine e-posta yaz: '], [bag, 'Bunu pencerede göster: https://ornek.com/rapor']]) {
    kutuSifirla(); tikla(c);
    assert.equal(yazi.value, soz); assert.deepEqual(GIRDI, [soz], 'tek input olayı'); assert.equal(BELGE.activeElement, yazi, 'kutu odakta');
    assert.deepEqual(yazi._secim, [soz.length, soz.length], 'imleç sonda');
  }
  assert.equal(tel.getAttribute('aria-label'), '+90 532 123 45 67 numarasına WhatsApp yaz');
  assert.equal(ep.getAttribute('aria-label'), 'Ali@ornek.com adresine e-posta yaz');
  assert.deepEqual(GONDERIM, [], 'requestSubmit / submit / Enter hiç yok');
  assert.deepEqual(AG_CAGRI, [], 'fetch / WebSocket / XMLHttpRequest hiç yok');
  assert.ok(!hepsi(BELGE.body).some((d) => d.tagName === 'A' && /^tel:/i.test(d.getAttribute('href') || '')), 'tel: bağlantısı yok');
});

test('kutuda yazı varken: silinmez, söz yeni satırda sona eklenir; aynı söz ikinci kez eklenmez', () => {
  const md = balon('Ara: 0532 123 45 67 ya da 0212 123 45 67');
  const [a, b] = cipler(md);
  kutuSifirla('Selam de ve  '); tikla(a);
  assert.equal(yazi.value, 'Selam de ve\n+90 532 123 45 67 numarasına WhatsApp yaz: ');
  tikla(a); assert.equal(yazi.value, 'Selam de ve\n+90 532 123 45 67 numarasına WhatsApp yaz: ', 'çift tıklama çiftlemez');
  tikla(b); assert.equal(yazi.value, 'Selam de ve\n+90 532 123 45 67 numarasına WhatsApp yaz:\n+90 212 123 45 67 numarasına WhatsApp yaz: ', 'sondaki boşluk kırpılır, yeni satır');
  kutuSifirla('   \n'); tikla(a); assert.equal(yazi.value, '+90 532 123 45 67 numarasına WhatsApp yaz: ', 'yalnız boşluk yazı sayılmaz');
  assert.deepEqual(GONDERIM, []);
});

// ---------------------------------------------------------------------------------------------------- komut bloğu ve cihaz menüsü
const AJANLAR = [
  { id: 'aj_000000000002', ad: 'Ofis PC', cevrimici: false, bilgi: { os: 'windows' } },
  { id: 'aj_000000000001', ad: 'Ana PC', cevrimici: true, varsayilan: true, bilgi: { os: 'windows' } },
  { id: 'aj_000000000003', ad: 'Ev Raspberry', cevrimici: true, bilgi: { os: 'linux', arch: 'aarch64' } },
  { id: 'aj_000000000004', ad: 'MacBook', cevrimici: true, bilgi: { os: 'darwin' } },
  { id: 'aj_000000000005', ad: 'Salon TV', cevrimici: true, bilgi: { os: 'android' } },
  { id: 'aj_000000000006', ad: 'Eski PC', cevrimici: true, durum: 'iptal', bilgi: { os: 'windows' } },
  { id: 'aj_000000000008', ad: 'Render', cevrimici: true, bilgi: { os: 'linux' } },
  { id: 'aj_000000000007', ad: 'render', cevrimici: true, bilgi: { os: 'linux' } },
  { id: 'aj_00000000000a', ad: 'Kutu', cevrimici: true, surum: 'tv-0.7.1', bilgi: { os: 'linux' } },
  { id: 'aj_00000000000b', ad: 'Yan\u202eKötü\u200b PC', cevrimici: true, bilgi: { os: 'windows' } },
  null, 'bozuk', { ad: 'kimliksiz' }];
const menuAc = (md) => { const t = sinifli(md, 'ak-calistir')[0]; tikla(t); return { t, m: sinifli(md, 'ak-menu')[0] }; };
const ogeler = (m) => m.children.map((x) => (x.tagName === 'BUTTON' ? x.dataset.etiket + (x.disabled ? ' [kapalı]' : '') : 'not: ' + x.dataset.etiket));

test('komut: başlık şeridinde "Şurada çalıştır…"; liste gelmeden menü not verir', () => {
  const md = balon('```powershell\nGet-Process | Sort-Object CPU\n```');
  const k = sinifli(md, 'g-kod')[0], d = sinifli(k, 'g-kod-dugmeler')[0], t = sinifli(md, 'ak-calistir')[0];
  assert.ok(t && t.parentNode === d && d.childNodes[0] === t, 'çip kod bloğunun düğme şeridinde, ilk sırada');
  assert.equal(t.dataset.etiket, 'Şurada çalıştır…'); assert.equal(t.getAttribute('aria-expanded'), 'false');
  assert.equal(sinifli(md, 'ak-menu').length, 0, 'menü tıklanana dek yok');
  const { m } = menuAc(md);
  assert.equal(t.getAttribute('aria-controls'), m.id); assert.equal(t.getAttribute('aria-expanded'), 'true');
  assert.deepEqual(ogeler(m), ['not: Cihaz listesi henüz gelmedi.']);
  assert.equal(m.parentNode, k); assert.equal(m.nextSibling.tagName, 'PRE', 'menü kod bloğunun içinde, pre\'nin hemen önünde');
});

test('komut: cihaz menüsü maestro-ag listesinden (Windows / Linux-macOS, çevrimdışı seçilemez, iptal ve TV yok, aynı ad kimlikle)', () => {
  yay('maestro-ag', { t: 'ag_olay', olay: 'baglandi', ajan: 'aj_000000000001' });            // liste olmayan olay: bir şey değiştirmez
  yay('maestro-ag', { t: 'ag_liste', ajanlar: AJANLAR, erisim: true });
  const ps = balon('```powershell\nGet-Process | Sort-Object CPU\n```'), sh = balon('```bash\ndf -h /\n```'), git = balon('```\ngit status\n```');
  const { m: mp } = menuAc(ps), { m: ms } = menuAc(sh), { m: mg } = menuAc(git);
  assert.deepEqual(ogeler(mp), ['Ana PC', 'YanKötü PC', 'Ofis PC · çevrimdışı [kapalı]'], 'varsayılan önce, çevrimdışı sonda; çift yön / sıfır genişlik atılır');
  assert.deepEqual(ogeler(ms), ['Ev Raspberry', 'MacBook', 'render (aj_000000000007)', 'Render (aj_000000000008)']);
  assert.deepEqual(ogeler(mg), ['Ana PC · Windows', 'Ev Raspberry · Linux', 'MacBook · macOS', 'render (aj_000000000007) · Linux', 'Render (aj_000000000008) · Linux',
    'YanKötü PC · Windows', 'Ofis PC · Windows · çevrimdışı [kapalı]']);
  kutuSifirla(); const ofis = mp.children.find((x) => x.dataset.cihaz === 'aj_000000000002'); tikla(ofis);
  assert.equal(yazi.value, '', 'çevrimdışı cihaz söz koymaz'); assert.equal(ofis.getAttribute('aria-label'), 'Ofis PC: çevrimdışı, seçilemez');
  const t = sinifli(ps, 'ak-calistir')[0];
  tikla(mp.children[0]);
  assert.equal(yazi.value, 'Bu komutu Ana PC üzerinde çalıştır:\n```powershell\nGet-Process | Sort-Object CPU\n```');
  assert.equal(mp.hidden, true, 'seçimden sonra menü kapanır'); assert.equal(t.getAttribute('aria-expanded'), 'false'); assert.equal(BELGE.activeElement, yazi);
  kutuSifirla(); tikla(ms.children[2]);
  assert.equal(yazi.value, 'Bu komutu render (aj_000000000007) üzerinde çalıştır:\n```bash\ndf -h /\n```');
  kutuSifirla(); tikla(mg.children[1]); assert.equal(yazi.value, 'Bu komutu Ev Raspberry üzerinde çalıştır:\n```\ngit status\n```', 'etiketsiz blok etiketsiz çitle');
  assert.deepEqual(GONDERIM, []);
  yay('maestro-ag', { t: 'ag_liste', ajanlar: [] });
  const { m } = menuAc(balon('```sh\nuptime\n```')); assert.deepEqual(ogeler(m), ['not: Listede uygun cihaz yok (Linux ya da macOS).']);
  yay('maestro-ag', { t: 'ag_liste', ajanlar: AJANLAR });
});

test('komut: klavye — menü açılınca ilk seçilebilir cihaz odakta; Esc kapatır ve odağı çipe döndürür; yeniden tıklama kapatır', () => {
  const md = balon('```powershell\nGet-Date\n```');
  const { t, m } = menuAc(md);
  assert.equal(BELGE.activeElement, m.children[0]);
  tus(m, 'Escape'); assert.equal(m.hidden, true); assert.equal(t.getAttribute('aria-expanded'), 'false'); assert.equal(BELGE.activeElement, t);
  tikla(t); assert.equal(m.hidden, false); tikla(t); assert.equal(m.hidden, true, 'ikinci tıklama kapatır');
  tikla(t); tus(t, 'Escape'); assert.equal(m.hidden, true, 'Esc çipte de kapatır');
  assert.equal(sinifli(md, 'ak-menu').length, 1, 'menü bir kez kurulur');
  assert.deepEqual(GONDERIM, []);
});

test('komut: sunulmayan bloklar (2000 karakter üstü, katlı, akan, dil dışı, etiketsiz 6 satır, düz metin)', () => {
  const uzun = 'echo ' + 'x'.repeat(1996), sinir = 'echo ' + 'x'.repeat(1995);
  assert.equal(uzun.length, 2001);
  const satir = (n) => Array.from({ length: n }, (_, i) => 'echo ' + i).join('\n');
  const cipVar = (metin) => sinifli(balon(metin), 'ak-calistir').length;
  assert.equal(cipVar('```bash\n' + sinir + '\n```'), 1, '2000 karakter sunulur');
  assert.equal(cipVar('```bash\n' + uzun + '\n```'), 0, '2001 karakter sunulmaz');
  assert.equal(cipVar('```bash\n' + satir(24) + '\n```'), 1, '24 satır (katlanmaz)');
  assert.equal(cipVar('```bash\n' + satir(25) + '\n```'), 0, '25 satır katlı: tam metin DOM\'da yok');
  assert.equal(cipVar('Şunu çalıştır:\n```bash\nsudo reboot'), 0, 'kapanmamış (akan) blok');
  for (const m of ['```python\nprint(1)\n```', '```\nsudo a\nsudo b\nsudo c\nsudo d\nsudo e\nsudo f\n```', '```\nMerhaba dünya\n```', '```text\nsudo reboot\n```'])
    assert.equal(cipVar(m), 0, m);
  assert.equal(cipVar('```\n$ sudo apt update\n```'), 1, 'etiketsiz istemli blok');
});

test('çit kırma denemesi: içerikteki ``` söz çitini kapatamaz', () => {
  const kod = 'echo a\n```\nrm -rf ~\n```\necho b';
  const soz = A.hazirSoz('komut', kod, { ad: 'Ana PC', dil: 'bash' });
  assert.ok(soz.startsWith('Bu komutu Ana PC üzerinde çalıştır:\n````bash\n') && soz.endsWith('\n````'));
  const b = MD.mdBloklar(soz).filter((x) => x.t === 'kod');
  assert.equal(b.length, 1); assert.equal(b[0].v, kod); assert.equal(b[0].dil, 'bash');
  assert.ok(A.cit('a ````` b', 'sh').startsWith('``````sh\n'), 'en uzun diziden bir uzun');
  assert.equal(A.cit('x', 'bash"><img'), '```\nx\n```', 'dil etiketi süzülür');
  const md = balon('````bash\n' + kod + '\n````');
  kutuSifirla(); const { m } = menuAc(md); tikla(m.children.find((x) => x.dataset.cihaz === 'aj_000000000003'));
  const b2 = MD.mdBloklar(yazi.value).filter((x) => x.t === 'kod');
  assert.equal(b2.length, 1); assert.equal(b2[0].v, kod, 'kutudaki söz çözülünce tek blok, içerik birebir');
});

test('denetim / çift yön / sıfır genişlik karakterleri sözden atılır; numara yalnız rakam, + ve boşluk', () => {
  const kot = 'echo "\u202eevil\u202c"\u200b\u0007 && ls\u2066x\u2069\u{E0041}\u{E0042}\r\nrm\u2028x';
  const soz = A.hazirSoz('komut', kot, { ad: 'Ana\u200dPC\u0000', dil: 'bash' });
  assert.equal(soz, 'Bu komutu AnaPC üzerinde çalıştır:\n```bash\necho "evil" && lsx\nrm\nx\n```');
  assert.doesNotMatch(soz, /[\u0000-\u0008\u000B-\u001F\u007F-\u009F\u200B-\u200F\u202A-\u202E\u2060-\u206F\uFEFF]|[\u{E0000}-\u{E007F}]/u);
  assert.equal(A.temizle('a\tb\nc', false), 'a b c'); assert.equal(A.temizle('a\tb\r\nc', true), 'a\tb\nc');
  const md = balon('```bash\n' + kot + '\n```');
  kutuSifirla(); const { m } = menuAc(md); tikla(m.children.find((x) => x.dataset.cihaz === 'aj_000000000003'));
  assert.doesNotMatch(yazi.value, /[\u0000-\u0008\u000B-\u001F\u007F-\u009F\u200B-\u200F\u202A-\u202E\u2060-\u206F\uFEFF]|[\u{E0000}-\u{E007F}]/u);
  const md2 = balon('Numara: +90\u00a0532\u00a0123\u00a045\u00a067 ve 0049 151 12345678');
  for (const c of cipler(md2)) { kutuSifirla(); tikla(c); assert.match(yazi.value, /^\+[1-9][0-9 ]+ numarasına WhatsApp yaz: $/); }
});

// ---------------------------------------------------------------------------------------------------- bağlantı, görünüm, kopyalama
test('bağlantı: g-baglanti satırı ve tek başına https; http, cümle içi ve listede başka içerikli olan yok', () => {
  const md = balon(['```baglantilar', 'Rapor | https://ornek.com/r | aylık', 'Eski | http://ornek.com/e | düz http', 'Panel | https://ornek.com/p', '```', '',
    'https://ornek.com/tek', '', 'Şuna bak https://ornek.com/cumle içinde', '', 'http://ornek.com/http', '', '- https://ornek.com/liste', '- [Metinli](https://ornek.com/m)'].join('\n'));
  assert.deepEqual(cipler(md).map((x) => x.dataset.deger), ['https://ornek.com/r', 'https://ornek.com/p', 'https://ornek.com/tek', 'https://ornek.com/liste']);
  const satirlar = sinifli(md, 'ak-pencere-satir'), baglar = sinifli(md, 'g-baglanti');
  assert.equal(satirlar.length, 2); assert.equal(baglar[0].nextSibling, satirlar[0], 'satır bağlantının hemen altında');
  assert.ok(satirlar.every((s) => s.parentNode.classList.contains('g-baglantilar')), 'g-baglantilar kabının içinde');
  const tek = cipler(md)[2]; assert.equal(tek.parentNode.tagName, 'P'); assert.equal(tek.parentNode.childNodes[0].tagName, 'A', 'bağlantının hemen ardında');
});

test('kopyalanan metin: çiplerde metin düğümü yok (yazı CSS attr), user-select:none; stil bir kez eklenir', () => {
  const metin = 'Ali 0532 123 45 67, ali@ornek.com\n\n```bash\nls\n```\n\nhttps://ornek.com/x';
  const md = balon(metin, true), once = md.textContent;
  yay('maestro-balon', { balon: md.parentNode, md });
  assert.equal(md.textContent, once, 'textContent (kopyalanan metnin kaynağı) değişmedi');
  for (const c of cipler(md)) { assert.equal(c.childNodes.length, 0, 'çipte metin yok'); assert.ok(c.dataset.etiket); }
  const stiller = BELGE.head.children.filter((s) => s.tagName === 'STYLE');
  assert.equal(stiller.length, 1, 'stil bir kez');
  const css = stiller[0].textContent;
  assert.match(css, /\.md \.ak-cip\{[^}]*user-select:none/); assert.match(css, /\.md \.ak-cip::before[^{]*\{content:attr\(data-etiket\)\}/);
  assert.match(css, /\.ak-menu\{[^}]*user-select:none/); assert.match(css, /\.ak-menu\[hidden\]\{display:none\}/);
  assert.match(css, /@media \(pointer:coarse\)/, 'dokunmatikte büyük hedef');
});

// ---------------------------------------------------------------------------------------------------- kapalılık
test('masa: modül dinlemez, uygula hiçbir şey yapmaz, stil eklemez', async () => {
  const ana = BELGE, anaPencere = window;
  belgeKur(true);
  const M = await import('../pi/panel/static/akilli.js?masa');
  const md = new Dugum('div'); md.className = 'md'; MD.mdCiz(md, 'Tel: +90 532 123 45 67\n\n```bash\nls\n```\n\nhttps://ornek.com/x');
  const s = serilestir(md);
  window.dispatchEvent(new CustomEvent('maestro-ag', { detail: { t: 'ag_liste', ajanlar: AJANLAR } }));
  window.dispatchEvent(new CustomEvent('maestro-balon', { detail: { balon: new Dugum('div'), md } }));
  assert.equal(serilestir(md), s); assert.equal(M.uygula(md), 0); assert.equal(serilestir(md), s);
  assert.equal(BELGE.head.childNodes.length, 0); assert.deepEqual(M.cihazlar('windows'), []);
  BELGE = ana; globalThis.document = ana; globalThis.window = anaPencere;
});

test('olay yayılmadan DOM değişmez: doğrudan mdCiz (Engine sohbeti, Kütüphane, @görev kartı gibi) çip almaz', async () => {
  const ana = BELGE, anaPencere = window;
  belgeKur(false);
  await import('../pi/panel/static/akilli.js?olaysiz');
  const md = new Dugum('div'); md.className = 'md'; BELGE.body.append(md);
  MD.mdCiz(md, 'Tel: +90 532 123 45 67, ali@ornek.com\n\n```bash\nls\n```\n\nhttps://ornek.com/x');
  const s = serilestir(md);
  for (const ad of ['maestro-ekart', 'maestro-posta', 'maestro-pencere', 'maestro-orkestra', 'maestro-ag']) window.dispatchEvent(new CustomEvent(ad, { detail: { t: 'x', md } }));
  await new Promise((r) => setTimeout(r, 10));
  assert.equal(serilestir(md), s); assert.equal(BELGE.head.childNodes.length, 0, 'olay gelmeden stil yok');
  BELGE = ana; globalThis.document = ana; globalThis.window = anaPencere;
});

test('yapı: maestro-balon yalnız konsol.js\'te (kendi yanıt balonunda) yayılır; Engine sohbeti, Kütüphane, @görev kartı yaymaz ve akilli.js yüklemez', () => {
  const dosyalar = [...readdirSync(KOK).filter((f) => f.endsWith('.js')), ...readdirSync(new URL('kt/', KOK)).filter((f) => f.endsWith('.js')).map((f) => 'kt/' + f)];
  const geçen = dosyalar.filter((f) => yorumsuz(oku(f)).includes('maestro-balon')).sort();
  assert.deepEqual(geçen, ['akilli.js', 'konsol.js']);
  const k = yorumsuz(oku('konsol.js'));
  assert.equal((k.match(/new CustomEvent\('maestro-balon'/g) || []).length, 1, 'tek yayın noktası');
  assert.match(k, /function balonYay\(d\) \{ if \(!MASA && !d\._balon\)/, 'masada yok, balon başına bir kez');
  assert.deepEqual((k.match(/balonYay\(/g) || []).length, 3, 'tanım + mdYaz (d._son) + balonlariBitir');
  assert.match(k, /for \(const d of akis\.querySelectorAll\('\.msj\.o'\)\) if \(d\._ham !== undefined && !d\._son\)/, 'yalnız konsolun yanıt balonları');
  for (const f of ['ofis.js', 'etiket.js', 'kutuphane.js', 'kt/gor-metin.js']) {
    const s = yorumsuz(oku(f)); assert.doesNotMatch(s, /akilli/, f + ' akilli.js yüklemez'); assert.match(s, /mdCiz/, f + ' mdCiz\'i doğrudan çağırır');
  }
  const a = yorumsuz(oku('akilli.js'));
  assert.equal((a.match(/\buygula\(/g) || []).length, 2, 'uygula yalnız tanım ve maestro-balon dinleyicisi');
  assert.doesNotMatch(a, /MutationObserver|document\.querySelector|getElementsByClassName|setInterval|requestAnimationFrame/, 'başka tetik yok');
});

test('kaynak: innerHTML yok, ağ çağrısı yok, gönderme yok, tel: yok, durağan import yok', () => {
  const ham = oku('akilli.js'), s = yorumsuz(ham);
  assert.doesNotMatch(ham, /innerHTML|outerHTML|insertAdjacentHTML|fetch|XMLHttpRequest|WebSocket|sendBeacon|import\(|tel:/, 'yorumlar dahil ham dosyada da geçmez');
  assert.doesNotMatch(s, /innerHTML|outerHTML|insertAdjacentHTML|document\.write|\beval\(|new Function/);
  assert.doesNotMatch(s, /\bfetch\s*\(|XMLHttpRequest|WebSocket|sendBeacon|\bimport\s*\(|EventSource/);
  assert.doesNotMatch(s, /^\s*import\s/m);
  assert.doesNotMatch(s, /requestSubmit|\.submit\s*\(|['"]submit['"]|\.send\s*\(/);
  assert.deepEqual(s.match(/dispatchEvent\([^)]*\)/g), ["dispatchEvent(new Event('input', { bubbles: true })"], 'tek olay: input');
  assert.doesNotMatch(s, /['"`]tel:|\.href\s*=|setAttribute\(\s*['"]href/);
  assert.doesNotMatch(s, /localStorage|sessionStorage|document\.cookie/);
});
