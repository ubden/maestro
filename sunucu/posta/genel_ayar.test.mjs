// genel_ayar.test.mjs — panelin verdiği genel ayar (`genel`: saat dilimleri, ana bilgisayarın adı): konsol (md.js GENEL) ve televizyon
// (tv-nobet.js TV_GENEL). Ayar yoksa tarayıcının dilimi ve "Ana PC"; bilinmeyen dilim yok sayılır; arayüzde gömülü dilim kalmaz.
// Çalıştırma: node --test sunucu/posta/genel_ayar.test.mjs
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, readdirSync } from 'node:fs';
import { GENEL, genelUygula, saatBasligi, goreliZaman } from '../pi/panel/static/md.js';
import { TV_GENEL, tvGenelAl, tvNobetSaat } from '../pi/panel/static/tv-nobet.js';

const KOK = new URL('../pi/panel/static/', import.meta.url), oku = (ad) => readFileSync(new URL(ad, KOK), 'utf8');

test('ayar gelmeden tarafsız: tarayıcının dilimi, "Ana PC"; ortak nesne modüllerin okuduğu yerde', () => {
  assert.deepEqual({ ...GENEL }, { saat: undefined, is: undefined, ana_pc: 'Ana PC' });
  assert.equal(globalThis.maestroGenel, GENEL);
  assert.equal(saatBasligi(undefined), 'Bu cihazın saati / Local time');
});

test('ayar uygulanır: iş dilimi boşsa saat dilimi, bilinmeyen dilim ve bozuk alan yok sayılır; değişti mi döner', () => {
  assert.equal(genelUygula({ saat_dilimi: 'Europe/Madrid', is_saat_dilimi: 'Europe/Istanbul', ana_pc: 'Ana PC' }), true);
  assert.deepEqual({ ...GENEL }, { saat: 'Europe/Madrid', is: 'Europe/Istanbul', ana_pc: 'Ana PC' });
  assert.equal(genelUygula({ saat_dilimi: 'Europe/Madrid', is_saat_dilimi: 'Europe/Istanbul', ana_pc: 'Ana PC' }), false);
  assert.equal(goreliZaman('2026-01-10T22:30:00Z', Date.parse('2026-06-01T00:00:00Z')), '11.01.2026', 'eski tarih iş diliminde (UTC+3)');
  assert.equal(saatBasligi('Europe/Madrid'), 'İspanya saati / Madrid time');
  genelUygula({ saat_dilimi: 'Europe/Lisbon', is_saat_dilimi: '', ana_pc: '  Büro  ' });
  assert.deepEqual({ ...GENEL }, { saat: 'Europe/Lisbon', is: 'Europe/Lisbon', ana_pc: 'Büro' });
  genelUygula({ saat_dilimi: 'Yok/Boyle', is_saat_dilimi: 5, ana_pc: 7 });
  assert.deepEqual({ ...GENEL }, { saat: undefined, is: undefined, ana_pc: 'Ana PC' });
  for (const o of [null, undefined, 'x', 3]) assert.equal(genelUygula(o), false);
  assert.match(saatBasligi('America/New_York'), / \/ New York time$/);
});

test('televizyon: nöbet saati panelin verdiği dilimde', () => {
  const an = Date.UTC(2026, 11, 2, 20, 4, 0);
  tvGenelAl({ saat_dilimi: 'Europe/Madrid', ana_pc: 'Büro' });
  assert.equal(tvNobetSaat(an), '21:04'); assert.equal(TV_GENEL.ana_pc, 'Büro');
  tvGenelAl({ saat_dilimi: 'Yok/Boyle' }); assert.deepEqual({ ...TV_GENEL }, { saat: undefined, ana_pc: 'Ana PC' });
  tvGenelAl(null); assert.equal(TV_GENEL.saat, undefined);
});

test('gömülü saat dilimi yok: tek ad, Ortak\'ın okuduğu gönderim dilimi (onaylar.js)', () => {
  for (const ad of readdirSync(KOK).filter((a) => /\.(js|html)$/.test(a) && !/\.min\.js$/.test(a) && a !== 'kurulum.js')) {
    const l = oku(ad).match(/(?:Europe|Asia|America|Africa|Australia)\/[A-Z][A-Za-z_]+/g) || [];
    assert.deepEqual(l, ad === 'onaylar.js' ? ['Europe/Berlin'] : [], ad);
  }
  assert.match(oku('onaylar.js'), /const GONDERIM_DILIMI = 'Europe\/Berlin'/);
});

test('arayüzde kuruluma özel yol yok: sürücü harfli yerel yol, kasa projesi (ad@ortam); anahtarın kasadaki yolu yalnız servisten gelir', () => {
  for (const ad of readdirSync(KOK).filter((a) => /\.(js|css|html)$/.test(a) && !/\.min\.js$/.test(a)))
    assert.doesNotMatch(oku(ad), /\b[D-Z]:\\+[A-Za-z]|[a-z0-9]@(?:prod|staging|dev)\b/, ad);
  const s = oku('saglayici.js');
  assert.match(s, /const yer = s\.anahtar\.infisical \|\| '';/); assert.match(s, /yer \? h\('code', \{ class: 'sg-komut' \}, `Infisical: \$\{yer\}`\) : null/);
  assert.match(oku('gorevler.js'), /const ENGINE_NO = \/\^\[A-Z\]\[A-Z0-9\]\{1,9\}-\[1-9\]\[0-9\]\{0,6\}\$\/;/, 'görev ön eki şirkete göre değişir');
  assert.match(oku('index.html'), /<!-- Simgeler: Lucide \(ISC\), THIRD_PARTY_NOTICES\.md -->/, 'simgelerin lisans atfı');
});

test('konsol ve televizyon `genel`i her iletiden alır; son değer yalnız bu üç alanla saklanır', () => {
  const K = oku('konsol.js'), T = oku('tv.js');
  assert.match(K, /function olay\(o, gecmis\) \{\n  if \(o\.genel\) genelAl\(o\.genel\);/); assert.match(K, /if \(j\.genel\) genelAl\(j\.genel\);/);
  assert.match(T, /function olay\(o\) \{\n  if \(o\.genel\) genelAl\(o\.genel\);/);
  assert.match(K, /sakla\('maestro\.genel', JSON\.stringify\(\{ saat_dilimi: GENEL\.saat, is_saat_dilimi: GENEL\.is, ana_pc: GENEL\.ana_pc \}\)\)/);
});
