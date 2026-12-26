#!/usr/bin/env node
// İnceleme ajanının tek YAZMA komutu: sonuç JSON'unu doğrular, biçimlendirir ve ubden-codepilot[bot] olarak yayınlar.
// Tek resmî review (gövde + satır yorumları), kapanan bulguların konularına yanıt + çözme, tek durum yorumu (yerinde).
// Kusursuz incelemede (karar onay, güven 5, açık bulgu yok) ve yalnız taze GitHub verisiyle doğrulanan koşulların
// TAMAMI sağlanıyorsa PR'ı kendisi birleştirir (squash). CI bekliyorsa beklemez; durumu "bekliyor" yazar ve
// iş akışı CI bitince modelsiz yolu çağırır. Auto-merge, ready, push, CI yeniden başlatma YOK.
//
//   node pr-yayinla.mjs <owner/repo> <pr> <sonuc.json> [--kuru] [--veri <ham.json>] [--ajan <ad>]
//   node pr-yayinla.mjs <owner/repo> <pr> --birlestir-denetle      # modelsiz: bekleyen birleştirmeyi yeniden denetler
//   node pr-yayinla.mjs <owner/repo> --dal-guncelle                # modelsiz (ana dalın CI'ı yeşil bitince): gereken açık PR dallarını günceller
//   (son ikisi yalnız iş akışında; inceleme ajanına açılmaz)
// Açık depoda PR'a yazılan hiçbir metinde iç görev numarası ve ajan adı bulunmaz (bkz. icBilgisiz).
//
//   --kuru   GitHub'a hiçbir şey yazmaz; gönderilecekleri yazdırır. --veri ile birlikte ağa hiç çıkmaz.
// Çıkış: 0 yayınlandı | 1 hata | 2 şema/kullanım | 3 HEAD DEGISTI | 4 KIMLIK HATASI
import { readFileSync } from "node:fs";
import { pathToFileURL } from "node:url";
import { istemci, gizle, silinebilirDal } from "./gh-bot.mjs";
import { birlestirmeVerisi, paketKur, topla } from "./pr-paket.mjs";
import {
  BOT, DURUM_IMI, GUNCELLEME_TAVANI, VARSAYILAN_SINIR, acikDepo, argOku, ayarKur, birlestirmeCi, birlestirmeKarari, bulguImi, bulguKimligi, ciOzeti, durumCoz, durumKodla,
  durumYorumuBul, gorevSil, guncellemeKarari, imlerdenKimlikler, satirDiffte, tarihTr, yerCoz, ymlOku,
} from "./ortak.mjs";

export const KARARLAR = ["onay", "degisiklik", "yorum"];
export const ONEMLER = ["engelleyici", "duzeltilmeli", "not"];
export const KATEGORILER = ["Doğruluk", "Güvenlik", "Veri", "Dağıtım", "Test", "Performans", "Bakım"];
export const SINIR = { satirYorumu: 8, not: 3, hafifBulgu: 3, oneriSatir: 10, gecmis: 8 };

const ONEM = {
  engelleyici: { imi: "🔴", ad: "ENGELLEYİCİ", kisa: "Engelleyici" },
  duzeltilmeli: { imi: "🟠", ad: "DÜZELTİLMELİ", kisa: "Düzeltilmeli" },
  not: { imi: "🔵", ad: "NOT", kisa: "Not" },
};
const KARAR = { onay: { imi: "✅", ad: "Onay", olay: "APPROVE" }, degisiklik: { imi: "⛔", ad: "Değişiklik istendi", olay: "REQUEST_CHANGES" }, yorum: { imi: "💬", ad: "Yorum", olay: "COMMENT" } };
const CI = { yok: "➖ yok", bekliyor: "⏳ bekliyor", yesil: "✅ yeşil", kirmizi: "❌ kırmızı" };

// ---------------------------------------------------------------- şema
/** Sonuç JSON'unun şeması (tek doğruluk kaynağı). */
export const SEMA = {
  zorunlu: ["head", "karar", "guven", "guven_gerekcesi", "ozet", "bulgular", "kontroller"],
  secimli: ["dosyalar", "akis", "kapananlar", "gorev"],
  bulguZorunlu: ["onem", "kategori", "yer", "baslik", "govde"],
  bulguSecimli: ["kimlik", "oneri", "duzeltme_istemi"],
};

/** → hata listesi (boşsa geçerli). Katı: bilinmeyen alan hatadır. */
export function dogrula(s) {
  const h = [];
  const metin = (v, ad, enAz, enCok) => { if (typeof v !== "string" || v.trim().length < enAz || v.length > enCok) h.push(`${ad}: ${enAz}..${enCok} karakter metin olmalı`); };
  if (!s || typeof s !== "object" || Array.isArray(s)) return ["kök bir nesne olmalı"];
  for (const k of Object.keys(s)) if (![...SEMA.zorunlu, ...SEMA.secimli].includes(k)) h.push(`bilinmeyen alan: ${k}`);
  for (const k of SEMA.zorunlu) if (s[k] === undefined) h.push(`eksik alan: ${k}`);
  if (s.head !== undefined && !/^[0-9a-f]{40}$/.test(String(s.head))) h.push("head: paketteki 40 haneli SHA olmalı");
  if (s.karar !== undefined && !KARARLAR.includes(s.karar)) h.push(`karar: ${KARARLAR.join(" | ")}`);
  if (s.guven !== undefined && !(Number.isInteger(s.guven) && s.guven >= 1 && s.guven <= 5)) h.push("guven: 1..5 tam sayı");
  if (s.guven_gerekcesi !== undefined) metin(s.guven_gerekcesi, "guven_gerekcesi", 3, 300);
  if (s.ozet !== undefined) metin(s.ozet, "ozet", 10, 1200);
  if (s.gorev != null) metin(s.gorev, "gorev", 1, 200);
  if (s.akis != null) metin(s.akis, "akis", 5, 1500);
  if (s.dosyalar !== undefined) {
    if (!Array.isArray(s.dosyalar) || s.dosyalar.length > 60) h.push("dosyalar: en çok 60 öğeli dizi");
    else s.dosyalar.forEach((d, i) => {
      if (!d || typeof d !== "object") return h.push(`dosyalar[${i}]: nesne olmalı`);
      for (const k of Object.keys(d)) if (!["yol", "degisiklik"].includes(k)) h.push(`dosyalar[${i}]: bilinmeyen alan ${k}`);
      metin(d.yol, `dosyalar[${i}].yol`, 1, 300); metin(d.degisiklik, `dosyalar[${i}].degisiklik`, 1, 200);
    });
  }
  if (s.kontroller !== undefined) {
    if (!Array.isArray(s.kontroller) || s.kontroller.length > 8) h.push("kontroller: en çok 8 öğeli dizi");
    else s.kontroller.forEach((k, i) => metin(k, `kontroller[${i}]`, 1, 240));
  }
  if (s.kapananlar !== undefined && (!Array.isArray(s.kapananlar) || s.kapananlar.some((k) => typeof k !== "string" || !/^[A-Za-z0-9_.-]{1,24}$/.test(k)))) h.push("kapananlar: bulgu kimliklerinden oluşan dizi");
  if (s.bulgular !== undefined) {
    if (!Array.isArray(s.bulgular) || s.bulgular.length > 30) h.push("bulgular: en çok 30 öğeli dizi");
    else s.bulgular.forEach((b, i) => {
      const a = `bulgular[${i}]`;
      if (!b || typeof b !== "object") return h.push(`${a}: nesne olmalı`);
      for (const k of Object.keys(b)) if (![...SEMA.bulguZorunlu, ...SEMA.bulguSecimli].includes(k)) h.push(`${a}: bilinmeyen alan ${k}`);
      for (const k of SEMA.bulguZorunlu) if (b[k] === undefined) h.push(`${a}: eksik alan ${k}`);
      if (b.kimlik != null && !/^[A-Za-z0-9_.-]{1,24}$/.test(String(b.kimlik))) h.push(`${a}.kimlik: harf, rakam, . _ - (en çok 24)`);
      if (b.onem !== undefined && !ONEMLER.includes(b.onem)) h.push(`${a}.onem: ${ONEMLER.join(" | ")}`);
      if (b.kategori !== undefined && !KATEGORILER.includes(b.kategori)) h.push(`${a}.kategori: ${KATEGORILER.join(" | ")}`);
      if (b.yer !== undefined && !yerCoz(b.yer)) h.push(`${a}.yer: "yol:satır" ya da "yol:başlangıç-bitiş"`);
      if (b.baslik !== undefined) metin(b.baslik, `${a}.baslik`, 3, 140);
      if (b.govde !== undefined) metin(b.govde, `${a}.govde`, 3, 1200);
      if (b.oneri != null) {
        if (typeof b.oneri !== "string" || !b.oneri.length) h.push(`${a}.oneri: metin ya da null`);
        else if (/ubden-(bulgu|durum)/.test(b.oneri)) h.push(`${a}.oneri: betik imlerini içeremez`);
        else if (b.oneri.replace(/\n$/, "").split("\n").length > SINIR.oneriSatir) h.push(`${a}.oneri: en çok ${SINIR.oneriSatir} satır`);
      }
      if (b.duzeltme_istemi != null) metin(b.duzeltme_istemi, `${a}.duzeltme_istemi`, 20, 900);
      else if (b.onem && b.onem !== "not") h.push(`${a}.duzeltme_istemi: engelleyici ve duzeltilmeli için zorunlu`);
    });
  }
  return h;
}

// ---------------------------------------------------------------- biçim yardımcıları
/** Model metnini yayına hazırlar: gizli yorum imi taklidi ve @anma etkisizleştirilir. */
export const temiz = (s) => String(s ?? "").replace(/<!--/g, "").replace(/@(?=[A-Za-z0-9])/g, "@​").trim();
const hucre = (s) => temiz(s).replace(/\r?\n+/g, " ").replace(/\|/g, "\\|");
const cit = (icerik) => "`".repeat(Math.max(3, ...[...String(icerik).matchAll(/`+/g)].map((m) => m[0].length + 1)));
const kisalt = (s, n) => (s.length > n ? `${s.slice(0, n - 1)}…` : s);
const sirala = (bulgular) => [...bulgular].sort((a, b) => ONEMLER.indexOf(a.onem) - ONEMLER.indexOf(b.onem));

/**
 * Açık depo: model metnindeki görev numaraları silinir, "Görev" alanı düşer. `oneri` koddur ve uygulanabilir bir değişikliktir; içinde numara
 * varsa düzeltilmez, öneri hiç yayımlanmaz. `yer` ve `yol` dosya adıdır, dokunulmaz.
 */
export function icBilgisiz(sonuc, onEk) {
  const sil = (v) => gorevSil(v, onEk);
  return {
    ...sonuc, gorev: null, guven_gerekcesi: sil(sonuc.guven_gerekcesi), ozet: sil(sonuc.ozet), akis: sil(sonuc.akis), kontroller: sonuc.kontroller.map(sil),
    ...(sonuc.dosyalar ? { dosyalar: sonuc.dosyalar.map((d) => ({ ...d, degisiklik: sil(d.degisiklik) })) } : {}),
    bulgular: sonuc.bulgular.map((b) => ({ ...b, baslik: sil(b.baslik), govde: sil(b.govde), duzeltme_istemi: sil(b.duzeltme_istemi), oneri: sil(b.oneri) === b.oneri ? b.oneri : null })),
  };
}

export function satirYorumu(b, baglam) {
  const o = ONEM[b.onem];
  const p = [`**${o.imi} ${o.ad} · ${b.kategori}** — ${temiz(b.baslik)}`, "", temiz(b.govde)];
  if (b.oneri != null) { const c = cit(b.oneri); p.push("", `${c}suggestion`, b.oneri.replace(/\n$/, ""), c); }
  if (b.duzeltme_istemi) {
    const istem = `Depo: ${baglam.repo} · PR #${baglam.pr}${baglam.dal ? ` · dal: ${baglam.dal}` : ""}\nYer: ${b.yer}\n${temiz(b.duzeltme_istemi)}`;
    const c = cit(istem);
    p.push("", "<details><summary>Düzeltme istemi</summary>", "", `${c}text`, istem, c, "</details>");
  }
  p.push(bulguImi(b.kimlik));
  return p.join("\n");
}

function bulguTablosu(satirlar) {
  if (!satirlar.length) return ["Bulgu yok."];
  return ["| # | Önem | Yer | Bulgu ve öneri |", "|---|---|---|---|",
    ...satirlar.map((b, i) => `| ${i + 1} | ${ONEM[b.onem].imi} ${ONEM[b.onem].kisa} | \`${hucre(b.yer)}\` | ${b.imi ? `${b.imi} ` : ""}**${hucre(b.baslik)}**${b.govde ? ` — ${kisalt(hucre(b.govde), 260)}` : ""}${b.tabloNotu ? ` _(${b.tabloNotu})_` : ""} |`)];
}

export function reviewGovdesi(plan) {
  const { sonuc, karar, tur, ci, head, ajan, tarih, tablo, ilkTur, uyarilar, acik } = plan;
  const g = ["## Ubden Code Review", "",
    `**Karar** ${KARAR[karar].imi} ${KARAR[karar].ad} · **Güven skoru** ${sonuc.guven}/5 — ${temiz(sonuc.guven_gerekcesi)}`,
    `${acik ? "" : `**Görev** ${sonuc.gorev ? temiz(sonuc.gorev) : "—"} · `}**Head** \`${head.slice(0, 7)}\` · **CI** ${CI[ci]}${karar === "onay" && ci === "bekliyor" ? " (CI bekleniyor)" : ""}`,
    "", "### Özet", temiz(sonuc.ozet)];
  if (ilkTur && sonuc.dosyalar?.length) {
    g.push("", `<details><summary>Dosyalar (${sonuc.dosyalar.length})</summary>`, "", "| Dosya | Değişiklik |", "|---|---|",
      ...sonuc.dosyalar.map((d) => `| \`${hucre(d.yol)}\` | ${hucre(d.degisiklik)} |`), "", "</details>");
  }
  if (ilkTur && sonuc.akis) { const a = temiz(sonuc.akis).replace(/^```(?:mermaid)?\s*\n?|\n?```\s*$/g, ""); const c = cit(a); g.push("", "### Akış", `${c}mermaid`, a, c); }
  g.push("", "### Bulgular", ...bulguTablosu(tablo));
  g.push("", "### Kontroller", ...(sonuc.kontroller.length ? sonuc.kontroller.map((k) => `- ${hucre(k)}`) : ["- —"]));
  if (uyarilar.length) g.push("", `<sub>Betik notu: ${uyarilar.map(hucre).join(" · ")}</sub>`);
  g.push("", `<sub>Ubden Code Review · ${acik ? "" : `${hucre(ajan)} · `}${tarih} · tur ${tur}</sub>`);
  return g.join("\n");
}

export function durumSatiri({ karar, ci, tur, acik, merge = null, turSiniri = VARSAYILAN_SINIR.tur }) {
  const say = (o) => acik.filter((b) => b.onem === o).length;
  const sayim = [[say("engelleyici"), "🔴"], [say("duzeltilmeli"), "🟠"], [say("not"), "🔵"]].filter(([n]) => n).map(([n, i]) => `${n} ${i}`).join(" · ");
  const ek = sayim ? ` · ${sayim} açık` : "";
  if (karar === "onay") {
    if (merge?.durum === "birlestirildi") return `✅ Birleştirildi \`${String(merge.mergeSha ?? "").slice(0, 7)}\``;
    if (merge?.durum === "bekliyor") return `⏳ Onaylandı, CI bekleniyor (yeşil olunca kendiliğinden birleştirilir)${ek}`;
    if (merge?.durum === "yok" && merge.neden) return `✅ Onaylandı; ${merge.neden}, birleştirme sahibinde${ek}`;
    return ci === "bekliyor" ? `⏳ Onaylandı, CI bekleniyor${ek}` : `✅ Onaylandı, birleştirme sahibinde${ek}`;
  }
  if (karar === "degisiklik") return tur >= turSiniri ? `⏸️ Karar bekleniyor (${turSiniri} tur doldu; \`/incele\` ile sürer)${ek}` : `🛠️ Düzeltme bekleniyor${ek}`;
  return `💬 Yorum bırakıldı, karar sahibinde${ek}`;
}

/** Durum yorumu: görünür durum satırı + daraltılmış geçmiş + gizli JSON. turSiniri = depo ayarındaki tur sınırı. */
export function durumGovdesi(durum, { ci, tarih, reviewUrl = null, turSiniri = VARSAYILAN_SINIR.tur }) {
  const satir = durumSatiri({ karar: durum.lastKarar, ci, tur: durum.round, acik: durum.open, merge: durum.merge, turSiniri });
  return [DURUM_IMI,
    `**Ubden Code Review** — ${satir}${reviewUrl ?? durum.lastReviewUrl ? ` · [son inceleme](${reviewUrl ?? durum.lastReviewUrl})` : ""}`,
    `Head \`${durum.lastReviewedSha.slice(0, 7)}\` · CI ${CI[ci]} · tur ${durum.round} · ${tarih}`,
    "", "<details><summary>Geçmiş</summary>", "", ...durum.history.map((g) => `- ${g}`), "", "</details>",
    durumKodla(durum)].join("\n");
}

// ---------------------------------------------------------------- plan
/** Saf işlev: doğrulanmış sonuç + paket → GitHub'a gönderilecekler. Ağ yok. */
export function planla(hamSonuc, paket, { ajan = "ubden-codepilot", tarih = tarihTr() } = {}) {
  const uyarilar = [];
  const depoAcik = acikDepo(paket.hamPr); // açık depoda görev numarası, ajan ve dal adı yazılmaz
  // Ön ek ayardan; ayarda yoksa inceleyenin kendi yazdığı görev numarasından.
  const onEk = paket.ayar.birlestir.engineOnay || /^([A-Za-z][A-Za-z0-9]{1,9})-[1-9][0-9]*$/.exec(String(hamSonuc?.gorev ?? "").trim())?.[1];
  const sonuc = depoAcik ? icBilgisiz(hamSonuc, onEk) : hamSonuc;
  // Önceki durum depo kapalıyken yazılmış olabilir: oradan taşınan başlık ve geçmiş de temizlenir.
  const durum = depoAcik ? { ...paket.durum, open: paket.durum.open.map((b) => ({ ...b, baslik: gorevSil(b.baslik, onEk) })), history: paket.durum.history.map((g) => gorevSil(g, onEk)) } : paket.durum;
  const ayniHead = durum.lastReviewedSha === paket.head; // CI turu: tur sayısı artmaz
  const tur = ayniHead ? Math.max(durum.round, 1) : durum.round + 1;
  const ilkTur = tur === 1 && !ayniHead;
  const imler = imlerdenKimlikler(paket.satirYorumlari);
  const acikEs = new Map(durum.open.map((b) => [b.kimlik, b]));
  const yamalar = new Map(paket.prDosyalar.map((d) => [d.filename, d.patch]));

  // 1) kimlik ata, sınıfla: yeni | sürüyor (zaten açık) | yeniden (daha önce yayınlanmış ve kapanmış)
  const gorulen = new Set();
  let yeni = [];
  const suruyor = new Set(), yeniden = [];
  for (const b0 of sonuc.bulgular) {
    const yer = yerCoz(b0.yer);
    const b = { ...b0, kimlik: b0.kimlik ?? bulguKimligi(yer.yol, b0.baslik), yer: `${yer.yol}:${yer.baslangic === yer.satir ? yer.satir : `${yer.baslangic}-${yer.satir}`}`, _yer: yer };
    if (gorulen.has(b.kimlik)) { uyarilar.push(`${b.kimlik} iki kez verildi; ikincisi atıldı`); continue; }
    gorulen.add(b.kimlik);
    if (acikEs.has(b.kimlik)) suruyor.add(b.kimlik);
    else if (imler.has(b.kimlik) || durum.closed.includes(b.kimlik)) yeniden.push(b);
    else yeni.push(b);
  }

  // 2) üst sınırlar: en düşük önemden başlayarak at
  yeni = sirala(yeni);
  const notlar = yeni.filter((b) => b.onem === "not");
  if (notlar.length > SINIR.not) { const at = new Set(notlar.slice(SINIR.not)); yeni = yeni.filter((b) => !at.has(b)); uyarilar.push(`${at.size} not sınır (${SINIR.not}) nedeniyle atıldı`); }
  if (paket.seviye === "hafif" && yeni.length > SINIR.hafifBulgu) { uyarilar.push(`hafif seviye: ${yeni.length - SINIR.hafifBulgu} bulgu sınır (${SINIR.hafifBulgu}) nedeniyle atıldı`); yeni = yeni.slice(0, SINIR.hafifBulgu); }

  // 3) satır yorumları: not değil, satırı PR diff'inde, en çok 8
  const yorumlar = [];
  for (const b of yeni) {
    if (b.onem === "not") continue;
    if (!satirDiffte(yamalar.get(b._yer.yol), b._yer.satir, b._yer.baslangic)) { b.tabloNotu = "satır diff dışında; yalnız tabloda"; continue; }
    if (yorumlar.length >= SINIR.satirYorumu) { b.sinirDisi = true; b.tabloNotu = "satır yorumu sınırı; yalnız tabloda"; continue; }
    const cok = b._yer.baslangic !== b._yer.satir;
    yorumlar.push({ path: b._yer.yol, line: b._yer.satir, side: "RIGHT", ...(cok ? { start_line: b._yer.baslangic, start_side: "RIGHT" } : {}), body: satirYorumu(b, { repo: paket.repo, pr: paket.pr, dal: depoAcik ? null : paket.meta.headDal }) });
  }
  const tasan = yeni.filter((b) => b.sinirDisi).length;
  if (tasan) uyarilar.push(`${tasan} bulgu satır yorumu sınırı (${SINIR.satirYorumu}) nedeniyle yalnız tabloda`);

  // 4) kapananlar
  const kapanan = [];
  for (const k of new Set(sonuc.kapananlar ?? [])) {
    if (!acikEs.has(k)) { uyarilar.push(`kapananlar: ${k} açık bulgular arasında yok`); continue; }
    if (suruyor.has(k)) { uyarilar.push(`${k} hem bulgu hem kapanan; açık bırakıldı`); continue; }
    kapanan.push(acikEs.get(k));
  }
  const kapananSet = new Set(kapanan.map((b) => b.kimlik));
  const ozetle = (b) => ({ kimlik: b.kimlik, onem: b.onem, kategori: b.kategori, yer: b.yer, baslik: kisalt(temiz(b.baslik), 140), ...(b.yorumId ? { yorumId: b.yorumId } : {}) });
  const hala = durum.open.filter((b) => !kapananSet.has(b.kimlik));
  const acik = [...hala, ...yeni.map(ozetle), ...yeniden.map((b) => ({ ...ozetle(b), ...(imler.has(b.kimlik) ? { yorumId: imler.get(b.kimlik) } : {}) }))];

  // 5) karar tutarlılığı: yalnız güvenli yöne düzeltilir (asla yükseltilmez)
  let karar = sonuc.karar;
  const engel = acik.filter((b) => b.onem === "engelleyici").length;
  const ci = paket.ci.durum;
  if (karar === "onay" && engel) { karar = "degisiklik"; uyarilar.push(`karar onay → degisiklik: ${engel} açık engelleyici var`); }
  else if (karar === "onay" && ci === "kirmizi") { karar = "yorum"; uyarilar.push("karar onay → yorum: head üzerinde CI kırmızı"); }
  else if (karar === "onay" && sonuc.guven < 4) { karar = "yorum"; uyarilar.push("karar onay → yorum: güven 4'ün altında"); }
  else if (karar === "degisiklik" && !engel && ci !== "kirmizi") { karar = "yorum"; uyarilar.push("karar degisiklik → yorum: açık engelleyici ve kırmızı CI yok"); }
  let olay = KARAR[karar].olay;
  if (paket.meta.yazar === BOT && olay !== "COMMENT") { olay = "COMMENT"; uyarilar.push("PR yazarı bot: GitHub kendi PR'ına onay/değişiklik isteğine izin vermez, COMMENT gönderildi"); }

  // 6) tablo ve review
  const tablo = ilkTur
    ? sirala([...yeni, ...yeniden])
    : [...sirala(yeni).map((b) => ({ ...b, imi: "🆕" })), ...yeniden.map((b) => ({ ...b, imi: "🔁 yeniden açıldı:" })),
      ...hala.map((b) => ({ ...b, govde: "", imi: "⏳ açık:" })), ...kapanan.map((b) => ({ ...b, govde: "", imi: "✅ düzeldi:" }))];
  const reviewGerekli = !ayniHead || yeni.length > 0 || yeniden.length > 0 || kapanan.length > 0 || (karar !== durum.lastKarar && karar !== "yorum");
  const plan = { sonuc, karar, tur, ci, head: paket.head, ajan, tarih, tablo, ilkTur, uyarilar, acik: depoAcik };
  const review = reviewGerekli ? { commit_id: paket.head, event: olay, body: reviewGovdesi(plan), comments: yorumlar } : null;

  // 7) kapanan konulara yanıt
  const yanitlar = kapanan.map((b) => ({ kimlik: b.kimlik, yorumId: b.yorumId ?? imler.get(b.kimlik) ?? null, body: `✅ Düzeldi: \`${paket.head.slice(0, 7)}\` ile kapandı.` })).filter((y) => y.yorumId);

  // 8) yeni durum
  const ozet = ayniHead && !reviewGerekli ? `CI ${CI[ci]}: ${kisalt(hucre(sonuc.ozet), 120)}`
    : ilkTur ? `${yeni.length} bulgu` : [`${yeni.length + yeniden.length} yeni`, `${kapanan.length} düzeldi`, `${hala.length} açık`].join(", ");
  // Birleştirme adaylığı (yalnız ön eleme; asıl karar yayından sonra taze GitHub verisiyle verilir)
  const adayEngel = [];
  if (karar !== "onay") adayEngel.push(ci === "kirmizi" ? "CI kırmızı" : "bu turda onay verilmedi");
  else if (olay !== "APPROVE") adayEngel.push("onay review'u gönderilemedi");
  if (sonuc.guven !== 5) adayEngel.push(`güven ${sonuc.guven}/5`);
  if (acik.length) adayEngel.push(`${acik.length} açık bulgu`);
  const yeniDurum = {
    v: 1, lastReviewedSha: paket.head, round: tur, lastKarar: reviewGerekli ? karar : durum.lastKarar ?? karar, lastGuven: sonuc.guven,
    merge: adayEngel.length ? { durum: "yok", sha: paket.head, neden: adayEngel.join("; ") } : { durum: "aday", sha: paket.head },
    lastReviewUrl: durum.lastReviewUrl ?? null, open: acik,
    closed: [...new Set([...durum.closed.filter((k) => !acik.some((b) => b.kimlik === k)), ...kapananSet])].slice(-60),
    ciReported: ci === "kirmizi" ? [...new Set([...(durum.ciReported ?? []), paket.head])].slice(-5) : durum.ciReported ?? [],
    history: [`${tarih} · tur ${tur} · ${KARAR[karar].imi} ${KARAR[karar].ad} · ${ozet}`, ...durum.history].slice(0, SINIR.gecmis),
  };
  return { review, yanitlar, yeniDurum, durumYorumuId: paket.durumYorumuId, ci, tarih, uyarilar, karar, tur, satirYorumu: yorumlar.length, turSiniri: paket.ayar.sinir.tur };
}

/** Yayınlanan review'un satır yorumlarından bulgu → yorum kimliği eşlemesini duruma işler. */
export function yorumKimlikleriniIsle(durum, reviewYorumlari) {
  const es = imlerdenKimlikler(reviewYorumlari);
  return { ...durum, open: durum.open.map((b) => (!b.yorumId && es.has(b.kimlik) ? { ...b, yorumId: es.get(b.kimlik) } : b)) };
}

// ---------------------------------------------------------------- birleştirme
/**
 * Taze veriyle (ham = birlestirmeVerisi) koşulları denetler; hepsi sağlanıyorsa korumalı yoldan birleştirir.
 * → durumun yeni `merge` alanı: { durum: birlestirildi | bekliyor | yok, sha, neden?, mergeSha?, dalSilindi? }
 */
export async function birlestirmeyiDene(api, pr, durum, ham) {
  const paket = paketKur(ham);
  const k = birlestirmeKarari({ pr: ham.pr, durum, ayar: paket.ayar, prSeviye: paket.prSeviye, dosyalar: ham.dosyalar, kontroller: ham.kontroller, durumlar: ham.durumlar, incelemeler: ham.incelemeler });
  const sha = durum.lastReviewedSha;
  if (k.bekle) {
    // Yalnız CI bekleniyorsa ertelenir (iş akışı CI bitince yeniden denetler); başka belirsizlikte sahibe kalır.
    return k.nedenler.includes("CI bekleniyor") ? { durum: "bekliyor", sha, neden: k.nedenler.join("; ") } : { durum: "yok", sha, neden: "birleştirilebilirlik hesaplanamadı" };
  }
  if (!k.birlestir) return { durum: "yok", sha, neden: k.nedenler.join("; ") };
  const dal = ham.pr.head.ref;
  try {
    const r = await api.birlestir({ pr, sha: ham.pr.head.sha, baslik: `${ham.pr.title} (#${pr})`, silinecekDal: silinebilirDal(dal) ? dal : null });
    return { durum: "birlestirildi", sha, mergeSha: r.sha, dalSilindi: r.dalSilindi, ...(r.dalHatasi ? { dalHatasi: r.dalHatasi } : {}) };
  } catch (e) {
    if (e.kod === "KIMLIK HATASI") throw e;
    return { durum: "yok", sha, neden: `GitHub birleştirmeyi reddetti (${kisalt(String(e.message), 160)})` };
  }
}

const birlestirmeGecmisi = (durum, merge, tarih) => (merge.durum === "birlestirildi" ? [`${tarih} · ✅ Birleştirildi \`${String(merge.mergeSha).slice(0, 7)}\`${merge.dalSilindi ? " · dal silindi" : ""}`, ...durum.history].slice(0, SINIR.gecmis) : durum.history);

/**
 * Modelsiz yol (iş akışı, CI bitince): durum "bekliyor" ise ve onaylanan SHA hâlâ head ise koşulları yeniden denetler.
 * Bekleyen birleştirme yoksa hiçbir şey yazmaz.
 */
export async function birlestirDenetle(api, pr, { tarih = tarihTr(), veriAl = birlestirmeVerisi } = {}) {
  const ham = await veriAl(api, pr);
  const yorum = durumYorumuBul(ham.yorumlar);
  const durum = durumCoz(yorum?.body);
  if (!durum || durum.merge?.durum !== "bekliyor") return { birlestirme: "yok", neden: "bekleyen birleştirme yok" };
  if (ham.pr.state !== "open" || ham.pr.merged) return { birlestirme: "yok", neden: "PR açık değil" };
  const merge = await birlestirmeyiDene(api, pr, durum, ham);
  if (merge.durum === "bekliyor") return { birlestirme: "bekliyor", neden: merge.neden };
  const yeni = { ...durum, merge, history: birlestirmeGecmisi(durum, merge, tarih) };
  // Yarış: okuduktan sonra durumu başka bir iş (yeni inceleme turu) yazdıysa "birleşmedi" kaydı onu ezmesin. Birleşme kesin sonuçtur, yine yazılır.
  if (merge.durum !== "birlestirildi" && (await api.get(`repos/${api.depo}/issues/comments/${yorum.id}`)).body !== yorum.body) {
    return { birlestirme: merge.durum, neden: merge.neden, durumYorumu: "bu arada değişti; yazılmadı" };
  }
  const d = await api.yaz("PATCH", `repos/${api.depo}/issues/comments/${yorum.id}`, { body: durumGovdesi(yeni, { ci: ciOzeti(ham.kontroller).durum, tarih, turSiniri: ayarKur(ham.ayar).sinir.tur }) });
  return { birlestirme: merge.durum, ...(merge.mergeSha ? { sha: merge.mergeSha, dalSilindi: merge.dalSilindi } : { neden: merge.neden }), durumYorumu: d.html_url };
}

// ---------------------------------------------------------------- dal güncelleme (ana dal ilerleyince; modelsiz)
/** Ana dal head'inin CI özeti (yok | bekliyor | yesil | kirmizi): check run + commit durumu; kendi işlerimiz sayılmaz. */
async function anaDalCiOku(api, anaDal) {
  const R = `repos/${api.depo}`, ref = anaDal.split("/").map(encodeURIComponent).join("/");
  const [kontroller, durum] = await Promise.all([api.sayfala(`${R}/commits/${ref}/check-runs`, "check_runs"), api.get(`${R}/commits/${ref}/status?per_page=100`)]);
  return birlestirmeCi(kontroller, (durum.statuses ?? []).map((s) => ({ context: s.context, state: s.state }))).durum;
}

/**
 * Modelsiz yol (iş akışı, ana dalın CI'ı yeşil bitince): açık PR'ları en son güncellenenden başlayarak tarar, guncellemeKarari "evet"
 * diyenlerin dalını korumalı dalGuncelle() ile günceller (PR başına en çok bir kez, koşu başına en çok `tavan` PR). Hiçbir durum ya da
 * review yazmaz: güncelleme PR'a yeni commit'tir, olağan inceleme turu (model) yeni head'i inceler. → { guncellenen, anaDalCi, sonuclar }
 */
export async function dallariGuncelle(api, { veriAl = birlestirmeVerisi, tavan = GUNCELLEME_TAVANI } = {}) {
  const R = `repos/${api.depo}`;
  const acik = await api.sayfala(`${R}/pulls?state=open&sort=updated&direction=desc`, null, 3);
  // Ucuz ön eleme (liste verisi); asıl karar taze veriyle guncellemeKarari'da yeniden verilir.
  const adaylar = acik.filter((p) => !p.draft && p.head?.repo?.full_name && p.head.repo.full_name === p.base?.repo?.full_name
    && p.base.ref === p.base.repo?.default_branch && !(p.labels ?? []).some((l) => l.name === "birlestirme-yok")).slice(0, tavan * 3);
  const sonuclar = [];
  let guncellenen = 0, uyarilan = 0, anaDalCi = null;
  if (adaylar.length && /^[\w.-]+(?:\/[\w.-]+)*$/.test(adaylar[0].base.ref)) anaDalCi = await anaDalCiOku(api, adaylar[0].base.ref);
  for (const { number: pr } of adaylar) {
    if (guncellenen + uyarilan >= tavan) { sonuclar.push({ pr, sonuc: "atlandı", neden: `koşu tavanı (${tavan} PR) doldu; sonraki koşuda` }); continue; }
    let k, head;
    try { // tek PR'daki okuma / karşılaştırma hatası koşunun kalanını düşürmez
      const ham = await veriAl(api, pr);
      head = ham.pr.head.sha;
      const anaDal = String(ham.pr.base.ref ?? "");
      if (ham.pr.state !== "open" || ham.pr.draft || anaDal !== ham.pr.base.repo?.default_branch
          || ham.pr.head.repo?.full_name !== api.depo || ham.pr.base.repo?.full_name !== api.depo) {
        sonuclar.push({ pr, sonuc: "atlandı", neden: "PR artık tarama kapsamında değil" });
        continue;
      }
      if (ymlOku(ham.ayar?.incelemeYml).dal_guncelleme === "cakisma_uyarisi") {
        if (anaDalCi !== "yesil") {
          sonuclar.push({ pr, sonuc: "atlandı", neden: "güncel ana dalın CI denetimi yeşil değil" });
          continue;
        }
        if (ham.pr.mergeable !== false || ham.pr.mergeable_state !== "dirty") {
          sonuclar.push({ pr, sonuc: "dokunulmadı", neden: "kesinleşmiş çakışma yok" });
          continue;
        }
        const im = `<!-- ubden-cakisma:${head} -->`;
        if (ham.yorumlar.some((y) => y.user?.login === BOT && y.body?.startsWith(im))) {
          sonuclar.push({ pr, sonuc: "dokunulmadı", neden: "bu commit için çakışma bildirildi" });
          continue;
        }
        await api.yaz("POST", `${R}/issues/${pr}/comments`, { body: `${im}\nAna dalla birleşme çakışması var. PR dalındaki çakışmayı çözünce CI yeniden çalışacak.` });
        uyarilan++;
        sonuclar.push({ pr, sonuc: "uyarı", neden: "ana dalla çakışma PR yorumunda bildirildi" });
        continue;
      }
      let karsilastirma = null;
      if (/^[\w.-]+(?:\/[\w.-]+)*$/.test(anaDal)) {
        const c = await api.get(`${R}/compare/${head}...${anaDal.split("/").map(encodeURIComponent).join("/")}?per_page=1`);
        karsilastirma = { status: c.status, ahead_by: c.ahead_by, files: (c.files ?? []).map((d) => ({ filename: d.filename, previous_filename: d.previous_filename })) };
      }
      k = guncellemeKarari({ pr: ham.pr, durum: durumCoz(durumYorumuBul(ham.yorumlar)?.body), ayar: ayarKur(ham.ayar), kontroller: ham.kontroller, durumlar: ham.durumlar, incelemeler: ham.incelemeler, karsilastirma, anaDalCi });
    } catch (e) {
      if (e.kod === "KIMLIK HATASI") throw e;
      sonuclar.push({ pr, sonuc: "hata", neden: `okunamadı (${kisalt(String(e.message), 160)})` });
      continue;
    }
    if (!k.guncelle) { sonuclar.push({ pr, sonuc: "dokunulmadı", neden: k.neden }); continue; }
    try { await api.dalGuncelle({ pr, sha: head }); }
    catch (e) {
      if (e.kod === "KIMLIK HATASI") throw e;
      sonuclar.push({ pr, sonuc: "reddedildi", neden: `GitHub güncellemeyi reddetti (${kisalt(String(e.message), 160)})` });
      continue;
    }
    guncellenen++;
    sonuclar.push({ pr, sonuc: "güncellendi", neden: `${k.neden}; yeni head olağan inceleme turuyla incelenir` });
  }
  return { guncellenen, anaDalCi, sonuclar };
}

// ---------------------------------------------------------------- yayın
export async function yayinla(api, pr, plan, { veriAl = birlestirmeVerisi } = {}) {
  const R = `repos/${api.depo}`;
  const cikti = { karar: plan.karar, tur: plan.tur, review: null, satirYorumu: 0, cozulen: 0, durumYorumu: null, uyarilar: [...plan.uyarilar] };
  let durum = plan.yeniDurum;
  if (plan.review) {
    let r;
    try { r = await api.yaz("POST", `${R}/pulls/${pr}/reviews`, plan.review); cikti.satirYorumu = plan.review.comments.length; }
    catch (e) {
      if (e.durum !== 422 || !plan.review.comments.length) throw e;
      cikti.uyarilar.push(`satır yorumları reddedildi (${e.message}); review yalnız gövdeyle gönderildi`);
      r = await api.yaz("POST", `${R}/pulls/${pr}/reviews`, { ...plan.review, comments: [] });
    }
    cikti.review = r.html_url;
    durum = { ...durum, lastReviewUrl: r.html_url };
    if (cikti.satirYorumu) durum = yorumKimlikleriniIsle(durum, await api.sayfala(`${R}/pulls/${pr}/reviews/${r.id}/comments`));
  }
  if (plan.yanitlar.length) {
    let konular = new Map();
    try {
      const [sahip, ad] = api.depo.split("/");
      const v = await api.graphql("query($o:String!,$r:String!,$n:Int!){repository(owner:$o,name:$r){pullRequest(number:$n){reviewThreads(first:100){nodes{id isResolved comments(first:1){nodes{databaseId}}}}}}}", { o: sahip, r: ad, n: pr });
      konular = new Map(v.repository.pullRequest.reviewThreads.nodes.map((t) => [t.comments.nodes[0]?.databaseId, t]));
    } catch (e) { cikti.uyarilar.push(`konular okunamadı: ${e.message}`); }
    for (const y of plan.yanitlar) {
      try {
        await api.yaz("POST", `${R}/pulls/${pr}/comments/${y.yorumId}/replies`, { body: y.body });
        const konu = konular.get(y.yorumId);
        if (konu && !konu.isResolved) { await api.graphql("mutation($id:ID!){resolveReviewThread(input:{threadId:$id}){thread{isResolved}}}", { id: konu.id }); cikti.cozulen++; }
      } catch (e) { if (e.kod === "KIMLIK HATASI") throw e; cikti.uyarilar.push(`${y.kimlik} konusu kapatılamadı: ${e.message}`); }
    }
  }
  if (durum.merge?.durum === "aday") {
    const merge = await birlestirmeyiDene(api, pr, durum, await veriAl(api, pr));
    durum = { ...durum, merge, history: birlestirmeGecmisi(durum, merge, plan.tarih) };
  }
  cikti.birlestirme = durum.merge?.durum === "birlestirildi" ? { durum: "birlestirildi", sha: durum.merge.mergeSha, dalSilindi: durum.merge.dalSilindi } : { durum: durum.merge?.durum ?? "yok", neden: durum.merge?.neden ?? null };
  const govde = durumGovdesi(durum, { ci: plan.ci, tarih: plan.tarih, turSiniri: plan.turSiniri });
  const d = plan.durumYorumuId
    ? await api.yaz("PATCH", `${R}/issues/comments/${plan.durumYorumuId}`, { body: govde })
    : await api.yaz("POST", `${R}/issues/${pr}/comments`, { body: govde });
  cikti.durumYorumu = d.html_url;
  return cikti;
}

if (import.meta.url === pathToFileURL(process.argv[1] ?? "").href) {
  const { konum: [depo, prNo, dosya], sec } = argOku(process.argv.slice(2), ["kuru", "birlestir-denetle", "dal-guncelle"]);
  if (sec["dal-guncelle"] === true) {
    if (!depo || prNo !== undefined) { console.error("kullanım: node pr-yayinla.mjs <owner/repo> --dal-guncelle"); process.exit(2); }
    try {
      const r = await dallariGuncelle(istemci(depo, { yazma: true }));
      console.log([`ubden-inceleme-guncelle: ${r.guncellenen} PR güncellendi · ana dal CI: ${r.anaDalCi ?? "-"}`, ...r.sonuclar.map((s) => `- #${s.pr}: ${s.sonuc} — ${s.neden}`)].join("\n"));
      process.exit(0);
    } catch (e) { console.error(gizle(e.message)); process.exit(e.kod === "KIMLIK HATASI" ? 4 : 1); }
  }
  const denetle = sec["birlestir-denetle"] === true;
  if (!depo || !/^\d+$/.test(prNo ?? "") || (!dosya && !denetle) || (dosya && denetle)) { console.error("kullanım: node pr-yayinla.mjs <owner/repo> <pr> <sonuc.json> [--kuru] [--veri <ham.json>] [--ajan <ad>]\n         node pr-yayinla.mjs <owner/repo> <pr> --birlestir-denetle"); process.exit(2); }
  if (denetle) {
    try { console.log(JSON.stringify(await birlestirDenetle(istemci(depo, { yazma: true }), Number(prNo)))); process.exit(0); }
    catch (e) { console.error(gizle(e.message)); process.exit(e.kod === "KIMLIK HATASI" ? 4 : 1); }
  }
  try {
    let sonuc;
    try { sonuc = JSON.parse(readFileSync(dosya, "utf8").replace(/^﻿/, "")); } catch (e) { console.error(`SEMA HATASI: ${dosya} okunamadı ya da JSON değil (${e.message})`); process.exit(2); }
    const hatalar = dogrula(sonuc);
    if (hatalar.length) { console.error(`SEMA HATASI (${hatalar.length}):\n- ${hatalar.join("\n- ")}`); process.exit(2); }
    const api = sec.veri ? null : istemci(depo, { yazma: !sec.kuru });
    const ham = sec.veri ? JSON.parse(readFileSync(sec.veri, "utf8")) : await topla(api, Number(prNo), { gunluk: false });
    if (ham.pr.number !== Number(prNo) || ham.repo.toLowerCase() !== depo.toLowerCase()) { console.error("SEMA HATASI: veri başka bir PR'a ait"); process.exit(2); }
    if (ham.pr.state !== "open" || ham.pr.merged) { console.error("PR KAPALI: yayınlanmadı"); process.exit(1); }
    const paket = paketKur(ham);
    if (sonuc.head !== paket.head) { console.error(`HEAD DEGISTI: paket ${sonuc.head.slice(0, 7)}, şimdi ${paket.head.slice(0, 7)}. Yayınlanmadı; yeni paketle yeniden incele.`); process.exit(3); }
    const plan = planla(sonuc, paket, { ajan: sec.ajan ?? process.env.UBDEN_INCELEME_AJAN ?? process.env.PAPERCLIP_AGENT_NAME ?? "ubden-codepilot" });
    if (sec.kuru || !api?.yazma) {
      console.log(JSON.stringify({ kuru: true, karar: plan.karar, tur: plan.tur, uyarilar: plan.uyarilar, birlestirme: plan.yeniDurum.merge.durum === "aday" ? { durum: "aday", not: "yayında taze GitHub verisiyle denetlenir" } : plan.yeniDurum.merge, review: plan.review, yanitlar: plan.yanitlar, durumYorumu: { id: plan.durumYorumuId, body: durumGovdesi(plan.yeniDurum, plan) } }, null, 1));
    } else console.log(JSON.stringify(await yayinla(api, Number(prNo), plan)));
  } catch (e) {
    console.error(gizle(e.message));
    process.exit(e.kod === "KIMLIK HATASI" ? 4 : 1);
  }
}
