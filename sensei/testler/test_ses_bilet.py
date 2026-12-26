"""Yerel masa bileti soketi istemcisi (sensei/ses/bilet.py), sahte ajan soketine karşı.

Linux (AF_UNIX) gerekir; SENSEI'de çalışır. Çalıştırma: python3 -m unittest discover -s testler -v
"""

import asyncio
import json
import os
import shutil
import socket
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

try:
    import aiohttp  # noqa: F401  (sahte_maestro aiohttp ister)
    from sahte_maestro import AJAN_ID, SahteAjan  # noqa: E402
    from sensei.ses import bilet as bl  # noqa: E402
    HAZIR = hasattr(socket, "AF_UNIX") and sys.platform.startswith("linux")
except ImportError:
    HAZIR = False


class Saat:
    def __init__(self, t=1000.0):
        self.t = t

    def __call__(self):
        return self.t


@unittest.skipUnless(HAZIR, "Linux ve aiohttp gerekir")
class YerelMasaSinama(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.klasor = tempfile.mkdtemp(prefix="sb")
        self.ajan = await SahteAjan(self.klasor).basla()
        self.ajan.tunel = "https://maestro.ornek/pwa/ajan/masa"

    async def asyncTearDown(self):
        await self.ajan.dur()
        shutil.rmtree(self.klasor, ignore_errors=True)

    async def test_durum(self):
        async with bl.YerelMasa(self.ajan.yol) as m:
            d = await m.durum()
        self.assertTrue(d["bagli"])
        self.assertEqual(d["ajan_id"], AJAN_ID)

    async def test_bilet_ve_gizlilik(self):
        async with bl.YerelMasa(self.ajan.yol) as m:
            b = await m.bilet_al()
            self.assertIn(b.bilet, self.ajan.gecerli)
            self.assertNotIn(b.bilet, repr(b))
            self.assertNotIn(b.bilet, json.dumps(b.ozet(0)))
            self.assertEqual(b.tunel, "https://maestro.ornek/pwa/ajan/masa")
            self.assertEqual((b.ajan_id, b.ad, b.oturum, b.sure_sn), (AJAN_ID, "SENSEI", 1000, 600))
            self.assertIs(await m.bilet_al(), b)       # ömrü uzun: yeniden istenmez
        self.assertEqual(len(self.ajan.bilet_istekleri()), 1)

    async def test_soket_kapaninca_bilet_iptal(self):
        async with bl.YerelMasa(self.ajan.yol) as m:
            await m.bilet_al()
            self.assertEqual(len(self.ajan.gecerli), 1)
        await asyncio.sleep(0.05)
        self.assertEqual(self.ajan.gecerli, {})
        self.assertEqual(self.ajan.kapanan, 1)

    async def test_yenileme_iki_dakika_kala(self):
        saat = Saat()
        async with bl.YerelMasa(self.ajan.yol, saat=saat) as m:
            b1 = await m.bilet_al()
            saat.t += 600 - 121
            self.assertIs(await m.bilet_al(), b1)
            saat.t += 2
            b2 = await m.bilet_al()
        self.assertNotEqual(b1.bilet, b2.bilet)
        istekler = self.ajan.bilet_istekleri()
        self.assertNotIn("yenile", istekler[0])
        self.assertEqual(istekler[1]["yenile"], b1.bilet)

    async def test_yenileme_reddedilirse_yeni_bilet(self):
        saat = Saat()
        async with bl.YerelMasa(self.ajan.yol, saat=saat) as m:
            b1 = await m.bilet_al()
            del self.ajan.gecerli[b1.bilet]            # ajan bileti düşürmüş
            saat.t += 590
            b2 = await m.bilet_al()
        istekler = self.ajan.bilet_istekleri()
        self.assertEqual(len(istekler), 3)
        self.assertEqual(istekler[1]["yenile"], b1.bilet)
        self.assertNotIn("yenile", istekler[2])
        self.assertNotEqual(b1.bilet, b2.bilet)

    async def test_yeni_bilet_yenilemez(self):
        async with bl.YerelMasa(self.ajan.yol) as m:
            await m.bilet_al()
            await m.yeni_bilet()
        self.assertTrue(all("yenile" not in i for i in self.ajan.bilet_istekleri()))

    async def test_ajan_hata_kodlari(self):
        for kod, yeniden in (("cevrimdisi", True), ("masa_yok", False), ("masa_kapali", False),
                             ("cok_fazla_istek", True), ("ic_hata", True)):
            self.ajan.hata = kod
            async with bl.YerelMasa(self.ajan.yol) as m:
                with self.assertRaises(bl.BiletHatasi) as c:
                    await m.bilet_al()
            self.assertEqual(c.exception.kod, kod)
            self.assertEqual(c.exception.yeniden, yeniden)
            self.assertEqual(c.exception.neden, "sahte neden")

    async def test_yetkisiz_ilk_satir(self):
        self.ajan.ilk_satir = {"t": "hata", "hata": "yetkisiz"}
        m = bl.YerelMasa(self.ajan.yol)
        await m.ac()
        await asyncio.sleep(0.05)                     # ajan satırı yazıp kapatmış olsun
        with self.assertRaises(bl.BiletHatasi) as c:
            await m.bilet_al()
        self.assertEqual(c.exception.kod, "yetkisiz")
        self.assertFalse(c.exception.yeniden)
        self.assertFalse(m.acik)

    async def test_soket_yok(self):
        with self.assertRaises(bl.BiletHatasi) as c:
            await bl.YerelMasa(os.path.join(self.klasor, "yok.sock")).ac()
        self.assertEqual(c.exception.kod, "soket_yok")

    @unittest.skipIf(hasattr(os, "geteuid") and os.geteuid() == 0, "root izin denetimine takılmaz")
    async def test_izin_yok(self):
        os.chmod(self.ajan.yol, 0)
        try:
            with self.assertRaises(bl.BiletHatasi) as c:
                await bl.YerelMasa(self.ajan.yol).ac()
            self.assertEqual(c.exception.kod, "izin_yok")
        finally:
            os.chmod(self.ajan.yol, 0o600)

    async def test_bozuk_json(self):
        self.ajan.yanit_degistir = lambda y: b"{bozuk\n"
        async with bl.YerelMasa(self.ajan.yol) as m:
            with self.assertRaises(bl.BiletHatasi) as c:
                await m.durum()
        self.assertEqual(c.exception.kod, "bozuk_yanit")

    async def test_cok_uzun_satir(self):
        self.ajan.yanit_degistir = lambda y: b"{" + b" " * 9000 + b"}\n"
        async with bl.YerelMasa(self.ajan.yol) as m:
            with self.assertRaises(bl.BiletHatasi) as c:
                await m.durum()
        self.assertEqual(c.exception.kod, "bozuk_yanit")

    async def test_baska_istegin_yaniti(self):
        self.ajan.yanit_degistir = lambda y: dict(y, istek="99")
        async with bl.YerelMasa(self.ajan.yol) as m:
            with self.assertRaises(bl.BiletHatasi) as c:
                await m.durum()
        self.assertEqual(c.exception.kod, "bozuk_yanit")

    async def test_eksik_bilet_alani(self):
        self.ajan.yanit_degistir = lambda y: {k: v for k, v in y.items() if k != "tunel"}
        async with bl.YerelMasa(self.ajan.yol) as m:
            with self.assertRaises(bl.BiletHatasi) as c:
                await m.bilet_al()
        self.assertEqual(c.exception.kod, "bozuk_yanit")

    async def test_ajan_yanit_vermezse(self):
        self.ajan.yanit_degistir = lambda y: b""
        m = bl.YerelMasa(self.ajan.yol, istek_suresi=0.5)
        await m.ac()
        with self.assertRaises(bl.BiletHatasi) as c:
            await m.durum()
        self.assertEqual(c.exception.kod, "zaman_asimi")
        self.assertFalse(m.acik)

    async def test_ajan_baglantiyi_kapatirsa(self):
        def kapat(y):
            raise ConnectionError
        self.ajan.yanit_degistir = kapat
        async with bl.YerelMasa(self.ajan.yol) as m:
            with self.assertRaises(bl.BiletHatasi) as c:
                await m.bilet_al()
        self.assertEqual(c.exception.kod, "baglanti_koptu")
        self.assertTrue(c.exception.yeniden)

    async def test_iptal(self):
        async with bl.YerelMasa(self.ajan.yol) as m:
            await m.bilet_al()
            await m.iptal()
            self.assertIsNone(m.bilet)
            self.assertEqual(self.ajan.gecerli, {})


class BiletCoz(unittest.TestCase):
    TAM = {"bilet": "m1.0123456789abcdef." + "A" * 43, "sure_sn": 600, "tunel": "https://m/pwa/ajan/masa/",
           "ajan_id": AJAN_ID if HAZIR else "aj_0123456789ab", "ad": "SENSEI", "oturum": 1000}

    @unittest.skipUnless(HAZIR, "Linux ve aiohttp gerekir")
    def test_gecerli(self):
        b = bl.bilet_coz(self.TAM, 10.0)
        self.assertEqual((b.son, b.tunel), (610.0, "https://m/pwa/ajan/masa"))

    @unittest.skipUnless(HAZIR, "Linux ve aiohttp gerekir")
    def test_gecersiz_alanlar(self):
        for k, v in (("bilet", ""), ("bilet", "iki kelime bilet"), ("sure_sn", 0), ("sure_sn", True),
                     ("sure_sn", "600"), ("tunel", "ftp://x"), ("ajan_id", "aj_x"), ("bilet", None)):
            with self.assertRaises(bl.BiletHatasi, msg=f"{k}={v!r}"):
                bl.bilet_coz(dict(self.TAM, **{k: v}), 0)


if __name__ == "__main__":
    unittest.main()
