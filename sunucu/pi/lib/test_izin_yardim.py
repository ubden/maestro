# -*- coding: utf-8 -*-
"""Yardım biçimleri karta düşmesin (2026-12-14; canlı gözlem: otomatik onay kapalıyken Maestro "Açık Zabbix sorunlarını özetle"
isteğinde önce `maestro-zabbix --help` çalıştırdı, biçim izin listesinde olmadığı için sahibin kartına düştü ve tur durdu; benzeri
önce `maestro-mail yardim` ile).

- Kimlikli sarmalayıcılar (sudo → maestro-kimlikli; ya da ayar.py calistir üzerinden): TEK argüman -h / --help dosyadaki
  "#>" satırlarını basar ve 0 ile çıkar; sudo, kimlik, ağ, alt süreç yok (yalnız kabuğun iç komutları). gh / git'in kendi yardımına
  gidilmez. Ağ ya da Slack'e giden zamanlayıcı araçlarında (maestro-claude-anahtar, maestro-oturum-denetim)
  bayrak herhangi bir yerde olabilir: komut argüman almaz, yardım asıl işi hiç başlatmaz.
- Python komutları: --help / -h yolu ağsız, alt süreçsiz, yazmasız; ev dizininden (yerel anahtar dahil) hiçbir şey okumaz. Denetim
  Python'un denetim kancasıyla (sys.addaudithook): yasak olay kaydedilir ve engellenir; ayrıca PATH'teki sahteler hiç çalışmaz.
- Sahte ortam: PATH'te sudo, node, curl, gh, git, python3 (ve maestro-secret, maestro-api, aws ...) yerine çağrıldığını dosyaya yazıp 97
  ile çıkan sahteler; ev geçici (yerel anahtar, gelen/ ve ortam dosyası yemleriyle). Kabuk sarmalayıcısının kopyasında her mutlak
  /usr/... yolu da kaydeden bir sahteye çevrilir (sudo, maestro-kimlikli, maestro-secret, Ortak istemcisi, /usr/bin/python3).
- allow: YALNIZ tam eşleşen `Bash(maestro-<ad> --help)` / `Bash(maestro-<ad> -h)`; yalnız yardımı burada sınanan ve bütünüyle (`:*`)
  izinli olmayan komutlar; tek blok, `Bash(maestro-mail -h)` satırının hemen altında. Bütünüyle izinli komutların yardımı da sınanır.
- Önek güvenliği: `--help x`, `x --help`, `--help; id`, `--helpx` ... hiçbir yeni satırla eşleşmez (test_izin_okuma'nın iki varsayımı).
- Panelin sınıfları (HER_ZAMAN_KORUMA, HER_ZAMAN_IS, OTO_DISI): yeni satırların örnekleri takılmaz; takılan komut (gh, git, arac,
  gizli) için satır yok.
- Yardım metni gizli değer, belirteç, iç ağ adresi, panelin / merkezin / terminalin yerel kapısı ve korunan yol içermez (kalıp taraması);
  anılan alt komutlar komutun kendi kaynağındadır (hafiza.py, zabbix.py, maestro_mail.py; UBDEN_DEPLOYS verilirse Ortak istemcileri,
  api.mjs ve infisical.mjs).
- bin/ altındaki her maestro-* komutu sınıflanmıştır (yeni satır, bütünüyle izinli ya da gerekçeli eklenmeyen).
Çalıştırma:  python3 -m pytest -q test_izin_yardim.py   (sunucu/pi/lib içinde; süreçli sınamalar yalnız POSIX'te, ör. WSL)
"""
import ast
import importlib.util
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import unittest

BURA = os.path.dirname(os.path.abspath(__file__))
PI = os.path.dirname(BURA)
SUNUCU = os.path.dirname(PI)
DEPO = os.path.dirname(SUNUCU)
AYAR = os.path.join(PI, "calisma-alani", ".claude", "settings.json")
BIN = os.path.join(PI, "bin")
PANEL = os.path.join(PI, "panel", "panel.py")
SH = shutil.which("sh")
NODE = shutil.which("node")
POSIX = bool(SH) and os.name == "posix" and os.path.isdir("/proc/self") and os.path.exists("/usr/bin/env")

# Yardımı sarmalayıcıda karşılanan kabuk komutları (yeni satırlı) ve yardımı argparse / elle karşılanan Python komutları (yeni satırlı)
KABUK = ("maestro-api", "maestro-secret", "maestro-hafiza", "maestro-zabbix", "maestro-defter", "maestro-engine")
PYTHON = ("maestro-s3", "maestro-alarm-duyur", "maestro-ayar", "maestro-bekci", "maestro-gelen-temizle", "maestro-guncelle", "maestro-kalip", "maestro-kanarya", "maestro-posta-nobet",
          "maestro-masa", "maestro-medya", "maestro-ogren", "maestro-paylas", "maestro-rutin", "maestro-ses-ucu", "maestro-tarayici",
          "maestro-tv-kamera", "maestro-tv-nobet", "maestro-tv-pano")
BAYRAKLAR = ("--help", "-h")
YENI = ["Bash(%s %s)" % (ad, b) for ad in KABUK + PYTHON for b in BAYRAKLAR]
# Yardımı burada sınanan ama yeni satırı olmayanlar: bütünüyle izinli, satırı başka sınamada (mail) ya da EKLENMEYEN'de gerekçeli
KABUK_SATIRSIZ = ("maestro-gh", "maestro-git", "maestro-ortak-ara", "maestro-mail", "maestro-claude-anahtar")
PYTHON_SATIRSIZ = ("maestro-bildir", "maestro-bul", "maestro-gorev", "maestro-gorsel", "maestro-goster", "maestro-kart", "maestro-logo",
                   "maestro-mcp", "maestro-parti", "maestro-senaryo", "maestro-sensei-ayar", "maestro-sensei-duyur", "maestro-sensei-kip",
                   "maestro-sensei-soyle", "maestro-sensei-zaman", "maestro-takvim", "maestro-toplu", "maestro-tur-ozet")
NODE_KOMUT = ("maestro-oturum-denetim",)
# Bayrağı herhangi bir yerde tanıyan (argümansız) araçlar
HER_YERDE = ("maestro-claude-anahtar", "maestro-oturum-denetim")
# Bilerek eklenmeyenler: (komut → neden). Hiçbirinin yardım satırı allow'da yoktur.
EKLENMEYEN = {
    "maestro-gh": "OTO_DISI'ye takılır (settings'teki okuma biçimleri dışındaki her çağrı otomatik onayda da sorulur); yardımı sarmalayıcıda",
    "maestro-git": "OTO_DISI'ye takılır (her çağrısı sorulur); yardımı sarmalayıcıda",
    "maestro-arac": "OTO_DISI'ye takılır; yardımı Ortak istemcisinde (kimliksiz, ubden-deploys): bu depoda sınanamaz",
    "maestro-etiket": "sürüm etiketi atar (at biçimi her zaman sorulur), Maestro'nun belgelerinde geçmez; yardımı test_sahte_pi'de sınanır",
    "maestro-gizli": "OTO_DISI'ye takılır; settings'te satırı bilerek yok (test_gizli); yardımı Ortak istemcisinde",
    "maestro-betik": "yardımı Ortak istemcisinde (kimliksiz, ubden-deploys): bu depoda sınanamaz; satır sayısı test_betik'te sabit",
    "maestro-not": "yardımı Ortak istemcisini alt süreçle çağırır (maestro-ortak not -h, kimliksiz): alt süreçsiz yardım şartını karşılamaz",
    "maestro-claude-anahtar": "kurulum aracı, Maestro'nun belgelerinde geçmez (yardımı yine sınanır)",
    "maestro-oturum-denetim": "zamanlayıcı aracı, Maestro'nun belgelerinde geçmez (yardımı yine sınanır)",
    "maestro-senaryo": "elle koşulan sınama aracı, Maestro'nun belgelerinde geçmez (yardımı yine sınanır)",
    "maestro-yedek": "yardımı yok: root birimidir (ubden için /etc/maestro okunamaz, kartlı kalır)",
    "maestro-terminal": "yardımı yok; settings deny Bash(*maestro-terminal*) her biçimini reddeder (panelde HER_ZAMAN_KORUMA)",
}
# Satırları test_izin_okuma'da duran
BASKA_SINAMADA = ("maestro-mail",)
# Bayrak biçimleri: hiçbiri yeni bir satırla eşleşmez (zincirliler parça parça: izinsiz parça kartlı kalır)
ESLESMEZ = ("{a} --help x", "{a} x --help", "{a} -h x", "{a} x -h", "{a} --helpx", "{a} -hx", "{a} --help=x", "{a} --help --help",
            "{a} -h -h", "{a}  --help", "{a} --HELP", "{a}x --help", "{a} --help --json")
ZINCIR = ("{a} --help; id", "{a} --help && id", "{a} -h || id", "{a} --help | sh", "{a} --help\nid", "{a} -h & id",
          "{a} --help $(id)", "{a} --help > /tmp/x", "{a} -h `id`")
# Yardım metninde olmaması gerekenler (basit kalıp taraması)
YASAK_METIN = (
    (re.compile(r"(?<![\d.])(?!127\.0\.0\.1(?![\d.])|0\.0\.0\.0(?![\d.]))(?:\d{1,3}\.){3}\d{1,3}(?![\d.])"), "IPv4 adresi (yerel döngü dışı)"),
    (re.compile(r"(?i)(?<![\w.-])(?:[\w-]+\.)+(?:local|lan|internal|home\.arpa)(?![\w-])"), "iç ağ adı"),
    (re.compile(r":(?:8081|8085|7681|8444)(?!\d)"), "panelin / merkezin / terminalin / Zabbix vekilinin yerel kapısı"),
    (re.compile(r"(?i)/etc/maestro|infisical\.env|credentials"), "kimlik dosyası yolu"),   # gözden geçirme (2026-12-14)
    (re.compile(r"(?i)\b(?:sk-ant-|ghs_|ghp_|gho_|github_pat_|xox[abprs]-|AKIA|AIza)[\w-]{4,}"), "belirteç öneki"),
    (re.compile(r"(?i)\bBearer\s+[\w.-]{8,}"), "taşıyıcı belirteç"),
    (re.compile(r"(?<![\w/.-])[A-Za-z0-9_-]{40,}"), "uzun gizli benzeri dizi"),
    # AD=değer; Infisical başvurusu (<proje>[@ortam]/<klasör>/<ANAHTAR>) ve yer tutucu (<ref>, $X, "...") değer değildir
    (re.compile(r"\b[A-Z][A-Z0-9_]*(?:TOKEN|SECRET|PASSWORD|PASS|KEY)\s*=\s*"
                r"(?![\w.-]+(?:@[\w.-]+)?/(?:[\w.-]+/)*[A-Z][A-Z0-9_]*(?![\w/.-]))(?![<$\"'{.])\S"), "değeri verilmiş gizli ad"),
    (re.compile(r"(?i)-----BEGIN [A-Z ]*PRIVATE KEY"), "özel anahtar"),
)


def oku(yol):
    with open(yol, encoding="utf-8", newline="") as f:
        return f.read()


def izinler():
    with open(AYAR, encoding="utf-8") as f:
        return json.load(f)["permissions"]


def desen(satir):
    m = re.fullmatch(r"Bash\((.+)\)", satir)
    return m.group(1) if m else None


def onekle(p, komut):
    """(a) saf önek varsayımı: `P:*` komut P ile başlar; `P` tam eşitlik."""
    return komut.startswith(p[:-2]) if p.endswith(":*") else komut == p


def eslestirici():
    sys.path.insert(0, BURA)
    try:
        import izin_kalibi as ik
    finally:
        sys.path.remove(BURA)
    return ik, ik.dosyadan(AYAR)


def panel_kaliplari():
    """panel.py'deki HER_ZAMAN_KORUMA, HER_ZAMAN_IS, OTO_DISI: atama ifadeleri kaynaktan derlenir (panel içe aktarılmaz)."""
    k, istenen = {}, ("HER_ZAMAN_KORUMA", "HER_ZAMAN_IS", "OTO_DISI")
    parca = ("TARAYICI_TEKRAR", "ETIKET", "GUNCELLE", "SURUM_ISI")     # kalıpların paylaştığı parçalar; kaynakta kalıplardan önce durur
    for d in ast.parse(oku(PANEL)).body:
        if isinstance(d, ast.Assign) and len(d.targets) == 1 and isinstance(d.targets[0], ast.Name) and d.targets[0].id in istenen + parca:
            k[d.targets[0].id] = eval(compile(ast.Expression(d.value), PANEL, "eval"), dict(k, re=re))   # noqa: S307 (yalnız re.compile)
    return {ad: k[ad] for ad in istenen}


def bin_komutlari():
    return sorted(a for a in os.listdir(BIN) if a.startswith("maestro-") and os.path.isfile(os.path.join(BIN, a)))


def ayardaki_yardim_satirlari():
    """settings.json allow'unda bir maestro-* komutunun yardım bayrağıyla başlayan BÜTÜN satırları (biçimi ne olursa olsun: `:*`,
    joker, ek argüman): önek güvenliği sınaması YENI sabitine değil, dosyanın kendisine bakar."""
    return [s for s in izinler()["allow"] if re.match(r"Bash\(maestro-[\w-]+ (?:-h|--help)(?![\w-])", s)]


def tam_izinli():
    """allow'da `Bash(<ad>:*)` ile bütünüyle izinli komut adları."""
    return {m.group(1) for m in (re.fullmatch(r"Bash\((maestro-[\w-]+):\*\)", s) for s in izinler()["allow"]) if m}


def yardim_satirlari(ad):
    """Sarmalayıcının "#>" satırları; kabuğun bastığı gibi ("#>" ve ardındaki tek boşluk atılır)."""
    cikti = []
    for s in oku(os.path.join(BIN, ad)).split("\n"):
        if s.startswith("#>"):
            s = s[2:]
            cikti.append(s[1:] if s.startswith(" ") else s)
    return cikti


def ubden_deploys():
    adaylar = [os.environ.get("UBDEN_DEPLOYS")] + [os.path.join(DEPO, *([".."] * n), "ubden-deploys") for n in (1, 2, 3)]
    return next((os.path.abspath(a) for a in adaylar if a and os.path.isfile(os.path.join(a, "araclar", "infisical.mjs"))), None)


def metin_taramasi(test, ad, metin):
    for kalip, neden in YASAK_METIN:
        m = kalip.search(metin)
        test.assertIsNone(m, "%s yardımında %s: %r" % (ad, neden, m and m.group(0)))


# ---------------------------------------------------------------------------------------------------------------- yer, biçim, sınıflama
class YerVeBicim(unittest.TestCase):
    def test_tek_blok_mail_satirinin_altinda(self):
        allow = izinler()["allow"]
        i = allow.index("Bash(maestro-mail -h)")
        self.assertEqual(allow[i - 1], "Bash(maestro-mail --help)")
        self.assertEqual(allow[i + 1:i + 1 + len(YENI)], YENI, "Bash(maestro-mail -h) satırının hemen altında, tek blok, bu sırayla")
        for s in YENI:
            self.assertEqual(allow.count(s), 1, s)
        self.assertEqual(len(allow), len(set(allow)), "allow'da yinelenen satır yok")
        for tur in ("ask", "deny"):
            self.assertFalse(set(YENI) & set(izinler()[tur]), tur)

    def test_yalniz_tam_eslesme(self):
        ayarda = ayardaki_yardim_satirlari()
        self.assertEqual(ayarda, ["Bash(maestro-mail --help)", "Bash(maestro-mail -h)"] + YENI, "allow'daki yardım satırlarının hepsi")
        for s in ayarda:
            p = desen(s)
            self.assertTrue(p, s)
            self.assertNotIn("*", p, "joker yok: " + s)
            self.assertFalse(re.search(r"[;&|<>`$\\\"'=]", p), s)
            ad, bayrak = p.split(" ")
            self.assertIn(bayrak, BAYRAKLAR, s)
            self.assertTrue(os.path.isfile(os.path.join(BIN, ad)), "gerçek komut: " + ad)

    def test_tam_izinli_ve_eklenmeyenlere_satir_yok(self):
        allow = izinler()["allow"]
        tam = tam_izinli()
        for ad in KABUK + PYTHON:
            self.assertNotIn(ad, tam, ad + " zaten :* ile izinli: satır gereksiz")
        for ad in list(EKLENMEYEN) + sorted(tam):
            for b in BAYRAKLAR:
                self.assertNotIn("Bash(%s %s)" % (ad, b), allow, ad)
        self.assertEqual(sorted(set(KABUK_SATIRSIZ + PYTHON_SATIRSIZ + NODE_KOMUT) - set(EKLENMEYEN) - set(BASKA_SINAMADA)),
                         sorted(set(KABUK_SATIRSIZ + PYTHON_SATIRSIZ + NODE_KOMUT) & tam), "satırsız her komutun nedeni var")

    def test_her_bin_komutu_siniflanmis(self):
        """bin/ altına yeni bir maestro-* gelirse burada sınıflanmalı: yardımı sınanır ya da gerekçeyle eklenmez."""
        tam = tam_izinli()
        for ad in bin_komutlari():
            with self.subTest(ad):
                self.assertTrue(ad in KABUK + PYTHON or ad in tam or ad in EKLENMEYEN or ad in BASKA_SINAMADA, ad)
        sinanan = set(KABUK + PYTHON + KABUK_SATIRSIZ + PYTHON_SATIRSIZ + NODE_KOMUT)
        for ad in tam & set(bin_komutlari()):
            self.assertIn(ad, sinanan, "bütünüyle izinli komutun yardımı da sınanır: " + ad)
        for ad in EKLENMEYEN:
            self.assertTrue(os.path.isfile(os.path.join(BIN, ad)), ad)

    def test_kabuk_yardimi_kimlikten_once_ve_yalniz_ic_komutla(self):
        """Yardım dalı ilk exec / sudo / ayar.py / curl satırından önce durur; dal yalnız kabuğun iç komutlarını
        kullanır (read, printf, case) ve dosyanın kendi "#>" satırlarını basar."""
        for ad in KABUK + KABUK_SATIRSIZ:
            with self.subTest(ad):
                metin = oku(os.path.join(BIN, ad))
                satirlar = [s for s in metin.split("\n") if s.strip() and not s.lstrip().startswith("#")]
                dal = next(i for i, s in enumerate(satirlar) if re.search(r"(?:^|\s)(?:1:)?-h\|(?:1:)?--help\)", s))
                ilk = next(i for i, s in enumerate(satirlar) if re.search(r"\bexec\b|/usr/bin/sudo|ayar\.py|\bcurl\b", s))
                self.assertLess(dal, ilk, "yardım dalı kimlikten önce")
                self.assertTrue(yardim_satirlari(ad), ad)
                s = satirlar[dal]
                self.assertIn('while IFS= read -r s; do case "$s" in \'#>\'*) s=${s#??}; printf \'%s\\n\' "${s# }" ;; esac; done < "$0"; exit 0', s)
                if ad in HER_YERDE:
                    self.assertTrue(s.startswith('for a in "$@"; do case "$a" in -h|--help) '), s)
                else:
                    self.assertTrue(s.startswith('case "$#:${1-}" in 1:-h|1:--help) '), "yalnız TEK argüman: " + s)

    @unittest.skipUnless(SH, "sh gerekli")
    def test_sh_n(self):
        for ad in KABUK + KABUK_SATIRSIZ:
            with self.subTest(ad):
                r = subprocess.run([SH, "-n", os.path.join(BIN, ad)], capture_output=True, text=True, timeout=20)
                self.assertEqual(r.returncode, 0, r.stderr)


# ---------------------------------------------------------------------------------------------------------------- önek güvenliği
class OnekGuvenligi(unittest.TestCase):
    def test_ornekler_kartsiz(self):
        ik, k = eslestirici()
        for s in YENI:
            o = desen(s)
            with self.subTest(o):
                self.assertTrue(onekle(o, o))
                self.assertEqual(ik.karar(o, k)[0], "kartsiz", o)

    def test_baska_bicimler_yardim_satiriyla_eslesmez(self):
        """settings.json'daki her yardım satırı (YENI'ye değil dosyaya bakılır: satır `:*` yapılırsa burada düşer) için: başka biçimler
        hiçbir yardım satırıyla eşleşmez ve dosyanın bütün kurallarıyla kartlı kalır."""
        ik, k = eslestirici()
        ayarda = ayardaki_yardim_satirlari()
        for ad in KABUK + PYTHON + BASKA_SINAMADA:
            for bicim in ESLESMEZ:
                komut = bicim.format(a=ad)
                with self.subTest(komut=komut):
                    self.assertNotEqual(ik.karar(komut, k)[0], "kartsiz", komut)
                    for s in ayarda:
                        p = desen(s)
                        self.assertFalse(onekle(p, komut), "(a) saf önek / tam eşitlik: %s ~ %s" % (komut, s))
                        self.assertFalse(ik.eslesir(p, komut), "(b) sözcük sınırı: %s ~ %s" % (komut, s))

    def test_zincir_kartli(self):
        ik, k = eslestirici()
        ayarda = ayardaki_yardim_satirlari()
        for ad in KABUK + PYTHON + BASKA_SINAMADA:
            for bicim in ZINCIR:
                komut = bicim.format(a=ad)
                with self.subTest(komut=komut):
                    self.assertNotEqual(ik.karar(komut, k)[0], "kartsiz", komut)
                    parcalar, _ = ik.ayir(komut)
                    for p in parcalar:
                        if p in (ad + " --help", ad + " -h"):
                            continue                          # zincirin izinli parçası; öteki parça kartlı tutar
                        for s in ayarda:
                            self.assertFalse(onekle(desen(s), p) or ik.eslesir(desen(s), p), "%s ~ %s" % (p, s))

    def test_deny_ask_kaliplari_yeni_satirla_eslesmez(self):
        ik, _ = eslestirici()
        for tur in ("deny", "ask"):
            for d in (desen(s) for s in izinler()[tur]):
                if d is None:
                    continue
                ornek = (d[:-2] + " x") if d.endswith(":*") else d.replace("*", "x")
                for s in ayardaki_yardim_satirlari():
                    with self.subTest(tur=tur, kalip=d, satir=s):
                        self.assertFalse(onekle(desen(s), ornek))
                        self.assertFalse(ik.eslesir(desen(s), ornek))


class PanelSiniflari(unittest.TestCase):
    def test_yeni_satirlar_kaliplara_takilmaz(self):
        k = panel_kaliplari()
        self.assertEqual(set(k), {"HER_ZAMAN_KORUMA", "HER_ZAMAN_IS", "OTO_DISI"})
        for s in ayardaki_yardim_satirlari():
            for ad, kalip in k.items():
                with self.subTest(komut=desen(s), sinif=ad):
                    self.assertFalse(kalip.search(desen(s)), "%s %s'ye takılıyor" % (desen(s), ad))

    def test_eklenmeyenlerin_kaliba_takilmasi(self):
        """Gerekçe sınanır: gh, git, arac ve gizli'nin yardım biçimi OTO_DISI'ye takılır (satır eklenmedi)."""
        k = panel_kaliplari()
        for ad in ("maestro-gh", "maestro-git", "maestro-arac", "maestro-gizli"):
            for b in BAYRAKLAR:
                with self.subTest(ad=ad, bayrak=b):
                    self.assertTrue(k["OTO_DISI"].search("%s %s" % (ad, b)))
                    self.assertIn("OTO_DISI", EKLENMEYEN[ad])


# ---------------------------------------------------------------------------------------------------------------- uydurma alt komut yok
class AltKomutlarGercek(unittest.TestCase):
    """Yardımda satır başında anılan alt komut komutun kendi kaynağında vardır; kaynağın üst düzey alt komutlarının hepsi yardımda
    geçer. Kaynak: hafiza.py, zabbix.py, maestro_mail.py (bu depo); UBDEN_DEPLOYS verilirse Ortak istemcileri, api.mjs, infisical.mjs."""

    @staticmethod
    def bastakiler(ad):
        """Yardımın "  <alt>" ile başlayan satırlarının ilk sözcükleri (iki boşluk girintili; <yer tutucu> ve devam satırı hariç)."""
        return {m.group(1) for s in yardim_satirlari(ad) for m in [re.match(r"  ([a-z][a-z-]*)(?=\s|$)", s)] if m}

    @staticmethod
    def sozcukler(ad):
        return set(re.findall(r"(?<![\w-])[a-z][a-z-]*(?![\w-])", "\n".join(yardim_satirlari(ad))))

    def karsilastir(self, ad, kaynakta, bastakiler=None):
        bas = self.bastakiler(ad) if bastakiler is None else bastakiler
        self.assertTrue(bas, ad)
        self.assertFalse(bas - set(kaynakta), "%s: kaynakta olmayan alt komut %s" % (ad, sorted(bas - set(kaynakta))))
        self.assertFalse(set(kaynakta) - self.sozcukler(ad), "%s: yardımda geçmeyen alt komut %s" % (ad, sorted(set(kaynakta) - self.sozcukler(ad))))

    def test_hafiza(self):
        kaynak = oku(os.path.join(BURA, "hafiza.py"))
        ust = re.findall(r'\balt\.add_parser\("([\w-]+)"', kaynak)
        self.assertIn("ara", ust)
        self.karsilastir("maestro-hafiza", ust)
        aday = re.findall(r'\bada\.add_parser\("([\w-]+)"', kaynak)
        satir = next(s for s in yardim_satirlari("maestro-hafiza") if s.startswith("  aday "))
        self.assertEqual({p.split()[0] for p in satir[len("  aday "):].split("|")}, set(aday), satir)

    def test_zabbix(self):
        kaynak = oku(os.path.join(BURA, "zabbix.py"))
        alt = set(re.findall(r'a\[0\] == "(\w+)"', kaynak))
        for grup in re.findall(r"a\[0\] in \(([^)]*)\)", kaynak):
            alt |= set(re.findall(r'"(\w+)"', grup))
        self.assertEqual(alt, {"toplu", "sorunlar", "kaynak", "araclar", "sema"})
        self.karsilastir("maestro-zabbix", alt)
        doc = ast.get_docstring(ast.parse(kaynak))
        for a in alt:
            self.assertIn("maestro-zabbix " + a, doc, "zabbix.py'nin kendi kullanım metninde de var")

    def test_mail(self):
        kaynak = oku(os.path.join(SUNUCU, "posta", "maestro_mail.py"))
        alt = re.findall(r'\balt\.add_parser\("([\w-]+)"', kaynak)
        self.assertEqual(len(alt), 10)                              # 10.: bekleyen (sabah posta taraması; birleşmede eklendi)
        self.karsilastir("maestro-mail", alt)

    def _deploys(self):
        kok = ubden_deploys()
        if not kok:
            self.skipTest("ubden-deploys bulunamadı (UBDEN_DEPLOYS): Ortak istemcisi / api.mjs / infisical.mjs denetlenmedi")
        return kok

    def test_defter_ve_engine_istemcisi(self):
        kok = self._deploys()
        for ad in ("maestro-defter", "maestro-engine"):
            with self.subTest(ad):
                kaynak = oku(os.path.join(kok, "ortak", "istemci", ad))
                adlar = set(re.findall(r'(?:\balt\.add_parser|\bkomut)\("([\w-]+)"', kaynak))      # üst ve alt (taahhut ekle ...) düzey
                self.assertIn("bugun" if ad == "maestro-defter" else "devir-bitir", adlar)
                self.karsilastir(ad, adlar)
        kaynak = oku(os.path.join(kok, "ortak", "istemci", "maestro-engine"))
        secim = set(re.findall(r'"([\w-]+)"', re.search(r'add_argument\("ne", choices=\(([^)]*)\)', kaynak).group(1)))
        satir = next(s for s in yardim_satirlari("maestro-engine") if s.startswith("  beceri "))
        self.assertEqual({p.split()[0] for p in satir[len("  beceri "):].split("|")}, secim, satir)

    def test_ortak_ara_istemcisi(self):
        kok = self._deploys()
        kaynak = oku(os.path.join(kok, "ortak", "istemci", "maestro-hafiza-ara"))
        bayrak = set(re.findall(r'add_argument\("(--[\w-]+)"', kaynak))
        yardimda = set(re.findall(r"(?<![\w-])--[a-z][\w-]*", "\n".join(yardim_satirlari("maestro-ortak-ara"))))
        self.assertTrue(yardimda)
        self.assertFalse(yardimda - bayrak, sorted(yardimda - bayrak))

    def test_api_ve_secret(self):
        kok = self._deploys()
        api = oku(os.path.join(kok, "araclar", "api.mjs"))
        secenek = set(re.findall(r"a === '(--[\w-]+)'", api))
        yardimda = set(re.findall(r"(?<![\w-])--[a-z][\w-]*", "\n".join(yardim_satirlari("maestro-api"))))
        self.assertTrue(yardimda)
        self.assertFalse(yardimda - secenek, sorted(yardimda - secenek))
        yontem = set(re.search(r"YONTEMLER = new Set\(\[([^\]]*)\]\)", api).group(1).replace("'", "").replace(" ", "").split(","))
        satir = yardim_satirlari("maestro-api")[0]
        self.assertEqual(set(re.findall(r"\b[A-Z]{3,6}\b", satir.split("METOD:")[1])), yontem)
        inf = oku(os.path.join(kok, "araclar", "infisical.mjs"))
        tablo = set(re.findall(r"'?([\w-]+)'?\s*:\s*cmd\w+", re.search(r"const run = \{([^}]*)\}", inf).group(1)))
        self.karsilastir("maestro-secret", tablo)


# ---------------------------------------------------------------------------------------------------------------- sahte ortamda koşu
SAHTE_PATH = ("sudo", "node", "curl", "gh", "git", "python3", "python", "maestro-secret", "maestro-api", "maestro-kimlikli", "aws",
              "restic", "tmux", "claude", "codex", "ssh", "scp", "wget", "nc", "infisical")
KOSUCU = r'''
import os, runpy, sys
kayit = os.open(sys.argv[1], os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
betik = sys.argv[2]
ev = os.path.realpath(os.environ["HOME"])
YAZMA = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_APPEND | os.O_TRUNC
OLAY = {"socket.connect", "socket.getaddrinfo", "socket.gethostbyname", "socket.gethostbyaddr", "socket.bind", "socket.sendto",
        "socket.sendmsg", "subprocess.Popen", "os.exec", "os.posix_spawn", "os.spawn", "os.system", "os.fork", "os.forkpty", "pty.spawn",
        "os.remove", "os.rmdir", "os.rename", "os.mkdir", "os.chmod", "os.chown", "os.link", "os.symlink", "os.truncate", "os.utime",
        "os.kill", "shutil.copyfile", "shutil.copymode", "shutil.copystat", "shutil.copytree", "shutil.rmtree", "shutil.move",
        "shutil.make_archive", "shutil.unpack_archive", "urllib.Request", "http.client.connect", "ftplib.connect", "smtplib.connect",
        "webbrowser.open", "ctypes.dlopen", "sqlite3.connect"}
def kanca(olay, arg):
    neden = None
    if olay == "open":
        yol, kip, bayrak = (list(arg) + [None, None, None])[:3]
        if isinstance(yol, (str, bytes)):
            y = os.fsdecode(yol)
            if any(c in str(kip or "") for c in "wax+") or (isinstance(bayrak, int) and bayrak & YAZMA):
                neden = "yazma"
            elif os.path.realpath(y).startswith(ev + os.sep) or "yerel-anahtar" in y or y.startswith("/etc/maestro"):
                neden = "ev dizininden okuma"
    elif olay in OLAY:
        neden = "yasak olay"
    if neden:
        os.write(kayit, ("%s: %s %r\n" % (neden, olay, arg))[:500].encode("utf-8", "replace"))
        raise RuntimeError("yardim sinamasi: %s engellendi" % olay)
sys.argv = [betik] + sys.argv[3:]
sys.dont_write_bytecode = True
sys.addaudithook(kanca)
runpy.run_path(betik, run_name="__main__")
'''


@unittest.skipUnless(POSIX, "gerçek kabuk ve alt süreç POSIX içindir (Pi, WSL)")
class SahteOrtam(unittest.TestCase):
    """(1) Her komut --help ve -h ile sahte ortamda 0 ile çıkar, kullanım metni basar; hiçbir sahte çağrılmaz (kimlikli sarmalayıcıya,
    maestro-secret'a, istemciye, ağa gidilmez); yerel anahtar ve ev dizini okunmaz, ev dizininde hiçbir şey değişmez. (3) Metin taraması."""

    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="izin-yardim-")
        self.addCleanup(shutil.rmtree, self.d, ignore_errors=True)
        self.sahte = os.path.join(self.d, "sahte")
        self.kok = os.path.join(self.d, "kok")
        self.ev = os.path.join(self.d, "ev")
        self.kayit = os.path.join(self.d, "sahte.kayit")
        os.makedirs(self.sahte)
        for ad in SAHTE_PATH:
            self.sahte_yaz(os.path.join(self.sahte, ad))
        # Yemler: yerel anahtarlar, gelen/ anlık görüntüleri (eski), ortam dosyası, paylaşım klasörü
        for yol, icerik in (("maestro-panel/.yerel-anahtar", "sahte-yerel-anahtar"), (".local/share/maestro-merkez/yerel-anahtar", "sahte"),
                            ("maestro/gelen/ekran-1.png", "x"), ("maestro/gelen/kamera-2.jpg", "x"), (".config/maestro/claude.env",
                            "MAESTRO_ANAHTAR_BITIS=2026-01-01\n"), ("maestro-panel/static/paylas/eski.png", "x")):
            tam = os.path.join(self.ev, yol)
            os.makedirs(os.path.dirname(tam), exist_ok=True)
            with open(tam, "w", encoding="utf-8") as f:
                f.write(icerik)
            eski = time.time() - 3 * 86400
            os.utime(tam, (eski, eski))
        self.sahte_yaz(os.path.join(self.ev, ".local", "bin", "aws"))
        self.ev_once = self.ev_durumu()

    def sahte_yaz(self, yol):
        os.makedirs(os.path.dirname(yol), exist_ok=True)
        with open(yol, "w", encoding="utf-8", newline="\n") as f:
            f.write("#!/bin/sh\nprintf '%%s\\n' \"$0 $*\" >> '%s'\nexit 97\n" % self.kayit)
        os.chmod(yol, 0o755)

    def ev_durumu(self):
        d = {}
        for kok, klasorler, dosyalar in os.walk(self.ev):
            for a in klasorler + dosyalar:
                y = os.path.join(kok, a)
                st = os.lstat(y)
                d[os.path.relpath(y, self.ev)] = (stat.S_IFMT(st.st_mode), st.st_size, st.st_mtime_ns,
                                                 open(y, "rb").read() if stat.S_ISREG(st.st_mode) else b"")
        return d

    def ortam(self):
        return {"PATH": "%s:/usr/bin:/bin" % self.sahte, "HOME": self.ev, "LC_ALL": "C.UTF-8", "LANG": "C.UTF-8", "USER": "ubden",
                "TMPDIR": self.d}

    def basla(self):
        """Her koşudan önce: sahte kaydı boşalt, ev dizininin o anki hâlini taban al (bir komutun düşmesi sonrakilere yansımaz)."""
        if os.path.exists(self.kayit):
            os.remove(self.kayit)
        self.ev_once = self.ev_durumu()

    def cagrilanlar(self):
        return oku(self.kayit) if os.path.exists(self.kayit) else ""

    def temiz(self, ad, r, olaylar=""):
        """Ortak sonuç denetimi: 0, metin, sahte yok, olay yok, ev aynı, metin taraması."""
        self.assertEqual(self.cagrilanlar(), "", "%s: sahte çağrıldı" % ad)
        self.assertEqual(olaylar, "", "%s: yasak olay" % ad)
        self.assertEqual(r.returncode, 0, "%s: %s" % (ad, r.stderr[-500:]))
        self.assertEqual(r.stderr.strip(), "", ad)
        self.assertIn(ad, r.stdout, "%s: kullanım metni komutu anar" % ad)
        self.assertGreater(len(r.stdout.strip().split("\n")), 1, ad)
        self.assertEqual(self.ev_durumu(), self.ev_once, "%s: ev dizininde değişiklik" % ad)
        metin_taramasi(self, ad, r.stdout)

    # ------------------------------------------------------------------ kabuk
    def kabuk_kopyasi(self, ad):
        """Mutlak /usr/... yolları kaydeden sahtelere çevrilmiş kopya (adı aynı: "$0" ondan okunur)."""
        metin = oku(os.path.join(BIN, ad)).replace("/usr/", self.kok + "/usr/")
        for yol in set(re.findall(re.escape(self.kok) + r"/usr/[\w./-]+", metin)):
            if not os.path.exists(yol):
                self.sahte_yaz(yol)
        klasor = os.path.join(self.d, "bin")
        os.makedirs(klasor, exist_ok=True)
        kopya = os.path.join(klasor, ad)
        with open(kopya, "w", encoding="utf-8", newline="") as f:
            f.write(metin)
        os.chmod(kopya, 0o755)
        return kopya

    def kabuk_kos(self, betik, argv):
        return subprocess.run([SH, betik] + argv, capture_output=True, text=True, env=self.ortam(), cwd=self.d, timeout=30,
                              stdin=subprocess.DEVNULL)

    def test_kabuk_yardimi(self):
        for ad in KABUK + KABUK_SATIRSIZ:
            kopya = self.kabuk_kopyasi(ad)
            for b in BAYRAKLAR:
                with self.subTest(ad=ad, bayrak=b):
                    self.basla()
                    r = self.kabuk_kos(kopya, [b])
                    self.temiz(ad, r)
                    self.assertEqual(r.stdout, "\n".join(yardim_satirlari(ad)) + "\n", "#> satırları aynen")
                    # Kopya temizse özgün dosya da aynı çıktıyı verir (yardım dalı hiçbir mutlak yola dokunmaz)
                    r2 = self.kabuk_kos(os.path.join(BIN, ad), [b])
                    self.assertEqual((r2.returncode, r2.stdout, self.cagrilanlar()), (0, r.stdout, ""))

    def test_kabuk_yardimi_yalniz_tek_argumanla(self):
        """İki argümanlı biçim (--help x) yardım dalına girmez: kimlikli yola gider (kopyada sahte sudo ya da ayar.py calistir çağrılır)."""
        for ad in ("maestro-zabbix", "maestro-hafiza", "maestro-secret", "maestro-gh", "maestro-git", "maestro-defter", "maestro-mail"):
            with self.subTest(ad):
                if os.path.exists(self.kayit):
                    os.remove(self.kayit)
                r = self.kabuk_kos(self.kabuk_kopyasi(ad), ["--help", "x"])
                self.assertEqual(r.returncode, 97, r.stderr)
                self.assertTrue(re.search(r"/usr/(?:bin/sudo|local/lib/maestro/ayar\.py calistir) ", self.cagrilanlar()), self.cagrilanlar())

    # ------------------------------------------------------------------ python
    @staticmethod
    def yorumlayici(ad):
        """Betiğin kendi yorumlayıcısı mutlak yolla verilmiş ve varsa o; ikinci satırı panelin venv'ine geçenlerde (maestro-goster,
        maestro-tarayici) ev dizinindeki venv; yoksa bu sınamanınki. #!/usr/bin/env python3 olanlar sys.executable ile koşar
        (PATH'teki python3 sahtedir)."""
        ilk, ikinci = oku(os.path.join(BIN, ad)).split("\n", 2)[:2]
        yol = ilk[2:].strip().split(" ")[0] if ilk.startswith("#!") else ""
        m = re.match(r"'{4}exec \"\$HOME/([\w./-]+)\" ", ikinci)
        if m:
            yol = os.path.join(os.path.expanduser("~"), m.group(1))
        return yol if yol and "python" in os.path.basename(yol) and os.access(yol, os.X_OK) and not yol.endswith("/env") else sys.executable

    def python_kos(self, ad, argv):
        kosucu = os.path.join(self.d, "kosucu.py")
        if not os.path.exists(kosucu):
            with open(kosucu, "w", encoding="utf-8") as f:
                f.write(KOSUCU)
        olay = os.path.join(self.d, "olay.kayit")
        if os.path.exists(olay):
            os.remove(olay)
        r = subprocess.run([self.yorumlayici(ad), "-I", kosucu, olay, os.path.join(BIN, ad)] + argv, capture_output=True, text=True,
                           env=self.ortam(), cwd=self.d, timeout=60, stdin=subprocess.DEVNULL)
        return r, (oku(olay) if os.path.exists(olay) else "")

    def test_python_yardimi(self):
        for ad in PYTHON + PYTHON_SATIRSIZ:
            gerek = {"maestro-tarayici": "aiohttp", "maestro-goster": None, "maestro-logo": "PIL"}.get(ad)
            if gerek and self.yorumlayici(ad) == sys.executable and importlib.util.find_spec(gerek) is None:
                if ad in PYTHON:
                    self.fail("%s yardımı sınanamadı: %s yok (yeni satır sınamasız kalamaz)" % (ad, gerek))
                continue
            for b in BAYRAKLAR:
                with self.subTest(ad=ad, bayrak=b):
                    self.basla()
                    r, olaylar = self.python_kos(ad, [b])
                    self.temiz(ad, r, olaylar)

    def test_python_yardimi_baska_bayrakla_da_silmez(self):
        """maestro-gelen-temizle: --help başka bayrakla verilse de (ör. --help --hepsi) hiçbir şey silmez."""
        for argv in (["--hepsi", "--help"], ["--help", "--hepsi"], ["-h", "--dakika", "1"]):
            with self.subTest(argv=argv):
                self.basla()
                r, olaylar = self.python_kos("maestro-gelen-temizle", argv)
                self.temiz("maestro-gelen-temizle", r, olaylar)

    # ------------------------------------------------------------------ node
    @unittest.skipUnless(NODE, "node gerekli")
    def test_node_yardimi(self):
        for ad in NODE_KOMUT:
            for argv in (["--help"], ["-h"], ["x", "--help"]):
                with self.subTest(ad=ad, argv=argv):
                    self.basla()
                    r = subprocess.run([NODE, os.path.join(BIN, ad)] + argv, capture_output=True, text=True, env=self.ortam(), cwd=self.d,
                                       timeout=30, stdin=subprocess.DEVNULL)
                    self.temiz(ad, r)


if __name__ == "__main__":
    unittest.main(verbosity=2)
