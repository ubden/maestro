import test from "node:test";
import assert from "node:assert/strict";
import { createPublicKey, createVerify, generateKeyPairSync } from "node:crypto";
import { BOT, OKUMA_IZNI, YAZMA_IZNI, appJwt, gizle, istemci, pemDuzelt, yolIzinli } from "../gh-bot.mjs";

const { privateKey } = generateKeyPairSync("rsa", { modulusLength: 2048 });
const PEM = privateKey.export({ type: "pkcs8", format: "pem" });
const TOKEN = "ghs_" + "x".repeat(36);

/** Sahte GitHub: çağrıları kaydeder, uçlara göre yanıt verir. */
function sahte({ slug = "ubden-codepilot", depolar = ["ubden/ornek"], yazar = BOT } = {}) {
  const cagrilar = [];
  const fetchImpl = async (url, init) => {
    const yol = url.replace("https://api.github.com", "");
    cagrilar.push({ method: init.method, yol, yetki: init.headers.Authorization, govde: init.body ? JSON.parse(init.body) : null });
    const yanit = (j, durum = 200) => ({ ok: durum < 400, status: durum, headers: new Map(), text: async () => JSON.stringify(j) });
    if (yol.includes("/access_tokens")) return yanit({ token: TOKEN, expires_at: new Date(Date.now() + 3600_000).toISOString() }, 201);
    if (yol === "/app") return yanit({ slug });
    if (yol.startsWith("/installation/repositories")) return yanit({ repositories: depolar.map((full_name) => ({ full_name })) });
    if (init.method === "GET") return yanit({ tamam: true });
    return yanit({ id: 1, user: { login: yazar } }, 201);
  };
  return { cagrilar, fetchImpl };
}
const env = (kurulum) => ({ CODEPILOT_APP_ID: "12345", CODEPILOT_PRIVATE_KEY: PEM.replace(/\n/g, "\\n"), CODEPILOT_INSTALLATION_ID: String(kurulum) });

test("JWT: RS256 imzası doğrulanır, iss ve süre doğru", () => {
  const jwt = appJwt("12345", PEM, 1_800_000_000);
  const [b, g, imza] = jwt.split(".");
  assert.deepEqual(JSON.parse(Buffer.from(g, "base64url")), { iat: 1_799_999_940, exp: 1_800_000_540, iss: "12345" });
  assert.ok(createVerify("RSA-SHA256").update(`${b}.${g}`).verify(createPublicKey(PEM), Buffer.from(imza, "base64url")));
  assert.equal(pemDuzelt(PEM.replace(/\n/g, "\\n")), PEM.trim());
  assert.equal(pemDuzelt(Buffer.from(PEM).toString("base64")), PEM.trim());
});

test("belirteç: tek depoya ve dar izinlere indirilir, bellekte saklanır", async () => {
  const s = sahte();
  const api = istemci("ubden/ornek", { env: env(101), fetchImpl: s.fetchImpl });
  await api.get("repos/ubden/ornek/pulls/12"); await api.get("repos/ubden/ornek/pulls/12/files");
  const belirtecIstekleri = s.cagrilar.filter((c) => c.yol.includes("/access_tokens"));
  assert.equal(belirtecIstekleri.length, 1, "ikinci çağrı önbellekten");
  assert.equal(belirtecIstekleri[0].yol, "/app/installations/101/access_tokens");
  assert.deepEqual(belirtecIstekleri[0].govde, { repositories: ["ornek"], permissions: OKUMA_IZNI });
  assert.ok(Object.values(OKUMA_IZNI).every((v) => v === "read"));
  assert.deepEqual(YAZMA_IZNI, { pull_requests: "write", contents: "read", checks: "read", actions: "read", statuses: "read" }, "inceleme belirteci contents:write taşımaz");
  assert.equal(s.cagrilar.at(-1).yetki, `Bearer ${TOKEN}`);
});

test("salt okunur istemci hiçbir şey yazmaz", async () => {
  const s = sahte();
  const api = istemci("ubden/ornek", { env: env(102), fetchImpl: s.fetchImpl });
  await assert.rejects(api.yaz("POST", "repos/ubden/ornek/issues/12/comments", { body: "x" }), /SALT OKUNUR/);
  await assert.rejects(api.graphql("mutation($id:ID!){resolveReviewThread(input:{threadId:$id}){thread{isResolved}}}"), /SALT OKUNUR/);
  assert.equal(s.cagrilar.length, 0);
});

test("yazma koruması: depo kurulumda yoksa ya da uygulama bot değilse yazmaz", async () => {
  const yok = sahte({ depolar: ["ubden/baska"] });
  await assert.rejects(istemci("ubden/ornek", { yazma: true, env: env(103), fetchImpl: yok.fetchImpl }).yaz("POST", "repos/ubden/ornek/issues/12/comments", { body: "x" }), /KIMLIK HATASI: ubden\/ornek bu kurulumun erişim listesinde yok/);
  assert.ok(!yok.cagrilar.some((c) => c.method === "POST" && c.yol.includes("/issues/")), "hedefe POST gitmedi");
  const baska = sahte({ slug: "baska-uygulama" });
  await assert.rejects(istemci("ubden/ornek", { yazma: true, env: env(104), fetchImpl: baska.fetchImpl }).yaz("POST", "repos/ubden/ornek/issues/12/comments", { body: "x" }), /KIMLIK HATASI: uygulama baska-uygulama\[bot\]/);
  const yanlisYazar = sahte({ yazar: "ubden" });
  await assert.rejects(istemci("ubden/ornek", { yazma: true, env: env(105), fetchImpl: yanlisYazar.fetchImpl }).yaz("POST", "repos/ubden/ornek/issues/12/comments", { body: "x" }), /KIMLIK HATASI: ubden olarak yazıldı/);
  await assert.rejects(istemci("ubden/ornek", { yazma: true, env: {}, fetchImpl: sahte().fetchImpl }).yaz("POST", "repos/ubden/ornek/issues/12/comments", { body: "x" }), /KIMLIK HATASI: ortam değişkeni eksik: CODEPILOT_APP_ID, CODEPILOT_PRIVATE_KEY$/);
});

test("yazma koruması geçince yazar; koruma bir kez çalışır", async () => {
  const s = sahte();
  const api = istemci("ubden/ornek", { yazma: true, env: env(106), fetchImpl: s.fetchImpl });
  await api.yaz("POST", "repos/ubden/ornek/issues/12/comments", { body: "a" });
  await api.yaz("PATCH", "repos/ubden/ornek/issues/comments/9", { body: "b" });
  assert.equal(s.cagrilar.filter((c) => c.yol === "/app").length, 1);
  assert.deepEqual(s.cagrilar.find((c) => c.yol.includes("/access_tokens")).govde.permissions, YAZMA_IZNI);
});

test("yasak uçlar: birleştirme, ready, push, CI yeniden başlatma, başka depo kapalı listede yok", async () => {
  const izinli = [["POST", "repos/ubden/ornek/pulls/12/reviews"], ["POST", "repos/ubden/ornek/pulls/12/comments/7/replies"], ["POST", "repos/ubden/ornek/issues/12/comments"], ["PATCH", "repos/ubden/ornek/issues/comments/9"]];
  for (const [m, y] of izinli) assert.ok(yolIzinli(m, y, "ubden/ornek"), y);
  const yasak = [["PUT", "repos/ubden/ornek/pulls/12/merge"], ["PUT", "repos/ubden/ornek/pulls/12/update-branch"], ["PATCH", "repos/ubden/ornek/pulls/12"], ["POST", "repos/ubden/ornek/actions/runs/5/rerun"],
    ["POST", "repos/ubden/ornek/check-suites/5/rerequest"], ["POST", "repos/ubden/ornek/git/refs"], ["PUT", "repos/ubden/ornek/contents/a.txt"], ["DELETE", "repos/ubden/ornek/issues/comments/9"],
    ["PUT", "repos/ubden/ornek/pulls/12/reviews/3/dismissals"], ["POST", "repos/ubden/baska/issues/12/comments"], ["POST", "repos/ubden/ornek/merges"], ["POST", "repos/ubden/ornek/dispatches"]];
  for (const [m, y] of yasak) assert.ok(!yolIzinli(m, y, "ubden/ornek"), `${m} ${y}`);
  const s = sahte();
  const api = istemci("ubden/ornek", { yazma: true, env: env(107), fetchImpl: s.fetchImpl });
  await assert.rejects(api.yaz("PUT", "repos/ubden/ornek/pulls/12/merge", {}), /YASAK/);
  await assert.rejects(api.graphql("mutation($id:ID!){enablePullRequestAutoMerge(input:{pullRequestId:$id}){clientMutationId}}"), /YASAK: yalnız resolveReviewThread/);
  await assert.rejects(api.graphql("mutation($id:ID!){markPullRequestReadyForReview(input:{pullRequestId:$id}){clientMutationId}}"), /YASAK/);
  assert.equal(s.cagrilar.length, 0, "yasak çağrı ağa çıkmaz");
});

test("gizlilik: hata iletilerinde belirteç, JWT ve anahtar görünmez", async () => {
  assert.equal(gizle(`a ${TOKEN} b`), "a [gizli] b");
  assert.ok(!gizle(`x ${appJwt("1", PEM)} y`).includes("eyJ"));
  assert.ok(!gizle(PEM).includes("MII"));
  const fetchImpl = async (url, init) => ({ ok: false, status: 401, headers: new Map(), text: async () => JSON.stringify({ message: `Bad credentials ${init.headers.Authorization}` }) });
  await assert.rejects(istemci("ubden/ornek", { env: env(108), fetchImpl }).get("repos/ubden/ornek/pulls/1"), (e) => { assert.match(e.message, /GITHUB HATASI: POST \/app\/installations\/108\/access_tokens: 401 Bad credentials Bearer \[gizli\]/); assert.ok(!e.message.includes("eyJ")); return true; });
});
