"""`python3 -m sensei.ayar koy`: kur.sh'nin ayar.json'a yazdığı yol; ve merkez adresi boşken açılış."""

import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sensei import ayar as am  # noqa: E402
from sensei import veri  # noqa: E402

ADRES = "https://maestro.example.com/pwa/ajan/saglik"


class Koy(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        self.addCleanup(self.d.cleanup)
        self.yol = os.path.join(self.d.name, "ayar.json")
        y = mock.patch.object(am, "AYAR_YOLU", self.yol)
        y.start()
        self.addCleanup(y.stop)

    def koy(self, *arg):
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            return am.main(["koy", *arg])

    def dosya(self):
        if not os.path.exists(self.yol):
            return None
        with open(self.yol, encoding="utf-8") as f:
            return json.load(f)

    def test_varsayilanlar_bos(self):
        self.assertEqual((am.VARSAYILAN["maestro_saglik_url"], am.VARSAYILAN["hitap"]), ("", ""))

    def test_yazar_ve_otekilere_dokunmaz(self):
        with open(self.yol, "w", encoding="utf-8") as f:
            json.dump({"dokunmatik": {"matris": 1}, "bilinmeyen": 5}, f)
        self.assertEqual(self.koy("maestro_saglik_url", ADRES), 0)
        self.assertEqual(self.koy("hitap", "Ayşe Hanım"), 0)
        self.assertEqual(self.dosya(), {"dokunmatik": {"matris": 1}, "bilinmeyen": 5, "maestro_saglik_url": ADRES,
                                        "hitap": "Ayşe Hanım"})

    def test_turler(self):
        self.assertEqual(self.koy("duyuru_sessiz_saat", "[23, 7]"), 0)
        self.assertEqual(am.yukle()["duyuru_sessiz_saat"], [23, 7])
        self.assertEqual(self.koy("duyuru_sessiz_saat", "gece"), 2)
        self.assertEqual(self.koy("duyuru_sessiz_saat", '{"a": 1}'), 2)

    def test_gecersiz_deger_yazilmaz(self):
        for ad, deger in (("maestro_saglik_url", "maestro.example.com"), ("maestro_saglik_url", "http://maestro.example.com/x"),
                          ("maestro_saglik_url", "https://ad:parola@maestro.example.com/x"),
                          ("hitap", "x" * (am.HITAP_EN_COK + 1)), ("hitap", "{saat}"), ("yok_boyle_ayar", "1")):
            with self.subTest(ad=ad, deger=deger):
                self.assertEqual(self.koy(ad, deger), 2)
        self.assertIsNone(self.dosya())
        self.assertEqual(self.koy("hitap"), 2)                   # eksik değer

    def test_yoksa_var_olana_dokunmaz(self):
        self.assertEqual(self.koy("hitap", "efendim", "--yoksa"), 0)
        self.assertEqual(self.koy("hitap", "başka", "--yoksa"), 0)
        self.assertEqual(self.dosya(), {"hitap": "efendim"})


class MerkezsizAcilis(unittest.TestCase):
    def test_adres_bossa_yoklanmaz(self):
        du = veri.Durum()
        y = veri.MaestroYoklayici(du, "")
        with mock.patch.object(y, "yokla", side_effect=AssertionError("yokladı")):
            y.run()                                              # döngüye girmeden döner
        self.assertEqual((du.maestro_url, du.maestro_bagli), ("", None))


if __name__ == "__main__":
    unittest.main()
