# -*- coding: utf-8 -*-
"""Konsolun 2026-12-10 düzen değişiklikleri (panel tarafı): (1) uzaktan kumanda (Remote Control) kalıntıları kalktı, (2) Ayarlar
sayfası ve düzen dosyaları sunuluyor, (3) eski ayarların hepsi yeni sayfada bir bölümde duruyor.

Uzaktan kumandanın panelde kendi ucu hiç olmadı (başlıktaki "Remote" yalnız claude.ai/code bağlantısıydı; durum ucu tmux
ekranından "kapasite" ve "bagli" okuyordu). Sınananlar: o alanlar ve tmux okuması yok; yönlendiricide uzak/remote yolu yok ve
olası adresler 404; koruma kalıbında remote kalıbı yok ama MAESTRO_OTO_UZAKTA (sahibi uzaktayken otomatik onay; ayrı özellik)
duruyor; sayfada "Remote" düğmesi ve "Uzak oturum" satırı yok, Terminal bağlantısı ve süreç özeti duruyor.

Çalıştırma:  python -m unittest test_panel_duzen -v   (sunucu/posta içinde)
"""
import inspect
import os
import re
import sys
import tempfile
import unittest
import aiohttp
import time
import asyncio
from unittest import mock

BURA = os.path.dirname(os.path.abspath(__file__))
os.environ["MAESTRO_POSTA_KOK"] = BURA
sys.path.insert(0, BURA)
sys.path.insert(0, os.path.join(BURA, "..", "pi", "panel"))
from aiohttp.test_utils import TestClient, TestServer  # noqa: E402

import masa  # noqa: E402
import panel  # noqa: E402

STATIK = os.path.join(BURA, "..", "pi", "panel", "static")
# Eski tek sütunlu ayar penceresindeki (2026-12-10 öncesi) bütün denetim ve gösterge kimlikleri → yeni bölümü
ESKI_AYARLAR = {
    "aYukle": "genel", "aYukleNot": "genel", "sifirla": "genel",
    "aBildirim": "bildirimler", "aBildirimNot": "bildirimler", "aBildirimDene": "bildirimler",
    "sesliYanit": "ses", "aMik": "ses", "aBasKonusSatir": "ses", "aBasKonus": "ses", "aMikDurum": "ses", "aMikC": "ses", "aMikAd": "ses", "aBekleme": "ses", "aSurekli": "ses", "aUyan": "ses",
    "aIsaret": "ses", "aYerel": "ses", "aAlkis": "ses", "aAlkisH": "ses", "aAlkisHD": "ses", "aSes": "ses", "aTts": "ses", "aKota": "ses", "aKotaC": "ses",
    "aYenileme": "ses", "aOturum": "ses",
    "aModel": "model", "aKullanim": "model", "aYedek": "model", "aYedekDurum": "model", "aYedekC": "model", "aYedekAcik": "model", "aYedekGunluk": "model",
    "aYedekAylik": "model", "aYedekAnahtar": "model", "aYedekKomutKutu": "model", "aYedekKomut": "model", "aYedekKaydet": "model", "aYedekDon": "model",
    "aYedekSina": "model", "aYedekYokla": "model", "aYedekSonuc": "model",
    "aIzin": "izinler", "aIzinAlt": "izinler",
    "ayMcp": "baglantilar",                    # eski "MCP sunucuları · Aç" satırının yerine gömülü sayfa
}
BOLUMLER = ["genel", "ses", "model", "izinler", "baglantilar", "bildirimler", "cihazlar", "kurulum", "hakkinda"]


def oku(ad):
    with open(os.path.join(STATIK, ad), encoding="utf-8") as f:
        return f.read()


def bolumler(html):
    """{bölüm kimliği: bölümün HTML'i} (section[data-bolum] … </section>)"""
    return {m.group(1): m.group(0) for m in re.finditer(r'<section class="ay-bolum" id="ay-([a-z]+)" data-bolum="\1".*?</section>', html, re.S)}


class UzakKaldirildi(unittest.IsolatedAsyncioTestCase):
    def test_durum_tmux_ekranini_okumaz(self):
        kaynak = inspect.getsource(panel.durum)
        kod = "\n".join(s for s in kaynak.splitlines() if not s.strip().startswith("#"))
        for parca in ("tmux", "capture-pane", "Capacity", '"kapasite"', '"bagli"'):
            self.assertNotIn(parca, kod, "durum(): " + parca)
        self.assertIn('"surecler"', kod, "Claude süreçleri özeti durur")
        self.assertIn('"remote-control"', kod, "süreç etiketi durur (elle başlatılan süreç adıyla görünür)")
        self.assertIn('"maestro-terminal"', kod, "terminal servisinin durumu durur (Terminal bağlantısı ve Altyapı satırı)")

    async def test_uzak_yolu_yok_ve_404(self):
        app = panel.uygulama()
        app.on_startup.remove(panel.basla)
        app.on_cleanup.remove(panel.bitir)
        yollar = [r.resource.canonical for r in app.router.routes() if r.resource is not None]
        self.assertTrue(yollar)
        for y in yollar:
            self.assertIsNone(re.search(r"remote|uzak|kapasite", y, re.I), "yönlendiricide uzaktan kumanda yolu olmamalı: " + y)
        c = TestClient(TestServer(app))
        await c.start_server()
        self.addAsyncCleanup(c.close)
        for yontem, yol in (("GET", "/api/uzak"), ("POST", "/api/uzak"), ("GET", "/api/remote"), ("POST", "/api/remote"), ("GET", "/api/remote-control"),
                            ("POST", "/api/uzak/baslat"), ("POST", "/api/uzak/durdur"), ("GET", "/remote"), ("GET", "/uzak"), ("GET", "/api/kapasite")):
            r = await c.request(yontem, yol)
            self.assertEqual(r.status, 404, "%s %s" % (yontem, yol))
            self.assertFalse(masa.http_izinli(yontem, yol, yol), "masa izin listesinde de yok: " + yol)

    def test_koruma_listelerinde_remote_yok(self):
        # "tmux" yalnız tarayıcı terminalinin oturum kuralında geçebilir (2026-12-10, test_panel_terminal: Maestro'nun kendi oturumu
        # "terminal" tmux oturumuna dokunamaz); uzaktan kumandanın tmux ekranı okuma kalıbı geri gelmemiştir.
        terminal_kurali = re.compile(r"\|tmux\\b\S*-t\S*terminal\\b")         # kalıbın kaynak metnindeki tek tmux kuralı
        self.assertEqual(len(terminal_kurali.findall(panel.HER_ZAMAN_KORUMA.pattern)), 1)
        for ad in ("HER_ZAMAN_KORUMA", "HER_ZAMAN_IS", "HER_ZAMAN_SOR"):
            self.assertIsNone(re.search(r"remote|claude\.ai/code|tmux", terminal_kurali.sub("", getattr(panel, ad).pattern), re.I), ad)
        self.assertNotIn("remote", " ".join(panel.KORUMA_YOL_MUAF).lower())
        # MAESTRO_OTO_UZAKTA uzaktan kumanda değildir (sahibi uzaktayken otomatik onay kuralı): korumada kalır
        self.assertTrue(panel.HER_ZAMAN_KORUMA.search("sed -i s/MAESTRO_OTO_UZAKTA=sor/MAESTRO_OTO_UZAKTA=izin/ /etc/maestro/ops.env"))
        self.assertIsInstance(panel.oto_uzakta_ayari(), str)
        for ad in ("api_uzak", "uzak_baslat", "uzak_durdur", "remote_control", "api_remote"):
            self.assertFalse(hasattr(panel, ad), "panelde uzaktan kumanda işleyicisi olmamalı: " + ad)

    def test_sayfada_remote_yok_terminal_ve_surec_ozeti_var(self):
        html, app = oku("index.html"), oku("app.js")
        for parca in (">Remote<", "claude.ai/code", "Uzak oturum", 'id="uzakD"', "remote-control", 'class="uzak"', ".uzak{"):
            self.assertNotIn(parca, html, "index.html: " + parca)
        for parca in ("uzakD", "kapasite", "remote-control", "d.bagli"):
            self.assertNotIn(parca, app, "app.js: " + parca)
        self.assertIn('href="/terminal/"', html, "Terminal bağlantısı durur")
        self.assertIn('id="surecS"', html, "Claude süreçleri özeti durur")
        self.assertIn("d.surecler", app)
        for ad in ("konsol.js", "ayarlar.js", "duzen.js", "mcp.js", "yedek.js", "onaylar.js"):
            self.assertIsNone(re.search(r"claude\.ai/code|remote-control|Remote Control|#uzak|#remote", oku(ad)), ad)


class AyarlarVeDuzenDosyalari(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        app = panel.uygulama()
        app.on_startup.remove(panel.basla)
        app.on_cleanup.remove(panel.bitir)
        self.c = TestClient(TestServer(app))
        await self.c.start_server()
        self.addAsyncCleanup(self.c.close)

    async def test_statik_etag_304_ve_gzip(self):
        """REGRESYON / ölçüm (2026-12-10): sayfa her açılışta 1,1 MB'ı sıkıştırmasız ve önbelleksiz indiriyordu. Kendi dosyalarımız artık ETag ile
        doğrulanır (değişmediyse 304, gövdesiz), metin dosyaları gzip ile gider; dosya değişince ilk istekte yenisi gelir (tazelik no-store ile aynı)."""
        import gzip, tempfile, shutil
        ham = aiohttp.ClientSession(auto_decompress=False)
        self.addAsyncCleanup(ham.close)
        taban = str(self.c.make_url("/")).rstrip("/")
        for yol, tur in (("/", "text/html"), ("/konsol.js", "text/javascript"), ("/kutuphane.css", "text/css"), ("/app.js", "text/javascript")):
            async with ham.get(taban + yol, headers={"Accept-Encoding": "gzip"}) as r:
                govde = await r.read()
                vary = "Accept-Encoding, X-Maestro-Masa" if yol == "/" else "Accept-Encoding"
                self.assertEqual((r.status, r.headers["Content-Encoding"], r.headers["Cache-Control"], r.headers["Vary"]), (200, "gzip", "private, no-cache", vary), yol)
                self.assertTrue(r.headers["Content-Type"].startswith(tur), yol)
                etag = r.headers["ETag"]
            async with ham.get(taban + yol, headers={"Accept-Encoding": "identity"}) as r:
                duz = await r.read()
                self.assertEqual((r.status, r.headers.get("Content-Encoding"), r.headers["ETag"]), (200, None, etag), yol)
            self.assertEqual(gzip.decompress(govde), duz, yol)
            self.assertLess(len(govde), len(duz) * 0.6, "sıkıştırma kazancı: " + yol)
            for inm in (etag, "W/" + etag, '"baska", ' + etag, "*"):
                async with ham.get(taban + yol, headers={"If-None-Match": inm, "Accept-Encoding": "gzip"}) as r:
                    self.assertEqual((r.status, await r.read(), r.headers["ETag"], r.headers["Cache-Control"]), (304, b"", etag, "private, no-cache"), (yol, inm))
            async with ham.get(taban + yol, headers={"If-None-Match": '"eski-surum"'}) as r:
                self.assertEqual(r.status, 200, "başka ETag: tam gövde")
        self.assertIn('<meta name="maestro-surum" content="%s">' % panel.statik_ozet()["konsol"], await (await self.c.get("/")).text(), "sayfa sürümü gövdede (ETag sürümle birlikte değişir)")
        # dosya değişince: yeni gövde ve yeni ETag (bellek değişiklik zamanı + boyutla geçersizleşir)
        gecici = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, gecici, True)
        with open(os.path.join(gecici, "mcp.js"), "w", encoding="utf-8") as f:
            f.write("// birinci sürüm\n" + "x" * 3000)
        eski_kok = panel.KOK
        panel.KOK = gecici
        self.addCleanup(setattr, panel, "KOK", eski_kok)
        self.addCleanup(panel._STATIK_BELLEK.clear)
        panel._STATIK_BELLEK.clear()
        r1 = await self.c.get("/mcp.js")
        e1, g1 = r1.headers["ETag"], await r1.text()
        with open(os.path.join(gecici, "mcp.js"), "w", encoding="utf-8") as f:
            f.write("// ikinci sürüm, daha uzun\n" + "y" * 3100)
        r2 = await self.c.get("/mcp.js", headers={"If-None-Match": e1})
        self.assertEqual(r2.status, 200, "dosya değişti: eski ETag 304 almaz")
        self.assertNotEqual(r2.headers["ETag"], e1)
        self.assertIn("ikinci sürüm", await r2.text())
        self.assertIn("birinci sürüm", g1)
        self.assertEqual((await self.c.get("/ofis.js")).status, 500, "eksik dosya eskisi gibi 500")
        panel.KOK = eski_kok
        panel._STATIK_BELLEK.clear()
        async with ham.get(taban + "/three.module.min.js") as r:      # depoda yok (yalnız cihazda): 500; varsa bir gün önbellek
            if r.status == 200:
                self.assertEqual(r.headers["Cache-Control"], "public, max-age=86400")

    async def test_durum_ucu_kisa_bellek_ve_seyrek_alanlar(self):
        """Ölçüm (2026-12-10): /api/durum her çağrıda altı alt süreç açıyordu (~36 ms CPU) ve açık her sayfa 5 sn'de bir çağırıyordu. Yanıt
        DURUM_OMRU boyunca paylaşılır (eşzamanlı istekler tek hesabı bekler); saat ve konsol durumu her yanıtta tazedir."""
        say = {"durum": 0}

        def sahte_durum():
            say["durum"] += 1
            time.sleep(0.05)
            return {"cpu": 1.0, "surecler": [], "sira": say["durum"]}
        eski = panel.durum
        panel.durum = sahte_durum
        self.addCleanup(setattr, panel, "durum", eski)
        self.addCleanup(panel._DURUM.update, {"an": 0.0, "veri": None, "sozu": None, "isl": None})
        l = await asyncio.gather(*(self.c.get("/api/durum") for _ in range(6)))
        j = [await r.json() for r in l]
        self.assertEqual((say["durum"], {x["sira"] for x in j}), (1, {1}), "altı eşzamanlı istek tek hesap")
        self.assertTrue(all(r.headers["Cache-Control"] == "no-store" for r in l), "yanıt tarayıcıda saklanmaz")
        self.assertTrue(all(set(x) >= {"zaman", "tarih", "konsol", "orkestra"} and set(x["konsol"]) == {"acik", "mesgul", "tts_karakter"} for x in j), "saat, konsol ve orkestra her yanıtta eklenir")
        await self.c.get("/api/durum")
        self.assertEqual(say["durum"], 1, "DURUM_OMRU içinde bellekten")
        panel.OTURUM.mesgul = True
        self.addCleanup(setattr, panel.OTURUM, "mesgul", False)
        self.assertTrue((await (await self.c.get("/api/durum")).json())["konsol"]["mesgul"], "konsol durumu bellekten GELMEZ (taze)")
        self.assertEqual(say["durum"], 1)
        panel._DURUM["an"] -= panel.DURUM_OMRU + 0.1
        self.assertEqual(((await (await self.c.get("/api/durum")).json())["sira"], say["durum"]), (2, 2), "süre dolunca yeniden hesaplanır")
        self.assertLessEqual(panel.DURUM_OMRU, 5.0, "sayfanın 5 sn'lik yoklamasından uzun olmamalı")
        # seyrek alanlar: beş alt süreç DURUM_YAVAS_OMRU'da bir
        cagri = []
        eski_sh = panel.sh
        panel.sh = lambda *k, **kw: (cagri.append(k[0] + " " + k[1]), "active" if "is-active" in k else "")[1]
        self.addCleanup(setattr, panel, "sh", eski_sh)
        self.addCleanup(panel._DURUM_YAVAS.update, {"an": 0.0, "veri": None})
        panel._DURUM_YAVAS.update(an=0.0, veri=None)
        try:
            a = eski()
        except (OSError, KeyError):                               # /proc yok (Windows): seyrek alan belleği yine sınanır
            a = None
        if a is not None:
            ilk = len(cagri)
            b = eski()
            self.assertEqual((a["servis"], a["tunel"], len(cagri) - ilk), ({"maestro-panel": "active", "maestro-terminal": "active"}, "active", 1), "ikinci hesapta yalnız süreç listesi (ps) çalışır")
            self.assertEqual(b["servis"], a["servis"])
        import inspect
        k = inspect.getsource(eski)
        self.assertIn("DURUM_YAVAS_OMRU", k)
        self.assertEqual(k.count('sh("systemctl"') + k.count('sh("vcgencmd"'), 4, "servis / tünel / yedek / güç çağrıları yalnız seyrek dalda")
        self.assertLess(k.index("DURUM_YAVAS_OMRU"), k.index('sh("vcgencmd"'))

    def test_hic_kurulmamis_parca_uyari_sayilmaz(self):
        """Tünel ve web terminali isteğe bağlıdır. Hiç kurulmadıysa durum "kurulmadi" olur; kurulum ya da ayarın tek izi varsa systemctl'in
        sözü aynen gider (konsol uyarı gösterir). Çalışan birimde dosya sistemine bakılmaz."""
        with tempfile.TemporaryDirectory(prefix="birim-") as d:
            iz = {b: tuple(os.path.join(d, b + str(i)) for i in range(len(y))) for b, y in panel.KURULUM_IZI.items()}
            self.assertEqual(set(iz), {"maestro-terminal", "cloudflared"})
            with mock.patch.object(panel, "KURULUM_IZI", iz):
                for birim in iz:
                    for hal in ("inactive", "unknown", ""):
                        self.assertEqual(panel.birim_hali(birim, hal), "kurulmadi", (birim, hal))
                        self.assertEqual(panel.birim_hali(birim, hal, ayarli=True), hal, "ayarı yapılmış parça kurulmuş sayılır")
                    for hal in ("failed", "activating", "deactivating"):
                        self.assertEqual(panel.birim_hali(birim, hal), hal, (birim, hal))
                    for yol in iz[birim]:
                        with open(yol, "w"):
                            pass
                        self.assertEqual(panel.birim_hali(birim, "inactive"), "inactive", yol)
                        os.unlink(yol)
                self.assertEqual(panel.birim_hali("maestro-panel", "inactive"), "inactive", "zorunlu birim hep olduğu gibi")
        with mock.patch.object(panel.os.path, "lexists", side_effect=AssertionError("çalışan birimde bakılmaz")):
            self.assertEqual([panel.birim_hali(b, "active") for b in panel.KURULUM_IZI], ["active", "active"])

    def test_terminalin_izi_birimin_etkinlestirme_baglantisidir(self):
        """İz, `systemctl --user enable`ın birim dosyasındaki WantedBy'a göre koyduğu bağlantı olmalı: WantedBy değişirse çalışmayan terminal
        "kurulmadı" görünür."""
        birim = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(panel.__file__))), "systemd", "kullanici", "maestro-terminal.service")
        with open(birim, encoding="utf-8") as f:
            hedef = [s.strip().split("=", 1)[1] for s in f if s.startswith("WantedBy=")]
        self.assertEqual(panel.KURULUM_IZI["maestro-terminal"],
                         tuple("%s/.config/systemd/user/%s.wants/maestro-terminal.service" % (panel.EV, h) for h in hedef))

    @unittest.skipUnless(os.path.exists("/proc/meminfo"), "/proc yok")
    def test_durum_kurulmamis_ve_ayarli_tunel(self):
        self.addCleanup(panel._DURUM_YAVAS.update, {"an": 0.0, "veri": None})

        def oku_(adres):
            panel._DURUM_YAVAS.update(an=0.0, veri=None)
            with mock.patch.object(panel, "KURULUM_IZI", {b: ("/yok/" + b,) for b in panel.KURULUM_IZI}), mock.patch.object(panel, "konsol_adresi", lambda: adres), \
                    mock.patch.object(panel, "sh", lambda *k, **kw: ("active" if k[-1] == "maestro-panel" else "inactive") if "is-active" in k else ""):
                v = panel.durum()
            return v["servis"], v["tunel"]
        self.assertEqual(oku_(""), ({"maestro-panel": "active", "maestro-terminal": "kurulmadi"}, "kurulmadi"))
        self.assertEqual(oku_("https://maestro.ornek.com")[1], "inactive", "adres ayarlı, tünel durmuş: uyarı")

    async def test_statik_dosyalar_ve_surum_grubu(self):
        for ad, tur, iz in (("ayarlar.js", "text/javascript", "BOLUMLER"), ("duzen.js", "text/javascript", "sinirlar"), ("ayarlar.css", "text/css", ".ay-pencere")):
            r = await self.c.get("/" + ad)
            self.assertEqual((r.status, r.content_type), (200, tur), ad)
            self.assertIn(iz, await r.text())
            self.assertEqual(r.headers["Cache-Control"], "private, no-cache", "saklanır ama her kullanımda doğrulanır (2026-12-10)")
            self.assertIn(ad, panel.STATIK_GRUPLARI["konsol"], "sayfa sürüm özeti yeni dosyaları da kapsar")
            self.assertFalse(masa.http_izinli("GET", "/" + ad, "/" + ad), "masa penceresi ayar ve düzen dosyalarını istemez: " + ad)
        html = await (await self.c.get("/")).text()
        for parca in ('<script type="module" src="duzen.js"></script>', '<script type="module" src="ayarlar.js"></script>', '<link rel="stylesheet" href="/ayarlar.css">'):
            self.assertIn(parca, html)
        sira = [html.index('src="%s"' % ad) for ad in ("duzen.js", "ayarlar.js", "mcp.js", "yedek.js", "konsol.js")]
        self.assertEqual(sira, sorted(sira), "ayarlar.js, ona bağlanan mcp.js / yedek.js / konsol.js'ten önce yüklenir")

    def test_eski_ayarlarin_hepsi_bir_bolumde(self):
        html = oku("index.html")
        b = bolumler(html)
        self.assertEqual(list(b), BOLUMLER, "bölümler ve sıraları")
        for kimlik, bolum in ESKI_AYARLAR.items():
            self.assertEqual(html.count('id="%s"' % kimlik), 1, "kimlik tek olmalı: " + kimlik)
            self.assertIn('id="%s"' % kimlik, b[bolum], "%s → %s bölümünde olmalı" % (kimlik, bolum))
        for bolum, govde in b.items():
            self.assertIn('<h3 id="ayb-%s">' % bolum, govde, "bölüm başlığı: " + bolum)
            self.assertIn('aria-labelledby="ayb-%s"' % bolum, govde)
        self.assertEqual(html.count('<dialog class="ayarlar ay-pencere" id="ayarlar"'), 1)
        for kimlik in ("ayAra", "ayGezinti", "ayIcerik", "ayGeri", "ayarKapat", "ayarAc", "aOto", "aOkuma", "aSolDar", "aGenSifirla"):
            self.assertEqual(html.count('id="%s"' % kimlik), 1, kimlik)

    def test_ayarlarin_uclari_ve_kapilari_degismedi(self):
        # Sayfa yalnız yeniden düzenlendi: ayarların konuştuğu uçlar aynı, yazma uçları sahibin kapısında (ag_kapi) kalır.
        yollar = {(r.method, r.resource.canonical) for r in self.c.app.router.routes() if r.resource is not None}
        for y in (("GET", "/api/ayar"), ("GET", "/api/yedek"), ("POST", "/api/yedek/{islem}"), ("GET", "/api/mcp/durum"), ("GET", "/api/push-anahtar"),
                  ("POST", "/api/push-abone"), ("POST", "/api/push-sil"), ("POST", "/api/push-dene")):
            self.assertIn(y, yollar, "%s %s" % y)
        self.assertIn("ag_kapi(", inspect.getsource(panel.api_yedek_islem), "API yedeği yazma ucu sahibin kapısında")
        konsol, yedek, mcp = oku("konsol.js"), oku("yedek.js"), oku("mcp.js")
        self.assertIn("const istek = { t: 'oto_onay', acik: true, dakika: Number($('otoDakika').value) }", konsol)
        self.assertIn("api/yedek/' + islem", yedek)
        self.assertIn("'/api/mcp/durum'", mcp)
        ayarlar = oku("ayarlar.js")
        self.assertIsNone(re.search(r"\bfetch\(|WebSocket|\.send\(", ayarlar), "ayarlar.js sunucuya kendi başına istek atmaz")
        self.assertIsNone(re.search(r"\bfetch\(|WebSocket|\.send\(", oku("duzen.js")), "duzen.js sunucuya istek atmaz")

    def test_duzen_isaretlemesi(self):
        html, css = oku("index.html"), oku("ayarlar.css")
        for parca in ('id="ayirici" role="separator" aria-orientation="vertical" tabindex="0"', 'id="solDugme"', 'id="solRay"', 'id="okumaDugme" aria-pressed="true"',
                      'id="cekmeceOrt"', 'class="panel konsol" id="konsol"', "minmax(360px,var(--konsol-gen,38%))", 'grid-template-areas:"ust ust" "orta konsol" "alt alt"'):
            self.assertIn(parca, html, parca)
        for parca in ("max-width:75ch", ".ayirici{", "html[data-sol=dar]", "html[data-cekmece]", "@container ayic"):
            self.assertIn(parca, css, parca)
        # geniş okuma: metin öğeleri sınırlı, tablo / şema / kart / görsel sınırsız (kendi kutusunda kayar)
        sinirli = re.search(r"\.md>:is\(([^)]*)\)\{max-width:75ch\}", css).group(1)
        for ad in ("g-tablo", "g-sema", "g-kartlar", "g-cubuk", "g-gorsel", "g-kod", "g-baglantilar"):
            self.assertNotIn(ad, sinirli, "okuma sınırı zengin bloğa uygulanmaz: " + ad)
        self.assertIn("p,ul,ol", sinirli)


if __name__ == "__main__":
    if sys.platform == "win32":
        import asyncio
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    unittest.main()
