#!/usr/bin/env node
// İş akışının modelsiz kapısı: "bu olay için inceleme tetiklensin mi, ön seviye ne?" Ağ yok, bağımlılık yok.
// Kurallar ortak.mjs'ten gelir (pr-paket.mjs ile AYNI kaynak): yoksayma, risk (derin) yolları, atlama nedenleri.
// İş akışı bu dosyayı ve ortak.mjs'i ANA DALDAN API ile alır; PR'ın kodu indirilmez, çalıştırılmaz.
//
//   node kapi.mjs <dizin>     dizin: pr.json, files.json, comments.json, [REVIEW.md], [inceleme.yml] (ayar taban daldan)
//   ortam: OLAY (acildi|hazir|yeni-commit|yeniden-acildi|istek|ci), CI_SHA, GITHUB_OUTPUT, GITHUB_STEP_SUMMARY
// GITHUB_OUTPUT'a ya `atla=1` ya da `head=…` + `seviye=…` yazar. Çıkış 0; hata ≠ 0 (iş akışı o zaman ATLAMAZ, tetikler).
import { appendFileSync, existsSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { pathToFileURL } from "node:url";
import { BOT, atlaNedeni, atlamaNedeni, ayarKur, bosDurum, durumCoz, durumYorumuBul, seviyeSec } from "./ortak.mjs";

/** Saf karar. → { atla: neden } ya da { head, seviye, tur } */
export function kapiKarari({ pr, dosyalar, yorumlar, reviewMd = null, incelemeYml = null, olay = null, ciSha = "" }) {
  const head = pr.head.sha;
  const ayar = ayarKur({ reviewMd, incelemeYml });
  const durum = durumCoz(durumYorumuBul((yorumlar ?? []).filter((c) => c.user?.login === BOT))?.body) ?? bosDurum();
  const incelenen = (dosyalar ?? []).filter((d) => !atlamaNedeni(d, ayar));
  if (pr.user?.login === "dependabot[bot]") return { atla: "dependabot PR'ı" };
  if (olay === "ci") {
    if (ciSha !== head) return { atla: "CI hatası eski bir commit'e ait" };
    if ((durum.ciReported ?? []).includes(head)) return { atla: "bu head için CI hatası zaten bildirildi" };
  }
  const neden = atlaNedeni({ pr, durum, olay, incelenen: incelenen.length, ciKirmizi: olay === "ci", turSiniri: ayar.sinir.tur });
  if (neden) return { atla: neden };
  const etiketler = (pr.labels ?? []).map((l) => l.name);
  return { head, seviye: seviyeSec({ dosyalar: incelenen, etiketler, ayar }), tur: durum.round ?? 0, turSiniri: ayar.sinir.tur };
}

if (import.meta.url === pathToFileURL(process.argv[1] ?? "").href) {
  const d = process.argv[2];
  if (!d) { console.error("kullanım: node kapi.mjs <dizin>"); process.exit(2); }
  const json = (ad) => JSON.parse(readFileSync(join(d, ad), "utf8"));
  const metin = (ad) => (existsSync(join(d, ad)) ? readFileSync(join(d, ad), "utf8") : null);
  const yaz = (dosya, satirlar) => { if (dosya) appendFileSync(dosya, `${satirlar.join("\n")}\n`); };
  const pr = json("pr.json");
  const k = kapiKarari({ pr, dosyalar: json("files.json").flat(), yorumlar: json("comments.json").flat(), reviewMd: metin("REVIEW.md"), incelemeYml: metin("inceleme.yml"), olay: process.env.OLAY || null, ciSha: process.env.CI_SHA ?? "" });
  if (k.atla) {
    console.log(`::notice::Atlandı: ${k.atla}`);
    yaz(process.env.GITHUB_STEP_SUMMARY, ["### ubden-inceleme: atlandı", k.atla]);
    yaz(process.env.GITHUB_OUTPUT, ["atla=1"]);
  } else {
    yaz(process.env.GITHUB_STEP_SUMMARY, [`PR #${pr.number} · ${process.env.OLAY ?? "-"} · ${k.seviye} · ${k.head.slice(0, 7)} · önceki tur ${k.tur}/${k.turSiniri}`]);
    yaz(process.env.GITHUB_OUTPUT, [`head=${k.head}`, `seviye=${k.seviye}`]);
  }
}
