# -*- coding: utf-8 -*-
"""Etkin uç: konuşma ve dinleme aynı cihazda, aynı anda yalnız bir cihaz dinler (2026-12-02 gece; sunucu/pi/panel/panel.py
"etkin uç" bölümü, ses_ucu.EtkinUc, tv_kipi). Sahibinin kararları: "Her cihaz kendi mikrofonundan; aynı anda da sadece biri
dinler. Böylece yankı da gider." "Televizyon dinlesin." "TV başındayken başında sayılmalıyım." Televizyondan onay yine yok.
Gerçek panel (aiohttp sınama istemcisi), gerçek konsol ve masa WebSocket'leri, televizyonun sayfası ve yerli dinleme bağlantısı.

Çalıştırma:  python -m unittest test_panel_etkin_uc -v   (sunucu/posta içinde)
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

import panel  # noqa: E402
import ses_ucu  # noqa: E402
import tur_gunlugu  # noqa: E402
import tv_kipi  # noqa: E402
from test_panel_kaynak import SENSEI  # noqa: E402
from test_panel_masa import AJAN  # noqa: E402
from test_panel_ses_ucu import SesUcuTemel, TV_AJAN  # noqa: E402

IZIN_ACIK = {"masa": True, "dinleme": True, "el": False}


class EtkinUcTemel(SesUcuTemel):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.yama("UC_KOPMA_SN", 0.2)
        self.yama("TV_DINLEME_BEKLE_SN", 0.5)
        self.yama("UC_AC_BEKLE_SN", 0.3)
        tv = panel.AG["liste"][-1]
        tv["bilgi"]["yetenekler"] = ["tv_ekran", "ses_cikis", "izin", "ses_giris"]
        tv["izinler"] = dict(IZIN_ACIK)
        self.tv_kaydi = tv

    async def konsol_ac(self, kimlik, dinleyebilir=True):
        ws = await self.c.ws_connect("/ws")
        self.addAsyncCleanup(ws.close)
        await self.al(ws, "masa_etkin_uc")
        await ws.send_str(json.dumps({"t": "uc", "islem": "merhaba", "surum": 1, "tur": "konsol", "kimlik": kimlik,
                                      "dinleyebilir": dinleyebilir}))
        await self.al(ws, "masa_etkin_uc")
        sunucu = next(w for w in panel.OTURUM.baglantilar if getattr(w, "uc_kimlik", None) == kimlik)
        return ws, sunucu

    async def tanis(self, ws, sunucu, **merhaba):
        """Bağlanınca gelen ilk masa_etkin_uc okunur, sonra uç merhabası; panel işleyene dek beklenir."""
        await self.al(ws, "masa_etkin_uc")
        await ws.send_str(json.dumps(dict({"t": "uc", "islem": "merhaba", "surum": 1}, **merhaba)))
        await self.al(ws, "masa_etkin_uc")
        await self.bekle_kosul(lambda: getattr(sunucu, "uc_yeni", False))

    async def tv_dinleme_ac(self, dinleyebilir=True, neden=""):
        once = set(panel.MASA_BAGLANTILAR)
        ws = await self.c.ws_connect("/ws?tv=1&dinleme=1", headers=self.masa_basligi(**{"X-Maestro-Masa": TV_AJAN}))
        self.addAsyncCleanup(ws.close)
        await self.al(ws, "masa_durum")
        sunucu = next(w for w in panel.MASA_BAGLANTILAR if w not in once)
        await self.tanis(ws, sunucu, tur="tv", dinleyebilir=dinleyebilir, neden=neden)
        return ws, sunucu

    async def masa_tanis(self, **baslik):
        once = set(panel.MASA_BAGLANTILAR)
        ws, _ = await self.masa_baglan(**baslik)
        sunucu = next(w for w in panel.MASA_BAGLANTILAR if w not in once)
        await self.tanis(ws, sunucu, tur="masa", dinleyebilir=True)
        return ws

    async def yolla(self, ws, **ileti):
        await ws.send_str(json.dumps(ileti))

    async def ustlen(self, ws, neden="dugme", guclu=True):
        await self.yolla(ws, t="uc", islem="al", neden=neden, guclu=guclu)
        return await self.al(ws, "masa_etkin_uc", ben=True)

    async def mik_soz(self, ws, metin, **ek):
        await self.yolla(ws, **dict({"t": "kullanici", "metin": metin, "sesli": True, "mik": True, "soz_once_ms": [1500, 200]}, **ek))

    def etkin(self):
        return panel.OTURUM.etkin_uc.uc

    def tv_soz(self, metin, sd):
        """Televizyonun yerli dinleme bağlantısından gelmiş söz (hızlı yol sınaması; WebSocketResponse boş eşleme gibi
        değerlendirildiği için `ws or …` kullanılmaz)."""
        return {"metin": metin, "sesli": True, "ekler": [], "ws": sd, "masa": TV_AJAN, "mik": True}

    async def kuyruk_bos_mu(self, sure=0.3):
        await asyncio.sleep(sure)
        return panel.OTURUM.kuyruk.empty()


class SohbetEtiketleri(EtkinUcTemel):
    """2026-12-03 gece (sahibinin isteği): sohbette sözün hangi mikrofondan / yoldan geldiği, yanıtın sesinin nerede çaldığı ve
    ses / dinleme geçişleri minik etiketlerle görünür. Veri panelin olaylarında: kullanici.giris, bitti.ses (geçmişteki asistan
    iletilerinde de), gecis olayı."""

    def test_giris_etiketi(self):
        class Bag:
            pass
        konsol = Bag()
        self.assertEqual(panel.giris_etiketi({"tur": "konsol", "ws": konsol}, {"mik": True}), {"tur": "mik", "yer": "konsol"})
        self.assertEqual(panel.giris_etiketi({"tur": "konsol", "ws": konsol}, {}), {"tur": "yazi", "yer": "konsol"})
        self.assertEqual(panel.giris_etiketi({"tur": "slack", "ws": None}, {"slack": {}}), {"tur": "slack", "yer": "Slack"})
        self.assertIsNone(panel.giris_etiketi(None, {}), "bağlantısız söz: etiket yok")
        tv = Bag()
        tv.masa = type("M", (), {"ajan": TV_AJAN})()
        tv.tv_dinleme = True
        self.assertEqual(panel.giris_etiketi({"tur": "masa", "ws": tv}, {"mik": True}),
                         {"tur": "mik", "yer": "Salon TV ekranı", "ek": "kumanda"})

    async def test_hizli_yol_sozu_ve_yanitin_sesi_etiketli_gecmiste_de(self):
        a, sa = await self.konsol_ac("k_eeeeeeeeee")
        await self.ustlen(a, "dugme")
        panel.OTURUM.baglantilar.add(self.konsol)
        self.assertTrue(await panel.OTURUM.hizli_dene({"metin": "buraya dön", "sesli": False, "ekler": [], "ws": sa}))
        k = self.yayin("kullanici")[-1]
        self.assertEqual(k["giris"], {"tur": "yazi", "yer": "konsol"})
        b = self.yayin("bitti")[-1]
        self.assertEqual(b["ses"], {"yok": True}, "sessiz tur: ses yok · yalnız yazı")
        g = [o for o in panel.OTURUM.gecmis if o.get("t") in ("kullanici", "asistan")][-2:]
        self.assertEqual(g[0].get("giris"), {"tur": "yazi", "yer": "konsol"}, "sayfa yenilenince sözün etiketi kalır")
        self.assertEqual(g[1].get("ses"), {"yok": True}, "sayfa yenilenince yanıtın etiketi kalır")

    async def test_ses_etiketi_calinan_yerler(self):
        panel.OTURUM.gecmis.extend([{"t": "kullanici", "metin": "x"}, {"t": "asistan", "metin": "a"}, {"t": "asistan", "metin": "b"}])
        bitti = {}
        panel.OTURUM.ses_etiketle(bitti, {"_ses_yerleri": ["Salon TV ekranı"]}, object(), "maestro")
        self.assertEqual(bitti["ses"], {"yerler": ["Salon TV ekranı"]})
        self.assertEqual([o.get("ses") for o in panel.OTURUM.gecmis[-2:]], [{"yerler": ["Salon TV ekranı"]}] * 2)
        bitti = {}
        panel.OTURUM.ses_etiketle(bitti, {"_ses_yerleri": ["SENSEI"]}, object(), "sensei")
        self.assertEqual(bitti["ses"], {"yerler": ["SENSEI"], "karakter": "sensei"})
        bitti = {}
        panel.OTURUM.ses_etiketle(bitti, None, None, "maestro")
        self.assertNotIn("ses", bitti, "kendiliginden tur (kaynaksız): etiket yok")

    async def test_gecis_satiri_ses_ve_dinleme_birlikte(self):
        await self.tv_baglan()
        await self.tv_dinleme_ac()
        r = await self.c.post("/api/ses-ucu", json={"hedef": "televizyon"}, headers={"X-Maestro-Yerel": panel.yerel_anahtar()})
        self.assertTrue((await r.json())["tamam"])
        await self.bekle_kosul(lambda: self.yayin("gecis"))
        self.assertEqual([o["metin"] for o in self.yayin("gecis")], ["ses ve dinleme: hiçbir cihaz → Salon TV ekranı"],
                         "ses ve dinleme aynı anda değişir: tek satır")
        self.assertEqual(panel.gecis_metni(("konsol", "konsol"), ("Salon TV ekranı", "Salon TV ekranı")),
                         "ses ve dinleme: konsol → Salon TV ekranı")
        self.assertEqual(panel.gecis_metni(("SENSEI", "Salon TV ekranı"), ("konsol", "konsol")),
                         "dinleme: SENSEI → konsol · ses: konsol")


class KonsolUclari(EtkinUcTemel):
    async def test_yerel_uyandirma_tek_dinleyici_ve_red(self):
        a, sa = await self.konsol_ac("k_aaaaaaaaaa")
        b, sb = await self.konsol_ac("k_bbbbbbbbbb")
        self.assertIsNone(self.etkin(), "panel açılışında hiçbir cihaz dinlemiyor")
        o = await self.ustlen(a, "dugme")
        self.assertEqual((o["uc"], o["ad"], o["tur"]), ("konsol:k_aaaaaaaaaa", "konsol", "konsol"))
        ob = await self.al(b, "masa_etkin_uc", ben=False)
        self.assertEqual(ob["uc"], "konsol:k_aaaaaaaaaa", "öbür sekme dinlemenin nerede olduğunu bilir")
        self.assertTrue(self.toplayici.var("etkin uç: boş → konsol", "neden=dugme"))
        await self.mik_soz(b, "disk ne durumda", cid="red00soz0001")
        r = await self.al(b, "masa_kapi_red", neden="etkin_uc")
        self.assertEqual((r["metin"], r["cid"]), ("Dinleme şu an konsol üzerinde.", "red00soz0001"), "sayfa hangi sözün reddedildiğini bilir")
        self.assertTrue(await self.kuyruk_bos_mu(), "etkin uç dışından söz tur olmaz")
        self.assertTrue(self.toplayici.var("etkin uç dışından söz reddedildi"))
        await self.mik_soz(a, "disk ne durumda")
        m = await self.soz_al()
        self.assertEqual((m["metin"], m["mik"]), ("disk ne durumda", True))
        # B mikrofon düğmesine basar: dinleme B'ye geçer, A'nın sözü artık reddedilir
        await self.ustlen(b, "dugme")
        await self.al(a, "masa_etkin_uc", ben=False)
        self.assertEqual(panel.OTURUM.etkin_uc.onceki, "konsol:k_aaaaaaaaaa")

    async def test_zayif_ustlenme_ve_birakma(self):
        a, _ = await self.konsol_ac("k_aaaaaaaaaa")
        b, _ = await self.konsol_ac("k_bbbbbbbbbb")
        await self.ustlen(a, "acilis", guclu=False)
        await self.yolla(b, t="uc", islem="al", neden="acilis", guclu=False)
        await self.sessiz(b, "masa_etkin_uc_red")
        self.assertEqual(self.etkin(), "konsol:k_aaaaaaaaaa", "zayıf üstlenme başka uç etkinken almaz (sessizce)")
        await self.yolla(b, t="uc", islem="birak", neden="dugme")      # etkin olmayan uç bırakamaz
        await asyncio.sleep(0.1)
        self.assertEqual(self.etkin(), "konsol:k_aaaaaaaaaa")
        await self.yolla(a, t="uc", islem="birak", neden="dugme")
        await self.al(a, "masa_etkin_uc", ben=False, uc=None)
        self.assertIsNone(self.etkin(), "bırakma: kimse dinlemez")
        self.assertIsNone(panel.OTURUM.etkin_uc.onceki)
        await asyncio.sleep(0.3)
        await self.mik_soz(a, "merhaba", soz_once_ms=[200, 0])     # bıraktıktan sonra söylenen söz
        await self.al(a, "masa_kapi_red", neden="etkin_uc", metin="Şu an dinleyen cihaz yok.")

    async def test_yaris_sozun_bittigi_anda_etkindi(self):
        a, _ = await self.konsol_ac("k_aaaaaaaaaa")
        b, _ = await self.konsol_ac("k_bbbbbbbbbb")
        await self.ustlen(a)
        await asyncio.sleep(1.3)
        await self.ustlen(b)
        await self.mik_soz(a, "geçişten önce biten söz", soz_once_ms=[2000, 900])   # 0,9 sn önce bitti: o an A etkindi
        m = await self.soz_al()
        self.assertEqual(m["metin"], "geçişten önce biten söz")
        await self.mik_soz(a, "geçişten sonra biten söz", soz_once_ms=[500, 10])
        await self.al(a, "masa_kapi_red", neden="etkin_uc")

    async def test_kopan_etkin_uc_onceki_uca_doner(self):
        a, _ = await self.konsol_ac("k_aaaaaaaaaa")
        b, _ = await self.konsol_ac("k_bbbbbbbbbb")
        await self.ustlen(a)
        await self.ustlen(b)
        await b.close()
        await self.al(a, "masa_etkin_uc", 3.0, ben=True)
        self.assertEqual(self.etkin(), "konsol:k_aaaaaaaaaa")
        self.assertTrue(self.toplayici.var("etkin uç:", "neden=gitti:koptu:onceki"))

    async def test_yeniden_baglanan_bos_ucu_zayif_alir(self):
        a, _ = await self.konsol_ac("k_aaaaaaaaaa")
        ws = await self.c.ws_connect("/ws")
        self.addAsyncCleanup(ws.close)
        await self.yolla(ws, t="uc", islem="merhaba", surum=1, tur="konsol", kimlik="k_cccccccccc", dinleyebilir=True, etkin_idi=True)
        await self.al(ws, "masa_etkin_uc", ben=True, neden="yeniden")
        b, _ = await self.konsol_ac("k_dddddddddd")
        await self.yolla(b, t="uc", islem="merhaba", surum=1, tur="konsol", kimlik="k_dddddddddd", dinleyebilir=True, etkin_idi=True)
        await self.al(b, "masa_etkin_uc", ben=False)
        self.assertEqual(self.etkin(), "konsol:k_cccccccccc")

    async def test_dinleyemeyen_uc_ustlenemez(self):
        a, _ = await self.konsol_ac("k_aaaaaaaaaa", dinleyebilir=False)
        await self.yolla(a, t="uc", islem="al", neden="dugme", guclu=True)
        r = await self.al(a, "masa_etkin_uc_red")
        self.assertEqual(r["neden"], "dinleyemez")
        self.assertIsNone(self.etkin())

    async def test_eski_istemci_bos_ucu_alir_dolu_ucta_reddedilir(self):
        ws, _ = await self.masa_baglan()           # Ana PC penceresi, uç iletisi göndermeyen (eski) sayfa
        await self.mik_soz(ws, "eski sayfadan söz")
        m = await self.soz_al()
        self.assertEqual(m["metin"], "eski sayfadan söz")
        self.assertEqual(self.etkin(), "ajan:" + AJAN, "eski istemcinin sözü boş ucu aldı")
        self.assertTrue(self.toplayici.var("eski istemcinin sözü"))
        a, _ = await self.konsol_ac("k_aaaaaaaaaa")
        await self.ustlen(a)
        await self.mik_soz(ws, "ikinci söz", soz_once_ms=[100, 0])       # geçişten sonra biten söz: önce biten kabul edilirdi
        await self.al(ws, "masa_kapi_red", neden="etkin_uc")
        self.assertTrue(await self.kuyruk_bos_mu())

    async def test_ayar_kapaliyken_bugunku_davranis(self):
        self.ayar["MAESTRO_ETKIN_UC"] = "kapali"
        a, _ = await self.konsol_ac("k_aaaaaaaaaa")
        b, _ = await self.konsol_ac("k_bbbbbbbbbb")
        await self.yolla(a, t="uc", islem="al", neden="dugme", guclu=True)
        await self.sessiz(a, "masa_etkin_uc_red")                 # konsola söylenmez: bugünkü gibi dinler
        o = [x for x in self.gelen if x.get("t") == "masa_etkin_uc"][-1]
        self.assertFalse(o["acik"], "sayfa etkin ucun kapalı olduğunu bilir")
        await self.mik_soz(a, "bir")
        await self.mik_soz(b, "iki")
        self.assertEqual({(await self.soz_al())["metin"], (await self.soz_al())["metin"]}, {"bir", "iki"},
                         "ayar kapalı: her istemcinin sözü geçer")
        tv, _ = await self.tv_dinleme_ac()
        await self.yolla(tv, t="uc", islem="al", neden="kumanda", guclu=True)
        r = await self.al(tv, "masa_etkin_uc_red")
        self.assertEqual(r["neden"], "etkin_uc_kapali")
        await self.mik_soz(tv, "televizyondan")
        self.assertTrue(await self.kuyruk_bos_mu(), "ayar kapalıyken televizyon dinlemez")


class Televizyon(EtkinUcTemel):
    async def tv_etkin(self):
        """Konsol A etkin; "televizyona geç": ses ve dinleme televizyona."""
        a, sa = await self.konsol_ac("k_aaaaaaaaaa")
        await self.ustlen(a)
        sayfa, _ = await self.tv_baglan()
        d, sd = await self.tv_dinleme_ac()
        self.assertTrue(await panel.OTURUM.hizli_dene({"metin": "televizyona geç", "sesli": True, "ekler": [], "ws": sa, "mik": True}))
        return a, sa, sayfa, d, sd

    async def test_televizyona_gec_dinlemeyi_de_tasir(self):
        a, sa, sayfa, d, sd = await self.tv_etkin()
        self.assertEqual(self.etkin(), "ajan:" + TV_AJAN)
        self.assertTrue(panel.OTURUM.ses_ucu.televizyon())
        self.assertIn(self.cumle(), tv_kipi.KARSILAMA["maestro"], "karşılamaya not eklenmez: dinleme de geçti")
        o = await self.al(d, "masa_etkin_uc", ben=True)
        self.assertEqual((o["tur"], o["ad"]), ("televizyon", "Salon TV ekranı"))
        o = await self.al(a, "masa_etkin_uc", ben=False, uc="ajan:" + TV_AJAN)
        self.assertEqual(o["tur"], "televizyon")
        self.assertEqual(panel.OTURUM.etkin_uc.onceki, "konsol:k_aaaaaaaaaa")
        # televizyonun mikrofonundan söz: kabul, kaynağı televizyon; yanıt televizyonda çalar
        await self.mik_soz(d, "hava nasıl")
        m = await self.soz_al()
        self.assertEqual((m["metin"], m["masa"], m["mik"]), ("hava nasıl", TV_AJAN, True))
        k = panel.OTURUM.kaynak_coz(m)
        self.assertTrue(k["tv"])
        self.assertEqual([w for w in panel.OTURUM.ses_hedefleri(k)], tv_kipi.tv_baglantilari(panel.OTURUM.baglantilar))
        self.assertNotIn(sd, panel.OTURUM.ses_hedefleri(k), "yerli dinleme bağlantısı ses almaz")
        # konsolun sözü artık reddedilir
        await self.mik_soz(a, "konsoldan", soz_once_ms=[100, 0])         # geçişten sonra biten söz: önce biten kabul edilirdi
        await self.al(a, "masa_kapi_red", neden="etkin_uc", metin="Dinleme şu an Salon TV ekranı üzerinde.")

    async def test_televizyondan_onay_yok(self):
        _, _, _, d, sd = await self.tv_etkin()
        kayit = await self.kart("r9")
        self.assertIsNotNone(kayit)
        await self.yolla(d, t="onay_yanit", id="r9", karar="izin", kaynak="ses", soz="onaylıyorum")
        await asyncio.sleep(0.2)
        self.assertIn("r9", panel.OTURUM.bekleyen, "televizyondan onay kabul edilmez")
        self.assertTrue(self.toplayici.var("televizyon iletisi yok sayıldı", "onay_yanit"))
        await self.yolla(d, t="kullanici", metin="onaylıyorum", sesli=False)   # yazı yolu da yok
        await asyncio.sleep(0.2)
        self.assertIn("r9", panel.OTURUM.bekleyen)

    async def test_dinleme_izni_kapaliysa_ses_tvde_dinleme_konsolda(self):
        self.tv_kaydi["izinler"] = dict(IZIN_ACIK, dinleme=False)
        a, sa = await self.konsol_ac("k_aaaaaaaaaa")
        await self.ustlen(a)
        await self.tv_baglan()
        d, _ = await self.tv_dinleme_ac()
        self.assertTrue(await panel.OTURUM.hizli_dene({"metin": "televizyona geç", "sesli": True, "ekler": [], "ws": sa, "mik": True}))
        self.assertTrue(panel.OTURUM.ses_ucu.televizyon())
        self.assertEqual(self.etkin(), "konsol:k_aaaaaaaaaa", "dinleme konsolda kalır")
        self.assertTrue(self.cumle().endswith(tv_kipi.DINLEME_NOTU["izin_kapali"]))
        await self.yolla(d, t="uc", islem="al", neden="kumanda", guclu=True)
        r = await self.al(d, "masa_etkin_uc_red")
        self.assertEqual(r["neden"], "izin_kapali")
        self.assertEqual(panel.stt_tv_reddi(TV_AJAN), "dinleme_izni")
        await self.mik_soz(d, "televizyondan")
        self.assertTrue(await self.kuyruk_bos_mu())

    async def test_telefonda_bas_konus_dinlemeyi_alir_ve_geri_verir(self):
        """2026-12-28: telefondaki konuşma düğmesi basılınca etkin uç olur, işi bitince dinleme önceki cihaza döner; sohbete geçiş
        satırı yazılmaz (her basışta iki satır düşerdi)."""
        gecisler = []
        self.yama("gecis_planla", lambda: gecisler.append(1))
        a, _ = await self.konsol_ac("k_aaaaaaaaaa")
        await self.ustlen(a)
        self.assertEqual(len(gecisler), 1, "olağan üstlenmede satır planlanır")
        b, _ = await self.konsol_ac("k_bbbbbbbbbb", dinleyebilir=False)
        await self.telefon_al(b)
        self.assertEqual(self.etkin(), "konsol:k_bbbbbbbbbb")
        await self.telefon_birak(b)
        await self.bekle_kosul(lambda: self.etkin() == "konsol:k_aaaaaaaaaa")
        self.assertEqual(len(gecisler), 1, "bas konuş gidip gelirken satır planlanmaz")

    async def telefon_al(self, ws):
        await self.yolla(ws, t="uc", islem="al", neden="telefon", guclu=True, dinleyebilir=True)   # sayfa durumunu istekte bildirir
        await self.al(ws, "masa_etkin_uc", ben=True)

    async def telefon_birak(self, ws):
        await self.yolla(ws, t="uc", islem="durum", dinleyebilir=False, neden="telefon")

    async def test_telefon_araya_girince_dinleme_sirasi_bozulmaz(self):
        """Telefon "önceki uç" olarak kalmaz: sonra etkin uç giderse dinleme, telefon hiç kullanılmamış gibi bir öncekine döner."""
        e = panel.OTURUM.etkin_uc
        a, _ = await self.konsol_ac("k_aaaaaaaaaa")
        c, _ = await self.konsol_ac("k_cccccccccc")
        b, _ = await self.konsol_ac("k_bbbbbbbbbb", dinleyebilir=False)
        await self.ustlen(a)
        await self.ustlen(c)
        e.devir = "konsol:k_aaaaaaaaaa"
        await self.telefon_al(b)
        await self.telefon_birak(b)
        await self.bekle_kosul(lambda: self.etkin() == "konsol:k_cccccccccc")
        self.assertEqual((e.onceki, e.devir), ("konsol:k_aaaaaaaaaa", "konsol:k_aaaaaaaaaa"))
        await self.telefon_al(b)                         # telefon konuşurken etkin uç gider: ondan önceki dinler
        await self.yolla(c, t="uc", islem="durum", dinleyebilir=False, neden="kapandi")
        await self.telefon_birak(b)
        await self.bekle_kosul(lambda: self.etkin() == "konsol:k_aaaaaaaaaa")
        await self.telefon_al(b)                         # telefon konuşurken başka uç üstlenir: telefon önceki sayılmaz
        await self.yolla(c, t="uc", islem="al", neden="soz", guclu=True, dinleyebilir=True)
        await self.bekle_kosul(lambda: self.etkin() == "konsol:k_cccccccccc")
        self.assertEqual((e.onceki, panel.OTURUM.uc_telefon), ("konsol:k_aaaaaaaaaa", None))
        await self.telefon_al(b)                         # telefon bas konuşu bırakıp sürekli dinlemeye geçer: artık gerçek uçtur
        await self.yolla(b, t="uc", islem="al", neden="dugme", guclu=True, dinleyebilir=True)
        await self.bekle_kosul(lambda: panel.OTURUM.uc_telefon is None)
        self.assertEqual(self.etkin(), "konsol:k_bbbbbbbbbb")

    async def test_telefon_bitince_ses_televizyona_doner(self):
        gecisler, eski = [], panel.gecis_planla
        panel.gecis_planla = lambda: gecisler.append(1)
        self.addCleanup(setattr, panel, "gecis_planla", eski)
        await self.tv_baglan()
        a, _ = await self.konsol_ac("k_aaaaaaaaaa")
        b, _ = await self.konsol_ac("k_bbbbbbbbbb", dinleyebilir=False)
        await self.ustlen(a)
        await panel.ses_ucu_ayarla("televizyon", "istek", None)
        once = len(gecisler)
        await self.telefon_al(b)
        self.assertFalse(panel.OTURUM.ses_ucu.televizyon(), "yanıtın sesi telefondan çıkar")
        await self.telefon_birak(b)
        await self.bekle_kosul(lambda: self.etkin() == "konsol:k_aaaaaaaaaa" and panel.OTURUM.ses_ucu.televizyon())
        self.assertEqual(len(gecisler), once, "gidip gelme sohbete satır yazmaz")

    async def test_ikinci_telefon_asil_sirayi_bozmaz(self):
        a, sa, sayfa, d, sd = await self.tv_etkin()
        e, kaynak = panel.OTURUM.etkin_uc, panel.OTURUM.ses_ucu.kaynak
        b, _ = await self.konsol_ac("k_bbbbbbbbbb", dinleyebilir=False)
        c, _ = await self.konsol_ac("k_cccccccccc", dinleyebilir=False)
        await self.telefon_al(b)
        await self.telefon_al(c)
        await self.telefon_birak(b)
        await self.telefon_birak(c)
        await self.bekle_kosul(lambda: self.etkin() == "ajan:" + TV_AJAN)
        self.assertEqual((e.onceki, panel.OTURUM.ses_ucu.televizyon()), ("konsol:k_aaaaaaaaaa", True))
        self.assertEqual((panel.OTURUM.ses_ucu.kaynak or {}).get("uc"), (kaynak or {}).get("uc"), "televizyon kapanınca haber telefona gitmez")

    async def test_telefondan_televizyondan_cik_kalici_olur(self):
        a, sa, sayfa, d, sd = await self.tv_etkin()
        b, sb = await self.konsol_ac("k_bbbbbbbbbb", dinleyebilir=False)
        await self.telefon_al(b)
        self.assertTrue(await panel.OTURUM.hizli_dene({"metin": "televizyondan çık", "sesli": True, "ekler": [], "ws": sb, "mik": True}))
        self.assertNotEqual(self.cumle(), tv_kipi.ZATEN["cihaz"])
        await self.telefon_birak(b)
        await self.bekle_kosul(lambda: self.etkin() == "konsol:k_aaaaaaaaaa")
        self.assertFalse(panel.OTURUM.ses_ucu.televizyon(), "telefon bırakınca televizyona dönülmez")

    async def test_ayni_soz_ikinci_kez_islenmez(self):
        self.addCleanup(panel.OTURUM.son_cid.clear)       # oturum sınamalar arasında ortaktır
        b, _ = await self.konsol_ac("k_bbbbbbbbbb", dinleyebilir=False)
        await self.telefon_al(b)
        soz = dict(t="kullanici", metin="yarın onda toplantı kur", sesli=True, mik=True, bas_konus=True, cid="tekrar00soz1")
        await self.yolla(b, **soz)
        self.assertEqual((await self.soz_al())["cid"], "tekrar00soz1")
        await self.yolla(b, **dict(soz, sesli=False, mik=False, bas_konus=None))      # zayıf ağ: kullanıcı kutuya dönen sözü yeniden gönderdi
        await self.al(b, "soz_var", cid="tekrar00soz1")
        self.assertEqual(panel.OTURUM.kuyrukta(), 0)

    async def test_bas_konus_sozu_kapidan_suzulmez(self):
        """Basılı düğme kasıtlıdır ve sayfa çalan sesi keser: konsolun kısa sözü yankı sayılmaz. Masa penceresinde işaret geçersizdir."""
        a, sa = await self.konsol_ac("k_aaaaaaaaaa")
        soz = {"t": "kullanici", "metin": "evet", "sesli": True, "mik": True, "bas_konus": True, "soz_once_ms": [900, 200]}
        with self.assertLogs(panel.GUNLUK, "INFO") as g:
            self.assertEqual(await panel.kapi_suz(sa, soz, "evet"), "evet")
        self.assertTrue(any("bas-konuş sözü (konsol)" in x for x in g.output), g.output)
        self.assertFalse(any("evet" in x for x in g.output), "sözün metni günlüğe yazılmaz")

    async def test_mikrofon_izni_yoksa_izin_istenir_gecis_olmaz(self):
        """2026-12-03 gece (sahibinin ilkesi: geçiş ya tam olur ya da olmaz): televizyon şu an dinleyemiyor (izin yok): uygulamaya
        "dinlemeyi aç" (izin penceresi) gider; açılmazsa ses de dinleme de yerinde kalır ve gerçek söylenir."""
        a, sa = await self.konsol_ac("k_aaaaaaaaaa")
        await self.ustlen(a)
        await self.tv_baglan()
        d, _ = await self.tv_dinleme_ac(dinleyebilir=False, neden="izin_yok")
        self.assertTrue(await panel.OTURUM.hizli_dene({"metin": "televizyona geç", "sesli": True, "ekler": [], "ws": sa, "mik": True}))
        await self.al(d, "masa_uc_ac")
        self.assertEqual(self.cumle(), tv_kipi.gecis_yok_cumlesi("televizyon", "izin_yok", "konsol"))
        self.assertEqual(self.etkin(), "konsol:k_aaaaaaaaaa")
        self.assertFalse(panel.OTURUM.ses_ucu.televizyon(), "ses de taşınmadı")

    async def test_izin_verilince_gecis_tamamlanir(self):
        a, sa = await self.konsol_ac("k_aaaaaaaaaa")
        await self.ustlen(a)
        await self.tv_baglan()
        d, sd = await self.tv_dinleme_ac(dinleyebilir=False, neden="izin_yok")
        self.yama("UC_AC_BEKLE_SN", 3.0)
        gorev = asyncio.ensure_future(panel.OTURUM.hizli_dene({"metin": "televizyona geç", "sesli": True, "ekler": [], "ws": sa, "mik": True}))
        await self.al(d, "masa_uc_ac")
        await self.yolla(d, t="uc", islem="durum", dinleyebilir=True, neden="")   # sahibi izin penceresini onayladı
        self.assertTrue(await gorev)
        self.assertIn(self.cumle(), tv_kipi.KARSILAMA["maestro"])
        self.assertEqual(self.etkin(), "ajan:" + TV_AJAN)
        self.assertTrue(panel.OTURUM.ses_ucu.televizyon())

    async def test_eski_uygulama_sessizce_dinlemez(self):
        self.tv_kaydi["bilgi"]["yetenekler"] = ["tv_ekran", "ses_cikis", "izin"]
        a, sa = await self.konsol_ac("k_aaaaaaaaaa")
        await self.ustlen(a)
        await self.tv_baglan()
        t0 = time.monotonic()
        self.assertTrue(await panel.OTURUM.hizli_dene({"metin": "televizyona geç", "sesli": True, "ekler": [], "ws": sa, "mik": True}))
        self.assertLess(time.monotonic() - t0, 0.4, "eski uygulamada dinleme bağlantısı beklenmez")
        self.assertIn(self.cumle(), tv_kipi.KARSILAMA["maestro"], "eski uygulama: bugünkü gibi, not yok")
        self.assertEqual(self.etkin(), "konsol:k_aaaaaaaaaa")

    async def test_tv_ses_kapaliyken_kumanda_reddedilir(self):
        self.ayar["MAESTRO_TV_SES"] = "0"
        d, _ = await self.tv_dinleme_ac()
        await self.yolla(d, t="uc", islem="al", neden="kumanda", guclu=True)
        r = await self.al(d, "masa_etkin_uc_red")
        self.assertEqual((r["neden"], r["metin"]), ("kapali_ayar", "Televizyona ses ayarda kapalı; dinleme açılamaz."))

    async def test_kumanda_ile_ustlenme_sesi_de_alir_birakma_bosaltir(self):
        a, _ = await self.konsol_ac("k_aaaaaaaaaa")
        await self.ustlen(a)
        await self.tv_baglan()
        d, _ = await self.tv_dinleme_ac()
        await self.ustlen(d, "kumanda")
        self.assertTrue(panel.OTURUM.ses_ucu.televizyon(), "televizyon etkin uçken ses televizyonda")
        self.assertEqual(panel.stt_tv_reddi(TV_AJAN), "")
        await self.yolla(d, t="uc", islem="birak", neden="kumanda")
        await self.al(d, "masa_etkin_uc", ben=False, uc=None)
        self.assertEqual(panel.stt_tv_reddi(TV_AJAN), "etkin_degil")
        await self.ustlen(a, "dugme")
        self.assertFalse(panel.OTURUM.ses_ucu.televizyon(), "konsol açıkça üstlenince ses ona döner")

    async def test_arka_plana_gecince_dinleme_onceki_uca_ses_tvde(self):
        a, sa, sayfa, d, sd = await self.tv_etkin()
        await self.yolla(d, t="uc", islem="durum", dinleyebilir=False, neden="arka_plan")
        await self.al(a, "masa_etkin_uc", ben=True)
        self.assertEqual(self.etkin(), "konsol:k_aaaaaaaaaa")
        self.assertTrue(panel.OTURUM.ses_ucu.televizyon(), "ses televizyonda kalır (arka planda yerli çalar)")

    async def test_dinleme_baglantisi_kopunca_onceki_uca(self):
        a, sa, sayfa, d, sd = await self.tv_etkin()
        await d.close()
        await self.al(a, "masa_etkin_uc", 3.0, ben=True)
        self.assertTrue(self.toplayici.var("neden=gitti:koptu:onceki"))

    async def test_tvden_buraya_don_onceki_uca_soyler(self):
        a, sa, sayfa, d, sd = await self.tv_etkin()
        self.konsol.olaylar.clear()
        m = self.tv_soz("buraya dön", sd)
        self.assertTrue(await panel.OTURUM.hizli_dene(m))
        self.assertEqual(self.etkin(), "konsol:k_aaaaaaaaaa")
        self.assertFalse(panel.OTURUM.ses_ucu.televizyon())
        self.assertIn(self.cumle(), tv_kipi.DONUS["maestro"])
        b = await self.al(a, "ses", 3.0)
        self.assertEqual(b["soz"], panel.sese_metni(self.cumle()), "dönüş sözü dönülen uçtan")

    async def test_tvden_ana_pcye_gec(self):
        a, sa, sayfa, d, sd = await self.tv_etkin()
        pc = await self.masa_tanis()
        self.assertTrue(await panel.OTURUM.hizli_dene(self.tv_soz("Ana PC'ye geç", sd)))
        self.assertEqual(self.etkin(), "ajan:" + AJAN)
        await pc.close()
        await self.bekle_kosul(lambda: self.etkin() == "ajan:" + TV_AJAN, sure=3.0)
        self.assertTrue(panel.OTURUM.ses_ucu.televizyon(), "televizyona dönülünce ses de televizyona")

    async def test_tvden_ana_pcye_gec_pencere_yoksa(self):
        """Pencere kapalı ve ajan masa_ac'ı bilmiyor (0.7.21): geçiş olmaz, gerçek söylenir."""
        _, _, _, d, sd = await self.tv_etkin()
        self.merkez.clear()
        self.merkez_yanit = [{"kod": -1, "hata": "gecersiz_arg", "neden": "bilinmeyen kısayol: \"masa_ac\""}]
        self.assertTrue(await panel.OTURUM.hizli_dene(self.tv_soz("Ana PC'ye geç", sd)))
        self.assertEqual(self.merkez, [("/yerel/gorev", {"ajan": AJAN, "tur": "kisayol", "arg": {"ad": "masa_ac"}, "bekle": True,
                                                         "kaynak": "panel:gecis", "zaman_asimi_sn": 10})])
        self.assertEqual(self.cumle(), tv_kipi.gecis_yok_cumlesi("pc", "pencere", "Salon TV ekranı"))
        self.assertTrue(self.cumle().startswith("Ana PC'de Maestro penceresi kapalı"))
        self.assertEqual(self.etkin(), "ajan:" + TV_AJAN, "geçiş olmadı: hiçbir şey değişmez")
        self.assertTrue(panel.OTURUM.ses_ucu.televizyon())

    async def test_tvden_ana_pcye_gec_pencereyi_uzaktan_acar(self):
        """2026-12-03 gece (sahibinin isteği): "Ana PC'ye geç" dendiğinde pencere kapalıysa ajanın masa_ac kısayolu (0.7.22)
        pencereyi açar; pencere bağlanınca dinleme ve ses Ana PC'ye geçer."""
        _, _, _, d, sd = await self.tv_etkin()
        self.yama("PC_PENCERE_BEKLE_SN", 3.0)
        acilan = []

        async def merkez(yol, govde, sure):
            self.merkez.append((yol, govde))
            acilan.append(asyncio.ensure_future(self.masa_tanis()))      # ajan pencereyi açtı: masa bağlantısı gelir
            return {"kod": 0, "sonuc": {"ad": "masa_ac", "not": "masa penceresi açılıyor"}}
        self.yama("hizli_merkez", merkez)
        self.assertTrue(await panel.OTURUM.hizli_dene(self.tv_soz("Ana PC'ye geç", sd)))
        self.assertEqual(self.merkez[-1][1]["arg"], {"ad": "masa_ac"})
        self.assertEqual(self.etkin(), "ajan:" + AJAN)
        self.assertFalse(panel.OTURUM.ses_ucu.televizyon(), "ses de Ana PC'ye (soran cihaz)")
        await acilan[0]

    async def test_kapi_yanki_gidericili_tv_kendi_sesini_saymaz(self):
        a, sa, sayfa, d, sd = await self.tv_etkin()
        await self.yolla(d, t="uc", islem="durum", dinleyebilir=True, aec=True)          # cihazda yankı giderici var
        await self.bekle_kosul(lambda: getattr(sd, "uc_aec", None) is True)
        s = next(w for w in panel.OTURUM.baglantilar if getattr(w, "tv_sayfa", False))
        panel.calma(s).bildir("basladi", time.time() - 1)           # televizyonun sayfası Maestro'yu çalıyor
        self.assertEqual([w for w, _ in panel.kapi_calmalari(sd)].count(s), 0, "yankı gidericili cihazın kendi sesi kapıya girmez")
        self.assertIn(s, [w for w, _ in panel.kapi_calmalari(sa)], "konsol için televizyon başka uçtur")
        await self.mik_soz(d, "dur ve saat kaç", kapi="kes")
        m = await self.soz_al()
        self.assertEqual(m["metin"], "dur ve saat kaç")

    async def test_kapi_yanki_gidericisiz_tv_kendi_sesini_sayar(self):
        """2026-12-02 gece, gerçek cihaz: bu televizyonda AcousticEchoCanceler yok (aec:false). Maestro'nun sesi kendi mikrofonuna
        döner: yerel kapı birinci savunma, panelin kapısı ve kısa artık süzgeci televizyonun kendi çaldığı sese de bakar."""
        a, sa, sayfa, d, sd = await self.tv_etkin()
        self.assertFalse(panel.uc_aec(sd), "bildirmeyen televizyon yankı gidericisiz sayılır")
        s = next(w for w in panel.OTURUM.baglantilar if getattr(w, "tv_sayfa", False))
        panel.OTURUM.soylenen.ekle("Disk yüzde yetmiş bir dolu, temizlik gerekmiyor.", time.time() - 1, time.time() + 5)
        panel.calma(s).bildir("basladi", time.time() - 1)
        self.assertIn(s, [w for w, _ in panel.kapi_calmalari(sd)], "kendi sayfasının sesi kapıya girer")
        await self.mik_soz(d, "disk yüzde yetmiş bir dolu temizlik gerekmiyor", soz_once_ms=[900, 100])
        r = await self.al(d, "masa_kapi_red")
        self.assertTrue(r["sessiz"], "kendi yankısı sessizce atılır")
        self.assertTrue(await self.kuyruk_bos_mu())
        await self.mik_soz(d, "dur ve saat kaç", kapi="kes")                # yerel kapının geçirdiği hitap/durdurma sonrası
        m = await self.soz_al()
        self.assertEqual(m["metin"], "dur ve saat kaç", "durdurma sözünden sonrası tur olur")

    async def test_tv_durdurmasi_yalniz_etkinken(self):
        a, sa, sayfa, d, sd = await self.tv_etkin()
        await self.yolla(d, t="kes", neden="dur_sozu")
        await self.al(sayfa, "masa_ses_kes")
        await self.ustlen(a)
        await self.yolla(d, t="kes", neden="dur_sozu")
        await asyncio.sleep(0.2)
        self.assertTrue(self.toplayici.var("televizyon iletisi yok sayıldı", "kes(etkin değil)"))


class HitapDevri(EtkinUcTemel):
    async def sensei_ac(self):
        panel.AG["liste"].append({"id": SENSEI, "ad": "SENSEI", "durum": "etkin", "cevrimici": True, "izinler": dict(IZIN_ACIK),
                                  "bilgi": {"os": "linux", "yetenekler": ["kabuk", "masa_yerel"]}})
        return await self.masa_tanis(**{"X-Maestro-Masa": SENSEI, "X-Maestro-Masa-Oturum": "1000"})

    async def test_sensei_hitabi_devreder_maestro_geri_getirir(self):
        a, sa = await self.konsol_ac("k_aaaaaaaaaa")
        await self.tv_baglan()
        d, _ = await self.tv_dinleme_ac()
        s = await self.sensei_ac()
        await self.ustlen(d, "kumanda")
        await self.mik_soz(d, "Sensei, saat kaç?")
        m = await self.soz_al()
        self.assertEqual(self.etkin(), "ajan:" + SENSEI)
        self.assertEqual(m["ses_uc"], "ajan:" + SENSEI, "yanıt SENSEI'nin hoparlöründen")
        self.assertFalse(panel.OTURUM.ses_ucu.televizyon())
        self.assertTrue(self.toplayici.var("etkin uç: Salon TV ekranı → SENSEI", "neden=hitap_devir"))
        await self.al(s, "masa_etkin_uc", ben=True)
        await self.mik_soz(s, "Maestro, hava nasıl?")
        m2 = await self.soz_al()
        self.assertEqual(self.etkin(), "ajan:" + TV_AJAN, "devrin geldiği uca döner")
        self.assertEqual(m2["ses_uc"], "ajan:" + TV_AJAN)
        self.assertTrue(panel.OTURUM.ses_ucu.televizyon())

    async def test_senseinin_ses_ucu_yoksa_bugunku_davranis(self):
        await self.tv_baglan()
        d, _ = await self.tv_dinleme_ac()
        await self.ustlen(d, "kumanda")
        await self.mik_soz(d, "Sensei, saat kaç?")
        m = await self.soz_al()
        self.assertNotIn("ses_uc", m)
        self.assertEqual(self.etkin(), "ajan:" + TV_AJAN)


class Basinda(EtkinUcTemel):
    """Sahibinin kararı (2026-12-02 gece): "TV başındayken başında sayılmalıyım." Yalnız etkin uç televizyon ve son söz
    televizyonun kendi mikrofonundan MAESTRO_TV_BASINDA_SN içinde geldiyse; televizyonun açık ve bağlı olması saymaz."""

    async def tv_sozu(self):
        await self.tv_baglan()
        d, sd = await self.tv_dinleme_ac()
        await self.ustlen(d, "kumanda")
        await self.mik_soz(d, "çöp kutusunu boşalt")
        m = await self.soz_al()
        return d, sd, panel.OTURUM.kaynak_coz(m)

    async def test_bagli_ama_etkin_degil_basinda_degil(self):
        await self.tv_baglan()
        _, sd = await self.tv_dinleme_ac()
        panel.OTURUM.baglantilar.discard(self.konsol)            # görünür konsol yok
        k = {"tur": "masa", "ws": sd, "ajan": TV_AJAN, "tv": True}
        self.assertFalse(panel.OTURUM.sahip_basinda(k))
        self.assertFalse(panel.gorunen_var())

    async def test_etkin_ve_tvden_soz_basinda_sure_dolunca_degil(self):
        d, sd, k = await self.tv_sozu()
        panel.OTURUM.baglantilar.discard(self.konsol)
        self.assertTrue(panel.tv_basinda())
        self.assertTrue(panel.OTURUM.sahip_basinda(k))
        self.assertTrue(panel.gorunen_var(), "yanıt bildirimi telefona gitmez")
        panel.OTURUM.tv_son_soz = (TV_AJAN, time.time() - 121)
        self.assertFalse(panel.tv_basinda(), "pencere (120 sn) doldu")
        self.assertFalse(panel.OTURUM.sahip_basinda(k))
        self.ayar["MAESTRO_TV_BASINDA_SN"] = "300"
        self.assertTrue(panel.tv_basinda())
        self.ayar["MAESTRO_TV_BASINDA_SN"] = "0"
        self.assertFalse(panel.tv_basinda(), "0: televizyon hiç başında saymaz")

    async def test_oto_onay_tv_turunda_uzakta_sayilmaz_ama_her_zaman_is_gecmez(self):
        d, sd, k = await self.tv_sozu()
        panel.OTURUM.baglantilar.discard(self.konsol)
        self.ayar.update(MAESTRO_OTO_KAPSAM="genis", MAESTRO_OTO_UZAKTA="sor")
        panel.OTURUM.oto_bitis = panel.oto_saati() + 600
        panel.OTURUM.tur_ac(True, None, kaynak=k)
        oto = await self.kart("o1", komut="maestro-api POST dokploy /api/deploy")       # OTO_DISI: başındayken geçer
        self.assertEqual(self.yanitlar()[-1], ("o1", "allow"))
        self.assertTrue(self.toplayici.var("otomatik onay: kart=o1"))
        await self.kart("h1", komut="maestro-ajan tv kur Salon /tmp/x.apk")              # HER_ZAMAN_IS: TV turunda asla
        self.assertIn("h1", panel.OTURUM.bekleyen)
        self.assertTrue(self.toplayici.var("otomatik onay uygulanmadı: kart=h1", "neden=tv_her_zaman"))
        await self.kart("k1", komut="cat /etc/maestro/ops.env")                         # HER_ZAMAN_KORUMA: asla
        self.assertIn("k1", panel.OTURUM.bekleyen)
        self.assertTrue(self.toplayici.var("kart=k1", "neden=koruma"))
        panel.OTURUM.tv_son_soz = (TV_AJAN, time.time() - 500)                          # süre doldu: uzakta
        await self.kart("o2", komut="maestro-api POST dokploy /api/deploy")
        self.assertIn("o2", panel.OTURUM.bekleyen)
        self.assertTrue(self.toplayici.var("kart=o2", "neden=uzakta"))


class TurGunlugu(EtkinUcTemel):
    async def test_etkin_uc_ve_soz_kaynagi_yazilir(self):
        a, sa = await self.konsol_ac("k_aaaaaaaaaa")
        await self.ustlen(a)
        m = {"metin": "x", "sesli": True, "mik": True, "ws": sa}
        o = panel.OTURUM.olcum_yeni(m, panel.OTURUM.kaynak_coz(m), "maestro", True)
        s = tur_gunlugu.satira(o)
        self.assertEqual((s["etkin_uc"], s["soz_uc"], s["soz_yolu"]), ("konsol", "konsol", "mik"))
        o2 = panel.OTURUM.olcum_yeni({"metin": "y", "slack": {"kanal": "D1"}}, None, "maestro", False)
        self.assertEqual(tur_gunlugu.satira(o2)["soz_yolu"], "slack")

    async def test_ses_ucu_durumu_dinleme_yerini_soyler(self):
        a, _ = await self.konsol_ac("k_aaaaaaaaaa")
        await self.ustlen(a)
        r = await self.c.post("/api/ses-ucu", json={"hedef": "durum"}, headers={"X-Maestro-Yerel": panel.yerel_anahtar()})
        j = await r.json()
        self.assertEqual(j["dinleme"]["uc"], "konsol")
        self.assertEqual(j["dinleme"]["tur"], "konsol")
        self.assertFalse(j["dinleme"]["tv_basinda"])


class Degismez(EtkinUcTemel):
    """Değişmez (2026-12-02 gece, gerçek cihazda bulundu: `maestro-ses-ucu cihaz` sonrası ses cihazdaydı ama televizyonun
    mikrofonu açık kalıyordu): dinleme televizyondaysa ses de televizyondadır. Ses televizyondan ayrılınca televizyon dinlemeyi
    bırakır: önceki uç dinleyebiliyorsa ona, yoksa etkin uç BOŞ."""

    def degismez(self):
        if panel.uc_tv_mi(self.etkin()):
            self.assertTrue(panel.OTURUM.ses_ucu.televizyon(), "dinleme televizyondaysa ses de televizyonda olmalı")

    async def komut(self, hedef):
        r = await self.c.post("/api/ses-ucu", json={"hedef": hedef}, headers={"X-Maestro-Yerel": panel.yerel_anahtar()})
        j = await r.json()
        self.degismez()
        return j

    async def tv_cli(self):
        """Konsolsuz, komut satırından televizyona (gerçek cihazdaki deneme)."""
        panel.OTURUM.baglantilar.discard(self.konsol)
        await self.tv_baglan()
        d, sd = await self.tv_dinleme_ac()
        j = await self.komut("televizyon")
        self.assertTrue(j["tamam"], j)
        self.assertEqual(self.etkin(), "ajan:" + TV_AJAN)
        return d, sd

    async def test_cli_cihaz_donulecek_uc_yoksa_hicbir_sey_degismez(self):
        """2026-12-03 gece (sahibinin ilkesi): dönülecek dinleyen cihaz yoksa geçiş OLMAZ; televizyon dinlemeyi ve sesi korur,
        cümle gerçeği söyler (eskiden dinleme boşalıyordu: "hiçbir mikrofon beni dinlemiyor")."""
        await self.tv_cli()
        j = await self.komut("cihaz")
        self.assertEqual((j["tamam"], j["cumle"]), (False, tv_kipi.gecis_yok_cumlesi("donus", "yok", "Salon TV ekranı")))
        self.assertTrue(panel.OTURUM.ses_ucu.televizyon())
        self.assertEqual(self.etkin(), "ajan:" + TV_AJAN)
        j = await self.komut("konsol")
        self.assertEqual((j["tamam"], j["cumle"]), (False, tv_kipi.gecis_yok_cumlesi("konsol", "yok", "Salon TV ekranı")))
        self.assertEqual(self.etkin(), "ajan:" + TV_AJAN)

    async def test_cli_cihaz_onceki_varsa_oraya(self):
        a, _ = await self.konsol_ac("k_aaaaaaaaaa")
        await self.ustlen(a)
        await self.tv_baglan()
        await self.tv_dinleme_ac()
        await self.komut("televizyon")
        self.assertEqual(self.etkin(), "ajan:" + TV_AJAN)
        j = await self.komut("cihaz")
        self.assertIn(j["cumle"], tv_kipi.DONUS["maestro"])
        self.assertEqual(self.etkin(), "konsol:k_aaaaaaaaaa")
        await self.al(a, "masa_etkin_uc", ben=True)

    async def test_kendiliginden_donus_kopma_ve_uyku_dinlemeyi_de_birakir(self):
        _, sd = await self.tv_cli()
        sayfa = next(w for w in panel.OTURUM.baglantilar if getattr(w, "tv_sayfa", False))
        await sayfa.close()                                   # TV sayfası koptu; yerli dinleme bağlantısı hâlâ bağlı
        await self.bekle_kosul(lambda: not panel.OTURUM.ses_ucu.televizyon(), sure=3.0)
        self.degismez()
        self.assertIsNone(self.etkin())
        await self.tv_baglan()
        await self.komut("televizyon")
        self.assertEqual(self.etkin(), "ajan:" + TV_AJAN)
        self.tv_kaydi["bilgi"]["android"]["ekran_acik"] = False
        await panel.tv_ekran_denetle()                        # televizyon uyudu
        self.degismez()
        self.assertIsNone(self.etkin())
        self.assertTrue(self.toplayici.var("neden=ses_ayrildi:uyku:bos"))

    async def test_tv_uyutulunca_hizli_yol_ses_ve_dinleme(self):
        await self.tv_cli()
        await panel.ses_ucu_ayarla("cihaz", "uyku", None)    # hızlı yolun "televizyonu uyut" dalı bunu çağırır
        self.degismez()
        self.assertIsNone(self.etkin())

    async def test_izin_kapaninca_dinleme_birakilir_ses_tvde_kalabilir(self):
        await self.tv_cli()
        self.tv_kaydi["izinler"] = dict(IZIN_ACIK, dinleme=False)
        panel.masa_izin_uygula("liste")
        await self.bekle_kosul(lambda: self.etkin() is None)
        self.degismez()
        self.assertTrue(panel.OTURUM.ses_ucu.televizyon(), "ses televizyonda kalabilir (tersi serbest)")
        self.assertTrue(self.toplayici.var("etkin uç izni kapandı"))

    async def test_panel_yeniden_baslayinca_tv_kendiliginden_dinlemez(self):
        d, sd = await self.tv_cli()
        panel.OTURUM.ses_ucu, panel.OTURUM.etkin_uc = ses_ucu.SesUcu(), ses_ucu.EtkinUc()   # panel yeniden başladı
        await self.yolla(d, t="uc", islem="merhaba", surum=1, tur="tv", dinleyebilir=True, etkin_idi=True)
        await self.al(d, "masa_etkin_uc", ben=False)
        self.assertIsNone(self.etkin(), "ses cihazdayken televizyon yeniden bağlanınca dinlemeye başlamaz")
        self.degismez()
        await self.ustlen(d, "kumanda")                       # açıkça (Seç) alabilir; ses de televizyona geçer
        self.degismez()
        self.assertTrue(panel.OTURUM.ses_ucu.televizyon())

    async def test_hizli_yol_buraya_don_konsoldan_konusma_acilir(self):
        """Konsoldan yazılı "buraya dön", konsolda konuşma kapalı: panel konsola "dinlemeyi aç" yollar; konsol açarsa geçiş tam."""
        await self.tv_cli()
        a, sa = await self.konsol_ac("k_cccccccccc", dinleyebilir=False)
        self.yama("UC_AC_BEKLE_SN", 3.0)
        gorev = asyncio.ensure_future(panel.OTURUM.hizli_dene({"metin": "buraya dön", "sesli": False, "ekler": [], "ws": sa}))
        await self.al(a, "masa_uc_ac")
        await self.yolla(a, t="uc", islem="durum", dinleyebilir=True, neden="")
        self.assertTrue(await gorev)
        self.degismez()
        self.assertEqual(self.etkin(), "konsol:k_cccccccccc")
        self.assertFalse(panel.OTURUM.ses_ucu.televizyon())

    async def test_hizli_yol_buraya_don_konsol_acamazsa_tv_kalir(self):
        await self.tv_cli()
        a, sa = await self.konsol_ac("k_dddddddddd", dinleyebilir=False)
        panel.OTURUM.baglantilar.add(self.konsol)            # cümlenin yayını sınamanın konsolundan okunur
        self.assertTrue(await panel.OTURUM.hizli_dene({"metin": "buraya dön", "sesli": False, "ekler": [], "ws": sa}))
        self.assertEqual(self.etkin(), "ajan:" + TV_AJAN, "konsol açamadı: dinleme televizyonda kaldı (kimse dinlemiyor olmaz)")
        self.assertTrue(self.cumle().startswith(tv_kipi.GECIS_YOK[("donus", "yok")]))


class TaniDenemesi(EtkinUcTemel):
    """Gerçek cihazda (2026-12-02 gece): Tanı'nın "Dinlemeyi dene"si televizyonu üstlenip bırakınca dinleme boşalıyordu (önceki
    uç kayboluyordu). Artık üstlenme geçici ve açıkça "deneme": bırakınca önceki etkin uç ve ses ucu geri kurulur."""

    async def test_deneme_bitince_onceki_konsol_ve_ses_geri_kurulur(self):
        a, _ = await self.konsol_ac("k_aaaaaaaaaa")
        await self.ustlen(a)
        await self.tv_baglan()
        d, _ = await self.tv_dinleme_ac()
        self.assertFalse(panel.OTURUM.ses_ucu.televizyon())
        await self.yolla(d, t="uc", islem="al", neden="tani", guclu=True, deneme=True, dinleyebilir=True)
        await self.al(d, "masa_etkin_uc", ben=True)
        self.assertEqual(self.etkin(), "ajan:" + TV_AJAN)
        self.assertTrue(panel.OTURUM.ses_ucu.televizyon(), "değişmez: dinleme televizyondaysa ses de")
        self.assertTrue(self.toplayici.var("geçici deneme (tanı)"))
        await self.yolla(d, t="uc", islem="birak", neden="tani")
        await self.al(d, "masa_etkin_uc", ben=False)
        self.assertEqual(self.etkin(), "konsol:k_aaaaaaaaaa", "önceki uç geri geldi")
        self.assertFalse(panel.OTURUM.ses_ucu.televizyon(), "ses denemeden önceki gibi cihazda")
        self.assertIsNone(panel.OTURUM.etkin_uc.onceki, "önceki kaydı televizyon olmaz (sonradan kendiliğinden dönülmesin)")
        self.assertTrue(self.toplayici.var("deneme_bitti:onceki"))

    async def test_eski_uygulama_tani_nedeni_de_deneme_sayilir_bos_uca_doner(self):
        await self.tv_baglan()
        d, _ = await self.tv_dinleme_ac()
        await self.yolla(d, t="uc", islem="al", neden="tani", guclu=True)     # Maestro TV 0.2.1: "deneme" alanı yok
        await self.al(d, "masa_etkin_uc", ben=True)
        await self.yolla(d, t="uc", islem="birak", neden="tani")
        await self.al(d, "masa_etkin_uc", ben=False)
        self.assertIsNone(self.etkin())
        self.assertFalse(panel.OTURUM.ses_ucu.televizyon())

    async def test_ses_zaten_tvdeyse_tvde_kalir(self):
        await self.tv_baglan()
        d, _ = await self.tv_dinleme_ac()
        await panel.ses_ucu_ayarla("televizyon", "istek", None)
        a, _ = await self.konsol_ac("k_bbbbbbbbbb")
        await self.ustlen(a)                                 # dinleme konsolda, ses televizyonda (tersi serbest)
        self.assertFalse(panel.OTURUM.ses_ucu.televizyon(), "konsol açıkça üstlenince ses ona uyar")
        await panel.ses_ucu_ayarla("televizyon", "istek", None)
        await self.yolla(d, t="uc", islem="al", neden="tani", guclu=True, deneme=True, dinleyebilir=True)
        await self.al(d, "masa_etkin_uc", ben=True)
        await self.yolla(d, t="uc", islem="birak", neden="tani")
        await self.al(d, "masa_etkin_uc", ben=False)
        self.assertEqual(self.etkin(), "konsol:k_bbbbbbbbbb")
        self.assertTrue(panel.OTURUM.ses_ucu.televizyon(), "ses denemeden önce de televizyondaydı")

    async def test_kumanda_ile_alinan_dinleme_birakinca_bosalir_deneme_degil(self):
        a, _ = await self.konsol_ac("k_cccccccccc")
        await self.ustlen(a)
        await self.tv_baglan()
        d, _ = await self.tv_dinleme_ac()
        await self.ustlen(d, "kumanda")
        await self.yolla(d, t="uc", islem="birak", neden="kumanda")
        await self.al(d, "masa_etkin_uc", ben=False)
        self.assertIsNone(self.etkin(), "Seç ile bırakmak dinlemeyi kapatır (deneme değil)")

    async def test_ustlenme_istegi_guncel_dinleyebilirligi_tasir(self):
        await self.tv_baglan()
        d, sd = await self.tv_dinleme_ac(dinleyebilir=False, neden="kaynak_yok")
        await self.yolla(d, t="uc", islem="al", neden="kumanda", guclu=True, dinleyebilir=True)
        await self.al(d, "masa_etkin_uc", ben=True)
        self.assertTrue(sd.uc_dinleyebilir)


if __name__ == "__main__":
    unittest.main()
