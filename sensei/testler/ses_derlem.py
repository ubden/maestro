"""Sınama derlemi: alkışlar ve yanlış tetikleyebilecek sesler programla üretilir (16 kHz, float64).

Maestro ajan/ses/derlem_test.go'nun Python karşılığı. Sesler fiziksel olarak makul ama BASİT modellerdir; gerçek
odadaki başarım bu derlemden çıkarılamaz.

Rastgelelik numpy.random.Generator'dır (numpy.random.default_rng(tohum)): Go'nun PCG'siyle aynı sayılar çıkmaz,
dağılımlar aynıdır (NormFloat64 → standard_normal, Float64 → random, IntN → integers). Rastgele sayıların çekilme
sırası Go'dakiyle aynıdır.

Süzgeç (RBJ biquad): scipy.signal.lfilter varsa o; yoksa ya da SENSEI_SCIPYSIZ=1 ise süzgecin dürtü yanıtı kısa bir
Python döngüsüyle çıkarılır (sönene dek, en çok DURTU_EN_COK örnek) ve FFT ile evrişilir. İki yol kayan nokta
farkı içinde aynı sonucu verir; hangisinin kullanıldığı SUZGEC_YOLU'nda yazar.
"""

import functools
import math
import os

import numpy as np

FS = 16000.0
ADIM_ORNEK = 80                  # 5 ms (algılayıcının adımı)
DURTU_EN_COK = 8192

_lfilter = None
if os.environ.get("SENSEI_SCIPYSIZ") != "1":
    try:
        from scipy.signal import lfilter as _lfilter
    except ImportError:
        _lfilter = None

SUZGEC_YOLU = "scipy.signal.lfilter" if _lfilter is not None else "dürtü yanıtı + FFT evrişimi (scipy'siz)"


# ------------------------------------------------------------------ süzgeç

def biquad_katsayi(tur, f, q):
    """RBJ yemek kitabı süzgeçleri: "ag" alçak geçiren, "yg" yüksek geçiren, "bg" bant geçiren (0 dB tepe).
    Döner: (b, a) — a[0] = 1."""
    w = 2 * math.pi * f / FS
    al = math.sin(w) / (2 * q)
    c = math.cos(w)
    if tur == "ag":
        b = ((1 - c) / 2, 1 - c, (1 - c) / 2)
    elif tur == "yg":
        b = ((1 + c) / 2, -(1 + c), (1 + c) / 2)
    else:
        b = (al, 0.0, -al)
    a0 = 1 + al
    return (b[0] / a0, b[1] / a0, b[2] / a0), (1.0, -2 * c / a0, (1 - al) / a0)


@functools.lru_cache(maxsize=512)
def durtu_yaniti(tur, f, q, en_cok=DURTU_EN_COK, esik=1e-13):
    """Biquad'ın dürtü yanıtı: 256 örneklik bir blokta en büyük değer tepenin esik katının altına inince durur."""
    (b0, b1, b2), (_, a1, a2) = biquad_katsayi(tur, f, q)
    h = []
    y1 = y2 = 0.0
    tepe = 0.0
    for i in range(en_cok):
        v = b0 if i == 0 else b1 if i == 1 else b2 if i == 2 else 0.0
        o = v - a1 * y1 - a2 * y2
        y2, y1 = y1, o
        h.append(o)
        if i & 255 == 255:
            blok = max(map(abs, h[-256:]))
            tepe = max(tepe, blok)
            if i > 255 and blok < esik * tepe:
                break
    return np.array(h)


def _evris(x, h):
    """FFT ile doğrusal evrişim, x boyunda (sıfır başlangıç durumlu süzgeç çıkışı)."""
    n = len(x) + len(h) - 1
    boy = 1 << (n - 1).bit_length()
    return np.fft.irfft(np.fft.rfft(x, boy) * np.fft.rfft(h, boy), boy)[:len(x)]


def suz(x, tur, f, q):
    """x'i süzer (sıfır başlangıç durumu, Go'daki yeni biquad gibi)."""
    x = np.asarray(x, dtype=np.float64)
    if len(x) == 0:
        return x.copy()
    if _lfilter is not None:
        b, a = biquad_katsayi(tur, f, q)
        return _lfilter(b, a, x)
    return _evris(x, durtu_yaniti(tur, float(f), float(q)))


# ------------------------------------------------------------------ yardımcılar

def beyaz(r, n):
    return r.standard_normal(n)


def ekle(hedef, kaynak, bas, kazanc=1.0):
    """hedef[bas:] += kazanc * kaynak (taşan kısım atılır)."""
    i0, i1 = max(0, bas), min(len(hedef), bas + len(kaynak))
    if i1 > i0:
        hedef[i0:i1] += kazanc * kaynak[i0 - bas:i1 - bas]


def rms(x):
    x = np.asarray(x)
    return math.sqrt(float(np.dot(x, x)) / max(1, len(x)))


def tepe_cerceve_db(x):
    """5 ms pencerelerde en büyük RMS (dBFS)."""
    m = len(x) // ADIM_ORNEK
    enb = 0.0
    if m:
        enb = max(enb, float(np.sqrt(np.square(x[:m * ADIM_ORNEK]).reshape(m, ADIM_ORNEK).mean(axis=1)).max()))
    return 20 * math.log10(enb + 1e-12)


def seviyele(x, db):
    """Sesi 5 ms tepe çerçevesi db dBFS olacak biçimde ölçekler (yerinde; x'i de döner)."""
    x *= 10 ** ((db - tepe_cerceve_db(x)) / 20)
    return x


def us(r, a, b):
    """[a, b) aralığında düzgün dağılımlı sayı."""
    return a + (b - a) * r.random()


def ms(v):
    return int(v * FS / 1000)


# ------------------------------------------------------------------ sesler

def oda_gurultusu(r, n, db):
    """Kahverengimsi (alçak ağırlıklı) ortam gürültüsü, RMS db dBFS."""
    x = suz(beyaz(r, n), "ag", 1500, 0.7)
    x += 0.3 * beyaz(r, n)
    return x * (10 ** (db / 20) / rms(x))


def alkis(r, db, dr_db, rt60):
    """Gürültü patlaması (0,4-1,2 ms yükseliş, 2,5-7 ms üssel sönüm), el boşluğu tınlaması, isteğe bağlı oda
    kuyruğu (doğrudan/yansıyan farkı dr_db, RT60 sn)."""
    n = ms(40)
    g = beyaz(r, n)
    yuk, tau = us(r, 0.4, 1.2), us(r, 2.5, 7)
    t = np.arange(n) / FS * 1000
    g *= np.where(t < yuk, t / yuk, np.exp(-(t - yuk) / tau))
    # İki el biçimi: kubbeli (gerçek kayıtlardaki gibi tınlama 0,6-1,3 kHz, az tiz) ve düz (1,3-2,4 kHz, daha geniş
    # bantlı).
    fc, q, genis_pay, tin_pay = us(r, 600, 1300), 2.0, 0.15, 2.0
    if r.integers(2) == 0:
        fc, q, genis_pay, tin_pay = us(r, 1300, 2400), 1.2, 0.5, 1.6
    genis = suz(suz(g, "yg", 500, 0.7), "ag", 7000, 0.7)
    tin = suz(g, "bg", fc, q)
    govde = genis_pay * genis + tin_pay * tin
    if rt60 <= 0:
        return seviyele(govde, db)
    kn = int(rt60 * 1.2 * FS)
    kuyruk = suz(beyaz(r, kn), "ag", 5000, 0.7)
    kuyruk *= np.exp(-6.9 * (np.arange(kn) / FS) / rt60)
    cikti = np.zeros(ms(3) + kn)
    seviyele(govde, 0)
    ekle(cikti, govde, 0, 1)
    k = 10 ** (dr_db / 20) / (rms(kuyruk[:min(len(kuyruk), ADIM_ORNEK)]) + 1e-12)
    ekle(cikti, kuyruk, ms(3), k)
    return seviyele(cikti, db)


def klavye_tusu(r, db):
    """Basma (2-3 sönümlü tınlama 1,5-6 kHz, 0,3-1,5 ms), dibe vurma (8-25 ms sonra, daha zayıf), bırakma
    (60-120 ms sonra)."""
    def darbe(guc):
        x = np.zeros(ms(8))
        t = np.arange(len(x)) / FS * 1000
        for _ in range(3):
            f, tau = us(r, 1500, 6000), us(r, 0.3, 1.5)
            faz = us(r, 0, 2 * math.pi)
            x += np.sin(2 * math.pi * f * t / 1000 + faz) * np.exp(-t / tau)
        ekle(x, beyaz(r, ms(0.4)), 0, 0.8)
        return x * guc

    x = np.zeros(ms(200))
    ekle(x, darbe(1), 0, 1)
    ekle(x, darbe(us(r, 0.3, 0.7)), ms(us(r, 8, 25)), 1)
    ekle(x, darbe(us(r, 0.3, 0.6)), ms(us(r, 60, 120)), 1)
    return seviyele(x, db)


def konusma(r, sure, db):
    """Ünlü heceler (gırtlak darbe dizisi + 3 biçimlendirici, 25 ms yükseliş), sürtünmeli /s/, patlamalı /t/
    (kısa patlama + ünlü)."""
    x = np.zeros(int(sure * FS))
    t = ms(us(r, 50, 200))
    while t < len(x) - ms(300):
        secim = r.integers(6)
        if secim == 0:                                   # sürtünmeli
            n = ms(us(r, 80, 150))
            s = suz(beyaz(r, n), "yg", 3500, 0.7)
            i = np.arange(n)
            s *= np.minimum(1, i / ms(20)) * np.minimum(1, (n - i) / ms(30))
            ekle(x, s, t, 0.25)
            t += n
        else:
            if secim == 1:                               # patlamalı + ünlü
                p = suz(beyaz(r, ms(us(r, 8, 15))), "yg", 1500, 0.7)
                ekle(x, p, t, 0.5)
                t += len(p) + ms(us(r, 10, 30))
            n = ms(us(r, 120, 260))                      # ünlü
            f0 = us(r, 100, 220)
            kaynak = np.zeros(n)
            i = 0.0
            while int(i) < n:
                kaynak[int(i)] = 1
                i += FS / (f0 * us(r, 0.97, 1.03))
            ekle(kaynak, beyaz(r, n), 0, 0.02)
            u = np.zeros(n)
            for fb, kz in ((us(r, 450, 800), 1), (us(r, 1100, 2000), 0.6), (us(r, 2300, 3000), 0.3)):
                ekle(u, suz(kaynak, "bg", fb, 8), 0, kz)
            i = np.arange(n)
            u *= np.minimum(1, i / ms(25)) * np.minimum(1, (n - i) / ms(40))
            ekle(x, u, t, 1)
            t += n
        t += ms(us(r, 30, 120))
    return seviyele(x, db)


def kapi(r, db):
    """Alçak frekanslı darbe (50-120 Hz sönümlü sinüsler, 300 Hz altı gürültü) + zayıf geniş bantlı şakırtı."""
    n = ms(400)
    x = np.zeros(n)
    tt = np.arange(n) / FS * 1000
    for _ in range(2):
        f, tau = us(r, 50, 120), us(r, 60, 150)
        x += np.sin(2 * math.pi * f * tt / 1000) * np.exp(-tt / tau)
    gum = beyaz(r, ms(30))
    gum *= np.exp(-np.arange(len(gum)) / ms(8))
    ekle(x, suz(gum, "ag", 300, 0.7), 0, 2)
    sak = beyaz(r, ms(40))
    sak *= np.exp(-np.arange(len(sak)) / ms(12))
    ekle(x, suz(sak, "yg", 800, 0.7), 0, 0.15)
    return seviyele(x, db)


def muzik(r, sure, bpm, db):
    """Davul (bas her vuruşta, trampet 2 ve 4'te, zil sekizliklerde) ve sürekli akor; trampet alkışa en çok
    benzeyen sestir."""
    n = int(sure * FS)
    vurus = 60 / bpm * FS
    akor = [us(r, 200, 260), us(r, 300, 330), us(r, 380, 400)]
    tt = np.arange(n) / FS
    mod = 0.8 + 0.2 * np.sin(2 * math.pi * 0.5 * tt)
    x = np.zeros(n)
    for f in akor:
        x += 0.05 * np.sin(2 * math.pi * f * tt) * mod
    td = np.arange(ms(150)) / FS
    davul = np.sin(2 * math.pi * (55 + 40 * np.exp(-td * 30)) * td) * np.exp(-td * 1000 / 80)
    k = 0
    while k * vurus / 2 < n:
        bas = int(k * vurus / 2)
        if k % 2 == 0:                                   # bas davul
            ekle(x, davul, bas, 0.9)
        if k % 4 == 2:                                   # trampet
            m = ms(200)
            s = suz(suz(beyaz(r, m), "yg", 200, 0.7), "ag", 8000, 0.7)
            tau = us(r, 40, 70)
            t2 = np.arange(m) / FS * 1000
            s = s * np.exp(-t2 / tau) + 0.5 * np.sin(2 * math.pi * 190 * t2 / 1000) * np.exp(-t2 / 30)
            ekle(x, s, bas, 0.6)
        z = suz(beyaz(r, ms(30)), "yg", 7000, 0.7)       # zil
        z *= np.exp(-np.arange(len(z)) / ms(8))
        ekle(x, z, bas, 0.15)
        k += 1
    return seviyele(x, db)
