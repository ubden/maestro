import test from 'node:test';
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { readFileSync } from 'node:fs';

const html = readFileSync(new URL('../pi/panel/static/index.html', import.meta.url), 'utf8');
// Standart HTML ayrıştırıcısı ile yalnız başlangıç etiketlerini ve gerçek ebeveynlerini al.
const nodes = JSON.parse(execFileSync('python3', ['-c', `
from html.parser import HTMLParser
import json, sys
class Tree(HTMLParser):
    stack = []
    nodes = []
    def handle_starttag(self, tag, attrs):
        node = dict(attrs, tag=tag, parent=self.stack[-1] if self.stack else None)
        self.nodes.append(node)
        if tag not in 'area base br col embed hr img input link meta param source track wbr'.split():
            self.stack.append(len(self.nodes)-1)
    def handle_endtag(self, tag):
        for i in reversed(range(len(self.stack))):
            if self.nodes[self.stack[i]]['tag'] == tag:
                del self.stack[i:]
                break
tree = Tree()
tree.feed(sys.stdin.read())
print(json.dumps(tree.nodes))
`], {input: html}));
const classes = n => (n.class || '').split(/\s+/);
const children = n => nodes.filter(child => child.parent === nodes.indexOf(n));
test('Kimlikler, başlık ve sahne', () => {
  for (const id of 'isik cpuC belC disC sicC altyapi uyeler surecS sahne'.split(' '))
    assert.equal(nodes.filter(n => n.id === id).length, 1, id);
  const header = children(nodes.find(n => n.tag === 'header'));
  assert.ok(header.some(n => n.href === '/terminal/'));
  assert.ok(header.some(n => classes(n).includes('otoAnahtar')));
  assert.ok(header.some(n => n.id === 'ayarAc'));
  assert.deepEqual(children(nodes.find(n => n.id === 'sahne')).map(n => n.id || n.class).sort(),
    ['canli', 'etiket', 'pencere']);
});
function hidesWithImportantDisplay(body) {
  const declarations = body.matchAll(/(?:^|;)\s*display\s*:\s*([^;!]+?)\s*!\s*important\s*(?=;|$)/gi);
  return [...declarations].at(-1)?.[1].toLowerCase() === 'none';
}
test('Aynı blokta son !important display bildirimi geçerlidir', () => {
  assert.equal(hidesWithImportantDisplay('display:none!important;display:block!important'), false);
  assert.equal(hidesWithImportantDisplay('display:block!important;display:none!important'), true);
  assert.equal(hidesWithImportantDisplay('display:none!important;display:block'), true);
  assert.equal(hidesWithImportantDisplay('display:none'), false);
});
test('Yeni kabuk çocukları masa kipinde gizlenir', () => {
  const style = html.match(/<style>([\s\S]*?)<\/style>/)[1].replace(/\/\*[\s\S]*?\*\//g, '');
  const hidden = [...style.matchAll(/([^{}]+)\{([^{}]+)\}/g)]
    .filter(([, , body]) => hidesWithImportantDisplay(body))
    .flatMap(([, group]) => group.split(',').map(s => s.trim().replace(/\s*>\s*/g, '>')));
  for (const [parent, baseline] of [['kabuk', ['header','#sol','#cekmeceOrt','.orta','#konsol','.alt']],
                                    ['orta', ['#sahne','#ajanlar']]]) {
    const old = new Set(baseline);
    const container = nodes.find(n => classes(n).includes(parent));
    assert.ok(container, parent);
    for (const n of children(container)) {
      const selectors = [n.tag, ...(n.id ? ['#' + n.id] : []), ...classes(n).filter(Boolean).map(c => '.' + c)];
      if (selectors.some(s => old.delete(s))) continue;
      const targets = new Set(selectors.flatMap(s => [
        'html[data-masa] ' + s,
        'html[data-masa] .' + parent + '>' + s,
        'html[data-masa] .' + parent + ' ' + s,
      ]));
      assert.ok(hidden.some(selector => targets.has(selector)), JSON.stringify(n));
    }
  }
});
// Kabuk yenilenirken satır satır korunan kurallar (geçmişteki bir git nesnesine bağlı değil).
test('Dondurulmuş CSS', () => {
  const lines = new Set(html.split('\n'));
  for (const line of [
    '.giris .dur[hidden]{display:none}',
    '.mikS[data-rozet=kart]{border-color:var(--vurgu);background:var(--vurgu-zayif)}   /* eylem kartı tıklamasının sözü (2026-12-14; panelin kullanici.kart alanı) */',
    '.mikS[data-rozet=masa],.mikS[data-rozet=slack],.mikS[data-rozet=beceri],.mikS[data-rozet=rutin]{border-color:var(--cizgi-2);color:var(--metin-2)}',
    '.n.iyi{background:var(--iyi)}',
    '.n.soluk{background:var(--metin-3)}',
    '.n.uyari{background:var(--uyari)}',
    '@media (max-width:1180px){',
    '@media (max-width:760px){',
  ]) assert.ok(lines.has(line), line);
});
