# -*- coding: utf-8 -*-
"""Yerel masa yığını (araclar/masa-yigin, Aşama 7.5) için GERÇEK panel (sunucu/pi/panel/panel.py, uygulama()) koşturucusu.

sinama/testdata/masa_panel.py'nin elle deneme için küçük kardeşi: yalnız dış bağımlılıklar değişir — Claude süreci
(yanıt vermeyen sahte süreç; onay kartları komutla açılır), seslendirme (ElevenLabs yerine 0,4 sn'lik kısık bir WAV: sayfa
onu WebAudio ile gerçekten çalar), bildirim, merkezin olay akışı, dosya yolları (geçici klasör). Ağ, ElevenLabs (konuşma
tanıma dahil: anahtar yok), Cloudflare ve Slack kullanılmaz. Sınıflama, izin listeleri, onay kuralı ve WebSocket akışı
değiştirilmeden çalışır.

  python -u panel_yigin.py --panel <sunucu/pi/panel> --dizin <geçici klasör>

stdout: önce {"hazir": true, "port": N, "anahtar_dosyasi": "..."}; sonra her stdin satırına tek satır JSON yanıt.
Komutlar: kart {id, komut, arac, aciklama} | masa_ayar {ajan, dinleme?, hassasiyet?} | yanitlar | gunluk | son.
"""
import argparse
import asyncio
import io
import json
import logging
import math
import os
import secrets
import struct
import sys
import wave


def bip_wav(sure=0.4, hz=660.0, genlik=0.12, oran=16000):
    n = int(sure * oran)
    kenar = int(0.02 * oran)
    orn = [int(32767 * genlik * min(1.0, i / kenar, (n - i) / kenar) * math.sin(2 * math.pi * hz * i / oran)) for i in range(n)]
    t = io.BytesIO()
    with wave.open(t, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(oran)
        w.writeframes(struct.pack("<%dh" % n, *orn))
    return t.getvalue()


class SahteStdin:
    def __init__(self):
        self.yazilan = []

    def write(self, b):
        self.yazilan.append(json.loads(b))

    async def drain(self):
        pass

    def close(self):
        pass


class SahteSurec:
    def __init__(self):
        self.returncode = None
        self.stdin = SahteStdin()

    async def wait(self):
        self.returncode = 0
        return 0

    def kill(self):
        self.returncode = -9


class Toplayici(logging.Handler):
    def __init__(self):
        super().__init__(logging.DEBUG)
        self.satirlar = []

    def emit(self, kayit):
        m = kayit.getMessage()
        self.satirlar.append(m)
        print("panel: " + m, file=sys.stderr, flush=True)


def yaz(o):
    sys.stdout.write(json.dumps(o, ensure_ascii=False) + "\n")
    sys.stdout.flush()


async def ana(a):
    sys.path.insert(0, os.path.abspath(a.panel))
    import panel  # noqa: E402
    from aiohttp import web

    anahtar = secrets.token_hex(24)
    anahtar_dosyasi = os.path.join(a.dizin, ".yerel-anahtar")
    with open(anahtar_dosyasi, "w", encoding="utf-8") as f:
        f.write(anahtar + "\n")
    wav = bip_wav()

    async def ses_uret(metin, onbellek=False):
        return wav

    async def bildir(*x, **k):
        return 0

    async def ag_dinle():
        return None

    panel.yerel_anahtar = lambda: anahtar
    panel.ops_env = lambda: {}
    panel.masa_ses_uret = ses_uret
    panel.bildir = bildir
    panel.ag_dinle = ag_dinle
    panel.MASA_AYAR_DOSYASI = os.path.join(a.dizin, "masa-ayar.json")
    toplayici = Toplayici()
    panel.GUNLUK.setLevel(logging.DEBUG)
    panel.GUNLUK.addHandler(toplayici)
    panel.GUNLUK.propagate = False
    surec = SahteSurec()
    panel.OTURUM.p = surec

    app = panel.uygulama()
    calistirici = web.AppRunner(app, access_log=None)
    await calistirici.setup()
    site = web.TCPSite(calistirici, "127.0.0.1", 0)
    await site.start()
    port = site._server.sockets[0].getsockname()[1]
    yaz({"hazir": True, "port": port, "anahtar_dosyasi": anahtar_dosyasi})

    dongu = asyncio.get_running_loop()
    try:
        while True:
            satir = await dongu.run_in_executor(None, sys.stdin.readline)
            if not satir:
                break
            try:
                k = json.loads(satir)
            except ValueError:
                yaz({"hata": "bozuk komut"})
                continue
            islem = k.get("islem")
            if islem == "kart":
                await panel.OTURUM.isle({"type": "control_request", "request_id": k["id"], "request": {
                    "subtype": "can_use_tool", "tool_name": k.get("arac") or "Bash",
                    "input": {"command": k.get("komut") or "", "description": k.get("aciklama") or ""}}})
                kayit = panel.OTURUM.bekleyen.get(k["id"])
                yaz({"tamam": kayit is not None, "ozet": kayit["ozet"] if kayit else ""})
            elif islem == "masa_ayar":
                ajan = str(k.get("ajan") or "")
                panel.masa_ayar_kaydet(ajan, {x: k[x] for x in ("dinleme", "hassasiyet") if x in k}, "masa-yigin")
                yaz({"tamam": True, "ayar": panel.masa_ayar_al(ajan)})
            elif islem == "yanitlar":
                yaz({"yanitlar": [[y["response"]["request_id"], y["response"]["response"]["behavior"]] for y in surec.stdin.yazilan
                                  if y.get("type") == "control_response"]})
            elif islem == "gunluk":
                yaz({"satirlar": toplayici.satirlar[-200:]})
            elif islem == "son":
                yaz({"tamam": True})
                break
            else:
                yaz({"hata": "bilinmeyen komut"})
    finally:
        for g in list(panel.OTURUM.bekleyen.values()):
            g["gorev"].cancel()
        panel.OTURUM.bekleyen.clear()
        await calistirici.cleanup()


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--panel", required=True)
    p.add_argument("--dizin", required=True)
    a = p.parse_args()
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass
    if os.name == "nt":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    asyncio.run(ana(a))


if __name__ == "__main__":
    main()
