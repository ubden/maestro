# -*- coding: utf-8 -*-
"""Tek etkin ses ucu ve mikrofon kapısının saf kuralları (2026-12-02; sunucu/pi/panel/ses_ucu.py): MAESTRO_TV_SES kipleri,
ayar çözümleri, ses ucu durumu, bağlantının çalma aralıkları (bildirimle ya da tahminle), sözün kapıya takılması, kapının
sayfaya giden durumu, son seslendirilen metin. Sözün sınıfı (dur / kes / cevap / yankı) ve içerik süzgeci test_kapi.py'de.

Çalıştırma:  python -m unittest test_ses_ucu -v   (sunucu/posta içinde)
"""
import math
import os
import sys
import unittest

BURA = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(BURA, "..", "pi", "panel"))
import ses_ucu  # noqa: E402


class Ayarlar(unittest.TestCase):
    def test_kip(self):
        for deger, kip in (("", "gecis"), (None, "gecis"), ("1", "gecis"), ("evet", "gecis"), ("açık", "gecis"), ("true", "gecis"),
                           ("0", "kapali"), ("kapalı", "kapali"), ("hayır", "kapali"), ("off", "kapali"),
                           ("hep", "hep"), (" HEP ", "hep"), ("her_zaman", "hep"), ("bilinmeyen", "gecis")):
            with self.subTest(deger=deger):
                self.assertEqual(ses_ucu.kip_coz(deger), kip)

    def test_kuyruk_ve_pencere(self):
        self.assertEqual(ses_ucu.kuyruk_ms_coz(""), 1500)
        self.assertEqual(ses_ucu.kuyruk_ms_coz("2500"), 2500)
        self.assertEqual(ses_ucu.kuyruk_ms_coz("0"), 0)
        self.assertEqual(ses_ucu.kuyruk_ms_coz("20000"), 1500, "aralık dışı varsayılana döner")
        self.assertEqual(ses_ucu.kuyruk_ms_coz("bozuk"), 1500)
        self.assertEqual(ses_ucu.pencere_sn_coz(""), 8.0)
        self.assertEqual(ses_ucu.pencere_sn_coz("0"), 0.0, "0 içerik süzgecini kapatır")
        self.assertEqual(ses_ucu.pencere_sn_coz("2,5"), 2.5)
        self.assertEqual(ses_ucu.pencere_sn_coz("99"), 8.0)


class SesUcuDurumu(unittest.TestCase):
    def test_degistir_ve_olay(self):
        u = ses_ucu.SesUcu()
        self.assertFalse(u.televizyon())
        self.assertEqual(u.olay("gecis"), {"t": "masa_ses_ucu", "hedef": "cihaz", "ad": "", "kip": "gecis", "neden": "baslangic"})
        kaynak = {"tur": "konsol"}
        self.assertTrue(u.degistir("televizyon", 10.0, "istek", "Salon TV ekranı", kaynak))
        self.assertTrue(u.televizyon())
        self.assertIs(u.kaynak, kaynak)
        self.assertEqual(u.olay("gecis")["ad"], "Salon TV ekranı")
        self.assertFalse(u.degistir("televizyon", 11.0, "istek", "Salon TV ekranı"), "aynı uca geçiş değişiklik değil")
        self.assertTrue(u.degistir("cihaz", 12.0, "kopma", "yok sayılır", kaynak))
        self.assertEqual((u.hedef, u.ad, u.kaynak, u.neden), ("cihaz", "", None, "kopma"))
        with self.assertRaises(ValueError):
            u.degistir("hoparlor", 13.0)


class CalmaAraliklari(unittest.TestCase):
    def test_tahmin_parcalar_sirayla(self):
        c = ses_ucu.Calma()
        self.assertEqual(c.araliklar(0.0), [])
        c.gonderildi(100.0, 2.0)
        c.gonderildi(100.5, 3.0)                   # önceki bitmeden: arkasına eklenir
        self.assertEqual(c.araliklar(101.0), [(100.0, 105.0)])
        self.assertTrue(c.caliyor(104.9))
        self.assertFalse(c.caliyor(105.1))
        c.gonderildi(110.0, 1.0)                   # boşluktan sonra yeni aralık; eskisi kapı için tutulur
        self.assertEqual(c.araliklar(110.5), [(100.0, 105.0), (110.0, 111.0)])

    def test_bildirim_tahmini_gecersiz_kilar(self):
        c = ses_ucu.Calma()
        c.gonderildi(100.0, 20.0)
        self.assertTrue(c.bildir("basladi", 100.3))
        self.assertTrue(c.caliyor(127.0), "başladı, bitti gelmedi: hâlâ çalıyor (tahmin + pay dolmadı)")
        self.assertFalse(c.caliyor(128.5), "kaybolan bitti kapıyı en çok tahmin + 8 sn kapalı tutar (2026-12-02 akşam)")
        self.assertTrue(c.bildir("bitti", 103.0))   # sayfa durdu (kesildi): tahmin 120'yi gösterse de bildirim esas
        self.assertEqual(c.araliklar(104.0), [(100.3, 103.0)])
        self.assertFalse(c.caliyor(104.0))
        self.assertFalse(c.bildir("bilinmeyen", 1.0))
        self.assertFalse(c.bildir("basladi", float("nan")))

    def test_bitti_gelmezse_sinirli(self):
        c = ses_ucu.Calma()
        c.gonderildi(100.0, 2.0)
        c.bildir("basladi", 100.0)
        sinir = 102.0 + ses_ucu.ACIK_EN_COK_SN
        self.assertEqual(c.araliklar(sinir - 1), [(100.0, None)])
        self.assertEqual(c.araliklar(sinir + 1), [(100.0, sinir)], "bitti iletisi kaybolursa kapı sonsuza kapalı kalmaz")

    def test_kes(self):
        c = ses_ucu.Calma()
        c.gonderildi(100.0, 30.0)
        c.kes(105.0)
        self.assertEqual(c.araliklar(106.0), [(100.0, 105.0)])
        r = ses_ucu.Calma()
        r.bildir("basladi", 100.0)
        r.kes(101.0)
        self.assertEqual(r.araliklar(101.5), [(100.0, 101.0)])


class Kapi(unittest.TestCase):
    def test_soz_araligi(self):
        self.assertEqual(ses_ucu.soz_araligi([3000, 500], 1000.0), (997.0, 999.5))
        self.assertEqual(ses_ucu.soz_araligi(None, 1000.0), (1000.0 - ses_ucu.SOZ_GERI_SN, 1000.0), "bilinmeyen zaman geriye bakar")
        for bozuk in ([500, 3000], [-1, 0], ["a", 1], [1e9, 0], [1, 2, 3], {"bas": 1}):
            with self.subTest(bozuk=bozuk):
                self.assertEqual(ses_ucu.soz_araligi(bozuk, 1000.0), (1000.0 - ses_ucu.SOZ_GERI_SN, 1000.0))

    def test_kapali_mi_kuyruk_dahil(self):
        tv = ses_ucu.Calma()
        tv.gonderildi(100.0, 10.0)                 # 100-110 çalıyor
        c = [("tv", tv)]
        self.assertEqual(ses_ucu.kapali_mi(c, 105.0, 106.0, 1.5, 106.0), "tv", "çalarken")
        self.assertEqual(ses_ucu.kapali_mi(c, 111.0, 112.0, 1.5, 112.0), "tv", "kuyruk payında (oda yankısı, TV gecikmesi)")
        self.assertIsNone(ses_ucu.kapali_mi(c, 111.6, 113.0, 1.5, 113.0), "pay bitti")
        self.assertIsNone(ses_ucu.kapali_mi(c, 90.0, 99.0, 1.5, 120.0), "çalmadan önce")
        self.assertEqual(ses_ucu.kapali_mi(c, 99.0, 101.0, 0.0, 120.0), "tv", "söz çalma başında sürüyordu")
        self.assertIsNone(ses_ucu.kapali_mi([], 105.0, 106.0, 1.5, 106.0))

    def test_acik_bildirim_sonsuz(self):
        tv = ses_ucu.Calma()
        tv.bildir("basladi", 100.0)
        self.assertEqual(ses_ucu.kapali_mi([("tv", tv)], 105.0, 106.0, 0.0, 106.0), "tv")
        self.assertIsNone(ses_ucu.kapali_mi([("tv", tv)], 120.0, 121.0, 0.0, 121.0), "bitti hiç gelmedi: 8 sn sonra açılır")
        self.assertIn("sürüyor", tv.ozet(105.0))

    def test_kapi_durumu(self):
        tv, pc = ses_ucu.Calma(), ses_ucu.Calma()
        self.assertEqual(ses_ucu.kapi_durumu([("tv", tv)], 50.0, 1.5), {"kapali": False, "bitis": None, "anahtar": None})
        tv.gonderildi(100.0, 10.0)
        pc.gonderildi(100.0, 4.0)
        d = ses_ucu.kapi_durumu([("tv", tv), ("pc", pc)], 101.0, 1.5)
        self.assertEqual(d, {"kapali": True, "bitis": 111.5, "anahtar": "tv"}, "en geç açılan uç")
        self.assertFalse(ses_ucu.kapi_durumu([("tv", tv), ("pc", pc)], 111.6, 1.5)["kapali"])
        r = ses_ucu.Calma()
        r.bildir("basladi", 100.0)
        d = ses_ucu.kapi_durumu([("tv", r)], 101.0, 1.5)
        self.assertEqual((d["kapali"], d["bitis"]), (True, None), "bitişi bilinmiyor: sayfa bitti bildirimini bekler")


class SonSoylenenMetin(unittest.TestCase):
    def test_pencere_ve_tekrar(self):
        s = ses_ucu.SonSoylenen()
        s.ekle("Disk yüzde yetmiş bir.", 100.0, 103.0)
        s.ekle("Disk yüzde yetmiş bir.", 100.5, 103.5)      # aynı parça ikinci bağlantıya: bir kez
        s.ekle("Devam edeyim mi?", 103.5, 105.0, soru=True)
        self.assertEqual(s.metin(106.0, 8.0), "Disk yüzde yetmiş bir. Devam edeyim mi?")
        self.assertEqual(len(s.l), 2)
        self.assertTrue(s.soru(106.0, 8.0))
        self.assertEqual(s.metin(112.0, 8.0), "Devam edeyim mi?", "pencereden çıkan düşer")
        self.assertFalse(s.soru(114.0, 8.0))
        s.ekle("   ", 120.0, 121.0)
        self.assertEqual(len(s.l), 2, "boş metin tutulmaz")
        self.assertTrue(math.isfinite(s.l[-1]["bitis"]))


class EtkinUc(unittest.TestCase):
    """Etkin uç (2026-12-02 gece): aynı anda yalnız bir cihaz dinler; geçiş kuralları saftır."""
    K, P, TV, S = "konsol:k_0123456789", "ajan:aj_aaaaaaaaaaaa", "ajan:aj_7e1e7e1e7e1e", "ajan:aj_000000000001"

    def test_ayarlar(self):
        for d, v in (("", True), (None, True), ("acik", True), ("1", True), ("kapali", False), ("kapalı", False), ("0", False),
                     ("hayır", False), ("off", False), ("bilinmeyen", True)):
            with self.subTest(d=d):
                self.assertEqual(ses_ucu.etkin_uc_acik_mi(d), v)
        self.assertEqual(ses_ucu.basinda_sn_coz(""), 120.0)
        self.assertEqual(ses_ucu.basinda_sn_coz("30"), 30.0)
        self.assertEqual(ses_ucu.basinda_sn_coz("0"), 0.0)
        self.assertEqual(ses_ucu.basinda_sn_coz("-5"), 120.0)
        self.assertEqual(ses_ucu.basinda_sn_coz("bozuk"), 120.0)

    def test_degistir_onceki_ve_gecmis(self):
        e = ses_ucu.EtkinUc()
        self.assertIsNone(e.uc)
        self.assertTrue(e.degistir(self.K, 10.0, "dugme"))
        self.assertFalse(e.degistir(self.K, 11.0, "dugme"), "aynı uç: değişmez")
        self.assertIsNone(e.onceki, "boştan gelen ucun öncesi yok")
        self.assertTrue(e.degistir(self.TV, 20.0, "soz"))
        self.assertEqual(e.onceki, self.K)
        self.assertTrue(e.degistir(self.K, 30.0, "gitti"))
        self.assertEqual(e.onceki, self.TV, "dönülen uç önceki olarak kalmaz, ayrılan uç önceki olur")
        self.assertTrue(e.etkin_miydi(self.TV, 25.0))
        self.assertTrue(e.etkin_miydi(self.K, 15.0))
        self.assertTrue(e.etkin_miydi(self.K, 30.0))
        self.assertFalse(e.etkin_miydi(self.TV, 30.5))
        self.assertFalse(e.etkin_miydi(None, 30.5))
        self.assertTrue(e.birak(40.0, "dugme"))
        self.assertIsNone(e.uc)
        self.assertIsNone(e.onceki, "bırakan uç önceki olarak tutulmaz")
        self.assertTrue(e.degistir(self.P, 50.0, "alkis"))
        self.assertIsNone(e.onceki, "boş aralıktan sonra gelen ucun öncesi yok")

    def test_ustlen_karari(self):
        k = ses_ucu.ustlen_karari
        self.assertEqual(k(None, self.K, False, True), (True, ""), "zayıf: etkin uç boşsa")
        self.assertEqual(k(self.K, self.K, False, True), (True, ""), "zayıf: zaten kendisi")
        self.assertEqual(k(self.TV, self.K, False, True), (False, "baska_uc"), "zayıf: başka uç etkinken almaz")
        self.assertEqual(k(self.TV, self.K, True, True), (True, ""), "güçlü (yerel uyandırma) her zaman")
        self.assertEqual(k(None, self.TV, True, False), (False, "dinleyemez"))
        self.assertEqual(k(None, self.TV, True, True, "izin_kapali"), (False, "izin_kapali"), "izin üst sınır")
        self.assertEqual(k(None, self.TV, True, True, "", acik=False), (False, "etkin_uc_kapali"))
        self.assertEqual(k(None, self.TV, True, True, "kapali_ayar"), (False, "kapali_ayar"), "televizyona ses kapalı")

    def test_soz_karari(self):
        e = ses_ucu.EtkinUc()
        self.assertEqual(ses_ucu.soz_karari(e, self.K, True, 5.0), "red", "yeni istemci etkin değilken söz yollamaz")
        self.assertEqual(ses_ucu.soz_karari(e, "eski:1", False, 5.0), "ustlen", "eski istemci: uç boşsa söz geçer, uç olur")
        e.degistir(self.K, 10.0, "dugme")
        self.assertEqual(ses_ucu.soz_karari(e, self.K, True, 12.0), "kabul")
        self.assertEqual(ses_ucu.soz_karari(e, "eski:1", False, 12.0), "red", "başka uç etkinken eski istemci reddedilir")
        e.degistir(self.TV, 20.0, "kumanda")
        self.assertEqual(ses_ucu.soz_karari(e, self.K, True, 19.5), "kabul", "yarış: söz bittiğinde etkindi")
        self.assertEqual(ses_ucu.soz_karari(e, self.K, True, 20.5), "red", "yarış: geçişten sonra biten söz")
        self.assertEqual(ses_ucu.soz_karari(e, self.TV, True, 21.0), "kabul")
        self.assertEqual(ses_ucu.soz_karari(e, self.K, True, 25.0, acik=False), "kabul", "ayar kapalı: bugünkü davranış")

    def test_gitti_karari(self):
        e = ses_ucu.EtkinUc()
        e.degistir(self.K, 1.0, "dugme")
        e.degistir(self.TV, 2.0, "soz")
        self.assertEqual(ses_ucu.gitti_karari(e, self.TV, lambda u: True), ("onceki", self.K))
        self.assertEqual(ses_ucu.gitti_karari(e, self.TV, lambda u: False), ("bos", None), "önceki dinleyemiyor")
        self.assertEqual(ses_ucu.gitti_karari(e, self.K, lambda u: True), ("degisme", None), "etkin olmayan uç gitti")
        b = ses_ucu.EtkinUc()
        b.degistir(self.P, 1.0, "pencere")
        self.assertEqual(ses_ucu.gitti_karari(b, self.P, lambda u: True), ("bos", None), "önceki yok")

    def test_hitap_devri(self):
        e = ses_ucu.EtkinUc()
        e.degistir(self.TV, 1.0, "kumanda")
        h = ses_ucu.hitap_devri
        self.assertEqual(h(e, self.TV, "sensei", self.S, True, lambda u: True), (self.S, "hitap_devir"))
        self.assertEqual(h(e, self.TV, "sensei", self.S, False, lambda u: True), (None, ""), "SENSEI'nin ses ucu yok: bugünkü")
        self.assertEqual(h(e, self.TV, "sensei", None, True, lambda u: True), (None, ""))
        self.assertEqual(h(e, self.K, "sensei", self.S, True, lambda u: True), (None, ""), "etkin uçtan gelmeyen söz devretmez")
        self.assertEqual(h(e, self.TV, "maestro", self.S, True, lambda u: True), (None, ""), "zaten Maestro'nun ucunda")
        e.degistir(self.S, 2.0, "hitap_devir", devir=self.TV)
        self.assertEqual(h(e, self.S, "maestro", self.S, True, lambda u: True), (self.TV, "hitap_donus"))
        self.assertEqual(h(e, self.S, "maestro", self.S, True, lambda u: False), (None, ""), "dönülecek uç gitti: SENSEI'de kalır")
        self.assertEqual(h(e, self.S, None, self.S, True, lambda u: True), (None, ""), "hitapsız söz")
        y = ses_ucu.EtkinUc()
        y.degistir(self.S, 3.0, "yerel")
        self.assertEqual(h(y, self.S, "maestro", self.S, True, lambda u: True), (None, ""),
                         "SENSEI kendi yerel uyandırmasıyla etkinse \"Maestro, …\" orada yanıtlanır (bugünkü devir kuralı)")


if __name__ == "__main__":
    unittest.main()
