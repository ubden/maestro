// ag_liste.test.mjs — "Cihaz ajanları" penceresi (ag.js, 2026-12-10 düzeni): LISTE-SAF bölümü (tür kestirimi, gruplama, süzme,
// sıra, adres çözme / yazma, Durum satırları) ve pencerenin yapısı: Ayarlar sayfasının iskeleti, açık adlandırma ("Cihaz
// ajanları" + Ofis bağlantısı) ve YETENEK ENVANTERİ (eski pencerede ne varsa yenisinde de var; kapılar ve uçlar aynı).
// LISTE-SAF, SURUM-SAF'a dayanır: ikisi birlikte ayrı bir kapsamda çalıştırılır.
// Çalıştırma: node --test sunucu/posta/ag_liste.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const AG = readFileSync(new URL("../pi/panel/static/ag.js", import.meta.url), "utf8");
const HTML = readFileSync(new URL("../pi/panel/static/index.html", import.meta.url), "utf8");
function bolum(bas, son) {
  const i = AG.indexOf(bas), j = AG.indexOf(son);
  assert.ok(i > 0 && j > i, `ag.js'te ${bas} / ${son} işaretleri bulunamadı`);
  const kod = AG.slice(AG.indexOf("\n", i) + 1, j);
  assert.doesNotMatch(kod, /\b(document|window|fetch|D\.|G\.|innerHTML|localStorage|location)\b/, "saf bölüm tarayıcıya ya da sayfa durumuna dokunmamalı");
  return kod;
}
const { TURLER, DURUM_SUZGEC, listeDuz, ajanTuru, ajanDurumu, ajanGruplari, ajanYolu, yolCoz, yolYaz, gecenSure, durumSatirlari } = new Function(`"use strict";
${bolum("// SURUM-SAF-BAS", "// SURUM-SAF-SON")}
${bolum("// LISTE-SAF-BAS", "// LISTE-SAF-SON")}
return { TURLER, DURUM_SUZGEC, listeDuz, ajanTuru, ajanDurumu, ajanGruplari, ajanYolu, yolCoz, yolYaz, gecenSure, durumSatirlari };`)();

let sira = 0;
const ajan = (ad, bilgi = {}, ek = {}) => ({ id: "aj_" + String(++sira).padStart(12, "0"), ad, durum: "etkin", cevrimici: true, surum: "0.7.21", bilgi, ...ek });
const WIN = { os: "windows", arch: "amd64", yetenekler: ["kabuk", "claude", "ekran", "kisayol", "wol"] };
const LNX = { os: "linux", arch: "amd64", yetenekler: ["kabuk", "dosya", "wol"] };
const PI = { os: "linux", arch: "arm64", yetenekler: ["kabuk", "claude", "dosya"] };
// gerçek bir listenin biçimi (adlar uydurma)
const anaPc = ajan("Ana PC", { ...WIN, host: "DENIZ-PC", kullanici: "deniz", kilitli: false }, { varsayilan: true });
const esPc = ajan("Büşra'nın PC (Eşim)", WIN, { cevrimici: false, son_gorulme: "2026-12-08T10:00:00Z" });
const piAjan = ajan("Maestro Linux Ajanı", PI);
const dokploy = ajan("Meltem Dokploy", LNX);
const sunucu1 = ajan("Server Bir (Poyraz)", WIN);
const vps = ajan("Atölye", LNX);
const tv = ajan("Salon TV ekranı", { os: "android", arch: "arm", android: {}, yetenekler: ["tv_ekran", "ses_cikis"] }, { surum: "tv-0.4.0" });
const sensei = ajan("SENSEI", { ...PI, yetenekler: ["kabuk", "masa_yerel"] });
const eski = ajan("Eski Laptop", WIN, { durum: "iptal", cevrimici: false });
const HEPSI = [anaPc, esPc, piAjan, dokploy, sunucu1, vps, tv, sensei, eski];

test("tür: bilgisayar / sunucu / diğer (ad, sistem, mimari ve yeteneklerden)", () => {
  assert.deepEqual(TURLER.map((t) => [t.ad, t.etiket]), [["bilgisayar", "Bilgisayarlar"], ["sunucu", "Sunucular"], ["diger", "Diğer"]]);
  assert.deepEqual(HEPSI.map((a) => [a.ad, ajanTuru(a)]), [["Ana PC", "bilgisayar"], ["Büşra'nın PC (Eşim)", "bilgisayar"], ["Maestro Linux Ajanı", "bilgisayar"],
    ["Meltem Dokploy", "sunucu"], ["Server Bir (Poyraz)", "sunucu"], ["Atölye", "sunucu"], ["Salon TV ekranı", "diger"], ["SENSEI", "diger"], ["Eski Laptop", "bilgisayar"]]);
  assert.equal(ajanTuru(ajan("Depo Sunucusu", PI)), "bilgisayar", "sözcük tam eşleşmeli: 'sunucusu' sunucu sayılmaz (ARM Linux → bilgisayar)");
  assert.equal(ajanTuru(ajan("Ofis sunucu", PI)), "sunucu");
  assert.equal(ajanTuru(ajan("srv2 ornek", WIN)), "sunucu");
  assert.equal(ajanTuru(ajan("Preserver", WIN)), "bilgisayar", "sözcük içinde geçen 'server' sayılmaz");
  assert.equal(ajanTuru(ajan("Mac", { os: "darwin" })), "bilgisayar");
  assert.equal(ajanTuru(ajan("Bilinmeyen", {})), "diger");
  assert.equal(ajanTuru(null), "diger");
  assert.deepEqual([ajanDurumu(anaPc), ajanDurumu(esPc), ajanDurumu(eski), ajanDurumu(null)], ["cevrimici", "cevrimdisi", "iptal", "iptal"]);
});

test("gruplar: sabit sıra, boş grup yok, iptal edilenler ayrı; sıra varsayılan → çevrimiçi → ad", () => {
  const v = ajanGruplari(HEPSI, {});
  assert.deepEqual(v.gruplar.map((g) => [g.ad, g.ajanlar.map((a) => a.ad)]), [
    ["bilgisayar", ["Ana PC", "Maestro Linux Ajanı", "Büşra'nın PC (Eşim)"]],
    ["sunucu", ["Atölye", "Meltem Dokploy", "Server Bir (Poyraz)"]],
    ["diger", ["Salon TV ekranı", "SENSEI"]]]);
  assert.deepEqual(v.iptal.map((a) => a.ad), ["Eski Laptop"]);
  assert.deepEqual(v.sayim, { hepsi: 8, cevrimici: 7, cevrimdisi: 1, tur: { bilgisayar: 3, sunucu: 3, diger: 2 } });
  assert.equal(v.gorunen, 8);
  assert.equal(v.suzuluyor, false);
  const bos = ajanGruplari(null, null);
  assert.deepEqual([bos.gruplar, bos.iptal, bos.gorunen, bos.sayim.hepsi], [[], [], 0, 0]);
  assert.equal(ajanGruplari([{ ad: "kimliksiz" }, null, 5], {}).gorunen, 0, "kimliği olmayan kayıt listeye girmez");
});

test("süzgeç: durum, tür ve arama birlikte; sayımlar süzgeçten önceki toplamdır", () => {
  assert.deepEqual(DURUM_SUZGEC.map((d) => d.ad), ["hepsi", "cevrimici", "cevrimdisi"]);
  const adlar = (s) => ajanGruplari(HEPSI, s).gruplar.flatMap((g) => g.ajanlar.map((a) => a.ad));
  assert.deepEqual(adlar({ durum: "cevrimdisi" }), ["Büşra'nın PC (Eşim)"]);
  assert.deepEqual(adlar({ tur: "sunucu" }), ["Atölye", "Meltem Dokploy", "Server Bir (Poyraz)"]);
  assert.deepEqual(adlar({ tur: "bilgisayar", durum: "cevrimici" }), ["Ana PC", "Maestro Linux Ajanı"]);
  assert.deepEqual(adlar({ ara: "busra" }), ["Büşra'nın PC (Eşim)"], "Türkçe harf ve noktalama aramayı bozmaz");
  assert.deepEqual(adlar({ ara: "BÜŞRA eşim" }), ["Büşra'nın PC (Eşim)"]);
  assert.deepEqual(adlar({ ara: "windows" }), ["Ana PC", "Büşra'nın PC (Eşim)", "Server Bir (Poyraz)"], "sistem adıyla");
  assert.deepEqual(adlar({ ara: "sunucu" }), ["Atölye", "Meltem Dokploy", "Server Bir (Poyraz)"], "tür adıyla");
  assert.deepEqual(adlar({ ara: "çevrimdışı" }), ["Büşra'nın PC (Eşim)"], "durum adıyla");
  assert.deepEqual(adlar({ ara: "deniz-pc" }), ["Ana PC"], "cihaz adıyla");
  assert.deepEqual(adlar({ ara: "varsay" }), ["Ana PC"], "önek eşleşmesi yeter");
  assert.deepEqual(adlar({ ara: "dok bir" }), [], "bütün sözcükler aynı ajanda geçmeli");
  assert.deepEqual(adlar({ ara: "yok-böyle-ajan" }), []);
  const v = ajanGruplari(HEPSI, { ara: "laptop", durum: "cevrimici" });
  assert.deepEqual([v.gorunen, v.iptal.map((a) => a.ad), v.suzuluyor, v.sayim.hepsi], [0, ["Eski Laptop"], true, 8], "iptal edilenler yalnız aramayla süzülür");
  assert.equal(ajanGruplari(HEPSI, { durum: "uydurma", tur: "uydurma" }).gorunen, 8, "tanınmayan süzgeç değeri 'hepsi' sayılır");
});

test("adres: #ajanlar/<ad> yazılır ve çözülür; eski kimlik adresi, bölümler, çakışma ve bilinmeyen ad", () => {
  assert.equal(listeDuz("  Büşra'nın PC (Eşim) "), "busra nin pc esim");
  assert.equal(ajanYolu(anaPc, HEPSI), "ana-pc");
  assert.equal(ajanYolu(esPc, HEPSI), "busra-nin-pc-esim");
  assert.equal(yolYaz({ ajan: anaPc.id }, HEPSI), "#ajanlar/ana-pc");
  assert.equal(yolYaz({ ajan: "aj_ffffffffffff" }, HEPSI), "#ajanlar/aj_ffffffffffff", "listede olmayan kimlik olduğu gibi");
  assert.deepEqual([yolYaz({ bolum: "genel" }, HEPSI), yolYaz({ bolum: "televizyonlar" }, HEPSI), yolYaz({ bolum: "rutinler" }, HEPSI), yolYaz({ bolum: "uydurma" }, HEPSI), yolYaz(null, HEPSI)],
    ["#ajanlar", "#ajanlar/televizyonlar", "#ajanlar/rutinler", "#ajanlar", "#ajanlar"]);
  for (const a of HEPSI) assert.deepEqual(yolCoz(yolYaz({ ajan: a.id }, HEPSI), HEPSI), { ajan: a.id }, a.ad + ": yazılan adres aynı ajana çözülür");
  assert.deepEqual(yolCoz("#ajanlar", HEPSI), { bolum: "genel" });
  assert.deepEqual(yolCoz("#ajanlar/", HEPSI), { bolum: "genel" });
  assert.deepEqual(yolCoz("#ajanlar/televizyonlar", HEPSI), { bolum: "televizyonlar" });
  assert.deepEqual(yolCoz("#ajanlar/rutinler", HEPSI), { bolum: "rutinler" });
  assert.deepEqual(yolCoz("#ajanlar/aj_0123456789ab", HEPSI), { ajan: "aj_0123456789ab" }, "eski kimlik adresi geçerli (liste gelmeden de)");
  assert.deepEqual(yolCoz("#ajanlar/ana-pc", []), { bolum: "genel", aranan: "ana-pc" }, "liste gelmeden ad çözülemez: aranan saklanır");
  assert.deepEqual(yolCoz("#ajanlar/olmayan", HEPSI), { bolum: "genel", aranan: "olmayan" });
  for (const baska of ["", "#ofis", "#ayarlar/cihazlar", "#ajanlarim", "#ajanlar/Ana PC", "#ajanlar/../x", "#ajanlar/a/b", "#terminal"]) assert.equal(yolCoz(baska, HEPSI), null, baska);
  // çakışma: aynı sade ada sahip iki ajan kimlikle yazılır; ayrılmış sözcük (televizyonlar) ad olarak kullanılmaz
  const a1 = ajan("Ofis PC", WIN), a2 = ajan("ofis  pc", WIN), a3 = ajan("Televizyonlar", WIN), l = [a1, a2, a3];
  assert.equal(ajanYolu(a1, l), a1.id);
  assert.equal(ajanYolu(a3, l), a3.id);
  assert.deepEqual(yolCoz("#ajanlar/ofis-pc", l), { bolum: "genel", aranan: "ofis-pc" }, "iki etkin ajan: belirsiz");
  assert.deepEqual(yolCoz("#ajanlar/televizyonlar", l), { bolum: "televizyonlar" });
  // etkin + iptal aynı adda: etkin olan açılır
  const e1 = ajan("Depo", WIN), e2 = ajan("Depo", WIN, { durum: "iptal", cevrimici: false });
  assert.deepEqual(yolCoz("#ajanlar/depo", [e1, e2]), { ajan: e1.id });
  assert.equal(ajanYolu(ajan("", WIN), HEPSI).startsWith("aj_"), true, "adsız ajan kimlikle");
});

test("geçen süre ve Durum satırları: yalnız bildirilen alanlar; çevrimdışı ve iptal ayrı okunur", () => {
  const simdi = Date.parse("2026-12-10T12:00:00Z");
  assert.deepEqual(["2026-12-10T11:59:40Z", "2026-12-10T11:50:00Z", "2026-12-10T09:00:00Z", "2026-12-08T12:00:00Z", "", "bozuk"].map((z) => gecenSure(z, simdi)),
    ["az önce", "10 dk önce", "3 sa önce", "2 gün önce", "", ""]);
  const yayinda = { var: true, surum: "0.7.21" };
  const s = Object.fromEntries(durumSatirlari(anaPc, yayinda, simdi).map((r) => [r.ad, r]));
  assert.deepEqual(Object.keys(s), ["Bağlantı", "Son görülme", "Sürüm", "Güncelleme", "Sistem", "Cihaz adı", "Kullanıcı", "Oturum", "Tür"]);
  assert.deepEqual([s["Bağlantı"].deger, s["Bağlantı"].sinif, s["Son görülme"].deger, s["Sürüm"].deger, s["Sürüm"].ek, s["Güncelleme"].deger, s["Güncelleme"].sinif],
    ["Çevrimiçi", "iyi", "şu an bağlı", "0.7.21", "yayında 0.7.21", "güncel", "iyi"]);
  assert.deepEqual([s["Sistem"].deger, s["Cihaz adı"].deger, s["Kullanıcı"].deger, s["Oturum"].deger, s["Tür"].deger, s["Tür"].ek],
    ["Windows · amd64", "DENIZ-PC", "deniz", "açık", "Bilgisayar", "varsayılan ajan"]);
  const c = Object.fromEntries(durumSatirlari(esPc, yayinda, simdi).map((r) => [r.ad, r]));
  assert.deepEqual([c["Bağlantı"].deger, c["Bağlantı"].sinif, c["Son görülme"].deger, c["Son görülme"].ek, "Oturum" in c, "Cihaz adı" in c],
    ["Çevrimdışı", "soluk", "2 gün önce", "2026-12-08 10:00:00 UTC", false, false]);
  assert.match(c["Güncelleme"].deger, /çevrimdışı/);
  const i = Object.fromEntries(durumSatirlari(eski, yayinda, simdi).map((r) => [r.ad, r]));
  assert.deepEqual([i["Bağlantı"].deger, i["Bağlantı"].sinif, i["Son görülme"].deger], ["İptal edildi", "kotu", "hiç bağlanmadı"]);
  const t = Object.fromEntries(durumSatirlari(tv, yayinda, simdi).map((r) => [r.ad, r]));
  assert.deepEqual([t["Sürüm"].ek, t["Sistem"].deger, t["Tür"].deger], ["", "Android · arm", "Diğer cihaz"], "ayrı sürümlü uç yayındaki sürümle karşılaştırılmaz");
  assert.equal(durumSatirlari(anaPc, yayinda, simdi).some((r) => /gecikme/i.test(r.ad)), false, "merkez gecikme bildirmez: satır uydurulmaz");
  assert.deepEqual(durumSatirlari(null, yayinda, simdi), []);
});

test("pencere: Ayarlar sayfasının iskeleti, açık adlandırma, Ofis bağlantısı, adres ve klavye", () => {
  assert.match(AG, /el\('dialog', 'ayarlar ay-pencere ag-pencere'\)/, "Ayarlar sayfasıyla aynı pencere sınıfı (tam pencere)");
  for (const sinif of ["ay-sayfa ag-sayfa", "'ay-ust'", "ay-geri", "ay-ara-kutu", "ay-gezinti ag-gezinti", "ay-icerik ag-icerik", "'ay-govde'"]) assert.ok(AG.includes(sinif), sinif);
  assert.match(AG, /el\('span', 'ag-baslik-yazi', 'Cihaz ajanları'\)/, "pencere başlığı");
  assert.match(AG, /el\('span', 'ag-yazi', 'Ajanlar'\)/, "başlık düğmesinin yazısı kısa kalır");
  assert.match(AG, /'Cihaz ajanları: \$\{n\} \/ \$\{toplam\} çevrimiçi`|`Cihaz ajanları: \$\{n\} \/ \$\{toplam\} çevrimiçi`/, "düğmenin ipucu / erişilebilir adı");
  assert.ok(AG.includes("Engine ekibi için Ofis\\'i aç"), "Ofis bağlantısının yazısı");
  assert.equal((AG.match(/\.href = '#ofis'/g) || []).length, 3, "üç yerde: başlık, liste altı, genel bakış");
  assert.match(AG, /window\.addEventListener\('hashchange', \(\) => \{ const r = yolCoz\(location\.hash, D\.ajanlar\); if \(r\) ac\(r\); \}\)/, "#ajanlar bağlantısı pencere açıkken / sonradan da çalışır");
  assert.match(AG, /history\.replaceState\(null, '', location\.pathname \+ location\.search \+ y\)/, "seçim adres çubuğuna yazılır");
  for (const tus of ["ArrowDown", "ArrowUp", "'Home'", "'End'"]) assert.ok(AG.includes(tus), "liste klavyesi: " + tus);
  assert.match(AG, /e\.key === '\/' && !yazilir/, "'/' aramaya gider");
  assert.match(AG, /pencere\.addEventListener\('cancel'/, "Esc: önce arama, telefonda listeye dönüş");
  assert.match(AG, /@media \(max-width:760px\)/, "telefon düzeni");
  assert.ok(HTML.includes('<link rel="stylesheet" href="/ayarlar.css">'), "iskeletin stili sayfada");
  assert.ok(HTML.includes('data-ay-git="#ajanlar"'), "Ayarlar → Cihazlar bağlantısı durur");
});

// Eski pencerenin (2026-12-01 düzeni) yapabildiği her şey → yeni penceredeki yeri. Uçlar ve kapıları panel.py'dedir (değişmedi);
// burada sayfanın o ucu hâlâ çağırdığı ve durumu değiştiren her isteğin sahip kapısı başlığını (YAZ: X-Maestro-Posta) taşıdığı sınanır.
const ENVANTER = [
  ["Ajan listesi ve durumu", "/api/ag/ajanlar", "GET"], ["Canlı liste ve olaylar (WebSocket)", "maestro-ag", "olay"],
  ["Ajan ekle: eşleştirme kodu", "/api/ag/kod", "POST"], ["Varsayılan ajan", "/api/ag/varsayilan", "POST"], ["Yeniden adlandır", "/api/ag/ad", "POST"],
  ["Kimliği iptal et (yazılı onay)", "/api/ag/iptal", "POST"], ["Kaldır ve iptal et (yazılı onay; 2026-12-11)", "/api/ag/kaldir", "POST"],["İzinler: konuşma / dinleme / el", "/api/ag/izin", "POST"], ["Uyandır (Wake-on-LAN, akışlı çıktı)", "/api/ag/uyandir", "POST"],
  ["Kısayollar (kilitle, ekran görüntüsü, ses …)", "/api/ag/kisayol", "POST"], ["Alkış hassasiyeti ve mikrofonu", "/api/masa/ayar", "POST"],
  ["Televizyon listesi", "/api/ag/tv", "GET"], ["Televizyon kumandası", "/api/ag/tv", "POST"], ["Televizyon tara", "/api/ag/tv/bul", "POST"],
  ["Televizyon ekle", "/api/ag/tv/ekle", "POST"], ["Televizyon kaydını sil", "/api/ag/tv/sil", "POST"],
  ["Rutin listesi", "/api/rutinler", "GET"], ["Rutin çalıştır", "/api/rutin/calistir", "POST"],
];
test("yetenek envanteri: eski pencerenin bütün uçları ve işlemleri yenisinde de var; yazma istekleri sahip kapısından", () => {
  for (const [ad, yol] of ENVANTER) assert.ok(AG.includes("'" + yol + "'"), ad + " → " + yol);
  assert.match(AG, /const YAZ = \{ 'Content-Type': 'application\/json', 'X-Maestro-Posta': '1' \};/, "sahip kapısının başlığı");
  // her POST ya istek(yol, govde) (govde varsa YAZ başlığı) ya tvPost ya da doğrudan headers: YAZ ile gider
  const postlar = [...AG.matchAll(/fetch\(([^)]*?)\{ method: 'POST'[^}]*\}/g)].map((m) => m[0]);
  assert.ok(postlar.length >= 5, "doğrudan POST'lar bulundu");
  for (const p of postlar) assert.match(p, /headers: YAZ/, p.slice(0, 80));
  assert.match(AG, /method: govde \? 'POST' : 'GET'[^\n]*headers: govde \? YAZ : \{\}/, "istek(): gövdeli çağrı YAZ başlığıyla");
  // ayrıntı bölümleri ve tek tek denetimler
  for (const b of ["bolum('Durum')", "bolum('Eylemler', 'ag-eylem')", "bolum('Ayarlar ve izinler')", "bolum('Yetenekler')", "bolum('Cihaz')", "bolum('Televizyonlar')",
    "bolum('Son işler ve olaylar')", "bolum('Tehlikeli bölge', 'ag-tehlike')"]) assert.ok(AG.includes(b), "ayrıntı bölümü: " + b);
  for (const d of ["'Varsayılan yap'", "'Uyandır'", "'Yeniden adlandır'", "'Kimliği iptal et'", "'Maestro\\'ya yaz'", "'Ajan ekle'", "'Yenile'", "'Kod üret'", "'Kodu kopyala'",
    "'Televizyon ekle'", "'Tara'", "'Kaydı sil'", "'Çalıştır'", "'Kumanda'", "'Alkış hassasiyeti'", "'Alkış mikrofonu'", "'Durdurma kodu'", "'Yeni kod'"]) assert.ok(AG.includes(d), "denetim: " + d);
  assert.match(AG, /k\.kok\.append\(bas, k\.halNot, k\.durumB, k\.eylemB, k\.izinB, k\.yetenekB, k\.cihazB, k\.tvB, k\.olayB, k\.tehlikeB\)/, "ayrıntının bölüm sırası");
  // bilerek OLMAYANLAR aynen yok: komut, Claude görevi, dosya aktarımı (Maestro'dan, onay kartıyla)
  for (const yok of ["/api/ag/calistir", "/api/ag/komut", "/api/ag/dosya", "/api/ag/claude", "/api/ag/gorev", "/api/ag/durdurma"]) assert.equal(AG.includes(yok), false, "pencerede yok: " + yok);
  assert.ok(AG.includes("Komut, Claude görevi ve dosya aktarımı bu pencerede yoktur."), "sınır açıkça yazılı");
  // kapı kuralları sayfada da duruyor: iptal onayı ad yazılarak, eşleştirme kodu pencereyle silinir, merkez yokken işlemler kapalı
  assert.match(AG, /adDuzle\(k\.onayGirdi\.value\) !== adDuzle\(a\.ad\)/, "iptal: ajanın adı yazılmadan düğme kapalı");
  assert.match(AG, /pencere\.addEventListener\('close', ekleKapat\)/, "eşleştirme kodu pencere kapanınca silinir");
  assert.match(AG, /d\.disabled = k\.mesgul \|\| yok; d\.title = yok \? 'Merkez yanıt vermiyor'/, "merkez yokken işlemler kapalı");
  assert.match(AG, /if \(!a \|\| a\.durum === 'iptal' \|\| a\.cevrimici !== true \|\| !y\.includes\('kisayol'\)\) return \[\];/, "kısayollar yalnız çevrimiçi ve yetenekli ajanda");
});

test("boş, hata ve çevrimdışı durumları yazılı", () => {
  for (const m of ["Ajan listesi yükleniyor…", "Ajan listesi alınamadı: merkez yanıt vermiyor.", "Kayıtlı ajan yok. Genel bakıştaki “Ajan ekle” ile bir cihaz bağlayın.", "Bu süzgece uyan ajan yok.",
    "'Süzgeci temizle'", "Cihaz çevrimdışı. ", "Kimlik iptal edildi. ", "adında ajan bulunamadı", "Merkez yanıt vermiyor.", "Kayıtlı rutin yok.", "Televizyon listesi alınamadı"]) assert.ok(AG.includes(m), m);
});
