# -*- coding: utf-8 -*-
"""Hitapla devir, çift söz, Maestro↔SENSEI devir sınırı ve oturum kapanış turu (2026-12-01; sunucu/pi/panel/panel.py +
masa.py). Sahibinin kararı: yanıtlayanı hitap belirler ("Sensei, …" → SENSEI karakteri, kendi sesiyle ve mümkünse SENSEI
cihazında); hitap yoksa o cihazda son konuşulan karakter 2 dk sürer, sonra cihazın sahibine döner. İki mikrofon aynı sözü
duyarsa tek tur. Bir işte Maestro↔SENSEI devri en çok 3. Oturum kapanmadan önce sessiz hafıza turu.
Claude süreci, ElevenLabs ve bildirim taklit edilir.

Çalıştırma:  python -m unittest test_panel_karakter -v   (sunucu/posta içinde)
"""
import asyncio
import json
import os
import sys
import time
import unittest

BURA = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BURA)
sys.path.insert(0, os.path.join(BURA, "..", "pi", "panel"))
import masa  # noqa: E402
import panel  # noqa: E402
from test_panel_kaynak import SENSEI, KaynakTemel  # noqa: E402
from test_panel_masa import AJAN  # noqa: E402


# ---------------------------------------------------------------------------------------------------- saf kurallar
class Hitap(unittest.TestCase):
    def test_hitap_cozumu(self):
        durumlar = {
            "Sensei, televizyonu aç": "sensei",
            "sensey bir bakar mısın": "sensei",
            "Sensi saat kaç": "sensei",
            "Senseyi": "sensei",
            "Hey Sensei, nasılsın?": "sensei",
            "televizyonu aç Sensei": "sensei",
            "Maestro, disk ne durumda": "maestro",
            "disk ne durumda, Maestro?": "maestro",
            "Mayestro yedek bitti mi": "maestro",
            "MAESTRO": "maestro",
            "Maestro, Sensei'yi uyandır": "maestro",
            "Sensei'ye söyle ekranını açsın": None,
            "SENSEI'nin ekranında saati göster": None,
            "Maestro'ya sor bakalım": None,
            "televizyonu aç": None,
            "sensör ne diyor": None,
            "": None,
            None: None,
            # 2026-12-02 sınaması (K3): baştaki ad özne (cihazın durumunu soran 3. kişi yüklem) → hitap değil
            "SENSEI şu an sessiz kipte mi?": None,
            "Sensei açık mı": None,
            "Sensei çalışıyor mu?": None,
            "Sensei ne durumda": None,
            "Maestro şu an meşgul mü": None,
            # seslenme kalır: virgül, 2. kişi, başka öznesi olan soru, istek
            "Sensei, şu an sessiz kipte mi?": "sensei",
            "Sensei sessiz kipte misin": "sensei",
            "Sensei hava güzel mi": "sensei",
            "Sensei nasılsın": "sensei",
            "Maestro disk dolu mu": "maestro",
        }
        for soz, beklenen in durumlar.items():
            with self.subTest(soz=soz):
                self.assertEqual(masa.hitap_coz(soz), beklenen)

    def test_karakter_secimi(self):
        self.assertEqual(masa.karakter_sec("sensei", ("maestro", 100.0), 101.0, "maestro"), ("sensei", "hitap"))
        self.assertEqual(masa.karakter_sec(None, ("sensei", 100.0), 219.0, "maestro"), ("sensei", "surdu"))
        self.assertEqual(masa.karakter_sec(None, ("sensei", 100.0), 221.0, "maestro"), ("maestro", "varsayilan"))
        self.assertEqual(masa.karakter_sec(None, None, 5.0, "sensei"), ("sensei", "varsayilan"))
        self.assertEqual(masa.karakter_sec(None, ("korsan", 4.0), 5.0, "sensei"), ("sensei", "varsayilan"), "bozuk kayıt")
        self.assertEqual(masa.karakter_sec(None, ("maestro", "x"), 5.0, "sensei"), ("sensei", "varsayilan"), "bozuk an")
        self.assertEqual(masa.karakter_sec(None, None, 5.0, "bilinmeyen"), ("maestro", "varsayilan"))

    def test_sensei_cihazi(self):
        self.assertTrue(masa.sensei_ajani_mi(SENSEI, {"ad": "SENSEI"}))
        self.assertTrue(masa.sensei_ajani_mi(SENSEI, {"ad": "Sensei"}))
        self.assertFalse(masa.sensei_ajani_mi(AJAN, {"ad": "Ana PC"}))
        self.assertFalse(masa.sensei_ajani_mi(SENSEI, None), "kayıt yoksa ve ayar yoksa SENSEI değil")
        self.assertTrue(masa.sensei_ajani_mi(AJAN, {"ad": "Ana PC"}, AJAN), "ayar (MAESTRO_SENSEI_AJAN) adı geçer")
        self.assertFalse(masa.sensei_ajani_mi(SENSEI, {"ad": "SENSEI"}, AJAN))
        self.assertEqual(masa.cihaz_sahibi(SENSEI, {"ad": "SENSEI"}), "sensei")
        self.assertEqual(masa.cihaz_sahibi(None), "maestro", "konsol")

    def test_karakter_sesleri(self):
        self.assertEqual(masa.karakter_sesleri_coz("sensei=Abcdefgh123|maestro=Zyxwvut999|korsan=Q1234567|sensei=;"),
                         {"sensei": "Abcdefgh123", "maestro": "Zyxwvut999"})
        self.assertEqual(masa.karakter_sesleri_coz(""), {})
        self.assertEqual(masa.karakter_sesi("sensei", {"sensei": "S1234567"}, "C1234567"), "S1234567")
        self.assertEqual(masa.karakter_sesi("sensei", {}, "C1234567"), "C1234567")
        self.assertIsNone(masa.karakter_sesi("maestro", {"sensei": "S1234567"}, None))
        self.assertEqual(masa.ses_karakteri("sensei", "S1234567"), "sensei")
        self.assertEqual(masa.ses_karakteri("sensei", None), "maestro", "SENSEI'ye ses tanımlı değilse Maestro'nun sesi")
        self.assertEqual(masa.ses_karakteri("maestro", "C1234567"), "maestro")
        self.assertEqual(masa.ses_karakteri("korsan", "C1234567"), "maestro")
        self.assertEqual(masa.karakter_etiketi("sensei"), "[SENSEI'ye]")
        self.assertEqual(masa.karakter_etiketi("maestro"), "")

    def test_cift_bul(self):
        son = [{"ajan": AJAN, "metin": "televizyonu aç", "an": 100.0}]
        self.assertIs(masa.cift_bul(son, SENSEI, "Televizyonu aç.", 101.5), son[0])
        self.assertIs(masa.cift_bul(son, SENSEI, "televizyonu açar", 101.0), son[0], "tanıyıcının küçük farkı")
        self.assertIsNone(masa.cift_bul(son, AJAN, "televizyonu aç", 101.0), "aynı cihaz")
        self.assertIsNone(masa.cift_bul(son, SENSEI, "televizyonu aç", 102.5), "2 sn'den sonra")
        self.assertIsNone(masa.cift_bul(son, SENSEI, "yedekler ne durumda", 100.5), "başka söz")
        self.assertIsNone(masa.cift_bul([{"ajan": AJAN, "metin": "x", "an": "?"}], SENSEI, "x", 1.0), "bozuk kayıt")
        self.assertGreater(masa.soz_benzerligi("Sensei, televizyonu aç", "sensei televizyonu aç"), 0.99)
        self.assertEqual(masa.soz_benzerligi("", "x"), 0.0)

    def test_cift_kazanan(self):
        sahip = {AJAN: "maestro", SENSEI: "sensei"}.get
        self.assertEqual(masa.cift_kazanan(AJAN, SENSEI, None, sahip), ("ilk", "ilk_gelen"))
        self.assertEqual(masa.cift_kazanan(AJAN, SENSEI, "sensei", sahip), ("ikinci", "hitap"))
        self.assertEqual(masa.cift_kazanan(SENSEI, AJAN, "sensei", sahip), ("ilk", "ilk_gelen"), "hitap edilen zaten ilk")
        self.assertEqual(masa.cift_kazanan(SENSEI, AJAN, "maestro", sahip), ("ikinci", "hitap"))
        self.assertEqual(masa.cift_kazanan(AJAN, "aj_cccccccccccc", "maestro", {AJAN: "maestro"}.get), ("ilk", "ilk_gelen"),
                         "ikisi de Maestro cihazı: ilk gelen")

    def test_devir_siniri_ve_soz(self):
        self.assertEqual(masa.devir_siniri_coz(""), 3)
        self.assertEqual(masa.devir_siniri_coz("5"), 5)
        self.assertEqual(masa.devir_siniri_coz("0"), 3)
        self.assertEqual(masa.devir_siniri_coz("x"), 3)
        sozlukler = (masa.VARSAYILAN_ONAY_SOZLERI, masa.VARSAYILAN_RET_SOZLERI, masa.VARSAYILAN_KAPAT_SOZLERI) + \
            tuple(masa.VARSAYILAN_KOMUT_SOZLERI.values())
        self.assertTrue(masa.panel_soz_metni("devir_siniri", sozlukler), "devir cümlesi hiçbir sözlük sözünü içermez")
        for m in masa.CIFT_METNI.values():
            self.assertFalse(any(masa.soz_iceriyor(m, s) for s in sozlukler))


# ---------------------------------------------------------------------------------------------------- panel
class Karakter(KaynakTemel):
    async def konsol_soz(self, metin, sesli=False):
        await panel.OTURUM.gonder({"metin": metin, "sesli": sesli, "ekler": [], "ws": self.konsol})

    async def test_konsolda_senseiye_hitap_ve_surmesi(self):
        await self.sensei_baglan()                  # 2026-12-03 gece: SENSEI bağlı değilse SENSEI taklit edilmez
        await self.konsol_soz("Sensei, nasılsın?")
        self.assertEqual(self.icerik()[-1], "[SENSEI'ye] Sensei, nasılsın?")
        self.assertEqual(panel.OTURUM.t["karakter"], "sensei")
        self.assertEqual(self.yayin("kullanici")[-1]["karakter"], "sensei")
        await self.metin("Bomba gibiyim patron! ")
        await panel.OTURUM.isle({"type": "assistant", "message": {"content": [{"type": "text", "text": "Bomba gibiyim patron!"}]}})
        await self.bitir()
        self.assertEqual(self.yayin("bitti")[-1]["karakter"], "sensei")
        self.assertEqual([o.get("karakter") for o in panel.OTURUM.gecmis if o.get("t") == "asistan"][-1], "sensei")
        await self.konsol_soz("peki saat kaç")
        self.assertEqual(self.icerik()[-1], "[SENSEI'ye] peki saat kaç", "hitapsız söz 2 dk içinde SENSEI'de kalır")
        await self.bitir()
        k, an = panel.OTURUM.karakter_durum["konsol"]
        panel.OTURUM.karakter_durum["konsol"] = (k, an - 121)
        await self.konsol_soz("yedekler ne durumda")
        self.assertEqual(self.icerik()[-1], "yedekler ne durumda", "2 dk sonra konsolun sahibi Maestro")
        self.assertEqual(self.yayin("kullanici")[-1]["karakter"], "maestro")
        await self.bitir()
        self.assertTrue(self.toplayici.var("tur karakteri: sensei", "neden=hitap", "cihaz=konsol"))

    async def test_sensei_cihazinda_maestroya_hitap(self):
        self.ayar["MAESTRO_MASA_SESLERI"] = SENSEI + "=SenseiSes0123"
        ws, _ = await self.sensei_baglan()
        await self.yolla(ws, t="kullanici", metin="Maestro, disk ne durumda", sesli=True)
        await panel.OTURUM.gonder(await self.soz_al())
        self.assertEqual(self.icerik()[-1], "[sesli][SENSEI][ayrıntı:konsol] Maestro, disk ne durumda")
        self.assertEqual(panel.OTURUM.t["karakter"], "maestro")
        await self.metin("Disk yüzde kırk, patron. ")
        await self.bitir()
        self.assertEqual(self.http.istekler[-1][0], panel.SES_ID, "Maestro'ya hitap: SENSEI cihazında da Maestro'nun sesi")
        o = await self.al(ws, "ses", sira=0)
        self.assertNotIn("karakter", o)
        await self.yolla(ws, t="kullanici", metin="peki ya bellek", sesli=True)
        await panel.OTURUM.gonder(await self.soz_al())
        self.assertEqual(panel.OTURUM.t["karakter"], "maestro", "son konuşulan sürer")
        await self.bitir()

    async def test_sensei_cihazinda_varsayilan_sensei_ve_ajan_sesi(self):
        self.ayar["MAESTRO_MASA_SESLERI"] = SENSEI + "=SenseiSes0123"
        ws, _ = await self.sensei_baglan()
        await self.yolla(ws, t="kullanici", metin="saat kaç", sesli=True)
        await panel.OTURUM.gonder(await self.soz_al())
        self.assertEqual(panel.OTURUM.t["karakter"], "sensei")
        await self.metin("On dört otuz, patron! ")
        await self.bitir()
        self.assertEqual(self.http.istekler[-1][0], "SenseiSes0123")
        o = await self.al(ws, "ses", sira=0)
        self.assertEqual(o.get("karakter"), "sensei")

    async def test_karakter_sesi_ayari(self):
        self.ayar["MAESTRO_KARAKTER_SESLERI"] = "sensei=KarakterSes99"
        await self.sensei_baglan()                  # 2026-12-03 gece: SENSEI'nin sesi yalnız SENSEI bağlıyken (ses oraya gider)
        await self.konsol_soz("Sensei, şaka yap", sesli=True)
        self.assertEqual(self.yayin("kullanici")[-1].get("ses_karakter"), "sensei", "sohbet etiketi için alan")
        o = panel.OTURUM.t["olcum"]
        await self.metin("Bilgisayara neden üşümez dedim, patron. ")
        await self.bitir()
        self.assertEqual(self.http.istekler[-1][0], "KarakterSes99")
        self.assertEqual(o.get("ses_karakter"), "sensei")
        self.assertEqual(panel.tur_gunlugu.satira(o).get("ses_karakter"), "sensei", "tur günlüğü satırı")
        self.assertTrue(self.toplayici.var("tur karakteri: sensei", "ses=SENSEI sesi (Karakter…)"))
        await self.konsol_soz("Maestro, teşekkürler", sesli=True)
        self.assertEqual(self.yayin("kullanici")[-1].get("ses_karakter"), "maestro")
        o = panel.OTURUM.t["olcum"]
        await self.metin("Rica ederim, patron. ")
        await self.bitir()
        self.assertEqual(self.http.istekler[-1][0], panel.SES_ID)
        self.assertEqual(o.get("ses_karakter"), "maestro")
        self.assertTrue(self.toplayici.var("tur karakteri: maestro", "ses=varsayılan (Maestro sesi)"))
        await self.konsol_soz("Sensei, sessiz soru")
        self.assertNotIn("ses_karakter", self.yayin("kullanici")[-1], "sessiz turda alan yok")
        await self.bitir()

    async def test_sensei_sesi_tanimsizken_maestro_sesi(self):
        await self.konsol_soz("Sensei, merhaba", sesli=True)
        o = panel.OTURUM.t["olcum"]
        await self.metin("Merhaba patron! ")
        await self.bitir()
        self.assertEqual(self.http.istekler[-1][0], panel.SES_ID)
        self.assertEqual(o.get("ses_karakter"), "maestro")
        self.assertEqual(self.yayin("kullanici")[-1].get("ses_karakter"), "maestro")

    async def ana_pc_ve_sensei(self):
        s, _ = await self.sensei_baglan()
        sw = self.sunucu_ws(SENSEI)
        self.gelen_s, self.ikili_s = self.gelen, self.ikili
        a, _ = await self.masa_baglan()
        aw = self.sunucu_ws(AJAN)
        return a, aw, s, sw

    async def test_sensei_karakterinin_sesi_sensei_cihazina(self):
        a, aw, s, sw = await self.ana_pc_ve_sensei()
        await self.yolla(a, t="kullanici", metin="Sensei, bir fıkra anlat", sesli=True)
        await panel.OTURUM.gonder(await self.soz_al())
        self.assertEqual(self.icerik()[-1], "[sesli][Ana PC][SENSEI'ye] Sensei, bir fıkra anlat")
        self.assertEqual(panel.OTURUM.ses_hedefleri(panel.OTURUM.t["kaynak"]), [sw])
        await self.metin("Temel bir gün bilgisayar almış, patron. ")
        await self.bitir()
        o = await self.al(s, "ses", sira=0)
        self.assertEqual(o["karakter"], "sensei")
        await self.sessiz(a, "ses")

    async def test_sensei_cihazi_bagli_degilse_soran_baglantiya(self):
        a, _ = await self.masa_baglan()
        aw = self.sunucu_ws(AJAN)
        await self.yolla(a, t="kullanici", metin="Sensei, bir fıkra anlat", sesli=True)
        await panel.OTURUM.gonder(await self.soz_al())
        self.assertEqual(panel.OTURUM.ses_hedefleri(panel.OTURUM.t["kaynak"]), [aw])

    async def test_sensei_sesi_cihazda_ayari_kapali(self):
        self.ayar["MAESTRO_SENSEI_SES_CIHAZDA"] = "0"
        a, aw, s, sw = await self.ana_pc_ve_sensei()
        await self.yolla(a, t="kullanici", metin="Sensei, bir fıkra anlat", sesli=True)
        await panel.OTURUM.gonder(await self.soz_al())
        self.assertEqual(panel.OTURUM.ses_hedefleri(panel.OTURUM.t["kaynak"]), [aw])

    async def test_slack_turu_maestro(self):
        await panel.OTURUM.gonder({"metin": "Sensei, disk ne durumda", "sesli": False, "ekler": [], "slack": {"kanal": "D1"}})
        self.assertNotIn("[SENSEI'ye]", self.icerik()[-1])
        self.assertNotIn("karakter", self.yayin("kullanici")[-1])


class CiftSoz(KaynakTemel):
    """İki mikrofonun aynı sözü duyması (2026-12-01): etkin uç (2026-12-02 gece) açıkken yalnız bir cihaz dinlediği için
    çift söz ancak MAESTRO_ETKIN_UC=kapali (eski kip) iken olur; kural o kip için korunur ve burada o kipte sınanır.
    Etkin uç açıkken ikinci (etkin olmayan) cihazın sözü kapıdan önce reddedilir: test_panel_etkin_uc."""

    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.ayar["MAESTRO_ETKIN_UC"] = "kapali"

    async def iki_masa(self):
        s, _ = await self.sensei_baglan()
        sw = self.sunucu_ws(SENSEI)
        gs = self.gelen
        a, _ = await self.masa_baglan()
        aw = self.sunucu_ws(AJAN)
        self.gelen_s = gs
        return a, aw, s, sw

    async def test_ayni_soz_tek_tur_ilk_gelen(self):
        panel.OTURUM.mesgul = True                          # söz kuyrukta beklesin
        a, aw, s, sw = await self.iki_masa()
        await self.yolla(a, t="kullanici", metin="Televizyonu aç", sesli=True)
        await self.bekle_kosul(lambda: len(panel.OTURUM.sira) == 1)
        await self.yolla(s, t="kullanici", metin="televizyonu aç.", sesli=True)
        o = await self.al(s, "masa_cift")
        self.assertEqual((o["kazandi"], o["neden"], o["kazanan"], o["ad"]), (False, "ilk_gelen", AJAN, "Ana PC"))
        self.assertTrue(o["metin"])
        await asyncio.sleep(0.05)
        self.assertEqual(len(panel.OTURUM.sira), 1, "ikinci söz kuyruğa girmez")
        self.assertIs(panel.OTURUM.sira[0]["ws"], aw)
        await self.sessiz(a, "masa_cift")
        self.assertTrue(self.toplayici.var("çift söz tek tur sayıldı", "kazanan=" + AJAN, "neden=ilk_gelen"))

    async def test_hitap_edilen_cihaz_kazanir_kuyruktayken(self):
        panel.OTURUM.mesgul = True
        a, aw, s, sw = await self.iki_masa()
        await self.yolla(a, t="kullanici", metin="Sensei, televizyonu aç", sesli=True)
        await self.bekle_kosul(lambda: len(panel.OTURUM.sira) == 1)
        await self.yolla(s, t="kullanici", metin="Sensei televizyonu aç", sesli=True)
        o = await self.al(a, "masa_cift")
        self.assertEqual((o["kazandi"], o["neden"], o["kazanan"]), (False, "hitap", SENSEI))
        o = await self.al(s, "masa_cift")
        self.assertEqual((o["kazandi"], o["tur_metni"]), (True, "Sensei, televizyonu aç"))
        self.assertEqual(len(panel.OTURUM.sira), 1)
        m = panel.OTURUM.sira[0]
        self.assertEqual((m["ws"], m["masa"]), (sw, SENSEI), "bekleyen söz SENSEI'nin turu oldu")
        panel.OTURUM.mesgul = False
        panel.OTURUM.sira.clear()
        await panel.OTURUM.gonder(m)
        self.assertEqual(self.icerik()[-1], "[sesli][SENSEI][SENSEI'ye][ayrıntı:konsol] Sensei, televizyonu aç")

    async def test_hitap_edilen_cihaz_kazanir_tur_surerken(self):
        a, aw, s, sw = await self.iki_masa()
        await self.yolla(a, t="kullanici", metin="Sensei, televizyonu aç", sesli=True)
        m = await self.soz_al()
        panel.OTURUM.sira.remove(m)                          # calistir'in yaptığı: işlenen söz sıradan çıkar
        await panel.OTURUM.gonder(m)
        self.assertIs(panel.OTURUM.t["kaynak"]["ws"], aw)
        self.assertEqual(panel.OTURUM.t["yer"], "ekran", "Ana PC penceresi ekranlı")
        await self.yolla(s, t="kullanici", metin="sensei televizyonu aç", sesli=True)
        await self.al(s, "masa_cift", kazandi=True)
        k = panel.OTURUM.t["kaynak"]
        self.assertEqual((k["ws"], k["ajan"], k["karakter"]), (sw, SENSEI, "sensei"))
        self.assertTrue(k["sinirli"], "otomatik onay sınırı: ikisinin sıkı olanı")
        self.assertIs(panel.OTURUM.t["tts"].kaynak, k)
        self.assertEqual((panel.OTURUM.t["yer"], panel.OTURUM.t["tts"].yer), ("konsol", "konsol"),
                         "tur ekransız SENSEI'ye geçti: ayrıntının yeri de (Slack dinleyicisi yok: konsol)")
        await self.metin("Açıyorum patron! ")
        await self.bitir()
        await self.al(s, "ses", sira=0)
        await self.sessiz(a, "ses")

    async def test_iki_saniyeden_sonra_ayri_tur_ve_ayar(self):
        panel.OTURUM.mesgul = True
        a, aw, s, sw = await self.iki_masa()
        await self.yolla(a, t="kullanici", metin="televizyonu aç", sesli=True)
        await self.bekle_kosul(lambda: len(panel.OTURUM.sira) == 1)
        panel.MASA_SON_SOZ[-1]["an"] -= 2.5
        await self.yolla(s, t="kullanici", metin="televizyonu aç", sesli=True)
        await self.bekle_kosul(lambda: len(panel.OTURUM.sira) == 2)
        while not panel.OTURUM.kuyruk.empty():
            panel.OTURUM.kuyruk.get_nowait()
        panel.OTURUM.sira.clear()
        self.ayar["MAESTRO_MASA_CIFT"] = "0"
        await self.yolla(a, t="kullanici", metin="yedekler ne durumda", sesli=True)
        await self.bekle_kosul(lambda: len(panel.OTURUM.sira) == 1)
        await self.yolla(s, t="kullanici", metin="yedekler ne durumda", sesli=True)
        await self.bekle_kosul(lambda: len(panel.OTURUM.sira) == 2)
        await self.sessiz(s, "masa_cift")


class Devir(KaynakTemel):
    async def sensei_cagir(self, kimlik):
        await panel.OTURUM.isle({"type": "assistant", "message": {"content": [
            {"type": "tool_use", "id": kimlik, "name": "Agent", "input": {"subagent_type": "sensei", "prompt": "x"}}]}})

    def kesmeler(self):
        return [y for y in self.surec.stdin.yazilan if y.get("type") == "control_request"
                and (y.get("request") or {}).get("subtype") == "interrupt"]

    async def test_dorduncu_devirde_tur_kesilir(self):
        await panel.OTURUM.gonder({"metin": "SENSEI'yle birlikte çöz", "sesli": True, "ekler": [], "ws": self.konsol})
        for i in range(3):
            await self.sensei_cagir("ag%d" % i)
        await asyncio.sleep(0.05)
        self.assertEqual(self.kesmeler(), [], "üç devir serbest")
        await self.sensei_cagir("ag3")
        await self.bekle_kosul(lambda: self.kesmeler())
        metin = masa.PANEL_SOZLERI["devir_siniri"]
        await self.bekle_kosul(lambda: {"t": "ara_soz", "metin": metin} in self.konsol.olaylar)
        await self.bitir()
        self.assertIn(panel.sese_metni(metin), [t for _, t in self.http.istekler], "sesli turda cümle seslendirilir")
        self.assertTrue(self.toplayici.var("SENSEI devir sınırı aşıldı", "4 > 3"))
        await panel.OTURUM.gonder({"metin": "yeni iş", "sesli": False, "ekler": [], "ws": self.konsol})
        await self.sensei_cagir("ag9")
        await asyncio.sleep(0.05)
        self.assertEqual(len(self.kesmeler()), 1, "sayaç tur başına")

    async def test_ayar_ve_alt_ajanin_icindeki_cagri(self):
        self.ayar["MAESTRO_SENSEI_DEVIR"] = "1"
        await panel.OTURUM.gonder({"metin": "x", "sesli": False, "ekler": [], "ws": self.konsol})
        await self.sensei_cagir("ag1")
        await panel.OTURUM.isle({"type": "assistant", "parent_tool_use_id": "ag1", "message": {"content": [
            {"type": "tool_use", "id": "ic1", "name": "Agent", "input": {"subagent_type": "sensei", "prompt": "y"}}]}})
        await asyncio.sleep(0.05)
        self.assertEqual(self.kesmeler(), [], "alt ajanın kendi çağrısı devir sayılmaz")
        await self.sensei_cagir("ag2")
        await self.bekle_kosul(lambda: self.kesmeler())


class KapanisTuru(KaynakTemel):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        panel.OTURUM.soz_sayisi = 0
        panel.OTURUM.kapanis_suruyor = False

    def istemler(self):
        return [y["message"]["content"] for y in self.surec.stdin.yazilan if y.get("type") == "user"
                and str(y["message"]["content"]).startswith(panel.KAPANIS_ISARETI)]

    async def test_soz_yoksa_atlanir_ve_sifirla_kapatir(self):
        await panel.OTURUM.sifirla()
        self.assertEqual(self.istemler(), [])
        self.assertTrue(self.toplayici.var("hafıza kapanış turu atlandı", "sifirla", "kullanıcı sözü yok"))
        self.assertIn({"t": "sifirlandi"}, self.konsol.olaylar)
        self.assertIsNone(panel.OTURUM.p, "oturum kapandı")

    async def test_kayit_sayilir_izin_reddedilir_hic_yayin_yok(self):
        await panel.OTURUM.gonder({"metin": "Büşra'nın doğum günü 14 Nisan", "sesli": True, "ekler": [], "ws": self.konsol})
        await self.bitir()
        self.konsol.olaylar.clear()
        self.bildirimler.clear()
        g = asyncio.create_task(panel.OTURUM.hafiza_kapanis("sifirla"))
        await self.bekle_kosul(lambda: self.istemler())
        self.assertTrue(panel.OTURUM.mesgul)
        await panel.OTURUM.isle({"type": "stream_event", "event": {"type": "content_block_delta", "delta": {"type": "text_delta", "text": "tamam"}}})
        await panel.OTURUM.isle({"type": "assistant", "message": {"content": [
            {"type": "tool_use", "id": "h1", "name": "Bash", "input": {"command": "maestro-hafiza ara \"Büşra doğum günü\""}},
            {"type": "tool_use", "id": "h2", "name": "Bash", "input": {"command": "maestro-hafiza ekle --baslik \"Büşra doğum günü\" --tur kisi --metin x"}},
            {"type": "tool_use", "id": "h3", "name": "Bash", "input": {"command": "maestro-hafiza guncelle 20261130-a-1 --metin y"}}]}})
        await panel.OTURUM.isle({"type": "user", "message": {"content": [
            {"type": "tool_result", "tool_use_id": "h1", "content": "kayıt bulunamadı"},
            {"type": "tool_result", "tool_use_id": "h2", "content": "kaydedildi: 20261201-busra-dogum-gunu-ab12cd"},
            {"type": "tool_result", "tool_use_id": "h3", "content": [{"type": "text", "text": "güncellendi: 20261130-a-1"}]}]}})
        await panel.OTURUM.isle({"type": "control_request", "request_id": "k1",
                                 "request": {"subtype": "can_use_tool", "tool_name": "Bash", "input": {"command": "sudo reboot"}}})
        self.assertEqual(panel.OTURUM.bekleyen, {}, "kart açılmaz")
        self.assertIn(("k1", "deny"), self.yanitlar())
        await panel.OTURUM.isle({"type": "result", "is_error": False})
        s = await asyncio.wait_for(g, 2)
        self.assertEqual((s["eklendi"], s["guncellendi"], s["red"], s["arac"], s["durum"]), (1, 1, 1, 3, "tamam"))
        self.assertEqual(self.konsol.olaylar, [], "konsola hiçbir şey yayınlanmaz")
        self.assertEqual(self.konsol.ikili, [], "ses yok")
        await asyncio.sleep(0.05)
        self.assertEqual(self.bildirimler, [], "bildirim yok")
        self.assertTrue(panel.OTURUM.mesgul, "kapat'a dek meşgul (kuyruktaki söz bu sürece yazılmaz)")
        self.assertTrue(self.toplayici.var("hafıza kapanış turu (sifirla): 1 kayıt eklendi, 1 güncellendi", "1 izin reddedildi"))
        istem = self.istemler()[0]
        for parca in ("maestro-hafiza", "--durum", "--dogrulama", "Gizli değer", "Patrona hiçbir şey söyleme"):
            self.assertIn(parca, istem)

    async def test_zaman_asimi_kapanisi_engellemez(self):
        panel.OTURUM.soz_sayisi = 1
        panel.OTURUM.kapanis_ayari = lambda: (True, 0.2)
        self.addCleanup(delattr, panel.OTURUM, "kapanis_ayari")
        await panel.OTURUM.sifirla()
        self.assertTrue(self.toplayici.var("hafıza kapanış turu (sifirla)", "zaman_asimi"))
        self.assertIsNone(panel.OTURUM.p)
        self.assertFalse(panel.OTURUM.mesgul)
        self.assertFalse(panel.OTURUM.kapanis_suruyor)

    async def test_ayar_kapali(self):
        panel.OTURUM.soz_sayisi = 1
        self.ayar["MAESTRO_HAFIZA_KAPANIS"] = "0"
        self.assertIsNone(await panel.OTURUM.hafiza_kapanis("bosta"))
        self.assertEqual(self.istemler(), [])

    async def test_sifirla_sonucu_soluk_satir(self):
        panel.OTURUM.soz_sayisi = 2
        g = asyncio.create_task(panel.OTURUM.sifirla())
        await self.bekle_kosul(lambda: self.istemler())
        await panel.OTURUM.isle({"type": "assistant", "message": {"content": [
            {"type": "tool_use", "id": "h2", "name": "Bash", "input": {"command": "maestro-hafiza ekle --baslik a --metin b"}}]}})
        await panel.OTURUM.isle({"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "h2", "content": "kaydedildi: x"}]}})
        await panel.OTURUM.isle({"type": "result", "is_error": False})
        await asyncio.wait_for(g, 2)
        turler = [o.get("t") for o in self.konsol.olaylar]
        self.assertEqual(turler[-2:], ["sifirlandi", "sistem_mesaj"])
        self.assertEqual(self.konsol.olaylar[-1]["metin"], "hafıza güncellendi: 1 kayıt")

    async def test_konsoldan_sifirla_mesgulken_yok_sayilir(self):
        panel.OTURUM.soz_sayisi = 1
        panel.OTURUM.kapanis_ayari = lambda: (True, 0.3)
        self.addCleanup(delattr, panel.OTURUM, "kapanis_ayari")
        g = asyncio.create_task(panel.OTURUM.hafiza_kapanis("sifirla"))
        await self.bekle_kosul(lambda: panel.OTURUM.kapanis_suruyor)
        self.assertIsNone(await panel.OTURUM.hafiza_kapanis("sifirla"), "ikinci kapanış turu başlamaz")
        await g
        self.assertEqual(len(self.istemler()), 1)


if __name__ == "__main__":
    unittest.main()
