"""Yerel yarı çift yönlü kapı ve söz biriktirme kuralları (saf mantık; ağ ve ses yok).

Maestro'nun televizyondaki yerli dinleyicisinin (Maestro deposu tv/…/dinleme/Metin.kt, YerelKapi.kt) Python karşılığıdır;
kurallar ve listeler aynıdır (tek kaynak panelin masa.py'si: `masa_durum.araya.dur_hitap` + `araya.hitap`; panel
bağlanana dek VARSAYILAN_* geçerlidir).

  duzle(s)           panelin masa.soz_duzle'si ve konsol.js sozDuzle ile aynı: Türkçe küçük harf, Türkçe harfler ASCII'ye,
                     harf/rakam dışı boşluk, boşluklar teke
  yarim(t)           söz yarım mı (virgülle, bağlaçla biter ya da nokta/ünlem/soru işaretiyle bitmez): biriktirme beklemesi
  bekleme_sn(b)      kesinleşen sözden sonra gönderimden önce beklenen süre: tamam 1,1 sn, yarım 2,8 sn
  YerelKapi.sinifla  Maestro başka bir uçta konuşurken (panelin masa_kapi'si kapalı) tanınan söz YALNIZ durdurma sözü ve
                     hitap için aranır (kural: "Maestro konuşurken yalnız dur, tamam, yeter, Maestro, Sensei…
                     keser"):
                       "yok"         durdurma/hitap yok: atılır (Maestro'nun kendi sesi ya da araya giren sıradan söz)
                       "yanki"       durdurma sözcüğü Maestro'nun o anki metninde de geçiyor ve söz o metnin tekrarı
                       "yalniz_dur"  durdurma/hitap var, ardından anlamlı söz yok: çalan ses kesilir, tur yok
                       ("kes", kalan) durdurma/hitap ve ardından söz ("Maestro, hava nasıl"): ses kesilir, kalan tur olur
"""

import re
import unicodedata

_TR = str.maketrans({"ç": "c", "ğ": "g", "ı": "i", "ö": "o", "ş": "s", "ü": "u", "â": "a", "î": "i", "û": "u"})

BAGLAC = frozenset(("ve", "veya", "ya", "ama", "fakat", "ancak", "cunku", "yani", "ki", "ile", "icin", "gibi", "de", "da",
                    "hem", "sey", "hani", "mesela", "ornegin", "ayrica", "bir", "sonra", "eger", "ise", "diye", "kadar",
                    "daha", "su", "bu", "o", "bide", "birde", "hatta", "ayni", "zamanda", "ee", "ii"))
BEKLE_TAMAM_SN = 1.1
BEKLE_YARIM_SN = 2.8

# Panelin masa.HITAP_DURDURMA_SOZLERI ve HITAP_SOZLERI (panel bağlanana dek)
VARSAYILAN_DURDURMA = ("dur", "durdur", "dur dur", "sus", "yeter", "yeter artık", "kes", "stop", "tamam")
VARSAYILAN_HITAP = ("hey maestro", "maestro", "mayestro", "maistro", "mastro",
                    "hey sensei", "sensei", "sensey", "sensi", "senseyi", "sensay", "sen sei")
YANKI_ORAN = 0.6


def duzle(s):
    n = unicodedata.normalize("NFC", str(s or "")).replace("I", "ı").replace("İ", "i").lower().replace("̇", "")
    n = n.translate(_TR)
    return " ".join("".join(c if c.isalnum() else " " for c in n).split())


def sozcukler(s):
    return duzle(s).split()


def yarim(t):
    s = str(t or "").strip()
    if not s:
        return True
    if s[-1] in ",;:…-" or s.endswith(".."):
        return True
    w = sozcukler(s)
    if not w or w[-1] in BAGLAC:
        return True
    return s[-1] not in ".!?"


def bekleme_sn(birikim):
    return BEKLE_YARIM_SN if yarim(birikim) else BEKLE_TAMAM_SN


def _ozgun_sozcukler(metin):
    """(özgün sözcüğün sırası, düzlenmiş alt sözcük) çiftleri: "Maestro," → (0, "maestro")."""
    l = []
    for n, w in enumerate(str(metin or "").strip().split()):
        for d in sozcukler(w):
            l.append((n, d))
    return l


def _hazirla(liste):
    tekil = []
    for x in liste:
        k = tuple(sozcukler(x))
        if k and k not in tekil:
            tekil.append(k)
    return sorted(tekil, key=len, reverse=True)


class YerelKapi:
    def __init__(self):
        self.ogeler = _hazirla(VARSAYILAN_DURDURMA + VARSAYILAN_HITAP)
        self.hitaplar = _hazirla(VARSAYILAN_HITAP)

    def listeler(self, durdurma, hitap):
        """Panelin listeleri (masa_durum.araya); boş gelirse varsayılan kalır."""
        l = [str(x) for x in list(durdurma or ()) + list(hitap or ()) if isinstance(x, str)]
        if l:
            self.ogeler = _hazirla(l)
        h = [str(x) for x in (hitap or ()) if isinstance(x, str)]
        if h:
            self.hitaplar = _hazirla(h)

    def hitapla_basliyor(self, metin):
        """Söz bir hitapla ("Sensei, …", "Maestro …", "hey Sensei …") başlıyor mu: takip penceresi dışında yalnız böyle
        söz tura gider (konsoldaki "uyku" kuralı; yerel uyandırma modeli olmadığı için bulut dökümüne bakılır)."""
        k = sozcukler(metin)
        return any(tuple(k[:len(h)]) == h for h in self.hitaplar)

    def sinifla(self, metin, yanit=""):
        ozgun = _ozgun_sozcukler(metin)
        k = [d for _, d in ozgun]
        if not k:
            return ("yok",)
        bulunan, son = None, -1
        for i in range(len(k)):
            for oge in self.ogeler:
                if tuple(k[i:i + len(oge)]) == oge:
                    bulunan, son = oge, i + len(oge)
                    break
            if bulunan:
                break
        if bulunan is None:
            return ("yok",)
        y = set(sozcukler(yanit))
        if y:
            yanki = sum(1 for w in k if w in y) / len(k) >= YANKI_ORAN
            if yanki and all(w in y for w in bulunan):
                return ("yanki",)
        i = son
        while i < len(k):                       # ardışık durdurma/hitap ("Maestro dur", "dur dur") da atılır
            ek = next((o for o in self.ogeler if tuple(k[i:i + len(o)]) == o), None)
            if ek is None:
                break
            i += len(ek)
        while 0 < i < len(k) and ozgun[i][0] == ozgun[i - 1][0]:   # "Maestro'ya" → maestro ya: sözcüğün kalanı
            i += 1
        if i >= len(k):
            return ("yalniz_dur",)
        ilk = ozgun[i][0]
        kalan = " ".join(str(metin).strip().split()[ilk:]).lstrip(",;:-.! ")
        if len(duzle(kalan)) < 2:
            return ("yalniz_dur",)
        return ("kes", kalan)


_SENSEI_HITAP = re.compile(r"^(hey )?(sensei|sensey|sensi|senseyi|sensay|sen sei)\b")


def sensei_hitabi_mi(metin):
    """Söz "Sensei" hitabıyla mı başlıyor (bilgi; hitap devrine panel karar verir)."""
    return bool(_SENSEI_HITAP.match(duzle(metin)))
