# -*- coding: utf-8 -*-
"""ayar.py sınamaları: katman önceliği, sınıflar, kopya, türler, küme ve süreç başlatma, Ortak istemcisi, şemanın kendisi.
Ağ yok (Ortak yerine bu cihazda sahte sunucu), gerçek /etc/maestro ve ev dizini okunmaz.

Çalıştırma:  python -m pytest test_ayar.py   (sunucu/pi/lib içinde)
"""
import builtins
import contextlib
import http.server
import importlib.machinery
import importlib.util
import io
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

BURA = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BURA)
import ayar  # noqa: E402

KOMUT_YOLU = os.path.join(BURA, "..", "bin", "maestro-ayar")
POSIX = os.name == "posix"


def yalit(t):
    """t sınaması boyunca ayar katmanı boş, geçici bir kuruluma bakar (gerçek ops.env, kopya ve ortam okunmaz) → klasör."""
    tmp = tempfile.TemporaryDirectory(prefix="ayar-sina-")
    t.addCleanup(tmp.cleanup)
    k = tmp.name
    ortam = {a: v for a, v in os.environ.items() if not a.startswith(("MAESTRO_", "SLACK_", "ORTAK_", "ELEVENLABS_"))}
    for y in (mock.patch.object(ayar, "OPS", os.path.join(k, "ops.env")), mock.patch.object(ayar, "KOPYA", os.path.join(k, "ev", "maestro", "ayar.json")),
              mock.patch.object(ayar, "_D", None), mock.patch.object(ayar, "_S", None), mock.patch.dict(os.environ, ortam, clear=True)):
        y.start()
        t.addCleanup(y.stop)
    return k


def ayarla(**degerler):
    """yalit'tan sonra: ops.env'i baştan yazar ve haritayı yeniler (öbür sınama dosyaları da kullanır)."""
    with open(ayar.OPS, "w", encoding="utf-8", newline="\n") as f:
        f.write("".join("%s=%s\n" % x for x in degerler.items()))
    ayar._D = None


class Temel(unittest.TestCase):
    """Her sınama kendi ops.env, kopya ve ortamıyla koşar."""

    def setUp(self):
        self.tmp = yalit(self)

    def ops(self, metin):
        with open(ayar.OPS, "w", encoding="utf-8", newline="\n") as f:
            f.write(metin)

    def kopya(self, ayarlar, surum=1, ham=None):
        os.makedirs(os.path.dirname(ayar.KOPYA), exist_ok=True)
        with open(ayar.KOPYA, "w", encoding="utf-8") as f:
            f.write(json.dumps({"bicim": 1, "surum": surum, "cekildi": "2026-12-24T09:00:00Z", "ayarlar": ayarlar}) if ham is None else ham)

    def yeniden(self):
        ayar._D = None

    def cagir(self, *arg, islev=None):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            kod = (islev or ayar.ana)(list(arg))
        return kod, out.getvalue(), err.getvalue()


# ---------------------------------------------------------------- katmanlar ve sınıflar
class Oncelik(Temel):
    def test_olagan_ve_korumali_dort_katman(self):
        for ad, varsayilan in (("MAESTRO_HITAP", "Efendim"), ("MAESTRO_S3_BUCKET", "")):
            with self.subTest(ad=ad):
                self.ops(""), self.kopya({}), os.environ.pop(ad, None), self.yeniden()
                self.assertEqual((ayar.al(ad), ayar.kaynak(ad)), (varsayilan, "varsayilan"))
                self.assertNotIn(ad, ayar.harita())
                os.environ[ad] = "ortamdan"
                self.yeniden()
                self.assertEqual((ayar.al(ad), ayar.kaynak(ad)), ("ortamdan", "ortam"))
                self.ops(ad + "=opstan\n")
                self.yeniden()
                self.assertEqual((ayar.al(ad), ayar.kaynak(ad)), ("opstan", "ops"))
                self.kopya({ad: "konsoldan"})
                self.yeniden()
                self.assertEqual((ayar.al(ad), ayar.kaynak(ad)), ("konsoldan", "konsol"))
                self.assertEqual(ayar.durum()["hata"], [])

    def test_cihaz_kopyadan_ve_ops_varken_ortamdan_okunmaz(self):
        ad = "MAESTRO_IZIN"
        os.environ[ad] = "bypassPermissions"
        self.kopya({ad: "bypassPermissions", "MAESTRO_HITAP": "Kaptan"})
        self.ops("# boş dosya da dosyadır\n")
        self.assertEqual((ayar.al(ad), ayar.kaynak(ad)), ("default", "varsayilan"))
        self.assertNotIn(ad, ayar.harita())
        self.assertEqual(ayar.al("MAESTRO_HITAP"), "Kaptan")
        self.assertEqual(ayar.durum()["hata"], [ad])
        self.ops(ad + "=plan\n")
        self.yeniden()
        self.assertEqual((ayar.al(ad), ayar.kaynak(ad)), ("plan", "ops"))

    def test_cihaz_ortamdan_yalniz_ops_dosyasi_hic_yoksa(self):
        os.environ["MAESTRO_IZIN"] = "plan"
        self.assertEqual((ayar.al("MAESTRO_IZIN"), ayar.kaynak("MAESTRO_IZIN")), ("plan", "ortam"))

    def test_okunamayan_ops_var_sayilir(self):
        os.environ["MAESTRO_IZIN"] = "bypassPermissions"
        os.mkdir(ayar.OPS)                               # açılamayan ama var olan yol
        self.assertEqual(ayar.al("MAESTRO_IZIN"), "default")

    def test_gizli_kopyadan_okunmaz_ve_yazilmaz(self):
        self.kopya({"ELEVENLABS_API_KEY": "kopyadaki", "MAESTRO_TV_GRAFANA_TOKEN": "kopyadaki"})
        self.assertEqual(ayar.al("ELEVENLABS_API_KEY"), "")
        self.ops("ELEVENLABS_API_KEY=opstaki-deger\n")
        self.yeniden()
        self.assertEqual(ayar.harita()["ELEVENLABS_API_KEY"], "opstaki-deger")
        for arg in (("al", "ELEVENLABS_API_KEY"), ("al", "--json", "MAESTRO_HITAP", "ELEVENLABS_API_KEY"), ("dogrula",)):
            kod, out, err = self.cagir(*arg)
            self.assertNotIn("opstaki-deger", out + err)
        self.assertEqual(self.cagir("al", "ELEVENLABS_API_KEY")[0], 3)

    def test_semada_olmayan(self):
        os.environ["MAESTRO_ORNEK_YOK"] = "x"
        self.ops("MAESTRO_ORNEK_BASKA=y\n")
        self.kopya({"MAESTRO_ORNEK_KOPYA": "z"})
        self.assertNotIn("MAESTRO_ORNEK_YOK", ayar.harita())
        self.assertNotIn("MAESTRO_ORNEK_KOPYA", ayar.harita())
        self.assertEqual(ayar.al("MAESTRO_ORNEK_BASKA"), "y")
        self.assertEqual(ayar.al("MAESTRO_ORNEK_YOK", "varsayılan"), "varsayılan")
        self.assertIsNone(ayar.al("MAESTRO_ORNEK_YOK"))

    def test_varsayilan_kurali(self):
        self.assertEqual(ayar.al("MAESTRO_SES"), "")
        self.assertEqual(ayar.al("MAESTRO_KANARYA_OLAY_SN", "300"), "300")       # şemadaki boş: çağıranınki
        self.assertEqual(ayar.al("MAESTRO_BIRLESTIRME", "0"), "1")               # şemadaki dolu: şemanınki
        self.ops("MAESTRO_KANARYA_OLAY_SN=\n")
        self.yeniden()
        self.assertEqual(ayar.al("MAESTRO_KANARYA_OLAY_SN", "300"), "")          # bilerek boş bırakılan atanmıştır

    def test_acil_kapatma(self):
        self.kopya({"MAESTRO_HITAP": "Kaptan"}, surum=9)
        for deger in ("0", "hayır", '"kapali"'):
            self.ops("MAESTRO_AYAR_DB=%s\nMAESTRO_HITAP=Usta\n" % deger)
            self.yeniden()
            self.assertEqual((ayar.al("MAESTRO_HITAP"), ayar.durum()["db"], ayar.durum()["surum"]), ("Usta", False, 0))
        self.kopya({"MAESTRO_HITAP": "Kaptan", "MAESTRO_AYAR_DB": "1"}, surum=9)  # kopya kendini yeniden açamaz
        self.yeniden()
        self.assertEqual(ayar.al("MAESTRO_HITAP"), "Usta")

    def test_sema_yoksa_yalniz_ops(self):
        os.environ["MAESTRO_IZIN"] = os.environ["MAESTRO_HITAP"] = "ortamdan"
        self.ops("MAESTRO_HITAP=Usta\n")
        self.kopya({"MAESTRO_SES": "abc"})
        with mock.patch.object(ayar, "SEMA", os.path.join(self.tmp, "yok.json")):
            self.assertEqual(ayar.harita(), {"MAESTRO_HITAP": "Usta"})
            self.assertEqual(ayar.al("MAESTRO_IZIN", "default"), "default")
            self.assertIn("sema", ayar.durum()["hata"])

    def test_ops_ayristirma(self):
        self.ops('\ufeffMAESTRO_HITAP="Sayın Kaptan"\nexport MAESTRO_SAHIP_AD = Deniz Akar \n#MAESTRO_SES=x\n\nbozuk satır\nMAESTRO_SES=\'abc\'\n'
                 "MAESTRO_KARAKTER_SESLERI=sensei=abcdefgh1|maestro=abcdefgh2\nMAESTRO_MASA_VEDA=\"yarım\nkucuk_ad=1\n")
        self.assertEqual(ayar.harita(), {"MAESTRO_HITAP": "Sayın Kaptan", "MAESTRO_SAHIP_AD": "Deniz Akar", "MAESTRO_SES": "abc",
                                         "MAESTRO_KARAKTER_SESLERI": "sensei=abcdefgh1|maestro=abcdefgh2", "MAESTRO_MASA_VEDA": '"yarım'})
        self.assertEqual(ayar.durum()["hata"], [])

    def test_ops_gecersiz_deger_oldugu_gibi_kalir_adi_bildirilir(self):
        """Yanlış yazılmış kapı ayarı varsayılana düşüp gevşemesin: okuyan ham değeri kendi kuralıyla (daraltarak) yorumlar."""
        self.ops("MAESTRO_OTO_UZAKTA=beklesin\nMAESTRO_TV_BASINDA_SN=çok\n")
        self.assertEqual((ayar.al("MAESTRO_OTO_UZAKTA"), ayar.al("MAESTRO_TV_BASINDA_SN")), ("beklesin", "çok"))
        self.assertEqual(ayar.durum()["hata"], ["MAESTRO_OTO_UZAKTA", "MAESTRO_TV_BASINDA_SN"])


# ---------------------------------------------------------------- bellek ve yenileme
class Yenileme(Temel):
    def test_bin_okumada_dosya_ve_ag_yok(self):
        self.ops("MAESTRO_HITAP=Usta\n")
        self.kopya({"MAESTRO_SES": "abc"})
        ayar.harita()
        with mock.patch.object(builtins, "open", side_effect=AssertionError("open")), mock.patch.object(os, "open", side_effect=AssertionError("os.open")), \
                mock.patch.object(os, "stat", side_effect=AssertionError("stat")), mock.patch.object(socket, "socket", side_effect=AssertionError("soket")):
            for _ in range(1000):
                self.assertEqual(ayar.harita().get("MAESTRO_HITAP"), "Usta")
                self.assertEqual(ayar.al("MAESTRO_SES"), "abc")
                self.assertEqual(ayar.al("MAESTRO_SESSIZ_SAAT"), "23-8")

    def test_tek_okuma_ucuz(self):
        ayar.harita()
        en_iyi = float("inf")
        for _ in range(5):
            t = time.perf_counter()
            for _ in range(2000):
                ayar.al("MAESTRO_SESSIZ_SAAT")
            en_iyi = min(en_iyi, (time.perf_counter() - t) / 2000)
        self.assertLess(en_iyi, 5e-6)

    def test_yenile_degisen_adlari_doner(self):
        self.ops("MAESTRO_HITAP=Usta\nMAESTRO_SES=abc\n")
        self.assertEqual(ayar.yenile(), set())                 # ilk kuruluş değişiklik sayılmaz
        eski = ayar.harita()
        self.assertEqual(ayar.yenile(), set())
        self.assertIs(ayar.harita(), eski)
        self.ops("MAESTRO_HITAP=Kaptan\n")
        self.assertEqual(ayar.yenile(), {"MAESTRO_HITAP", "MAESTRO_SES"})
        self.assertEqual(eski["MAESTRO_HITAP"], "Usta")        # eldeki sözlük değişmez, yenisi kurulur
        self.assertTrue(ayar.kopya_yaz(3, {"MAESTRO_HITAP": "Reis"}))
        self.assertEqual(ayar.yenile(), {"MAESTRO_HITAP"})
        os.unlink(ayar.KOPYA)
        self.assertEqual((ayar.yenile(), ayar.al("MAESTRO_HITAP")), ({"MAESTRO_HITAP"}, "Kaptan"))
        self.assertEqual(ayar.yenile(zorla=True), set())


# ---------------------------------------------------------------- kopya
class Kopya(Temel):
    def test_bozuk_yarim_yabanci(self):
        self.ops("MAESTRO_HITAP=Usta\n")
        for ham in ("", "{", "[]", "null", '{"bicim": 1, "surum": 3, "ayarlar": {"MAESTRO_HITAP": "Ka', '{"bicim": 2, "surum": 3, "ayarlar": {"MAESTRO_HITAP": "Kaptan"}}',
                    '{"bicim": 1, "surum": "3", "ayarlar": {"MAESTRO_HITAP": "Kaptan"}}', '{"bicim": 1, "surum": 3, "ayarlar": ["MAESTRO_HITAP"]}', "[" * 100000):
            with self.subTest(ham=ham[:60]):
                self.kopya(None, ham=ham)
                self.yeniden()
                self.assertEqual(ayar.al("MAESTRO_HITAP"), "Usta")
                self.assertEqual(ayar.durum()["hata"], ["kopya"])
                self.assertEqual(ayar.durum()["surum"], 0)

    def test_ture_uymayan_anahtar_yok_sayilir_otekiler_gecer(self):
        self.ops("MAESTRO_TV_BASINDA_SN=90\n")
        self.kopya({"MAESTRO_TV_BASINDA_SN": "99999", "MAESTRO_BEKCI": 1, "MAESTRO_HITAP": "Kaptan", "MAESTRO_MASA_VEDA": "iki\nsatır", "kötü ad": "x", "MAESTRO_TV_EKRAN": "Kapalı"})
        self.assertEqual([ayar.al(a) for a in ("MAESTRO_TV_BASINDA_SN", "MAESTRO_BEKCI", "MAESTRO_HITAP", "MAESTRO_MASA_VEDA", "MAESTRO_TV_EKRAN")], ["90", "ac", "Kaptan", "", "0"])
        self.assertEqual(ayar.durum()["hata"], ["MAESTRO_BEKCI", "MAESTRO_MASA_VEDA", "MAESTRO_TV_BASINDA_SN"])

    def test_yazma(self):
        self.assertTrue(ayar.kopya_yaz(5, {"MAESTRO_HITAP": "Kaptan", "MAESTRO_ILERIDE_GELECEK": "x", "ORTAK_URL": "https://ornek.com", "PATH": "/x", "MAESTRO_SES": 3}))
        with open(ayar.KOPYA, encoding="utf-8") as f:
            j = json.load(f)
        self.assertEqual((j["bicim"], j["surum"], j["ayarlar"]), (1, 5, {"MAESTRO_HITAP": "Kaptan", "MAESTRO_ILERIDE_GELECEK": "x"}))
        self.assertRegex(j["cekildi"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
        if POSIX:
            self.assertEqual(os.stat(ayar.KOPYA).st_mode & 0o777, 0o600)
            self.assertEqual(os.stat(os.path.dirname(ayar.KOPYA)).st_mode & 0o777, 0o700)
        self.assertEqual(os.listdir(os.path.dirname(ayar.KOPYA)), ["ayar.json"])
        self.assertEqual((ayar.al("MAESTRO_HITAP"), ayar.durum()["surum"]), ("Kaptan", 5))
        self.assertLess(ayar.durum()["yas_sn"], 60)

    def test_dusuk_surum_yazilmaz_ayni_surum_yazilmaya_gerek_duymaz(self):
        ayar.kopya_yaz(5, {"MAESTRO_HITAP": "Kaptan"})
        once = ayar._imza(ayar.KOPYA)
        self.assertFalse(ayar.kopya_yaz(4, {"MAESTRO_HITAP": "Usta"}))
        self.assertTrue(ayar.kopya_yaz(5, {"MAESTRO_HITAP": "Kaptan"}))
        self.assertEqual(ayar._imza(ayar.KOPYA), once)
        self.assertTrue(ayar.kopya_yaz(5, {"MAESTRO_HITAP": "Reis"}))
        self.assertEqual(ayar.al("MAESTRO_HITAP"), "Reis")
        self.kopya(None, ham="{")                               # bozuk kopya yenisini engellemez
        self.assertTrue(ayar.kopya_yaz(1, {}))
        for kotu in (-1, "3", True, None):
            self.assertRaises(ValueError, ayar.kopya_yaz, kotu, {})

    def test_yazma_yarida_kalirsa_eskisi_durur(self):
        ayar.kopya_yaz(1, {"MAESTRO_HITAP": "Usta"})
        with mock.patch.object(ayar.os, "replace", side_effect=OSError("disk")):
            self.assertRaises(OSError, ayar.kopya_yaz, 2, {"MAESTRO_HITAP": "Kaptan"})
        self.assertEqual(os.listdir(os.path.dirname(ayar.KOPYA)), ["ayar.json"])
        self.assertEqual(ayar.al("MAESTRO_HITAP"), "Usta")


# ---------------------------------------------------------------- türler
class Turler(Temel):
    def test_gecerli_ve_gecersiz(self):
        durumlar = [
            ("MAESTRO_TV_BASINDA_SN", " 90 ", "90"), ("MAESTRO_TV_BASINDA_SN", "3601", None), ("MAESTRO_TV_BASINDA_SN", "-1", None), ("MAESTRO_TV_BASINDA_SN", "1.5", None),
            ("MAESTRO_TV_BASINDA_SN", "nan", None), ("MAESTRO_TV_BASINDA_SN", "1e3", None), ("MAESTRO_TV_BASINDA_SN", "", None), ("MAESTRO_KAPI_ORAN", "0,5", "0.5"), ("MAESTRO_KAPI_ORAN", "1.1", None),
            ("MAESTRO_TV_EKRAN", "Açık", "1"), ("MAESTRO_TV_EKRAN", "HAYIR", "0"), ("MAESTRO_TV_EKRAN", "belki", None),
            ("MAESTRO_TV_SES", "her_zaman", "hep"), ("MAESTRO_TV_SES", "0", "kapali"), ("MAESTRO_TV_SES", "bazen", None), ("MAESTRO_IZIN", "acceptEdits", "acceptEdits"), ("MAESTRO_IZIN", "acceptedits", None),
            ("MAESTRO_ALARM_MUSTERI", "Uyarı", "uyari"), ("MAESTRO_BEKCI", "kapalı", "0"),
            ("MAESTRO_SAHIP_EPOSTA", "deniz@ornek.com, ela@ornek.com,", "deniz@ornek.com,ela@ornek.com"), ("MAESTRO_SAHIP_EPOSTA", "deniz", None),
            ("MAESTRO_ENGINE_ADRES", "https://engine.ornek.com/", "https://engine.ornek.com"), ("MAESTRO_ENGINE_ADRES", "ftp://ornek.com", None),
            ("MAESTRO_ENGINE_ADRES", "https://ad:sifre@ornek.com", None), ("MAESTRO_ENGINE_ADRES", "https://ornek.com/?x=1", None), ("MAESTRO_ENGINE_ADRES", "javascript:alert(1)", None),
            ("MAESTRO_MERKEZ", "http://[::1]:8085", "http://[::1]:8085"),
            ("MAESTRO_SAAT_DILIMI", "Europe/Lisbon", "Europe/Lisbon"), ("MAESTRO_SAAT_DILIMI", "../../etc/passwd", None), ("MAESTRO_SAAT_DILIMI", "Etc/GMT+3", "Etc/GMT+3"),
            ("MAESTRO_TV_GRAFANA_PANOLAR", '[{"ad": "Genel"}]', '[{"ad": "Genel"}]'), ("MAESTRO_TV_GRAFANA_PANOLAR", "3", None), ("MAESTRO_TV_GRAFANA_PANOLAR", "{", None),
            ("MAESTRO_MASA_ONAY_SOZLERI", "olur|tamam yap", "olur|tamam yap"), ("MAESTRO_MASA_ONAY_SOZLERI", "|".join("s%d" % n for n in range(13)), None), ("MAESTRO_MASA_ONAY_SOZLERI", "", ""),
            ("MAESTRO_SIR_ORTAK_TOKEN", "proje/klasor/AD", "proje/klasor/AD"), ("MAESTRO_SIR_ORTAK_TOKEN", "proje@prod/klasor/AD", "proje@prod/klasor/AD"), ("MAESTRO_SIR_ORTAK_TOKEN", "yerel:ORTAK_TOKEN", "yerel:ORTAK_TOKEN"),
            ("MAESTRO_SIR_ORTAK_TOKEN", "ork_1234567890", None), ("MAESTRO_SIR_ORTAK_TOKEN", "proje/klasor/AD --env X", None),
            ("MAESTRO_ARA_ESIK", "arac=1.5,yavas=2.5,hala=6,uzadi=12", "arac=1.5,yavas=2.5,hala=6,uzadi=12"), ("MAESTRO_ARA_ESIK", "arac=1.5,", None), ("MAESTRO_ARA_ESIK", "baska=1", None),
            ("MAESTRO_KOPMA_SURESI", "1m30s", "1m30s"), ("MAESTRO_KOPMA_SURESI", "90", None), ("MAESTRO_SESSIZ_SAAT", "22-07", "22-07"), ("MAESTRO_SESSIZ_SAAT", "24-7", None), ("MAESTRO_SESSIZ_SAAT", "kapalı", "kapalı"),
            ("MAESTRO_HITAP", "a\nb", None), ("MAESTRO_HITAP", "a\x00b", None), ("MAESTRO_HITAP", "x" * 41, None), ("MAESTRO_HAFIZA_ES_ANLAM", "ş" * 4097, None),
        ]
        for ad, deger, beklenen in durumlar:
            with self.subTest(ad=ad, deger=deger[:40]):
                sonuc, neden = ayar.dogrula(ad, deger)
                self.assertEqual(sonuc, beklenen)
                self.assertEqual(neden is None, beklenen is not None)
                if neden and len(deger) > 3:
                    self.assertNotIn(deger, neden)
        self.assertEqual(ayar.dogrula("MAESTRO_ORNEK_YOK", "1"), (None, "bilinmeyen ayar"))
        self.assertIsNone(ayar.dogrula("MAESTRO_HITAP", 3)[0])

    def test_desenler_uzun_girdide_takilmaz(self):
        kotu = ("a|" * 4000, "a=" * 4000, "aj_0123456789ab=" + "a" * 8000, "a-" * 4000, "1:" * 4000, "a@" * 4000, "a/" * 4000, "http://" + "a." * 4000)
        t = time.perf_counter()
        for ad in ayar.sema()["ayarlar"]:
            for k in kotu:
                ayar.dogrula(ad, k)
        self.assertLess(time.perf_counter() - t, 5)


# ---------------------------------------------------------------- kümeler ve süreç başlatma
class Kumeler(Temel):
    SLACK = "SLACK_YETKILI=U0ORNEK0001\nSLACK_SAHIP=U0ORNEK0001\nSLACK_SAHIP_DM=D0ORNEK0001\n"      # kümenin zorunlu üçlüsü
    SLACK_ORTAM = ["/usr/bin/env"] + SLACK.split()

    def test_acik_kumeler_ve_eksikler(self):
        self.ops("")
        self.assertEqual(ayar.acik_kumeler(), ["claude", "merkez"])
        self.assertEqual(ayar.eksikler(), [])
        self.ops("MAESTRO_KUMELER=ortak, S3 ,olmayan\nMAESTRO_S3_BUCKET=ornek-maestro\n")
        self.yeniden()
        self.assertEqual(ayar.acik_kumeler(), ["claude", "merkez", "ortak", "s3"])
        self.assertEqual(ayar.eksikler(), [("ortak", "ORTAK_URL"), ("s3", "MAESTRO_S3_ENDPOINT"), ("olmayan", "MAESTRO_KUMELER")])
        kod, out, _ = self.cagir("dogrula")
        self.assertEqual(kod, 5)
        self.assertIn("eksik: ORTAK_URL (Ortak)", out)
        self.assertIn("bilinmeyen küme: olmayan", out)
        self.ops("MAESTRO_KUMELER=ortak\nORTAK_URL=https://ortak.ornek.com\n")
        self.yeniden()
        self.assertEqual(self.cagir("dogrula")[0], 0)

    def test_kumeler_konsoldan_acilamaz(self):
        self.ops("")
        self.kopya({"MAESTRO_KUMELER": "slack", "MAESTRO_SIR_SLACK_BOT_TOKEN": "baska/yol/AD"})
        self.assertNotIn("slack", ayar.acik_kumeler())
        self.assertEqual(ayar.basvuru("SLACK_BOT_TOKEN"), "yerel:SLACK_BOT_TOKEN")

    def test_kume_komutu(self):
        self.ops("MAESTRO_KUMELER=slack,s3\n" + self.SLACK)
        self.assertEqual(self.cagir("kume", "slack"), (0, "", ""))
        kod, out, err = self.cagir("kume", "posta")
        self.assertEqual((kod, out, err.count("\n")), (78, "", 1))
        self.assertIn("Posta kapalı", err)
        self.assertIn("eksik ayar: MAESTRO_S3_ENDPOINT, MAESTRO_S3_BUCKET", self.cagir("kume", "s3")[2])
        self.assertEqual(self.cagir("kume", "olmayan")[0], 78)
        self.ops("MAESTRO_KUMELER=slack\n")
        self.yeniden()
        self.assertIn("eksik ayar: SLACK_YETKILI, SLACK_SAHIP, SLACK_SAHIP_DM", self.cagir("kume", "slack")[2])     # kimliksiz dinleyici sessizce ölmesin
        self.assertEqual(self.cagir("kume")[0], 2)

    def test_sir_komutu(self):
        self.ops("MAESTRO_KUMELER=ortak,slack\nORTAK_URL=https://ortak.ornek.com\nMAESTRO_SIR_ORTAK_TOKEN=proje/klasor/AD\n" + self.SLACK)
        self.assertEqual(ayar.sir_komutu("ortak", ["/x/komut", "iki sözcük", "a=b"]),
                         [ayar.SECRET, "run", "--env", "ORTAK_TOKEN=proje/klasor/AD", "--", "/usr/bin/env", "ORTAK_URL=https://ortak.ornek.com", "/x/komut", "iki sözcük", "a=b"])
        self.assertEqual(ayar.sir_komutu("slack", ["k"]),
                         [ayar.SECRET, "run", "--env", "SLACK_BOT_TOKEN=yerel:SLACK_BOT_TOKEN", "--env", "SLACK_APP_TOKEN=yerel:SLACK_APP_TOKEN", "--"] + self.SLACK_ORTAM + ["k"])
        self.assertEqual(ayar.sir_komutu("slack", ["k"], sirlar=("SLACK_BOT_TOKEN",)), [ayar.SECRET, "run", "--env", "SLACK_BOT_TOKEN=yerel:SLACK_BOT_TOKEN", "--"] + self.SLACK_ORTAM + ["k"])
        self.assertRaises(ValueError, ayar.sir_komutu, "slack", ["k"], ("ORTAK_TOKEN",))
        for kotu in ([], ["A=b", "k"], ["-u", "k"]):
            self.assertRaises(ValueError, ayar.sir_komutu, "ortak", kotu)
        with self.assertRaises(ayar.KumeKapali) as h:
            ayar.sir_komutu("posta", ["k"])
        self.assertIn("MAESTRO_KUMELER", str(h.exception))

    def test_coklu_kume(self):
        self.ops("MAESTRO_KUMELER=slack\n" + self.SLACK)
        self.assertNotIn("ORTAK_TOKEN", " ".join(ayar.sir_komutu("slack,ortak", ["k"])))       # kapalı ek küme atlanır
        self.assertRaises(ayar.KumeKapali, ayar.sir_komutu, "ortak,slack", ["k"])
        self.assertRaises(ValueError, ayar.sir_komutu, "slack,olmayan", ["k"])
        self.ops("MAESTRO_KUMELER=slack,ortak,engine\nORTAK_URL=https://ortak.ornek.com\n" + self.SLACK)
        self.yeniden()
        k = ayar.sir_komutu(("slack", "ortak", "engine"), ["k"])
        self.assertEqual([k.count(x) for x in ("ORTAK_TOKEN=yerel:ORTAK_TOKEN", "ORTAK_URL=https://ortak.ornek.com")], [1, 1])

    def test_sirsiz_kume_ve_merkez(self):
        self.ops("MAESTRO_KOPMA_KANCASI=/usr/bin/python3 -I /x/kanca.py --ad a=b\nMAESTRO_MASA_IZINLI=\n")
        k = ayar.sir_komutu("merkez", ["/x/merkez", "sunucu"])
        self.assertEqual(k[0], "/usr/bin/env")
        self.assertEqual(k[-2:], ["/x/merkez", "sunucu"])
        self.assertIn("MAESTRO_KOPMA_KANCASI=/usr/bin/python3 -I /x/kanca.py --ad a=b", k)
        self.assertIn("MAESTRO_MASA_IZINLI=", k)                 # bilerek boş bırakılan da geçer
        self.assertIn("MAESTRO_SURUM_ONEK=surumler/", k)         # dolu varsayılan geçer
        self.assertFalse([x for x in k if x.startswith(("MAESTRO_MASA_PANEL=", "MAESTRO_S3_"))])
        self.ops("MAESTRO_KUMELER=s3\nMAESTRO_S3_BUCKET=ornek-maestro\n")
        self.yeniden()
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertEqual(ayar.sir_komutu("merkez", ["m"])[0], "/usr/bin/env")   # eksik s3 merkezi durdurmaz
        self.assertIn("MAESTRO_S3_ENDPOINT", err.getvalue())
        self.ops("MAESTRO_KUMELER=s3\nMAESTRO_S3_BUCKET=ornek-maestro\nMAESTRO_S3_ENDPOINT=https://s3.ornek.com\n")
        self.yeniden()
        k = ayar.sir_komutu("merkez", ["m"])
        self.assertEqual(k[:6], [ayar.SECRET, "run", "--env", "AWS_ACCESS_KEY_ID=yerel:AWS_ACCESS_KEY_ID", "--env", "AWS_SECRET_ACCESS_KEY=yerel:AWS_SECRET_ACCESS_KEY"])
        self.assertIn("MAESTRO_S3_ENDPOINT=https://s3.ornek.com", k)

    def test_bozuk_basvuru_reddedilir(self):
        self.ops("MAESTRO_KUMELER=slack\nMAESTRO_SIR_SLACK_BOT_TOKEN=xoxb-bu-bir-deger\n" + self.SLACK)
        with self.assertRaises(ayar.KumeKapali) as h:
            ayar.sir_komutu("slack", ["k"])
        self.assertNotIn("xoxb", str(h.exception))

    def test_calistir(self):
        self.ops("MAESTRO_KUMELER=slack\n" + self.SLACK)
        cagri = []
        with mock.patch.object(ayar.os, "execvp", side_effect=lambda d, a: cagri.append((d, a))):
            self.cagir("calistir", "slack", "--sir", "SLACK_BOT_TOKEN", "--", "k", "--", "bir iki")
            kod, out, err = self.cagir("calistir", "posta", "--", "k")
        self.assertEqual(cagri, [(ayar.SECRET, [ayar.SECRET, "run", "--env", "SLACK_BOT_TOKEN=yerel:SLACK_BOT_TOKEN", "--"] + self.SLACK_ORTAM + ["k", "--", "bir iki"])])
        self.assertEqual((kod, out, err.count("\n")), (78, "", 1))
        for arg in ((), ("slack",), ("--", "k"), ("slack", "--"), ("slack", "--env", "X=y", "--", "k"), ("slack", "--sir", "--", "k"), ("slack", "--sir", "ORTAK_TOKEN", "--", "k")):
            with self.subTest(arg=arg), mock.patch.object(ayar.os, "execvp", side_effect=AssertionError):
                self.assertEqual(self.cagir("calistir", *arg)[0], 2)

    @unittest.skipUnless(POSIX, "exec ve /usr/bin/env gerekir")
    def test_calistir_gercek_surec(self):
        self.ops("MAESTRO_KOPMA_KANCASI=iki sözcük $HOME `id`\n")
        surucu = "import sys; sys.path.insert(0, %r); import ayar; ayar.OPS, ayar.KOPYA = %r, %r; sys.exit(ayar.ana(sys.argv[1:]))" % (BURA, ayar.OPS, ayar.KOPYA)
        komut = [sys.executable, "-I", "-B", "-c", surucu, "calistir", "merkez", "--", sys.executable, "-I", "-c", "import os, sys; print(os.environ['MAESTRO_KOPMA_KANCASI']); print(sys.argv[1:])", "a b", "$x"]
        p = subprocess.run(komut, capture_output=True, text=True, timeout=60, env={"PATH": os.environ["PATH"], "LANG": "C.UTF-8"})
        self.assertEqual((p.returncode, p.stdout), (0, "iki sözcük $HOME `id`\n['a b', '$x']\n"), p.stderr)

    def test_al_komutu(self):
        self.ops("MAESTRO_HITAP=Usta\n")
        self.assertEqual(self.cagir("al", "MAESTRO_HITAP"), (0, "Usta\n", ""))
        kod, out, _ = self.cagir("al", "--json", "MAESTRO_HITAP", "MAESTRO_SES", "MAESTRO_SESSIZ_SAAT")
        self.assertEqual((kod, json.loads(out)), (0, {"MAESTRO_HITAP": "Usta", "MAESTRO_SES": "", "MAESTRO_SESSIZ_SAAT": "23-8"}))
        self.assertEqual([self.cagir(*a)[0] for a in (("al",), ("al", "A_B", "C_D"), ("al", "MAESTRO_ORNEK_YOK"), ("bilinmeyen",), (), ("dogrula", "x"), ("--help",))], [2, 2, 4, 2, 2, 2, 0])


# ---------------------------------------------------------------- Ortak istemcisi ve maestro-ayar
class SahteOrtak(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _yanit(self, kod, j=None, **b):
        govde = b"" if j is None else json.dumps(j).encode()
        self.send_response(kod)
        for k, v in b.items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(govde)))
        self.end_headers()
        self.wfile.write(govde)

    def do_GET(self):
        s = self.server
        s.istekler.append(("GET", self.path, dict(self.headers), None))
        if s.zorla:
            return self._yanit(s.zorla[0], s.zorla[1], **s.zorla[2])
        etag = '"maestro-%d"' % s.surum
        if self.headers.get("If-None-Match") == etag:
            return self._yanit(304, None, ETag=etag)
        self._yanit(200, {"tamam": True, "kapsam": "maestro", "surum": s.surum, "ayarlar": [{"anahtar": k, "deger": v, "degistiren": "konsol", "degisti": "x"} for k, v in s.d.items()]}, ETag=etag)

    def do_POST(self):
        s = self.server
        g = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        s.istekler.append(("POST", self.path, dict(self.headers), g))
        if s.zorla:
            return self._yanit(s.zorla[0], s.zorla[1], **s.zorla[2])
        if g["surum"] != s.surum:
            return self._yanit(409, {"tamam": False, "kod": 6, "metin": "Bu ayar siz bakarken değişti"})
        for k, v in g["degerler"].items():
            s.d.pop(k, None) if v is None else s.d.__setitem__(k, v)
        s.surum += 1
        self._yanit(200, {"tamam": True, "surum": s.surum, "degisen": list(g["degerler"]), "yeniden_baslat": [], "metin": "yazıldı"})


class OrtakTemel(Temel):
    def setUp(self):
        super().setUp()
        self.s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), SahteOrtak)
        self.s.surum, self.s.d, self.s.zorla, self.s.istekler = 7, {"MAESTRO_HITAP": "Kaptan"}, None, []
        threading.Thread(target=self.s.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
        self.addCleanup(self.s.server_close)
        self.addCleanup(self.s.shutdown)
        self.adres = "http://127.0.0.1:%d" % self.s.server_address[1]
        self.ops("MAESTRO_KUMELER=ortak\nORTAK_URL=%s\n" % self.adres)


class Istemci(OrtakTemel):
    def test_cek_304_yaz_cakisma(self):
        o = ayar.ayar_ortak("belirtec-1")
        self.assertEqual(o.cek(), (7, {"MAESTRO_HITAP": "Kaptan"}))
        self.assertIsNone(o.cek(7))
        self.assertEqual(o.yaz({"MAESTRO_HITAP": None}, 7, "sınama")["surum"], 8)
        self.assertEqual(o.cek(7), (8, {}))
        with self.assertRaises(ayar.OrtakHatasi) as h:
            o.yaz({"MAESTRO_HITAP": "x"}, 7, "sınama")
        self.assertEqual((h.exception.kod, h.exception.http, str(h.exception)), (6, 409, "Bu ayar siz bakarken değişti"))
        self.assertEqual(self.s.istekler[0][2]["Authorization"], "Bearer belirtec-1")
        self.assertEqual(self.s.istekler[2][3], {"degerler": {"MAESTRO_HITAP": None}, "surum": 7, "neden": "sınama", "kaynak": "maestro"})

    def test_hatalar(self):
        o = ayar.ayar_ortak("belirtec-1", zaman_asimi=5)
        for http_kod, kod in ((400, 2), (401, 3), (403, 3), (404, 4), (409, 6), (500, 1), (302, 1)):
            self.s.zorla = (http_kod, {"metin": "neden"}, {"Location": self.adres + "/baska"} if http_kod == 302 else {})
            with self.subTest(http=http_kod), self.assertRaises(ayar.OrtakHatasi) as h:
                o.cek()
            self.assertEqual(h.exception.kod, kod)
            self.assertNotIn("belirtec-1", str(h.exception))
        self.assertFalse([i for i in self.s.istekler if i[1] == "/baska"])       # yönlendirme izlenmez
        self.s.zorla = (200, {"tamam": True}, {})
        self.assertRaises(ayar.OrtakHatasi, o.cek)

    def test_adres_kurali(self):
        for kotu in ("", "http://ortak.ornek.com", "https://a@ornek.com", "http://127.0.0.1.ornek.com", "ftp://127.0.0.1"):
            with self.subTest(adres=kotu), self.assertRaises(ayar.OrtakHatasi):
                ayar.ayar_ortak("b", kotu)
        ayar.ayar_ortak("b", "https://ortak.ornek.com/hafiza")

    def test_ulasilamayan(self):
        with socket.socket() as k:
            k.bind(("127.0.0.1", 0))
            bos = k.getsockname()[1]
        with self.assertRaises(ayar.OrtakHatasi) as h:
            ayar.ayar_ortak("b", "http://127.0.0.1:%d" % bos, 2).cek()
        self.assertEqual(h.exception.kod, 1)

    def test_baglantiyi_kabul_edip_susan(self):
        with socket.socket() as k:
            k.bind(("127.0.0.1", 0))
            k.listen(1)                                                          # çekirdek bağlantıyı kabul eder, yanıt hiç gelmez
            t0 = time.monotonic()
            with self.assertRaises(ayar.OrtakHatasi) as h:
                ayar.ayar_ortak("belirtec-1", "http://127.0.0.1:%d" % k.getsockname()[1], 0.5).cek()
            self.assertLess(time.monotonic() - t0, 10)
        self.assertEqual(h.exception.kod, 1)
        self.assertNotIn("belirtec-1", str(h.exception))


def komut_modulu():
    yukleyici = importlib.machinery.SourceFileLoader("maestro_ayar_komutu", KOMUT_YOLU)
    m = importlib.util.module_from_spec(importlib.util.spec_from_loader("maestro_ayar_komutu", yukleyici))
    eski, sys.dont_write_bytecode = sys.dont_write_bytecode, True
    try:
        yukleyici.exec_module(m)
    finally:
        sys.dont_write_bytecode = eski
    return m


class MaestroAyar(OrtakTemel):
    def setUp(self):
        super().setUp()
        self.m = komut_modulu()
        self.assertIs(self.m.ayar, ayar)
        os.environ.update({"MAESTRO_AYAR_SARILI": "1", "ORTAK_TOKEN": "belirtec-1"})

    def kos(self, *arg):
        return self.cagir(*arg, islev=self.m.ana)

    def test_yaz_ve_varsayilana_don(self):
        kod, out, err = self.kos("yaz", "MAESTRO_TV_EKRAN", "Kapalı", "--neden", "sınama")
        self.assertEqual((kod, err), (0, ""))
        self.assertEqual(self.s.d["MAESTRO_TV_EKRAN"], "0")                       # olağan biçimi yazılır
        self.assertEqual(ayar.al("MAESTRO_TV_EKRAN"), "0")
        self.assertNotIn("ORTAK_TOKEN", os.environ)
        os.environ["ORTAK_TOKEN"] = "belirtec-1"
        self.assertEqual(self.kos("varsayilana-don", "MAESTRO_TV_EKRAN", "--neden", "geri al")[0], 0)
        self.assertEqual((ayar.al("MAESTRO_TV_EKRAN"), ayar.kaynak("MAESTRO_TV_EKRAN")), ("1", "varsayilan"))
        self.assertEqual(ayar.durum()["surum"], 9)

    def test_yaz_reddi_aga_cikmaz(self):
        for arg, kod in ((("yaz", "MAESTRO_IZIN", "plan", "--neden", "x"), 3), (("yaz", "ELEVENLABS_API_KEY", "gizli-deger", "--neden", "x"), 3), (("yaz", "MAESTRO_ORNEK_YOK", "1", "--neden", "x"), 4),
                         (("yaz", "MAESTRO_TV_BASINDA_SN", "çok", "--neden", "x"), 2), (("yaz", "MAESTRO_HITAP", "Usta"), 2), (("yaz", "MAESTRO_HITAP", "Usta", "--neden", " "), 2), (("varsayilana-don", "MAESTRO_IZIN", "--neden", "x"), 3)):
            with self.subTest(arg=arg):
                k, out, err = self.kos(*arg)
                self.assertEqual(k, kod)
                self.assertNotIn("gizli-deger", out + err)
        self.assertIn("sudoedit", self.kos("yaz", "MAESTRO_IZIN", "plan", "--neden", "x")[2])
        self.assertIn("maestro-gizli", self.kos("yaz", "ELEVENLABS_API_KEY", "x", "--neden", "x")[2])
        self.assertEqual(self.s.istekler, [])

    def test_cek(self):
        kod, out, _ = self.kos("cek")
        self.assertEqual((kod, ayar.al("MAESTRO_HITAP")), (0, "Kaptan"))
        os.environ["ORTAK_TOKEN"] = "belirtec-1"
        self.assertIn("değişmemiş", self.kos("cek")[1])
        self.s.surum, self.s.d = 3, {"MAESTRO_HITAP": "Usta"}                     # Ortak yedekten döndü: sürüm geride
        os.environ["ORTAK_TOKEN"] = "belirtec-1"
        kod, out, err = self.kos("cek")
        self.assertEqual((kod, ayar.al("MAESTRO_HITAP")), (6, "Kaptan"))
        self.assertIn(ayar.KOPYA, err)
        self.s.zorla = (404, {"metin": "yok"}, {})
        os.environ["ORTAK_TOKEN"] = "belirtec-1"
        self.assertEqual((self.kos("cek")[0], ayar.al("MAESTRO_HITAP")), (4, "Kaptan"))   # hata kopyayı boşaltmaz

    def test_sarma(self):
        os.environ.pop("MAESTRO_AYAR_SARILI"), os.environ.pop("ORTAK_TOKEN")
        cagri = []

        class Dur(Exception):
            pass

        def exec_(yol, a):
            cagri.append(a)
            raise Dur
        with mock.patch.object(self.m.os, "execv", side_effect=exec_), self.assertRaises(Dur):
            self.kos("cek")
        self.assertEqual(cagri[0][:5], [ayar.SECRET, "run", "--env", "ORTAK_TOKEN=yerel:ORTAK_TOKEN", "--"])
        self.assertIn("MAESTRO_AYAR_SARILI=1", cagri[0])
        self.assertEqual(cagri[0][-1], "cek")
        self.ops("")
        self.yeniden()
        kod, _, err = self.kos("cek")
        self.assertEqual((kod, "Ortak kapalı" in err), (78, True))
        os.environ["MAESTRO_AYAR_SARILI"] = "1"                                   # sarılı ama belirteç yok: sonsuz döngü olmaz
        self.assertEqual(self.kos("cek")[0], 3)

    def test_listele_ve_goster(self):
        self.ops("ELEVENLABS_API_KEY=opstaki-deger\nMAESTRO_HAFIZA_ES_ANLAM=eşim,karım,büşra\nMAESTRO_SAHIP_KUTULARI=deniz@ornek.com\nMAESTRO_HITAP=Usta\nMAESTRO_SES=çok kötü\n")
        self.yeniden()
        for arg in (("listele",), ("listele", "--json"), ("listele", "hafiza"), ("goster", "ELEVENLABS_API_KEY"), ("goster", "MAESTRO_HAFIZA_ES_ANLAM"), ("dogrula",)):
            kod, out, err = self.kos(*arg)
            self.assertEqual(kod, 0, err)
            for gizli in ("opstaki-deger", "büşra", "deniz@ornek.com"):
                self.assertNotIn(gizli, out + err, arg)
        satirlar = json.loads(self.kos("listele", "--json")[1])
        self.assertEqual(len(satirlar), len(ayar.sema()["ayarlar"]))
        self.assertEqual([x["deger"] for x in satirlar if x["ad"] in ("MAESTRO_HITAP", "ELEVENLABS_API_KEY")], ["Usta", None])
        self.assertIn("büşra", self.kos("listele", "hafiza", "--acik")[1])
        self.assertNotIn("opstaki-deger", self.kos("listele", "--acik")[1])
        self.assertIn("sudoedit", self.kos("goster", "MAESTRO_IZIN")[1])
        self.assertEqual([self.kos(*a)[0] for a in (("goster", "MAESTRO_ORNEK_YOK"), ("listele", "olmayan"), ("goster",), (), ("bilinmeyen",), ("--help",))], [4, 4, 2, 2, 2, 0])

    def test_dogrula_baska_sema(self):
        yol = os.path.join(self.tmp, "yeni-sema.json")
        with open(ayar.SEMA, encoding="utf-8") as f:
            j = json.load(f)
        j["kumeler"]["ortak"]["zorunlu"].append("MAESTRO_ENGINE_ADRES")
        with open(yol, "w", encoding="utf-8") as f:
            json.dump(j, f)
        self.assertEqual(self.kos("dogrula")[0], 0)
        with mock.patch.object(ayar, "SEMA", ayar.SEMA):
            kod, out, _ = self.kos("dogrula", "--sema", yol)
        self.assertEqual((kod, "MAESTRO_ENGINE_ADRES" in out), (5, True))
        with mock.patch.object(ayar, "SEMA", ayar.SEMA):
            self.assertEqual(self.kos("dogrula", "--sema", yol + ".yok")[0], 2)

    @unittest.skipUnless(POSIX, "yalıtılmış yorumlayıcı Pi'deki gibi")
    def test_yalitilmis_surec(self):
        """-I betik dizinini yola koymaz: modül yine bulunmalı."""
        p = subprocess.run([sys.executable, "-I", "-B", KOMUT_YOLU, "--help"], capture_output=True, text=True, timeout=60, env={"PATH": os.environ["PATH"], "LANG": "C.UTF-8", "HOME": self.tmp})
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("listele", p.stdout)


# ---------------------------------------------------------------- şemanın kendisi
class Sema(unittest.TestCase):
    CIHAZ = """ORTAK_URL MAESTRO_AYAR_DB MAESTRO_KUMELER MAESTRO_KULLANICI MAESTRO_CF_TAKIM MAESTRO_CF_AUD MAESTRO_SAHIP_EPOSTA SLACK_YETKILI SLACK_SAHIP
      SLACK_SAHIP_DM MAESTRO_SLACK_SAHIP MAESTRO_IZIN MAESTRO_ARACLAR MAESTRO_OTO_KAPSAM MAESTRO_OTO_UZAKTA MAESTRO_MASA_OTO_SINIRLI MAESTRO_MASA_ONAY_AJAN MAESTRO_MASA_POSTA
      MAESTRO_MASA_POSTA_EL_SN MAESTRO_MASA_POSTA_SAATLIK MAESTRO_MASA_POSTA_SOZLERI MAESTRO_ONAY_SLACK MAESTRO_TERMINAL_KOMUT MAESTRO_KONSOL_ADRES
      MAESTRO_GIRIS_DENETIM MAESTRO_GITHUB_HESAPLAR MAESTRO_KENDI_ADRESLER MAESTRO_GH_ACIK MAESTRO_TV_AJAN MAESTRO_GITHUB_BOT MAESTRO_MASA_IZINLI MAESTRO_MASA_PANEL
      MAESTRO_MASA_PANEL_ANAHTAR MAESTRO_CSP_CERCEVE MAESTRO_ZABBIX_SSH MAESTRO_TV_APK_IMZA MAESTRO_AJAN_INDIR MAESTRO_KOPMA_KANCASI""".split()
    # Biçime bakar, değere değil: gerçek bir ad ya da kimlik bu dosyaya YAZILMAZ.
    OZEL = [r"\b(?!127\.0\.0\.1\b)(?:\d{1,3}\.){3}\d{1,3}\b", r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+\.[A-Za-z]{2,}", r"\baj_[0-9a-f]{12}\b", r"\b[UWCDGT]0[A-Z0-9]{8,}\b", r"\b[UW]S[A-Z0-9]{6,}\b",
            r"\b[A-Za-z0-9]{20}\b", r"/home/\w+", r"https?://(?!127\.0\.0\.1)[\w.-]+", r"\b[\w-]+\.(?:com|net|org|co|dev|io|eu|de|com\.tr)\b", r"\bT[Rr]\d{2}", r"\+\d{10,}"]

    @classmethod
    def setUpClass(cls):
        with open(ayar.SEMA, encoding="utf-8") as f:
            cls.s = json.load(f)

    def test_her_anahtar_gecerli(self):
        alanlar = {"tur", "sinif", "varsayilan", "desen", "secenek", "es", "alt", "ust", "ondalik", "kisisel", "uygula", "grup", "ad", "aciklama"}
        for ad, t in self.s["ayarlar"].items():
            with self.subTest(ad=ad):
                self.assertRegex(ad, r"^[A-Z][A-Z0-9_]{1,63}$")
                self.assertFalse(set(t) - alanlar)
                self.assertIn(t["tur"], ("metin", "sayi", "evet_hayir", "secim", "liste", "adres", "saat_dilimi", "yol", "json"))
                self.assertIn(t["sinif"], ("cihaz", "korumali", "olagan", "gizli"))
                self.assertIn(t["uygula"], ("sicak", "panel", "slack", "merkez"))
                self.assertIn(t["grup"], self.s["gruplar"])
                self.assertTrue(t["ad"] and t["aciklama"].endswith((".", ")")), t["aciklama"])
                self.assertLessEqual(len(t["ad"]), 40)
                self.assertEqual(ayar._denetle(t, t["varsayilan"]) if t["varsayilan"] else ("", None), (t["varsayilan"], None))
                if "desen" in t:
                    re.compile(t["desen"])
                self.assertEqual(t["tur"] == "secim", "secenek" in t)
                self.assertTrue(set((t.get("es") or {}).values()) <= set(t.get("secenek") or ()))
                if t["sinif"] in ("korumali", "olagan"):
                    self.assertRegex(ad, ayar.KOPYA_AD_RE)            # Ortak yalnız bu biçimi saklar
                if t["sinif"] == "gizli":
                    self.assertEqual(t["varsayilan"], "")

    def test_cihaz_listesi(self):
        for ad in self.CIHAZ + [a for a in self.s["ayarlar"] if a.startswith("MAESTRO_SIR_")]:
            self.assertEqual(self.s["ayarlar"][ad]["sinif"], "cihaz", ad)
        self.assertFalse([a for a in self.s["ayarlar"] if a.startswith("MAESTRO_GUNCELLE_")])   # güncelleme kaynağı ayar değildir

    def test_guvenli_varsayilanlar(self):
        beklenen = {"MAESTRO_KUMELER": "", "MAESTRO_GIRIS_DENETIM": "zorunlu", "MAESTRO_CSP_CERCEVE": "1", "MAESTRO_IZIN": "default", "MAESTRO_OTO_KAPSAM": "", "MAESTRO_OTO_UZAKTA": "gec",
                    "MAESTRO_MASA_POSTA": "0", "MAESTRO_ONAY_SLACK": "1", "MAESTRO_TERMINAL_KOMUT": "", "MAESTRO_KONSOL_ADRES": "", "SLACK_YETKILI": "", "SLACK_SAHIP": "", "MAESTRO_ITME_DENETIMI": ""}
        self.assertEqual({a: self.s["ayarlar"][a]["varsayilan"] for a in beklenen}, beklenen)

    def test_yol_turu(self):
        for v, gecer in (("", True), ("/usr/local/bin/denetim", True), (" /a b/ç ", True), ("1", False), ("0", False), ("denetim", False), ("./denetim", False),
                         ("~/denetim", False), ("/", False), ("/usr/bin/", False), ("/a\nb", False)):
            with self.subTest(v):
                self.assertEqual(ayar.dogrula("MAESTRO_ITME_DENETIMI", v), (v.strip(), None) if gecer else (None, "satır sonu ya da denetim karakteri içeremez" if "\n" in v
                                                                                                           else "mutlak yol olmalı (/ ile başlar)"))

    def test_kumeler(self):
        for ad, k in self.s["kumeler"].items():
            with self.subTest(kume=ad):
                self.assertFalse(set(k) - {"ad", "sir", "ayar", "zorunlu", "ek", "hep_acik"})
                self.assertTrue(set(k["zorunlu"]) <= set(k["ayar"]) <= set(self.s["ayarlar"]))
                self.assertTrue(set(k.get("ek") or ()) <= set(self.s["kumeler"]))
                for sir in k["sir"]:
                    self.assertIn("MAESTRO_SIR_" + sir, self.s["ayarlar"])
                for a in k["ayar"]:
                    self.assertNotEqual(self.s["ayarlar"][a]["sinif"], "gizli")
        sirlar = {"MAESTRO_SIR_" + s for k in self.s["kumeler"].values() for s in k["sir"]}
        self.assertEqual({a for a in self.s["ayarlar"] if a.startswith("MAESTRO_SIR_")}, sirlar)

    def test_ozel_bilgi_yok(self):
        for ad, t in self.s["ayarlar"].items():
            for alan in ("varsayilan", "aciklama", "ad"):
                for desen in self.OZEL:
                    m = re.search(desen, t[alan].replace("https://<ad>", ""))
                    self.assertIsNone(m, "%s.%s: %s" % (ad, alan, desen))


ORNEK = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "ayar.ornek.env")


@unittest.skipUnless(os.path.isfile(ORNEK), "depo dışında: ayar.ornek.env yok")
class OrnekDosya(Temel):
    def setUp(self):
        super().setUp()
        with open(ORNEK, encoding="utf-8") as f:
            self.metin = f.read()
        self.satirlar = re.findall(r"^#?([A-Z][A-Z0-9_]+)=(.*)$", self.metin, re.M)

    def test_oldugu_gibi_kurulunca_yalniz_yerel_calisir(self):
        self.ops(self.metin)
        self.assertEqual(ayar.harita(), {"MAESTRO_KUMELER": ""})
        self.assertEqual((ayar.eksikler(), ayar.durum()["hata"]), ([], []))
        self.assertEqual(ayar.dogrula_raporu()[0], 0)

    def test_ornek_satirlar_semada_gecerli_ve_sirsiz(self):
        self.assertGreater(len(self.satirlar), 30)
        self.assertEqual(len(dict(self.satirlar)), len(self.satirlar), "yinelenen ad")
        for ad, deger in self.satirlar:
            with self.subTest(ad):
                self.assertNotEqual(ayar.sema()["ayarlar"][ad]["sinif"], "gizli")
                self.assertIsNone(ayar.dogrula(ad, deger)[1])

    def test_butun_satirlar_acilinca_kumeler_eksiksiz(self):
        d = dict(self.satirlar, MAESTRO_KUMELER="ortak,engine,slack,posta,s3,grafana,zabbix,github,ses")
        self.ops("".join("%s=%s\n" % x for x in d.items()))
        self.assertEqual((ayar.eksikler(), ayar.durum()["hata"]), ([], []))


if __name__ == "__main__":
    unittest.main()
