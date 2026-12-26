# -*- coding: utf-8 -*-
"""Panelin kapanışı (sunucu/pi/panel/panel.py: kapanis, KAPANIS_SURESI). systemd paneli durdururken SIGTERM yollar; 90 sn
(TimeoutStopSec varsayılanı) içinde çıkmazsa öldürür. aiohttp (3.9+) kapanışta süren her isteği önce shutdown_timeout kadar
bekler, sonra yalnız istek gövdesini keser ve bir shutdown_timeout daha bekler: WebSocket ve akış (SSE) işleyicileri
kendiliğinden bitmez. Konsol/masa WebSocket'i ya da Slack dinleyicisinin onay akışı açıkken kapanış 2 × shutdown_timeout
sürer (run_app varsayılanı 60 sn: 120 sn). Gerçek uygulama (uygulama()) run_app'teki gibi AppRunner + TCPSite ile gerçek
yuvada (127.0.0.1, rastgele kapı) çalışır; Claude, merkez, ağ, ElevenLabs ve Cloudflare kullanılmaz.

Çalıştırma:  python -m unittest test_panel_kapanis -v   (sunucu/posta içinde)
"""
import asyncio
import os
import shutil
import sys
import tempfile
import time
import unittest

BURA = os.path.dirname(os.path.abspath(__file__))
os.environ["MAESTRO_POSTA_KOK"] = BURA
sys.path.insert(0, BURA)
sys.path.insert(0, os.path.join(BURA, "..", "pi", "panel"))
import aiohttp  # noqa: E402
from aiohttp import web  # noqa: E402

import panel  # noqa: E402

ANAHTAR = "panel-yerel-anahtar-sinama-0123456789"
AJAN = "aj_0123456789ab"
AIOHTTP = tuple(int(x) for x in aiohttp.__version__.split(".")[:2])


class PanelKapanis(unittest.IsolatedAsyncioTestCase):
    if os.name == "nt":                     # Windows'ta aiodns seçici döngü ister (Pi'de gerekmez)
        loop_factory = asyncio.SelectorEventLoop

    async def asyncSetUp(self):
        self.dizin = tempfile.mkdtemp(prefix="panel-kapanis-")
        self.addCleanup(shutil.rmtree, self.dizin, ignore_errors=True)
        self.yama("yerel_anahtar", lambda: ANAHTAR)
        self.yama("ops_env", lambda: {})       # Cloudflare Access ayarı yok: konsol bağlantısı doğrulanmamış (okur, sohbet eder)
        self.yama("MASA_AYAR_DOSYASI", os.path.join(self.dizin, "masa-ayar.json"))
        o = panel.OTURUM
        o.baglantilar.clear()
        o.bekleyen.clear()
        o.gecmis.clear()
        panel.ONAY_DINLEYICI.clear()
        panel.ONAY_DUYURU.clear()
        panel.MASA_BAGLANTILAR.clear()
        panel.AG.update(liste=[{"id": AJAN, "ad": "Ana PC", "durum": "etkin", "cevrimici": True, "bilgi": {"os": "windows"}}])
        self.addCleanup(panel.AG.update, liste=[], erisim=None, neden="", zaman=0, uyan=None)
        self.http = aiohttp.ClientSession()
        self.addAsyncCleanup(self.http.close)
        self.runner, self.kapandi = None, False
        self.addAsyncCleanup(self.son_temizlik)

    def yama(self, ad, deger):
        eski = getattr(panel, ad)
        setattr(panel, ad, deger)
        self.addCleanup(setattr, panel, ad, eski)

    async def son_temizlik(self):
        if self.runner is not None and not self.kapandi:
            await self.runner.cleanup()
        panel.OTURUM.baglantilar.clear()
        panel.MASA_BAGLANTILAR.clear()
        panel.ONAY_DINLEYICI.clear()
        panel.ONAY_DUYURU.clear()

    async def kur(self, sure, kanca=True):
        """Uygulamayı run_app'in yaptığı gibi kurar ve üç hiç bitmeyen isteği açar: konsol WebSocket'i, masa WebSocket'i
        (yerel anahtar + X-Maestro-Masa) ve Slack dinleyicisinin onay akışı. Her birinin kapanışını izleyen görevleri döner."""
        app = panel.uygulama()
        app.on_startup.remove(panel.basla)          # Claude süreci, merkez dinleyicisi ve HTTP oturumu yok
        app.on_cleanup.remove(panel.bitir)
        if not kanca:
            app.on_shutdown.remove(panel.kapanis)
        self.runner = web.AppRunner(app, shutdown_timeout=sure, access_log=None)
        await self.runner.setup()
        site = web.TCPSite(self.runner, "127.0.0.1", 0)
        await site.start()
        adres = "http://127.0.0.1:%d" % self.runner.addresses[0][1]

        konsol = await self.http.ws_connect(adres + "/ws")
        self.assertEqual((await konsol.receive_json(timeout=5))["t"], "gecmis")
        masa_ws = await self.http.ws_connect(adres + "/ws", headers={"X-Maestro-Yerel": ANAHTAR, "X-Maestro-Masa": AJAN,
                                                                      "X-Maestro-Masa-Oturum": "1"})
        self.assertEqual((await masa_ws.receive_json(timeout=5))["t"], "gecmis")
        akis = await self.http.get(adres + "/api/onay-slack/akis", headers={"X-Maestro-Yerel": ANAHTAR})
        self.assertEqual(akis.status, 200)
        self.assertEqual((await asyncio.wait_for(akis.content.readline(), 5)).strip(), b"event: merhaba")
        self.assertEqual(len(panel.OTURUM.baglantilar), 2)
        self.assertEqual(len(panel.MASA_BAGLANTILAR), 1)
        self.assertEqual(len(panel.ONAY_DINLEYICI), 1)

        async def ws_izle(ws):
            async for _ in ws:                      # sunucunun kapatmasını bekler (nabız pong'ları kendiliğinden)
                pass
            return ws.close_code, time.monotonic()

        async def akis_izle():
            temiz = True
            try:
                while await akis.content.readany():
                    pass
            except aiohttp.ClientPayloadError:
                temiz = False                       # akış sonu yazılmadan bağlantı kesildi
            finally:
                akis.close()
            return temiz, time.monotonic()
        return {"konsol": asyncio.create_task(ws_izle(konsol)), "masa": asyncio.create_task(ws_izle(masa_ws)),
                "akis": asyncio.create_task(akis_izle())}

    async def kapat(self):
        basla = time.monotonic()
        await self.runner.cleanup()
        self.kapandi = True
        return basla, time.monotonic() - basla

    async def test_acik_baglantilar_kapanisi_bekletmez(self):
        """Kanca bağlantıları bekleme başlamadan kapatır: kapanış shutdown_timeout'u beklemez; WebSocket'ler 1001 (gidiyor)
        koduyla, akış düzgün biter; kayıtlar boşalır."""
        sure = 5
        izle = await self.kur(sure)
        basla, gecen = await self.kapat()
        self.assertLess(gecen, 2.5, "kapanış %.2f sn sürdü (shutdown_timeout %d sn)" % (gecen, sure))
        for ad in ("konsol", "masa"):
            kod, an = await asyncio.wait_for(izle[ad], 5)
            self.assertEqual(kod, aiohttp.WSCloseCode.GOING_AWAY, ad)
            self.assertLess(an - basla, 2.5, ad)
        temiz, an = await asyncio.wait_for(izle["akis"], 5)
        self.assertTrue(temiz, "Slack akışı sonu yazılarak bitmeli")
        self.assertLess(an - basla, 2.5)
        self.assertEqual(len(panel.OTURUM.baglantilar), 0)
        self.assertEqual(len(panel.MASA_BAGLANTILAR), 0)
        self.assertEqual(len(panel.ONAY_DINLEYICI), 0)

    async def test_kanca_yokken_kapanis_iki_kez_bekler(self):
        """Kök nedenin gösterimi: kanca yokken aynı bağlantılar kapanışı 2 × shutdown_timeout tutar (aiohttp önce bekler,
        sonra yalnız istek gövdesini keser ve yine bekler). run_app varsayılanı 60 sn ile 120 sn: systemd'nin 90 sn'si aşılır.
        Bu sınama aiohttp'nin davranışını belgeler; yeni bir aiohttp sürümünde başarısız olursa kanca gereksizleşmiş olabilir."""
        if AIOHTTP < (3, 9):
            self.skipTest("aiohttp %s kapanışta işleyicileri hemen iptal eder" % aiohttp.__version__)
        sure = 1.0
        izle = await self.kur(sure, kanca=False)
        basla, gecen = await self.kapat()
        self.assertGreaterEqual(gecen, 2 * sure - 0.1, "kapanış %.2f sn sürdü" % gecen)
        for ad in ("konsol", "masa"):
            kod, _ = await asyncio.wait_for(izle[ad], 5)
            self.assertNotEqual(kod, aiohttp.WSCloseCode.GOING_AWAY, ad)
        await asyncio.wait_for(izle["akis"], 5)

    def test_kapanis_suresi_systemd_sinirinin_altinda(self):
        """Kalan uzun istekler (MCP oturumu, posta yardımcısı) en çok 2 × KAPANIS_SURESI bekletir; WebSocket kapatma ve
        Claude sürecinin beklemesi (5 sn) eklense de systemd'nin 90 sn'sinin çok altında kalmalı."""
        self.assertLessEqual(2 * panel.KAPANIS_SURESI + panel.WS_KAPAT_SURESI + 5, 45)
        self.assertIn(panel.kapanis, panel.uygulama().on_shutdown)


if __name__ == "__main__":
    unittest.main()
