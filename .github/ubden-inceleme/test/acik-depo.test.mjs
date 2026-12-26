// Herkese açık depo kuralları: çatal ve ekip dışı yazar, görev numarası olmayan uygulama PR'ı, elle birleştirilecek yollar, PR'a yazılan metinler
// iş akışlarının sır tablosu ve sürüm dosyalarının adları. Ortak kural: ayar alanı yoksa ya da bozuksa sonuç her zaman güvenli yöndedir (birleştirme yok, metin temiz).
import test from "node:test";
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { existsSync, mkdirSync, mkdtempSync, readFileSync, readdirSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { BOT, ENGINE_ONAY, VARSAYILAN_ELLE, acikDepo, ayarKur, birlestirmeKarari, cataldan, gorevSil, guncellemeKarari, uyar, ymlOku } from "../ortak.mjs";
import { birlestirmeVerisi, paketKur } from "../pr-paket.mjs";
import { kapiKarari } from "../kapi.mjs";
import { birlestirDenetle, dallariGuncelle, durumGovdesi, icBilgisiz, planla, yayinla } from "../pr-yayinla.mjs";
import { HEAD1, HEAD2, dosya, durumYorumu, ekipli, hamVeri, sonuc, tur1Durumu } from "./veri.mjs";

const github = join(dirname(fileURLToPath(import.meta.url)), "..", "..");
const DEPO_AYARI = readFileSync(join(github, "inceleme.yml"), "utf8");
const TARIH = "09.12.2026 17:40";
const YAMA = "@@ -1 +1 @@\n-a\n+b";
const EKIP_BOTU = "ubden-ekip[bot]";
const onay = (sha = HEAD1) => ({ id: 900, user: { login: BOT }, state: "APPROVED", commit_id: sha, submitted_at: "2026-12-09T14:40:00Z" });
const onayDurumu = (ek = {}) => tur1Durumu({ lastKarar: "onay", lastGuven: 5, open: [], merge: { durum: "bekliyor", sha: HEAD1, neden: "CI bekleniyor" }, ...ek });

/** Bu deponun gerçek ayarıyla, her koşulu sağlayan PR. */
function ham(degis = () => {}, incelemeYml = DEPO_AYARI) {
  const h = hamVeri({ dosyalar: [dosya("src/kaydet.ts", YAMA)], incelemeler: [onay()], yorumlar: [durumYorumu(onayDurumu())], ayar: { reviewMd: null, incelemeYml } });
  h.pr.user.login = "ubden"; h.pr.head.ref = "ekip/ornek/x"; h.pr.changed_files = 1;
  degis(h);
  return h;
}
function karar(degis, yml) {
  const h = ham(degis, yml), p = paketKur(h);
  return birlestirmeKarari({ pr: h.pr, durum: onayDurumu(), ayar: p.ayar, prSeviye: p.prSeviye, dosyalar: h.dosyalar, kontroller: h.kontroller, durumlar: h.durumlar, incelemeler: h.incelemeler });
}
const BIRLESIR = { birlestir: true, bekle: false, nedenler: [] };
const engel = (k, neden, ad) => { assert.equal(k.birlestir, false, ad); assert.equal(k.bekle, false, ad); assert.ok(k.nedenler.includes(neden), `${ad ?? ""}: ${k.nedenler.join(" | ")}`); };

// ---------------------------------------------------------------- ayar dosyası
test("ayar: bu deponun inceleme.yml'i beklenen kuralları verir", () => {
  const { birlestir, derin } = ayarKur({ incelemeYml: DEPO_AYARI });
  assert.deepEqual(birlestir, { etkin: true, derin: true, yazarlar: ["ubden", EKIP_BOTU], elleYollar: VARSAYILAN_ELLE, engineOnay: "UBD", engineOnayZorunlu: true });
  for (const y of ["surum/anahtarlar.go", "araclar/imza/main.go", "tv/app/build.gradle.kts", "sensei/ana.py", "sunucu/posta/x.mjs", "sunucu/kurulum/kur.sh", ".github/dependabot.yml"]) assert.ok(uyar(y, derin), `${y} derin olmalı`);
});

test("ayrıştırıcı: eşlem içinde satır içi ve alt alta liste okunur; liste üst eşlemi ezmez", () => {
  const beklenen = { yazarlar: ["a", "b[bot]"], engine_onay: "true" };
  assert.deepEqual(ymlOku('birlestir:\n  yazarlar: ["a", \'b[bot]\'] # yorum\n  engine_onay: true\n').birlestir, beklenen);
  assert.deepEqual(ymlOku('birlestir:\n  yazarlar:\n    - "a"\n    - b[bot]\n  engine_onay: true\n').birlestir, beklenen);
  assert.deepEqual(ymlOku("yoksay:\n  - x\n  - y\nsinirlar: {tur: 8}\n"), { yoksay: ["x", "y"], sinirlar: { tur: "8" } });
});

test("ayar yoksa ya da bozuksa güvenli varsayılan: yazar listesi boş, elle yollar yerinde, görev zorunluluğu engine_onay ile açılır", () => {
  for (const yml of [null, "", "birlestir: {etkin: true, derin: true}\n", "birlestir:\n  yazarlar: ubden\n", "birlestir:\n  yazarlar: []\n", 'birlestir: {yazarlar: ["ubden", "x"]}\n']) {
    const b = ayarKur({ incelemeYml: yml }).birlestir;
    assert.deepEqual(b.yazarlar, [], JSON.stringify(yml)); assert.deepEqual(b.elleYollar, VARSAYILAN_ELLE, JSON.stringify(yml));
  }
  assert.deepEqual(ayarKur({ incelemeYml: 'birlestir:\n  elle_yollar: ["deploy/**"]\n' }).birlestir.elleYollar, [...VARSAYILAN_ELLE, "deploy/**"], "ayar listeyi yalnız uzatır");
  const zorunlu = (y) => ayarKur({ incelemeYml: `birlestir:\n${y}` }).birlestir.engineOnayZorunlu;
  assert.equal(zorunlu("  engine_onay: true\n"), true, "alan yok: engine_onay ile açılır");
  assert.equal(zorunlu("  engine_onay: true\n  engine_onay_zorunlu: belki\n"), true, "anlaşılmayan değer kapatmaz");
  assert.equal(zorunlu("  engine_onay: true\n  engine_onay_zorunlu: false\n"), false);
  assert.equal(zorunlu("  etkin: true\n"), false);
});

// ---------------------------------------------------------------- yazar ve çatal
test("birleştirme yalnız ekibin PR'ında: listede olmayan yazar ya da listesiz ayar engeldir; dal da güncellenmez", () => {
  assert.deepEqual(karar(), BIRLESIR);
  assert.deepEqual(karar((h) => { h.pr.user.login = "UBDEN"; }), BIRLESIR, "GitHub adları büyük/küçük harf ayırmaz");
  for (const yazar of ["disaridan", "ubden2", "dependabot[bot]", "", undefined]) engel(karar((h) => { h.pr.user.login = yazar; }), "yazar ekipte değil", String(yazar));
  engel(karar((h) => { h.pr.user.login = "disaridan"; h.pr.labels.push({ name: "oto-birlestir" }); }), "yazar ekipte değil", "etiket aşamaz");
  engel(karar(() => {}, "birlestir: {etkin: true, derin: true}\n"), "yazar ekipte değil", "yazarlar alanı yok");
  engel(karar(() => {}, null), "yazar ekipte değil", "ayar dosyası yok");

  const guncelle = (degis, yml) => { const h = ham((x) => { x.kontroller[1].conclusion = "failure"; degis(x); }, yml); return guncellemeKarari({ pr: h.pr, durum: onayDurumu({ lastKarar: "yorum", merge: null }), ayar: ayarKur(h.ayar), kontroller: h.kontroller, durumlar: [], incelemeler: [], karsilastirma: { status: "ahead", ahead_by: 1, files: [] }, anaDalCi: "yesil" }); };
  assert.equal(guncelle(() => {}).guncelle, true);
  assert.deepEqual(guncelle((h) => { h.pr.user.login = "disaridan"; }), { guncelle: false, neden: "yazar ekipte değil" });
  assert.deepEqual(guncelle(() => {}, "sinirlar: {tur: 8}\n"), { guncelle: false, neden: "yazar ekipte değil" }, "yazarlar alanı yok");
});

test("çatal PR'ı: incelenmez (/incele de açmaz), birleşmez, dalı güncellenmez; kaynak depo silinmişse de çatal sayılır", async () => {
  for (const [ad, degis] of [["çatal", (h) => { h.pr.head.repo.full_name = "disari/ornek"; }], ["silinmiş çatal", (h) => { h.pr.head.repo = null; }], ["adsız kaynak", (h) => { h.pr.head.repo = { full_name: undefined }; }]]) {
    const h = ham(degis);
    assert.equal(cataldan(h.pr), true, ad);
    for (const olay of ["acildi", "yeni-commit", "istek", "ci"]) {
      const { atla } = kapiKarari({ pr: h.pr, dosyalar: h.dosyalar, yorumlar: h.yorumlar, incelemeYml: DEPO_AYARI, olay });
      if (olay === "ci") assert.ok(atla, ad); // CI olayının kendi elemesi önce gelir
      else assert.equal(atla, "çatal (fork) PR'ı incelenmez", `${ad} ${olay}`);
      assert.equal(paketKur(h, { olay }).neden, "çatal (fork) PR'ı incelenmez", `${ad} ${olay}`);
    }
    engel(karar(degis), "çatal (fork) PR'ı", ad);
    const cagrilar = [];
    const api = { depo: "ubden/ornek", async sayfala(yol) { return yol.includes("/check-runs") ? [] : [h.pr]; }, async get() { return { statuses: [] }; }, async dalGuncelle() { cagrilar.push("GUNCELLE"); }, async yaz() { cagrilar.push("YAZ"); } };
    assert.deepEqual((await dallariGuncelle(api, { veriAl: async () => h })).sonuclar, [], ad); assert.deepEqual(cagrilar, [], ad);
  }
  assert.equal(cataldan(ham().pr), false);
});

test("uygulama botunun PR'ında görev numarası şart; numara varsa onay durumu beklenir; insanın PR'ı etkilenmez", () => {
  const bot = (baslik, ref = "ekip/ornek/x") => (h) => { h.pr.user.login = EKIP_BOTU; h.pr.title = baslik; h.pr.head.ref = ref; };
  engel(karar(bot("Küçük düzeltme")), "Engine görevi yazılmamış");
  engel(karar((h) => { bot("Küçük düzeltme")(h); h.pr.labels.push({ name: "oto-birlestir" }); h.durumlar = [{ context: ENGINE_ONAY, state: "success" }]; }), "Engine görevi yazılmamış", "etiket ve yeşil durum numaranın yerini tutmaz");
  assert.equal(karar(bot("UBD-12 Küçük düzeltme")).bekle, true, "durum yazılmadı: bekler");
  assert.equal(karar(bot("Küçük düzeltme", "ekip/UBD-12-kucuk")).bekle, true, "numara dal adında da olabilir");
  assert.deepEqual(karar((h) => { bot("UBD-12 Küçük düzeltme")(h); h.durumlar = [{ context: ENGINE_ONAY, state: "success" }]; }), BIRLESIR);
  assert.deepEqual(karar((h) => { h.pr.title = "Küçük düzeltme"; }), BIRLESIR, "insan yazar");
  const gevsek = ekipli("birlestir: {derin: true, engine_onay: GRV, engine_onay_zorunlu: false}\n", [EKIP_BOTU]);
  assert.deepEqual(karar(bot("Küçük düzeltme"), gevsek), BIRLESIR, "zorunluluk açıkça kapatılabilir");
});

test("engine_onay açık ama ön ek yazılmamış: numara aranamaz, kimsenin PR'ı birleşmez ve dalı güncellenmez", () => {
  const NEDEN = "görev numarası aranamadı (birlestir.engine_onay ön eki yazılmamış)";
  for (const v of ["true", "evet", "1x"]) for (const zorunlu of ["true", "false"]) {
    const yml = ekipli(`birlestir: {derin: true, engine_onay: ${v}, engine_onay_zorunlu: ${zorunlu}}\n`, ["ubden", EKIP_BOTU]);
    engel(karar(() => {}, yml), NEDEN, `insan, ${v}/${zorunlu}`);
    engel(karar((h) => { h.pr.user.login = EKIP_BOTU; h.pr.title = "GRV-12 Başlık"; h.durumlar = [{ context: ENGINE_ONAY, state: "success" }]; }, yml), NEDEN, `bot, ${v}/${zorunlu}`);
  }
});

// ---------------------------------------------------------------- elle birleştirilecek yollar
test("güven kökü ve iş akışları kendiliğinden birleşmez: değiştirme, silme, taşıma; etiket ve ayar aşamaz", () => {
  const NEDEN = "elle birleştirilecek yol değişti";
  const ekle = (...d) => (h) => { h.dosyalar.push(...d); h.pr.changed_files = h.dosyalar.length; };
  for (const y of ["surum/etiket-imzacilar", "surum/anahtarlar.go", ".github/workflows/sinama.yml", ".github/ubden-inceleme/ortak.mjs", ".github/inceleme.yml"]) {
    engel(karar(ekle(dosya(y, YAMA))), NEDEN, y);
    engel(karar(ekle(dosya(y, YAMA, { status: "removed" }))), NEDEN, `${y} silindi`);
    engel(karar(ekle({ filename: "docs/tasindi", previous_filename: y, status: "renamed", additions: 0, deletions: 0, changes: 0 })), NEDEN, `${y} taşındı`);
    engel(karar(ekle(dosya(y, YAMA)), ekipli("birlestir: {derin: true}\n", ["ubden"])), NEDEN, `${y}: alan yokken de`);
  }
  engel(karar((h) => { ekle(dosya("surum/anahtarlar.go", YAMA))(h); h.pr.labels.push({ name: "oto-birlestir" }); }), NEDEN, "etiket aşamaz");
  assert.deepEqual(karar(ekle(dosya("surum/surum.go", YAMA))), BIRLESIR, "aynı klasörün öbür dosyaları serbest");
});

test("dosya listesi eksikse (GitHub sınırı, okuma hatası) birleştirilmez", () => {
  engel(karar((h) => { h.pr.changed_files = 3200; }), "dosya listesi eksik");
  engel(karar((h) => { h.dosyalar = []; }), "dosya listesi eksik");
  const h = ham(), p = paketKur(h);
  engel(birlestirmeKarari({ pr: h.pr, durum: onayDurumu(), ayar: p.ayar, prSeviye: p.prSeviye, kontroller: h.kontroller, durumlar: [], incelemeler: h.incelemeler }), "dosya listesi eksik", "çağıran listeyi vermedi");
});

test("birleştirme yolu dosya listesini ve yazarı taze veriden okur", async () => {
  const dene = async (degis) => {
    const h = ham(degis), birlestirmeler = [];
    const api = { depo: "ubden/ornek", async birlestir(i) { birlestirmeler.push(i.pr); return { sha: "d".repeat(40), dalSilindi: true }; }, async get() { return { body: h.yorumlar[0].body }; }, async yaz() { return { html_url: "x" }; } };
    return [await birlestirDenetle(api, 12, { veriAl: async () => h, tarih: TARIH }), birlestirmeler.length];
  };
  assert.deepEqual((await dene(() => {}))[1], 1);
  for (const [degis, neden] of [[(h) => { h.dosyalar.push(dosya("surum/anahtarlar.go", YAMA)); h.pr.changed_files = 2; }, /elle birleştirilecek yol/], [(h) => { h.pr.user.login = "disaridan"; }, /yazar ekipte değil/]]) {
    const [s, sayi] = await dene(degis);
    assert.equal(sayi, 0); assert.equal(s.birlestirme, "yok"); assert.match(s.neden, neden);
  }
});

// ---------------------------------------------------------------- açık depoda PR'a yazılan metin
test("deponun açıklığı: yalnız GitHub 'private: true' derse kapalı sayılır; bilgi ham veride taşınır", async () => {
  for (const [p, beklenen] of [[true, false], [false, true], [undefined, true], [null, true]]) assert.equal(acikDepo({ base: { repo: { private: p } } }), beklenen, String(p));
  assert.equal(acikDepo(undefined), true);
  const h = ham((x) => { x.pr.base.repo.private = false; });
  const api = { depo: "ubden/ornek", async get(y) { if (/\/pulls\/12$/.test(y)) return h.pr; if (y.includes("/status")) return { statuses: [] }; throw Object.assign(new Error("404"), { durum: 404 }); }, async sayfala(y) { return y.endsWith("/files") ? h.dosyalar : []; } };
  assert.equal((await birlestirmeVerisi(api, 12, { uyu: async () => {} })).pr.base.repo.private, false);
});

test("görev numarası metinden çıkarılır; benzer sözcükler kalır", () => {
  assert.equal(gorevSil("UBD-7 için: bkz. ubd-123, (UBD-9).", "UBD"), "ilgili görev için: bkz. ilgili görev, (ilgili görev).");
  for (const s of ["XUBD-7", "UBD-0", "UBD", "UTF-8", "sha256-UBDx", ""]) assert.equal(gorevSil(s, "UBD"), s, s);
  assert.equal(gorevSil("GRV-7 ve UBD-7", "GRV"), "ilgili görev ve UBD-7");
  for (const o of [null, undefined, ""]) assert.equal(gorevSil("GRV-7, UTF-8", o), "GRV-7, UTF-8", "ön ek yoksa metne dokunulmaz");
  assert.equal(gorevSil(null, "UBD"), null); assert.equal(gorevSil(undefined, "UBD"), undefined);
});

/** Her alanında görev numarası geçen sonuç; açık depoda hiçbir yere sızmamalı. */
const kirli = () => {
  const s = sonuc({ gorev: "UBD-7", ozet: "UBD-7 kapsamında geri alma ekleniyor.", guven_gerekcesi: "UBD-7 ölçütü eksik.", akis: "flowchart LR\n  A[UBD-7] --> B", kontroller: ["UBD-7 ölçütleri okundu."] });
  s.dosyalar[0].degisiklik = "UBD-7 geri alma.";
  Object.assign(s.bulgular[1], { baslik: "UBD-7 geri alma etiketi okumuyor", govde: "UBD-7: etiket geçirilmiyor.", duzeltme_istemi: "UBD-7 görevindeki geri alma adımını düzelt; kabul: test yeşil.", oneri: "  # UBD-7\n  TAG=1" });
  return s;
};
const metinler = (p) => [p.review.body, ...p.review.comments.map((c) => c.body), ...p.yanitlar.map((y) => y.body), durumGovdesi(p.yeniDurum, p)].join("\n");

test("açık depoda review, satır yorumu ve durum yorumu görev numarası, ajan ve dal adı taşımaz; kapalı depoda eskisi gibi", () => {
  const kur = (gizli, yml = "birlestir: {engine_onay: UBD}\n") => { const h = hamVeri({ ayar: { reviewMd: null, incelemeYml: yml } }); h.pr.base.repo.private = gizli; return planla(kirli(), paketKur(h), { ajan: "inceleyen-1", tarih: TARIH }); };
  for (const p of [kur(false), kur(undefined), kur(false, null)]) {
    const m = metinler(p);
    assert.ok(!/UBD-\d/i.test(m), m.match(/.*UBD-\d.*/i)?.[0]);
    assert.ok(!m.includes("inceleyen-1") && !m.includes("**Görev**") && !m.includes("feat/geri-alma"));
    assert.match(m, /<sub>Ubden Code Review · 09\.12\.2026 17:40 · tur 1<\/sub>/); assert.match(m, /Depo: ubden\/ornek · PR #12\nYer: /);
    assert.ok(!p.review.comments.some((c) => c.body.includes("```suggestion") && c.body.includes("TAG=1")), "numara taşıyan kod önerisi yayımlanmaz");
  }
  const kapali = metinler(kur(true));
  assert.match(kapali, /\*\*Görev\*\* UBD-7/); assert.match(kapali, /· inceleyen-1 ·/); assert.match(kapali, /dal: feat\/geri-alma/); assert.match(kapali, /```suggestion\n {2}# UBD-7/);
});

test("depo kapalıyken yazılmış durum, açık depodaki sonraki turda temizlenerek taşınır", () => {
  const eski = tur1Durumu({ history: ["09.12.2026 15:02 · tur 1 · CI ❌ kırmızı: UBD-7 işi düştü"] }); eski.open[0] = { ...eski.open[0], baslik: "UBD-7 geri alma" };
  const h = hamVeri({ ayar: { reviewMd: null, incelemeYml: "birlestir: {engine_onay: UBD}\n" }, yorumlar: [durumYorumu(eski)], karsilastirma: { status: "ahead", files: [dosya("src/api/kaydet.ts", YAMA)] } });
  h.pr.head.sha = HEAD2; h.pr.base.repo.private = false;
  const m = metinler(planla(sonuc({ head: HEAD2, bulgular: [], kapananlar: [], gorev: undefined }), paketKur(h), { tarih: TARIH }));
  assert.ok(!/UBD-\d/.test(m)); assert.match(m, /ilgili görev geri alma/); assert.match(m, /kırmızı: ilgili görev işi düştü/);
});

test("açık depo temizliği sonucu bozmaz: karar, güven, yer ve kimlik değişmez", () => {
  const s = kirli(), t = icBilgisiz(s, "UBD");
  assert.deepEqual([t.karar, t.guven, t.head], [s.karar, s.guven, s.head]);
  assert.deepEqual(t.bulgular.map((b) => [b.yer, b.onem, b.kimlik]), s.bulgular.map((b) => [b.yer, b.onem, b.kimlik]));
  assert.equal(s.gorev, "UBD-7", "girdi değiştirilmez");
});

test("onay beklenirken yazılan neden, onay durumunun iç açıklamasını taşımaz", async () => {
  const gizliAciklama = "UBD-7: iş sürüyor (inceleyen-1)";
  const h = ham((x) => { x.pr.title = "UBD-7 Başlık"; x.kontroller[1].conclusion = "failure"; x.durumlar = [{ context: ENGINE_ONAY, state: "pending", description: gizliAciklama }]; });
  const g = guncellemeKarari({ pr: h.pr, durum: onayDurumu({ lastKarar: "yorum", merge: null }), ayar: ayarKur(h.ayar), kontroller: h.kontroller, durumlar: h.durumlar, incelemeler: [], karsilastirma: { status: "ahead", ahead_by: 1, files: [] }, anaDalCi: "yesil" });
  assert.equal(g.neden, "Engine onayı bekliyor (ajan çalışıyor olabilir)");
  const yazilan = [], taze = ham((x) => { x.pr.title = "UBD-7 Başlık"; x.pr.base.repo.private = false; x.durumlar = [{ context: ENGINE_ONAY, state: "pending", description: gizliAciklama }]; });
  const api = { depo: "ubden/ornek", async yaz(m, y, b) { yazilan.push(b.body); return { id: 1, html_url: "x", user: { login: BOT } }; }, async sayfala() { return []; }, async graphql() { return {}; } };
  const temiz = { head: HEAD1, karar: "onay", guven: 5, guven_gerekcesi: "Açık nokta yok.", ozet: "Küçük ve doğru bir düzeltme.", bulgular: [], kontroller: ["Okundu."] };
  const c = await yayinla(api, 12, planla(temiz, paketKur(ham((x) => { x.yorumlar = []; x.pr.base.repo.private = false; })), { ajan: "inceleyen-1", tarih: TARIH }), { veriAl: async () => taze });
  assert.equal(c.birlestirme.durum, "bekliyor"); assert.ok(yazilan.length >= 2); assert.ok(!/UBD-\d|inceleyen-1/.test(yazilan.join("\n")));
});

// ---------------------------------------------------------------- iş akışları: sır tablosu
const akislar = Object.fromEntries(readdirSync(join(github, "workflows")).filter((f) => /\.ya?ml$/.test(f)).map((f) => [f, readFileSync(join(github, "workflows", f), "utf8").replace(/\r\n/g, "\n").split("\n").filter((s) => !s.trim().startsWith("#")).join("\n")]));
/** İş → metin (yalnız `jobs:` altındaki iki boşluklu anahtarlar). */
const isler = (metin) => Object.fromEntries(metin.slice(metin.indexOf("\njobs:\n") + 7).split(/\n(?= {2}[a-z][a-z0-9-]*:\n)/).map((b) => [b.match(/^\s{2}([a-z][a-z0-9-]*):/)[1], b]));

test("sırlar yalnız beklenen işlerde ve ortamlarda; imza ve uygulama anahtarı ortamsız işe giremez", () => {
  const tablo = {};
  for (const [f, m] of Object.entries(akislar)) {
    assert.ok(!/secrets\s*:\s*inherit|secrets\[/.test(m), f);
    assert.ok(!/\$\{\{\s*secrets\./.test(m.slice(0, m.indexOf("\njobs:\n"))), `${f}: iş akışı düzeyinde sır yok`);
    for (const [is, b] of Object.entries(isler(m))) {
      const adlar = [...new Set([...b.matchAll(/secrets\.([A-Z0-9_]+)/g)].map((x) => x[1]))].sort();
      if (adlar.length) tablo[`${f}/${is}`] = [b.match(/\n {4}environment:(?: ([a-z-]+)|[^\n]*\n {6}name: ([a-z-]+))/)?.slice(1).find(Boolean) ?? null, ...adlar];
      if (adlar.length) assert.ok(!/actions\/cache|cache: true|cache-provider/.test(b), `${f}/${is}: sır gören işte önbellek yok`);
    }
  }
  assert.deepEqual(tablo, {
    "surum.yml/derle-imzala": ["surum", "SURUM_IMZA_ANAHTARI"],
    "surum.yml/s3-yukle": ["surum", "S3_ACCESS_KEY", "S3_SECRET_KEY"],
    "tv.yml/imzala": ["tv-imza", "TV_IMZA_ANAHTAR_PAROLA", "TV_IMZA_KEYSTORE_B64", "TV_IMZA_PAROLA", "TV_IMZA_TAKMA_AD"],
    "ubden-inceleme.yml/birlestir": ["inceleme", "CODEPILOT_APP_ID", "CODEPILOT_PRIVATE_KEY"],
    "ubden-inceleme.yml/guncelle": ["inceleme", "CODEPILOT_APP_ID", "CODEPILOT_PRIVATE_KEY"],
    "ubden-inceleme.yml/tetikle": [null, "UBDEN_INCELEME_WEBHOOK", "UBDEN_INCELEME_WEBHOOK_TOKEN"],
  });
});

test("iş akışları: yazma izni yalnız sürüm yayınında; varsayılan izin dar; zorunlu denetim adları değişmedi", () => {
  for (const [f, m] of Object.entries(akislar)) {
    assert.match(m, /^permissions:/m, `${f}: iş akışı düzeyinde izin`);
    const yazan = Object.entries(isler(m)).filter(([, b]) => /: write\b|write-all/.test(b)).map(([is]) => is);
    assert.deepEqual(yazan, f === "surum.yml" ? ["yayinla"] : [], f);
    assert.ok(!/: write\b|write-all/.test(m.slice(0, m.indexOf("\njobs:\n"))), f);
  }
  for (const ad of ["Linux (vet, gofmt, sinama)", "Windows (vet, sinama)", "sizinti"]) assert.ok(akislar["sinama.yml"].includes(`\n    name: ${ad}\n`), ad);
  assert.match(akislar["sinama.yml"], /^name: sinama$/m, "ubden-inceleme.yml workflow_run bu ada bağlı");
});

// ---------------------------------------------------------------- sürüm dosyaları: ad kalıbı kurulum betiğiyle aynı
const kurSh = join(github, "..", "sunucu", "pi", "kur.sh"), bashVar = spawnSync("bash", ["-c", "sha256sum --version"]).status === 0;
/** surum.yml'deki bir adımın `run: |` metni. */
const adim = (id) => akislar["surum.yml"].match(new RegExp(`        id: ${id}\\n[\\s\\S]*?        run: \\|\\n((?: {10}.*\\n)+)`))[1].replace(/^ {10}/gm, "");

test("sürüm: merkez iki mimaride derlenir, imzalı bildirime ve SHA256SUMS'a girer; kur.sh kalıbı ikisini de bulur", { skip: !bashVar && "bash yok" }, () => {
  const d = mkdtempSync(join(tmpdir(), "ubden-surum-")).replace(/\\/g, "/");
  // Sahte go: yalnız -o dosyasını yazar (içinde hedef mimari). Sahte imza aracı hiçbir şey yapmaz.
  writeFileSync(`${d}/on.sh`, 'go() { local a; while (($#)); do [ "$1" = -o ] && a=$2; shift; done; echo "$GOOS/$GOARCH" > "$a"; }\nexport -f go\n');
  mkdirSync(`${d}/arac`); writeFileSync(`${d}/arac/imza`, "#!/usr/bin/env bash\nexit 0\n", { mode: 0o755 });
  const r = spawnSync("bash", ["-c", `cd "$(cygpath -u '${d}' 2>/dev/null || echo '${d}')" && export RUNNER_TEMP="$PWD/arac" SURUM=1.2.3 && . ./on.sh && (${adim("derle")}) >&2 && (${adim("ozetler")}) >&2 && cat dist/SHA256SUMS`], { encoding: "utf8" });
  assert.equal(r.status, 0, r.stderr);
  const ozetler = r.stdout.trim().split("\n"), adlar = ozetler.map((s) => s.split(/ [ *]/)[1]);
  for (const mimari of ["arm64", "amd64"]) {
    const ad = `maestro-merkez-1.2.3-linux-${mimari}`;
    assert.deepEqual(adlar.filter((a) => /^maestro-merkez-/.test(a) && a.endsWith(`-linux-${mimari}`)), [ad]);
    assert.equal(readFileSync(`${d}/dist/${ad}`, "utf8").trim(), `linux/${mimari}`);
    assert.ok(akislar["surum.yml"].includes(`--ek "maestro-merkez-\${SURUM}-linux-${mimari}"`), `${mimari} imzalı bildirimde`);
    if (existsSync(kurSh)) {
      const sed = readFileSync(kurSh, "utf8").match(/^\s*AD=\$\((sed -n "s\/.*?SHA256SUMS")/m);
      assert.ok(sed, "kur.sh merkez adını SHA256SUMS'tan okur");
      const b = spawnSync("bash", ["-c", sed[1]], { encoding: "utf8", env: { ...process.env, G: `${d}/dist`, M: mimari } });
      assert.equal(b.stdout.trim(), ad, b.stderr);
    }
  }
  assert.ok(akislar["surum.yml"].indexOf("cp LICENSE NOTICE THIRD_PARTY_NOTICES.md dist/") > akislar["surum.yml"].indexOf("> SHA256SUMS"), "lisans metinleri özet listesinden sonra eklenir");
});
