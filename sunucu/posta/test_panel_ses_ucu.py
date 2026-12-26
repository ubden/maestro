# -*- coding: utf-8 -*-
"""Tek etkin ses ucu, mikrofon kapısı, televizyona geçiş ve gösterimler televizyonda (2026-12-02; sunucu/pi/panel/panel.py,
ses_ucu.py, tv_kipi.py, hizli.py, lib/rutin.py). Sahibinin geri bildirimi: televizyon konuşurken konsolun mikrofonu onu duyup
yeni tur başlatıyordu (döngü); "televizyona geç" denince televizyon açılıp Maestro oraya gelsin; konsolun gösterdikleri
televizyonda da görünsün. Gerçek panel (aiohttp sınama istemcisi), sahte Claude, sahte merkez (ADB işleri), sahte ElevenLabs.

Çalıştırma:  python -m unittest test_panel_ses_ucu -v   (sunucu/posta içinde)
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
import aiohttp  # noqa: E402

import panel  # noqa: E402
import ses_ucu  # noqa: E402
import tv_kipi  # noqa: E402
from test_panel_hizli import HizliTemel  # noqa: E402
from test_panel_masa import ANAHTAR, AJAN  # noqa: E402

TV_AJAN = "aj_7e1e7e1e7e1e"
UYANIK = {"kod": 0, "sonuc": {"durum": {"guc": "uyanik", "on_plan": "com.amazon.tv.launcher"}}}


def mp3(sn, metin=""):
    """Süresi `sn` saniye sayılan sahte ses (panel MP3 süresini bayttan hesaplar: 128 kbit/s)."""
    b = ("MP3:" + metin).encode("utf-8")
    return b + b"\0" * max(0, int(sn * panel.MP3_BAYT_SN) - len(b))


class SesUcuTemel(HizliTemel):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.yama("TV_KOPMA_SN", 0.2)
        self.yama("TV_BAGLANMA_SN", 1.0)
        panel.AG["liste"].append({"id": TV_AJAN, "ad": "Salon TV ekranı", "durum": "etkin", "cevrimici": True,
                                  "bilgi": {"os": "android", "yetenekler": ["tv_ekran", "ses_cikis", "izin"],
                                            "android": {"ekran_acik": True, "on_planda": True}}})
        self.gelen, self.ikili = [], []

    async def tv_baglan(self, sayfa=True):
        once = set(panel.MASA_BAGLANTILAR)
        ws = await self.c.ws_connect("/ws?tv=1" + ("&sayfa=1" if sayfa else ""), headers=self.masa_basligi(**{"X-Maestro-Masa": TV_AJAN}))
        self.addAsyncCleanup(ws.close)
        await self.al(ws, "masa_durum")
        sunucu = next(w for w in panel.MASA_BAGLANTILAR if w not in once)
        return ws, sunucu

    async def tv_ses(self, ws, sure=2.0):
        """TV'ye gelen bir sonraki ses parçası: (başlık, ikili)."""
        b = await self.al(ws, "ses", sure)
        m = await ws.receive(timeout=sure)
        self.assertEqual(m.type, aiohttp.WSMsgType.BINARY)
        return b, m.data

    async def tv_ucu(self, kaynak_ws=None):
        """Ses ucunu doğrudan televizyona alır (geçiş sırası ayrı sınanır)."""
        await panel.ses_ucu_ayarla("televizyon", "sinama", {"tur": "konsol", "ws": kaynak_ws or self.konsol})

    def konsol_sesleri(self):
        return [o.get("soz") for o in self.konsol.sesler()]


class TekSesUcu(SesUcuTemel):
    async def test_televizyona_gec_bagliysa_hemen_karsilama_yalniz_tvde(self):
        ws, s = await self.tv_baglan()
        self.assertTrue(s.tv_sayfa)
        m = self.soz("Maestro, televizyona geç", sesli=True)
        self.assertTrue(await panel.OTURUM.hizli_dene(m))
        self.assertTrue(panel.OTURUM.ses_ucu.televizyon())
        self.assertEqual(self.merkez, [], "TV sayfası bağlı ve ekran açık: ADB'ye gidilmez")
        cumle = self.cumle()
        self.assertIn(cumle, tv_kipi.KARSILAMA["maestro"])
        b, _ = await self.tv_ses(ws)
        self.assertEqual(b["soz"], panel.sese_metni(cumle))
        self.assertEqual(self.konsol_sesleri(), [], "soran cihaz karşılamayı çalmaz; altyazıyı görür")
        olay = self.yayin("masa_ses_ucu")[-1]
        self.assertEqual((olay["hedef"], olay["ad"]), ("televizyon", "Salon TV ekranı"))
        self.assertTrue(any(o.get("t") == "masa_ses_ucu" and o.get("hedef") == "televizyon" for o in self.gelen),
                        "TV sayfası da \"ses burada\" göstergesini alır")
        self.assertTrue(self.toplayici.var("ses ucu: televizyon"))
        # sonraki Claude turu: ses YALNIZ televizyonda, konsol altyazıyı (delta) alır
        await panel.OTURUM.gonder(self.soz("disk ne durumda", sesli=True))
        await self.metin("Disk yüzde yetmiş bir dolu. ")
        await self.bitir()
        b, _ = await self.tv_ses(ws)
        self.assertEqual(b["soz"], "Disk yüzde yetmiş bir dolu.")
        self.assertEqual(self.konsol_sesleri(), [])
        self.assertTrue(any("yetmiş" in d["metin"] or "Disk" in d["metin"] for d in self.yayin("delta")))
        # yeniden bağlanan konsol göstergeyi hemen alır (yalnız televizyondayken)
        ws2, _ = await self.tv_baglan()
        await self.al(ws2, "masa_ses_ucu", hedef="televizyon")

    async def test_buraya_don_doner_soran_cihazdan_soyler(self):
        ws, s = await self.tv_baglan()
        await self.tv_ucu()
        self.assertTrue(await panel.OTURUM.hizli_dene(self.soz("buraya dön", sesli=True)))
        self.assertFalse(panel.OTURUM.ses_ucu.televizyon())
        self.assertIn(self.cumle(), tv_kipi.DONUS["maestro"])
        self.assertEqual(self.konsol_sesleri(), [panel.sese_metni(self.cumle())], "dönüş sözü soran cihazdan")
        await self.sessiz(ws, "ses")
        self.assertEqual(self.yayin("masa_ses_ucu")[-1]["hedef"], "cihaz")
        self.assertEqual(self.merkez, [], "dönüşte televizyon kendiliğinden uyutulmaz")
        self.assertTrue(await panel.OTURUM.hizli_dene(self.soz("bilgisayara dön", sesli=True)))
        self.assertEqual(self.cumle(), tv_kipi.ZATEN["cihaz"])

    async def test_h1_baglanan_tv_sayfasi_cihaz_durumunu_da_alir(self):
        """2026-12-02 sınaması (H1): panel yeniden başlayınca (ses ucu "cihaz", neden=baslangic) yeniden bağlanan TV sayfası
        eski "ses burada" göstergesini tutuyordu: panel "cihaz" durumunu yollamıyordu. Artık her bağlanışta gider."""
        self.assertFalse(panel.OTURUM.ses_ucu.televizyon())
        ws, _ = await self.tv_baglan()
        o = await self.al(ws, "masa_ses_ucu")
        self.assertEqual(o["hedef"], "cihaz")
        tv = open(os.path.join(os.path.dirname(panel.__file__), "static", "tv.js"), encoding="utf-8").read()
        self.assertRegex(tv, r"s\.onopen = \(\) => \{[^\n]*sesUcuGoster\(null\)", "sayfa bağlanınca gösterge varsayılan gizli")

    async def test_sensei_hitabiyla_karsilama_sensei_dilinde(self):
        """2026-12-03 gece (sahibinin kararı: SENSEI'nin karakteri ve sesi yalnız SENSEI'de): SENSEI bağlı değilken "Sensei,
        televizyona geç" televizyonda Maestro'nun karşılamasıdır (SENSEI taklit edilmez)."""
        await self.tv_baglan()
        self.assertTrue(await panel.OTURUM.hizli_dene(self.soz("Sensei, televizyona geç", sesli=True)))
        self.assertIn(self.cumle(), tv_kipi.KARSILAMA["maestro"])

    async def test_kapali_kipte_gecilmez(self):
        await self.tv_baglan()
        self.ayar["MAESTRO_TV_SES"] = "0"
        self.assertTrue(await panel.OTURUM.hizli_dene(self.soz("televizyona geç", sesli=True)))
        self.assertFalse(panel.OTURUM.ses_ucu.televizyon())
        self.assertEqual(self.cumle(), "Televizyona geçemedim; televizyona ses ayarda kapalı.")
        self.assertEqual(self.konsol_sesleri(), [panel.sese_metni(self.cumle())], "neden soran cihazdan söylenir")


class TelevizyonaGecis(SesUcuTemel):
    async def test_uyandirir_uygulamayi_acar_sayfayi_bekler(self):
        self.merkez_yanit = [{"kod": 0, "sonuc": {"durum": {"guc": "uykuda"}}}, {"kod": 0, "sonuc": {}}, UYANIK,
                             {"kod": 0, "sonuc": {"paket": tv_kipi.TV_PAKET}}]
        baglanti = {}

        async def sonra_baglan():
            await self.bekle_kosul(lambda: any(g.get("islem") == "ac" for _, g in self.merkez))
            await asyncio.sleep(0.1)
            baglanti["ws"], _ = await self.tv_baglan()
        g = asyncio.ensure_future(sonra_baglan())
        self.assertTrue(await panel.OTURUM.hizli_dene(self.soz("TV'ye geç", sesli=True)))
        await g
        self.assertEqual([x["islem"] for _, x in self.merkez], ["durum", "uyandir", "durum", "ac"])
        self.assertEqual(self.merkez[-1][1]["arg"], {"paket": "com.ubden.maestro.tv"})
        self.assertTrue(panel.OTURUM.ses_ucu.televizyon())
        self.assertIn(self.cumle(), tv_kipi.KARSILAMA["maestro"])
        b, _ = await self.tv_ses(baglanti["ws"])
        self.assertEqual(b["soz"], panel.sese_metni(self.cumle()))

    async def test_kapali_ve_ulasilamaz(self):
        self.merkez_yanit = [{"kod": -1, "hata": "cihaz_ulasilamiyor"}, {"kod": -1, "hata": "cihaz_ulasilamiyor"}]
        self.assertTrue(await panel.OTURUM.hizli_dene(self.soz("televizyona geç", sesli=True)))
        self.assertEqual(self.cumle(), "Televizyona geçemedim; televizyon kapalı ya da ağda değil.")
        self.assertFalse(panel.OTURUM.ses_ucu.televizyon())
        self.assertEqual(self.konsol_sesleri(), [panel.sese_metni(self.cumle())])

    async def test_tv_ajani_yoksa_neden_oldugu_gibi(self):
        self.merkez_yanit = [{"kod": -1, "hata": "yetenek_yok"}, {"kod": -1, "hata": "yetenek_yok"}]
        self.assertTrue(await panel.OTURUM.hizli_dene(self.soz("televizyona geç")))
        self.assertEqual(self.cumle(), "Televizyona geçemedim; televizyon yeteneği olan çevrimiçi ajan yok.")

    async def test_uyanmadi(self):
        self.merkez_yanit = [{"kod": 0, "sonuc": {"durum": {"guc": "uykuda"}}}, {"kod": 0, "sonuc": {}},
                             {"kod": 0, "sonuc": {"durum": {"guc": "uykuda"}}}]
        self.assertTrue(await panel.OTURUM.hizli_dene(self.soz("televizyona geç")))
        self.assertEqual(self.cumle(), "Televizyona geçemedim; televizyon uyanmadı.")

    async def test_uygulama_kurulu_degil(self):
        self.merkez_yanit = [UYANIK, {"kod": -1, "hata": "paket_yok"}]
        self.assertTrue(await panel.OTURUM.hizli_dene(self.soz("televizyona geç")))
        self.assertEqual(self.cumle(), "Televizyona geçemedim; televizyonda Maestro uygulaması kurulu değil.")
        self.assertFalse(panel.OTURUM.ses_ucu.televizyon())

    async def test_sayfa_baglanmadi(self):
        self.merkez_yanit = [UYANIK, {"kod": 0, "sonuc": {"paket": tv_kipi.TV_PAKET}}]
        t0 = time.monotonic()
        self.assertTrue(await panel.OTURUM.hizli_dene(self.soz("televizyona geç")))
        self.assertGreaterEqual(time.monotonic() - t0, panel.TV_BAGLANMA_SN - 0.05, "zaman aşımına dek beklendi")
        self.assertEqual(self.cumle(), "Televizyona geçemedim; televizyondaki Maestro panele bağlanmadı.")
        self.assertFalse(panel.OTURUM.ses_ucu.televizyon())

    async def test_ekran_kapaliysa_uyandirilir(self):
        ws, _ = await self.tv_baglan()
        panel.AG["liste"][-1]["bilgi"]["android"]["ekran_acik"] = False      # uygulama "ekran kapalı" bildirmiş
        self.merkez_yanit = [{"kod": 0, "sonuc": {"durum": {"guc": "uykuda", "on_plan": tv_kipi.TV_PAKET}}}, {"kod": 0, "sonuc": {}},
                             {"kod": 0, "sonuc": {"durum": {"guc": "uyanik", "on_plan": tv_kipi.TV_PAKET}}}]
        self.assertTrue(await panel.OTURUM.hizli_dene(self.soz("televizyona geç")))
        self.assertEqual([x["islem"] for _, x in self.merkez], ["durum", "uyandir", "durum"], "uygulama zaten önde: açılmaz")
        self.assertTrue(panel.OTURUM.ses_ucu.televizyon())

    async def h6_gecis(self, ses_sonra, onceki=None, ayar=None):
        panel.TV_SES_SON.update(yuzde=onceki, an=0.0)
        self.addCleanup(panel.TV_SES_SON.update, yuzde=None, an=0.0)
        if ayar is not None:
            self.ayar["MAESTRO_TV_GECIS_SES_ALT"] = ayar
        ws, _ = await self.tv_baglan()
        panel.AG["liste"][-1]["bilgi"]["android"]["ekran_acik"] = False
        self.merkez_yanit = [{"kod": 0, "sonuc": {"durum": {"guc": "uykuda", "on_plan": tv_kipi.TV_PAKET, "ses": {"seviye": 2, "en_cok": 100, "yuzde": 2}}}},
                             {"kod": 0, "sonuc": {}},
                             {"kod": 0, "sonuc": {"durum": {"guc": "uyanik", "on_plan": tv_kipi.TV_PAKET,
                                                            "ses": {"seviye": ses_sonra, "en_cok": 100, "yuzde": ses_sonra}}}},
                             {"kod": 0, "sonuc": {"ses": {"seviye": onceki or 15, "en_cok": 100, "yuzde": onceki or 15}}}]
        self.assertTrue(await panel.OTURUM.hizli_dene(self.soz("televizyona geç")))
        return [x for _, x in self.merkez]

    async def test_h6_uyandirmadan_sonra_dusuk_ses_onceki_duzeye(self):
        """2026-12-02 sınaması (H6): uyut → "televizyona geç" sonrası ses 19'dan 2'ye düştü (kök neden bilinmiyor). Geçişte
        uyandırmadan sonra ses alt sınırın (5) altındaysa uyanıkken son okunan düzeye çıkarılır ve günlüğe yazılır."""
        istek = await self.h6_gecis(2, onceki=19)
        self.assertEqual([x["islem"] for x in istek], ["durum", "uyandir", "durum", "ses"])
        self.assertEqual(istek[-1]["arg"], {"ses": "ayarla", "deger": 19})
        self.assertTrue(self.toplayici.var("uyandırmadan sonra ses 2/100", "19 düzeyine çıkarıldı"))
        self.assertTrue(panel.OTURUM.ses_ucu.televizyon())

    async def test_h6_onceki_bilinmiyorsa_varsayilan_ve_kapatilabilir(self):
        istek = await self.h6_gecis(1)
        self.assertEqual(istek[-1]["arg"], {"ses": "ayarla", "deger": panel.TV_GECIS_SES_VARSAYILAN}, "uyurken okunan 2 kaydedilmez")
        self.merkez.clear()
        istek = await self.h6_gecis(1, ayar="0")
        self.assertNotIn("ses", [x["islem"] for x in istek], "MAESTRO_TV_GECIS_SES_ALT=0: kapalı")

    async def test_h6_ses_yeterliyse_dokunulmaz(self):
        istek = await self.h6_gecis(12, onceki=30)
        self.assertEqual([x["islem"] for x in istek], ["durum", "uyandir", "durum"])


class GeriDusme(SesUcuTemel):
    async def test_tv_sayfasi_kopunca_soran_cihaza_doner_bir_kez_haber(self):
        ws, s = await self.tv_baglan()
        self.assertTrue(await panel.OTURUM.hizli_dene(self.soz("televizyona geç", sesli=True)))
        self.konsol.olaylar.clear()
        await ws.close()
        await self.bekle_kosul(lambda: not panel.OTURUM.ses_ucu.televizyon(), sure=3.0)
        await self.bekle_kosul(lambda: self.konsol.sesler(), sure=3.0)
        self.assertEqual(self.konsol_sesleri(), [tv_kipi.DUSME["kopma"]], "geçişi isteyen cihaza bir kez")
        self.assertEqual([o["metin"] for o in self.yayin("ara_soz")], [tv_kipi.DUSME["kopma"]])
        self.assertEqual(self.yayin("masa_ses_ucu")[-1]["hedef"], "cihaz")
        self.assertTrue(self.toplayici.var("ses ucu televizyondan soran cihaza düştü", "kopma"))

    async def test_yerli_istemci_devralirsa_dusmez(self):
        ws, s = await self.tv_baglan()
        await self.tv_ucu()
        await ws.close()
        ws2, s2 = await self.tv_baglan(sayfa=False)          # Ana ekrana dönüldü: arka plan ses istemcisi bağlandı
        await asyncio.sleep(panel.TV_KOPMA_SN + 0.2)
        self.assertTrue(panel.OTURUM.ses_ucu.televizyon())
        self.assertEqual(panel.OTURUM.ses_hedefleri({"tur": "konsol", "ws": self.konsol}), [s2])

    async def test_ekran_kapaninca_doner(self):
        await self.tv_baglan()
        await self.tv_ucu()
        panel.AG["liste"][-1]["bilgi"]["android"]["ekran_acik"] = False
        await panel.tv_ekran_denetle()
        self.assertFalse(panel.OTURUM.ses_ucu.televizyon())
        self.assertEqual(self.konsol_sesleri(), [tv_kipi.DUSME["uyku"]])

    async def test_k9_televizyonu_uyut_cumlesi_soran_cihazdan(self):
        """2026-12-02 sınaması (K9, günlük 01:21:07 niyet=tv_guc ses=1 parça çalındı, sonra ses ucu: cihaz (neden=uyku)): ses
        ucu televizyonken "televizyonu uyut"un onay cümlesi uyuyan televizyona gidiyordu. Ses ucu cümleden önce döner."""
        ws, s = await self.tv_baglan()
        await self.tv_ucu()
        self.merkez_yanit = [{"kod": 0, "sonuc": {}}, {"kod": 0, "sonuc": {"durum": {"guc": "uykuda"}}}]
        self.assertTrue(await panel.OTURUM.hizli_dene(self.soz("televizyonu uyut", sesli=True)))
        self.assertFalse(panel.OTURUM.ses_ucu.televizyon())
        self.assertEqual(self.cumle(), "Televizyon uykuda. Sesim yeniden burada.")
        self.assertEqual(" ".join(self.konsol_sesleri()), panel.sese_metni(self.cumle()), "onay cümlesi soran cihazdan, tek söz")
        await self.sessiz(ws, "ses")
        panel.AG["liste"][-1]["bilgi"]["android"]["ekran_acik"] = False
        self.assertFalse(await panel.ses_ucu_dusur("uyku"), "uyku bildirimi ikinci kez söylenmez")


class MikrofonKapisi(SesUcuTemel):
    async def tv_calar(self, sn=3.0, metin="Disk yüzde yetmiş bir dolu. Devam edeyim mi?", soru=True):
        ws, s = await self.tv_baglan()
        await self.tv_ucu()
        await panel.ses_cifti(s, {"t": "ses", "sira": 0, "boyut": 0, "soz": metin, "soru": soru}, mp3(sn, metin))
        return ws, s

    async def test_tv_konusurken_konsol_sozu_tur_baslatmaz(self):
        ws, s = await self.tv_calar()
        once = {"sesli": True, "mik": True, "soz_once_ms": [800, 0]}
        self.assertIsNone(await panel.kapi_suz(self.konsol, once, "disk yüzde yetmiş bir dolu"))
        self.assertIsNone(await panel.kapi_suz(self.konsol, once, "hava nasıl olacak"), "sıradan söz de: Maestro'nun sesi sayılır")
        red = self.yayin("masa_kapi_red")
        self.assertEqual([r["neden"] for r in red], ["yanki", "yanki"])
        self.assertTrue(red[0]["metin"])
        self.assertTrue(self.toplayici.var("mikrofon kapısı: söz yok sayıldı", "televizyon"))
        self.assertFalse(self.toplayici.var("hava nasıl"), "günlüğe sözün metni yazılmaz")
        # soru çalarken kısa cevap geçer, ses kesilmez
        self.assertEqual(await panel.kapi_suz(self.konsol, once, "evet"), "evet")
        await self.al(ws, "masa_ses_kes")           # 2026-12-02 akşam: cevap da sesi durdurur (sahibinin kararı)

    async def test_durdurma_sozu_tvyi_keser(self):
        ws, s = await self.tv_calar()
        once = {"sesli": True, "mik": True, "soz_once_ms": [500, 0]}
        self.assertIsNone(await panel.kapi_suz(self.konsol, once, "dur"))
        await self.al(ws, "masa_ses_kes")
        self.assertFalse(s.calma.caliyor(time.time()), "çalma kaydı kesildi")
        self.assertEqual(self.yayin("masa_kapi_red")[-1]["neden"], "durduruldu")
        await self.tv_calar_yeniden(s)
        self.assertEqual(await panel.kapi_suz(self.konsol, once, "Maestro, televizyonu kapat"), "televizyonu kapat",
                         "hitaptan sonrası tur olur")
        await self.al(ws, "masa_ses_kes")

    async def test_yerli_istemci_kesilir_ve_bildirir(self):
        """Arka plan ses istemcisi (uygulama 0.1.1, ArkaPlanSes; sayfa görünmüyorken): "dur" ona da masa_ses_kes olarak gider;
        çalma başını/sonunu sayfa gibi masa_tts ile bildirir ve kapı bu bildirimle kapanıp açılır (MP3 süresinden tahmin değil)."""
        ws, s = await self.tv_baglan(sayfa=False)
        self.assertFalse(s.tv_sayfa)
        await self.tv_ucu()
        await panel.ses_cifti(s, {"t": "ses", "sira": 0, "boyut": 0, "soz": "Uzun bir cümle."}, mp3(30.0))
        await self.yolla(ws, t="masa_tts", olay="basladi", an=1000)
        await self.bekle_kosul(lambda: s.calma.raporlu)
        once = {"sesli": True, "mik": True, "soz_once_ms": [500, 0]}
        self.assertIsNone(await panel.kapi_suz(self.konsol, once, "dur"))
        await self.al(ws, "masa_ses_kes")
        await self.yolla(ws, t="masa_tts", olay="bitti", an=1400)
        await self.bekle_kosul(lambda: not s.calma.caliyor(time.time()))
        self.ayar["MAESTRO_SES_KAPI_KUYRUK_MS"] = "0"
        await asyncio.sleep(0.05)
        self.assertEqual(await panel.kapi_suz(self.konsol, {"sesli": True, "mik": True, "soz_once_ms": [20, 0]}, "hava nasıl"),
                         "hava nasıl", "30 sn'lik MP3 tahmini değil yerli istemcinin 'bitti' bildirimi sayılır")

    async def tv_calar_yeniden(self, s):
        await panel.ses_cifti(s, {"t": "ses", "sira": 1, "boyut": 0, "soz": "İkinci cümle."}, mp3(3.0))

    async def test_kuyruk_payi_ve_ayari(self):
        ws, s = await self.tv_calar(sn=0.05)
        await asyncio.sleep(0.2)
        self.assertIsNone(await panel.kapi_suz(self.konsol, {"soz_once_ms": [100, 0]}, "hava nasıl"), "çalma bitti ama kuyruk payında")
        self.ayar["MAESTRO_SES_KAPI_KUYRUK_MS"] = "0"
        self.assertEqual(await panel.kapi_suz(self.konsol, {"soz_once_ms": [100, 0]}, "hava nasıl"), "hava nasıl")

    async def test_tv_sayfasinin_bildirimi_kapinin_kaynagi(self):
        ws, s = await self.tv_baglan()
        await self.tv_ucu()
        await self.yolla(ws, t="masa_tts", olay="basladi", an=1.0)
        await self.bekle_kosul(lambda: getattr(s, "calma", None) is not None and s.calma.raporlu)
        await self.bekle_kosul(lambda: any(o.get("kapali") for o in self.yayin("masa_kapi")))
        k = [o for o in self.yayin("masa_kapi") if o.get("kapali")][-1]
        self.assertEqual((k["uc"], k["kalan_ms"]), ("televizyon", None), "bitişi bilinmiyor: sayfa 'bitti' diyene dek kapalı")
        self.assertIsNone(await panel.kapi_suz(self.konsol, {"soz_once_ms": [100, 0]}, "hava nasıl"))
        await self.yolla(ws, t="masa_tts", olay="bitti", an=2.0)
        await self.bekle_kosul(lambda: self.yayin("masa_kapi")[-1].get("kalan_ms") is not None)
        self.assertLessEqual(self.yayin("masa_kapi")[-1]["kalan_ms"], 3000, "bitti: yalnız televizyonun kuyruk payı kalır (Y2)")

    async def test_kendi_sesi_kapiya_girmez(self):
        """Konsolun kendi çaldığı ses (cihaz ucu) kapıyı kapatmaz: kendi yankısını tarayıcının yankı gidericisi ve araya
        girme makinesi yönetir."""
        await panel.ses_cifti(self.konsol, {"t": "ses", "sira": 0, "boyut": 0, "soz": "Merhaba patron."}, mp3(3.0))
        self.assertEqual(await panel.kapi_suz(self.konsol, {"soz_once_ms": [100, 0]}, "hava nasıl"), "hava nasıl")

    async def test_icerik_suzgeci(self):
        await panel.ses_cifti(self.konsol, {"t": "ses", "sira": 0, "boyut": 0, "soz": "Yarın sabah dokuzda toplantınız var."}, mp3(0.01))
        self.ayar["MAESTRO_SES_KAPI_KUYRUK_MS"] = "0"
        await asyncio.sleep(0.05)
        self.assertIsNone(await panel.kapi_suz(self.konsol, {"soz_once_ms": [0, 0]}, "yarın sabah dokuzda toplantınız var"))
        self.assertEqual(self.yayin("masa_kapi_red")[-1]["neden"], "yanki_icerik")
        self.assertEqual(await panel.kapi_suz(self.konsol, {"soz_once_ms": [0, 0]}, "yarın sabah toplantım var mı"),
                         "yarın sabah toplantım var mı")
        self.ayar["MAESTRO_YANKI_PENCERE_SN"] = "0"
        self.assertIsNotNone(await panel.kapi_suz(self.konsol, {"soz_once_ms": [0, 0]}, "yarın sabah dokuzda toplantınız var"),
                             "pencere 0: içerik süzgeci kapalı")

    async def test_yazili_soz_kapiya_girmez_eski_sayfa_girer(self):
        self.assertFalse(panel.konsol_mik_sozu({"sesli": True, "mik": False}), "yazılı söz (sesli yanıt açık) kapıya girmez")
        self.assertTrue(panel.konsol_mik_sozu({"sesli": True, "mik": True}))
        self.assertTrue(panel.konsol_mik_sozu({"sesli": True}), "mik demeyen eski sayfa: sesliyse mikrofon sayılır")
        self.assertFalse(panel.konsol_mik_sozu({"sesli": False}))

    async def test_masa_sozu_kapidan_gecer(self):
        """Ana PC penceresi (masa) ve SENSEI istemcisi aynı kapıdan: televizyon konuşurken sesli söz kuyruğa girmez."""
        ws_tv, s = await self.tv_calar(sn=5.0)
        ws, _ = await self.masa_baglan()
        await self.yolla(ws, t="kullanici", metin="bu bir yankı", sesli=True)
        r = await self.al(ws, "masa_kapi_red")
        self.assertEqual(r["neden"], "yanki")
        self.assertTrue(panel.OTURUM.kuyruk.empty())
        await self.yolla(ws, t="kullanici", metin="yazıyla", sesli=True, mik=False)
        await self.bekle_kosul(lambda: not panel.OTURUM.kuyruk.empty())

    async def test_sesle_onay_tv_konusurken_yanki_sayilir(self):
        ws_tv, s = await self.tv_calar(sn=5.0)
        ws, _ = await self.masa_baglan()
        masa_ws = next(w for w in panel.MASA_BAGLANTILAR if w.masa.ajan == AJAN)
        self.assertTrue(panel.masa_uzak_yanki(masa_ws, {"soz_once_ms": [300, 0]}))
        self.assertFalse(panel.masa_uzak_yanki(s, {"soz_once_ms": [300, 0]}), "kendi sesi sayılmaz")
        s.calma.kes(time.time() - 10)
        self.ayar["MAESTRO_SES_KAPI_KUYRUK_MS"] = "0"
        self.assertFalse(panel.masa_uzak_yanki(masa_ws, {"soz_once_ms": [300, 0]}))


class KapiIkinciSurum(MikrofonKapisi):
    """2026-12-02 akşam, sahibinin gerçek kullanımı: kapı yankı sözcüklerini çıkarır; yalnız kalandaki durdurma sözü/hitap
    keser (varsayılan MAESTRO_KAPI_KIP=hitap), atılan söze her zaman yanıt gider (sayfa takılmasın), karar verisi günlüğe."""

    async def test_yankinin_icindeki_hitap_kendini_kesmez(self):
        ws, s = await self.tv_calar(metin="Maestro olarak söyleyeyim: yedekler tamam, disk yüzde yetmiş bir dolu.", soru=False)
        once = {"sesli": True, "mik": True, "soz_once_ms": [800, 0]}
        self.assertIsNone(await panel.kapi_suz(self.konsol, once, "Maestro olarak söyleyeyim yedekler tamam"))
        await self.sessiz(ws, "masa_ses_kes")
        red = self.yayin("masa_kapi_red")[-1]
        self.assertEqual((red["neden"], red["sessiz"]), ("yanki", True), "salt yankı: sayfa not göstermez")
        self.assertTrue(self.toplayici.var("mikrofon kapısı: söz yok sayıldı", "karar=yanki", "çıkarılan=", "çalma "))

    async def test_tamam_durdurur_ardindaki_tur_olur(self):
        ws, s = await self.tv_calar(metin="Ekrana getirdim, televizyonda da görünüyor. İşlemci yüzde iki.", soru=False)
        once = {"sesli": True, "mik": True, "soz_once_ms": [800, 0]}
        self.assertEqual(await panel.kapi_suz(self.konsol, once, "Ekrana getirdim. Televizyonda da görünüyor. İşlemci %2. Tamam, kapat bunu."),
                         "kapat bunu")
        await self.al(ws, "masa_ses_kes")
        await self.tv_calar_yeniden(s)
        self.assertIsNone(await panel.kapi_suz(self.konsol, once, "tamam"))
        self.assertEqual(self.yayin("masa_kapi_red")[-1]["neden"], "durduruldu")

    async def test_siradan_soz_kesmez_icerik_kipi_keser(self):
        ws, s = await self.tv_calar(soru=False)
        once = {"sesli": True, "mik": True, "soz_once_ms": [800, 0]}
        self.assertIsNone(await panel.kapi_suz(self.konsol, once, "akşam yemeğinde ne yiyeceğiz bilmiyorum"))
        red = self.yayin("masa_kapi_red")[-1]
        self.assertFalse(red["sessiz"], "yankı olmayan söz: sakin not (duyamadım)")
        await self.sessiz(ws, "masa_ses_kes")
        self.ayar["MAESTRO_KAPI_KIP"] = "icerik"
        self.assertEqual(await panel.kapi_suz(self.konsol, once, "akşam yemeğinde ne yiyeceğiz bilmiyorum"),
                         "akşam yemeğinde ne yiyeceğiz bilmiyorum")
        await self.al(ws, "masa_ses_kes")

    async def test_yerel_ses_ucu_komutu_hitapsiz_gecer(self):
        ws, s = await self.tv_calar(soru=False)
        once = {"sesli": True, "mik": True, "soz_once_ms": [800, 0]}
        self.assertEqual(await panel.kapi_suz(self.konsol, once, "disk yüzde yetmiş bir dolu buraya dön"), "buraya dön")
        await self.al(ws, "masa_ses_kes")
        self.assertTrue(self.toplayici.var("yerel komut ses_ucu"))

    async def test_sayfanin_karari_ve_sorusu(self):
        ws, s = await self.tv_calar(soru=False)
        once = {"sesli": True, "mik": True, "soz_once_ms": [800, 0]}
        self.assertEqual(await panel.kapi_suz(self.konsol, dict(once, kapi="kes"), "saat kaç"), "saat kaç",
                         "sayfa hitabı ayıkladı: panel yeniden sınıflamaz")
        await self.al(ws, "masa_ses_kes")
        await self.tv_calar_yeniden(s)
        self.assertIsNone(await panel.kapi_suz(self.konsol, dict(once, kapi_sor=True), "hava nasıl olacak"))
        self.assertTrue(self.yayin("masa_kapi_red")[-1]["sessiz"], "sayfanın sorduğu söz: sessiz ret")
        s.calma.kes(time.time())
        self.ayar["MAESTRO_SES_KAPI_KUYRUK_MS"] = "0"
        await asyncio.sleep(0.1)
        self.assertEqual(await panel.kapi_suz(self.konsol, dict(once, kapi_sor=True, soz_once_ms=[40, 0]), "hava nasıl olacak"),
                         "hava nasıl olacak", "çalma bittikten sonraki söz asla atılmaz")

    async def test_ucu_acik_kapi_yeniden_bildirilir(self):
        ws, s = await self.tv_baglan()
        await self.tv_ucu()
        self.yama("KAPI_TEKRAR_SN", 0.05)
        self.yama("KAPI_YENILE_SN", 0.1)
        await self.yolla(ws, t="masa_tts", olay="basladi", an=1.0)
        await self.bekle_kosul(lambda: len([o for o in self.yayin("masa_kapi") if o.get("kapali") and o.get("kalan_ms") is None]) >= 2)


class KapiUcuncuSurum(MikrofonKapisi):
    """2026-12-02 gece (00:27-00:30 günlüğü): Maestro sustuktan SONRA da süren söz her zaman turdur (yalnız yankısı çıkar);
    yankı ayıklama zamanlamadan bağımsız her sözde çalışır (televizyonun gecikmeli sesi kelimesi kelimesine tur olmuştu)."""
    UZUN = ("Ekrandan gelen reddin televizyon sayfasına iletilmemesi. Onay kartlarının koduna dokunmamam gerekiyor. "
            "O yüzden düzeltmeyi ben yapamadım. Hatayı not alıp size bırakabilirim. İster misiniz?")

    async def test_calma_bittikten_sonra_suren_soz_tur_olur(self):
        ws, s = await self.tv_calar(sn=0.05, metin="Disk yüzde yetmiş bir dolu, yedekler tamam.", soru=False)
        await asyncio.sleep(0.5)
        once = {"sesli": True, "mik": True, "soz_once_ms": [600, 0]}   # başı çalma sırasında, sonu çalma bittikten sonra
        self.assertEqual(await panel.kapi_suz(self.konsol, once, "disk yüzde yetmiş bir dolu yedekler tamam hava nasıl olacak"),
                         "hava nasıl olacak", "baştaki uzun yankı dizisi çıkar")
        self.assertTrue(self.toplayici.var("Maestro sustuktan sonra da sürdü", "çalma bittikten sonra da sürdü"))
        self.assertEqual(await panel.kapi_suz(self.konsol, once, "disk yüzde yetmiş bir dolu hava nasıl olacak"),
                         "disk yüzde yetmiş bir dolu hava nasıl olacak", "üç birimlik ortak dizi: şüphede silinmez (H2)")
        await self.sessiz(ws, "masa_ses_kes")

    async def test_y1_tv_konusurken_buraya_don_gecer(self):
        """2026-12-02 ikinci sınama (Y1, 03:06:56 toplam=2 çıkarılan=1): Maestro'nun yanıtında "bu" geçerken söylenen "buraya
        dön" yankı sayılıp atılıyordu ("bu" ile "buraya" önek eşleşmesi)."""
        ws, s = await self.tv_calar(sn=3.0, metin="Bu kartın süresi doldu. Bu gece yedek üç kırk birde çalışacak.", soru=False)
        once = {"sesli": True, "mik": True, "soz_once_ms": [500, 0]}
        self.assertEqual(await panel.kapi_suz(self.konsol, once, "buraya dön"), "buraya dön")
        self.assertTrue(self.toplayici.var("yerel komut ses_ucu"))
        await self.al(ws, "masa_ses_kes")

    async def test_y2_yankidan_kalan_kisa_soz_ve_saat_bicimi(self):
        """2026-12-02 ikinci sınama (Y2, gerçek mikrofon): yankı artığı "Hı te" ve tanıyıcının "Saat 15.20." diye yazdığı
        "Saat üç yirmi iki" tur olup Maestro kendine yanıt veriyordu. Anlamlı kısa istek ("hava nasıl") yine tur olur."""
        self.ayar["MAESTRO_SES_KAPI_KUYRUK_MS"] = "0"          # kuyruk payı dışında (kapı açık): ortak yol
        ws, s = await self.tv_calar(sn=0.05, metin="Saat üç yirmi iki. Yedekle ilgili başka bir şey var mı?", soru=False)
        await asyncio.sleep(0.3)
        once = {"sesli": True, "mik": True, "kapi_sor": True, "soz_once_ms": [100, 0]}
        self.assertIsNone(await panel.kapi_suz(self.konsol, once, "Hı te"))
        self.assertTrue(self.toplayici.var("çok kısa söz yok sayıldı", "anlamsiz"))
        self.assertIsNone(await panel.kapi_suz(self.konsol, once, "Saat 15.20."))
        self.assertTrue(self.toplayici.var("yankı süzgeci: söz yok sayıldı"))
        self.assertEqual(await panel.kapi_suz(self.konsol, once, "hava nasıl"), "hava nasıl")
        self.assertTrue(all(o["sessiz"] for o in self.yayin("masa_kapi_red")))

    async def test_y2_televizyonun_kuyruk_payi_uzun(self):
        self.assertEqual(panel.ses_ucu_ayari()["kuyruk_tv_sn"], 3.0)
        self.ayar["MAESTRO_SES_KAPI_KUYRUK_TV_MS"] = "4500"
        self.assertEqual(panel.ses_ucu_ayari()["kuyruk_tv_sn"], 4.5)
        self.ayar["MAESTRO_SES_KAPI_KUYRUK_MS"] = "0"
        self.ayar["MAESTRO_SES_KAPI_KUYRUK_TV_MS"] = ""
        self.assertEqual(panel.ses_ucu_ayari()["kuyruk_tv_sn"], 0.0, "genel 0 ise televizyon da 0 (eski davranış)")

    async def test_y4_zamandan_bagimsiz_ayiklama_yalniz_calmadan_hemen_sonra(self):
        """2026-12-02 ikinci sınama (Y4): Maestro'yu alıntılayan söz, çalmanın bitişinden çok sonra başladıysa ayıklanmaz."""
        self.ayar["MAESTRO_SES_KAPI_KUYRUK_MS"] = "0"
        ws, s = await self.tv_calar(sn=0.01, metin=self.UZUN, soru=True)
        await asyncio.sleep(0.1)
        once = {"sesli": True, "mik": True, "kapi_sor": True, "soz_once_ms": [50, 0]}
        soz = "Hatayı not alıp size bırakabilirim dedin ama şu ekranı kapat"
        self.assertEqual(await panel.kapi_suz(self.konsol, once, soz), "dedin ama şu ekranı kapat")
        eski = panel.masa.YANKI_AYIKLA_BASLA_SN
        panel.masa.YANKI_AYIKLA_BASLA_SN = 0.0
        self.addCleanup(setattr, panel.masa, "YANKI_AYIKLA_BASLA_SN", eski)
        await asyncio.sleep(0.1)
        self.assertEqual(await panel.kapi_suz(self.konsol, once, soz), soz, "çalmadan sonra başlayan alıntı silinmez")

    async def test_h2_sahibin_sorusundan_kelime_silinmez(self):
        """2026-12-02 sınaması (H2, günlük 01:15:48 karar=yanki toplam=8 çıkarılan=2): Maestro "…Sesim şu an televizyondan
        geliyor." dedikten ~3 sn sonra (kuyruk payında başlayan) "Pi'nin işlemci sıcaklığı şu an kaç derece?" tura "şu an"sız
        gidiyordu. Şimdi söz olduğu gibi gider; ikinci gerçek vaka "bu gece çalışmasın iptal et" de."""
        ws, s = await self.tv_calar(sn=0.05, metin="Geldim patron, buradayım! Sesim şu an televizyondan geliyor.", soru=False)
        await asyncio.sleep(0.5)
        once = {"sesli": True, "mik": True, "soz_once_ms": [600, 0]}
        self.assertEqual(await panel.kapi_suz(self.konsol, once, "Pi'nin işlemci sıcaklığı şu an kaç derece?"),
                         "Pi'nin işlemci sıcaklığı şu an kaç derece?")
        self.assertTrue(self.toplayici.var("tur_çıkarılan=0"))
        await panel.ses_cifti(s, {"t": "ses", "sira": 0, "boyut": 0, "soz": "Yedek bu gece üç kırk birde çalışacak.", "soru": False},
                              mp3(0.05, "Yedek bu gece üç kırk birde çalışacak."))
        await asyncio.sleep(0.5)
        self.assertEqual(await panel.kapi_suz(self.konsol, once, "bu gece çalışmasın iptal et"), "bu gece çalışmasın iptal et")
        self.assertIsNone(await panel.kapi_suz(self.konsol, once, "bu gece"), "kalanın kendisi Maestro'nun sözü: içerik süzgeci atar")

    async def test_tamami_calarken_soylenen_atilir(self):
        ws, s = await self.tv_calar(sn=5.0, soru=False)
        self.assertIsNone(await panel.kapi_suz(self.konsol, {"sesli": True, "mik": True, "soz_once_ms": [800, 0]}, "hava nasıl olacak"))

    async def test_kapi_acikken_de_yanki_ayiklanir(self):
        ws, s = await self.tv_calar(sn=0.01, metin=self.UZUN, soru=True)
        self.ayar["MAESTRO_SES_KAPI_KUYRUK_MS"] = "0"
        await asyncio.sleep(0.1)
        once = {"sesli": True, "mik": True, "kapi_sor": True, "soz_once_ms": [50, 0]}
        yanki = ("Ekrandan gelen reddin televizyon sayfasına iletilmemesi. Onay kartlarının koduna dokunmamam gerekiyor. O yüzden "
                 "düzeltmeyi ben yapamadım. Hatayı not alıp size bırakabilirim. İster misiniz?")
        self.assertIsNone(await panel.kapi_suz(self.konsol, once, yanki), "kelimesi kelimesine yankı tur olmaz")
        self.assertTrue(self.yayin("masa_kapi_red")[-1]["sessiz"])
        self.assertTrue(self.toplayici.var("yankı ayıklama", "sessizce atıldı"))
        self.assertEqual(await panel.kapi_suz(self.konsol, once, "Hatayı not alıp size bırakabilirim. Hayır, şu ekranı da kapatır mısın?"),
                         "Hayır şu ekranı da kapatır mısın", "yankı + gerçek istek: yalnız istek")
        self.assertEqual(await panel.kapi_suz(self.konsol, once, "evet"), "evet", "sorunun kısa cevabı ayıklanmaz")
        self.assertEqual(await panel.kapi_suz(self.konsol, once, "Hatayı not al"), "Hatayı not al", "kısa tekrar sahibinindir")


class KartEsitleme(SesUcuTemel):
    """2026-12-02 gece (sahibi: "konsolda olmayan bir kart TV'de kaldı, onay bekliyor olarak ve sıfırlanmadı"): panel bekleyen
    kartların tek doğru listesini bağlanınca, her kart olayında ve düzenli aralıkla yollar; posta önizlemesi taslağın kaydından."""
    TID = "t_0123456789"

    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.veri = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.veri, True)
        os.makedirs(os.path.join(self.veri, "taslaklar"))
        eski = os.environ.get("MAESTRO_POSTA_VERI")
        os.environ["MAESTRO_POSTA_VERI"] = self.veri
        self.addCleanup(lambda: os.environ.pop("MAESTRO_POSTA_VERI", None) if eski is None else os.environ.__setitem__("MAESTRO_POSTA_VERI", eski))
        self.addCleanup(panel.POSTA.clear)

    def kayit(self, durum):
        with open(os.path.join(self.veri, "taslaklar", self.TID + ".json"), "w", encoding="utf-8") as f:
            json.dump({"durum": durum}, f)

    def posta(self):
        panel.POSTA[self.TID] = {"tid": self.TID, "ozet": "o", "konu": "Haftalık alışveriş listesi", "html": "", "uyari_sayisi": 0,
                                 "durum": "bekliyor", "not": "", "zaman": int(time.time()), "surum": 1, "kutu": "a@ornek.com",
                                 "kime": ["b@ornek.com"], "bilgi": [], "gizli": [], "govde_kisa": "", "ek_sayisi": 0}

    async def test_baglaninca_liste_gelir_bayat_posta_yeniden_cizilmez(self):
        self.posta()
        self.kayit("silindi")                      # maestro-mail sil: panel bunu olaysız öğrenir
        ws, s = await self.tv_baglan()
        k = await self.al(ws, "kart_esitle")
        self.assertNotIn(panel.POSTA_KART + self.TID, k["kartlar"])
        self.assertEqual(panel.POSTA[self.TID]["durum"], "vazgecildi")
        self.assertTrue(self.toplayici.var("posta önizlemesi taslağın kaydıyla eşitlendi"))

    async def test_kayit_degisince_bagli_televizyonda_kart_kalkar(self):
        self.posta()
        self.kayit("bekliyor")
        ws, s = await self.tv_baglan()
        k = await self.al(ws, "kart_esitle")
        self.assertIn(panel.POSTA_KART + self.TID, k["kartlar"])
        self.kayit("silindi")
        await panel.posta_kaynak_denetle()          # düzenli döngünün işi (KART_ESITLE_SN)
        m = await self.al(ws, "masa_posta")
        self.assertEqual(m["durum"], "vazgecildi", "televizyon kartı kapatır")
        k = await self.al(ws, "kart_esitle")
        self.assertNotIn(panel.POSTA_KART + self.TID, k["kartlar"])

    async def test_izin_karti_listede_ve_kart_olayi_esitler(self):
        ws, s = await self.tv_baglan()
        await self.al(ws, "kart_esitle")
        panel.OTURUM.bekleyen["r9"] = {"girdi": {}, "gorev": None}
        self.addCleanup(panel.OTURUM.bekleyen.pop, "r9", None)
        await panel.OTURUM.yayinla({"t": "onay_sonuc", "id": "r8", "karar": "ret"}, kaydet=False)
        k = await self.al(ws, "kart_esitle")
        self.assertEqual(k["kartlar"], ["r9"])
        self.assertIn("kart_esitle_dongusu", panel.basla.__code__.co_names, "düzenli eşitleme panelle başlar")


class YedekKomutlar(SesUcuTemel):
    """Claude'un yedek yolu (2026-12-02 akşam): maestro-ses-ucu ve maestro-masa panelin yerel uçlarını çağırır."""

    async def test_ses_ucu_durum(self):
        r = await self.c.post("/api/ses-ucu", json={"hedef": "durum"}, headers={"X-Maestro-Yerel": ANAHTAR})
        j = await r.json()
        self.assertEqual((j["tamam"], j["hedef"]), (True, "cihaz"))
        r = await self.c.post("/api/ses-ucu", json={"hedef": "durum"})
        self.assertEqual(r.status, 403, "yerel anahtar şart")

    async def test_masa_komutu_pencereye_gider_televizyona_gitmez(self):
        ws_tv, _ = await self.tv_baglan()
        r = await self.c.post("/api/masa-komut", json={"komut": "birak"}, headers={"X-Maestro-Yerel": ANAHTAR})
        self.assertEqual(r.status, 409, "açık masa penceresi yok (televizyon sayılmaz)")
        ws, _ = await self.masa_baglan()
        r = await self.c.post("/api/masa-komut", json={"komut": "birak"}, headers={"X-Maestro-Yerel": ANAHTAR})
        self.assertEqual(((await r.json())["tamam"], r.status), (True, 200))
        self.assertEqual((await self.al(ws, "masa_komut"))["komut"], "birak")
        await self.sessiz(ws_tv, "masa_komut")
        r = await self.c.post("/api/masa-komut", json={"komut": "rm -rf"}, headers={"X-Maestro-Yerel": ANAHTAR})
        self.assertEqual(r.status, 400)
        r = await self.c.post("/api/masa-komut", json={"komut": "birak"})
        self.assertEqual(r.status, 403)
        self.assertFalse(any(k in panel.masa.HTTP_TAM or k.startswith(tuple(panel.masa.HTTP_ONEK)) for k in ("/api/masa-komut", "/api/ses-ucu")),
                         "masa tüneli (televizyon dahil) bu uçlara ulaşamaz")


class GosterimTelevizyonda(SesUcuTemel):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.gelen_dizin = tempfile.mkdtemp(prefix="panel-gelen-")
        self.addCleanup(shutil.rmtree, self.gelen_dizin, ignore_errors=True)
        self.yama("GELEN", self.gelen_dizin)
        self.yama("TV_MEDYA", tv_kipi.TvMedya())
        panel.PENCERELER.clear()
        self.addCleanup(panel.PENCERELER.clear)
        with open(os.path.join(self.gelen_dizin, "20261202-120000-logo.png"), "wb") as f:
            f.write(b"\x89PNG" + bytes(range(60)))

    async def pencere(self, govde):
        r = await self.c.post("/api/pencere", json=govde, headers={"X-Maestro-Yerel": ANAHTAR})
        self.assertEqual(r.status, 200, await r.text())
        return await r.json()

    async def test_ses_ucu_tvyken_gosterim_televizyona_dosya_belirtecle(self):
        ws, s = await self.tv_baglan()
        await self.tv_ucu()
        y = await self.pencere({"islem": "ac", "pencere": {"tur": "gorsel", "kaynak": "/gelen/20261202-120000-logo.png", "baslik": "Logo", "id": "g1"}})
        self.assertEqual(y["televizyon"], 1)
        g = await self.al(ws, "masa_gosterim")
        o = g["ogeler"][0]
        self.assertEqual((o["id"], o["tur"], o["baslik"], o["mime"]), ("g1", "gorsel", "Logo", "image/png"))
        self.assertRegex(o["kaynak"], r"^masa/tv/medya/[A-Za-z0-9_-]{24}$")
        self.assertNotIn("gelen", o["kaynak"], "dosya adı televizyona gitmez")
        self.assertEqual(len(self.yayin("pencere_ac")), 1, "konsol yine pencereyi açar")
        yol = "/" + o["kaynak"]
        tv = self.masa_basligi(**{"X-Maestro-Masa": TV_AJAN})
        r = await self.c.get(yol, headers=tv)
        self.assertEqual(r.status, 200)
        self.assertEqual(await r.read(), b"\x89PNG" + bytes(range(60)))
        self.assertEqual(r.headers["Content-Type"], "image/png")
        self.yama("MEDYA_PARCA", 10)
        r = await self.c.get(yol, headers=dict(tv, Range="bytes=0-"))
        self.assertEqual((r.status, r.headers["Content-Range"]), (206, "bytes 0-9/64"), "açık uçlu istek parçayla sınırlı")
        self.assertEqual(len(await r.read()), 10)
        r = await self.c.get(yol, headers=dict(tv, Range="bytes=99-"))
        self.assertEqual(r.status, 416)
        self.assertEqual((await self.c.get(yol)).status, 404, "masa dışı (tarayıcı) alamaz")
        self.assertEqual((await self.c.get("/masa/tv/medya/" + "x" * 24, headers=tv)).status, 404, "bilinmeyen belirteç")
        self.assertEqual((await self.c.get("/masa/tv/medya/../gelen", headers=tv)).status, 404)

    async def test_cihaz_ucunda_kendiliginden_gitmez_istekle_bir_kez(self):
        ws, s = await self.tv_baglan()
        y = await self.pencere({"islem": "ac", "pencere": {"tur": "metin", "metin": "# Not\n- bir", "id": "m1"}})
        self.assertNotIn("televizyon", y)
        await self.sessiz(ws, "masa_gosterim")
        y = await self.pencere({"islem": "ac", "pencere": {"tur": "grafik", "grafik": "cubuk", "etiketler": ["a", "b"],
                                                            "seriler": [{"ad": "x", "veri": [1, 2]}], "id": "gr"}, "tv": True})
        self.assertEqual(y["televizyon"], 1)
        g = await self.al(ws, "masa_gosterim", neden="istek")
        self.assertEqual(g["ogeler"][0]["tur"], "grafik")

    async def test_gosterilemeyenler_kart_olur(self):
        ws, s = await self.tv_baglan()
        await self.tv_ucu()
        for p, neden in (({"tur": "gorsel", "kaynak": "https://ornek.com/a.png", "id": "d1"}, "dis_gorsel"),
                         ({"tur": "video", "yt": "dQw4w9WgXcQ", "kaynak": "", "id": "y1"}, "youtube"),
                         ({"tur": "html", "html": "<b>x</b>", "id": "h1"}, "html"),
                         ({"tur": "video", "kaynak": "/gelen/yok.mp4", "id": "v1"}, "dosya")):
            await self.pencere({"islem": "ac", "pencere": p})
            o = next(x for x in (await self.al(ws, "masa_gosterim", odak=[p["id"]]))["ogeler"] if x["id"] == p["id"])
            self.assertEqual((o["tur"], o["asil"], o["neden"]), ("yok", p["tur"], tv_kipi.YOK_NEDEN[neden]))
            self.assertNotIn("html", o)

    async def turda(self, *pencereler):
        """Pencereleri bir Claude turu içinde açar (tur_ac'ın yaptığı gibi: tur numarası artar, oturum meşgul)."""
        o = panel.OTURUM
        o.tur_no += 1
        o.mesgul = True
        try:
            for p in pencereler:
                await self.pencere({"islem": "ac", "pencere": p})
        finally:
            o.mesgul = False

    async def test_bunu_televizyonda_goster_ve_kapat(self):
        ws, s = await self.tv_baglan()
        await self.turda({"tur": "tablo", "sutunlar": ["a"], "satirlar": [["1"]], "id": "t1"}, {"tur": "metin", "metin": "x", "id": "m1"})
        self.assertTrue(await panel.OTURUM.hizli_dene(self.soz("bunu televizyonda göster")))
        self.assertEqual(self.cumle(), "Televizyona yansıttım.")
        g = await self.al(ws, "masa_gosterim", neden="istek")
        self.assertEqual([o["id"] for o in g["ogeler"]], ["t1", "m1"], "aynı turun pencereleri, açılış sırasıyla (küme ve yerleşim)")
        self.assertEqual(g["yerlesim"]["ad"], "yan_yana")
        self.assertFalse(panel.OTURUM.ses_ucu.televizyon(), "tek seferlik: ses ucu değişmez")
        # yalın "tamam": gösterim varken yerel yolda kapatır, sessiz
        self.assertTrue(await panel.OTURUM.hizli_dene(self.soz("tamam")))
        self.assertEqual(self.cumle(), "")
        await self.al(ws, "masa_gosterim_kapat", hepsi=True)
        self.assertEqual(self.icerik(), [], "Claude'a gitmedi")
        # gösterim yokken "tamam" ve "kapat" bugünkü gibi Claude'a, niyet yazılmadan
        m = self.soz("tamam")
        self.assertFalse(await panel.OTURUM.hizli_dene(m))
        self.assertNotIn("_niyet", m)
        self.assertFalse(await panel.OTURUM.hizli_dene(self.soz("kapat")))

    async def test_h3_bunu_televizyonda_goster_yalniz_son_turun_penceresi(self):
        """2026-12-02 sınaması (H3, günlük 01:35:55 "2 öğe (tablo,tablo)"): tablo A gösterilmiş, yeni tur, "buraya dön",
        30 sn içinde tablo B, "bunu televizyonda göster" → bayat A da gidiyordu. Seçim artık turun kimliğiyle."""
        ws, s = await self.tv_baglan()
        await self.turda({"tur": "tablo", "sutunlar": ["ajan"], "satirlar": [["SENSEI"]], "id": "eski"})
        await self.turda({"tur": "tablo", "sutunlar": ["bellek"], "satirlar": [["1,3 GB"]], "id": "yeni"})
        self.assertTrue(await panel.OTURUM.hizli_dene(self.soz("bunu televizyonda göster")))
        g = await self.al(ws, "masa_gosterim", neden="istek")
        self.assertEqual([o["id"] for o in g["ogeler"]], ["yeni"], "önceki turun penceresi gitmez")
        await self.pencere({"islem": "ac", "pencere": {"tur": "metin", "metin": "tur dışı", "id": "dis"}})
        self.assertEqual([p["id"] for p in tv_kipi.gosterim_paketi(panel.PENCERELER, panel.PENCERE_AN, panel.PENCERE_TUR_NO)], ["dis"],
                         "turu bilinmeyen son pencere tek başına")

    async def test_soru_beklenirken_tamam_cevaptir(self):
        ws, s = await self.tv_baglan()
        await self.pencere({"islem": "ac", "pencere": {"tur": "metin", "metin": "x", "id": "m1"}, "tv": True})
        await self.al(ws, "masa_gosterim")
        panel.OTURUM.soylenen.ekle("Devam edeyim mi?", time.time(), time.time() + 1, soru=True)
        self.assertFalse(await panel.OTURUM.hizli_dene(self.soz("tamam")))
        self.assertTrue(await panel.OTURUM.hizli_dene(self.soz("televizyondakini kapat")), "açık söz her zaman kapatır")
        self.assertEqual(self.cumle(), "Televizyondakini kapattım.")

    async def test_konsolda_kapatilan_pencere_tvde_kapanir_yeni_tur_kapatmaz(self):
        ws, s = await self.tv_baglan()
        await self.tv_ucu()
        await self.pencere({"islem": "ac", "pencere": {"tur": "metin", "metin": "x", "id": "m1"}})
        await self.al(ws, "masa_gosterim")
        await self.pencere({"islem": "kapat", "id": "m1"})
        await self.al(ws, "masa_gosterim_kapat", hepsi=True)          # son pencere kapandı: pano kapanır
        await self.pencere({"islem": "ac", "pencere": {"tur": "metin", "metin": "y", "id": "m2"}})
        await self.al(ws, "masa_gosterim")
        self.assertEqual([o["id"] for o in panel.TV_GOSTERIM["ogeler"]], ["m2"])
        # yeniden bağlanan TV sayfası o anki gösterim kümesini yeniden alır
        ws2, _ = await self.tv_baglan()
        g = await self.al(ws2, "masa_gosterim", neden="yeniden")
        self.assertEqual(g["ogeler"][0]["id"], "m2")
        # 2026-12-02 gece: yeni tur gösterimi KAPATMAZ (konsolda pencereler de yeni turda kapanmaz; pencere.js'te tur kuralı yok)
        await panel.OTURUM.yayinla({"t": "kullanici", "metin": "yeni soru"})
        self.assertEqual([o["id"] for o in panel.TV_GOSTERIM["ogeler"]], ["m2"])
        self.assertTrue(panel.tv_gosterim_var())
        await self.sessiz(ws, "masa_gosterim_kapat")

    async def test_ayni_turda_uc_pencere_tvde_birlikte_kume_ve_yerlesim(self):
        """Gerçek kullanım (2026-12-02 gece): "iki üç pencere açtırıyorum ama TV'ye tek tablo tam ekran geliyor"; günlükte
        art arda "1 öğe (tablo)", "1 öğe (metin)". Her yeni pencere kümeye EKLENİR ve kümenin tamamı yerleşimiyle gider."""
        ws, s = await self.tv_baglan()
        await self.tv_ucu()
        tablo = {"tur": "tablo", "sutunlar": ["Sunucu", "CPU"], "satirlar": [["srv1", "14"], ["srv2", "9"]], "id": "t1", "baslik": "Yük"}
        await self.turda(tablo)
        g1 = await self.al(ws, "masa_gosterim")
        self.assertEqual(([o["id"] for o in g1["ogeler"]], g1["yerlesim"]["ad"], g1["odak"], g1["tam"]), (["t1"], "tek", ["t1"], True))
        await self.turda({"tur": "metin", "metin": "Kısa not.", "id": "m1"}, {"tur": "grafik", "grafik": "cubuk", "etiketler": ["a", "b"],
                                                                              "seriler": [{"ad": "x", "veri": [1, 2]}], "id": "g1"})
        await self.al(ws, "masa_gosterim", odak=["m1"])
        g3 = await self.al(ws, "masa_gosterim", odak=["g1"])
        self.assertEqual([o["id"] for o in g3["ogeler"]], ["t1", "m1", "g1"], "önceki pencereler kalır, açılış sırası")
        self.assertIn(g3["yerlesim"]["ad"], ("ana_iki", "uc_sutun"))
        self.assertEqual(sorted(g3["yerlesim"]["sahneler"][0]["ogeler"]), ["g1", "m1", "t1"])
        satir = [m for m in self.toplayici.satirlar if m.startswith("gösterim televizyona: 3 öğe")]
        self.assertTrue(satir and "yerleşim=" in satir[-1] and "(tablo,metin,grafik)" in satir[-1], satir)
        # konsolda bir pencere kapanınca kalan küme yeni yerleşimle gider
        await self.pencere({"islem": "kapat", "id": "m1"})
        g = await self.al(ws, "masa_gosterim", neden="kapat")
        self.assertEqual(([o["id"] for o in g["ogeler"]], g["yerlesim"]["ad"]), (["t1", "g1"], "yan_yana"))

    async def test_genis_tablo_tek_basina_digerleriyle_sirayla(self):
        ws, s = await self.tv_baglan()
        await self.tv_ucu()
        genis = {"tur": "tablo", "id": "t1", "baslik": "Haftalık program", "sutunlar": ["Gün", "Sabah", "Öğle", "Akşam"],
                 "satirlar": [["Pazartesi", "Yulaf ezmesi, yoğurt ve meyve", "Tavuk sote, bulgur pilavı", "Mercimek çorbası, salata"]] * 7}
        await self.turda(genis, {"tur": "metin", "metin": "Su: günde 2 litre.", "id": "m1"},
                         {"tur": "grafik", "grafik": "pasta", "etiketler": ["Protein", "Yağ", "Karb."], "seriler": [{"veri": [30, 25, 45]}], "id": "g1"})
        g = await self.al(ws, "masa_gosterim", odak=["g1"])
        y = g["yerlesim"]
        self.assertEqual(y["ad"], "sirali")
        self.assertEqual([(s["duzen"], s["ogeler"], s["tek_basina"]) for s in y["sahneler"]],
                         [("tek", ["t1"], True), ("yan_yana", ["m1", "g1"], False)])
        self.assertTrue(self.toplayici.var("yerleşim=sirali[tek(tablo) | yan_yana(metin,grafik)]"))

    async def test_hepsini_televizyonda_goster_acik_pencerelerin_tamami(self):
        ws, s = await self.tv_baglan()
        await self.turda({"tur": "tablo", "sutunlar": ["a"], "satirlar": [["1"]], "id": "eski"})
        await self.turda({"tur": "metin", "metin": "yeni", "id": "yeni1"}, {"tur": "metin", "metin": "yeni 2", "id": "yeni2"})
        self.assertTrue(await panel.OTURUM.hizli_dene(self.soz("bunu televizyonda göster")))
        g = await self.al(ws, "masa_gosterim", neden="istek")
        self.assertEqual([o["id"] for o in g["ogeler"]], ["yeni1", "yeni2"], "bunu: son turun pencereleri (H3)")
        self.assertTrue(await panel.OTURUM.hizli_dene(self.soz("hepsini televizyonda göster")))
        self.assertEqual(self.cumle(), "3 pencerenin hepsini televizyona yansıttım.")
        g = await self.al(ws, "masa_gosterim", neden="istek")
        self.assertEqual([o["id"] for o in g["ogeler"]], ["eski", "yeni1", "yeni2"])
        self.assertTrue(await panel.OTURUM.hizli_dene(self.soz("bunu televizyonda göster")))
        g = await self.al(ws, "masa_gosterim", neden="istek")
        self.assertEqual([o["id"] for o in g["ogeler"]], ["yeni1", "yeni2"], "bunu kümeyi değiştirir (eski kalkar)")

    async def test_en_eski_pencere_dusunce_tvden_kalkar_sure_dolunca_kapanir(self):
        ws, s = await self.tv_baglan()
        await self.tv_ucu()
        self.yama("PENCERE_EN_COK", 2)
        for k in ("a", "b"):
            await self.pencere({"islem": "ac", "pencere": {"tur": "metin", "metin": k, "id": k}})
        await self.al(ws, "masa_gosterim", odak=["b"])
        await panel.ses_ucu_ayarla("cihaz", "sinama", {"tur": "konsol", "ws": self.konsol})
        await self.pencere({"islem": "ac", "pencere": {"tur": "metin", "metin": "c", "id": "c"}})   # televizyona gitmez, "a" düşer
        g = await self.al(ws, "masa_gosterim", neden="kapat")
        self.assertEqual([o["id"] for o in g["ogeler"]], ["b"])
        # MAESTRO_TV_GOSTERIM_DK (30) boyunca değişmeyen küme kalkar; konsolda pencere açık kalır
        panel.TV_GOSTERIM["an"] = time.time() - 31 * 60
        self.assertFalse(panel.tv_gosterim_var())
        await panel.tv_gosterim_suresi_denetle()
        await self.al(ws, "masa_gosterim_kapat", hepsi=True, neden="sure")
        self.assertIn("b", panel.PENCERELER)
        # küme boşken bağlanan sayfa kapanış alır (panel yeniden başladıysa bayat pano kalmaz)
        ws2, _ = await self.tv_baglan()
        await self.al(ws2, "masa_gosterim_kapat", hepsi=True, neden="yeniden")


class RutinYapiTasi(SesUcuTemel):
    async def test_rutinin_ses_ucu_adimi_sirasinda_yurur(self):
        ws, s = await self.tv_baglan()
        with open(os.path.join(self.rutin_dizin, "film_gecesi.json"), "w", encoding="utf-8") as f:
            json.dump({"ad": "film_gecesi", "baslik": "Film gecesi", "tetik": ["film gecesi"],
                       "adimlar": [{"tur": "ses_ucu", "hedef": "televizyon"}, {"tur": "soyle", "metin": "İyi seyirler."}]}, f)
        self.assertTrue(await panel.OTURUM.hizli_dene(self.soz("film gecesi", sesli=True)))
        self.assertTrue(panel.OTURUM.ses_ucu.televizyon())
        self.assertEqual(self.cumle(), "İyi seyirler.")
        b, _ = await self.tv_ses(ws)
        self.assertEqual(b["soz"], panel.sese_metni("İyi seyirler."), "rutinin sözü yeni ses ucundan (televizyon)")
        self.assertEqual(self.konsol_sesleri(), [], "karşılamasız adım: televizyonda ayrıca karşılama yok")


if __name__ == "__main__":
    unittest.main()
