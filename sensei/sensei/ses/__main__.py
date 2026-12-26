"""python3 -m sensei.ses: ses istemcisi servisi (sensei-ses.service; Type=notify + WatchdogSec).

0.3.0 (etkin uç, ayar `etkin_uc` varsayılan açık): sensei/ses/etkin.py. SENSEI Maestro panelinin "aynı anda yalnız bir
cihaz dinler" düzeninde kendi mikrofonuyla dinleyen bir uçtur: kalıcı dinleme bağlantısı, yerel uyandırma (dokunma, çift
alkış), etkinken indirmesiz tanıma zinciri (enerji VAD → ElevenLabs gerçek zamanlı). Ses çıkışı yokken (hoparlör takılı
değil ya da `hoparlor_ac` kapalı) panele "ses veremem" der; yanıt ekranda altyazı. Yerel denetim soketi /run/sensei/ses.sock
(ekrandaki mikrofon düğmesi; python3 -m sensei.ses.komut).

`etkin_uc: false`: eski servis (0.2.0: mikrofon yoksa mik_yok, uyandırma hattı alkış + whisper doğrulayıcı arayüzü, STT yok).

Bekçi: olay döngüsü her 5 sn nabız atar (takılırsa systemd yeniden başlatır); kısa durum ekran servisine `ses-durum` ile
gider (python3 -m sensei.denetim durum → "ses"). Ses alt süreci (arecord) ya da panel bağlantısı çökerse istemci kendini
toparlar; ekran uygulaması etkilenmez (ayrı süreç).
"""

import asyncio
import faulthandler
import json
import signal
import sys

from . import SURUM
from . import ayar as ses_ayar
from ..bekci import Bekci
from .durum import YuzSurucu
from .gunluk import TurGunlugu

NABIZ_SN = 5.0
SES_DURUMU_SN = 60.0


def gunluk(metin):
    print(metin, flush=True)


async def nabiz(bekci, ozet_fn, surucu):
    """Olay döngüsü yaşıyorsa systemd'ye nabız; arada ekrana kısa durum."""
    son = None
    sayac = 0
    while True:
        bekci.nabiz()
        sayac += 1
        try:
            ozet = ozet_fn()
        except Exception as e:                      # noqa: BLE001 — özet hatası nabzı kesmesin
            ozet = {"surum": SURUM, "hata": type(e).__name__}
        if ozet != son or sayac * NABIZ_SN >= SES_DURUMU_SN:
            son, sayac = ozet, 0
            satir = "ses-durum " + json.dumps(ozet, ensure_ascii=False, separators=(",", ":"))
            if len(satir.encode("utf-8")) > 2000:
                satir = "ses-durum " + json.dumps({k: ozet[k] for k in ("surum", "durum") if k in ozet},
                                                  ensure_ascii=False)
            if surucu.gonderici is not None:
                try:
                    await asyncio.to_thread(surucu.gonderici, satir)
                except OSError:
                    pass
        await asyncio.sleep(NABIZ_SN)


def _kisa_ozet(ist):
    o = ist.ozet()
    return {"surum": SURUM, "durum": o["yuz"], "etkin_uc": {"ben": o["ben"], "uc": o["etkin"].get("ad") or None,
                                                         "panel": o["panel_bagli"]},
            "mik": o["mik"]["gosterge"], "dinleyebilir": o["dinleyebilir"], "ses_verebilir": o["ses_verebilir"],
            "alkis": o["alkis"], "sozcuk": {"durum": o["sozcuk"]["durum"], "dinliyor": o["sozcuk"]["dinliyor"],
                                            "vad": o["sozcuk"]["vad"]},
            "sayac": o["sayac"]}


async def ana_etkin(ayar):
    from .etkin import EtkinUcIstemcisi
    surucu = YuzSurucu(kayit=gunluk)
    tg = TurGunlugu(kayit=gunluk) if ayar["tur_gunlugu"] else None
    ist = EtkinUcIstemcisi(ayar, surucu, kayit=gunluk, gunluk=tg)
    bekci = Bekci()
    dongu = asyncio.get_running_loop()
    for s in (signal.SIGTERM, signal.SIGINT):
        dongu.add_signal_handler(s, ist.dur)
    nabiz_gorevi = asyncio.create_task(nabiz(bekci, lambda: _kisa_ozet(ist), surucu))
    bekci.hazir(f"SENSEI ses {SURUM} (etkin uç)")
    try:
        await ist.calistir()
    finally:
        nabiz_gorevi.cancel()
        if ist.durum.durum != "uyku":
            ist.durum.gec("uyku")
        surucu.bosalt(2)


async def ana_eski(ayar):
    from .istemci import SesIstemcisi
    from .uc import AlsaCalici, hoparlor_bul
    from .uyan import UyanHatti
    surucu = YuzSurucu(kayit=gunluk)
    calici = AlsaCalici(hoparlor_bul(ayar["hoparlor"]))
    tg = TurGunlugu(kayit=gunluk) if ayar["tur_gunlugu"] else None
    ist = SesIstemcisi(ayar, surucu, calici, izle=gunluk, gunluk=tg)
    hat = UyanHatti(ayar, kayit=gunluk, olay=lambda tur, metin: surucu.olay(tur, metin))
    gunluk(f"uyandırma: {hat.ozet()}")
    bekci = Bekci()
    dur = asyncio.Event()
    dongu = asyncio.get_running_loop()
    for s in (signal.SIGTERM, signal.SIGINT):
        dongu.add_signal_handler(s, dur.set)
    gorev = asyncio.create_task(ist.calistir(hat))
    nabiz_gorevi = asyncio.create_task(nabiz(bekci, lambda: {"surum": SURUM, "durum": ist.durum.durum,
                                                             "uyandirma": hat.ozet()}, surucu))
    bekci.hazir(f"SENSEI ses {SURUM}")
    await asyncio.wait({gorev, asyncio.ensure_future(dur.wait())}, return_when=asyncio.FIRST_COMPLETED)
    gorev.cancel()
    nabiz_gorevi.cancel()
    if ist.durum.durum != "uyku":
        ist.durum.gec("uyku")
    surucu.bosalt(2)
    if gorev.done() and not gorev.cancelled() and gorev.exception() is not None:
        raise gorev.exception()


async def ana():
    ayar, uyarilar = ses_ayar.yukle()
    gunluk(f"SENSEI ses istemcisi {SURUM} başladı ({'etkin uç' if ayar['etkin_uc'] else 'eski kip'})")
    for u in uyarilar:
        gunluk(f"uyarı: {u}")
    await (ana_etkin(ayar) if ayar["etkin_uc"] else ana_eski(ayar))
    gunluk("SENSEI ses istemcisi durdu")


def main():
    faulthandler.enable()
    try:
        asyncio.run(ana())
    except KeyboardInterrupt:
        sys.exit(130)


if __name__ == "__main__":
    main()
