# -*- coding: utf-8 -*-
"""Panelin masa bağlantısı (Aşama 7.4; sunucu/pi/panel/panel.py + masa.py), gerçek uygulama (uygulama()) ve aiohttp sınama
istemcisiyle: sınıflama (yerel anahtar + X-Maestro-Masa), panel tarafındaki HTTP ve WebSocket izin listeleri, olay süzgeci,
karşılama, kartın sesle okunması, onay kuralı (sesle / elle; sıradan, posta, "her zaman sor"), günlük, konsol ve Slack'e
yansıma, ajan başına dinleme ayarı. Claude süreci ve seslendirme taklit edilir; ağ, ElevenLabs ve Cloudflare kullanılmaz.

Çalıştırma:  python -m unittest test_panel_masa -v   (sunucu/posta içinde)
"""
import asyncio
import itertools
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

BURA = os.path.dirname(os.path.abspath(__file__))
os.environ["MAESTRO_POSTA_KOK"] = BURA
sys.path.insert(0, BURA)
sys.path.insert(0, os.path.join(BURA, "..", "pi", "panel"))
import aiohttp  # noqa: E402
from aiohttp.test_utils import TestClient, TestServer  # noqa: E402

import cf_erisim  # noqa: E402
import masa  # noqa: E402
import panel  # noqa: E402
from test_onay import AUD, TAKIM, jwks, jwt_uret  # noqa: E402
from test_panel_onay import SahteSurec, SahteWS  # noqa: E402

ANAHTAR = "panel-yerel-anahtar-sinama-0123456789"
AJAN, BASKA = "aj_0123456789ab", "aj_bbbbbbbbbbbb"
ACIK = {"masa": True, "dinleme": True, "el": True, "ogretme": False}       # merkez izinleri bildirmiyorsa (eski merkez) ya da hepsi açıksa


class Toplayici(logging.Handler):
    def __init__(self):
        super().__init__(logging.DEBUG)
        self.satirlar = []

    def emit(self, kayit):
        self.satirlar.append(kayit.getMessage())

    def var(self, *parcalar):
        return any(all(p in s for p in parcalar) for s in self.satirlar)


class PanelMasaTemel(unittest.IsolatedAsyncioTestCase):
    if os.name == "nt":                     # Windows'ta aiodns seçici döngü ister (Pi'de gerekmez)
        loop_factory = asyncio.SelectorEventLoop

    async def asyncSetUp(self):
        self.dizin = tempfile.mkdtemp(prefix="panel-masa-")
        self.addCleanup(shutil.rmtree, self.dizin, ignore_errors=True)
        self.ayar = {"MAESTRO_CF_TAKIM": TAKIM, "MAESTRO_CF_AUD": AUD, "MAESTRO_SAHIP_EPOSTA": "sahip@ornek.com", "MAESTRO_MASA_POSTA": "1"}
        self.ayar["MAESTRO_GIRIS_DENETIM"] = "uyar"  # giriş kapısı test_panel_giris'te; burada uçların kendi kapısı sınanıyor
        self.ayar["MAESTRO_MASA_ONAY_AJAN"] = AJAN
        anahtarlar = cf_erisim.anahtarlar_coz(jwks())
        self.tts_metinleri, self.tts_kapi = [], None

        async def cf_anahtarlar(takim, yenile=False):
            return anahtarlar

        async def bildir(*a, **k):
            return 0

        async def ses_uret(metin, onbellek=False):
            self.tts_metinleri.append((metin, onbellek))
            if self.tts_kapi is not None and metin.startswith("Onayınızı"):
                await self.tts_kapi.wait()
            return ("SAHTE-MP3:" + metin).encode("utf-8")

        self.yama("yerel_anahtar", lambda: ANAHTAR)
        self.yama("ops_env", lambda: dict(self.ayar))
        self.yama("cf_anahtarlar", cf_anahtarlar)
        self.yama("bildir", bildir)
        self.yama("masa_ses_uret", ses_uret)
        self.yama("MASA_AYAR_DOSYASI", os.path.join(self.dizin, "masa-ayar.json"))
        self.yama("SES_ID", "OrnekSes0001")          # MAESTRO_SES; boşken sesli yanıt kapalıdır
        eski_el, eski_posta_el = masa.EL_EN_AZ_SN, masa.POSTA_EL_EN_AZ_SN
        masa.EL_EN_AZ_SN, masa.POSTA_EL_EN_AZ_SN = 0.3, 0.6           # sınama hızlı koşsun; oran gerçektekiyle aynı (posta daha uzun)
        self.ayar["MAESTRO_MASA_POSTA_EL_SN"] = "0"                   # aralık dışı: yukarıdaki 0.6 geçerli olur (şemanın 2 sn'si değil)
        self.addCleanup(setattr, masa, "EL_EN_AZ_SN", eski_el)
        self.addCleanup(setattr, masa, "POSTA_EL_EN_AZ_SN", eski_posta_el)
        self.yama("MASA_POSTA_KOTA", masa.Kota())
        self.yardimci_cagrilari, self.yardimci_sonuc = [], {"tamam": True, "durum": "gonderildi", "not": "Gönderildi · 14:32"}

        async def yardimci(*arg, **kw):                    # iç onay yardımcısı (Graph gönderimi) taklidi
            self.yardimci_cagrilari.append(arg)
            s = self.yardimci_sonuc
            return (await s(*arg)) if callable(s) else dict(s)
        self.yama("posta_yardimci", yardimci)
        self.toplayici = Toplayici()
        eski_duzey = panel.GUNLUK.level
        panel.GUNLUK.setLevel(logging.DEBUG)
        panel.GUNLUK.addHandler(self.toplayici)
        self.addCleanup(panel.GUNLUK.setLevel, eski_duzey)
        self.addCleanup(panel.GUNLUK.removeHandler, self.toplayici)
        o = panel.OTURUM
        o.baglantilar.clear()
        o.gecmis.clear()
        o.bekleyen.clear()
        o.oto_bitis, o.kesildi = 0, False
        while not o.kuyruk.empty():
            o.kuyruk.get_nowait()
        panel.ONAY_KAPANAN.clear()
        panel.ONAY_DINLEYICI.clear()
        panel.ONAY_DUYURU.clear()
        panel.MASA_BAGLANTILAR.clear()
        panel.MASA_SON_SOZ.clear()                  # çift söz ayıklamanın son sözleri (2026-12-01)
        o.karakter_durum.clear()                    # hitapla devir: cihaz başına son karakter
        o.yerel_notlar.clear()                      # hızlı yol notu bir önceki sınamadan sızmasın
        o.son_tts, o.kesinti = None, None           # son sesli tur ve kesinti notu (2026-12-01)
        # tek ses ucu ve mikrofon kapısı (2026-12-02): ses ucu, son seslendirilen metin ve televizyon gösterimi sızmasın
        o.ses_ucu, o.soylenen = panel.ses_ucu.SesUcu(), panel.ses_ucu.SonSoylenen()
        o.etkin_uc, o.tv_son_soz = panel.ses_ucu.EtkinUc(), None   # etkin uç (2026-12-02 gece) sızmasın
        o.uc_deneme = None
        panel.TV_GOSTERIM.update(kimlikler=[], ogeler=[], an=0.0)
        panel.PENCERE_AN.clear()
        panel.PENCERE_TUR_NO.clear()                   # pencerelerin turu (2026-12-02 H3)
        panel.POSTA.clear()
        panel.POSTA_ISLENEN.clear()
        panel.AG.update(liste=[{"id": AJAN, "ad": "Ana PC", "durum": "etkin", "cevrimici": True, "bilgi": {"os": "windows"}}])
        self.addCleanup(panel.AG.update, liste=[], erisim=None, neden="", zaman=0, uyan=None)
        self.surec = SahteSurec()
        o.p = self.surec
        self.addAsyncCleanup(self.temizle)
        self.konsol = SahteWS()                              # konsola (tarayıcılara) yapılan yayınlar
        o.baglantilar.add(self.konsol)
        app = panel.uygulama()
        app.on_startup.remove(panel.basla)
        app.on_cleanup.remove(panel.bitir)
        self.c = TestClient(TestServer(app))
        await self.c.start_server()
        self.addAsyncCleanup(self.c.close)
        self.kaynak = "http://" + str(self.c.make_url("/")).split("://", 1)[1].rstrip("/")

    def yama(self, ad, deger):
        eski = getattr(panel, ad)
        setattr(panel, ad, deger)
        self.addCleanup(setattr, panel, ad, eski)

    async def temizle(self):
        if self.tts_kapi is not None:
            self.tts_kapi.set()
        o = panel.OTURUM
        for k in list(o.bekleyen.values()):
            k["gorev"].cancel()
        o.bekleyen.clear()
        o.p, o.oto_bitis, o.kesildi = None, 0, False
        o.t, o.mesgul = None, False
        o.bos.set()
        panel.onay_slack_yayinla(None, None)
        for g in list(panel._MASA_GOREV):
            g.cancel()
        await asyncio.sleep(0)

    # ------------------------------------------------------------------ yardımcılar
    def masa_basligi(self, **degisen):
        h = {"X-Maestro-Yerel": ANAHTAR, "X-Maestro-Masa": AJAN, "X-Maestro-Masa-Oturum": "1"}
        h.update(degisen)
        return {k: v for k, v in h.items() if v is not None}

    def tarayici(self, **degisen):
        h = {"Origin": self.kaynak, "Cf-Ray": "8e1f2a3b4c5d6e7f-IST", "Sec-Fetch-Site": "same-origin", "X-Maestro-Posta": "1",
             "Cf-Access-Jwt-Assertion": jwt_uret(email="sahip@ornek.com")}
        h.update(degisen)
        return {k: v for k, v in h.items() if v is not None}

    async def kart(self, kimlik="r1", komut="rm -rf /tmp/deneme", arac="Bash", **girdi_ek):
        await panel.OTURUM.isle({"type": "control_request", "request_id": kimlik,
                                 "request": {"subtype": "can_use_tool", "tool_name": arac, "input": dict({"command": komut}, **girdi_ek)}})
        return panel.OTURUM.bekleyen.get(kimlik)

    def yanitlar(self):
        return [(y["response"]["request_id"], y["response"]["response"]["behavior"]) for y in self.surec.stdin.yazilan
                if y.get("type") == "control_response"]

    def yayin(self, tur):
        return [o for o in self.konsol.olaylar if o.get("t") == tur]

    async def al(self, ws, tur, sure=3.0, **esit):
        """`tur` olayını (alanları `esit` ile eşleşen) bekler; aradaki ikili iletiler self.ikili'ye düşer."""
        son = time.monotonic() + sure
        while True:
            m = await ws.receive(timeout=max(0.05, son - time.monotonic()))
            if m.type == aiohttp.WSMsgType.BINARY:
                self.ikili.append(m.data)
                continue
            if m.type != aiohttp.WSMsgType.TEXT:
                self.fail("bağlantı kapandı, %s gelmedi" % tur)
            o = json.loads(m.data)
            self.gelen.append(o)
            if o.get("t") == tur and all(o.get(k) == v for k, v in esit.items()):
                return o

    async def sessiz(self, ws, tur, sure=0.3, **esit):
        try:
            o = await self.al(ws, tur, sure, **esit)
        except asyncio.TimeoutError:
            return
        self.fail("beklenmeyen %s: %r" % (tur, o))

    async def masa_baglan(self, **baslik):
        self.gelen, self.ikili = [], []
        ws = await self.c.ws_connect("/ws", headers=self.masa_basligi(**baslik))
        self.addAsyncCleanup(ws.close)
        d = await self.al(ws, "masa_durum")
        return ws, d

    def masa_ws(self):
        self.assertEqual(len(panel.MASA_BAGLANTILAR), 1)
        return next(iter(panel.MASA_BAGLANTILAR))

    async def yolla(self, ws, **ileti):
        await ws.send_str(json.dumps(ileti))

    async def merhaba(self, ws, nonce="nonce-0123456789", karsilama=True):
        await self.yolla(ws, t="masa_merhaba", nonce=nonce, karsilama=karsilama)
        return await self.al(ws, "masa_karsilama", nonce=nonce)

    async def onay(self, ws, kayit, kimlik="r1", **ileti):
        await self.yolla(ws, **dict({"t": "onay_yanit", "id": kimlik, "karar": "izin", "kaynak": "el", "ozet": kayit["ozet"]}, **ileti))

    def slack_dinle(self, duyuru=True):
        """Slack dinleyicisi (slack.py) yerine akış kuyruğu; duyuru=True: ?duyuru=1 ile bağlanmış gibi."""
        q = asyncio.Queue()
        panel.ONAY_DINLEYICI.add(q)
        if duyuru:
            panel.ONAY_DUYURU.add(q)
        return q

    @staticmethod
    def bosalt(q):
        olaylar = []
        while not q.empty():
            olaylar.append(q.get_nowait())
        return olaylar

    async def bekle_kosul(self, kosul, sure=3.0):
        son = time.monotonic() + sure
        while not kosul():
            if time.monotonic() > son:
                self.fail("koşul gerçekleşmedi")
            await asyncio.sleep(0.01)


class Siniflama(PanelMasaTemel):
    async def test_masa_ayar_ucu_siniflara_gore(self):
        r = await self.c.get("/masa/ayar", headers=self.masa_basligi())
        self.assertEqual((r.status, await r.json()), (200, {"dinleme": True, "hassasiyet": 5, "izinler": ACIK}))
        durumlar = {
            "başlıksız": ({}, 403, "yalnız masa"),
            "yalnız yerel anahtar (masa başlığı yok)": ({"X-Maestro-Yerel": ANAHTAR}, 403, "yalnız masa"),
            "tarayıcı (Access), masa başlığı yok": (self.tarayici(), 403, "yalnız masa"),
            "masa başlığı, anahtar yok": ({"X-Maestro-Masa": AJAN}, 403, "yetkisiz"),
            "masa başlığı, yanlış anahtar": (self.masa_basligi(**{"X-Maestro-Yerel": "y" * len(ANAHTAR)}), 403, "yetkisiz"),
            "masa başlığı, biçimsiz kimlik": (self.masa_basligi(**{"X-Maestro-Masa": "aj_KOTU"}), 403, "yetkisiz"),
            "masa başlığı, biçimsiz oturum": (self.masa_basligi(**{"X-Maestro-Masa-Oturum": "x1"}), 403, "yetkisiz"),
            "yalnız oturum başlığı": (self.masa_basligi(**{"X-Maestro-Masa": None}), 403, "yetkisiz"),
            "masa + Cf-Ray": (self.masa_basligi(**{"Cf-Ray": "abc"}), 403, "yetkisiz"),
            "masa + Origin": (self.masa_basligi(Origin=self.kaynak), 403, "yetkisiz"),
            "masa + Access belirteci": (dict(self.tarayici(), **self.masa_basligi()), 403, "yetkisiz"),
        }
        for ad, (baslik, durum, metin) in durumlar.items():
            with self.subTest(ad):
                r = await self.c.get("/masa/ayar", headers=baslik)
                self.assertEqual(r.status, durum)
                self.assertIn(metin, (await r.json())["hata"])
        self.assertTrue(self.toplayici.var("masa başlığı reddedildi", "anahtar olmadan", "ajan=" + AJAN))
        self.assertTrue(self.toplayici.var("masa başlığı reddedildi", "biçimi geçersiz", "ajan=biçimsiz"))
        self.assertTrue(self.toplayici.var("masa başlığı reddedildi", "tarayıcı ya da tünel"))
        self.assertFalse(any(ANAHTAR in s for s in self.toplayici.satirlar), "anahtar günlüğe yazılmaz")

    async def test_sahte_masa_basligiyla_websocket_acilmaz(self):
        for baslik in ({"X-Maestro-Masa": AJAN}, self.masa_basligi(**{"X-Maestro-Yerel": "z" * 40})):
            with self.assertRaises(aiohttp.WSServerHandshakeError) as h:
                await self.c.ws_connect("/ws", headers=baslik)
            self.assertEqual(h.exception.status, 403)
        self.assertEqual(panel.MASA_BAGLANTILAR, set())

    async def test_panelin_izin_listesi_anahtarli_ic_uclari_kapatir(self):
        # Merkez her masa isteğine yerel anahtarı ekler: anahtara bakan iç uçlar masa sınıfına 404 olmalı (işleyiciye ulaşmadan).
        yasak = [("POST", "/api/mcp", {"gorev": "x"}), ("POST", "/api/bildir", {"baslik": "sahte", "metin": "x"}),
                 ("POST", "/api/pencere", {"islem": "liste"}), ("POST", "/api/posta/yayinla", {"tid": "t_0123456789"}),
                 ("POST", "/api/posta/yenile", {"tid": "t_0123456789"}), ("GET", "/api/onay-slack/akis", None),
                 ("POST", "/api/onay-slack/karar", {}), ("POST", "/api/onay", {"id": "r1", "karar": "ret"}),
                 ("POST", "/api/posta/onay", {}), ("POST", "/api/posta/kapat", {}), ("GET", "/api/ag/ajanlar", None), ("GET", "/api/ag/ozet", None),
                 ("POST", "/api/ag/kod", {}), ("POST", "/api/masa/ayar", {"ajan": AJAN, "dinleme": False}), ("GET", "/api/ayar", None),
                 ("POST", "/api/ag/kisayol", {"ajan": AJAN, "kisayol": "ekran_goruntusu"}),          # Aşama 9.2: masa ekran/kısayol alamaz
                 ("POST", "/api/ag/kisayol", {"ajan": AJAN, "kisayol": "kilitle"}), ("POST", "/api/ag/kisayol/", {}),
                 ("POST", "/api/ag/tv/bul", {}), ("POST", "/api/ag/tv/ekle", {"adres": "192.168.1.60", "ad": "Salon TV"}),   # Aşama 10: masa
                 ("POST", "/api/ag/tv/sil", {"cihaz": "tv_0123456789ab"}),                                                    # televizyon ekleyemez/silemez
                 ("GET", "/sw.js", None), ("GET", "/api/push-anahtar", None), ("POST", "/api/push-abone", {}),
                 ("POST", "/api/pencere-kapat", {"hepsi": True}), ("POST", "/api/yukle", None), ("GET", "/gelen/x.png", None),
                 ("GET", "/paylas/" + "a" * 32 + ".png", None), ("POST", "/", None), ("POST", "/masa/ayar", {})]
        for yontem, yol, govde in yasak:
            with self.subTest(yol=yol, yontem=yontem):
                r = await self.c.request(yontem, yol, json=govde, headers=self.masa_basligi())
                self.assertEqual(r.status, 404)
                self.assertTrue(self.toplayici.var("masa isteği izin listesinde değil", "ajan=" + AJAN, yol))
        self.assertEqual(self.yayin("sistem_mesaj"), [], "/api/bildir işleyicisi çalışmadı")
        self.assertFalse(panel.OTURUM.bekleyen)
        # aynı istek masa başlığı olmadan (düz yerel araç): kapı masa sınıfıdır, yerel araçların davranışı değişmedi
        r = await self.c.post("/api/bildir", json={"baslik": "yerel", "metin": "deneme"}, headers={"X-Maestro-Yerel": ANAHTAR})
        self.assertEqual(r.status, 200)
        self.assertEqual(len(self.yayin("sistem_mesaj")), 1)

    async def test_izinli_uclar_islenir(self):
        for yontem, yol in [("GET", "/"), ("GET", "/konsol.js"), ("GET", "/ag.js"), ("GET", "/app.js"), ("HEAD", "/"),
                            ("POST", "/api/stt-token"), ("GET", "/pwa/manifest.webmanifest"), ("GET", "/vad/yok.js")]:
            with self.subTest(yol=yol):
                r = await self.c.request(yontem, yol, headers=self.masa_basligi())
                await r.read()                       # gövde okunmazsa 128 KiB'ı aşan dosya (konsol.js) bağlantıyı bekletir
                self.assertFalse(self.toplayici.var("izin listesinde değil"), yol)
                self.assertNotEqual(r.status, 403)
        r = await self.c.get("/?masa=1", headers=self.masa_basligi())
        self.assertEqual(r.status, 200)
        self.assertIn("data-masa", await r.text())


class MasaAkisi(PanelMasaTemel):
    async def test_ilk_iletiler_ve_giden_suzgec(self):
        panel.OTURUM.gecmis.append({"t": "asistan", "metin": "geçmişteki gizli yanıt"})
        ws, d = await self.masa_baglan()
        self.assertEqual([o["t"] for o in self.gelen], ["gecmis", "oto", "masa_durum"])
        self.assertEqual(self.gelen[0]["olaylar"], [], "sohbet geçmişi masaya gitmez")
        self.assertEqual((d["ajan"], d["oturum"], d["ad"], d["dinleme"], d["hassasiyet"]), (AJAN, 1, "Ana PC", True, 5))
        self.assertEqual((d["kural"]["posta"]["el"], d["kural"]["posta"]["ses"], d["kural"]["posta"]["bekle_ms"]), (True, True, 800))
        self.assertEqual((d["kural"]["her_zaman"]["el"], d["kural"]["her_zaman"]["ses"]), (False, False))
        self.assertEqual((d["posta"], d["posta_sozleri"]), ({"acik": True, "el_sn": 0.6}, list(masa.VARSAYILAN_ONAY_SOZLERI)))
        self.assertEqual(d["onay_sozleri"], list(masa.VARSAYILAN_ONAY_SOZLERI))
        o = panel.OTURUM
        await o.yayinla({"t": "pencere_ac", "p": {"id": "p1", "tur": "metin", "metin": "x"}}, kaydet=False)
        await o.yayinla(panel.ag_liste_olayi(), kaydet=False)
        await o.yayinla({"t": "sistem_mesaj", "metin": "📧 E-posta gönderildi"})
        await o.yayinla({"t": "kullanim", "pencereler": {}}, kaydet=False)
        await o.yayinla({"t": "kullanici", "metin": "merhaba", "sesli": True, "ekler": ["gelen/a.png"]})
        await panel.posta_ac({"tid": "t_0123456789", "ozet": "a" * 64, "konu": "Teklif", "html": "<p>gizli gövde</p>"})
        await o.yayinla({"t": "delta", "metin": "SON"}, kaydet=False)
        await self.al(ws, "delta", metin="SON")
        # kart listesi (2026-12-02 gece) ve bağlanınca giden ses ucu durumu (2026-12-02 sınaması H1) içerik taşımaz
        g = [x for x in self.gelen[3:] if x["t"] not in ("kart_esitle", "masa_ses_ucu", "masa_surum", "masa_etkin_uc")]   # sürüm özeti (Y3)
        turler = [x["t"] for x in g]
        self.assertEqual(turler, ["kullanici", "masa_posta", "delta"])
        self.assertNotIn("ekler", g[0])
        p = g[1]
        self.assertEqual((p["id"], p["tid"], p["ozet"], p["konu"], p["durum"], p["masa"]["tur"], p["masa"]["el"]),
                         ("posta:t_0123456789", "t_0123456789", "a" * 64, "Teklif", "bekliyor", "posta", True))
        self.assertNotIn("html", p)
        self.assertNotIn("gizli gövde", json.dumps(self.gelen))
        self.assertEqual(len(self.yayin("pencere_ac")), 1, "konsol bütün olayları almaya devam eder")

    async def test_kapatma_anahtari_kapaliyken_posta_7_4_gibi(self):
        self.ayar["MAESTRO_MASA_POSTA"] = "0"
        ws, d = await self.masa_baglan()
        self.assertEqual((d["posta"]["acik"], d["kural"]["posta"]["el"], d["kural"]["posta"]["ses"]), (False, False, False))
        await panel.posta_ac({"tid": "t_0123456789", "ozet": "a" * 64, "konu": "Teklif", "html": "<p>gizli gövde</p>",
                              "kime": ["a@ornek.com"], "kutu": "s@ornek.com", "govde_kisa": "gizli parça"})
        p = await self.al(ws, "masa_posta")
        self.assertEqual(p, {"t": "masa_posta", "tid": "t_0123456789", "konu": "Teklif", "durum": "bekliyor",
                             "not": "Posta gönderimi konsoldan ya da Slack'ten onaylanır."}, "7.4'teki bilgi satırı: içerik ve düğme yok")
        self.assertNotIn("gizli", json.dumps(self.gelen))

    async def test_bekleyen_kart_ve_posta_baglanirken_gelir(self):
        kayit = await self.kart()
        await panel.posta_ac({"tid": "t_0123456789", "ozet": "a" * 64, "konu": "Teklif", "html": "<p>x</p>"})
        ws, _ = await self.masa_baglan()
        k = await self.al(ws, "onay", id="r1")
        self.assertEqual((k["ozet"], k["masa"]["tur"], k["masa"]["el"], k["masa"]["ses"]), (kayit["ozet"], "siradan", True, True))
        self.assertEqual(k["komut"], "rm -rf /tmp/deneme")
        p = await self.al(ws, "masa_posta")
        self.assertEqual(p["tid"], "t_0123456789")

    async def test_izin_listesi_disindaki_iletiler_yok_sayilir(self):
        ws, _ = await self.masa_baglan()
        model = panel.OTURUM.model
        panel.OTURUM.gecmis.append({"t": "asistan", "metin": "kalmalı"})
        for ileti in ({"t": "oto_onay", "acik": True}, {"t": "model", "model": "opus" if model != "opus" else "haiku"}, {"t": "sifirla"},
                      {"t": "uyan_ses", "seg": 1, "pcm": "AAAA"}, {"t": "zzz"}, {"t": 5}, {"t": "onay"}, {"t": "ag_kod"}):
            await ws.send_str(json.dumps(ileti))
        await self.yolla(ws, t="kes")
        await self.yolla(ws, t="gorunur", v=False)
        await self.yolla(ws, t="kullanici", metin=" bunu yap ", sesli=True, ekler=["gelen/x.png"], tts_model="eleven_v3")
        for _ in range(100):
            if panel.OTURUM.kuyruk.qsize():
                break
            await asyncio.sleep(0.01)
        m = panel.OTURUM.kuyruk.get_nowait()
        self.assertIs(m.pop("ws"), self.masa_ws(), "söz, turun kaynağı olan masa bağlantısıyla kuyruğa girer")
        self.assertIsInstance(m.pop("_alindi"), float, "alınma anı (tur günlüğü, tekrar bastırma)")
        self.assertEqual(m, {"metin": "bunu yap", "sesli": True, "tts_model": None, "ekler": [], "masa": AJAN, "mik": True})
        self.assertFalse(panel.OTURUM.oto_acik(), "otomatik onay masadan açılmaz")
        self.assertEqual(panel.OTURUM.model, model, "model masadan değişmez")
        self.assertEqual(len(panel.OTURUM.gecmis), 1, "sohbet masadan sıfırlanmaz")
        self.assertTrue(panel.OTURUM.kesildi, "kes (söz kesme) izinli")
        self.assertFalse(self.masa_ws().gorunur)
        for t in ("oto_onay", "model", "sifirla", "uyan_ses", "zzz", "5"):
            self.assertTrue(self.toplayici.var("masa iletisi yok sayıldı", "tür=" + t), t)

    async def test_masadan_gelen_mesaj_konsolda_masa_isaretli(self):
        await panel.OTURUM.gonder({"metin": "merhaba", "sesli": False, "ekler": [], "masa": AJAN})
        self.assertEqual(self.yayin("kullanici")[-1]["masa"], AJAN)
        self.assertEqual(self.yayin("kullanici")[-1]["metin"], "merhaba", "yayınlanan söz etiketsiz (SENSEI kendi sözünü tanır)")
        self.assertIn('"content": "[Ana PC] merhaba"', json.dumps(self.surec.stdin.yazilan, ensure_ascii=False),
                      "Claude'a giden söz kaynak etiketli (2026-12-01)")

    async def test_karsilama(self):
        ws, _ = await self.masa_baglan()
        await self.yolla(ws, t="masa_merhaba", nonce="kisa")
        await self.sessiz(ws, "masa_karsilama")
        self.assertTrue(self.toplayici.var("masa_merhaba yok sayıldı", "nonce"))
        k = await self.merhaba(ws)
        self.assertEqual(k["metin"], "Merhaba efendim, bu bilgisayarın kullanımını devraldım.")
        s = await self.al(ws, "ses", masa="karsilama")
        m = await ws.receive(timeout=3)                                 # başlığın hemen ardından sesin kendisi (ikili)
        self.assertEqual(m.type, aiohttp.WSMsgType.BINARY)
        self.assertEqual(m.data, ("SAHTE-MP3:" + k["metin"]).encode("utf-8"))
        self.assertEqual(s["boyut"], len(m.data))
        self.assertEqual(self.tts_metinleri, [(k["metin"], True)], "karşılama önbellekli üretilir")
        await self.yolla(ws, t="masa_merhaba", nonce="ikinci-0123456789")
        await self.sessiz(ws, "masa_karsilama")
        self.assertTrue(self.toplayici.var("masa_merhaba yinelendi"))

    async def test_karsilama_ayari_ve_yeniden_baglanma(self):
        self.ayar["MAESTRO_MASA_KARSILAMA"] = "Selam patron."
        ws, _ = await self.masa_baglan()
        self.assertEqual((await self.merhaba(ws))["metin"], "Selam patron.")
        await ws.close()
        ws2, _ = await self.masa_baglan()
        k = await self.merhaba(ws2, nonce="tekrar-0123456789", karsilama=False)
        self.assertEqual(k["metin"], "", "yeniden bağlanan sayfa yeniden karşılanmaz")
        await self.sessiz(ws2, "ses")
        self.assertEqual([m for m, _ in self.tts_metinleri], ["Selam patron."])

    async def test_masa_ayarlari_ops_envden(self):
        self.ayar.update(MAESTRO_MASA_ONAY_SOZLERI="tamam onayla|evet onaylıyorum", MAESTRO_MASA_SESSIZLIK_SN="120")
        _, d = await self.masa_baglan()
        self.assertEqual((d["onay_sozleri"], d["sessizlik_sn"]), (["tamam onayla", "evet onaylıyorum"], 120))


class MasaYerelSozler(PanelMasaTemel):
    """Aşama 8.3 (sahibin 2026-11-30 kararı): yerel sözler masa_durum'la sayfaya gider (tek kaynak masa.py); sayfa yalnız SABİT
    cümleleri (veda, kamera yanıtları) masa_soyle ile söyletebilir; yerel sözler Maestro'ya gitmez (sayfada) ve Maestro'nun
    sesi onları hiç söylemez (kart okuması)."""

    async def test_masa_durum_yerel_sozleri_ve_vedayi_tasir(self):
        _, d = await self.masa_baglan()
        self.assertEqual(d["komut_sozleri"], {k: list(v) for k, v in masa.VARSAYILAN_KOMUT_SOZLERI.items()})
        self.assertEqual(d["veda"], "Kontrol sizde, efendim.")
        self.ayar.update(MAESTRO_MASA_BIRAK_SOZLERI="işi bırak|masayı bırak", MAESTRO_MASA_VEDA="Görüşürüz patron.")
        _, d = await self.masa_baglan()
        self.assertEqual((d["komut_sozleri"]["birak"], d["veda"]), (["işi bırak", "masayı bırak"], "Görüşürüz patron."))
        self.assertEqual(d["komut_sozleri"]["kamera_ac"], list(masa.VARSAYILAN_KOMUT_SOZLERI["kamera_ac"]))

    async def test_veda_altyazi_ve_ses(self):
        ws, _ = await self.masa_baglan()
        await self.yolla(ws, t="masa_soyle", kod="veda")
        s = await self.al(ws, "masa_soylendi", kod="veda")
        self.assertEqual(s["metin"], "Kontrol sizde, efendim.")
        b = await self.al(ws, "ses", masa="soyle", kod="veda")
        m = await ws.receive(timeout=3)
        self.assertEqual((m.type, m.data), (aiohttp.WSMsgType.BINARY, "SAHTE-MP3:Kontrol sizde, efendim.".encode("utf-8")))
        self.assertEqual(b["boyut"], len(m.data))
        self.assertEqual(self.tts_metinleri, [("Kontrol sizde, efendim.", True)], "sabit cümle önbellekli üretilir")
        self.assertTrue(self.toplayici.var("masa sözü", "ajan=" + AJAN, "kod=veda"))
        self.assertEqual(panel.OTURUM.kuyruk.qsize(), 0, "Maestro'ya hiçbir şey gitmez")

    async def test_kamera_yaniti_ve_bilinmeyen_kod(self):
        ws, _ = await self.masa_baglan()
        await self.yolla(ws, t="masa_soyle", kod="kamera_yok")
        s = await self.al(ws, "masa_soylendi", kod="kamera_yok")
        self.assertIn("bu sürümde yok", s["metin"])
        await self.al(ws, "ses", masa="soyle", kod="kamera_yok")
        for kotu in ("onaylıyorum", "baska", None, 5, ["veda"]):
            await self.yolla(ws, t="masa_soyle", kod=kotu)
        await self.sessiz(ws, "masa_soylendi")
        self.assertTrue(self.toplayici.var("masa_soyle yok sayıldı", "bilinmeyen kod"))
        self.assertEqual([m for m, _ in self.tts_metinleri], [s["metin"]], "bilinmeyen kod hiçbir şey söyletmez")

    async def test_ses_yoksa_soylenemedi_ve_dakikalik_sinir(self):
        async def yok(metin, onbellek=False):
            return None
        self.yama("masa_ses_uret", yok)
        ws, _ = await self.masa_baglan()
        await self.yolla(ws, t="masa_soyle", kod="veda")
        await self.al(ws, "masa_soylendi", kod="veda")
        await self.al(ws, "masa_soylenemedi", kod="veda")
        for _ in range(masa.SOYLE_DAKIKADA + 2):
            await self.yolla(ws, t="masa_soyle", kod="kamera_kapandi")
        await self.bekle_kosul(lambda: self.toplayici.var("masa_soyle yok sayıldı", "dakikalık sınır"))
        sayi = sum(1 for o in self.gelen if o.get("t") == "masa_soylendi")
        self.assertLessEqual(sayi, masa.SOYLE_DAKIKADA)

    async def test_ayarli_veda_yerel_soz_iceriyorsa_soylenmez(self):
        self.ayar["MAESTRO_MASA_VEDA"] = "Bilgisayarı bırak"
        ws, _ = await self.masa_baglan()
        await self.yolla(ws, t="masa_soyle", kod="veda")
        await self.al(ws, "masa_soylenemedi", kod="veda")
        self.assertEqual(self.tts_metinleri, [])

    async def test_kart_okumasi_yerel_soz_soylemez(self):
        ws, _ = await self.masa_baglan()
        await self.merhaba(ws)
        await self.kart(komut="echo kamerayı aç")
        k = await self.al(ws, "masa_kart_okundu", id="r1")
        self.assertIn("Ayrıntı ekranda", k["metin"])
        self.assertFalse(masa.soz_iceriyor(k["metin"], masa.VARSAYILAN_KOMUT_SOZLERI["kamera_ac"]))


class MasaRetMetni(unittest.TestCase):
    """masa_onay_red metni: bilinen kod kendi cümlesiyle, bilinmeyen kod genel cümleyle; ham kod sayfaya yazılmaz."""
    def test_metinler(self):
        a = {"posta": {"sozler": ["postayı gönder"]}}
        for tur in ("siradan", "posta"):
            self.assertEqual(panel.masa_red_metni("dokunus", tur, a), masa.RET_METNI["dokunus"])
            for kod in ("yeni_surumun_kodu", "", None):
                self.assertEqual(panel.masa_red_metni(kod, tur, a), masa.RET_GENEL)
        self.assertIn("postayı gönder", panel.masa_red_metni("soz", "posta", a))
        self.assertEqual(panel.masa_red_metni("soz", "siradan", a), masa.RET_METNI["soz"])

    def test_vekilin_yolladigi_kodlar_tabloda(self):
        """Ajanın masa vekili masa_onay_red'i doğrudan sayfaya yollar; Go kaynağındaki her kod RET_METNI'nde olmalı."""
        yol = os.path.join(BURA, "..", "..", "ajan", "masavekil", "masavekil.go")
        if not os.path.exists(yol):
            self.skipTest("ajan kaynağı bu kopyada yok")
        with open(yol, encoding="utf-8") as f:
            kodlar = re.findall(r'\{"masa_onay_red", \w+, "(\w+)"', f.read())
        if not kodlar:
            self.skipTest("bu kopyadaki vekil onayı kendisi reddetmiyor (dokunuş kanıtından önceki sürüm)")
        self.assertEqual(set(kodlar) - set(masa.RET_METNI), set())


class MasaOnayi(PanelMasaTemel):
    async def test_siradan_kart_elle_onaylanir_gunluk_konsol_slack(self):
        q = asyncio.Queue()
        panel.ONAY_DINLEYICI.add(q)
        kayit = await self.kart()
        ws, _ = await self.masa_baglan()
        await self.al(ws, "onay", id="r1")
        await self.onay(ws, kayit)                                     # hemen: okumadan basılmış sayılır
        r = await self.al(ws, "masa_onay_red", id="r1")
        self.assertEqual(r["kod"], "cok_hizli")
        self.assertEqual(self.yanitlar(), [])
        await asyncio.sleep(masa.EL_EN_AZ_SN + 0.05)
        await self.onay(ws, kayit)
        s = await self.al(ws, "onay_sonuc", id="r1")
        self.assertEqual((s["karar"], s["kaynak"]), ("izin", "masa-el"))
        self.assertEqual(self.yanitlar(), [("r1", "allow")])
        self.assertEqual(panel.ONAY_KAPANAN["r1"]["kim"], AJAN)
        self.assertEqual(self.yayin("onay_sonuc")[-1]["kaynak"], "masa-el", "konsol hangi yoldan onaylandığını görür")
        olaylar = []
        while not q.empty():
            olaylar.append(q.get_nowait())
        self.assertIn(("onay_kapat", "masa-el", AJAN), [(o, v.get("kaynak"), v.get("kim")) for o, v in olaylar], "Slack dinleyicisi de")
        self.assertTrue(self.toplayici.var("masa onayı: ajan=" + AJAN, "oturum=1", "kaynak=el", "kart=r1", "karar=izin", "sonuç=ret", "neden=cok_hizli"))
        self.assertTrue(self.toplayici.var("masa onayı: ajan=" + AJAN, "kaynak=el", "kart=r1", "tür=siradan", "sonuç=kabul"))
        await self.onay(ws, kayit)                                     # yeniden oynatma
        r = await self.al(ws, "masa_onay_red", id="r1")
        self.assertEqual(r["kod"], "bekliyor_degil")
        s = await self.al(ws, "onay_sonuc", id="r1")
        self.assertEqual(s["kaynak"], "masa-el")
        self.assertEqual(self.yanitlar(), [("r1", "allow")], "ikinci onay yok")

    async def test_onay_hakki_olmayan_cihaz_onaylayamaz_reddedebilir(self):
        """MAESTRO_MASA_ONAY_AJAN'da olmayan cihazda kart Onayla'sız görünür, onay reddedilir; reddetmek serbesttir. Televizyon listeye
        yazılsa da onaylayamaz."""
        for deger, tv in ((None, ""), ("", ""), (BASKA, ""), (AJAN, AJAN)):
            with self.subTest(onay=deger, tv=tv):
                self.ayar["MAESTRO_TV_AJAN"] = tv
                self.ayar.pop("MAESTRO_MASA_ONAY_AJAN", None) if deger is None else self.ayar.update(MAESTRO_MASA_ONAY_AJAN=deger)
                self.assertFalse(panel.masa_onay_izinli(AJAN))
        self.ayar.update(MAESTRO_MASA_ONAY_AJAN=BASKA, MAESTRO_TV_AJAN="")
        self.assertTrue(panel.masa_onay_izinli(BASKA))
        once = await self.kart("once")
        ws, d = await self.masa_baglan()
        self.assertEqual({t: (k["el"], k["ses"]) for t, k in d["kural"].items()}, dict.fromkeys(masa.TURLER, (False, False)))
        k = await self.al(ws, "onay", id="once")
        self.assertEqual((k["masa"]["el"], k["masa"]["ses"], k["masa"]["not"]), (False, False, masa.RET_METNI["cihaz"]))
        kayit = await self.kart()
        k = await self.al(ws, "onay", id="r1")
        self.assertEqual((k["masa"]["tur"], k["masa"]["el"], k["ozet"]), ("siradan", False, kayit["ozet"]))
        await self.onay(ws, kayit)
        o = await self.al(ws, "masa_onay_red", id="r1")
        self.assertEqual((o["kod"], o["metin"]), ("cihaz", masa.RET_METNI["cihaz"]))
        self.assertIn("r1", panel.OTURUM.bekleyen)
        self.assertTrue(self.toplayici.var("masa onayı", AJAN, "neden=cihaz"), "kimliği günlükte: sahibi listeye ekleyebilsin")
        await self.onay(ws, once, "once", karar="ret")
        await self.al(ws, "onay_sonuc", id="once")
        self.assertEqual(self.yanitlar(), [("once", "deny")])

    async def test_siradan_kart_sesle_yalniz_okunduktan_sonra(self):
        self.tts_kapi = asyncio.Event()
        ws, _ = await self.masa_baglan()
        kayit = await self.kart("r1", "du -sh /srv", description="Sunucu klasörünü listeler")   # salt okunur kanıtı olmayan komut: kart
        await self.al(ws, "onay", id="r1")
        ses = dict(kaynak="ses", soz="Onaylıyorum.", ses_bas=11000, ses_bit=11600)   # okuma 9800'de bitecek (+800 kuyruk)
        await self.onay(ws, kayit, **ses)
        self.assertEqual((await self.al(ws, "masa_onay_red", id="r1"))["kod"], "seslendirilmedi", "masa_merhaba yok: kart okunmadı")
        await self.merhaba(ws)                                          # karşılama gelir; kartın okuması kapıda bekler
        for _ in range(100):
            if any(m.startswith("Onayınızı") for m, _ in self.tts_metinleri):
                break
            await asyncio.sleep(0.01)
        await self.onay(ws, kayit, **ses)
        self.assertEqual((await self.al(ws, "masa_onay_red", id="r1"))["kod"], "seslendirilmedi", "okuma sürüyor")
        self.tts_kapi.set()
        okundu = await self.al(ws, "masa_kart_okundu", id="r1")
        self.assertEqual(okundu["metin"], "Onayınızı bekleyen bir iş var. Bash: Sunucu klasörünü listeler.")
        await self.yolla(ws, t="masa_tts", olay="basladi", an=8000)       # sayfa kartın okumasını çaldı
        await self.yolla(ws, t="masa_tts", olay="bitti", an=9800)
        for soz in ("onaylamıyorum", "onayla lütfen", "evet", "Onaylıyorum ama"):
            await self.onay(ws, kayit, **dict(ses, soz=soz))
            self.assertEqual((await self.al(ws, "masa_onay_red", id="r1"))["kod"], "soz", soz)
        await self.onay(ws, kayit, **dict(ses, ses_bas=10300, ses_bit=10700))   # 9800 + 800 kuyruk: yankı
        self.assertEqual((await self.al(ws, "masa_onay_red", id="r1"))["kod"], "yanki")
        await self.onay(ws, kayit, **dict(ses, ses_bas=None))
        self.assertEqual((await self.al(ws, "masa_onay_red", id="r1"))["kod"], "yanki", "zaman yoksa kapalı kalır")
        await self.onay(ws, kayit, **dict(ses, ozet="0" * 64))
        self.assertEqual((await self.al(ws, "masa_onay_red", id="r1"))["kod"], "ozet")
        self.assertEqual(self.yanitlar(), [])
        await self.onay(ws, kayit, **dict(ses, soz="ONAYLIYORUM"))
        s = await self.al(ws, "onay_sonuc", id="r1")
        self.assertEqual((s["karar"], s["kaynak"]), ("izin", "masa-ses"))
        self.assertEqual(self.yanitlar(), [("r1", "allow")])
        self.assertTrue(self.toplayici.var("masa onayı:", "kaynak=ses", "kart=r1", "sonuç=kabul", "neden=ses"))

    async def test_calma_suruyorken_sesle_onay_yanki(self):
        ws, _ = await self.masa_baglan()
        kayit = await self.kart()
        await self.merhaba(ws)
        await self.al(ws, "masa_kart_okundu", id="r1")
        await self.yolla(ws, t="masa_tts", olay="basladi", an=50000)      # bitişi gelmedi: hâlâ çalıyor
        await self.onay(ws, kayit, kaynak="ses", soz="onaylıyorum", ses_bas=90000, ses_bit=90500)
        self.assertEqual((await self.al(ws, "masa_onay_red", id="r1"))["kod"], "yanki")
        await self.onay(ws, kayit, kaynak="ses", soz="onaylıyorum", ses_bas=100, ses_bit=900)   # çalmadan önce söylenmiş
        self.assertEqual((await self.al(ws, "onay_sonuc", id="r1"))["kaynak"], "masa-ses")

    async def test_kapatma_anahtari_kapaliyken_posta_karti_onaylanamaz_reddedilebilir(self):
        # MAESTRO_MASA_POSTA=0 (ops.env): kod değişmeden 7.4 davranışı; Slack dinleyicisi bağlı ve sınır boş olsa da
        self.ayar["MAESTRO_MASA_POSTA"] = "0"
        self.slack_dinle()
        ws, _ = await self.masa_baglan()
        await self.merhaba(ws)
        kayit = await self.kart("r1", '{"to":"musteri@ornek.com","subject":"Teklif"}', arac="MCP · Gmail__send_message",
                                to="musteri@ornek.com", subject="Teklif")
        k = await self.al(ws, "onay", id="r1")
        self.assertEqual(k["masa"], {"tur": "posta", "el": False, "ses": False, "not": "Posta gönderimi konsoldan ya da Slack'ten onaylanır.",
                                     "bekle_ms": 800})
        self.assertNotIn("posta", k, "alıcı bilgisi de gitmez")
        okundu = await self.al(ws, "masa_kart_okundu", id="r1")
        self.assertIn("konsoldan ya da Slack'ten", okundu["metin"])
        self.assertNotIn("musteri", okundu["metin"])
        await asyncio.sleep(masa.POSTA_EL_EN_AZ_SN + 0.05)
        await self.onay(ws, kayit)
        self.assertEqual((await self.al(ws, "masa_onay_red", id="r1"))["kod"], "posta")
        await self.onay(ws, kayit, kaynak="ses", soz="onaylıyorum", ses_bas=1, ses_bit=2)
        self.assertEqual((await self.al(ws, "masa_onay_red", id="r1"))["kod"], "posta")
        self.assertIn("r1", panel.OTURUM.bekleyen)
        await self.onay(ws, kayit, karar="ret")
        s = await self.al(ws, "onay_sonuc", id="r1")
        self.assertEqual((s["karar"], s["kaynak"]), ("ret", "masa-el"))
        self.assertEqual(self.yanitlar(), [("r1", "deny")])
        # taslak da: kartın kimliği bilinse bile masadan gönderilemez, yardımcı çalışmaz
        await panel.posta_ac({"tid": "t_0123456789", "ozet": "a" * 64, "konu": "Teklif", "kime": ["a@ornek.com"], "kutu": "s@ornek.com"})
        await self.al(ws, "masa_posta", tid="t_0123456789")
        await asyncio.sleep(masa.POSTA_EL_EN_AZ_SN + 0.05)
        await self.yolla(ws, t="onay_yanit", id="posta:t_0123456789", karar="izin", kaynak="el", ozet="a" * 64)
        self.assertEqual((await self.al(ws, "masa_onay_red", id="posta:t_0123456789"))["kod"], "posta")
        self.assertEqual(self.yardimci_cagrilari, [])
        self.assertEqual([o for o, _ in self.bosalt(next(iter(panel.ONAY_DUYURU)))].count("masa_duyuru"), 0)
        self.ayar["MAESTRO_MASA_POSTA"] = "1"                           # anahtar yeniden açılınca kod değişmeden geri gelir
        self.assertTrue(panel.masa_ayarlari()["posta"]["acik"])

    async def test_her_zaman_sor_karti_masadan_onaylanamaz(self):
        ws, _ = await self.masa_baglan()
        kayit = await self.kart("r1", "maestro-ajan kod --ad 'Yeni PC'")
        k = await self.al(ws, "onay", id="r1")
        self.assertEqual((k["masa"]["tur"], k["masa"]["el"], k["masa"]["ses"]), ("her_zaman", False, False))
        await asyncio.sleep(masa.EL_EN_AZ_SN + 0.05)
        for ek in ({}, {"kaynak": "ses", "soz": "onaylıyorum", "ses_bas": 1, "ses_bit": 2}):
            await self.onay(ws, kayit, **ek)
            self.assertEqual((await self.al(ws, "masa_onay_red", id="r1"))["kod"], "her_zaman")
        self.assertEqual(self.yanitlar(), [])
        self.assertTrue(self.toplayici.var("masa onayı:", "tür=her_zaman", "sonuç=ret", "neden=her_zaman"))
        await self.onay(ws, kayit, karar="ret", kaynak="ses", soz="reddet", ozet="")
        self.assertEqual((await self.al(ws, "onay_sonuc", id="r1"))["kaynak"], "masa-ses")
        self.assertEqual(self.yanitlar(), [("r1", "deny")])

    async def test_kart_okumasi_yanki_tuzagina_dusmez_ve_gecersiz_istekler(self):
        ws, _ = await self.masa_baglan()
        await self.merhaba(ws)
        kayit = await self.kart("r1", "echo tamam", description="Onaylıyorum")
        okundu = await self.al(ws, "masa_kart_okundu", id="r1")
        self.assertEqual(okundu["metin"], "Onayınızı bekleyen bir iş var. Bash: Ayrıntı ekranda.")
        await self.yolla(ws, t="onay_yanit", id=5, karar="izin", kaynak="el")
        await self.yolla(ws, t="onay_yanit", id="r1", karar="belki", kaynak="el", ozet=kayit["ozet"])
        self.assertEqual((await self.al(ws, "masa_onay_red", id="r1"))["kod"], "karar")
        self.assertTrue(self.toplayici.var("masa onayı yok sayıldı", "geçersiz kart kimliği"))
        await self.yolla(ws, t="onay_yanit", id="yok", karar="izin", kaynak="el", ozet="0" * 64)
        self.assertEqual((await self.al(ws, "masa_onay_red", id="yok"))["kod"], "bekliyor_degil")
        self.assertEqual((await self.al(ws, "onay_sonuc", id="yok"))["karar"], "kapandi")

    async def test_seslendirme_yoksa_sesle_onay_olmaz(self):
        async def yok(metin, onbellek=False):
            return None
        self.yama("masa_ses_uret", yok)
        ws, _ = await self.masa_baglan()
        kayit = await self.kart()
        k = await self.merhaba(ws)
        self.assertTrue(k["metin"])
        await self.al(ws, "masa_kart_okunamadi", id="r1")
        await self.onay(ws, kayit, kaynak="ses", soz="onaylıyorum", ses_bas=1, ses_bit=2)
        self.assertEqual((await self.al(ws, "masa_onay_red", id="r1"))["kod"], "seslendirilmedi")


TID = "t_0123456789"
OZ_A, OZ_B, OZ_C = "a" * 64, "b" * 64, "c" * 64


class MasaPostaOnayi(PanelMasaTemel):
    """Sahibin kararı (2026-11-30): posta gönderimi masadan sesle ve elle; önlemler: alıcı/kutu/konu içeren eksiksiz sesli özet
    (bu özetle), posta sözlüğü, daha uzun bekleme, Slack + konsol duyurusu (gövdesiz), saatlik sınır, kapatma anahtarı.
    İki tür: Claude izin kartı (posta aracı) ve maestro-mail taslağı (kart kimliği posta:<tid>, konsol ucuyla aynı tamamlama)."""

    async def posta_karti(self, kimlik="r1", konu="Teklif", kime=("Müşteri <musteri@ornek.com>",), kutu="sahip@ornek.com"):
        girdi = {"to": list(kime), "subject": konu, "body": "GİZLİ GÖVDE METNİ"}
        if kutu:
            girdi["from"] = kutu
        await panel.OTURUM.isle({"type": "control_request", "request_id": kimlik,
                                 "request": {"subtype": "can_use_tool", "tool_name": "MCP · Outlook__send_mail", "input": girdi}})
        return panel.OTURUM.bekleyen.get(kimlik)

    async def taslak(self, ozet=OZ_A, konu="Teklif", **ek):
        o = dict({"tid": TID, "ozet": ozet, "konu": konu, "kutu": "sahip@ornek.com", "gonderen": "Sahip <sahip@ornek.com>",
                  "kime": ["Müşteri <musteri@ornek.com>"], "bilgi": ["Muhasebe <muhasebe@ornek.com>"], "gizli": [],
                  "ekler": [{"ad": "teklif.pdf", "boyut": 1000}], "uyarilar": [], "govde_kisa": "Merhaba, teklifimiz ektedir.",
                  "html": "<p>HTML GÖVDE <script>alert(1)</script></p>"}, **ek)
        return await panel.posta_ac(o)

    async def taslak_onay(self, ws, ozet=OZ_A, **ek):
        await self.yolla(ws, **dict({"t": "onay_yanit", "id": "posta:" + TID, "karar": "izin", "kaynak": "el", "ozet": ozet}, **ek))

    def duyurular(self, q):
        return [v for o, v in self.bosalt(q) if o == "masa_duyuru"]

    def sistem(self, parca):
        return [o["metin"] for o in self.yayin("sistem_mesaj") if parca in o.get("metin", "")]

    # ------------------------------------------------------------------ Claude izin kartı (posta aracı)
    async def test_posta_karti_elle_daha_uzun_beklemeyle_onaylanir_ve_duyurulur(self):
        q = self.slack_dinle()
        kayit = await self.posta_karti()
        ws, _ = await self.masa_baglan()
        k = await self.al(ws, "onay", id="r1")
        self.assertEqual(k["masa"], {"tur": "posta", "el": True, "ses": True, "not": masa.POSTA_NOTU, "bekle_ms": 800})
        self.assertEqual(k["posta"], {"kutu": "sahip@ornek.com", "kime": ["musteri@ornek.com"], "bilgi": [], "gizli": [], "konu": "Teklif"})
        await asyncio.sleep(masa.EL_EN_AZ_SN + 0.05)                   # sıradan kartın beklemesi geçti, postanınki geçmedi
        await self.onay(ws, kayit)
        self.assertEqual((await self.al(ws, "masa_onay_red", id="r1"))["kod"], "cok_hizli")
        self.assertEqual(self.yanitlar(), [])
        await asyncio.sleep(masa.POSTA_EL_EN_AZ_SN - masa.EL_EN_AZ_SN + 0.05)
        await self.onay(ws, kayit)
        s = await self.al(ws, "onay_sonuc", id="r1")
        self.assertEqual((s["karar"], s["kaynak"]), ("izin", "masa-el"))
        self.assertEqual(self.yanitlar(), [("r1", "allow")])
        olaylar = self.bosalt(q)
        adlar = [o for o, _ in olaylar]
        self.assertLess(adlar.index("masa_duyuru"), adlar.index("onay_kapat"), "duyuru onay uygulanmadan önce")
        d = next(v for o, v in olaylar if o == "masa_duyuru")
        self.assertEqual((d["tur"], d["id"], d["kaynak"], d["kime"], d["kutu"], d["konu"], d["ajan"], d["ad"], d["oturum"]),
                         ("kart", "r1", "masa-el", ["musteri@ornek.com"], "sahip@ornek.com", "Teklif", AJAN, "Ana PC", 1))
        self.assertNotIn("GİZLİ", json.dumps(d, ensure_ascii=False), "gövde ve komut duyuruya girmez")
        await self.bekle_kosul(lambda: self.sistem("Masadan elle onaylandı"))
        self.assertEqual(self.sistem("Masadan elle onaylandı"), ["⚠️ Masadan elle onaylandı: musteri@ornek.com, Teklif, ajan Ana PC (%s)" % AJAN])
        self.assertIn("Masadan elle onaylandı", json.dumps(panel.OTURUM.gecmis, ensure_ascii=False), "konsol geçmişinde kalır")
        self.assertEqual(panel.MASA_POSTA_KOTA.kalan(10), 9)
        self.assertTrue(self.toplayici.var("masa onayı:", "kart=r1", "tür=posta", "sonuç=kabul", "neden=el"))
        self.assertTrue(self.toplayici.var("masadan posta onayı duyuruldu", "ajan=" + AJAN, "kaynak=el", "kart=r1", "alıcı=1"))
        self.assertFalse(any("Teklif" in s or "GİZLİ" in s for s in self.toplayici.satirlar), "konu ve gövde günlüğe yazılmaz")
        await self.onay(ws, kayit)                                     # yeniden oynatma
        self.assertEqual((await self.al(ws, "masa_onay_red", id="r1"))["kod"], "bekliyor_degil")
        self.assertEqual(self.yanitlar(), [("r1", "allow")])

    async def test_posta_karti_sesle_ozet_eksiksiz_okunduktan_sonra(self):
        q = self.slack_dinle()
        ws, _ = await self.masa_baglan()
        await self.merhaba(ws)
        kayit = await self.posta_karti(kime=("a@ornek.com", "B <b@ornek.com>"))
        await self.al(ws, "onay", id="r1")
        okundu = await self.al(ws, "masa_kart_okundu", id="r1")
        self.assertEqual(okundu["metin"], "Onayınızı bekleyen bir posta gönderimi var. Gönderen: sahip@ornek.com. "
                                          "Alıcılar: a@ornek.com, b@ornek.com. Konu: Teklif.")
        self.assertIs(okundu["tam"], True)
        self.assertFalse(any("GİZLİ" in m for m, _ in self.tts_metinleri), "gövde seslendirilmez")
        await self.onay(ws, kayit, kaynak="ses", soz="Onaylıyorum.", ses_bas=5000, ses_bit=5500)
        s = await self.al(ws, "onay_sonuc", id="r1")
        self.assertEqual((s["karar"], s["kaynak"]), ("izin", "masa-ses"))
        self.assertEqual([d["kaynak"] for d in self.duyurular(q)], ["masa-ses"])
        await self.bekle_kosul(lambda: self.sistem("Masadan sesle onaylandı: a@ornek.com, b@ornek.com, Teklif, ajan Ana PC"))

    async def test_posta_sozlugu_ayri(self):
        self.ayar["MAESTRO_MASA_POSTA_SOZLERI"] = "gönder|evet gönder"
        self.slack_dinle()
        ws, d = await self.masa_baglan()
        self.assertEqual(d["posta_sozleri"], ["gönder", "evet gönder"])
        await self.merhaba(ws)
        posta = await self.posta_karti("r1")
        await self.al(ws, "masa_kart_okundu", id="r1")
        sira = await self.kart("r2", "du -sh")
        await self.al(ws, "masa_kart_okundu", id="r2")
        ses = dict(kaynak="ses", ses_bas=5000, ses_bit=5500)
        await self.onay(ws, posta, "r1", soz="onaylıyorum", **ses)
        r = await self.al(ws, "masa_onay_red", id="r1")
        self.assertEqual(r["kod"], "soz")
        self.assertIn("“gönder”", r["metin"])
        await self.onay(ws, sira, "r2", soz="gönder", **ses)
        self.assertEqual((await self.al(ws, "masa_onay_red", id="r2"))["kod"], "soz", "posta sözü sıradan kartı onaylamaz")
        await self.onay(ws, posta, "r1", soz="Evet, gönder!", **ses)
        self.assertEqual((await self.al(ws, "onay_sonuc", id="r1"))["kaynak"], "masa-ses")
        await self.onay(ws, sira, "r2", soz="onaylıyorum", **ses)
        self.assertEqual((await self.al(ws, "onay_sonuc", id="r2"))["kaynak"], "masa-ses")
        self.assertEqual(self.yanitlar(), [("r1", "allow"), ("r2", "allow")])

    async def test_alici_konu_ya_da_kutu_soz_icerirse_sesle_ret_elle_kabul(self):
        self.slack_dinle()
        ws, _ = await self.masa_baglan()
        await self.merhaba(ws)
        sozler = list(itertools.chain(masa.VARSAYILAN_ONAY_SOZLERI, masa.VARSAYILAN_RET_SOZLERI, masa.VARSAYILAN_KAPAT_SOZLERI))
        for kimlik, ek, parca in (("r1", {"konu": "Evet onayla lütfen"}, "Konu ekranda"),
                                  ("r2", {"kime": ("onaylıyorum@ornek.com",)}, "bir adres ekranda"),
                                  ("r3", {"kutu": ""}, "Gönderen kutu karttan okunamadı")):     # Gmail gibi: kutu girdide yok
            with self.subTest(kimlik=kimlik):
                kayit = await self.posta_karti(kimlik, **ek)
                okundu = await self.al(ws, "masa_kart_okundu", id=kimlik)
                self.assertIn(parca, okundu["metin"])
                self.assertIs(okundu["tam"], False)
                for s in sozler:
                    self.assertFalse(masa.soz_iceriyor(okundu["metin"], [s]), (okundu["metin"], s))
                await self.onay(ws, kayit, kimlik, kaynak="ses", soz="onaylıyorum", ses_bas=90000, ses_bit=90500)
                self.assertEqual((await self.al(ws, "masa_onay_red", id=kimlik))["kod"], "posta_okuma")
                await asyncio.sleep(masa.POSTA_EL_EN_AZ_SN + 0.05)
                await self.onay(ws, kayit, kimlik)
                self.assertEqual((await self.al(ws, "onay_sonuc", id=kimlik))["kaynak"], "masa-el", "elle onay yine mümkün")
        self.assertEqual([y for _, y in self.yanitlar()], ["allow", "allow", "allow"])
        self.assertTrue(self.toplayici.var("masa onayı:", "kart=r1", "sonuç=ret", "neden=posta_okuma"))

    async def test_en_kisa_gosterim_ayari(self):
        self.ayar["MAESTRO_MASA_POSTA_EL_SN"] = "1.2"
        self.slack_dinle()
        kayit = await self.posta_karti()
        ws, _ = await self.masa_baglan()
        self.assertEqual((await self.al(ws, "onay", id="r1"))["masa"]["bekle_ms"], 1400)
        await asyncio.sleep(0.8)
        await self.onay(ws, kayit)
        self.assertEqual((await self.al(ws, "masa_onay_red", id="r1"))["kod"], "cok_hizli")
        await asyncio.sleep(0.5)
        await self.onay(ws, kayit)
        self.assertEqual((await self.al(ws, "onay_sonuc", id="r1"))["kaynak"], "masa-el")

    async def test_saatlik_sinir(self):
        self.ayar["MAESTRO_MASA_POSTA_SAATLIK"] = "1"
        self.slack_dinle()
        r1, r2 = await self.posta_karti("r1"), await self.posta_karti("r2", konu="İkinci")
        sira = await self.kart("r3", "du -sh")
        ws, _ = await self.masa_baglan()
        await asyncio.sleep(masa.POSTA_EL_EN_AZ_SN + 0.05)
        await self.onay(ws, r1, "r1")
        self.assertEqual((await self.al(ws, "onay_sonuc", id="r1"))["karar"], "izin")
        await self.onay(ws, r2, "r2")
        r = await self.al(ws, "masa_onay_red", id="r2")
        self.assertEqual(r["kod"], "posta_kota")
        self.assertIn("konsoldan ya da Slack'ten", r["metin"])
        await self.onay(ws, sira, "r3")
        self.assertEqual((await self.al(ws, "onay_sonuc", id="r3"))["kaynak"], "masa-el", "sınır sıradan kartı etkilemez")
        self.assertEqual(self.yanitlar(), [("r1", "allow"), ("r3", "allow")])
        self.assertIn("r2", panel.OTURUM.bekleyen, "konsoldan ya da Slack'ten onaylanabilir")

    async def test_duyuru_yolu_yoksa_posta_onaylanmaz(self):
        kayit = await self.posta_karti()
        ws, _ = await self.masa_baglan()
        await asyncio.sleep(masa.POSTA_EL_EN_AZ_SN + 0.05)
        await self.onay(ws, kayit)
        r = await self.al(ws, "masa_onay_red", id="r1")
        self.assertEqual(r["kod"], "posta_duyuru")
        self.assertIn("Slack", r["metin"])
        eski = self.slack_dinle(duyuru=False)                          # duyuruyu bilmeyen (eski) dinleyici yetmez
        await self.onay(ws, kayit)
        self.assertEqual((await self.al(ws, "masa_onay_red", id="r1"))["kod"], "posta_duyuru")
        self.assertEqual(self.yanitlar(), [])
        q = self.slack_dinle()
        await self.onay(ws, kayit)
        self.assertEqual((await self.al(ws, "onay_sonuc", id="r1"))["karar"], "izin")
        self.assertEqual(len(self.duyurular(q)), 1)
        self.assertEqual(self.duyurular(eski), [], "duyuru yalnız destekleyen dinleyiciye gider")

    async def test_slack_akisi_duyuru_destegini_bildirir(self):
        h = {"X-Maestro-Yerel": ANAHTAR}
        async with self.c.get("/api/onay-slack/akis?duyuru=1", headers=h) as r1:
            self.assertEqual(r1.status, 200)
            await r1.content.readline()
            self.assertEqual((len(panel.ONAY_DINLEYICI), len(panel.ONAY_DUYURU)), (1, 1))
            async with self.c.get("/api/onay-slack/akis", headers=h) as r2:
                await r2.content.readline()
                self.assertEqual((len(panel.ONAY_DINLEYICI), len(panel.ONAY_DUYURU)), (2, 1), "?duyuru=1 olmadan duyuru desteklenmiyor sayılır")
        r = await self.c.get("/api/onay-slack/akis?duyuru=1", headers=self.masa_basligi())
        self.assertEqual(r.status, 404, "masa bağlantısı akışa ulaşamaz")

    # ------------------------------------------------------------------ maestro-mail taslağı (posta:<tid>)
    async def test_taslak_karti_alicilar_konu_ve_kisa_govde_html_yok(self):
        ws, _ = await self.masa_baglan()
        await self.taslak()
        c = await self.al(ws, "masa_posta", id="posta:" + TID)
        self.assertEqual({k: c[k] for k in ("tid", "ozet", "durum", "kutu", "kime", "bilgi", "gizli", "konu", "govde", "ek_sayisi", "uyari_sayisi")},
                         {"tid": TID, "ozet": OZ_A, "durum": "bekliyor", "kutu": "sahip@ornek.com", "kime": ["Müşteri <musteri@ornek.com>"],
                          "bilgi": ["Muhasebe <muhasebe@ornek.com>"], "gizli": [], "konu": "Teklif", "govde": "Merhaba, teklifimiz ektedir.",
                          "ek_sayisi": 1, "uyari_sayisi": 0})
        self.assertEqual(c["masa"], {"tur": "posta", "el": True, "ses": True, "not": masa.POSTA_NOTU, "bekle_ms": 800})
        hepsi = json.dumps(self.gelen, ensure_ascii=False)
        self.assertNotIn("html", c)
        self.assertNotIn("HTML GÖVDE", hepsi)
        self.assertNotIn("<script", hepsi)
        uzun = await self.taslak(ozet=OZ_B, govde_kisa="x" * 5000)
        c = await self.al(ws, "masa_posta", ozet=OZ_B)
        self.assertLessEqual(len(c["govde"]), masa.POSTA_GOVDE_EN_COK)
        self.assertEqual(uzun["html"], "<p>HTML GÖVDE <script>alert(1)</script></p>", "konsol önizlemesi değişmedi")

    async def test_taslak_masadan_elle_ayni_tamamlama_isleviyle_bir_kez_gonderilir(self):
        q = self.slack_dinle()
        ws, _ = await self.masa_baglan()
        await self.taslak()
        await self.al(ws, "masa_posta", id="posta:" + TID)
        await self.taslak_onay(ws)
        self.assertEqual((await self.al(ws, "masa_onay_red", id="posta:" + TID))["kod"], "cok_hizli")
        await asyncio.sleep(masa.POSTA_EL_EN_AZ_SN + 0.05)
        await self.taslak_onay(ws)
        await self.al(ws, "masa_posta", id="posta:" + TID, durum="gonderiliyor")
        await self.al(ws, "masa_posta", id="posta:" + TID, durum="gonderildi")
        self.assertEqual(self.yardimci_cagrilari, [("gonder", TID, OZ_A, "masa:%s:el" % AJAN)], "onaylayan kimliği kayda gider")
        self.assertEqual(panel.POSTA[TID]["durum"], "gonderildi")
        d = self.duyurular(q)
        self.assertEqual([(x["tur"], x["id"], x["kaynak"], x["kime"], x["kutu"], x["konu"]) for x in d],
                         [("taslak", "posta:" + TID, "masa-el", ["musteri@ornek.com", "muhasebe@ornek.com"], "sahip@ornek.com", "Teklif")])
        self.assertNotIn("teklifimiz", json.dumps(d, ensure_ascii=False), "gövde parçası duyuruya girmez")
        self.assertEqual(self.sistem("E-posta gönderildi"), ["📧 E-posta gönderildi · %s · masa:%s:el" % (TID, AJAN)])
        await self.bekle_kosul(lambda: self.sistem("⚠️ Masadan elle onaylandı"))
        self.assertTrue(self.toplayici.var("masa onayı:", "kart=posta:" + TID, "tür=posta", "sonuç=kabul"))
        for _ in range(2):                                              # yeniden oynatma: gönderilmiş taslak
            await self.taslak_onay(ws)
            self.assertEqual((await self.al(ws, "masa_onay_red", id="posta:" + TID))["kod"], "bekliyor_degil")
        await self.taslak_onay(ws, kaynak="ses", soz="onaylıyorum", ses_bas=1, ses_bit=2)
        self.assertEqual((await self.al(ws, "masa_onay_red", id="posta:" + TID))["kod"], "bekliyor_degil")
        self.assertEqual(len(self.yardimci_cagrilari), 1, "tam bir kez")
        self.assertEqual(panel.MASA_POSTA_KOTA.kalan(10), 9)

    async def test_taslak_sesle_ve_ozet_degisince_okuma_gecersiz(self):
        self.slack_dinle()
        ws, _ = await self.masa_baglan()
        await self.merhaba(ws)
        await self.taslak(OZ_A)
        okundu = await self.al(ws, "masa_kart_okundu", id="posta:" + TID)
        self.assertEqual(okundu["metin"], "Onayınızı bekleyen bir posta gönderimi var. Gönderen: sahip@ornek.com. "
                                          "Alıcılar: musteri@ornek.com, muhasebe@ornek.com. Konu: Teklif.")
        self.assertIs(okundu["tam"], True)
        self.tts_kapi = asyncio.Event()                                # yeni hâlin okuması kapıda beklesin
        await self.taslak(OZ_B, konu="Teklif (revize)")                # Maestro taslağı değiştirdi
        await self.al(ws, "masa_posta", id="posta:" + TID, ozet=OZ_B)
        ses = dict(kaynak="ses", soz="onaylıyorum", ses_bas=90000, ses_bit=90500)
        await self.taslak_onay(ws, OZ_B, **ses)
        self.assertEqual((await self.al(ws, "masa_onay_red", id="posta:" + TID))["kod"], "seslendirilmedi", "A okundu, B okunmadı")
        await self.taslak_onay(ws, OZ_A, **ses)
        self.assertEqual((await self.al(ws, "masa_onay_red", id="posta:" + TID))["kod"], "ozet", "eski hâl onaylanamaz")
        self.tts_kapi.set()
        okundu = await self.al(ws, "masa_kart_okundu", id="posta:" + TID)
        self.assertIn("Konu: Teklif (revize).", okundu["metin"])
        self.assertEqual(self.yardimci_cagrilari, [])
        await self.taslak_onay(ws, OZ_B, **ses)
        await self.al(ws, "masa_posta", id="posta:" + TID, durum="gonderildi")
        self.assertEqual(self.yardimci_cagrilari, [("gonder", TID, OZ_B, "masa:%s:ses" % AJAN)])

    async def test_taslak_gosterildikten_sonra_degistiyse_gonderilmez(self):
        self.slack_dinle()
        ws, _ = await self.masa_baglan()
        await self.taslak(OZ_A)
        await asyncio.sleep(masa.POSTA_EL_EN_AZ_SN + 0.05)
        await self.taslak(OZ_B)                                         # panel yeni hâli yayınladı (revize)
        await self.al(ws, "masa_posta", id="posta:" + TID, ozet=OZ_B)
        await self.taslak_onay(ws, OZ_A)
        self.assertEqual((await self.al(ws, "masa_onay_red", id="posta:" + TID))["kod"], "ozet")
        await self.taslak_onay(ws, OZ_B)
        self.assertEqual((await self.al(ws, "masa_onay_red", id="posta:" + TID))["kod"], "cok_hizli", "yeni hâl yeniden gösterilmeli")
        self.assertEqual(self.yardimci_cagrilari, [])
        # Graph'taki taslak gösterilenden sonra arkadan değişti: iç yardımcı göndermez, yeni hâli yayınlar
        self.yardimci_sonuc = {"tamam": False, "durum": "degisti", "not": "Taslak değişti, yeni önizlemeye bakın",
                               "hata": {"kod": "ozet_uyusmuyor", "mesaj": "Taslak değişti."},
                               "onizleme": {"tid": TID, "ozet": OZ_C, "konu": "Arkadan", "kutu": "sahip@ornek.com", "kime": ["x@ornek.com"]}}
        await asyncio.sleep(masa.POSTA_EL_EN_AZ_SN + 0.05)
        await self.taslak_onay(ws, OZ_B)
        c = await self.al(ws, "masa_posta", id="posta:" + TID, ozet=OZ_C)
        self.assertEqual((c["durum"], c["konu"], c["kime"]), ("bekliyor", "Arkadan", ["x@ornek.com"]))
        self.assertEqual(self.yardimci_cagrilari, [("gonder", TID, OZ_B, "masa:%s:el" % AJAN)])
        self.assertEqual((panel.POSTA[TID]["durum"], panel.POSTA[TID]["ozet"]), ("bekliyor", OZ_C))
        await self.taslak_onay(ws, OZ_C)
        self.assertEqual((await self.al(ws, "masa_onay_red", id="posta:" + TID))["kod"], "cok_hizli")

    async def test_baska_ajanin_masasi_bu_masanin_okumasi_ve_gosterimiyle_onaylayamaz(self):
        self.slack_dinle()
        ws_a, _ = await self.masa_baglan()
        await self.merhaba(ws_a)
        await self.taslak()
        await self.al(ws_a, "masa_kart_okundu", id="posta:" + TID)
        await asyncio.sleep(masa.POSTA_EL_EN_AZ_SN + 0.05)            # A'da gösterileli yeterince oldu
        self.ayar["MAESTRO_MASA_ONAY_AJAN"] = AJAN + "," + BASKA
        ws_b, d = await self.masa_baglan(**{"X-Maestro-Masa": BASKA, "X-Maestro-Masa-Oturum": "2"})
        self.assertEqual(d["ajan"], BASKA)
        await self.taslak_onay(ws_b, kaynak="ses", soz="onaylıyorum", ses_bas=90000, ses_bit=90500)
        self.assertEqual((await self.al(ws_b, "masa_onay_red", id="posta:" + TID))["kod"], "seslendirilmedi", "A'daki okuma B'de sayılmaz")
        await self.taslak_onay(ws_b)
        self.assertEqual((await self.al(ws_b, "masa_onay_red", id="posta:" + TID))["kod"], "cok_hizli", "A'daki gösterim B'de sayılmaz")
        self.assertEqual(self.yardimci_cagrilari, [])
        await self.taslak_onay(ws_a)
        await self.al(ws_a, "masa_posta", id="posta:" + TID, durum="gonderildi")
        self.assertEqual(self.yardimci_cagrilari, [("gonder", TID, OZ_A, "masa:%s:el" % AJAN)])
        await self.taslak_onay(ws_b)
        self.assertEqual((await self.al(ws_b, "masa_onay_red", id="posta:" + TID))["kod"], "bekliyor_degil")
        self.assertEqual(len(self.yardimci_cagrilari), 1)

    async def test_taslak_reddi_silmez_yalniz_masada_kapatir(self):
        self.slack_dinle()
        ws, _ = await self.masa_baglan()
        await self.taslak()
        await self.al(ws, "masa_posta", id="posta:" + TID)
        await self.taslak_onay(ws, karar="ret")
        r = await self.al(ws, "masa_posta", id="posta:" + TID, durum="masada_reddedildi")
        self.assertIn("taslak duruyor", r["durum_not"])
        self.assertEqual(self.yardimci_cagrilari, [], "vazgeç (silme) çalışmadı")
        self.assertEqual(panel.POSTA[TID]["durum"], "bekliyor", "konsolda ve Slack'te bekler")
        self.assertEqual(len(self.sistem("Masadan gönderilmedi")), 1)
        await asyncio.sleep(masa.POSTA_EL_EN_AZ_SN + 0.05)
        await self.taslak_onay(ws)
        self.assertIn((await self.al(ws, "masa_onay_red", id="posta:" + TID))["kod"], ("yineleme", "gosterilmedi"))
        self.assertEqual(self.yardimci_cagrilari, [])

    async def test_konsoldan_islem_surerken_masa_gonderemez(self):
        self.slack_dinle()
        ws, _ = await self.masa_baglan()
        await self.taslak()
        await asyncio.sleep(masa.POSTA_EL_EN_AZ_SN + 0.05)
        panel.POSTA_ISLENEN.add(TID)
        await self.taslak_onay(ws)
        self.assertEqual((await self.al(ws, "masa_onay_red", id="posta:" + TID))["kod"], "bekliyor_degil")
        self.assertEqual(self.yardimci_cagrilari, [])

    async def test_posta_uclari_masa_sinifina_kapali(self):
        await self.taslak()
        govde = {"tid": TID, "ozet": OZ_A, "islem": "gonder"}
        for yol in ("/api/posta/onay", "/api/posta/yayinla", "/api/posta/yenile", "/api/posta/kapat"):
            with self.subTest(yol=yol):
                r = await self.c.post(yol, json=govde, headers=self.masa_basligi())
                self.assertEqual(r.status, 404)
                r = await self.c.post(yol, json=govde, headers=dict(self.tarayici(), **self.masa_basligi()))
                self.assertEqual(r.status, 403, "masa başlığı + Access belirteci de geçmez")
        self.assertEqual(self.yardimci_cagrilari, [])
        self.assertEqual(panel.POSTA[TID]["durum"], "bekliyor")
        # konsol ucu (Access doğrulamalı) aynı tamamlama işleviyle çalışmaya devam eder
        r = await self.c.post("/api/posta/onay", json=govde, headers=self.tarayici())
        self.assertEqual((r.status, (await r.json())["durum"]), (200, "gonderildi"))
        self.assertEqual(self.yardimci_cagrilari, [("gonder", TID, OZ_A, "konsol:sahip@ornek.com")])


class SahteMerkez:
    """Merkezin yerel API'sinin (panel.ag_istek) yerine: ajan listesi ve izin ucu (POST /yerel/ajan/{id}/izin; 2026-12-01)."""

    def __init__(self, liste):
        self.liste = liste
        self.istekler = []
        self.izin_hatasi = None

    async def __call__(self, yontem, yol, govde=None, sure=15, akis=False):
        self.istekler.append((yontem, yol, govde))
        if yontem == "GET" and yol == "/yerel/ajanlar":
            return 200, json.loads(json.dumps(self.liste))
        m = re.fullmatch(r"/yerel/ajan/(aj_[0-9a-f]{12})/izin", yol)
        if yontem == "POST" and m:
            if self.izin_hatasi is not None:
                raise self.izin_hatasi
            a = next((x for x in self.liste if x["id"] == m[1] and x.get("durum") != "iptal"), None)
            if a is None:
                raise panel.AgHatasi(404, panel.AG_HATA["ajan_yok"][1], "ajan_yok")
            eski = dict(a.get("izinler") or ACIK)
            a["izinler"] = dict(eski, **{k: govde[k] for k in masa.IZIN_ADLARI if k in govde})
            return 200, {"ok": True, "id": a["id"], "ad": a["ad"], "izinler": dict(a["izinler"]), "degisti": a["izinler"] != eski,
                         "iletildi": a.get("cevrimici") is True}
        raise panel.AgHatasi(404, "yok", "bulunamadi")

    def izin_istekleri(self):
        return [(y, g) for (yon, y, g) in self.istekler if yon == "POST" and y.endswith("/izin")]


class MerkezliTemel(PanelMasaTemel):
    """Merkez taklitli (SahteMerkez) temel: ajan listesi izinleri taşır (yeni merkez)."""

    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.merkez = SahteMerkez([{"id": AJAN, "ad": "Ana PC", "durum": "etkin", "cevrimici": True, "bilgi": {"os": "windows"},
                                    "izinler": dict(ACIK)}])
        panel.AG.update(liste=json.loads(json.dumps(self.merkez.liste)))
        self.yama("ag_istek", self.merkez)

        async def surum():
            return {"panel": "sinama"}
        self.yama("ag_surum", surum)


class AjanAyari(MerkezliTemel):
    async def test_konsoldan_dinleme_anahtari_ve_ajanin_okumasi(self):
        # 2026-12-01: "dinleme" artık merkezdeki ajan iznidir; eski uç onu merkeze iletir, hassasiyet panelde kalır.
        r = await self.c.post("/api/masa/ayar", json={"ajan": AJAN, "dinleme": False}, headers=self.tarayici())
        j = await r.json()
        self.assertEqual((r.status, j["tamam"], j["ayar"]), (200, True, {"dinleme": False, "hassasiyet": 5}))
        self.assertEqual(j["masa"], {AJAN: {"dinleme": False, "hassasiyet": 5}})
        self.assertEqual(self.merkez.izin_istekleri(), [("/yerel/ajan/%s/izin" % AJAN, {"dinleme": False, "kaynak": "konsol:sahip@ornek.com"})])
        self.assertEqual(self.yayin("ag_liste")[-1]["masa"], {AJAN: {"dinleme": False, "hassasiyet": 5}}, "bütün konsollar görür")
        r = await self.c.get("/masa/ayar", headers=self.masa_basligi())
        self.assertEqual(await r.json(), {"dinleme": False, "hassasiyet": 5, "izinler": dict(ACIK, dinleme=False)})
        self.assertFalse(os.path.exists(panel.MASA_AYAR_DOSYASI), "dinleme panel dosyasına yazılmaz")
        r = await self.c.post("/api/masa/ayar", json={"ajan": AJAN, "hassasiyet": 9}, headers=self.tarayici())
        self.assertEqual((await r.json())["ayar"], {"dinleme": False, "hassasiyet": 9})
        with open(panel.MASA_AYAR_DOSYASI, encoding="utf-8") as f:
            kayit = json.load(f)["ajanlar"][AJAN]
        self.assertEqual((kayit["hassasiyet"], kayit["kim"]), (9, "konsol:sahip@ornek.com"))
        self.assertNotIn("dinleme", kayit)
        if os.name != "nt":
            self.assertEqual(os.stat(panel.MASA_AYAR_DOSYASI).st_mode & 0o777, 0o600)
        r = await self.c.get("/masa/ayar", headers=self.masa_basligi(**{"X-Maestro-Masa": BASKA}))
        self.assertEqual(await r.json(), {"dinleme": True, "hassasiyet": 5, "izinler": ACIK}, "başka ajan varsayılanı okur")
        self.assertTrue(self.toplayici.var("masa ayarı değişti", "ajan=" + AJAN, "hassasiyet=9"))
        self.assertTrue(self.toplayici.var("ajan izinleri değişti", "ajan=" + AJAN, "dinleme=kapalı", "kim=konsol:sahip@ornek.com"))

    async def test_alkis_mikrofonu_secimi(self):
        # 2026-12-01: konsoldan seçilen alkış mikrofonu masa-ayar.json'da saklanır; ajan /masa/ayar ile, masa sayfası masa_durum
        # ile okur; null Windows varsayılanına döner (alan kalkar). Hassasiyet ayrı yazılır, birbirini silmez.
        c920 = {"kimlik": "{0.0.1.00000000}.{bbbb}", "ad": "Mikrofon (HD Pro Webcam C920)"}
        r = await self.c.post("/api/masa/ayar", json={"ajan": AJAN, "mikrofon": c920}, headers=self.tarayici())
        j = await r.json()
        self.assertEqual((r.status, j["tamam"], j["ayar"]), (200, True, {"dinleme": True, "hassasiyet": 5, "mikrofon": c920}))
        self.assertEqual(j["masa"], {AJAN: {"dinleme": True, "hassasiyet": 5, "mikrofon": c920}})
        self.assertEqual(self.yayin("ag_liste")[-1]["masa"][AJAN]["mikrofon"], c920, "bütün konsollar görür")
        self.assertEqual(self.merkez.izin_istekleri(), [], "mikrofon merkeze gitmez")
        r = await self.c.get("/masa/ayar", headers=self.masa_basligi())
        self.assertEqual(await r.json(), {"dinleme": True, "hassasiyet": 5, "izinler": ACIK, "mikrofon": c920})
        r = await self.c.get("/masa/ayar", headers=self.masa_basligi(**{"X-Maestro-Masa": BASKA}))
        self.assertEqual(await r.json(), {"dinleme": True, "hassasiyet": 5, "izinler": ACIK}, "başka ajan varsayılanı okur")
        self.assertTrue(self.toplayici.var("masa ayarı değişti", "ajan=" + AJAN, "mikrofon=Mikrofon (HD Pro Webcam C920)"))
        # hassasiyet yazımı mikrofonu korur, mikrofon yazımı hassasiyeti korur
        r = await self.c.post("/api/masa/ayar", json={"ajan": AJAN, "hassasiyet": 8}, headers=self.tarayici())
        self.assertEqual((await r.json())["ayar"], {"dinleme": True, "hassasiyet": 8, "mikrofon": c920})
        with open(panel.MASA_AYAR_DOSYASI, encoding="utf-8") as f:
            kayit = json.load(f)["ajanlar"][AJAN]
        self.assertEqual((kayit["hassasiyet"], kayit["mikrofon"], kayit["kim"]), (8, c920, "konsol:sahip@ornek.com"))
        # masa sayfası seçimi masa_durum ile alır
        self.assertEqual(panel.masa_durum_olayi(type("W", (), {"masa": type("M", (), {"ajan": AJAN, "oturum": 1})()})())["mikrofon"], c920)
        # null: Windows varsayılanı (alan kalkar), hassasiyet kalır
        r = await self.c.post("/api/masa/ayar", json={"ajan": AJAN, "mikrofon": None}, headers=self.tarayici())
        self.assertEqual((await r.json())["ayar"], {"dinleme": True, "hassasiyet": 8})
        r = await self.c.get("/masa/ayar", headers=self.masa_basligi())
        self.assertEqual(await r.json(), {"dinleme": True, "hassasiyet": 8, "izinler": ACIK})
        self.assertTrue(self.toplayici.var("masa ayarı değişti", "ajan=" + AJAN, "mikrofon=Windows varsayılanı"))
        # geçersiz seçim reddedilir, dosya değişmez
        for kotu in ("Mikrofon", {"ad": "a" * 161}, {"kimlik": "", "ad": ""}, {"ad": "a\x07"}, {"kimlik": 5}):
            with self.subTest(kotu=kotu):
                r = await self.c.post("/api/masa/ayar", json={"ajan": AJAN, "mikrofon": kotu}, headers=self.tarayici())
                self.assertEqual(r.status, 400)
        r = await self.c.get("/masa/ayar", headers=self.masa_basligi())
        self.assertEqual(await r.json(), {"dinleme": True, "hassasiyet": 8, "izinler": ACIK})
        # bozuk saklanan seçim Windows varsayılanı sayılır
        with open(panel.MASA_AYAR_DOSYASI, "w", encoding="utf-8") as f:
            json.dump({"ajanlar": {AJAN: {"hassasiyet": 8, "mikrofon": {"kimlik": 5}}}}, f)
        r = await self.c.get("/masa/ayar", headers=self.masa_basligi())
        self.assertEqual(await r.json(), {"dinleme": True, "hassasiyet": 8, "izinler": ACIK})

    async def test_yazma_yalniz_dogrulanmis_tarayicidan(self):
        govde = {"ajan": AJAN, "dinleme": False}
        for ad, baslik, durum in [("masa bağlantısı", self.masa_basligi(), 404), ("yerel anahtar", {"X-Maestro-Yerel": ANAHTAR}, 403),
                                  ("başlıksız", {}, 403), ("X-Maestro-Posta yok", self.tarayici(**{"X-Maestro-Posta": None}), 403),
                                  ("başka kişi", self.tarayici(**{"Cf-Access-Jwt-Assertion": jwt_uret(email="baskasi@ornek.com")}), 403),
                                  ("yerel anahtarlı tarayıcı", self.tarayici(**{"X-Maestro-Yerel": ANAHTAR}), 403)]:
            with self.subTest(ad):
                r = await self.c.post("/api/masa/ayar", json=govde, headers=baslik)
                self.assertEqual(r.status, durum)
        self.assertFalse(os.path.exists(panel.MASA_AYAR_DOSYASI))
        for govde, durum in [({"ajan": BASKA, "dinleme": False}, 404), ({"ajan": "kotu", "dinleme": False}, 400),
                             ({"ajan": AJAN, "hassasiyet": 11}, 400), ({"ajan": AJAN, "dinleme": "hayir"}, 400), ({"ajan": AJAN}, 400)]:
            with self.subTest(govde=govde):
                r = await self.c.post("/api/masa/ayar", json=govde, headers=self.tarayici())
                self.assertEqual(r.status, durum)
        self.assertFalse(os.path.exists(panel.MASA_AYAR_DOSYASI))
        self.assertEqual(self.merkez.izin_istekleri(), [], "doğrulanmamış istek merkeze gitmez")

    async def test_bozuk_dosya_varsayilana_doner(self):
        with open(panel.MASA_AYAR_DOSYASI, "w", encoding="utf-8") as f:
            f.write("{bozuk")
        r = await self.c.get("/masa/ayar", headers=self.masa_basligi())
        self.assertEqual(await r.json(), {"dinleme": True, "hassasiyet": 5, "izinler": ACIK})
        with open(panel.MASA_AYAR_DOSYASI, "w", encoding="utf-8") as f:
            json.dump({"ajanlar": {AJAN: {"dinleme": "evet", "hassasiyet": 99}, "kotu": {"dinleme": False}}}, f)
        r = await self.c.get("/masa/ayar", headers=self.masa_basligi())
        self.assertEqual(await r.json(), {"dinleme": True, "hassasiyet": 5, "izinler": ACIK})

    async def test_merkez_hatasi_konsola_doner(self):
        self.merkez.izin_hatasi = panel.AgHatasi(503, "merkez yanıt vermiyor", "merkez_yok")
        r = await self.c.post("/api/masa/ayar", json={"ajan": AJAN, "dinleme": False}, headers=self.tarayici())
        j = await r.json()
        self.assertEqual((r.status, j["tamam"], j.get("erisim")), (503, False, False))
        r = await self.c.get("/masa/ayar", headers=self.masa_basligi())
        self.assertEqual((await r.json())["dinleme"], True, "değişmedi")


class IzinZorlamasi(MerkezliTemel):
    """2026-12-01 (sahibinin kararı): ajan izinleri merkezde; panel ikinci kapıdır. Masa izni kapalı ajanın masa bağlantısı
    reddedilir ve açığı kesilir; /api/ag/izin yalnız sahibinden; panelin eski dinleme ayarı merkeze taşınır."""

    def izin(self, ajan=AJAN, **iz):
        for liste in (self.merkez.liste, panel.AG["liste"]):
            for a in liste:
                if a["id"] == ajan:
                    a["izinler"] = dict(ACIK, **iz)

    async def kapanis(self, ws, sure=3.0):
        son = time.monotonic() + sure
        while True:
            m = await ws.receive(timeout=max(0.05, son - time.monotonic()))
            if m.type in (aiohttp.WSMsgType.CLOSE, aiohttp.WSMsgType.CLOSED, aiohttp.WSMsgType.CLOSING):
                return ws.close_code, m.extra
            if m.type == aiohttp.WSMsgType.TEXT:
                self.gelen.append(json.loads(m.data))

    async def test_masa_izni_kapaliyken_masa_istekleri_reddedilir(self):
        self.izin(masa=False)
        with self.assertRaises(aiohttp.WSServerHandshakeError) as h:
            await self.c.ws_connect("/ws", headers=self.masa_basligi())
        self.assertEqual(h.exception.status, 403)
        self.assertEqual(panel.MASA_BAGLANTILAR, set())
        for yontem, yol in [("GET", "/masa/ayar"), ("POST", "/api/stt-token"), ("GET", "/konsol.js")]:
            with self.subTest(yol=yol):
                r = await self.c.request(yontem, yol, headers=self.masa_basligi())
                self.assertEqual((r.status, (await r.json())["hata"]), (403, "masa_izin_yok"))
        self.assertTrue(self.toplayici.var("masa isteği reddedildi (masa izni kapalı)", "ajan=" + AJAN, "/ws"))
        # izin listesinde olmayan yol yine 404 (önce izin listesi)
        r = await self.c.get("/api/ayar", headers=self.masa_basligi())
        self.assertEqual(r.status, 404)
        # yalnız dinleme ve el kapalıyken masa bağlantısı açılır; dinleme etkin değil, izinler sayfaya gider
        self.izin(dinleme=False, el=False)
        ws, d = await self.masa_baglan()
        self.assertEqual((d["dinleme"], d["izinler"]), (False, {"masa": True, "dinleme": False, "el": False, "ogretme": False}))
        r = await self.c.get("/masa/ayar", headers=self.masa_basligi())
        self.assertEqual(await r.json(), {"dinleme": False, "hassasiyet": 5, "izinler": {"masa": True, "dinleme": False, "el": False, "ogretme": False}})
        # başka (listede olmayan) ajan: panel bilmiyor, merkez birincil kapı; açık sayılır
        r = await self.c.get("/masa/ayar", headers=self.masa_basligi(**{"X-Maestro-Masa": BASKA}))
        self.assertEqual(r.status, 200)

    async def test_konsoldan_kapatinca_acik_baglanti_4011_ile_kesilir(self):
        ws, _ = await self.masa_baglan()
        r = await self.c.post("/api/ag/izin", json={"ajan": AJAN, "masa": False}, headers=self.tarayici())
        j = await r.json()
        self.assertEqual((r.status, j["tamam"], j["izinler"], j["degisti"], j["iletildi"]),
                         (200, True, {"masa": False, "dinleme": True, "el": True, "ogretme": False}, True, True))
        self.assertEqual(self.merkez.izin_istekleri(), [("/yerel/ajan/%s/izin" % AJAN, {"masa": False, "kaynak": "konsol:sahip@ornek.com"})])
        self.assertEqual(await self.kapanis(ws), (4011, "izin_kapali"))
        self.assertEqual(panel.MASA_BAGLANTILAR, set())
        self.assertNotIn(ws, panel.OTURUM.baglantilar)
        self.assertTrue(self.toplayici.var("masa bağlantısı kesildi (masa izni kapalı)", "ajan=" + AJAN))
        self.assertTrue(self.toplayici.var("ajan izinleri değişti", "ajan=" + AJAN, "masa=kapalı"))
        self.assertEqual([a["izinler"] for a in j["ajanlar"]], [{"masa": False, "dinleme": True, "el": True, "ogretme": False}], "tazelenmiş liste")
        # yeniden açınca bağlanabilir
        r = await self.c.post("/api/ag/izin", json={"ajan": AJAN, "masa": True}, headers=self.tarayici())
        self.assertEqual((await r.json())["izinler"]["masa"], True)
        await self.masa_baglan()

    async def test_komut_satirindan_degisince_olayla_kesilir(self):
        # maestro-ajan izin (merkezin yerel API'si): panel izin_degisti olayıyla listeyi tazeler ve keser.
        ws, _ = await self.masa_baglan()
        self.merkez.liste[0]["izinler"] = dict(ACIK, masa=False)
        await panel.ag_olay_isle("izin_degisti", json.dumps({"olay": "izin_degisti", "ajan": AJAN, "neden": "masa:kapali"}))
        self.assertEqual(await self.kapanis(ws), (4011, "izin_kapali"))
        self.assertEqual(self.yayin("ag_olay")[-1]["olay"], "izin_degisti")

    async def test_suren_masa_turu_ve_kuyruk_kesilir_konsol_turu_kesilmez(self):
        o = panel.OTURUM
        self.addCleanup(setattr, o, "sira", [])
        o.t = {"kaynak": {"tur": "masa", "ajan": AJAN}}
        bekleyen = {"metin": "sıradaki", "masa": AJAN}
        baska = {"metin": "konsoldan"}
        o.sira = [bekleyen, baska]
        self.izin(masa=False)
        panel.masa_izin_uygula("sinama")
        await self.bekle_kosul(lambda: any(y.get("type") == "control_request" for y in self.surec.stdin.yazilan))
        kes = [y for y in self.surec.stdin.yazilan if y.get("type") == "control_request"]
        self.assertEqual(kes[0]["request"], {"subtype": "interrupt"})
        self.assertTrue(bekleyen.get("dus"))
        self.assertFalse(baska.get("dus"))
        await self.bekle_kosul(lambda: self.toplayici.var("masa izni kapalı: süren tur kesildi", "kuyruktan 1 söz"))
        panel.masa_izin_uygula("yine")             # tur başına bir kez
        await asyncio.sleep(0.05)
        self.assertEqual(len([y for y in self.surec.stdin.yazilan if y.get("type") == "control_request"]), 1)
        o.t = {"kaynak": {"tur": "konsol", "ajan": None}}
        panel.masa_izin_uygula("konsol")
        await asyncio.sleep(0.05)
        self.assertEqual(len([y for y in self.surec.stdin.yazilan if y.get("type") == "control_request"]), 1, "konsol turu kesilmez")
        o.t = {"kaynak": {"tur": "masa", "ajan": BASKA}}
        panel.masa_izin_uygula("baska")
        await asyncio.sleep(0.05)
        self.assertEqual(len([y for y in self.surec.stdin.yazilan if y.get("type") == "control_request"]), 1, "izinli ajanın turu kesilmez")
        o.t = None

    async def test_izin_ucu_yalniz_sahibinden(self):
        for ad, baslik, durum in [("masa bağlantısı", self.masa_basligi(), 404), ("yerel anahtar", {"X-Maestro-Yerel": ANAHTAR}, 403),
                                  ("başlıksız", {}, 403), ("X-Maestro-Posta yok", self.tarayici(**{"X-Maestro-Posta": None}), 403),
                                  ("başka kişi", self.tarayici(**{"Cf-Access-Jwt-Assertion": jwt_uret(email="baskasi@ornek.com")}), 403),
                                  ("yerel anahtarlı tarayıcı", self.tarayici(**{"X-Maestro-Yerel": ANAHTAR}), 403)]:
            with self.subTest(ad):
                r = await self.c.post("/api/ag/izin", json={"ajan": AJAN, "masa": True}, headers=baslik)
                self.assertEqual(r.status, durum)
        for govde in ({"ajan": AJAN}, {"ajan": AJAN, "masa": "evet"}, {"ajan": "kotu", "masa": True}, {"ajan": AJAN, "baska": True}):
            with self.subTest(govde=govde):
                r = await self.c.post("/api/ag/izin", json=govde, headers=self.tarayici())
                self.assertEqual(r.status, 400)
        self.assertEqual(self.merkez.izin_istekleri(), [])
        r = await self.c.post("/api/ag/izin", json={"ajan": BASKA, "el": True}, headers=self.tarayici())
        self.assertEqual((r.status, (await r.json())["kod"]), (404, "ajan_yok"))
        self.assertFalse(masa.http_izinli("POST", "/api/ag/izin", "/api/ag/izin"), "masa sınıfının izin listesinde yok")

    async def test_eski_panel_dinlemesi_merkeze_tasinir(self):
        UCUNCU = "aj_cccccccccccc"
        self.merkez.liste.append({"id": BASKA, "ad": "Busra", "durum": "etkin", "cevrimici": False, "bilgi": {"os": "windows"},
                                  "izinler": dict(ACIK)})
        with open(panel.MASA_AYAR_DOSYASI, "w", encoding="utf-8") as f:
            json.dump({"ajanlar": {AJAN: {"dinleme": False, "hassasiyet": 7, "kim": "konsol:eski"}, BASKA: {"dinleme": True, "hassasiyet": 3},
                                   UCUNCU: {"dinleme": False, "hassasiyet": 5}}}, f)
        await panel.ag_yenile()
        self.assertEqual(self.merkez.izin_istekleri(), [("/yerel/ajan/%s/izin" % AJAN, {"dinleme": False, "kaynak": "panel:gecis"})])
        with open(panel.MASA_AYAR_DOSYASI, encoding="utf-8") as f:
            hepsi = json.load(f)["ajanlar"]
        self.assertEqual((hepsi[AJAN], hepsi[BASKA]), ({"hassasiyet": 7, "kim": "konsol:eski"}, {"hassasiyet": 3}))
        self.assertEqual(hepsi[UCUNCU], {"dinleme": False, "hassasiyet": 5}, "merkezde olmayan ajana dokunulmaz")
        self.assertEqual(panel.ajan_izinleri(AJAN), {"masa": True, "dinleme": False, "el": True, "ogretme": False}, "bugünkü davranış korunur")
        r = await self.c.get("/masa/ayar", headers=self.masa_basligi())
        self.assertEqual(await r.json(), {"dinleme": False, "hassasiyet": 7, "izinler": {"masa": True, "dinleme": False, "el": True, "ogretme": False}})
        self.assertTrue(self.toplayici.var("eski panel dinleme ayarı merkeze taşındı", "ajan=" + AJAN))
        await panel.ag_yenile()
        self.assertEqual(len(self.merkez.izin_istekleri()), 1, "bir kez")

    async def test_tasima_eski_merkezde_ve_hatada_bekler(self):
        for a in self.merkez.liste:
            a.pop("izinler")                       # eski merkez: izin yok
        with open(panel.MASA_AYAR_DOSYASI, "w", encoding="utf-8") as f:
            json.dump({"ajanlar": {AJAN: {"dinleme": False, "hassasiyet": 5}}}, f)
        await panel.ag_yenile()
        self.assertEqual(self.merkez.izin_istekleri(), [])
        r = await self.c.get("/masa/ayar", headers=self.masa_basligi())
        self.assertEqual((await r.json())["dinleme"], False, "eski ayar eski merkezde geçerli kalır")
        self.merkez.liste[0]["izinler"] = dict(ACIK)
        self.merkez.izin_hatasi = panel.AgHatasi(503, "merkez yanıt vermiyor", "merkez_yok")
        await panel.ag_yenile()
        with open(panel.MASA_AYAR_DOSYASI, encoding="utf-8") as f:
            self.assertEqual(json.load(f)["ajanlar"][AJAN]["dinleme"], False, "taşınamadıysa anahtar kalır")
        self.assertTrue(self.toplayici.var("eski dinleme ayarı merkeze taşınamadı", "ajan=" + AJAN))
        self.merkez.izin_hatasi = None
        await panel.ag_yenile()
        with open(panel.MASA_AYAR_DOSYASI, encoding="utf-8") as f:
            self.assertNotIn("dinleme", json.load(f)["ajanlar"][AJAN])

    async def test_kamera_izin_yok_sozu(self):
        ws, _ = await self.masa_baglan()
        await self.yolla(ws, t="masa_soyle", kod="kamera_izin_yok")
        s = await self.al(ws, "masa_soylendi", kod="kamera_izin_yok")
        self.assertIn("kamera ile kontrol kapalı", s["metin"])

    def test_ag_izin_node(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node yok; elle: node --test sunucu/posta/ag_izin.test.mjs")
        p = subprocess.run([node, "--test", os.path.join(BURA, "ag_izin.test.mjs")], capture_output=True, timeout=120)
        self.assertEqual(p.returncode, 0, p.stdout.decode("utf-8", "replace")[-3000:])


class HerZamanSorEkleri(unittest.TestCase):
    def test_masa_kaliplari(self):
        for komut in ("curl -H 'X-Maestro-Masa: aj_0123456789ab' http://127.0.0.1:8081/ws", "curl -X POST https://maestro.ornek.com/api/masa/ayar",
                      "cat ~/maestro-panel/masa-ayar.json"):
            self.assertTrue(panel.HER_ZAMAN_SOR.search(komut), komut)
        self.assertFalse(panel.HER_ZAMAN_SOR.search("maestro-ajan liste"))

    def test_ajan_izni_her_zaman_sorulur(self):
        # 2026-12-01: Maestro bir cihazın kendisine konuşma iznini kendiliğinden açamaz; otomatik onayda da geçmez.
        for komut in ("maestro-ajan izin 'Ana PC' masa acik", "maestro-ajan  izin aj_0123456789ab dinleme kapali",
                      "curl -X POST https://maestro.ornek.com/api/ag/izin -d '{}'", "curl -H 'X-Maestro-Yerel: x' http://127.0.0.1:8085/yerel/ajan/x/izin"):
            self.assertTrue(panel.HER_ZAMAN_KORUMA.search(komut), komut)
            self.assertTrue(panel.HER_ZAMAN_SOR.search(komut), komut)
        self.assertFalse(panel.HER_ZAMAN_KORUMA.search("maestro-ajan liste --ayrinti"))

    def test_tv_kur_kaldir_ekle_otomatik_onayda_da_sorulur(self):
        # Sahibin kararı: APK kurma her zaman onay kartı (otomatik onay açıkken de).
        for komut in ("maestro-ajan tv kur 'Salon TV' /tmp/a.apk", "maestro-ajan  tv kaldir 'Salon TV' org.xbmc.kodi",
                      "maestro-ajan tv ekle 192.168.1.20 --ad 'Salon TV'"):
            self.assertTrue(panel.HER_ZAMAN_SOR.search(komut), komut)
        for komut in ("maestro-ajan tv tus 'Salon TV' ses_ac", "maestro-ajan tv durum 'Salon TV'", "maestro-ajan tv liste"):
            self.assertFalse(panel.HER_ZAMAN_SOR.search(komut), komut)


if __name__ == "__main__":
    unittest.main(verbosity=2)
