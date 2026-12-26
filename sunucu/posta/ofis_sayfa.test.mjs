// ofis_sayfa.test.mjs — "Ofis" penceresinin saf bölümü (ofis.js OF-SAF): karma sahne yerleşimi ve görev etiketleri,
// anlık görüntü → görünüm modeli, akış olaylarının uygulanması, imleç sıfırlama, yoklama aralığı, sohbet birleştirme ve
// hata satırları, adres çubuğu, proaktif uyarılar (dikkat şeridi, başlık cümlesi, masa üstü kartı ve yeri). Çalıştırma: node --test sunucu/posta/ofis_sayfa.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const KAYNAK = readFileSync(new URL("../pi/panel/static/ofis.js", import.meta.url), "utf8");
const i = KAYNAK.indexOf("// OF-SAF-BAS"), j = KAYNAK.indexOf("// OF-SAF-SON");
assert.ok(i > 0 && j > i, "ofis.js'te OF-SAF işaretleri bulunamadı");
const kod = KAYNAK.slice(KAYNAK.indexOf("\n", i) + 1, j);
assert.doesNotMatch(kod, /\b(document|window|fetch|location|innerHTML|localStorage|Date\.now|D\.|G\.|S\.|E\.)/, "saf bölüm tarayıcıya, saate ya da sayfa durumuna dokunmamalı");
globalThis.maestroGenel = { saat: 'Europe/Istanbul', is: 'Europe/Istanbul', ana_pc: 'Ana PC' };   // beklenen saatler bu dilimde: makinenin dilimine bağlı kalmasın
const A = new Function(`"use strict";
${kod}
return { DURUM, HAPLAR, sahnePlani, sahneDurumRengi, ilkAd, basHarf, duzAd, sureYazi, saatYazi, binlik, sureHesapla, etiketMetni,
  ozetSay, gorunumModeli, sayacYazi, olayUygula, imlecIsle, yoklamaAraligi, iletiBirlestir, sohbetUyarisi, sohbetHatasi, rotaCoz, rotaYaz,
  kirp, dusmeNedeni, dikkatSatirlari, bekleyenCumlesi, baslikYazi, masaKarti, ipucuYeri };`)();

const BOLUMLER = [
  { id: "yonetim", ad: "Yönetim", yonetici: "arda", kisiler: ["arda", "nehir"] },
  { id: "finans", ad: "Finans", yonetici: "bora", kisiler: ["bora", "ceyda", "derya"] },
  { id: "idari", ad: "İdari İşler", yonetici: "mine", kisiler: ["mine", "eylul", "mete", "feride"] },
  { id: "satis", ad: "Satış ve Pazarlama", yonetici: "kaan", kisiler: ["kaan", "levent", "jale"] },
  { id: "teknoloji", ad: "Teknoloji", yonetici: "ozan", kisiler: ["ozan", "sarp", "utku", "pelin", "ruya", "tolga", "gokhan"] }];
const YONETICI = new Set(BOLUMLER.map((b) => b.yonetici));
function kisiler(durumlar = {}) {                       // 19 kişilik örnek ekip; durumlar: {key: [durum, görev]}
  const l = [];
  for (const b of BOLUMLER) for (const key of b.kisiler) {
    const [durum, gorev] = durumlar[key] || ["bos", null];
    l.push({ key, ad: key[0].toUpperCase() + key.slice(1) + " SOYAD", unvan: "Uzman", bolum: b.id, amir: YONETICI.has(key) ? (key === "arda" ? null : "arda") : b.yonetici, yonetici: YONETICI.has(key),
      durum, rozet: { soru: 0, dustu: false }, bugun: { kosu: 3, sinir: 40, token: 1200 },
      is: gorev ? { gorev, baslik: "Başlık " + gorev, adim: "adım", basladi: "2026-12-09T16:30:00Z", sure_sn: 60 } : null });
  }
  return l;
}
const harita = (l) => Object.fromEntries(l.map((k) => [k.key, k]));
const ORNEK_DURUM = { arda: ["calisiyor", "ABC-74"], ceyda: ["calisiyor", "ABC-71"], derya: ["sahibini_bekliyor", "ABC-69"], mine: ["bekliyor", "ABC-72"], eylul: ["calisiyor", "ABC-73"],
  feride: ["duraklatildi", null], levent: ["bekliyor", "ABC-68"], ozan: ["calisiyor", "ABC-70"], sarp: ["dustu", "ABC-61"], utku: ["calisiyor", "ABC-75"], pelin: ["calisiyor", "sohbet"],
  gokhan: ["sahibini_bekliyor", "ABC-67"] };
const SIMDI = Date.parse("2026-12-09T16:42:00Z");

test("karma sahne gerçek bölümleri ve kişileri sırasıyla yerleştirir, dar alanda odaları dizer", () => {
  assert.deepEqual(A.sahnePlani([], 390), { odalar: [], en: 390, boy: 0 });
  const bolumler = [...BOLUMLER, { ad: "Boş bölüm", kisiler: [] }];
  for (const en of [280, 390, 719, 720, 1080]) {
    const plan = A.sahnePlani(bolumler, en);
    assert.deepEqual(plan.odalar.map(o => o.ad), BOLUMLER.map(b => b.ad));
    assert.equal(plan.odalar[1].x > 0, en >= 720);
    const kutular = [];
    for (const [i, oda] of plan.odalar.entries()) {
      assert.ok(oda.x >= 0 && oda.x + oda.en <= en && oda.y + oda.boy <= plan.boy);
      assert.deepEqual(oda.koltuklar.map(m => m.key), BOLUMLER[i].kisiler);
      for (const m of oda.koltuklar) {
        const kutu = [m.x - m.en / 2, m.y, m.en, 88];
        assert.ok(m.en >= 40 && kutu[0] >= oda.x && kutu[0] + m.en <= oda.x + oda.en);
        assert.ok(m.y >= oda.y && m.y + 88 <= oda.y + oda.boy);
        assert.ok(kutular.every(k => !(k[0] < kutu[0] + kutu[2] && kutu[0] < k[0] + k[2] && k[1] < kutu[1] + kutu[3] && kutu[1] < k[1] + k[3])), "düğmeler çakışmaz");
        kutular.push(kutu);
      }
    }
  }
});

test("sahne çizimi sekiz hareketli masayla sınırlı; gizli ve azaltılmış harekette döngü durur", () => {
  const kaynak = KAYNAK.slice(KAYNAK.indexOf("function sahneZamanla()"), KAYNAK.indexOf("\nnew ResizeObserver", KAYNAK.indexOf("function sahneCiz()")));
  let kare = 0, nokta = 0, cizgi = 0, bekleme = null, azalt = false, gorunur = true;
  const ag = { clearRect() { kare++; }, beginPath() {}, moveTo() {}, lineTo() {}, stroke() { cizgi++; }, fillRect() { nokta++; } };
  const sahne = { ag, plan: { en: 900, boy: 500 }, sonKare: -Infinity, hizliSon: 0,
    hatlar: Array.from({ length: 12 }, (_, i) => ({ yer: { x: i * 40, y: 50 }, oda: { x: 0, y: 0 }, calisiyor: i < 10 })) };
  const ciz = new Function("sahne", "G", "etkin", "telefon", "durgun", "performance", "setTimeout", "clearTimeout", "CANLI_MASA",
    kaynak + "\nreturn sahneCiz;")(sahne, { gorunum: "ofis" }, () => gorunur, () => false, () => azalt,
      { now: () => 1000 }, (_, ms) => { bekleme = ms; }, () => {}, 8);
  ciz();
  assert.deepEqual([kare, nokta, cizgi, bekleme], [1, 8, 12, 84]);
  sahne.hizliSon = 2200;
  ciz();
  assert.equal(bekleme, 34);
  azalt = true; bekleme = null;
  ciz();
  assert.deepEqual([kare, nokta, cizgi, bekleme], [3, 16, 36, null]);
  gorunur = false;
  ciz();
  assert.equal(kare, 3);
});

test("biten işin geçici etiketine yeni işin süresi karışmaz", () => {
  const k = {durum: "calisiyor", is: {gorev: "YENI-2", sure_sn: 30}};
  const gecici = {ana: "✓ ESKI-1", bitis: 4000};
  assert.deepEqual(A.etiketMetni(k, 1, SIMDI, gecici, 3999), {ana: "✓ ESKI-1", sure: ""});
  assert.deepEqual(A.etiketMetni(k, 1, SIMDI, gecici, 4000), A.etiketMetni(k, 1, SIMDI));
});

test("karma sahnede yedi durum tema rengini kullanır, tanınmayan durum bilinmiyor olur", () => {
  for (const d of Object.keys(A.DURUM)) assert.equal(A.sahneDurumRengi(d), "--d-" + d);
  for (const d of [null, "constructor", "yeni"]) assert.equal(A.sahneDurumRengi(d), "--d-bilinmiyor");
});

test("metin yardımcıları: ad, baş harf, süre, saat, binlik", () => {
  assert.equal(A.ilkAd({ ad: "Ceyda SOLMAZ" }), "Ceyda");
  assert.equal(A.ilkAd({ key: "utku" }), "utku");
  assert.equal(A.basHarf({ ad: "Utku KAYA" }), "UK");
  assert.equal(A.basHarf({ ad: "ilker ışık" }), "İI", "Türkçe büyük harf");
  assert.equal(A.duzAd({ ad: "Arda SOLMAZ" }), "Arda Solmaz");
  assert.equal(A.sureYazi(17), "17 sn");
  assert.equal(A.sureYazi(745), "12 dk");
  assert.equal(A.sureYazi(3 * 3600 + 5 * 60), "3 sa 5 dk");
  assert.equal(A.sureYazi(null), "");
  assert.equal(A.saatYazi("2026-12-09T16:42:05Z"), "19:42", "İstanbul saati");
  assert.equal(A.saatYazi("bozuk"), "");
  assert.equal(A.binlik(538200), "538 B");
  assert.equal(A.binlik(12800), "12,8 B");
  assert.equal(A.binlik(0), "0");
});

test("süre başlangıçtan hesaplanır; başlangıç yoksa servisin verdiği", () => {
  assert.equal(A.sureHesapla({ basladi: "2026-12-09T16:30:00Z", sure_sn: 5 }, SIMDI), 720);
  assert.equal(A.sureHesapla({ basladi: null, sure_sn: 45 }, SIMDI), 45);
  assert.equal(A.sureHesapla({ basladi: "2026-12-09T16:50:00Z" }, SIMDI), 0, "saat farkı eksiye düşmez");
  assert.equal(A.sureHesapla(null, SIMDI), null);
});

test("etiket metni: yalnız çalışan / düşen / seni bekleyen; süre çalışanda ve ölçek ≥ 0,8 iken", () => {
  const K = harita(kisiler(ORNEK_DURUM));
  assert.deepEqual(A.etiketMetni(K.ceyda, 1, SIMDI), { ana: "ABC-71", sure: "12 dk" });
  assert.deepEqual(A.etiketMetni(K.ceyda, 0.7, SIMDI), { ana: "ABC-71", sure: "" }, "dar ölçekte süre atılır");
  assert.deepEqual(A.etiketMetni(K.pelin, 1, SIMDI), { ana: "sohbet", sure: "12 dk" });
  assert.deepEqual(A.etiketMetni(K.sarp, 1, SIMDI), { ana: "ABC-61", sure: "" });
  assert.deepEqual(A.etiketMetni(K.gokhan, 1, SIMDI), { ana: "ABC-67", sure: "" });
  assert.equal(A.etiketMetni(K.mine, 1, SIMDI), null, "bekleyen etiket taşımaz");
  assert.equal(A.etiketMetni(K.nehir, 1, SIMDI), null);
});

test("görünüm modeli: haplar, uyarılar, yan sütun grupları ve sayaç", () => {
  const l = kisiler(ORNEK_DURUM);
  const v = { zaman: "2026-12-09T16:42:05Z", kisiler: l, ozet: A.ozetSay(l), engine: { durum: "tamam" }, saglayici: [{ ad: "OpenAI aboneliği", neden: "sinir", zaman: "2026-12-09T15:28:45Z" }] };
  assert.deepEqual(v.ozet, { toplam: 19, calisan: 6, bekleyen: 2, sahibini_bekleyen: 2, dusen: 1, duraklatilan: 1, bos: 7, bilinmeyen: 0 });
  const g = A.gorunumModeli(v);
  assert.deepEqual(g.haplar.map((x) => [x.ad, x.n]), [["Çalışan", 6], ["Seni bekleyen", 2], ["Düşen", 1], ["Bekleyen", 2], ["Duraklatılan", 1], ["Boşta", 7]]);
  assert.deepEqual(g.uyarilar, [{ tur: "saglayici", metin: "OpenAI aboneliği: son koşu sınır hatası 18:28" }]);
  assert.deepEqual(g.gruplar.bekleyen.map((k) => k.key), ["derya", "gokhan"]);
  assert.deepEqual(g.gruplar.dusen.map((k) => k.key), ["sarp"]);
  assert.equal(g.gruplar.calisan.length, 6);
  assert.deepEqual(g.sayac, { calisan: 6, bekleyen: 2, toplam: 19 });
  assert.equal(A.sayacYazi(g.sayac), "Ofis: 6 çalışıyor, 2 seni bekliyor");
  assert.equal(g.kapali, false);
});

test("görünüm modeli: herkes boştayken yalnız Çalışan 0 ve Boşta; Engine bayat / kapalı", () => {
  const l = kisiler();
  const g = A.gorunumModeli({ kisiler: l, ozet: A.ozetSay(l), engine: { durum: "tamam" }, saglayici: [] });
  assert.deepEqual(g.haplar.map((x) => [x.d, x.n]), [["calisiyor", 0], ["bos", 19]]);
  assert.equal(A.sayacYazi(g.sayac), "Ofis: 0 çalışıyor");
  const bayat = A.gorunumModeli({ zaman: "2026-12-09T16:42:05Z", kisiler: l, engine: { durum: "bayat" } });
  assert.deepEqual(bayat.uyarilar, [{ tur: "bayat", metin: "Engine yanıt vermiyor · son bilgi 19:42" }]);
  assert.equal(bayat.sayac.toplam, 19, "özet yoksa kişilerden sayılır");
  const kapali = A.gorunumModeli({ kisiler: [], engine: { durum: "hata", metin: "Engine 502" } });
  assert.equal(kapali.kapali, true); assert.equal(kapali.engineMetin, "Engine 502");
  assert.deepEqual(A.gorunumModeli(null).haplar, [{ d: "calisiyor", ad: "Çalışan", n: 0 }], "veri yokken de çökmez");
});

test("olay uygulama: koşu başladı / bitti / düştü, soru, durum, yenile", () => {
  const K = harita(kisiler());
  let r = A.olayUygula(K, { id: 1, zaman: "2026-12-09T16:40:00Z", tur: "kosu_basladi", kisi: "eylul", gorev: "ABC-73", baslik: "Yanıt taslağı" });
  assert.equal(K.eylul.durum, "calisiyor"); assert.equal(K.eylul.is.gorev, "ABC-73"); assert.equal(K.eylul.is.basladi, "2026-12-09T16:40:00Z");
  assert.deepEqual([r.kisi, r.canlandir, r.yenile, r.duyuru], ["eylul", "basladi", false, null]);
  assert.deepEqual(r.satir, { zaman: "2026-12-09T16:40:00Z", kisi: "eylul", ad: "Eylul", metin: " başladı: ABC-73" });
  r = A.olayUygula(K, { tur: "kosu_basladi", kisi: "pelin", gorev: "sohbet", baslik: "Konsol sohbeti" });
  assert.equal(K.pelin.is.adim, "sahibiyle sohbet ediyor", "sohbet koşusunda içerik gösterilmez");
  r = A.olayUygula(K, { tur: "kosu_bitti", kisi: "eylul", gorev: "ABC-73", sonuc: "tamam" });
  assert.equal(K.eylul.durum, "bos"); assert.equal(K.eylul.is, null);
  assert.deepEqual([r.canlandir, r.bitti, r.satir.metin], ["bitti", "ABC-73", " bitirdi: ABC-73"]);
  r = A.olayUygula(K, { tur: "kosu_dustu", kisi: "sarp", gorev: "ABC-61", neden: "kullanım sınırı", neden_kodu: "sinir" });
  assert.equal(K.sarp.durum, "dustu"); assert.equal(K.sarp.rozet.dustu, true); assert.equal(K.sarp.is.adim, "koşu düştü · kullanım sınırı");
  assert.equal(r.duyuru, "Sarp koşusu düştü: ABC-61"); assert.equal(r.satir.metin, " koşusu düştü: ABC-61 (kullanım sınırı)");
  r = A.olayUygula(K, { tur: "soru", kisi: "gokhan", gorev: "ABC-67", soru: "Eski yedekler silinsin mi" });
  assert.equal(K.gokhan.durum, "sahibini_bekliyor"); assert.equal(K.gokhan.rozet.soru, 1); assert.equal(r.duyuru, "Gokhan sana soruyor: ABC-67");
  A.olayUygula(K, { tur: "kosu_basladi", kisi: "arda", gorev: "ABC-74" });
  A.olayUygula(K, { tur: "soru", kisi: "arda", gorev: "ABC-74", soru: "x" });
  assert.equal(K.arda.durum, "calisiyor", "çalışan ajan soru sorunca çalışmayı sürdürür, rozet artar"); assert.equal(K.arda.rozet.soru, 1);
  r = A.olayUygula(K, { tur: "durum", kisi: "feride", onceki: "bos", yeni: "duraklatildi" });
  assert.equal(K.feride.durum, "duraklatildi"); assert.equal(r.satir.metin, " → Duraklatıldı");
  assert.equal(A.olayUygula(K, { tur: "yenile" }).yenile, true);
  assert.equal(A.olayUygula(K, { tur: "kosu_basladi", kisi: "tanimsiz" }).yenile, true, "bilinmeyen kişi: anlık görüntü yeniden okunur");
  assert.equal(A.olayUygula(K, { tur: "yeni_bir_tur", kisi: "arda" }).yenile, true);
  assert.equal(A.olayUygula(K, null).canlandir, null);
  assert.deepEqual(A.ozetSay(Object.values(K)), { toplam: 19, calisan: 2, bekleyen: 0, sahibini_bekleyen: 1, dusen: 1, duraklatilan: 1, bos: 14, bilinmeyen: 0 });
});

test("imleç: ilerler; sifirla, boş imleç ve değişen ön ek anlık görüntüyü baştan okutur", () => {
  assert.deepEqual(A.imlecIsle("45900e77-1", { imlec: "45900e77-4", sifirla: false }), { imlec: "45900e77-4", sifirla: false });
  assert.deepEqual(A.imlecIsle("45900e77-4", { imlec: "45900e77-4" }), { imlec: "45900e77-4", sifirla: false });
  assert.deepEqual(A.imlecIsle("45900e77-4", { imlec: "45900e77-9", sifirla: true }), { imlec: "45900e77-9", sifirla: true });
  assert.deepEqual(A.imlecIsle("45900e77-4", { imlec: "0badc0de-1", sifirla: false }), { imlec: "0badc0de-1", sifirla: true }, "servis yeniden başlamış");
  assert.deepEqual(A.imlecIsle("45900e77-4", {}), { imlec: "", sifirla: true });
  assert.deepEqual(A.imlecIsle("", { imlec: "45900e77-1", sifirla: false }), { imlec: "45900e77-1", sifirla: false });
  assert.deepEqual(A.imlecIsle("x", null), { imlec: "", sifirla: true });
});

test("yoklama aralığı: 5 sn; art utku 3 hatada 15 sn, 6 hatada 30 sn", () => {
  assert.deepEqual([0, 2, 3, 5, 6, 40].map(A.yoklamaAraligi), [5000, 5000, 15000, 15000, 30000, 30000]);
});

test("sohbet: iletiler kimliğe göre birleşir, sıfırlamada yer değiştirir", () => {
  const a = [{ id: "m1", kimden: "sahip", metin: "bir" }, { id: "m2", kimden: "ajan", metin: "iki" }];
  const b = A.iletiBirlestir(a, [{ id: "m2", kimden: "ajan", metin: "iki (tam)" }, { id: "m3", kimden: "sahip", metin: "üç" }, null, { metin: "kimliksiz" }]);
  assert.deepEqual(b.map((m) => [m.id, m.metin]), [["m1", "bir"], ["m2", "iki (tam)"], ["m3", "üç"]]);
  assert.equal(a.length, 2, "girdi değişmez");
  assert.deepEqual(A.iletiBirlestir(a, [{ id: "m9", metin: "yeni" }], true).map((m) => m.id), ["m9"]);
  assert.deepEqual(A.iletiBirlestir(null, null), []);
});

test("sohbet uyarısı: Engine yok → kapalı; duraklatılmış ve günlük sınır dolu → ileti bekler", () => {
  const k = { ad: "Ceyda SOLMAZ", durum: "bos", bugun: { kosu: 12, sinir: 40 } };
  assert.equal(A.sohbetUyarisi(k, "tamam"), null);
  assert.deepEqual(A.sohbetUyarisi({ ...k, bugun: { kosu: 40, sinir: 40 } }, "tamam"), { tur: "uyari", kapali: false, metin: "Ceyda bugün 40/40 koşu yaptı; iletin yarın işlenir." });
  assert.equal(A.sohbetUyarisi({ ...k, durum: "duraklatildi" }, "tamam").metin, "Ceyda duraklatılmış; iletin o yeniden açılınca işlenir.");
  assert.equal(A.sohbetUyarisi(k, "hata").kapali, true);
  assert.equal(A.sohbetUyarisi(k, "bayat"), null, "bayat görüntüde sohbet açık kalır");
  assert.equal(A.sohbetUyarisi({ ad: "X", bugun: { kosu: 99, sinir: 0 } }, "tamam"), null, "sınırsız ajan");
});

test("sohbet hatası: hız sınırı metni geri verir; kapı, servis ve ajan hataları balonda kalır", () => {
  assert.deepEqual(A.sohbetHatasi({ kod: "hiz", neden: "Çok hızlı, biraz bekle." }, 429), { tur: "hiz", geriAl: true, metin: "Çok hızlı, biraz bekle." });
  assert.match(A.sohbetHatasi({ kod: "hiz", ayrinti: "ileti sınırı doldu: 5 dakikada en çok 20 ileti" }, 429).metin, /ileti sınırı doldu/);
  assert.deepEqual(A.sohbetHatasi({ neden: "yalnız konsoldan" }, 403), { tur: "kapi", geriAl: false, metin: "Sohbet yalnız sahibinin oturumuyla açılır (yalnız konsoldan)." });
  assert.equal(A.sohbetHatasi({ kod: "servis_yok", erisim: false, neden: "Ofis servisine ulaşılamıyor; birazdan yeniden denenir." }, 502).tur, "servis");
  assert.equal(A.sohbetHatasi({ neden: "Panele ulaşılamadı" }, 0).tur, "servis");
  assert.equal(A.sohbetHatasi({ kod: "ajan_yok", neden: "Bu ajan bulunamadı." }, 404).tur, "ajan");
  assert.deepEqual(A.sohbetHatasi({ kod: "gecersiz", neden: "metin 1–2000 karakter olmalı" }, 400), { tur: "diger", geriAl: false, metin: "metin 1–2000 karakter olmalı" });
});

test("adres çubuğu: #ofis ve alt yolları; başka pencerenin adresi değil", () => {
  assert.deepEqual(A.rotaCoz("#ofis"), { gorunum: null, ajan: null, sekme: "durum" });
  assert.deepEqual(A.rotaCoz("#ofis/sema"), { gorunum: "sema", ajan: null, sekme: "durum" });
  assert.deepEqual(A.rotaCoz("#ofis/liste"), { gorunum: "liste", ajan: null, sekme: "durum" });
  assert.deepEqual(A.rotaCoz("#ofis/ajan/ceyda"), { gorunum: null, ajan: "ceyda", sekme: "durum" });
  assert.deepEqual(A.rotaCoz("#ofis/ajan/ceyda/sohbet"), { gorunum: null, ajan: "ceyda", sekme: "sohbet" });
  for (const h of ["", "#onaylar", "#ofisx", "#ofis/ajan/", "#ofis/ajan/Ceyda", "#ofis/ajan/../x", "#ofis/3b"]) assert.equal(A.rotaCoz(h), null, h);
  assert.equal(A.rotaYaz({ gorunum: "ofis" }), "#ofis");
  assert.equal(A.rotaYaz({ gorunum: "sema" }), "#ofis/sema");
  assert.equal(A.rotaYaz({ gorunum: "sema", ajan: "ceyda", sekme: "sohbet" }), "#ofis/ajan/ceyda/sohbet");
  assert.deepEqual(A.rotaCoz(A.rotaYaz({ ajan: "gokhan", sekme: "durum" })), { gorunum: null, ajan: "gokhan", sekme: "durum" });
});

test("sayfa bağları: index.html modülü ve stili yükler; pencere yoklamayı yalnız açık ve görünürken yapar", () => {
  const html = readFileSync(new URL("../pi/panel/static/index.html", import.meta.url), "utf8");
  assert.match(html, /<script type="module" src="ofis\.js"><\/script>/);
  assert.match(html, /<link rel="stylesheet" href="\/ofis\.css">/);
  assert.ok(html.indexOf('src="onaylar.js"') < html.indexOf('src="ofis.js"'), "Ofis düğmesi Onaylar'dan sonra kurulur");
  const dom = KAYNAK.slice(j);
  assert.match(dom, /const etkin = \(\) => pencere\.open && !document\.hidden;/);
  assert.match(dom, /async function dongu\(\) \{[^}]*if \(!etkin\(\)\) return;/, "kapalı pencere / gizli sekme: akış yoklanmaz");
  assert.match(dom, /async function sohbetOku\(\) \{[\s\S]{0,200}G\.sekme !== 'sohbet' \|\| !etkin\(\)\) return;/, "sohbet yalnız sekmesi açıkken yoklanır");
  assert.doesNotMatch(dom.replace(/dugme\.innerHTML = '<svg[^']*';/, ""), /innerHTML|insertAdjacentHTML|outerHTML/, "veri HTML olarak basılmaz");
  assert.equal(/[^_]kaynak\s*:/.test(dom), false, "kaynak tarayıcıdan gönderilmez (panel kapıdan kurar)");
  const css = readFileSync(new URL("../pi/panel/static/ofis.css", import.meta.url), "utf8");
  for (const m of css.matchAll(/@keyframes [\w-]+\{([^@]*?\})\}/g)) assert.doesNotMatch(m[1], /(box-shadow|filter|width|height|top|left|margin|padding|fill)\s*:/, "canlandırma yalnız opacity / transform: " + m[0].slice(0, 40));
  assert.doesNotMatch(css, /transition:[^;}]*(box-shadow|filter|fill|width|height)/, "geçiş yalnız opacity / transform");
  assert.match(css, /prefers-reduced-motion:reduce/);
});

test("dikkat şeridi: seni bekleyen > düşen (aynı neden tek satır) > 45 dk takılı; yoksa boş", () => {
  assert.deepEqual(A.dikkatSatirlari(kisiler(), SIMDI), [], "herkes boştayken şerit yok");
  assert.deepEqual(A.dikkatSatirlari(null, SIMDI), []);
  const l = kisiler({ ...ORNEK_DURUM, utku: ["dustu", "ABC-75"], pelin: ["dustu", "ABC-76"], tolga: ["dustu", "ABC-77"], ruya: ["calisiyor", "ABC-78"] });
  const K = harita(l), dus = "koşu düştü · kullanım sınırı (OpenAI aboneliği)";
  for (const k of ["sarp", "utku", "pelin"]) K[k].is.adim = dus;
  K.tolga.is.adim = "koşu düştü";                     // nedensiz
  K.ruya.is.basladi = "2026-12-09T15:40:00Z";          // 62 dk
  K.ceyda.is.basladi = "2026-12-09T15:50:00Z";          // 52 dk
  K.arda.is.basladi = "2026-12-09T16:00:00Z";          // 42 dk: eşik altı
  const s = A.dikkatSatirlari(l, SIMDI);
  assert.deepEqual(s.map((x) => [x.tur, x.anahtarlar, x.metin]), [
    ["bekleyen", ["derya"], "Derya kararınızı bekliyor"], ["bekleyen", ["gokhan"], "Gokhan kararınızı bekliyor"],
    ["dusen", ["sarp", "utku", "pelin"], "3 ajanın koşusu düştü: kullanım sınırı (OpenAI aboneliği)"],
    ["dusen", ["tolga"], "Tolga koşusu düştü"], ["diger", [], "+2 uyarı daha"]]);
  assert.equal(s[0].ek, "ABC-69 · Başlık ABC-69"); assert.equal(s[2].ek, "Sarp, Utku, Pelin");
  const tam = A.dikkatSatirlari(l.filter((k) => k.key !== "derya" && k.key !== "gokhan"), SIMDI);
  assert.deepEqual(tam.map((x) => x.metin), ["3 ajanın koşusu düştü: kullanım sınırı (OpenAI aboneliği)", "Tolga koşusu düştü", "Ruya 1 sa 2 dk aynı işte", "Ceyda 52 dk aynı işte"]);
  assert.equal(tam[1].ek, "ABC-77 · Başlık ABC-77");
  assert.equal(A.dusmeNedeni({ is: { adim: "çalışıyor" } }), ""); assert.equal(A.dusmeNedeni({ is: null }), "");
  const sohbet = A.dikkatSatirlari([{ key: "pelin", ad: "Pelin", durum: "calisiyor", is: { gorev: "sohbet", baslik: "gizli", basladi: null, sure_sn: 3000 } }], SIMDI);
  assert.deepEqual(sohbet.map((x) => [x.metin, x.ek]), [["Pelin 50 dk aynı işte", "sohbet"]], "başlangıç yoksa servisin süresi; sohbet içeriği gösterilmez");
});

test("dikkat şeridi: ham İngilizce neden Türkçeleşir; yeniden atama iptali gri bilgi satırıdır, en sona gider", () => {
  const l = kisiler({ ...ORNEK_DURUM, utku: ["dustu", "ABC-75"], pelin: ["dustu", "ABC-76"], tolga: ["dustu", "ABC-77"] });
  const K = harita(l);
  K.sarp.is.adim = "koşu düştü · diğer: Cancelled before issue reassignment";
  K.utku.is.adim = "koşu düştü · diğer: Cancelled before issue reassignment";
  K.pelin.is.adim = "koşu düştü · diğer: Request timed out";
  K.tolga.is.adim = "koşu düştü · diğer: something odd happened";
  const s = A.dikkatSatirlari(l.filter((k) => k.key !== "derya" && k.key !== "gokhan"), SIMDI).filter((x) => x.tur !== "takili");
  assert.deepEqual(s.map((x) => [x.tur, x.anahtarlar, x.metin]), [
    ["dusen", ["pelin"], "Pelin koşusu düştü: zaman aşımı"], ["dusen", ["tolga"], "Tolga koşusu düştü: beklenmeyen hata"],
    ["bilgi", ["sarp", "utku"], "2 ajan: iş başka ajana devredildi"]]);
  assert.doesNotMatch(JSON.stringify(s), /diğer:|Cancelled|something/, "ham önek ve İngilizce metin görünmez");
  const tek = (adim) => A.dikkatSatirlari([{ key: "pelin", ad: "Pelin", durum: "dustu", is: { gorev: "ABC-1", adim } }], SIMDI)[0].metin;
  assert.equal(tek("koşu düştü · diğer: Unexpected provider response"), "Pelin koşusu düştü: sağlayıcı beklenmedik yanıt verdi", "bilinen İngilizce neden Türkçeleşir");
  assert.equal(tek("koşu düştü · diğer: I/O"), "Pelin koşusu düştü: beklenmeyen hata", "kısa İngilizce neden de ham geçmez");
  assert.equal(tek("koşu düştü · kullanım sınırı (OpenAI aboneliği)"), "Pelin koşusu düştü: kullanım sınırı (OpenAI aboneliği)", "Türkçe neden olduğu gibi");
});

test("başlık cümlesi: tek bekleyende ad, çokta sayı; bekleyen yoksa eski açıklama", () => {
  assert.equal(A.bekleyenCumlesi(1, ["Arda"]), "Arda bir kararınızı bekliyor");
  assert.equal(A.bekleyenCumlesi(3, ["Arda", "Derya", "Gokhan"]), "3 ajan kararınızı bekliyor");
  assert.equal(A.bekleyenCumlesi(1, []), "1 ajan kararınızı bekliyor", "ad bilinmiyorsa (pencere hiç açılmadı) sayı");
  assert.equal(A.bekleyenCumlesi(0, ["Arda"]), "");
  assert.equal(A.baslikYazi({ calisan: 6, bekleyen: 1 }, ["Arda"]), "Ofis: 6 çalışıyor. Arda bir kararınızı bekliyor");
  assert.equal(A.baslikYazi({ calisan: 2, bekleyen: 0 }, []), "Ofis: 2 çalışıyor");
  assert.equal(A.baslikYazi(null), "Ofis");
});

test("masa üstü kartı: ad, durum, iş, süre yalnız çalışanda, son cümle 140 karakter", () => {
  const K = harita(kisiler(ORNEK_DURUM));
  K.ceyda.is.adim = "x".repeat(200);
  const e = A.masaKarti(K.ceyda, SIMDI, "");
  assert.deepEqual([e.ad, e.durum, e.is, e.sure], ["Ceyda SOYAD", "Çalışıyor", "ABC-71 · Başlık ABC-71", "12 dk"]);
  assert.equal(e.son.length, 140); assert.ok(e.son.endsWith("…"));
  assert.deepEqual(A.masaKarti(K.gokhan, SIMDI, ""), { ad: "Gokhan SOYAD", durum: "Seni bekliyor", is: "ABC-67 · Başlık ABC-67", sure: "", son: "adım" });
  assert.deepEqual(A.masaKarti(K.nehir, SIMDI, "Nehir bitirdi: ABC-60"), { ad: "Nehir SOYAD", durum: "Boşta", is: "", sure: "", son: "Nehir bitirdi: ABC-60" }, "iş yoksa son olay");
  assert.equal(A.masaKarti({ key: "x", durum: "yeni" }, SIMDI, "").durum, "Bilinmiyor");
  assert.equal(A.kirp("  a \n b  ", 10), "a b");
});

test("masa üstü kartının yeri: üstte ortalı; üstte yer yoksa altta; ekran kenarında taşmaz", () => {
  const r = (left, top) => ({ left, top, width: 100, height: 88 });
  assert.deepEqual(A.ipucuYeri(r(400, 300), 200, 90, 1200, 800), { x: 350, y: 204, alt: false });
  assert.deepEqual(A.ipucuYeri(r(400, 40), 200, 90, 1200, 800), { x: 350, y: 134, alt: true });
  assert.deepEqual(A.ipucuYeri(r(0, 300), 200, 90, 390, 800).x, 8, "sol kenar");
  assert.deepEqual(A.ipucuYeri(r(330, 300), 200, 90, 390, 800).x, 182, "sağ kenar");
  assert.equal(A.ipucuYeri(r(100, 20), 200, 90, 390, 150).y, 52, "alt kenar");
});

test("masa durum ışığı ve kart: yalnız opacity / transform, değişkenli renk, tek satır kural", () => {
  const css = readFileSync(new URL("../pi/panel/static/ofis.css", import.meta.url), "utf8");
  const yeni = css.slice(css.indexOf("/* Proaktif uyarılar"));
  assert.ok(yeni.length > 100);
  assert.doesNotMatch(yeni, /#[0-9a-fA-F]{3,8}\b|rgba?\(|hsla?\(/, "sabit renk yok");
  for (const s of yeni.split("\n").slice(1).filter(Boolean)) assert.match(s, /\}$/, "tek satır: " + s.slice(0, 40));
  assert.match(css, /@keyframes of-isik\{/); assert.match(css, /@keyframes of-alarm\{/);
  const dom = KAYNAK.slice(j);
  assert.match(dom, /if \(I\.dokunulan !== key\) \{ ipucuGoster\(key\); I\.dokunulan = key; return; \}/, "dokunmatikte ilk dokunuş kartı gösterir");
  assert.match(dom, /if \(I\.key && I\.key !== key\) sahne\.masalar\.get\(I\.key\)\?\.m\.removeAttribute\('aria-describedby'\)/, "kart başka masaya geçince eski masanın açıklama bağı kalkar");
  assert.match(dom, /ipucuGizle\(\); kartiAc\(key, e\.currentTarget\);/, "tıklama kartı açar");
});
