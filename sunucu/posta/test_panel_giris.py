# -*- coding: utf-8 -*-
"""Panelin giriş kapısı (panel.giris_katmani): Host izin listesi, Cloudflare Access belirteci, geçiş kipi (uyar), belirteç ve anahtar
belleği, bildirim aboneliğinin uç listesi. Cihazdaki bütün yerel çağıranlar tek tek sayılır ve kapıdan geçtikleri gösterilir.
Ağ kullanılmaz; belirteç test_onay'ın sınama anahtarıyla imzalıdır.

Çalıştırma:  python -m unittest test_panel_giris -v   (sunucu/posta içinde)
"""
import asyncio
import json
import os
import re
import time
import unittest

import aiohttp

import test_panel_onay as t                                 # yolları ve panel modülünü kurar
from test_panel_onay import ANAHTAR, PanelOnayTemel, panel
from test_onay import TEST_D, jwks, jwt_uret

ADRES = "maestro.ornek.com"
TUNEL = {"Cf-Ray": "8e1f2a3b4c5d6e7f-IST", "Cf-Connecting-Ip": "203.0.113.7", "Cdn-Loop": "cloudflare"}
PI = os.path.join(t.BURA, "..", "pi")

# Cihazın içinden panele giden her çağrı: (dosya, yöntem, yol). Başlıklar aşağıda: yerel anahtar, Cf-* yok, Host 127.0.0.1:8081.
YEREL_CAGRILAR = [
    ("bin/maestro-bildir", "POST", "/api/bildir"),
    ("bin/maestro-gorev", "POST", "/api/gorev"),
    ("bin/maestro-goster", "POST", "/api/pencere"),
    ("bin/maestro-kart", "POST", "/api/kart"),
    ("bin/maestro-masa", "POST", "/api/masa-komut"),
    ("bin/maestro-mcp", "POST", "/api/mcp"),
    ("bin/maestro-ogren", "POST", "/api/masa-kayit"),
    ("bin/maestro-parti", "POST", "/api/parti"),
    ("bin/maestro-ses-ucu", "POST", "/api/ses-ucu"),
    ("bin/maestro-tv-kamera", "POST", "/api/tv-kamera"),
    ("bin/maestro-tv-nobet", "POST", "/api/tv-nobet"),
    ("bin/maestro-tv-pano", "POST", "/api/tv-pano"),
    ("calisma-alani/bin/maestro-oto-onay", "WS", "/ws"),
    ("lib/senaryo.py", "WS", "/ws"),
    ("lib/bekci.py", "GET", "/saglik"),
    ("lib/guncelle.py", "GET", "/saglik"),
    ("lib/kanarya.py", "GET", "/saglik"),
    ("lib/rutin.py", "POST", "/api/ses-ucu"),
    ("lib/rutin.py", "POST", "/api/rutin/tur"),
    ("slack/slack.py", "POST", "/api/slack/tur"),
    ("slack/slack.py", "GET", "/api/onay-slack/akis"),
    ("slack/slack.py", "POST", "/api/onay-slack/karar"),
    ("slack/slack.py", "POST", "/api/posta/yenile"),
    ("../posta/maestro_mail.py", "POST", "/api/posta/yayinla"),
]
# Merkezin masa vekili (masa tüneli: Ana PC penceresi, SENSEI, televizyon): Host 127.0.0.1:8081, masa kimliği + yerel anahtar.
MASA_CAGRILARI = [("GET", "/"), ("GET", "/konsol.js"), ("GET", "/masa/ayar"), ("GET", "/masa/tv"), ("GET", "/masa/tv.js"),
                  ("GET", "/api/durum"), ("POST", "/api/stt-token"), ("WS", "/ws")]


class GirisTemel(PanelOnayTemel):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        del self.ayar["MAESTRO_GIRIS_DENETIM"]                    # varsayılan: zorunlu
        self.ayar["MAESTRO_KONSOL_ADRES"] = "baska.ornek.com, %s" % ADRES.upper()
        panel._ERISIM_BELLEK.clear()
        panel._GIRIS_GUNLUK.clear()

    def basliklar(self, host=ADRES, belirtec=None, **ek):
        h = dict(TUNEL, Host=host, **ek)
        if belirtec is not None:
            h["Cf-Access-Jwt-Assertion"] = belirtec
        return h

    async def iste(self, yontem, yol, h):
        """(HTTP durumu, giriş kapısı kesti mi)"""
        if yontem == "WS":
            try:
                ws = await self.c.ws_connect(yol, headers=h)
            except aiohttp.WSServerHandshakeError as e:
                return e.status, e.status == 403
            await ws.close()
            return 101, False
        r = await self.c.request(yontem, yol, headers=h, allow_redirects=False, **({"json": {}} if yontem == "POST" else {}))
        if yol.startswith("/api/onay-slack/akis"):
            r.close()
            return r.status, False
        metin = await r.text()
        return r.status, r.status == 403 and ('"hata": "giris"' in metin or "Oturum doğrulanamadı" in metin)


class Kapi(GirisTemel):
    YOLLAR = [("GET", "/"), ("GET", "/konsol.js"), ("GET", "/api/ayar"), ("GET", "/api/durum"), ("GET", "/gelen/x"), ("GET", "/api/push-anahtar"),
              ("GET", "/api/ag/ajanlar"), ("GET", "/muzik/parti/x"), ("GET", "/masa/ayar"), ("GET", "/kt/gor-video.js"), ("GET", "/yok"),
              ("POST", "/api/yukle"), ("POST", "/api/stt-token"), ("POST", "/api/onay"), ("POST", "/api/pencere-kapat"), ("WS", "/ws")]

    async def test_yabanci_host_her_ucta_403(self):
        gecerli = jwt_uret(email="sahip@ornek.com")
        for host in ("kotu.example.com", "kotu.example.com:8081", "maestro.ornek.com.kotu.example.com", "192.0.2.5", "localhost.kotu.example.com", ""):
            for yontem, yol in self.YOLLAR + [("GET", "/pwa/simge.png"), ("GET", "/paylas/x"), ("GET", "/saglik")]:
                for ad, h in (("tünelsiz", {"Host": host}), ("tünel başlıklı", self.basliklar(host)), ("geçerli belirteçli", self.basliklar(host, gecerli))):
                    with self.subTest(host=host, yol=yol, istek=ad):
                        self.assertEqual(await self.iste(yontem, yol, h), (403, True))

    async def test_yerel_host_tunelsiz_bugunku_gibi(self):
        for host in ("127.0.0.1:8081", "localhost:8081", "LOCALHOST", "[::1]:8081"):
            for yontem, yol in self.YOLLAR:
                with self.subTest(host=host, yol=yol):
                    self.assertFalse((await self.iste(yontem, yol, {"Host": host}))[1])
        self.ayar.clear()                                    # hiç ayar yokken de yerel istek çalışır
        self.assertEqual((await self.iste("GET", "/", {"Host": "127.0.0.1:8081"}))[0], 200)

    async def test_konsol_adi_gecerli_belirtecle_gecer(self):
        for host in (ADRES, ADRES + ":443", "MAESTRO.ornek.com", "baska.ornek.com"):
            for yontem, yol in self.YOLLAR:
                with self.subTest(host=host, yol=yol):
                    durum, kesildi = await self.iste(yontem, yol, self.basliklar(host, jwt_uret(email="Sahip@ornek.com")))
                    self.assertFalse(kesildi)
        self.assertEqual((await self.iste("GET", "/", self.basliklar(belirtec=jwt_uret(email="sahip@ornek.com"))))[0], 200)

    async def test_gecersiz_belirtec_403_acik_yollar_gecer(self):
        durumlar = {"belirteç yok": None, "sahte imza": jwt_uret(d=TEST_D - 2), "başka uygulama": jwt_uret(aud=["b" * 64]),
                    "başka kişi": jwt_uret(email="baskasi@ornek.com"), "süresi dolmuş": jwt_uret(exp=int(time.time()) - 3600), "çöp": "a.b.c"}
        for host in (ADRES, "127.0.0.1:8081"):               # yerel ad + tünel başlığı da tünel isteğidir
            for ad, belirtec in durumlar.items():
                for yontem, yol in self.YOLLAR:
                    with self.subTest(host=host, durum=ad, yol=yol):
                        self.assertEqual(await self.iste(yontem, yol, self.basliklar(host, belirtec)), (403, True))
                for yol in ("/pwa/manifest.webmanifest", "/paylas/yok"):
                    self.assertFalse((await self.iste("GET", yol, self.basliklar(host, belirtec)))[1], yol)
        for tek in TUNEL:                                    # başlıklardan biri yeter
            self.assertEqual(await self.iste("GET", "/api/ayar", {"Host": "127.0.0.1:8081", tek: "x"}), (403, True))
        self.assertEqual(await self.iste("GET", "/api/ayar", {"Host": ADRES}), (403, True))   # konsol adı, tünel başlığı yok: yine belirteç ister

    async def test_ayar_eksikse_kapali(self):
        gecerli = jwt_uret(email="sahip@ornek.com")
        for eksik in ("MAESTRO_CF_TAKIM", "MAESTRO_CF_AUD", "MAESTRO_SAHIP_EPOSTA", "MAESTRO_KONSOL_ADRES"):
            with self.subTest(eksik):
                eski = self.ayar.pop(eksik)
                self.assertEqual(await self.iste("GET", "/api/ayar", self.basliklar(belirtec=gecerli)), (403, True))
                self.ayar[eksik] = eski
        self.assertFalse((await self.iste("GET", "/api/ayar", self.basliklar(belirtec=gecerli)))[1])
        for kip in ("", "zorunlu", "0", "kapali", "uyarı"):  # bilinmeyen değer geçiş kipi sayılmaz
            self.ayar["MAESTRO_GIRIS_DENETIM"] = kip
            self.assertEqual(await self.iste("GET", "/api/ayar", self.basliklar()), (403, True), kip)

    async def test_sahip_listesi_ve_sayfa_metni(self):
        self.ayar["MAESTRO_SAHIP_EPOSTA"] = "Sahip@Ornek.com, ikinci@ornek.com"
        for eposta, kesilir in (("sahip@ornek.com", False), ("ikinci@ornek.com", False), ("baskasi@ornek.com", True)):
            self.assertEqual((await self.iste("GET", "/", self.basliklar(belirtec=jwt_uret(email=eposta))))[1], kesilir, eposta)
        r = await self.c.get("/", headers=self.basliklar())
        self.assertEqual((r.status, r.content_type, r.headers["Cache-Control"]), (403, "text/html", "no-store"))
        self.assertIn("Oturum doğrulanamadı", await r.text())
        r = await self.c.get("/api/ayar", headers=self.basliklar())
        self.assertEqual(await r.json(), {"hata": "giris", "neden": "Oturum doğrulanamadı; sayfayı yenileyin."})

    async def test_uyar_kipi_gecirir_ve_gunluge_yazar(self):
        self.ayar["MAESTRO_GIRIS_DENETIM"] = "uyar"
        with self.assertLogs("maestro.panel", "WARNING") as g:
            self.assertEqual(await self.iste("GET", "/", self.basliklar()), (200, False))
            for _ in range(3):
                self.assertFalse((await self.iste("GET", "/gelen/gizli-dosya.png", self.basliklar()))[1])
            self.assertFalse((await self.iste("GET", "/", self.basliklar("yazim-hatasi.ornek.com")))[1])   # yanlış yazılmış ayar kilitlemez
        self.assertEqual(len(g.output), 3, g.output)         # aynı uç, neden ve istemci bir kez
        self.assertIn("/gelen/{ad}", g.output[1])
        self.assertNotIn("gizli-dosya", "".join(g.output))
        self.assertIn("MAESTRO_KONSOL_ADRES", g.output[2])
        self.assertEqual(await self.iste("GET", "/api/durum", {"Host": "kotu.example.com"}), (403, True))   # DNS rebinding: tünelden gelmez, kip gevşetmez
        # uçların kendi kapıları uyar kipinde de durur
        r = await self.c.post("/api/posta/onay", json={}, headers=self.basliklar(Origin="https://" + ADRES, **{"X-Maestro-Posta": "1"}))
        self.assertEqual(r.status, 403)
        self.assertIn("belirteci geçersiz", (await r.json())["neden"])


class YerelCagrilar(GirisTemel):
    async def test_her_yerel_cagri_kapidan_gecer(self):
        h = {"Host": "127.0.0.1:8081", "X-Maestro-Yerel": ANAHTAR}

        async def cagri(*a, **k):                            # uçlar iş yapmasın: yalnız kapı sınanıyor
            return {"tamam": False, "durum": "hata"}
        self.yama("posta_yardimci", cagri)
        uclar = {(r.method, r.resource.canonical) for r in panel.uygulama().router.routes() if r.resource is not None}
        for dosya, yontem, yol in YEREL_CAGRILAR:
            with self.subTest(dosya=dosya, yol=yol):
                durum, kesildi = await self.iste(yontem, yol, h)
                self.assertFalse(kesildi)
                self.assertNotEqual(durum, 403, "uç yerel anahtarı kabul ediyor")
                self.assertIn(("GET" if yontem == "WS" else yontem, yol), uclar)

    async def test_yerel_uclar_anahtarsiz_kapali(self):
        """Komutların uçları tek denetimden geçer: anahtarsız, yanlış anahtarlı, tünelden ya da tarayıcıdan gelen istek 403; anahtar
        dosyası boş ya da bozuksa boş başlık anahtar yerine geçmez."""
        uclar = ("/api/mcp", "/api/parti", "/api/pencere", "/api/bildir", "/api/posta/yayinla", "/api/posta/yenile", "/api/rutin/tur")
        dogru = {"X-Maestro-Yerel": ANAHTAR}
        for yol in uclar:
            for ad, h in (("yok", {}), ("yanlış", {"X-Maestro-Yerel": "x" * 48}), ("tarayıcı", dict(dogru, Origin="http://127.0.0.1:8081")),
                          ("tünel", dict(dogru, **{"Cdn-Loop": "cloudflare"}))):
                with self.subTest(uc=yol, istek=ad):
                    r = await self.c.post(yol, json={}, headers=dict(h, Host="127.0.0.1:8081"))
                    self.assertEqual(r.status, 403)
        for bozuk in ("", "kisa"):
            self.yama("yerel_anahtar", lambda b=bozuk: b)
            for yol in uclar:
                with self.subTest(uc=yol, dosya=bozuk):
                    r = await self.c.post(yol, json={}, headers={"X-Maestro-Yerel": bozuk, "Host": "127.0.0.1:8081"})
                    self.assertEqual(r.status, 403)

    async def test_masa_tuneli_kapidan_gecer(self):
        self.yama("ajan_izinleri", lambda ajan: dict(masa=True))
        h = {"Host": "127.0.0.1:8081", "X-Maestro-Yerel": ANAHTAR, "X-Maestro-Masa": "aj_0123456789ab", "X-Maestro-Masa-Oturum": "2"}
        for yontem, yol in MASA_CAGRILARI:
            with self.subTest(yol=yol):
                durum, kesildi = await self.iste(yontem, yol, h)
                self.assertFalse(kesildi)
                self.assertNotIn(durum, (403, 404))

    def test_liste_tam(self):
        """Paneli arayan yeni bir betik bu listeye de yazılır; adresi yerel addan başkası olamaz."""
        bulunan = set()
        for kok, altlar, adlar in os.walk(PI):
            altlar[:] = [a for a in altlar if a not in ("panel", "node_modules", "__pycache__", "systemd")]
            for ad in adlar:
                if ad.startswith("test_") or ad.endswith((".md", ".json", ".test.mjs")) or ad == "kur.sh":     # kur.sh adresi yalnız ekrana yazar
                    continue
                with open(os.path.join(kok, ad), encoding="utf-8", errors="replace") as f:
                    adresler = re.findall(r"(?:https?|wss?)://([^/\s\"']*):8081", f.read())
                if adresler:
                    self.assertEqual(set(adresler), {"127.0.0.1"}, ad)
                    bulunan.add(os.path.relpath(os.path.join(kok, ad), PI).replace(os.sep, "/"))
        self.assertEqual(sorted(bulunan), sorted({d for d, _, _ in YEREL_CAGRILAR if not d.startswith("..")}))
        with open(os.path.join(t.BURA, "maestro_mail.py"), encoding="utf-8") as f:
            self.assertIn('PANEL = "http://127.0.0.1:8081"', f.read())


class Bellek(GirisTemel):
    async def test_dogrulanan_belirtec_bellekte_exp_e_kadar(self):
        n = []
        gercek = panel.posta_modul("cf_erisim").dogrula

        def say(*a, **k):
            n.append(1)
            return gercek(*a, **k)
        cf = panel.posta_modul("cf_erisim")
        cf.dogrula = say
        self.addCleanup(setattr, cf, "dogrula", gercek)
        belirtec = jwt_uret(email="sahip@ornek.com")
        for _ in range(5):
            self.assertIsNotNone((await panel.erisim_cekirdek(belirtec))[0])
        self.assertEqual(len(n), 1)
        self.ayar["MAESTRO_SAHIP_EPOSTA"] = "yeni@ornek.com"  # ayar değişince eski sonuç geçmez
        self.assertEqual(await panel.erisim_cekirdek(belirtec), (None, "yalnız sahibi onaylayabilir"))
        self.ayar["MAESTRO_SAHIP_EPOSTA"] = "sahip@ornek.com"
        kisa = jwt_uret(email="sahip@ornek.com", exp=int(time.time()) + 1)
        self.assertIsNotNone((await panel.erisim_cekirdek(kisa))[0])
        for k in panel._ERISIM_BELLEK:                        # süresi dolan kayıt yeniden doğrulanır
            panel._ERISIM_BELLEK[k] = dict(panel._ERISIM_BELLEK[k], exp=time.time() - 1)
        n.clear()
        await panel.erisim_cekirdek(kisa)
        self.assertEqual(len(n), 1)
        for i in range(12):
            await panel.erisim_cekirdek(jwt_uret(email="sahip@ornek.com", exp=int(time.time()) + 100 + i))
        self.assertLessEqual(len(panel._ERISIM_BELLEK), 8)
        for _ in range(3):                                    # başarısız sonuç saklanmaz
            await panel.erisim_cekirdek("a.b.c")
        self.assertNotIn("a.b.c", str(panel._ERISIM_BELLEK))
        self.assertNotIn(belirtec, str(panel._ERISIM_BELLEK), "belirtecin kendisi bellekte durmaz")


GERCEK_CF_ANAHTARLAR = panel.cf_anahtarlar


class SahteYanit:
    def __init__(self, sunucu):
        self.sunucu, self.status = sunucu, sunucu.durum

    async def __aenter__(self):
        await asyncio.sleep(0.01)
        if self.sunucu.durum == 0:
            raise aiohttp.ClientConnectionError("yok")
        return self

    async def __aexit__(self, *a):
        return False

    async def json(self, content_type=None):
        return self.sunucu.govde


class SahteHTTP:
    def __init__(self, durum=200, govde=None):
        self.durum, self.govde, self.n = durum, jwks() if govde is None else govde, 0

    def get(self, url, **k):
        self.n += 1
        assert url.endswith("/cdn-cgi/access/certs")
        return SahteYanit(self)


class AnahtarSunucusu(GirisTemel):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.yama("cf_anahtarlar", GERCEK_CF_ANAHTARLAR)
        self.yama("_CF", {"anahtar": {}, "zaman": 0, "takim": "", "deneme": 0, "kilit": None})
        self.http = SahteHTTP()
        eski = panel.OTURUM.http
        panel.OTURUM.http = self.http
        self.addCleanup(setattr, panel.OTURUM, "http", eski)

    async def test_sunucu_dusukken_23_saatlik_anahtar_yeter(self):
        belirtec = jwt_uret(email="sahip@ornek.com")
        self.assertEqual((await self.iste("GET", "/", self.basliklar(belirtec=belirtec)))[0], 200)
        self.assertEqual(self.http.n, 1)
        for durum, govde in ((0, None), (500, {}), (200, {"keys": []})):
            with self.subTest(durum=durum):
                self.http.durum, self.http.govde = durum, govde
                panel._CF.update(zaman=time.time() - 23 * 3600, deneme=0)
                panel._ERISIM_BELLEK.clear()
                self.http.n = 0
                self.assertEqual((await self.iste("GET", "/", self.basliklar(belirtec=belirtec)))[0], 200)
                panel._ERISIM_BELLEK.clear()
                self.assertEqual((await self.iste("GET", "/", self.basliklar(belirtec=belirtec)))[0], 200)
                self.assertEqual(self.http.n, 1, "düşen sunucu 30 sn'de bir denenir")
        panel._CF.update(zaman=time.time() - 25 * 3600, deneme=0)
        panel._ERISIM_BELLEK.clear()
        self.assertEqual(await self.iste("GET", "/", self.basliklar(belirtec=belirtec)), (403, True))
        self.assertIn("erişim anahtarları alınamadı", (await panel.erisim_cekirdek(belirtec))[1])

    async def test_ayni_andaki_istekler_tek_cekme_yapar(self):
        belirtec = jwt_uret(email="sahip@ornek.com")
        s = await asyncio.gather(*(panel.erisim_cekirdek(belirtec) for _ in range(20)))
        self.assertTrue(all(x[0] for x in s))
        self.assertEqual(self.http.n, 1)
        self.http.durum = 0                                   # hiç anahtar yokken düşen sunucu: sıradakiler beklemez
        panel._CF.update(anahtar={}, zaman=0, deneme=0)
        panel._ERISIM_BELLEK.clear()
        self.http.n = 0
        s = await asyncio.gather(*(panel.erisim_cekirdek(belirtec) for _ in range(20)))
        self.assertFalse(any(x[0] for x in s))
        self.assertEqual(self.http.n, 1)

    async def test_bilinmeyen_kid_anahtarlari_bir_kez_yeniler(self):
        await panel.erisim_cekirdek(jwt_uret(email="sahip@ornek.com"))
        panel._CF["zaman"] -= 60
        self.assertIn("anahtar_yok", (await panel.erisim_cekirdek(jwt_uret(email="sahip@ornek.com", bas={"kid": "baska"})))[1])
        self.assertEqual(self.http.n, 2)


class BildirimAboneligi(GirisTemel):
    UYGUN = ["https://fcm.googleapis.com/fcm/send/abc", "https://web.push.apple.com/Qabc", "https://wns2-am3p.notify.windows.com/w/?token=x",
             "https://updates.push.services.mozilla.com/wpush/v2/x", "https://fcm.googleapis.com:443/x"]
    UYGUNSUZ = ["https://kotu.example.com/x", "https://fcm.googleapis.com.kotu.example.com/x", "https://kotupush.apple.com/x", "https://127.0.0.1:8085/x",
                "https://fcm.googleapis.com@kotu.example.com/x", "https://a:@fcm.googleapis.com/x", "https://fcm.googleapis.com:8443/x",
                "https://[::1]/x", "https://push.apple.com/x", "https://[bozuk/x"]

    async def test_yalniz_bilinen_bildirim_servisleri(self):
        kayit = []
        self.yama("aboneler", lambda: list(kayit))
        self.yama("aboneleri_yaz", lambda liste: kayit.__setitem__(slice(None), liste))
        for uc in self.UYGUN:
            r = await self.c.post("/api/push-abone", json={"endpoint": uc, "keys": {"p256dh": "p", "auth": "a"}})
            self.assertEqual(r.status, 200, uc)
        self.assertEqual([a["endpoint"] for a in kayit], self.UYGUN)
        for uc in self.UYGUNSUZ:
            r = await self.c.post("/api/push-abone", json={"endpoint": uc, "keys": {"p256dh": "p", "auth": "a"}})
            self.assertEqual((r.status, await r.json()), (400, {"hata": "bilinmeyen bildirim servisi"}), uc)
        self.assertEqual(len(kayit), len(self.UYGUN))
        kayit.append({"endpoint": self.UYGUNSUZ[0], "keys": {}})   # eskiden kaydolmuş yabancı uç silinebilir
        r = await self.c.post("/api/push-sil", json={"endpoint": self.UYGUNSUZ[0], "keys": {}})
        self.assertEqual((r.status, [a["endpoint"] for a in kayit]), (200, self.UYGUN))


if __name__ == "__main__":
    unittest.main()
