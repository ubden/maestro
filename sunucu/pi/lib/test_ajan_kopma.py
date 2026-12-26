# -*- coding: utf-8 -*-
"""ajan-kopma.py (merkezin kopma kancası): yük biçimi, Slack kümesi kapalıyken sessizlik, birleşik ve düz gönderim. Slack sahtedir.

Çalıştırma:  python -m pytest test_ajan_kopma.py   (sunucu/pi/lib içinde)
"""
import importlib.util
import io
import os
import sys
import unittest
from contextlib import redirect_stderr
from unittest import mock

BURA = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BURA)
import kararlilik as kr  # noqa: E402
import test_ayar as ta  # noqa: E402

_t = importlib.util.spec_from_file_location("ajan_kopma", os.path.join(BURA, "ajan-kopma.py"))
kopma = importlib.util.module_from_spec(_t)
_t.loader.exec_module(kopma)
ORTAM = {"MAESTRO_AJAN_AD": "Ana <PC>", "MAESTRO_AJAN_HOST": "poyraz1", "MAESTRO_SON_GORULME": "2026-12-01T10:00:00Z", "MAESTRO_CEVRIMDISI_SN": "600"}


class Kopma(unittest.TestCase):
    def setUp(self):
        self.k = ta.yalit(self)
        ta.ayarla(MAESTRO_KUMELER="slack")
        self.giden, self.yanit = [], [{"ok": True, "kanal": "D1", "ts": "1.1"}]
        for y in (mock.patch.dict(os.environ, ORTAM), mock.patch.object(sys, "argv", ["ajan-kopma.py"]), mock.patch.object(kr, "DURUM_DIZIN", self.k),
                  mock.patch.object(kr, "slack_surec", self.slack), mock.patch.object(kr.Birlestirici.__init__, "__defaults__", self.varsayilanlar())):
            y.start()
            self.addCleanup(y.stop)

    def varsayilanlar(self):
        return tuple(self.slack if x is kr.slack_surec else x for x in kr.Birlestirici.__init__.__defaults__)

    def slack(self, yontem, yuk):
        self.giden.append((yontem, yuk))
        return self.yanit.pop(0) if len(self.yanit) > 1 else self.yanit[0]

    def kos(self):
        with redirect_stderr(io.StringIO()) as hata:
            return kopma.main(), hata.getvalue()

    def test_yuk(self):
        y = kopma.yuk(ORTAM)
        self.assertEqual(y["blocks"][0]["elements"], [{"type": "mrkdwn", "text": "*Maestro · Ajanlar*"}])
        self.assertIn("*Ana &lt;PC&gt;*", y["attachments"][0]["blocks"][0]["text"]["text"])
        self.assertIn("10 dk çevrimdışı", y["attachments"][0]["blocks"][1]["elements"][0]["text"])

    def test_kume_kapaliysa_sessiz(self):
        ta.ayarla()
        self.assertEqual(self.kos(), (0, ""))
        self.assertEqual(self.giden, [])

    def test_birlesik_tek_mesaj(self):
        self.assertEqual(self.kos(), (0, ""))
        self.assertEqual([m for m, _ in self.giden], ["chat.postMessage"])
        self.assertIn("Ana <PC>", self.giden[0][1]["text"])

    def test_birlesik_olmazsa_duz_mesaj_o_da_olmazsa_1(self):
        self.yanit = [{"ok": False, "hata": "yok"}, {"ok": True, "kanal": "D1", "ts": "1.2"}]
        kod, hata = self.kos()
        self.assertEqual((kod, len(self.giden)), (0, 2), hata)
        self.yanit = [{"ok": False, "hata": "yok"}]
        kod, hata = self.kos()
        self.assertEqual(kod, 1)
        self.assertIn("Slack'e gönderilemedi: yok", hata)


if __name__ == "__main__":
    unittest.main()
