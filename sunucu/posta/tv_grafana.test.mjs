// TV ikinci aşama (2026-12-02): tv-grafana.js'in saf işlevleri (adres biçimi, sol/sağ geçiş). node --test tv_grafana.test.mjs
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { tvGrafanaAdresGecerli, tvGrafanaSiradaki, tvGrafanaAdres } from '../pi/panel/static/tv-grafana.js';

test('yalnız izinli Grafana adresi (tünel harfleri, göreli)', () => {
  assert.ok(tvGrafanaAdresGecerli('masa/tv/grafana/d/ornek-pano?kiosk&refresh=1m&_dash.hideTimePicker'));
  for (const a of ['/masa/tv/grafana/d/x', 'https://izleme.ornek.com/d/x', 'masa/tv/grafana/api/users', 'masa/tv/grafana/d/x?a=%2F',
    'masa/tv/grafana/d/../x', 'masa/tv/medya/abc', '', null]) assert.equal(tvGrafanaAdresGecerli(a), false, String(a));
});

test('sol/sağ: listede döngüsel geçiş, aynı sorgu', () => {
  const l = [{ uid: 'a', ad: 'A' }, { uid: 'b', ad: 'B' }, { uid: 'c', ad: 'C' }];
  assert.equal(tvGrafanaSiradaki(l, 'a', 1).uid, 'b');
  assert.equal(tvGrafanaSiradaki(l, 'c', 1).uid, 'a');
  assert.equal(tvGrafanaSiradaki(l, 'a', -1).uid, 'c');
  assert.equal(tvGrafanaSiradaki(l, 'yok', 1).uid, 'a');
  assert.equal(tvGrafanaSiradaki([], 'a', 1), null);
  assert.equal(tvGrafanaAdres('masa/tv/grafana/d/a?kiosk&refresh=1m', 'b'), 'masa/tv/grafana/d/b?kiosk&refresh=1m');
  assert.equal(tvGrafanaAdres('masa/tv/grafana/d/a?kiosk', 'b/../x'), null);
});
