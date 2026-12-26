# -*- coding: utf-8 -*-
"""Topluluk belgelerinin denetimi: README'lerde ve belgeler/ altındaki sayfalarda göreli bağlantılar, görseller ve başlık çapaları yerinde mi;
görsel kılavuzun iki dili aynı adımları, görselleri ve komutları taşıyor mu. Ağ kullanmaz, dış adresleri denetlemez.
Çalıştırma: python -m unittest test_belgeler -v (sunucu/pi/lib içinde)."""
import glob
import os
import re
import unittest
from urllib.parse import unquote

DEPO_KOKU = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", ".."))
README = ("README.md", "README.tr.md")
KILAVUZ = ("belgeler/gorsel-kilavuz.md", "belgeler/visual-guide.md")

BLOK = re.compile(r"^(```+)[^\n]*\n.*?^\1[ \t]*$", re.M | re.S)
BAGLANTI = re.compile(r"\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)|(?:src|href)=\"([^\"]+)\"")


def oku(yol):
    with open(os.path.join(DEPO_KOKU, yol), encoding="utf-8") as f:
        return f.read()


def capalar(metin):
    """GitHub'ın başlıklara verdiği çapalar (yinelenen başlık -1, -2 … alır)."""
    sonuc, sayi = set(), {}
    for baslik in re.findall(r"^#{1,6}[ \t]+(.+?)[ \t]*#*$", BLOK.sub("", metin), re.M):
        baslik = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", baslik)
        c = re.sub(r"[^\w\- ]", "", baslik.strip().lower()).replace(" ", "-")
        n = sayi.get(c, 0)
        sayi[c] = n + 1
        sonuc.add("%s-%d" % (c, n) if n else c)
    return sonuc


def baglantilar(metin):
    """Kod blokları ve satır içi kod dışındaki göreli bağlantı ve görseller."""
    metin = re.sub(r"`[^`\n]*`", "", BLOK.sub("", metin))
    hepsi = [a or b for a, b in BAGLANTI.findall(metin)]
    return [h for h in hepsi if not re.match(r"[a-z][a-z0-9+.-]*:|//", h, re.I)]


def kirik(yol, metin):
    """yol sayfasındaki kırık bağlantılar: dosya yok, depo dışına çıkıyor ya da başlık yok."""
    sorun = []
    for h in baglantilar(metin):
        dosya, _, capa = unquote(h).partition("#")
        hedef = os.path.normpath(os.path.join(DEPO_KOKU, os.path.dirname(yol), dosya)) if dosya else os.path.join(DEPO_KOKU, yol)
        if hedef != DEPO_KOKU and not hedef.startswith(DEPO_KOKU + os.sep):
            sorun.append("%s: %s depo dışına çıkıyor" % (yol, h))
        elif not os.path.exists(hedef):
            sorun.append("%s: %s yok" % (yol, h))
        elif capa and hedef.endswith(".md") and capa not in capalar(metin if not dosya else oku(hedef)):
            sorun.append("%s: %s başlığı yok" % (yol, h))
    return sorun


def adimlar(metin):
    return [int(n) for n in re.findall(r"^## (\d+)\. ", BLOK.sub("", metin), re.M)]


def adim_govdeleri(metin):
    """Numaralı her adımın gövdesi, sonraki ikinci düzey başlığa kadar."""
    return [p for p in re.split(r"^(?=## )", metin, flags=re.M) if re.match(r"## \d+\. ", p)]


class BaglantiSinamasi(unittest.TestCase):
    def test_goreli_baglantilar_yerinde(self):
        sayfalar = list(README) + ["CONTRIBUTING.md", "SECURITY.md"] + sorted(
            os.path.relpath(p, DEPO_KOKU).replace(os.sep, "/") for p in glob.glob(os.path.join(DEPO_KOKU, "belgeler", "*.md")))
        for kilavuz in KILAVUZ:
            self.assertIn(kilavuz, sayfalar)
        self.assertEqual([], [s for yol in sayfalar for s in kirik(yol, oku(yol))])

    def test_denetim_kirigi_yakalar(self):
        metin = "# Bir\n[a](yok.md) [b](#iki) [c](#bir) [d](https://example.com/x)\n<img src=\"belgeler/yok.png\">\n`[e](yok2.md)`\n```sh\n[f](yok3.md)\n```\n[g](../disari.md)\n"
        self.assertEqual(4, len(kirik("README.md", metin)))

    def test_capa_githubinki_gibi(self):
        self.assertEqual({"4b-onay-slack", "3-claude-codeu-kurun", "ayni", "ayni-1"},
                         capalar("## 4b. Onay: Slack\n## 3. Claude Code'u kurun\n## Ayni\n## `Ayni`\n```sh\n# yorum\n```\n"))

    def test_readmeler_kilavuzu_ve_birbirini_gosterir(self):
        for yol, beklenen in zip(README, (("belgeler/visual-guide.md", "README.tr.md"), ("belgeler/gorsel-kilavuz.md", "README.md"))):
            for b in beklenen:
                self.assertIn(b, baglantilar(oku(yol)), yol)


class IkiDilSinamasi(unittest.TestCase):
    """Görsel kılavuzun Türkçesi ile İngilizcesi birlikte değişir."""

    def setUp(self):
        self.tr, self.en = (oku(y) for y in KILAVUZ)

    def test_adimlar_ayni(self):
        self.assertEqual(adimlar(self.tr), adimlar(self.en))
        self.assertEqual(list(range(1, len(adimlar(self.tr)) + 1)), adimlar(self.tr))
        self.assertGreater(len(adimlar(self.tr)), 1)

    def test_her_adimin_gorselleri_ve_kod_bloklari_ayni(self):
        for no, (tr, en) in enumerate(zip(adim_govdeleri(self.tr), adim_govdeleri(self.en)), 1):
            for ad, desen in (("görsel", r"src=\"([^\"]+)\""), ("kod bloğu", r"^```(\w+)$")):
                self.assertEqual(re.findall(desen, tr, re.M), re.findall(desen, en, re.M), "%d. adım, %s" % (no, ad))
        self.assertEqual(*([b for b in baglantilar(m) if b.endswith(".png")] for m in (self.tr, self.en)))

    def test_readme_gorselleri_ayni(self):
        tr, en = ([b for b in baglantilar(oku(y)) if b.endswith(".png")] for y in README)
        self.assertEqual(tr, en)


if __name__ == "__main__":
    unittest.main()
