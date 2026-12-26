# -*- coding: utf-8 -*-
"""maestro-kart (sunucu/pi/bin/maestro-kart; etkileşimli sohbet 2. aşama): her alt komutun kurduğu /api/kart gövdesi,
tek satır çıktı, çıkış kodları (0 tamam, 1 panel reddetti, 2 kullanım hatası, 127 panele ulaşılamadı), --dosya yol kısıtı
(maestro-goster ile aynı) ve kurulum haritasındaki yeri. Panel çağrılmaz (panel işlevi yamanır).

Çalıştırma:  python -m unittest test_kart -v   (sunucu/pi/lib içinde)
"""
import contextlib
import importlib.machinery
import importlib.util
import io
import json
import os
import shutil
import sys
import tempfile
import unittest

BURA = os.path.dirname(os.path.abspath(__file__))
_y = os.path.join(BURA, "..", "bin", "maestro-kart")
_yukleyici = importlib.machinery.SourceFileLoader("maestro_kart", _y)
_spec = importlib.util.spec_from_loader("maestro_kart", _yukleyici)
k = importlib.util.module_from_spec(_spec)
_yukleyici.exec_module(k)
DEPO_KOKU = os.path.abspath(os.path.join(BURA, "..", "..", ".."))


class Govde(unittest.TestCase):
    def test_secim(self):
        self.assertEqual(k.govde_kur(["secim", "Kalan 40 kayıt ne olsun?", "Sil | geri alınamaz", "Arşivle", "Dokunma", "--oner", "2", "--sure", "5",
                                      "--yerine", "K-11"]),
                         {"islem": "ac", "kart": {"tur": "secim", "soru": "Kalan 40 kayıt ne olsun?", "oner": 2, "sure": 300, "yerine": "K-11",
                                                  "secenekler": [{"e": "Sil", "a": "geri alınamaz"}, {"e": "Arşivle"}, {"e": "Dokunma"}]}})
        g = k.govde_kur(["secim", "Hangileri?", "A", "B", "--coklu"])
        self.assertEqual(g["kart"], {"tur": "secim", "soru": "Hangileri?", "secenekler": [{"e": "A"}, {"e": "B"}], "coklu": True})
        g = k.govde_kur(["secim", " Boşluklu ", "A ", "B|"])
        self.assertEqual((g["kart"]["soru"], g["kart"]["secenekler"]), (" Boşluklu ", [{"e": "A "}, {"e": "B", "a": ""}]),
                         "yalnız ayracın yanındaki boşluk sözdizimidir; başka düzeltme yok (panel reddeder)")

    def test_oneri_bekle_kapat_liste(self):
        self.assertEqual(k.govde_kur(["oneri", "Kısalt", "Üslubuma uyarla", "--bag", "K-3"]),
                         {"islem": "ac", "kart": {"tur": "oneri", "cipler": ["Kısalt", "Üslubuma uyarla"], "bag": "K-3"}})
        self.assertEqual(k.govde_kur(["bekle", "Tarayıcıda oturum açma", "--not", "Pi'de açık", "--adres", "https://ornek.com/giris", "--gorsel",
                                      "gelen/x.png", "--tamam", "Açtım", "--sure", "1440"]),
                         {"islem": "ac", "kart": {"tur": "bekle", "baslik": "Tarayıcıda oturum açma", "not": "Pi'de açık", "adres": "https://ornek.com/giris",
                                                  "gorsel": "gelen/x.png", "tamam": "Açtım", "sure": 86400}})
        self.assertEqual(k.govde_kur(["kapat", "K-3"]), {"islem": "kapat", "id": "K-3"})

    def test_taslak(self):
        """2D: yalnız kimlik, gerekçe, kaynak ve ek çipler gider; alıcı / konu / gövde komutta yok (panel POSTA kaydından doldurur)."""
        self.assertEqual(k.govde_kur(["taslak", "--tid", "t_0123456789"]), {"islem": "ac", "kart": {"tur": "taslak", "tid": "t_0123456789"}})
        self.assertEqual(k.govde_kur(["taslak", "--tid", "t_0123456789", "--gerekce", "Selman Bey teklif istemişti", "--kaynak", "artefakt:a_0123456789abcdef",
                                      "--cip", "Daha resmî", "--cip", "İngilizce", "--sure", "30", "--yerine", "K-4"]),
                         {"islem": "ac", "kart": {"tur": "taslak", "tid": "t_0123456789", "gerekce": "Selman Bey teklif istemişti",
                                                  "kaynak": "artefakt:a_0123456789abcdef", "cipler": ["Daha resmî", "İngilizce"], "sure": 1800, "yerine": "K-4"}})
        for argv in (["taslak", "--tid", "t_0123456789", "--konu", "x"], ["taslak", "--tid", "t_0123456789", "--kime", "a@b.c"]):
            with self.subTest(argv=argv), self.assertRaises(k.KullanimHatasi) as h:
                k.govde_kur(argv)
            self.assertIn("unrecognized arguments", str(h.exception), "alıcı ve konu komutla verilemez")
        self.assertEqual(k.govde_kur(["kapat", "--hepsi"]), {"islem": "kapat", "hepsi": True})
        self.assertEqual(k.govde_kur(["liste"]), {"islem": "liste"})

    def test_kullanim_hatalari(self):
        for argv, parca in ((["secim", "Soru?", "A"], "soru ve 2-4"), (["secim"], "soru, secenekler gerekli"), (["oneri"], "cipler gerekli"),
                            (["bekle"], "baslik gerekli"), (["bekle", "a", "b"], "tek başlık"), (["kapat"], "kimlik"), (["kapat", "K-1", "--hepsi"], "kimlik"),
                            (["secim", "S?", "A", "B", "--sure", "0"], "1-1440"), (["secim", "S?", "A", "B", "--sure", "1441"], "1-1440"),
                            (["secim", "S?", "A", "B", "--oner", "x"], "invalid int"), ([], "islem"), (["sil"], "invalid choice"),
                            (["taslak"], "tid gerekli"), (["taslak", "t_0123456789"], "konumsal değer alınmaz"),
                            (["taslak", "--tid", "t_0123456789", "--sure", "0"], "1-1440"),
                            (["secim", "S?", "A", "B", "--dosya", "gecici/k.json"], "birlikte verilmez")):
            with self.subTest(argv=argv):
                with self.assertRaises(k.KullanimHatasi) as h:
                    k.govde_kur(argv)
                self.assertIn(parca, str(h.exception))


class Cikti(unittest.TestCase):
    def kos(self, argv, yanit=(0, {})):
        cagri = []

        def panel(g):
            cagri.append(g)
            return yanit
        eski = k.panel
        k.panel = panel
        self.addCleanup(setattr, k, "panel", eski)
        o, e = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(o), contextlib.redirect_stderr(e):
            kod = k.main(argv)
        return kod, o.getvalue(), e.getvalue(), cagri

    def test_tek_satir_ve_kodlar(self):
        kod, o, e, c = self.kos(["secim", "S?", "A", "B"], (0, {"tamam": True, "id": "K-12", "gorunen": 2, "sesli": False, "yuzey": "konsol", "not": ""}))
        self.assertEqual((kod, o, e), (0, "K-12 açıldı (2 ekran).\n", ""))
        self.assertEqual(c[0]["kart"]["tur"], "secim")
        kod, o, e, _ = self.kos(["oneri", "Kısalt"], (0, {"tamam": True, "id": "K-13", "gorunen": 0, "sesli": True,
                                                         "not": "Tur sesli: seçenekleri tek cümleyle söyle. Açık konsol yok;\nsoruyu düz metinle de sor."}))
        self.assertEqual(o, "K-13 açıldı (0 ekran). Tur sesli: seçenekleri tek cümleyle söyle. Açık konsol yok; soruyu düz metinle de sor.\n")
        self.assertEqual(o.count("\n"), 1, "tek satır")
        kod, o, e, _ = self.kos(["secim", "S?", "A", "B"], (1, {"neden": "seçenek 2: yasak karakter ([)"}))
        self.assertEqual((kod, o, e), (1, "", "kart açılamadı: seçenek 2: yasak karakter ([)\n"))
        kod, o, e, _ = self.kos(["liste"], (127, {"neden": "panele ulaşılamadı (URLError)"}))
        self.assertEqual((kod, e), (127, "panel reddetti: panele ulaşılamadı (URLError)\n"))
        kod, o, e, c = self.kos(["secim", "S?", "A"])
        self.assertEqual((kod, c, o), (2, [], ""), "kullanım hatasında panel çağrılmaz")
        self.assertTrue(e.startswith("kullanım hatası: ") and e.count("\n") == 1, e)
        kod, o, e, c = self.kos(["kapat", "--hepsi"], (0, {"tamam": True, "kapatilan": 2}))
        self.assertEqual((kod, o), (0, "2 kart kapatıldı.\n"))
        kod, o, e, c = self.kos(["kapat", "K-3"], (0, {"tamam": True, "kapatilan": 0}))
        self.assertEqual(o, "K-3 zaten açık değil.\n")
        kod, o, e, c = self.kos(["liste"], (0, {"tamam": True, "kartlar": [{"id": "K-3", "tur": "secim", "durum": "acik", "baslik": "Ne olsun?"},
                                                                        {"id": "K-4", "tur": "oneri", "durum": "acik", "baslik": "Kısalt"}]}))
        self.assertEqual(o, "2 açık kart: K-3 secim «Ne olsun?»; K-4 oneri «Kısalt»\n")
        kod, o, e, c = self.kos(["liste"], (0, {"tamam": True, "kartlar": []}))
        self.assertEqual(o, "Açık kart yok.\n")

    def test_panele_ulasilamaz_127(self):
        eski = (k.anahtar_oku, k.PANEL)
        self.addCleanup(lambda: (setattr(k, "anahtar_oku", eski[0]), setattr(k, "PANEL", eski[1])))

        def yok():
            raise OSError("yok")
        k.anahtar_oku = yok
        self.assertEqual(k.panel({"islem": "liste"})[0], 127, "anahtar okunamadı")
        k.anahtar_oku = lambda: "a" * 24
        k.PANEL = "http://127.0.0.1:9"                           # discard kapısı: dinleyen yok
        kod, j = k.panel({"islem": "liste"})
        self.assertEqual(kod, 127)
        self.assertIn("panele ulaşılamadı", j["neden"])

    def test_yerel_anahtar_basligi_ve_adres_sabit(self):
        self.assertEqual(k.PANEL, "http://127.0.0.1:8081", "anahtar başka adrese gitmez")
        with open(_y, encoding="utf-8") as f:
            kaynak = f.read()
        self.assertIn('"X-Maestro-Yerel": anahtar', kaynak)
        self.assertIn('PANEL + "/api/kart"', kaynak)
        self.assertNotIn("os.environ", kaynak, "adres ve anahtar ortamdan değiştirilemez")
        self.assertTrue(kaynak.startswith("#!/usr/bin/env python3\n"))
        for satir in kaynak.splitlines():
            if satir.startswith(("import ", "from ")):
                for ad in satir.replace("import", ",").replace("from", ",").split(","):
                    ad = ad.strip().split(".")[0].split(" ")[0]
                    if ad:
                        self.assertIn(ad, sys.stdlib_module_names, "yalnız standart kitaplık: " + ad)


class Dosya(unittest.TestCase):
    def setUp(self):
        self.kok = tempfile.mkdtemp(prefix="kart-kok-")
        self.addCleanup(shutil.rmtree, self.kok, True)
        os.makedirs(os.path.join(self.kok, "gecici"))
        os.makedirs(os.path.join(self.kok, ".claude"))
        self.dis = tempfile.mkdtemp(prefix="kart-dis-")
        self.addCleanup(shutil.rmtree, self.dis, True)
        self.gecici = tempfile.mkdtemp(prefix="kart-gecici-")        # /tmp'nin yerine (sınama kökleri /tmp altında olabilir)
        self.addCleanup(shutil.rmtree, self.gecici, True)

    def yaz(self, yol, metin):
        with open(yol, "w", encoding="utf-8") as f:
            f.write(metin)
        return yol

    def kur(self, argv):
        return k.govde_kur(argv, kok=self.kok, gecici=self.gecici)

    def test_dosyadan_icerik(self):
        self.yaz(os.path.join(self.kok, "gecici", "kart.json"), json.dumps({"soru": "Ne olsun?", "secenekler": ["A", {"e": "B", "a": "açıklama"}, "C | c"],
                                                                            "oner": 2, "tur": "oneri"}))
        g = self.kur(["secim", "--dosya", "gecici/kart.json", "--sure", "2"])
        self.assertEqual(g["kart"], {"tur": "secim", "soru": "Ne olsun?", "secenekler": [{"e": "A"}, {"e": "B", "a": "açıklama"}, {"e": "C", "a": "c"}],
                                     "oner": 2, "sure": 120}, "türü dosya değil alt komut belirler")
        self.yaz(os.path.join(self.gecici, "b.json"), json.dumps({"baslik": "Oturum aç"}))
        self.assertEqual(self.kur(["bekle", "--dosya", os.path.join(self.gecici, "b.json")])["kart"]["baslik"], "Oturum aç", "/tmp altı da olur")
        self.yaz(os.path.join(self.kok, "gecici", "t.json"), json.dumps({"tid": "t_0123456789", "gerekce": "Neden", "konu": "dosyadan"}))
        self.assertEqual(self.kur(["taslak", "--dosya", "gecici/t.json"])["kart"], {"tur": "taslak", "tid": "t_0123456789", "gerekce": "Neden",
                                                                                   "konu": "dosyadan"}, "dosyadaki fazla alanı panel reddeder")

    def test_disaridaki_ayar_ve_bozuk_dosya_reddedilir(self):
        dis = self.yaz(os.path.join(self.dis, "gizli.json"), "{}")
        ayar = self.yaz(os.path.join(self.kok, ".claude", "settings.json"), "{}")
        self.yaz(os.path.join(self.kok, "gecici", "liste.json"), "[1, 2]")
        self.yaz(os.path.join(self.kok, "gecici", "bozuk.json"), "{")
        with open(os.path.join(self.kok, "gecici", "ikili.json"), "wb") as f:
            f.write(b"\xff\xfe\x00")
        for yol, parca in ((dis, "yalnız ~/maestro"), (ayar, "yalnız ~/maestro"), ("../" + os.path.basename(self.dis) + "/gizli.json", "yalnız ~/maestro"),
                           (".claude/settings.json", "yalnız ~/maestro"), ("gecici/yok.json", "okunamadı"), ("gecici/liste.json", "JSON nesnesi"),
                           ("gecici/bozuk.json", "JSON nesnesi"), ("gecici/ikili.json", "okunamadı")):
            with self.subTest(yol), self.assertRaises(k.KullanimHatasi) as h:
                self.kur(["oneri", "--dosya", yol])
            self.assertIn(parca, str(h.exception))

    def test_main_dosya_hatasi_kod_2(self):
        o, e = io.StringIO(), io.StringIO()
        eski = k.MAESTRO
        k.MAESTRO = self.kok
        self.addCleanup(setattr, k, "MAESTRO", eski)
        with contextlib.redirect_stdout(o), contextlib.redirect_stderr(e):
            kod = k.main(["oneri", "--dosya", ".claude/settings.json"])
        self.assertEqual(kod, 2)
        self.assertTrue(e.getvalue().startswith("kullanım hatası: --dosya yalnız"))


class Izinler(unittest.TestCase):
    def test_komut_kartsiz_uclar_engelli(self):
        with open(os.path.join(BURA, "..", "calisma-alani", ".claude", "settings.json"), encoding="utf-8") as f:
            izin = json.load(f)["permissions"]
        self.assertIn("Bash(maestro-kart:*)", izin["allow"])
        self.assertIn("Bash(*/api/kart*)", izin["deny"], "uca elle istek (curl) engelli: kart yalnız komutla, yanıt yalnız tarayıcıdan")
        self.assertIn("Read(~/maestro-panel/.yerel-anahtar)", izin["deny"], "komutun okuduğu anahtar modele kapalı")

    def test_beceri_aciklamasi_kisa(self):
        with open(os.path.join(BURA, "..", "calisma-alani", ".claude", "skills", "kartlar", "SKILL.md"), encoding="utf-8") as f:
            b = f.read()
        self.assertTrue(b.startswith("---\nname: kartlar\ndescription: "))
        aciklama = b.split("\n")[2][len("description: "):]
        self.assertLessEqual(len(aciklama.split()), 50, "açıklama her istekte gider")
        for parca in ("maestro-kart", "[kart K-n]", "düz soru"):
            self.assertIn(parca, aciklama)
        for parca in ("Etiket yoksa seçim yoktur", "onay kartının ve posta Gönder'inin yerini tutmaz", "Kart turun son işidir", "tek cümleyle"):
            self.assertIn(parca, b)


class KurulumHaritasi(unittest.TestCase):
    def test_yeni_dosyalar_haritada(self):
        sys.path.insert(0, BURA)
        import guncelle as g
        ev = "/home/ubden"
        harita = g.harita_oku(os.path.join(DEPO_KOKU, g.HARITA))
        o = g.Ortam(ev=ev, git_yerel=["git"], ic_birimler=set(), kimlik={}, kip_denetle=False, durum_dizini=tempfile.gettempdir())
        try:
            dosyalar = g.depo_dosyalari(o, DEPO_KOKU)
        except g.GuncelleHatasi as h:
            self.skipTest("git ls-files çalışmadı: %s" % h)
        ogeler, _ = g.plan_kur(harita, {"maestro": dosyalar}, ev)
        hedef = {x["kaynak"]: (x["hedef"], x["sahip"], x["kip"]) for x in ogeler}
        beklenen = {"sunucu/pi/bin/maestro-kart": ("/usr/local/bin/maestro-kart", "root", "0755"),
                    "sunucu/pi/panel/ekart.py": (ev + "/maestro-panel/ekart.py", "ubden", "0644"),
                    "sunucu/pi/panel/static/ekart.js": (ev + "/maestro-panel/static/ekart.js", "ubden", "0644"),
                    "sunucu/pi/panel/static/akilli.js": (ev + "/maestro-panel/static/akilli.js", "ubden", "0644"),
                    "sunucu/pi/calisma-alani/.claude/skills/kartlar/SKILL.md": (ev + "/maestro/.claude/skills/kartlar/SKILL.md", "ubden", "0644")}
        for kaynak, h in beklenen.items():
            with self.subTest(kaynak):
                self.assertIn(kaynak, hedef, "depoda izlenmiyor (git add?) ya da haritada yok")
                self.assertEqual(hedef[kaynak], h)
        self.assertNotIn("sunucu/pi/lib/test_kart.py", hedef, "sınama kurulmaz")


if __name__ == "__main__":
    unittest.main()
