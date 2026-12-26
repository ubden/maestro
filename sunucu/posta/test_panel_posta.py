# -*- coding: utf-8 -*-
"""Panelin posta uçları (sunucu/pi/panel/panel.py): aiohttp sınama sunucusuyla, iç yardımcı taklit edilerek.
Ağ ve Graph kullanılmaz. Gerekir: aiohttp (panelin kendi bağımlılığı).

Çalıştırma:  python -m unittest test_panel_posta -v   (sunucu/posta içinde)
"""
import asyncio
import json
import os
import shutil
import sys
import tempfile
import unittest

BURA = os.path.dirname(os.path.abspath(__file__))
os.environ["MAESTRO_POSTA_KOK"] = BURA
sys.path.insert(0, BURA)
sys.path.insert(0, os.path.join(BURA, "..", "pi", "panel"))
from aiohttp.test_utils import TestClient, TestServer  # noqa: E402

import cf_erisim  # noqa: E402
import panel  # noqa: E402
from test_onay import AUD, TAKIM, TEST_D, jwks, jwt_uret  # noqa: E402

TID = "t_0123456789"
OZET = "ab" * 32
YENI_OZET = "cd" * 32
ANAHTAR = "yerel-anahtar-sinama"


def onizleme(ozet=OZET, **ek):
    return dict({"tid": TID, "ozet": ozet, "durum": "bekliyor", "konu": "Teklif", "kime": ["a@ornek.com"], "bilgi": [], "gizli": [],
                 "gonderen": "sahip@ornek.com", "ekler": [], "uyarilar": ["Kiracı dışı alıcı"], "html": "<div>güvenli önizleme %s</div>" % ozet[:4]}, **ek)


class SahteWS:
    def __init__(self):
        self.olaylar = []

    async def send_str(self, s):
        self.olaylar.append(json.loads(s))


class PanelPostaSinamalari(unittest.IsolatedAsyncioTestCase):
    if os.name == "nt":                     # Windows'ta aiodns seçici döngü ister (Pi'de gerekmez)
        loop_factory = asyncio.SelectorEventLoop

    async def asyncSetUp(self):
        self.dizin = tempfile.mkdtemp(prefix="panel-posta-")
        self.addCleanup(shutil.rmtree, self.dizin, ignore_errors=True)
        os.environ["MAESTRO_POSTA_VERI"] = self.dizin
        os.makedirs(os.path.join(self.dizin, "taslaklar"))
        self.ayar = {"MAESTRO_CF_TAKIM": TAKIM, "MAESTRO_CF_AUD": AUD, "MAESTRO_SAHIP_EPOSTA": "Sahip@Ornek.com"}
        self.ayar["MAESTRO_GIRIS_DENETIM"] = "uyar"  # giriş kapısı test_panel_giris'te; burada uçların kendi kapısı sınanıyor
        self.cagrilar, self.sonuclar = [], {"yayinla": {"tamam": True, "durum": "bekliyor", "onizleme": onizleme(), "slack": {"durum": "gonderildi"}}}
        anahtarlar = cf_erisim.anahtarlar_coz(jwks())

        def yama(ad, deger):
            eski = getattr(panel, ad)
            setattr(panel, ad, deger)
            self.addCleanup(setattr, panel, ad, eski)

        async def cf_anahtarlar(takim, yenile=False):
            return anahtarlar

        async def yardimci(*arg, **kw):
            self.cagrilar.append(arg)
            s = self.sonuclar.get(arg[0])
            return (await s(*arg)) if callable(s) else s

        yama("yerel_anahtar", lambda: ANAHTAR)
        yama("ops_env", lambda: dict(self.ayar))
        yama("cf_anahtarlar", cf_anahtarlar)
        yama("posta_yardimci", yardimci)
        panel.POSTA.clear()
        panel.POSTA_ISLENEN.clear()
        panel.OTURUM.baglantilar.clear()
        panel.OTURUM.gecmis.clear()
        self.ws = SahteWS()
        panel.OTURUM.baglantilar.add(self.ws)
        app = panel.uygulama()
        app.on_startup.remove(panel.basla)
        app.on_cleanup.remove(panel.bitir)
        self.c = TestClient(TestServer(app))
        await self.c.start_server()
        self.addAsyncCleanup(self.c.close)
        self.kaynak = "http://" + str(self.c.make_url("/")).split("://", 1)[1].rstrip("/")

    def olaylar(self, t):
        return [o for o in self.ws.olaylar if o.get("t") == t]

    async def yerel(self, yol, govde, **baslik):
        h = {"X-Maestro-Yerel": ANAHTAR}
        h.update(baslik)
        return await self.c.post(yol, json=govde, headers=h)

    def tarayici(self, belirtec=None, **degisen):
        h = {"Origin": self.kaynak, "X-Maestro-Posta": "1", "Cf-Ray": "8e1f2a3b4c5d6e7f-IST", "Sec-Fetch-Site": "same-origin",
             "Cf-Access-Jwt-Assertion": belirtec if belirtec is not None else jwt_uret(email="sahip@ornek.com")}
        h.update(degisen)
        return {k: v for k, v in h.items() if v is not None}

    async def onay(self, govde=None, **baslik):
        return await self.c.post("/api/posta/onay", json=govde or {"tid": TID, "ozet": OZET, "islem": "gonder"}, headers=self.tarayici(**baslik))

    async def yayinla(self):
        r = await self.yerel("/api/posta/yayinla", {"tid": TID})
        self.assertEqual(r.status, 200, await r.text())
        return await r.json()

    # ------------------------------------------------------------------ yerel yayın ucu
    async def test_yayin_yalniz_yerel_ve_yalniz_tid(self):
        for baslik in ({"X-Maestro-Yerel": "yanlis"}, {"X-Maestro-Yerel": ANAHTAR, "Cf-Ray": "x"}, {"X-Maestro-Yerel": ANAHTAR, "Cf-Connecting-Ip": "1.2.3.4"}):
            r = await self.c.post("/api/posta/yayinla", json={"tid": TID}, headers=baslik)
            self.assertEqual(r.status, 403)
        r = await self.c.post("/api/posta/yayinla", json={"tid": TID})
        self.assertEqual(r.status, 403)
        r = await self.yerel("/api/posta/yayinla", {"tid": "../x"})
        self.assertEqual(r.status, 400)
        self.assertEqual(self.cagrilar, [])
        self.ayar["MAESTRO_SLACK_SAHIP"] = "U0ORNEK0001"
        # gövdede içerik gönderilse de kullanılmaz: önizleme yalnız iç yardımcıdan gelir
        r = await self.yerel("/api/posta/yayinla", {"tid": TID, "onizleme": onizleme(html="<script>sahte</script>", ozet="ee" * 32), "html": "sahte"})
        j = await r.json()
        self.assertEqual((r.status, j["tamam"], j["ozet"], j["uyari_sayisi"], j["slack"]["durum"]), (200, True, OZET, 1, "gonderildi"))
        self.assertEqual(self.cagrilar, [("yayinla", TID, "--sahip", "U0ORNEK0001")])
        self.assertEqual(panel.POSTA[TID]["html"], onizleme()["html"])
        self.assertEqual(panel.POSTA[TID]["ozet"], OZET)
        ac = self.olaylar("posta_ac")
        self.assertEqual(len(ac), 1)
        self.assertEqual((ac[0]["p"]["tid"], ac[0]["p"]["durum"], ac[0]["p"]["surum"]), (TID, "bekliyor", 1))
        self.assertNotIn("posta_ac", [o.get("t") for o in panel.OTURUM.gecmis], "önizleme olayı geçmişe yazılmaz")
        # yeniden yayın aynı pencereyi günceller
        self.sonuclar["yayinla"] = {"tamam": True, "onizleme": onizleme(YENI_OZET), "slack": {"durum": "guncellendi"}}
        await self.yayinla()
        self.assertEqual((len(panel.POSTA), panel.POSTA[TID]["ozet"], panel.POSTA[TID]["surum"]), (1, YENI_OZET, 2))
        # yardımcı başarısızsa açılmaz
        self.sonuclar["yayinla"] = {"tamam": False, "durum": "hata", "hata": {"kod": "durum_uygun_degil", "mesaj": "gönderilmiş"}}
        r = await self.yerel("/api/posta/yayinla", {"tid": "t_1111111111"})
        self.assertEqual((r.status, (await r.json())["neden"]), (502, "gönderilmiş"))
        self.assertNotIn("t_1111111111", panel.POSTA)

    async def test_yeni_baglanan_tarayici_acik_onizlemeleri_alir(self):
        await self.yayinla()
        async with self.c.ws_connect("/ws") as ws:
            gelen = []
            for _ in range(4):
                gelen.append(json.loads((await ws.receive(timeout=5)).data))
        liste = next(o for o in gelen if o["t"] == "posta_liste")
        self.assertEqual([p["tid"] for p in liste["liste"]], [TID])
        r = await self.c.get("/posta.js")
        self.assertEqual(r.status, 200)
        self.assertIn("maestro-posta", await r.text())

    # ------------------------------------------------------------------ tarayıcı onay ucu: kapı
    async def test_onay_kapisi(self):
        await self.yayinla()
        durumlar = {
            "yerel anahtar taşıyan istek (geçerli belirteçle bile)": {"X-Maestro-Yerel": ANAHTAR},
            "yanlış yerel anahtar da": {"X-Maestro-Yerel": "x"},
            "Origin yok": {"Origin": None},
            "başka kaynak": {"Origin": "https://kotu.example"},
            "çerçeveden (Origin null)": {"Origin": "null"},
            "çapraz site": {"Sec-Fetch-Site": "cross-site"},
            "özel başlık yok": {"X-Maestro-Posta": None},
            "Cf-Ray yok (tünel dışı)": {"Cf-Ray": None},
            "belirteç yok, yalnız e-posta başlığı": {"Cf-Access-Jwt-Assertion": None, "Cf-Access-Authenticated-User-Email": "sahip@ornek.com"},
            "sahte imza": {"Cf-Access-Jwt-Assertion": jwt_uret(d=TEST_D - 2)},
            "süresi dolmuş": {"Cf-Access-Jwt-Assertion": jwt_uret(exp=1)},
            "başka uygulama": {"Cf-Access-Jwt-Assertion": jwt_uret(aud=["b" * 64])},
            "başka kişi": {"Cf-Access-Jwt-Assertion": jwt_uret(email="baskasi@ornek.com")},
        }
        for ad, baslik in durumlar.items():
            with self.subTest(ad):
                r = await self.onay(**baslik)
                self.assertEqual(r.status, 403, ad)
        self.ayar.pop("MAESTRO_CF_AUD")
        r = await self.onay()
        self.assertEqual(r.status, 403)
        self.assertIn("yapılandırılmamış", (await r.json())["neden"])
        self.assertEqual([c for c in self.cagrilar if c[0] != "yayinla"], [], "kapıdan geçmeyen hiçbir istek yardımcıyı çalıştırmaz")
        self.assertEqual(panel.POSTA[TID]["durum"], "bekliyor")

    # ------------------------------------------------------------------ tarayıcı onay ucu: akış
    async def test_gonder(self):
        await self.yayinla()
        self.sonuclar["gonder"] = {"tamam": True, "durum": "gonderildi", "not": "Gönderildi · 14:32", "slack": {"durum": "guncellendi"}}
        r = await self.onay()
        j = await r.json()
        self.assertEqual((r.status, j["durum"], j["not"]), (200, "gonderildi", "Gönderildi · 14:32"))
        self.assertEqual(self.cagrilar[-1], ("gonder", TID, OZET, "konsol:sahip@ornek.com"))
        self.assertEqual([(o["durum"], o["not"]) for o in self.olaylar("posta_durum")], [("gonderiliyor", ""), ("gonderildi", "Gönderildi · 14:32")])
        self.assertEqual(panel.POSTA[TID]["durum"], "gonderildi")
        sis = [o["metin"] for o in panel.OTURUM.gecmis if o.get("t") == "sistem_mesaj"]
        self.assertEqual(len(sis), 1)
        self.assertIn("E-posta gönderildi · %s · konsol" % TID, sis[0])
        self.assertNotIn("Teklif", sis[0], "konu oturuma yazılmaz")
        n = len(self.cagrilar)
        r = await self.onay()                                               # bitmiş önizlemeye ikinci tıklama
        self.assertEqual((r.status, len(self.cagrilar)), (409, n))

    async def test_gosterilen_ozet_eskiyse_gonderilmez(self):
        await self.yayinla()
        r = await self.onay({"tid": TID, "ozet": YENI_OZET, "islem": "gonder"})
        self.assertEqual((r.status, (await r.json())["durum"]), (409, "degisti"))
        self.assertEqual([c[0] for c in self.cagrilar], ["yayinla"])
        r = await self.onay({"tid": "t_9999999999", "ozet": OZET, "islem": "gonder"})
        self.assertEqual(r.status, 404)
        r = await self.onay({"tid": TID, "ozet": OZET, "islem": "onayla"})
        self.assertEqual(r.status, 404)

    async def test_yardimci_taslak_degisti_derse_yeni_onizleme_acilir(self):
        await self.yayinla()
        self.sonuclar["gonder"] = {"tamam": False, "durum": "degisti", "not": "Taslak değişti, yeni önizlemeye bakın",
                                   "onizleme": onizleme(YENI_OZET), "hata": {"kod": "ozet_uyusmuyor", "mesaj": "Taslak değişti"}}
        r = await self.onay()
        self.assertEqual((await r.json())["durum"], "degisti")
        p = panel.POSTA[TID]
        self.assertEqual((p["ozet"], p["durum"], p["surum"], p["not"]), (YENI_OZET, "bekliyor", 2, "Taslak değişti, yeni önizlemeye bakın"))
        self.assertEqual(self.olaylar("posta_ac")[-1]["p"]["ozet"], YENI_OZET)

    async def test_cift_tiklama_tek_islem(self):
        await self.yayinla()
        birak = asyncio.Event()

        async def gonder(*arg):
            await birak.wait()
            return {"tamam": True, "durum": "gonderildi", "not": "Gönderildi · 14:32"}
        self.sonuclar["gonder"] = gonder
        ilk = asyncio.ensure_future(self.onay())
        for _ in range(200):
            if any(c[0] == "gonder" for c in self.cagrilar):
                break
            await asyncio.sleep(0.01)
        ikinci = await self.onay()
        self.assertEqual(ikinci.status, 409)
        self.assertIn("işlem sürüyor", (await ikinci.json())["neden"])
        vazgec = await self.onay({"tid": TID, "ozet": OZET, "islem": "vazgec"})
        self.assertEqual(vazgec.status, 409)
        birak.set()
        r = await ilk
        self.assertEqual(r.status, 200)
        self.assertEqual(sum(1 for c in self.cagrilar if c[0] in ("gonder", "vazgec")), 1)

    async def test_vazgec_ve_mesgul(self):
        await self.yayinla()
        self.sonuclar["vazgec"] = {"tamam": False, "durum": "mesgul", "hata": {"kod": "mesgul", "mesaj": "başka işlem sürüyor"}}
        r = await self.onay({"tid": TID, "islem": "vazgec"})
        self.assertEqual(((await r.json())["durum"], panel.POSTA[TID]["durum"]), ("mesgul", "bekliyor"))
        self.assertEqual(self.cagrilar[-1], ("vazgec", TID, "konsol:sahip@ornek.com"))
        self.sonuclar["vazgec"] = {"tamam": True, "durum": "vazgecildi", "not": "Vazgeçildi · 14:33"}
        r = await self.onay({"tid": TID, "islem": "vazgec"})
        self.assertEqual(panel.POSTA[TID]["durum"], "vazgecildi")

    # ------------------------------------------------------------------ slack.py'nin durum bildirimi
    def kayit(self, **alan):
        with open(os.path.join(self.dizin, "taslaklar", TID + ".json"), "w", encoding="utf-8") as d:
            json.dump(dict({"tid": TID, "durum": "bekliyor", "ozet": OZET}, **alan), d)

    async def test_yenile(self):
        await self.yayinla()
        r = await self.c.post("/api/posta/yenile", json={"tid": TID, "durum": "gonderildi"})
        self.assertEqual(r.status, 403)
        self.kayit()
        r = await self.yerel("/api/posta/yenile", {"tid": TID, "durum": "gonderildi", "not": "Gönderildi · 14:40"})
        self.assertEqual(panel.POSTA[TID]["durum"], "bekliyor", "kayıt gönderildi demiyorsa iddiaya inanılmaz")
        await self.yerel("/api/posta/yenile", {"tid": TID, "durum": "gonderiliyor"})
        self.assertEqual(panel.POSTA[TID]["durum"], "gonderiliyor")
        self.kayit(durum="gonderildi")
        await self.yerel("/api/posta/yenile", {"tid": TID, "durum": "gonderildi", "not": "Gönderildi · 14:40"})
        self.assertEqual((panel.POSTA[TID]["durum"], panel.POSTA[TID]["not"]), ("gonderildi", "Gönderildi · 14:40"))
        self.assertIn("slack", [o["metin"] for o in panel.OTURUM.gecmis if o.get("t") == "sistem_mesaj"][-1])
        r = await self.yerel("/api/posta/yenile", {"tid": "t_2222222222", "durum": "gonderildi"})
        self.assertEqual((await r.json())["konsol"], False)

    async def test_yenile_taslak_degistiyse_icerigi_yardimci_hesaplar(self):
        await self.yayinla()
        self.kayit(ozet=YENI_OZET)
        self.sonuclar["yayinla"] = {"tamam": True, "onizleme": onizleme(YENI_OZET), "slack": {"durum": "kapali"}}
        await self.yerel("/api/posta/yenile", {"tid": TID, "durum": "degisti", "onizleme": onizleme("ee" * 32, html="sahte")})
        self.assertEqual(self.cagrilar[-1], ("yayinla", TID, "--slack-yok"))
        self.assertEqual((panel.POSTA[TID]["ozet"], panel.POSTA[TID]["html"]), (YENI_OZET, onizleme(YENI_OZET)["html"]))

    async def test_kapat(self):
        await self.yayinla()
        r = await self.c.post("/api/posta/kapat", json={"tid": TID}, headers={"Origin": "https://kotu.example"})
        self.assertEqual(r.status, 403)
        r = await self.c.post("/api/posta/kapat", json={"tid": TID}, headers={"Origin": self.kaynak})
        self.assertEqual(r.status, 200)
        self.assertNotIn(TID, panel.POSTA)
        self.assertEqual(self.olaylar("posta_kapat"), [{"t": "posta_kapat", "tid": TID}])

    async def test_her_zaman_sor(self):
        for komut in ("maestro-secret run --env S=ubden/maestro/POSTA_CLIENT_SECRET -- python3 x.py",
                      "python3 /usr/local/lib/maestro/posta/ic_onay.py gonder t_0123456789 ab konsol:x",
                      "curl -X POST http://127.0.0.1:8081/api/posta/onay", "python3 -c 'import posta; posta.gonder(t)'",
                      "maestro-secret run --env T=ubden/slack/BOT_TOKEN -- sh"):
            self.assertTrue(panel.HER_ZAMAN_SOR.search(komut), komut)
        for komut in ("maestro-mail taslak sahip@ornek.com --kime a@b.c --govde x", "maestro-mail onizle t_0123456789 --yayinla", "ls"):
            self.assertFalse(panel.HER_ZAMAN_SOR.search(komut), komut)


if __name__ == "__main__":
    unittest.main(verbosity=2)
