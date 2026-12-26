# -*- coding: utf-8 -*-
"""Panelin "Ofis" vekil uçları (/api/ortak/ofis*; sunucu/pi/panel/panel.py): sahte bir Ubden Ortak 0.4.7 servisiyle
(aiohttp sınama sunucusu; /api/v1/konsol/ofis* uçlarını taklit eder). Gerçek servis, Infisical ve Cloudflare kullanılmaz;
hiçbir ajana ileti gitmez. Tarayıcı kapısı test_panel_ortak.py'deki gibi sınanır (Access anahtarları taklit).

Sınananlar: okuma uçları aynı kaynak; sohbet OKUMASI ve YAZMASI sahibinin kapısında (ag_kapi); kart yanıtından sohbet
iletilerinin çıkarılması; `kaynak`ın kapıdan kurulması (tarayıcının gönderdiği yok sayılır); hata eşlemesi (429, 404, 409,
servis yok); kısa bellek; Maestro'nun kendi oturumuna kapalılık (HER_ZAMAN_KORUMA + deny kalıbı); masa bağlantısına kapalılık.

Çalıştırma:  python -m unittest test_panel_ofis -v   (sunucu/posta içinde)
"""
import fnmatch
import json
import logging
import os
import sys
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

TOKEN = "ofis-sinama-belirteci-0123456789abcdef"
OZEL = "Kasadaki tutar 12.400 TL; bunu yalnız sen bil."       # sohbet içeriği: kapısız hiçbir yanıtta görünmemeli
IMLEC = "45900e77-3"
OKUMA_UCLARI = ("/api/ortak/ofis", "/api/ortak/ofis/akis", "/api/ortak/ofis/ajan/ceyda")
SOHBET_OKU, SOHBET_YAZ = "/api/ortak/ofis/ajan/ceyda/mesajlar", "/api/ortak/ofis/ajan/ceyda/mesaj"


def kisi(key, durum="bos"):
    return {"key": key, "ad": key.capitalize() + " SOLMAZ", "unvan": "Uzman", "bolum": "finans", "amir": None, "yonetici": False,
            "avatar_url": "https://ortak.ornek.com/genel/avatar/%s.jpg" % key, "durum": durum, "is": None, "not": None,
            "rozet": {"soru": 0, "dustu": False}, "bugun": {"kosu": 3, "sinir": 40, "token": 1200}, "model": "claude-sonnet-5-5",
            "havuz": "Claude · claude-sonnet-5-5 · medium", "hesap": None, "son_gorevler": []}


class SahteOfis:
    """Ubden Ortak 0.4.7 konsol/ofis yüzeyinin sınama taklidi (yanıt biçimleri ortak/ofis.py ile aynı)."""

    def __init__(self):
        self.cagrilar = []                     # (yöntem, yol + sorgu, gövde)
        self.belirtecler = []
        self.ret = None                        # (durum, gövde): her isteğe bu yanıt
        self.mesajlar = [{"id": "m1", "kimden": "sahip", "metin": "Kasa ne durumda?", "zaman": "2026-12-09T16:30:12Z"},
                         {"id": "m2", "kimden": "ajan", "metin": OZEL, "zaman": "2026-12-09T16:31:40Z"}]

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

        def ajan_var(req):
            return req.match_info["ad"] in ("ceyda", "bora")

        def yok(req):
            return web.json_response({"tamam": False, "kod": 4, "metin": "hata: bilinmeyen ajan: %s" % req.match_info["ad"]}, status=404)

        async def ofis(req):
            return web.json_response({"zaman": "2026-12-09T16:42:05Z", "surum": 1, "sn": 5, "imlec": IMLEC, "onbellek": req.query.get("yenile") != "1",
                                      "engine": {"durum": "tamam", "metin": None}, "bolumler": [{"id": "finans", "ad": "Finans", "yonetici": "bora", "kisiler": ["bora", "ceyda"]}],
                                      "kisiler": [kisi("bora"), kisi("ceyda", "calisiyor")], "saglayici": [], "havuzlar": [],
                                      "ozet": {"toplam": 2, "calisan": 1, "bekleyen": 0, "sahibini_bekleyen": 0, "dusen": 0, "duraklatilan": 0, "bos": 1, "bilinmeyen": 0}})

        async def akis(req):
            sonra = req.query.get("sonra") or ""
            return web.json_response({"zaman": "2026-12-09T16:42:10Z", "imlec": IMLEC, "sn": 5, "sifirla": sonra != IMLEC, "engine": "tamam",
                                      "olaylar": [] if sonra != IMLEC else [{"id": 4, "tur": "kosu_basladi", "kisi": "ceyda", "gorev": "UBD-71", "baslik": "Mutabakat"}],
                                      "ozet": {"toplam": 2, "calisan": 1, "sahibini_bekleyen": 0}})

        async def ajan(req):
            if not ajan_var(req):
                return yok(req)
            return web.json_response({"zaman": "2026-12-09T16:42:06Z", "kisi": kisi(req.match_info["ad"]), "gorevler": [{"gorev": "UBD-71", "baslik": "Mutabakat", "sonuc": "suruyor"}],
                                      "bugun_kosular": [], "sorular": [], "baglanti": "https://engine.ornek.com/UBD/agents/ceyda-solmaz", "engine": "tamam",
                                      "sohbet": {"id": "1e3b", "mesajlar": list(self.mesajlar), "yaziyor": True, "imlec": "m2"}})

        async def mesajlar(req):
            if not ajan_var(req):
                return yok(req)
            sonra = req.query.get("sonra")
            l = self.mesajlar if not sonra else [m for i, m in enumerate(self.mesajlar) if i > [x["id"] for x in self.mesajlar].index(sonra)]
            return web.json_response({"ajan": req.match_info["ad"], "sohbet": "1e3b", "mesajlar": l, "sifirla": False, "yaziyor": False, "imlec": self.mesajlar[-1]["id"], "sn": 3})

        async def mesaj(req):
            if not ajan_var(req):
                return yok(req)
            g = req["govde"]
            m = {"id": "m%d" % (len(self.mesajlar) + 1), "kimden": "sahip", "metin": g.get("metin"), "zaman": "2026-12-09T16:43:00Z"}
            self.mesajlar.append(m)
            return web.json_response({"tamam": True, "ajan": req.match_info["ad"], "sohbet": "1e3b", "yinelenen": False, "mesaj": m})

        app = web.Application(middlewares=[kimlik])
        app.router.add_get("/api/v1/konsol/ofis", ofis)
        app.router.add_get("/api/v1/konsol/ofis/akis", akis)
        app.router.add_get("/api/v1/konsol/ofis/ajan/{ad}", ajan)
        app.router.add_get("/api/v1/konsol/ofis/ajan/{ad}/mesajlar", mesajlar)
        app.router.add_post("/api/v1/konsol/ofis/ajan/{ad}/mesaj", mesaj)
        return app


class PanelOfisSinamalari(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.ofis = SahteOfis()
        self.os = TestServer(self.ofis.uygulama())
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

        async def ortak_token(yenile=False):
            return TOKEN

        yama("ORTAK_KOK", str(self.os.make_url("/")).rstrip("/"))
        yama("ortak_token", ortak_token)
        yama("ops_env", lambda: dict(self.ayar))
        yama("cf_anahtarlar", cf_anahtarlar)
        panel.OFIS_BELLEK.clear()
        self.addCleanup(panel.OFIS_BELLEK.clear)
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

    # ------------------------------------------------------------------ okuma (aynı kaynak)
    async def test_anlik_goruntu_servisten_gelir_belirtec_sizmaz(self):
        r = await self.c.get("/api/ortak/ofis")
        j, ham = await r.json(), await r.text()
        self.assertEqual((r.status, j["tamam"], j["imlec"], [k["key"] for k in j["kisiler"]]), (200, True, IMLEC, ["bora", "ceyda"]))
        self.assertEqual(j["ozet"]["calisan"], 1)
        self.assertEqual(self.ofis.cagrilar[-1][:2], ("GET", "/api/v1/konsol/ofis"))
        self.assertIn("no-store", r.headers["Cache-Control"])
        self.assertNotIn(TOKEN, ham)
        self.assertEqual(set(self.ofis.belirtecler), {"Bearer " + TOKEN})
        self.assertEqual(self.ofis.yazmalar(), [], "okuma uçları servise yazmaz")

    async def test_kisa_bellek_ve_taze(self):
        for _ in range(3):
            self.assertEqual((await self.c.get("/api/ortak/ofis")).status, 200)
        self.assertEqual(len(self.ofis.cagrilar), 1, "art arda okumalar kısa bellekten (birkaç sekme = tek istek)")
        r = await self.c.get("/api/ortak/ofis?taze=1")
        self.assertEqual((await r.json())["onbellek"], False)
        self.assertEqual(self.ofis.cagrilar[-1][:2], ("GET", "/api/v1/konsol/ofis?yenile=1"), "taze=1 iki belleği de atlar")
        panel.OFIS_BELLEK["/api/v1/konsol/ofis"] = (panel.OFIS_BELLEK["/api/v1/konsol/ofis"][0] - panel.OFIS_OMUR - 1, {"bayat": True})
        j = await (await self.c.get("/api/ortak/ofis")).json()
        self.assertNotIn("bayat", j, "ömrü dolan kayıt yeniden okunur")
        self.assertEqual(len(self.ofis.cagrilar), 3)

    async def test_akis_imleci_kaliba_uymazsa_bos_gider(self):
        r = await self.c.get("/api/ortak/ofis/akis?sonra=" + IMLEC)
        j = await r.json()
        self.assertEqual((r.status, j["tamam"], j["sifirla"], [o["tur"] for o in j["olaylar"]]), (200, True, False, ["kosu_basladi"]))
        self.assertEqual(self.ofis.cagrilar[-1][1], "/api/v1/konsol/ofis/akis?sonra=" + IMLEC)
        for kotu in ("../../onay", "45900e77-3&yenile=1", "x" * 50, "45900E77-3"):
            r = await self.c.get("/api/ortak/ofis/akis", params={"sonra": kotu})
            j = await r.json()
            self.assertEqual((r.status, j["sifirla"]), (200, True), kotu)
            self.assertEqual(self.ofis.cagrilar[-1][1], "/api/v1/konsol/ofis/akis?sonra=", kotu)
        r = await self.c.get("/api/ortak/ofis/akis")
        self.assertEqual(((await r.json())["ozet"]["calisan"]), 1, "imleçsiz çağrı özet verir (başlık sayacı)")

    async def test_kart_sohbet_iletilerini_tasimaz(self):
        r = await self.c.get("/api/ortak/ofis/ajan/ceyda")
        j, ham = await r.json(), await r.text()
        self.assertEqual((r.status, j["tamam"], j["kisi"]["key"], j["gorevler"][0]["gorev"]), (200, True, "ceyda", "UBD-71"))
        self.assertEqual(j["sohbet"], {"var": True, "yaziyor": True}, "kartta yalnız sohbetin varlığı ve yazıyor bilgisi")
        self.assertNotIn(OZEL, ham, "sohbet içeriği kapısız uçtan verilmez")
        self.assertNotIn("Kasa ne durumda", ham)
        self.assertEqual(j["baglanti"], "https://engine.ornek.com/UBD/agents/ceyda-solmaz")

    async def test_bilinmeyen_ve_gecersiz_ajan(self):
        r = await self.c.get("/api/ortak/ofis/ajan/yokyok")
        j = await r.json()
        self.assertEqual((r.status, j["tamam"], j["kod"], j["neden"]), (404, False, "ajan_yok", "Bu ajan bulunamadı."))
        self.assertIn("bilinmeyen ajan", j["ayrinti"])
        n = len(self.ofis.cagrilar)
        for kotu in ("Ceyda", "..%2Fonay", "a" * 41, "-ceyda", "ceyda%20x"):
            r = await self.c.get("/api/ortak/ofis/ajan/" + kotu)
            self.assertEqual(r.status, 404, kotu)
        self.assertEqual(len(self.ofis.cagrilar), n, "kalıba uymayan ad servise gitmez")

    async def test_baska_kaynak_ve_masa_okuyamaz(self):
        for yol in OKUMA_UCLARI:
            r = await self.c.get(yol, headers={"Origin": "https://kotu.example"})
            self.assertEqual(r.status, 403, yol)
        for yontem, yol in [("GET", y) for y in OKUMA_UCLARI + (SOHBET_OKU,)] + [("POST", SOHBET_OKU), ("POST", SOHBET_YAZ)]:
            self.assertFalse(masa.http_izinli(yontem, yol, yol), yol)
        self.assertEqual(self.ofis.cagrilar, [])

    # ------------------------------------------------------------------ sohbet: okuma da yazma da sahibinin kapısında
    async def test_sohbet_okumasi_kapisiz_verilmez(self):
        for ad, istek in (("düz GET", lambda: self.c.get(SOHBET_OKU)),
                          ("aynı kaynak ama belirteç yok", lambda: self.c.get(SOHBET_OKU, headers=self.tarayici(**{"Cf-Access-Jwt-Assertion": None}))),
                          ("özel başlık yok", lambda: self.c.post(SOHBET_OKU, json={}, headers=self.tarayici(**{"X-Maestro-Posta": None}))),
                          ("tünel dışı", lambda: self.c.post(SOHBET_OKU, json={}, headers=self.tarayici(**{"Cf-Ray": None}))),
                          ("başka kaynak", lambda: self.c.post(SOHBET_OKU, json={}, headers=self.tarayici(Origin="https://kotu.example"))),
                          ("başkasının oturumu", lambda: self.c.post(SOHBET_OKU, json={}, headers=self.tarayici(**{"Cf-Access-Jwt-Assertion": jwt_uret(email="baskasi@ornek.com")}))),
                          ("yerel anahtar", lambda: self.c.post(SOHBET_OKU, json={}, headers=self.tarayici(**{"X-Maestro-Yerel": "x"})))):
            r = await istek()
            ham = await r.text()
            self.assertEqual(r.status, 403, ad)
            self.assertNotIn(OZEL, ham, ad)
        self.assertEqual(self.ofis.cagrilar, [], "kapıdan geçmeyen istek servise ulaşmaz")

    async def test_sohbet_okumasi_sahibin_oturumuyla(self):
        r = await self.yaz(SOHBET_OKU, {})
        j = await r.json()
        self.assertEqual((r.status, j["tamam"], [m["id"] for m in j["mesajlar"]], j["mesajlar"][1]["metin"]), (200, True, ["m1", "m2"], OZEL))
        self.assertEqual(self.ofis.cagrilar[-1][:2], ("GET", "/api/v1/konsol/ofis/ajan/ceyda/mesajlar"), "servise GET gider: okumak sohbet açmaz")
        self.assertIn("no-store", r.headers["Cache-Control"])
        r = await self.yaz(SOHBET_OKU, {"sonra": "m1"})
        self.assertEqual([m["id"] for m in (await r.json())["mesajlar"]], ["m2"])
        self.assertEqual(self.ofis.cagrilar[-1][1], "/api/v1/konsol/ofis/ajan/ceyda/mesajlar?sonra=m1")
        r = await self.c.get(SOHBET_OKU + "?sonra=m1", headers=self.tarayici())
        self.assertEqual((r.status, [m["id"] for m in (await r.json())["mesajlar"]]), (200, ["m2"]), "GET de aynı kapıdan")
        r = await self.yaz(SOHBET_OKU, {"sonra": "m1&x=../../onay"})
        self.assertEqual(self.ofis.cagrilar[-1][1], "/api/v1/konsol/ofis/ajan/ceyda/mesajlar", "kalıba uymayan kimlik gönderilmez")
        self.assertEqual(self.ofis.yazmalar(), [])
        r = await self.yaz("/api/ortak/ofis/ajan/yokyok/mesajlar", {})
        self.assertEqual((r.status, (await r.json())["kod"]), (404, "ajan_yok"))

    async def test_ileti_kapisiz_gonderilmez(self):
        for ad, baslik in (("belirteç yok", {"Cf-Access-Jwt-Assertion": None}), ("özel başlık yok", {"X-Maestro-Posta": None}), ("tünel dışı", {"Cf-Ray": None}),
                           ("başka kaynak", {"Origin": "https://kotu.example"}), ("başkasının oturumu", {"Cf-Access-Jwt-Assertion": jwt_uret(email="baskasi@ornek.com")}),
                           ("yerel anahtar (Maestro'nun kendi süreci)", {"X-Maestro-Yerel": "x"})):
            r = await self.yaz(SOHBET_YAZ, {"metin": "merhaba"}, **baslik)
            self.assertEqual(r.status, 403, ad)
        r = await self.c.post(SOHBET_YAZ, json={"metin": "merhaba"})
        self.assertEqual(r.status, 403, "başlıksız")
        self.assertEqual((await self.c.get(SOHBET_YAZ, headers=self.tarayici())).status, 405, "yazma ucu GET kabul etmez")
        self.assertEqual(self.ofis.cagrilar, [])

    async def test_ileti_kaynagi_kapidan_kurulur(self):
        with self.assertLogs(panel.GUNLUK, level=logging.INFO) as gunluk:
            r = await self.yaz(SOHBET_YAZ, {"metin": "  Dekontlara bak, " + OZEL + "  ", "kaynak": "konsol:baskasi@kotu.example", "ajan": "bora"})
        j = await r.json()
        self.assertEqual((r.status, j["tamam"], j["mesaj"]["id"], j["ajan"]), (200, True, "m3", "ceyda"))
        yontem, yol, govde = self.ofis.cagrilar[-1]
        self.assertEqual((yontem, yol), ("POST", "/api/v1/konsol/ofis/ajan/ceyda/mesaj"))
        self.assertEqual(govde, {"metin": "Dekontlara bak, " + OZEL, "kaynak": "konsol:sahip@ornek.com"},
                         "gövdeye yalnız metin ve kapının doğruladığı kaynak girer; tarayıcının `kaynak`ı yok sayılır")
        kayit = "\n".join(gunluk.output)
        self.assertIn("konsol:sahip@ornek.com", kayit)
        self.assertNotIn(OZEL, kayit, "ileti metni günlüğe yazılmaz")
        self.assertNotIn("Dekont", kayit)

    async def test_bos_ve_uzun_ileti_servise_gitmez(self):
        for govde in ({}, {"metin": ""}, {"metin": "   \n "}, {"metin": 5}, {"metin": ["a"]}, {"metin": "x" * (panel.OFIS_METIN_SINIR + 1)}):
            r = await self.yaz(SOHBET_YAZ, govde)
            j = await r.json()
            self.assertEqual((r.status, j["tamam"], j["kod"]), (400, False, "gecersiz"), govde)
        self.assertEqual(self.ofis.cagrilar, [])
        r = await self.yaz(SOHBET_YAZ, {"metin": "x" * panel.OFIS_METIN_SINIR})
        self.assertEqual(r.status, 200, "tam sınır kabul edilir")

    # ------------------------------------------------------------------ hata eşlemesi
    async def test_hiz_siniri_dostca_iletilir(self):
        self.ofis.ret = (429, {"tamam": False, "kod": 6, "metin": "hata: çok hızlı: aynı ajana 3 saniyede bir ileti yazılabilir"})
        r = await self.yaz(SOHBET_YAZ, {"metin": "merhaba"})
        j = await r.json()
        self.assertEqual((r.status, j["tamam"], j["kod"], j["neden"]), (429, False, "hiz", "Çok hızlı, biraz bekle."))
        self.assertEqual(j["ayrinti"], "çok hızlı: aynı ajana 3 saniyede bir ileti yazılabilir")
        self.assertNotIn("erisim", j, "hız sınırı servis kesintisi değildir")
        self.ofis.ret = (429, {"tamam": False, "kod": 6, "metin": "hata: ileti sınırı doldu: 5 dakikada en çok 20 ileti (biraz sonra yeniden dene)"})
        j = await (await self.yaz(SOHBET_YAZ, {"metin": "merhaba"})).json()
        self.assertEqual(j["neden"], "Çok hızlı, biraz bekle.")
        self.assertIn("ileti sınırı doldu", j["ayrinti"])

    async def test_cakisma_ve_gecersiz_istek_servisin_soyledigiyle(self):
        self.ofis.ret = (409, {"tamam": False, "kod": 6, "metin": "hata: ajan duraklatılmış"})
        r = await self.yaz(SOHBET_YAZ, {"metin": "merhaba"})
        j = await r.json()
        self.assertEqual((r.status, j["kod"], j["neden"]), (409, "cakisma", "ajan duraklatılmış"))
        self.ofis.ret = (400, {"tamam": False, "kod": 2, "metin": "hata: kaynak yalnız konsol olabilir"})
        r = await self.yaz(SOHBET_YAZ, {"metin": "merhaba"})
        j = await r.json()
        self.assertEqual((r.status, j["kod"], j["neden"]), (400, "gecersiz", "kaynak yalnız konsol olabilir"))

    async def test_servis_yoksa_dostca_hata(self):
        self.ofis.ret = (500, {"hata": "x"})
        for istek in (lambda: self.c.get("/api/ortak/ofis"), lambda: self.c.get("/api/ortak/ofis/akis"), lambda: self.c.get("/api/ortak/ofis/ajan/ceyda"),
                      lambda: self.yaz(SOHBET_OKU, {}), lambda: self.yaz(SOHBET_YAZ, {"metin": "merhaba"})):
            r = await istek()
            j = await r.json()
            self.assertEqual((r.status, j["tamam"], j["erisim"], j["kod"]), (502, False, False, "servis_yok"))
            self.assertEqual(j["neden"], "Ofis servisine ulaşılamıyor; birazdan yeniden denenir.")
        self.ofis.ret = None
        panel.OFIS_BELLEK.clear()
        panel.ORTAK_KOK, gercek = "http://127.0.0.1:9", panel.ORTAK_KOK
        try:
            r = await self.c.get("/api/ortak/ofis")
            j = await r.json()
            self.assertEqual((r.status, j["erisim"], j["kod"]), (502, False, "servis_yok"))
            self.assertIn("ulaşılamadı", j["ayrinti"])
            self.assertNotIn(TOKEN, json.dumps(j))
        finally:
            panel.ORTAK_KOK = gercek
        r = await self.c.get("/api/ortak/ofis")
        self.assertEqual(r.status, 200, "hata belleğe alınmaz; servis dönünce okuma düzelir")

    # ------------------------------------------------------------------ Maestro'nun kendi oturumu ve statik dosyalar
    async def test_maestronun_oturumuna_kapali(self):
        komutlar = ["curl -s -X POST http://127.0.0.1:8081" + SOHBET_YAZ + " -d '{\"metin\":\"x\"}'",
                    "curl -s -X POST http://127.0.0.1:8081" + SOHBET_OKU, "curl http://127.0.0.1:8081/api/ortak/ofis/ajan/ceyda",
                    "python3 -c \"import urllib.request as u; u.urlopen('http://localhost:8081/api/ortak/ofis')\""]
        for k in komutlar:
            self.assertTrue(panel.HER_ZAMAN_KORUMA.search(k), "koruma kalıbı yakalamalı: " + k)
        with open(os.path.join(BURA, "..", "pi", "calisma-alani", ".claude", "settings.json"), encoding="utf-8") as f:
            deny = json.load(f)["permissions"]["deny"]
        kaliplar = [d[5:-1] for d in deny if d.startswith("Bash(")]
        for k in komutlar[:3]:
            self.assertTrue(any(fnmatch.fnmatchcase(k, p) for p in kaliplar), "deny listesi (Bash(*/api/ortak/*)) kapsamalı: " + k)

    async def test_statik_dosyalar_ve_surum_grubu(self):
        r = await self.c.get("/ofis.js")
        self.assertEqual((r.status, r.content_type), (200, "text/javascript"))
        self.assertIn("OF-SAF-BAS", await r.text())
        r = await self.c.get("/ofis.css")
        self.assertEqual((r.status, r.content_type), (200, "text/css"))
        self.assertEqual(r.headers["Cache-Control"], "private, no-cache", "ETag ile doğrulanır (2026-12-10; test_panel_duzen)")
        for ad in ("ofis.js", "ofis.css"):
            self.assertIn(ad, panel.STATIK_GRUPLARI["konsol"], "sayfa sürüm özeti yeni dosyaları da kapsar")
        html = await (await self.c.get("/")).text()
        self.assertIn('<script type="module" src="ofis.js"></script>', html)
        self.assertIn('<link rel="stylesheet" href="/ofis.css">', html)


if __name__ == "__main__":
    if sys.platform == "win32":
        import asyncio
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    unittest.main()
