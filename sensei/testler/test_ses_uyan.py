"""Uyandırma hattı (sensei/ses/uyan.py), tur günlüğü (gunluk.py), donanım tanısının ölçüm/ayrıştırma parçaları
(tani.py), zil sesi (uc.zil_sesi, ZilCalici; çalınmaz: sahte Popen).

Sentetik ses testler/ses_derlem.py'den (alkış, konuşma, oda gürültüsü). Çalıştırma: python3 -m unittest testler.test_ses_uyan
"""

import asyncio
import json
import os
import sys
import tempfile
import threading
import time
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

try:
    import aiohttp  # noqa: F401  (uyan.py → istemci.py)
    import ses_derlem as dr  # noqa: E402
    from sensei.ses import gunluk as gl  # noqa: E402
    from sensei.ses import tani  # noqa: E402
    from sensei.ses import uc  # noqa: E402
    from sensei.ses import uyan as uy  # noqa: E402
    HAZIR = True
except ImportError:
    HAZIR = False

KARE = uc.KARE_BAYT


def pcm(x):
    return (np.clip(x, -1, 1) * 32767).astype("<i2").tobytes()


def kareler(b):
    for i in range(0, len(b) - KARE + 1, KARE):
        yield b[i:i + KARE]


def cift_alkis(tohum=3, taban=-60):
    r = np.random.default_rng(tohum)
    x = dr.oda_gurultusu(r, int(3 * dr.FS), taban)
    dr.ekle(x, dr.alkis(r, -15, -15, 0.4), int(1.0 * dr.FS))
    dr.ekle(x, dr.alkis(r, -15, -15, 0.4), int(1.3 * dr.FS))
    return pcm(x)


def konusma(tohum=5, sure=1.2):
    r = np.random.default_rng(tohum)
    x = dr.oda_gurultusu(r, int((sure + 1.6) * dr.FS), -60)
    dr.ekle(x, dr.konusma(r, sure, -20), int(0.8 * dr.FS))
    return pcm(x)


class SahteDogrulayici(uy.SozcukDogrulayici):
    def __init__(self, cevap=True, metin="Sensei, saat kaç?"):
        self.hazir, self.neden = True, ""
        self.cevap, self.metin = cevap, metin
        self.parcalar = []

    async def dogrula(self, pcm_, yalniz_ilk=False):
        self.parcalar.append((len(pcm_), yalniz_ilk))
        return self.cevap, self.metin


class Yakalayici:
    def __init__(self, veri):
        self.k = list(kareler(veri))
        self.kapandi = False

    async def kare(self):
        await asyncio.sleep(0)
        return self.k.pop(0) if self.k else None

    async def kapat(self):
        self.kapandi = True


@unittest.skipUnless(HAZIR, "numpy ve aiohttp gerekir")
class Eslesme(unittest.TestCase):
    def test_olumlu(self):
        for m in ("Sensei", "sensei, ışıkları aç", "Sensey saat kaç", "Sensi!", "Sen sey, bak", "Senseyi",
                  "SENSEİ nasılsın", "Zensei", "hey sensei", "Sansay"):
            with self.subTest(m=m):
                self.assertTrue(uy.sozcuk_eslesir(m))

    def test_olumsuz(self):
        for m in ("", "sen nasılsın", "sensin", "sensör", "Sen seni bilirsin", "sesi kıs", "Maestro",
                  "bir iki üç sensei"):
            with self.subTest(m=m):
                self.assertFalse(uy.sozcuk_eslesir(m))

    def test_tv_kipinde_yalniz_ilk_sozcuk(self):
        self.assertTrue(uy.sozcuk_eslesir("hey sensei"))
        self.assertFalse(uy.sozcuk_eslesir("hey sensei", yalniz_ilk=True))
        self.assertTrue(uy.sozcuk_eslesir("sensei bak", yalniz_ilk=True))


@unittest.skipUnless(HAZIR, "numpy ve aiohttp gerekir")
class Vad(unittest.TestCase):
    def test_sessizlikte_konusma_yok_konusmada_var(self):
        v = uy.EnerjiVAD()
        olaylar = [v.kare(np.frombuffer(k, "<i2") / 32768.0) for k in kareler(konusma())]
        self.assertIn("basladi", olaylar)
        self.assertIn("bitti", olaylar)
        self.assertNotIn("basladi", olaylar[:20])            # ilk 0,6 sn oda gürültüsü
        v2 = uy.EnerjiVAD()
        r = np.random.default_rng(1)
        sessiz = pcm(dr.oda_gurultusu(r, int(3 * dr.FS), -60))
        self.assertNotIn("basladi", [v2.kare(np.frombuffer(k, "<i2") / 32768.0) for k in kareler(sessiz)])

    def test_silero_yoksa_enerji(self):
        with self.assertRaises(uy.VadYok):
            uy.SileroVAD("/yok/silero.onnx")
        h = uy.UyanHatti({"silero_model": "/yok/silero.onnx"}, dogrulayici=SahteDogrulayici())
        self.assertEqual(h.vad.ad, "enerji")
        self.assertIn("yok", h.ozet()["vad_neden"])


@unittest.skipUnless(HAZIR, "numpy ve aiohttp gerekir")
class Hat(unittest.TestCase):
    def test_cift_alkis_uyandirir(self):
        h = uy.UyanHatti({}, dogrulayici=uy.SozcukDogrulayici())
        sonuc = [r for k in kareler(cift_alkis()) if (r := h.kare_isle(k)) is not None]
        self.assertEqual(len(sonuc), 1)
        self.assertIsInstance(sonuc[0], uy.Uyanis)
        self.assertEqual(sonuc[0].tur, "alkis")
        self.assertEqual(h.sayac.ozet()["alkis"], 1)

    def test_konusma_alkis_sayilmaz_dogrulamaya_gider(self):
        d = SahteDogrulayici()
        h = uy.UyanHatti({}, dogrulayici=d)
        sonuc = [r for k in kareler(konusma()) if (r := h.kare_isle(k)) is not None]
        self.assertEqual(len(sonuc), 1)
        self.assertEqual(sonuc[0][0], "dogrula")
        self.assertLessEqual(len(sonuc[0][1]), int(uy.EN_UZUN_PARCA_SN * 16000) * 2)
        self.assertGreaterEqual(len(sonuc[0][1]), int(uy.EN_KISA_PARCA_SN * 16000) * 2)

    def test_dogrulayici_yoksa_yalniz_alkis_ve_not(self):
        olaylar = []
        h = uy.UyanHatti({"whisper_ikili": "/yok/whisper-cli"}, olay=lambda t, m: olaylar.append((t, m)),
                         kayit=lambda m: None)
        self.assertFalse(h.dogrulayici_hazir())
        self.assertIn("whisper", h.ozet()["dogrulayici_neden"])
        self.assertTrue(h.baslangic_notu())
        self.assertEqual(h.baslangic_notu(), "")             # bir kez
        self.assertEqual(olaylar[0][0], "bilgi")
        self.assertIn("yalnız çift alkışla", olaylar[0][1])
        self.assertEqual([r for k in kareler(konusma()) if (r := h.kare_isle(k)) is not None], [])

    def test_bekle_sozcukle_uyanir(self):
        d = SahteDogrulayici()
        h = uy.UyanHatti({}, dogrulayici=d)
        r = asyncio.run(h.bekle(Yakalayici(konusma())))
        self.assertIsNotNone(r)
        self.assertEqual(r.tur, "sozcuk")
        self.assertEqual(len(d.parcalar), 1)
        self.assertEqual(h.sayac.ozet()["sozcuk"], 1)

    def test_bekle_dogrulanmazsa_uyanmaz(self):
        d = SahteDogrulayici(cevap=False, metin="sen nasılsın")
        h = uy.UyanHatti({}, dogrulayici=d)
        self.assertIsNone(asyncio.run(h.bekle(Yakalayici(konusma()))))
        self.assertEqual(h.sayac.ozet()["dogrulama_red"], 1)

    def test_bekle_alkisla(self):
        h = uy.UyanHatti({}, dogrulayici=uy.SozcukDogrulayici())
        y = Yakalayici(cift_alkis())
        r = asyncio.run(h.bekle(y))
        self.assertEqual(r.tur, "alkis")

    def test_tv_kipi(self):
        d = SahteDogrulayici()
        h = uy.UyanHatti({"tv_kipi": True, "tv_esik_db": 8}, dogrulayici=d)
        self.assertEqual(h.vad.esik_db, 20.0)
        self.assertEqual(h.alkis.ayar.hassasiyet, 3)
        asyncio.run(h.bekle(Yakalayici(konusma())))
        self.assertTrue(d.parcalar[0][1])                    # yalnız ilk sözcük
        h.tv_ayarla(False)
        self.assertEqual((h.vad.esik_db, h.alkis.ayar.hassasiyet), (12.0, 5))

    def test_alkis_kapali(self):
        h = uy.UyanHatti({"uyandirma_alkis": False}, dogrulayici=uy.SozcukDogrulayici())
        self.assertIsNone(h.alkis)
        self.assertEqual([r for k in kareler(cift_alkis()) if (r := h.kare_isle(k)) is not None], [])

    def test_sayac_gunluk_sifirlanir(self):
        tarih = ["2026-12-01"]
        s = uy.UyanmaSayaci(lambda: tarih[0])
        s.say("uyanma")
        s.say("yanlis", 2)
        self.assertEqual((s.ozet()["uyanma"], s.ozet()["yanlis"]), (1, 2))
        tarih[0] = "2026-12-02"
        self.assertEqual((s.ozet()["uyanma"], s.ozet()["yanlis"], s.ozet()["tarih"]), (0, 0, "2026-12-02"))

    def test_whisper_komutu(self):
        with tempfile.TemporaryDirectory() as dz:
            ikili = os.path.join(dz, "whisper-cli")
            with open(ikili, "w") as f:
                f.write("#!/bin/sh\n")
            os.chmod(ikili, 0o755)
            model = os.path.join(dz, "ggml-tiny.bin")
            open(model, "wb").close()
            gelen = []

            async def calistir(komut):
                gelen.append(komut)
                return " Sensei, ışığı aç.\n"
            w = uy.WhisperDogrulayici(ikili, model, calistir=calistir)
            self.assertTrue(w.hazir)
            eslesti, metin = asyncio.run(w.dogrula(b"\0\0" * 8000))
            self.assertTrue(eslesti)
            self.assertEqual(metin, "Sensei, ışığı aç.")
            self.assertEqual(gelen[0][:3], [ikili, "-m", model])
            self.assertIn("tr", gelen[0])
            self.assertFalse(uy.WhisperDogrulayici(ikili, os.path.join(dz, "yok.bin")).hazir)
            # pywhispercpp yolu (Maestro Pi'deki kurulum): sanal ortamın python'u, model dosya yolu (indirme yok)
            w2 = uy.WhisperDogrulayici("/yok/whisper-cli", model, python=ikili, calistir=calistir)
            self.assertTrue(w2.hazir)
            asyncio.run(w2.dogrula(b"\0\0" * 8000))
            self.assertEqual(gelen[-1][:2], [ikili, "-c"])
            self.assertIn("pywhispercpp", gelen[-1][2])
            self.assertEqual(gelen[-1][3], model)
            self.assertFalse(uy.WhisperDogrulayici("/yok/whisper-cli", model).hazir)


@unittest.skipUnless(HAZIR, "numpy ve aiohttp gerekir")
class IstemciUyanma(unittest.IsolatedAsyncioTestCase):
    async def test_uyanis_sonrasi_sessizlik_yanlis_uyanma(self):
        from sensei.ses.durum import YuzSurucu
        from sensei.ses.istemci import SesIstemcisi
        with tempfile.TemporaryDirectory() as dz:
            g = gl.TurGunlugu(os.path.join(dz, "turlar.jsonl"))
            surucu = YuzSurucu(None, kayit=lambda m: None)
            ist = SesIstemcisi({"dinleme_sn": 1}, surucu, None, izle=lambda m: None, gunluk=g)
            h = uy.UyanHatti({}, dogrulayici=uy.SozcukDogrulayici(), kayit=lambda m: None)
            r = np.random.default_rng(2)
            sessiz = pcm(dr.oda_gurultusu(r, int(2 * dr.FS), -60))
            yanlis = await ist.uyandi(uy.Uyanis("alkis", ist.saat()), h, Yakalayici(sessiz))
            self.assertTrue(yanlis)
            self.assertEqual(h.sayac.ozet()["yanlis"], 1)
            self.assertEqual([d for _, d in ist.durum.gecmis], ["dinliyor", "uyku"])
            dogru = await ist.uyandi(uy.Uyanis("alkis", ist.saat()), h, Yakalayici(konusma()))
            self.assertFalse(dogru)
            with open(g.yol) as f:
                satirlar = [json.loads(s) for s in f]
            self.assertEqual([(s["tur"], s["uyandirma"], s["yanlis_uyanma"]) for s in satirlar],
                             [("uyandirma", "alkis", True), ("uyandirma", "alkis", False)])


@unittest.skipUnless(HAZIR, "numpy ve aiohttp gerekir")
class TurGunlugu(unittest.TestCase):
    def test_satir_ve_gizlilik(self):
        with tempfile.TemporaryDirectory() as dz:
            g = gl.TurGunlugu(os.path.join(dz, "a", "turlar.jsonl"))
            from sensei.ses.istemci import Sonuc
            s = Sonuc(soz="Sensei bugün hava nasıl", neden="bitti", yanit="Güneşli.", sure_sn=4.2, yanki_sn=0.1,
                      ilk_ses_sn=2.5, karakter="sensei")
            self.assertTrue(g.yaz(**gl.tur_satiri(s, "sesli", "sozcuk", 1.4)))
            with open(g.yol) as f:
                ham = f.read()
            self.assertNotIn("hava", ham)
            self.assertNotIn("Güneşli", ham)
            v = json.loads(ham)
            self.assertEqual((v["soz_uzunluk"], v["sonuc"], v["karakter"], v["uyandirma"], v["ilk_ses_sn"]),
                             (len("Sensei bugün hava nasıl"), "bitti", "sensei", "sozcuk", 2.5))
            self.assertEqual(os.stat(g.yol).st_mode & 0o777, 0o600)
            with self.assertRaises(ValueError):
                g.yaz(soz="x")

    def test_doner(self):
        with tempfile.TemporaryDirectory() as dz:
            g = gl.TurGunlugu(os.path.join(dz, "t.jsonl"), en_cok_bayt=600)
            for i in range(30):
                g.yaz(tur="yazili", sonuc="bitti", i=i)
            self.assertLessEqual(os.path.getsize(g.yol), 600)
            self.assertTrue(os.path.exists(g.yol + ".1"))

    def test_yazilamazsa_durmaz(self):
        kayit = []
        g = gl.TurGunlugu("/proc/yok/turlar.jsonl", kayit=kayit.append)
        self.assertFalse(g.yaz(tur="yazili"))
        self.assertFalse(g.yaz(tur="yazili"))
        self.assertEqual(len(kayit), 1)


@unittest.skipUnless(HAZIR, "numpy ve aiohttp gerekir")
class Tani(unittest.TestCase):
    def test_olcum(self):
        t = np.arange(16000 * 2) / 16000
        x = 0.25 * np.sin(2 * np.pi * 440 * t)
        x[:8000] = 0.001 * np.random.default_rng(0).standard_normal(8000)
        o = tani.olc(pcm(x))
        self.assertAlmostEqual(o["tepe_dbfs"], -12.0, delta=0.2)
        self.assertLess(o["gurultu_tabani_dbfs"], -55)
        self.assertGreater(o["konusma_payi_dbfs"], -16)
        self.assertEqual(o["kirpilma_orani"], 0.0)
        self.assertEqual(o["sure_sn"], 2.0)
        o = tani.olc(pcm(np.ones(1600)))
        self.assertEqual(o["kirpilma_orani"], 1.0)
        self.assertEqual(tani.olc(b"")["ornek"], 0)

    def test_akis_hizlari(self):
        with tempfile.TemporaryDirectory() as dz:
            os.makedirs(os.path.join(dz, "card2"))
            with open(os.path.join(dz, "card2", "stream0"), "w") as f:
                f.write("USB Audio at usb-xhci, full speed : USB Audio\n\nPlayback:\n  Status: Stop\n"
                        "  Interface 1\n    Rates: 44100, 48000\nCapture:\n  Interface 2\n    Rates: 16000, 48000\n")
            self.assertEqual(tani.akis_hizlari(dz), {"card2": {"calma": [44100, 48000], "yakalama": [16000, 48000]}})

    @unittest.skipUnless(sys.platform.startswith("linux"), "SENSEI'de")
    def test_cihazda_donanimsiz_rapor(self):
        r = tani.tani()
        if r["mikrofon"] is None:
            self.assertTrue(any("mikrofon yok" in e for e in r["eksik"]))
        if r["hoparlor"] is None:
            self.assertTrue(any("hoparlör yok" in e for e in r["eksik"]))
            self.assertNotIn("cal", r)
        json.dumps(r)


@unittest.skipUnless(HAZIR, "numpy ve aiohttp gerekir")
class Zil(unittest.TestCase):
    def test_sentetik_zil(self):
        s = uc.zil_sesi()
        self.assertAlmostEqual(s.sure_sn, 1.2, delta=0.01)
        a = np.frombuffer(s.pcm, "<i2")
        self.assertLess(np.abs(a).max(), 32767 * 0.55)
        self.assertGreater(max(s.zarf), 0.5)
        self.assertEqual(s.zarf[-1], 0.0)                     # desenin sonu sessiz

    def test_hoparlor_yoksa_calmaz(self):
        z = uc.ZilCalici(aygit_bulucu=lambda: None, kayit=lambda m: None)
        self.assertIn("hoparlör yok", z.baslat())
        self.assertFalse(z.caliyor)
        z.durdur()

    def test_sahte_popen_ile_dongu_ve_durdurma(self):
        yazilan = []
        olay = threading.Event()

        class Boru:
            def write(self, b):
                yazilan.append(len(b))
                if sum(yazilan) > 200000:
                    olay.set()

            def flush(self):
                pass

        class Surec:
            def __init__(self, argv, **k):
                self.argv, self.stdin, self.sonlandi = argv, Boru(), False

            def terminate(self):
                self.sonlandi = True
        surecler = []

        def popen(argv, **k):
            surecler.append(Surec(argv, **k))
            return surecler[-1]
        z = uc.ZilCalici(aygit_bulucu=lambda: "plughw:CARD=Hop,DEV=0", popen=popen, kayit=lambda m: None)
        self.assertIn("zil çalıyor", z.baslat())
        self.assertTrue(olay.wait(5))                         # desen döngüyle birden çok kez yazıldı
        z.durdur()
        self.assertFalse(z.caliyor)
        self.assertTrue(surecler[0].sonlandi)
        self.assertEqual(surecler[0].argv[:4], ["aplay", "-q", "-D", "plughw:CARD=Hop,DEV=0"])

    def test_cikis_mesgulse_zil_yeniden_dener(self):
        """Zil başlarken aygıtta SENSEI'nin sesi çalıyorsa (ya da USB koparsa) aplay hemen biter; zil sessiz kalmaz."""
        aygitlar, kayitlar, caldi = [], [], threading.Event()

        class Boru:
            def __init__(self, acik):
                self.acik = acik

            def write(self, b):
                if not self.acik:
                    raise BrokenPipeError()
                caldi.set()

            def flush(self):
                pass

        class Surec:
            def __init__(self, acik):
                self.stdin = Boru(acik)

            def terminate(self):
                pass

        def popen(argv, **k):
            aygitlar.append(argv[3])
            return Surec(len(aygitlar) > 2)
        z = uc.ZilCalici(aygit_bulucu=lambda: "plughw:CARD=Hop,DEV=0", popen=popen, kayit=kayitlar.append)
        z.YENIDEN_SN = 0.02
        z.baslat()
        self.assertTrue(caldi.wait(5))
        z.durdur()
        self.assertFalse(z.caliyor)
        self.assertEqual(len(aygitlar), 3)
        self.assertEqual(len([k for k in kayitlar if "yeniden deneniyor" in k]), 1, "günlüğe bir kez")

    def test_yazma_takilirsa_aplay_oldurulur_ve_yeniden_dener(self):
        """aplay açık kalıp okumayı bırakırsa stdin.write dönmez; bekçi süreci öldürür, yazma BrokenPipe ile çözülür."""
        surecler, caldi = [], threading.Event()

        class Surec:
            def __init__(self):
                self.takili, self.oldu, self.stdin = not surecler, threading.Event(), self

            def write(self, b):
                if self.takili:
                    self.oldu.wait(10)
                    raise BrokenPipeError()
                caldi.set()
                time.sleep(0.001)

            def flush(self):
                pass

            def terminate(self):
                pass

            def kill(self):
                self.oldu.set()

        def popen(argv, **k):
            surecler.append(Surec())
            return surecler[-1]
        z = uc.ZilCalici(aygit_bulucu=lambda: "plughw:CARD=Hop,DEV=0", popen=popen, kayit=lambda m: None)
        z.YENIDEN_SN, z.TAKILMA_SN = 0.02, 0.1
        z.baslat()
        self.assertTrue(caldi.wait(3))
        time.sleep(0.3)                                       # yazma sürdükçe bekçi öldürmez
        z.durdur()
        self.assertEqual((len(surecler), surecler[1].oldu.is_set()), (2, False))


if __name__ == "__main__":
    unittest.main()
