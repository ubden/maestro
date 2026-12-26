"""Renk sınaması: fb içeriği doğru olsa bile panel kırmızı/maviyi ters (BGR) gösterebilir.
Bunu yalnız ekrana bakan biri görebilir; bu kip etiketli renk şeritleri gösterir.
"""

from .. import tema

SERITLER = [
    ("KIRMIZI", "R", (255, 0, 0), (0, 0, 0)),
    ("YEŞİL", "G", (0, 255, 0), (0, 0, 0)),
    ("MAVİ", "B", (0, 0, 255), (255, 255, 255)),
]
KUCUKLER = [
    ("CAMGÖBEĞİ", tema.VURGU, (0, 0, 0)),
    ("KEHRİBAR", tema.UYARI, (0, 0, 0)),
    ("BEYAZ", (255, 255, 255), (0, 0, 0)),
]


class RenkSinamasi:
    ad = "renk"
    baslik = "RENK SINAMASI"

    def ciz(self, img, d, b, kalan_sn, renk_sirasi):
        gen = b.gen
        f_b = tema.font(20, "Bold")
        y = 32
        for ad, kisa, renk, yazi in SERITLER:
            d.rectangle((6, y, gen - 7, y + 52), fill=renk)
            d.text((18, y + 34), ad, font=f_b, fill=yazi, anchor="ls")
            d.text((gen - 18, y + 34), kisa, font=f_b, fill=yazi, anchor="rs")
            y += 58
        # 32 adımlı gri rampa (RGB565 bit derinliği ve kanal kayması için)
        adim = (gen - 13) / 32
        for i in range(32):
            v = round(i * 255 / 31)
            x0 = 6 + i * adim
            d.rectangle((x0, y, x0 + adim, y + 14), fill=(v, v, v))
        y += 20
        w = (gen - 13 - 8) / 3
        f_k = tema.font(12, "Bold")
        for i, (ad, renk, yazi) in enumerate(KUCUKLER):
            x0 = 6 + i * (w + 4)
            d.rectangle((x0, y, x0 + w, y + 30), fill=renk)
            d.text((x0 + w / 2, y + 20), ad, font=f_k, fill=yazi, anchor="ms")
        y += 56
        f = tema.font(11, "Medium")
        d.text((8, y), f"Yazılar renkle uyuşmuyorsa: renk-sirasi {'RGB' if renk_sirasi == 'BGR' else 'BGR'}",
               font=f, fill=tema.YAZI, anchor="ls")
        d.text((gen - 8, y), f"{kalan_sn} sn · dokun: geç", font=f, fill=tema.SOLUK, anchor="rs")
