# -*- coding: utf-8 -*-
"""Nöbet kipi (TV ikinci aşama; sunucu/pi/panel/tv_nobet.py, tv_asama2.py, sunucu/posta/slack_nobet.py): saf kurallar (ayar,
kayıt satırları, saklama, Slack yükü: Ubden bildirim biçimi), Slack yardımcısı (sahte taşımayla) ve panelde zincir: televizyon
"açık" demeden nöbet açılmaz, olay ve kareler yalnız açık nöbette ve geçerli olay kimliğiyle, duraklama sahibine bir kez,
kapatınca Slack mesajı güncellenir.

Çalıştırma:  python -m unittest test_tv_nobet -v   (sunucu/posta içinde)
"""
import asyncio
import json
import os
import shutil
import sys
import tempfile
import time
import unittest

BURA = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BURA)
sys.path.insert(0, os.path.join(BURA, "..", "pi", "panel"))
sys.path.insert(0, os.path.join(BURA, "..", "pi", "lib"))

import hizli  # noqa: E402
import panel  # noqa: E402
import slack_nobet  # noqa: E402
import slack_posta  # noqa: E402
import tv_asama2  # noqa: E402
import tv_kamera  # noqa: E402
import tv_nobet  # noqa: E402
import test_ayar as ta  # noqa: E402  (yalit / ayarla: geçici ops.env)
from test_panel_tv_asama2 import JPEG, TV, PanelTvAsama2  # noqa: E402


class Kurallar(unittest.TestCase):
    def test_ayar(self):
        a = tv_nobet.ayar({})
        self.assertEqual((a["duyarlilik"], a["soguma_sn"], a["sakla_gun"], a["arka"], a["slack_goruntu"]), ("orta", 30, 7.0, False, True))
        self.assertEqual(tv_nobet.ayar({"MAESTRO_NOBET_DUYARLILIK": "çok"})["duyarlilik"], "orta")
        self.assertFalse(tv_nobet.ayar({"MAESTRO_NOBET_SLACK_GORUNTU": "0"})["slack_goruntu"])
        self.assertEqual(tv_nobet.ayar({"MAESTRO_NOBET_FPS": "9"})["fps"], 4.0)
        o = tv_nobet.istek_olayi("b" * 24, a)
        self.assertEqual((o["t"], o["kip"], o["arka"]), ("tv_kamera", "nobet", False))

    def test_tv_ikaz(self):
        self.assertTrue(tv_nobet.ayar({})["tv_ikaz"])
        self.assertFalse(tv_nobet.ayar({"MAESTRO_NOBET_TV_IKAZ": "0"})["tv_ikaz"])
        self.assertEqual(tv_nobet.IKAZ, "Nöbet kipi devrede. Ev güvenlik sistemleri aktif.")

    def test_kayit_ve_saklama(self):
        satirlar = [tv_nobet.olay_satiri("oa", 1000.0, 0.1, [1, 2]), tv_nobet.kare_satiri("oa", "oa-1.jpg", 1001),
                    tv_nobet.kare_satiri("oa", "../x.jpg", 1001), tv_nobet.kare_satiri("yok", "yok-1.jpg", 1001), "bozuk",
                    tv_nobet.olay_satiri("ob", 5000.0, 0.2, []), tv_nobet.durum_satiri("kapali", "istek", 6000)]
        l = tv_nobet.kayit_oku(satirlar)
        self.assertEqual([(o["olay"], o["kareler"]) for o in l], [("oa", ["oa-1.jpg"]), ("ob", [])])
        self.assertEqual([o["olay"] for o in tv_nobet.kayit_oku(satirlar, en_eski=2000)], ["ob"])
        self.assertEqual(tv_nobet.kare_adi("oa", 2), "oa-2.jpg")
        with self.assertRaises(ValueError):
            tv_nobet.kare_adi("../a", 1)
        simdi = 100 * 86400
        dosyalar = [("oa-1.jpg", simdi - 8 * 86400), ("ob-1.jpg", simdi - 86400), ("durum.json", 0), ("../x.jpg", 0)]
        self.assertEqual(tv_nobet.silinecekler(dosyalar, simdi, 7), ["oa-1.jpg"])

    def test_cumleler(self):
        self.assertIn(tv_nobet.acildi_cumlesi(), tv_nobet.ACILDI)
        self.assertEqual(tv_nobet.ozet_cumlesi("kapali", []), "Nöbet kipi kapalı; kayıtlı hareket yok.")
        self.assertTrue(tv_nobet.ozet_cumlesi("acik", [], baslangic=time.time()).endswith("hareket olmadı."))
        self.assertIn("2 hareket", tv_nobet.ozet_cumlesi("acik", [{"an": time.time()}, {"an": time.time()}]))
        self.assertEqual(tv_nobet.neden_metni("arka_planda"), "televizyonda başka bir uygulama açıldı")
        # 2026-12-03 gerçek kullanım: "22:33'dan beri" yazıyordu; ek okunuşa göre (tv-nobet.js tvSaatEki ile aynı)
        for s, ek in (("22:33", "'ten"), ("21:04", "'ten"), ("22:08", "'den"), ("22:10", "'dan"), ("10:30", "'dan"),
                      ("12:40", "'tan"), ("12:50", "'den"), ("21:00", "'den"), ("10:00", "'dan"), ("06:00", "'dan")):
            self.assertEqual(tv_nobet.saat_eki(s), ek, s)

    def test_slack_bicimi(self):
        """Bildirim kuralı: username/icon_url yok; üst düzey context (simge + *etiket* · Nöbet); renkli şeritli
        attachments içinde kompakt Block Kit (bölüm + tek satır ayrıntı, alan ızgarası yok); kapanınca üstü çizili, düğme yok."""
        for ad, v in (("SIMGE", "https://www.ornek.com/simge.png"), ("ETIKET", "Ornek Maestro"), ("KONSOL", "https://maestro.ornek.com/")):   # panel ayardan kurar
            self.addCleanup(setattr, tv_nobet, ad, getattr(tv_nobet, ad))
            setattr(tv_nobet, ad, v)
        y = tv_nobet.slack_mesaji("acik", 3, 1000, 2000, "", "orta", 900)
        self.assertNotIn("username", y)
        self.assertNotIn("icon_url", y)
        self.assertEqual(y["blocks"][0]["type"], "context")
        self.assertEqual(y["blocks"][0]["elements"][1]["text"], "*Ornek Maestro* · Nöbet")
        at = y["attachments"][0]
        self.assertEqual(at["color"], tv_nobet.RENK["olay"])
        self.assertEqual([b["type"] for b in at["blocks"]], ["section", "context"])
        self.assertNotIn("fields", at["blocks"][0])
        self.assertIn("🚨 *Salonda hareket*", at["blocks"][0]["text"]["text"])
        self.assertIn("+2 olay", at["blocks"][0]["text"]["text"])
        self.assertEqual(at["blocks"][0]["accessory"]["type"], "button")
        k = tv_nobet.slack_mesaji("kapali", 3, 1000, 2000)
        self.assertIn("~Nöbet kipi~", k["attachments"][0]["blocks"][0]["text"]["text"])
        self.assertNotIn("accessory", k["attachments"][0]["blocks"][0])
        self.assertEqual(tv_nobet.slack_mesaji("duraklatildi", 0, neden="ekran_kapali")["attachments"][0]["color"], tv_nobet.RENK["duraklatildi"])

    def test_hizli_yol(self):
        for soz, islem in (("nöbet kipini aç", "ac"), ("ev güvenliğini başlat", "ac"), ("çıkıyorum, nöbete geç", "ac"),
                           ("nöbeti bırak", "kapat"), ("geldim, nöbeti kapat", "kapat"), ("nöbet kipi açık mı", "durum"),
                           ("nöbet kayıtlarını göster", "olaylar")):
            e = hizli.eslestir(soz)
            self.assertEqual((e["niyet"], e["arg"]["islem"]), ("nobet", islem), soz)
        self.assertTrue(hizli.eslestir("bir şey oldu mu")["arg"].get("baglam"))
        for soz in ("nöbet kipini açma", "nöbet kipini açsam mı", "dün nöbetteydim"):
            e = hizli.eslestir(soz)
            self.assertTrue(e is None or e["niyet"] != "nobet", soz)


class SlackYardimcisi(unittest.TestCase):
    def setUp(self):
        self.cagri = []

        def tasima(url, bas, govde, zaman):
            yontem = url.rsplit("/", 1)[1]
            self.cagri.append((yontem, govde))
            yanit = {"conversations.open": {"ok": True, "channel": {"id": "D0ORNEK0001"}},
                     "chat.postMessage": {"ok": True, "channel": "D0ORNEK0001", "ts": "1764700000.000100"},
                     "chat.update": {"ok": True},
                     "files.getUploadURLExternal": {"ok": True, "upload_url": "https://files.slack.com/upload/v1/abc", "file_id": "F0001"},
                     "files.completeUploadExternal": {"ok": True}}[yontem]
            return 200, json.dumps(yanit).encode()
        slack_posta.yapilandir(tasima)
        self.addCleanup(slack_posta.yapilandir, None)
        ta.yalit(self)
        ta.ayarla(MAESTRO_SLACK_SAHIP="U0ORNEK0001")
        os.environ["SLACK_BOT_TOKEN"] = "xoxb-sinama"
        self.addCleanup(os.environ.pop, "SLACK_BOT_TOKEN", None)

    def test_gonder_guncelle_gorsel(self):
        yuk = tv_nobet.slack_mesaji("acik", 1, 1000, 1000)
        s = slack_nobet.calistir({"yuk": yuk})
        self.assertEqual((s["durum"], s["kanal"], s["ts"]), ("gonderildi", "D0ORNEK0001", "1764700000.000100"))
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        yol = os.path.join(d, "oa-1.jpg")
        with open(yol, "wb") as f:
            f.write(JPEG)
        yuklenen = []
        s = slack_nobet.calistir({"yuk": yuk, "kanal": "D0ORNEK0001", "ts": "1764700000.000100", "gorsel": yol, "yorum": "21:04 · hareket"},
                                 yukle_ham=lambda url, veri: yuklenen.append((url, len(veri))) or 200)
        self.assertEqual((s["durum"], s["gorsel"]), ("guncellendi", "yuklendi"))
        self.assertEqual(yuklenen, [("https://files.slack.com/upload/v1/abc", len(JPEG))])
        tamam = [json.loads(g) for y, g in self.cagri if y == "files.completeUploadExternal"][0]
        self.assertEqual((tamam["channel_id"], tamam["thread_ts"]), ("D0ORNEK0001", "1764700000.000100"), "görsel mesajın iş parçacığına")
        post = [json.loads(g) for y, g in self.cagri if y == "chat.postMessage"][0]
        self.assertNotIn("username", post)
        self.assertNotIn("icon_url", post)


class PanelNobet(PanelTvAsama2):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.dizin_n = tempfile.mkdtemp(prefix="nobet-")
        self.addCleanup(shutil.rmtree, self.dizin_n, ignore_errors=True)
        self.ayar["MAESTRO_NOBET_DIZIN"] = self.dizin_n
        self.ayar["MAESTRO_NOBET_SENSEI"] = "0"
        eski = dict(tv_asama2.NOBET)
        self.addCleanup(lambda: (tv_asama2.NOBET.clear(), tv_asama2.NOBET.update(eski)))
        tv_asama2.NOBET.update(durum="kapali", baslangic=None, olay=0, ilk_an=None, son_an=None, neden="", slack={},
                               bildirim_an=0.0, durdu_bildirildi=False, kamera_yok_an=None, bekleyen=None, temizlik_an=0.0)
        self.slack = []

        async def slack(girdi):
            self.slack.append(girdi)
            return 0, {"tamam": True, "kanal": "D0ORNEK0001", "ts": "1764700000.000100", "gorsel": "yuklendi" if girdi.get("gorsel") else None}, ""
        eski_s = tv_asama2.slack_calistir
        tv_asama2.slack_calistir = slack
        self.addCleanup(setattr, tv_asama2, "slack_calistir", eski_s)
        self.bildirimler = []

        async def bildir(baslik, metin, *a, **k):
            self.bildirimler.append((baslik, metin))
            return 1
        self.yama("bildir", bildir)

    async def test_televizyon_acik_demeden_acilmaz(self):
        await self.baglan("?tv=1&sayfa=1")
        kws = await self.baglan("?tv=1&kamera=1")
        is_ = asyncio.ensure_future(tv_asama2.nobet_ac(None))
        await self.al(kws, "tv_kamera", kip="nobet")
        await kws.send_str(json.dumps({"t": "tv_kamera_durum", "durum": "hata", "kip": "nobet", "neden": "kamera_izni_yok"}))
        s = await asyncio.wait_for(is_, 5)
        self.assertFalse(s["tamam"])
        self.assertIn("kamera izni yok", s["cumle"])
        self.assertEqual(tv_asama2.NOBET["durum"], "kapali", "yarım durum kalmaz")
        await self.al(kws, "tv_kamera", kip="kapat", hangi="nobet")
        self.assertIsNone(tv_asama2.KAMERA.kip("nobet"))

    async def test_nobet_zinciri(self):
        sayfa = await self.baglan("?tv=1&sayfa=1")
        kws = await self.baglan("?tv=1&kamera=1")
        is_ = asyncio.ensure_future(tv_asama2.nobet_ac(None))
        istek = await self.al(kws, "tv_kamera", kip="nobet")
        self.assertEqual((istek["duyarlilik"], istek["soguma_sn"], istek["arka"]), ("orta", 30, False))
        await kws.send_str(json.dumps({"t": "tv_kamera_durum", "durum": "acik", "kip": "nobet"}))
        s = await asyncio.wait_for(is_, 5)
        self.assertTrue(s["tamam"])
        self.assertIn(s["cumle"], tv_nobet.ACILDI)
        o = await self.al(sayfa, "tv_nobet")
        self.assertEqual(o["durum"], "acik")
        self.assertTrue(any(x.get("durum") == "acik" for x in self.yayin("tv_nobet_durum")), "konsol rozeti")
        # olay: kimlik geçersizse yok sayılır; geçerli olay kaydedilir, sayfa parlar, telefona ve Slack'e gider
        await kws.send_str(json.dumps({"t": "tv_nobet_olay", "olay": "../x", "an": 1, "skor": 0.1}))
        await kws.send_str(json.dumps({"t": "tv_nobet_olay", "olay": "oa1", "an": 1, "skor": 0.12, "bolgeler": [3, 4]}))
        o = await self.al(sayfa, "tv_nobet", hareket=True)
        self.assertEqual(o["olay"], 1)
        await asyncio.sleep(0.1)
        self.assertEqual(self.bildirimler[0][0], "Nöbet: salonda hareket")
        self.assertTrue(self.slack and "Salonda hareket" in json.dumps(self.slack[-1]["yuk"], ensure_ascii=False))
        b = self.masa_basligi(**{"X-Maestro-Masa": TV, "Content-Type": "image/jpeg"})
        r = await self.c.post("/masa/tv/kamera/%s?olay=yok1&sira=1" % istek["belirtec"], data=JPEG, headers=b)
        self.assertEqual(r.status, 400, "bilinmeyen olay")
        r = await self.c.post("/masa/tv/kamera/%s?olay=oa1&sira=1" % istek["belirtec"], data=JPEG, headers=b)
        self.assertEqual(r.status, 200)
        with open(os.path.join(self.dizin_n, "kareler", "oa1-1.jpg"), "rb") as f:
            self.assertEqual(f.read(), JPEG)
        await asyncio.sleep(0.1)
        self.assertTrue(any(g.get("gorsel", "").endswith("oa1-1.jpg") for g in self.slack), "ilk kare Slack iş parçacığına")
        for sira in (2, 3):
            r = await self.c.post("/masa/tv/kamera/%s?olay=oa1&sira=%d" % (istek["belirtec"], sira), data=JPEG, headers=b)
            self.assertEqual(r.status, 200)
        r = await self.c.post("/masa/tv/kamera/%s?olay=oa1&sira=3" % istek["belirtec"], data=JPEG, headers=b)
        self.assertEqual(r.status, 400, "olay başına en çok 3 kare")
        olaylar = tv_asama2.nobet_olaylari()
        self.assertEqual([(x["olay"], len(x["kareler"])) for x in olaylar], [("oa1", 3)])
        # konsoldaki kare: yalnız sahibin doğrulanmış isteği
        r = await self.c.post("/api/tv/nobet/kare", json={"ad": "oa1-1.jpg"}, headers=self.tarayici())
        self.assertEqual((r.status, await r.read()), (200, JPEG))
        r = await self.c.post("/api/tv/nobet/kare", json={"ad": "oa1-1.jpg"}, headers=self.tarayici(**{"Cf-Access-Jwt-Assertion": None}))
        self.assertEqual(r.status, 403)
        r = await self.c.post("/api/tv/nobet/kare", json={"ad": "../durum.json"}, headers=self.tarayici())
        self.assertEqual(r.status, 404)
        # duraklama bir kez bildirilir; sürünce not
        n0 = len(self.bildirimler)
        for _ in range(2):
            await kws.send_str(json.dumps({"t": "tv_kamera_durum", "durum": "duraklatildi", "kip": "nobet", "neden": "arka_planda"}))
        await asyncio.sleep(0.15)
        self.assertEqual(tv_asama2.NOBET["durum"], "duraklatildi")
        self.assertEqual([b for b in self.bildirimler[n0:] if b[0] == "Nöbet kipi durdu"], [("Nöbet kipi durdu", tv_nobet.DURDU % "televizyonda başka bir uygulama açıldı")])
        await kws.send_str(json.dumps({"t": "tv_kamera_durum", "durum": "acik", "kip": "nobet", "neden": "surdu"}))
        await asyncio.sleep(0.1)
        self.assertEqual(tv_asama2.NOBET["durum"], "acik")
        # kapat: kapanış bildirimi her zaman gider, bir kez
        n0 = len(self.bildirimler)
        s = await tv_asama2.nobet_kapat()
        await tv_asama2.nobet_kapat()
        await asyncio.sleep(0.1)
        self.assertEqual(self.bildirimler[n0:], [("Nöbet kipi kapandı", "İstek üzerine kapatıldı.")])
        self.assertEqual(s["cumle"], tv_nobet.KAPANDI_OLAYLI % 1)
        await self.al(kws, "tv_kamera", kip="kapat", hangi="nobet")
        await self.al(sayfa, "tv_nobet", durum="kapali")
        await asyncio.sleep(0.1)
        self.assertIn("~Nöbet kipi~", json.dumps(self.slack[-1]["yuk"], ensure_ascii=False), "aynı mesaj kapandı diye güncellenir")
        self.assertEqual(self.slack[-1].get("ts"), "1764700000.000100")
        r = await self.c.post("/masa/tv/kamera/%s?olay=oa1&sira=1" % istek["belirtec"], data=JPEG, headers=b)
        self.assertEqual(r.status, 404, "kapanan nöbetin karesi kabul edilmez")

    async def test_kamera_baglantisi_gelince_surer(self):
        tv_asama2.NOBET.update(durum="duraklatildi", neden="panel", baslangic=time.time() - 60)
        await self.baglan("?tv=1&sayfa=1", bekle="tv_nobet")
        kws = await self.baglan("?tv=1&kamera=1", bekle="tv_kamera")
        self.assertTrue(any(o.get("t") == "tv_kamera" and o.get("kip") == "nobet" for o in self.gelen), "nöbet isteği yeniden gider")


if __name__ == "__main__":
    unittest.main()
