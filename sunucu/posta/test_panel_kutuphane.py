# -*- coding: utf-8 -*-
"""Panelin "Kütüphane" vekil uçları (/api/ortak/kutuphane*; sunucu/pi/panel/panel.py): sahte bir Ubden Ortak 0.4.8 servisiyle
(aiohttp sınama sunucusu; /api/v1/konsol/artefakt* uçlarını taklit eder). Gerçek servis, nesne deposu, Infisical ve Cloudflare
kullanılmaz. Tarayıcı kapısı test_panel_ofis.py'deki gibi sınanır (Access anahtarları taklit).

Sınananlar: liste / ayrıntı / kart / önizleme aynı kaynak; içerik ve indirme YALNIZ biletle, bilet YALNIZ sahibinin kapısından;
arşiv / geri alma / not kapıda ve `kaynak` kapıdan (tarayıcının gönderdiği yok sayılır); dosya akışının parça parça geçmesi,
başlıklar (Content-Disposition, CSP: frame-ancestors 'self', sandbox korunur; önbellek ve ETag / 304), boyut sınırı; korumasız
HTML'in eke çevrilmesi; hata eşlemesi (404, 409, 429, servis yok, 401'de belirteç yenileme); süzgeç temizliği; kısa kart belleği;
Maestro'nun kendi oturumuna ve masa bağlantısına kapalılık; statik dosyalar.

Çalıştırma:  python -m unittest test_panel_kutuphane -v   (sunucu/posta içinde)
"""
import fnmatch
import json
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

TOKEN = "kutuphane-sinama-belirteci-0123456789abcdef"
A1, A2, YOK = "a_3f9c2b7e41d05a68", "a_0e4a47dc1d6de844", "a_ffffffffffffffff"
PDF = b"%PDF-1.7\n" + bytes(range(256)) * 1200 + b"\n%%EOF"          # ~307 KB: birkaç 64 KB'lik parça
CSP_SAYFA = "default-src 'none'; style-src 'unsafe-inline'; img-src data:; frame-ancestors https://maestro.ornek.com; sandbox"
OZEL = "Kasadaki tutar 12.400 TL"                                       # belge içeriği: biletsiz hiçbir yanıtta görünmemeli
K = "/api/ortak/kutuphane"


def kart(aid, surum=2, tur="belge-pdf", **ek):
    k = {"id": aid, "baslik": "Aralık Tahsilat Raporu", "tur": tur, "tur_adi": "PDF belge", "ozet": "rapor | 2 sayfa | Aralık tahsilatı %91.",
         "ajan": {"key": "ceyda", "ad": "Ceyda SOLMAZ", "avatar_url": "https://ortak.ornek.com/genel/avatar/ceyda.jpg"}, "sirket": "Örnek Lojistik A.Ş.",
         "etiketler": ["tahsilat"], "gorev": "UBD-12", "gorev_url": "https://engine.ornek.com/UBD/issues/UBD-12", "cari": None, "surum": surum,
         "guncelleme": "2026-12-09T14:02:11+03:00", "boyut": len(PDF), "sayfa": 2, "bicimler": ["pdf"],
         "onizleme_url": "/api/v1/konsol/artefakt/%s/onizleme?surum=%d" % (aid, surum), "durum": "yayinda", "genel": False,
         "baglanti": "artefakt:" + aid, "derin_baglanti": "https://maestro.ornek.com/#kutuphane/" + aid}
    k.update(ek)
    return k


class SahteKutuphane:
    """Ubden Ortak 0.4.8 konsol/artefakt yüzeyinin sınama taklidi (yanıt biçimleri ortak/belge.py ve sunucu.py ile aynı)."""

    def __init__(self):
        self.cagrilar, self.belirtecler, self.ret, self.kabul = [], [], None, {TOKEN}
        self.durum = {A1: "yayinda", A2: "yayinda"}

    def yazmalar(self):
        return [c for c in self.cagrilar if c[0] == "POST"]

    def uygulama(self):
        @web.middleware
        async def kimlik(req, handler):
            self.belirtecler.append(req.headers.get("Authorization"))
            govde = await req.json() if req.can_read_body else None
            self.cagrilar.append((req.method, req.path_qs, govde))
            if req.headers.get("Authorization", "")[7:] not in self.kabul:
                return web.json_response({"hata": "kimlik"}, status=401)
            if self.ret:
                return web.json_response(self.ret[1], status=self.ret[0])
            req["govde"] = govde or {}
            return await handler(req)

        def yok(aid):
            return web.json_response({"tamam": False, "kod": 4, "metin": "hata: artefakt yok ya da sana kapalı: %s" % aid}, status=404)

        async def liste(req):
            return web.json_response({"kartlar": [kart(A1), kart(A2, 1, "tablo-xlsx"), {"id": "../etc", "baslik": "bozuk"}], "toplam": 2, "sayfa": int(req.query.get("sayfa") or 1),
                                      "sayfa_boyu": 24, "sayfa_sayisi": 1, "turler": {"belge-pdf": 1, "tablo-xlsx": 1, "uydurma": 9}, "depo": "s3"})

        async def ayrinti(req):
            aid = req.match_info["id"]
            if aid not in self.durum:
                return yok(aid)
            d = lambda n, b: {"bicim": b, "ad": "rapor.%s" % b, "mime": "application/pdf", "boyut": len(PDF), "sha256": "ab" * 32, "sayfa": 2, "s3": True,   # noqa: E731
                              "icerik_url": "/api/v1/konsol/artefakt/%s/icerik?surum=%d&bicim=%s" % (aid, n, b), "indir_url": "/api/v1/konsol/artefakt/%s/indir?surum=%d&bicim=%s" % (aid, n, b)}
            return web.json_response({"kart": kart(aid, durum=self.durum[aid]), "olusturma": "2026-12-09T13:00:00+03:00", "bitis": None, "proje": None, "sablon": "rapor", "dil": "tr",
                                      "notlar": [{"tarih": "2026-12-09T14:00:00+03:00", "metin": "oranı düzelt", "kaynak": "konsol:sahip@ornek.com", "surum": 1}],
                                      "disa_aktarim": ["docx", "html", "pdf"], "duzenlenebilir": True,
                                      "surumler": [{"surum": n, "yazar": {"key": "ceyda", "ad": "Ceyda SOLMAZ", "avatar_url": None}, "notu": "oran düzeltildi" if n == 2 else "",
                                                    "olusturma": "2026-12-09T14:02:11+03:00", "ozet": "özet v%d" % n, "dosyalar": [d(n, "pdf")],
                                                    "onizleme_url": "/api/v1/konsol/artefakt/%s/onizleme?surum=%d" % (aid, n)} for n in (2, 1)]})

        async def kart_(req):
            aid = req.match_info["id"]
            return web.json_response({"kart": kart(aid, durum=self.durum[aid])}) if aid in self.durum else yok(aid)

        async def dosya(req):
            aid, ne, q = req.match_info["id"], req.match_info["ne"], req.query
            if aid not in self.durum:
                return yok(aid)
            ortak = {"X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", "Cross-Origin-Resource-Policy": "same-site"}
            if ne == "onizleme":
                b = dict(ortak, ETag='"cf08e925ab722b56"', **{"Cache-Control": "private, max-age=86400, immutable", "Content-Security-Policy": "frame-ancestors https://maestro.ornek.com",
                                                             "Content-Disposition": 'inline; filename="onizleme.webp"'})
                if req.headers.get("If-None-Match") == b["ETag"]:
                    return web.Response(status=304, headers=b)
                return web.Response(body=b"RIFF\x00\x00\x00\x00WEBPVP8 " + b"\x01" * 600, content_type="image/webp", headers=b)
            bicim = q.get("bicim")
            if ne == "indir" and q.get("yonlendir") == "1":
                return web.Response(status=302, headers={"Location": "https://s3.ornek.com/kova/artefakt/2026/%s/v2/rapor.pdf?X-Amz-Signature=abc" % aid, "Cache-Control": "private, no-store"})
            if ne == "icerik" and bicim in (None, "xlsx"):
                return web.json_response({"bicim": "izgara", "id": aid, "surum": int(q.get("surum") or 1), "ad": "Faturalar", "sayfalar": ["Faturalar", "Özet"], "ozel": OZEL,
                                          "sutunlar": [{"ad": "Fatura no", "tur": "metin", "hiza": ""}, {"ad": "Tutar", "tur": "para", "hiza": "sag"}],
                                          "satirlar": [["UBD-0041", "41.000,00 TL"]], "toplam": ["Toplam", "41.000,00 TL"], "satir_sayisi": 1, "sayfa_no": q.get("sayfa"), "satir": q.get("satir")},
                                         headers={"Cache-Control": "private, no-store"})
            if bicim == "html":
                csp = CSP_SAYFA if q.get("surum") != "7" else "frame-ancestors https://maestro.ornek.com"        # sürüm 7: korumasız HTML (hatalı servis)
                return web.Response(body=("<p>%s</p><script>alert(1)</script>" % OZEL).encode(), content_type="text/html", charset="utf-8",
                                    headers=dict(ortak, **{"Content-Security-Policy": csp, "Content-Disposition": 'inline; filename="rapor.html"', "Cache-Control": "private, no-store"}))
            b = dict(ortak, ETag='"a021d12ea443bbe3"', **{"Content-Security-Policy": "frame-ancestors https://maestro.ornek.com", "Cache-Control": "private, no-store",
                                                         "Content-Disposition": '%s; filename="rapor.pdf"' % ("attachment" if ne == "indir" else "inline")})
            if q.get("surum") == "9":                                  # uzunluğu bildirilmeyen akış (parçalı aktarım)
                r = web.StreamResponse(headers=dict(b, **{"Content-Type": "application/pdf"}))
                await r.prepare(req)
                for i in range(0, len(PDF), 50000):
                    await r.write(PDF[i:i + 50000])
                await r.write_eof()
                return r
            return web.Response(body=PDF, content_type="application/pdf", headers=b)

        async def islem(req):
            aid, ne, g = req.match_info["id"], req.match_info["ne"], req["govde"]
            if aid not in self.durum:
                return yok(aid)
            if ne in ("arsivle", "geri-al"):
                self.durum[aid] = "arsiv" if ne == "arsivle" else "yayinda"
                return web.json_response({"id": aid, "durum": self.durum[aid]})
            if ne == "yorum":
                return web.json_response({"id": aid, "not_sayisi": 2, "goreve_yazildi": True, "gorev": "UBD-12"})
            return web.json_response({"tamam": False, "kod": 4, "metin": "hata: bilinmeyen işlem"}, status=404)

        app = web.Application(middlewares=[kimlik])
        app.router.add_get("/api/v1/konsol/artefakt", liste)
        app.router.add_get("/api/v1/konsol/artefakt/{id}", ayrinti)
        app.router.add_get("/api/v1/konsol/artefakt/{id}/kart", kart_)
        app.router.add_get("/api/v1/konsol/artefakt/{id}/{ne}", dosya)
        app.router.add_post("/api/v1/konsol/artefakt/{id}/{ne}", islem)
        return app


class PanelKutuphaneSinamalari(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.kut = SahteKutuphane()
        self.ks = TestServer(self.kut.uygulama())
        await self.ks.start_server()
        self.addAsyncCleanup(self.ks.close)
        self.ayar = {"MAESTRO_CF_TAKIM": TAKIM, "MAESTRO_CF_AUD": AUD, "MAESTRO_SAHIP_EPOSTA": "sahip@ornek.com"}
        anahtarlar = cf_erisim.anahtarlar_coz(jwks())
        self.token_cagri = []

        def yama(ad, deger):
            eski = getattr(panel, ad)
            setattr(panel, ad, deger)
            self.addCleanup(setattr, panel, ad, eski)

        async def cf_anahtarlar(takim, yenile=False):
            return anahtarlar

        async def ortak_token(yenile=False):
            self.token_cagri.append(yenile)
            return TOKEN if not getattr(self, "eski_token", None) or yenile else self.eski_token

        yama("ORTAK_ENGINE", "https://engine.ornek.com")
        yama("ORTAK_KOK", str(self.ks.make_url("/")).rstrip("/"))
        yama("ortak_token", ortak_token)
        yama("ops_env", lambda: dict(self.ayar))
        yama("cf_anahtarlar", cf_anahtarlar)
        for b in (panel.KUT_BILET, panel.KUT_KART):
            b.clear()
            self.addCleanup(b.clear)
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

    async def bilet(self, aid=A1, **govde):
        r = await self.yaz("%s/%s/bilet" % (K, aid), dict({"amac": "icerik"}, **govde))
        j = await r.json()
        self.assertEqual((r.status, j["tamam"]), (200, True), j)
        return j

    # ------------------------------------------------------------------ okuma (aynı kaynak)
    async def test_liste_kartlar_onizleme_yolu_ve_belirtec(self):
        r = await self.c.get(K)
        j, ham = await r.json(), await r.text()
        self.assertEqual((r.status, j["tamam"], [k["id"] for k in j["kartlar"]], j["toplam"], j["sayfa_sayisi"], j["depo"]), (200, True, [A1, A2], 2, 1, "s3"))
        self.assertEqual(j["kartlar"][0]["onizleme_url"], "%s/%s/onizleme?surum=2" % (K, A1), "servisin yolu panelin vekil yoluna çevrilir")
        self.assertEqual(j["turler"], {"belge-pdf": 1, "tablo-xlsx": 1}, "bilinmeyen tür sayılmaz")
        self.assertNotIn("/api/v1/", ham)
        self.assertNotIn(TOKEN, ham)
        self.assertIn("no-store", r.headers["Cache-Control"])
        self.assertEqual(set(self.kut.belirtecler), {"Bearer " + TOKEN})
        self.assertEqual(self.kut.yazmalar(), [])

    async def test_suzgecler_temizlenir(self):
        await self.c.get(K, params={"tur": "belge-pdf", "sirket": "Örnek\x00 A.Ş.", "ajan": "ceyda", "q": "  tahsilat  ", "sayfa": "2", "durum": "arsiv", "limit": "12", "gorev": "UBD-12"})
        yol = self.kut.cagrilar[-1][1]
        for parca in ("tur=belge-pdf", "ajan=ceyda", "q=tahsilat", "sayfa=2", "durum=arsiv", "limit=12", "gorev=UBD-12", "sirket=%C3%96rnek+A.%C5%9E."):
            self.assertIn(parca, yol)
        await self.c.get(K, params={"tur": "x'; DROP", "ajan": "../ceyda", "sayfa": "0", "durum": "silinmis", "limit": "9999", "gorev": "ubd", "kaynak": "konsol:kotu", "yonlendir": "1"})
        self.assertEqual(self.kut.cagrilar[-1][1], "/api/v1/konsol/artefakt", "kalıba uymayan ve bilinmeyen süzgeç servise gitmez")

    async def test_ayrinti_dosya_adresleri_cikarilir(self):
        r = await self.c.get("%s/%s" % (K, A1))
        j, ham = await r.json(), await r.text()
        self.assertEqual((r.status, j["kart"]["id"], [s["surum"] for s in j["surumler"]], j["disa_aktarim"]), (200, A1, [2, 1], ["docx", "html", "pdf"]))
        self.assertEqual(j["surumler"][0]["onizleme_url"], "%s/%s/onizleme?surum=2" % (K, A1))
        self.assertEqual(set(j["surumler"][0]["dosyalar"][0]), {"bicim", "ad", "mime", "boyut", "sha256", "sayfa", "s3", "sure", "genislik", "yukseklik"})
        self.assertNotIn("icerik_url", ham)
        self.assertNotIn("/api/v1/", ham)
        self.assertEqual(j["notlar"][0]["metin"], "oranı düzelt")

    async def test_kart_kisa_bellek_ve_yok(self):
        for _ in range(3):
            r = await self.c.get("%s/%s/kart" % (K, A1))
            self.assertEqual((r.status, (await r.json())["kart"]["id"]), (200, A1))
        self.assertEqual(len(self.kut.cagrilar), 1, "aynı tutamaç birçok iletide geçer: tek servis isteği")
        for _ in range(2):
            r = await self.c.get("%s/%s/kart" % (K, YOK))
            self.assertEqual((r.status, (await r.json())["kod"]), (404, "yok"))
        self.assertEqual(len(self.kut.cagrilar), 2, "'yok' da kısa süre bellekte")
        panel.KUT_KART[A1] = (panel.KUT_KART[A1][0] - panel.KUT_KART_OMRU - 1, panel.KUT_KART[A1][1])
        await self.c.get("%s/%s/kart" % (K, A1))
        self.assertEqual(len(self.kut.cagrilar), 3, "ömrü dolan kart yeniden okunur")

    async def test_kimlik_kalibi_disindaki_yol_yok(self):
        for yol in ("/a_123", "/a_3F9C2B7E41D05A68", "/a_3f9c2b7e41d05a68x/kart", "/..%2Fonay/kart", "/%s/paylasim" % A1, "/%s/kaynak" % A1):
            r = await self.c.get(K + yol)
            self.assertIn(r.status, (404, 405), yol)
        self.assertEqual(self.kut.cagrilar, [])

    async def test_onizleme_onbellek_ve_304(self):
        r = await self.c.get("%s/%s/onizleme?surum=2" % (K, A1))
        govde = await r.read()
        self.assertEqual((r.status, r.content_type, govde[:4]), (200, "image/webp", b"RIFF"))
        self.assertEqual(r.headers["Cache-Control"], "private, max-age=86400, immutable")
        self.assertEqual(r.headers["ETag"], '"cf08e925ab722b56"')
        self.assertEqual(r.headers["X-Content-Type-Options"], "nosniff")
        self.assertEqual(self.kut.cagrilar[-1][1], "/api/v1/konsol/artefakt/%s/onizleme?surum=2" % A1)
        r = await self.c.get("%s/%s/onizleme" % (K, A1), headers={"If-None-Match": '"cf08e925ab722b56"'})
        self.assertEqual((r.status, await r.read()), (304, b""))
        await self.c.get("%s/%s/onizleme?surum=2;rm" % (K, A1))
        self.assertEqual(self.kut.cagrilar[-1][1], "/api/v1/konsol/artefakt/%s/onizleme" % A1, "bozuk sürüm sorgusu atılır")

    # ------------------------------------------------------------------ içerik ve indirme: yalnız biletle
    async def test_icerik_biletsiz_acilmaz(self):
        for yol in ("%s/%s/icerik" % (K, A1), "%s/%s/indir" % (K, A1), "%s/%s/icerik?bilet=uydurma-bilet-0123456789abcdef" % (K, A1), "%s/%s/icerik?surum=2&bicim=pdf" % (K, A1)):
            r = await self.c.get(yol)
            ham = await r.read()
            self.assertEqual(r.status, 403, yol)
            self.assertNotIn(b"%PDF", ham)
        self.assertEqual(self.kut.cagrilar, [], "biletsiz istek servise hiç gitmez")

    async def test_bilet_yalniz_sahibinin_kapisindan(self):
        yol, govde = "%s/%s/bilet" % (K, A1), {"amac": "icerik"}
        for ad, r in (("başlıksız", await self.c.post(yol, json=govde)),
                      ("özel başlık yok", await self.yaz(yol, govde, **{"X-Maestro-Posta": None})),
                      ("başka kaynak", await self.yaz(yol, govde, Origin="https://kotu.ornek")),
                      ("tünel dışı", await self.yaz(yol, govde, **{"Cf-Ray": None})),
                      ("belirteçsiz", await self.yaz(yol, govde, **{"Cf-Access-Jwt-Assertion": None})),
                      ("başka kişi", await self.yaz(yol, govde, **{"Cf-Access-Jwt-Assertion": jwt_uret(email="baskasi@ornek.com")})),
                      ("yerel anahtar", await self.c.post(yol, json=govde, headers={"X-Maestro-Yerel": panel.yerel_anahtar()}))):
            self.assertEqual(r.status, 403, ad)
            self.assertNotIn("bilet", await r.json(), ad)
        self.assertEqual(panel.KUT_BILET, {})
        for kotu in ({"amac": "sil"}, {"amac": "icerik", "surum": "2"}, {"amac": "icerik", "surum": True}, {"amac": "icerik", "bicim": "../pdf"}, {"amac": "indir", "surum": 0}):
            r = await self.yaz(yol, kotu)
            self.assertEqual((r.status, (await r.json())["kod"]), (400, "gecersiz"), kotu)

    async def test_pdf_akisi_parca_parca_ve_basliklar(self):
        okunan = []
        asil = aiohttp.StreamReader.iter_chunked

        def say(akis, n):
            okunan.append(n)
            return asil(akis, n)
        aiohttp.StreamReader.iter_chunked = say
        self.addCleanup(setattr, aiohttp.StreamReader, "iter_chunked", asil)
        b = await self.bilet(surum=2, bicim="pdf")
        self.assertTrue(b["url"].startswith("%s/%s/icerik?bilet=" % (K, A1)))
        self.assertEqual(b["sure"], panel.KUT_BILET_OMRU)
        r = await self.c.get(b["url"], headers={"Sec-Fetch-Site": "same-origin", "Sec-Fetch-Dest": "iframe"})
        govde = await r.read()
        self.assertEqual((r.status, r.content_type, govde), (200, "application/pdf", PDF))
        self.assertIn(65536, okunan, "gövde belleğe alınmadan 64 KB'lik parçalarla aktarılır")
        self.assertEqual(r.headers["Content-Length"], str(len(PDF)))
        self.assertEqual(r.headers["Content-Disposition"], 'inline; filename="rapor.pdf"')
        self.assertEqual(r.headers["Content-Security-Policy"], "frame-ancestors 'self'", "çerçeveleyen kaynak panelin kendisi")
        self.assertIn("no-store", r.headers["Cache-Control"])
        self.assertEqual(r.headers["X-Content-Type-Options"], "nosniff")
        self.assertEqual(self.kut.cagrilar[-1][1], "/api/v1/konsol/artefakt/%s/icerik?surum=2&bicim=pdf" % A1)
        self.assertNotIn("Authorization", r.headers)

    async def test_bilet_surum_ve_bicimi_baglar(self):
        b = await self.bilet(surum=1, bicim="pdf")
        await self.c.get(b["url"] + "&surum=2&bicim=html&yonlendir=1")
        self.assertEqual(self.kut.cagrilar[-1][1], "/api/v1/konsol/artefakt/%s/icerik?surum=1&bicim=pdf" % A1, "adresle başka sürüm ya da biçim istenemez")
        r = await self.c.get(b["url"].replace(A1, A2))
        self.assertEqual(r.status, 403, "bilet başka artefaktta geçmez")
        r = await self.c.get(b["url"].replace("/icerik?", "/indir?"))
        self.assertEqual(r.status, 403, "içerik bileti indirme için geçmez")
        r = await self.c.get(b["url"], headers={"Sec-Fetch-Site": "cross-site"})
        self.assertEqual(r.status, 403, "başka siteden gömme reddedilir")
        r = await self.c.get(b["url"], headers={"Origin": "https://kotu.ornek"})
        self.assertEqual(r.status, 403)
        self.assertEqual((await self.c.get(b["url"])).status, 200, "süresi içinde yeniden kullanılabilir (görüntüleyici dosyayı yeniden ister)")
        panel.KUT_BILET[b["bilet"]]["bitis"] -= panel.KUT_BILET_OMRU + 1
        r = await self.c.get(b["url"], headers={"Sec-Fetch-Dest": "iframe"})
        self.assertEqual((r.status, r.content_type), (403, "text/html"), "çerçevede süresi dolan bilet okunur bir sayfa döner")
        self.assertIn("süresi doldu", await r.text())
        self.assertNotIn(b["bilet"], panel.KUT_BILET)

    async def test_html_korumali_gelir_korumasiz_eke_doner(self):
        b = await self.bilet(surum=2, bicim="html")
        r = await self.c.get(b["url"])
        self.assertEqual((r.status, r.content_type), (200, "text/html"))
        csp = r.headers["Content-Security-Policy"]
        self.assertTrue(csp.endswith("; sandbox; frame-ancestors 'self'"), csp)
        self.assertIn("default-src 'none'", csp)
        self.assertNotIn("maestro.ornek.com", csp)
        self.assertTrue(r.headers["Content-Disposition"].startswith("inline"))
        b = await self.bilet(surum=7, bicim="html")
        r = await self.c.get(b["url"])
        self.assertEqual(r.status, 200)
        self.assertTrue(r.headers["Content-Disposition"].startswith("attachment"), "sandbox'sız HTML panelin kaynağında AÇILMAZ")
        self.assertEqual(r.content_type, "application/octet-stream")

    async def test_tablo_izgarasi_ve_sayfa_sorgusu(self):
        b = await self.bilet(A2, surum=1, bicim="xlsx")
        r = await self.c.get(b["url"] + "&sayfa=1&satir=500")
        j = await r.json()
        self.assertEqual((r.status, j["bicim"], j["sayfalar"], j["sayfa_no"], j["satir"]), (200, "izgara", ["Faturalar", "Özet"], "1", "500"))
        self.assertTrue(r.headers["Content-Disposition"].startswith("inline"))
        await self.c.get(b["url"] + "&sayfa=99&satir=1e9")
        self.assertEqual(self.kut.cagrilar[-1][1], "/api/v1/konsol/artefakt/%s/icerik?surum=1&bicim=xlsx" % A2, "sınır dışı sayfa / satır atılır")

    async def test_indirme_ek_olarak_ve_yonlendirme(self):
        b = await self.bilet(amac="indir", surum=2, bicim="pdf")
        r = await self.c.get(b["url"])
        self.assertEqual((r.status, await r.read()), (200, PDF))
        self.assertEqual(r.headers["Content-Disposition"], 'attachment; filename="rapor.pdf"')
        r = await self.c.get(b["url"] + "&yonlendir=1", allow_redirects=False)
        self.assertEqual(r.status, 302)
        self.assertTrue(r.headers["Location"].startswith("https://s3.ornek.com/"))
        self.assertIn("no-store", r.headers["Cache-Control"])
        b = await self.bilet(surum=2, bicim="pdf")
        await self.c.get(b["url"] + "&yonlendir=1", allow_redirects=False)
        self.assertNotIn("yonlendir", self.kut.cagrilar[-1][1], "içerik bileti yönlendirme isteyemez")

    async def test_boyut_siniri(self):
        eski = panel.KUT_AKIS_SINIR
        panel.KUT_AKIS_SINIR = 100_000
        self.addCleanup(setattr, panel, "KUT_AKIS_SINIR", eski)
        b = await self.bilet(surum=2, bicim="pdf")
        r = await self.c.get(b["url"])
        self.assertEqual((r.status, (await r.json())["kod"]), (413, "buyuk"), "uzunluğu bildirilen büyük dosya hiç aktarılmaz")
        b = await self.bilet(surum=9, bicim="pdf")
        with self.assertRaises(aiohttp.ClientError, msg="uzunluğu bildirilmeyen akış sınırda kesilir (yarım dosya tam sanılmaz)"):
            r = await self.c.get(b["url"])
            govde = await r.read()
            raise AssertionError("akış kesilmedi: %d bayt geldi" % len(govde))
        panel.KUT_AKIS_SINIR = eski
        b = await self.bilet(surum=9, bicim="pdf")
        r = await self.c.get(b["url"])
        self.assertEqual(await r.read(), PDF, "uzunluğu bildirilmeyen akış sınırın altında eksiksiz geçer")

    # ------------------------------------------------------------------ yazma (kapı + kaynak)
    async def test_arsiv_geri_al_ve_not_kapida_kaynak_kapidan(self):
        for yol, govde in (("%s/%s/arsivle" % (K, A1), {}), ("%s/%s/geri-al" % (K, A1), {}), ("%s/%s/yorum" % (K, A1), {"metin": "oranı %91 yap"})):
            for ad, r in (("başlıksız", await self.c.post(yol, json=govde)), ("başka kişi", await self.yaz(yol, govde, **{"Cf-Access-Jwt-Assertion": jwt_uret(email="baskasi@ornek.com")})),
                          ("yerel anahtar", await self.c.post(yol, json=govde, headers={"X-Maestro-Yerel": panel.yerel_anahtar()}))):
                self.assertEqual(r.status, 403, (yol, ad))
        self.assertEqual(self.kut.cagrilar, [], "kapıdan geçmeyen istek servise gitmez")
        await self.c.get("%s/%s/kart" % (K, A1))
        r = await self.yaz("%s/%s/arsivle" % (K, A1), {"kaynak": "konsol:kotu@ornek.com", "durum": "silindi"})
        self.assertEqual((r.status, await r.json()), (200, {"tamam": True, "id": A1, "durum": "arsiv"}))
        self.assertEqual(self.kut.yazmalar()[-1], ("POST", "/api/v1/konsol/artefakt/%s/arsivle" % A1, {"kaynak": "konsol:sahip@ornek.com"}), "kaynak tarayıcıdan alınmaz")
        self.assertNotIn(A1, panel.KUT_KART, "durum değişince kart belleği düşer")
        r = await self.yaz("%s/%s/geri-al" % (K, A1), {})
        self.assertEqual((await r.json())["durum"], "yayinda")
        with self.assertLogs(panel.GUNLUK, "INFO") as gunluk:
            r = await self.yaz("%s/%s/yorum" % (K, A1), {"metin": "  Özetteki oranı %91 yap  ", "kaynak": "konsol:kotu@ornek.com", "gorev": "UBD-99"})
        j = await r.json()
        self.assertEqual((r.status, j["tamam"], j["not_sayisi"], j["goreve_yazildi"], j["gorev"], j["gorev_url"]), (200, True, 2, True, "UBD-12", "https://engine.ornek.com/UBD/issues/UBD-12"))
        self.assertEqual(self.kut.yazmalar()[-1], ("POST", "/api/v1/konsol/artefakt/%s/yorum" % A1, {"metin": "Özetteki oranı %91 yap", "kaynak": "konsol:sahip@ornek.com"}))
        self.assertNotIn("oranı", "\n".join(gunluk.output), "not metni günlüğe yazılmaz")
        for kotu in ("", " ", "x", "y" * (panel.KUT_NOT_SINIR + 1), 12, None):
            r = await self.yaz("%s/%s/yorum" % (K, A1), {"metin": kotu})
            self.assertEqual((r.status, (await r.json())["kod"]), (400, "gecersiz"), repr(kotu)[:20])

    # ------------------------------------------------------------------ hata eşlemesi
    async def test_hata_eslemesi(self):
        for durum, govde, beklenen, kod in ((404, {"tamam": False, "kod": 4, "metin": "hata: artefakt yok"}, 404, "yok"), (409, {"tamam": False, "metin": "hata: değişiklik yok"}, 409, "cakisma"),
                                            (429, {"tamam": False, "metin": "hata: çok hızlı"}, 429, "hiz"), (400, {"tamam": False, "metin": "hata: yorum boş"}, 400, "gecersiz"),
                                            (403, {"tamam": False, "kod": 7, "metin": "hata: bu uç yalnız sahibine açık"}, 502, "servis_yok"), (500, {"tamam": False, "metin": "hata: işlem tamamlanamadı"}, 502, "servis_yok")):
            self.kut.ret = (durum, govde)
            panel.KUT_KART.clear()
            for r in (await self.c.get(K), await self.c.get("%s/%s" % (K, A1)), await self.c.get("%s/%s/onizleme" % (K, A1)), await self.yaz("%s/%s/yorum" % (K, A1), {"metin": "deneme notu"})):
                j = await r.json()
                self.assertEqual((r.status, j["tamam"], j["kod"]), (beklenen, False, kod), (durum, str(r.url)))
                self.assertNotIn(TOKEN, json.dumps(j))
        self.kut.ret = None
        b = await self.bilet(YOK, surum=1, bicim="pdf")
        r = await self.c.get(b["url"])
        self.assertEqual((r.status, (await r.json())["kod"]), (404, "yok"), "dosya ucunda servis hatası JSON olarak döner")

    async def test_servis_yok_ve_belirtec_yenileme(self):
        self.eski_token = "suresi-dolmus-belirtec-0123456789"
        r = await self.c.get(K)
        self.assertEqual(r.status, 200)
        self.assertEqual(self.token_cagri, [False, True], "401'de belirteç bir kez yeniden okunur")
        b = await self.bilet(surum=2, bicim="pdf")
        self.token_cagri.clear()
        r = await self.c.get(b["url"])
        self.assertEqual((r.status, await r.read(), self.token_cagri), (200, PDF, [False, True]), "akış ucu da 401'de bir kez yeniler")
        self.kut.kabul = set()
        r = await self.c.get(b["url"])
        self.assertEqual((r.status, (await r.json())["erisim"]), (502, False))
        await self.ks.close()
        for r in (await self.c.get(K), await self.c.get("%s/%s/onizleme" % (K, A1)), await self.c.get(b["url"])):
            j = await r.json()
            self.assertEqual((r.status, j["tamam"], j["erisim"], j["kod"]), (502, False, False, "servis_yok"))
            self.assertNotIn(TOKEN, json.dumps(j))

    # ------------------------------------------------------------------ kapalılık
    def test_maestro_oturumuna_ve_masaya_kapali(self):
        komutlar = ["curl -s http://127.0.0.1:8081%s/%s/icerik?bilet=x" % (K, A1), "curl -s -X POST http://127.0.0.1:8081%s/%s/yorum -d '{\"metin\":\"x\"}'" % (K, A1),
                    "curl -s -X POST http://127.0.0.1:8081%s/%s/bilet" % (K, A1), "python3 -c \"import urllib.request as u; u.urlopen('http://localhost:8081%s')\"" % K]
        for k in komutlar:
            self.assertTrue(panel.HER_ZAMAN_KORUMA.search(k), "koruma kalıbı yakalamalı: " + k)
        with open(os.path.join(BURA, "..", "pi", "calisma-alani", ".claude", "settings.json"), encoding="utf-8") as f:
            deny = json.load(f)["permissions"]["deny"]
        kaliplar = [d[5:-1] for d in deny if d.startswith("Bash(")]
        for k in komutlar[:3]:
            self.assertTrue(any(fnmatch.fnmatchcase(k, p) for p in kaliplar), "deny listesi (Bash(*/api/ortak/*)) kapsamalı: " + k)
        for yontem, yol in (("GET", K), ("GET", "%s/%s" % (K, A1)), ("GET", "%s/%s/kart" % (K, A1)), ("GET", "%s/%s/icerik" % (K, A1)), ("POST", "%s/%s/bilet" % (K, A1)),
                            ("GET", "/kutuphane.js"), ("GET", "/api/mcp/durum"), ("GET", "/mcp.js")):
            self.assertFalse(masa.http_izinli(yontem, yol, yol), "masa bağlantısına kapalı olmalı: %s %s" % (yontem, yol))

    async def test_statik_dosyalar_ve_surum_grubu(self):
        for ad, tur, iz in (("kutuphane.js", "text/javascript", "rotaCoz"), ("kutuphane.css", "text/css", ".kt-pencere"), ("mcp.js", "text/javascript", "satirModeli")):
            r = await self.c.get("/" + ad)
            self.assertEqual((r.status, r.content_type), (200, tur), ad)
            self.assertIn(iz, await r.text())
            self.assertEqual(r.headers["Cache-Control"], "private, no-cache", "ETag ile doğrulanır (2026-12-10; test_panel_duzen)")
            self.assertIn(ad, panel.STATIK_GRUPLARI["konsol"], "sayfa sürüm özeti yeni dosyaları da kapsar")
        html = await (await self.c.get("/")).text()
        # v5 (2026-12-10): kutuphane.js ilk yüklemede istenmez; düğmeyi tembel.js çizer ve modülü ilk gerektiğinde yükler (tembel_sayfa.test.mjs)
        for parca in ('<script type="module" src="tembel.js"></script>', '<script type="module" src="mcp.js"></script>', '<link rel="stylesheet" href="/kutuphane.css">'):
            self.assertIn(parca, html)
        self.assertNotIn('src="kutuphane.js"', html)
        self.assertLess(html.index('src="ofis.js"'), html.index('src="tembel.js"'), "Kütüphane düğmesi Ofis'in yanına eklenir: sıra önemli")
        self.assertIn("kutuphane: './kutuphane.js'", await (await self.c.get("/tembel.js")).text())
        md = await (await self.c.get("/md.js")).text()
        self.assertNotRegex(md, r"(?m)^\s*import\s", "md.js başka modül içe almaz (masa bağlantısı yalnız /md.js'i alabilir)")


if __name__ == "__main__":
    if sys.platform == "win32":
        import asyncio
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    unittest.main()
