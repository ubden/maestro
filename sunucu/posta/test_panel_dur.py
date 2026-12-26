# -*- coding: utf-8 -*-
"""Konsolda "Durdur" ve sıradaki sözü iptal (2026-12-14; sunucu/pi/panel/panel.py Oturum.durdur, Oturum.sira_iptal, ws_konsol,
masa_ileti; ekart.Depo.soz_iptal), gerçek uygulama (uygulama()) ve aiohttp sınama istemcisiyle:
- görünür turda `dur`: stdin'e TEK interrupt, ses kesme, bekleyen izin kartı "iptal" (deny; kilit yok), sıradaki konsol / masa / kart
  sözleri iptal ve Claude'a hiç gitmez, Slack işi kalır; tur bitince "Durduruldu." + `bitti` (hata değil), bildirim yok
- ikinci `dur` etkisiz ("zaten"); boşta, hızlı yolda, sessiz ve iç turda "bos"; televizyondan yok sayılır; masadan kabul
- söz Claude'a yazılmadan gelen `dur`: interrupt yok, söz gitmez, tur kapanır; Claude kapatmazsa süreç kapanır, oturum sürdürülür
- durdurmadan sonraki söz çalışır ve bir kez DUR_NOTU taşır; MCP yardımcı süreci sonlanır
- `sira_iptal`: söz gitmez, sayaç ve /saglik düşer, bütün konsollara yayın; başlamış söz için "gec"; Slack sözü eşleşmez; kuyruk
  sınırı iptal edileni saymaz; kart sözü iptal edilince kart `iptal` olur
Claude süreci, ElevenLabs ve bildirim taklit edilir.

Çalıştırma:  python -m unittest test_panel_dur -v   (sunucu/posta içinde)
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
import ekart  # noqa: E402
import masa  # noqa: E402
import panel  # noqa: E402
from test_panel_ekart import EkartTemel, SahteAcilis, secim  # noqa: E402

TV = "aj_7e1e7e1e7e1e"


class DurTemel(EkartTemel):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        o = panel.OTURUM
        o.dur_notu, o.gonderilen = False, None
        self.addCleanup(setattr, o, "dur_notu", False)
        self.addCleanup(setattr, o, "gonderilen", None)
        self.kesmeler = []
        eski_kes = panel.kapi_kes

        async def kapi_kes(haric, neden, bildir=True):
            self.kesmeler.append((haric, neden, bildir))
            return await eski_kes(haric, neden, bildir)
        self.yama("kapi_kes", kapi_kes)

    def interruptlar(self):
        return [y for y in self.surec.stdin.yazilan if y.get("type") == "control_request" and y["request"].get("subtype") == "interrupt"]

    def konsol_sozu(self, metin, cid):
        return dict(self.soz(metin), cid=cid)

    def slack_sozu(self, metin="Slack'ten iş"):
        f = asyncio.get_running_loop().create_future()
        return {"metin": metin, "veri": "", "sesli": False, "tts_model": None, "ekler": [], "ws": None, "hizli_yok": True,
                "slack": {"kanal": "D0123", "ts": "1.2"}, "gelecek": f}

    async def sonuc(self, hata=True):
        """Claude'un interrupt'tan sonra yazdığı sonuç (gerçekte error_during_execution)."""
        await panel.OTURUM.isle({"type": "result", "is_error": hata, "subtype": "error_during_execution" if hata else "success"})

    async def calistir_bosalt(self):
        """calistir kuyruğu boşaltana dek çalışır (iptal edileni atlar, kalanı gonder'e verir); sonra durdurulur."""
        g = asyncio.create_task(panel.OTURUM.calistir())
        try:
            await self.bekle_kosul(lambda: panel.OTURUM.kuyruk.empty() and not panel.OTURUM.sira)
            await asyncio.sleep(0.05)
        finally:
            g.cancel()
            await asyncio.gather(g, return_exceptions=True)

    async def konsol_ac(self):
        self.gelen, self.ikili = [], []
        ws = await self.c.ws_connect("/ws")
        self.addAsyncCleanup(ws.close)
        await self.al(ws, "ekart_liste")
        return ws


class Durdur(DurTemel):
    async def test_gorunur_turda_tek_interrupt_ses_kuyruk_ve_durduruldu(self):
        o = panel.OTURUM
        await self.sesli_tur("uzun bir iş yap")
        await self.metin("Başlıyorum. ")
        konsol = o.sira_ekle(self.konsol_sozu("sonraki iş", "aaaa1111"))
        masa_ws = object()
        o.sira_ekle({"metin": "masadan iş", "sesli": False, "ekler": [], "ws": masa_ws, "masa": "aj_0123456789ab"})
        slack = self.slack_sozu()
        o.sira_ekle(slack)
        self.assertEqual((konsol, o.kuyrukta()), (1, 3))
        self.assertEqual(await o.durdur(), "durduruluyor")
        self.assertEqual(len(self.interruptlar()), 1, "stdin'e tek interrupt")
        self.assertTrue(o.kesildi)
        self.assertEqual(self.kesmeler, [(None, "dur", False)], "çalan her uçta ses kesilir")
        self.assertEqual([m["metin"] for m in o.sira], ["Slack'ten iş"], "yalnız Slack işi sırada kalır")
        self.assertEqual(o.kuyrukta(), 1, "iptal edilen sınırda sayılmaz")
        self.assertEqual(panel.saglik_ozeti()["kuyruk"], 1)
        self.assertEqual([(x["cid"], x["durum"], x["neden"]) for x in self.yayin("sira_iptal")], [("aaaa1111", "iptal", "dur")])
        # ikinci dur: etkisiz
        self.assertEqual(await o.durdur(), "zaten")
        self.assertEqual(len(self.interruptlar()), 1, "ikinci interrupt yazılmaz")
        # Claude turu kapatır: "Durduruldu." + bitti (hata değil), bildirim yok, ölçüm
        await self.sonuc(hata=True)
        sira = [x["t"] for x in self.konsol.olaylar if x.get("t") in ("sistem_mesaj", "bitti")]
        self.assertEqual(sira[-2:], ["sistem_mesaj", "bitti"])
        self.assertEqual([x["metin"] for x in self.yayin("sistem_mesaj")], ["Durduruldu."])
        self.assertFalse(self.yayin("bitti")[-1]["hata"])
        self.assertNotIn("yanit", [b["etiket"] for b in self.bildirimler])
        s = self.turlar()[-1]
        self.assertEqual((s["iptal"], s["hata"], s["kod"]), ("durduruldu", False, None))
        self.assertTrue(o.bos.is_set())
        # calistir: iptal edilen sözler Claude'a hiç gitmez, Slack işi çalışır ve DUR_NOTU'nu taşır
        n = len(self.icerik())
        await self.calistir_bosalt()
        yeni = self.icerik()[n:]
        self.assertEqual(len(yeni), 1, yeni)
        self.assertIn("Slack'ten iş", yeni[0])
        self.assertIn(panel.DUR_NOTU, yeni[0])
        self.assertFalse(any("sonraki iş" in x or "masadan iş" in x for x in self.icerik()))

    async def test_bekleyen_izin_karti_iptal_kilit_yok_sonraki_soz_calisir(self):
        o = panel.OTURUM
        await self.tur("dosyaları temizle")
        await self.arac("tu1", "Bash", "rm -rf /tmp/deneme")
        kayit = await self.izin("r1")
        self.assertIsNotNone(kayit)
        self.assertEqual(await o.durdur(), "durduruluyor")
        self.assertEqual(o.bekleyen, {}, "kart asılı kalmaz")
        self.assertEqual(self.yanitlar(), [("r1", "deny")])
        cevap = [y for y in self.surec.stdin.yazilan if y.get("type") == "control_response"][-1]["response"]["response"]
        self.assertIn("durdurdu", cevap["message"])
        self.assertEqual([(x["id"], x["karar"], x["kaynak"]) for x in self.yayin("onay_sonuc")], [("r1", "iptal", "dur")])
        sira = [y.get("type") for y in self.surec.stdin.yazilan if y.get("type") in ("control_request", "control_response")]
        self.assertEqual(sira, ["control_request", "control_response"], "önce interrupt, sonra izin kartının yanıtı")
        await self.sonuc()
        self.assertFalse(o.mesgul)
        # durdurmadan sonraki söz çalışır (yarıda kalan araç / izin oturumu kilitlemez) ve notu BİR KEZ taşır
        await self.tur("şimdi başka bir şey")
        self.assertTrue(self.icerik()[-1].startswith("şimdi başka bir şey"))
        self.assertIn(panel.DUR_NOTU, self.icerik()[-1])
        await self.bitir()
        await self.tur("bir sonraki")
        self.assertNotIn(panel.DUR_NOTU, self.icerik()[-1])
        await self.bitir()

    async def test_bos_hizli_yol_sessiz_ve_ic_turda_etkisiz(self):
        o = panel.OTURUM
        await o.gonder({"metin": "beceri revize", "sesli": False, "ekler": [], "ws": None, "beceri": True, "hizli_yok": True})
        self.assertEqual(await o.durdur(), "bos", "iç tur (beceri)")
        await self.bitir()
        o.sira_ekle(self.konsol_sozu("sırada", "bbbb2222"))
        self.assertEqual(await o.durdur(), "bos", "boşta")
        o.mesgul = True                                    # hızlı yol: mesgul ama tur (self.t) açılmaz
        self.assertEqual(await o.durdur(), "bos", "hızlı yol")
        o.mesgul = False
        o.t = {"t0": 0, "sessiz": True}                    # oturum kapanış turu
        self.assertEqual(await o.durdur(), "bos", "sessiz tur")
        o.t = None
        o.gonderilen = {"metin": "[Rutin · Sabah] özet", "rutin": True}
        self.assertEqual(await o.durdur(), "bos", "rutin sözü")
        o.gonderilen = None
        self.assertEqual(self.interruptlar(), [])
        self.assertEqual([m["metin"] for m in o.sira if not m.get("dus")], ["sırada"], "etkisiz dur sırayı iptal etmez")
        self.assertEqual(self.yayin("sira_iptal"), [])

    async def test_soz_claudea_yazilmadan_dur_soz_gitmez(self):
        o = panel.OTURUM
        m = self.kuyruktan(self.soz("belgeli iş"))
        m["baglam"] = asyncio.get_running_loop().create_future()   # "@" / belge çözümü sürüyor: söz henüz yazılmadı
        g = asyncio.create_task(o.gonder(m))
        await self.bekle_kosul(lambda: o.t is not None)
        self.assertEqual(await o.durdur(), "durduruluyor")
        self.assertEqual(self.interruptlar(), [], "yazılmamış söze interrupt gitmez")
        m["baglam"].set_result({})
        await g
        self.assertFalse(any("belgeli iş" in x for x in self.icerik()), "söz Claude'a gitmedi")
        self.assertEqual([x["metin"] for x in self.yayin("sistem_mesaj")], ["Durduruldu."])
        self.assertFalse(self.yayin("bitti")[-1]["hata"])
        self.assertEqual((o.t, o.mesgul, o.bos.is_set(), o.dur_notu), (None, False, True, False))
        self.assertEqual(self.turlar()[-1]["iptal"], "durduruldu")

    async def test_tur_acilmadan_gelen_dur(self):
        o = panel.OTURUM
        m = self.kuyruktan(self.soz("süreç açılırken"))
        o.gonderilen = m                                   # calistir sözü gonder'e verdi; tur henüz açılmadı
        self.assertEqual(await o.durdur(), "durduruluyor")
        self.assertEqual(await o.durdur(), "zaten")
        await o.gonder(m)
        self.assertFalse(any("süreç açılırken" in x for x in self.icerik()))
        self.assertEqual(self.interruptlar(), [])
        self.assertEqual([x["metin"] for x in self.yayin("sistem_mesaj")], ["Durduruldu."])
        self.assertFalse(o.mesgul)

    async def test_claude_kapatmazsa_surec_kapanir_oturum_surdurulur(self):
        o = panel.OTURUM
        self.yama("DUR_BEKLE_SN", 0.05)
        await self.tur("takılan iş")
        o.oturum_kimligi = "oturum-1"
        self.assertEqual(await o.durdur(), "durduruluyor")
        await self.bekle_kosul(lambda: o.t is None)
        await self.bekle_kosul(lambda: bool(self.yayin("bitti")))
        self.assertEqual((o.p, o.devam, o.mesgul), (None, "oturum-1", False))
        self.assertTrue(self.surec.stdin.kapali)
        self.assertEqual([x["metin"] for x in self.yayin("sistem_mesaj")], ["Durduruldu."])
        o.devam = None

    async def test_slack_turu_durdurulunca_yanit_durduruldu(self):
        o = panel.OTURUM
        m = self.kuyruktan(self.slack_sozu("uzun Slack işi"))
        await o.gonder(m)
        self.assertEqual(await o.durdur(), "durduruluyor")
        await self.sonuc()
        r = m["gelecek"].result()
        self.assertEqual((r["hata"], r["metin"].endswith("Durduruldu.")), (False, True))

    async def test_mcp_yardimci_oturumu_sonlanir(self):
        class Surec:
            returncode = None
            sonlandi = False

            def terminate(self):
                self.sonlandi = True
        s = Surec()
        panel.MCP_SUREC.update(p=s, dur=False)
        self.addCleanup(panel.MCP_SUREC.update, p=None, dur=False)
        await self.tur("takvime bak")
        self.assertEqual(await panel.OTURUM.durdur(), "durduruluyor")
        self.assertTrue(s.sonlandi, "yardımcı süreç SIGTERM ile sonlanır (yetim kalmaz)")
        self.assertTrue(panel.MCP_SUREC["dur"])
        panel.MCP_SUREC.update(p=None)
        self.assertFalse(panel.mcp_durdur(), "süreç yoksa sessiz")


class YavasWS:
    """Yayını askıya alan yavaş konsol sekmesi: her iletide döngüye söz verir (araya başka iş girebilsin)."""

    def __init__(self):
        self.olaylar, self.closed, self.gorunur = [], False, True

    async def send_str(self, s):
        self.olaylar.append(json.loads(s))
        await asyncio.sleep(0.01)


class GozdenGecirme(DurTemel):
    """Gözden geçirmenin şartları (2026-12-14): Durdur güvenliğinin sırası, durdurulan turda yeni izin, söz gitmeden durdurulunca kartlar."""

    def sahte_acilis(self):
        surecler = []

        async def sahte_exec(*argv, **kw):
            surecler.append(SahteAcilis(argv))
            return surecler[-1]
        eski = asyncio.create_subprocess_exec
        asyncio.create_subprocess_exec = sahte_exec
        self.addCleanup(setattr, asyncio, "create_subprocess_exec", eski)
        self.addCleanup(lambda: panel.OTURUM.okuyucu.cancel() if panel.OTURUM.okuyucu else None)
        return surecler

    async def test_claude_kapatmazsa_kuyruk_ancak_devam_ve_bitti_sonra_serbest(self):
        """Şart 1: yavaş istemcide kuyruktaki söz araya girip --resume'suz taze oturum açmamalı; dur yolu yeni turu boşa çıkarmamalı."""
        o = panel.OTURUM
        surecler = self.sahte_acilis()
        self.yama("DUR_BEKLE_SN", 0.05)
        await o.gonder(self.soz("takılan iş"))
        o.oturum_kimligi = "oturum-1"
        o.orkestra["tu-ajan"] = {"tur": "kesif", "ozet": "x", "bas": time.time(), "arkaplan": False}   # kapat() yayın bekler
        self.addCleanup(o.orkestra.clear)
        yavas = YavasWS()
        o.baglantilar.add(yavas)
        kayit, konsol = [], self.konsol

        class KayitliOlay(asyncio.Event):
            def set(ic):
                kayit.append((o.devam, sum(1 for x in konsol.olaylar if x.get("t") == "bitti"), o.t))
                super().set()
        eski_bos = o.bos
        o.bos = KayitliOlay()
        self.addCleanup(setattr, o, "bos", eski_bos)
        g = asyncio.create_task(o.calistir())
        try:
            self.assertEqual(await o.durdur(), "durduruluyor")
            o.sira_ekle(self.soz("sıradaki iş"))        # patron Durdur'dan sonra, Claude kapatmayı beklerken yeni söz yazdı
            await self.bekle_kosul(lambda: surecler and surecler[-1].stdin.yazilan)
            self.assertEqual(kayit[0][:2], ("oturum-1", 1), "kuyruk serbest kaldığında sürdürülecek oturum yazılmış ve bitti yayınlanmış")
            self.assertIsNone(kayit[0][2])
            argv = surecler[-1].argv
            self.assertIn("--resume", argv)
            self.assertEqual(argv[argv.index("--resume") + 1], "oturum-1", "taze oturum açılmadı: bağlam ve kartlar korunur")
            self.assertIn("sıradaki iş", surecler[-1].stdin.yazilan[-1]["message"]["content"])
            await asyncio.sleep(0.15)                 # yavaş yayınlar biter; dur yolu artık hiçbir şeyi serbest bırakmaz
            self.assertTrue(o.mesgul, "yeni tur boşa çıkarılmadı")
            self.assertIsNotNone(o.t)
            self.assertEqual([x["metin"] for x in self.yayin("sistem_mesaj")], ["Durduruldu."])
        finally:
            g.cancel()
            await asyncio.gather(g, return_exceptions=True)

    async def test_durdurulan_turda_yeni_izin_istegi_reddedilir(self):
        o = panel.OTURUM
        await self.tur("dosyaları temizle")
        self.assertEqual(await o.durdur(), "durduruluyor")
        o.oto_bitis = panel.oto_saati() + 300                 # otomatik onay açık olsa da geçmez
        self.addCleanup(setattr, o, "oto_bitis", 0)
        await self.izin("r2", komut="ls /tmp")
        self.assertEqual(self.yanitlar(), [("r2", "deny")])
        self.assertEqual(o.bekleyen, {})
        self.assertFalse([x for x in self.yayin("onay") if x.get("id") == "r2"], "kart çıkmaz")

    async def test_soz_gitmeden_durdurulunca_karttan_gecen_kartlar_acik_kalir(self):
        o = panel.OTURUM
        await self.ac()                                  # K-1 açık (yardımcı turda)
        m = self.kuyruktan(self.soz("başka bir iş"))
        m["baglam"] = asyncio.get_running_loop().create_future()
        g = asyncio.create_task(o.gonder(m))
        await self.bekle_kosul(lambda: o.t is not None)
        self.assertEqual(panel.EKART.al("K-1")["durum"], "gecti", "sahibin sözü kartı geçirdi")
        self.assertEqual(await o.durdur(), "durduruluyor")
        m["baglam"].set_result({})
        await g
        self.assertEqual(panel.EKART.al("K-1")["durum"], "acik", "söz gitmedi: kart açık kalır")
        self.assertEqual(self.guncellemeler()[-1]["durum"], "acik")
        self.assertFalse(any("başka bir iş" in x for x in self.icerik()))

    def test_depo_geri_ac_yalniz_gecmis_ve_suresi_dolmamis(self):
        saat = [1000.0]
        d = ekart.Depo(saat=lambda: saat[0])
        k1, _ = d.ekle("oneri", {"cipler": ["A"], "bag": None}, sure=60)
        k2, _ = d.ekle("oneri", {"cipler": ["B"], "bag": None}, sure=600)
        gecen = d.gecir(1001.0)
        self.assertEqual([k["durum"] for k in gecen], ["gecti", "gecti"])
        saat[0] = 1100.0                                 # K-1'in süresi doldu
        self.assertEqual([k["id"] for k in d.geri_ac(gecen)], ["K-2"])
        self.assertEqual((d.al("K-1")["durum"], d.al("K-2")["durum"]), ("gecti", "acik"))
        self.assertEqual(d.geri_ac(gecen), [], "bir kez")


class Baglantilar(DurTemel):
    async def test_konsoldan_dur_ve_alanlar_yok_sayilir(self):
        ws = await self.konsol_ac()
        await self.yolla(ws, t="dur", hepsi=True, cid="cccc3333")
        self.assertEqual((await self.al(ws, "dur"))["durum"], "bos")
        await self.tur("iş")
        await self.yolla(ws, t="dur")
        self.assertEqual((await self.al(ws, "dur"))["durum"], "durduruluyor")
        await self.yolla(ws, t="dur")
        self.assertEqual((await self.al(ws, "dur"))["durum"], "zaten")
        self.assertEqual(len(self.interruptlar()), 1)

    async def test_televizyondan_dur_yok_sayilir_masadan_kabul(self):
        await self.tur("iş")
        for sorgu in ("?tv=1", "?tv=1&dinleme=1"):
            self.gelen, self.ikili = [], []
            ws = await self.c.ws_connect("/ws" + sorgu, headers=self.masa_basligi(**{"X-Maestro-Masa": TV}))
            self.addAsyncCleanup(ws.close)
            await self.al(ws, "masa_durum")
            await self.yolla(ws, t="dur")
            await self.sessiz(ws, "dur")
            self.assertEqual(self.interruptlar(), [], sorgu)
            self.assertFalse(panel.OTURUM.t.get("durduruldu"), sorgu)
        self.assertTrue(self.toplayici.var("televizyon iletisi yok sayıldı", "dur"))
        ws, _ = await self.masa_baglan()
        await self.yolla(ws, t="dur")
        self.assertEqual((await self.al(ws, "dur"))["durum"], "durduruluyor")
        self.assertEqual(len(self.interruptlar()), 1)
        self.assertIn("dur", masa.GELEN)

    async def test_sirada_yaniti_sira_iptal_iki_konsola_ve_gec(self):
        o = panel.OTURUM
        ws1 = await self.konsol_ac()
        ws2 = await self.konsol_ac()
        await self.yolla(ws1, t="kullanici", metin="birinci", cid="aaaa0001")
        await self.yolla(ws1, t="kullanici", metin="ikinci", cid="aaaa0002")
        s = await self.al(ws1, "sirada")
        self.assertEqual((s["cid"], s["n"]), ("aaaa0002", 1))
        self.assertEqual((o.kuyrukta(), panel.saglik_ozeti()["kuyruk"]), (2, 2))
        await self.yolla(ws2, t="sira_iptal", cid="aaaa0002")       # başka sekmeden gönderilmiş söz de iptal edilir
        for ws in (ws1, ws2):
            x = await self.al(ws, "sira_iptal", cid="aaaa0002")
            self.assertEqual(x["durum"], "iptal")
        self.assertEqual((o.kuyrukta(), panel.saglik_ozeti()["kuyruk"]), (1, 1))
        await self.yolla(ws1, t="sira_iptal", cid="aaaa0002")       # ikinci kez: geç (yalnız çağırana)
        self.assertEqual((await self.al(ws1, "sira_iptal", cid="aaaa0002"))["durum"], "gec")
        await self.sessiz(ws2, "sira_iptal")
        for kotu in ("../x", "A" * 8, "a" * 30, 5):                 # biçimsiz kimlik yok sayılır
            await self.yolla(ws1, t="sira_iptal", cid=kotu)
        await self.sessiz(ws1, "sira_iptal")
        # başlamış söz: geç
        await self.calistir_bosalt()
        self.assertEqual([x for x in self.icerik() if "ikinci" in x], [], "iptal edilen söz Claude'a gitmedi")
        self.assertTrue(any(x.startswith("birinci") for x in self.icerik()))
        self.assertEqual(await o.sira_iptal("aaaa0001"), "gec")

    async def test_slack_ve_ic_sozler_cid_ile_eslesmez(self):
        o = panel.OTURUM
        sl = self.slack_sozu()
        sl.update(cid="slack001", ws=self.konsol)            # kimlik ve bağlantı taşısa bile Slack işi iptal edilemez
        o.sira_ekle(sl)
        o.sira_ekle({"metin": "[Rutin · x] y", "sesli": False, "ekler": [], "ws": self.konsol, "hizli_yok": True, "rutin": True,
                     "cid": "rutin001"})
        for cid in ("slack001", "rutin001", "yok00001"):
            self.assertEqual(await o.sira_iptal(cid), "gec")
        self.assertEqual(len([m for m in o.sira if not m.get("dus")]), 2)
        await o.gonder(self.soz("iş"))                     # kuyruktan geçmeden: sıradaki iki iş yerinde kalır
        self.assertEqual(await o.durdur(), "durduruluyor")
        self.assertEqual(len([m for m in o.sira if not m.get("dus")]), 2, "Durdur da Slack ve rutin işini iptal etmez")

    async def test_kuyruk_siniri_iptal_edileni_saymaz(self):
        o = panel.OTURUM
        ws = await self.konsol_ac()
        o.mesgul = True
        for i in range(3):
            await self.yolla(ws, t="kullanici", metin="iş %d" % i, cid="dddd000%d" % i)
            await self.al(ws, "sirada", cid="dddd000%d" % i)
        await self.yolla(ws, t="kullanici", metin="fazla", cid="dddd0009")
        self.assertEqual((await self.al(ws, "hata", cid="dddd0009"))["metin"], "kuyruk dolu, önceki iş bitsin")
        self.assertEqual(panel.etiketli_soz_engeli(), (429, "kuyruk dolu, önceki iş bitsin"))
        self.assertEqual(await o.sira_iptal("dddd0001"), "iptal")
        self.assertIsNone(panel.etiketli_soz_engeli())
        await self.yolla(ws, t="kullanici", metin="şimdi sığar", cid="dddd0010")
        self.assertEqual((await self.al(ws, "sirada", cid="dddd0010"))["n"], 3, "önünde iki söz + süren tur")
        self.assertEqual(o.kuyrukta(), 3)
        o.mesgul = False


class KartSozu(DurTemel):
    async def test_iptal_edilen_kart_sozu_kart_tutarli_kalir(self):
        o = panel.OTURUM
        await self.tur("seçenekleri sor")
        st, _ = await self.ac(secim())
        self.assertEqual(st, 200)
        st, j = await self.yanitla(s=(2,))
        self.assertEqual((st, j["sirada"]), (200, 1), "tur sürerken kart sözü sıraya girer")
        self.assertEqual(panel.EKART.al("K-1")["durum"], "yanitlandi")
        self.assertEqual(await o.durdur(), "durduruluyor")
        k = panel.EKART.al("K-1")
        self.assertEqual((k["durum"], k["yanit"]["s"]), ("iptal", [2]), "kart sözsüz 'Yanıtlandı' kalmaz; seçim görünür")
        self.assertEqual(self.guncellemeler()[-1]["durum"], "iptal")
        await self.sonuc()
        await self.calistir_bosalt()
        self.assertFalse(any("[kart K-1]" in x for x in self.icerik()), "kart sözü Claude'a gitmedi")
        st, j = await self.yanitla(s=(1,))
        self.assertEqual((st, j.get("durum")), (409, "iptal"), "kart yeniden açılmaz")

    def test_depo_soz_iptal_yalniz_yanitlanmis_karti(self):
        d = ekart.Depo(saat=lambda: 1000.0)
        k, _ = d.ekle("secim", ekart.dogrula(secim())[0]["icerik"])
        self.assertIsNone(d.soz_iptal(k["id"]), "açık kart iptal edilmez")
        d.yanitla(k["id"], k["an"], [1], e=["Sil"])
        self.assertEqual(d.soz_iptal(k["id"])["durum"], "iptal")
        self.assertIsNone(d.soz_iptal(k["id"]), "bir kez")
        self.assertIsNone(d.soz_iptal("K-99"))
        self.assertIn("iptal", ekart.DURUMLAR)


if __name__ == "__main__":
    unittest.main()
