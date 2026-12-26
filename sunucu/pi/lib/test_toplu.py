# -*- coding: utf-8 -*-
"""maestro-toplu: okumalar gerçekten aynı anda koşar, yetki genişlemez, çıktı sırası ve sınırı korunur.

- Yetki: listedeki her okuma, depodaki izin listesinde de kartsızdır (araç yeni bir şey açamaz); yazan komut, sor / ret satırına uyan
  komut, tırnakla bölünmüş yazım, boru, zincir, yönlendirme, değişken çalışmaz; izin dosyası okunamazsa hiçbir şey çalışmaz.
- Koşu: üç birer saniyelik komut iki saniyeden kısa sürer; süresi dolan komut ötekilerin çıktısını götürmez.
Çalıştırma:  python3 -W error -m unittest test_toplu -v   (sunucu/pi/lib içinde; süreçli sınamalar yalnız POSIX'te)
"""
import contextlib
import importlib.machinery
import importlib.util
import io
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

BURA = os.path.dirname(os.path.abspath(__file__))
PI = os.path.dirname(BURA)
YOL = os.path.join(PI, "bin", "maestro-toplu")
AYAR = os.path.join(PI, "calisma-alani", ".claude", "settings.json")
_y = importlib.machinery.SourceFileLoader("maestro_toplu", YOL)
sys.dont_write_bytecode = True
toplu = importlib.util.module_from_spec(importlib.util.spec_from_loader("maestro_toplu", _y))
_y.exec_module(toplu)


class Yetki(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.izin, cls.engel = toplu.izinler((AYAR,))

    def coz(self, k):
        return toplu.coz(k, self.izin, self.engel)

    def test_listedeki_her_okuma_izin_listesinde_kartsiz(self):
        for ad, altlar in toplu.OKUMALAR.items():
            for alt in altlar:
                for ek in ("", " x"):
                    k = (ad + " " + alt).strip() + ek
                    if any(d.fullmatch(k) for d in self.izin):
                        break
                with self.subTest(k=k):
                    self.assertEqual(self.coz(k), (k.split(), ""))

    def test_yazan_ve_kartli_komutlar_calismaz(self):
        for k in ("maestro-hafiza ekle --baslik x", "maestro-mail taslak a@b.c", "maestro-not degistir x", "maestro-gorev ac x", "maestro-engine ac x y",
                  "maestro-ajan tv tus salon ok", "maestro-ajan calistir x", "maestro-ajan kilitle x", "maestro-secret run --env A=b -- env", "maestro-secret ssh a/b",
                  "maestro-api POST x /y", "maestro-gh pr merge 1", "maestro-gh api x", "maestro-arac whatsapp_gonder --girdi {}", "maestro-goster kapat",
                  "maestro-ses-ucu televizyon", "maestro-toplu 'maestro-bul x'", "rm x", "cat x", "sudo ls", "/usr/local/bin/maestro-bul x", "maestro-zabbix problem_close {}"):
            with self.subTest(k=k):
                self.assertEqual(self.coz(k), (None, "okuma listesinde değil"))

    def test_ret_ve_sor_satirlari_gecerli(self):
        for k in ("maestro-mail oku a@b.c x --ek y", "maestro-ajan liste --merkez http://x", "maestro-ajan liste --mer''kez http://x", "maestro-ajan bilgi -veri x",
                  "maestro-bul /etc/maestro/ops.env", "maestro-bul /etc/mae''stro/ops.env", "maestro-bul yerel-anahtar"):
            with self.subTest(k=k):
                self.assertEqual(self.coz(k), (None, "izin listesinde kartsız değil"))

    def test_kabuk_yazimi_calismaz(self):
        for k in ("maestro-bul x | head", "maestro-bul x|head", "maestro-bul x; id", "maestro-bul x && id", "maestro-bul x > y", "maestro-bul x &", "maestro-bul $(id)",
                  "maestro-bul `id`", "maestro-bul $HOME", "maestro-bul x\nid", "maestro-bul 'x", "", "  "):
            with self.subTest(k=k):
                self.assertIsNone(self.coz(k)[0])

    def test_tirnak_ve_ev_dizini(self):
        self.assertEqual(self.coz('maestro-bul "Çınar vergi; no | x"')[0], ["maestro-bul", "Çınar vergi; no | x"])
        self.assertEqual(self.coz("maestro-arac kisi_ara --girdi-dosya ~/maestro/gecici/a.json")[0][3], os.path.expanduser("~/maestro/gecici/a.json"))

    def test_izin_dosyasi_yoksa_ya_da_bozuksa_hicbiri(self):
        with tempfile.TemporaryDirectory() as d:
            bozuk = os.path.join(d, "b.json")
            with open(bozuk, "w", encoding="utf-8") as f:
                f.write("{")
            for yollar in ((os.path.join(d, "yok.json"), AYAR), (bozuk, AYAR), (AYAR, bozuk)):
                self.assertEqual(toplu.izinler(yollar), ([], []))
            self.assertEqual(len(toplu.izinler((AYAR, os.path.join(d, "yok.json")))[0]), len(self.izin), "yerel ek isteğe bağlı")
        self.assertEqual(toplu.coz("maestro-bul x", [], [])[1], "izin listesinde kartsız değil")

    def test_kural_deseni(self):
        d = toplu.kural_deseni
        self.assertIsNone(d("Read"))
        for kural, uyan, uymayan in (("Bash(a b:*)", ("a b", "a b c"), ("a bc", "x a b")), ("Bash(a *--ek*)", ("a x --ek y", "a --ek"), ("a x",)), ("Bash(a.b)", ("a.b",), ("axb", "a.b c"))):
            for k in uyan:
                self.assertTrue(d(kural).fullmatch(k), (kural, k))
            for k in uymayan:
                self.assertFalse(d(kural).fullmatch(k), (kural, k))


class Bicim(unittest.TestCase):
    def ana(self, *a, **k):
        c, h = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(c), contextlib.redirect_stderr(h):
            kod = toplu.ana(list(a), **k)
        return kod, c.getvalue(), h.getvalue()

    def test_kullanim(self):
        self.assertEqual(self.ana("--help")[0], 0)
        for a in ((), ("maestro-bul x",) * 9, ("maestro-bul x", "--yok"), ("maestro-bul x", "--sure"), ("maestro-bul x", "--sure", "a")):
            self.assertEqual(self.ana(*a)[0], 2, a)

    def test_paylastir(self):
        self.assertEqual(toplu.paylastir([10, 20], 100), [10, 20])
        self.assertEqual(toplu.paylastir([10, 500, 500], 110), [10, 50, 50])
        self.assertEqual(toplu.paylastir([], 5), [])

    def test_sira_baslik_kisaltma_ve_taklit(self):
        cikti = {"a": "kısa\n=== [2/2] sahte · tamam", "b": "=== [x" + "u" * 40000}
        with mock.patch.object(toplu, "kos", lambda argv, sure: (cikti[argv[1]], "tamam", 0.5)):
            kod, c, _ = self.ana("maestro-bul a", "maestro-bul b", "rm x", ayarlar=(AYAR,))
        self.assertEqual(kod, 1)
        self.assertEqual(re.findall(r"(?m)^=== \[.*?\] \S+ \S+ · (.*)$", c), ["tamam · 0,5 sn", "tamam · 0,5 sn", "ÇALIŞTIRILMADI: okuma listesinde değil; tek başına çalıştır"])
        self.assertLess(len(c), 30000)
        self.assertIn("… kısaltıldı (", c)


@unittest.skipUnless(os.name == "posix", "süreçli sınama POSIX ister")
class Kosu(unittest.TestCase):
    """Betiğin kendisi, sahte komutlarla (kopyada yalnız komut dizini değişir)."""

    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.d = d.name
        os.makedirs(os.path.join(self.d, "bin"))
        os.makedirs(os.path.join(self.d, "maestro", ".claude"))
        with open(AYAR, encoding="utf-8") as f, open(os.path.join(self.d, "maestro", ".claude", "settings.json"), "w", encoding="utf-8") as g:
            json.dump(json.load(f), g)
        with open(YOL, encoding="utf-8") as f:
            kaynak = f.read()
        self.assertEqual(kaynak.count('\nDIZIN = "/usr/local/bin/" '), 1, "mutlak yol: PATH'teki aynı adlı dosya çalışmaz")
        self.yol = os.path.join(self.d, "toplu")
        with open(self.yol, "w", encoding="utf-8") as f:
            f.write(kaynak.replace('\nDIZIN = "/usr/local/bin/"', '\nDIZIN = %r' % (os.path.join(self.d, "bin") + "/")))
        self.sahte("maestro-bul", 'sleep "$2"; echo "bitti $1"; exit "${3:-0}"')

    def sahte(self, ad, govde):
        y = os.path.join(self.d, "bin", ad)
        with open(y, "w", encoding="utf-8") as f:
            f.write("#!/bin/sh\n" + govde + "\n")
        os.chmod(y, os.stat(y).st_mode | stat.S_IXUSR)

    def kos(self, *a):
        t = time.monotonic()
        r = subprocess.run([sys.executable, "-I", self.yol, *a], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60,
                           env={"PATH": "/usr/bin:/bin", "HOME": self.d, "LANG": "C.UTF-8"})
        return r.returncode, r.stdout.decode("utf-8"), time.monotonic() - t

    def test_ayni_anda_ve_verilen_sirayla(self):
        kod, c, sn = self.kos("maestro-bul bir 1.2", "maestro-bul iki 1", "maestro-bul uc 0.8")
        self.assertEqual(kod, 0, c)
        self.assertLess(sn, 2.6, "sırayla koşsaydı 3 sn'yi aşardı")
        self.assertEqual(re.findall(r"bitti \w+", c), ["bitti bir", "bitti iki", "bitti uc"])

    def test_basarisiz_ve_suresi_dolan_otekileri_goturmez(self):
        self.sahte("maestro-takvim", "echo yarim; sleep 30")
        kod, c, sn = self.kos("maestro-bul x 0 3", "maestro-takvim", "maestro-bul y 0", "--sure", "1")
        self.assertEqual(kod, 1)
        self.assertLess(sn, 8)
        for s in ("bitti x", "çıkış 3", "yarim", "süre doldu (1 sn)", "bitti y"):
            self.assertIn(s, c)

    def test_olmayan_komut(self):
        kod, c, _ = self.kos("maestro-kanarya durum", "maestro-bul z 0")
        self.assertEqual(kod, 1)
        self.assertIn("başlamadı", c)
        self.assertIn("bitti z", c)


if __name__ == "__main__":
    unittest.main()
