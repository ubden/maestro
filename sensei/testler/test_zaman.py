"""Kalıcı zamanlayıcı/alarm: ayrıştırma, SQLite kalıcılığı (yeniden başlatma benzetimi), kaçırma politikaları,
idempotent ateşleme, saat ileri/geri alınması, saat eşitlenmesini bekleme, saat dilimi değişimi, komut satırı.

Saatler enjekte edilir (Saat sınıfı: duvar ve monotonik ayrı ilerler). Çalıştırma: python3 -m unittest testler.test_zaman
"""

import os
import sys
import tempfile
import time
import unittest
from datetime import datetime
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sensei.zaman import ayristir as ay  # noqa: E402
from sensei.zaman import yonetici as yn  # noqa: E402
from sensei.zaman.depo import Depo, ates_kimligi  # noqa: E402
from sensei.zaman import __main__ as zk  # noqa: E402


class Saat:
    """Duvar saati (epoch) ve monotonik saat; ilerle() ikisini birlikte, atla() yalnız duvarı oynatır."""

    def __init__(self, duvar=None):
        self.duvar = duvar if duvar is not None else time.mktime((2026, 12, 1, 21, 0, 0, 0, 0, -1))
        self.m = 1000.0

    def __call__(self):
        return self.duvar

    def mono(self):
        return self.m

    def ilerle(self, sn):
        self.duvar += sn
        self.m += sn

    def atla(self, sn):
        self.duvar += sn


class Ayristirma(unittest.TestCase):
    def test_sure(self):
        ornek = {"10 dakika": 600, "10dk": 600, "10 dk": 600, "1 saat 30 dk": 5400, "1sa30dk": 5400,
                 "yarım saat": 1800, "Yarım Saat": 1800, "çeyrek saat": 900, "1,5 saat": 5400, "1.5 saat": 5400,
                 "bir buçuk saat": 5400, "1 saat buçuk": 5400, "on beş dakika": 900, "yirmi beş dk": 1500,
                 "90 sn": 90, "2 saniye": 2, "45s": 45, "1h": 3600, "10": 600, "1 saat 30": 5400,
                 "2 dakika 30": 150, "iki saat": 7200, "10 dakikalık": 600, "10dk'lık": 600, "üç dakika": 180,
                 "1 SAAT": 3600, "DAKİKA": 60}
        for metin, sn in ornek.items():
            with self.subTest(metin=metin):
                self.assertEqual(ay.sure_coz(metin), sn)

    def test_sure_hatali(self):
        for metin in ("", "  ", "çay", "10 20", "buçuk", "0", "0 dk", "nan", "inf dakika", "-5 dk", "10 lira"):
            with self.subTest(metin=metin):
                with self.assertRaises(ValueError):
                    ay.sure_coz(metin)

    def test_saat(self):
        ornek = {"07:30": (7, 30, 0), "7:30": (7, 30, 0), "7.30": (7, 30, 0), "7": (7, 0, 0), "saat 7": (7, 0, 0),
                 "7'de": (7, 0, 0), "yedi": (7, 0, 0), "yedi buçuk": (7, 30, 0), "sabah 7": (7, 0, 0),
                 "öğlen 1": (13, 0, 0), "öğleden sonra 3": (15, 0, 0), "akşam 8": (20, 0, 0), "gece 11": (23, 0, 0),
                 "gece 1": (1, 0, 0), "gece 12": (0, 0, 0), "yarın 07:00": (7, 0, 1), "bugün 18:00": (18, 0, 0),
                 "on bir": (11, 0, 0), "akşam on bir": (23, 0, 0), "24:00": (0, 0, 0), "23:59": (23, 59, 0),
                 "Yarın sabah 6:45": (6, 45, 1)}
        for metin, beklenen in ornek.items():
            with self.subTest(metin=metin):
                self.assertEqual(ay.saat_coz(metin), beklenen)

    def test_saat_hatali(self):
        for metin in ("", "25:00", "7:60", "sabah", "kahvaltı", "12:5x", "24:30"):
            with self.subTest(metin=metin):
                with self.assertRaises(ValueError):
                    ay.saat_coz(metin)

    def test_tekrar(self):
        ornek = {"": "yok", "yok": "yok", "her gün": "gunluk", "günlük": "gunluk", "hafta içi": "hafta_ici",
                 "hafta_ici": "hafta_ici", "Hafta Sonu": "hafta_sonu", "haftalık": "haftalik",
                 "pzt,çar,cum": "gunler:0,2,4", "pazartesi ve çarşamba": "gunler:0,2", "Pazar": "gunler:6",
                 "gunler:4,1": "gunler:1,4"}
        for metin, beklenen in ornek.items():
            with self.subTest(metin=metin):
                self.assertEqual(ay.tekrar_coz(metin), beklenen)
        with self.assertRaises(ValueError):
            ay.tekrar_coz("her ay")
        self.assertEqual(ay.tekrar_gunleri("hafta_ici"), {0, 1, 2, 3, 4})
        self.assertIsNone(ay.tekrar_gunleri("yok"))
        self.assertEqual(ay.tekrar_adi("gunler:0,4"), "Pzt,Cum")

    def test_metinler(self):
        self.assertEqual(ay.sure_metni(5400), "1 sa 30 dk")
        self.assertEqual(ay.sure_metni(45), "45 sn")
        self.assertEqual(ay.geri_sayim(581.2), "09:42")
        self.assertEqual(ay.geri_sayim(3725), "1:02:05")
        self.assertEqual(ay.geri_sayim(-3), "00:00")


class Temel(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        self.yol = os.path.join(self.d.name, "zaman.db")
        self.s = Saat()
        self.kayitlar = []
        self.esit = True
        self.depolar = []

    def tearDown(self):
        for d in self.depolar:
            d.kapat()
        self.d.cleanup()

    def yonetici(self, **ek):
        depo = Depo(self.yol, saat=self.s)
        self.depolar.append(depo)
        ayar = dict(saat=self.s, mono=self.s.mono, esitlendi=lambda: self.esit, kayit=self.kayitlar.append,
                    tzset=lambda: None)
        ayar.update(ek)
        return yn.ZamanYoneticisi(depo, **ayar)

    @staticmethod
    def olaylar(z, ad=None):
        o = z.adim()
        return [x for x in o if ad is None or x["olay"] == ad]


class Zamanlayici(Temel):
    def test_kur_ve_cal(self):
        z = self.yonetici()
        k = z.kur_zamanlayici(600, "çay", "maestro")
        self.assertEqual(k.tur, "zamanlayici")
        self.assertEqual(self.olaylar(z), [])
        self.s.ilerle(599)
        self.assertEqual(self.olaylar(z), [])
        self.assertAlmostEqual(z.etkin_zamanlayicilar()[0][1], 1.0)
        self.s.ilerle(1)
        cal = self.olaylar(z, "cal")
        self.assertEqual(len(cal), 1)
        self.assertEqual(cal[0]["kayit"].etiket, "çay")
        self.assertEqual(cal[0]["ates_id"], ates_kimligi(k.id, k.sonraki_utc))
        self.assertEqual(z.liste(), [])                       # tek seferlik: bitti
        self.assertEqual(self.olaylar(z), [])                 # yinelenmez
        self.assertTrue(z.cal_bitti(cal[0]["ates_id"], "sustu"))
        self.assertEqual(z.depo.al(k.id).durum, "bitti")

    def test_iki_dakika_dokunulmazsa_kacti(self):
        z = self.yonetici()
        k = z.kur_zamanlayici(5)
        self.s.ilerle(5)
        cal = self.olaylar(z, "cal")[0]
        z.cal_bitti(cal["ates_id"], "zaman_asimi")
        self.assertEqual(z.depo.al(k.id).durum, "kacti")
        self.assertEqual(z.depo.ates_al(cal["ates_id"])["sonuc"], "zaman_asimi")

    def test_gecersiz(self):
        z = self.yonetici()
        for sure in (0, -5, 25 * 3600, float("nan"), True, "10"):
            with self.subTest(sure=sure):
                with self.assertRaises(ValueError):
                    z.kur_zamanlayici(sure)
        with self.assertRaises(ValueError):
            z.kur_zamanlayici(60, "a" * 41)
        with self.assertRaises(ValueError):
            z.kur_zamanlayici(60, "çay\nkahve")

    def test_sinir(self):
        z = self.yonetici()
        for _ in range(yn.EN_COK_BEKLEYEN):
            z.kur_zamanlayici(3600)
        with self.assertRaises(ValueError):
            z.kur_zamanlayici(3600)

    def test_iptal(self):
        z = self.yonetici()
        a = z.kur_zamanlayici(60, "a")
        z.kur_zamanlayici(120, "b")
        self.assertEqual(z.iptal(a.id), [a.id])
        self.assertEqual([k["etiket"] for k in z.liste()], ["b"])
        self.assertEqual(z.iptal(a.id), [])
        self.assertEqual(len(z.iptal()), 1)
        self.s.ilerle(200)
        self.assertEqual(self.olaylar(z), [])


class Kalicilik(Temel):
    def test_yeniden_baslatma_sonrasi_calar(self):
        z = self.yonetici()
        k = z.kur_zamanlayici(600, "çay")
        z.depo.kapat()
        self.s.ilerle(300)                                    # servis kapalıyken zaman geçti
        z2 = self.yonetici()
        self.assertEqual([x["etiket"] for x in z2.liste()], ["çay"])
        self.assertAlmostEqual(z2.liste()[0]["kalan_sn"], 300, delta=0.01)
        self.s.ilerle(299)
        self.assertEqual(self.olaylar(z2, "cal"), [])
        self.s.ilerle(1)
        self.assertEqual([o["kayit"].id for o in self.olaylar(z2, "cal")], [k.id])

    def test_kapaliyken_az_kactiysa_gec_calar_cok_kactiysa_kacti(self):
        z = self.yonetici()
        a = z.kur_zamanlayici(60, "az")
        b = z.kur_zamanlayici(60, "çok")
        z.depo.kapat()
        self.s.ilerle(60 + 30)                                # ikisi de 30 sn önce bitti
        z2 = self.yonetici()
        z2.depo.guncelle(b.id, sonraki_utc=self.s() - 3600)  # biri 1 saat önce bitmiş olsun
        z2._yenile()
        olay = z2.adim()
        cal = [o for o in olay if o["olay"] == "cal"]
        kacti = [o for o in olay if o["olay"] == "kacti"]
        self.assertEqual([o["kayit"].id for o in cal], [a.id])
        self.assertAlmostEqual(cal[0]["gec_sn"], 30, delta=0.01)
        self.assertEqual([o["kayit"].id for o in kacti], [b.id])
        self.assertEqual(z2.depo.al(b.id).durum, "kacti")

    def test_calarken_yeniden_baslarsa_kalan_sureyle_calar(self):
        z = self.yonetici()
        k = z.kur_zamanlayici(10, "çay")
        self.s.ilerle(10)
        ates = self.olaylar(z, "cal")[0]["ates_id"]
        z.depo.kapat()
        self.s.ilerle(30)                                     # bekçi yeniden başlattı
        z2 = self.yonetici()
        cal = self.olaylar(z2, "cal")
        self.assertEqual(len(cal), 1)
        self.assertTrue(cal[0]["yeniden"])
        self.assertEqual(cal[0]["ates_id"], ates)
        self.assertAlmostEqual(cal[0]["kalan_sn"], yn.CAL_SN - 30, delta=0.01)
        self.assertEqual(z2.depo.ates_sayisi(k.id), 1)
        z2.depo.kapat()
        self.s.ilerle(200)                                    # çalma süresi geçti: yeniden çalmaz, kaçtı olur
        z3 = self.yonetici()
        self.assertEqual(self.olaylar(z3, "cal"), [])
        self.assertEqual(z3.depo.ates_al(ates)["sonuc"], "zaman_asimi")


class Idempotent(Temel):
    def test_ayni_an_iki_kez_ateslenmez(self):
        z = self.yonetici()
        k = z.kur_zamanlayici(5)
        self.assertIsNotNone(z.depo.ates(k, k.sonraki_utc, "caliyor"))
        self.assertIsNone(z.depo.ates(k, k.sonraki_utc, "caliyor"))
        self.assertEqual(z.depo.ates_sayisi(k.id), 1)

    def test_iki_yonetici_ayni_veritabani(self):
        z1 = self.yonetici()
        k = z1.kur_alarm(21, 5)
        z2 = self.yonetici()
        self.s.ilerle(5 * 60)
        o1, o2 = self.olaylar(z1, "cal"), self.olaylar(z2, "cal")
        self.assertEqual(len(o1) + len(o2), 1)
        self.assertEqual(z1.depo.ates_sayisi(k.id), 1)


class Alarm(Temel):
    def test_tek_seferlik_ve_yarin(self):
        z = self.yonetici()                                   # şimdi 21:00
        a = z.kur_alarm(20, 0)                                # geçmiş: yarın 20:00
        self.assertEqual(datetime.fromtimestamp(a.sonraki_utc).strftime("%d %H:%M"), "02 20:00")
        b = z.kur_alarm(22, 30)
        self.assertEqual(datetime.fromtimestamp(b.sonraki_utc).strftime("%d %H:%M"), "01 22:30")
        c = z.kur_alarm(22, 30, gun_ofset=1)
        self.assertEqual(datetime.fromtimestamp(c.sonraki_utc).strftime("%d %H:%M"), "02 22:30")
        self.assertEqual(a.yerel, "2026-12-02T20:00")

    def test_hafta_ici_tekrar(self):
        z = self.yonetici()                                   # 1 Aralık 2026 salı 21:00
        k = z.kur_alarm(7, 0, "hafta_ici", "uyan")
        gunler = []
        for _ in range(6):
            sonraki = z.depo.al(k.id).sonraki_utc
            gunler.append(datetime.fromtimestamp(sonraki).strftime("%a %d %H:%M"))
            self.s.ilerle(sonraki - self.s())
            cal = self.olaylar(z, "cal")
            self.assertEqual(len(cal), 1)
            z.cal_bitti(cal[0]["ates_id"], "sustu")
        self.assertEqual([g.split()[1] for g in gunler], ["02", "03", "04", "07", "08", "09"])
        self.assertEqual(z.depo.al(k.id).durum, "bekliyor")

    def test_haftalik_ilk_gune_baglanir(self):
        z = self.yonetici()
        k = z.kur_alarm(9, 0, "haftalik")
        self.assertEqual(k.tekrar, "gunler:2")                # yarın çarşamba
        self.assertEqual(ay.tekrar_adi(k.tekrar), "Çar")

    def test_kacirma_10_dk_icinde_calar_eskisi_bildirilir(self):
        z = self.yonetici()
        a = z.kur_alarm(21, 30)
        b = z.kur_alarm(21, 45)
        z.depo.kapat()
        self.s.ilerle(60 * 50)                                # 21:50: a 20 dk, b 5 dk önce kaçtı
        z2 = self.yonetici()
        olay = z2.adim()
        self.assertEqual([(o["olay"], o["kayit"].id) for o in olay], [("kacti", a.id), ("cal", b.id)])
        self.assertAlmostEqual(olay[1]["gec_sn"], 300, delta=0.01)

    def test_yakala_eski_kaciti_da_calar(self):
        z = self.yonetici()
        a = z.kur_alarm(21, 30, kacirma="yakala")
        z.depo.kapat()
        self.s.ilerle(3 * 3600)
        z2 = self.yonetici()
        self.assertEqual([o["kayit"].id for o in self.olaylar(z2, "cal")], [a.id])

    def test_hatirlatma_varsayilan_yakala(self):
        z = self.yonetici()
        h = z.kur_alarm(21, 10, tur="hatirlatma", etiket="ilaç")
        self.assertEqual(h.kacirma, "yakala")
        z.depo.kapat()
        self.s.ilerle(2 * 3600)
        z2 = self.yonetici()
        self.assertEqual([o["kayit"].etiket for o in self.olaylar(z2, "cal")], ["ilaç"])

    def test_tekrarli_cok_kactiysa_bir_kez_bildirilir_ve_ilerler(self):
        z = self.yonetici()
        k = z.kur_alarm(7, 0, "gunluk")
        z.depo.kapat()
        self.s.ilerle(3 * 86400)                              # 3 gün kapalı
        z2 = self.yonetici()
        olay = z2.adim()
        self.assertEqual([o["olay"] for o in olay], ["kacti"])
        sonraki = z2.depo.al(k.id).sonraki_utc
        self.assertGreater(sonraki, self.s())
        self.assertEqual(datetime.fromtimestamp(sonraki).strftime("%H:%M"), "07:00")
        self.assertEqual(self.olaylar(z2), [])


class SaatOynamasi(Temel):
    def test_ileri_alinca_zamanlayici_suresi_korunur(self):
        z = self.yonetici()
        k = z.kur_zamanlayici(600)
        self.s.ilerle(100)
        self.s.atla(3600)                                     # NTP saati 1 saat ileri aldı
        self.assertEqual(self.olaylar(z), [])                 # çalmaz: 500 sn kaldı
        self.assertEqual(z.sicramalar, 1)
        self.assertAlmostEqual(z.depo.al(k.id).sonraki_utc, self.s() + 500, delta=0.01)
        self.s.ilerle(499)
        self.assertEqual(self.olaylar(z), [])
        self.s.ilerle(1)
        self.assertEqual(len(self.olaylar(z, "cal")), 1)

    def test_geri_alinca_zamanlayici_gecikmez(self):
        z = self.yonetici()
        z.kur_zamanlayici(600)
        self.s.ilerle(100)
        self.s.atla(-3600)
        self.s.ilerle(500)
        self.assertEqual(len(self.olaylar(z, "cal")), 1)

    def test_geri_alinca_alarm_iki_kez_calmaz(self):
        z = self.yonetici()
        k = z.kur_alarm(21, 10, "gunluk")
        self.s.ilerle(600)
        cal = self.olaylar(z, "cal")
        self.assertEqual(len(cal), 1)
        z.cal_bitti(cal[0]["ates_id"], "sustu")
        self.s.atla(-900)                                     # saat 20:55'e geri alındı
        for _ in range(20):
            self.s.ilerle(60)
            self.assertEqual(self.olaylar(z, "cal"), [])
        self.assertEqual(z.depo.ates_sayisi(k.id), 1)

    def test_ileri_alinca_gecilen_alarm_kacirma_kuralina_girer(self):
        z = self.yonetici()
        a = z.kur_alarm(21, 5)                                # 5 dk sonra
        b = z.kur_alarm(21, 30)
        self.s.atla(40 * 60)                                  # saat 21:40'a atladı
        olay = z.adim()
        self.assertEqual([(o["olay"], o["kayit"].id) for o in olay], [("kacti", a.id), ("cal", b.id)])

    def test_yavas_kayma_sicrama_sayilmaz(self):
        z = self.yonetici()
        for _ in range(100):
            self.s.ilerle(1)
            self.s.atla(0.1)
            z.adim()
        self.assertEqual(z.sicramalar, 0)


class Esitleme(Temel):
    def test_esitlenene_kadar_yuklenen_kayitlar_bekler(self):
        z = self.yonetici()
        a = z.kur_alarm(21, 1)
        z.depo.kapat()
        self.s.ilerle(120)
        self.esit = False
        z2 = self.yonetici(bekleme_sn=90)
        yeni = z2.kur_zamanlayici(10)                         # bu süreçte kurulan: monotonik, beklemez
        self.s.ilerle(10)
        olay = z2.adim()
        self.assertEqual([o["kayit"].id for o in olay if o["olay"] == "cal"], [yeni.id])
        self.assertFalse(z2.hazir)
        self.s.ilerle(5)
        self.esit = True
        olay = z2.adim()
        self.assertTrue(z2.hazir)
        self.assertEqual(z2.esitleme, "esitlendi")
        self.assertEqual([o["kayit"].id for o in olay if o["olay"] == "cal"], [a.id])

    def test_esitlenmezse_bekleme_sonunda_islenir(self):
        self.esit = False
        z = self.yonetici(bekleme_sn=30)
        a = z.kur_alarm(21, 0, gun_ofset=1)
        z.depo.guncelle(a.id, sonraki_utc=self.s() - 1)
        z._yenile()
        self.assertEqual(self.olaylar(z, "cal"), [])
        self.s.ilerle(31)
        olay = z.adim()
        self.assertEqual(z.esitleme, "beklenmedi")
        self.assertIn("bilgi", [o["olay"] for o in olay])
        self.assertEqual([o["kayit"].id for o in olay if o["olay"] == "cal"], [a.id])


@unittest.skipUnless(hasattr(time, "tzset"), "time.tzset gerekir")
class SaatDilimi(Temel):
    def setUp(self):
        super().setUp()
        self.eski_tz = os.environ.get("TZ")

    def tearDown(self):
        if self.eski_tz is None:
            os.environ.pop("TZ", None)
        else:
            os.environ["TZ"] = self.eski_tz
        time.tzset()
        super().tearDown()

    def test_saat_dilimi_degisince_alarm_yerel_saatte_kalir(self):
        os.environ["TZ"] = "Europe/Berlin"
        time.tzset()
        self.s = Saat(time.mktime((2026, 12, 1, 21, 0, 0, 0, 0, -1)))
        z = self.yonetici(tzset=time.tzset)
        k = z.kur_alarm(7, 0, "gunluk")
        t = z.kur_alarm(8, 0)
        sayac = z.kur_zamanlayici(3600)
        eski = z.depo.al(k.id).sonraki_utc
        os.environ["TZ"] = "Europe/Istanbul"
        time.tzset()
        self.assertTrue(z.tz_yenile())
        yeni = z.depo.al(k.id).sonraki_utc
        self.assertAlmostEqual(eski - yeni, 2 * 3600, delta=1)
        self.assertEqual(time.strftime("%H:%M", time.localtime(yeni)), "07:00")
        self.assertEqual(time.strftime("%H:%M", time.localtime(z.depo.al(t.id).sonraki_utc)), "08:00")
        self.assertAlmostEqual(z.depo.al(sayac.id).sonraki_utc, self.s() + 3600, delta=0.01)
        self.assertFalse(z.tz_yenile())

    def test_yaz_saati_gecisinde_alarm_yerel_saatte(self):
        os.environ["TZ"] = "Europe/Berlin"
        time.tzset()
        self.s = Saat(time.mktime((2027, 3, 27, 12, 0, 0, 0, 0, -1)))   # 28 Mart 2027 yaz saatine geçiş
        z = self.yonetici()
        k = z.kur_alarm(7, 0, "gunluk")
        anlar = []
        for _ in range(3):
            sonraki = z.depo.al(k.id).sonraki_utc
            anlar.append(time.strftime("%d %H:%M %Z", time.localtime(sonraki)))
            self.s.ilerle(sonraki - self.s())
            z.adim()
        self.assertEqual(anlar, ["28 07:00 CEST", "29 07:00 CEST", "30 07:00 CEST"])


class Temizlik(Temel):
    def test_eski_kayitlar_silinir(self):
        z = self.yonetici()
        k = z.kur_zamanlayici(5)
        self.s.ilerle(5)
        z.cal_bitti(self.olaylar(z, "cal")[0]["ates_id"], "sustu")
        self.s.ilerle(31 * 86400)
        self.assertEqual(z.depo.temizle(), (1, 1))
        self.assertIsNone(z.depo.al(k.id))

    def test_dosya_izni(self):
        self.yonetici()
        self.assertEqual(os.stat(self.yol).st_mode & 0o777, 0o600)


class KomutSatiri(unittest.TestCase):
    def ayristir(self, *argv):
        return zk.istek(zk._ayristirici().parse_args(list(argv)))

    def test_istekler(self):
        self.assertEqual(self.ayristir("kur", "--sure", "10dk", "--etiket", "çay"),
                         {"islem": "kur", "sure_sn": 600, "etiket": "çay", "kacirma": None, "olusturan": "elle"})
        a = self.ayristir("alarm", "--saat", "07:00", "--tekrar", "hafta içi", "--olusturan", "maestro")
        self.assertEqual((a["saat"], a["dakika"], a["gun"], a["tekrar"], a["tur"]), (7, 0, 0, "hafta_ici", "alarm"))
        h = self.ayristir("hatirlat", "--sure", "yarım saat", "--etiket", "ilaç")
        self.assertEqual((h["islem"], h["tur"], h["sure_sn"], h["kacirma"]), ("kur", "hatirlatma", 1800, "yakala"))
        self.assertEqual(self.ayristir("iptal", "hepsi"), {"islem": "iptal", "hepsi": True})
        self.assertEqual(self.ayristir("iptal", "#3"), {"islem": "iptal", "kimlik": 3})
        self.assertEqual(self.ayristir("sustur"), {"islem": "sustur"})
        for argv in (("kur", "--sure", "çay"), ("alarm", "--saat", "25:00"), ("iptal", "x"),
                     ("hatirlat", "--sure", "10dk", "--tekrar", "gunluk")):
            with self.subTest(argv=argv):
                with self.assertRaises(ValueError):
                    self.ayristir(*argv)

    def calistir(self, argv, cevap):
        cikti = []
        with mock.patch("sensei.denetim.gonder", side_effect=cevap if callable(cevap) else (lambda s: cevap)), \
                mock.patch("builtins.print", side_effect=lambda *a, **k: cikti.append(" ".join(map(str, a)))):
            with self.assertRaises(SystemExit) as c:
                zk.main(argv)
        return c.exception.code, cikti

    def test_cikis_kodlari(self):
        import json
        kayit = {"id": 3, "tur": "zamanlayici", "etiket": "çay", "sure_sn": 600, "sonraki_utc": time.time() + 600,
                 "tekrar_adi": "bir kez", "kalan_sn": 600}
        kod, cikti = self.calistir(["kur", "--sure", "10dk", "--etiket", "çay", "--json"],
                                   json.dumps({"tamam": True, "kayit": kayit}))
        self.assertEqual(kod, 0)
        j = json.loads(cikti[0])
        self.assertEqual((j["kod"], j["kayit"]["id"]), (0, 3))
        kod, cikti = self.calistir(["kur", "--sure", "10dk"], json.dumps({"tamam": True, "kayit": kayit}))
        self.assertIn("Zamanlayıcı #3 kuruldu: 10 dk (çay)", cikti[0])
        self.assertEqual(self.calistir(["kur", "--sure", "çay"], "")[0], 2)
        self.assertEqual(self.calistir(["iptal", "9"], json.dumps({"hata": "yok", "kod": "yok"}))[0], 5)
        self.assertEqual(self.calistir(["liste"], json.dumps({"hata": "x", "kod": "depo"}))[0], 1)

        def yok(_):
            raise FileNotFoundError("yok")
        self.assertEqual(self.calistir(["liste", "--json"], yok)[0], 3)
        kod, cikti = self.calistir(["liste"], json.dumps({"tamam": True, "liste": []}))
        self.assertEqual((kod, cikti), (0, ["Bekleyen zamanlayıcı, alarm ya da hatırlatma yok."]))


if __name__ == "__main__":
    unittest.main()
