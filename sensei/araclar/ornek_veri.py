"""Önizleme araçlarının uydurma verisi: belgelerdeki görsellere gerçek ağ adı, adres ya da ölçüm girmesin.

Önizlemeler varsayılan olarak bunu kullanır; cihazın kendi verisi `--gercek` ile çizilir (o çıktı yayımlanmaz).
Saat sabittir (15.01.2026 10:24:36): aynı kod aynı görseli üretir. Ağa, ayar.json'a ve /proc'a bakılmaz.
Adresler belge aralığından (192.0.2.0/24), alan adları example.com'dandır; testler/test_ornek_veri.py denetler.
"""

import calendar
import copy
import os
import time

from sensei import wifi as wf
from sensei.ayar import VARSAYILAN, yukle
from sensei.veri import AgIzleyici, Durum, GucIzleyici, MaestroYoklayici, SistemOlcer

SAAT_DILIMI = "Europe/Istanbul"
AN = float(calendar.timegm((2026, 1, 15, 7, 24, 36)))       # 15.01.2026 10:24:36 (+03)
IP = "192.0.2.24"
SSID = "Ornek-Ev"
KALIBRASYON = {"matris": [[0.1255, 0, -18], [0, -0.0835, 332.6]], "hata_px": 3.0}


def saati_sabitle():
    """Yerel saati +03 yapar (tzdata gerekmez); çizim kodu time.localtime kullanır."""
    os.environ["TZ"] = "<+03>-3"
    if hasattr(time, "tzset"):
        time.tzset()


def ayar():
    a = copy.deepcopy(VARSAYILAN)
    a["maestro_saglik_url"] = "https://maestro.example.com/pwa/ajan/saglik"
    a["dokunmatik"] = copy.deepcopy(KALIBRASYON)
    return a


def durum():
    d = Durum()
    d.maestro_url = ayar()["maestro_saglik_url"]
    d.maestro_bagli, d.maestro_surum, d.maestro_gecikme_ms = True, "0.8.0", 84
    d.maestro_son_basari = d.maestro_son_deneme = AN - 12
    d.maestro_sonraki = AN + 18
    d.internet, d.arayuz, d.ip = True, "wlan0", IP
    d.wifi_ssid, d.wifi_dbm = SSID, -52
    d.guc_kod, d.guc_ext5v, d.guc_cekirdek_v = 0, 5.09, 0.88
    return d


class Sistem:
    """veri.SistemOlcer yerine: hep aynı ölçüm."""

    def olc(self):
        return {"ad": "sensei", "model": "Pi 5 B r1.0", "cekirdek": "6.12.47", "cpu": 7.0, "yuk": (0.31, 0.28, 0.22),
                "sicaklik": 51.6, "bellek_top_mb": 8064.0, "bellek_kul_mb": 1218.0, "disk_top_gb": 58.2,
                "disk_kul_gb": 9.7, "calisma_sn": 3 * 86400 + 4 * 3600 + 720, "surec_cpu": 1.9, "surec_mb": 71.0}


def ses_duzey():
    return {"mik": "acik", "son_db": -31.0, "tepe_db": -24.0, "taban_db": -58.0, "cikis": "USB Audio"}


def olaylar():
    return tuple({"zaman": AN - sn, "tur": tur, "metin": metin} for sn, tur, metin in (
        (1560, "kullanici", "Yedekler alındı mı?"), (1552, "maestro", "Alındı: 3 sunucu, hata yok."),
        (900, "onay", "sunucu-01: servis yeniden başlatma"), (640, "bilgi", "Onaylandı (panel)"),
        (610, "maestro", "Servis çalışıyor.")))


def duyurular():
    return tuple({"zaman": AN - sn, "siddet": siddet, "kaynak": kaynak, "metin": metin, "durum": "gosterildi"}
                 for sn, siddet, kaynak, metin in (
        (7200, "bilgi", "yedek", "3 sunucu, 41 GB"), (2400, "uyari", "izleme", "sunucu-02 disk %81"),
        (300, "bilgi", "takvim", "11:00 toplantı")))


class Wifi:
    """wifi.Wifi yerine: uydurma ağ listesi."""
    gecis_sn = 45.0
    agl = [wf.Ag(SSID, 82, "WPA2", "psk", True, True), wf.Ag(SSID + "-5G", 64, "WPA2 WPA3", "psk"),
           wf.Ag("Kafe Misafir", 41, "", "acik"), wf.Ag("Ofis-Kurumsal", 38, "WPA2 802.1X", "kurumsal"),
           wf.Ag("Çok uzun bir kablosuz ağ adı burada", 22, "WPA3", "sae"), wf.Ag("Yedek", 12, "WPA2", "psk"),
           wf.Ag("Son", 5, "WPA2", "psk")]
    profil = [wf.Profil("netplan-wlan0-" + SSID, "u1", SSID, 0, True, True),
              wf.Profil("sensei-" + SSID + "-5G", "u2", SSID + "-5G", 1, True, False)]

    def tara(self, yeniden=True):
        return list(self.agl)

    def profiller(self):
        return list(self.profil)


class Eylemci:
    """Ayarlar sayfasının uygulamadan istediği işler: hepsi "tamam" der, hiçbir şey yapmaz."""

    def saat_dilimi(self):
        return SAAT_DILIMI

    def ses_duzey(self):
        return ses_duzey()

    def zaman_liste(self):
        def yerel(sn):
            return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(AN + sn))
        return [{"id": 3, "tur": "zamanlayici", "etiket": "çay", "kalan_sn": 581.2, "sonraki_yerel": yerel(581)},
                {"id": 4, "tur": "alarm", "etiket": "uyan", "kalan_sn": 74124, "tekrar_adi": "hafta içi",
                 "sonraki_yerel": yerel(74124)},
                {"id": 5, "tur": "hatirlatma", "etiket": "ilaç", "kalan_sn": 27324, "tekrar_adi": "bir kez",
                 "sonraki_yerel": yerel(27324)},
                {"id": 6, "tur": "zamanlayici", "etiket": "", "kalan_sn": 1700, "sonraki_yerel": yerel(1700)}]

    def __getattr__(self, ad):
        return lambda *a, **k: (True, "tamam")


def baglanti_bilgisi():
    return {"ajan_servis": "active", "tunel_servis": "active", "tunel_acilista": "enabled",
            "ajan": {"bagli": True, "ad": "SENSEI", "surum": "0.8.0"}, "ajan_hata": None}


def kaynak(gercek=False):
    """(an(), ayar, durum, sistem). gercek: cihazın kendi ayarı ve bir kezlik ölçümü."""
    if not gercek:
        saati_sabitle()
        return (lambda: AN), ayar(), durum(), Sistem()
    a, d = yukle(), Durum()
    if a["maestro_saglik_url"]:
        MaestroYoklayici(d, a["maestro_saglik_url"]).yokla()
        d.maestro_sonraki = time.time() + 30
    AgIzleyici(d).olc()
    GucIzleyici(d).olc()
    return time.time, a, d, SistemOlcer()
