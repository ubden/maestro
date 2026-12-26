"""ogretme.py ve maestro-ogren sınamaları (göstererek öğretme, 2026-12-11). Çalıştırma: python -m pytest sunucu/pi/lib/test_ogretme.py"""
import contextlib
import importlib.machinery
import importlib.util
import io
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ogretme  # noqa: E402

GOOGLE = """await page.goto('https://business.google.com/locations');
await page.getByRole('link', { name: 'Ubden Teknoloji' }).click();
await page.getByRole('button', { name: 'Güncelleme ekle' }).click();
await page.getByRole('textbox', { name: 'Güncellemenizi yazın' }).fill('Yeni ürünümüz yayında! \\'Ubden\\' ile tanışın.');
await page.getByRole('button', { name: 'Fotoğraf ekle' }).setInputFiles('C:\\\\Users\\\\x\\\\gorsel.jpg');
await page.getByRole('button', { name: 'Yayınla' }).click();
"""


class Isle(unittest.TestCase):
    def test_google_akisi(self):
        s = ogretme.isle(GOOGLE)
        self.assertEqual(s["ret"], [])
        b = s["betik"]
        self.assertNotIn("Yeni ürünümüz", b, "yazılan değer betikte kalmamalı")
        self.assertNotIn("gorsel.jpg", b, "yüklenen dosyanın yolu betikte kalmamalı")
        self.assertIn(".fill(P.guncellemenizi_yazin);", b)
        self.assertIn(".setInputFiles(P.gorsel);", b)
        self.assertEqual([(p["ad"], p["tur"]) for p in s["parametreler"]], [("guncellemenizi_yazin", "metin"), ("gorsel", "dosya")])
        self.assertNotIn("deger", json.dumps(s["parametreler"]), "parametre kaydında değer yok")
        # kapı yayın düğmesinin hemen önünde
        satirlar = b.splitlines()
        i = next(n for n, x in enumerate(satirlar) if "name: 'Yayınla'" in x)
        self.assertIn("if (P.kuru)", satirlar[i - 1])
        self.assertIn("ONAY KAPISI", satirlar[i - 2])
        self.assertEqual(s["kapi"], 6)
        self.assertEqual(b.count("if (P.kuru)"), 1)
        # dil denetimi ilk gezinmeden sonra
        self.assertIn("P.dil", satirlar[2])
        self.assertTrue(b.rstrip().endswith("return page.url();"))

    def test_dinamik_kimlik_reddedilir(self):
        for satir, neden in (("await page.locator('#ember1234').click();", "çerçeve"),
                             ("await page.locator('#c4f2a91be').click();", "rastgele"),
                             ("await page.locator('[id=\"input-12345\"]').fill('x');", "id"),
                             ("await page.locator('#\\:r1\\:').click();", "")):
            with self.subTest(satir=satir):
                s = ogretme.isle("await page.goto('https://ornek.com');\n" + satir)
                self.assertEqual(len(s["ret"]), 1, s)
                self.assertNotIn("'x'", json.dumps(s["ret"]), "ret kaydında değer gizli")
        s = ogretme.isle("await page.getByRole('button', { name: 'Kaydet 2024' }).click();")
        self.assertEqual(s["ret"], [], "getByRole adındaki sayı dinamik kimlik değil")

    def test_parola_gizli_parametre(self):
        s = ogretme.isle("await page.getByLabel('Şifre').fill('cokgizli');\nawait page.getByRole('button', { name: 'Giriş' }).click();")
        p = s["parametreler"][0]
        self.assertEqual(p["tur"], "gizli")
        self.assertNotIn("cokgizli", s["betik"])
        self.assertIsNone(s["kapi"])
        self.assertTrue(any("KAPISIZ" in u for u in s["uyarilar"]))

    def test_eklenti_sayfasi_ve_bos(self):
        s = ogretme.isle("await page.goto('chrome-extension://mmlmfjhmonkocbjadbfplnigmagldckm/connect.html');\n")
        self.assertEqual(s["adimlar"], 0)
        self.assertTrue(s["ret"])

    def test_ad_cakismasi_ve_ozet(self):
        k = set()
        self.assertEqual([ogretme.ad_uret("Metin", k), ogretme.ad_uret("metin", k), ogretme.ad_uret("123", k)], ["metin", "metin_2", "metin_123"])
        self.assertEqual(ogretme.ad_uret("kuru", set()), "kuru_2", "ayrılmış ad")
        a = ogretme.param_ozeti({"m": "x"}, {"g": "C:/a.jpg"})
        self.assertEqual(a, ogretme.param_ozeti({"m": "x"}, {"g": "C:/a.jpg"}))
        self.assertNotEqual(a, ogretme.param_ozeti({"m": "y"}, {"g": "C:/a.jpg"}))
        self.assertEqual(ogretme.eksik_parametreler({"parametreler": [{"ad": "m"}, {"ad": "g"}]}, {"m": "1"}, {}), ["g"])


class IzinKapali(unittest.TestCase):
    """maestro-ajan 120: merkez öğretme izni kapalı diye reddetti. Kayıtta ve tekrarda ayrı ileti, çıkış 3, ikinci deneme yok."""

    def setUp(self):
        yol = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "bin", "maestro-ogren")
        y = importlib.machinery.SourceFileLoader("maestro_ogren_sinama", yol)
        self.m = importlib.util.module_from_spec(importlib.util.spec_from_loader(y.name, y))
        y.exec_module(self.m)
        g = tempfile.TemporaryDirectory()
        self.addCleanup(g.cleanup)
        self.m.KOK, self.m.GELEN = g.name, g.name
        self.is_ = os.path.join(g.name, "ornek-is")
        os.makedirs(self.is_)
        with open(os.path.join(self.is_, "meta.json"), "w", encoding="utf-8") as f:
            json.dump({"parametreler": [], "ret": [], "kapi": 3, "ozet": "o1"}, f)
        self.cagri, self.izin, self.yanit = [], True, (120, None, "bu ajanda göstererek öğretme izni kapalı")
        self.m.gosterge = lambda *a, **k: self.cagri.append(("gosterge",) + a) or 0

        def ajan_cmd(*arg, json_=True, zaman=None):
            if arg == ("liste",):
                return 0, [{"id": "aj_000000000001", "ad": "Ana PC", "izinler": {"ogretme": self.izin}}], ""
            self.cagri.append(arg)
            return self.yanit
        self.m.ajan_cmd = ajan_cmd

    def kos(self, *arg):
        cikti, hata = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(cikti), contextlib.redirect_stderr(hata):
            kod = self.m.ana([*arg, "--ajan", "Ana PC"])
        return kod, cikti.getvalue(), hata.getvalue()

    def denetle(self, kod, cikti, hata, bas):
        self.assertEqual((kod, cikti), (3, ""), hata)
        self.assertTrue(hata.startswith("maestro-ogren: %s başlamadı: Ana PC cihazında öğretme izni kapalı." % bas), hata)
        self.assertIn("patron konsoldaki ajan kartından açar", hata)
        self.assertIn("yeniden deneme", hata)

    def test_kayit(self):
        # izin liste ile baslat arasında kapandı: merkez 120 verir; kayıt durumu ve göstergesi yazılmaz
        k = self.kos("baslat", "yeni-is")
        self.denetle(*k, "Kayıt")
        self.assertNotIn("etik", k[2])
        self.assertEqual([c[:3] for c in self.cagri], [("tarayici-kayit", "aj_000000000001", "baslat")])
        self.assertFalse(os.path.exists(os.path.join(self.m.KOK, "durum.json")))
        self.cagri, self.izin = [], False
        self.denetle(*self.kos("baslat", "yeni-is"), "Kayıt")
        self.assertEqual(self.cagri, [], "izin kapalı görünüyorsa merkeze kayıt isteği gitmez")

    def test_tekrar(self):
        k = self.kos("kuru", "ornek-is")
        self.denetle(*k, "Tekrar")
        self.assertIn("Betik hiç çalıştırılmadı, hata betikte değil", k[2])
        self.assertEqual([c[:2] for c in self.cagri], [("tarayici-tekrar", "aj_000000000001")], "bir kez denenir")
        self.assertFalse(os.path.exists(os.path.join(self.is_, "son-kuru.json")), "başarısız kuru koşu yayına kapı açmaz")

    def test_yayin(self):
        son = os.path.join(self.is_, "son-kuru.json")
        with open(son, "w", encoding="utf-8") as f:
            json.dump({"ozet": self.m.ogretme.param_ozeti({}, {}), "betik": "o1", "zaman": self.m.time.time()}, f)
        self.denetle(*self.kos("yayinla", "ornek-is"), "Tekrar")
        self.assertEqual(len(self.cagri), 1, "bir kez denenir")
        self.assertTrue(os.path.exists(son), "yayın olmadı: kuru koşu izni harcanmaz")

    def test_baska_hata_izin_diye_gosterilmez(self):
        self.yanit = (1, None, "betik satır 4: öğe bulunamadı")
        kod, _, hata = self.kos("kuru", "ornek-is")
        self.assertEqual(kod, 1)
        self.assertIn("betik satır 4", hata)
        self.assertNotIn("izni kapalı", hata)


if __name__ == "__main__":
    unittest.main()
