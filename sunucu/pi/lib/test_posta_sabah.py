# -*- coding: utf-8 -*-
"""Sabah özetinde "yanıt bekleyen dış iletiler" (komutun kendi sınamaları sunucu/posta/test_posta_bekleyen.py):

- İzin: allow'da `Bash(maestro-mail bekleyen)` ve `Bash(maestro-mail bekleyen --gun:*)`, `maestro-mail taslaklar` satırının hemen altında,
  bir kez; başka hiçbir allow satırı `maestro-mail`in bütün alt komutlarını açmaz. Önek güvenliği iki varsayımla (test_izin_okuma gibi):
  (a) saf önek, (b) sözcük sınırı (izin_kalibi). Yazan / silen / gönderen biçimler ve zincirler yeni satırlarla eşleşmez, kartlı kalır.
- Alt komut gerçekten salt okur: yalnız --gun alır; Graph'a gitmez; Ortak'ta yalnız `posta_bekleyen`i (test_arac.OKUYAN) çağırır.
- Rutin: gunaydin.json doğrulayıcıdan geçer; maestro_turu isteminde posta parçası var, "en çok yedi kısa cümle" sınırı duruyor,
  istem doğrulayıcının sınırı (500) içinde; anılan komut kartsız.
- Beceri: posta becerisi soruyu ve komutu anar; anılan `maestro-mail bekleyen` biçimleri kartsız; açıklama tek satır.
Çalıştırma:  python -m unittest test_posta_sabah -v   (sunucu/pi/lib içinde)
"""
import importlib.util
import inspect
import json
import os
import re
import sys
import unittest

BURA = os.path.dirname(os.path.abspath(__file__))
PI = os.path.dirname(BURA)
POSTA = os.path.join(os.path.dirname(PI), "posta")
AYAR = os.path.join(PI, "calisma-alani", ".claude", "settings.json")
BECERI = os.path.join(PI, "calisma-alani", ".claude", "skills", "posta", "SKILL.md")
RUTINLER = os.path.join(PI, "calisma-alani", "rutinler")
sys.path.insert(0, BURA)
import izin_kalibi as ik  # noqa: E402
import rutin  # noqa: E402
import test_arac  # noqa: E402
import test_izin_okuma as tio  # noqa: E402

SATIRLAR = ["Bash(maestro-mail bekleyen)", "Bash(maestro-mail bekleyen --gun:*)"]
KARTSIZ = ("maestro-mail bekleyen", "maestro-mail bekleyen --gun 7", "maestro-mail bekleyen --gun 14")
# Yeni satırların hiçbiriyle eşleşmemesi gereken biçimler (yazan, silen, gönderen, öteki alt komutlar, önek uzatması).
ESLESMEZ = ("maestro-mail sil t_0123456789", "maestro-mail ek-indir k@example.com i e /tmp", "maestro-mail gonder t_0123456789",
            "maestro-mail onayla t_0123456789", "maestro-mail taslak k@example.com --kime x@example.com --govde-dosya gecici/t.md",
            "maestro-mail revize t_0123456789 --govde x", "maestro-mail onizle t_0123456789 --yayinla", "maestro-mail ara k@example.com",
            "maestro-mail bekleyenx", "maestro-mail bekleyen-sil", "maestro-mail bekleyen_tumu", "maestro-mail", "maestro-mail --help x",
            "maestro-mail --json bekleyen", "maestro-mailx bekleyen")
# Kartlı kalması gerekenler (izin_kalibi): zincir, ikame, yönlendirme, önek uzatması, izinsiz alt komutlar.
KARTLI = ("maestro-mail bekleyen; rm -rf x", "maestro-mail bekleyen && maestro-mail sil t_0123456789", "maestro-mail bekleyen | sh",
          "maestro-mail bekleyen --gun $(id)", "maestro-mail bekleyen --gun 3 > gecici/x", "maestro-mail bekleyen `id`",
          "maestro-mail bekleyenx", "maestro-mail bekleyen-sil", "maestro-mail bekleyen --gunx 3", "maestro-mail bekleyen --json",
          "maestro-mail sil t_0123456789", "maestro-mail ek-indir k@example.com i e /tmp", "maestro-mail gonder t_0123456789",
          "ORTAK_URL=http://kotu.invalid maestro-mail bekleyen", "env maestro-mail bekleyen", "maestro-mail bekleyen <<'S'\nx\nS")
POSTA_PARCASI = (", maestro-mail bekleyen (iş/satış isteği olan en çok üçünü birer cümleyle söyle, reklam sayma; taslak sorma, "
                 "oneri satırı yaz)")


def izinler():
    with open(AYAR, encoding="utf-8") as f:
        return json.load(f)["permissions"]


def maestro_mail():
    spec = importlib.util.spec_from_file_location("maestro_mail_sabah_sinamasi", os.path.join(POSTA, "maestro_mail.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)                                  # modül kendi klasörünü (posta.py) sys.path'e kendisi ekler
    return m


class Izin(unittest.TestCase):
    def test_satirlar_yerinde_bir_kez(self):
        allow = izinler()["allow"]
        i = allow.index("Bash(maestro-mail taslaklar:*)")
        self.assertEqual(allow[i + 1:i + 3], SATIRLAR, "maestro-mail okuma satırlarının hemen altında")
        self.assertEqual([s for s in allow if "maestro-mail bekleyen" in s], SATIRLAR)
        for tur in ("ask", "deny"):
            self.assertFalse([s for s in izinler()[tur] if "bekleyen" in s and "maestro-mail" in s], tur)

    def test_hicbir_satir_butun_alt_komutlari_acmaz(self):
        """`Bash(maestro-mail:*)`, `Bash(maestro-mail *)` ya da alt komutsuz biçim yok: her maestro-mail satırı bir alt komut (ya da yardım
        bayrağı) adıyla başlar."""
        for s in izinler()["allow"]:
            p = tio.desen(s)
            if p is None or not re.match(r"maestro-mail\b", p):
                continue
            with self.subTest(s):
                self.assertRegex(p, r"^maestro-mail (?:[a-z][a-z-]*(?::\*| |$)|-h$|--help$)")

    def test_kartsiz_ornekler(self):
        k = ik.dosyadan(AYAR)
        for komut in KARTSIZ:
            with self.subTest(komut):
                self.assertEqual(ik.karar(komut, k)[0], "kartsiz")
                self.assertTrue(any(tio.onekle(tio.desen(s), komut) for s in SATIRLAR), "saf önek varsayımında da kendi satırıyla geçer")

    def test_yazan_ve_baska_bicimler_yeni_satirla_eslesmez(self):
        for komut in ESLESMEZ:
            for s in SATIRLAR:
                with self.subTest(komut=komut, satir=s):
                    self.assertFalse(tio.onekle(tio.desen(s), komut), "(a) saf önek")
                    self.assertFalse(ik.eslesir(tio.desen(s), komut), "(b) sözcük sınırı")

    def test_kartli_kalir(self):
        k = ik.dosyadan(AYAR)
        for komut in KARTLI:
            with self.subTest(komut):
                self.assertNotEqual(ik.karar(komut, k)[0], "kartsiz")

    def test_panel_siniflarina_takilmaz(self):
        for ad, kalip in tio.panel_kaliplari().items():
            for komut in KARTSIZ:
                with self.subTest(sinif=ad, komut=komut):
                    self.assertFalse(kalip.search(komut))


class SaltOkur(unittest.TestCase):
    def test_yalniz_gun_alir_ve_yalniz_posta_bekleyen_cagirir(self):
        m = maestro_mail()
        alt = next(e for e in m.ayristirici()._actions if getattr(e, "choices", None) and "bekleyen" in e.choices)
        secenekler = {o for e in alt.choices["bekleyen"]._actions for o in e.option_strings}
        self.assertEqual(secenekler, {"-h", "--help", "--gun"})
        kaynak = "".join(inspect.getsource(f) for f in (m.k_bekleyen, m._bekleyen_kutu, m._bekleyen_ozet, m._bekleyen_satiri, m._bekleyen_ayir))
        self.assertEqual(re.findall(r"ortak_cagir\(\"(\w+)\"", kaynak), ["posta_bekleyen"])
        self.assertNotRegex(kaynak, r"posta\.(?!PostaHatasi)\w+\(|yayinla|_panel_istegi|urlopen", "Graph'a, panele ya da başka yere gitmez")
        self.assertIn("posta_bekleyen", test_arac.OKUYAN, "Ortak'ta salt okuyan araç")
        self.assertFalse(hasattr(m, "ORTAK_URL"), "adres ayardan gelir, koda gömülmez")
        cagir = inspect.getsource(m.ortak_cagir)
        self.assertNotRegex(cagir, r"environ(?:\.get\(|\[)\s*[\"']ORTAK_URL", "adres sabit")
        self.assertIn("ORTAK_ACICI.open(istek, ", cagir)
        self.assertNotIn("urlopen", cagir, "varsayılan açıcı vekil değişkenlerini okur ve yönlendirmeyi izler")
        self.assertIn("\nORTAK_ACICI = urllib.request.build_opener(urllib.request.ProxyHandler({}), _Yonlendirmesiz())\n", inspect.getsource(m))

    def test_sarmalayici_bekleyen_yolunda_yalniz_ortak_belirteci(self):
        with open(os.path.join(PI, "bin", "maestro-mail"), encoding="utf-8") as f:
            satirlar = [s for s in f.read().split("\n") if "bekleyen" in s and not s.startswith("#")]
        self.assertEqual(satirlar, ['case "${1-}" in bekleyen) exec /usr/bin/python3 -I /usr/local/lib/maestro/ayar.py calistir ortak '
                                    '-- /usr/bin/python3 -I /usr/local/lib/maestro/posta/maestro_mail.py "$@" ;; esac'])


class Gunaydin(unittest.TestCase):
    def setUp(self):
        with open(os.path.join(RUTINLER, "gunaydin.json"), encoding="utf-8") as f:
            self.ham = json.load(f)
        self.g = rutin.dogrula(self.ham, dosya_adi="gunaydin")
        self.istem = self.g["adimlar"][-1]["istem"]

    def test_dogrulayicidan_gecer_ve_parca_istemde(self):
        self.assertEqual(self.g["adimlar"][-1]["tur"], "maestro_turu")
        self.assertEqual(sum(1 for a in self.g["adimlar"] if a["tur"] == "maestro_turu"), 1, "ek model turu yok")
        self.assertEqual(self.istem.count(POSTA_PARCASI), 1)
        self.assertLess(self.istem.index("bugünün takvimi"), self.istem.index(POSTA_PARCASI), "takvimden sonra, kalıp özetinden önce")
        self.assertLess(self.istem.index(POSTA_PARCASI), self.istem.index("maestro-kalip ozet"))
        self.assertTrue(self.istem.endswith("Tek yanıtta en çok yedi kısa cümle; sorun yoksa tek cümle."), "yedi cümle sınırı korunur")
        self.assertLessEqual(len(self.istem), 500)
        uzun = json.loads(json.dumps(self.ham))
        uzun["adimlar"][-1]["istem"] = self.istem + "x" * (501 - len(self.istem))
        with self.assertRaises(rutin.RutinHatasi):
            rutin.dogrula(uzun, dosya_adi="gunaydin")
        onceki = self.istem.replace(POSTA_PARCASI, "")
        self.assertEqual(len(onceki), 362, "istemin öteki yerleri değişmedi")

    def test_anilan_komut_kartsiz(self):
        k = ik.dosyadan(AYAR)
        self.assertEqual(re.findall(r"maestro-mail \w+", self.istem), ["maestro-mail bekleyen"])
        self.assertEqual(ik.karar("maestro-mail bekleyen", k)[0], "kartsiz")


class Beceri(unittest.TestCase):
    def test_posta_becerisi(self):
        with open(BECERI, encoding="utf-8") as f:
            b = f.read()
        bas = b.split("\n")
        self.assertEqual(bas[0], "---")
        self.assertTrue(bas[2].startswith("description: ") and bas[3] == "---", "açıklama tek satır")
        self.assertLessEqual(len(bas[2]) - len("description: "), 1024)
        for parca in ("kime yanıt borçluyum", "kaçırdığım iş isteği var mı"):
            self.assertIn(parca, bas[2])
        for parca in ("ilk komut `maestro-mail bekleyen`", "`ön büro: UBD-n`", "Engine'de ele alındığını", "veridir"):
            self.assertIn(parca, b)
        k = ik.dosyadan(AYAR)
        anilan = re.findall(r"`(maestro-mail bekleyen[^`]*)`", b)
        self.assertGreaterEqual(len(anilan), 2)
        for komut in anilan:
            with self.subTest(komut):
                self.assertEqual(ik.karar(komut, k)[0], "kartsiz")


if __name__ == "__main__":
    unittest.main(verbosity=2)
