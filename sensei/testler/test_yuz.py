"""Yüz mantığı: komut ayrıştırma, durum makinesi ve zaman aşımları, altyazı sığdırma, zarf, kare bütçesi.

Pillow ve /dev/fb0 gerekmez. Çalıştırma (depo kökünde): python3 -m unittest discover -s testler -v
"""

import json
import math
import os
import sys
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sensei import yuz as y  # noqa: E402

YUZ_NO = 3


def js(**alan):
    return json.dumps(alan, ensure_ascii=False)


class AyristirYuz(unittest.TestCase):
    def test_tam_gecerli(self):
        a = y.ayristir_yuz(js(durum="konusuyor", metin="Merhaba", zarf=[0, 0.5, 1], bas=123.5, ileti="x"))
        self.assertEqual(a, {"durum": "konusuyor", "metin": "Merhaba", "zarf": (0.0, 0.5, 1.0),
                             "bas": 123.5, "ileti": "x"})

    def test_durum_buyuk_harf_ve_bosluk(self):
        self.assertEqual(y.ayristir_yuz('{"durum": " Duyuyor "}')["durum"], "duyuyor")

    def test_bilinmeyen_durum_reddedilir(self):
        for govde in ('{"durum": "uyuyor"}', '{"durum": 3}', '{"durum": null}', '{"durum": ""}'):
            with self.assertRaises(ValueError):
                y.ayristir_yuz(govde)

    def test_gecersiz_json(self):
        for govde in ("", "{", "[1,2]", '"uyku"', "null", "durum=uyku"):
            with self.assertRaises(ValueError):
                y.ayristir_yuz(govde)

    def test_bos_nesne_kalp_atisi(self):
        self.assertEqual(y.ayristir_yuz("{}"), {})

    def test_gecersiz_alanlar_yok_sayilir(self):
        a = y.ayristir_yuz(js(metin=5, ileti=["a"], zarf="0.5", bas="12", bilinmeyen=1))
        self.assertEqual(a, {})

    def test_zarf_sayi_olmayan_oge_tumden_yok(self):
        self.assertNotIn("zarf", y.ayristir_yuz('{"zarf": [0.1, "x", 0.3]}'))
        self.assertNotIn("zarf", y.ayristir_yuz('{"zarf": [0.1, true]}'))
        self.assertNotIn("zarf", y.ayristir_yuz('{"zarf": [0.1, NaN]}'))

    def test_zarf_sinirlanir(self):
        self.assertEqual(y.ayristir_yuz('{"zarf": [-1, 2, 0.25]}')["zarf"], (0.0, 1.0, 0.25))

    def test_zarf_bos_liste_gecerli(self):
        self.assertEqual(y.ayristir_yuz('{"zarf": []}')["zarf"], ())

    def test_bas_sonlu_olmali(self):
        self.assertNotIn("bas", y.ayristir_yuz('{"bas": Infinity}'))
        self.assertNotIn("bas", y.ayristir_yuz('{"bas": true}'))

    def test_duygu(self):
        self.assertEqual(y.ayristir_yuz(js(duygu="mutlu"))["duygu"], "mutlu")
        self.assertEqual(y.ayristir_yuz(js(duygu=" Merakli "))["duygu"], "merakli")
        self.assertEqual(y.ayristir_yuz(js(duygu=""))["duygu"], "")          # türetmeye dön
        for kotu in ("kizgin", 3, None, ["mutlu"]):
            self.assertNotIn("duygu", y.ayristir_yuz(json.dumps({"duygu": kotu})))

    def test_metin_temizlenir_ve_kirpilir(self):
        a = y.ayristir_yuz(js(metin="  bir\n\tiki\x00üç  "))
        self.assertEqual(a["metin"], "bir iki üç")
        uzun = y.ayristir_yuz(js(metin="a" * 5000))["metin"]
        self.assertEqual(len(uzun), y.METIN_EN_COK)


class AyristirOlay(unittest.TestCase):
    SIMDI = 1796061477.0

    def test_gecerli(self):
        o = y.ayristir_olay(js(zaman=1796060000, tur="onay", metin="izin"), self.SIMDI)
        self.assertEqual(o, {"zaman": 1796060000.0, "tur": "onay", "metin": "izin"})

    def test_metin_zorunlu(self):
        for govde in ("{}", js(metin=""), js(metin="   "), js(metin=3)):
            with self.assertRaises(ValueError):
                y.ayristir_olay(govde, self.SIMDI)

    def test_gecersiz_tur_bilgi(self):
        self.assertEqual(y.ayristir_olay(js(tur="xyz", metin="a"), self.SIMDI)["tur"], "bilgi")
        self.assertEqual(y.ayristir_olay(js(metin="a"), self.SIMDI)["tur"], "bilgi")

    def test_zaman_bicimleri(self):
        self.assertEqual(y.ayristir_olay(js(metin="a"), self.SIMDI)["zaman"], self.SIMDI)
        self.assertEqual(y.ayristir_olay(js(metin="a", zaman="saçma"), self.SIMDI)["zaman"], self.SIMDI)
        self.assertEqual(y.ayristir_olay(js(metin="a", zaman=12), self.SIMDI)["zaman"], self.SIMDI)
        ms = y.ayristir_olay(js(metin="a", zaman=1796060000123), self.SIMDI)["zaman"]
        self.assertAlmostEqual(ms, 1796060000.123, places=3)
        iso = y.ayristir_olay(js(metin="a", zaman="2026-11-30T18:00:00+00:00"), self.SIMDI)["zaman"]
        self.assertEqual(iso, 1796061600.0)
        ss = y.ayristir_olay(js(metin="a", zaman="09:05"), self.SIMDI)["zaman"]
        lt = time.localtime(ss)
        self.assertEqual((lt.tm_hour, lt.tm_min, lt.tm_sec), (9, 5, 0))
        self.assertEqual(y.ayristir_olay(js(metin="a", zaman="25:00"), self.SIMDI)["zaman"], self.SIMDI)


class DurumMakinesi(unittest.TestCase):
    def test_durum_degisince_alanlar_temizlenir(self):
        d = y.YuzDurumu(0)
        d.uygula({"durum": "duyuyor", "metin": "merhaba"}, 1)
        self.assertTrue(d.uygula({"durum": "anliyor"}, 2))
        self.assertEqual((d.durum, d.metin, d.zarf), ("anliyor", "", ()))
        self.assertEqual(d.degisim, 2)

    def test_ayni_durumda_metin_guncellenir_zarf_kalir(self):
        d = y.YuzDurumu(0)
        d.uygula({"durum": "konusuyor", "zarf": (0.5,), "bas": 10.0}, 10)
        self.assertFalse(d.uygula({"metin": "iki"}, 11))
        self.assertEqual((d.metin, d.zarf, d.bas), ("iki", (0.5,), 10.0))

    def test_bas_yoksa_ya_da_uzaksa_simdi(self):
        d = y.YuzDurumu(0)
        d.uygula({"durum": "konusuyor", "zarf": (0.5,)}, 50)
        self.assertEqual(d.bas, 50)
        d.uygula({"zarf": (0.5,), "bas": 50 + 2 * y.BAS_PAYI}, 60)
        self.assertEqual(d.bas, 60)
        d.uygula({"zarf": (0.5,), "bas": 61.25}, 61)
        self.assertEqual(d.bas, 61.25)

    def test_mesaj_sayisi(self):
        d = y.YuzDurumu(0)
        self.assertEqual(d.mesaj_sayisi, 0)
        d.uygula({}, 1)
        self.assertEqual(d.mesaj_sayisi, 1)

    def test_duygu_durumla_temizlenir_metinle_kalir(self):
        d = y.YuzDurumu(0)
        d.uygula({"durum": "konusuyor", "duygu": "mutlu"}, 1)
        d.uygula({"metin": "a"}, 2)
        self.assertEqual(d.duygu, "mutlu")
        d.uygula({"duygu": ""}, 3)
        self.assertEqual(d.duygu, "")
        d.uygula({"duygu": "saskin"}, 4)
        d.uygula({"durum": "uyku"}, 5)
        self.assertEqual(d.duygu, "")
        self.assertEqual(d.ozet(5)["duygu"], "")


class Yonlendirme(unittest.TestCase):
    def test_uyaninca_yuz_sayfasina_gecer_ve_oncekini_hatirlar(self):
        d = y.YuzDurumu(0)
        self.assertEqual(d.komut({"durum": "duyuyor"}, 1, YUZ_NO, 100), YUZ_NO)
        self.assertEqual(d.donus_no, 1)

    def test_dongudeyken_uyaninca_sayfa_hatirlanmaz(self):
        d = y.YuzDurumu(0)
        self.assertEqual(d.komut({"durum": "duyuyor"}, 1, YUZ_NO, 100, hatirla=False), YUZ_NO)
        self.assertIsNone(d.donus_no)

    def test_yalniz_metin_guncellemesi_sayfa_degistirmez(self):
        d = y.YuzDurumu(0)
        d.komut({"durum": "duyuyor"}, 0, YUZ_NO, 100)
        d.elle_degisti(101)
        # koruma bitti ama durum değişmedi: metin güncellemesi sayfayı çekmez
        self.assertEqual(d.komut({"metin": "a"}, 0, YUZ_NO, 200), 0)

    def test_uyku_komutu_gecis_yapmaz(self):
        d = y.YuzDurumu(0)
        self.assertEqual(d.komut({"durum": "uyku"}, 2, YUZ_NO, 100), 2)
        self.assertIsNone(d.donus_no)

    def test_uykudan_20_sn_sonra_donus(self):
        d = y.YuzDurumu(0)
        d.komut({"durum": "duyuyor"}, 0, YUZ_NO, 100)
        d.komut({"durum": "konusuyor"}, YUZ_NO, YUZ_NO, 105)
        d.komut({"durum": "uyku"}, YUZ_NO, YUZ_NO, 110)
        self.assertEqual(d.zamanla(YUZ_NO, YUZ_NO, 110 + y.DONUS_SN - 0.1), (YUZ_NO, None))
        self.assertEqual(d.zamanla(YUZ_NO, YUZ_NO, 110 + y.DONUS_SN), (0, "donus"))
        self.assertIsNone(d.donus_no)
        self.assertEqual(d.zamanla(0, YUZ_NO, 200), (0, None))

    def test_uyanik_kaldikca_donmez(self):
        d = y.YuzDurumu(0)
        d.komut({"durum": "dusunuyor"}, 0, YUZ_NO, 100)
        self.assertEqual(d.zamanla(YUZ_NO, YUZ_NO, 250), (YUZ_NO, None))

    def test_yarida_kalan_konusma_kisa_surede_uykuya_doner(self):
        """sensei-soyle yarıda kalınca yüz 'konuşuyor'da 5 dk asılı kalıyordu."""
        d = y.YuzDurumu(0)
        d.komut({"durum": "konusuyor", "metin": "Merhaba"}, 0, YUZ_NO, 100)
        self.assertEqual(d.zamanla(YUZ_NO, YUZ_NO, 100 + y.BAYAT_KONUSMA_SN - 1), (YUZ_NO, None))
        self.assertEqual(d.zamanla(YUZ_NO, YUZ_NO, 100 + y.BAYAT_KONUSMA_SN + 1)[1], "bayat")
        self.assertEqual(d.durum, "uyku")
        e = y.YuzDurumu(0)                    # düşünürken eski kural (300 sn) sürer
        e.komut({"durum": "dusunuyor"}, 0, YUZ_NO, 100)
        self.assertEqual(e.zamanla(YUZ_NO, YUZ_NO, 100 + y.BAYAT_KONUSMA_SN + 1), (YUZ_NO, None))

    def test_uyku_bekleyisinde_yeniden_uyanirsa_sayac_sifirlanir(self):
        d = y.YuzDurumu(0)
        d.komut({"durum": "duyuyor"}, 0, YUZ_NO, 100)
        d.komut({"durum": "uyku"}, YUZ_NO, YUZ_NO, 110)
        d.komut({"durum": "duyuyor"}, YUZ_NO, YUZ_NO, 125)
        d.komut({"durum": "uyku"}, YUZ_NO, YUZ_NO, 128)
        self.assertEqual(d.zamanla(YUZ_NO, YUZ_NO, 131)[0], YUZ_NO)       # 110+20 geçti ama sayaç 128'den
        self.assertEqual(d.zamanla(YUZ_NO, YUZ_NO, 148)[0], 0)

    def test_elle_degisiklik_donusu_iptal_eder(self):
        d = y.YuzDurumu(0)
        d.komut({"durum": "duyuyor"}, 0, YUZ_NO, 100)
        d.elle_degisti(105)              # elle sistem sayfasına geçildi
        d.komut({"durum": "uyku"}, 1, YUZ_NO, 110)
        self.assertEqual(d.zamanla(1, YUZ_NO, 140), (1, None))

    def test_elle_koruma_suresi(self):
        d = y.YuzDurumu(0)
        d.elle_degisti(100)
        self.assertEqual(d.komut({"durum": "duyuyor"}, 1, YUZ_NO, 100 + y.ELLE_KORUMA_SN - 1), 1)
        self.assertIsNone(d.donus_no)
        # koruma bitince sonraki durum değişimi geçirir
        self.assertEqual(d.komut({"durum": "anliyor"}, 1, YUZ_NO, 100 + y.ELLE_KORUMA_SN + 1), YUZ_NO)
        self.assertEqual(d.donus_no, 1)

    def test_bayat_durum_uykuya_doner_sonra_sayfa_doner(self):
        d = y.YuzDurumu(0)
        d.komut({"durum": "dusunuyor"}, 0, YUZ_NO, 100)
        self.assertEqual(d.zamanla(YUZ_NO, YUZ_NO, 100 + y.BAYAT_SN - 1), (YUZ_NO, None))
        t = 100 + y.BAYAT_SN + 1
        self.assertEqual(d.zamanla(YUZ_NO, YUZ_NO, t), (YUZ_NO, "bayat"))
        self.assertEqual(d.durum, "uyku")
        self.assertEqual(d.mesaj_sayisi, 1)
        self.assertEqual(d.zamanla(YUZ_NO, YUZ_NO, t + y.DONUS_SN), (0, "donus"))

    def test_kalp_atisi_bayatlamayi_onler(self):
        d = y.YuzDurumu(0)
        d.komut({"durum": "onay"}, 0, YUZ_NO, 100)
        d.komut({}, YUZ_NO, YUZ_NO, 100 + y.BAYAT_SN - 10)
        self.assertEqual(d.zamanla(YUZ_NO, YUZ_NO, 100 + y.BAYAT_SN + 10), (YUZ_NO, None))
        self.assertEqual(d.durum, "onay")

    def test_mik_yok_bildirir_sonra_doner(self):
        d = y.YuzDurumu(0)
        self.assertEqual(d.komut({"durum": "mik_yok"}, 0, YUZ_NO, 100), YUZ_NO)
        self.assertEqual(d.zamanla(YUZ_NO, YUZ_NO, 100 + y.DONUS_SN), (0, "donus"))
        self.assertEqual(d.durum, "mik_yok")     # durum kalır, yalnız ekran döner

    def test_sayfayi_tutuyor(self):
        d = y.YuzDurumu(0)
        self.assertFalse(d.sayfayi_tutuyor(YUZ_NO, YUZ_NO))         # uyku, elle açılmış
        d.komut({"durum": "duyuyor"}, 0, YUZ_NO, 100)
        self.assertTrue(d.sayfayi_tutuyor(YUZ_NO, YUZ_NO))
        self.assertFalse(d.sayfayi_tutuyor(0, YUZ_NO))
        d.komut({"durum": "uyku"}, YUZ_NO, YUZ_NO, 110)
        self.assertTrue(d.sayfayi_tutuyor(YUZ_NO, YUZ_NO))          # 20 sn dönüşü bekleniyor
        self.assertFalse(d.sayfayi_tutuyor(YUZ_NO, None))


class Dongu(unittest.TestCase):
    def test_yuz_saat_sirayla(self):
        d = y.BeklemeDongusu(10, 5)
        evreler = [(t / 2, d.adim(t / 2)) for t in range(0, 61)]     # 0..30 sn, 0,5 sn adım
        gecisler = [(t, e) for (t, e), (_, o) in zip(evreler[1:], evreler) if e != o]
        self.assertEqual(evreler[0][1], "yuz")
        self.assertEqual(gecisler, [(10.0, "saat"), (15.0, "yuz"), (25.0, "saat"), (30.0, "yuz")])
        self.assertEqual(d.gecis, 4)

    def test_ilk_evre_uzun(self):
        d = y.BeklemeDongusu(10, 5, ilk_yuz_sn=20)
        d.baslat(0, ilk=True)
        self.assertEqual(d.adim(19.9), "yuz")
        self.assertEqual(d.adim(20.0), "saat")
        self.assertEqual(d.adim(25.0), "yuz")
        self.assertEqual(d.adim(34.9), "yuz")
        self.assertEqual(d.adim(35.0), "saat")

    def test_kapali(self):
        for yuz_sn, saat_sn in ((10, 0), (0, 5)):
            d = y.BeklemeDongusu(yuz_sn, saat_sn)
            self.assertTrue(all(d.adim(t) == "yuz" for t in range(0, 100, 3)))

    def test_kip_yalniz_yuz(self):
        d = y.BeklemeDongusu(10, 5, kip="yuz")
        self.assertTrue(all(d.adim(t) == "yuz" for t in range(0, 100, 3)))
        self.assertIsNone(d.kalan(50))

    def test_kip_yalniz_saat(self):
        d = y.BeklemeDongusu(10, 5, ilk_yuz_sn=20, kip="saat")
        d.baslat(0, ilk=True)                       # yüz uyudu: önce 20 sn yüz, sonra hep saat
        self.assertEqual(d.adim(19.9), "yuz")
        self.assertTrue(all(d.adim(t) == "saat" for t in range(20, 300, 7)))
        d.baslat(400)                               # uyanıklık olmadan (ör. elle gezinme bitti): hemen saat
        self.assertEqual(d.adim(400), "saat")

    def test_kip_canli_degisir(self):
        d = y.BeklemeDongusu(10, 5, kip="yuz_saat")
        d.baslat(0)
        self.assertEqual(d.adim(10), "saat")
        d.ayarla(kip="yuz")                         # saat evresindeyken "yalnız yüz": hemen yüz
        self.assertEqual(d.adim(11), "yuz")
        d.ayarla(kip="yuz_saat", yuz_sn=30)
        self.assertEqual(d.adim(30), "yuz")         # yüz evresi yeni süresiyle (30 sn) sürer
        self.assertEqual(d.adim(41.5), "saat")
        d.ayarla(saat_sn=3)
        self.assertEqual(d.adim(44.4), "saat")
        self.assertEqual(d.adim(44.6), "yuz")

    def test_yonlendirici_ayarla(self):
        yon = y.Yonlendirici(0, 1, 0.0, elle_sn=120, yuz_sn=10, saat_sn=5, kip="yuz")
        yd = y.YuzDurumu(0.0)
        self.assertEqual([yon.karar(0, yd, t)[0] for t in (1, 11, 16, 30)], [0, 0, 0, 0])
        yon.ayarla(elle_sn=30, kip="yuz_saat")
        self.assertEqual(yon.elle_sn, 30)
        sayfalar = {yon.karar(0, yd, t / 2)[0] for t in range(80, 140)}
        self.assertEqual(sayfalar, {0, 1})
        self.assertEqual(yon.ozet(70)["dongu_kip"], "yuz_saat")


class Yonlendirme2(unittest.TestCase):
    """Yonlendirici: yüz ana sayfa, dinlenirken yüz/saat döngüsü, elle gezinme önceliği."""
    YUZ, SAAT, SISTEM = 0, 1, 2

    def yeni(self, elle_sn=120.0):
        return y.Yonlendirici(self.YUZ, self.SAAT, 0.0, elle_sn=elle_sn, yuz_sn=10, saat_sn=5), y.YuzDurumu(0.0)

    def yuru(self, yon, yd, no, bas, son, adim=0.5, olaylar=()):
        """bas..son arası karar(); (an, sayfa, neden) geçişlerini ve son sayfayı döndürür. Olay
        işlevinin (komut, dokunuş) değiştirdiği sayfa "komut" nedeniyle yazılır."""
        olaylar = list(olaylar)
        gecis = []
        t = bas
        while t <= son + 1e-9:
            while olaylar and olaylar[0][0] <= t:
                _, f = olaylar.pop(0)
                yeni = f(t, no)
                if yeni != no:
                    gecis.append((round(t, 2), yeni, "komut"))
                    no = yeni
            yeni, neden = yon.karar(no, yd, t)
            if yeni != no:
                gecis.append((round(t, 2), yeni, neden))
                no = yeni
            t += adim
        return gecis, no

    def test_bosta_dongu(self):
        yon, yd = self.yeni()
        gecis, no = self.yuru(yon, yd, self.YUZ, 0.0, 31.0)
        self.assertEqual(gecis, [(10.0, self.SAAT, "dongu"), (15.0, self.YUZ, "dongu"),
                                 (25.0, self.SAAT, "dongu"), (30.0, self.YUZ, "dongu")])

    def test_uyanikken_saat_araya_girmez_uyuyunca_20_sn_yuz(self):
        yon, yd = self.yeni()
        def uyan(t, no):
            return yd.komut({"durum": "konusuyor"}, no, self.YUZ, t, hatirla=yon.elle)
        def uyu(t, no):
            return yd.komut({"durum": "uyku"}, no, self.YUZ, t, hatirla=yon.elle)
        # saat evresinde (12. sn) uyanır: hemen yüz; 60 sn konuşur; uyuyunca 20 sn yüz, sonra 5 sn saat
        gecis, no = self.yuru(yon, yd, self.YUZ, 0.0, 120.0, olaylar=[(12.0, uyan), (72.0, uyu)])
        self.assertEqual(gecis, [(10.0, self.SAAT, "dongu"), (12.0, self.YUZ, "komut"),
                                 (92.0, self.SAAT, "dongu"), (97.0, self.YUZ, "dongu"),
                                 (107.0, self.SAAT, "dongu"), (112.0, self.YUZ, "dongu")])
        self.assertIsNone(yd.donus_no)

    def test_elle_gezinme_donguyu_durdurur_sonra_ana_sayfa(self):
        yon, yd = self.yeni()
        def dokun(t, no):
            yd.elle_degisti(t)
            yon.elle_secti(t)
            return self.SISTEM
        gecis, no = self.yuru(yon, yd, self.YUZ, 0.0, 136.0, olaylar=[(3.0, dokun)])
        self.assertEqual(gecis, [(3.0, self.SISTEM, "komut"),
                                 (123.5, self.YUZ, "ana"),          # 120 sn dokunulmadı (> 120)
                                 (133.5, self.SAAT, "dongu")])      # döngü baştan
        self.assertFalse(yon.elle)

    def test_dokunmak_elle_kipi_uzatir(self):
        yon, yd = self.yeni()
        def sec(t, no):
            yon.elle_secti(t)
            return self.SAAT
        def dokun(t, no):
            yon.etkinlik(t)
            return no
        gecis, no = self.yuru(yon, yd, self.YUZ, 0.0, 330.0,
                              olaylar=[(1.0, sec), (100.0, dokun), (200.0, dokun)])
        # saat sayfası elle seçildi: döngü işlemez (5 sn'de yüze dönmez), son dokunuştan 120 sn sonra ana sayfa
        self.assertEqual(gecis, [(1.0, self.SAAT, "komut"), (320.5, self.YUZ, "ana")])

    def test_elle_kipte_uyanis_ve_donus(self):
        yon, yd = self.yeni()
        def sec(t, no):
            yd.elle_degisti(t)
            yon.elle_secti(t)
            return self.SISTEM
        def uyan(t, no):
            return yd.komut({"durum": "duyuyor"}, no, self.YUZ, t, hatirla=yon.elle)
        def uyu(t, no):
            return yd.komut({"durum": "uyku"}, no, self.YUZ, t, hatirla=yon.elle)
        # 5. sn elle sistem; 10. sn uyanış (koruma 30 sn: geçmez); 50. sn yeniden uyanış (geçer); 60. sn uyku
        olaylar = [(5.0, sec), (10.0, uyan), (20.0, uyu), (50.0, uyan), (60.0, uyu)]
        gecis, no = self.yuru(yon, yd, self.YUZ, 0.0, 211.0, olaylar=olaylar)
        self.assertEqual(gecis, [(5.0, self.SISTEM, "komut"),
                                 (50.0, self.YUZ, "komut"),           # koruma bitti: uyanış yüzü getirir
                                 (80.0, self.SISTEM, "donus"),        # uykudan 20 sn sonra elle seçilen sayfa
                                 (200.5, self.YUZ, "ana"),            # dönüşten 120 sn sonra ana sayfa
                                 (210.5, self.SAAT, "dongu")])

    def test_replik_surerken_saat_araya_girmez(self):
        yon, yd = self.yeni()
        gecis, t, no = [], 0.0, self.YUZ
        while t <= 22.0:
            yeni, neden = yon.karar(no, yd, t, tut=8.0 <= t < 13.0)     # 8-13 sn arası replik sürüyor
            if yeni != no:
                gecis.append((t, yeni))
                no = yeni
            t += 0.5
        self.assertEqual(gecis, [(13.0, self.SAAT), (18.0, self.YUZ)])  # yüz evresi uzadı, sonra döngü sürdü

    def test_elle_sn_sifir_kip_bitmez(self):
        yon, yd = self.yeni(elle_sn=0)
        yon.elle_secti(1.0)
        gecis, no = self.yuru(yon, yd, self.SISTEM, 1.0, 1000.0, adim=5.0)
        self.assertEqual(gecis, [])

    def test_bayat_bildirilir(self):
        yon, yd = self.yeni()
        yd.komut({"durum": "dusunuyor"}, self.YUZ, self.YUZ, 1.0, hatirla=False)
        no, neden = yon.karar(self.YUZ, yd, 1.0 + y.BAYAT_SN + 1)
        self.assertEqual((no, neden), (self.YUZ, "bayat"))
        self.assertEqual(yd.durum, "uyku")

    def test_ozet(self):
        yon, yd = self.yeni()
        yon.karar(self.YUZ, yd, 1.0)
        o = yon.ozet(4.0)
        self.assertEqual((o["kip"], o["evre"], o["evre_kalan_sn"]), ("otomatik", "yuz", 7.0))
        yon.elle_secti(5.0)
        self.assertEqual(yon.ozet(15.0)["elle_kalan_sn"], 110.0)


class Sigdir(unittest.TestCase):
    def test_kisa(self):
        self.assertEqual(y.sigdir("Merhaba dünya", 20), ["Merhaba dünya"])

    def test_bos(self):
        self.assertEqual(y.sigdir("", 20), [])
        self.assertEqual(y.sigdir("   \n ", 20), [])
        self.assertEqual(y.sigdir(None, 20), [])

    def test_iki_satira_sigar(self):
        self.assertEqual(y.sigdir("bir iki üç dört beş", 10), ["bir iki üç", "dört beş"])

    def test_tasan_bastan_kirpilir(self):
        metin = "bir iki üç dört beş altı yedi sekiz dokuz on"
        s = y.sigdir(metin, 10)
        self.assertEqual(len(s), 2)
        self.assertTrue(s[0].startswith("…"))
        self.assertTrue(metin.endswith(s[1]))
        self.assertTrue(all(len(x) <= 10 for x in s))
        self.assertEqual(s, ["…sekiz", "dokuz on"])

    def test_ellipsis_sigmazsa_ilk_kelime_atilir(self):
        # ilk görünen satır tam dolu: "…" eklenince taşar, ilk kelimesi atılır
        s = y.sigdir("aaaa bbbb cccc dddd eeee ffff", 9)
        self.assertEqual(s, ["…dddd", "eeee ffff"])
        self.assertTrue(all(len(x) <= 9 for x in s))

    def test_uzun_kelime_bolunur(self):
        s = y.sigdir("x" * 25, 10)
        self.assertEqual(len(s), 2)
        self.assertTrue(all(len(x) <= 10 for x in s))
        self.assertTrue(s[0].startswith("…"))

    def test_canli_altyazida_son_soz_gorunur(self):
        metin = ""
        for kelime in ("Sensei", "yarın", "sabah", "hava", "nasıl", "olacak", "şemsiye", "almalı", "mıyım"):
            metin = (metin + " " + kelime).strip()
            s = y.sigdir(metin, 16)
            self.assertLessEqual(len(s), 2)
            self.assertTrue(s[-1].endswith(kelime))
            self.assertTrue(all(len(x) <= 16 for x in s))

    def test_sondan_kirpma_basi_korur(self):
        self.assertEqual(y.sigdir("bir iki üç dört beş", 10, 1, bastan=False), ["bir iki…"])
        self.assertEqual(y.sigdir("bir iki üç dört", 7, 1, bastan=False), ["bir…"])
        self.assertEqual(y.sigdir("x" * 25, 10, 2, bastan=False), ["x" * 10, "x" * 9 + "…"])
        self.assertEqual(y.sigdir("kısa", 10, 1, bastan=False), ["kısa"])
        s = y.sigdir("sunucu-01 üzerinde bir konteyneri yeniden başlat", 20, 1, bastan=False)
        self.assertEqual(s, ["sunucu-01 üzerinde…"])

    def test_tek_satir(self):
        self.assertEqual(y.sigdir("bir iki üç dört", 8, 1), ["…üç dört"])
        self.assertEqual(y.sigdir("bir iki üçüz dört", 8, 1), ["…dört"])


class Zarf(unittest.TestCase):
    Z = (0.0, 0.4, 1.0, 0.2)

    def test_ornek_noktalari(self):
        for i, v in enumerate(self.Z):
            self.assertAlmostEqual(y.zarf_degeri(self.Z, 10.0, 10.0 + i * 0.1 + 1e-9), v, places=6)

    def test_ara_deger_dogrusal(self):
        self.assertAlmostEqual(y.zarf_degeri(self.Z, 10.0, 10.15), 0.7, places=6)

    def test_son_ornekten_sifira(self):
        self.assertAlmostEqual(y.zarf_degeri(self.Z, 10.0, 10.35), 0.1, places=6)

    def test_once_ve_sonra_sifir(self):
        self.assertEqual(y.zarf_degeri(self.Z, 10.0, 9.99), 0.0)
        self.assertEqual(y.zarf_degeri(self.Z, 10.0, 10.4), 0.0)
        self.assertEqual(y.zarf_degeri(self.Z, 10.0, 99.0), 0.0)
        self.assertEqual(y.zarf_degeri((), 10.0, 10.0), 0.0)

    def test_etkin(self):
        self.assertTrue(y.zarf_etkin(self.Z, 10.0, 10.2))
        self.assertTrue(y.zarf_etkin(self.Z, 10.0, 9.0))          # birazdan başlayacak
        self.assertFalse(y.zarf_etkin(self.Z, 10.0, 10.8))
        self.assertFalse(y.zarf_etkin((), 10.0, 10.0))


class Butce(unittest.TestCase):
    """Planlayıcı: bir karenin maliyeti seçilen bölgelerin kapsamı (sürücü bantları tek dikdörtgende birleştirir)."""
    BOLGE = {"ust": (6, 22), "dalga_ust": (26, 48), "goz": (48, 230), "dalga_alt": (230, 252),
             "altyazi": (256, 302)}
    SIFIR = {"ust": 0, "dalga_ust": 0, "goz": 0, "dalga_alt": 0, "altyazi": 0}

    def yeni(self):
        return y.Planlayici(self.BOLGE, 100, {"altyazi": 0.25}, 210)

    def kapsam(self, secilen):
        return max(self.BOLGE[a][1] for a in secilen) - min(self.BOLGE[a][0] for a in secilen)

    def test_ilk_kare_hepsi(self):
        p = self.yeni()
        h = dict.fromkeys(self.BOLGE, 1)
        self.assertEqual(sorted(p.planla(h, 0)), sorted(h))
        self.assertEqual(p.planla(h, 0.1), [])
        self.assertFalse(p.bekliyor(h))

    def test_kapsam_asilmaz_ve_hepsi_sonunda_isler(self):
        p = self.yeni()
        p.planla(self.SIFIR, 0)
        h = dict.fromkeys(self.BOLGE, 1)
        t, islenen = 1.0, set()
        for _ in range(6):
            secilen = p.planla(h, t)
            if secilen:
                self.assertLessEqual(self.kapsam(secilen), 210)
                if "goz" not in secilen:
                    self.assertLessEqual(self.kapsam(secilen), 100)
            self.assertFalse({"dalga_ust", "dalga_alt"} <= set(secilen))
            self.assertFalse({"dalga_ust", "altyazi"} <= set(secilen))
            islenen |= set(secilen)
            t += 0.1
        self.assertEqual(islenen, set(h))
        self.assertFalse(p.bekliyor(h))

    def test_konusurken_dalga_kenarlari_sirayla(self):
        """Üst ve alt dalga her karede değişir: aynı karede gitmezler, sırayla (her biri 2 karede bir) güncellenir."""
        p = self.yeni()
        p.planla(self.SIFIR, 0)
        ust, alt, altyazi = [], [], []
        for i in range(1, 41):           # 4 sn, 10 kare/sn; altyazı her karede değişmek istiyor
            t = i * 0.1
            secilen = p.planla(dict(self.SIFIR, dalga_ust=i, dalga_alt=i, altyazi=i), t)
            self.assertLessEqual(self.kapsam(secilen), 100)
            (ust if "dalga_ust" in secilen else []).append(t)
            (alt if "dalga_alt" in secilen else []).append(t)
            (altyazi if "altyazi" in secilen else []).append(t)
        self.assertGreaterEqual(len(ust), 18)
        self.assertGreaterEqual(len(alt), 18)
        self.assertTrue(all(b - a <= 0.2 + 1e-9 for a, b in zip(ust, ust[1:])))
        self.assertTrue(all(b - a >= 0.25 - 1e-9 for a, b in zip(altyazi, altyazi[1:])))
        self.assertGreaterEqual(len(altyazi), 8)

    def test_gozle_tek_dalga_bandi(self):
        p = self.yeni()
        p.planla(self.SIFIR, 0)
        secilen = p.planla(dict(self.SIFIR, goz=1, dalga_ust=1, dalga_alt=1), 1.0)
        self.assertIn("goz", secilen)            # en eski: göz (sözlük sırası eşitlikte)
        self.assertEqual(len({"dalga_ust", "dalga_alt"} & set(secilen)), 1)
        self.assertNotIn("altyazi", secilen)

    def test_ust_serit_ust_dalgayla_birlikte(self):
        p = self.yeni()
        p.planla(self.SIFIR, 0)
        self.assertEqual(sorted(p.planla(dict(self.SIFIR, ust=1, dalga_ust=1), 1)), ["dalga_ust", "ust"])

    def test_butceden_buyuk_bolge_yalniz_gider(self):
        p = y.Planlayici({"a": (0, 180), "b": (250, 260)}, 100, buyuk_butce=200)
        p.planla({"a": 0, "b": 0}, 0)
        self.assertEqual(p.planla({"a": 1, "b": 1}, 1), ["a"])
        self.assertEqual(p.planla({"a": 1, "b": 1}, 1.1), ["b"])

    def test_sifirla(self):
        p = self.yeni()
        p.planla(self.SIFIR, 0)
        p.sifirla()
        self.assertEqual(len(p.planla(dict.fromkeys(self.BOLGE, 1), 0.1)), 5)


if __name__ == "__main__":
    unittest.main()
