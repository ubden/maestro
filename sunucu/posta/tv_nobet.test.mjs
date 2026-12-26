// TV ikinci aşama (2026-12-02): Nöbetçi görünümünün saf kuralları (tv-nobet.js). node --test tv_nobet.test.mjs
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { tvGenelAl, tvNobetSaat, tvNobetSure, tvSaatEki, tvNobetSonMetni, tvNobetBaslik, tvKameraEtiketi } from '../pi/panel/static/tv-nobet.js';

test('saatin ayrılma eki okunuşa göre', () => {
  const beklenen = {
    '21:04': "'ten", '22:08': "'den", '22:10': "'dan", '10:30': "'dan", '12:40': "'tan", '12:50': "'den", '12:20': "'den",
    '21:00': "'den", '10:00': "'dan", '20:00': "'den", '00:00': "'dan", '06:00': "'dan", '03:00': "'ten", '09:15': "'ten",
    '07:00': "'den", '11:09': "'dan",
  };
  for (const [saat, ek] of Object.entries(beklenen)) assert.equal(tvSaatEki(saat), ek, saat);
  assert.equal(tvSaatEki('bozuk'), "'den");
});

test('süre ve son hareket metinleri', () => {
  tvGenelAl({ saat_dilimi: 'Europe/Madrid' });        // dilim panelin ayarından gelir
  const b = Date.UTC(2026, 11, 2, 20, 4, 0);           // Madrid (kış, UTC+1) 21:04: cihazın saat diliminden bağımsız
  assert.equal(tvNobetSaat(b / 1000), '21:04', 'epoch saniye');
  assert.equal(tvNobetSaat(b), '21:04', 'epoch ms');
  assert.equal(tvNobetSaat(0), '');
  assert.equal(tvNobetSaat(Date.UTC(2026, 6, 1, 21, 59) / 1000), '23:59', 'yaz saati (UTC+2)');
  assert.equal(tvNobetSaat(Date.UTC(2026, 11, 2, 23, 30) / 1000), '00:30', 'gece yarısı 24 değil 00');
  assert.equal(tvNobetSure(b / 1000, b + 133 * 60000), "21:04'ten beri · 2 sa 13 dk");
  assert.equal(tvNobetSure(b, b + 5 * 60000), "21:04'ten beri · 5 dk");
  assert.equal(tvNobetSure(0, b), '');
  assert.equal(tvNobetSonMetni(0, 0), 'Hareket yok');
  assert.equal(tvNobetSonMetni(3, b / 1000), 'Son hareket 21:04 · 3 olay');
});

test('başlık ve kamera göstergesi etiketi', () => {
  assert.equal(tvNobetBaslik('acik'), 'NÖBET KİPİ AÇIK');
  assert.equal(tvNobetBaslik('duraklatildi'), 'NÖBET DURAKLATILDI');
  assert.equal(tvKameraEtiketi({ acik: true, kipler: ['nobet', 'canli'] }), 'kamera · canlı', 'canlı önce: konsolda biri izliyor');
  assert.equal(tvKameraEtiketi({ acik: true, kipler: ['goruntu'] }), 'kamera · fotoğraf');
  assert.equal(tvKameraEtiketi({ acik: true, kipler: ['nobet'] }), 'nöbet');
  assert.equal(tvKameraEtiketi({ acik: true }), 'kamera açık');
  assert.equal(tvKameraEtiketi(null), 'kamera açık');
});
