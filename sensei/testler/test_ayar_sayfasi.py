"""Ayarlar sayfası (sensei/sayfalar/ayar.py) ve seçenekleri (sensei/ayarlar.py): kalibrasyon/PIN kapısı, kilit,
menü gezintisi, ayar değişiklikleri (eylemciye giden ayar.json değişikliği), Wi-Fi akışı (sahte Wi-Fi: tarama,
parola klavyesi, bağlan, sonuç, unut), zaman aşımı, sayfadan çıkınca kilit, bütün ekranların çizimi (taşma yok),
ayarın kaydedilip yeniden başlatmadan uygulanması (uygulama.ayar_degistir, Yonlendirici, Replikci).

Sahte PIN ve sahte parola kullanılır. Pillow gerekir (SENSEI'de). Çalıştırma: python3 -m unittest discover -s testler -v
"""

import json
import os
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sensei import ayarlar as ay  # noqa: E402
from sensei import klavye as kv  # noqa: E402
from sensei import pin as pn  # noqa: E402
from sensei import wifi as wf  # noqa: E402
from sensei import yuz as yz  # noqa: E402

try:
    from PIL import Image  # noqa: F401
    from sensei import tema  # noqa: E402
    from sensei.sayfalar import ayar as sa  # noqa: E402
    from sensei.sayfalar.temel import Baglam  # noqa: E402
    from sensei.veri import Durum  # noqa: E402
    PILLOW = True
except ImportError:
    PILLOW = False

SAHTE_PIN = "246810"
SAHTE_PAROLA = "Kedi*Kopek-2026"
KALIBRE = {"matris": [[0.13, 0, -30], [0, -0.1, 360]], "hata_px": 4.0, "tarih": "2026-12-01T00:00:00"}


class Saat:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t


class SahteWifi:
    gecis_sn = 45.0

    def __init__(self):
        self.agl = [wf.Ag("Ornek-Ev", 82, "WPA2", "psk", True, True), wf.Ag("Ev2", 61, "WPA2", "psk"),
                    wf.Ag("Kafe", 30, "", "acik"), wf.Ag("Ofis", 50, "WPA2 802.1X", "kurumsal")] + \
            [wf.Ag(f"Komşu {i}", 20 - i, "WPA2", "psk") for i in range(6)]
        self.profil = [wf.Profil("netplan-wlan0-Ornek-Ev", "u-eski", "Ornek-Ev", 0, True, True),
                       wf.Profil("sensei-Eski", "u-2", "Eski", 1, True, False)]
        self.cagri = []
        self.sonuc = "geri_donuldu"

    def tara(self, yeniden=True):
        self.cagri.append(("tara",))
        return list(self.agl)

    def profiller(self):
        return list(self.profil)

    def baglan(self, ssid, parola=None, tur="psk", gizli=False, ilerleme=None):
        self.cagri.append(("baglan", ssid, parola, tur))
        ilerleme and ilerleme("etkinlestiriliyor")
        return wf.Sonuc(self.sonuc, "parola yanlış ya da eksik" if self.sonuc != "baglandi" else "", ssid,
                        "Ornek-Ev", "192.0.2.24", 31.0, True)

    def profille_baglan(self, profil, ilerleme=None):
        self.cagri.append(("profil", profil.uuid))
        return wf.Sonuc("baglandi", "", profil.ssid, "Ornek-Ev", "192.0.2.24", 6.0, True)

    def yeniden_baglan(self, ilerleme=None):
        self.cagri.append(("yeniden",))
        return wf.Sonuc("baglandi", "", "Ornek-Ev", "Ornek-Ev", "192.0.2.24", 5.0, True)

    def unut(self, uuid):
        self.cagri.append(("unut", uuid))
        self.profil = [p for p in self.profil if p.uuid != uuid]
        return True, ""


class SahteEylemci:
    def __init__(self, ayar):
        self.ayar = ayar
        self.cagri = []

    def ayar_degistir(self, d):
        self.cagri.append(("ayar", dict(d)))
        self.ayar.update(d)

    def kalibrasyonu_baslat(self, donus=False):
        self.cagri.append(("kalibre", donus))

    def renk_goster(self, sn):
        self.cagri.append(("renk", sn))

    def ekrani_yeniden_baslat(self):
        self.cagri.append(("ekran_yeniden",))

    def cihaz_komutu(self, k):
        self.cagri.append(("cihaz", k))
        return True, "tamam"

    def saat_dilimi(self):
        return "Europe/Berlin"

    def saat_dilimi_ayarla(self, tz):
        self.cagri.append(("tz", tz))
        return True, f"Saat dilimi: {tz}"

    def ana_sayfaya_don(self):
        self.cagri.append(("ana",))


class SahteSistem:
    def olc(self):
        return {"sicaklik": 47.2, "calisma_sn": 9 * 3600 + 300}


@unittest.skipUnless(PILLOW, "Pillow gerekir")
class AyarSayfasi(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        self.pin_yolu = os.path.join(self.d.name, "ayarlar-pin")
        with mock.patch.object(pn, "TUR", 200_000):
            pn.yaz(SAHTE_PIN, self.pin_yolu)
        self.saat = Saat()
        self.wifi = SahteWifi()
        self.ayar = {"dokunmatik": KALIBRE}
        self.e = SahteEylemci(self.ayar)
        self.bilgi = {"ajan_servis": "active", "tunel_servis": "active", "tunel_acilista": "enabled",
                      "ajan": {"bagli": True, "ad": "SENSEI", "surum": "0.7.10"}, "ajan_hata": None}
        self.s = sa.Ayar(wifi=self.wifi, pin_yolu=self.pin_yolu, saat=self.saat, esli=True,
                         bilgi_toplayici=lambda: self.bilgi)
        self.s.uygulamaya_bagla(self.e)

    def tearDown(self):
        self.d.cleanup()

    def b(self):
        du = Durum()
        du.wifi_ssid, du.wifi_dbm, du.ip, du.internet, du.arayuz = "Ornek-Ev", -52, "192.0.2.24", True, "wlan0"
        du.maestro_bagli, du.maestro_surum, du.guc_kod, du.guc_ext5v = True, "0.7.10", 0x50000, 4.86
        return Baglam(simdi=time.time(), lt=time.localtime(), durum=du, sistem=SahteSistem(), ayar=self.ayar,
                      gen=480, yuk=320, no=4, toplam=5, mono=self.saat())

    def dugme(self, ad):
        b = self.b()
        self.s.hazirla(b)
        return next(g for g in self.s.dugmeler(b) if g.ad == ad)

    def bas(self, ad):
        g = self.dugme(ad)
        x0, y0, x1, y1 = g.kutu
        self.assertTrue(self.s.dokun((x0 + x1) / 2, (y0 + y1) / 2, self.b()))
        self.s.hazirla(self.b())

    def ekran(self):
        return self.s._etkin_ekran(self.b())

    def ac(self, pin=SAHTE_PIN):
        for c in pin:
            self.bas("r" + c)
        self.bas("tamam")

    def ciz(self):
        from PIL import Image as Img
        b = self.b()
        img = tema.zemin_olustur(480, 320)
        d = tema.Cizici(img)
        self.s.hazirla(b)
        self.s.ciz(img, d, b)
        self.assertEqual(img.size, (480, 320))
        return img

    # ------------------------------------------------------------ günlük
    def test_pin_ve_parola_dokunusu_gunluge_yerini_yazmaz(self):
        self.assertTrue(self.s.gizli_dokunus)                    # kilit ekranı: PIN tuşları
        self.ac()
        self.assertEqual(self.ekran(), "menu")
        self.assertFalse(self.s.gizli_dokunus)
        self.s.ekran = "parola"
        self.assertTrue(self.s.gizli_dokunus)
        try:
            from sensei import uygulama as ug
        except ImportError as e:
            self.skipTest(f"uygulama içe aktarılamadı: {e}")

        class Dur(Exception):
            pass

        def gunluk(gizli):
            """dokunus_isle'nin günlük satırı (ardından gelen işler sınanmaz)."""
            u, satir = ug.Uygulama.__new__(ug.Uygulama), []
            u.yon, u.ayar, u.kip, u.no = mock.Mock(), {"dokunmatik": KALIBRE}, "normal", 0
            u.sayfalar = [mock.Mock(gizli_dokunus=gizli)]
            u.uyarilar = mock.Mock(dokun=mock.Mock(side_effect=Dur), etkin=None)
            g = mock.Mock(orta=(1234, 2345), bas=(1234, 2345), son=(1234, 2345), ornek=7, sure=0.08, uzun=False)
            with mock.patch.object(ug, "log", satir.append):
                try:
                    u.dokunus_isle(g)
                except (Dur, AttributeError, TypeError):
                    pass
            return satir[0]
        self.assertIn("ham=(1234, 2345)", gunluk(False))
        self.assertIn("ekran=", gunluk(False))
        self.assertEqual(gunluk(True), "dokunuş: (gizli) 80 ms")

    def test_merkez_tanimsizken_menu_ve_baglanti(self):
        self.ac()
        for ekran in ("menu", "baglanti"):
            self.s.ekran = ekran
            self.s._bilgi_topla()
            with mock.patch.object(tema.Cizici, "text", autospec=True, side_effect=tema.Cizici.text) as yaz:
                self.ciz()                                       # sahte durumda maestro_url yok
            self.assertTrue(any("tanımlı değil" in str(c.args) for c in yaz.call_args_list), ekran)

    # ------------------------------------------------------------ kapı
    def test_kalibrasyonsuz_once_kalibrasyon(self):
        self.ayar.pop("dokunmatik")
        self.assertEqual(self.ekran(), "kalibrasyonsuz")
        self.assertFalse(self.s.dokun(100, 100, self.b()))       # dokunuş sayfada işlenmez: sonraki sayfa
        self.ciz()

    def test_pin_yoksa_acilmaz(self):
        os.unlink(self.pin_yolu)
        self.s._pin_onbellek = None
        self.assertEqual(self.ekran(), "pin_yok")
        self.ciz()
        self.bas("cik")
        self.assertIn(("ana",), self.e.cagri)

    def test_dogru_pin_acar_haneler_nokta(self):
        for c in SAHTE_PIN[:3]:
            self.bas("r" + c)
        self.assertEqual(len(self.s.pin_girdi), 3)
        self.assertNotIn(SAHTE_PIN[:3], json.dumps(self.s.ozet()))
        self.ciz()
        for c in SAHTE_PIN[3:]:
            self.bas("r" + c)
        self.bas("tamam")
        self.assertTrue(self.s.acik)
        self.assertEqual(self.ekran(), "menu")
        self.assertEqual(self.s.pin_girdi, "")

    def test_sil_ve_yanlis_pin_kilit(self):
        self.bas("r1")
        self.bas("sil")
        self.assertEqual(self.s.pin_girdi, "")
        for i in range(5):
            self.ac("111111")
        self.assertFalse(self.s.acik)
        self.assertGreater(self.s.kilit.kalan(self.saat()), 59)
        self.ac()                                               # kilitliyken doğru PIN de açmaz
        self.assertFalse(self.s.acik)
        self.saat.t += 61
        self.ac()
        self.assertTrue(self.s.acik)

    def test_zaman_asimi_ve_ayrilinca_kilit(self):
        self.ac()
        self.saat.t += 59
        self.assertFalse(self.s.zaman_asimi(self.saat()))
        self.saat.t += 2
        self.assertTrue(self.s.zaman_asimi(self.saat()))
        self.s.ayrildi()
        self.assertFalse(self.s.acik)
        self.assertEqual(self.ekran(), "kilit")

    def test_kaydirma_yalniz_menude(self):
        self.assertTrue(self.s.kaydirma_serbest())
        self.ac()
        self.assertTrue(self.s.kaydirma_serbest())
        self.bas("m_dongu")
        self.assertFalse(self.s.kaydirma_serbest())

    # ------------------------------------------------------------ ayarlar
    def test_dongu_ayarlari(self):
        self.ac()
        self.bas("m_dongu")
        self.assertEqual(self.dugme("yuz_sn+").tur, "pasif")       # varsayılan yalnız yüz: süreler etkisiz
        self.bas("kip_yuz_saat")
        self.assertEqual(self.e.cagri[-1], ("ayar", {"yuz_dongu_kip": "yuz_saat"}))
        self.bas("yuz_sn+")
        self.assertEqual(self.e.cagri[-1], ("ayar", {"yuz_dongu_yuz_sn": 15}))
        self.bas("saat_sn-")
        self.assertEqual(self.e.cagri[-1], ("ayar", {"yuz_dongu_saat_sn": 3}))
        self.bas("donus-")
        self.assertEqual(self.e.cagri[-1], ("ayar", {"bekleme_donus_sn": 60}))
        self.bas("kip_saat")
        self.ciz()

    def test_yuz_ayarlari(self):
        self.ac()
        self.bas("m_yuz")
        self.bas("aralik-")
        self.assertEqual(self.e.cagri[-1], ("ayar", {"replik_aralik_sn": [12, 18]}))
        self.bas("aralik+")
        self.bas("aralik+")
        self.assertEqual(self.e.cagri[-1], ("ayar", {"replik_aralik_sn": [50, 70]}))
        self.bas("gece")
        self.assertEqual(self.e.cagri[-1], ("ayar", {"replik_gece_carpani": 0, "replik_gece": [0, 7]}))
        self.bas("gbas-")
        self.assertEqual(self.e.cagri[-1], ("ayar", {"replik_gece": [23, 7]}))
        self.bas("goz_kas")
        self.assertEqual(self.e.cagri[-1], ("ayar", {"goz_kas": False}))
        self.bas("replik")
        self.assertEqual(self.e.cagri[-1], ("ayar", {"replik": False}))
        self.ciz()

    def test_cihaz_eylemleri_onayli(self):
        self.ac()
        self.bas("m_cihaz")
        self.bas("kalibre")
        self.assertEqual(self.e.cagri[-1], ("kalibre", True))
        self.bas("cihaz_yeniden")
        self.assertEqual(self.ekran(), "pencere")
        self.bas("p_iptal")
        self.assertNotIn(("cihaz", "reboot"), self.e.cagri)
        self.bas("kapat")
        self.ciz()
        self.bas("p_evet")
        self.assertIn(("cihaz", "poweroff"), self.e.cagri)
        self.bas("saat_dilimi")
        self.ciz()
        self.bas("tz_Europe/Istanbul")
        self.bas("p_evet")
        self.assertIn(("tz", "Europe/Istanbul"), self.e.cagri)

    def test_baglanti_ve_ses(self):
        self.ac()
        self.bas("m_baglanti")
        self.assertEqual(self.s.bilgi["ajan"]["surum"], "0.7.10")
        self.ciz()
        self.bas("geri_menu")
        self.bas("m_ses")
        self.assertEqual(self.dugme("mik_duy+").tur, "normal", "0.7.1: mikrofon duyarlılığı seçilebilir")
        self.ciz()

    # ------------------------------------------------------------ Wi-Fi
    def test_wifi_parola_akisi(self):
        self.ac()
        self.bas("m_wifi")
        self.bas("tara")
        self.assertEqual(len(self.s.agl), 10)
        self.ciz()
        self.bas("asagi")
        self.assertEqual(self.s.kaydirma, 4)
        self.bas("yukari")
        self.bas("ag_1")                                    # Ev2: parola ekranı
        self.assertEqual(self.ekran(), "parola")
        self.assertTrue(self.s.tam_ekran)
        self.assertEqual(self.dugme("baglan").tur, "pasif")
        for c in SAHTE_PAROLA:                              # klavye isabet haritasıyla yaz
            katman = next(k for k in kv.KATMANLAR if any(t.deger == c for t in kv.yerlesim(k) if t.eylem == "yaz"))
            if self.s.klavye.katman != katman:
                t = next(t for t in self.s.klavye.tuslar() if t.eylem == "katman" and t.deger == katman)
                self.s.dokun(*t.orta, self.b())
            t = next(t for t in self.s.klavye.tuslar() if t.deger == c and t.eylem == "yaz")
            self.s.dokun(*t.orta, self.b())
        self.assertEqual(self.s.klavye.metin, SAHTE_PAROLA)
        self.assertNotIn(SAHTE_PAROLA, json.dumps(self.s.ozet(), ensure_ascii=False))
        self.ciz()                                          # parola gizli
        self.bas("baglan")
        self.assertEqual(self.wifi.cagri[-1], ("baglan", "Ev2", SAHTE_PAROLA, "psk"))
        self.assertEqual(self.s.klavye.metin, "")           # tampon silindi
        self.assertEqual(self.ekran(), "sonuc")
        self.assertEqual(self.s.wifi_sonuc.durum, "geri_donuldu")
        self.ciz()
        self.bas("tamam_wifi")
        self.assertEqual(self.ekran(), "wifi")
        self.ciz()

    def test_wifi_bagli_kayitli_acik_kurumsal(self):
        self.ac()
        self.bas("m_wifi")
        self.bas("tara")
        self.bas("ag_0")                                    # bağlı ağ → yeniden bağlan onayı
        self.bas("p_evet")
        self.assertEqual(self.wifi.cagri[-1], ("yeniden",))
        self.bas("tamam_wifi")
        self.bas("tara")
        self.bas("ag_2")                                    # açık ağ → onay → parolasız
        self.bas("p_evet")
        self.assertEqual(self.wifi.cagri[-1], ("baglan", "Kafe", None, "acik"))
        self.bas("tamam_wifi")
        self.bas("tara")
        self.bas("ag_3")                                    # kurumsal: desteklenmiyor
        self.assertEqual(self.s.pencere["baslik"], "DESTEKLENMİYOR")
        self.bas("p_tamam")
        self.assertEqual(self.ekran(), "tarama")

    def test_kayitli_unut(self):
        self.ac()
        self.bas("m_wifi")
        self.bas("kayitli")
        self.assertEqual([p.uuid for p in self.s.profiller], ["u-eski", "u-2"])
        self.ciz()
        self.bas("pr_0")                                    # bağlı olan unutulamaz
        self.assertEqual(self.s.pencere["baslik"], "BAĞLI AĞ")
        self.bas("p_tamam")
        self.bas("pr_1")
        self.bas("p_evet")
        self.assertIn(("unut", "u-2"), self.wifi.cagri)
        self.assertEqual([p.uuid for p in self.s.profiller], ["u-eski"])

    def test_baglanirken_zaman_asimi_islemez(self):
        self.ac()
        self.s.esli = False
        olay = __import__("threading").Event()

        def yavas(ssid, parola=None, tur="psk", gizli=False, ilerleme=None):
            olay.wait(5)
            return wf.Sonuc("baglandi", "", ssid)
        self.wifi.baglan = yavas
        self.s.secili = self.wifi.agl[1]
        self.s._baslat_gecis(self.wifi.agl[1], parola=SAHTE_PAROLA)
        self.saat.t += 300
        self.assertTrue(self.s.mesgul())
        self.assertFalse(self.s.zaman_asimi(self.saat()))
        self.ciz()
        olay.set()
        for _ in range(100):
            if self.s.is_ is None or self.s.is_.bitti:
                break
            time.sleep(0.02)
        self.s.hazirla(self.b())
        self.assertEqual(self.ekran(), "sonuc")
        self.assertFalse(self.s.zaman_asimi(self.saat()))   # sonuç ekranı süreyi baştan alır

    def test_butun_ekranlar_cizilir(self):
        self.ac()
        for ekran in ("menu", "wifi", "tarama", "kayitli", "parola", "baglaniyor", "dongu", "yuz", "cihaz",
                      "saat_dilimi", "baglanti", "ses"):
            self.s.secili = self.wifi.agl[1]
            self.s.agl = self.wifi.agl
            self.s.profiller = self.wifi.profil
            self.s.ekran = ekran
            self.ciz()

    def test_isabet_payi(self):
        g = [sa.Dugme("a", (10, 10, 50, 50)), sa.Dugme("b", (60, 10, 100, 50))]
        self.assertEqual(sa.isabet(g, 30, 30).ad, "a")
        self.assertEqual(sa.isabet(g, 55, 30).ad, "a")          # aradaki boşlukta en yakın (eşitlikte ilk)
        self.assertEqual(sa.isabet(g, 57, 30).ad, "b")
        self.assertIsNone(sa.isabet(g, 200, 200))


class Secenekler(unittest.TestCase):
    def test_dongu_oku_eski_ayar(self):
        self.assertEqual(ay.dongu_oku({})[0], "yuz")                                    # varsayılan yalnız yüz
        self.assertEqual(ay.dongu_oku({"yuz_dongu_kip": "yuz_saat", "yuz_dongu_saat_sn": 0})[0], "yuz")
        self.assertEqual(ay.dongu_kip({"yuz_dongu_saat_sn": 0}, "yuz_saat"),
                         {"yuz_dongu_kip": "yuz_saat", "yuz_dongu_saat_sn": 5})
        with self.assertRaises(ValueError):
            ay.dongu_kip({}, "rastgele")

    def test_sureler_sinirda(self):
        self.assertEqual(ay.dongu_sure({"yuz_dongu_yuz_sn": 120}, "yuz_dongu_yuz_sn", +1), {"yuz_dongu_yuz_sn": 120})
        self.assertEqual(ay.dongu_sure({"yuz_dongu_yuz_sn": 5}, "yuz_dongu_yuz_sn", -1), {"yuz_dongu_yuz_sn": 5})
        self.assertEqual(ay.dongu_sure({"yuz_dongu_saat_sn": 3}, "yuz_dongu_saat_sn", -1), {"yuz_dongu_saat_sn": 3})
        self.assertEqual(ay.dongu_sure({"bekleme_donus_sn": 0}, "bekleme_donus_sn", -1), {"bekleme_donus_sn": 0})
        self.assertEqual(ay.sure_etiket(0), "dönme")
        self.assertEqual(ay.sure_etiket(90), "1 dk 30 sn")

    def test_replik_aralik_secenekleri(self):
        self.assertEqual([e for e, _ in ay.REPLIK_ARALIK], ["15 sn", "30 sn", "1 dk", "2 dk", "5 dk"])
        self.assertEqual(ay.REPLIK_ARALIK[ay.replik_aralik_no({})][0], "30 sn")             # varsayılan ~30 sn
        self.assertEqual(ay.REPLIK_ARALIK[ay.replik_aralik_no({"replik_aralik_sn": [120, 300]})][0], "2 dk")
        self.assertEqual(ay.replik_aralik({"replik_aralik_sn": [240, 360]}, +1), {"replik_aralik_sn": [240, 360]})

    def test_gece(self):
        self.assertEqual(ay.gece_oku({}), ("kapali", 0, 7))                                 # varsayılan kapalı
        self.assertEqual(ay.gece_oku({"replik_gece_carpani": 4}), ("seyrek", 0, 7))
        self.assertEqual(ay.gece_degistir({"replik_gece_carpani": 0}), {"replik_gece_carpani": 1})
        self.assertEqual(ay.gece_saat({"replik_gece": [6, 7]}, 0, +1), {"replik_gece": [8, 7]})   # eşit olamaz
        self.assertEqual(ay.gece_saat({"replik_gece": [0, 7]}, 1, -1), {"replik_gece": [0, 6]})


class Uygula(unittest.TestCase):
    """uygulama.ayar_degistir: ayar.json'a atomik yazar, Yonlendirici'ye yeniden başlatmadan uygular."""

    def test_ayar_degistir(self):
        try:
            from sensei import ayar as am
            from sensei.uygulama import Uygulama
        except ImportError as e:
            self.skipTest(f"uygulama içe aktarılamadı: {e}")
        with tempfile.TemporaryDirectory() as d:
            yol = os.path.join(d, "ayar.json")
            with open(yol, "w") as f:
                json.dump({"dokunmatik": KALIBRE, "yuz_dongu_saat_sn": 0}, f)
            u = Uygulama.__new__(Uygulama)
            with mock.patch.object(am, "AYAR_YOLU", yol):
                u.ayar = am.yukle()
                u.yon = yz.Yonlendirici(0, 1, 0.0, kip=u.ayar["yuz_dongu_kip"], saat_sn=u.ayar["yuz_dongu_saat_sn"])
                u.acil = False
                self.assertTrue(u.yon.dongu.hep_yuz())
                Uygulama.ayar_degistir(u, {"yuz_dongu_kip": "yuz_saat", "yuz_dongu_saat_sn": 5})
                with open(yol) as f:
                    dosya = json.load(f)
            self.assertEqual(dosya["dokunmatik"], KALIBRE)          # diğer anahtarlar korunur
            self.assertEqual(dosya["yuz_dongu_kip"], "yuz_saat")
            self.assertNotIn("yuz_dongu_saat_sn", dosya)              # varsayılana eşit: dosyadan çıkar
            self.assertEqual(os.listdir(d), ["ayar.json"])           # geçici dosya kalmadı
            self.assertFalse(u.yon.dongu.hep_yuz())
            self.assertEqual(u.yon.dongu.kip, "yuz_saat")
            self.assertTrue(u.acil)


class ZamanEylemci(SahteEylemci):
    """Zamanlayıcılar bölümü ve sessiz kip için eylemci (uygulama.zaman_liste/zaman_kur_sure/zaman_iptal,
    sessiz_durum/sessiz_degistir karşılığı)."""

    def __init__(self, ayar):
        super().__init__(ayar)
        self.kayitlar = [{"id": 3, "tur": "zamanlayici", "etiket": "çay", "kalan_sn": 581.2,
                          "sonraki_yerel": "2026-12-01 21:10:00", "tekrar_adi": "bir kez"},
                         {"id": 4, "tur": "alarm", "etiket": "", "kalan_sn": 36000,
                          "sonraki_yerel": "2026-12-02 07:00:00", "tekrar_adi": "hafta içi"}]
        self.sessiz = False

    def zaman_liste(self):
        return list(self.kayitlar)

    def zaman_kur_sure(self, sn, etiket=""):
        self.cagri.append(("zaman_kur", sn))
        return True, f"#9 {sn // 60} dk kuruldu"

    def zaman_iptal(self, kimlik):
        self.cagri.append(("zaman_iptal", kimlik))
        self.kayitlar = [k for k in self.kayitlar if k["id"] != kimlik]
        return [kimlik]

    def sessiz_durum(self):
        return {"sessiz": self.sessiz, "bitis": None, "kalan_sn": None}

    def sessiz_degistir(self):
        self.sessiz = not self.sessiz
        self.cagri.append(("sessiz", self.sessiz))
        return self.sessiz


@unittest.skipUnless(PILLOW, "Pillow gerekir")
class ZamanlayicilarEkrani(unittest.TestCase):
    setUp, tearDown, b, dugme, bas, ekran, ac, ciz = (AyarSayfasi.setUp, AyarSayfasi.tearDown, AyarSayfasi.b,
                                                       AyarSayfasi.dugme, AyarSayfasi.bas, AyarSayfasi.ekran,
                                                       AyarSayfasi.ac, AyarSayfasi.ciz)

    def kur(self):
        self.e = ZamanEylemci(self.ayar)
        self.s.uygulamaya_bagla(self.e)
        self.ac()

    def test_menude_zamanlayicilar_ve_sessiz_kip(self):
        self.kur()
        adlar = [g.ad for g in self.s.dugmeler(self.b())]
        self.assertIn("m_zaman", adlar)
        self.assertIn("sessiz_kip", adlar)
        for g in self.s.dugmeler(self.b()):                         # 4x2 hücre çakışmaz, kilit düğmesine taşmaz
            if g.ad.startswith("m_") or g.ad == "sessiz_kip":
                self.assertLessEqual(g.kutu[3], 256)
        self.assertIn("2 bekliyor", self.dugme("m_zaman").alt)
        self.ciz()
        self.bas("sessiz_kip")
        self.assertIn(("sessiz", True), self.e.cagri)
        self.assertEqual(self.dugme("sessiz_kip").tur, "secili")
        self.bas("sessiz_kip")
        self.assertEqual(self.e.sessiz, False)

    def test_hizli_kurma_ve_iptal(self):
        self.kur()
        self.bas("m_zaman")
        self.assertEqual(self.ekran(), "zaman")
        self.ciz()
        self.bas("hz_5")
        self.assertIn(("zaman_kur", 300), self.e.cagri)
        self.assertIn("kuruldu", self.s.ileti)
        self.bas("zm_3")
        self.assertEqual(self.ekran(), "pencere")
        self.ciz()
        self.bas("p_evet")
        self.assertIn(("zaman_iptal", 3), self.e.cagri)
        self.assertEqual(self.ekran(), "zaman")
        self.assertEqual([g.ad for g in self.s.dugmeler(self.b()) if g.ad.startswith("zm_")], ["zm_4"])
        self.e.kayitlar = []
        self.ciz()

    def test_eski_eylemciyle_bozulmaz(self):
        self.ac()                                                    # SahteEylemci: zaman/sessiz yok
        adlar = [g.ad for g in self.s.dugmeler(self.b())]
        self.assertIn("m_zaman", adlar)
        self.assertNotIn("sessiz_kip", adlar)
        self.bas("m_zaman")
        self.assertEqual(self.dugme("hz_1").tur, "pasif")
        self.ciz()


if __name__ == "__main__":
    unittest.main()
