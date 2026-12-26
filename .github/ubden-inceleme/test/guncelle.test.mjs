// Tur sınırı depo ayarından (tek kaynak) ve ana dal ilerleyince açık PR dalının güncellenmesi (korumalı dalGuncelle; güncelleme her zaman olağan inceleme turu doğurur, karar taşınmaz).
import test from "node:test";
import assert from "node:assert/strict";
import { generateKeyPairSync } from "node:crypto";
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { BOT, ENGINE_ONAY, GUNCELLEME_TAVANI, TUR_TAVANI, ayarKur, birlestirmeKarari, durumCoz, guncellemeKarari } from "../ortak.mjs";
import { GUNCELLEME_IZNI, YAZMA_IZNI, istemci, yolIzinli } from "../gh-bot.mjs";
import { paketKur } from "../pr-paket.mjs";
import { kapiKarari } from "../kapi.mjs";
import { dallariGuncelle, durumGovdesi } from "../pr-yayinla.mjs";
import { HEAD1, HEAD2, dosya, durumYorumu, ekipli, hamVeri, tur1Durumu } from "./veri.mjs";

const burada = dirname(fileURLToPath(import.meta.url));
const isAkislari = join(burada, "..", "..", "workflows");
const yml = readFileSync(join(isAkislari, "ubden-inceleme.yml"), "utf8").replace(/\r\n/g, "\n");

// ---------------------------------------------------------------- tur sınırı
test("tur sınırı ayarı: yok → 3; 8 → 8; tavan 12; bozuk değer → 3", () => {
  assert.equal(ayarKur().sinir.tur, 3);
  assert.equal(ayarKur({ incelemeYml: "sinirlar: {tur: 8}\n" }).sinir.tur, 8);
  assert.equal(ayarKur({ incelemeYml: "sinirlar:\n  dosya_satir: 50\n  tur: 8   # yorum\n" }).sinir.tur, 8);
  assert.equal(TUR_TAVANI, 12);
  for (const v of ["13", "50", "9999"]) assert.equal(ayarKur({ incelemeYml: `sinirlar: {tur: ${v}}` }).sinir.tur, 12, v);
  for (const v of ["sekiz", "0", "-4", "", "[]", "NaN"]) assert.equal(ayarKur({ incelemeYml: `sinirlar:\n  tur: ${v}\n` }).sinir.tur, 3, JSON.stringify(v));
  assert.equal(ayarKur({ incelemeYml: "sinirlar: {tur: 7.9}" }).sinir.tur, 7);
  assert.equal(ayarKur({ incelemeYml: "sinirlar: {tur: 1}" }).sinir.tur, 1, "daha sıkı fren de olur");
  assert.equal(ayarKur({ incelemeYml: "tur: 8\n" }).sinir.tur, 3, "yalnız sinirlar altında okunur");
  assert.equal(ayarKur({ incelemeYml: readFileSync(join(burada, "..", "..", "inceleme.yml"), "utf8") }).sinir.tur, 8, "bu deponun ayarı");
});

test("tur sınırı: kapı, paket ve durum satırı aynı sınırı uygular; /incele aşar", () => {
  const kur = (round, incelemeYml = null, olay = "yeni-commit") => {
    const h = hamVeri({ yorumlar: [durumYorumu(tur1Durumu({ round }))], ayar: { reviewMd: null, incelemeYml } });
    h.pr.head.sha = HEAD2;
    const k = kapiKarari({ pr: h.pr, dosyalar: h.dosyalar, yorumlar: h.yorumlar, incelemeYml, olay });
    return [k.atla ?? null, paketKur(h, { olay }).neden];
  };
  assert.deepEqual(kur(3), Array(2).fill("3 tur doldu; sahibi /incele yazınca sürer"), "ayar yok: bugünkü davranış");
  assert.deepEqual(kur(3, "sinirlar: {tur: 8}"), [null, null]);
  assert.deepEqual(kur(7, "sinirlar: {tur: 8}"), [null, null]);
  assert.deepEqual(kur(8, "sinirlar: {tur: 8}"), Array(2).fill("8 tur doldu; sahibi /incele yazınca sürer"));
  assert.deepEqual(kur(12, "sinirlar: {tur: 40}"), Array(2).fill("12 tur doldu; sahibi /incele yazınca sürer"), "tavan");
  assert.deepEqual(kur(8, "sinirlar: {tur: 8}", "istek"), [null, null], "/incele davranışı değişmedi");
  const satir = (round, turSiniri) => durumGovdesi(tur1Durumu({ round }), { ci: "yesil", tarih: "09.12.2026 17:40", ...(turSiniri ? { turSiniri } : {}) });
  assert.match(satir(3), /⏸️ Karar bekleniyor \(3 tur doldu/);
  assert.match(satir(3, 8), /🛠️ Düzeltme bekleniyor/);
  assert.match(satir(8, 8), /⏸️ Karar bekleniyor \(8 tur doldu; `\/incele` ile sürer\)/);
});

// ---------------------------------------------------------------- güncelleme kararı
const yama = "@@ -1 +1 @@\n-a\n+b";
const anaDaldan = [{ filename: "docs/yeni.md" }, { filename: "src/baska.ts" }];
/** Ana dal kırıkken koşmuş, kırmızı kalmış, bot yorumlamış (CI kırmızı) aynı depodaki PR. */
function adayHam(degis = () => {}) {
  const h = hamVeri({ dosyalar: [dosya("src/api/kaydet.ts", yama)] });
  h.pr.head.ref = "ekip/ornek/kaydet";
  h.kontroller[1].conclusion = "failure";
  degis(h);
  h.pr.changed_files = h.dosyalar.length;
  h.ayar.incelemeYml = ekipli(h.ayar.incelemeYml);
  return h;
}
const yorumDurumu = (ek = {}) => tur1Durumu({ lastKarar: "yorum", lastGuven: 4, open: [], merge: { durum: "yok", sha: HEAD1, neden: "CI kırmızı" }, ...ek });
/** Birleştirme adayı: onay, 5/5, açık bulgu yok; Engine onayı bekliyor. */
const onayDurumu = (ek = {}) => yorumDurumu({ lastKarar: "onay", lastGuven: 5, merge: { durum: "bekliyor", sha: HEAD1, neden: "CI bekleniyor; Engine onayı bekleniyor (ubden/engine-onay)" }, ...ek });
const yesil = (h) => { h.kontroller[1].conclusion = "success"; };
const qa = (h) => { yesil(h); h.durumlar = [{ context: ENGINE_ONAY, state: "pending", description: "Engine GRV-240: incelemede (inceleyen), aşama 1/2" }]; };
const birlesmedi = (neden) => onayDurumu({ merge: { durum: "yok", sha: HEAD1, neden } });
function karar(degis, durum = yorumDurumu(), { kars = () => {}, anaDalCi = "yesil" } = {}) {
  const h = adayHam(degis);
  const k = { status: "ahead", ahead_by: 2, files: anaDaldan.map((d) => ({ ...d })) };
  kars(k);
  return guncellemeKarari({ pr: h.pr, durum, ayar: ayarKur(h.ayar), kontroller: h.kontroller, durumlar: h.durumlar, incelemeler: h.incelemeler, karsilastirma: k, anaDalCi });
}

test("güncelleme kararı: ana dal yeşil + geride + kırmızı → güncelle; birleştirme adayı yalnız CI / geride / Engine bekliyorsa → güncelle", () => {
  assert.deepEqual(karar(), { guncelle: true, neden: "denetimler kırmızı" });
  assert.deepEqual(karar(yesil, birlesmedi("dal ana dalın gerisinde")), { guncelle: true, neden: "birleştirme adayı; CI ya da geride olma bekliyor" });
  for (const neden of ["dal ana dalın gerisinde", "CI kırmızı (test); dal ana dalın gerisinde", "CI bekleniyor; Engine onayı bekleniyor (ubden/engine-onay henüz yazılmadı)"]) {
    assert.equal(karar(yesil, birlesmedi(neden)).guncelle, true, neden);
  }
  assert.equal(karar(() => {}, yorumDurumu(), { kars: (k) => { k.status = "diverged"; } }).guncelle, true, "ayrışmış dal da geridedir");
  assert.equal(karar((h) => { h.durumlar = [{ context: ENGINE_ONAY, state: "pending", description: "Engine GRV-240: onayda (onaylayan), aşama 2/2" }]; }).guncelle, true, "kırmızı yol: sıra onaylayanda, ajan boşta");
  assert.equal(karar((h) => { yesil(h); h.durumlar = [{ context: ENGINE_ONAY, state: "success", description: "Engine GRV-240: inceleme aşamaları onaylandı" }]; }, birlesmedi("dal ana dalın gerisinde")).guncelle, true, "Engine onayı success + geride");
});

test("güncelleme kararı (Ö1): bot'un zaten birleştiremeyeceği onaylı PR güncellenmez", () => {
  const durumlar = [
    ["güven 4/5", birlesmedi("güven 4/5")],
    ["açık bulgu", onayDurumu({ open: [{ kimlik: "B9", onem: "not", kategori: "Bakım", yer: "a.ts:1", baslik: "not" }], merge: { durum: "yok", sha: HEAD1, neden: "1 açık bulgu" } })],
    ["derin seviye", birlesmedi("derin seviye")],
    ["birleştirme kapalı", birlesmedi("depo ayarında birleştirme kapalı")],
    ["karışık neden", birlesmedi("dal ana dalın gerisinde; derin seviye")],
    ["birleştirilebilirlik", birlesmedi("birleştirilebilirlik hesaplanamadı")],
    ["neden yok", onayDurumu({ merge: { durum: "yok", sha: HEAD1 } })],
    ["güven kayıtta 5 değil", onayDurumu({ lastGuven: 4 })],
  ];
  for (const [ad, durum] of durumlar) { const k = karar(qa, durum); assert.equal(k.guncelle, false, ad); assert.match(k.neden, /gerek yok/, ad); }
  assert.match(karar((h) => { qa(h); h.ayar.incelemeYml = "birlestir: {etkin: false}\n"; }, onayDurumu()).neden, /gerek yok/, "depo ayarında birleştirme kapalı");
  assert.match(karar((h) => { qa(h); h.pr.user.login = BOT; h.ayar.incelemeYml = ekipli("", [BOT]); }, onayDurumu()).neden, /gerek yok/, "bot yazarı: onay review'u gönderemez");
});

test("güncelleme kararı (Ö3): ana dal kırmızı, sürüyor ya da bilinmiyorsa hiçbir yol güncellemez", () => {
  for (const anaDalCi of ["kirmizi", "bekliyor", "yok", null]) {
    for (const [degis, durum] of [[() => {}, yorumDurumu()], [yesil, birlesmedi("dal ana dalın gerisinde")]]) {
      const k = karar(degis, durum, { anaDalCi });
      assert.equal(k.guncelle, false, String(anaDalCi)); assert.match(k.neden, /ana dal CI'ı yeşil değil/, String(anaDalCi));
    }
  }
});

test("güncelleme kararı (Ö4): 'CI bekleniyor' adayında head CI'ı yeşil bitmiş ve Engine beklemiyorsa birleştirme işiyle yarışılmaz", () => {
  assert.deepEqual(karar(yesil, onayDurumu()), { guncelle: false, neden: "CI yeşil bitti; birleştirme işi denetliyor" });
  assert.deepEqual(karar((h) => { yesil(h); h.durumlar = [{ context: ENGINE_ONAY, state: "success", description: "Engine GRV-240: inceleme aşamaları onaylandı" }]; }, onayDurumu()), { guncelle: false, neden: "CI yeşil bitti; birleştirme işi denetliyor" });
  assert.deepEqual(karar(qa, onayDurumu()), { guncelle: false, neden: "birleştirme adayı ama Engine onayı bekliyor; onaydan sonra bakılır" }, "onay beklerken boş tur yakılmaz");
  assert.equal(karar(() => {}, onayDurumu()).guncelle, true, "head CI'ı kırmızıysa kırmızı yol");
});

test("güncelleme kararı: çatal / taslak / etiket / çakışma / ajan çalışıyor / denetim sürüyor / tur hakkı yok → dokunma", () => {
  const dokunma = [
    ["geride değil", null, undefined, (k) => { k.ahead_by = 0; k.status = "behind"; }, /ana dalın gerisinde değil/],
    ["çatal", (h) => { h.pr.head.repo.full_name = "disari/ornek"; }, undefined, null, /çatal/],
    ["taslak", (h) => { h.pr.draft = true; }, undefined, null, /taslak/],
    ["birlestirme-yok", (h) => { h.pr.labels.push({ name: "birlestirme-yok" }); }, undefined, null, /birlestirme-yok etiketi/],
    ["PR kapalı", (h) => { h.pr.state = "closed"; }, undefined, null, /PR açık değil/],
    ["hedef varsayılan dal değil", (h) => { h.pr.base.ref = "release/1.x"; }, undefined, null, /hedef dal varsayılan dal değil/],
    ["çakışma (false)", (h) => { h.pr.mergeable = false; h.pr.mergeable_state = "dirty"; }, undefined, null, /çakışma var; dokunulmadı/],
    ["çakışma (dirty)", (h) => { h.pr.mergeable_state = "dirty"; }, undefined, null, /çakışma var/],
    ["birleştirilebilirlik bilinmiyor", (h) => { h.pr.mergeable = null; h.pr.mergeable_state = "unknown"; }, undefined, null, /hesaplanmadı/],
    ["ana daldan workflow geliyor", null, undefined, (k) => { k.files.push({ filename: ".github/workflows/sinama.yml" }); }, /iş akışı dosyası geliyor/],
    ["bot hiç incelemedi", null, null, null, /botun incelemesi yok/],
    ["son commit incelenmedi (ajan itti)", (h) => { h.pr.head.sha = HEAD2; }, undefined, null, /inceleme sürüyor/],
    ["bot değişiklik istedi", null, yorumDurumu({ lastKarar: "degisiklik" }), null, /bot değişiklik istedi; ajan çalışıyor/],
    ["başka inceleyen değişiklik istiyor", (h) => { h.incelemeler = [{ id: 5, user: { login: "sahip" }, state: "CHANGES_REQUESTED", commit_id: HEAD1, submitted_at: "2026-12-09T09:00:00Z" }]; }, undefined, null, /sahip değişiklik istiyor/],
    ["inceleyen değişiklik istedi", (h) => { h.durumlar = [{ context: ENGINE_ONAY, state: "pending", description: "Engine GRV-240: inceleyen değişiklik istedi; ajan düzeltiyor" }]; }, undefined, null, /ajan çalışıyor olabilir/],
    ["Engine işi sürüyor", (h) => { h.durumlar = [{ context: ENGINE_ONAY, state: "pending", description: "Engine GRV-240: iş sürüyor; inceleme aşamaları henüz başlamadı" }]; }, undefined, null, /ajan çalışıyor olabilir/],
    ["Engine onayı hiç yazılmadı (ayar açık)", (h) => { h.ayar.incelemeYml = "birlestir: {engine_onay: GRV}\n"; h.pr.title = "GRV-240 Başlık"; }, undefined, null, /henüz yazılmadı/],
    ["denetim sürüyor", (h) => { h.kontroller[0] = { ...h.kontroller[0], status: "in_progress", conclusion: null }; }, undefined, null, /denetimler sürüyor/],
    ["yeşil ve aday değil: gerek yok", yesil, undefined, null, /gerek yok/],
    ["tur hakkı yok (kırmızı yol)", null, yorumDurumu({ round: 3 }), null, /3 tur doldu; tur hakkı yok/],
    ["tur hakkı yok (aday yolu)", qa, onayDurumu({ round: 3 }), null, /3 tur doldu; tur hakkı yok/],
  ];
  for (const [ad, degis, durum, karsDegis, beklenen] of dokunma) {
    const k = karar(degis ?? (() => {}), durum === undefined ? yorumDurumu() : durum, { kars: karsDegis ?? (() => {}) });
    assert.equal(k.guncelle, false, ad); assert.match(k.neden, beklenen, ad);
  }
  assert.equal(karar((h) => { h.ayar.incelemeYml = "sinirlar: {tur: 8}\n"; }, yorumDurumu({ round: 3 })).guncelle, true, "sınır ayarla yükselince tur hakkı var");
  assert.equal(karar((h) => { h.ayar.incelemeYml = "sinirlar: {tur: 8}\n"; }, yorumDurumu({ round: 8 })).guncelle, false);
});

// ---------------------------------------------------------------- gh-bot: korumalı dalGuncelle
const { privateKey } = generateKeyPairSync("rsa", { modulusLength: 2048 });
const PEM = privateKey.export({ type: "pkcs8", format: "pem" });
function sahteGitHub({ guncelleDurum = 202 } = {}) {
  const cagrilar = []; let sayac = 0;
  const fetchImpl = async (url, init) => {
    const yol = url.replace("https://api.github.com", "");
    cagrilar.push({ method: init.method, yol, yetki: init.headers.Authorization, govde: init.body ? JSON.parse(init.body) : null });
    const yanit = (j, durum = 200) => ({ ok: durum < 400, status: durum, headers: new Map(), text: async () => JSON.stringify(j) });
    if (yol.includes("/access_tokens")) return yanit({ token: `ghs_${"g".repeat(30)}${++sayac}`, expires_at: new Date(Date.now() + 3600_000).toISOString() }, 201);
    if (yol === "/app") return yanit({ slug: "ubden-codepilot" });
    if (yol.startsWith("/installation/repositories")) return yanit({ repositories: [{ full_name: "ubden/ornek" }] });
    if (yol.endsWith("/update-branch")) return guncelleDurum < 400 ? yanit({ message: "Updating pull request branch.", url: "x" }, guncelleDurum) : yanit({ message: "expected head sha didn't match current head ref." }, guncelleDurum);
    return yanit({}, 204);
  };
  return { cagrilar, fetchImpl };
}
const ortam = { CODEPILOT_APP_ID: "12345", CODEPILOT_PRIVATE_KEY: PEM, CODEPILOT_INSTALLATION_ID: "301" };

test("gh-bot: update-branch yalnız korumalı dalGuncelle() ile; ayrı, dar, iptal edilen belirteç; expected_head_sha kilidi", async () => {
  const s = sahteGitHub();
  const api = istemci("ubden/ornek", { yazma: true, env: ortam, fetchImpl: s.fetchImpl });
  await api.yaz("POST", "repos/ubden/ornek/issues/12/comments", { body: "x" });
  assert.deepEqual(await api.dalGuncelle({ pr: 12, sha: HEAD1 }), { ileti: "Updating pull request branch." });
  const belirtecler = s.cagrilar.filter((c) => c.yol.includes("/access_tokens"));
  assert.deepEqual(belirtecler.map((c) => c.govde.permissions), [YAZMA_IZNI, GUNCELLEME_IZNI]);
  assert.deepEqual(GUNCELLEME_IZNI, { pull_requests: "write", contents: "write" }); assert.deepEqual(belirtecler[1].govde.repositories, ["ornek"]);
  const g = s.cagrilar.find((c) => c.yol.endsWith("/update-branch"));
  assert.deepEqual([g.method, g.yol, g.govde], ["PUT", "/repos/ubden/ornek/pulls/12/update-branch", { expected_head_sha: HEAD1 }]);
  assert.notEqual(g.yetki, s.cagrilar.find((c) => c.yol.includes("/issues/12/comments")).yetki, "inceleme belirtecinden ayrı");
  assert.deepEqual([s.cagrilar.at(-1).method, s.cagrilar.at(-1).yol, s.cagrilar.at(-1).yetki], ["DELETE", "/installation/token", g.yetki], "iş bitince iptal");
  // GitHub reddederse (arada commit geldi, çakışma) hata yükselir ve belirteç yine iptal edilir
  const r = sahteGitHub({ guncelleDurum: 422 });
  await assert.rejects(istemci("ubden/ornek", { yazma: true, env: ortam, fetchImpl: r.fetchImpl }).dalGuncelle({ pr: 12, sha: HEAD1 }), (e) => e.durum === 422 && /expected head sha/.test(e.message));
  assert.equal(r.cagrilar.at(-1).yol, "/installation/token");
});

test("gh-bot: kapalı liste korunur; update-branch yaz() ile yapılamaz; salt okunur ve bozuk istek ağa çıkmaz", async () => {
  assert.ok(!yolIzinli("PUT", "repos/ubden/ornek/pulls/12/update-branch", "ubden/ornek"));
  assert.ok(!yolIzinli("PUT", "repos/ubden/baska/pulls/12/update-branch", "ubden/ornek"));
  const s = sahteGitHub();
  const api = istemci("ubden/ornek", { yazma: true, env: ortam, fetchImpl: s.fetchImpl });
  await assert.rejects(api.yaz("PUT", "repos/ubden/ornek/pulls/12/update-branch", { expected_head_sha: HEAD1 }), /YASAK/);
  for (const istek of [{ pr: 12, sha: "abc" }, { pr: 0, sha: HEAD1 }, { pr: "12", sha: HEAD1 }, { pr: 12 }]) await assert.rejects(api.dalGuncelle(istek), /YASAK: dal güncelleme için/, JSON.stringify(istek));
  await assert.rejects(istemci("ubden/ornek", { env: ortam, fetchImpl: s.fetchImpl }).dalGuncelle({ pr: 12, sha: HEAD1 }), /SALT OKUNUR/);
  assert.equal(s.cagrilar.length, 0, "reddedilen çağrı ağa çıkmaz");
});

// ---------------------------------------------------------------- modelsiz döngü: dallariGuncelle
const listeOgesi = (pr) => ({ number: pr.number, draft: pr.draft, labels: pr.labels, head: { ref: pr.head.ref, repo: { full_name: pr.head.repo.full_name } }, base: { ref: pr.base.ref, repo: { ...pr.base.repo } } });
const YESIL_ANA = [{ id: 1, name: "Linux (vet, gofmt, sinama)", status: "completed", conclusion: "success" }, { id: 2, name: "ubden-inceleme-guncelle", status: "in_progress", conclusion: null }];
/** Sahte depo: liste sırası = API'nin sırası (sort=updated desc); ana dal head'inin CI'ı; update-branch head'i C'ye ilerletir. */
function sahteDepo(prler, { sira = Object.keys(prler).map(Number), anaKontroller = YESIL_ANA, reddet = new Set(), bozuk = new Set(), kimlikHatasi = false } = {}) {
  const cagrilar = [];
  const api = {
    depo: "ubden/ornek", yazma: true, cagrilar,
    async sayfala(yol) {
      if (yol.includes("/check-runs")) { cagrilar.push("ANA CI"); return anaKontroller; }
      cagrilar.push(`LISTE ${yol}`); return sira.map((n) => listeOgesi(prler[n].pr));
    },
    async get(yol) {
      if (yol.endsWith("/status?per_page=100")) return { statuses: [] };
      if (yol.includes("/compare/")) return { status: "ahead", ahead_by: 2, files: anaDaldan };
      throw new Error(`beklenmeyen GET ${yol}`);
    },
    async dalGuncelle({ pr, sha }) {
      cagrilar.push(`GUNCELLE #${pr}`);
      if (kimlikHatasi) throw Object.assign(new Error("KIMLIK HATASI: x"), { kod: "KIMLIK HATASI" });
      if (reddet.has(pr)) throw Object.assign(new Error("GITHUB HATASI: PUT /repos/ubden/ornek/pulls/12/update-branch: 422 expected head sha didn't match"), { kod: "GITHUB HATASI", durum: 422 });
      assert.equal(sha, prler[pr].pr.head.sha, "expected_head_sha = incelenen head");
      return { ileti: "Updating pull request branch." };
    },
    async yaz(m, yol) { cagrilar.push(`${m} ${yol}`); return { id: 1, user: { login: BOT } }; },
  };
  const veriAl = async (_api, n) => {
    cagrilar.push(`VERI #${n}`);
    if (bozuk.has(n)) throw Object.assign(new Error("GITHUB HATASI: GET /repos/ubden/ornek/pulls/" + n + ": 502 Bad Gateway"), { kod: "GITHUB HATASI", durum: 502 });
    return structuredClone(prler[n]);
  };
  return { api, secenek: { veriAl } };
}
const prHam = (numara, durum, degis = () => {}) => adayHam((h) => { h.pr.number = numara; h.yorumlar = [durumYorumu(durum)]; degis(h); });

test("çakışma kipinde yalnız kesin çakışmaya, aynı head için bir kez yorum yazılır", async () => {
  const durum = birlesmedi("dal ana dalın gerisinde");
  const prler = {};
  for (const [n, sonuc] of [[11, false], [12, true], [13, null], [14, false]]) {
    prler[n] = prHam(n, durum, (h) => {
      h.ayar.incelemeYml += "\ndal_guncelleme: cakisma_uyarisi";
      h.pr.mergeable = sonuc;
      h.pr.mergeable_state = sonuc === false ? "dirty" : "unknown";
      if (n === 14) h.yorumlar.push({ user: { login: BOT }, body: `<!-- ubden-cakisma:${h.pr.head.sha} -->` });
    });
  }
  const { api, secenek } = sahteDepo(prler);
  const r = await dallariGuncelle(api, secenek);
  assert.equal(r.guncellenen, 0);
  assert.deepEqual(api.cagrilar.filter((c) => /^(GUNCELLE|POST|PATCH)/.test(c)), ["POST repos/ubden/ornek/issues/11/comments"]);
  for (const anaKontroller of [[], [{ name: "CI", status: "queued" }], [{ name: "CI", status: "completed", conclusion: "failure" }]]) {
    const bekleyen = sahteDepo(prler, { anaKontroller });
    await dallariGuncelle(bekleyen.api, bekleyen.secenek);
    assert.ok(!bekleyen.api.cagrilar.some((c) => /^(GUNCELLE|POST|PATCH)/.test(c)));
  }
});

test("dal güncelleme: güncellemeden sonra onay yeni head'e YAZILMAZ; olağan inceleme turu gerekir (güncelleme penceresinde ajan commit'i onaylanmaz)", async () => {
  const { api, secenek } = sahteDepo({ 12: prHam(12, birlesmedi("dal ana dalın gerisinde"), yesil) });
  const r = await dallariGuncelle(api, secenek);
  assert.deepEqual(api.cagrilar, ["LISTE repos/ubden/ornek/pulls?state=open&sort=updated&direction=desc", "ANA CI", "VERI #12", "GUNCELLE #12"], "güncellemeden sonra hiçbir review ya da durum yazılmaz");
  assert.deepEqual(r, { guncellenen: 1, anaDalCi: "yesil", sonuclar: [{ pr: 12, sonuc: "güncellendi", neden: "birleştirme adayı; CI ya da geride olma bekliyor; yeni head olağan inceleme turuyla incelenir" }] });
  // Güncellemeden hemen sonra ilk görünen head ajanın commit'i C (yeni dosya ekliyor). Durum eski head'de kalır:
  // kapı C için incelemeyi tetikler (model inceler); birleştirme C'de botun onayı olmadığı için yapılmaz.
  const C = "c".repeat(39) + "d";
  const yeni = prHam(12, onayDurumu(), (h) => { qa(h); h.pr.head.sha = C; h.dosyalar.push(dosya("src/arka-kapi.ts", "@@ -0,0 +1 @@\n+export const kapi = () => eval(process.env.X);", { status: "added" })); });
  const k = kapiKarari({ pr: yeni.pr, dosyalar: yeni.dosyalar, yorumlar: yeni.yorumlar, olay: "yeni-commit" });
  assert.equal(k.atla, undefined); assert.equal(k.head, C, "olağan tur: inceleme tetiklenir");
  yeni.incelemeler = [{ id: 1, user: { login: BOT }, state: "APPROVED", commit_id: HEAD1, submitted_at: "2026-12-09T08:00:00Z" }];
  yeni.durumlar = [{ context: ENGINE_ONAY, state: "success", description: "Engine GRV-240: inceleme aşamaları onaylandı" }];
  yeni.ayar.incelemeYml = "birlestir: {etkin: true, derin: true, engine_onay: GRV}\nsinirlar: {tur: 8}\n";
  const p = paketKur(yeni);
  const b = birlestirmeKarari({ dosyalar: yeni.dosyalar, pr: yeni.pr, durum: durumCoz(yeni.yorumlar[0].body), ayar: p.ayar, prSeviye: p.prSeviye, kontroller: yeni.kontroller, durumlar: yeni.durumlar, incelemeler: yeni.incelemeler });
  assert.equal(b.birlestir, false); assert.ok(b.nedenler.includes("onaydan sonra yeni commit geldi"));
  // ("derin seviye" nedeniyle birleşmemiş onay) artık güncellenmez bile (Ö1)
  const derin = sahteDepo({ 12: prHam(12, birlesmedi("derin seviye"), yesil) });
  assert.match((await dallariGuncelle(derin.api, derin.secenek)).sonuclar[0].neden, /gerek yok/);
  assert.ok(!derin.api.cagrilar.some((c) => c.startsWith("GUNCELLE") || /^(POST|PATCH)/.test(c)));
});

test("dal güncelleme: onay beklerken ana dal üç kez yeşil biter → hiç güncelleme yok (tur yakılmaz); Engine onayı success ve PR geride → bir güncelleme; kırmızı yol aynı", async () => {
  const qaSurer = prHam(12, onayDurumu({ round: 2 }), (h) => { qa(h); h.ayar.incelemeYml = "birlestir: {etkin: true, derin: true, engine_onay: GRV}\nsinirlar: {tur: 8}\n"; h.pr.title = "GRV-240 Başlık"; });
  for (let i = 0; i < 3; i++) {
    const { api, secenek } = sahteDepo({ 12: qaSurer });
    const r = await dallariGuncelle(api, secenek);
    assert.equal(r.guncellenen, 0, `ana dal yeşil #${i + 1}`); assert.equal(r.sonuclar[0].neden, "birleştirme adayı ama Engine onayı bekliyor; onaydan sonra bakılır");
    assert.ok(!api.cagrilar.some((c) => c.startsWith("GUNCELLE")));
  }
  // Engine onayı success: önce birleştirme işi (status olayı) denetler; "bekliyor" iken yarışılmaz (Ö4)
  const onaylandi = (durum) => prHam(12, durum, (h) => { yesil(h); h.ayar.incelemeYml = "birlestir: {etkin: true, derin: true, engine_onay: GRV}\nsinirlar: {tur: 8}\n"; h.pr.title = "GRV-240 Başlık"; h.durumlar = [{ context: ENGINE_ONAY, state: "success", description: "Engine GRV-240: inceleme aşamaları onaylandı (inceleyen → onaylayan)" }]; });
  const a = sahteDepo({ 12: onaylandi(onayDurumu({ round: 2 })) });
  assert.equal((await dallariGuncelle(a.api, a.secenek)).sonuclar[0].neden, "CI yeşil bitti; birleştirme işi denetliyor");
  // birleştirme işi "dal ana dalın gerisinde" diye bırakınca: tek güncelleme
  const b = sahteDepo({ 12: onaylandi(birlesmedi("dal ana dalın gerisinde")) });
  const rb = await dallariGuncelle(b.api, b.secenek);
  assert.equal(rb.guncellenen, 1); assert.deepEqual(b.api.cagrilar.filter((c) => c.startsWith("GUNCELLE")), ["GUNCELLE #12"]);
  // kırmızı yol değişmedi: PR'ın denetimleri kırmızı, ana dal yeşil, sıra inceleyende (ajan boşta) → güncellenir
  const c = sahteDepo({ 12: prHam(12, yorumDurumu(), (h) => { h.durumlar = [{ context: ENGINE_ONAY, state: "pending", description: "Engine GRV-240: incelemede (inceleyen), aşama 1/2" }]; }) });
  assert.deepEqual((await dallariGuncelle(c.api, c.secenek)).sonuclar, [{ pr: 12, sonuc: "güncellendi", neden: "denetimler kırmızı; yeni head olağan inceleme turuyla incelenir" }]);
});

test("dal güncelleme (Ö3): ana dal head'inin CI'ı kırmızı ya da sürüyorsa hiçbir PR güncellenmez; ana dal CI'ı koşu başına bir kez okunur", async () => {
  for (const [anaKontroller, beklenen] of [[[{ id: 1, name: "Linux", status: "completed", conclusion: "failure" }], "kirmizi"], [[{ id: 1, name: "Linux", status: "in_progress", conclusion: null }], "bekliyor"]]) {
    const { api, secenek } = sahteDepo({ 12: prHam(12, yorumDurumu()), 13: prHam(13, birlesmedi("dal ana dalın gerisinde"), yesil), 14: prHam(14, yorumDurumu()) }, { anaKontroller });
    const r = await dallariGuncelle(api, secenek);
    assert.equal(r.anaDalCi, beklenen); assert.equal(r.guncellenen, 0);
    assert.ok(r.sonuclar.every((s) => /ana dal CI'ı yeşil değil/.test(s.neden)));
    assert.equal(api.cagrilar.filter((c) => c === "ANA CI").length, 1);
  }
});

test("dal güncelleme: en son güncellenenden başlar (K5), koşu başına en çok 10 PR, PR başına bir güncelleme; tek PR'ın hatası koşuyu düşürmez (K1)", async () => {
  const prler = Object.fromEntries(Array.from({ length: 12 }, (_, i) => [20 + i, prHam(20 + i, yorumDurumu())]));
  prler[40] = prHam(40, yorumDurumu(), (h) => { h.pr.draft = true; });
  prler[41] = prHam(41, yorumDurumu(), (h) => { h.pr.head.repo.full_name = "disari/ornek"; });
  prler[42] = prHam(42, yorumDurumu(), (h) => { h.pr.labels.push({ name: "birlestirme-yok" }); });
  prler[5] = prHam(5, yorumDurumu(), (h) => { h.pr.mergeable = false; h.pr.mergeable_state = "dirty"; });
  prler[6] = prHam(6, yorumDurumu());
  prler[7] = prHam(7, yorumDurumu());
  const sira = [7, 6, 40, 5, 31, 30, 29, 28, 27, 26, 41, 25, 24, 23, 22, 21, 20, 42]; // API: sort=updated&direction=desc
  const { api, secenek } = sahteDepo(prler, { sira, reddet: new Set([6]), bozuk: new Set([7]) });
  const r = await dallariGuncelle(api, secenek);
  assert.equal(GUNCELLEME_TAVANI, 10); assert.equal(r.guncellenen, 10);
  assert.deepEqual(r.sonuclar.map((s) => [s.pr, s.sonuc]), [[7, "hata"], [6, "reddedildi"], [5, "dokunulmadı"], ...[31, 30, 29, 28, 27, 26, 25, 24, 23, 22].map((n) => [n, "güncellendi"]), [21, "atlandı"], [20, "atlandı"]]);
  assert.match(r.sonuclar[0].neden, /okunamadı \(.*502/); assert.match(r.sonuclar[1].neden, /GitHub güncellemeyi reddetti \(.*422/);
  assert.equal(r.sonuclar[2].neden, "çakışma var; dokunulmadı");
  const guncellemeler = api.cagrilar.filter((c) => c.startsWith("GUNCELLE"));
  assert.equal(new Set(guncellemeler).size, guncellemeler.length, "PR başına en çok bir güncelleme");
  for (const n of [40, 41, 42, 21, 20]) assert.ok(!api.cagrilar.includes(`VERI #${n}`), `#${n} için veri okunmaz`);
  assert.ok(!api.cagrilar.some((c) => /^(POST|PATCH)/.test(c)));
  const k = sahteDepo({ 12: prHam(12, yorumDurumu()) }, { kimlikHatasi: true });
  await assert.rejects(dallariGuncelle(k.api, k.secenek), /KIMLIK HATASI/);
});

// ---------------------------------------------------------------- iş akışı: dal güncelleme işi
test("iş akışı: dal güncelleme işi yalnız ana dalın CI'ı yeşil bitince, ana daldan sabitlenmiş checkout'la, en dar izinle; döngü kurulamaz", () => {
  const kod = yml.split("\n").filter((s) => !s.trim().startsWith("#")).join("\n");
  const tetik = kod.slice(kod.indexOf("\n  tetikle:"), kod.indexOf("\n  birlestir:"));
  const birlestir = kod.slice(kod.indexOf("\n  birlestir:"), kod.indexOf("\n  guncelle:"));
  const is = kod.slice(kod.indexOf("\n  guncelle:"));
  assert.ok(!/\n {2}push:/.test(kod.slice(0, kod.indexOf("\npermissions:"))), "push tetiği yok: itme anında ana dalın CI'ı henüz koşmamıştır");
  assert.match(is, /name: ubden-inceleme-guncelle\n/);
  assert.match(is, /if: >-\n {6}github\.event_name == 'workflow_run'\n {8}&& github\.event\.workflow_run\.conclusion == 'success'\n {8}&& github\.event\.workflow_run\.event == 'push'\n {8}&& github\.event\.workflow_run\.head_branch == github\.event\.repository\.default_branch\n/);
  for (const [ad, parcasi] of [["tetikle", tetik], ["birlestir", birlestir]]) assert.match(parcasi, /workflow_run\.event == 'pull_request'/, `${ad} ana dal CI'ıyla koşmaz`);
  assert.match(is, /environment:[^\n]*\n {6}name: inceleme\n {6}deployment: false\n/, "uygulama anahtarı yalnız ana dala kısıtlı ortamdan");
  assert.match(is, /permissions:\n {6}contents: read[^\n]*\n {4}steps:/, "yalnız contents: read (betik indirme)");
  const SABIT = "actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1";
  assert.match(is, new RegExp(`uses: ${SABIT.replace(/[.]/g, "\\.")}\n {8}with:\n {10}ref: \\$\\{\\{ github\\.event\\.repository\\.default_branch \\}\\}\n {10}sparse-checkout: \\.github/ubden-inceleme\n`));
  assert.equal(kod.split(SABIT).length - 1, 2, "birleştirme ve güncelleme işlerinde sabit SHA"); assert.ok(!/actions\/checkout@v\d/.test(kod), "etiketle checkout yok");
  assert.ok(readFileSync(join(isAkislari, "sinama.yml"), "utf8").includes(SABIT), "sinama.yml ile aynı SHA");
  assert.match(is, /persist-credentials: false/);
  assert.match(is, /node \.github\/ubden-inceleme\/pr-yayinla\.mjs "\$REPO" --dal-guncelle/);
  assert.match(is, /CODEPILOT_APP_ID: \$\{\{ secrets\.CODEPILOT_APP_ID \}\}/);
  assert.ok(!/curl|WEBHOOK|GH_TOKEN|git push|head_ref|pull_request\.head/.test(is), "webhook çağrılmaz, git ile itilmez, PR kodu indirilmez");
  assert.ok(!/git push|update-branch/.test(kod), "iş akışında doğrudan itme ya da update-branch yok (yalnız gh-bot.mjs dalGuncelle)");
  assert.match(kod, /github\.event\.workflow_run\.event == 'push' && github\.event\.workflow_run\.head_branch == github\.event\.repository\.default_branch && 'ana-dal'\n/);
  assert.match(kod, /cancel-in-progress: \$\{\{ !\(github\.event_name == 'workflow_run' && github\.event\.workflow_run\.event == 'push' && github\.event\.workflow_run\.head_branch == github\.event\.repository\.default_branch\) \}\}/, "süren güncelleme koşusu kesilmez");
});
