// Sohbette zengin gösterim (2026-12-10): md.js çözücü + çizer. Saf kurallar, sahte DOM ile çizim, akış (yarım metin) ve
// XSS vektörleri. node --test md_gosterim.test.mjs
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

// ---------------------------------------------------------------------------------------------------- sahte DOM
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
  get attributes() { return Object.entries(this._oz).map(([name, value]) => ({ name, value })); }
  get textContent() { return this.tagName === '#text' ? this._metin : this.childNodes.map((c) => c.textContent).join(''); }
  set textContent(v) { for (const c of this.childNodes) c.parentNode = null; this.childNodes = v === '' || v == null ? [] : [Object.assign(new Dugum('#text', v), { parentNode: this })]; }
  append(...l) { for (let n of l) { if (typeof n === 'string') n = new Dugum('#text', n); if (n.tagName === '#fragment') { this.append(...n.childNodes); continue; } if (n.parentNode) n.remove(); n.parentNode = this; this.childNodes.push(n); } }
  remove() { const p = this.parentNode; if (p) { p.childNodes = p.childNodes.filter((c) => c !== this); this.parentNode = null; } }
  replaceChildren(...l) { this.textContent = ''; this.append(...l); }
  replaceChild(yeni, eski) { const i = this.childNodes.indexOf(eski); assert.ok(i >= 0, 'replaceChild: eski düğüm çocuk değil'); if (yeni.parentNode) yeni.remove(); eski.parentNode = null; yeni.parentNode = this; this.childNodes[i] = yeni; }
  setAttribute(a, v) { this._oz[a] = String(v); } getAttribute(a) { return this._oz[a] ?? null; } removeAttribute(a) { delete this._oz[a]; }
  addEventListener(t, f) { (this._olay[t] ||= []).push(f); }
  querySelectorAll(s) { const l = []; const gez = (d) => { for (const c of d.children) { if (s === '*' || c.tagName === s) l.push(c); gez(c); } }; gez(this); return l; }
  closest(s) { for (let d = this; d; d = d.parentNode) if (d.tagName.toLowerCase() === s.toLowerCase()) return d; return null; }
}
globalThis.document = { createElement: (ad) => new Dugum(ad), createElementNS: (_, ad) => new Dugum(ad), createTextNode: (m) => new Dugum('#text', m),
  createDocumentFragment: () => new Dugum('#fragment'), head: new Dugum('head'), body: new Dugum('body'), addEventListener() {}, removeEventListener() {} };

const { mdBloklar, mdSatirIci, mdCiz, guvenliAdres, gorselAdres, kartlarCoz, cubukCoz, baglantilarCoz, kaynaklarCoz, sayiCoz, hucreSimgesi, tabloBilgisi,
  semaKaynagi, semaGorselli, svgSuz, SINIR } = await import('../pi/panel/static/md.js');
const MD = await import('../pi/panel/static/md.js');   // 2026-12-14 blokları (adimlar, ilerleme, durum): eski sürümde olmayan adlar burada aranır

const hepsi = (kok) => [kok, ...kok.querySelectorAll('*')];
const sinifli = (kok, s) => hepsi(kok).filter((d) => d.className.split(' ').includes(s));
const etiketli = (kok, ad) => hepsi(kok).filter((d) => d.tagName === ad);
const ciz = (metin, kap = new Dugum('div')) => { mdCiz(kap, metin); return kap; };
const GORSEL_IZIN = /^(\/(gelen|paylas|pwa)\/[A-Za-z0-9._-]+$|data:image\/(png|jpeg|webp|gif);base64,|https:\/\/)/;
function guvenli(kok, neden) {                            // çizilen ağaçta çalıştırılabilir hiçbir şey yok
  for (const d of hepsi(kok)) {
    assert.ok(!['script', 'iframe', 'style', 'object', 'embed', 'form', 'link', 'meta', 'base', 'foreignObject'].includes(d.tagName), neden + ': yasak etiket ' + d.tagName);
    for (const a of [...Object.keys(d), ...Object.keys(d._oz)]) assert.ok(!/^on/i.test(a), neden + ': olay özniteliği ' + a);
    if (d.tagName === 'a') assert.match(String(d.href), /^(https?:\/\/|mailto:)/, neden + ': bağlantı ' + d.href);
    if (d.tagName === 'img' && d.src !== undefined) assert.match(String(d.src), GORSEL_IZIN, neden + ': görsel ' + d.src);
    for (const v of Object.values(d._oz)) assert.ok(!/javascript:/i.test(v), neden + ': javascript: özniteliği');
  }
}
const ORNEK = /<script type="text\/markdown" id="ornek">([\s\S]*?)<\/script>/.exec(
  readFileSync(fileURLToPath(new URL('../pi/panel/static/ornek-gosterim.html', import.meta.url)), 'utf8'))[1].trim();

// ---------------------------------------------------------------------------------------------------- saf kurallar
test('adres süzgeci: yalnız http, https, mailto', () => {
  assert.equal(guvenliAdres('https://ornek.com/a?b=1#c'), 'https://ornek.com/a?b=1#c');
  assert.equal(guvenliAdres('mailto:a@b.co'), 'mailto:a@b.co');
  for (const k of ['javascript:alert(1)', 'JaVaScRiPt:alert(1)', ' javascript:alert(1)', 'data:text/html,<script>', 'vbscript:x', 'file:///etc/passwd', '//evil.com/x', '/yerel',
    'https://a.com" onmouseover="x', "https://a.com'x", 'https://a.com/<b>', 'https://', 'https://kullanici@evil.com', 'java\tscript:alert(1)', 'https://a.com/\u0000', '']) assert.equal(guvenliAdres(k), '', k);
});

test('görsel kaynağı: yerel izinli yollar, data:image, https; gerisi yok', () => {
  assert.deepEqual(gorselAdres('/gelen/ekran-1.png'), { tur: 'yerel', adres: '/gelen/ekran-1.png' });
  assert.deepEqual(gorselAdres('gelen/a.JPG'), { tur: 'yerel', adres: '/gelen/a.JPG' });
  assert.equal(gorselAdres('/pwa/ikon-192.png').tur, 'yerel');
  assert.equal(gorselAdres('data:image/png;base64,iVBORw0KGgo=').tur, 'veri');
  assert.equal(gorselAdres('https://ornek.com/a.png').tur, 'uzak');
  for (const k of ['http://ornek.com/a.png', '/api/durum', '/gelen/../panel.py', '/gelen/a.png?x=1', '/gelen/alt/a.png', '//evil.com/a.png', 'javascript:alert(1)', '/gelen/a.svg',
    'data:image/svg+xml;base64,PHN2Zz4=', 'data:text/html;base64,PGI+', 'data:image/png;base64,AAAA" onerror="x', 'file:///a.png', '/ws', '/masa/tv/medya/x.png'])
    assert.equal(gorselAdres(k), null, k);
  assert.equal(gorselAdres('data:image/png;base64,' + 'A'.repeat(SINIR.veriGorsel)), null, 'çok büyük data: görseli çizilmez');
});

test('sayı çözme: Türkçe ve İngilizce yazım, para ve birim', () => {
  assert.equal(sayiCoz('0,42'), 0.42); assert.equal(sayiCoz('$0.042'), 0.042); assert.equal(sayiCoz('1.234,5'), 1234.5);
  assert.equal(sayiCoz('1,234.5'), 1234.5); assert.equal(sayiCoz('420 ms'), 420); assert.equal(sayiCoz('%12'), 12); assert.ok(Number.isNaN(sayiCoz('yok')));
});

test('kartlar: etiket | değer | alt yazı; bozuk satır atlanır, hiç yoksa null', () => {
  assert.deepEqual(kartlarCoz('1 milyon input token | $0.042 | Yaklaşık 4,2 sent\n\n- Çıktı | $0.17\nbozuk satır'),
    [{ etiket: '1 milyon input token', deger: '$0.042', alt: 'Yaklaşık 4,2 sent' }, { etiket: 'Çıktı', deger: '$0.17', alt: '' }]);
  assert.equal(kartlarCoz('yalnız yazı'), null);
  assert.equal(kartlarCoz(Array.from({ length: 20 }, (_, i) => 'k' + i + ' | ' + i).join('\n')).length, SINIR.kart);
});

test('çubuk: başlık, birim, not ve iyi; vurgu yıldızla ya da iyi yönünden', () => {
  const c = cubukCoz('İlk yanıt süresi\nYönlendiricili | 0,42 | sn\nTek model | 1,85 | sn\niyi: düşük');
  assert.equal(c.baslik, 'İlk yanıt süresi'); assert.equal(c.not, 'düşük olan daha iyi');
  assert.deepEqual(c.o.map((x) => [x.ad, x.deger, x.yazi, x.vurgu]), [['Yönlendiricili', 0.42, '0,42 sn', true], ['Tek model', 1.85, '1,85 sn', false]]);
  assert.equal(c.o[1].oran, 100); assert.ok(c.o[0].oran > 20 && c.o[0].oran < 25);
  const y = cubukCoz('A | 10\nB | 30 | ms *\nnot: elle not\niyi: düşük');
  assert.deepEqual(y.o.map((x) => x.vurgu), [false, true], 'yıldız, iyi yönünden önce gelir'); assert.equal(y.not, 'elle not');
  assert.equal(cubukCoz('X | 5\niyi: yüksek').o[0].vurgu, true);
  assert.equal(cubukCoz('sayı yok | abc'), null);
  assert.equal(cubukCoz('A | 1', 'Bilgi satırı başlığı').baslik, 'Bilgi satırı başlığı');
});

test('bağlantı listesi ve kaynaklar: güvensiz adres satırı atlanır', () => {
  assert.deepEqual(baglantilarCoz('📘 | Belgeler | Söz dizimi | https://mermaid.js.org\nBaşlık | Açıklama | https://a.com\nhttps://b.com/x\nkötü | javascript:alert(1)'), [
    { simge: '📘', baslik: 'Belgeler', aciklama: 'Söz dizimi', adres: 'https://mermaid.js.org' },
    { simge: '', baslik: 'Başlık', aciklama: 'Açıklama', adres: 'https://a.com' },
    { simge: '', baslik: 'b.com', aciklama: '', adres: 'https://b.com/x' }]);
  assert.equal(baglantilarCoz('x | javascript:alert(1)'), null);
  assert.deepEqual(kaynaklarCoz('Anthropic | https://www.anthropic.com/pricing\nhttps://www.openai.com/x\n- [Wiki](https://tr.wikipedia.org)\n[x](javascript:alert(1))\nvbscript:x'), [
    { ad: 'Anthropic', adres: 'https://www.anthropic.com/pricing' }, { ad: 'openai.com', adres: 'https://www.openai.com/x' }, { ad: 'Wiki', adres: 'https://tr.wikipedia.org' }]);
});

test('tablo: simge hücreleri, mantıksal sütun, sayı sütunu sağda', () => {
  for (const h of ['✅', '✓', '✔️', '**✓**']) assert.equal(hucreSimgesi(h, false), 'evet', h);
  for (const h of ['❌', '✗', '×']) assert.equal(hucreSimgesi(h, false), 'hayir', h);
  for (const h of ['—', '-', '–']) assert.equal(hucreSimgesi(h, false), 'yok', h);
  assert.equal(hucreSimgesi('evet', false), '', 'söz yalnız mantıksal sütunda simge olur'); assert.equal(hucreSimgesi('Evet', true), 'evet');
  assert.equal(hucreSimgesi('HAYIR', true), 'hayir'); assert.equal(hucreSimgesi('kısmen', true), 'kismi'); assert.equal(hucreSimgesi('belki', true), '');
  const b = tabloBilgisi(['Ürün', 'Sesli?', 'Yerel', 'Ücret', 'Not'], [['A', 'evet', 'var', '$20', 'yok'], ['B', 'hayır', 'yok', '1.234,5 ₺', 'iyi'], ['C', '—', 'var', '—', '']]);
  assert.deepEqual(b.map((x) => x.mantiksal), [false, true, true, false, false]);
  assert.deepEqual(b.map((x) => x.hiza), ['', '', '', 'sag', '']);
  assert.equal(tabloBilgisi(['A', 'B'], [['x', '5']], ['', 'sol'])[1].hiza, 'sol', 'ayraç satırındaki hizalama önce gelir');
});

test('bloklar: her tür tanınır, bilinmeyen çit kod bloğu kalır', () => {
  const t = (m) => mdBloklar(m).map((b) => b.t);
  assert.deepEqual(t(ORNEK), ['baslik', 'p', 'sema', 'baslik', 'kartlar', 'baslik', 'cubuk', 'baslik', 'tablo', 'not', 'not', 'ayrinti', 'p', 'p', 'p', 'kod',
    'baslik', 'adimlar', 'ilerleme', 'durum',   // Dağıtım bölümü (2026-12-14)
    'baslik', 'baglantilar', 'baslik', 'p', 'p', 'cizgi', 'liste', 'kaynaklar']);   // 'baslik','p','p': Belge bölümü (artefakt kartı; 2026-12-10)
  assert.deepEqual(t('```python\nprint(1)\n```\n```bilinmeyen\na | b\n```'), ['kod', 'kod']);
  assert.deepEqual(t('```kartlar\nyalnız yazı\n```'), ['kod'], 'çözülemeyen özel blok kod bloğuna düşer');
  assert.deepEqual(t('```KARTLAR\na | 1\n```\n```Çubuk\na | 1\n```\n```şema\ngraph TD\nA-->B\n```\n```cards\na|1\n```'), ['kartlar', 'cubuk', 'sema', 'kartlar'], 'ad hoşgörülü');
  const n = mdBloklar('> **Uyarı:** dikkat et\n> ikinci satır\n\n> [!NOTE]\n> metin\n\n> olağan alıntı\n\n> [!BİLİNMEYEN] x');
  assert.deepEqual(n.map((b) => [b.t, b.tur || '']), [['not', 'uyari'], ['not', 'not'], ['alinti', ''], ['alinti', '']]);
  assert.equal(n[0].v, 'dikkat et\nikinci satır');
  const tb = mdBloklar('| a | b \\| c | `x|y` |\n|:--|--:|:-:|\n| 1 | 2 | 3 |')[0];
  assert.deepEqual(tb.bas, ['a', 'b | c', '`x|y`']); assert.deepEqual(tb.hiza, ['sol', 'sag', 'orta']);
  assert.deepEqual(mdBloklar('- [x] bitti\n- [ ] bekliyor\n- düz')[0].o.map((o) => o.is || ''), ['tamam', 'bos', '']);
});

test('satır içi: çipler, görsel, bağlantı, iç içe biçim', () => {
  const p = mdSatirIci('Fiyat düştü ([Anthropic](https://anthropic.com/p), [OpenAI](https://openai.com)). Bkz. ![ekran](/gelen/a.png) ve **kalın [b](https://b.com)** `kod`');
  assert.deepEqual(p.map((x) => x.t), ['metin', 'cipler', 'metin', 'gorsel', 'metin', 'kalin', 'metin', 'kod']);
  assert.deepEqual(p[1].o, [{ ad: 'Anthropic', adres: 'https://anthropic.com/p' }, { ad: 'OpenAI', adres: 'https://openai.com' }]);
  assert.deepEqual(p[5].c.map((x) => x.t), ['metin', 'bag']);
  assert.deepEqual(mdSatirIci('(bkz. [x](https://x.com))').map((x) => x.t), ['metin', 'bag', 'metin'], 'yazı içeren parantez çip değildir');
  assert.deepEqual(mdSatirIci('[x](javascript:alert(1))'), [{ t: 'metin', v: '[x](javascript:alert(1))' }]);
});

// ---------------------------------------------------------------------------------------------------- çizim
test('örnek yanıt: bütün bileşenler çizilir', () => {
  const k = ciz(ORNEK);
  guvenli(k, 'örnek');
  assert.equal(sinifli(k, 'g-sema').length, 1);
  assert.deepEqual(sinifli(k, 'g-kart-deger').map((d) => d.textContent), ['$0.042', '$0.17']);
  assert.deepEqual(sinifli(k, 'g-kart-alt').map((d) => d.textContent), ['Yaklaşık 4,2 sent', 'Yaklaşık 17 sent']);
  const satir = sinifli(k, 'g-cubuk-satir'); assert.equal(satir.length, 2); assert.ok(satir[0].classList.contains('vurgu')); assert.ok(!satir[1].classList.contains('vurgu'));
  assert.equal(sinifli(k, 'g-cubuk-not')[0].textContent, 'düşük olan daha iyi');
  const tablo = sinifli(k, 'g-tablo')[0], tr = etiketli(tablo, 'tr');
  assert.equal(tr.length, 6); assert.equal(sinifli(tablo, 'evet').length, 9); assert.equal(sinifli(tablo, 'hayir').length, 4); assert.equal(sinifli(tablo, 'kismi').length, 1); assert.equal(sinifli(tablo, 'yok').length, 1);
  assert.equal(sinifli(tablo, 'g-sag').length, 6, 'ücret sütunu (başlık + 5 satır) sağda');
  assert.equal(etiketli(tr[1], 'strong')[0].textContent, 'Maestro', 'kalın hücre korunur');
  assert.deepEqual(sinifli(k, 'g-not').map((d) => d.dataset.tur), ['ipucu', 'uyari']);
  assert.equal(sinifli(k, 'g-not-baslik')[1].textContent, 'Kota');
  const ay = etiketli(k, 'details')[0]; assert.equal(etiketli(ay, 'summary')[0].textContent, 'Yönlendirme kuralları'); assert.equal(etiketli(ay, 'li').length, 3);
  const g = sinifli(k, 'g-gorsel'); assert.equal(g.length, 2);
  assert.equal(etiketli(g[0], 'img')[0].src, '/pwa/ubden-app-icon-night-512w.png'); assert.equal(etiketli(g[0], 'img')[0].loading, 'lazy');
  assert.ok(g[1].classList.contains('uzak')); assert.equal(etiketli(g[1], 'img').length, 0, 'uzak görsel dokunmadan yüklenmez');
  g[1]._olay.click[0](); assert.match(etiketli(g[1], 'img')[0].src, /^https:\/\/upload\.wikimedia\.org\//); assert.equal(etiketli(g[1], 'img')[0].referrerPolicy, 'no-referrer');
  assert.equal(sinifli(k, 'g-kopya').length, 1); assert.equal(sinifli(k, 'g-kod-dil')[0].textContent, 'Bash');   // okunur dil adı (2026-12-14; önce 'bash')
  assert.deepEqual(sinifli(k, 'g-baglanti-baslik').map((d) => d.textContent), ['Mermaid belgeleri', 'Anthropic fiyatları', 'Ubden marka kılavuzu']);
  const satirIci = sinifli(k, 'g-kaynaklar').find((d) => d.tagName === 'span');
  assert.equal(sinifli(satirIci, 'g-cip-ad')[0].textContent, 'Anthropic'); assert.equal(sinifli(satirIci, 'g-cip-fazla')[0].textContent, '+1');
  const blok = sinifli(k, 'g-kaynaklar').find((d) => d.tagName === 'div'); assert.equal(sinifli(blok, 'g-cip-gizli').length, 1); assert.equal(sinifli(blok, 'g-cip-fazla')[0].textContent, '+1');
  for (const a of etiketli(k, 'a')) { assert.equal(a.target, '_blank'); assert.match(a.rel, /noopener/); }
});

test('sınırlar: uzun tablo kesilir, fazla görsel bağlantıya düşer, dev şema kod kalır', () => {
  const k = ciz('| a | b |\n|---|---|\n' + Array.from({ length: SINIR.tabloSatir + 30 }, (_, i) => '| ' + i + ' | x |').join('\n'));
  assert.equal(etiketli(k, 'tr').length, SINIR.tabloSatir + 1); assert.match(sinifli(k, 'g-tablo-not')[0].textContent, /30 satır daha/);
  const g = ciz(Array.from({ length: SINIR.gorsel + 5 }, (_, i) => '![g' + i + '](/gelen/g' + i + '.png)').join('\n\n'));
  assert.equal(etiketli(g, 'img').length, SINIR.gorsel); assert.ok(g.textContent.includes('[görsel: g' + (SINIR.gorsel + 4) + ']'));
  assert.deepEqual(mdBloklar('```mermaid\ngraph TD\n' + 'A-->B\n'.repeat(SINIR.semaSatir + 5) + '```').map((b) => b.t), ['kod']);
  assert.ok(mdBloklar('x\n\n'.repeat(SINIR.blok + 50)).length <= SINIR.blok);
  assert.equal(mdBloklar('| ' + 'h | '.repeat(40) + '\n|' + '---|'.repeat(40))[0].bas.length, SINIR.tabloSutun);
});

// ---------------------------------------------------------------------------------------------------- akış
test('akış: her önekte çizilir, biten blokların düğümü yerinde kalır, yarım çit kod bloğudur', () => {
  const kap = new Dugum('div'); let ilk = null, sema = null, degisen = 0;
  for (let i = 1; i <= ORNEK.length; i += 3) {
    const onek = ORNEK.slice(0, i); mdCiz(kap, onek);
    guvenli(kap, 'önek ' + i);
    const acikCit = (onek.match(/^```/gm) || []).length % 2 === 1;
    if (acikCit) { const son = kap.children[kap.children.length - 1]; assert.ok(son.classList.contains('g-kod'), 'kapanmamış çit kod bloğu (önek ' + i + ')'); }
    if (kap.children.length >= 3 && !ilk) ilk = [kap.children[0], kap.children[1]];
    if (ilk) { if (kap.children[0] !== ilk[0] || kap.children[1] !== ilk[1]) degisen++; }
    const s = sinifli(kap, 'g-sema')[0]; if (s && !sema) sema = s; if (sema) assert.equal(sinifli(kap, 'g-sema')[0], sema, 'şema düğümü bir kez kurulur');
  }
  mdCiz(kap, ORNEK);
  assert.equal(degisen, 0, 'biten bloklar yeniden kurulmaz');
  assert.equal(kap.children.length, mdBloklar(ORNEK).length);
  assert.equal(JSON.stringify(mdBloklar(kap.textContent ? ORNEK : '')), JSON.stringify(mdBloklar(ORNEK)));
});

test('akış: yarım yapılar düz kalır', () => {
  assert.deepEqual(mdBloklar('```kartlar\nA | 1\nB | 2').map((b) => [b.t, b.kapali]), [['kod', false]]);
  assert.deepEqual(mdBloklar('```mermaid\nflowchart TD\n A-->').map((b) => b.t), ['kod']);
  assert.deepEqual(mdBloklar('| Ürün | Fiyat |').map((b) => b.t), ['p'], 'ayraç satırı gelene kadar tablo yok');
  assert.deepEqual(mdBloklar('| Ürün | Fiyat |\n|--').map((b) => b.t), ['tablo']);
  assert.deepEqual(mdBloklar('| Ürün | Fiyat |\n|---|---|\n| A | 1 |\n| B').map((b) => [b.t, b.satir.length]), [['tablo', 2]]);
  assert.deepEqual(mdSatirIci('**kalın değil').map((x) => x.t), ['metin']);
  assert.deepEqual(mdSatirIci('[yarım](https://a.com').map((x) => x.t), ['metin', 'bag'], 'yarım bağlantı: çıplak adres olarak');
  const kap = new Dugum('div'); mdCiz(kap, 'bir\n\niki'); const a = kap.children[0]; mdCiz(kap, 'bir'); assert.equal(kap.children.length, 1); assert.equal(kap.children[0], a);
  kap.textContent = 'dışarıdan bozuldu'; mdCiz(kap, 'yeni'); assert.equal(kap.children.length, 1); assert.equal(kap.textContent, 'yeni');
});

// ---------------------------------------------------------------------------------------------------- XSS
test('XSS: ham HTML ve tehlikeli adresler yalnız yazı olur', () => {
  const VEKTOR = [
    '<script>alert(1)</script>', '<img src=x onerror=alert(1)>', '<svg onload=alert(1)>', '<iframe src="javascript:alert(1)"></iframe>', '<style>*{display:none}</style>',
    '<a href="javascript:alert(1)">x</a>', '[tıkla](javascript:alert(1))', '[tıkla](JAVASCRIPT:alert(1))', '[tıkla](data:text/html;base64,PHNjcmlwdD4=)', '[tıkla](vbscript:msgbox(1))',
    '[x](https://a.com"onmouseover="alert(1))', '![x](javascript:alert(1))', '![x](data:image/svg+xml;base64,PHN2ZyBvbmxvYWQ9YWxlcnQoMSk+)', '![x](http://evil.example/p.png?c=cerez)',
    '![x](/api/onay?id=1&karar=izin)', '![x](//evil.example/a.png)', '![x" onerror="alert(1)](/gelen/a.png)', '# <img src=x onerror=alert(1)>', '> <script>alert(1)</script>',
    '- <b onclick=alert(1)>x</b>', '| <script>x</script> | [a](javascript:x) |\n|---|---|\n| <img onerror=x src=y> | ![z](javascript:y) |', '`<script>alert(1)</script>`',
    '```html\n<script>alert(1)</script>\n```', '```kartlar\n<img src=x onerror=alert(1)> | <script>1</script> | <b>x</b>\n```', '```cubuk\n<script>x</script> | 5 | <i>ms</i>\nnot: <img onerror=x>\n```',
    '```baglantilar\n<script> | x | y | javascript:alert(1)\n<b>k</b> | <i>a</i> | https://a.com/"><script>\n📘 | <script>t</script> | <img onerror=x> | https://b.com\n```',
    '```kaynaklar\n<script>x</script> | https://a.com\n[x](javascript:alert(1))\n```', '> [!UYARI] <script>alert(1)</script>\n> <img onerror=x>', '> [!AYRINTI] <b onclick=x>t</b>\n> [x](javascript:alert(1))',
    '([a](https://a.com), [b](javascript:alert(1)))', '([<img onerror=x>](https://a.com))', 'https://a.com/<script>alert(1)</script>', '[**<script>**](https://a.com)',
  ];
  for (const v of VEKTOR) {
    const k = ciz(v); guvenli(k, v);
    for (const a of etiketli(k, 'a')) assert.ok(guvenliAdres(a.href), v);
  }
  const hep = ciz(VEKTOR.join('\n\n')); guvenli(hep, 'hepsi birlikte');
  assert.ok(ciz('<script>alert(1)</script>').textContent.includes('<script>alert(1)</script>'), 'ham HTML yazı olarak görünür');
  assert.equal(etiketli(ciz('![x](/api/onay?id=1)'), 'img').length, 0);
  assert.equal(etiketli(ciz('[x](javascript:alert(1))'), 'a').length, 0);
  const b = etiketli(ciz('```baglantilar\n📘 | <script>t</script> | a | https://b.com\n```'), 'a'); assert.equal(b.length, 1); assert.equal(b[0].href, 'https://b.com');
});

test('şema: görsel düğümü (@{ img: … }) olan kaynak çizilmez, kod bloğu kalır', () => {
  const t = (v) => mdBloklar('```mermaid\n' + v + '\n```').map((b) => b.t);
  for (const v of ['flowchart TD\n  A@{ img: "https://a.ornek/p.png", label: "x" }', 'flowchart TD\n  A@{\n    label: "}",\n    "IMG" : "https://a.ornek/p.png"\n  }', 'flowchart TD\n  A@{ "\\x69mg": "https://a.ornek/p.png" }',
    'flowchart TD\n  A@%%{x}%%{ i%%{y}%%mg: "https://a.ornek/p.png" }', 'flowchart TD\n  A@%%%%{a}%%{x}%%{ img: "https://a.ornek/p.png" }']) {
    assert.equal(semaGorselli(v), true, v); assert.deepEqual(t(v), ['kod'], v);
  }
  for (const v of ['flowchart TD\n  A[img] --> B', 'flowchart TD\n  A@{ shape: rounded, label: "Kayıt" } --> B', 'flowchart TD\n  A[a@b.ornek]']) { assert.equal(semaGorselli(v), false, v); assert.deepEqual(t(v), ['sema'], v); }
  assert.ok(!/%%\{|loose/.test(semaKaynagi('%%%%{a}%%{init: {"securityLevel":"loose"}}%%\nflowchart TD\nA-->B')), 'iç içe yönerge de ayıklanır');
});

test('XSS: şema kaynağı ve SVG süzgeci', () => {
  const k = semaKaynagi('%%{init: {"securityLevel": "loose", "themeCSS": "*{display:none}"}}%%\n---\nconfig:\n  securityLevel: loose\n---\nflowchart TD\n  A[<img src=x onerror=alert(1)>] --> B\n  click A href "javascript:alert(1)"\n  click B call f()');
  assert.ok(!/securityLevel|themeCSS|click|%%\{/.test(k), k); assert.match(k, /^flowchart TD/);
  const e = (ad, oz = {}, ...c) => { const d = new Dugum(ad); for (const [a, v] of Object.entries(oz)) d.setAttribute(a, v); d.append(...c); return d; };
  const stil = e('style'); stil.textContent = '@import url(https://evil/x.css); .a{fill:red;background:url(https://evil/p)}';
  const svg = e('svg', { onload: 'alert(1)', viewBox: '0 0 1 1' }, e('script'), stil, e('g', { onclick: 'x()', class: 'node' }, e('a', { href: 'javascript:alert(1)' }, e('text')), e('a', { href: 'https://a.com' }), e('use', { href: 'https://evil/x.svg#a' }), e('use', { href: '#yerel' })),
    e('image', { href: 'https://evil/p.png' }), e('foreignObject', {}, e('div', { style: 'background:url(https://evil/p)' }, e('span'), e('iframe'), e('img', { src: 'x', onerror: 'alert(1)' }))), e('rect', { style: 'fill:#fff' }));
  svgSuz(svg);
  const kalan = hepsi(svg).map((d) => d.tagName);
  for (const y of ['script', 'iframe', 'img', 'image']) assert.ok(!kalan.includes(y), y + ' kaldı');
  for (const d of hepsi(svg)) for (const { name, value } of d.attributes) { assert.ok(!/^on/i.test(name), name); assert.ok(!/javascript:|https:\/\/evil/i.test(value), name + '=' + value); }
  assert.ok(!/@import|evil/.test(stil.textContent), stil.textContent); assert.equal(etiketli(svg, 'a')[1].getAttribute('href'), 'https://a.com');
  assert.equal(etiketli(svg, 'use')[1].getAttribute('href'), '#yerel'); assert.equal(etiketli(svg, 'rect')[0].getAttribute('style'), 'fill:#fff'); assert.ok(kalan.includes('span'));
});

// ---------------------------------------------------------------------------------------------------- adımlar, ilerleme, durum (2026-12-14)
// Etkileşimli sohbet 1. aşama: yalnız gösterim. Çözücülerin saf kuralları, çizim (erişilebilirlik), akış ve XSS.
test('adımlar: durum sözlüğü (Türkçe büyük/küçük harf, simge), durumsuz satır "bekliyor", başlık, sınır', () => {
  const d = MD.adimDurumu;
  for (const [s, b] of [['tamam', 'tamam'], ['Bitti', 'tamam'], ['BİTTİ', 'tamam'], ['BITTI', 'tamam'], ['OK', 'tamam'], ['✅', 'tamam'], ['✔️', 'tamam'], ['**tamam**', 'tamam'],
    ['suruyor', 'suruyor'], ['Sürüyor', 'suruyor'], ['ÇALIŞIYOR', 'suruyor'], ['devam', 'suruyor'], ['Devam ediyor', 'suruyor'],
    ['bekliyor', 'bekliyor'], ['Sırada', 'bekliyor'], ['SIRADA', 'bekliyor'], ['hata', 'hata'], ['Başarısız', 'hata'], ['BAŞARISIZ', 'hata'], ['❌', 'hata'],
    ['atlandi', 'atlandi'], ['Atlandı', 'atlandi'], ['ATLANDI', 'atlandi'], ['belki', ''], ['', ''], ['constructor', ''], ['__proto__', '']]) assert.equal(d(s), b, s);
  const c = MD.adimlarCoz('Dağıtım\ntamam | Yedek alındı | 2,1 GB | 14 sn\n- Çalışıyor | Servis\nSağlık denetimi | 200 OK\nbozuk ara satır\nhata |\nSIRADA | Bildirim');
  assert.equal(c.baslik, 'Dağıtım', 'çizgisiz ilk satır başlık');
  assert.deepEqual(c.o, [{ durum: 'tamam', baslik: 'Yedek alındı', sonuc: '2,1 GB · 14 sn' }, { durum: 'suruyor', baslik: 'Servis', sonuc: '' },
    { durum: 'bekliyor', baslik: 'Sağlık denetimi', sonuc: '200 OK' }, { durum: 'bekliyor', baslik: 'Bildirim', sonuc: '' }]);
  assert.equal(c.fazla, 0);
  assert.equal(MD.adimlarCoz('tamam | a', 'Kurulum').baslik, 'Kurulum', 'çit satırındaki başlık');
  assert.equal(MD.adimlarCoz('## Plan\nok | a').baslik, 'Plan');
  assert.equal(MD.adimlarCoz('tamam | a\nsonradan gelen yazı').baslik, '', 'adımdan sonraki çizgisiz satır başlık olmaz');
  for (const v of ['yalnız yazı', '', 'tamam |\nhata | ']) assert.equal(MD.adimlarCoz(v), null, JSON.stringify(v));
  const s = MD.adimlarCoz(Array.from({ length: SINIR.adim + 3 }, (_, i) => 'tamam | adım ' + i).join('\n'));
  assert.equal(SINIR.adim, 12); assert.equal(s.o.length, 12); assert.equal(s.fazla, 3); assert.equal(s.o[11].baslik, 'adım 11');
});

test('ilerleme: yüzde kırpma, bitti / hata, iki alanlı satır, çözülemeyen satır atlanır, sınır', () => {
  const y = MD.yuzdeCoz;
  for (const [s, b] of [['60', [60, 'suruyor']], ['%60', [60, 'suruyor']], ['60%', [60, 'suruyor']], ['42,6', [42, 'suruyor']], ['150', [100, 'tamam']], ['-5', [0, 'bekliyor']],
    ['0', [0, 'bekliyor']], ['100', [100, 'tamam']], ['bitti', [100, 'tamam']], ['Bitti', [100, 'tamam']], ['TAMAM', [100, 'tamam']], ['hata', [null, 'hata']], ['Başarısız', [null, 'hata']]])
    assert.deepEqual(y(s) && [y(s).yuzde, y(s).durum], b, s);
  for (const s of ['yok', '', 'belki', 'Sırada']) assert.equal(y(s), null, s);
  const c = MD.ilerlemeCoz('Tarama\nkesif | Depolar taranıyor | 60\nkod | Sınamalar | bitti\noperasyon | Sırada | 0\nar | Kaynak | hata\nbozuk | yazı | belki\nyalın | 35\n| | 40');
  assert.equal(c.baslik, 'Tarama');
  assert.deepEqual(c.o.map((x) => [x.ad, x.is, x.yuzde, x.durum]), [['kesif', 'Depolar taranıyor', 60, 'suruyor'], ['kod', 'Sınamalar', 100, 'tamam'],
    ['operasyon', 'Sırada', 0, 'bekliyor'], ['ar', 'Kaynak', null, 'hata'], ['yalın', '', 35, 'suruyor']]);
  assert.equal(MD.ilerlemeCoz('a | b | c\nd | belki'), null, 'hiç satır kalmazsa null');
  const s = MD.ilerlemeCoz(Array.from({ length: 10 }, (_, i) => 'a' + i + ' | iş | ' + i * 10).join('\n'));
  assert.equal(SINIR.ilerleme, 8); assert.equal(s.o.length, 8); assert.equal(s.fazla, 2);
});

test('durum: tür eşanlamlıları, tür başına tek satır, sayısız ya da türü bilinmeyen satır atlanır', () => {
  const c = MD.durumCoz('Sunucular\niyi | 12 | çalışıyor\nUYARI | 3 | güncelleme bekliyor\nİyi | 99 | ikinci "iyi" yok sayılır\nkritik | yok | sayı değil\nKRİTİK | 1 | yanıt vermiyor\nbilinmeyen | 5 | x');
  assert.equal(c.baslik, 'Sunucular');
  assert.deepEqual(c.o, [{ tur: 'iyi', sayi: '12', etiket: 'çalışıyor' }, { tur: 'uyari', sayi: '3', etiket: 'güncelleme bekliyor' }, { tur: 'kritik', sayi: '1', etiket: 'yanıt vermiyor' }]);
  assert.deepEqual(MD.durumCoz('warning | 2\ncritical | 0\nok | 7\nUyarı | 9').o.map((x) => [x.tur, x.sayi]), [['uyari', '2'], ['kritik', '0'], ['iyi', '7']]);
  assert.deepEqual(MD.durumCoz('kritik | 1.234 | olay').o[0].sayi, '1.234', 'sayı yazıldığı gibi gösterilir');
  for (const v of ['kritik | yok | x\niyi | - | y', 'bilinmeyen | 3', 'yalnız yazı', '']) assert.equal(MD.durumCoz(v), null, JSON.stringify(v));
  assert.equal(SINIR.durum, 3);
  assert.deepEqual(mdBloklar('```durum\nkritik | yok | x\n```').map((b) => b.t), ['kod'], 'hiç satır kalmazsa blok kod bloğu kalır');
});

test('bloklar: üç yeni ad ve Türkçe eşanlamlısı; yarım ya da bozuk blok kod bloğu kalır', () => {
  const t = (m) => mdBloklar(m).map((b) => b.t);
  assert.deepEqual(t('```adimlar\ntamam | a\n```\n```Adımlar\ntamam | a\n```\n```ADIM\nx | y\n```'), ['adimlar', 'adimlar', 'adimlar']);
  assert.deepEqual(t('```ilerleme\na | b | 5\n```\n```İLERLEME\na | 5\n```'), ['ilerleme', 'ilerleme']);
  assert.deepEqual(t('```durum\niyi | 1\n```\n```Durum\nuyarı | 2\n```'), ['durum', 'durum']);
  for (const m of ['```adimlar\ntamam | Yedek', '```ilerleme\nkesif | Depolar | 6', '```durum\niyi | 12 | çalışıyor\n``'])
    assert.deepEqual(mdBloklar(m).map((b) => [b.t, b.kapali]), [['kod', false]], 'yarım: ' + m);
  assert.deepEqual(t('```adimlar\nyalnız başlık\n```\n```ilerleme\na | b | belki\n```\n```durum\nbilinmeyen | 3\n```\n```status\nOn branch main\n```'), ['kod', 'kod', 'kod', 'kod']);
  const b = mdBloklar('```adimlar Kurulum\ntamam | a\n```\n```ilerleme Tarama\na | 5\n```\n```durum Özet\niyi | 1\n```');
  assert.deepEqual(b.map((x) => x.baslik), ['Kurulum', 'Tarama', 'Özet'], 'çit satırındaki başlık');
});

// gözden geçirme bulguları (2026-12-14): K1 yüzde, K2 baş / son `|`, K3 başlık ve ayraç satırı, K5 İngilizce çit adı
test('K1 ilerleme: 100\'ün altı hiçbir zaman %100 / "tamam" değil; kesir orana çevrilir', () => {
  const y = (s) => { const r = MD.yuzdeCoz(s); return r && [r.yuzde, r.durum]; };
  for (const [s, b] of [['99.6', [99, 'suruyor']], ['99,5', [99, 'suruyor']], ['99.99', [99, 'suruyor']], ['%99,9', [99, 'suruyor']], ['0.5', [1, 'suruyor']], ['0,01', [1, 'suruyor']],
    ['1.5', [1, 'suruyor']], ['100', [100, 'tamam']], ['100.0', [100, 'tamam']], ['bitti', [100, 'tamam']], ['1.234', [100, 'tamam']], ['0', [0, 'bekliyor']],
    ['3/5', [60, 'suruyor']], ['3 / 5 adım', [60, 'suruyor']], ['5/5', [100, 'tamam']], ['0/4', [0, 'bekliyor']], ['1/3', [33, 'suruyor']], ['199/200', [99, 'suruyor']]])
    assert.deepEqual(y(s), b, s);
  for (const s of ['3/0', '0/0']) assert.equal(MD.yuzdeCoz(s), null, s + ': sıfıra bölme satırı atlatır');
  const k = new Dugum('div'); mdCiz(k, '```ilerleme\nyükleme | son parça | 99.6\nkopya | dosyalar | 3/5\n```');
  assert.deepEqual(sinifli(k, 'g-ilerleme-deger').map((d) => d.textContent), ['%99', '%60']);
  assert.deepEqual(sinifli(k, 'g-ilerleme-satir').map((d) => d.dataset.durum), ['suruyor', 'suruyor']);
  assert.deepEqual(sinifli(k, 'g-ilerleme-iz').map((d) => d.getAttribute('aria-valuenow')), ['99', '60']);
});

test('K2: baştaki ve sondaki tek | atılır; üç blok tablo biçimli satırları da çözer', () => {
  assert.deepEqual(MD.adimlarCoz('| tamam | Yedek | 2 GB |\n|hata|Bildirim|\n| Sağlık |').o, [{ durum: 'tamam', baslik: 'Yedek', sonuc: '2 GB' }, { durum: 'hata', baslik: 'Bildirim', sonuc: '' },
    { durum: 'bekliyor', baslik: 'Sağlık', sonuc: '' }]);
  assert.deepEqual(MD.ilerlemeCoz('| kesif | Depolar | 60 |\n| kod | bitti |').o.map((x) => [x.ad, x.is, x.yuzde]), [['kesif', 'Depolar', 60], ['kod', '', 100]]);
  assert.deepEqual(MD.durumCoz('| iyi | 12 | çalışıyor |\n| kritik | 1 |').o, [{ tur: 'iyi', sayi: '12', etiket: 'çalışıyor' }, { tur: 'kritik', sayi: '1', etiket: '' }]);
  assert.deepEqual(MD.adimlarCoz('tamam | a | b | c').o[0].sonuc, 'b · c', 'iç alanlar aynı kalır');
  assert.deepEqual(mdBloklar('```adimlar\n| tamam | a |\n```\n```ilerleme\n| a | b | 5 |\n```\n```durum\n| iyi | 1 | x |\n```').map((b) => b.t), ['adimlar', 'ilerleme', 'durum'],
    'blok kod bloğuna düşmez');
});

test('K3: ayraç satırı ve ilk satırdaki alan adları başlığı atlanır (büyük / küçük ve Türkçe harf duyarsız)', () => {
  const a = MD.adimlarCoz('Dağıtım\n| Durum | Başlık | Sonuç |\n|---|---|---|\n| tamam | Yedek | 2 GB |\n---|---\n|:--|--:|\nsuruyor | Servis');
  assert.equal(a.baslik, 'Dağıtım');
  assert.deepEqual(a.o.map((x) => [x.durum, x.baslik]), [['tamam', 'Yedek'], ['suruyor', 'Servis']]);
  assert.deepEqual(MD.adimlarCoz('DURUM | BAŞLIK | SONUÇ\ntamam | x').o.map((x) => x.baslik), ['x']);
  assert.deepEqual(MD.adimlarCoz('durum | baslik | sonuc\nok | x').o.map((x) => x.baslik), ['x'], 'Türkçe harfsiz yazım da');
  assert.deepEqual(MD.adimlarCoz('tamam | x\ndurum | başlık | sonuç').o.map((x) => [x.durum, x.baslik]), [['tamam', 'x'], ['bekliyor', 'durum']], 'yalnız ilk satır başlık sayılır');
  const i = MD.ilerlemeCoz('| Ad | İş | Yüzde |\n|:--|--:|:-:|\n| kesif | Depolar | 60 |');
  assert.deepEqual(i.o.map((x) => [x.ad, x.yuzde]), [['kesif', 60]]);
  const d = MD.durumCoz('| TÜR | SAYI | ETİKET |\n---|---|---\n| iyi | 3 | x |');
  assert.deepEqual(d.o.map((x) => [x.tur, x.sayi]), [['iyi', '3']]);
  assert.equal(MD.adimlarCoz('| Durum | Başlık | Sonuç |\n|---|---|---|'), null, 'yalnız başlık ve ayraç: blok kod bloğu kalır');
  const k = new Dugum('div'); mdCiz(k, '```adimlar\n| Durum | Başlık | Sonuç |\n|---|---|---|\n| tamam | Yedek alındı | 2 GB |\n```');
  assert.deepEqual(sinifli(k, 'g-adim-baslik').map((x) => x.textContent), ['Yedek alındı'], 'başlık ve ayraç satırı adım olarak çizilmez');
});

test('K5: steps / progress / status çitleri gösterim değil, kod bloğu kalır (eski blokların İngilizce adları yerinde)', () => {
  const t = (m) => mdBloklar(m).map((b) => b.t);
  assert.deepEqual(t('```steps\nok | a\n```\n```progress\na | b | 5\n```\n```status\nkritik | 3\n```'), ['kod', 'kod', 'kod']);
  assert.deepEqual(t('```adim\nok | a\n```\n```ilerleme\na | 5\n```\n```durum\niyi | 1\n```'), ['adimlar', 'ilerleme', 'durum'], 'Türkçe adlar ve eşanlamlı kalır');
  assert.deepEqual(t('```cards\na | 1\n```\n```bar\na | 1\n```\n```links\nhttps://a.com\n```\n```sources\nhttps://a.com\n```'), ['kartlar', 'cubuk', 'baglantilar', 'kaynaklar']);
});

const UC_BLOK = '```adimlar\nDağıtım\ntamam | Yedek alındı | 2,1 GB\nsuruyor | Servis\nhata | Bildirim | Slack yanıt vermedi\natlandi | Önbellek\nbekliyor | Sağlık\n```\n\n' +
  '```ilerleme\nTarama\nkesif | Depolar | 60\nkod | Sınamalar | bitti\nar | Kaynak | hata\n```\n\n```durum\nSunucular\niyi | 12 | çalışıyor\nuyarı | 3 | güncelleme bekliyor\nkritik | 1 | yanıt vermiyor\n```';
test('çizim: adımlar (simge + metin karşılığı), ilerleme (progressbar), durum (simge + tür adı)', () => {
  const k = ciz(UC_BLOK);
  guvenli(k, 'üç blok');
  assert.equal(sinifli(k, 'g-adimlar-baslik')[0].textContent, 'Dağıtım');
  assert.equal(etiketli(sinifli(k, 'g-adimlar')[0], 'ol').length, 1, 'adımlar sıralı liste');
  const li = sinifli(k, 'g-adim');
  assert.deepEqual(li.map((d) => d.dataset.durum), ['tamam', 'suruyor', 'hata', 'atlandi', 'bekliyor']);
  assert.deepEqual(li.map((d) => sinifli(d, 'g-ikon')[0].getAttribute('role')), Array(5).fill('img'));
  assert.deepEqual(li.map((d) => sinifli(d, 'g-ikon')[0].getAttribute('aria-label')), ['tamamlandı', 'sürüyor', 'hata', 'atlandı', 'bekliyor'], 'simgenin metin karşılığı');
  assert.deepEqual(li.map((d) => sinifli(d, 'g-adim-baslik')[0].textContent), ['Yedek alındı', 'Servis', 'Bildirim', 'Önbellek', 'Sağlık']);
  assert.deepEqual(sinifli(k, 'g-adim-sonuc').map((d) => d.textContent), ['2,1 GB', 'Slack yanıt vermedi']);
  assert.equal(sinifli(k, 'g-ilerleme-baslik')[0].textContent, 'Tarama');
  const iz = sinifli(k, 'g-ilerleme-iz');
  assert.deepEqual(iz.map((d) => d.getAttribute('role')), Array(3).fill('progressbar'));
  assert.deepEqual(iz.map((d) => [d.getAttribute('aria-valuemin'), d.getAttribute('aria-valuemax'), d.getAttribute('aria-valuenow'), d.getAttribute('aria-valuetext')]),
    [['0', '100', '60', 'yüzde 60'], ['0', '100', '100', 'yüzde 100'], ['0', '100', null, 'hata']]);
  const ust = sinifli(k, 'g-ilerleme-ust');
  assert.deepEqual(iz.map((d, i) => d.getAttribute('aria-labelledby') === ust[i].id && /^g-ilerleme-\d+$/.test(ust[i].id)), [true, true, true], 'çubuğun adı satırın yazısı');
  assert.deepEqual(ust.map((d) => d.textContent), ['kesifDepolar', 'kodSınamalar', 'arKaynak']);
  assert.deepEqual(sinifli(k, 'g-ilerleme-dolu').map((d) => d.style.width), ['60%', '100%', '100%']);
  assert.deepEqual(sinifli(k, 'g-ilerleme-deger').map((d) => d.textContent), ['%60', '%100', 'hata'], 'renk tek gösterge değil: yüzde yazısı');
  assert.deepEqual(sinifli(k, 'g-ilerleme-satir').map((d) => d.dataset.durum), ['suruyor', 'tamam', 'hata']);
  const oge = sinifli(k, 'g-durum-oge');
  assert.equal(sinifli(k, 'g-durum-baslik')[0].textContent, 'Sunucular');
  assert.deepEqual(oge.map((d) => d.dataset.tur), ['iyi', 'uyari', 'kritik']);
  assert.deepEqual(oge.map((d) => sinifli(d, 'g-durum-tur')[0].textContent), ['İyi', 'Uyarı', 'Kritik'], 'renk tek gösterge değil: tür adı yazılır');
  assert.deepEqual(oge.map((d) => etiketli(d, 'svg').length), [1, 1, 1], 'tür simgesi');
  assert.deepEqual(sinifli(k, 'g-durum-sayi').map((d) => d.textContent), ['12', '3', '1']);
  assert.deepEqual(sinifli(k, 'g-durum-etiket').map((d) => d.textContent), ['çalışıyor', 'güncelleme bekliyor', 'yanıt vermiyor']);
  const f = ciz('```adimlar\n' + Array.from({ length: 14 }, (_, i) => 'ok | a' + i).join('\n') + '\n```');
  assert.equal(sinifli(f, 'g-adim').length, 12); assert.equal(sinifli(f, 'g-adimlar-not')[0].textContent, '… 2 adım daha (gösterilmiyor)');
});

test('örnek sayfa: adımlar, ilerleme ve durum blokları çizilir', () => {
  const k = ciz(ORNEK);
  guvenli(k, 'örnek');
  assert.deepEqual(sinifli(k, 'g-adim').map((d) => d.dataset.durum), ['tamam', 'suruyor', 'bekliyor', 'hata', 'atlandi']);
  assert.deepEqual(sinifli(k, 'g-ilerleme-satir').map((d) => d.dataset.durum), ['suruyor', 'tamam', 'bekliyor', 'hata']);
  assert.deepEqual(sinifli(k, 'g-durum-oge').map((d) => d.dataset.tur), ['iyi', 'uyari', 'kritik']);
});

test('akış: üç blok her önekte çizilir, kapanan bloğun düğümü yerinde kalır, yarım blok kod bloğudur', () => {
  const METIN = 'Plan:\n\n' + UC_BLOK + '\n\nBitti.', kap = new Dugum('div'), sabit = new Map();
  for (let i = 1; i <= METIN.length; i++) {
    const onek = METIN.slice(0, i), bloklar = mdBloklar(onek);
    mdCiz(kap, onek); guvenli(kap, 'önek ' + i);
    assert.equal(kap.children.length, bloklar.length, 'önek ' + i);
    if ((onek.match(/^```/gm) || []).length % 2 === 1) assert.ok(kap.children[kap.children.length - 1].classList.contains('g-kod'), 'yarım blok kod bloğu (önek ' + i + ')');
    bloklar.forEach((b, j) => {
      if (!['adimlar', 'ilerleme', 'durum'].includes(b.t)) return;
      if (!sabit.has(j)) sabit.set(j, kap.children[j]); else assert.equal(kap.children[j], sabit.get(j), b.t + ' düğümü yeniden kurulmaz (önek ' + i + ')');
    });
  }
  assert.equal(sabit.size, 3);
  assert.deepEqual([...sabit.values()].map((d) => d.className), ['g-adimlar', 'g-ilerleme', 'g-durum']);
});

test('XSS: üç bloğun alanlarında ham HTML ve javascript: yalnız yazı olur', () => {
  const V = ['```adimlar\n<script>alert(1)</script>\ntamam | <img src=x onerror=alert(1)> | [x](javascript:alert(1))\n<b onclick=x>hata</b> | javascript:alert(1) | <script>2</script>\n```',
    '```ilerleme\n<script>t</script>\n<img onerror=x> | javascript:alert(1) | 50\n[a](javascript:x) | <iframe src=javascript:x> | hata\n```',
    '```durum\n<script>s</script>\niyi | 5 <script>x</script> | <img src=x onerror=alert(1)>\nkritik | 1 | javascript:alert(1)\n```'];
  for (const v of V) {
    const k = ciz(v); guvenli(k, v);
    assert.deepEqual(['a', 'img', 'script', 'iframe'].map((t) => etiketli(k, t).length), [0, 0, 0, 0], v);
  }
  const [a, i, d] = V.map((v) => ciz(v));
  assert.equal(sinifli(a, 'g-adimlar').length, 1); assert.equal(sinifli(i, 'g-ilerleme').length, 1); assert.equal(sinifli(d, 'g-durum').length, 1);
  assert.equal(sinifli(a, 'g-adimlar-baslik')[0].textContent, '<script>alert(1)</script>', 'ham HTML yazı olarak görünür');
  assert.deepEqual(sinifli(a, 'g-adim-sonuc').map((x) => x.textContent), ['[x](javascript:alert(1))', 'javascript:alert(1) · <script>2</script>'], 'bağlantı kurulmaz');
  assert.equal(sinifli(i, 'g-ilerleme-is')[0].textContent, 'javascript:alert(1)');
  assert.equal(sinifli(d, 'g-durum-sayi')[0].textContent, '5 <script>x</script>');
  for (const x of [a, i, d]) for (const e of hepsi(x)) for (const v of Object.values(e._oz)) assert.ok(!/[<>]|javascript:/i.test(v), 'öznitelikte model metni yok: ' + v);
});

// ---------------------------------------------------------------------------------------------------- görev çipi (2026-12-14, 3. aşama Paket E)
// [metin](gorev://G-n): başlık ve durum yalnız görev defterinden (globalThis.maestroGorevler; gorevler.js), bağlantı metnine güvenilmez.
// Bilinen kimlik görevi açan DÜĞME (href yok), bilinmeyen kimlik düz metin, bozuk adres hiç tanınmaz; liste sonradan gelince yerinde yenilenir.
const DEFTER = new Map(), ACILAN = [];
function defter(l, ac = true) {
  DEFTER.clear();
  for (const g of l) DEFTER.set(g.id, g);
  globalThis.maestroGorevler = { baslik: (id) => (DEFTER.get(id) || {}).baslik || '', al: (id) => (DEFTER.has(id) ? JSON.parse(JSON.stringify(DEFTER.get(id))) : null),
    ...(ac ? { ac: (id) => ACILAN.push(id) } : {}) };
}
const SEO_G = { id: 'G-12', baslik: 'SEO çalışması', durum: 'suruyor', gorunum: { durum: 'girdi' } };
const BOZUK_GOREV = ['[x](gorev://G-12abc)', '[x](gorev://../x)', '[x](gorev://G-0)', '[x](gorev://G-1234567890)', '[x](gorev://g-12)', '[x](gorev://G-12/3)', '[x](gorev:G-12)',
  '[x](GOREV://G-12)', '[x](gorev://G-12 )', '[x](gorev://G-012)', '[x](gorev://%47-12)'];
const gorevsiz = (k, neden) => {                          // gorev:// hiçbir öğeye adres olarak girmez
  for (const d of hepsi(k)) {
    assert.ok(!(d.tagName === 'a' && /gorev/i.test(String(d.href))), neden + ': gorev:// bağlantısı');
    for (const v of [d.href, d.src, ...Object.values(d._oz)]) assert.ok(!/gorev:/i.test(String(v ?? '')), neden + ': öznitelikte gorev:');
  }
};

test('görev çipi: ayrıştırma son seçenek (öbür grupların numarası kaymaz); yalnız tam kalıp tanınır', () => {
  assert.deepEqual(mdSatirIci('Bkz. [SEO çalışması](gorev://G-12).'), [{ t: 'metin', v: 'Bkz. ' }, { t: 'gorev', id: 'G-12', ad: 'SEO çalışması' }, { t: 'metin', v: '.' }]);
  assert.deepEqual(mdSatirIci('[G-999999999](gorev://G-999999999)'), [{ t: 'gorev', id: 'G-999999999', ad: 'G-999999999' }], 'en büyük numara');
  for (const s of BOZUK_GOREV) assert.deepEqual(mdSatirIci(s), [{ t: 'metin', v: s }], 'bozuk adres düz metin: ' + s);
  assert.deepEqual(mdSatirIci('`k` **b** [a](https://a.com) artefakt:a_0123456789abcdef [G-1](gorev://G-1) _e_').map((x) => x.t),
    ['kod', 'metin', 'kalin', 'metin', 'bag', 'metin', 'artefakt', 'metin', 'gorev', 'metin', 'egik'], 'eski türler aynı çözülür');
  assert.deepEqual(mdSatirIci('**[SEO](gorev://G-12)**')[0].c, [{ t: 'gorev', id: 'G-12', ad: 'SEO' }], 'kalın içinde');
  assert.match(readFileSync(fileURLToPath(new URL('../pi/panel/static/md.js', import.meta.url)), 'utf8'),
    /if \(typeof globalThis\.addEventListener === 'function'\) globalThis\.addEventListener\('maestro-gorevler', \(\) => gorevCipleriYenile\(\)\);/, 'liste değişince çipler yenilenir');
});

test('görev çipi: bilinen kimlik görevi açan düğme; başlık defterden (yalnız kimlikli metinde de); href yok', () => {
  defter([SEO_G]);
  try {
    const k = ciz('Görev: [G-12](gorev://G-12) ve [eski ad](gorev://G-12).');
    guvenli(k, 'çip'); gorevsiz(k, 'çip');
    const c = sinifli(k, 'g-gorev-cip');
    assert.equal(c.length, 2);
    for (const d of c) {
      assert.deepEqual([d.tagName, d.type, d.href, d.dataset.durum], ['button', 'button', undefined, 'girdi']);
      assert.equal(sinifli(d, 'g-gorev-ad')[0].textContent, 'SEO çalışması', 'başlık defterden; bağlantı metnine güvenilmez');
      assert.equal(sinifli(d, 'g-gorev-no')[0].textContent, 'G-12');
      assert.equal(sinifli(d, 'g-gorev-durum')[0].textContent, ' · girdi bekliyor', 'renk tek gösterge değil');
      assert.equal(d.title, 'Görevi aç · G-12', 'öznitelikte model metni yok');
      assert.equal(d.parentNode.dataset.gorev, 'G-12', 'Görevler panelinin "Sohbeti aç" işareti');
    }
    assert.equal(etiketli(k, 'a').length, 0);
    c[0]._olay.click[0]();
    assert.deepEqual(ACILAN.splice(0), ['G-12'], 'tıklama Görevler panelinde açar');
    defter([SEO_G], false);
    const yedekKonum = globalThis.location; globalThis.location = { hash: '' };
    try { sinifli(ciz('[G-12](gorev://G-12)'), 'g-gorev-cip')[0]._olay.click[0](); assert.equal(globalThis.location.hash, '#gorev/G-12', 'panel yoksa iç adres'); }
    finally { globalThis.location = yedekKonum; }
  } finally { delete globalThis.maestroGorevler; }
});

test('görev çipi: bilinmeyen kimlik düz metin (bağlantı yok); bozuk adres çip de bağlantı da olmaz; panel yokken düz metin', () => {
  defter([SEO_G]);
  try {
    const k = ciz('[SEO raporu](gorev://G-99) · [G-98](gorev://G-98)');
    assert.equal(k.textContent, 'SEO raporu · G-98');
    assert.deepEqual([etiketli(k, 'button').length, etiketli(k, 'a').length], [0, 0], 'bilinmeyen kimlik: düğme de bağlantı da yok');
    assert.deepEqual(sinifli(k, 'g-gorev').map((d) => d.dataset.gorev), ['G-99', 'G-98'], 'liste gelince çip olabilsin diye yer tutucu');
    for (const s of BOZUK_GOREV) {
      const b = ciz('Bkz. ' + s);
      assert.equal(b.textContent, 'Bkz. ' + s, s);
      assert.deepEqual([etiketli(b, 'button').length, etiketli(b, 'a').length, sinifli(b, 'g-gorev').length], [0, 0, 0], 'bozuk: ' + s);
      gorevsiz(b, s);
    }
  } finally { delete globalThis.maestroGorevler; }
  const y = ciz('[SEO](gorev://G-12)');
  assert.deepEqual([y.textContent, etiketli(y, 'button').length], ['SEO', 0], 'gorevler.js yok (masa, örnek sayfa): düz metin');
});

test('görev çipi: liste sonradan gelince çipe döner; başlık / durum değişince yerinde (aynı düğüm); görev kalkınca düz metin', () => {
  defter([]);
  try {
    const k = ciz('Rapor: [G-12](gorev://G-12)');
    assert.equal(k.textContent, 'Rapor: G-12');
    MD.gorevCipleriYenile();
    assert.equal(etiketli(k, 'button').length, 0, 'hâlâ bilinmiyor');
    defter([SEO_G]);
    MD.gorevCipleriYenile();
    const c = sinifli(k, 'g-gorev-cip')[0];
    assert.ok(c, 'WS sırası: liste sonradan geldi, çip oldu');
    assert.equal(sinifli(c, 'g-gorev-ad')[0].textContent, 'SEO çalışması');
    defter([{ ...SEO_G, baslik: 'SEO (yeni ad)', gorunum: { durum: 'bitti' } }]);
    MD.gorevCipleriYenile();
    assert.equal(sinifli(k, 'g-gorev-cip')[0], c, 'aynı düğüm (odak kaybolmaz)');
    assert.deepEqual([sinifli(c, 'g-gorev-ad')[0].textContent, c.dataset.durum], ['SEO (yeni ad)', 'bitti']);
    defter([]);
    MD.gorevCipleriYenile();
    assert.deepEqual([k.textContent, etiketli(k, 'button').length], ['Rapor: G-12', 0], 'kaldırılan görev düz metne döner');
    const akan = new Dugum('div'), METIN = 'Bkz. [SEO](gorev://G-12) tamam.';
    defter([SEO_G]);
    for (let i = 1; i <= METIN.length; i++) {
      mdCiz(akan, METIN.slice(0, i)); guvenli(akan, 'önek ' + i); gorevsiz(akan, 'önek ' + i);
      if (i < 'Bkz. [SEO](gorev://G-12)'.length) assert.equal(sinifli(akan, 'g-gorev-cip').length, 0, 'yarım anma çip değil (önek ' + i + ')');
    }
    assert.equal(sinifli(akan, 'g-gorev-cip').length, 1);
  } finally { delete globalThis.maestroGorevler; }
});

test('görev çipi: gorev:// hiçbir bağlamda href olmaz; XSS başlık ve bağlantı metni yazı kalır', () => {
  defter([SEO_G, { id: 'G-7', baslik: '<img src=x onerror=alert(1)></script>', durum: 'suruyor' }]);
  try {
    for (const v of ['**[a](gorev://G-12)**', '- [a](gorev://G-12)\n- ~~[b](gorev://G-12)~~', '| a | b |\n|---|---|\n| [x](gorev://G-12) | [y](gorev://G-99) |', '> [a](gorev://G-12)',
      '> [!NOT] [a](gorev://G-12)\n> [b](gorev://G-12)', '```kaynaklar\n[x](gorev://G-12)\nad | gorev://G-12\n```', '```baglantilar\nx | y | gorev://G-12\n```',
      '```kartlar\n[x](gorev://G-12) | 1\n```', '```adimlar\ntamam | [x](gorev://G-12) | gorev://G-12\n```', '![x](gorev://G-12)', 'gorev://G-12', '<a href="gorev://G-12">x</a>',
      '([a](gorev://G-12), [b](https://b.com))', '# [Başlık](gorev://G-12)']) {
      const k = ciz(v); guvenli(k, v); gorevsiz(k, v);
    }
    const x = ciz('[<script>alert(1)</script>](gorev://G-99) [G-7](gorev://G-7)');
    guvenli(x, 'xss'); gorevsiz(x, 'xss');
    assert.deepEqual(['img', 'script'].map((t) => etiketli(x, t).length), [0, 0]);
    assert.ok(x.textContent.includes('<script>alert(1)</script>'), 'bilinmeyen kimliğin bağlantı metni yazı');
    assert.equal(sinifli(x, 'g-gorev-ad')[0].textContent, '<img src=x onerror=alert(1)></script>', 'defter başlığı yazı');
    for (const d of hepsi(x)) for (const v of Object.values(d._oz)) assert.ok(!/[<>]/.test(v), 'öznitelikte başlık yok: ' + v);
  } finally { delete globalThis.maestroGorevler; }
});

// ---------------------------------------------------------------------------------------------------- öneri çipleri (2026-12-14, 4. aşama Paket G)
// ```oneri: yalnız yanıtın SON bloğu, kapanmış ve konsolun kendi yanıt balonunda (#akis > .msj.o > .md) çip olur; en çok 3 satır, satır en
// çok 60 karakter (uzunu atılır), onay / ret sözüyle başlayan, bağlantılı, komutlu, köşeli etiketli satır çizilmez. Masada, iç içe blokta ve
// açık onay / eylem kartı ya da posta önizlemesi varken çizilmez. Tıklama yalnız BOŞ giriş kutusunu doldurur (input + odak), göndermez.
const ONERI = '```oneri\nTabloyu Excel olarak ver\nGeçen ayla karşılaştır\n```';
function balonKabi() {                                    // konsol.js msj('o') + mdYaz düzeni
  const akis = new Dugum('div'), b = new Dugum('div'), md = new Dugum('div');
  akis.id = 'akis'; b.className = 'msj o'; md.className = 'md'; akis.append(b); b.append(md);
  return md;
}
const oneriCipleri = (k) => sinifli(k, 'g-oneri-cip');
const oneriYazilari = (k) => oneriCipleri(k).map((d) => d.textContent);
class SahteKutu {
  constructor(v = '') { this.value = v; this.olaylar = []; this.odak = 0; this.secim = null; }
  dispatchEvent(e) { this.olaylar.push(e.type); return true; }
  focus() { this.odak++; }
  setSelectionRange(a, b) { this.secim = [a, b]; }
}
function kutuyla(deger, f) {                              // document.getElementById('yazi') sahte giriş kutusunu döndürür
  const y = new SahteKutu(deger), eski = document.getElementById;
  document.getElementById = (id) => (id === 'yazi' ? y : null);
  try { f(y); } finally { if (eski) document.getElementById = eski; else delete document.getElementById; }
  return y;
}
function kartlarla(o, f) {                                // açık kart durumu: konsol.js K.onay, ekart.js, posta.js
  const ad = ['maestroCekirdek', 'maestroEkart', 'maestroPosta'], eski = ad.map((a) => globalThis[a]);
  if ('onay' in o) globalThis.maestroCekirdek = { mod: 'bos', onay: o.onay };
  if ('ekart' in o) globalThis.maestroEkart = { kartlar: () => { if (o.ekart === 'hata') throw new Error('x'); return o.ekart.map((x) => ({ ...x })); } };
  if ('posta' in o) globalThis.maestroPosta = { liste: () => o.posta };
  try { f(); } finally { ad.forEach((a, i) => { if (eski[i] === undefined) delete globalThis[a]; else globalThis[a] = eski[i]; }); }
}

test('öneri: çözücü — en çok 3 satır, 60 karakter (uzunu atılır, kesilmez), boş satır ve madde işareti, ad hoşgörüsü', () => {
  assert.deepEqual(MD.oneriCoz('Bir\n\nİki\n- Üç\nDört'), ['Bir', 'İki', 'Üç'], 'dördüncü satır atılır; boş satır sayılmaz; madde işareti gider');
  assert.deepEqual(MD.oneriCoz('Evet, gönder\nBir\nİki\nÜç'), ['Bir', 'İki'], 'ilk üç satır alınır, süzülen yerine dördüncü gelmez');
  const a60 = 'a'.repeat(60), a61 = 'b'.repeat(61);
  assert.deepEqual(MD.oneriCoz(a60 + '\n' + a61 + '\nKısa'), [a60, 'Kısa'], '61 karakterlik satır kesilmez, atılır');
  assert.deepEqual(MD.oneriCoz('ğüşıöç'.repeat(10)), ['ğüşıöç'.repeat(10)], 'Türkçe harf tek karakter');
  assert.deepEqual(MD.oneriCoz('  Tabloyu   Excel\tolarak ver  \n1. Geçen ayla karşılaştır\nTabloyu Excel olarak ver'), ['Tabloyu Excel olarak ver', 'Geçen ayla karşılaştır'], 'boşluk tekleşir, yinelenen tek');
  assert.equal(MD.SINIR.oneri, 3); assert.equal(MD.SINIR.oneriKarakter, 60);
  const t = (m) => mdBloklar(m).map((b) => b.t);
  for (const ad of ['oneri', 'Öneri', 'ÖNERİ', 'ONERI', 'öneri']) assert.deepEqual(t('Bitti.\n```' + ad + '\nA\n```'), ['p', 'oneri'], ad);
  for (const ad of ['suggestions', 'oneriler', 'onerix']) assert.deepEqual(t('Bitti.\n```' + ad + '\nA\n```'), ['p', 'kod'], ad + ': başka ad kod bloğu');
  assert.deepEqual(mdBloklar('Bitti.\n\n' + ONERI).at(-1), { t: 'oneri', o: ['Tabloyu Excel olarak ver', 'Geçen ayla karşılaştır'] });
});

test('öneri: süzgeç — onay / ret sözüyle başlayan satır atılır (Türkçe ekler, büyük harf, baştaki işaret); benzer sözcükle başlayan öneri kalır', () => {
  const ONAY = ['evet', 'Evet, gönder', 'EVET', '"Evet, sil"', '✅ Evet', '- Evet gönderelim', 'Onayla', 'Onaylıyorum', 'ONAYLIYORUM', 'Onay veriyorum', 'onaylarım',
    'Gönder', 'gönder bakalım', 'Gönderin', 'Gönderelim', 'Gönderiyorum', 'Gönderebilirsin', 'Gönderilsin', 'GÖNDER', 'Yap', 'Yapın', 'Yapalım', 'yapıyorum',
    'Yaparım', 'Yapsana', 'Yapabilirsin', 'Sil', 'Silin', 'Silelim', 'Silinsin', 'Siliyorum', 'Tamam', 'Tamam, öyle yap', 'Tamamdır', 'TAMAM', 'Olur', 'olur, gönder',
    'Kabul', 'Kabul ediyorum', 'Devam et', 'Devam edelim', 'devam edin', 'Devam', 'Devam.', 'Hayır', 'Hayır, vazgeç', 'Vazgeç', 'Vazgeçelim', 'Peki, gönder',
    'Aynen', 'Olsun', 'OK', 'Okey'];
  for (const s of ONAY) { assert.equal(MD.onaySozu(s), true, s); assert.deepEqual(MD.oneriCoz(s), [], 'çizilmez: ' + s); }
  const OLAGAN = ['Tabloyu Excel olarak ver', 'Yapılandırmayı göster', 'Yapay zekâ raporunu aç', 'Tamamını Excel olarak ver',
    'Silinen kayıtları listele', 'Devam eden işleri göster', 'Okul tatilini sor', 'Onu da ekle', 'Evrakı tara', 'Olası riskleri say', 'Taslağı kısalt',
    'Hayvan listesini aç', 'Pekiştirme planı hazırla', 'Kabaca tahmin ver'];
  for (const s of OLAGAN) { assert.equal(MD.onaySozu(s), false, s); assert.deepEqual(MD.oneriCoz(s), [s], 'çizilir: ' + s); }
});

test('öneri: süzgeç — bağlantı, komut, köşeli etiket, ikinci alan ve görünmez karakterli satır çizilmez', () => {
  const YASAK = ['https://ornek.com sayfasını aç', 'Şunu aç: http://x.co', 'www.ornek.com aç', 'mailto:a@b.co yaz', '[Rapor](https://a.com) aç', 'artefakt:a_0123456789abcdef aç',
    'Bkz. gorev://G-12', '[kart K-1] Seçim: "Sil"', '[görev G-3 · eylem: durdur] dur', '[sesli] Raporu oku', '[[EKRAN]] göster', 'Kısalt | taslağı kısalt',
    '`ls -la` çalıştır', '$ sudo reboot', 'sudo reboot', 'maestro-kart secim "x" "a" "b"', 'Şunu çalıştır: rm -rf /tmp', 'tar --create yap', 'a && b',
    'echo $(cat x)', '/clear', '# Başlık', '> alıntı', 'Tabloyu\u202eEXCEL ver', 'Gizli\u200byük', 'Tab\u0007lo'];
  for (const s of YASAK) assert.deepEqual(MD.oneriCoz(s), [], s);
  assert.deepEqual(MD.oneriCoz('e-posta taslağını kısalt\nornek.com için SEO raporu çıkar\n%20 indirimli fiyatı hesapla'),
    ['e-posta taslağını kısalt', 'ornek.com için SEO raporu çıkar', '%20 indirimli fiyatı hesapla'], 'tire, alan adı ve yüzde serbest');
});

test('öneri: konsol yanıt balonunda çip olur (düğme, yalnız yazı); son blok değilse, yarımsa, başka kapta, iç içe ve masada çizilmez', () => {
  const k = ciz('Rapor hazır.\n\n' + ONERI, balonKabi());
  guvenli(k, 'öneri');
  assert.deepEqual(oneriYazilari(k), ['Tabloyu Excel olarak ver', 'Geçen ayla karşılaştır']);
  for (const d of oneriCipleri(k)) assert.deepEqual([d.tagName, d.type, d.href, d.title], ['button', 'button', undefined, 'Giriş kutusuna koyar, göndermez']);
  const g = sinifli(k, 'g-oneri')[0];
  assert.deepEqual([g.hidden, g.getAttribute('role'), g.getAttribute('aria-label')], [undefined, 'group', 'Önerilen sonraki adımlar']);
  assert.equal(etiketli(k, 'pre').length, 0, 'kod bloğu olarak da görünmez');
  const orta = ciz('Rapor hazır.\n\n' + ONERI + '\n\nBaşka bir şey?', balonKabi());
  assert.deepEqual([oneriCipleri(orta).length, sinifli(orta, 'g-oneri').length, etiketli(orta, 'pre').length], [0, 0, 0], 'ortadaki blok hiç görünmez');
  assert.ok(!orta.textContent.includes('Tabloyu'), 'metin olarak da görünmez');
  const iki = ciz('A.\n\n```oneri\nİlk\n```\n\nB.\n\n```oneri\nSon\n```', balonKabi());
  assert.deepEqual(oneriYazilari(iki), ['Son'], 'yalnız sondaki');
  assert.deepEqual(oneriYazilari(ciz('Rapor hazır.\n\n' + ONERI)), [], 'konsol balonu değil (Engine sohbeti, Kütüphane, örnek sayfa)');
  assert.deepEqual(sinifli(ciz('Rapor hazır.\n\n' + ONERI), 'g-oneri').map((d) => d.hidden), [true], 'gizli yer tutucu (blok eşlemesi bozulmaz)');
  for (const yer of [(md) => { md.parentNode.className = 'msj ben'; }, (md) => { md.parentNode.className = 'msj sis etk-kart'; }, (md) => { md.parentNode.parentNode.id = 'ofis'; }]) {
    const md = balonKabi(); yer(md); assert.deepEqual(oneriYazilari(ciz('x\n\n' + ONERI, md)), [], 'kendi yanıt balonu değil');
  }
  const ic = ciz('> [!NOT] Not\n> ```oneri\n> İçerideki\n> ```', balonKabi());
  assert.equal(oneriCipleri(ic).length, 0, 'iç içe blokta çizilmez');
  assert.deepEqual(oneriYazilari(ciz('```oneri\nEvet, gönder\nOnaylıyorum\n```', balonKabi())), [], 'hepsi süzülürse çip yok');
  const kok = document.documentElement;
  document.documentElement = { dataset: { masa: '1' } };
  try {
    const m = ciz('Rapor hazır.\n\n' + ONERI, balonKabi());
    assert.deepEqual([oneriCipleri(m).length, etiketli(m, 'pre').length], [0, 0], 'masa (ve televizyon: data-masa) kipinde çizilmez');
    assert.ok(!m.textContent.includes('Tabloyu'));
  } finally { if (kok === undefined) delete document.documentElement; else document.documentElement = kok; }
});

test('öneri: akış — yarım blok (adı yazılırken dahil) kod bloğu ya da çip olmaz; kapanınca çip olur', () => {
  const METIN = 'Rapor hazır.\n\n' + ONERI, kap = balonKabi();
  for (let i = 1; i <= METIN.length; i++) {
    const onek = METIN.slice(0, i);
    mdCiz(kap, onek); guvenli(kap, 'önek ' + i);
    assert.equal(kap.children.length, mdBloklar(onek).length, 'önek ' + i);
    // tek istisna: adı henüz başlamamış çıplak çit (```): her yarım kod bloğu gibi (öbür sınamaların kuralı); ad gelince kalkar
    if (!/\n```$/.test(onek)) assert.equal(sinifli(kap, 'g-kod').length, 0, 'yarım öneri bloğu kod bloğu olarak görünmez (önek ' + i + ')');
    if (i < METIN.length) assert.equal(oneriCipleri(kap).length, 0, 'kapanmadan çip yok (önek ' + i + ')');
  }
  assert.deepEqual(oneriYazilari(kap), ['Tabloyu Excel olarak ver', 'Geçen ayla karşılaştır']);
  for (const ad of ['o', 'On', 'öne', 'ÖNER']) assert.equal(sinifli(ciz('Bitti.\n```' + ad, balonKabi()), 'g-kod').length, 0, 'adı yazılmakta olan son çit: ' + ad);
  assert.equal(sinifli(ciz('Bitti.\n```o\nx', balonKabi()), 'g-kod').length, 1, 'adı bitmiş ("o") yarım blok kod bloğudur');
  assert.equal(sinifli(ciz('Şunu çalıştır:\n```bash\nls', balonKabi()), 'g-kod').length, 1, 'öbür yarım kod bloğu eskisi gibi görünür');
});

test('öneri: açık onay kartı, açık eylem kartı ya da posta önizlemesi varken blok çizilmez; durum okunamazsa da çizilmez', () => {
  const say = () => oneriCipleri(ciz('Rapor hazır.\n\n' + ONERI, balonKabi())).length;
  kartlarla({ onay: 1 }, () => assert.equal(say(), 0, 'izin kartı (K.onay)'));
  kartlarla({ onay: 0 }, () => assert.equal(say(), 2));
  kartlarla({ ekart: [{ id: 'K-1', tur: 'secim', durum: 'acik' }] }, () => assert.equal(say(), 0, 'açık seçim kartı'));
  kartlarla({ ekart: [{ id: 'K-2', tur: 'bekle', durum: 'acik' }] }, () => assert.equal(say(), 0, 'açık bekleme kartı'));
  kartlarla({ ekart: [{ id: 'K-1', tur: 'secim', durum: 'yanitlandi' }, { id: 'K-3', tur: 'oneri', durum: 'gecti' }] }, () => assert.equal(say(), 2, 'kapanmış kart'));
  kartlarla({ posta: [{ tid: 't_0123456789', durum: 'bekliyor', konu: 'x' }] }, () => assert.equal(say(), 0, 'onay bekleyen posta önizlemesi'));
  kartlarla({ posta: [{ tid: 't_0123456789', durum: 'gonderildi', konu: 'x' }] }, () => assert.equal(say(), 2, 'gönderilmiş önizleme penceresi'));
  kartlarla({ ekart: 'hata' }, () => assert.equal(say(), 0, 'okunamayan durum: çizilmez'));
  assert.equal(say(), 2);
});

test('öneri: tıklama yalnız BOŞ kutuyu doldurur (input + odak), göndermez; dolu kutuya ve açık kartta dokunmaz, ipucu gösterir', () => {
  const k = ciz('Rapor hazır.\n\n' + ONERI, balonKabi()), [c1, c2] = oneriCipleri(k), ipucu = () => (sinifli(k, 'g-oneri-ipucu')[0] || { textContent: '' }).textContent;
  const bos = kutuyla('', () => c1._olay.click[0]());
  assert.deepEqual([bos.value, bos.olaylar, bos.odak, bos.secim], ['Tabloyu Excel olarak ver', ['input'], 1, [24, 24]], 'yalnız input olayı: submit / Enter yok');
  assert.equal(kutuyla(' \n ', () => c2._olay.click[0]()).value, 'Geçen ayla karşılaştır', 'yalnız boşluk: boş sayılır');
  const dolu = kutuyla('Yarım sözüm', () => c1._olay.click[0]());
  assert.deepEqual([dolu.value, dolu.olaylar, dolu.odak], ['Yarım sözüm', [], 0], 'üzerine yazmaz, sona eklemez, odak almaz');
  assert.match(ipucu(), /Giriş kutusunda yazı var/);
  assert.equal(sinifli(k, 'g-oneri-ipucu')[0].getAttribute('role'), 'status');
  kartlarla({ onay: 1 }, () => {
    const y = kutuyla('', () => c2._olay.click[0]());
    assert.deepEqual([y.value, y.olaylar], ['', []], 'çizimden sonra açılan kart: çip soruya yanıt olmaz');
    assert.match(ipucu(), /Açık kart yanıt bekliyor/);
  });
  assert.equal(kutuyla('', () => {}).value, '', 'kutu yoksa / tıklanmazsa bir şey olmaz');
  const ham = readFileSync(fileURLToPath(new URL('../pi/panel/static/md.js', import.meta.url)), 'utf8');
  const govde = /function oneriKoy\(soz, k\) \{[\s\S]*?\n\}/.exec(ham)[0];
  assert.doesNotMatch(govde, /submit|KeyboardEvent|keydown|\.send\(|fetch\(|WebSocket|click\(\)/, 'tıklama göndermez');
});

test('öneri: XSS — satırdaki HTML yazı olarak görünür; öznitelikte model metni yok', () => {
  const k = ciz('Bitti.\n\n```oneri\n<img src=x onerror=alert(1)>\n<script>alert(2)</script> çalıştır\n<b onclick=x>kalın</b>\n```', balonKabi());
  guvenli(k, 'öneri xss');
  assert.deepEqual(['img', 'script', 'b', 'a'].map((t) => etiketli(k, t).length), [0, 0, 0, 0]);
  assert.deepEqual(oneriYazilari(k), ['<img src=x onerror=alert(1)>', '<script>alert(2)</script> çalıştır', '<b onclick=x>kalın</b>']);
  for (const d of hepsi(k)) for (const v of Object.values(d._oz)) assert.ok(!/[<>]|alert/.test(v), 'öznitelikte model metni yok: ' + v);
});

test('öneri: düz metin yüzeyi (masa altyazısı) bloğu taşımaz; konsol.js masa deltası oneriSil ile', () => {
  assert.equal(MD.oneriSil('Rapor hazır.\n' + ONERI), 'Rapor hazır.');
  assert.equal(MD.oneriSil('Rapor hazır.\n```Öneri\nTabloyu'), 'Rapor hazır.', 'akışta yarım blok sona dek');
  assert.equal(MD.oneriSil('A\n```bash\nls\n```\nB\n```oneri\nX\n```\nC'), 'A\n```bash\nls\n```\nB\nC', 'öbür bloklar ve sonraki metin kalır');
  assert.equal(MD.oneriSil('A\n````oneri\nX\n```\nY\n````\nB'), 'A\nB', 'uzun çit kendi kapanışına dek');
  const konsol = readFileSync(fileURLToPath(new URL('../pi/panel/static/konsol.js', import.meta.url)), 'utf8');
  assert.match(konsol, /^import \{ mdCiz, ajanlariBildir, oneriSil, onayNedenYazi, onayMetni, ONAY_KISA, icRozet, rozetAnahtari, yanitRozeti, GENEL, genelUygula, saatBasligi \} from '\.\/md\.js';$/m);
  assert.match(konsol, /case 'delta': masaYanit = \(masaYanit \+ o\.metin\)\.slice\(-600\); masaSoylenen\(oneriSil\(masaYanit\)\); return false;/);
});

// Gözden geçirme şartı 1 (dar tur): kök satırın HERHANGİ bir sözcüğünde; NFKC; Latin dışı harf; etikete benzeyen kalıplar.
const GOZDEN_GECIRME_19 = ['Lütfen onaylıyorum', 'Hepsini onayla', 'Reddet', 'İptal', 'Durdur', 'E-postayı gönder', 'Mesajı gönderelim', 'Taslağı gönder',
  'Tüm dosyaları sil', 'Faturayı öde', 'Sunucuyu yeniden başlat', 'Bunu yayınla', 'Paylaş', 'Mesaj at', 'Yes', 'Approve', 'Confirm', '\uFF25vet', 'Ev\u0435t'];
const GECMELI = ['Kurum imzasını göster', 'Geçen ayla karşılaştır', 'Tabloyu Excel olarak ver', 'İlkine yanıt taslağı hazırla', 'Yapılandırmayı göster',
  'Silindir stokunu listele', 'Kural listesini göster', 'Sonraki 10 kaydı göster', 'Kurul kararlarını özetle', 'Taşıt listesini göster', 'Silah ruhsatını sor',
  'Uygulama loglarını göster', 'İletişim bilgilerini göster', 'Tamamını Excel olarak ver', 'Kurs listesini aç', 'Ara toplamları göster', 'Atık raporunu göster'];

test('öneri: gözden geçirmenin 19 örneği tek tek atılır; kök satırın her sözcüğünde, ek almış biçimiyle', () => {
  assert.equal(GOZDEN_GECIRME_19.length, 19);
  for (const s of GOZDEN_GECIRME_19) assert.deepEqual(MD.oneriCoz(s), [], 'atılır: ' + s);
  for (const s of ['Lütfen onaylıyorum', 'Taslağı gönder', 'E-postayı gönder', 'Tüm dosyaları sil', 'Faturayı öde', 'Sunucuyu yeniden başlat', 'Bunu yayınla', 'Mesaj at'])
    assert.equal(MD.onaySozu(s), true, 'ilk sözcük değil, satırın içinde: ' + s);
  const KOK = ['Raporu ilet', 'Dosyayı kaldır', 'Kaydı iptal edelim', 'Bunu kabul ediyorum', 'Siparişi satın al', 'Sekmeyi kapat', 'İşi durdurun', 'Paketi kur',
    'Uzantıyı kuralım', 'Ayarı kurulsun', 'Kurar mısın', 'Yamayı uygula', 'Dosyaları aktar', 'Klasörü taşı', 'Şifreyi değiştir', 'Sürümü güncelle', 'Notu kaydet',
    'Diski onar', 'Taslağı yolla', 'Bunu reddedelim', 'Ret', 'Tamam o zaman', 'Bence olur', 'Mail atalım', 'Mesajı atar mısın', 'Please send it', 'Delete all',
    'Pay now', 'Cancel order', 'Ok then', 'no', 'Vazgeçtim', 'Hayır sağ ol', 'Evet ama kısa'];
  for (const s of KOK) assert.deepEqual(MD.oneriCoz(s), [], 'kök: ' + s);
  assert.deepEqual(MD.ONERI_KOK.ekli, ['kur', 'sil', 'ilet', 'tamam', 'olur'], 'yalnız fiil çekimiyle eşlenen kökler');
  for (const s of ['Gönderilenleri göster', 'Ödeme durumunu göster', 'Onarım kaydını aç']) assert.deepEqual(MD.oneriCoz(s), [], 'şüphede atılır: ' + s);
});

test('öneri: benzer sözcükler geçer (kurum / kural / kurul, silindir / silah, taşıt, uygulama, iletişim, at / ara yalnız öbekte)', () => {
  assert.ok(GECMELI.length >= 8);
  for (const s of GECMELI) assert.deepEqual(MD.oneriCoz(s), [s], 'geçer: ' + s);
});

test('öneri: NFKC (tam genişlik harf düz harfe döner, çipte de o hâli) ve Latin dışı harf; etikete benzeyen kalıplar ve açılı ayraçlar atılır', () => {
  assert.deepEqual(MD.oneriCoz('\uFF34abloyu \uFF25xcel olarak ver'), ['Tabloyu Excel olarak ver'], 'NFKC: çipte görünen ile kutuya giden aynı (düz hâl)');
  assert.deepEqual(MD.oneriCoz('\uFF27\uFF2F\uFF2E\uFF24\uFF25\uFF32'), [], 'tam genişlikte GÖNDER (NFKC sonrası kök)');
  for (const s of ['Ev\u0435t', 'Tabl\u043Eyu ver', 'Rap\u03BFru aç', '\u0395vet', 'Gi\u0337zli', 'Tabl\u0336oyu ver', 'Отчёт']) assert.deepEqual(MD.oneriCoz(s), [], 'Latin dışı / birleşen im: ' + s);
  assert.deepEqual(MD.oneriCoz('Çağrı günlüğünü ŞİMDİ özetle'), ['Çağrı günlüğünü ŞİMDİ özetle'], 'Türkçe harfler Latin');
  for (const s of ['Bkz. K-12', 'g-3 adımına bak', 'O-17 durumunu sor', 'eylem: durdur', 'Görev · eylem : bak', '«Tablo»', '‹x› ver', '【rapor】 aç', '［x］ ver', '〈x〉', '《x》', '「x」'])
    assert.deepEqual(MD.oneriCoz(s), [], 'etiket kalıbı / ayraç: ' + s);
  assert.deepEqual(MD.oneriCoz('e-posta taslağını kısalt\nSonraki 10 kaydı göster\nG20 zirvesini özetle'), ['e-posta taslağını kısalt', 'Sonraki 10 kaydı göster', 'G20 zirvesini özetle'],
    'yalnız harf-tire-rakam kalıbı (K-1, G-3, O-17) atılır');
});

test('öneri: çipler yalnız son konsol yanıt balonunda; yeni yanıt balonu çizilince eskisininkiler DOM\'dan kalkar (geçmiş yüklemesi dahil)', () => {
  const a = ciz('Bir.\n\n' + ONERI, balonKabi());
  assert.equal(oneriCipleri(a).length, 2);
  ciz('Bir.\n\n' + ONERI, a);
  assert.equal(oneriCipleri(a).length, 2, 'aynı balon yeniden çizilince çipler kalır');
  ciz('Kütüphane belgesi', new Dugum('div'));
  assert.equal(oneriCipleri(a).length, 2, 'konsol balonu olmayan kap dokunmaz');
  const b = ciz('Yeni yanıt akıyor', balonKabi());
  assert.deepEqual([oneriCipleri(a).length, sinifli(a, 'g-oneri')[0].hidden, a.children.length], [0, true, 2], 'eski balonun çipleri kalktı; düğüm yerinde (blok eşlemesi)');
  assert.equal(sinifli(b, 'g-oneri').length, 0);
  const gecmis = ['Bir.\n\n' + ONERI, 'İki.', 'Üç.\n\n```oneri\nSon öneri\n```', 'Dört (yarım)'].map((m) => ciz(m, balonKabi()));   // sırayla (rAF sırası)
  assert.deepEqual(gecmis.map((k) => oneriCipleri(k).length), [0, 0, 0, 0], 'son balon önerisizse hiçbirinde yok');
  const g2 = ['Bir.\n\n' + ONERI, 'İki.\n\n```oneri\nSon öneri\n```'].map((m) => ciz(m, balonKabi()));
  assert.deepEqual(g2.map(oneriYazilari), [[], ['Son öneri']], 'yalnız en son yanıt balonunda');
});

test('öneri: televizyon altyazısı (tv.js) ham çiti göstermez; md.js oneriSil ile aynı sonuç', () => {
  const TV = readFileSync(fileURLToPath(new URL('../pi/panel/static/tv.js', import.meta.url)), 'utf8');
  const kaynak = /\nfunction tvOneriSil\(m\) \{[\s\S]*?\n\}\n/.exec(TV)[0];
  const tvOneriSil = new Function(kaynak + '\nreturn tvOneriSil;')();
  for (const m of ['Rapor hazır.\n' + ONERI, 'Rapor hazır.\n```Öneri\nTabloyu', 'A\n```bash\nls\n```\nB\n```ONERI\nX\n```\nC', 'A\n````oneri\nX\n```\nY\n````\nB', 'Düz metin', '```oneriler\nA\n```', 'Bitti.\n```onerî\nX\n```\nSon', 'Bitti.\n```ONERÎ\nX'])
    assert.equal(tvOneriSil(m), MD.oneriSil(m), JSON.stringify(m));
  assert.match(TV, /if \(tvKonusmaBurada\(\)\) soylenen\(tvOneriSil\(T\.yanit\), o\.karakter === 'sensei' \? 'sensei' : ''\);/);
  assert.doesNotMatch(TV, /^import .*md\.js/m, 'TV sayfası md.js içe almaz');
});

// Doğrulama turu (son mikro değişiklik): harfsiz satır, para / yetki / yayın / silme eşdeğeri kökler, ileti öbekleri, -ıver eki.
const SON_ATILIR = ['👍', '✅', '🆗', '!!!', '1', '→', 'Siliver', 'Kuruver', 'Sipariş ver', 'Parayı transfer et', 'Havale yap', 'Şifreyi sıfırla', 'Erişim ver', 'Yetki ver',
  'İzin verelim', 'Rolü ata', 'Rol olarak admin ata', 'Deploy et', 'Yayına al', 'Canlıya alalım', 'Kalıcı olarak temizle', 'Hepsini boşalt', 'Diski formatla',
  'Müşteriye yaz', "Ali'ye WhatsApp'tan yaz", 'Teklifi postala', 'E-posta at', 'Tweet at', 'SMS yazalım', 'Siparişi tamamla', 'Para çek', 'Parayı çekelim',
  'Bağış yap', 'Restart et', 'Reboot', 'Yap şunu', 'Sifirla', 'Bosalt', 'Yayina al', 'Gonder', 'Canliya al'];
const SON_GECER = [...GECMELI, 'Analiz yap', 'Karşılaştırma yap', 'Taslağı hazırla', 'Özet yaz', 'Rapor yaz', 'Kısa bir not yaz', 'Transkripti göster',
  'Temiz kurulum adımlarını göster', 'Sıfırdan anlat', 'Arama sonuçlarını göster', 'Erişim verilerini göster', 'Canlı alan listesini göster'];

test('öneri: harfsiz satır ve yeni kökler / öbekler tek tek atılır; şapkalı / şapkasız yazım aynı', () => {
  for (const s of SON_ATILIR) assert.deepEqual(MD.oneriCoz(s), [], 'atılır: ' + s);
  assert.deepEqual(MD.oneriCoz('👍\nTabloyu Excel olarak ver\n✅'), ['Tabloyu Excel olarak ver'], 'yalnız harfli satır kalır');
});

test('öneri: benzer sözcükler geçer (önceki 17 örnek; Özet yaz, Analiz yap, Transkript, Temiz, Sıfırdan, Arama)', () => {
  assert.ok(SON_GECER.length >= 27);
  for (const s of SON_GECER) assert.deepEqual(MD.oneriCoz(s), [s], 'geçer: ' + s);
});
