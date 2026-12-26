"""README ve kılavuzdaki konsol görüntülerini uydurma veriyle, tek komutla üretir.

Kullanım (depo kökünde): python sunucu/posta/onizleme_belge.py belgeler/gorseller
Gerekenler: aiohttp, playwright ve bir kez "playwright install chromium".
Gerçek arayüzü açar ama canlı kaynağa bağlanmaz: önizleme sunucusunu (onizleme_konsol.py) boş bir kapıda kendisi başlatır
ve kapatır; bütün yanıtlar bu dosyadadır. Adlar ve adresler uydurmadır (ornek.com, RFC 5737). SENSEI görüntüleri:
sensei/araclar/belge_gorselleri.py. Üretilen görsele yayımlamadan önce bakın.
"""
import argparse
import json
from pathlib import Path
import socket
import subprocess
import sys
import time
from urllib.error import URLError
from urllib.parse import urlsplit
from urllib.request import urlopen

from playwright.sync_api import sync_playwright

BURA = Path(__file__).resolve().parent
AN = "2026-01-15T11:32:08+00:00"
DINLEME_KAPALI = "try { localStorage.setItem('maestro.surekli', '0') } catch (e) {}"
GENEL = {"adres": "maestro.ornek.com", "engine": "", "hitap": "Deniz Bey", "saat_dilimi": "", "is_saat_dilimi": "", "ana_pc": "Ofis PC"}
SOHBET = [
    {"t": "kullanici", "metin": "Ofis PC'de disk durumuna bakar mısın?"},
    {"t": "asistan", "metin": "C: sürücüsünde 212 GB boş alan var, D: yüzde 71 dolu. Bir sorun görünmüyor."},
    {"t": "kullanici", "metin": "Eski günlükleri temizle."},
    {"t": "asistan", "metin": "30 günden eski 14 dosya buldum. Silmek için onayınız gerekiyor."},
]
ONAY = {"t": "onay", "id": "ornek-1", "arac": "Bash", "oto": False,
        "komut": "maestro-ajan calistir --ajan \"Ofis PC\" -- .\\gunluk-temizle.ps1 -Gun 30"}
# Kılavuzun ilk onay adımı: silinmesi kolay, zararsız bir dosya
ILK_SOHBET = [{"t": "kullanici", "metin": "maestro klasöründe deneme.txt adında boş bir dosya oluştur."}]
ILK_ONAY = {"t": "onay", "id": "ornek-2", "arac": "Bash", "oto": False, "komut": "touch ~/maestro/deneme.txt",
            "aciklama": "Boş deneme dosyası oluşturur"}
ACIK = {"t": "erisim", "dogrulandi": True, "bitis": 0, "yapilandirildi": True, "neden": "", "parti": False}
KAPALI = {"t": "erisim", "dogrulandi": False, "bitis": 0, "yapilandirildi": False, "neden": "", "parti": False}

DURUM = {"zaman": "14:32:08", "tarih": "15.01.2026", "calisma_sn": 266400, "yuk": 0.42, "cpu": 23.0, "sicaklik": 51.0, "guc": "0x0",
         "disk": {"toplam": 117, "bos": 81}, "bellek": {"toplam": 8192, "bos": 5222, "takas": 0},
         "servis": {"maestro-panel": "active", "maestro-terminal": "active"}, "tunel": "active", "surecler": [],
         "yedek": {"sonuc": "success", "zaman": "Thu 2026-01-15 03:10:00 +03"}, "konsol": {"acik": True, "mesgul": False},
         "kanarya": {"durum": "bilinmiyor"}, "pi_kodu": {"durum": "bilinmiyor"}, "ortak": {"durum": "bilinmiyor"}, "surum": None}
AYAR = {"ses_id": "", "ses": "", "izin": "default", "model": "sonnet", "oturum_karakter": 0, "kota": None, "genel": GENEL,
        "modeller": [{"id": "haiku", "ad": "Haiku · en hızlı, en az kota"}, {"id": "sonnet", "ad": "Sonnet · dengeli (önerilen)"},
                     {"id": "opus", "ad": "Opus · güçlü, kotayı hızlı tüketir"}],
        "tts_model": "eleven_v4", "tts_modeller": [{"id": "eleven_v4", "ad": "v4"}], "kullanim": {"pencereler": {}, "zaman": 0}}


def ajan(no, ad, sistem, mimari, cevrimici=True, **ek):
    return {"id": f"aj_{no:012d}", "ad": ad, "durum": "etkin", "cevrimici": cevrimici, "surum": "1.0.0",
            "bilgi": {"os": sistem, "arch": mimari, "yetenekler": ["kabuk", "claude", "dosya"], "host": f"ORNEK-{no}"}, **ek}


AJANLAR = [ajan(1, "Ofis PC", "windows", "amd64", varsayilan=True), ajan(2, "Atölye Pi", "linux", "arm64"),
           ajan(3, "Örnek sunucu", "linux", "amd64"),
           ajan(4, "Eski dizüstü", "windows", "amd64", False, son_gorulme="2026-01-05T10:00:00Z")]
LISTE = {"t": "ag_liste", "ajanlar": AJANLAR, "erisim": True, "neden": "", "zaman": 0, "masa": {}, "surum": {}}
# Bütün bütünleşmeleri bağlı bir kurulum
DOLU = {"/api/durum": DURUM, "/api/ayar": AYAR, "/api/ag/ajanlar": {"tamam": True, "erisim": True, "ajanlar": AJANLAR, "zaman": 0},
        "/api/ag/tv": {"tamam": True, "cihazlar": []}, "/api/ortak/onay": {"tamam": True, "onaylar": [], "planlar": []},
        "/api/ag/ozet": {"tamam": True, "merkez": {"erisim": True, "surum": "1.0.0"}, "yayinda": "1.0.0", "ajan": {"cevrimici": 3, "toplam": 4},
                         "masa": {"baglanti": 0, "ajanlar": [], "posta": True, "slack_dinleyici": True}},
        "/api/ortak/oto-onay": {"tamam": True, "kurallar": []}, "/api/ortak/yol": {"tamam": True, "yollar": []},
        "/api/ortak/devir": {"tamam": True, "devirler": []}, "/api/ortak/ofis/akis": {"tamam": True, "ozet": {"calisan": 0, "sahibini_bekleyen": 0}}}
# kur.sh'ın bitirdiği an: Claude ve merkez var; Ortak, Engine, Slack, tünel, web terminali ve ajan yok
ORTAK_YOK = {"tamam": False, "erisim": False, "kapali": True, "neden": "Ortak bağlı değil (ORTAK_URL ayarlanmamış)"}
TAZE = {**DOLU, "/api/durum": {**DURUM, "calisma_sn": 1500, "cpu": 6.0, "tunel": "kurulmadi", "yedek": {"sonuc": "success", "zaman": ""}, "ortak": {"durum": "kapali"},
                               "servis": {"maestro-panel": "active", "maestro-terminal": "kurulmadi"}},
        "/api/ag/ajanlar": {"tamam": True, "erisim": True, "ajanlar": [], "zaman": 0},
        "/api/ag/ozet": {"tamam": True, "merkez": {"erisim": True, "surum": "1.0.0"}, "yayinda": None, "ajan": None,
                         "masa": {"baglanti": 0, "ajanlar": [], "posta": False, "slack_dinleyici": False}},
        **{y: ORTAK_YOK for y in ("/api/ortak/onay", "/api/ortak/oto-onay", "/api/ortak/yol", "/api/ortak/ofis", "/api/ortak/ofis/akis")}}

TAZE_OLAYLAR = [KAPALI, {**LISTE, "ajanlar": []},
                {"t": "oto", "acik": False, "kalan": 0, "baslangic": 0, "dakika": 0, "kapsam": "dar", "uzakta": "gec", "slack": False},
                {"t": "bekleyenler", "imza": "0" * 16, "toplam": 0, "oneri": 0,
                 "onay": {"yerel": 0, "posta": 0, "ortak": 0, "ortak_hata": "", "ortak_kapali": True},
                 "devir": 0, "gorev": {"girdi": [], "inceleme": [], "oneri": []}, "okunamadi": [], "satirlar": [], "an": 0,
                 "metin": "bekleyen yok", "baslik": ""}]


def bos_kapi():
    """Yan yana iki boş kapı (önizleme konsolu ve masa için ikinci kapı)."""
    for _ in range(50):
        with socket.socket() as a, socket.socket() as b:
            a.bind(("127.0.0.1", 0))
            try:
                b.bind(("127.0.0.1", a.getsockname()[1] + 1))
            except (OSError, OverflowError):
                continue
            return a.getsockname()[1]
    raise SystemExit("boş kapı bulunamadı")


def bekle(sunucu, adres):
    for _ in range(100):
        if sunucu.poll() is not None:
            raise SystemExit("önizleme sunucusu açılmadı (yukarıdaki hataya bakın)")
        try:
            with urlopen(adres, timeout=2):
                return
        except (URLError, OSError):
            time.sleep(0.2)
    raise SystemExit("önizleme sunucusu yanıt vermiyor")


def konsol(tarayici, adres, olaylar, yanitlar=DOLU, genislik=1440, yukseklik=900, olcek=1):
    s = tarayici.new_page(viewport={"width": genislik, "height": yukseklik}, device_scale_factor=olcek, reduced_motion="reduce",
                          locale="tr-TR", timezone_id="Europe/Istanbul")
    s.clock.set_fixed_time(AN)
    s.add_init_script(DINLEME_KAPALI)
    soket = []
    s.route_web_socket("**/ws", lambda ws: soket.append(ws))

    def yanitla(r):
        j = yanitlar.get(urlsplit(r.request.url).path, {})
        r.fulfill(json=j, status=503 if j.get("tamam") is False else 200)
    s.route("**/api/**", yanitla)
    s.goto(adres)
    s.locator("html[data-gezinme=hazir]").wait_for()
    s.wait_for_function("document.getElementById('durumYazi').textContent === 'çevrimiçi'")
    for o in olaylar:
        soket[0].send(json.dumps(o))
    if any(o["t"] == "onay" for o in olaylar):
        s.locator(".onay .izin").wait_for()
    s.wait_for_timeout(1500)
    return s


def cek(s, yol, kirp=None):
    s.screenshot(path=yol, animations="disabled", **({"clip": kirp} if kirp else {}))
    print(f"{yol}  {yol.stat().st_size // 1024} KB")


def sohbet_kutusu(s, pay=16):
    """Sohbetin üstünden son karta kadar olan dikdörtgen."""
    return s.evaluate("""pay => {
        const p = document.querySelector('.onay').parentElement.parentElement.getBoundingClientRect();
        const son = [...document.querySelectorAll('.onay')].pop().getBoundingClientRect();
        return {x: p.x, y: p.y, width: p.width, height: son.bottom + pay - p.y};
    }""", pay)


def uret(t, adres, hedef):
    dolu = [{"t": "gecmis", "mesgul": False, "genel": GENEL, "olaylar": SOHBET}, ACIK, LISTE]
    s = konsol(t, adres, [*dolu, ONAY], yukseklik=960)
    cek(s, hedef / "konsol-genis.png")
    s.close()

    s = konsol(t, adres, [*dolu, ONAY], genislik=390, yukseklik=844, olcek=2)
    cek(s, hedef / "konsol-telefon.png")
    s.close()

    for ad, dugme, hazir in (("ajanlar-genis", "#agAc", "text=Atölye Pi"), ("ayarlar-genis", "#ayarAc", "#ayarlar[open]")):
        s = konsol(t, adres, dolu, genislik=1280, yukseklik=720)
        s.locator(dugme).click()
        s.locator(hazir).first.wait_for()
        if ad == "ayarlar-genis":
            s.locator("#ayGezinti").get_by_text("İzinler").first.click()
        s.wait_for_timeout(1000)
        cek(s, hedef / f"{ad}.png")
        s.close()

    bos = {"t": "gecmis", "mesgul": False, "genel": {**GENEL, "adres": "", "hitap": "Efendim"}, "olaylar": []}
    s = konsol(t, adres, [bos, *TAZE_OLAYLAR], TAZE)
    cek(s, hedef / "ilk-acilis.png")
    s.close()

    # Kart, ayar yapılmadan önce (Onayla soluk) ve Cloudflare Access ayarlandıktan sonra
    for ad, erisim in (("onay-kapali", KAPALI), ("onay-karti", ACIK)):
        s = konsol(t, adres, [{**bos, "olaylar": ILK_SOHBET}, erisim, ILK_ONAY], TAZE, olcek=2)
        cek(s, hedef / f"{ad}.png", sohbet_kutusu(s))
        s.close()


def main():
    ayristir = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ayristir.add_argument("hedef", type=Path, help="görsellerin yazılacağı klasör")
    a = ayristir.parse_args()
    a.hedef.mkdir(parents=True, exist_ok=True)
    kapi = bos_kapi()
    adres = f"http://127.0.0.1:{kapi}"
    sunucu = subprocess.Popen([sys.executable, str(BURA / "onizleme_konsol.py"), "--port", str(kapi)])
    try:
        bekle(sunucu, adres)
        with sync_playwright() as p:
            t = p.chromium.launch()
            uret(t, adres, a.hedef)
            t.close()
    finally:
        sunucu.terminate()
        sunucu.wait()


if __name__ == "__main__":
    main()
