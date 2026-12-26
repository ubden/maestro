# -*- coding: utf-8 -*-
"""Rutin şeması ve yürütücüsü (sunucu/pi/lib/rutin.py, maestro-rutin): beyaz liste, kabuk meta karakteri, bilinmeyen adım,
maestro_turu kuralı, koşullar, cron, yürütme (düşen adım rutini durdurmaz, toplam süre, 10 sn yineleme, kuru kip hiçbir
şey çalıştırmaz), varsayılan rutinlerin geçerliliği, komut satırı.

Çalıştırma:  python -m unittest test_rutin -v   (sunucu/pi/lib içinde)
"""
import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
import time
import unittest

BURA = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BURA)
import rutin  # noqa: E402

VARSAYILAN = os.path.join(BURA, "..", "calisma-alani", "rutinler")


def r(adimlar, **ek):
    return dict({"ad": "deneme", "baslik": "Deneme", "tetik": ["deneme rutini"], "adimlar": adimlar}, **ek)


def komut(k, **ek):
    return dict({"tur": "komut", "komut": k}, **ek)


class Sema(unittest.TestCase):
    def test_beyaz_liste_kabul(self):
        iyi = [
            ["maestro-ajan", "tv", "uyandir", "salon"], ["maestro-ajan", "tv", "ses", "salon", "ayarla", "20"],
            ["maestro-ajan", "tv", "ac", "Salon TV", "netflix"], ["maestro-ajan", "tv", "tus", "salon", "ana_ekran", "asagi+tamam"],
            ["maestro-ajan", "kisayol", "Ana PC", "ses_ayarla", "10"], ["maestro-ajan", "kisayol", "Ana PC", "ses_sessiz", "--sessiz=true"],
            ["maestro-ajan", "kisayol", "Ana PC", "adres_ac", "--hedef", "https://meet.google.com/abc-defg-hij"],
            ["maestro-ajan", "uyandir", "Ana PC", "--bekle", "0"], ["maestro-ajan", "kilitle", "--ajan", "Ana PC"],
            ["maestro-sensei-soyle", "Günaydın patron! Kahve sizden (şaka)."], ["maestro-sensei-soyle", "--durum", "dusunuyor", "--sure", "2"],
            ["maestro-sensei-zaman", "kur", "--sure", "10 dakika", "--etiket", "çay"], ["maestro-sensei-zaman", "alarm", "--saat", "07:00", "--yarin"],
            ["maestro-sensei-zaman", "iptal", "hepsi"], ["maestro-sensei-duyur", "Yedek bitti", "--siddet", "bilgi", "--kaynak", "rutin"],
            ["maestro-sensei-kip", "sessiz", "--sure", "180"], ["maestro-sensei-kip", "normal"], ["maestro-bildir", "Film modu", "Hazır."],
            ["maestro-sensei-kip", "normal", "--dene", "2"],
            ["maestro-tv-nobet", "ac"], ["maestro-tv-nobet", "kapat"], ["maestro-tv-nobet", "durum"],
            "maestro-ajan tv uyut salon", "maestro-ajan kisayol 'Ana PC' medya_oynat_duraklat",
        ]
        for k in iyi:
            with self.subTest(k=k):
                rutin.komut_dogrula(k)

    def test_beyaz_liste_ret(self):
        kotu = [
            ["maestro-ajan", "calistir", "--ajan", "Ana PC", "--", "calc"], ["maestro-ajan", "claude", "x"],
            ["maestro-ajan", "tv", "kur", "salon", "/tmp/a.apk"], ["maestro-ajan", "tv", "baglanti", "salon", "https://x"],
            ["maestro-ajan", "tv", "yaz", "salon", "--", "parola"], ["maestro-ajan", "tv", "ekle", "192.168.1.5"],
            ["maestro-ajan", "kisayol", "Ana PC", "uygulama_ac", "--hedef", "cmd"], ["maestro-ajan", "kisayol", "Ana PC", "pano_yaz", "--metin", "x"],
            ["maestro-ajan", "kisayol", "Ana PC", "adres_ac", "--hedef", "file:///c:/x"], ["maestro-ajan", "kisayol", "Ana PC", "ses_ac", "--hedef", "x"],
            ["maestro-ajan", "--merkez", "http://kotu", "tv", "uyut", "salon"], ["maestro-ajan", "tv", "uyut", "salon", "--veri", "/tmp"],
            ["maestro-ajan", "dosya", "gonder", "x"], ["maestro-ajan", "kilitle"], ["maestro-ajan", "uyandir", "Ana PC", "--bekle", "999"],
            ["maestro-sensei-soyle", "a; rm -rf ~"], ["maestro-sensei-soyle", "$(id)"], ["maestro-sensei-soyle", "`id`"],
            ["maestro-sensei-soyle", "iki\nsatır"], ["maestro-sensei-soyle", "a", "b"], ["maestro-sensei-zaman", "kur"],
            ["maestro-sensei-zaman", "alarm", "--saat", "25:00"], ["maestro-sensei-zaman", "iptal", "3;id"],
            ["maestro-sensei-duyur", "x", "--siddet", "felaket"], ["maestro-sensei-kip", "kapat"], ["maestro-sensei-kip", "normal", "--sure", "5"],
            ["maestro-sensei-kip", "normal", "--dene", "9"], ["maestro-sensei-kip", "normal", "--dene", "2;id"],
            ["maestro-bildir"], ["bash", "-c", "id"], ["sh"], ["rm", "-rf", "/"], ["maestro-api", "POST", "chatwoot", "/x"], [], "",
            "maestro-ajan tv uyut salon && rm -rf ~", "maestro-ajan tv uyut salon | tee x", ["maestro-ajan", "tv", "uyut", "salon > /tmp/x"],
            ["maestro-ajan", "tv", "ac", "salon", "../../etc"], 42,
            ["maestro-tv-nobet"], ["maestro-tv-nobet", "olaylar"], ["maestro-tv-nobet", "ac", "--arka"], ["maestro-tv-kamera", "goruntu"],
        ]
        for k in kotu:
            with self.subTest(k=k):
                with self.assertRaises(rutin.RutinHatasi):
                    rutin.komut_dogrula(k)

    def test_sema_kurallari(self):
        rutin.dogrula(r([{"tur": "soyle", "metin": "Tamam."}]))
        kotu = [
            r([{"tur": "uyu", "sn": 1}]), r([{"tur": "soyle", "metin": "x", "fazla": 1}]), dict(r([{"tur": "soyle", "metin": "x"}]), bilinmeyen=1),
            r([]), r([{"tur": "maestro_turu", "istem": "a"}, {"tur": "soyle", "metin": "b"}]),
            r([{"tur": "soyle", "metin": "a"}, {"tur": "maestro_turu", "istem": "b"}, {"tur": "maestro_turu", "istem": "c"}]),
            r([{"tur": "kosul", "kosul": {"ajan_cevrimdisi": "Ana PC"}, "atla": 2}, {"tur": "soyle", "metin": "x"}]),
            r([{"tur": "kosul", "kosul": {"hava": "güneşli"}}, {"tur": "soyle", "metin": "x"}]),
            r([{"tur": "bekle", "sn": 120}]), r([{"tur": "bekle", "sn": True}]), dict(r([{"tur": "soyle", "metin": "x"}]), ad="Film Modu"),
            dict(r([{"tur": "soyle", "metin": "x"}]), tetik=[]), dict(r([{"tur": "soyle", "metin": "x"}]), tetik=["a"]),
            dict(r([{"tur": "soyle", "metin": "x"}]), sure_siniri=5), dict(r([{"tur": "soyle", "metin": "x"}]), zaman={"cron": "* * *"}),
            r([komut(["maestro-ajan", "tv", "uyut", "salon"], etkin="hayır")]), "liste değil",
        ]
        for x in kotu:
            with self.subTest(x=str(x)[:80]):
                with self.assertRaises(rutin.RutinHatasi):
                    rutin.dogrula(x)
        with self.assertRaises(rutin.RutinHatasi):
            rutin.dogrula(r([{"tur": "soyle", "metin": "x"}]), dosya_adi="baska")

    def test_varsayilan_rutinler_gecerli(self):
        iyi, kotu = rutin.hepsi(VARSAYILAN)
        self.assertEqual(kotu, [])
        self.assertEqual(sorted(x["ad"] for x in iyi), ["cikiyorum", "film_modu", "gunaydin", "gunu_kapat", "ise_basliyorum", "posta_nobeti",
                                                    "toplantiya_hazirla"])
        tetikler = [t for x in iyi for t in x["tetik"]]
        self.assertEqual(len(tetikler), len(set(tetikler)), "tetik sözleri çakışmamalı")

    def test_gunaydin_sabah_ozeti(self):
        """Aşama 1 madde 2 (2026-12-11): günaydın hafta içi 08:00 zamanlı (Ortak'ın 08:30 CEO özetiyle çakışmaz), son adım Maestro turu;
        SENSEI selamı --duygu mutlu ile. Hafta sonu ve 08:30'da tetiklenmez."""
        iyi, _ = rutin.hepsi(VARSAYILAN)
        g = next(x for x in iyi if x["ad"] == "gunaydin")
        self.assertEqual(g["zaman"], {"cron": "0 8 * * 1-5", "etkin": True})
        self.assertTrue(rutin.cron_tutar(g["zaman"]["cron"], time.mktime((2026, 12, 14, 8, 0, 0, 0, 0, -1))))     # pazartesi
        self.assertFalse(rutin.cron_tutar(g["zaman"]["cron"], time.mktime((2026, 12, 13, 8, 0, 0, 0, 0, -1))))    # pazar
        self.assertFalse(rutin.cron_tutar(g["zaman"]["cron"], time.mktime((2026, 12, 14, 8, 30, 0, 0, 0, -1))))
        self.assertEqual(g["adimlar"][-1]["tur"], "maestro_turu")
        self.assertIn("--duygu", g["adimlar"][1]["komut"])
        with self.assertRaises(rutin.RutinHatasi):
            rutin.komut_dogrula(["maestro-sensei-soyle", "--duygu", "kizgin", "x"])

    def test_cron(self):
        an = time.mktime((2026, 12, 1, 7, 30, 0, 0, 0, -1))         # salı
        self.assertTrue(rutin.cron_tutar("30 7 * * 1-5", an))
        self.assertFalse(rutin.cron_tutar("30 7 * * 0,6", an))
        self.assertTrue(rutin.cron_tutar("*/15 * * * *", an))
        self.assertFalse(rutin.cron_tutar("31 7 * * *", an))
        self.assertTrue(rutin.cron_tutar("30 7 1 12 2", an))
        for kotu in ("60 * * * *", "* 24 * * *", "a b c d e", "* * * *", "5-1 * * * *"):
            with self.subTest(kotu=kotu):
                with self.assertRaises(rutin.RutinHatasi):
                    rutin.cron_coz(kotu)


class Yurutme(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="rutin-")
        self.addCleanup(shutil.rmtree, self.d, ignore_errors=True)
        self.cagri, self.kodlar = [], {}

    def yurut(self, argv, sure):
        self.cagri.append((list(argv), sure))
        return self.kodlar.get(argv[1], 0), "çıktı"

    def calistir(self, rr, **k):
        k.setdefault("durum_dizin", self.d)
        k.setdefault("yurut", self.yurut)
        k.setdefault("uyu", lambda s: None)
        return rutin.calistir(rutin.dogrula(rr), **k)

    def test_dusen_adim_rutini_durdurmaz_ozet_soyler(self):
        rr = r([komut(["maestro-ajan", "tv", "uyandir", "salon"], aciklama="televizyonu uyandır"),
                komut(["maestro-ajan", "kisayol", "Ana PC", "ses_ayarla", "10"], aciklama="Ana PC'nin sesini kıs"),
                {"tur": "soyle", "metin": "İyi seyirler."}], yanit="Hazır.")
        self.kodlar["tv"] = 100
        s = self.calistir(rr)
        self.assertEqual([x["durum"] for x in s["adimlar"]], ["hata", "tamam", "tamam"])
        self.assertEqual(len(self.cagri), 2)
        self.assertEqual(s["durum"], "kismen")
        self.assertEqual(s["ozet_cumle"], "İyi seyirler. Deneme: şu adım olmadı: televizyonu uyandır.")
        with open(os.path.join(self.d, "rutin-gunluk.jsonl"), encoding="utf-8") as f:
            satir = json.loads(f.readlines()[-1])
        self.assertEqual(satir["durum"], "kismen")
        self.assertEqual([a.get("kod") for a in satir["adimlar"]], [100, 0, None])

    def test_hepsi_olunca_yanit_ve_maestro_turu(self):
        rr = r([komut(["maestro-sensei-kip", "normal"]), {"tur": "maestro_turu", "istem": "takvim"}], yanit="Günaydın patron.")
        s = self.calistir(rr)
        self.assertEqual((s["durum"], s["ozet_cumle"], s["maestro_turu"]), ("tamam", "Günaydın patron.", "takvim"))
        self.assertEqual(s["adimlar"][-1]["durum"], "maestroya")

    def test_yineleme_on_saniye(self):
        rr = r([{"tur": "soyle", "metin": "x"}])
        an = time.time()
        self.assertEqual(self.calistir(rr, simdi=an)["durum"], "tamam")
        self.assertEqual(self.calistir(rr, simdi=an + 5)["durum"], "yinelendi")
        self.assertEqual(self.calistir(rr, simdi=an + 11)["durum"], "tamam")
        self.assertEqual(self.calistir(rr, simdi=an + 12, kuru=True)["durum"], "tamam", "kuru kip yinelemeye takılmaz")

    def test_kuru_hicbir_sey_calistirmaz(self):
        def yasak(*a, **k):
            raise AssertionError("kuru kipte komut ya da koşul çalıştı")
        rr = r([{"tur": "kosul", "kosul": {"ajan_cevrimdisi": "Ana PC"}}, komut(["maestro-ajan", "uyandir", "Ana PC"]),
                {"tur": "bekle", "sn": 30}, {"tur": "maestro_turu", "istem": "takvim"}], kosullar=[{"tv_uyanik": "salon"}])
        s = self.calistir(rr, kuru=True, yurut=yasak, kosul=yasak, uyu=yasak)
        self.assertEqual([x["durum"] for x in s["adimlar"]], ["kuru"] * 4)
        self.assertIn("kuru", s["ozet_cumle"])
        self.assertFalse(os.path.exists(os.path.join(self.d, "rutin-gunluk.jsonl")), "kuru kip günlüğe yazmaz")

    def test_kosul_atlar(self):
        rr = r([{"tur": "kosul", "kosul": {"ajan_cevrimdisi": "Ana PC"}, "atla": 1}, komut(["maestro-ajan", "uyandir", "Ana PC"]),
                komut(["maestro-sensei-soyle", "Selam"])])
        s = self.calistir(rr, kosul=lambda k, an: (False, "çevrimiçi"))
        self.assertEqual([x["durum"] for x in s["adimlar"]], ["tamam", "atlandi_kosul", "tamam"])
        self.assertEqual([c[0][0] for c in self.cagri], ["maestro-sensei-soyle"])
        s = self.calistir(dict(rr, ad="deneme2"), kosul=lambda k, an: (True, "çevrimdışı"))
        self.assertEqual(len(self.cagri), 3)

    def test_rutin_kosulu_tutmazsa_calismaz(self):
        an = time.mktime((2026, 12, 1, 23, 0, 0, 0, 0, -1))
        s = self.calistir(r([komut(["maestro-sensei-kip", "normal"])], kosullar=[{"saat_araligi": ["06:00", "11:00"]}]), simdi=an)
        self.assertEqual(s["durum"], "kosul_yok")
        self.assertEqual(self.cagri, [])
        s = self.calistir(r([komut(["maestro-sensei-kip", "normal"])], kosullar=[{"saat_araligi": ["22:00", "02:00"]}], ad="gece"), simdi=an)
        self.assertEqual(s["durum"], "tamam", "gece yarısını aşan aralık")

    def test_toplam_sure_siniri(self):
        saat = iter([0, 0, 5, 50, 60, 95, 100, 100, 100, 100, 100])
        rr = r([komut(["maestro-sensei-kip", "normal"], aciklama="bir"), komut(["maestro-sensei-kip", "normal"], aciklama="iki"),
                komut(["maestro-sensei-kip", "normal"], aciklama="üç")], sure_siniri=90)
        s = self.calistir(rr, saat=lambda: next(saat))
        self.assertEqual([x["durum"] for x in s["adimlar"]], ["tamam", "tamam", "atlandi_sure"])
        self.assertIn("üç", s["ozet_cumle"])
        self.assertLessEqual(self.cagri[1][1], 40, "adımın zaman aşımı kalan süreyle sınırlı")

    def test_kapali_adim(self):
        s = self.calistir(r([komut(["maestro-ajan", "tv", "ac", "salon", "netflix"], etkin=False), {"tur": "soyle", "metin": "ok"}]))
        self.assertEqual([x["durum"] for x in s["adimlar"]], ["kapali", "tamam"])
        self.assertEqual(self.cagri, [])

    def test_ses_ucu_adimi_yapi_tasi(self):
        """2026-12-02: rutin sesi televizyona geçirebilir (film gecesi gibi); adım sırasında yürür, olmazsa rutin durmaz."""
        sira = []

        def ses_ucu(hedef, karsilama):
            sira.append(("ses_ucu", hedef, karsilama))
            return (0, "Geldim patron.") if hedef == "televizyon" else (1, "Zaten buradayım.")

        def yurut(argv, sure):
            sira.append(("komut", argv[1]))
            return 0, ""
        rr = r([{"tur": "ses_ucu", "hedef": "televizyon", "karsilama": True}, komut(["maestro-ajan", "tv", "ac", "salon", "netflix"]),
                {"tur": "ses_ucu", "hedef": "cihaz"}, {"tur": "soyle", "metin": "İyi seyirler."}])
        s = self.calistir(rr, ses_ucu=ses_ucu, yurut=yurut)
        self.assertEqual(sira, [("ses_ucu", "televizyon", True), ("komut", "tv"), ("ses_ucu", "cihaz", False)], "adımlar sırayla")
        self.assertEqual([x["durum"] for x in s["adimlar"]], ["tamam", "tamam", "hata", "tamam"])
        self.assertEqual(s["ozet_cumle"], "İyi seyirler. Deneme: şu adım olmadı: soran cihaza dönüş.")
        self.assertIn("sesi televizyona geçir (karşılamalı)", s["adimlar"][0]["ozet"])
        s = self.calistir(dict(rr, ad="kuru"), kuru=True, ses_ucu=lambda *a: self.fail("kuru kipte ses ucu değişti"))
        self.assertEqual([x["durum"] for x in s["adimlar"]][:1], ["kuru"])
        s = self.calistir(dict(rr, ad="patlak"), ses_ucu=lambda *a: (_ for _ in ()).throw(TimeoutError()), yurut=yurut)
        self.assertEqual(s["adimlar"][0]["durum"], "hata", "geri çağrı hatası rutini durdurmaz")
        for kotu in ({"tur": "ses_ucu", "hedef": "hoparlor"}, {"tur": "ses_ucu"}, {"tur": "ses_ucu", "hedef": "cihaz", "karsilama": "evet"},
                     {"tur": "ses_ucu", "hedef": "cihaz", "fazla": 1}):
            with self.subTest(kotu=kotu):
                with self.assertRaises(rutin.RutinHatasi):
                    rutin.dogrula(r([kotu]))


class KomutSatiri(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="rutin-cli-")
        self.addCleanup(shutil.rmtree, self.d, ignore_errors=True)
        for x in os.listdir(VARSAYILAN):
            shutil.copy(os.path.join(VARSAYILAN, x), self.d)
        self.eski = (rutin.RUTIN_DIZIN, rutin.DURUM_DIZIN)
        rutin.RUTIN_DIZIN, rutin.DURUM_DIZIN = self.d, os.path.join(self.d, "durum")
        self.addCleanup(lambda: setattr(rutin, "RUTIN_DIZIN", self.eski[0]) or setattr(rutin, "DURUM_DIZIN", self.eski[1]))

    def cli(self, *a):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stderr(err):
            kod = rutin.ana(list(a), cikis=out)
        return kod, out.getvalue(), err.getvalue()

    def test_liste_goster_kuru_dogrula(self):
        kod, out, _ = self.cli("liste")
        self.assertEqual(kod, 0)
        self.assertIn("film_modu", out)
        kod, out, _ = self.cli("goster", "film_modu")
        self.assertIn("(kapalı)", out)
        kod, out, _ = self.cli("calistir", "gunu_kapat", "--kuru")
        self.assertEqual(kod, 0)
        self.assertIn("[kuru]", out)
        self.assertIn("Maestro'ya istem", out)
        kod, out, _ = self.cli("dogrula", "--metin", json.dumps(r([komut("maestro-ajan tv uyut salon")]), ensure_ascii=False))
        self.assertEqual(kod, 0)
        self.assertIn("Geçerli", out)
        kod, _, err = self.cli("dogrula", "--metin", json.dumps(r([komut("bash -c id")])))
        self.assertEqual(kod, 2)
        self.assertIn("beyaz listede değil", err)
        kod, _, err = self.cli("goster", "../etc")
        self.assertEqual(kod, 2)
        with open(os.path.join(self.d, "bozuk.json"), "w", encoding="utf-8") as f:
            f.write(json.dumps(r([komut("rm -rf /")], ad="bozuk")))
        kod, out, _ = self.cli("liste")
        self.assertIn("GEÇERSİZ bozuk.json", out)
        kod, _, _ = self.cli("calistir", "bozuk")
        self.assertEqual(kod, 2, "geçersiz rutin hiçbir zaman çalışmaz")

    def test_zaman_denetle_varsayilan_kapali(self):
        kod, out, _ = self.cli("zaman-denetle", "--kuru", "--simdi", "2026-12-01 07:30")
        self.assertEqual(kod, 0)
        self.assertIn("etkin zamanlı rutin yok", out)
        with open(os.path.join(self.d, "gunaydin.json"), encoding="utf-8") as f:
            x = json.load(f)
        x["zaman"] = {"cron": "30 7 * * 1-5", "etkin": True}
        with open(os.path.join(self.d, "gunaydin.json"), "w", encoding="utf-8") as f:
            json.dump(x, f, ensure_ascii=False)
        kod, out, _ = self.cli("zaman-denetle", "--kuru", "--simdi", "2026-12-01 07:30")
        self.assertIn("gunaydin: tamam", out)


if __name__ == "__main__":
    unittest.main()
