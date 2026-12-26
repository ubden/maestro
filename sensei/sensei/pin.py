"""Ayarlar sayfasının PIN'i: tuzlu özet (PBKDF2-SHA256), doğrulama, yanlış deneme kilidi (saf mantık, Pillow'suz).

PIN cihazda yalnız özet olarak durur: /etc/sensei/ayarlar-pin (servis kullanıcısının, 0600; dizin 0770). Tek satır:

  pbkdf2_sha256$<tur>$<tuz base64>$<özet base64>

PIN'in kendisi cihaza, ayar.json'a, günlüğe hiçbir zaman yazılmaz; PIN'i parola kasanızda saklayın. Değiştirmek: SSH'ta
`python3 -m sensei.pin_ayarla` (etkileşimli). Dosya yoksa ayarlar açılmaz (güvenli varsayılan).

Yanlış denemeler: KILIT_ESIK (5) ardışık yanlıştan sonra KILIT_ILK_SN (60 sn) kilit; kilitten sonraki her yanlış
kilidi ikiye katlar (en çok KILIT_EN_COK_SN). Doğru PIN sayacı sıfırlar. Sayaç /etc/sensei/pin-kilit.json'da da durur
(0600; PIN ya da özeti yazılmaz): cihaz kapatılıp açılınca kilit süresi baştan başlar, sayaç sıfırlanmaz. Dosya bozuksa ya da yazılamazsa
sayaç yalnız bellektedir, arayüz sürer.
"""

import base64
import hashlib
import hmac
import json
import os
import secrets
import time

PIN_YOLU = os.environ.get("SENSEI_PIN_YOLU", "/etc/sensei/ayarlar-pin")
KILIT_ADI = "pin-kilit.json"  # yanlış deneme sayacı, PIN dosyasıyla aynı dizinde
ONEK = "pbkdf2_sha256"
TUR = 250_000                # PBKDF2 tur sayısı (Pi 5'te ~0,15 sn)
EN_AZ_TUR = 200_000          # dosyadaki tur bundan azsa özet geçersiz sayılır
UZUNLUK = (4, 8)             # PIN hane sayısı [en az, en çok]
KILIT_ESIK = 5
KILIT_ILK_SN = 60.0
KILIT_EN_COK_SN = 3600.0


def _b64(b):
    return base64.b64encode(b).decode("ascii")


def gecerli_mi(pin):
    """Yalnız rakam, UZUNLUK aralığında."""
    return isinstance(pin, str) and pin.isascii() and pin.isdigit() and UZUNLUK[0] <= len(pin) <= UZUNLUK[1]


def ozet_satiri(pin, tur=None, tuz=None):
    """PIN → dosya satırı. Geçersiz PIN'de ValueError (PIN iletide yer almaz)."""
    tur = TUR if tur is None else tur
    if not gecerli_mi(pin):
        raise ValueError(f"PIN {UZUNLUK[0]}-{UZUNLUK[1]} haneli rakam olmalı")
    tuz = tuz if tuz is not None else secrets.token_bytes(16)
    ozet = hashlib.pbkdf2_hmac("sha256", pin.encode("ascii"), tuz, int(tur))
    return f"{ONEK}${int(tur)}${_b64(tuz)}${_b64(ozet)}"


def satir_coz(satir):
    """Dosya satırı → (tur, tuz, özet). Bozuksa ValueError."""
    parca = (satir or "").strip().split("$")
    if len(parca) != 4 or parca[0] != ONEK or not parca[1].isdigit():
        raise ValueError("PIN dosyası biçimi tanınmadı")
    tur = int(parca[1])
    if tur < EN_AZ_TUR:
        raise ValueError("PIN özeti zayıf (tur sayısı az)")
    try:
        tuz = base64.b64decode(parca[2], validate=True)
        ozet = base64.b64decode(parca[3], validate=True)
    except ValueError:
        raise ValueError("PIN dosyası base64 bozuk") from None
    if len(tuz) < 8 or len(ozet) != 32:
        raise ValueError("PIN dosyası boyları tutmuyor")
    return tur, tuz, ozet


def dogrula(pin, satir):
    """PIN özetle eşleşiyor mu (sabit zamanlı karşılaştırma). Bozuk satırda ValueError."""
    tur, tuz, ozet = satir_coz(satir)
    if not gecerli_mi(pin):
        return False
    return hmac.compare_digest(hashlib.pbkdf2_hmac("sha256", pin.encode("ascii"), tuz, tur), ozet)


def oku(yol=PIN_YOLU):
    """(satır | None, durum). durum: "tamam" | "yok" | "okunamadi" | "bozuk". Satır hiçbir yere yazılmamalı."""
    try:
        with open(yol, encoding="ascii") as f:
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


def _atomik_yaz(yol, icerik):
    """0600 geçici dosya → yerine koy (yarım dosya kalmaz)."""
    gecici = f"{yol}.yeni.{os.getpid()}"
    try:
        os.unlink(gecici)       # elektrik kesintisinden kalmış aynı adlı geçici dosya O_EXCL'i düşürmesin
    except FileNotFoundError:
        pass
    fd = os.open(gecici, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="ascii") as f:
            f.write(icerik + "\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(gecici, yol)
    except BaseException:
        try:
            os.unlink(gecici)
        except OSError:
            pass
        raise


def yaz(pin, yol=PIN_YOLU):
    """Özeti atomik yazar (0600). Dizin yazılabilir olmalı (kur.sh: /etc/sensei, grubu servis kullanıcısı, 0770)."""
    _atomik_yaz(yol, ozet_satiri(pin))


class PinKilidi:
    """Yanlış deneme sayacı ve kilit. Zamanlar time.monotonic(). yol verilirse sayaç dosyada da tutulur ve cihaz yeniden
    açılınca (monotonic baştan başlar) eşik aşılmışsa son kilit süresi kadar kilitli başlanır."""

    def __init__(self, esik=KILIT_ESIK, ilk_sn=KILIT_ILK_SN, en_cok_sn=KILIT_EN_COK_SN, yol=None, simdi=None,
                 kayit=print):
        self.esik, self.ilk_sn, self.en_cok_sn = esik, ilk_sn, en_cok_sn
        self.yol, self.kayit = yol, kayit
        self._yazilamadi = False    # günlüğe bir kez
        self.yanlis = 0             # ardışık yanlış
        self.kilit_bitis = 0.0
        self.kilit_sn = 0.0         # son kilidin süresi
        if yol:
            self._yukle(time.monotonic() if simdi is None else simdi)

    def _yukle(self, simdi):
        try:
            with open(self.yol, encoding="ascii") as f:
                veri = json.load(f)
            yanlis, sn = veri["yanlis"], veri["kilit_sn"]
            if type(yanlis) is not int or yanlis < 0 or isinstance(sn, bool) or not isinstance(sn, (int, float)) \
                    or not 0 <= sn <= self.en_cok_sn:
                raise ValueError("değer aralık dışı")
        except FileNotFoundError:
            return
        except (OSError, ValueError, KeyError, TypeError, RecursionError) as e:
            self.kayit(f"PIN deneme sayacı okunamadı ({type(e).__name__}); sayaç baştan başlıyor", flush=True)
            return
        self.yanlis = yanlis
        if yanlis >= self.esik:
            self.kilit_sn = max(self.ilk_sn, float(sn))
            self.kilit_bitis = simdi + self.kilit_sn

    def _sakla(self):
        if not self.yol:
            return
        try:
            _atomik_yaz(self.yol, json.dumps({"yanlis": self.yanlis, "kilit_sn": self.kilit_sn}))
        except OSError as e:
            if not self._yazilamadi:
                self._yazilamadi = True
                self.kayit(f"PIN deneme sayacı yazılamadı ({type(e).__name__}); kilit yalnız bellekte", flush=True)

    def kalan(self, simdi):
        """Kilit kalan sn (0 = açık)."""
        return max(0.0, self.kilit_bitis - simdi)

    def dene(self, pin, satir, simdi, dogrulayici=dogrula):
        """("dogru" | "yanlis" | "kilitli", kalan_kilit_sn). Kilitliyken PIN hiç denenmez."""
        if self.kalan(simdi) > 0:
            return "kilitli", self.kalan(simdi)
        if dogrulayici(pin, satir):
            if self.yanlis:
                self.yanlis, self.kilit_sn, self.kilit_bitis = 0, 0.0, 0.0
                self._sakla()
            return "dogru", 0.0
        self.yanlis += 1
        if self.yanlis >= self.esik:
            self.kilit_sn = self.ilk_sn if self.yanlis == self.esik else min(self.en_cok_sn, self.kilit_sn * 2)
            self.kilit_bitis = simdi + self.kilit_sn
            self._sakla()
            return "kilitli", self.kilit_sn
        self._sakla()
        return "yanlis", 0.0

    def kalan_hak(self):
        """Kilide kadar kalan deneme (kilitten sonra 0: bir sonraki yanlış yeniden kilitler)."""
        return max(0, self.esik - self.yanlis)
