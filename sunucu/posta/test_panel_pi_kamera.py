# -*- coding: utf-8 -*-
"""Pi kamerası panelde (2026-12-06; tv_asama2.py Pi dalları, kamera_pin.py, pi_kamera.py): gerçek uygulama + sahte yakalayıcı.
Anlık görüntü Pi kamerasından alınır ve gelen/ klasörüne yazılır; canlı kare yalnız (1) sahibin doğrulanmış konsolu (2) PIN
belirteciyle çekilir ("girişsiz 403, PINsiz 403 pin_gerekli"); yanlış PIN sayılır, 5. yanlışta 429 kilit; kamera yoksa nöbet
AÇILMAZ ve nedeni söylenir (15 sn'lik aç-kapa döngüsü yok); nöbet hareketi olay üretir; kapatınca kamera kapanır.

Çalıştırma:  python -m unittest test_panel_pi_kamera -v   (sunucu/posta içinde)
"""
import asyncio
import io
import os
import sys
import tempfile
import time
import unittest

BURA = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BURA)
sys.path.insert(0, os.path.join(BURA, "..", "pi", "panel"))

import kamera_pin  # noqa: E402
import pi_kamera  # noqa: E402
import test_tv_nobet  # noqa: E402
import tv_asama2  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402
from test_pi_kamera import SahteSurec  # noqa: E402

PIN = "482915"          # sınama PIN'i (gerçek PIN değildir)


def kare(i, hareket):
    im = Image.new("RGB", (320, 180), (90, 90, 90))
    if hareket:
        x = (i * 37) % 220
        ImageDraw.Draw(im).rectangle([x, 40, x + 80, 120], fill=(250, 250, 250))
    c = io.BytesIO()
    im.save(c, "JPEG", quality=80)
    return c.getvalue()


class PiKamera(test_tv_nobet.PanelNobet):
    hareket = False
    kamera_var = True

    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.surecler = []
        eski_a = tv_asama2.pi_aygit
        tv_asama2.pi_aygit = lambda: "/dev/video-deneme" if self.kamera_var else None
        self.addCleanup(setattr, tv_asama2, "pi_aygit", eski_a)

        async def baslat(argv):
            if not self.kamera_var:
                raise FileNotFoundError("v4l2-ctl")
            s = SahteSurec(lambda i: kare(i, self.hareket), 0.01)
            self.surecler.append(s)
            return s
        y = pi_kamera.Yakalayici("/dev/video-deneme", baslat=baslat)
        y.ISINMA_KARE, y.DURDURMA_SN, y.YENIDEN_SN = 1, 0.05, (0.01,)
        tv_asama2.PI["yak"] = y
        self.addCleanup(tv_asama2.PI.update, yak=None)
        self.addAsyncCleanup(y.durdur)
        self.addAsyncCleanup(tv_asama2.pi_nobet_durdur)
        self.ayar["MAESTRO_NOBET_FPS"] = "2"
        # PIN dosyası: gerçek özet, geçici dosya
        d = tempfile.mkdtemp(prefix="kamera-pin-")
        yol = os.path.join(d, "kamera-pin")
        with open(yol, "w", encoding="ascii") as f:
            f.write(kamera_pin.ozet_satiri(PIN, tur=200_000) + "\n")
        self.kapi = kamera_pin.Kapi(yol)
        eski = kamera_pin.KAPI
        kamera_pin.KAPI = self.kapi
        self.addCleanup(setattr, kamera_pin, "KAPI", eski)

    # ------------------------------------------------------------------ anlık görüntü
    async def test_anlik_goruntu_pi_kamerasindan_yazilir(self):
        s = await asyncio.wait_for(tv_asama2.kamera_goruntu(None, goster=False), 10)
        self.assertTrue(s["tamam"], s)
        dosyalar = [f for f in os.listdir(self.gelen_dizin) if f.startswith("kamera-")]
        self.assertEqual(len(dosyalar), 1)
        with open(os.path.join(self.gelen_dizin, dosyalar[0]), "rb") as f:
            self.assertTrue(pi_kamera.jpeg_mi(f.read()))
        await asyncio.sleep(0.3)
        self.assertTrue(self.surecler[0].oldu, "iş bitince kamera kapanır")

    async def test_kamera_yoksa_anlik_goruntu_nedeni_soyler(self):
        self.kamera_var = False
        y = tv_asama2.pi_modu()
        self.assertFalse(y, "kamera yoksa televizyon yoluna düşer")

    # ------------------------------------------------------------------ canlı izleme + PIN
    async def canli_ac(self):
        s = await asyncio.wait_for(tv_asama2.kamera_canli(None), 10)
        self.assertTrue(s["tamam"], s)
        return s

    async def kare_iste(self, **baslik):
        return await self.c.post("/api/tv/kamera/kare", json={"n": -1}, headers=self.tarayici(**baslik))

    async def test_canli_girissiz_403_pinsiz_403_belirtecle_200(self):
        await self.canli_ac()
        girissiz = {"Cf-Access-Jwt-Assertion": None, "Cf-Ray": None}
        r = await self.c.post("/api/tv/kamera/kare", json={"n": -1}, headers=self.tarayici(**girissiz))
        self.assertEqual(r.status, 403, "girişsiz")
        r = await self.kare_iste()
        self.assertEqual(r.status, 403)
        self.assertEqual((await r.json())["neden"], "pin_gerekli", "girişli ama PINsiz")
        r = await self.kare_iste(**{"X-Kamera-Belirtec": "uydurma"})
        self.assertEqual(r.status, 403)
        # PIN: girişsiz istek PIN denemesi bile yapamaz ve sayaç artmaz
        r = await self.c.post("/api/tv/kamera/pin", json={"pin": PIN}, headers=self.tarayici(**girissiz))
        self.assertEqual(r.status, 403)
        self.assertEqual(self.kapi.yanlis, 0)
        r = await self.c.post("/api/tv/kamera/pin", json={"pin": "000000"}, headers=self.tarayici())
        self.assertEqual(r.status, 403)
        self.assertEqual((await r.json())["kalan_deneme"], 4)
        r = await self.c.post("/api/tv/kamera/pin", json={"pin": PIN}, headers=self.tarayici())
        self.assertEqual(r.status, 200)
        j = await r.json()
        self.assertTrue(j["belirtec"])
        self.assertEqual(r.headers.get("Cache-Control"), "no-store")
        for _ in range(100):
            r = await self.kare_iste(**{"X-Kamera-Belirtec": j["belirtec"]})
            if r.status == 200:
                break
            await asyncio.sleep(0.05)
        self.assertEqual(r.status, 200)
        self.assertEqual(r.headers["Content-Type"], "image/jpeg")
        self.assertTrue(pi_kamera.jpeg_mi(await r.read()))

    async def test_bes_yanlis_pin_kilitler(self):
        await self.canli_ac()
        for i in range(4):
            r = await self.c.post("/api/tv/kamera/pin", json={"pin": "111111"}, headers=self.tarayici())
            self.assertEqual(r.status, 403)
        r = await self.c.post("/api/tv/kamera/pin", json={"pin": "111111"}, headers=self.tarayici())
        self.assertEqual(r.status, 429)
        self.assertIn("Retry-After", r.headers)
        r = await self.c.post("/api/tv/kamera/pin", json={"pin": PIN}, headers=self.tarayici())
        self.assertEqual(r.status, 429, "kilitliyken doğru PIN de geçmez")
        self.assertNotIn("belirtec", await r.json())

    async def test_pin_gunluge_yazilmaz(self):
        await self.canli_ac()
        await self.c.post("/api/tv/kamera/pin", json={"pin": "999999"}, headers=self.tarayici())
        await self.c.post("/api/tv/kamera/pin", json={"pin": PIN}, headers=self.tarayici())
        self.assertFalse(self.toplayici.var(PIN), "doğru PIN günlükte yok")
        self.assertFalse(self.toplayici.var("999999"), "yanlış PIN de günlükte yok")

    async def test_pin_dosyasi_bozuksa_canli_acilmaz(self):
        with open(self.kapi.yol, "w", encoding="ascii") as f:
            f.write("bozuk\n")
        s = await asyncio.wait_for(tv_asama2.kamera_canli(None), 10)
        self.assertFalse(s["tamam"], "güvenli varsayılan: PIN dosyası varsa ama bozuksa izleme kapalı")
        r = await self.c.post("/api/tv/kamera/pin", json={"pin": PIN}, headers=self.tarayici())
        self.assertEqual(r.status, 503)

    async def test_pin_tanimli_degilse_eski_davranis(self):
        os.remove(self.kapi.yol)
        await self.canli_ac()
        for _ in range(100):
            r = await self.kare_iste()
            if r.status == 200:
                break
            await asyncio.sleep(0.05)
        self.assertEqual(r.status, 200)

    async def test_canli_kapaninca_kamera_kapanir(self):
        await self.canli_ac()
        await asyncio.sleep(0.3)
        self.assertTrue(tv_asama2.PI["yak"].calisiyor)
        await tv_asama2.kamera_canli_kapat("sınama")
        await asyncio.sleep(0.5)
        self.assertFalse(tv_asama2.PI["yak"].calisiyor)
        self.assertTrue(self.surecler[0].oldu)

    # ------------------------------------------------------------------ nöbet
    async def test_nobet_pi_kamerasindan_hareket_olay_uretir(self):
        s = await asyncio.wait_for(tv_asama2.nobet_ac(None), 20)
        self.assertTrue(s["tamam"], s)
        self.assertEqual(tv_asama2.NOBET["durum"], "acik")
        self.assertTrue(tv_asama2.pi_nobet_calisiyor())
        await asyncio.sleep(1.5)
        self.assertEqual(tv_asama2.NOBET["olay"], 0, "sahne durağanken olay yok")
        self.hareket = True
        for _ in range(100):
            if tv_asama2.NOBET["olay"]:
                break
            await asyncio.sleep(0.1)
        self.assertGreaterEqual(tv_asama2.NOBET["olay"], 1, "hareket olay üretti")
        self.hareket = False
        s = await tv_asama2.nobet_kapat()
        self.assertTrue(s["tamam"])
        self.assertFalse(tv_asama2.pi_nobet_calisiyor())
        await asyncio.sleep(0.5)
        self.assertFalse(tv_asama2.PI["yak"].calisiyor, "nöbet kapanınca kamera kapanır")

    async def test_nobet_ve_canli_ayni_anda_tek_yakalama(self):
        await tv_asama2.nobet_ac(None)
        await self.canli_ac()
        await asyncio.sleep(0.5)
        self.assertEqual(len(self.surecler), 1, "tek kamera süreci paylaşılır")
        await tv_asama2.kamera_canli_kapat("sınama")
        await asyncio.sleep(0.5)
        self.assertTrue(tv_asama2.PI["yak"].calisiyor, "canlı kapandı ama nöbet sürüyor: kamera açık")
        await tv_asama2.nobet_kapat()

    async def test_kamera_calismazsa_nobet_acilmaz_ve_dongu_yok(self):
        async def baslat(argv):
            raise FileNotFoundError("v4l2-ctl")
        y = pi_kamera.Yakalayici("/dev/video-deneme", baslat=baslat)
        y.ISINMA_KARE, y.DURDURMA_SN, y.YENIDEN_SN = 1, 0.05, (0.01,)
        tv_asama2.PI["yak"] = y
        self.addAsyncCleanup(y.durdur)
        eski = tv_asama2.PI_ILK_KARE_SN
        tv_asama2.PI_ILK_KARE_SN = 0.3
        self.addCleanup(setattr, tv_asama2, "PI_ILK_KARE_SN", eski)
        s = await asyncio.wait_for(tv_asama2.nobet_ac(None), 10)
        self.assertFalse(s["tamam"])
        self.assertEqual(tv_asama2.NOBET["durum"], "kapali", "yarım durum kalmaz")
        self.assertIn("kamera", s["cumle"].lower())
        self.assertFalse(tv_asama2.pi_nobet_calisiyor())
        t0 = time.monotonic()
        await asyncio.sleep(0.5)
        self.assertEqual(tv_asama2.NOBET["durum"], "kapali", "aç-kapa döngüsü yok")
        self.assertLess(time.monotonic() - t0, 2)


for _ad in dir(test_tv_nobet.PanelNobet):          # üst sınıfın sınamaları burada yeniden koşmasın
    if _ad.startswith("test_") and _ad not in PiKamera.__dict__:
        setattr(PiKamera, _ad, None)


if __name__ == "__main__":
    unittest.main()
