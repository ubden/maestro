"""Maestro yerel uyandırma sözcüğü tanıyıcısı (127.0.0.1:8083).

Konsol, bekleme halinde duyduğu konuşmanın ilk ~1,6 saniyesini buraya gönderir; burada whisper.cpp (tiny) ile
"Maestro" denip denmediğine bakılır. Ses bu cihazdan dışarı çıkmaz; ElevenLabs ancak sözcük duyulunca devreye girer.
Bu ilk elemedir ve kaçırmamaya ayarlıdır; kesin karar yine konsoldaki ikinci tanımada verilir.

POST /denetle   gövde: 16 kHz tek kanal int16 PCM   →  {"var": bool, "metin": "...", "sure": sn}
GET  /saglik    →  {"tamam": true}
"""
import json, re, threading, time
from http.server import BaseHTTPRequestHandler, HTTPServer

import numpy as np
from pywhispercpp.model import Model

EN_UZUN = int(16000 * 1.8)          # yalnız baştaki 1,8 sn incelenir
MODEL = Model("tiny", n_threads=2, print_realtime=False, print_progress=False, redirect_whispercpp_logs_to=None)
KILIT = threading.Lock()
# maestro, mayestro, maistro, maistra, mastro, maestru ... (ilk üç sözcük içinde)
KALIP = re.compile(r"\bm[aeiy]{1,4}s{0,2}t{1,2}[rı]{0,2}[aeouü]\w{0,3}\b")
CEVIR = str.maketrans("çğıöşüâîû", "cgiosuaiu")


def denetle(pcm):
    ses = np.frombuffer(pcm[: EN_UZUN * 2], dtype=np.int16).astype(np.float32) / 32768
    if len(ses) < 16000 * 0.25:
        return {"var": False, "metin": "", "sure": 0, "neden": "çok kısa"}
    ses = np.concatenate([ses, np.zeros(max(0, 17600 - len(ses)), dtype=np.float32)])   # whisper en az ~1 sn ister
    t0 = time.time()
    with KILIT:
        parcalar = MODEL.transcribe(ses, language="tr", single_segment=True, no_context=True, suppress_blank=True,
                                    temperature=0.0, audio_ctx=256, max_tokens=12)
    metin = " ".join(p.text for p in parcalar).strip()
    sade = re.sub(r"[^a-z0-9\s]", " ", metin.lower().translate(CEVIR))
    bas = " ".join(sade.split()[:3])
    return {"var": bool(KALIP.search(bas)), "metin": metin[:80], "sure": round(time.time() - t0, 2)}


class Istek(BaseHTTPRequestHandler):
    def yanit(self, kod, veri):
        g = json.dumps(veri, ensure_ascii=False).encode()
        self.send_response(kod)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(g)))
        self.end_headers()
        self.wfile.write(g)

    def do_GET(self):
        self.yanit(200, {"tamam": True}) if self.path == "/saglik" else self.yanit(404, {"hata": "yok"})

    def do_POST(self):
        if self.path != "/denetle":
            return self.yanit(404, {"hata": "yok"})
        n = int(self.headers.get("Content-Length") or 0)
        if not 0 < n <= 200000:
            return self.yanit(413, {"hata": "boyut"})
        try:
            self.yanit(200, denetle(self.rfile.read(n)))
        except Exception as e:
            self.yanit(500, {"hata": str(e)[:200]})

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    HTTPServer(("127.0.0.1", 8083), Istek).serve_forever()
