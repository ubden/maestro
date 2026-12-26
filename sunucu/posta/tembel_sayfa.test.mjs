// tembel_sayfa.test.mjs — ilk yükleme (2026-12-10 v5): Kütüphane, Terminal ve Sağlayıcılar modülleri sayfa açılırken İNDİRİLMEZ;
// ilk gerektiğinde (düğme, bağlantı, adres, Ayarlar) tembel.js yükler. app.js (çekirdek görseli + three.js) öbür modülleri bekletmez.
// Çalıştırma: node --test sunucu/posta/tembel_sayfa.test.mjs
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const KOK = new URL('../pi/panel/static/', import.meta.url);
const oku = (ad) => readFileSync(new URL(ad, KOK), 'utf8');
const HTML = oku('index.html'), TEMBEL = oku('tembel.js'), KT = oku('kutuphane.js'), APP = oku('app.js');
const T = await import('../pi/panel/static/tembel.js');                    // document yok: sayfa kurulmaz, yalnız saf bölüm
const TERM = await (async () => { globalThis.document = undefined; return import('../pi/panel/static/terminal.js'); })();

test('ilk yükleme: kutuphane.js, terminal.js, saglayici.js, kurulum.js betik olarak istenmez; yer tutucu tembel.js istenir', () => {
  const betikler = [...HTML.matchAll(/<script type="module"( async)? src="([a-z-]+\.js)"><\/script>/g)].map((m) => m[2]);
  for (const ad of ['kutuphane.js', 'terminal.js', 'saglayici.js', 'kurulum.js', 'ek-kutuphane.js', 'md.js']) assert.ok(!betikler.includes(ad), ad + ' ilk yüklemede betik değil');
  assert.ok(betikler.includes('tembel.js'));
  assert.ok(betikler.indexOf('tembel.js') > betikler.indexOf('ofis.js'), 'yer tutucu düğme Ofis düğmesinden sonra yerleşir (eski sıra)');
  assert.equal(betikler[betikler.length - 1], 'konsol.js', 'konsol.js sonda');
  assert.ok(oku('tembel.js').length < 9000, 'yer tutucu küçük kalır');
  for (const s of [oku('konsol.js'), oku('ofis.js'), oku('ag.js'), oku('ayarlar.js'), oku('duzen.js'), oku('onaylar.js'), oku('mcp.js'), oku('yedek.js'), oku('pencere.js'), oku('posta.js')])
    assert.ok(!/from '\.\/(kutuphane|terminal|saglayici|kurulum)\.js'/.test(s), 'açılışta yüklenen hiçbir modül bu dördünü durağan içe almaz');
  assert.ok(!/^import /m.test(TEMBEL), 'tembel.js hiçbir şeyi durağan içe almaz');
});

test('app.js (three.js) öbür modülleri bekletmez; geç gelirse son durum olayları uygulanır', () => {
  assert.match(HTML, /<script type="module" async src="app\.js"><\/script>/);
  assert.match(HTML, /maestroIlkOlay=\{\};\['maestro-orkestra','tema'\]\.forEach/, 'son orkestra / tema olayı tutulur');
  assert.ok(HTML.indexOf('maestroIlkOlay') < HTML.indexOf('src="app.js"'), 'tampon modüllerden önce kurulur');
  assert.match(APP, /const ilk = window\.maestroIlkOlay \|\| \{\};/, 'tv.html (tampon yok) bozulmaz');
  assert.match(APP, /if \(ilk\['maestro-orkestra'\]\) orkestraAl\(ilk\['maestro-orkestra'\]\);/);
  assert.match(APP, /^import \* as THREE from '\.\/three\.module\.min\.js\?v=\d+';/, 'app.js durağan içe aktarımı korur (televizyon tarayıcısında üst düzey await kullanılmaz)');
  assert.ok(!/^(const|let|var) [^\n]* = await import/m.test(APP), 'üst düzey await yok');
});

test('adres → modül', () => {
  for (const [h, m] of [['#kutuphane', 'kutuphane'], ['#kutuphane/', 'kutuphane'], ['#kutuphane/a_0123456789abcdef', 'kutuphane'], ['#terminal', 'terminal'], ['#ayarlar', 'saglayici'],
    ['#ayarlar/baglantilar', 'saglayici'], ['#ayarlar/kurulum', 'kurulum'], ['#ayarlar/kurulumX', ''], ['#mcp', 'saglayici'], ['', ''], ['#ofis', ''], ['#onaylar', ''], ['#kutuphaneX', ''], ['#kutuphane/../x', ''], ['#terminal/x', ''], [null, '']])
    assert.equal(T.rotaModulu(h), m, String(h));
  assert.deepEqual(Object.keys(T.MODUL).sort(), ['kurulum', 'kutuphane', 'saglayici', 'terminal']);
  for (const yol of Object.values(T.MODUL)) assert.match(yol, /^\.\/[a-z]+\.js$/, 'yalnız aynı klasörden, sabit adlı modül');
});

test('terminal bağlantısı kuralı terminal.js ile aynı', () => {
  assert.equal(T.TERMINAL_YOLU, TERM.TERMINAL_YOLU);
  for (const h of ['/terminal/', '/terminal', 'https://kotu.example/terminal/', '#terminal', '', null])
    for (const o of [{ button: 0 }, { button: 1 }, { ctrlKey: true, button: 0 }, { metaKey: true }, { shiftKey: true }, { altKey: true }, { button: 0, hedef: '_blank' }, undefined])
      assert.equal(T.terminalTiki(h, o), TERM.terminalBaglantisi(h, o), JSON.stringify([h, o]));
});

test('yükleyici: modül bir kez istenir, hata olursa yeniden denenebilir, bilinmeyen ad reddedilir', async () => {
  const cagri = []; let bozuk = true;
  const Y = T.yukleyici(async (yol) => { cagri.push(yol); if (bozuk) throw new Error('ağ'); return { ad: yol }; });
  assert.equal(Y.istendi('kutuphane'), false);
  await assert.rejects(Y.yukle('kutuphane'), /ağ/);
  assert.equal([Y.yuklu('kutuphane'), Y.istendi('kutuphane')].join(), 'false,false', 'hata: söz silinir');
  bozuk = false;
  const [a, b] = await Promise.all([Y.yukle('kutuphane'), Y.yukle('kutuphane')]);
  assert.equal(a, b); assert.deepEqual(cagri, ['./kutuphane.js', './kutuphane.js'], 'eş zamanlı iki istek tek içe aktarım');
  await Y.yukle('kutuphane');
  assert.equal(cagri.length, 2, 'yüklenmiş modül yeniden istenmez');
  assert.equal(Y.yuklu('kutuphane'), true);
  await assert.rejects(Y.yukle('../x'), /bilinmeyen/);
  await assert.rejects(Y.yukle('ofis'), /bilinmeyen/);
});

test('yer tutucu ↔ modül el değişimi: düğme devralınır, çift açılış olmaz, vekil arayüz gerçek arayüze bırakır', () => {
  assert.match(TEMBEL, /dugme\.id = 'kutuphaneAc'/); assert.match(TEMBEL, /dugme\.className = 'kisayol ag-dugme kt-dugme'/);
  assert.match(KT, /const dugme = document\.getElementById\('kutuphaneAc'\) \|\| h\('button'/, 'kutuphane.js var olan düğmeyi devralır');
  assert.match(KT, /if \(dugme\.isConnected\) \{ \/\* tembel\.js yerleştirdi \*\/ \}/, 'ikinci kez yerleştirmez');
  assert.match(TEMBEL, /if \(!Y\.yuklu\('kutuphane'\)\) kutuphane\(\(k\) => k\.ac\(''\)\)/, 'yüklendikten sonra tıklamayı yalnız modül karşılar (çift açılış yok)');
  assert.match(TEMBEL, /if \(Y\.yuklu\('terminal'\) \|\| e\.defaultPrevented\) return;/, 'terminal yüklendiyse bağlantıyı yalnız terminal.js karşılar');
  assert.match(TEMBEL, /k && k !== vekil/, 'vekil kendini çağırmaz (yükleme sonrası gerçek arayüz)');
  assert.match(KT, /window\.maestroKutuphane = \{ ac:/, 'modül vekilin üstüne yazar');
  assert.match(TEMBEL, /window\.open\(TERMINAL_YOLU, '_blank', 'noopener'\)/, 'modül yüklenemezse bağlantı yine çalışır (yeni sekme)');
  assert.match(TEMBEL, /dataset\.masa !== '1'\) kur\(\);/, 'masa kipinde kurulmaz');
  assert.match(KT, /getElementById\('ayMcp'\) && !window\.maestroTembel\) import\('\.\/saglayici\.js'\)/, 'sağlayıcıyı iki yerden yüklemez');
  assert.match(oku('saglayici.js'), /IntersectionObserver\(\(e\) => \{ if \(e\.some\(\(x\) => x\.isIntersecting\) && !S\.veri\) yukle\(\); \}\)/, 'sağlayıcı bölümü geç yüklenince de kendini doldurur');
  const yol = (s) => /M4 4v16M4 20h16M8 6v11M12 9v8M16 5l3\.5 11\.5/.test(s);
  assert.ok(yol(TEMBEL) && yol(KT), 'yer tutucunun simgesi modülünkiyle aynı');
});
