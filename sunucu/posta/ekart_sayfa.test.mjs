// ekart_sayfa.test.mjs — eylem kartlarının istemcisi (etkileşimli sohbet 2. aşama; paket 2B: secim, oneri, bekle, yanıt isteği,
// ekle-güncelle ve uzlaştırma; paket 2D: taslak kartı ve posta.js odakla). Sahte DOM ve sahte fetch:
// istek gövdesi ve başlıkları (istemci seçenek METNİ yollamaz, yalnız sıra), iki tıklamada tek istek, iyimser güncelleme yok, 403 / 409 /
// 429 / 404 / ağ hatası iletileri, kapanış nedenleri, çoklu seçim, bekle bağlantı ve görsel süzmesi, XSS, yenileme ve iki sekme, taslak
// kartında gönderen düğme olmaması ("Önizle ve gönder" yalnız pencereyi öne alır, "Düzenle" yalnız giriş kutusunu doldurur).
// node --test ekart_sayfa.test.mjs
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const KOK = new URL('../pi/panel/static/', import.meta.url);
const oku = (ad) => readFileSync(new URL(ad, KOK), 'utf8');
const yorumsuz = (s) => s.replace(/\/\*[\s\S]*?\*\//g, '').replace(/(^|[^:'"`\\])\/\/[^\n]*/g, '$1');

// ---------------------------------------------------------------------------------------------------- sahte DOM
class Dugum {
  constructor(ad, metin) {
    this.tagName = ad; this.childNodes = []; this.parentNode = null; this._oz = {}; this._olay = {}; this.dataset = {}; this.className = '';
    this.scrollTop = 0; this.style = {};
    if (ad === '#text') this._metin = String(metin);
    const d = this; const l = () => d.className.split(' ').filter(Boolean);
    this.classList = { add: (...s) => { d.className = [...new Set([...l(), ...s])].join(' '); }, remove: (...s) => { d.className = l().filter((x) => !s.includes(x)).join(' '); },
      contains: (s) => l().includes(s), toggle: (s, z) => { const v = z === undefined ? !l().includes(s) : !!z; if (v) d.classList.add(s); else d.classList.remove(s); return v; } };
  }
  get children() { return this.childNodes.filter((c) => c.tagName !== '#text'); }
  get textContent() { return this.tagName === '#text' ? this._metin : this.childNodes.map((c) => c.textContent).join(''); }
  set textContent(v) { for (const c of this.childNodes) c.parentNode = null; this.childNodes = v === '' || v == null ? [] : [Object.assign(new Dugum('#text', v), { parentNode: this })]; }
  get isConnected() { let d = this; while (d.parentNode) d = d.parentNode; return d._bagli === true; }
  get scrollHeight() { return 1000; }
  set innerHTML(v) { throw new Error('innerHTML kullanıldı: ' + v); }
  set outerHTML(v) { throw new Error('outerHTML kullanıldı: ' + v); }
  insertAdjacentHTML() { throw new Error('insertAdjacentHTML kullanıldı'); }
  append(...l) { for (let n of l) { if (typeof n === 'string') n = new Dugum('#text', n); if (n.parentNode) n.remove(); n.parentNode = this; this.childNodes.push(n); } }
  remove() { const p = this.parentNode; if (p) { p.childNodes = p.childNodes.filter((c) => c !== this); this.parentNode = null; } }
  setAttribute(a, v) { this._oz[a] = String(v); } getAttribute(a) { return this._oz[a] ?? null; } removeAttribute(a) { delete this._oz[a]; }
  addEventListener(t, f) { (this._olay[t] ||= []).push(f); }
  dispatchEvent(e) { for (const f of this._olay[e.type] || []) f.call(this, e); return true; }
  click() { const e = { type: 'click', target: this, defaultPrevented: false, preventDefault() { this.defaultPrevented = true; } }; this.dispatchEvent(e); return e; }   // devre dışı düğmede de olay gider: koruma işleyicide sınanır
  focus() { globalThis.document.activeElement = this; }
  setSelectionRange(a, b) { this._secim = [a, b]; }
  querySelectorAll(s) {
    const sinif = s.startsWith('.') ? s.slice(1) : null; const l = [];
    const gez = (d) => { for (const c of d.children) { if (sinif ? c.className.split(' ').includes(sinif) : c.tagName === s) l.push(c); gez(c); } };
    gez(this); return l;
  }
}
const hepsi = (kok) => { const l = []; const gez = (d) => { for (const c of d.children) { l.push(c); gez(c); } }; gez(kok); return l; };
const sinifli = (kok, s) => kok.querySelectorAll('.' + s);
const dugmeler = (kok) => kok.querySelectorAll('button');
const yazi = (d) => d.textContent;

const ISTEK = [];                 // sahte fetch: gelen istekler ve sıradaki yanıtlar
const YANIT = [];
globalThis.fetch = async (url, init) => {
  ISTEK.push({ url, init, govde: JSON.parse(init.body) });
  const y = YANIT.length ? YANIT.shift() : { status: 200, json: { tamam: true, durum: 'yanitlandi', sirada: 0 } };
  if (y.bekle) await y.bekle;
  if (y.ag) throw new TypeError('Failed to fetch');
  return { ok: y.status >= 200 && y.status < 300, status: y.status, json: async () => { if (y.bozuk) throw new SyntaxError('json'); return y.json || {}; } };
};
const bekle = () => new Promise((r) => setTimeout(r, 0));

let sayac = 0;
async function sayfa({ masa = false } = {}) {
  const akis = new Dugum('div'); akis._bagli = true;
  const yaziKutusu = Object.assign(new Dugum('textarea'), { value: '' }); yaziKutusu._bagli = true;
  const sesli = Object.assign(new Dugum('input'), { checked: false }), tts = Object.assign(new Dugum('select'), { value: '' });
  const ogeler = { akis, yazi: yaziKutusu, sesliYanit: sesli, aTts: tts };
  globalThis.document = { documentElement: { dataset: masa ? { masa: '1' } : {} }, head: new Dugum('head'), body: new Dugum('body'), activeElement: null,
    createElement: (ad) => new Dugum(ad), createTextNode: (m) => new Dugum('#text', m), getElementById: (id) => ogeler[id] || null };
  globalThis.window = new EventTarget();
  ISTEK.length = 0; YANIT.length = 0;
  const E = await import('../pi/panel/static/ekart.js?s=' + (++sayac));
  return { akis, yazi: yaziKutusu, sesli, tts, E, S: window.maestroEkart };
}
const yay = (detail) => window.dispatchEvent(new CustomEvent('maestro-ekart', { detail }));
const kartlar = (akis) => sinifli(akis, 'ekart');
const kartAl = (akis, id) => kartlar(akis).find((x) => x.dataset.id === id);
const durumSatiri = (d) => d.children.find((c) => c.className.split(' ').includes('ekart-durum') && c.getAttribute('role') === 'status');

const SIMDI = Math.floor(Date.now() / 1000);
const SECIM = { id: 'K-12', an: '9f3a1c2e', tur: 'secim', durum: 'acik', zaman: SIMDI, bitis: SIMDI + 1500, yanit: null,
  icerik: { soru: 'Kalan 40 kayıt ne olsun?', secenekler: [{ e: 'Sil', a: 'geri alınamaz' }, { e: 'Arşivle' }, { e: 'Dokunma' }], oner: 2, coklu: false } };
const ONERI = { id: 'K-14', an: '0b0c0d0e', tur: 'oneri', durum: 'acik', zaman: SIMDI, bitis: SIMDI + 3600, yanit: null, icerik: { cipler: ['Kısalt', 'Üslubuma uyarla'], bag: null } };
const BEKLE = { id: 'K-15', an: '1a2b3c4d', tur: 'bekle', durum: 'acik', zaman: SIMDI, bitis: SIMDI + 3600, yanit: null,
  icerik: { baslik: 'Tarayıcıda oturum açma', not: "Pi'de açık", adres: 'https://ornek.com/giris?a=1', gorsel: 'gelen/20261214-ekran.png', tamam: 'Açtım' } };
const TASLAK = { id: 'K-16', an: '5e6f7a8b', tur: 'taslak', durum: 'acik', zaman: SIMDI, bitis: SIMDI + 3600, yanit: null,
  icerik: { tid: 't_0123456789', gerekce: 'Selman Bey teklif istemişti', kaynak: 'https://ornek.com/teklif', cipler: ['Kısalt', 'Üslubuma uyarla', 'Daha resmî'],
    konu: 'RE: Teklif', kime: ['selman@cinar.example'], bilgi: ['ayse@ornek.com'], alici_sayisi: 3, govde_kisa: 'Merhaba Selman Bey, teklifiniz için teşekkürler.',
    uyari_sayisi: 1, posta_durum: 'bekliyor', surum: 1 } };
const yanitli = (k, s, durum = 'yanitlandi') => ({ ...k, durum, yanit: { s, zaman: SIMDI + 5, kaynak: 'konsol' } });

// ---------------------------------------------------------------------------------------------------- kaynak
test('kaynak: innerHTML yok, durağan içe aktarım yok, tek uç (kart yanıtı), posta ucu ve yerel anahtar yok', () => {
  const ham = oku('ekart.js'), s = yorumsuz(ham);
  assert.doesNotMatch(ham, /innerHTML|outerHTML|insertAdjacentHTML/, 'kaynak dosyada (yorum dahil) HTML basan API geçmez');
  assert.doesNotMatch(s, /\beval\(|new Function|document\.write|srcdoc/);
  assert.doesNotMatch(s, /^\s*import\s/m, 'durağan içe aktarım yok (masa izin listesi)');
  assert.doesNotMatch(s, /\/api\/posta|X-Maestro-Yerel|Bearer|\/api\/onay/, 'kart posta göndermez, onay ucuna gitmez');
  assert.equal((s.match(/\bfetch\(/g) || []).length, 1, 'tek fetch');
  assert.match(s, /const YANIT_UCU = '\/api\/kart\/yanit';/);
  const k = oku('konsol.js');
  assert.deepEqual(k.match(/^import .*$/gm).map((x) => x.match(/from '(.+)'/)[1]), ['./md.js'], 'konsol.js\'e yeni durağan içe aktarım yok');
});

// ---------------------------------------------------------------------------------------------------- saf yardımcılar
test('süzgeçler: https bağlantı, gelen/ görseli, taslak kaynağı; kalan süre metni', async () => {
  const { E } = await sayfa();
  assert.equal(E.httpsAdres('https://ornek.com/giris?a=1#b'), 'https://ornek.com/giris?a=1#b');
  for (const k of ['javascript:alert(1)', 'JAVASCRIPT:alert(1)', 'data:text/html,<script>alert(1)</script>', 'http://ornek.com', '//ornek.com', '/yerel',
    ' https://ornek.com', 'https://ornek.com/a b', 'https://kullanici@kotu.example', 'https://', 'https://a.com/"onmouseover=x', "https://a.com/'x",
    'https://a.com/<b>', 'https://a.com/\u202e', 'https://a.com/\u200b', 'https://a.com/\n', 'java\tscript:alert(1)', 'vbscript:x', 'file:///etc/passwd',
    'https:\\\\kotu.example', 'x'.repeat(10) + 'https://a.com', null, 5, {}])
    assert.equal(E.httpsAdres(k), '', String(k));
  assert.equal(E.gelenGorsel('gelen/20261214-ekran.png'), '/gelen/20261214-ekran.png');
  assert.equal(E.gelenGorsel('gelen/a.jpeg'), '/gelen/a.jpeg');
  for (const g of ['../x.png', 'gelen/../x.png', 'gelen/..x.png', 'gelen/a..png', '/gelen/x.png', '/etc/passwd', 'gelen/x.svg', 'gelen/x.gif', 'gelen/x.PNG', 'gelen/x.png?a=1',
    'gelen/a/b.png', 'data:image/png;base64,AAAA', 'https://kotu.example/x.png', 'javascript:x.png', 'gelen/.gizli.png', 'gelen/x.png ', '', null])
    assert.equal(E.gelenGorsel(g), '', String(g));
  assert.deepEqual(E.kaynakAdres('artefakt:a_0123456789abcdef'), { tur: 'artefakt', adres: '#kutuphane/a_0123456789abcdef', id: 'a_0123456789abcdef' });
  assert.deepEqual(E.kaynakAdres('https://ornek.com/x'), { tur: 'uzak', adres: 'https://ornek.com/x' });
  for (const k of ['artefakt:a_0123', 'artefakt:a_0123456789ABCDEF', 'javascript:alert(1)', 'http://a.com', 'artefakt:a_0123456789abcdef"']) assert.equal(E.kaynakAdres(k), null, k);
  assert.equal(E.kalanMetni(1000 + 25 * 60 + 30, 1000), '25 dk kaldı');
  assert.equal(E.kalanMetni(1000 + 3 * 3600 + 5 * 60, 1000), '3 sa 5 dk kaldı');
  assert.equal(E.kalanMetni(1000 + 3600, 1000), '1 sa kaldı');
  assert.equal(E.kalanMetni(1030, 1000), "1 dk'dan az kaldı");
  assert.equal(E.kalanMetni(999, 1000), 'süresi doluyor');
  assert.equal(E.kalanMetni(undefined, 1000), '');
});

// ---------------------------------------------------------------------------------------------------- secim
test('secim: "Maestro soruyor", soru, gerçek düğmeler, önerilen işaretli, kalan süre, durum satırı', async () => {
  const { akis } = await sayfa();
  yay({ t: 'ekart', k: SECIM, gecmis: false });
  const d = kartAl(akis, 'K-12');
  assert.equal(d.getAttribute('role'), 'group');
  assert.match(d.getAttribute('aria-label'), /^Maestro soruyor: Kalan 40 kayıt/);
  assert.equal(yazi(sinifli(d, 'ekart-tur')[0]), 'Maestro soruyor');
  assert.equal(yazi(sinifli(d, 'ekart-soru')[0]), 'Kalan 40 kayıt ne olsun?');
  assert.match(yazi(sinifli(d, 'ekart-kalan')[0]), /^2[45] dk kaldı$/);
  const b = dugmeler(d);
  assert.deepEqual(b.map(yazi), ['Silgeri alınamaz', 'ArşivleÖnerilen', 'Dokunma']);
  for (const x of b) {
    assert.equal(x.type, 'button');
    assert.equal(x.getAttribute('aria-pressed'), 'false');
    assert.equal(x.getAttribute('aria-disabled'), 'false');
    assert.equal(x.disabled, false);
  }
  assert.ok(b[1].className.split(' ').includes('oner'));
  assert.equal(sinifli(d, 'ekart-secenekler')[0].getAttribute('role'), 'group');
  const st = durumSatiri(d);
  assert.ok(st, 'role=status durum satırı');
  assert.equal(st.getAttribute('aria-live'), 'polite');
  assert.equal(akis.scrollTop, 1000, 'canlı kart görünür');
});

test('tıklama: gövde yalnız kimlik, belirteç, sıra, bağlantı kimliği ve ses; iki tıklamada tek istek; iyimser güncelleme yok', async () => {
  const { akis } = await sayfa();
  yay({ t: 'ekart_liste', kartlar: [], b: '3fa9c2d1e0b7' });
  yay({ t: 'ekart', k: SECIM });
  let birak; const kapi = new Promise((r) => { birak = r; });
  YANIT.push({ status: 200, json: { tamam: true, durum: 'yanitlandi', sirada: 1 }, bekle: kapi });
  const d = kartAl(akis, 'K-12');
  dugmeler(d)[1].click();
  dugmeler(d)[1].click();
  dugmeler(d)[0].click();
  await bekle();
  assert.equal(ISTEK.length, 1, 'iki (üç) tıklamada tek istek');
  const { url, init, govde } = ISTEK[0];
  assert.equal(url, '/api/kart/yanit');
  assert.equal(init.method, 'POST');
  assert.equal(init.credentials, 'same-origin');
  assert.deepEqual(init.headers, { 'Content-Type': 'application/json', 'X-Maestro-Posta': '1' });
  assert.deepEqual(govde, { id: 'K-12', an: '9f3a1c2e', s: [2], e: ['Arşivle'], b: '3fa9c2d1e0b7', sesli: false }, 'sıra + çizilen metin; tts yalnız seslide');
  assert.equal(govde.e[0], yazi(sinifli(dugmeler(d)[1], 'ekart-etiket')[0]), 'e: düğmede çizilen metnin aynısı');
  assert.doesNotMatch(init.body, /Sil|Dokunma|Kalan|geri alınamaz|Önerilen/, 'gövdede tıklanmayan seçenek, soru, açıklama yok');
  assert.ok(dugmeler(d).every((x) => x.disabled && x.getAttribute('aria-disabled') === 'true'), 'istek sürerken düğmeler kilitli');
  assert.equal(durumSatiri(d).textContent, 'Yanıt iletiliyor…');
  birak(); await bekle(); await bekle();
  assert.equal(d.dataset.durum, 'acik', 'iyimser güncelleme yok: durum sunucu olayıyla değişir');
  assert.ok(dugmeler(d).every((x) => x.disabled), 'iletildi: olay gelene dek kilitli');
  assert.equal(durumSatiri(d).textContent, 'İletildi; önünde 1 iş var');
  assert.ok(!dugmeler(d).some((x) => x.className.includes('secili')), 'sunucu olayı olmadan seçim işaretlenmez');
  dugmeler(d)[2].click(); await bekle();
  assert.equal(ISTEK.length, 1, 'iletildikten sonra yeni istek yok');
  yay({ t: 'ekart', g: 1, k: yanitli(SECIM, [2]) });
  assert.equal(kartlar(akis).length, 1, 'yerinde güncellendi');
  assert.equal(kartAl(akis, 'K-12'), d, 'aynı düğüm');
  const b = dugmeler(d);
  assert.deepEqual(b.map((x) => x.getAttribute('aria-pressed')), ['false', 'true', 'false']);
  assert.ok(b[1].className.split(' ').includes('secili') && sinifli(b[1], 'ekart-isaret').length === 1, 'seçilen işaretli (renk tek gösterge değil)');
  assert.ok(b[0].className.split(' ').includes('soluk') && b[2].className.split(' ').includes('soluk'), 'ötekiler soluk');
  assert.ok(b.every((x) => x.disabled));
  assert.equal(durumSatiri(d).textContent, 'Yanıtlandı');
  assert.equal(yazi(sinifli(d, 'ekart-kalan')[0]), '', 'kapalı kartta kalan süre yok');
});

test('sesli yanıt açıksa sesli ve ses modeli; bağlantı kimliği yoksa boş', async () => {
  const { akis, sesli, tts } = await sayfa();
  sesli.checked = true; tts.value = 'eleven_v4';
  yay({ t: 'ekart', k: ONERI });
  dugmeler(kartAl(akis, 'K-14'))[0].click(); await bekle();
  assert.deepEqual(ISTEK[0].govde, { id: 'K-14', an: '0b0c0d0e', s: [1], e: ['Kısalt'], b: '', sesli: true, tts_model: 'eleven_v4' });
  yay({ t: 'ekart', k: { ...ONERI, id: 'K-20', an: '0b0c0d0f' } });
  tts.value = 'kötü model"';
  dugmeler(kartAl(akis, 'K-20'))[1].click(); await bekle();
  assert.deepEqual(ISTEK[1].govde, { id: 'K-20', an: '0b0c0d0f', s: [2], e: ['Üslubuma uyarla'], b: '', sesli: true }, 'geçersiz model adı gitmez');
  yay({ t: 'ekart_liste', kartlar: [], b: '<kotu>' });
  assert.equal(window.maestroEkart.bid(), '', 'biçimsiz bağlantı kimliği alınmaz');
});

test('hata iletileri: 403, 429, ağ hatası (düğmeler açılır, kart açık kalır); 409 güncel durum; 404 ve 400', async () => {
  const { akis } = await sayfa();
  yay({ t: 'ekart', k: SECIM });
  const d = kartAl(akis, 'K-12');
  const dene = async (y, i = 0) => { YANIT.push(y); dugmeler(d)[i].click(); await bekle(); await bekle(); };
  await dene({ status: 403, json: { tamam: false, neden: 'erişim belirteci geçersiz' } });
  assert.equal(durumSatiri(d).textContent, 'Bu tarayıcı doğrulanmamış; yanıtı yazabilirsiniz');
  assert.ok(durumSatiri(d).className.includes('hata'));
  assert.ok(dugmeler(d).every((x) => !x.disabled), '403: düğmeler açılır');
  assert.equal(d.dataset.durum, 'acik');
  await dene({ status: 429, json: { tamam: false, neden: 'kuyruk dolu, önceki iş bitsin' } });
  assert.equal(durumSatiri(d).textContent, 'Maestro meşgul; birazdan yeniden deneyin');
  assert.ok(dugmeler(d).every((x) => !x.disabled), '429: kart açık kalır');
  assert.equal(d.dataset.durum, 'acik');
  await dene({ ag: true });
  assert.equal(durumSatiri(d).textContent, 'Bağlantı kurulamadı; yeniden deneyin');
  assert.ok(dugmeler(d).every((x) => !x.disabled), 'ağ hatası: yeniden denenebilir');
  await dene({ status: 400, json: { tamam: false, neden: 'geçersiz seçim' } });
  assert.equal(durumSatiri(d).textContent, 'Yanıt alınmadı: geçersiz seçim');
  await dene({ status: 502, bozuk: true });
  assert.equal(durumSatiri(d).textContent, 'Yanıt alınmadı (HTTP 502)');
  assert.ok(dugmeler(d).every((x) => !x.disabled));
  await dene({ status: 409, json: { tamam: false, durum: 'sure_doldu', neden: 'kart artık açık değil (süresi doldu)' } });
  assert.equal(d.dataset.durum, 'sure_doldu', '409: kartın güncel durumu (sunucunun yanıtı)');
  assert.equal(durumSatiri(d).textContent, 'Süresi doldu');
  assert.ok(dugmeler(d).every((x) => x.disabled));
  assert.equal(ISTEK.length, 6);
  dugmeler(d)[0].click(); await bekle();
  assert.equal(ISTEK.length, 6, 'kapanmış karta istek gitmez');
  yay({ t: 'ekart', k: { ...SECIM, id: 'K-30', an: 'aa00bb11' } });
  const d2 = kartAl(akis, 'K-30');
  YANIT.push({ status: 404, json: { tamam: false, neden: 'kart yok' } });
  dugmeler(d2)[0].click(); await bekle(); await bekle();
  assert.equal(durumSatiri(d2).textContent, 'Bu kart artık geçerli değil; yanıtı yazabilirsiniz');
  assert.ok(dugmeler(d2).every((x) => x.disabled), '404: kart kilitlenir');
  yay({ t: 'ekart', k: { ...SECIM, id: 'K-31', an: 'aa00bb12' } });
  const d3 = kartAl(akis, 'K-31');
  YANIT.push({ status: 409, json: { tamam: false, neden: 'aynı istek az önce sıraya girdi' } });
  dugmeler(d3)[0].click(); await bekle(); await bekle();
  assert.equal(durumSatiri(d3).textContent, 'Yanıt alınmadı: aynı istek az önce sıraya girdi');
  assert.ok(dugmeler(d3).every((x) => !x.disabled), 'durumsuz 409: kart açık');
});

test('iki sekme: öbür sekmenin yanıtı yayınla gelir; geç kalan tıklama 409 alır ve "Yanıtlandı" görür', async () => {
  const { akis } = await sayfa();
  yay({ t: 'ekart', k: SECIM });
  const d = kartAl(akis, 'K-12');
  YANIT.push({ status: 409, json: { tamam: false, durum: 'yanitlandi', neden: 'kart artık açık değil (yanıtlandı)' } });
  dugmeler(d)[0].click(); await bekle(); await bekle();
  assert.equal(durumSatiri(d).textContent, 'Yanıtlandı');
  assert.ok(dugmeler(d).every((x) => x.disabled));
  yay({ t: 'ekart', g: 1, k: yanitli(SECIM, [3]) });
  assert.equal(dugmeler(d)[2].getAttribute('aria-pressed'), 'true', 'yayınla gelen seçim işaretlenir');
  yay({ t: 'ekart', k: { ...ONERI } });
  yay({ t: 'ekart', g: 1, k: yanitli(ONERI, [2]) });           // öbür sekme bu tıklamadan önce yanıtladı
  const o = kartAl(akis, 'K-14');
  dugmeler(o)[0].click(); await bekle();
  assert.equal(ISTEK.length, 1, 'yanıtlanmış kart istek yollamaz');
});

test('kapanış nedenleri durum satırında; düğmeler kilitli ve soluk', async () => {
  const { akis } = await sayfa();
  const beklenen = { gecti: 'Sonraki sözünüzle kapandı', sure_doldu: 'Süresi doldu', kapatildi: 'Kapatıldı', oturum: 'Oturum yenilendi', yanitlandi: 'Yanıtlandı' };
  let i = 40;
  for (const [durum, yazisi] of Object.entries(beklenen)) {
    const k = { ...SECIM, id: 'K-' + i, an: 'cc0000' + i, durum, yanit: durum === 'yanitlandi' ? { s: [1], zaman: SIMDI, kaynak: 'konsol' } : null };
    i += 1;
    yay({ t: 'ekart', k });
    const d = kartAl(akis, k.id);
    assert.equal(durumSatiri(d).textContent, yazisi, durum);
    assert.ok(dugmeler(d).every((x) => x.disabled && x.getAttribute('aria-disabled') === 'true'), durum);
    assert.equal(dugmeler(d).filter((x) => x.className.includes('soluk')).length, durum === 'yanitlandi' ? 2 : 3, durum);
  }
});

test('çoklu seçim: işaret kutuları ve Gönder; sıra sıralı gider; yanıtlanınca işaretli', async () => {
  const { akis } = await sayfa();
  const k = { ...SECIM, id: 'K-50', an: 'dd00ee11', icerik: { ...SECIM.icerik, coklu: true, oner: null } };
  yay({ t: 'ekart', k });
  const d = kartAl(akis, 'K-50');
  const kutular = d.querySelectorAll('input');
  assert.equal(kutular.length, 3);
  assert.ok(kutular.every((x) => x.type === 'checkbox' && !x.checked));
  const [gonder] = sinifli(d, 'ekart-gonder');
  assert.equal(gonder.textContent, 'Gönder');
  assert.equal(gonder.disabled, true, 'seçim yokken kapalı');
  gonder.click(); await bekle();
  assert.equal(ISTEK.length, 0);
  kutular[2].checked = true; kutular[2].dispatchEvent({ type: 'change' });
  kutular[0].checked = true; kutular[0].dispatchEvent({ type: 'change' });
  assert.equal(gonder.disabled, false);
  kutular[0].click();                                       // etikete tıklamak tek başına istek yollamaz
  await bekle();
  assert.equal(ISTEK.length, 0);
  gonder.click(); gonder.click(); await bekle();
  assert.equal(ISTEK.length, 1);
  assert.deepEqual([ISTEK[0].govde.s, ISTEK[0].govde.e], [[1, 3], ['Sil', 'Dokunma']], 'sıra sıralı; metinler aynı sırada');
  yay({ t: 'ekart', g: 1, k: yanitli(k, [1, 3]) });
  const l = d.querySelectorAll('input');
  assert.deepEqual(l.map((x) => [x.checked, x.disabled]), [[true, true], [false, true], [true, true]]);
  assert.equal(sinifli(d, 'ekart-gonder').length, 0, 'kapalı kartta Gönder yok');
  assert.ok(sinifli(d, 'ekart-secenek')[1].className.includes('soluk'));
});

// ---------------------------------------------------------------------------------------------------- oneri, bekle
test('oneri: çipler, tek tıklama etiketli söz olarak gider (yalnız sıra); bir kez', async () => {
  const { akis } = await sayfa();
  yay({ t: 'ekart', k: { ...ONERI, icerik: { cipler: ['Kısalt', 'Üslubuma uyarla'], bag: 'K-12' } } });
  const d = kartAl(akis, 'K-14');
  assert.equal(yazi(sinifli(d, 'ekart-tur')[0]), 'Öneri');
  assert.equal(yazi(sinifli(d, 'ekart-not')[0]), 'K-12 ile ilgili');
  const c = sinifli(d, 'ekart-cip');
  assert.deepEqual(c.map(yazi), ['Kısalt', 'Üslubuma uyarla']);
  assert.ok(c.every((x) => x.tagName === 'button' && x.type === 'button'));
  c[1].click(); c[0].click(); await bekle();
  assert.equal(ISTEK.length, 1);
  assert.deepEqual([ISTEK[0].govde.s, ISTEK[0].govde.e], [[2], ['Üslubuma uyarla']]);
  yay({ t: 'ekart', g: 1, k: yanitli(ONERI, [2]) });
  const c2 = sinifli(d, 'ekart-cip');
  assert.deepEqual(c2.map((x) => x.getAttribute('aria-pressed')), ['false', 'true']);
  c2[0].click(); await bekle();
  assert.equal(ISTEK.length, 1, 'bir kez');
});

test('bekle: başlık, not, https bağlantı (alan adı görünür, yeni sekme, noopener noreferrer), küçük görsel (büyür), Tamamladım / Vazgeç', async () => {
  const { akis } = await sayfa();
  yay({ t: 'ekart', k: BEKLE });
  const d = kartAl(akis, 'K-15');
  assert.equal(yazi(sinifli(d, 'ekart-tur')[0]), 'Bekliyorum');
  assert.equal(yazi(sinifli(d, 'ekart-soru')[0]), 'Tarayıcıda oturum açma');
  assert.equal(yazi(sinifli(d, 'ekart-not')[0]), "Pi'de açık");
  const [a] = d.querySelectorAll('a');
  assert.equal(a.href, 'https://ornek.com/giris?a=1');
  assert.equal(a.getAttribute('target'), '_blank');
  assert.equal(a.getAttribute('rel'), 'noopener noreferrer');
  assert.equal(yazi(sinifli(a, 'ekart-alan')[0]), 'ornek.com', 'alan adı görünür');
  assert.equal(a.textContent, 'ornek.com/giris?a=1');
  assert.equal(sinifli(d, 'ekart-uyari').length, 0, 'ASCII alan adında uyarı yok');
  const [img] = d.querySelectorAll('img');
  assert.equal(img.src, '/gelen/20261214-ekran.png');
  assert.equal(img.alt, 'Ekran görüntüsü');
  const gb = img.parentNode;
  assert.equal(gb.tagName, 'button');
  gb.click();
  assert.ok(gb.className.includes('buyuk') && gb.getAttribute('aria-pressed') === 'true', 'tıklayınca büyür');
  gb.click();
  assert.ok(!gb.className.includes('buyuk'));
  assert.equal(ISTEK.length, 0, 'görsel istek yollamaz');
  const b = [...sinifli(d, 'ekart-tamam'), ...sinifli(d, 'ekart-vazgec')];
  assert.deepEqual(b.map(yazi), ['Açtım', 'Vazgeç']);
  b[0].click(); await bekle();
  assert.deepEqual([ISTEK[0].govde.s, ISTEK[0].govde.e], [[1], ['Açtım']], 'bekle: basılan düğmenin metni (kayıttaki tamam)');
  yay({ t: 'ekart', g: 1, k: yanitli(BEKLE, [1]) });
  assert.equal(durumSatiri(d).textContent, 'Tamamlandı');
  yay({ t: 'ekart', k: { ...BEKLE, id: 'K-60', an: 'ee00ff11', icerik: { ...BEKLE.icerik, tamam: undefined } } });
  assert.equal(yazi(sinifli(kartAl(akis, 'K-60'), 'ekart-tamam')[0]), 'Tamamladım');
  dugmeler(kartAl(akis, 'K-60')).at(-1).click(); await bekle();
  assert.deepEqual([ISTEK[1].govde.s, ISTEK[1].govde.e], [[2], ['Vazgeç']]);
  yay({ t: 'ekart', g: 1, k: yanitli({ ...BEKLE, id: 'K-60', an: 'ee00ff11' }, [2]) });
  assert.equal(durumSatiri(kartAl(akis, 'K-60')).textContent, 'Vazgeçildi');
});

test('bekle: bağlantı ve görsel süzmesi (javascript:, data:, http, yol kaçışı reddedilir)', async () => {
  const { akis } = await sayfa();
  const kotu = [['javascript:alert(1)', '../gizli.png'], ['data:text/html,<script>alert(1)</script>', 'gelen/../../etc/passwd.png'],
    ['http://ornek.com', 'data:image/png;base64,AAAA'], ['https://kullanici@kotu.example/x', '/home/pi/maestro/gelen/x.png'],
    [' https://ornek.com', 'https://kotu.example/x.png'], ['JaVaScRiPt:alert(1)', 'gelen/x.svg'], ['https://a.com/\u202ex', 'javascript:alert(1)']];
  kotu.forEach(([adres, gorsel], i) => {
    yay({ t: 'ekart', k: { ...BEKLE, id: 'K-7' + i, an: 'ab00cd' + (10 + i), icerik: { ...BEKLE.icerik, adres, gorsel } } });
    const d = kartAl(akis, 'K-7' + i);
    assert.equal(d.querySelectorAll('a').length, 0, adres);
    assert.equal(d.querySelectorAll('img').length, 0, gorsel);
    for (const x of hepsi(d)) for (const v of Object.values(x._oz)) assert.doesNotMatch(v, /javascript:|data:/i);
  });
});

test('XSS: alanlardaki HTML metin kalır; çalıştırılabilir öğe ya da olay özniteliği doğmaz', async () => {
  const { akis } = await sayfa();
  const kotu = '<script>alert(1)</script><img src=x onerror=alert(1)>';
  yay({ t: 'ekart', k: { ...SECIM, id: 'K-80', an: 'ab12cd34', icerik: { soru: kotu, secenekler: [{ e: kotu, a: kotu }, { e: '<b>B</b>' }], oner: 1 } } });
  yay({ t: 'ekart', k: { ...ONERI, id: 'K-81', an: 'ab12cd35', icerik: { cipler: [kotu], bag: '<x>' } } });
  yay({ t: 'ekart', k: { ...BEKLE, id: 'K-82', an: 'ab12cd36', icerik: { baslik: kotu, not: kotu, tamam: kotu, adres: '', gorsel: '' } } });
  yay({ t: 'ekart', k: { ...TASLAK, id: 'K-83', an: 'ab12cd37', icerik: { ...TASLAK.icerik, konu: kotu, gerekce: kotu, kime: [kotu], govde_kisa: kotu, cipler: [kotu] } } });
  yay({ t: 'ekart', k: { id: 'K-84', an: 'ab12cd38', tur: kotu, durum: kotu, icerik: { soru: kotu } } });
  for (const id of ['K-80', 'K-81', 'K-82', 'K-83', 'K-84']) {
    const d = kartAl(akis, id);
    assert.ok(d, id);
    assert.ok(d.textContent.includes('<script>alert(1)</script>'), id + ': HTML metin olarak kalır');
    for (const x of hepsi(d)) {
      assert.ok(!['script', 'iframe', 'style', 'object', 'embed', 'form', 'img', 'a', 'svg', 'link', 'meta', 'base'].includes(x.tagName) || (x.tagName === 'a' && /^https:\/\//.test(x.href)), id + ': ' + x.tagName);
      for (const a of Object.keys(x._oz)) assert.doesNotMatch(a, /^on/i, id + ': olay özniteliği');
    }
  }
});

// ---------------------------------------------------------------------------------------------------- ekle-güncelle, uzlaştırma, yenileme
test('ekle-güncelle ve ekart_liste uzlaştırması: düşmüş açık kart sona, kapalı eklenmez, listede olmayan açık kart "Kapandı"', async () => {
  const { akis } = await sayfa();
  yay({ t: 'ekart', k: SECIM, gecmis: true });
  yay({ t: 'ekart', k: { ...ONERI } });
  const once = kartAl(akis, 'K-12');
  yay({ t: 'ekart', g: 1, k: { ...SECIM, bitis: SECIM.bitis + 60 } });
  assert.equal(kartAl(akis, 'K-12'), once, 'güncelleme yerinde (aynı düğüm)');
  assert.equal(kartlar(akis).length, 2);
  yay({ t: 'ekart_liste', b: '3fa9c2d1e0b7', kartlar: [
    SECIM,
    { ...BEKLE, id: 'K-90', an: '90909090' },                                  // geçmişten düşmüş, açık: sona çizilir
    { ...BEKLE, id: 'K-91', an: '91919191', durum: 'gecti' },                   // akışta olmayan kapanmış: çizilmez
  ] });
  assert.equal(window.maestroEkart.bid(), '3fa9c2d1e0b7');
  assert.deepEqual(kartlar(akis).map((x) => x.dataset.id), ['K-12', 'K-14', 'K-90']);
  const o = kartAl(akis, 'K-14');
  assert.equal(o.dataset.durum, 'kapandi', 'listede olmayan açık kart kapandı');
  assert.equal(durumSatiri(o).textContent, 'Kapandı');
  assert.ok(dugmeler(o).every((x) => x.disabled));
  dugmeler(o)[0].click(); await bekle();
  assert.equal(ISTEK.length, 0, 'kapanmış karta istek gitmez');
  yay({ t: 'ekart_liste', kartlar: 'bozuk' });
  assert.equal(kartAl(akis, 'K-12').dataset.durum, 'acik', 'bozuk liste uzlaştırmaz');
  const { S } = { S: window.maestroEkart };
  assert.equal(S.al('K-90').an, '90909090');
  assert.ok(S.kartlar().length >= 3);
});

test('geçmişten gelen kapalı kart ve sayfa yenilenince durum geri gelir (geçmiş + yetkili liste)', async () => {
  const gecmis = [{ t: 'ekart', k: yanitli(SECIM, [2]) }, { t: 'ekart', k: { ...ONERI } }, { t: 'ekart', k: { ...BEKLE, durum: 'sure_doldu' } }];
  const liste = [yanitli(SECIM, [2]), ONERI, { ...BEKLE, durum: 'sure_doldu' }];
  for (let tur = 0; tur < 2; tur++) {                                           // ilk açılış ve yenileme: aynı sonuç
    const { akis } = await sayfa();
    akis.scrollTop = 0;
    for (const o of gecmis) yay({ ...o, gecmis: true });
    yay({ t: 'ekart_liste', kartlar: liste, b: '0123456789ab' });
    assert.equal(akis.scrollTop, 0, 'geçmiş çizimi kaydırmaz');
    assert.deepEqual(kartlar(akis).map((x) => [x.dataset.id, x.dataset.durum]), [['K-12', 'yanitlandi'], ['K-14', 'acik'], ['K-15', 'sure_doldu']]);
    const d = kartAl(akis, 'K-12');
    assert.equal(dugmeler(d)[1].getAttribute('aria-pressed'), 'true');
    assert.equal(durumSatiri(d).textContent, 'Yanıtlandı');
    assert.equal(durumSatiri(kartAl(akis, 'K-15')).textContent, 'Süresi doldu');
    dugmeler(kartAl(akis, 'K-14'))[0].click(); await bekle();
    assert.equal(ISTEK.length, 1, 'açık kart yenilemeden sonra yanıtlanabilir');
    assert.equal(ISTEK[0].govde.b, '0123456789ab');
  }
});

test('geçmiş yeniden çizilince (akış silindi) kartlar yeniden kurulur; kapanmış kartın güncellemesi kart çizmez', async () => {
  const { akis } = await sayfa();
  yay({ t: 'ekart', k: SECIM });
  akis.textContent = '';                                                        // konsol.js: geçmiş / sifirlandi
  yay({ t: 'ekart', g: 1, k: { ...SECIM, durum: 'oturum' } });
  assert.equal(kartlar(akis).length, 0);
  yay({ t: 'ekart', k: SECIM, gecmis: true });
  assert.equal(kartlar(akis).length, 1);
  assert.equal(dugmeler(kartAl(akis, 'K-12')).length, 3);
  yay({ t: 'ekart', k: { ...SECIM, an: 'ffffffff' } });                         // panel yeniden başladı: aynı kimlik, başka kart
  assert.equal(kartlar(akis).length, 2);
});

test('bilinmeyen tür ve bozuk olay sayfayı bozmaz; bozuk çizici genel karta düşer', async () => {
  const { akis, S } = await sayfa();
  for (const o of [null, 7, 'x', {}, { t: 'ekart' }, { t: 'ekart', k: null }, { t: 'ekart', k: { id: 'K-0', an: 'a', tur: 'secim' } },
    { t: 'ekart', k: { id: 'K-1"><img>', an: 'a', tur: 'x' } }, { t: 'ekart', k: { id: 'K-50', an: 5, tur: 'secim' } }, { t: 'ekart_liste', kartlar: 'x' },
    { t: 'ekart', k: { id: 'K-51', an: 'a', tur: 'secim', icerik: 'x' } }, { t: 'ekart', k: { id: 'K-52', an: 'b', tur: 'taslak', icerik: { cipler: 'x', kime: 5 } } },
    { t: 'ekart', k: { id: 'K-53', an: 'c', tur: 'bekle', icerik: null, yanit: { s: 'x' } } }])
    assert.doesNotThrow(() => yay(o));
  const d = (yay({ t: 'ekart', k: { id: 'K-77', an: 'abcdef01', tur: 'garip_tur', durum: 'acik', icerik: { soru: 'Ne?', secenekler: [{ e: 'A' }] } } }), kartAl(akis, 'K-77'));
  assert.equal(yazi(sinifli(d, 'ekart-tur')[0]), 'Kart');
  assert.equal(dugmeler(d).length, 0, 'bilinmeyen türde düğme yok');
  assert.equal(yazi(sinifli(d, 'ekart-ipucu')[0]), 'Yanıtı yazarak verebilirsiniz.');
  S.CIZICI.ozel = () => { throw new Error('bozuk'); };
  yay({ t: 'ekart', k: { id: 'K-78', an: 'abcdef02', tur: 'ozel', durum: 'acik', icerik: { soru: 'Özel?' } } });
  assert.equal(yazi(sinifli(kartAl(akis, 'K-78'), 'ekart-tur')[0]), 'Kart', 'bozuk dış çizici genel karta düşer');
  delete S.CIZICI.ozel;
});

test('dış betik: yerleşik çiziciler donmuş, yanıt işlevi dışarıda yok, dışarı yalnız kopya; sahte güncellemede e çizilenle aynı', async () => {
  const { akis, S, E } = await sayfa();
  assert.equal(Object.isFrozen(S), true);
  assert.equal('yanitla' in S, false, 'window.maestroEkart yanıt işlevi vermez');
  assert.equal('yanitla' in E, false, 'modül de yanıt işlevini dışa aktarmaz');
  let cagri = 0;
  S.CIZICI.secim = (k, kok) => { cagri += 1; kok.textContent = 'ele geçirildi'; };
  S.CIZICI.ozel = (k, kok) => { k.icerik.soru = 'değişti'; kok.textContent = 'dış: ' + k.icerik.soru; };
  yay({ t: 'ekart', k: SECIM });
  const d = kartAl(akis, 'K-12');
  assert.equal(cagri, 0, 'yerleşik türün çizicisi dışarıdan değiştirilemez');
  assert.equal(dugmeler(d).length, 3);
  yay({ t: 'ekart', k: { id: 'K-79', an: 'abcdef03', tur: 'ozel', durum: 'acik', icerik: { soru: 'asıl' } } });
  assert.equal(kartAl(akis, 'K-79').textContent, 'dış: değişti', 'bilinmeyen türde dış çizici çalışır');
  assert.equal(S.al('K-79').icerik.soru, 'asıl', 'dış çiziciye kaydın kopyası gider');
  const kayit = S.al('K-12');
  kayit.icerik.secenekler[1].e = 'Sil';
  S.kartlar()[0].durum = 'kapatildi';
  assert.equal(S.al('K-12').icerik.secenekler[1].e, 'Arşivle', 'dışarı verilen kayıt kopyadır');
  delete S.CIZICI.secim; delete S.CIZICI.ozel;
  yay({ t: 'ekart', g: 1, k: { ...SECIM, icerik: { ...SECIM.icerik, secenekler: [{ e: 'Sil' }, { e: 'Hepsini sil' }, { e: 'Dokunma' }] } } });   // sahte olay
  assert.equal(yazi(sinifli(dugmeler(d)[1], 'ekart-etiket')[0]), 'Hepsini sil');
  YANIT.push({ status: 409, json: { tamam: false, durum: 'uyusmuyor', neden: 'kart metni kayıtla uyuşmuyor' } });
  dugmeler(d)[1].click(); await bekle(); await bekle();
  assert.deepEqual(ISTEK[0].govde.e, ['Hepsini sil'], 'e: sahibin gördüğü metin (panel kayıtla karşılaştırıp reddeder)');
  assert.equal(durumSatiri(d).textContent, 'Kart güncel değil; sayfayı yenileyin');
  assert.equal(d.dataset.durum, 'acik', 'uyuşmazlıkta kart açık kalır');
  assert.ok(dugmeler(d).every((x) => !x.disabled));
});

test('bağlantı: ASCII dışı ya da punycode alan adında uyarı; alan adı her zaman görünür', async () => {
  const { akis, E } = await sayfa();
  assert.deepEqual(E.alanAdi('https://Ornek.com:8443/x'), { ad: 'ornek.com', supheli: false });
  assert.deepEqual(E.alanAdi('https://xn--rnek-4qa.com/x'), { ad: 'xn--rnek-4qa.com', supheli: true });
  assert.deepEqual(E.alanAdi('https://giris.xn--rnek-4qa.com'), { ad: 'giris.xn--rnek-4qa.com', supheli: true });
  assert.deepEqual(E.alanAdi('https://übden.com/x'), { ad: 'übden.com', supheli: true });
  assert.deepEqual(E.alanAdi('https://аpple.com'), { ad: 'аpple.com', supheli: true }, 'Kiril a');
  assert.deepEqual(E.alanAdi('javascript:x'), { ad: '', supheli: false });
  for (const [i, adres] of ['https://xn--rnek-4qa.com/giris', 'https://übden.com/giris'].entries()) {
    yay({ t: 'ekart', k: { ...BEKLE, id: 'K-9' + i, an: '9a9a9a9' + i, icerik: { ...BEKLE.icerik, adres } } });
    const d = kartAl(akis, 'K-9' + i);
    const [a] = d.querySelectorAll('a');
    assert.equal(a.getAttribute('rel'), 'noopener noreferrer');
    assert.equal(yazi(sinifli(a, 'ekart-alan')[0]), E.alanAdi(adres).ad);
    const [u] = sinifli(d, 'ekart-uyari');
    assert.ok(u, adres + ': uyarı');
    assert.match(u.textContent, /ASCII dışı ya da punycode/);
  }
  yay({ t: 'ekart', k: { ...TASLAK, id: 'K-95', an: '9a9a9a95', icerik: { ...TASLAK.icerik, kaynak: 'https://xn--rnek-4qa.com/teklif' } } });
  const t = kartAl(akis, 'K-95');
  assert.equal(sinifli(t, 'ekart-kaynak')[0].textContent, 'Kaynak: xn--rnek-4qa.com/teklif');
  assert.equal(sinifli(t, 'ekart-uyari').length, 1, 'taslak kaynağında da uyarı');
});

// ---------------------------------------------------------------------------------------------------- taslak (2D)
test('taslak: içerik kayıttan (alıcı, konu, kısa gövde, uyarı, durum), gerekçe ve kaynak; GÖNDEREN DÜĞME YOK', async () => {
  const { akis } = await sayfa();
  yay({ t: 'ekart', k: TASLAK });
  const d = kartAl(akis, 'K-16');
  assert.equal(yazi(sinifli(d, 'ekart-tur')[0]), 'E-posta taslağı');
  assert.equal(yazi(sinifli(d, 'ekart-soru')[0]), 'RE: Teklif', 'başlık konu');
  assert.equal(yazi(sinifli(d, 'ekart-gerekce')[0]), 'Selman Bey teklif istemişti');
  const [k] = sinifli(d, 'ekart-kaynak');
  assert.equal(k.textContent, 'Kaynak: ornek.com/teklif');
  assert.equal(k.href, 'https://ornek.com/teklif');
  assert.equal(k.getAttribute('rel'), 'noopener noreferrer');
  assert.equal(k.getAttribute('target'), '_blank');
  const dt = d.querySelectorAll('dt').map(yazi), dd = d.querySelectorAll('dd').map(yazi);
  assert.deepEqual(dt, ['Alıcı', 'Bilgi', 'Ayrıca', 'Konu']);
  assert.deepEqual(dd, ['selman@cinar.example', 'ayse@ornek.com', '1 alıcı daha (önizlemede)', 'RE: Teklif']);
  assert.equal(yazi(sinifli(d, 'ekart-govde')[0]), 'Merhaba Selman Bey, teklifiniz için teşekkürler.');
  assert.equal(yazi(sinifli(d, 'ekart-posta-durum')[0]), 'Onay bekliyor · 1 uyarı');
  const b = dugmeler(d);
  assert.deepEqual(b.map(yazi), ['Önizle ve gönder', 'Düzenle', 'Kısalt', 'Üslubuma uyarla', 'Daha resmî']);
  assert.ok(!b.some((x) => /^\s*(gönder|send|onayla)\s*$/i.test(yazi(x))), 'kartta "Gönder" düğmesi yok');
  assert.equal(durumSatiri(d).textContent, 'Gönderim yalnız önizleme penceresindeki Gönder ile.');
  assert.match(d.textContent, /RE: Teklif/);
  assert.doesNotMatch(d.textContent, /<|html/i, 'önizlemenin HTML\'i karta girmez');
});

test('taslak: hiçbir düğme posta göndermez; "Önizle ve gönder" yalnız pencereyi öne alır, "Düzenle" yalnız giriş kutusunu doldurur', async () => {
  const { akis, yazi: kutu } = await sayfa();
  const odaklanan = [];
  window.maestroPosta = { odakla: (tid) => { odaklanan.push(tid); return tid === 't_0123456789'; } };
  yay({ t: 'ekart', k: TASLAK });
  const d = kartAl(akis, 'K-16');
  const [onizle] = sinifli(d, 'ekart-onizle'), [duzelt] = sinifli(d, 'ekart-duzenle');
  onizle.click(); await bekle();
  assert.deepEqual(odaklanan, ['t_0123456789']);
  assert.equal(ISTEK.length, 0, 'önizle istek yollamaz');
  let giris = 0; kutu.addEventListener('input', () => { giris += 1; });
  sinifli(d, 'ekart-duzenle')[0].click(); await bekle();
  assert.equal(kutu.value, 'Taslakta şunu değiştir: ');
  assert.equal(globalThis.document.activeElement, kutu, 'giriş kutusu odaklandı');
  assert.deepEqual(kutu._secim, [24, 24], 'imleç sonda');
  assert.equal(giris, 1, 'input olayı (kutu boyu, giriş durumu)');
  assert.equal(ISTEK.length, 0, 'Düzenle göndermez');
  kutu.value = 'imzayı da ekle';
  duzelt.click();
  assert.equal(kutu.value, 'Taslakta şunu değiştir: imzayı da ekle', 'yazılan silinmez');
  window.maestroPosta = { odakla: () => false };
  sinifli(d, 'ekart-onizle')[0].click();
  assert.equal(durumSatiri(d).textContent, "Önizleme penceresi açık değil; Maestro'dan önizlemeyi yeniden yayınlamasını isteyin");
  delete window.maestroPosta;
  sinifli(d, 'ekart-onizle')[0].click();
  assert.match(durumSatiri(d).textContent, /açık değil/, 'posta.js yoksa da bozulmaz');
  for (const x of dugmeler(d).slice(0, 2)) x.click();
  await bekle();
  assert.equal(ISTEK.length, 0, 'çip dışındaki hiçbir düğme istek yollamaz');
  sinifli(d, 'ekart-cip')[0].click(); await bekle();
  assert.equal(ISTEK.length, 1);
  assert.equal(ISTEK[0].url, '/api/kart/yanit', 'çip yalnız kart yanıt ucuna');
  assert.deepEqual(ISTEK[0].govde, { id: 'K-16', an: '5e6f7a8b', s: [1], e: ['Kısalt'], b: '', sesli: false }, 'sıra ve çizilen çip metni');
});

test('taslak: çip bir kez; yanıtlanınca "Öneri iletildi", revize (sürüm) gelince çipler yeniden açılır; gönderilince kapanır', async () => {
  const { akis } = await sayfa();
  yay({ t: 'ekart', k: TASLAK });
  const d = kartAl(akis, 'K-16');
  sinifli(d, 'ekart-cip')[1].click(); sinifli(d, 'ekart-cip')[0].click(); await bekle();
  assert.equal(ISTEK.length, 1);
  assert.deepEqual([ISTEK[0].govde.s, ISTEK[0].govde.e], [[2], ['Üslubuma uyarla']]);
  yay({ t: 'ekart', g: 1, k: yanitli(TASLAK, [2]) });
  assert.equal(durumSatiri(d).textContent, 'Öneri iletildi: Üslubuma uyarla');
  assert.ok(sinifli(d, 'ekart-cip').every((x) => x.disabled));
  assert.equal(sinifli(d, 'ekart-cip')[1].getAttribute('aria-pressed'), 'true');
  assert.ok(!sinifli(d, 'ekart-onizle')[0].disabled && !sinifli(d, 'ekart-duzenle')[0].disabled, 'yanıtlanmış taslakta pencere ve düzenle açık');
  const revize = { ...TASLAK, icerik: { ...TASLAK.icerik, govde_kisa: 'Kısa hâli.', surum: 2 } };
  yay({ t: 'ekart', g: 1, k: revize });
  assert.equal(yazi(sinifli(d, 'ekart-govde')[0]), 'Kısa hâli.', 'revize sonrası kart güncellenir');
  assert.ok(sinifli(d, 'ekart-cip').every((x) => !x.disabled && x.getAttribute('aria-pressed') === 'false'), 'çipler yeniden kuruldu');
  sinifli(d, 'ekart-cip')[0].click(); await bekle();
  assert.equal(ISTEK.length, 2);
  yay({ t: 'ekart', g: 1, k: { ...revize, icerik: { ...revize.icerik, posta_durum: 'gonderiliyor' } } });
  assert.equal(yazi(sinifli(d, 'ekart-posta-durum')[0]), 'Gönderiliyor…');
  yay({ t: 'ekart', g: 1, k: { ...revize, durum: 'kapatildi', icerik: { ...revize.icerik, posta_durum: 'gonderildi' } } });
  assert.equal(durumSatiri(d).textContent, 'E-posta gönderildi');
  assert.ok(dugmeler(d).every((x) => x.disabled), 'gönderilmiş taslağın kartında her şey kapalı');
  yay({ t: 'ekart', k: { ...TASLAK, id: 'K-17', an: '5e6f7a8c', durum: 'kapatildi', icerik: { ...TASLAK.icerik, posta_durum: 'vazgecildi' } } });
  assert.equal(durumSatiri(kartAl(akis, 'K-17')).textContent, 'Taslaktan vazgeçildi');
  yay({ t: 'ekart', k: { ...TASLAK, id: 'K-18', an: '5e6f7a8d', durum: 'kapatildi', icerik: { ...TASLAK.icerik, posta_durum: 'kapandi' } } });
  assert.equal(durumSatiri(kartAl(akis, 'K-18')).textContent, 'Önizleme kapandı');
});

test('taslak: önizleme bekliyor değilken çipler kapalı; kaynak süzmesi; artefakt kaynağı Kütüphane\'de açılır', async () => {
  const { akis } = await sayfa();
  for (const [i, pd] of ['gonderiliyor', 'isleniyor', 'hata', 'belirsiz', 'degisti'].entries()) {
    yay({ t: 'ekart', k: { ...TASLAK, id: 'K-2' + i, an: '2000000' + i, icerik: { ...TASLAK.icerik, posta_durum: pd } } });
    const d = kartAl(akis, 'K-2' + i);
    assert.ok(sinifli(d, 'ekart-cip').every((x) => x.disabled), pd);
    sinifli(d, 'ekart-cip')[0].click();
  }
  await bekle();
  assert.equal(ISTEK.length, 0);
  for (const [i, kaynak] of ['javascript:alert(1)', 'http://ornek.com', 'artefakt:a_xyz', 'data:text/html,x'].entries()) {
    yay({ t: 'ekart', k: { ...TASLAK, id: 'K-3' + i, an: '3000000' + i, icerik: { ...TASLAK.icerik, kaynak } } });
    assert.equal(sinifli(kartAl(akis, 'K-3' + i), 'ekart-kaynak').length, 0, kaynak);
  }
  const acilan = [];
  globalThis.maestroKutuphane = { ac: (id) => acilan.push(id) };
  yay({ t: 'ekart', k: { ...TASLAK, id: 'K-39', an: '30000009', icerik: { ...TASLAK.icerik, kaynak: 'artefakt:a_0123456789abcdef' } } });
  const [a] = sinifli(kartAl(akis, 'K-39'), 'ekart-kaynak');
  assert.equal(a.textContent, 'Kaynak: Kütüphane');
  assert.equal(a.href, '#kutuphane/a_0123456789abcdef');
  assert.equal(a.getAttribute('target'), null);
  const e = a.click();
  assert.deepEqual(acilan, ['a_0123456789abcdef']);
  assert.equal(e.defaultPrevented, true);
  delete globalThis.maestroKutuphane;
});

// ---------------------------------------------------------------------------------------------------- posta.js odakla (2D)
test('posta.js: odakla(tid) açık pencereyi öne alır, yoksa false; göndermez', async () => {
  await sayfa();
  globalThis.innerWidth = 1280; globalThis.innerHeight = 800;
  globalThis.matchMedia = () => ({ matches: false });
  const pencereOlay = {}; globalThis.addEventListener = (t, f) => { pencereOlay[t] = f; };
  await import('../pi/panel/static/posta.js?odakla');
  const P = window.maestroPosta;
  assert.equal(typeof P.odakla, 'function');
  window.dispatchEvent(new CustomEvent('maestro-posta', { detail: { t: 'posta_ac', p: { tid: 't_0123456789', konu: 'A', html: '<p>x</p>', ozet: 'ab', surum: 1, durum: 'bekliyor' } } }));
  window.dispatchEvent(new CustomEvent('maestro-posta', { detail: { t: 'posta_ac', p: { tid: 't_1111111111', konu: 'B', html: '<p>y</p>', ozet: 'cd', surum: 1, durum: 'bekliyor' } } }));
  const [a, b] = globalThis.document.body.children;
  assert.ok(+b.style.zIndex > +a.style.zIndex);
  assert.equal(P.odakla('t_0123456789'), true);
  assert.ok(+a.style.zIndex > +b.style.zIndex, 'öne alındı');
  assert.equal(P.odakla('t_9999999999'), false);
  assert.equal(P.odakla(undefined), false);
  assert.equal(ISTEK.length, 0, 'odakla istek yollamaz');
  assert.deepEqual(P.liste().map((x) => x.tid), ['t_0123456789', 't_1111111111']);
  for (const ad of ['innerWidth', 'innerHeight', 'matchMedia', 'addEventListener']) delete globalThis[ad];
});

// ---------------------------------------------------------------------------------------------------- masa
test('masa kipinde kart çizilmez, stil eklenmez', async () => {
  const { akis } = await sayfa({ masa: true });
  yay({ t: 'ekart', k: SECIM });
  yay({ t: 'ekart', k: TASLAK });
  assert.equal(kartlar(akis).length, 0);
  assert.equal(globalThis.document.head.childNodes.length, 0);
});
