# -*- coding: utf-8 -*-
"""Doğal konuşma (2026-12-01; sunucu/pi/panel/panel.py + sese_hazirla.py + ara_soz.py, belgeler/arastirma/dogal-konusma.md):
- sese hazırlama: bağlantı ve kimlik sese gitmez, konsol metni (altyazı) değişmez, isabet sayaçları tur günlüğünde;
  kapatma anahtarı; ses başlığında söylenen metin ve soru işareti
- iki kanal: [[EKRAN]] bloğu sese gitmez (parça sınırında bölünse de); Ana PC penceresine kart, altyazı bloksuz; SENSEI
  turunda tur sonunda Slack'e tek kompakt mesaj (anahtar maskeli) ya da bildirim; yalnız blok/kod yazılırsa tek cümle
- kesinti: çalma konumuyla duyulan yere kadar kırpma, sonraki söze "söylenmemiş kısım" notu (bir kez), ölçüm (tur satırı ya
  da tur bittikten sonra gelen bildirim için ek satır); araya girme kısma / geri açma sayaçları; araya girme ayarı
Claude süreci, ElevenLabs ve bildirim taklit edilir.

Çalıştırma:  python -m unittest test_panel_konusma -v   (sunucu/posta içinde)
"""
import asyncio
import json
import os
import sys
import time
import unittest

import aiohttp

BURA = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BURA)
sys.path.insert(0, os.path.join(BURA, "..", "pi", "panel"))
import panel  # noqa: E402
import masa  # noqa: E402
import sese_hazirla  # noqa: E402
from test_panel_kararlilik import GunlukTemel  # noqa: E402
from test_panel_kaynak import SENSEI  # noqa: E402


class KonusmaTemel(GunlukTemel):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        panel.OTURUM.son_tts, panel.OTURUM.kesinti = None, None
        self.addCleanup(setattr, panel.OTURUM, "son_tts", None)
        self.addCleanup(setattr, panel.OTURUM, "kesinti", None)

    def sesler(self):
        return [t for _, t in self.http.istekler]

    async def sesli_tur(self, soz="durum", **k):
        m = self.kuyruktan(self.soz(soz, sesli=True, **k))
        await panel.OTURUM.gonder(m)
        return m

    def turlar(self):
        return [s for s in self.satirlar() if not s.get("ek")]

    def ekler(self):
        return [s for s in self.satirlar() if s.get("ek")]

    async def masa_metinleri(self, ws, sure=0.4):
        """Masa bağlantısına gelen metin iletileri (kısa süre boyunca)."""
        gelen, son = [], time.monotonic() + sure
        while time.monotonic() < son:
            try:
                m = await ws.receive(timeout=max(0.02, son - time.monotonic()))
            except asyncio.TimeoutError:
                break
            if m.type == aiohttp.WSMsgType.TEXT:
                gelen.append(json.loads(m.data))
        return gelen


class SeseHazirlama(KonusmaTemel):
    async def test_baglanti_ve_kimlik_sese_gitmez_altyazi_ozgun(self):
        await self.sesli_tur("panelin adresi ve SENSEI'nin kimliği")
        metin = "Panelin adresi https://maestro.ornek.com/ajan/liste. SENSEI ajanının kimliği aj_000000000003. "
        await self.metin(metin)
        await self.bitir()
        hepsi = " ".join(self.sesler())
        for yasak in ("https", "aj_000", "/ajan", "he te te pe"):
            self.assertNotIn(yasak, hepsi)
        self.assertIn("maestro nokta ornek nokta com bağlantısı ekranda", hepsi)
        self.assertIn("kimliği ekranda", hepsi)
        self.assertEqual("".join(o["metin"] for o in self.yayin("delta")), metin, "konsol metni (altyazı) değişmez")
        s = self.turlar()[-1]
        self.assertEqual((s["norm_isabet"]["url"], s["norm_isabet"]["kimlik"]), (1, 1))
        self.assertGreater(s["konusma_sn"], 0)
        self.assertNotIn("maestro.ornek.com", json.dumps(s), "günlüğe metin yazılmaz")
        basliklar = self.konsol.sesler()
        self.assertEqual([b["soz"] for b in basliklar], self.sesler(), "ses başlığında sese giden metin (sayfanın yankı denetimi)")

    async def test_kapatma_anahtari(self):
        self.ayar["MAESTRO_SESE_HAZIRLA"] = "0"
        await self.sesli_tur()
        await self.metin("Toplam 3 kayıt https://x.com/a adresinde. ")
        await self.bitir()
        self.assertEqual(self.sesler(), ["Toplam 3 kayıt https://x.com/a adresinde."], "eski davranış: yalnız seslendirilecek")
        self.assertNotIn("norm_isabet", self.turlar()[-1])

    async def test_soru_basligi(self):
        await self.sesli_tur()
        await self.metin("Dosyayı sildim, patron. Yedeği de alayım mı? ")
        await self.bitir()
        b = self.konsol.sesler()
        self.assertEqual([x.get("soru", False) for x in b], [False, True])

    async def test_hizli_yol_cumlesi_de_suzulur(self):
        self.komut_yanit["liste"] = (0, {"tamam": True, "liste": [{"id": 3, "tur": "zamanlayici", "etiket": "çay", "kalan_sn": 250,
                                                                     "sonraki_utc": time.time() + 250}]}, "")
        self.assertTrue(await panel.OTURUM.hizli_dene(self.soz("kaç dakika kaldı", sesli=True)))
        self.assertEqual(self.sesler(), ["Çay için dört dakika on saniye kaldı."])


class Ekran(KonusmaTemel):
    async def test_konsol_turunda_blok_bolunse_de_sese_gitmez(self):
        await self.sesli_tur()
        for p in ("Bağlantıyı ekrana gönderdim. [[EK", "RAN]]https://x.com/a/b[[/EKR", "AN]] Başka bir isteğiniz var mı? "):
            await self.metin(p)
        await self.bitir()
        self.assertEqual(self.sesler(), ["Bağlantıyı ekrana gönderdim.", "Başka bir isteğiniz var mı?"])
        self.assertIn("[[EKRAN]]https://x.com/a/b[[/EKRAN]]", "".join(o["metin"] for o in self.yayin("delta")),
                      "konsol özgün metni alır (etiketleri sayfa kaldırır)")
        self.assertEqual(self.turlar()[-1]["ekran"], 1)

    async def test_yalniz_blok_yazilirsa_tek_kisa_cumle(self):
        await self.sesli_tur()
        await self.metin("[[EKRAN]]https://x.com/a[[/EKRAN]]")
        await self.bitir()
        self.assertEqual(self.sesler(), ["Ayrıntıyı ekrana bıraktım."])

    async def test_kod_bloklari_turda_bir_kez_soylenir(self):
        await self.sesli_tur()
        await self.metin("```\nls -la\n```")
        await self.arac("tu1")
        await self.metin("```\npwd\n```")
        await self.bitir()
        self.assertEqual(self.sesler(), ["Ayrıntıyı ekrana bıraktım."], "arka arkaya kırpılanlar için en çok bir kez")

    async def test_ana_pc_penceresinde_kart_ve_bloksuz_altyazi(self):
        ws, _ = await self.masa_baglan()
        await self.yolla(ws, t="kullanici", metin="panelin adresi ne", sesli=True)
        await panel.OTURUM.gonder(await self.soz_al())
        for p in ("Bağlantıyı ekrana gönderdim. [[EK", "RAN]]https://maestro.ornek.com/x[[/EKR", "AN]] Tamam mı?"):
            await self.metin(p)
        await self.bitir()
        gelen = await self.masa_metinleri(ws)
        kartlar = [o for o in gelen if o.get("t") == "masa_ekran"]
        self.assertEqual([k["metin"] for k in kartlar], ["https://maestro.ornek.com/x"])
        altyazi = "".join(o.get("metin", "") for o in gelen if o.get("t") == "delta")
        self.assertEqual(altyazi, "Bağlantıyı ekrana gönderdim.  Tamam mı?", "masa altyazısı EKRAN bloğunu içermez")

    async def test_ana_pc_penceresinde_suzgecin_gizledikleri_karta(self):
        ws, _ = await self.masa_baglan()
        await self.yolla(ws, t="kullanici", metin="kimlik ne", sesli=True)
        await panel.OTURUM.gonder(await self.soz_al())
        await self.metin("Kimlik aj_000000000003. ")
        await self.bitir()
        kartlar = [o for o in await self.masa_metinleri(ws) if o.get("t") == "masa_ekran"]
        self.assertEqual([k["metin"] for k in kartlar], ["aj_000000000003"], "\"ekranda\" dendiyse ekranda olmalı")

    async def sensei_turu(self):
        ws, _ = await self.sensei_baglan()
        await self.yolla(ws, t="kullanici", metin="panelin adresi ne", sesli=True)
        await panel.OTURUM.gonder(await self.soz_al())
        return ws

    async def test_sensei_turunda_slack_e_tek_mesaj_anahtar_maskeli(self):
        q = self.slack_dinle()
        await self.sensei_turu()
        await self.metin("Bağlantıyı Slack'e yazdım. [[EKRAN]]https://x.com/a sk-live-9f8e7d6c5b4a3f2e1d0c[[/EKRAN]] Kimlik aj_000000000003. ")
        await self.bitir()
        olaylar = [v for o, v in self.bosalt(q) if o == "ekran"]
        self.assertEqual(len(olaylar), 1, "tek kompakt mesaj")
        m = olaylar[0]["metin"]
        self.assertIn("https://x.com/a", m)
        self.assertIn("aj_000000000003", m)
        self.assertNotIn("sk-live-9f8e7d6c5b4a3f2e1d0c", m, "anahtar Slack'e tam yazılmaz")
        self.assertEqual(olaylar[0]["etiket"], "SENSEI")
        self.assertIn("Kimlik Slack'te.", self.sesler(), "SENSEI turunda ayrıntının yeri Slack")
        self.assertEqual(self.turlar()[-1]["ekran_kanal"], "slack")

    async def test_ayrintinin_yeri_modele_soylenir_yanlis_yer_sozu_seste_duzelir(self):
        """Gerçek denemede (2026-12-01) SENSEI turunda içerik Slack'e gittiği hâlde sesle "ekrana yazdım" denmişti: panel turun
        başında yeri etiketle söyler, model yine "ekrana" yazarsa sese giden cümle düzeltilir; konsol metni değişmez."""
        q = self.slack_dinle()
        await self.sensei_turu()
        self.assertTrue(self.icerik()[-1].startswith("[sesli][SENSEI][SENSEI'ye][ayrıntı:Slack] "), self.icerik()[-1])
        metin = "Bağlantıyı ekrana yazdım. [[EKRAN]]https://x.com/a[[/EKRAN]] Ayrıntılar ekranda. "
        await self.metin(metin)
        await self.bitir()
        self.assertEqual(self.sesler(), ["Bağlantıyı Slek'e yazdım.", "Ayrıntılar Slek'te."], "Slack okunuş sözlüğünden (Slek)")
        self.assertEqual("".join(o["metin"] for o in self.yayin("delta")), metin, "konsol metni değişmez")
        self.assertEqual(self.turlar()[-1]["norm_isabet"]["yer_duzeltme"], 2)
        self.assertEqual(len([v for o, v in self.bosalt(q) if o == "ekran"]), 1, "blok gerçekten Slack'e gitti")

    async def test_ekranli_turda_etiket_yok_ekrana_sozu_kalir(self):
        await self.sesli_tur("panelin adresi ne")
        self.assertEqual(self.icerik()[-1], "[sesli] panelin adresi ne", "konsol turunda yer etiketsiz: ekran")
        await self.metin("Bağlantıyı ekrana yazdım. [[EKRAN]]https://x.com/a[[/EKRAN]] ")
        await self.bitir()
        self.assertEqual(self.sesler(), ["Bağlantıyı ekrana yazdım."])
        ws, _ = await self.masa_baglan()
        # mikrofon kapısı (2026-12-02): konsolun az önceki sesi masanın sözünü yutmasın (kuyruk payı yok, söz şimdi)
        self.ayar["MAESTRO_SES_KAPI_KUYRUK_MS"] = "0"
        await asyncio.sleep(0.05)
        await self.yolla(ws, t="kullanici", metin="kimlik ne", sesli=True, soz_once_ms=[0, 0])
        await panel.OTURUM.gonder(await self.soz_al())
        self.assertNotIn("[ayrıntı:", self.icerik()[-1], "Ana PC penceresi ekranlıdır")
        await self.bitir()

    async def test_yazili_turda_yer_etiketi_yok(self):
        ws, _ = await self.sensei_baglan()
        await self.yolla(ws, t="kullanici", metin="disk ne durumda", sesli=False)
        await panel.OTURUM.gonder(await self.soz_al())
        self.assertNotIn("[ayrıntı:", self.icerik()[-1], "EKRAN bloğu yalnız sesli turda")
        await self.bitir()

    async def test_sensei_turunda_dinleyici_yoksa_bildirim(self):
        await self.sensei_turu()
        await self.metin("Kimlik aj_000000000003. ")
        await self.bitir()
        await self.bekle_kosul(lambda: any(b["baslik"] == "Maestro · ayrıntı" for b in self.bildirimler))
        self.assertTrue(next(b for b in self.bildirimler if b["baslik"] == "Maestro · ayrıntı")["zorla"])
        self.assertIn("Kimlik konsolda.", self.sesler())

    async def test_ekran_slack_kapali(self):
        self.ayar["MAESTRO_EKRAN_SLACK"] = "0"
        q = self.slack_dinle()
        await self.sensei_turu()
        await self.metin("[[EKRAN]]https://x.com/a[[/EKRAN]]Bağlantı orada. ")
        await self.bitir()
        self.assertFalse([v for o, v in self.bosalt(q) if o == "ekran"])
        await self.bekle_kosul(lambda: any(b["baslik"] == "Maestro · ayrıntı" for b in self.bildirimler))

    async def test_slack_turunda_etiketler_atilir(self):
        f = asyncio.get_running_loop().create_future()
        await panel.OTURUM.gonder(self.kuyruktan({"metin": "adres?", "sesli": False, "ekler": [], "slack": {"kanal": "D1", "ts": "1.1"}, "gelecek": f}))
        await panel.OTURUM.isle({"type": "assistant", "message": {"content": [{"type": "text", "text": "Adres: [[EKRAN]]https://x.com/a[[/EKRAN]]"}]}})
        await self.bitir()
        self.assertEqual((await f)["metin"], "Adres: \nhttps://x.com/a")


class Kesinti(KonusmaTemel):
    METIN = "Birinci cümle burada bitiyor. İkinci cümle de burada bitiyor. Üçüncü cümle hiç duyulmadı. "

    async def test_konumlu_kesinti_notu_ve_ek_satir(self):
        await self.sesli_tur()
        await self.metin(self.METIN)
        await self.bitir()
        self.assertEqual([b["sira"] for b in self.konsol.sesler()], [0, 1, 2])
        self.assertEqual(len(self.turlar()), 1, "tur satırı ses bitmeden yazıldı")
        konum = panel.OTURUM.kes_bildir(self.konsol, {"t": "kes", "sira": 1, "oran": 0.5, "tepki_ms": 180, "erken": False, "neden": "soz"})
        self.assertEqual(konum, (1, 0.5))
        await panel.OTURUM.gonder(self.kuyruktan(self.soz("devam et", sesli=True)))
        self.assertTrue(self.icerik()[-1].endswith('[patron sözünü kesti; söylenmemiş kısım: "de burada bitiyor. Üçüncü cümle hiç duyulmadı."]'),
                        self.icerik()[-1])           # beş sözcüklü cümlenin yarısı (iki sözcük) duyuldu
        ek = self.ekler()
        self.assertEqual(len(ek), 1, "tur bittikten sonra gelen kesinti ek satırda")
        self.assertEqual((ek[0]["kesinti"], ek[0]["tepki_ms"], ek[0].get("erken_kesme", False)), (1, 180, False))
        self.assertEqual(ek[0]["ts"], self.turlar()[0]["ts"], "ek satır turuna ts ile bağlanır")
        await self.bitir()
        await panel.OTURUM.gonder(self.kuyruktan(self.soz("başka")))
        self.assertNotIn("sözünü kesti", self.icerik()[-1], "not bir kez gider")

    async def test_ms_ile_konum(self):
        await self.sesli_tur()
        await self.metin(self.METIN)
        await self.bitir()
        tts = panel.OTURUM.son_tts["tts"]
        sure = tts.kayit[0]["sn"]
        self.assertEqual(tts.konum(0, None, sure * 1000 / 2), (0, 0.5))
        self.assertIsNone(tts.konum(9), "bilinmeyen sıra")

    async def test_tur_surerken_konumsuz_kesinti(self):
        await self.sesli_tur()
        await self.metin("İlk cümle seslendirildi burada. ")
        await self.bekle_kosul(lambda: self.sesler())
        panel.OTURUM.kes_bildir(self.konsol, {"t": "kes"})       # eski istemci (SENSEI): konumsuz
        await self.metin("Bu cümle kesintiden sonra geldi. ")
        await self.bitir()
        self.assertEqual(self.sesler(), ["İlk cümle seslendirildi burada."], "kesintiden sonra seslendirme yok")
        s = self.turlar()[-1]
        self.assertEqual((s["iptal"], s["kesinti"]), ("kesildi", 1))
        await panel.OTURUM.gonder(self.kuyruktan(self.soz("ne diyordun")))
        self.assertIn('söylenmemiş kısım: "Bu cümle kesintiden sonra geldi."', self.icerik()[-1])

    async def test_eski_kesinti_notu_yok(self):
        self.yama("KESINTI_NOTU_SN", -1)
        await self.sesli_tur()
        await self.metin(self.METIN)
        await self.bitir()
        panel.OTURUM.kes_bildir(self.konsol, {"t": "kes", "sira": 0, "oran": 0.0})
        await panel.OTURUM.gonder(self.kuyruktan(self.soz("devam")))
        self.assertNotIn("sözünü kesti", self.icerik()[-1])

    async def test_araya_kisma_geri_acma_ek_satiri(self):
        await self.sesli_tur()
        await self.metin(self.METIN)
        await self.bitir()
        for o in ("kis", "ac", "kis", "bilinmeyen"):
            panel.OTURUM.araya_bildir(o)
        panel.OTURUM.ek_yaz()
        ek = self.ekler()[-1]
        self.assertEqual((ek["kisma"], ek["geri_acma"]), (2, 1))
        self.assertNotIn("kesinti", ek)

    async def test_masadan_kes_ve_araya_iletisi(self):
        ws, _ = await self.masa_baglan()
        await self.yolla(ws, t="kullanici", metin="durum", sesli=True)
        await panel.OTURUM.gonder(await self.soz_al())
        await self.metin(self.METIN)
        await self.bitir()
        await self.yolla(ws, t="araya", olay="kis")
        await self.yolla(ws, t="kes", sira=2, oran=0.0, tepki_ms=250)
        await self.bekle_kosul(lambda: panel.OTURUM.kesinti is not None)
        self.assertEqual(panel.OTURUM.son_tts["ek"]["kisma"], 1)
        self.assertTrue(panel.OTURUM.kesildi)

    async def test_araya_ayari_masada_ve_konsolda(self):
        _, d = await self.masa_baglan()
        self.assertEqual(d["araya"]["kip"], "hitap")       # 2026-12-02 akşam varsayılanı (sahibinin kararı)
        self.assertIn("tamam", d["araya"]["dur_hitap"], "hitap kuralının durdurma listesi")
        self.assertIn("dur", d["araya"]["kesme"])
        self.assertIn("hı hı", d["araya"]["geri_bildirim"])
        self.assertEqual(d["araya"]["sure"]["ilk_koruma_ms"], 3000, "ilk koruma varsayılan üç saniye")
        self.assertIn("dur", d["araya"]["durdur"])
        self.ayar["MAESTRO_ARAYA_GIRME"] = "eski"
        self.ayar["MAESTRO_ARAYA_ILK_SN"] = "2,5"
        async with self.c.ws_connect("/ws") as ws:
            gelen = [json.loads((await ws.receive(timeout=5)).data) for _ in range(7)]
        a = next(o for o in gelen if o["t"] == "araya_ayar")
        self.assertEqual(a["araya"]["kip"], "eski")
        self.assertEqual(a["araya"]["sure"]["ilk_koruma_ms"], 2500, "ayar ops.env'den (MAESTRO_ARAYA_ILK_SN)")

    async def test_kendiliginden_turda_ara_soz_yok(self):
        self.ayar["MAESTRO_ARA_ESIK"] = "arac=0,yavas=0,hala=0,uzadi=0"
        panel.OTURUM.son_sesli = True
        await panel.OTURUM.isle({"type": "stream_event", "event": {"type": "message_start"}})
        self.assertTrue(panel.OTURUM.t["kendiliginden"])
        self.assertIsNone(await panel.OTURUM.ara_soz_dene(panel.OTURUM.t))
        await self.bitir()


class SessizGec(KonusmaTemel):
    """2026-12-02 gece: kendi önceki sözünün yankısı gibi görünen söze Maestro [[SESSIZ]] yanıtı verir; panel ne ses ne
    altyazı üretir (sahibi: "durduk yere TV yankısını duydu, 'bu TV yankısı' dedi")."""

    def test_isaret_durumu(self):
        self.assertEqual([masa.sessiz_durumu(x) for x in ("", "[[SES", "[[SESSIZ]]", " [[SESSIZ]]\n", "[[SESSIZ]] Tamam.", "Tamam", "[a")],
                         ["olasi", "olasi", "tam", "tam", "fazla", "degil", "degil"])

    async def test_yalniz_isaret_hicbir_sey_uretmez(self):
        await self.sesli_tur()
        for p in ("[[SES", "SIZ", "]]"):
            await self.metin(p)
        await panel.OTURUM.isle({"type": "assistant", "message": {"content": [{"type": "text", "text": "[[SESSIZ]]"}]}})
        await self.bitir()
        self.assertEqual(self.sesler(), [], "seslendirilmez")
        self.assertEqual("".join(o["metin"] for o in self.yayin("delta")), "", "altyazı/konsol metni yok")
        self.assertFalse(any(o.get("t") == "asistan" and "SESSIZ" in o.get("metin", "") for o in panel.OTURUM.gecmis))
        self.assertTrue(self.toplayici.var("sessiz geç"))

    async def test_isaret_degilse_tutulan_metin_akar(self):
        await self.sesli_tur()
        for p in ("[", "1] numaralı kayıt hazır."):
            await self.metin(p)
        await self.bitir()
        self.assertEqual("".join(o["metin"] for o in self.yayin("delta")), "[1] numaralı kayıt hazır.")
        self.assertTrue(self.sesler())

    async def test_isaretten_sonra_metin_varsa_isaret_atilir(self):
        await self.sesli_tur()
        await self.metin("[[SESSIZ]] Buradayım.")
        await self.bitir()
        self.assertEqual("".join(o["metin"] for o in self.yayin("delta")), "Buradayım.")


class GirdiIsareti(KonusmaTemel):
    """2026-12-13: Maestro iki sesli yanıtının başına girdinin işaretini ("[sesli]") yazdı; işaret konsolda göründü ve sese gitti
    (sahibi "olmayan bir ses etiketi" sandı). Yanıt bloğunun başındaki panel işaretleri yazı (konsol, masa altyazısı, geçmiş,
    bildirim, Slack) ve ses yolundan atılır; ortadaki köşeli metne, koda ve ses etiketine dokunulmaz."""

    def delta(self):
        return "".join(o["metin"] for o in self.yayin("delta"))

    async def test_bolunmus_isaret_konsol_ses_gecmis_ve_bildirimden_atilir(self):
        await self.sesli_tur()
        for p in ("[ses", "li] Yayınladım, ", "kayıt hazır. "):
            await self.metin(p)
        self.assertEqual(panel.OTURUM.t["metin"], "Yayınladım, kayıt hazır. ", "yanıt bildiriminin kaynağı da işaretsiz")
        await panel.OTURUM.isle({"type": "assistant", "message": {"content": [{"type": "text", "text": "[sesli] Yayınladım, kayıt hazır. "}]}})
        await self.bitir()
        self.assertEqual(self.delta(), "Yayınladım, kayıt hazır. ")
        self.assertEqual(self.sesler(), ["Yayınladım, kayıt hazır."])
        self.assertEqual([o["metin"] for o in panel.OTURUM.gecmis if o.get("t") == "asistan"][-1], "Yayınladım, kayıt hazır. ")

    async def test_ortadaki_isaret_ve_kod_dokunulmaz(self):
        await self.sesli_tur()
        await self.metin("Tamam, yayınladım. Girdide [sesli] yazıyordu; `[sesli]` kodda. ")
        await self.bitir()
        self.assertEqual(self.delta(), "Tamam, yayınladım. Girdide [sesli] yazıyordu; `[sesli]` kodda. ")
        self.assertEqual(self.sesler()[0], "Tamam, yayınladım.")

    async def test_arac_sonrasi_blok_basi_da_yanit_basidir(self):
        await self.sesli_tur()
        await self.metin("Takvime bakıyorum. ")
        await self.arac("tu1")
        await self.blok()
        await self.metin("[sesli] ")
        await self.metin("Yarın boş görünüyor, patron. ")
        await self.bitir()
        self.assertEqual(self.delta(), "Takvime bakıyorum. Yarın boş görünüyor, patron. ")
        self.assertFalse([s for s in self.sesler() if "sesli" in s], self.sesler())

    async def test_yalniz_yarim_isaret_turu_kaybolmaz(self):
        await self.sesli_tur()
        await self.metin("[ses")
        await self.bitir()
        self.assertEqual(self.delta(), "[ses", "işaret olmadığı anlaşılan kısa yanıt olduğu gibi akar")

    async def test_masa_altyazisi_ve_kume_panelin_urettigi_isaretleri_kapsar(self):
        ws, _ = await self.masa_baglan()
        await self.yolla(ws, t="kullanici", metin="saat kaç", sesli=True)
        await panel.OTURUM.gonder(await self.soz_al())
        icerik = self.icerik()[-1]
        self.assertRegex(icerik, r"^\[sesli\]\[[^\]]+\] saat kaç$")
        self.assertEqual(panel.OTURUM.t["girdi_suz"].sil(icerik), "saat kaç",
                         "turun kümesi, panelin bu turda sözün başına koyduğu işaretlerin hepsini içerir")
        bas = icerik[:-len(" saat kaç")]
        await self.metin(bas[:9])
        await self.metin(bas[9:] + " Saat on dört otuz, toplantı yok. ")
        await self.bitir()
        altyazi = "".join(o.get("metin", "") for o in await self.masa_metinleri(ws) if o.get("t") == "delta")
        self.assertEqual(altyazi, "Saat on dört otuz, toplantı yok. ")
        self.assertEqual(self.sesler(), ["Saat on dört otuz, toplantı yok."])

    def test_kume_sabitler_ve_turun_girdisi(self):
        """Gözden geçirme (2026-12-13): cihaz adları her tura girince yazılı konsol turunda "[Ana PC] açık" siliniyordu. Sabitler her
        zaman; cihaz adı ve [SENSEI'ye] yalnız turun girdisinde varsa."""
        k = sese_hazirla.isaret_kumesi(panel.girdi_isaretleri())
        self.assertEqual(k, frozenset({"[sesli]", "[slack]", "[sensei bağlı değil]", "[ayrıntı:slack]", "[ayrıntı:konsol]"}))
        k = sese_hazirla.isaret_kumesi(panel.girdi_isaretleri("[sesli][Salon TV ekranı][SENSEI'ye][ayrıntı:konsol]"))
        self.assertTrue({"[salon tv ekranı]", "[sensei'ye]"} <= k)
        self.assertNotIn("[ana pc]", k, "girdide olmayan cihaz adı girmez")
        k = sese_hazirla.isaret_kumesi(panel.girdi_isaretleri("[sesli][Pause][x]"))
        self.assertFalse({"[pause]", "[x]"} & k, "ses etiketiyle aynı ad ve tek harf girmez")

    async def tur(self, yanit, girdi="durum", sesli=False, **k):
        """Tek tur; yalnız bu turun konsol deltası ve sese gidenleri."""
        d0, s0 = len(self.yayin("delta")), len(self.sesler())
        await panel.OTURUM.gonder(self.kuyruktan(self.soz(girdi, sesli=sesli, **k)))
        await self.metin(yanit)
        await self.bitir()
        return "".join(o["metin"] for o in self.yayin("delta")[d0:]), self.sesler()[s0:]

    async def test_yazili_konsol_turunda_cihaz_adi_baglanti_ve_iki_nokta_degismez(self):
        for yanit in ("[Ana PC] açık, [SENSEI] kapalı. ", "[Ana PC](https://x.com/ana) penceresi açık. ", "[Slack]: kanal sessiz. ",
                      "[SENSEI'ye] diye başlayan söz SENSEI'ye gider. "):
            with self.subTest(yanit=yanit):
                self.assertEqual((await self.tur(yanit))[0], yanit)

    async def test_sesli_turda_baglanti_ve_iki_nokta_degismez_yazi_ve_ses(self):
        for yanit in ("[Slack](https://slack.com/x) kanalına yazdım. ", "[Slack]: kanal sessiz. ", "[sesli][Slack](https://slack.com/x) bağlantı. "):
            with self.subTest(yanit=yanit):
                delta, ses = await self.tur(yanit, sesli=True)
                self.assertEqual(delta, yanit)
                self.assertEqual(ses, [panel.sese_metni(yanit.strip())], "ses de işaretsiz süzülmemiş metinle aynı")
        self.assertNotEqual(panel.sese_metni("[Slack](https://slack.com/x) kanalına yazdım."), panel.sese_metni("(https://slack.com/x) kanalına yazdım."),
                            "bozulan bağlantı sesi de değiştirirdi")

    async def test_girdideki_isaretler_atilir(self):
        ws, _ = await self.sensei_baglan()
        await self.yolla(ws, t="kullanici", metin="saat kaç", sesli=True)
        await panel.OTURUM.gonder(await self.soz_al())
        self.assertTrue(self.icerik()[-1].startswith("[sesli][SENSEI]"), self.icerik()[-1])
        await self.metin("[sesli][SENSEI] Tamam. [Ana PC] açık. ")
        await self.bitir()
        self.assertEqual(self.delta(), "Tamam. [Ana PC] açık. ")

    async def test_girdide_olmayan_cihaz_adi_kalir(self):
        ws, _ = await self.masa_baglan()                                        # Ana PC penceresi: girdisi [sesli][Ana PC]
        await self.yolla(ws, t="kullanici", metin="saat kaç", sesli=True)
        await panel.OTURUM.gonder(await self.soz_al())
        self.assertTrue(self.icerik()[-1].startswith("[sesli][Ana PC]"), self.icerik()[-1])
        await self.metin("[SENSEI] şu an kapalı. ")
        await self.bitir()
        self.assertEqual(self.delta(), "[SENSEI] şu an kapalı. ", "SENSEI ajan listesinde ama bu turun girdisinde değil")

    async def test_ajan_listesinde_olmayan_masa_kaynaginin_etiketi_atilir(self):
        """Ajan listesinde olmayan masa kaynağının etiketi (kimliği) turun girdisinden geldiği için kümededir."""
        ajan = "aj_00000000abcd"
        self.assertNotIn(ajan, [a.get("id") for a in panel.AG["liste"]])
        d0 = len(self.yayin("delta"))
        await panel.OTURUM.gonder(self.kuyruktan(self.soz("saat kaç", sesli=True, ajan=ajan)))
        icerik = self.icerik()[-1]
        self.assertTrue(icerik.startswith("[sesli][%s]" % ajan), icerik)
        await self.metin(icerik[:-len(" saat kaç")] + " Saat on dört otuz. ")
        await self.bitir()
        self.assertEqual("".join(o["metin"] for o in self.yayin("delta")[d0:]), "Saat on dört otuz. ")

    def test_konsol_kurali_ses_etiketi_ve_isaret_maddesi(self):
        """2026-12-13: aynı oturumdaki beş sesli turda hiç ses etiketi yoktu ve [sesli] yanıta yazıldı. Kural (oturumun sistem
        istemine eklenen KONSOL_KURALI) ses etiketini ve girdi işaretini tek maddede söyler; kısa kalır (token)."""
        k = panel.KONSOL_KURALI
        madde = next(s for s in k.split("\n") if s.startswith("- [sesli] yanıtta duygu"))
        for parca in ("İngilizce ses etiketleri", "[thoughtful]", "[short pause]", "[excited]", "en çok beş", "[[EKRAN]]", "girdinin işaretidir"):
            self.assertIn(parca, madde)
        self.assertTrue(all(sese_hazirla.ses_etiketi_mi(e) for e in ("thoughtful", "short pause", "excited")), "örnekler izin listesinde")
        self.assertLessEqual(len(madde), 300, "madde kısa")
        self.assertLessEqual(len(k), 5400, "kural metni şişmedi (2026-12-13: 5017 → 5306 karakter)")


class BildirimDuzMetni(unittest.TestCase):
    """4. aşama Paket G: yanıt bildiriminin düz metni (Oturum tur sonu: seslendirilecek(etiketsiz(metin))[-180:]) yanıt sonu ```oneri
    bloğunu taşımaz; son 180 karakter öneri satırlarıyla dolmaz."""

    def test_hitap_virgulu_seste_duraksatmaz(self):
        """2026-12-23: hitap "Efendim"; virgülü yazıda kalır, sese gitmez (eski "patron" da aynı)."""
        for ham, ses in (("Yedek tamam, efendim.", "Yedek tamam efendim."), ("Efendim, disk doldu.", "Efendim disk doldu."),
                         ("Geldim efendim; buradayım.", "Geldim efendim. buradayım."), ("Yedek tamam, patron.", "Yedek tamam patron.")):
            self.assertEqual(panel.seslendirilecek(ham), ses)
        self.assertIn('"Efendim" hitabını', panel.KONSOL_KURALI)
        self.assertNotIn('"patron" hitabını', panel.KONSOL_KURALI)

    def test_oneri_bildirime_girmez(self):
        m = "Rapor hazır, ayrıntılar tabloda.\n\n```oneri\nTabloyu Excel olarak ver\nGeçen ayla karşılaştır\n```"
        self.assertEqual(panel.seslendirilecek(sese_hazirla.etiketsiz(m))[-180:], "Rapor hazır, ayrıntılar tabloda.")


if __name__ == "__main__":
    unittest.main()
