// masa_sayfa.test.mjs — masa kipinin (Aşama 7.4) sayfadaki saf işlevleri, Python'la (sunucu/pi/panel/masa.py) ORTAK örneklerle.
// konsol.js tarayıcı modülüdür (DOM'a dokunur); işlevler "MASA-SAF-BAS" ile "MASA-SAF-SON" işaretleri arasından alınıp
// ayrı bir kapsamda çalıştırılır (o bölüm DOM'a ve dış değişkene dokunmaz).
// Çalıştırma: node --test sunucu/posta/masa_sayfa.test.mjs   (test_masa.py, node varsa bunu da koşar)
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const KONSOL = readFileSync(new URL("../pi/panel/static/konsol.js", import.meta.url), "utf8");
const ORNEK = JSON.parse(readFileSync(new URL("./masa_ornekleri.json", import.meta.url), "utf8"));

function safBolum() {
  const bas = KONSOL.indexOf("// MASA-SAF-BAS"), son = KONSOL.indexOf("// MASA-SAF-SON");
  assert.ok(bas > 0 && son > bas, "konsol.js'te MASA-SAF işaretleri bulunamadı");
  const kod = KONSOL.slice(KONSOL.indexOf("\n", bas) + 1, son);
  assert.doesNotMatch(kod, /\b(document|window|ws|SES|MASA_D|fetch)\b/, "saf bölüm tarayıcıya ya da sayfa durumuna dokunmamalı");
  return new Function(`"use strict";\n${kod}\nreturn { sozDuzle, sozEslesir, yankiVar, komutDuzle, komutEslesir, komutBul, mikEslestir };`)();
}
const { sozDuzle, sozEslesir, yankiVar, komutDuzle, komutEslesir, komutBul, mikEslestir } = safBolum();

test("düzleme: Python ile aynı sonuç (ortak örnekler)", () => {
  for (const [girdi, beklenen] of ORNEK.duzle) assert.equal(sozDuzle(girdi), beklenen, JSON.stringify(girdi));
});

test("onay sözlüğü: kabul ve ret örnekleri", () => {
  for (const s of ORNEK.kabul) assert.equal(sozEslesir(s, ORNEK.sozluk), true, s);
  for (const s of ORNEK.ret) assert.equal(sozEslesir(s, ORNEK.sozluk), false, s);
  assert.equal(sozEslesir("onaylamıyorum", ORNEK.sozluk), false, "olumsuz ek");
  assert.equal(sozEslesir("onayla lütfen", ORNEK.sozluk), false, "fazla sözcük");
  assert.equal(sozEslesir("onayla", []), false);
  assert.equal(sozEslesir("", [""]), false);
});

test("posta sözlüğü: kabul ve ret örnekleri (Python ile ortak)", () => {
  const o = ORNEK.posta;
  for (const s of o.kabul) assert.equal(sozEslesir(s, o.sozluk), true, s);
  for (const s of o.ret) assert.equal(sozEslesir(s, o.sozluk), false, s);
});

test("posta kartı: metin yalnız textContent ile, HTML yok; Onayla sunucunun beklemesiyle", () => {
  const bas = KONSOL.indexOf("function masaPostaAlanlari"), son = KONSOL.indexOf("function masaKartBitir");
  assert.ok(bas > 0 && son > bas, "masa posta kartı işlevleri bulunamadı");
  const kod = KONSOL.slice(bas, son);
  assert.doesNotMatch(kod, /innerHTML|outerHTML|insertAdjacentHTML|srcdoc|document\.write/, "posta içeriği HTML olarak yazılmamalı");
  assert.match(kod, /textContent = govde/, "gövde parçası textContent ile");
  assert.match(kod, /o\.masa\.bekle_ms/, "Onayla sunucunun bekle_ms'i kadar kapalı");
  assert.match(kod, /e\.isTrusted/, "yalnız gerçek tıklama");
});

test("yankı: Python ile aynı sonuç (ortak örnekler)", () => {
  for (const o of ORNEK.yanki) assert.equal(yankiVar(o.bas, o.bit, o.araliklar, ORNEK.kuyruk), o.sonuc, o.not);
});

test("yerel sözler (Aşama 8.3): düzleme, kabul ve ret Python ile aynı (ortak örnekler)", () => {
  const o = ORNEK.komut;
  for (const [girdi, beklenen] of o.duzle) assert.equal(komutDuzle(girdi), beklenen, JSON.stringify(girdi));
  for (const [soz, ad] of o.kabul) assert.equal(komutBul(soz, o.sozler), ad, soz);
  for (const soz of o.ret) assert.equal(komutBul(soz, o.sozler), null, soz);
  for (const soz of o.kapat_kabul) assert.equal(komutEslesir(soz, o.kapat_sozluk), true, soz);
  for (const soz of o.kapat_ret) assert.equal(komutEslesir(soz, o.kapat_sozluk), false, soz);
  assert.equal(komutBul("bilgisayarı bırak", {}), null, "masa_durum gelmeden yerel söz yok");
  assert.equal(komutBul("bilgisayarı bırak", undefined), null);
});

test("yerel sözlerin listesi sayfada YOK (tek kaynak masa.py); masa kipi akışı", () => {
  // DUR_SOZ, Maestro konuşurken sözünü kesen eski (7.4) listedir; "dur" orada geçer, yerel söz listesi değildir.
  // Durdur düğmesinin kimliği ve WebSocket ileti türü ($('dur'), {t: 'dur'}, case 'dur'; 2026-12-14) söz listesi değildir.
  const durSozsuz = KONSOL.replace(/const DUR_SOZ = \[[^\]]*\];/, "").replace(/\$\('dur'\)|t: 'dur'|case 'dur'/g, "");
  assert.notEqual(durSozsuz, KONSOL, "DUR_SOZ bulunamadı");
  for (const x of Object.values(ORNEK.komut.sozler).flat()) assert.ok(!durSozsuz.includes(`'${x}'`), "sayfada söz listesi olmamalı: " + x);
  assert.match(KONSOL, /komut: \{\}/, "MASA_D.komut boş başlar, masa_durum.komut_sozleri doldurur");
  assert.match(KONSOL, /o\.komut_sozleri/);
  const soz = KONSOL.slice(KONSOL.indexOf("function masaSoz("), KONSOL.indexOf("function masaKartNot"));
  assert.ok(soz.indexOf("komutBul(") >= 0 && soz.indexOf("komutBul(") < soz.indexOf("onay_yanit"), "yerel söz onaydan önce denetlenir");
  assert.match(soz, /yankiVar\(SES\.sozBas/, "Maestro'nun sesiyle örtüşen yerel söz yok sayılır");
  const birak = KONSOL.slice(KONSOL.indexOf("function masaBirak("), KONSOL.indexOf("function masaKameraIste("));
  assert.match(birak, /konusmaKapat\(\)/, "bırakınca mikrofon hemen kapanır");
  assert.match(birak, /masaKameraIste\(false/, "bırakınca kamera da kapanır");
  assert.match(birak, /t: 'masa_soyle', kod: 'veda'/, "veda sabit cümle olarak istenir");
  assert.match(birak, /MASA_VEDA_EN_COK_MS/, "veda en çok belli bir süre bekler");
  assert.match(KONSOL, /t === 'masa_birak'\) masaBirak/, "ajanın ikinci çift alkışı vedayı başlatır");
  assert.match(KONSOL, /masaHost\('masa_yetenek', \{ birak: true/, "sayfa vedalı kapanışı bildiğini ajana söyler");
  const ob = KONSOL.indexOf("function masaOlay("), olayBas = KONSOL.slice(ob, KONSOL.indexOf("switch (o.t)", ob));
  assert.match(olayBas, /if \(MASA_D\.birak \|\| MASA_D\.kapandi\)/, "kapanırken yanıt ve kart olayları gösterilmez");
  assert.match(olayBas, /o\.kod === 'veda'\) \{ MASA_D\.birak\.ses = true; return false; \}/, "kapanırken yalnız veda sesi çalar");
  assert.match(KONSOL, /MASA_D\.birak && MASA_D\.birak\.ses\) \{ MASA_D\.birak\.bitir\(\)/, "veda sesi bitince kapanır");
  const veda = Number(KONSOL.match(/MASA_VEDA_EN_COK_MS = (\d+)/)[1]);
  assert.ok(veda > 0 && veda < 10000, "sayfanın veda süresi ajanın VedaBekleme'sinden (10 sn) kısa olmalı");
});

test("kamera ile el kontrolü (Aşama 8.3, kurulu ürün): 'dur' yalnız kamera açıkken yerel, açılış yanıtları", () => {
  const soz = KONSOL.slice(KONSOL.indexOf("function masaSoz("), KONSOL.indexOf("function masaKartNot"));
  assert.match(soz, /k === 'el_dur' && !MASA_D\.kamera\) k = null/, "kamera kapalıyken 'dur' Maestro'ya gider (eski davranış)");
  assert.match(soz, /k !== 'el_dur' && yankiVar\(/, "durdurmak yankı denetimine takılmaz");
  const el = KONSOL.slice(KONSOL.indexOf("function masaElDur("), KONSOL.indexOf("function masaKomut("));
  assert.match(el, /masaHost\('masa_el', \{ dur: true/, "'dur' ajana masa_el olarak gider");
  assert.match(KONSOL, /komutEslesir\(t, MASA_D\.komut\.el_dur\)\) masaElDur/, "Maestro konuşurken söylenen 'dur' de el kontrolünü durdurur");
  const durum = KONSOL.slice(KONSOL.indexOf("function masaKameraDurum("), KONSOL.indexOf("function masaElDur("));
  assert.match(durum, /d === 'aciliyor' \|\| d === 'hazirlaniyor'/, "açılış sürerken 2 sn'lik 'yok' süresi biter, işaret yanmaz");
  assert.match(durum, /kod: 'kamera_hazirlaniyor'/, "dosyalar indirilirken sabit cümle");
  assert.match(durum, /izin_yok: 'kamera_izin_yok'/, "el izni merkezden kapalıyken (2026-12-01) sabit cümle");
  assert.match(durum, /d === 'izin_yok'\) masaDurumYaz\(/, "el izni kapalıyken durum yazısı");
  assert.match(KONSOL, /MASA_D\.kamera \? Math\.max\(MASA_D\.sessizlikSn, MASA_KAMERA_SESSIZLIK_SN\)/, "kamera açıkken sessizlik süresi uzar");
  assert.equal(komutBul("dur", ORNEK.komut.sozler), "el_dur");
  assert.equal(komutBul("Maestro, el kontrolünü durdur.", ORNEK.komut.sozler), "el_dur");
});

test("sayfanın varsayılan sözlükleri ve kuyruk sunucuyla aynı", () => {
  const onay = KONSOL.match(/onay: \[([^\]]*)\]/), kuyruk = KONSOL.match(/MASA_KUYRUK_MS = (\d+)/);
  assert.ok(onay && kuyruk, "MASA_D.onay ya da MASA_KUYRUK_MS bulunamadı");
  assert.deepEqual(onay[1].split(",").map((x) => x.trim().replace(/^'|'$/g, "")), ORNEK.sozluk);
  assert.equal(Number(kuyruk[1]), ORNEK.kuyruk);
});

// 2026-12-01: Maestro konuşurken "Maestro" geçen söz sözünü keser, ama söz Maestro'nun kendi yanıtının yankısıysa kesmez.
function sozKesme() {
  const al = (bas, son) => { const i = KONSOL.indexOf(bas); assert.ok(i >= 0, bas + " bulunamadı"); return KONSOL.slice(i, KONSOL.indexOf(son, i) + son.length); };
  const kod = [al("const sade = ", "\n"), al("const DUR_SOZ = ", "\n"), al("const DUR_OBEK = ", "\n"), al("function adSozcugu(", "\n"),
    al("function yanitMetni(", "\n"), al("function durIfadesi(", "\n}\n"), al("function yanki(", "\n}\n")].join("\n");
  return new Function("SES", `"use strict";\n${kod}\nreturn { durIfadesi };`);
}
test("söz kesme: adıyla seslenmek keser, kendi yanıtının yankısı kesmez", () => {
  const yap = sozKesme();
  const SES = { yanit: "Hemen bakıyorum patron. Üç dosya var.", soylenen: "" };
  const { durIfadesi } = yap(SES);
  assert.equal(durIfadesi("Maestro dur"), true, "yanıtta ad geçmiyor: keser");
  assert.equal(durIfadesi("dur"), true);
  assert.equal(durIfadesi("bakıyorum patron"), false, "durdurma sözü değil");
  SES.yanit = "Maestro olarak söyleyeyim, üç dosya var ve hepsi güncel.";
  assert.equal(durIfadesi("Maestro olarak söyleyeyim üç dosya var"), false, "yanıtın kendisi (yankı): kesmez");
  assert.equal(durIfadesi("Maestro sus"), true, "yanıtta ad geçse de yeni söz keser");
  assert.equal(durIfadesi("Maestro, bir dakika"), true);
});

// Bindirme (2026-12-01): kamera açıkken el işaretiyle (başparmak aşağı/yukarı) masa penceresinin mikrofonu. Kapalıyken STT'ye
// ses gitmez, çift alkış dinleyicisi (ajan) sürer; kamera kapanınca mikrofon geri açılır; "her zaman dinle" yeniden açmaz.
function masaMikKur() {
  const i = KONSOL.indexOf("function masaMik("), j = KONSOL.indexOf("function masaTts(");
  assert.ok(i > 0 && j > i, "masaMik bulunamadı");
  const kod = KONSOL.slice(i, j);
  return (ortam) => new Function("o", `"use strict"; let masaMikEl = false; const SES = {}; const { MASA_D, konusmaKapat, konusmaAc, masaDurumYaz, masaYolla, masaIsaret, masaEtkinlik, sesAcik } = o; const ucBirak = o.ucBirak || (() => {});\n${kod}\nreturn { masaMik, el: () => masaMikEl };`)(ortam);
}
test("el işaretiyle mikrofon: kapat, aç, yinelenen istek yok sayılır, kapanırken hiçbir şey; panele masa_mik", () => {
  const kur = masaMikKur();
  const iz = [], o = { MASA_D: { kapandi: false, birak: null, kamera: true }, acik: true };
  Object.assign(o, {
    konusmaKapat: () => { o.acik = false; iz.push("kapat"); }, konusmaAc: () => { o.acik = true; iz.push("ac"); return Promise.resolve(); },
    masaDurumYaz: (t) => iz.push("durum:" + t), masaYolla: (m) => { iz.push("panel:" + JSON.stringify(m)); return true; },
    masaIsaret: () => {}, masaEtkinlik: () => {}, sesAcik: () => o.acik,
  });
  o.ucBirak = (n) => iz.push("uc_birak:" + n);       // etkin uç (2026-12-02 gece): el ile kapatmak dinlemeyi bırakır
  const m = kur(o);
  m.masaMik(false, "el");
  assert.equal(m.el(), true); assert.equal(o.acik, false);
  assert.ok(iz.indexOf("uc_birak:el") >= 0 && iz.indexOf("uc_birak:el") < iz.indexOf("kapat"), "önce bırakır, sonra kapatır");
  assert.ok(iz.includes("durum:MİK KAPALI (el) · alkış dinleniyor"), iz.join("|"));
  assert.ok(iz.includes('panel:{"t":"masa_mik","acik":false,"neden":"el"}'));
  const n = iz.length; m.masaMik(false, "el"); assert.equal(iz.length, n, "zaten kapalı: tekrar yok");
  m.masaMik(true, "el"); assert.equal(m.el(), false); assert.equal(o.acik, true);
  assert.ok(iz.includes('panel:{"t":"masa_mik","acik":true,"neden":"el"}'));
  o.MASA_D.kapandi = true; const k = iz.length; m.masaMik(false, "el"); assert.equal(iz.length, k, "kapanırken işlem yok");
});
test("el işaretiyle mikrofon: kamera kapanınca geri açılır; 'her zaman dinle' el ile kapalıyken açmaz; ajan iletileri bağlı", () => {
  const durum = KONSOL.slice(KONSOL.indexOf("function masaKameraDurum("), KONSOL.indexOf("function masaElDur("));
  assert.match(durum, /!MASA_D\.kamera && masaMikEl\) masaMik\(true/, "kamera kapanınca mikrofon geri açılmalı");
  assert.match(KONSOL, /const surekliIstiyor = \(\) => [^\n]*&& !masaMikEl;/, "her zaman dinle el ile kapalı mikrofonu açmamalı");
  assert.match(KONSOL, /t === 'masa_mik'\) masaMik\(!!v\.acik, v\.neden\)/);
  assert.match(KONSOL, /t === 'masa_etkinlik' && MASA_D\.kamera\) masaEtkinlik\(\)/, "el etkinliği sessizlik sayacını sıfırlar");
  assert.match(KONSOL, /mik_el: masaMikEl/, "ajana el ile kapalı bilgisi gider (rozet)");
});

test("alkış mikrofonu (2026-12-01): konsolun seçimi tarayıcı aygıtına ada göre eşlenir", () => {
  const l = [
    { kind: "audioinput", deviceId: "default", label: "Varsayılan - Mikrofon (HD Pro Webcam C920) (046d:082d)" },
    { kind: "audioinput", deviceId: "communications", label: "İletişim - Mikrofon Dizisi (Intel® Smart Sound)" },
    { kind: "audioinput", deviceId: "d1", label: "Mikrofon Dizisi (Intel® Smart Sound)" },
    { kind: "audioinput", deviceId: "c9", label: "Mikrofon (HD Pro Webcam C920) (046d:082d)" },
    { kind: "videoinput", deviceId: "v1", label: "HD Pro Webcam C920 (046d:082d)" },
    { kind: "audiooutput", deviceId: "o1", label: "Hoparlör (Realtek(R) Audio)" },
  ];
  assert.equal(mikEslestir(l, "Mikrofon Dizisi (Intel® Smart Sound)"), "d1", "tam eşitlik");
  assert.equal(mikEslestir(l, "Mikrofon (HD Pro Webcam C920)"), "c9", "USB (vvvv:pppp) eki");
  assert.equal(mikEslestir(l, "  mikrofon (hd pro webcam c920) "), "c9", "harf duyarsız");
  assert.equal(mikEslestir(l, "HD Pro Webcam C920"), "", "kamera ve sözde aygıtlar atlanır");
  assert.equal(mikEslestir(l, "Mikrofon (USB)"), "", "takılı değil");
  assert.equal(mikEslestir(l, ""), "");
  assert.equal(mikEslestir(null, "Mikrofon"), "");
  assert.equal(mikEslestir([{ kind: "audioinput", deviceId: "x", label: "" }], "Mikrofon"), "", "izin öncesi boş etiket");
});


// Etkin uç (2026-12-02 gece): "aynı anda yalnız bir cihaz dinler". konsol.js'in uç bölümü ("etkin uç" başlığından sesUcuOlay'a dek)
// saplı bir ortamda çalıştırılır: etkin uç başka yerdeyken tanıma kapanır ve sayfa "pasif" olur; geri gelince dinlemeye geçer;
// yerel uyandırma (düğme, alkış, masa penceresi) üstlenme ister; mikrofonu kapatmak dinlemeyi bırakır.
function ucKur() {
  const i = KONSOL.indexOf("// ---------- etkin uç: konuşma ve dinleme aynı cihazda"), j = KONSOL.indexOf("function sesUcuOlay(");
  assert.ok(i > 0 && j > i, "etkin uç bölümü bulunamadı");
  const kod = KONSOL.slice(i, j);
  return (o) => new Function("o", `"use strict"; const { SES, MASA, MASA_D, $, document, sesAcik, etiket, yuBirak, sttKapat, canliYaz, pencereGoster,
    sesDurum, isaret, cekirdekOlay, takipPenceresi, sessionStorage, crypto, BASKONUS } = o; let ws = o.ws; let masaMikEl = false;\n${kod}
    return { UC, etkinUcOlay, ucMerhaba, ucAl, ucBirak, ucPasif, ucYazi };`)(o);
}
function ucOrtam() {
  const iz = [], gonderilen = [];
  const o = {
    SES: { durum: "dinliyor", yukleniyor: false }, MASA: false, MASA_D: { kapandi: false }, $: () => null,
    document: { querySelector: () => null }, sesAcik: () => o.SES.durum !== "kapali", etiket: (t) => iz.push("etiket:" + t),
    yuBirak: () => iz.push("yuBirak"), sttKapat: () => iz.push("sttKapat"), canliYaz: () => {}, pencereGoster: () => {},
    sesDurum: (d) => { o.SES.durum = d; iz.push("durum:" + d); }, isaret: (t) => iz.push("isaret:" + t), cekirdekOlay: () => {},
    takipPenceresi: () => { o.SES.durum = "dinliyor"; iz.push("takip"); },
    BASKONUS: { uc: false },
    sessionStorage: { _: {}, getItem(k) { return this._[k] || null; }, setItem(k, v) { this._[k] = v; } },
    crypto: { getRandomValues: (a) => { a.fill(171); return a; } },
    ws: { readyState: 1, send: (m) => gonderilen.push(JSON.parse(m)) },
  };
  return { o, iz, gonderilen };
}
test("etkin uç: başka uç dinlerken tanıma kapanır, geri gelince dinlemeye geçer; yerel uyandırma üstlenir", () => {
  const { o, iz, gonderilen } = ucOrtam();
  const u = ucKur()(o);
  assert.match(u.UC.kimlik, /^k_[0-9a-f]{10}$/, "sekmeye özel kimlik");
  u.ucMerhaba();
  assert.deepEqual(gonderilen[0], { t: "uc", islem: "merhaba", surum: 1, tur: "konsol", kimlik: u.UC.kimlik, dinleyebilir: true, neden: "", etkin_idi: false });
  u.etkinUcOlay({ t: "masa_etkin_uc", acik: true, ben: false, uc: "ajan:aj_000000000001", tur: "televizyon", ad: "Salon TV ekranı", neden: "soz" });
  assert.ok(u.ucPasif());
  assert.ok(iz.includes("sttKapat") && iz.includes("yuBirak") && iz.includes("durum:pasif"), iz.join("|"));
  assert.equal(u.ucYazi(), "dinleme: televizyon (kumanda tuşu) · buraya almak için dokunun");
  iz.length = 0;
  u.ucAl("dugme");
  assert.deepEqual(gonderilen.at(-1), { t: "uc", islem: "al", neden: "dugme", guclu: true, dinleyebilir: true });
  u.etkinUcOlay({ t: "masa_etkin_uc", acik: true, ben: true, uc: "konsol:" + u.UC.kimlik, tur: "konsol", neden: "dugme" });
  assert.ok(!u.ucPasif());
  assert.ok(iz.includes("isaret:uyan") && iz.includes("takip"), "yerel uyandırmayla geldi: hemen dinler");
  assert.equal(u.UC.etkinIdi, true);
  iz.length = 0;
  u.etkinUcOlay({ t: "masa_etkin_uc", acik: true, ben: false, uc: "ajan:aj_000000000001", tur: "televizyon", neden: "kumanda" });
  u.etkinUcOlay({ t: "masa_etkin_uc", acik: true, ben: true, uc: "konsol:" + u.UC.kimlik, tur: "konsol", neden: "gitti:koptu:onceki" });
  assert.ok(iz.includes("durum:uyku") && !iz.includes("takip"), "düşerek gelen uç beklemeye geçer (uyandırma sözü/düğme)");
  u.ucBirak("dugme");
  assert.deepEqual(gonderilen.at(-1), { t: "uc", islem: "birak", neden: "dugme" });
  u.etkinUcOlay({ t: "masa_etkin_uc", acik: false, ben: false, uc: null });
  assert.ok(!u.ucPasif(), "ayar kapalı: bugünkü davranış (her sayfa kendi kuralıyla dinler)");
});
test("etkin uç: bağlantı yokken üstlenme bekler; yerel uyandırma yolları bağlı", () => {
  const { o, gonderilen } = ucOrtam();
  o.ws = { readyState: 0, send: (m) => gonderilen.push(JSON.parse(m)) };
  const u = ucKur()(o);
  u.ucAl("acilis", false);
  assert.equal(gonderilen.length, 0);
  assert.deepEqual(u.UC.bekleyen, { neden: "acilis", guclu: false });
  assert.match(KONSOL, /if \(MASA\) masaMerhaba\(s\); ucMerhaba\(\); \};/, "bağlanınca uç merhabası");
  assert.match(KONSOL, /function konusmaBasladi\(\) \{\n  if \(ucPasif\(\)\) \{ SES\.konusma = false; return; \}/, "pasifken tanıma açılmaz");
  assert.match(KONSOL, /if \(sesAcik\(\) && ucPasif\(\)\) \{ ucAl\('dugme'\); return; \}/, "mikrofon düğmesi dinlemeyi alır");
  assert.match(KONSOL, /ucBirak\('dugme'\); konusmaKapat\(\);/, "mikrofonu kapatmak dinlemeyi bırakır");
  assert.match(KONSOL, /if \(ucPasif\(\)\) \{ ucAl\('alkis'\); return; \}/, "çift alkış dinlemeyi alır");
  assert.match(KONSOL, /t === 'masa_birak' && ucPasif\(\)\) ucAl\('alkis'\)/, "masa: dinleme başka yerdeyken çift alkış kapatmaz, alır");
  assert.match(KONSOL, /SES\.ucIstek = 'pencere';/, "masa penceresinin açılması yerel uyandırmadır");
});
