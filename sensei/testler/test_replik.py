"""Replikler (sensei/replik.py): JSON şeması, yükleyici ve yedek, koşullar, kalıp doldurma, satır genişliği,
seçim (torba, gözün hâli, mizaç), zamanlama (gece, etkin durum, görünmezken). Pillow gerekmez; havuz dosyasına
(sensei/replikler.json, başka araç üretir) bağlı değildir.

Çalıştırma (depo kökünde): python3 -m unittest discover -s testler -v
"""

import collections
import json
import os
import random
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sensei import goz as gz  # noqa: E402
from sensei import replik as rp  # noqa: E402


def zaman(yil=2026, ay=12, gun=1, saat=15, dk=30):
    """Yerel struct_time (2026-12-01 salı, 2026-11-30 pazartesi, 2026-12-04 cuma, 2026-12-05 cumartesi)."""
    return time.localtime(time.mktime((yil, ay, gun, saat, dk, 0, 0, 0, -1)))


def baglam(**kw):
    return rp.baglam_kur(kw.pop("lt", zaman()), **kw)


def havuz(*kayit):
    return rp.havuz_coz({"surum": 1, "replikler": list(kayit)})[0]


class Sema(unittest.TestCase):
    def test_yedek_temiz_ve_sigar(self):
        h, sayac = rp.havuz_coz({"replikler": rp.YEDEK})
        self.assertEqual(len(h), len(rp.YEDEK))
        self.assertGreaterEqual(len(h), 15)
        self.assertFalse(any(sayac.values()), sayac)
        self.assertTrue(all(r.duygu in rp.DUYGULAR for r in h))

    def test_duygular_gozde_tanimli(self):
        self.assertTrue(set(rp.DUYGULAR) <= set(gz.IFADELER))

    def test_suzme_ve_sayac(self):
        uzun = "x" * (rp.SUTUN + 1)
        h, sayac = rp.havuz_coz({"surum": 1, "replikler": [
            {"metin": "İyi", "duygu": "mutlu"},
            {"metin": "Duygusu tuhaf", "duygu": "kizgin"},                  # notr sayılır
            {"metin": "Koşulu tuhaf", "duygu": "notr", "kosul": ["yagmur"]},
            {"metin": "Saat {saniye}", "duygu": "notr"},
            {"metin": uzun, "duygu": "notr"},
            {"metin": "{calisma_suresi}" + "y" * (rp.SUTUN - 5), "duygu": "notr"},   # en uzun değerle taşar
            {"metin": "", "duygu": "notr"}, "dize", {"metin": "Koşul dize", "duygu": "notr", "kosul": "sabah"},
            {"metin": "İyi", "duygu": "uzgun"},                             # aynı metin: bir kez
            {"metin": "  Boşluklu    söz  ", "duygu": "masum", "kosul": ["sabah", "pazartesi"]},
        ]})
        self.assertEqual([(r.metin, r.duygu, r.kosul) for r in h],
                         [("İyi", "mutlu", ()), ("Duygusu tuhaf", "notr", ()),
                          ("Boşluklu söz", "masum", ("sabah", "pazartesi"))])
        self.assertEqual(sayac, {"bozuk": 3, "bilinmeyen_kosul": 1, "bilinmeyen_yer_tutucu": 1, "uzun": 2,
                                 "duygu_notr": 1, "hitapsiz": 0})
        with self.assertRaises(ValueError):
            rp.havuz_coz({"surum": 1})

    def test_yukleyici_yedege_duser(self):
        with tempfile.TemporaryDirectory() as d:
            yol = os.path.join(d, "replikler.json")
            h, kaynak, _ = rp.havuz_yukle(yol)                               # dosya yok
            self.assertTrue(kaynak.startswith("yedek") and len(h) == len(rp.YEDEK))
            with open(yol, "w", encoding="utf-8") as f:
                f.write("{bozuk")
            self.assertTrue(rp.havuz_yukle(yol)[1].startswith("yedek"))
            with open(yol, "w", encoding="utf-8") as f:
                json.dump({"surum": 1, "replikler": [{"metin": "x" * 99, "duygu": "notr"}]}, f)
            self.assertTrue(rp.havuz_yukle(yol)[1].startswith("yedek"))     # içinden hiç uygun çıkmadı
            with open(yol, "w", encoding="utf-8") as f:
                json.dump({"surum": 1, "replikler": [{"metin": "Merhaba", "duygu": "mutlu"}]}, f)
            h, kaynak, _ = rp.havuz_yukle(yol)
            self.assertEqual((kaynak, [r.metin for r in h]), (yol, ["Merhaba"]))
        self.assertEqual(rp.havuz_yukle(None)[1], "yedek")

    def test_hitap(self):
        veri = {"replikler": [{"metin": "Merhaba", "duygu": "mutlu"}, {"metin": "Buyrun {hitap}.", "duygu": "mutlu"},
                              {"metin": "{Hitap}, saat {saat}.", "duygu": "notr"}]}
        h, sayac = rp.havuz_coz(veri)                                        # hitap yok: hitaplı replik atlanır
        self.assertEqual(([r.metin for r in h], sayac["hitapsiz"]), (["Merhaba"], 2))
        h, sayac = rp.havuz_coz(veri, "efendim")
        self.assertEqual([r.metin for r in h], ["Merhaba", "Buyrun efendim.", "Efendim, saat {saat}."])
        self.assertEqual(sayac["hitapsiz"], 0)
        self.assertEqual(rp.havuz_coz(veri, "ışık hanım")[0][2].metin, "Işık hanım, saat {saat}.")   # Türkçe büyük harf
        self.assertEqual(rp.havuz_coz(veri, " {saat} ")[0][1].metin, "Buyrun saat.")                 # yer tutucu sızmaz

    def test_ek_havuz(self):
        with tempfile.TemporaryDirectory() as d:
            yol, ek = os.path.join(d, "r.json"), os.path.join(d, "ek.json")
            with open(yol, "w", encoding="utf-8") as f:
                json.dump({"replikler": [{"metin": "Merhaba", "duygu": "mutlu"}]}, f)
            self.assertEqual(rp.havuz_yukle(yol, ek=ek)[1], yol)               # ek dosyası yok: sessizce geçer
            with open(ek, "w", encoding="utf-8") as f:
                json.dump({"replikler": [{"metin": "Merhaba", "duygu": "notr"},
                                         {"metin": "Bize özel, {hitap}", "duygu": "mutlu"}]}, f)
            h, kaynak, _ = rp.havuz_yukle(yol, "efendim", ek)
            self.assertEqual([r.metin for r in h], ["Merhaba", "Bize özel, efendim"])
            self.assertEqual(kaynak, yol + " + 1 ek")
            with open(ek, "w", encoding="utf-8") as f:
                f.write("{bozuk")
            self.assertEqual([r.metin for r in rp.havuz_yukle(yol, ek=ek)[0]], ["Merhaba"])   # bozuk ek ana havuzu düşürmez

    def test_depodaki_havuz_hitapsiz_ve_hitapli(self):
        h, _, sayac = rp.havuz_yukle()
        hepsi, _, tam = rp.havuz_yukle(hitap="efendim")
        self.assertGreater(sayac["hitapsiz"], 0)
        self.assertEqual((len(h) + sayac["hitapsiz"], tam["hitapsiz"]), (len(hepsi), 0))
        self.assertFalse([r.metin for r in h if "{hitap}" in r.metin.lower()])

    def test_depodaki_havuz_varsa_yuklenir(self):
        if not os.path.exists(rp.HAVUZ_YOLU):
            self.skipTest("sensei/replikler.json henüz yok (başka araç üretir)")
        h, kaynak, sayac = rp.havuz_yukle()
        print(f"\n  {kaynak}: {len(h)} replik, atlanan/düzeltilen {sayac}, duygular "
              f"{dict(collections.Counter(r.duygu for r in h))}")
        self.assertTrue(h)
        self.assertTrue(all(len(rp.doldur(r.metin, rp.EN_UZUN)) <= rp.SUTUN for r in h))


class Baglam(unittest.TestCase):
    def kosul(self, **kw):
        return baglam(**kw)["kosul"]

    def test_saat_ve_gun(self):
        self.assertIn("sabah", self.kosul(lt=zaman(saat=6)))
        self.assertIn("ogle", self.kosul(lt=zaman(saat=12)))
        self.assertIn("aksam", self.kosul(lt=zaman(saat=17)))
        self.assertIn("gece", self.kosul(lt=zaman(saat=23)))
        self.assertIn("gece", self.kosul(lt=zaman(saat=5)))
        self.assertFalse({"sabah", "ogle", "aksam", "gece"} & self.kosul(lt=zaman(saat=15)))
        self.assertIn("pazartesi", self.kosul(lt=zaman(gun=30, ay=11)))
        self.assertIn("cuma", self.kosul(lt=zaman(gun=4)))
        self.assertIn("haftasonu", self.kosul(lt=zaman(gun=5)))
        self.assertFalse({"pazartesi", "cuma", "haftasonu"} & self.kosul())          # salı

    def test_sistem(self):
        self.assertIn("sicak", self.kosul(sicaklik=rp.SICAK_C + 1))
        self.assertNotIn("sicak", self.kosul(sicaklik=rp.SICAK_C))
        self.assertNotIn("sicak", self.kosul(sicaklik=69))         # Pi 5 boşta olağan sıcaklık
        self.assertIn("maestro_yok", self.kosul(maestro_bagli=False))
        self.assertNotIn("maestro_yok", self.kosul(maestro_bagli=None))
        self.assertIn("voltaj_dusuk", self.kosul(voltaj_dusuk=True))
        self.assertIn("uzun_calisma", self.kosul(calisma_sn=3 * 86400 + 1))
        self.assertIn("yalniz", self.kosul(sessiz_sn=31 * 60))
        self.assertNotIn("yalniz", self.kosul(sessiz_sn=29 * 60))
        self.assertIn("yeni_uyandi", self.kosul(servis_sn=60))
        self.assertNotIn("yeni_uyandi", self.kosul(servis_sn=301))
        self.assertIn("mik_var", self.kosul(mik_var=True))
        self.assertIn("mik_yok", self.kosul(mik_var=False))
        self.assertFalse({"mik_var", "mik_yok"} & self.kosul(mik_var=None))

    def test_doldur(self):
        d = baglam(lt=zaman(saat=9, dk=5), sicaklik=67.6, calisma_sn=5 * 86400 + 30)["degerler"]
        self.assertEqual(rp.doldur("Saat {saat}, {gun}.", d), "Saat 09:05, Salı.")
        self.assertEqual(rp.doldur("{sicaklik} derece", d), "68 derece")
        self.assertEqual(rp.doldur("{calisma_suresi}dür", d), "5 gündür")
        self.assertIsNone(rp.doldur("{sicaklik} derece", baglam()["degerler"]))
        self.assertEqual(rp.calisma_metni(7200), "2 saat")

    def test_calisma_metni_en_cok_7(self):
        # havuz bu yer tutucuyu en çok 7 karakter sayarak yazıldı ("999 gün")
        for sn in (0, 59, 60, 3599, 3600, 86399, 86400, 9 * 86400, 999 * 86400, 5000 * 86400, 10 ** 9):
            m = rp.calisma_metni(sn)
            self.assertLessEqual(len(m), rp.CALISMA_EN_UZUN, (sn, m))
        self.assertEqual(rp.calisma_metni(59 * 60 + 30), "59 dk")
        self.assertEqual(rp.calisma_metni(23 * 3600 + 59), "23 saat")
        self.assertEqual(rp.calisma_metni(5000 * 86400), "999 gün")
        self.assertEqual(len(rp.EN_UZUN["calisma_suresi"]), rp.CALISMA_EN_UZUN)

    def test_varsayilanlar(self):
        # ~30 sn'de bir, ilki 15-30 sn, gece kuralı kapalı (çarpan 1)
        from sensei import ayar as ana
        self.assertEqual(rp.AYAR["replik_aralik_sn"], [25, 40])
        self.assertEqual(rp.AYAR["replik_ilk_sn"], [15, 30])
        self.assertEqual(rp.AYAR["replik_gece_carpani"], 1)
        for k, v in rp.AYAR.items():
            self.assertEqual(ana.VARSAYILAN[k], v, k)

    def test_ayar_guncelle_canli(self):
        rc = rp.Replikci(havuz({"metin": "a", "duygu": "notr"}), 0.0, rastgele=random.Random(1), kayit=lambda m: None)
        rc.sonraki = 1000.0
        self.assertTrue(rc.ayar_guncelle({"replik_aralik_sn": [12, 18], "goz_kas": False}, 10.0))
        self.assertEqual(rc.ayar["replik_aralik_sn"], [12, 18])
        self.assertLessEqual(rc.sonraki, 28.0)          # kısalan aralık sıradaki repliği öne aldı
        self.assertFalse(rc.ayar_guncelle({"replik_aralik_sn": [12, 18]}, 11.0))   # değişiklik yok
        rc.ayar_guncelle({"replik": False}, 12.0)
        self.assertIsNone(rc.adim(2000.0, True, lambda: baglam()))

    def test_gece_ve_aygit(self):
        self.assertTrue(rp.gece_mi(3, [0, 7]))
        self.assertFalse(rp.gece_mi(7, [0, 7]))
        self.assertTrue(rp.gece_mi(23, [22, 6]) and rp.gece_mi(2, [22, 6]))
        self.assertFalse(rp.gece_mi(3, []))
        with tempfile.TemporaryDirectory() as d:
            yol = os.path.join(d, "pcm")
            with open(yol, "w") as f:
                f.write("00-00: MAI PCM i2s-hifi-0 : : playback 1\n")
            self.assertFalse(rp.kayit_aygiti_var(yol))
            with open(yol, "a") as f:
                f.write("01-00: USB Audio : USB Audio : playback 1 : capture 1\n")
            self.assertTrue(rp.kayit_aygiti_var(yol))
            self.assertIsNone(rp.kayit_aygiti_var(os.path.join(d, "yok")))


class Secim(unittest.TestCase):
    def yeni(self, h, tohum=1):
        return rp.Replikci(h, 0.0, rastgele=random.Random(tohum), kayit=lambda *_: None)

    def test_torba_bitmeden_tekrar_yok(self):
        h = havuz(*({"metin": f"Söz {i}", "duygu": "notr"} for i in range(30)))
        rc = self.yeni(h)
        b = baglam()
        ilk = [rc.sec(b)[0] for _ in range(30)]
        self.assertEqual(len(set(ilk)), 30)
        sonra = [rc.sec(b)[0] for _ in range(rp.SON_ENGEL)]
        self.assertFalse(set(sonra) & set(ilk[-rp.SON_ENGEL:]))             # yenilenen torbada son gösterilenler yok

    def test_kosullarin_hepsi(self):
        h = havuz({"metin": "Pazartesi sabahı", "duygu": "notr", "kosul": ["sabah", "pazartesi"]},
                  {"metin": "Her zaman", "duygu": "notr"})
        rc = self.yeni(h)
        self.assertEqual({rc.sec(baglam(lt=zaman(saat=8)))[0] for _ in range(6)}, {"Her zaman"})     # salı sabah
        b = baglam(lt=zaman(gun=30, ay=11, saat=8))
        self.assertIn("Pazartesi sabahı", {rc.sec(b)[0] for _ in range(6)})

    def test_goz_haline_uyar(self):
        h = havuz({"metin": "Uykum var", "duygu": "uykulu"}, {"metin": "Neşeliyim", "duygu": "mutlu"},
                  {"metin": "Merak", "duygu": "merakli"})
        rc = self.yeni(h)
        for ruh in ("uykulu", "uyuyor"):
            self.assertEqual({rc.sec(baglam(), ruh=ruh)[0] for _ in range(4)}, {"Uykum var"})
        self.assertNotIn("Uykum var", {rc.sec(baglam(), ruh="uyanik")[0] for _ in range(10)})

    def test_mizac_ve_ifade_agirligi(self):
        h = havuz(*([{"metin": f"Mutlu {i}", "duygu": "mutlu"} for i in range(50)]
                    + [{"metin": f"Merak {i}", "duygu": "merakli"} for i in range(50)]))
        rc = self.yeni(h, tohum=7)
        secilen = collections.Counter(rc.sec(baglam(), ifade="mutlu", mizac=gz.MIZACLAR["neseli"])[1]
                                      for _ in range(40))
        self.assertGreater(secilen["mutlu"], 2 * secilen["merakli"], secilen)

    def test_gercek_degerle_sigmayan_gosterilmez(self):
        rc = self.yeni([rp.Replik("{sicaklik}" + "x" * (rp.SUTUN - 2), "notr")])
        self.assertIsNone(rc.sec(baglam(sicaklik=123.0)))
        self.assertEqual(rc.sigmayan, 1)


class Zamanlama(unittest.TestCase):
    def yeni(self, ayar=None, tohum=3):
        h = havuz(*({"metin": f"Söz {i}", "duygu": "mutlu"} for i in range(200)))
        return rp.Replikci(h, 0.0, ayar=ayar, rastgele=random.Random(tohum), kayit=lambda *_: None)

    def kos(self, rc, bas, son, uygun=lambda t: True, lt=None, adim=0.25):
        """[(başlangıç, sözün görünmesi, bitiş, metin)]"""
        b = baglam(lt=lt or zaman(saat=15))
        olan, t = [], bas
        while t < son:
            g = rc.adim(t, uygun(t), lambda: b)
            if g and (not olan or olan[-1][3] is not None and olan[-1][2] is not None):
                olan.append([t, None, None, None])
            if g and g.metin and olan[-1][1] is None:
                olan[-1][1], olan[-1][3] = t, g.metin
            if not g and olan and olan[-1][2] is None:
                olan[-1][2] = t
            t += adim
        return olan

    def test_seyrek_ve_kisa_ifade_once(self):
        # varsayılan: ilki 15-30 sn, sonra 25-40 sn'de bir, 6-8 sn görünür
        olan = self.kos(self.yeni(), 0.0, 3600.0)
        self.assertTrue(70 <= len(olan) <= 100, len(olan))
        self.assertTrue(15 <= olan[0][0] <= 30.25)
        for bas, metin_bas, bitis, _ in olan[:-1]:
            self.assertAlmostEqual(metin_bas - bas, rp.HAZIRLIK_SN, delta=0.26)   # gözler önce ifadeye geçer
            self.assertTrue(5.7 <= bitis - metin_bas <= 8.3, bitis - metin_bas)
        for (_, _, bitis, _), (bas2, _, _, _) in zip(olan, olan[1:]):
            self.assertTrue(24.7 <= bas2 - bitis <= 40.3, bas2 - bitis)

    def test_eski_seyrek_aralik_ayarla(self):
        olan = self.kos(self.yeni({"replik_aralik_sn": [120, 300], "replik_ilk_sn": [40, 90]}), 0.0, 3600.0)
        self.assertTrue(12 <= len(olan) <= 32, len(olan))
        self.assertTrue(40 <= olan[0][0] <= 90.25)

    def test_uygun_degilken_cikmaz_uygun_olunca_hemen(self):
        rc = self.yeni()
        self.assertEqual(self.kos(rc, 0.0, 1000.0, uygun=lambda t: False), [])
        olan = self.kos(rc, 1000.0, 1010.0)
        self.assertEqual(olan[0][0], 1000.0)

    def test_etkin_duruma_gecince_hemen_biter(self):
        rc = self.yeni()
        olan = self.kos(rc, 0.0, 200.0, uygun=lambda t: t < 90.25)
        self.assertTrue(olan)
        self.assertLessEqual(olan[-1][2] or 999, 90.25)
        self.assertFalse(rc.suruyor(200.0))

    def test_gece(self):
        self.assertEqual(self.kos(self.yeni({"replik_gece_carpani": 0}), 0.0, 3600.0, lt=zaman(saat=3)), [])
        seyrek = {"replik_gece_carpani": 4}
        gunduz = len(self.kos(self.yeni(seyrek), 0.0, 6 * 3600.0, lt=zaman(saat=15)))
        gece = len(self.kos(self.yeni(seyrek), 0.0, 6 * 3600.0, lt=zaman(saat=3)))
        self.assertTrue(0 < gece < gunduz / 2, (gece, gunduz))               # çarpan 4: gece seyrek
        varsayilan = len(self.kos(self.yeni(), 0.0, 6 * 3600.0, lt=zaman(saat=3)))
        self.assertGreater(varsayilan, gunduz * 0.8)                          # varsayılan çarpan 1: gece kuralı kapalı
        self.assertTrue(self.kos(self.yeni({"replik_gece": []}), 0.0, 3600.0, lt=zaman(saat=3)))

    def test_istenince_gece_de_bir_kez(self):
        rc = self.yeni({"replik_gece_carpani": 0})
        gece = baglam(lt=zaman(saat=3))
        self.assertIsNone(rc.adim(100.0, True, lambda: gece))
        rc.iste(200.0)
        self.assertIsNotNone(rc.adim(200.0, True, lambda: gece))           # denetim `replik`
        self.assertFalse(rc.zorla)

    def test_kapali(self):
        self.assertEqual(self.kos(self.yeni({"replik": False}), 0.0, 3600.0), [])


if __name__ == "__main__":
    unittest.main()
