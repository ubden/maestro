# -*- coding: utf-8 -*-
"""Üç kademeli araya girme (2026-12-01; masa.araya_sinifla, belgeler/arastirma/dogal-konusma.md B2): sınıflama örnekleri sayfayla
(konsol.js arayaSinifla) ortak (araya_ornekleri.json); listeler tek kaynakta (masa.py) ve eski durdurma sözlerini kapsar;
ayar ve kip. Sayfanın durum makinesi Node'da sınanır (araya_sayfa.test.mjs; node varsa burada da koşar).

Çalıştırma:  python -m unittest test_araya -v   (sunucu/posta içinde)
"""
import json
import os
import shutil
import subprocess
import sys
import unittest

BURA = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(BURA, "..", "pi", "panel"))
import masa  # noqa: E402

with open(os.path.join(BURA, "araya_ornekleri.json"), encoding="utf-8") as _f:
    ORNEK = json.load(_f)


class Siniflama(unittest.TestCase):
    def test_ortak_ornekler(self):
        for o in ORNEK["sinif"]:
            with self.subTest(o):
                self.assertEqual(masa.araya_sinifla(o["metin"], o.get("soru", False), o.get("yanit", "")), o["beklenen"])

    def test_eski_durdurma_sozleri_kesme_listesinde(self):
        """konsol.js DUR_SOZ/DUR_OBEK (eski kip) yeni kipte de keser; yalnız "tamam" geri bildirime döndü (araştırma B2)."""
        eski = ["maestro", "mayestro", "maistro", "dur", "hayır", "yeter", "sus", "kes", "bekle", "stop",
                "bir dakika", "bir saniye", "yeter artık", "tamam yeter", "dur bir"]
        for s in eski:
            with self.subTest(s):
                self.assertEqual(masa.araya_sinifla(s), "kes")
        self.assertEqual(masa.araya_sinifla("tamam"), "geri_bildirim")

    def test_ayar(self):
        a = masa.araya_ayari(lambda k: "")
        self.assertEqual(a["kip"], "hitap")                 # 2026-12-02 akşam: sahibinin kararı (yalnız durdurma/hitap keser)
        self.assertEqual(masa.araya_ayari(lambda k: {"MAESTRO_ARAYA_GIRME": "uc_kademe"}.get(k, ""))["kip"], "uc_kademe")
        self.assertEqual(masa.araya_ayari(lambda k: {"MAESTRO_ARAYA_GIRME": "eski"}.get(k, ""))["kip"], "eski")
        self.assertEqual(masa.araya_kipi("saçma"), "hitap")
        self.assertIn("sensei", a["hitap"])
        self.assertEqual(a["sure"]["suphe_ms"], 120)
        self.assertEqual(a["sure"]["geri_ms"], 1200)
        self.assertIn("araya", masa.GELEN, "masa sayfası kısma/geri açma bildirebilir")

    def test_ilk_koruma_ayari(self):
        """İlk koruma (2026-12-01): süre MAESTRO_ARAYA_ILK_SN'den (saniye; 0 kapatır; bozuk ya da aralık dışıysa üç saniye)."""
        def sure(deger):
            return masa.araya_ayari(lambda k: {"MAESTRO_ARAYA_ILK_SN": deger}.get(k, ""))["sure"]["ilk_koruma_ms"]
        self.assertEqual(masa.araya_ayari(lambda k: "")["sure"]["ilk_koruma_ms"], 3000)
        for deger, beklenen in (("2", 2000), ("1,5", 1500), (" 4.25 ", 4250), ("0", 0), ("10", 10000), ("11", 3000), ("-1", 3000),
                                ("abc", 3000), ("nan", 3000), ("inf", 3000), ("", 3000)):
            with self.subTest(deger):
                self.assertEqual(sure(deger), beklenen)
        self.assertEqual(masa.ARAYA_SURELER["ilk_bosluk_ms"], 1000)

    def test_durdurma_sozleri_kesme_listesinde(self):
        """İlk korumada da kesen açık durdurma sözleri kesme listesinin alt kümesidir: korumadan sonra da keserler."""
        a = masa.araya_ayari(lambda k: "")
        self.assertEqual(a["durdur"], list(masa.DURDURMA_SOZLERI))
        for s in masa.DURDURMA_SOZLERI:
            with self.subTest(s):
                self.assertIn(s, masa.KESME_SOZLERI)
                self.assertEqual(masa.araya_sinifla(s), "kes")
        for s in ("bir dakika", "hayır", "tekrar", "tamam tamam"):
            self.assertNotIn(s, masa.DURDURMA_SOZLERI, "yalnız açık durdurma; kullanıcının cümle kuyruğu olabilecekler değil")


class Sayfa(unittest.TestCase):
    """Sayfadaki ARAYA-SAF işlevleri (konsol.js) Node ile aynı örneklere karşı: node yoksa atlanır."""

    def test_node(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node yok; elle: node --test sunucu/posta/araya_sayfa.test.mjs")
        p = subprocess.run([node, "--test", os.path.join(BURA, "araya_sayfa.test.mjs")], capture_output=True, timeout=120)
        self.assertEqual(p.returncode, 0, p.stdout.decode("utf-8", "replace")[-3000:] + p.stderr.decode("utf-8", "replace")[-2000:])


if __name__ == "__main__":
    unittest.main()
