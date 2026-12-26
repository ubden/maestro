# -*- coding: utf-8 -*-
"""maestro-tur-ozet: panelin tur günlüğünün (~/.local/state/maestro/turlar.jsonl, panel/tur_gunlugu.py) özeti.

  maestro-tur-ozet [--saat 24] [--json] [--dosya YOL]

Verir: tur sayısı ve kaynak dağılımı, niyet yolu (yerel hızlı yol / llm), ilk ses ve toplam sürenin p50/p95'i (sözün
alınmasından; kuyruk beklemesi dahil), hata ve iptal oranı, kart sayıları ve en yavaş 5 turun TÜRÜ (söz metni günlükte yok).
Doğal konuşma (2026-12-01): sese hazırlama isabetleri, ara söz sayısı/kategorisi, araya girme (kısma, geri açma = yanlış
alarm, doğrulanmış kesinti, tepki ms), erken kesme, konuşulan süre p50/p90, ekran bloğu (konusma alanı; ek satırlar turuna
eklenir).
Gecikme yüzdelikleri yalnız sahibin başlattığı turlardan hesaplanır: kendiliğinden turlar ve oturum kapanış turu sayılır ama
gecikmeye girmez. Yüzdelik en yakın sıra yöntemiyle (nearest-rank).
"""
import argparse
import collections
import json
import math
import os
import sys
import time

VARSAYILAN_YOL = os.path.join(os.path.expanduser("~"), ".local", "state", "maestro", "turlar.jsonl")
GECIKMESIZ = ("kendiliginden", "kapanis")


TOPLANAN = ("kisma", "geri_acma", "kesinti", "ara_soz", "ekran", "uslup")


def ekleri_birlestir(satirlar):
    """Ek satırları ({"ek": true, "ts": <turun ts'i>}: ses tur bittikten sonra gelen kısma/kesinti) turlarına ekler; sayılar
    toplanır, ilk tepki/duyulan süre korunur, erken kesme birleşir. Turu bulunamayan ek satır atılır."""
    turlar, ekler = [], []
    for s in satirlar:
        (ekler if s.get("ek") else turlar).append(s)
    ts = {round(float(s["ts"]), 3): s for s in turlar}
    for e in ekler:
        t = ts.get(round(float(e["ts"]), 3))
        if t is None:
            continue
        for k in TOPLANAN:
            if isinstance(e.get(k), int):
                t[k] = int(t.get(k) or 0) + e[k]
        for k in ("tepki_ms", "duyulan_sn"):
            if e.get(k) is not None and t.get(k) is None:
                t[k] = e[k]
        if e.get("erken_kesme"):
            t["erken_kesme"] = True
    return turlar


def oku(yol=VARSAYILAN_YOL, baslangic=0.0):
    """Döndürülmüş dosya (.1) dahil, baslangic'tan (epoch) yeni satırlar; bozuk satır atlanır; ek satırlar turlarına eklenir."""
    satirlar = []
    for y in (yol + ".1", yol):
        try:
            f = open(y, encoding="utf-8")
        except OSError:
            continue
        with f:
            for s in f:
                try:
                    j = json.loads(s)
                except ValueError:
                    continue
                if isinstance(j, dict) and isinstance(j.get("ts"), (int, float)) and j["ts"] >= baslangic:
                    satirlar.append(j)
    satirlar.sort(key=lambda x: x["ts"])
    return ekleri_birlestir(satirlar)


def konusma_ozeti(satirlar):
    """Doğal konuşma ölçümü (2026-12-01; belgeler/arastirma/dogal-konusma.md (D)): süzgeç isabetleri, ara söz, araya girme (kısma,
    geri açma, doğrulanmış kesinti, yanlış kesinti oranı, tepki), erken kesme, konuşulan süre, ekran bloğu."""
    sesli = [s for s in satirlar if s.get("sesli") and s.get("kaynak") not in GECIKMESIZ]
    norm = collections.Counter()
    ara_kat = collections.Counter()
    for s in satirlar:
        for k, v in (s.get("norm_isabet") or {}).items():
            if isinstance(v, int):
                norm[k] += v
        for k, v in (s.get("ara_kategori") or {}).items():
            if isinstance(v, int):
                ara_kat[k] += v
    toplam = {k: sum(int(s.get(k) or 0) for s in satirlar) for k in TOPLANAN}
    ara = [int(s.get("ara_soz") or 0) for s in sesli]
    erken = sum(1 for s in sesli if s.get("erken_kesme"))
    return {
        "sesli_tur": len(sesli), "norm_isabet": dict(norm.most_common()), "norm_turu": sum(1 for s in sesli if s.get("norm_isabet")),
        "ara_soz": {"toplam": toplam["ara_soz"], "tur_basina": round(sum(ara) / len(ara), 2) if ara else None,
                    "en_cok": max(ara) if ara else None, "kategori": dict(ara_kat)},
        "kisma": toplam["kisma"], "geri_acma": toplam["geri_acma"], "kesinti": toplam["kesinti"],
        "yanlis_kesinti_orani": round(toplam["geri_acma"] / toplam["kisma"], 3) if toplam["kisma"] else None,
        "tepki_ms": _dagilim(s.get("tepki_ms") for s in satirlar),
        "erken_kesme": erken, "erken_kesme_orani": round(erken / len(sesli), 3) if sesli else None,
        "konusma_sn": dict(_dagilim(s.get("konusma_sn") for s in sesli),
                           p90=yuzdelik([s.get("konusma_sn") for s in sesli], 90)), "ekran": toplam["ekran"],
        "uslup": toplam["uslup"], "uslup_turu": sum(1 for s in satirlar if s.get("uslup")),
    }


def yuzdelik(degerler, p):
    """En yakın sıra yöntemi: p ∈ (0, 100]. Boşsa None."""
    d = sorted(x for x in degerler if isinstance(x, (int, float)))
    if not d:
        return None
    k = max(1, math.ceil(p / 100.0 * len(d)))
    return round(d[k - 1], 2)


def _dagilim(degerler):
    d = [x for x in degerler if isinstance(x, (int, float))]
    return {"n": len(d), "p50": yuzdelik(d, 50), "p95": yuzdelik(d, 95), "en_cok": round(max(d), 2) if d else None}


def arac_ozeti(satirlar, en_cok=8):
    """Turların araç süreleri (2026-12-02 denetimi; satırda "araclar" varsa): ad başına sayı, p50, en çok; en yavaş çağrılar."""
    ad = collections.defaultdict(list)
    tek = []
    for s in satirlar:
        for k in s.get("araclar") or ():
            if isinstance(k, dict) and isinstance(k.get("sn"), (int, float)):
                ad[str(k.get("ad") or "?")].append(k["sn"])
                tek.append((k["sn"], s.get("an"), str(k.get("ad") or "?"), bool(k.get("hata"))))
    tablo = sorted(({"ad": a, "n": len(v), "p50": yuzdelik(v, 50), "en_cok": round(max(v), 2)} for a, v in ad.items()),
                   key=lambda x: -x["en_cok"])[:en_cok]
    tek.sort(key=lambda x: -x[0])
    return {"ad": tablo, "en_yavas": [{"sn": round(x[0], 2), "an": x[1], "ad": x[2], "hata": x[3]} for x in tek[:5]]}


def ozet(satirlar, saat=24, simdi=None):
    simdi = time.time() if simdi is None else simdi
    n = len(satirlar)
    kaynak = collections.Counter(s.get("kaynak") or "?" for s in satirlar)
    yol = collections.Counter(s.get("niyet_yolu") or "?" for s in satirlar)
    olcu = [s for s in satirlar if s.get("kaynak") not in GECIKMESIZ]
    yol_bazinda = {}
    for y in ("yerel", "llm"):
        g = [s for s in olcu if s.get("niyet_yolu") == y]
        yol_bazinda[y] = {"tur": len(g), "ilk_ses": _dagilim(s.get("ilk_ses_sn") for s in g),
                          "toplam": _dagilim(s.get("toplam_sn") for s in g)}
    kart = collections.Counter()
    for s in satirlar:
        for k, v in (s.get("kart") or {}).items():
            if isinstance(v, int):
                kart[k] += v
    hata = sum(1 for s in satirlar if s.get("hata"))
    iptal = sum(1 for s in satirlar if s.get("iptal"))
    yavas = sorted((s for s in olcu if isinstance(s.get("toplam_sn"), (int, float))), key=lambda s: -s["toplam_sn"])[:5]
    return {
        "saat": saat, "tur": n, "kaynak": dict(kaynak), "niyet_yolu": dict(yol),
        "yerel_orani": round(yol.get("yerel", 0) / n, 3) if n else None,
        "ilk_ses": _dagilim(s.get("ilk_ses_sn") for s in olcu), "ilk_metin": _dagilim(s.get("ilk_metin_sn") for s in olcu),
        "toplam": _dagilim(s.get("toplam_sn") for s in olcu), "kuyruk": _dagilim(s.get("kuyruk_sn") for s in olcu),
        "yol_bazinda": yol_bazinda,
        "hata": hata, "hata_orani": round(hata / n, 3) if n else None, "iptal": iptal,
        "hata_kodlari": dict(collections.Counter(s.get("kod") or "?" for s in satirlar if s.get("hata"))),
        "kart": dict(kart), "arac": sum(int(s.get("arac") or 0) for s in satirlar),
        "kartsiz_arac": sum(int(s.get("kartsiz") or 0) for s in satirlar),
        "en_yavas": [{"an": s.get("an"), "kaynak": s.get("kaynak"), "cihaz": s.get("cihaz"), "niyet_yolu": s.get("niyet_yolu"),
                      "niyet": s.get("niyet"), "sesli": s.get("sesli"), "arac": s.get("arac"), "alt_ajan": s.get("alt_ajan"),
                      "kart": (s.get("kart") or {}).get("istek", 0), "kuyruk_sn": s.get("kuyruk_sn"), "ilk_ses_sn": s.get("ilk_ses_sn"),
                      "toplam_sn": s.get("toplam_sn"), "hata": s.get("hata"), "kod": s.get("kod")} for s in yavas],
        "konusma": konusma_ozeti(satirlar),
        "araclar": arac_ozeti(satirlar),
    }


def _sn(x):
    return "-" if x is None else ("%.2f sn" % x)


def metin(o):
    s = ["Tur özeti · son %s saat" % o["saat"]]
    if not o["tur"]:
        s.append("Kayıtlı tur yok.")
        return "\n".join(s)
    s.append("Tur: %d (%s)" % (o["tur"], ", ".join("%s %d" % kv for kv in sorted(o["kaynak"].items(), key=lambda kv: -kv[1]))))
    s.append("Yol: %s; yerel oranı %%%d" % (", ".join("%s %d" % kv for kv in sorted(o["niyet_yolu"].items())), round(100 * (o["yerel_orani"] or 0))))
    for ad, k in (("İlk ses", "ilk_ses"), ("İlk metin", "ilk_metin"), ("Toplam", "toplam"), ("Kuyruk", "kuyruk")):
        d = o[k]
        s.append("%s: p50 %s · p95 %s · en çok %s (n=%d)" % (ad, _sn(d["p50"]), _sn(d["p95"]), _sn(d["en_cok"]), d["n"]))
    for y in ("yerel", "llm"):
        d = o["yol_bazinda"][y]
        if d["tur"]:
            s.append("  %s: %d tur · ilk ses p50 %s p95 %s · toplam p50 %s p95 %s" % (
                y, d["tur"], _sn(d["ilk_ses"]["p50"]), _sn(d["ilk_ses"]["p95"]), _sn(d["toplam"]["p50"]), _sn(d["toplam"]["p95"])))
    s.append("Hata: %d (%%%.1f)%s · iptal: %d" % (o["hata"], 100 * (o["hata_orani"] or 0),
                                                ("; " + ", ".join("%s %d" % kv for kv in o["hata_kodlari"].items())) if o["hata_kodlari"] else "",
                                                o["iptal"]))
    k = o["kart"]
    s.append("Araç: %d (kartsız %d) · kart: istek %d, izin %d, oto %d, ret %d, süre %d" % (
        o["arac"], o["kartsiz_arac"], k.get("istek", 0), k.get("izin", 0), k.get("oto", 0), k.get("ret", 0), k.get("sure", 0)))
    kn = o.get("konusma") or {}
    if kn.get("sesli_tur"):
        a = kn["ara_soz"]
        s.append("Sesli tur: %d · konuşulan süre p50 %s · p90 %s" % (kn["sesli_tur"], _sn(kn["konusma_sn"]["p50"]), _sn(kn["konusma_sn"]["p90"])))
        s.append("Sese hazırlama: %d turda isabet%s" % (kn["norm_turu"], (" (" + ", ".join("%s %d" % kv for kv in list(kn["norm_isabet"].items())[:8]) + ")")
                                                       if kn["norm_isabet"] else ""))
        s.append("Ara söz: %d (tur başına %s, en çok %s)%s · ekran bloğu: %d" % (
            a["toplam"], a["tur_basina"], a["en_cok"], (" · " + ", ".join("%s %d" % kv for kv in sorted(a["kategori"].items()))) if a["kategori"] else "",
            kn["ekran"]))
        t = kn["tepki_ms"]
        s.append("Araya girme: kısma %d, geri açma %d (yanlış alarm %s), kesinti %d · tepki p50 %s ms · erken kesme %d (%%%d)" % (
            kn["kisma"], kn["geri_acma"], "-" if kn["yanlis_kesinti_orani"] is None else "%%%d" % round(100 * kn["yanlis_kesinti_orani"]),
            kn["kesinti"], "-" if t["p50"] is None else int(t["p50"]), kn["erken_kesme"], round(100 * (kn["erken_kesme_orani"] or 0))))
    if kn.get("uslup"):
        s.append("Üslup ihlali: %d (%d turda; \"… yeter\", \"söyleyin\", \"sen\"; ayrıntı panel günlüğünde \"üslup ihlali\")" % (kn["uslup"], kn["uslup_turu"]))
    ar = o.get("araclar") or {}
    if ar.get("en_yavas"):
        s.append("En yavaş araç çağrıları: " + " · ".join("%s %s (%s)%s" % ((x["an"] or "")[11:19], x["ad"], _sn(x["sn"]), " HATA" if x["hata"] else "")
                                                            for x in ar["en_yavas"]))
        s.append("Araç süreleri: " + " · ".join("%s n=%d p50 %s en çok %s" % (x["ad"], x["n"], _sn(x["p50"]), _sn(x["en_cok"])) for x in ar["ad"]))
    if o["en_yavas"]:
        s.append("En yavaş turlar:")
        for x in o["en_yavas"]:
            s.append("  %s · %s%s · %s%s · %s araç, %s kart · kuyruk %s · ilk ses %s · toplam %s%s" % (
                (x["an"] or "")[11:19], x["kaynak"], (" (%s)" % x["cihaz"]) if x.get("cihaz") else "", x["niyet_yolu"],
                (" " + x["niyet"]) if x.get("niyet") else "", x["arac"], x["kart"], _sn(x["kuyruk_sn"]), _sn(x["ilk_ses_sn"]),
                _sn(x["toplam_sn"]), " · HATA " + str(x.get("kod") or "") if x.get("hata") else ""))
    return "\n".join(s)


def ana(argv=None, cikis=None):
    cikis = cikis or sys.stdout
    a = argparse.ArgumentParser(prog="maestro-tur-ozet", description=__doc__.split("\n\n")[0])
    a.add_argument("--saat", type=float, default=24.0, help="son kaç saat (varsayılan 24)")
    a.add_argument("--json", action="store_true", help="JSON çıktı")
    a.add_argument("--dosya", default=os.environ.get("MAESTRO_TUR_GUNLUGU_DOSYA") or VARSAYILAN_YOL)
    g = a.parse_args(argv)
    if g.saat <= 0:
        print("--saat pozitif olmalı", file=sys.stderr)
        return 2
    simdi = time.time()
    o = ozet(oku(g.dosya, simdi - g.saat * 3600), saat=g.saat if g.saat % 1 else int(g.saat), simdi=simdi)
    print(json.dumps(o, ensure_ascii=False, indent=1) if g.json else metin(o), file=cikis)
    return 0


if __name__ == "__main__":
    sys.exit(ana())
