"""Uyarı perdesi (zil, duyuru), duyuru doğrulaması ve sessiz saat, sensei-duyur çıkış kodları, bekçi (sd_notify),
ekran servisinin zaman/duyuru/dondur komutları ve dokunuşla susturma (çerçeve arabelleksiz "çıplak" uygulama).

Çalıştırma: python3 -m unittest testler.test_uyari
"""

import json
import os
import socket
import sys
import tempfile
import time
import unittest
from collections import deque
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sensei import duyuru as dy  # noqa: E402
from sensei import goz as gz  # noqa: E402
from sensei import uyari as uy  # noqa: E402
from sensei import yuz as yz  # noqa: E402
from sensei.bekci import Bekci  # noqa: E402


class Saat:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t


def zil(sure=None, zaman_id=1):
    return uy.Uyari("zil", "zil", "Süre doldu: çay", "10 dk zamanlayıcı · dokunun, susar", sure_sn=sure,
                    ates_id=f"{zaman_id}@1", zaman_id=zaman_id)


def duyuru(siddet="bilgi", metin="srv1 disk %92", sure=None, kaynak="zabbix"):
    return uy.Uyari("duyuru", siddet, kaynak, metin, sure_sn=sure, kaynak=kaynak)


class Perde(unittest.TestCase):
    def setUp(self):
        self.s = Saat()
        self.y = uy.UyariYoneticisi(saat=self.s, kayit=lambda m: None)

    def test_zil_iki_dakika_sonra_kacti(self):
        self.assertEqual(self.y.ekle(zil()), "gosteriliyor")
        self.assertTrue(self.y.caliyor())
        self.s.t += 119
        self.assertEqual(self.y.adim(), [])
        self.s.t += 1
        biten = self.y.adim()
        self.assertEqual([(u.tur, n) for u, n in biten], [("zil", "zaman_asimi")])
        self.assertIsNone(self.y.etkin)

    def test_dokunus_kapatir(self):
        self.y.ekle(zil())
        u, neden = self.y.dokun()
        self.assertEqual((u.tur, neden), ("zil", "dokunus"))
        self.assertIsNone(self.y.dokun())

    def test_oncelik_ve_geri_itme(self):
        self.assertEqual(self.y.ekle(duyuru("bilgi")), "gosteriliyor")
        self.assertEqual(self.y.ekle(duyuru("uyari")), "gosteriliyor")       # bilgiyi sıraya iter
        self.assertEqual(self.y.ekle(duyuru("bilgi", "ikinci")), "sirada")
        self.assertEqual(self.y.ekle(zil()), "gosteriliyor")
        self.assertEqual(self.y.etkin.siddet, "zil")
        self.y.dokun()
        self.y.adim()
        self.assertEqual(self.y.etkin.siddet, "uyari")
        self.y.dokun()
        self.y.adim()
        self.assertEqual((self.y.etkin.siddet, self.y.etkin.metin), ("bilgi", "srv1 disk %92"))   # önce gelen

    def test_sureler(self):
        self.y.ekle(duyuru("bilgi"))
        self.s.t += uy.SURE_VARSAYILAN["bilgi"]
        self.assertEqual([n for _, n in self.y.adim()], ["sure"])
        self.y.ekle(duyuru("uyari", sure=5))
        self.s.t += 5
        self.assertEqual([n for _, n in self.y.adim()], ["sure"])
        self.y.ekle(duyuru("kritik"))
        self.s.t += 599
        self.assertEqual(self.y.adim(), [])
        self.s.t += 1
        self.assertEqual([n for _, n in self.y.adim()], ["zaman_asimi"])

    def test_konusma_surerken_duyuru_sirada_zil_beklemez(self):
        self.assertEqual(self.y.ekle(duyuru("uyari"), bos=False), "sirada")
        self.assertEqual(self.y.ekle(zil(), bos=False), "gosteriliyor")
        self.y.dokun()
        self.y.adim(bos=False)
        self.assertIsNone(self.y.etkin)
        self.y.adim(bos=True)
        self.assertEqual(self.y.etkin.siddet, "uyari")

    def test_kritik_en_cok_iki_dakika_bekler(self):
        self.assertEqual(self.y.ekle(duyuru("kritik"), bos=False), "sirada")
        self.s.t += uy.KRITIK_BEKLEME_SN - 1
        self.y.adim(bos=False)
        self.assertIsNone(self.y.etkin)
        self.s.t += 1
        self.y.adim(bos=False)
        self.assertEqual(self.y.etkin.siddet, "kritik")

    def test_tur_baslayinca_duyuru_siraya_doner_kritik_kalir(self):
        self.y.ekle(duyuru("bilgi"))
        self.y.adim(bos=False)
        self.assertIsNone(self.y.etkin)
        self.assertEqual(len(self.y.sira), 1)
        self.y.adim(bos=True)
        self.assertEqual(self.y.etkin.siddet, "bilgi")
        self.y.dokun()
        self.y.ekle(duyuru("kritik"))
        self.y.adim(bos=False)
        self.assertEqual(self.y.etkin.siddet, "kritik")

    def test_sustur_ve_iptal(self):
        self.y.ekle(zil(zaman_id=1))
        self.y.ekle(zil(zaman_id=2))
        self.y.ekle(duyuru("bilgi"))
        self.assertEqual(sorted(u.zaman_id for u, _ in self.y.sustur()), [1, 2])
        self.y.adim()
        self.assertEqual(self.y.etkin.tur, "duyuru")
        self.y.ekle(zil(zaman_id=5))
        self.assertEqual([(u.zaman_id, n) for u, n in self.y.zaman_iptal([5])], [(5, "iptal")])

    def test_sirada_bekleyen_zilin_suresi_dolar(self):
        self.y.ekle(zil(zaman_id=1))
        self.y.ekle(zil(zaman_id=2))
        self.s.t += 121
        biten = self.y.adim()
        self.assertEqual(sorted(u.zaman_id for u, _ in biten), [1, 2])

    def test_gorunum(self):
        self.y.ekle(zil())
        g = self.y.gorunum()
        self.assertEqual((g["durum"], g["renk"], g["altyazi"][0]), ("onay", gz.UYARI, "uyari"))
        self.assertEqual(g["altyazi"][1], ("Süre doldu: çay", "10 dk zamanlayıcı · dokunun, susar"))
        self.assertIn(g["duygu"], gz.IFADELER)
        self.assertTrue(yz.zarf_etkin(g["zarf"], g["bas"], self.s.t))
        self.assertLessEqual(len(g["zarf"]), yz.ZARF_EN_COK)
        self.s.t += uy.IFADE_DEGISIM_SN
        self.assertNotEqual(self.y.gorunum()["duygu"], g["duygu"])      # kaş yeniden görünsün
        self.y.dokun()
        uzun = "Yedekleme tamamlandı. " * 12
        self.y.ekle(duyuru("kritik", uzun.strip()))
        g = self.y.gorunum()
        self.assertEqual((g["durum"], g["renk"], g["etiket"]), ("hata", gz.KOTU, "KRİTİK · ZABBIX"))
        self.assertGreater(len(self.y.etkin.parcalar), 1)
        self.assertEqual(g["sag"], f"1/{len(self.y.etkin.parcalar)}")
        for satir in g["altyazi"][1]:
            self.assertLessEqual(len(satir), 44)
        self.s.t += uy.PARCA_SN
        self.assertEqual(self.y.gorunum()["sag"], f"2/{len(self.y.etkin.parcalar)}")
        # bütün parçalar birlikte metnin tamamı (kelime kaybı yok)
        self.assertEqual(" ".join(self.y.etkin.parcalar).split(), uzun.split())

    def test_sira_siniri(self):
        for i in range(uy.SIRA_EN_COK + 5):
            self.y.ekle(duyuru("bilgi", f"d{i}"), bos=False)
        self.assertEqual(len(self.y.sira), uy.SIRA_EN_COK)

    # ---------------------------------------------------------------- çözülme (0.5.1)
    def test_cozulme_gorunen_kritigi_kapatir_ve_cozuldu_gosterir(self):
        self.y.ekle(duyuru("kritik", "srv1: ping yanıtı yok"))
        kritik = self.y.etkin
        biten, g = self.y.coz(lambda u: u.metin == "srv1: ping yanıtı yok",
                              metin="Çözüldü: srv1: ping yanıtı yok", kaynak="zabbix")
        self.assertEqual(biten, [(kritik, "cozuldu")])
        self.assertIs(self.y.etkin, g)
        self.assertEqual((g.siddet, g.sure_sn), ("cozuldu", uy.COZULDU_SN))
        v = self.y.gorunum()
        self.assertEqual((v["durum"], v["duygu"], v["renk"], v["etiket"]), ("anliyor", "mutlu", gz.IYI, "ÇÖZÜLDÜ · ZABBIX"))
        self.assertEqual(v["altyazi"][1], ("Çözüldü: srv1: ping yanıtı yok",))
        self.s.t += uy.COZULDU_SAKIN_SN
        v = self.y.gorunum()
        self.assertEqual(v["duygu"], "notr")                                   # sakinleşen yüz
        self.assertEqual(v["renk"], uy.COZULDU_SAKIN_RENK)
        self.assertEqual(self.y.adim(), [])
        self.s.t += uy.COZULDU_SN - uy.COZULDU_SAKIN_SN
        self.assertEqual(self.y.adim(), [(g, "sure")])                         # birkaç saniye sonra normale döner
        self.assertIsNone(self.y.etkin)

    def test_eslesmeyen_cozulme_dokunmaz(self):
        self.y.ekle(duyuru("kritik", "srv1: ping yanıtı yok"))
        kritik = self.y.etkin
        self.assertEqual(self.y.coz(lambda u: False, metin="Çözüldü: x"), ([], None))
        self.assertIs(self.y.etkin, kritik)

    def test_cozulme_siradakini_kaldirir_goreneni_birakir(self):
        self.y.ekle(duyuru("kritik", "A"))
        a = self.y.etkin
        self.assertEqual(self.y.ekle(duyuru("kritik", "B")), "sirada")
        biten, g = self.y.coz(lambda u: u.metin == "B", metin="Çözüldü: B")
        self.assertEqual([(u.metin, n) for u, n in biten], [("B", "cozuldu")])
        self.assertIsNone(g)                                                   # görünen kapanmadı: görünüm yok
        self.assertIs(self.y.etkin, a)
        self.assertEqual(self.y.sira, [])

    def test_cozuldu_gorunumu_siraya_donmez(self):
        self.y.ekle(duyuru("kritik", "A"))
        _, g = self.y.coz(lambda u: True, metin="Çözüldü: A")
        self.assertEqual(self.y.adim(bos=False), [(g, "sure")])                # tur başladı: biter, sıraya girmez
        self.assertEqual((self.y.etkin, self.y.sira), (None, []))
        self.y.ekle(duyuru("kritik", "A"))
        _, g = self.y.coz(lambda u: True, metin="Çözüldü: A")
        self.assertEqual(self.y.ekle(zil()), "gosteriliyor")                   # daha önemli perde: görünüm düşer
        self.assertEqual(self.y.sira, [])
        self.assertEqual(self.y.coz(lambda u: True, metin="x"), ([], None))   # zil ve görünüm çözülmez

    def test_cozulme_yuz_mesgulken_gorunum_yok(self):
        self.y.ekle(duyuru("kritik", "A"))
        biten, g = self.y.coz(lambda u: True, metin="Çözüldü: A", bos=False)
        self.assertEqual(len(biten), 1)
        self.assertIsNone(g)
        self.assertIsNone(self.y.etkin)


class Dogrulama(unittest.TestCase):
    def test_gecerli(self):
        d = dy.dogrula("  srv1   disk %92 ", "uyari", 15, "zabbix")
        self.assertEqual(d, {"metin": "srv1 disk %92", "siddet": "uyari", "sure": 15.0, "kaynak": "zabbix"})
        self.assertIsNone(dy.dogrula("x", "kritik", 30)["sure"])          # kritik dokunulana kadar

    def test_kati_red(self):
        kotu = [("a\nb", "bilgi"), ("a\tb", "bilgi"), ("a\x00b", "bilgi"), ("a‮b", "bilgi"),
                ("a​b", "bilgi"), ("", "bilgi"), ("   ", "bilgi"), ("x" * 401, "bilgi"), (5, "bilgi"),
                ("x", "felaket"), ("x", "")]
        for metin, siddet in kotu:
            with self.subTest(metin=repr(metin)[:20], siddet=siddet):
                with self.assertRaises(ValueError):
                    dy.dogrula(metin, siddet)
        for sure in (2, 601, float("nan"), True, "10"):
            with self.subTest(sure=sure):
                with self.assertRaises(ValueError):
                    dy.dogrula("x", "bilgi", sure)
        for kaynak in ("Zabbix", "z" * 25, "-z", "a b", "ç", 5):
            with self.subTest(kaynak=kaynak):
                with self.assertRaises(ValueError):
                    dy.dogrula("x", "bilgi", None, kaynak)
        self.assertEqual(len(dy.dogrula("ş" * 400, "bilgi")["metin"]), 400)

    def test_anahtar_ve_cozuldu(self):
        d = dy.dogrula("Çözüldü: srv1", "bilgi", None, "zabbix", "zabbix:4711", True)
        self.assertEqual((d["anahtar"], d["cozuldu"]), ("zabbix:4711", True))
        self.assertNotIn("anahtar", dy.dogrula("x", "bilgi"))                 # verilmezse alan yok (eski biçim)
        self.assertNotIn("cozuldu", dy.dogrula("x", "bilgi"))
        for anahtar in ("a b", "-x", "x" * 65, "ç", 5, "a\nb"):
            with self.subTest(anahtar=anahtar):
                with self.assertRaises(ValueError):
                    dy.dogrula("x", "bilgi", None, "", anahtar)
        for cozuldu in ("evet", 1, None):
            with self.subTest(cozuldu=cozuldu):
                with self.assertRaises(ValueError):
                    dy.dogrula("x", "bilgi", None, "", "", cozuldu)
        self.assertTrue(dy.cozulme_mi(dy.dogrula("Çözüldü: srv1", "bilgi")))
        self.assertTrue(dy.cozulme_mi(dy.dogrula("srv1 düzeldi", "bilgi", cozuldu=True)))
        self.assertFalse(dy.cozulme_mi(dy.dogrula("Çözüldü olarak işaretleyin", "bilgi")))
        self.assertEqual(dy.cozulme_gorunumu("srv1"), "Çözüldü: srv1")
        self.assertEqual(dy.cozulme_gorunumu("Çözüldü: srv1"), "Çözüldü: srv1")

    def test_cozer_mi(self):
        def c(metin, kaynak="zabbix", anahtar="", cozuldu=False):
            return dy.dogrula(metin, "bilgi", None, kaynak, anahtar, cozuldu)
        a = "anahtar-1: Gi1/0/1 arayüzünde bağlantı koptu"
        self.assertTrue(dy.cozer_mi(c("Çözüldü: " + a), a, "zabbix"))
        self.assertFalse(dy.cozer_mi(c("Çözüldü: " + a), a, "n8n"))               # başka kaynak
        self.assertFalse(dy.cozer_mi(c("Çözüldü: " + a, kaynak=""), a, "zabbix"))
        self.assertFalse(dy.cozer_mi(c("Çözüldü: " + a + "x"), a, "zabbix"))      # başka metin
        self.assertFalse(dy.cozer_mi(c("Çözüldü: anahtar-1"), a, "zabbix"))      # önek eşleşmesi yok
        self.assertTrue(dy.cozer_mi(c(a, cozuldu=True), a, "zabbix"))             # önekli değil ama işaretli
        # anahtar iki tarafta da varsa yalnız o karşılaştırılır
        self.assertTrue(dy.cozer_mi(c("srv1 düzeldi", anahtar="zabbix:1", cozuldu=True), a, "zabbix", "zabbix:1"))
        self.assertFalse(dy.cozer_mi(c("Çözüldü: " + a, anahtar="zabbix:2"), a, "zabbix", "zabbix:1"))
        self.assertTrue(dy.cozer_mi(c("Çözüldü: " + a, anahtar="zabbix:2"), a, "zabbix", ""))   # tek tarafta: metin
        self.assertTrue(dy.cozer_mi(c("Çözüldü: " + a), a, "zabbix", "zabbix:1"))
        # köprü önek ekleyince 400'ü aşan metni "…" ile keser (alarm_duyur._kirp): başı eşleşir
        uzun = ("srv1: " + "çok uzun bir sorun adı " * 30)[:395].rstrip()
        kesik = ("Çözüldü: " + uzun)[:399].rstrip() + "…"
        self.assertTrue(dy.cozer_mi(c(kesik), uzun, "zabbix"))
        self.assertFalse(dy.cozer_mi(c(kesik), "srv2: " + uzun[6:], "zabbix"))
        self.assertFalse(dy.cozer_mi(c("Çözüldü: srv1: kısa…"), "srv1: kısa ama başka", "zabbix"))   # kısa: kesik değil

    def test_sessiz_saat(self):
        for saat, beklenen in ((22, False), (23, True), (0, True), (7, True), (8, False), (12, False)):
            self.assertEqual(dy.sessiz_saat_mi(saat, [23, 8]), beklenen, saat)
        self.assertTrue(dy.sessiz_saat_mi(3, [1, 5]))
        self.assertFalse(dy.sessiz_saat_mi(5, [1, 5]))
        for kapali in ([], None, [3, 3], "x", [1]):
            self.assertFalse(dy.sessiz_saat_mi(23, kapali))

    def cagir(self, argv, cevap):
        cikti = []
        with mock.patch("sensei.denetim.gonder", side_effect=cevap if callable(cevap) else (lambda s: cevap)), \
                mock.patch("builtins.print", side_effect=lambda *a, **k: cikti.append(" ".join(map(str, a)))):
            with self.assertRaises(SystemExit) as c:
                dy.main(argv)
        return c.exception.code, cikti

    def test_cikis_kodlari(self):
        gelen = []

        def ekran(satir):
            gelen.append(satir)
            return json.dumps({"tamam": True, "durum": "gosteriliyor", "kimlik": 4})
        kod, cikti = self.cagir(["srv1 erişilemiyor", "--siddet", "kritik", "--kaynak", "zabbix", "--json"], ekran)
        self.assertEqual(kod, 0)
        self.assertEqual(json.loads(cikti[0]), {"tamam": True, "durum": "gosteriliyor", "kimlik": 4,
                                                "siddet": "kritik", "kod": 0})
        komut, govde = gelen[0].split(" ", 1)
        self.assertEqual(komut, "duyuru")
        self.assertEqual(json.loads(govde)["kaynak"], "zabbix")
        self.assertEqual(self.cagir(["a\nb"], ekran)[0], 2)
        self.assertEqual(self.cagir(["x", "--sure", "1"], ekran)[0], 2)
        self.assertEqual(self.cagir(["x"], json.dumps({"hata": "?", "kod": "dogrulama"}))[0], 2)
        self.assertEqual(self.cagir(["x"], json.dumps({"hata": "iç"}))[0], 1)

        def yok(_):
            raise ConnectionRefusedError()
        self.assertEqual(self.cagir(["x"], yok)[0], 3)
        self.assertEqual(len(gelen), 1)                                     # geçersizler ekrana hiç gitmedi

    def test_cikis_kodlari_cozulme(self):
        gelen = []

        def ekran(satir):
            gelen.append(json.loads(satir.split(" ", 1)[1]))
            return json.dumps({"tamam": True, "durum": "cozuldu", "kimlik": 9, "kapatilan": [4]})
        kod, cikti = self.cagir(["Çözüldü: srv1: ping yanıtı yok", "--siddet", "bilgi", "--kaynak", "zabbix",
                                 "--anahtar", "zabbix:4711", "--cozuldu", "--json"], ekran)
        self.assertEqual(kod, 0)
        self.assertEqual(json.loads(cikti[0]), {"tamam": True, "durum": "cozuldu", "kimlik": 9, "siddet": "bilgi",
                                                "kapatilan": [4], "kod": 0})
        self.assertEqual((gelen[0]["anahtar"], gelen[0]["cozuldu"]), ("zabbix:4711", True))
        kod, cikti = self.cagir(["Çözüldü: srv1", "--kaynak", "zabbix"], ekran)
        self.assertEqual(kod, 0)
        self.assertIn("çözüldü", cikti[0])
        self.assertIn("#4", cikti[0])
        self.assertNotIn("anahtar", gelen[1])                               # verilmeyen alan gitmez (eski ekran)
        self.assertEqual(self.cagir(["x", "--anahtar", "a b"], ekran)[0], 2)
        self.assertEqual(len(gelen), 2)


class KipKomutu(unittest.TestCase):
    def test_dogrulama_ve_sure(self):
        from sensei import kip
        self.assertEqual(kip.dogrula("sessiz", 30), {"islem": "sessiz", "sure_dk": 30.0})
        self.assertEqual(kip.sure_dk_coz("90"), 90.0)
        self.assertEqual(kip.sure_dk_coz("1 saat 30 dk"), 90.0)
        for a in (("x", None), ("sessiz", 0.5), ("normal", 5), ("sessiz", True)):
            with self.assertRaises(ValueError):
                kip.dogrula(*a)
        self.assertEqual(kip.durum_sozlugu(None), {"sessiz": False, "bitis": None, "kalan_sn": None})
        d = kip.durum_sozlugu({"bas": 0, "bitis": 160, "kaynak": "komut"}, simdi=100)
        self.assertEqual((d["sessiz"], d["kalan_sn"]), (True, 60))

    def test_cikis_kodlari(self):
        from sensei import kip
        cikti = []

        def calistir(argv, cevap):
            with mock.patch("sensei.denetim.gonder", side_effect=cevap if callable(cevap) else (lambda s: cevap)), \
                    mock.patch("builtins.print", side_effect=lambda *a, **k: cikti.append(" ".join(map(str, a)))):
                with self.assertRaises(SystemExit) as c:
                    kip.main(argv)
            return c.exception.code
        self.assertEqual(calistir(["sessiz", "--sure", "30", "--json"],
                                  json.dumps({"tamam": True, "sessiz": True, "bitis": 1, "kalan_sn": 1800})), 0)
        self.assertEqual(json.loads(cikti[-1])["sessiz"], True)
        self.assertEqual(calistir(["sessiz", "--sure", "0"], ""), 2)
        self.assertEqual(calistir(["normal", "--sure", "5"], ""), 2)

        def yok(_):
            raise FileNotFoundError()
        self.assertEqual(calistir(["durum", "--json"], yok), 3)


class BekciSinama(unittest.TestCase):
    @unittest.skipUnless(hasattr(socket, "AF_UNIX"), "AF_UNIX gerekir")
    def test_sd_notify(self):
        with tempfile.TemporaryDirectory() as d:
            yol = os.path.join(d, "notify")
            s = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
            s.bind(yol)
            s.settimeout(1)
            saat = Saat()
            b = Bekci({"NOTIFY_SOCKET": yol, "WATCHDOG_USEC": "30000000", "WATCHDOG_PID": str(os.getpid())},
                      saat=saat)
            self.assertEqual(b.aralik, 10.0)
            self.assertTrue(b.hazir("deneme"))
            self.assertEqual(s.recv(100), b"READY=1\nSTATUS=deneme")
            self.assertTrue(b.nabiz())
            self.assertEqual(s.recv(100), b"WATCHDOG=1")
            self.assertFalse(b.nabiz())                    # aralık dolmadı
            saat.t += 10
            self.assertTrue(b.nabiz())
            self.assertEqual(b.ozet()["nabiz"], 2)
            s.close()

    def test_ortam_yoksa_sessiz(self):
        b = Bekci({})
        self.assertFalse(b.etkin)
        self.assertFalse(b.hazir())
        self.assertFalse(b.nabiz())
        self.assertIsNone(Bekci({"NOTIFY_SOCKET": "/x", "WATCHDOG_USEC": "5000000", "WATCHDOG_PID": "1"}).aralik)


# ------------------------------------------------------------------ ekran servisinin komutları (çıplak uygulama)

def ciplak_uygulama(klasor, saat=None):
    """Çerçeve arabelleği ve iş parçacıkları olmadan Uygulama: yalnız zaman/uyarı/duyuru/yüz mantığı."""
    from sensei import uygulama as ug
    from sensei.zaman.depo import Depo
    from sensei.zaman.yonetici import ZamanYoneticisi
    u = object.__new__(ug.Uygulama)
    u.ayar = {"duyuru_sessiz_saat": [23, 8]}
    u.yuz = yz.YuzDurumu()
    u.olaylar = deque(maxlen=20)
    u.uyarilar = uy.UyariYoneticisi(kayit=lambda m: None)
    u.duyurular = deque(maxlen=20)
    u.zaman_hata = None
    s = saat or time.time
    u.zaman = ZamanYoneticisi(Depo(os.path.join(klasor, "z.db"), saat=s), saat=s, esitlendi=lambda: True,
                              kayit=lambda m: None, tzset=lambda: None)
    u.zil = None

    class Sayfa:
        def __init__(self, ad):
            self.ad = ad
    u.sayfalar = [Sayfa("yuz"), Sayfa("bekleme"), Sayfa("sistem"), Sayfa("maestro"), Sayfa("ayar")]
    u.yuz_no, u.ana_no, u.no = 0, 0, 1
    u.kip = "normal"
    u.son_etkinlik = time.monotonic() - 100
    u.yon = yz.Yonlendirici(0, 1, time.monotonic())
    u.acil = False
    u._son_uyari = None
    u._son_zaman_hatasi = 0.0
    u.dondur_sn = 0.0
    u.bekci = Bekci({})
    u.ses_durumu = None
    u.sessiz = None
    u.kip_yolu = os.path.join(klasor, "kip.json")
    return u


@unittest.skipUnless(sys.platform.startswith("linux"), "SENSEI (Linux) gerekir")
class EkranKomutlari(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        self.u = ciplak_uygulama(self.d.name)

    def tearDown(self):
        self.u.zaman.depo.kapat()
        self.d.cleanup()

    def komut(self, metin):
        if metin.split()[0] in ("zaman", "duyuru", "ses-durum", "kip"):
            govde = metin.split(None, 1)[1] if " " in metin else ""
            f = {"zaman": self.u.zaman_komutu, "duyuru": self.u.duyuru_komutu,
                 "ses-durum": self.u.ses_durum_komutu, "kip": self.u.kip_komutu}.get(metin.split()[0])
            if f:
                return json.loads(f(govde))
        raise AssertionError(metin)

    def test_zaman_kur_liste_iptal(self):
        c = self.komut('zaman {"islem":"kur","sure_sn":600,"etiket":"çay","olusturan":"maestro"}')
        self.assertTrue(c["tamam"])
        self.assertEqual((c["kayit"]["etiket"], c["kayit"]["olusturan"]), ("çay", "maestro"))
        c = self.komut('zaman {"islem":"kur","sure":"yarım saat"}')
        self.assertEqual(c["kayit"]["sure_sn"], 1800)
        c = self.komut('zaman {"islem":"alarm","saat":"07:00","tekrar":"hafta_ici"}')
        self.assertEqual((c["kayit"]["saat"], c["kayit"]["tekrar"]), ("07:00", "hafta_ici"))
        liste = self.komut('zaman {"islem":"liste"}')["liste"]
        self.assertEqual([k["etiket"] for k in liste if k.get("sure_sn")], ["çay", ""])   # 07:00 alarmı saate göre öne geçebilir
        self.assertEqual(self.u.geri_sayim()[0][0], "çay")
        c = self.komut('zaman {"islem":"iptal","kimlik":1}')
        self.assertEqual(c["iptal"], [1])
        self.assertEqual(self.komut('zaman {"islem":"iptal","kimlik":1}')["kod"], "yok")
        self.assertEqual(len(self.komut('zaman {"islem":"iptal","hepsi":true}')["iptal"]), 2)
        for kotu in ('zaman {"islem":"kur","sure_sn":0}', 'zaman {"islem":"kur","sure_sn":"10"}',
                     'zaman {"islem":"alarm","saat":25}', 'zaman {"islem":"x"}', 'zaman [1]', 'zaman {',
                     'zaman {"islem":"iptal","kimlik":true}', 'zaman {"islem":"kur","sure_sn":60,"etiket":"a\\nb"}'):
            with self.subTest(kotu=kotu):
                self.assertEqual(self.komut(kotu)["kod"], "dogrulama")
        self.assertEqual(self.komut('zaman {"islem":"sustur"}')["kod"], "yok")

    def test_zil_yuze_gecer_dokunusla_susar(self):
        self.u.zaman.kur_zamanlayici(1, "çay")
        time.sleep(1.05)
        self.u.zaman_adim()
        self.assertTrue(self.u.uyarilar.caliyor())
        self.assertEqual(self.u.no, self.u.yuz_no)                          # saat sayfasından yüze geçti
        self.assertEqual(self.u.yon.karar(self.u.no, self.u.yuz, time.monotonic(), etkin=True)[0], 0)
        ates = self.u.uyarilar.etkin.ates_id
        self.assertTrue(self.u.uyari_dokun())
        self.assertFalse(self.u.uyarilar.caliyor())
        self.assertEqual(self.u.zaman.depo.ates_al(ates)["sonuc"], "sustu")
        self.assertFalse(self.u.uyari_dokun())                              # perde yokken dokunuş olağan

    def test_elle_gezinmede_yuze_zorla_gecmez(self):
        self.u.son_etkinlik = time.monotonic()
        self.u.duyuru_ekle(dy.dogrula("x", "kritik"))
        self.assertEqual(self.u.no, 1)

    def test_iptal_calani_susturur(self):
        k = self.u.zaman.kur_zamanlayici(1, "çay")
        time.sleep(1.05)
        self.u.zaman_adim()
        c = self.komut(f'zaman {{"islem":"iptal","kimlik":{k.id}}}')
        self.assertEqual(c["iptal"], [k.id])
        self.assertFalse(self.u.uyarilar.caliyor())

    def test_duyuru_sessiz_saat_ve_kritik(self):
        lt = time.localtime()
        self.u.ayar["duyuru_sessiz_saat"] = [lt.tm_hour, (lt.tm_hour + 2) % 24]     # şu an sessiz saat
        c = self.komut('duyuru {"metin":"yedek bitti","siddet":"bilgi","kaynak":"n8n"}')
        self.assertEqual(c["durum"], "sessiz_saat")
        self.assertIsNone(self.u.uyarilar.etkin)
        c = self.komut('duyuru {"metin":"srv1 erişilemiyor","siddet":"kritik","kaynak":"zabbix"}')
        self.assertEqual(c["durum"], "gosteriliyor")
        self.assertEqual(self.u.uyarilar.etkin.siddet, "kritik")
        self.assertEqual([d["durum"] for d in self.u.duyurular], ["sessiz_saat", "gosteriliyor"])
        self.u.ayar["duyuru_sessiz_saat"] = []
        self.u.yuz.uygula({"durum": "konusuyor"}, time.monotonic())                 # konuşma sürüyor
        c = self.komut('duyuru {"metin":"disk %92","siddet":"uyari"}')
        self.assertEqual(c["durum"], "sirada")
        self.assertEqual(self.komut('duyuru {"metin":"a\\nb","siddet":"uyari"}')["kod"], "dogrulama")
        self.assertEqual(self.komut('duyuru {"metin":"x","siddet":"felaket"}')["kod"], "dogrulama")

    def test_sessiz_kip(self):
        self.u.ayar["duyuru_sessiz_saat"] = []
        c = self.komut('kip {"islem":"sessiz","sure_dk":30}')
        self.assertTrue(c["sessiz"])
        self.assertAlmostEqual(c["kalan_sn"], 1800, delta=2)
        with open(self.u.kip_yolu) as f:
            self.assertTrue(json.load(f)["sessiz"])                  # servis yeniden başlarsa sürer
        self.assertEqual(self.komut('duyuru {"metin":"yedek bitti","siddet":"bilgi"}')["durum"], "sessiz_kip")
        self.assertEqual(self.komut('duyuru {"metin":"disk %92","siddet":"uyari"}')["durum"], "sessiz_kip")
        self.assertEqual(self.komut('duyuru {"metin":"srv1 yok","siddet":"kritik"}')["durum"], "gosteriliyor")
        self.u.uyarilar.dokun()
        self.u.zaman.kur_zamanlayici(1, "çay")
        time.sleep(1.05)
        self.u.zaman_adim()
        self.assertTrue(self.u.uyarilar.caliyor())                     # zil sessiz kipte de çalar
        self.u.uyari_dokun()
        # yeni süreç (bekçi yeniden başlattı): sessiz kip dosyadan sürer
        u2 = ciplak_uygulama(self.d.name)
        with mock.patch("sensei.kip.kip_yolu", return_value=self.u.kip_yolu):
            u2.sessiz_yukle()
        self.assertIsNotNone(u2.sessiz)
        u2.zaman.depo.kapat()
        self.assertTrue(self.komut('kip {"islem":"durum"}')["sessiz"])
        self.u.sessiz["bitis"] = time.time() - 1                        # süre doldu
        self.u.zaman_adim()
        self.assertIsNone(self.u.sessiz)
        self.assertFalse(os.path.exists(self.u.kip_yolu))
        self.komut('kip {"islem":"sessiz"}')
        self.assertIsNone(self.komut('kip {"islem":"durum"}')["bitis"])     # süresiz
        self.assertFalse(self.komut('kip {"islem":"normal"}')["sessiz"])
        for kotu in ('kip {"islem":"uyku"}', 'kip {"islem":"sessiz","sure_dk":0}',
                     'kip {"islem":"sessiz","sure_dk":2000}', 'kip {"islem":"normal","sure_dk":5}',
                     'kip {"islem":"sessiz","sure_dk":"5"}', 'kip [1]'):
            with self.subTest(kotu=kotu):
                self.assertEqual(self.komut(kotu)["kod"], "dogrulama")

    def duyur(self, metin, siddet="bilgi", kaynak="zabbix", **ek):
        return self.komut("duyuru " + json.dumps(dict(metin=metin, siddet=siddet, kaynak=kaynak, **ek)))

    def test_cozuldu_kritik_perdeyi_kapatir_gece_de(self):
        """Kritik duyurudan 47 sn sonra "Çözüldü" bilgisi gece sessiz saatinde gelir: perde 10 dk kalmaz; eşleşen perde kapanır, birkaç saniye çözüldü görünümü, sonra normal."""
        s = Saat()
        self.u.uyarilar.saat = s
        lt = time.localtime()
        self.u.ayar["duyuru_sessiz_saat"] = [lt.tm_hour, (lt.tm_hour + 2) % 24]     # şu an gece sessiz saati
        k = self.duyur("anahtar-1: Gi1/0/1 arayüzünde bağlantı koptu", "kritik")
        self.assertEqual(k["durum"], "gosteriliyor")
        s.t += 47
        c = self.duyur("Çözüldü: anahtar-1: Gi1/0/1 arayüzünde bağlantı koptu")
        self.assertEqual((c["durum"], c["kapatilan"]), ("cozuldu", [k["kimlik"]]))
        self.assertEqual(self.u.uyarilar.etkin.siddet, "cozuldu")
        self.assertEqual(c["kimlik"], self.u.uyarilar.etkin.kimlik)
        self.assertEqual([d["durum"] for d in self.u.duyurular], ["cozuldu", "cozuldu"])
        s.t += uy.COZULDU_SN
        self.u.zaman_adim()
        self.assertIsNone(self.u.uyarilar.etkin)                                    # normale döndü
        self.assertEqual([d["durum"] for d in self.u.duyurular], ["cozuldu", "cozuldu"])
        # perde artık yok: aynı çözülme yeniden gelirse olağan duyuru (gece: yalnız listeye)
        self.assertEqual(self.duyur("Çözüldü: anahtar-1: Gi1/0/1 arayüzünde bağlantı koptu")["durum"],
                         "sessiz_saat")

    def test_eslesmeyen_cozulme_perdeyi_kapatmaz(self):
        self.u.ayar["duyuru_sessiz_saat"] = []
        k = self.duyur("srv1: ping yanıtı yok", "kritik")
        for metin, kaynak in (("Çözüldü: srv2: ping yanıtı yok", "zabbix"), ("Çözüldü: srv1: ping yanıtı yok", "n8n"),
                              ("Çözüldü: srv1", "zabbix")):
            with self.subTest(metin=metin, kaynak=kaynak):
                c = self.duyur(metin, kaynak=kaynak)
                self.assertEqual(c["durum"], "sirada")                              # olağan bilgi duyurusu
                self.assertNotIn("kapatilan", c)
                self.assertEqual(self.u.uyarilar.etkin.kimlik, k["kimlik"])        # kritik yerinde

    def test_anahtarla_cozulme(self):
        self.u.ayar["duyuru_sessiz_saat"] = []
        k = self.duyur("srv1: ping yanıtı yok", "kritik", anahtar="zabbix:4711")
        c = self.duyur("Çözüldü: srv1: ping yanıtı yok", anahtar="zabbix:4712")    # başka olay: metin aynı olsa da
        self.assertEqual(c["durum"], "sirada")
        self.assertEqual(self.u.uyarilar.etkin.kimlik, k["kimlik"])
        c = self.duyur("srv1 yeniden yanıt veriyor", anahtar="zabbix:4711", cozuldu=True)
        self.assertEqual((c["durum"], c["kapatilan"]), ("cozuldu", [k["kimlik"]]))
        self.assertEqual(self.u.uyarilar.etkin.metin, "Çözüldü: srv1 yeniden yanıt veriyor")
        self.assertEqual(self.komut('duyuru {"metin":"x","siddet":"bilgi","anahtar":"a b"}')["kod"], "dogrulama")
        self.assertEqual(self.komut('duyuru {"metin":"x","siddet":"bilgi","cozuldu":"evet"}')["kod"], "dogrulama")

    def test_dokunusla_kapanmis_perdenin_cozulmesi_olagan(self):
        lt = time.localtime()
        self.u.ayar["duyuru_sessiz_saat"] = [lt.tm_hour, (lt.tm_hour + 2) % 24]
        self.duyur("srv1: ping yanıtı yok", "kritik")
        self.assertTrue(self.u.uyari_dokun())
        c = self.duyur("Çözüldü: srv1: ping yanıtı yok")
        self.assertEqual(c["durum"], "sessiz_saat")
        self.assertIsNone(self.u.uyarilar.etkin)

    def test_ses_durum(self):
        self.assertTrue(self.komut('ses-durum {"uyandirma":{"sayac":{"yanlis":2}}}')["tamam"])
        self.assertEqual(self.u.ses_durumu["uyandirma"]["sayac"]["yanlis"], 2)
        self.assertIn("hata", self.komut('ses-durum [1]'))
        self.assertIn("hata", self.komut("ses-durum " + json.dumps({"x": "a" * 3000})))


if __name__ == "__main__":
    unittest.main()
