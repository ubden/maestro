"""Çift alkış algılayıcısı: 16 kHz mono sesten iki keskin alkışı (150-700 ms arayla) bulur.

Maestro deposundaki Go algılayıcının (ajan/ses/algilayici.go) Python/numpy karşılığıdır;
mantık, eşikler, red nedenleri ve açıklama metinleri aynıdır. Yalnız numpy + standart kütüphane (scipy yok).
Eş zamanlı kullanıma uygun değildir (tek iş parçacığı besler).

Akış (her 5 ms'lik adımda; isle() adım enerjilerini numpy ile toplu hesaplar, adım mantığı Python'dadır: 200 adım/sn):
  ısınma     ilk 200 ms'nin en düşük adım enerjisi gürültü tabanı olur
  taban      uyarlanır: aşağı hızlı (0,25), yukarı yavaş (12 dB'ye dek 0,015, üstü 0,002); aday sürerken donar
  aday       tabanın (SNR eşiği - 8) dB üstünde ve önceki 15 ms'nin en düşüğünden (yükseliş eşiği × 0,6) dB yüksek adım
  ölçüm      adaydan 130 ms sonra: tepe (ilk 20 ms), SNR, yükseliş, başlangıç (tepeye süre; pencerede 3 dB daha büyük
             tepe varsa sonsuz), sönüm (-12 dB'ye), kuyruk farkı (45-125 ms ortalaması), 1 ms alt pencerelerle -10 dB
             genişliği, 512'lik Hann + FFT ile spektrum (2-7,5 kHz tiz payı, 40-300 Hz bas payı, 300 Hz-7,5 kHz
             düzlük, ağırlık merkezi)
  vuruş      ölçütleri geçen aday alkıştır; geçmeyen "vurus" gerekçesi alır (ozellik dolu)
  çift       aralık içindeki en yakın önceki alkışla eşleşir: seviye farkı, arada/önce vuruş, önce ve arada ortam;
             sonra ikinci alkıştan sonra ritim penceresi (aralığın 2,2 katı, 500-1000 ms) beklenir: sessiz kalırsa
             algılama, yeni vuruş başlarsa ya da ortam yüksekse "cift" gerekçesi
  soğukluk   algılamadan sonra 1,5 sn yeni algılama yok
  budama     eski kayıtlar atılır; hiç eşleşmemiş alkış için "tek" gerekçesi

Gerekçe aşamaları: "vurus" (tek geçici ses alkış sayılmadı), "cift" (iki alkış eşleşmedi), "tek" (eşleşecek ikinci
alkış gelmedi). Ses hiçbir yere yazılmaz; yalnız türetilmiş sayılar (seviye, taban, özellikler) dışarı verilir.

Go'dan bilerek farklı olanlar (sonucu değiştirmez ya da yalnız kayan nokta düzeyinde değiştirir):
  - örnekler float64 tutulur (Go float32); adım enerjisi numpy toplamı (toplama sırası farkı ~1e-16)
  - FFT numpy.fft.rfft (Go elle yazılmış Cooley-Tukey); bin hesapları aynı (31,25 Hz, k=1..256, 7,5 kHz üstü kesilir)
  - zamanlar saniye (float), aralık ms (Go time.Duration)
  - örnek halkası 32768 (Go 16384) ve uzun parçalar 8192 örneklik dilimlerle işlenir; okuma sınırı Go'daki gibi
    adımdaki toplamın 16384 gerisidir: sonuç parça boyundan bağımsızdır
  - girdi bytes (s16le) da olabilir; tek sayıda bayt gelirse artan bayt sonraki parçaya eklenir
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

HIZ = 16000


# ------------------------------------------------------------------ ayarlar (tek yer)

@dataclass
class AlkisAyari:
    """Algılayıcının eşikleri. varsayilan_ayar(hassasiyet) ile kurulur; tek tek değiştirilebilir
    (dataclasses.replace)."""

    # 1 (en seçici) - 10 (en kolay tetiklenen); bilgi içindir, eşikler varsayilan_ayar'da ondan türetilir.
    hassasiyet: int

    # Tek vuruş (alkış) ölçütleri.
    snr_min_db: float            # tepe, gürültü tabanının en az bu kadar üstünde
    mutlak_min_dbfs: float       # tepe en az bu seviyede (5 ms RMS, dBFS)
    yukselis_min_db: float       # tepe, öncesindeki 15 ms'nin en düşüğünden en az bu kadar yüksek
    baslangic_max_ms: float      # başlangıçtan tepeye en çok
    sonum_max_ms: float          # tepeden -12 dB'ye en çok (uzun süren ses alkış değil)
    kuyruk_farki_min_db: float   # başlangıçtan 45-125 ms sonraki ortalama enerji tepeden en az bu kadar düşük
                                 # (patlamalı ünsüzden sonra gelen ünlü, sürüp giden ses alkış değil)
    genislik_min_ms: float       # -10 dB genişliği en az (çok kısa tık)
    genislik_max_ms: float
    yuksek_oran_min: float       # 2-7,5 kHz payı en az (pratikte kapalı: gerçek alkışlar bu bantta zayıf)
    alcak_oran_max: float        # 40-300 Hz payı en çok (kapı çarpması, davul gümbürü)
    duzluk_min: float            # spektral düzlük en az (saf ton/nota)
    merkez_min_hz: float         # spektral ağırlık merkezi alt ve üst sınırı: gerçek alkışlar ~0,6-2 kHz;
    merkez_max_hz: float         # /t/ patlaması ve tuş tıkı daha tiz

    # Çift ölçütleri.
    aralik_min_ms: float         # iki alkış başlangıcı arası en az
    aralik_max_ms: float         # en çok
    seviye_farki_max_db: float   # iki alkışın tepe farkı en çok
    once_sessizlik_ms: float     # ilk alkıştan önce bu kadar hiç vuruş yok, ortam sessiz
    sonra_sessizlik_ms: float    # ikinci alkıştan sonra en az bu kadar vuruş yok (üçüncü vuruş/ritim reddi;
                                 # algılama gecikmesi)
    ritim_kati: float            # önce/sonra bekleme penceresi aralığın bu katı (sonra_sessizlik_ms ile
    ritim_pencere_max_ms: float  # ritim_pencere_max_ms arasında): aynı tempoda süren alkış çift sayılmaz
    arka_plan_farki_min_db: float  # arada, önce ve sonra ortanca seviye alkışlardan en az bu kadar düşük
    sogukluk_ms: float           # algılamadan sonra bu kadar yeni algılama yok


def varsayilan_ayar(hassasiyet=5):
    """Hassasiyete (1-10; dışındaki değerler kırpılır, 0 varsayılan 5) göre eşikler (Go VarsayilanAyarlar)."""
    hassasiyet = int(hassasiyet or 0)
    if hassasiyet == 0:
        hassasiyet = 5
    hassasiyet = min(max(hassasiyet, 1), 10)
    t = (hassasiyet - 1) / 9
    return AlkisAyari(
        hassasiyet=hassasiyet,
        snr_min_db=28 - 12 * t,
        mutlak_min_dbfs=-32 - 18 * t,
        yukselis_min_db=15 - 6 * t,
        baslangic_max_ms=10.0,
        sonum_max_ms=45 + 35 * t,
        kuyruk_farki_min_db=15 - 6 * t,
        genislik_min_ms=2.0,
        genislik_max_ms=25.0,
        yuksek_oran_min=0.0,
        alcak_oran_max=0.25 + 0.15 * t,
        duzluk_min=0.004,
        merkez_min_hz=450.0,
        merkez_max_hz=3000 + 600 * t,

        aralik_min_ms=150.0,
        aralik_max_ms=700.0,
        # gerçek odada çift alkışın iki vuruşu arasında 8-10 dB fark ölçüldü (6+4t=7,8 bunları reddediyordu)
        seviye_farki_max_db=9 + 5 * t,
        once_sessizlik_ms=350.0,
        sonra_sessizlik_ms=500.0,
        ritim_kati=2.2,
        ritim_pencere_max_ms=1000.0,
        arka_plan_farki_min_db=15 - 6 * t,
        sogukluk_ms=1500.0,
    )


# ------------------------------------------------------------------ iç sabitler

ADIM_ORNEK = HIZ // 200         # 5 ms
ADIM_MS = 5.0
ALT_ORNEK = HIZ // 1000         # 1 ms
SPEKTRUM_N = 512                # 32 ms
TAMPON_BOY = 1 << 14            # Go'daki örnek halkası (~1 sn): okuma sınırı (adımdaki toplamın bu kadar gerisi)
GECMIS_BOY = 1024               # ~5 sn adım geçmişi
ISINMA_ADIM = 40                # 200 ms: taban başlangıcı
ANALIZ_ADIMI = 26               # adaydan sonra beklenen adım (130 ms)
SESSIZ_DB = -120.0

_DILIM_EN_COK = 8192            # isle() uzun parçaları bu boyda dilimlerle işler
_HALKA_BOY = 1 << 15            # örnek halkası: TAMPON_BOY + _DILIM_EN_COK + bir adımdan büyük olmalı
_ALT_SAY = 43                   # -10 dB genişliği: başlangıçtan 3 ms önce ile 40 ms sonra arası 1 ms pencereler
_BIN_HZ = HIZ / SPEKTRUM_N
_HANN = 0.5 - 0.5 * np.cos(2 * np.pi * np.arange(SPEKTRUM_N) / (SPEKTRUM_N - 1))
_SPEKTRUM_K = int(7500 // _BIN_HZ)                   # k=1..240 (f <= 7500 Hz)
_F = np.arange(1, _SPEKTRUM_K + 1) * _BIN_HZ
_M_BAS = _F >= 40                                    # 40 Hz-7,5 kHz (bas payının paydası)
_M_ALCAK = (_F >= 40) & (_F < 300)                   # 40-300 Hz
_M_TOP = _F >= 100                                   # 100 Hz-7,5 kHz (tiz payı ve merkez)
_M_YUKSEK = _F >= 2000                               # 2-7,5 kHz
_M_DUZ = _F >= 300                                   # 300 Hz-7,5 kHz (düzlük)

assert _HALKA_BOY >= TAMPON_BOY + _DILIM_EN_COK + ADIM_ORNEK


def _dbfs(e):
    """Ortalama enerji → dBFS (1e-12 ve altı SESSIZ_DB)."""
    if e <= 1e-12:
        return SESSIZ_DB
    return 10 * math.log10(e)


def _sure(adim):
    """Adım sayısı → saniye (adımın ilk örneğinin akıştaki zamanı)."""
    return adim * ADIM_ORNEK / HIZ


# ------------------------------------------------------------------ dışa verilen kayıtlar

@dataclass
class Algilama:
    """Bulunan bir çift alkış."""
    zaman_sn: float      # ikinci alkışın akıştaki zamanı (algılayıcı başladığından ya da sifirla'dan beri)
    aralik_ms: float     # iki alkışın başlangıçları arası
    seviye1: float       # alkışların tepe seviyeleri (dBFS, 5 ms pencere)
    seviye2: float
    taban_dbfs: float    # algılama anındaki gürültü tabanı

    def __str__(self):
        return (f"çift alkış: {self.zaman_sn:.2f} sn'de, aralık {self.aralik_ms:.0f} ms, seviyeler "
                f"{self.seviye1:.1f} / {self.seviye2:.1f} dBFS, taban {self.taban_dbfs:.1f} dBFS")


@dataclass
class Ozellikler:
    """Bir vuruş adayının ölçülen değerleri."""
    tepe_dbfs: float = 0.0        # 5 ms pencerede tepe enerji
    snr_db: float = 0.0           # tepe - gürültü tabanı
    yukselis_db: float = 0.0      # tepe - öncesindeki en düşük
    baslangic_ms: float = 0.0     # başlangıçtan tepeye
    sonum_ms: float = 0.0         # tepeden -12 dB'ye
    kuyruk_farki_db: float = 0.0  # tepe - başlangıçtan 45-125 ms sonraki ortalama
    genislik_ms: float = 0.0      # 1 ms çözünürlükte -10 dB genişliği
    yuksek_oran: float = 0.0      # 2-7,5 kHz enerjinin 100 Hz-7,5 kHz'e oranı
    alcak_oran: float = 0.0       # 40-300 Hz enerjinin 40 Hz-7,5 kHz'e oranı
    duzluk: float = 0.0           # 300 Hz-7,5 kHz spektral düzlük (0 tonal, 1 beyaz gürültü)
    merkez_hz: float = 0.0        # spektral ağırlık merkezi

    def __str__(self):
        return (f"tepe {self.tepe_dbfs:.1f} dBFS, snr {self.snr_db:.1f}, yükseliş {self.yukselis_db:.1f} dB, "
                f"başlangıç {self.baslangic_ms:.0f} ms, sönüm {self.sonum_ms:.0f} ms, kuyruk farkı "
                f"{self.kuyruk_farki_db:.1f} dB, genişlik {self.genislik_ms:.0f} ms, tiz {self.yuksek_oran:.2f}, "
                f"bas {self.alcak_oran:.2f}, düzlük {self.duzluk:.2f}, merkez {self.merkez_hz:.0f} Hz")


@dataclass
class Gerekce:
    """Reddedilen bir adayın ya da çift adayının nedeni."""
    zaman_sn: float
    asama: str           # "vurus" | "cift" | "tek"
    neden: str           # kısa kod (örnek: "yukselis_yavas", "ucuncu_vurus")
    aciklama: str        # Türkçe açıklama
    ozellik: Ozellikler | None = None   # yalnız "vurus" aşamasında

    def __str__(self):
        s = f"{self.asama} reddi ({self.neden}) {self.zaman_sn:.2f} sn: {self.aciklama}"
        if self.ozellik is not None:
            s += f" [{self.ozellik}]"
        return s


# ------------------------------------------------------------------ iç kayıtlar

class _Aday:
    __slots__ = ("adim", "taban", "once")

    def __init__(self, adim, taban, once):
        self.adim = adim      # başlangıç adımı
        self.taban = taban
        self.once = once      # önceki 15 ms'nin en düşüğü


class _Gecici:
    """Değerlendirilmiş bir aday (alkış olsun olmasın)."""
    __slots__ = ("adim", "tepe", "alkis", "tepe_a", "sonum_a", "kullan", "bicimli", "ozel")

    def __init__(self, adim, tepe, tepe_a, sonum_a, ozel):
        self.adim = adim          # başlangıç adımı
        self.tepe = tepe
        self.alkis = False
        self.tepe_a = tepe_a      # tepe adımı
        self.sonum_a = sonum_a    # tepeden -12 dB adımı
        self.kullan = False       # bir çiftte kullanıldı
        self.bicimli = False      # seviye dışındaki alkış ölçütlerini sağlıyor (daha sessiz bir alkış)
        self.ozel = ozel


class _Cift:
    __slots__ = ("a", "b", "son_adim")

    def __init__(self, a, b, son_adim):
        self.a, self.b, self.son_adim = a, b, son_adim


# ------------------------------------------------------------------ algılayıcı

class AlkisAlgilayici:
    """Çift alkış algılayıcısı. isle(ornekler) her parçada tamamlanan algılamaları döner.

    ayar: AlkisAyari (None: varsayilan_ayar(5)). aciklama(Gerekce): reddedilen her aday için çağrılır (None: kapalı).
    aday_kanca(Ozellikler, alkis_mi): her değerlendirilen aday için çağrılır (sınama ve ayar; None: kapalı)."""

    def __init__(self, ayar: AlkisAyari | None = None, aciklama=None):
        self.ayar = ayar if ayar is not None else varsayilan_ayar()
        self.aciklama = aciklama
        self.aday_kanca = None
        self._kur()

    def _kur(self):
        self._halka = np.zeros(_HALKA_BOY)
        self._yazilan = 0                 # işlenen (halkaya yazılan) örnek sayısı
        self._artik = b""                 # bytes girdide tek kalan bayt
        self._adim_db = [SESSIZ_DB] * GECMIS_BOY
        self._adim_say = 0
        self._taban = 0.0
        self._taban_var = False
        self._aday = None
        self._geciciler = []
        self._bekleyen = None
        self._soguk_son = 0

    def sifirla(self):
        """Akış durumunu (taban, adaylar, örnekler) temizler; ayar ve geri çağrılar korunur. Aygıt değişince ya
        da duraklatma sonrası çağrılır."""
        self._kur()

    @property
    def taban_dbfs(self):
        """Uyarlanır gürültü tabanı (dBFS; ısınmadan önce -120)."""
        return self._taban if self._taban_var else SESSIZ_DB

    def seviye_dbfs(self):
        """Son 100 ms'nin RMS seviyesi (dBFS)."""
        n = min(20, self._adim_say)
        if n == 0:
            return SESSIZ_DB
        e = 0.0
        for i in range(self._adim_say - n, self._adim_say):
            e += 10 ** (self._db(i) / 10)
        return _dbfs(e / n)

    @property
    def zaman_sn(self):
        """İşlenen ses süresi (sn)."""
        return self._yazilan / HIZ

    # -------------------------------------------------------------- girdi

    def isle(self, ornekler) -> list[Algilama]:
        """16 kHz mono örnekleri işler; bu parçada tamamlanan algılamaları döner.

        ornekler: float dizisi (-1..1; numpy, liste), numpy int16 dizisi ya da bytes/bytearray/memoryview
        (s16le). Parça boyu keyfidir; sonuç parça boyundan bağımsızdır."""
        x = self._diziye(ornekler)
        sonuc = []
        for bas in range(0, len(x), _DILIM_EN_COK):
            self._dilim_isle(x[bas:bas + _DILIM_EN_COK], sonuc)
        return sonuc

    def _diziye(self, ornekler):
        if isinstance(ornekler, (bytes, bytearray, memoryview)):
            b = self._artik + bytes(ornekler)
            self._artik = b""
            if len(b) % 2:
                b, self._artik = b[:-1], b[-1:]
            return np.frombuffer(b, dtype="<i2").astype(np.float64) / 32768.0
        self._artik = b""
        x = np.asarray(ornekler)
        if x.dtype == np.int16:
            return x.astype(np.float64).reshape(-1) / 32768.0
        return x.astype(np.float64, copy=False).reshape(-1)

    def _dilim_isle(self, x, sonuc):
        n = len(x)
        if n == 0:
            return
        i = self._yazilan % _HALKA_BOY
        k = min(n, _HALKA_BOY - i)
        self._halka[i:i + k] = x[:k]
        if k < n:
            self._halka[:n - k] = x[k:]
        self._yazilan += n
        m = self._yazilan // ADIM_ORNEK - self._adim_say
        if m <= 0:
            return
        blok = self._halkadan(self._adim_say * ADIM_ORNEK, m * ADIM_ORNEK).reshape(m, ADIM_ORNEK)
        for e in (np.square(blok).sum(axis=1) / ADIM_ORNEK).tolist():
            al = self._adim(_dbfs(e))
            if al is not None:
                sonuc.append(al)

    def _halkadan(self, bas, n):
        """Halkadaki [bas, bas+n) örnekleri (hepsi halkada olmalı)."""
        i = bas % _HALKA_BOY
        if i + n <= _HALKA_BOY:
            return self._halka[i:i + n]
        k = _HALKA_BOY - i
        return np.concatenate((self._halka[i:], self._halka[:n - k]))

    def _ornekler(self, bas, n):
        """[bas, bas+n) örnekleri; Go'daki gibi geçersiz olanlar (0'dan önce, adımdaki toplamdan sonra ya da
        TAMPON_BOY'dan eski) 0."""
        toplam = self._adim_say * ADIM_ORNEK
        sonuc = np.zeros(n)
        lo = max(bas, 0, toplam - TAMPON_BOY)
        hi = min(bas + n, toplam)
        if hi > lo:
            sonuc[lo - bas:hi - bas] = self._halkadan(lo, hi - lo)
        return sonuc

    def _db(self, i):
        """i. adımın seviyesi (geçmişte yoksa SESSIZ_DB)."""
        if i < 0 or i >= self._adim_say or self._adim_say - i > GECMIS_BOY:
            return SESSIZ_DB
        return self._adim_db[i % GECMIS_BOY]

    def _reddet(self, g):
        if self.aciklama is not None:
            self.aciklama(g)

    # -------------------------------------------------------------- adım

    def _adim(self, db):
        """Her 5 ms'lik enerji değeriyle çağrılır; algılama varsa döner."""
        n = self._adim_say
        self._adim_db[n % GECMIS_BOY] = db
        self._adim_say += 1

        # Isınma: ilk 200 ms'nin en düşüğü taban olur.
        if not self._taban_var:
            if n == 0 or db < self._taban:
                self._taban = db
            if n + 1 >= ISINMA_ADIM:
                self._taban_var = True
            return None

        a = self.ayar
        # Aday başlangıcı: tabanın belirgin üstünde ve 15 ms içinde hızlı yükseliş.
        if self._aday is None and n >= 3:
            once = min(self._db(n - 1), self._db(n - 2), self._db(n - 3))
            if db - self._taban >= a.snr_min_db - 8 and db - once >= a.yukselis_min_db * 0.6:
                self._aday = _Aday(n, self._taban, once)
        # Taban: aşağı hızlı, yukarı yavaş; aday sürerken donar.
        if self._aday is None:
            d = db - self._taban
            if d < 0:
                self._taban += 0.25 * d
            elif d < 12:
                self._taban += 0.015 * d
            else:
                self._taban += 0.002 * d
            self._taban = max(self._taban, SESSIZ_DB)
        if self._aday is not None and n >= self._aday.adim + ANALIZ_ADIMI:
            self._degerlendir(self._aday)
            self._aday = None
        if self._bekleyen is not None and n >= self._bekleyen.son_adim:
            c = self._bekleyen
            self._bekleyen = None
            neden, acik = self._sonrasi_sessiz_mi(c, n)
            if neden:
                self._reddet(Gerekce(_sure(c.b.adim), "cift", neden, acik))
            else:
                self._soguk_son = n + int(a.sogukluk_ms / ADIM_MS)
                for g in self._geciciler:
                    if g.alkis and g.adim <= c.b.adim:
                        g.kullan = True
                return Algilama(_sure(c.b.adim), (c.b.adim - c.a.adim) * ADIM_MS, c.a.tepe, c.b.tepe, self._taban)
        self._budama(n)
        return None

    def _budama(self, n):
        """Eski kayıtları atar; hiç eşleşmemiş alkışlar için "tek" gerekçesi yazar."""
        if not self._geciciler:
            return
        a = self.ayar
        sinir = n - int((a.aralik_max_ms + max(a.sonra_sessizlik_ms, a.ritim_pencere_max_ms) + a.once_sessizlik_ms)
                        / ADIM_MS) - ANALIZ_ADIMI
        if self._geciciler[0].adim >= sinir:      # kayıtlar adım sırasında: en eskisi sınırın içindeyse hepsi içinde
            return
        kalan = []
        for g in self._geciciler:
            if g.adim < sinir:
                if g.alkis and not g.kullan:
                    self._reddet(Gerekce(_sure(g.adim), "tek", "eslesmedi",
                                         "eşleşecek ikinci alkış gelmedi (ya da çift reddedildi)"))
                continue
            kalan.append(g)
        self._geciciler = kalan

    def _ortanca_db(self, bas, son):
        """[bas, son] adımlarının ortanca seviyesi (None: aralık boş)."""
        if son < bas:
            return None
        d = sorted(self._db(i) for i in range(bas, son + 1))
        return d[len(d) // 2]

    # -------------------------------------------------------------- değerlendirme

    def _degerlendir(self, c):
        """Adayın özelliklerini ölçer, alkış olup olmadığına karar verir ve eşleme kuralını işletir."""
        a = self.ayar
        o, tepe_a, sonum_a = self._olc(c)
        g = _Gecici(c.adim, o.tepe_dbfs, tepe_a, sonum_a, o)
        neden, acik = self._vurus_olcutu(o)
        g.alkis = neden == ""
        g.bicimli = g.alkis
        if not g.alkis:
            g.bicimli = self._bicim_olcutu(o)[0] == ""
        if self.aday_kanca is not None:
            self.aday_kanca(o, g.alkis)

        # Bekleyen çiftten sonra gelen, alkışlardan çok düşük olmayan her vuruş (alkış olsun olmasın) çifti bozar.
        b = self._bekleyen
        if b is not None and c.adim > b.b.adim and (
                g.bicimli or o.tepe_dbfs >= min(b.a.tepe, b.b.tepe) - a.arka_plan_farki_min_db):
            self._bekleyen = None
            self._reddet(Gerekce(_sure(b.b.adim), "cift", "ucuncu_vurus",
                                 f"ikinci alkıştan {(c.adim - b.b.adim) * ADIM_MS:.0f} ms sonra yeni vuruş "
                                 f"(üçlü alkış ya da ritim)"))
        self._geciciler.append(g)
        if not g.alkis:
            self._reddet(Gerekce(_sure(c.adim), "vurus", neden, acik, o))
            return
        if c.adim < self._soguk_son:
            g.kullan = True
            self._reddet(Gerekce(_sure(c.adim), "vurus", "sogukluk", "son algılamadan sonraki bekleme süresinde", o))
            return
        # Eşleme: aralık içindeki en yakın önceki alkış.
        ilk = None
        for i in range(len(self._geciciler) - 2, -1, -1):
            p = self._geciciler[i]
            ms = (c.adim - p.adim) * ADIM_MS
            if ms > a.aralik_max_ms:
                break
            if p.alkis and not p.kullan and ms >= a.aralik_min_ms:
                ilk = p
                break
        if ilk is None:
            return
        neden, acik = self._cift_olcutu(ilk, g)
        if neden:
            self._reddet(Gerekce(_sure(c.adim), "cift", neden, acik))
            return
        self._bekleyen = _Cift(ilk, g, c.adim + int(self._ritim_penceresi(ilk, g) / ADIM_MS))

    def _olc(self, c):
        """Adayın zaman ve spektrum özellikleri; (Ozellikler, tepe adımı, sönüm adımı)."""
        db = self._db
        o = Ozellikler()
        # Tepe: ilk 20 ms; tüm pencerede daha büyük tepe varsa yükseliş geç.
        tepe_a, tepe = c.adim, SESSIZ_DB
        for i in range(c.adim, c.adim + 4):
            d = db(i)
            if d > tepe:
                tepe_a, tepe = i, d
        genel_tepe = tepe
        for i in range(c.adim + 4, c.adim + ANALIZ_ADIMI):
            genel_tepe = max(genel_tepe, db(i))
        o.tepe_dbfs = tepe
        o.snr_db = tepe - c.taban
        o.yukselis_db = tepe - c.once
        o.baslangic_ms = (tepe_a - c.adim) * ADIM_MS
        if genel_tepe > tepe + 3:
            o.baslangic_ms = math.inf
        sonum_a = -1
        for i in range(tepe_a + 1, c.adim + ANALIZ_ADIMI):
            if db(i) < tepe - 12:
                sonum_a = i
                break
        if sonum_a < 0:
            o.sonum_ms = math.inf
            sonum_a = c.adim + ANALIZ_ADIMI
        else:
            o.sonum_ms = (sonum_a - tepe_a) * ADIM_MS
        # Kuyruk: başlangıçtan 45-125 ms sonrasının ortalama enerjisi.
        ke, kn = 0.0, 0
        for i in range(c.adim + 9, c.adim + ANALIZ_ADIMI - 1):
            ke += 10 ** (db(i) / 10)
            kn += 1
        o.kuyruk_farki_db = tepe - _dbfs(ke / max(kn, 1))

        # 1 ms alt pencerelerle -10 dB genişliği (başlangıçtan 3 ms önce ile 40 ms sonra arası).
        x = self._ornekler(c.adim * ADIM_ORNEK - 3 * ALT_ORNEK, _ALT_SAY * ALT_ORNEK).reshape(_ALT_SAY, ALT_ORNEK)
        alt = [_dbfs(e) for e in (np.square(x).sum(axis=1) / ALT_ORNEK).tolist()]
        enb, enb_i = SESSIZ_DB, 0
        for k, v in enumerate(alt):
            if v > enb:
                enb, enb_i = v, k
        gen = 1
        k = enb_i - 1
        while k >= 0 and alt[k] >= enb - 10:
            gen += 1
            k -= 1
        k = enb_i + 1
        while k < _ALT_SAY and alt[k] >= enb - 10:
            gen += 1
            k += 1
        o.genislik_ms = float(gen)

        # Spektrum: başlangıçtan 2 ms önce başlayan 32 ms Hann penceresi.
        s = np.fft.rfft(self._ornekler(c.adim * ADIM_ORNEK - 2 * ALT_ORNEK, SPEKTRUM_N) * _HANN)[1:_SPEKTRUM_K + 1]
        p = s.real * s.real + s.imag * s.imag
        top_bas = float(p[_M_BAS].sum())
        alcak = float(p[_M_ALCAK].sum())
        pt = p[_M_TOP]
        top = float(pt.sum())
        agirlik = float((pt * _F[_M_TOP]).sum())
        yuksek = float(p[_M_YUKSEK].sum())
        pd = p[_M_DUZ]
        duz_n = len(pd)
        duz_top = float(pd.sum())
        log_top = float(np.log(pd + 1e-20).sum())
        if top > 0:
            o.yuksek_oran = yuksek / top
            o.merkez_hz = agirlik / top
        if top_bas > 0:
            o.alcak_oran = alcak / top_bas
        if duz_n > 0 and duz_top > 0:
            o.duzluk = math.exp(log_top / duz_n) / (duz_top / duz_n)
        return o, tepe_a, sonum_a

    def _vurus_olcutu(self, o):
        """Özellikler alkış ölçütlerini sağlıyorsa ("", ""); yoksa (neden kodu, açıklama)."""
        s = self.ayar
        if o.tepe_dbfs < s.mutlak_min_dbfs:
            return "seviye_dusuk", f"tepe {o.tepe_dbfs:.1f} dBFS < {s.mutlak_min_dbfs:.1f}"
        if o.snr_db < s.snr_min_db:
            return "snr_dusuk", f"tabanın {o.snr_db:.1f} dB üstünde < {s.snr_min_db:.1f}"
        return self._bicim_olcutu(o)

    def _bicim_olcutu(self, o):
        """Seviye dışındaki (biçim) alkış ölçütleri."""
        s = self.ayar
        if o.yukselis_db < s.yukselis_min_db:
            return "yukselis_yavas", f"yükseliş {o.yukselis_db:.1f} dB < {s.yukselis_min_db:.1f}"
        if o.baslangic_ms > s.baslangic_max_ms:
            return "tepe_gec", "ses başladıktan sonra büyümeye devam ediyor (konuşma/müzik)"
        if o.sonum_ms > s.sonum_max_ms:
            return "uzun_kuyruk", f"tepeden -12 dB'ye inmesi {o.sonum_ms:.0f} ms > {s.sonum_max_ms:.0f}"
        if o.kuyruk_farki_db < s.kuyruk_farki_min_db:
            return "devam_ediyor", (f"45-125 ms sonrası tepeden yalnız {o.kuyruk_farki_db:.1f} dB düşük < "
                                    f"{s.kuyruk_farki_min_db:.1f} (ardından ses sürüyor: hece, müzik)")
        if o.genislik_ms < s.genislik_min_ms:
            return "cok_kisa", f"-10 dB genişliği {o.genislik_ms:.0f} ms < {s.genislik_min_ms:.0f} (tık)"
        if o.genislik_ms > s.genislik_max_ms:
            return "cok_genis", f"-10 dB genişliği {o.genislik_ms:.0f} ms > {s.genislik_max_ms:.0f}"
        if o.alcak_oran > s.alcak_oran_max:
            return "alcak_frekans", f"40-300 Hz payı {o.alcak_oran:.2f} > {s.alcak_oran_max:.2f} (gümbür, kapı)"
        if o.yuksek_oran < s.yuksek_oran_min:
            return "tiz_az", f"2-7.5 kHz payı {o.yuksek_oran:.2f} < {s.yuksek_oran_min:.2f}"
        if o.duzluk < s.duzluk_min:
            return "tonal", f"spektral düzlük {o.duzluk:.2f} < {s.duzluk_min:.2f} (konuşma/nota)"
        if o.merkez_hz < s.merkez_min_hz or o.merkez_hz > s.merkez_max_hz:
            return "merkez_disi", (f"ağırlık merkezi {o.merkez_hz:.0f} Hz, aralık "
                                   f"{s.merkez_min_hz:.0f}-{s.merkez_max_hz:.0f}")
        return "", ""

    def _cift_olcutu(self, ilk, ikinci):
        """İki alkışın çift sayılıp sayılmayacağı (sonrası bekleme hariç): ("", "") ya da (neden, açıklama)."""
        s = self.ayar
        d = abs(ilk.tepe - ikinci.tepe)
        if d > s.seviye_farki_max_db:
            return "seviye_farki", f"alkışların seviye farkı {d:.1f} dB > {s.seviye_farki_max_db:.1f}"
        once_adim = int(s.once_sessizlik_ms / ADIM_MS)
        esik = min(ilk.tepe, ikinci.tepe) - s.arka_plan_farki_min_db
        # Yalnız alkışlardan çok düşük olmayan vuruşlar sayılır (arkadaki sessiz bir hece çifti bozmasın);
        # alkışa yakın güçlü vuruş ise aralik_max_ms içinde de çifti bozar (üçlüden kalan çift, ritim).
        guclu = min(ilk.tepe, ikinci.tepe) - s.seviye_farki_max_db
        once_pencere = max(s.aralik_max_ms, self._ritim_penceresi(ilk, ikinci))
        for g in self._geciciler:
            if g is ilk or g is ikinci or (g.tepe < esik and not g.bicimli):
                continue
            if ilk.adim < g.adim < ikinci.adim:
                return "arada_vurus", "iki alkışın arasında başka vuruş var"
            if (g.adim < ilk.adim and (ilk.adim - g.adim) * ADIM_MS <= once_pencere
                    and (g.alkis or g.bicimli or g.tepe >= guclu)):
                return "once_alkis", (f"ilk alkıştan önceki {once_pencere:.0f} ms içinde alkışa yakın güçte vuruş "
                                      f"var (üçlü/ritim)")
            if ilk.adim - once_adim <= g.adim < ilk.adim:
                return "once_vurus", f"ilk alkıştan önceki {s.once_sessizlik_ms:.0f} ms içinde vuruş var (ritim)"
        m = self._ortanca_db(ilk.adim - once_adim, ilk.adim - 2)
        if m is not None and m > esik:
            return "once_ses", f"ilk alkıştan önce ortam {m:.1f} dBFS (alkışlardan yeterince düşük değil)"
        m = self._ortanca_db(ilk.sonum_a + 2, ikinci.adim - 2)
        if m is not None and m > esik:
            return "arka_plan_yuksek", f"alkışların arası {m:.1f} dBFS (sürekli ses: konuşma/müzik)"
        return "", ""

    def _sonrasi_sessiz_mi(self, c, n):
        """İkinci alkıştan sonraki bekleme penceresinin ortamını denetler: ("", "") ya da (neden, açıklama)."""
        esik = min(c.a.tepe, c.b.tepe) - self.ayar.arka_plan_farki_min_db
        m = self._ortanca_db(c.b.sonum_a + 2, n)
        if m is not None and m > esik:
            return "sonra_ses", f"ikinci alkıştan sonra ortam {m:.1f} dBFS (sürekli ses)"
        if self._aday is not None:
            tepe = SESSIZ_DB
            for i in range(self._aday.adim, min(n, self._aday.adim + 3) + 1):
                tepe = max(tepe, self._db(i))
            if tepe >= esik:
                return "ucuncu_vurus", "ikinci alkıştan sonra yeni vuruş başladı"
        return "", ""

    def _ritim_penceresi(self, ilk, ikinci):
        """İki alkışın aralığına göre önce/sonra bekleme süresi (ms)."""
        a = self.ayar
        ar = (ikinci.adim - ilk.adim) * ADIM_MS
        p = a.ritim_kati * ar
        return min(max(p, a.sonra_sessizlik_ms), max(a.ritim_pencere_max_ms, a.sonra_sessizlik_ms))
