# -*- coding: utf-8 -*-
"""Canlı kamera PIN'i (sunucu/pi/panel/kamera_pin.py, 2026-12-06): tuzlu özet biçimi (SENSEI ayarlar PIN'iyle aynı), dosya durumları
(yok: PIN istenmez; bozuk: izleme kapalı), 5 yanlışta 15 dk kilit (kilitliyken doğru PIN de kabul edilmez), belirteç ömrü
(kullandıkça uzar, mutlak sınır), belirteç başka dizeyle eşleşmez. PIN düz metni dosyaya ve çıktıya girmez.

Çalıştırma:  python -m unittest test_kamera_pin -v   (sunucu/posta içinde)
"""
import os
import sys
import tempfile
import unittest

BURA = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(BURA, "..", "pi", "panel"))

import kamera_pin  # noqa: E402

PIN = "482915"          # sınama PIN'i (gerçek PIN değildir)


class Saat:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


class Ozet(unittest.TestCase):
    def test_biçim_ve_dogrulama(self):
        s = kamera_pin.ozet_satiri(PIN, tur=200_000)
        self.assertTrue(s.startswith("pbkdf2_sha256$200000$"))
        self.assertNotIn(PIN, s)
        self.assertTrue(kamera_pin.dogrula(PIN, s))
        self.assertFalse(kamera_pin.dogrula("482916", s))
        self.assertFalse(kamera_pin.dogrula("", s))
        self.assertFalse(kamera_pin.dogrula("48291a", s))

    def test_tuz_her_seferinde_farkli(self):
        self.assertNotEqual(kamera_pin.ozet_satiri(PIN, tur=200_000), kamera_pin.ozet_satiri(PIN, tur=200_000))

    def test_gecersiz_pin_ozete_donmez(self):
        for k in ("", "12", "123456789", "12 345", "abcdef", None, 123456):
            with self.assertRaises(ValueError):
                kamera_pin.ozet_satiri(k)

    def test_zayif_ya_da_bozuk_satir_reddedilir(self):
        with self.assertRaises(ValueError):
            kamera_pin.satir_coz(kamera_pin.ozet_satiri(PIN, tur=1000))
        for k in ("", "x$y", "md5$1$a$b", "pbkdf2_sha256$250000$@@@$@@@"):
            with self.assertRaises(ValueError):
                kamera_pin.satir_coz(k)


class Kapi(unittest.TestCase):
    def kur(self, icerik=None):
        d = tempfile.mkdtemp()
        yol = os.path.join(d, "kamera-pin")
        if icerik is not None:
            with open(yol, "w", encoding="ascii") as f:
                f.write(icerik + "\n")
        self.saat = Saat()
        return kamera_pin.Kapi(yol, self.saat)

    def kapi(self):
        return self.kur(kamera_pin.ozet_satiri(PIN, tur=200_000))

    def test_dosya_yoksa_pin_istenmez(self):
        k = self.kur()
        self.assertEqual((k.durum(), k.gerekli(), k.gecerli("")), ("yok", False, True))
        self.assertEqual(k.dene("1")[0], "tamam")

    def test_dosya_bozuksa_izleme_kapali(self):
        k = self.kur("bozuk satir")
        self.assertEqual((k.durum(), k.gerekli(), k.gecerli("herhangi")), ("bozuk", True, False))
        self.assertEqual(k.dene(PIN), ("kapali", "bozuk"))

    def test_dogru_pin_belirtec_verir_yanlis_vermez(self):
        k = self.kapi()
        self.assertFalse(k.gecerli(""))
        self.assertFalse(k.gecerli(None))
        s, ek = k.dene("000000")
        self.assertEqual((s, ek), ("yanlis", 4))
        s, b = k.dene(PIN)
        self.assertEqual(s, "tamam")
        self.assertTrue(k.gecerli(b))
        self.assertFalse(k.gecerli(b + "x"))
        self.assertFalse(k.gecerli(b[:-1]))

    def test_dogru_pin_yanlis_sayacini_sifirlar(self):
        k = self.kapi()
        for _ in range(4):
            k.dene("000000")
        self.assertEqual(k.dene(PIN)[0], "tamam")
        self.assertEqual(k.dene("000000"), ("yanlis", 4))

    def test_bes_yanlista_kilit_kilitliyken_dogru_pin_de_reddedilir(self):
        k = self.kapi()
        for i in range(4):
            self.assertEqual(k.dene("111111")[0], "yanlis")
        s, ek = k.dene("111111")
        self.assertEqual((s, ek), ("kilitli", int(kamera_pin.KILIT_SN)))
        self.assertEqual(k.dene(PIN)[0], "kilitli", "kilitliyken doğru PIN de denenmez (tahmin yürütülemez)")
        self.saat.t += kamera_pin.KILIT_SN - 1
        self.assertEqual(k.dene(PIN)[0], "kilitli")
        self.saat.t += 2
        self.assertEqual(k.dene(PIN)[0], "tamam", "kilit süresi bitince")

    def test_belirtec_omru_kullandikca_uzar_mutlak_siniri_asmaz(self):
        k = self.kapi()
        b = k.dene(PIN)[1]
        self.saat.t += kamera_pin.BELIRTEC_SN - 5
        self.assertTrue(k.gecerli(b), "süre dolmadan kullanıldı: uzar")
        self.saat.t += kamera_pin.BELIRTEC_SN - 5
        self.assertTrue(k.gecerli(b))
        self.saat.t += kamera_pin.BELIRTEC_SN + 1
        self.assertFalse(k.gecerli(b), "kullanılmazsa süresi dolar")
        b2 = k.dene(PIN)[1]
        basla = self.saat.t
        for _ in range(12):
            self.saat.t += kamera_pin.BELIRTEC_SN - 10
            if not k.gecerli(b2):
                break
        self.assertFalse(k.gecerli(b2), "mutlak sınır (MUTLAK_SN) aşılınca uzatma biter")
        self.assertLessEqual(self.saat.t - basla, kamera_pin.MUTLAK_SN + kamera_pin.BELIRTEC_SN)

    def test_belirtec_sayisi_sinirli(self):
        k = self.kapi()
        ilk = k.dene(PIN)[1]
        for _ in range(20):
            k.dene(PIN)
        self.assertLessEqual(len(k.belirtecler), 16)
        self.assertFalse(k.gecerli(ilk), "en eski belirteç düştü")

    def test_pin_dosyaya_ve_durumlara_yazilmaz(self):
        k = self.kapi()
        with open(k.yol, encoding="ascii") as f:
            self.assertNotIn(PIN, f.read())

    def test_sifirla(self):
        k = self.kapi()
        b = k.dene(PIN)[1]
        k.sifirla()
        self.assertFalse(k.gecerli(b))


if __name__ == "__main__":
    unittest.main()
