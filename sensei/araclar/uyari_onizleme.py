"""Uyarı perdelerini ve zamanlayıcı ekranlarını fb'ye dokunmadan PNG'ye çizer (geliştirme için; Pi gerekmez).

Kullanım: python3 araclar/uyari_onizleme.py /tmp/uyari-onizleme [--gercek]
Uydurma veri kullanır (ornek_veri.py); --gercek yalnız cihazın kendi ayarını ve ölçümlerini alır.
Yüz sayfası: bilgi / uyarı / kritik duyuru perdesi, zil, geri sayım, sessiz kip, Maestro karakteri; ayarlar: 8 hücreli
menü (Zamanlayıcılar, Sessiz kip) ve Zamanlayıcılar ekranı (sahte kayıtlar). Gece sessiz saatinde bilgi/uyarı perdesi
gerçek ekranda çıkmadığı için (kural gereği) bu önizlemeler gerçek çizim koduyla ama ekran belleği dışında üretilir.
"""

import os
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import ornek_veri  # noqa: E402
from ornek_veri import Wifi  # noqa: E402
from sensei import pin as pn  # noqa: E402
from sensei import tema  # noqa: E402
from sensei import uyari as uy  # noqa: E402
from sensei import yuz as yz  # noqa: E402
from sensei.sayfalar.ayar import Ayar  # noqa: E402
from sensei.sayfalar.temel import Baglam, ekran_koseleri, sayfa_noktalari, ust_serit  # noqa: E402
from sensei.sayfalar.yuz import Yuz  # noqa: E402

from ayar_onizleme import SAHTE_PIN  # noqa: E402


class Eylemci(ornek_veri.Eylemci):
    def sessiz_durum(self):
        return {"sessiz": True, "bitis": ornek_veri.AN + 3600, "kalan_sn": 3600}


def ciz_hepsi(hedef, gercek=False):
    os.makedirs(hedef, exist_ok=True)
    zemin = tema.zemin_olustur(480, 320)
    an, ayar, durum, _ = ornek_veri.kaynak(gercek)

    # ---- yüz sayfası: perdeler
    saat = [time.monotonic()]
    yon = uy.UyariYoneticisi(saat=lambda: saat[0], kayit=lambda m: None)
    yd = yz.YuzDurumu(saat[0])
    sayfa = Yuz(tohum=3, replik_havuzu=None)

    def yuz_ciz(ad, sure=3.0, **ek):
        t_son = saat[0] + sure
        while saat[0] < t_son:                     # ifade geçişi bitsin
            b = Baglam(an(), time.localtime(an()), durum, None, ayar, 480, 320, 0, 5, yuz=yd, mono=saat[0],
                       uyari=yon.gorunum(saat[0]), **ek)
            img = zemin.copy()
            d = tema.Cizici(img)
            sayfa.hazirla(b)
            ust_serit(d, 480, sayfa.baslik, sayfa.sag_baslik(b), sayfa.sag_renk)
            sayfa.ciz(img, d, b)
            ekran_koseleri(d, 480, 320)
            sayfa_noktalari(d, 480, 320, 0, 5)
            saat[0] += 0.1
        img.save(os.path.join(hedef, f"{ad}.png"))
        print(ad)

    for siddet, metin in (("bilgi", "Yedekleme bitti: 3 sunucu, 41 GB, hata yok."),
                          ("uyari", "sunucu-01 disk %92 dolu (/var/lib/docker). Temizlik önerilir.")):
        yon.ekle(uy.Uyari("duyuru", siddet, "zabbix" if siddet == "uyari" else "n8n", metin,
                          kaynak="zabbix" if siddet == "uyari" else "n8n"))
        yuz_ciz(f"duyuru-{siddet}-onizleme", 1.2)
        yon.dokun()
    yon.ekle(uy.Uyari("duyuru", "kritik", "zabbix", "sunucu-01 erişilemiyor: ping yanıtı yok (5 dk).",
                      kaynak="zabbix"))
    yuz_ciz("duyuru-kritik-kasli-onizleme", 1.0)
    yon.dokun()
    yuz_ciz("sessiz-onizleme", 2.0, sessiz=True, zaman=(("çay", 301.0),))

    # ---- ayarlar: menü ve Zamanlayıcılar
    gecici = tempfile.mkdtemp()
    pin_yolu = os.path.join(gecici, "pin")
    pn.yaz(SAHTE_PIN, pin_yolu)
    ayar["dokunmatik"] = ayar.get("dokunmatik") or ornek_veri.KALIBRASYON
    s = Ayar(wifi=Wifi(), pin_yolu=pin_yolu, esli=True, bilgi_toplayici=lambda: {})
    s.uygulamaya_bagla(Eylemci())
    s.pin_girdi = SAHTE_PIN
    s._pin_dene()

    def ayar_ciz(ad):
        b = Baglam(simdi=an(), lt=time.localtime(an()), durum=durum, sistem=None, ayar=ayar, gen=480, yuk=320,
                   no=4, toplam=5, mono=time.monotonic())
        img = zemin.copy()
        d = tema.Cizici(img)
        s.hazirla(b)
        ust_serit(d, 480, s.baslik, time.strftime("%H:%M:%S", b.lt))
        s.ciz(img, d, b)
        ekran_koseleri(d, 480, 320)
        sayfa_noktalari(d, 480, 320, 4, 5)
        img.save(os.path.join(hedef, f"{ad}.png"))
        print(ad)
    s.ekran = "menu"
    ayar_ciz("ayar-menu-onizleme")
    s.ekran = "zaman"
    s.ileti = "#9 5 dk kuruldu"
    ayar_ciz("ayar-zamanlayicilar-onizleme")


def main():
    arg = [a for a in sys.argv[1:] if a != "--gercek"]
    ciz_hepsi(arg[0] if arg else "/tmp/uyari-onizleme", "--gercek" in sys.argv)


if __name__ == "__main__":
    main()
