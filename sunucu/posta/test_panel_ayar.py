# -*- coding: utf-8 -*-
"""Panelin ayar katmanı (sunucu/pi/panel/panel.py + lib/ayar.py) ve Ayarlar → Kurulum uçları (/api/ortak/ayar*): sahte bir Ortak ile.
Kilitlenenler: yalnız sahibinin oturumu okur ve yazar; `cihaz` ve `gizli` ayar konsoldan değişmez; gizli değer yanıta, günlüğe ve WebSocket
yayınına çıkmaz; Ortak kapalıyken ya da eskiyken son kopyayla sürülür; açılış ve ayar okuması ağ ve dosya beklemez.

Çalıştırma:  python -m unittest test_panel_ayar -v   (sunucu/posta içinde)
"""
import asyncio
import builtins
import json
import logging
import os
import shutil
import sys
import tempfile
import time
import unittest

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

ayar = panel.ayar
TOKEN = "ortak-sinama-belirteci-0123456789abcdef"
GIZLI = "gizli-deger-0123456789-WXYZ"
SLACK = "U0ORNEK01"
ORTAK_TOKEN_OKU = panel.ortak_token            # gerçek işlev (kurulum sahtesini koyar)
OKUMA = ("/api/ortak/ayar?kapsam=maestro", "/api/ortak/ayar?kapsam=ortak", "/api/ortak/ayar/maestro/gecmis?ad=MAESTRO_HITAP", "/api/ortak/ayar/ortak/gecmis?ad=ZINCIR_KOSU")
YAZMA = ("/api/ortak/ayar/maestro", "/api/ortak/ayar/ortak", "/api/ortak/ayar/maestro/sina", "/api/ortak/ayar/ortak/sina")


class SahteOrtak:
    """Ortak 0.5.33 konsol/ayar uçlarının taklidi (biçimler ortak/ayar.py ile aynı)."""

    def __init__(self):
        self.surum, self.degerler, self.cagrilar = 7, {"MAESTRO_HITAP": "Deniz Bey"}, []
        self.ret = None                        # (durum, gövde): her isteğe bu yanıt
        self.sina = {"tamam": True, "metin": "S3 kimliği çalışıyor", "ms": 12, "adimlar": [{"ad": "yazma", "tamam": True, "not": "ok"}]}

    def uygulama(self):
        def yanit(j, kod=200, **b):
            return web.json_response(j, status=kod, headers=b)

        @web.middleware
        async def kapi(req, handler):
            govde = await req.json() if req.can_read_body else None
            self.cagrilar.append((req.method, req.path_qs, govde, req.headers.get("If-None-Match")))
            if req.headers.get("Authorization") != "Bearer " + TOKEN:
                return yanit({"tamam": False, "metin": "hata: kimlik"}, 401)
            if self.ret:
                return yanit(self.ret[1], self.ret[0])
            req["g"] = govde or {}
            return await handler(req)

        async def liste(req):
            if req.query.get("kapsam") == "maestro":
                etag = '"maestro-%d"' % self.surum
                if req.headers.get("If-None-Match") == etag:
                    return web.Response(status=304, headers={"ETag": etag})
                return yanit({"tamam": True, "kapsam": "maestro", "surum": self.surum, "ayarlar": [
                    {"anahtar": a, "deger": d, "degistiren": "konsol:sahip@ornek.com", "degisti": "2026-12-24T10:00:00+01:00"} for a, d in self.degerler.items()]},
                    **({"ETag": etag} if self.surum else {}))
            return yanit({"tamam": True, "kapsam": "ortak", "surum": 3, "uyari": "S3 kimliği dağıtımdakinden farklı.", "sabit": [{"gerekce": "güven sınırı", "adlar": ["ONAY_KAPISI"]}], "ayarlar": [
                {"anahtar": "ZINCIR_KOSU", "grup": "zincir", "tur": "sayi", "alt": 1, "ust": 200, "gizli": False, "kume": None, "deger": "6", "kaynak": "konsol", "ortam": "5", "varsayilan": "4"},
                {"anahtar": "ARTEFAKT_S3_SECRET_KEY", "grup": "s3", "tur": "gizli", "gizli": True, "kume": "s3", "deger": GIZLI, "ortam": GIZLI, "kaynak": "ortam", "varsayilan": GIZLI}]})

        async def yaz(req):
            g = req["g"]
            if req.match_info["kapsam"] == "maestro":
                if g["surum"] != self.surum:
                    return yanit({"tamam": False, "kod": 6, "metin": "hata: ayarlar bu arada değişti (güncel sürüm %d); listeyi yenileyip yeniden dene" % self.surum}, 409)
                self.surum += 1
                for a, d in g["degerler"].items():
                    self.degerler.pop(a, None) if d is None else self.degerler.__setitem__(a, d)
            elif "YOK" in g["degerler"]:
                return yanit({"tamam": False, "kod": 4, "metin": "hata: bilinmeyen ayar: YOK"}, 404)
            elif g["degerler"].get("ARTEFAKT_S3_SECRET_KEY") == GIZLI:
                return yanit({"tamam": False, "kod": 2, "metin": "hata: %s reddedildi. DEĞİŞTİRİLMEDİ" % GIZLI}, 400)
            return yanit({"tamam": True, "surum": self.surum, "degisen": list(g["degerler"]), "yeniden_baslat": [], "metin": "1 ayar değişti", "infisical": "Dağıtım kasasına da yazılmalı."})

        async def sina(req):
            return yanit(self.sina)

        async def gecmis(req):
            if "SECRET" in req.query["ad"]:
                return yanit({"tamam": True, "kayitlar": [{"zaman": "2026-12-24T10:00:00+01:00", "eylem": "degistir", "eski": GIZLI, "yeni": GIZLI, "eski_son4": "aaaa", "yeni_son4": "bbbb", "kaynak": "konsol", "neden": ""}]})
            return yanit({"tamam": True, "kayitlar": [{"zaman": "2026-12-24T10:00:00+01:00", "anahtar": req.query["ad"], "surum": 7, "eylem": "degistir", "eski": "5", "yeni": "6", "kaynak": "konsol", "neden": "x"}]})
        u = web.Application(middlewares=[kapi])
        u.router.add_get("/memory/api/v1/konsol/ayar", liste)
        u.router.add_post("/memory/api/v1/konsol/ayar/{kapsam}", yaz)
        u.router.add_post("/memory/api/v1/konsol/ayar/{kapsam}/sina", sina)
        u.router.add_get("/memory/api/v1/konsol/ayar/{kapsam}/gecmis", gecmis)
        return u


class Satirlar(logging.Handler):
    def __init__(self):
        super().__init__(logging.DEBUG)
        self.l = []

    def emit(self, k):
        self.l.append(k.getMessage())


class SahteWs:
    masa, gorunur = None, True

    def __init__(self):
        self.gelen = []

    async def send_str(self, s):
        self.gelen.append(json.loads(s))


class AyarTemel(unittest.IsolatedAsyncioTestCase):
    KUMELER = "ortak"

    def yama(self, nesne, ad, deger):
        self.addCleanup(setattr, nesne, ad, getattr(nesne, ad))
        setattr(nesne, ad, deger)

    async def asyncSetUp(self):
        d = tempfile.mkdtemp(prefix="panel-ayar-")
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        self.addCleanup(panel.ayar_uygula)
        self.addCleanup(ayar.yenile, True)
        self.ops, self.kopya = os.path.join(d, "ops.env"), os.path.join(d, "ayar", "ayar.json")
        self.yama(ayar, "OPS", self.ops)
        self.yama(ayar, "KOPYA", self.kopya)
        self.ortak = SahteOrtak()
        self.s = TestServer(self.ortak.uygulama())
        await self.s.start_server()
        self.addAsyncCleanup(self.s.close)
        self.kok = str(self.s.make_url("/memory")).replace("localhost", "127.0.0.1").rstrip("/")
        self.ops_yaz()
        for ad, v in (("ORTAK_KOK", self.kok), ("ORTAK", {"token": "", "zaman": 0.0, "kullanim": None, "kullanim_zaman": 0.0}), ("AYAR_KILIT", asyncio.Lock()),
                      ("AYAR_DB", {"an": None, "hata": "", "ozet": None, "bozuk": False, "genel": None}), ("AYAR_ACILIS", dict(panel.AYAR_ACILIS))):
            self.yama(panel, ad, v)
        ayar.yenile(True)
        panel.ayar_uygula()
        anahtarlar = cf_erisim.anahtarlar_coz(jwks())

        async def cf_anahtarlar(takim, yenile=False):
            return anahtarlar

        async def ortak_token(yenile=False):
            return TOKEN
        self.yama(panel, "cf_anahtarlar", cf_anahtarlar)
        self.yama(panel, "ortak_token", ortak_token)
        self.satirlar = Satirlar()
        self.yama(panel.GUNLUK, "level", logging.DEBUG)
        panel.GUNLUK.setLevel(logging.DEBUG)
        panel.GUNLUK.addHandler(self.satirlar)
        self.addCleanup(panel.GUNLUK.removeHandler, self.satirlar)
        panel.OTURUM.http = aiohttp.ClientSession()
        self.addAsyncCleanup(panel.OTURUM.http.close)
        uyg = panel.uygulama()
        uyg.on_startup.clear()
        uyg.on_cleanup.clear()
        uyg.on_shutdown.clear()
        self.c = TestClient(TestServer(uyg))
        await self.c.start_server()
        self.addAsyncCleanup(self.c.close)
        self.kaynak = "http://%s:%d" % (self.c.host, self.c.port)

    def ops_yaz(self, **ek):
        d = {"MAESTRO_CF_TAKIM": TAKIM, "MAESTRO_CF_AUD": AUD, "MAESTRO_SAHIP_EPOSTA": "sahip@ornek.com", "MAESTRO_GIRIS_DENETIM": "uyar", "MAESTRO_KUMELER": self.KUMELER,
             "ORTAK_URL": self.kok, "SLACK_SAHIP": SLACK, "ELEVENLABS_API_KEY": GIZLI, "MAESTRO_ANA_PC": "Ofis PC"}
        with open(self.ops, "w", encoding="utf-8") as f:
            f.writelines("%s=%s\n" % x for x in {**d, **ek}.items() if x[1] is not None)

    def basliklar(self, yazma=False, **degisen):
        h = {"Cf-Ray": "8e1f2a3b4c5d6e7f-IST", "Cf-Connecting-Ip": "203.0.113.9", "Sec-Fetch-Site": "same-origin", "Cf-Access-Jwt-Assertion": jwt_uret(email="sahip@ornek.com")}
        if yazma:
            h.update({"Origin": self.kaynak, "X-Maestro-Posta": "1"})
        h.update(degisen)
        return {k: v for k, v in h.items() if v is not None}

    async def al(self, yol, **b):
        r = await self.c.get(yol, headers=self.basliklar(**b))
        return r.status, await r.json()

    async def yaz(self, yol, govde, **b):
        r = await self.c.post(yol, json=govde, headers=self.basliklar(True, **b))
        return r.status, await r.json()

    def satir(self, j, ad):
        return next(a for a in j["ayarlar"] if a["anahtar"] == ad)


class Kapilar(AyarTemel):
    async def test_yalniz_sahibinin_oturumu(self):
        baska = jwt_uret(email="baskasi@ornek.com")
        for ad, b in (("tünelsiz", {"Cf-Ray": None}), ("belirteçsiz", {"Cf-Access-Jwt-Assertion": None}), ("başka kişi", {"Cf-Access-Jwt-Assertion": baska}),
                      ("başka site", {"Sec-Fetch-Site": "cross-site"}), ("başka kaynak", {"Origin": "https://kotu.example.com"}), ("yerel anahtar", {"X-Maestro-Yerel": "x"})):
            for yol in OKUMA:
                kod, j = await self.al(yol, **b)
                self.assertEqual((kod, j.get("tamam", False)), (403, False), (ad, yol))
            for yol in YAZMA:
                kod, j = await self.yaz(yol, {"degerler": {"MAESTRO_HITAP": "X"}, "surum": 7}, **b)
                self.assertEqual((kod, j.get("tamam", False)), (403, False), (ad, yol))
        for yol in YAZMA:
            self.assertEqual((await self.yaz(yol, {"degerler": {"MAESTRO_HITAP": "X"}, "surum": 7}, **{"X-Maestro-Posta": None}))[0], 403, yol)
        self.assertEqual(self.ortak.cagrilar, [], "reddedilen istek Ortak'a gitmez")

    def test_maestronun_oturumu_ve_masa_dokunamaz(self):
        for yol in OKUMA + YAZMA:
            self.assertTrue(panel.HER_ZAMAN_KORUMA.search("curl -s http://127.0.0.1:8081" + yol), yol)
            for y in ("GET", "POST"):
                self.assertFalse(masa.http_izinli(y, yol.split("?")[0], yol.split("?")[0]), yol)

    async def test_yabanci_host_reddedilir(self):
        """Temiz kurulum: konsol adresi ve giriş ayarı yok; yalnız bu cihazın adı geçer."""
        for ek in ({}, {"MAESTRO_KONSOL_ADRES": "maestro.ornek.com"}):
            self.ops_yaz(MAESTRO_GIRIS_DENETIM=None, **ek)
            ayar.yenile(True)
            for host, kod in (("maestro.example.com", 403), ("127.0.0.1:8081", 200), ("localhost:8081", 200)):
                self.assertEqual((await self.c.get("/", headers={"Host": host})).status, kod, (host, ek))

    async def test_sayfa_modulu_sunulur(self):
        r = await self.c.get("/kurulum.js")
        self.assertEqual((r.status, r.content_type), (200, "text/javascript"))
        self.assertIn("kurulum.js", panel.STATIK_GRUPLARI["konsol"])


class Maestro(AyarTemel):
    async def test_liste_sema_deger_kaynak(self):
        kod, j = await self.al(OKUMA[0])
        self.assertEqual((kod, j["tamam"], j["kapsam"], j["surum"], j["erisim"], j["kurulu"]), (200, True, "maestro", 7, True, True))
        self.assertEqual({a["anahtar"] for a in j["ayarlar"]}, set(ayar.sema()["ayarlar"]))
        h = self.satir(j, "MAESTRO_HITAP")
        self.assertEqual((h["deger"], h["kaynak"], h["varsayilan"], h["degistiren"], h["sinif"]), ("Deniz Bey", "konsol", "Efendim", "konsol:sahip@ornek.com", "olagan"))
        self.assertEqual((self.satir(j, "MAESTRO_ANA_PC")["deger"], self.satir(j, "MAESTRO_ANA_PC")["kaynak"]), ("Ofis PC", "ops"))
        self.assertEqual(panel.HITAP, "Deniz Bey", "yeni sürüm listeyle birlikte çekildi ve uygulandı")
        kume = {k["id"]: k for k in j["kumeler"]}
        self.assertEqual((kume["ortak"]["acik"], kume["slack"]["acik"], bool(kume["slack"]["neden"])), (True, False, True))
        self.assertIsInstance(j["gruplar"], dict)

    async def test_gizli_deger_ve_kimlik_gorunmez(self):
        ws = SahteWs()
        panel.OTURUM.baglantilar.add(ws)
        self.addCleanup(panel.OTURUM.baglantilar.discard, ws)
        kod, j = await self.al(OKUMA[0])
        self.assertEqual(self.satir(j, "ELEVENLABS_API_KEY")["deger"], {"var": True, "son4": None})
        self.assertEqual(self.satir(j, "SLACK_SAHIP")["deger"], {"var": True, "son4": SLACK[-4:]})
        self.assertEqual(self.satir(j, "MAESTRO_CF_AUD")["deger"]["son4"], AUD[-4:])
        _, o = await self.al(OKUMA[1])
        self.assertEqual(self.satir(o, "ARTEFAKT_S3_SECRET_KEY")["deger"], {"var": True, "son4": None}, "servis yanlışlıkla değer yollasa da")
        self.assertNotIn("ortam", self.satir(o, "ARTEFAKT_S3_SECRET_KEY"))
        g = [(await self.al("/api/ortak/ayar/ortak/gecmis?ad=ARTEFAKT_S3_SECRET_KEY"))[1], (await self.al("/api/ortak/ayar/maestro/gecmis?ad=ELEVENLABS_API_KEY"))[1]]
        self.assertEqual(g[1]["kayitlar"], [])
        y = await self.yaz(YAZMA[1], {"degerler": {"ARTEFAKT_S3_SECRET_KEY": GIZLI}, "surum": 3})
        self.assertEqual((y[0], y[1]["neden"]), (400, "… reddedildi. DEĞİŞTİRİLMEDİ"))
        self.ortak.sina = {"tamam": False, "metin": GIZLI + " olmadı", "adimlar": [{"ad": "yazma", "tamam": False, "not": "HTTP 403 " + GIZLI}]}
        si = await self.yaz(YAZMA[3], {"degerler": {"ARTEFAKT_S3_SECRET_KEY": GIZLI}})
        self.assertEqual((si[0], si[1]["tamam"], si[1]["adimlar"]), (200, False, [{"ad": "yazma", "tamam": False, "not": "HTTP 403 …"}]))
        for dolgu in (395, 495):                                     # kısaltma (400, 500) sırrın ortasına denk gelir
            self.ortak.ret = (400, {"tamam": False, "metin": "hata: " + "x" * dolgu + GIZLI})
            k = await self.yaz(YAZMA[1], {"degerler": {"ARTEFAKT_S3_SECRET_KEY": GIZLI}, "surum": 3})
            self.assertEqual((k[0], k[1]["neden"]), (400, ("x" * dolgu + "…")[:400]))
        self.ortak.ret = None
        self.ops_yaz(ELEVENLABS_API_KEY=GIZLI + "2", SLACK_SAHIP="U0ORNEK02", MAESTRO_ANA_PC="Ana PC")
        await panel.ayar_tazele()
        saglik = await (await self.c.get("/saglik")).json()
        hepsi = json.dumps([j, o, g, y, si, saglik, ws.gelen], ensure_ascii=False) + "\n".join(self.satirlar.l)
        for sir in (GIZLI, SLACK, "U0ORNEK02", AUD):
            self.assertNotIn(sir, hepsi)
        self.assertIn("ayar değişti: ELEVENLABS_API_KEY, MAESTRO_ANA_PC, SLACK_SAHIP", self.satirlar.l)
        self.assertEqual([m["genel"]["ana_pc"] for m in ws.gelen if m["t"] == "genel"], ["Ofis PC", "Ana PC"], "genel ayar değişince sayfalara gider")

    async def test_kaydet_hemen_gecerli(self):
        await self.al(OKUMA[0])
        kod, j = await self.yaz(YAZMA[0], {"degerler": {"MAESTRO_HITAP": "  Ada Hanım ", "MAESTRO_MODEL": "opus"}, "surum": 7, "neden": "deneme"})
        self.assertEqual((kod, j["tamam"], j["surum"], sorted(j["degisen"]), j["yeniden_baslat"]), (200, True, 8, ["MAESTRO_HITAP", "MAESTRO_MODEL"], ["MAESTRO_MODEL"]))
        govde = next(c[2] for c in self.ortak.cagrilar if c[0] == "POST")
        self.assertEqual((govde["kaynak"], govde["neden"], govde["degerler"]["MAESTRO_HITAP"]), ("konsol:sahip@ornek.com", "deneme", "Ada Hanım"))
        self.assertEqual((panel.HITAP, panel.ayar_al("MAESTRO_HITAP")), ("Ada Hanım", "Ada Hanım"))
        self.assertIn("MAESTRO_MODEL", panel.ayar_sagligi()["bekleyen_yeniden"])
        kod, j = await self.yaz(YAZMA[0], {"degerler": {"MAESTRO_HITAP": None}, "surum": 8})
        self.assertEqual((kod, panel.HITAP), (200, "Efendim"), "null: varsayılana döner")

    async def test_ret_kodlari(self):
        for degerler, beklenen in (({"MAESTRO_CF_AUD": "x"}, 403), ({"MAESTRO_GIRIS_DENETIM": "uyar"}, 403), ({"ELEVENLABS_API_KEY": GIZLI}, 403), ({"MAESTRO_YOK_BOYLE": "1"}, 404),
                                   ({"MAESTRO_SAAT_DILIMI": "Yok/Boyle"}, 400), ({"MAESTRO_ENGINE_ADRES": "ftp://x"}, 400), ({"MAESTRO_HITAP": 5}, 400), ({"MAESTRO_HITAP": "x" * 9000}, 400),
                                   ({}, 400), ("x", 400), ({"MAESTRO_HITAP": "Ada", "SLACK_SAHIP": SLACK}, 403)):
            kod, j = await self.yaz(YAZMA[0], {"degerler": degerler, "surum": 7})
            self.assertEqual((kod, j["tamam"], bool(j["neden"])), (beklenen, False, True), degerler)
            self.assertNotIn(GIZLI, j["neden"])
        for surum in (None, "7", True, -1):
            self.assertEqual((await self.yaz(YAZMA[0], {"degerler": {"MAESTRO_HITAP": "Ada"}, "surum": surum}))[0], 400, surum)
        self.assertEqual(self.ortak.cagrilar, [], "geçersiz istek Ortak'a gitmez")
        kod, j = await self.yaz(YAZMA[0], {"degerler": {"MAESTRO_HITAP": "Ada"}, "surum": 6})
        self.assertEqual((kod, j["kod"]), (409, "cakisma"))
        self.assertIn("güncel sürüm 7", j["neden"])

    async def test_adres_sinamasi(self):
        istenen = []

        class Yanit:
            async def __aenter__(self):
                return self

            async def __aexit__(self, *a):
                return False

        def head(url, **k):
            istenen.append((url, k["allow_redirects"], k["timeout"].total))
            if "yok" in url:
                raise aiohttp.ClientConnectionError("ayrıntı")
            return Yanit()
        self.yama(panel.OTURUM, "http", type("SahteHttp", (), {"head": staticmethod(head)})())
        kod, j = await self.yaz(YAZMA[2], {"degerler": {"MAESTRO_ENGINE_ADRES": "https://engine.ornek.com"}})
        self.assertEqual((kod, j["tamam"], istenen), (200, True, [("https://engine.ornek.com", False, 5)]))
        kod, j = await self.yaz(YAZMA[2], {"degerler": {"MAESTRO_ENGINE_ADRES": "https://yok.ornek.com"}})
        self.assertEqual((kod, j["tamam"], j["metin"]), (200, False, "adrese ulaşılamadı"))
        self.assertNotIn("ayrıntı", json.dumps(j, ensure_ascii=False))
        for d in ({"MAESTRO_ENGINE_ADRES": "http://127.0.0.1:8085"}, {"MAESTRO_HITAP": "Ada"}, {"MAESTRO_ENGINE_ADRES": None}):
            self.assertEqual((await self.yaz(YAZMA[2], {"degerler": d}))[0], 400, d)
        self.assertEqual((await self.yaz(YAZMA[2], {"degerler": {"ORTAK_URL": "https://ortak.ornek.com"}}))[0], 403, "cihaz ayarı sınanmaz")
        self.assertEqual(len(istenen), 2)

    async def test_ortak_kapsami(self):
        kod, j = await self.al(OKUMA[1])
        self.assertEqual((kod, j["surum"], j["erisim"], j["kurulu"], j["sabit"][0]["adlar"], bool(j["uyari"])), (200, 3, True, True, ["ONAY_KAPISI"], True))
        self.assertEqual(self.satir(j, "ZINCIR_KOSU")["deger"], "6")
        kod, j = await self.yaz(YAZMA[1], {"degerler": {"ZINCIR_KOSU": "9"}, "surum": 3})
        self.assertEqual((kod, j["degisen"], j["infisical"]), (200, ["ZINCIR_KOSU"], "Dağıtım kasasına da yazılmalı."))
        kod, j = await self.yaz(YAZMA[1], {"degerler": {"YOK": "9"}, "surum": 3})
        self.assertEqual((kod, j["neden"]), (404, "bilinmeyen ayar: YOK"))
        kod, j = await self.yaz(YAZMA[3], {"degerler": {"ZINCIR_KOSU": "9"}})
        self.assertEqual((kod, j["tamam"], j["ms"], len(j["adimlar"])), (200, True, 12, 1))
        kod, j = await self.al(OKUMA[3])
        self.assertEqual((kod, j["kayitlar"][0]["eski"], j["kayitlar"][0]["yeni"]), (200, "5", "6"))
        self.assertEqual((await self.al("/api/ortak/ayar/ortak/gecmis?ad=../x"))[0], 400)
        self.assertEqual((await self.al("/api/ortak/ayar?kapsam=baska"))[0], 400)


class OrtakYokken(AyarTemel):
    async def test_kapali_ya_da_eski_ortakta_son_kopya(self):
        await panel.ayar_cek()
        self.assertEqual((panel.HITAP, panel.ayar_sagligi()["kaynak"], panel.ayar_sagligi()["surum"]), ("Deniz Bey", "ortak", 7))
        for ret, eski in (((404, {"tamam": False, "metin": "hata: bilinmeyen liste"}), True), ((500, {"tamam": False, "metin": "hata: olmadı"}), False), ((401, {}), False)):
            self.ortak.ret = ret
            with self.assertRaises(panel.OrtakHatasi):
                await panel.ayar_cek()
            self.assertEqual((panel.ayar_al("MAESTRO_HITAP"), os.path.exists(self.kopya)), ("Deniz Bey", True), ret)
            for yol in OKUMA[:2]:
                kod, j = await self.al(yol)
                self.assertEqual((kod, j["tamam"], j["erisim"], j["kurulu"]), (200, True, False, True), (yol, ret))
                self.assertEqual("0.5.33" in j["neden"], eski)
            kod, j = await self.yaz(YAZMA[0], {"degerler": {"MAESTRO_HITAP": "Ada"}, "surum": 7})
            self.assertEqual((kod in (404, 502), j["tamam"]), (True, False), ret)
        self.ortak.ret = None
        await self.s.close()
        kod, j = await self.al(OKUMA[0])
        self.assertEqual((kod, j["erisim"], self.satir(j, "MAESTRO_HITAP")["deger"]), (200, False, "Deniz Bey"))
        self.assertEqual((await self.yaz(YAZMA[0], {"degerler": {"MAESTRO_HITAP": "Ada"}, "surum": 7}))[0], 502)

    async def test_ortak_kurulu_degil(self):
        self.ops_yaz(MAESTRO_KUMELER="", ORTAK_URL=None)
        ayar.yenile(True)
        self.yama(panel, "ORTAK_KOK", "")
        for yol in OKUMA[:2]:
            kod, j = await self.al(yol)
            self.assertEqual((kod, j["erisim"], j["kurulu"]), (200, False, False), yol)
        self.assertEqual((await self.yaz(YAZMA[0], {"degerler": {"MAESTRO_HITAP": "Ada"}, "surum": 0}))[0], 503)
        with self.assertRaises(panel.OrtakHatasi):
            await panel.ortak_istek("GET", "/api/v1/konsol/onay")
        self.assertEqual((await panel.ortak_sicak_tut_bir(), panel.ortak_gorev_url("ABC-1"), self.ortak.cagrilar), ("atlandi", "", []))

    async def test_kapali_ile_ulasilamiyor_ayri(self):
        """`ortak` kümesi kapalıysa yanıt `kapali: true` taşır, sayfalar bunu arıza göstermez. Küme açıkken yanıt bugünkü gibidir: servis yanıt
        vermese de, adres yazılmamış olsa da alan yoktur."""
        uclar = ("/api/ortak/onay?durum=acik", "/api/ortak/oto-onay", "/api/ortak/yol", "/api/ortak/ofis", "/api/ortak/ofis/akis?sonra=")
        self.yama(panel, "ORTAK_BAGLANTI_ARA", 0.01)
        self.yama(panel, "ortak_token", ORTAK_TOKEN_OKU)

        async def yanitlar():
            panel.OFIS_BELLEK.clear()
            return [await self.al(y) for y in uclar]
        panel.ORTAK.update(token=TOKEN, zaman=time.monotonic())
        for kok, kod, neden in (("http://127.0.0.1:9", 502, "Ortak servise ulaşılamadı (ClientConnectorError)"), ("", 503, panel.ORTAK_YOK)):
            self.yama(panel, "ORTAK_KOK", kok)
            l = await yanitlar()
            self.assertEqual(l[:3], [(kod, {"tamam": False, "neden": neden, "erisim": False})] * 3)
            self.assertEqual(l[3:], [(kod, {"tamam": False, "erisim": False, "kod": "servis_yok", "ayrinti": neden,
                                            "neden": "Ofis servisine ulaşılamıyor; birazdan yeniden denenir."})] * 2)
        # küme kapalı: adres hiç yazılmamış ya da eskiden kalmış; ikisinde de istek çıkmaz
        self.ops_yaz(MAESTRO_KUMELER="slack,s3")
        ayar.yenile(True)
        panel.ORTAK.update(token="", zaman=0.0)
        for kok in ("", self.kok):
            self.yama(panel, "ORTAK_KOK", kok)
            for kod, j in await yanitlar():
                self.assertEqual((kod, j["tamam"], j["erisim"], j.get("kapali")), (503, False, False, True), kok)
        self.assertEqual(self.ortak.cagrilar, [])

    async def test_cekme_304_ve_elle_degisen_kopya(self):
        await panel.ayar_cek()
        await panel.ayar_cek()
        self.assertEqual([c[3] for c in self.ortak.cagrilar], [None, '"maestro-7"'], "ikinci çekim sürümle sorar, 304 alır")
        with open(self.kopya, encoding="utf-8") as f:
            k = json.load(f)
        k["surum"], k["ayarlar"] = 999, {"MAESTRO_HITAP": "Sahte"}
        with open(self.kopya, "w", encoding="utf-8") as f:
            json.dump(k, f)
        await panel.ayar_cek()
        self.assertEqual((panel.ayar_al("MAESTRO_HITAP"), panel.ayar_sagligi()["surum"], panel.ayar_sagligi()["hata"]), ("Deniz Bey", 7, ["kopya"]))
        await panel.ayar_cek()
        self.assertEqual(panel.ayar_sagligi()["hata"], [])

    async def test_bos_kapsam_surum_sifir_etagsiz(self):
        """Hiç ayar yazılmamış Ortak: sürüm 0, liste boş, ETag başlığı yok. Çekme, liste ve ilk kayıt çalışır."""
        self.ortak.surum, self.ortak.degerler = 0, {}
        for _ in range(2):
            await panel.ayar_cek()
        self.assertEqual([c[3] for c in self.ortak.cagrilar], [None, None], "sürüm 0'ın etiketi yoktur, sorulmaz")
        self.assertEqual((panel.ayar_sagligi()["surum"], panel.ayar_sagligi()["hata"], panel.HITAP), (0, [], "Efendim"))
        kod, j = await self.al(OKUMA[0])
        self.assertEqual((kod, j["tamam"], j["erisim"], j["surum"]), (200, True, True, 0))
        kod, j = await self.yaz(YAZMA[0], {"degerler": {"MAESTRO_HITAP": "Ada Hanım"}, "surum": 0})
        self.assertEqual((kod, j["surum"], panel.HITAP), (200, 1, "Ada Hanım"))
        await panel.ayar_cek()
        self.assertEqual(self.ortak.cagrilar[-1][3], '"maestro-1"')

    async def test_dongu_ag_beklemez_ve_durum_degisince_yazar(self):
        for ad, v in (("AYAR_ILK_SN", 0.05), ("AYAR_YOKLA_SN", 0.02), ("AYAR_CEK_SN", 0.05), ("AYAR_CEK_AZAMI_SN", 0.1)):
            self.yama(panel, ad, v)
        self.ortak.ret = (500, {"tamam": False, "metin": "hata: olmadı"})
        t0 = time.monotonic()
        g = asyncio.create_task(panel.ayar_dongusu())
        await asyncio.sleep(0)
        self.assertLess(time.monotonic() - t0, 0.05, "başlarken ağ beklenmez")

        async def bekle(kosul):
            for _ in range(200):
                if kosul():
                    return
                await asyncio.sleep(0.02)
            self.fail("beklenen durum olmadı")
        await bekle(lambda: len(self.ortak.cagrilar) >= 4)
        self.assertEqual(sum("çekilemedi" in s for s in self.satirlar.l), 1, "Ortak kapalıyken günlük dolmaz")
        self.ortak.ret = None
        await bekle(lambda: panel.HITAP == "Deniz Bey")
        await bekle(lambda: any("yeniden Ortak'tan çekiliyor" in s for s in self.satirlar.l))
        self.ops_yaz(MAESTRO_ANA_PC="Yeni PC")
        await bekle(lambda: panel.genel_ayar()["ana_pc"] == "Yeni PC")
        g.cancel()


class Okuma(AyarTemel):
    async def test_okuma_dosya_ve_ag_acmaz(self):
        sayac, asil = [0], builtins.open

        def ac(*a, **k):
            sayac[0] += 1
            return asil(*a, **k)
        self.yama(builtins, "open", ac)
        t0 = time.perf_counter()
        for _ in range(1000):
            panel.ops_env()
            panel.ayar_al("MAESTRO_HITAP")
        sure = time.perf_counter() - t0
        self.assertEqual(sayac[0], 0)
        self.assertLess(sure, 0.05, "okuma başına en çok 50 µs (ölçülen birkaç µs)")
        self.assertEqual(self.ortak.cagrilar, [])

    async def test_uygulanan_degerler(self):
        self.ops_yaz(MAESTRO_KONSOL_ADRES="maestro.ornek.com,yedek.ornek.com", MAESTRO_ENGINE_ADRES="https://engine.ornek.com", MAESTRO_SES="abcdEFGH1234", MAESTRO_HITAP="Kaptan",
                     MAESTRO_IS_SAAT_DILIMI="Europe/Lisbon", MAESTRO_TTS_MODEL="yok-boyle", MAESTRO_BILDIRIM_ETIKET="Ornek")
        await panel.ayar_tazele()
        self.assertEqual((panel.AG_GENEL, panel.EK_DERIN, panel.ortak_gorev_url("ABC-1"), panel.SES_ID, panel.TTS_MODEL),
                         ("https://maestro.ornek.com/pwa/ajan", "https://maestro.ornek.com/#kutuphane/", "https://engine.ornek.com/ABC/issues/ABC-1", "abcdEFGH1234", panel.TTS_MODELLER[0][0]))
        self.assertEqual((panel.tv_nobet.KONSOL, panel.tv_nobet.ETIKET, str(panel.api_yedek.DILIM), str(panel.mcp_durum.DILIM)), ("https://maestro.ornek.com/", "Ornek", "Europe/Lisbon", "Europe/Lisbon"))
        self.assertIn('"Kaptan" hitabını', panel.konsol_kurali())
        self.assertIn("Ofis PC'deyim", panel.tv_kipi.GECTI["pc"])
        self.assertEqual(panel.genel_ayar(), {"adres": "https://maestro.ornek.com", "engine": "https://engine.ornek.com", "hitap": "Kaptan", "saat_dilimi": "", "is_saat_dilimi": "Europe/Lisbon", "ana_pc": "Ofis PC"})
        self.assertEqual(masa.olay_suz({"t": "genel", "genel": panel.genel_ayar()}), {"t": "genel", "genel": {"saat_dilimi": "", "is_saat_dilimi": "Europe/Lisbon", "ana_pc": "Ofis PC"}}, "masaya adres gitmez")
        self.assertIn("MAESTRO_KONSOL_ADRES", panel.ayar_sagligi()["bekleyen_yeniden"])

    async def test_ses_anahtari(self):
        self.assertEqual(await panel.eleven_anahtari(), GIZLI, "ops.env'deki anahtar")
        cagri = []

        async def oku(basvuru):
            cagri.append(basvuru)
            panel.ELEVEN.update(deger="kasa-" + str(len(cagri)), zaman=time.monotonic(), basvuru=basvuru, tamam=True)
        self.yama(panel, "eleven_oku", oku)
        self.yama(panel, "ELEVEN", {"deger": "", "zaman": None, "basvuru": None, "is": None})
        self.ops_yaz(MAESTRO_SIR_ELEVENLABS_API_KEY="proje/klasor/ELEVENLABS_API_KEY", MAESTRO_SES="abcdEFGH1234", MAESTRO_KUMELER="ses")
        await panel.ayar_tazele()
        self.assertEqual([await panel.eleven_anahtari() for _ in range(3)], ["kasa-1"] * 3, "kasadan bir kez")
        panel.ELEVEN["zaman"] -= panel.ELEVEN_OMRU + 1
        self.assertEqual(await panel.eleven_anahtari(), "kasa-1", "süresi dolunca eldeki sunulur, yenisi arkada okunur")
        await asyncio.sleep(0.01)
        self.assertEqual((await panel.eleven_anahtari(), cagri), ("kasa-2", ["proje/klasor/ELEVENLABS_API_KEY"] * 2))

    async def test_ses_anahtari_yokken_tur_surer(self):
        """Anahtar yok: ağa çıkılmaz, tek uyarı yayımlanır, kuyruk bitince iş biter (yazılı yanıt buna bağlı değildir)."""
        self.ops_yaz(ELEVENLABS_API_KEY="", MAESTRO_SES="", MAESTRO_KUMELER="ortak")
        await panel.ayar_tazele()
        self.assertEqual(await panel.eleven_anahtari(), "")
        olaylar = []

        class Oturum:
            kesildi, tts_karakter, http = False, 0, None

            async def yayinla(self, olay, **_):
                olaylar.append(olay)
        t = panel.TTS(Oturum())
        for x in ("Birinci cümle.", "İkinci cümle.", None):
            t.q.put_nowait(x)
        await asyncio.wait_for(t.isle(), 5)
        self.assertEqual([o["t"] for o in olaylar], ["hata"])
        self.assertIn("seslendirme ayarı eksik", olaylar[0]["metin"])

    async def test_hitap_bossa_varsayilan(self):
        self.ortak.degerler.pop("MAESTRO_HITAP")
        self.ops_yaz(MAESTRO_HITAP="")
        await panel.ayar_tazele()
        self.assertEqual(panel.HITAP, "Efendim")
        self.assertIn('"Efendim" hitabını', panel.konsol_kurali())
        self.assertEqual(panel.genel_ayar()["hitap"], "Efendim")


if __name__ == "__main__":
    unittest.main()
