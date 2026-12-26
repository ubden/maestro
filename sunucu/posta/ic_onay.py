#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Maestro posta İÇ ONAY YARDIMCISI: onaylar ve gönderir.

PATH'te değildir (/usr/local/lib/maestro/posta/), `maestro-mail` komut satırında karşılığı yoktur. Yalnız iki
çağıranı vardır ve ikisi de kararı kendisi doğrular:
  - panel.py: sahibin konsoldaki tıklaması (Cloudflare Access belirteci ve sahip e-postası doğrulanmış istek) ve
    önizleme yayını (yerel uçtan yalnız taslak kimliği gelir; önizleme burada Graph'tan hesaplanır),
  - slack.py: sahibin (SLACK_SAHIP) kendi DM'indeki Slack düğmesi (mesajın yeri burada kayıtla karşılaştırılır).
Graph ve Slack botu kimlik bilgileri çağıranın `ayar.sir_komutu(("posta", "slack"), …)` sarmalamasıyla yalnız bu sürece verilir.

  ic_onay.py yayinla <tid> [--slack-yok] [--sahip U...] [--not "..."]
  ic_onay.py gonder  <tid> <ozet> <kim> [--slack-kanal C.. --slack-ts 123.456]
  ic_onay.py vazgec  <tid> <kim> [--slack-kanal C.. --slack-ts 123.456]

`ozet`: sahibine GÖSTERİLEN önizlemenin özeti (düğmeyle/istekle gelir); `posta.onayla` onu Graph'tan yeniden
hesaplanan özetle karşılaştırır, uyuşmazsa hiçbir şey gönderilmez. `kim`: konsol:<e-posta> | slack:<kullanıcı> |
masa:<ajan kimliği>:<ses|el> (Aşama 7.4, sahibin 2026-11-30 kararı: panel masadan gelen onayı kendi kuralından geçirip
bu yardımcıyı aynı yoldan çağırır; kim kayda ve günlüğe onaylayan olarak yazılır).
Çıktı: tek satır "@@POSTA@@" + JSON. Konu, gövde ve gizli değerler stderr'e ya da günlüğe yazılmaz.
Aynı taslakta aynı anda tek işlem: kilit dosyası (Linux'ta flock); ikinci tıklama `mesgul` döner, gönderilmiş
taslağa gelen tıklama yeniden göndermez (kitaplığın durum makinesi).
"""
from __future__ import annotations

import argparse
import contextlib
import json
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import posta  # noqa: E402
import slack_onizleme  # noqa: E402
import slack_posta  # noqa: E402
from onizleme_html import onizleme_html  # noqa: E402

ISARET = "@@POSTA@@"
HTML_SINIRI = 1_500_000
_OZET_RE = re.compile(r"^[0-9a-f]{64}$")
_KIM_RE = re.compile(r"^(?:(?:konsol|slack):[A-Za-z0-9@._+-]{1,120}|masa:aj_[0-9a-f]{12}:(?:ses|el))$")
GOVDE_KISA = 400                 # önizlemeyle panele giden gövde parçası (düz metin; masa kartı gösterir)
ARAYUZ = {"gonderildi": "gonderildi", "silindi": "vazgecildi", "belirsiz": "belirsiz"}
_SAAT = {"islev": lambda: time.strftime("%H:%M")}


class Mesgul(Exception):
    pass


def _saat():
    return _SAAT["islev"]()


def _kitle(fd):
    if os.name == "nt":
        import msvcrt
        os.lseek(fd, 0, 0)
        msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
    else:
        import fcntl
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)


def _birak(fd):
    try:
        if os.name == "nt":
            import msvcrt
            os.lseek(fd, 0, 0)
            msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.flock(fd, fcntl.LOCK_UN)
    except OSError:
        pass


@contextlib.contextmanager
def kilit(tid, bekle=0.0):
    """Taslak başına tek işlem. Süreç ölürse çekirdek kilidi bırakır (bayat kilit kalmaz)."""
    posta._kayit_yolu(tid)                       # tid doğrulaması
    d = posta._veri_dizini() / "kilitler"
    d.mkdir(mode=0o700, exist_ok=True)
    fd = os.open(str(d / f"{tid}.kilit"), os.O_RDWR | os.O_CREAT, 0o600)
    try:
        son = time.monotonic() + bekle
        while True:
            try:
                _kitle(fd)
                break
            except OSError:
                if time.monotonic() >= son:
                    raise Mesgul() from None
                time.sleep(0.2)
        try:
            yield
        finally:
            _birak(fd)
    finally:
        os.close(fd)


def _hata(kod, mesaj, durum="hata", **ek):
    return dict({"tamam": False, "durum": durum, "hata": {"kod": kod, "mesaj": mesaj}}, **ek)


def _mesgul():
    return _hata("mesgul", "Bu taslak için başka bir işlem sürüyor; bitmesini bekleyin.", durum="mesgul")


def _ozet_bilgi(k):
    """Kayıttan (Graph'a gitmeden) Slack durum mesajı için asgari bilgi: konu, adresler, ek sayısı."""
    return {"tid": k.get("tid"), "ozet": k.get("ozet"), "kutu": k.get("kutu"), "gonderen": k.get("kutu"),
            "kime": k.get("kime") or [], "bilgi": k.get("bilgi") or [], "konu": k.get("konu") or "",
            "ek_sayisi": k.get("ek_sayisi") or 0}


def _slack_durum(k, durum, not_=None):
    """Kayıttaki Slack mesajını durumla günceller; Slack yoksa ya da hata verirse işlemi bozmaz."""
    if not (k.get("slack") and os.environ.get("SLACK_BOT_TOKEN")):
        return {"durum": "kapali"}
    try:
        return slack_posta.guncelle(k, slack_onizleme.slack_mesaji(_ozet_bilgi(k), durum, not_))
    except slack_posta.SlackHatasi as h:
        return {"durum": "hata", "hata": h.kod}


def _govde_kisa(metin):
    s = " ".join(str(metin or "").split())
    return s if len(s) <= GOVDE_KISA else s[:GOVDE_KISA - 1].rstrip() + "…"


def _disari(o, html):
    return {"tid": o["tid"], "ozet": o["ozet"], "durum": o["durum"], "konu": o.get("konu") or "",
            "gonderen": (o.get("gonderen") or {}).get("metin", ""), "kutu": o.get("kutu") or "",
            "govde_kisa": _govde_kisa(o.get("govde_metin")), "kime": o.get("kime") or [],
            "bilgi": o.get("bilgi") or [], "gizli": o.get("gizli") or [],
            "ekler": [{"ad": e["ad"], "boyut": e["boyut"], "satir_ici": e.get("satir_ici", False)} for e in o.get("ekler") or []],
            "uyarilar": o.get("uyarilar") or [], "yanit_mi": bool(o.get("yanit_mi")),
            "alinti_var": bool(o.get("alinti_var")), "html": html}


def _yayinla(tid, slack=True, not_=None, sahip=None):
    """Önizlemeyi Graph'tan yeniden çeker, güvenli HTML'ini kurar, isteniyorsa Slack DM'ini gönderir/günceller.
    Gösterilen içerik ve düğmelerdeki özet aynı `posta.onizleme()` çağrısından gelir."""
    o = posta.onizleme(tid)
    html = onizleme_html(o)
    if len(html.encode("utf-8")) > HTML_SINIRI:
        html = onizleme_html(dict(o, govde_html=None, uyarilar=list(o.get("uyarilar") or []) + [
            "Gövde önizleme için çok uzun: yalnız yeni yazılan bölüm gösteriliyor. Gönderilecek olan Graph'taki tam "
            "gövdedir (özet onu kapsar)."]))
    s = {"durum": "kapali"}
    if slack and os.environ.get("SLACK_BOT_TOKEN"):
        try:
            s = slack_posta.yayinla(o, not_=not_, sahip=sahip)
        except slack_posta.SlackHatasi as h:
            s = {"durum": "hata", "hata": h.kod}
        except posta.PostaHatasi as h:
            s = {"durum": "hata", "hata": h.kod}
    elif slack:
        s = {"durum": "hata", "hata": "belirtec_yok"}
    return {"tamam": True, "durum": "bekliyor", "not": not_ or "", "onizleme": _disari(o, html), "slack": s}


def _mesaj_denetle(k, a):
    """Slack'ten gelen tıklama yalnız bu taslak için yayınlanan mesajdan gelmişse kabul edilir."""
    if a.slack_kanal is None and a.slack_ts is None:
        return None
    s = k.get("slack") or {}
    if not s or s.get("kanal") != a.slack_kanal or s.get("ts") != a.slack_ts:
        return _hata("baska_mesaj", "Bu düğme bu taslağın yayınlanan önizlemesine ait değil; işlem yapılmadı.",
                     durum=ARAYUZ.get(k.get("durum"), "bekliyor"))
    return None


def _bitmis(k):
    d = k.get("durum")
    if d == "gonderildi":
        return {"tamam": True, "durum": "gonderildi", "tekrar": True, "not": "Zaten gönderildi"}
    if d == "silindi":
        return _hata("silindi", "Taslaktan vazgeçilmiş (silinmiş); gönderilemez.", durum="vazgecildi", tekrar=True)
    if d == "belirsiz":
        return _hata("belirsiz", "Önceki gönderimin sonucu belirsiz; Gönderilenler'i denetleyip önizlemeyi yeniden "
                                 "yayınlatın.", durum="belirsiz", tekrar=True)
    return None


def k_yayinla(a):
    try:
        with kilit(a.tid, bekle=60):
            return _yayinla(a.tid, slack=not a.slack_yok, not_=a.not_, sahip=a.sahip)
    except Mesgul:
        return _mesgul()


def k_gonder(a):
    if not _OZET_RE.match(a.ozet or ""):
        return _hata("gecersiz_ozet", "Özet 64 haneli onaltılık olmalı.")
    if not _KIM_RE.match(a.kim or ""):
        return _hata("gecersiz_kim", "Onaylayan tanımı geçersiz.")
    try:
        with kilit(a.tid):
            k = posta.kayit(a.tid)
            red = _mesaj_denetle(k, a) or _bitmis(k)
            if red:
                return red
            _slack_durum(k, "gonderiliyor")
            try:
                posta.onayla(a.tid, a.ozet, a.kim)
                k = posta.gonder(a.tid)
            except posta.PostaHatasi as h:
                return _gonderim_hatasi(a, h)
            saat = _saat()
            return {"tamam": True, "durum": "gonderildi", "not": "Gönderildi · " + saat,
                    "slack": _slack_durum(k, "gonderildi", saat)}
    except Mesgul:
        return _mesgul()


def _gonderim_hatasi(a, h):
    saat = _saat()
    k = posta.kayit(a.tid)
    if h.kod == "ozet_uyusmuyor":
        # Gösterilenle Graph'taki taslak farklı: GÖNDERİLMEDİ. Yeni hâli yayınlanır (aynı Slack mesajı, yeni özet).
        try:
            r = _yayinla(a.tid, not_="Taslak değişti · %s; yeni hâli bu" % saat, sahip=a.sahip)
            return {**r, "tamam": False, "durum": "degisti", "not": "Taslak değişti, yeni önizlemeye bakın",
                    "hata": {"kod": "ozet_uyusmuyor", "mesaj": "Taslak değişti, yeni önizlemeye bakın."}}
        except posta.PostaHatasi:
            return _hata("ozet_uyusmuyor", "Taslak değişti, yeni önizlemeye bakın.", durum="degisti",
                         slack=_slack_durum(k, "degisti", saat))
    if h.kod == "gonderim_belirsiz":
        return _hata(h.kod, h.mesaj, durum="belirsiz", slack=_slack_durum(k, "belirsiz", saat + " · Gönderilenler'i denetleyin"))
    if h.kod == "durum_uygun_degil" and k.get("durum") in ARAYUZ:
        return dict(_bitmis(k) or {}, slack=_slack_durum(k, ARAYUZ[k["durum"]], saat))
    return _hata(h.kod, h.mesaj, slack=_slack_durum(k, "hata", saat + " · yeniden yayınlatın"))


def k_vazgec(a):
    if not _KIM_RE.match(a.kim or ""):
        return _hata("gecersiz_kim", "Vazgeçen tanımı geçersiz.")
    try:
        with kilit(a.tid):
            k = posta.kayit(a.tid)
            red = _mesaj_denetle(k, a)
            if red:
                return red
            if k.get("durum") == "silindi":
                return {"tamam": True, "durum": "vazgecildi", "tekrar": True, "not": "Zaten vazgeçildi"}
            if k.get("durum") == "gonderildi":
                return _hata("gonderildi", "İleti zaten gönderildi; vazgeçilemez.", durum="gonderildi", tekrar=True)
            if k.get("durum") == "belirsiz":
                return _bitmis(k)
            _slack_durum(k, "isleniyor")
            k = posta.taslak_sil(a.tid, kim=a.kim)
            saat = _saat()
            return {"tamam": True, "durum": "vazgecildi", "not": "Vazgeçildi · " + saat,
                    "slack": _slack_durum(k, "vazgecildi", saat)}
    except Mesgul:
        return _mesgul()


def ayristirici():
    p = argparse.ArgumentParser(prog="ic_onay.py", description="Maestro posta iç onay yardımcısı (yalnız panel ve slack çağırır).")
    alt = p.add_subparsers(dest="komut", required=True)
    ortak = argparse.ArgumentParser(add_help=False)
    ortak.add_argument("--sahip", default=None, help="Slack DM alıcısı (kullanıcı kimliği; verilmezse MAESTRO_SLACK_SAHIP / SLACK_SAHIP ayarı)")
    tik = argparse.ArgumentParser(add_help=False)
    tik.add_argument("--slack-kanal", dest="slack_kanal", default=None, help="tıklanan mesajın kanalı (yalnız slack.py)")
    tik.add_argument("--slack-ts", dest="slack_ts", default=None, help="tıklanan mesajın ts'i (yalnız slack.py)")
    s = alt.add_parser("yayinla", parents=[ortak])
    s.add_argument("tid")
    s.add_argument("--slack-yok", action="store_true", dest="slack_yok")
    s.add_argument("--not", dest="not_", default=None)
    s.set_defaults(isle=k_yayinla)
    s = alt.add_parser("gonder", parents=[ortak, tik])
    s.add_argument("tid")
    s.add_argument("ozet")
    s.add_argument("kim")
    s.set_defaults(isle=k_gonder)
    s = alt.add_parser("vazgec", parents=[ortak, tik])
    s.add_argument("tid")
    s.add_argument("kim")
    s.set_defaults(isle=k_vazgec)
    return p


def main(argv=None):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass
    a = ayristirici().parse_args(argv)
    try:
        sonuc = a.isle(a)
    except posta.PostaHatasi as h:
        sonuc = _hata(h.kod, h.mesaj)
        try:
            sonuc["durum"] = ARAYUZ.get(posta.kayit(a.tid).get("durum"), "hata")
        except posta.PostaHatasi:
            pass
    except Exception as h:  # beklenmeyen: ayrıntı (içerik taşıyabilir) yazılmaz, yalnız türü
        sonuc = _hata("beklenmeyen", "İç yardımcı beklenmeyen hata verdi (%s)." % type(h).__name__)
    sonuc.setdefault("tid", a.tid)
    print(ISARET + json.dumps(sonuc, ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
