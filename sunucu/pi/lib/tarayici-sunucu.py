# -*- coding: utf-8 -*-
"""maestro-tarayici 3B kipinin yerel sunucusu (2026-12-13).

tarayici-servis.sh 3B kipinde ve kip dosyasında bir klasör varsa bunu maestro-tarayici.service İÇİNDE başlatır (servisin
bellek ve işlemci sınırı geçerli) ve tarayıcı kapanınca kapatır; ebeveyni (servis betiği) ölürse kendisi de çıkar.
  - Yalnız 127.0.0.1'e bağlanır; Host başlığı yalnız 127.0.0.1 / localhost (DNS yeniden bağlama olmasın).
  - Yalnız verilen klasörü sunar; klasör ~/maestro altında olmalı (kendisi değil). Klasör dışına çıkan yol (.., bağ),
    nokta ile başlayan ad (.git, .env, .claude) ve klasör listesi yok: klasör istenirse içindeki index.html.
  - Yalnız GET ve HEAD; önbellek yok (tarayıcıda yenileme güncel dosyayı gösterir).
Kullanım: python3 tarayici-sunucu.py --kok <klasör> --port <kapı>
"""
import argparse
import http.server
import mimetypes
import os
import shutil
import sys
import threading
import time
import urllib.parse

CALISMA = os.path.realpath(os.path.expanduser("~/maestro"))
BAG = "127.0.0.1"
TURLER = {".html": "text/html; charset=utf-8", ".htm": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
          ".mjs": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8", ".json": "application/json",
          ".wasm": "application/wasm", ".svg": "image/svg+xml", ".glb": "model/gltf-binary", ".gltf": "model/gltf+json",
          ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp", ".hdr": "application/octet-stream"}


def altinda(yol, kok):
    try:
        return os.path.commonpath([yol, kok]) == kok
    except ValueError:
        return False


def kok_dogrula(kok, calisma=CALISMA):
    """Sunulacak klasör: var, ~/maestro altında (kendisi değil), yolunda nokta ile başlayan ad yok. Döner: gerçek yol."""
    gercek = os.path.realpath(kok)
    if not os.path.isdir(gercek):
        raise ValueError("klasör yok: %s" % kok)
    if gercek == calisma or not altinda(gercek, calisma):
        raise ValueError("yalnız ~/maestro altındaki bir klasör sunulur: %s" % kok)
    if any(p.startswith(".") for p in os.path.relpath(gercek, calisma).split(os.sep)):
        raise ValueError("gizli klasör sunulmaz: %s" % kok)
    return gercek


def guvenli_yol(kok, istek):
    """İstek yolu → kök içindeki gerçek dosya yolu ya da None. kok: kok_dogrula'dan geçmiş gerçek yol."""
    yol = urllib.parse.unquote(urllib.parse.urlsplit(istek).path)
    if "\0" in yol or "\\" in yol:
        return None
    parca = [p for p in yol.split("/") if p]
    if any(p in (".", "..") or p.startswith(".") for p in parca):
        return None
    gercek = os.path.realpath(os.path.join(kok, *parca))
    if os.path.isdir(gercek):
        gercek = os.path.realpath(os.path.join(gercek, "index.html"))
    if gercek == kok or not altinda(gercek, kok) or not os.path.isfile(gercek):
        return None
    if any(p.startswith(".") for p in os.path.relpath(gercek, kok).split(os.sep)):     # bağ gizli bir ada gidiyorsa
        return None
    return gercek


def host_izinli(host, port):
    return str(host or "").strip().lower() in ("127.0.0.1:%d" % port, "localhost:%d" % port)


class Isleyici(http.server.BaseHTTPRequestHandler):
    kok = None
    port = 0
    server_version = "maestro-tarayici"
    sys_version = ""

    def do_GET(self):
        self._gonder(True)

    def do_HEAD(self):
        self._gonder(False)

    def _bos(self, kod):
        self.send_response(kod)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _gonder(self, govde):
        if not host_izinli(self.headers.get("Host"), self.port):
            return self._bos(403)
        yol = guvenli_yol(self.kok, self.path)
        if not yol:
            return self._bos(404)
        try:
            f = open(yol, "rb")
        except OSError:
            return self._bos(404)
        with f:
            uzanti = os.path.splitext(yol)[1].lower()
            self.send_response(200)
            self.send_header("Content-Type", TURLER.get(uzanti) or mimetypes.guess_type(yol)[0] or "application/octet-stream")
            self.send_header("Content-Length", str(os.fstat(f.fileno()).st_size))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.end_headers()
            if govde:
                shutil.copyfileobj(f, self.wfile)

    def log_message(self, *a):                       # istek adresleri günlüğe yazılmaz
        pass


def sunucu_kur(kok, port, calisma=CALISMA):
    gercek = kok_dogrula(kok, calisma)
    isleyici = type("KipIsleyici", (Isleyici,), {"kok": gercek})
    s = http.server.ThreadingHTTPServer((BAG, port), isleyici)
    s.daemon_threads = True
    isleyici.port = s.server_address[1]
    return s


def ebeveyni_izle(ilk):
    while os.getppid() == ilk:
        time.sleep(5)
    os._exit(0)


def ana(argv=None):
    a = argparse.ArgumentParser(prog="tarayici-sunucu", description="maestro-tarayici 3B kipinin yerel sunucusu")
    a.add_argument("--kok", required=True)
    a.add_argument("--port", type=int, required=True)
    g = a.parse_args(argv)
    try:
        s = sunucu_kur(g.kok, g.port)
    except (ValueError, OSError) as h:
        print("tarayici-sunucu: %s" % h, file=sys.stderr)
        return 2
    threading.Thread(target=ebeveyni_izle, args=(os.getppid(),), daemon=True).start()
    s.serve_forever()
    return 0


if __name__ == "__main__":
    sys.exit(ana())
