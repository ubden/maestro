# -*- coding: utf-8 -*-
"""maestro-etiket sınamaları: gerçek git ve ssh-keygen (geçici anahtarlar), ağ ve Pi yok. "Uzak" depolar yerel; maestro-secret sahte:
with-key'in yaptığını yapar ({key} yerine .pub'sız geçici özel anahtar dosyası).
Çalıştırma: cd sunucu/pi/lib && python3 -m unittest test_etiket"""
import contextlib
import importlib.machinery
import importlib.util
import io
import os
import re
import shutil
import subprocess
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import guncelle as g  # noqa: E402
import test_guncelle as tg  # noqa: E402

YOL = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "bin", "maestro-etiket")
_y = importlib.machinery.SourceFileLoader("maestro_etiket", YOL)
_eski, sys.dont_write_bytecode = sys.dont_write_bytecode, True
e = importlib.util.module_from_spec(importlib.util.spec_from_loader("maestro_etiket", _y))
_y.exec_module(e)
sys.dont_write_bytecode = _eski
REF = "ornek/maestro-etiket"


class Arguman(unittest.TestCase):
    def red(self, *argv):
        with contextlib.redirect_stderr(io.StringIO()) as h, self.assertRaises(SystemExit) as c:
            e.argumanlar(list(argv))
        self.assertEqual(c.exception.code, 2)
        return h.getvalue()

    def test_bicimler(self):
        a = "a" * 40
        self.assertEqual(e.argumanlar(["goster"]).tur, "pi")
        self.assertEqual(e.argumanlar(["goster", "v1.2.3"]).tur, "v1.2.3")
        self.assertEqual(e.argumanlar(["at", "pi-20261224-1", "--commit", "maestro=" + a, "--commit", "ek=" + a]).commitler, {"maestro": a, "ek": a})
        self.red("goster", "v1.2")
        self.red("at", "pi-20261224-1")
        for ad in ("v1.2.3-rc1", "pi-2026-1", "-f", "x y", "v1.2.3\n", "../v1.2.3"):
            self.red("at", "--commit", "maestro=" + a, "--not", "n", "--", ad)
        for c in ("maestro=" + a[:12], "maestro=HEAD", a, "maestro=" + a + "\n", "maestro=" + "A" * 40, "../x=" + a):
            self.red("at", "pi-20261224-1", "--commit=" + c)
        self.assertIn("depo başına bir kez", self.red("at", "pi-20261224-1", "--commit", "maestro=" + a, "--commit", "maestro=" + "b" * 40))
        self.assertIn("--not", self.red("at", "v1.2.3", "--commit", "maestro=" + a))

    def test_yardim_yol_ve_kimlik_yazmaz(self):
        """Yardım metni güvenlik dosyalarının yolunu taşımaz ve hiçbir şey çalıştırmadan 0 ile çıkar."""
        for r in (["--help"], ["-h"], ["at", "--help"], ["goster", "-h"]):
            p = subprocess.run([sys.executable, "-B", YOL] + r, capture_output=True, text=True, encoding="utf-8", timeout=60,
                               env=dict(os.environ, PATH="", PYTHONIOENCODING="utf-8"))
            self.assertEqual((p.returncode, p.stderr), (0, ""), r)
            self.assertNotRegex(p.stdout, r"(?i)/etc/maestro|infisical|credentials")


@unittest.skipUnless(tg._git_var() and tg.SSH_KEYGEN, "git ya da ssh-keygen yok")
class Etiket(tg.ImzaTemel):
    def setUp(self):
        super().setUp()
        os.makedirs(self.d.fs(e.GECICI_KOK))
        tg.yaz(self.d.fs("/etc/maestro/ops.env"), "# x\nBASKA=1\n%s=%s\n" % (e.ANAHTAR_AYARI, REF))
        self.anahtar, self.push_hata, self.pushlar, self.imzalar = "ana", None, [], []
        asil = self.d.calistir

        def cal(argv, z=30, girdi=None):
            if argv[0] == "/usr/local/bin/maestro-secret":
                self.assertEqual(argv[1:4], ["with-key", REF, "--"])
                self.imzalar.append(argv)
                gecici = os.path.join(self.gecici, "key")                    # with-key gibi: yalnız özel anahtar, .pub yok
                shutil.copy(os.path.join(self.anahtar_dizini, self.anahtar), gecici)
                os.chmod(gecici, 0o600)
                try:
                    return self.git_cal([x.replace("{key}", gecici) for x in argv[5:]])
                finally:
                    os.remove(gecici)
            if argv[0] == "maestro-git" and "push" in argv:
                self.assertEqual((argv[1], argv[3:5]), ("-C", ["push", "origin"]))
                self.pushlar.append(argv[5])
                if self.push_hata and self.push_hata in argv[2]:
                    return 1, "", "remote: rejected"
                return self.git_cal(argv[1:])
            return asil(argv, z, girdi)
        self.d.calistir = cal

    def etiket(self, *argv):
        o = self.ortam()
        with contextlib.redirect_stderr(io.StringIO()):
            kod = e.ana(list(argv), o)
        if tg.POSIX:                                                         # Windows salt okunur git nesnesini silmez; araç Pi'de çalışır
            self.assertEqual(os.listdir(self.d.fs(e.GECICI_KOK)), [], "geçici kopya kalmaz")
        self.assertFalse(os.path.exists(self.d.fs(tg.EV + "/depolar")), "yerel kopyalara dokunulmaz")
        return kod, self.cikti.getvalue()

    def uzak_etiketler(self, ad="maestro"):
        return self.git("-C", self.d.uzak[ad], "tag", "--list").split()

    def bugun(self):
        import time
        return time.strftime("%Y%m%d", time.localtime(self.d.simdi()))

    def test_goster_sonra_at_sonra_kurulum(self):
        kod, c = self.etiket("goster")
        self.assertEqual(kod, g.TAMAM, c)
        self.assertIn("Etiketlenecek bir şey yok", c)
        self.degistir("BELGE.md", "belge\n")                                 # haritayı ilgilendirmeyen commit etiket istemez
        self.assertIn("Etiketlenecek bir şey yok", self.etiket("goster")[1])
        yeni = self.degistir("sunucu/pi/panel/panel.py", "panel v2\n")
        kod, c = self.etiket("goster")
        self.assertIn("maestro · son imzalı etiket: pi-20261224-1 (%s)" % self.ilk_uc["maestro"][:7], c)
        self.assertIn("yeni commit: 2 (kurulumu değiştiren: 1)", c)
        self.assertIn("  * %s degisti: sunucu/pi/panel/panel.py" % yeni[:7], c)
        self.assertIn("    sunucu/pi/panel/panel.py", c)
        self.assertIn("/compare/%s...%s" % (self.ilk_uc["maestro"][:12], yeni[:12]), c)
        komut = re.search(r"^  maestro-etiket (at .*)$", c, re.M).group(1).split()
        self.assertEqual(komut, ["at", "pi-%s-1" % self.bugun() if self.bugun() != "20261224" else "pi-20261224-2", "--commit", "maestro=" + yeni])
        self.assertEqual((self.imzalar, self.pushlar), ([], []))             # goster yazmaz

        kod, c = self.etiket(*komut)
        self.assertEqual(kod, g.TAMAM, c)
        self.assertEqual(self.pushlar, ["refs/tags/" + komut[1]])
        self.assertIn(komut[1], self.uzak_etiketler())
        self.assertNotIn(self.anahtar_dizini, c)
        kod, c = self.etiket(*komut)                                         # yineleme: ne imza ne gönderim
        self.assertEqual((kod, len(self.imzalar), len(self.pushlar)), (g.TAMAM, 1, 1), c)
        self.assertIn("atlandı", c)
        kod, c = self.calis("uygula", "--hepsi")                             # güncelleyici bu etiketi kabul eder
        self.assertEqual((kod, tg.oku(self.d.fs(tg.EV + "/maestro-panel/panel.py"))), (g.TAMAM, "panel v2\n"), c)

    def test_iki_depo_tek_komut_ve_yarim_kalan_gonderim(self):
        a = self.degistir("sunucu/pi/panel/panel.py", "panel v2\n")
        b = self.degistir("ortak/istemci/maestro-defter", "defter v2\n", tg.OZEL)
        komut = re.search(r"^  maestro-etiket (at .*)$", self.etiket("goster")[1], re.M).group(1).split()
        self.assertEqual(komut[2:], ["--commit", "maestro=" + a, "--commit", "%s=%s" % (tg.OZEL, b)])
        self.push_hata = tg.OZEL
        kod, c = self.etiket(*komut)
        self.assertEqual(kod, g.HATA, c)
        self.assertIn("Gönderilen depolar: maestro. Aynı komutu yeniden çalıştırmak güvenlidir", c)
        self.push_hata = None
        kod, c = self.etiket(*komut)
        self.assertEqual(kod, g.TAMAM, c)
        self.assertEqual((komut[1] in self.uzak_etiketler(), komut[1] in self.uzak_etiketler(tg.OZEL)), (True, True))

    def test_surum(self):
        yeni = self.degistir("BELGE.md", "belge\n")
        notu = os.path.join(self.gecici, "not.md")
        tg.yaz(notu, "Sürüm 0.8.0\n\n# Yenilikler\n- bir\n")
        kod, c = self.etiket("goster", "v0.8.0")
        self.assertIn("maestro-etiket at v0.8.0 --commit maestro=%s --not <sürüm notu dosyası>" % yeni, c)
        kod, c = self.etiket("at", "v0.8.0", "--commit", "maestro=" + yeni, "--not", notu)
        self.assertEqual(kod, g.TAMAM, c)
        metin = self.git("-C", self.d.uzak["maestro"], "cat-file", "-p", "v0.8.0")
        self.assertIn("# Yenilikler\n- bir\n", metin)                        # '#' satırları atılmaz
        self.assertIn("tagger maestro <maestro@localhost>", metin)
        yeni = self.degistir("BELGE.md", "belge 2\n")
        for ad in ("v0.7.9", "v0.8.0"):
            kod, c = self.etiket("at", ad, "--commit", "maestro=" + yeni, "--not", notu)
            self.assertEqual(kod, g.HATA, c)
        tg.yaz(notu, " \n")
        self.assertIn("sürüm notu boş", self.etiket("at", "v0.8.1", "--commit", "maestro=" + yeni, "--not", notu)[1])
        self.assertIn("okunamadı", self.etiket("at", "v0.8.1", "--commit", "maestro=" + yeni, "--not", notu + "-yok")[1])

    def test_ayni_commit(self):
        """Denenmiş pi etiketli commit sürüm olabilir; aynı commit'e ikinci pi etiketi ya da sürümden sonra pi konmaz."""
        notu = os.path.join(self.gecici, "not.md")
        tg.yaz(notu, "x\n")
        uc = "maestro=" + self.ilk_uc["maestro"]
        self.assertIn("ilerisinde değil", self.etiket("at", "pi-20261224-9", "--commit", uc)[1])
        self.assertEqual(self.etiket("at", "v0.8.0", "--commit", uc, "--not", notu)[0], g.TAMAM)
        self.assertIn("ilerisinde değil", self.etiket("at", "pi-20261224-9", "--commit", uc)[1])
        self.assertIn("ilerisinde değil", self.etiket("at", "v0.8.1", "--commit", uc, "--not", notu)[1])

    def test_reddedilenler_imzalanmaz(self):
        yeni = self.degistir("sunucu/pi/panel/panel.py", "panel v2\n")
        u = self.d.uzak["maestro"]
        self.git("-C", u, "checkout", "-q", "-b", "yan")
        yan = self.degistir("x", "x\n")
        self.git("-C", u, "checkout", "-q", "main")
        bozuk = self.degistir("sunucu/pi/kurulum-haritasi.json", '{"girdiler": [{"kaynak": "a", "hedef": "/etc/sudoers"}]}')
        self.etiketle("maestro", "pi-20261224-5", commit=yeni, anahtar="yabanci")
        once = self.uzak_etiketler()
        for argv, ileti in ((["pi-20261224-7", "--commit", "maestro=" + yan], "ilk ebeveyn zincirinde değil"),
                            (["pi-20261224-7", "--commit", "maestro=" + "0" * 40], "ilk ebeveyn zincirinde değil"),
                            (["pi-20261224-7", "--commit", "maestro=" + bozuk], "kurulum haritası geçersiz"),
                            (["pi-20261224-5", "--commit", "maestro=" + yeni], "etiketi zaten var ve bu commit'i gösteren geçerli bir imzalı etiket değil"),
                            (["pi-20261224-1", "--commit", "maestro=" + yeni], "etiketi zaten var"),
                            (["pi-20261224-7", "--commit", "baska=" + yeni], "tanımlı olmayan depo: baska")):
            with self.subTest(ileti):
                kod, c = self.etiket("at", *argv)
                self.assertEqual(kod, g.HATA, c)
                self.assertIn(ileti, c)
        self.assertEqual((self.imzalar, self.pushlar, self.uzak_etiketler()), ([], [], once))

    def test_anahtar_listeyle_tutmazsa_gonderilmez(self):
        yeni = self.degistir("sunucu/pi/panel/panel.py", "panel v2\n")
        self.anahtar = "yabanci"
        kod, c = self.etiket("at", "pi-20261224-7", "--commit", "maestro=" + yeni)
        self.assertEqual(kod, g.HATA, c)
        self.assertIn("imzacılar listesiyle (/etc/maestro/guncelle-imzacilar) doğrulanmadı; hiçbir şey gönderilmedi", c)
        self.assertEqual((self.pushlar, "pi-20261224-7" in self.uzak_etiketler()), ([], False))

    def test_anahtar_kaydi_yalniz_ops_envden(self):
        yeni = self.degistir("sunucu/pi/panel/panel.py", "panel v2\n")
        eski = os.environ.get(e.ANAHTAR_AYARI)
        os.environ[e.ANAHTAR_AYARI] = REF
        try:
            for metin in ("", e.ANAHTAR_AYARI + "=\n", e.ANAHTAR_AYARI + "=--x -- sh\n", e.ANAHTAR_AYARI + "=/etc/passwd\n"):
                tg.yaz(self.d.fs("/etc/maestro/ops.env"), metin)
                kod, c = self.etiket("at", "pi-20261224-7", "--commit", "maestro=" + yeni)
                self.assertEqual(kod, g.HATA, c)
                self.assertIn("imza anahtarının kaydı tanımlı değil", c)
        finally:
            os.environ.pop(e.ANAHTAR_AYARI) if eski is None else os.environ.__setitem__(e.ANAHTAR_AYARI, eski)
        self.assertEqual((self.imzalar, self.pushlar), ([], []))

    def test_imzacilar_yoksa_ag_yok(self):
        tg.yaz(self.d.fs(g.IMZACILAR), "# boş\n")
        self.d.ag.clear()
        for argv in (["goster"], ["at", "pi-20261224-7", "--commit", "maestro=" + "a" * 40]):
            kod, c = self.etiket(*argv)
            self.assertEqual(kod, g.HATA, c)
            self.assertIn("imzacılar dosyası boş", c)
        self.assertEqual(self.d.ag, [])

    def test_ileti_denetim_karakteri_yazilmaz(self):
        tg.yaz(os.path.join(self.d.uzak["maestro"], "sunucu/pi/panel/panel.py"), "panel v2\n")
        self.commit("maestro", "masum\x1b[2K\x1b[1A\x07 gizli")
        c = self.etiket("goster")[1]
        self.assertNotIn("\x1b", c)
        self.assertIn("masum?[2K", c)


if __name__ == "__main__":
    unittest.main()
