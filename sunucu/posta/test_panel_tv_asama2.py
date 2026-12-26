# -*- coding: utf-8 -*-
"""TV ikinci aşama (2026-12-02; sunucu/pi/panel/tv_asama2.py, tv_kamera.py, panel.py kancaları): gerçek uygulama (uygulama())
ve aiohttp sınama istemcisiyle. Yerli kamera bağlantısı yayına girmez; anlık görüntü ve canlı görüntü yalnız panelin verdiği
belirteçle, yalnız televizyon ajanından, yalnız JPEG; canlı kareyi yalnız sahibin doğrulanmış konsolu çeker; el izni kapalıyken
kamera istenmez; kumandayla kapatılan pencere konsolda da kapanır; Grafana vekili yalnız televizyon ajanına.

Çalıştırma:  python -m unittest test_panel_tv_asama2 -v   (sunucu/posta içinde)
"""
import asyncio
import json
import os
import shutil
import sys
import tempfile
import unittest

BURA = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BURA)
sys.path.insert(0, os.path.join(BURA, "..", "pi", "panel"))

import panel  # noqa: E402
import tv_asama2  # noqa: E402
import tv_kamera  # noqa: E402
import tv_kipi  # noqa: E402
from test_panel_masa import AJAN, ACIK, PanelMasaTemel  # noqa: E402

TV = "aj_7e1e7e1e7e1e"
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 200 + b"\xff\xd9"


class PanelTvAsama2(PanelMasaTemel):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.izin = dict(ACIK)
        kayit = {"id": TV, "ad": "Salon TV ekranı", "durum": "etkin", "cevrimici": True, "izinler": self.izin,
                 "bilgi": {"os": "android", "yetenekler": ["tv_ekran", "ses_cikis", "izin", "ses_giris"]}}
        panel.AG["liste"].append(kayit)
        self.addCleanup(lambda: panel.AG["liste"].remove(kayit) if kayit in panel.AG["liste"] else None)
        eski_k, eski_b = tv_asama2.KAMERA, set(tv_asama2.KAMERA_BAG)
        tv_asama2.KAMERA = tv_kamera.Kayit()
        tv_asama2.KAMERA_BAG.clear()
        self.addCleanup(setattr, tv_asama2, "KAMERA", eski_k)
        self.addCleanup(lambda: (tv_asama2.KAMERA_BAG.clear(), tv_asama2.KAMERA_BAG.update(eski_b)))
        self.gelen_dizin = tempfile.mkdtemp(prefix="panel-gelen-")
        self.addCleanup(shutil.rmtree, self.gelen_dizin, ignore_errors=True)
        self.yama("GELEN", self.gelen_dizin)
        panel.PENCERELER.clear()

    async def baglan(self, sorgu, ajan=TV, bekle="masa_durum"):
        self.gelen, self.ikili = [], []
        ws = await self.c.ws_connect("/ws" + sorgu, headers=self.masa_basligi(**{"X-Maestro-Masa": ajan}))
        self.addAsyncCleanup(ws.close)
        await self.al(ws, bekle)
        return ws

    async def test_kamera_baglantisi_yayina_girmez(self):
        await self.baglan("?tv=1&sayfa=1")
        await self.baglan("?tv=1&kamera=1")
        k = tv_asama2.kamera_baglantisi()
        self.assertIsNotNone(k)
        self.assertTrue(k.tv_kamera)
        self.assertNotIn(k, panel.OTURUM.baglantilar, "altyazı, ses, gösterim ve etkin uç kararları kamera bağlantısını görmez")
        self.assertNotIn(k, tv_kipi.tv_baglantilari([k]), "kameraya ses gitmez")
        self.assertEqual(tv_kipi.ekran_hedefleri([k], True), [])
        self.assertTrue(self.toplayici.var("yerli kamera bağlantısı"))

    async def test_anlik_goruntu(self):
        await self.baglan("?tv=1&sayfa=1")
        kws = await self.baglan("?tv=1&kamera=1")
        is_ = asyncio.ensure_future(tv_asama2.kamera_goruntu(None, goster=True))
        istek = await self.al(kws, "tv_kamera", kip="goruntu")
        self.assertRegex(istek["belirtec"], r"^[A-Za-z0-9_-]{24}$")
        self.assertEqual((istek["genislik"], istek["yukseklik"]), (1280, 720))
        b = self.masa_basligi(**{"X-Maestro-Masa": TV, "Content-Type": "image/jpeg"})
        r = await self.c.post("/masa/tv/kamera/" + "x" * 24 + "?tur=goruntu", data=JPEG, headers=b)
        self.assertEqual(r.status, 404, "istenmemiş belirteç")
        r = await self.c.post("/masa/tv/kamera/%s?tur=goruntu" % istek["belirtec"], data=b"PNG", headers=b)
        self.assertEqual(r.status, 400, "yalnız JPEG")
        r = await self.c.post("/masa/tv/kamera/%s?tur=goruntu" % istek["belirtec"], data=JPEG,
                              headers=self.masa_basligi(**{"Content-Type": "image/jpeg"}))
        self.assertEqual(r.status, 404, "televizyon olmayan masa ajanı kare yükleyemez")
        r = await self.c.post("/masa/tv/kamera/%s?tur=goruntu" % istek["belirtec"], data=JPEG, headers=b)
        self.assertEqual(r.status, 200)
        s = await asyncio.wait_for(is_, 5)
        self.assertTrue(s["tamam"], s)
        self.assertRegex(s["dosya"], r"^gelen/kamera-\d{8}-\d{6}\.jpg$")
        with open(os.path.join(self.gelen_dizin, s["dosya"].split("/")[1]), "rb") as f:
            self.assertEqual(f.read(), JPEG)
        await asyncio.sleep(0.05)
        ac = self.yayin("pencere_ac")
        self.assertTrue(ac and ac[-1]["p"]["tur"] == "gorsel" and ac[-1]["p"]["kaynak"] == "/" + s["dosya"])
        self.assertTrue(ac[-1]["p"]["yalniz_konsol"], "kamera görüntüsü televizyona gitmez")
        r = await self.c.post("/masa/tv/kamera/%s?tur=goruntu" % istek["belirtec"], data=JPEG, headers=b)
        self.assertEqual(r.status, 404, "belirteç tek kullanımlık")

    async def test_buyuk_kare_tam_okunur(self):
        """2026-12-03 gerçek cihaz: anlık görüntü tam 65536 baytta kesildi ve "tamam" sayıldı (aiohttp read(n) yalnız tampondakini
        verir). 64 KiB'tan büyük kare baytı baytına saklanır; sonu eksik (FFD9 yok) kare reddedilir, görüntü "tamam" olmaz."""
        await self.baglan("?tv=1&sayfa=1")
        kws = await self.baglan("?tv=1&kamera=1")
        buyuk = bytes([0xFF, 0xD8, 0xFF, 0xE0]) + os.urandom(300 * 1024) + bytes([0xFF, 0xD9])
        b = self.masa_basligi(**{"X-Maestro-Masa": TV, "Content-Type": "image/jpeg"})
        is_ = asyncio.ensure_future(tv_asama2.kamera_goruntu(None))
        istek = await self.al(kws, "tv_kamera", kip="goruntu")
        r = await self.c.post("/masa/tv/kamera/%s?tur=goruntu" % istek["belirtec"], data=buyuk, headers=b)
        self.assertEqual(r.status, 200)
        s = await asyncio.wait_for(is_, 5)
        self.assertTrue(s["tamam"], s)
        with open(os.path.join(self.gelen_dizin, s["dosya"].split("/")[1]), "rb") as f:
            self.assertEqual(f.read(), buyuk, "kare kesilmeden saklanır")
        is_ = asyncio.ensure_future(tv_asama2.kamera_goruntu(None))
        istek = await self.al(kws, "tv_kamera", kip="goruntu")
        r = await self.c.post("/masa/tv/kamera/%s?tur=goruntu" % istek["belirtec"], data=buyuk[:65536], headers=b)
        self.assertEqual(r.status, 400, "sonu eksik kare (64 KiB'ta kesilmiş)")
        s = await asyncio.wait_for(is_, 5)
        self.assertFalse(s["tamam"], s)
        self.assertIn("bozuk", s["cumle"])

    async def test_govde_oku_eksik_ve_buyuk(self):
        class Akis:
            def __init__(self, parcalar):
                self.p = list(parcalar)

            async def read(self, n):
                return self.p.pop(0) if self.p else b""

        class Istek:
            def __init__(self, uzunluk, parcalar):
                self.content_length, self.content = uzunluk, Akis(parcalar)
        self.assertEqual(await tv_asama2.govde_oku(Istek(6, [b"abc", b"def"]), 100), (b"abcdef", None))
        self.assertEqual((await tv_asama2.govde_oku(Istek(10, [b"abc"]), 100))[1], "kare_eksik")
        self.assertEqual(await tv_asama2.govde_oku(Istek(500, []), 100), (b"", "kare_buyuk"))
        self.assertEqual(await tv_asama2.govde_oku(Istek(None, [b"x" * 60, b"x" * 60]), 100), (b"", "kare_buyuk"))

    async def test_goruntu_hatasi_ve_el_izni(self):
        await self.baglan("?tv=1&sayfa=1")
        kws = await self.baglan("?tv=1&kamera=1")
        is_ = asyncio.ensure_future(tv_asama2.kamera_goruntu(None))
        await self.al(kws, "tv_kamera", kip="goruntu")
        await kws.send_str(json.dumps({"t": "tv_kamera_durum", "durum": "hata", "kip": "goruntu", "neden": "arka_planda"}))
        s = await asyncio.wait_for(is_, 5)
        self.assertFalse(s["tamam"])
        self.assertIn("Maestro TV ekranda değil", s["cumle"])
        self.izin["el"] = False
        s = await tv_asama2.kamera_goruntu(None)
        self.assertFalse(s["tamam"])
        self.assertIn("kamera izni merkezde kapalı", s["cumle"])
        await self.sessiz(kws, "tv_kamera")

    async def test_canli_goruntu(self):
        await self.baglan("?tv=1&sayfa=1")
        kws = await self.baglan("?tv=1&kamera=1")
        s = await tv_asama2.kamera_canli(None)
        self.assertTrue(s["tamam"], s)
        istek = await self.al(kws, "tv_kamera", kip="canli")
        self.assertEqual((istek["fps"], istek["sure_sn"]), (3.0, 600))
        await asyncio.sleep(0.05)
        self.assertEqual(self.yayin("pencere_ac")[-1]["p"]["tur"], "kamera")
        r = await self.c.post("/api/tv/kamera/kare", json={"n": -1}, headers=self.tarayici())
        self.assertEqual(r.status, 204, "henüz kare yok")
        b = self.masa_basligi(**{"X-Maestro-Masa": TV, "Content-Type": "image/jpeg"})
        r = await self.c.post("/masa/tv/kamera/%s?tur=canli" % istek["belirtec"], data=JPEG, headers=b)
        self.assertEqual(r.status, 200)
        r = await self.c.post("/api/tv/kamera/kare", json={"n": -1}, headers=self.tarayici())
        self.assertEqual((r.status, r.headers.get("X-Kare-No"), r.headers.get("Content-Type")), (200, "1", "image/jpeg"))
        # 0.3.2: üst üste yüklenen kareler sıra numarasıyla; geç gelen eski kare yenisinin yerine geçmez
        r = await self.c.post("/masa/tv/kamera/%s?tur=canli&n=5" % istek["belirtec"], data=JPEG, headers=b)
        self.assertEqual(r.status, 200)
        r = await self.c.post("/masa/tv/kamera/%s?tur=canli&n=4" % istek["belirtec"], data=JPEG, headers=b)
        self.assertEqual((r.status, (await r.json()).get("eski")), (200, True))
        r = await self.c.post("/api/tv/kamera/kare", json={"n": -1}, headers=self.tarayici())
        self.assertEqual(r.headers.get("X-Kare-No"), "2", "eski kare sayılmaz")
        self.assertEqual(await r.read(), JPEG)
        r = await self.c.post("/api/tv/kamera/kare", json={"n": 2}, headers=self.tarayici())
        self.assertEqual(r.status, 204, "aynı kare yeniden gitmez")
        for h in ({"Cf-Access-Jwt-Assertion": None}, {"X-Maestro-Posta": None}, {"Origin": "https://kotu.ornek"}):
            r = await self.c.post("/api/tv/kamera/kare", json={"n": -1}, headers=self.tarayici(**h))
            self.assertEqual(r.status, 403, h)
        r = await self.c.post("/api/pencere-kapat", json={"id": tv_asama2.CANLI_PENCERE}, headers={"Origin": self.kaynak})
        self.assertEqual(r.status, 200)
        await self.al(kws, "tv_kamera", kip="kapat", hangi="canli")
        r = await self.c.post("/api/tv/kamera/kare", json={"n": -1}, headers=self.tarayici())
        self.assertEqual(r.status, 410)
        r = await self.c.post("/masa/tv/kamera/%s?tur=canli" % istek["belirtec"], data=JPEG, headers=b)
        self.assertEqual(r.status, 404, "kapanan canlı görüntünün karesi kabul edilmez")

    async def test_kumandayla_pencere_kapatma(self):
        panel.PENCERELER["p1"] = {"id": "p1", "tur": "metin", "metin": "x"}
        panel.PENCERELER["p2"] = {"id": "p2", "tur": "metin", "metin": "y"}
        ws = await self.baglan("?tv=1&sayfa=1")
        await ws.send_str(json.dumps({"t": "tv_pencere_kapat", "id": "p1"}))
        await asyncio.sleep(0.1)
        self.assertNotIn("p1", panel.PENCERELER)
        self.assertIn("p2", panel.PENCERELER)
        self.assertTrue(any(o.get("id") == "p1" for o in self.yayin("pencere_kapat")), "konsolda da kapanır")
        # televizyonun başka bağlantısı (arka plan ses istemcisi) ve televizyon olmayan masa sayfası kapatamaz
        ws2 = await self.baglan("?tv=1")
        await ws2.send_str(json.dumps({"t": "tv_pencere_kapat", "id": "p2"}))
        ws3 = await self.baglan("", ajan=AJAN)
        await ws3.send_str(json.dumps({"t": "tv_pencere_kapat", "id": "p2"}))
        await asyncio.sleep(0.1)
        self.assertIn("p2", panel.PENCERELER)

    async def test_grafana_yalniz_televizyona(self):
        self.ayar.update(MAESTRO_TV_GRAFANA_ADRES="https://pano.ornek.com", MAESTRO_TV_GRAFANA_PANOLAR="ornek-noc")
        r = await self.c.get("/masa/tv/grafana/d/ornek-noc", headers=self.masa_basligi())
        self.assertEqual(r.status, 404, "Windows masa penceresi Grafana vekilini kullanamaz")
        r = await self.c.get("/masa/tv/grafana/d/ornek-musteri", headers=self.masa_basligi(**{"X-Maestro-Masa": TV}))
        self.assertEqual(r.status, 404, "izinli olmayan pano")
        r = await self.c.get("/masa/tv/grafana/api/users", headers=self.masa_basligi(**{"X-Maestro-Masa": TV}))
        self.assertEqual(r.status, 404)


if __name__ == "__main__":
    unittest.main()
