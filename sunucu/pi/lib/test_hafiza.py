# -*- coding: utf-8 -*-
"""maestro-hafiza sınamaları: arama (durak sözcükleri, ek kırpma, eş anlamlılar, zayıf eşleşme), dosya ve skill kapsamı,
durum/doğrulama alanları, geçmiş, eski dizinin yerinde yükseltilmesi. S3 ve ağ kullanılmaz (sahte rclone, geçici dizin).

Çalıştırma:  python -m unittest test_hafiza -v   (sunucu/pi/lib içinde)
"""
import contextlib
import gc
import io
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
import warnings
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ayar  # noqa: E402
import hafiza as h  # noqa: E402
import test_ayar as ta  # noqa: E402

ESKI_SEMA = """
  CREATE TABLE kayit(id TEXT PRIMARY KEY, baslik TEXT, tur TEXT, etiketler TEXT, ozet TEXT, kaynak TEXT, guven TEXT,
    olusturma TEXT, guncelleme TEXT, ham TEXT, boyut INTEGER, erisim INTEGER DEFAULT 0, son_erisim TEXT);
  CREATE VIRTUAL TABLE ara USING fts5(id UNINDEXED, baslik, etiketler, ozet, govde, tokenize='unicode61');
  CREATE TABLE silinen(tarih TEXT, ifade TEXT, adet INTEGER);
"""


OZEL = "eşim,karım,Büşra"      # MAESTRO_HAFIZA_ES_ANLAM: sınamaların uydurma ailesi


class SahteS3:
    """rclone yerine geçer: notları bellekte tutar."""

    def __init__(self):
        self.d = {}

    def __call__(self, *a, girdi=None, izin=False):
        islem = a[0]
        if islem == "rcat":
            self.d[a[1]] = girdi
        elif islem == "cat":
            return self.d.get(a[1], b"")
        elif islem == "deletefile":
            self.d.pop(a[1], None)
        elif islem == "copyto":
            self.d[a[2]] = b"<dosya>"
        elif islem == "lsf":
            return "\n".join(k[len(a[1]):] for k in self.d if k.startswith(a[1])).encode()
        return b""

    def notlar(self):
        return {k: v.decode() for k, v in self.d.items() if "/notlar/" in k}


class Temel(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="hafiza-sina-")
        h.yollari_kur(self.tmp)
        self.s3 = SahteS3()
        self._rclone = h.rclone
        h.rclone = self.s3
        es = mock.patch.object(h, "ES_GRUPLAR", h._es_hazirla(OZEL))
        es.start()
        self.addCleanup(es.stop)

    def tearDown(self):
        h.rclone = self._rclone
        h.yollari_kur()
        with warnings.catch_warnings():                 # araç bağlantıları süreç sonunda kapattığı için sınamada uyarı verir
            warnings.simplefilter("ignore", ResourceWarning)
            gc.collect()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def cagir(self, *arg, girdi=""):
        out, err, kod = io.StringIO(), io.StringIO(), 0
        with mock.patch.object(sys, "argv", ["maestro-hafiza"] + list(arg)), mock.patch.object(sys, "stdin", io.StringIO(girdi)), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                h.main()
            except SystemExit as e:
                kod = e.code if isinstance(e.code, int) else 1
        return kod, out.getvalue(), err.getvalue()

    def ekle(self, baslik, metin, *ek):
        kod, out, err = self.cagir("ekle", "--baslik", baslik, "--metin", metin, *ek)
        self.assertEqual(kod, 0, err)
        return re.search(r"kaydedildi: (\S+)", out).group(1)

    def not_metni(self, i):
        return self.s3.notlar()["%s/notlar/%s.md" % (h.S3, i)]

    def ara(self, q, *ek):
        kod, out, err = self.cagir("ara", q, *ek)
        self.assertEqual(kod, 0, err)
        return out

    @staticmethod
    def kimlikler(out):
        return re.findall(r"^(\d{8}-[a-z0-9-]+) \|", out, re.M)


# ---------------------------------------------------------------- saf yardımcılar
class SorguYardimcilari(unittest.TestCase):
    def setUp(self):
        es = mock.patch.object(h, "ES_GRUPLAR", h._es_hazirla(OZEL))
        es.start()
        self.addCleanup(es.stop)

    def sozcuk(self, q):
        return [t for _, t, _ in h._sozcukler(q)]

    def test_kesme_isaretli_ek_ve_durak_sozcukleri_atilir(self):
        self.assertEqual(self.sozcuk("SENSEI'yi konuştur"), ["sensei", "konustur"])
        self.assertEqual(self.sozcuk("Sensei hakkında ne biliyorsun"), ["sensei"])
        self.assertEqual(self.sozcuk("Büşra’nın PC'si nerede"), ["busra", "pc"])
        self.assertEqual(self.sozcuk("netflix nasıl açılır mı"), ["netflix", "acilir"])

    def test_ek_kirpma(self):
        for sozcuk, kok in (("televizyona", "televizyon"), ("bilgisayari", "bilgisayar"), ("kontrolu", "kontrol"), ("busranin", "busra"),
                            ("ekranda", "ekran"), ("sunucular", "sunucu"), ("konusturmak", "konustur"), ("bilgisayarimdaki", "bilgisayar"),
                            ("kamerayla", "kamera"), ("sifresini", "sifre"), ("ayarlari", "ayar"), ("kontrolunu", "kontrol")):
            self.assertEqual(h.kok(sozcuk), kok, sozcuk)

    def test_asiri_kirpma_yok_kok_en_az_uc_harf(self):
        for sozcuk in ("karim", "esim", "masa", "evde", "elle", "tv", "pc", "apk", "kur", "netflix", "zabbix"):
            self.assertEqual(h.kok(sozcuk), sozcuk)
        for sozcuk in ("yuzunu", "uygulamayi", "televizyonun", "busrayla", "esimle", "hangisi", "masada", "kamerada"):
            self.assertGreaterEqual(len(h.kok(sozcuk)), 3, sozcuk)

    def test_es_anlam_tablosu(self):
        terimler = lambda q: [f for kv in h.kavramlar(q) for f, _ in kv["terimler"]]  # noqa: E731
        self.assertTrue({'"karim"*', '"busr"*'} <= set(terimler("eşim")))
        self.assertTrue({'"esim"*', '"karim"*'} <= set(terimler("Büşra'nın")))
        self.assertIn('"televizyon"*', terimler("tv"))
        self.assertIn('"tv"', terimler("televizyonun"))                  # 3 harften kısa sözcük tam aranır (önek değil)
        self.assertIn('"pc"', terimler("bilgisayarı"))
        self.assertIn("NEAR(\"el\"* \"kontrol\"*, 2)", terimler("kamera"))
        self.assertIn('"kamer"*', terimler("el kontrolü"))
        self.assertEqual(len(h.kavramlar("el ile kontrol")), 1)          # "ile" atılır, "el kontrol" tek kavram
        self.assertIn('"apk"*', terimler("televizyona uygulama kur"))
        self.assertIn('"soylet"*', terimler("konuştur"))

    def test_ozel_es_anlam(self):
        self.assertEqual(h.ozel_es_anlam("eşim, karım ,Büşra | araba,otomobil"), [("eşim", "karım", "Büşra"), ("araba", "otomobil")])
        for bos in ("", None, "|", ",,|,", "tek", "a, |b", "!!!,???", "aynı,aynı"):
            self.assertEqual(h.ozel_es_anlam(bos), [], bos)

    def test_ozel_grup_ortak_ifadeli_hazir_grubun_yerine_gecer(self):
        genel = h._es_hazirla("")
        self.assertEqual(len(genel), len(h.ES_ANLAM))
        self.assertEqual(h._es_hazirla("bozuk"), genel)
        ozel = h._es_hazirla(OZEL + "|araba,otomobil")
        self.assertEqual(len(ozel), len(genel) + 1)
        n = [g[0] for g in h.ES_ANLAM].index("eşim")
        self.assertEqual([len(g) for g in (genel[n], ozel[n], ozel[-1])], [2, 3, 2])
        self.assertEqual(ozel[:n] + ozel[n + 1:-1], genel[:n] + genel[n + 1:])
        self.assertEqual(len(h._es_hazirla("192.168,ev ağı")), len(genel) - 1, "ortak ifadeli iki hazır grubun ikisinin de yerine geçer")
        self.assertEqual(len(h._es_hazirla("eşim,Büşra|karım,hanım")), len(genel) + 1, "ikinci özel grup birincinin yerine geçmez")

    def test_es_anlam_ayardan(self):
        ta.yalit(self), ta.ayarla(MAESTRO_HAFIZA_ES_ANLAM=OZEL)
        self.assertEqual(h._es_hazirla(), h._es_hazirla(OZEL))
        ta.ayarla()
        self.assertEqual(h._es_hazirla(), h._es_hazirla(""))

    def test_herhangi_biri_dususunde_kisa_parcalar_atilir(self):
        self.assertEqual(h.sorgu_kur("el zzz", hepsi=False), '"zzz"*')
        self.assertNotIn('"yi"', h.sorgu_kur("SENSEI'yi konuştur"))
        self.assertNotIn('"yi"', h.sorgu_kur("sensei yi", hepsi=False))

    def test_md_bolumleri(self):
        metin = "# Harita\n\ngiriş\n\n## Ajan ağı ve posta\n\n### Posta\n\nmaestro-mail\n\n```\n# kod içi başlık değil\n```\n\n## Zabbix (izleme)\n\n- salt okunur\n"
        b = h.md_bolumleri(metin)
        self.assertEqual([(ad, no) for ad, no, _ in b], [("Harita", 1), ("Ajan ağı ve posta / Posta", 7), ("Zabbix (izleme)", 15)])
        self.assertIn("# kod içi başlık değil", b[1][2])

    def test_dosya_parcasi_en_cok_kavrami_iceren_satir(self):
        govde = "- **Ana PC:** dizüstü\n- Masa sözleri: 'bilgisayarı bırak' denirse pencere kapanır\n- Diğer"
        kok = [kv["kokler"] for kv in h.kavramlar("bilgisayarı bırak")]
        self.assertEqual(h._parca(govde, kok), "Masa sözleri: 'bilgisayarı bırak' denirse pencere kapanır")
        self.assertEqual(h._parca(govde, [["yok"]]), "Ana PC: dizüstü")

    def test_eski_usul_satirlar_ve_gecmis(self):
        self.assertEqual(h.son_alanlar("metin\n\nDoğrulama: 2026-12-01, ekranla\nDurum: kismen"), ("kismen", "2026-12-01, ekranla"))
        self.assertEqual(h.son_alanlar("metin\nDurum: Çalışıyor\n**Doğrulama:** dün"), ("calisiyor", "dün"))
        self.assertEqual(h.son_alanlar("metin\nDurum: sunucular ayakta"), ("", ""))
        self.assertEqual(h.son_alanlar("Durum: kismen\nson satır"), ("", ""))
        govde = "yeni metin\n\n## Önceki (2026-12-01 03:29)\n\neski\nDurum: kismen"
        self.assertEqual(h.alanlari_bul({}, govde), ("", ""))
        self.assertEqual(h.gecmis_ayir(govde), ("yeni metin", [("2026-12-01 03:29", "eski\nDurum: kismen")]))
        self.assertEqual(h.alanlari_bul({"durum": "denenmedi"}, "x\nDurum: kismen"), ("denenmedi", ""))

    def test_not_bicimi_geri_uyumlu(self):
        k = {"id": "20261201-x-abc123", "baslik": 'Başlık: "tırnaklı"', "tur": "nasil", "etiketler": "a, b", "ozet": "özet",
             "durum": "calisiyor", "dogrulama": 'Pi\'de: "çıkış 0", 2026-12-01', "kaynak": "sistem", "guven": "patron",
             "olusturma": "2026-12-01 03:29", "guncelleme": "2026-12-01 03:29"}
        k2, govde = h.not_coz(h.not_metni(k, "gövde\n"))
        self.assertEqual(k2, k)
        self.assertEqual(govde.strip(), "gövde")
        eski = ('---\nid: 20261201-eski-111111\nbaslik: "Eski"\ntur: bilgi\nozet: "ö"\nkaynak: sistem\nguven: patron\n'
                'olusturma: 2026-12-01 03:29\nguncelleme: 2026-12-01 03:29\n---\n\nMetin.\n\nDoğrulama: oturum kaydı\nDurum: denenmedi\n')
        k3, g3 = h.not_coz(eski)
        self.assertNotIn("durum", k3)
        self.assertEqual(h.alanlari_bul(k3, g3), ("denenmedi", "oturum kaydı"))
        self.assertNotIn("durum:", h.not_metni({"id": "x", "baslik": "b", "durum": "", "dogrulama": ""}, "g"))

    def test_yol_ortam_degiskeniyle_degisir(self):
        try:
            with mock.patch.dict(os.environ, {"MAESTRO_CALISMA": "/srv/deneme/maestro"}):
                h.yollari_kur()
                self.assertEqual(h.DB, "/srv/deneme/maestro/hafiza/.dizin/hafiza.db")
                self.assertEqual(h.SKILLER, "/srv/deneme/maestro/.claude/skills")
            with mock.patch.dict(os.environ, {"HOME": "/home/kullanici", "USERPROFILE": "/home/kullanici"}, clear=True):
                h.yollari_kur()
                self.assertEqual(h.KOK, "/home/kullanici/maestro/hafiza")
        finally:
            h.yollari_kur()


# ---------------------------------------------------------------- soğuk katman: S3 ya da yerel klasör
class SogukKatman(Temel):
    def setUp(self):
        super().setUp()
        h.rclone = self._rclone
        ta.yalit(self), ta.ayarla()
        os.environ.pop("AWS_ACCESS_KEY_ID", None)

    def test_s3_kapaliyken_yerel_arsiv(self):
        with mock.patch("subprocess.run", side_effect=AssertionError("süreç açıldı")):
            i = self.ekle("Yerel kayıt", "yalnız bu cihazda durur")
            arsiv = os.path.join(h.KOK, ".arsiv", "notlar", i + ".md")
            self.assertTrue(os.path.isfile(arsiv))
            os.remove("%s/%s.md" % (h.ILIK, i))
            kod, out, err = self.cagir("oku", i)
            self.assertEqual(kod, 0, err)
            self.assertIn("yalnız bu cihazda durur", out)
            c = h.db()
            c.execute("DELETE FROM kayit"), c.execute("DELETE FROM ara")
            c.commit(), c.close()
            self.assertIn("1 kayıt", self.cagir("yeniden-kur")[1])
            self.assertEqual(self.kimlikler(self.ara("yerel kayıt")), [i])
            self.assertEqual(self.cagir("unut", "--id", i, "--onayla")[0], 0)
            self.assertFalse(os.path.exists(arsiv))

    def test_anahtar_var_kume_kapali_ya_da_eksikse_yazmaz(self):
        for ayarlar, ortam, aranan in (({}, {"AWS_ACCESS_KEY_ID": "x"}, "MAESTRO_KUMELER"), ({"MAESTRO_KUMELER": "s3"}, {}, "MAESTRO_S3_ENDPOINT")):
            with self.subTest(aranan), mock.patch.dict(os.environ, ortam):
                ta.ayarla(**ayarlar)
                kod, _, err = self.cagir("ekle", "--baslik", "x", "--metin", "y")
                self.assertEqual(kod, 1)
                self.assertIn(aranan, err)
        self.assertFalse(os.path.exists(os.path.join(h.KOK, ".arsiv")))

    def test_rclone_komutu_ayardan(self):
        ta.ayarla(MAESTRO_KUMELER="s3", MAESTRO_S3_ENDPOINT="https://s3.ornek.com", MAESTRO_S3_BUCKET="ornek-maestro", MAESTRO_S3_REGION="ornek-1")
        with mock.patch("subprocess.run") as run:
            run.return_value.returncode, run.return_value.stdout = 0, b"tamam"
            self.assertEqual(h.rclone("cat", h.S3 + "/x"), b"tamam")
        self.assertEqual(run.call_args[0][0], ["rclone", "--s3-provider", "Other", "--s3-env-auth", "--s3-endpoint", "https://s3.ornek.com", "--s3-region", "ornek-1",
                                               "--s3-acl", "private", "--s3-no-check-bucket", "-q", "cat", h.S3 + "/x"])

    def test_yanit_vermeyen_s3(self):
        """Yazma: kod 1, dizinde yarım kayıt kalmaz. Silme: kayıt silinmiş gibi gösterilmez. Zaten yoksa silme biter."""
        ta.ayarla(MAESTRO_KUMELER="s3", MAESTRO_S3_ENDPOINT="https://s3.ornek.com", MAESTRO_S3_BUCKET="ornek-maestro")
        cevap = {"kod": 0, "hata": b"", "liste": (0, b"")}

        def kos(k, **b):
            self.assertLessEqual(b["timeout"], 60)
            if cevap["kod"] == "sus":
                raise subprocess.TimeoutExpired(k, b["timeout"])
            kod, cikti = cevap["liste"] if "lsf" in k else (cevap["kod"], b"")
            return subprocess.CompletedProcess(k, kod, cikti, cevap["hata"])
        with mock.patch("subprocess.run", side_effect=kos):
            i = self.ekle("Kalan kayıt", "depo açıkken yazıldı")
            cevap.update(kod=1, hata=b"dial tcp: i/o timeout")
            kod, _, err = self.cagir("ekle", "--baslik", "Yeni kayıt", "--metin", "depo susarken yazıldı")
            self.assertEqual(kod, 1)
            self.assertIn("S3 hatası", err)
            self.assertEqual(self.kimlikler(self.ara("susarken")), [])
            # Silme: süre aşımı; "yok" deniyor ama liste de okunamıyor; "yok" deniyor ama dosya listede duruyor.
            yok = b"Failed to deletefile: x is a directory or doesn't exist"
            for durum in ({"kod": "sus"}, {"kod": 1, "hata": yok, "liste": (1, b"")}, {"kod": 1, "hata": yok, "liste": (0, i.encode() + b".md\n")}):
                cevap.update(durum)
                with self.subTest(durum):
                    kod, _, err = self.cagir("unut", "--id", i, "--onayla")
                    self.assertEqual(kod, 1)
                    self.assertIn("S3 hatası", err)
                    self.assertEqual(self.kimlikler(self.ara("kalan kayıt")), [i])
            # Okuma: yerel kopya yokken S3 hatası "bulunamadı" sayılmaz; gerçekten yoksa öyle denir.
            yerel = "%s/%s.md" % (h.ILIK, i)
            os.replace(yerel, yerel + ".yan")
            for liste, aranan in (((1, b""), "S3 hatası"), ((0, i.encode() + b".md\n"), "depoda duruyor"), ((0, b"baska.md\n"), "kayıt bulunamadı")):
                cevap.update(kod=1, hata=yok, liste=liste)
                with self.subTest(aranan):
                    kod, _, err = self.cagir("oku", i)
                    self.assertEqual(kod, 1)
                    self.assertIn(aranan, err)
            os.replace(yerel + ".yan", yerel)
            cevap.update(kod=1, hata=yok, liste=(0, b"baska.md\n"))
            self.assertEqual(self.cagir("unut", "--id", i, "--onayla")[0], 0)
            self.assertEqual(self.kimlikler(self.ara("kalan kayıt")), [])

    def test_yarida_kalan_silme(self):
        """İki kayıttan ikincisinin eki silinemiyor: ilki her yerden gider, ikincisi notuyla ve dizinde kalır; aynı komut bitirir."""
        ta.ayarla(MAESTRO_KUMELER="s3", MAESTRO_S3_ENDPOINT="https://s3.ornek.com", MAESTRO_S3_BUCKET="ornek-maestro")
        silinen, bozuk = [], [True]

        def kos(k, **b):
            if "deletefile" in k:
                if bozuk[0] and "/ham/" in k[-1]:
                    return subprocess.CompletedProcess(k, 1, b"", b"403 Forbidden")
                silinen.append(k[-1])
            return subprocess.CompletedProcess(k, 0, b"ek.pdf\n" if "lsf" in k else b"", b"")
        with mock.patch("subprocess.run", side_effect=kos):
            ilk, iki = self.ekle("Birinci kayıt", "eki yok"), self.ekle("İkinci kayıt", "eki var")
            c = h.db()
            c.execute("UPDATE kayit SET ham='ek.pdf' WHERE id=?", (iki,)), c.commit(), c.close()
            kod, _, err = self.cagir("unut", "--id", ilk, iki, "--onayla")
            self.assertEqual(kod, 1)
            self.assertIn("S3 hatası", err)
            self.assertEqual(self.kimlikler(self.ara("kayıt")), [iki])
            self.assertEqual([y.rsplit("/", 1)[1] for y in silinen], [ilk + ".md"])       # ikincinin notu duruyor
            katalog = h.oku_dosya(h.KATALOG)
            self.assertNotIn("Birinci kayıt", katalog)
            self.assertIn("İkinci kayıt", katalog)
            self.assertEqual(self.cagir("oku", iki)[0], 0)
            bozuk[0] = False
            self.assertEqual(self.cagir("unut", "--id", iki, "--onayla")[0], 0)
            self.assertEqual(self.kimlikler(self.ara("kayıt")), [])
            c = h.db()
            self.assertEqual([x[0] for x in c.execute("SELECT adet FROM silinen")], [1, 1])
            c.close()

    def test_katalog_yazilamazsa_silme_izi(self):
        """Katalog yazılamıyor: veritabanı yine temizlenir, hata görünür; aynı komut kataloğu da bitirir."""
        ilk = self.ekle("Zebraotu kaydı", "zebraotu bahçede")
        self.ekle("Kalan kayıt", "kalan")
        with mock.patch.object(h, "katalog_yaz", side_effect=OSError("disk dolu")), self.assertRaises(OSError):
            self.cagir("unut", "--id", ilk, "--onayla")
        with open(h.DB, "rb") as f:
            self.assertNotIn(b"zebraotu", f.read().lower())
        self.assertIn("Zebraotu", h.oku_dosya(h.KATALOG))
        self.assertEqual(self.cagir("unut", "--id", ilk, "--onayla")[0], 0)
        katalog = h.oku_dosya(h.KATALOG)
        self.assertNotIn("Zebraotu", katalog)
        self.assertIn("Kalan kayıt", katalog)

    def test_yarida_kalan_dizin_islemi(self):
        """Dizin ikinci kayıtta hata veriyor: ilki silinmiş, ikincisi dizinde ve katalogda bütün kalır; aynı komut bitirir."""
        ilk, iki = self.ekle("Birinci kayıt", "bir"), self.ekle("İkinci kayıt", "iki")
        c = h.db()
        c.execute("CREATE TRIGGER sina BEFORE UPDATE ON silinen WHEN OLD.adet=1 BEGIN SELECT RAISE(ABORT, 'sınama'); END"), c.commit(), c.close()
        with self.assertRaises(sqlite3.Error):
            self.cagir("unut", "--id", ilk, iki, "--onayla")
        self.assertEqual(self.kimlikler(self.ara("kayıt")), [iki])
        katalog = h.oku_dosya(h.KATALOG)
        self.assertNotIn("Birinci kayıt", katalog)
        self.assertIn("İkinci kayıt", katalog)
        c = h.db()
        c.execute("DROP TRIGGER sina"), c.commit(), c.close()
        self.assertEqual(self.cagir("unut", "--id", iki, "--onayla")[0], 0)
        self.assertEqual(self.kimlikler(self.ara("kayıt")), [])


# ---------------------------------------------------------------- arşivde arama
class Arama(Temel):
    def setUp(self):
        super().setUp()
        self.sensei = self.ekle("SENSEI'yi konuşturmak: cümle söyletme ve yüz", "SENSEI'ye cümle söyletmek için sensei-soyle.\n\n"
                                "Doğrulama: 2026-12-01 ekran belleği görüntüsü\nDurum: kismen", "--tur", "nasil", "--etiket", "sensei, yuz")
        self.busra = self.ekle("Büşra'nın PC: patronun eşinin Windows bilgisayarı", "Büşra Hanım'ın bilgisayarı, ajan adı Ofis.",
                               "--tur", "kisi", "--etiket", "busra, cihaz")
        self.el = self.ekle("El kontrolü (fare): kurulu ama denenmedi", "Açık avuç başlatır, işaret parmağı imleç.",
                            "--etiket", "el kontrol, masa", "--durum", "denenmedi")
        self.apk = self.ekle("Televizyona APK kurma deneyimi", "Kodi ve GeForce NOW kuruldu.", "--tur", "nasil", "--etiket", "tv, apk")
        self.marka = self.ekle("Şirket marka kiti: renkler, logo", "kontrol paneli eğitim konuşmacı yi el kamera ışığı", "--etiket", "sirket, marka")
        self.film = self.ekle("Televizyonda film açma: Netflix bağlantı yolları", "netflix.com/title adresi gönderilir.",
                              "--tur", "nasil", "--etiket", "tv, netflix")
        self.sinir = self.ekle("Televizyonda arama sınırları: Netflix araması sorunlu", "Netflix araması harf düşürür.",
                               "--etiket", "tv, netflix, sinir")

    def test_sensei_konustur_marka_kaydi_getirmez(self):
        out = self.ara("SENSEI'yi konuştur")
        self.assertEqual(self.kimlikler(out)[0], self.sensei)
        self.assertNotIn(self.marka, out)
        self.assertNotIn("Zayıf", out)

    def test_durak_sozcukleri_tam_eslesmeyi_bozmaz(self):
        out = self.ara("Sensei hakkında ne biliyorsun")
        self.assertEqual(self.kimlikler(out), [self.sensei])
        self.assertNotIn("Zayıf", out)

    def test_esim_busra_kaydini_bulur(self):
        self.assertEqual(self.kimlikler(self.ara("eşim"))[0], self.busra)
        self.assertEqual(self.kimlikler(self.ara("karımın bilgisayarı"))[0], self.busra)

    def test_kamera_el_kontrolunu_bulur(self):
        out = self.ara("kamera ile kontrol")
        self.assertIn(self.el, self.kimlikler(out))
        self.assertNotIn("Zayıf", out)
        self.assertEqual(self.kimlikler(self.ara("el kontrolü"))[0], self.el)

    def test_televizyona_uygulama_kur_apk_kaydini_bulur(self):
        out = self.ara("televizyona uygulama kur")
        self.assertEqual(self.kimlikler(out)[0], self.apk)
        self.assertNotIn("Zayıf", out)
        self.assertIn(self.apk, self.kimlikler(self.ara("tv")))

    def test_zayif_eslesme_isaretlenir_ve_nasil_kaydi_one_gelir(self):
        out = self.ara("netflix nasıl açılır")
        self.assertIn("Zayıf eşleşme", out)
        self.assertIn("hiç geçmeyen: açılır", out)
        self.assertIn("(zayıf eşleşme)", out)
        self.assertEqual(self.kimlikler(out)[0], self.film)

    def test_zayif_eslesmede_cok_geride_kalan_kayit_elenir(self):
        guclu = self.ekle("Wake-on-LAN (WoL) denemesi", "wol paketi gönderildi", "--etiket", "wol")
        uzak = self.ekle("Uzun ajan notu", " ".join(["ajan dosya aktarım kabuk görev"] * 40) + " bir yerde wol geçti")
        out = self.ara("wol uyanmadı")
        self.assertIn("Zayıf eşleşme", out)
        self.assertIn("hiç geçmeyen: uyanmadı", out)
        self.assertIn(guclu, out)
        self.assertNotIn(uzak, out)
        self.assertIn(uzak, self.ara("wol"))                              # tam eşleşmede eşik uygulanmaz

    def test_dususte_kisa_parcalar_alakasiz_kayit_getirmez(self):
        out = self.ara("zzz yi el")
        self.assertIn("kayıt bulunamadı", out)
        self.assertNotIn(self.marka, out)

    def test_durum_etiketi_gorunur(self):
        self.assertRegex(self.ara("SENSEI"), r"\| nasil · patron \| \[kısmen\] SENSEI'yi konuşturmak")
        self.assertIn("[denenmedi] El kontrolü", self.ara("el kontrolü"))
        self.assertNotIn("[", self.ara("Büşra").split("\n")[0].split("|")[3])

    def test_unut_sorgusu_zayif_eslesmeyi_belirtir(self):
        kod, out, _ = self.cagir("unut", "--sorgu", "netflix nasıl açılır")
        self.assertEqual(kod, 0)
        self.assertIn("Zayıf eşleşme", out)
        self.assertIn("silinecek", out)
        self.assertEqual(len(self.s3.notlar()), 7)


# ---------------------------------------------------------------- dosya ve skill kapsamı
class DosyaKapsami(Temel):
    def setUp(self):
        super().setUp()
        os.makedirs(h.KOK, exist_ok=True)
        h.yaz_dosya(h.KOK + "/altyapi.md", "# Altyapı haritası\n\nServisler burada.\n\n## Zabbix (izleme)\n\nGiriş metni.\n"
                    "- Salt okunur: maestro-zabbix problem\n\n## OPNsense (güvenlik duvarı)\n\n- maestro-api opnsense GET\n")
        h.yaz_dosya(h.KOK + "/INDEX.md", "- [Altyapı](altyapi.md): zabbix, opnsense\n")
        os.makedirs(h.SKILLER + "/tv", exist_ok=True)
        h.yaz_dosya(h.SKILLER + "/tv/SKILL.md", "---\nname: tv\ndescription: Patronun televizyonu. \"Netflix'i aç\", \"sesi kıs\" dediğinde kullan.\n"
                    "---\n\n# Televizyon\n\nAyrıntı.\n")
        self.kayit = self.ekle("Altyapı erişim haritası: Zabbix, OPNsense", "Erişimler hafiza/altyapi.md içinde.", "--etiket", "altyapi, zabbix")
        h.yaz_dosya(h.KATALOG, h.oku_dosya(h.KATALOG) + "\nzabbix opnsense netflix\n")

    def test_dosya_sonuclari_arsivden_sonra_ve_etiketli(self):
        out = self.ara("zabbix")
        self.assertIn("dosya: hafiza/altyapi.md, bölüm: Zabbix (izleme) (satır 5)", out)
        self.assertIn("(satır 5)\n    Salt okunur: maestro-zabbix problem", out)
        self.assertLess(out.index(self.kayit), out.index("dosya: hafiza/altyapi.md"))
        self.assertNotIn("KATALOG", out)
        self.assertNotIn("INDEX", out)

    def test_yalniz_dosyada_gecen_konu_bulunur(self):
        h.yaz_dosya(h.KOK + "/sistem.md", "# Sistem haritası\n\n- SENSEI: ekranlı Pi\n")
        out = self.ara("sensei")
        self.assertIn("arşivde kayıt yok", out)
        self.assertIn("dosya: hafiza/sistem.md, bölüm: Sistem haritası (satır 1)", out)
        self.assertNotIn("kayıt bulunamadı", out)

    def test_skill_aciklamasi_aranir(self):
        out = self.ara("Netflix'i aç")
        self.assertIn("skill: tv", out)
        self.assertIn("Netflix'i aç", out)

    def test_hicbir_yerde_yoksa_kayit_yok(self):
        self.assertIn("kayıt bulunamadı: kuantum", self.ara("kuantum"))


# ---------------------------------------------------------------- durum ve doğrulama alanları
class DurumAlanlari(Temel):
    def test_calisiyor_dogrulamasiz_reddedilir(self):
        kod, _, err = self.cagir("ekle", "--baslik", "TV açma", "--metin", "tv ac salon", "--durum", "calisiyor")
        self.assertEqual(kod, 1)
        self.assertIn("--dogrulama gerekli", err)
        self.assertEqual(self.s3.notlar(), {})
        kod, _, err = self.cagir("ekle", "--baslik", "TV açma", "--metin", "tv ac salon\n\nDurum: çalışıyor")
        self.assertEqual(kod, 1)
        self.assertIn("--dogrulama gerekli", err)

    def test_calisiyor_dogrulamayla_alan_olarak_yazilir(self):
        i = self.ekle("TV açma", "tv ac salon youtube", "--durum", "çalışıyor", "--dogrulama", "2026-12-01, Salon TV ekran görüntüsü")
        k, govde = h.not_coz(self.not_metni(i))
        self.assertEqual((k["durum"], k["dogrulama"]), ("calisiyor", "2026-12-01, Salon TV ekran görüntüsü"))
        self.assertEqual(govde.strip(), "tv ac salon youtube")
        self.assertIn("[çalışıyor] TV açma", self.ara("youtube"))

    def test_gecersiz_durum(self):
        kod, _, err = self.cagir("ekle", "--baslik", "x", "--metin", "y", "--durum", "belki")
        self.assertEqual(kod, 2)
        self.assertIn("calisiyor, kismen, denenmedi, bilgi", err)

    def test_alan_verilmezse_bugunku_bicim(self):
        i = self.ekle("Düz kayıt", "içerik")
        k, _ = h.not_coz(self.not_metni(i))
        self.assertEqual(set(k), {"id", "baslik", "tur", "ozet", "kaynak", "guven", "kaynak_turu", "olusturma", "guncelleme"})
        self.assertEqual(k["kaynak_turu"], "patron_soyledi", "varsayılan sohbet + patron → patron_soyledi")
        self.assertNotIn("[", self.ara("Düz").split("\n")[0].split("|")[3])

    def test_eski_usul_satirlar_metinde_kalir_ve_alan_sayilir(self):
        i = self.ekle("Eski usul", "içerik\n\nDoğrulama: 2026-12-01 oturum kaydı\nDurum: denenmedi")
        k, govde = h.not_coz(self.not_metni(i))
        self.assertEqual((k["durum"], k["dogrulama"]), ("denenmedi", "2026-12-01 oturum kaydı"))
        self.assertTrue(govde.rstrip().endswith("Durum: denenmedi"))

    def test_durum_sayimi(self):
        self.ekle("A", "a", "--durum", "kismen")
        self.ekle("B", "b")
        kod, out, _ = self.cagir("durum")
        self.assertIn("kısmen 1", out)
        self.assertIn("belirtilmemiş 1", out)


# ---------------------------------------------------------------- geçmiş
class Gecmis(Temel):
    def test_guncelle_eski_metni_onceki_bolumune_tasir_en_cok_uc(self):
        i = self.ekle("Sürümlü", "birinci sürüm")
        for n in ("ikinci", "üçüncü", "dördüncü", "beşinci"):
            kod, _, err = self.cagir("guncelle", i, "--metin", n + " sürüm")
            self.assertEqual(kod, 0, err)
        _, govde = h.not_coz(self.not_metni(i))
        self.assertTrue(govde.startswith("beşinci sürüm"))
        self.assertEqual(len(h.ONCEKI.findall(govde)), 3)
        simdiki, gecmis = h.gecmis_ayir(govde)
        self.assertEqual([m for _, m in gecmis], ["dördüncü sürüm", "üçüncü sürüm", "ikinci sürüm"])
        self.assertNotIn("birinci", govde)
        self.cagir("guncelle", i, "--metin", "beşinci sürüm")            # aynı metin yeni geçmiş açmaz
        self.assertEqual(len(h.ONCEKI.findall(h.not_coz(self.not_metni(i))[1])), 3)
        self.cagir("guncelle", i, "--metin", "altıncı sürüm\n\n## Önceki (uydurma)\n\nelle yazılmış")   # geçmişi araç yönetir
        _, g = h.gecmis_ayir(h.not_coz(self.not_metni(i))[1])
        self.assertEqual([m for _, m in g], ["beşinci sürüm", "dördüncü sürüm", "üçüncü sürüm"])

    def test_k13_onceki_surum_aramada_eslesmez(self):
        """2026-12-02 sınaması (K13): yanlış ad düzeltilince eski ad "## Önceki" bölümünden aramada eşleşiyordu. Aramaya yalnız
        şimdiki metin girer; önceki sürüm notta kalır."""
        i = self.ekle("Patronun çocukları", "Çocuklar: Ela Mert Var", "--ozet", "Patronun çocuklarının adları")
        kod, _, err = self.cagir("guncelle", i, "--metin", "Çocuklar: Çınar ve Defne")
        self.assertEqual(kod, 0, err)
        self.assertIn("Mert", h.not_coz(self.not_metni(i))[1], "eski metin notta kalır")
        _, out, _ = self.cagir("ara", "mert")
        self.assertNotIn(i, out)
        _, out, _ = self.cagir("ara", "çınar")
        self.assertIn(i, out)

    def test_metin_dosyadan(self):
        """2026-12-02 sınaması (H5): heredoc'lu komut onay kartı çıkarıyordu; içerik Write ile yazılan dosyadan verilir."""
        yol = os.path.join(self.tmp, "gecici-not.md")
        with open(yol, "w", encoding="utf-8") as f:
            f.write("Dosyadan gelen içerik: Salon TV Vizyon V55")
        kod, out, err = self.cagir("ekle", "--baslik", "Dosyalı", "--metin-dosya", yol)
        self.assertEqual(kod, 0, err)
        i = re.search(r"kaydedildi: (\S+)", out).group(1)
        self.assertIn("Vizyon V55", h.not_coz(self.not_metni(i))[1])
        with open(yol, "w", encoding="utf-8") as f:
            f.write("Güncel içerik: Fire TV")
        kod, _, err = self.cagir("guncelle", i, "--metin-dosya", yol)
        self.assertEqual(kod, 0, err)
        self.assertTrue(h.not_coz(self.not_metni(i))[1].startswith("Güncel içerik"))
        kod, _, err = self.cagir("ekle", "--baslik", "Yok", "--metin-dosya", os.path.join(self.tmp, "yok.md"))
        self.assertEqual(kod, 1)
        self.assertIn("--metin-dosya okunamadı", err)

    def test_metinsiz_guncelleme_gecmis_acmaz(self):
        i = self.ekle("Alan", "metin")
        self.cagir("guncelle", i, "--ozet", "yeni özet")
        k, govde = h.not_coz(self.not_metni(i))
        self.assertEqual((k["ozet"], govde.strip()), ("yeni özet", "metin"))

    def test_durum_korunur_ve_yenilenir(self):
        i = self.ekle("Deneme", "ilk deneme", "--durum", "kismen", "--dogrulama", "2026-12-01 kabukta")
        kod, out, _ = self.cagir("guncelle", i, "--metin", "ikinci deneme")
        self.assertEqual(kod, 0)
        self.assertIn("korundu", out)
        self.assertEqual(h.not_coz(self.not_metni(i))[0]["durum"], "kismen")
        kod, _, err = self.cagir("guncelle", i, "--durum", "calisiyor")
        self.assertEqual(kod, 1)
        self.assertIn("--dogrulama gerekli", err)
        kod, _, _ = self.cagir("guncelle", i, "--durum", "calisiyor", "--dogrulama", "2026-12-02 gerçek cihazda")
        self.assertEqual(kod, 0)
        self.assertIn("[çalışıyor] Deneme", self.ara("deneme"))

    def test_eski_usul_kaydin_durumu_gecmise_tasininca_alana_gecer(self):
        i = self.ekle("Eski", "eski metin\n\nDoğrulama: oturum kaydı\nDurum: kismen")
        k, _ = h.not_coz(self.not_metni(i))
        k.pop("durum"), k.pop("dogrulama")                                # yükseltmeden önce yazılmış not gibi
        self.s3.d["%s/notlar/%s.md" % (h.S3, i)] = h.not_metni(k, "eski metin\n\nDoğrulama: oturum kaydı\nDurum: kismen").encode()
        os.remove("%s/%s.md" % (h.ILIK, i))
        self.cagir("guncelle", i, "--metin", "yeni metin")
        k, govde = h.not_coz(self.not_metni(i))
        self.assertEqual((k["durum"], k["dogrulama"]), ("kismen", "oturum kaydı"))
        self.cagir("guncelle", i, "--metin", "en yeni\n\nDurum: denenmedi")
        self.assertIn("[denenmedi] Eski", self.ara("eski"))


# ---------------------------------------------------------------- eski dizinin yükseltilmesi
class Yukseltme(Temel):
    def test_eski_dizin_yerinde_veri_kaybetmeden_yukselir(self):
        os.makedirs(h.ILIK, exist_ok=True)
        c = sqlite3.connect(h.DB)
        c.executescript(ESKI_SEMA)
        notlar = {"20261201-yerel-111111": "yerel kopyası olan kayıt\n\nDoğrulama: 2026-12-01 ekranla\nDurum: kismen",
                  "20261201-s3te-222222": "yalnız S3'te duran kayıt\n\nDurum: denenmedi",
                  "20261201-bos-333333": "hiçbir yerde notu olmayan kayıt"}
        for i, govde in notlar.items():
            k = {"id": i, "baslik": "Kayıt " + i[9:14], "tur": "bilgi", "etiketler": "deneme", "ozet": "özet", "olusturma": "2026-12-01 03:29"}
            c.execute("INSERT INTO kayit(id,baslik,tur,etiketler,ozet,kaynak,guven,olusturma,guncelleme,ham,boyut,erisim) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                      (i, k["baslik"], "bilgi", "deneme", "özet", "sistem", "patron", k["olusturma"], k["olusturma"], "", len(govde), 5))
            c.execute("INSERT INTO ara VALUES(?,?,?,?,?)", (i, h.katla(k["baslik"]), "deneme", "ozet", h.katla(govde)))
            if "yerel" in i:
                h.yaz_dosya("%s/%s.md" % (h.ILIK, i), h.not_metni(k, govde))
            elif "s3te" in i:
                self.s3.d["%s/notlar/%s.md" % (h.S3, i)] = h.not_metni(k, govde).encode()
        c.commit()
        c.close()
        err = io.StringIO()
        with contextlib.redirect_stderr(err), mock.patch.dict(os.environ, AWS_ACCESS_KEY_ID="x"):   # kimlikli komut
            c = h.db()
        self.assertIn("20261201-bos-333333 notu okunamadı", err.getvalue())
        self.assertTrue({"durum", "dogrulama"} <= {r[1] for r in c.execute("PRAGMA table_info(kayit)")})
        self.assertEqual(dict(c.execute("SELECT id, durum FROM kayit")), {"20261201-yerel-111111": "kismen", "20261201-s3te-222222": "denenmedi",
                                                                          "20261201-bos-333333": ""})
        self.assertEqual(c.execute("SELECT dogrulama, erisim FROM kayit WHERE id='20261201-yerel-111111'").fetchone(), ("2026-12-01 ekranla", 5))
        self.assertEqual([r[0] for r in h.bul(c, "yalnız S3'te duran", 5)], ["20261201-s3te-222222"])
        c.close()
        out = self.ara("kayıt")
        self.assertIn("[kısmen] Kayıt yerel", out)
        self.assertEqual(len(self.kimlikler(out)), 3)
        with contextlib.redirect_stderr(io.StringIO()) as err2:
            h.db().close()                                                 # ikinci açılış bir şey yapmaz
        self.assertEqual(err2.getvalue(), "")


if __name__ == "__main__":
    unittest.main()
