import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import vm from 'node:vm';

const kaynak = readFileSync(new URL('../pi/panel/static/parti.js', import.meta.url), 'utf8');

class Ogesi {
  constructor(ad) { Object.assign(this, {ad, cocuk:[], oz:{}, dataset:{}, style:{}, dinle:{}, className:'', textContent:''}); }
  append(...c) { this.cocuk.push(...c); }
  prepend(c) { this.cocuk.unshift(c); }
  after() {}
  before(c) { this.once = c; }
  remove() { this.kaldirildi = true; }
  setAttribute(k,v) { this.oz[k] = String(v); }
  toggleAttribute(k,v) { if (v) this.oz[k] = ''; else delete this.oz[k]; }
  addEventListener(ad,f) { this.dinle[ad] = f; }
  querySelector(s) { return this.bul(o => o.ad === s || (s[0] === '.' && o.className === s.slice(1))); }
  bul(f) {
    for (const c of this.cocuk) {
      if (typeof c !== 'object') continue;
      if (f(c)) return c;
      const d = c.bul(f); if (d) return d;
    }
    return null;
  }
  getContext() { return new Proxy({}, {get:() => () => {}}); }
}

function kur(tv, engelli = false) {
  const kap = new Ogesi('div'), pencereDinle = {};
  let kare;
  const sesler = [];
  class Audio {
    constructor() { Object.assign(this, {paused:true, dinle:{}, currentTime:42, duration:195}); sesler.push(this); }
    addEventListener(ad,f) { this.dinle[ad] = f; }
    play() { if (engelli) return Promise.reject(new Error('NotAllowedError')); this.paused = false; this.dinle.play?.(); return Promise.resolve(); }
    pause() { this.paused = true; this.dinle.pause?.(); }
    removeAttribute() {} load() {}
  }
  const document = {
    documentElement:{dataset:{holo:'1'}}, visibilityState:'visible', baseURI:'http://localhost/', head:new Ogesi('head'),
    getElementById:id => ({sahne:kap, pano:tv ? new Ogesi('div') : null})[id] ?? null,
    createElement:ad => new Ogesi(ad), createElementNS:(_,ad) => new Ogesi(ad)
  };
  const window = {addEventListener:(ad,f) => { pencereDinle[ad] = f; }};
  window.window = window;
  kap.parentElement = new Ogesi('div');
  vm.runInNewContext(kaynak, {window, document, Audio, URL, performance:{now:() => 0},
    matchMedia:() => ({matches:false}), requestAnimationFrame:f => { kare = f; return 1; }, cancelAnimationFrame() {},
    setTimeout() { return 0; }, clearTimeout() {}});
  const ac = parcalar => pencereDinle['maestro-parti']({detail:{acik:true, parcalar}});
  return {kap, ac, kare:t => kare(t), ses:() => sesler[0]};
}

const parcalar = [{ad:'Birinci.mp3', kaynak:'muzik/parti/a.mp3'}, {ad:'İkinci', kaynak:'muzik/parti/b.mp3'}];

test('konsolda şimdi çalıyor kartı sahnenin dışında kurulur, düğmeler çalışır', () => {
  const {kap, ac, kare, ses} = kur(false);
  ac(parcalar);
  const yuva = kap.once;
  assert.equal(yuva.className, 'parti-yuva');
  assert.equal(kap.querySelector('.parti-serit'), null);
  const kartta = s => yuva.querySelector(s);
  assert.equal(kartta('.parti-ad').textContent, 'Birinci');
  assert.equal(kartta('.parti-sira').textContent, '1/2');
  kare(16);
  assert.equal(kartta('.parti-sure').textContent, '0:42 / 3:15');
  const dugme = e => yuva.bul(o => o.dataset.eylem === e);
  for (const e of ['duraklat','sonraki','kapat']) assert.ok(dugme(e).oz['aria-label'], e);
  dugme('duraklat').dinle.click();
  assert.equal(ses().paused, true);
  assert.equal(dugme('duraklat').oz['aria-label'], 'Sürdür');
  assert.ok('data-durdu' in kartta('.parti-kart').oz);
  dugme('duraklat').dinle.click();
  assert.equal(dugme('duraklat').oz['aria-label'], 'Duraklat');
  dugme('sonraki').dinle.click();
  assert.equal(kartta('.parti-sira').textContent, '2/2');
  assert.equal(kartta('.parti-ad').textContent, 'İkinci');
  dugme('kapat').dinle.click();
  assert.equal(yuva.kaldirildi, true);
});

test('kendiliğinden çalma engelliyse başlat düğmesi konsolda kartın içinde, TV\'de sahnede', async () => {
  const konsol = kur(false, true);
  konsol.ac(parcalar);
  await new Promise(r => setImmediate(r));
  const kart = konsol.kap.once.querySelector('.parti-kart');
  assert.ok(kart.querySelector('.parti-baslat'));
  assert.equal(konsol.kap.querySelector('.parti-baslat'), null);
  const tv = kur(true, true);
  tv.ac(parcalar);
  await new Promise(r => setImmediate(r));
  assert.ok(tv.kap.querySelector('.parti-baslat'));
});

test('TV bugünkü parça şeridini sahnenin içinde kullanır, kart kurmaz', () => {
  const {kap, ac} = kur(true);
  ac(parcalar);
  assert.equal(kap.once, undefined);
  const serit = kap.querySelector('.parti-serit');
  assert.equal(serit.querySelector('b').textContent, '· Birinci');
  assert.equal(serit.querySelector('button'), null);
});
