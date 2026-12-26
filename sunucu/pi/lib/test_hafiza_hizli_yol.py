# -*- coding: utf-8 -*-
"""`maestro-hafiza ara` hızlı yolu (2026-12-22): yalnız yerel dizini okuyan arama Infisical zincirine girmez.

- Gerçek sh: `ara` hafızanın sahibi olarak doğrudan `/usr/bin/python3 -I hafiza.py`'ye gider; ortamı sabittir (vekil, PYTHON*, MAESTRO_CALISMA ve
  kimlik geçmez), argümanlar, standart girdi ve çıkış kodu aynen. Öteki alt komutlar ve başka kullanıcı kimlikli zincirden geçer.
- hafiza.py: `ara` S3'e hiç gitmez; durumu boş eski kayıtta kimlik yoksa "boş" diye kalıcı yazmaz, sonraki kimlikli komuta bırakır.
Kabuk sınamaları yalnız POSIX'te (Pi, WSL). Çalıştırma: python3 -m pytest -q test_hafiza_hizli_yol.py   (sunucu/pi/lib içinde)
"""
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from unittest import mock

import test_hafiza as th
from test_hafiza import h

BETIK = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "bin", "maestro-hafiza")
SAHTE = """#!/usr/bin/python3 -I
import json, os, sys
json.dump({"ad": "%s", "argv": sys.argv[1:], "ortam": dict(os.environ), "girdi": sys.stdin.read()}, open("%s", "w"))
sys.exit(7)
"""


@unittest.skipUnless(os.name == "posix" and os.path.exists("/usr/bin/python3"), "gerçek kabuk POSIX içindir")
class Kabuk(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="hafiza-hizli-")
        self.addCleanup(shutil.rmtree, self.d, ignore_errors=True)
        self.dokum = os.path.join(self.d, "dokum.json")
        for ad in ("sudo", "python3"):
            self.yaz(ad, SAHTE % (ad, self.dokum))

    def yaz(self, ad, metin):
        yol = os.path.join(self.d, ad)
        with open(yol, "w", encoding="utf-8", newline="\n") as f:
            f.write(metin)
        os.chmod(yol, 0o755)
        return yol

    def kos(self, *arg, ev_dolu=True):
        with open(BETIK, encoding="utf-8") as f:
            metin = f.read()
        self.ev = os.path.join(self.d, "ev")
        os.makedirs(os.path.join(self.ev, "maestro") if ev_dolu else self.ev, exist_ok=True)      # hızlı yolun şartı: çağıranın kendi ~/maestro'su
        self.yaz("id", "#!/bin/sh\necho deneme\n")
        for ad in ("sudo", "python3", "id"):
            self.assertIn("/usr/bin/%s " % ad, metin)
            metin = metin.replace("/usr/bin/%s " % ad, "%s/%s " % (self.d, ad))
        ortam = {"PATH": "/usr/bin:/bin", "HOME": self.ev, "https_proxy": "http://kotu.invalid", "PYTHONPATH": "/tmp/kotu",
                 "MAESTRO_CALISMA": "/tmp/kotu", "AWS_ACCESS_KEY_ID": "x"}
        r = subprocess.run(["sh", self.yaz("betik", metin)] + list(arg), input=b"girdi", env=ortam, capture_output=True, timeout=30)
        self.assertEqual(r.returncode, 7, r.stderr)
        with open(self.dokum, encoding="utf-8") as f:
            return json.load(f)

    def test_ara_dogrudan_ve_bos_ortamla(self):
        d = self.kos("ara", "--limit", "3", "--", "SENSEI $(x) 'hoparlör'")
        self.assertEqual(d["ad"], "python3")
        self.assertEqual(d["argv"], ["-I", "/usr/local/lib/maestro/hafiza.py", "ara", "--limit", "3", "--", "SENSEI $(x) 'hoparlör'"])
        self.assertEqual(d["girdi"], "girdi")
        self.assertLessEqual(set(d["ortam"]), {"PATH", "HOME", "USER", "LOGNAME", "LANG", "PWD", "SHLVL", "_", "LC_CTYPE"})
        self.assertEqual([d["ortam"][k] for k in ("HOME", "USER", "LOGNAME")], [self.ev, "deneme", "deneme"])

    def test_otekiler_kimlikli_zincirden(self):
        for arg in (["durum"], ["oku", "ara"], ["ekle", "--baslik", "ara"], ["aday", "liste"], []):
            with self.subTest(arg):
                d = self.kos(*arg)
                self.assertEqual((d["ad"], d["argv"]), ("sudo", ["-n", "/usr/local/sbin/maestro-kimlikli", "hafiza"] + arg))

    def test_baska_kullanici_kimlikli_zincirden(self):
        self.assertEqual(self.kos("ara", "x", ev_dolu=False)["ad"], "sudo")


class Dizin(th.Temel):
    def ekle(self):
        self.cagir("ekle", "--baslik", "Lodos hosting", "--etiket", "lodos", "--ozet", "Lodos barındırma", "--metin", "Lodos barındırma ayrıntısı")
        c = h.db()
        return c.execute("SELECT id, durum FROM kayit").fetchone()

    def test_ara_s3e_gitmez(self):
        self.ekle()
        with mock.patch.object(h, "rclone", side_effect=AssertionError("S3'e gidildi")):
            self.assertIn("Lodos hosting", str(self.cagir("ara", "lodos")))

    def test_kimliksiz_arama_bos_durumu_kalici_yazmaz(self):
        kimlik, durum = self.ekle()
        c = h.db()
        c.execute("UPDATE kayit SET durum=NULL")
        c.commit()
        c.close()
        os.remove("%s/%s.md" % (h.ILIK, kimlik))
        with mock.patch.object(h, "rclone", side_effect=AssertionError("S3'e gidildi")), mock.patch.dict(os.environ):
            os.environ.pop("AWS_ACCESS_KEY_ID", None)
            self.assertIn("Lodos hosting", str(self.cagir("ara", "lodos")))
        with mock.patch.dict(os.environ, AWS_ACCESS_KEY_ID="x"):     # kimlikli komut S3'teki nottan doldurur
            self.assertEqual(h.db().execute("SELECT durum FROM kayit").fetchone()[0], durum)


if __name__ == "__main__":
    unittest.main()
