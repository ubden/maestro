// İş akışındaki "Atlama kuralları ve seviye" adımını sahte bir `gh` ile yerelde koşturur (bash + jq gerekir; yoksa atlanır).
// Adım kararı kendisi vermez: ana daldaki kapi.mjs + ortak.mjs'i API ile alır ve çalıştırır. Amaç: kapı ile pr-paket.mjs
// aynı kararı versin; risk yolundaki hiçbir değişiklik atlanmasın; kapı yoksa ya da bozuksa adım ATLAMASIN.
import test from "node:test";
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { copyFileSync, mkdirSync, mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { BOT } from "../ortak.mjs";
import { paketKur } from "../pr-paket.mjs";
import { kapiKarari } from "../kapi.mjs";
import { durumGovdesi } from "../pr-yayinla.mjs";
import { HEAD1, HEAD2, hamVeri, tur1Durumu } from "./veri.mjs";

const burada = dirname(fileURLToPath(import.meta.url));
const yml = readFileSync(join(burada, "..", "..", "workflows", "ubden-inceleme.yml"), "utf8").replace(/\r\n/g, "\n");
const varMi = spawnSync("bash", ["-c", "jq --version && awk --version"], { encoding: "utf8" }).status === 0;

function adimBetigi(id) {
  const m = yml.match(new RegExp(`id: ${id}\\n[\\s\\S]*?run: \\|\\n((?: {10}.*\\n|\\n)+)`));
  assert.ok(m, `adım bulunamadı: ${id}`);
  return m[1].split("\n").map((s) => s.slice(10)).join("\n");
}

const SAHTE_GH = `#!/usr/bin/env bash
yol=""; jqe=""
while (($#)); do case "$1" in api|--paginate) ;; --jq) jqe="$2"; shift ;; -H) shift ;; *) yol="$1" ;; esac; shift; done
case "$yol" in
  */contents/*) f="\${yol#*/contents/}"; f="$SAHTE/taban/\${f%%\\?*}"; [[ -f "$f" ]] || { echo '{"message":"Not Found"}'; exit 1; } ;;
  */files*) f="$SAHTE/files.json" ;;
  */comments*) f="$SAHTE/comments.json" ;;
  */pulls/*) f="$SAHTE/pr.json" ;;
  *) echo "beklenmeyen çağrı: $yol" >&2; exit 1 ;;
esac
if [[ -n "$jqe" ]]; then jq -r "$jqe" "$f"; else cat "$f"; fi
`;

function kos(ham, { olay = "yeni-commit", ciSha = "", kapi = "var" } = {}) {
  const d = mkdtempSync(join(tmpdir(), "ubden-isakisi-")).replace(/\\/g, "/");
  writeFileSync(`${d}/gh`, SAHTE_GH); writeFileSync(`${d}/adim.sh`, adimBetigi("karar"));
  // "ana dal": kapı betiği ve ortak kurallar; taban daldaki ayar dosyaları
  mkdirSync(`${d}/taban/.github/ubden-inceleme`, { recursive: true });
  if (kapi !== "yok") { copyFileSync(join(burada, "..", "ortak.mjs"), `${d}/taban/.github/ubden-inceleme/ortak.mjs`); copyFileSync(join(burada, "..", "kapi.mjs"), `${d}/taban/.github/ubden-inceleme/kapi.mjs`); }
  if (kapi === "bozuk") writeFileSync(`${d}/taban/.github/ubden-inceleme/kapi.mjs`, "throw new Error('bozuk');\n");
  if (ham.ayar?.reviewMd) writeFileSync(`${d}/taban/REVIEW.md`, ham.ayar.reviewMd);
  if (ham.ayar?.incelemeYml) writeFileSync(`${d}/taban/.github/inceleme.yml`, ham.ayar.incelemeYml);
  writeFileSync(`${d}/pr.json`, JSON.stringify(ham.pr)); writeFileSync(`${d}/files.json`, JSON.stringify(ham.dosyalar)); writeFileSync(`${d}/comments.json`, JSON.stringify(ham.yorumlar));
  writeFileSync(`${d}/cikti`, ""); writeFileSync(`${d}/ozet`, "");
  const r = spawnSync("bash", ["-c", 'd=$(cygpath -u "$SAHTE" 2>/dev/null || echo "$SAHTE"); chmod +x "$d/gh"; PATH="$d:$PATH" bash "$d/adim.sh"'], {
    encoding: "utf8",
    env: { ...process.env, SAHTE: d, GITHUB_OUTPUT: `${d}/cikti`, GITHUB_STEP_SUMMARY: `${d}/ozet`, REPO: "ubden/ornek", PR_NO: "12", OLAY: olay, CI_SHA: ciSha, ANA_DAL: "main", GH_TOKEN: "x" },
  });
  assert.equal(r.status, 0, r.stderr);
  const cikti = Object.fromEntries(readFileSync(`${d}/cikti`, "utf8").trim().split("\n").filter(Boolean).map((s) => s.split("=")));
  return { ...cikti, neden: r.stdout.match(/::notice::Atlandı: (.*)/)?.[1] ?? null, ...(r.stdout.includes("::warning::") ? { uyari: r.stdout.match(/::warning::([^;]*)/)[1] } : {}) };
}
const durumlu = (durum, yazar = BOT) => [{ id: 1, user: { login: "biri" }, body: "sıradan yorum" }, { id: 2, user: { login: yazar }, body: durumGovdesi(durum, { ci: "yesil", tarih: "09.12.2026 15:02" }) }];

test("iş akışı adımı: tetikler, head ve seviye pr-paket ile aynı", { skip: !varMi && "bash/jq yok" }, () => {
  const ham = hamVeri();
  assert.deepEqual(kos(ham), { head: HEAD1, seviye: paketKur(ham).seviye, neden: null });
  const kucuk = hamVeri(); kucuk.dosyalar = kucuk.dosyalar.filter((x) => x.filename !== "deploy/deploy.sh");
  assert.equal(paketKur(kucuk).seviye, "hafif"); assert.equal(kos(kucuk).seviye, "hafif");
  const orta = hamVeri(); orta.dosyalar = [{ filename: "src/a.ts", status: "modified", additions: 80, deletions: 10, changes: 90, patch: "@@ -1 +1 @@\n+x" }];
  assert.equal(paketKur(orta).seviye, "standart"); assert.equal(kos(orta).seviye, "standart");
});

test("iş akışı adımı: atlama kuralları pr-paket ile aynı nedeni verir", { skip: !varMi && "bash/jq yok" }, () => {
  const dene = (degis, secenek = {}) => { const h = hamVeri(); degis(h); return [kos(h, secenek).neden, paketKur(h, { olay: secenek.olay ?? "yeni-commit" }).neden]; };
  assert.deepEqual(dene((h) => { h.pr.draft = true; }), ["taslak", "taslak"]);
  assert.deepEqual(dene((h) => { h.pr.draft = true; }, { olay: "istek" }), [null, null]);
  assert.deepEqual(dene((h) => { h.pr.labels.push({ name: "inceleme-yok" }); }), ["inceleme-yok etiketi", "inceleme-yok etiketi"]);
  assert.deepEqual(dene((h) => { h.dosyalar = h.dosyalar.filter((x) => /lock|snap|png/.test(x.filename)); }), Array(2).fill("yalnız yoksayılan dosyalar değişti"));
  assert.deepEqual(dene((h) => { h.yorumlar = durumlu(tur1Durumu()); }), Array(2).fill("bu head zaten incelendi"));
  assert.deepEqual(dene((h) => { h.yorumlar = durumlu(tur1Durumu({ round: 3 })); h.pr.head.sha = HEAD2; }), Array(2).fill("3 tur doldu; sahibi /incele yazınca sürer"));
  assert.deepEqual(dene((h) => { h.yorumlar = durumlu(tur1Durumu({ round: 3 })); h.pr.head.sha = HEAD2; }, { olay: "istek" }), [null, null]);
  assert.deepEqual(dene((h) => { h.yorumlar = durumlu(tur1Durumu({ round: 3 }), "saldirgan"); h.pr.head.sha = HEAD2; }), [null, null], "sahte durum yorumu yok sayılır");
  // tur sınırı taban daldaki .github/inceleme.yml'den (sinirlar.tur) kapıya ulaşır; paketle aynı
  const sekiz = (round) => (h) => { h.yorumlar = durumlu(tur1Durumu({ round })); h.pr.head.sha = HEAD2; h.ayar = { reviewMd: null, incelemeYml: "sinirlar: {tur: 8}\n" }; };
  assert.deepEqual(dene(sekiz(3)), [null, null]);
  assert.deepEqual(dene(sekiz(8)), Array(2).fill("8 tur doldu; sahibi /incele yazınca sürer"));
  assert.equal(dene((h) => { h.pr.head.repo.full_name = "disari/ornek"; })[0], "çatal (fork) PR'ı incelenmez");
  assert.equal(dene((h) => { h.pr.user.login = "dependabot[bot]"; })[0], "dependabot PR'ı");
  assert.equal(dene((h) => { h.pr.state = "closed"; })[0], "PR açık değil");
});

// B1: kapı, risk yolundaki hiçbir değişikliği "yalnız yoksayılan dosyalar değişti" diye atlayamaz.
const RISK = ["deploy/deploy.sh", ".github/workflows/ci.yml", "src/auth/guard.ts", "src/auth.ts", "lib/user-permissions.ts", "api/session-store.js", "REVIEW.md", ".github/inceleme.yml", ".github/ubden-inceleme/ortak.mjs", "db/migrations/0004.sql", "Dockerfile", ".env.production"];
const silinen = (yol) => ({ filename: yol, status: "removed", additions: 0, deletions: 2, changes: 2, patch: "@@ -1,2 +0,0 @@\n-a\n-b" });
const tasinan = (eski, yeni) => ({ filename: yeni, previous_filename: eski, status: "renamed", additions: 0, deletions: 0, changes: 0 });
const kipDegisen = (yol) => ({ filename: yol, status: "modified", additions: 0, deletions: 0, changes: 0 }); // chmod: diff yok
const kilit = { filename: "pnpm-lock.yaml", status: "modified", additions: 300, deletions: 0, changes: 300, patch: "@@ -1 +1,300 @@\n+kilit" };
const karar = (dosyalar, ek = {}) => { const h = hamVeri(); h.dosyalar = dosyalar; return kapiKarari({ pr: h.pr, dosyalar, yorumlar: h.yorumlar, olay: "yeni-commit", ...ek }); };

test("kapı: yalnız risk dosyası SİLEN PR atlanmaz ve derin sayılır; sıradan silme atlanır", () => {
  for (const y of RISK) { const k = karar([silinen(y)]); assert.equal(k.atla, undefined, y); assert.equal(k.seviye, "derin", y); assert.equal(k.head, HEAD1); }
  assert.deepEqual(karar([silinen("src/eski.ts")]), { atla: "yalnız yoksayılan dosyalar değişti" });
  assert.deepEqual(karar([silinen("pnpm-lock.yaml")]), { atla: "yalnız yoksayılan dosyalar değişti" });
});

test("kapı: risk dosyasını yeniden adlandıran / taşıyan PR atlanmaz (eski ya da yeni yol riskliyse)", () => {
  assert.equal(karar([tasinan("deploy/deploy.sh", "scripts/yayin.sh")]).seviye, "derin", "riskten dışarı taşıma");
  assert.equal(karar([tasinan("scripts/yayin.sh", "deploy/deploy.sh")]).seviye, "derin", "riske taşıma");
  assert.equal(karar([tasinan("src/auth/guard.ts", "assets/guard.png")]).seviye, "derin", "yeni ad yoksayılan desene uysa bile");
  assert.equal(karar([tasinan(".github/workflows/ci.yml", ".github/workflows-kapali/ci.yml")]).seviye, "derin");
  assert.deepEqual(karar([tasinan("src/a.ts", "src/b.ts")]), { atla: "yalnız yoksayılan dosyalar değişti" }, "sıradan, içeriksiz yeniden adlandırma atlanır");
});

test("kapı: risk dosyasında yalnız kip (chmod) değişikliği ve diff'siz büyük değişiklik atlanmaz", () => {
  for (const y of ["deploy/deploy.sh", ".github/ubden-inceleme/kapi.mjs", "src/auth/guard.ts"]) assert.equal(karar([kipDegisen(y)]).seviye, "derin", y);
  assert.equal(karar([{ filename: "infra/main.tf", status: "modified", additions: 5000, deletions: 4000, changes: 9000 }]).seviye, "derin");
  assert.deepEqual(karar([kipDegisen("src/arac.sh")]), { atla: "yalnız yoksayılan dosyalar değişti" });
});

test("kapı: yoksayılan + risk karışık PR atlanmaz; ayardaki derin_yollar ve yoksay da kapıda geçerli", () => {
  assert.equal(karar([kilit, silinen("REVIEW.md")]).seviye, "derin");
  assert.equal(karar([kilit, { filename: "logo.png", status: "added", changes: 0 }, kipDegisen(".github/inceleme.yml")]).seviye, "derin");
  assert.deepEqual(karar([kilit, { filename: "logo.png", status: "added", changes: 0 }]), { atla: "yalnız yoksayılan dosyalar değişti" });
  const yml = 'derin_yollar: ["billing/**"]\nyoksay: ["docs/api/**"]\n';
  assert.equal(karar([silinen("billing/fatura.ts")], { incelemeYml: yml }).seviye, "derin");
  assert.deepEqual(karar([silinen("billing/fatura.ts")]), { atla: "yalnız yoksayılan dosyalar değişti" }, "ayar yokken sıradan silme");
  assert.deepEqual(karar([{ filename: "docs/api/a.md", status: "modified", additions: 1, deletions: 0, changes: 1, patch: "@@ -1 +1 @@\n+x" }], { incelemeYml: yml }), { atla: "yalnız yoksayılan dosyalar değişti" });
});

test("kapı ile paket aynı kararı verir (risk dosyaları: silme, taşıma, kip)", () => {
  for (const dosyalar of [[silinen("src/auth.ts")], [tasinan("deploy/deploy.sh", "x.sh")], [kipDegisen("REVIEW.md")], [kilit, silinen(".github/ubden-inceleme/ortak.mjs")], [silinen("src/eski.ts")]]) {
    const h = hamVeri(); h.dosyalar = dosyalar; const p = paketKur(h, { olay: "yeni-commit" }), k = karar(dosyalar);
    assert.equal(k.atla ?? null, p.neden, JSON.stringify(dosyalar[0])); if (!k.atla) assert.equal(k.seviye, p.seviye);
  }
});

test("iş akışı adımı: risk silmesi uçtan uca atlanmaz; kapı ana dalda yoksa ya da bozuksa adım ATLAMAZ, tetikler", { skip: !varMi && "bash/jq yok" }, () => {
  const sil = (yol) => { const h = hamVeri(); h.dosyalar = [silinen(yol)]; return h; };
  for (const y of ["src/auth.ts", "REVIEW.md", ".github/ubden-inceleme/ortak.mjs", "deploy/deploy.sh"]) assert.deepEqual(kos(sil(y)), { head: HEAD1, seviye: "derin", neden: null }, y);
  assert.equal(kos(sil("src/eski.ts")).neden, "yalnız yoksayılan dosyalar değişti");
  assert.deepEqual(kos(sil("src/eski.ts"), { kapi: "yok" }), { head: HEAD1, seviye: "derin", neden: null, uyari: "kapı betiği ana dalda yok (ilk kurulum)" });
  assert.deepEqual(kos(sil("src/eski.ts"), { kapi: "bozuk" }), { head: HEAD1, seviye: "derin", neden: null, uyari: "kapı betiği hata verdi" });
  const ayarli = sil("billing/fatura.ts"); ayarli.ayar = { incelemeYml: 'derin_yollar: ["billing/**"]\n' };
  assert.equal(kos(ayarli).seviye, "derin", "taban daldaki .github/inceleme.yml kapıya ulaşır");
});

test("iş akışı adımı: çatal PR'ı kapı yokken ya da bozukken de atlanır; kaynak depo silinmişse de çatal sayılır", { skip: !varMi && "bash/jq yok" }, () => {
  for (const repo of [{ full_name: "disari/ornek" }, null]) for (const kapi of ["var", "yok", "bozuk"]) {
    const h = hamVeri(); h.pr.head.repo = repo;
    assert.deepEqual(kos(h, { kapi }), { atla: "1", neden: "çatal (fork) PR'ı incelenmez" }, `${JSON.stringify(repo)} ${kapi}`);
  }
});

test("iş akışı adımı: olaya bağlı PR yoksa (çatalın CI koşusu) atlanır", { skip: !varMi && "bash/jq yok" }, () => {
  const d = mkdtempSync(join(tmpdir(), "ubden-olay-")).replace(/\\/g, "/");
  writeFileSync(`${d}/adim.sh`, adimBetigi("olay")); writeFileSync(`${d}/cikti`, "");
  const r = spawnSync("bash", [`${d}/adim.sh`], { encoding: "utf8", env: { ...process.env, GITHUB_OUTPUT: `${d}/cikti`, OLAY_ADI: "workflow_run", EYLEM: "completed", PR_NO: "" } });
  assert.equal(r.status, 0, r.stderr);
  assert.equal(readFileSync(`${d}/cikti`, "utf8"), "olay=ci\natla=1\n");
});

test("iş akışı adımı: CI olayı eski commit ya da bildirilmiş head için atlanır", { skip: !varMi && "bash/jq yok" }, () => {
  const h = hamVeri({ yorumlar: durumlu(tur1Durumu()) });
  assert.equal(kos(h, { olay: "ci", ciSha: HEAD2 }).neden, "CI hatası eski bir commit'e ait");
  assert.equal(kos(h, { olay: "ci", ciSha: HEAD1 }).head, HEAD1, "incelenmiş head'de CI hatası tetikler");
  const b = hamVeri({ yorumlar: durumlu(tur1Durumu({ ciReported: [HEAD1] })) });
  assert.equal(kos(b, { olay: "ci", ciSha: HEAD1 }).neden, "bu head için CI hatası zaten bildirildi");
});

test("iş akışı dosyası: en dar izin, kod indirme yok, pull_request_target yok, tek curl, gizli değer yazdırılmaz", () => {
  const kod = yml.split("\n").filter((s) => !s.trim().startsWith("#")).join("\n");
  assert.match(kod, /^permissions:\n {2}pull-requests: read[^\n]*\n\n/m);
  assert.ok(!/pull_request_target:|git clone|contents: write|pull-requests: write/.test(kod));
  assert.equal(kod.match(/actions\/checkout/g).length, 2, "iki checkout: birleştirme ve dal güncelleme işlerinde, ana daldan (bkz. birlestir.test.mjs, guncelle.test.mjs)");
  assert.ok(!kod.slice(0, kod.indexOf("\n  birlestir:")).includes("actions/checkout"), "tetikleyici iş kod indirmez");
  assert.equal(kod.match(/\bcurl\b/g).length, 1);
  const tetik = kod.slice(0, kod.indexOf("\n  birlestir:"));
  assert.ok(!/yoksay=|derin=|grep -E|awk /.test(tetik), "kapı kuralları bash'te yinelenmez; tek kaynak ortak.mjs");
  assert.match(tetik, /al \.github\/ubden-inceleme\/kapi\.mjs "\$ANA_DAL"/); assert.match(tetik, /al \.github\/ubden-inceleme\/ortak\.mjs "\$ANA_DAL"/);
  assert.match(tetik, /ANA_DAL: \$\{\{ github\.event\.repository\.default_branch \}\}/);
  assert.match(tetik, /node "\$d\/kapi\.mjs" "\$d" \|\| atlama /);
  assert.match(tetik, /permissions:\n {6}pull-requests: read\n {6}contents: read/);
  assert.match(kod, /cancel-in-progress: \$\{\{ !\(github\.event_name == 'workflow_run' && github\.event\.workflow_run\.event == 'push' && /, "PR olaylarında bekleyen koşu iptal edilir; yalnız ana dal CI sonuçları sıraya girer");
  assert.match(kod, /types: \[opened, ready_for_review, synchronize, reopened\]/);
  assert.match(kod, /author_association == 'OWNER'/);
  assert.match(kod, /\{repo: \$repo, pr: \$pr, head: \$head, olay: \$olay, seviye: \$seviye\}/);
  assert.ok(!/echo[^\n]*\$WEBHOOK\b|echo[^\n]*WEBHOOK_TOKEN/.test(kod));
  assert.ok(!/\$\{\{\s*github\.event\.(comment\.body|pull_request\.title|pull_request\.body)[^}]*\}\}/.test(kod.replace(/startsWith\(github\.event\.comment\.body, '\/incele'\)/g, "")), "güvenilmeyen metin kabuğa gömülmez");
});
