# -*- coding: utf-8 -*-
"""maestro-tarayici 3B kipi (2026-12-13): döngü adresi denetimi, `ac --3b` hedefinin yol sınırı, kip dosyası ve kararı, 3B
kipinde `ac` izni; tarayici-sunucu.py'nin yol sınırı ve gerçek HTTP yanıtları; tarayici-servis.sh'nin 3B bayraklarını yalnız
3B kipinde vermesi, TERM'i ana tarayıcıya iletmesi (sahte chromium ile) ve bekçinin servisi tanıdığı işaretlerle uyumu.
Gerçek tarayıcı açılmaz, systemctl çağrılmaz.

Çalıştırma:  python -m unittest test_tarayici -v   (sunucu/pi/lib içinde; servis betiği sınamaları yalnız Linux'ta)
"""
import http.client
import importlib.machinery
import importlib.util
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import types
import unittest

BURA = os.path.dirname(os.path.abspath(__file__))
PI = os.path.join(BURA, "..")
sys.path.insert(0, BURA)
sys.modules.setdefault("aiohttp", types.ModuleType("aiohttp"))     # yalnız saf işlevler sınanır; ağ kitaplığı gerekmez
import bekci  # noqa: E402


def yukle(ad, yol):
    y = importlib.machinery.SourceFileLoader(ad, yol)
    m = importlib.util.module_from_spec(importlib.util.spec_from_loader(ad, y))
    y.exec_module(m)
    return m


mt = yukle("maestro_tarayici", os.path.join(PI, "bin", "maestro-tarayici"))
ts = yukle("tarayici_sunucu", os.path.join(BURA, "tarayici-sunucu.py"))
BETIK = os.path.join(BURA, "tarayici-servis.sh")


def yaz(yol, metin="x"):
    os.makedirs(os.path.dirname(yol), exist_ok=True)
    with open(yol, "w", encoding="utf-8") as f:
        f.write(metin)
    return yol


class Agac(unittest.TestCase):
    """~/maestro yerine geçici bir çalışma alanı; dışarıda ayrı bir klasör."""

    def setUp(self):
        self.kap = tempfile.mkdtemp(prefix="tarayici-")
        self.addCleanup(shutil.rmtree, self.kap, True)
        self.cal = os.path.realpath(os.path.join(self.kap, "maestro"))
        self.dis = os.path.join(self.kap, "dis")
        yaz(os.path.join(self.cal, "site", "index.html"), "<h1>site</h1>")
        yaz(os.path.join(self.cal, "site", "js", "app.mjs"), "export const a = 1;")
        yaz(os.path.join(self.cal, "site", ".git", "config"), "[core] gizli")
        yaz(os.path.join(self.cal, "gecici", "a.html"), "<p>a</p>")
        yaz(os.path.join(self.cal, "gecici", "b c.html"), "<p>b</p>")
        yaz(os.path.join(self.cal, "x.html"), "<p>x</p>")
        yaz(os.path.join(self.cal, ".claude", "s.html"), "<p>s</p>")
        os.makedirs(os.path.join(self.cal, "bos"))
        yaz(os.path.join(self.dis, "dis.html"), "<p>dış</p>")
        yaz(os.path.join(self.dis, "sir.txt"), "SIR")
        if hasattr(os, "symlink"):
            os.symlink(self.dis, os.path.join(self.cal, "bag"))
            os.symlink(self.dis, os.path.join(self.cal, "site", "disari"))
            os.symlink(os.path.join(self.cal, "site", ".git", "config"), os.path.join(self.cal, "site", "gizli"))


class DonguAdresi(unittest.TestCase):
    def test_kabul(self):
        for adres, kapi in (("http://127.0.0.1:8765/index.html", 8765), ("http://localhost:3000", 3000), ("http://[::1]:5173/", 5173),
                            ("https://localhost/", 443), ("http://127.0.0.1/", 80), ("HTTP://LOCALHOST:8080/a?b=1#c", 8080)):
            self.assertEqual(mt.dongu_adresi(adres), kapi, adres)

    def test_red(self):
        for adres in ("https://example.com", "http://127.0.0.1@evil.com/", "http://evil.com@127.0.0.1/", "http://localhost.evil.com/",
                      "http://127.0.0.2/", "http://127.1/", "http://0x7f000001/", "http://localhost.:80/", "file:///etc/passwd",
                      "javascript:alert(1)", "http://127.0.0.1:99999/", "http://127.0.0.1:0/", "ws://127.0.0.1:80/", "",
                      "127.0.0.1:8080", "http://[::2]/", "http://127.0.0.1:abc/"):
            self.assertIsNone(mt.dongu_adresi(adres), adres)


class YerelHedef(Agac):
    def hedef(self, arg):
        return mt.yerel_hedef(arg, self.cal)

    def test_dosya_klasor_ve_adres(self):
        h = self.hedef("gecici/a.html")
        self.assertEqual(h, {"kip": "3b", "kok": os.path.join(self.cal, "gecici"), "port": 9224, "adres": "http://127.0.0.1:9224/a.html"})
        self.assertEqual(self.hedef(os.path.join(self.cal, "site"))["adres"], "http://127.0.0.1:9224/")
        self.assertEqual(self.hedef("site/")["kok"], os.path.join(self.cal, "site"))
        self.assertEqual(self.hedef("gecici/b c.html")["adres"], "http://127.0.0.1:9224/b%20c.html")
        self.assertEqual(self.hedef("http://localhost:8765/x.html"), {"kip": "3b", "kok": "", "port": 8765, "adres": "http://localhost:8765/x.html"})

    def test_red(self):
        reddedilen = [os.path.join(self.dis, "dis.html"), "../dis/dis.html", ".", "", "x.html", "bos", ".claude/s.html", "site/.git/config",
                      "yok.html", "site/js/app.mjs", "https://example.com/", "http://127.0.0.1:9223/json", "http://127.0.0.1@evil.com/"]
        if hasattr(os, "symlink"):
            reddedilen += ["bag/dis.html", "bag", "site/disari/dis.html"]
        for arg in reddedilen:
            with self.subTest(arg), self.assertRaises(ValueError):
                self.hedef(arg)


class Kip(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="tarayici-kip-")
        self.addCleanup(shutil.rmtree, self.d, True)
        self.yol = os.path.join(self.d, "maestro-tarayici.kip")

    def test_yaz_oku_sil(self):
        self.assertEqual(mt.kip_oku(self.yol), {"kip": "olagan"})
        k = {"kip": "3b", "kok": "/home/ubden/maestro/site", "port": 9224}
        mt.kip_yaz(dict(k, adres="http://127.0.0.1:9224/"), self.yol)
        self.assertEqual(mt.kip_oku(self.yol), k)
        with open(self.yol) as f:
            self.assertEqual(f.read(), "3b\n/home/ubden/maestro/site\n9224\n", "servis betiği satır satır okur")
        if os.name == "posix":
            self.assertEqual(os.stat(self.yol).st_mode & 0o777, 0o600)
        mt.kip_yaz({"kip": "3b", "kok": "", "port": 8765}, self.yol)
        self.assertEqual(mt.kip_oku(self.yol), {"kip": "3b", "kok": "", "port": 8765})
        mt.kip_yaz(mt.OLAGAN, self.yol)
        self.assertFalse(os.path.exists(self.yol))
        mt.kip_yaz(mt.OLAGAN, self.yol)                    # yoksa da hata yok
        self.assertEqual(os.listdir(self.d), [])

    def test_bozuk_dosya_olagan_sayilir_ve_yazilmaz(self):
        for icerik in ("3b\n/x\nabc\n", "olagan\n", "3b\n", "", "3B\n/x\n9224\n", "3b\n/x\n-1\n"):
            yaz(self.yol, icerik)
            self.assertEqual(mt.kip_oku(self.yol), {"kip": "olagan"}, repr(icerik))
        with self.assertRaises(ValueError):
            mt.kip_yaz({"kip": "3b", "kok": "/a\n/b", "port": 9224}, self.yol)
        with self.assertRaises(ValueError):
            mt.kip_yaz({"kip": "3b", "kok": "/a", "port": "9224\n3b"}, self.yol)

    def test_kip_karari(self):
        a = {"kip": "3b", "kok": "/m/site", "port": 9224}
        self.assertEqual(mt.kip_karari(a, mt.OLAGAN, False), "baslat")
        self.assertEqual(mt.kip_karari(a, dict(a), True), "ayni")
        self.assertEqual(mt.kip_karari(dict(a, adres="http://127.0.0.1:9224/b.html"), dict(a), True), "ayni", "aynı klasörde başka sayfa")
        self.assertEqual(mt.kip_karari(a, mt.OLAGAN, True), "yeniden", "olağandan 3B'ye: yeniden başlar")
        self.assertEqual(mt.kip_karari(a, dict(a, kok="/m/baska"), True), "yeniden")
        self.assertEqual(mt.kip_karari({"kip": "3b", "kok": "", "port": 8765}, dict(a), True), "yeniden")

    def test_3b_kipinde_ac_izni(self):
        uc = {"kip": "3b", "kok": "/m/site", "port": 9224}
        self.assertIsNone(mt.ac_izni("https://example.com", mt.OLAGAN), "olağan kipte serbest")
        self.assertIsNone(mt.ac_izni("http://127.0.0.1:9224/a.html", uc))
        self.assertIsNone(mt.ac_izni("http://localhost:9224/", uc))
        for adres in ("https://example.com", "http://127.0.0.1:8081/", "http://127.0.0.1:9223/json", "http://127.0.0.1@evil.com:9224/"):
            m = mt.ac_izni(adres, uc)
            self.assertIn("maestro-tarayici kapat", m, adres)
            self.assertIn("3B kipinde", m)

    def test_yardimda_3b_yolu(self):
        self.assertIn("ac --3b", mt.__doc__)
        self.assertIn("maestro-tarayici kapat", mt.__doc__)
        self.assertEqual((mt.PORT, mt.SUNUCU_PORT), (9223, 9224))


class Sunucu(Agac):
    """tarayici-sunucu.py gerçek HTTP ile (geçici kapı): yalnız kök içi, gizli ad yok, Host denetimi, yalnız GET/HEAD."""

    def setUp(self):
        super().setUp()
        self.kok = os.path.join(self.cal, "site")
        self.s = ts.sunucu_kur(self.kok, 0, calisma=self.cal)
        self.kapi = self.s.server_address[1]
        threading.Thread(target=self.s.serve_forever, daemon=True).start()
        self.addCleanup(self.s.server_close)
        self.addCleanup(self.s.shutdown)

    def iste(self, yol, host=None, yontem="GET"):
        c = http.client.HTTPConnection("127.0.0.1", self.kapi, timeout=5)
        c.putrequest(yontem, yol, skip_host=True, skip_accept_encoding=True)
        c.putheader("Host", "127.0.0.1:%d" % self.kapi if host is None else host)
        c.endheaders()
        r = c.getresponse()
        govde = r.read()
        c.close()
        return r.status, dict(r.getheaders()), govde

    def test_kok_ici_dosyalar(self):
        self.assertEqual(self.s.server_address[0], "127.0.0.1")
        kod, b, g = self.iste("/")
        self.assertEqual((kod, g), (200, b"<h1>site</h1>"))
        self.assertTrue(b["Content-Type"].startswith("text/html"))
        self.assertEqual(b["Cache-Control"], "no-store")
        kod, b, g = self.iste("/js/app.mjs?v=2")
        self.assertEqual(kod, 200)
        self.assertTrue(b["Content-Type"].startswith("text/javascript"), "modül betiği JavaScript türüyle")
        self.assertEqual(self.iste("/index.html", host="localhost:%d" % self.kapi)[0], 200)
        kod, b, g = self.iste("/", yontem="HEAD")
        self.assertEqual((kod, g), (200, b""))

    def test_disari_cikis_gizli_ad_ve_liste_yok(self):
        yollar = ["/../dis/sir.txt", "/%2e%2e/dis/sir.txt", "/js/%2e%2e/%2e%2e/%2e%2e/dis/sir.txt", "/.git/config", "/%2egit/config",
                  "/js/", "/yok.html", "/js/app.mjs%00.html", "/..%2f..%2fdis%2fsir.txt", "//etc/passwd", "/js\\..\\..\\dis\\sir.txt"]
        if hasattr(os, "symlink"):
            yollar += ["/disari/sir.txt", "/gizli"]
        for yol in yollar:
            with self.subTest(yol):
                kod, _, g = self.iste(yol)
                self.assertEqual(kod, 404)
                self.assertNotIn(b"SIR", g)
                self.assertNotIn(b"gizli", g)

    def test_host_ve_yontem(self):
        for host in ("evil.com", "127.0.0.1:%d" % (self.kapi + 1), "", "127.0.0.1"):
            self.assertEqual(self.iste("/", host=host)[0], 403, host)
        self.assertEqual(self.iste("/", yontem="POST")[0], 501)
        self.assertEqual(self.iste("/", yontem="PUT")[0], 501)

    def test_kok_dogrulama(self):
        for kok in (self.cal, self.dis, os.path.join(self.cal, ".claude"), os.path.join(self.cal, "yok")):
            with self.subTest(kok), self.assertRaises(ValueError):
                ts.kok_dogrula(kok, self.cal)
        if hasattr(os, "symlink"):
            with self.assertRaises(ValueError):
                ts.kok_dogrula(os.path.join(self.cal, "bag"), self.cal)


KABUK = shutil.which("dash") or shutil.which("sh")       # Pi'de /bin/sh dash'tir


@unittest.skipUnless(sys.platform.startswith("linux") and KABUK, "servis betiği yalnız Linux'ta")
class ServisBetigi(unittest.TestCase):
    """tarayici-servis.sh sahte chromium ve sahte sunucuyla (gerçek dash): yollar geçici klasöre çevrilir, boşta denetimi
    15 yerine 1 sn arayla yapılır; betiğin mantığı aynen çalışır."""
    SAHTE = '#!/bin/sh\n%secho $$ > "$KAYIT/%s.pid"\nprintf "%%s\\n" "$@" > "$KAYIT/%s.args"\nexec sleep 300\n'

    def sahte(self, ad, inatci=False):
        """inatci: TERM'i yok sayar (yok sayma exec'ten sonra da sürer)."""
        with open(os.path.join(self.d, ad), "w") as f:
            f.write(self.SAHTE % ("trap '' TERM\n" if inatci else "", ad, ad))
        os.chmod(os.path.join(self.d, ad), 0o755)

    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="tarayici-betik-")
        self.addCleanup(shutil.rmtree, self.d, True)
        self.kayit = os.path.join(self.d, "kayit")
        os.makedirs(self.kayit)
        for ad in ("chromium", "sunucu"):
            self.sahte(ad)
        with open(BETIK, encoding="utf-8") as f:
            s = f.read()
        for eski, yeni in (("/run/user/$U", self.d), ("/usr/bin/chromium", os.path.join(self.d, "chromium")),
                           ("/usr/bin/python3 /usr/local/lib/maestro/tarayici-sunucu.py", os.path.join(self.d, "sunucu")),
                           ("  sleep 15 &", "  sleep 1 &")):
            self.assertEqual(s.count(eski), 1 if eski != "/run/user/$U" else 2, eski)
            s = s.replace(eski, yeni)
        self.betik = os.path.join(self.d, "betik.sh")
        with open(self.betik, "w") as f:
            f.write(s)
        self.pidler = []
        self.addCleanup(self.temizle)

    def temizle(self):
        for p in self.pidler:
            try:
                os.kill(p, signal.SIGKILL)
            except OSError:
                pass

    def calistir(self, kip=None):
        if kip is not None:
            yaz(os.path.join(self.d, "maestro-tarayici.kip"), kip)
        p = subprocess.Popen([KABUK, self.betik], env=dict(os.environ, HOME=self.d, KAYIT=self.kayit))
        self.pidler.append(p.pid)
        return p

    def bekle_dosya(self, ad, sure=5):
        yol = os.path.join(self.kayit, ad)
        bitis = time.time() + sure
        while time.time() < bitis and not (os.path.exists(yol) and os.path.getsize(yol)):
            time.sleep(0.05)
        with open(yol) as f:
            return f.read().split("\n")

    @staticmethod
    def yasiyor(pid):
        try:
            with open("/proc/%d/stat" % pid) as f:
                return f.read().rsplit(")", 1)[1].split()[0] != "Z"
        except OSError:
            return False

    def durdur_ve_dogrula(self, p, adlar):
        pidler = [int(self.bekle_dosya(ad + ".pid")[0]) for ad in adlar]
        self.pidler += pidler
        bas = time.time()
        p.send_signal(signal.SIGTERM)                      # systemctl stop: TERM yalnız servis grubuna; ana tarayıcı kapsamında
        self.assertEqual(p.wait(timeout=10), 0)
        self.sure = time.time() - bas
        bitis = time.time() + 5
        while time.time() < bitis and any(self.yasiyor(x) for x in pidler):
            time.sleep(0.05)
        self.assertEqual([x for x in pidler if self.yasiyor(x)], [], "betik TERM'i tarayıcıya (ve sunucuya) iletir")
        return pidler

    def test_olagan_kipte_3b_bayragi_ve_sunucu_yok(self):
        p = self.calistir()
        args = self.bekle_dosya("chromium.args")
        self.assertIn("--remote-debugging-port=9223", args)
        self.assertIn("--user-data-dir=%s/.cache/maestro-tarayici" % self.d, args)
        self.assertFalse([a for a in args if "swiftshader" in a or "proxy" in a])
        self.assertEqual(args[-2], "about:blank")
        self.durdur_ve_dogrula(p, ["chromium"])
        self.assertFalse(os.path.exists(os.path.join(self.kayit, "sunucu.args")))

    def test_3b_kipi_bayraklar_yalitim_ve_sunucu(self):
        p = self.calistir("3b\n/home/ubden/maestro/site a\n9224\n")
        args = self.bekle_dosya("chromium.args")
        for b in ("--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--proxy-server=http://127.0.0.1:9",
                  "--proxy-bypass-list=<-loopback>;127.0.0.1:9224;localhost:9224;[::1]:9224",
                  "--force-webrtc-ip-handling-policy=disable_non_proxied_udp", "--remote-debugging-port=9223"):
            self.assertIn(b, args)
        self.assertEqual(self.bekle_dosya("sunucu.args")[:4], ["--kok", "/home/ubden/maestro/site a", "--port", "9224"])
        self.durdur_ve_dogrula(p, ["chromium", "sunucu"])

    def test_3b_kipi_yerel_adres_sunucusuz(self):
        p = self.calistir("3b\n\n8765\n")
        args = self.bekle_dosya("chromium.args")
        self.assertIn("--proxy-bypass-list=<-loopback>;127.0.0.1:8765;localhost:8765;[::1]:8765", args)
        self.durdur_ve_dogrula(p, ["chromium"])
        self.assertFalse(os.path.exists(os.path.join(self.kayit, "sunucu.args")))

    def test_term_alan_hemen_kapanir_bos_bekleme_yok(self):
        p = self.calistir()
        self.bekle_dosya("chromium.args")
        self.durdur_ve_dogrula(p, ["chromium"])
        self.assertLess(self.sure, 3, "kapanan çocuk (zombi) yaşıyor sayılmaz; 5 sn boşuna beklenmez")

    def test_term_yok_sayan_tarayici_ve_sunucu_kill_alir(self):
        """TERM'i yok sayan tarayıcıda wait sonsuza dek beklemesin (ebeveyni betik: bekçi onu servis sayar, durdurmaz)."""
        self.sahte("chromium", inatci=True)
        self.sahte("sunucu", inatci=True)
        p = self.calistir("3b\n/home/ubden/maestro/site\n9224\n")
        self.bekle_dosya("chromium.args")
        self.bekle_dosya("sunucu.args")
        self.durdur_ve_dogrula(p, ["chromium", "sunucu"])
        self.assertGreaterEqual(self.sure, 4, "önce ~5 sn TERM'le beklenir")
        self.assertLess(self.sure, 9.5, "systemd'nin TimeoutStopSec'inden (10 sn) önce biter")

    def test_bosta_kapanma_yolunda_term_yok_sayana_kill(self):
        self.sahte("chromium", inatci=True)
        p = self.calistir()
        pid = int(self.bekle_dosya("chromium.pid")[0])
        self.pidler.append(pid)
        os.utime(os.path.join(self.d, "maestro-tarayici.damga"), (1, 1))     # son komut çok eskide: boşta
        bas = time.time()
        self.assertEqual(p.wait(timeout=15), 0, "betik kendiliğinden (boşta) kapanır")
        self.assertGreaterEqual(time.time() - bas, 4)
        bitis = time.time() + 3
        while time.time() < bitis and self.yasiyor(pid):
            time.sleep(0.05)
        self.assertFalse(self.yasiyor(pid), "TERM'i yok sayan tarayıcı KILL ile kapandı")

    def test_bozuk_kapi_tarayici_acmaz(self):
        p = self.calistir("3b\n/x\n9224;--no-sandbox\n")
        self.assertEqual(p.wait(timeout=10), 1)
        self.assertFalse(os.path.exists(os.path.join(self.kayit, "chromium.args")))


class Uyum(unittest.TestCase):
    """Bekçinin servisi tanıdığı işaretler (bekci.py) servis betiğiyle ve kurulum haritasıyla aynı; 3B bayrağı yalnız 3B dalında."""

    def setUp(self):
        with open(BETIK, encoding="utf-8") as f:
            self.betik = f.read()

    def test_bekcinin_isaretleri(self):
        self.assertIn("--remote-debugging-port=%s " % bekci.TARAYICI_PORT, self.betik)
        self.assertIn('--user-data-dir="$HOME/%s"' % bekci.TARAYICI_PROFIL.replace(os.sep, "/"), self.betik)
        with open(os.path.join(PI, "kurulum-haritasi.json"), encoding="utf-8") as f:
            harita = json.load(f)["girdiler"]
        hedef = {g["kaynak"]: g["hedef"] for g in harita}
        self.assertEqual(hedef["sunucu/pi/lib/tarayici-servis.sh"], bekci.TARAYICI_BETIK)
        self.assertEqual(hedef["sunucu/pi/lib/tarayici-sunucu.py"], "/usr/local/lib/maestro/tarayici-sunucu.py")
        self.assertIn("/usr/local/lib/maestro/tarayici-sunucu.py", self.betik)
        with open(os.path.join(PI, "systemd", "kullanici", "maestro-tarayici.service"), encoding="utf-8") as f:
            self.assertIn("ExecStart=%s\n" % bekci.TARAYICI_BETIK, f.read())

    def test_3b_bayragi_yalniz_3b_dalinda(self):
        bas = self.betik.index('if [ "$KIP" = "3b" ]; then')
        son = self.betik.index("\nelse\n", bas)
        dal, kalan = self.betik[bas:son], self.betik[:bas] + self.betik[son:]
        for b in ("--enable-unsafe-swiftshader", "--use-angle=swiftshader", "--proxy-server=", "<-loopback>", "BOSTA=180"):
            self.assertIn(b, dal)
        self.assertNotIn("swiftshader", kalan)
        self.assertNotIn("proxy", kalan)
        self.assertIn("trap bitir TERM", self.betik)
        self.assertEqual(self.betik.count("maestro-tarayici.kip"), 1)
        self.assertIn("maestro-tarayici.kip", mt.KIP_DOSYA)


class Kurallar(unittest.TestCase):
    """Çalışma alanı kuralları (3. iş): tarayıcı yalnız maestro-tarayici; doğrudan başlatma deny (izin_kalibi yaklaşık eşleyicisiyle).
    Deny, node betiğinden açılan tarayıcıyı yakalamaz: asıl güvence bekçidir (Tarayici sınamaları test_bekci.py'de)."""

    def test_dogrudan_baslatma_reddedilir_olagan_yol_acik(self):
        import izin_kalibi as ik
        k = ik.dosyadan(os.path.join(PI, "calisma-alani", ".claude", "settings.json"))
        for komut in ("chromium --headless=new --use-angle=swiftshader http://127.0.0.1:8765/", "chromium-browser --headless about:blank",
                      "/usr/bin/chromium --headless=new --screenshot", "/usr/lib/chromium/chromium --headless",
                      "nohup /usr/bin/chromium --headless --remote-debugging-port=9333 about:blank &",
                      "cd /tmp/x && sh -c 'chromium-x --enable-unsafe-swiftshader'", "npx puppeteer browsers install chrome",
                      "npx -y playwright install chromium", "npm i -D puppeteer-core", "npm install playwright"):
            self.assertEqual(ik.karar(komut, k)[0], "ret", komut)
        ac = ("maestro-tarayici ac --3b gecici/site/", "maestro-tarayici ac https://ornek.com")
        for komut in ac:                                        # açık varsayılan sorar; sahibi settings.local.json ile kartsız yapar
            self.assertEqual(ik.karar(komut, k)[0], "kartli", komut)
        with open(os.path.join(PI, "calisma-alani", ".claude", "settings.json"), encoding="utf-8") as f:
            ayar = json.load(f)
        ayar["permissions"]["allow"].append("Bash(maestro-tarayici ac:*)")
        yerel = ik.kurallar_coz(ayar)
        for komut in ac + ("maestro-tarayici kapat",):
            self.assertEqual(ik.karar(komut, yerel)[0], "kartsiz", komut)
        for komut in ("ps aux", "node /tmp/x/bak.mjs", "maestro-tarayici durum"):
            self.assertNotEqual(ik.karar(komut, k)[0], "ret", komut)
        with open(os.path.join(PI, "calisma-alani", "CLAUDE.md"), encoding="utf-8") as f:
            self.assertIn("maestro-tarayici ac --3b", f.read())
        with open(os.path.join(PI, "calisma-alani", ".claude", "agents", "kod.md"), encoding="utf-8") as f:
            self.assertIn("maestro-tarayici kapat", f.read())


if __name__ == "__main__":
    unittest.main()
