# -*- coding: utf-8 -*-
"""Nöbet kipi SENSEI'de (2026-12-03; tv_asama2 nobet_sensei_bildir, maestro-sensei-kip nobet): durum değişimlerinde ve
yenilemede SENSEI'ye süreli durum, SENSEI çevrimdışıyken nöbetin etkilenmemesi, eski SENSEI'ye duyuru yedeği,
maestro-tv-nobet durum çıktısında "sensei". Gerçek panel (test_tv_nobet.PanelNobet kurulumu), komutlar taklit.

Çalıştırma:  python -m unittest test_tv_nobet_sensei -v   (sunucu/posta içinde)
"""
import asyncio
import json
import time
import unittest

import test_tv_nobet as tn  # noqa: E402
from test_tv_nobet import tv_asama2  # noqa: E402


class NobetSensei(tn.PanelNobet):
    """PanelNobet'in sınamaları burada SENSEI bildirimi açıkken (komutlar taklit) bir kez daha koşar: SENSEI yolu nöbet
    zincirini bozmamalı."""
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.ayar["MAESTRO_NOBET_SENSEI"] = "1"
        eski = dict(tv_asama2.NOBET_SENSEI)
        self.addCleanup(lambda: (tv_asama2.NOBET_SENSEI.clear(), tv_asama2.NOBET_SENSEI.update(eski)))
        tv_asama2.NOBET_SENSEI.update(an=time.monotonic(), basari=None, durum=None, kod=None, suruyor=False, bekleyen=False,
                                      eski=False)
        self.sensei_kaydi = {"id": "aj_5e5e5e5e5e5e", "ad": "SENSEI", "durum": "etkin", "cevrimici": True, "bilgi": {"os": "linux"}}
        tn.panel.AG["liste"].append(self.sensei_kaydi)           # asıl düzenek liste ve zamanı kapanışta sıfırlar
        tn.panel.AG["zaman"] = time.time()
        self.komutlar = []
        self.kod = 0

        async def komut(argv, girdi=None, sure=60):
            self.komutlar.append(list(argv))
            await asyncio.sleep(0.01)
            return self.kod, ({"tamam": True} if self.kod == 0 else None), ""
        eski_k = tv_asama2.nobet_komut
        tv_asama2.nobet_komut = komut
        self.addCleanup(setattr, tv_asama2, "nobet_komut", eski_k)

    def sensei(self, ad="maestro-sensei-kip"):
        return [k for k in self.komutlar if k[0] == ad]

    async def ac(self):
        await self.baglan("?tv=1&sayfa=1")
        kws = await self.baglan("?tv=1&kamera=1")
        is_ = asyncio.ensure_future(tv_asama2.nobet_ac(None))
        await self.al(kws, "tv_kamera", kip="nobet")
        await kws.send_str(json.dumps({"t": "tv_kamera_durum", "durum": "acik", "kip": "nobet"}))
        s = await asyncio.wait_for(is_, 5)
        self.assertTrue(s["tamam"])
        await asyncio.sleep(0.1)
        return kws

    async def test_durum_degisimleri_senseiye_gider(self):
        kws = await self.ac()
        k = self.sensei()[-1]
        self.assertEqual(k[:5], ["maestro-sensei-kip", "nobet", "acik", "--ttl", "180"])
        self.assertIn("--bas", k)
        self.assertEqual(k[k.index("--olay") + 1], "0")
        self.assertEqual(self.sensei("maestro-sensei-duyur"), [], "yeni SENSEI'ye duyuru gitmez (ibare ve göz var)")
        await kws.send_str(json.dumps({"t": "tv_nobet_olay", "olay": "ob1", "an": 1, "skor": 0.2}))
        await asyncio.sleep(0.15)
        k = self.sensei()[-1]
        self.assertEqual(k[k.index("--olay") + 1], "1")
        self.assertIn("--son", k, "hareket anı gider: SENSEI kısa tepki verir")
        await kws.send_str(json.dumps({"t": "tv_kamera_durum", "durum": "duraklatildi", "kip": "nobet", "neden": "ekran_kapali"}))
        await asyncio.sleep(0.15)
        k = self.sensei()[-1]
        self.assertEqual(k[2], "duraklatildi")
        self.assertEqual(k[k.index("--neden") + 1], "televizyonun ekranı kapandı")
        await kws.send_str(json.dumps({"t": "tv_kamera_durum", "durum": "acik", "kip": "nobet", "neden": "surdu"}))
        await asyncio.sleep(0.15)
        self.assertEqual(self.sensei()[-1][2], "acik")
        o = await tv_asama2.nobet_ozet()
        self.assertTrue(o["sensei"]["gosteriyor"])
        await tv_asama2.nobet_kapat()
        await asyncio.sleep(0.15)
        self.assertEqual(self.sensei()[-1], ["maestro-sensei-kip", "nobet", "kapali", "--ttl", "2700"])
        self.assertFalse((await tv_asama2.nobet_ozet())["sensei"]["gosteriyor"])

    async def test_sensei_cevrimdisi_nobeti_etkilemez_donunce_guncellenir(self):
        self.kod = 74
        await self.ac()
        self.assertEqual(tv_asama2.NOBET["durum"], "acik", "nöbet açıldı")
        self.assertTrue(self.toplayici.var("SENSEI'ye bildirilemedi (çıkış 74)"))
        o = (await tv_asama2.nobet_ozet())["sensei"]
        self.assertEqual((o["gosteriyor"], o["neden"]), (False, "ulasilamadi"))
        n = len(self.sensei())
        tv_asama2.NOBET_SENSEI["an"] = time.monotonic() - tv_asama2.NOBET_SENSEI_ACIK_SN - 1
        self.kod = 0
        await tv_asama2.nobet_denetle()
        await asyncio.sleep(0.15)
        self.assertEqual(len(self.sensei()), n + 1, "yenileme")
        self.assertTrue(self.toplayici.var("SENSEI yeniden ulaşılabilir"))
        self.assertTrue((await tv_asama2.nobet_ozet())["sensei"]["gosteriyor"])
        await tv_asama2.nobet_denetle()
        await asyncio.sleep(0.05)
        self.assertEqual(len(self.sensei()), n + 1, "aralık dolmadan yeniden gitmez")

    async def test_eski_sensei_duyuru_yedegi(self):
        self.kod = 2
        await self.ac()
        await asyncio.sleep(0.1)
        d = self.sensei("maestro-sensei-duyur")
        self.assertEqual(d[-1][1:3], ["Nöbet kipi açık", "--siddet"])
        self.assertEqual((await tv_asama2.nobet_ozet())["sensei"]["neden"], "eski_surum")

    async def test_ayar_kapaliysa_gitmez(self):
        self.ayar["MAESTRO_NOBET_SENSEI"] = "0"
        await self.ac()
        await tv_asama2.nobet_denetle()
        self.assertEqual(self.komutlar, [])
        self.assertEqual((await tv_asama2.nobet_ozet())["sensei"]["neden"], "kapali_ayar")

    async def test_sensei_tanimsizsa_denenmez(self):
        """Temiz kurulum: SENSEI eklenmemişken komut çalışmaz, günlükte "bildirilemedi" yinelenmez; nöbet yine açılır."""
        tn.panel.AG["liste"].remove(self.sensei_kaydi)
        await self.ac()
        for _ in range(3):
            tv_asama2.NOBET_SENSEI["an"] = time.monotonic() - tv_asama2.NOBET_SENSEI_ACIK_SN - 1
            await tv_asama2.nobet_denetle()
        await tv_asama2.nobet_kapat()
        await asyncio.sleep(0.05)
        self.assertEqual(self.komutlar, [])
        self.assertFalse(self.toplayici.var("bildirilemedi") or self.toplayici.var("duyurusu gitmedi"))
        self.assertEqual((await tv_asama2.nobet_ozet())["sensei"], {"gosteriyor": False, "neden": "tanimsiz"})
        tn.panel.AG["liste"].append(self.sensei_kaydi)
        self.assertIsNotNone(await tv_asama2.nobet_sensei_bildir(), "sonradan eklenince bildirim başlar")

    async def test_ust_uste_istek_siralanir(self):
        tv_asama2.NOBET.update(durum="acik", baslangic=time.time() - 30, olay=0)
        a = asyncio.ensure_future(tv_asama2.nobet_sensei_bildir())
        await asyncio.sleep(0)
        tv_asama2.NOBET.update(olay=1, son_an=time.time())
        b = await tv_asama2.nobet_sensei_bildir()
        self.assertIsNone(b, "sürerken gelen istek beklenir")
        await a
        self.assertEqual(len(self.sensei()), 2)
        k = self.sensei()[-1]
        self.assertEqual(k[k.index("--olay") + 1], "1", "en güncel durum en son gider")


if __name__ == "__main__":
    unittest.main()
