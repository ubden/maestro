// dur_sayfa.test.mjs — konsolda "Durdur" ve sıradaki sözü iptal (2026-12-14): konsol.js'in "DUR-SAF" bölümü (durKur) sahte DOM
// nesneleriyle ayrı bir kapsamda çalıştırılır; sayfadaki bağlantılar (düğme, olaylar, Escape, CSS) metinle denetlenir.
//   düğme yalnız görünür tur sürerken (iç tur, boşta, bağlantı yokken gizli); tıklama {t:'dur'} yollar ve tur bitene dek kilitlenir
//   ("Durduruluyor…"); panel "bos" derse çözülür. Çarpı {t:'sira_iptal', cid} yollar. Escape: boş kutu + sıradaki söz → en son söz
//   iptal ve metin kutuya; dolu kutu → dokunmaz; ek menüsü açık → yalnız menü; Escape çalışan turu DURDURMAZ. innerHTML yok.
// Çalıştırma: node --test sunucu/posta/dur_sayfa.test.mjs
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const KONSOL = readFileSync(new URL('../pi/panel/static/konsol.js', import.meta.url), 'utf8');
const HTML = readFileSync(new URL('../pi/panel/static/index.html', import.meta.url), 'utf8');

function bolum(bas, son) {
  const i = KONSOL.indexOf(bas), j = KONSOL.indexOf(son);
  assert.ok(i > 0 && j > i, `konsol.js'te ${bas} / ${son} işaretleri bulunamadı`);
  return KONSOL.slice(KONSOL.indexOf('\n', i) + 1, j);
}
const SAF = bolum('// DUR-SAF-BAS', '// DUR-SAF-SON');
const { durKur } = new Function(`"use strict";\n${SAF}\nreturn { durKur };`)();

class El {                                          // yeterli sahte öğe: sınıf, öznitelik, çocuk, tıklama
  constructor(etiket) { this.etiket = etiket; this.hidden = false; this.disabled = false; this.title = ''; this.textContent = ''; this.className = '';
    this.oz = {}; this.cocuk = []; this.ust = null; this.dinle = {}; this.sinif = new Set(); }
  setAttribute(k, v) { this.oz[k] = String(v); }
  getAttribute(k) { return k in this.oz ? this.oz[k] : null; }
  get classList() {
    const s = this.sinif;
    return { add: (...c) => c.forEach((x) => s.add(x)), remove: (...c) => c.forEach((x) => s.delete(x)), contains: (c) => s.has(c),
      toggle: (c, v) => { if (v === undefined ? !s.has(c) : v) s.add(c); else s.delete(c); } };
  }
  append(...l) { for (const x of l) { x.ust = this; this.cocuk.push(x); } }
  remove() { if (this.ust) { this.ust.cocuk = this.ust.cocuk.filter((x) => x !== this); this.ust = null; } }
  addEventListener(t, fn) { (this.dinle[t] = this.dinle[t] || []).push(fn); }
  tikla() { for (const fn of this.dinle.click || []) fn({}); }
}

function kur(bagli = true) {
  const giden = [], geri = [], isaret = [], dugme = new El('button');
  const D = durKur({ dugme, el: (a) => new El(a), yolla: (o) => { if (!bagli) return false; giden.push(o); return true; },
    geriAl: (cid) => geri.push(cid), isaretle: (cid) => isaret.push(cid) });
  return { D, dugme, giden, geri, isaret };
}
const ESC = { key: 'Escape', isComposing: false };
const BOS = { kutu: '', menuAcik: false, pencereAcik: false };

test('saf bölüm sayfa durumuna dokunmaz ve innerHTML kullanmaz', () => {
  assert.doesNotMatch(SAF, /\b(document|window|ws|SES|MASA_D|ARAYA|fetch|calan|mesgul|BEKLEYEN)\b/);
  assert.doesNotMatch(SAF, /innerHTML|outerHTML|insertAdjacentHTML/);
});

test('düğme yalnız görünür tur sürerken görünür (boşta, iç turda, bağlantı yokken gizli)', () => {
  const { D, dugme } = kur();
  assert.equal(dugme.hidden, true, 'açılışta gizli');
  D.durum(true, true, null);
  assert.equal(dugme.hidden, false, 'görünür tur');
  assert.equal(dugme.getAttribute('aria-label'), 'Durdur');
  D.durum(true, false, null);
  assert.equal(dugme.hidden, true, 'boşta');
  D.durum(true, true, 'beceri');
  assert.equal(dugme.hidden, true, 'iç tur (beceri / rutin)');
  D.durum(false, true, null);
  assert.equal(dugme.hidden, true, 'bağlantı yok');
});

test('tıklama {t:"dur"} yollar, tur bitene dek kilitlenir; ikinci tık gitmez; "bos" ya da bitti çözer', () => {
  const { D, dugme, giden } = kur();
  D.durum(true, true, null);
  assert.equal(D.tikla(), true);
  assert.deepEqual(giden, [{ t: 'dur' }]);
  assert.equal(dugme.disabled, true);
  assert.equal(dugme.getAttribute('aria-label'), 'Durduruluyor…');
  assert.equal(dugme.sinif.has('durduruluyor'), true);
  assert.equal(D.tikla(), false, 'yeniden tıklanamaz');
  D.yanit({ t: 'dur', durum: 'durduruluyor' });
  D.durum(true, true, null);                        // arayuz yeniden çizse de kilit sürer
  assert.equal(dugme.disabled, true);
  assert.equal(giden.length, 1);
  D.bitti(); D.durum(true, false, null);
  assert.equal(dugme.disabled, false);
  assert.equal(dugme.hidden, true);
  assert.equal(dugme.getAttribute('aria-label'), 'Durdur');
  D.durum(true, true, null); D.tikla(); D.yanit({ t: 'dur', durum: 'bos' });   // hızlı yol / tur yok: panel etkisiz dedi
  assert.equal(dugme.disabled, false, '"bos" kilidi çözer');
  const k = kur(false); k.D.durum(true, true, null);
  assert.equal(k.D.tikla(), false, 'bağlantı yoksa kilitlenmez');
  assert.equal(k.dugme.disabled, false);
  const g = kur(); g.D.durum(true, false, null);
  assert.equal(g.D.tikla(), false, 'gizliyken gönderilmez');
  assert.deepEqual(g.giden, []);
});

test('çarpı: sıradaki sözün balonunda; tıklama {t:"sira_iptal", cid} yollar; iptalde balon işaretlenir, geçte çarpı kalkar', () => {
  const { D, giden, isaret, geri } = kur();
  const b1 = new El('div'), b2 = new El('div');
  assert.equal(D.sirada('aaaa0001', b1), true);
  assert.equal(D.sirada('aaaa0001', b1), false, 'bir kez');
  assert.equal(D.sirada('aaaa0009', undefined), false, 'balon yoksa (başka sekme) çarpı yok');
  D.sirada('aaaa0002', b2);
  const c = b1.cocuk.find((x) => x.className === 'siraIptal');
  assert.ok(c, 'çarpı balonda');
  assert.equal(c.getAttribute('aria-label'), 'Sıradaki sözü iptal et');
  assert.equal(c.type, 'button');
  assert.equal(b1.sinif.has('sirada'), true);
  c.tikla(); c.tikla();
  assert.deepEqual(giden, [{ t: 'sira_iptal', cid: 'aaaa0001' }], 'iki tıklama tek ileti');
  D.iptalOlay({ t: 'sira_iptal', cid: 'aaaa0001', durum: 'iptal' });
  assert.deepEqual(isaret, ['aaaa0001'], 'balon "iptal edildi" (metin görünür kalır)');
  assert.deepEqual(geri, []);
  assert.equal(b1.cocuk.length, 0, 'çarpı kalktı');
  assert.equal(b1.sinif.has('sirada'), false);
  D.iptalOlay({ t: 'sira_iptal', cid: 'aaaa0002', durum: 'gec' });   // söz başlamış: yankısı balonu tamamlar
  assert.equal(b2.cocuk.length, 0);
  assert.deepEqual([isaret.length, geri.length], [1, 0]);
  D.sirada('aaaa0003', b2); D.birak('aaaa0003');     // panelin yankısı geldi (yerelTamam)
  assert.equal(b2.cocuk.length, 0);
  assert.equal(D.sayi(), 0);
});

test('Escape: boş kutu + sıradaki söz → en SON söz iptal edilir ve metni kutuya döner', () => {
  const { D, giden, geri, isaret } = kur();
  D.durum(true, true, null);                        // tur sürüyor: Escape yine de durdurmaz
  D.sirada('aaaa0001', new El('div'));
  D.sirada('aaaa0002', new El('div'));
  assert.equal(D.tus(ESC, BOS), 'iptal');
  assert.deepEqual(giden, [{ t: 'sira_iptal', cid: 'aaaa0002' }], 'en son sıraya giren');
  assert.equal(D.tus(ESC, BOS), 'iptal', 'ikinci Escape bir öncekine geçer');
  assert.deepEqual(giden.at(-1), { t: 'sira_iptal', cid: 'aaaa0001' });
  D.iptalOlay({ cid: 'aaaa0002', durum: 'iptal' });
  assert.deepEqual(geri, ['aaaa0002'], 'Escape ile iptal edilenin metni kutuya döner');
  assert.deepEqual(isaret, []);
  D.iptalOlay({ cid: 'aaaa0001', durum: 'gec' });   // çoktan başlamıştı: metin dönmez
  assert.deepEqual(geri, ['aaaa0002']);
  assert.equal(D.tus(ESC, BOS), false, 'sırada söz kalmadı');
  assert.ok(giden.every((o) => o.t !== 'dur'), 'Escape çalışan turu durdurmaz');
});

test('Escape: dolu kutu, açık pencere, yazım (IME) ve başka tuş hiçbir şeyi silmez; ek menüsü açıksa yalnız menü', () => {
  const { D, giden } = kur();
  D.durum(true, true, null);
  D.sirada('aaaa0001', new El('div'));
  assert.equal(D.tus(ESC, { ...BOS, kutu: 'yarım yazı' }), false);
  assert.equal(D.tus(ESC, { ...BOS, kutu: ' ' }), false, 'boşluk da doludur (metin kaybolmasın)');
  assert.equal(D.tus(ESC, { ...BOS, pencereAcik: true }), false);
  assert.equal(D.tus({ key: 'Escape', isComposing: true }, BOS), false);
  assert.equal(D.tus({ key: 'Enter' }, BOS), false);
  assert.equal(D.tus(ESC, { ...BOS, menuAcik: true }), 'menu');
  assert.deepEqual(giden, [], 'hiçbir ileti gitmedi');
  const k = kur(); k.D.durum(true, true, null);
  assert.equal(k.D.tus(ESC, BOS), false, 'sırada söz yokken Escape etkisiz (tur sürse de)');
  assert.deepEqual(k.giden, []);
});

// Escape'i başkası kullanırken (pencere, posta önizlemesi, çekmece, modal) sıraya dokunulmaz (gözden geçirme şart 2, 2026-12-14).
const ACIK = bolum('// ACIK-PENCERE-BAS', '// ACIK-PENCERE-SON');
const { acikPencere } = new Function(`"use strict";\nconst document = undefined, window = undefined;\n${ACIK}\nreturn { acikPencere };`)();
function ortam({ dialog = false, pencere = 0, posta = 0, cekmece = false, bozuk = false } = {}) {
  const belge = { querySelector: (s) => (s === 'dialog[open]' && dialog ? {} : null) };
  const pen = { maestroPencere: { liste: () => { if (bozuk) throw new Error('x'); return Array(pencere).fill({}); } },
    maestroPosta: { liste: () => Array(posta).fill({}) }, maestroDuzen: { durum: () => ({ cekmece }) } };
  return [belge, pen];
}
test('açık pencere denetimi: modal, gösterim penceresi, posta önizlemesi, telefon çekmecesi; okunamazsa açık sayılır', () => {
  assert.equal(acikPencere(...ortam()), false, 'hiçbiri açık değil');
  assert.equal(acikPencere(...ortam({ dialog: true })), true, 'ayarlar / onaylar / Kütüphane (<dialog open>)');
  assert.equal(acikPencere(...ortam({ pencere: 1 })), true, 'gösterim penceresi (pencere.js Escape ile kapatır)');
  assert.equal(acikPencere(...ortam({ posta: 1 })), true, 'posta önizlemesi');
  assert.equal(acikPencere(...ortam({ cekmece: true })), true, 'telefonda sistem çekmecesi (duzen.js Escape ile kapatır)');
  assert.equal(acikPencere(...ortam({ bozuk: true })), true, 'emin değilsek sıraya dokunulmaz');
  assert.equal(acikPencere({ querySelector: () => null }, {}), false, 'modüller yüklenmemişse yalnız modal bakılır');
  const { D, giden } = kur();
  D.sirada('aaaa0001', new El('div'));
  assert.equal(D.tus(ESC, { kutu: '', menuAcik: false, pencereAcik: acikPencere(...ortam({ pencere: 1 })) }), false);
  assert.deepEqual(giden, [], 'pencere açıkken tek Escape yalnız pencereyi kapatır, sıradaki söz kalır');
});

test('sayfa bağlantıları: düğme, olaylar, Escape, CSS (metinle)', () => {
  const form = HTML.slice(HTML.indexOf('<form class="giris" id="giris"'), HTML.indexOf('</form>', HTML.indexOf('<form class="giris" id="giris"')));
  assert.match(form, /<button type="button" class="ikon dur" id="dur" aria-label="Durdur"[^>]*\bhidden>/, 'Durdur düğmesi giriş çubuğunda, gizli başlar');
  assert.ok(form.indexOf('id="dur"') < form.indexOf('id="mik"') && form.includes('id="gonder"'), 'gönder yerinde kalır');
  assert.match(HTML, /\.giris \.dur\[hidden\]\{display:none\}/, '.ikon display:grid gizlemeyi ezmez');
  assert.match(KONSOL, /DUR\.durum\(acik && !MASA, mesgul, turIc\);/, 'görünürlük: bağlantı + meşgul + iç tur değil; masa penceresinde yok');
  assert.match(KONSOL, /case 'bitti':[\s\S]{0,900}DUR\.bitti\(\); arayuz\(\);/, 'tur bitince kilit çözülür');
  assert.match(KONSOL, /case 'dur': DUR\.yanit\(o\);/);
  assert.match(KONSOL, /case 'sirada': DUR\.sirada\(o\.cid, \(BEKLEYEN\.get\(o\.cid\) \|\| \{\}\)\.balon\);/);
  assert.match(KONSOL, /case 'sira_iptal': DUR\.iptalOlay\(o\);/);
  assert.match(KONSOL, /\$\('dur'\)\.addEventListener\('click', \(\) => \{ if \(DUR\.tikla\(\)\) \{ sesiKes\(\);/, 'tık: kendi sesi hemen durur');
  assert.match(KONSOL, /const r = DUR\.tus\(e, \{ kutu: yazi\.value, menuAcik: !ekMenu\.hidden, pencereAcik: acikPencere\(\) \}\);\n\s*if \(r === 'menu'\) \{ e\.preventDefault\(\); ekMenuAc\(false, true\); \}/);
  assert.match(KONSOL, /case 'sifirlandi':[^\n]*DUR\.bitti\(\)/, 'sıfırlanınca kilit çözülür');
  assert.match(KONSOL, /case 'hata':[^\n]*if \(!gecmis\) \{ cekirdekOlay\('hata', \{ metin: o\.metin \}\); DUR\.bitti\(\); \}/, 'hata yolunda (bitti gelmeyebilir) kilit çözülür');
  const tus = SAF.slice(SAF.indexOf('tus(e, k)'), SAF.indexOf('sayi()'));
  assert.doesNotMatch(tus, /'dur'/, 'Escape yolunda {t:"dur"} yok');
  const iptal = KONSOL.slice(KONSOL.indexOf('function yerelIptal('), KONSOL.indexOf('// DUR-SAF-BAS'));
  assert.match(iptal, /e\.textContent = 'iptal edildi'/);
  assert.doesNotMatch(iptal, /innerHTML/);
});
