import assert from 'node:assert/strict';
import test from 'node:test';
import { readFileSync } from 'node:fs';
import { createHash } from 'node:crypto';
import { Color } from '../pi/panel/static/kt/v/three-0.187.0/build/three.core.min.js';

const read = name => readFileSync(new URL('../pi/panel/static/' + name, import.meta.url), 'utf8');
const mask = part => part.replace(/[^\n]/g, ' ');
function css(html) {
  const blocks = [...html.matchAll(/<style(?:\s[^>]*)?>([\s\S]*?)<\/style\s*>/gi)];
  assert.ok(blocks.length, 'Sayfada stil bloğu bulunmalı');
  return blocks.map(([, sheet]) => sheet.replace(/\/\*[\s\S]*?\*\//g, mask)).join('\n');
}
const style = css(read('index.html'));
const vars = text => new Map([...text.matchAll(/(--[\w-]+)\s*:\s*([^;}]+)/g)].map(m => [m[1], m[2].trim()]));
test('Kullanılan değişkenler tanımlı', () => {
  const defined = vars(style);
  // Yerleşim girdileri CSS dışında (duzen.js) ayarlanır ve varsayılan değer taşır.
  const layout = new Set(['--sol-gen', '--konsol-gen', '--gorunur-yuk', '--gorunur-ust']);   // telefonda görünür alan (duzen.js visualViewport)
  for (const [, name, fallback] of style.matchAll(/var\(\s*(--[\w-]+)\s*(,?)/g))
    assert.ok(defined.has(name) || (layout.has(name) && fallback === ','), name);
});
test('Gösterim sayfası aynı kök değerleri kullanır', () => {
  const root = text => vars(text.match(/:root\s*\{([^}]+)\}/)[1]);
  const source = root(style);
  for (const [name,value] of root(css(read('ornek-gosterim.html')))) assert.equal(value, source.get(name), name);
});
// Depodaki Three.js, CSS'in 148 renk adını içerir. color-mix() gibi
// bileşimlerde yalnız içindeki sabit renkleri denetle.
const namedColors = new Set(Object.keys(Color.NAMES));
const colorFunction = /^(?:rgba?|hsla?|hwb|lab|lch|oklab|oklch|color|device-cmyk)\($/i;

// Tek başına renk adı kabul eden özellikler: *-color, özel özellikler ve kısayollar.
const colorProperty = /^(?:--.+|color|.+-color|background|border(?:-(?:top|right|bottom|left|block|inline)(?:-start|-end)?)?|outline|(?:column|row)-rule|text-decoration|text-emphasis|(?:box|text)-shadow|fill|stroke|caret|(?:-webkit-)?text-stroke)$/i;
const colorContainer = /(?:[\w-]*gradient|drop-shadow|color-mix|light-dark|image)\(/i;

// Girdi css() ile stil bloğundan alınır ve yorumlardan arındırılır.
function fixedColorLines(text) {
  const outsideRoot = text.replace(/(?:^|(?<=[{}]))\s*:root(?:\[[^\]{}]+\]|[.#][\w-]+)*\s*\{[^{}]*\}/g, '');
  const lines = outsideRoot.split('\n');
  // Seçiciler, metinler ve URL'ler renk değeri değildir. Satırları koru ki
  // taban karşılaştırması aynı kuralın yeni bir kopyasını da yakalasın.
  const valueLines = outsideRoot
    .replace(/"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'/gs, mask)
    .replace(/\burl\((?:\\.|[^)\\])*\)/gis, mask)
    .replace(/[^{};]*\{/g, mask)
    .replace(/([\w-]+)\s*:[^{};]*/g, (declaration, property) => {
      const acceptsName = colorProperty.test(property) || colorContainer.test(declaration);
      const functions = [];
      return declaration.toLowerCase().replace(/#[\w-]+|[\w-]+\(?|[()]/g, token => {
        if (token.endsWith('(')) functions.push(token);
        if (token === ')') functions.pop();
        const named = namedColors.has(token) || (token === 'transparent' && !functions.includes('color-mix('));
        const fixed = /^#(?:[\da-f]{3,4}|[\da-f]{6}|[\da-f]{8})$/i.test(token)
          || colorFunction.test(token) || (acceptsName && named);
        return fixed ? '\0' : ' ';
      });
    })
    .split('\n');
  return lines.filter((_, i) => valueLines[i].includes('\0')).map(line => line.trim());
}

// Bugünkü sabit renkli satırların özeti (sha256, ilk 12 hane; geçmişteki bir git nesnesine bağlı değil). Aynı satırın yeni kopyası da
// yeni sayılır. Bir satır bilerek değiştiyse sınamanın yazdığı satırın özeti buraya konur.
const satirOzeti = line => createHash('sha256').update(line).digest('hex').slice(0, 12);
const bilinenler = [
  '3f5ec7d697ff e458d3c22e14 e437c946faf0 25077cb7f6bd 735e5cc7921b 447a116c4fbd dc752ae5ba86 4c19a91290e3 6bf72bfe4a0d',
  'b04f7f128ed0 8adb3d7ed3ae 57802ba9388d d5f800154ed7 bdc97fd14364 d965234ed602 4bfcec90098f eb9fea8200f8 696fa629d7d4',
  'cee928d59b1f 2407bbe4a28b 9d7873eff3be e9dbf68c85a4 60aed7120e64 51607e3b1446 a786c4d1fea4',
].join(' ').split(' ');

test('Yeni satırlarda kök dışında sabit renk kullanılmaz', () => {
  const old = [...bilinenler];
  for (const line of fixedColorLines(style)) {
    const index = old.indexOf(satirOzeti(line));
    assert.notEqual(index, -1, satirOzeti(line) + ' ' + line);
    old.splice(index, 1);
  }
  assert.deepEqual(old, [], 'silinen satırın özeti de listeden çıkar');
});

test('Adlandırılmış renk yeni bildirimde yakalanır', () => {
  const rule = '.qa-renk{color:red}';
  assert.deepEqual(fixedColorLines(rule), [rule]);
});

test('Modern renk işlevi yeni bildirimde yakalanır', () => {
  const rule = '.qa-renk{background:oklch(60% 0.2 25)}';
  assert.deepEqual(fixedColorLines(rule), [rule]);
});

test('Renk adları seçicide, değişken adında, metinde ve URL içinde kullanılabilir', () => {
  const rule = '.red{color:var(--red);background:url(/red.svg);content:"red"}';
  assert.deepEqual(fixedColorLines(rule), []);
});

test('Renk adı ızgara alanı, yazı tipi ve animasyon adı olarak kullanılabilir', () => {
  const rule = '.kart{grid-area:tan;font-family:coral;animation:1s silver}';
  assert.deepEqual(fixedColorLines(rule), []);
});

test('Kısayolda ve çok satırlı gradyanda adlandırılmış renk yakalanır', () => {
  const rule = '.kart{border-inline:1px solid Coral;mask-image:linear-gradient(\nTan,currentColor)}';
  assert.deepEqual(fixedColorLines(rule), rule.split('\n'));
});

test('Kök tema paletine izin verilir ve alt öğelerdeki renk denetlenir', () => {
  const child = ':root[data-tema=kirmizi] .kart{color:red}';
  const mix = '.kart{background:color-mix(in srgb,var(--zemin) 86%,transparent)}';
  const sheet = [':root{--zemin:black}', '/* Tema */ :root[data-tema=kirmizi]{--zemin:red}', mix, child];
  assert.deepEqual(fixedColorLines(css('<style>' + sheet.join('\n') + '</style>')), [child]);
});

test('Saydamlık yalnız renk karışımında serbesttir', () => {
  const mix = 'color-mix(in srgb,var(--zemin),transparent)';
  const mixedOnly = '.kart{background:' + mix + '}';
  const separate = '.kart{background-color:transparent}';
  const sameValue = '.kart{background:linear-gradient(' + mix + ',currentColor) transparent}';
  assert.deepEqual(fixedColorLines([mixedOnly, separate, sameValue].join('\n')), [separate, sameValue]);
});

test('İkinci stil bloğundaki sabit renk de denetlenir', () => {
  const child = ':root[data-tema=kirmizi] .kart{color:red}';
  const html = '<style>:root{--zemin:black}</style><style media="screen">'
    + '/* Tema\n   paleti */ :root[data-tema=kirmizi]{--zemin:red}\n' + child + '</style>';
  assert.deepEqual(fixedColorLines(css(html)), [child]);
});
