# -*- coding: utf-8 -*-
"""maestro-kalip (kalip.py): kayıtsız öğrenme. n-gram sayımı ve eleme, parametre ipuçlarının temizlenmesi, model bütçesi,
rutin taslağının doğrulayıcıdan geçmesi, durum / taslak / bekleyen.md yazımı.

Çalıştırma:  python -m unittest test_kalip -v   (sunucu/pi/lib içinde)
"""
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ayar  # noqa: E402
import kalip  # noqa: E402
import rutin  # noqa: E402
import test_ayar as ta  # noqa: E402

GUN = 86400.0
SIMDI = 1797000000.0


def tur(ts, araclar, kaynak="konsol", sonuc="tamam", hata=False, yol="llm"):
    a = []
    for x in araclar:
        if isinstance(x, dict):
            a.append(x)
        else:
            a.append({"ad": x, "sn": 0.5})
    return {"v": 1, "ts": ts, "an": time.strftime("%Y-%m-%dT%H:%M:%S+0100", time.localtime(ts)), "kaynak": kaynak,
            "niyet_yolu": yol, "sonuc": sonuc, "hata": hata, "iptal": None, "araclar": a}


TV = ["Bash:maestro-ajan tv", "Bash:maestro-ajan kisayol", "Bash:maestro-sensei-kip sessiz"]


class AracAdi(unittest.TestCase):
    def test_panel_kurali_ile_ayni(self):
        panel = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "panel")
        if not os.path.isfile(os.path.join(panel, "tur_gunlugu.py")):
            self.skipTest("panel/tur_gunlugu.py yok")
        sys.path.insert(0, panel)
        try:
            import tur_gunlugu
        finally:
            sys.path.remove(panel)
        for komut in ("maestro-ajan tv uyandir salon", "maestro-api GET slack /api/x", "sudo systemctl restart x",
                      "FOO=1 timeout 30 maestro-hafiza ara x", "/usr/bin/df -h", "maestro-sensei-soyle \"merhaba\"", "ls", ""):
            self.assertEqual(kalip.arac_adi_argv(komut.split()), tur_gunlugu.arac_adi("Bash", {"command": komut}), komut)

    def test_rutin_imzasi(self):
        r = {"adimlar": [{"tur": "komut", "komut": ["maestro-ajan", "tv", "uyut", "salon"]}, {"tur": "bekle", "sn": 1},
                         {"tur": "komut", "komut": ["maestro-ajan", "kilitle", "--ajan", "Ana PC"]}, {"tur": "soyle", "metin": "x"}]}
        self.assertEqual(kalip.rutin_imzalari([r]), [("Bash:maestro-ajan tv", "Bash:maestro-ajan kilitle")])


class Dizi(unittest.TestCase):
    def test_alt_ajan_gurultu_ve_tekrar(self):
        t = tur(1, ["Read", "Read", {"ad": "Bash:grep", "ust": True}, "TodoWrite", "Read", {"ad": "Bash:df", "hata": True}, "Bash:df"])
        self.assertEqual(kalip.tur_dizisi(t), [("Read", False), ("Bash:df", True)])

    def test_basarili(self):
        self.assertTrue(kalip.basarili(tur(1, [])))
        self.assertFalse(kalip.basarili(tur(1, [], sonuc="hata")))
        self.assertFalse(kalip.basarili(tur(1, [], hata=True)))
        for k in ("rutin", "kapanis", "kendiliginden"):
            self.assertFalse(kalip.basarili(tur(1, [], kaynak=k)))
        self.assertFalse(kalip.basarili(tur(1, [], yol="yerel")))


class Kalip(unittest.TestCase):
    def turlar(self, n, dizi, bas=SIMDI - 5 * GUN, **kw):
        return [tur(bas + i * 3600 * 7, dizi, **kw) for i in range(n)]

    def test_esik_uc(self):
        self.assertEqual(kalip.kaliplari_bul(self.turlar(2, ["Bash:df", "Bash:free"])), [])
        k = kalip.kaliplari_bul(self.turlar(3, ["Bash:df", "Bash:free"]))
        self.assertEqual(len(k), 1)
        self.assertEqual((k[0]["dizi"], k[0]["tekrar"]), (["Bash:df", "Bash:free"], 3))
        self.assertTrue(k[0]["kimlik"].startswith("K-"))

    def test_ayni_turda_iki_kez_bir_sayilir(self):
        t = self.turlar(2, ["Bash:df", "Bash:free", "Read", "Bash:df", "Bash:free"])
        self.assertEqual(kalip.kaliplari_bul(t), [])

    def test_basarisiz_ve_hatali_aralik_sayilmaz(self):
        t = self.turlar(2, ["Bash:df", "Bash:free"]) + [tur(SIMDI, ["Bash:df", "Bash:free"], sonuc="hata")]
        self.assertEqual(kalip.kaliplari_bul(t), [])
        t = self.turlar(2, ["Bash:df", "Bash:free"]) + [tur(SIMDI, ["Bash:df", {"ad": "Bash:free", "hata": True}])]
        self.assertEqual(kalip.kaliplari_bul(t), [])

    def test_kapali_kalip_uzunu_tutar(self):
        k = kalip.kaliplari_bul(self.turlar(4, ["Bash:maestro-mail ara", "Bash:maestro-mail oku", "Bash:maestro-mail taslak"]))
        self.assertEqual([x["dizi"] for x in k], [["Bash:maestro-mail ara", "Bash:maestro-mail oku", "Bash:maestro-mail taslak"]])

    def test_kisa_kalip_daha_sik_ise_kalir(self):
        t = self.turlar(3, ["Bash:a", "Bash:b", "Bash:c"]) + self.turlar(2, ["Bash:a", "Bash:b"], bas=SIMDI - GUN)
        diziler = sorted(tuple(x["dizi"]) for x in kalip.kaliplari_bul(t))
        self.assertEqual(diziler, [("Bash:a", "Bash:b"), ("Bash:a", "Bash:b", "Bash:c")])

    def test_okuma_yardimci_ve_tek_eylem_elenir(self):
        self.assertEqual(kalip.kaliplari_bul(self.turlar(5, ["Read", "Grep", "Bash:maestro-hafiza ara"])), [])
        self.assertEqual(kalip.kaliplari_bul(self.turlar(5, ["Write", "Bash:maestro-goster tablo"])), [])
        self.assertEqual(kalip.kaliplari_bul(self.turlar(5, ["Read", "Bash:maestro-ajan tv"])), [])
        k = kalip.kaliplari_bul(self.turlar(5, ["Read", "Bash:maestro-ajan tv", "Write", "Bash:maestro-ajan kisayol"]))
        self.assertEqual(len(k), 1)
        self.assertTrue(k[0]["rutinlenebilir"])

    def test_rutinde_olan_elenir(self):
        imza = [("Bash:maestro-ajan tv", "Bash:maestro-ajan kisayol", "Bash:maestro-sensei-kip sessiz")]
        self.assertEqual(kalip.kaliplari_bul(self.turlar(4, TV), imza), [])
        self.assertEqual(len(kalip.kaliplari_bul(self.turlar(4, TV))), 1)

    def test_rutinlenebilir(self):
        self.assertTrue(kalip.rutinlenebilir(TV))
        self.assertFalse(kalip.rutinlenebilir(["Bash:maestro-ajan dosya", "Bash:maestro-ajan calistir"]))
        self.assertFalse(kalip.rutinlenebilir(["Read", "Write"]))


class Ipucu(unittest.TestCase):
    def test_gizli_eposta_metin(self):
        mask = __import__("gece_ozet").maskele
        s = kalip.ipucu_temizle("maestro-mail taslak --kime ali@ornek.com --konu \"Teklif 2026 için fiyat\" token=abcdef123456", mask)
        self.assertEqual(s, "maestro-mail taslak --kime … --konu …")
        self.assertNotIn("ali", s)
        s = kalip.ipucu_temizle("curl -H 'Authorization: Bearer sk-ant-api03-XXXXXXXXXXXXXXXXXXXX' https://api.ornek.com/v1/x?a=1", mask)
        self.assertNotIn("sk-ant", s)
        self.assertEqual(s, "curl …")

    def test_rutin_programi_cihaz_adi_kalir(self):
        self.assertEqual(kalip.ipucu_temizle("maestro-ajan kisayol \"Ana PC\" ses_ayarla 10"), "maestro-ajan kisayol 'Ana PC' ses_ayarla 10")
        s = kalip.ipucu_temizle("maestro-sensei-soyle \"Patron, toplantı 14:30'da Mehmet Bey ile, numara +90 532 111 22 33\"")
        self.assertEqual(s, "maestro-sensei-soyle <metin>")
        self.assertEqual(kalip.ipucu_temizle("maestro-ajan kisayol 'Ana PC' adres_ac --hedef https://meet.ornek.com/abc-def?pwd=1"),
                         "maestro-ajan kisayol 'Ana PC' adres_ac --hedef https://meet.ornek.com/…")
        self.assertEqual(kalip.ipucu_temizle("maestro-ajan tv uyandir salon && maestro-ajan tv ac salon netflix"), "maestro-ajan tv uyandir salon")

    def test_ajana_giden_betik_ve_yol_alinmaz(self):
        # 2026-12-11 kuru çalıştırmasında görüldü: calistir betiği ve S3 yolu ipucuna sızıyordu
        s = kalip.ipucu_temizle("maestro-ajan calistir --ajan \"Sunucu Lodos (Muhasebe)\" --kabuk powershell -- '& \"C:\\x\\deploy.ps1\" -Yol \"$env:USERPROFILE\\Downloads\"'")
        self.assertEqual(s, "maestro-ajan calistir --ajan … --kabuk …")
        s = kalip.ipucu_temizle("maestro-ajan dosya indir-pi s3://ornek-maestro/aktarim/2026/0123456789abcdef/deploy.sh /home/kullanici/maestro/gelen/")
        self.assertEqual(s, "maestro-ajan dosya …")
        self.assertEqual(kalip.ipucu_temizle("maestro-ajan tv tus salon -- ok"), "maestro-ajan tv tus salon -- …")

    def test_eslesme_zamanla(self):
        k = [{"kimlik": "K-1", "dizi": ["Bash:maestro-ajan tv", "Bash:maestro-ajan kisayol"],
              "ornekler": [{"ts": 1000.0}, {"ts": 5000.0}]}]
        ot = [{"an": 1002.0, "kapanis": False, "komutlar": ["maestro-ajan tv uyandir salon", "Read /home/x", "maestro-ajan kisayol \"Ana PC\" ses_kis"]},
              {"an": 5001.0, "kapanis": False, "komutlar": ["maestro-ajan tv uyandir salon"]},
              {"an": 9000.0, "kapanis": False, "komutlar": ["maestro-ajan tv uyut salon"]}]
        kalip.ipuclari_ekle(k, ot)
        self.assertEqual(k[0]["ipuclari"]["Bash:maestro-ajan tv"], ["maestro-ajan tv uyandir salon"])
        self.assertEqual(k[0]["ipuclari"]["Bash:maestro-ajan kisayol"], ["maestro-ajan kisayol 'Ana PC' ses_kis"])


def model_karari(kimlik, **kw):
    k = {"kimlik": kimlik, "karar": "rutin", "ad": "aksam_sessiz", "baslik": "Akşam sessiz", "gerekce": "her akşam aynı üç adım",
         "tetik": ["akşam sessizliği"], "adimlar": [
             {"tur": "komut", "komut": ["maestro-ajan", "tv", "uyut", "salon"], "aciklama": "televizyonu uyut"},
             {"tur": "komut", "komut": ["maestro-ajan", "kisayol", "Ana PC", "ses_ayarla", "10"]},
             {"tur": "komut", "komut": ["maestro-sensei-kip", "sessiz", "--sure", "60"]}], "yanit": "Sessize aldım."}
    k.update(kw)
    return k


class Taslak(unittest.TestCase):
    aday = {"kimlik": "K-abc", "tekrar": 4, "dizi": TV}

    def test_gecerli_rutin_dogrulayicidan_gecer(self):
        tur_, r = kalip.taslak_kur(self.aday, model_karari("K-abc"), rutin, {"film modu"})
        self.assertEqual(tur_, "rutin")
        t = rutin.dogrula(r)
        self.assertEqual(t["ad"], "aksam_sessiz")
        self.assertNotIn("zaman", t)

    def test_beyaz_liste_disi_beceriye_duser(self):
        k = model_karari("K-abc", adimlar=[{"tur": "komut", "komut": ["maestro-ajan", "calistir", "Ana PC", "x.ps1"]}])
        tur_, n = kalip.taslak_kur(self.aday, k, rutin, set())
        self.assertEqual(tur_, "beceri")
        self.assertIn("doğrulayıcısı reddetti", n)

    def test_tetik_cakismasi_ve_komutsuz(self):
        tur_, n = kalip.taslak_kur(self.aday, model_karari("K-abc", tetik=["Film modu"]), rutin, {"film modu"})
        self.assertEqual(tur_, "beceri")
        self.assertIn("çakışıyor", n)
        tur_, n = kalip.taslak_kur(self.aday, model_karari("K-abc", adimlar=[{"tur": "maestro_turu", "istem": "şunu yap"}]), rutin, set())
        self.assertEqual(tur_, "beceri")
        self.assertIn("komut adımı yok", n)

    def test_zaman_alani_reddedilir(self):
        tur_, _ = kalip.taslak_kur(self.aday, model_karari("K-abc"), rutin, set())
        self.assertEqual(tur_, "rutin")       # taslak_kur zaman alanı hiç koymaz (kendiliğinden çalışan rutin önerilmez)

    def test_beceri_ve_atla(self):
        self.assertEqual(kalip.taslak_kur(self.aday, {"karar": "beceri", "beceri_notu": "dosyayı al, çalıştır"}, rutin, set()),
                         ("beceri", "dosyayı al, çalıştır"))
        self.assertEqual(kalip.taslak_kur(self.aday, {"karar": "atla", "gerekce": "rastlantı"}, rutin, set())[0], "atla")
        self.assertEqual(kalip.taslak_kur(self.aday, None, rutin, set())[0], "atla")


class Butce(unittest.TestCase):
    def test_en_kotu_maliyet_tavanin_altinda(self):
        metin = kalip.istem([{"kimlik": "K-%d" % i, "tekrar": 9, "gun": 7, "kaynak": {"konsol": 9}, "rutinlenebilir": False,
                              "dizi": ["Bash:x"] * 6, "ipuclari": {"Bash:x": ["x " * 50] * 3}} for i in range(kalip.EN_COK_ADAY)], {"film modu"})
        self.assertLess(kalip.en_kotu_maliyet(metin), kalip.BUTCE_USD)

    def test_maliyet(self):
        self.assertAlmostEqual(kalip.maliyet({"input_tokens": 1000000, "output_tokens": 1000000}), 0.60)


class SahteYanit(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class Api(unittest.TestCase):
    def test_istek_ve_maliyet(self):
        gorulen = {}

        def ac(istek, timeout=None):
            gorulen["istek"] = istek
            return SahteYanit(json.dumps({"content": [{"type": "thinking", "thinking": ""}, {"type": "text", "text": "{\"adaylar\": []}"}],
                                          "stop_reason": "end_turn", "usage": {"input_tokens": 2000, "output_tokens": 500}}).encode())
        metin, tutar = kalip.api_cagir("istem", "sk-ant-test", ac=ac)
        self.assertEqual(metin, "{\"adaylar\": []}")
        self.assertAlmostEqual(tutar, (2000 * 0.10 + 500 * 0.50) / 1e6)
        i = gorulen["istek"]
        self.assertEqual(i.get_header("X-api-key"), "sk-ant-test")
        self.assertEqual(i.get_header("Anthropic-version"), kalip.API_SURUM)
        g = json.loads(i.data)
        self.assertEqual((g["model"], g["output_config"]["effort"], g["max_tokens"]), (kalip.MODEL, "low", kalip.AZAMI_CIKTI))

    def test_http_hatasi(self):
        def ac(istek, timeout=None):
            raise urllib.error.HTTPError(kalip.API, 401, "x", {}, io.BytesIO(b'{"error": {"message": "invalid x-api-key"}}'))
        with self.assertRaises(RuntimeError) as h:
            kalip.api_cagir("istem", "sk-ant-yanlis", ac=ac)
        self.assertIn("401", str(h.exception))

    def test_anahtar_oku(self):
        ta.yalit(self), ta.ayarla(MAESTRO_SIR_ANTHROPIC_API_KEY="proje/klasor/AD")

        def run(komut, **kw):
            self.assertEqual(komut, [ayar.SECRET, "run", "--env", "ANTHROPIC_API_KEY=proje/klasor/AD", "--", "/usr/bin/printenv", "ANTHROPIC_API_KEY"])
            return subprocess.CompletedProcess(komut, 0, b"sk-ant-api03-" + b"a" * 40 + b"\n", b"")
        self.assertTrue(kalip.anahtar_oku(run).startswith("sk-ant-api03-"))
        self.assertIsNone(kalip.anahtar_oku(lambda k, **kw: subprocess.CompletedProcess(k, 1, b"", b"hata")))


class Bekleyen(unittest.TestCase):
    def test_yerinde_degistir_ve_sil(self):
        m = "# Bekleyen işler\n\n- 2026-12-09: başka iş\n- [gece-bakimi:kalip] eski satır\n"
        y = kalip.bekleyen_guncelle(m, "- [gece-bakimi:kalip] yeni")
        self.assertEqual(y.count("[gece-bakimi:kalip]"), 1)
        self.assertIn("başka iş", y)
        self.assertIn("yeni", y)
        y = kalip.bekleyen_guncelle(y, None)
        self.assertNotIn("[gece-bakimi:kalip]", y)
        self.assertIn("başka iş", y)


class Tara(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.gunluk = os.path.join(self.d, "turlar.jsonl")
        self.durum = os.path.join(self.d, "kalip.json")
        self.bekleyen = os.path.join(self.d, "bekleyen.md")
        self.taslak = os.path.join(self.d, "raporlar", "kalip")
        with open(self.bekleyen, "w", encoding="utf-8") as f:
            f.write("# Bekleyen işler\n\n- başka iş\n")
        satirlar = [tur(SIMDI - 6 * GUN + i * GUN, ["Read"] + TV + ["Write"]) for i in range(4)]
        satirlar += [tur(SIMDI - 3 * GUN + i * 600, ["Bash:maestro-ajan dosya", "Bash:maestro-ajan calistir"]) for i in range(3)]
        satirlar += [tur(SIMDI - 20 * GUN + i, ["Bash:df", "Bash:free"]) for i in range(5)]       # pencere dışı
        with open(self.gunluk, "w", encoding="utf-8") as f:
            for s in satirlar:
                f.write(json.dumps(s) + "\n")
        self.cagri = []

    def tearDown(self):
        shutil.rmtree(self.d)

    def cagir(self, metin):
        self.cagri.append(metin)
        kim = {x.split(" ")[1] for x in metin.splitlines() if x.startswith("- K-")}
        kararlar = []
        for k in sorted(kim):
            if k == kalip.kimlik(TV):
                kararlar.append(model_karari(k))
            else:
                kararlar.append({"kimlik": k, "karar": "beceri", "baslik": "PC'de betik çalıştır", "beceri_notu": "dosyayı aktar, çalıştır, çıktıyı oku"})
        return json.dumps({"adaylar": kararlar}), 0.0021

    def tara(self, **kw):
        cikti = []
        r = kalip.tara(simdi=SIMDI, dosya=self.gunluk, durum_yolu=self.durum, bekleyen_yolu=self.bekleyen, taslak_dizin=self.taslak,
                       rutin_yukle=lambda: (rutin, [], {"film modu"}), oturum=lambda b, s: ([], None), yazdir=cikti.append, **kw)
        return r, "\n".join(str(x) for x in cikti)

    def test_uctan_uca(self):
        r, cikti = self.tara(cagir=self.cagir)
        self.assertEqual((r["aday"], r["yeni"]), (2, 2))
        self.assertEqual(len(self.cagri), 1)
        self.assertNotIn("Bash:df", self.cagri[0])                   # pencere dışı
        d = json.loads(kalip.oku_metin(self.durum))
        tv = d["adaylar"][kalip.kimlik(TV)]
        self.assertEqual((tv["tur"], tv["durum"], tv["ad"]), ("rutin", "bekliyor", "aksam_sessiz"))
        rutin.dogrula(json.loads(kalip.oku_metin(tv["taslak"])))       # taslak doğrulayıcıdan geçer
        self.assertFalse(os.path.exists(os.path.join(self.d, "rutinler")))   # kendiliğinden kayıt YOK
        beceri = [v for v in d["adaylar"].values() if v["tur"] == "beceri"][0]
        self.assertTrue(kalip.oku_metin(beceri["taslak"]).startswith("# Beceri adayı"))
        b = kalip.oku_metin(self.bekleyen)
        self.assertEqual(b.count(kalip.ISARET), 1)
        self.assertIn("2 aday (1 rutin taslağı, 1 beceri adayı", b)
        self.assertIn("başka iş", b)
        self.assertAlmostEqual(d["harcama"][time.strftime("%Y-%m", time.localtime(SIMDI))], 0.0021)
        # ikinci gece: yeni aday yok → model çağrılmaz, satır tek kalır
        r, _ = self.tara(cagir=self.cagir)
        self.assertEqual((r["yeni"], len(self.cagri)), (0, 1))
        self.assertEqual(kalip.oku_metin(self.bekleyen).count(kalip.ISARET), 1)
        self.assertIn("rutin taslağı hazır", kalip.ozet_metni(json.loads(kalip.oku_metin(self.durum))))

    def test_kuru_hicbir_sey_yazmaz(self):
        once = kalip.oku_metin(self.bekleyen)
        r, cikti = self.tara(cagir=self.cagir, kuru=True)
        self.assertEqual(r["aday"], 2)
        self.assertFalse(os.path.exists(self.durum))
        self.assertFalse(os.path.exists(self.taslak))
        self.assertEqual(kalip.oku_metin(self.bekleyen), once)
        self.assertIn("aksam_sessiz", cikti)

    def test_modelsiz_ve_butce(self):
        r, _ = self.tara(cagir=self.cagir, modelsiz=True)
        self.assertEqual((len(self.cagri), r["aday"]), (0, 2))
        self.assertIn("2 adsız", kalip.oku_metin(self.bekleyen))
        os.remove(self.durum)
        eski = kalip.BUTCE_USD
        kalip.BUTCE_USD = 0.0000001
        try:
            r, _ = self.tara(cagir=self.cagir)
        finally:
            kalip.BUTCE_USD = eski
        self.assertEqual(len(self.cagri), 0)
        self.assertIn("gece bütçesi", r["model"])

    def test_aylik_tavan(self):
        with open(self.durum, "w", encoding="utf-8") as f:
            json.dump({"harcama": {time.strftime("%Y-%m", time.localtime(SIMDI)): kalip.AY_TAVAN_USD}}, f)
        r, _ = self.tara(cagir=self.cagir)
        self.assertEqual(len(self.cagri), 0)
        self.assertIn("aylık tavan", r["model"])

    def test_model_hatasi_adaylari_bozmaz(self):
        def bozuk(metin):
            raise RuntimeError("API 529: overloaded")
        r, _ = self.tara(cagir=bozuk)
        self.assertIn("hata", r["model"])
        self.assertEqual(len(json.loads(kalip.oku_metin(self.durum))["adaylar"]), 2)

    def test_model_atla_derse_tekrar_iki_katina_cikinca_yeniden_bakilir(self):
        def atla(metin):
            self.cagri.append(metin)
            kim = [x.split(" ")[1] for x in metin.splitlines() if x.startswith("- K-")]
            return json.dumps({"adaylar": [{"kimlik": k, "karar": "atla", "gerekce": "rastlantı"} for k in kim]}), 0.001
        r, _ = self.tara(cagir=atla)
        d = json.loads(kalip.oku_metin(self.durum))
        self.assertEqual({v["durum"] for v in d["adaylar"].values()}, {"atlandi"})
        self.assertNotIn(kalip.ISARET, kalip.oku_metin(self.bekleyen))
        r, _ = self.tara(cagir=atla)                                   # aynı sayı: önerilmez, model çağrılmaz
        self.assertEqual((r["aday"], len(self.cagri)), (0, 1))
        with open(self.gunluk, "a", encoding="utf-8") as f:            # dosya+calistir 3 → 6 kez
            for i in range(3):
                f.write(json.dumps(tur(SIMDI - 2 * GUN + i * 600, ["Bash:maestro-ajan dosya", "Bash:maestro-ajan calistir"])) + "\n")
        r, _ = self.tara(cagir=self.cagir)
        self.assertEqual((r["aday"], r["yeni"], len(self.cagri)), (1, 1, 2))
        self.assertIn("1 beceri adayı", kalip.oku_metin(self.bekleyen))

    def test_kapatilan_bir_daha_onerilmez(self):
        self.tara(cagir=self.cagir)
        eski = (kalip.DURUM, kalip.BEKLEYEN)
        kalip.DURUM, kalip.BEKLEYEN = self.durum, self.bekleyen
        try:
            out = io.StringIO()
            sys.stdout, eski_out = out, sys.stdout
            try:
                kalip.ana(["kapat", kalip.kimlik(TV), "--neden", "sahibi istemedi"])
            finally:
                sys.stdout = eski_out
        finally:
            kalip.DURUM, kalip.BEKLEYEN = eski
        self.assertIn("1 aday bekliyor", out.getvalue())
        r, _ = self.tara(cagir=self.cagir)
        self.assertEqual(r["aday"], 1)
        b = kalip.oku_metin(self.bekleyen)
        self.assertIn("1 aday (0 rutin taslağı, 1 beceri adayı", b)


if __name__ == "__main__":
    unittest.main()
