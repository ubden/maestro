"""Ayarlar sayfasının bütün ekranlarını fb'ye dokunmadan PNG'ye çizer (geliştirme için; Pi gerekmez).

Kullanım: python3 araclar/ayar_onizleme.py /tmp/ayar-onizleme [--gercek]
Uydurma veri (ornek_veri.py) ve sahte PIN (geçici dosya) kullanılır; ağa, PIN dosyasına, ayar.json'a dokunulmaz.
--gercek: ağ, güç ve sistem ölçümleri cihazdan; Wi-Fi listesi yine uydurma.
"""

import os
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import ornek_veri  # noqa: E402
from ornek_veri import Eylemci, Wifi  # noqa: E402
from sensei import pin as pn  # noqa: E402
from sensei import tema  # noqa: E402
from sensei import wifi as wf  # noqa: E402
from sensei.sayfalar.ayar import Ayar  # noqa: E402
from sensei.sayfalar.temel import Baglam, ekran_koseleri, sayfa_noktalari, ust_serit  # noqa: E402

SAHTE_PIN = "246810"


def ciz_hepsi(hedef, gercek=False):
    os.makedirs(hedef, exist_ok=True)
    gecici = tempfile.mkdtemp()
    pin_yolu = os.path.join(gecici, "pin")
    pn.yaz(SAHTE_PIN, pin_yolu)
    an, ayar, durum, sistem = ornek_veri.kaynak(gercek)
    ayar["dokunmatik"] = ayar.get("dokunmatik") or ornek_veri.KALIBRASYON
    zemin = tema.zemin_olustur(480, 320)
    s = Ayar(wifi=Wifi(), pin_yolu=pin_yolu, esli=True, bilgi_toplayici=ornek_veri.baglanti_bilgisi)
    s.uygulamaya_bagla(Eylemci())

    def ciz(ad):
        b = Baglam(simdi=an(), lt=time.localtime(an()), durum=durum, sistem=sistem, ayar=ayar, gen=480, yuk=320,
                   no=4, toplam=5, mono=time.monotonic())
        img = zemin.copy()
        d = tema.Cizici(img)
        s.hazirla(b)
        ust_serit(d, 480, s.baslik, time.strftime("%H:%M:%S", b.lt))
        s.ciz(img, d, b)
        if not s.tam_ekran:
            ekran_koseleri(d, 480, 320)
            sayfa_noktalari(d, 480, 320, 4, 5)
        img.save(os.path.join(hedef, f"{ad}.png"))
        print(ad)

    s.pin_girdi = "246"
    ciz("01-kilit")
    s.pin_girdi = ""
    for c in SAHTE_PIN:
        s.pin_girdi += c
    s._pin_dene()
    for ekran in ("menu", "wifi", "dongu", "yuz", "cihaz", "saat_dilimi", "ses"):
        s.ekran = ekran
        ciz(f"02-{ekran}")
    s._tara()
    ciz("03-tarama")
    s.ekran = "baglanti"
    s._bilgi_topla()
    ciz("03-baglanti")
    s._profilleri_yukle()
    ciz("03-kayitli")
    s.secili = Wifi.agl[1]
    s.ekran = "parola"
    for c in "gizli-deneme":
        s.klavye._metin.append(c)
    ciz("04-parola-gizli")
    s.goster = True
    s.klavye.katman = "rakam"
    ciz("04-parola-acik-rakam")
    s.klavye.katman = "simge"
    ciz("04-parola-simge")
    s.goster = False
    s.ekran = "baglaniyor"

    class Is:
        ad, ilerleme, bas, bitti = "baglan", "internet_denetleniyor", time.monotonic() - 17, False
    s.is_ = Is()
    ciz("05-baglaniyor")
    s.is_ = None
    for durum_ad in ("baglandi", "geri_donuldu", "donulemedi"):
        s.wifi_sonuc = wf.Sonuc(durum_ad, "" if durum_ad == "baglandi" else "parola yanlış ya da eksik",
                                Wifi.agl[1].ssid, ornek_veri.SSID, ornek_veri.IP, 47.0, True)
        s.ekran = "sonuc"
        ciz(f"06-sonuc-{durum_ad}")
    s._pencere("EMİN MİSİNİZ?", ["Cihaz yeniden başlatılacak.", "Ekran ve SSH ~1 dk gider."], "YENİDEN BAŞLAT",
               lambda: None, donus="cihaz", renk=tema.UYARI)
    ciz("07-onay")
    s.kilitle()
    s.kilit.yanlis, s.kilit.kilit_bitis = 5, time.monotonic() + 42
    ciz("08-kilitli")
    ayar.pop("dokunmatik")
    ciz("09-kalibrasyonsuz")


def main():
    arg = [a for a in sys.argv[1:] if a != "--gercek"]
    ciz_hepsi(arg[0] if arg else "/tmp/ayar-onizleme", "--gercek" in sys.argv)


if __name__ == "__main__":
    main()
