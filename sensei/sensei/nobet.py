"""Evin nöbet kipi SENSEI'de (0.6.1; saf mantık, Pillow'suz): gözler nöbete geçer, "ev nöbet kipinde" ibaresi çıkar;
arayüz olağan kullanıma açık kalır.

Doğruluk kaynağı Maestro panelidir (televizyonun nöbet kipi: Maestro deposu sunucu/pi/panel/tv_nobet.py, tv_asama2.py).
Panel durum değişince (aç, duraklat, sürdür, kapat, hareket) ve açıkken dakikada bir `maestro-sensei-kip nobet …` köprüsüyle
SÜRELİ (ttl) durum yollar; SENSEI'de `sensei-kip nobet <durum> …` ekrana `kip {"islem": "nobet", …}` komutunu iletir.

  durum   acik | duraklatildi | kapali
  bas     nöbetin başladığı an (epoch)          olay   nöbette kaydedilen hareket sayısı
  son     son hareketin anı (epoch; artınca SENSEI kısa tepki verir: gözler irkilir, çerçeve kırmızı yanar)
  neden   duraklatma nedeni (panelin kısa metni)  ttl    bu kadar sn içinde yenilenmezse bilgi bayatlar

Bayatlama: ttl dolunca açık/duraklatılmış bilgi "nöbet durumu bilinmiyor"a düşer (yanlışlıkla "nöbette" kalınmaz);
kapalı bilgi bayatlayınca ibare hiç gösterilmez. Durum /run/sensei/nobet.json'da tutulur: ekran servisi yeniden başlasa da
(bitiş anıyla birlikte) geri gelir; cihaz yeniden açılınca dosya yoktur, panelin bir sonraki yenilemesine dek ibare yoktur.
"""

import json
import os
import re
import time

DURUMLAR = ("acik", "duraklatildi", "kapali")
TTL_VARSAYILAN = 180.0
TTL_ALT, TTL_UST = 10.0, 6 * 3600.0
NEDEN_EN_COK = 60
HAREKET_SN = 8.0             # hareket tepkisi (perde) süresi

_BIRLER = {"1": "'den", "2": "'den", "3": "'ten", "4": "'ten", "5": "'ten", "6": "'dan", "7": "'den", "8": "'den", "9": "'dan"}
_ONLAR = {"0": "'dan", "1": "'dan", "2": "'den", "3": "'dan", "4": "'tan", "5": "'den"}


def saat(an):
    return time.strftime("%H:%M", time.localtime(an))


def saat_eki(saat_metni):
    """Maestro tv_nobet.saat_eki ile aynı: "21:04'ten", "22:33'ten", "21:20'den", "10:30'dan", "21:00'den"."""
    m = re.fullmatch(r"(\d\d):(\d\d)", str(saat_metni or ""))
    if not m:
        return "'den"
    p = m.group(1) if m.group(2) == "00" else m.group(2)
    return _BIRLER[p[1]] if p[1] != "0" else _ONLAR[p[0]]


def _an(v, ad):
    if v is None:
        return None
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not 1e9 < float(v) < 1e10:
        raise ValueError(f"{ad} epoch saniye olmalı")
    return float(v)


def dogrula(durum, bas=None, olay=None, son=None, neden=None, ttl=None):
    """Girdi → alanlar sözlüğü; geçersizse ValueError (ekran ve komut satırı aynı kuralı kullanır)."""
    if durum not in DURUMLAR:
        raise ValueError("nöbet durumu acik, duraklatildi ya da kapali olmalı")
    if olay is not None and (isinstance(olay, bool) or not isinstance(olay, int) or not 0 <= olay < 100000):
        raise ValueError("olay 0 ya da pozitif tam sayı olmalı")
    if ttl is None:
        ttl = TTL_VARSAYILAN
    if isinstance(ttl, bool) or not isinstance(ttl, (int, float)) or not TTL_ALT <= float(ttl) <= TTL_UST:
        raise ValueError(f"ttl {TTL_ALT:.0f}..{TTL_UST:.0f} sn olmalı")
    n = " ".join(str(neden or "").split())[:NEDEN_EN_COK]
    if any(not c.isprintable() for c in n):
        raise ValueError("neden yazdırılamaz karakter içeriyor")
    return {"durum": durum, "bas": _an(bas, "bas"), "olay": int(olay or 0), "son": _an(son, "son"), "neden": n,
            "ttl": float(ttl)}


class NobetDurumu:
    """Panelin son bildirdiği nöbet durumu ve bayatlama. Zaman epoch (duvar saati): servis yeniden başlasa da geçerli."""

    def __init__(self, yol=None):
        self.yol = yol
        self.alanlar = None             # dogrula çıktısı
        self.bitis = 0.0                # bu ana dek geçerli (epoch)
        self.alindi = 0.0               # son yenileme (epoch)

    def uygula(self, a, simdi=None):
        """Yeni bildirim. Döner: (görünen durum değişti mi, yeni hareket var mı)."""
        simdi = time.time() if simdi is None else simdi
        once_gor = self.gorunen(simdi)
        once_son = (self.alanlar or {}).get("son")
        self.alanlar, self.alindi, self.bitis = dict(a), simdi, simdi + a["ttl"]
        self.kaydet()
        hareket = (a["durum"] != "kapali" and a.get("son") is not None and (once_son is None or a["son"] > once_son)
                   and simdi - a["son"] < 120)
        return self.gorunen(simdi) != once_gor, hareket

    def gorunen(self, simdi=None):
        """"acik" | "duraklatildi" | "bilinmiyor" | None (ibare yok)."""
        if self.alanlar is None:
            return None
        simdi = time.time() if simdi is None else simdi
        d = self.alanlar["durum"]
        if simdi > self.bitis:
            return None if d == "kapali" else "bilinmiyor"
        return None if d == "kapali" else d

    def ibare(self, simdi=None):
        """Her sayfanın altındaki ibare: (sol metin, sağ metin, renk adı) ya da None. Renk: "kirmizi" | "kehribar" | "soluk"."""
        simdi = time.time() if simdi is None else simdi
        g = self.gorunen(simdi)
        if g is None:
            return None
        a = self.alanlar
        if g == "bilinmiyor":
            return ("NÖBET DURUMU BİLİNMİYOR", "son bilgi " + saat(self.alindi), "soluk")
        parca = []
        if a.get("bas"):
            s = saat(a["bas"])
            parca.append(s + saat_eki(s) + " beri")
        if a.get("son"):
            parca.append("hareket " + saat(a["son"]))
        sag = " · ".join(parca)
        if g == "duraklatildi":
            return ("NÖBET DURAKLATILDI", a.get("neden") or sag, "kehribar")
        return ("EV NÖBET KİPİNDE", sag, "kirmizi")

    def nobette(self, simdi=None):
        """Gözler "nöbette" mi (yalnız açıkken; duraklatıldı ya da bilinmiyorken hayır)."""
        return self.gorunen(simdi) == "acik"

    def ozet(self, simdi=None):
        simdi = time.time() if simdi is None else simdi
        if self.alanlar is None:
            return {"durum": None, "gorunen": None}
        a = self.alanlar
        return {"durum": a["durum"], "gorunen": self.gorunen(simdi), "bas": a.get("bas"), "olay": a.get("olay"),
                "son": a.get("son"), "neden": a.get("neden"), "kalan_sn": round(self.bitis - simdi, 1),
                "alindi": round(self.alindi, 1)}

    # ------------------------------------------------------------ kalıcılık (/run/sensei/nobet.json)
    def kaydet(self):
        if not self.yol or self.alanlar is None:
            return
        try:
            gecici = self.yol + ".gecici"
            fd = os.open(gecici, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump({"alanlar": self.alanlar, "bitis": self.bitis, "alindi": self.alindi}, f, ensure_ascii=False)
            os.replace(gecici, self.yol)
        except OSError:
            pass

    def yukle(self):
        """Dosyadan (servis yeniden başladı). Bozuksa yok sayılır. Döner: yüklendiyse True."""
        if not self.yol:
            return False
        try:
            with open(self.yol, encoding="utf-8") as f:
                v = json.load(f)
            a = v["alanlar"]
            self.alanlar = dogrula(a["durum"], a.get("bas"), a.get("olay"), a.get("son"), a.get("neden"), a.get("ttl"))
            self.bitis, self.alindi = float(v["bitis"]), float(v["alindi"])
            return True
        except (OSError, ValueError, KeyError, TypeError):
            self.alanlar = None
            return False
