# -*- coding: utf-8 -*-
"""SENSEI köprüsü: Maestro'nun (Pi) SENSEI'deki dar komutları kartsız çağıran sarmalayıcılarının ortak kodu.

Kullananlar: /usr/local/bin/maestro-sensei-zaman, maestro-sensei-duyur, maestro-sensei-kip (sunucu/pi/bin). Kalıp
maestro-sensei-soyle ile aynıdır (o betik kendi kopyasını taşır; bu modüle bağlı değildir):

  * Komut YALNIZ SENSEI ajanına gider: adı tam "SENSEI" olan tek etkin ajan ya da MAESTRO_SENSEI_AJAN=aj_… ile verilen.
    Başka ajan, merkez (--merkez), veri klasörü (--veri) ya da kabuk seçilemez.
  * Uzak komutun her parçası ya sabit bir sözcük, ya doğrulanmış bir sayı / küme üyesidir, ya da serbest metindir. Serbest
    metin SENSEI'nin kabuğuna HİÇ ham hâliyle girmez: base64'e çevrilir, tek tırnak içinde gider, orada `base64 -d` ile
    açılıp tek argüman olur (`"$(printf %s 'QUJD' | base64 -d)"`). Tırnak, $, ters tırnak, ; ve benzeri her karakter
    olduğu gibi kalır, hiçbiri yorumlanmaz. Seçenek değeri olan metin `--secenek="$(…)"` biçiminde gider (argparse tire ile
    başlayan değeri de değer sayar); konumsal metin `--`'dan sonra gelir.
  * maestro-ajan çıkış kodu olduğu gibi geçer (uzak komutunki; 72 ajan yok/belirsiz, 74 çevrimdışı, 76 zaman aşımı).
    Uzakta komut yoksa (sh: 127) anlaşılır bir ileti yazılır ve 127 döner.

Sınamalar: sunucu/pi/lib/test_sensei_kopru.py (gerçek `sh -c` ile kabuk enjeksiyonu dahil).
"""
import base64
import json
import os
import re
import subprocess
import sys
import unicodedata

AJAN_RE = re.compile(r"aj_[0-9a-f]{12}")
CIKIS_KULLANIM, CIKIS_AJAN_YOK, CIKIS_BEKLENMEDIK, CIKIS_KOMUT_YOK = 2, 72, 70, 127
_YASAK_KATEGORI = ("Cc", "Cf", "Zl", "Zp", "Cs", "Co", "Cn")   # denetim, biçim/yön (U+202E dahil), satır/paragraf ayırıcı
_B64_RE = re.compile(r"[A-Za-z0-9+/=]+")


class Hata(Exception):
    def __init__(self, kod, ileti):
        super().__init__(ileti)
        self.kod = kod


def maestro_ajan():
    """maestro-ajan ikilisi (sınamada MAESTRO_AJAN_KOMUT ile sahte ajan verilir)."""
    return os.environ.get("MAESTRO_AJAN_KOMUT", "maestro-ajan")


def metin_denetle(metin, en_cok, ad="metin", bos_olur=False):
    """Serbest metni denetler: NFC, denetim/biçim/yön/ayırıcı karakteri YOK (reddedilir, kırpılmaz), kırpılmış uzunluk
    en çok `en_cok`. Geçerliyse kırpılmış hâlini döner, değilse Hata(2)."""
    if not isinstance(metin, str):
        raise Hata(CIKIS_KULLANIM, "%s yok" % ad)
    m = unicodedata.normalize("NFC", metin)
    for c in m:
        if unicodedata.category(c) in _YASAK_KATEGORI:
            raise Hata(CIKIS_KULLANIM, "%s: satır sonu ya da denetim karakteri var (U+%04X)" % (ad, ord(c)))
    m = m.strip()
    if not m and not bos_olur:
        raise Hata(CIKIS_KULLANIM, "%s boş" % ad)
    if len(m) > en_cok:
        raise Hata(CIKIS_KULLANIM, "%s en çok %d karakter olabilir (%d)" % (ad, en_cok, len(m)))
    return m


def b64_arg(metin):
    """Serbest metnin uzak kabuktaki tek argüman hâli: "$(printf %s 'B64' | base64 -d)". Tırnağın içinde yalnız base64
    alfabesi bulunur."""
    b64 = base64.b64encode(str(metin).encode("utf-8")).decode("ascii")
    if not _B64_RE.fullmatch(b64):                 # boş metin buraya gelmez (denetimler reddeder); yine de güvence
        raise Hata(CIKIS_KULLANIM, "boş metin gönderilemez")
    return "\"$(printf %s '" + b64 + "' | base64 -d)\""


def secenek(ad, metin):
    """Serbest metinli seçenek: --ad="$(…)" (değer tireyle başlasa da seçenek değeri sayılır)."""
    if not re.fullmatch(r"--[a-z][a-z_-]{0,30}", ad):
        raise Hata(CIKIS_KULLANIM, "geçersiz seçenek adı")
    return ad + "=" + b64_arg(metin)


def tam_sayi(deger, ad, alt, ust):
    """Tam sayı (ondalık nokta/virgüllü yazım kabul edilmez); [alt, ust] içinde olmalı. Metin olarak döner."""
    s = str(deger).strip()
    if not re.fullmatch(r"[0-9]{1,6}", s):
        raise Hata(CIKIS_KULLANIM, "%s tam sayı olmalı" % ad)
    n = int(s)
    if not alt <= n <= ust:
        raise Hata(CIKIS_KULLANIM, "%s %d ile %d arasında olmalı" % (ad, alt, ust))
    return str(n)


def zaman_asimi(taban=30, ek=0):
    return int(min(300, max(30, taban + ek)))


def sensei_ajani(liste, ayar=""):
    """Ajan listesinden SENSEI'nin kimliği: ayar (aj_…) verilmişse o (listede etkin olmalı), yoksa adı tam "SENSEI" olan
    tek etkin ajan. Yoksa ya da birden çoksa Hata(72)."""
    etkin = [a for a in liste if isinstance(a, dict) and a.get("durum") != "iptal" and AJAN_RE.fullmatch(str(a.get("id") or ""))]
    if AJAN_RE.fullmatch(str(ayar or "")):
        adaylar = [a for a in etkin if a["id"] == ayar]
    else:
        adaylar = [a for a in etkin if str(a.get("ad") or "").strip().casefold() == "sensei"]
    if len(adaylar) != 1:
        raise Hata(CIKIS_AJAN_YOK, "SENSEI ajanı %s" % ("bulunamadı" if not adaylar else "belirsiz (%d aday)" % len(adaylar)))
    return adaylar[0]["id"]


def ajan_listesi(calistir=subprocess.run):
    r = calistir([maestro_ajan(), "liste", "--json"], capture_output=True, timeout=30)
    if r.returncode:
        raise Hata(r.returncode, "ajan listesi alınamadı: " + (r.stderr or b"").decode("utf-8", "replace").strip()[:200])
    j = json.loads((r.stdout or b"[]").decode("utf-8", "replace") or "[]")
    return j if isinstance(j, list) else []


def _metin(b):
    if isinstance(b, bytes):
        return b.decode("utf-8", "replace")
    return b or ""


CIKIS_CEVRIMDISI, CIKIS_ZAMAN_ASIMI = 74, 76
YENIDEN_KODLAR = (CIKIS_CEVRIMDISI, CIKIS_ZAMAN_ASIMI)
YENIDEN_BEKLE_SN = 3


def uzakta(komut, sure, uzak_ad, calistir=subprocess.run, cikis=None, hata_cikis=None, dene=1, uyu=None):
    """Komutu SENSEI'de `sh -c` ile çalıştırır; stdout/stderr olduğu gibi yazılır, çıkış kodu döner. Uzakta `uzak_ad` yoksa
    (127) anlaşılır ileti ve 127.

    dene > 1 (yalnız yinelenmesi zararsız komutlar; 2026-12-11): 74 (çevrimdışı) ya da 76 (zaman aşımı) dönerse
    YENIDEN_BEKLE_SN sonra yeniden dener. Gerekçe: SENSEI Wi-Fi'de; bağlantı yarı açık kaldığında (merkez "nabız yanıtsız"
    diyene dek ~1 dk) görev ulaşmaz, ajan yeniden bağlanınca ikinci deneme hemen geçer."""
    import time
    cikis = cikis or sys.stdout
    hata_cikis = hata_cikis or sys.stderr
    uyu = uyu or time.sleep
    dene = max(1, int(dene))
    for no in range(1, dene + 1):
        ajan = sensei_ajani(ajan_listesi(calistir), os.environ.get("MAESTRO_SENSEI_AJAN", ""))
        r = calistir([maestro_ajan(), "calistir", "--ajan", ajan, "--kabuk", "sh", "--zaman-asimi", str(int(sure)), "--", komut],
                     capture_output=True, timeout=int(sure) + 30)
        if r.returncode in YENIDEN_KODLAR and no < dene:
            print("SENSEI yanıt vermedi (çıkış %d); %d sn sonra yeniden deneniyor (%d/%d)"
                  % (r.returncode, YENIDEN_BEKLE_SN, no + 1, dene), file=hata_cikis)
            uyu(YENIDEN_BEKLE_SN)
            continue
        break
    out, err = _metin(r.stdout), _metin(r.stderr)
    if out:
        cikis.write(out if out.endswith("\n") else out + "\n")
    if r.returncode == CIKIS_KOMUT_YOK and (not err.strip() or "not found" in err or "bulunamad" in err):
        print("SENSEI'de %s yok (cihaz tarafı kurulmamış)" % uzak_ad, file=hata_cikis)
        return CIKIS_KOMUT_YOK
    if err:
        hata_cikis.write(err if err.endswith("\n") else err + "\n")
    return r.returncode


def ana_calistir(prog, uzak_ad, komut_kur, argv, ayristirici, calistir=subprocess.run, cikis=None, hata_cikis=None):
    """Sarmalayıcıların ortak gövdesi: ayrıştır → uzak komutu kur (Hata(2) ise hiçbir şey çalışmaz) → --kuru ise yaz → SENSEI.
    `komut_kur(a)` → (uzak komut, zaman aşımı sn)."""
    cikis = cikis or sys.stdout
    hata_cikis = hata_cikis or sys.stderr
    try:
        a = ayristirici.parse_args(argv)
    except SystemExit as e:
        return CIKIS_KULLANIM if e.code else 0
    try:
        komut, sure = komut_kur(a)
        dene = int(getattr(a, "dene", None) or 1)
        if getattr(a, "kuru", False):
            print("ajan: SENSEI (kuru; liste okunmadı)\nzaman aşımı: %d sn%s\nkomut: %s"
                  % (sure, " × %d deneme" % dene if dene > 1 else "", komut), file=cikis)
            return 0
        return uzakta(komut, sure, uzak_ad, calistir=calistir, cikis=cikis, hata_cikis=hata_cikis, dene=dene)
    except Hata as h:
        print("%s: %s" % (prog, h), file=hata_cikis)
        return h.kod
    except (OSError, ValueError, subprocess.SubprocessError) as h:
        print("%s: %s" % (prog, h), file=hata_cikis)
        return CIKIS_BEKLENMEDIK
