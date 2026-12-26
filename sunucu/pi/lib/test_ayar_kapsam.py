# -*- coding: utf-8 -*-
"""Ayar şemasının kapsam bekçisi: kod ile ayar-sema.json birbirinden ayrılmasın.

- Kodda geçen her MAESTRO_* / SLACK_* adı şemadadır, bir kümenin sırrıdır ya da KAPSAM_DISI'ndadır (yeni ayar şemaya da yazılır).
- Şemadaki bir ayar yalnız ayar.py'den okunur. Doğrudan ortamdan okuyan yer konsoldaki değeri görmez; `cihaz` ayarında ortam arka kapı
  olur (`o.get(AD, os.environ.get(AD))` da: ayar.harita() yalnız atanmış adları taşır, ops.env'de olmayan ad ortama düşer).
- Kimlik, onay kapısı ve güven sınırı ayarları `cihaz` sınıfındadır: konsoldan değişmez.

BEKLEYEN, bugün bu kurala uymayan yerlerdir ("dosya:ad", yol sunucu/pi'ye göre). Listede olmayan yeni bir yer sınamayı düşürür; liste boş
değilken uyarı basılır, düzelmiş satır uyarıda ayrıca yazar (listeden silinir).

Çalıştırma:  python -m unittest test_ayar_kapsam -v   (sunucu/pi/lib içinde)
"""
import ast
import os
import re
import sys
import unittest
import warnings

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ayar  # noqa: E402

KOK = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
AD = re.compile(r"(?:MAESTRO|SLACK)_[A-Z0-9_]+")
KABUK = re.compile(r"(?:\$\{?|process\.env\.|process\.env\[[\"'])((?:MAESTRO|SLACK)_[A-Z0-9_]+)")
DEGISKEN = "(değişken ad)"          # o.get(k, os.environ.get(k)) biçimli yardımcı: hangi adın okunduğu çağırana bağlı
OPS = "/etc/maestro/ops.env"
ATLA = {"__pycache__", "static", "node_modules"}

# Ayar olmayan adlar: sınama kapıları, dizin ve komut kancaları, süreçten sürece geçen değerler.
KAPSAM_DISI = set("""
  MAESTRO_CALISMA MAESTRO_PANEL_DIZIN MAESTRO_OTURUM_DIZINI MAESTRO_CLAUDE MAESTRO_GELEN MAESTRO_KITAPLIK MAESTRO_OGREN_KOK
  MAESTRO_MERKEZ_VERI MAESTRO_POSTA_VERI MAESTRO_RUTIN_DIZIN MAESTRO_RUTIN_DURUM MAESTRO_POSTA_NOBET_AYAR MAESTRO_POSTA_NOBET_DURUM
  MAESTRO_KALIP_DURUM MAESTRO_TUR_GUNLUGU_DOSYA MAESTRO_SENARYO_VENV MAESTRO_SENARYO_CLAUDE
  MAESTRO_AJAN_KOMUT MAESTRO_API_KOMUT MAESTRO_ZABBIX_KOMUT MAESTRO_SENSEI_DUYUR_KOMUT MAESTRO_SENSEI_ZAMAN_KOMUT MAESTRO_DDNS_ARA
  MAESTRO_BUL_ISTEMCI MAESTRO_NOT_ISTEMCI MAESTRO_NOT_S3 MAESTRO_NOT_DURUM MAESTRO_NOT_GECICI
  MAESTRO_AYAR_SARILI MAESTRO_MEDYA_SARILI MAESTRO_YAPAN MAESTRO_GF
  MAESTRO_AJAN_ID MAESTRO_AJAN_AD MAESTRO_AJAN_HOST MAESTRO_SON_GORULME MAESTRO_CEVRIMDISI_SN
""".split())
KAPSAM_DISI_ONEK = ("MAESTRO_GUNCELLE_",)          # güncelleyicinin yolları ve sınama kapıları kendi dosyasındadır

# Yalnız cihazda (ops.env) değişen ayarlar. Bu listeden ad çıkarmak bir güvenlik kararıdır.
CIHAZ = set("""
  ORTAK_URL MAESTRO_AYAR_DB MAESTRO_KUMELER MAESTRO_KULLANICI
  MAESTRO_CF_TAKIM MAESTRO_CF_AUD MAESTRO_SAHIP_EPOSTA SLACK_YETKILI SLACK_SAHIP SLACK_SAHIP_DM MAESTRO_SLACK_SAHIP
  MAESTRO_IZIN MAESTRO_ARACLAR MAESTRO_OTO_KAPSAM MAESTRO_OTO_UZAKTA MAESTRO_MASA_OTO_SINIRLI MAESTRO_MASA_ONAY_AJAN MAESTRO_MASA_POSTA MAESTRO_MASA_POSTA_SOZLERI
  MAESTRO_MASA_POSTA_EL_SN MAESTRO_MASA_POSTA_SAATLIK MAESTRO_ONAY_SLACK MAESTRO_TERMINAL_KOMUT
  MAESTRO_KONSOL_ADRES MAESTRO_GIRIS_DENETIM MAESTRO_GITHUB_HESAPLAR MAESTRO_KENDI_ADRESLER MAESTRO_GH_ACIK MAESTRO_TV_AJAN MAESTRO_GITHUB_BOT
  MAESTRO_MASA_IZINLI
  MAESTRO_MASA_PANEL MAESTRO_MASA_PANEL_ANAHTAR MAESTRO_CSP_CERCEVE MAESTRO_ZABBIX_SSH
  MAESTRO_TV_APK_IMZA MAESTRO_AJAN_INDIR MAESTRO_KOPMA_KANCASI
""".split())

BEKLEYEN = set("""
lib/senaryo.py:MAESTRO_DURUM_DIZINI
lib/sensei_kopru.py:MAESTRO_SENSEI_AJAN
slack/slack.py:MAESTRO_PANEL
slack/slack.py:MAESTRO_POSTA_KOK
slack/slack.py:SLACK_KANAL_ANMA
slack/slack.py:SLACK_SAHIP
slack/slack.py:SLACK_SAHIP_DM
slack/slack.py:SLACK_YABANCI_METINLER
slack/slack.py:SLACK_YABANCI_YANIT
slack/slack.py:SLACK_YETKILI
""".strip().split("\n")) - {""}


def dosyalar():
    """(sunucu/pi'ye göre yol, metin, python mu): sınamalar ve ayar.py dışındaki kod ve betikler."""
    for d, altlar, adlar in os.walk(KOK):
        altlar[:] = sorted(a for a in altlar if a not in ATLA)
        for ad in sorted(adlar):
            yol = os.path.join(d, ad)
            kisa = os.path.relpath(yol, KOK).replace(os.sep, "/")
            if ad.startswith("test_") or ad.endswith(".test.mjs") or kisa == "lib/ayar.py" or "." in ad and not ad.endswith((".py", ".mjs", ".sh")):
                continue
            with open(yol, "rb") as f:
                metin = f.read().decode("utf-8", "replace")
            if ad.endswith(".py") or "python" in metin.split("\n", 1)[0] and metin.startswith("#!"):
                yield kisa, metin, True
            elif metin.startswith("#!") or ad.endswith((".mjs", ".sh")):
                yield kisa, metin, False


def _ortam_mi(d):
    return isinstance(d, ast.Attribute) and d.attr == "environ" or isinstance(d, ast.Name) and d.id == "environ"


def _ortamdan(d):
    """Ortamdan okuyan ifadenin ad düğümü (os.environ.get(X), .pop(X), os.environ[X], os.getenv(X)) ya da None."""
    if isinstance(d, ast.Subscript) and isinstance(d.ctx, ast.Load) and _ortam_mi(d.value):
        return d.slice
    if isinstance(d, ast.Call) and d.args and isinstance(d.func, ast.Attribute):
        if d.func.attr in ("get", "pop") and _ortam_mi(d.func.value) or d.func.attr == "getenv":
            return d.args[0]
    return None


def tara(metin, python, sema):
    """(geçen MAESTRO_*/SLACK_* adları, ayar.py'yi atlayan okumalar)."""
    if not python:
        adlar = set(KABUK.findall(metin))
        return adlar, {a for a in adlar if a in sema}
    agac = ast.parse(metin)
    adlar, atlayan = set(), set()
    yedek = {id(x) for d in ast.walk(agac) if isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute) and d.func.attr == "get"
             and not _ortam_mi(d.func.value) for x in d.args[1:]}             # o.get(AD, os.environ.get(AD))
    for d in ast.walk(agac):
        if isinstance(d, ast.Constant) and isinstance(d.value, str) and AD.fullmatch(d.value):
            adlar.add(d.value)
        if isinstance(d, ast.Call) and isinstance(d.func, ast.Name) and d.func.id == "open" and d.args and getattr(d.args[0], "value", None) == OPS:
            atlayan.add(OPS)
        ad = _ortamdan(d)
        if ad is None:
            continue
        if not isinstance(ad, ast.Constant):
            if id(d) in yedek:
                atlayan.add(DEGISKEN)
        elif ad.value in sema and (id(d) not in yedek or sema[ad.value]["sinif"] == "cihaz"):
            atlayan.add(ad.value)
    return adlar, atlayan


class Tarama(unittest.TestCase):
    SEMA = {"MAESTRO_A": {"sinif": "olagan"}, "MAESTRO_K": {"sinif": "cihaz"}}

    def atlayan(self, metin, python=True):
        return tara(metin, python, self.SEMA)[1]

    def test_dogrudan_ortam(self):
        for m in ('os.environ.get("MAESTRO_A")', 'os.environ["MAESTRO_A"]', 'os.getenv("MAESTRO_A", "1")', 'environ.pop("MAESTRO_A", "")'):
            self.assertEqual(self.atlayan(m), {"MAESTRO_A"}, m)
        for m in ('ayar.al("MAESTRO_A")', 'os.environ["MAESTRO_A"] = "1"', 'os.environ.get("MAESTRO_BASKA")', 'o.get("MAESTRO_K")'):
            self.assertEqual(self.atlayan(m), set(), m)

    def test_ortam_yedegi_yalniz_cihaz_ayarinda_ve_degisken_adda(self):
        self.assertEqual(self.atlayan('o.get("MAESTRO_A", os.environ.get("MAESTRO_A", "1"))'), set())
        self.assertEqual(self.atlayan('ops_env().get("MAESTRO_K", os.environ.get("MAESTRO_K"))'), {"MAESTRO_K"})
        self.assertEqual(self.atlayan("o.get(k, os.environ.get(k, ''))"), {DEGISKEN})
        self.assertEqual(self.atlayan('open("/etc/maestro/ops.env")'), {OPS})

    def test_kabuk_ve_node(self):
        self.assertEqual(self.atlayan('x="${MAESTRO_A:-1}" y=$MAESTRO_K z=$MAESTRO_BASKA', False), {"MAESTRO_A", "MAESTRO_K"})
        self.assertEqual(self.atlayan("process.env.MAESTRO_A || 7", False), {"MAESTRO_A"})


@unittest.skipUnless(os.path.isdir(os.path.join(KOK, "panel")) and os.path.isdir(os.path.join(KOK, "bin")), "depo dışında: kod ağacı yok")
class Kapsam(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        s = ayar.sema()
        cls.sema, cls.kumeler = s["ayarlar"], s["kumeler"]
        cls.sirlar = {x for k in cls.kumeler.values() for x in k["sir"]}
        cls.kod = {yol: tara(metin, python, cls.sema) for yol, metin, python in dosyalar()}

    def test_kod_agaci_gercekten_tarandi(self):
        self.assertGreater(len(self.kod), 40)
        self.assertIn("panel/panel.py", self.kod)
        self.assertIn("bin/maestro-ayar", self.kod)

    def test_koddaki_her_ad_semada_ya_da_kapsam_disi(self):
        bilinen = set(self.sema) | self.sirlar | KAPSAM_DISI
        yeni = sorted("%s:%s" % (yol, a) for yol, (adlar, _) in self.kod.items() for a in adlar - bilinen if not a.startswith(KAPSAM_DISI_ONEK))
        self.assertEqual(yeni, [], "ayarsa ayar-sema.json'a, değilse KAPSAM_DISI'na yazılır")

    def test_kapsam_disi_ile_sema_ayrik(self):
        self.assertEqual(sorted(KAPSAM_DISI & set(self.sema)), [])
        self.assertEqual([a for a in self.sema if a.startswith(KAPSAM_DISI_ONEK)], [])

    def test_guven_siniri_cihaz_sinifinda(self):
        for ad in sorted(CIHAZ | {"MAESTRO_SIR_" + s for s in self.sirlar}):
            with self.subTest(ad):
                self.assertEqual(self.sema.get(ad, {}).get("sinif"), "cihaz")

    def test_ayar_yalniz_ayar_katmanindan_okunur(self):
        bugun = {"%s:%s" % (yol, a) for yol, (_, atlayan) in self.kod.items() for a in atlayan if a not in self.sirlar}
        self.assertEqual(sorted(bugun - BEKLEYEN), [], "ayar.al(ad) kullanılır (kabuk ve node: ayar.py al)")
        if BEKLEYEN:
            biten = sorted(BEKLEYEN - bugun)
            warnings.warn("ayar katmanını atlayan %d yer bekliyor%s" % (len(BEKLEYEN & bugun), "; düzelmiş, BEKLEYEN'den silinmeli: " + ", ".join(biten) if biten else ""))


if __name__ == "__main__":
    unittest.main()
