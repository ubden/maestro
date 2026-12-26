"""sensei-zaman: kalıcı zamanlayıcı, alarm ve hatırlatma (ekran servisinin denetim soketi üzerinden).

  sensei-zaman kur --sure 10dk --etiket çay                 # zamanlayıcı ("10 dakika", "1 saat 30 dk", "yarım saat")
  sensei-zaman alarm --saat 07:00 --tekrar hafta_ici        # alarm (yerel saat; "sabah 7", "yarın 07:30")
  sensei-zaman hatirlat --saat 18:00 --etiket ilaç          # hatırlatma (ya da --sure 30dk)
  sensei-zaman liste                                        # bekleyenler (en yakın önce)
  sensei-zaman iptal 3 | hepsi
  sensei-zaman sustur                                       # çalan zil(ler)i sustur
Her komut --json ile tek satır JSON yazar. --olusturan maestro|ekran|elle (kayda yazılır), --kacirma atla|yakala.

Çıkış kodları (Maestro sarmalayıcılarıyla ortak düzen: 0 tamam, 2 geçersiz girdi, 3 ekran servisi yok, 4 meşgul):
0 tamam, 1 beklenmeyen hata (zaman deposu açılamadı dahil; JSON "kod": "depo"), 2 geçersiz girdi (ayrıştırma/doğrulama),
3 ekran servisi çalışmıyor, 5 bulunamadı (iptal: böyle bekleyen ya da çalan kayıt yok; sustur: çalan zil yok).
4 (meşgul) bu komutta oluşmaz: kayıtlar sıraya girmez, hemen kurulur.
"""

import argparse
import json
import sys
import time

from . import ayristir as ay

CIKIS_TAMAM, CIKIS_HATA, CIKIS_KULLANIM, CIKIS_EKRAN_YOK, CIKIS_YOK = 0, 1, 2, 3, 5
CIKIS_DEPO = CIKIS_HATA
TUR_AD = {"zamanlayici": "Zamanlayıcı", "alarm": "Alarm", "hatirlatma": "Hatırlatma"}


def _ortak(p):
    p.add_argument("--json", action="store_true", help="tek satır JSON çıktı")


def _ayristirici():
    p = argparse.ArgumentParser(prog="sensei-zaman", description="SENSEI zamanlayıcı, alarm ve hatırlatma.",
                                epilog="Çıkış: 0 tamam, 1 hata (zaman deposu yok dahil), 2 geçersiz girdi, 3 ekran "
                                       "servisi yok, 5 bulunamadı. Ayrıntı: ~/sensei/BENIOKU.md \"Komutlar\".")
    alt = p.add_subparsers(dest="komut", required=True)
    k = alt.add_parser("kur", help="zamanlayıcı kur")
    k.add_argument("--sure", required=True, help="10dk, 10 dakika, 1 saat 30 dk, yarım saat, 90 sn")
    k.add_argument("--etiket", default="")
    k.add_argument("--kacirma", choices=("atla", "yakala"))
    k.add_argument("--olusturan", default="elle")
    _ortak(k)
    for ad, yardim in (("alarm", "alarm kur"), ("hatirlat", "hatırlatma kur")):
        a = alt.add_parser(ad, help=yardim)
        if ad == "hatirlat":
            g = a.add_mutually_exclusive_group(required=True)
            g.add_argument("--saat", help="07:30, sabah 7, akşam 8, yarın 07:00")
            g.add_argument("--sure", help="şu kadar sonra: 30dk, 1 saat")
        else:
            a.add_argument("--saat", required=True, help="07:30, sabah 7, akşam 8, yarın 07:00")
        a.add_argument("--tekrar", default="yok", help="yok, gunluk, hafta_ici, hafta_sonu, haftalik, pzt,car,cum")
        a.add_argument("--etiket", default="")
        a.add_argument("--kacirma", choices=("atla", "yakala"))
        a.add_argument("--olusturan", default="elle")
        _ortak(a)
    li = alt.add_parser("liste", help="bekleyen kayıtlar")
    _ortak(li)
    i = alt.add_parser("iptal", help="kaydı iptal et")
    i.add_argument("kimlik", help="kayıt numarası ya da 'hepsi'")
    _ortak(i)
    s = alt.add_parser("sustur", help="çalan zil(ler)i sustur")
    _ortak(s)
    return p


def istek(a):
    """Komut satırı → denetim `zaman` isteği (ayrıştırma burada; hata: ValueError)."""
    if a.komut == "kur":
        return {"islem": "kur", "sure_sn": ay.sure_coz(a.sure), "etiket": a.etiket, "kacirma": a.kacirma,
                "olusturan": a.olusturan}
    if a.komut in ("alarm", "hatirlat"):
        tur = "alarm" if a.komut == "alarm" else "hatirlatma"
        if getattr(a, "sure", None):
            sn = ay.sure_coz(a.sure)
            if a.tekrar not in ("", "yok"):
                raise ValueError("--sure ile --tekrar birlikte olmaz (saat verin)")
            return {"islem": "kur", "sure_sn": sn, "etiket": a.etiket, "kacirma": a.kacirma or "yakala",
                    "olusturan": a.olusturan, "tur": "hatirlatma"}
        sa, dk, gun = ay.saat_coz(a.saat)
        return {"islem": "alarm", "tur": tur, "saat": sa, "dakika": dk, "gun": gun, "tekrar": ay.tekrar_coz(a.tekrar),
                "etiket": a.etiket, "kacirma": a.kacirma, "olusturan": a.olusturan}
    if a.komut == "iptal":
        if a.kimlik.lower() in ("hepsi", "tumu", "tümü", "all"):
            return {"islem": "iptal", "hepsi": True}
        if not a.kimlik.lstrip("#").isdigit():
            raise ValueError("iptal: kayıt numarası ya da 'hepsi'")
        return {"islem": "iptal", "kimlik": int(a.kimlik.lstrip("#"))}
    return {"islem": a.komut}


def _zaman(utc):
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(utc))


def _satir(k):
    ad = TUR_AD.get(k.get("tur"), k.get("tur"))
    etiket = f" ({k['etiket']})" if k.get("etiket") else ""
    if k.get("tur") == "zamanlayici":
        return f"#{k['id']} {ad}{etiket}: kalan {ay.geri_sayim(k['kalan_sn'])}, bitiş {_zaman(k['sonraki_utc'])[11:]}"
    return f"#{k['id']} {ad}{etiket}: {_zaman(k['sonraki_utc'])} · {k.get('tekrar_adi', k.get('tekrar'))}" \
           f" · kalan {ay.sure_metni(k['kalan_sn'])}"


def insan_metni(a, c):
    if a.komut in ("kur", "alarm", "hatirlat"):
        k = c["kayit"]
        if k.get("sure_sn"):
            return f"{TUR_AD[k['tur']]} #{k['id']} kuruldu: {ay.sure_metni(k['sure_sn'])}" + \
                (f" ({k['etiket']})" if k["etiket"] else "") + f", bitiş {_zaman(k['sonraki_utc'])[11:]}."
        return f"{TUR_AD[k['tur']]} #{k['id']} kuruldu: {_zaman(k['sonraki_utc'])} ({k['tekrar_adi']})" + \
            (f", {k['etiket']}" if k["etiket"] else "") + "."
    if a.komut == "liste":
        if not c["liste"]:
            return "Bekleyen zamanlayıcı, alarm ya da hatırlatma yok."
        return "\n".join(_satir(k) for k in c["liste"])
    if a.komut == "iptal":
        return "İptal edildi: " + ", ".join(f"#{i}" for i in c["iptal"])
    if a.komut == "sustur":
        return f"Susturuldu: {c['sustu']} zil."
    return json.dumps(c, ensure_ascii=False)


def main(argv=None):
    from ..denetim import SOKET, gonder
    a = _ayristirici().parse_args(argv)

    def cik(kod, veri, insan):
        if a.json:
            print(json.dumps(dict(veri, kod=kod), ensure_ascii=False, separators=(",", ":")))
        else:
            print(insan, file=sys.stderr if kod else sys.stdout)
        sys.exit(kod)
    try:
        govde = istek(a)
    except ValueError as e:
        cik(CIKIS_KULLANIM, {"tamam": False, "hata": str(e)}, f"sensei-zaman: {e}")
    try:
        cevap = gonder("zaman " + json.dumps(govde, ensure_ascii=False, separators=(",", ":")))
    except (FileNotFoundError, ConnectionRefusedError) as e:
        cik(CIKIS_EKRAN_YOK, {"tamam": False, "hata": f"ekran servisi çalışmıyor ({SOKET})"},
            f"SENSEI ekran servisi çalışmıyor ({SOKET}: {e}). Başlat: sudo systemctl start sensei-ekran")
    except OSError as e:
        cik(CIKIS_HATA, {"tamam": False, "hata": str(e)}, f"sensei-zaman: {e}")
    try:
        c = json.loads(cevap)
    except ValueError:
        c = {"hata": cevap[:200]}
    if not c.get("tamam"):
        hata = str(c.get("hata") or "ekran reddetti")
        kod = {"yok": CIKIS_YOK, "depo": CIKIS_DEPO, "dogrulama": CIKIS_KULLANIM}.get(c.get("kod"), CIKIS_HATA)
        cik(kod, {"tamam": False, "hata": hata}, f"sensei-zaman: {hata}")
    veri = {k: v for k, v in c.items() if k != "tamam"}
    cik(CIKIS_TAMAM, dict(veri, tamam=True), insan_metni(a, c))


if __name__ == "__main__":
    main()
