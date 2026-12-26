"""Ayarlar PIN'ini değiştirir (SSH'tan, etkileşimli). PIN ekrana, günlüğe, dosyaya düz yazılmaz; yalnız özeti.

Kullanım (cihazda, servis kullanıcısıyla):
  cd ~/sensei && python3 -m sensei.pin_ayarla

PIN iki kez sorulur (görünmez). /etc/sensei/ayarlar-pin atomik olarak yeniden yazılır (kur.sh dizini hazırlar).
Ekran servisi yeni PIN'i bir sonraki denemede kendisi okur; yeniden başlatma gerekmez. Cihazda PIN'in kendisi durmaz:
PIN'i parola kasanızda saklayın.
"""

import getpass
import sys

from . import pin as pn


def main():
    yol = pn.PIN_YOLU
    if not sys.stdin.isatty():
        print("Etkileşimli çalıştırın (ssh -t ...): PIN terminalden sorulur.", file=sys.stderr)
        sys.exit(2)
    try:
        bir = getpass.getpass(f"Yeni PIN ({pn.UZUNLUK[0]}-{pn.UZUNLUK[1]} hane): ")
        if not pn.gecerli_mi(bir):
            print(f"Geçersiz: PIN {pn.UZUNLUK[0]}-{pn.UZUNLUK[1]} haneli rakam olmalı. Değişiklik yok.",
                  file=sys.stderr)
            sys.exit(1)
        iki = getpass.getpass("Yeni PIN (yeniden): ")
    except (KeyboardInterrupt, EOFError):
        print("\nVazgeçildi. Değişiklik yok.", file=sys.stderr)
        sys.exit(130)
    if bir != iki:
        print("İki giriş aynı değil. Değişiklik yok.", file=sys.stderr)
        sys.exit(1)
    try:
        pn.yaz(bir, yol)
    except PermissionError:
        print(f"{yol} yazılamadı (izin). Önce: sudo bash ~/sensei/kur.sh (dizini hazırlar)", file=sys.stderr)
        sys.exit(1)
    except OSError as e:
        print(f"{yol} yazılamadı: {type(e).__name__}", file=sys.stderr)
        sys.exit(1)
    print(f"PIN güncellendi ({yol}; yalnız özet). PIN'i parola kasanızda saklayın.")


if __name__ == "__main__":
    main()
