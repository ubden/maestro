// Korumalı birleştirme: her koşul tek başına engeller; bekleyen CI ertelenir; bayat onay birleştirmez.
import test from "node:test";
import assert from "node:assert/strict";
import { generateKeyPairSync } from "node:crypto";
import { spawnSync } from "node:child_process";
import { mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { BOT, ENGINE_ONAY, VARSAYILAN_ELLE, ayarKur, birlestirmeCi, birlestirmeKarari, durumCoz, durumYorumuBul, engineGorevi, engineOnEki, gecerliIncelemeler, ymlOku } from "../ortak.mjs";
import { BIRLESTIRME_IZNI, YAZMA_IZNI, istemci, yolIzinli } from "../gh-bot.mjs";
import { birlestirmeVerisi, paketKur } from "../pr-paket.mjs";
import { birlestirDenetle, durumGovdesi, planla, yayinla } from "../pr-yayinla.mjs";
import { HEAD1, HEAD2, dosya, ekipli, hamVeri } from "./veri.mjs";

const burada = dirname(fileURLToPath(import.meta.url));
const SABIT = { ajan: "inceleyen-1", tarih: "09.12.2026 17:40" };
const MERGE_SHA = "d".repeat(40);
const onayReview = (sha = HEAD1, ek = {}) => ({ id: 900, user: { login: BOT }, state: "APPROVED", commit_id: sha, submitted_at: "2026-12-09T14:40:00Z", ...ek });
const kucukYama = "@@ -1,4 +1,6 @@\n import { db } from './db';\n+import { z } from 'zod';\n export async function kaydet(girdi) {\n-  return db.insert(girdi);\n+  const veri = z.object({ ad: z.string() }).parse(girdi);\n+  return db.insert(veri);\n }";

/** Her koşulu sağlayan taze veri: küçük, risksiz PR; CI yeşil; botun bu head için onayı var. */
function uygunHam(degis = () => {}) {
  const h = hamVeri({ dosyalar: [dosya("src/api/kaydet.ts", kucukYama)], incelemeler: [onayReview()] });
  h.pr.head.ref = "ekip/ornek/kaydet-dogrulama";
  degis(h);
  h.pr.changed_files = h.dosyalar.length;
  h.ayar.incelemeYml = ekipli(h.ayar.incelemeYml);
  return h;
}
const onayDurumu = (ek = {}) => ({ v: 1, lastReviewedSha: HEAD1, round: 1, lastKarar: "onay", lastGuven: 5, lastReviewUrl: "https://github.com/ubden/ornek/pull/12#pullrequestreview-900", open: [], closed: [], ciReported: [], history: ["09.12.2026 17:40 · tur 1 · ✅ Onay · 0 bulgu"], merge: { durum: "aday", sha: HEAD1 }, ...ek });
function karar(hamDegis, durumEk = {}) {
  const h = uygunHam(hamDegis);
  const p = paketKur(h);
  return birlestirmeKarari({ pr: h.pr, durum: onayDurumu(durumEk), ayar: p.ayar, prSeviye: p.prSeviye, dosyalar: h.dosyalar, kontroller: h.kontroller, durumlar: h.durumlar, incelemeler: h.incelemeler });
}
const kusursuz = (ek = {}) => ({ head: HEAD1, karar: "onay", guven: 5, guven_gerekcesi: "Açık nokta yok; hata yolu testle doğrulandı.", ozet: "PR kaydet işlevine girdi doğrulaması ekliyor; davranış testle örtülü.", bulgular: [], kontroller: ["Hata yolu kaydet.test.ts ile doğrulandı."], ...ek });

function sahteApi(taze) {
  const cagrilar = [];
  const api = {
    depo: "ubden/ornek", yazma: true, cagrilar, birlestirmeler: [],
    async yaz(m, yol, govde) {
      cagrilar.push(`${m} ${yol}`);
      if (yol.endsWith("/reviews")) return { id: 900, html_url: "https://github.com/ubden/ornek/pull/12#pullrequestreview-900", user: { login: BOT } };
      api.durumGovdesi = govde.body;
      return { id: 9001, html_url: "https://github.com/ubden/ornek/pull/12#issuecomment-9001", user: { login: BOT } };
    },
    async sayfala() { return []; },
    async graphql() { return {}; },
    async birlestir(istek) { cagrilar.push("BIRLESTIR"); api.birlestirmeler.push(istek); if (api.birlestirHatasi) throw api.birlestirHatasi; return { sha: MERGE_SHA, dalSilindi: !!istek.silinecekDal, dalHatasi: null }; },
    // durum yorumunu yazmadan önce yeniden okuma (birlestirDenetle): varsayılan olarak okunanla aynı; api.yorumDegisti ile başka iş yazmış olur
    async get() { return { body: api.yorumDegisti ?? durumYorumuBul(api.sonHam?.yorumlar)?.body }; },
  };
  const veriAl = async () => { cagrilar.push("TAZE VERI"); api.sonHam = typeof taze === "function" ? taze() : taze; return api.sonHam; };
  return { api, veriAl };
}

test("tüm koşullar sağlanınca birleştirme kararı çıkar", () => {
  assert.deepEqual(karar(), { birlestir: true, bekle: false, nedenler: [] });
});

test("her koşul tek başına birleştirmeyi engeller", () => {
  const engeller = [
    ["karar onay değil", null, { lastKarar: "yorum" }, /karar onay değil/],
    ["güven 5 değil", null, { lastGuven: 4 }, /güven 4\/5/],
    ["güven kayıtlı değil (eski durum)", null, { lastGuven: undefined }, /güven \?\/5/],
    ["açık bulgu (not bile olsa)", null, { open: [{ kimlik: "B9", onem: "not", kategori: "Bakım", yer: "a.ts:1", baslik: "küçük not" }] }, /1 açık bulgu/],
    ["head ilerledi (onay yeni head'e verilmiş görünse bile durum eski commit'te)", (h) => { h.pr.head.sha = HEAD2; h.incelemeler = [onayReview(HEAD2)]; }, {}, /onaydan sonra yeni commit geldi/],
    ["botun onayı başka commit'e", (h) => { h.incelemeler = [onayReview(HEAD2)]; }, {}, /botun bu head için onay review'u yok/],
    ["botun onay review'u yok", (h) => { h.incelemeler = []; }, {}, /botun bu head için onay review'u yok/],
    ["botun onayı geri çekilmiş", (h) => { h.incelemeler = [onayReview(), onayReview(HEAD1, { id: 901, state: "DISMISSED", submitted_at: "2026-12-09T15:00:00Z" })]; }, {}, /botun bu head için onay review'u yok/],
    ["taslak", (h) => { h.pr.draft = true; }, {}, /taslak/],
    ["PR kapalı", (h) => { h.pr.state = "closed"; }, {}, /PR açık değil/],
    ["çakışma (mergeable false)", (h) => { h.pr.mergeable = false; h.pr.mergeable_state = "dirty"; }, {}, /çakışma var/],
    ["dal gerideyse", (h) => { h.pr.mergeable_state = "behind"; }, {}, /dal ana dalın gerisinde/],
    ["dal koruması engelliyor", (h) => { h.pr.mergeable_state = "blocked"; }, {}, /dal koruması engelliyor/],
    ["check run başarısız", (h) => { h.kontroller[1].conclusion = "failure"; }, {}, /CI kırmızı \(test\)/],
    ["check run iptal", (h) => { h.kontroller[1].conclusion = "cancelled"; }, {}, /CI kırmızı/],
    ["commit status başarısız", (h) => { h.durumlar = [{ context: "ci/dis", state: "failure" }]; }, {}, /CI kırmızı \(ci\/dis\)/],
    ["depoda CI yok", (h) => { h.kontroller = []; }, {}, /depoda CI yok/],
    ["yalnız kendi işimiz var (gerçek CI yok)", (h) => { h.kontroller = [{ id: 1, name: "ubden-inceleme", status: "completed", conclusion: "success", app: { slug: "github-actions" } }]; }, {}, /depoda CI yok/],
    ["yalnız atlanan denetimler (gerçek başarı yok)", (h) => { h.kontroller = [{ id: 1, name: "build", status: "completed", conclusion: "skipped", app: { slug: "github-actions" } }]; }, {}, /depoda CI yok/],
    ["başka inceleyen değişiklik istiyor", (h) => { h.incelemeler.push({ id: 5, user: { login: "sahip" }, state: "CHANGES_REQUESTED", commit_id: HEAD1, submitted_at: "2026-12-09T14:00:00Z" }); }, {}, /sahip değişiklik istiyor/],
    ["hedef varsayılan dal değil", (h) => { h.pr.base.ref = "release/1.x"; }, {}, /hedef dal varsayılan dal değil/],
    ["varsayılan dal bilinmiyor", (h) => { delete h.pr.base.repo.default_branch; }, {}, /hedef dal varsayılan dal değil/],
    ["çatal PR'ı", (h) => { h.pr.head.repo.full_name = "disari/ornek"; }, {}, /çatal \(fork\) PR'ı/],
    ["birlestirme-yok etiketi", (h) => { h.pr.labels.push({ name: "birlestirme-yok" }); }, {}, /birlestirme-yok etiketi/],
    ["derin seviye (dağıtım yolu)", (h) => { h.dosyalar.push(dosya("deploy/deploy.sh", "@@ -1 +1 @@\n+x")); }, {}, /derin seviye/],
    ["derin seviye (compose)", (h) => { h.dosyalar.push(dosya("docker-compose.yml", "@@ -1 +1 @@\n+x")); }, {}, /derin seviye/],
    ["derin seviye (migration)", (h) => { h.dosyalar.push(dosya("db/migrations/0005_add.sql", "@@ -1 +1 @@\n+x")); }, {}, /derin seviye/],
    ["derin seviye (auth)", (h) => { h.dosyalar.push(dosya("src/auth/guard.ts", "@@ -1 +1 @@\n+x")); }, {}, /derin seviye/],
    ["derin seviye (inceleme kuralları)", (h) => { h.dosyalar.push(dosya("REVIEW.md", "@@ -1 +1 @@\n+x")); }, {}, /derin seviye/],
    ["depo ayarı kapalı", (h) => { h.ayar.incelemeYml = "birlestir:\n  etkin: false\n"; }, {}, /depo ayarında birleştirme kapalı/],
  ];
  for (const [ad, hamDegis, durumEk, beklenen] of engeller) {
    const k = karar(hamDegis ?? (() => {}), durumEk);
    assert.equal(k.birlestir, false, ad); assert.equal(k.bekle, false, `${ad}: ertelenmez, engellenir`);
    assert.equal(k.nedenler.length, 1, `${ad}: tek neden beklenir, gelen ${k.nedenler.join(" | ")}`);
    assert.match(k.nedenler[0], beklenen, ad);
  }
});

test("bekleyen CI ve hesaplanmamış birleştirilebilirlik: engel değil, erteleme", () => {
  const b1 = karar((h) => { h.kontroller[1] = { ...h.kontroller[1], status: "in_progress", conclusion: null }; });
  assert.deepEqual(b1, { birlestir: false, bekle: true, nedenler: ["CI bekleniyor"] });
  assert.deepEqual(karar((h) => { h.durumlar = [{ context: "ci/dis", state: "pending" }]; }).nedenler, ["CI bekleniyor"]);
  const b2 = karar((h) => { h.pr.mergeable = null; h.pr.mergeable_state = "unknown"; });
  assert.deepEqual(b2, { birlestir: false, bekle: true, nedenler: ["birleştirilebilirlik hesaplanıyor"] });
  const b3 = karar((h) => { h.pr.mergeable_state = "blocked"; h.kontroller[1] = { ...h.kontroller[1], status: "queued", conclusion: null }; });
  assert.deepEqual(b3.nedenler, ["CI bekleniyor"], "zorunlu denetim beklerken 'blocked' engel sayılmaz");
  const b4 = karar((h) => { h.kontroller[1].conclusion = "failure"; h.kontroller[0] = { ...h.kontroller[0], status: "in_progress", conclusion: null }; });
  assert.equal(b4.bekle, false, "kırmızı varken beklenmez"); assert.match(b4.nedenler[0], /CI kırmızı/);
  assert.equal(karar((h) => { h.kontroller.push({ id: 9, name: "lint", status: "completed", conclusion: "neutral", app: {} }, { id: 10, name: "e2e", status: "completed", conclusion: "skipped", app: {} }); h.durumlar = [{ context: "ci/dis", state: "success" }]; }).birlestir, true, "neutral ve skipped geçer");
  assert.deepEqual(birlestirmeCi([{ id: 1, name: "test", status: "completed", conclusion: "failure" }, { id: 2, name: "test", status: "completed", conclusion: "success" }], []).durum, "yesil", "aynı adın son koşusu geçerlidir");
});

test("derin istisnası: oto-birlestir etiketi ya da depo ayarı açar; etiketle seviye hafifletilemez", () => {
  const derin = (h) => { h.dosyalar.push(dosya("deploy/deploy.sh", "@@ -1 +1 @@\n+x")); };
  assert.equal(karar(derin).birlestir, false);
  assert.equal(karar((h) => { derin(h); h.pr.labels.push({ name: "oto-birlestir" }); }).birlestir, true);
  assert.equal(karar((h) => { derin(h); h.ayar.incelemeYml = "birlestir: {derin: true}\n"; }).birlestir, true);
  assert.equal(karar((h) => { derin(h); h.ayar.incelemeYml = "birlestir:\n  derin: true\n"; }).birlestir, true);
  assert.equal(karar((h) => { derin(h); h.ayar.incelemeYml = "birlestir: {derin: false}\n"; }).birlestir, false);
  assert.equal(karar((h) => { derin(h); h.pr.labels.push({ name: "inceleme-hafif" }); }).birlestir, false);
  assert.equal(karar((h) => { derin(h); h.pr.labels.push({ name: "oto-birlestir" }, { name: "birlestirme-yok" }); }).birlestir, false, "birlestirme-yok her şeyi ezer");
  assert.equal(karar((h) => { h.pr.labels.push({ name: "inceleme-derin" }); }).birlestir, false, "etiketle derin yapılan PR sahibe kalır");
  // artımlı turun küçük farkı derin bir PR'ı hafifletmez: seviye PR'ın tamamına göre
  const h = uygunHam((x) => { derin(x); x.karsilastirma = { status: "ahead", files: [dosya("src/api/kaydet.ts", "@@ -1 +1 @@\n+y")] }; });
  const p = paketKur(h);
  assert.equal(p.prSeviye, "derin");
});

test("depo anahtarı: birlestir.etkin varsayılan açık, derin varsayılan kapalı; satır içi eşlem okunur", () => {
  const TABAN = { yazarlar: [], elleYollar: VARSAYILAN_ELLE, engineOnay: null, engineOnayZorunlu: false };
  assert.deepEqual(ayarKur().birlestir, { ...TABAN, etkin: true, derin: false });
  assert.deepEqual(ymlOku("birlestir: {etkin: false, derin: true}"), { birlestir: { etkin: "false", derin: "true" } });
  assert.deepEqual(ayarKur({ incelemeYml: "birlestir: {etkin: false}" }).birlestir, { ...TABAN, etkin: false, derin: false });
  assert.deepEqual(ayarKur({ incelemeYml: "birlestir:\n  etkin: False\n  derin: TRUE\n" }).birlestir, { ...TABAN, etkin: false, derin: true });
  assert.equal(karar((h) => { h.ayar.incelemeYml = "birlestir: {etkin: false}"; h.pr.labels.push({ name: "oto-birlestir" }); }).birlestir, false, "kapalıyken etiket açamaz");
});

// ---------------------------------------------------------------- Engine onayı (ubden/engine-onay commit durumu)
test("Engine onayı: depo ayarı ve görev ön eki", () => {
  assert.equal(ayarKur({ incelemeYml: "birlestir:\n  engine_onay: grv\n" }).birlestir.engineOnay, "GRV");
  for (const v of ["false", "", "yok", "off", "no", "0", "hayır", "kapalı"]) assert.equal(ayarKur({ incelemeYml: `birlestir: {engine_onay: ${v}}` }).birlestir.engineOnay, null, v);
  // "Açık" sözleri ön ek DEĞİLDİR; ön ek yazılmamış ya da anlaşılmamışsa "" (numara aranamaz, birleşme durur)
  for (const v of ["evet", "Evet", "acik", "açık", "yes", "on", "ON", "true", "1", true, 1, "1x", "ÇOK-UZUN-ÖN-EK", "a"]) assert.equal(engineOnEki(v), "", String(v));
  for (const v of [null, undefined, false, 0]) assert.equal(engineOnEki(v), null, String(v));
  const pr = (title, ref = "ekip/x") => ({ title, head: { ref } });
  assert.equal(engineGorevi(pr("GRV-240 Tasarım değişkenleri"), "GRV"), "GRV-240");
  assert.equal(engineGorevi(pr("Renk sözleşmesi", "ekip/GRV-239-renk"), "GRV"), "GRV-239");
  assert.equal(engineGorevi(pr("GRV-241 · Hologram", "tasarim/hologram"), "GRV"), "GRV-241");
  assert.equal(engineGorevi(pr("grv-12: küçük"), "GRV"), "GRV-12");
  for (const t of ["XGRV-12", "GRV-0", "GRV-", "Bakım", "GRV-12345678"]) assert.equal(engineGorevi(pr(t), "GRV"), null, t);
  assert.equal(engineGorevi(pr("GRV-240"), null), null, "ayar kapalı");
});

test("Engine onayı: durum yoksa ya da pending ise bekler, success ise birleşir, failure engeldir; ayar kapalıyken eski davranış", () => {
  const acik = (h) => { h.ayar.incelemeYml = "birlestir: {engine_onay: GRV}\n"; h.pr.title = "GRV-240 Tasarım değişkenleri"; };
  const engine = (state) => (h) => { acik(h); h.durumlar = [{ context: ENGINE_ONAY, state }]; };
  // CI yeşil, bot onayladı, son onay bekliyor (pending) → birleşmez, "CI bekleniyor"da kalır (onay gelince yeniden denenir)
  assert.deepEqual(karar(engine("pending")), { birlestir: false, bekle: true, nedenler: ["CI bekleniyor", "Engine onayı bekleniyor (ubden/engine-onay)"] });
  // PR açılır açılmaz, durum yazılmadan: yine bekler (yarış kapanır)
  assert.deepEqual(karar(acik), { birlestir: false, bekle: true, nedenler: ["CI bekleniyor", "Engine onayı bekleniyor (ubden/engine-onay henüz yazılmadı)"] });
  assert.deepEqual(karar(engine("success")), { birlestir: true, bekle: false, nedenler: [] });
  assert.match(karar(engine("failure")).nedenler[0], /CI kırmızı \(ubden\/engine-onay\)/, "failure engeldir: aynı head bir daha denenmez");
  // ayar kapalı: durum yoksa birleşir (eski davranış); Engine'e bağlı olmayan PR ayar açıkken de beklemez
  assert.equal(karar((h) => { h.pr.title = "GRV-240 Başlık"; }).birlestir, true);
  assert.equal(karar((h) => { acik(h); h.pr.title = "Bakım: bağımlılık"; }).birlestir, true);
  // durum pending ise ayar kapalıyken de bekler (her commit durumu success olmalı: koşul 13)
  assert.equal(karar((h) => { h.durumlar = [{ context: ENGINE_ONAY, state: "pending" }]; }).bekle, true);
});

test("Engine onayı gerçek CI sayılmaz: tek başına success 'depoda CI yok'tur, pending / failure yine engeller", () => {
  assert.deepEqual(birlestirmeCi([], [{ context: ENGINE_ONAY, state: "success" }]), { durum: "yok", bekleyen: [], kirmizi: [], basarili: 0 });
  assert.equal(birlestirmeCi([], [{ context: "ci/dis", state: "success" }, { context: ENGINE_ONAY, state: "success" }]).basarili, 1);
  const yalnizEngine = (h) => { h.ayar.incelemeYml = "birlestir: {engine_onay: GRV}\n"; h.pr.title = "GRV-240 Başlık"; h.kontroller = []; h.durumlar = [{ context: ENGINE_ONAY, state: "success" }]; };
  assert.deepEqual(karar(yalnizEngine).nedenler, ["depoda CI yok"], "gerçek denetim yokken Engine success'i PR'ı birleştirmez");
  assert.equal(karar((h) => { yalnizEngine(h); h.kontroller = [{ id: 1, name: "ubden-inceleme", status: "completed", conclusion: "success", app: {} }]; }).birlestir, false, "kendi işimiz + Engine de CI değildir");
  assert.equal(birlestirmeCi([], [{ context: ENGINE_ONAY, state: "pending" }]).durum, "bekliyor");
  assert.equal(birlestirmeCi([{ id: 1, name: "test", status: "completed", conclusion: "success" }], [{ context: ENGINE_ONAY, state: "failure" }]).durum, "kirmizi");
});

test("Engine onayı: bekleyen birleştirme 'bekliyor' yazılır; Engine onayı gelince modelsiz yol birleştirir", async () => {
  const bekler = (h) => { h.ayar.incelemeYml = "birlestir: {engine_onay: GRV}\n"; h.pr.title = "GRV-240 Başlık"; h.durumlar = [{ context: ENGINE_ONAY, state: "pending" }]; };
  const { api, veriAl } = sahteApi(() => uygunHam(bekler));
  const c = await yayinla(api, 12, planla(kusursuz(), paketKur(uygunHam(bekler)), SABIT), { veriAl });
  assert.equal(c.birlestirme.durum, "bekliyor"); assert.equal(api.birlestirmeler.length, 0);
  const durumYorumu = { id: 9001, user: { login: BOT }, body: api.durumGovdesi };
  const onay = sahteApi(() => uygunHam((h) => { bekler(h); h.durumlar = [{ context: ENGINE_ONAY, state: "success" }]; h.yorumlar = [durumYorumu]; }));
  const d = await birlestirDenetle(onay.api, 12, { veriAl: onay.veriAl, tarih: SABIT.tarih });
  assert.equal(d.birlestirme, "birlestirildi"); assert.equal(onay.api.birlestirmeler.length, 1);
});

test("geçerli review: kişi başına son karar; yorum (COMMENTED) kararı değiştirmez", () => {
  const g = gecerliIncelemeler([
    { id: 1, user: { login: "sahip" }, state: "CHANGES_REQUESTED", submitted_at: "2026-12-09T10:00:00Z" },
    { id: 2, user: { login: "sahip" }, state: "APPROVED", submitted_at: "2026-12-09T11:00:00Z" },
    { id: 3, user: { login: "sahip" }, state: "COMMENTED", submitted_at: "2026-12-09T12:00:00Z" },
  ]);
  assert.equal(g.get("sahip").state, "APPROVED");
  assert.equal(karar((h) => { h.incelemeler.push({ id: 1, user: { login: "sahip" }, state: "CHANGES_REQUESTED", submitted_at: "2026-12-09T10:00:00Z" }, { id: 2, user: { login: "sahip" }, state: "APPROVED", submitted_at: "2026-12-09T11:00:00Z" }); }).birlestir, true, "geri alınmış değişiklik isteği engellemez");
});

test("yayın: kusursuz incelemede onaydan sonra taze veriyle denetler ve squash birleştirir; ekip/ dalını siler", async () => {
  const { api, veriAl } = sahteApi(() => uygunHam());
  const plan = planla(kusursuz(), paketKur(uygunHam((h) => { h.incelemeler = []; })), SABIT);
  assert.equal(plan.review.event, "APPROVE"); assert.deepEqual(plan.yeniDurum.merge, { durum: "aday", sha: HEAD1 });
  const c = await yayinla(api, 12, plan, { veriAl });
  assert.deepEqual(api.cagrilar, ["POST repos/ubden/ornek/pulls/12/reviews", "TAZE VERI", "BIRLESTIR", "POST repos/ubden/ornek/issues/12/comments"], "önce review, sonra taze veri, sonra birleştirme, en son durum");
  assert.deepEqual(api.birlestirmeler, [{ pr: 12, sha: HEAD1, baslik: "Dağıtımda geri alma ve girdi doğrulama (#12)", silinecekDal: "ekip/ornek/kaydet-dogrulama" }]);
  assert.deepEqual(c.birlestirme, { durum: "birlestirildi", sha: MERGE_SHA, dalSilindi: true });
  assert.match(api.durumGovdesi, /\*\*Ubden Code Review\*\* — ✅ Birleştirildi `ddddddd` · \[son inceleme\]/);
  const d = durumCoz(api.durumGovdesi);
  assert.equal(d.merge.durum, "birlestirildi"); assert.equal(d.merge.mergeSha, MERGE_SHA);
  assert.equal(d.history[0], "09.12.2026 17:40 · ✅ Birleştirildi `ddddddd` · dal silindi");
});

test("yayın: ekip/ ile başlamayan dal silinmez", async () => {
  const { api, veriAl } = sahteApi(() => uygunHam((h) => { h.pr.head.ref = "feat/kaydet"; }));
  await yayinla(api, 12, planla(kusursuz(), paketKur(uygunHam()), SABIT), { veriAl });
  assert.equal(api.birlestirmeler[0].silinecekDal, null);
  const tuhaf = sahteApi(() => uygunHam((h) => { h.pr.head.ref = "ekip/a b;rm"; }));
  await yayinla(tuhaf.api, 12, planla(kusursuz(), paketKur(uygunHam()), SABIT), { veriAl: tuhaf.veriAl });
  assert.equal(tuhaf.api.birlestirmeler[0].silinecekDal, null, "beklenmeyen karakterli dal adı silinmez");
});

test("yayın: modelin sözü yetmez; kusursuz olmayan sonuçta taze veri bile istenmez, birleştirme yok", async () => {
  const durumlar = [
    [kusursuz({ guven: 4 }), /✅ Onaylandı; güven 4\/5, birleştirme sahibinde/],
    [kusursuz({ bulgular: [{ onem: "not", kategori: "Bakım", yer: "src/api/kaydet.ts:2", baslik: "Şema modül düzeyine alınabilir", govde: "Her çağrıda yeniden kuruluyor." }] }), /✅ Onaylandı; 1 açık bulgu, birleştirme sahibinde/],
    [kusursuz({ karar: "yorum", guven: 3 }), /💬 Yorum bırakıldı/],
  ];
  for (const [s, beklenen] of durumlar) {
    const { api, veriAl } = sahteApi(() => uygunHam());
    const c = await yayinla(api, 12, planla(s, paketKur(uygunHam()), SABIT), { veriAl });
    assert.ok(!api.cagrilar.includes("TAZE VERI") && !api.cagrilar.includes("BIRLESTIR"));
    assert.equal(c.birlestirme.durum, "yok"); assert.match(api.durumGovdesi, beklenen);
  }
  // önceki turdan açık kalan bulgu kapananlar'da yoksa: model "onay, 5/5, bulgu yok" dese de birleştirme yok
  const onceki = hamVeri({ dosyalar: [dosya("src/api/kaydet.ts", kucukYama)], yorumlar: [{ id: 9001, user: { login: BOT }, body: durumGovdesi(onayDurumu({ lastKarar: "yorum", lastGuven: 3, merge: null, open: [{ kimlik: "B2", onem: "duzeltilmeli", kategori: "Test", yer: "src/api/kaydet.ts:5", baslik: "Geçersiz girdi testi yok" }] }), { ci: "yesil", tarih: SABIT.tarih }) }], karsilastirma: { status: "ahead", files: [] } });
  onceki.pr.head.sha = HEAD2;
  const { api, veriAl } = sahteApi(() => uygunHam());
  const c = await yayinla(api, 12, planla(kusursuz({ head: HEAD2 }), paketKur(onceki), SABIT), { veriAl });
  assert.equal(c.birlestirme.durum, "yok"); assert.match(c.birlestirme.neden, /1 açık bulgu/); assert.ok(!api.cagrilar.includes("BIRLESTIR"));
});

test("yayın: model kusursuz dese de taze veri koşulu bozuyorsa birleştirme yok ve neden durum yorumunda", async () => {
  const dene = async (degis) => { const { api, veriAl } = sahteApi(() => uygunHam(degis)); const c = await yayinla(api, 12, planla(kusursuz(), paketKur(uygunHam()), SABIT), { veriAl }); return { api, c }; };
  const a = await dene((h) => { h.incelemeler.push({ id: 5, user: { login: "sahip" }, state: "CHANGES_REQUESTED", commit_id: HEAD1, submitted_at: "2026-12-09T14:00:00Z" }); });
  assert.ok(!a.api.cagrilar.includes("BIRLESTIR")); assert.match(a.api.durumGovdesi, /✅ Onaylandı; sahip değişiklik istiyor, birleştirme sahibinde/);
  const b = await dene((h) => { h.dosyalar.push(dosya("deploy/deploy.sh", "@@ -1 +1 @@\n+x")); });
  assert.ok(!b.api.cagrilar.includes("BIRLESTIR")); assert.match(b.api.durumGovdesi, /✅ Onaylandı; derin seviye, birleştirme sahibinde/);
  const c = await dene((h) => { h.kontroller = []; });
  assert.match(c.api.durumGovdesi, /✅ Onaylandı; depoda CI yok, birleştirme sahibinde/);
  const d = await dene((h) => { h.pr.head.sha = HEAD2; });
  assert.ok(!d.api.cagrilar.includes("BIRLESTIR")); assert.match(d.c.birlestirme.neden, /onaydan sonra yeni commit geldi/);
  const e = await dene((h) => { h.pr.mergeable = null; h.pr.mergeable_state = "unknown"; });
  assert.equal(e.c.birlestirme.durum, "yok", "CI dışı belirsizlik ertelenmez (sonradan tetikleyen olmaz)"); assert.match(e.c.birlestirme.neden, /birleştirilebilirlik hesaplanamadı/);
});

test("yayın: GitHub birleştirmeyi reddederse (409, dal koruması) inceleme yine tamamlanır, neden yazılır", async () => {
  const { api, veriAl } = sahteApi(() => uygunHam());
  api.birlestirHatasi = Object.assign(new Error("GITHUB HATASI: PUT /repos/ubden/ornek/pulls/12/merge: 409 Head branch was modified"), { kod: "GITHUB HATASI", durum: 409 });
  const c = await yayinla(api, 12, planla(kusursuz(), paketKur(uygunHam()), SABIT), { veriAl });
  assert.equal(c.birlestirme.durum, "yok"); assert.match(c.birlestirme.neden, /GitHub birleştirmeyi reddetti \(.*409/);
  assert.equal(api.cagrilar.at(-1), "POST repos/ubden/ornek/issues/12/comments");
  const kimlik = sahteApi(() => uygunHam());
  kimlik.api.birlestirHatasi = Object.assign(new Error("KIMLIK HATASI: x"), { kod: "KIMLIK HATASI" });
  await assert.rejects(yayinla(kimlik.api, 12, planla(kusursuz(), paketKur(uygunHam()), SABIT), { veriAl: kimlik.veriAl }), /KIMLIK HATASI/);
});

test("bekleyen CI: onay anında beklemez, durumu 'bekliyor' yazar; CI bitince modelsiz yol birleştirir", async () => {
  const bekleyen = (h) => { h.kontroller[1] = { ...h.kontroller[1], status: "in_progress", conclusion: null }; };
  const { api, veriAl } = sahteApi(() => uygunHam(bekleyen));
  const c = await yayinla(api, 12, planla(kusursuz(), paketKur(uygunHam(bekleyen)), SABIT), { veriAl });
  assert.ok(!api.cagrilar.includes("BIRLESTIR")); assert.equal(api.cagrilar.filter((x) => x === "TAZE VERI").length, 1, "tek okuma; yoklama (polling) yok");
  assert.deepEqual(c.birlestirme, { durum: "bekliyor", neden: "CI bekleniyor" });
  assert.match(api.durumGovdesi, /⏳ Onaylandı, CI bekleniyor \(yeşil olunca kendiliğinden birleştirilir\)/);
  const saklanan = durumCoz(api.durumGovdesi);
  assert.deepEqual(saklanan.merge, { durum: "bekliyor", sha: HEAD1, neden: "CI bekleniyor" }); assert.equal(saklanan.lastGuven, 5);

  // CI hâlâ sürüyor: hiçbir şey yazılmaz
  const durumYorumu = { id: 9001, user: { login: BOT }, body: api.durumGovdesi };
  const surer = sahteApi(() => uygunHam((h) => { bekleyen(h); h.yorumlar = [durumYorumu]; }));
  assert.deepEqual(await birlestirDenetle(surer.api, 12, { tarih: "09.12.2026 17:55", veriAl: surer.veriAl }), { birlestirme: "bekliyor", neden: "CI bekleniyor" });
  assert.deepEqual(surer.api.cagrilar, ["TAZE VERI"]);

  // CI yeşil: model koşusu olmadan birleştirir ve durum yorumunu yerinde günceller
  const yesil = sahteApi(() => uygunHam((h) => { h.yorumlar = [durumYorumu]; }));
  const s = await birlestirDenetle(yesil.api, 12, { tarih: "09.12.2026 17:58", veriAl: yesil.veriAl });
  assert.deepEqual(yesil.api.cagrilar, ["TAZE VERI", "BIRLESTIR", "PATCH repos/ubden/ornek/issues/comments/9001"]);
  assert.deepEqual(yesil.api.birlestirmeler[0], { pr: 12, sha: HEAD1, baslik: "Dağıtımda geri alma ve girdi doğrulama (#12)", silinecekDal: "ekip/ornek/kaydet-dogrulama" });
  assert.equal(s.birlestirme, "birlestirildi"); assert.equal(s.sha, MERGE_SHA);
  assert.match(yesil.api.durumGovdesi, /✅ Birleştirildi `ddddddd`/);
  assert.equal(durumCoz(yesil.api.durumGovdesi).history[0], "09.12.2026 17:58 · ✅ Birleştirildi `ddddddd` · dal silindi");

  // CI kırmızı bitti: birleştirmez, bekleme kalkar, neden yazılır
  const kirmizi = sahteApi(() => uygunHam((h) => { h.kontroller[1].conclusion = "failure"; h.yorumlar = [durumYorumu]; }));
  const k = await birlestirDenetle(kirmizi.api, 12, { veriAl: kirmizi.veriAl });
  assert.ok(!kirmizi.api.cagrilar.includes("BIRLESTIR")); assert.equal(k.birlestirme, "yok"); assert.match(k.neden, /CI kırmızı \(test\)/);
  assert.equal(durumCoz(kirmizi.api.durumGovdesi).merge.durum, "yok");
});

test("bayat onay: head ilerlediyse modelsiz yol birleştirmez", async () => {
  const bekleyenDurum = { id: 9001, user: { login: BOT }, body: durumGovdesi(onayDurumu({ merge: { durum: "bekliyor", sha: HEAD1, neden: "CI bekleniyor" } }), { ci: "bekliyor", tarih: SABIT.tarih }) };
  const ileri = sahteApi(() => uygunHam((h) => { h.pr.head.sha = HEAD2; h.incelemeler = [onayReview(HEAD1)]; h.yorumlar = [bekleyenDurum]; }));
  const s = await birlestirDenetle(ileri.api, 12, { veriAl: ileri.veriAl });
  assert.ok(!ileri.api.cagrilar.includes("BIRLESTIR"));
  assert.equal(s.birlestirme, "yok"); assert.match(s.neden, /onaydan sonra yeni commit geldi/);
  assert.match(ileri.api.durumGovdesi, /✅ Onaylandı; onaydan sonra yeni commit geldi; botun bu head için onay review'u yok, birleştirme sahibinde/);
  // yeni head'e başkası onay verse de botun onayı o commit'e değil
  const baskasi = sahteApi(() => uygunHam((h) => { h.pr.head.sha = HEAD2; h.incelemeler = [onayReview(HEAD1), { id: 7, user: { login: "sahip" }, state: "APPROVED", commit_id: HEAD2, submitted_at: "2026-12-09T16:00:00Z" }]; h.yorumlar = [bekleyenDurum]; }));
  await birlestirDenetle(baskasi.api, 12, { veriAl: baskasi.veriAl });
  assert.ok(!baskasi.api.cagrilar.includes("BIRLESTIR"));
});

test("modelsiz yol (Ö4): okuduktan sonra durum yorumunu başka iş yazdıysa 'birleşmedi' kaydı onu ezmez; birleşme yine yazılır", async () => {
  const bekleyenDurum = { id: 9001, user: { login: BOT }, body: durumGovdesi(onayDurumu({ merge: { durum: "bekliyor", sha: HEAD1, neden: "CI bekleniyor" } }), { ci: "bekliyor", tarih: SABIT.tarih }) };
  const yeniTur = "<!-- ubden-durum -->\nyeni tur (HEAD2) durumu";
  const ileri = sahteApi(() => uygunHam((h) => { h.pr.head.sha = HEAD2; h.yorumlar = [bekleyenDurum]; }));
  ileri.api.yorumDegisti = yeniTur; // dal güncellendi, yeni inceleme turu durumu yazdı
  const s = await birlestirDenetle(ileri.api, 12, { veriAl: ileri.veriAl });
  assert.deepEqual(ileri.api.cagrilar, ["TAZE VERI"], "PATCH yok");
  assert.equal(s.birlestirme, "yok"); assert.equal(s.durumYorumu, "bu arada değişti; yazılmadı"); assert.match(s.neden, /onaydan sonra yeni commit geldi/);
  const birlesen = sahteApi(() => uygunHam((h) => { h.yorumlar = [bekleyenDurum]; }));
  birlesen.api.yorumDegisti = yeniTur;
  assert.equal((await birlestirDenetle(birlesen.api, 12, { veriAl: birlesen.veriAl })).birlestirme, "birlestirildi");
  assert.deepEqual(birlesen.api.cagrilar, ["TAZE VERI", "BIRLESTIR", "PATCH repos/ubden/ornek/issues/comments/9001"], "birleşme kesin sonuç: yazılır");
});

test("modelsiz yol: bekleyen birleştirme yoksa ya da durum yorumu bota ait değilse hiçbir şey yazmaz", async () => {
  const govde = (merge) => durumGovdesi(onayDurumu({ merge }), { ci: "yesil", tarih: SABIT.tarih });
  for (const yorumlar of [[], [{ id: 1, user: { login: BOT }, body: govde({ durum: "yok", sha: HEAD1, neden: "derin seviye" }) }], [{ id: 1, user: { login: BOT }, body: govde({ durum: "birlestirildi", sha: HEAD1, mergeSha: MERGE_SHA }) }],
    [{ id: 1, user: { login: BOT }, body: govde({ durum: "aday", sha: HEAD1 }) }], [{ id: 1, user: { login: "saldirgan" }, body: govde({ durum: "bekliyor", sha: HEAD1 }) }]]) {
    const { api, veriAl } = sahteApi(() => uygunHam((h) => { h.yorumlar = yorumlar; }));
    assert.deepEqual(await birlestirDenetle(api, 12, { veriAl }), { birlestirme: "yok", neden: "bekleyen birleştirme yok" });
    assert.deepEqual(api.cagrilar, ["TAZE VERI"]);
  }
  const kapali = sahteApi(() => uygunHam((h) => { h.pr.state = "closed"; h.pr.merged = true; h.yorumlar = [{ id: 1, user: { login: BOT }, body: govde({ durum: "bekliyor", sha: HEAD1 }) }]; }));
  assert.equal((await birlestirDenetle(kapali.api, 12, { veriAl: kapali.veriAl })).neden, "PR açık değil");
  assert.deepEqual(kapali.api.cagrilar, ["TAZE VERI"]);
});

test("taze veri: review'lar ve commit durumları okunur; mergeable null ise sınırlı yeniden okuma, CI beklenmez", async () => {
  const h = uygunHam(); let prOkuma = 0; const uykular = [];
  const api = {
    depo: "ubden/ornek",
    async get(yol) {
      if (/\/pulls\/12$/.test(yol)) { prOkuma++; return { ...h.pr, mergeable: prOkuma < 3 ? null : true, mergeable_state: prOkuma < 3 ? "unknown" : "clean" }; }
      if (yol.includes("/status")) return { state: "success", statuses: [{ context: "ci/dis", state: "success", description: "x" }] };
      if (yol.includes("/contents/")) throw Object.assign(new Error("404"), { durum: 404 });
      throw new Error(`beklenmeyen GET ${yol}`);
    },
    async sayfala(yol, anahtar) {
      if (yol.endsWith("/files")) return h.dosyalar;
      if (yol.endsWith("/reviews")) return [{ ...onayReview(), body: "gövde", html_url: "x" }];
      if (anahtar === "check_runs") return h.kontroller;
      return [];
    },
  };
  const v = await birlestirmeVerisi(api, 12, { uyu: async (ms) => { uykular.push(ms); } });
  assert.deepEqual(v.incelemeler, [{ id: 900, user: { login: BOT }, state: "APPROVED", commit_id: HEAD1, submitted_at: "2026-12-09T14:40:00Z" }]);
  assert.deepEqual(v.durumlar, [{ context: "ci/dis", state: "success", description: "x" }], "açıklama: Engine onayının 'ajan çalışıyor' ayrımı için");
  assert.equal(v.pr.mergeable, true); assert.equal(v.pr.base.repo.default_branch, "main");
  assert.deepEqual(uykular, [1500, 3000]); assert.equal(prOkuma, 3);
});

// ---------------------------------------------------------------- gh-bot: korumalı birleştirme yolu
const { privateKey } = generateKeyPairSync("rsa", { modulusLength: 2048 });
const PEM = privateKey.export({ type: "pkcs8", format: "pem" });
function sahteGitHub({ merged = true, depolar = ["ubden/ornek"] } = {}) {
  const cagrilar = []; let sayac = 0;
  const fetchImpl = async (url, init) => {
    const yol = url.replace("https://api.github.com", "");
    const govde = init.body ? JSON.parse(init.body) : null;
    cagrilar.push({ method: init.method, yol, yetki: init.headers.Authorization, govde });
    const yanit = (j, durum = 200) => ({ ok: durum < 400, status: durum, headers: new Map(), text: async () => JSON.stringify(j) });
    if (yol.includes("/access_tokens")) return yanit({ token: `ghs_${"t".repeat(30)}${++sayac}`, expires_at: new Date(Date.now() + 3600_000).toISOString() }, 201);
    if (yol === "/repos/ubden/ornek/installation") return yanit({ id: 777 });
    if (yol === "/app") return yanit({ slug: "ubden-codepilot" });
    if (yol.startsWith("/installation/repositories")) return yanit({ repositories: depolar.map((full_name) => ({ full_name })) });
    if (yol.endsWith("/merge")) return merged ? yanit({ merged: true, sha: MERGE_SHA, message: "ok" }) : yanit({ message: "Head branch was modified. Review and try the merge again." }, 409);
    return yanit({}, 204);
  };
  return { cagrilar, fetchImpl };
}
const ortam = (ek = {}) => ({ CODEPILOT_APP_ID: "12345", CODEPILOT_PRIVATE_KEY: PEM, ...ek });

test("gh-bot: contents:write yalnız birleştirme çağrısı için ayrı belirteçte; önbelleğe girmez ve iptal edilir", async () => {
  const s = sahteGitHub();
  const api = istemci("ubden/ornek", { yazma: true, env: ortam({ CODEPILOT_INSTALLATION_ID: "201" }), fetchImpl: s.fetchImpl });
  await api.yaz("POST", "repos/ubden/ornek/issues/12/comments", { body: "x" });
  const r = await api.birlestir({ pr: 12, sha: HEAD1, baslik: "Başlık (#12)", silinecekDal: "ekip/ornek/x" });
  assert.deepEqual(r, { sha: MERGE_SHA, dalSilindi: true, dalHatasi: null });
  const belirtecler = s.cagrilar.filter((c) => c.yol.includes("/access_tokens"));
  assert.deepEqual(belirtecler.map((c) => c.govde.permissions), [YAZMA_IZNI, BIRLESTIRME_IZNI]);
  assert.equal(YAZMA_IZNI.contents, "read"); assert.deepEqual(BIRLESTIRME_IZNI, { pull_requests: "write", contents: "write" });
  assert.deepEqual(belirtecler[1].govde.repositories, ["ornek"]);
  const merge = s.cagrilar.find((c) => c.yol.endsWith("/merge"));
  assert.deepEqual([merge.method, merge.yol, merge.govde], ["PUT", "/repos/ubden/ornek/pulls/12/merge", { merge_method: "squash", sha: HEAD1, commit_title: "Başlık (#12)" }]);
  const yorumBelirteci = s.cagrilar.find((c) => c.yol.includes("/issues/12/comments")).yetki;
  assert.notEqual(merge.yetki, yorumBelirteci, "birleştirme belirteci inceleme belirtecinden ayrı");
  const sil = s.cagrilar.find((c) => c.method === "DELETE" && c.yol.includes("/git/refs/"));
  assert.equal(sil.yol, "/repos/ubden/ornek/git/refs/heads/ekip/ornek/x"); assert.equal(sil.yetki, merge.yetki);
  const iptal = s.cagrilar.at(-1);
  assert.deepEqual([iptal.method, iptal.yol, iptal.yetki], ["DELETE", "/installation/token", merge.yetki], "belirteç iş bitince iptal edilir");
  await api.yaz("PATCH", "repos/ubden/ornek/issues/comments/9", { body: "y" });
  assert.equal(s.cagrilar.at(-1).yetki, yorumBelirteci, "sonraki yazmalar yine contents:read belirteciyle");
  await api.birlestir({ pr: 12, sha: HEAD1, baslik: "Başlık (#12)" });
  assert.equal(s.cagrilar.filter((c) => c.yol.includes("/access_tokens")).length, 3, "her birleştirme yeni belirteç alır");
});

test("gh-bot: birleştirme yolu korumalı; yaz() ile merge ve diğer yasak uçlar hâlâ kapalı", async () => {
  const s = sahteGitHub();
  const api = istemci("ubden/ornek", { yazma: true, env: ortam({ CODEPILOT_INSTALLATION_ID: "202" }), fetchImpl: s.fetchImpl });
  await assert.rejects(api.yaz("PUT", "repos/ubden/ornek/pulls/12/merge", { merge_method: "squash" }), /YASAK/);
  for (const [m, y] of [["PUT", "repos/ubden/ornek/pulls/12/merge"], ["PUT", "repos/ubden/ornek/pulls/12/update-branch"], ["POST", "repos/ubden/ornek/actions/runs/5/rerun"], ["POST", "repos/ubden/ornek/git/refs"], ["DELETE", "repos/ubden/ornek/git/refs/heads/main"], ["PATCH", "repos/ubden/ornek/pulls/12"]]) assert.ok(!yolIzinli(m, y, "ubden/ornek"), `${m} ${y}`);
  await assert.rejects(api.graphql("mutation($id:ID!){enablePullRequestAutoMerge(input:{pullRequestId:$id}){clientMutationId}}"), /YASAK/);
  await assert.rejects(api.graphql("mutation($id:ID!){markPullRequestReadyForReview(input:{pullRequestId:$id}){clientMutationId}}"), /YASAK/);
  await assert.rejects(api.birlestir({ pr: 12, sha: "abc", baslik: "x" }), /YASAK: birleştirme için PR numarası, 40 haneli head SHA/);
  await assert.rejects(api.birlestir({ pr: 12, sha: HEAD1, baslik: "x", silinecekDal: "main" }), /YASAK: yalnız ekip\/ ile başlayan dal silinebilir/);
  for (const dal of ["ekip/../main", "ekip/a//b", "ekip/", "ekip", "Ekip/a", "ekip/a b", "refs/heads/ekip/a"]) await assert.rejects(api.birlestir({ pr: 12, sha: HEAD1, baslik: "x", silinecekDal: dal }), /YASAK: yalnız ekip\//, dal);
  assert.equal(s.cagrilar.length, 0, "reddedilen çağrı ağa çıkmaz");
  const salt = istemci("ubden/ornek", { env: ortam({ CODEPILOT_INSTALLATION_ID: "203" }), fetchImpl: s.fetchImpl });
  await assert.rejects(salt.birlestir({ pr: 12, sha: HEAD1, baslik: "x" }), /SALT OKUNUR/);
  const baskaDepo = sahteGitHub({ depolar: ["ubden/baska"] });
  await assert.rejects(istemci("ubden/ornek", { yazma: true, env: ortam({ CODEPILOT_INSTALLATION_ID: "204" }), fetchImpl: baskaDepo.fetchImpl }).birlestir({ pr: 12, sha: HEAD1, baslik: "x" }), /KIMLIK HATASI/);
  assert.ok(!baskaDepo.cagrilar.some((c) => c.yol.endsWith("/merge")));
});

test("gh-bot: head ilerlediyse GitHub 409 verir, dal silinmez, belirteç yine iptal edilir; kurulum kimliği yoksa depodan bulunur", async () => {
  const s = sahteGitHub({ merged: false });
  const api = istemci("ubden/ornek", { yazma: true, env: ortam(), fetchImpl: s.fetchImpl });
  await assert.rejects(api.birlestir({ pr: 12, sha: HEAD1, baslik: "x", silinecekDal: "ekip/a" }), (e) => e.durum === 409 && /Head branch was modified/.test(e.message));
  assert.ok(!s.cagrilar.some((c) => c.yol.includes("/git/refs/")));
  assert.equal(s.cagrilar.at(-1).yol, "/installation/token");
  assert.ok(s.cagrilar.some((c) => c.yol === "/repos/ubden/ornek/installation"), "CODEPILOT_INSTALLATION_ID yoksa (Actions) kurulum JWT ile bulunur");
  assert.ok(s.cagrilar.some((c) => c.yol === "/app/installations/777/access_tokens"));
});

// ---------------------------------------------------------------- iş akışı: modelsiz birleştirme işi
const yml = readFileSync(join(burada, "..", "..", "workflows", "ubden-inceleme.yml"), "utf8").replace(/\r\n/g, "\n");
const bashVar = spawnSync("bash", ["-c", "jq --version"], { encoding: "utf8" }).status === 0;

test("iş akışı: birleştirme işi yalnız başarılı CI'da, ana daldan betikle, model ve PR kodu olmadan", () => {
  const is = yml.slice(yml.indexOf("\n  birlestir:"), yml.indexOf("\n  guncelle:"));
  const tetik = yml.slice(yml.indexOf("\n  tetikle:"), yml.indexOf("\n  birlestir:"));
  assert.match(is, /name: ubden-inceleme-birlestir/); assert.match(tetik, /name: ubden-inceleme\n/);
  assert.match(is, /workflow_run\.conclusion == 'success'/); assert.match(is, /workflow_run\.event == 'pull_request'/);
  assert.match(is, /environment:[^\n]*\n {6}name: inceleme\n {6}deployment: false\n[\s\S]*permissions:\n {6}contents: read[^\n]*\n {6}pull-requests: read\n/);
  assert.match(is, /uses: actions\/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7\.0\.1\n {8}with:\n {10}ref: \$\{\{ github\.event\.repository\.default_branch \}\}\n {10}sparse-checkout: \.github\/ubden-inceleme\n/);
  assert.match(is, /persist-credentials: false/);
  assert.match(is, /node \.github\/ubden-inceleme\/pr-yayinla\.mjs "\$REPO" "\$PR_NO" --birlestir-denetle/);
  assert.match(is, /CODEPILOT_APP_ID: \$\{\{ secrets\.CODEPILOT_APP_ID \}\}/); assert.match(is, /CODEPILOT_PRIVATE_KEY: \$\{\{ secrets\.CODEPILOT_PRIVATE_KEY \}\}/);
  assert.ok(!/curl|WEBHOOK|head\.ref|head_branch|pull_request\.head/.test(is), "birleştirme işi webhook çağırmaz, PR dalına dokunmaz");
  assert.ok(!/actions\/checkout|CODEPILOT/.test(tetik), "tetikleyici iş kod indirmez, uygulama anahtarını görmez");
  assert.ok(!/contents: write|pull-requests: write|pull_request_target:/.test(yml.split("\n").filter((x) => !x.trim().startsWith("#")).join("\n")));
});

test("iş akışı: ön denetim yalnız 'bekliyor' ve onaylanan SHA = CI SHA iken betiği çalıştırır", { skip: !bashVar && "bash/jq yok" }, () => {
  const m = yml.match(/id: bekleyen\n\s+run: \|\n((?: {10}.*\n|\n)+)/);
  const betik = m[1].split("\n").map((s) => s.slice(10)).join("\n");
  const gh = `#!/usr/bin/env bash\njqe=""\nwhile (($#)); do case "$1" in --jq) jqe="$2"; shift ;; esac; shift; done\njq -r "$jqe" "$SAHTE/comments.json"\n`;
  const kos = (yorumlar, ciSha = HEAD1, prNo = "12") => {
    const d = mkdtempSync(join(tmpdir(), "ubden-birlestir-")).replace(/\\/g, "/");
    writeFileSync(`${d}/gh`, gh); writeFileSync(`${d}/adim.sh`, betik); writeFileSync(`${d}/comments.json`, JSON.stringify(yorumlar)); writeFileSync(`${d}/cikti`, "");
    const r = spawnSync("bash", ["-c", 'd=$(cygpath -u "$SAHTE" 2>/dev/null || echo "$SAHTE"); chmod +x "$d/gh"; PATH="$d:$PATH" bash "$d/adim.sh"'], { encoding: "utf8", env: { ...process.env, SAHTE: d, GITHUB_OUTPUT: `${d}/cikti`, REPO: "ubden/ornek", PR_NO: prNo, CI_SHA: ciSha, BOT, GH_TOKEN: "x" } });
    assert.equal(r.status, 0, r.stderr);
    return [readFileSync(`${d}/cikti`, "utf8").trim(), r.stdout.match(/atlandı: (.*)/)?.[1] ?? null];
  };
  const yorum = (merge, yazar = BOT) => [{ id: 1, user: { login: yazar }, body: durumGovdesi(onayDurumu({ merge }), { ci: "bekliyor", tarih: SABIT.tarih }) }];
  assert.deepEqual(kos(yorum({ durum: "bekliyor", sha: HEAD1, neden: "CI bekleniyor" })), ["var=1", null]);
  assert.deepEqual(kos(yorum({ durum: "bekliyor", sha: HEAD1 }), HEAD2), ["var=0", "onaylanan commit bu CI koşusunun commit'i değil"]);
  assert.deepEqual(kos(yorum({ durum: "yok", sha: HEAD1, neden: "derin seviye" })), ["var=0", "bekleyen birleştirme yok"]);
  assert.deepEqual(kos(yorum({ durum: "birlestirildi", sha: HEAD1, mergeSha: MERGE_SHA })), ["var=0", "bekleyen birleştirme yok"]);
  assert.deepEqual(kos(yorum({ durum: "bekliyor", sha: HEAD1 }, "saldirgan")), ["var=0", "durum yorumu yok"]);
  assert.deepEqual(kos([]), ["var=0", "durum yorumu yok"]);
  assert.deepEqual(kos(yorum({ durum: "bekliyor", sha: HEAD1 }), HEAD1, ""), ["var=0", "olaya bağlı PR yok"]);
});

test("iş akışı: Engine onayı success olunca (status olayı) aynı ön denetim ve birleştirme yolu koşar", { skip: !bashVar && "bash/jq yok" }, () => {
  const is = yml.slice(yml.indexOf("\n  birlestir:"), yml.indexOf("\n  guncelle:"));
  const tetik = yml.slice(yml.indexOf("\n  tetikle:"), yml.indexOf("\n  birlestir:"));
  assert.match(yml, /\n {2}status:/, "status olayı dinlenir");
  assert.match(is, /github\.event_name == 'status'\n\s+&& github\.event\.context == 'ubden\/engine-onay'\n\s+&& github\.event\.state == 'success'/);
  assert.ok(!/'status'/.test(tetik), "tetikleyici iş (Engine incelemesi) durum olayıyla koşmaz");
  assert.match(is, /CI_SHA: \$\{\{ github\.event\.workflow_run\.head_sha \|\| github\.event\.sha \}\}/);
  assert.match(is, /PR_NO: \$\{\{ steps\.bekleyen\.outputs\.pr \|\| github\.event\.workflow_run\.pull_requests\[0\]\.number \}\}/);
  assert.match(yml, /\|\| \(github\.event_name == 'status' && github\.run_id\)/, "durum olayları birbirini ve PR koşularını iptal etmez");
  const m = yml.match(/id: bekleyen\n\s+run: \|\n((?: {10}.*\n|\n)+)/);
  const betik = m[1].split("\n").map((s) => s.slice(10)).join("\n");
  const gh = `#!/usr/bin/env bash\nyol=""; jqe=""\nwhile (($#)); do case "$1" in api|--paginate) ;; --jq) jqe="$2"; shift ;; *) yol="$1" ;; esac; shift; done\n` +
    `case "$yol" in *commits/*/pulls) f=pulls.json ;; *) f=comments.json ;; esac\njq -r "$jqe" "$SAHTE/$f"\n`;
  const yorum = [{ id: 1, user: { login: BOT }, body: durumGovdesi(onayDurumu({ merge: { durum: "bekliyor", sha: HEAD1, neden: "CI bekleniyor; Engine onayı bekleniyor (ubden/engine-onay)" } }), { ci: "yesil", tarih: SABIT.tarih }) }];
  const kos = (pulls, sha = HEAD1) => {
    const d = mkdtempSync(join(tmpdir(), "ubden-engine-onay-")).replace(/\\/g, "/");
    writeFileSync(`${d}/gh`, gh); writeFileSync(`${d}/adim.sh`, betik); writeFileSync(`${d}/comments.json`, JSON.stringify(yorum)); writeFileSync(`${d}/pulls.json`, JSON.stringify(pulls)); writeFileSync(`${d}/cikti`, "");
    const r = spawnSync("bash", ["-c", 'd=$(cygpath -u "$SAHTE" 2>/dev/null || echo "$SAHTE"); chmod +x "$d/gh"; PATH="$d:$PATH" bash "$d/adim.sh"'], { encoding: "utf8", env: { ...process.env, SAHTE: d, GITHUB_OUTPUT: `${d}/cikti`, REPO: "ubden/ornek", PR_NO: "", OLAY_ADI: "status", CI_SHA: sha, BOT, GH_TOKEN: "x" } });
    assert.equal(r.status, 0, r.stderr);
    return [readFileSync(`${d}/cikti`, "utf8").trim().split("\n"), r.stdout.match(/atlandı: (.*)/)?.[1] ?? null];
  };
  assert.deepEqual(kos([{ number: 12, state: "open", head: { sha: HEAD1 } }]), [["pr=12", "var=1"], null]);
  assert.deepEqual(kos([{ number: 12, state: "closed", head: { sha: HEAD1 } }]), [["var=0"], "olaya bağlı PR yok"]);
  assert.deepEqual(kos([{ number: 12, state: "open", head: { sha: HEAD2 } }]), [["var=0"], "olaya bağlı PR yok"], "commit artık head değil");
  assert.deepEqual(kos([{ number: 12, state: "open", head: { sha: HEAD2 } }], HEAD2), [["pr=12", "var=0"], "onaylanan commit bu CI koşusunun commit'i değil"]);
  assert.deepEqual(kos([], "kotu; rm -rf /"), [["var=0"], "durum olayında commit yok"]);
});
