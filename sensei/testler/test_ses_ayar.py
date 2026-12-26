"""Ses istemcisi ayarları (sensei/ses/ayar.py): ayar.json "ses" nesnesinin doğrulanması."""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sensei.ses import ayar as sa  # noqa: E402


class AyarCoz(unittest.TestCase):
    def test_yoksa_varsayilan(self):
        a, u = sa.coz(None)
        self.assertEqual((a, u), (sa.VARSAYILAN, []))
        self.assertEqual(a["uyandirma_sozcugu"], "sensei")
        self.assertFalse(a["kart_sesli_oku"])

    def test_gecerli_degerler(self):
        a, u = sa.coz({"en_uzun_oturum_sn": 240, "hoparlor": " plughw:CARD=Speaker,DEV=0 ", "sesli_yanit": False,
                       "uyandirma_sozcugu": "maestro"})
        self.assertEqual(u, [])
        self.assertEqual((a["en_uzun_oturum_sn"], a["hoparlor"], a["sesli_yanit"], a["uyandirma_sozcugu"]),
                         (240, "plughw:CARD=Speaker,DEV=0", False, "maestro"))

    def test_gecersizler_varsayilana_doner(self):
        a, u = sa.coz({"en_uzun_oturum_sn": 5, "sessizlik_sn": "60", "sesli_yanit": "evet", "mikrofon": "",
                       "uyandirma_sozcugu": "  ", "bilinmeyen": 1, "hata_gosterim_sn": True})
        self.assertEqual(len(u), 7)
        for k in ("en_uzun_oturum_sn", "sessizlik_sn", "sesli_yanit", "mikrofon", "uyandirma_sozcugu", "hata_gosterim_sn"):
            self.assertEqual(a[k], sa.VARSAYILAN[k])
        self.assertNotIn("bilinmeyen", a)

    def test_nesne_degilse(self):
        a, u = sa.coz([1, 2])
        self.assertEqual(a, sa.VARSAYILAN)
        self.assertEqual(len(u), 1)


if __name__ == "__main__":
    unittest.main()
