// Kütüphane (Ortak 0.5.8): yükleme bildirimindeki içe alma yazısı ve arşiv kartı rozetleri.
import { test } from 'node:test';
import assert from 'node:assert/strict';

const Y = await import('../pi/panel/static/kt/yukle.js');
const KT = await import('../pi/panel/static/kutuphane.js');

test('içe alma yazısı', () => {
  assert.equal(Y.iceAlmaYazi({ is: 7, durum: 'sirada' }), 'içe alınıyor (#7)');
  assert.equal(Y.iceAlmaYazi({ durum: 'onay-bekliyor' }), 'içe alma sahibinin onayını bekliyor');
  assert.equal(Y.iceAlmaYazi(null), '');
});

test('arşiv kartı rozetleri', () => {
  assert.deepEqual(KT.ICE_ALMA_ROZET, { iceriliyor: 'içe alınıyor', alindi: 'içe alındı', alinmadi: 'içe alınmadı' });
});
