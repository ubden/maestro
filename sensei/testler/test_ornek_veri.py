"""Önizleme araçları uydurma veriyle çizer: ağa, ayar.json'a ve cihaza bakmaz; örnek veride gerçek adres olmaz."""

import os
import re
import socket
import sys
import tempfile
import time
import unittest
from unittest import mock

KOK = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, KOK)
sys.path.insert(0, os.path.join(KOK, "araclar"))

import ornek_veri as ov  # noqa: E402
import ayar_onizleme  # noqa: E402
import belge_gorselleri  # noqa: E402
import onizleme  # noqa: E402
import uyari_onizleme  # noqa: E402
from sensei import tema  # noqa: E402


def _yasak(*a, **k):
    raise AssertionError("önizleme cihaza ya da ağa baktı")


class OrnekVeri(unittest.TestCase):
    def setUp(self):
        eski = os.environ.get("TZ")

        def geri():
            os.environ.pop("TZ", None)
            if eski is not None:
                os.environ["TZ"] = eski
            time.tzset()
        self.addCleanup(geri)

    def test_adresler_belge_araligindan(self):
        ov.saati_sabitle()
        e = ov.Eylemci()
        metin = repr((ov.ayar(), ov.durum().sozluk(), ov.Sistem().olc(), ov.olaylar(), ov.duyurular(), ov.Wifi.agl, ov.Wifi.profil,
                      ov.baglanti_bilgisi(), e.zaman_liste(), e.saat_dilimi(), e.ses_duzey()))
        for ip in re.findall(r"\b\d{1,3}(?:\.\d{1,3}){3}\b", metin):
            self.assertTrue(ip.startswith("192.0.2."), ip)
        for konak in re.findall(r"https?://([^/'\"]+)", metin):
            self.assertRegex(konak, r"(^|\.)example\.com$")

    def test_saat_sabit(self):
        an, *_ = ov.kaynak()
        self.assertEqual(time.strftime("%d.%m.%Y %H:%M:%S", time.localtime(an())), "15.01.2026 10:24:36")

    def test_araclar_cihaza_bakmadan_cizer(self):
        with tempfile.TemporaryDirectory() as g, mock.patch.object(socket, "socket", _yasak), \
                mock.patch.object(ov, "yukle", _yasak), mock.patch.object(ov, "SistemOlcer", _yasak), \
                mock.patch("subprocess.run", _yasak), mock.patch("builtins.print"):
            onizleme.ciz_hepsi(os.path.join(g, "sayfa"))
            ayar_onizleme.ciz_hepsi(os.path.join(g, "ayar"))
            uyari_onizleme.ciz_hepsi(os.path.join(g, "uyari"))
            for kaynak in belge_gorselleri.GORSELLER.values():
                self.assertTrue(os.path.exists(os.path.join(g, kaynak + ".png")), kaynak)
            self.assertEqual(len(os.listdir(os.path.join(g, "ayar"))), 21)

    def test_yazi_tipi_yoksa_durur(self):
        with tempfile.TemporaryDirectory() as g, mock.patch.object(tema, "YAZI_KLASORU", g), mock.patch("builtins.print"):
            self.assertEqual(belge_gorselleri.main([g]), 1)
            self.assertEqual(os.listdir(g), [])


if __name__ == "__main__":
    unittest.main()
