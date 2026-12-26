"""Göz yaşamı (sensei/goz.py): ifadeler, geçiş, kırpma, bakış, boşta yaşam, çerçeve dalgası.

Pillow ve /dev/fb0 gerekmez (renklerin tema.py ile aynılığı yalnız Pillow varsa denetlenir).
Çalıştırma (depo kökünde): python3 -m unittest discover -s testler -v
"""

import math
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sensei import goz as g  # noqa: E402
from sensei import yuz as y  # noqa: E402


SAKIN = {"nefes": False, "mikro_sakkad": False}


def olaylari_kapat(ya):
    """Kendiliğinden olayları (kırpma, bakış, mikro sakkad, ruh hâli, mikro ifade) sonsuza ertele."""
    ya.sonraki_kirpma = ya.sonraki_bakis = ya.ruh_bitis = ya.sonraki_mikro = ya.sonraki_mikro_sakkad = math.inf


def yer(*a, **kw):
    """yerlestir'in yalnız CizimGozu'su."""
    return g.yerlestir(*a, **kw)[0]


class Ifadeler(unittest.TestCase):
    def test_duygular_ve_durumlar_tanimli(self):
        self.assertTrue(set(y.DUYGULAR) <= set(g.IFADELER))
        for durum in y.DURUMLAR:
            if durum not in y.DINLENME:
                self.assertIn(g.DURUM_IFADE[durum], g.IFADELER)
        self.assertTrue(set(g.RUH_ETIKET) == {"uyanik", "uykulu", "uyuyor", "uyaniyor"})

    def test_degerler_makul(self):
        for ad, ifade in g.IFADELER.items():
            for goz in (ifade.sol, ifade.sag):
                self.assertTrue(all(math.isfinite(v) for v in goz), ad)
                self.assertTrue(4 <= goz.yuk <= 150 and 60 <= goz.gen <= 140, ad)
                self.assertTrue(0 <= goz.ust < 1 and 0 <= goz.alt < 1 and 0 <= goz.kavis <= 1, ad)
                self.assertLessEqual(goz.ust + goz.alt * (1 - goz.kavis), 0.8, ad)
            self.assertTrue(all(0 <= c <= 255 for c in ifade.renk), ad)
            self.assertTrue(0.3 <= ifade.parlak <= 1.0, ad)

    def test_goz_bolgeye_sigar(self):
        """En büyük ifade + en uç bakış + perspektif büyümesi: gözün kendisi bölgeye (48-230) sığar
        (parıltısının ucu bölge sınırında kırpılabilir; çizim kırpar)."""
        for ad, ifade in g.IFADELER.items():
            for gx in (-g.BAKIS_X - 2, 0, g.BAKIS_X + 2):          # + mikro sakkad
                for gy in (g.BAKIS_Y[0] - 1, g.BAKIS_Y[1] + 1):
                    for goz, yon in ((ifade.sol, -1), (ifade.sag, 1)):
                        c = yer(goz, yon, gx, gy, 1.0, nefes_px=1)
                        self.assertGreaterEqual(c.cy - c.yuk // 2, 48, ad)
                        self.assertLessEqual(c.cy + c.yuk - c.yuk // 2, 230, ad)
                        self.assertGreaterEqual(c.cx - c.gen // 2, 16, ad)
                        self.assertLessEqual(c.cx + c.gen // 2, 464, ad)

    def test_kaslar(self):
        self.assertNotIn("notr", g.KASLAR)
        for ad, (sol, sag) in g.KASLAR.items():
            self.assertIn(ad, g.IFADELER)
            self.assertTrue(sol or sag)
        self.assertIsNone(g.KASLAR["merakli"][1])           # meraklı: tek kaş

    def test_renkler_tema_ile_ayni(self):
        try:
            from sensei import tema
        except Exception as e:      # noqa: BLE001 (Pillow yok)
            self.skipTest(f"tema yüklenemedi: {e}")
        for ad in ("ZEMIN", "VURGU", "VURGU_SOLUK", "YAZI", "SOLUK", "IYI", "UYARI", "KOTU"):
            self.assertEqual(getattr(g, ad), getattr(tema, ad), ad)


class Yardimcilar(unittest.TestCase):
    def test_ara_uclar(self):
        a, b = g.IFADELER["notr"], g.IFADELER["mutlu"]
        self.assertEqual(g.ara_ifade(a, b, 0.0), a)
        self.assertEqual(g.ara_ifade(a, b, 1.0), b)
        orta = g.ara_ifade(a, b, 0.5)
        self.assertAlmostEqual(orta.sol.alt, (a.sol.alt + b.sol.alt) / 2)

    def test_yumusak(self):
        self.assertEqual(g.yumusak(-1), 0.0)
        self.assertEqual(g.yumusak(2), 1.0)
        degerler = [g.yumusak(i / 20) for i in range(21)]
        self.assertEqual(degerler, sorted(degerler))

    def test_kirpma(self):
        self.assertEqual(g.kirpma_acikligi(-0.01), 1.0)
        self.assertEqual(g.kirpma_acikligi(10.0), 1.0)
        self.assertLess(min(g.kirpma_acikligi(i / 100) for i in range(40)), 0.1)
        self.assertLess(min(g.kirpma_acikligi(i / 100, g.YAVAS_KIRPMA) for i in range(100)), 0.1)
        self.assertEqual(g.kirpma_acikligi(g.KIRPMA[-1][0]), 1.0)

    def test_yerlestir(self):
        notr = g.IFADELER["notr"].sol
        c = yer(notr, -1, 0, 0, 1.0)
        self.assertTrue(all(isinstance(v, int) for v in c))
        self.assertEqual((c.cx, c.cy), (g.ORTA - g.GOZ_ARA, g.GOZ_Y))
        self.assertGreater(c.yuk, c.gen)                    # enden uzun
        self.assertGreater(c.ust, 0)                        # nötrde bile hafif kapak
        kapali = yer(notr, -1, 0, 0, 0.0)
        self.assertEqual(kapali.yuk, g.KAPALI_YUK)
        self.assertLessEqual(kapali.yaricap * 2, kapali.yuk)
        self.assertGreater(kapali.gen, c.gen)               # kapanırken genişler (sıkış-uzama)
        # paralaks: sağa bakınca sağ göz büyür, sol göz küçülür, ikisi birlikte kayar
        sol, sag = yer(notr, -1, g.BAKIS_X, 0, 1.0), yer(notr, 1, g.BAKIS_X, 0, 1.0)
        self.assertGreater(sag.yuk, c.yuk)
        self.assertGreater(sag.gen, c.gen)
        self.assertLess(sol.yuk, c.yuk)
        self.assertEqual(sag.cx - (g.ORTA + g.GOZ_ARA), g.BAKIS_X)
        self.assertEqual(sol.cx - (g.ORTA - g.GOZ_ARA), g.BAKIS_X)
        # paralaks kapalı: boy değişmez
        sol, sag = yer(notr, -1, g.BAKIS_X, 0, 1.0, paralaks=False), yer(notr, 1, g.BAKIS_X, 0, 1.0, paralaks=False)
        self.assertEqual((sol.yuk, sol.gen), (sag.yuk, sag.gen))
        self.assertEqual(sol.yuk, c.yuk)

    def test_kas_bolgede(self):
        for ad, kaslar in g.KASLAR.items():
            ifade = g.IFADELER[ad]
            for kas, goz, yon in ((kaslar[0], ifade.sol, -1), (kaslar[1], ifade.sag, 1)):
                if kas is None:
                    continue
                for gy in (g.BAKIS_Y[0], 0):
                    c, ust = g.yerlestir(goz, yon, 0, gy, 1.0)
                    k = g.kas_yerlestir(kas, c, ust)
                    self.assertGreaterEqual(k.y - k.kavis - 2, g.GOZ_BOLGE[0], ad)
                    self.assertLess(k.y, ust, ad)               # kaş gözün üstünde


class Yasam(unittest.TestCase):
    def test_olay_yokken_kareler_ayni(self):
        """Olay yokken her kare aynı (panele hiçbir şey gitmez) ve sayfa hızlı kare istemez."""
        for durum in ("uyku", "duyuyor", "dusunuyor", "konusuyor", "onay", "hata"):
            ya = g.GozYasami(100.0, tohum=1, ayar=SAKIN)
            ya.kare(100.0, durum, "", 100.0)
            olaylari_kapat(ya)
            onceki = None
            for i in range(1, 40):
                k = ya.kare(100.0 + i * 0.25, durum, "", 100.0)
                if i * 0.25 > max(g.GECIS_SN + g.SAKKAD_SN, g.KAS_SN):
                    if onceki is not None:
                        self.assertEqual(k, onceki, durum)
                    self.assertFalse(ya.hareketli, durum)
                    onceki = k

    def test_ilk_karede_gecis_yok(self):
        ya = g.GozYasami(5.0, tohum=1)
        ya.kare(5.0, "hata", "", 5.0)
        self.assertEqual(ya.son.renk, tuple(round(v) for v in g.karistir(g.KOTU, g.ZEMIN, 1.0)))

    def test_durum_gecisi_animasyonlu(self):
        ya = g.GozYasami(0.0, tohum=1)
        ya.kare(0.0, "uyku", "", 0.0)
        olaylari_kapat(ya)
        bas = ya.kare(1.0, "uyku", "", 0.0)
        kareler = [ya.kare(2.0 + i * g.ANIM_SN, "onay", "", 2.0) for i in range(6)]
        self.assertTrue(ya.ifade == "endiseli")
        son = kareler[-1]
        self.assertEqual(son.renk, g.UYARI)
        ara = kareler[2]
        self.assertNotEqual(ara, bas)
        self.assertNotEqual(ara, son)
        self.assertNotIn(ara.renk, (bas.renk, son.renk))     # renk de yavaşça değişir

    def test_duygu_ustun(self):
        ya = g.GozYasami(0.0, tohum=2)
        for i in range(10):
            ya.kare(i * 0.1, "konusuyor", "mutlu", 0.0)
        self.assertEqual(ya.ifade, "mutlu")
        ya.kare(2.0, "konusuyor", "", 0.0)
        self.assertEqual(ya.ifade, "notr")
        ya.kare(3.0, "onay", "mutlu", 3.0)               # durumun rengi kalır, biçim duygudan
        for i in range(10):
            ya.kare(3.0 + i * 0.1, "onay", "mutlu", 3.0)
        self.assertEqual(ya.ifade, "mutlu")
        self.assertEqual(ya.son.renk, g.UYARI)

    def test_durum_ifadeleri(self):
        for durum, ifade in g.DURUM_IFADE.items():
            ya = g.GozYasami(0.0, tohum=3)
            ya.kare(0.0, durum, "", 0.0)
            self.assertEqual(ya.ifade, ifade, durum)
        ya = g.GozYasami(0.0, tohum=3)
        ya.kare(0.0, "mik_yok", "", 0.0)
        ya.kare(y.DONUS_SN + 1, "mik_yok", "", 0.0)          # mikrofon yok: önce arar, sonra boşta yaşam
        self.assertNotEqual(ya.ifade, "arayan")
        self.assertEqual(ya.son.renk, g.SOLUK)              # boşta yaşam da gri (mikrofon hâlâ yok)

    def test_bosta_yasam_dongusu(self):
        """Uykuda gözler kendi kendine yaşar: kırpar, bakar, ifade değiştirir, uykulanır, uyur, uyanır."""
        ya = g.GozYasami(0.0, tohum=4)
        ruhlar, ifadeler, kirpma, bakis = [], set(), 0, 0
        onceki_bakis = None
        t = 0.0
        while t < 900 and not (ruhlar.count("uyanik") >= 2):
            k = ya.kare(t, "uyku", "", 0.0)
            if not ruhlar or ruhlar[-1] != ya.ruh:
                ruhlar.append(ya.ruh)
            ifadeler.add(ya.ifade)
            if k.sol.yuk < 20 and ya.ifade not in ("uyuyor",):
                kirpma += 1
            if onceki_bakis is not None and ya._bakis_hedef != onceki_bakis:
                bakis += 1
            onceki_bakis = ya._bakis_hedef
            # sayfanın isteyeceği aralık
            if ya.hareketli:
                t += g.ANIM_SN
            else:
                t += min(1.0, max(0.02, ya.sonraki - t))
        self.assertEqual(ruhlar[:5], ["uyanik", "uykulu", "uyuyor", "uyaniyor", "uyanik"])
        self.assertGreater(kirpma, 5)
        self.assertGreater(bakis, 10)
        self.assertTrue({"uykulu", "uyuyor", "saskin", "notr"} <= ifadeler, ifadeler)
        self.assertTrue(ifadeler & {"merakli", "mutlu", "dusunceli"}, ifadeler)

    def test_uyurken_kirpmaz_bakmaz_nefes_alir(self):
        ya = g.GozYasami(0.0, tohum=5)
        ya.kare(0.0, "uyku", "", 0.0)
        ya._ruh_kur("uyuyor", 0.0)
        ya.ruh_bitis = math.inf
        renkler, zler = set(), set()
        for i in range(1, 40):
            k = ya.kare(i * 0.5, "uyku", "", 0.0)
            if i * 0.5 > 1:
                self.assertEqual(ya.ifade, "uyuyor")
                self.assertEqual(k.sol.yuk, 8)
                renkler.add(k.renk)
                zler.add(k.z)
        self.assertGreater(len(renkler), 1)             # nefes
        self.assertEqual(zler, {0, 1, 2, 3})

    def test_uyurken_cagrilinca_uyanip_cift_kirpar(self):
        ya = g.GozYasami(0.0, tohum=6)
        ya.kare(0.0, "uyku", "", 0.0)
        ya._ruh_kur("uyuyor", 0.0)
        ya.kare(1.0, "uyku", "", 0.0)
        kirpma = 0
        onceki = 1.0
        t = 2.0
        while t < 3.5:
            ya.kare(t, "duyuyor", "", 2.0)
            if ya.acik < 0.2 and onceki >= 0.2:
                kirpma += 1
            onceki = ya.acik
            t += g.ANIM_SN
        self.assertEqual(ya.ifade, "odakli")
        self.assertGreaterEqual(kirpma, 2)

    def test_gorunmeyen_sayfa_sonrasi_yarim_gecis_yok(self):
        ya = g.GozYasami(0.0, tohum=7)
        ya.kare(0.0, "uyku", "", 0.0)
        ya.kare(0.05, "dusunuyor", "", 0.05)            # geçiş başladı
        ya.kare(10.0, "dusunuyor", "", 0.05)            # sayfa 10 sn görünmedi
        self.assertFalse(ya.hareketli)
        self.assertEqual(ya._ifade_simdi(10.0), ya._hedef)

    def test_kas_kisa_sureli(self):
        ya = g.GozYasami(0.0, tohum=9, ayar=SAKIN)
        ya.kare(0.0, "uyku", "", 0.0)
        olaylari_kapat(ya)
        self.assertIsNone(ya.kare(0.5, "uyku", "", 0.0).kas_sol)          # nötrde kaş yok
        gorunen = []
        t = 1.0
        while t < 6.0:
            k = ya.kare(t, "uyku", "saskin", 0.0)
            gorunen.append((round(t - 1.0, 2), k.kas_sol is not None and k.kas_sag is not None))
            t += 0.08
        acik = [a for a, v in gorunen if v]
        self.assertTrue(acik)
        self.assertLessEqual(acik[0], g.GECIS_SN)                           # geçişin ortasında belirir
        self.assertAlmostEqual(acik[-1], g.KAS_SN, delta=0.1)               # KAS_SN sonra kaybolur
        self.assertFalse(gorunen[-1][1])
        # meraklı: tek kaş; kaş kapalıysa hiç yok
        ya.kare(7.0, "uyku", "merakli", 0.0)
        k = ya.kare(7.5, "uyku", "merakli", 0.0)
        self.assertIsNotNone(k.kas_sol)
        self.assertIsNone(k.kas_sag)
        ya2 = g.GozYasami(0.0, tohum=9, ayar=dict(SAKIN, kas=False))
        ya2.kare(0.0, "hata", "", 0.0)
        self.assertIsNone(ya2.kare(0.5, "hata", "", 0.0).kas_sol)

    def test_parilti(self):
        ya = g.GozYasami(0.0, tohum=10, ayar=SAKIN)
        ya.kare(0.0, "uyku", "", 0.0)
        olaylari_kapat(ya)
        self.assertEqual(ya.kare(1.0, "uyku", "", 0.0).parilti, (0, 0))
        ya._bakis_hedef = (20.0, -10.0)                                     # sağa ve yukarı bakış
        dx, dy = ya.kare(2.0, "uyku", "", 0.0).parilti
        self.assertLess(dx, 0)                                              # ters yöne kayar
        self.assertGreater(dy, 0)
        ya._kirpma_bas = 2.0                                                # kırpmanın ortasında gizli
        self.assertIsNone(ya.kare(2.1, "uyku", "", 0.0).parilti)
        ya2 = g.GozYasami(0.0, tohum=10, ayar=dict(SAKIN, parilti=False))
        self.assertIsNone(ya2.kare(0.0, "uyku", "", 0.0).parilti)
        ya3 = g.GozYasami(0.0, tohum=10, ayar=SAKIN)
        ya3.kare(0.0, "uyku", "", 0.0)
        ya3._ruh_kur("uyuyor", 0.0)
        ya3.kare(2.0, "uyku", "", 0.0)
        self.assertIsNone(ya3.kare(3.0, "uyku", "", 0.0).parilti)          # uyurken yok

    def test_nefes_yavas_ve_kucuk(self):
        ya = g.GozYasami(0.0, tohum=11, ayar={"mikro_sakkad": False})
        ya.kare(0.0, "uyku", "", 0.0)
        olaylari_kapat(ya)
        boylar = []
        for i in range(1, 100):
            boylar.append((i * 0.1, ya.kare(i * 0.1, "uyku", "", 0.0).sol.yuk))
        degerler = {b for _, b in boylar}
        self.assertTrue(1 < len(degerler) <= 3, degerler)                    # ±1 px
        degisim = [t for (t, b), (_, o) in zip(boylar[1:], boylar) if b != o]
        self.assertTrue(all(abs(t - round(t)) < 0.06 for t in degisim))     # yalnız saniye başlarında

    def test_mikro_sakkad_kucuk(self):
        ya = g.GozYasami(0.0, tohum=12, ayar={"nefes": False})
        ya.kare(0.0, "konusuyor", "", 0.0)
        ya.sonraki_kirpma = ya.sonraki_bakis = math.inf
        konumlar = set()
        t = 1.0
        while t < 30.0:
            k = ya.kare(t, "konusuyor", "", 0.0)
            konumlar.add(k.sol.cx)
            t += 0.25
        hedef = round(g.ORTA - g.GOZ_ARA + ya._bakis_hedef[0])
        self.assertGreater(len(konumlar), 1)
        self.assertTrue(all(abs(x - hedef) <= 3 for x in konumlar), (konumlar, hedef))

    def test_sonraki_gelecekte(self):
        ya = g.GozYasami(0.0, tohum=8)
        t = 0.0
        for _ in range(500):
            ya.kare(t, "uyku", "", 0.0)
            if not ya.hareketli:
                self.assertGreater(ya.sonraki, t)
            t += 0.3


class Dalga(unittest.TestCase):
    def test_bos_ve_sessiz(self):
        self.assertIsNone(g.dalga((), 10.0, 10.5))
        self.assertIsNone(g.dalga((0.0,) * 30, 10.0, 10.5))
        self.assertIsNone(g.dalga((0.9,) * 30, 10.0, 9.0))      # henüz başlamadı

    def test_sinirlar(self):
        s = g.dalga((1.0,) * 50, 10.0, 12.0)
        self.assertIsNotNone(s)
        self.assertEqual(len(s), len(g.DALGA_XLER))
        self.assertTrue(all(isinstance(v, int) and abs(v) <= g.DALGA_GENLIK for v in s))
        self.assertEqual((s[0], s[-1]), (0, 0))                 # uçlar kıpırdamaz (köşeler sabit)

    def test_merkezden_yayilir(self):
        s = g.dalga((1.0,) * 50, 10.0, 10.05)                   # 50 ms: dalga ancak merkezde
        orta = len(s) // 2
        self.assertTrue(any(s[orta - 3:orta + 4]))
        self.assertFalse(any(s[:10]) or any(s[-10:]))


if __name__ == "__main__":
    unittest.main()
