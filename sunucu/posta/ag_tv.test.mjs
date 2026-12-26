// ag_tv.test.mjs — konsoldaki "Televizyonlar" kumandası (ag.js TV-SAF bölümü): tuş tablosu, durum ve sonuç metni;
// "Televizyon ekle" akışının saf mantığı (tarama satırları, ad kuralı ve önerisi, ajan seçimi, bekleme ve sonuç metni).
// Tablodaki adlar ve sıra panelin kabul ettikleriyle (panel.py AG_TV) aynı olmalı; tabloda APK, uygulama, bağlantı ya da
// yazma yok.  Çalıştırma: node --test sunucu/posta/ag_tv.test.mjs   (test_panel_ag.py, node varsa bunu da koşar)
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const AG = readFileSync(new URL("../pi/panel/static/ag.js", import.meta.url), "utf8");
const PANEL = readFileSync(new URL("../pi/panel/panel.py", import.meta.url), "utf8");

function safBolum() {
  const bas = AG.indexOf("// TV-SAF-BAS"), son = AG.indexOf("// TV-SAF-SON");
  assert.ok(bas > 0 && son > bas, "ag.js'te TV-SAF işaretleri bulunamadı");
  const kod = AG.slice(AG.indexOf("\n", bas) + 1, son);
  assert.doesNotMatch(kod, /\b(document|window|fetch|D\.|innerHTML|localStorage)\b/, "saf bölüm tarayıcıya ya da sayfa durumuna dokunmamalı");
  return new Function(`"use strict";\n${kod}\nreturn { TV_TUSLARI, tvDurumu, tvSonucMetni, TV_EKLE_ONAY_SN, TV_AD_ISARET, TV_ADB, TV_EKLE_HATA, tvAdGecerli,
    tvAdOnerisi, tvAjanSecenekleri, tvBulunanSatirlari, tvTaramaOzeti, tvEkleHataMetni, tvBeklemeMetni, tvEkleSonucMetni };`)();
}
const { TV_TUSLARI, tvDurumu, tvSonucMetni, TV_EKLE_ONAY_SN, TV_AD_ISARET, TV_ADB, TV_EKLE_HATA, tvAdGecerli, tvAdOnerisi, tvAjanSecenekleri,
  tvBulunanSatirlari, tvTaramaOzeti, tvEkleHataMetni, tvBeklemeMetni, tvEkleSonucMetni } = safBolum();

test("tablo panelin izin listesiyle aynı (ad ve sıra), tehlikeli iş yok", () => {
  const blok = PANEL.slice(PANEL.indexOf("AG_TV = {"), PANEL.indexOf("}\nAG_TV_KIMLIK"));
  const panelAdlari = [...blok.matchAll(/^\s+"([a-z_]+)": \(/gm)].map((m) => m[1]);
  assert.deepEqual(TV_TUSLARI.map((k) => k.ad), panelAdlari);
  assert.deepEqual(panelAdlari, ["yukari", "asagi", "sol", "sag", "tamam", "geri", "ana_ekran", "oynat_duraklat", "ses_kis", "ses_ac", "uyut", "uyandir"]);
  for (const t of TV_TUSLARI) assert.ok(t.etiket && t.ipucu && (t.satir === 1 || t.satir === 2), t.ad);
  assert.doesNotMatch(blok, /\b(kur|kaldir|ac|baglanti|yaz|ekran)"/, "panel tablosunda kumanda dışı işlem olmamalı");
  for (const yasak of ["kur", "kaldir", "baglanti", "yaz", "ekran", "ac", "kapat", "uygulamalar", "apk"]) assert.ok(!TV_TUSLARI.some((t) => t.ad === yasak), yasak);
});

test("durum metni", () => {
  assert.deepEqual(tvDurumu({ ulasilabilir: true, son_adres: "192.168.1.50", son_ajan_ad: "Ana PC" }), { metin: "192.168.1.50 · Ana PC üzerinden", sinif: "yakin" });
  assert.deepEqual(tvDurumu({ ulasilabilir: false, son_adres: "192.168.1.50" }), { metin: "Son ağında çevrimiçi ajan yok (son: 192.168.1.50)", sinif: "uzak" });
  assert.deepEqual(tvDurumu({ ulasilabilir: true }), { metin: "ulaşılabilir", sinif: "yakin" });
  assert.equal(tvDurumu(null).sinif, "uzak");
});

test("sonuç metni", () => {
  assert.deepEqual(tvSonucMetni("yukari", { tamam: true, tus: "yukari", sonuc: { tus: "yukari" } }), { durum: "tamam", metin: "Yukarı: gönderildi" });
  assert.deepEqual(tvSonucMetni("uyandir", { tamam: true, sonuc: { wol: true } }), { durum: "tamam", metin: "Uyandırır (ulaşılamazsa Wake-on-LAN): gönderildi · önce Wake-on-LAN" });
  assert.deepEqual(tvSonucMetni("tamam", { tamam: true, sonuc: { adres_degisti: true } }), { durum: "tamam", metin: "Seç (orta tuş): gönderildi · televizyon yeni adreste bulundu" });
  assert.deepEqual(tvSonucMetni("ses_ac", { tamam: false, kod: "hiz_siniri", neden: "çok sık" }), { durum: "hata", metin: "Sesi açar: Çok sık; biraz bekleyin." });
  assert.deepEqual(tvSonucMetni("geri", { tamam: false, kod: "x", neden: "merkez yanıt vermiyor" }), { durum: "hata", metin: "Geri: merkez yanıt vermiyor" });
  assert.deepEqual(tvSonucMetni("geri", null), { durum: "hata", metin: "Geri: yapılamadı" });
});

// ---------- televizyon ekle ----------
test("sabitler panelle aynı (onay bekleme, ad işaretleri, ADB durumları)", () => {
  assert.equal(TV_EKLE_ONAY_SN, Number(/^AG_TV_EKLE_ONAY = (\d+)/m.exec(PANEL)[1]));
  assert.equal(TV_AD_ISARET, /^AG_TV_AD_ISARET = frozenset\("([^"]+)"\)/m.exec(PANEL)[1]);
  const adb = /^AG_TV_ADB = \(([^)]*)\)/m.exec(PANEL)[1].match(/"([a-z]+)"/g).map((s) => s.slice(1, -1));
  assert.deepEqual(Object.keys(TV_ADB).sort(), adb.sort());
  for (const yol of ["/api/ag/tv/bul", "/api/ag/tv/ekle", "/api/ag/tv/sil"]) {
    assert.ok(PANEL.includes(`app.router.add_post("${yol}", `), yol + " panelde kayıtlı");
    assert.ok(AG.includes(`tvPost('${yol}'`), yol + " arayüzde çağrılıyor");
  }
});

test("ad kuralı (panel.py ag_tv_ad ile aynı)", () => {
  for (const ad of ["Salon TV", "  Çocuk \t Odası  ", "Deniz’s Fire TV", "Deniz's Fire TV", "TV #1 & Co. (üst kat)", "Salon/Mutfak_2: TV-3!", "a".repeat(64), "İĞÜŞÖÇ"])
    assert.ok(tvAdGecerli(ad), ad);
  for (const ad of ["", "   ", "a".repeat(65), "Salon<TV>", "Salon\x00TV", "Salon\x07", "rm -rf $HOME", "TV;reboot", "`id`", 'a"b', "a\\b", "x|y", "a=b", "%00", "{tv}", null, undefined])
    assert.ok(!tvAdGecerli(ad), String(ad));
});

test("ad önerisi: kayıt adı, televizyonun adı, model; kurala uymayan karakter atılır", () => {
  assert.equal(tvAdOnerisi({ kayitli: "Salon TV", ad: "Deniz's Fire TV" }), "Salon TV");
  assert.equal(tvAdOnerisi({ ad: "Deniz’s Fire TV" }), "Deniz’s Fire TV");
  assert.equal(tvAdOnerisi({ ad: "  <b>Fire</b>  TV  " }), "bFire/b TV");
  assert.equal(tvAdOnerisi({ ad: "<>", model: "Amazon AFTBR92D74" }), "Amazon AFTBR92D74");
  assert.equal(tvAdOnerisi({}), "Televizyon");
  assert.equal(tvAdOnerisi(null), "Televizyon");
  assert.equal([...tvAdOnerisi({ ad: "ş".repeat(80) })].length, 64);
  for (const b of [{ ad: "a$b;c" }, { model: "x`y`" }, { ad: "  " + "z ".repeat(40) }]) assert.ok(tvAdGecerli(tvAdOnerisi(b)), JSON.stringify(b));
});

test("tarayan ajan seçenekleri: etkin, çevrimiçi, tv yetenekli", () => {
  const a = (id, ad, ek) => ({ id, ad, cevrimici: true, durum: "etkin", bilgi: { yetenekler: ["kabuk", "tv"] }, ...ek });
  assert.deepEqual(tvAjanSecenekleri([
    a("aj_0123456789ab", "Ana PC"),
    a("aj_aaaaaaaaaaaa", "Raspberry Pi", { cevrimici: false }),
    a("aj_bbbbbbbbbbbb", "Eski", { durum: "iptal" }),
    a("aj_cccccccccccc", "Linux", { bilgi: { yetenekler: ["kabuk"] } }),
    a("aj_dddddddddddd", "Bilgisiz", { bilgi: null }),
    a("Ana PC", "Kimliksiz"),
    a("aj_eeeeeeeeeeee", ""),
  ]), [{ id: "aj_0123456789ab", ad: "Ana PC" }, { id: "aj_eeeeeeeeeeee", ad: "aj_eeeeeeeeeeee" }]);
  assert.deepEqual(tvAjanSecenekleri(null), []);
});

const TARAMA = {
  tamam: true,
  gruplar: [
    { ajan: "aj_0123456789ab", ajan_ad: "Ana PC", aglar: ["192.168.1.0/24"], bulunanlar: [
      { adres: "192.168.1.50", port: 5555, ag: "192.168.1.0/24", ad: "Salon", model: "Vizyon AFTKA002", adb: "yetkili", kaynaklar: ["adb"], kayitli: "Salon TV" },
      { adres: "192.168.1.51", port: 5555, ag: "192.168.1.0/24", ad: "Eski Salon", model: "", adb: "eslesmemis", kaynaklar: ["adb"], kayitli: "Yatak TV" },
      { adres: "192.168.1.60", port: 5555, ag: "192.168.1.0/24", ad: "Deniz’s Fire TV", model: "Amazon AFTBR92D74", adb: "eslesmemis", kaynaklar: ["mdns", "adb"], kayitli: "" },
      { adres: "192.168.1.70", port: 5556, ag: "192.168.1.0/24", ad: "", model: "Mutfak Box", adb: "bilinmiyor", kaynaklar: ["ssdp"], kayitli: "" },
      { adres: "192.168.1.80", port: 5555, ag: "192.168.1.0/24", ad: "Kapalı", model: "", adb: "kapali", kaynaklar: ["ssdp"], kayitli: "" },
      { adres: "192.168.1.90; rm", ag: "192.168.1.0/24", adb: "eslesmemis" }] },
    { ajan: "aj_aaaaaaaaaaaa", ajan_ad: "Raspberry Pi", aglar: ["192.168.1.0/24", "10.0.0.0/24"], bulunanlar: [
      { adres: "192.168.1.60", port: 5555, ag: "192.168.1.0/24", ad: "Deniz’s Fire TV", adb: "eslesmemis" },
      { adres: "10.0.0.9", ag: "10.0.0.0/24", adb: "tls", ad: "Ofis" }] },
    { ajan: "aj_cccccccccccc", ajan_ad: "Laptop", aglar: [], bulunanlar: [] }],
  hatalar: [{ ajan_ad: "Eski Laptop", kod: "baglanti_koptu", neden: "işlem sürerken ajanın bağlantısı koptu" }, { ajan_ad: "Pi 2", kod: "yetenek_yok", neden: "x" }],
};

test("tarama satırları: eylem, adres ve tekilleştirme", () => {
  const l = tvBulunanSatirlari(TARAMA);
  assert.deepEqual(l.map((r) => [r.adres, r.eylem, r.ajan, r.oneri]), [
    ["192.168.1.50", null, "aj_0123456789ab", "Salon TV"],
    ["192.168.1.51", "yeniden", "aj_0123456789ab", "Yatak TV"],
    ["192.168.1.60", "ekle", "aj_0123456789ab", "Deniz’s Fire TV"],
    ["192.168.1.70:5556", "ekle", "aj_0123456789ab", "Mutfak Box"],
    ["192.168.1.80", null, "aj_0123456789ab", "Kapalı"],
    ["10.0.0.9", null, "aj_aaaaaaaaaaaa", "Ofis"],
  ], "aynı ağdaki aynı adres bir kez (ilk bulan ajan); biçimsiz adres atılır");
  assert.match(l[0].ipucu, /Kayıtlı ve eşleşmiş/);
  assert.match(l[4].ipucu, /ADB hata ayıklama/);
  assert.match(l[5].ipucu, /TLS/);
  assert.equal(l[1].kayitli, "Yatak TV");
  assert.equal(l[3].adb, "bilinmiyor");
  assert.deepEqual(tvBulunanSatirlari({ gruplar: [{ bulunanlar: [{ adres: "192.168.1.5", adb: "garip" }] }] }).map((r) => [r.adb, r.eylem, r.ajan]), [["bilinmiyor", "ekle", ""]]);
  assert.deepEqual(tvBulunanSatirlari(null), []);
  assert.deepEqual(tvBulunanSatirlari({ tamam: false }), []);
});

test("tarama özeti ve hata metni", () => {
  assert.deepEqual(tvTaramaOzeti(TARAMA), [
    { sinif: "bilgi", metin: "Ana PC: 192.168.1.0/24 · 6 cihaz" },
    { sinif: "bilgi", metin: "Raspberry Pi: 192.168.1.0/24, 10.0.0.0/24 · 2 cihaz" },
    { sinif: "bilgi", metin: "Laptop: ağ bilinmiyor · cihaz bulunamadı" },
    { sinif: "hata", metin: "Eski Laptop: işlem sürerken ajanın bağlantısı koptu" },
    { sinif: "hata", metin: "Pi 2: " + TV_EKLE_HATA.yetenek_yok }]);
  assert.equal(tvEkleHataMetni({ kod: "suruyor", neden: "x" }), TV_EKLE_HATA.suruyor);
  assert.equal(tvEkleHataMetni({ kod: "baska", neden: "merkezin Türkçe iletisi" }), "merkezin Türkçe iletisi");
  assert.equal(tvEkleHataMetni(null), "yapılamadı");
});

test("bekleme göstergesi: izin penceresi en çok TV_EKLE_ONAY_SN sn", () => {
  assert.equal(tvBeklemeMetni(0), "Televizyonda izin bekleniyor · en çok 45 sn");
  assert.equal(tvBeklemeMetni(7.9), "Televizyonda izin bekleniyor · en çok 38 sn");
  assert.equal(tvBeklemeMetni(44.2), "Televizyonda izin bekleniyor · en çok 1 sn");
  assert.equal(tvBeklemeMetni(45), "Yanıt bekleniyor…");
  assert.equal(tvBeklemeMetni(-3), "Televizyonda izin bekleniyor · en çok 45 sn");
});

test("ekleme sonucu: eklendi, zaten kayıtlı, ad çakışması, izin bekleniyor, hatalar", () => {
  const c = { id: "tv_0123456789ab", ad: "Salon TV" };
  assert.deepEqual(tvEkleSonucMetni({ tamam: true, cihaz: c, uzerinden_ad: "Ana PC", yenilendi: false, ad_degisti: false }),
    { durum: "tamam", metin: "Eklendi: Salon TV (Ana PC üzerinden)." });
  assert.deepEqual(tvEkleSonucMetni({ tamam: true, cihaz: c, yenilendi: true }), { durum: "tamam", metin: "Zaten kayıtlıydı; eşleşme ve kayıt yenilendi: Salon TV." });
  assert.deepEqual(tvEkleSonucMetni({ tamam: true, cihaz: { ...c, ad: "Salon TV 2" }, yenilendi: null, ad_degisti: true }),
    { durum: "tamam", metin: "Eklendi: Salon TV 2. İstenen ad başka bir televizyonda kullanılıyordu; bu adla kaydedildi." });
  const iz = "AB:CD:EF:01:23:45:67:89:AB:CD:EF:01:23:45:67:89";
  const o = tvEkleSonucMetni({ tamam: false, kod: "onay_bekleniyor", neden: "x", parmak_izi: iz });
  assert.equal(o.durum, "onay");
  assert.match(o.metin, /45 sn içinde yanıtlanmadı/);
  assert.match(o.metin, /Bu bilgisayardan her zaman izin ver/);
  assert.ok(o.metin.endsWith("Penceredeki parmak izi: " + iz));
  assert.ok(!tvEkleSonucMetni({ tamam: false, kod: "onay_bekleniyor" }).metin.includes("parmak izi"));
  assert.deepEqual(tvEkleSonucMetni({ tamam: false, kod: "tls_gerekli", neden: "x" }), { durum: "hata", metin: "Eklenemedi: " + TV_EKLE_HATA.tls_gerekli });
  assert.ok(tvEkleSonucMetni({ tamam: false, kod: "onay_reddedildi", parmak_izi: iz }).metin.endsWith("Parmak izi: " + iz));
  assert.deepEqual(tvEkleSonucMetni({ tamam: false, kod: "ad_kullanimda", neden: "panelin iletisi" }), { durum: "hata", metin: "Eklenemedi: panelin iletisi" });
  assert.deepEqual(tvEkleSonucMetni({ tamam: false, kod: "zaman_asimi" }).durum, "hata");
  assert.match(tvEkleSonucMetni({ tamam: false, kod: "zaman_asimi" }).metin, /Sonuç bilinmiyor/);
  assert.deepEqual(tvEkleSonucMetni(null), { durum: "hata", metin: "Eklenemedi: yapılamadı" });
});
