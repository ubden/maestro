// md_kod.test.mjs — sohbetteki kod bloğu (2026-12-14, etkileşimli sohbet 1B): md.js kodDugum.
//   dil        okunur ad ve highlight.js dili (ps1 → powershell …), cmd / bat yalnız etiket, bilinmeyen dil vurgulanmaz, derlemede olan diller
//   vurgu      sahte vurgulayıcıyla (vurgulayiciAyarla) ve gerçek kitaplıkla (Kütüphane'nin yerel highlight.js'i, kt/gor-metin.js `vurgula`);
//              yalnız kapanmış, etiketli, sınır altı ve görünür blok; masada hiç; sınıf adları yalnız hljs-…; reddedilirse düz metin; bellek
//   görünüm    katlama 24 / 25 satır, Kaydır, Kopyala (ham metnin tamamı), pre klavyeyle odaklanır
//   kaynak     innerHTML / insertAdjacentHTML / outerHTML yok; durağan import yok, tek import() (kt/gor-metin.js)
// Çalıştırma: node --test sunucu/posta/md_kod.test.mjs
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

// ---------------------------------------------------------------------------------------------------- sahte DOM (md_gosterim.test.mjs kalıbı)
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
  replaceChild(yeni, eski) { const i = this.childNodes.indexOf(eski); assert.ok(i >= 0, 'replaceChild: eski düğüm çocuk değil'); if (yeni.parentNode) yeni.remove(); eski.parentNode = null; yeni.parentNode = this; this.childNodes[i] = yeni; }
  setAttribute(a, v) { this._oz[a] = String(v); } getAttribute(a) { return this._oz[a] ?? null; } removeAttribute(a) { delete this._oz[a]; }
  addEventListener(t, f) { (this._olay[t] ||= []).push(f); }
  tikla() { for (const f of this._olay.click || []) f({}); }
  querySelectorAll(s) { const l = []; const gez = (d) => { for (const c of d.children) { if (s === '*' || c.tagName === s) l.push(c); gez(c); } }; gez(this); return l; }
}
globalThis.document = { createElement: (ad) => new Dugum(ad), createElementNS: (_, ad) => new Dugum(ad), createTextNode: (m) => new Dugum('#text', m),
  head: new Dugum('head'), body: new Dugum('body'), addEventListener() {}, removeEventListener() {} };

const MD = await import('../pi/panel/static/md.js');
const { mdCiz, mdBloklar, SINIR } = MD;
const hepsi = (kok) => [kok, ...kok.querySelectorAll('*')];
const sinifli = (kok, s) => hepsi(kok).filter((d) => d.className.split(' ').includes(s));
const etiketli = (kok, ad) => hepsi(kok).filter((d) => d.tagName === ad);
const bekle = (ms = 0) => new Promise((r) => setTimeout(r, ms));
async function kosul(f, ms = 4000) { const son = Date.now() + ms; while (Date.now() < son) { if (f()) return true; await bekle(5); } return f(); }
const ciz = (metin) => { const kap = new Dugum('div'); mdCiz(kap, metin); return kap; };
const kod = (kap) => sinifli(kap, 'g-kod')[0];
const kodIci = (kap) => etiketli(kod(kap), 'code')[0];
const yorumsuz = (s) => s.replace(/\/\*[\s\S]*?\*\//g, '').replace(/(^|[^:'"`\\])\/\/[^\n]*/g, '$1');

let cagrilar = [];
function sahte(cevap) { cagrilar = []; MD.vurgulayiciAyarla(async (metin, dil) => { cagrilar.push({ metin, dil }); return cevap(metin, dil); }); }
const satirSahte = (metin) => metin.split('\n').map((s) => (s ? [{ m: s.slice(0, 1), s: 'hljs-keyword' }, ...(s.length > 1 ? [{ m: s.slice(1), s: '' }] : [])] : []));
const n = (k, on = 'satır ') => Array.from({ length: k }, (_, i) => on + (i + 1)).join('\n');

// ---------------------------------------------------------------------------------------------------- dil
test('dil: okunur ad ve highlight.js dili; cmd / bat yalnız etiket; bilinmeyen dil vurgulanmaz', () => {
  for (const [e, ad, dil] of [['ps1', 'PowerShell', 'powershell'], ['pwsh', 'PowerShell', 'powershell'], ['PowerShell', 'PowerShell', 'powershell'], ['sh', 'Shell', 'bash'],
    ['zsh', 'Zsh', 'bash'], ['shell', 'Shell', 'bash'], ['console', 'Konsol', 'bash'], ['bash', 'Bash', 'bash'], ['py', 'Python', 'python'], ['python', 'Python', 'python'],
    ['js', 'JavaScript', 'javascript'], ['mjs', 'JavaScript', 'javascript'], ['ts', 'TypeScript', 'typescript'], ['yml', 'YAML', 'yaml'], ['html', 'HTML', 'xml'],
    ['svg', 'SVG', 'xml'], ['toml', 'TOML', 'ini'], ['json', 'JSON', 'json'], ['cmd', 'CMD', ''], ['bat', 'Batch', ''], ['brainfuck', 'brainfuck', ''], ['', 'kod', ''],
    ['constructor', 'constructor', ''], ['__proto__', '__proto__', '']]) assert.deepEqual(MD.dilCoz(e), { ad, dil }, e);
  assert.equal(MD.dilCoz('x'.repeat(40)).ad.length, 24, 'bilinmeyen uzun etiket kısaltılır');
});

test('dil: eşlenen her dil yerel derlemede var (highlight.min.js ya da ayrı modül)', async () => {
  const hljs = (await import('../pi/panel/static/kt/v/highlight-11.11.1/highlight.min.js')).default;
  const ETIKET = ['bash', 'sh', 'zsh', 'shell', 'console', 'powershell', 'ps1', 'pwsh', 'python', 'py', 'javascript', 'js', 'mjs', 'typescript', 'ts', 'yaml', 'yml', 'xml', 'html', 'svg',
    'ini', 'toml', 'json', 'css', 'scss', 'less', 'sql', 'diff', 'go', 'rust', 'java', 'kotlin', 'c', 'cpp', 'csharp', 'php', 'ruby', 'lua', 'perl', 'swift', 'r', 'markdown', 'md',
    'dockerfile', 'makefile', 'graphql'];
  for (const e of ETIKET) {
    const d = MD.dilCoz(e).dil;
    assert.ok(d, e + ' eşlenir');
    assert.ok(hljs.getLanguage(d) || ['powershell', 'dockerfile'].includes(d), e + ' → ' + d + ' derlemede yok');
  }
});

test('vurguDili: yalnız kapanmış, etiketli ve sınır altı blok (saf karar)', () => {
  const b = (o) => ({ t: 'kod', dil: 'py', v: 'print(1)', kapali: true, ...o });
  assert.equal(MD.vurguDili(b()), 'python');
  assert.equal(MD.vurguDili(b({ kapali: false })), '', 'akan blok');
  assert.equal(MD.vurguDili(b({ kapali: undefined })), 'python', 'kapali alanı olmayan (şema yedeği) kapanmış sayılır');
  for (const dil of ['', 'cmd', 'bat', 'bilinmeyen']) assert.equal(MD.vurguDili(b({ dil })), '', dil);
  assert.deepEqual([SINIR.kodVurguSatir, SINIR.kodVurguKarakter, SINIR.kodKatla, SINIR.vurguBellek], [400, 20000, 24, 50]);
  assert.equal(MD.vurguDili(b({ v: n(400) })), 'python'); assert.equal(MD.vurguDili(b({ v: n(401) })), '', '400 satır üstü');
  assert.equal(MD.vurguDili(b({ v: 'a'.repeat(20000) })), 'python'); assert.equal(MD.vurguDili(b({ v: 'a'.repeat(20001) })), '', '20 000 karakter üstü');
});

test('vurguSatirlari: metin birebir değilse null; sınıf adı yalnız hljs-…', () => {
  const v = 'a b\n\nc';
  assert.deepEqual(MD.vurguSatirlari([[{ m: 'a', s: 'hljs-keyword function_ <img> onclick=x hljs-title' }, { m: ' b' }], [], [{ m: 'c', s: 'kotu' }]], v),
    [[{ m: 'a', s: 'hljs-keyword hljs-title' }, { m: ' b', s: '' }], [], [{ m: 'c', s: '' }]]);
  for (const s of [null, 'html', [[{ m: 'a b' }], []], [[{ m: 'a b' }], [], [{ m: 'x' }]], [[{ m: 'a b\n' }], [{ m: 'c' }], []], [[{ m: 'a b' }], [], [{ s: 'hljs-x' }]], [[{ m: 'a b' }], 'x', [{ m: 'c' }]]])
    assert.equal(MD.vurguSatirlari(s, v), null, JSON.stringify(s));
});

// ---------------------------------------------------------------------------------------------------- vurgu (sahte vurgulayıcı)
test('vurgu: kapanmış ve etiketli blokta; çizim metin düğümü + span, sınıf adları yalnız hljs-…', async () => {
  sahte((m) => m.split('\n').map((s) => (s ? [{ m: s.slice(0, 3), s: 'hljs-title function_ <img> onclick=x hljs-string' }, { m: s.slice(3), s: 'kotu-sinif' }] : [])));
  const v = 'Get-Process | Sort CPU\n\n$x = "<script>1</script>"';
  const kap = ciz('```ps1\n' + v + '\n```');
  assert.equal(kod(kap).dataset.vurgu, undefined, 'vurgu tembel: aynı karede değil');
  assert.ok(await kosul(() => kod(kap).dataset.vurgu));
  assert.deepEqual(cagrilar, [{ metin: v, dil: 'powershell' }], 'ps1 → powershell');
  const c = kodIci(kap);
  assert.equal(c.textContent, v, 'metin birebir');
  assert.deepEqual(etiketli(c, 'span').map((s) => [s.className, s.textContent]), [['hljs-title hljs-string', 'Get'], ['hljs-title hljs-string', '$x ']]);
  assert.ok(c.childNodes.every((d) => d.tagName === '#text' || d.tagName === 'span'), 'yalnız metin düğümü ve span');
  for (const d of hepsi(kap)) { assert.ok(!['script', 'img', 'iframe'].includes(d.tagName)); for (const a of Object.keys(d._oz)) assert.ok(!/^on/i.test(a)); }
  assert.equal(kod(kap).dataset.vurgu, 'powershell');
});

test('vurgu reddedilirse ya da satır / metin uyuşmazsa blok düz metin kalır', async () => {
  const CEVAP = [async () => { throw new Error('ret'); }, () => null, () => 'html <b>x</b>', (m) => satirSahte(m).slice(1), (m) => satirSahte(m + 'x'),
    (m) => m.split('\n').map((s) => [{ m: s + '\n' }]), () => [[{ m: 1 }]]];
  for (const [i, cevap] of CEVAP.entries()) {
    sahte(cevap);
    const kap = ciz('```py\nprint(1)\nx = 2\n```'); await bekle(5);
    assert.equal(cagrilar.length, 1, 'çağrı ' + i);
    assert.deepEqual([etiketli(kodIci(kap), 'span').length, kodIci(kap).textContent, kod(kap).dataset.vurgu], [0, 'print(1)\nx = 2', undefined], 'cevap ' + i);
  }
  let say = 0; MD.vurgulayiciAyarla(() => { say++; throw new Error('eşzamanlı hata'); });
  const kap = ciz('```py\nprint(1)\n```'); await bekle(5);
  assert.equal(say, 1); assert.equal(kodIci(kap).textContent, 'print(1)'); assert.equal(etiketli(kodIci(kap), 'span').length, 0);
});

test('kapanmamış (akan) blok vurgulanmaz; akışta kapanınca bir kez vurgulanır ve düğüm yerinde kalır', async () => {
  sahte(satirSahte);
  const akan = ciz('```bash\nls -la\necho'); await bekle(5);
  assert.equal(cagrilar.length, 0, 'akan blok için kitaplık istenmez');
  assert.ok(kod(akan).classList.contains('akan')); assert.equal(sinifli(akan, 'g-kod-katla').length, 0);
  const METIN = 'Şunu çalıştır:\n\n```bash\nls -la\necho tamam\n```\n\nSonra bak.', kap = new Dugum('div');
  let kapanan = null;
  for (let i = 1; i <= METIN.length; i++) {
    const onek = METIN.slice(0, i); mdCiz(kap, onek); await bekle(0);
    const acik = (onek.match(/^```/gm) || []).length % 2 === 1, k = kod(kap);
    if (acik) { assert.ok(k.classList.contains('akan'), 'önek ' + i); assert.equal(cagrilar.length, 0, 'akarken vurgu yok (önek ' + i + ')'); }
    else if (k) { if (!kapanan) kapanan = k; assert.equal(k, kapanan, 'kapanan blok yeniden kurulmaz (önek ' + i + ')'); assert.ok(!k.classList.contains('akan')); }
  }
  assert.ok(await kosul(() => kod(kap).dataset.vurgu));
  await bekle(10);
  assert.deepEqual(cagrilar.map((c) => [c.metin, c.dil]), [['ls -la\necho tamam', 'bash']], 'tek çağrı');
  assert.equal(kodIci(kap).textContent, 'ls -la\necho tamam');
});

test('sınır üstü, etiketsiz, bilinmeyen ve cmd / bat blok vurgulanmaz; kitaplık ilk uygun bloğa kadar istenmez', async () => {
  sahte(satirSahte);
  ciz('Kod yok: yalnız metin, `satır içi kod`.\n\n| a | b |\n|---|---|\n| 1 | 2 |\n\n```kartlar\nA | 1\n```');
  for (const m of ['```\nls\n```', '```brainfuck\n+++\n```', '```cmd\ndir\n```', '```bat\necho x\n```', '```py\n' + n(401) + '\n```', '```py\n' + 'a'.repeat(20001) + '\n```']) ciz(m);
  await bekle(10);
  assert.equal(cagrilar.length, 0);
  assert.deepEqual(['```cmd\ndir\n```', '```bat\necho x\n```', '```\nls\n```'].map((m) => sinifli(ciz(m), 'g-kod-dil')[0].textContent), ['CMD', 'Batch', 'kod']);
  ciz('```py\n' + n(400) + '\n```'); ciz('```js\n' + 'a'.repeat(20000) + '\n```');
  assert.ok(await kosul(() => cagrilar.length === 2), 'sınırdaki iki blok vurgulanır');
});

test('görünene kadar beklenir: kitaplık ilk GÖRÜNEN uygun blokta istenir', async () => {
  sahte(satirSahte);
  const gozlem = [];
  globalThis.IntersectionObserver = class { constructor(f, o) { this.f = f; this.o = o; gozlem.push(this); } observe(d) { this.d = d; } disconnect() { this.kopuk = true; } };
  try {
    const kap = ciz('```py\nprint(1)\n```'); await bekle(10);
    assert.equal(cagrilar.length, 0, 'görünmeyen blok için istenmez');
    assert.equal(gozlem.length, 1); assert.equal(gozlem[0].d, kod(kap)); assert.equal(gozlem[0].o.rootMargin, '200px');
    gozlem[0].f([{ isIntersecting: false }]); await bekle(5); assert.equal(cagrilar.length, 0);
    gozlem[0].f([{ isIntersecting: true }]);
    assert.ok(await kosul(() => kod(kap).dataset.vurgu)); assert.equal(cagrilar.length, 1); assert.ok(gozlem[0].kopuk);
  } finally { delete globalThis.IntersectionObserver; }
});

test('masa penceresinde vurgu hiç denenmez (kitaplık istenmez); dil adı, Kaydır ve Kopyala yine var', async () => {
  sahte(satirSahte);
  document.documentElement = { dataset: { masa: '1' } };
  try {
    const kap = ciz('```py\nprint(1)\n```\n\n```ps1\n' + n(30) + '\n```'); await bekle(10);
    assert.equal(cagrilar.length, 0);
    assert.deepEqual(sinifli(kap, 'g-kod').map((k) => k.dataset.vurgu), [undefined, undefined]);
    assert.deepEqual(sinifli(kap, 'g-kod-dil').map((d) => d.textContent), ['Python', 'PowerShell']);
    assert.deepEqual([sinifli(kap, 'g-kopya').length, sinifli(kap, 'g-kod-sar').length, sinifli(kap, 'g-kod-katla').length], [2, 2, 1]);
  } finally { delete document.documentElement; }
  ciz('```py\nprint(1)\n```');
  assert.ok(await kosul(() => cagrilar.length === 1), 'masa dışında yine istenir');
});

// ---------------------------------------------------------------------------------------------------- görünüm
test('katlama: 24 satır açık, 25 satır katlı (aç / kapat); akan blok katlanmaz; vurgulu blokta da', async () => {
  sahte(() => null);
  const s24 = n(24), s25 = n(25);
  const a = ciz('```text\n' + s24 + '\n```');
  assert.equal(sinifli(a, 'g-kod-katla').length, 0); assert.equal(kodIci(a).textContent, s24); assert.ok(!kod(a).classList.contains('katli'));
  const b = ciz('```text\n' + s25 + '\n```'), t = sinifli(b, 'g-kod-katla')[0];
  assert.deepEqual([t.textContent, t.type, t.getAttribute('aria-expanded')], ['Tümünü göster (25 satır)', 'button', 'false']);
  assert.ok(kod(b).classList.contains('katli')); assert.equal(kodIci(b).textContent, n(24), 'ilk 24 satır');
  t.tikla();
  assert.deepEqual([kodIci(b).textContent, t.textContent, t.getAttribute('aria-expanded'), kod(b).classList.contains('katli')], [s25, 'Daralt', 'true', false]);
  t.tikla();
  assert.deepEqual([kodIci(b).textContent, t.textContent, kod(b).classList.contains('katli')], [n(24), 'Tümünü göster (25 satır)', true]);
  const c = ciz('```text\n' + s25);
  assert.equal(sinifli(c, 'g-kod-katla').length, 0); assert.equal(kodIci(c).textContent, s25); assert.ok(kod(c).classList.contains('akan'));
  sahte(satirSahte);
  const d = ciz('```py\n' + s25 + '\n```');
  assert.ok(await kosul(() => kod(d).dataset.vurgu));
  assert.equal(kodIci(d).textContent, n(24)); assert.equal(etiketli(kodIci(d), 'span').length, 24, 'katlıyken vurgulu ilk 24 satır');
  sinifli(d, 'g-kod-katla')[0].tikla();
  assert.equal(kodIci(d).textContent, s25); assert.equal(etiketli(kodIci(d), 'span').length, 25);
});

test('Kopyala her zaman ham metnin tamamını verir (katlı ve vurgulu blokta da)', async () => {
  sahte(satirSahte);
  const yazilan = [], eski = Object.getOwnPropertyDescriptor(globalThis, 'navigator');
  Object.defineProperty(globalThis, 'navigator', { value: { clipboard: { writeText: async (m) => { yazilan.push(m); } } }, configurable: true, writable: true });
  try {
    const v = Array.from({ length: 30 }, (_, i) => '  $x' + i + ' = "<b>' + i + '</b>"\t ').join('\n') + '\n';
    const kap = ciz('```ps1\n' + v + '\n```');
    assert.equal(mdBloklar('```ps1\n' + v + '\n```')[0].v, v);
    assert.ok(await kosul(() => kod(kap).dataset.vurgu)); assert.ok(kod(kap).classList.contains('katli'));
    const k = sinifli(kap, 'g-kopya')[0];
    assert.deepEqual([k.textContent, k.type], ['Kopyala', 'button']);
    k.tikla(); await bekle(5);
    assert.deepEqual(yazilan, [v], 'ham metin, kırpılmadan ve vurgusuz');
    assert.equal(k.textContent, 'Kopyalandı');
    const akan = ciz('```py\nprint(1)\nprint(2)'); sinifli(akan, 'g-kopya')[0].tikla(); await bekle(5);
    assert.equal(yazilan[1], 'print(1)\nprint(2)');
  } finally { if (eski) Object.defineProperty(globalThis, 'navigator', eski); else delete globalThis.navigator; }
});

test('Kaydır satır kaydırmayı açar / kapar; pre klavyeyle odaklanır; başlık şeridinde dil adı ve iki düğme', () => {
  const kap = ciz('```py\nx = 1\n```'), s = sinifli(kap, 'g-kod-sar')[0];
  assert.deepEqual([s.textContent, s.type, s.getAttribute('aria-pressed')], ['Kaydır', 'button', 'false']);
  s.tikla(); assert.ok(kod(kap).classList.contains('sar')); assert.equal(s.getAttribute('aria-pressed'), 'true');
  s.tikla(); assert.ok(!kod(kap).classList.contains('sar')); assert.equal(s.getAttribute('aria-pressed'), 'false');
  const pre = etiketli(kod(kap), 'pre')[0];
  assert.equal(pre.tabIndex, 0); assert.equal(pre.dataset.dil, 'py');
  assert.equal(sinifli(kap, 'g-kod-dil')[0].textContent, 'Python');
  assert.deepEqual(sinifli(kap, 'g-kod-dugme').map((d) => d.textContent), ['Kaydır', 'Kopyala']);
});

test('sonuç belleği: aynı blok yeniden çizilince yeniden vurgulanmaz; eşzamanlı istek tek; en çok 50 girdi', async () => {
  sahte(satirSahte);
  const a = ciz('```py\nprint(1)\n```'); assert.ok(await kosul(() => kod(a).dataset.vurgu));
  const b = ciz('```py\nprint(1)\n```');
  assert.equal(kod(b).dataset.vurgu, 'python', 'bellekten, aynı karede'); assert.equal(etiketli(kodIci(b), 'span').length, 1);
  assert.equal(cagrilar.length, 1);
  ciz('```js\nprint(1)\n```'); assert.ok(await kosul(() => cagrilar.length === 2), 'dil anahtarın parçası');
  ciz('```py\nyeni\n```'); ciz('```py\nyeni\n```'); await bekle(10);
  assert.equal(cagrilar.length, 3, 'aynı anda istenen iki blok için tek çağrı');
  sahte(satirSahte);
  for (let i = 0; i < 51; i++) ciz('```py\nx' + i + '\n```');
  assert.ok(await kosul(() => cagrilar.length === 51)); await bekle(10);
  ciz('```py\nx50\n```'); ciz('```py\nx1\n```'); await bekle(10);
  assert.equal(cagrilar.length, 51, 'son 50 girdi bellekte');
  ciz('```py\nx0\n```'); assert.ok(await kosul(() => cagrilar.length === 52)); assert.equal(cagrilar[51].metin, 'x0', 'en eski girdi düştü');
});

// ---------------------------------------------------------------------------------------------------- gerçek kitaplık
test('gerçek highlight.js (Kütüphane\'nin yerel kitaplığı, kt/gor-metin.js): metin birebir, sınıflar hljs-…, HTML üretilmez', async () => {
  MD.vurgulayiciAyarla(null);
  const kaynak = '```py\ndef f(x):\n    """<img src=x onerror=alert(1)>\n    çok satırlı"""\n    return "<script>" + str(x)  # </div>\n```';
  const v = mdBloklar(kaynak)[0].v, kap = ciz(kaynak);
  assert.ok(await kosul(() => kod(kap).dataset.vurgu, 15000), 'kitaplık yüklendi ve vurguladı');
  assert.equal(kod(kap).dataset.vurgu, 'python');
  const c = kodIci(kap);
  assert.equal(c.textContent, v, 'parçalar birleşince özgün metin');
  const siniflar = new Set(etiketli(c, 'span').flatMap((s) => s.className.split(' ')));
  assert.ok(siniflar.has('hljs-keyword') && siniflar.has('hljs-string') && siniflar.has('hljs-comment'), [...siniflar].join(','));
  for (const s of siniflar) assert.match(s, /^hljs-[A-Za-z0-9_-]+$/, 'sınıf adı yalnız hljs-…: ' + s);
  assert.deepEqual([...new Set(hepsi(c).map((d) => d.tagName))].sort(), ['code', 'span']);
  const ps = ciz('```ps1\nGet-ChildItem -Path C:\\ | Where-Object { $_.Length -gt 1KB }\n```');
  assert.ok(await kosul(() => kod(ps).dataset.vurgu, 15000), 'PowerShell ayrı modülden kaydedilir');
  assert.ok(etiketli(kodIci(ps), 'span').length > 0);
  assert.equal(kodIci(ps).textContent, 'Get-ChildItem -Path C:\\ | Where-Object { $_.Length -gt 1KB }');
});

// ---------------------------------------------------------------------------------------------------- kaynak
test('kaynak: innerHTML / insertAdjacentHTML / outerHTML yok; durağan import yok; tek import() kt/gor-metin.js; vurgula dışa açık', () => {
  const ham = readFileSync(new URL('../pi/panel/static/md.js', import.meta.url), 'utf8'), s = yorumsuz(ham);
  assert.doesNotMatch(s, /innerHTML|insertAdjacentHTML|outerHTML|document\.write|\beval\(/);
  assert.doesNotMatch(ham, /^\s*import\s/m, 'masa bağlantısı yalnız /md.js alabilir');
  assert.deepEqual(s.match(/\bimport\(/g), ['import('], 'tek dinamik içe aktarım');
  assert.match(s, /import\(new URL\('\.\/kt\/gor-metin\.js', import\.meta\.url\)\.href\)/);
  assert.match(s, /const masada = \(\) => \{ try \{ return document\.documentElement\.dataset\.masa === '1'; \}/);
  const g = readFileSync(new URL('../pi/panel/static/kt/gor-metin.js', import.meta.url), 'utf8');
  assert.match(g, /^export async function vurgula\(metin, dil\) \{/m);
  assert.doesNotMatch(g, /^import /m, 'gor-metin durağan içe almaz (kitaplık yalnız gerektiğinde)');
  const css = readFileSync(new URL('../pi/panel/static/gosterim.css', import.meta.url), 'utf8');
  for (const sn of ['hljs-comment', 'hljs-keyword', 'hljs-string', 'hljs-title', 'hljs-number']) assert.match(css, new RegExp('\\.md \\.g-kod \\.' + sn + '\\b'), sn + ' rengi');
  assert.match(css, /\.md \.g-kod\.akan pre\{max-height:60vh;overflow:auto/);
});
