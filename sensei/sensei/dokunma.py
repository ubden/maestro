"""Dirençli dokunmatik (XPT2046 / "ADS7846 Touchscreen") okuyucu.

İş parçacığı ham koordinatları toplar; bir dokunuş bitince ham özetini (başlangıç, bitiş,
orta nokta, süre) kuyruğa koyar. Ekran koordinatına çevirme ve hareket yorumu (dokun,
kaydır) ana döngüdedir, çünkü kalibrasyonsuz ve kalibrasyon kipinde davranış farklıdır.

Kalibrasyon: ekran = M · [ham_x, ham_y, 1]  (2x3 afin matris, en küçük kareler).
Afin dönüşüm eksen değişimini (x↔y) ve ters yönü kendiliğinden karşılar.
"""

import select
import threading
import time
from dataclasses import dataclass

import numpy as np

try:
    import evdev
    from evdev import ecodes
except ImportError:  # python3-evdev kurulu değilse arayüz dokunmasız çalışır
    evdev = None
    ecodes = None

AYGIT_ADI = "ADS7846 Touchscreen"
BIRLESTIRME_SN = 0.12   # bu süreden kısa kopukluklar aynı dokunuş sayılır (dirençli panel sıçraması)
HATA_KAYIT_SN = 60.0    # okuma/arama hatası günlüğe en çok bu aralıkla


@dataclass
class Dokunus:
    bas: tuple      # ham (x, y): ilk kararlı örnekler
    son: tuple      # ham (x, y): son kararlı örnekler
    orta: tuple     # ham (x, y): kırpılmış tüm örneklerin ortancası
    sure: float     # sn
    ornek: int
    uzun: bool      # uzun basma eşiği aşıldı mı


def _ortanca(noktalar):
    xs = sorted(p[0] for p in noktalar)
    ys = sorted(p[1] for p in noktalar)
    n = len(xs)
    if n % 2:
        return (float(xs[n // 2]), float(ys[n // 2]))
    return ((xs[n // 2 - 1] + xs[n // 2]) / 2, (ys[n // 2 - 1] + ys[n // 2]) / 2)


def donustur(matris, nokta):
    (a, b, c), (d, e, f) = matris
    return (a * nokta[0] + b * nokta[1] + c, d * nokta[0] + e * nokta[1] + f)


def matris_hesapla(ham, hedef):
    """Ham noktalar ve ekran hedeflerinden afin matris; (matris, ortalama hata px) ya da (None, hata)."""
    A = np.array([[x, y, 1.0] for x, y in ham], dtype=float)
    H = np.array(hedef, dtype=float)
    cozum, _, rank, _ = np.linalg.lstsq(A, H, rcond=None)  # 3x2
    if rank < 3:
        return None, float("inf")
    tahmin = A @ cozum
    hata = float(np.sqrt(np.mean(np.sum((tahmin - H) ** 2, axis=1))))
    matris = [cozum[:, 0].tolist(), cozum[:, 1].tolist()]
    (a, b, _), (d, e, _) = matris
    if abs(a * e - b * d) < 1e-6:
        return None, hata
    return matris, hata


def aygit_bul():
    if evdev is None:
        return None
    adaylar = []
    for yol in evdev.list_devices():
        try:
            a = evdev.InputDevice(yol)
        except OSError:
            continue
        if a.name == AYGIT_ADI:
            for b in adaylar:
                b.close()
            return a
        yetenek = a.capabilities()
        if ecodes.ABS_X in [k for k, *_ in yetenek.get(ecodes.EV_ABS, [])] and \
                ecodes.BTN_TOUCH in yetenek.get(ecodes.EV_KEY, []):
            adaylar.append(a)
        else:
            a.close()
    if adaylar:
        for b in adaylar[1:]:
            b.close()
        return adaylar[0]
    return None


class Dokunmatik(threading.Thread):
    def __init__(self, kuyruk, uzun_sn=3.0):
        super().__init__(daemon=True, name="dokunmatik")
        self.kuyruk = kuyruk
        self.uzun_sn = uzun_sn
        self.bilgi = {"durum": "başlatılıyor", "aygit": None}

    def run(self):
        if evdev is None:
            self.bilgi["durum"] = "python3-evdev kurulu değil"
            return
        son_kayit = -HATA_KAYIT_SN
        while True:
            try:
                aygit = aygit_bul()
            except Exception as e:      # noqa: BLE001 — iş parçacığı ölmesin (dokunuş kalıcı kaybolurdu)
                aygit = None
                if time.monotonic() - son_kayit >= HATA_KAYIT_SN:
                    son_kayit = time.monotonic()
                    print(f"dokunmatik: aygıt aranırken hata: {type(e).__name__}: {e}", flush=True)
            if aygit is None:
                if self.bilgi.get("durum") != "aygıt bulunamadı":
                    print("dokunmatik: aygıt bulunamadı (10 sn'de bir yeniden aranıyor)", flush=True)
                self.bilgi = {"durum": "aygıt bulunamadı", "aygit": None}
                time.sleep(10)
                continue
            try:
                ax, ay = aygit.absinfo(ecodes.ABS_X), aygit.absinfo(ecodes.ABS_Y)
                self.bilgi = {"durum": "dinleniyor", "aygit": aygit.path, "ad": aygit.name,
                              "x": [ax.min, ax.max], "y": [ay.min, ay.max]}
                print(f"dokunmatik: {aygit.path} '{aygit.name}' x={ax.min}..{ax.max} y={ay.min}..{ay.max}",
                      flush=True)
                self._dinle(aygit)
            except Exception as e:      # noqa: BLE001 — OSError (aygıt çıktı) ya da beklenmeyen: 3 sn sonra yeniden aç
                self.bilgi["durum"] = f"okuma hatası: {e}"
                if time.monotonic() - son_kayit >= HATA_KAYIT_SN:
                    son_kayit = time.monotonic()
                    print(f"dokunmatik: okuma hatası ({type(e).__name__}: {e}); 3 sn sonra yeniden açılıyor",
                          flush=True)
                time.sleep(3)
            finally:
                try:
                    aygit.close()
                except OSError:
                    pass

    def _dinle(self, aygit):
        x = y = None
        basinc = None
        basili = False
        ornekler = []
        t_bas = 0.0
        t_birak = None
        uzun = False
        while True:
            simdi = time.monotonic()
            if basili:
                bekle = 0.1
            elif t_birak is not None:
                bekle = max(0.0, t_birak + BIRLESTIRME_SN - simdi)
            else:
                bekle = None
            hazir, _, _ = select.select([aygit.fd], [], [], bekle)
            if hazir:
                for ol in aygit.read():
                    if ol.type == ecodes.EV_ABS:
                        if ol.code == ecodes.ABS_X:
                            x = ol.value
                        elif ol.code == ecodes.ABS_Y:
                            y = ol.value
                        elif ol.code == ecodes.ABS_PRESSURE:
                            basinc = ol.value
                    elif ol.type == ecodes.EV_KEY and ol.code == ecodes.BTN_TOUCH:
                        if ol.value:
                            if t_birak is None:  # yeni dokunuş (değilse kısa kopukluk: devam)
                                ornekler = []
                                t_bas = time.monotonic()
                                uzun = False
                            t_birak = None
                            basili = True
                        else:
                            basili = False
                            t_birak = time.monotonic()
                    elif ol.type == ecodes.EV_SYN and ol.code == ecodes.SYN_REPORT:
                        if basili and x is not None and y is not None and (basinc is None or basinc > 0):
                            ornekler.append((x, y))
            simdi = time.monotonic()
            if basili and not uzun and ornekler and simdi - t_bas >= self.uzun_sn:
                uzun = True
                self.kuyruk.put(("uzun",))
            if not basili and t_birak is not None and simdi - t_birak >= BIRLESTIRME_SN:
                if len(ornekler) >= 2:
                    self.kuyruk.put(("dokunus", self._ozet(ornekler, t_birak - t_bas, uzun)))
                t_birak = None
                ornekler = []

    @staticmethod
    def _ozet(ornekler, sure, uzun):
        n = len(ornekler)
        k = n // 5
        govde = ornekler[k:n - k] if n - 2 * k >= 1 else ornekler
        bas = _ortanca(ornekler[1:4]) if n >= 4 else _ortanca(ornekler[:1])
        son = _ortanca(ornekler[-4:-1]) if n >= 4 else _ortanca(ornekler[-1:])
        return Dokunus(bas=bas, son=son, orta=_ortanca(govde), sure=sure, ornek=n, uzun=uzun)
