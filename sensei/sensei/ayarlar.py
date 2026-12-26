"""Ayarlar sayfasının seçenekleri ve ayar.json ile eşlemesi (saf mantık, Pillow'suz; sayfa: sayfalar/ayar.py).

Her işlev ayar sözlüğünü okur ve ayar.json'a yazılacak DEĞİŞİKLİK sözlüğünü döndürür (uygulama.ayar_degistir
yazar ve yeniden başlatmadan uygular). Parola, PIN gibi gizli değerler buradan geçmez.
"""

import re

DONGU_KIPLERI = (("yuz", "YALNIZ YÜZ"), ("yuz_saat", "YÜZ + SAAT"), ("saat", "YALNIZ SAAT"))
YUZ_SN = (5, 10, 15, 20, 30, 45, 60, 90, 120)          # yüz evresi (5-120 sn)
SAAT_SN = (3, 5, 10, 15, 20, 30, 45, 60)               # saat evresi (3-60 sn)
DONUS_SN = (0, 30, 60, 120, 300, 600)                  # elle gezinmeden sonra yüze dönüş (0 = dönme)
REPLIK_ARALIK = (("15 sn", [12, 18]), ("30 sn", [25, 40]), ("1 dk", [50, 70]), ("2 dk", [100, 140]),
                 ("5 dk", [240, 360]))                  # varsayılan ~30 sn
GOZ_AYARLARI = (("goz_parilti", "PARILTI"), ("goz_kas", "KAŞ"), ("goz_paralaks", "PARALAKS"),
                ("goz_nefes", "NEFES"))
SAAT_DILIMLERI = ("Europe/Istanbul", "Europe/Berlin", "UTC")
MIK_DUYARLILIK = (("dusuk", "DÜŞÜK", 8), ("orta", "ORTA", 12), ("yuksek", "YÜKSEK", 16))   # 0.7.1 (ses istemcisiyle aynı)


def saat_dilimleri(simdiki=""):
    """Saat dilimi seçenekleri; cihazın o anki dilimi listede yoksa başa eklenir (dönüş yolu kaybolmasın)."""
    if not simdiki or simdiki in SAAT_DILIMLERI or not re.fullmatch(r"[A-Za-z][\w+-]*(/[\w+-]+)*", simdiki, re.ASCII):
        return SAAT_DILIMLERI
    return (simdiki,) + SAAT_DILIMLERI


def sure_etiket(sn):
    sn = int(sn)
    if sn <= 0:
        return "dönme"
    if sn < 60:
        return f"{sn} sn"
    return f"{sn // 60} dk" + (f" {sn % 60} sn" if sn % 60 else "")


def _yakin(degerler, deger):
    """degerler içinde değere en yakın olanın sırası."""
    try:
        deger = float(deger)
    except (TypeError, ValueError):
        return 0
    return min(range(len(degerler)), key=lambda i: (abs(degerler[i] - deger), i))


def adimla(degerler, deger, yon):
    """Listedeki bir sonraki (yon=+1) ya da önceki (-1) değer; uçta kalır."""
    i = _yakin(degerler, deger) + (1 if yon > 0 else -1)
    return degerler[max(0, min(len(degerler) - 1, i))]


# ---------------------------------------------------------------- ekran döngüsü

def dongu_oku(ayar):
    """(kip, yuz_sn, saat_sn, donus_sn). Eski "saat 0 = hep yüz" ayarı yalnız yüz olarak görünür."""
    kip = ayar.get("yuz_dongu_kip", "yuz")
    kip = kip if kip in dict(DONGU_KIPLERI) else "yuz"
    yuz_sn = ayar.get("yuz_dongu_yuz_sn", 10)
    saat_sn = ayar.get("yuz_dongu_saat_sn", 5)
    if kip == "yuz_saat" and (not saat_sn or not yuz_sn):
        kip = "yuz"
    return kip, yuz_sn, saat_sn, ayar.get("bekleme_donus_sn", 120) or 0


def dongu_kip(ayar, kip):
    """Kip seçimi. Yüz + saat seçilince süre 0 kalmışsa (eski "hep yüz" ayarı) 5 sn'ye döner."""
    if kip not in dict(DONGU_KIPLERI):
        raise ValueError(kip)
    d = {"yuz_dongu_kip": kip}
    if kip in ("yuz_saat", "saat") and not ayar.get("yuz_dongu_saat_sn", 5):
        d["yuz_dongu_saat_sn"] = 5
    if kip == "yuz_saat" and not ayar.get("yuz_dongu_yuz_sn", 10):
        d["yuz_dongu_yuz_sn"] = 10
    return d


def dongu_sure(ayar, anahtar, yon):
    degerler, vars_ = {"yuz_dongu_yuz_sn": (YUZ_SN, 10), "yuz_dongu_saat_sn": (SAAT_SN, 5),
                       "bekleme_donus_sn": (DONUS_SN, 120)}[anahtar]
    mevcut = ayar.get(anahtar, vars_)
    if anahtar == "yuz_dongu_saat_sn" and not mevcut:
        mevcut = 5
    return {anahtar: adimla(degerler, mevcut or 0, yon)}


# ---------------------------------------------------------------- replikler ve göz

def replik_aralik_no(ayar):
    a = ayar.get("replik_aralik_sn") or [25, 40]
    try:
        orta = (float(a[0]) + float(a[1])) / 2
    except (TypeError, ValueError, IndexError):
        orta = 32.5
    return min(range(len(REPLIK_ARALIK)), key=lambda i: abs(sum(REPLIK_ARALIK[i][1]) / 2 - orta))


def replik_aralik(ayar, yon):
    i = max(0, min(len(REPLIK_ARALIK) - 1, replik_aralik_no(ayar) + (1 if yon > 0 else -1)))
    return {"replik_aralik_sn": list(REPLIK_ARALIK[i][1])}


def gece_oku(ayar):
    """(kip, bas, bit). kip: "kapali" (çarpan 1 ya da kural yok) | "sessiz" (0) | "seyrek" (>1)."""
    gece = ayar.get("replik_gece", [0, 7])
    carpan = ayar.get("replik_gece_carpani", 1)
    bas, bit = (gece[0], gece[1]) if isinstance(gece, list) and len(gece) == 2 else (0, 7)
    if not isinstance(gece, list) or len(gece) != 2 or carpan == 1:
        kip = "kapali"
    elif carpan == 0:
        kip = "sessiz"
    else:
        kip = "seyrek"
    return kip, int(bas) % 24, int(bit) % 24


def gece_degistir(ayar):
    """Gece sessizliği aç/kapa: kapalı → sessiz (çarpan 0); sessiz ya da seyrek → kapalı (çarpan 1)."""
    kip, bas, bit = gece_oku(ayar)
    if kip == "kapali":
        return {"replik_gece_carpani": 0, "replik_gece": [bas, bit]}
    return {"replik_gece_carpani": 1}


def gece_saat(ayar, uc, yon):
    """uc: 0 başlangıç, 1 bitiş; saat bir ileri/geri (0-23 döner). Başlangıç = bitiş olamaz."""
    _, bas, bit = gece_oku(ayar)
    s = [bas, bit]
    s[uc] = (s[uc] + (1 if yon > 0 else -1)) % 24
    if s[0] == s[1]:
        s[uc] = (s[uc] + (1 if yon > 0 else -1)) % 24
    return {"replik_gece": s}


PENCERE_SN = (20, 40, 60)     # 0.7.1: dinleme penceresi seçenekleri (varsayılan 40)


def pencere_sn(ayar, yon):
    return {"dinleme_pencere_sn": adimla(PENCERE_SN, ayar.get("dinleme_pencere_sn", 40), yon)}


def mik_duyarlilik_no(ayar):
    ad = ayar.get("mik_duyarlilik", "orta")
    return next((i for i, (a, _, _) in enumerate(MIK_DUYARLILIK) if a == ad), 1)


def mik_duyarlilik(ayar, yon):
    """Mikrofon duyarlılığı bir adım düşük/yüksek (uçta kalır)."""
    i = max(0, min(len(MIK_DUYARLILIK) - 1, mik_duyarlilik_no(ayar) + (1 if yon > 0 else -1)))
    return {"mik_duyarlilik": MIK_DUYARLILIK[i][0]}


def degistir(ayar, anahtar, varsayilan=True):
    """Aç/kapa anahtarı (replik, goz_*)."""
    return {anahtar: not bool(ayar.get(anahtar, varsayilan))}
