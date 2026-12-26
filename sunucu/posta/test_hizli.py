# -*- coding: utf-8 -*-
"""Yerel hızlı yol eşleyicisi (sunucu/pi/panel/hizli.py): hizli_ornekleri.json'daki kabul ve ret örnekleri, düzleme,
saat ve süre yardımcıları, yanıt cümleleri.

Çalıştırma:  python -m unittest test_hizli -v   (sunucu/posta içinde)
"""
import json
import os
import sys
import time
import unittest

BURA = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(BURA, "..", "pi", "panel"))
import hizli  # noqa: E402

with open(os.path.join(BURA, "hizli_ornekleri.json"), encoding="utf-8") as f:
    ORNEK = json.load(f)


class Eslesme(unittest.TestCase):
    def test_kabul(self):
        for soz, niyet, arg in ORNEK["kabul"]:
            with self.subTest(soz=soz):
                e = hizli.eslestir(soz, ORNEK["rutinler"])
                self.assertIsNotNone(e, "eşleşmeliydi")
                self.assertEqual(e["niyet"], niyet)
                for k, v in arg.items():
                    self.assertEqual(e["arg"].get(k), v, "argüman %s" % k)

    def test_ret(self):
        for soz in ORNEK["ret"]:
            with self.subTest(soz=soz):
                self.assertIsNone(hizli.eslestir(soz, ORNEK["rutinler"]), "Claude'a gitmeliydi")

    def test_rutin_yokken_tetik_eslesmez(self):
        self.assertIsNone(hizli.eslestir("film modu", []))
        self.assertIsNone(hizli.eslestir("günaydın"))

    def test_uzun_soz(self):
        self.assertIsNone(hizli.eslestir("bir iki üç dört beş altı yedi sekiz dokuz on on bir on iki on üç on dört on beş say"))


class Duzleme(unittest.TestCase):
    def test_hizali_ozgun_sozcukler(self):
        n, oz = hizli.duzle("Maestro, ÇAY için 5 dakikalık zamanlayıcı kurar mısın lütfen?")
        self.assertEqual(n, ["cay", "icin", "5", "dakikalik", "zamanlayici", "kur"])
        self.assertEqual(oz, ["çay", "için", "5", "dakikalık", "zamanlayıcı", "kur"])

    def test_sensei_hitabi_ve_ek(self):
        self.assertEqual(hizli.duzle("Sensei, televizyonu aç")[0], ["televizyonu", "ac"])
        self.assertEqual(hizli.duzle("Sensei'ye söyle televizyonu aç")[0][:2], ["sensei", "ye"], "söz edilen: atılmaz")

    def test_rica_bicimleri(self):
        for soz, son in (("10 dakika sayar mısın", "say"), ("televizyonu uyutsana", "uyut"), ("ekranı kilitleyin", "kilitle"),
                         ("televizyonu kapatabilir misiniz", "kapat"), ("zamanlayıcıyı iptal edebilir misin", "et")):
            with self.subTest(soz=soz):
                self.assertEqual(hizli.duzle(soz)[0][-1], son)


class Yardimcilar(unittest.TestCase):
    def test_saat_coz(self):
        d = {("7 de", ""): (7, 0), ("07 30", ""): (7, 30), ("yedide", "sabah"): (7, 0), ("yedi bucukta", ""): (7, 30),
             ("8 de", "aksam"): (20, 0), ("11 de", "gece"): (23, 0), ("2 de", "gece"): (2, 0), ("3 te", "ogleden sonra"): (15, 0),
             ("on birde", ""): (11, 0), ("25 te", ""): None, ("7 75", ""): None, ("14", "sabah"): None}
        for (ham, nit), beklenen in d.items():
            with self.subTest(ham=ham, nit=nit):
                self.assertEqual(hizli.saat_coz(ham, nit), beklenen)

    def test_sure_metni(self):
        self.assertEqual(hizli.sure_metni(600), "10 dakika")
        self.assertEqual(hizli.sure_metni(250), "4 dakika 10 saniye")
        self.assertEqual(hizli.sure_metni(5400), "1 saat 30 dakika")
        self.assertEqual(hizli.sure_metni(45), "45 saniye")
        self.assertEqual(hizli.sure_metni(0), "birkaç saniye")
        self.assertEqual(hizli.sure_metni(None), "")

    def test_saat_metni(self):
        simdi = time.mktime((2026, 12, 1, 22, 0, 0, 0, 0, -1))
        self.assertEqual(hizli.saat_metni(simdi + 3600, simdi), "23:00")
        self.assertEqual(hizli.saat_metni(time.mktime((2026, 12, 2, 7, 0, 0, 0, 0, -1)), simdi), "yarın 07:00")
        self.assertEqual(hizli.saat_metni(time.mktime((2026, 12, 5, 7, 0, 0, 0, 0, -1)), simdi), "5 Aralık 07:00")
        # SENSEI'nin dilimi (CET +3600): UTC 05:00 → 06:00; aynı gün değil "yarın" hesabı da o dilimde
        u = 1796187600                                              # 2026-12-02 05:00 UTC
        self.assertEqual(hizli.saat_metni(u, u - 3600, 3600), "06:00")
        self.assertEqual(hizli.saat_metni(u, u - 8 * 3600, 3600), "yarın 06:00")
        self.assertEqual(hizli.tz_ofset({"zaman": {"tz": "CET +3600"}}), 3600)
        self.assertEqual(hizli.tz_ofset({"zaman": {"tz": "+03 +10800"}}), 10800)
        self.assertIsNone(hizli.tz_ofset({"zaman": {"tz": "bozuk"}}))
        self.assertIsNone(hizli.tz_ofset(None))

    def test_cumleler(self):
        self.assertEqual(hizli.tv_guc_cumlesi("uyut", "uykuda"), "Televizyon uykuda.")
        self.assertIn("hâlâ açık", hizli.tv_guc_cumlesi("uyut", "uyanik"))
        self.assertIn("doğrulayamadım", hizli.tv_guc_cumlesi("uyandir", None))
        self.assertEqual(hizli.ses_cumlesi("televizyon", {"seviye": 8, "yuzde": 12}), "Televizyonun sesi yüzde 12.")
        self.assertEqual(hizli.ses_cumlesi("bilgisayar", {"seviye": 30, "sessiz": False}), "Bilgisayarın sesi yüzde 30.")
        self.assertEqual(hizli.ses_cumlesi("bilgisayar", {"seviye": 30, "sessiz": True}), "Bilgisayar sessizde.")
        self.assertIsNone(hizli.ses_cumlesi("bilgisayar", None))
        k = [{"id": 3, "tur": "zamanlayici", "etiket": "çay", "kalan_sn": 250}]
        self.assertEqual(hizli.kalan_cumlesi(k), "Çay için 4 dakika 10 saniye kaldı.")
        k2 = k + [{"id": 4, "tur": "zamanlayici", "etiket": "", "kalan_sn": 600}]
        self.assertEqual(hizli.kalan_cumlesi(k2), "2 zamanlayıcı var: çay 4 dakika 10 saniye, #4 10 dakika.")
        self.assertEqual(hizli.kalan_cumlesi(k2, "caya"), "Çay için 4 dakika 10 saniye kaldı.")
        self.assertIn("SENSEI çevrimdışı", hizli.sensei_hata_cumlesi(74, "zamanlayıcıyı kuramadım"))

    def test_televizyon_durumu_ve_ulasilamaz(self):
        """2026-12-01: "açık mı" yanıtı güçten; kapalı ya da ağda olmayan televizyon tek denemede net söylenir."""
        self.assertEqual(hizli.tv_durum_cumlesi({"guc": "uyanik"}), "Televizyon açık.")
        self.assertEqual(hizli.tv_durum_cumlesi({"guc": "uykuda"}), "Televizyon uykuda.")
        self.assertEqual(hizli.tv_durum_cumlesi({"guc": "uyukluyor"}), "Televizyon açık, ekran koruyucuda.")
        for x in ({"guc": "bilinmiyor"}, {}, None, "uyanik"):
            self.assertIsNone(hizli.tv_durum_cumlesi(x))
        self.assertEqual(hizli.TV_ULASILAMAZ, {"cihaz_ulasilamiyor", "cihaz_bulunamadi", "adb_kapali"})
        self.assertEqual(hizli.tv_ulasilamaz_cumlesi("tv_durum"), "Televizyon kapalı ya da ağda değil.")
        self.assertEqual(hizli.tv_ulasilamaz_cumlesi("tv_guc", "uyut"), "Televizyon zaten kapalı ya da ağda değil.")
        self.assertEqual(hizli.tv_ulasilamaz_cumlesi("tv_guc", "uyandir", "Televizyonu açamadım"),
                         "Televizyonu açamadım: televizyon kapalı ya da ağda değil.")
        self.assertEqual(hizli.tv_ulasilamaz_cumlesi("tv_ac"), "Televizyona ulaşamadım: televizyon kapalı ya da ağda değil.")


if __name__ == "__main__":
    unittest.main()
