// kutuphane_sayfa.test.mjs — Kütüphane ve MCP sayfalarının saf bölümleri + sohbetteki artefakt kartı (2026-12-10).
//   md.js        tutamaç bulma (akışta yarım tutamaç dahil), kart modeli, kartın ve çipin çizimi (sahte DOM), kart belleği, hata yedeği
//   kutuphane.js adres, süzgeç → sorgu, kart birleştirme, süzgeç seçenekleri, görünüm seçimi, indirme listesi, tablo ızgarası modeli
//   mcp.js       adres, özet, satır modeli, giriş gerekenler
// Çalıştırma: node --test sunucu/posta/kutuphane_sayfa.test.mjs
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

// ---------------------------------------------------------------------------------------------------- sahte DOM (md_gosterim.test.mjs ile aynı kalıp)
class Dugum {
  constructor(ad, metin) {
    this.tagName = ad; this.localName = ad; this.childNodes = []; this.parentNode = null; this._oz = {}; this._olay = {}; this.dataset = {};
    this.style = { setProperty() {} }; if (ad === '#text') this._metin = String(metin);
    const d = this; this.classList = { add: (...s) => { d.className = [...new Set([...d.className.split(' ').filter(Boolean), ...s])].join(' '); },
      remove: (...s) => { d.className = d.className.split(' ').filter((x) => x && !s.includes(x)).join(' '); }, contains: (s) => d.className.split(' ').includes(s) };
    this.className = '';
  }
  get children() { return this.childNodes.filter((c) => c.tagName !== '#text'); }
  get lastElementChild() { const c = this.children; return c[c.length - 1] || null; }
  get textContent() { return this.tagName === '#text' ? this._metin : this.childNodes.map((c) => c.textContent).join(''); }
  set textContent(v) { for (const c of this.childNodes) c.parentNode = null; this.childNodes = v === '' || v == null ? [] : [Object.assign(new Dugum('#text', v), { parentNode: this })]; }
  append(...l) { for (let n of l) { if (typeof n === 'string') n = new Dugum('#text', n); if (n.parentNode) n.remove(); n.parentNode = this; this.childNodes.push(n); } }
  remove() { const p = this.parentNode; if (p) { p.childNodes = p.childNodes.filter((c) => c !== this); this.parentNode = null; } }
  replaceChildren(...l) { this.textContent = ''; this.append(...l); }
  replaceChild(yeni, eski) { const i = this.childNodes.indexOf(eski); assert.ok(i >= 0); if (yeni.parentNode) yeni.remove(); eski.parentNode = null; yeni.parentNode = this; this.childNodes[i] = yeni; }
  setAttribute(a, v) { this._oz[a] = String(v); } getAttribute(a) { return this._oz[a] ?? null; } removeAttribute(a) { delete this._oz[a]; }
  addEventListener(t, f) { (this._olay[t] ||= []).push(f); }
  tikla() { for (const f of this._olay.click || []) f({}); }
  querySelectorAll(s) { const l = []; const gez = (d) => { for (const c of d.children) { if (s === '*' || c.tagName === s) l.push(c); gez(c); } }; gez(this); return l; }
}
globalThis.document = { createElement: (ad) => new Dugum(ad), createElementNS: (_, ad) => new Dugum(ad), createTextNode: (m) => new Dugum('#text', m),
  head: new Dugum('head'), addEventListener() {}, removeEventListener() {} };   // body yok: kutuphane.js / mcp.js sayfayı kurmaz, yalnız saf bölüm yüklenir

globalThis.maestroGenel = { saat: 'Europe/Istanbul', is: 'Europe/Istanbul', ana_pc: 'Ana PC' };   // beklenen saatler bu dilimde: makinenin dilimine bağlı kalmasın
const MD = await import('../pi/panel/static/md.js');
const KT = await import('../pi/panel/static/kutuphane.js');
const MC = await import('../pi/panel/static/mcp.js');
const { mdSatirIci, mdCiz, artefaktBul, artefaktKimligi, artefaktKartModeli, artefaktAltYazi, artefaktKartGetir, artefaktBellekSil, boyutYazi, goreliZaman, SINIR } = MD;

const A1 = 'a_0a1b2c3d4e5f6071', A2 = 'a_1a2b3c4d5e6f7081', SIMDI = Date.parse('2026-12-09T22:12:31+03:00');
const KART = { id: A1, baslik: 'Aralık Tahsilat Raporu', tur: 'belge-pdf', tur_adi: 'PDF belge', ozet: 'rapor | 2 sayfa | Aralık tahsilatı %91.',
  ajan: { key: 'ceyda', ad: 'Ceyda SOLMAZ', avatar_url: 'https://ortak.ornek.com/genel/avatar/ceyda.jpg' }, sirket: 'Örnek Lojistik A.Ş.', etiketler: ['tahsilat', 5, ''], gorev: 'ABC-12',
  gorev_url: 'https://engine.ornek.com/ABC/issues/ABC-12', cari: null, surum: 2, guncelleme: '2026-12-09T22:00:31+03:00', boyut: 49840, sayfa: 2, bicimler: ['pdf', 'docx', '../x'],
  onizleme_url: `/api/ortak/kutuphane/${A1}/onizleme?surum=2`, durum: 'yayinda', genel: false };
const hepsi = (kok) => [kok, ...kok.querySelectorAll('*')];
const sinifli = (kok, s) => hepsi(kok).filter((d) => d.className.split(' ').includes(s));
const bekle = () => new Promise((r) => setTimeout(r, 5));
let istekler = [];
function fetchKur(yanit) { istekler = []; artefaktBellekSil(); globalThis.fetch = async (yol) => { istekler.push(String(yol)); return yanit(String(yol)); }; }
const tamam = (kart) => ({ ok: true, status: 200, json: async () => ({ tamam: true, kart }) });

// ==================================================================================================== md.js: tutamaç
test('tutamaç: tam kimlik tanınır, yarım / bozuk olan tanınmaz', () => {
  assert.equal(artefaktKimligi('artefakt:' + A1), A1);
  assert.equal(artefaktKimligi(`https://maestro.ornek.com/#kutuphane/${A1}`), A1);
  assert.equal(artefaktKimligi(`http://127.0.0.1:8081/?x=1#kutuphane/${A1}`), A1);
  assert.equal(artefaktKimligi(A1), A1);
  for (const kotu of ['artefakt:a_0a1b', 'artefakt:a_0A1B2C3D4E5F6071', `artefakt:${A1}0`, `https://kotu.ornek/sayfa#kutuphane/${A1}`, `javascript:alert(1)#kutuphane/${A1}`, 'artefakt:a_zzzzzzzzzzzzzzzz', '', null])
    assert.equal(artefaktKimligi(kotu), '', String(kotu));
  assert.deepEqual(artefaktBul(`Rapor artefakt:${A1}, tablo artefakt:${A2}; yine artefakt:${A1} ve https://maestro.ornek.com/#kutuphane/${A2}`), [A1, A2]);
  assert.deepEqual(artefaktBul(`yarım artefakt:a_0a1b2c3d ve uzun artefakt:${A1}ff ve bitişik xartefakt:${A1}`), [], 'yarım, fazla uzun ve kelimeye bitişik tutamaç sayılmaz');
});

test('satır içi: çıplak tutamaç, ters tırnaklı tutamaç, derin bağlantı ve adlı bağlantı artefakt parçası olur', () => {
  const p = mdSatirIci(`Hazır: artefakt:${A1}. Ayrıca \`artefakt:${A2}\`, https://maestro.ornek.com/#kutuphane/${A1} ve [rapor](https://maestro.ornek.com/#kutuphane/${A2}).`);
  assert.deepEqual(p.filter((x) => x.t === 'artefakt'), [{ t: 'artefakt', id: A1 }, { t: 'artefakt', id: A2 }, { t: 'artefakt', id: A1 }, { t: 'artefakt', id: A2, ad: 'rapor' }]);
  assert.equal(p[0].v, 'Hazır: ');
  assert.equal(p[2].v, '. Ayrıca ', 'tutamaçtan sonraki nokta metinde kalır');
  assert.deepEqual(mdSatirIci('`artefakt:a_0a1b`').map((x) => x.t), ['kod'], 'yarım tutamaç ters tırnakta kod olarak kalır');
  assert.deepEqual(mdSatirIci('`kod` ve artefakt:a_0a1b2c3d4e5f607').map((x) => x.t), ['kod', 'metin'], '15 haneli kimlik düz metindir');
  assert.deepEqual(mdSatirIci('[x](https://ornek.com/#kutuphane)').map((x) => x.t), ['bag'], 'kimliksiz bağlantı olağan bağlantıdır');
});

// ==================================================================================================== md.js: kart modeli
test('kart modeli: alanlar düz metne iner, güvensiz adresler atılır', () => {
  const m = artefaktKartModeli(KART, SIMDI);
  assert.deepEqual([m.id, m.baslik, m.turAdi, m.turRenk, m.simge, m.turUzun, m.surumYazi, m.zaman, m.boyut, m.sayfa], [A1, 'Aralık Tahsilat Raporu', 'PDF', 'pdf', 'belge', 'PDF belge', 'v2', '12 dk önce', '49 KB', '2 sayfa']);
  assert.deepEqual(m.ajan, { key: 'ceyda', ad: 'Ceyda SOLMAZ', basHarf: 'CS', avatar: 'https://ortak.ornek.com/genel/avatar/ceyda.jpg' });
  assert.equal(m.onizleme, KART.onizleme_url);
  assert.deepEqual([m.etiketler, m.bicimler, m.gorev, m.gorevUrl, m.arsiv], [['tahsilat'], ['pdf', 'docx'], 'ABC-12', KART.gorev_url, false]);
  assert.equal(artefaktAltYazi(m), 'Ceyda SOLMAZ · v2 · 12 dk önce');
  const k = artefaktKartModeli({ ...KART, tur: 'uydurma', ajan: { ad: 'x', avatar_url: 'javascript:alert(1)' }, onizleme_url: 'https://kotu.ornek/x.webp', gorev: '<b>', gorev_url: 'javascript:1', surum: -3, sayfa: 'iki',
    durum: 'arsiv', baslik: '' }, SIMDI);
  assert.deepEqual([k.tur, k.turAdi, k.ajan.avatar, k.onizleme, k.gorev, k.gorevUrl, k.surumYazi, k.sayfa, k.arsiv, k.baslik], ['diger', 'Dosya', '', '', '', '', 'v1', '', true, 'Adsız belge']);
  assert.equal(artefaktKartModeli({ ...KART, onizleme_url: `/api/ortak/kutuphane/${A2}/onizleme` }, SIMDI).onizleme, '', 'başka artefaktın önizlemesi kabul edilmez');
  for (const kotu of [null, 'x', {}, { id: 'a_1' }, { id: '../x' }]) assert.equal(artefaktKartModeli(kotu, SIMDI), null);
});

test('boyut ve göreli zaman', () => {
  assert.deepEqual([0, 512, 1024, 49840, 1048576, 1258291, 73400320].map(boyutYazi), ['0 B', '512 B', '1 KB', '49 KB', '1 MB', '1,2 MB', '70 MB']);
  assert.deepEqual([-1, NaN, 'x', null].map(boyutYazi), ['', '', '', '0 B']);
  const once = (dk) => new Date(SIMDI - dk * 60000).toISOString();
  assert.deepEqual([0, 1, 59, 60, 1439, 1440, 2880, 60 * 24 * 29].map((dk) => goreliZaman(once(dk), SIMDI)), ['az önce', '1 dk önce', '59 dk önce', '1 sa önce', '23 sa önce', 'dün', '2 gün önce', '29 gün önce']);
  assert.equal(goreliZaman('2026-10-01T10:00:00+03:00', SIMDI), '01.10.2026');
  assert.equal(goreliZaman('bozuk', SIMDI), '');
  assert.equal(goreliZaman(new Date(SIMDI + 60000).toISOString(), SIMDI), 'az önce', 'saat farkı: gelecekteki an "az önce"');
});

// ==================================================================================================== md.js: kartın çizimi
test('sohbet: tek başına tutamaç kart olur; kart panelin vekil ucundan gelir ve belleğe alınır', async () => {
  fetchKur(() => tamam(KART));
  const kap = new Dugum('div');
  mdCiz(kap, `Raporu hazırladım.\n\nartefakt:${A1}\n\nBaşka bir şey?`);
  const kart = sinifli(kap, 'g-artefakt');
  assert.equal(kart.length, 1);
  assert.equal(kart[0].dataset.durum, 'bekliyor', 'veri gelene dek iskelet (aynı ölçü: yerleşim oynamaz)');
  assert.equal(kart[0].tagName, 'button');
  await bekle();
  assert.deepEqual(istekler, [`/api/ortak/kutuphane/${A1}/kart`]);
  assert.equal(kart[0].dataset.durum, 'hazir');
  assert.equal(kart[0].dataset.tur, 'pdf');
  assert.equal(sinifli(kart[0], 'g-artefakt-baslik')[0].textContent, 'Aralık Tahsilat Raporu');
  assert.equal(sinifli(kart[0], 'g-artefakt-tur')[0].textContent, 'PDF');
  assert.match(sinifli(kart[0], 'g-artefakt-ayrinti')[0].textContent, /^Ceyda SOLMAZ · v2 · /);
  assert.equal(hepsi(kart[0]).filter((d) => d.tagName === 'img')[0].src, KART.onizleme_url);
  mdCiz(kap, `Raporu hazırladım.\n\nartefakt:${A1}\n\nBaşka bir şey? Evet.`);
  assert.equal(sinifli(kap, 'g-artefakt')[0], kart[0], 'değişmeyen blok aynı düğümde kalır (kart yeniden yüklenmez)');
  const kap2 = new Dugum('div');
  mdCiz(kap2, `Aynı belge: artefakt:${A1}`);
  await bekle();
  assert.equal(istekler.length, 1, 'aynı tutamaç başka iletide: bellekten');
  assert.equal(sinifli(kap2, 'g-artefakt').length, 1, 'cümle içindeki tutamaç: çip + altında kart');
  const cip = sinifli(kap2, 'g-artefakt-cip');
  assert.equal(cip.length, 1);
  assert.equal(sinifli(cip[0], 'g-artefakt-cip-ad')[0].textContent, 'Aralık Tahsilat Raporu');
  assert.equal(sinifli(cip[0], 'g-artefakt-cip-surum')[0].textContent, 'v2');
});

test('sohbet: tıklayınca Kütüphane görüntüleyicisi yerinde açılır (yeni sekme yok)', async () => {
  fetchKur(() => tamam(KART));
  const acilan = [];
  globalThis.maestroKutuphane = { ac: (id) => acilan.push(id) };
  const kap = new Dugum('div');
  mdCiz(kap, `artefakt:${A1}\n\nBkz. artefakt:${A2} dosyası.`);
  sinifli(kap, 'g-artefakt')[0].tikla();
  sinifli(kap, 'g-artefakt-cip')[0].tikla();
  assert.deepEqual(acilan, [A1, A2]);
  assert.equal(hepsi(kap).filter((d) => d.tagName === 'a').length, 0, 'kart ve çip bağlantı değil düğmedir');
  delete globalThis.maestroKutuphane;
  globalThis.location = { hash: '' };
  sinifli(kap, 'g-artefakt')[0].tikla();
  assert.equal(globalThis.location.hash, '#kutuphane/' + A1, 'Kütüphane sayfası yüklü değilse adres çubuğu');
  delete globalThis.location;
});

test('sohbet: kart alınamazsa düz çip / iskelet kalır, hiçbir şey patlamaz', async () => {
  for (const [ad, yanit, durum] of [['ağ hatası', () => { throw new Error('ağ yok'); }, 'hata'], ['servis yok', () => ({ ok: false, status: 502, json: async () => ({ tamam: false }) }), 'hata'],
    ['bulunamadı', () => ({ ok: false, status: 404, json: async () => ({}) }), 'yok'], ['bozuk yanıt', () => ({ ok: true, status: 200, json: async () => ({ kart: { id: A2 } }) }), 'hata'],
    ['JSON değil', () => ({ ok: true, status: 200, json: async () => { throw new Error('x'); } }), 'hata']]) {
    fetchKur(yanit);
    const kap = new Dugum('div');
    mdCiz(kap, `artefakt:${A1}\n\nAyrıntı: artefakt:${A1} içinde.`);
    await bekle();
    const kart = sinifli(kap, 'g-artefakt')[0];
    assert.equal(kart.dataset.durum, durum, ad);
    assert.match(sinifli(kart, 'g-artefakt-ayrinti')[0].textContent, /a_0a1b…6071$/, ad + ': kimliğin kısası görünür');
    assert.equal(sinifli(kart, 'g-artefakt-baslik')[0].textContent, 'Belge', ad);
    assert.equal(sinifli(kap, 'g-artefakt-cip')[0].textContent, 'belge', ad + ': çip düz kalır');
  }
  assert.equal(await artefaktKartGetir(A1), null);
});

test('sohbet: akışta yarım tutamaç düz metindir; tamamlanınca kart bir kez kurulur', async () => {
  fetchKur(() => tamam(KART));
  const metin = `Tahsilat raporu hazır.\n\nartefakt:${A1}\n\nDüzeltme isterseniz karttan not yazın.`, kap = new Dugum('div');
  const tam = metin.indexOf(A1) + A1.length;
  let ilkKart = null;
  for (let i = 1; i <= metin.length; i++) {
    mdCiz(kap, metin.slice(0, i));
    const kart = sinifli(kap, 'g-artefakt');
    if (i < tam) { assert.equal(kart.length, 0, `${i}. harfte kart olmamalı`); if (i > metin.indexOf('artefakt:') + 10) assert.match(kap.textContent, /artefakt:a_[0-9a-f]*$/, 'yarım tutamaç yazı olarak görünür'); }
    else { assert.equal(kart.length, 1); ilkKart = ilkKart || kart[0]; assert.equal(kart[0], ilkKart, 'kart akışın kalanında aynı düğüm'); }
  }
  await bekle();
  assert.equal(istekler.length, 1, 'akış boyunca tek kart isteği');
  assert.equal(sinifli(kap, 'g-artefakt-cip').length, 0);
});

test('sohbet: aynı belge hem cümlede hem kendi satırında geçerse kart bir kez çizilir', async () => {
  fetchKur(() => tamam(KART));
  const kap = new Dugum('div');
  mdCiz(kap, `Raporu Kütüphane'ye koydum: artefakt:${A1} (not yazabilirsiniz).

artefakt:${A1}

Yine artefakt:${A1} ve ayrıca artefakt:${A2} var.

artefakt:${A1}`);
  const kartlar = sinifli(kap, 'g-artefakt');
  assert.deepEqual(kartlar.map((k) => k.dataset.artefakt), [A1, A2], 'belge başına tek kart: kendi satırındaki tutamaç kartı taşır, cümledeki çip kalır');
  assert.equal(sinifli(kap, 'g-artefakt-cip').length, 4, 'cümlelerdeki üç çip + yinelenen tek başına tutamaç çipe iner (içerik kaybolmaz)');
  assert.equal(kap.children[0].tagName, 'p', 'kartı aşağıda çizilecek cümle olağan paragraf kalır');
  assert.equal(kap.children[1].className, 'g-artefaktlar');
  const ilk = kartlar[0];
  mdCiz(kap, `Raporu Kütüphane'ye koydum: artefakt:${A1} (not yazabilirsiniz).

artefakt:${A1}

Yine artefakt:${A1} ve ayrıca artefakt:${A2} var.

artefakt:${A1}

Bitti.`);
  assert.equal(sinifli(kap, 'g-artefakt')[0], ilk, 'yeniden çizimde kart aynı düğüm');
  assert.equal(sinifli(kap, 'g-artefakt').length, 2);
  await bekle();
});

test('sohbet: kart sayısı sınırlıdır; listede ve tabloda tutamaç çip olur', async () => {
  fetchKur((yol) => tamam({ ...KART, id: yol.split('/')[4] }));
  const idler = Array.from({ length: 20 }, (_, i) => 'a_' + String(i).padStart(16, '0'));
  const kap = new Dugum('div');
  mdCiz(kap, idler.map((id) => 'artefakt:' + id).join('\n\n'));
  assert.equal(sinifli(kap, 'g-artefakt').length, SINIR.artefakt, 'ileti başına kart sınırı');
  const kap2 = new Dugum('div');
  mdCiz(kap2, idler.slice(0, 7).map((id) => 'artefakt:' + id).join(' '));
  assert.equal(sinifli(kap2, 'g-artefakt').length, SINIR.artefaktBlok, 'blok başına kart sınırı');
  const kap3 = new Dugum('div');
  mdCiz(kap3, `- artefakt:${A1}\n- **Tablo:** artefakt:${A2}\n\n| Belge | Tutamaç |\n|---|---|\n| Rapor | artefakt:${A1} |\n\n> artefakt:${A2}`);
  assert.equal(sinifli(kap3, 'g-artefakt-cip').length, 3, 'liste ve tabloda çip');
  assert.equal(sinifli(kap3, 'g-artefakt').length, 1, 'alıntının içindeki paragraf kart olur');
  await bekle();
});

test('md.js başka modül içe almaz (masa bağlantısı yalnız /md.js alabilir) ve kart innerHTML kullanmaz', () => {
  const kaynak = readFileSync(new URL('../pi/panel/static/md.js', import.meta.url), 'utf8');
  assert.doesNotMatch(kaynak, /^\s*import\s/m);
  assert.doesNotMatch(kaynak, /\.innerHTML\s*=|insertAdjacentHTML|document\.write/);
  for (const [ad, yeniSekme] of [['kutuphane.js', 1], ['mcp.js', 0]]) {
    const k = readFileSync(new URL('../pi/panel/static/' + ad, import.meta.url), 'utf8');
    assert.ok(!/\.innerHTML\s*=|insertAdjacentHTML|document\.write|window\.open\(/.test(k), ad + ': veri HTML olarak basılmaz, pencere açılmaz');
    assert.equal((k.match(/target: '_blank'/g) || []).length, yeniSekme, ad + ': belge yeni sekmede açılmaz (tek dış bağlantı: Engine görevi)');
  }
});

// ==================================================================================================== kutuphane.js
test('kütüphane: adres çubuğu', () => {
  assert.deepEqual(KT.rotaCoz('#kutuphane'), { id: '' });
  assert.deepEqual(KT.rotaCoz('#kutuphane/'), { id: '' });
  assert.deepEqual(KT.rotaCoz('#kutuphane/' + A1), { id: A1 });
  for (const h of ['', '#ofis', '#kutuphanem', '#kutuphane/a_123', '#kutuphane/' + A1 + '/x', '#kutuphane/../x']) assert.equal(KT.rotaCoz(h), null, h);
  assert.equal(KT.rotaYaz(A1), '#kutuphane/' + A1);
  assert.equal(KT.rotaYaz(''), '#kutuphane');
  assert.equal(KT.rotaYaz('../x'), '#kutuphane');
});

test('kütüphane: süzgeç → sorgu', () => {
  assert.equal(KT.sorguKur({}), '');
  assert.equal(KT.sorguKur({ tur: '', sirket: '', ajan: '', q: '   ', arsiv: false, sayfa: 1 }), '');
  assert.equal(KT.sorguKur({ tur: 'belge-pdf', sirket: ' Örnek A.Ş. ', ajan: 'ceyda', q: '  aralık   tahsilat ', arsiv: true, sayfa: 3 }),
    '?tur=belge-pdf&sirket=%C3%96rnek+A.%C5%9E.&ajan=ceyda&q=aral%C4%B1k+tahsilat&durum=arsiv&sayfa=3');
  assert.equal(KT.sorguKur({ tur: 'uydurma', ajan: '../ceyda', sayfa: 0, q: 'x'.repeat(300) }), '?q=' + 'x'.repeat(120), 'bilinmeyen tür ve bozuk ajan yazılmaz; arama kısaltılır');
  assert.equal(KT.suzgecDolu({ tur: '', sirket: '', ajan: '', q: ' ', arsiv: false }), false);
  assert.equal(KT.suzgecDolu({ q: 'x' }), true);
  assert.equal(KT.suzgecDolu({ arsiv: true }), true);
  assert.deepEqual([KT.sayacYazi(0, false), KT.sayacYazi(0, true), KT.sayacYazi(41, true)], ['belge yok', 'eşleşen belge yok', '41 belge']);
});

test('kütüphane: sayfalar birleşir, süzgeç seçenekleri birikir', () => {
  const k = (id, ek) => ({ ...KART, id, ...ek });
  const b = KT.kartlariBirlestir([k(A1, { surum: 1 }), k(A2)], [k(A1, { surum: 2 }), { id: 'bozuk' }, null, k('a_' + '1'.repeat(16))]);
  assert.deepEqual(b.map((x) => [x.id, x.surum]), [[A1, 2], [A2, 2], ['a_1111111111111111', 2]], 'yinelenen kartın yenisi geçerli, sıra korunur');
  let s = KT.secenekler(null, [k(A1), k(A2, { sirket: 'Zeta Ltd.', ajan: { key: 'bora', ad: 'Bora AK' } }), k(A2, { sirket: null, ajan: {} })], { 'belge-pdf': 3, 'tablo-xlsx': 1, uydurma: 9, gorsel: 0 });
  assert.deepEqual(s.turler, [{ deger: 'belge-pdf', ad: 'PDF', sayi: 3 }, { deger: 'tablo-xlsx', ad: 'Excel', sayi: 1 }]);
  assert.deepEqual(s.sirketler, ['Örnek Lojistik A.Ş.', 'Zeta Ltd.']);
  assert.deepEqual(s.ajanlar, [{ key: 'bora', ad: 'Bora AK' }, { key: 'ceyda', ad: 'Ceyda SOLMAZ' }]);
  s = KT.secenekler(s, [k(A1, { sirket: 'Alfa A.Ş.' })], { 'belge-pdf': 1 });
  assert.deepEqual(s.sirketler, ['Alfa A.Ş.', 'Örnek Lojistik A.Ş.', 'Zeta Ltd.'], 'süzünce önceki seçenekler kaybolmaz');
  assert.equal(s.ajanlar.length, 2);
});

test('kütüphane: görünüm seçimi (PDF görüntüleyicisi, telefon, tablo, HTML, görsel)', () => {
  const ayrinti = (tur, disa = []) => ({ kart: { ...KART, tur }, disa_aktarim: disa }), surum = (...b) => ({ surum: 1, dosyalar: b.map((x) => ({ bicim: x })) });
  const g = (a, s, pdf, dar) => { const r = KT.gorunumler(a, s, pdf, dar); return [r.liste.map((x) => x.id).join(','), r.varsayilan]; };
  assert.deepEqual(g(ayrinti('belge-pdf', ['docx', 'html', 'pdf']), surum('pdf'), true, false), ['pdf', 'pdf'], 'masaüstü: tarayıcının PDF görüntüleyicisi');
  assert.deepEqual(g(ayrinti('belge-pdf', ['docx', 'html', 'pdf']), surum('pdf'), true, true), ['pdf,html', 'html'], 'telefon: okuma görünümü öne gelir, PDF sekmesi kalır');
  assert.deepEqual(g(ayrinti('belge-pdf', ['docx', 'html', 'pdf']), surum('pdf'), false, false), ['html', 'html'], 'PDF görüntüleyicisi yok: okuma görünümü');
  assert.deepEqual(g(ayrinti('belge-pdf', ['pdf']), surum('pdf'), false, true), ['onizleme', 'onizleme'], 'ne görüntüleyici ne HTML: önizleme görseli + indirme');
  assert.deepEqual(g(ayrinti('belge-pdf', ['pdf', 'html']), surum('pdf', 'html'), true, false), ['pdf,html', 'pdf'], 'HTML dosyası sürümde zaten varsa sekme olarak sunulur');
  assert.deepEqual(g(ayrinti('belge-docx', ['docx', 'html', 'pdf']), surum('docx'), true, false), ['html', 'html'], 'Word: PDF dosyası yoksa okuma görünümü');
  assert.deepEqual(g(ayrinti('tablo-xlsx', ['xlsx']), surum('xlsx', 'pdf'), true, true), ['tablo,pdf', 'tablo']);
  assert.deepEqual(g(ayrinti('tablo-xlsx', ['xlsx']), surum('xlsx'), false, true), ['tablo', 'tablo']);
  assert.deepEqual(g(ayrinti('sayfa-html', ['html', 'pdf']), surum('html', 'pdf'), true, false), ['pdf,html,metin', 'html'], 'HTML sayfanın aslı HTML görünümüdür (+ kaynak sekmesi)');
  assert.deepEqual(g(ayrinti('gorsel'), surum('png'), true, false), ['gorsel', 'gorsel']);
  assert.deepEqual(g(ayrinti('diger'), surum('zip'), true, false), ['kart', 'kart'], 'tanınmayan tür: bilgi kartı + indirme (2026-12-10: önizleme iletisinin yerini aldı)');
  assert.deepEqual(g(null, null, true, false), ['onizleme', 'onizleme']);
  assert.equal(KT.gorunumler(ayrinti('tasarim-html'), surum('html'), true, false).liste[0].betikli, true, 'yalnız ham tasarım betik çalıştırabilir (korumalı çerçevede)');
  assert.equal(KT.gorunumler(ayrinti('sayfa-html'), surum('html'), true, false).liste[0].betikli, false);
  assert.equal(KT.gorunumler(ayrinti('gorsel'), surum('webp'), true, false).liste[0].bicim, 'webp');
});

test('kütüphane: indirme listesi ve sürüm satırı', () => {
  const s = { surum: 2, olusturma: '2026-12-09T22:00:31+03:00', notu: 'oran düzeltildi', yazar: { key: 'ceyda', ad: 'Ceyda SOLMAZ' },
    dosyalar: [{ bicim: 'pdf', boyut: 49840, s3: true }, { bicim: 'xlsx', boyut: 7168 }, { bicim: '../x', boyut: 1 }] };
  assert.deepEqual(KT.indirmeler(s, ['docx', 'html', 'pdf', '<b>']).map((d) => [d.bicim, d.ad, d.boyut, d.hazir, d.depo]),
    [['pdf', 'PDF', '49 KB', true, true], ['xlsx', 'Excel', '7 KB', true, false], ['docx', 'Word', '', false, false], ['html', 'HTML', '', false, false]]);
  assert.deepEqual(KT.indirmeler(null, null), []);
  assert.deepEqual(KT.surumSatiri(s, SIMDI), { no: 2, etiket: 'v2', zaman: '12 dk önce', zamanTam: '09.12.2026 22:00', yazar: 'Ceyda SOLMAZ', notu: 'oran düzeltildi' });
  assert.equal(KT.tarihSaat('bozuk'), '');
  assert.match(KT.notSonucu({ tamam: true, goreve_yazildi: true, gorev: 'ABC-12' }), /ABC-12 görevine yazıldı.*yeni sürüm/);
  assert.match(KT.notSonucu({ tamam: true, goreve_yazildi: false }), /bağlı görevi yok/);
  assert.equal(KT.notSonucu({ tamam: false, neden: 'Çok hızlı, biraz bekle.' }), 'Çok hızlı, biraz bekle.');
  assert.equal(KT.notSonucu(null), 'Not gönderilemedi.');
});

test('kütüphane: tablo ızgarası modeli (sayı hizası, toplam, kesik liste, bozuk veri)', () => {
  const j = { bicim: 'izgara', id: A1, surum: 1, ad: 'Faturalar', sayfalar: ['Faturalar', 'Özet'], sutunlar: [{ ad: 'Fatura no', tur: 'metin', hiza: '' }, { ad: 'Müşteri' }, { ad: 'Adet' }, { ad: 'Tutar', hiza: 'sag' }],
    satirlar: [['ABC-0041', 'Örnek A.Ş.', '3', '41.000,00 TL'], ['ABC-0042', 'Zeta', '12', '20.400,00 TL'], ['ABC-0043', null, '', 5]], toplam: ['Toplam', '', '', '61.400,00 TL'], satir_sayisi: 240 };
  const m = KT.izgaraModeli(j);
  assert.deepEqual(m.sutunlar, [{ ad: 'Fatura no', sag: false }, { ad: 'Müşteri', sag: false }, { ad: 'Adet', sag: true }, { ad: 'Tutar', sag: true }], 'hizası verilmemiş sayı sütunu sağa yaslanır');
  assert.deepEqual(m.satirlar[2], ['ABC-0043', '', '', '5'], 'her hücre metindir');
  assert.deepEqual([m.ad, m.sayfalar, m.toplam, m.satirSayisi, m.kesik], ['Faturalar', ['Faturalar', 'Özet'], ['Toplam', '', '', '61.400,00 TL'], 240, true]);
  const kisa = KT.izgaraModeli({ bicim: 'izgara', sutunlar: ['A', 'B'], satirlar: [['1'], 'bozuk', ['2', '3', 'fazla']] });
  assert.deepEqual([kisa.satirlar, kisa.toplam, kisa.kesik, kisa.sayfalar, kisa.sutunlar.map((s) => s.ad)], [[['1', ''], ['', ''], ['2', '3']], null, false, [], ['A', 'B']]);
  for (const kotu of [null, {}, { bicim: 'pdf', sutunlar: [], satirlar: [] }, { bicim: 'izgara', sutunlar: 'x', satirlar: [] }, { tamam: false, neden: 'yok' }]) assert.equal(KT.izgaraModeli(kotu), null);
  assert.equal(KT.izgaraModeli({ bicim: 'izgara', sutunlar: Array(200).fill({ ad: 'x' }), satirlar: Array(5000).fill([]) }).sutunlar.length, 60, 'sütun ve satır sayısı sınırlı');
});

// ==================================================================================================== mcp.js
test('mcp: adres, özet ve Ayarlar satırı', () => {
  assert.equal(MC.rotaMi('#mcp'), true);
  assert.equal(MC.rotaMi('#mcp/'), true);
  for (const h of ['', '#mcpx', '#mcp/x', '#kutuphane']) assert.equal(MC.rotaMi(h), false, h);
  const o = { toplam: 21, iyi: 9, bilgi: 6, uyari: 4, kotu: 2, kapali: 0 };
  assert.deepEqual(MC.ozetHaplari(o).map((x) => [x.duzey, x.sayi]), [['', 21], ['iyi', 9], ['bilgi', 6], ['uyari', 4], ['kotu', 2]], 'sıfır olan durum gösterilmez');
  assert.equal(MC.ozetYazi(o), '21 tanımlı · 9 hazır · 6 doğrulanmadı · 4 dikkat · 2 sorunlu');
  assert.deepEqual(MC.ozetHaplari(null).map((x) => x.sayi), [0]);
  assert.equal(MC.ayarNotu({ tamam: true, ozet: o }), '21 sunucu · 9 hazır · 4 dikkat · 2 sorunlu');
  assert.match(MC.ayarNotu(null), /araç sunucuları/);
  const once = (dk) => new Date(SIMDI - dk * 60000).toISOString();
  assert.deepEqual([0, 5, 90, 3000].map((dk) => MC.sureYazi(once(dk), SIMDI)), ['az önce', '5 dk önce', '1 sa önce', '2 gün önce']);
  assert.equal(MC.sureYazi(null, SIMDI), '');
});

test('mcp: satır modeli', () => {
  const http = { ad: 'slack', tur: 'http', kapsam: 'kullanici', hedef: 'mcp.slack.com', kuralda: true, kimlik: { tur: 'oauth', giris: 'var', yazi: 'OAuth · giriş var · bitiş 09.01.2027 14:05' },
    yoklama: { sonuc: 'tamam', yazi: 'yanıt veriyor', http: 200, ms: 182, kimlikli: true, neden: null, yas: 12 }, arac: { sayi: 14, kaynak: 'tools/list' },
    son_baslangic: { durum: 'connected', yazi: 'bağlandı', zaman: new Date(SIMDI - 2 * 3600000).toISOString() }, son_kullanim: new Date(SIMDI - 9 * 60000).toISOString(), durum: { duzey: 'iyi', yazi: 'hazır · kimlikli yoklandı' } };
  const m = MC.satirModeli(http, SIMDI);
  assert.deepEqual([m.ad, m.duzey, m.durumYazi, m.hedef, m.kimlik, m.yoklama, m.yoklamaAlt, m.arac, m.aracAlt, m.son, m.sonAlt, m.girisGerekli],
    ['slack', 'iyi', 'hazır · kimlikli yoklandı', 'mcp.slack.com', 'OAuth · giriş var · bitiş 09.01.2027 14:05', 'yanıt veriyor · 182 ms', 'kimlikli yoklama · 12 sn önce', '14', 'tools/list', '9 dk önce',
      'son açılış: bağlandı · 2 sa önce', false]);
  assert.deepEqual(m.rozetler, [{ ad: 'HTTP', tur: '' }]);
  const stdio = MC.satirModeli({ ad: 'azure', tur: 'stdio', kapsam: 'proje', hedef: 'azmcp', ortam: ['A', 'B'], kuralda: false, kimlik: { tur: 'yerel', giris: 'yok', yazi: 'yerel süreç' },
    yoklama: { sonuc: 'yol_disi', yazi: "komut var ama panelin PATH'inde değil", yas: 2 }, arac: null, son_baslangic: null, son_kullanim: null, durum: { duzey: 'uyari', yazi: 'x' } }, SIMDI);
  assert.deepEqual([stdio.rozetler.map((r) => r.ad), stdio.ortam, stdio.yoklama, stdio.yoklamaAlt, stdio.arac, stdio.son, stdio.sonAlt],
    [['yerel süreç', 'proje', 'kuralda yok'], 'ortam: A, B', "komut var ama panelin PATH'inde değil", 'şimdi', '—', '—', 'açılış kaydı yok']);
  const hata = MC.satirModeli({ ad: 'x', tur: 'http', kimlik: { giris: 'gerekli', yazi: 'OAuth · giriş gerekli' }, yoklama: { sonuc: 'hata', yazi: 'yanıt verdi ama MCP el sıkışması olmadı', http: 405, ms: 40, kimlikli: false, yas: 70 },
    durum: { duzey: 'uyari', yazi: 'giriş gerekli' } }, SIMDI);
  assert.deepEqual([hata.yoklama, hata.yoklamaAlt, hata.girisGerekli], ['yanıt verdi ama MCP el sıkışması olmadı · 40 ms · HTTP 405', 'kimliksiz yoklama · 70 sn önce', true]);
  const kapali = MC.satirModeli({ ad: 'k', tur: 'http', hedef: 'a.b', kimlik: { yazi: 'kimlik bilgisi yok' }, durum: { duzey: 'kapali', yazi: 'bu çalışma dizininde kapatılmış' } }, SIMDI);
  assert.deepEqual([kapali.duzey, kapali.yoklama, kapali.yoklamaAlt, kapali.sonAlt], ['kapali', '—', '', '']);
  const bos = MC.satirModeli(null, SIMDI);
  assert.deepEqual([bos.ad, bos.duzey, bos.kimlik, bos.arac], ['?', 'uyari', '—', '—']);
  assert.deepEqual(MC.girisGerekenler([{ sunucular: [http, { ad: 'meta', durum: { duzey: 'uyari', yazi: 'giriş gerekli' }, kimlik: { giris: 'gerekli' } }] },
    { sunucular: [{ ad: 'kapali', durum: { duzey: 'kapali' }, kimlik: { giris: 'gerekli' } }] }, null, { sunucular: 'x' }]), ['meta'], 'kapalı sunucu için giriş istenmez');
});
