# -*- coding: utf-8 -*-
"""SENSEI dinleme ucu (2026-12-02 gece; sunucu/pi/panel/panel.py "etkin uç" bölümü, ses_ucu.py, tur_gunlugu.py,
sunucu/pi/bin/maestro-ses-ucu). SENSEI etkin uç düzenine kalıcı bir dinleme bağlantısıyla (/ws?dinleme=1) katılır ve şimdilik
SES VEREMEZ (uc merhaba ses_verebilir:false). Sahibinin kararları: dinleme SENSEI'de olabilir, ses başka yerde (ya da hiçbir
yerde); "dinleme televizyondaysa ses de televizyondadır" değişmezi sürer; SENSEI'den onay yok; tanıma belirteci yalnız etkin
uçken; "başında" yalnız son sözle; kalıcı dinleme bağlantısı görünür sayılmaz ve oturumu açık tutmaz.
Gerçek panel (aiohttp sınama istemcisi), gerçek konsol ve masa WebSocket'leri, televizyonun sayfası ve dinleme bağlantısı.

Çalıştırma:  python -m unittest test_panel_sensei_uc -v   (sunucu/posta içinde)
"""
import asyncio
import contextlib
import importlib.machinery
import importlib.util
import io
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
from test_panel_etkin_uc import IZIN_ACIK, EtkinUcTemel  # noqa: E402
from test_panel_kaynak import SENSEI, SahteHTTP  # noqa: E402
from test_panel_masa import AJAN  # noqa: E402
from test_panel_ses_ucu import TV_AJAN, mp3  # noqa: E402

SENSEI_UC = "ajan:" + SENSEI
KONSOL_A = "konsol:k_aaaaaaaaaa"


class SttYanit:
    status = 200

    async def json(self):
        return {"token": "sahte-belirtec"}

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False


class SahteHTTPStt(SahteHTTP):
    """ElevenLabs'in yerine: seslendirme SahteHTTP gibi; tek kullanımlık tanıma belirteci isteğini sayar ve sahte belirteç döner."""

    def __init__(self):
        super().__init__()
        self.stt = self.stt_kopuk = 0

    def post(self, url, headers=None, json=None, timeout=None):
        if url.endswith("/v1/single-use-token/realtime_scribe"):
            self.stt += 1
            if self.stt_kopuk > 0:
                self.stt_kopuk -= 1
                raise panel.aiohttp.ClientConnectionError("sahte kopma")
            return SttYanit()
        return super().post(url, headers=headers, json=json, timeout=timeout)


class SenseiTemel(EtkinUcTemel):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.sensei_kaydi = next(a for a in panel.AG["liste"] if a.get("id") == SENSEI)
        self.sensei_kaydi["izinler"] = dict(IZIN_ACIK)
        o = panel.OTURUM
        o.sensei_son_soz, o.sensei_ses_not_an = None, 0.0
        self.addCleanup(setattr, o, "sensei_son_soz", None)
        self.addCleanup(setattr, o, "sensei_ses_not_an", 0.0)
        # notun ve sahte seslerin kısa çalması SENSEI'nin sözünü yankı saymasın (kapı ve içerik süzgeci ayrı sınanır)
        self.ayar.update(MAESTRO_SES_KAPI_KUYRUK_MS="0", MAESTRO_KAPI_KISA_SN="0", MAESTRO_YANKI_PENCERE_SN="0")
        self.uretilen = []

        async def ses_uret(metin, onbellek=False, ses_id=None):
            self.uretilen.append((metin, ses_id))
            return ("SAHTE-MP3:" + metin).encode("utf-8")
        self.yama("masa_ses_uret", ses_uret)
        self.http = SahteHTTPStt()                 # KaynakTemel'in temizliği özgün istemciyi geri koyar
        panel.OTURUM.http = self.http

    async def sensei_dinleme_ac(self, dinleyebilir=True, ses_verebilir=False, neden=""):
        """SENSEI istemcisinin kalıcı dinleme bağlantısı (sözleşme: önce gorunur:false, sonra uç merhabası)."""
        once = set(panel.MASA_BAGLANTILAR)
        ws = await self.c.ws_connect("/ws?dinleme=1", headers=self.masa_basligi(**{"X-Maestro-Masa": SENSEI,
                                                                                  "X-Maestro-Masa-Oturum": "1000"}))
        self.addAsyncCleanup(ws.close)
        await self.al(ws, "masa_durum")
        sunucu = next(w for w in panel.MASA_BAGLANTILAR if w not in once)
        await self.yolla(ws, t="gorunur", v=False)
        await self.tanis(ws, sunucu, tur="sensei", dinleyebilir=dinleyebilir, ses_verebilir=ses_verebilir, neden=neden,
                         etkin_idi=False, aec=False)
        return ws, sunucu

    async def sensei_eski_ac(self):
        """SENSEI'nin eski tur bağlantısı (dinleme=1 yok)."""
        once = set(panel.MASA_BAGLANTILAR)
        ws, _ = await self.sensei_baglan()
        return ws, next(w for w in panel.MASA_BAGLANTILAR if w not in once)

    def tur_kaynagi(self, m):
        """Sözün turdaki kaynağı (karakter dahil: Oturum.gonder'deki sıra)."""
        k = panel.OTURUM.kaynak_coz(m)
        panel.OTURUM.karakter_bul(m, k)
        return k

    def tv_sesleri(self):
        return tv_kipi.tv_baglantilari(panel.OTURUM.baglantilar)

    async def komut(self, hedef):
        r = await self.c.post("/api/ses-ucu", json={"hedef": hedef}, headers={"X-Maestro-Yerel": panel.yerel_anahtar()})
        return await r.json()

    def degismez(self):
        if panel.uc_tv_mi(self.etkin()):
            self.assertTrue(panel.OTURUM.ses_ucu.televizyon(), "dinleme televizyondaysa ses de televizyonda olmalı")


class DinlemeBaglantisi(SenseiTemel):
    async def test_gorunur_degil_izin_listesi_ve_gunluk(self):
        s, ss = await self.sensei_dinleme_ac()
        self.assertTrue(ss.dinleme_baglantisi)
        self.assertFalse(getattr(ss, "tv", False), "televizyon değil")
        self.assertFalse(ss.gorunur)
        self.assertTrue(self.toplayici.var("masa bağlantısı dinleme bağlantısı", "ajan=" + SENSEI))
        self.assertTrue(self.toplayici.var("uç tanıştı: SENSEI (sensei)", "dinleyebilir=evet", "ses_verebilir=hayır"))
        self.assertFalse(panel.uc_aec(ss), "SENSEI aec:false bildirdi")
        await self.yolla(s, t="gorunur", v=True)
        await self.yolla(s, t="masa_merhaba", nonce="nonce-0123456789", karsilama=True)
        await self.yolla(s, t="masa_soyle", kod="veda")
        await self.yolla(s, t="araya", olay="kisma")
        await self.sessiz(s, "masa_karsilama")
        self.assertFalse(ss.gorunur, "kalıcı dinleme bağlantısı hiçbir zaman görünür sayılmaz")
        self.assertFalse(ss.masa.merhaba)
        for tur in ("masa_merhaba", "masa_soyle", "araya"):
            self.assertTrue(self.toplayici.var("dinleme bağlantısı iletisi yok sayıldı", "tür=" + tur), tur)
        await self.yolla(s, t="kullanici", metin="yazıyla", sesli=True, mik=False)
        self.assertTrue(await self.kuyruk_bos_mu(), "dinleme bağlantısından yazı yolu yok")
        panel.OTURUM.baglantilar.discard(self.konsol)
        self.assertFalse(panel.gorunen_var(), "telefon bildirimini bastırmaz")
        await self.yolla(s, t="masa_kapat", neden="kapanis")
        await self.bekle_kosul(lambda: ss.masa.kapaniyor)

    async def test_tv_dinleme_baglantisi_ayri_kurallarla(self):
        d, sd = await self.tv_dinleme_ac()
        self.assertTrue(sd.tv_dinleme)
        self.assertFalse(sd.dinleme_baglantisi, "televizyonun yerli dinleme bağlantısı televizyon kurallarıyla")


class Onay(SenseiTemel):
    async def test_senseiden_onay_yok_dinleme_ve_eski_baglanti(self):
        s, _ = await self.sensei_dinleme_ac()
        eski, _ = await self.sensei_eski_ac()
        kayit = await self.kart("r9")
        await self.yolla(s, t="onay_yanit", id="r9", karar="izin", kaynak="ses", soz="onaylıyorum", ozet=kayit["ozet"])
        await self.yolla(eski, t="onay_yanit", id="r9", karar="izin", kaynak="el", ozet=kayit["ozet"])
        await self.yolla(eski, t="onay_yanit", id="r9", karar="ret", kaynak="el", ozet=kayit["ozet"])
        await asyncio.sleep(0.2)
        self.assertIn("r9", panel.OTURUM.bekleyen, "SENSEI'den onay (ret dahil) kabul edilmez")
        self.assertEqual(len([x for x in self.toplayici.satirlar if "SENSEI'den onay kabul edilmez" in x and "kart=r9" in x]), 3)
        self.assertFalse(self.toplayici.var("masa onayı:"), "onay kuralına hiç gelmedi")
        await self.sessiz(eski, "masa_onay_red")


class SesVeremez(SenseiTemel):
    async def test_ses_veremeyen_baglantiya_ses_gitmez_kendiliginden_dahil(self):
        s, ss = await self.sensei_dinleme_ac()
        self.assertFalse(panel.uc_ses_verebilir(SENSEI_UC))
        self.assertNotIn(ss, panel.OTURUM.ses_hedefleri(None), "kendiliğinden tur (kaynaksız) herkese, SENSEI'ye değil")
        n = await panel.OTURUM.ses_gonder(0, mp3(0.01, "x"), None, {"soz": "Arka plan işi bitti."})
        self.assertEqual(n, 1)
        self.assertEqual([o["soz"] for o in self.konsol.sesler()], ["Arka plan işi bitti."])
        await self.sessiz(s, "ses")
        # SENSEI karakterinin "orada" dalı ve ses_uc yönlendirmesi de ses veremeyen bağlantıyı almaz
        k = {"tur": "konsol", "ws": self.konsol, "karakter": "sensei", "sensei_ajan": SENSEI, "ses_uc": SENSEI_UC}
        self.assertEqual(panel.OTURUM.ses_hedefleri(k), [self.konsol])
        self.assertFalse(await panel.ses_cifti(ss, {"t": "ses", "sira": -1, "boyut": 1}, b"x"), "son savunma")
        await self.sessiz(s, "ses")
        # durum ses_verebilir=true: bugünkü gibi SENSEI de alır
        await self.yolla(s, t="uc", islem="durum", dinleyebilir=True, ses_verebilir=True, neden="", aec=False)
        await self.bekle_kosul(lambda: panel.uc_ses_verebilir(SENSEI_UC))
        self.assertIn(ss, panel.OTURUM.ses_hedefleri(None))
        self.assertTrue(self.toplayici.var("uç durumu: SENSEI ses_verebilir=evet"))

    async def test_ucun_karari_bildirimlerden(self):
        self.assertTrue(ses_ucu.ses_verebilir_karari([]), "hiç bildirilmediyse evet")
        self.assertTrue(ses_ucu.ses_verebilir_karari([None, False, True]))
        self.assertFalse(ses_ucu.ses_verebilir_karari([None, False]))
        s, ss = await self.sensei_dinleme_ac()
        eski, es = await self.sensei_eski_ac()
        self.assertFalse(panel.baglanti_ses_alabilir(es), "bildirmeyen eski bağlantı ucun kararına uyar")
        await self.kart("r7")
        await self.yolla(eski, t="masa_merhaba", nonce="nonce-0123456789", karsilama=True)
        await self.al(eski, "masa_karsilama")
        await self.al(eski, "masa_kart_okunamadi", id="r7")
        self.assertNotIn(("r7", panel.OTURUM.bekleyen["r7"]["ozet"]), es.masa.okunan, "sessiz okuma okunmuş sayılmaz")
        await self.sessiz(eski, "ses", 0.3)

    async def test_yerel_uyandirma_ses_cihazda_hicbir_yere_gitmez_yazi_gelir(self):
        a, sa = await self.konsol_ac("k_aaaaaaaaaa")
        await self.ustlen(a)
        s, ss = await self.sensei_dinleme_ac()
        await self.ustlen(s, "dokunma")
        self.assertEqual(self.etkin(), SENSEI_UC)
        self.assertIsNone(panel.OTURUM.etkin_uc.devir, "yerel uyandırmada devir yok")
        await self.mik_soz(s, "disk ne durumda")
        m = await self.soz_al()
        self.assertEqual(panel.OTURUM.ses_hedefleri(self.tur_kaynagi(m)), [], "ses ucu cihaz, devir yok: ses hiçbir yerde")
        await panel.OTURUM.gonder(m)
        await self.metin("Disk yüzde yetmiş bir dolu. ")
        await self.bitir()
        d = await self.al(s, "delta")
        self.assertIn("Disk", d["metin"])
        await self.al(s, "bitti")
        await self.sessiz(s, "ses", 0.5)
        await self.sessiz(a, "ses", 0.2)
        self.assertEqual(self.konsol.sesler(), [])
        satir = tur_gunlugu.satira(m["_olcum"])
        self.assertEqual((satir["soz_uc_tur"], satir["soz_uc"], satir["ses_yeri"]), ("sensei", "SENSEI", "yok"))

    async def test_yerel_uyandirma_ses_tvde_kalir_tur_sesi_tvye(self):
        a, sa = await self.konsol_ac("k_aaaaaaaaaa")
        await self.ustlen(a)
        sayfa, _ = await self.tv_baglan()
        d, sd = await self.tv_dinleme_ac()
        await self.ustlen(d, "kumanda")
        self.assertTrue(panel.OTURUM.ses_ucu.televizyon())
        s, ss = await self.sensei_dinleme_ac()
        await self.ustlen(s, "dokunma")
        self.assertEqual(self.etkin(), SENSEI_UC)
        self.assertTrue(panel.OTURUM.ses_ucu.televizyon(), "SENSEI'ye dokununca ses televizyonda kalır")
        self.assertTrue(self.toplayici.var("etkin uç SENSEI ses veremiyor; ses televizyonda kalıyor"))
        await self.mik_soz(s, "hava nasıl")
        m = await self.soz_al()
        k = self.tur_kaynagi(m)
        self.assertEqual(panel.OTURUM.ses_hedefleri(k), self.tv_sesleri())
        self.assertEqual(await panel.OTURUM.ses_gonder(0, mp3(0.01, "x"), k, {"soz": "Hava güneşli."}), 1)
        b, _ = await self.tv_ses(sayfa)
        self.assertEqual(b["soz"], "Hava güneşli.")
        await self.sessiz(s, "ses")
        self.assertEqual(panel.OTURUM.olcum_yeni(m, k, "sensei", True)["ses_yeri"], "televizyon")

    async def test_panel_sozu_yazisi_gider_sesi_gitmez(self):
        s, ss = await self.sensei_dinleme_ac()
        await self.ustlen(s, "dokunma")
        await self.mik_soz(s, "disk ne durumda")
        k = self.tur_kaynagi(await self.soz_al())
        await panel.OTURUM.kaynaga_soyle(k, "onay_telefonda")
        o = await self.al(s, "masa_soylendi")
        self.assertEqual(o["kod"], "onay_telefonda")
        await self.sessiz(s, "ses")

    async def test_etkin_uc_disindan_sensei_sozu_reddedilir(self):
        a, _ = await self.konsol_ac("k_aaaaaaaaaa")
        await self.ustlen(a)
        s, _ = await self.sensei_dinleme_ac()
        await self.mik_soz(s, "saat kaç")
        r = await self.al(s, "masa_kapi_red", neden="etkin_uc")
        self.assertEqual(r["metin"], "Dinleme şu an konsol üzerinde.")
        self.assertTrue(await self.kuyruk_bos_mu())
        self.assertIsNone(panel.OTURUM.sensei_son_soz, "reddedilen söz 'başında' penceresini açmaz")


class HitapSesYerinde(SenseiTemel):
    async def test_konsoldan_sensei_ses_konsolda_not_bir_kez_maestro_geri(self):
        """2026-12-03 gece (sahibinin kararı: SENSEI'nin sesi yalnız SENSEI'de): ses veremeyen (eski) SENSEI istemcisinde dinleme
        yine SENSEI'ye geçer, ama yanıtı SENSEI'nin sesiyle başka cihazda veren tur olmaz: Maestro yanıtlar, "Sesim şimdilik
        buradan" notu yok."""
        self.ayar["MAESTRO_KARAKTER_SESLERI"] = "sensei=SenseiSes01"
        a, sa = await self.konsol_ac("k_aaaaaaaaaa")
        await self.ustlen(a)
        s, ss = await self.sensei_dinleme_ac()
        await self.mik_soz(a, "Sensei, saat kaç?")
        m = await self.soz_al()
        self.assertEqual(self.etkin(), SENSEI_UC)
        self.assertEqual(panel.OTURUM.etkin_uc.devir, KONSOL_A)
        self.assertNotIn("ses_uc", m, "turun ses ucu SENSEI olmaz")
        k = self.tur_kaynagi(m)
        self.assertEqual((k["karakter"], k.get("sensei_yok")), ("maestro", True), "SENSEI taklit edilmez")
        self.assertEqual(panel.OTURUM.ses_hedefleri(k), [sa], "ses sözün geldiği konsolda (Maestro'nun sesi)")
        await self.sessiz(a, "ses", 0.3)
        self.assertFalse(self.toplayici.var("SENSEI ses notu söylendi"))
        # SENSEI'nin bir sonraki sözünün sesi devrin geldiği konsolda
        await asyncio.sleep(0.3)
        await self.mik_soz(s, "peki yarın", soz_once_ms=[100, 0])
        k2 = self.tur_kaynagi(await self.soz_al())
        self.assertEqual(panel.OTURUM.ses_hedefleri(k2), [sa])
        # SENSEI'de "Maestro, …": devrin geldiği konsola döner
        await asyncio.sleep(0.3)
        await self.mik_soz(s, "Maestro, hava nasıl?", soz_once_ms=[100, 0])
        m3 = await self.soz_al()
        self.assertEqual(self.etkin(), KONSOL_A)
        self.assertEqual(m3["ses_uc"], KONSOL_A)
        self.assertEqual(panel.OTURUM.ses_hedefleri(self.tur_kaynagi(m3)), [sa])
        await self.mik_soz(a, "Sensei, bir şey soracağım", soz_once_ms=[100, 0])
        await self.soz_al()
        self.assertEqual(self.etkin(), SENSEI_UC)
        await self.sessiz(a, "ses", 0.4)
        self.assertFalse(self.toplayici.var("SENSEI ses notu söylendi"))

    async def test_not_ayarla_kapanir(self):
        self.ayar["MAESTRO_SENSEI_SES_NOT_SN"] = "0"
        a, _ = await self.konsol_ac("k_aaaaaaaaaa")
        await self.ustlen(a)
        await self.sensei_dinleme_ac()
        await self.mik_soz(a, "Sensei, saat kaç?")
        await self.soz_al()
        self.assertEqual(self.etkin(), SENSEI_UC)
        await self.sessiz(a, "ses", 0.4)
        self.assertEqual(ses_ucu.sensei_not_sn_coz(""), 600.0)
        self.assertEqual(ses_ucu.sensei_not_sn_coz("bozuk"), 600.0)

    async def test_ses_tvdeyken_hitap_ses_tvde_kalir_not_yok(self):
        sayfa, _ = await self.tv_baglan()
        d, sd = await self.tv_dinleme_ac()
        await self.ustlen(d, "kumanda")
        s, ss = await self.sensei_dinleme_ac()
        await self.mik_soz(d, "Sensei, saat kaç?")
        m = await self.soz_al()
        self.assertEqual(self.etkin(), SENSEI_UC)
        self.assertNotIn("ses_uc", m)
        self.assertTrue(panel.OTURUM.ses_ucu.televizyon(), "ses televizyonda kalır")
        self.degismez()
        self.assertEqual(panel.OTURUM.ses_hedefleri(self.tur_kaynagi(m)), self.tv_sesleri())
        await asyncio.sleep(0.2)
        self.assertFalse(self.toplayici.var("SENSEI ses notu söylendi"), "ses zaten televizyonda: not yok")
        self.assertTrue(self.toplayici.var("hitapla devir: dinleme SENSEI'de, ses televizyonda kalıyor"))
        await self.mik_soz(s, "peki yarın")
        self.assertEqual(panel.OTURUM.ses_hedefleri(self.tur_kaynagi(await self.soz_al())), self.tv_sesleri())
        await self.mik_soz(s, "Maestro, hava nasıl?", soz_once_ms=[100, 0])
        m3 = await self.soz_al()
        self.assertEqual(self.etkin(), "ajan:" + TV_AJAN)
        self.assertEqual(m3["ses_uc"], "ajan:" + TV_AJAN)
        self.degismez()

    async def test_ses_verebilirken_bugunku_davranis(self):
        a, sa = await self.konsol_ac("k_aaaaaaaaaa")
        await self.ustlen(a)
        s, ss = await self.sensei_dinleme_ac(ses_verebilir=True)
        await self.mik_soz(a, "Sensei, saat kaç?")
        m = await self.soz_al()
        self.assertEqual(m["ses_uc"], SENSEI_UC, "ses SENSEI'nin hoparlöründen")
        self.assertEqual(panel.OTURUM.ses_hedefleri(self.tur_kaynagi(m)), [ss])
        # 2026-12-03 gece (karakter cihaza sabit): Maestro sözün geldiği konsolda kısa bırakış söyler (kendi sesiyle)
        b = await self.al(a, "ses", 3.0, kod="sensei_devir")
        self.assertIn(b["soz"], ses_ucu.MAESTRO_BIRAKIR)
        self.assertFalse(self.toplayici.var("SENSEI ses notu"))


class Stt(SenseiTemel):
    async def stt(self, ajan=SENSEI):
        r = await self.c.post("/api/stt-token", headers=self.masa_basligi(**{"X-Maestro-Masa": ajan, "X-Maestro-Masa-Oturum": "1000"}))
        return r.status, await r.json()

    async def test_belirtec_yalniz_etkin_uckken_ve_izinle(self):
        s, _ = await self.sensei_dinleme_ac()
        self.assertEqual(await self.stt(), (403, {"hata": "etkin_degil"}))
        self.assertTrue(self.toplayici.var("konuşma tanıma belirteci SENSEI'ye verilmedi", "neden=etkin_degil"))
        self.assertEqual(self.http.stt, 0, "ElevenLabs'e gidilmedi")
        await self.ustlen(s, "dokunma")
        self.assertEqual(await self.stt(), (200, {"token": "sahte-belirtec"}))
        self.assertEqual(self.http.stt, 1)
        self.sensei_kaydi["izinler"] = dict(IZIN_ACIK, dinleme=False)
        self.assertEqual(await self.stt(), (403, {"hata": "dinleme_izni"}))
        self.ayar["MAESTRO_ETKIN_UC"] = "kapali"
        self.assertEqual((await self.stt())[0], 200, "etkin uç ayarı kapalı: bugünkü gibi")
        self.ayar["MAESTRO_ETKIN_UC"] = ""
        self.assertEqual((await self.stt(AJAN))[0], 200, "Ana PC'ye bugünkü gibi")

    async def test_kopan_baglanti_bir_kez_yinelenir(self):
        """2026-12-22: ElevenLabs'e bağlanamayınca uç yığın iziyle 500 dönüyordu."""
        self.ayar["MAESTRO_ETKIN_UC"] = "kapali"
        self.http.stt_kopuk = 1
        self.assertEqual((await self.stt(), self.http.stt), ((200, {"token": "sahte-belirtec"}), 2))
        self.http.stt_kopuk = 9
        kod, j = await self.stt()
        self.assertEqual((kod, self.http.stt), (502, 4))
        self.assertIn("ulaşılamadı", j["hata"])


class Basinda(SenseiTemel):
    async def test_bagli_ama_etkin_degil_basinda_degil(self):
        s, ss = await self.sensei_dinleme_ac()
        eski, es = await self.sensei_eski_ac()
        self.assertIn(self.konsol, panel.OTURUM.baglantilar, "görünür konsol açık")
        # televizyondakinin aynısı: SENSEI'nin kendisi saymaz, görünür konsol sekmesi (genel kural) sayar
        self.assertTrue(panel.OTURUM.sahip_basinda({"tur": "masa", "ws": ss, "ajan": SENSEI}),
                        "görünür konsol açık: televizyondaki gibi genel kural")
        self.assertTrue(panel.OTURUM.sahip_basinda({"tur": "konsol", "ws": self.konsol}), "konsol bugünkü gibi")
        panel.OTURUM.baglantilar.discard(self.konsol)
        self.assertFalse(panel.OTURUM.sahip_basinda({"tur": "masa", "ws": ss, "ajan": SENSEI}),
                         "açık dinleme bağlantısı başında saymaz (yalnız sensei_basinda)")
        self.assertFalse(panel.OTURUM.sahip_basinda({"tur": "masa", "ws": es, "ajan": SENSEI}), "eski tur bağlantısı da")

    async def test_etkin_ve_sozle_basinda_sure_dolunca_degil(self):
        s, ss = await self.sensei_dinleme_ac()
        await self.ustlen(s, "dokunma")
        await self.mik_soz(s, "çöp kutusunu boşalt")
        k = self.tur_kaynagi(await self.soz_al())
        self.assertTrue(k["sinirli"], "SENSEI sınırlı kalır")
        panel.OTURUM.baglantilar.discard(self.konsol)
        self.assertEqual(panel.OTURUM.sensei_son_soz[0], SENSEI)
        self.assertTrue(panel.sensei_basinda())
        self.assertTrue(panel.OTURUM.sahip_basinda(k))
        self.assertTrue(panel.gorunen_var(), "yanıt bildirimi telefona gitmez")
        panel.OTURUM.sensei_son_soz = (SENSEI, time.time() - 121)
        self.assertFalse(panel.sensei_basinda(), "pencere (120 sn) doldu")
        self.assertFalse(panel.OTURUM.sahip_basinda(k))
        self.assertFalse(panel.gorunen_var())
        self.ayar["MAESTRO_TV_BASINDA_SN"] = "300"
        self.assertTrue(panel.sensei_basinda(), "SENSEI süresi boşsa televizyonunki")
        self.ayar["MAESTRO_SENSEI_BASINDA_SN"] = "60"
        self.assertFalse(panel.sensei_basinda())
        self.ayar["MAESTRO_SENSEI_BASINDA_SN"] = "0"
        panel.OTURUM.sensei_son_soz = (SENSEI, time.time())
        self.assertFalse(panel.sensei_basinda(), "0: SENSEI hiç başında saymaz")
        self.ayar["MAESTRO_SENSEI_BASINDA_SN"] = ""
        self.assertTrue(panel.sensei_basinda())
        a, _ = await self.konsol_ac("k_aaaaaaaaaa")
        await self.ustlen(a)
        self.assertFalse(panel.sensei_basinda(), "etkin uç başka yerde: başında değil")


class BosKapat(SenseiTemel):
    async def test_yalniz_dinleme_baglantisi_oturumu_acik_tutmaz(self):
        o = panel.OTURUM
        o.son_etkinlik = time.time() - 7 * 3600
        self.addCleanup(setattr, o, "son_etkinlik", time.time())
        o.baglantilar.discard(self.konsol)
        await self.sensei_dinleme_ac()
        self.assertTrue(o.bos_kapatilabilir(), "yalnız dinleme bağlantısı varken kapatılabilir")
        o.son_etkinlik = time.time()
        self.assertFalse(o.bos_kapatilabilir(), "etkinlik yeni")
        o.son_etkinlik = time.time() - 7 * 3600
        d, sd = await self.tv_dinleme_ac()
        self.assertFalse(o.bos_kapatilabilir(), "televizyon bağlantısı bugünkü gibi açık tutar")
        await d.close()
        await self.bekle_kosul(lambda: sd not in o.baglantilar)
        self.assertTrue(o.bos_kapatilabilir())
        await self.sensei_eski_ac()
        self.assertFalse(o.bos_kapatilabilir(), "eski tur bağlantısı açık tutar")


class ApiSesUcu(SenseiTemel):
    async def test_sensei_bagli_degil_ya_da_dinleyemiyor(self):
        j = await self.komut("sensei")
        self.assertEqual((j["tamam"], j["cumle"], j["neden"]), (False, ses_ucu.SENSEI_GECEMEDIM, "bagli_degil"))
        self.assertEqual((await self.komut("durum"))["sensei"], {"bagli": False, "dinleyebilir": False, "ses_verebilir": False})
        await self.sensei_dinleme_ac(dinleyebilir=False, neden="mikrofon_yok")
        j = await self.komut("sensei")
        self.assertEqual((j["tamam"], j["neden"]), (False, "dinleyemez"))
        self.assertIsNone(self.etkin())
        self.assertTrue(self.toplayici.var("SENSEI'ye geçilemedi: neden=dinleyemez"))
        r = await self.c.post("/api/ses-ucu", json={"hedef": "salon"}, headers={"X-Maestro-Yerel": panel.yerel_anahtar()})
        self.assertEqual(r.status, 400)
        self.assertIn("sensei", (await r.json())["neden"])

    async def test_izin_kapaliyken_gecemez(self):
        self.sensei_kaydi["izinler"] = dict(IZIN_ACIK, dinleme=False)
        await self.sensei_dinleme_ac()
        j = await self.komut("sensei")
        self.assertEqual((j["tamam"], j["neden"]), (False, "izin_kapali"))

    async def test_konsoldan_sensei_ve_cihazla_donus(self):
        a, sa = await self.konsol_ac("k_aaaaaaaaaa")
        await self.ustlen(a)
        s, ss = await self.sensei_dinleme_ac()
        self.assertEqual((await self.komut("durum"))["sensei"], {"bagli": True, "dinleyebilir": True, "ses_verebilir": False})
        j = await self.komut("sensei")
        self.assertEqual((j["tamam"], j["cumle"]), (True, "Dinleme SENSEI'de. Sesim şimdilik konsol üzerinde kalıyor."))
        self.assertEqual((self.etkin(), panel.OTURUM.etkin_uc.devir), (SENSEI_UC, KONSOL_A))
        await self.al(s, "masa_etkin_uc", ben=True)
        self.assertTrue(self.toplayici.var("etkin uç: konsol → SENSEI", "neden=istek"))
        self.assertEqual((await self.komut("durum"))["dinleme"]["tur"], "sensei")
        j = await self.komut("sensei")
        self.assertEqual(j["cumle"], "Dinleme SENSEI'de. Sesim şimdilik konsol üzerinde kalıyor.", "zaten SENSEI'de")
        j = await self.komut("cihaz")
        self.assertIn(j["cumle"], tv_kipi.DONUS["maestro"])
        self.assertEqual(self.etkin(), KONSOL_A)
        await self.al(a, "masa_etkin_uc", ben=True)

    async def test_cihaz_donulecek_uc_yoksa_sensei_dinlemeyi_korur(self):
        """2026-12-03 gece (sahibinin ilkesi: geçiş ya tam olur ya da olmaz; hiçbir geçiş "dinleyen uç yok"a düşürmez): dönülecek
        dinleyen cihaz yoksa SENSEI dinlemeyi korur ve gerçek söylenir (eskiden dinleme boşalıyordu)."""
        panel.OTURUM.baglantilar.discard(self.konsol)
        await self.sensei_dinleme_ac()
        j = await self.komut("sensei")
        self.assertEqual(j["cumle"], "Dinleme SENSEI'de. " + ses_ucu.SENSEI_SES_YOK)
        j = await self.komut("cihaz")
        self.assertEqual((j["tamam"], j["cumle"]), (False, tv_kipi.gecis_yok_cumlesi("donus", "yok", "SENSEI")))
        self.assertEqual(self.etkin(), SENSEI_UC)
        d = (await self.komut("durum"))["dinleme"]
        self.assertEqual(d["uc"], "SENSEI")

    async def test_ses_tvdeyken_sensei_ve_tvye_donus(self):
        sayfa, _ = await self.tv_baglan()
        d, sd = await self.tv_dinleme_ac()
        await self.ustlen(d, "kumanda")
        await self.sensei_dinleme_ac()
        j = await self.komut("sensei")
        self.assertEqual(j["cumle"], "Dinleme SENSEI'de. Ses televizyonda kalıyor.")
        self.assertTrue(panel.OTURUM.ses_ucu.televizyon())
        self.assertEqual(self.etkin(), SENSEI_UC)
        self.degismez()
        j = await self.komut("cihaz")
        self.assertIn(j["cumle"], tv_kipi.DONUS["maestro"])
        self.assertEqual(self.etkin(), "ajan:" + TV_AJAN, "devrin geldiği televizyona (ses de orada: tutarlı)")
        self.degismez()

    async def test_ses_verebilen_sensei_sesi_de_alir(self):
        sayfa, _ = await self.tv_baglan()
        d, sd = await self.tv_dinleme_ac()
        await self.ustlen(d, "kumanda")
        await self.sensei_dinleme_ac(ses_verebilir=True)
        j = await self.komut("sensei")
        self.assertEqual((j["tamam"], j["cumle"]), (True, ses_ucu.SENSEI_DINLEME))
        self.assertFalse(panel.OTURUM.ses_ucu.televizyon(), "ses SENSEI'ye (televizyondan çekildi)")
        self.degismez()


class SesUcuBetigi(unittest.TestCase):
    def betik(self):
        yol = os.path.join(BURA, "..", "pi", "bin", "maestro-ses-ucu")
        yukleyici = importlib.machinery.SourceFileLoader("maestro_ses_ucu_betik", yol)
        modul = importlib.util.module_from_spec(importlib.util.spec_from_loader(yukleyici.name, yukleyici))
        yukleyici.exec_module(modul)
        return modul

    def test_sensei_secenegi(self):
        b = self.betik()
        giden = []

        def istek(govde):
            giden.append(govde)
            return {"tamam": True, "cumle": "Dinleme SENSEI'de."}
        cikis = io.StringIO()
        self.assertEqual(b.ana(["sensei"], istek_=istek, cikis=cikis), 0)
        self.assertEqual(giden, [{"hedef": "sensei"}])
        self.assertEqual(json.loads(cikis.getvalue())["cumle"], "Dinleme SENSEI'de.")
        self.assertIn("maestro-ses-ucu sensei", b.__doc__)
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            b.ana(["salon"], istek_=istek, cikis=cikis)


if __name__ == "__main__":
    unittest.main()
