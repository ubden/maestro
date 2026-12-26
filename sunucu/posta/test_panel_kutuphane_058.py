# -*- coding: utf-8 -*-
"""Kütüphane (Ortak 0.5.8): kartın içerik eşleşmesi / hazır özet / arşivin içe alma hali süzülerek geçer; yükleme yanıtının içe alma alanı.
Çalıştırma:  python -m unittest test_panel_kutuphane_058 -v   (sunucu/posta içinde)"""
import os
import sys
import unittest

BURA = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(BURA, "..", "pi", "panel"))
import panel  # noqa: E402

A = "a_0123456789abcdef"


class Kutuphane058(unittest.TestCase):
    def test_kart_eslesme_ozet_ice_alma(self):
        k = panel.kut_kart({"id": A, "surum": 1, "eslesme": {"metin": "x" * 900, "konum": "sayfa 3", "belge_id": "icerik/" + A}, "hazir_ozet": "Özet.", "ice_alma": "iceriliyor"})
        self.assertEqual(k["eslesme"]["konum"], "sayfa 3")
        self.assertLessEqual(len(k["eslesme"]["metin"]), 300)
        self.assertNotIn("belge_id", k["eslesme"])
        self.assertEqual((k["hazir_ozet"], k["ice_alma"]), ("Özet.", "iceriliyor"))
        k = panel.kut_kart({"id": A, "surum": 1, "eslesme": {"metin": " "}, "hazir_ozet": 5, "ice_alma": "<script>"})
        self.assertNotIn("eslesme", k)
        self.assertIsNone(k["hazir_ozet"])
        self.assertNotIn("ice_alma", k)

    def test_yukleme_ice_alma(self):
        self.assertEqual(panel.kut_ice_alma({"is": 7, "durum": "sirada", "metin": "içe alınıyor (içe alma #7)", "satir": "x"}), {"is": 7, "durum": "sirada", "metin": "içe alınıyor (içe alma #7)"})
        self.assertIsNone(panel.kut_ice_alma({"is": 7, "durum": "uydurma"}))
        self.assertIsNone(panel.kut_ice_alma(None))
        self.assertIsNone(panel.kut_ice_alma({"is": True, "durum": "hata"})["is"])


if __name__ == "__main__":
    unittest.main()
