# -*- coding: utf-8 -*-
"""kararlilik.ardisik: ardışık hata sayacı (ağ yok). 2026-12-22.

Çalıştırma:  python -m unittest test_ardisik -v   (sunucu/pi/lib içinde)
"""
import json
import os
import shutil
import sys
import tempfile
import unittest

BURA = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BURA)
import kararlilik as kr  # noqa: E402


class Ardisik(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="ardisik-")
        self.addCleanup(shutil.rmtree, self.d, ignore_errors=True)
        self.cagri, self.ok = [], True

    def slack(self, yontem, yuk):
        self.cagri.append(yontem)
        return {"ok": True, "kanal": "D1", "ts": "1.1"} if self.ok else {"ok": False, "hata": "ag"}

    def isle(self, tamam, konu=None):
        return kr.ardisik("x", tamam, "X olmuyor", "neden", 3, self.d, self.slack, 1798000000, konu)

    def test_esikte_tek_uyari_duzelince_guncelleme(self):
        self.assertEqual(self.isle(True), 0)
        self.assertEqual(os.listdir(self.d), [])                             # sorun yokken dosya yok
        self.assertEqual([self.isle(False) for _ in range(7)], [1, 2, 3, 4, 5, 6, 7])
        self.assertEqual(self.cagri, ["chat.postMessage"])
        self.assertEqual(self.isle(True), 0)
        self.assertEqual(self.cagri, ["chat.postMessage", "chat.update"])
        self.assertEqual(os.listdir(self.d), [])

    def test_kisa_dusus_sessiz(self):
        self.isle(False), self.isle(False), self.isle(True)
        self.assertEqual(self.isle(False), 1)
        self.assertEqual(self.cagri, [])

    def test_slack_yazilamadiysa_her_turda_yeniden(self):
        self.ok = False
        for _ in range(5):
            self.isle(False)
        self.assertEqual(len(self.cagri), 3)                                 # 3., 4., 5. düşüş
        self.ok = True
        for _ in range(5):
            self.isle(False)
        self.assertEqual(self.cagri, ["chat.postMessage"] * 4)               # gidince durur
        self.isle(True)
        self.assertEqual(self.cagri[4:], ["chat.update"])

    def test_uyari_gitmediyse_duzeldi_de_gitmez(self):
        self.ok = False
        for _ in range(4):
            self.isle(False)
        self.ok, n = True, len(self.cagri)
        self.assertEqual(self.isle(True), 0)
        self.assertEqual((len(self.cagri), os.listdir(self.d)), (n, []))

    def test_ortak_konuda_da_ayni(self):
        """Birleşik mesaj (Pi'deki yol): güncelleme düşerse yeniden dener; uyarı gitmediyse kalem defterden silinir, ileti yok."""
        eski, kr.DURUM_DIZIN = kr.DURUM_DIZIN, self.d
        self.addCleanup(setattr, kr, "DURUM_DIZIN", eski)
        self.ok = False
        for _ in range(4):
            self.isle(False, "host:pi")
        self.assertEqual(self.cagri, ["chat.postMessage"] * 2)
        self.ok = True
        self.isle(True, "host:pi")
        self.assertEqual(len(self.cagri), 2)
        self.assertEqual(kr.json_oku(os.path.join(self.d, "birlesik.json"), {})["konular"], {})
        kr.Birlestirici(slack=self.slack, simdi=1798000001).alarm("host:pi", "baska", "Başka", "b", "a")
        self.ok = False                                                      # mesaj var ama güncellenemiyor
        for _ in range(3):
            self.isle(False, "host:pi")
        self.ok = True
        for _ in range(3):
            self.isle(False, "host:pi")
        self.assertEqual(self.cagri[3:], ["chat.update"] * 2)

    def test_ortak_mesaj_varken_ulasmamis_uyari_duzeldi_diye_gorunmez(self):
        """Başka kaynağın mesajı açık, bizim uyarı güncellemesi düştü, sonra iş düzeldi → ne ileti ne kalıntı kalem. Uyarı
        başka kaynağın güncellemesiyle ulaştıysa düzelme görünür."""
        eski, kr.DURUM_DIZIN = kr.DURUM_DIZIN, self.d
        self.addCleanup(setattr, kr, "DURUM_DIZIN", eski)
        kalemler = lambda: kr.json_oku(os.path.join(self.d, "birlesik.json"), {})["konular"]["host:pi"]["kalemler"]
        baska = lambda: kr.Birlestirici(slack=self.slack, simdi=1798000001).alarm("host:pi", "baska", "Başka", "b", "a")
        for arada, beklenen in ((False, 1), (True, 2)):
            baska()
            self.ok = False
            for _ in range(3):
                self.isle(False, "host:pi")
            self.ok = True
            if arada:
                baska()
            n = len(self.cagri)
            self.isle(True, "host:pi")
            self.assertEqual((len(self.cagri) - n, len(kalemler())), (int(arada), beklenen))
        self.assertEqual(sum(1 for k in kalemler().values() if k["cozuldu"]), 1)

    def test_satir_sinirinin_disinda_kalan_uyari_ulasmis_sayilmaz(self):
        """Daha ağır dört kaynak varken bizimki yalnız "1 kaynak daha" sayısındaydı; düzelince adı ilk kez ✅ ile görünmez."""
        eski, kr.DURUM_DIZIN = kr.DURUM_DIZIN, self.d
        self.addCleanup(setattr, kr, "DURUM_DIZIN", eski)
        for i in range(kr.AZAMI_SATIR):
            kr.Birlestirici(slack=self.slack, simdi=1798000000).alarm("host:pi", "k%d" % i, "K%d" % i, "b", "a", "yuksek")
        for _ in range(3):
            self.isle(False, "host:pi")
        n = len(self.cagri)
        self.isle(True, "host:pi")
        self.assertEqual(len(self.cagri), n)
        self.assertEqual(len(kr.json_oku(os.path.join(self.d, "birlesik.json"), {})["konular"]["host:pi"]["kalemler"]), kr.AZAMI_SATIR)

    def test_bozuk_dosya(self):
        with open(os.path.join(self.d, "ardisik-x.json"), "w") as f:
            f.write("{bozuk")
        self.assertEqual(self.isle(False), 1)

    def test_komut_kullanim_hatasi(self):
        for a in ([], ["x", "belki", "3", "b"], ["x", "hata", "0", "b"]):
            self.assertEqual(kr._ardisik_komut(a), 2)


if __name__ == "__main__":
    unittest.main()
