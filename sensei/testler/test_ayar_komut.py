"""sensei-ayar (0.7.1): girdi doğrulaması ve ekran uygulamasının "ayar" denetim komutu (yalnız dinleme penceresi ve
mikrofon duyarlılığı; uygulamanın kendi yazma yolu, ses istemcisine bildirim). Uygulama sınaması Linux ister."""

import json
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from sensei import ayar_komut as ak  # noqa: E402

LINUX = sys.platform.startswith("linux")


class Dogrulama(unittest.TestCase):
    def test_dogrula(self):
        self.assertEqual(ak.dogrula("pencere", "40"), {"islem": "pencere", "deger": 40})
        for kotu in ("30", "x", None, "-40"):
            with self.assertRaises(ValueError):
                ak.dogrula("pencere", kotu)
        self.assertEqual(ak.dogrula("duyarlilik", "Yüksek"), {"islem": "duyarlilik", "deger": "yuksek"})
        self.assertEqual(ak.dogrula("duyarlilik", "düşük"), {"islem": "duyarlilik", "deger": "dusuk"})
        with self.assertRaises(ValueError):
            ak.dogrula("duyarlilik", "cok")
        self.assertEqual(ak.dogrula("durum"), {"islem": "durum"})
        with self.assertRaises(ValueError):
            ak.dogrula("durum", "x")
        with self.assertRaises(ValueError):
            ak.dogrula("replik", "kapali")


@unittest.skipUnless(LINUX, "Uygulama Linux ister (fcntl)")
class UygulamaAyarKomutu(unittest.TestCase):
    def test_yalniz_iki_ayar_kendi_yazma_yoluyla(self):
        from test_dayaniklilik import yeni_uygulama
        from sensei import ayar as am
        with tempfile.TemporaryDirectory() as d:
            yol = os.path.join(d, "ayar.json")
            u = yeni_uygulama(d)
            with mock.patch.object(am, "AYAR_YOLU", yol), mock.patch.object(u, "ses_pencere") as sp,                     mock.patch.object(u, "ses_duyarlilik") as sd:
                c = json.loads(u.komut_isle('ayar {"islem":"pencere","deger":60}'))
                self.assertTrue(c["tamam"])
                self.assertEqual(c["pencere_sn"], 60)
                sp.assert_called_once_with(60)
                with open(yol, encoding="utf-8") as f:
                    self.assertEqual(json.load(f)["dinleme_pencere_sn"], 60)
                c = json.loads(u.komut_isle('ayar {"islem":"duyarlilik","deger":"yuksek"}'))
                self.assertEqual(c["kazanc"], 16)
                sd.assert_called_once_with("yuksek")
                c = json.loads(u.komut_isle('ayar {"islem":"pencere","deger":45}'))
                self.assertFalse(c["tamam"])
                self.assertEqual(c["kod"], "dogrulama")
                self.assertFalse(json.loads(u.komut_isle('ayar {"islem":"replik","deger":false}'))["tamam"])
                c = json.loads(u.komut_isle('ayar {"islem":"durum"}'))
                self.assertEqual((c["pencere_sn"], c["duyarlilik"]), (60, "yuksek"))
                c = json.loads(u.komut_isle('ayar {"islem":"pencere","deger":40}'))
                with open(yol, encoding="utf-8") as f:
                    self.assertNotIn("dinleme_pencere_sn", json.load(f), "varsayılana dönünce dosyadan çıkar")


if __name__ == "__main__":
    unittest.main()
