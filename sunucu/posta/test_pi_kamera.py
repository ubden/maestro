# -*- coding: utf-8 -*-
"""Pi kamerası (sunucu/pi/panel/pi_kamera.py, 2026-12-06): cihaz bulma, MJPEG kare ayıklama, JPEG temizleme, Pillow ile hareket
algılama (duyarlılık, art arda kare, soğuma, parlaklık kayması) ve paylaşımlı yakalayıcı (sahte v4l2-ctl süreciyle: açılış kareleri
atılır, tüketici kalmayınca kapanır, süreç ölürse yeniden dener, hata söylenir).

Çalıştırma:  python -m unittest test_pi_kamera -v   (sunucu/posta içinde; Pillow gerekir)
"""
import asyncio
import io
import os
import sys
import tempfile
import unittest
from unittest import mock

BURA = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(BURA, "..", "pi", "panel"))

import pi_kamera  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402


def jpeg(blok=None, zemin=90, boyut=(320, 180), kalite=80):
    """Sahte kare: düz zemin + (varsa) beyaz bir blok (x, y, w, h)."""
    im = Image.new("RGB", boyut, (zemin, zemin, zemin))
    if blok:
        x, y, w, h = blok
        ImageDraw.Draw(im).rectangle([x, y, x + w, y + h], fill=(250, 250, 250))
    c = io.BytesIO()
    im.save(c, "JPEG", quality=kalite)
    return c.getvalue()


class KareBol(unittest.TestCase):
    def test_tam_kareler_ve_kalan(self):
        a, b, c = jpeg(), jpeg((10, 10, 40, 40)), jpeg((50, 50, 20, 20))
        kareler, kalan = pi_kamera.kare_bol(a + b + c[: len(c) // 2])
        self.assertEqual(kareler, [a, b])
        self.assertEqual(kalan, c[: len(c) // 2], "yarım kare bir sonraki okumayı bekler")
        kareler2, kalan2 = pi_kamera.kare_bol(kalan + c[len(c) // 2:] + a)
        self.assertEqual(kareler2, [c])
        self.assertEqual(kalan2, a)

    def test_sonu_eksik_kare_atilir(self):
        a, b = jpeg(), jpeg((5, 5, 30, 30))
        kareler, kalan = pi_kamera.kare_bol(a[:-30] + b + b)
        self.assertEqual(kareler, [b], "sonu (FFD9) olmayan kare kabul edilmez")
        self.assertEqual(kalan, b)

    def test_bos_ve_cop(self):
        self.assertEqual(pi_kamera.kare_bol(b""), ([], b""))
        self.assertEqual(pi_kamera.kare_bol(b"\x00\x01\x02"), ([], b""))

    def test_jpeg_mi(self):
        self.assertTrue(pi_kamera.jpeg_mi(jpeg()))
        self.assertFalse(pi_kamera.jpeg_mi(jpeg()[:-2]))
        self.assertFalse(pi_kamera.jpeg_mi(b"x" * 100))


class Resim(unittest.TestCase):
    def test_jpeg_temizle_standart_jpeg_uretir(self):
        v = pi_kamera.jpeg_temizle(jpeg(), 70)
        self.assertTrue(pi_kamera.jpeg_mi(v))
        self.assertEqual(Image.open(io.BytesIO(v)).size, (320, 180))

    def test_jpeg_temizle_kucultur(self):
        v = pi_kamera.jpeg_temizle(jpeg(boyut=(640, 360)), 70, en_genislik=320)
        self.assertEqual(Image.open(io.BytesIO(v)).size, (320, 180))

    def test_bozuk_kare_ValueError(self):
        with self.assertRaises(ValueError):
            pi_kamera.jpeg_temizle(b"\xff\xd8\xff" + b"x" * 200 + b"\xff\xd9")
        with self.assertRaises(ValueError):
            pi_kamera.gri_kucuk(b"degil bir jpeg")

    def test_gri_kucuk_boyut(self):
        g = pi_kamera.gri_kucuk(jpeg(boyut=(1280, 720)))
        self.assertEqual((g.size, g.mode), (pi_kamera.KUCUK, "L"))


class Hareket(unittest.TestCase):
    def gri(self, **k):
        return pi_kamera.gri_kucuk(jpeg(**k))

    def sahne(self, duyarlilik="orta", soguma=30.0):
        return pi_kamera.HareketAlgila(duyarlilik, soguma)

    def test_duran_sahne_olay_uretmez(self):
        d = self.sahne()
        for t in range(10):
            self.assertIsNone(d.isle(self.gri(), float(t)))

    def test_hareket_art_arda_iki_karede_olay(self):
        d = self.sahne()
        self.assertIsNone(d.isle(self.gri(), 0.0))
        self.assertIsNone(d.isle(self.gri(blok=(100, 40, 80, 80)), 0.5), "tek kare fark yetmez (anlık titreme)")
        s = d.isle(self.gri(blok=(110, 40, 80, 80)), 1.0)       # blok kaydı: fark sürüyor
        self.assertIsNotNone(s)
        self.assertGreater(s["skor"], 0.02)

    def test_tek_seferlik_fark_olay_degil(self):
        d = self.sahne()
        d.isle(self.gri(), 0.0)
        d.isle(self.gri(blok=(100, 40, 80, 80)), 0.5)
        self.assertIsNone(d.isle(self.gri(blok=(100, 40, 80, 80)), 1.0), "ikinci kare öncekiyle aynı: sayaç sıfırlanır")

    def test_soguma(self):
        d = self.sahne(soguma=30.0)
        d.isle(self.gri(), 0.0)
        d.isle(self.gri(blok=(20, 20, 80, 80)), 0.5)
        self.assertIsNotNone(d.isle(self.gri(blok=(120, 60, 80, 80)), 1.0))
        d.isle(self.gri(blok=(20, 20, 80, 80)), 2.0)
        self.assertIsNone(d.isle(self.gri(blok=(150, 80, 80, 80)), 3.0), "soğuma sürerken yeni olay yok")
        d.isle(self.gri(blok=(20, 20, 80, 80)), 20.0)
        self.assertIsNotNone(d.isle(self.gri(blok=(130, 90, 80, 80)), 40.0), "soğuma bitince hareket sürüyorsa olay yine olur")

    def test_butun_sahne_aydinlanirsa_hareket_sayilmaz(self):
        d = self.sahne("yuksek")
        d.isle(self.gri(zemin=90), 0.0)
        self.assertIsNone(d.isle(self.gri(zemin=130), 0.5), "pozlama/ışık kayması")
        self.assertIsNone(d.isle(self.gri(zemin=170), 1.0))

    def test_duyarlilik_kucuk_hareketi_ayirir(self):
        def say(duyarlilik):
            d, olay = self.sahne(duyarlilik, 0.0), 0
            d.isle(self.gri(), 0.0)
            for i in range(1, 9):
                if d.isle(self.gri(blok=(10 + i * 24, 30, 11, 11)), i * 0.5):    # ~%0,5 alanlık küçük cisim
                    olay += 1
            return olay
        self.assertGreater(say("yuksek"), 0)
        self.assertEqual(say("dusuk"), 0, "düşük duyarlılık küçük hareketi yok sayar")

    def test_boyut_degisince_sifirdan(self):
        d = self.sahne()
        d.isle(pi_kamera.gri_kucuk(jpeg(), (160, 90)), 0.0)
        self.assertIsNone(d.isle(pi_kamera.gri_kucuk(jpeg(), (80, 45)), 1.0))


class Cihaz(unittest.TestCase):
    def kur(self, dugumler):
        """dugumler: {ad: (index, surucu)} → (sys_kok, dev_kok, readlink yaması)."""
        sys_kok, dev_kok = tempfile.mkdtemp(), tempfile.mkdtemp()
        self.addCleanup(lambda: None)
        for ad, (index, surucu) in dugumler.items():
            os.makedirs(os.path.join(sys_kok, ad))
            with open(os.path.join(sys_kok, ad, "index"), "w") as f:
                f.write(index + "\n")
            open(os.path.join(dev_kok, ad), "w").close()
        suruculer = {os.path.join(sys_kok, ad, "device", "driver"): s for ad, (_, s) in dugumler.items()}
        return sys_kok, dev_kok, lambda yol: "/sys/bus/usb/drivers/" + suruculer[yol]

    def test_uvc_yakalama_dugumu_bulunur(self):
        sys_kok, dev_kok, rl = self.kur({"video0": ("0", "uvcvideo"), "video1": ("1", "uvcvideo"), "video19": ("0", "rpi-hevc-dec")})
        with mock.patch.object(pi_kamera.os, "readlink", rl):
            self.assertEqual(pi_kamera.cihaz_bul(sys_kok, dev_kok), os.path.join(dev_kok, "video0"))

    def test_uvc_yoksa_none(self):
        sys_kok, dev_kok, rl = self.kur({"video19": ("0", "rpi-hevc-dec"), "video20": ("0", "pispbe")})
        with mock.patch.object(pi_kamera.os, "readlink", rl):
            self.assertIsNone(pi_kamera.cihaz_bul(sys_kok, dev_kok))
        self.assertIsNone(pi_kamera.cihaz_bul("/yok/boyle/bir/yer", "/dev"))

    def test_kaynak_tv_kamerayi_gormezden_gelir(self):
        sys_kok, dev_kok, rl = self.kur({"video0": ("0", "uvcvideo")})
        with mock.patch.object(pi_kamera.os, "readlink", rl):
            self.assertIsNone(pi_kamera.aygit_sec(pi_kamera.ayar({"MAESTRO_KAMERA_KAYNAK": "tv"}), sys_kok, dev_kok))
            self.assertIsNotNone(pi_kamera.aygit_sec(pi_kamera.ayar({}), sys_kok, dev_kok))

    def test_ayar_siniri(self):
        a = pi_kamera.ayar({"MAESTRO_KAMERA_FPS": "99", "MAESTRO_KAMERA_GENISLIK": "5000", "MAESTRO_KAMERA_KAYNAK": "ne"})
        self.assertEqual((a["fps"], a["genislik"], a["kaynak"]), (30, 1920, "auto"))


class SahteSurec:
    """v4l2-ctl yerine: `kare(i)` baytlarını aralık arayla stdout'a yazar."""

    def __init__(self, kare, aralik, kac=None):
        self.stdout = asyncio.StreamReader()
        self.oldu = False
        self._g = asyncio.ensure_future(self._besle(kare, aralik, kac))

    async def _besle(self, kare, aralik, kac):
        i = 0
        try:
            while kac is None or i < kac:
                self.stdout.feed_data(kare(i))
                i += 1
                await asyncio.sleep(aralik)
            self.stdout.feed_eof()
        except asyncio.CancelledError:
            pass

    def kill(self):
        self.oldu = True
        self._g.cancel()
        self.stdout.feed_eof()

    async def wait(self):
        return 0


class Yakalayici(unittest.IsolatedAsyncioTestCase):
    def kur(self, kare=None, aralik=0.005, kac=None, **k):
        self.surecler = []
        kare = kare or (lambda i: jpeg((i % 50, 10, 30, 30)))

        async def baslat(argv):
            if getattr(self, "baslatilamaz", False):
                raise FileNotFoundError("v4l2-ctl")
            self.argv = argv
            s = SahteSurec(kare, aralik, kac if not self.surecler else None)
            self.surecler.append(s)
            return s
        y = pi_kamera.Yakalayici("/dev/video0", baslat=baslat, **k)
        y.ISINMA_KARE, y.DURDURMA_SN, y.YENIDEN_SN = 2, 0.05, (0.01, 0.02)
        self.addAsyncCleanup(y.durdur)
        return y

    async def test_ilk_tuketici_baslatir_acilis_kareleri_atilir(self):
        y = self.kur()
        self.assertEqual(self.surecler, [])
        y.ac("a")
        self.assertTrue(await y.sonraki(0, 3.0))
        self.assertEqual(len(self.surecler), 1)
        self.assertTrue(pi_kamera.jpeg_mi(y.son))
        self.assertTrue(y.calisiyor)
        self.assertIn("--stream-to=-", self.argv)
        self.assertIn("pixelformat=MJPG", " ".join(self.argv))

    async def test_tek_surec_paylasilir(self):
        y = self.kur()
        y.ac("canli")
        y.ac("nobet")
        await y.sonraki(0, 3.0)
        self.assertEqual(len(self.surecler), 1, "canlı ve nöbet aynı yakalamayı paylaşır")
        self.assertEqual(y.tuketici_sayisi(), 2)

    async def test_son_tuketici_ayrilinca_kamera_kapanir(self):
        y = self.kur()
        y.ac("a")
        y.ac("b")
        await y.sonraki(0, 3.0)
        y.birak("a")
        await asyncio.sleep(0.15)
        self.assertFalse(self.surecler[0].oldu, "b hâlâ tüketici")
        y.birak("b")
        await asyncio.sleep(0.3)
        self.assertTrue(self.surecler[0].oldu, "tüketici kalmadı: kamera kapandı")
        self.assertFalse(y.calisiyor)

    async def test_kisa_aralikla_yeniden_acilinca_kapanmaz(self):
        y = self.kur()
        y.ac("a")
        await y.sonraki(0, 3.0)
        y.birak("a")
        await asyncio.sleep(0.01)
        y.ac("b")
        await asyncio.sleep(0.2)
        self.assertEqual(len(self.surecler), 1)
        self.assertFalse(self.surecler[0].oldu)

    async def test_surec_olunce_yeniden_dener_hata_soylenir(self):
        y = self.kur(kac=6)
        y.ac("a")
        await y.sonraki(0, 3.0)
        for _ in range(100):
            await asyncio.sleep(0.02)
            if y.hata:
                break
        self.assertEqual(y.hata, "kamera_koptu")
        no = y.no
        self.assertTrue(await y.sonraki(no, 3.0), "yeni süreçten kare gelince devam")
        self.assertEqual(y.hata, "")
        self.assertGreaterEqual(len(self.surecler), 2)

    async def test_baslatilamazsa_zaman_asimi_ve_hata(self):
        self.baslatilamaz = True
        y = self.kur()
        y.ac("a")
        self.assertFalse(await y.sonraki(0, 0.2))
        self.assertEqual(y.hata, "kamera_acilamadi")

    async def test_bozuk_akis_tamponu_sifirlanir(self):
        y = self.kur(kare=lambda i: b"\x00" * 3_000_000 if i < 4 else jpeg((i % 40, 5, 20, 20)))
        y.ac("a")
        self.assertTrue(await y.sonraki(0, 4.0))


if __name__ == "__main__":
    unittest.main()
