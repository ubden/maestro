"""Çift alkış algılayıcısı (sensei/ses/alkis.py): sentetik derlemle kategori oranları, soğukluk, gerekçeler, parça
boyundan bağımsızlık, bytes girdi, sifirla, varsayılan ayar, başarım.

Maestro ajan/ses/algilayici_test.go'nun karşılığı; derlem testler/ses_derlem.py (derlem_test.go'nun karşılığı).
Oran tablosu, red nedenleri ve süreler stderr'e yazılır (-v ile sınama adlarıyla birlikte görünür). Rastgelelik
numpy'ninkidir: Go'dakiyle aynı parçalar üretilmez; oranlar yakın, aynı değil.

Ortam değişkenleri:
  SENSEI_SCIPYSIZ=1           derlem süzgeçleri scipy olmadan (dürtü yanıtı + FFT evrişimi) üretilir
  SENSEI_ALKIS_HASSASIYET     oran tablosunun hassasiyetleri (varsayılan "5,3,8": Go'daki gibi; derlem bir kez
                              üretilir, her hassasiyetle ayrı işlenir). Eşikler yalnız 5'te denetlenir; 5 listede
                              yoksa eşik denetimi atlanır
"""

import collections
import dataclasses
import os
import sys
import time
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import ses_derlem as dr  # noqa: E402
from sensei.ses import alkis as al  # noqa: E402

FS = dr.FS


def yaz(*satirlar):
    for s in satirlar:
        print(s, file=sys.stderr, flush=True)


def akis(ayar, x, aciklama=None, parca=480):
    """Parçayı parca örneklik dilimlerle (varsayılan 30 ms: yakalama paketleri gibi) işler."""
    a = al.AlkisAlgilayici(ayar, aciklama)
    sonuc = []
    for i in range(0, len(x), parca):
        sonuc += a.isle(x[i:i + parca])
    return sonuc


def yerlesim(r, sure, taban_db):
    """Gürültü tabanı (sure sn, RMS taban_db dBFS); olaylar üstüne eklenir."""
    return dr.oda_gurultusu(r, int(sure * FS), taban_db)


def cift_alkis_senaryosu(r, taban_db, seviye_min, seviye_max, dr_db, rt60, aralik):
    x = yerlesim(r, 4, taban_db)
    sev = dr.us(r, seviye_min, seviye_max)
    fark = dr.us(r, -3, 3)
    t1 = 1.2 + dr.us(r, 0, 0.3)
    t2 = t1 + dr.us(r, aralik[0], aralik[1]) / 1000
    dr.ekle(x, dr.alkis(r, sev, dr_db, rt60), int(t1 * FS), 1)
    dr.ekle(x, dr.alkis(r, sev + fark, dr_db, rt60), int(t2 * FS), 1)
    return x, 1


# ------------------------------------------------------------------ kategoriler (algilayici_test.go ile aynı)

Kategori = collections.namedtuple("Kategori", "ad adet uret zorunlu esik")
NORMAL = (200, 600)


def _arkada_konusma(r):
    x, b = cift_alkis_senaryosu(r, -60, -18, -14, -15, 0.4, NORMAL)
    dr.ekle(x, dr.konusma(r, 4, -36), 0, 1)
    return x, b


def _muzik_ustunde(r):
    x, b = cift_alkis_senaryosu(r, -60, -14, -12, -15, 0.4, NORMAL)
    dr.ekle(x, dr.muzik(r, 4, dr.us(r, 90, 140), -20), 0, 1)
    return x, b


def _tek_alkis(r):
    x = yerlesim(r, 3, -60)
    dr.ekle(x, dr.alkis(r, dr.us(r, -30, -10), -15, 0.4), int(1.3 * FS), 1)
    return x, 0


def _uclu(r):
    x = yerlesim(r, 4, -60)
    sev = dr.us(r, -28, -12)
    t = 1.2
    for _ in range(3):
        dr.ekle(x, dr.alkis(r, sev + dr.us(r, -2, 2), -15, 0.4), int(t * FS), 1)
        t += dr.us(r, 250, 400) / 1000
    return x, 0


def _aralik_disi(r):
    ar = (80, 130)
    if r.integers(2) == 0:
        ar = (800, 1000)
    x, _ = cift_alkis_senaryosu(r, -60, -28, -12, -15, 0.4, ar)
    return x, 0


def _konusma(r):
    x = yerlesim(r, 5, -60)
    dr.ekle(x, dr.konusma(r, 3.8, dr.us(r, -30, -15)), int(0.8 * FS), 1)
    return x, 0


def _klavye_surekli(r):
    x = yerlesim(r, 5, -60)
    t = 0.8
    while t < 4.5:
        dr.ekle(x, dr.klavye_tusu(r, dr.us(r, -32, -18)), int(t * FS), 1)
        t += dr.us(r, 0.12, 0.33)
    return x, 0


def _klavye_iki_tus(r):
    x = yerlesim(r, 4, -60)
    sev = dr.us(r, -30, -18)
    t1 = 1.3
    dr.ekle(x, dr.klavye_tusu(r, sev), int(t1 * FS), 1)
    dr.ekle(x, dr.klavye_tusu(r, sev + dr.us(r, -2, 2)), int((t1 + dr.us(r, 0.2, 0.5)) * FS), 1)
    return x, 0


def _kapi(r):
    x = yerlesim(r, 4, -58)
    sev = dr.us(r, -20, -6)
    dr.ekle(x, dr.kapi(r, sev), int(1.2 * FS), 1)
    if r.integers(2) == 0:
        dr.ekle(x, dr.kapi(r, sev + dr.us(r, -3, 3)), int((1.2 + dr.us(r, 0.25, 0.5)) * FS), 1)
    return x, 0


def _muzik(r):
    x = yerlesim(r, 7, -60)
    dr.ekle(x, dr.muzik(r, 6, dr.us(r, 90, 160), dr.us(r, -26, -12)), int(0.6 * FS), 1)
    return x, 0


def kategoriler():
    return [
        Kategori("çift alkış, temiz (taban -60, tepe -30..-10)", 60,
                 lambda r: cift_alkis_senaryosu(r, -60, -30, -10, 0, 0, NORMAL), True, 0.95),
        Kategori("çift alkış, oda yankısı (D/R -15 dB, RT60 0.5 sn)", 60,
                 lambda r: cift_alkis_senaryosu(r, -58, -28, -12, -15, 0.5, NORMAL), True, 0.95),
        Kategori("çift alkış, uzak/yankılı (D/R -8 dB, RT60 0.8 sn)", 40,
                 lambda r: cift_alkis_senaryosu(r, -55, -32, -18, -8, 0.8, NORMAL), False, 0),
        Kategori("çift alkış, SNR ~28 dB (gürültülü oda)", 60,
                 lambda r: cift_alkis_senaryosu(r, -46, -20, -16, -15, 0.4, NORMAL), True, 0.90),
        Kategori("çift alkış, SNR ~20 dB", 40,
                 lambda r: cift_alkis_senaryosu(r, -40, -22, -18, -15, 0.4, NORMAL), False, 0),
        Kategori("çift alkış, arkada konuşma (alkıştan 20 dB düşük)", 40, _arkada_konusma, False, 0),
        Kategori("çift alkış, müzik üstünde (trampetten ~6 dB yüksek)", 30, _muzik_ustunde, False, 0),
        Kategori("tek alkış", 60, _tek_alkis, True, 0.05),
        Kategori("üçlü alkış (250-400 ms arayla)", 60, _uclu, True, 0.05),
        Kategori("aralık dışı çift (80-130 ya da 800-1000 ms)", 40, _aralik_disi, True, 0.05),
        Kategori("konuşma (4 sn, -30..-15 dBFS)", 60, _konusma, True, 0.05),
        Kategori("klavye, sürekli yazma (3-8 tuş/sn)", 60, _klavye_surekli, True, 0.05),
        Kategori("klavye, sessizlikte iki tuş (200-500 ms)", 60, _klavye_iki_tus, True, 0.05),
        Kategori("kapı çarpması / gümbür (tek ve iki)", 40, _kapi, True, 0.05),
        Kategori("müzik: davul + akor (90-160 BPM)", 40, _muzik, True, 0.05),
    ]


def en_cok_nedenler(sayac, n):
    sirali = sorted(sayac.items(), key=lambda kv: (-kv[1], kv[0]))[:n]
    return " ".join(f"{k}:{v}" for k, v in sirali)


def calistir(senaryolar, ayar):
    """Döner: (beklenen, bulunan, yanlış kabul, kaçan, nedenler)."""
    beklenen = bulunan = yanlis = kacan = 0
    nedenler = collections.Counter()

    def say(g):
        if g.asama != "tek":
            nedenler[f"{g.asama}/{g.neden}"] += 1

    for x, b in senaryolar:
        n = len(akis(ayar, x, say))
        beklenen += b
        bulunan += min(n, b)
        yanlis += max(0, n - b)
        kacan += max(0, b - n)
    return beklenen, bulunan, yanlis, kacan, nedenler


class DerlemOranlari(unittest.TestCase):
    def test_oranlar(self):
        hassasiyetler = [int(h) for h in os.environ.get("SENSEI_ALKIS_HASSASIYET", "5,3,8").split(",") if h.strip()]
        ayarlar = {h: al.varsayilan_ayar(h) for h in hassasiyetler}
        satirlar = {h: [] for h in hassasiyetler}
        hatalar = []
        t0 = time.perf_counter()
        uretim = isleme = 0.0
        toplam_sn = 0.0
        for i, k in enumerate(kategoriler()):
            r = np.random.default_rng(1000 + i)
            t = time.perf_counter()
            senaryolar = [k.uret(r) for _ in range(k.adet)]
            uretim += time.perf_counter() - t
            toplam_sn += sum(len(x) for x, _ in senaryolar) / FS
            for h, ayar in ayarlar.items():
                t = time.perf_counter()
                beklenen, bulunan, yanlis, kacan, nedenler = calistir(senaryolar, ayar)
                isleme += time.perf_counter() - t
                oran = f"{bulunan}/{beklenen}" if beklenen else "-"
                satirlar[h].append(f"{k.ad:<52} {k.adet:5d} {oran:>8} {yanlis:8d} {kacan:8d}  "
                                   f"{en_cok_nedenler(nedenler, 3)}")
                if h != 5 or not k.zorunlu:
                    continue
                if beklenen > 0 and (beklenen - kacan) / beklenen < k.esik:
                    hatalar.append(f"{k.ad}: yakalama {(beklenen - kacan) / beklenen:.2f} < {k.esik:.2f}")
                if beklenen == 0 and yanlis / k.adet > k.esik:
                    hatalar.append(f"{k.ad}: yanlış kabul oranı {yanlis / k.adet:.2f} > {k.esik:.2f}")
            del senaryolar
        yaz("", f"derlem süzgeci: {dr.SUZGEC_YOLU}")
        for h in hassasiyetler:
            yaz(f"--- hassasiyet {h} ---",
                f"{'kategori':<52} {'adet':>5} {'yakalama':>8} {'yanlış+':>8} {'kaçan':>8}  en sık red nedenleri",
                *satirlar[h])
        yaz(f"süre: toplam {time.perf_counter() - t0:.1f} sn (üretim {uretim:.1f}, algılama {isleme:.1f}; "
            f"{toplam_sn:.0f} sn ses × {len(hassasiyetler)} hassasiyet)")
        self.assertFalse(hatalar, "\n".join(hatalar))


class Sogukluk(unittest.TestCase):
    def test_bekleme_suresi(self):
        """Ardışık iki çift alkıştan ikincisi bekleme süresinde kalırsa algılanmaz, sonra kalırsa algılanır."""
        r = np.random.default_rng(7)
        x = dr.oda_gurultusu(r, int(8 * FS), -60)

        def yer(sn):
            dr.ekle(x, dr.alkis(r, -15, -15, 0.4), int(sn * FS), 1)
            dr.ekle(x, dr.alkis(r, -15, -15, 0.4), int((sn + 0.3) * FS), 1)

        yer(1.0)
        yer(2.0)          # ilk algılamadan ~0,7 sn sonra: soğuklukta
        yer(5.0)          # soğukluğun dışında
        gerekceler = []
        sonuc = akis(al.varsayilan_ayar(5), x, gerekceler.append)
        self.assertEqual(len(sonuc), 2, [str(a) for a in sonuc])
        self.assertTrue(1.2 <= sonuc[0].zaman_sn <= 1.4 and 5.2 <= sonuc[1].zaman_sn <= 5.4, sonuc)
        self.assertTrue(280 <= sonuc[0].aralik_ms <= 320, sonuc[0])
        self.assertIn("sogukluk", [g.neden for g in gerekceler])


class AciklamaNedenleri(unittest.TestCase):
    def test_kapi_vurus_gerekcesi(self):
        r = np.random.default_rng(9)
        x = dr.oda_gurultusu(r, int(4 * FS), -60)
        dr.ekle(x, dr.kapi(r, -10), int(1.2 * FS), 1)
        g = []
        self.assertEqual(akis(al.varsayilan_ayar(5), x, g.append), [])
        self.assertTrue(g, "kapı sesi için gerekçe gelmedi")
        self.assertEqual(g[0].asama, "vurus", g[0])
        self.assertTrue(g[0].neden and g[0].aciklama, g[0])
        self.assertIsInstance(g[0].ozellik, al.Ozellikler)
        self.assertTrue(1.15 <= g[0].zaman_sn <= 1.25, g[0])
        self.assertIn(g[0].neden, str(g[0]))
        yaz("", f"kapı: {g[0]}")

    def test_tek_alkis_eslesmedi(self):
        r = np.random.default_rng(11)
        x = dr.oda_gurultusu(r, int(5 * FS), -60)
        dr.ekle(x, dr.alkis(r, -18, -15, 0.4), int(1.0 * FS), 1)
        g = []
        self.assertEqual(akis(al.varsayilan_ayar(5), x, g.append), [])
        self.assertEqual([(e.asama, e.neden) for e in g], [("tek", "eslesmedi")])
        self.assertIsNone(g[0].ozellik)

    def test_aday_kanca(self):
        r = np.random.default_rng(12)
        x = dr.oda_gurultusu(r, int(3 * FS), -60)
        dr.ekle(x, dr.alkis(r, -18, -15, 0.4), int(1.0 * FS), 1)
        a = al.AlkisAlgilayici()
        kayit = []
        a.aday_kanca = lambda o, alkis_mi: kayit.append((o, alkis_mi))
        a.isle(x)
        self.assertEqual(len(kayit), 1)
        o, alkis_mi = kayit[0]
        self.assertTrue(alkis_mi, str(o))
        self.assertGreater(o.snr_db, 30)


def karisik_sinyal(tohum=21):
    """6,5 sn: çift alkış, tuş, konuşma, çift alkış, kapı (algılama, vuruş ve çift gerekçeleri doğuran karışım)."""
    r = np.random.default_rng(tohum)
    x = dr.oda_gurultusu(r, int(6.5 * FS), -58)
    dr.ekle(x, dr.alkis(r, -16, -15, 0.4), int(1.0 * FS), 1)
    dr.ekle(x, dr.alkis(r, -17, -15, 0.4), int(1.35 * FS), 1)
    dr.ekle(x, dr.klavye_tusu(r, -24), int(2.3 * FS), 1)
    dr.ekle(x, dr.konusma(r, 0.7, -30), int(2.6 * FS), 1)
    dr.ekle(x, dr.alkis(r, -14, -15, 0.4), int(4.0 * FS), 1)
    dr.ekle(x, dr.alkis(r, -15, -15, 0.4), int(4.3 * FS), 1)
    dr.ekle(x, dr.kapi(r, -12), int(5.6 * FS), 1)
    return x


def parcali(x, boylar, girdi=lambda p: p):
    """x'i verilen boylarla (döngüsel) parçalayıp işler. Döner: (algılamalar, gerekçeler, algılayıcı)."""
    g = []
    a = al.AlkisAlgilayici(al.varsayilan_ayar(5), g.append)
    sonuc = []
    i = j = 0
    while i < len(x):
        n = boylar[j % len(boylar)]
        sonuc += a.isle(girdi(x[i:i + n]))
        i += n
        j += 1
    return sonuc, g, a


class ParcaBoyu(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.x = karisik_sinyal()
        cls.temel = parcali(cls.x, [480])

    def test_temel_sinyal_anlamli(self):
        sonuc, g, a = self.temel
        self.assertEqual(len(sonuc), 2, [str(s) for s in sonuc])
        asamalar = {e.asama for e in g}
        self.assertIn("vurus", asamalar)
        self.assertAlmostEqual(a.zaman_sn, len(self.x) / FS)

    def test_boylar(self):
        sonuc0, g0, _ = self.temel
        rr = np.random.default_rng(5)
        duzensiz = [int(v) for v in rr.integers(1, 3000, 400)]
        for ad, boylar in (("1", [1]), ("512", [512]), ("4000", [4000]), ("tek parça", [len(self.x)]),
                           ("düzensiz 1-3000", duzensiz), ("7 ve 9001", [7, 9001])):
            with self.subTest(parca=ad):
                t = time.perf_counter()
                sonuc, g, a = parcali(self.x, boylar)
                if ad == "1":
                    yaz("", f"tek örneklik parçalar: {len(self.x) / FS:.1f} sn ses {time.perf_counter() - t:.2f} sn")
                self.assertEqual(sonuc, sonuc0)
                self.assertEqual(g, g0)
                self.assertEqual(a.taban_dbfs, self.temel[2].taban_dbfs)
                self.assertEqual(a.seviye_dbfs(), self.temel[2].seviye_dbfs())


class BaytGirdi(unittest.TestCase):
    def test_s16le(self):
        x = karisik_sinyal(22)
        q = np.clip(np.round(x * 32768), -32768, 32767).astype("<i2")
        beklenen = parcali(q.astype(np.float64) / 32768, [480])
        self.assertTrue(beklenen[0], "sinyalde algılama yok")
        pcm = q.tobytes()
        for ad, girdi in (("bytes", bytes), ("bytearray", bytearray), ("memoryview", memoryview)):
            with self.subTest(tur=ad):
                b = np.frombuffer(pcm, dtype=np.uint8)
                # 1001 bayt: parçalar tek sayıda bayt; örnekler parça sınırında bölünür
                sonuc, g, a = parcali(b, [1001, 64, 3], lambda p: girdi(p.tobytes()))
                self.assertEqual(sonuc, beklenen[0])
                self.assertEqual(g, beklenen[1])
                self.assertAlmostEqual(a.zaman_sn, len(q) / FS)

    def test_int16_dizisi(self):
        q = np.clip(np.round(karisik_sinyal(22) * 32768), -32768, 32767).astype(np.int16)
        self.assertEqual(parcali(q, [512])[0], parcali(q.astype(np.float64) / 32768, [512])[0])


class Sifirla(unittest.TestCase):
    def test_sifirla(self):
        x = karisik_sinyal()
        g = []
        a = al.AlkisAlgilayici(None, g.append)
        ilk = []
        for i in range(0, len(x), 512):
            ilk += a.isle(x[i:i + 512])
        self.assertTrue(ilk)
        self.assertGreater(a.zaman_sn, 6)
        self.assertGreater(a.taban_dbfs, -80)
        a.sifirla()
        self.assertEqual(a.zaman_sn, 0)
        self.assertEqual(a.taban_dbfs, al.SESSIZ_DB)
        self.assertEqual(a.seviye_dbfs(), al.SESSIZ_DB)
        self.assertEqual(a.ayar, al.varsayilan_ayar(5))
        n = len(g)
        ikinci = []
        for i in range(0, len(x), 512):
            ikinci += a.isle(x[i:i + 512])
        self.assertEqual(ikinci, ilk)                 # sıfırlanmış algılayıcı baştan aynı sonucu verir
        self.assertEqual(g[n:], g[:n])                # açıklama geri çağrısı korundu

    def test_seviye_ve_taban(self):
        r = np.random.default_rng(3)
        a = al.AlkisAlgilayici()
        self.assertEqual(a.taban_dbfs, al.SESSIZ_DB)
        a.isle(dr.oda_gurultusu(r, int(0.1 * FS), -50))
        self.assertEqual(a.taban_dbfs, al.SESSIZ_DB)  # ısınma (200 ms) bitmedi
        a.isle(dr.oda_gurultusu(r, int(1.9 * FS), -50))
        self.assertAlmostEqual(a.seviye_dbfs(), -50, delta=1.5)
        self.assertTrue(-56 < a.taban_dbfs < -49, a.taban_dbfs)
        self.assertAlmostEqual(a.zaman_sn, 2.0)
        a.isle(np.zeros(int(0.2 * FS)))
        self.assertAlmostEqual(a.seviye_dbfs(), al.SESSIZ_DB, places=6)


class VarsayilanAyar(unittest.TestCase):
    def test_hassasiyet_kirpma(self):
        self.assertEqual(al.varsayilan_ayar(0).hassasiyet, 5)
        self.assertEqual(al.varsayilan_ayar().hassasiyet, 5)
        self.assertEqual(al.varsayilan_ayar(99).hassasiyet, 10)
        self.assertEqual(al.varsayilan_ayar(-3).hassasiyet, 1)
        self.assertEqual(al.varsayilan_ayar(0), al.varsayilan_ayar(5))
        self.assertEqual(al.AlkisAlgilayici().ayar, al.varsayilan_ayar(5))

    def test_esiklerin_yonu(self):
        a1, a5, a10 = al.varsayilan_ayar(1), al.varsayilan_ayar(5), al.varsayilan_ayar(10)
        for alan in ("snr_min_db", "mutlak_min_dbfs", "yukselis_min_db", "kuyruk_farki_min_db",
                     "arka_plan_farki_min_db"):
            with self.subTest(alan=alan):          # hassasiyetle düşer (kolay tetiklenir)
                self.assertGreater(getattr(a1, alan), getattr(a5, alan))
                self.assertGreater(getattr(a5, alan), getattr(a10, alan))
        for alan in ("sonum_max_ms", "alcak_oran_max", "merkez_max_hz", "seviye_farki_max_db"):
            with self.subTest(alan=alan):          # hassasiyetle büyür
                self.assertLess(getattr(a1, alan), getattr(a5, alan))
                self.assertLess(getattr(a5, alan), getattr(a10, alan))

    def test_go_formulleri(self):
        a1, a10 = al.varsayilan_ayar(1), al.varsayilan_ayar(10)
        self.assertEqual((a1.snr_min_db, a10.snr_min_db), (28, 16))
        self.assertEqual((a1.mutlak_min_dbfs, a10.mutlak_min_dbfs), (-32, -50))
        self.assertEqual((a1.seviye_farki_max_db, a10.seviye_farki_max_db), (9, 14))
        self.assertAlmostEqual(al.varsayilan_ayar(5).seviye_farki_max_db, 9 + 5 * 4 / 9)
        self.assertEqual((a1.sonum_max_ms, a10.sonum_max_ms), (45, 80))
        self.assertEqual(a10.merkez_max_hz, 3600)
        self.assertEqual((a1.aralik_min_ms, a1.aralik_max_ms, a1.sogukluk_ms), (150, 700, 1500))

    def test_ayar_degistirilebilir(self):
        """Tek eşik değiştirilince davranış değişir: aralık üst sınırı 250 ms'ye inince 300 ms'lik çift kaçar."""
        x = karisik_sinyal()
        self.assertEqual(len(akis(al.varsayilan_ayar(5), x)), 2)
        dar = dataclasses.replace(al.varsayilan_ayar(5), aralik_max_ms=250)
        self.assertEqual(akis(dar, x), [])


class Basarim(unittest.TestCase):
    def test_bir_saniye(self):
        """1 sn ses < 0,1 sn işlem (hedef Pi 5'te ~50 ms). Karışım: konuşma, klavye, müzik, alkışlar."""
        r = np.random.default_rng(31)
        x = dr.oda_gurultusu(r, int(12 * FS), -55)
        dr.ekle(x, dr.konusma(r, 3, -25), int(0.5 * FS), 1)
        t = 4.0
        while t < 6.5:
            dr.ekle(x, dr.klavye_tusu(r, dr.us(r, -30, -20)), int(t * FS), 1)
            t += dr.us(r, 0.12, 0.3)
        dr.ekle(x, dr.muzik(r, 3, 120, -20), int(7 * FS), 1)
        for t in (10.2, 10.5):
            dr.ekle(x, dr.alkis(r, -15, -15, 0.4), int(t * FS), 1)
        sure = len(x) / FS
        olcum = {}
        for parca in (512, 480, len(x)):
            enaz = float("inf")
            for _ in range(3):
                a = al.AlkisAlgilayici()
                t0 = time.perf_counter()
                for i in range(0, len(x), parca):
                    a.isle(x[i:i + parca])
                enaz = min(enaz, time.perf_counter() - t0)
            olcum[parca] = enaz / sure
        yaz("", "başarım (1 sn ses başına, en iyi 3 ölçüm): " + ", ".join(
            f"{'tek parça' if p == len(x) else f'{p} örneklik parça'} {v * 1000:.1f} ms" for p, v in olcum.items()))
        self.assertLess(olcum[512], 0.1)
        self.assertLess(olcum[480], 0.1)


if __name__ == "__main__":
    unittest.main()
