# -*- coding: utf-8 -*-
"""Panelin "Onaylar ve kurallar" vekil uçları (/api/ortak/*; sunucu/pi/panel/panel.py): sahte bir Ubden Ortak servisiyle
(aiohttp sınama sunucusu; /api/v1/konsol/* ve araç uçlarını taklit eder). Gerçek servis, Infisical ve Cloudflare kullanılmaz.
Tarayıcı kapısı test_panel_ag.py'deki gibi sınanır: Access anahtarları taklit, belirteç test_onay'ın anahtarıyla imzalı.

Çalıştırma:  python -m unittest test_panel_ortak -v   (sunucu/posta içinde)
"""
import asyncio
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from unittest import mock

BURA = os.path.dirname(os.path.abspath(__file__))
os.environ["MAESTRO_POSTA_KOK"] = BURA
sys.path.insert(0, BURA)
sys.path.insert(0, os.path.join(BURA, "..", "pi", "panel"))
import aiohttp  # noqa: E402
from aiohttp import web  # noqa: E402
from aiohttp.test_utils import TestClient, TestServer  # noqa: E402

import cf_erisim  # noqa: E402
import masa  # noqa: E402
import panel  # noqa: E402
from test_onay import AUD, TAKIM, jwks, jwt_uret  # noqa: E402

TOKEN = "ortak-sinama-belirteci-0123456789abcdef"
HAM_SIR = "xoxb-000000000000-gizli-deger"
YAZMA_UCLARI = {"/api/ortak/onay/karar": {"id": 1, "karar": "onayla", "surum": 1}, "/api/ortak/oto-onay/kapat": {"id": 3},
                "/api/ortak/oto-onay/ac": {"id": 2}, "/api/ortak/oto-onay/bitis": {"id": 3, "bitis": None},
                "/api/ortak/yol/karar": {"id": 7, "karar": "onayla"}, "/api/ortak/yol/emekli": {"id": 8}}
KAYNAK = "konsol:sahip@ornek.com"              # panelin kapıdan doğruladığı e-posta; servis kararın kaynağı olarak saklar
OKUMA_UCLARI = ("/api/ortak/onay", "/api/ortak/oto-onay", "/api/ortak/yol", "/api/ortak/kullanim", "/api/ortak/onay/1")


def onaylar():
    return [{"id": 1, "tur": "posta", "isteyen": "feride", "kutu": "muhasebe@ornek.com", "kime": ["musteri@ornek.com"], "bilgi": ["finans@ornek.com"],
             "konu": "Ekim ekstresi", "dis": True, "para": True, "taahhut": False, "nedenler": ["dış alıcı: ornek.com"], "kategori": "ekstre-yaniti",
             "gorev": "UBD-21", "durum": "bekliyor", "surum": 1, "olusturma": "2026-12-09T10:00:00+03:00", "govde": "Merhaba, parola: " + HAM_SIR, "ozet": "x"},
            {"id": 2, "tur": "yol", "isteyen": "ceyda", "yol_id": 7, "kime": [], "bilgi": [], "konu": "Ekstre yanıtı", "dis": False, "para": False,
             "taahhut": False, "nedenler": [], "kategori": "genel", "gorev": None, "durum": "bekliyor", "surum": 2, "olusturma": "2026-12-09T11:00:00+03:00",
             "govde": "1. adım", "ozet": "y"}]


class SahteOrtak:
    """Ubden Ortak 0.4.1+ REST yüzeyinin sınama taklidi (yanıt biçimleri ortak/sunucu.py ve ortak/onay.py ile aynı): kararlar
    /api/v1/konsol/* uçlarındadır; araç uçları (onay_karar, yol_karar…) sahibin sözü olmadan reddeder, panel onları ÇAĞIRMAZ."""

    def __init__(self):
        self.onaylar = onaylar()
        self.cagrilar = []                     # (yöntem, yol, gövde)
        self.belirtecler = []
        self.kullanim_sayisi = 0
        self.ret = None                        # (durum, gövde): her isteğe bu yanıt
        self.olay_son = 1041                   # konsol/olaylar: ortak/kopru.olaylar gibi {"tamam", "son", "olaylar"}
        self.olaylar = []
        self.zamanlama_destegi = False
        self.devirler = None                   # Ortak 0.5.20 engine_devirler: liste (None: uç yok, eski Ortak → 404)
        self.devir_toplam = None               # verilirse yanıttaki toplam (listeden büyükse liste eksik demektir)

    def yazmalar(self):
        return [c for c in self.cagrilar if c[0] == "POST"]

    def uygulama(self):
        @web.middleware
        async def kimlik(req, handler):
            self.belirtecler.append(req.headers.get("Authorization"))
            govde = await req.json() if req.can_read_body else None
            self.cagrilar.append((req.method, req.path_qs, govde))
            if req.headers.get("Authorization") != "Bearer " + TOKEN:
                return web.json_response({"hata": "kimlik"}, status=401)
            if self.ret:
                return web.json_response(self.ret[1], status=self.ret[0])
            req["govde"] = govde or {}
            return await handler(req)

        async def konsol(req):
            ne = req.match_info["ne"]
            if ne == "olaylar":
                return web.json_response({"tamam": True, "son": self.olay_son, "olaylar": self.olaylar})
            if ne == "onay":
                durum = req.query.get("durum")
                if durum == "acik" and not self.zamanlama_destegi:
                    return web.json_response({"metin": "hata: durum: bekliyor | hepsi"}, status=400)
                acik = ("bekliyor", "zamanlandi", "gonderiliyor", "teslim_belirsiz")
                return web.json_response({"onaylar": [{k: v for k, v in o.items() if k not in ("govde", "ozet")} for o in self.onaylar
                                                      if durum in (None, "hepsi", o["durum"]) or (durum == "acik" and o["durum"] in acik)]})
            if ne == "oto-onay":
                return web.json_response({"kurallar": [{"id": 3, "ajan": "feride", "alicilar": ["musteri@ornek.com"], "kategori": "ekstre-yaniti", "etkin": True,
                                                        "kullanim": 4, "son_ileti": "Ekim ekstresi", "olusturan": "deniz", "olusturma": "2026-12-01T09:00:00+03:00"},
                                                       {"id": 2, "ajan": "ceyda", "alicilar": ["a@ornek.com"], "kategori": "genel", "etkin": False}]})
            return web.json_response({"yollar": [{"id": 7, "durum": "oneri", "baslik": "Ekstre yanıtı", "adimlar": ["bir", "iki"], "kaynak_gorev": "UBD-9"},
                                                 {"id": 8, "durum": "onayli", "baslik": "Tahakkuk", "adimlar": ["bir"], "kaynak_gorev": None}]})

        def bul(req):
            return next((x for x in self.onaylar if str(x["id"]) == req.match_info["id"]), None)

        def yok(ne, no):
            return web.json_response({"tamam": False, "kod": 4, "metin": "hata: %s yok: %s" % (ne, no)}, status=404)

        async def onay_tek(req):
            o = bul(req)
            if not o:
                return yok("onay isteği", "O-" + req.match_info["id"])
            return web.json_response({"onay": dict({k: v for k, v in o.items() if k not in ("govde", "ozet")},
                                                   govde_maskeli=o["govde"].replace(HAM_SIR, "‹gizli›"), maskelenen=int(HAM_SIR in o["govde"]))})

        def karar_ver(o, g):
            if g["karar"] in ("zamanla", "zaman_iptal"):
                if not self.zamanlama_destegi:
                    return web.json_response({"metin": "hata: bilinmeyen karar"}, status=400)
                o["durum"] = "zamanlandi" if g["karar"] == "zamanla" else "bekliyor"
                return web.json_response({"durum": o["durum"]})
            if o["durum"] != "bekliyor":
                return web.json_response({"tamam": False, "kod": 6, "metin": "hata: O-%s için karar zaten verilmiş" % o["id"]}, status=409)
            if g.get("surum") is not None and g["surum"] != o["surum"]:
                return web.json_response({"tamam": False, "kod": 6, "metin": "hata: O-%s değişti (sürüm %s); yeniden bakın" % (o["id"], o["surum"])}, status=409)
            o["durum"] = "revize" if g["karar"] == "revize" else "reddedildi" if g["karar"] == "reddet" else "onaylandi"
            o["karar_kaynak"] = g.get("kaynak")
            return web.json_response({"onay": "O-%s" % o["id"], "durum": o["durum"], "metin": "O-%s: %s" % (o["id"], g["karar"])})

        async def onay_karar(req):
            o = bul(req)
            return karar_ver(o, req["govde"]) if o else yok("onay isteği", "O-" + req.match_info["id"])

        async def yol_karar(req):
            o = next((x for x in self.onaylar if str(x.get("yol_id")) == req.match_info["id"]), None)
            return karar_ver(o, req["govde"]) if o else yok("yol önerisi", "#" + req.match_info["id"])

        async def yol_emekli(req):
            return web.json_response({"yol": int(req.match_info["id"]), "durum": "emekli", "metin": "yol #%s: emekli" % req.match_info["id"]})

        async def kullanim(req):
            self.kullanim_sayisi += 1
            return web.json_response({"gun": 7, "metin": "KULLANIM son 7 gün\nGÖREV 3", "uretim": "2026-12-09T10:00:00Z", "onbellek": False})

        async def kural(req):
            islem, g = req.match_info["islem"], req["govde"]
            if islem == "kapat":
                return web.json_response({"kural": int(req.match_info["id"]), "durum": "kapali"})
            return web.json_response(dict({"kural": int(req.match_info["id"]), "etkin": True, "degisti": True}, **({"bitis": g.get("bitis")} if islem == "bitis" else {})))

        async def arac(req):                       # araç uçları: panel artık hiçbirini çağırmamalı
            return web.json_response({"tamam": False, "kod": 7, "metin": "hata: araç ucu panelden çağrılmaz"}, status=403)

        async def devirler(req):                   # Ortak 0.5.20 açık devir listesi (maestro-engine devirler --json ile aynı veri); salt okunur
            if self.devirler is None:
                return web.json_response({"tamam": False, "kod": 4, "metin": "hata: bilinmeyen araç: engine_devirler"}, status=404)
            return web.json_response({"tamam": True, "metin": "%d açık devir" % len(self.devirler),
                                      "veri": {"devirler": self.devirler, "toplam": len(self.devirler) if self.devir_toplam is None else self.devir_toplam}})

        app = web.Application(middlewares=[kimlik])
        app.router.add_post("/api/v1/engine_devirler", devirler)
        app.router.add_get("/api/v1/konsol/kullanim", kullanim)
        app.router.add_get(r"/api/v1/konsol/onay/{id:\d+}", onay_tek)
        app.router.add_post(r"/api/v1/konsol/onay/{id:\d+}/karar", onay_karar)
        app.router.add_post(r"/api/v1/konsol/yol/{id:\d+}/karar", yol_karar)
        app.router.add_post(r"/api/v1/konsol/yol/{id:\d+}/emekli", yol_emekli)
        app.router.add_post(r"/api/v1/konsol/oto-onay/{id:\d+}/{islem:kapat|ac|bitis}", kural)
        app.router.add_get("/api/v1/konsol/{ne}", konsol)
        app.router.add_post("/api/v1/{ad}", arac)
        return app


class PanelOrtakSinamalari(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.ortak = SahteOrtak()
        self.os = TestServer(self.ortak.uygulama())
        await self.os.start_server()
        self.addAsyncCleanup(self.os.close)
        self.ayar = {"MAESTRO_CF_TAKIM": TAKIM, "MAESTRO_CF_AUD": AUD, "MAESTRO_SAHIP_EPOSTA": "sahip@ornek.com"}
        anahtarlar = cf_erisim.anahtarlar_coz(jwks())

        def yama(ad, deger):
            eski = getattr(panel, ad)
            setattr(panel, ad, deger)
            self.addCleanup(setattr, panel, ad, eski)

        async def cf_anahtarlar(takim, yenile=False):
            return anahtarlar

        self.token_cagri = []

        async def ortak_token(yenile=False):
            self.token_cagri.append(yenile)
            return TOKEN

        yama("ORTAK_ENGINE", "https://engine.ornek.com")
        yama("ORTAK_KOK", str(self.os.make_url("/")).rstrip("/"))
        yama("ortak_token", ortak_token)
        yama("ops_env", lambda: dict(self.ayar))
        yama("cf_anahtarlar", cf_anahtarlar)
        panel.ORTAK.update(token="", zaman=0.0, kullanim=None, kullanim_zaman=0.0)
        self.addCleanup(panel.ORTAK.update, token="", zaman=0.0, kullanim=None, kullanim_zaman=0.0)
        panel.OTURUM.http = aiohttp.ClientSession()
        self.addAsyncCleanup(self.oturum_kapat)
        app = panel.uygulama()
        app.on_startup.remove(panel.basla)
        app.on_cleanup.remove(panel.bitir)
        self.c = TestClient(TestServer(app))
        await self.c.start_server()
        self.addAsyncCleanup(self.c.close)
        self.kaynak = "http://" + str(self.c.make_url("/")).split("://", 1)[1].rstrip("/")

    async def oturum_kapat(self):
        await panel.OTURUM.http.close()
        panel.OTURUM.http = None

    def tarayici(self, **degisen):
        h = {"Origin": self.kaynak, "X-Maestro-Posta": "1", "Cf-Ray": "8e1f2a3b4c5d6e7f-IST", "Sec-Fetch-Site": "same-origin",
             "Cf-Connecting-Ip": "203.0.113.9", "X-Forwarded-For": "203.0.113.9", "Cf-Access-Jwt-Assertion": jwt_uret(email="sahip@ornek.com")}
        h.update(degisen)
        return {k: v for k, v in h.items() if v is not None}

    async def yaz(self, yol, govde, **baslik):
        return await self.c.post(yol, json=govde, headers=self.tarayici(**baslik))

    # ------------------------------------------------------------------ okuma

    async def test_baglanti_kurulamazsa_kisa_aralikla_yeniden_denenir(self):
        """REGRESYON (canlı senaryo sınaması, 2026-12-10): tek seferlik bağlantı hatası (ClientConnectorError) konsolda 502 "servise ulaşılamıyor"
        olarak görünüyordu. Bağlantı kurulamadıysa istek servise gitmemiştir: kısa aralıkla yeniden denenir; ağ hatasının öbür türleri yinelenmez."""
        import inspect
        gercek, say = panel.OTURUM.http.request, {"n": 0, "dus": 2}
        anahtar = [k for k in inspect.signature(aiohttp.client_reqrep.ConnectionKey).parameters]

        def sahte(yontem, adres, **kw):
            say["n"] += 1
            if say["n"] <= say["dus"]:
                raise aiohttp.ClientConnectorError(aiohttp.client_reqrep.ConnectionKey(**{k: None for k in anahtar}), OSError(111, "bağlantı reddedildi"))
            return gercek(yontem, adres, **kw)
        panel.OTURUM.http.request = sahte
        self.addCleanup(setattr, panel.OTURUM.http, "request", gercek)
        eski_ara = panel.ORTAK_BAGLANTI_ARA
        panel.ORTAK_BAGLANTI_ARA = 0.01
        self.addCleanup(setattr, panel, "ORTAK_BAGLANTI_ARA", eski_ara)
        r = await self.c.get("/api/ortak/onay")
        self.assertEqual((r.status, (await r.json())["tamam"], say["n"]), (200, True, 3), "iki bağlantı hatasından sonra üçüncü deneme başarılı")
        say.update(n=0, dus=99)
        r = await self.c.get("/api/ortak/onay")
        j = await r.json()
        self.assertEqual((r.status, j["erisim"], say["n"]), (502, False, panel.ORTAK_BAGLANTI_DENEME), "servis gerçekten yoksa sınırlı deneme, sonra 502")
        self.assertIn("ClientConnectorError", j["neden"])

        def zaman_asimi(yontem, adres, **kw):
            say["n"] += 1
            raise asyncio.TimeoutError()
        say.update(n=0)
        panel.OTURUM.http.request = zaman_asimi
        r = await self.c.get("/api/ortak/onay")
        self.assertEqual((r.status, say["n"]), (502, 1), "zaman aşımı YİNELENMEZ (istek servise ulaşmış olabilir)")
        self.assertEqual((panel.ORTAK_BAGLANTI_DENEME, panel.ORTAK_BAGLANTI_ARA <= 1), (3, True))
        k = inspect.getsource(panel.basla) + inspect.getsource(panel.http_oturumu)
        self.assertIn("OTURUM.http = http_oturumu()", k)
        self.assertIn("ttl_dns_cache=DNS_BELLEK_SN", k, "giden oturum DNS yanıtlarını bellekte tutar (çözümleyici takılmalarına karşı)")
        self.assertIn("resolver=DNS[\"cozumleyici\"]", k, "v5: eskiyi sun, arkada yenile çözümleyicisi")
        self.assertIn("keepalive_timeout=HTTP_BAGLANTI_OMRU", k, "v5: kalıcı bağlantı")
        self.assertGreaterEqual(panel.DNS_BELLEK_SN, 60)
        self.assertTrue(30 <= panel.HTTP_BAGLANTI_OMRU < 180, "vekilin boşta kapatma süresinin (180 sn) altında")

    async def test_v5_dns_bellegi_gercekten_kullanilir_ve_baglanti_kalici(self):
        """v5 (2026-12-10): Çözümleyici ara sıra saniyelerce takılabilir. Aynı ada giden istekler (a) bağlantıyı yeniden kullanır,
        (b) bağlantı kapansa da yeniden ÇÖZÜMLEMEZ, (c) bellek eskiyince çözümlemeyi BEKLEMEZ (eski adres hemen döner, arkada yenilenir),
        (d) çözümleyici yanıt vermezse eski adresle sürer."""
        import socket as _s
        port = self.os.port
        cagri, gecikme, hata = [], [0.0], [False]

        class Sahte(aiohttp.abc.AbstractResolver):
            async def resolve(ic, host, port_=0, family=_s.AF_INET):
                cagri.append(host)
                await asyncio.sleep(gecikme[0])
                if hata[0]:
                    raise OSError("çözümleyici yanıt vermedi")
                return [{"hostname": host, "host": "127.0.0.1", "port": port_, "family": _s.AF_INET, "proto": 0, "flags": _s.AI_NUMERICHOST}]

            async def close(ic):
                pass

        yeni_baglanti = []
        iz = aiohttp.TraceConfig()

        async def acildi(o, b, p):
            yeni_baglanti.append(1)
        iz.on_connection_create_end.append(acildi)
        coz = panel.KaliciCozumleyici(ic=Sahte(), taze=panel.DNS_BELLEK_SN)
        async with aiohttp.ClientSession(connector=aiohttp.TCPConnector(resolver=coz, ttl_dns_cache=panel.DNS_BELLEK_SN, keepalive_timeout=panel.HTTP_BAGLANTI_OMRU),
                                         trace_configs=[iz]) as s:
            adres = "http://ortak.sinama.yerel:%d/api/v1/konsol/onay" % port
            b = {"Authorization": "Bearer " + TOKEN}
            for _ in range(4):
                async with s.get(adres, headers=b) as r:
                    await r.read()
            self.assertEqual((len(cagri), len(yeni_baglanti)), (1, 1), "dört istek: tek çözümleme, tek bağlantı (kalıcı bağlantı yeniden kullanıldı)")
            for bg in list(s.connector._conns.values()):       # boştaki bağlantılar kapandı (15 sn'lik eski ömür / karşı taraf kapattı)
                for proto, *_ in bg:
                    proto.close()
            s.connector._conns.clear()
            async with s.get(adres, headers=b) as r:
                await r.read()
            self.assertEqual((len(cagri), len(yeni_baglanti)), (1, 2), "yeni bağlantı açıldı ama ad yeniden ÇÖZÜMLENMEDİ (5 dk'lık bellek)")
            # bağlayıcının belleği doldu (5 dk geçti) + çözümleyici 3 sn takılıyor: istek BEKLEMEZ
            s.connector._cached_hosts.clear()
            coz.bellek = {a: (an - panel.DNS_BELLEK_SN - 1, r_) for a, (an, r_) in coz.bellek.items()}
            for bg in list(s.connector._conns.values()):
                for proto, *_ in bg:
                    proto.close()
            s.connector._conns.clear()
            gecikme[0] = 3.0
            t0 = asyncio.get_running_loop().time()
            async with s.get(adres, headers=b) as r:
                await r.read()
            sure = asyncio.get_running_loop().time() - t0
            self.assertLess(sure, 1.0, "eski adres hemen döndü; yenileme arka planda")
            self.assertEqual(coz.sayac["eski"], 1)
            await asyncio.sleep(0.05)
            self.assertEqual(len(cagri), 2, "arka planda TEK yenileme başladı")
            # yenileme başarısız olursa eski adres durur
            hata[0], gecikme[0] = True, 0.0
            await coz.close()
            coz.suren.clear()
            s.connector._cached_hosts.clear()
            for bg in list(s.connector._conns.values()):
                for proto, *_ in bg:
                    proto.close()
            s.connector._conns.clear()
            async with s.get(adres, headers=b) as r:
                self.assertEqual(r.status, 200, "çözümleyici hata verse de eski adresle istek gider")
            await asyncio.sleep(0.05)
            self.assertGreaterEqual(coz.sayac["hata"], 1)
            self.assertEqual([a[:2] for a in coz.bellek], [("ortak.sinama.yerel", port)], "eski yanıt bellekte durur")
        yama_eski = panel.DNS["cozumleyici"]
        panel.DNS["cozumleyici"] = coz
        try:
            o = panel.dns_ozeti()
        finally:
            panel.DNS["cozumleyici"] = yama_eski
        self.assertEqual((o["ad"], o["taze"] >= 0, o["eski"] >= 1, o["ag"] >= 2), (1, True, True, True))

    async def test_listeler_servisten_gelir_ve_belirtec_tarayiciya_sizmaz(self):
        r = await self.c.get("/api/ortak/onay")
        j, ham = await r.json(), await r.text()
        self.assertEqual((r.status, j["tamam"], [o["id"] for o in j["onaylar"]]), (200, True, [1, 2]))
        self.assertEqual(self.ortak.cagrilar[-1][:2], ("GET", "/api/v1/konsol/onay?durum=bekliyor"), "yalnız bekleyenler istenir")
        self.assertEqual(j["onaylar"][0]["gorev_url"], "https://engine.ornek.com/UBD/issues/UBD-21")
        self.assertEqual(j["onaylar"][1]["gorev_url"], "")
        self.assertNotIn("govde", j["onaylar"][0])
        self.assertIn("no-store", r.headers["Cache-Control"])
        r = await self.c.get("/api/ortak/oto-onay")
        j = await r.json()
        self.assertEqual([(k["id"], k["etkin"]) for k in j["kurallar"]], [(3, True), (2, False)], "kapalı kurallar da gelir")
        ham += await r.text()
        r = await self.c.get("/api/ortak/yol")
        j = await r.json()
        self.assertEqual([(y["id"], y["gorev_url"]) for y in j["yollar"]], [(7, "https://engine.ornek.com/UBD/issues/UBD-9"), (8, "")])
        ham += await r.text()
        self.assertNotIn(TOKEN, ham)
        self.assertEqual(set(self.ortak.belirtecler), {"Bearer " + TOKEN})
        self.assertEqual(self.ortak.yazmalar(), [], "okuma uçları servise yazmaz")

    async def test_panel_saatli_karar_ve_iptal(self):
        self.ortak.zamanlama_destegi = True
        yol = "/api/ortak/onay/karar"
        karar = {"id": 1, "surum": 1, "karar": "zamanla", "gonderim_zamani": "2030-07-15T09:30"}
        r = await self.yaz(yol, karar)
        self.assertEqual((r.status, (await r.json())["veri"]["durum"]), (200, "zamanlandi"))
        self.assertEqual(self.ortak.yazmalar()[0][2], {"surum": 1, "karar": "zamanla", "kaynak": KAYNAK,
                                                       "gonderim_zamani": "2030-07-15T09:30"})
        r = await self.c.get("/api/ortak/onay?durum=acik")
        j = await r.json()
        self.assertEqual([o["id"] for o in j["onaylar"]], [2])
        self.assertEqual([o["id"] for o in j["planlar"]], [1])
        r = await self.yaz(yol, {"id": 1, "surum": 2, "karar": "zaman_iptal"})
        self.assertEqual((await r.json())["veri"]["durum"], "bekliyor")
        self.assertEqual(self.ortak.yazmalar()[-1][2]["surum"], 2)

    async def test_eski_ortak_listeye_doner_saatli_karari_yinelemez(self):
        r = await self.c.get("/api/ortak/onay?durum=acik")
        j = await r.json()
        self.assertEqual(([o["id"] for o in j["onaylar"]], j["planlar"]), ([1, 2], []))
        self.assertNotIn("zamanlama_acik", j["onaylar"][0])
        karar = {"id": 1, "surum": 1, "karar": "zamanla", "gonderim_zamani": "2030-07-15T09:30"}
        r = await self.yaz("/api/ortak/onay/karar", karar)
        self.assertEqual(r.status, 400)
        self.assertEqual([x[2]["karar"] for x in self.ortak.yazmalar()], ["zamanla"])
        self.assertEqual(self.ortak.onaylar[0]["durum"], "bekliyor")
        for degisim in ({"gonderim_zamani": None}, {"gonderim_zamani": ""}, {"karar": "onayla"}):
            r = await self.yaz("/api/ortak/onay/karar", dict(karar, **degisim))
            self.assertEqual(r.status, 400)
        self.assertEqual(len(self.ortak.yazmalar()), 1)

    async def test_govde_maskeli_metinden_gelir(self):
        r = await self.c.get("/api/ortak/onay/1")
        j = await r.json()
        self.assertEqual((r.status, j["id"], j["surum"], j["govde_var"]), (200, 1, 1, True))
        self.assertEqual(self.ortak.cagrilar[-1][:2], ("GET", "/api/v1/konsol/onay/1"), "gövde konsol ucundan (maskeli) gelir")
        self.assertEqual(j["govde"], "Merhaba, parola: ‹gizli›")
        self.assertNotIn(HAM_SIR, await r.text(), "ham gövde tarayıcıya verilmez")
        r = await self.c.get("/api/ortak/onay/99")
        self.assertEqual((r.status, (await r.json())["tamam"]), (404, False))
        r = await self.c.get("/api/ortak/onay/abc")
        self.assertEqual(r.status, 404)

    async def test_kullanim_metni_bellekten_ve_taze(self):
        for _ in range(2):
            r = await self.c.get("/api/ortak/kullanim")
            j = await r.json()
            self.assertEqual((r.status, j["metin"]), (200, "KULLANIM son 7 gün\nGÖREV 3"))
        self.assertEqual(self.ortak.kullanim_sayisi, 1, "beş dakika bellekten")
        await self.c.get("/api/ortak/kullanim?taze=1")
        self.assertEqual(self.ortak.kullanim_sayisi, 2)
        self.assertEqual(self.ortak.cagrilar[-1][:2], ("GET", "/api/v1/konsol/kullanim?yenile=1"), "taze=1 servisin belleğini de atlar")

    async def test_baska_kaynak_ve_masa_okuyamaz(self):
        for yol in OKUMA_UCLARI:
            r = await self.c.get(yol, headers={"Origin": "https://kotu.example"})
            self.assertEqual(r.status, 403, yol)
            self.assertFalse(masa.http_izinli("GET", yol, yol), yol)
        for yol in YAZMA_UCLARI:
            self.assertFalse(masa.http_izinli("POST", yol, yol), yol)
        self.assertEqual(self.ortak.cagrilar, [])

    async def test_servis_yoksa_erisim_yok_ve_401de_belirtec_yenilenir(self):
        self.ortak.ret = (500, {"hata": "x"})
        r = await self.c.get("/api/ortak/onay")
        j = await r.json()
        self.assertEqual((r.status, j["tamam"]), (502, False))
        self.ortak.ret = None
        panel.ORTAK_KOK, gercek = "http://127.0.0.1:9", panel.ORTAK_KOK
        try:
            r = await self.c.get("/api/ortak/yol")
            j = await r.json()
            self.assertEqual((r.status, j["erisim"]), (502, False))
            self.assertIn("ulaşılamadı", j["neden"])
        finally:
            panel.ORTAK_KOK = gercek

        async def eski_token(yenile=False):
            self.token_cagri.append(yenile)
            return TOKEN if yenile else "eskimis-belirtec-0123456789"
        panel.ortak_token = eski_token
        self.token_cagri.clear()
        r = await self.c.get("/api/ortak/oto-onay")
        self.assertEqual((r.status, self.token_cagri), (200, [False, True]))

    # ------------------------------------------------------------------ kapı
    async def test_yazma_uclari_kapisiz_reddedilir(self):
        durumlar = {
            "yerel anahtar taşıyan istek": {"X-Maestro-Yerel": "x"},
            "Origin yok": {"Origin": None},
            "başka kaynak": {"Origin": "https://kotu.example"},
            "çapraz site": {"Sec-Fetch-Site": "cross-site"},
            "özel başlık yok": {"X-Maestro-Posta": None},
            "Cf-Ray yok": {"Cf-Ray": None},
            "belirteç yok": {"Cf-Access-Jwt-Assertion": None},
            "süresi dolmuş": {"Cf-Access-Jwt-Assertion": jwt_uret(exp=1)},
            "başka kişi": {"Cf-Access-Jwt-Assertion": jwt_uret(email="baskasi@ornek.com")},
        }
        for yol, govde in YAZMA_UCLARI.items():
            for ad, baslik in durumlar.items():
                with self.subTest(yol=yol, durum=ad):
                    r = await self.yaz(yol, govde, **baslik)
                    self.assertEqual(r.status, 403)
            r = await self.c.post(yol, json=govde)                       # yerel süreç (Maestro'nun curl'ü), başlıksız
            self.assertEqual(r.status, 403, yol)
        self.assertEqual(self.ortak.cagrilar, [], "kapıdan geçmeyen hiçbir istek servise gitmez")

    async def test_maestronun_oturumu_bu_uclara_dokunamaz(self):
        for yol in list(YAZMA_UCLARI) + list(OKUMA_UCLARI):
            self.assertTrue(panel.HER_ZAMAN_KORUMA.search("curl -s http://127.0.0.1:8081" + yol), yol)

    # ------------------------------------------------------------------ kararlar
    async def test_onay_karari_servise_gider(self):
        r = await self.yaz("/api/ortak/onay/karar", {"id": 1, "karar": "onayla", "surum": 1})
        j = await r.json()
        self.assertEqual((r.status, j["tamam"], j["metin"]), (200, True, "O-1: onayla"))
        self.assertEqual(self.ortak.yazmalar(), [("POST", "/api/v1/konsol/onay/1/karar", {"karar": "onayla", "surum": 1, "kaynak": KAYNAK})])
        self.assertEqual(self.ortak.onaylar[0]["karar_kaynak"], KAYNAK, "kaynak panelin doğruladığı e-postadır; tarayıcı gövdesinden alınmaz")
        r = await self.yaz("/api/ortak/onay/karar", {"id": "O-2", "karar": "revize", "surum": 2, "notu": " üslubu düzelt ", "kaynak": "slack:baskasi"})
        self.assertEqual(r.status, 200)
        self.assertEqual(self.ortak.yazmalar()[-1], ("POST", "/api/v1/konsol/onay/2/karar", {"karar": "revize", "surum": 2, "kaynak": KAYNAK, "notu": "üslubu düzelt"}))
        self.assertFalse([c for c in self.ortak.cagrilar if c[1].endswith(("/onay_karar", "/onay_listele"))], "araç uçları çağrılmaz")

    async def test_uyarili_kartin_ikinci_adimi_zorla_tasir(self):
        # Ortak 0.5.13: yalnız onayla + JSON true bayrak servise gider; metin "true", reddet/revize üzerindeki bayrak düşer
        r = await self.yaz("/api/ortak/onay/karar", {"id": 1, "karar": "onayla", "surum": 1, "zorla": True})
        self.assertEqual(r.status, 200)
        self.assertEqual(self.ortak.yazmalar()[-1], ("POST", "/api/v1/konsol/onay/1/karar", {"karar": "onayla", "surum": 1, "kaynak": KAYNAK, "zorla": True}))
        r = await self.yaz("/api/ortak/onay/karar", {"id": 2, "karar": "reddet", "surum": 1, "zorla": True})
        self.assertNotIn("zorla", self.ortak.yazmalar()[-1][2])
        r = await self.yaz("/api/ortak/onay/karar", {"id": 2, "karar": "onayla", "surum": 1, "zorla": "true"})
        self.assertNotIn("zorla", self.ortak.yazmalar()[-1][2])

    async def test_degisen_istege_karar_islenmez(self):
        r = await self.yaz("/api/ortak/onay/karar", {"id": 2, "karar": "onayla", "surum": 1})      # sayfa sürüm 1'i gördü, servis 2'de
        j = await r.json()
        self.assertEqual((r.status, j["tamam"], j["degisti"]), (409, False, True))
        self.assertIn("değişti", j["neden"])
        self.ortak.onaylar[0]["durum"] = "onaylandi"                                             # Slack'ten karar verilmiş
        r = await self.yaz("/api/ortak/onay/karar", {"id": 1, "karar": "reddet", "surum": 1})
        j = await r.json()
        self.assertEqual((r.status, j["degisti"]), (409, True))
        self.assertEqual([o["durum"] for o in self.ortak.onaylar], ["onaylandi", "bekliyor"], "sürümü servis denetler: hiçbir karar işlenmedi")
        self.assertTrue(all(c[2]["surum"] == 1 for c in self.ortak.yazmalar()), "sayfanın gördüğü sürüm servise aynen gider")

    async def test_gecersiz_karar_istekleri(self):
        for govde in ({"id": 1, "karar": "gonder", "surum": 1}, {"id": 0, "karar": "onayla", "surum": 1}, {"id": 1, "karar": "onayla"},
                      {"id": 1, "karar": "onayla", "surum": True}, {"id": 1, "karar": "revize", "surum": 1}, {"id": "1;x", "karar": "onayla", "surum": 1},
                      {"id": True, "karar": "onayla", "surum": 1}):
            r = await self.yaz("/api/ortak/onay/karar", govde)
            self.assertEqual(r.status, 400, govde)
        for yol, govde in (("/api/ortak/oto-onay/kapat", {"id": "x"}), ("/api/ortak/oto-onay/ac", {}), ("/api/ortak/oto-onay/bitis", {"id": 3, "bitis": "yarın"}),
                           ("/api/ortak/oto-onay/bitis", {"id": 3, "bitis": 20270101}), ("/api/ortak/yol/karar", {"id": 7, "karar": "onayla", "surum": "2"}),
                           ("/api/ortak/yol/karar", {"id": 7, "karar": "oto"}),
                           ("/api/ortak/yol/karar", {"id": 7, "karar": "revize"}), ("/api/ortak/yol/emekli", {})):
            r = await self.yaz(yol, govde)
            self.assertEqual(r.status, 400, (yol, govde))
        for yol in ("/api/ortak/yol/sil", "/api/ortak/oto-onay/sil"):
            r = await self.yaz(yol, {"id": 7})
            self.assertEqual(r.status, 404, yol)
        self.assertEqual(self.ortak.cagrilar, [])

    async def test_oto_onay_ve_yol_islemleri_konsol_uclarina_gider(self):
        r = await self.yaz("/api/ortak/oto-onay/kapat", {"id": 3})
        self.assertEqual((r.status, (await r.json())["tamam"]), (200, True))
        r = await self.yaz("/api/ortak/oto-onay/ac", {"id": 2})
        j = await r.json()
        self.assertEqual((r.status, j["tamam"], j["veri"]["etkin"]), (200, True, True))
        r = await self.yaz("/api/ortak/oto-onay/bitis", {"id": 3, "bitis": "2027-01-31"})
        self.assertEqual((r.status, (await r.json())["veri"]["bitis"]), (200, "2027-01-31"))
        r = await self.yaz("/api/ortak/oto-onay/bitis", {"id": 3, "bitis": None})
        self.assertEqual(r.status, 200)
        r = await self.yaz("/api/ortak/yol/karar", {"id": 7, "karar": "reddet", "surum": 2})
        j = await r.json()
        self.assertEqual((r.status, j["metin"]), (200, "O-2: reddet"))
        r = await self.yaz("/api/ortak/yol/emekli", {"id": 8, "notu": "eskidi"})
        self.assertEqual(r.status, 200)
        self.assertEqual(self.ortak.yazmalar(), [
            ("POST", "/api/v1/konsol/oto-onay/3/kapat", None),
            ("POST", "/api/v1/konsol/oto-onay/2/ac", {"kaynak": KAYNAK}),
            ("POST", "/api/v1/konsol/oto-onay/3/bitis", {"kaynak": KAYNAK, "bitis": "2027-01-31"}),
            ("POST", "/api/v1/konsol/oto-onay/3/bitis", {"kaynak": KAYNAK, "bitis": None}),
            ("POST", "/api/v1/konsol/yol/7/karar", {"kaynak": KAYNAK, "karar": "reddet", "surum": 2}),
            ("POST", "/api/v1/konsol/yol/8/emekli", {"kaynak": KAYNAK, "notu": "eskidi"})])
        r = await self.yaz("/api/ortak/yol/karar", {"id": 7, "karar": "onayla", "surum": 2})      # az önce reddedildi
        self.assertEqual((r.status, (await r.json())["degisti"]), (409, True))

    async def test_servisin_reddi_nedeniyle_doner(self):
        self.ortak.ret = (403, {"tamam": False, "kod": 7, "metin": "hata: bu uç yalnız sahibine açık"})
        r = await self.yaz("/api/ortak/onay/karar", {"id": 1, "karar": "onayla", "surum": 1})
        j = await r.json()
        self.assertEqual((r.status, j["tamam"]), (502, False))
        self.assertIn("yalnız sahibine açık", j["neden"])
        self.assertNotIn("degisti", j)
        self.ortak.ret = (409, {"tamam": False, "kod": 6, "metin": "hata: O-1 için karar zaten verilmiş"})
        r = await self.yaz("/api/ortak/onay/karar", {"id": 1, "karar": "onayla", "surum": 1})
        j = await r.json()
        self.assertEqual((r.status, j["tamam"], j["degisti"]), (409, False, True))
        self.assertIn("zaten verilmiş", j["neden"])

    # ------------------------------------------------------------------ Engine olay çekimi → /saglik (maestro-kanarya "ortak")

    async def test_saglik_engine_olay_alani(self):
        """/saglik engine_olay {son_basari (epoch), son_hata (kısa, belirteçsiz), imlec}: gerçek engine_olay_bir sahte Ortak'a gider. Hata son
        başarıyı silmez, düzelince hata temizlenir; alan ok / neden'i değiştirmez (bekçi Ortak kesintisinde paneli yeniden başlatmasın)."""
        eski = dict(panel.ENGINE_OLAY)
        self.addCleanup(lambda: (panel.ENGINE_OLAY.clear(), panel.ENGINE_OLAY.update(eski)))
        panel.ENGINE_OLAY.update(son=None, yok=False, hata=0, son_basari=None, son_basari_m=None, son_hata=None)
        d = tempfile.mkdtemp(prefix="olay-")
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        imlec = os.path.join(d, "imlec.json")

        async def saglik():
            r = await self.c.get("/saglik")
            metin = await r.text()
            self.assertIn(r.status, (200, 503))
            self.assertNotIn(TOKEN, metin)
            return r.status, json.loads(metin)["engine_olay"]

        durum0, e = await saglik()
        self.assertEqual(e, {"son_basari": None, "son_hata": None, "imlec": None, "yas_sn": None}, "panel açıldı, henüz çekim yok")
        t0 = int(time.time())
        self.assertEqual(await panel.engine_olay_bir(yol=imlec), "baslangic")
        self.assertIn(("GET", "/api/v1/konsol/olaylar?son=0&limit=50", None), self.ortak.cagrilar)
        _, e = await saglik()
        self.assertTrue(t0 <= e["son_basari"] <= time.time(), e)
        self.assertEqual((e["son_hata"], e["imlec"]), (None, 1041))
        self.assertTrue(isinstance(e["yas_sn"], int) and 0 <= e["yas_sn"] < 5, e)
        basari = e["son_basari"]

        self.ortak.ret = (500, {"tamam": False, "kod": 1, "metin": "hata: veritabanı işlemi tamamlanamadı (OperationalError)"})
        self.assertEqual(await panel.engine_olay_bir(yol=imlec), "hata")
        durum, e = await saglik()
        self.assertEqual(dict(e, yas_sn=None), {"son_basari": basari, "son_hata": "veritabanı işlemi tamamlanamadı (OperationalError)",
                                                "imlec": 1041, "yas_sn": None})
        self.assertEqual(durum, durum0, "Ortak hatası /saglik durumunu değiştirmez")
        self.ortak.ret = (401, {"tamam": False, "kod": 7, "metin": "hata: kimlik doğrulanamadı"})
        self.assertEqual(await panel.engine_olay_bir(yol=imlec), "hata")
        _, e = await saglik()                                    # belirteç yanıtta yok (saglik() denetler)
        self.assertEqual(e["son_hata"], "Ortak servis kimliği reddetti (belirteç geçersiz)")
        self.ortak.ret = (500, {"tamam": False, "kod": 1, "metin": "hata: " + "ç" * 300})
        self.assertEqual(await panel.engine_olay_bir(yol=imlec), "hata")
        _, e = await saglik()
        self.assertEqual(e["son_hata"], "ç" * 120, "son_hata 120 karaktere kırpılır")

        # 404 (olaylar ucu olmayan eski Ortak): son_hata yazılır, son başarı ve monotonik yaş İLERLEMEZ. Yalnız monotonik damga geri alınır,
        # son_basari (duvar saati) taze kalır: yaşı duvar saatinden hesaplayan bir panel ~0 verir ve bu sınamayı geçemez.
        panel.ENGINE_OLAY["son_basari_m"] = time.monotonic() - 100
        taze = panel.ENGINE_OLAY["son_basari"]
        self.assertLess(time.time() - taze, 5)
        self.ortak.ret = (404, {"tamam": False, "kod": 4, "metin": "hata: bilinmeyen konsol ucu: olaylar"})
        self.assertEqual(await panel.engine_olay_bir(yol=imlec), "yok")
        _, e = await saglik()
        self.assertEqual(panel.ENGINE_OLAY["son_basari"], taze, "404 son başarıyı ilerletmez")
        self.assertEqual((e["son_basari"], e["son_hata"]), (int(taze), "bilinmeyen konsol ucu: olaylar"))
        self.assertTrue(100 <= e["yas_sn"] < 105, e)
        self.assertTrue(panel.ENGINE_OLAY["yok"])

        self.ortak.ret = None
        self.assertEqual(await panel.engine_olay_bir(yol=imlec), "tamam:0")
        _, e = await saglik()
        self.assertEqual((e["son_hata"], e["imlec"]), (None, 1041))
        self.assertGreater(panel.ENGINE_OLAY["son_basari"], taze, "düzelince son başarı ilerler")
        self.assertLess(e["yas_sn"], 5, "düzelince monotonik yaş sıfırlanır")
        self.assertFalse(panel.ENGINE_OLAY["yok"])

        async def patla(*a, **k):                                 # beklenmeyen hata: döngü yalnız türünü yazar (ileti ayrıntı / gizli taşıyabilir)
            raise ValueError("gizli ayrıntı")
        eski_bir, eski_ara = panel.engine_olay_bir, panel.ENGINE_OLAY_ARA
        panel.engine_olay_bir, panel.ENGINE_OLAY_ARA = patla, 0.01
        self.addCleanup(setattr, panel, "engine_olay_bir", eski_bir)
        self.addCleanup(setattr, panel, "ENGINE_OLAY_ARA", eski_ara)
        g = asyncio.get_running_loop().create_task(panel.engine_olay_dongusu())
        await asyncio.sleep(0.05)
        self.assertFalse(g.done(), "döngü hatada durmaz")
        g.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await g
        _, e = await saglik()
        self.assertEqual(e["son_hata"], "ValueError")

    async def test_maestro_devir_olayi_yalniz_konsol_satiri(self):
        """Ortak 0.5.17 (gorev_devret kime=maestro) → tur="maestro_devir": gerçek engine_olay_bir → engine_olay_bildir yolu. Konsolda tek sistem
        satırı, acil değil (kanal kuralı öteki acil olmayanlarla aynı); model turu ve kart açılmaz; ajanın yazdığı metin satıra girmez."""
        self.assertEqual(panel.ENGINE_OLAY_TURLER["maestro_devir"], ("Maestro'ya devretti", False, "↪️"))
        ayirt = "KIRMIZI-ZURAFA-7731"                         # ajanın metni: konsola, sese, telefona taşınmamalı

        def olay(no, **alan):
            return dict({"id": no, "tur": "maestro_devir", "gorev_id": "g-%d" % no, "tanitici": "UBD-%d" % no, "durum_surum": 3, "ajan": "gokhan",
                         "gorunen": "Gökhan Demir", "baslik": "Fatura eşleme", "metin": "%s: müşteri kaydını sen aç" % ayirt,
                         "zaman": "2026-12-12T09:00:00+03:00"}, **alan)
        self.ortak.olaylar = [olay(1042, baslik="Fatura\n  eşleme \t kontrolü"),        # satır sonu / fazla boşluk tek boşluğa iner
                              olay(1043, gorunen=None),                                  # görünen ad yok → ajan
                              olay(1044, gorunen="", ajan=None),                         # ikisi de yok → "Ekip"
                              olay(1045, tanitici="g-1045")]                             # tanıtıcı UBD-n kalıbında değil → parantez yok
        self.ortak.olay_son = 1045
        yayin, kanallar, sesler, telefonlar, turlar = [], [], [], [], []

        async def yayinla(o, kaydet=True, **k):
            yayin.append(o)

        async def kanal_karar(acil=False, liste=None, kaynak="bildirim"):
            kanallar.append((acil, kaynak))
            return "yerel", "sınama"

        async def ses(metin, **k):
            sesler.append(metin)
            return 1

        async def bildir(*a, **k):
            telefonlar.append(a)
            return 1
        for nesne, ad, deger in ((panel.OTURUM, "yayinla", yayinla), (panel.OTURUM, "sira_ekle", turlar.append),
                                 (panel, "bildirim_kanali_karar", kanal_karar), (panel, "ses_soyle", ses), (panel, "bildir", bildir)):
            y = mock.patch.object(nesne, ad, deger)
            y.start()
            self.addCleanup(y.stop)
        panel.ENGINE_OLAY.update(son=1041, yok=False, hata=0)
        self.addCleanup(panel.ENGINE_OLAY.update, son=None, yok=False, hata=0)
        d = tempfile.mkdtemp(prefix="olay-")
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        y = mock.patch.object(panel, "DEVIR_DOSYA", os.path.join(d, "devir.json"))   # Ortak 0.5.20: devir kaydı geçici dosyaya
        y.start()
        self.addCleanup(y.stop)

        self.assertEqual(await panel.engine_olay_bir(yol=os.path.join(d, "imlec.json")), "tamam:4", "dört olay da hatasız bildirildi")
        kart = lambda n, ad, baslik: {"gorev": "UBD-%d" % n, "gorev_url": "https://engine.ornek.com/UBD/issues/UBD-%d" % n, "ad": ad,  # noqa: E731
                                      "baslik": baslik, "durum": "kapali"}
        alan = lambda n, ajan="gokhan": dict({"engine": "maestro_devir", "gorev": "UBD-%d" % n, "gorev_url": "https://engine.ornek.com/UBD/issues/UBD-%d" % n},  # noqa: E731
                                             **({"ajan": ajan} if ajan else {}))
        self.assertEqual(yayin, [dict({"t": "sistem_mesaj", "metin": m}, **a, **({"devir": k} if k else {})) for m, a, k in (
            ("↪️ Engine · Gökhan Maestro'ya devretti: Fatura eşleme kontrolü (UBD-1042)", alan(1042), kart(1042, "Gökhan", "Fatura eşleme kontrolü")),
            ("↪️ Engine · gokhan Maestro'ya devretti: Fatura eşleme (UBD-1043)", alan(1043), kart(1043, "gokhan", "Fatura eşleme")),
            ("↪️ Engine · Ekip Maestro'ya devretti: Fatura eşleme (UBD-1044)", alan(1044, None), kart(1044, "Ekip", "Fatura eşleme")),
            ("↪️ Engine · Gökhan Maestro'ya devretti: Fatura eşleme", {"engine": "maestro_devir", "ajan": "gokhan"}, None))],
            "yalnız sistem_mesaj (onay kartı yok); bağlantı alanları panelin; geçerli tanıtıcıda sohbet devir kartı (özellik kapalı: durum 'kapali')")
        self.assertEqual(sorted(panel.devir_oku()["kayitlar"]), ["UBD-1042", "UBD-1043", "UBD-1044"], "devirler kaydedildi (özellik kapalıyken de)")
        self.assertEqual(turlar, [], "model turu açılmaz")
        self.assertEqual(kanallar, [(False, "engine:maestro_devir")] * 4, "acil değil")
        self.assertEqual(sesler[0], "Gökhan Maestro'ya devretti: Fatura eşleme kontrolü")
        self.assertEqual(telefonlar, [])
        self.assertNotIn(ayirt, json.dumps([yayin, sesler], ensure_ascii=False), "ajanın metni satıra / sese girmez")
        self.assertEqual(panel.ENGINE_OLAY["son"], 1045)
        self.assertFalse(panel.engine_olay_metni(olay(1, metin="x"))[2])


if __name__ == "__main__":
    if sys.platform == "win32":             # aiodns Windows'ta SelectorEventLoop ister (öbür panel sınamalarıyla aynı)
        import asyncio
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    unittest.main()
