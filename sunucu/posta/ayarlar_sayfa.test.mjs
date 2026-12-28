// ayarlar_sayfa.test.mjs — Ayarlar sayfasının saf bölümü (static/ayarlar.js AYAR-SAF): bölüm kaydı, adres çözme, arama, gezinti
// tuşları; kaydın index.html ile tutarlılığı (her ayar kendi bölümünde, eski pencerenin bütün ayarları bir bölüme bağlı) ve
// sayfa bağları (mcp.js gömülü, yedek rozeti doğru bölümü açar).
// Çalıştırma: node --test sunucu/posta/ayarlar_sayfa.test.mjs
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const KOK = new URL("../pi/panel/static/", import.meta.url);
const oku = (ad) => readFileSync(new URL(ad, KOK), "utf8");
const HTML = oku("index.html"), KAYNAK = oku("ayarlar.js");
const A = await import("../pi/panel/static/ayarlar.js");

const bolumHtml = (id) => {
  const m = new RegExp(`<section class="ay-bolum" id="ay-${id}" data-bolum="${id}"[\\s\\S]*?</section>`).exec(HTML);
  return m ? m[0] : "";
};
// Eski pencerenin (2026-12-10 öncesi) kullanıcıya görünen ayarları: [ad, denetim kimliği, yeni bölüm]
const ENVANTER = [
  ["Uygulama (yükle)", "aYukle", "genel"], ["Bildirimler", "aBildirim", "bildirimler"], ["Deneme bildirimi", "aBildirimDene", "bildirimler"],
  ["Sesli yanıt", "sesliYanit", "ses"], ["Mikrofon", "aMik", "ses"], ["Bas konuş", "aBasKonus", "ses"], ["Konuşma sonu beklemesi", "aBekleme", "ses"], ["Her zaman dinle", "aSurekli", "ses"],
  ["Uyandırma sözcüğü", "aUyan", "ses"], ["Ses işaretleri", "aIsaret", "ses"], ["Uyandırma sözcüğünü yerelde tanı", "aYerel", "ses"], ["Çift alkışla uyan", "aAlkis", "ses"],
  ["Alkış hassasiyeti", "aAlkisH", "ses"], ["Ses", "aSes", "ses"], ["Seslendirme modeli", "aTts", "ses"], ["Sohbet modeli", "aModel", "model"],
  ["Claude kullanımı", "aKullanim", "model"], ["API yedeği", "aYedek", "model"], ["API yedeği açık", "aYedekAcik", "model"], ["Günlük uyarı eşiği", "aYedekGunluk", "model"],
  ["Aylık tavan", "aYedekAylik", "model"], ["Kaydet", "aYedekKaydet", "model"], ["Şimdi aboneliğe dön", "aYedekDon", "model"], ["API yedeğini sına", "aYedekSina", "model"],
  ["Anahtarı yokla", "aYedekYokla", "model"], ["MCP sunucuları", "ayMcp", "baglantilar"], ["İzin modu", "aIzin", "izinler"], ["ElevenLabs kotası", "aKota", "ses"],
  ["Bu oturumda seslendirilen", "aOturum", "ses"], ["Sohbeti sıfırla", "sifirla", "genel"],
  ["Kurulum ekranı (kurulum.js)", "ayKurulum", "kurulum"],
];

test("bölüm kaydı: dokuz bölüm, tekil kimlikler, sayfada karşılığı var", () => {
  assert.deepEqual(A.BOLUMLER.map((b) => b.id), ["genel", "ses", "model", "izinler", "baglantilar", "bildirimler", "cihazlar", "kurulum", "hakkinda"]);
  assert.equal(A.VARSAYILAN_BOLUM, "genel");
  const hepsi = A.BOLUMLER.flatMap((b) => b.ayarlar);
  assert.equal(new Set(hepsi).size, hepsi.length, "bir ayar yalnız bir bölümde");
  for (const b of A.BOLUMLER) {
    assert.ok(b.ad && b.ozet && b.anahtar, b.id);
    const h = bolumHtml(b.id);
    assert.ok(h.length > 100, "index.html'de bölüm: " + b.id);
    assert.match(h, new RegExp(`<h3 id="ayb-${b.id}">`));
    for (const kimlik of b.ayarlar) assert.match(h, new RegExp(`id="${kimlik}"`), `${kimlik} → ${b.id}`);
    assert.equal(A.bolumBul(b.id), b);
  }
  assert.equal(A.bolumBul("yok"), null);
  const sirali = [...HTML.matchAll(/<section class="ay-bolum" id="ay-([a-z]+)"/g)].map((m) => m[1]);
  assert.deepEqual(sirali, A.BOLUMLER.map((b) => b.id), "sayfadaki bölüm sırası kayıtla aynı");
});

test("envanter: eski pencerenin her ayarı yeni sayfada bir bölümde ve erişilebilir", () => {
  for (const [ad, kimlik, bolum] of ENVANTER) {
    assert.equal(A.ayarinBolumu(kimlik), bolum, `${ad} (${kimlik})`);
    assert.equal(HTML.split(`id="${kimlik}"`).length - 1, 1, kimlik + " tek");
  }
  assert.equal(A.ayarinBolumu("yokBoyle"), null);
  assert.doesNotMatch(HTML, /id="aMcp"|id="mcpAc"/, "MCP artık ayrı pencereye götüren satır değil, gömülü");
});

test("adres: #ayarlar ve #ayarlar/<bölüm>", () => {
  assert.deepEqual(A.rotaCoz("#ayarlar"), { bolum: null });
  assert.deepEqual(A.rotaCoz("#ayarlar/"), { bolum: null });
  for (const b of A.BOLUMLER) {
    assert.deepEqual(A.rotaCoz("#ayarlar/" + b.id), { bolum: b.id });
    assert.equal(A.rotaYaz(b.id), "#ayarlar/" + b.id);
    assert.deepEqual(A.rotaCoz(A.rotaYaz(b.id)), { bolum: b.id });
  }
  assert.deepEqual(A.rotaCoz("#ayarlar/bilinmeyen"), { bolum: null }, "tanınmayan bölüm: sayfa yine açılır");
  for (const h of ["", "#", "#ayarlarx", "#ayar", "#onaylar", "#mcp", "#ayarlar/ses/x", "#ayarlar/<script>", null, undefined]) assert.equal(A.rotaCoz(h), null, String(h));
  assert.equal(A.rotaYaz(null), "#ayarlar");
  assert.equal(A.rotaYaz("yok"), "#ayarlar");
});

test("arama: düzleştirme, sözcüklerin hepsi, bölüm adı ve anahtar sözcükler", () => {
  assert.equal(A.duz("Çift ALKIŞLA uyan: İğne-Öğüt"), "cift alkisla uyan igne ogut");
  assert.equal(A.duz(null), "");
  const dizin = [
    { bolum: "ses", id: 0, metin: "Sesli yanıt Yazarak sorduğunda da yanıtı seslendir" }, { bolum: "ses", id: 1, metin: "Çift alkışla uyan" },
    { bolum: "ses", id: 2, metin: "Alkış hassasiyeti" }, { bolum: "model", id: 3, metin: "API yedeği Aylık tavan (dolar)" },
    { bolum: "baglantilar", id: 4, metin: "" }, { bolum: "genel", id: 5, metin: "Sohbeti sıfırla" }, { bolum: "yok", id: 6, metin: "alkış" },
  ];
  assert.deepEqual(A.araSonuc(dizin, "   "), { bos: true, satirlar: new Set(), bolumler: {}, toplam: 0 });
  let r = A.araSonuc(dizin, "ALKIS");
  assert.deepEqual([[...r.satirlar], r.bolumler, r.toplam], [[1, 2], { ses: 2 }, 2], "büyük harf ve ı/i farkı aranmaz; tanınmayan bölüm sayılmaz");
  r = A.araSonuc(dizin, "alkış hassas");
  assert.deepEqual([...r.satirlar], [2], "sözcüklerin hepsi geçmeli; önek yeter");
  r = A.araSonuc(dizin, "mcp");
  assert.deepEqual([[...r.satirlar], r.bolumler], [[4], { baglantilar: 1 }], "satırı eşleşmeyen bölümün anahtar sözcüğü bütün satırlarını getirir");
  r = A.araSonuc(dizin, "mikrofon");
  assert.deepEqual([[...r.satirlar].sort(), r.bolumler], [[0, 1, 2], { ses: 3 }], "bölüm anahtar sözcüğü: satırlar tek tek eşleşmiyorsa bölümün hepsi");
  r = A.araSonuc([], "televizyon");
  assert.deepEqual(r.bolumler, { cihazlar: 0 }, "satırı dizinde olmayan bölüm yine listelenir");
  r = A.araSonuc(dizin, "tavan");
  assert.deepEqual([[...r.satirlar], r.bolumler], [[3], { model: 1 }]);
  r = A.araSonuc(dizin, "zzzyok");
  assert.deepEqual([r.bos, r.toplam, Object.keys(r.bolumler).length], [false, 0, 0]);
  assert.deepEqual([...A.araSonuc(dizin, "anıt").satirlar], [], "sözcük ortası eşleşmez");
  assert.doesNotThrow(() => A.araSonuc(null, "x"));
});

test("gezinti tuşları: ok, baş, son; uçlarda sarar", () => {
  assert.equal(A.gezintiTusu("ArrowDown", 0, 9), 1);
  assert.equal(A.gezintiTusu("ArrowDown", 8, 9), 0);
  assert.equal(A.gezintiTusu("ArrowUp", 0, 9), 8);
  assert.equal(A.gezintiTusu("Home", 5, 9), 0);
  assert.equal(A.gezintiTusu("End", 2, 9), 8);
  for (const t of ["Enter", "a", "ArrowLeft", "Tab"]) assert.equal(A.gezintiTusu(t, 1, 9), -1, t);
  assert.equal(A.gezintiTusu("ArrowDown", 0, 0), -1);
});

test("saf bölüm tarayıcıya dokunmaz; sayfa bölümü veri metnini HTML olarak basmaz", () => {
  const i = KAYNAK.indexOf("// AYAR-SAF-BAS"), j = KAYNAK.indexOf("// AYAR-SAF-SON");
  assert.ok(i > 0 && j > i);
  assert.doesNotMatch(KAYNAK.slice(i, j), /\b(document|window|localStorage|fetch)\b/);
  const dom = KAYNAK.slice(j).replace(/svg\.innerHTML = SIMGE\[b\.id\] \|\| '';/, "");
  assert.doesNotMatch(dom, /innerHTML|insertAdjacentHTML|outerHTML|document\.write/, "yalnız sabit simge yolu innerHTML ile basılır");
  assert.doesNotMatch(KAYNAK, /^\s*import\s/m, "başka modül içe almaz");
});

test("sayfa bağları: klavye, derin bağlantı, telefon görünümü, gömülü MCP, yedek rozeti", () => {
  assert.match(HTML, /<nav class="ay-gezinti" id="ayGezinti" role="tablist" aria-orientation="vertical"/);
  assert.match(HTML, /<input type="search" id="ayAra"[^>]*aria-label="Ayarlarda ara"/);
  assert.match(HTML, /<h2 id="ayarBaslik" tabindex="-1" autofocus>/, "açılışta odak başlıkta (telefonda klavye açılmaz)");
  assert.match(HTML, /id="aySayfa" data-gorunum="bolum"/);
  assert.match(KAYNAK, /setAttribute\('role', 'tab'\)/);
  assert.match(KAYNAK, /window\.addEventListener\('hashchange'/);
  assert.match(KAYNAK, /sayfa\.dataset\.gorunum = telefon\(\) \? 'liste' : 'bolum'/, "telefonda önce bölüm listesi");
  assert.match(KAYNAK, /pencere\.addEventListener\('cancel'/, "Esc önce aramayı temizler");
  assert.match(KAYNAK, /asilOto\.dispatchEvent\(new Event\('change'/, "otomatik onay asıl anahtardan geçer (kapı konsol.js'te)");
  const css = oku("ayarlar.css");
  assert.match(css, /\.ay-bolum-ust\{position:sticky;top:0/, "bölüm başlığı kayarken yerinde kalır");
  assert.match(css, /\.ay-sayfa\[data-gorunum=liste\] \.ay-icerik\{display:none\}/);
  assert.match(css, /\.ay-sayfa\[data-hazir\] \.ay-bolum:not\(\[data-acik\]\)\{display:none\}/, "betik yüklenmezse bütün bölümler görünür kalır");
  const mcp = oku("mcp.js"), yedek = oku("yedek.js"), konsol = oku("konsol.js");
  assert.match(mcp, /document\.getElementById\('ayMcp'\)/);
  assert.match(mcp, /window\.maestroAyarlar\.ac\('baglantilar'\)/, "#mcp adresi Bağlantılar bölümünü açar");
  assert.doesNotMatch(mcp, /showModal\(\)[^\n]*pencere|h\('dialog'/, "MCP'nin ayrı penceresi yok");
  assert.match(yedek, /window\.maestroAyarlar\.ac\('model'\)/, "API yedeği rozeti kendi bölümünü açar");
  assert.match(konsol, /window\.addEventListener\('maestro-ayarlar'/, "ayarlar açılınca veriler tazelenir");
  for (const [bolum, hedef] of [["izinler", 'data-ay-git="#onaylar"'], ["cihazlar", 'data-ay-git="#ajanlar"'], ["cihazlar", 'href="/terminal/"'], ["cihazlar", 'href="#ayarlar/ses"']]) {
    assert.ok(bolumHtml(bolum).includes(hedef), `${bolum}: ${hedef}`);
  }
});

test("kurulu sürüm: alan varsa sade satır, yoksa satır gizli kalır", () => {
  assert.deepEqual(A.kuruluSurum({ surum: "0.7.24", commit: "adeaf66", tarih: "2026-12-18T21:14:00+03:00" }), { ad: "0.7.24", not: "commit adeaf66 · 18.12.2026" });
  assert.deepEqual(A.kuruluSurum({ surum: "0.7.24" }), { ad: "0.7.24", not: "" });
  for (const s of [null, undefined, {}, "0.7.24", { surum: null }, { surum: " " }, { commit: "adeaf66" }]) assert.equal(A.kuruluSurum(s), null);
  assert.match(bolumHtml("hakkinda"), /<div class="satir" id="aKuruluSatir" hidden>/, "satır başta gizli");
  assert.match(oku("ayarlar.css"), /#aKuruluSatir\[hidden\]\{display:none\}/, ".satir'ın display'i hidden'ı ezmez");
  assert.match(KAYNAK, /addEventListener\('maestro-durum'/, "alan /api/durum yanıtından gelir");
  assert.doesNotMatch(KAYNAK, /fetch\([^)]*saglik/, "/saglik tünelden 403 döner, okunmaz");
});
