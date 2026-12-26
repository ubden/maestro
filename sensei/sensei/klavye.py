"""Ekran klavyesi (Pillow'suz): katmanlar, tuş yerleşimi, isabet haritası, metin düzenleme.

480x320 ekranın alt kısmı (ALAN_UST..ALAN_ALT, 204 px) 4 sıra × 10 birim. Bir birim 48 px; tuşun görünen kutusu
kenarlardan 2 px içeride (44x47). İsabet: sıra, y'den; sıradaki tuş, x'ten bulunur: tuşlar sırayı boşluksuz
böldüğü için iki tuş arasındaki çizgiye dokunuş da en yakın tuşa gider (ölü bölge yok). Alanın biraz üstü
(UST_PAY) ilk sıraya, ekranın altı son sıraya sayılır.

Katmanlar: kucuk (a-z), buyuk (A-Z), rakam (0-9 ve sık simgeler), simge (kalan simgeler). Yalnız yazdırılabilir
ASCII (32..126): Wi-Fi (WPA) parolası bu aralıktadır. Son sıra her katmanda aynı: abc, ABC, 123, #+=, boşluk.
"""

from dataclasses import dataclass

GEN = 480
ALAN_UST = 114
ALAN_ALT = 318
SIRA = 4
SIRA_YUK = (ALAN_ALT - ALAN_UST) // SIRA     # 51
BIRIM = GEN / 10                              # 48
ICE = 2                                       # görünen kutu kenardan bu kadar içeride
UST_PAY = 4                                   # alanın bu kadar üstü de ilk sıraya sayılır
EN_COK = 63

KATMANLAR = ("kucuk", "buyuk", "rakam", "simge")
KATMAN_ETIKET = {"kucuk": "abc", "buyuk": "ABC", "rakam": "123", "simge": "#+="}

_HARF = ["qwertyuiop", "asdfghjkl-", "zxcvbnm."]
_DIZILIM = {
    "kucuk": _HARF,
    "buyuk": [s.upper() for s in _HARF],
    "rakam": ["1234567890", "-/:;()$&@\"", ".,?!'*+="],
    "simge": ["[]{}#%^_\\|", "~<>`.,?!@-", "+=*/:;'\""],
}


@dataclass(frozen=True)
class Tus:
    etiket: str
    eylem: str          # yaz | sil | katman | bosluk
    deger: str          # yazılacak karakter ya da katman adı
    x0: int
    y0: int
    x1: int             # isabet alanı [x0, x1) × [y0, y1); görünen kutu ICE px içeride
    y1: int

    @property
    def kutu(self):
        return (self.x0 + ICE, self.y0 + ICE, self.x1 - ICE - 1, self.y1 - ICE - 1)

    @property
    def orta(self):
        return ((self.x0 + self.x1) / 2, (self.y0 + self.y1) / 2)


def _sira(no, ogeler):
    """ogeler: [(etiket, eylem, deger, birim)] → Tus listesi (sırayı boşluksuz böler)."""
    y0 = ALAN_UST + no * SIRA_YUK
    y1 = ALAN_ALT if no == SIRA - 1 else y0 + SIRA_YUK
    tuslar, birim = [], 0.0
    for etiket, eylem, deger, w in ogeler:
        x0, x1 = round(birim * BIRIM), round((birim + w) * BIRIM)
        tuslar.append(Tus(etiket, eylem, deger, x0, y0, x1, y1))
        birim += w
    assert abs(birim - 10) < 1e-9, (no, birim)
    return tuslar


def yerlesim(katman):
    """Katmanın bütün tuşları (4 sıra)."""
    d = _DIZILIM[katman]
    r0 = [(c, "yaz", c, 1) for c in d[0]]
    r1 = [(c, "yaz", c, 1) for c in d[1]]
    r2 = [(c, "yaz", c, 1) for c in d[2]] + [("⌫", "sil", "", 10 - len(d[2]))]
    r3 = [(KATMAN_ETIKET[k], "katman", k, 1.5) for k in KATMANLAR] + [("boşluk", "bosluk", " ", 4)]
    return _sira(0, r0) + _sira(1, r1) + _sira(2, r2) + _sira(3, r3)


_YERLESIM = {k: yerlesim(k) for k in KATMANLAR}


def bul(katman, x, y):
    """(x, y) dokunuşu hangi tuşa düşer; klavye alanı dışındaysa None."""
    if y < ALAN_UST - UST_PAY or x < 0 or x >= GEN:
        return None
    sira = min(SIRA - 1, max(0, int((y - ALAN_UST) // SIRA_YUK)))
    for t in _YERLESIM[katman]:
        if t.y0 <= ALAN_UST + sira * SIRA_YUK < t.y1 and t.x0 <= x < t.x1:
            return t
    return None


class Klavye:
    def __init__(self, katman="kucuk", en_cok=EN_COK):
        self.katman = katman
        self.en_cok = en_cok
        self._metin = []
        self.son_tus = None         # son basılan (çizimde kısa vurgu)

    @property
    def metin(self):
        return "".join(self._metin)

    def tuslar(self):
        return _YERLESIM[self.katman]

    def temizle(self):
        self._metin = []

    def dokun(self, x, y):
        """Dokunuşu uygular; basılan Tus ya da None."""
        t = bul(self.katman, x, y)
        if t is not None:
            self.bas(t)
        return t

    def bas(self, t):
        self.son_tus = t
        if t.eylem == "yaz" or t.eylem == "bosluk":
            if len(self._metin) < self.en_cok and 32 <= ord(t.deger) <= 126:
                self._metin.append(t.deger)
        elif t.eylem == "sil":
            if self._metin:
                self._metin.pop()
        elif t.eylem == "katman" and t.deger in KATMANLAR:
            self.katman = t.deger


def gorunen(metin, goster, sutun):
    """Alan için görünen metin: gizliyse "•", uzunsa sonu (başta "…")."""
    s = metin if goster else "•" * len(metin)
    if len(s) > sutun:
        s = "…" + s[-(sutun - 1):]
    return s
