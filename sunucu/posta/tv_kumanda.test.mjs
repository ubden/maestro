// TV ikinci aşama (2026-12-02): kumanda katmanının saf kuralları (tv-kumanda.js). node --test tv_kumanda.test.mjs
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { tvYonSec, tvYakinlik, tvYakinlikCss, tvKumandaBayraklari, tvIpucuMetni } from '../pi/panel/static/tv-kumanda.js';

test('yön tuşuyla seçim: ızgarada sezgisel komşu, yönde yoksa -1', () => {
  // bir büyük (solda) + iki küçük (sağda üst üste)
  const k = [{ x: 0, y: 0, w: 500, h: 400 }, { x: 520, y: 0, w: 400, h: 190 }, { x: 520, y: 210, w: 400, h: 190 }];
  assert.equal(tvYonSec(k, 0, 'sag'), 1, 'büyükten sağa: üstteki küçük (yan sapması az)');
  assert.equal(tvYonSec(k, 1, 'asagi'), 2);
  assert.equal(tvYonSec(k, 2, 'yukari'), 1);
  assert.equal(tvYonSec(k, 2, 'sol'), 0);
  assert.equal(tvYonSec(k, 0, 'sol'), -1, 'solda pencere yok: sahne değişir');
  assert.equal(tvYonSec([], 0, 'sag'), -1);
  assert.equal(tvYonSec(k, 9, 'sag'), 0, 'geçersiz seçim: ilk');
});

test('yakınlaştırma: adımlar, kaydırma yalnız yakınken, sınırlar', () => {
  let d = { z: 1, x: 0, y: 0 };
  assert.deepEqual(tvYakinlik(d, 'sag'), { z: 1, x: 0, y: 0 }, 'yakın değilken kaymaz');
  d = tvYakinlik(d, 'yakin'); assert.equal(d.z, 1.5);
  d = tvYakinlik(d, 'yakin'); assert.equal(d.z, 2.25);
  for (let i = 0; i < 9; i++) d = tvYakinlik(d, 'sag');
  assert.equal(d.x, 1, 'kenarda durur');
  d = tvYakinlik(d, 'uzak'); assert.equal(d.z, 1.5);
  assert.deepEqual(tvYakinlik(d, 'sifir'), { z: 1, x: 0, y: 0 });
  for (let i = 0; i < 9; i++) d = tvYakinlik(d, 'yakin');
  assert.equal(d.z, 5, 'en çok 5x');
  assert.equal(tvYakinlikCss({ z: 1 }), '');
  assert.match(tvYakinlikCss({ z: 2, x: 1, y: 0 }), /^scale\(2\) translate\(-25\.00%, -?0\.00%\)$/);
});

test('bayraklar ve ipucu: katman yalnız pano/Grafana/nöbet açıkken; Oynat yalnız Maestro susarken', () => {
  assert.deepEqual(tvKumandaBayraklari({}), { aktif: false, geri: false, sec: false, oynat: false });
  assert.deepEqual(tvKumandaBayraklari({ pano: true }), { aktif: true, geri: true, sec: true, oynat: false });
  assert.equal(tvKumandaBayraklari({ pano: true, medya: true }).oynat, true);
  assert.equal(tvKumandaBayraklari({ pano: true, medya: true, konusuyor: true }).oynat, false, 'konuşurken Oynat sesi keser');
  assert.match(tvIpucuMetni({ tam: false, sahne: 2 }), /sahne/);
  assert.match(tvIpucuMetni({ kapatOnay: true }), /bir daha/);
  assert.match(tvIpucuMetni({ tam: true, tur: 'gorsel', z: 2 }), /kaydır/);
  assert.match(tvIpucuMetni({ tam: true, tur: 'video' }), /oynat/);
  assert.match(tvIpucuMetni({ tam: true, tur: 'tablo', sayfali: true }), /sayfa/);
  assert.match(tvIpucuMetni({ grafana: true }), /panolar/);
});
