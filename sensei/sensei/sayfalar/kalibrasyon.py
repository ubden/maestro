"""Dokunmatik kalibrasyon kipi: 5 hedef (dört köşe + orta), afin matris, doğrulama.

Evreler: topla → (hata ↺ topla) → dogrula → bitti.  60 sn dokunulmazsa iptal.
"""

import time

from .. import tema
from ..dokunma import donustur, matris_hesapla

HEDEFLER = [(36, 52), (444, 52), (444, 280), (36, 280), (240, 166)]
KABUL_HATA_PX = 15.0
TOPLA_ZAMAN_ASIMI = 60
DOGRULA_SURESI = 15
HATA_GOSTERIM = 3


class Kalibrasyon:
    ad = "kalibrasyon"
    baslik = "DOKUNMATİK AYARI"

    def __init__(self):
        self.evre = "topla"
        self.ham = []
        self.t = time.monotonic()
        self.matris = None
        self.hata = None
        self.nokta = None
        self.dokunus_sayisi = 0

    def ozet(self):
        return {"evre": self.evre, "adim": len(self.ham), "toplam": len(HEDEFLER),
                "hata_px": None if self.hata is None else round(self.hata, 1)}

    def dokunus(self, g):
        """Ham dokunuşu işler. Kaydedilecek matris çıkarsa ("kaydet", matris, hata) döndürür."""
        self.t = time.monotonic()
        if self.evre == "topla":
            self.ham.append(g.orta)
            print(f"kalibrasyon: hedef {len(self.ham)} {HEDEFLER[len(self.ham) - 1]} ← ham {g.orta}",
                  flush=True)
            if len(self.ham) == len(HEDEFLER):
                matris, hata = matris_hesapla(self.ham, HEDEFLER)
                self.hata = hata
                if matris is not None and hata <= KABUL_HATA_PX:
                    self.matris = matris
                    self.evre = "dogrula"
                    return ("kaydet", matris, hata)
                self.evre = "hata"
                self.ham = []
        elif self.evre == "dogrula":
            self.nokta = donustur(self.matris, g.orta)
            self.dokunus_sayisi += 1
        return None

    def denetle(self):
        """Zamanlayıcılar. 'iptal' ya da 'bitti' döndürünce kip kapanır."""
        gecen = time.monotonic() - self.t
        if self.evre == "topla" and gecen > TOPLA_ZAMAN_ASIMI:
            return "iptal"
        if self.evre == "hata" and gecen > HATA_GOSTERIM:
            self.evre = "topla"
            self.t = time.monotonic()
        if self.evre == "dogrula" and gecen > DOGRULA_SURESI:
            return "bitti"
        return None

    def ciz(self, img, d, b):
        gen, yuk = b.gen, b.yuk
        f = tema.font(14, "Medium")
        f_k = tema.font(11)
        if self.evre in ("topla", "hata"):
            for i, (hx, hy) in enumerate(HEDEFLER[:len(self.ham)]):
                tema.led(d, hx, hy, tema.IYI, 3, tema.ZEMIN)
            if self.evre == "topla":
                hx, hy = HEDEFLER[len(self.ham)]
                d.ellipse((hx - 14, hy - 14, hx + 14, hy + 14), outline=tema.VURGU)
                d.ellipse((hx - 5, hy - 5, hx + 5, hy + 5), outline=tema.VURGU_SOLUK)
                d.line((hx - 22, hy, hx + 22, hy), fill=tema.VURGU)
                d.line((hx, hy - 22, hx, hy + 22), fill=tema.VURGU)
                d.point((hx, hy), fill=tema.YAZI)
                ust = f"HEDEF {len(self.ham) + 1}/{len(HEDEFLER)}"
                alt = "artı işaretinin ortasına kalemle dokun"
                renk = tema.YAZI
            else:
                ust = f"TUTARSIZ (±{self.hata:.0f} px)"
                alt = "baştan alınıyor..."
                renk = tema.KOTU
            # yazıyı hedefle çakışmayacak yere koy
            ty = 118 if len(self.ham) != 4 else 226
            tema.yaz(d, (gen / 2, ty), ust, tema.font(16, "SemiBold"), renk, 2, "ms")
            d.text((gen / 2, ty + 22), alt, font=f, fill=tema.SOLUK, anchor="ms")
            kalan = max(0, int(TOPLA_ZAMAN_ASIMI - (time.monotonic() - self.t)))
            d.text((gen / 2, ty + 42), f"{kalan} sn dokunulmazsa iptal", font=f_k, fill=tema.VURGU_SOLUK,
                   anchor="ms")
        else:  # dogrula
            tema.yaz(d, (gen / 2, 70), f"KAYDEDİLDİ · ±{self.hata:.1f} px", tema.font(16, "SemiBold"),
                     tema.IYI, 1.5, "ms")
            d.text((gen / 2, 94), "doğrulama: ekrana dokun, + parmağının altında çıkmalı", font=f_k,
                   fill=tema.SOLUK, anchor="ms")
            kalan = max(0, int(DOGRULA_SURESI - (time.monotonic() - self.t)))
            d.text((gen / 2, yuk - 24), f"{kalan} sn sonra saate dönülür", font=f_k,
                   fill=tema.VURGU_SOLUK, anchor="ms")
            if self.nokta:
                x, y = self.nokta
                d.line((x - 16, y, x + 16, y), fill=tema.UYARI, width=2)
                d.line((x, y - 16, x, y + 16), fill=tema.UYARI, width=2)
                d.text((gen / 2, yuk - 44), f"x={x:.0f} y={y:.0f}", font=f_k, fill=tema.YAZI, anchor="ms")
