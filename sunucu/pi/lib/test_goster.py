# -*- coding: utf-8 -*-
"""maestro-goster'in içerik girişi (2026-12-02 sınaması H5): heredoc'lu komut Claude Code'da onay kartı çıkarıyordu; içerik
--dosya (Write ile ~/maestro/gecici/ altına yazılmış dosya) ya da --veri ile verilir. Panel çağrılmaz.

Çalıştırma:  python -m unittest test_goster -v   (sunucu/pi/lib içinde)
"""
import argparse
import importlib.machinery
import importlib.util
import os
import shutil
import tempfile
import unittest

BURA = os.path.dirname(os.path.abspath(__file__))
_y = os.path.join(BURA, "..", "bin", "maestro-goster")
_yukleyici = importlib.machinery.SourceFileLoader("maestro_goster", _y)
_spec = importlib.util.spec_from_loader("maestro_goster", _yukleyici)
g = importlib.util.module_from_spec(_spec)
_yukleyici.exec_module(g)


class IcerikOku(unittest.TestCase):
    def setUp(self):
        self.kok = tempfile.mkdtemp(prefix="goster-kok-")
        self.addCleanup(shutil.rmtree, self.kok, True)
        os.makedirs(os.path.join(self.kok, "gecici"))
        os.makedirs(os.path.join(self.kok, ".claude"))
        self.dis = tempfile.mkdtemp(prefix="goster-dis-", dir="/var/tmp" if os.path.isdir("/var/tmp") else None)      # /tmp serbesttir
        self.addCleanup(shutil.rmtree, self.dis, True)

    def yaz(self, yol, metin):
        with open(yol, "w", encoding="utf-8") as f:
            f.write(metin)
        return yol

    def oku(self, **kw):
        a = argparse.Namespace(veri=kw.get("veri"), dosya=kw.get("dosya", ""))
        return g.icerik_oku(a, self.kok)

    def test_dosyadan_ve_argumandan(self):
        self.yaz(os.path.join(self.kok, "gecici", "t.json"), '{"sutunlar": ["Ajan"], "satirlar": [["SENSEI"]]}')
        self.assertIn("SENSEI", self.oku(dosya="gecici/t.json"), "göreli yol ~/maestro'ya göre")
        self.assertIn("SENSEI", self.oku(dosya=os.path.join(self.kok, "gecici", "t.json")))
        self.assertEqual(self.oku(veri="| a | b |\n|---|---|\n| Pi'nin | 1 |"), "| a | b |\n|---|---|\n| Pi'nin | 1 |")
        sut, sat = g.tablo_coz(self.oku(dosya="gecici/t.json"))
        self.assertEqual((sut, sat), (["Ajan"], [["SENSEI"]]))

    def test_disaridaki_ve_ayar_dosyasi_reddedilir(self):
        dis = self.yaz(os.path.join(self.dis, "gizli.txt"), "anahtar")
        ayar = self.yaz(os.path.join(self.kok, ".claude", "settings.json"), "{}")
        for yol in (dis, ayar, os.path.relpath(dis, self.kok)):
            with self.subTest(yol), self.assertRaises(SystemExit) as h:
                self.oku(dosya=yol)
            self.assertEqual(h.exception.code, 1)

    def test_bos_ve_okunamayan(self):
        self.yaz(os.path.join(self.kok, "gecici", "bos.md"), "  \n")
        for kw in ({"dosya": "gecici/bos.md"}, {"dosya": "gecici/yok.md"}, {"veri": " "}):
            with self.subTest(kw), self.assertRaises(SystemExit):
                self.oku(**kw)


if __name__ == "__main__":
    unittest.main()
