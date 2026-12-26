# -*- coding: utf-8 -*-
"""maestro-sensei-soyle (sunucu/pi/bin) sınamaları: metin denetimi, SENSEI ajanının seçimi, uzak komutun biçimi ve kabuk
enjeksiyonu. Enjeksiyon sınaması uzak komutu GERÇEK bir POSIX kabuğunda (`sh -c`, SENSEI'deki ajanın yaptığı gibi) sahte
bir `sensei-soyle` ile çalıştırır: metin tek argüman olarak birebir gelmeli, hiçbir parçası komut olarak çalışmamalı.

Çalıştırma:  python -m unittest test_sensei_soyle -v   (sunucu/pi/lib içinde)
"""
import importlib.machinery
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

BURA = os.path.dirname(os.path.abspath(__file__))
_yol = os.path.join(BURA, "..", "bin", "maestro-sensei-soyle")
_yukleyici = importlib.machinery.SourceFileLoader("maestro_sensei_soyle", _yol)
_spec = importlib.util.spec_from_loader("maestro_sensei_soyle", _yukleyici)
ms = importlib.util.module_from_spec(_spec)
_yukleyici.exec_module(ms)

SENSEI = "aj_000000000003"
LISTE = [{"id": "aj_000000000001", "ad": "Ana PC", "durum": "etkin"}, {"id": SENSEI, "ad": "SENSEI", "durum": "etkin"},
         {"id": "aj_cccccccccccc", "ad": "SENSEI Eski", "durum": "etkin"}]
ZARARLI = [
    '"; rm -rf ~; echo "',
    "'; rm -rf ~; echo '",
    "$(touch KANARYA)",
    "`touch KANARYA`",
    "${HOME} $USER $(id) && touch KANARYA || touch KANARYA",
    "Sensei'nin \"çift\" tırnağı \\ ters bölü; | > KANARYA < /etc/passwd & * ? [a-z] ~ !",
    "-n --durum hata -- --zorla",
    "' \"$(touch KANARYA)\" '",
]


class Denetim(unittest.TestCase):
    def test_metin(self):
        self.assertEqual(ms.metin_denetle("  Merhaba, ben Sensei.  "), "Merhaba, ben Sensei.")
        self.assertEqual(ms.metin_denetle("emoji 🎉 olur"), "emoji 🎉 olur")
        for kotu in ("iki\nsatır", "sekme\tvar", "cr\r", "nul\x00", "yön‮ters", "ayırıcı ", "x" * 2001):
            with self.subTest(kotu=repr(kotu[:12])):
                with self.assertRaises(ms.Hata) as h:
                    ms.metin_denetle(kotu)
                self.assertEqual(h.exception.kod, 2)
        self.assertEqual(len(ms.metin_denetle("x" * 2000)), 2000)

    def test_sensei_secimi(self):
        self.assertEqual(ms.sensei_ajani(LISTE), SENSEI, "adı tam SENSEI olan; 'SENSEI Eski' değil")
        self.assertEqual(ms.sensei_ajani([dict(a, ad="sensei") if a["id"] == SENSEI else a for a in LISTE]), SENSEI)
        with self.assertRaises(ms.Hata) as h:
            ms.sensei_ajani([a for a in LISTE if a["id"] != SENSEI])
        self.assertEqual(h.exception.kod, 72)
        with self.assertRaises(ms.Hata):
            ms.sensei_ajani(LISTE + [{"id": "aj_dddddddddddd", "ad": "SENSEI", "durum": "etkin"}])
        with self.assertRaises(ms.Hata):
            ms.sensei_ajani([dict(a, durum="iptal") if a["id"] == SENSEI else a for a in LISTE])
        self.assertEqual(ms.sensei_ajani(LISTE, "aj_cccccccccccc"), "aj_cccccccccccc", "ayarla kimlik")

    def test_uzak_komut_bicimi(self):
        self.assertEqual(ms.uzak_komut("", "dusunuyor", "2"), "sensei-soyle --durum dusunuyor --sure 2")
        k = ms.uzak_komut("Merhaba", "onay", "1.5", "20")
        self.assertTrue(k.startswith("sensei-soyle --durum onay --sure 1.5 --bekle 20 -- \"$(printf %s '"))
        for z in ZARARLI:
            k = ms.uzak_komut(ms.metin_denetle(z))
            onek, b64, son = k.partition("'")[0], k.split("'")[1], k.split("'")[2]
            self.assertEqual(onek, "sensei-soyle -- \"$(printf %s ")
            self.assertRegex(b64, r"^[A-Za-z0-9+/=]+$")
            self.assertEqual(son, " | base64 -d)\"")
        for kotu in (("", None), ("x", "bilinmeyen"), ("", "onay", "0"), ("", "onay", "121"), ("x", None, None, "-1"), ("x", None, None, "1e3")):
            with self.subTest(kotu=kotu):
                with self.assertRaises(ms.Hata):
                    ms.uzak_komut(*kotu)

    def test_duygu(self):
        """2026-12-11: --duygu yalnız listedeki adlarla SENSEI'nin sensei-soyle --duygu seçeneğine geçer (metin yine base64)."""
        k = ms.uzak_komut("Bitti patron!", duygu="mutlu")
        self.assertTrue(k.startswith("sensei-soyle --duygu mutlu -- "), k)
        self.assertEqual(ms.uzak_komut("", "onay", "2", duygu="heyecanli"), "sensei-soyle --durum onay --sure 2 --duygu heyecanli")
        for kotu in ("kizgin", "mutlu; rm -rf ~", "$(id)", "MUTLU "):
            with self.subTest(kotu=kotu):
                with self.assertRaises(ms.Hata) as h:
                    ms.uzak_komut("x", duygu=kotu)
                self.assertEqual(h.exception.kod, 2)
        c = io.StringIO()
        self.assertEqual(ms.ana(["--kuru", "--duygu", "Mutlu", "Merhaba"], cikis=c), 0)   # büyük harf katlanır
        self.assertIn("--duygu mutlu", c.getvalue())
        self.assertEqual(ms.ana(["--kuru", "--duygu", "kizgin", "x"], cikis=io.StringIO(), hata_cikis=io.StringIO()), 2)

    def test_zaman_asimi(self):
        self.assertEqual(ms.zaman_asimi("x" * 10), 30)
        self.assertEqual(ms.zaman_asimi("x" * 2000, 0, 20), int(2000 / 13 + 1 + 20 + 20))
        self.assertEqual(ms.zaman_asimi("x" * 2000, 120, 120), 300)


@unittest.skipUnless(shutil.which("sh") and shutil.which("base64"), "POSIX sh ve base64 gerekli")
class KabukEnjeksiyonu(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="sensei-soyle-")
        self.addCleanup(shutil.rmtree, self.d, ignore_errors=True)
        sahte = os.path.join(self.d, "sensei-soyle")
        with open(sahte, "w", encoding="utf-8", newline="\n") as f:
            f.write('#!/bin/sh\nfor a in "$@"; do printf "<%s>" "$a"; done\n')
        os.chmod(sahte, 0o755)

    def sh(self, komut):
        ortam = dict(os.environ, PATH=self.d + os.pathsep + os.environ.get("PATH", ""), LC_ALL="C.UTF-8")
        r = subprocess.run([shutil.which("sh"), "-c", komut], capture_output=True, cwd=self.d, env=ortam, timeout=20)
        return r.returncode, r.stdout.decode("utf-8", "replace")

    def test_metin_tek_argumanda_birebir_ve_hicbiri_calismaz(self):
        for z in ZARARLI + ["Merhaba, ben Sensei. Maestro’nun ekranıyım!", "ç ğ ı ö ş ü İ 🎉"]:
            with self.subTest(z=z[:20]):
                m = ms.metin_denetle(z)
                kod, cikti = self.sh(ms.uzak_komut(m, "dusunuyor", "2"))
                self.assertEqual(kod, 0)
                self.assertEqual(cikti, "<--durum><dusunuyor><--sure><2><-->" + "<%s>" % m)
                self.assertFalse(os.path.exists(os.path.join(self.d, "KANARYA")), "metin komut olarak çalışmamalı")


class Akis(unittest.TestCase):
    def calistir(self, *arg, liste=LISTE, cikis_kodu=0):
        cagri = []

        def calistir(komut, **k):
            cagri.append(komut)
            if komut[1:3] == ["liste", "--json"]:
                return subprocess.CompletedProcess(komut, 0, json.dumps(liste).encode(), b"")
            return subprocess.CompletedProcess(komut, cikis_kodu)
        out, err = io.StringIO(), io.StringIO()
        kod = ms.ana(list(arg), calistir=calistir, cikis=out, hata_cikis=err)
        return kod, cagri, out.getvalue(), err.getvalue()

    def test_yalniz_senseiye_ve_yalniz_sensei_soyle(self):
        kod, cagri, _, _ = self.calistir("--durum", "dusunuyor", "--sure", "2")
        self.assertEqual(kod, 0)
        self.assertEqual(cagri[-1], [ms.MAESTRO_AJAN, "calistir", "--ajan", SENSEI, "--kabuk", "sh", "--zaman-asimi", "30", "--",
                                     "sensei-soyle --durum dusunuyor --sure 2"])
        kod, cagri, _, _ = self.calistir("Merhaba patron")
        self.assertTrue(cagri[-1][-1].startswith("sensei-soyle -- \"$(printf %s '"))
        self.assertNotIn("--merkez", cagri[-1])
        self.assertNotIn("--veri", cagri[-1])

    def test_cikis_kodu_ve_hatalar(self):
        self.assertEqual(self.calistir("x", cikis_kodu=74)[0], 74)
        kod, cagri, _, err = self.calistir("x", liste=[])
        self.assertEqual(kod, 72)
        self.assertIn("SENSEI ajanı bulunamadı", err)
        self.assertEqual(len(cagri), 1, "SENSEI yoksa komut gönderilmez")
        for arg in (("iki\nsatır",), (), ("--sure", "2", "x"), ("--durum", "uyku"), ("--ajan", "Ana PC", "x"), ("--kabuk", "bash", "x")):
            with self.subTest(arg=arg):
                kod, cagri, _, _ = self.calistir(*arg)
                self.assertEqual(kod, 2)
                self.assertEqual(cagri, [], "kullanım hatasında hiçbir şey çalışmaz")

    def test_kuru(self):
        kod, cagri, out, _ = self.calistir("--kuru", "--durum", "dusunuyor", "--sure", "2", "Merhaba")
        self.assertEqual((kod, cagri), (0, []))
        self.assertIn("komut: sensei-soyle --durum dusunuyor --sure 2 -- ", out)

    def test_tire_ile_baslayan_metin(self):
        kod, cagri, _, _ = self.calistir("--", "-5 derece")
        self.assertEqual(kod, 0)
        self.assertIn("printf %s", cagri[-1][-1])


if __name__ == "__main__":
    unittest.main()
