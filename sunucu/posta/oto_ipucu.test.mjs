// oto_ipucu.test.mjs — "Oto onay" anahtarının açıklaması (2026-12-13): konsol.js'in OTO-SAF bölümü (otoIpucu). Panelin "oto"
// olayındaki kapsam (dar | genis) ve uzakta (sor | gec) alanları YALNIZ BİLGİDİR; metin her ayar birleşiminde doğru olmalı,
// alan yoksa index.html'deki yansız varsayılanla aynı olmalı.
// Çalıştırma: node --test sunucu/posta/oto_ipucu.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const KONSOL = readFileSync(new URL("../pi/panel/static/konsol.js", import.meta.url), "utf8");
const HTML = readFileSync(new URL("../pi/panel/static/index.html", import.meta.url), "utf8");
const i = KONSOL.indexOf("// OTO-SAF-BAS"), j = KONSOL.indexOf("// OTO-SAF-SON");
assert.ok(i > 0 && j > i, "konsol.js'te OTO-SAF işaretleri bulunamadı");
const kod = KONSOL.slice(KONSOL.indexOf("\n", i) + 1, j);
assert.doesNotMatch(kod, /\b(document|window|fetch|localStorage|innerHTML|ws)\b|\$\(/, "saf bölüm sayfaya ve bağlantıya dokunmamalı");
const { OTO_IPUCU, otoIpucu } = new Function(`"use strict";\n${kod}\nreturn { OTO_IPUCU, otoIpucu };`)();
const ALTYAPI = "Altyapı betiği kartları bu anahtardan etkilenmez: her zaman Slack'ten sorulur.";
const KORUMA = "Onay kapısına, kimliklere ve anahtarlara dokunan işler hiçbir ayarda sorulmadan çalışmaz.";

test("dar kapsam: başkasına giden mesaj ve altyapı değişikliği yine sorulur; 'başında' kuralı anılmaz", () => {
  for (const uzakta of ["sor", "gec", undefined]) {
    const m = otoIpucu({ t: "oto", acik: true, kalan: 60, kapsam: "dar", uzakta });
    assert.match(m, /Başkasına giden mesajlar \(Slack, Chatwoot, sosyal medya …\), altyapı değişiklikleri ve televizyona uygulama kurma yine sorulur\./);
    assert.doesNotMatch(m, /başındayken|başında değilken|sorulmadan çalışır;/, String(uzakta));
    assert.ok(m.includes(ALTYAPI) && m.includes(KORUMA));
  }
});

test("geniş kapsam + uzakta=sor: başındayken geçer, başında değilken sorulur; televizyon istisnası", () => {
  const m = otoIpucu({ acik: false, kalan: 0, kapsam: "genis", uzakta: "sor" });
  // panel.py sahip_basinda: Slack turu hiç; görünür konsol sekmesi, onay verebilen (sınırsız) masa bağlantısı, az önce konuşulan
  // televizyon (tv_basinda) ya da SENSEI (sensei_basinda) "başında" sayılır. Metin bunları saymalı, kapalı liste gibi eksik okunmamalı.
  assert.match(m, /siz başındayken sorulmadan çalışır\. Başında sayılırsınız: görünür bir konsol sekmesi ya da onay verebilen bir masa penceresi açıksa ya da iş az önce konuştuğunuz televizyondan veya SENSEI'den geldiyse\. Slack'ten gelen işte ve başında değilken yine sorulur\./);
  assert.match(m, /Televizyondan verilen işte Chatwoot'a yazma ve televizyona uygulama kurma yine sorulur\./);
  assert.doesNotMatch(m, /Chatwoot \.\.\.|Müşteriye giden Chatwoot işlemleri yine sorulur/);
  assert.ok(m.includes(ALTYAPI) && m.includes(KORUMA));
});

test("geniş kapsam + uzakta=gec: başında değilken de geçer", () => {
  const m = otoIpucu({ kapsam: "genis", uzakta: "gec" });
  assert.match(m, /de sorulmadan çalışır; siz başında değilken de\./);
  assert.doesNotMatch(m, /başında değilken \(ör\./);
  assert.ok(m.includes("Dışarıya giden mesaj, yayın ve beceri değişikliği her zaman sorulur."));
  assert.ok(m.includes(OTO_IPUCU.genis_tv) && m.includes(ALTYAPI) && m.includes(KORUMA));
});

test("alan yok ya da tanınmaz: yansız metin; index.html'deki varsayılanla birebir aynı", () => {
  const yansiz = otoIpucu({ t: "oto", acik: true, kalan: 5 });
  for (const o of [null, undefined, {}, { kapsam: "GENIS" }, { kapsam: "genis" }, { kapsam: "genis", uzakta: "x" }, { kapsam: 1, uzakta: "sor" }, { uzakta: "gec" }])
    assert.equal(otoIpucu(o), yansiz, JSON.stringify(o));
  assert.match(yansiz, /panelin ayarına bağlıdır\./);
  assert.doesNotMatch(yansiz, /Müşteriye giden Chatwoot/);
  assert.ok(yansiz.includes(ALTYAPI) && yansiz.includes(KORUMA));
  assert.ok(HTML.includes(`title="Otomatik onay: ${yansiz}"`), "üst çubuktaki anahtarın varsayılan ipucu");
  assert.ok(HTML.includes(`<small id="aOtoNot">${yansiz} Yalnız doğrulanmış sahibin oturumundan açılır.</small>`), "ayarlardaki not");
  assert.doesNotMatch(HTML, /Müşteriye giden Chatwoot işlemleri yine sorulur/, "eski yanlış cümle kalmadı");
});

test("Slack bu kurulumda kapalıysa (slack: false) 'her zaman Slack'ten sorulur' cümlesi yok; başka her değerde metin birebir aynı", () => {
  for (const o of [{}, { kapsam: "dar" }, { kapsam: "genis", uzakta: "sor" }, { kapsam: "genis", uzakta: "gec" }]) {
    const acik = otoIpucu(o), kapali = otoIpucu({ ...o, slack: false });
    assert.equal(kapali + " " + ALTYAPI, acik, JSON.stringify(o));
    for (const slack of [true, null, undefined, 0, ""]) assert.equal(otoIpucu({ ...o, slack }), acik, "alan yoksa ya da false değilse bugünkü metin");
  }
});

test("sayfa: ipucu otoGoster'de alanlardan kurulur; seçilen süre yalnız form gönderilince iletilir", () => {
  const g = KONSOL.slice(KONSOL.indexOf("function otoGoster(o)"), KONSOL.indexOf("function otoYaz()"));
  assert.match(g, /const ipucu = otoIpucu\(o\)/);
  assert.match(g, /etiketE\.title = 'Otomatik onay: ' \+ ipucu/);
  assert.match(g, /not\.textContent = ipucu \+ ' Yalnız doğrulanmış sahibin oturumundan açılır\.'/);
  assert.doesNotMatch(g, /innerHTML|kararGonder|ws\.send/, "ipucu yalnız metin; karar göndermez");
  const secenek = HTML.match(/<select class="secim" id="otoDakika">([\s\S]*?)<\/select>/)[1];
  assert.deepEqual([...secenek.matchAll(/value="(\d+)"( selected)?/g)].map(m => [m[1], !!m[2]]),
    [["30", false], ["120", true], ["360", false], ["720", false]]);
  const ac = KONSOL.slice(KONSOL.indexOf("$('otoOnay').addEventListener('change'"), KONSOL.indexOf("$('otoVazgec').addEventListener"));
  assert.match(ac, /otoSureSec\(false\)/);
  assert.doesNotMatch(ac, /acik: true/);
  assert.ok(KONSOL.includes("if (baslangic) istek.baslangic = Number(baslangic)"));
  for (const dakika of [360, 720]) {
    const uzun = otoIpucu({ acik: true, dakika, kapsam: "genis", uzakta: "gec" });
    assert.equal(uzun, otoIpucu({ acik: true, dakika: 30, kapsam: "genis", uzakta: "gec" }), "süre kuralı değiştirmez");
  }
});

test("uzatma formu ilk açılışı korur ve yalnız daha uzun toplam süreleri sunar", () => {
  const elemanlar = new Map();
  function eleman(id) {
    if (!elemanlar.has(id)) elemanlar.set(id, {
      dataset: {}, addEventListener(tur, f) { this[tur] = f; },
      showModal() { this.open = true; }, close() { this.open = false; },
    });
    return elemanlar.get(id);
  }
  const secim = eleman('otoDakika');
  secim.options = ['30', '120', '360', '720'].map(value => ({ value }));
  const giden = [];
  const kod = KONSOL.slice(KONSOL.indexOf('function otoSureSec('), KONSOL.indexOf("$('otoRozet').addEventListener"));
  new Function('$', 'kararGonder', 'otoDakika', 'otoBaslangic', kod)(eleman, istek => giden.push(istek), 120, 12345);
  const form = eleman('otoSureForm'), olay = { preventDefault() {} };
  eleman('otoUzat').click();
  assert.deepEqual(secim.options.filter(o => !o.disabled).map(o => o.value), ['360', '720']);
  assert.equal(secim.value, '360');
  secim.value = '720';
  form.submit(olay);
  assert.deepEqual(giden.pop(), { t: 'oto_onay', acik: true, dakika: 720, baslangic: 12345 });
  const anahtar = { checked: true };
  for (let tik = 0; tik < 2; tik++) {
    anahtar.checked = !anahtar.checked;
    eleman('otoOnay').change({ target: anahtar });
    assert.equal(anahtar.checked, true);
    assert.deepEqual(giden.pop(), { t: 'oto_onay', acik: false });
  }
  eleman('otoOnay').change({ target: { checked: true } });
  assert.ok(secim.options.every(o => !o.disabled));
  assert.equal(secim.value, '120');
  form.submit(olay);
  assert.deepEqual(giden.pop(), { t: 'oto_onay', acik: true, dakika: 120 });
});

test("aynı oturum bildirimi uzatma seçimini korur, değişen süre veya oturum formu kapatır", () => {
  const pencere = { open: true, dataset: { baslangic: '123' }, close() { this.open = false; } };
  const eleman = id => id === 'otoSurePencere' ? pencere : { closest() { return null; } };
  const kod = KONSOL.slice(KONSOL.indexOf('let otoBitis ='), KONSOL.indexOf('function otoYaz()'));
  const goster = new Function('$', 'otoIpucu', 'otoYaz', 'setTimeout', 'clearTimeout', kod + '\nreturn otoGoster;')(
    eleman, otoIpucu, () => {}, () => 0, () => {});
  const durum = { acik: true, baslangic: 123, dakika: 120, kalan: 7199 };
  pencere.open = false;
  goster(durum);
  for (const [degisiklik, acik] of [[{ kalan: 7100 }, true], [{ dakika: 360 }, false],
                                      [{ baslangic: 124 }, false], [{ acik: false }, false]]) {
    goster(durum);
    pencere.open = true;
    goster({ ...durum, ...degisiklik });
    assert.equal(pencere.open, acik);
  }
});

test("cihaz saati geri alındığında rozet süre dolunca kapanır", () => {
  const alanlar = { otoSurePencere: {}, otoOnay: { closest: () => null }, otoRozet: { setAttribute(k, v) { this[k] = v; } }, otoUzat: {} };
  const kod = KONSOL.slice(KONSOL.indexOf("let otoBitis ="), KONSOL.indexOf("function otoDurumSor()"));
  let duvar = 9000000, gecen = 1000;
  const [goster, yaz] = new Function("$", "Date", "performance", "otoIpucu", "ERISIM", "MASA", "window",
    "setTimeout", "clearTimeout", kod + "\nreturn [otoGoster, otoYaz];")(
    id => alanlar[id], { now: () => duvar }, { now: () => gecen }, otoIpucu, { dogrulandi: true }, false, {}, () => 0, () => {});
  goster({ acik: true, baslangic: 123, dakika: 30, kalan: 60 });
  assert.equal(alanlar.otoRozet["aria-checked"], "true");
  duvar -= 3600000;
  gecen += 60000;
  yaz();
  assert.equal(alanlar.otoRozet["aria-checked"], "false");
  assert.equal(alanlar.otoUzat.hidden, true);
  assert.equal(alanlar.otoOnay.checked, false);
});

test("askıdan dönen açık sekme aynı bağlantıdan güncel durumu ister", () => {
  const olaylar = {}, giden = [];
  const belge = { hidden: true, addEventListener: (ad, f) => { olaylar[ad] = f; } };
  const baglanti = { readyState: 1, send: s => giden.push(JSON.parse(s)) };
  const kod = KONSOL.slice(KONSOL.indexOf("function otoDurumSor()"), KONSOL.indexOf("function otoSureSec("));
  new Function("document", "window", "ws", "otoDakika", "setInterval", "otoYaz", kod)(
    belge, belge, baglanti, 30, f => { olaylar.aralik = f; }, () => {});
  olaylar.visibilitychange();
  assert.deepEqual(giden, []);
  belge.hidden = false;
  for (const ad of ["visibilitychange", "pageshow", "aralik"]) {
    olaylar[ad]();
    assert.deepEqual(giden.pop(), { t: "oto_durum" });
  }
});
