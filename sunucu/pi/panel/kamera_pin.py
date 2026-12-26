# -*- coding: utf-8 -*-
"""Canlı kamera PIN'i (2026-12-06): dışarıdan canlı izleme için panel girişinin (Cloudflare Access) ÜSTÜNE ek koruma.

PIN cihazda yalnız tuzlu özet olarak durur: /etc/maestro/kamera-pin (root:<panel kullanıcısı> 0640; tek satır, SENSEI ayarlar PIN'iyle aynı
biçim): pbkdf2_sha256$<tur>$<tuz base64>$<özet base64>. PIN'in kendisi gizli değer kasasındadır; koda, depoya, ops.env'e, günlüğe ve cihaza yazılmaz. Dosya yoksa PIN istenmez (eski davranış);
dosya VARSA ama bozuksa canlı izleme KAPALI kalır (güvenli varsayılan).

Akış: sahibin doğrulanmış konsolu PIN'i POST /api/tv/kamera/pin ile yollar; doğruysa kısa ömürlü rastgele belirteç döner
(BELIRTEC_SN, kullandıkça uzar, en çok MUTLAK_SN); canlı kareler yalnız bu belirteçle (X-Kamera-Belirtec) çekilir. Belirteç
bellektedir (panel yeniden başlayınca geçersiz), yalnız bu uç için geçerlidir.

Yanlış denemeler: KILIT_ESIK (5) ardışık yanlışta KILIT_SN (15 dk) kilit; doğru PIN sayacı sıfırlar. Sayaç ve kilit bellekte,
tek sahip olduğu için genel (istemci adresine bağlı değil: tünel arkasında adres güvenilir değildir). Karşılaştırma sabit zamanlı.
"""
import base64
import hashlib
import hmac
import os
import secrets
import time

PIN_YOLU = "/etc/maestro/kamera-pin"
ONEK = "pbkdf2_sha256"
TUR = 250_000
EN_AZ_TUR = 200_000
UZUNLUK = (4, 8)
KILIT_ESIK = 5
KILIT_SN = 15 * 60.0
BELIRTEC_SN = 10 * 60.0
MUTLAK_SN = 60 * 60.0


def _b64(b):
    return base64.b64encode(b).decode("ascii")


def gecerli_mi(pin):
    return isinstance(pin, str) and pin.isascii() and pin.isdigit() and UZUNLUK[0] <= len(pin) <= UZUNLUK[1]


def ozet_satiri(pin, tur=None, tuz=None):
    """PIN → dosya satırı (kurulumda bu bilgisayarda üretilir). Geçersiz PIN'de ValueError (PIN iletide yer almaz)."""
    tur = TUR if tur is None else tur
    if not gecerli_mi(pin):
        raise ValueError("PIN %d-%d haneli rakam olmalı" % UZUNLUK)
    tuz = tuz if tuz is not None else secrets.token_bytes(16)
    return "%s$%d$%s$%s" % (ONEK, int(tur), _b64(tuz), _b64(hashlib.pbkdf2_hmac("sha256", pin.encode("ascii"), tuz, int(tur))))


def satir_coz(satir):
    parca = (satir or "").strip().split("$")
    if len(parca) != 4 or parca[0] != ONEK or not parca[1].isdigit():
        raise ValueError("PIN dosyası biçimi tanınmadı")
    tur = int(parca[1])
    if tur < EN_AZ_TUR:
        raise ValueError("PIN özeti zayıf")
    try:
        tuz, ozet = base64.b64decode(parca[2], validate=True), base64.b64decode(parca[3], validate=True)
    except ValueError:
        raise ValueError("PIN dosyası bozuk") from None
    if len(tuz) < 8 or len(ozet) != 32:
        raise ValueError("PIN dosyası boyları tutmuyor")
    return tur, tuz, ozet


def dogrula(pin, satir):
    tur, tuz, ozet = satir_coz(satir)
    if not gecerli_mi(pin):
        return False
    return hmac.compare_digest(hashlib.pbkdf2_hmac("sha256", pin.encode("ascii"), tuz, tur), ozet)


def oku(yol=None):
    """(satır | None, durum): "tamam" | "yok" | "okunamadi" | "bozuk". Satır hiçbir yere yazılmaz."""
    try:
        with open(yol or PIN_YOLU, encoding="ascii") as f:
            satir = f.readline().strip()
    except FileNotFoundError:
        return None, "yok"
    except (OSError, UnicodeDecodeError):
        return None, "okunamadi"
    try:
        satir_coz(satir)
    except ValueError:
        return None, "bozuk"
    return satir, "tamam"


class Kapi:
    """PIN kapısı: dosya durumu, kilit, belirteçler. `saat`: tekdüze saat (sınamada değiştirilir)."""

    def __init__(self, yol=None, saat=time.monotonic):
        self.yol, self._saat = yol, saat
        self.yanlis, self.kilit_bitis = 0, 0.0
        self.belirtecler = {}                  # belirteç → [bitis, mutlak_bitis]

    def durum(self):
        """"yok" (PIN tanımlı değil: istenmez) | "tamam" | "okunamadi" | "bozuk" (son ikisinde izleme kapalı)."""
        return oku(self.yol)[1]

    def gerekli(self):
        return self.durum() != "yok"

    def kilit_kalan(self):
        return max(0.0, self.kilit_bitis - self._saat())

    def dene(self, pin):
        """(sonuc, ek): ("tamam", belirteç) | ("yanlis", kalan_deneme) | ("kilitli", kalan_sn) | ("kapali", durum).
        Kilitliyken PIN doğru olsa bile denenmez (kilit sürerken tahmin yürütülemez)."""
        satir, d = oku(self.yol)
        if d != "tamam":
            return ("kapali", d) if d != "yok" else ("tamam", self.ver())
        if self.kilit_kalan() > 0:
            return "kilitli", int(self.kilit_kalan()) + 1
        try:
            dogru = dogrula(pin, satir)
        except ValueError:
            return "kapali", "bozuk"
        if dogru:
            self.yanlis = 0
            return "tamam", self.ver()
        self.yanlis += 1
        if self.yanlis >= KILIT_ESIK:
            self.yanlis, self.kilit_bitis = 0, self._saat() + KILIT_SN
            return "kilitli", int(KILIT_SN)
        return "yanlis", KILIT_ESIK - self.yanlis

    def ver(self):
        an = self._saat()
        self._temizle(an)
        b = secrets.token_urlsafe(24)
        self.belirtecler[b] = [an + BELIRTEC_SN, an + MUTLAK_SN]
        while len(self.belirtecler) > 16:
            self.belirtecler.pop(next(iter(self.belirtecler)))
        return b

    def _temizle(self, an):
        for b in [b for b, (bitis, _) in self.belirtecler.items() if bitis < an]:
            del self.belirtecler[b]

    def gecerli(self, belirtec):
        """Belirteç geçerli mi (geçerliyse süresi uzar, mutlak sınıra dek). PIN tanımlı değilse her istek geçer."""
        d = self.durum()
        if d == "yok":
            return True
        if d != "tamam":
            return False
        b = str(belirtec or "")
        an = self._saat()
        self._temizle(an)
        e = None
        for k, v in self.belirtecler.items():
            if hmac.compare_digest(k.encode("utf-8", "replace"), b.encode("utf-8", "replace")):
                e = v
        if e is None:
            return False
        e[0] = min(an + BELIRTEC_SN, e[1])
        return True

    def sifirla(self):
        self.belirtecler.clear()


KAPI = Kapi()
