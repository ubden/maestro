# -*- coding: utf-8 -*-
"""SENSEI köprüsü sınamaları: sensei_kopru.py ve sunucu/pi/bin/maestro-sensei-zaman, maestro-sensei-duyur, maestro-sensei-kip.

Denetim, SENSEI ajanının seçimi, uzak komutun biçimi, kabuk enjeksiyonu ve arayüz uyumu. Enjeksiyon sınaması uzak komutu
GERÇEK bir POSIX kabuğunda (`sh -c`, SENSEI'deki ajanın yaptığı gibi) sahte `sensei-zaman` / `sensei-duyur` / `sensei-kip`
ile çalıştırır: argümanlar birebir gelmeli, hiçbir parçası komut olarak çalışmamalı. Arayüz sınaması (SENSEI deposu
varsa: SENSEI_DEPO ya da ../../../../../sensei) sahtenin kaydettiği argümanları SENSEI'nin GERÇEK ayrıştırıcılarından
(sensei/zaman/__main__.py, sensei/duyuru.py, sensei/kip.py) geçirir; SENSEI deposuna yazılmaz.

Çalıştırma:  python -m unittest test_sensei_kopru -v   (sunucu/pi/lib içinde)
"""
import contextlib
import importlib.machinery
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

BURA = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BURA)
import sensei_kopru as sk  # noqa: E402


def _yukle(ad):
    yol = os.path.join(BURA, "..", "bin", ad)
    y = importlib.machinery.SourceFileLoader(ad.replace("-", "_"), yol)
    m = importlib.util.module_from_spec(importlib.util.spec_from_loader(ad.replace("-", "_"), y))
    y.exec_module(m)
    return m


mz = _yukle("maestro-sensei-zaman")
md = _yukle("maestro-sensei-duyur")
mk = _yukle("maestro-sensei-kip")
ma = _yukle("maestro-sensei-ayar")

SENSEI = "aj_000000000003"
LISTE = [{"id": "aj_000000000001", "ad": "Ana PC", "durum": "etkin"}, {"id": SENSEI, "ad": "SENSEI", "durum": "etkin"},
         {"id": "aj_cccccccccccc", "ad": "SENSEI Eski", "durum": "etkin"}]
ZARARLI = [
    '"; rm -rf ~; echo "',
    "'; rm -rf ~; echo '",
    "$(touch KANARYA)",
    "`touch KANARYA`",
    "${HOME} $USER $(id) && touch KANARYA || touch KANARYA",
    "Sensei'nin \"çift\" tırnağı \\ ters bölü; | > KANARYA < /etc/passwd & * ? [a-z] ~ !",
    "-n --durum hata -- --zorla",
    "' \"$(touch KANARYA)\" '",
]
KISA = [z for z in ZARARLI if len(z) <= 40] + ["çay ' \" $x", "--json", "-5"]
TURKCE = ["Merhaba, ben Sensei. Maestro’nun ekranıyım!", "ç ğ ı ö ş ü İ 🎉"]
SENSEI_DEPO = os.environ.get("SENSEI_DEPO") or os.path.normpath(os.path.join(BURA, "..", "..", "..", "..", "..", "sensei"))


def ayrisir(mod, *arg):
    """Modülün ayrıştırıcısı + uzak komut kurucusu; argparse'ın stderr gürültüsü yutulur."""
    with contextlib.redirect_stderr(io.StringIO()):
        a = mod.ayristirici().parse_args(list(arg))
    return mod.uzak_komut(a)


class Denetim(unittest.TestCase):
    def test_metin_ve_b64(self):
        self.assertEqual(sk.metin_denetle("  çay  ", 40), "çay")
        self.assertEqual(sk.metin_denetle("", 40, bos_olur=True), "")
        for kotu in ("iki\nsatır", "sekme\tvar", "cr\r", "nul\x00", "yön‮ters", "ayırıcı ", "x" * 41, "", "   "):
            with self.subTest(kotu=repr(kotu[:12])):
                with self.assertRaises(sk.Hata) as h:
                    sk.metin_denetle(kotu, 40)
                self.assertEqual(h.exception.kod, 2)
        b = sk.b64_arg("a'b")
        self.assertRegex(b, r"^\"\$\(printf %s '[A-Za-z0-9+/=]+' \| base64 -d\)\"$")
        self.assertTrue(sk.secenek("--etiket", "x").startswith("--etiket=\"$(printf %s '"))
        with self.assertRaises(sk.Hata):
            sk.secenek("--x;rm", "x")

    def test_tam_sayi(self):
        self.assertEqual(sk.tam_sayi("90", "--sure", 1, 1440), "90")
        self.assertEqual(sk.tam_sayi("007", "--sure", 1, 1440), "7")
        for kotu in ("1.5", "1,5", "0", "1441", "-3", "1e3", "", "9;ls"):
            with self.subTest(kotu=kotu):
                with self.assertRaises(sk.Hata):
                    sk.tam_sayi(kotu, "--sure", 1, 1440)

    def test_sensei_secimi(self):
        self.assertEqual(sk.sensei_ajani(LISTE), SENSEI, "adı tam SENSEI olan; 'SENSEI Eski' değil")
        with self.assertRaises(sk.Hata) as h:
            sk.sensei_ajani([a for a in LISTE if a["id"] != SENSEI])
        self.assertEqual(h.exception.kod, 72)
        with self.assertRaises(sk.Hata):
            sk.sensei_ajani(LISTE + [{"id": "aj_dddddddddddd", "ad": "sensei", "durum": "etkin"}])
        with self.assertRaises(sk.Hata):
            sk.sensei_ajani([dict(a, durum="iptal") if a["id"] == SENSEI else a for a in LISTE])
        self.assertEqual(sk.sensei_ajani(LISTE, "aj_cccccccccccc"), "aj_cccccccccccc", "ayarla kimlik")

    def test_zaman_alanlari(self):
        for s in ("10 dakika", "1 saat 30 dk", "yarım saat", "1,5 saat", "10dk", "90 sn", "1sa30dk", "on beş dakika"):
            self.assertEqual(mz.sure_denetle(s), s)
        for s in ("10; rm", "$(id)", "10'dk", "x" * 41, "10\ndk", "-5", "10 dk & ls"):
            with self.subTest(s=s):
                with self.assertRaises(sk.Hata):
                    mz.sure_denetle(s)
        self.assertEqual(mz.saat_denetle("7:00"), "07:00")
        self.assertEqual(mz.saat_denetle("18.30"), "18:30")
        self.assertEqual(mz.saat_denetle("07:05", yarin=True), "yarın 07:05")
        for s in ("24:00", "7", "07:60", "7:5", "07:00; ls", "sabah 7", "", None):
            with self.subTest(s=s):
                with self.assertRaises(sk.Hata):
                    mz.saat_denetle(s)
        self.assertEqual(mz.kimlik_denetle("3"), "3")
        self.assertEqual(mz.kimlik_denetle("#012"), "12")
        self.assertEqual(mz.kimlik_denetle("Hepsi"), "hepsi")
        for s in ("1;2", "-1", "1234567", "x", ""):
            with self.subTest(s=s):
                with self.assertRaises(sk.Hata):
                    mz.kimlik_denetle(s)

    def test_uzak_komut_bicimi(self):
        self.assertEqual(ayrisir(mz, "liste"), ("sensei-zaman liste --json", 30))
        self.assertEqual(ayrisir(mz, "sustur")[0], "sensei-zaman sustur --json")
        self.assertEqual(ayrisir(mz, "iptal", "hepsi")[0], "sensei-zaman iptal hepsi --json")
        self.assertEqual(ayrisir(mz, "iptal", "#7")[0], "sensei-zaman iptal 7 --json")
        k = ayrisir(mz, "kur", "--sure", "10 dakika")[0]
        self.assertTrue(k.startswith("sensei-zaman kur --sure=\"$(printf %s '"), k)
        self.assertTrue(k.endswith(" --olusturan maestro --json"), k)
        self.assertNotIn("--etiket", k, "boş etiket gönderilmez")
        k = ayrisir(mz, "alarm", "--saat", "07:00", "--tekrar", "hafta_ici")[0]
        self.assertIn(" --tekrar hafta_ici ", k)
        self.assertEqual(ayrisir(mk, "sessiz", "--sure", "90")[0], "sensei-kip sessiz --sure 90 --json")
        self.assertEqual(ayrisir(mk, "normal")[0], "sensei-kip normal --json")
        self.assertEqual(ayrisir(mk, "durum")[0], "sensei-kip durum --json")
        # 2026-12-03 gece: SENSEI'nin dinleme penceresi ve mikrofon duyarlılığı
        self.assertEqual(ayrisir(ma, "pencere", "40")[0], "sensei-ayar pencere 40 --json")
        self.assertEqual(ayrisir(ma, "duyarlilik", "Yüksek")[0], "sensei-ayar duyarlilik yuksek --json")
        self.assertEqual(ayrisir(ma, "durum")[0], "sensei-ayar durum --json")
        for arg in (("pencere",), ("pencere", "45"), ("pencere", "40;rm -rf ~"), ("duyarlilik", "cok"), ("durum", "x")):
            with self.subTest(arg=arg):
                with self.assertRaises(sk.Hata) as h:
                    ayrisir(ma, *arg)
                self.assertEqual(h.exception.kod, 2)
        # 2026-12-03: evin nöbet kipi SENSEI'de
        self.assertEqual(ayrisir(mk, "nobet", "kapali", "--ttl", "2700")[0], "sensei-kip nobet kapali --ttl 2700 --json")
        self.assertEqual(ayrisir(mk, "nobet", "durum")[0], "sensei-kip nobet durum --json")
        k = ayrisir(mk, "nobet", "acik", "--bas", "1796240000", "--olay", "3", "--son", "1796241000.7", "--ttl", "180")[0]
        self.assertEqual(k, "sensei-kip nobet acik --bas 1796240000 --olay 3 --son 1796241000 --ttl 180 --json")
        k = ayrisir(mk, "nobet", "duraklatildi", "--neden", "televizyonun ekranı kapandı")[0]
        self.assertIn(" --neden=\"$(printf %s '", k)
        for arg in (("nobet",), ("nobet", "acik", "--bas", "123"), ("nobet", "acik", "--olay", "-1"),
                    ("nobet", "acik", "--ttl", "5"), ("nobet", "durum", "--olay", "1"), ("sessiz", "--olay", "1"),
                    ("nobet", "acik", "--neden", "a\nb"), ("nobet", "acik", "--sure", "5")):
            with self.subTest(arg=arg):
                with self.assertRaises(sk.Hata) as h:
                    ayrisir(mk, *arg)
                self.assertEqual(h.exception.kod, 2)
        k = ayrisir(md, "metin", "--siddet", "kritik", "--kaynak", "zabbix")[0]
        self.assertTrue(k.startswith("sensei-duyur --siddet kritik --kaynak zabbix --json -- \"$(printf %s '"), k)
        self.assertEqual(ayrisir(md, "metin", "--siddet", "bilgi", "--sure", "8")[0].split(" -- ")[0],
                         "sensei-duyur --siddet bilgi --sure 8 --json")
        for mod, arg in ((mk, ("normal", "--sure", "5")), (mk, ("sessiz", "--sure", "0")), (mk, ("sessiz", "--sure", "1.5")),
                         (md, ("x" * 401, "--siddet", "bilgi")), (md, ("a b", "--siddet", "bilgi")),
                         (md, ("x", "--siddet", "bilgi", "--kaynak", "Zabbix")), (md, ("x", "--siddet", "bilgi", "--sure", "2")),
                         (mz, ("hatirlat", "--sure", "5dk", "--yarin")), (mz, ("kur", "--sure", "5", "--etiket", "a\nb"))):
            with self.subTest(arg=arg):
                with self.assertRaises(sk.Hata) as h:
                    ayrisir(mod, *arg)
                self.assertEqual(h.exception.kod, 2)


@unittest.skipUnless(shutil.which("sh") and shutil.which("base64"), "POSIX sh ve base64 gerekli")
class KabukEnjeksiyonu(unittest.TestCase):
    """Uzak komut gerçek sh'de, sahte SENSEI komutlarıyla: argümanlar NUL ayrımlı dosyaya yazılır (Windows'ta yerel
    ikiliye geçerken yol/kodlama dönüşümü olmasın diye dosyadan okunur)."""

    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="sensei-kopru-")
        self.addCleanup(shutil.rmtree, self.d, ignore_errors=True)
        self.kayit = os.path.join(self.d, "arg.bin")
        for ad in ("sensei-zaman", "sensei-duyur", "sensei-kip", "sensei-ayar"):
            yol = os.path.join(self.d, ad)
            with open(yol, "w", encoding="utf-8", newline="\n") as f:
                f.write('#!/bin/sh\nprintf \'%s\\000\' "$(basename "$0")" "$@" > "$KAYIT"\n')
            os.chmod(yol, 0o755)

    def sh(self, komut):
        if os.path.exists(self.kayit):
            os.remove(self.kayit)
        ortam = dict(os.environ, PATH=self.d + os.pathsep + os.environ.get("PATH", ""), LC_ALL="C.UTF-8",
                     KAYIT=self.kayit.replace("\\", "/"), MSYS_NO_PATHCONV="1", MSYS2_ARG_CONV_EXCL="*")
        r = subprocess.run([shutil.which("sh"), "-c", komut], capture_output=True, cwd=self.d, env=ortam, timeout=20)
        self.assertEqual(r.returncode, 0, r.stderr.decode("utf-8", "replace"))
        self.assertFalse(os.path.exists(os.path.join(self.d, "KANARYA")), "metin komut olarak çalışmamalı")
        with open(self.kayit, "rb") as f:
            return f.read().decode("utf-8").split("\0")[:-1]

    def test_zaman_etiket_ve_sure(self):
        for z in KISA + TURKCE[1:]:
            with self.subTest(z=z[:20]):
                e = sk.metin_denetle(z, 40, bos_olur=True)
                self.assertEqual(self.sh(ayrisir(mz, "kur", "--sure", "10 dakika", "--etiket=" + z)[0]),
                                 ["sensei-zaman", "kur", "--sure=10 dakika", "--etiket=" + e, "--olusturan", "maestro", "--json"])
                self.assertEqual(self.sh(ayrisir(mz, "alarm", "--saat", "7:00", "--yarin", "--tekrar", "hafta_ici", "--etiket=" + z)[0]),
                                 ["sensei-zaman", "alarm", "--saat=yarın 07:00", "--tekrar", "hafta_ici", "--etiket=" + e,
                                  "--olusturan", "maestro", "--json"])
                self.assertEqual(self.sh(ayrisir(mz, "hatirlat", "--sure", "1 saat 30 dk", "--etiket=" + z)[0]),
                                 ["sensei-zaman", "hatirlat", "--sure=1 saat 30 dk", "--etiket=" + e, "--olusturan", "maestro", "--json"])
        self.assertEqual(self.sh(ayrisir(mz, "iptal", "12")[0]), ["sensei-zaman", "iptal", "12", "--json"])

    def test_duyur_metni_birebir(self):
        for z in ZARARLI + TURKCE + ["-5 derece, patron.", "--json"]:
            with self.subTest(z=z[:20]):
                m = md.metin_denetle(z)
                self.assertEqual(self.sh(ayrisir(md, "--siddet", "uyari", "--kaynak", "zabbix", "--", z)[0]),
                                 ["sensei-duyur", "--siddet", "uyari", "--kaynak", "zabbix", "--json", "--", m])

    def test_ayar(self):
        self.assertEqual(self.sh(ayrisir(ma, "pencere", "60")[0]), ["sensei-ayar", "pencere", "60", "--json"])
        self.assertEqual(self.sh(ayrisir(ma, "duyarlilik", "dusuk")[0]), ["sensei-ayar", "duyarlilik", "dusuk", "--json"])

    def test_kip(self):
        self.assertEqual(self.sh(ayrisir(mk, "sessiz", "--sure", "90")[0]), ["sensei-kip", "sessiz", "--sure", "90", "--json"])
        self.assertEqual(self.sh(ayrisir(mk, "normal")[0]), ["sensei-kip", "normal", "--json"])
        neden = "kamera hata verdi ($(rm -rf ~); `x` 'y')"
        self.assertEqual(self.sh(ayrisir(mk, "nobet", "duraklatildi", "--neden", neden)[0]),
                         ["sensei-kip", "nobet", "duraklatildi", "--neden=" + neden, "--json"])

    @unittest.skipUnless(os.path.isfile(os.path.join(SENSEI_DEPO, "sensei", "zaman", "__main__.py")), "SENSEI deposu yok")
    def test_arayuz_sensei_ayristiricilari(self):
        """Sahtenin kaydettiği argümanlar SENSEI'nin GERÇEK ayrıştırıcılarından geçer (alanlar beklenen değerlerde)."""
        sys.path.insert(0, SENSEI_DEPO)
        try:
            import sensei.zaman.__main__ as z
            import sensei.duyuru as du
            import sensei.kip as ki
        finally:
            sys.path.remove(SENSEI_DEPO)
        with contextlib.redirect_stderr(io.StringIO()):
            a = z._ayristirici().parse_args(self.sh(ayrisir(mz, "kur", "--sure", "10 dakika", "--etiket", "-n --json")[0])[1:])
            self.assertEqual(z.istek(a), {"islem": "kur", "sure_sn": 600.0, "etiket": "-n --json", "kacirma": None, "olusturan": "maestro"})
            self.assertTrue(a.json)
            a = z._ayristirici().parse_args(self.sh(ayrisir(mz, "alarm", "--saat", "07:30", "--yarin", "--tekrar", "hafta_ici",
                                                            "--etiket", "uyandırma")[0])[1:])
            i = z.istek(a)
            self.assertEqual((i["saat"], i["dakika"], i["gun"], i["tekrar"], i["etiket"]), (7, 30, 1, "hafta_ici", "uyandırma"))
            a = z._ayristirici().parse_args(self.sh(ayrisir(mz, "hatirlat", "--saat", "18:00", "--etiket", "ilaç")[0])[1:])
            i = z.istek(a)
            self.assertEqual((i["tur"], i["saat"], i["gun"]), ("hatirlatma", 18, 0))
            a = z._ayristirici().parse_args(self.sh(ayrisir(mz, "iptal", "hepsi")[0])[1:])
            self.assertEqual(z.istek(a), {"islem": "iptal", "hepsi": True})
            for x in ("liste", "sustur"):
                a = z._ayristirici().parse_args(self.sh(ayrisir(mz, x)[0])[1:])
                self.assertEqual(z.istek(a), {"islem": x})
            for metin in ("-5 derece, patron.", ZARARLI[5]):
                a = du._ayristirici().parse_args(self.sh(ayrisir(md, "--siddet", "kritik", "--sure", "8",
                                                                 "--kaynak", "zabbix", "--", metin)[0])[1:])
                d = du.dogrula(a.metin, a.siddet, a.sure, a.kaynak)
                self.assertEqual(d, {"metin": metin, "siddet": "kritik", "sure": None, "kaynak": "zabbix"})
                self.assertTrue(a.json)
            a = ki._ayristirici().parse_args(self.sh(ayrisir(mk, "sessiz", "--sure", "480")[0])[1:])
            self.assertEqual(ki.dogrula(a.islem, ki.sure_dk_coz(a.sure)), {"islem": "sessiz", "sure_dk": 480.0})


class Akis(unittest.TestCase):
    def calistir(self, mod, *arg, liste=LISTE, kod=0, out=b"", err=b""):
        cagri = []

        def calistir(komut, **k):
            cagri.append(komut)
            if komut[1:3] == ["liste", "--json"]:
                return subprocess.CompletedProcess(komut, 0, json.dumps(liste).encode(), b"")
            return subprocess.CompletedProcess(komut, kod, out, err)
        o, e = io.StringIO(), io.StringIO()
        with contextlib.redirect_stderr(io.StringIO()):
            sonuc = mod.ana(list(arg), calistir=calistir, cikis=o, hata_cikis=e)
        return sonuc, cagri, o.getvalue(), e.getvalue()

    def test_yalniz_senseiye_ve_cikti_gecer(self):
        satir = b'{"liste":[{"id":3,"tur":"zamanlayici","etiket":"\xc3\xa7ay","kalan_sn":42}],"tamam":true,"kod":0}\n'
        kod, cagri, o, _ = self.calistir(mz, "liste", out=satir)
        self.assertEqual(kod, 0)
        self.assertEqual(cagri[-1], [sk.maestro_ajan(), "calistir", "--ajan", SENSEI, "--kabuk", "sh", "--zaman-asimi", "30", "--",
                                     "sensei-zaman liste --json"])
        self.assertEqual(json.loads(o)["liste"][0]["etiket"], "çay")
        for mod, arg in ((md, ("x", "--siddet", "bilgi")), (mk, ("durum",)), (mz, ("kur", "--sure", "5 dk"))):
            kod, cagri, _, _ = self.calistir(mod, *arg)
            self.assertEqual(kod, 0)
            self.assertEqual(len(cagri), 2)
            for c in cagri:
                self.assertNotIn("--merkez", c)
                self.assertNotIn("--veri", c)

    def test_cikis_kodlari(self):
        self.assertEqual(self.calistir(mz, "iptal", "9", kod=5, out=b'{"tamam":false,"hata":"yok","kod":5}\n')[0], 5)
        self.assertEqual(self.calistir(md, "x", "--siddet", "bilgi", kod=74, err=b"ajan \xc3\xa7evrimd\xc4\xb1\xc5\x9f\xc4\xb1\n")[0], 74)
        self.assertEqual(self.calistir(mk, "durum", kod=3)[0], 3)
        kod, cagri, _, e = self.calistir(mz, "liste", liste=[])
        self.assertEqual((kod, len(cagri)), (72, 1), "SENSEI yoksa komut gönderilmez")
        self.assertIn("SENSEI ajanı bulunamadı", e)

    def test_dene_yeniden_dener(self):
        """2026-12-11: SENSEI Wi-Fi'si yarı açıkken ilk deneme 76 (zaman aşımı) döner; --dene 2 ikinciyi dener."""
        kodlar = [76, 0]
        cagri, uyku = [], []

        def calistir(komut, **k):
            cagri.append(komut)
            if komut[1:3] == ["liste", "--json"]:
                return subprocess.CompletedProcess(komut, 0, json.dumps(LISTE).encode(), b"")
            return subprocess.CompletedProcess(komut, kodlar.pop(0), b'{"tamam":true}\n', b"")
        o, e = io.StringIO(), io.StringIO()
        kod = sk.uzakta("sensei-kip normal --json", 15, "sensei-kip", calistir=calistir, cikis=o, hata_cikis=e, dene=2,
                        uyu=uyku.append)
        self.assertEqual(kod, 0)
        self.assertEqual(uyku, [sk.YENIDEN_BEKLE_SN])
        self.assertEqual(len([c for c in cagri if c[1] == "calistir"]), 2)
        self.assertIn("yeniden deneniyor (2/2)", e.getvalue())
        # varsayılan (dene=1) ve kalıcı hata (3: ekran servisi yok) yeniden denenmez
        for dene, ilk in ((1, 76), (3, 3)):
            kodlar[:] = [ilk, 0, 0]
            cagri.clear()
            uyku.clear()
            kod = sk.uzakta("x", 30, "sensei-kip", calistir=calistir, cikis=io.StringIO(), hata_cikis=io.StringIO(), dene=dene,
                            uyu=uyku.append)
            self.assertEqual((kod, uyku), (ilk, []))
        # üç denemenin üçü de çevrimdışı: son kod döner
        kodlar[:] = [74, 74, 74]
        uyku.clear()
        kod = sk.uzakta("x", 15, "sensei-kip", calistir=calistir, cikis=io.StringIO(), hata_cikis=io.StringIO(), dene=3,
                        uyu=uyku.append)
        self.assertEqual((kod, len(uyku)), (74, 2))

    def test_kip_dene_secenegi(self):
        self.assertEqual(ayrisir(mk, "normal")[1], 30)
        self.assertEqual(ayrisir(mk, "normal", "--dene", "2"), ("sensei-kip normal --json", 15))
        self.assertEqual(ayrisir(mk, "normal", "--dene", "1")[1], 30)
        kod, cagri, o, _ = self.calistir(mk, "--kuru", "normal", "--dene", "2")
        self.assertEqual((kod, cagri), (0, []))
        self.assertIn("15 sn × 2 deneme", o)
        for kotu in ("0", "4", "2;id", "x"):
            with self.subTest(kotu=kotu):
                kod, cagri, _, _ = self.calistir(mk, "normal", "--dene", kotu)
                self.assertEqual((kod, cagri), (2, []))

    def test_uzakta_komut_yok(self):
        for mod, arg, ad in ((mz, ("liste",), "sensei-zaman"), (md, ("x", "--siddet", "bilgi"), "sensei-duyur"),
                             (mk, ("durum",), "sensei-kip"), (ma, ("durum",), "sensei-ayar")):
            kod, _, _, e = self.calistir(mod, *arg, kod=127, err=("sh: 1: %s: not found\n" % ad).encode())
            self.assertEqual(kod, 127)
            self.assertIn("SENSEI'de %s yok (cihaz tarafı kurulmamış)" % ad, e)

    def test_kullanim_hatasinda_hicbir_sey_calismaz(self):
        for mod, arg in ((mz, ()), (mz, ("kur",)), (mz, ("kur", "--sure", "10;rm")), (mz, ("alarm", "--saat", "7")),
                         (mz, ("alarm", "--saat", "07:00", "--tekrar", "her_dakika")), (mz, ("iptal", "x")),
                         (mz, ("hatirlat", "--sure", "5dk", "--yarin")), (mz, ("liste", "--ajan", "Ana PC")),
                         (mz, ("--merkez", "http://x", "liste")), (mz, ("liste", "--veri", "/tmp")),
                         (md, ("x",)), (md, ("x", "--siddet", "acil")), (md, ("iki\nsatır", "--siddet", "bilgi")),
                         (md, ("x", "--siddet", "bilgi", "--sure", "2")), (md, ("x", "--siddet", "bilgi", "--kaynak", "Zab bix")),
                         (mk, ("normal", "--sure", "5")), (mk, ("sessiz", "--sure", "0")), (mk, ("uyku",)), (mk, ())):
            with self.subTest(arg=arg):
                kod, cagri, _, _ = self.calistir(mod, *arg)
                self.assertEqual(kod, 2)
                self.assertEqual(cagri, [], "kullanım hatasında hiçbir şey çalışmaz")

    def test_kuru(self):
        kod, cagri, o, _ = self.calistir(mz, "alarm", "--saat", "07:00", "--yarin", "--kuru")
        self.assertEqual((kod, cagri), (0, []))
        self.assertIn("komut: sensei-zaman alarm --saat=", o)
        kod, cagri, o, _ = self.calistir(mk, "--kuru", "sessiz", "--sure", "180")
        self.assertEqual((kod, cagri), (0, []))
        self.assertIn("komut: sensei-kip sessiz --sure 180 --json", o)
        kod, cagri, o, _ = self.calistir(md, "--kuru", "Merhaba", "--siddet", "bilgi")
        self.assertEqual((kod, cagri), (0, []))
        self.assertIn("komut: sensei-duyur --siddet bilgi --json -- ", o)


if __name__ == "__main__":
    unittest.main()
