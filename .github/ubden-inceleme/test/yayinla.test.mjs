import test from "node:test";
import assert from "node:assert/strict";
import { execFileSync, spawnSync } from "node:child_process";
import { existsSync, mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { BOT, DURUM_IMI, bulguImi, durumCoz, durumYorumuBul } from "../ortak.mjs";
import { paketKur } from "../pr-paket.mjs";
import { SINIR, dogrula, durumGovdesi, planla, yayinla, yorumKimlikleriniIsle } from "../pr-yayinla.mjs";
import { ACIK_B1, HEAD1, HEAD2, dosya, durumYorumu, hamVeri, sonuc, tur1Durumu } from "./veri.mjs";

const burada = dirname(fileURLToPath(import.meta.url));
const SABIT = { ajan: "inceleyen-1", tarih: "09.12.2026 17:40" };
const plan1 = (s = sonuc(), ham = hamVeri()) => planla(s, paketKur(ham), SABIT);

function tur2Ham(ek = {}) {
  const ham = hamVeri({
    yorumlar: [durumYorumu(tur1Durumu())],
    satirYorumlari: [{ id: 7001, user: { login: BOT }, body: `x\n${bulguImi("B1")}` }, { id: 7002, user: { login: BOT }, body: `y\n${bulguImi("B2")}` }],
    karsilastirma: { status: "ahead", files: [dosya("deploy/deploy.sh", "@@ -40,2 +40,2 @@\n-  docker compose up -d\n+  IMAGE_TAG=$TAG docker compose up -d")] },
    ...ek,
  });
  ham.pr.head.sha = HEAD2;
  return ham;
}

test("şema: geçerli sonuç hatasız; eksik, yanlış ve bilinmeyen alanlar yakalanır", () => {
  assert.deepEqual(dogrula(sonuc()), []);
  assert.deepEqual(dogrula({ head: HEAD1, karar: "onay", guven: 5, guven_gerekcesi: "Açık nokta yok.", ozet: "Küçük ve doğru bir düzeltme.", bulgular: [], kontroller: [] }), [], "en küçük geçerli sonuç");
  const hata = (degis) => { const s = sonuc(); degis(s); return dogrula(s).join("\n"); };
  assert.match(hata((s) => { s.karar = "merge"; }), /karar: onay \| degisiklik \| yorum/);
  assert.match(hata((s) => { s.guven = 6; }), /guven: 1\.\.5/);
  assert.match(hata((s) => { s.guven = 3.5; }), /guven: 1\.\.5/);
  assert.match(hata((s) => { delete s.ozet; }), /eksik alan: ozet/);
  assert.match(hata((s) => { s.head = "abc123"; }), /head: paketteki 40 haneli SHA/);
  assert.match(hata((s) => { s.birlestir = true; }), /bilinmeyen alan: birlestir/);
  assert.match(hata((s) => { s.bulgular[0].onem = "kritik"; }), /bulgular\[0\]\.onem: engelleyici \| duzeltilmeli \| not/);
  assert.match(hata((s) => { s.bulgular[0].yer = "src/api/kaydet.ts"; }), /bulgular\[0\]\.yer/);
  assert.match(hata((s) => { s.bulgular[0].kategori = "Üslup"; }), /bulgular\[0\]\.kategori/);
  assert.match(hata((s) => { s.bulgular[1].oneri = Array(12).fill("x").join("\n"); }), /oneri: en çok 10 satır/);
  assert.match(hata((s) => { s.bulgular[1].oneri = `x ${bulguImi("B9")}`; }), /oneri: betik imlerini içeremez/);
  assert.match(hata((s) => { delete s.bulgular[1].duzeltme_istemi; }), /duzeltme_istemi: engelleyici ve duzeltilmeli için zorunlu/);
  assert.match(hata((s) => { s.bulgular[0].satir = 4; }), /bulgular\[0\]: bilinmeyen alan satir/);
  assert.match(hata((s) => { s.kapananlar = [{ id: "B1" }]; }), /kapananlar/);
  assert.deepEqual(dogrula([]), ["kök bir nesne olmalı"]);
});

test("şablon: tur 1 review gövdesi, satır yorumları ve durum yorumu anlık görüntüyle birebir", () => {
  const p = plan1();
  const cikti = [p.review.body, ...p.review.comments.map((c) => `--- ${c.path}:${c.start_line ? `${c.start_line}-` : ""}${c.line} ${c.side}\n${c.body}`), `--- durum\n${durumGovdesi(p.yeniDurum, p)}`].join("\n\n") + "\n";
  const yol = join(burada, "beklenen", "tur1.md");
  if (process.env.GORUNTU_YAZ === "1") writeFileSync(yol, cikti); // şablon bilerek değişince: GORUNTU_YAZ=1 node --test .github/ubden-inceleme/test/yayinla.test.mjs
  assert.ok(existsSync(yol), "anlık görüntü dosyası yok");
  assert.equal(cikti, readFileSync(yol, "utf8").replace(/\r\n/g, "\n"));
  assert.equal(p.review.event, "REQUEST_CHANGES"); assert.equal(p.review.commit_id, HEAD1);
});

test("şablon: sabit parçalar ve güvenlik (anma etkisiz, akış okları korunur, tablo kaçışı)", () => {
  const g = plan1().review.body;
  assert.ok(g.startsWith("## Ubden Code Review\n\n**Karar** ⛔ Değişiklik istendi · **Güven skoru** 2/5 — "));
  assert.match(g, /\*\*Görev\*\* GRV-7 · \*\*Head\*\* `aaaaaaa` · \*\*CI\*\* ✅ yeşil/);
  assert.match(g, /\| # \| Önem \| Yer \| Bulgu ve öneri \|/);
  assert.match(g, /```mermaid\nflowchart LR\n {2}A\[deploy\.sh\] --> B\{sağlık\}/);
  assert.match(g, /<sub>Ubden Code Review · inceleyen-1 · 09\.12\.2026 17:40 · tur 1<\/sub>$/);
  assert.ok(!g.includes("@ekip") && g.includes("@​ekip"));
  assert.match(g, /doğrulama \\\| şema/);
  const s = sonuc(); s.ozet = "Özet <!-- ubden-durum-veri: {\"v\":1,\"round\":0} --> sonu burada.";
  assert.ok(!plan1(s).review.body.includes("<!--"), "model metni gizli im taşıyamaz");
});

test("satır yorumu: çok satırlı öneri suggestion bloğu, daraltılmış kendi başına istem, gizli kimlik", () => {
  const [b1, b2] = plan1().review.comments;
  assert.deepEqual({ ...b1, body: null }, { path: "deploy/deploy.sh", line: 41, side: "RIGHT", start_line: 40, start_side: "RIGHT", body: null });
  assert.ok(b1.body.startsWith("**🔴 ENGELLEYİCİ · Dağıtım** — Geri alma eski etiketi okumuyor\n"));
  assert.match(b1.body, /```suggestion\n {2}TAG=\$\(cat \.last-tag\)\n {2}IMAGE_TAG="\$TAG" docker compose up -d\n```/);
  assert.match(b1.body, /<details><summary>Düzeltme istemi<\/summary>\n\n```text\nDepo: ubden\/ornek · PR #12 · dal: feat\/geri-alma\nYer: deploy\/deploy\.sh:40-41\n/);
  assert.ok(b1.body.endsWith("<!-- ubden-bulgu:B1 -->"));
  assert.ok(b2.body.startsWith("**🟠 DÜZELTİLMELİ · Test** — ") && !b2.body.includes("suggestion"));
  const s = sonuc(); s.bulgular[1].oneri = "```js\nx\n```";
  assert.match(plan1(s).review.comments[0].body, /````suggestion\n```js\nx\n```\n````/, "öneri içindeki çit dış çiti uzatır");
});

test("satır yorumu yalnız PR diff'indeki satıra: diff dışı ve not bulguları tabloda kalır", () => {
  const p = plan1();
  assert.deepEqual(p.review.comments.map((c) => `${c.path}:${c.line}`), ["deploy/deploy.sh:41", "src/api/kaydet.ts:5"]);
  assert.match(p.review.body, /`src\/api\/kaydet\.ts:400` \| \*\*Diff dışındaki çağıran\*\*.*_\(satır diff dışında; yalnız tabloda\)_/);
  assert.equal(p.yeniDurum.open.length, 4, "tablodaki bulgular da durumda izlenir");
});

test("üst sınırlar: en çok 8 satır yorumu (önce engelleyici), en çok 3 not, hafifte en çok 3 bulgu", () => {
  const satirlar = Array.from({ length: 30 }, (_, i) => `+satır ${i}`);
  const ham = hamVeri(); ham.dosyalar.push(dosya("src/buyuk.ts", ["@@ -0,0 +1,30 @@", ...satirlar].join("\n")));
  for (let i = 0; i < 40; i++) ham.dosyalar.push(dosya(`src/m${i}.ts`, "@@ -1 +1 @@\n+x"));
  const b = (i, onem) => ({ onem, kategori: "Doğruluk", yer: `src/buyuk.ts:${i + 1}`, baslik: `Bulgu ${onem} ${i}`, govde: "Açıklama metni.", ...(onem === "not" ? {} : { duzeltme_istemi: "Bu satırdaki hatayı düzelt; başka dosyaya dokunma." }) });
  const s = sonuc({ bulgular: [...Array.from({ length: 9 }, (_, i) => b(i, "duzeltilmeli")), b(20, "engelleyici"), b(21, "engelleyici"), ...Array.from({ length: 5 }, (_, i) => b(10 + i, "not"))] });
  const p = plan1(s, ham);
  assert.equal(p.review.comments.length, SINIR.satirYorumu);
  assert.deepEqual(p.review.comments.slice(0, 2).map((c) => c.line), [21, 22], "engelleyiciler önce");
  assert.equal(p.yeniDurum.open.filter((x) => x.onem === "not").length, 3);
  assert.equal(p.yeniDurum.open.length, 11 + 3);
  assert.match(p.uyarilar.join("|"), /2 not sınır \(3\) nedeniyle atıldı/);
  assert.match(p.uyarilar.join("|"), /3 bulgu satır yorumu sınırı \(8\) nedeniyle yalnız tabloda/);
  assert.match(p.review.body, /_\(satır yorumu sınırı; yalnız tabloda\)_/);

  const hafifHam = hamVeri(); hafifHam.dosyalar = [dosya("src/kucuk.ts", ["@@ -0,0 +1,30 @@", ...satirlar].join("\n"))];
  const hs = sonuc({ dosyalar: [], akis: null, bulgular: [b(0, "not"), b(1, "duzeltilmeli"), b(2, "engelleyici"), b(3, "duzeltilmeli"), b(4, "not")].map((x) => ({ ...x, yer: x.yer.replace("buyuk", "kucuk") })) });
  const paket = paketKur(hafifHam); assert.equal(paket.seviye, "hafif");
  const hp = planla(hs, paket, SABIT);
  assert.deepEqual(hp.yeniDurum.open.map((x) => x.onem), ["engelleyici", "duzeltilmeli", "duzeltilmeli"], "en düşük önem atılır");
  assert.match(hp.uyarilar.join("|"), /hafif seviye: 2 bulgu sınır \(3\)/);
});

test("kimlik tekilleştirme: daha önce yayınlanan bulgu yeniden satır yorumu olmaz", () => {
  const s = sonuc({ head: HEAD2, kapananlar: [], bulgular: [sonuc().bulgular[1], sonuc().bulgular[0], { onem: "duzeltilmeli", kategori: "Doğruluk", yer: "deploy/deploy.sh:42", baslik: "Sağlık denetimi sonucu yok sayılıyor", govde: "curl başarısız olsa da betik sürüyor.", duzeltme_istemi: "curl başarısızsa rollback çağır; kabul: sağlıksız dağıtım geri alınır." }, { kimlik: "B1", onem: "engelleyici", kategori: "Dağıtım", yer: "deploy/deploy.sh:41", baslik: "Aynı kimlik ikinci kez", govde: "Yinelenen kayıt.", duzeltme_istemi: "Yinelenen kayıt için istem metni burada." }] });
  const p = planla(s, paketKur(tur2Ham()), SABIT);
  assert.equal(p.tur, 2);
  assert.equal(p.review.comments.length, 1, "yalnız yeni bulgu");
  assert.equal(p.review.comments[0].line, 42);
  assert.deepEqual(p.yeniDurum.open.map((b) => b.kimlik).slice(0, 2), ["B1", "B2"]);
  assert.equal(p.yeniDurum.open.length, 3);
  assert.equal(p.yeniDurum.open[0].yorumId, 7001, "açık bulgunun konu kimliği korunur");
  assert.match(p.uyarilar.join("|"), /B1 iki kez verildi/);
  assert.match(p.review.body, /🆕 \*\*Sağlık denetimi sonucu yok sayılıyor\*\*/);
  assert.match(p.review.body, /⏳ açık: \*\*Geri alma eski etiketi okumuyor\*\*/);
  assert.ok(!p.review.body.includes("<details><summary>Dosyalar") && !p.review.body.includes("mermaid"), "tur ≥2: dosya tablosu ve akış yinelenmez");

  const kimliksiz = sonuc({ bulgular: [{ onem: "duzeltilmeli", kategori: "Test", yer: "src/api/kaydet.ts:5", baslik: "Geçersiz girdi testi yok", govde: "Aynı bulgu, kimlik verilmedi.", duzeltme_istemi: "kaydet için geçersiz girdi testi ekle; başka dosyaya dokunma." }] });
  const k1 = plan1(kimliksiz);
  const ham = hamVeri({ yorumlar: [durumYorumu({ ...k1.yeniDurum })], karsilastirma: { status: "ahead", files: [] } }); ham.pr.head.sha = HEAD2;
  const k2 = planla({ ...kimliksiz, head: HEAD2 }, paketKur(ham), SABIT);
  assert.equal(k2.review.comments.length, 0, "üretilen kimlik kararlıdır: aynı yol + başlık yeniden yayınlanmaz");
  assert.equal(k2.yeniDurum.open.length, 1);
});

test("kapananlar: konuya yanıt + çözme planı, durumdan düşer; bilinmeyen kimlik uyarıdır", () => {
  const s = sonuc({ head: HEAD2, karar: "onay", guven: 4, guven_gerekcesi: "Yalnız test eksiği kaldı.", bulgular: [], kapananlar: ["B1", "B77"] });
  const p = planla(s, paketKur(tur2Ham()), SABIT);
  assert.deepEqual(p.yanitlar, [{ kimlik: "B1", yorumId: 7001, body: "✅ Düzeldi: `bbbbbbb` ile kapandı." }]);
  assert.deepEqual(p.yeniDurum.open.map((b) => b.kimlik), ["B2"]);
  assert.deepEqual(p.yeniDurum.closed, ["B1"]);
  assert.equal(p.review.event, "APPROVE");
  assert.match(p.review.body, /✅ düzeldi: \*\*Geri alma eski etiketi okumuyor\*\*/);
  assert.match(p.uyarilar.join("|"), /kapananlar: B77 açık bulgular arasında yok/);
  assert.match(durumGovdesi(p.yeniDurum, p), /✅ Onaylandı; güven 4\/5; 1 açık bulgu, birleştirme sahibinde · 1 🟠 açık/);
  assert.match(p.yeniDurum.history[0], /tur 2 · ✅ Onay · 0 yeni, 1 düzeldi, 1 açık/);
});

test("karar tutarlılığı: yalnız güvenli yöne düzeltilir", () => {
  const onay = { head: HEAD2, karar: "onay", guven: 5, guven_gerekcesi: "Açık nokta yok.", bulgular: [], kapananlar: [] };
  const a = planla(sonuc(onay), paketKur(tur2Ham()), SABIT);
  assert.equal(a.review.event, "REQUEST_CHANGES", "açık engelleyici varken onay verilemez");
  assert.match(a.uyarilar.join("|"), /karar onay → degisiklik: 1 açık engelleyici var/);
  const kirmizi = [{ id: 1, name: "test", status: "completed", conclusion: "failure", app: { slug: "github-actions" } }];
  const b = planla(sonuc({ ...onay, kapananlar: ["B1"] }), paketKur(tur2Ham({ kontroller: kirmizi })), SABIT);
  assert.equal(b.review.event, "COMMENT", "kırmızı CI'da onay yok");
  const c = planla(sonuc({ ...onay, guven: 3, kapananlar: ["B1"] }), paketKur(tur2Ham()), SABIT);
  assert.equal(c.review.event, "COMMENT", "güven 3 onay değildir");
  const d = planla(sonuc({ ...onay, karar: "degisiklik", guven: 2, kapananlar: ["B1"] }), paketKur(tur2Ham()), SABIT);
  assert.equal(d.review.event, "COMMENT", "engelleyici ve kırmızı CI yokken değişiklik istenmez");
  const bekleyen = [{ id: 1, name: "test", status: "in_progress", conclusion: null, app: { slug: "github-actions" } }];
  const e = planla(sonuc({ ...onay, kapananlar: ["B1", "B2"] }), paketKur(tur2Ham({ kontroller: bekleyen })), SABIT);
  assert.equal(e.review.event, "APPROVE"); assert.match(e.review.body, /CI bekleniyor/);
  assert.match(durumGovdesi(e.yeniDurum, e), /⏳ Onaylandı, CI bekleniyor/);
  const ham = tur2Ham(); ham.pr.user.login = BOT;
  assert.equal(planla(sonuc({ ...onay, kapananlar: ["B1"] }), paketKur(ham), SABIT).review.event, "COMMENT", "bot kendi PR'ını onaylayamaz");
});

test("durum gidiş-dönüş: yayınlanan durum yorumundan sonraki tur aynı durumu okur; tur 3'te karar bekleniyor", () => {
  const p1 = plan1();
  const govde1 = durumGovdesi(p1.yeniDurum, p1);
  assert.ok(govde1.startsWith(DURUM_IMI));
  const okunan = durumCoz(durumYorumuBul([{ id: 5, user: { login: BOT }, body: govde1 }]).body);
  assert.deepEqual(okunan, { ...p1.yeniDurum });
  assert.equal(okunan.round, 1); assert.equal(okunan.lastReviewedSha, HEAD1);
  assert.deepEqual(okunan.open.map((b) => b.kimlik), ["B1", "B2", "B-28d59c", "B-886d56"]);

  const ham3 = tur2Ham({ yorumlar: [durumYorumu(tur1Durumu({ round: 2 }))] });
  const p3 = planla(sonuc({ head: HEAD2, bulgular: [], kapananlar: [] }), paketKur(ham3, { olay: "yeni-commit" }), SABIT);
  assert.equal(p3.tur, 3); assert.equal(p3.durumYorumuId, 9001, "var olan yorum yerinde güncellenir");
  const govde3 = durumGovdesi(p3.yeniDurum, p3);
  assert.match(govde3, /⏸️ Karar bekleniyor \(3 tur doldu; `\/incele` ile sürer\) · 1 🔴 · 1 🟠 açık · \[son inceleme\]/);
  assert.equal(p3.yeniDurum.history.length, 2);
  const islenmis = yorumKimlikleriniIsle(p1.yeniDurum, [{ id: 801, user: { login: BOT }, body: bulguImi("B1") }, { id: 802, user: { login: BOT }, body: bulguImi("B2") }]);
  assert.deepEqual(islenmis.open.map((b) => b.yorumId), [801, 802, undefined, undefined]);
});

test("CI turu (aynı head): tur artmaz; PR kaynaklı değilse yalnız durum yorumu, PR kaynaklıysa tek engelleyici", () => {
  const kirmizi = [{ id: 1, name: "test", status: "completed", conclusion: "failure", app: { slug: "github-actions" } }];
  const ham = hamVeri({ yorumlar: [durumYorumu(tur1Durumu({ lastKarar: "onay", open: [] }))], kontroller: kirmizi });
  const altyapi = planla(sonuc({ karar: "yorum", guven: 4, bulgular: [], kapananlar: [], ozet: "Kırmızı iş ana dalda da kırmızı; PR kaynaklı değil." }), paketKur(ham, { olay: "ci" }), SABIT);
  assert.equal(altyapi.review, null, "review yok");
  assert.equal(altyapi.tur, 1); assert.equal(altyapi.yeniDurum.lastKarar, "onay");
  assert.deepEqual(altyapi.yeniDurum.ciReported, [HEAD1]);
  assert.match(altyapi.yeniDurum.history[0], /CI ❌ kırmızı: Kırmızı iş ana dalda da kırmızı/);

  const prKaynakli = planla(sonuc({ karar: "degisiklik", kapananlar: [], bulgular: [{ onem: "engelleyici", kategori: "Test", yer: "src/api/kaydet.ts:5", baslik: "Yeni doğrulama var olan testi kırıyor", govde: "kaydet.test.ts boş nesne gönderiyor; ZodError atılıyor.", duzeltme_istemi: "kaydet.test.ts içindeki girdiyi şemaya uygun yap; kabul: test işi yeşil." }] }), paketKur(ham, { olay: "ci" }), SABIT);
  assert.equal(prKaynakli.review.event, "REQUEST_CHANGES"); assert.equal(prKaynakli.review.comments.length, 1); assert.equal(prKaynakli.tur, 1);
});

test("HEAD değişti: komut yayınlamayı reddeder (çıkış 3); --kuru --veri ağa çıkmadan planı basar", () => {
  const d = mkdtempSync(join(tmpdir(), "ubden-inceleme-"));
  const veri = join(d, "ham.json"), sonucDosyasi = join(d, "sonuc.json");
  const betik = join(burada, "..", "pr-yayinla.mjs");
  const ortam = { ...process.env, CODEPILOT_APP_ID: "", CODEPILOT_PRIVATE_KEY: "", CODEPILOT_INSTALLATION_ID: "" };
  const kos = (...a) => spawnSync(process.execPath, [betik, "ubden/ornek", "12", sonucDosyasi, "--kuru", "--veri", veri, ...a], { encoding: "utf8", env: ortam });

  const ham = hamVeri(); ham.pr.head.sha = HEAD2;
  writeFileSync(veri, JSON.stringify(ham)); writeFileSync(sonucDosyasi, JSON.stringify(sonuc()));
  const red = kos();
  assert.equal(red.status, 3); assert.match(red.stderr, /^HEAD DEGISTI: paket aaaaaaa, şimdi bbbbbbb/); assert.equal(red.stdout, "");

  writeFileSync(veri, JSON.stringify(hamVeri()));
  const tamam = kos("--ajan", "inceleyen-1");
  assert.equal(tamam.status, 0, tamam.stderr);
  const j = JSON.parse(tamam.stdout);
  assert.equal(j.kuru, true); assert.equal(j.review.event, "REQUEST_CHANGES"); assert.equal(j.review.comments.length, 2);
  assert.ok(j.durumYorumu.body.startsWith(DURUM_IMI)); assert.equal(j.durumYorumu.id, null);

  writeFileSync(sonucDosyasi, JSON.stringify({ ...sonuc(), karar: "merge" }));
  const sema = kos();
  assert.equal(sema.status, 2); assert.match(sema.stderr, /^SEMA HATASI \(1\):\n- karar:/);

  const kapali = hamVeri(); kapali.pr.state = "closed";
  writeFileSync(veri, JSON.stringify(kapali)); writeFileSync(sonucDosyasi, JSON.stringify(sonuc()));
  assert.match(kos().stderr, /^PR KAPALI/);

  const paket = execFileSync(process.execPath, [join(burada, "..", "pr-paket.mjs"), "ubden/ornek", "12", "--veri", veri.replace("ham.json", "ham2.json")], { encoding: "utf8", env: ortam, input: "", stdio: ["pipe", "pipe", "pipe"] , ...(writeFileSync(join(d, "ham2.json"), JSON.stringify(hamVeri())), {}) });
  assert.match(paket, /^# PR PAKETİ ubden\/ornek#12\nmod: ilk \| tur: 1 \| seviye: derin\nhead: a{40} \| taban: - \| base: main@ccccccc \| dal: feat\/geri-alma\n/);
});

test("yayın sırası (sahte istemci): review → yorum kimlikleri → yanıt + çözme → durum yorumu yerinde", async () => {
  const cagrilar = [];
  const api = {
    depo: "ubden/ornek", yazma: true,
    async yaz(m, yol, govde) {
      cagrilar.push(`${m} ${yol}`);
      if (yol.endsWith("/reviews")) return { id: 55, html_url: "https://github.com/ubden/ornek/pull/12#pullrequestreview-55", user: { login: BOT } };
      if (m === "PATCH") { api.durumGovdesi = govde.body; return { html_url: "https://github.com/ubden/ornek/pull/12#issuecomment-9001" }; }
      return { id: 1, user: { login: BOT } };
    },
    async sayfala(yol) { cagrilar.push(`GET ${yol}`); return [{ id: 8003, user: { login: BOT }, body: bulguImi("B3") }]; },
    async graphql(q) { cagrilar.push(q.startsWith("mutation") ? "GQL resolveReviewThread" : "GQL reviewThreads"); return q.startsWith("mutation") ? {} : { repository: { pullRequest: { reviewThreads: { nodes: [{ id: "T1", isResolved: false, comments: { nodes: [{ databaseId: 7001 }] } }] } } } }; },
  };
  const s = sonuc({ head: HEAD2, kapananlar: ["B1"], bulgular: [{ kimlik: "B3", onem: "duzeltilmeli", kategori: "Doğruluk", yer: "deploy/deploy.sh:42", baslik: "Sağlık denetimi sonucu yok sayılıyor", govde: "curl başarısız olsa da betik sürüyor.", duzeltme_istemi: "curl başarısızsa rollback çağır; kabul: sağlıksız dağıtım geri alınır." }] });
  const c = await yayinla(api, 12, planla(s, paketKur(tur2Ham()), SABIT));
  assert.deepEqual(cagrilar, ["POST repos/ubden/ornek/pulls/12/reviews", "GET repos/ubden/ornek/pulls/12/reviews/55/comments", "GQL reviewThreads", "POST repos/ubden/ornek/pulls/12/comments/7001/replies", "GQL resolveReviewThread", "PATCH repos/ubden/ornek/issues/comments/9001"]);
  assert.equal(c.cozulen, 1); assert.equal(c.satirYorumu, 1);
  const d = durumCoz(api.durumGovdesi);
  assert.equal(d.lastReviewUrl, c.review); assert.equal(d.round, 2);
  assert.deepEqual(d.open.map((b) => [b.kimlik, b.yorumId]), [["B2", 7002], ["B3", 8003]]);
  assert.ok(!cagrilar.some((x) => /merge|ready|update-branch|rerun|dismiss/.test(x)));
});

test("ACIK_B1 sabiti açık bulgu biçimine uyar", () => { assert.deepEqual(Object.keys(ACIK_B1), ["kimlik", "onem", "kategori", "yer", "baslik", "yorumId"]); });
