"""fb'ye dokunmadan sayfaları PNG'ye çizer (geliştirme ve inceleme için; Pi gerekmez).

Kullanım: python3 araclar/onizleme.py /tmp/onizleme [--gercek]
Uydurma veri kullanır (ornek_veri.py). --gercek: cihazın kendi ölçümleri (Maestro yoklaması, ağ, vcgencmd).
"""

import math
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import ornek_veri  # noqa: E402
from sensei import tema  # noqa: E402
from sensei.sayfalar import sayfalari_olustur  # noqa: E402
from sensei.sayfalar.kalibrasyon import Kalibrasyon  # noqa: E402
from sensei.sayfalar.renk import RenkSinamasi  # noqa: E402
from sensei.sayfalar.temel import Baglam, ekran_koseleri, sayfa_noktalari, ust_serit  # noqa: E402

GEN, YUK = 480, 320


def ciz_hepsi(hedef, gercek=False):
    os.makedirs(hedef, exist_ok=True)
    an, ayar, durum, sistem = ornek_veri.kaynak(gercek)
    olaylar, duyurular = ((), ()) if gercek else (ornek_veri.olaylar(), ornek_veri.duyurular())
    zemin = tema.zemin_olustur(GEN, YUK)
    sayfalar = sayfalari_olustur()

    def ciz(no, sayfa, yol, yd=None, mono=None):
        simdi = an()
        b = Baglam(simdi, time.localtime(simdi), durum, sistem, ayar, GEN, YUK, no, len(sayfalar),
                   yuz=yd, mono=mono, olaylar=olaylar, duyurular=duyurular)
        img = zemin.copy()
        d = tema.Cizici(img)
        t0 = time.perf_counter()
        if hasattr(sayfa, "acildi"):
            sayfa.acildi()
        if hasattr(sayfa, "hazirla"):
            sayfa.hazirla(b)
        ust_serit(d, GEN, sayfa.baslik, sayfa.sag_baslik(b))
        sayfa.ciz(img, d, b)
        ekran_koseleri(d, GEN, YUK)
        sayfa_noktalari(d, GEN, YUK, no, len(sayfalar))
        ms = (time.perf_counter() - t0) * 1000
        img.save(yol)
        print(f"{yol} ({ms:.1f} ms)")

    for no, sayfa in enumerate(sayfalar):
        ciz(no, sayfa, os.path.join(hedef, f"{no + 1}-{sayfa.ad}.png"))

    # yüz sayfasının bütün durumları (gösteri metinleriyle; fb'ye dokunmaz)
    from sensei import yuz as yz
    from sensei import yuz_dene
    ornek = {
        "duyuyor": {"metin": yuz_dene.SOZ},
        "anliyor": {"metin": yuz_dene.SOZ},
        "konusuyor": {"metin": yuz_dene.YANIT, "zarf": (0.9,) * 20, "bas": 99.0},
        "onay": {"metin": yuz_dene.ONAY_KONU},
        "hata": {"ileti": yuz_dene.HATA_ILETI},
        "mik_yok": {"ileti": yuz_dene.MIK_ILETI},
    }
    from sensei.sayfalar.yuz import Yuz

    def yuz_ciz(no, yol, yd, sure, kosul=None, ruh=None, bakis=None):
        """Yeni bir yüz sayfasını (sabit tohum) 0,04 sn adımlarla `sure` kadar yaşatır; son kareyi ya da
        kosul(sayfa) doğru olan ilk kareyi kaydeder. ruh: boşta yaşamı bu ruh hâlinden başlat;
        bakis: (gx, gy) sabit bakış (kendiliğinden bakış ve mikro sakkad kapalı)."""
        from sensei.goz import GozYasami
        sayfa = Yuz(tohum=3, replik_havuzu=None)
        sayfa.acildi()
        t0 = 100.0
        mono = t0
        if ruh:
            sayfa.yasam = GozYasami(t0, 3)
            sayfa.yasam._durum = yd.durum
            sayfa.yasam._ruh_kur(ruh, t0)
        while True:
            simdi = an()
            b = Baglam(simdi, time.localtime(simdi), durum, sistem, ayar, GEN, YUK, no, len(sayfalar),
                       yuz=yd, mono=mono)
            img = zemin.copy()
            d = tema.Cizici(img)
            if bakis is not None and sayfa.yasam is not None:
                sayfa.yasam._bakis_hedef = bakis
                sayfa.yasam.sonraki_bakis = sayfa.yasam.sonraki_mikro_sakkad = math.inf
                sayfa.yasam._mikro_ofset = (0, 0)
            sayfa.hazirla(b)
            ust_serit(d, GEN, sayfa.baslik, sayfa.sag_baslik(b))
            sayfa.ciz(img, d, b)
            ekran_koseleri(d, GEN, YUK)
            sayfa_noktalari(d, GEN, YUK, no, len(sayfalar))
            if (kosul and kosul(sayfa)) or mono - t0 >= sure:
                break
            mono += 0.04
        img.save(yol)
        print(f"{yol} (t={mono - t0:.2f} sn, ifade {sayfa.yasam.ifade}, ruh {sayfa.yasam.ruh})")

    for no, sayfa in enumerate(sayfalar):
        if sayfa.ad != "yuz":
            continue
        for ad in yz.DURUMLAR:
            yd = yz.YuzDurumu(100.0)
            yd.uygula({"durum": ad, **ornek.get(ad, {})}, 100.0)
            yd.mesaj_sayisi = 1
            if ad == "konusuyor":
                yd.zarf, yd.bas = tuple(0.5 + 0.45 * math.sin(i * 0.7) for i in range(80)), 100.5
            yuz_ciz(no, os.path.join(hedef, f"{no + 1}-yuz-{ad}.png"), yd, 1.5)
        for duygu in yz.DUYGULAR:
            yd = yz.YuzDurumu(100.0)
            yd.uygula({"durum": "uyku", "duygu": duygu}, 100.0)
            yd.mesaj_sayisi = 1
            yuz_ciz(no, os.path.join(hedef, f"{no + 1}-duygu-{duygu}.png"), yd, 1.0)
        # kırpmanın ortası (en ince an), uyuyan göz, istemci hiç bağlanmamış uyku
        yd = yz.YuzDurumu(100.0)
        yd.mesaj_sayisi = 1
        yuz_ciz(no, os.path.join(hedef, f"{no + 1}-yuz-kirpma.png"), yd, 20.0,
                kosul=lambda s: s.plan.gosterilen["goz"][0].sol.yuk < 20 and s.yasam.ifade != "uyuyor")
        for ad, bakis in (("notr", (0.0, 0.0)), ("saga-bakis", (30.0, 0.0)), ("sola-yukari-bakis", (-24.0, -8.0))):
            yd = yz.YuzDurumu(100.0)
            yd.mesaj_sayisi = 1
            yuz_ciz(no, os.path.join(hedef, f"{no + 1}-yuz-{ad}.png"), yd, 1.0, bakis=bakis)
        for ruh in ("uykulu", "uyuyor"):
            yd = yz.YuzDurumu(100.0)
            yd.mesaj_sayisi = 1
            yuz_ciz(no, os.path.join(hedef, f"{no + 1}-yuz-uyku-{ruh}.png"), yd, 3.0, ruh=ruh)
        yd = yz.YuzDurumu(100.0)
        yuz_ciz(no, os.path.join(hedef, f"{no + 1}-yuz-uyku-istemci-yok.png"), yd, 0.5)
    for ad, cizici in (("renk", RenkSinamasi()), ("kalibrasyon", Kalibrasyon())):
        b = Baglam(an(), time.localtime(an()), durum, sistem, ayar, GEN, YUK, 0, len(sayfalar))
        img = zemin.copy()
        d = tema.Cizici(img)
        ust_serit(d, GEN, cizici.baslik, time.strftime("%H:%M:%S", b.lt))
        if ad == "renk":
            cizici.ciz(img, d, b, 6, "RGB")
        else:
            ekran_koseleri(d, GEN, YUK)
            cizici.ciz(img, d, b)
        yol = os.path.join(hedef, f"9-{ad}.png")
        img.save(yol)
        print(yol)


def main():
    arg = [a for a in sys.argv[1:] if a != "--gercek"]
    ciz_hepsi(arg[0] if arg else "/tmp/onizleme", "--gercek" in sys.argv)


if __name__ == "__main__":
    main()
