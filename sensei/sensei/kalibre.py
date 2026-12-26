"""Dokunmatik kalibrasyonu: python3 -m sensei.kalibre

Çalışan servise kalibrasyon kipini açtırır ve bitene kadar bekler. Ekranda sırayla
5 hedef (dört köşe + orta) çıkar; her birinin ortasına kalemle ya da tırnakla dokunulur.
Sonuç ~/sensei/ayar.json içine "dokunmatik" anahtarı olarak yazılır.

Ekrana erişim yoksa (SSH'siz) aynı kip, ekrana 3 sn basılı tutarak da açılır.
"""

import json
import sys
import time

from .denetim import SOKET, gonder


def main():
    try:
        cevap = json.loads(gonder("kalibre"))
    except (FileNotFoundError, ConnectionRefusedError):
        print(f"SENSEI ekran servisi çalışmıyor ({SOKET} yok). Önce: sudo systemctl start sensei-ekran",
              file=sys.stderr)
        sys.exit(2)
    if not cevap.get("tamam"):
        print(f"Kalibrasyon başlatılamadı: {cevap}", file=sys.stderr)
        sys.exit(1)
    print("Kalibrasyon başladı. Ekranda sırayla çıkan 5 hedefin (dört köşe ve orta) tam ortasına")
    print("kalemle ya da tırnakla kısa ve net dokun. 60 sn dokunulmazsa iptal olur.")
    son_adim = None
    while True:
        time.sleep(0.5)
        try:
            d = json.loads(gonder("durum"))
        except (OSError, ValueError):
            print("Servisle bağlantı koptu.", file=sys.stderr)
            sys.exit(1)
        k = d.get("kalibrasyon") or {}
        if d.get("kip") != "kalibrasyon":
            break
        adim = (k.get("evre"), k.get("adim"))
        if adim != son_adim:
            son_adim = adim
            if k.get("evre") == "topla":
                print(f"  hedef {k.get('adim', 0) + 1}/{k.get('toplam')} bekleniyor")
            elif k.get("evre") == "hata":
                print(f"  tutarsız dokunuşlar (hata ±{k.get('hata_px')} px), baştan alınıyor")
            elif k.get("evre") == "dogrula":
                print(f"  kaydedildi (hata ±{k.get('hata_px')} px). Doğrulama: ekrana dokun,"
                      " + işareti parmağının altında çıkmalı.")
    dm = d.get("dokunmatik_kalibre")
    if dm:
        print(f"Bitti. Kalibrasyon kayıtlı (hata ±{d.get('dokunmatik_hata_px')} px).")
    else:
        print("Kalibrasyon kaydedilmedi (iptal ya da zaman aşımı). Arayüz dokun = sonraki sayfa ile çalışır.")


if __name__ == "__main__":
    main()
