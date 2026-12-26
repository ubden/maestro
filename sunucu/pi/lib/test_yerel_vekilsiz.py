# -*- coding: utf-8 -*-
"""Sertleştirme (2026-12-14): panelin yerel ucuna (127.0.0.1:8081, X-Maestro-Yerel başlığıyla) istek atan komutlar vekilsiz ve
yönlendirmesizdir. Ortamda http_proxy / https_proxy / all_proxy varken (no_proxy YOK: Python urllib 127.0.0.1 isteğini de vekile
yollardı) istek sahte vekile DEĞİL doğrudan sahte panele gider; panel 302 ile başka adrese yönlendirse de yönlendirme izlenmez
(yerel anahtar oraya gitmez).

- Gerçek alt süreç (her biri taze yorumlayıcı; ortam başlangıçtan verilir): bin/ komutları adresi sahte panele çevrilmiş kopyayla,
  ev dizininde sahte yerel anahtarla çalışır. maestro-ogren (gosterge), lib/rutin.py (maestro-rutin'in ses_ucu ve tur adımları) ve
  posta/maestro_mail.py (_panel_istegi; maestro-mail sarmalayıcısı) küçük sürücüyle çağrılır.
- Düzeneğin kendisi: aynı ortamda düz urllib.request.urlopen isteği sahte vekile gider (sınama vekili gerçekten görebiliyor).
- Metin: bin/ altında X-Maestro-Yerel geçen her komut tabloda; hepsi ProxyHandler({}) + yönlendirmesiz açıcı kullanır, urlopen yok;
  kabuk komutlarında panele curl yok.
Yalnız POSIX'te (Pi, WSL) koşar; metin sınamaları her yerde.
Çalıştırma:  python3 -m pytest -q test_yerel_vekilsiz.py   (sunucu/pi/lib içinde)
"""
import http.server
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest

BURA = os.path.dirname(os.path.abspath(__file__))
PI = os.path.dirname(BURA)
BIN = os.path.join(PI, "bin")
POSTA = os.path.join(os.path.dirname(PI), "posta")
PANEL = "http://127.0.0.1:8081"
ANAHTAR = "yerel-anahtar-sinama-5d2c"
VEKIL_ADLARI = ("http_proxy", "HTTP_PROXY", "https_proxy", "HTTPS_PROXY", "all_proxy", "ALL_PROXY")
YANIT = {"tamam": True, "gonderilen": 1, "abone": 1, "sonuc": "tamam", "liste": [], "kartlar": [], "kapatilan": 0, "cumle": "tamam",
         "pencere": 1, "id": "K-1", "gorunen": 1, "metin": "tamam"}
# bin/ komutu: (argv, panel yolu). Adres kopyada sahte panele çevrilir.
KOMUTLAR = {"maestro-bildir": (["Başlık", "metin"], "/api/bildir"), "maestro-mcp": (["bir görev"], "/api/mcp"),
            "maestro-parti": (["durum"], "/api/parti"), "maestro-goster": (["liste"], "/api/pencere"), "maestro-kart": (["liste"], "/api/kart"),
            "maestro-masa": (["birak"], "/api/masa-komut"), "maestro-ses-ucu": (["durum"], "/api/ses-ucu"),
            "maestro-tv-kamera": (["durum"], "/api/tv-kamera"), "maestro-tv-nobet": (["durum"], "/api/tv-nobet"),
            "maestro-tv-pano": (["liste"], "/api/tv-pano"), "maestro-gorev": (["liste"], "/api/gorev")}
# Sürücüyle çağrılanlar: (python kodu; argv[1] sahte panel kökü, argv[2] anahtar dosyası, argv[3] ev dizini), panel yolu.
SURUCULER = {
    "maestro-ogren gosterge": ("""
import importlib.machinery, importlib.util, sys
y = importlib.machinery.SourceFileLoader("maestro_ogren", %r)
m = importlib.util.module_from_spec(importlib.util.spec_from_loader("maestro_ogren", y)); y.exec_module(m)
m.PANEL, m.ANAHTAR = sys.argv[1] + "/api/masa-kayit", sys.argv[2]
print(m.gosterge("Ana PC", "kayit", "deneme", ""))
""" % os.path.join(BIN, "maestro-ogren"), "/api/masa-kayit"),
    "rutin _panel_ses_ucu (maestro-rutin)": ("""
import sys; sys.path.insert(0, %r); import rutin
rutin.PANEL, rutin.EV = sys.argv[1], sys.argv[3]
print(rutin._panel_ses_ucu("televizyon", False))
""" % BURA, "/api/ses-ucu"),
    "rutin _panel_tur (maestro-rutin)": ("""
import sys; sys.path.insert(0, %r); import rutin
rutin.PANEL, rutin.EV = sys.argv[1], sys.argv[3]
try:
    print(rutin._panel_tur("sabah"))
except Exception as e:
    print("hata", type(e).__name__)
""" % BURA, "/api/rutin/tur"),
    "maestro_mail _panel_istegi (maestro-mail)": ("""
import os, sys; sys.path.insert(0, %r); import maestro_mail
maestro_mail.PANEL = sys.argv[1]
os.environ["MAESTRO_PANEL_ANAHTAR"] = sys.argv[2]
print(maestro_mail._panel_istegi("/api/posta/yayinla", {"tid": "t_0123456789"}))
""" % POSTA, "/api/posta/yayinla"),
}
POSIX = os.name == "posix"


class _Kaydeden(http.server.BaseHTTPRequestHandler):
    def _isle(self):
        n = int(self.headers.get("Content-Length") or 0)
        self.rfile.read(n) if n else b""
        self.server.istekler.append({"yontem": self.command, "yol": self.path, "anahtar": self.headers.get("X-Maestro-Yerel")})
        if self.server.kip == "yonlendir":
            self.send_response(302)
            self.send_header("Location", self.server.hedef + "/calindi")
            govde = b""
        elif self.server.kip == "vekil":
            self.send_response(502)
            govde = b"vekil"
        else:
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            govde = json.dumps(YANIT).encode()
        self.send_header("Content-Length", str(len(govde)))
        self.end_headers()
        self.wfile.write(govde)

    do_GET = do_POST = do_PUT = do_DELETE = do_CONNECT = _isle

    def log_message(self, *a):
        pass


def sunucu(kip, hedef=""):
    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Kaydeden)
    s.istekler, s.kip, s.hedef = [], kip, hedef
    s.daemon_threads = True
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s


def oku(yol):
    with open(yol, encoding="utf-8", newline="") as f:
        return f.read()


@unittest.skipUnless(POSIX, "alt süreç ve ev dizini (HOME) POSIX içindir")
class Vekilsiz(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="yerel-vekilsiz-")
        self.addCleanup(shutil.rmtree, self.d, ignore_errors=True)
        self.ev = os.path.join(self.d, "ev")
        os.makedirs(os.path.join(self.ev, "maestro-panel"))
        self.anahtar = os.path.join(self.ev, "maestro-panel", ".yerel-anahtar")
        with open(self.anahtar, "w", encoding="utf-8") as f:
            f.write(ANAHTAR + "\n")
        self.uzak = sunucu("olagan")
        self.vekil = sunucu("vekil")
        self.panel = sunucu("olagan", "http://127.0.0.1:%d" % self.uzak.server_port)
        for s in (self.uzak, self.vekil, self.panel):
            self.addCleanup(s.server_close)
            self.addCleanup(s.shutdown)
        self.kok = "http://127.0.0.1:%d" % self.panel.server_port

    def ortam(self):
        """Taze ortam (çağıranınki alınmaz: no_proxy kesinlikle yok); vekil değişkenleri sahte vekili gösterir."""
        o = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": self.ev, "LC_ALL": "C.UTF-8", "PYTHONIOENCODING": "utf-8",
             "PYTHONDONTWRITEBYTECODE": "1"}
        o.update({ad: "http://127.0.0.1:%d" % self.vekil.server_port for ad in VEKIL_ADLARI})
        return o

    def temizle(self, kip):
        for s in (self.uzak, self.vekil, self.panel):
            s.istekler.clear()
        self.panel.kip = kip

    def denetle(self, ad, yol, r):
        bilgi = "%s: %s" % (ad, (r.stdout + r.stderr)[-400:])
        self.assertEqual(self.vekil.istekler, [], "istek vekile gitti: " + bilgi)
        self.assertEqual([(x["yol"], x["anahtar"]) for x in self.panel.istekler], [(yol, ANAHTAR)], "doğrudan panele tek istek: " + bilgi)
        self.assertEqual(self.uzak.istekler, [], "yönlendirme izlendi (anahtar başka adrese gitti): " + bilgi)

    def test_duzenek_vekili_goruyor(self):
        """Aynı ortamda düz urlopen sahte vekile gider: aşağıdaki sınamalar vekil kullanımını gerçekten yakalar."""
        r = subprocess.run([sys.executable, "-c", "import sys, urllib.request\ntry:\n    urllib.request.urlopen(sys.argv[1], timeout=10)\n"
                            "except Exception:\n    pass", self.kok + "/api/x"], env=self.ortam(), capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(len(self.vekil.istekler), 1, "düzenek: vekil görülmedi")
        self.assertEqual(self.panel.istekler, [])

    def test_bin_komutlari(self):
        for ad, (argv, yol) in KOMUTLAR.items():
            metin = oku(os.path.join(BIN, ad))
            self.assertEqual(metin.count(PANEL), 1, ad)
            kopya = os.path.join(self.d, ad)
            with open(kopya, "w", encoding="utf-8", newline="\n") as f:
                f.write(metin.replace(PANEL, self.kok))
            for kip in ("olagan", "yonlendir"):
                with self.subTest(ad, kip=kip):
                    self.temizle(kip)
                    r = subprocess.run([sys.executable, kopya] + argv, env=self.ortam(), capture_output=True, text=True, timeout=60,
                                       cwd=self.d, stdin=subprocess.DEVNULL)
                    self.denetle(ad, yol, r)
                    if kip == "olagan":
                        self.assertEqual(r.returncode, 0, r.stderr)

    def test_surucuyle_cagrilanlar(self):
        for ad, (kod, yol) in SURUCULER.items():
            for kip in ("olagan", "yonlendir"):
                with self.subTest(ad, kip=kip):
                    self.temizle(kip)
                    r = subprocess.run([sys.executable, "-c", kod, self.kok, self.anahtar, self.ev], env=self.ortam(), capture_output=True,
                                       text=True, timeout=60, cwd=self.d, stdin=subprocess.DEVNULL)
                    self.assertEqual(r.returncode, 0, r.stderr)
                    self.denetle(ad, yol, r)


class Metin(unittest.TestCase):
    def test_yerel_anahtarli_her_bin_komutu_tabloda_ve_vekilsiz(self):
        anahtarli = set()
        for ad in sorted(a for a in os.listdir(BIN) if os.path.isfile(os.path.join(BIN, a))):    # __pycache__ gibi klasörler hariç
            metin = oku(os.path.join(BIN, ad))
            if "X-Maestro-Yerel" in metin:
                anahtarli.add(ad)
            elif "curl" in metin:
                self.assertFalse(re.search(r"8081|yerel.anahtar", metin), ad + ": panele curl")
        self.assertEqual(anahtarli, set(KOMUTLAR) | {"maestro-ogren"}, "yeni bir yerel anahtarlı komut bu sınamaya eklenmeli")
        for ad in sorted(anahtarli):
            metin = oku(os.path.join(BIN, ad))
            with self.subTest(ad):
                self.assertIn("YEREL = urllib.request.build_opener(urllib.request.ProxyHandler({}), _Yonlendirmesiz())", metin)
                self.assertRegex(metin, r"class _Yonlendirmesiz\(urllib\.request\.HTTPRedirectHandler\):\n"
                                        r"    def redirect_request\(self, \*a, \*\*k\):[^\n]*\n        return None\n")
                self.assertNotIn("urlopen", metin)

    def test_kitaplik_ve_posta_yollari(self):
        rutin = oku(os.path.join(BURA, "rutin.py"))
        for islev in ("_panel_ses_ucu", "_panel_tur"):
            govde = re.search(r"\ndef %s\(.*?(?=\ndef )" % islev, rutin, re.S).group(0)
            with self.subTest(islev):
                self.assertIn("_yerel_ac(ist, ", govde)
                self.assertIn('PANEL + "/api/', govde)
                self.assertNotIn("urlopen", govde)
        ac = re.search(r"\ndef _yerel_ac\(.*?(?=\ndef )", rutin, re.S).group(0)
        self.assertIn("build_opener(urllib.request.ProxyHandler({}), _Yonlendirmesiz())", ac)
        self.assertIn('PANEL = "%s"' % PANEL, rutin)
        posta = oku(os.path.join(POSTA, "maestro_mail.py"))
        govde = re.search(r"\ndef _panel_istegi\(.*?(?=\ndef )", posta, re.S).group(0)
        self.assertIn("YEREL.open(istek, ", govde)
        self.assertNotIn("urlopen", govde)
        self.assertIn("YEREL = urllib.request.build_opener(urllib.request.ProxyHandler({}), _Yonlendirmesiz())", posta)


if __name__ == "__main__":
    unittest.main(verbosity=2)
