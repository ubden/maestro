# -*- coding: utf-8 -*-
"""Maestro TV uygulamasının görsellerini üretir: Leanback banner'ı (320x180, drawable-xhdpi) ve başlatıcı simgeleri
(mipmap-*). Kimlik: "Maestro" sözcüğü (Sora, marka yazı tipi; SIL OFL 1.1) + reaktör çekirdeği + marka renkleri (Night
#05060F, Cyan #00D4FF, Violet #7C3AED, Emerald #10B981, Amber #F59E0B). Şirket logosu yoktur.

Gerekenler: Pillow, fontTools, brotli (woff2 açmak için). Yazı tipleri panelin marka klasöründen okunur, geçici olarak TTF'e
çevrilir; yazı tipi dosyası APK'ya girmez (yalnız çizilmiş görsel).

Çalıştırma (depo kökünden):  python tv/araclar/marka_uret.py
"""
import math
import os
import tempfile

from fontTools.ttLib import TTFont
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

KOK = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
YAZI = os.path.join(KOK, "sunucu", "pi", "panel", "static", "marka", "yazi")
RES = os.path.join(KOK, "tv", "app", "src", "main", "res")

NIGHT = (5, 6, 15)
CYAN = (0, 212, 255)
VIOLET = (124, 58, 237)
EMERALD = (16, 185, 129)
BEYAZ = (255, 255, 255)
OLCEK = 4                                    # 4 kat büyük çizilir, sonra küçültülür (kenar yumuşatma)


def ttf(ad):
    f = TTFont(os.path.join(YAZI, ad))
    f.flavor = None
    yol = os.path.join(tempfile.mkdtemp(prefix="maestro-yazi-"), ad.replace(".woff2", ".ttf"))
    f.save(yol)
    return yol


def isik(boyut, merkez, yaricap, renk, guc):
    """Yumuşak radyal ışık katmanı (RGBA)."""
    k = Image.new("L", boyut, 0)
    d = ImageDraw.Draw(k)
    x, y = merkez
    adim = 48
    for i in range(adim, 0, -1):
        r = yaricap * i / adim
        a = int(255 * guc * (1 - i / adim) ** 1.6)
        d.ellipse((x - r, y - r, x + r, y + r), fill=a)
    katman = Image.new("RGBA", boyut, renk + (0,))
    katman.putalpha(k.filter(ImageFilter.GaussianBlur(yaricap * 0.08)))
    return katman


def cekirdek(t, merkez, R, cizgi):
    """Reaktör çekirdeği: hale, üç yay halkası (camgöbeği, mor vurgu), parlak öz."""
    boyut = t.size
    t.alpha_composite(isik(boyut, merkez, R * 2.3, CYAN, 0.55))
    t.alpha_composite(isik(boyut, (merkez[0] + R * 0.3, merkez[1] + R * 0.25), R * 1.6, VIOLET, 0.25))
    d = ImageDraw.Draw(t)
    x, y = merkez
    halkalar = [(1.0, CYAN, 0.0, 3), (0.80, CYAN, 0.9, 3), (0.62, VIOLET, 2.1, 2)]
    for oran, renk, faz, parca in halkalar:
        r = R * oran
        for p in range(parca):
            bas = math.degrees(faz) + p * 360 / parca
            d.arc((x - r, y - r, x + r, y + r), bas, bas + 360 / parca * 0.62, fill=renk + (235,), width=max(2, int(cizgi * oran)))
    # yörüngede birkaç parçacık
    for i in range(14):
        a = i * 2.39996
        r = R * (0.68 + 0.42 * ((i * 37) % 10) / 10)
        px, py = x + r * math.cos(a), y + r * math.sin(a) * 0.92
        s = cizgi * (0.35 + 0.25 * (i % 3))
        d.ellipse((px - s, py - s, px + s, py + s), fill=(CYAN if i % 4 else EMERALD) + (200,))
    t.alpha_composite(isik(boyut, merkez, R * 0.62, BEYAZ, 0.95))
    t.alpha_composite(isik(boyut, merkez, R * 0.36, BEYAZ, 1.0))


def zemin(w, h):
    t = Image.new("RGBA", (w, h), NIGHT + (255,))
    t.alpha_composite(isik((w, h), (w * 0.82, h * 1.05), h * 0.9, VIOLET, 0.22))
    t.alpha_composite(isik((w, h), (w * 0.05, h * -0.1), h * 0.8, EMERALD, 0.08))
    return t


def egim_yazi(t, metin, yazi_tipi, konum, aralik):
    """Harf aralıklı, camgöbeğinden mora eğimli yazı."""
    maske = Image.new("L", t.size, 0)
    d = ImageDraw.Draw(maske)
    x, y = konum
    for harf in metin:
        d.text((x, y), harf, font=yazi_tipi, fill=255)
        x += d.textlength(harf, font=yazi_tipi) + aralik
    kutu = maske.getbbox()
    egim = Image.new("RGBA", t.size)
    ed = ImageDraw.Draw(egim)
    x0, x1 = kutu[0], kutu[2]
    for xx in range(x0, x1 + 1):
        o = (xx - x0) / max(1, x1 - x0)
        r = tuple(int(CYAN[i] + (VIOLET[i] - CYAN[i]) * (o ** 1.4) * 0.85 + (BEYAZ[i] - CYAN[i]) * 0.35 * (1 - o)) for i in range(3))
        ed.line((xx, 0, xx, t.size[1]), fill=r + (255,))
    egim.putalpha(maske)
    golge = Image.new("RGBA", t.size, CYAN + (0,))
    golge.putalpha(maske.filter(ImageFilter.GaussianBlur(10)).point(lambda v: int(v * 0.45)))
    t.alpha_composite(golge)
    t.alpha_composite(egim)
    return kutu


def banner(sora, inter):
    w, h = 320 * OLCEK, 180 * OLCEK
    t = zemin(w, h)
    cekirdek(t, (int(w * 0.22), h // 2), int(h * 0.24), 3.0 * OLCEK)
    sol, genislik = int(w * 0.42), int(w * 0.53)            # yazı alanı: sağ kenarda %5 pay
    boy = 40
    while True:                                              # "MAESTRO" alana sığana dek küçült
        baslik = ImageFont.truetype(sora, boy * OLCEK)
        baslik.set_variation_by_axes([800])
        aralik = 0.06 * boy * OLCEK
        olcu = sum(ImageDraw.Draw(t).textlength(c, font=baslik) for c in "MAESTRO") + aralik * 6
        if olcu <= genislik or boy <= 18:
            break
        boy -= 1
    kutu = egim_yazi(t, "MAESTRO", baslik, (sol, int(h * 0.5 - boy * OLCEK * 0.78)), aralik)
    alt = ImageFont.truetype(inter, 12 * OLCEK)
    alt.set_variation_by_axes([500])
    d = ImageDraw.Draw(t)
    x = kutu[0] + 2 * OLCEK
    for harf in "televizyon":
        d.text((x, kutu[3] + 10 * OLCEK), harf, font=alt, fill=(169, 177, 204, 255))
        x += d.textlength(harf, font=alt) + 3.2 * OLCEK
    return t.resize((320, 180), Image.LANCZOS).convert("RGB")


def simge(boyut):
    b = 512
    t = zemin(b, b)
    cekirdek(t, (b // 2, b // 2), int(b * 0.30), 14)
    maske = Image.new("L", (b, b), 0)
    ImageDraw.Draw(maske).rounded_rectangle((0, 0, b - 1, b - 1), radius=int(b * 0.22), fill=255)
    t.putalpha(ImageChops.multiply(t.getchannel("A"), maske))
    return t.resize((boyut, boyut), Image.LANCZOS)


def main():
    sora, inter = ttf("sora-latin-v17.woff2"), ttf("inter-latin-v20.woff2")
    os.makedirs(os.path.join(RES, "drawable-xhdpi"), exist_ok=True)
    banner(sora, inter).save(os.path.join(RES, "drawable-xhdpi", "banner.png"), optimize=True)
    for klasor, boyut in (("mdpi", 48), ("hdpi", 72), ("xhdpi", 96), ("xxhdpi", 144), ("xxxhdpi", 192)):
        os.makedirs(os.path.join(RES, "mipmap-" + klasor), exist_ok=True)
        simge(boyut).save(os.path.join(RES, "mipmap-" + klasor, "ic_launcher.png"), optimize=True)
    print("banner ve simgeler yazıldı:", RES)


if __name__ == "__main__":
    main()
