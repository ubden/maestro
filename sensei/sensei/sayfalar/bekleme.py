"""Bekleme (ana) sayfası: koca dijital saat, saniye çubuğu, Türkçe tarih, durum şeridi."""

import time

from PIL import Image, ImageDraw, ImageFilter

from .. import tema
from ..veri import guc_coz, sinyal_seviyesi
from .temel import Sayfa

AYLAR = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos",
         "Eylül", "Ekim", "Kasım", "Aralık"]
GUNLER = ["Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar"]

SAAT_BOY = 158          # px; 4 rakam + dar iki nokta ≈ 445 px genişlik
SAAT_AGIRLIK = "Medium"
SAAT_UST = 26           # saat katmanının üst kenarı (parıltı payı dahil)
PAY = 14                # parıltı için katman kenar payı
SERIT_UST = 238         # durum şeridi paneli


def tarih_metni(lt):
    return f"{lt.tm_mday} {AYLAR[lt.tm_mon - 1]} {lt.tm_year}", GUNLER[lt.tm_wday]


class Bekleme(Sayfa):
    ad = "bekleme"
    baslik = "BEKLEME"

    def __init__(self):
        self._anahtar = None
        self._maske = None
        self._parilti = None
        self._rakam_alt = 0

    def sag_baslik(self, b):
        return f"{int(time.strftime('%V', b.lt))}. HAFTA · {time.strftime('%Z', b.lt)}"

    # -- saat katmanı (dakikada bir yeniden üretilir)
    def _saat_katmani(self, hhmm):
        if hhmm == self._anahtar:
            return
        f = tema.font(SAAT_BOY, SAAT_AGIRLIK)
        rakam = f.getlength("0")
        iki_nokta = rakam * 0.6
        ust = f.getbbox("0", anchor="ls")[1]      # taban çizgisine göre rakam üstü (negatif)
        gen = int(rakam * 4 + iki_nokta) + PAY * 2
        yuk = -ust + PAY * 2
        maske = Image.new("L", (gen, yuk), 0)
        md = ImageDraw.Draw(maske)
        taban = PAY - ust
        x = PAY
        for harf in hhmm:
            w = iki_nokta if harf == ":" else rakam
            md.text((x + w / 2, taban), harf, font=f, fill=255, anchor="ms")
            x += w
        parilti = maske.filter(ImageFilter.GaussianBlur(7)).point(lambda v: int(v * 0.5))
        self._anahtar, self._maske, self._parilti = hhmm, maske, parilti
        self._rakam_alt = SAAT_UST + taban

    def ciz(self, img, d, b):
        lt = b.lt
        gen = b.gen
        self._saat_katmani(f"{lt.tm_hour:02d}:{lt.tm_min:02d}")
        x = (gen - self._maske.width) // 2
        img.paste(tema.VURGU, (x, SAAT_UST), self._parilti)
        img.paste(tema.YAZI, (x, SAAT_UST), self._maske)

        # saniye çubuğu: 60 bölme, her 5'te bir uzun
        sn = lt.tm_sec
        f_sn = tema.font(17, "SemiBold")
        adim, bolme = 7, 5
        cubuk_gen = 60 * adim - (adim - bolme)
        sn_gen = f_sn.getlength("00")
        grup = cubuk_gen + 12 + sn_gen
        x0 = int((gen - grup) / 2)
        y_alt = self._rakam_alt + 22
        for i in range(60):
            h = 9 if i % 5 == 0 else 5
            renk = tema.YAZI if i == sn else (tema.VURGU if i < sn else tema.CIZGI)
            xi = x0 + i * adim
            d.rectangle((xi, y_alt - h + 1, xi + bolme - 1, y_alt), fill=renk)
        d.text((x0 + cubuk_gen + 12, y_alt + 1), f"{sn:02d}", font=f_sn, fill=tema.YAZI, anchor="ls")

        # tarih
        gun_ay_yil, gun = tarih_metni(lt)
        f_t = tema.font(22)
        w1 = f_t.getlength(gun_ay_yil + " ")
        w2 = f_t.getlength(gun)
        tx = (gen - (w1 + w2)) / 2
        ty = y_alt + 36
        d.text((tx, ty), gun_ay_yil + " ", font=f_t, fill=tema.YAZI, anchor="ls")
        d.text((tx + w1, ty), gun, font=f_t, fill=tema.VURGU, anchor="ls")

        self._durum_seridi(d, b)

    # -- durum şeridi
    def _durum_seridi(self, d, b):
        du = b.durum
        hucreler = []

        if not du.maestro_url:
            hucreler.append(("MAESTRO", tema.SOLUK, "TANIMLI DEĞİL", "led"))
        elif du.maestro_bagli is None:
            hucreler.append(("MAESTRO", tema.SOLUK, "DENENİYOR", "led"))
        elif du.maestro_bagli:
            hucreler.append(("MAESTRO", tema.IYI, f"BAĞLI {du.maestro_surum}", "led"))
        else:
            hucreler.append(("MAESTRO", tema.KOTU, "KOPUK", "led"))

        if du.arayuz and not du.arayuz.startswith("wl"):
            hucreler.append(("AĞ", tema.IYI, "KABLOLU", "led"))
        elif du.wifi_dbm is None:
            hucreler.append(("WI-FI", tema.KOTU, "BAĞLI DEĞİL", "led"))
        else:
            seviye = sinyal_seviyesi(du.wifi_dbm)
            renk = tema.IYI if seviye >= 3 else (tema.UYARI if seviye == 2 else tema.KOTU)
            hucreler.append(("WI-FI", renk, du.wifi_ssid or "?", ("sinyal", seviye)))

        if du.internet is None:
            hucreler.append(("İNTERNET", tema.SOLUK, "?", "led"))
        else:
            hucreler.append(("İNTERNET", tema.IYI if du.internet else tema.KOTU,
                             "VAR" if du.internet else "YOK", "led"))

        simdi_sorun, gecmis_sorun = guc_coz(du.guc_kod)
        if simdi_sorun:
            metin = "VOLTAJ DÜŞÜK" if "DÜŞÜK VOLTAJ" in simdi_sorun else simdi_sorun[0]
            hucreler.append(("GÜÇ", tema.KOTU, metin, "ucgen"))
        elif gecmis_sorun:
            metin = "VOLTAJ DÜŞTÜ" if "DÜŞÜK VOLTAJ" in gecmis_sorun else gecmis_sorun[0]
            hucreler.append(("GÜÇ", tema.UYARI, metin, "ucgen"))

        genislikler = [124, 150, 80, 126] if len(hucreler) == 4 else [150, 190, 140]
        x0, y0, x1, y1 = 4, SERIT_UST, b.gen - 5, SERIT_UST + 50
        tema.panel(d, x0, y0, x1, y1)
        f_et = tema.font(10)
        f_de = tema.font(12, "SemiBold")
        x = x0
        for i, ((etiket, renk, deger, simge), w) in enumerate(zip(hucreler, genislikler)):
            if i:
                d.line((x, y0 + 8, x, y1 - 8), fill=tema.CIZGI)
            ix = x + 10
            tema.yaz(d, (ix, y0 + 18), etiket, f_et, tema.SOLUK, 1.6)
            vy = y0 + 38
            if simge == "led":
                tema.led(d, ix + 4, vy - 4, renk, 3)
                dx = 14
            elif simge == "ucgen":
                tema.ucgen(d, ix, vy, 12, renk)
                dx = 17
            else:  # sinyal
                tema.sinyal(d, ix, vy, simge[1], renk)
                dx = 24
            kalan = w - 20 - dx
            # iyi durumda değer beyaz (okunaklı), sorunluysa durumun rengiyle
            d.text((ix + dx, vy), tema.kisalt(deger, f_de, kalan), font=f_de,
                   fill=tema.YAZI if renk == tema.IYI else renk, anchor="ls")
            x += w
