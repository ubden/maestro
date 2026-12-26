// Sınama verisi: ağsız, sabit bir PR (ubden/ornek#12). Değerler uydurmadır.
import { BOT, DURUM_IMI, durumKodla } from "../ortak.mjs";

/** Sınama PR'larının yazarı. `ekipli()` onu `birlestir.yazarlar` listesine koyar; liste yoksa hiçbir PR kendiliğinden birleşmez. */
export const YAZAR = "gelistirici";
export function ekipli(yml, yazarlar = [YAZAR]) {
  const satir = `  yazarlar: [${yazarlar.map((y) => JSON.stringify(y)).join(", ")}]\n`;
  const metin = String(yml ?? "").replace(/^birlestir: *\{(.*)\} *$/m, (_, ic) => `birlestir:\n${ic.split(",").filter((p) => p.trim()).map((p) => `  ${p.trim()}\n`).join("")}`);
  return /^birlestir:/m.test(metin) ? metin.replace(/^birlestir:[^\n]*\n?/m, (b) => `${b.replace(/\n?$/, "\n")}${satir}`) : `${metin}${metin && !metin.endsWith("\n") ? "\n" : ""}birlestir:\n${satir}`;
}

export const HEAD1 = "a".repeat(40);
export const HEAD2 = "b".repeat(40);
export const TARIH = new Date("2026-12-09T14:40:00Z"); // İstanbul 17:40

const yamaDeploy = [
  "@@ -38,6 +38,9 @@ rollback() {",
  "   echo \"geri alınıyor\"",
  "   docker compose pull",
  "+  TAG=$(cat .last-tag)",
  "+  docker compose up -d",
  "+  curl -fsS http://localhost:3100/health",
  "   echo bitti",
  " }",
  " ",
].join("\n");

const yamaApi = [
  "@@ -1,4 +1,6 @@",
  " import { db } from './db';",
  "+import { z } from 'zod';",
  " export async function kaydet(girdi) {",
  "-  return db.insert(girdi);",
  "+  const veri = z.object({ ad: z.string() }).parse(girdi);",
  "+  return db.insert(veri);",
  " }",
].join("\n");

export function dosya(filename, patch, ek = {}) {
  const satirlar = String(patch ?? "").split("\n");
  const additions = satirlar.filter((s) => s.startsWith("+")).length, deletions = satirlar.filter((s) => s.startsWith("-")).length;
  return { filename, status: "modified", additions, deletions, changes: additions + deletions, patch, ...ek };
}

export function hamVeri(ustune = {}) {
  return {
    repo: "ubden/ornek",
    pr: {
      number: 12, title: "Dağıtımda geri alma ve girdi doğrulama", body: "Geri alma yolu eklendi.\n<!-- gizli not -->\nGörev: GRV-7", state: "open", merged: false, draft: false, mergeable: true, mergeable_state: "clean",
      html_url: "https://github.com/ubden/ornek/pull/12", user: { login: YAZAR }, labels: [{ name: "backend" }],
      additions: 320, deletions: 12, changed_files: 5,
      base: { ref: "main", sha: "c".repeat(40), repo: { full_name: "ubden/ornek", default_branch: "main", private: true } },
      head: { ref: "feat/geri-alma", sha: HEAD1, repo: { full_name: "ubden/ornek" } },
    },
    dosyalar: [
      dosya("deploy/deploy.sh", yamaDeploy),
      dosya("pnpm-lock.yaml", "@@ -1,2 +1,300 @@\n+kilit", { additions: 300, changes: 300 }),
      dosya("src/api/kaydet.ts", yamaApi),
      dosya("src/api/__snapshots__/kaydet.test.ts.snap", "@@ -1 +1 @@\n-a\n+b"),
      { filename: "public/logo.png", status: "added", additions: 0, deletions: 0, changes: 0 },
    ],
    yorumlar: [],
    satirYorumlari: [],
    karsilastirma: null,
    kontroller: [
      { id: 501, name: "build", status: "completed", conclusion: "success", app: { slug: "github-actions" } },
      { id: 502, name: "test", status: "completed", conclusion: "success", app: { slug: "github-actions" } },
      { id: 503, name: "ubden-inceleme", status: "in_progress", conclusion: null, app: { slug: "github-actions" } },
    ],
    gunlukler: {},
    incelemeler: [],
    durumlar: [],
    ayar: { reviewMd: "# İnceleme kuralları\nGeri alma yolu her dağıtım değişikliğinde sınanır.\n", incelemeYml: null },
    ...ustune,
  };
}

export function durumYorumu(durum, id = 9001, yazar = BOT) {
  return { id, user: { login: yazar }, html_url: `https://github.com/ubden/ornek/pull/12#issuecomment-${id}`, body: `${DURUM_IMI}\ngörünür satır\n${durumKodla(durum)}` };
}

export const ACIK_B1 = { kimlik: "B1", onem: "engelleyici", kategori: "Dağıtım", yer: "deploy/deploy.sh:41", baslik: "Geri alma eski etiketi okumuyor", yorumId: 7001 };
export const ACIK_B2 = { kimlik: "B2", onem: "duzeltilmeli", kategori: "Test", yer: "src/api/kaydet.ts:5", baslik: "Geçersiz girdi testi yok", yorumId: 7002 };

export function tur1Durumu(ek = {}) {
  return { v: 1, lastReviewedSha: HEAD1, round: 1, lastKarar: "degisiklik", lastReviewUrl: "https://github.com/ubden/ornek/pull/12#pullrequestreview-1", open: [ACIK_B1, ACIK_B2], closed: [], ciReported: [], history: ["09.12.2026 15:02 · tur 1 · ⛔ Değişiklik istendi · 2 bulgu"], ...ek };
}

export function sonuc(ustune = {}) {
  return {
    head: HEAD1, karar: "degisiklik", guven: 2, guven_gerekcesi: "Geri alma yolu yeni imaj etiketini kullanmıyor.", gorev: "GRV-7",
    ozet: "PR dağıtım betiğine geri alma adımı ve API'ye girdi doğrulaması ekliyor. Geri alma yolu okunan etiketi kullanmadığı için hedefi karşılamıyor.",
    dosyalar: [{ yol: "deploy/deploy.sh", degisiklik: "Sağlık denetimi ve geri alma adımı." }, { yol: "src/api/kaydet.ts", degisiklik: "zod ile girdi doğrulama | şema." }],
    akis: "flowchart LR\n  A[deploy.sh] --> B{sağlık}\n  B -- hayır --> C[geri al]",
    bulgular: [
      { kimlik: "B2", onem: "duzeltilmeli", kategori: "Test", yer: "src/api/kaydet.ts:5", baslik: "Geçersiz girdi testi yok", govde: "Yeni doğrulama için hata yolu sınanmıyor.", duzeltme_istemi: "kaydet için geçersiz girdide ZodError beklenen bir test ekle; başka dosyaya dokunma." },
      { kimlik: "B1", onem: "engelleyici", kategori: "Dağıtım", yer: "deploy/deploy.sh:40-41", baslik: "Geri alma eski etiketi okumuyor", govde: "TAG okunuyor ama `docker compose up` ona geçirilmiyor; geri alma aynı bozuk imajı yeniden başlatır. @ekip bilgisine.", oneri: "  TAG=$(cat .last-tag)\n  IMAGE_TAG=\"$TAG\" docker compose up -d", duzeltme_istemi: "rollback() içinde okunan TAG değerini IMAGE_TAG olarak compose'a geçir. Kabul: bozuk imajla deploy.sh çalışınca önceki etiket ayağa kalkar. Başka dosyaya dokunma." },
      { onem: "not", kategori: "Bakım", yer: "src/api/kaydet.ts:2", baslik: "Şema modül düzeyine alınabilir", govde: "Her çağrıda yeniden kuruluyor." },
      { onem: "duzeltilmeli", kategori: "Doğruluk", yer: "src/api/kaydet.ts:400", baslik: "Diff dışındaki çağıran", govde: "Çağıran taraf ZodError yakalamıyor." , duzeltme_istemi: "kaydet çağıranında ZodError için 400 yanıtı döndür; kabul: geçersiz girdi 400." },
    ],
    kontroller: ["Geri alma yolu deploy.sh:38-46 okunarak doğrulandı.", "Compose dosyası değişmedi."],
    kapananlar: [],
    ...ustune,
  };
}
