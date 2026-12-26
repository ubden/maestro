// yedek_sayfa.test.mjs — API yedeği rozetinin ve ayar bölümünün saf bölümü (static/yedek.js YD-SAF): para ve saat yazıları,
// rozet metni ve rengi, anahtar ve durum satırları, ayar formunun doğrulaması.
// Çalıştırma: node --test sunucu/posta/yedek_sayfa.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const KAYNAK = readFileSync(new URL("../pi/panel/static/yedek.js", import.meta.url), "utf8");
const i = KAYNAK.indexOf("// YD-SAF-BAS"), j = KAYNAK.indexOf("// YD-SAF-SON");
assert.ok(i > 0 && j > i, "yedek.js'te YD-SAF işaretleri bulunamadı");
const kod = KAYNAK.slice(KAYNAK.indexOf("\n", i) + 1, j);
assert.doesNotMatch(kod, /\b(document|window|fetch|D\.|innerHTML|localStorage)\b/, "saf bölüm tarayıcıya ya da sayfa durumuna dokunmamalı");
globalThis.maestroGenel = { saat: 'Europe/Istanbul', is: 'Europe/Istanbul', ana_pc: 'Ana PC' };   // beklenen saatler bu dilimde: makinenin dilimine bağlı kalmasın
const { paraYazi, saatYazi, rozetYazi, rozetSinifi, anahtarYazi, durumYazi, ayarGovdesi } = new Function(`"use strict";
${kod}
return { paraYazi, saatYazi, rozetYazi, rozetSinifi, anahtarYazi, durumYazi, ayarGovdesi };`)();

const SIFIRLANMA = 1797166800;                  // 2026-12-13 16:00 İstanbul
const API = { mod: "api", bugun: 1.2, ay: 14.5, sifirlanma: SIFIRLANMA, donus: SIFIRLANMA + 300, neden: "abonelik sınırı (seven_day)",
  ayar: { acik: true, gunluk_esik: 10, aylik_tavan: 200 }, anahtar: "var" };

test("para ve saat: Türkçe ondalık, İstanbul saati", () => {
  assert.equal(paraYazi(1.5), "1,50 $");
  assert.equal(paraYazi(0), "0,00 $");
  assert.equal(paraYazi("bozuk"), "0,00 $");
  assert.equal(saatYazi(SIFIRLANMA), "13.12 16:00");
  assert.equal(saatYazi(SIFIRLANMA + 300), "13.12 16:05");
  assert.equal(saatYazi(null), "");
  assert.equal(saatYazi(0), "");
});

test("rozet: yalnız API kipinde; bugünkü ve aylık harcama, beklenen dönüş", () => {
  assert.equal(rozetYazi(API), "API'den çalışıyor · bugün 1,20 $ · ay 14,50 $ · dönüş 13.12 16:05");
  assert.equal(rozetYazi({ ...API, donus: null }), "API'den çalışıyor · bugün 1,20 $ · ay 14,50 $", "sıfırlanma bilinmiyorsa dönüş yazılmaz");
  assert.equal(rozetYazi({ ...API, mod: "abonelik" }), "");
  assert.equal(rozetYazi(null), "");
});

test("rozet rengi: tavanın yüzde 80'inden sonra kırmızı", () => {
  assert.equal(rozetSinifi(API), "");
  assert.equal(rozetSinifi({ ...API, ay: 159.99 }), "");
  assert.equal(rozetSinifi({ ...API, ay: 160 }), "kotu");
  assert.equal(rozetSinifi({ ...API, ay: 1, ayar: {} }), "", "tavan yoksa renk değişmez");
});

test("anahtar satırı: değer hiç gösterilmez, yalnız varlığı", () => {
  assert.match(anahtarYazi("var"), /kayıtlı/);
  assert.match(anahtarYazi("yok"), /kayıtlı değil/);
  assert.match(anahtarYazi("okunamadi"), /okunamadı/);
  assert.match(anahtarYazi(null), /yoklanmadı/);
  for (const d of ["var", "yok", "okunamadi", null]) assert.doesNotMatch(anahtarYazi(d), /sk-ant/);
});

test("durum satırı: abonelik, API ve bekleme hâlleri", () => {
  assert.equal(durumYazi({ mod: "abonelik", bugun: 0, ay: 0, ayar: API.ayar }), "Abonelikten çalışıyor. Bu ay 0,00 $ / 200,00 $ · bugün 0,00 $.");
  assert.equal(durumYazi(API), "API'den çalışıyor (abonelik sınırı (seven_day)). Bu ay 14,50 $ / 200,00 $ · bugün 1,20 $. Aboneliğe dönüş denemesi: 13.12 16:05.");
  assert.match(durumYazi({ ...API, donus: null }), /saatte bir yoklanır/);
  const bekleme = durumYazi({ mod: "abonelik", bekliyor: true, neden: "bu ayın API tavanı 200,00 $ doldu", sifirlanma: SIFIRLANMA, bugun: 3, ay: 200.4, ayar: API.ayar });
  assert.match(bekleme, /API kullanımı durduruldu \(bu ayın API tavanı 200,00 \$ doldu\)/);
  assert.match(bekleme, /Abonelik sıfırlanması: 13\.12 16:00/);
  const once = (SIFIRLANMA - 3600) * 1000, sonra = (SIFIRLANMA + 60) * 1000;
  const dolu = { mod: "abonelik", sifirlanma: SIFIRLANMA, bugun: 0, ay: 0, ayar: API.ayar };
  assert.equal(durumYazi(dolu, once), "Abonelik sınırı dolu (sıfırlanma: 13.12 16:00); API yedeği devrede değil. Bu ay 0,00 $ / 200,00 $ · bugün 0,00 $.");
  assert.match(durumYazi(dolu, sonra), /^Abonelikten çalışıyor\./, "sıfırlanma geçince eski uyarı kalmaz");
  assert.equal(durumYazi(null), "");
});

test("ayar formu: virgüllü sayı kabul, sınır dışı ret", () => {
  assert.deepEqual(ayarGovdesi(true, "12,5", "200"), { tamam: true, govde: { acik: true, gunluk_esik: 12.5, aylik_tavan: 200 } });
  assert.deepEqual(ayarGovdesi(false, " 10 ", "150.75").govde, { acik: false, gunluk_esik: 10, aylik_tavan: 150.75 });
  assert.equal(ayarGovdesi(true, "abc", "200").tamam, false);
  assert.equal(ayarGovdesi(true, "10", "0").tamam, false);
  assert.equal(ayarGovdesi(true, "0,1", "200").tamam, false);
  assert.match(ayarGovdesi(true, "10", "20000").neden, /Aylık tavan 1 ile 10000/);
  assert.equal(ayarGovdesi(true, "10", "300", { gunluk_esik: [0.5, 1000], aylik_tavan: [1, 250] }).tamam, false, "sınırlar sunucudan gelir");
});

test("sayfa: anahtar girişi için alan yok, yazma istekleri sahibin kapısından", () => {
  const html = readFileSync(new URL("../pi/panel/static/index.html", import.meta.url), "utf8");
  const bolum = html.slice(html.indexOf('id="aYedek"'), html.indexOf('id="aYedekSonuc"'));
  assert.ok(bolum.length > 500, "ayar bölümü index.html'de");
  assert.doesNotMatch(bolum, /type="password"|name="anahtar"|id="aYedekAnahtarGir"/, "anahtar tarayıcıdan girilmez");
  for (const ad of ["aYedekAcik", "aYedekGunluk", "aYedekAylik", "aYedekDon", "aYedekSina", "aYedekAnahtar", "aYedekKomut"]) assert.match(bolum, new RegExp(`id="${ad}"`), ad);
  assert.match(html, /id="yedekRozet"[^>]*hidden/, "rozet varsayılan gizli");
  assert.match(html, /<script type="module" src="yedek\.js"><\/script>/);
  assert.match(KAYNAK, /'X-Maestro-Posta': '1'/);
  assert.match(KAYNAK, /Şimdi aboneliğe dön|api\/yedek\/' \+ islem/);
});
