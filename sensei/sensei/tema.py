"""Maestro HUD teması: renkler, yazı tipleri ve çizim yardımcıları.

Renkler Maestro web konsolundaki CSS değişkenlerinden alındı (maestro-panel index.html):
--bg #04080d, --c #5ce1ff, --c-soluk #3d8ea6, --yazi #d9f4fb, --soluk #7396a4,
--iyi #58f0b0, --uyari #ffb547, --kotu #ff5d6c; panel köşe işaretleri ve 40 px ızgara.
Yarı saydam CSS renkleri burada zemin üstüne karıştırılmış düz renklere çevrildi.
"""

import os
from functools import lru_cache

from PIL import Image, ImageDraw, ImageFont


def karistir(on, arka, oran):
    """on rengini arka üzerine oran (0..1) saydamlıkla bindirilmiş düz renk."""
    return tuple(round(arka[i] + (on[i] - arka[i]) * oran) for i in range(3))


ZEMIN = (4, 8, 13)
VURGU = (92, 225, 255)
VURGU_SOLUK = (61, 142, 166)
YAZI = (217, 244, 251)
SOLUK = (115, 150, 164)
IYI = (88, 240, 176)
UYARI = (255, 181, 71)
KOTU = (255, 93, 108)
CAM = karistir((8, 18, 27), ZEMIN, 0.78)
CIZGI = karistir(VURGU, ZEMIN, 0.20)
CIZGI2 = karistir(VURGU, ZEMIN, 0.50)
IZGARA = karistir(VURGU, ZEMIN, 0.06)

YAZI_KLASORU = "/usr/share/fonts/truetype/jetbrains-mono"
YEDEK_YAZI = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"
_fontlar = {}


def font(boyut, agirlik="Regular"):
    """JetBrains Mono NL (bitişik harfsiz) yazı tipi; yoksa DejaVu Sans Mono."""
    anahtar = (boyut, agirlik)
    f = _fontlar.get(anahtar)
    if f is None:
        yol = os.path.join(YAZI_KLASORU, f"JetBrainsMonoNL-{agirlik}.ttf")
        try:
            f = ImageFont.truetype(yol, boyut, layout_engine=ImageFont.Layout.BASIC)
        except OSError:
            f = ImageFont.truetype(YEDEK_YAZI, boyut, layout_engine=ImageFont.Layout.BASIC)
        _fontlar[anahtar] = f
    return f


@lru_cache(maxsize=2048)
def _yazi_maskesi(metin, f, anchor):
    """Yazının gri tonlu maskesi ve çapaya göre sol-üst kayması (önbellekli)."""
    sol, ust, sag, alt = f.getbbox(metin, anchor=anchor)
    maske = Image.new("L", (max(1, sag - sol), max(1, alt - ust)), 0)
    ImageDraw.Draw(maske).text((-sol, -ust), metin, font=f, fill=255, anchor=anchor)
    return maske, sol, ust


class Cizici(ImageDraw.ImageDraw):
    """ImageDraw ile aynı arayüz; text() yazı maskesini önbellekten yapıştırır.

    Pillow her text() çağrısında yazıyı FreeType ile baştan rasterleştirir; saniyede bir
    çizilen sayfalarda bu, kare maliyetinin çoğuydu. Konumlar tam piksele yuvarlanır.
    """

    def __init__(self, img):
        super().__init__(img)
        self._hedef = img

    def text(self, xy, text, fill=None, font=None, anchor=None, *args, **kwargs):
        if args or kwargs or not isinstance(font, ImageFont.FreeTypeFont) or not isinstance(text, str) \
                or "\n" in text or fill is None:
            return super().text(xy, text, fill, font, anchor, *args, **kwargs)
        maske, sol, ust = _yazi_maskesi(text, font, anchor or "la")
        self._hedef.paste(fill, (int(round(xy[0] + sol)), int(round(xy[1] + ust))), maske)


def tr_buyuk(metin):
    """Türkçe büyük harf: i→İ, ı→I."""
    return metin.replace("i", "İ").replace("ı", "I").upper()


def genislik(metin, f, aralik=0.0):
    if not metin:
        return 0.0
    if not aralik:
        return f.getlength(metin)
    return sum(f.getlength(c) for c in metin) + aralik * (len(metin) - 1)


def yaz(d, xy, metin, f, renk, aralik=0.0, anchor="ls"):
    """Harf aralıklı yazı. anchor: Pillow çapası (yatay l/m/r + dikey a/t/m/s/b/d). Genişliği döndürür."""
    x, y = xy
    gen = genislik(metin, f, aralik)
    if anchor[0] == "m":
        x -= gen / 2
    elif anchor[0] == "r":
        x -= gen
    dikey = "l" + anchor[1]
    if not aralik:
        d.text((x, y), metin, font=f, fill=renk, anchor=dikey)
        return gen
    for harf in metin:
        d.text((x, y), harf, font=f, fill=renk, anchor=dikey)
        x += f.getlength(harf) + aralik
    return gen


def kisalt(metin, f, maks, aralik=0.0):
    if genislik(metin, f, aralik) <= maks:
        return metin
    while metin and genislik(metin + "…", f, aralik) > maks:
        metin = metin[:-1]
    return metin + "…"


def koseler(d, x0, y0, x1, y1, renk, boy=10, hepsi=False):
    """Maestro panel köşe işaretleri: sol üst ve sağ alt (hepsi=True ise dört köşe)."""
    d.line((x0, y0, x0 + boy, y0), fill=renk)
    d.line((x0, y0, x0, y0 + boy), fill=renk)
    d.line((x1 - boy, y1, x1, y1), fill=renk)
    d.line((x1, y1 - boy, x1, y1), fill=renk)
    if hepsi:
        d.line((x1 - boy, y0, x1, y0), fill=renk)
        d.line((x1, y0, x1, y0 + boy), fill=renk)
        d.line((x0, y1, x0 + boy, y1), fill=renk)
        d.line((x0, y1 - boy, x0, y1), fill=renk)


def panel(d, x0, y0, x1, y1, baslik=None, sag=None, sag_renk=SOLUK):
    d.rectangle((x0, y0, x1, y1), fill=CAM, outline=CIZGI)
    koseler(d, x0, y0, x1, y1, VURGU, 9)
    if baslik:
        yaz(d, (x0 + 10, y0 + 15), baslik, font(10, "SemiBold"), VURGU, 2.2)
    if sag:
        yaz(d, (x1 - 10, y0 + 15), sag, font(10), sag_renk, 0.6, "rs")


def led(d, x, y, renk, r=4, arka=CAM):
    """Durum ışığı: hafif hale + dolu daire."""
    hale = karistir(renk, arka, 0.22)
    d.ellipse((x - r - 2, y - r - 2, x + r + 2, y + r + 2), fill=hale)
    d.ellipse((x - r, y - r, x + r, y + r), fill=renk)


def cubuk(d, x, y, gen, yuk, oran, renk, adim=4, dolu=3):
    """Maestro'daki bölmeli ölçü çubuğu."""
    n = max(1, int(gen // adim))
    k = round(max(0.0, min(1.0, oran)) * n)
    for i in range(n):
        x0 = x + i * adim
        d.rectangle((x0, y, x0 + dolu - 1, y + yuk - 1), fill=renk if i < k else CIZGI)


def sinyal(d, x, y_alt, seviye, renk):
    """Dört çubuklu sinyal göstergesi (genişlik 18 px)."""
    for i in range(4):
        h = 3 + i * 2
        x0 = x + i * 5
        d.rectangle((x0, y_alt - h + 1, x0 + 2, y_alt), fill=renk if i < seviye else CIZGI)


def ucgen(d, x, y_alt, boy, renk, arka=CAM):
    """Uyarı üçgeni (ünlemli)."""
    d.polygon([(x, y_alt), (x + boy, y_alt), (x + boy / 2, y_alt - boy * 0.9)], fill=renk)
    cx = x + boy / 2
    d.line((cx, y_alt - boy * 0.6, cx, y_alt - boy * 0.32), fill=arka, width=2 if boy >= 12 else 1)
    d.rectangle((cx - 0.5, y_alt - boy * 0.2, cx + 0.5, y_alt - boy * 0.1), fill=arka)


def zemin_olustur(gen, yuk):
    """Koyu zemin + 40 px ince ızgara (Maestro konsolundaki gibi)."""
    img = Image.new("RGB", (gen, yuk), ZEMIN)
    d = ImageDraw.Draw(img)
    for x in range(0, gen, 40):
        d.line((x, 0, x, yuk), fill=IZGARA)
    for y in range(0, yuk, 40):
        d.line((0, y, gen, y), fill=IZGARA)
    return img
