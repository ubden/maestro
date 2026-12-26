"""sensei-soyle (sensei/soyle.py): parçalama, hece, sentetik zarf, plan ve yüzü süren akış.

Akış sınamaları sahte bir ekranla koşar: her `yuz` satırı ekranın kendi ayrıştırıcısından (sensei/yuz.py ayristir_yuz)
ve durum makinesinden (YuzDurumu) geçer; sahiplik denetimi gerçek `mesaj_sayisi` mantığıyla işler. Saat sahtedir
(uyu saati ilerletir), sınamalar beklemez. Pillow ve /dev/fb0 gerekmez (altyazı genişliği sınaması hariç).
"""

import asyncio
import fcntl
import io
import json
import math
import os
import struct
import sys
import tempfile
import textwrap
import threading
import time
import unittest
import wave
from contextlib import redirect_stderr

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sensei import soyle as sy  # noqa: E402
from sensei import yuz as yz  # noqa: E402

UZUN = ("Merhaba, ben Sensei. Maestro'nun ekranı ve yüzüyüm; bugün masanın üstünde duruyorum. "
        "Henüz mikrofonum ve hoparlörüm yok, bu yüzden söylediklerimi yalnız ekranda altyazı olarak "
        "gösterebiliyorum, ağzım da metne göre hareket ediyor. Hoparlör takılınca sesimi de duyacaksınız!")


def sigiyor(metin, sutun=sy.ALTYAZI_SUTUN, satir=sy.ALTYAZI_SATIR):
    return len(textwrap.wrap(metin, width=sutun, break_long_words=True, break_on_hyphens=False)) <= satir


class ParcalamaSinama(unittest.TestCase):
    def test_kisa_tek_parca(self):
        self.assertEqual(sy.parcala("Merhaba, ben Sensei."), ["Merhaba, ben Sensei."])

    def test_bos(self):
        self.assertEqual(sy.parcala("  \n\t "), [])

    def test_uzun_cumle_cumle(self):
        p = sy.parcala(UZUN)
        self.assertGreater(len(p), 2)
        for x in p:
            self.assertTrue(sigiyor(x), x)
        self.assertEqual(" ".join(p).split(), UZUN.split())       # kelime kaybı yok
        self.assertEqual(p[0], "Merhaba, ben Sensei.")              # cümle sınırında bölünür

    def test_ekranda_kirpilmaz(self):
        for x in sy.parcala(UZUN):
            satirlar = yz.sigdir(x, sy.ALTYAZI_SUTUN, sy.ALTYAZI_SATIR)
            self.assertEqual(" ".join(satirlar).split(), x.split())  # sigdir baştan kırpmadı ("…" yok)

    def test_tirnak_sonrasi_cumle(self):
        m = ("Kullanıcı \"SENSEI'yi bir konuştur, yüzünü görmek istiyorum.\" dedi ve bekledi; "
             "Maestro da bu isteği yerine getirmek için SENSEI'ye kısa bir cümle söyletti.")
        p = sy.parcala(m)
        self.assertEqual(" ".join(p).split(), m.split())
        self.assertTrue(all(sigiyor(x) for x in p))

    def test_virgulden_bolunur(self):
        m = ("Bu cümle bilerek çok uzun yazıldı, iki satıra sığmaması gerekiyor, bu yüzden virgüllerden "
             "bölünmeli ve her parça ekrana kırpılmadan sığmalı")
        p = sy.parcala(m)
        self.assertGreater(len(p), 1)
        self.assertTrue(p[0].endswith(","))
        self.assertTrue(all(sigiyor(x) for x in p))
        self.assertEqual(" ".join(p).split(), m.split())

    def test_cok_uzun_kelime(self):
        adres = "https://maestro.example.com/" + "a" * 150
        p = sy.parcala(f"Adres şu: {adres} tamam.")
        self.assertTrue(all(sigiyor(x) for x in p))
        self.assertEqual("".join(" ".join(p).split()), "".join(f"Adres şu: {adres} tamam.".split()))

    def test_temizle(self):
        self.assertEqual(sy.temizle("**Merhaba**\n\t`ben`  Sensei\x07"), "Merhaba ben Sensei")


class HeceSinama(unittest.TestCase):
    def test_unlu_sayisi(self):
        for kelime, hece in (("Merhaba,", 3), ("ben", 1), ("Sensei.", 3), ("İstanbul", 3), ("düşünüyorum", 5),
                             ("TV", 2), ("2026", 6), ("...", 0), ("Maestro'nun", 4)):
            self.assertEqual(sy.hece_say(kelime), hece, kelime)

    def test_metin(self):
        self.assertEqual(sy.hece_say("Merhaba, ben Sensei."), 7)


class ZarfSinama(unittest.TestCase):
    def test_sure_ve_aralik(self):
        sure, zarf = sy.sentetik_zarf("Merhaba, ben Sensei.")
        beklenen = 7 / sy.HIZ + sy.VIRGUL_SN + sy.KELIME_ARASI_SN
        self.assertAlmostEqual(sure, beklenen, places=6)
        self.assertEqual(len(zarf), math.ceil(sure / yz.ZARF_ADIM))
        self.assertTrue(all(0.0 <= v <= 1.0 for v in zarf))
        self.assertGreater(max(zarf), 0.4)

    def test_ayni_metin_ayni_zarf(self):
        self.assertEqual(sy.sentetik_zarf("Bir iki üç."), sy.sentetik_zarf("Bir iki üç."))

    def test_cumle_sonu_sessizlik(self):
        _, zarf = sy.sentetik_zarf("Evet. Hayır, belki yarın.")
        # "Evet." (2 hece = 0,36 sn) sonrasında 0,45 sn sessizlik: en az 3 sıfır örnek art arda
        en_uzun = sayac = 0
        for v in zarf:
            sayac = sayac + 1 if v == 0.0 else 0
            en_uzun = max(en_uzun, sayac)
        self.assertGreaterEqual(en_uzun, 3)

    def test_hiz(self):
        yavas, _ = sy.sentetik_zarf("Merhaba ben Sensei", hiz=3)
        hizli, _ = sy.sentetik_zarf("Merhaba ben Sensei", hiz=10)
        self.assertGreater(yavas, hizli * 2)

    def test_hecesiz(self):
        self.assertEqual(sy.sentetik_zarf("..."), (0.0, []))


class PlanSinama(unittest.TestCase):
    def test_sentetik_plan(self):
        plan, toplam = sy.konusma_plani(UZUN)
        self.assertEqual([p.metin for p in plan], sy.parcala(UZUN))
        self.assertEqual(plan[0].bas_sn, 0.0)
        for a, b in zip(plan, plan[1:]):
            self.assertAlmostEqual(a.bas_sn + a.sure_sn, b.bas_sn, places=6)
        self.assertAlmostEqual(plan[-1].bas_sn + plan[-1].sure_sn, toplam, places=6)

    def test_ses_suresine_orantilanir(self):
        ses_zarfi = tuple(round((i % 7) / 7, 2) for i in range(200))       # 20 sn
        plan, toplam = sy.konusma_plani(UZUN, ses_suresi=20.0, ses_zarfi=ses_zarfi)
        self.assertAlmostEqual(toplam, 20.0, places=6)
        birlesik = [v for p in plan for v in p.zarf]
        self.assertEqual(tuple(birlesik), ses_zarfi[: len(birlesik)])       # dilimler sırayla, boşluksuz
        self.assertGreaterEqual(len(birlesik), 199)
        for p in plan:
            self.assertAlmostEqual(p.bas_sn / yz.ZARF_ADIM, round(p.bas_sn / yz.ZARF_ADIM), places=6)


# ------------------------------------------------------------------ sahte ekran ve saat

class Saat:
    def __init__(self, t=1000.0):
        self.t = t

    def __call__(self):
        return self.t

    async def uyu(self, sn):
        self.t += max(0.0, sn)
        await asyncio.sleep(0)


class SahteEkran:
    """Denetim soketinin `durum`, `yuz`, `olay` komutları; yüz mantığı ekranın kendisi (YuzDurumu)."""

    SAYFALAR = ("bekleme", "sistem", "maestro", "yuz")

    def __init__(self, saat):
        self.saat = saat
        self.kilit = threading.Lock()     # gerçek denetim sunucusu da bağlantıları sırayla işler
        self.y = yz.YuzDurumu(saat())
        self.no, self.yuz_no = 0, 3
        self.kip = "normal"
        self.gelen = []          # (an, yuz satırı) bizden gelenler
        self.olaylar = []
        self.zamanli = []        # (an, alanlar): o andan sonraki ilk istekte "başkası" uygular
        self.kapali = False

    def yabanci(self, alanlar):
        self.no = self.y.komut(alanlar, self.no, self.yuz_no, self.saat())

    def _zamanli(self):
        kalan = []
        for an, alanlar in self.zamanli:
            if self.saat() >= an:
                self.yabanci(alanlar)
            else:
                kalan.append((an, alanlar))
        self.zamanli = kalan

    def __call__(self, satir):
        with self.kilit:
            return self._isle(satir)

    def _isle(self, satir):
        if self.kapali:
            raise FileNotFoundError(2, "yok")
        self._zamanli()
        komut, _, govde = satir.partition(" ")
        if komut == "durum":
            self.no, _ = self.y.zamanla(self.no, self.yuz_no, self.saat())
            return json.dumps({"kip": self.kip, "sayfa": self.SAYFALAR[self.no], "yuz": self.y.ozet(self.saat())})
        if komut == "olay":
            self.olaylar.append(yz.ayristir_olay(govde))
            return json.dumps({"tamam": True, "olay_sayisi": len(self.olaylar)})
        if komut == "yuz":
            assert len(satir.encode("utf-8")) < 4096, "satır sınırı"
            try:
                alanlar = yz.ayristir_yuz(govde)
            except ValueError as e:
                return json.dumps({"hata": str(e)})
            self.gelen.append((self.saat(), satir))
            self.no = self.y.komut(alanlar, self.no, self.yuz_no, self.saat())
            return json.dumps({"tamam": True, "durum": self.y.durum, "sayfa": self.SAYFALAR[self.no]})
        return json.dumps({"hata": "bilinmeyen komut"})

    def alanlar(self):
        return [yz.ayristir_yuz(s.split(" ", 1)[1]) for _, s in self.gelen]

    def durumlar(self):
        return [a["durum"] for a in self.alanlar() if "durum" in a]


class SahteCalici:
    def __init__(self, saat, hata=None):
        self.saat = saat
        self.hata = hata
        self.calinan = []
        self.kesildi = False

    async def cal(self, ses, basladi=None, etiket="yanit"):
        if self.hata:
            raise self.hata
        bas = self.saat()
        if basladi:
            basladi(bas)
        self.calinan.append((bas, ses.sure_sn, etiket))
        son = bas + ses.sure_sn
        while self.saat() < son and not self.kesildi:
            await asyncio.sleep(0.001)
        return not self.kesildi

    async def kes(self):
        self.kesildi = True


def wav_yaz(yol, sure=1.5, hiz=16000, kanal=1):
    """Konuşmaya benzer WAV: 0,3 sn ton, 0,2 sn sessizlik."""
    n = int(sure * hiz)
    veri = bytearray()
    for i in range(n):
        t = i / hiz
        v = int(12000 * math.sin(2 * math.pi * 220 * t)) if (t % 0.5) < 0.3 else 0
        veri += struct.pack("<h", v) * kanal
    with wave.open(yol, "wb") as w:
        w.setnchannels(kanal)
        w.setsampwidth(2)
        w.setframerate(hiz)
        w.writeframes(bytes(veri))


class AkisTemeli(unittest.TestCase):
    def setUp(self):
        self.saat = Saat()
        self.ekran = SahteEkran(self.saat)
        self.gecici = tempfile.TemporaryDirectory()
        self.cikti = []
        self.calici = SahteCalici(self.saat)

    def tearDown(self):
        self.gecici.cleanup()

    def soyleyici(self, **k):
        return sy.Soyleyici(self.ekran, saat=self.saat, uyu=self.saat.uyu, yaz=self.cikti.append,
                            kilit_yolu=os.path.join(self.gecici.name, "soyle.kilit"),
                            iz_yolu=os.path.join(self.gecici.name, "soyle.iz"),
                            calici_fabrikasi=lambda aygit: self.calici, **k)

    def calistir(self, metin="", soyleyici=None, **k):
        return asyncio.run((soyleyici or self.soyleyici()).calistir(metin, **k))

    def yazi(self):
        return "\n".join(self.cikti)


class AkisSinama(AkisTemeli):
    def test_olagan(self):
        t0 = self.saat()
        s = self.calistir("Merhaba, ben Sensei.")
        self.assertEqual(s.kod, sy.CIKIS_TAMAM)
        self.assertEqual(self.ekran.durumlar(), ["konusuyor", "uyku"])
        ilk = self.ekran.alanlar()[0]
        self.assertEqual(ilk["metin"], "Merhaba, ben Sensei.")
        self.assertGreater(len(ilk["zarf"]), 10)
        self.assertAlmostEqual(ilk["bas"], t0, places=2)
        self.assertIn("hoparlör yok, yalnız ekranda", self.yazi())
        self.assertEqual(self.ekran.y.durum, "uyku")
        self.assertEqual(self.ekran.no, 3)                       # yüz sayfasına geçildi (dönüş 20 sn sonra)
        sure, _ = sy.sentetik_zarf("Merhaba, ben Sensei.")
        self.assertAlmostEqual(self.ekran.gelen[-1][0] - t0, sure + sy.KUYRUK_SN, delta=sy.YOKLAMA_SN)
        self.assertEqual([o["tur"] for o in self.ekran.olaylar], ["maestro"])
        self.assertEqual(s.soylenen, 1)

    def test_duygu(self):
        """--duygu konuşmanın her yüz komutuna (uyku hariç) eklenir; ekranın sözleşmesi kabul eder; gösteride de geçer."""
        s = self.calistir("Bitti, tamam!", durum="onay", sure=1, duygu="mutlu")
        self.assertEqual(s.kod, sy.CIKIS_TAMAM)
        alanlar = self.ekran.alanlar()
        self.assertEqual([a.get("duygu") for a in alanlar if a.get("durum") != "uyku"], ["mutlu"] * (len(alanlar) - 1))
        self.assertNotIn("duygu", alanlar[-1])                   # uykuya dönüşte duygu yok
        self.assertEqual(alanlar[-1]["durum"], "uyku")
        with self.assertRaises(ValueError):
            self.calistir("x", duygu="kizgin")
        a = sy.secenekler(["--duygu", "heyecanli", "Merhaba"])
        self.assertEqual(a.duygu, "heyecanli")

    def test_uzun_metin_cumle_cumle(self):
        s = self.calistir(UZUN)
        self.assertEqual(s.kod, sy.CIKIS_TAMAM)
        plan, toplam = sy.konusma_plani(UZUN)
        metinler = [a["metin"] for a in self.ekran.alanlar() if "metin" in a]
        self.assertEqual(metinler, [p.metin for p in plan])
        anlar = [an for an, s_ in self.ekran.gelen if "metin" in s_]
        t0 = anlar[0]
        for an, p in zip(anlar, plan):
            self.assertAlmostEqual(an - t0, p.bas_sn, delta=0.01)   # her parça zamanında
        for a, p in zip([a for a in self.ekran.alanlar() if "metin" in a], plan):
            self.assertAlmostEqual(a["bas"] - t0, p.bas_sn, delta=0.01)
            self.assertEqual(list(a["zarf"]), p.zarf)
        self.assertEqual(s.soylenen, len(plan))
        self.assertEqual(self.ekran.durumlar(), ["konusuyor", "uyku"])

    def test_ekran_yok(self):
        self.ekran.kapali = True
        s = self.calistir("Merhaba")
        self.assertEqual(s.kod, sy.CIKIS_EKRAN_YOK)
        self.assertIn("ekran servisi çalışmıyor", self.yazi())

    def test_mesgul_ses_istemcisi_turu(self):
        self.ekran.yabanci({"durum": "dusunuyor", "metin": "Saat kaç?"})
        s = self.calistir("Merhaba")
        self.assertEqual(s.kod, sy.CIKIS_MESGUL)
        self.assertEqual(self.ekran.gelen, [])                   # yüze dokunulmadı
        self.assertIn("Meşgul", self.yazi())
        self.assertIn("düşünüyor", self.yazi())

    def test_mik_yok_ve_uyku_mesgul_degil(self):
        self.ekran.yabanci({"durum": "mik_yok", "ileti": "yok"})
        self.assertEqual(self.calistir("Merhaba").kod, sy.CIKIS_TAMAM)

    def test_bekle_bosalinca_konusur(self):
        self.ekran.yabanci({"durum": "konusuyor", "metin": "önceki yanıt"})
        self.ekran.zamanli.append((self.saat() + 2.5, {"durum": "uyku"}))
        s = self.calistir("Merhaba", bekle_sn=10)
        self.assertEqual(s.kod, sy.CIKIS_TAMAM)
        self.assertEqual(self.ekran.durumlar(), ["konusuyor", "uyku"])

    def test_bekle_dolarsa_mesgul(self):
        self.ekran.yabanci({"durum": "onay", "metin": "kart"})
        s = self.calistir("Merhaba", bekle_sn=3)
        self.assertEqual(s.kod, sy.CIKIS_MESGUL)
        self.assertEqual(self.ekran.gelen, [])

    def test_zorla(self):
        self.ekran.yabanci({"durum": "dusunuyor"})
        s = self.calistir("Merhaba", zorla=True)
        self.assertEqual(s.kod, sy.CIKIS_TAMAM)
        self.assertIn("--zorla", self.yazi())

    def test_kilit(self):
        with open(os.path.join(self.gecici.name, "soyle.kilit"), "a") as f:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            s = self.calistir("Merhaba")
        self.assertEqual(s.kod, sy.CIKIS_MESGUL)
        self.assertIn("başka bir sensei-soyle", self.yazi())
        self.assertEqual(self.ekran.gelen, [])
        self.cikti.clear()
        self.assertEqual(self.calistir("Merhaba").kod, sy.CIKIS_TAMAM)   # kilit bırakılınca

    def test_kilit_birakilir(self):
        self.calistir("Bir.")
        self.calistir("İki.")
        self.assertEqual(self.ekran.durumlar(), ["konusuyor", "uyku", "konusuyor", "uyku"])

    def test_oldurulmus_soyle_kalintisi_mesgul_degil(self):
        # önceki sensei-soyle konuşurken öldürüldü (SIGKILL): yüz "konusuyor"da kaldı, iz dosyası onun sayısını tutuyor
        onceki = self.soyleyici()
        onceki.beklenen = 0

        async def yarim():
            await onceki._yolla(durum="konusuyor", metin="yarım", zarf=[0.5], bas=self.saat())
        asyncio.run(yarim())
        self.assertEqual(self.ekran.y.durum, "konusuyor")
        s = self.calistir("Merhaba")
        self.assertEqual(s.kod, sy.CIKIS_TAMAM)
        self.assertEqual(self.ekran.durumlar(), ["konusuyor", "konusuyor", "uyku"])

    def test_kalinti_sonra_baskasi_dokunduysa_mesgul(self):
        onceki = self.soyleyici()
        onceki.beklenen = 0

        async def yarim():
            await onceki._yolla(durum="konusuyor", metin="yarım")
        asyncio.run(yarim())
        self.ekran.yabanci({"durum": "anliyor", "metin": "ses istemcisi"})
        self.assertEqual(self.calistir("Merhaba").kod, sy.CIKIS_MESGUL)

    def test_araya_girilirse_susar(self):
        plan, _ = sy.konusma_plani(UZUN)
        self.ekran.zamanli.append((self.saat() + plan[1].bas_sn + 0.2, {"durum": "anliyor", "metin": "ses"}))
        s = self.calistir(UZUN)
        self.assertEqual(s.kod, sy.CIKIS_YARIDA)
        self.assertEqual(s.soylenen, 2)
        self.assertEqual(self.ekran.durumlar(), ["konusuyor"])      # uykuya almadı
        self.assertEqual(self.ekran.y.durum, "anliyor")              # yüz ses istemcisinde kaldı
        self.assertIn("Yarıda kaldı", self.yazi())

    def test_ayni_durumda_yabanci_metin_de_yakalanir(self):
        plan, _ = sy.konusma_plani(UZUN)
        self.ekran.zamanli.append((self.saat() + 0.7, {"metin": "başkasının altyazısı"}))
        s = self.calistir(UZUN)
        self.assertEqual(s.kod, sy.CIKIS_YARIDA)
        self.assertEqual(s.soylenen, 1)

    def test_gosteri_metinsiz(self):
        t0 = self.saat()
        s = self.calistir("", durum="duyuyor", sure=5)
        self.assertEqual(s.kod, sy.CIKIS_TAMAM)
        self.assertEqual(self.ekran.durumlar(), ["duyuyor", "uyku"])
        self.assertAlmostEqual(self.ekran.gelen[-1][0] - t0, 5.0, delta=sy.YOKLAMA_SN)
        self.assertEqual(self.ekran.olaylar, [])
        self.assertNotIn("hoparlör", self.yazi())

    def test_gosteri_sonra_konusma(self):
        s = self.calistir("Buldum.", durum="dusunuyor", sure=2)
        self.assertEqual(s.kod, sy.CIKIS_TAMAM)
        self.assertEqual(self.ekran.durumlar(), ["dusunuyor", "konusuyor", "uyku"])
        anlar = [an for an, _ in self.ekran.gelen]
        self.assertAlmostEqual(anlar[1] - anlar[0], 2.0, delta=sy.YOKLAMA_SN)

    def test_gosteri_sirasinda_araya_girilir(self):
        self.ekran.zamanli.append((self.saat() + 1.0, {"durum": "anliyor"}))
        s = self.calistir("Merhaba", durum="dusunuyor", sure=5)
        self.assertEqual(s.kod, sy.CIKIS_YARIDA)
        self.assertEqual(self.ekran.durumlar(), ["dusunuyor"])

    def test_elle_sayfa_secildiyse_not(self):
        self.ekran.y.elle_degisti(self.saat())                 # az önce elle sayfa değiştirildi
        s = self.calistir("Merhaba")
        self.assertEqual(s.kod, sy.CIKIS_TAMAM)
        self.assertIn("yüz sayfasına geçmedi", self.yazi())
        self.assertEqual(self.yazi().count("yüz sayfasına geçmedi"), 1)

    def test_kesilirse_uykuya_alir(self):
        """SIGTERM gibi: görev beklerken iptal edilir; yüz hâlâ bizim olduğundan uykuya alınır."""
        gorev = []
        uyu = self.saat.uyu

        async def iptal_eden_uyu(sn):
            if len(self.ekran.gelen) == 2:          # ikinci parça gitti; sıradaki beklemede kes
                gorev[0].cancel()
            await uyu(sn)

        async def kos():
            s = sy.Soyleyici(self.ekran, saat=self.saat, uyu=iptal_eden_uyu, yaz=self.cikti.append,
                             kilit_yolu=os.path.join(self.gecici.name, "k"), iz_yolu=os.path.join(self.gecici.name, "i"))
            gorev.append(asyncio.ensure_future(s.calistir(UZUN)))
            with self.assertRaises(asyncio.CancelledError):
                await gorev[0]
        asyncio.run(kos())
        self.assertEqual(self.ekran.durumlar(), ["konusuyor", "uyku"])
        self.assertEqual(len(self.ekran.gelen), 3)
        self.assertIn("uykuya alındı", self.yazi())

    def test_kesilme_komut_yoldayken(self):
        """Komut ekrana giderken iptal: satır yine ulaşır, sayaç kaymaz, uyku yine gönderilir."""
        gorev = []
        ekran = self.ekran

        def gonderici(satir):
            cevap = ekran(satir)
            if satir.startswith("yuz") and len(ekran.gelen) == 2:
                gorev[0].get_loop().call_soon_threadsafe(gorev[0].cancel)
                time.sleep(0.05)                    # iptal, yanıt dönmeden işlensin
            return cevap

        async def kos():
            s = sy.Soyleyici(gonderici, saat=self.saat, uyu=self.saat.uyu, yaz=self.cikti.append,
                             kilit_yolu=os.path.join(self.gecici.name, "k"), iz_yolu=os.path.join(self.gecici.name, "i"))
            gorev.append(asyncio.ensure_future(s.calistir(UZUN)))
            with self.assertRaises(asyncio.CancelledError):
                await gorev[0]
        asyncio.run(kos())
        self.assertEqual(self.ekran.durumlar(), ["konusuyor", "uyku"])
        self.assertEqual(self.ekran.y.durum, "uyku")

    def test_her_satir_ekran_sozlesmesine_uyar(self):
        self.calistir(UZUN * 3)          # ~1300 karakter
        for _, satir in self.ekran.gelen:
            self.assertLess(len(satir.encode("utf-8")), 4096)
            yz.ayristir_yuz(satir.split(" ", 1)[1])


class SesSinama(AkisTemeli):
    def setUp(self):
        super().setUp()
        self.wav = os.path.join(self.gecici.name, "ses.wav")
        wav_yaz(self.wav, 1.5)

    def test_wav_hoparlorsuz_gercek_zarf(self):
        s = self.calistir("Merhaba, ben Sensei.", ses_yolu=self.wav)
        self.assertEqual(s.kod, sy.CIKIS_TAMAM)
        self.assertIn("hoparlör yok, yalnız ekranda (dalga ses dosyasının zarfıyla, 1,5 sn)", self.yazi())
        ilk = self.ekran.alanlar()[0]
        gercek = sy.wav_oku(self.wav).zarf
        self.assertEqual(ilk["zarf"], tuple(gercek[: len(ilk["zarf"])]))
        self.assertEqual(len(ilk["zarf"]), 15)
        self.assertEqual(self.calici.calinan, [])

    def test_wav_stereo(self):
        stereo = os.path.join(self.gecici.name, "stereo.wav")
        wav_yaz(stereo, 1.0, kanal=2)
        ses = sy.wav_oku(stereo)
        self.assertAlmostEqual(ses.sure_sn, 1.0, places=3)
        self.assertEqual(ses.zarf, sy.wav_oku(self._mono(1.0)).zarf)

    def _mono(self, sure):
        yol = os.path.join(self.gecici.name, "mono.wav")
        wav_yaz(yol, sure)
        return yol

    def test_hoparlorle_calar(self):
        s = self.calistir("Merhaba, ben Sensei.", ses_yolu=self.wav, hoparlor="plughw:CARD=Sahte,DEV=0")
        self.assertEqual(s.kod, sy.CIKIS_TAMAM)
        self.assertEqual(len(self.calici.calinan), 1)
        bas, sure, _ = self.calici.calinan[0]
        self.assertAlmostEqual(sure, 1.5, places=3)
        self.assertAlmostEqual(self.ekran.alanlar()[0]["bas"], bas, places=2)
        self.assertIn("hoparlörden çalınıyor", self.yazi())
        self.assertNotIn("hoparlör yok", self.yazi())

    def test_hoparlor_var_ses_yok(self):
        s = self.calistir("Merhaba", hoparlor="plughw:CARD=Sahte,DEV=0")
        self.assertEqual(s.kod, sy.CIKIS_TAMAM)
        self.assertIn("çalınacak ses yok", self.yazi())
        self.assertEqual(self.calici.calinan, [])

    def test_hoparlor_acilamazsa_ekranda_surer(self):
        self.calici.hata = OSError("aplay yok")
        s = self.calistir("Merhaba", ses_yolu=self.wav, hoparlor="plughw:CARD=Sahte,DEV=0")
        self.assertEqual(s.kod, sy.CIKIS_TAMAM)
        self.assertIn("ses çalınamadı", self.yazi())
        self.assertIn("hoparlör açılamadı, yalnız ekranda", self.yazi())
        self.assertNotIn("hoparlörden çalınıyor", self.yazi())
        self.assertEqual(self.ekran.durumlar(), ["konusuyor", "uyku"])

    def test_sessiz(self):
        s = self.calistir("Merhaba", ses_yolu=self.wav, hoparlor="plughw:CARD=Sahte,DEV=0", sessiz=True)
        self.assertEqual(s.kod, sy.CIKIS_TAMAM)
        self.assertEqual(self.calici.calinan, [])
        self.assertIn("--sessiz", self.yazi())

    def test_bozuk_dosya_sentetige_doner(self):
        bozuk = os.path.join(self.gecici.name, "bozuk.wav")
        with open(bozuk, "wb") as f:
            f.write(b"bu bir wav degil")
        s = self.calistir("Merhaba", ses_yolu=bozuk)
        self.assertEqual(s.kod, sy.CIKIS_TAMAM)
        self.assertIn("ses dosyası okunamadı", self.yazi())
        self.assertIn("hoparlör yok, yalnız ekranda (dalga metinden üretilen zarfla)", self.yazi())

    def test_araya_girilince_ses_kesilir(self):
        self.ekran.zamanli.append((self.saat() + 0.6, {"durum": "anliyor"}))
        s = self.calistir("Merhaba, ben Sensei.", ses_yolu=self.wav, hoparlor="plughw:CARD=Sahte,DEV=0")
        self.assertEqual(s.kod, sy.CIKIS_YARIDA)
        self.assertTrue(self.calici.kesildi)


class KomutSatiriSinama(unittest.TestCase):
    def hata(self, argv):
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as c:
            sy.secenekler(argv)
        return c.exception.code

    def test_metin_birlesir(self):
        a = sy.secenekler(["Merhaba,", "ben", "Sensei."])
        self.assertEqual(a.metin, "Merhaba, ben Sensei.")
        self.assertIsNone(a.durum)

    def test_durum_adi(self):
        self.assertEqual(sy.secenekler(["--durum", "dinliyor"]).durum, "duyuyor")
        self.assertEqual(sy.secenekler(["--durum", "dusunuyor", "Tamam"]).durum, "dusunuyor")

    def test_kullanim_hatalari(self):
        self.assertEqual(self.hata([]), 2)
        self.assertEqual(self.hata(["   "]), 2)
        self.assertEqual(self.hata(["x" * (sy.METIN_EN_COK + 1)]), 2)
        self.assertEqual(self.hata(["--durum", "dinliyor", "--sure", "500"]), 2)
        self.assertEqual(self.hata(["--durum", "uyku"]), 2)
        self.assertEqual(self.hata(["--hiz", "50", "a"]), 2)


class AltyaziGenisligiSinama(unittest.TestCase):
    def test_sayfa_ile_ayni(self):
        try:
            from sensei import tema
            f = tema.font(16, "Medium")
        except Exception as e:           # noqa: BLE001 (Pillow ya da yazı tipi yok)
            self.skipTest(f"yazı tipi yok: {e}")
        from sensei.sayfalar import yuz as sayfa
        self.assertEqual(int(sayfa.ALT_GEN // f.getlength("M")), sy.ALTYAZI_SUTUN)


if __name__ == "__main__":
    unittest.main()
