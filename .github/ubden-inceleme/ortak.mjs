// Ubden PR incelemesi: modelsiz, saf yardımcılar (ağ yok). pr-paket.mjs ve pr-yayinla.mjs ortak kullanır.
import { createHash } from "node:crypto";

export const BOT = "ubden-codepilot[bot]";
export const DURUM_IMI = "<!-- ubden-durum -->";
// Tur sınırı (maliyet freni): depo ayarı `sinirlar.tur`, varsayılan VARSAYILAN_SINIR.tur (3). Tavan 12: bot bulgusu ↔ düzeltme döngüsü
// yanlış ayarla da sonsuza gitmesin. `/incele` aşar.
export const TUR_TAVANI = 12;
// Ana dal ilerleyince bir koşuda dalı güncellenen PR sayısının tavanı (koşu başına PR başına en çok bir güncelleme).
export const GUNCELLEME_TAVANI = 10;
// Görev sisteminin (Engine) yazdığı commit durumu: görevin inceleme aşamaları bitmeden "pending", bitince "success".
export const ENGINE_ONAY = "ubden/engine-onay";

// ---------------------------------------------------------------- yol filtresi
export const VARSAYILAN_YOKSAY = [
  "package-lock.json", "pnpm-lock.yaml", "yarn.lock", "bun.lockb", "bun.lock", "Cargo.lock", "composer.lock",
  "Gemfile.lock", "poetry.lock", "uv.lock", "go.sum", "packages.lock.json",
  "*.snap", "**/__snapshots__/**", "*.d.ts", "dist/**", "**/dist/**", "build/**", "**/build/**",
  "**/generated/**", "*.generated.*", "*.gen.*", "**/migrations/meta/**", "**/drizzle/meta/**",
  "*.min.js", "*.min.css", "*.map",
  "*.png", "*.jpg", "*.jpeg", "*.gif", "*.webp", "*.ico", "*.svg", "*.pdf", "*.zip", "*.gz", "*.woff", "*.woff2",
  "*.ttf", "*.eot", "*.mp4", "*.mp3", "*.wasm",
];

export const VARSAYILAN_DERIN = [
  "**/migrations/**", "*.sql", "deploy/**", "**/deploy/**", ".github/workflows/**", "Dockerfile*", "**/Dockerfile*",
  "docker-compose*.yml", "**/docker-compose*.yml", "docker-compose*.yaml", "**/auth/**", "**/auth.*", "**/*-auth.*", "**/*oauth*.*", "**/*session*.*", "**/yetki/**",
  "**/security/**", "**/*permission*.*", "**/middleware/**", "infra/**", "**/terraform/**", ".env*", "**/.env*",
  ".github/ubden-inceleme/**", ".github/inceleme.yml", "REVIEW.md", // inceleme ve birleştirme kurallarının kendisi
];

// Botun hiçbir koşulda birleştirmediği yollar (etiket ve ayar açamaz): iş akışları ile bu kuralların kendisi ve sürüm güveninin kökü.
// Depo ayarı `birlestir.elle_yollar` listeyi yalnız UZATIR.
export const VARSAYILAN_ELLE = [".github/**", "surum/etiket-imzacilar", "surum/anahtarlar.go"];

export const VARSAYILAN_SINIR = { dosyaSatir: 220, toplamSatir: 1400, gunlukSatir: 80, kuralBayt: 4096, aciklama: 1500, tur: 3 };

/** gitignore benzeri glob → RegExp. Eğik çizgisiz desen her dizinde ada uyar. */
export function globRegex(desen) {
  let d = desen.trim();
  if (!d.includes("/")) d = `**/${d}`;
  let s = "";
  for (let i = 0; i < d.length; i++) {
    const c = d[i];
    if (c === "*") {
      if (d[i + 1] === "*") {
        i++;
        if (d[i + 1] === "/") { i++; s += "(?:.*/)?"; } else s += ".*";
      } else s += "[^/]*";
    } else if (c === "?") s += "[^/]";
    else if (c === "{") {
      const son = d.indexOf("}", i);
      if (son < 0) { s += "\\{"; continue; }
      s += `(?:${d.slice(i + 1, son).split(",").map((x) => x.replace(/[.+^$()|[\]\\]/g, "\\$&").replace(/\*/g, "[^/]*")).join("|")})`;
      i = son;
    } else s += c.replace(/[.+^$()|[\]\\{}]/g, "\\$&");
  }
  return new RegExp(`^${s}$`);
}

export function uyar(yol, desenler) {
  return desenler.some((d) => globRegex(d).test(yol));
}

/** `.github/inceleme.yml` için küçük ayrıştırıcı: üst düzey anahtar → liste ya da eşlem; eşlemin değeri skaler ya da liste. YAML'ın tamamı değil. */
export function ymlOku(metin) {
  const sonuc = {};
  let anahtar = null, altAnahtar = null; // altAnahtar: değeri boş bırakılmış iç anahtar ("- öğe" satırları onundur)
  const temiz = (v) => v.replace(/\s+#.*$/, "").trim().replace(/^["']|["']$/g, "");
  const listeOku = (v) => { const m = v.replace(/\s+#.*$/, "").trim().match(/^\[(.*)\]$/); return m ? m[1].split(",").map(temiz).filter(Boolean) : null; };
  for (const ham of String(metin ?? "").split(/\r?\n/)) {
    if (!ham.trim() || ham.trim().startsWith("#")) continue;
    const ust = ham.match(/^([A-Za-z_][\w-]*):\s*(.*)$/);
    if (ust) {
      anahtar = ust[1]; altAnahtar = null;
      const v = temiz(ust[2]);
      const satirIci = v.match(/^\[(.*)\]$/), esIci = v.match(/^\{(.*)\}$/);
      sonuc[anahtar] = satirIci ? satirIci[1].split(",").map(temiz).filter(Boolean)
        : esIci ? Object.fromEntries(esIci[1].split(",").map((p) => p.split(":").map(temiz)).filter((p) => p.length === 2 && p[0]))
        : v === "" ? null : v;
      continue;
    }
    if (!anahtar) continue;
    const oge = ham.match(/^\s+-\s+(.*)$/);
    if (oge && altAnahtar) { (sonuc[anahtar][altAnahtar] ||= []).push(temiz(oge[1])); continue; }
    if (oge) { (Array.isArray(sonuc[anahtar]) ? sonuc[anahtar] : (sonuc[anahtar] = [])).push(temiz(oge[1])); continue; }
    const alt = ham.match(/^\s+([A-Za-z_][\w-]*):\s*(.*)$/);
    if (alt) {
      if (sonuc[anahtar] == null || Array.isArray(sonuc[anahtar]) || typeof sonuc[anahtar] !== "object") sonuc[anahtar] = {};
      sonuc[anahtar][alt[1]] = listeOku(alt[2]) ?? temiz(alt[2]);
      altAnahtar = sonuc[anahtar][alt[1]] === "" ? alt[1] : null;
    }
  }
  return sonuc;
}

/** REVIEW.md içindeki ```yoksay bloğundan desenler. */
export function reviewMdYoksay(metin) {
  const m = String(metin ?? "").match(/```yoksay\s*\r?\n([\s\S]*?)```/);
  return m ? m[1].split(/\r?\n/).map((s) => s.trim()).filter((s) => s && !s.startsWith("#")) : [];
}

/** Ana daldaki REVIEW.md ve .github/inceleme.yml → etkin ayar. */
export function ayarKur({ reviewMd = null, incelemeYml = null } = {}) {
  const y = incelemeYml ? ymlOku(incelemeYml) : {};
  const liste = (v) => (Array.isArray(v) ? v : []);
  const sayi = (v, vars) => (Number.isFinite(Number(v)) && Number(v) > 0 ? Math.floor(Number(v)) : vars);
  const s = y.sinirlar && typeof y.sinirlar === "object" ? y.sinirlar : {};
  const engineOnay = engineOnEki(y.birlestir?.engine_onay);
  return {
    yoksay: [...VARSAYILAN_YOKSAY, ...liste(y.yoksay), ...reviewMdYoksay(reviewMd)],
    dahil: liste(y.dahil),
    derin: [...VARSAYILAN_DERIN, ...liste(y.derin_yollar)],
    // birlestir.etkin: varsayılan açık. birlestir.derin: varsayılan kapalı (derin seviyede birleştirme sahipte kalır).
    // birlestir.yazarlar: PR'ı kendiliğinden birleşebilen (ve dalı güncellenen) yazarlar. Alan yoksa ya da liste değilse HİÇ KİMSE.
    // birlestir.engine_onay: varsayılan kapalı; açıksa Engine görevine bağlı PR (başlıkta ya da dalda <ön ek>-<n>) ENGINE_ONAY durumu olmadan birleşmez.
    // birlestir.engine_onay_zorunlu: uygulama botunun açtığı PR'da görev numarası şart (yazılmayarak onay atlatılamasın). Alan yoksa engine_onay ile açılır.
    // birlestir.elle_yollar: VARSAYILAN_ELLE'ye eklenir; bu yollara dokunan PR'ı insan birleştirir.
    birlestir: { etkin: String(y.birlestir?.etkin ?? "true").toLowerCase() !== "false", derin: String(y.birlestir?.derin ?? "false").toLowerCase() === "true",
      yazarlar: liste(y.birlestir?.yazarlar).map((v) => v.toLowerCase()), elleYollar: [...new Set([...VARSAYILAN_ELLE, ...liste(y.birlestir?.elle_yollar)])],
      engineOnay, engineOnayZorunlu: zorunluMu(y.birlestir?.engine_onay_zorunlu, engineOnay != null) },
    sinir: {
      ...VARSAYILAN_SINIR,
      dosyaSatir: Math.min(sayi(s.dosya_satir, VARSAYILAN_SINIR.dosyaSatir), 600),
      toplamSatir: Math.min(sayi(s.toplam_satir, VARSAYILAN_SINIR.toplamSatir), 4000),
      // Tur sınırının TEK kaynağı: kapı (kapi.mjs), paket (pr-paket.mjs), durum satırı (pr-yayinla.mjs) ve dal güncelleme buradan okur.
      tur: Math.min(sayi(s.tur, VARSAYILAN_SINIR.tur), TUR_TAVANI),
    },
  };
}

/** `birlestir.engine_onay` değeri → Engine görev ön eki (büyük harf), null (kapalı) ya da "" (açık ama ön ek yazılmamış).
 * "Kapalı" sözleri (false, hayir, hayır, yok, no, off, 0, kapali, kapalı) ve boş = kapalı; harfle başlayan, "açık" sözü olmayan 2-10 karakter = o ön ek
 * (ör. GRV). Yalnız "açık" sözü (true, evet, on ...) ya da anlaşılmayan değer = "": numara aranamaz, PR birleşmez (sessizce atlanmaz). */
const ON_EK_YOK = "görev numarası aranamadı (birlestir.engine_onay ön eki yazılmamış)";
const ACIK_SOZLER = ["true", "evet", "acik", "açık", "açik", "yes", "on", "1"];
const KAPALI_SOZLER = ["false", "hayir", "hayır", "yok", "no", "off", "0", "kapali", "kapalı"];
export function engineOnEki(v) {
  const s = String(v ?? "").trim(), k = s.toLowerCase();
  if (!s || KAPALI_SOZLER.includes(k)) return null;
  return !ACIK_SOZLER.includes(k) && /^[A-Za-z][A-Za-z0-9]{1,9}$/.test(s) ? s.toUpperCase() : "";
}

/** Zorunluluk yalnız açık bir "kapalı" sözüyle kalkar; boş ya da anlaşılmayan değer varsayılanı bozmaz. */
function zorunluMu(v, varsayilan) {
  const k = String(v ?? "").trim().toLowerCase();
  return KAPALI_SOZLER.includes(k) ? false : ACIK_SOZLER.includes(k) ? true : varsayilan;
}

/** Yazar `birlestir.yazarlar` listesinde mi? Liste boşsa kimse değildir. */
export const ekipten = (pr, ayar) => (ayar?.birlestir?.yazarlar ?? []).includes(String(pr?.user?.login ?? "").toLowerCase());

/** Uygulama (bot) hesabı mı? Köşeli ayraç insan kullanıcı adında bulunamaz. */
export const uygulamaMi = (login) => /\[bot\]$/i.test(String(login ?? ""));

/** PR başka bir depodan (çataldan) mı? Kaynak depo silinmişse (null) de çatal sayılır. */
export const cataldan = (pr) => (pr?.head?.repo?.full_name ?? null) !== (pr?.base?.repo?.full_name ?? null);

/** Depo herkese açık mı? Yalnız GitHub'ın `private: true` demesi kapalı sayılır; bilinmiyorsa açık (iç bilgi yazılmaz). */
export const acikDepo = (pr) => pr?.base?.repo?.private !== true;

/** Açık depoya giden metinden iç görev numarasını (<ön ek>-<n>) çıkarır. Ön ek bilinmiyorsa metin olduğu gibi döner. */
export const gorevSil = (metin, onEk) => (typeof metin !== "string" || !onEk ? metin
  : metin.replace(new RegExp(`(^|[^A-Za-z0-9])${onEk}-[1-9][0-9]{0,6}(?![0-9])`, "gi"), "$1ilgili görev"));

/** PR'ın bağlı olduğu Engine görevi (başlıkta ya da head dalında `<ön ek>-<n>`) ya da null. */
export function engineGorevi(pr, onEk) {
  if (!onEk) return null;
  const desen = new RegExp(`(?:^|[^A-Za-z0-9])(${onEk}-[1-9][0-9]{0,6})(?![0-9])`, "i");
  for (const metin of [pr?.title, pr?.head?.ref]) {
    const m = String(metin ?? "").match(desen);
    if (m) return m[1].toUpperCase();
  }
  return null;
}

/** Dosyanın şimdiki ya da (yeniden adlandırıldıysa) eski yolu risk (derin) yollarından biri mi? */
export const riskYolu = (dosya, ayar) => (!!dosya.filename && uyar(dosya.filename, ayar.derin)) || (!!dosya.previous_filename && uyar(dosya.previous_filename, ayar.derin));

/** Dosya incelenir mi? null = evet, aksi halde atlanma nedeni. */
export function atlamaNedeni(dosya, ayar) {
  const yol = dosya.filename;
  if (uyar(yol, ayar.dahil)) return dosya.patch ? null : "diff yok";
  // Risk yolundan dışarı taşınan dosya, yeni adı yoksayılan bir desene uysa bile incelenir.
  if (riskYolu({ filename: "", previous_filename: dosya.previous_filename }, ayar)) return null;
  if (uyar(yol, ayar.yoksay)) return "yoksayılan yol";
  // Risk (derin) yolundaki HER değişiklik incelenir: silme, yeniden adlandırma, kip (chmod) değişikliği, diff'siz büyük
  // değişiklik. Dağıtımı, bir iş akışını, yetki denetimini ya da inceleme kurallarını kaldıran PR atlanamaz.
  if (uyar(yol, ayar.derin)) return null;
  if (dosya.status === "removed") return "silindi";
  if (!dosya.patch) return dosya.changes > 0 ? "diff yok (çok büyük)" : dosya.status === "renamed" ? "yalnız yeniden adlandırma" : "ikili dosya";
  return null;
}

// ---------------------------------------------------------------- diff
/** patch → [{bas, satirlar:[...], sag:Set<number>}] (sag = yeni dosyadaki yorumlanabilir satır numaraları) */
export function parcalar(patch) {
  const cikti = [];
  let p = null, sag = 0;
  for (const satir of String(patch ?? "").split("\n")) {
    const m = satir.match(/^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@/);
    if (m) { p = { bas: satir, satirlar: [], sag: new Set() }; cikti.push(p); sag = Number(m[1]); continue; }
    if (!p) continue;
    p.satirlar.push(satir);
    if (satir.startsWith("-") || satir.startsWith("\\")) continue;
    p.sag.add(sag++);
  }
  return cikti;
}

/** Satır (ya da aralık) PR diff'inde yorumlanabilir mi? Aralık tek parçanın içinde olmalı. */
export function satirDiffte(patch, satir, baslangic = satir) {
  return parcalar(patch).some((p) => p.sag.has(satir) && p.sag.has(baslangic));
}

/** Dosya ve toplam satır sınırıyla diff metni. Kırpılan her yerde açık "kırpıldı: N satır" imi. */
export function diffKirp(dosyalar, sinir) {
  let kalan = sinir.toplamSatir;
  let kirpilan = 0;
  const bolumler = [];
  for (const d of dosyalar) {
    const tum = String(d.patch ?? "").split("\n");
    const izin = Math.max(0, Math.min(sinir.dosyaSatir, kalan));
    const al = tum.slice(0, izin);
    const eksik = tum.length - al.length;
    kalan -= al.length;
    kirpilan += eksik;
    const baslik = `### ${d.filename}${d.previous_filename ? ` (eski: ${d.previous_filename})` : ""} [${d.status} +${d.additions}/-${d.deletions}]`;
    bolumler.push([baslik, ...al, ...(eksik > 0 ? [`… kırpıldı: ${eksik} satır`] : [])].join("\n"));
  }
  return { metin: bolumler.join("\n"), kirpilan };
}

// ---------------------------------------------------------------- durum (gizli JSON)
export const bosDurum = () => ({ v: 1, lastReviewedSha: null, round: 0, open: [], closed: [], ciReported: [], history: [], merge: null });

export function durumKodla(durum) {
  return `<!-- ubden-durum-veri: ${JSON.stringify(durum).replace(/</g, "\\u003c").replace(/>/g, "\\u003e").replace(/--/g, "-\\u002d")} -->`;
}

export function durumCoz(govde) {
  const m = String(govde ?? "").match(/<!-- ubden-durum-veri: (\{.*\}) -->/);
  if (!m) return null;
  try {
    const d = JSON.parse(m[1]);
    if (d?.v !== 1) return null;
    return { ...bosDurum(), ...d };
  } catch { return null; }
}

/** Yalnız botun yazdığı, imle başlayan yorum durum yorumudur (başkası durumu taklit edemez). */
export function durumYorumuBul(yorumlar) {
  const y = (yorumlar ?? []).filter((c) => c.user?.login === BOT && String(c.body ?? "").startsWith(DURUM_IMI));
  return y.length ? y[y.length - 1] : null;
}

// ---------------------------------------------------------------- aralık, seviye, atlama
/**
 * Hangi diff incelenir? karsilastirma = GitHub compare(lastSha...head) yanıtı ya da null (404: SHA yok).
 * → { mod: ilk | artimli | tam-yeniden | ci, taban }
 */
export function aralikSec({ durum, head, karsilastirma }) {
  const son = durum?.lastReviewedSha ?? null;
  if (!son) return { mod: "ilk", taban: null };
  if (son === head) return { mod: "ci", taban: son };
  if (karsilastirma?.status === "ahead" && Array.isArray(karsilastirma.files)) return { mod: "artimli", taban: son };
  return { mod: "tam-yeniden", taban: null };
}

/** hafif | standart | derin: incelenecek dosyalara göre. */
export function seviyeSec({ dosyalar, etiketler = [], ayar }) {
  if (etiketler.includes("inceleme-derin")) return "derin";
  const satir = dosyalar.reduce((t, d) => t + (d.changes ?? d.additions + d.deletions), 0);
  if (dosyalar.some((d) => riskYolu(d, ayar)) || satir > 600 || dosyalar.length > 25) return "derin";
  if (etiketler.includes("inceleme-hafif")) return "hafif";
  const belge = dosyalar.every((d) => /\.(md|mdx|txt|rst)$/i.test(d.filename));
  if (belge || (satir <= 40 && dosyalar.length <= 3)) return "hafif";
  return "standart";
}

/** Atlama nedeni ya da null. `istek` (sahibin /incele yorumu) taslak, etiket ve tur sınırını aşar. turSiniri = ayarKur(...).sinir.tur. */
export function atlaNedeni({ pr, durum, olay, incelenen, ciKirmizi = false, turSiniri = VARSAYILAN_SINIR.tur }) {
  const istek = olay === "istek";
  if (pr.state !== "open" || pr.merged) return "PR açık değil";
  if (cataldan(pr)) return "çatal (fork) PR'ı incelenmez";
  if (pr.draft && !istek) return "taslak";
  if ((pr.labels ?? []).some((l) => l.name === "inceleme-yok") && !istek) return "inceleme-yok etiketi";
  if (incelenen === 0) return "yalnız yoksayılan dosyalar değişti";
  if (durum?.lastReviewedSha === pr.head.sha) {
    if (!ciKirmizi) return "bu head zaten incelendi";
    if ((durum.ciReported ?? []).includes(pr.head.sha)) return "bu head için CI hatası zaten bildirildi";
  } else if ((durum?.round ?? 0) >= turSiniri && !istek) return `${turSiniri} tur doldu; sahibi /incele yazınca sürer`;
  return null;
}

// ---------------------------------------------------------------- CI
const KIRMIZI = new Set(["failure", "timed_out", "action_required", "startup_failure"]);

/** check-runs → { durum: yok|bekliyor|yesil|kirmizi, isler:[{ad,sonuc,id,app}], kirmizi:[...] } */
export const KENDI_ISLERIMIZ = /^ubden-inceleme(-birlestir|-guncelle)?$/; // iş akışımızın iş adları; CI sayılmaz
export function ciOzeti(kontroller, { haric = KENDI_ISLERIMIZ } = {}) {
  const sonHali = new Map();
  for (const k of kontroller ?? []) {
    if (haric.test(k.name ?? "")) continue;
    const onceki = sonHali.get(k.name);
    if (!onceki || (k.id ?? 0) > (onceki.id ?? 0)) sonHali.set(k.name, k);
  }
  const isler = [...sonHali.values()].map((k) => ({ ad: k.name, sonuc: k.status === "completed" ? k.conclusion : k.status, id: k.id, app: k.app?.slug ?? null }))
    .sort((a, b) => a.ad.localeCompare(b.ad));
  const kirmizi = isler.filter((i) => KIRMIZI.has(i.sonuc));
  const bekleyen = isler.some((i) => ["queued", "in_progress", "pending", "waiting", "requested"].includes(i.sonuc));
  const durum = !isler.length ? "yok" : kirmizi.length ? "kirmizi" : bekleyen ? "bekliyor" : "yesil";
  return { durum, isler, kirmizi };
}

/** Günlük kuyruğu: zaman damgası ve ANSI temizlenir, son n satır. */
export function gunlukKuyrugu(metin, n) {
  const satirlar = String(metin ?? "").replace(/\x1b\[[0-9;]*[A-Za-z]/g, "").split(/\r?\n/)
    .map((s) => s.replace(/^\uFEFF?\d{4}-\d\d-\d\dT[\d:.]+Z ?/, "").trimEnd()).filter((s) => s.trim());
  return satirlar.slice(-n).map((s) => (s.length > 300 ? `${s.slice(0, 300)}…` : s));
}

// ---------------------------------------------------------------- birleştirme
/** Kişi başına geçerli review: son APPROVED / CHANGES_REQUESTED / DISMISSED (COMMENTED durumu değiştirmez). */
export function gecerliIncelemeler(incelemeler) {
  const es = new Map();
  for (const r of [...(incelemeler ?? [])].sort((a, b) => String(a.submitted_at ?? "").localeCompare(String(b.submitted_at ?? "")) || (a.id ?? 0) - (b.id ?? 0))) {
    if (["APPROVED", "CHANGES_REQUESTED", "DISMISSED"].includes(r.state) && r.user?.login) es.set(r.user.login, r);
  }
  return es;
}

/** Birleştirme için CI: check run + commit status. Kendi işlerimiz sayılmaz; en az bir gerçek başarılı denetim gerekir. Engine onayı (ENGINE_ONAY)
 * gerçek denetim sayılmaz: `success`i "en az bir başarılı denetim" sayacına girmez (CI'sız PR birleşmesin); `pending` / başarısız iken engeller. */
export function birlestirmeCi(kontroller, durumlar) {
  const son = new Map();
  for (const k of kontroller ?? []) { if (KENDI_ISLERIMIZ.test(k.name ?? "")) continue; const o = son.get(k.name); if (!o || (k.id ?? 0) > (o.id ?? 0)) son.set(k.name, k); }
  const bekleyen = [], kirmizi = []; let basarili = 0;
  for (const k of son.values()) {
    if (k.status !== "completed") bekleyen.push(k.name);
    else if (k.conclusion === "success") basarili++;
    else if (!["neutral", "skipped"].includes(k.conclusion)) kirmizi.push(k.name);
  }
  for (const s of durumlar ?? []) {
    if (s.state === "success") { if (s.context !== ENGINE_ONAY) basarili++; } else if (s.state === "pending") bekleyen.push(s.context); else kirmizi.push(s.context);
  }
  const durum = kirmizi.length ? "kirmizi" : bekleyen.length ? "bekliyor" : basarili ? "yesil" : "yok";
  return { durum, bekleyen, kirmizi, basarili };
}

/**
 * Bot bu PR'ı birleştirebilir mi? Saf işlev; girdinin TAMAMI taze GitHub verisi ve botun kendi durum yorumudur,
 * modelin sözü değil. dosyalar = PR'ın TÜM dosyaları (GitHub pulls/files). → { birlestir, bekle, nedenler }.
 */
export function birlestirmeKarari({ pr, durum, ayar, prSeviye, dosyalar, kontroller, durumlar, incelemeler }) {
  const engel = [], bekle = [];
  const etiketler = (pr.labels ?? []).map((l) => l.name);
  const head = pr.head?.sha;
  if (!ayar.birlestir.etkin) engel.push("depo ayarında birleştirme kapalı");
  if (durum?.lastKarar !== "onay") engel.push("karar onay değil");
  if (durum?.lastGuven !== 5) engel.push(`güven ${durum?.lastGuven ?? "?"}/5`);
  if ((durum?.open ?? []).length) engel.push(`${durum.open.length} açık bulgu`);
  if (pr.state !== "open" || pr.merged) engel.push("PR açık değil");
  if (pr.draft) engel.push("taslak");
  if (!head || durum?.lastReviewedSha !== head) engel.push("onaydan sonra yeni commit geldi");
  const gecerli = gecerliIncelemeler(incelemeler);
  const benim = gecerli.get(BOT);
  if (!benim || benim.state !== "APPROVED" || benim.commit_id !== head) engel.push("botun bu head için onay review'u yok");
  for (const [kim, r] of gecerli) if (kim !== BOT && r.state === "CHANGES_REQUESTED") engel.push(`${kim} değişiklik istiyor`);
  if (!pr.base?.repo?.default_branch || pr.base.ref !== pr.base.repo.default_branch) engel.push("hedef dal varsayılan dal değil");
  if (!pr.head?.repo?.full_name || cataldan(pr)) engel.push("çatal (fork) PR'ı");
  if (!ekipten(pr, ayar)) engel.push("yazar ekipte değil");
  // Liste eksikse (GitHub en çok 3000 dosya verir) elle birleştirme yolu gizlenmiş olabilir.
  if (!Array.isArray(dosyalar) || !dosyalar.length || Number(pr.changed_files) > dosyalar.length) engel.push("dosya listesi eksik");
  else if (dosyalar.some((d) => [d.filename, d.previous_filename].some((y) => y && uyar(y, ayar.birlestir.elleYollar)))) engel.push("elle birleştirilecek yol değişti");
  if (etiketler.includes("birlestirme-yok")) engel.push("birlestirme-yok etiketi");
  if (prSeviye === "derin" && !etiketler.includes("oto-birlestir") && !ayar.birlestir.derin) engel.push("derin seviye");
  // Engine onayı (depo ayarı açıksa): Engine görevine bağlı PR'da onay durumu henüz yoksa "bekliyor" sayılır. PR açılır açılmaz bot
  // birleştirmesin; durum yazılınca (pending / success) iş akışının `status` olayı birleştirmeyi yeniden denetler.
  const gorev = engineGorevi(pr, ayar.birlestir?.engineOnay);
  if (ayar.birlestir?.engineOnay === "") engel.push(ON_EK_YOK);
  else if (!gorev && ayar.birlestir.engineOnayZorunlu && uygulamaMi(pr.user?.login)) engel.push("Engine görevi yazılmamış");
  const engineYok = gorev && !(durumlar ?? []).some((s) => s.context === ENGINE_ONAY);
  const ci = birlestirmeCi(kontroller, engineYok ? [...(durumlar ?? []), { context: ENGINE_ONAY, state: "pending" }] : durumlar);
  if (ci.durum === "yok") engel.push("depoda CI yok");
  else if (ci.durum === "kirmizi") engel.push(`CI kırmızı (${ci.kirmizi.slice(0, 3).join(", ")})`);
  else if (ci.durum === "bekliyor") {
    bekle.push("CI bekleniyor");
    if (ci.bekleyen.includes(ENGINE_ONAY)) bekle.push(`Engine onayı bekleniyor (${ENGINE_ONAY}${engineYok ? " henüz yazılmadı" : ""})`);
  }
  if (pr.mergeable === false || pr.mergeable_state === "dirty") engel.push("çakışma var");
  else if (pr.mergeable_state === "behind") engel.push("dal ana dalın gerisinde");
  else if (pr.mergeable_state === "blocked") { if (ci.durum !== "bekliyor") engel.push("dal koruması engelliyor"); }
  else if (pr.mergeable !== true || !["clean", "unstable", "has_hooks"].includes(pr.mergeable_state)) bekle.push("birleştirilebilirlik hesaplanıyor");
  return { birlestir: !engel.length && !bekle.length, bekle: !engel.length && bekle.length > 0, nedenler: engel.length ? engel : bekle };
}

// Birleştirme adayının "birleşmeme" nedenleri arasında güncellemenin çözebileceği / bekleyen tek tür (Ö1): CI, geride olma, Engine onayı.
const GUNCELLENIR_NEDEN = /^(CI kırmızı|CI bekleniyor|dal ana dalın gerisinde|Engine onayı bekleniyor)/;

/**
 * Ana dal ilerleyince bot bu PR'ın dalını güncellesin mi (PUT update-branch)? Saf işlev; girdi taze GitHub verisi + botun durum yorumu.
 * karsilastirma = compare(PR head...ana dal): ahead_by = ana dalda olup PR'da olmayan commit, files = güncellemenin PR dalına getireceği dosyalar.
 * anaDalCi = ana dal head'inin CI özeti (birlestirmeCi(...).durum). Güncelleme her zaman olağan bir inceleme turu doğurur (karar taşınmaz).
 * Kural: yazar ekipten, bot bu head'i incelemiş, kimse değişiklik istemiyor, ajan çalışmıyor, denetimler sürmüyor, tur hakkı
 * kalmış, ana dal yeşil VE (denetimler kırmızı YA DA PR birleştirme adayı ve yalnız CI / geride olma / Engine onayı bekliyor). → { guncelle, neden }
 */
export function guncellemeKarari({ pr, durum, ayar, kontroller, durumlar, incelemeler, karsilastirma, anaDalCi }) {
  const hayir = (neden) => ({ guncelle: false, neden });
  if (pr.state !== "open" || pr.merged) return hayir("PR açık değil");
  if (!pr.head?.repo?.full_name || cataldan(pr)) return hayir("çatal (fork) PR'ı");
  if (!ekipten(pr, ayar)) return hayir("yazar ekipte değil");
  if (pr.draft) return hayir("taslak");
  if ((pr.labels ?? []).some((l) => l.name === "birlestirme-yok")) return hayir("birlestirme-yok etiketi");
  if (!pr.base?.repo?.default_branch || pr.base.ref !== pr.base.repo.default_branch || pr.head.ref === pr.base.ref) return hayir("hedef dal varsayılan dal değil");
  if (!(Number(karsilastirma?.ahead_by) > 0)) return hayir("ana dalın gerisinde değil");
  if (pr.mergeable === false || pr.mergeable_state === "dirty") return hayir("çakışma var; dokunulmadı");
  if (pr.mergeable !== true) return hayir("birleştirilebilirlik hesaplanmadı");
  if ((karsilastirma.files ?? []).some((d) => [d.filename, d.previous_filename].some((y) => String(y ?? "").startsWith(".github/workflows/")))) return hayir("ana daldan iş akışı dosyası geliyor (uygulamanın workflows izni yok; sahibi elle günceller)");
  // Ajanın dalına araya commit sokma: son commit incelenmemişse, biri değişiklik istiyorsa ya da Engine işi sürüyorsa dokunulmaz.
  if (!durum?.lastReviewedSha) return hayir("botun incelemesi yok");
  if (durum.lastReviewedSha !== pr.head.sha) return hayir("inceleme sürüyor (son commit henüz incelenmedi)");
  if (durum.lastKarar === "degisiklik") return hayir("bot değişiklik istedi; ajan çalışıyor");
  for (const [kim, r] of gecerliIncelemeler(incelemeler)) if (kim !== BOT && r.state === "CHANGES_REQUESTED") return hayir(`${kim} değişiklik istiyor; ajan çalışıyor`);
  // Durumun açıklaması: "incelemede (X)" / "onayda (X)" = sıra inceleyende, ajan boşta. Başka her pending (iş sürüyor, değişiklik istendi, okunamadı;
  // açık depoda açıklama bu ayrıntıyı hiç vermez) ya da hiç yazılmamış durum: ajan çalışıyor olabilir. Açıklama iş akışı özetine YAZILMAZ (iç bilgi).
  const engine = (durumlar ?? []).find((s) => s.context === ENGINE_ONAY);
  if (ayar?.birlestir?.engineOnay === "") return hayir(ON_EK_YOK);
  if (!engine && engineGorevi(pr, ayar?.birlestir?.engineOnay)) return hayir("Engine onayı henüz yazılmadı (ajan çalışıyor olabilir)");
  if (engine?.state === "pending" && !/: (incelemede|onayda) \(/.test(engine.description ?? "")) return hayir("Engine onayı bekliyor (ajan çalışıyor olabilir)");
  // Süren denetim yeniden başlatılmaz: sık itmede CI hiç bitmez. Bitince sonraki itmede bakılır.
  const ci = birlestirmeCi(kontroller, durumlar);
  if (ci.bekleyen.some((ad) => ad !== ENGINE_ONAY)) return hayir("denetimler sürüyor; bitince sonraki itmede bakılır");
  // Güncelleme yeni bir inceleme turu açar; tur hakkı kalmadıysa güncellenip incelenemeyen PR asılı kalır (onay eski commit'te), dokunulmaz.
  const sinir = ayar?.sinir?.tur ?? VARSAYILAN_SINIR.tur;
  if ((durum.round ?? 0) >= sinir) return hayir(`${sinir} tur doldu; tur hakkı yok (güncelleme yeni inceleme turu ister)`);
  // Birleştirme adayı (Ö1): bot birleştirebilecek durumda ve yalnız CI / geride olma / Engine onayı bekliyor. Güven < 5, açık bulgu,
  // birleştirme kapalı, derin seviye, bot yazarı gibi zaten birleşmeyecek PR'lar her itmede güncellenmez.
  const nedenler = String(durum.merge?.neden ?? "").split("; ").filter(Boolean);
  const aday = ayar?.birlestir?.etkin !== false && durum.lastKarar === "onay" && durum.lastGuven === 5 && !(durum.open ?? []).length && pr.user?.login !== BOT
    && (durum.merge?.durum === "bekliyor" || (durum.merge?.durum === "yok" && nedenler.length > 0 && nedenler.every((n) => GUNCELLENIR_NEDEN.test(n))));
  // Aday yolu Engine onayı beklerken (açıklaması ne olursa olsun) çalışmaz: onay saatler sürerse ana dalın her yeşil CI'ında
  // boş farklı bir model turu yakılır ve PR tur sınırına dayanır. Aday yolu yalnız Engine onayı success ya da hiç yokken (Engine'e bağlı değil).
  if (ci.durum !== "kirmizi" && aday && engine?.state === "pending") return hayir("birleştirme adayı ama Engine onayı bekliyor; onaydan sonra bakılır");
  const gerek = ci.durum === "kirmizi" ? "denetimler kırmızı" : aday ? "birleştirme adayı; CI ya da geride olma bekliyor" : null;
  if (!gerek) return hayir("gerek yok (denetimler kırmızı değil, birleştirme adayı değil)");
  // Ö4: aday "bekliyor" ve head'in CI'ı yeşil bitmiş, Engine onayı da beklemiyorsa birleştirme işi şimdi denetliyor: yarışma.
  const gercekCi = birlestirmeCi(kontroller, (durumlar ?? []).filter((s) => s.context !== ENGINE_ONAY)).durum;
  if (durum.merge?.durum === "bekliyor" && gercekCi === "yesil" && engine?.state !== "pending") return hayir("CI yeşil bitti; birleştirme işi denetliyor");
  // Ö3: kırık (ya da henüz doğrulanmamış) ana dal PR'lara taşınmaz; kırmızı PR her itmede boşuna model turu açmasın.
  if (anaDalCi !== "yesil") return hayir(`ana dal CI'ı yeşil değil (${anaDalCi ?? "bilinmiyor"}); yeşil olunca bakılır`);
  return { guncelle: true, neden: gerek };
}

// ---------------------------------------------------------------- bulgu kimliği
export function bulguKimligi(yol, baslik) {
  const norm = `${yol}|${String(baslik).toLowerCase().replace(/[^\p{L}\p{N}]+/gu, " ").trim()}`;
  return `B-${createHash("sha1").update(norm).digest("hex").slice(0, 6)}`;
}

export const bulguImi = (kimlik) => `<!-- ubden-bulgu:${kimlik} -->`;

export function imlerdenKimlikler(satirYorumlari) {
  const es = new Map(); // kimlik → ilk yorum (kök) kimliği
  for (const y of satirYorumlari ?? []) {
    if (y.user?.login !== BOT) continue;
    for (const m of String(y.body ?? "").matchAll(/<!-- ubden-bulgu:([A-Za-z0-9_.-]+) -->/g)) if (!es.has(m[1])) es.set(m[1], y.id);
  }
  return es;
}

/** "yol:12" ya da "yol:10-12" → { yol, satir, baslangic } | null */
export function yerCoz(yer) {
  const m = String(yer ?? "").match(/^(.+):(\d+)(?:-(\d+))?$/);
  if (!m) return null;
  const a = Number(m[2]), b = m[3] ? Number(m[3]) : a;
  if (a < 1 || b < a) return null;
  return { yol: m[1].replace(/^\.?\//, ""), satir: b, baslangic: a };
}

export function tarihTr(tarih = new Date()) {
  const p = Object.fromEntries(new Intl.DateTimeFormat("tr-TR", { timeZone: "Europe/Istanbul", day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit", hour12: false }).formatToParts(tarih).map((x) => [x.type, x.value]));
  return `${p.day}.${p.month}.${p.year} ${p.hour}:${p.minute}`;
}

/** Komut satırı: konumsal bağımsız değişkenler + --anahtar [değer] */
export function argOku(argv, bayraklar = []) {
  const konum = [], sec = {};
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    if (!a.startsWith("--")) { konum.push(a); continue; }
    const ad = a.slice(2);
    if (bayraklar.includes(ad)) sec[ad] = true; else sec[ad] = argv[++i];
  }
  return { konum, sec };
}
