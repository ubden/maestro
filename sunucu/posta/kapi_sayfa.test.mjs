// kapi_sayfa.test.mjs — mikrofon kapısı ve içerik süzgecinin (2026-12-02; tek etkin ses ucu) sayfadaki saf ikizleri: konsol.js'in
// "MASA-SAF" (sozDuzle) ve "ARAYA-SAF" (kapiSinifla, yankiSozu) bölümleri ayrı bir kapsamda çalıştırılır. Listeler ve eşikler
// TEK KAYNAKTAN (masa.araya_ayari) Python ile alınır; örnekler Python'la ortak (kapi_ornekleri.json). Sayfanın kapıyı nasıl
// kullandığı (uzaktan durdurma, söz zamanı, gösterge) metinle denetlenir.
// Çalıştırma: node --test sunucu/posta/kapi_sayfa.test.mjs   (test_kapi.py, node varsa bunu da koşar)
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { execFileSync } from "node:child_process";
import { fileURLToPath } from "node:url";

const KONSOL = readFileSync(new URL("../pi/panel/static/konsol.js", import.meta.url), "utf8");
const HTML = readFileSync(new URL("../pi/panel/static/index.html", import.meta.url), "utf8");
const ORNEK = JSON.parse(readFileSync(new URL("./kapi_ornekleri.json", import.meta.url), "utf8"));
const PANEL = fileURLToPath(new URL("../pi/panel/", import.meta.url));

function bolum(bas, son) {
  const i = KONSOL.indexOf(bas), j = KONSOL.indexOf(son);
  assert.ok(i > 0 && j > i, `konsol.js'te ${bas} / ${son} işaretleri bulunamadı`);
  const kod = KONSOL.slice(KONSOL.indexOf("\n", i) + 1, j);
  assert.doesNotMatch(kod, /\b(document|window|ws|SES|MASA_D|ARAYA|UCU|fetch|calan|ac\.)\b/, `${bas}: saf bölüm sayfa durumuna dokunmamalı`);
  return kod;
}
const saf = new Function(`"use strict";\n${bolum("// MASA-SAF-BAS", "// MASA-SAF-SON")}\n${bolum("// ARAYA-SAF-BAS", "// ARAYA-SAF-SON")}
return { kapiSinifla, yankiSozu, kapiKarar };`)();

function ayar() {
  for (const py of ["python3", "python"]) {
    try {
      const cikti = execFileSync(py, ["-c", "import json,sys; sys.path.insert(0, sys.argv[1]); import masa; " +
        "sys.stdout.write(json.dumps(masa.araya_ayari(lambda k: ''), ensure_ascii=True))", PANEL], { encoding: "utf8", stdio: ["ignore", "pipe", "ignore"] });
      return JSON.parse(cikti);
    } catch { /* sonraki ad */ }
  }
  return null;
}
const AYAR = ayar();

test("kapı sınıfı: Python ile aynı sonuç (ortak örnekler)", (t) => {
  if (!AYAR) return t.skip("python yok");
  for (const o of ORNEK.kapi) assert.equal(saf.kapiSinifla(o.metin, !!o.soru, o.yanit || "", AYAR), o.beklenen, JSON.stringify(o));
});

test("kapı kararı (yankı çıkarma, hitap/icerik kipi): Python ile aynı sonuç (ortak örnekler)", (t) => {
  if (!AYAR) return t.skip("python yok");
  assert.deepEqual(AYAR.kapi, { kip: "hitap", en_az: 4, oran: 0.5, dizi: 3 });
  for (const o of ORNEK.karar) {
    const r = saf.kapiKarar(o.metin, o.soru, o.yanit, { ...AYAR, kapi: { ...AYAR.kapi, kip: o.kip } });
    assert.deepEqual([r.karar, r.metin, r.cikarilan], [o.beklenen, o.tur, o.cikarilan], `${o.kip} · ${o.ad}`);
    if ("tur_aday" in o) assert.equal(r.tur_aday, o.tur_aday, `tur_aday ${o.kip} · ${o.ad}`);
  }
});

test("H2 (2026-12-02 sınaması): tur metninden yalnız yankıya benzeyen dizi çıkar; kısa ortak ifade sahibinde kalır", (t) => {
  if (!AYAR) return t.skip("python yok");
  const r = saf.kapiKarar("Pi'nin işlemci sıcaklığı şu an kaç derece?", false, "Geldim patron, buradayım! Sesim şu an televizyondan geliyor.", AYAR);
  assert.equal(r.tur_aday, "Pi'nin işlemci sıcaklığı şu an kaç derece?");
  assert.equal(r.tur_cikarilan, 0);
  assert.equal(saf.kapiKarar("bu gece çalışmasın iptal et", false, "Yedek bu gece üç kırk birde çalışacak.", AYAR).tur_aday, "bu gece çalışmasın iptal et");
  assert.match(KONSOL, /function kapiMaske\(u, es, onemsiz, enAz = 4, kaplama = 0\.6, cumleSonu = null, tam = null\)/, "eşikler Python'la aynı (masa.YANKI_AYIKLA_DIZI, YANKI_KAPLAMA)");
});

test("takılma (2026-12-02 akşam): sayfa 'düşünüyor'da kalmaz", () => {
  // Kök neden: televizyon konuşurken ses algılayıcı onun sesini de konuşma sayar (SES.konusma hep doğru); birikmiş söz
  // gönderilmiyor, çekirdek 'anlıyor/düşünüyor'da kalıyordu. Ayrıca atılan sözden sonra yanıt gelmezse çıkış yoktu.
  assert.match(KONSOL, /if \(\(SES\.konusma && !uzakKapi\(\)\) \|\| !SES\.birikim\) return;/, "başka uç konuşurken VAD gönderimi bekletmez");
  assert.match(KONSOL, /SES\.yanitBekleT = setTimeout\(\(\) => \{ if \(SES\.durum === 'dusunuyor' && !mesgul\)/, "güvenlik zamanlayıcısı");
  assert.match(KONSOL, /case 'masa_kapi_red':[\s\S]{0,200}clearTimeout\(SES\.yanitBekleT\);[\s\S]{0,120}if \(!o\.sessiz\) kapiNot\(o\.metin\);[\s\S]{0,260}geriDon\(\)/,
    "ret gelince dinlemeye döner; yankıda not yok");
  assert.match(KONSOL, /case 'kullanici': (?:\{ )?clearTimeout\(SES\.yanitBekleT\);/);
  assert.match(KONSOL, /kapi_sor: true/, "sayfanın attığı söz sessizce panele sorulur (yerel komut, kapanmış kapı)");
  assert.match(KONSOL, /o\.kalan_ms == null \? KAPI_ACIK_UCSUZ_MS/, "'bitti' gelmezse kapı sonsuza dek kapalı kalmaz");
  assert.match(KONSOL, /else \{\s*const uykuda0[\s\S]{0,300}bosDon\(\); return;/, "atılan sözde bekleyen birikim gönderime bırakılır (bosDon)");
});

test("hitap kipi ve göstergeler (2026-12-02 akşam)", () => {
  assert.match(KONSOL, /function arayaHitap\(\) \{ return !!ARAYA\.ayar && ARAYA\.ayar\.kip === 'hitap'/);
  const hitap = KONSOL.slice(KONSOL.indexOf("if (arayaHitap() && (calan || sesKuyruk.length)) {"), KONSOL.indexOf("if (calan || sesKuyruk.length) {            // eski kip"));
  assert.ok(hitap.length > 0 && !/sesKis|'kis'/.test(hitap), "hitap kipinde ses kısılmaz");
  assert.match(KONSOL, /a\.dur_hitap \|\| a\.durdur/, "hitap kuralının listesi tek kaynaktan (araya ayarı dur_hitap)");
  assert.match(HTML, /id="kapiGos"[^>]*hidden/, "\"Maestro televizyonda konuşuyor\" göstergesi");
  assert.match(HTML, /data-ad="kapi"/, "masa penceresinde de");
  assert.match(KONSOL, /case 'masa_komut':[^\n]*\n\s*if \(\['birak', 'kamera_ac', 'kamera_kapat', 'el_dur'\]\.includes\(o\.komut\)\)/, "yalnız bilinen masa işleri");
});

test("içerik süzgeci: Python ile aynı sonuç (ortak örnekler); eşikler ayardan", (t) => {
  if (!AYAR) return t.skip("python yok");
  assert.deepEqual(AYAR.yanki_suzgec, { en_az: 2, tek_oran: 0.7, ikili_oran: 0.5 });
  for (const o of ORNEK.yanki_sozu) assert.equal(saf.yankiSozu(o.metin, o.yanit || "", !!o.soru, AYAR), o.beklenen, JSON.stringify(o));
  const sert = { ...AYAR, yanki_suzgec: { en_az: 4, tek_oran: 0.7, ikili_oran: 0.5 } };
  assert.equal(saf.yankiSozu("yüzde yetmiş bir", "Disk yüzde yetmiş bir dolu.", false, sert), false);
});

test("sayfa kapıyı kullanır: söz zamanı, mikrofon beyanı, uzaktan durdurma, gösterge", () => {
  assert.match(KONSOL, /soz_once_ms/, "söz aralığı panele gider (saat farkı yok: göreli ms)");
  assert.match(KONSOL, /mik: !!sesli/, "konsol sözün mikrofondan geldiğini söyler (yazılı söz kapıya girmez)");
  assert.match(KONSOL, /case 'masa_ses_kes'/, "başka uçta söylenen durdurma sözü bu sayfanın sesini de keser");
  assert.match(KONSOL, /case 'masa_kapi':/);
  assert.match(KONSOL, /case 'masa_ses_ucu':/);
  assert.match(KONSOL, /function uzakKapi\(\)/);
  assert.match(HTML, /id="sesUcu"[^>]*hidden/, "konsolda \"ses: televizyon\" göstergesi (yalnız televizyondayken)");
  assert.match(KONSOL, /'ses: televizyon'/);
});

test("sahne ve ilk dokunuş: denetimler mikrofonu tetiklemez, çekirdek ve mikrofon bir kez başlatır", () => {
  const dugmeler = KONSOL.slice(KONSOL.indexOf("// Elle açıp kapatma tercihi"), KONSOL.indexOf("for (const [id, alan]"));
  const bekleme = KONSOL.slice(KONSOL.indexOf("function dokunBekle()"), KONSOL.indexOf("async function surekliBaslat()"));
  const kur = new Function("$", "addEventListener", "removeEventListener", "yenidenKur", "konusmaAc", "sesBaglami", `
    const SUREKLI = {dokunBekle: null}, SES = {};
    const sesAcik = () => false, basKonusAcik = () => false, surekliIstiyor = () => true, etiket = () => {}, sakla = () => {};
    ${dugmeler}
    ${bekleme}
    return dokunBekle;
  `);
  for (const ilk of ["mik", "sahne", "sayfa"]) {
    const tik = {}, pencere = new Map();
    let acilis = 0, kilit = 0;
    const ac = () => { acilis++; };
    const bekle = kur(id => ({addEventListener: (_, f) => { tik[id] = f; }}),
      (tip, f) => pencere.set(tip, f), tip => pencere.delete(tip), ac, ac, () => { kilit++; });
    bekle();
    // closest, hedefin kendisini veya eşleşen üst denetimi bulabilir (düğme simgesi, option).
    const olay = (...atalar) => ({target: {closest: secici =>
      secici.split(",").map(s => s.trim()).some(s => atalar.includes(s))}});
    for (const denetim of ["select", "button", "a", "input", "label", '[role="button"]', "textarea"]) {
      const e = olay(denetim);
      for (const tip of ["pointerdown", "keydown"]) pencere.get(tip)(e);
      tik.sahne(e);
      assert.equal(acilis, 0, denetim);
      assert.equal(kilit, /^(input|textarea|select)$/.test(denetim) ? 2 : 0, "yazı alanı ses bağlamını açar, öbürleri açmaz: " + denetim);
      kilit = 0;
    }
    const hedef = ilk === "mik" ? olay("button") : ilk === "sahne" ? olay("#sahne") : olay("body");
    pencere.get("pointerdown")(hedef);
    if (ilk !== "sayfa") tik[ilk](hedef);
    assert.equal(acilis, 1, ilk);
    assert.equal(pencere.size, 0);
    tik.sahne(olay("select", "#sahne"));
    assert.equal(acilis, 1);
  }
});
