"""Evin nöbet kipi SENSEI'de (0.6.1): durum, bayatlama (ttl), ibare metinleri, hareket tepkisi, kalıcılık, sensei-kip
nobet, ekranın kip komutu, nöbet gözü ve her sayfadaki ibarenin çizimi.

Saf mantık her yerde koşar; ekran (Uygulama, uyarı perdesi: fcntl) ve yazı tipiyle çizim Linux'ta (SENSEI'de).
"""

import json
import os
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sensei import goz as gz  # noqa: E402
from sensei import nobet as nb  # noqa: E402
from sensei import yuz as yz  # noqa: E402

LINUX = sys.platform.startswith("linux")


def yerel(sa, dk):
    lt = time.localtime()
    return time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, sa, dk, 0, 0, 0, -1))


class Kurallar(unittest.TestCase):
    def test_dogrula(self):
        a = nb.dogrula("acik", yerel(22, 33), 0, None, "", 180)
        self.assertEqual((a["durum"], a["olay"], a["ttl"]), ("acik", 0, 180.0))
        for kotu in (("acil",), ("acik", 12), ("acik", None, -1), ("acik", None, True), ("acik", None, 0, "x"),
                     ("acik", None, 0, None, "", 5), ("acik", None, 0, None, "", 99999)):
            with self.subTest(kotu=kotu), self.assertRaises(ValueError):
                nb.dogrula(*kotu)
        self.assertEqual(len(nb.dogrula("duraklatildi", neden="x" * 200)["neden"]), nb.NEDEN_EN_COK)
        self.assertEqual(nb.dogrula("duraklatildi", neden="a\nb")["neden"], "a b", "satır sonu boşluğa iner")

    def test_saat_eki(self):
        self.assertEqual([nb.saat_eki(s) for s in ("22:33", "21:04", "21:20", "10:30", "21:00", "09:40")],
                         ["'ten", "'ten", "'den", "'dan", "'den", "'tan"])

    def test_bayatlama_ve_ibare(self):
        d = nb.NobetDurumu()
        self.assertIsNone(d.ibare())
        t = time.time()
        degisti, hareket = d.uygula(nb.dogrula("acik", yerel(22, 33), 0, None, "", 180), t)
        self.assertTrue(degisti)
        self.assertFalse(hareket)
        self.assertTrue(d.nobette(t))
        self.assertEqual(d.ibare(t), ("EV NÖBET KİPİNDE", "22:33'ten beri", "kirmizi"))
        self.assertEqual(d.gorunen(t + 179), "acik")
        self.assertEqual(d.gorunen(t + 181), "bilinmiyor", "yenilenmezse yanlışlıkla 'nöbette' kalınmaz")
        self.assertFalse(d.nobette(t + 181))
        self.assertEqual(d.ibare(t + 181)[0], "NÖBET DURUMU BİLİNMİYOR")
        self.assertEqual(d.ibare(t + 181)[2], "soluk")
        d.uygula(nb.dogrula("duraklatildi", yerel(22, 33), 0, None, "televizyonun ekranı kapandı", 180), t + 200)
        self.assertEqual(d.ibare(t + 200), ("NÖBET DURAKLATILDI", "televizyonun ekranı kapandı", "kehribar"))
        self.assertFalse(d.nobette(t + 200), "duraklatılmışken gözler nöbette değil")
        d.uygula(nb.dogrula("kapali", ttl=2700), t + 300)
        self.assertIsNone(d.ibare(t + 300))
        self.assertIsNone(d.ibare(t + 300 + 2701), "kapalı bilgi bayatlayınca ibare yok (bilinmiyor değil)")

    def test_hareket_yalniz_son_artinca(self):
        d = nb.NobetDurumu()
        t = time.time()
        d.uygula(nb.dogrula("acik", t - 600, 0), t)
        _, h = d.uygula(nb.dogrula("acik", t - 600, 1, t - 2), t)
        self.assertTrue(h)
        _, h = d.uygula(nb.dogrula("acik", t - 600, 1, t - 2), t + 60)
        self.assertFalse(h, "aynı olay yenilemede tepki vermez")
        _, h = d.uygula(nb.dogrula("acik", t - 600, 2, t - 500), t + 61)
        self.assertFalse(h, "eski (bayat) hareket tepki vermez")
        _, h = d.uygula(nb.dogrula("kapali", t - 600, 3, t + 61), t + 62)
        self.assertFalse(h, "kapanışta tepki yok")
        d.uygula(nb.dogrula("acik", t - 600, 3, t + 61), t + 63)
        self.assertIn(" beri · hareket ", d.ibare(t + 63)[1])

    def test_kalicilik(self):
        with tempfile.TemporaryDirectory() as k:
            yol = os.path.join(k, "nobet.json")
            d = nb.NobetDurumu(yol)
            t = time.time()
            d.uygula(nb.dogrula("acik", t - 60, 2, t - 30, "", 180), t)
            self.assertEqual(os.stat(yol).st_mode & 0o777 if LINUX else 0o600, 0o600)
            e = nb.NobetDurumu(yol)
            self.assertTrue(e.yukle())
            self.assertEqual((e.gorunen(t + 10), e.alanlar["olay"]), ("acik", 2))
            self.assertEqual(e.gorunen(t + 200), "bilinmiyor", "yeniden başlatmada bitiş anı korunur")
            with open(yol, "w") as f:
                f.write("{bozuk")
            self.assertFalse(nb.NobetDurumu(yol).yukle())


class Goz(unittest.TestCase):
    def test_nobette_ifadesi(self):
        self.assertIn("nobette", gz.IFADELER)
        r = gz.IFADELER["nobette"].renk
        self.assertGreater(r[0], 200)
        self.assertLess(r[1], 140, "kırmızı aile")
        y = gz.GozYasami(0.0, tohum=1)
        xler = []
        t = 0.0
        while t < 12:
            y.kare(t, "uyku", "nobette")
            xler.append(round(y._bakis_hedef[0]))
            t += 0.1
        self.assertEqual(y.ifade, "nobette")
        self.assertTrue({-26, 26} <= set(xler), "bakış soldan sağa tarar")


class KipKomutSatiri(unittest.TestCase):
    def test_ayristirici(self):
        from sensei import kip
        a = kip._ayristirici().parse_args(["nobet", "acik", "--bas", "1796240000", "--olay", "2", "--son", "1796241000",
                                          "--neden", "x y", "--ttl", "180", "--json"])
        self.assertEqual((a.islem, a.nobet_durum, a.olay, a.neden), ("nobet", "acik", 2, "x y"))
        a = kip._ayristirici().parse_args(["sessiz", "--sure", "10"])
        self.assertIsNone(a.nobet_durum)


@unittest.skipUnless(LINUX, "SENSEI (Linux) gerekir: uyarı perdesi ve ekran komutları")
class Ekran(unittest.TestCase):
    def setUp(self):
        from test_uyari import ciplak_uygulama
        self.d = tempfile.TemporaryDirectory()
        self.u = ciplak_uygulama(self.d.name)
        self.u.nobet = nb.NobetDurumu(os.path.join(self.d.name, "nobet.json"))

    def tearDown(self):
        self.u.zaman.depo.kapat()
        self.d.cleanup()

    def kip(self, **v):
        return json.loads(self.u.kip_komutu(json.dumps(dict(v, islem="nobet"))))

    def test_ac_hareket_kapat(self):
        t = time.time()
        c = self.kip(durum="acik", bas=t - 60, olay=0, ttl=180)
        self.assertEqual(c["nobet"]["gorunen"], "acik")
        self.assertIsNone(self.u.uyarilar.etkin)
        c = self.kip(durum="acik", bas=t - 60, olay=1, son=t - 1, ttl=180)
        self.assertTrue(c["hareket"])
        e = self.u.uyarilar.etkin
        self.assertEqual((e.tur, e.siddet), ("nobet", "nobet"))
        g = self.u.uyarilar.gorunum()
        self.assertEqual((g["etiket"], g["duygu"], g["durum"]), ("NÖBET · HAREKET", "saskin", "hata"))
        self.assertTrue(g["altyazi"][1][0].startswith("Hareket: "))
        self.assertEqual(self.u.no, self.u.yuz_no, "tepki yüz sayfasını getirir")
        self.assertEqual(self.kip(durum="durum")["nobet"]["olay"], 1)
        self.assertEqual(self.kip(durum="bozuk")["kod"], "dogrulama")
        c = self.kip(durum="kapali", ttl=2700)
        self.assertIsNone(c["nobet"]["gorunen"])

    def test_tepki_suresi_ve_tekil(self):
        from sensei import uyari as uy
        saat = [100.0]
        y = uy.UyariYoneticisi(saat=lambda: saat[0], kayit=lambda m: None)
        y.ekle(uy.Uyari("duyuru", "uyari", "x", "uyarı"))
        y.ekle(uy.Uyari("nobet", "nobet", "Hareket: 22:41", "oda", sure_sn=8.0), bos=False)
        self.assertEqual(y.etkin.tur, "nobet", "konuşma sürerken de ve uyarının önüne geçer")
        y.ekle(uy.Uyari("nobet", "nobet", "Hareket: 22:42", "oda", sure_sn=8.0))
        self.assertEqual(y.etkin.baslik, "Hareket: 22:42", "yeni hareket görünen tepkinin yerine geçer")
        self.assertEqual(sum(1 for x in y.sira if x.tur == "nobet"), 0, "sırada nöbet tepkisi birikmez")
        saat[0] += 8.1
        biten = y.adim()
        self.assertEqual([(u.tur, n) for u, n in biten], [("nobet", "sure")])


@unittest.skipUnless(LINUX, "yazı tipleri ve Pillow (SENSEI) gerekir")
class Cizim(unittest.TestCase):
    def test_ibare_her_sayfanin_altinda(self):
        import numpy as np
        from sensei import tema
        from sensei.sayfalar.temel import nobet_ibaresi, sayfa_noktalari
        bos = tema.zemin_olustur(480, 320)
        for ibare in (("EV NÖBET KİPİNDE", "22:33'ten beri · hareket 22:41", "kirmizi"),
                      ("NÖBET DURAKLATILDI", "televizyonun ekranı kapandı", "kehribar"),
                      ("NÖBET DURUMU BİLİNMİYOR", "son bilgi 22:50", "soluk")):
            img = bos.copy()
            d = tema.Cizici(img)
            sayfa_noktalari(d, 480, 320, 0, 5)
            once = np.asarray(img).copy()
            nobet_ibaresi(d, 480, 320, ibare, 5)
            a = np.asarray(img)
            satir = np.flatnonzero((a != once).any(axis=(1, 2)))
            sutun = np.flatnonzero((a != once).any(axis=(0, 2)))
            self.assertTrue(len(satir), ibare)
            self.assertGreaterEqual(satir.min(), 300, f"{ibare[2]}: yalnız en alt şeritte")
            self.assertLessEqual(satir.max(), 318)
            orta = [x for x in sutun if 205 <= x <= 275]
            self.assertEqual(orta, [], "sayfa noktalarına değmez")

    def test_nobet_gozu_ve_etiket(self):
        from test_yuz_cizim import Benzetim
        yd = yz.YuzDurumu(0.0)
        bz = Benzetim(time.time())
        for t in (0.0, 0.5, 1.0):
            bz.kare(yd, t, nobette=True)
        self.assertEqual(bz.sayfa.yasam.ifade, "nobette")
        self.assertEqual(bz.sayfa.baslik, "YÜZ · NÖBETTE")
        yd.uygula({"durum": "dinliyor"}, 1.1)
        for t in (1.1, 1.5, 2.0):
            bz.kare(yd, t, nobette=True)
        self.assertEqual(bz.sayfa.yasam.ifade, "dikkatli", "etkin uçta dinliyorum yüzü önceliklidir")


if __name__ == "__main__":
    unittest.main()
