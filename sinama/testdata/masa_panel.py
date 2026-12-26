# -*- coding: utf-8 -*-
"""Uçtan uca masa sınaması (sinama/masa_panel_test.go) için GERÇEK panel (sunucu/pi/panel/panel.py, uygulama()) koşturucusu.

Değiştirilenler yalnız dış bağımlılıklardır: Claude süreci (control_response'ları toplayan sahte süreç), seslendirme
(ElevenLabs yerine "SAHTE-MP3:<metin>"), bildirim (web push), merkezin olay akışı (ag_dinle) ve dosya yolları (yerel anahtar,
masa ayarı geçici klasörde). Ağ, ElevenLabs, Cloudflare ve Slack kullanılmaz. Panelin sınıflaması, izin listeleri, olay
süzgeci, onay kuralı ve WebSocket akışı değiştirilmeden çalışır.

  python -u masa_panel.py --panel <sunucu/pi/panel> --dizin <geçici klasör>

stdout: önce {"hazir": true, "port": N, "anahtar_dosyasi": "..."}; sonra her stdin komut satırına tek satır JSON yanıt.
Komutlar: kart {id, komut, arac, aciklama, girdi?} | yanitlar | bekleyen | oto | tts_beklet | tts_birak | gunluk |
slack_dinle (duyuruyu destekleyen Slack dinleyicisi yerine kuyruk) | slack_olaylar | taslak {tid, ozet, konu, kutu, kime, ...}
(iç yardımcının yayınladığı posta önizlemesi) | posta_cagrilar (iç yardımcı taklidine gelen çağrılar; gönderim yapılmaz) |
posta_durum {tid} | son. Günlük satırları stderr'e de yazılır.
"""
import argparse
import asyncio
import json
import logging
import os
import secrets
import sys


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
    import panel  # noqa: E402  (yollar ayarlandıktan sonra)
    from aiohttp import web

    anahtar = secrets.token_hex(24)
    anahtar_dosyasi = os.path.join(a.dizin, ".yerel-anahtar")
    with open(anahtar_dosyasi, "w", encoding="utf-8") as f:
        f.write(anahtar + "\n")
    kapi = {"olay": None}

    async def ses_uret(metin, onbellek=False):
        if kapi["olay"] is not None and metin.startswith("Onayınızı"):
            await kapi["olay"].wait()
        return ("SAHTE-MP3:" + metin).encode("utf-8")

    async def bildir(*x, **k):
        return 0

    async def ag_dinle():
        return None

    posta_cagrilar, slack = [], {"q": None}

    async def posta_yardimci(*arg, **kw):      # iç onay yardımcısı (Graph) taklidi: çağrıyı kaydeder, gönderilmiş der
        posta_cagrilar.append(list(arg))
        return {"tamam": True, "durum": "gonderildi", "not": "Gönderildi · 14:32"}

    panel.yerel_anahtar = lambda: anahtar
    ayarlar = {}
    panel.ops_env = lambda: ayarlar
    panel.posta_yardimci = posta_yardimci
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
                girdi = k["girdi"] if isinstance(k.get("girdi"), dict) else {"command": k.get("komut") or "", "description": k.get("aciklama") or ""}
                await panel.OTURUM.isle({"type": "control_request", "request_id": k["id"], "request": {
                    "subtype": "can_use_tool", "tool_name": k.get("arac") or "Bash", "input": girdi}})
                kayit = panel.OTURUM.bekleyen.get(k["id"])
                yaz({"tamam": kayit is not None, "ozet": kayit["ozet"] if kayit else ""})
            elif islem == "ayarla":
                ayarlar.update(k["ayar"])
                yaz({"tamam": True})
            elif islem == "slack_dinle":
                if slack["q"] is None:
                    slack["q"] = asyncio.Queue()
                    panel.ONAY_DINLEYICI.add(slack["q"])
                    panel.ONAY_DUYURU.add(slack["q"])
                yaz({"tamam": True})
            elif islem == "slack_olaylar":
                olaylar = []
                while slack["q"] is not None and not slack["q"].empty():
                    olaylar.append(list(slack["q"].get_nowait()))
                yaz({"olaylar": olaylar})
            elif islem == "taslak":
                o = {x: k[x] for x in ("tid", "ozet", "konu", "kutu", "kime", "bilgi", "gizli", "govde_kisa", "html", "ekler", "uyarilar") if x in k}
                p = await panel.posta_ac(o)
                yaz({"tamam": True, "ozet": p["ozet"]})
            elif islem == "posta_cagrilar":
                yaz({"cagrilar": posta_cagrilar})
            elif islem == "posta_durum":
                yaz({"durum": (panel.POSTA.get(k.get("tid")) or {}).get("durum") or ""})
            elif islem == "yanitlar":
                yaz({"yanitlar": [[y["response"]["request_id"], y["response"]["response"]["behavior"]] for y in surec.stdin.yazilan
                                  if y.get("type") == "control_response"]})
            elif islem == "bekleyen":
                yaz({"bekleyen": sorted(panel.OTURUM.bekleyen)})
            elif islem == "oto":
                yaz({"oto": panel.OTURUM.oto_acik(), "model": panel.OTURUM.model})
            elif islem == "tts_beklet":
                kapi["olay"] = asyncio.Event()
                yaz({"tamam": True})
            elif islem == "tts_birak":
                if kapi["olay"] is not None:
                    kapi["olay"].set()
                kapi["olay"] = None
                yaz({"tamam": True})
            elif islem == "gunluk":
                yaz({"satirlar": toplayici.satirlar})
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
    if os.name == "nt":                      # aiodns seçici döngü ister (Pi'de gerekmez)
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    asyncio.run(ana(a))


if __name__ == "__main__":
    main()
