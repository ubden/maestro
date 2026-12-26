# -*- coding: utf-8 -*-
"""Salt okuyan alt komutların kartsız izin satırları (2026-12-14; eşitlik dökümünün "(e) izin listesi" satırları + canlıda görülen yardım).

Eklenen her allow satırı (YENI) için:
- Satır settings.json allow'unda tek bir blok olarak, `Edit(raporlar/beceri/**)` satırının hemen altında ve bir kez durur.
- Karşılığı gerçek bir alt komuttur ve o alt komut hiçbir koşulda yazmaz / göndermez / silmez / gizli değer basmaz: kaynaktan (bin/,
  lib/, sunucu/komut, sunucu/posta) ya da davranıştan (geçici dizinde koşu) doğrulanır.
- Önek güvenliği iki varsayım altında: (a) `Bash(P:*)` saf önek, `Bash(P)` tam eşitlik; (b) sözcük sınırı (izin_kalibi; Pi'deki Claude
  Code 2.1.332'de böyle sınandı, ek/izinler.ek.json). Bilinen yazan / gönderen / silen alt komut örneklerinin hiçbiri yeni bir satırla
  eşleşmez ve izin_kalibi'na göre kartlı kalır. Yazan bayrağı aynı önekle verilebilen komutlar (`maestro-gelen-temizle`, `maestro-kanarya`,
  `maestro-bekci`, `maestro-guncelle`, `maestro-s3`, `maestro-mail`) yalnız tam eşleşen dar biçimle yazılır.
- deny / ask gölgelenmez: deny ve ask kalıplarının örnek komutları yeni satırlarla eşleşmez; yeni satırın örneğine deny / ask tetikleyicisi
  eklenince (ör. `-merkez`) yine reddedilir / kartlı kalır.
- Panelin kendi sınıfları (panel.py HER_ZAMAN_KORUMA, HER_ZAMAN_IS, OTO_DISI; kaynaktan derlenir, panel içe aktarılmaz): yeni satırların
  örnek komutlarından hiçbiri bu kalıplara takılmaz.
Bilerek EKLENMEYENLER (gerekçesi EKLENMEYEN sözlüğünde): `maestro-medya video_durum` (iptal=true işi iptal eder), `maestro-s3 <profil> s3 ls`
(`--endpoint-url` / `--debug` ile anahtar kimliği başka adrese ya da çıktıya gider; dar biçim yazılamaz), `maestro-guncelle fark` (depoları
çeker, durum dosyasına yazar; `--bildir` bildirim gönderir; `fark HEDEF` "incelendi" kaydı yazar), `maestro-defter yetki denetle` (her çağrı
günlüğe yazar; kaydet=true günlük sınırdan düşer) ve `eslestir` (`--uygula` yazar), Grafana / Chatwoot / OPNsense POST okumaları (panelin
OTO_DISI'sine ve Chatwoot'ta HER_ZAMAN_IS'e takılır; panel.py'ye dokunulmaz), `maestro-mail yardim` (böyle bir alt komut yok).
Çalıştırma:  python -W error -m unittest test_izin_okuma -v   (sunucu/pi/lib içinde). ubden-deploys'taki infisical.mjs denetimi için
UBDEN_DEPLOYS=<depo kökü> (verilmezse depo kökünün üst klasörlerinde aranır; bulunamazsa o alt denetim atlanır).
"""
import ast
import contextlib
import importlib.machinery
import importlib.util
import io
import json
import os
import re
import shutil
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

# allow satırı → kartsız geçmesi gereken örnek komutlar (gerçek kullanım biçimleri)
YENI = {
    "Bash(maestro-medya ses_listele:*)": ("maestro-medya ses_listele dil=tr", "maestro-medya ses_listele dil=tr cinsiyet=erkek --json"),
    "Bash(maestro-medya belge_sablon_listele:*)": ("maestro-medya belge_sablon_listele", "maestro-medya belge_sablon_listele sablon=aciklayici"),
    "Bash(maestro-medya artefakt_ara:*)": ("maestro-medya artefakt_ara gorunum=video", "maestro-medya artefakt_ara sorgu=brag --json"),
    "Bash(maestro-medya artefakt_oku:*)": ("maestro-medya artefakt_oku id=a_0000000000000001", "maestro-medya artefakt_oku id=a_0000000000000001 kaynak=true"),
    "Bash(maestro-secret harita:*)": ("maestro-secret harita", "maestro-secret harita ornek"),
    "Bash(maestro-ajan surum-bilgi:*)": ("maestro-ajan surum-bilgi", "maestro-ajan surum-bilgi --json"),
    "Bash(maestro-guncelle durum)": ("maestro-guncelle durum",),
    "Bash(maestro-kanarya durum)": ("maestro-kanarya durum",),
    "Bash(maestro-kanarya durum --json)": ("maestro-kanarya durum --json",),
    "Bash(maestro-bekci durum)": ("maestro-bekci durum",),
    "Bash(maestro-bekci durum --json)": ("maestro-bekci durum --json",),
    "Bash(maestro-gelen-temizle --kuru)": ("maestro-gelen-temizle --kuru",),
    "Bash(maestro-gelen-temizle --kuru --hepsi)": ("maestro-gelen-temizle --kuru --hepsi",),
    "Bash(maestro-s3 liste)": ("maestro-s3 liste",),
    "Bash(maestro-mail --help)": ("maestro-mail --help",),
    "Bash(maestro-mail -h)": ("maestro-mail -h",),
}
# Bilinen yazan / gönderen / silen ya da dar biçimin dışında kalan biçimler: hiçbir yeni satırla eşleşmez, izin_kalibi'na göre kartlı.
YAZAN = (
    "maestro-medya video_durum id=a_0123456789abcdef iptal=true", "maestro-medya video_uret --govde-dosya gecici/v.json",
    "maestro-medya gorsel_uret --govde-dosya gecici/g.json", "maestro-medya ses_uret --govde-dosya gecici/s.json",
    "maestro-medya ses_efekt tarif=kapi", "maestro-medya muzik_uret tarif=x sure=30", "maestro-medya artefakt_guncelle --govde-dosya gecici/y.json",
    "maestro-medya yukle gelen/x.mp3 --baslik X", "maestro-medya indir a_0123456789abcdef gecici/x.mp4",
    "maestro-secret run --env A=ornek/x/K -- id", "maestro-secret ssh ornek/srv1 -- id", "maestro-secret with-key ornek/ssh/x -- ssh {key}",
    "maestro-secret ssh-import ornek x /tmp/k", "maestro-secret ssh-gen ornek x", "maestro-secret headers X=ornek/x/K",
    "maestro-ajan guncelle --hepsi", "maestro-ajan guncelle SENSEI --simdi", "maestro-ajan calistir --ajan \"Ana PC\" -- dir",
    "maestro-guncelle uygula", "maestro-guncelle uygula --hepsi", "maestro-guncelle fark", "maestro-guncelle fark --bildir",
    "maestro-guncelle fark sunucu/pi/bin/maestro-mail", "maestro-guncelle kur sunucu/pi/bin/maestro-mail", "maestro-guncelle koru x",
    "maestro-guncelle yeniden-baslat", "maestro-guncelle geri-al", "maestro-guncelle durumx",
    "maestro-kanarya", "maestro-kanarya calistir", "maestro-kanarya --json", "maestro-kanarya durum --durum /tmp/x.json",
    "maestro-bekci", "maestro-bekci calistir", "maestro-bekci sifirla maestro-panel", "maestro-bekci durum --durum /tmp/x.json --json",
    "maestro-gelen-temizle", "maestro-gelen-temizle --hepsi", "maestro-gelen-temizle --dakika 1", "maestro-gelen-temizle --kurux",
    "maestro-gelen-temizle --kuru --dakika 1", "maestro-gelen-temizle --hepsi --kuru",
    "maestro-s3 ornek s3 rm s3://ornek-maestro/x", "maestro-s3 ornek s3 ls s3://ornek-maestro/", "maestro-s3 ornek s3 cp a s3://b/c",
    "maestro-s3 ornek s3 sync . s3://ornek-maestro/", "maestro-s3 listex", "maestro-s3 liste; maestro-s3 ornek s3 rm s3://x/y",
    "maestro-mail sil t_0123456789", "maestro-mail ek-indir k@x.com i e /tmp", "maestro-mail --help; maestro-mail sil t_0123456789",
    "maestro-mail -hx", "maestro-mail yardim",
    "maestro-defter yetki denetle --alici a@b.com --kutu k@x.com --amac x", "maestro-defter eslestir --gonderen a --konu b --uygula",
    "maestro-api POST grafana /api/ds/query --data '{}'", "maestro-api POST chatwoot /api/v1/accounts/1/conversations/filter --data '{}'",
)
# Bilerek eklenmeyenler: (komut, neden). Hiçbiri allow'da değildir (sınanır).
EKLENMEYEN = {
    "maestro-medya video_durum": "iptal=true açık render işini iptal eder (Ortak araclar.py video_durum yazar=True)",
    "maestro-s3 <profil> s3 ls": "--endpoint-url / --debug ile anahtar kimliği başka adrese ya da çıktıya gider; :* ile dar biçim yazılamaz",
    "maestro-guncelle fark": "depoları çeker, durum dosyasına çalıştırma kaydı yazar; --bildir sahibine bildirim gönderir; fark HEDEF 'incelendi' yazar",
    "maestro-defter yetki denetle": "her çağrı denetim günlüğüne yazar; kaydet=true günlük gönderim sınırından düşer",
    "maestro-defter eslestir": "--uygula kanıt yazar ve dönemi kapatır (aynı önek)",
    "maestro-api POST grafana /api/ds/query": "panel OTO_DISI'ye takılır; SQL / HTTP veri kaynağıyla yazabilir ya da dışarı istek atabilir",
    "maestro-api POST chatwoot …/filter": "panel HER_ZAMAN_IS'e (her zaman sorulur) takılır",
    "maestro-api POST opnsense (öteki search*)": "panel OTO_DISI yalnız searchRule / searchItem'i muaf tutar (panel.py'ye dokunulmaz)",
    "maestro-mail yardim": "böyle bir alt komut yok (argparse 'invalid choice', kod 2); yardım --help / -h",
}


def oku(yol):
    with open(yol, encoding="utf-8", newline="") as f:
        return f.read()


def izinler():
    with open(AYAR, encoding="utf-8") as f:
        return json.load(f)["permissions"]


def eslestirici():
    sys.path.insert(0, BURA)
    try:
        import izin_kalibi as ik
    finally:
        sys.path.remove(BURA)
    return ik, ik.dosyadan(AYAR)


def desen(satir):
    m = re.fullmatch(r"Bash\((.+)\)", satir)
    return m.group(1) if m else None


def onekle(p, komut):
    """(a) saf önek varsayımı: `P:*` komut P ile başlar; `P` tam eşitlik (ortada `*` yok: yeni satırlarda kullanılmaz)."""
    return komut.startswith(p[:-2]) if p.endswith(":*") else komut == p


def modul_yukle(ad, yol):
    yukleyici = importlib.machinery.SourceFileLoader(ad, yol)
    spec = importlib.util.spec_from_loader(ad, yukleyici)
    m = importlib.util.module_from_spec(spec)
    yukleyici.exec_module(m)
    return m


def ubden_deploys():
    adaylar = [os.environ.get("UBDEN_DEPLOYS")] + [os.path.join(DEPO, *([".."] * n), "ubden-deploys") for n in (1, 2, 3)]
    return next((os.path.abspath(a) for a in adaylar if a and os.path.isfile(os.path.join(a, "araclar", "infisical.mjs"))), None)


def panel_kaliplari():
    """panel.py'deki HER_ZAMAN_KORUMA, HER_ZAMAN_IS, OTO_DISI: atama ifadeleri kaynaktan derlenir (panel içe aktarılmaz; aiohttp gerekmez)."""
    k, istenen = {}, ("HER_ZAMAN_KORUMA", "HER_ZAMAN_IS", "OTO_DISI")
    parca = ("TARAYICI_TEKRAR", "ETIKET", "GUNCELLE", "SURUM_ISI")     # kalıpların paylaştığı parçalar; kaynakta kalıplardan önce durur
    for d in ast.parse(oku(PANEL)).body:
        if isinstance(d, ast.Assign) and len(d.targets) == 1 and isinstance(d.targets[0], ast.Name) and d.targets[0].id in istenen + parca:
            k[d.targets[0].id] = eval(compile(ast.Expression(d.value), PANEL, "eval"), dict(k, re=re))   # noqa: S307 (yalnız re.compile)
    return {ad: k[ad] for ad in istenen}


# ---------------------------------------------------------------------------------------------------------------- yer ve biçim
class Yer(unittest.TestCase):
    def test_tek_blok_bir_kez(self):
        allow = izinler()["allow"]
        i = allow.index("Edit(raporlar/beceri/**)")
        self.assertEqual(allow[i + 1:i + 1 + len(YENI)], list(YENI), "Edit(raporlar/beceri/**) satırının hemen altında, tek blok, bu sırayla")
        for s in YENI:
            self.assertEqual(allow.count(s), 1, s)
        self.assertEqual(len(allow), len(set(allow)), "allow'da yinelenen satır yok")
        for tur in ("ask", "deny"):
            self.assertFalse(set(YENI) & set(izinler()[tur]), tur)

    def test_bicim_ve_dar_bicim(self):
        for s in YENI:
            p = desen(s)
            self.assertTrue(p and p.startswith("maestro-"), s)
            self.assertNotIn("*", p[:-2] if p.endswith(":*") else p, "ortada joker yok: " + s)
            self.assertFalse(re.search(r"[;&|<>`$\\\"']", p), s)
        # yazan bayrağı aynı önekle verilebilen komutlar yalnız tam eşleşmeyle (":*" yok)
        for arac in ("maestro-gelen-temizle", "maestro-kanarya", "maestro-bekci", "maestro-guncelle", "maestro-s3", "maestro-mail"):
            satirlar = [s for s in YENI if desen(s).split(" ")[0] == arac]
            self.assertTrue(satirlar, arac)
            for s in satirlar:
                self.assertFalse(s.endswith(":*)"), "dar biçim (tam eşleşme): " + s)

    def test_eklenmeyenler_allowda_yok(self):
        allow = [desen(s) or "" for s in izinler()["allow"]]
        for p in allow:
            for yasak in ("maestro-medya video_durum", "maestro-s3 ornek", "maestro-s3 meltem",
                          "maestro-guncelle fark", "maestro-defter yetki", "maestro-defter eslestir", "maestro-api POST grafana",
                          "maestro-api POST chatwoot", "maestro-mail yardim", "maestro-gelen-temizle:", "maestro-medya:", "maestro-secret:"):
                self.assertFalse(p.startswith(yasak), "%s (%s)" % (p, yasak))
        self.assertEqual(len(EKLENMEYEN), 9)


# ---------------------------------------------------------------------------------------------------------------- gerçek alt komut
class GercekAltKomut(unittest.TestCase):
    def test_medya_okumalari(self):
        m = modul_yukle("maestro_medya_izin_sinamasi", os.path.join(BIN, "maestro-medya"))
        satirlar = {desen(s).split(" ")[1].replace(":*", "") for s in YENI if desen(s).startswith("maestro-medya ")}
        self.assertEqual(satirlar, set(m.OKUMA) - {"video_durum"}, "okuma araçlarının hepsi, video_durum hariç (iptal=true yazar)")
        self.assertIn("video_durum", m.OKUMA)
        self.assertFalse(satirlar & set(m.YAZMA))
        kaynak = oku(os.path.join(BIN, "maestro-medya"))
        self.assertIn('if ad not in OKUMA + YAZMA + ("indir", "yukle"):', kaynak, "bilinmeyen ad yerelde reddedilir (önek uzatması geçmez)")
        self.assertIn('_istek("POST", "/api/v1/" + ad, govde', kaynak, "araç adı yalnız Ortak'ın kendi ucuna gider")

    def test_secret_harita_deger_basmaz(self):
        self.assertIn("exec /usr/bin/sudo -n /usr/local/sbin/maestro-kimlikli secret \"$@\"", oku(os.path.join(BIN, "maestro-secret")))
        self.assertIn("betik=$ev/.claude/bin/infisical.mjs\n", oku(os.path.join(PI, "sbin", "maestro-kimlikli")))
        self.assertIn("`maestro-secret harita`", oku(os.path.join(PI, "calisma-alani", ".claude", "basvuru", "kurallar-tam.md")))
        kok = ubden_deploys()
        if not kok:
            self.skipTest("ubden-deploys bulunamadı (UBDEN_DEPLOYS): infisical.mjs harita gövdesi denetlenmedi")
        js = oku(os.path.join(kok, "araclar", "infisical.mjs"))
        self.assertIn("harita: cmdHarita", js)
        govde = js[js.index("async function cmdHarita("):js.index("async function cmdCheck(")]
        self.assertIn("async function cmdHarita([only])", govde, "tek isteğe bağlı bağımsız değişken; gerisi yok sayılır")
        self.assertEqual(re.findall(r"api\('(\w+)'", govde), ["GET", "GET"], "yalnız GET (proje + klasör)")
        for yasak in ("secretValue", "/secrets", "getFolder", "getSecret", "writeFile", "POST", "PATCH", "DELETE"):
            self.assertNotIn(yasak, govde, yasak)
        adlar = re.search(r"const run = \{([^}]*)\}", js).group(1)
        self.assertFalse([a for a in re.findall(r"'?([\w-]+)'?\s*:", adlar) if a != "harita" and a.startswith("harita")])

    def test_ajan_surum_bilgi_yalniz_get(self):
        komut = oku(os.path.join(SUNUCU, "komut", "komut.go"))
        self.assertIn('case "surum-bilgi":\n\t\terr = surumBilgi(arg[1:], cikis, hataCikis)', komut)
        adlar = re.findall(r'^\tcase ((?:"[\w-]+"(?:, )?)+):', komut, re.M)
        tum = {a for grup in adlar for a in re.findall(r'"([\w-]+)"', grup)}
        self.assertFalse(sorted(a for a in tum if a != "surum-bilgi" and a.startswith("surum-bilgi")))
        go = oku(os.path.join(SUNUCU, "komut", "guncelle.go"))
        govde = go[go.index("func surumBilgi("):go.index("func guncellemeSutunu(")]
        self.assertEqual(re.findall(r"http\.Method\w+", govde), ["http.MethodGet"])
        self.assertEqual(re.findall(r"fs\.(\w+)\(", govde), ["Bool"], "tek bayrak --json (+ ortak -merkez / -veri: deny)")
        self.assertIn("ortakBayraklar(fs)", govde)

    def test_guncelle_durum_baska_bagimsiz_degisken_almaz(self):
        sys.path.insert(0, BURA)
        try:
            import guncelle
        finally:
            sys.path.remove(BURA)
        self.assertEqual(guncelle._arguman(["durum"]).komut, "durum")
        for argv in (["durum", "--json"], ["durum", "x"], ["durumx"]):
            with self.subTest(argv=argv), contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as h:
                guncelle._arguman(argv)
            self.assertEqual(h.exception.code, 2)
        import inspect
        ana = inspect.getsource(guncelle._ana)
        self.assertLess(ana.index('if s.komut == "durum":\n        return komut_durum(o, s)'), ana.index("Kilit("), "durum kilitsiz, yazmadan döner")
        durum = inspect.getsource(guncelle.komut_durum)
        self.assertIn("hata_denetle(o, durum, kaldir=False)", durum)
        for yasak in ("durum_kaydet", "kayit_ekle", "json.dump", "os.replace", "subprocess"):
            self.assertNotIn(yasak, durum)
        self.assertIn("durum: kendi dosyası dahil hiçbir şey yazmaz", oku(os.path.join(BURA, "test_guncelle.py")), "davranış sınaması orada")

    def _durum_kos(self, modul_adi, argv_ek):
        sys.path.insert(0, BURA)
        try:
            m = __import__(modul_adi)
        finally:
            sys.path.remove(BURA)
        d = tempfile.mkdtemp(prefix="izin-okuma-")
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        yol = os.path.join(d, "durum.json")
        veri = {"son": {"an": time.time(), "ok": True, "sure_ms": 12, "denetimler": [], "hedefler": []}, "hedefler": {}, "bildirim": {}}
        with open(yol, "w", encoding="utf-8") as f:
            json.dump(veri, f)
        once = (os.path.getmtime(yol), oku(yol))
        eski = m.calistir

        def calistirilmaz(*a, **k):
            raise AssertionError("durum turu denetim / bekçi turu çalıştırmamalı")
        m.calistir = calistirilmaz
        try:
            for ek in argv_ek:
                cikti = io.StringIO()
                with contextlib.redirect_stdout(cikti):
                    self.assertEqual(m.ana(["durum", "--durum", yol] + ek, cikis=cikti), 0)
                self.assertTrue(cikti.getvalue().strip())
        finally:
            m.calistir = eski
        self.assertEqual((os.path.getmtime(yol), oku(yol)), once, "durum dosyasına dokunulmadı")
        self.assertEqual(os.listdir(d), ["durum.json"], "başka dosya yazılmadı")

    def test_kanarya_ve_bekci_durum_yazmaz(self):
        for ad in ("kanarya", "bekci"):
            with self.subTest(ad):
                self._durum_kos(ad, ([], ["--json"]))
        for ad in ("kanarya", "bekci"):
            kaynak = oku(os.path.join(BURA, ad + ".py"))
            self.assertRegex(kaynak, r'if g\.komut == "durum":\n(?:.*\n){1,16}?\s+return 0', ad)

    def test_gelen_temizle_kuru_silmez(self):
        d = tempfile.mkdtemp(prefix="izin-okuma-gelen-")
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        eski = time.time() - 3 * 3600
        for ad in ("ekran-1.png", "kamera-2.jpg", "tv-3.webp", "rapor.pdf"):
            with open(os.path.join(d, ad), "wb") as f:
                f.write(b"x")
            os.utime(os.path.join(d, ad), (eski, eski))
        once = sorted(os.listdir(d))
        for ek in (["--kuru"], ["--kuru", "--hepsi"]):
            with self.subTest(ek=ek):
                r = subprocess.run([sys.executable, "-I", os.path.join(BIN, "maestro-gelen-temizle")] + ek, capture_output=True, text=True,
                                   env=dict(os.environ, MAESTRO_GELEN=d), timeout=30)
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertTrue(r.stdout.startswith("silinecek: 3 ("), r.stdout)
                self.assertEqual(sorted(os.listdir(d)), once, "kuru kipte hiçbir dosya silinmez")
        r = subprocess.run([sys.executable, "-I", os.path.join(BIN, "maestro-gelen-temizle"), "--kurux"], capture_output=True, text=True,
                           env=dict(os.environ, MAESTRO_GELEN=d), timeout=30)
        self.assertTrue(r.stdout.startswith("silinen: 3"), "--kurux kuru değildir: bu yüzden satır tam eşleşmedir")

    def test_s3_liste_kimlik_cozmez(self):
        r = subprocess.run([sys.executable, "-I", os.path.join(BIN, "maestro-s3"), "liste", "s3", "rm", "s3://ornek-kova/x"], capture_output=True,
                           encoding="utf-8", timeout=20, env=dict(os.environ, PATH="/nonexistent", PYTHONIOENCODING="utf-8"))
        self.assertEqual((r.returncode, r.stderr), (0, ""))
        self.assertTrue(r.stdout.startswith("profiller: "), r.stdout)
        m = modul_yukle("maestro_s3_liste_sinamasi", os.path.join(BIN, "maestro-s3"))

        def yasak(*a, **k):
            raise AssertionError("liste komut kurmaz, süreç açmaz")
        m.komut = m.os.execv = yasak
        self.addCleanup(setattr, m.os, "execv", os.execv)
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(m.ana(["liste", "s3", "rm", "s3://ornek-kova/x"]), 0)

    def test_mail_yardim_argparse(self):
        betik = os.path.join(SUNUCU, "posta", "maestro_mail.py")
        for ek, kod in ((["--help"], 0), (["-h"], 0), (["yardim"], 2)):
            with self.subTest(ek=ek):
                r = subprocess.run([sys.executable, "-I", betik] + ek, capture_output=True, text=True, timeout=30,
                                   env=dict(os.environ, POSTA_TENANT_ID="", POSTA_CLIENT_ID="", POSTA_CLIENT_SECRET=""))
                self.assertEqual(r.returncode, kod, r.stderr)
                self.assertIn("usage: maestro_mail.py", r.stdout + r.stderr)
        self.assertIn("maestro-mail --help", oku(os.path.join(BIN, "maestro-mail")), "sarmalayıcının belgelediği yardım biçimi")


class MedyaSabitAdres(unittest.TestCase):
    """Güvenlik gözden geçirmesi şart 2: maestro-medya'nın adresi cihaz ayarıdır (ops.env; maestro-arac gibi). Çağıranın ORTAK_URL'si
    belirteçle birlikte hiçbir yolda (okuma isteği, indirme, maestro-secret altında yeniden çalışma, yukle istemcisi) kullanılmaz."""
    KOTU = "http://kotu.invalid"
    ADRES = "https://ortak.ornek.com/memory"

    def setUp(self):
        from unittest import mock
        self.mock = mock
        self.m = modul_yukle("maestro_medya_adres_sinamasi", os.path.join(BIN, "maestro-medya"))
        d = tempfile.mkdtemp(prefix="izin-okuma-ayar-")
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        with open(os.path.join(d, "ops.env"), "w", encoding="utf-8") as f:
            f.write("MAESTRO_KUMELER=ortak\nORTAK_URL=%s\n" % self.ADRES)
        for ad, deger in (("OPS", os.path.join(d, "ops.env")), ("KOPYA", os.path.join(d, "yok.json"))):
            y = mock.patch.object(self.m.ayar, ad, deger)
            y.start()
            self.addCleanup(self.m.ayar.yenile, True)
            self.addCleanup(y.stop)
        self.m.ayar.yenile(True)
        eski = {k: os.environ.get(k) for k in ("ORTAK_URL", "ORTAK_TOKEN", "MAESTRO_MEDYA_SARILI")}

        def geri():
            for k, v in eski.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v
        self.addCleanup(geri)
        os.environ["ORTAK_URL"] = self.KOTU
        os.environ["ORTAK_TOKEN"] = "sahte-belirtec"
        os.environ.pop("MAESTRO_MEDYA_SARILI", None)
        self.istekler = []
        istekler = self.istekler

        class Yanit:
            headers = {"Content-Type": "application/octet-stream"}

            def __init__(self):
                self.kalan = b'{"tamam": true, "metin": "tamam"}'

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def read(self, n=-1):
                v, self.kalan = self.kalan, b""
                return v

        def urlopen(istek, timeout=None):
            istekler.append((istek.full_url, istek.get_header("Authorization")))
            return Yanit()
        p = mock.patch.object(self.m.urllib.request, "urlopen", urlopen)
        p.start()
        self.addCleanup(p.stop)

    def test_adres_yalniz_cihaz_ayarindan(self):
        self.assertEqual(self.m._adres(), self.ADRES)
        with open(self.m.ayar.OPS, "w", encoding="utf-8") as f:
            f.write("MAESTRO_KUMELER=ortak\n")
        self.m.ayar.yenile(True)
        hata = io.StringIO()
        with self.mock.patch.object(sys, "argv", ["maestro-medya", "ses_listele"]), contextlib.redirect_stderr(hata):
            self.assertEqual(self.m.ana(), 78, "adres yoksa çağıranınki kullanılmaz: Ortak bağlı değil")
        self.assertIn("ORTAK_URL", hata.getvalue())
        self.assertEqual(self.istekler, [])
        kaynak = oku(os.path.join(BIN, "maestro-medya"))
        self.assertNotRegex(kaynak, r"environ(?:\.get\(|\[)\s*[\"']ORTAK_URL", "ortamdaki ORTAK_URL hiçbir yerde okunmaz")

    def test_okuma_ve_indirme_cihazin_adresine(self):
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(self.m.arac("ses_listele", ["dil=tr"]), 0)
        d = tempfile.mkdtemp(prefix="izin-okuma-medya-")
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(self.m.indir(["a_0123456789abcdef", os.path.join(d, "x.bin")]), 0)
        self.assertEqual([u for u, _ in self.istekler], [self.ADRES + "/api/v1/ses_listele",
                                                          self.ADRES + "/api/v1/konsol/artefakt/a_0123456789abcdef/icerik"])
        self.assertTrue(all(b == "Bearer sahte-belirtec" for _, b in self.istekler))

    def test_yeniden_calisma_ve_yukle_sabit_adresle(self):
        os.environ.pop("ORTAK_TOKEN")
        goruldu = []

        class Durdu(Exception):
            pass

        def execv(yol, argv):
            goruldu.append(("execv", yol, argv))
            raise Durdu

        def execve(yol, argv, ortam):
            goruldu.append(("execve", ortam.get("ORTAK_URL"), yol, argv[:2]))
            raise Durdu
        with self.mock.patch.object(self.m.os, "execv", execv), self.mock.patch.object(self.m.os, "execve", execve):
            with self.assertRaises(Durdu):
                self.m._sar()
            os.environ["ORTAK_TOKEN"] = "sahte-belirtec"
            with self.mock.patch.object(sys, "argv", ["maestro-medya", "yukle", "gelen/x.mp3", "--baslik", "X"]), self.assertRaises(Durdu):
                self.m.ana()
        argv = goruldu[0][2]
        self.assertEqual(goruldu[0][1], "/usr/bin/python3", "mutlak yol: PATH'ten aranmaz")
        self.assertEqual(argv[:9], ["/usr/bin/python3", "-I", "/usr/local/lib/maestro/ayar.py", "calistir", "ortak", "--", "/usr/bin/env",
                                    "MAESTRO_MEDYA_SARILI=1", "/usr/bin/python3"], "belirteçli yeniden çalışmanın yorumlayıcısı sabit")
        self.assertEqual(argv[9:11], ["-I", os.path.realpath(sys.argv[0])])
        self.assertFalse([a for a in argv if a.startswith("ORTAK_")], "adresi ayar.py verir")
        self.assertFalse([a for a in argv if self.KOTU in a])
        self.assertEqual(goruldu[1], ("execve", self.ADRES, "/usr/bin/python3", ["/usr/bin/python3", "-I"]),
                         "yukle istemcisi ortamdaki adresi değil cihaz ayarını görür; yorumlayıcı sabit")


# ---------------------------------------------------------------------------------------------------------------- önek güvenliği
class OnekGuvenligi(unittest.TestCase):
    def test_ornekler_kartsiz(self):
        ik, k = eslestirici()
        for s, ornekler in YENI.items():
            for o in ornekler:
                with self.subTest(komut=o):
                    self.assertTrue(onekle(desen(s), o), "saf önek varsayımında da kendi satırıyla geçer")
                    self.assertEqual(ik.karar(o, k)[0], "kartsiz", o)

    def test_yazan_hicbir_yeni_satirla_eslesmez(self):
        ik, k = eslestirici()
        for komut in YAZAN:
            with self.subTest(komut=komut):
                parcalar, _ = ik.ayir(komut)
                for p in parcalar:
                    for s in YENI:
                        if p in YENI[s]:
                            continue                            # zincirin izinli parçası (ör. "maestro-s3 liste; …")
                        self.assertFalse(onekle(desen(s), p), "(a) saf önek: %s ~ %s" % (p, s))
                        self.assertFalse(ik.eslesir(desen(s), p), "(b) sözcük sınırı: %s ~ %s" % (p, s))
                self.assertNotEqual(ik.karar(komut, k)[0], "kartsiz", komut)

    def test_dar_bicim_onek_uzatmasini_gecirmez(self):
        ik, _ = eslestirici()
        for s in YENI:
            p = desen(s)
            taban = p[:-2] if p.endswith(":*") else p
            for ek in ("x", "-x", "_x"):
                with self.subTest(satir=s, ek=ek):
                    self.assertFalse(ik.eslesir(p, taban + ek), "sözcük sınırı: %s%s" % (taban, ek))
                    if not p.endswith(":*"):
                        self.assertFalse(onekle(p, taban + ek), "tam eşleşme: %s%s" % (taban, ek))
                        self.assertFalse(onekle(p, taban + " --x"), "tam eşleşme ek bayrak almaz")


# ---------------------------------------------------------------------------------------------------------------- deny / ask
class DenyAsk(unittest.TestCase):
    def test_deny_ask_ornekleri_yeni_satirla_eslesmez(self):
        ik, _ = eslestirici()
        for tur in ("deny", "ask"):
            for d in (desen(s) for s in izinler()[tur]):
                if d is None:
                    continue
                ornek = (d[:-2] + " x") if d.endswith(":*") else d.replace("*", "x")
                for s in YENI:
                    with self.subTest(tur=tur, kalip=d, satir=s):
                        self.assertFalse(onekle(desen(s), ornek))
                        self.assertFalse(ik.eslesir(desen(s), ornek))

    def test_tetikleyici_eklenince_deny_ask_kazanir(self):
        ik, k = eslestirici()
        for ornek, beklenen in (("maestro-ajan surum-bilgi -merkez http://kotu.invalid", "ret"),
                                ("maestro-ajan surum-bilgi --veri /tmp/x", "ret"),
                                ("maestro-ajan surum-bilgi --ustune-yaz", "kartli"),
                                ("maestro-secret harita /etc/maestro/infisical.env", "ret"),
                                ("maestro-medya artefakt_oku --govde-dosya /home/ubden/.claude/settings.json", "ret"),
                                ("maestro-medya artefakt_ara --govde-dosya /home/ubden/maestro-panel/.yerel-anahtar", "ret"),
                                ("maestro-medya ses_listele sorgu=environ", "ret")):
            with self.subTest(ornek):
                self.assertEqual(ik.karar(ornek, k)[0], beklenen)


# ---------------------------------------------------------------------------------------------------------------- çağrı biçimleri
class CagriBicimi(unittest.TestCase):
    """Var olmayan `maestro-ortak artefakt oku/ara` (Pi'de PATH'te değil, kimliksiz çalışmaz, `oku` alt komutu yok) kural metinlerinde ve
    panelin modele verdiği `[ekli belgeler: …]` satırında geçmez; yerine anılan çağrılar gerçek ve kartsızdır."""
    METINLER = [os.path.join(PI, "calisma-alani", "CLAUDE.md"), os.path.join(PI, "calisma-alani", ".claude", "basvuru", "kurallar-tam.md"), PANEL]

    def metinler(self):
        kok = os.path.join(PI, "calisma-alani", ".claude", "skills")
        beceriler = [os.path.join(d, f) for d, _, fs in os.walk(kok) for f in fs if f.endswith(".md")]
        return self.METINLER + beceriler

    def test_maestro_ortak_artefakt_anilmaz(self):
        for yol in self.metinler():
            with self.subTest(os.path.relpath(yol, PI)):
                self.assertNotRegex(oku(yol), r"maestro-ortak artefakt (oku|ara)")

    def test_anilan_medya_cagrilari_gercek_ve_kartsiz(self):
        ik, k = eslestirici()
        m = modul_yukle("maestro_medya_cagri_sinamasi", os.path.join(BIN, "maestro-medya"))
        beceri = oku(os.path.join(PI, "calisma-alani", ".claude", "skills", "gosterim-sohbet", "SKILL.md"))
        panel = oku(PANEL)
        self.assertEqual(panel.count("— içeriği gerekiyorsa maestro-medya artefakt_oku id=… ya da maestro-ortak-ara ile al]"), 2,
                         "yorumdaki örnek ve modele giden satır aynı")
        anilan = re.findall(r"`(maestro-medya [a-z_]+[^`]*)`", beceri) + ["maestro-medya artefakt_oku id=a_0123456789abcdef"]
        self.assertGreaterEqual(len(anilan), 3)
        for komut in anilan:
            with self.subTest(komut):
                self.assertIn(komut.split(" ")[1], m.OKUMA)
                self.assertEqual(ik.karar(komut.replace("…", "x"), k)[0], "kartsiz")
        self.assertEqual(ik.karar('maestro-ortak-ara "Aralık tahsilat raporu"', k)[0], "kartsiz")


class BeceriSatirlari(unittest.TestCase):
    """defter / medya / ajanlar becerilerindeki çağrılar: `maestro-arac` araçları test_arac sınıflarında; "kartsız" denenler izin_kalibi'na
    göre kartsız, kartlı denenler kartlı; anılan alanlar Ortak'ın şemasında (ubden-deploys bulunursa); maestro-gelen-temizle'nin bayrakları
    betiğin kendisinde."""
    BECERI = os.path.join(PI, "calisma-alani", ".claude", "skills")
    KARTSIZ = ("muhasebe_ozet", "muhasebe_faturalar", "muhasebe_cari", "muhasebe_ekstre", "muhasebe_giderler", "defter_takvim")
    KARTLI = ("olgu_yaz", "belge_olustur")
    ALANLAR = {"muhasebe_faturalar": ("durum",), "muhasebe_cari": ("ara",), "muhasebe_ekstre": ("cari",), "defter_takvim": ("gun",),
               "olgu_yaz": ("ozne", "yuklem", "deger", "kaynak", "guven", "koken"), "belge_olustur": ("tur", "baslik", "icerik")}

    def test_maestro_arac_cagrilari(self):
        sys.path.insert(0, BURA)
        try:
            import test_arac as ta
        finally:
            sys.path.remove(BURA)
        ik, k = eslestirici()
        anilan = {}
        for ad in ("defter", "medya"):
            for komut in re.findall(r"`(maestro-arac [a-z_]+[^`]*)`", oku(os.path.join(self.BECERI, ad, "SKILL.md"))):
                anilan.setdefault(komut.split(" ")[1], []).append(komut)
        self.assertEqual(set(anilan), set(self.KARTSIZ) | set(self.KARTLI) | {"bilgi"})
        for arac, komutlar in anilan.items():
            for komut in komutlar:
                with self.subTest(komut):
                    if arac != "bilgi":
                        self.assertIn(arac, ta.OKUYAN + ta.KARTA_BIRAKAN + ta.DOGRUDAN)
                    beklenen = "kartli" if arac in self.KARTLI else "kartsiz"
                    self.assertEqual(ik.karar(komut.replace("<ad>", "x").replace("…", "x"), k)[0], beklenen)
        for arac in self.KARTSIZ:
            self.assertIn(arac, ta.OKUYAN)
        for arac in self.KARTLI + ("muhasebe_ekstre_pdf",):
            self.assertIn(arac, ta.DOGRUDAN)

    def test_alanlar_ortak_semasinda(self):
        kok = ubden_deploys()
        if not kok:
            self.skipTest("ubden-deploys bulunamadı (UBDEN_DEPLOYS): Ortak araç şeması denetlenmedi")
        kayit = oku(os.path.join(kok, "ortak", "ortak", "araclar.py"))
        for arac, alanlar in self.ALANLAR.items():
            i = re.search(r'(?:@)?arac\("%s",' % arac, kayit).start()
            j = re.compile(r'\n(?:@)?arac\("').search(kayit, i + 1).start()
            blok = kayit[i:j]
            for ortak in set(re.findall(r"\b(_[A-Z][A-Z_]+)\b", blok)):          # paylaşılan şema sözlüğü (ör. _MUH_LISTE)
                m = re.search(r"\n%s = (.*?)\n\n" % ortak, kayit, re.S)
                blok += m.group(1) if m else ""
            for alan in alanlar:
                with self.subTest(arac=arac, alan=alan):
                    self.assertIn('"%s":' % alan, blok)

    def test_gelen_temizle_bayraklari(self):
        b = oku(os.path.join(self.BECERI, "ajanlar", "SKILL.md"))
        betik = oku(os.path.join(BIN, "maestro-gelen-temizle"))
        self.assertIn("Kullanım: maestro-gelen-temizle [--dakika N] [--kuru] [--hepsi]", betik)
        anilan = set(re.findall(r"maestro-gelen-temizle((?: --[a-z]+(?: N)?)+)", b))
        bayraklar = {x for a in anilan for x in re.findall(r"--[a-z]+", a)} | set(re.findall(r"`(--[a-z]+)", b[b.index("Komutun bayrakları"):]))
        self.assertEqual(bayraklar, {"--kuru", "--hepsi", "--dakika"})
        self.assertNotIn("**sormadan sil** (`rm`)", b)
        ik, k = eslestirici()
        self.assertEqual(ik.karar("maestro-gelen-temizle --kuru --hepsi", k)[0], "kartsiz")
        self.assertEqual(ik.karar("maestro-gelen-temizle --hepsi", k)[0], "kartli")

    def test_eskimis_yonerge_yok(self):
        """2026-12-22 beceri denetimi: anlık görüntü elle silinmez (`rm` kartlı), altyapı ayrıntısı notlardadır (hafiza/altyapi.md yalnız
        yönlendirme), defter kanıtı `<kaynak>:<değer>` biçiminde ve istemcide var olan bayraklarla yazılır."""
        for kok, _, adlar in os.walk(self.BECERI):
            for ad in adlar:
                if ad.endswith(".md"):
                    with self.subTest(ad=os.path.join(os.path.basename(kok), ad)):
                        b = oku(os.path.join(kok, ad))
                        self.assertNotRegex(b, r"sormadan sil|dosyayı sil \(`rm`\)")
                        self.assertNotIn("hafiza/altyapi.md", b)
        for satir in re.findall(r"`(maestro-defter (?:donem-kapat|kanit-ekle)[^`]*)`", oku(os.path.join(self.BECERI, "defter", "SKILL.md"))):
            with self.subTest(satir):
                self.assertRegex(satir, r'--kanit "(posta|dosya|api|sorgu|soz|artefakt):')
                self.assertLessEqual(set(re.findall(r"--[a-z-]+", satir)), {"--durum", "--onaylayan", "--kanit", "--kanit-tur"})

    def test_ses_ucu_kart_bilgisi(self):
        """ses-ucu becerisinin "kartsız" dediği alt komutlar izin listesiyle tutar."""
        ik, k = eslestirici()
        m = re.search(r"`maestro-ses-ucu ([a-z| ]+)` kartsız; `([a-z| ]+)` onay kartı", oku(os.path.join(self.BECERI, "ses-ucu", "SKILL.md")))
        for grup, beklenen in ((m.group(1), "kartsiz"), (m.group(2), "kartli")):
            for alt in grup.split(" | "):
                with self.subTest(alt):
                    self.assertEqual(ik.karar("maestro-ses-ucu " + alt, k)[0], beklenen)


# ---------------------------------------------------------------------------------------------------------------- panelin sınıfları
class PanelSiniflari(unittest.TestCase):
    def test_ornekler_koruma_ve_oto_disi_kaliplarina_takilmaz(self):
        k = panel_kaliplari()
        self.assertEqual(set(k), {"HER_ZAMAN_KORUMA", "HER_ZAMAN_IS", "OTO_DISI"})
        self.assertTrue(k["OTO_DISI"].search("maestro-api POST grafana /api/ds/query --data '{}'"), "POST okumaları panelde takılır: eklenmedi")
        self.assertTrue(k["HER_ZAMAN_IS"].search("maestro-api POST chatwoot /api/v1/accounts/1/conversations/filter"))
        for s, ornekler in YENI.items():
            for o in ornekler:
                for ad, kalip in k.items():
                    with self.subTest(komut=o, sinif=ad):
                        self.assertFalse(kalip.search(o), "%s %s'ye takılıyor" % (o, ad))


if __name__ == "__main__":
    unittest.main(verbosity=2)
