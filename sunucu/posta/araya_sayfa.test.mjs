// araya_sayfa.test.mjs — üç kademeli araya girmenin (2026-12-01) sayfadaki saf mantığı: konsol.js'in "MASA-SAF" (sozDuzle) ve
// "ARAYA-SAF" bölümleri ayrı bir kapsamda çalıştırılır. Listeler TEK KAYNAKTAN (masa.araya_ayari) Python ile alınır; sınıflama
// örnekleri Python'la ortak (araya_ornekleri.json), durum makinesi sentetik olay dizileriyle (sahte saat, ms) sınanır.
// Çalıştırma: node --test sunucu/posta/araya_sayfa.test.mjs   (test_araya.py, node varsa bunu da koşar)
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { execFileSync } from "node:child_process";
import { fileURLToPath } from "node:url";

const KONSOL = readFileSync(new URL("../pi/panel/static/konsol.js", import.meta.url), "utf8");
const ORNEK = JSON.parse(readFileSync(new URL("./araya_ornekleri.json", import.meta.url), "utf8"));
const PANEL = fileURLToPath(new URL("../pi/panel/", import.meta.url));

function bolum(bas, son) {
  const i = KONSOL.indexOf(bas), j = KONSOL.indexOf(son);
  assert.ok(i > 0 && j > i, `konsol.js'te ${bas} / ${son} işaretleri bulunamadı`);
  const kod = KONSOL.slice(KONSOL.indexOf("\n", i) + 1, j);
  assert.doesNotMatch(kod, /\b(document|window|ws|SES|MASA_D|ARAYA|fetch|calan|ac\.)\b/, `${bas}: saf bölüm sayfa durumuna dokunmamalı`);
  return kod;
}
const saf = new Function(`"use strict";\n${bolum("// MASA-SAF-BAS", "// MASA-SAF-SON")}\n${bolum("// ARAYA-SAF-BAS", "// ARAYA-SAF-SON")}
return { arayaSinifla, arayaKalan, arayaMakine, arayaDurdurur };`)();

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
const ayarla = (sure) => (sure ? { ...AYAR, sure: { ...AYAR.sure, ...sure } } : AYAR);   // örneğin süre üstüne yazması

test("listeler tek kaynaktan (masa.py) geliyor; sayfada liste yok", (t) => {
  if (!AYAR) return t.skip("python yok");
  assert.equal(AYAR.kip, "hitap");                   // 2026-12-02 akşam varsayılanı (sahibinin kararı); uc_kademe seçenek
  const arayaBolumu = bolum("// ARAYA-SAF-BAS", "// ARAYA-SAF-SON");
  for (const s of ["hı hı", "bir dakika", "öyle mi", "evet lütfen"]) assert.ok(!arayaBolumu.includes(`'${s}'`), "sayfada liste olmamalı: " + s);
  assert.match(KONSOL, /case 'araya_ayar': arayaAyarla\(o\.araya\)/, "konsol listeleri araya_ayar'dan alır");
  assert.match(KONSOL, /arayaAyarla\(o\.araya\);/, "masa listeleri masa_durum'dan alır");
});

test("sınıflama: Python ile aynı sonuç (ortak örnekler)", (t) => {
  if (!AYAR) return t.skip("python yok");
  for (const o of ORNEK.sinif) {
    assert.equal(saf.arayaSinifla(o.metin, !!o.soru, o.yanit || "", AYAR), o.beklenen, JSON.stringify(o));
  }
});

test("kesen sözün kalanı: baştaki kesme ve hitap sözleri atılır", (t) => {
  if (!AYAR) return t.skip("python yok");
  assert.equal(saf.arayaKalan("Maestro, televizyonu kapat.", AYAR), "televizyonu kapat.");
  assert.equal(saf.arayaKalan("Dur dur, bir dakika, salonu aç", AYAR), "salonu aç");
  assert.equal(saf.arayaKalan("Dur.", AYAR), "");
  assert.equal(saf.arayaKalan("Işığı kapat.", AYAR), "Işığı kapat.");
  assert.equal(saf.arayaKalan("bekle lütfen Sensei hava nasıl", AYAR), "hava nasıl");
});

test("durum makinesi: sentetik olay dizileri", (t) => {
  if (!AYAR) return t.skip("python yok");
  for (const s of ORNEK.makine) {
    const m = saf.arayaMakine(ayarla(s.sure));
    m.yanit(s.yanit || "");
    const eylemler = [];
    for (const [tur, an, deger] of s.olaylar) {
      const e = tur === "oynat" ? m.oynat(true, an, !!deger) : tur === "oynat_bitti" ? m.oynat(false, an)
        : tur === "kare" ? m.kare(!!deger, an) : tur === "ara" ? m.ara(deger, an) : tur === "kesin" ? m.kesin(deger, an) : m.tik(an);
      for (const x of e) eylemler.push(x.metin !== undefined ? [x.tur, x.an, x.metin] : [x.tur, x.an]);
    }
    assert.deepEqual(eylemler, s.eylemler, s.ad);
  }
});

test("durum makinesi: tepki süresi konuşmanın başından, kesildikten sonra yeni ses gelince sıfırlanır", (t) => {
  if (!AYAR) return t.skip("python yok");
  const m = saf.arayaMakine(ayarla({ ilk_koruma_ms: 0 }));   // ilk korumadan bağımsız davranış
  m.oynat(true, 0);
  m.kare(true, 1000); m.kare(true, 1130);
  const [d] = m.ara("dur", 1250).filter((x) => x.tur === "kesinti");
  assert.equal(d.tepki, 250, "kullanıcı 1000'de başladı, ses 1250'de durdu");
  assert.equal(m.durum, "kesildi");
  m.oynat(false, 1300);
  m.oynat(true, 5000);
  assert.equal(m.durum, "bos", "yeni yanıtın sesi başlayınca makine sıfırlanır");
  assert.deepEqual(m.ara("hı hı", 5100), [{ tur: "kis", an: 5100 }], "döküm VAD'den önce gelse de önce kısılır");
});

test("ilk koruma: süre ve durdurma sözleri tek kaynaktan (masa.py); yalnız açık durdurma sözü ya da hitap keser", (t) => {
  if (!AYAR) return t.skip("python yok");
  assert.equal(AYAR.sure.ilk_koruma_ms, 3000, "varsayılan üç saniye (MAESTRO_ARAYA_ILK_SN)");
  assert.equal(AYAR.sure.ilk_bosluk_ms, 1000);
  assert.ok(AYAR.durdur.includes("dur") && AYAR.durdur.includes("sus"));
  const arayaBolumu = bolum("// ARAYA-SAF-BAS", "// ARAYA-SAF-SON");
  assert.ok(!arayaBolumu.includes("'yeter'"), "durdurma sözleri sayfada yazılı değil");
  for (const [metin, yanit, beklenen] of [["dur", "", true], ["Dur!", "", true], ["sus artık", "", true], ["Maestro", "", true],
    ["Sensei bekle", "", true], ["ışığı kapat", "", false], ["tamam tamam", "", false], ["bir dakika", "", false],
    ["dur", "Dur bir bakayım.", false], ["Maestro", "Maestro paneli açık.", false]]) {
    assert.equal(saf.arayaDurdurur(metin, yanit, AYAR), beklenen, metin);
  }
  const m = saf.arayaMakine(AYAR);   // konuşma başından 2,999 sn sonra hâlâ korumada, 3 sn'de değil
  m.oynat(true, 1000);
  assert.deepEqual(m.ara("ışığı kapat", 3999), []);
  assert.deepEqual(m.ara("ışığı kapat", 4000).map((x) => x.tur), ["kis", "kesinti"]);
});

test("sayfa bağlantıları: kes konumla, kısma/geri açma bildirilir, eski kip korunur", () => {
  assert.match(KONSOL, /function kesGonder\(neden, tepkiMs\)[\s\S]{0,200}t: 'kes', neden, \.\.\.calmaKonumu\(\)/, "kes iletisi çalma konumunu taşır");
  assert.match(KONSOL, /function calmaKonumu\(\)[\s\S]{0,300}sira: CALMA\.baslik\.sira, ms: Math\.round\(ms\), oran:/);
  assert.match(KONSOL, /arayaBildir\('kis'\)/);
  assert.match(KONSOL, /arayaBildir\('ac'\)/);
  assert.match(KONSOL, /const DUR_SOZ = \[/, "eski kip (MAESTRO_ARAYA_GIRME=eski) durdurma sözleri yerinde");
  assert.match(KONSOL, /kesGonder\('dur_sozu'\); sesiKes\(\);/, "eski kipte de kes konumla gider");
  assert.match(KONSOL, /sesKesildiyse\('yeni_soz'\)/, "konuşurken yeni söz gönderilirse kesinti bildirilir");
});

test("ekran metni: EKRAN etiketleri gösterilmez, yarım etiket gizlenir", () => {
  const i = KONSOL.indexOf("function ekranMetni(s)");
  assert.ok(i > 0);
  const kod = KONSOL.slice(i, KONSOL.indexOf("\n}\n", i) + 3);
  const ekranMetni = new Function(`${kod}\nreturn ekranMetni;`)();
  assert.equal(ekranMetni("Adres ekranda. [[EKRAN]]https://x.com/a[[/EKRAN]] Tamam."), "Adres ekranda. \nhttps://x.com/a\n Tamam.");
  assert.equal(ekranMetni("Adres ekranda. [[EK"), "Adres ekranda. ");
  assert.equal(ekranMetni("[[ekran]]x[[/ekran]]"), "\nx\n");
});
