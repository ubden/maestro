"""Panel uyumu (hitapla devir; Maestro panel.py/masa.py salt okundu): karakter alanı (kullanici, bitti, ses),
başka cihazın SENSEI turunun sesinin bu cihazda çalınması, masa_cift (kaybeden sessizce bırakır, kazanan tur_metni
ile turu üstlenir), bilinmeyen olay/alanla çökmeme, hitap sözcüğünün kesilmeden gönderilmesi; yüzün karakter alanı.

Bütünleşik olanlar sahte ajan + sahte masa ile (testler/sahte_maestro.py; Linux + aiohttp).
"""

import os
import shutil
import socket
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sensei import yuz as yz  # noqa: E402
from sensei.ses.tur import TurIzleyici  # noqa: E402

try:
    import aiohttp  # noqa: F401
    from sahte_maestro import SahteAjan, SahteMasa, kullanici_yankisi, ses  # noqa: E402
    from sensei.ses.durum import YuzSurucu  # noqa: E402
    from sensei.ses.istemci import SesIstemcisi  # noqa: E402
    from sensei.ses.uc import CozulmusSes, SahteCalici  # noqa: E402
    BUTUN = hasattr(socket, "AF_UNIX") and sys.platform.startswith("linux")
except ImportError:
    BUTUN = False

AJAN = "aj_sensei"


def turler(e):
    return [x[0] for x in e]


class Izleyici(unittest.TestCase):
    def setUp(self):
        self.iz = TurIzleyici(AJAN, "Sensei, saat kaç?")

    def yanki(self, **ek):
        return dict({"t": "kullanici", "metin": "Sensei, saat kaç?", "masa": AJAN}, **ek)

    def test_karakter_yankidan(self):
        e = self.iz.isle(self.yanki(karakter="sensei"))
        self.assertEqual(e, [("tur_basladi",), ("karakter", "sensei")])

    def test_karakter_bitti_den(self):
        self.iz.isle(self.yanki())
        e = self.iz.isle({"t": "bitti", "karakter": "maestro"})
        self.assertEqual(turler(e), ["karakter", "tur_bitti"])
        self.assertEqual(e[0], ("karakter", "maestro"))

    def test_gecersiz_karakter_yok_sayilir(self):
        self.assertEqual(turler(self.iz.isle(self.yanki(karakter="jarvis"))), ["tur_basladi"])

    def test_baska_cihazin_sensei_turu_sesi_calinir(self):
        e = []
        for o in ({"t": "kullanici", "metin": "Sensei, ışığı aç", "masa": "aj_anapc", "karakter": "sensei"},
                  {"t": "dusunuyor"}, {"t": "delta", "metin": "Açtım "}, {"t": "delta", "metin": "ışığı."},
                  {"t": "ses", "sira": 0, "karakter": "sensei", "veri": b"mp3"}, {"t": "bitti", "karakter": "sensei"}):
            e += self.iz.isle(o)
        self.assertEqual(turler(e), ["yabanci_ses"])
        self.assertEqual(e[0][2], "Açtım ışığı.")
        self.assertFalse(self.iz.bizim)
        # Maestro karakterli başka tur ve karaktersiz ses çalınmaz
        e = []
        for o in ({"t": "kullanici", "metin": "Maestro, x", "masa": "aj_anapc", "karakter": "maestro"},
                  {"t": "ses", "sira": 0, "veri": b"mp3"}, {"t": "ses", "sira": 1, "karakter": "maestro", "veri": b"m"}):
            e += self.iz.isle(o)
        self.assertEqual(e, [])

    def test_cift_kaybetti(self):
        e = self.iz.isle({"t": "masa_cift", "neden": "ilk_gelen", "kazanan": "aj_anapc", "ad": "Ana PC",
                          "kazandi": False, "metin": "Bu söz başka bir cihazda da duyuldu; orada yanıtlanıyor."})
        self.assertEqual(e, [("cift", False, "ilk_gelen", "Bu söz başka bir cihazda da duyuldu; orada yanıtlanıyor.")])
        self.assertFalse(self.iz.bizim)

    def test_cift_kazandi_tur_metniyle_ustlenir(self):
        e = self.iz.isle({"t": "masa_cift", "neden": "hitap", "kazanan": AJAN, "kazandi": True,
                          "tur_metni": "Sensei,  saat kaç"})
        self.assertEqual(turler(e), ["cift", "tur_basladi"])
        self.assertTrue(self.iz.bizim)
        self.assertEqual(self.iz.soz, "Sensei, saat kaç")
        e = self.iz.isle({"t": "delta", "metin": "Dokuz."})
        self.assertEqual(e, [("yanit", "Dokuz.")])

    def test_bilinmeyen_olay_ve_alan(self):
        for o in ({"t": "masa_yeni_bir_sey", "x": 1}, {"t": None}, {}, {"t": "kullanici"}, {"t": "masa_cift"},
                  {"t": "ses", "karakter": "sensei"}, {"t": "ses", "karakter": "sensei", "veri": "metin"},
                  self.yanki(karakter=None, ek={"bilinmeyen": [1, 2]})):
            self.iz.isle(o)


class YuzKarakter(unittest.TestCase):
    def test_ayristirma(self):
        self.assertEqual(yz.ayristir_yuz('{"karakter": "Maestro"}'), {"karakter": "maestro"})
        self.assertEqual(yz.ayristir_yuz('{"karakter": ""}'), {"karakter": ""})
        self.assertEqual(yz.ayristir_yuz('{"karakter": "jarvis"}'), {})
        self.assertEqual(yz.ayristir_yuz('{"karakter": 5}'), {})

    def test_durumda_korunur_dinlenmede_silinir(self):
        y = yz.YuzDurumu(0.0)
        y.uygula({"karakter": "maestro"}, 1.0)
        self.assertEqual(y.karakter, "")                     # uykuda karakter tutulmaz
        y.uygula({"durum": "dusunuyor", "karakter": "maestro"}, 2.0)
        self.assertEqual(y.karakter, "maestro")
        y.uygula({"durum": "konusuyor", "metin": "x"}, 3.0)
        self.assertEqual(y.karakter, "maestro")
        self.assertEqual(y.ozet(3.0)["karakter"], "maestro")
        y.uygula({"durum": "uyku"}, 4.0)
        self.assertEqual(y.karakter, "")


async def sahte_coz(veri):
    return CozulmusSes(veri, b"\0\0" * 2205, 22050, 0.1, (0.2, 0.8))


@unittest.skipUnless(BUTUN, "Linux ve aiohttp gerekir")
class Butunlesik(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.klasor = tempfile.mkdtemp(prefix="spu")
        self.ajan = await SahteAjan(self.klasor).basla()
        self.masa = await SahteMasa(self.ajan).basla()
        self.izler = []
        self.surucu = YuzSurucu(None, kayit=self.izler.append)
        self.calici = SahteCalici(os.path.join(self.klasor, "ses"), gercek_zaman=True)

    async def asyncTearDown(self):
        await self.masa.dur()
        await self.ajan.dur()
        shutil.rmtree(self.klasor, ignore_errors=True)

    def istemci(self, **ayar):
        a = {"masa_soketi": self.ajan.yol, "hata_gosterim_sn": 0, **ayar}
        return SesIstemcisi(a, self.surucu, self.calici, cozucu=sahte_coz, izle=self.izler.append)

    def yuzler(self):
        return [yz.ayristir_yuz(s.split(" ", 1)[1]) for s in self.surucu.gonderilen if s.startswith("yuz ")]

    async def test_karakter_yuze_gider_hitap_kesilmez(self):
        async def senaryo(masa, ws, kayit, j):
            if j["t"] == "kullanici":
                for o in (dict(kullanici_yankisi(j), karakter="sensei"), {"t": "delta", "metin": "Dokuz."},
                          ses(karakter="sensei"), {"t": "bitti", "karakter": "sensei"}):
                    await masa.gonder(ws, o)
        self.masa.senaryo = senaryo
        s = await self.istemci().soz_isle("Sensei, saat kaç?")
        self.assertTrue(s.basarili, (s.neden, s.hata))
        self.assertEqual(s.karakter, "sensei")
        gelen = [j for j in self.masa.gelen() if j["t"] == "kullanici"]
        self.assertEqual(gelen[0]["metin"], "Sensei, saat kaç?")          # hitap kesilmedi
        konus = [a for a in self.yuzler() if a.get("durum") == "konusuyor"]
        self.assertEqual(konus[0].get("karakter"), "sensei")
        self.assertIn({"karakter": "sensei"}, self.yuzler())

    async def test_maestro_karakteri(self):
        async def senaryo(masa, ws, kayit, j):
            if j["t"] == "kullanici":
                for o in (dict(kullanici_yankisi(j), karakter="maestro"), {"t": "delta", "metin": "Tamam."}, ses(),
                          {"t": "bitti", "karakter": "maestro"}):
                    await masa.gonder(ws, o)
        self.masa.senaryo = senaryo
        s = await self.istemci().soz_isle("Maestro, yedekleri say")
        self.assertTrue(s.basarili, (s.neden, s.hata))
        konus = [a for a in self.yuzler() if a.get("durum") == "konusuyor"]
        self.assertEqual(konus[0].get("karakter"), "maestro")

    async def test_cift_kaybeden_sessizce_birakir(self):
        async def senaryo(masa, ws, kayit, j):
            if j["t"] == "kullanici":
                await masa.gonder(ws, {"t": "masa_cift", "neden": "ilk_gelen", "kazanan": "aj_anapc",
                                       "ad": "Ana PC", "kazandi": False,
                                       "metin": "Bu söz başka bir cihazda da duyuldu; orada yanıtlanıyor."})
        self.masa.senaryo = senaryo
        t0 = time.monotonic()
        s = await self.istemci(yanki_bekleme_sn=30).soz_isle("Sensei, ışığı aç")
        self.assertLess(time.monotonic() - t0, 5)                          # yankıyı beklemedi
        self.assertEqual((s.neden, s.hata), ("cift", ""))
        self.assertEqual(s.durumlar, ["anliyor", "uyku"])                  # hata yüzü yok
        self.assertEqual(s.cift, {"kazandi": False, "neden": "ilk_gelen"})

    async def test_cift_kazanan_turu_ustlenir(self):
        async def senaryo(masa, ws, kayit, j):
            if j["t"] == "kullanici":
                for o in ({"t": "masa_cift", "neden": "hitap", "kazanan": "aj_sensei", "kazandi": True,
                           "tur_metni": "Sensei, ışığı aç"},
                          {"t": "delta", "metin": "Açtım."}, ses(karakter="sensei"), {"t": "bitti"}):
                    await masa.gonder(ws, o)
        self.masa.senaryo = senaryo
        s = await self.istemci().soz_isle("Sensei ışığı aç")
        self.assertTrue(s.basarili, (s.neden, s.hata, self.izler))
        self.assertEqual(s.yanit, "Açtım.")
        self.assertEqual(s.durumlar, ["anliyor", "dusunuyor", "konusuyor", "uyku"])

    async def test_baska_cihazin_sensei_turu_bizde_calar(self):
        # sözümüz sıradayken (Maestro meşgul) Ana PC'nin "Sensei, …" turu sürüyor; sesi bize yönlendi
        async def senaryo(masa, ws, kayit, j):
            if j["t"] == "kullanici":
                for o in ({"t": "masa_sira", "n": 1},
                          {"t": "kullanici", "metin": "Sensei, kaç derece", "masa": "aj_anapc", "karakter": "sensei"},
                          {"t": "delta", "metin": "Yirmi iki derece."}, ses(karakter="sensei"), {"t": "bitti"},
                          dict(kullanici_yankisi(j), karakter="sensei"), {"t": "delta", "metin": "Dokuz."}, ses(),
                          {"t": "bitti"}):
                    await masa.gonder(ws, o)
        self.masa.senaryo = senaryo
        s = await self.istemci().soz_isle("Sensei, saat kaç?")
        self.assertTrue(s.basarili, (s.neden, s.hata, self.izler))
        self.assertEqual(len(self.calici.calinan), 2)
        konus = [a for a in self.yuzler() if a.get("durum") == "konusuyor"]
        self.assertEqual(konus[0]["metin"], "Yirmi iki derece.")
        self.assertEqual(konus[0]["karakter"], "sensei")
        self.assertEqual(s.yanit, "Dokuz.")                                # başka turun metni bizim yanıtımız değil

    async def test_bilinmeyen_olay_cokertmez(self):
        async def senaryo(masa, ws, kayit, j):
            if j["t"] == "kullanici":
                for o in ({"t": "masa_gelecekte_bir_olay", "x": {"y": 1}}, dict(kullanici_yankisi(j), yeni_alan=3),
                          {"t": "delta", "metin": "Tamam.", "karakter": "kimse"}, ses(karakter=42),
                          {"t": "bitti", "yeni": True}):
                    await masa.gonder(ws, o)
        self.masa.senaryo = senaryo
        s = await self.istemci().soz_isle("x")
        self.assertTrue(s.basarili, (s.neden, s.hata))


if __name__ == "__main__":
    unittest.main()
