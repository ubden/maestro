# -*- coding: utf-8 -*-
"""Grafana panoları televizyonda (TV ikinci aşama; sunucu/pi/panel/tv_pano.py): istek kararı (izinli pano, yol, yöntem),
sorgu ve Zabbix gövdesi denetimi, sayfanın yeniden yazımı (satır içi betik → dış önyükleme betiği, göreli <base>, Live kapalı),
pano adları, hızlı yol sözleri ve aiohttp işleyicisi (sahte Grafana'yla: belirteç yalnız Grafana'ya gider, sayfaya değil).

Çalıştırma:  python -m unittest test_tv_pano -v   (sunucu/posta içinde)
"""
import asyncio
import json
import logging
import os
import sys
import unittest

BURA = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(BURA, "..", "pi", "panel"))
from aiohttp import web  # noqa: E402
from aiohttp.test_utils import TestClient, TestServer  # noqa: E402

import hizli  # noqa: E402
import masa  # noqa: E402
import tv_pano  # noqa: E402

AYAR = {"MAESTRO_TV_GRAFANA_ADRES": "https://pano.ornek.com", "MAESTRO_TV_GRAFANA_PANOLAR": json.dumps([
    {"uid": "ornek-noc-tv", "ad": "Özet", "sozler": ["özet"], "ek": "var-grup=1"}, {"uid": "ornek-noc", "ad": "NOC", "sozler": ["noc", "izleme"]},
    {"uid": "ornek-topoloji", "ad": "Topoloji"}, {"uid": "ornek-duvar", "ad": "Güvenlik duvarı", "sozler": ["duvar"]}, {"uid": "ornek-zabbix", "ad": "Zabbix"}])}
PANOLAR = tv_pano.ayar(AYAR)["panolar"]
GRAFANA_HTML = """<!DOCTYPE html><html><head><base href="/" />
<link rel="stylesheet" href="public/build/grafana.app.css" />
<script nonce="">performance.mark('a');</script></head><body><div id="reactRoot"></div>
<script nonce="">window.grafanaBootData = {settings: {appSubUrl: "", appUrl: "https://pano.ornek.com/", liveEnabled: true}, user: {}};</script>
<script nonce="" src="public/build/app.js" type="module" crossorigin="anonymous"></script></body></html>"""


class Kararlar(unittest.TestCase):
    def test_pano_sayfasi_yalniz_izinli(self):
        self.assertEqual(tv_pano.karar("GET", "/d/ornek-noc-tv", "kiosk", PANOLAR), ("sayfa", "ornek-noc-tv"))
        self.assertEqual(tv_pano.karar("GET", "/d/ornek-noc/genel-bakis", "", PANOLAR), ("sayfa", "ornek-noc"))
        self.assertEqual(tv_pano.karar("GET", "/d/ornek-musteri", "", PANOLAR)[0], "red", "müşteri panosu televizyonda yok")
        self.assertEqual(tv_pano.karar("POST", "/d/ornek-noc", "", PANOLAR)[0], "red")
        self.assertEqual(tv_pano.karar("GET", "/d/ornek-noc", "", ("ornek-noc-tv",))[0], "red", "MAESTRO_TV_GRAFANA_PANOLAR daraltır")

    def test_api_kalibi(self):
        self.assertEqual(tv_pano.karar("GET", "/api/dashboards/uid/ornek-noc", "", PANOLAR)[0], "gec")
        self.assertEqual(tv_pano.karar("GET", "/api/dashboards/uid/ornek-musteri", "", PANOLAR), ("red", "pano_izinli_degil"))
        self.assertEqual(tv_pano.karar("GET", "/apis/dashboard.grafana.app/v1beta1/namespaces/default/dashboards/ornek-noc/dto", "", PANOLAR)[0], "gec")
        self.assertEqual(tv_pano.karar("GET", "/apis/dashboard.grafana.app/v1beta1/namespaces/default/dashboards/baska", "", PANOLAR)[0], "red")
        self.assertEqual(tv_pano.karar("GET", "/api/annotations", "dashboardUID=ornek-musteri&limit=100", PANOLAR)[0], "red")
        self.assertEqual(tv_pano.karar("GET", "/api/annotations", "dashboardUID=ornek-noc&limit=100", PANOLAR)[0], "gec")
        self.assertEqual(tv_pano.karar("GET", "/api/datasources/uid/zabbix", "", PANOLAR)[0], "gec")
        self.assertEqual(tv_pano.karar("GET", "/api/datasources/uid/baska", "", PANOLAR)[0], "red")
        for yol in ("/api/users", "/api/admin/settings", "/api/orgs", "/api/serviceaccounts/search", "/api/folders",
                    "/api/dashboards/db", "/api/datasources", "/profile", "/admin", "/"):
            self.assertEqual(tv_pano.karar("GET", yol, "", PANOLAR)[0], "red", yol)
        self.assertEqual(tv_pano.karar("GET", "/api/search", "query=", PANOLAR)[0], "bos", "arama Grafana'ya gitmez")
        self.assertEqual(tv_pano.karar("GET", "/api/live/ws", "", PANOLAR)[0], "bos", "Live kapalı")

    def test_yazma_yok(self):
        self.assertEqual(tv_pano.karar("POST", "/api/ds/query", "ds_type=x", PANOLAR)[0], "sorgu")
        self.assertEqual(tv_pano.karar("GET", "/api/ds/query", "", PANOLAR)[0], "red")
        for yontem, yol in (("POST", "/api/dashboards/db"), ("DELETE", "/api/dashboards/uid/ornek-noc"), ("PUT", "/api/user/preferences"),
                            ("POST", "/api/annotations"), ("PATCH", "/api/org/preferences"), ("POST", "/api/datasources/uid/zabbix/resources/baska")):
            self.assertEqual(tv_pano.karar(yontem, yol, "", PANOLAR)[0], "red", yol)
        self.assertEqual(tv_pano.karar("POST", "/api/datasources/uid/zabbix/resources/zabbix-api", "", PANOLAR)[0], "zabbix")
        self.assertEqual(tv_pano.karar("POST", "/api/datasources/uid/baska/resources/zabbix-api", "", PANOLAR)[0], "red")
        self.assertEqual(tv_pano.karar("POST", "/api/frontend-metrics", "", PANOLAR)[0], "bos")
        self.assertEqual(tv_pano.karar("GET", "/public/build/app.5d4e.js", "", PANOLAR)[0], "gec")
        self.assertEqual(tv_pano.karar("POST", "/public/build/app.js", "", PANOLAR)[0], "red")
        self.assertEqual(tv_pano.karar("GET", "/public/../api/users", "", PANOLAR)[0], "red")

    def test_govde_denetimi(self):
        iyi = json.dumps({"queries": [{"refId": "A", "datasource": {"type": "alexanderzobnin-zabbix-datasource", "uid": "zabbix"}}]}).encode()
        self.assertEqual(tv_pano.sorgu_denetle(iyi), "")
        self.assertEqual(tv_pano.sorgu_denetle(json.dumps({"queries": [{"datasource": {"uid": "mysql"}}]}).encode()), "veri_kaynagi")
        self.assertEqual(tv_pano.sorgu_denetle(json.dumps({"queries": []}).encode()), "sorgu_sayisi")
        self.assertEqual(tv_pano.sorgu_denetle(json.dumps({"queries": [{"datasource": {"uid": "zabbix"}}] * 41}).encode()), "sorgu_sayisi")
        self.assertEqual(tv_pano.sorgu_denetle(b"bozuk"), "json")
        self.assertEqual(tv_pano.zabbix_denetle(json.dumps({"method": "trigger.get", "params": {}}).encode()), "")
        self.assertEqual(tv_pano.zabbix_denetle(json.dumps({"method": "apiinfo.version"}).encode()), "")
        for y in ("event.acknowledge", "host.update", "script.execute", "", None):
            self.assertEqual(tv_pano.zabbix_denetle(json.dumps({"method": y}).encode()), "zabbix_yontemi", y)


class SayfaYazimi(unittest.TestCase):
    def test_satir_ici_betik_disa_tasinir(self):
        html, ad, boot = tv_pano.sayfa_yaz(GRAFANA_HTML, 2)
        self.assertNotIn("grafanaBootData", html, "satır içi betik kalmadı (vekilin politikası izin vermez)")
        self.assertNotIn('nonce=""', html)
        self.assertIn('<base href="../" />', html, "d/<uid>: kök bir üst dizin")
        self.assertIn('<script src="_maestro/%s.js"></script>' % ad, html)
        self.assertLess(html.index("_maestro/"), html.index("public/build/app.js"), "önyükleme uygulama paketinden önce")
        self.assertIn("performance.mark('a')", boot)
        self.assertIn("window.grafanaBootData", boot)
        self.assertIn("s.liveEnabled = false", boot)
        self.assertIn("s.appSubUrl = k", boot)
        self.assertLess(boot.index("window.grafanaBootData ="), boot.index("s.appSubUrl = k"), "alt yol bootData'dan sonra yazılır")
        self.assertRegex(ad, r"^boot-[0-9a-f]{16}$")
        self.assertEqual(tv_pano.karar("GET", "/_maestro/%s.js" % ad, "", PANOLAR), ("boot", ad))
        self.assertIn('<base href="../../" />', tv_pano.sayfa_yaz(GRAFANA_HTML, 3)[0], "d/<uid>/<ad>: iki üst dizin")

    def test_tani_olayi(self):
        """2026-12-03 gerçek cihaz: Grafana yükleyicide kaldı, WebView konsoluna erişim yok. Önyükleme betiği hataları ve yükleme
        özetini POST _maestro/olay ile panele yollar; panel yalnız bilinen alanları, kısaltılmış ve yazdırılabilir yazar."""
        self.assertEqual(tv_pano.karar("POST", "/_maestro/olay", "", PANOLAR), ("olay", None))
        self.assertEqual(tv_pano.karar("GET", "/_maestro/olay", "", PANOLAR)[0], "red")
        _, _, boot = tv_pano.sayfa_yaz("<html><head></head><body><script>window.grafanaBootData={}</script></body></html>", 2)
        self.assertIn("_maestro/olay", boot)
        self.assertIn("unhandledrejection", boot)
        m = tv_pano.olay_metni(b'{"t":"hata","m":"x\u0000y","gizli":"z","an":12}')
        self.assertTrue(m.startswith("t=hata an=12 m=x"), m)
        self.assertNotIn("gizli", m)
        self.assertEqual(tv_pano.olay_metni(b"bozuk"), "(bozuk olay)")

    def test_adres_ve_adlar(self):
        self.assertFalse(tv_pano.ayar({})["acik"], "adres ve pano listesi ayarlanmadan kapalı")
        self.assertFalse(tv_pano.ayar(dict(AYAR, MAESTRO_TV_GRAFANA="0"))["acik"])
        self.assertEqual(tv_pano.ayar({"MAESTRO_TV_GRAFANA_PANOLAR": "ornek-noc, kötü/uid ,ornek-zabbix"})["panolar"], ("ornek-noc", "ornek-zabbix"))
        kotu = tv_pano.ayar(dict(AYAR, MAESTRO_TV_GRAFANA_ADRES="http://kotu"))
        self.assertEqual((kotu["adres"], kotu["acik"]), ("", False), "yalnız https")
        self.assertEqual(tv_pano.pano_coz("[bozuk"), [], "bozuk JSON özelliği kapatır, hata vermez")
        a = tv_pano.ayar(AYAR)
        self.assertEqual((a["panolar"], a["acik"]), (PANOLAR, True))
        adres = tv_pano.kiosk_adresi("ornek-noc-tv")
        self.assertTrue(adres.startswith("masa/tv/grafana/d/ornek-noc-tv?kiosk&refresh=1m"))
        self.assertRegex(adres.split("?")[1], r"^[A-Za-z0-9\-._~=&]{1,256}$", "sorgu tünel harfleriyle")
        self.assertTrue(masa.http_izinli("GET", "/" + adres.split("?")[0], "/" + adres.split("?")[0]), "masa izin listesi (ağaç önek)")
        self.assertFalse(masa.http_izinli("GET", "/masa/tv/grafana/../api", "/masa/tv/grafana/../api"))
        self.assertFalse(masa.http_izinli("DELETE", "/masa/tv/grafana/api/x", "/masa/tv/grafana/api/x"))
        for soz, uid in (("özet", "ornek-noc-tv"), ("noc", "ornek-noc"), ("Topoloji", "ornek-topoloji"), ("güvenlik duvarı", "ornek-duvar"),
                         ("ornek-zabbix", "ornek-zabbix"), ("izleme", "ornek-noc"), ("grafanadaki özet", "ornek-noc-tv")):
            self.assertEqual(tv_pano.pano_bul(soz, PANOLAR), uid, soz)
        self.assertIsNone(tv_pano.pano_bul("müşteri", PANOLAR))
        self.assertIsNone(tv_pano.pano_bul("kamera", PANOLAR))
        self.assertIsNone(tv_pano.pano_bul("topoloji", ("ornek-noc",)), "izinli değilse bulunmaz")
        o = tv_pano.dondur_olayi(a)
        self.assertEqual((o["t"], o["islem"], o["uid"], o["dondur_sn"]), ("tv_pano", "ac", "ornek-noc-tv", 60))
        self.assertEqual([x["uid"] for x in o["liste"]], list(PANOLAR))

    def test_hizli_yol_sozleri(self):
        for soz, islem, ad in (("NOC panosunu televizyonda aç", "ac", "noc"), ("özet panoyu göster", "ac", "özet"),
                               ("Maestro, topoloji panosunu aç", "ac", "topoloji"), ("panoları sırayla döndür", "dondur", None),
                               ("panoları televizyonda sırayla göster", "dondur", None), ("panoyu kapat", "kapat", None),
                               ("televizyondaki panoyu kapat", "kapat", None), ("hangi panolar var", "liste", None),
                               ("grafanayı televizyonda aç", "ac", "")):
            e = hizli.eslestir(soz)
            self.assertIsNotNone(e, soz)
            self.assertEqual((e["niyet"], e["arg"]["islem"]), ("grafana_pano", islem), soz)
            if ad is not None:
                self.assertEqual(e["arg"].get("ad"), ad, soz)
        for soz in ("panoyu açma", "panoyu açsam mı", "dün panoya baktım", "bunu televizyonda göster"):
            e = hizli.eslestir(soz)
            self.assertTrue(e is None or e["niyet"] != "grafana_pano", soz)


class SahteGrafana(unittest.IsolatedAsyncioTestCase):
    if os.name == "nt":
        loop_factory = asyncio.SelectorEventLoop

    async def asyncSetUp(self):
        self.gelen = []

        async def her(req):
            self.gelen.append((req.method, req.path, req.query_string, req.headers.get("Authorization"), await req.read()))
            if req.path.startswith("/d/"):
                return web.Response(text=GRAFANA_HTML, content_type="text/html")
            if req.path == "/api/ds/query":
                return web.json_response({"results": {}})
            return web.Response(body=b"console.log(1)", content_type="text/javascript", headers={"Cache-Control": "public, max-age=3600"})
        g = web.Application()
        g.router.add_route("*", "/{yol:.*}", her)
        self.g = TestServer(g)
        await self.g.start_server()
        self.addAsyncCleanup(self.g.close)

        async def belirtec():
            return "GIZLI-BELIRTEC"
        self.v = tv_pano.GrafanaVekili(belirtec, logging.getLogger("sina"))
        self.addAsyncCleanup(self.v.kapat)
        self.a = dict(tv_pano.ayar(AYAR), adres=str(self.g.make_url("")).rstrip("/"))

        async def isle(req):
            return await self.v.isle(req, self.a, web)
        p = web.Application()
        p.router.add_route("*", "/masa/tv/grafana/{yol:.*}", isle)
        self.c = TestClient(TestServer(p))
        await self.c.start_server()
        self.addAsyncCleanup(self.c.close)

    async def test_sayfa_ve_betik(self):
        r = await self.c.get("/masa/tv/grafana/d/ornek-noc-tv?kiosk&refresh=1m")
        self.assertEqual(r.status, 200)
        html = await r.text()
        self.assertNotIn("GIZLI-BELIRTEC", html, "belirteç sayfaya gitmez")
        self.assertEqual(r.headers.get("Cache-Control"), "no-store")
        ad = html.split("_maestro/")[1].split(".js")[0]
        b = await self.c.get("/masa/tv/grafana/_maestro/%s.js" % ad)
        self.assertEqual(b.status, 200)
        self.assertIn("grafanaBootData", await b.text())
        m, yol, q, yetki, _ = self.gelen[0]
        self.assertEqual((m, yol), ("GET", "/d/ornek-noc-tv"))
        self.assertTrue(q.startswith("kiosk"))
        self.assertEqual(yetki, "Bearer GIZLI-BELIRTEC", "belirteç yalnız Grafana'ya")

    async def test_red_ve_sorgu(self):
        r = await self.c.get("/masa/tv/grafana/d/ornek-musteri")
        self.assertEqual(r.status, 404)
        r = await self.c.get("/masa/tv/grafana/api/users")
        self.assertEqual(r.status, 404)
        self.assertEqual(self.gelen, [], "reddedilen istek Grafana'ya gitmedi")
        r = await self.c.post("/masa/tv/grafana/api/ds/query?ds_type=z", data=json.dumps({"queries": [{"datasource": {"uid": "mysql"}}]}))
        self.assertEqual(r.status, 400)
        r = await self.c.post("/masa/tv/grafana/api/ds/query?ds_type=z", data=json.dumps({"queries": [{"datasource": {"uid": "zabbix"}}]}))
        self.assertEqual(r.status, 200)
        self.assertEqual(self.gelen[-1][1], "/api/ds/query")
        r = await self.c.get("/masa/tv/grafana/public/build/app.js")
        self.assertEqual((r.status, r.headers.get("Cache-Control")), (200, "public, max-age=3600"))
        r = await self.c.post("/masa/tv/grafana/api/frontend-metrics", data=b"{}")
        self.assertEqual(r.status, 204)
        r = await self.c.get("/masa/tv/grafana/api/prometheus/grafana/api/v1/rules")   # uyarı katmanı data.groups arar
        self.assertEqual(r.status, 200)
        self.assertEqual((await r.json())["data"]["groups"], [])


if __name__ == "__main__":
    unittest.main()
