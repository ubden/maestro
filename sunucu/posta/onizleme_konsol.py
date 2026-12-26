"""Yerel örnek konsol. /?masa=1 masa izin listesini uygulayan ikinci porta gider."""
import argparse
import base64
import io
import math
from functools import lru_cache
import wave
import asyncio
import json
import os
from pathlib import Path
import sys
from unittest.mock import patch

from aiohttp import web

BURA = Path(__file__).resolve().parent
os.environ["MAESTRO_POSTA_KOK"] = str(BURA)
os.environ.update(MAESTRO_SAAT_DILIMI="Europe/Berlin", MAESTRO_IS_SAAT_DILIMI="Europe/Istanbul")   # onizleme_duman.py'nin beklediği saatler
sys.path.insert(0, str(BURA.parent / "pi" / "panel"))
import masa
import panel


@lru_cache(maxsize=1)
def parti_ornegi():
    # 64 Hz bas darbeleri ile farklı bantlarda üst sesler; gerçek analizör için.
    hiz = 16000
    ses = io.BytesIO()
    with wave.open(ses, "wb") as wav:
        wav.setparams((1, 1, hiz, 0, "NONE", ""))
        veri = bytearray()
        for i in range(2 * hiz):
            t = i / hiz
            faz = 2 * math.pi * t
            bas = math.sin(64 * faz) * math.exp(-8 * (t % .5)) * (t % .5 < .2)     # vuruş arası sessiz: vuruş algısı ses aygıtsız makinede de tutar
            ust = sum(math.sin(hz * faz) for hz in (240, 480, 960, 1920, 3840))
            veri.append(round(128 + 80 * bas + 8 * ust))
        wav.writeframes(veri)
    return ses.getvalue()


def uygulama(senaryo, port, masa_kipi):
    # Pi'deki tek dosyalık dağıtımın yerel karşılığı. İkinci bir HTTP yolu masa
    # doğrulamasına yapay bir 404 eklemesin.
    three = Path(panel.KOK) / "kt/v/three-0.187.0/build"
    core = base64.b64encode((three / "three.core.min.js").read_bytes()).decode("ascii")
    module = (three / "three.module.min.js").read_text().replace(
        "./three.core.min.js", "data:text/javascript;base64," + core)

    async def oynat(req):
        ws = web.WebSocketResponse()
        await ws.prepare(req)
        ws.masa = masa.MasaBaglanti(masa.MasaKimligi("onizleme")) if masa_kipi else None
        # Her sekme senaryoya baştan girer ve yalnız kendi olaylarını alır.
        oturum = panel.Oturum()
        oturum.baglantilar.add(ws)
        try:
            gecmis = [{"t": "asistan", "metin": f"Örnek geçmiş · {i + 1}"}
                      for i in range(senaryo["gecmis"])]
            if not masa_kipi:
                await ws.send_json({"t": "gecmis", "olaylar": gecmis, "mesgul": False, "genel": panel.genel_ayar()})
            for olay in senaryo["olaylar"]:
                await oturum.yayinla(olay, kaydet=False)
                await asyncio.sleep(0.12)
            await asyncio.sleep(8)  # pencereler açıkken inceleme ve ekran görüntüleri
            await ws.close()
        finally:
            oturum.baglantilar.discard(ws)
        return ws

    @web.middleware
    async def ornek(req, handler):
        if req.path == "/" and req.query.get("masa") == "1" and not masa_kipi:
            raise web.HTTPFound(f"http://127.0.0.1:{port + 1}/?masa=1")
        if masa_kipi and not masa.http_izinli(req.method, req.rel_url.raw_path, req.path):
            raise web.HTTPNotFound()
        if req.path == "/three.module.min.js":
            return web.Response(text=module, content_type="text/javascript")
        if req.path == "/muzik/parti/ornek.wav":
            return web.Response(body=parti_ornegi(), content_type="audio/wav")
        if req.path == "/ws":
            return await oynat(req)
        if req.path == "/api/durum":
            return web.json_response(senaryo["olculer"])
        if req.path.startswith("/api/"):
            return web.json_response({})
        if req.method == "GET" and (req.path in panel.STATIK or req.path.startswith("/pwa/")):
            return await handler(req)
        raise web.HTTPNotFound()

    app = panel.uygulama()
    app.middlewares.insert(0, ornek)
    app.on_startup.remove(panel.basla)
    app.on_cleanup.remove(panel.bitir)
    app.on_shutdown.remove(panel.kapanis)
    return app


async def baslat(port, dosya):
    senaryo = json.loads(dosya.read_text(encoding="utf-8"))
    runners = []
    try:
        for masa_kipi in (False, True):
            runner = web.AppRunner(uygulama(senaryo, port, masa_kipi))
            await runner.setup()
            runners.append(runner)
            await web.TCPSite(runner, "127.0.0.1", port + int(masa_kipi)).start()
        await asyncio.Event().wait()
    finally:
        for runner in runners:
            await runner.cleanup()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--senaryo", type=Path, default=BURA / "onizleme_senaryo.json")
    args = parser.parse_args()
    # Kartlar ve bekleyenler JSON içinde. Canlı kaynakların eşitlemesini başlatma.
    with patch.object(panel, "kart_esitle_zamanla", lambda: None):
        asyncio.run(baslat(args.port, args.senaryo))
