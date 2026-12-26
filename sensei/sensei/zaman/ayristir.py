"""Türkçe süre, saat ve tekrar ayrıştırma (saf mantık; zaman dilimi ve saat okumaz).

sure_coz(metin) → saniye (float)
  "10 dakika", "10dk", "10 dk", "1 saat 30 dk", "1sa30dk", "yarım saat", "çeyrek saat", "1,5 saat", "bir buçuk saat",
  "1 saat buçuk", "on beş dakika", "90 sn", "2 saniye", "45s", "1h", "1 saat 30" (sondaki birimsiz sayı bir küçük birim:
  saat → dakika, dakika → saniye). Yalnız sayı birimsizse DAKİKA sayılır ("10" → 600).
saat_coz(metin) → (saat, dakika, gün_ofseti)
  "07:30", "7.30", "7", "saat 7", "7'de", "yedi", "yedi buçuk", "sabah 7", "öğlen 1" (13), "öğleden sonra 3" (15),
  "akşam 8" (20), "gece 11" (23), "gece 1" (1), "gece 12" (0), "yarın 07:00" (gün ofseti 1), "bugün 18:00".
tekrar_coz(metin) → "yok" | "gunluk" | "hafta_ici" | "hafta_sonu" | "haftalik" | "gunler:0,2,4" (0 = pazartesi)
  "yok", "her gün", "günlük", "hafta içi", "hafta sonu", "haftalık", "pzt,çar,cum", "pazartesi çarşamba".

Hata: ValueError (Türkçe ileti; komut satırı onu gösterir).
"""

import re

_TR_KUCUK = str.maketrans({"İ": "i", "I": "ı"})
_ASCII = str.maketrans("çğıöşüâîû", "cgiosuaiu")

SAYI_SOZ = {"sifir": 0, "bir": 1, "iki": 2, "uc": 3, "dort": 4, "bes": 5, "alti": 6, "yedi": 7, "sekiz": 8,
            "dokuz": 9, "on": 10, "yirmi": 20, "otuz": 30, "kirk": 40, "elli": 50, "altmis": 60, "yetmis": 70,
            "seksen": 80, "doksan": 90, "yuz": 100}
# birim sözcükleri (sade biçim): tam eşleşme ya da sözcüğün başı (dakikalık, saatlik, saniyede)
BIRIM_TAM = {"sn": 1, "s": 1, "san": 1, "dk": 60, "dak": 60, "d": 60, "m": 60, "dakka": 60, "sa": 3600, "st": 3600,
             "h": 3600}
BIRIM_BAS = (("saniye", 1), ("dakika", 60), ("saat", 3600))
KUCUK_BIRIM = {3600: 60, 60: 1}
DOLGU = {"ve", "lik", "luk", "sonra", "icin", "kadar"}
EN_UZUN_SN = 24 * 3600

GUN_ADLARI = {"pazartesi": 0, "pzt": 0, "pts": 0, "sali": 1, "sal": 1, "carsamba": 2, "car": 2, "crs": 2,
              "persembe": 3, "per": 3, "prs": 3, "cuma": 4, "cum": 4, "cumartesi": 5, "cmt": 5, "cts": 5,
              "pazar": 6, "paz": 6, "pzr": 6}
GUN_KISA = ("Pzt", "Sal", "Çar", "Per", "Cum", "Cmt", "Paz")
TEKRARLAR = ("yok", "gunluk", "hafta_ici", "hafta_sonu", "haftalik")
_TEKRAR_SOZ = {"yok": "yok", "hic": "yok", "tek": "yok", "bir kez": "yok", "birkez": "yok", "gunluk": "gunluk",
               "her gun": "gunluk", "hergun": "gunluk", "hafta ici": "hafta_ici", "haftaici": "hafta_ici",
               "hafta_ici": "hafta_ici", "hafta sonu": "hafta_sonu", "haftasonu": "hafta_sonu",
               "hafta_sonu": "hafta_sonu", "haftalik": "haftalik", "her hafta": "haftalik", "herhafta": "haftalik"}
TEKRAR_AD = {"yok": "bir kez", "gunluk": "her gün", "hafta_ici": "hafta içi", "hafta_sonu": "hafta sonu",
             "haftalik": "haftalık"}


def sade(metin):
    """Küçük harf (Türkçe İ/I), ASCII'ye katlanmış, kesme işaretinden sonraki ek atılmış metin."""
    s = str(metin or "").translate(_TR_KUCUK).lower().translate(_ASCII)
    s = re.sub(r"['’`][a-z]*", "", s)                     # 7'de, 10dk'lık
    s = re.sub(r"(?<=\d),(?=\d)", ".", s)                  # 1,5 → 1.5
    return s


def _sozcukler(metin):
    s = sade(metin)
    s = re.sub(r"(?<=\d)(?=[a-z])|(?<=[a-z])(?=\d)", " ", s)  # 10dk → 10 dk, 1sa30dk → 1 sa 30 dk
    return [t for t in re.split(r"[\s;/+]+|(?<!\d)[.,]|[.,](?!\d)", s) if t]


def _birim(t):
    if t in BIRIM_TAM:
        return BIRIM_TAM[t]
    for bas, deger in BIRIM_BAS:
        if t.startswith(bas):
            return deger
    return None


def _sayi(t):
    try:
        v = float(t)
    except ValueError:
        return None
    return v if v >= 0 and v == v and v != float("inf") else None


def sure_coz(metin):
    """Süre metni → saniye. Anlaşılmazsa ValueError."""
    sozcukler = _sozcukler(metin)
    if not sozcukler:
        raise ValueError("süre boş")
    toplam, sayi, birim_var, son_birim = 0.0, None, False, None
    for t in sozcukler:
        v = _sayi(t)
        if v is not None:
            if sayi is not None:
                raise ValueError(f"iki sayı yan yana: {metin!r}")
            sayi = v
            continue
        if t in SAYI_SOZ:
            sayi = SAYI_SOZ[t] if sayi is None else sayi + SAYI_SOZ[t]     # "on beş" → 15
            continue
        if t in ("yarim", "ceyrek"):
            if sayi is not None:
                raise ValueError(f"anlaşılmadı: {t!r}")
            sayi = 0.5 if t == "yarim" else 0.25
            continue
        if t == "bucuk":
            if sayi is not None:
                sayi += 0.5
            elif son_birim:                                     # "1 saat buçuk"
                toplam += 0.5 * son_birim
            else:
                raise ValueError("'buçuk' neyin buçuğu?")
            continue
        b = _birim(t)
        if b is not None:
            toplam += (1.0 if sayi is None else sayi) * b
            sayi, birim_var, son_birim = None, True, b
            continue
        if t in DOLGU:
            continue
        raise ValueError(f"süre anlaşılmadı: {t!r} (örnek: 10dk, 1 saat 30 dk, yarım saat, 90 sn)")
    if sayi is not None:
        if birim_var:
            toplam += sayi * KUCUK_BIRIM.get(son_birim, 1)             # "1 saat 30" → 30 dakika
        else:
            toplam += sayi * 60                                         # birimsiz: dakika
    if toplam <= 0:
        raise ValueError("süre sıfır")
    return round(toplam, 3)


def saat_coz(metin):
    """Saat metni → (saat 0-23, dakika 0-59, gün ofseti). Anlaşılmazsa ValueError."""
    sozcukler = _sozcukler(metin)
    gun, nitelik, sa, dk = 0, None, None, 0
    i = 0
    while i < len(sozcukler):
        t = sozcukler[i]
        m = re.fullmatch(r"(\d{1,2})(?:[:.](\d{2}))?", t)
        if m and sa is None:
            sa, dk = int(m.group(1)), int(m.group(2) or 0)
        elif t in SAYI_SOZ and sa is None:
            sa = SAYI_SOZ[t]
            if i + 1 < len(sozcukler) and sozcukler[i + 1] in SAYI_SOZ and SAYI_SOZ[sozcukler[i + 1]] < 10 \
                    and sa in (10, 20):
                i += 1
                sa += SAYI_SOZ[sozcukler[i]]                            # "on bir" → 11
        elif t == "bucuk" and sa is not None:
            dk = 30
        elif t == "yarin":
            gun = 1
        elif t in ("bugun", "saat", "de", "da", "te", "ta", "itibariyle"):
            pass
        elif t in ("sabah", "aksam", "gece") or t.startswith("ogle"):
            if t == "ogleden" and i + 1 < len(sozcukler) and sozcukler[i + 1] == "sonra":
                i += 1
                nitelik = "aksam"
            else:
                nitelik = "ogle" if t.startswith("ogle") else t
        elif t == "sonra" and nitelik is None:
            pass
        else:
            raise ValueError(f"saat anlaşılmadı: {t!r} (örnek: 07:30, sabah 7, akşam 8, yarın 07:00)")
        i += 1
    if sa is None:
        raise ValueError("saat yok (örnek: 07:30)")
    if not (0 <= sa <= 24 and 0 <= dk <= 59):
        raise ValueError(f"geçersiz saat: {sa}:{dk:02d}")
    if sa == 24 and dk == 0:
        sa = 0
    if nitelik == "aksam" and sa < 12:
        sa += 12
    elif nitelik == "ogle" and sa < 6:
        sa += 12
    elif nitelik == "gece":
        if 6 <= sa <= 11:
            sa += 12
        elif sa == 12:
            sa = 0
    elif nitelik == "sabah" and sa == 12:
        sa = 0
    if not 0 <= sa <= 23:
        raise ValueError(f"geçersiz saat: {sa}:{dk:02d}")
    return sa, dk, gun


def tekrar_coz(metin):
    """Tekrar metni → kurallı biçim. Anlaşılmazsa ValueError."""
    m = re.fullmatch(r"gunler:([0-6](?:,[0-6])*)", "".join(str(metin or "").lower().split()))
    s = " ".join(sade(metin).replace("_", " ").split())
    if not s:
        return "yok"
    if s in _TEKRAR_SOZ:
        return _TEKRAR_SOZ[s]
    if s.replace(" ", "_") in TEKRARLAR:
        return s.replace(" ", "_")
    if m:
        return "gunler:" + ",".join(str(g) for g in sorted({int(x) for x in m.group(1).split(",")}))
    gunler = set()
    for t in re.split(r"[\s,;/]+", s):
        if t in ("ve", "her", ""):
            continue
        if t not in GUN_ADLARI:
            raise ValueError(f"tekrar anlaşılmadı: {t!r} (yok, gunluk, hafta_ici, hafta_sonu, haftalik ya da gün adları)")
        gunler.add(GUN_ADLARI[t])
    if not gunler:
        raise ValueError("tekrar boş")
    return "gunler:" + ",".join(str(g) for g in sorted(gunler))


def tekrar_gunleri(tekrar):
    """Kurallı tekrar → hafta günleri kümesi (0 = pazartesi) ya da None (tekrar yok). haftalik burada çözülmez
    (ilk günün haftanın günü olur: yonetici "gunler:N"e çevirir)."""
    if tekrar in (None, "", "yok"):
        return None
    if tekrar == "gunluk":
        return set(range(7))
    if tekrar == "hafta_ici":
        return {0, 1, 2, 3, 4}
    if tekrar == "hafta_sonu":
        return {5, 6}
    if tekrar.startswith("gunler:"):
        return {int(x) for x in tekrar[7:].split(",") if x.strip().isdigit()}
    raise ValueError(f"bilinmeyen tekrar: {tekrar!r}")


def tekrar_adi(tekrar):
    if tekrar in TEKRAR_AD:
        return TEKRAR_AD[tekrar]
    if tekrar and tekrar.startswith("gunler:"):
        gunler = sorted(tekrar_gunleri(tekrar))
        return ",".join(GUN_KISA[g] for g in gunler)
    return str(tekrar)


def sure_metni(sn):
    """Saniye → kısa Türkçe ("1 sa 30 dk", "10 dk", "45 sn")."""
    sn = int(round(max(0, sn)))
    sa, kalan = divmod(sn, 3600)
    dk, s = divmod(kalan, 60)
    parca = []
    if sa:
        parca.append(f"{sa} sa")
    if dk:
        parca.append(f"{dk} dk")
    if s and not sa:
        parca.append(f"{s} sn")
    return " ".join(parca) or "0 sn"


def geri_sayim(sn):
    """Kalan saniye → "SS:DD:ss" ya da "DD:ss" (geri sayım bandı)."""
    sn = max(0, int(sn + 0.999))
    sa, kalan = divmod(sn, 3600)
    dk, s = divmod(kalan, 60)
    return f"{sa}:{dk:02d}:{s:02d}" if sa else f"{dk:02d}:{s:02d}"
