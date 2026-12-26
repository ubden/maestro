# -*- coding: utf-8 -*-
"""Hafıza sınavı (hafiza_sinav.py) sınamaları: depodaki uydurma sınavın puanı ve soru türü dağılımı, özel / uydurma seçimi,
uydurma koşunun çağıranın hafızasına ve S3'e dokunmaması. Gecikme ölçülür ama eşik değildir (makineye bağlıdır).

Çalıştırma:  python -m unittest test_hafiza_sinav_uydurma -v   (sunucu/pi/lib içinde)
"""
import collections
import glob
import json
import os
import re
import tempfile
import unittest
from unittest import mock

import test_hafiza as th                       # sys.path'e bu klasörü ekler
import hafiza as h
import hafiza_sinav as hs
import test_ayar as ta

YANILTICI = 14                                 # dosyanın sonundaki, hiçbir sorunun beklemediği kayıtlar
SORU_SOZCUGU = set("ne nerede hangi hangileri kim kac nasil".split())
MI = {"mi", "mu"}                              # katlanmış: mı/mi, mu/mü


def uydurma():
    return hs.yukle(hs.VERI)


def degistir(**alanlar):
    s = uydurma()
    for ad, deger in alanlar.items():
        setattr(s, ad, deger)
    return s


def kacanlar(s):
    return {k["soru"] for k in s["ilk3_disi"]}


class Puan(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.s = hs.kos(None, None, uydurma())

    def test_puan(self):
        s = self.s
        self.assertEqual((s["toplam"], s["sayilan"], s["atlanan"]), (67, 67, []))
        self.assertEqual(s["oran3"], 1.0, hs.rapor(s))
        self.assertGreaterEqual(s["oran1"], 0.95, hs.rapor(s))
        self.assertGreater(s["gecikme_ms"]["p95"], 0)
        self.assertGreaterEqual(s["gecikme_ms"]["p95"], s["gecikme_ms"]["ortanca"])

    def test_es_ad_ayari_bosken_yalniz_es_adina_dayanan_soru_duser(self):
        s = hs.kos(None, None, degistir(es_anlam=""))
        self.assertEqual(kacanlar(s), {"karım"})
        self.assertEqual(s["ilk3"], 66)

    def test_bozuk_es_ad_ayarinda_arama_surer(self):
        for bozuk in (",,|,", "tek", "!!!,???", "|"):
            s = hs.kos(None, None, degistir(es_anlam=bozuk))
            self.assertEqual((s["sayilan"], kacanlar(s)), (67, {"karım"}), bozuk)

    def test_kurulumun_es_ad_ayari_sonucu_degistirmez(self):
        ta.yalit(self), ta.ayarla(MAESTRO_HAFIZA_ES_ANLAM="eşim,karım,Nermin|televizyon,karavan")
        s = hs.kos(None, None, uydurma())
        self.assertEqual((s["ilk1"], s["ilk3"]), (self.s["ilk1"], self.s["ilk3"]))


class Veri(unittest.TestCase):
    """Sınavın zorluğu soru türlerinin dağılımından gelir: soru değişince sayılar bilerek güncellenir."""

    def setUp(self):
        self.sorular = uydurma()
        self.kayitlar = [k["baslik"] for k in self.sorular.kayitlar]

    def beklenen(self):
        return [[s["baslik"]] if isinstance(s["baslik"], str) else s["baslik"] for s in self.sorular]

    def test_bicim(self):
        self.assertEqual(len({s["soru"].lower() for s in self.sorular}), 67, "soru tekrarı yok")
        self.assertEqual(len(set(self.kayitlar)), len(self.kayitlar), "başlık tekrarı yok")
        beklenen = {b for bs in self.beklenen() for b in bs}
        self.assertEqual(beklenen, set(self.kayitlar[:-YANILTICI]), "her hedef kaydın sorusu var; yanıltıcıların yok")
        for k in self.sorular.kayitlar:
            self.assertLessEqual(set(k), {"baslik", "etiket", "tur", "metin", "koken", "durum", "gun", "kullanim"}, k["baslik"])
            self.assertIn(k["tur"], h.TURLER, k["baslik"])
            self.assertIn(k["koken"], h.KOKENLER, k["baslik"])

    def test_adresler_ozel_ya_da_belge_araligindan(self):
        with open(hs.VERI, encoding="utf-8") as f:
            metin = f.read()
        for ip in re.findall(r"\d+\.\d+\.\d+\.\d+", metin):
            self.assertRegex(ip, r"^(192\.168\.1|192\.0\.2|198\.51\.100|203\.0\.113)\.")
        self.assertEqual(re.findall(r"[\w.+-]+@[\w-]+\.\w+|https?://\S+", metin), [])

    def test_soru_turleri(self):
        n = collections.Counter()
        with mock.patch.object(h, "ES_GRUPLAR", h._es_hazirla(self.sorular.es_anlam)):
            for s, b in zip(self.sorular, self.beklenen()):
                kv, sz = h.kavramlar(s["soru"]), set(h.katla(s["soru"]).split())
                es = sum(bool(k["es"]) for k in kv)
                n.update({"iki beklenenli": len(b) > 1, "tek sözcük": len(s["soru"].split()) == 1, "eş anlam": es > 0,
                          "iki eş anlam": es > 1, "kesme işareti": "'" in s["soru"], "evet/hayır": bool(sz & MI),
                          "soru sözcüğü": bool(sz & SORU_SOZCUGU), "emir ya da ad": not sz & (MI | SORU_SOZCUGU),
                          "nasıl": "nasil" in sz, "sayı ya da tarih": any(x.isdigit() for k in kv for x in k["kokler"]),
                          "tek kavram": len(kv) == 1, "dört ve çok kavram": len(kv) > 3})
        self.assertEqual(dict(n), {
            "iki beklenenli": 3, "tek sözcük": 3, "eş anlam": 31, "iki eş anlam": 8, "kesme işareti": 19, "evet/hayır": 19,
            "soru sözcüğü": 21, "emir ya da ad": 27, "nasıl": 6, "sayı ya da tarih": 4, "tek kavram": 4, "dört ve çok kavram": 25})


class Secim(th.Temel):
    """Özel dosya varsa o (gerçek arşivde), yoksa uydurma (geçici arşivde); hangisinin koştuğu çıktıda yazar."""

    def setUp(self):
        super().setUp()
        p = mock.patch.dict(os.environ, MAESTRO_CALISMA=self.tmp)
        p.start()
        self.addCleanup(p.stop)
        self.kimlik = self.ekle("Balkon çiçekleri", "haftada iki kez sulanır", "--etiket", "ev")

    def ozel_yaz(self, metin):
        os.makedirs(os.path.dirname(hs.ozel_yol()), exist_ok=True)
        with open(hs.ozel_yol(), "w", encoding="utf-8") as f:
            f.write(metin if isinstance(metin, str) else json.dumps(metin, ensure_ascii=False))

    def test_ozel_yol(self):
        self.assertEqual(hs.ozel_yol().replace("\\", "/"), self.tmp.replace("\\", "/") + "/.claude/basvuru/hafiza_sinav-ozel.json")
        with mock.patch.dict(os.environ):
            del os.environ["MAESTRO_CALISMA"]
            self.assertEqual(hs.ozel_yol(), os.path.join(os.path.expanduser("~/maestro"), ".claude", "basvuru", "hafiza_sinav-ozel.json"))

    def test_ozel_yoksa_uydurma_kosar(self):
        kod, out, err = self.cagir("sinav")
        self.assertEqual(kod, 0, err + out)
        self.assertTrue(out.startswith("koşan sınav: uydurma (bu kuruluma özel sınav yok; uydurma kayıtlar, geçici arşivde) · "), out)
        self.assertIn("hafıza sınavı: 67 soru (sayılan 67, atlanan 0)", out)
        self.assertIn("arama süresi: ortanca", out)
        kod, out, _ = self.cagir("sinav", "--json")
        j = json.loads(out)
        self.assertEqual((kod, j["sinav"], j["veri"]), (0, "uydurma", hs.VERI))

    def test_ozel_varsa_o_kosar_ve_gercek_arsivde_arar(self):
        self.ozel_yaz({"surum": 1, "sorular": [{"soru": "balkon çiçekleri ne zaman sulanır", "beklenen": [self.kimlik]},
                                               {"soru": "karavanın modeli ne", "beklenen": ["20200101-yok-000000"]}]})
        once = h.db().execute("SELECT * FROM kayit").fetchall()
        kod, out, err = self.cagir("sinav")
        self.assertEqual(kod, 0, err + out)
        self.assertTrue(out.startswith("koşan sınav: özel (gerçek arşivde) · " + hs.ozel_yol()), out)
        self.assertIn("2 soru (sayılan 1, atlanan 1) · ilk-1 %100 (1)", out)
        self.assertEqual(h.db().execute("SELECT * FROM kayit").fetchall(), once, "sınav sayaçlara dokunmaz")
        kod, out, _ = self.cagir("sinav", "--json")
        self.assertEqual((json.loads(out)["sinav"], json.loads(out)["veri"]), ("özel", hs.ozel_yol()))

    def test_verilen_dosya_ikisinden_de_once_gelir(self):
        self.ozel_yaz({"sorular": []})
        yol = os.path.join(self.tmp, "s.json")
        with open(yol, "w", encoding="utf-8") as f:
            json.dump([{"soru": "balkon", "baslik": "balkon çiçekleri"}], f)          # düz liste de olur
        kod, out, _ = self.cagir("sinav", "--veri", yol)
        self.assertEqual(kod, 0, out)
        self.assertTrue(out.startswith("koşan sınav: dosya · " + yol), out)

    def test_bozuk_ozel_dosyada_uydurmaya_dusulmez(self):
        for metin in ("{bozuk", ""):
            self.ozel_yaz(metin)
            kod, out, err = self.cagir("sinav")
            self.assertEqual((kod, out), (1, ""), metin)
        self.ozel_yaz({"sorular": []})
        kod, out, _ = self.cagir("sinav")
        self.assertEqual(kod, 1, "sorusuz özel dosya geçmiş sayılmaz")
        self.assertIn("koşan sınav: özel", out)
        self.assertIn("KALDI", out)
        os.remove(hs.ozel_yol())
        os.mkdir(hs.ozel_yol())                                                       # okunamayan yol
        with self.assertRaises(SystemExit) as e:
            hs.yukle()
        self.assertIn("hafıza sınavı (özel) okunamadı", str(e.exception.code))

    def test_uydurma_kosu_cagiranin_hafizasina_ve_s3e_dokunmaz(self):
        gecici = os.path.join(self.tmp, "gecici")
        os.mkdir(gecici)
        yollar, s3, once = (h.CALISMA, h.DB, h.S3, h.ES_GRUPLAR), dict(self.s3.d), h.db().execute("SELECT * FROM kayit").fetchall()
        with mock.patch.object(tempfile, "tempdir", gecici), mock.patch("subprocess.run", side_effect=AssertionError("süreç açıldı")):
            self.assertEqual(hs.kos(None, None, uydurma())["sayilan"], 67)
            self.assertEqual(glob.glob(gecici + "/*"), [], "geçici arşiv silinir")
            with self.assertRaises(KeyError):
                hs.kos(None, None, degistir(kayitlar=[{"metin": "başlıksız"}]))
            self.assertEqual(glob.glob(gecici + "/*"), [], "hatada da silinir")
        self.assertEqual((h.CALISMA, h.DB, h.S3, h.ES_GRUPLAR), yollar)
        self.assertEqual(self.s3.d, s3)
        self.assertEqual(h.db().execute("SELECT * FROM kayit").fetchall(), once)

    def test_komut_satiri_verilen_klasordeki_hafizayi_sinar(self):
        """hafiza_sinav.py --lib <klasör>: eski ve yeni arama aynı soruyla ölçülür."""
        with open(os.path.join(self.tmp, "hafiza.py"), "w", encoding="utf-8") as f:
            f.write("import sys\nsys.path.insert(0, %r)\nfrom hafiza import *\nfrom hafiza import _es_hazirla\n"
                    "def arama(c, q, n, esnek=False):\n    return [], ''\n" % hs.BURA)
        with mock.patch("builtins.print") as p:
            self.assertEqual(hs.ana(["--lib", self.tmp, "--veri", hs.VERI]), 1)
            self.assertIn("ilk-3 %0 (0)", p.call_args[0][0])
            self.assertEqual(hs.ana(["--veri", hs.VERI, "--json"]), 0)
            self.assertEqual(json.loads(p.call_args[0][0])["sayilan"], 67)
        self.ozel_yaz({"sorular": [{"soru": "balkon", "baslik": "balkon"}]})
        with mock.patch("builtins.print") as p:
            self.assertEqual(hs.ana([]), 0, "arşiv: MAESTRO_CALISMA altındaki")
            self.assertIn("koşan sınav: özel", p.call_args[0][0])
        ozel = hs.ozel_yol()
        with mock.patch.dict(os.environ, MAESTRO_CALISMA=os.path.join(self.tmp, "bos")), self.assertRaises(SystemExit) as e:
            hs.ana(["--veri", ozel])
        self.assertIn("hafıza arşivi yok", str(e.exception.code))


if __name__ == "__main__":
    unittest.main()
