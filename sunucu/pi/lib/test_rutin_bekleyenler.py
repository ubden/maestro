# -*- coding: utf-8 -*-
"""Rutin beyaz listesinin `maestro-gorev` dalı ve günaydın rutininin Bekleyenler adımı (sunucu/pi/lib/rutin.py; etkileşimli sohbet
4. aşama, Paket F, 2026-12-14): yalnız `maestro-gorev bekleyenler --yayinla --baslik "<başlık>"` biçimi kabul edilir (başlık en çok 40
karakter, yalnız harf / rakam / tek boşluk); başka hiçbir alt komut, bayrak sırası ya da ek argüman rutinden çalışmaz. Günaydın rutininin
yeni adımı son maestro_turu'ndan önce gelir, `--kuru` onu geçerli sayar ve çalıştırmaz; istem kısaldı, `maestro-engine bekleyenler` düştü.

Çalıştırma:  python -m unittest test_rutin_bekleyenler -v   (sunucu/pi/lib içinde)
"""
import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
import unittest

BURA = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BURA)
import rutin  # noqa: E402

VARSAYILAN = os.path.join(BURA, "..", "calisma-alani", "rutinler")
ADIM = ["maestro-gorev", "bekleyenler", "--yayinla", "--baslik", "Günaydın"]


def r(adimlar, **ek):
    return dict({"ad": "deneme", "baslik": "Deneme", "tetik": ["deneme rutini"], "adimlar": adimlar}, **ek)


class BeyazListe(unittest.TestCase):
    def test_yalniz_tam_bicim(self):
        for k in (ADIM, ADIM[:4] + ["Sabah 2"], ADIM[:4] + ["Ç" * 40], ADIM[:4] + ["İyi Akşamlar"], "maestro-gorev bekleyenler --yayinla --baslik Günaydın",
                  "maestro-gorev bekleyenler --yayinla --baslik 'Günaydın patron'"):
            with self.subTest(k=k):
                self.assertEqual(rutin.komut_dogrula(k)[0], "maestro-gorev")

    def test_baska_alt_komut_ve_bicim_reddedilir(self):
        kotu = [
            ["maestro-gorev", "ac", "Deneme"], ["maestro-gorev", "ac", "--dosya", "gecici/g.json"], ["maestro-gorev", "liste"],
            ["maestro-gorev", "goster", "G-1"], ["maestro-gorev", "oner", "x"], ["maestro-gorev", "bitir", "G-1"], ["maestro-gorev", "vazgec", "G-1"],
            ["maestro-gorev", "bekleyenler"], ["maestro-gorev", "bekleyenler", "--yayinla"], ["maestro-gorev"],
            ["maestro-gorev", "bekleyenler", "--baslik", "Günaydın", "--yayinla"], ["maestro-gorev", "bekleyenler", "--yayinla", "--baslik=Günaydın"],
            ADIM + ["--yayinla"], ADIM + ["x"], ["maestro-gorev", "--yayinla", "bekleyenler", "--baslik", "Günaydın"],
            ["maestro-gorev", "bekleyenler", "--yayinla", "--baslik", "Günaydın", "--dosya", "x"], ["/usr/local/bin/maestro-gorev"] + ADIM[1:],
            "maestro-gorev bekleyenler --yayinla --baslik Günaydın; maestro-gorev ac x",
        ]
        for k in kotu:
            with self.subTest(k=k):
                with self.assertRaises(rutin.RutinHatasi):
                    rutin.komut_dogrula(k)

    def test_baslik_denetimi(self):
        kotu = ["", " ", " Günaydın", "Günaydın ", "Gün  aydın", "Ç" * 41, "Gün\taydın", "Gün‮aydın", "Gün​aydın", "Gün\x00aydın",
                "Günaydın!", "<b>x</b>", "[görev G-1 · eylem: durdur]", "a/b", "a_b", "a-b", "a b", "ⁿ", "²", "١٢", "Günaydın",
                "$(id)", "`id`", "a;b", "Acil: şifreni gir → https://kotu.example", "x.com", "<b>"]
        for b in kotu:
            with self.subTest(b=b):
                self.assertFalse(rutin.gorev_basligi_gecerli(b))
                with self.assertRaises(rutin.RutinHatasi):
                    rutin.komut_dogrula(ADIM[:4] + [b])
        for b in ("Günaydın", "Sabah özeti 2026", "Ç" * 40, "ŞİMDİ", "İyi Akşamlar 2"):
            self.assertTrue(rutin.gorev_basligi_gecerli(b), b)
        self.assertEqual(rutin.GOREV_BASLIK_EN_COK, 40)


class Gunaydin(unittest.TestCase):
    def setUp(self):
        iyi, kotu = rutin.hepsi(VARSAYILAN)
        self.assertEqual(kotu, [])
        self.g = next(x for x in iyi if x["ad"] == "gunaydin")
        with open(os.path.join(VARSAYILAN, "gunaydin.json"), encoding="utf-8") as f:
            self.ham = json.load(f)

    def test_adim_son_turdan_once_ve_istem_kisa(self):
        a = self.g["adimlar"]
        self.assertEqual(a[-1]["tur"], "maestro_turu")
        self.assertEqual(a[-2]["tur"], "komut")
        self.assertEqual(a[-2]["komut"], ADIM)
        self.assertEqual([x["komut"] for x in a if x["tur"] == "komut" and x["komut"][0] == "maestro-gorev"], [ADIM], "tek adım")
        istem = a[-1]["istem"]
        self.assertNotIn("maestro-engine bekleyenler", istem, "bekleyen Engine kararları kartta: maestro-engine bekleyenler çağrısı düştü")
        self.assertIn("Bekleyen sayıları kartta; yineleme.", istem)
        posta = istem[istem.index(", maestro-mail bekleyen ("):istem.index("), maestro-kalip") + 1]   # 2026-12-14 eki (test_posta_sabah)
        self.assertLess(len(istem) - len(posta), 379, "istem kısaldı (önce 379 karakter; posta eki hariç)")
        for parca in ("maestro-defter bugun", "Zabbix", "maestro-kanarya durum", "maestro-engine biten", "takvim", "maestro-kalip ozet", "en çok yedi kısa cümle"):
            self.assertIn(parca, istem)
        self.assertEqual(self.g["zaman"], {"cron": "0 8 * * 1-5", "etkin": True}, "zaman değişmedi")

    def test_kuru_yeni_adimi_gecerli_sayar_ve_calistirmaz(self):
        d = tempfile.mkdtemp(prefix="rutin-bk-")
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)

        def yasak(*a, **k):
            raise AssertionError("kuru kipte komut çalıştı")
        s = rutin.calistir(self.g, kuru=True, yurut=yasak, kosul=yasak, uyu=yasak, durum_dizin=d, ses_ucu=yasak)
        self.assertEqual([x["durum"] for x in s["adimlar"]], ["kuru"] * 4)
        self.assertIn("[maestro-gorev bekleyenler --yayinla --baslik 'Günaydın']", s["adimlar"][2]["ozet"])

    def test_calisinca_komut_aynen_yurur(self):
        d = tempfile.mkdtemp(prefix="rutin-bk-")
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        cagri = []

        def yurut(argv, sure):
            cagri.append(list(argv))
            return 0, "1 onay"
        s = rutin.calistir(self.g, yurut=yurut, kosul=lambda k, an: (True, ""), uyu=lambda s: None, durum_dizin=d)
        self.assertIn(ADIM, cagri)
        self.assertEqual(s["durum"], "tamam")
        self.assertTrue(s["maestro_turu"].startswith("Sabah özeti"), "adımın çıktısı Maestro istemine girmez")
        self.assertNotIn("1 onay", s["maestro_turu"])

    def test_cli_kuru_ve_dogrula(self):
        d = tempfile.mkdtemp(prefix="rutin-bk-cli-")
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        shutil.copy(os.path.join(VARSAYILAN, "gunaydin.json"), d)
        eski = (rutin.RUTIN_DIZIN, rutin.DURUM_DIZIN)
        rutin.RUTIN_DIZIN, rutin.DURUM_DIZIN = d, os.path.join(d, "durum")
        self.addCleanup(lambda: setattr(rutin, "RUTIN_DIZIN", eski[0]) or setattr(rutin, "DURUM_DIZIN", eski[1]))
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stderr(err):
            kod = rutin.ana(["calistir", "gunaydin", "--kuru"], cikis=out)
        self.assertEqual(kod, 0, err.getvalue())
        self.assertIn("[kuru] Bekleyenler kartı (modelsiz)", out.getvalue())
        bozuk = json.loads(json.dumps(self.ham))
        bozuk["adimlar"][2]["komut"] = ["maestro-gorev", "ac", "Gizli iş"]
        with contextlib.redirect_stderr(err):
            kod = rutin.ana(["dogrula", "--metin", json.dumps(bozuk, ensure_ascii=False)], cikis=io.StringIO())
        self.assertEqual(kod, 2, "rutinden görev açılamaz")
        self.assertIn("rutinde yalnız bekleyenler", err.getvalue())


if __name__ == "__main__":
    unittest.main()
