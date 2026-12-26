#!/usr/bin/env python3
"""Hafıza sınavı: doğal Türkçe sorular; arama beklenen kaydı ilk 1 ve ilk 3 sonuçta veriyor mu, ne kadar sürüyor.

İki soru dosyası vardır; hangisinin koştuğu raporun ilk satırında ve --json çıktısında ("sinav", "veri") yazar:
  özel    : ~/maestro/.claude/basvuru/hafiza_sinav-ozel.json (0600). Bu kurulumun gerçek kayıtlarına bağlı sorular; açık depoda
            yoktur. Varsa o koşar ve gerçek arşivde arar; yalnız okur, sayaçlara dokunmaz.
  uydurma : bu dosyanın yanındaki hafiza_sinav.json. Özel dosya yoksa o koşar. Kayıtlarını kendi taşır: geçici klasörde ayrı bir
            arşive yazılır ve iş bitince silinir; kurulumun hafızasına ve S3'e dokunulmaz.
Biçim: {"sorular": [{"soru", "beklenen": [kimlik] ve/veya "baslik": başlık parçası ya da listesi (biri yeter)}],
        "kayitlar": [{"baslik", "metin", "etiket", "tur", "koken", "durum", "gun" (kaç gün önce yazıldı), "kullanim"}],   (isteğe bağlı)
        "es_anlam": kayıtlarla kullanılacak MAESTRO_HAFIZA_ES_ANLAM değeri}
Beklenen kayıt arşivde yoksa (silinmiş, birleştirilmiş) soru sayılmaz ve "atlanan" diye raporlanır: veri dosyası güncellenmeli.

Kullanım: `maestro-hafiza sinav [--json]` (ilk-3 eşiğin altındaysa çıkış 1); gece bakımı da koşar ve sonucu günlüğe yazar.
Eski ve yeni aramayı aynı soruyla ölçmek: hafiza_sinav.py --lib <hafiza.py'nin klasörü> [--veri <dosya>] [--tekrar N] [--json]"""
import argparse, contextlib, importlib.util, json, os, re, shutil, sys, tempfile, time

BURA = os.path.dirname(os.path.abspath(__file__))
VERI = os.path.join(BURA, "hafiza_sinav.json")
OZEL_AD = ".claude/basvuru/hafiza_sinav-ozel.json"
ESIK_ILK3 = 0.90


class Sorular(list):
    """Soru listesi; hangi sınav olduğu (ad: özel | uydurma | dosya), dosyanın yolu ve varsa taşıdığı kayıtlar."""
    ad, yol, kayitlar, es_anlam = "dosya", "", (), ""


def ozel_yol():
    return os.path.join(os.environ.get("MAESTRO_CALISMA") or os.path.expanduser("~/maestro"), *OZEL_AD.split("/"))


def yukle(yol=None):
    """Verilen dosya; verilmezse özel sınav, o da yoksa uydurma sınav. Var olan dosya okunamazsa ötekine DÜŞÜLMEZ, hata verilir:
    bozuk özel dosya yüzünden gerçek arşiv sessizce sınanmadan kalmasın."""
    ad = "dosya"
    if not yol:
        ad, yol = ("özel", ozel_yol()) if os.path.lexists(ozel_yol()) else ("uydurma", VERI)
    try:
        with open(yol, encoding="utf-8") as f:
            j = json.load(f)
    except (OSError, ValueError) as e:
        sys.exit("hafıza sınavı (%s) okunamadı: %s (%s)" % (ad, yol, type(e).__name__))
    j = j if isinstance(j, dict) else {"sorular": j}
    s = Sorular(x for x in j.get("sorular") or [] if isinstance(x, dict) and x.get("soru") and (x.get("beklenen") or x.get("baslik")))
    s.ad, s.yol, s.kayitlar, s.es_anlam = ad, yol, j.get("kayitlar") or (), j.get("es_anlam") or ""
    return s


def _duz(s):
    s = str(s or "").replace("İ", "i").replace("I", "ı").lower().translate(str.maketrans("çğıöşüâîû", "cgiosuaiu"))
    return " ".join(re.sub(r"[^a-z0-9]+", " ", s).split())


# ---------------------------------------------------------------- uydurma kayıtlar: geçici arşiv
def hafiza_yukle(klasor=BURA):
    """klasör'deki hafiza.py, AYRI bir modül olarak: yolları kendine aittir, çağıranın (gece bakımı) hafızası değişmez."""
    spec = importlib.util.spec_from_file_location("hafiza_sinanan", os.path.join(klasor, "hafiza.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def _yasak(*a, **k):
    raise RuntimeError("uydurma sınav soğuk arşive gitmez")


@contextlib.contextmanager
def gecici_arsiv(sorular, klasor=BURA):
    """Dosyanın kayıtlarıyla kurulmuş geçici arşiv. Verir: (bağlantı, ara). Kimlik ve sıra her koşuda aynıdır."""
    m, tmp = hafiza_yukle(klasor), tempfile.mkdtemp(prefix="hafiza-sinav-")
    c = None
    try:
        m.yollari_kur(tmp)
        m.rclone = _yasak
        if hasattr(m, "ozel_es_anlam"):                    # kurulumun kendi eş adları uydurma sınava karışmaz
            m.ES_GRUPLAR = m._es_hazirla(sorular.es_anlam)
        c = m.db()
        for n, k in enumerate(sorular.kayitlar, 1):
            an = time.strftime("%Y-%m-%d 12:00", time.localtime(time.time() - k.get("gun", 0) * 86400))
            kimlik = "uydurma-%s-%06d" % (re.sub(r"\s+", "-", _duz(k["baslik"]))[:32].strip("-"), n)
            m.dizine_yaz(c, {"id": kimlik, "baslik": k["baslik"], "tur": k.get("tur", "bilgi"), "etiketler": k.get("etiket", ""),
                             "ozet": (k.get("ozet") or k["metin"].split("\n")[0])[:240], "durum": k.get("durum", ""),
                             "kaynak_turu": k.get("koken", ""), "olusturma": an, "guncelleme": an}, k["metin"])
            c.execute("UPDATE kayit SET kullanim=? WHERE id=?", (k.get("kullanim", 0), kimlik))
        c.commit()
        yield c, lambda q, n: m.arama(c, q, n, esnek=True)[0]
    finally:
        if c is not None:
            c.close()
        shutil.rmtree(tmp, ignore_errors=True)


# ---------------------------------------------------------------- ölçüm
def kos(c, ara, sorular, klasor=BURA, tekrar=1):
    """`ara(soru, 3)` → arşiv satırları (ilk sütun kimlik). Döner: sayılar, oranlar, gecikme ve kaçanlar.
    Sorular kayıtlarını kendi taşıyorsa (uydurma sınav) c ve ara kullanılmaz; klasör'deki hafiza.py geçici arşivde koşar."""
    if getattr(sorular, "kayitlar", None):
        with gecici_arsiv(sorular, klasor) as (c, ara):
            return _olc(c, ara, sorular, tekrar)
    return _olc(c, ara, sorular, tekrar)


def _olc(c, ara, sorular, tekrar):
    kayitlar = dict(c.execute("SELECT id, baslik FROM kayit").fetchall())
    duz = {i: _duz(b) for i, b in kayitlar.items()}
    sayilan = ilk1 = ilk3 = 0
    atlanan, kacan3, kacan1, sureler = [], [], [], []
    for s in sorular:
        beklenen = [i for i in s.get("beklenen") or [] if i in kayitlar]
        for baslik in [s["baslik"]] if isinstance(s.get("baslik"), str) else s.get("baslik") or []:
            parca = _duz(baslik)
            beklenen += [i for i, b in duz.items() if parca and parca in b and i not in beklenen]
        if not beklenen:
            atlanan.append(s["soru"])
            continue
        sayilan += 1
        for n in range(max(1, tekrar)):
            t = time.perf_counter()
            r = ara(s["soru"], 3)
            sureler.append(1000 * (time.perf_counter() - t))
            if n == 0:
                gelen = [x[0] for x in r][:3]
        sira = next((n for n, g in enumerate(gelen, 1) if g in beklenen), 0)
        ilk1 += sira == 1
        ilk3 += sira >= 1
        kayit = {"soru": s["soru"], "beklenen": [kayitlar[i] for i in beklenen][:2], "gelen": [kayitlar.get(g, g) for g in gelen], "sira": sira}
        if not sira:
            kacan3.append(kayit)
        elif sira > 1:
            kacan1.append(kayit)
    sureler.sort()
    yuzdelik = lambda p: round(sureler[min(len(sureler) - 1, int(p * len(sureler)))], 2) if sureler else 0.0  # noqa: E731
    return {"sinav": getattr(sorular, "ad", "dosya"), "veri": getattr(sorular, "yol", ""),
            "toplam": len(sorular), "sayilan": sayilan, "atlanan": atlanan, "ilk1": ilk1, "ilk3": ilk3,
            "oran1": round(ilk1 / sayilan, 3) if sayilan else 0.0, "oran3": round(ilk3 / sayilan, 3) if sayilan else 0.0,
            "gecikme_ms": {"ortanca": yuzdelik(0.5), "p95": yuzdelik(0.95)}, "ilk3_disi": kacan3, "ilk1_disi": kacan1}


ACIKLAMA = {"özel": "gerçek arşivde", "uydurma": "bu kuruluma özel sınav yok; uydurma kayıtlar, geçici arşivde"}


def rapor(s, esik=ESIK_ILK3, kisa=False):
    gecti = s["sayilan"] and s["oran3"] >= esik
    ad = s.get("sinav", "dosya")
    satirlar = ["koşan sınav: %s%s · %s" % (ad, " (%s)" % ACIKLAMA[ad] if ad in ACIKLAMA else "", s.get("veri") or "-"),
                "hafıza sınavı: %d soru (sayılan %d, atlanan %d) · ilk-1 %%%d (%d) · ilk-3 %%%d (%d) · eşik ilk-3 %%%d: %s" % (
        s["toplam"], s["sayilan"], len(s["atlanan"]), round(100 * s["oran1"]), s["ilk1"], round(100 * s["oran3"]), s["ilk3"],
        round(100 * esik), "GEÇTİ" if gecti else "KALDI")]
    if s.get("gecikme_ms"):
        satirlar.append("arama süresi: ortanca %.1f ms, p95 %.1f ms" % (s["gecikme_ms"]["ortanca"], s["gecikme_ms"]["p95"]))
    if s["ilk3_disi"]:
        satirlar.append("ilk 3'te yok:")
        satirlar += ["  - \"%s\" → beklenen: %s; gelen: %s" % (k["soru"], " | ".join(k["beklenen"]), " | ".join(k["gelen"]) or "-")
                     for k in s["ilk3_disi"]]
    if s["ilk1_disi"] and not kisa:
        satirlar.append("ilk sırada değil (ilk 3'te):")
        satirlar += ["  - \"%s\" → %d. sırada; ilk: %s" % (k["soru"], k["sira"], k["gelen"][0]) for k in s["ilk1_disi"]]
    if s["atlanan"]:
        satirlar.append("atlanan (beklenen kayıt arşivde yok; soru dosyası güncellenmeli): " + "; ".join(s["atlanan"][:10]))
    return "\n".join(satirlar)


def ana(argv=None):
    p = argparse.ArgumentParser(description="Hafıza sınavı: verilen klasördeki hafiza.py ile (varsayılan: bu dosyanın yanındaki).")
    p.add_argument("--lib", default=BURA, help="sınanacak hafiza.py'nin klasörü")
    p.add_argument("--veri", help="soru dosyası (varsayılan: özel sınav, yoksa uydurma)")
    p.add_argument("--tekrar", type=int, default=1, help="her soru kaç kez aransın (süre ölçümü)")
    p.add_argument("--esik", type=float, default=ESIK_ILK3)
    p.add_argument("--json", action="store_true")
    a = p.parse_args(argv)
    sorular = yukle(a.veri)
    c = ara = None
    if not sorular.kayitlar:
        m = hafiza_yukle(a.lib)
        if not os.path.isfile(m.DB):
            sys.exit("hafıza arşivi yok: " + m.DB)
        c = m.db()
        ara = lambda q, n: m.arama(c, q, n, esnek=True)[0]  # noqa: E731
    s = kos(c, ara, sorular, a.lib, a.tekrar)
    s["esik_ilk3"] = a.esik
    print(json.dumps(s, ensure_ascii=False, indent=1) if a.json else rapor(s, a.esik))
    return 0 if s["sayilan"] and s["oran3"] >= a.esik else 1


if __name__ == "__main__":
    sys.exit(ana())
