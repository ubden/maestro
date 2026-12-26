"""Tanı: ses istemcisinin donanımsız yolunu gerçek Maestro'ya karşı dener.

Cihazda (servis kullanıcısıyla; ekran servisi çalışıyorsa yüz de sürülür):
  cd ~/sensei && python3 -m sensei.ses.dene --durum         # ajanın masa soketi: merkeze bağlı mı (bilet istemez)
  python3 -m sensei.ses.dene --bilet                         # bilet al, bilgisini yaz (bilet gizli), bağlanmadan bırak
  python3 -m sensei.ses.dene --aygitlar                      # ALSA aygıtları; seçilecek mikrofon ve hoparlör
  python3 -m sensei.ses.dene --stt-jetonu                    # tünelden STT jetonu alınabiliyor mu (jeton yazılmaz)
  python3 -m sensei.ses.dene --metin "…"                     # sözü Maestro'ya gönder; yanıtı ve yüz durumlarını
                                                             #   yaz, gelen sesi kaydet
Seçenekler (--metin ile):
  --sessiz          yanıt seslendirilmesin (panel TTS'i çalışmaz)
  --cikti DIZIN     kayıt klasörü (varsayılan /tmp/sensei-ses-<zaman>): NNN-yanit.mp3/.wav, olaylar.jsonl, yuz.jsonl,
                    ozet.json
  --hizli           sahte çalıcı sesin süresini beklemez (yüz konuşma durumunda kalmaz)
  --ekransiz        yüz/olay komutları ekrana gönderilmez (yalnız kaydedilir)
  --hoparlor [AYG]  sesi ALSA ile çal ; AYG verilmezse kendiliğinden bulunur
Dikkat: söz gerçek Maestro'ya gider ve ortak Claude oturumuna girer. Yanıt sesi yalnız bu bağlantıya gelir (panel
turun sesini turu başlatan bağlantıya yollar; konsol sekmeleri çalmaz).
Bilet ve STT jetonu hiçbir çıktıya yazılmaz.
"""

import argparse
import asyncio
import json
import os
import sys
import time

from . import SURUM
from . import ayar as ses_ayar
from .baglanti import BaglantiHatasi, stt_jetonu
from .bilet import BiletHatasi, YerelMasa
from .durum import YuzSurucu
from .istemci import SesIstemcisi
from .uc import AlsaCalici, SahteCalici, aygitlari_oku, hoparlor_bul, mikrofon_bul


def _yaz(o):
    print(json.dumps(o, ensure_ascii=False, indent=2))


async def durum(ayar):
    async with YerelMasa(ayar["masa_soketi"]) as m:
        _yaz(await m.durum())


async def bilet(ayar):
    async with YerelMasa(ayar["masa_soketi"]) as m:
        b = await m.bilet_al()
        _yaz({"bilet": "(gizli, yazılmadı)", **b.ozet(time.monotonic())})
    print("soket kapandı: ajan bileti iptal ettirdi")


async def stt(ayar):
    async with YerelMasa(ayar["masa_soketi"]) as m:
        b = await m.bilet_al()
        jeton = await stt_jetonu(b.tunel, b.bilet)
        print(f"STT jetonu alındı ({len(jeton)} karakter; jeton yazılmadı). Tünel: {b.tunel}/api/stt-token")


def aygitlar(ayar):
    liste = aygitlari_oku()
    for a in liste:
        print(f"  kart {a.kart} [{a.kart_id}] {a.surucu} - {a.ad}, aygıt {a.aygit}: "
              f"{'çalma ' if a.calma else ''}{'yakalama ' if a.yakalama else ''}{'(HDMI)' if a.hdmi else ''}")
    if not liste:
        print("  ALSA aygıtı yok")
    print(f"mikrofon: {mikrofon_bul(ayar['mikrofon'], liste) or 'YOK (istemci mik_yok gösterir)'}")
    print(f"hoparlör: {hoparlor_bul(ayar['hoparlor'], liste) or 'YOK (HDMI kendiliğinden seçilmez)'}")


async def soz(ayar, a):
    cikti = a.cikti or time.strftime("/tmp/sensei-ses-%Y%m%d-%H%M%S")
    os.makedirs(cikti, exist_ok=True)
    t0 = time.monotonic()

    def izle(metin):
        print(f"+{time.monotonic() - t0:6.2f}s {metin}", flush=True)

    olay_dosyasi = open(os.path.join(cikti, "olaylar.jsonl"), "w", encoding="utf-8")

    def kaydedici(o):
        kayit = {k: v for k, v in o.items() if k != "veri"}
        if "veri" in o:
            kayit["veri_bayt"] = len(o["veri"])
        kayit["_an"] = round(time.monotonic() - t0, 3)
        olay_dosyasi.write(json.dumps(kayit, ensure_ascii=False) + "\n")
        if o.get("t") not in ("delta", "ses"):
            kisa = json.dumps({k: v for k, v in kayit.items() if k != "_an"}, ensure_ascii=False)
            izle(f"← {kisa[:160]}{'…' if len(kisa) > 160 else ''}")

    surucu = YuzSurucu(None if a.ekransiz else "varsayilan", kayit=lambda m: izle(f"! {m}"))
    if a.hoparlor is not None:
        aygit = hoparlor_bul(a.hoparlor or ayar["hoparlor"])
        print(f"ALSA çalıcı: {aygit or 'aygıt yok'}")
        calici = AlsaCalici(aygit)
    else:
        calici = SahteCalici(cikti, gercek_zaman=not a.hizli)
    ayar = dict(ayar, sesli_yanit=not a.sessiz, hata_gosterim_sn=min(ayar["hata_gosterim_sn"], 3))
    from .gunluk import TurGunlugu
    ist = SesIstemcisi(ayar, surucu, calici, izle=izle, kaydedici=kaydedici,
                       gunluk=TurGunlugu() if ayar["tur_gunlugu"] else None)
    try:
        sonuc = await ist.soz_isle(a.metin)
    finally:
        olay_dosyasi.close()
        surucu.bosalt()
    with open(os.path.join(cikti, "yuz.jsonl"), "w", encoding="utf-8") as f:
        for s in surucu.gonderilen:
            f.write(s + "\n")
    ozet = sonuc.ozet()
    ozet["surum"] = SURUM
    ozet["cikti"] = cikti
    ozet["calinan"] = getattr(calici, "calinan", None)
    ozet["yuz_komutu"] = len(surucu.gonderilen)
    ozet["ekran_hatasi"] = surucu.hatalar
    ozet["gecersiz_gecis"] = ist.gecersiz_gecis
    with open(os.path.join(cikti, "ozet.json"), "w", encoding="utf-8") as f:
        json.dump(ozet, f, ensure_ascii=False, indent=2)
    print("---- yanıt ----")
    print(sonuc.yanit.strip() or "(metin yok)")
    print("---- özet ----")
    _yaz({k: ozet[k] for k in ("basarili", "neden", "hata", "sure_sn", "yanki_sn", "ilk_ses_sn", "durumlar", "sesler",
                                "kartlar", "sira", "soylenen", "gonderilen", "yok_sayilan", "yeniden_baglanti", "yuz_komutu",
                                "ekran_hatasi", "gecersiz_gecis", "cikti")})
    return sonuc.basarili


def main():
    p = argparse.ArgumentParser(prog="python3 -m sensei.ses.dene", description=__doc__.splitlines()[0])
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--durum", action="store_true", help="ajanın masa soketinin durumu (bilet istemez)")
    g.add_argument("--bilet", action="store_true", help="bilet al, bilgisini yaz (bilet gizli)")
    g.add_argument("--aygitlar", action="store_true", help="ALSA aygıtları")
    g.add_argument("--stt-jetonu", action="store_true", help="tünelden STT jetonu alınabiliyor mu")
    g.add_argument("--metin", help="Maestro'ya gönderilecek söz")
    p.add_argument("--sessiz", action="store_true", help="yanıt seslendirilmesin")
    p.add_argument("--cikti", help="kayıt klasörü")
    p.add_argument("--hizli", action="store_true", help="sahte çalıcı beklemesin")
    p.add_argument("--ekransiz", action="store_true", help="yüz komutu gönderme")
    p.add_argument("--hoparlor", nargs="?", const="", default=None, help="ALSA ile çal")
    a = p.parse_args()
    ayar, uyarilar = ses_ayar.yukle()
    for u in uyarilar:
        print(f"uyarı: {u}", file=sys.stderr)
    try:
        if a.durum:
            asyncio.run(durum(ayar))
        elif a.bilet:
            asyncio.run(bilet(ayar))
        elif a.stt_jetonu:
            asyncio.run(stt(ayar))
        elif a.aygitlar:
            aygitlar(ayar)
        else:
            sys.exit(0 if asyncio.run(soz(ayar, a)) else 1)
    except BiletHatasi as h:
        print(f"bilet hatası [{h.kod}]: {h.neden}", file=sys.stderr)
        sys.exit(2)
    except BaglantiHatasi as h:
        print(f"bağlantı hatası [{h.kod}]: {h.neden}", file=sys.stderr)
        sys.exit(2)
    except KeyboardInterrupt:
        sys.exit(130)


if __name__ == "__main__":
    main()
