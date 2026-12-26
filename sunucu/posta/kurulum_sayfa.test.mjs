// kurulum_sayfa.test.mjs — Ayarlar → Kurulum (static/kurulum.js): saf işlevler ve sahte DOM üzerinde ekran.
// Kilitlenenler: gizli değer istekten ÖNCE alandan silinir ve depoya, adrese, konsol günlüğüne, öğe özniteliğine, metne yazılmaz; `cihaz`
// ayarı salt okunur; `korumali` kayıtta ikinci onay; 409'da girilen metin durur; Ortak kapalı / kurulu değil / boş / yükleniyor / hata
// durumları ayrı çizilir; S3 beşlisi tek karttır. Değerler uydurmadır.
// Çalıştırma: node --test sunucu/posta/kurulum_sayfa.test.mjs
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const oku = (ad) => readFileSync(new URL('../pi/panel/static/' + ad, import.meta.url), 'utf8');
const KAYNAK = oku('kurulum.js'), SEMA = JSON.parse(readFileSync(new URL('../pi/lib/ayar-sema.json', import.meta.url), 'utf8'));
const M = await import('../pi/panel/static/kurulum.js');           // document yok: yalnız saf bölüm

const satir = (anahtar, ek) => ({ anahtar, ad: anahtar, aciklama: '', grup: 'genel', tur: 'metin', sinif: 'olagan', varsayilan: '', uygula: 'sicak', deger: '', kaynak: 'varsayilan', ...ek });

// ------------------------------------------------------------------------------------------------ saf bölüm
test('değer yazısı: gizli değer hiçbir zaman açık basılmaz', () => {
  assert.equal(M.degerYazi({ tur: 'gizli' }, { var: true, son4: 'abcd' }), 'var · son 4 …abcd');
  assert.equal(M.degerYazi({}, { var: true, son4: null }), 'var');
  assert.equal(M.degerYazi({}, { var: false }), 'yok');
  assert.equal(M.degerYazi({ tur: 'evet_hayir' }, 'evet'), 'Açık');
  for (const v of ['0', 'hayır', 'kapali', 'false']) assert.equal(M.degerYazi({ tur: 'evet_hayir' }, v), 'Kapalı', v);
  assert.equal(M.degerYazi({}, null), 'varsayılan');
  assert.equal(M.degerYazi({}, ''), 'boş');
  assert.equal(M.degerYazi({}, 'x'.repeat(500)).length, 158);
  assert.equal(M.alanDegeri({ tur: 'metin', deger: { var: true, son4: 'abcd' } }), '', 'maskeli değer alana konmaz');
});

test('rozetler: kaynak, yeniden başlatma, bekleyen, dağıtımdan farklı', () => {
  const y = (a) => M.rozetler(a).map((r) => r.yazi);
  assert.deepEqual(y({ kaynak: 'konsol', uygula: 'sicak' }), ['Konsol']);
  assert.deepEqual(y({ kaynak: 'ops', uygula: 'panel' }), ['ops.env', 'Konsol yeniden başlayınca geçerli']);
  assert.deepEqual(y({ kaynak: 'ortam', uygula: 'yeniden', bekliyor: true, farkli: true }), ['Ortam', 'Yeniden başlatma bekliyor', 'Dağıtımdakinden farklı']);
  assert.deepEqual(y({ kaynak: 'varsayilan', uygula: 'slack', sinif: 'cihaz' }), ['Varsayılan'], 'konsoldan değişmeyende yeniden başlatma sözü yok');
  assert.deepEqual(y({ kaynak: 'ortam', cozulemedi: true }), ['Ortam', 'Saklanan değer çözülemedi']);
  for (const a of Object.values(SEMA.ayarlar)) assert.ok(a.uygula === 'sicak' || M.UYGULA_AD[a.uygula], 'şemadaki uygulama biçimi tanınır: ' + a.uygula);
});

test('ön denetim: tür, sınır, adres, saat dilimi, JSON, gizli', () => {
  const d = (a, v, k = 'maestro') => M.denetle(a, v, k);
  assert.deepEqual(d({ tur: 'sayi', alt: 1, ust: 9 }, ' 5 '), { deger: '5' });
  assert.match(d({ tur: 'sayi', alt: 1, ust: 9 }, '10').neden, /1 ile 9/);
  assert.match(d({ tur: 'sayi', alt: 1 }, '0').neden, /En az 1/);
  assert.match(d({ tur: 'sayi' }, '1,5').neden, /Tam sayı/);
  assert.deepEqual(d({ tur: 'sayi', ondalik: true, alt: 0, ust: 9 }, '1,5'), { deger: '1.5' });
  assert.deepEqual(d({ tur: 'ondalik' }, '-12,5', 'ortak'), { deger: '-12.5' });
  for (const v of ['beş', '1e3', '0x1']) assert.match(d({ tur: 'sayi' }, v).neden, /Sayı/, v);
  assert.deepEqual(d({ tur: 'adres' }, 'https://ortak.ornek.com/memory'), { deger: 'https://ortak.ornek.com/memory' });
  for (const v of ['ortak.ornek.com', 'javascript:alert(1)', 'https://a:b@ornek.com', 'https://ornek.com/?x=1', 'https://ornek .com']) assert.ok(d({ tur: 'adres' }, v).neden, v);
  assert.deepEqual(d({ tur: 'saat_dilimi' }, 'Europe/Lisbon'), { deger: 'Europe/Lisbon' });
  for (const v of ['Lizbon saati', 'Europe/Yok', '+03:00', '../etc']) assert.ok(d({ tur: 'saat_dilimi' }, v).neden, v);
  assert.deepEqual(d({ tur: 'json' }, '[\n {"a": 1}\n]'), { deger: '[ {"a": 1} ]' }, 'satır sonu sunucuda ret olur; burada boşluğa döner');
  for (const v of ['{', '3', 'null']) assert.ok(d({ tur: 'json' }, v).neden, v);
  assert.deepEqual(d({ tur: 'metin', varsayilan: '' }, ''), { deger: '' });
  assert.match(d({ tur: 'metin', varsayilan: 'x' }, '').neden, /Boş olamaz/);
  assert.match(d({ tur: 'sayi', varsayilan: '5' }, '', 'ortak').neden, /Boş olamaz/);
  assert.ok(d({ tur: 'metin' }, 'a\nb').neden);
  const g = d({ tur: 'gizli', alt: 16, ust: 128 }, 'kısa parola');
  assert.match(g.neden, /16-128/); assert.doesNotMatch(g.neden, /kısa/, 'neden metni değeri içermez');
});

test('yerleşim: gruplar şema sırasında, yalnız kapalı kümelere ait ayarlar altta nedeniyle, S3 beşlisi tek kart', () => {
  const veri = { gruplar: { genel: 'Genel', slack: 'Slack' }, kumeler: [{ id: 'ortak', ad: 'Ortak', acik: true, ayar: ['ORTAK_URL'] }, { id: 'engine', ad: 'Engine', acik: false, neden: 'Engine kapalı', ayar: ['ORTAK_URL', 'E_ADRES'] }, { id: 'zabbix', ad: 'Zabbix', acik: false, ayar: [] }],
    ayarlar: [satir('B', { grup: 'slack' }), satir('A'), satir('ORTAK_URL'), satir('E_ADRES'), satir('YENI', { grup: 'bilinmeyen' })] };
  const y = M.yerlestir(veri, 'maestro');
  assert.deepEqual(y.gruplar.map((g) => [g.id, g.ad, g.ayarlar.map((a) => a.anahtar)]), [['genel', 'Genel', ['A', 'ORTAK_URL']], ['slack', 'Slack', ['B']], ['bilinmeyen', 'bilinmeyen', ['YENI']]], 'açık bir kümede de geçen ayar yerinde kalır');
  assert.deepEqual(y.kapali.map((k) => [k.ad, k.neden, k.ayarlar.map((a) => a.anahtar)]), [['Engine', 'Engine kapalı', ['E_ADRES']], ['Zabbix', 'bu kurulumda açık değil', []]]);
  const o = M.yerlestir({ ayarlar: [satir('ZINCIR_KOSU', { grup: 'zincir' }), satir('ARTEFAKT_S3_KOVA', { grup: 's3', kume: 's3' })] }, 'ortak');
  assert.deepEqual(o.gruplar.map((g) => [g.ad, g.s3.length, g.ayarlar.length]), [['S3 depolama', 1, 0], ['Zincir ve bekçi', 0, 1]]);
  assert.deepEqual(M.yerlestir({}, 'maestro'), { gruplar: [], kapali: [] });
});

test('kapsam durumu: kurulu değil, kapalı (kopya yaşı), açık', () => {
  const d = (k, j) => M.kapsamDurumu(k, j);
  assert.deepEqual([d('maestro', { kurulu: false }).salt, d('maestro', { kurulu: false }).bos], [true, false]);
  assert.match(d('maestro', { kurulu: false }).bant.yazi, /ops\.env dosyasından gelir/);
  assert.match(d('maestro', { erisim: false, yas_sn: 720 }).bant.yazi, /Ortak'a ulaşılamıyor; 12 dakika önceki kopya kullanılıyor/);
  assert.match(d('maestro', { erisim: false, yas_sn: null }).bant.yazi, /ops\.env ve varsayılan/);
  assert.equal(d('maestro', { erisim: true }).salt, false);
  assert.deepEqual([d('ortak', { erisim: false }).bos, d('ortak', { kurulu: false }).bos, d('ortak', {}).bos], [true, true, false]);
  assert.deepEqual([M.sureYazi(30), M.sureYazi(7200), M.sureYazi(200000), M.sureYazi(null), M.sureYazi('x')], ['az önceki', '2 saat önceki', '2 gün önceki', '', '']);
});

test('geçmiş satırı: önceki değere dönülür; gizlide değer de dönüş de yok', () => {
  const a = satir('SURE', { tur: 'sayi', deger: '9' });
  assert.deepEqual(M.gecmisSatiri(a, { eylem: 'degistir', eski: '5', yeni: '9', kaynak: 'konsol' }), { ne: '5 → 9', alt: 'konsol', don: '5' });
  assert.equal(M.gecmisSatiri(a, { eylem: 'degistir', eski: '9', yeni: '5' }).don, null, 'bugünkü değere dönüş önerilmez');
  assert.deepEqual(M.gecmisSatiri(a, { eylem: 'varsayilan', eski: '7', yeni: null }).ne, '7 → varsayılan');
  assert.equal(M.gecmisSatiri(a, { eylem: 'degistir', eski: null, yeni: '7' }).don, null);
  assert.deepEqual(M.gecmisSatiri({ ...a, gizli: true, tur: 'gizli' }, { eylem: 'degistir', eski: null, yeni: null, eski_son4: 'aaaa', yeni_son4: 'bbbb' }), { ne: '…aaaa → …bbbb', alt: '', don: null });
});

test('süzgeç: ad, açıklama, anahtar ve grup adı; büyük harf ve Türkçe harf farkı aranmaz', () => {
  const a = satir('MAESTRO_S3_BUCKET', { ad: 'Kova', aciklama: 'Yedeklerin durduğu yer' });
  for (const s of ['kova', 'KOVA', 's3 bucket', 'yedek', 'depolama kova', 'maestro_s3']) assert.equal(M.suzer(a, 'Depolama', s), true, s);
  assert.equal(M.suzer(a, 'Depolama', 'kova slack'), false);
});

test('kaynak kuralları: başka modül, depo, günlük, HTML basımı ve gömülü adres yok', () => {
  assert.doesNotMatch(KAYNAK, /^\s*import\s/m);
  assert.doesNotMatch(KAYNAK, /localStorage|sessionStorage|indexedDB|document\.cookie|console\.|innerHTML|outerHTML|insertAdjacentHTML|document\.write|history\.|location\b/);
  assert.doesNotMatch(KAYNAK, /setAttribute\('value'|value: /, 'alan değeri öznitelikle verilmez');
  assert.doesNotMatch(KAYNAK, /https?:\/\/(?!www\.w3\.org\/2000\/svg)[a-z]/, 'gömülü adres yok');
  assert.match(KAYNAK, /dataset\.masa !== '1'\) kur\(\)/, 'masa kipinde kurulmaz');
  const css = oku('ayarlar.css'), bas = css.slice(css.indexOf('kr-*'));
  const tanimsiz = [...new Set([...KAYNAK.matchAll(/class: '([^']+)'/g)].flatMap((m) => m[1].split(' ')))].filter((s) => !bas.includes('.' + s) && !['kr-not-yeri', 'kr-onay-yeri', 'kr-yok', 'kr-s3'].includes(s));      // bu dördü yalnız yer tutar
  assert.deepEqual(tanimsiz, [], 'her sınıfın stili var');
  assert.doesNotMatch(bas, /#[0-9a-f]{3,8}\b|rgba?\(/i, 'renkler tema değişkenlerinden');
});

// ------------------------------------------------------------------------------------------------ sahte DOM
class Oge {
  constructor(ad, metin) { Object.assign(this, { tagName: ad.startsWith('#') ? ad : ad.toUpperCase(), childNodes: [], parentNode: null, oz: {}, olay: {}, _deger: '', disabled: false, open: false, tabIndex: 0 }); if (ad === '#text') this.metin = String(metin); }
  get nodeType() { return this.metin === undefined ? 1 : 3; }
  get children() { return this.childNodes.filter((c) => c.nodeType === 1); }
  get firstChild() { return this.childNodes[0] || null; }
  get className() { return this.oz.class || ''; } set className(v) { this.oz.class = v; }
  get id() { return this.oz.id || ''; }
  get hidden() { return 'hidden' in this.oz; } set hidden(v) { if (v) this.oz.hidden = ''; else delete this.oz.hidden; }
  get dataset() { const e = this; return new Proxy({}, { get: (_, k) => e.oz['data-' + String(k).replace(/[A-Z]/g, (x) => '-' + x.toLowerCase())], set: (_, k, v) => { e.oz['data-' + String(k).replace(/[A-Z]/g, (x) => '-' + x.toLowerCase())] = String(v); return true; } }); }
  get value() { return this._deger; } set value(v) { this._deger = String(v); }
  get textContent() { return this.metin !== undefined ? this.metin : this.childNodes.map((c) => c.textContent).join(''); }
  set textContent(v) { this.replaceChildren(...(v === '' || v == null ? [] : [String(v)])); }
  get isConnected() { let d = this; while (d.parentNode) d = d.parentNode; return d === globalThis.document.body; }
  _al(n) { if (!(n instanceof Oge)) n = new Oge('#text', n); if (n.parentNode) n.remove(); n.parentNode = this; return n; }
  append(...l) { for (const n of l) this.childNodes.push(this._al(n)); }
  replaceChildren(...l) { for (const c of [...this.childNodes]) c.parentNode = null; this.childNodes = []; this.append(...l); }
  replaceWith(n) { const p = this.parentNode, i = p.childNodes.indexOf(this); this.parentNode = null; if (n.parentNode) n.remove(); n.parentNode = p; p.childNodes[i] = n; }
  remove() { const p = this.parentNode; if (p) { p.childNodes = p.childNodes.filter((c) => c !== this); this.parentNode = null; } }
  contains(n) { for (let d = n; d; d = d.parentNode) if (d === this) return true; return false; }
  setAttribute(a, v) { this.oz[a] = String(v); } getAttribute(a) { return this.oz[a] ?? null; } removeAttribute(a) { delete this.oz[a]; }
  addEventListener(t, f) { (this.olay[t] ||= []).push(f); }
  gonder(t, ek) { const e = { type: t, target: this, preventDefault() { this.engel = true; }, stopPropagation() {}, ...ek }; for (const f of this.olay[t] || []) f.call(this, e); return e; }
  click() { assert.ok(!this.disabled, 'kapalı düğmeye basıldı: ' + this.textContent); this.focus(); this.gonder('click'); }
  yaz(v) { this.value = v; this.gonder('input'); }
  focus() { globalThis.document.activeElement = this; }
  uyar(s) { return s.split(',').some((x) => { x = x.trim(); return x.startsWith('.') ? this.className.split(' ').includes(x.slice(1)) : this.tagName === x.toUpperCase(); }); }
  querySelectorAll(s) { const l = []; const gez = (d) => { for (const c of d.children) { if (c.uyar(s)) l.push(c); gez(c); } }; gez(this); return l; }
  querySelector(s) { return this.querySelectorAll(s)[0] || null; }
}
const DEPO = []; const depo = { getItem: () => null, setItem: (k, v) => DEPO.push([k, v]), removeItem() {} };
const PENCERE = { olay: {}, addEventListener(t, f) { (this.olay[t] ||= []).push(f); }, dispatchEvent(e) { for (const f of this.olay[e.type] || []) f(e); return true; } };
const ISTEK = []; let YANITLA = null, ISTEKTE = () => {};
let sayac = 0;
async function ekran(yanitla) {                          // her sınamada yeni sayfa + yeni modül kopyası
  const govde = new Oge('body'), yuva = new Oge('div'); yuva.oz.id = 'ayKurulum'; govde.append(yuva);
  PENCERE.olay = {}; ISTEK.length = 0; DEPO.length = 0; YANITLA = yanitla; ISTEKTE = () => {};
  const bul = (kok, id) => { for (const c of kok.children) { if (c.id === id) return c; const d = bul(c, id); if (d) return d; } return null; };
  Object.assign(globalThis, { window: PENCERE, localStorage: depo, sessionStorage: depo, CustomEvent: class { constructor(t, o) { this.type = t; this.detail = o && o.detail; } },
    document: { body: govde, activeElement: govde, documentElement: { dataset: {} }, getElementById: (id) => bul(govde, id), createElement: (t) => new Oge(t), createElementNS: (_, t) => new Oge(t), createTextNode: (t) => new Oge('#text', t) },
    fetch: async (url, o) => { const i = { url, yontem: o.method, basliklar: o.headers, govde: o.body ? JSON.parse(o.body) : null }; ISTEK.push(i); ISTEKTE(i); const y = await YANITLA(i); if (y instanceof Error) throw y; return { ok: y.http >= 200 && y.http < 300, status: y.http, json: async () => { if (y.bozuk) throw new Error('json'); return y.j; } }; } });
  await import('../pi/panel/static/kurulum.js?dom' + ++sayac);
  PENCERE.dispatchEvent({ type: 'maestro-ayarlar', detail: { acik: true, bolum: 'kurulum' } });
  await bekle();
  const E = { govde, yuva, pano: (k) => bul(govde, 'kr-p-' + k), satir: (ad) => govde.querySelectorAll('.kr-satir').find((s) => s.dataset.ad === ad), not: (ad) => { const n = E.satir(ad).querySelector('.kr-not'); return n ? n.textContent : ''; },
    alan: (ad) => E.satir(ad).querySelector('input, select, textarea'), dugme: (kok, yazi) => kok.querySelectorAll('button').find((b) => b.textContent === yazi && !b.hidden), sekme: (k) => bul(govde, 'kr-s-' + k), bul: (id) => bul(govde, id) };
  return E;
}
const bekle = async () => { for (let i = 0; i < 6; i++) await new Promise((r) => setTimeout(r, 0)); };
const tamam = (j) => ({ http: 200, j: { tamam: true, ...j } });
const MAESTRO = (ek, ayarlar) => ({ kapsam: 'maestro', surum: 7, erisim: true, kurulu: true, gruplar: { genel: 'Genel', erisim: 'Erişim' }, kumeler: [], ayarlar: ayarlar || [
  satir('MAESTRO_HITAP', { ad: 'Hitap', aciklama: 'Size böyle seslenir.', varsayilan: 'Efendim', deger: 'Deniz Bey', kaynak: 'konsol' }), satir('MAESTRO_SURE', { ad: 'Süre', tur: 'sayi', alt: 1, ust: 60, varsayilan: '30', deger: '30', uygula: 'panel' }),
  satir('MAESTRO_ADRES', { ad: 'Panel adresi', tur: 'adres', sinif: 'korumali', deger: 'https://maestro.ornek.com', kaynak: 'ops' }),
  satir('MAESTRO_KIMLIK', { ad: 'Takım kimliği', grup: 'erisim', sinif: 'cihaz', deger: { var: true, son4: '4d5e' }, kaynak: 'ops' }), satir('MAESTRO_ESKI_ANAHTAR', { ad: 'Eski anahtar', grup: 'erisim', sinif: 'gizli', deger: { var: true }, kaynak: 'ops' })], ...ek });
const S3 = (ek) => [['ENDPOINT', 'adres', 'https://s3.ornek.com', 'nesne deposunun adresi'], ['REGION', 'metin', 'yer-1', 'bölge'], ['KOVA', 'metin', 'ornek-kova', 'kova'], ['ACCESS_KEY', 'gizli', { var: true, son4: 'aaaa' }, 'erişim kimliği'], ['SECRET_KEY', 'gizli', { var: true, son4: 'bbbb' }, 'gizli anahtar']]
  .map(([ad, tur, deger, aciklama]) => ({ anahtar: 'ARTEFAKT_S3_' + ad, grup: 's3', kume: 's3', tur, gizli: tur === 'gizli', alt: tur === 'gizli' ? 16 : null, ust: tur === 'gizli' ? 128 : null, aciklama, uygula: 'sicak', deger, kaynak: 'ortam', varsayilan: '', farkli: false, bekliyor: false, ...ek }));
const ORTAK = (ek, s3) => ({ kapsam: 'ortak', surum: 3, erisim: true, ayarlar: [...S3(s3), { anahtar: 'ZINCIR_KOSU', grup: 'zincir', tur: 'sayi', alt: 1, ust: 200, aciklama: 'zincir başına koşu', uygula: 'sicak', gizli: false, kume: null, deger: '6', kaynak: 'konsol', varsayilan: '4', farkli: true }],
  sabit: [{ gerekce: 'güven sınırı', adlar: ['ONAY_KAPISI'] }], ...ek });
const liste = (m, o) => (i) => tamam(i.url.endsWith('kapsam=ortak') ? o || ORTAK() : m || MAESTRO());
// Bir metin sayfanın hiçbir yerinde (metin, öznitelik, alan değeri), depoda ve adreste yok
function izYok(E, gizli, yer) {
  const gez = (d) => { assert.ok(!(d.metin || '').includes(gizli), yer + ': metinde'); assert.ok(!String(d._deger).includes(gizli), yer + ': alanda ' + JSON.stringify(d.oz)); for (const [a, v] of Object.entries(d.oz)) assert.ok(!v.includes(gizli), yer + ': öznitelikte ' + a); d.childNodes.forEach(gez); };
  gez(E.govde); assert.ok(!JSON.stringify(DEPO).includes(gizli), yer + ': depoda'); for (const i of ISTEK) assert.ok(!i.url.includes(gizli), yer + ': adreste');
}

test('ekran: açılınca Maestro sekmesi; kaynak rozetleri; cihaz ve gizli sınıfı salt okunur', async () => {
  const E = await ekran(liste());
  assert.deepEqual(ISTEK.map((i) => [i.yontem, i.url]), [['GET', '/api/ortak/ayar?kapsam=maestro']], 'yalnız görünen sekme istenir');
  assert.deepEqual(E.govde.querySelectorAll('.kr-sekme').map((s) => [s.textContent, s.oz.role, s.oz['aria-selected'], s.tabIndex]), [['Maestro', 'tab', 'true', 0], ['Ortak', 'tab', 'false', -1]]);
  assert.deepEqual(E.satir('MAESTRO_HITAP').querySelectorAll('.kr-rozet').map((r) => r.textContent), ['Konsol']);
  assert.equal(E.alan('MAESTRO_HITAP').value, 'Deniz Bey');
  assert.equal(E.alan('MAESTRO_HITAP').oz['aria-labelledby'], E.satir('MAESTRO_HITAP').querySelector('b').id, 'alanın adı ekran okuyucuya bağlı');
  for (const [ad, deger] of [['MAESTRO_KIMLIK', 'var · son 4 …4d5e'], ['MAESTRO_ESKI_ANAHTAR', 'var']]) {
    const s = E.satir(ad); assert.equal(E.alan(ad), null); assert.equal(s.querySelectorAll('button').length, 0); assert.equal(s.querySelector('.kr-deger').textContent, deger); assert.match(s.textContent, /Bu cihazda \/etc\/maestro\/ops\.env içinden değişir/);
  }
  assert.deepEqual(E.pano('maestro').querySelectorAll('.kr-grup').map((g) => [g.dataset.ad, g.open]), [['Genel', true], ['Erişim', false]], 'ilk grup açık gelir');
  assert.equal(E.dugme(E.satir('MAESTRO_HITAP'), 'Sına'), undefined, 'Maestro kapsamında yalnız adres sınanır');
  assert.ok(E.dugme(E.satir('MAESTRO_ADRES'), 'Sına'));
  assert.ok(E.dugme(E.satir('MAESTRO_HITAP'), 'Varsayılana dön')); assert.equal(E.dugme(E.satir('MAESTRO_ADRES'), 'Varsayılana dön'), undefined, 'konsol değeri yoksa dönülecek şey yok');
});

test('kayıt: sürümle gider, liste yenilenir, öbür satırda yazılan durur, olay yayınlanır', async () => {
  let deger = '30'; const olaylar = [];
  const E = await ekran((i) => { if (i.yontem === 'POST') { deger = '45'; return tamam({ surum: 8, degisen: ['MAESTRO_SURE'], yeniden_baslat: [], metin: '1 ayar değişti' }); } const m = MAESTRO({ surum: deger === '45' ? 8 : 7 }); m.ayarlar[1] = { ...m.ayarlar[1], deger, kaynak: deger === '45' ? 'konsol' : 'varsayilan' }; return tamam(m); });
  PENCERE.addEventListener('maestro-ayar-degisti', (e) => olaylar.push(e.detail));
  const s = () => E.satir('MAESTRO_SURE'), hitap = E.satir('MAESTRO_HITAP');
  assert.equal(E.dugme(s(), 'Kaydet'), undefined, 'değişiklik yokken Kaydet görünmez');
  E.alan('MAESTRO_HITAP').yaz('Deniz');
  E.alan('MAESTRO_SURE').yaz('99'); E.dugme(s(), 'Kaydet').click(); await bekle();
  assert.match(E.not('MAESTRO_SURE'), /1 ile 60 arasında/); assert.equal(E.alan('MAESTRO_SURE').oz['aria-invalid'], 'true'); assert.equal(ISTEK.length, 1, 'geçersiz değer gönderilmez');
  E.alan('MAESTRO_SURE').yaz('45'); E.alan('MAESTRO_SURE').gonder('keydown', { key: 'Enter' }); await bekle();
  const p = ISTEK[1];
  assert.deepEqual([p.yontem, p.url, p.govde, p.basliklar['X-Maestro-Posta']], ['POST', '/api/ortak/ayar/maestro', { degerler: { MAESTRO_SURE: '45' }, surum: 7, neden: '' }, '1']);
  assert.match(E.not('MAESTRO_SURE'), /Kaydedildi\. Konsol yeniden başlayınca geçerli/);
  assert.deepEqual(s().querySelectorAll('.kr-rozet')[0].textContent, 'Konsol');
  assert.deepEqual(olaylar, [{ adlar: ['MAESTRO_SURE'] }]);
  assert.equal(E.satir('MAESTRO_HITAP'), hitap, 'değişmeyen satır yeniden çizilmez'); assert.equal(E.alan('MAESTRO_HITAP').value, 'Deniz');
  E.dugme(hitap, 'Vazgeç').click(); assert.equal(E.alan('MAESTRO_HITAP').value, 'Deniz Bey');
  E.dugme(hitap, 'Varsayılana dön').click(); await bekle();
  assert.deepEqual(ISTEK.at(-2).govde, { degerler: { MAESTRO_HITAP: null }, surum: 8, neden: '' }, 'null = varsayılana dön, yeni sürümle');
});

test('korumalı ayar: ikinci onay satırı; Vazgeç ve Esc göndermez', async () => {
  const E = await ekran((i) => (i.yontem === 'POST' ? tamam({ surum: 8, degisen: ['MAESTRO_ADRES'] }) : tamam(MAESTRO())));
  const s = E.satir('MAESTRO_ADRES'), alan = E.alan('MAESTRO_ADRES'), ac = () => { alan.yaz('https://yeni.ornek.com'); E.dugme(s, 'Kaydet').click(); };
  ac();
  assert.match(s.querySelector('.kr-onay').textContent, /https:\/\/maestro\.ornek\.com → https:\/\/yeni\.ornek\.com\. Kaydedilsin mi\?/);
  assert.equal(document.activeElement.textContent, 'Vazgeç', 'odak zararsız düğmede'); assert.equal(ISTEK.length, 1);
  s.querySelector('.kr-onay').gonder('keydown', { key: 'Escape' }); assert.equal(s.querySelector('.kr-onay'), null);
  ac(); alan.yaz('https://baska.ornek.com'); assert.equal(s.querySelector('.kr-onay'), null, 'onay satırı açıkken metin değişirse onay düşer');
  ac(); E.dugme(s.querySelector('.kr-onay'), 'Evet, kaydet').click(); await bekle();
  assert.deepEqual(ISTEK[1].govde.degerler, { MAESTRO_ADRES: 'https://yeni.ornek.com' });
});

test('409: yeni değer söylenir, girilen metin alanda kalır, bir sonraki kayıt yeni sürümle gider', async () => {
  let yeni = false;
  const E = await ekran((i) => { if (i.yontem === 'POST') { yeni = true; return { http: 409, j: { tamam: false, neden: 'ayarlar bu arada değişti (güncel sürüm 8); listeyi yenileyip yeniden dene' } }; } const m = MAESTRO({ surum: yeni ? 8 : 7 }); if (yeni) m.ayarlar[1] = { ...m.ayarlar[1], deger: '20', kaynak: 'konsol' }; return tamam(m); });
  E.alan('MAESTRO_SURE').yaz('45'); E.dugme(E.satir('MAESTRO_SURE'), 'Kaydet').click(); await bekle();
  assert.match(E.not('MAESTRO_SURE'), /siz bakarken değişti\. Şimdiki değer: 20/); assert.equal(E.alan('MAESTRO_SURE').value, '45');
  assert.ok(E.satir('MAESTRO_SURE').contains(document.activeElement), 'odak satırda kalır');
  E.dugme(E.satir('MAESTRO_SURE'), 'Kaydet').click(); await bekle();
  assert.equal(ISTEK.filter((i) => i.yontem === 'POST')[1].govde.surum, 8);
  assert.match(E.not('MAESTRO_SURE'), /başka bir ayar değişti; bu ayarın değeri aynı/);
});

test('GİZLİ: S3 kaydında alanlar istekten önce boşalır; değer sayfada, depoda, adreste, günlükte kalmaz', async () => {
  const A = 'UYDURMA-ERISIM-0001', G = 'uydurma-gizli-anahtar-0002', gunluk = [], eski = { ...console };
  for (const k of ['log', 'info', 'warn', 'error', 'debug']) console[k] = (...l) => gunluk.push(l.join(' '));
  try {
    const E = await ekran((i) => (i.yontem === 'POST' ? tamam(i.url.endsWith('/sina') ? { metin: 'S3 kimliği çalışıyor', ms: 900, adimlar: [{ ad: 'eski dosyalar', tamam: true, not: '3 dosya' }] } : { surum: 4, degisen: ['ARTEFAKT_S3_SECRET_KEY'], infisical: 'Dağıtım kasasına da yazılmalı.' }) : liste()(i)));
    E.sekme('ortak').click(); await bekle();
    const kart = E.satir('s3'), ek = E.bul('kr-ortak-ARTEFAKT_S3_ACCESS_KEY'), gz = E.bul('kr-ortak-ARTEFAKT_S3_SECRET_KEY'); let anda = 0;
    assert.equal(E.pano('ortak').querySelectorAll('.kr-s3').length, 1); assert.equal(kart.querySelectorAll('.kr-s3-alan').length, 5);
    assert.deepEqual(kart.querySelectorAll('button').filter((b) => !b.hidden).map((b) => b.textContent), ['Sına ve kaydet', 'Sına', 'Geçmiş'], 'beşlinin tek kaydet düğmesi var');
    assert.ok(kart.textContent.includes(M.S3_UYARI)); assert.deepEqual([ek.oz.type, gz.oz.type, ek.value, gz.value], ['password', 'password', '', '']);
    ISTEKTE = (i) => { if (i.yontem === 'POST') { anda++; assert.deepEqual([ek.value, gz.value], ['', ''], 'istek çıkarken alanlar boş'); izYok(E, A, 'istek anı'); izYok(E, G, 'istek anı'); } };
    ek.yaz(A); gz.yaz(G); E.dugme(kart, 'Sına').click(); await bekle();
    assert.match(E.not('s3'), /Sınama geçti: S3 kimliği çalışıyor · 900 ms.*yeniden yapıştırın.*Geçti eski dosyalar3 dosya/);
    ek.yaz(A); gz.yaz(G); E.dugme(kart, 'Sına ve kaydet').click(); await bekle();
    assert.equal(anda, 2);
    assert.deepEqual(ISTEK.filter((i) => i.yontem === 'POST').at(-1).govde, { degerler: { ARTEFAKT_S3_ENDPOINT: 'https://s3.ornek.com', ARTEFAKT_S3_REGION: 'yer-1', ARTEFAKT_S3_KOVA: 'ornek-kova', ARTEFAKT_S3_ACCESS_KEY: A, ARTEFAKT_S3_SECRET_KEY: G }, surum: 3, neden: '' });
    assert.match(E.not('s3'), /Kaydedildi\. Dağıtım kasasına da yazılmalı\./);
    for (const g of [A, G]) { izYok(E, g, 'kayıttan sonra'); assert.ok(!gunluk.join('\n').includes(g)); assert.ok(!JSON.stringify(window.maestroKurulum.durum()).includes(g)); }
    // geçersiz gizli de alandan silinir, iletiye girmez; pencere kapanınca yazılı kalan silinir
    ek.yaz('kisa'); E.dugme(kart, 'Sına ve kaydet').click(); await bekle();
    assert.equal(ek.value, ''); assert.match(E.not('s3'), /16-128 karakter/); assert.doesNotMatch(E.not('s3'), /kisa/);
    gz.yaz(G); PENCERE.dispatchEvent({ type: 'maestro-ayarlar', detail: { acik: false, bolum: null } }); assert.equal(gz.value, ''); izYok(E, G, 'kapanınca');
    assert.equal(DEPO.length, 0, 'tarayıcı deposuna hiçbir şey yazılmaz');
  } finally { Object.assign(console, eski); }
});

test('S3: sınama düşerse adımlar görünür, açık alanlar durur; varsayılana dönüş beşini birlikte ister ve onaylıdır', async () => {
  const E = await ekran((i) => (i.yontem === 'POST' ? (i.url.endsWith('/sina') ? { http: 200, j: { tamam: false, metin: 'S3 sınaması geçmedi', adimlar: [{ ad: 'eski dosyalar', tamam: true, not: '' }, { ad: 'yazma', tamam: false, not: 'HTTP 403' }] } } : tamam({ surum: 4, degisen: ['ARTEFAKT_S3_KOVA'] })) : liste(null, ORTAK({ uyari: 'S3 kimliği dağıtımdakinden farklı.' }, { kaynak: 'konsol', farkli: true }))(i)));
  E.sekme('ortak').click(); await bekle();
  const kova = E.bul('kr-ortak-ARTEFAKT_S3_KOVA'), kart = E.satir('s3');
  assert.match(E.pano('ortak').querySelector('.kr-bant').textContent, /dağıtımdakinden farklı/);
  E.dugme(kart, 'Sına ve kaydet').click(); await bekle(); assert.match(E.not('s3'), /Değişiklik yok/); assert.ok(!ISTEK.some((i) => i.yontem === 'POST'));
  kova.yaz('yeni-kova'); E.dugme(kart, 'Sına').click(); await bekle();
  assert.deepEqual(kart.querySelector('.kr-adimlar').querySelectorAll('li').map((l) => [l.dataset.tamam, l.textContent]), [['true', 'Geçti eski dosyalar'], ['false', 'Geçmedi yazmaHTTP 403']]); assert.equal(kova.value, 'yeni-kova');
  assert.deepEqual(Object.keys(ISTEK.at(-1).govde.degerler), ['ARTEFAKT_S3_ENDPOINT', 'ARTEFAKT_S3_REGION', 'ARTEFAKT_S3_KOVA'], 'boş gizli alan gönderilmez');
  E.dugme(kart, 'Varsayılana dön').click(); E.dugme(kart.querySelector('.kr-onay'), 'Evet, dön').click(); await bekle();
  const g = ISTEK.filter((i) => i.yontem === 'POST').at(-1).govde.degerler; assert.equal(Object.keys(g).length, 5); assert.ok(Object.values(g).every((v) => v === null));
});

test('Ortak kapalı: Maestro salt okunur ve kopyanın yaşı yazar; Ortak sekmesi yeniden denenir', async () => {
  let acik = false; const E = await ekran((i) => tamam(i.url.endsWith('ortak') ? (acik ? ORTAK() : { erisim: false, ayarlar: [] }) : MAESTRO({ erisim: false, yas_sn: 720 })));
  assert.match(E.pano('maestro').querySelector('.kr-bant').textContent, /Ortak'a ulaşılamıyor; 12 dakika önceki kopya/);
  assert.equal(E.pano('maestro').querySelectorAll('input, select, textarea').length, 0); assert.equal(E.dugme(E.pano('maestro'), 'Kaydet'), undefined); assert.match(E.satir('MAESTRO_HITAP').textContent, /Deniz Bey/);
  assert.doesNotMatch(E.satir('MAESTRO_HITAP').textContent, /ops\.env içinden değişir/, 'geçici salt okunur olan "cihazdan değişir" demez');
  E.sekme('ortak').click(); await bekle(); assert.match(E.pano('ortak').textContent, /Servisin ayarları yalnız servis açıkken/); assert.equal(E.pano('ortak').querySelectorAll('.kr-grup').length, 0);
  acik = true; E.dugme(E.pano('ortak'), 'Yeniden dene').click(); await bekle(); assert.ok(E.satir('ZINCIR_KOSU')); assert.match(E.satir('ZINCIR_KOSU').textContent, /Zincir başına koşu.*Dağıtımdakinden farklı/);
  assert.match(E.pano('ortak').textContent, /Yalnız dağıtımla değişenler.*Güven sınırı.*ONAY_KAPISI/);
});

test('Ortak hiç kurulmamış, boş liste, yükleniyor, ağ hatası, 403 ve eski panel (404) ayrı ayrı yazılır', async () => {
  let E = await ekran(() => tamam(MAESTRO({ kurulu: false, erisim: false })));
  assert.match(E.pano('maestro').textContent, /bu cihazdaki ops\.env dosyasından gelir/); assert.equal(E.dugme(E.pano('maestro'), 'Yeniden dene'), undefined);
  E = await ekran(() => tamam(MAESTRO({}, []))); assert.match(E.pano('maestro').textContent, /Gösterilecek ayar yok/);
  let birak; E = await ekran(() => new Promise((r) => { birak = r; })); assert.match(E.pano('maestro').textContent, /yükleniyor/); assert.equal(E.pano('maestro').oz['aria-busy'], 'true');
  birak(new Error('ağ')); await bekle(); assert.match(E.pano('maestro').textContent, /Panele ulaşılamadı/); assert.equal(E.pano('maestro').querySelector('.kr-bant').oz.role, 'alert');
  YANITLA = liste(); E.dugme(E.pano('maestro'), 'Yeniden dene').click(); await bekle(); assert.ok(E.satir('MAESTRO_HITAP'), 'yeniden dene listeyi getirir');
  YANITLA = () => new Error('ağ'); await window.maestroKurulum.yukle(); assert.match(E.pano('maestro').textContent, /Liste yenilenemedi, son okunan gösteriliyor/); assert.ok(E.satir('MAESTRO_HITAP'));
  E = await ekran(() => ({ http: 403, j: { tamam: false, neden: 'kimlik doğrulanamadı' } })); assert.match(E.pano('maestro').textContent, /doğrulanmış oturumundan yapılır\. kimlik doğrulanamadı/);
  E = await ekran(() => ({ http: 404, bozuk: true })); assert.match(E.pano('maestro').textContent, /kurulu sürümü bu ekranı desteklemiyor/);
});

test('geçmiş: satır içi liste, "Bu değere dön" yeni kayıttır; S3 geçmişinde dönüş yok', async () => {
  const E = await ekran((i) => (i.url.includes('/gecmis?') ? tamam({ kayitlar: i.url.includes('ZINCIR') ? [{ zaman: '2026-01-02T10:00:00+00:00', eylem: 'degistir', eski: '5', yeni: '6', kaynak: 'konsol', neden: '' }] : i.url.includes('SECRET') ? [{ zaman: '2026-01-01T10:00:00+00:00', eylem: 'degistir', eski_son4: 'cccc', yeni_son4: 'bbbb', eski: null, yeni: null }] : [] })
    : i.yontem === 'POST' ? tamam({ surum: 4, degisen: ['ZINCIR_KOSU'] }) : liste()(i)));
  E.sekme('ortak').click(); await bekle();
  const s = E.satir('ZINCIR_KOSU'), d = E.dugme(s, 'Geçmiş'); d.click(); await bekle();
  assert.equal(d.oz['aria-expanded'], 'true'); assert.equal(ISTEK.at(-1).url, '/api/ortak/ayar/ortak/gecmis?ad=ZINCIR_KOSU'); assert.match(s.querySelector('.kr-gecmis').textContent, /5 → 6/);
  const don = E.dugme(s, 'Bu değere dön'); assert.equal(don.oz['aria-label'], 'Bu değere dön: 5'); don.click(); await bekle();
  assert.deepEqual(ISTEK.find((i) => i.yontem === 'POST').govde.degerler, { ZINCIR_KOSU: '5' });
  const k = E.satir('s3'); E.dugme(k, 'Geçmiş').click(); await bekle(); assert.match(k.querySelector('.kr-gecmis').textContent, /Gizli anahtar: …cccc → …bbbb/); assert.equal(E.dugme(k, 'Bu değere dön'), undefined);
});

test('kapalı bütünleşmeler altta nedeniyle; süzgeç grupları açar, sonuç yoksa söyler; sekmeler ok tuşuyla', async () => {
  const E = await ekran(liste(MAESTRO({ kumeler: [{ id: 'grafana', ad: 'Grafana', acik: false, neden: "MAESTRO_KUMELER'e 'grafana' eklenince açılır", ayar: ['MAESTRO_ADRES'] }] })));
  const p = E.pano('maestro'), g = () => p.querySelectorAll('.kr-grup').map((x) => [x.dataset.ad, x.hidden, x.open]);
  assert.deepEqual(g(), [['Genel', false, true], ['Erişim', false, false], ['Kapalı bütünleşmeler', false, false]]);
  assert.match(p.querySelector('.kr-kume').textContent, /^GrafanaKapalı: MAESTRO_KUMELER'e 'grafana' eklenince açılır/);
  const a = E.govde.querySelector('.kr-suz');
  a.yaz('grafana'); assert.deepEqual(g(), [['Genel', true, false], ['Erişim', true, false], ['Kapalı bütünleşmeler', false, true]]);
  a.yaz('takım'); assert.deepEqual(g().map((x) => x[1]), [true, false, true]); assert.equal(E.satir('MAESTRO_ESKI_ANAHTAR').hidden, true);
  a.yaz('zzz'); assert.match(p.querySelector('.kr-yok').textContent, /“zzz” için ayar bulunamadı/);
  a.yaz(''); assert.deepEqual(g(), [['Genel', false, true], ['Erişim', false, false], ['Kapalı bütünleşmeler', false, false]], 'süzgeç silinince eski hâl');
  const e = E.govde.querySelector('.kr-sekmeler').gonder('keydown', { key: 'ArrowRight' }); await bekle();
  assert.equal(e.engel, true); assert.equal(document.activeElement, E.sekme('ortak')); assert.equal(E.pano('maestro').hidden, true); assert.equal(E.pano('ortak').hidden, false);
});

test('gerçek şema çizilir: 180 ayarın tümü bir satır olur, kilitliler alansızdır', async () => {
  const kumeler = Object.entries(SEMA.kumeler).map(([id, k]) => ({ id, ad: k.ad, acik: !!k.hep_acik, neden: 'kapalı', ayar: k.ayar }));
  const E = await ekran(liste({ surum: 1, erisim: true, kurulu: true, gruplar: SEMA.gruplar, kumeler, ayarlar: Object.entries(SEMA.ayarlar).map(([anahtar, a]) => ({ anahtar, ...a, deger: a.varsayilan, kaynak: 'varsayilan' })) }));
  const satirlar = E.pano('maestro').querySelectorAll('.kr-satir'); assert.equal(satirlar.length, Object.keys(SEMA.ayarlar).length);
  for (const s of satirlar) assert.equal(!!s.querySelector('input, select, textarea'), ['olagan', 'korumali'].includes(SEMA.ayarlar[s.dataset.ad].sinif), s.dataset.ad);
});
