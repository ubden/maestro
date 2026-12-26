"""Ses istemcisinin durum makinesi ve yüz sürücüsü (sensei/ses/durum.py).

Üretilen her `yuz`/`olay` satırı ekranın kendi ayrıştırıcısıyla (sensei/yuz.py) denetlenir: istemci ile ekran
arasındaki sözleşme bozulursa bu sınama düşer. Pillow ve /dev/fb0 gerekmez.
"""

import json
import os
import sys
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sensei import yuz as yz  # noqa: E402
from sensei.ses import durum as dm  # noqa: E402


class Saat:
    def __init__(self, t=100.0):
        self.t = t

    def __call__(self):
        return self.t


def ekran_ayristir(satir):
    """Satırı ekranın yaptığı gibi çözer: (komut, alanlar)."""
    komut, govde = satir.split(" ", 1)
    if komut == "yuz":
        return komut, yz.ayristir_yuz(govde)
    return komut, yz.ayristir_olay(govde)


class SahteGonderici:
    def __init__(self, cevap='{"tamam": true}', hata=None):
        self.satirlar, self.cevap, self.hata = [], cevap, hata

    def __call__(self, satir):
        if self.hata:
            raise self.hata
        self.satirlar.append(satir)
        return self.cevap


class DurumMakinesiSinama(unittest.TestCase):
    def setUp(self):
        self.saat = Saat()
        self.surucu = dm.YuzSurucu(None, kayit=lambda m: None, saat=self.saat)
        self.d = dm.DurumMakinesi(self.surucu, self.saat)

    def alanlar(self):
        return [ekran_ayristir(s)[1] for s in self.surucu.gonderilen]

    def test_tam_tur(self):
        for yeni in ("anliyor", "dusunuyor", "konusuyor", "onay", "konusuyor", "dusunuyor", "uyku"):
            self.assertTrue(self.d.gec(yeni))
        self.assertEqual([a["durum"] for a in self.alanlar()],
                         ["anliyor", "dusunuyor", "konusuyor", "onay", "konusuyor", "dusunuyor", "uyku"])

    def test_dinliyor_yuzde_duyuyor(self):
        self.d.gec("dinliyor", metin="sensei saat")
        self.assertEqual(self.alanlar()[-1], {"durum": "duyuyor", "metin": "sensei saat"})

    def test_gecersiz_gecis(self):
        for a, b in (("uyku", "dusunuyor"), ("uyku", "onay"), ("mik_yok", "konusuyor")):
            d = dm.DurumMakinesi(None)
            d.durum = a
            with self.assertRaises(dm.GecersizGecis, msg=f"{a}→{b}"):
                d.gec(b)

    def test_uyku_ve_hata_her_yerden(self):
        for a in dm.DURUMLAR:
            for b in ("uyku", "hata"):
                d = dm.DurumMakinesi(None)
                d.durum = a
                d.gec(b)
                self.assertEqual(d.durum, b)

    def test_her_durum_ekranda_gecerli(self):
        self.assertEqual(set(dm.YUZ_KARSILIGI), set(dm.DURUMLAR))
        for durum in dm.DURUMLAR:
            satir = dm.yuz_satirlari({"durum": dm.YUZ_KARSILIGI[durum]})[0]
            self.assertEqual(ekran_ayristir(satir)[1]["durum"], dm.YUZ_KARSILIGI[durum])

    def test_ayni_durum_yalniz_alan(self):
        self.d.gec("anliyor", metin="a")
        self.assertFalse(self.d.gec("anliyor", metin="b"))
        self.assertEqual(self.alanlar()[-1], {"metin": "b"})
        n = len(self.surucu.gonderilen)
        self.assertFalse(self.d.gec("anliyor"))           # değişiklik yok: komut da yok
        self.assertEqual(len(self.surucu.gonderilen), n)

    def test_bilinmeyen_durum(self):
        with self.assertRaises(ValueError):
            self.d.gec("uyuyor")

    def test_konusma_zarfi(self):
        self.d.gec("anliyor")
        self.d.gec("dusunuyor")
        self.d.gec("konusuyor", metin="Merhaba", zarf=[0.1, 0.5, 1.0], bas=99.5)
        a = self.alanlar()[-1]
        self.assertEqual(a, {"durum": "konusuyor", "metin": "Merhaba", "zarf": (0.1, 0.5, 1.0), "bas": 99.5})

    def test_uyanik_tut(self):
        self.assertFalse(self.d.uyanik_tut())             # uykuda gerekmez
        self.d.gec("anliyor")
        self.d.gec("dusunuyor")
        self.saat.t += 30
        self.assertFalse(self.d.uyanik_tut())
        self.saat.t += 31
        self.assertTrue(self.d.uyanik_tut())
        self.assertEqual(self.surucu.gonderilen[-1], "yuz {}")
        self.assertFalse(self.d.uyanik_tut())

    def test_gecmis(self):
        self.d.gec("anliyor")
        self.d.gec("hata", ileti="x")
        self.assertEqual([d for _, d in self.d.gecmis], ["anliyor", "hata"])


class YuzSatirlari(unittest.TestCase):
    def test_kisa_tek_satir(self):
        self.assertEqual(dm.yuz_satirlari({"durum": "uyku"}), ['yuz {"durum":"uyku"}'])

    def test_uzun_zarf_ve_metin_bolunur(self):
        zarf = [0.12] * dm.ZARF_PARCA
        metin = "ğ" * 1500                                  # 3000 bayt + zarf 2000 bayt: tek satıra sığmaz
        satirlar = dm.yuz_satirlari({"durum": "konusuyor", "metin": metin, "zarf": zarf, "bas": 5.0})
        self.assertEqual(len(satirlar), 2)
        for s in satirlar:
            self.assertLess(len(s.encode("utf-8")), dm.SATIR_SINIRI)
        birlesik = {}
        for s in satirlar:
            birlesik.update(ekran_ayristir(s)[1])
        self.assertEqual(len(birlesik["zarf"]), dm.ZARF_PARCA)
        self.assertEqual(birlesik["durum"], "konusuyor")
        self.assertTrue(birlesik["metin"])

    def test_zarf_parcasi_metinle_sigar(self):
        s = dm.yuz_satirlari({"durum": "konusuyor", "metin": "ş" * yz.METIN_EN_COK, "zarf": [0.55] * dm.ZARF_PARCA,
                              "bas": 12345.678})
        self.assertEqual(len(s), 1)

    def test_tek_basina_sigmayan_zarf_kirpilir(self):
        s = dm.yuz_satirlari({"zarf": [0.55] * 2000})
        self.assertEqual(len(s), 1)
        self.assertLess(len(s[0].encode("utf-8")), dm.SATIR_SINIRI)
        self.assertGreater(len(ekran_ayristir(s[0])[1]["zarf"]), 500)


class YuzSurucuSinama(unittest.TestCase):
    def test_sirayla_gider(self):
        g = SahteGonderici()
        s = dm.YuzSurucu(g, kayit=lambda m: None)
        for i in range(20):
            s.yuz(metin=f"m{i}")
        s.olay("kullanici", "Saat kaç?")
        s.bosalt()
        self.assertEqual(len(g.satirlar), 21)
        self.assertEqual([json.loads(x[4:])["metin"] for x in g.satirlar[:20]], [f"m{i}" for i in range(20)])
        komut, o = ekran_ayristir(g.satirlar[-1])
        self.assertEqual((komut, o["tur"], o["metin"]), ("olay", "kullanici", "Saat kaç?"))
        self.assertLess(abs(o["zaman"] - time.time()), 5)

    def test_ekran_yoksa_coker_degil(self):
        kayit = []
        s = dm.YuzSurucu(SahteGonderici(hata=FileNotFoundError(2, "yok")), kayit=kayit.append)
        s.yuz(durum="uyku")
        s.yuz(durum="anliyor")
        s.bosalt()
        self.assertEqual(s.hatalar, 2)
        self.assertEqual(len(kayit), 1)               # bir kez yazılır

    def test_ekran_reddi_sayilir(self):
        kayit = []
        s = dm.YuzSurucu(SahteGonderici(cevap='{"hata": "bilinmeyen durum"}'), kayit=kayit.append)
        s.yuz(durum="uyku")
        s.bosalt()
        self.assertEqual(s.hatalar, 1)
        self.assertIn("reddetti", kayit[0])

    def test_bos_olay_gitmez(self):
        s = dm.YuzSurucu(None)
        s.olay("bilgi", "   ")
        self.assertEqual(s.gonderilen, [])


if __name__ == "__main__":
    unittest.main()
