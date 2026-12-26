# -*- coding: utf-8 -*-
"""maestro-tur-ozet (tur_ozet.py): yüzdelik, yol dağılımı, hata oranı, en yavaş turlar, zaman penceresi, döndürülmüş dosya.

Çalıştırma:  python -m unittest test_tur_ozet -v   (sunucu/pi/lib içinde)
"""
import io
import json
import os
import shutil
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tur_ozet  # noqa: E402


def satir(ts, kaynak="konsol", yol="llm", ilk_ses=None, toplam=1.0, hata=False, kod=None, niyet=None, kart=None, arac=0):
    return {"v": 1, "ts": ts, "an": time.strftime("%Y-%m-%dT%H:%M:%S+0300", time.localtime(ts)), "kaynak": kaynak, "niyet_yolu": yol,
            "niyet": niyet, "ilk_ses_sn": ilk_ses, "ilk_metin_sn": toplam / 2, "toplam_sn": toplam, "kuyruk_sn": 0.0, "hata": hata,
            "kod": kod, "iptal": None, "kart": kart or {"istek": 0}, "arac": arac, "kartsiz": arac, "sesli": ilk_ses is not None}


class Yuzdelik(unittest.TestCase):
    def test_en_yakin_sira(self):
        d = list(range(1, 101))
        self.assertEqual(tur_ozet.yuzdelik(d, 50), 50)
        self.assertEqual(tur_ozet.yuzdelik(d, 95), 95)
        self.assertEqual(tur_ozet.yuzdelik([3.0], 95), 3.0)
        self.assertIsNone(tur_ozet.yuzdelik([], 50))
        self.assertEqual(tur_ozet.yuzdelik([None, 2, "x", 4], 50), 2)


class Ozet(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="tur-ozet-")
        self.addCleanup(shutil.rmtree, self.d, ignore_errors=True)
        self.yol = os.path.join(self.d, "turlar.jsonl")
        self.simdi = time.time()

    def yaz(self, satirlar, yol=None):
        with open(yol or self.yol, "a", encoding="utf-8") as f:
            for s in satirlar:
                f.write(json.dumps(s, ensure_ascii=False) + "\n")

    def test_dagilim_yol_hata_yavas(self):
        t = self.simdi - 600
        self.yaz([satir(t, yol="yerel", ilk_ses=0.8, toplam=1.2, niyet="zaman_kur"),
                  satir(t + 1, yol="yerel", ilk_ses=1.0, toplam=1.5, niyet="tv_guc"),
                  satir(t + 2, kaynak="masa", ilk_ses=2.5, toplam=9.0, arac=3, kart={"istek": 1, "oto": 1}),
                  satir(t + 3, ilk_ses=None, toplam=20.0, hata=True, kod="claude_hata"),
                  satir(t + 4, kaynak="kapanis", toplam=60.0),
                  satir(t + 5, kaynak="kendiliginden", toplam=99.0)])
        o = tur_ozet.ozet(tur_ozet.oku(self.yol, self.simdi - 3600), simdi=self.simdi)
        self.assertEqual(o["tur"], 6)
        self.assertEqual(o["niyet_yolu"], {"yerel": 2, "llm": 4})
        self.assertEqual(o["ilk_ses"]["n"], 3, "yazılı tur ilk sese girmez")
        self.assertEqual((o["ilk_ses"]["p50"], o["ilk_ses"]["p95"]), (1.0, 2.5))
        self.assertEqual(o["toplam"]["n"], 4, "kapanış ve kendiliğinden tur gecikmeye girmez")
        self.assertEqual(o["toplam"]["p95"], 20.0)
        self.assertEqual(o["yol_bazinda"]["yerel"]["toplam"]["p50"], 1.2)
        self.assertEqual((o["hata"], o["hata_orani"], o["hata_kodlari"]), (1, round(1 / 6, 3), {"claude_hata": 1}))
        self.assertEqual(o["kart"], {"istek": 1, "oto": 1})
        self.assertEqual([x["toplam_sn"] for x in o["en_yavas"]], [20.0, 9.0, 1.5, 1.2])
        m = tur_ozet.metin(o)
        self.assertIn("İlk ses: p50 1.00 sn · p95 2.50 sn", m)
        self.assertIn("HATA claude_hata", m)

    def test_arac_sureleri(self):
        """2026-12-02 denetimi: 12-01 11:59-12:00'de üç tur ~39,5 sn sürdü (1 araç); hangi aracın beklettiği görülemiyordu.
        Satırdaki "araclar" (ad + süre; komut yok) özetlenir."""
        t = self.simdi - 600
        s1 = dict(satir(t, toplam=39.5, arac=1), araclar=[{"ad": "Bash:maestro-ajan tv", "sn": 38.9}])
        s2 = dict(satir(t + 1, toplam=5.0, arac=2), araclar=[{"ad": "Bash:df", "sn": 0.1}, {"ad": "Read", "sn": 0.02, "hata": True}])
        self.yaz([s1, s2, satir(t + 2, toplam=1.0)])
        o = tur_ozet.ozet(tur_ozet.oku(self.yol, self.simdi - 3600), simdi=self.simdi)
        a = o["araclar"]
        self.assertEqual(a["en_yavas"][0]["ad"], "Bash:maestro-ajan tv")
        self.assertEqual([x["ad"] for x in a["ad"]], ["Bash:maestro-ajan tv", "Bash:df", "Read"])
        m = tur_ozet.metin(o)
        self.assertIn("En yavaş araç çağrıları:", m)
        self.yaz([dict(satir(t + 3, toplam=2.0), uslup=2)])
        o = tur_ozet.ozet(tur_ozet.oku(self.yol, self.simdi - 3600), simdi=self.simdi)
        self.assertEqual((o["konusma"]["uslup"], o["konusma"]["uslup_turu"]), (2, 1))
        self.assertIn("Üslup ihlali: 2 (1 turda", tur_ozet.metin(o))
        self.assertIn("Bash:maestro-ajan tv (38.90 sn)", m)

    def test_pencere_donmus_dosya_bozuk_satir(self):
        self.yaz([satir(self.simdi - 7200)], self.yol + ".1")
        self.yaz([satir(self.simdi - 100)])
        with open(self.yol, "a", encoding="utf-8") as f:
            f.write("{bozuk\n\n[1,2]\n")
        self.assertEqual(len(tur_ozet.oku(self.yol, self.simdi - 3600)), 1)
        self.assertEqual(len(tur_ozet.oku(self.yol, 0)), 2, ".1 dosyası da okunur")

    def test_komut_satiri(self):
        self.yaz([satir(self.simdi - 10, yol="yerel", ilk_ses=0.5)])
        c = io.StringIO()
        self.assertEqual(tur_ozet.ana(["--dosya", self.yol, "--json", "--saat", "1"], c), 0)
        j = json.loads(c.getvalue())
        self.assertEqual((j["tur"], j["saat"]), (1, 1))
        c = io.StringIO()
        tur_ozet.ana(["--dosya", os.path.join(self.d, "yok.jsonl")], c)
        self.assertIn("Kayıtlı tur yok.", c.getvalue())
        self.assertEqual(tur_ozet.ana(["--saat", "0"], io.StringIO()), 2)

    def test_dogal_konusma_ve_ek_satirlar(self):
        """2026-12-01: süzgeç isabeti, ara söz, araya girme; tur bittikten sonra gelen kesinti/kısma ek satırı turuna eklenir."""
        t = self.simdi - 300
        a = dict(satir(t, ilk_ses=1.0, toplam=4.0), norm_isabet={"url": 1, "sayi": 2}, ara_soz=1, ara_kategori={"okuma": 1},
                 konusma_sn=6.0)
        b = dict(satir(t + 10, ilk_ses=0.9, toplam=3.0), konusma_sn=12.0, kisma=1)
        c = dict(satir(t + 20, ilk_ses=1.1, toplam=2.0), konusma_sn=3.0, ara_soz=3, ara_kategori={"sistem": 1, "hala": 1, "uzadi": 1})
        self.yaz([a, b, c,
                  {"v": 1, "ek": True, "ts": t, "kisma": 2, "geri_acma": 1, "kesinti": 1, "tepki_ms": 210, "erken_kesme": True},
                  {"v": 1, "ek": True, "ts": t + 10, "geri_acma": 1},
                  {"v": 1, "ek": True, "ts": t + 999, "kesinti": 5}])
        satirlar = tur_ozet.oku(self.yol, 0)
        self.assertEqual(len(satirlar), 3, "ek satırlar tur sayılmaz; turu bulunamayan atılır")
        k = tur_ozet.ozet(satirlar, simdi=self.simdi)["konusma"]
        self.assertEqual((k["sesli_tur"], k["kisma"], k["geri_acma"], k["kesinti"]), (3, 3, 2, 1))
        self.assertEqual(k["yanlis_kesinti_orani"], round(2 / 3, 3))
        self.assertEqual(k["norm_isabet"], {"sayi": 2, "url": 1})
        self.assertEqual((k["ara_soz"]["toplam"], k["ara_soz"]["en_cok"], k["ara_soz"]["kategori"]["okuma"]), (4, 3, 1))
        self.assertEqual((k["erken_kesme"], k["tepki_ms"]["p50"]), (1, 210))
        self.assertEqual((k["konusma_sn"]["p50"], k["konusma_sn"]["p90"]), (6.0, 12.0))
        m = tur_ozet.metin(tur_ozet.ozet(satirlar, simdi=self.simdi))
        self.assertIn("Araya girme: kısma 3, geri açma 2 (yanlış alarm %67), kesinti 1 · tepki p50 210 ms", m)
        self.assertIn("Sese hazırlama: 1 turda isabet (sayi 2, url 1)", m)


if __name__ == "__main__":
    unittest.main()
