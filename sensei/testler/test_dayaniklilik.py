"""Sağlamlık (0.5.1): ana döngünün tur başına hata yakalaması ve kontrollü çıkışı, çerçeve G/Ç hatası (kısa yazım,
aygıtı yeniden açma), bozuk sayfanın yüz sayfasına düşmesi, denetim soketinin yeniden bağlanması, bayat/kaybolan soket
dosyası, accept hatasında bekleme ve istemci zaman aşımı.

Uygulama ve çerçeve sınamaları Linux ister (fcntl, AF_UNIX); gerçek /dev/fb0'a dokunulmaz (sahte çerçeve).
Çalıştırma: python3 -m unittest testler.test_dayaniklilik
"""

import errno
import json
import os
import queue
import socket
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

LINUX = sys.platform.startswith("linux")


class SahteCerceve:
    """Uygulamanın kullandığı Cerceve arayüzü; gonder() plana göre OSError verir."""

    def __init__(self, aygit="/dev/fb-sahte", renk_sirasi="RGB", ters=False):
        self.aygit, self.ad = aygit, "sahte"
        self.gen, self.yuk, self.bpp, self.stride = 480, 320, 16, 960
        self.kanallar = {"r": (11, 5), "g": (5, 6), "b": (0, 5)}
        self.renk_sirasi, self.ters = renk_sirasi, ters
        self.istatistik = {"tam_kare": 0, "yeniden_acma": 0}
        self.hatalar = []            # sıradaki gonder çağrılarında atılacak istisnalar (None: başarılı)
        self.gecersiz_sayisi = 0
        self.yeniden_acma = 0
        self.kapandi = False
        self.giden = 0

    def gonder(self, rgb):
        if self.hatalar:
            h = self.hatalar.pop(0)
            if h is not None:
                raise h
        self.giden += 1
        return [(0, 0, self.gen, self.yuk)]

    def gecersiz(self):
        self.gecersiz_sayisi += 1

    def yeniden_ac(self):
        self.yeniden_acma += 1

    def ayarla(self, renk_sirasi="RGB", ters=False):
        pass

    def bilgi(self):
        return {"aygit": self.aygit}

    def kapat(self):
        self.kapandi = True


class Kayit:
    def __init__(self):
        self.satirlar = []

    def __call__(self, *parca):
        self.satirlar.append(" ".join(str(p) for p in parca))

    def say(self, parca):
        return sum(1 for s in self.satirlar if parca in s)


def yeni_uygulama(klasor):
    """Gerçek Uygulama.__init__ (sayfalar, yönlendirici, uyarılar), sahte çerçeve ve geçici ayar dosyasıyla."""
    from sensei import ayar as am
    from sensei import uygulama as ug
    with mock.patch.object(am, "AYAR_YOLU", os.path.join(klasor, "ayar.json")), \
            mock.patch.object(ug, "Cerceve", SahteCerceve):
        secenek = type("Secenek", (), {"aygit": "/dev/fb-sahte", "kalibre": False, "renk_yok": True})()
        return ug.Uygulama(secenek)


@unittest.skipUnless(LINUX, "SENSEI (Linux) gerekir")
class AnaDongu(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        from sensei import uygulama as ug
        self.ug = ug
        self.u = yeni_uygulama(self.d.name)
        self.kayit = Kayit()
        self.yamalar = [mock.patch.object(ug, "log", self.kayit), mock.patch.object(ug.time, "sleep")]
        self.uyku = None
        for i, y in enumerate(self.yamalar):
            nesne = y.start()
            if i == 1:
                self.uyku = nesne

    def tearDown(self):
        for y in self.yamalar:
            y.stop()
        self.d.cleanup()

    def test_tek_tur_hatasi_sureci_dusurmez_sinirda_kontrollu_cikis(self):
        for n in range(1, self.ug.DONGU_HATA_SINIRI):
            self.u._dongu_hatasi(RuntimeError(f"bozuk {n}"))
        self.assertEqual(self.u.dongu_hata_ardisik, self.ug.DONGU_HATA_SINIRI - 1)
        self.assertEqual(self.kayit.say("ana döngü hatası"), 1)                # sınırlı günlük (60 sn'de bir)
        bekleme = [c.args[0] for c in self.uyku.call_args_list]
        self.assertEqual(bekleme[0], self.ug.DONGU_HATA_BEKLE_SN[0])
        self.assertEqual(max(bekleme), self.ug.DONGU_HATA_BEKLE_SN[1])         # artan, sınırlı bekleme
        with self.assertRaises(SystemExit) as c:
            self.u._dongu_hatasi(RuntimeError("yine"))
        self.assertEqual(c.exception.code, self.ug.CIKIS_DONGU_HATASI)
        self.assertEqual(self.kayit.say("kontrollü çıkılıyor"), 1)

    def _calistir(self, tur):
        """calistir()'ı iş parçacıkları ve sinyaller olmadan; _dongu_turu yerine `tur`."""
        ug = self.ug
        bos = mock.MagicMock()
        with mock.patch.object(ug, "MaestroYoklayici", bos), mock.patch.object(ug, "AgIzleyici", bos), \
                mock.patch.object(ug, "GucIzleyici", bos), mock.patch.object(ug, "Dokunmatik", bos), \
                mock.patch.object(ug, "DenetimSunucusu", bos), mock.patch.object(ug.signal, "signal"), \
                mock.patch.object(self.u, "zaman_kur"), mock.patch.object(self.u, "sessiz_yukle"), \
                mock.patch.object(self.u, "_dongu_turu", side_effect=tur):
            self.u.calistir()

    def test_calistir_art_arda_hatada_sifirdan_farkli_kodla_cikar(self):
        with self.assertRaises(SystemExit) as c:
            self._calistir(OSError(errno.EIO, "fb yazılamadı"))
        self.assertEqual(c.exception.code, self.ug.CIKIS_DONGU_HATASI)        # systemd yeniden başlatır
        self.assertTrue(self.u.cerceve.kapandi)
        self.assertEqual(self.u.dongu_hata_toplam, self.ug.DONGU_HATA_SINIRI)

    def test_calistir_gecici_hatadan_sonra_surer(self):
        sira = [RuntimeError("geçici")] * 5 + [None, None, SystemExit(0)]

        def tur():
            h = sira.pop(0)
            if h is not None:
                raise h
        self._calistir(tur)                                                   # SIGTERM gibi: çıkış kodu yok
        self.assertEqual((self.u.dongu_hata_toplam, self.u.dongu_hata_ardisik), (5, 0))
        self.assertEqual(self.kayit.say("ana döngü düzeldi (5 hatalı turdan sonra)"), 1)
        self.assertEqual(self.u.cikis_kodu, 0)
        self.assertTrue(self.u.cerceve.kapandi)

    def test_cerceve_g_c_hatasi_yeniden_acar_ve_duzelir(self):
        c = self.u.cerceve
        c.hatalar = [OSError(errno.EIO, "G/Ç")] * self.ug.FB_YENIDEN_AC_HATA
        for i in range(self.ug.FB_YENIDEN_AC_HATA):
            with self.assertRaises(OSError):
                self.u.gonder()
        self.assertEqual(c.gecersiz_sayisi, self.ug.FB_YENIDEN_AC_HATA)       # her hatada sonraki kare tam gider
        self.assertEqual(c.yeniden_acma, 1)
        self.assertEqual(self.kayit.say("çerçeve aygıtı yeniden açıldı"), 1)
        self.u.gonder()
        self.assertEqual(self.u.fb_hata_ardisik, 0)
        self.assertEqual(self.u.fb_hata_toplam, self.ug.FB_YENIDEN_AC_HATA)
        self.assertEqual(self.kayit.say("çerçeve yazımı düzeldi"), 1)
        o = self.u.durum_ozeti()
        self.assertEqual((o["hata"]["cerceve_toplam"], o["hata"]["cerceve_ardisik"]), (3, 0))

    def test_komut_cerceve_hatasinda_da_yanitlanir(self):
        self.u.cerceve.hatalar = [OSError(errno.EIO, "G/Ç")]
        self.assertEqual(json.loads(self.u.komut_isle("yenile")), {"tamam": True})
        self.assertTrue(self.u.acil)

    def _sayfa(self, ad):
        return [s.ad for s in self.u.sayfalar].index(ad)

    def test_bozuk_sayfa_yuze_duser(self):
        self.u.elle_sayfa(self._sayfa("sistem"))
        sistem = self.u.sayfalar[self.u.no]
        with mock.patch.object(sistem, "ciz", side_effect=ZeroDivisionError("bölme")):
            img = self.u.ciz()
            self.assertEqual(img.size, (480, 320))
            self.assertEqual(self.u.no, self.u.yuz_no)                          # yüz sayfasına düştü
            self.assertEqual(self.u.sayfa_hatalari, {"sistem": 1})
            self.assertEqual(self.kayit.say("sayfa 'sistem' hata verdi"), 1)
            self.assertEqual(self.kayit.say("ZeroDivisionError"), 1)
            self.u.gonder()                                                     # yüz çizilir, uygulama sürer
        self.assertEqual(self.u.cerceve.giden, 1)

    def test_bozuk_yuz_hata_kutusu_cizer(self):
        yuz = self.u.sayfalar[self.u.yuz_no]
        with mock.patch.object(yuz, "ciz", side_effect=KeyError("x")):
            img = self.u.ciz()
            self.u.ciz()
        self.assertEqual(img.size, (480, 320))
        self.assertEqual(self.u.no, self.u.yuz_no)
        self.assertEqual(self.u.sayfa_hatalari, {"yuz": 2})
        self.assertEqual(self.kayit.say("sayfa 'yuz' hata verdi"), 1)          # ikinci kez günlüğe yazılmadı

    def test_aralik_ve_kanca_hatasi(self):
        self.u.elle_sayfa(self._sayfa("bekleme"))
        bekleme = self.u.sayfalar[self.u.no]
        with mock.patch.object(bekleme, "aralik", side_effect=ValueError("aralık"), create=True):
            self.assertIsNone(self.u.kare_araligi())
        self.assertEqual(self.u.no, self.u.yuz_no)
        self.u._son_cizilen = None
        yuz = self.u.sayfalar[self.u.yuz_no]
        with mock.patch.object(yuz, "acildi", side_effect=RuntimeError("kanca")):
            self.u.ciz()                                                        # kanca hatası çizimi durdurmaz
        self.assertEqual(self.u.sayfa_hatalari.get("yuz"), 1)

    def test_kip_ekrani_bozuksa_olagan_kipe_doner(self):
        self.u.renk_goster(10)
        with mock.patch.object(self.u.renk, "ciz", side_effect=RuntimeError("renk")):
            self.u.ciz()
        self.assertEqual(self.u.kip, "normal")
        self.assertEqual(self.kayit.say("'renk' kipi çizilemedi"), 1)


@unittest.skipUnless(LINUX, "SENSEI (Linux) gerekir")
class CerceveYazim(unittest.TestCase):
    def cerceve(self, aygit="/dev/null"):
        from sensei.cerceve import Cerceve
        c = object.__new__(Cerceve)
        c.aygit, c.fd, c.gen, c.yuk, c.bpp, c.stride = aygit, 99, 480, 320, 16, 960
        c.ekran = None
        c.istatistik = {"yazim": 0, "piksel": 0, "bayt": 0, "tam_kare": 0, "esik_asimi": 0, "kismi_kare": 0,
                        "satir": 0, "kisa_yazim": 0, "yeniden_acma": 0}
        return c

    def test_kisa_yazim_tamamlanir(self):
        c = self.cerceve()
        bellek = bytearray(2000)

        def pwrite(fd, veri, ofset):
            n = min(len(veri), 300)                     # sürücü kısa yazıyor
            bellek[ofset:ofset + n] = bytes(veri[:n])
            return n
        veri = bytes(range(256)) * 4
        with mock.patch("sensei.cerceve.os.pwrite", side_effect=pwrite):
            c._pwrite_tam(veri, 100)
        self.assertEqual(bytes(bellek[100:100 + len(veri)]), veri)
        self.assertEqual(c.istatistik["kisa_yazim"], 3)

    def test_sifir_bayt_g_c_hatasi(self):
        c = self.cerceve()
        with mock.patch("sensei.cerceve.os.pwrite", return_value=0):
            with self.assertRaises(OSError) as h:
                c._pwrite_tam(b"abc", 0)
        self.assertEqual(h.exception.errno, errno.EIO)

    def test_yeniden_ac(self):
        from sensei import cerceve as cm
        with tempfile.NamedTemporaryFile() as f:
            c = self.cerceve(f.name)
            c.fd = os.open(f.name, os.O_RDWR)
            c.ekran = object()
            bilgi = (480, 320, 0, 0, 0, 0, 16) + (0,) * 13
            with mock.patch.object(cm, "_ekran_bilgisi", return_value=bilgi):
                c.yeniden_ac()
            self.assertGreaterEqual(c.fd, 0)
            self.assertIsNone(c.ekran)                       # sonraki kare tam gider
            self.assertEqual(c.istatistik["yeniden_acma"], 1)
            os.fstat(c.fd)
            with mock.patch.object(cm, "_ekran_bilgisi", return_value=(320, 480) + bilgi[2:]):
                with self.assertRaises(RuntimeError):
                    c.yeniden_ac()                           # geometri değişti: açık bırakılmaz
            self.assertEqual(c.fd, -1)
            c.kapat()                                        # kapalıyken sorun çıkarmaz


class Cevaplayici(threading.Thread):
    """Ana döngünün yerine: kuyruktaki komutlara {"tamam": true, "komut": …} yanıtı."""

    def __init__(self, kuyruk):
        super().__init__(daemon=True)
        self.kuyruk = kuyruk
        self.dur = threading.Event()

    def run(self):
        while not self.dur.is_set():
            try:
                olay = self.kuyruk.get(timeout=0.05)
            except queue.Empty:
                continue
            olay[2].put(json.dumps({"tamam": True, "komut": olay[1]}))


@unittest.skipUnless(LINUX and hasattr(socket, "AF_UNIX"), "AF_UNIX (Linux) gerekir")
class DenetimSoketi(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        self.kuyruk = queue.Queue()
        self.cevap = Cevaplayici(self.kuyruk)
        self.cevap.start()
        self.kayit = Kayit()
        self.bildirim = []
        self.sunucu = None

    def tearDown(self):
        if self.sunucu is not None:
            self.sunucu.dur()
            self.sunucu.join(2)
        self.cevap.dur.set()
        self.d.cleanup()

    def baslat(self, yol, **ek):
        from sensei.denetim import DenetimSunucusu
        ayar = dict(yeniden_sn=0.05, aralik_sn=0.05)
        ayar.update(ek)
        self.sunucu = DenetimSunucusu(self.kuyruk, yol, kayit=self.kayit, durum_bildir=self.bildirim.append, **ayar)
        self.sunucu.start()
        return self.sunucu

    def bekle(self, kosul, sure=3.0):
        son = time.monotonic() + sure
        while time.monotonic() < son:
            if kosul():
                return True
            time.sleep(0.02)
        return False

    def gonder(self, yol, komut="durum"):
        from sensei.denetim import gonder
        return json.loads(gonder(komut, yol, zaman_asimi=3))

    def test_baglanamazsa_yeniden_dener(self):
        klasor = os.path.join(self.d.name, "yok")
        yol = os.path.join(klasor, "denetim.sock")
        s = self.baslat(yol)
        self.assertTrue(self.bekle(lambda: s.sayac["baglanma_hatasi"] >= 3))
        self.assertTrue(s.is_alive())                                            # iş parçacığı çıkmadı
        self.assertTrue(s.durum.startswith("açılamadı"))
        self.assertEqual(self.kayit.say("denetim soketi açılamadı"), 1)          # sınırlı günlük
        self.assertEqual(self.bildirim, ["denetim soketi açılamadı, yeniden deneniyor"])
        os.mkdir(klasor)                                                         # dizin geldi (ör. /run/sensei)
        self.assertTrue(self.bekle(lambda: s.durum == "dinleniyor"))
        self.assertEqual(self.gonder(yol)["komut"], "durum")
        self.assertEqual(self.bildirim[-1], None)                                # systemd durum satırı düzeldi
        self.assertEqual(self.kayit.say("denetim soketi açıldı"), 1)

    def test_bayat_soket_dosyasi_silinir(self):
        yol = os.path.join(self.d.name, "denetim.sock")
        eski = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        eski.bind(yol)
        eski.close()                                                             # dosya kaldı (çöken süreç gibi)
        self.baslat(yol)
        self.assertTrue(self.bekle(lambda: self.sunucu.durum == "dinleniyor"))
        self.assertEqual(self.gonder(yol, "yuz {}")["komut"], "yuz {}")
        self.assertEqual(self.sunucu.sayac["baglanma_hatasi"], 0)

    def test_soket_dosyasi_silinirse_yeniden_acilir(self):
        yol = os.path.join(self.d.name, "denetim.sock")
        s = self.baslat(yol)
        self.assertTrue(self.bekle(lambda: s.durum == "dinleniyor"))
        os.unlink(yol)
        self.assertTrue(self.bekle(lambda: s.sayac["yeniden_baglanma"] >= 1 and os.path.exists(yol)))
        self.assertTrue(self.bekle(lambda: s.durum == "dinleniyor"))
        self.assertEqual(self.gonder(yol)["tamam"], True)

    def test_yavas_istemci_digerlerini_tutmaz(self):
        yol = os.path.join(self.d.name, "denetim.sock")
        s = self.baslat(yol, istemci_sn=0.3)
        self.assertTrue(self.bekle(lambda: s.durum == "dinleniyor"))
        yavas = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        yavas.connect(yol)
        yavas.sendall(b"dur")                                                    # satırı hiç bitirmiyor
        t0 = time.monotonic()
        self.assertEqual(self.gonder(yol, "sayfa yuz")["komut"], "sayfa yuz")
        self.assertLess(time.monotonic() - t0, 2.0)
        yavas.settimeout(2)
        self.assertEqual(yavas.recv(100), b"")                                   # sunucu kapattı
        yavas.close()
        self.assertTrue(self.bekle(lambda: s.sayac["istemci_hatasi"] >= 1))
        self.assertEqual(self.kayit.say("denetim istemcisi işlenemedi"), 1)

    def test_istemci_hemen_kapanirsa_sunucu_surer(self):
        yol = os.path.join(self.d.name, "denetim.sock")
        s = self.baslat(yol)
        self.assertTrue(self.bekle(lambda: s.durum == "dinleniyor"))
        for _ in range(3):
            k = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            k.connect(yol)
            k.sendall(b"durum\n")
            k.close()                                                            # yanıtı beklemeden gitti
        self.assertEqual(self.gonder(yol)["tamam"], True)
        self.assertTrue(s.is_alive())

    def test_accept_hatasinda_bekler_sonra_yeniden_acar(self):
        from sensei import denetim as dm

        class BozukSoket:
            def __init__(self):
                self.cagri = 0

            def settimeout(self, _):
                pass

            def accept(self):
                self.cagri += 1
                raise OSError(errno.EMFILE, "çok fazla açık dosya")
        s = dm.DenetimSunucusu(self.kuyruk, os.path.join(self.d.name, "x.sock"), kayit=self.kayit)
        bozuk = BozukSoket()
        with mock.patch.object(s._dur, "wait") as bekle:
            s._dinle(bozuk)                                                      # sınırda döner (yeniden açılır)
        self.assertEqual(bozuk.cagri, dm.KABUL_HATA_SINIRI)
        self.assertEqual(bekle.call_count, dm.KABUL_HATA_SINIRI - 1)             # her hatada kısa bekleme
        self.assertEqual(bekle.call_args.args[0], dm.KABUL_HATA_BEKLE_SN)
        self.assertEqual(s.sayac["kabul_hatasi"], dm.KABUL_HATA_SINIRI)
        self.assertEqual(self.kayit.say("accept hatası"), 1)


class DenetimYardim(unittest.TestCase):
    def test_yardim(self):
        from sensei import denetim as dm
        cikti = []
        with mock.patch.object(sys, "argv", ["denetim", "--help"]), \
                mock.patch("builtins.print", side_effect=lambda *a, **k: cikti.append(" ".join(map(str, a)))), \
                mock.patch.object(dm, "gonder") as gonder:
            dm.main()
        gonder.assert_not_called()                                               # --help komut olarak gitmez
        self.assertIn("python3 -m sensei.denetim durum", cikti[0])


if __name__ == "__main__":
    unittest.main()
