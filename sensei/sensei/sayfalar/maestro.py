"""Maestro sayfası: bağlantı durumu, sürüm, son başarılı yoklama, son olaylar; duyurular (yoksa ajanlar yer tutucu).

Son olaylar denetim soketindeki `olay` komutundan gelir (yalnız bellekte, son 20). Hiç olay
yoksa ve ajan listesi için yer tutucu "henüz bağlı değil" yazar; uydurma veri gösterilmez.
"""

import time

from .. import tema
from ..veri import once_metni
from .temel import Sayfa

OLAY_RENK = {
    "kullanici": tema.VURGU,
    "maestro": tema.IYI,
    "onay": tema.UYARI,
    "hata": tema.KOTU,
    "bilgi": tema.SOLUK,
}


def _olay_paneli(d, x0, y0, x1, y1, olaylar):
    """Son olaylar, yeniden eskiye: SS:DD, tür ışığı, metin (tek satır, kısaltılmış)."""
    tema.panel(d, x0, y0, x1, y1, "SON OLAYLAR", f"{len(olaylar)} kayıt")
    f = tema.font(10)
    f_m = tema.font(10, "Medium")
    y = y0 + 33
    for o in reversed(olaylar):
        if y > y1 - 6:
            break
        renk = OLAY_RENK.get(o["tur"], tema.SOLUK)
        d.text((x0 + 10, y), time.strftime("%H:%M", time.localtime(o["zaman"])), font=f,
               fill=tema.SOLUK, anchor="ls")
        d.rectangle((x0 + 46, y - 6, x0 + 49, y - 3), fill=renk)
        yazi_renk = renk if o["tur"] in ("onay", "hata") else tema.YAZI
        d.text((x0 + 56, y), tema.kisalt(o["metin"], f_m, x1 - x0 - 66), font=f_m, fill=yazi_renk,
               anchor="ls")
        y += 15


DUYURU_RENK = {"bilgi": tema.VURGU, "uyari": tema.UYARI, "kritik": tema.KOTU}


def _duyuru_paneli(d, x0, y0, x1, y1, duyurular):
    """Son duyurular (sensei-duyur), yeniden eskiye: SS:DD, şiddet ışığı, metin. Sessiz saatte gösterilmeyenler ve
    çözülen (kaynağı "çözüldü" bildiren) duyurular soluk; çözülme bildiriminin ışığı yeşil."""
    tema.panel(d, x0, y0, x1, y1, "DUYURULAR", f"{len(duyurular)} kayıt")
    f = tema.font(10)
    f_m = tema.font(10, "Medium")
    y = y0 + 33
    for o in reversed(duyurular):
        if y > y1 - 6:
            break
        cozuldu = o.get("durum") == "cozuldu"
        renk = tema.IYI if cozuldu and o.get("kapatilan") else DUYURU_RENK.get(o.get("siddet"), tema.SOLUK)
        d.text((x0 + 10, y), time.strftime("%H:%M", time.localtime(o["zaman"])), font=f, fill=tema.SOLUK, anchor="ls")
        d.rectangle((x0 + 46, y - 6, x0 + 49, y - 3), fill=renk)
        sessiz = o.get("durum") == "sessiz_saat" or (cozuldu and not o.get("kapatilan"))
        metin = (f"{o['kaynak']}: " if o.get("kaynak") else "") + o["metin"]
        d.text((x0 + 56, y), tema.kisalt(metin, f_m, x1 - x0 - 66), font=f_m,
               fill=tema.SOLUK if sessiz else (renk if o.get("siddet") == "kritik" else tema.YAZI), anchor="ls")
        y += 15


def _bos_panel(d, x0, y0, x1, y1, baslik, satirlar):
    tema.panel(d, x0, y0, x1, y1, baslik, "veri yok")
    d.text((x0 + 12, y0 + 42), "henüz bağlı değil", font=tema.font(13, "Medium"), fill=tema.SOLUK, anchor="ls")
    f = tema.font(10)
    for i, s in enumerate(satirlar):
        d.text((x0 + 12, y0 + 64 + i * 15), s, font=f, fill=tema.VURGU_SOLUK, anchor="ls")
    # boş liste çizgileri (yer tutucu)
    for i in range(3):
        y = y0 + 106 + i * 10
        if y < y1 - 6:
            tema.cubuk(d, x0 + 12, y, x1 - x0 - 24, 2, 0, tema.CIZGI, adim=6, dolu=3)


class Maestro(Sayfa):
    ad = "maestro"
    baslik = "MAESTRO"

    def ciz(self, img, d, b):
        du = b.durum
        x0, y0, x1, y1 = 6, 32, b.gen - 7, 154
        url = (du.maestro_url or "").replace("https://", "")
        tema.panel(d, x0, y0, x1, y1, "BAĞLANTI", "sağlık ucu · 30 sn")

        if not du.maestro_url:
            renk, metin = tema.SOLUK, "TANIMLI DEĞİL"
        elif du.maestro_bagli is None:
            renk, metin = tema.SOLUK, "DENENİYOR"
        elif du.maestro_bagli:
            renk, metin = tema.IYI, "BAĞLI"
        else:
            renk, metin = tema.KOTU, "KOPUK"
        tema.led(d, x0 + 18, y0 + 41, renk, 6)
        f_buyuk = tema.font(24, "SemiBold")
        d.text((x0 + 34, y0 + 50), metin, font=f_buyuk, fill=renk, anchor="ls")
        tema.yaz(d, (x1 - 12, y0 + 32), "SÜRÜM", tema.font(10), tema.SOLUK, 1.6, "rs")
        d.text((x1 - 12, y0 + 52), du.maestro_surum or "?", font=tema.font(20, "Medium"),
               fill=tema.YAZI if du.maestro_surum else tema.SOLUK, anchor="rs")

        f = tema.font(12, "Medium")
        kx, vx = x0 + 12, x0 + 128
        y = y0 + 69

        def satir(anahtar, deger, renk=tema.YAZI):
            nonlocal y
            tema.yaz(d, (kx, y), anahtar, tema.font(10), tema.SOLUK, 1.2)
            d.text((vx, y), tema.kisalt(deger, f, x1 - vx - 10), font=f, fill=renk, anchor="ls")
            y += 16

        if du.maestro_son_basari:
            satir("SON BAŞARILI", time.strftime("%H:%M:%S", time.localtime(du.maestro_son_basari))
                  + " · " + once_metni(b.simdi - du.maestro_son_basari))
        else:
            satir("SON BAŞARILI", "henüz yok", tema.SOLUK)
        if du.maestro_bagli is False and du.maestro_hata:
            satir("SON HATA", du.maestro_hata, tema.KOTU)
        else:
            satir("YANIT", f"{du.maestro_gecikme_ms} ms" if du.maestro_gecikme_ms is not None else "?")
        if du.maestro_sonraki:
            satir("SONRAKİ", f"{max(0, int(du.maestro_sonraki - b.simdi))} sn sonra")
        else:
            satir("SONRAKİ", "?", tema.SOLUK)
        tema.yaz(d, (kx, y), "UÇ", tema.font(10), tema.SOLUK, 1.2)
        d.text((vx, y), tema.kisalt(url or "ayar.json: maestro_saglik_url boş", tema.font(10), x1 - vx - 10), font=tema.font(10),
               fill=tema.VURGU_SOLUK, anchor="ls")

        if getattr(b, "duyurular", ()):
            _duyuru_paneli(d, 6, 160, 236, 296, b.duyurular)
        else:
            _bos_panel(d, 6, 160, 236, 296, "AJANLAR", ["Maestro ajan listesi", "bu ekrana bağlanmadı."])
        if b.olaylar:
            _olay_paneli(d, 244, 160, b.gen - 7, 296, b.olaylar)
        else:
            _bos_panel(d, 244, 160, b.gen - 7, 296, "SON OLAYLAR", ["Olay akışı için kaynak", "henüz tanımlanmadı."])
