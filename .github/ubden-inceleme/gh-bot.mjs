#!/usr/bin/env node
// GitHub API, ubden-codepilot[bot] olarak (GitHub App kurulum belirteci). Bağımlılık yok, yalnız fetch.
// Ortam: CODEPILOT_APP_ID, CODEPILOT_PRIVATE_KEY (PEM; "\n" kaçışlı ya da base64 olabilir), CODEPILOT_INSTALLATION_ID
// (isteğe bağlı; yoksa deponun kurulumu JWT ile bulunur).
// Belirteç tek depoya ve en dar izinlere indirilir; hiçbir yerde yazdırılmaz.
//
//   node gh-bot.mjs kimlik <owner/repo>     # belirteci ve yazma korumasını sınar (yazmaz)
import { createSign } from "node:crypto";
import { pathToFileURL } from "node:url";
import { BOT } from "./ortak.mjs";

export { BOT };
export const API = "https://api.github.com";
export const OKUMA_IZNI = { pull_requests: "read", contents: "read", checks: "read", actions: "read", statuses: "read" };
export const YAZMA_IZNI = { pull_requests: "write", contents: "read", checks: "read", actions: "read", statuses: "read" };
/** Yalnız birleştirme çağrısı için: ayrı, önbelleğe alınmayan, iş bitince iptal edilen belirteç. */
export const BIRLESTIRME_IZNI = { pull_requests: "write", contents: "write" };
/** Yalnız dal güncelleme çağrısı için (PUT update-branch: PR dalına ana daldan merge commit'i); birleştirme belirteci gibi ayrı ve iptal edilen. */
export const GUNCELLEME_IZNI = { pull_requests: "write", contents: "write" };

/** Birleştirmeden sonra silinebilecek dal: yalnız ekip/ altı, güvenli karakterler; "..", "//" ve sondaki "/" yok. */
export const silinebilirDal = (dal) => typeof dal === "string" && /^ekip\/[\w./-]+$/.test(dal) && !dal.includes("..") && !dal.includes("//") && !dal.endsWith("/");

export class BotHatasi extends Error {
  constructor(kod, mesaj, durum = 0) { super(`${kod}: ${gizle(mesaj)}`); this.kod = kod; this.durum = durum; }
}

/** Belirteç ve JWT biçimindeki her şeyi metinden siler (hata iletileri için). */
export function gizle(metin) {
  return String(metin ?? "")
    .replace(/\bgh[opsur]_[A-Za-z0-9_]{10,}/g, "[gizli]")
    .replace(/\bgithub_pat_[A-Za-z0-9_]{10,}/g, "[gizli]")
    .replace(/\beyJ[\w-]{8,}\.[\w-]{8,}\.[\w-]{8,}/g, "[gizli]")
    .replace(/-----BEGIN[\s\S]*?-----END[^-]*-----/g, "[gizli]");
}

export function pemDuzelt(ham) {
  let s = String(ham ?? "").trim().replace(/^["']|["']$/g, "");
  if (s && !s.includes("-----BEGIN")) { try { const c = Buffer.from(s, "base64").toString("utf8"); if (c.includes("-----BEGIN")) s = c; } catch { /* base64 değil */ } }
  return s.replace(/\\n/g, "\n").replace(/\r/g, "").trim();
}

export function appJwt(appId, pem, simdi = Math.floor(Date.now() / 1000)) {
  const b64 = (o) => Buffer.from(JSON.stringify(o)).toString("base64url");
  const imzasiz = `${b64({ alg: "RS256", typ: "JWT" })}.${b64({ iat: simdi - 60, exp: simdi + 540, iss: String(appId) })}`;
  return `${imzasiz}.${createSign("RSA-SHA256").update(imzasiz).sign(pem).toString("base64url")}`;
}

export function ortamOku(env = process.env) {
  const appId = env.CODEPILOT_APP_ID, kurulum = env.CODEPILOT_INSTALLATION_ID, pem = pemDuzelt(env.CODEPILOT_PRIVATE_KEY);
  const eksik = [!appId && "CODEPILOT_APP_ID", !pem.includes("PRIVATE KEY") && "CODEPILOT_PRIVATE_KEY"].filter(Boolean);
  if (eksik.length) throw new BotHatasi("KIMLIK HATASI", `ortam değişkeni eksik: ${eksik.join(", ")}`);
  return { appId, kurulum, pem };
}

const onbellek = new Map(); // "kurulum|depo|izinler" → { token, bitis }

/**
 * Tek depoya bağlı istemci. yazma=false ise GET dışındaki her çağrı reddedilir.
 * İlk yazmadan önce koruma: belirteç kurulum belirteci mi, hedef depo kurulumda mı, uygulama gerçekten bot mu.
 */
export function istemci(depo, { yazma = false, env = process.env, fetchImpl = globalThis.fetch, simdi = () => Date.now() } = {}) {
  if (!/^[\w.-]+\/[\w.-]+$/.test(depo)) throw new BotHatasi("KULLANIM", `depo "sahip/ad" biçiminde olmalı: ${depo}`);
  const izinler = { ...(yazma ? YAZMA_IZNI : OKUMA_IZNI), ...(yazma && env.CODEPILOT_ISSUES_WRITE === "1" ? { issues: "write" } : {}) };
  const ortakBaslik = { Accept: "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "ubden-codepilot" };
  let korumaTamam = false;

  async function cagri(url, { method = "GET", yetki, body, accept, ham = false }) {
    let r;
    try {
      r = await fetchImpl(url, { method, headers: { ...ortakBaslik, ...(accept ? { Accept: accept } : {}), Authorization: `Bearer ${yetki}`, ...(body !== undefined ? { "Content-Type": "application/json" } : {}) }, body: body !== undefined ? JSON.stringify(body) : undefined });
    } catch (e) { throw new BotHatasi("AG HATASI", `${method} ${yolGoster(url)}: ${e.message}`); }
    const metin = await r.text();
    if (!r.ok) {
      let ileti = metin.slice(0, 300);
      try { const j = JSON.parse(metin); ileti = [j.message, ...(j.errors ?? []).map((x) => (typeof x === "string" ? x : x.message ?? x.code))].filter(Boolean).join("; "); } catch { /* düz metin */ }
      throw new BotHatasi("GITHUB HATASI", `${method} ${yolGoster(url)}: ${r.status} ${ileti}`, r.status);
    }
    if (ham) return { metin, baslik: r.headers };
    let j = {};
    try { j = metin ? JSON.parse(metin) : {}; } catch { j = { raw: metin }; }
    return { json: j, baslik: r.headers };
  }
  const yolGoster = (url) => url.replace(API, "").split("?")[0];
  const tamUrl = (yol) => (yol.startsWith("http") ? yol : `${API}/${yol.replace(/^\/+/, "")}`);

  let kurulumKimligi = null;
  async function belirtec(izinSeti = izinler, { sakla = true } = {}) {
    const { appId, kurulum, pem } = ortamOku(env);
    const jwt = () => appJwt(appId, pem, Math.floor(simdi() / 1000));
    kurulumKimligi ??= kurulum || (await cagri(`${API}/repos/${depo}/installation`, { yetki: jwt() })).json.id;
    const anahtar = `${kurulumKimligi}|${depo.toLowerCase()}|${JSON.stringify(izinSeti)}`;
    const kayit = sakla ? onbellek.get(anahtar) : null;
    if (kayit && kayit.bitis - simdi() > 5 * 60_000) return kayit.token;
    const { json } = await cagri(`${API}/app/installations/${kurulumKimligi}/access_tokens`, { method: "POST", yetki: jwt(), body: { repositories: [depo.split("/")[1]], permissions: izinSeti } });
    if (!String(json.token ?? "").startsWith("ghs_")) throw new BotHatasi("KIMLIK HATASI", "kurulum belirteci alınamadı");
    if (sakla) onbellek.set(anahtar, { token: json.token, bitis: Date.parse(json.expires_at) || simdi() + 55 * 60_000 });
    return json.token;
  }

  /**
   * Korumalı birleştirme: bu istemcide PR'ı birleştirebilen TEK yol. Koşulları çağıran (pr-yayinla.mjs,
   * birlestirmeKarari) denetler; burada yalnız kimlik koruması, sabit uçlar ve sha kilidi vardır
   * (head ilerlediyse GitHub 409 döner). contents:write taşıyan belirteç yalnız bu çağrı için alınır,
   * önbelleğe girmez ve iş bitince iptal edilir.
   */
  async function birlestir({ pr, sha, baslik, silinecekDal = null }) {
    if (!yazma) throw new BotHatasi("SALT OKUNUR", "birleştirme reddedildi (istemci yazma kipinde değil)");
    if (!Number.isInteger(pr) || pr < 1 || !/^[0-9a-f]{40}$/.test(String(sha)) || !String(baslik ?? "").trim()) throw new BotHatasi("YASAK", "birleştirme için PR numarası, 40 haneli head SHA ve başlık zorunlu");
    if (silinecekDal != null && !silinebilirDal(silinecekDal)) throw new BotHatasi("YASAK", "yalnız ekip/ ile başlayan dal silinebilir");
    await koruma();
    const yetki = await belirtec(BIRLESTIRME_IZNI, { sakla: false });
    const R = `${API}/repos/${depo}`;
    try {
      const { json } = await cagri(`${R}/pulls/${pr}/merge`, { method: "PUT", yetki, body: { merge_method: "squash", sha, commit_title: baslik } });
      if (!json.merged) throw new BotHatasi("GITHUB HATASI", `birleştirme gerçekleşmedi: ${json.message ?? "bilinmeyen neden"}`);
      let dalSilindi = false, dalHatasi = null;
      if (silinecekDal) {
        try { await cagri(`${R}/git/refs/heads/${silinecekDal.split("/").map(encodeURIComponent).join("/")}`, { method: "DELETE", yetki }); dalSilindi = true; }
        catch (e) { dalHatasi = e.message; }
      }
      return { sha: json.sha, dalSilindi, dalHatasi };
    } finally {
      await cagri(`${API}/installation/token`, { method: "DELETE", yetki }).catch(() => {}); // belirteci hemen iptal et
    }
  }

  /**
   * Korumalı dal güncelleme: PR dalını ana dalla günceller (GitHub merge commit'i yazar). Bu istemcide update-branch'in TEK yolu;
   * koşulları çağıran (pr-yayinla.mjs --dal-guncelle, guncellemeKarari) denetler. expected_head_sha kilidi: arada commit geldiyse
   * GitHub 422 döner, ajanın commit'i ezilmez. contents:write taşıyan belirteç yalnız bu çağrı için alınır ve iş bitince iptal edilir.
   */
  async function dalGuncelle({ pr, sha }) {
    if (!yazma) throw new BotHatasi("SALT OKUNUR", "dal güncelleme reddedildi (istemci yazma kipinde değil)");
    if (!Number.isInteger(pr) || pr < 1 || !/^[0-9a-f]{40}$/.test(String(sha))) throw new BotHatasi("YASAK", "dal güncelleme için PR numarası ve 40 haneli head SHA zorunlu");
    await koruma();
    const yetki = await belirtec(GUNCELLEME_IZNI, { sakla: false });
    try {
      const { json } = await cagri(`${API}/repos/${depo}/pulls/${pr}/update-branch`, { method: "PUT", yetki, body: { expected_head_sha: sha } });
      return { ileti: json.message ?? null };
    } finally {
      await cagri(`${API}/installation/token`, { method: "DELETE", yetki }).catch(() => {}); // belirteci hemen iptal et
    }
  }

  /** Yazmadan önce: uygulama bot mu, belirteç kurulum belirteci mi, hedef depo erişim listesinde mi. */
  async function koruma() {
    if (korumaTamam) return { kimlik: BOT, depo };
    const { appId, pem } = ortamOku(env);
    const { json: app } = await cagri(`${API}/app`, { yetki: appJwt(appId, pem, Math.floor(simdi() / 1000)) });
    if (`${app.slug}[bot]` !== BOT) throw new BotHatasi("KIMLIK HATASI", `uygulama ${app.slug}[bot], beklenen ${BOT}`);
    const depolar = await sayfala("installation/repositories", "repositories"); // kişisel belirteç burada 403 alır
    if (!depolar.some((d) => String(d.full_name).toLowerCase() === depo.toLowerCase())) throw new BotHatasi("KIMLIK HATASI", `${depo} bu kurulumun erişim listesinde yok; yazma reddedildi`);
    korumaTamam = true;
    return { kimlik: BOT, depo };
  }

  async function get(yol, { accept, ham = false } = {}) {
    const r = await cagri(tamUrl(yol), { yetki: await belirtec(), accept, ham });
    return ham ? r.metin : r.json;
  }

  /** Link başlığıyla sayfalama. anahtar verilirse yanıt nesnesinin o alanı toplanır (check_runs, repositories). */
  async function sayfala(yol, anahtar = null, enCok = 30) {
    let url = tamUrl(yol);
    url += `${url.includes("?") ? "&" : "?"}per_page=100`;
    const hepsi = [];
    for (let i = 0; url && i < enCok; i++) {
      const { json, baslik } = await cagri(url, { yetki: await belirtec() });
      hepsi.push(...(anahtar ? json[anahtar] ?? [] : json));
      url = (baslik.get("link") ?? "").match(/<([^>]+)>;\s*rel="next"/)?.[1] ?? null;
    }
    return hepsi;
  }

  /** Yazma. Yanıttaki yazar bot değilse (yorum, review) KIMLIK HATASI. */
  async function yaz(method, yol, body) {
    if (!yazma) throw new BotHatasi("SALT OKUNUR", `${method} ${yol} reddedildi (istemci yazma kipinde değil)`);
    if (!yolIzinli(method, yol, depo)) throw new BotHatasi("YASAK", `${method} ${yol} bu betiğin izinli yazma uçlarında değil`);
    await koruma();
    const { json } = await cagri(tamUrl(yol), { method, yetki: await belirtec(), body });
    const yazar = json?.user?.login;
    if (yazar && yazar !== BOT) throw new BotHatasi("KIMLIK HATASI", `${yazar} olarak yazıldı, beklenen ${BOT}`);
    return json;
  }

  async function graphql(query, variables = {}) {
    const degisim = /^\s*mutation\b/.test(query);
    if (degisim) {
      if (!yazma) throw new BotHatasi("SALT OKUNUR", "GraphQL mutation reddedildi");
      if (!/^\s*mutation\s*(\([^)]*\))?\s*\{\s*resolveReviewThread\b/.test(query)) throw new BotHatasi("YASAK", "yalnız resolveReviewThread mutation'ına izin var");
      await koruma();
    }
    const { json } = await cagri(`${API}/graphql`, { method: "POST", yetki: await belirtec(), body: { query, variables } });
    if (json.errors?.length) throw new BotHatasi("GITHUB HATASI", `graphql: ${json.errors.map((e) => e.message).join("; ")}`);
    return json.data;
  }

  return { depo, yazma, get, sayfala, yaz, graphql, koruma, birlestir, dalGuncelle };
}

/**
 * İzinli yazma uçları (kapalı liste): review oluşturma, satır yorumuna yanıt, PR yorumu oluşturma/düzenleme.
 * Birleştirme ve update-branch bu listede YOKTUR: yalnız istemcinin korumalı `birlestir()` (squash, sha kilitli) ve
 * `dalGuncelle()` (expected_head_sha kilitli) yollarından yapılır. Auto-merge, ready, push, review geri çekme, CI yeniden
 * başlatma hiçbir yoldan yapılamaz.
 */
export function yolIzinli(method, yol, depo) {
  const y = yol.replace(/^\/+/, "").split(/[?#]/)[0];
  const d = `repos/${depo.replace(/[.]/g, "\\.")}`;
  return [
    ["POST", `${d}/pulls/\\d+/reviews`],
    ["POST", `${d}/pulls/\\d+/comments/\\d+/replies`],
    ["POST", `${d}/issues/\\d+/comments`],
    ["PATCH", `${d}/issues/comments/\\d+`],
  ].some(([m, re]) => m === method.toUpperCase() && new RegExp(`^${re}$`, "i").test(y));
}

if (import.meta.url === pathToFileURL(process.argv[1] ?? "").href) {
  const [komut, depo] = process.argv.slice(2);
  if (komut !== "kimlik" || !depo) { console.error("kullanım: node gh-bot.mjs kimlik <owner/repo>"); process.exit(2); }
  try {
    const sonuc = await istemci(depo, { yazma: true }).koruma();
    console.log(JSON.stringify({ ...sonuc, yazma: "izinli" }));
  } catch (e) { console.error(gizle(e.message)); process.exit(1); }
}
