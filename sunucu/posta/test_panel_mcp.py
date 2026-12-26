# -*- coding: utf-8 -*-
"""MCP sayfasının durum toplayıcısı (sunucu/pi/panel/mcp_durum.py) ve panel ucu (GET /api/mcp/durum). Gerçek MCP sunucusu,
Claude Code yapılandırması ya da giriş kaydı kullanılmaz: yapılandırma ve kimlik dosyaları geçici dizinde örnek olarak yazılır,
http sunucuları aiohttp sınama sunucusudur (JSON ve SSE yanıtlı, kimlik isteyen, bozuk yanıt veren).

Sınananlar: yapılandırmanın çözülmesi (kapsam önceliği, kapalı listeleri, .mcp.json onayı, tarayıcıya giden alanlar); giriş
kayıtları ve bitiş (belirteç değeri HİÇBİR çıktıda yok); kimlikli yoklama yalnız ad + adres tutan, süresi dolmamış belirteçle;
yoklama sonucu eşlemesi (tamam / giriş / hata / ulaşılamadı; JSON ve SSE), araç sayısı; gizli değer yardımcısı; stdio komut
denetimi; yardımcı oturumun açılış kaydı ve son kullanım; genel durum; yoklama ve araç bellekleri; panel ucu (aynı kaynak).

Çalıştırma:  python -m unittest test_panel_mcp -v   (sunucu/posta içinde)
"""
import json
import os
import re
import sys
import tempfile
import unittest

BURA = os.path.dirname(os.path.abspath(__file__))
os.environ["MAESTRO_POSTA_KOK"] = BURA
sys.path.insert(0, BURA)
sys.path.insert(0, os.path.join(BURA, "..", "pi", "panel"))
import aiohttp  # noqa: E402
from aiohttp import web  # noqa: E402
from aiohttp.test_utils import TestClient, TestServer  # noqa: E402

import mcp_durum as M  # noqa: E402
import panel  # noqa: E402

GIZLI = ["ERISIM-BELIRTECI-gizli-0001", "YENILEME-BELIRTECI-gizli-0002", "BASLIK-ANAHTARI-gizli-0003", "ORTAM-DEGERI-gizli-0004", "YARDIMCI-CIKTISI-gizli-0005",
         "ARGUMAN-gizli-0006", "sorgu-gizli-0007", "ESKI-ERISIM-gizli-0008"]
SIMDI = 1_800_000_000_000                       # ms
KURAL = "Bu cihazda tanımlı sunucular: acik, kimlikli, yardimcili, yerel, gcloud_storage. Gmail bağlayıcısı YOKTUR."


class SahteMcp:
    """Küçük bir MCP http sunucusu: /acik (kimliksiz, JSON), /sse (kimliksiz, olay akışı), /kimlikli (Bearer ister),
    /anahtarli (X-Api-Key ister), /bozuk (200 ama JSON-RPC değil), /patlak (500), /tekler (ilk bağlantıyı koparır)."""

    def __init__(self):
        self.cagrilar = []                      # (yol, yöntem adı, Authorization, X-Api-Key)

    def uygulama(self):
        araclar = [{"name": "arac%d" % i, "inputSchema": {"type": "object"}} for i in range(7)]

        async def uc(req):
            yol = req.match_info["yol"]
            j = await req.json() if req.method == "POST" and req.can_read_body else {}
            self.cagrilar.append((yol, j.get("method") if req.method == "POST" else req.method, req.headers.get("Authorization"), req.headers.get("X-Api-Key")))
            if req.method == "DELETE":
                return web.Response(status=200)
            if yol == "patlak":
                return web.Response(status=500, text="hata")
            if yol == "tekler" and len([c for c in self.cagrilar if c[0] == "tekler"]) == 1:
                req.transport.close()           # ilk bağlantı yanıtsız kopar (geçici ağ hatası)
                return web.Response(status=500)
            if yol == "bozuk":
                return web.Response(text="<html>giriş sayfası</html>", content_type="text/html")
            if yol == "kimlikli" and req.headers.get("Authorization") != "Bearer " + GIZLI[0]:
                return web.json_response({"error": "invalid_token"}, status=401, headers={"WWW-Authenticate": "Bearer"})
            if yol == "anahtarli" and req.headers.get("X-Api-Key") != GIZLI[4]:
                return web.json_response({"error": "forbidden"}, status=403)
            if j.get("method") == "notifications/initialized":
                return web.Response(status=202)
            if j.get("method") == "initialize":
                sonuc = {"jsonrpc": "2.0", "id": j["id"], "result": {"protocolVersion": "2025-06-18", "capabilities": {"tools": {}}, "serverInfo": {"name": yol, "version": "1"}}}
            elif j.get("method") == "tools/list":
                imlec = (j.get("params") or {}).get("cursor")
                sonuc = {"jsonrpc": "2.0", "id": j["id"], "result": {"tools": araclar[4:] if imlec else araclar[:4], **({} if imlec else {"nextCursor": "ikinci"})}}
            else:
                sonuc = {"jsonrpc": "2.0", "id": j.get("id"), "error": {"code": -32601, "message": "yok"}}
            if yol == "sse":
                r = web.StreamResponse(headers={"Content-Type": "text/event-stream", "Mcp-Session-Id": "oturum-1"})
                await r.prepare(req)
                await r.write(b"event: message\ndata: " + json.dumps(sonuc).encode() + b"\n\n")
                return r                        # akış kapatılmaz gibi davranmaz; sınama sunucusu kapatır
            return web.json_response(sonuc, headers={"Mcp-Session-Id": "oturum-1"})

        app = web.Application()
        app.router.add_route("*", "/{yol}", uc)
        return app


class McpSinamalari(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.mcp = SahteMcp()
        self.ms = TestServer(self.mcp.uygulama())
        await self.ms.start_server()
        self.addAsyncCleanup(self.ms.close)
        self.kok = str(self.ms.make_url("/")).rstrip("/")
        self.http = aiohttp.ClientSession()
        self.addAsyncCleanup(self.http.close)
        self.gecici = tempfile.TemporaryDirectory()
        self.addCleanup(self.gecici.cleanup)
        self.ev = self.gecici.name
        self.calisma = os.path.join(self.ev, "maestro")
        os.makedirs(os.path.join(self.ev, ".claude"))
        os.makedirs(os.path.join(self.calisma))
        self.kutu = os.path.join(self.ev, "kutu")
        os.makedirs(self.kutu)
        self.betik = os.path.join(self.ev, "sunucu", "index.mjs")
        os.makedirs(os.path.dirname(self.betik))
        open(self.betik, "w").close()
        self.komut = os.path.join(self.kutu, "yerel-mcp" + (".exe" if sys.platform == "win32" else ""))
        open(self.komut, "w").close()
        os.chmod(self.komut, 0o755)
        self.yardimci = '"%s" -c "import json; print(json.dumps({\'X-Api-Key\': \'%s\', \'Kotu Baslik\': \'x\'}))"' % (sys.executable, GIZLI[4])
        self.claude_json = {
            "mcpServers": {
                "acik": {"type": "http", "url": self.kok + "/acik?anahtar=" + GIZLI[6]},
                "sse-acik": {"type": "http", "url": self.kok + "/sse"},
                "kimlikli": {"type": "http", "url": self.kok + "/kimlikli"},
                "suresi-dolmus": {"type": "http", "url": self.kok + "/kimlikli#b"},
                "girissiz": {"type": "http", "url": self.kok + "/kimlikli#c", "oauth": {"clientId": "abc"}},
                "yardimcili": {"type": "http", "url": self.kok + "/anahtarli", "headersHelper": self.yardimci},
                "yardimcisi-bozuk": {"type": "http", "url": self.kok + "/acik#y", "headersHelper": '"%s" -c "import sys; sys.exit(1)"' % sys.executable},
                "sabit-baslik": {"type": "http", "url": self.kok + "/anahtarli", "headers": {"X-Api-Key": GIZLI[2]}},
                "bozuk": {"url": self.kok + "/bozuk"},
                "patlak": {"type": "http", "url": self.kok + "/patlak"},
                "olu": {"type": "http", "url": "http://127.0.0.1:9/mcp"},
                "tekleyen": {"type": "http", "url": self.kok + "/tekler"},
                "yerel": {"command": os.path.basename(self.komut), "args": ["--token", GIZLI[5], self.betik], "env": {"GIZLI_ANAHTAR": GIZLI[3], "PROJE": "x"}},
                "komutsuz": {"type": "stdio", "command": "boyle-bir-komut-yok-mcp"},
                "betiksiz": {"command": sys.executable, "args": ["/yok/boyle/betik.py"]},
                "kapatilmis": {"type": "http", "url": self.kok + "/acik"},
                "gcloud": {"command": sys.executable}, "gcloud_storage": {"command": sys.executable},
                "": {"url": "x"}, "kotu ad!": {"url": "x"}, "tarifsiz": "metin",
            },
            "projects": {self.calisma: {"mcpServers": {"acik": {"type": "http", "url": self.kok + "/sse"}}, "disabledMcpServers": ["kapatilmis"],
                                        "enabledMcpjsonServers": ["onayli"], "disabledMcpjsonServers": ["reddedilmis"]},
                         "/baska/proje": {"mcpServers": {"baskasinin": {"url": "https://baska.ornek/mcp"}}}},
        }
        self.kimlik_json = {
            "claudeAiOauth": {"accessToken": GIZLI[7], "refreshToken": GIZLI[1], "expiresAt": SIMDI + 10_000_000},
            "mcpOAuth": {
                "kimlikli|aa11": {"serverName": "kimlikli", "serverUrl": self.kok + "/kimlikli", "accessToken": GIZLI[0], "refreshToken": GIZLI[1], "expiresAt": SIMDI + 86_400_000 * 30, "clientId": "c"},
                "suresi-dolmus|bb22": {"serverName": "suresi-dolmus", "serverUrl": self.kok + "/kimlikli#b", "accessToken": GIZLI[7], "refreshToken": GIZLI[1], "expiresAt": SIMDI - 3_600_000},
                "girissiz|cc33": {"serverName": "girissiz", "serverUrl": self.kok + "/kimlikli#c", "accessToken": "", "discoveryState": {"x": 1}},
                "plugin:x:y|dd44": {"serverName": "plugin:x:y", "serverUrl": "https://eklenti.ornek/mcp", "accessToken": ""},
            },
        }
        self.mcp_json = {"mcpServers": {"onayli": {"command": sys.executable}, "reddedilmis": {"command": sys.executable}, "bekleyen": {"url": "https://bekleyen.ornek/mcp"}}}
        self.yaz()
        self.kayit_yolu = os.path.join(self.ev, "mcp-durum.json")

    def yaz(self):
        for yol, j in ((os.path.join(self.ev, ".claude.json"), self.claude_json), (os.path.join(self.ev, ".claude", ".credentials.json"), self.kimlik_json),
                       (os.path.join(self.calisma, ".mcp.json"), self.mcp_json)):
            with open(yol, "w", encoding="utf-8") as f:
                json.dump(j, f)

    def toplayici(self, **ek):
        return M.Toplayici(self.ev, self.calisma, kural=KURAL, kayit_yolu=self.kayit_yolu, ortam={"PATH": self.kutu, "CLAUDE_CODE_OAUTH_TOKEN": "var"}, ek_dizinler=[],
                           saat=lambda: SIMDI / 1000, **ek)

    @staticmethod
    def sunucular(j):
        return {s["ad"]: dict(s, grup=g["id"]) for g in j["gruplar"] for s in g["sunucular"]}

    # ------------------------------------------------------------------ yapılandırma (saf)
    def test_yapilandirma_kapsam_onceligi_ve_kapali_listeleri(self):
        l = {k["ad"]: k for k in M.yapilandirma(self.claude_json, self.calisma, self.mcp_json)}
        self.assertNotIn("baskasinin", l, "başka projenin sunucusu görünmez")
        for kotu in ("", "kotu ad!", "tarifsiz"):
            self.assertNotIn(kotu, l)
        self.assertEqual((l["acik"]["kapsam"], l["acik"]["_url"]), ("yerel", self.kok + "/sse"), "aynı adda yerel tanım kullanıcı tanımını ezer")
        self.assertEqual((l["kimlikli"]["kapsam"], l["kimlikli"]["tur"], l["bozuk"]["tur"], l["yerel"]["tur"]), ("kullanici", "http", "http", "stdio"))
        self.assertTrue(l["kapatilmis"]["kapali"])
        self.assertEqual([(a, l[a]["kapali"]) for a in ("onayli", "reddedilmis", "bekleyen")], [("onayli", False), ("reddedilmis", True), ("bekleyen", True)])
        self.assertIn("onaylanmamış", l["bekleyen"]["kapali_neden"])
        self.assertEqual((l["yerel"]["komut"], l["yerel"]["betik"], l["yerel"]["env_adlari"]), (os.path.basename(self.komut), "sunucu/index.mjs", ["GIZLI_ANAHTAR", "PROJE"]))
        self.assertEqual(M.yapilandirma(None, self.calisma), [])
        self.assertEqual(M.yapilandirma({"mcpServers": [], "projects": "x"}, self.calisma, "y"), [])

    def test_disari_gizli_deger_tasimaz(self):
        for k in M.yapilandirma(self.claude_json, self.calisma, self.mcp_json):
            d = json.dumps(M.disari(k), ensure_ascii=False)
            for g in GIZLI:
                self.assertNotIn(g, d, k["ad"])
            self.assertNotIn("anahtar=", d)
            self.assertNotIn(self.yardimci[:20], d)
            self.assertFalse([a for a in M.disari(k) if a.startswith("_")], "iç alan dışarı çıkmaz")
        d = {k["ad"]: M.disari(k) for k in M.yapilandirma(self.claude_json, self.calisma)}
        self.assertEqual(d["kimlikli"]["hedef"], self.kok.split("://")[1], "yalnız makine adı (ve kapı)")
        self.assertEqual(d["yerel"]["hedef"], "%s · sunucu/index.mjs" % os.path.basename(self.komut))
        self.assertEqual(d["yerel"]["ortam"], ["GIZLI_ANAHTAR", "PROJE"], "ortam değişkeninin yalnız ADI")

    def test_ana_oturum_ve_kural(self):
        self.assertEqual(M.ana_oturum_adlari('{"mcpServers":{}}'), [])
        self.assertEqual(M.ana_oturum_adlari('{"mcpServers":{"ortak":{"url":"x"},"a":{}}}'), ["a", "ortak"])
        self.assertEqual(M.ana_oturum_adlari("bozuk"), [])
        self.assertEqual(M.ana_oturum_adlari(panel.ANA_MCP_AYARI), [], "panel ana oturumu MCP'siz açar")
        self.assertEqual(M.kuralda_gecenler(KURAL, ["acik", "kimlikli", "gcloud", "gcloud_storage", "olu", "Gmail"]), {"acik", "kimlikli", "gcloud_storage", "Gmail"},
                         "ad kelime sınırıyla aranır: gcloud_storage geçiyor diye gcloud geçmiş sayılmaz")
        self.assertEqual(M.arac_sunucusu("mcp__google_ads_self__search_search"), "google_ads_self")
        self.assertEqual([M.arac_sunucusu(x) for x in ("Bash", "mcp__x", None, 5)], ["", "", "", ""])

    # ------------------------------------------------------------------ giriş kayıtları
    def test_oauth_kayitlari_ve_bitis(self):
        o = M.oauth_kayitlari(self.kimlik_json)
        self.assertEqual(set(o), {"kimlikli", "suresi-dolmus", "girissiz", "plugin:x:y"}, "Claude hesabının kendi girişi (claudeAiOauth) MCP kaydı değildir")
        self.assertEqual(o["kimlikli"][0], {"host": "127.0.0.1", "var": True, "bitis": SIMDI + 86_400_000 * 30, "yenileme": True})
        for g in GIZLI:
            self.assertNotIn(g, json.dumps(o))
        self.assertEqual(M.oauth_kayitlari({}), {})
        self.assertEqual(M.oauth_kayitlari({"mcpOAuth": ["x"]}), {})
        self.assertEqual(M.oauth_kayitlari({"mcpOAuth": {"a": {"serverName": "s", "serverUrl": "://bozuk", "accessToken": "x", "expiresAt": 1_800_000_000}}})["s"][0]["bitis"], SIMDI, "saniye cinsinden bitiş de okunur")
        k = {x["ad"]: x for x in M.yapilandirma(self.claude_json, self.calisma)}
        b = lambda ad: M.kimlik_bilgisi(k[ad], o, SIMDI)   # noqa: E731
        self.assertEqual((b("kimlikli")["tur"], b("kimlikli")["giris"]), ("oauth", "var"))
        self.assertRegex(b("kimlikli")["yazi"], r"^OAuth · giriş var · bitiş \d\d\.\d\d\.\d{4} \d\d:\d\d$")
        self.assertEqual((b("suresi-dolmus")["giris"], b("suresi-dolmus").get("yenilenecek")), ("var", True))
        self.assertIn("ilk kullanımda yenilenir", b("suresi-dolmus")["yazi"])
        self.assertEqual((b("girissiz")["tur"], b("girissiz")["giris"]), ("oauth", "gerekli"))
        self.assertEqual((b("yardimcili")["tur"], b("sabit-baslik")["tur"], b("yerel")["tur"], b("acik")["tur"]), ("anahtar", "anahtar", "yerel", "bilinmiyor"))
        self.assertIn("2 ortam değişkeni", b("yerel")["yazi"])
        yenilemesiz = {"mcpOAuth": {"x": dict(self.kimlik_json["mcpOAuth"]["suresi-dolmus|bb22"], refreshToken="")}}
        self.assertEqual(M.kimlik_bilgisi(k["suresi-dolmus"], M.oauth_kayitlari(yenilemesiz), SIMDI)["giris"], "gerekli", "süresi dolmuş ve yenileme belirteci yok: giriş gerekli")

    def test_kimlikli_yoklama_belirteci_yalniz_tam_eslesmede(self):
        t = lambda ad, url, simdi=SIMDI: M.oauth_belirteci(self.kimlik_json, ad, url, simdi)   # noqa: E731
        self.assertEqual(t("kimlikli", self.kok + "/kimlikli"), GIZLI[0])
        self.assertEqual(t("kimlikli", self.kok + "/kimlikli/"), "", "adres birebir tutmalı")
        self.assertEqual(t("kimlikli", "https://kotu.ornek/kimlikli"), "", "belirteç başka makineye gitmez")
        self.assertEqual(t("baskasi", self.kok + "/kimlikli"), "")
        self.assertEqual(t("suresi-dolmus", self.kok + "/kimlikli#b"), "", "süresi dolmuş belirteç gönderilmez (yenileme de yapılmaz)")
        self.assertEqual(t("kimlikli", self.kok + "/kimlikli", SIMDI + 86_400_000 * 30 - 30_000), "", "bitmesine bir dakikadan az kalan da")
        self.assertEqual(M.oauth_belirteci({}, "kimlikli", self.kok + "/kimlikli", SIMDI), "")

    # ------------------------------------------------------------------ yoklama
    def test_rpc_coz_ve_sonuc_eslemesi(self):
        tamam = {"jsonrpc": "2.0", "id": 1, "result": {"protocolVersion": "x"}}
        self.assertEqual(M.rpc_coz(json.dumps(tamam).encode(), "application/json"), tamam)
        self.assertEqual(M.rpc_coz(b"event: message\ndata: " + json.dumps(tamam).encode() + b"\n\n", "text/event-stream"), tamam)
        self.assertEqual(M.rpc_coz(b": ping\n\ndata: bozuk\n\ndata: " + json.dumps(tamam).encode() + b"\n\n"), tamam, "içerik türü yanlış bildirilse de olay akışı tanınır")
        self.assertEqual(M.rpc_coz(json.dumps([tamam]).encode()), tamam)
        for bozuk in (b"", b"<html>", b'{"x": 1}', b"data: {}\n\n", b"\xff\xfe"):
            self.assertIsNone(M.rpc_coz(bozuk, "text/event-stream" if bozuk.startswith(b"data") else ""))
        self.assertEqual([M.yoklama_sonucu(d, r) for d, r in ((200, tamam), (401, None), (403, None), (200, None), (200, {"error": {}}), (404, None), (500, None), (302, None), (200, {"result": "x"}))],
                         ["tamam", "giris", "giris", "hata", "hata", "hata", "hata", "hata", "hata"])

    async def test_http_yokla_json_sse_kimlik_ve_arac_sayisi(self):
        s = await M.http_yokla(self.http, self.kok + "/acik")
        self.assertEqual((s["sonuc"], s["http"], s["arac"]), ("tamam", 200, 7), "tools/list sayfalanarak sayılır (4 + 3)")
        self.assertIsInstance(s["ms"], int)
        self.assertEqual([c[1] for c in self.mcp.cagrilar], ["initialize", "notifications/initialized", "tools/list", "tools/list", "DELETE"])
        s = await M.http_yokla(self.http, self.kok + "/sse")
        self.assertEqual((s["sonuc"], s["arac"]), ("tamam", 7), "olay akışıyla yanıt veren sunucu")
        s = await M.http_yokla(self.http, self.kok + "/acik", arac=False)
        self.assertEqual((s["sonuc"], s["arac"]), ("tamam", None))
        s = await M.http_yokla(self.http, self.kok + "/kimlikli")
        self.assertEqual((s["sonuc"], s["http"], s["arac"]), ("giris", 401, None))
        s = await M.http_yokla(self.http, self.kok + "/kimlikli", {"Authorization": "Bearer " + GIZLI[0]})
        self.assertEqual((s["sonuc"], s["arac"]), ("tamam", 7))
        self.assertEqual(((await M.http_yokla(self.http, self.kok + "/bozuk"))["sonuc"], (await M.http_yokla(self.http, self.kok + "/patlak"))["http"]), ("hata", 500))
        s = await M.http_yokla(self.http, "http://127.0.0.1:9/mcp", {"Authorization": "Bearer " + GIZLI[0]}, sure=2)
        self.assertEqual((s["sonuc"], s["http"], s["ms"]), ("ulasilamadi", 0, None))
        self.assertNotIn(GIZLI[0], json.dumps(s))
        self.assertNotIn("127.0.0.1", json.dumps(s), "hata metni adres taşımaz (yalnız sınıf adı)")

    async def test_yardimci_basliklari(self):
        b = await M.yardimci_basliklari(self.yardimci)
        self.assertEqual(b, {"X-Api-Key": GIZLI[4]}, "kalıba uymayan başlık adı atılır")
        self.assertIsNone(await M.yardimci_basliklari('"%s" -c "print(1)"' % sys.executable))
        self.assertIsNone(await M.yardimci_basliklari('"%s" -c "import sys; sys.exit(3)"' % sys.executable))
        self.assertIsNone(await M.yardimci_basliklari('"%s" -c "import time; time.sleep(5)"' % sys.executable, sure=0.5), "süre aşımında süreç öldürülür")

    def test_komut_bul(self):
        ad = os.path.basename(self.komut)
        self.assertEqual(M.komut_bul(ad, self.kutu), "var")
        self.assertEqual(M.komut_bul(ad, os.path.join(self.ev, "bos"), [self.kutu]), "yol_disi", "komut var ama yardımcı oturumun devralacağı PATH'te değil")
        self.assertEqual(M.komut_bul("boyle-bir-komut-yok-mcp", self.kutu, [self.kutu]), "yok")
        self.assertEqual(M.komut_bul(sys.executable, ""), "var")
        self.assertEqual(M.komut_bul(os.path.join(self.kutu, "yok"), self.kutu), "yok")
        self.assertEqual(M.komut_bul("", self.kutu), "yok")

    def test_genel_durum(self):
        g = lambda kimlik, yoklama, bas=None: M.genel_durum(kimlik, yoklama, bas)[0]   # noqa: E731
        var, gerekli, yok, anahtar = {"tur": "oauth", "giris": "var"}, {"tur": "oauth", "giris": "gerekli"}, {"tur": "yok", "giris": "yok"}, {"tur": "anahtar", "giris": "yok"}
        self.assertEqual([g(yok, {"sonuc": "tamam"}), g(var, {"sonuc": "tamam", "kimlikli": True}), g(var, {"sonuc": "giris"}), g(gerekli, {"sonuc": "giris"})], ["iyi", "iyi", "bilgi", "uyari"])
        self.assertEqual([g(var, {"sonuc": "ulasilamadi"}), g(yok, {"sonuc": "komut_yok"}), g(yok, {"sonuc": "betik_yok"}), g(yok, {"sonuc": "hata", "http": 500})], ["kotu", "kotu", "kotu", "uyari"])
        self.assertEqual([g(yok, {"sonuc": "komut_var"}), g(yok, {"sonuc": "komut_var"}, {"durum": "connected"}), g(yok, {"sonuc": "komut_var"}, {"durum": "failed"}),
                          g(yok, {"sonuc": "yol_disi"}), g(yok, {"sonuc": "yol_disi"}, {"durum": "connected"})], ["bilgi", "iyi", "kotu", "kotu", "iyi"],
                         "PATH dışındaki komut yardımcı oturumda başlamaz (Claude Code: ENOENT)")
        self.assertEqual([g(anahtar, {"sonuc": "tamam", "yardimci_hata": True}), g(anahtar, {"sonuc": "giris", "yardimci_hata": True})], ["kotu", "kotu"],
                         "yardımcı komut başlık vermiyorsa sunucu kimliksiz yanıt verse de kullanılamaz")
        self.assertEqual([g(var, {"sonuc": "giris"}, {"durum": "connected"}), g(var, {"sonuc": "giris"}, {"durum": "needs-auth"}), g(anahtar, {"sonuc": "giris"}), g(yok, {"sonuc": "tamam"}, {"durum": "failed"})],
                         ["iyi", "uyari", "uyari", "iyi"], "güncel yoklama eski açılış sonucundan önce gelir")
        self.assertEqual(M.genel_durum(yok, {"sonuc": "yapilmadi"}, None)[0], "uyari")

    # ------------------------------------------------------------------ toplayıcı
    async def test_durum_gruplar_ve_gizli_deger_sizmaz(self):
        t = self.toplayici()
        j = await t.durum(self.http)
        s, ham = self.sunucular(j), json.dumps(j, ensure_ascii=False)
        for g in GIZLI:
            self.assertNotIn(g, ham, "gizli değer tarayıcıya giden yanıtta olamaz")
        for iz in ("anahtar=", "accessToken", "refreshToken", "Bearer", self.yardimci[:24], "/kimlikli", "--token"):
            self.assertNotIn(iz, ham)
        self.assertEqual([g["id"] for g in j["gruplar"]], ["ana", "yardimci", "kapali"])
        self.assertEqual(j["gruplar"][0]["sunucular"], [], "ana oturum MCP'siz")
        self.assertIn("maestro-mcp", j["gruplar"][0]["not"])
        self.assertEqual({a for a, x in s.items() if x["grup"] == "kapali"}, {"kapatilmis", "reddedilmis", "bekleyen"})
        self.assertEqual(s["kapatilmis"]["durum"]["duzey"], "kapali")
        self.assertNotIn("kapatilmis", t.yoklama, "kapalı sunucu yoklanmaz")
        beklenen = {"acik": ("tamam", "iyi", "yok"), "sse-acik": ("tamam", "iyi", "yok"), "kimlikli": ("tamam", "iyi", "oauth"), "suresi-dolmus": ("giris", "bilgi", "oauth"),
                    "girissiz": ("giris", "uyari", "oauth"), "yardimcili": ("tamam", "iyi", "anahtar"), "yardimcisi-bozuk": ("tamam", "kotu", "anahtar"), "sabit-baslik": ("giris", "uyari", "anahtar"), "bozuk": ("hata", "uyari", "bilinmiyor"),
                    "patlak": ("hata", "uyari", "bilinmiyor"), "olu": ("ulasilamadi", "kotu", "bilinmiyor"), "tekleyen": ("tamam", "iyi", "yok"), "yerel": ("komut_var", "bilgi", "yerel"), "komutsuz": ("komut_yok", "kotu", "yerel"),
                    "betiksiz": ("betik_yok", "kotu", "yerel"), "onayli": ("komut_var", "bilgi", "yerel")}
        for ad, (yoklama, duzey, kimlik) in beklenen.items():
            self.assertEqual((s[ad]["yoklama"]["sonuc"], s[ad]["durum"]["duzey"], s[ad]["kimlik"]["tur"]), (yoklama, duzey, kimlik), ad)
        self.assertEqual((s["kimlikli"]["yoklama"]["kimlikli"], s["suresi-dolmus"]["yoklama"]["kimlikli"], s["yardimcili"]["yoklama"]["kimlikli"], s["acik"]["yoklama"]["kimlikli"]), (True, False, True, False))
        self.assertEqual((s["acik"]["arac"], s["kimlikli"]["arac"]["sayi"], s["yerel"]["arac"]), ({"sayi": 7, "kaynak": "tools/list"}, 7, None))
        self.assertEqual((s["acik"]["kuralda"], s["olu"]["kuralda"], s["gcloud"]["kuralda"], s["gcloud_storage"]["kuralda"]), (True, False, False, True))
        self.assertEqual(s["acik"]["kimlik"]["yazi"], "kimlik gerekmez")
        self.assertEqual([c[1] for c in self.mcp.cagrilar if c[0] == "tekler"][:2], ["initialize", "initialize"], "ulaşılamayan sunucu bir kez daha yoklanır (geçici hata sorun sayılmaz)")
        self.assertEqual((s["yardimcisi-bozuk"]["yoklama"]["yardimci_hata"], s["yardimcisi-bozuk"]["yoklama"]["kimlikli"], s["yardimcili"]["yoklama"]["yardimci_hata"]), (True, False, False))
        self.assertIn("yardımcısı çalışmadı", s["yardimcisi-bozuk"]["durum"]["yazi"])
        self.assertIn("giriş gerekli", s["girissiz"]["kimlik"]["yazi"])
        self.assertEqual(j["ozet"]["toplam"], len(s))
        self.assertEqual(sum(j["ozet"][d] for d in ("iyi", "bilgi", "uyari", "kotu", "kapali")), len(s))
        self.assertEqual((j["hesap_baglayicilari"], j["son_yardimci"], j["okundu"]), (False, None, {"yapilandirma": True, "giris_kayitlari": True}))
        self.assertIn("/mcp", j["giris_yardimi"])
        kimlikli = [c for c in self.mcp.cagrilar if c[2]]
        self.assertEqual({(c[0], c[2]) for c in kimlikli}, {("kimlikli", "Bearer " + GIZLI[0])}, "erişim belirteci yalnız kendi sunucusuna gider; süresi dolmuş olan hiç gönderilmez")
        self.assertEqual({c[0] for c in self.mcp.cagrilar if c[3] == GIZLI[4]}, {"anahtarli"})

    async def test_yoklama_ve_arac_bellekleri(self):
        t = self.toplayici()
        await t.durum(self.http)
        ilk = len(self.mcp.cagrilar)
        j = await t.durum(self.http)
        self.assertEqual(len(self.mcp.cagrilar), ilk, "60 sn içinde yeniden yoklanmaz")
        self.assertIsInstance(self.sunucular(j)["acik"]["yoklama"]["yas"], int)
        await t.durum(self.http, taze=True)
        ikinci = len(self.mcp.cagrilar)
        self.assertGreater(ikinci, ilk, "taze=1 belleği atlar")
        await t.durum(self.http, taze=True)
        self.assertEqual(len(self.mcp.cagrilar), ikinci, "art arda 'yeniden yokla' en sık 10 sn'de bir gerçekten yoklar")
        for ad in t.yoklama:                                  # yoklama ömrü dolsun, araç sayısı bellekte kalsın
            t.yoklama[ad] = (t.yoklama[ad][0] - M.YOKLAMA_OMRU - 1, t.yoklama[ad][1])
        self.mcp.cagrilar.clear()
        j = await t.durum(self.http)
        self.assertEqual([c[1] for c in self.mcp.cagrilar if c[0] == "kimlikli" and c[2]], ["initialize"], "araç sayısı 10 dk bellekten: yalnız el sıkışma yinelenir")
        self.assertEqual(self.sunucular(j)["kimlikli"]["arac"]["sayi"], 7)
        t.arac["kimlikli"] = (t.arac["kimlikli"][0] - M.ARAC_OMRU - 1, 3)
        t.yoklama["kimlikli"] = (t.yoklama["kimlikli"][0] - M.YOKLAMA_OMRU - 1, t.yoklama["kimlikli"][1])
        j = await t.durum(self.http)
        self.assertEqual(self.sunucular(j)["kimlikli"]["arac"]["sayi"], 7, "ömrü dolan araç sayısı yeniden sayılır")

    async def test_yardimci_oturum_kaydi_ve_son_kullanim(self):
        t = self.toplayici()
        t.oturum_basladi({"type": "system", "subtype": "init", "tools": ["Bash", "mcp__yerel__ara", "mcp__yerel__yaz", "mcp__suresi-dolmus__liste", "mcp__x"],
                          "mcp_servers": [{"name": "yerel", "status": "connected"}, {"name": "suresi-dolmus", "status": "connected"}, {"name": "komutsuz", "status": "failed"},
                                          {"name": "girissiz", "status": "needs-auth"}, {"ad": "bozuk"}, "x"]})
        t.arac_kullanildi("mcp__yerel__ara")
        t.arac_kullanildi("Bash")
        t.arac_kullanildi(None)
        t._yaz(hemen=True)
        s = self.sunucular(await t.durum(self.http))
        self.assertEqual((s["yerel"]["son_baslangic"]["durum"], s["yerel"]["son_baslangic"]["yazi"], s["yerel"]["durum"]["duzey"]), ("connected", "bağlandı", "iyi"))
        self.assertEqual(s["yerel"]["arac"], {"sayi": 2, "kaynak": "son yardımcı oturum"})
        self.assertEqual((s["suresi-dolmus"]["durum"]["duzey"], s["komutsuz"]["durum"]["duzey"], s["girissiz"]["durum"]["duzey"]), ("iyi", "kotu", "uyari"))
        self.assertIsNotNone(s["yerel"]["son_kullanim"])
        self.assertIsNone(s["acik"]["son_kullanim"])
        self.assertIsNone(s["acik"]["son_baslangic"])
        with open(self.kayit_yolu, encoding="utf-8") as f:
            kayit = json.load(f)
        self.assertEqual((set(kayit), kayit["baslangic"]["sunucular"]["komutsuz"], list(kayit["kullanim"])), ({"baslangic", "kullanim"}, "failed", ["yerel"]))
        yeni = self.toplayici()                                 # panel yeniden başladı: kayıt dosyadan gelir
        s = self.sunucular(await yeni.durum(self.http))
        self.assertEqual((s["yerel"]["son_baslangic"]["durum"], s["yerel"]["arac"]["sayi"], bool(s["yerel"]["son_kullanim"])), ("connected", 2, True))
        for bozuk in (None, "x", {"mcp_servers": "x", "tools": 5}):
            yeni.oturum_basladi(bozuk)

    async def test_eksik_ve_bozuk_dosyalar(self):
        os.remove(os.path.join(self.calisma, ".mcp.json"))
        with open(os.path.join(self.ev, ".claude", ".credentials.json"), "w") as f:
            f.write("{bozuk")
        j = await self.toplayici().durum(self.http)
        s = self.sunucular(j)
        self.assertEqual(j["okundu"], {"yapilandirma": True, "giris_kayitlari": False})
        self.assertEqual((s["kimlikli"]["yoklama"]["sonuc"], s["kimlikli"]["kimlik"]["giris"]), ("giris", "gerekli"), "giriş kaydı okunamıyorsa kimliksiz yoklanır")
        os.remove(os.path.join(self.ev, ".claude.json"))
        j = await self.toplayici().durum(self.http)
        self.assertEqual((j["ozet"]["toplam"], j["okundu"]["yapilandirma"], [len(g["sunucular"]) for g in j["gruplar"]]), (0, None, [0, 0, 0]))
        j = await self.toplayici().durum(None)
        self.assertEqual(j["ozet"]["toplam"], 0)

    # ------------------------------------------------------------------ panel ucu
    async def test_panel_ucu_ayni_kaynak_ve_taze(self):
        t = self.toplayici()
        eski = panel.MCP_TOPLAYICI
        panel.MCP_TOPLAYICI = t
        self.addCleanup(setattr, panel, "MCP_TOPLAYICI", eski)
        panel.OTURUM.http = self.http
        self.addCleanup(setattr, panel.OTURUM, "http", None)
        app = panel.uygulama()
        app.on_startup.remove(panel.basla)
        app.on_cleanup.remove(panel.bitir)
        c = TestClient(TestServer(app))
        await c.start_server()
        self.addAsyncCleanup(c.close)
        r = await c.get("/api/mcp/durum")
        j, ham = await r.json(), await r.text()
        self.assertEqual((r.status, j["tamam"], [g["id"] for g in j["gruplar"]]), (200, True, ["ana", "yardimci", "kapali"]))
        self.assertIn("no-store", r.headers["Cache-Control"])
        for g in GIZLI:
            self.assertNotIn(g, ham)
        self.assertEqual((await c.get("/api/mcp/durum", headers={"Origin": "https://kotu.ornek"})).status, 403)
        ilk = len(self.mcp.cagrilar)
        await c.get("/api/mcp/durum")
        self.assertEqual(len(self.mcp.cagrilar), ilk)
        await c.get("/api/mcp/durum?taze=1")
        self.assertGreater(len(self.mcp.cagrilar), ilk)
        self.assertEqual((await c.post("/api/mcp/durum", json={})).status, 405, "salt okunur: yazma yöntemi yok")

        async def patla(http, taze=False):
            raise RuntimeError("iç ayrıntı " + GIZLI[0])
        t.durum = patla
        r = await c.get("/api/mcp/durum")
        self.assertEqual((r.status, (await r.json())["tamam"]), (500, False))
        self.assertNotIn(GIZLI[0], await r.text(), "hata ayrıntısı tarayıcıya gitmez")

    def test_panel_toplayicisi_gercek_kuralla_kurulu(self):
        t = panel.MCP_TOPLAYICI
        self.assertEqual((t.ev, t.calisma, t.ana_ayar), (panel.EV, panel.CALISMA, panel.ANA_MCP_AYARI))
        self.assertIs(t.kural, panel.mcp_kurali)
        self.assertTrue(t.kayit_yolu.endswith("mcp-durum.json"))

    def test_kural_cihazdaki_sunuculari_sayar(self):
        """Yardımcı oturumun kural metni bu cihazda tanımlı ve açık sunucuların hepsini, yalnız onları sayar (eksik ad: "yüklü değil"
        der); liste cihazın MCP yapılandırmasından gelir."""
        kayitlar = [{"ad": "n8n"}, {"ad": "Zeta"}, {"ad": "microsoft_365"}, {"ad": "kapali_sunucu", "kapali": True}]
        kural = panel.mcp_kurali(kayitlar)
        self.assertEqual(M.kuralda_gecenler(kural, [k["ad"] for k in kayitlar]), {"n8n", "Zeta", "microsoft_365"})
        liste = kural.split("Bu cihazda tanımlı sunucular:", 1)[1].split(". Başka", 1)[0]
        self.assertEqual([a.strip() for a in re.sub(r"\([^)]*\)", "", liste).split(",")], ["microsoft_365", "n8n", "Zeta"])
        bos = panel.mcp_kurali([])
        self.assertNotIn("tanımlı sunucular", bos)
        self.assertNotIn("{", bos, "yer tutucu metinde kalmaz")


if __name__ == "__main__":
    if sys.platform == "win32":
        import asyncio
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    unittest.main()
