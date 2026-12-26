"""Ayarlar PIN'i (sensei/pin.py): özet biçimi, doğrulama, dosya okuma/yazma, yanlış deneme kilidi, pin_ayarla.

Sahte PIN kullanılır (gerçek PIN sınamaya hiç girmez). Çalıştırma: python3 -m unittest discover -s testler -v
"""

import io
import os
import stat
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sensei import pin as pn  # noqa: E402
from sensei import pin_ayarla  # noqa: E402

SAHTE = "246810"
HIZLI = 200_000      # EN_AZ_TUR; sınama süresini kısaltmak için asgari


class Ozet(unittest.TestCase):
    def test_bicim_ve_dogrulama(self):
        satir = pn.ozet_satiri(SAHTE, tur=HIZLI)
        self.assertTrue(satir.startswith("pbkdf2_sha256$200000$"))
        self.assertNotIn(SAHTE, satir)
        self.assertTrue(pn.dogrula(SAHTE, satir))
        for yanlis in ("246811", "24681", "2468100", "", "abcdef", "２４６８１０"):
            self.assertFalse(pn.dogrula(yanlis, satir), yanlis)

    def test_tuz_her_seferinde_farkli(self):
        self.assertNotEqual(pn.ozet_satiri(SAHTE, tur=HIZLI), pn.ozet_satiri(SAHTE, tur=HIZLI))

    def test_varsayilan_tur_yeterli(self):
        self.assertGreaterEqual(pn.TUR, 200_000)

    def test_gecersiz_pin_ozetlenmez(self):
        for p in ("123", "123456789", "12a456", "", None, " 123456"):
            with self.assertRaises(ValueError) as c:
                pn.ozet_satiri(p, tur=HIZLI)
            if p and p.strip():
                self.assertNotIn(p.strip(), str(c.exception))

    def test_bozuk_satir(self):
        iyi = pn.ozet_satiri(SAHTE, tur=HIZLI)
        on, tur, tuz, oz = iyi.split("$")
        for bozuk in ("", "x", f"md5${tur}${tuz}${oz}", f"{on}$1000${tuz}${oz}", f"{on}${tur}$!!${oz}",
                      f"{on}${tur}${tuz}$QUJD", f"{on}$abc${tuz}${oz}"):
            with self.assertRaises(ValueError, msg=bozuk):
                pn.satir_coz(bozuk)


class Dosya(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        self.yol = os.path.join(self.d.name, "ayarlar-pin")

    def tearDown(self):
        self.d.cleanup()

    def test_yok_bozuk_tamam(self):
        self.assertEqual(pn.oku(self.yol), (None, "yok"))
        with open(self.yol, "w") as f:
            f.write("bozuk\n")
        self.assertEqual(pn.oku(self.yol), (None, "bozuk"))
        with mock.patch.object(pn, "TUR", HIZLI):
            pn.yaz(SAHTE, self.yol)
        satir, durum = pn.oku(self.yol)
        self.assertEqual(durum, "tamam")
        self.assertTrue(pn.dogrula(SAHTE, satir))
        self.assertEqual(stat.S_IMODE(os.stat(self.yol).st_mode), 0o600)
        with open(self.yol) as f:
            self.assertNotIn(SAHTE, f.read())
        self.assertEqual(os.listdir(self.d.name), ["ayarlar-pin"])     # geçici dosya kalmadı

    def test_okunamaz(self):
        if os.geteuid() == 0:
            self.skipTest("root her dosyayı okur")
        with mock.patch.object(pn, "TUR", HIZLI):
            pn.yaz(SAHTE, self.yol)
        os.chmod(self.yol, 0)
        self.assertEqual(pn.oku(self.yol), (None, "okunamadi"))


class Kilit(unittest.TestCase):
    def setUp(self):
        self.satir = pn.ozet_satiri(SAHTE, tur=HIZLI)

    def test_dogru_sifirlar(self):
        k = pn.PinKilidi()
        self.assertEqual(k.dene("000000", self.satir, 0)[0], "yanlis")
        self.assertEqual(k.kalan_hak(), 4)
        self.assertEqual(k.dene(SAHTE, self.satir, 1), ("dogru", 0.0))
        self.assertEqual((k.yanlis, k.kalan_hak()), (0, 5))

    def test_bes_yanlista_60_sn_sonra_artan(self):
        k = pn.PinKilidi()
        sonuc = [k.dene("111111", self.satir, t)[0] for t in range(5)]
        self.assertEqual(sonuc, ["yanlis"] * 4 + ["kilitli"])
        self.assertAlmostEqual(k.kalan(4), 60.0)
        # kilitliyken doğru PIN bile denenmez
        sayac = mock.Mock(return_value=True)
        self.assertEqual(k.dene(SAHTE, self.satir, 30, dogrulayici=sayac)[0], "kilitli")
        sayac.assert_not_called()
        # kilit bitince bir yanlış daha: 120 sn, sonra 240 sn
        self.assertEqual(k.dene("111111", self.satir, 64.1), ("kilitli", 120.0))
        self.assertEqual(k.dene("111111", self.satir, 64.1 + 120.1), ("kilitli", 240.0))
        self.assertEqual(k.dene(SAHTE, self.satir, 500)[0], "dogru")
        self.assertEqual(k.kalan(500), 0.0)

    def test_ust_sinir(self):
        k = pn.PinKilidi()
        t = 0.0
        for _ in range(40):
            _, kalan = k.dene("111111", self.satir, t)
            t += max(kalan, 0) + 0.1
        self.assertLessEqual(k.kilit_sn, pn.KILIT_EN_COK_SN)


class KaliciKilit(unittest.TestCase):
    """Deneme sayacı dosyada: servis ya da cihaz yeniden başlayınca kilit sıfırlanmaz."""

    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        self.addCleanup(self.d.cleanup)
        self.yol = os.path.join(self.d.name, pn.KILIT_ADI)
        self.gunluk = []

    def kilit(self, simdi):
        return pn.PinKilidi(yol=self.yol, simdi=simdi, kayit=lambda m, **k: self.gunluk.append(m))

    def dene(self, k, simdi, dogru=False):
        return k.dene("x", "y", simdi, dogrulayici=lambda p, s: dogru)

    def test_yeniden_baslayinca_kilitli(self):
        k = self.kilit(1000.0)
        for _ in range(pn.KILIT_ESIK):
            sonuc = self.dene(k, 1000.0)
        self.assertEqual(sonuc, ("kilitli", pn.KILIT_ILK_SN))
        # monotonic baştan başladı: bitiş anı değil süre saklanır
        yeni = self.kilit(5.0)
        self.assertEqual((yeni.yanlis, yeni.kalan(5.0)), (pn.KILIT_ESIK, pn.KILIT_ILK_SN))
        self.assertEqual(self.dene(yeni, 6.0, dogru=True)[0], "kilitli")
        # süre dolunca bir yanlış daha: süre katlanarak sürer, baştan başlamaz
        an = 5.0 + pn.KILIT_ILK_SN + 1
        self.assertEqual(self.dene(yeni, an), ("kilitli", pn.KILIT_ILK_SN * 2))
        self.assertEqual(self.kilit(0.0).kalan(0.0), pn.KILIT_ILK_SN * 2)

    def test_esik_alti_sayac_da_kalir_dogru_pin_sifirlar(self):
        self.dene(self.kilit(0.0), 0.0)
        k = self.kilit(0.0)
        self.assertEqual((k.yanlis, k.kalan(0.0)), (1, 0.0))
        self.assertEqual(self.dene(k, 0.0, dogru=True)[0], "dogru")
        self.assertEqual(self.kilit(0.0).yanlis, 0)
        self.assertEqual(os.listdir(self.d.name), [pn.KILIT_ADI])          # geçici dosya kalmadı
        self.assertEqual(stat.S_IMODE(os.stat(self.yol).st_mode), 0o600)

    def test_bozuk_dosya(self):
        for icerik in ("", "[]", "{}", '{"yanlis": -1, "kilit_sn": 0}', '{"yanlis": true, "kilit_sn": 0}',
                       '{"yanlis": 9, "kilit_sn": 1e9}', '{"yanlis": 9, "kilit_sn": "x"}'):
            with self.subTest(icerik):
                self.gunluk.clear()
                with open(self.yol, "w") as f:
                    f.write(icerik)
                self.assertEqual(self.kilit(0.0).yanlis, 0)
                self.assertEqual(len(self.gunluk), 1)

    def test_yazilamazsa_bellekte_surer(self):
        k = pn.PinKilidi(yol=os.path.join(self.d.name, "yok", "x.json"), simdi=0.0,
                         kayit=lambda m, **a: self.gunluk.append(m))
        for _ in range(pn.KILIT_ESIK):
            self.dene(k, 0.0)
        self.assertGreater(k.kalan(0.0), 0)
        self.assertEqual(len(self.gunluk), 1)                               # günlüğe bir kez


class PinAyarla(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        self.yol = os.path.join(self.d.name, "ayarlar-pin")

    def tearDown(self):
        self.d.cleanup()

    def calistir(self, girdiler, tty=True):
        cikti, hata = io.StringIO(), io.StringIO()
        with mock.patch.object(pn, "PIN_YOLU", self.yol), mock.patch.object(pn, "TUR", HIZLI), \
                mock.patch("getpass.getpass", side_effect=list(girdiler)), \
                mock.patch("sys.stdin") as stdin, mock.patch("sys.stdout", cikti), mock.patch("sys.stderr", hata):
            stdin.isatty.return_value = tty
            try:
                pin_ayarla.main()
                kod = 0
            except SystemExit as e:
                kod = e.code
        return kod, cikti.getvalue() + hata.getvalue()

    def test_yazar_ve_pin_gorunmez(self):
        kod, metin = self.calistir([SAHTE, SAHTE])
        self.assertEqual(kod, 0)
        self.assertNotIn(SAHTE, metin)
        self.assertTrue(pn.dogrula(SAHTE, pn.oku(self.yol)[0]))

    def test_uyusmazsa_degismez(self):
        kod, metin = self.calistir([SAHTE, "135790"])
        self.assertEqual(kod, 1)
        self.assertEqual(pn.oku(self.yol), (None, "yok"))
        self.assertNotIn(SAHTE, metin)

    def test_gecersiz(self):
        kod, _ = self.calistir(["12"])
        self.assertEqual(kod, 1)
        self.assertEqual(pn.oku(self.yol), (None, "yok"))

    def test_etkilesimsiz_reddedilir(self):
        kod, _ = self.calistir([], tty=False)
        self.assertEqual(kod, 2)


if __name__ == "__main__":
    unittest.main()
