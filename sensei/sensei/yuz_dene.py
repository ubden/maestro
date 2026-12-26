"""Yüz sayfası gösterisi: ses istemcisi olmadan bütün durumları denetim soketinden sürer.

Cihazda (servis kullanıcısıyla, servis çalışırken):
  cd ~/sensei && python3 -m sensei.yuz_dene                  # bütün durumlar sırayla (~1 dk)
  python3 -m sensei.yuz_dene --durum konusuyor               # tek durumda beklet (Ctrl-C ile çık)
  python3 -m sensei.yuz_dene --durum duyuyor --sure 30       # 30 sn sonra kendiliğinden bitir
  python3 -m sensei.yuz_dene --olay                          # Maestro sayfasına deneme olayları da ekle
  python3 -m sensei.yuz_dene --duygular                      # göz ifadeleri sırayla (her biri 3 sn)
  python3 -m sensei.yuz_dene --durum konusuyor --duygu mutlu # durum + istenen göz ifadesi

Çıkışta yüz uykuya alınır (--birak verilmezse); ekran 20 sn yüzde kalır, sonra yüz/saat döngüsü sürer.
Metinler gösteri içindir; zarf (çerçeve dalgasının genliği) yapay hece dizisinden üretilir.
"""

import argparse
import json
import random
import sys
import time

from . import yuz as yz
from .denetim import SOKET, gonder

SOZ = ("Sensei, bu bir deneme cümlesi: beni duyuyor musun, uzun bir söz iki satıra "
       "sığmazsa baştan kırpılıp son kelimeler görünür kalıyor mu?")
YANIT = ("Bu bir gösteri yanıtıdır. Ses istemcisi bağlandığında Maestro'nun yanıtı burada "
         "altyazı olarak akar, çerçeve de sesin genliğine göre dalgalanır. Uzun yanıtlarda "
         "eski satırlar yukarıdan kırpılır.")
ONAY_KONU = "deneme: sunucu-01 üzerinde bir konteyneri yeniden başlat"
HATA_ILETI = "Maestro'ya bağlanılamadı (deneme iletisi)"
MIK_ILETI = "USB mikrofon takılı değil ya da tanınmadı"


def komut(ad, veri):
    satir = f"{ad} {json.dumps(veri, ensure_ascii=False, separators=(',', ':'))}"
    if len(satir.encode("utf-8")) >= 4096:
        raise SystemExit(f"komut 4096 baytı aşıyor ({len(satir.encode('utf-8'))})")
    cevap = gonder(satir)
    try:
        sonuc = json.loads(cevap)
    except ValueError:
        sonuc = {"hata": cevap}
    if "hata" in sonuc:
        print(f"  ! {ad}: {sonuc['hata']}", file=sys.stderr)
    return sonuc


def yuz(**alan):
    return komut("yuz", alan)


def sentetik_zarf(metin, tohum=7):
    """Konuşmaya benzer genlik dizisi (100 ms adım): kelime başına hece tepeleri, aralarda kısa sessizlik."""
    r = random.Random(tohum)
    zarf = []
    for kelime in metin.split():
        hece = max(1, round(len(kelime) / 3))
        for _ in range(hece):              # hece ~0,2 sn (Türkçe konuşmada saniyede ~5 hece)
            tepe = r.uniform(0.45, 1.0)
            zarf += [round(tepe * v, 2) for v in (1.0, 0.55)]
        zarf.append(round(r.uniform(0.0, 0.12), 2))
        if kelime[-1] in ".,:;?!":
            zarf += [0.0, 0.0, 0.0]
    return zarf


def bekle(sn, son):
    """Bitiş zamanını aşmadan uyu. Süre dolduysa False."""
    kalan = son - time.monotonic()
    if kalan <= 0:
        return False
    time.sleep(min(sn, kalan))
    return time.monotonic() < son


def kelime_kelime(durum, metin, aralik, son, ilk=True):
    """Altyazıyı kelime kelime büyütür (canlı altyazı gibi)."""
    kelimeler = metin.split()
    for i in range(1, len(kelimeler) + 1):
        alan = {"metin": " ".join(kelimeler[:i])}
        if ilk and i == 1:
            alan["durum"] = durum
        yuz(**alan)
        if not bekle(aralik, son):
            return False
    return True


def konus(metin, son, tohum=7, duygu=None):
    """Zarfı bir kez gönderir, altyazıyı zarfla aynı hızda kelime kelime açar."""
    zarf = sentetik_zarf(metin, tohum)
    bas = time.monotonic() + 0.2
    kelimeler = metin.split()
    yuz(durum="konusuyor", metin=kelimeler[0], zarf=zarf, bas=bas, **({"duygu": duygu} if duygu else {}))
    sure = len(zarf) * yz.ZARF_ADIM
    adim = sure / len(kelimeler)
    for i in range(2, len(kelimeler) + 1):
        if not bekle(adim, son):
            return False
        yuz(metin=" ".join(kelimeler[:i]))
    return bekle(max(0.0, bas + sure - time.monotonic()) + 0.8, son)


def olaylar_ekle():
    simdi = time.time()
    for fark, tur, metin in ((-240, "bilgi", "deneme: ses istemcisi başladı"),
                             (-180, "kullanici", "deneme: " + SOZ[:60]),
                             (-170, "maestro", "deneme: " + YANIT[:60]),
                             (-120, "onay", ONAY_KONU),
                             (-60, "hata", "deneme: " + HATA_ILETI)):
        komut("olay", {"zaman": simdi + fark, "tur": tur, "metin": metin})


def gosteri(son):
    adimlar = [
        ("uyku", lambda: yuz(durum="uyku") and bekle(3, son)),
        ("duyuyor", lambda: yuz(durum="duyuyor") and bekle(1.5, son)
         and kelime_kelime("duyuyor", SOZ, 0.3, son, ilk=False) and bekle(1.2, son)),
        ("anliyor", lambda: yuz(durum="anliyor", metin=SOZ) and bekle(3, son)),
        ("dusunuyor", lambda: yuz(durum="dusunuyor") and bekle(4, son)),
        ("konusuyor", lambda: konus(YANIT, son)),
        ("onay", lambda: yuz(durum="onay", metin=ONAY_KONU) and bekle(6, son)),
        ("hata", lambda: yuz(durum="hata", ileti=HATA_ILETI) and bekle(4, son)),
        ("mik_yok", lambda: yuz(durum="mik_yok", ileti=MIK_ILETI) and bekle(4, son)),
    ]
    for ad, adim in adimlar:
        print(f"→ {ad}", flush=True)
        if not adim():
            return


def duygular(son):
    """Göz ifadelerini sırayla gösterir (uyku durumunda, duygu alanıyla), sonra türetmeye döner."""
    yuz(durum="uyku")
    for d in yz.DUYGULAR:
        print(f"→ duygu {d}", flush=True)
        yuz(duygu=d)
        if not bekle(3, son):
            break
    yuz(duygu="")


def tek_durum(durum, son, duygu=None):
    """Tek durumda kal; canlı durumları döngüyle tazele (BAYAT_SN'ye takılmasın)."""
    print(f"→ {durum}" + (f" (duygu {duygu})" if duygu else "") + " (çıkmak için Ctrl-C)", flush=True)
    if durum == "duyuyor":
        yuz(durum="duyuyor", **({"duygu": duygu} if duygu else {}))
        while bekle(1, son) and kelime_kelime("duyuyor", SOZ, 0.3, son, ilk=False) and bekle(2, son):
            yuz(metin="")
        return
    if durum == "konusuyor":
        tohum = 7
        while konus(YANIT, son, tohum, duygu):
            tohum += 1
        return
    alan = {"durum": durum}
    if duygu:
        alan["duygu"] = duygu
    if durum in ("anliyor",):
        alan["metin"] = SOZ
    elif durum == "onay":
        alan["metin"] = ONAY_KONU
    elif durum == "hata":
        alan["ileti"] = HATA_ILETI
    elif durum == "mik_yok":
        alan["ileti"] = MIK_ILETI
    yuz(**alan)
    while bekle(60, son):
        yuz()       # "hâlâ buradayım": BAYAT_SN dolmasın


def main():
    p = argparse.ArgumentParser(prog="python3 -m sensei.yuz_dene", description=__doc__.splitlines()[0])
    p.add_argument("--durum", choices=yz.DURUMLAR, help="yalnız bu durumu göster ve beklet")
    p.add_argument("--sure", type=float, default=0, help="en çok bu kadar saniye (0 = sınırsız)")
    p.add_argument("--olay", action="store_true", help="Maestro sayfasına deneme olayları da ekle")
    p.add_argument("--birak", action="store_true", help="çıkışta uykuya alma, son durumda bırak")
    p.add_argument("--duygu", choices=yz.DUYGULAR, help="göz ifadesi (--durum ile; yalnızsa uyku durumunda)")
    p.add_argument("--duygular", action="store_true", help="göz ifadelerini sırayla göster (her biri 3 sn)")
    a = p.parse_args()
    son = time.monotonic() + (a.sure if a.sure > 0 else 10 ** 9)
    try:
        if a.olay:
            olaylar_ekle()
        if a.duygular:
            duygular(son)
        elif a.durum or a.duygu:
            tek_durum(a.durum or "uyku", son, a.duygu)
        else:
            gosteri(son)
    except KeyboardInterrupt:
        pass
    except (FileNotFoundError, ConnectionRefusedError):
        print(f"SENSEI ekran servisi çalışmıyor ({SOKET} yok)", file=sys.stderr)
        sys.exit(2)
    finally:
        if not a.birak:
            try:
                yuz(durum="uyku")
                print("→ uyku (yüz 20 sn kalır, sonra yüz/saat döngüsü; elle seçilmiş sayfa varsa ona dönülür)")
            except OSError:
                pass


if __name__ == "__main__":
    main()
