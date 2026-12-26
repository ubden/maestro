"""Ekran klavyesi (sensei/klavye.py): yerleşim, isabet haritası (ölü bölge yok), katmanlar, metin düzenleme.

Pillow gerekmez. Çalıştırma: python3 -m unittest discover -s testler -v
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sensei import klavye as kv  # noqa: E402

ASCII = {chr(c) for c in range(33, 127)}


class Yerlesim(unittest.TestCase):
    def test_her_katman_alani_bosluksuz_boler(self):
        for k in kv.KATMANLAR:
            tuslar = kv.yerlesim(k)
            for sira in range(kv.SIRA):
                y0 = kv.ALAN_UST + sira * kv.SIRA_YUK
                satir = sorted((t for t in tuslar if t.y0 == y0), key=lambda t: t.x0)
                self.assertEqual(satir[0].x0, 0)
                self.assertEqual(satir[-1].x1, kv.GEN)
                for a, b in zip(satir, satir[1:]):
                    self.assertEqual(a.x1, b.x0)
            self.assertEqual(max(t.y1 for t in tuslar), kv.ALAN_ALT)

    def test_tus_boyu_yeterli(self):
        for k in kv.KATMANLAR:
            for t in kv.yerlesim(k):
                x0, y0, x1, y1 = t.kutu
                self.assertGreaterEqual(x1 - x0 + 1, 44, t)
                self.assertGreaterEqual(y1 - y0 + 1, 46, t)
                self.assertTrue(0 <= x0 and x1 < 480 and kv.ALAN_UST <= y0 and y1 < 320, t)

    def test_butun_yazdirilabilir_ascii_var(self):
        bulunan = {t.deger for k in kv.KATMANLAR for t in kv.yerlesim(k) if t.eylem == "yaz"}
        self.assertEqual(ASCII - bulunan, set())
        self.assertTrue(all(len(c) == 1 and 33 <= ord(c) <= 126 for c in bulunan))


class Isabet(unittest.TestCase):
    def test_her_tusun_ortasi_kendisi(self):
        for k in kv.KATMANLAR:
            for t in kv.yerlesim(k):
                self.assertEqual(kv.bul(k, *t.orta), t)

    def test_olu_bolge_yok(self):
        # alanın her pikseli (görünen kutular arasındaki 4 px'lik aralıklar dahil) bir tuşa düşer
        for k in kv.KATMANLAR:
            for y in range(kv.ALAN_UST, 320, 3):
                for x in range(0, 480, 3):
                    self.assertIsNotNone(kv.bul(k, x, y), (k, x, y))

    def test_aralik_en_yakina(self):
        t = kv.bul("kucuk", 47.9, kv.ALAN_UST + 20)      # q ile w arasındaki çizginin solu
        self.assertEqual(t.deger, "q")
        self.assertEqual(kv.bul("kucuk", 48.0, kv.ALAN_UST + 20).deger, "w")
        self.assertEqual(kv.bul("kucuk", 5, kv.ALAN_UST - 3).deger, "q")      # alanın biraz üstü: ilk sıra
        self.assertIsNone(kv.bul("kucuk", 5, kv.ALAN_UST - 10))                # parola alanı/düğmeler

    def test_kalibrasyon_hatasi_payi(self):
        # ±8 px kalibrasyon hatasında tuş ortasına yapılan dokunuş komşuya kaymaz (birim 48 px, sıra 51 px)
        for t in kv.yerlesim("kucuk"):
            cx, cy = t.orta
            for dx, dy in ((8, 0), (-8, 0), (0, 8), (0, -8)):
                self.assertEqual(kv.bul("kucuk", cx + dx, cy + dy), t)


class Duzenleme(unittest.TestCase):
    def dokun(self, k, deger):
        t = next(t for t in k.tuslar() if t.deger == deger and t.eylem in ("yaz", "bosluk", "katman")) \
            if deger != "⌫" else next(t for t in k.tuslar() if t.eylem == "sil")
        return k.dokun(*t.orta)

    def test_parola_yaz_katmanlarla(self):
        k = kv.Klavye()
        for c in "ev":
            self.dokun(k, c)
        self.dokun(k, "buyuk")
        self.dokun(k, "W")
        self.dokun(k, "rakam")
        for c in "1!":
            self.dokun(k, c)
        self.dokun(k, "simge")
        self.dokun(k, "~")
        self.dokun(k, "kucuk")
        self.dokun(k, " ")
        self.dokun(k, "x")
        self.dokun(k, "⌫")
        self.assertEqual(k.metin, "evW1!~ ")
        self.assertEqual(k.katman, "kucuk")

    def test_sinir_ve_temizle(self):
        k = kv.Klavye(en_cok=5)
        for _ in range(9):
            self.dokun(k, "a")
        self.assertEqual(k.metin, "aaaaa")
        k.temizle()
        self.assertEqual(k.metin, "")
        self.dokun(k, "⌫")
        self.assertEqual(k.metin, "")

    def test_gorunen(self):
        self.assertEqual(kv.gorunen("abc", False, 10), "•••")
        self.assertEqual(kv.gorunen("abc", True, 10), "abc")
        self.assertEqual(kv.gorunen("abcdefghijkl", True, 5), "…ijkl")
        self.assertEqual(kv.gorunen("abcdefghijkl", False, 5), "…••••")


if __name__ == "__main__":
    unittest.main()
