// ortak_kapali.test.mjs — Ortak bu kurulumda kapalıyken (panelin yanıtında `kapali: true`) Ofis ve Onaylar: arıza rozeti yok, pencerede tek
// sakin cümle, yeniden deneme yok. Ortak açık ama yanıt vermiyorsa (alan yok) iki sayfa bugünkü gibi `!` gösterir ve yeniden dener.
// ofis.js ve onaylar.js sahte DOM'da bütünüyle yüklenir; her kip kendi modül kopyasında (adresteki ?kip) çalışır.
// Çalıştırma: node --test sunucu/posta/ortak_kapali.test.mjs
import { test } from 'node:test';
import assert from 'node:assert/strict';

class Dugum {
  constructor(ad, metin) {
    this.tagName = ad; this.childNodes = []; this.parentNode = null; this._oz = {}; this._olay = {}; this.dataset = {}; this.style = { setProperty() {} }; this.className = '';
    this.nodeType = ad === '#text' ? 3 : 1; this.hidden = false; this.open = false; if (ad === '#text') this._metin = String(metin);
    this.classList = { add() {}, remove() {}, toggle() {}, contains: () => false };
  }
  get isConnected() { return !!this.parentNode; }
  get children() { return this.childNodes.filter((c) => c.nodeType === 1); }
  get textContent() { return this.nodeType === 3 ? this._metin : this.childNodes.map((c) => c.textContent).join(''); }
  set textContent(v) { this.childNodes = v === '' || v == null ? [] : [Object.assign(new Dugum('#text', v), { parentNode: this })]; }
  set innerHTML(v) { this.textContent = ''; }
  append(...l) { for (let n of l) { if (n == null) continue; if (typeof n === 'string') n = new Dugum('#text', n); if (n.parentNode) n.remove(); n.parentNode = this; this.childNodes.push(n); } }
  after(n) { this.parentNode?.append(n); }
  remove() { const p = this.parentNode; if (p) { p.childNodes = p.childNodes.filter((c) => c !== this); this.parentNode = null; } }
  replaceChildren(...l) { this.textContent = ''; this.append(...l); }
  setAttribute(a, v) { if (a.startsWith('data-')) this.dataset[a.slice(5)] = String(v); else if (a === 'hidden') this.hidden = true; else this._oz[a] = String(v); }
  getAttribute(a) { return this._oz[a] ?? null; }
  addEventListener(t, f) { (this._olay[t] ||= []).push(f); }
  querySelector() { return null; } querySelectorAll() { return []; } contains() { return false; } focus() {}
  showModal() { this.open = true; }
  close() { this.open = false; for (const f of this._olay.close || []) f({}); }
  hepsi() { const l = []; const gez = (d) => { for (const c of d.children) { l.push(c); gez(c); } }; gez(this); return l; }
}
const bekle = () => new Promise((r) => setTimeout(r, 20));
const gercekZaman = globalThis.setTimeout;
const CUMLE = 'Ortak bu kurulumda bağlı değil; isteğe bağlıdır.';
const NEDEN = 'Ortak bağlı değil (ORTAK_URL ayarlanmamış)';

async function sayfa(ad, yanit, devirler = []) {          // → modülün taze kopyası, sahte sayfası ve zamanlayıcıları
  const s = { istek: [], aralik: [], gec: [], olay: {}, yanit, govde: new Dugum('body'), baslik: new Dugum('header') };
  globalThis.document = { createElement: (t) => new Dugum(t), createTextNode: (t) => new Dugum('#text', t), head: new Dugum('head'), body: s.govde, hidden: false,
    documentElement: { dataset: {}, lang: 'tr' }, querySelector: (q) => (q === 'header' ? s.baslik : null), getElementById: () => null, addEventListener(t, f) { (s.olay[t] ||= []).push(f); } };
  globalThis.window = new EventTarget();
  globalThis.location = { hash: '', pathname: '/', search: '' };
  globalThis.history = { replaceState() {} };
  globalThis.matchMedia = () => ({ matches: false, addEventListener() {} });
  globalThis.ResizeObserver = class { observe() {} };
  globalThis.requestAnimationFrame = () => 0;
  globalThis.addEventListener = () => {};
  globalThis.fetch = async (yol) => {
    s.istek.push(String(yol).split('?')[0]);
    if (yol === '/api/ortak/devir') return { ok: true, status: 200, json: async () => ({ tamam: true, acik: false, gunluk: { n: 0, sinir: 3 }, ortak_hata: s.yanit.kapali ? NEDEN : '', devirler }) };
    return { ok: false, status: 503, json: async () => ({ tamam: false, erisim: false, ...s.yanit }) };
  };
  const araliklar = globalThis.setInterval;
  globalThis.setInterval = (f, ms) => { s.aralik.push([f, ms]); return s.aralik.length; };
  globalThis.setTimeout = (f, ms, ...a) => (ms >= 1000 ? (s.gec.push([f, ms]), 0) : gercekZaman(f, ms, ...a));
  s.kapat = () => { globalThis.setInterval = araliklar; globalThis.setTimeout = gercekZaman; };
  await import(`../pi/panel/static/${ad}.js?${yanit.kapali ? 'kapali' : 'hata'}${devirler.length}`);
  await bekle();
  s.dugme = s.baslik.hepsi().find((d) => d.tagName === 'button');
  s.rozet = () => { const r = s.dugme.hepsi().find((d) => d.className === 'ag-rozet'); return [r.textContent, r.dataset.durum]; };
  s.pencere = () => s.govde.children.find((d) => d.tagName === 'dialog');
  s.dakika = async () => { const n = s.istek.length; for (const [f, ms] of s.aralik) if (ms === 60000) f(); await bekle(); return s.istek.length - n; };
  s.sekmeyeDon = async () => { const n = s.istek.length; for (const f of s.olay.visibilitychange || []) f(); await bekle(); return s.istek.length - n; };
  s.ac = async () => { for (const f of s.dugme._olay.click) f(); await bekle(); };
  s.no = (id) => s.pencere().hepsi().find((d) => d.id === id);
  return s;
}

test('Ofis, Ortak kapalı: sakin rozet, dakikada bir deneme yok; pencerede tek cümle, yineleme yok', async (t) => {
  const s = await sayfa('ofis', { kod: 'servis_yok', neden: 'Ofis servisine ulaşılamıyor; birazdan yeniden denenir.', kapali: true });
  t.after(s.kapat);
  assert.deepEqual(s.rozet(), ['–', 'sifir']);
  assert.doesNotMatch(s.dugme.title, /yanıt vermiyor/);
  assert.equal(s.istek.length, 1, 'açılışta bir deneme');
  assert.equal(await s.dakika(), 0, 'dakikalık okuma durdu');
  assert.equal(await s.sekmeyeDon(), 0, 'sekmeye dönünce de yok');
  await s.ac();
  assert.equal(s.istek.length, 2, 'pencere açılınca bir kez denenir: sonradan bağlanan Ortak bulunur');
  assert.equal(s.gec.length, 0, 'yoklama zamanlanmaz');
  const bos = s.pencere().hepsi().find((d) => d.className === 'of-yukleniyor');
  assert.equal(bos.textContent, CUMLE);
  assert.equal(s.pencere().hepsi().find((d) => d.className === 'of-canli').textContent, 'bağlı değil');
  assert.deepEqual(s.rozet(), ['–', 'sifir']);
});

test('Ofis, Ortak açık ama yanıt vermiyor: bugünkü gibi ! rozeti, neden ve yeniden deneme', async (t) => {
  const s = await sayfa('ofis', { kod: 'servis_yok', neden: 'Ofis servisine ulaşılamıyor; birazdan yeniden denenir.' });
  t.after(s.kapat);
  assert.deepEqual(s.rozet(), ['!', 'yok']);
  assert.equal(s.dugme.title, 'Ofis: servis yanıt vermiyor');
  assert.equal(await s.dakika(), 1);
  assert.equal(await s.sekmeyeDon(), 1);
  await s.ac();
  assert.equal(s.gec.length, 1, 'sonraki yoklama zamanlandı');
  const bos = s.pencere().hepsi().find((d) => d.className === 'of-yukleniyor');
  assert.equal(bos.textContent, 'Ofis servisine ulaşılamıyor; birazdan yeniden denenir.Yeniden deneniyor…');
  assert.match(s.pencere().textContent, /bağlantı yok, yeniden deneniyor/);
  assert.deepEqual(s.rozet(), ['!', 'yok']);
});

test('Onaylar, Ortak kapalı: sakin rozet ve başlık; her sekmede tek cümle; uyarı kutusu, sayaç ve yineleme yok', async (t) => {
  const s = await sayfa('onaylar', { neden: NEDEN, kapali: true });
  t.after(s.kapat);
  assert.deepEqual(s.rozet(), ['–', 'sifir']);
  assert.doesNotMatch(s.dugme.title, /yanıt vermiyor/);
  assert.equal(await s.sekmeyeDon(), 0);
  await s.ac();
  for (const ad of ['onay', 'oto', 'yollar', 'devir', 'kullanim']) {
    const n = s.istek.length;
    for (const f of s.no('oySekme-' + ad)._olay.click) f();
    await bekle();
    assert.equal(s.istek.length, n, ad + ': sekme değişince yeniden istenmez');
    assert.equal(s.no('oyPano-' + ad).textContent, CUMLE, ad);
    assert.ok(s.no('oySekme-' + ad).hepsi().every((d) => d.className !== 'ag-rozet' || d.hidden), ad + ': sekme sayacı gizli');
  }
  assert.equal(s.pencere().hepsi().find((d) => d.className === 'ag-uyari').hidden, true);
  assert.equal(await s.dakika(), 0, 'pencere açıkken de dakikalık yenileme yok');
});

test('Onaylar, Ortak kapalı ama panelde eski devir kaydı var: devir listesi yine görünür', async (t) => {
  const s = await sayfa('onaylar', { neden: NEDEN, kapali: true }, [{ gorev: 'ABC-227', baslik: 'Fatura eşleme', ajan_gorunen: 'Gökhan Demir', durum: 'sirada', deneme: 0, deneme_sinir: 2, an: 1765600000 }]);
  t.after(s.kapat);
  await s.ac();
  assert.match(s.no('oyPano-devir').textContent, /ABC-227/);
  assert.equal(s.no('oyPano-onay').textContent, CUMLE);
});

test('Onaylar, Ortak açık ama yanıt vermiyor: bugünkü gibi ! rozeti, uyarı kutusu ve dakikalık yenileme', async (t) => {
  const s = await sayfa('onaylar', { neden: 'Ortak servise ulaşılamadı (ClientConnectorError)' });
  t.after(s.kapat);
  assert.deepEqual(s.rozet(), ['!', 'yok']);
  assert.equal(s.dugme.title, 'Onaylar: Ortak servis yanıt vermiyor');
  assert.ok(await s.sekmeyeDon() > 0);
  await s.ac();
  const kutu = s.pencere().hepsi().find((d) => d.className === 'ag-uyari');
  assert.equal(kutu.hidden, false);
  assert.equal(kutu.textContent, 'Ubden Ortak servisine ulaşılamıyor: Ortak servise ulaşılamadı (ClientConnectorError)Bir dakika içinde yeniden denenir.');
  assert.equal(s.no('oyPano-onay').textContent, 'Liste alınamadı.');
  assert.match(s.no('oyPano-devir').textContent, /Bugün 0\/3 otomatik oturum/);
  assert.ok(await s.dakika() > 0);
});
