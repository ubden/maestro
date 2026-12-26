// onaylar_sayfa.test.mjs — "Onaylar ve kurallar" penceresinin saf bölümü (onaylar.js OY-SAF): süre ve tarih yazıları, kart
// etiketleri, oto onay kuralının açılabilirliği, yol eylemleri, adres çubuğundan sekme seçimi ve Devirler sekmesi (Ortak 0.5.20).
// Çalıştırma: node --test sunucu/posta/onaylar_sayfa.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const KAYNAK = readFileSync(new URL("../pi/panel/static/onaylar.js", import.meta.url), "utf8");
const i = KAYNAK.indexOf("// OY-SAF-BAS"), j = KAYNAK.indexOf("// OY-SAF-SON");
assert.ok(i > 0 && j > i, "onaylar.js'te OY-SAF işaretleri bulunamadı");
const kod = KAYNAK.slice(KAYNAK.indexOf("\n", i) + 1, j);
assert.doesNotMatch(kod, /\b(document|window|fetch|D\.|G\.|innerHTML|localStorage)\b/, "saf bölüm tarayıcıya ya da sayfa durumuna dokunmamalı");
globalThis.maestroGenel = { saat: 'Europe/Istanbul', is: 'Europe/Istanbul', ana_pc: 'Ana PC' };   // beklenen saatler bu dilimde: makinenin dilimine bağlı kalmasın
const { SEKMELER, sureYazi, tarihYazi, bayraklar, otoAcilabilir, yolEylemleri, sekmeAdi, ihtarDugmeleri, DEVIR_DURUM, devirEylemleri, devirBekleme, devirUstSatir } = new Function(`"use strict";
${kod}
return { SEKMELER, sureYazi, tarihYazi, bayraklar, otoAcilabilir, yolEylemleri, sekmeAdi, ihtarDugmeleri, DEVIR_DURUM, devirEylemleri, devirBekleme, devirUstSatir };`)();

test("sekmeler: beş sekme, sabit sıra (Devirler: Ortak 0.5.20)", () => {
  assert.deepEqual(SEKMELER.map((s) => s[1]), ["Bekleyen onaylar", "Oto onaylılar", "Yollar", "Devirler", "Kullanım"]);
});

test("devirler: düğmeler duruma ve tanıtıcıya göre; bekleme süresi; özellik kapalı satırı", () => {
  assert.deepEqual(devirEylemleri({ gorev: "ABC-12", durum: "sirada" }), ["baslat", "birak"]);
  assert.deepEqual(devirEylemleri({ gorev: "ABC-12", durum: "kapali" }), ["baslat", "birak"]);
  assert.deepEqual(devirEylemleri({ gorev: "ABC-12", durum: "hesap_siniri" }), ["baslat", "birak"]);
  assert.deepEqual(devirEylemleri({ gorev: "ABC-12", durum: "birakildi" }), ["baslat"], "bırakılan yalnız yeniden başlatılır");
  assert.deepEqual(devirEylemleri({ gorev: "ABC-12", durum: "calisiyor" }), [], "çalışan oturumda düğme yok");
  for (const kotu of ["abc-12", "ABC-12/../x", "ABC-12?x=1", "", null])
    assert.deepEqual(devirEylemleri({ gorev: kotu, durum: "sirada" }), [], "adres tanıtıcıdan kurulur: kalıba uymayan tanıtıcıya düğme yok");
  assert.deepEqual(devirEylemleri(null), []);
  const simdi = Date.parse("2026-12-13T12:00:00+03:00");
  assert.equal(devirBekleme({ acildi: "2026-12-13T09:00:00+03:00", an: 1 }, simdi), "3 sa bekliyor", "Ortak'ın açılış anı önce");
  assert.equal(devirBekleme({ an: simdi / 1000 - 600 }, simdi), "10 dk bekliyor", "yoksa panelin kayıt anı");
  assert.equal(devirBekleme({}, simdi), "");
  assert.equal(devirUstSatir({ acik: false }), "Otomatik devir kapalı: devirler burada bekler, 'Şimdi başlat' ile tek tek yürütülür.");
  assert.equal(devirUstSatir({ acik: true }), "");
  assert.equal(devirUstSatir(null), "", "liste gelmeden satır yok");
  assert.deepEqual(Object.keys(DEVIR_DURUM), ["sirada", "calisiyor", "hesap_siniri", "bekliyor", "birakildi", "kapali"]);
});

test("süre: az önce, dakika, saat, gün; geçersiz tarih boş", () => {
  const simdi = Date.parse("2026-12-09T12:00:00+03:00");
  assert.equal(sureYazi("2026-12-09T11:59:40+03:00", simdi), "az önce");
  assert.equal(sureYazi("2026-12-09T11:48:00+03:00", simdi), "12 dk");
  assert.equal(sureYazi("2026-12-09T08:10:00+03:00", simdi), "3 sa");
  assert.equal(sureYazi("2026-12-05T08:10:00+03:00", simdi), "4 gün");
  assert.equal(sureYazi("2026-12-09T12:05:00+03:00", simdi), "az önce", "saat farkı eksiye düşmez");
  assert.equal(sureYazi("", simdi), "");
  assert.equal(sureYazi(null, simdi), "");
});

test("tarih: İstanbul saatiyle gün.ay saat:dakika", () => {
  assert.equal(tarihYazi("2026-12-09T11:05:00+00:00"), "09.12 14:05");
  assert.equal(tarihYazi("2026-12-31T22:30:00+00:00"), "01.01 01:30");
  assert.equal(tarihYazi("bozuk"), "");
});

test("etiketler: dış / para / taahhüt bayraklardan, gizli değer nedenlerden", () => {
  assert.deepEqual(bayraklar({ dis: true, para: true, taahhut: false, nedenler: ["dış alıcı: ornek.com"] }), ["dış", "para"]);
  assert.deepEqual(bayraklar({ dis: false, taahhut: true, nedenler: ["Gizli değer kalıbı (parola)"] }), ["taahhüt", "gizli değer"]);
  assert.deepEqual(bayraklar({}), []);
});

test("oto onay kuralı: taahhüt, gizli değer ve yol önerisinde açılmaz", () => {
  assert.equal(otoAcilabilir({ tur: "posta", dis: true, para: true }), true);
  assert.equal(otoAcilabilir({ tur: "posta", taahhut: true }), false);
  assert.equal(otoAcilabilir({ tur: "posta", nedenler: ["gizli değer: belirteç"] }), false);
  assert.equal(otoAcilabilir({ tur: "yol" }), false);
});

test("yol eylemleri duruma göre", () => {
  assert.deepEqual(yolEylemleri({ durum: "oneri" }), ["onayla", "reddet"]);
  assert.deepEqual(yolEylemleri({ durum: "onayli" }), ["emekli"]);
  assert.deepEqual(yolEylemleri({ durum: "emekli" }), []);
  assert.deepEqual(yolEylemleri({ durum: "reddedildi" }), []);
});

test("adres çubuğu: #onaylar ve alt sekmeler; başka pencerenin adresi değil", () => {
  assert.equal(sekmeAdi("#onaylar"), "onay");
  assert.equal(sekmeAdi("#onaylar/oto"), "oto");
  assert.equal(sekmeAdi("#onaylar/yollar"), "yollar");
  assert.equal(sekmeAdi("#onaylar/kullanim"), "kullanim");
  assert.equal(sekmeAdi("#onaylar/devir"), "devir");
  assert.equal(sekmeAdi("#onaylar/baska"), null);
  assert.equal(sekmeAdi("#ajanlar"), null);
  assert.equal(sekmeAdi(""), null);
});

test("uyarılı beceri kartı (Ortak 0.5.13): düz Onayla yok, Revize önde, masada onay düğmesi yok; oto kuralı beceri kartında yok", () => {
  assert.deepEqual(ihtarDugmeleri(null, false), ["onayla", "reddet", "revize"]);
  assert.deepEqual(ihtarDugmeleri({ tur: "beceri" }, false), ["onayla", "reddet", "revize"]);
  assert.deepEqual(ihtarDugmeleri({ tur: "beceri", ihtar: { ozet: "UYARI" } }, false), ["revize", "reddet", "yine-de-onayla"]);
  assert.deepEqual(ihtarDugmeleri({ tur: "beceri", ihtar: { ozet: "UYARI" } }, true), ["revize", "reddet"]);
  assert.equal(otoAcilabilir({ tur: "beceri" }), false);
});

// Kart türü tablosu (2026-12-13). Ayrı değerlendirilir: yukarıdaki ortak çıkarma satırına dokunmadan.
const { KART_TURU, kartTuru } = new Function(`"use strict";
${kod}
return { KART_TURU, kartTuru };`)();
const DUGME = ["onayla", "reddet", "revize", "oto"];

test("kart türü: altyapı betiği kartında karar yok (düğme, metin, istek), gövde açık, posta alanı yok, Slack notu", () => {
  const t = kartTuru({ tur: "altyapi", konu: "Altyapı betiği: keycloak/realm-ac", kime: [] });
  assert.equal(t.tur, "altyapi");
  assert.equal(t.karar, false, "konsoldan karar isteği gönderilmez");
  assert.deepEqual(t.dugmeler, [], "Onayla / Reddet / Revize / oto yok");
  assert.equal(t.govdeAcik, true);
  assert.equal(t.alanlar, "", "alıcılar, kutu, tür çizilmez");
  assert.match(t.not, /^Yalnız Slack'ten karara bağlanır/);
  assert.deepEqual([t.onay, t.ret, t.revize], ["", "", ""], "karar metni de yok");
  assert.equal(t.etiket, "altyapı betiği");
});

test("kart türü: WhatsApp ve gizli değer kartında oto düğmesi yok, metinler türe uyar (posta metni yok)", () => {
  for (const tur of ["whatsapp", "gizli"]) {
    const t = kartTuru({ tur });
    assert.deepEqual(t.dugmeler, ["onayla", "reddet", "revize"], tur);
    assert.equal(t.karar, true, tur);
    for (const m of [t.onay, t.ret, t.revize]) {
      assert.match(m, /\{no\}/, tur + ": numara yer tutucusu");
      assert.doesNotMatch(m, /taslağı alıcılara|Silinmiş Öğeler|ileti gönderilmez/, tur + ": posta metni yok");
    }
  }
  assert.equal(kartTuru({ tur: "whatsapp" }).alanlar, "alici", "WhatsApp: yalnız alıcı (kutu, bilgi, tür yok)");
  assert.equal(kartTuru({ tur: "gizli" }).alanlar, "", "gizli değer: alıcı yok");
  assert.match(kartTuru({ tur: "whatsapp" }).onay, /WhatsApp mesajı/);
  assert.match(kartTuru({ tur: "gizli" }).onay, /Infisical/);
});

test("kart türü: posta, yol, beceri bugünkü gibi; bilinmeyen ya da eksik tür posta kartı gibi", () => {
  const posta = kartTuru({ tur: "posta" });
  assert.deepEqual([posta.dugmeler, posta.alanlar, posta.karar, posta.govdeAcik, posta.etiket], [DUGME, "posta", true, false, ""]);
  assert.match(posta.onay, /taslağı alıcılara HEMEN gönderir/);
  assert.match(posta.ret, /Silinmiş Öğeler/);
  for (const [tur, etiket] of [["yol", "yol önerisi"], ["beceri", "beceri önerisi"]]) {
    const t = kartTuru({ tur });
    assert.deepEqual([t.dugmeler, t.alanlar, t.karar, t.etiket], [["onayla", "reddet", "revize"], "", true, etiket], tur);
  }
  for (const o of [{ tur: "maestro_devir" }, { tur: "ALTYAPI" }, { tur: "" }, { tur: 5 }, { tur: "toString" }, { tur: "__proto__" }, {}, null, undefined]) {
    const t = kartTuru(o);
    assert.equal(t.tur, "posta", JSON.stringify(o));
    assert.deepEqual([t.dugmeler, t.alanlar, t.karar, t.onay], [DUGME, "posta", true, posta.onay], JSON.stringify(o));
  }
  kartTuru({ tur: "posta" }).dugmeler.push("x");
  assert.deepEqual(kartTuru({ tur: "posta" }).dugmeler, DUGME, "dönen dizi tablonun kopyası");
  for (const [tur, t] of Object.entries(KART_TURU)) {
    assert.deepEqual(Object.keys(t).sort(), ["alanlar", "dugmeler", "etiket", "govdeAcik", "karar", "not", "onay", "ret", "revize"], tur);
    assert.equal(t.karar, t.dugmeler.length > 0, tur + ": karar yoksa düğme de yok");
    for (const d of t.dugmeler) assert.ok(DUGME.includes(d), tur + ": " + d);
  }
});

test("sayfa: karar isteği yalnız karar verilebilen türde kurulur; altyapı kartı erken döner", () => {
  const KAYNAK_KART = KAYNAK.slice(KAYNAK.indexOf("function onayKarti("), KAYNAK.indexOf("function kuralKarti("));
  const erken = KAYNAK_KART.indexOf("if (!tt.karar) {"), istekYeri = KAYNAK_KART.indexOf("'/api/ortak/onay/karar'");
  assert.ok(erken > 0 && istekYeri > erken, "karar isteği, karar verilemeyen türün dönüşünden SONRA kurulur");
  assert.match(KAYNAK_KART.slice(erken, istekYeri), /return k\.kok;/);
  assert.equal((KAYNAK.match(/\/api\/ortak\/onay\/karar/g) || []).length, 1, "karar ucu tek yerde");
  assert.match(KAYNAK, /if \(tt\.dugmeler\.includes\('oto'\)\)/, "oto düğmesi tablodan");
});
