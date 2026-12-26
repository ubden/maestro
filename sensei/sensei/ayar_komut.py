"""sensei-ayar: SENSEI'nin sesle ilgili iki ayarı (0.7.1; Maestro'nun maestro-sensei-ayar köprüsü ve elle kullanım).

  sensei-ayar pencere 20|40|60 [--json]          # dinleme penceresi (sn): "Sensei"/dokunuştan ve her yanıttan sonra
                                                 # hitapsız söz bu kadar sn kabul edilir (varsayılan 40)
  sensei-ayar duyarlilik dusuk|orta|yuksek [--json]
                                                 # mikrofon duyarlılığı: USB mikrofonun ALSA "Mic" kazancı 8 / 12 / 16
  sensei-ayar durum [--json]                     # {"pencere_sn", "duyarlilik", "kazanc"}

Ayarlar → SES ekranıyla aynı yol: ekran servisinin denetim soketine gider, ayar.json'u uygulamanın kendi yazma yolu
(ayar_degistir) yazar, ses istemcisine hemen bildirilir. Başka ayar bu komutla değişmez.

Çıkış kodları: 0 tamam, 1 beklenmeyen hata, 2 geçersiz girdi, 3 ekran servisi çalışmıyor.
"""

import argparse
import json
import sys

CIKIS_TAMAM, CIKIS_HATA, CIKIS_KULLANIM, CIKIS_EKRAN_YOK = 0, 1, 2, 3
PENCERELER = (20, 40, 60)
DUYARLILIKLAR = ("dusuk", "orta", "yuksek")


def dogrula(islem, deger=None):
    """→ denetim soketine gidecek nesne; geçersizse ValueError."""
    if islem == "durum":
        if deger is not None:
            raise ValueError("durum değer almaz")
        return {"islem": "durum"}
    if islem == "pencere":
        try:
            n = int(str(deger))
        except (TypeError, ValueError):
            raise ValueError("pencere 20, 40 ya da 60 (sn) olmalı") from None
        if n not in PENCERELER:
            raise ValueError("pencere 20, 40 ya da 60 (sn) olmalı")
        return {"islem": "pencere", "deger": n}
    if islem == "duyarlilik":
        d = str(deger or "").strip().lower().replace("ü", "u").replace("ş", "s")
        if d not in DUYARLILIKLAR:
            raise ValueError("duyarlılık dusuk, orta ya da yuksek olmalı")
        return {"islem": "duyarlilik", "deger": d}
    raise ValueError("işlem pencere, duyarlilik ya da durum olmalı")


def main(argv=None):
    from .denetim import SOKET, gonder
    p = argparse.ArgumentParser(prog="sensei-ayar", description=__doc__.split("\n\n")[0],
                                epilog=__doc__.split("\n\n", 1)[1], formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("islem")
    p.add_argument("deger", nargs="?")
    p.add_argument("--json", action="store_true", help="tek satır JSON çıktı")
    a = p.parse_args(argv)

    def cik(kod, veri, insan):
        if a.json:
            print(json.dumps(dict(veri, kod=kod), ensure_ascii=False, separators=(",", ":")))
        else:
            print(insan, file=sys.stderr if kod else sys.stdout)
        sys.exit(kod)
    try:
        d = dogrula(a.islem, a.deger)
    except ValueError as e:
        cik(CIKIS_KULLANIM, {"tamam": False, "hata": str(e)}, f"sensei-ayar: {e}")
    try:
        cevap = gonder("ayar " + json.dumps(d, separators=(",", ":")))
    except (FileNotFoundError, ConnectionRefusedError) as e:
        cik(CIKIS_EKRAN_YOK, {"tamam": False, "hata": f"ekran servisi çalışmıyor ({SOKET})"},
            f"SENSEI ekran servisi çalışmıyor ({SOKET}: {e}). Başlat: sudo systemctl start sensei-ekran")
    except OSError as e:
        cik(CIKIS_HATA, {"tamam": False, "hata": str(e)}, f"sensei-ayar: {e}")
    try:
        c = json.loads(cevap)
    except ValueError:
        c = {"hata": cevap[:200]}
    if not c.get("tamam"):
        hata = str(c.get("hata") or "ekran reddetti")
        cik(CIKIS_KULLANIM if c.get("kod") == "dogrulama" else CIKIS_HATA, {"tamam": False, "hata": hata},
            f"sensei-ayar: {hata}")
    veri = {k: v for k, v in c.items() if k != "tamam"}
    cik(CIKIS_TAMAM, dict(veri, tamam=True), f"Dinleme penceresi {c.get('pencere_sn')} sn, mikrofon duyarlılığı "
        f"{c.get('duyarlilik')} (kazanç {c.get('kazanc')}/16).")


if __name__ == "__main__":
    main()
