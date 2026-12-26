# -*- coding: utf-8 -*-
"""Karakter cihaza sabit ve "mikrofonu kapat" (2026-12-03 gece; sunucu/pi/panel/panel.py, ses_ucu.py, hizli.py). Sahibinin
kararları: "SENSEI sesi sadece SENSEI'de kalacak. 'Televizyona geçer misin' dersem 'artık konuşmayı Maestro'ya veriyorum, ben
bu kutunun içinden çıkamam' gibi şeyler söyleyip TV'de Maestro devam edecek" ve "Mikrofonu kapat dersem dinlemeyi de kapatsın".
Değişmez: SENSEI'nin sesiyle sentezlenen ses (başlıkta ses_karakter=sensei) SENSEI dışındaki uca gitmez. SENSEI bağlı değilse
başka cihazda SENSEI taklit edilmez. Geçişte önce SENSEI kendi cihazında devreder, sonra hedefte Maestro devralır; ters yönde
önce Maestro bırakır, SENSEI karşılar. "Mikrofonu kapat" uç dinlemeyi bırakır, başka cihaza devretmez.

Çalıştırma:  python -m unittest test_panel_karakter_cihaz -v   (sunucu/posta içinde)
"""
import asyncio
import os
import sys
import unittest

BURA = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BURA)
sys.path.insert(0, os.path.join(BURA, "..", "pi", "panel"))

import hizli  # noqa: E402
import panel  # noqa: E402
import ses_ucu  # noqa: E402
from test_panel_sensei_uc import KONSOL_A, SENSEI_UC, SenseiTemel  # noqa: E402
from test_panel_kaynak import SENSEI  # noqa: E402

SENSEI_SES = "SenseiSes01"


class Temel(SenseiTemel):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.ayar["MAESTRO_KARAKTER_SESLERI"] = "sensei=" + SENSEI_SES
        self.yama("SIRA_PAYI_SN", 0.0)

    def sensei_soz(self, metin, ss):
        return {"metin": metin, "sesli": True, "ekler": [], "ws": ss, "masa": SENSEI, "mik": True}

    def cumle(self):
        d = self.yayin("delta")
        return d[-1]["metin"] if d else None


class Degismez(Temel):
    async def test_sensei_sesi_sensei_disina_gitmez(self):
        a, sa = await self.konsol_ac("k_aaaaaaaaaa")
        s, ss = await self.sensei_dinleme_ac(ses_verebilir=True)
        b = {"t": "ses", "sira": 0, "boyut": 3, "ses_karakter": "sensei"}
        self.assertFalse(await panel.ses_cifti(sa, b, b"abc"), "konsola gitmez")
        self.assertTrue(self.toplayici.var("SENSEI'nin sesi SENSEI dışındaki uca gönderilmedi"))
        self.assertTrue(await panel.ses_cifti(ss, b, b"abc"), "SENSEI'ye gider")
        self.assertTrue(await panel.ses_cifti(sa, {"t": "ses", "sira": 0, "boyut": 3}, b"abc"), "Maestro'nun sesi her yere")
        self.assertEqual(panel.ses_baslik_karakter(SENSEI_SES), {"ses_karakter": "sensei"})
        self.assertEqual(panel.ses_baslik_karakter(panel.SES_ID), {})
        self.assertEqual(panel.ses_baslik_karakter(None), {})

    async def test_turun_sesi_basliga_isaretlenir(self):
        a, sa = await self.konsol_ac("k_aaaaaaaaaa")
        k = {"tur": "konsol", "ws": sa, "ajan": None, "ad": "", "sinirli": False, "ses_id": SENSEI_SES, "uc": KONSOL_A}
        self.assertEqual(await panel.OTURUM.ses_gonder(0, b"SAHTE", k, {"soz": "Merhaba!"}), 0,
                         "SENSEI'nin sesiyle sentezlenen yanıt konsolda çalmaz")
        await self.sessiz(a, "ses", 0.2)


class SenseiBagliDegil(Temel):
    async def test_hitap_maestroya_kalir_taklit_yok(self):
        a, sa = await self.konsol_ac("k_aaaaaaaaaa")
        await self.ustlen(a)
        await self.mik_soz(a, "Sensei, saat kaç?")
        m = await self.soz_al()
        k = self.tur_kaynagi(m)
        self.assertEqual(k["karakter"], "maestro")
        self.assertTrue(k["sensei_yok"])
        self.assertIsNone(k["ses_id"], "Maestro'nun sesi")
        self.assertTrue(self.toplayici.var("SENSEI'ye hitap ama SENSEI bağlı değil"))
        await panel.OTURUM.gonder(m)
        self.assertIn("[SENSEI bağlı değil]", self.icerik()[-1])
        self.assertNotIn("[SENSEI'ye]", self.icerik()[-1])
        await self.metin("SENSEI şu an bağlı değil; saat on dört otuz, patron. ")
        await self.bitir()
        self.assertEqual(self.http.istekler[-1][0], panel.SES_ID)


class GecisDevri(Temel):
    async def test_senseiden_konsola_sensei_devreder_maestro_devralir(self):
        a, sa = await self.konsol_ac("k_aaaaaaaaaa")
        s, ss = await self.sensei_dinleme_ac(ses_verebilir=True)
        await self.ustlen(s)
        self.assertEqual(self.etkin(), SENSEI_UC)
        self.assertTrue(await panel.OTURUM.hizli_dene(self.sensei_soz("konsola geç", ss)))
        self.assertEqual(self.etkin(), KONSOL_A)
        d = await self.al(s, "ses", kod="devir")
        self.assertIn(d["soz"], ses_ucu.SENSEI_DEVREDER, "önce SENSEI kendi cihazında devreder")
        self.assertEqual((d.get("ses_karakter"), d.get("karakter")), ("sensei", "sensei"))
        self.assertIn((d["soz"], SENSEI_SES), self.uretilen, "SENSEI'nin kendi sesiyle")
        self.assertIn(self.cumle(), ses_ucu.MAESTRO_DEVRALDI, "sonra hedefte Maestro devralır")
        b = await self.al(a, "ses", 3.0)
        self.assertEqual(b["soz"], panel.sese_metni(self.cumle()))
        self.assertNotIn("ses_karakter", b)
        self.assertEqual(self.http.istekler[-1][0], panel.SES_ID, "Maestro'nun sesiyle")
        await self.sessiz(s, "ses", 0.2, sira=0)
        self.assertTrue(self.toplayici.var("karakter devri: SENSEI → Maestro"))
        bitti = self.yayin("bitti")[-1]
        self.assertNotEqual((bitti.get("ses") or {}).get("karakter"), "sensei", "sohbet etiketi: SENSEI sesi değil")

    async def test_konsoldan_senseiye_gec_maestro_birakir_sensei_karsilar(self):
        self.yama("sensei_karsila", self._hemen_karsila)
        a, sa = await self.konsol_ac("k_aaaaaaaaaa")
        await self.ustlen(a)
        s, ss = await self.sensei_dinleme_ac(ses_verebilir=True)
        self.assertEqual(hizli.eslestir("SENSEI'ye geç")["arg"], {"hedef": "sensei"})
        self.assertTrue(await panel.OTURUM.hizli_dene({"metin": "SENSEI'ye geç", "sesli": True, "ekler": [], "ws": sa,
                                                        "mik": True}))
        self.assertEqual(self.etkin(), SENSEI_UC)
        self.assertIn(self.cumle(), ses_ucu.MAESTRO_BIRAKIR)
        b = await self.al(a, "ses", 3.0)
        self.assertEqual(b["soz"], panel.sese_metni(self.cumle()), "Maestro bırakışı sözün geldiği konsolda")
        self.assertEqual(self.http.istekler[-1][0], panel.SES_ID)
        k = await self.al(s, "ses", 3.0, kod="karsilama")
        self.assertIn(k["soz"], ses_ucu.SENSEI_KARSILAR, "SENSEI kendi cihazında karşılar")
        self.assertEqual(k.get("ses_karakter"), "sensei")

    async def _hemen_karsila(self, gecikme):
        if panel.uc_sensei_mi(panel.OTURUM.etkin_uc.uc):
            await panel.sensei_cihazinda_soyle(ses_ucu.sec(ses_ucu.SENSEI_KARSILAR), "karsilama")

    async def test_hitapla_senseiye_maestro_birakir_sensei_yanitlar(self):
        a, sa = await self.konsol_ac("k_aaaaaaaaaa")
        await self.ustlen(a)
        s, ss = await self.sensei_dinleme_ac(ses_verebilir=True)
        await self.mik_soz(a, "Sensei, saat kaç?")
        m = await self.soz_al()
        self.assertEqual(m["ses_uc"], SENSEI_UC)
        b = await self.al(a, "ses", 3.0, kod="sensei_devir")
        self.assertIn(b["soz"], ses_ucu.MAESTRO_BIRAKIR, "Maestro konsolda bırakır")
        self.assertNotIn("ses_karakter", b)
        self.assertIn((b["soz"], None), self.uretilen, "Maestro'nun sesiyle")
        k = self.tur_kaynagi(m)
        self.assertEqual((k["karakter"], k["ses_id"]), ("sensei", SENSEI_SES))
        self.assertEqual(panel.OTURUM.ses_hedefleri(k), [ss], "yanıtı SENSEI kendi cihazında verir")


class MikrofonuKapat(Temel):
    def test_sozler(self):
        for soz in ("mikrofonu kapat", "Maestro, mikrofonu kapat", "Sensei mikrofonu kapat", "dinlemeyi kapat",
                    "dinlemeyi bırak", "beni dinleme", "sus ve dinleme", "mikrofonunu kapat"):
            with self.subTest(soz=soz):
                self.assertEqual(hizli.eslestir(soz)["niyet"], "mik_kapat")
        for soz in ("mikrofonu kapatma", "mikrofon kapalı mı", "beni dinle"):
            with self.subTest(soz=soz):
                e = hizli.eslestir(soz)
                self.assertTrue(e is None or e["niyet"] != "mik_kapat")
        self.assertIn("mik_kapat", panel.KAPI_KOMUT_NIYET)

    async def test_konsolda_dinleme_birakilir_devretmez(self):
        s, ss = await self.sensei_dinleme_ac(ses_verebilir=True)
        await self.ustlen(s)
        a, sa = await self.konsol_ac("k_aaaaaaaaaa")
        await self.ustlen(a)
        self.assertEqual(panel.OTURUM.etkin_uc.onceki, SENSEI_UC)
        self.assertTrue(await panel.OTURUM.hizli_dene({"metin": "mikrofonu kapat", "sesli": True, "ekler": [], "ws": sa,
                                                        "mik": True}))
        self.assertIsNone(self.etkin(), "kimse dinlemiyor (sahibi kapattı); SENSEI'ye devretmez")
        self.assertIsNone(panel.OTURUM.etkin_uc.onceki)
        await self.al(a, "masa_uc_kapat", 3.0)
        self.assertIn(self.cumle(), ses_ucu.MIK_KAPATTIM)
        self.assertTrue(self.toplayici.var("mikrofonu kapattı (sözle)"))

    async def test_senseide_mikrofon_kapanir_sensei_soyler(self):
        s, ss = await self.sensei_dinleme_ac(ses_verebilir=True)
        await self.ustlen(s)
        self.assertTrue(await panel.OTURUM.hizli_dene(self.sensei_soz("mikrofonu kapat", ss)))
        self.assertIsNone(self.etkin())
        e = await self.al(s, "masa_etkin_uc", 3.0, ben=False)
        self.assertEqual(e["neden"], "birakti:mik_kapat", "SENSEI mikrofonunu tümüyle kapatır")
        self.assertIn(self.cumle(), ses_ucu.SENSEI_MIK_KAPATTIM)
        b = await self.al(s, "ses", 3.0)
        self.assertEqual(b.get("ses_karakter"), "sensei", "onay SENSEI'nin sesiyle SENSEI'de")


if __name__ == "__main__":
    unittest.main()
