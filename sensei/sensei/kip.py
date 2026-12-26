"""sensei-kip: SENSEI'nin sessiz kipi (Maestro rutinleri ve ayarlar sayfası).

  sensei-kip sessiz [--sure DK]     # replikler ve bilgi/uyarı duyuruları ekrana çıkmaz, gözler sakin/uykulu;
                                    # kritik duyuru ve zamanlayıcı/alarm bitişi YİNE gösterilir. --sure dk sonra normale döner
  sensei-kip normal                 # sessiz kipten çık
  sensei-kip durum [--json]         # {"sessiz": bool, "bitis": epoch|null, "kalan_sn": …}
  sensei-kip nobet acik|duraklatildi|kapali [--bas EPOCH] [--olay N] [--son EPOCH] [--neden METİN] [--ttl SN]
                                    # 0.6.1: evin nöbet kipi (Maestro paneli yollar: maestro-sensei-kip nobet …); her sayfada
                                    # ibare, açıkken "nöbette" gözler, yeni hareket (--son artınca) kısa tepki. --ttl (180)
                                    # içinde yenilenmezse "nöbet durumu bilinmiyor"a düşer (sensei/nobet.py)
  sensei-kip nobet durum            # {"nobet": {"durum", "gorunen", "bas", "olay", "son", "kalan_sn", …}}
Her komut --json ile tek satır JSON yazar.

Durum ekran servisinde tutulur ve /run/sensei/kip.json'a yazılır: servis yeniden başlasa (bekçi) da sürer, cihaz
yeniden açılınca normal kiple başlar (ayar.json'a yazılmaz).

Çıkış kodları (Maestro sarmalayıcılarıyla ortak düzen): 0 tamam, 1 beklenmeyen hata, 2 geçersiz girdi, 3 ekran servisi
çalışmıyor. 4 (meşgul) oluşmaz.
"""

import argparse
import json
import os
import sys
import time

SURE_ARALIK_DK = (1.0, 24 * 60.0)
CIKIS_TAMAM, CIKIS_HATA, CIKIS_KULLANIM, CIKIS_EKRAN_YOK = 0, 1, 2, 3


def kip_yolu():
    from .denetim import SOKET
    return os.path.join(os.path.dirname(SOKET), "kip.json")


def dogrula(islem, sure_dk=None):
    """→ {"islem", "sure_dk"}; geçersizse ValueError."""
    if islem not in ("sessiz", "normal", "durum"):
        raise ValueError("işlem sessiz, normal ya da durum olmalı")
    if sure_dk is not None:
        if islem != "sessiz":
            raise ValueError("--sure yalnız sessiz ile")
        if isinstance(sure_dk, bool) or not isinstance(sure_dk, (int, float)) or sure_dk != sure_dk:
            raise ValueError("süre dakika (sayı) olmalı")
        if not SURE_ARALIK_DK[0] <= float(sure_dk) <= SURE_ARALIK_DK[1]:
            raise ValueError(f"süre {SURE_ARALIK_DK[0]:.0f}..{SURE_ARALIK_DK[1]:.0f} dk olmalı")
        sure_dk = float(sure_dk)
    return {"islem": islem, "sure_dk": sure_dk}


def sure_dk_coz(metin):
    """--sure: dakika sayısı ("90") ya da Türkçe süre ("1 saat 30 dk")."""
    try:
        return float(str(metin).replace(",", "."))
    except ValueError:
        from .zaman.ayristir import sure_coz
        return sure_coz(metin) / 60.0


def durum_sozlugu(sessiz, simdi=None):
    """Ekranın sessiz kip kaydı (None ya da {"bas", "bitis", "kaynak"}) → komut yanıtı."""
    simdi = time.time() if simdi is None else simdi
    if not sessiz:
        return {"sessiz": False, "bitis": None, "kalan_sn": None}
    bitis = sessiz.get("bitis")
    return {"sessiz": True, "bitis": bitis, "kalan_sn": None if bitis is None else round(max(0.0, bitis - simdi)),
            "bas": sessiz.get("bas"), "kaynak": sessiz.get("kaynak", "")}


def _ayristirici():
    p = argparse.ArgumentParser(prog="sensei-kip", description="SENSEI sessiz kipi.",
                                epilog="Çıkış: 0 tamam, 1 hata, 2 geçersiz girdi, 3 ekran servisi yok.")
    p.add_argument("islem", choices=("sessiz", "normal", "durum", "nobet"))
    p.add_argument("nobet_durum", nargs="?", choices=("acik", "duraklatildi", "kapali", "durum"),
                   help="nobet ile: evin nöbet kipinin durumu")
    p.add_argument("--sure", help="sessiz kip süresi, dakika (1..1440; ya da '1 saat 30 dk'); yoksa süresiz")
    p.add_argument("--bas", type=float, help="nobet: nöbetin başladığı an (epoch)")
    p.add_argument("--olay", type=int, help="nobet: hareket sayısı")
    p.add_argument("--son", type=float, help="nobet: son hareketin anı (epoch; artınca SENSEI kısa tepki verir)")
    p.add_argument("--neden", help="nobet: duraklatma nedeni (kısa metin)")
    p.add_argument("--ttl", type=float, help="nobet: bu kadar sn içinde yenilenmezse 'bilinmiyor' (10..21600; 180)")
    p.add_argument("--json", action="store_true", help="tek satır JSON çıktı")
    return p


def main(argv=None):
    from .denetim import SOKET, gonder
    a = _ayristirici().parse_args(argv)

    def cik(kod, veri, insan):
        if a.json:
            print(json.dumps(dict(veri, kod=kod), ensure_ascii=False, separators=(",", ":")))
        else:
            print(insan, file=sys.stderr if kod else sys.stdout)
        sys.exit(kod)
    try:
        if a.islem == "nobet":
            if not a.nobet_durum:
                raise ValueError("nobet ile durum gerekli: acik, duraklatildi, kapali ya da durum")
            if a.nobet_durum == "durum":
                d = {"islem": "nobet", "durum": "durum"}
            else:
                from .nobet import dogrula as nobet_dogrula
                n = nobet_dogrula(a.nobet_durum, a.bas, a.olay, a.son, a.neden, a.ttl)
                d = dict(n, islem="nobet")
        else:
            if a.nobet_durum:
                raise ValueError("durum argümanı yalnız nobet ile")
            d = dogrula(a.islem, None if a.sure is None else sure_dk_coz(a.sure))
    except ValueError as e:
        cik(CIKIS_KULLANIM, {"tamam": False, "hata": str(e)}, f"sensei-kip: {e}")
    try:
        cevap = gonder("kip " + json.dumps(d, separators=(",", ":")))
    except (FileNotFoundError, ConnectionRefusedError) as e:
        cik(CIKIS_EKRAN_YOK, {"tamam": False, "hata": f"ekran servisi çalışmıyor ({SOKET})"},
            f"SENSEI ekran servisi çalışmıyor ({SOKET}: {e}). Başlat: sudo systemctl start sensei-ekran")
    except OSError as e:
        cik(CIKIS_HATA, {"tamam": False, "hata": str(e)}, f"sensei-kip: {e}")
    try:
        c = json.loads(cevap)
    except ValueError:
        c = {"hata": cevap[:200]}
    if not c.get("tamam"):
        hata = str(c.get("hata") or "ekran reddetti")
        cik(CIKIS_KULLANIM if c.get("kod") == "dogrulama" else CIKIS_HATA, {"tamam": False, "hata": hata},
            f"sensei-kip: {hata}")
    veri = {k: v for k, v in c.items() if k != "tamam"}
    if a.islem == "nobet":
        nb = c.get("nobet") or {}
        cik(CIKIS_TAMAM, dict(veri, tamam=True), f"Nöbet: {nb.get('gorunen') or 'ibare yok'} (bildirilen {nb.get('durum')}).")
    if c.get("sessiz"):
        insan = "Sessiz kip açık" + (f": {time.strftime('%H:%M', time.localtime(c['bitis']))}'e kadar"
                                     if c.get("bitis") else " (süresiz)") + "."
    else:
        insan = "Normal kip (sessiz kip kapalı)."
    cik(CIKIS_TAMAM, dict(veri, tamam=True), insan)


if __name__ == "__main__":
    main()
