# -*- coding: utf-8 -*-
"""maestro-betik (sunucu/pi/bin) sınamaları: Ortak'ın altyapi_betik aracının Pi sarmalayıcısı.

- Metin: tek exec satırı (ayar.py calistir ortak -- <istemci> betik "$@"); betikte ne adres ne belirteç adı geçer;
  "$@" tek ve tırnaklı; eval, $*, ters tırnak yok.
- Gerçek sh'de gerçek ayar.py (sahte ops.env), sahte maestro-secret (infisical.mjs run gibi: İLK "--" kendi seçeneklerinin sonudur, gerisini kabuksuz çalıştırır) ve
  sahte istemciyle: argümanlar boşluk, tırnak, $, ters tırnak, *, --, --env, ORTAK_URL=…, satır sonu dahil AYNEN "betik"ten sonra gider;
  alt komut, adres ve kimlik değişmez; -h / argümansız kimlik çözmeden istemcinin yardımı; çıkış kodu aynen.
- İzin satırları (üç satır, maestro-not satırlarının hemen altında; yerel izin eşleyicisiyle kartsız / kartlı), beceri ve kurallar satırı.
sh yoksa (Windows'ta Git Bash dışı) gerçek kabuk sınamaları atlanır.
Çalıştırma:  python -W error -m unittest test_betik -v   (sunucu/pi/lib içinde)
"""
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest

BURA = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BURA)
import test_arac as ta  # noqa: E402  (ortak düzenek: gerçek ayar.py + sahte ops.env)

PI = os.path.dirname(BURA)
BIN = os.path.join(PI, "bin", "maestro-betik")
AYAR = os.path.join(PI, "calisma-alani", ".claude", "settings.json")
BECERI = os.path.join(PI, "calisma-alani", ".claude", "skills", "altyapi-betik", "SKILL.md")
KURALLAR = os.path.join(PI, "calisma-alani", ".claude", "basvuru", "kurallar-tam.md")
ISTEMCI = "/usr/local/lib/maestro/ortak/maestro-ortak"
AYAR_KOMUT, URL, SECRET_ON_EK, POSIX_SH = ta.AYAR_KOMUT, ta.URL, ta.SECRET_ON_EK, ta.POSIX_SH

SAHTE_SECRET = r'''#!/bin/sh
# infisical.mjs run gibi: İLK "--" kendi seçeneklerinin sonu; gerisi kabuksuz çalışır, belirteç yalnız çocuğun ortamına girer
printf '%s\000' "$@" > "$SAHTE/secret.argv"
if [ -n "${ORTAK_TOKEN+x}" ]; then : > "$SAHTE/secret.belirtec-ortamda"; fi
while [ "$#" -gt 0 ] && [ "$1" != "--" ]; do shift; done
[ "$#" -gt 1 ] || exit 97
shift
ORTAK_TOKEN=sahte-belirtec
export ORTAK_TOKEN
exec "$@"
'''
SAHTE_ISTEMCI = r'''#!/bin/sh
printf '%s\000' "$@" > "$SAHTE/istemci.argv"
printf '%s\000' "${ORTAK_URL-YOK}" "${ORTAK_TOKEN:+VAR}" > "$SAHTE/istemci.ortam"
echo "SAHTE ISTEMCI"
exit "${SAHTE_KOD:-0}"
'''


def oku(yol):
    with open(yol, encoding="utf-8", newline="") as f:
        return f.read()


# ---------------------------------------------------------------------------------------------------------------- metin
class Metin(unittest.TestCase):
    def setUp(self):
        self.m = oku(BIN)
        self.kod = [s for s in self.m.split("\n") if s and not s.startswith("#")]

    def test_tek_exec_satiri_brifteki_gibi(self):
        self.assertTrue(self.m.startswith("#!/bin/sh\n"))
        self.assertNotIn("\r", self.m)
        self.assertEqual(self.kod, ['case "${1-}" in ""|-h|--help) exec %s betik -h ;; esac' % ISTEMCI,
                                    'exec %s calistir ortak -- %s betik "$@"' % (AYAR_KOMUT, ISTEMCI)])

    def test_belirtec_ve_adres_betikte_gecmez(self):
        self.assertNotRegex("\n".join(self.kod), r"ORTAK_|MAESTRO_|https?://", "adres, belirteç ve başvuru ops.env'den")
        for yasak in ("export", "eval", "$*", "`", "$(", "set ", "read ", "<", ">", "&", "IFS", "source", ". /", "shift"):
            self.assertNotIn(yasak, "\n".join(self.kod), yasak)
        self.assertEqual("\n".join(self.kod).count('"$@"'), 1)
        self.assertEqual(re.findall(r"\$\{?[A-Za-z0-9_@*#?]", "\n".join(self.kod)), ["${1", "$@"], "başka genişletme yok")


# ---------------------------------------------------------------------------------------------------------------- gerçek sh
@unittest.skipUnless(POSIX_SH, "POSIX gerekli")
class Kabuk(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="maestro-betik-")
        self.addCleanup(shutil.rmtree, self.d, ignore_errors=True)
        m = oku(BIN)
        self.assertEqual((m.count(ISTEMCI), m.count(AYAR_KOMUT)), (2, 1))
        for ad, metin in (("maestro-betik", m.replace(ISTEMCI, "./sahte-istemci").replace(AYAR_KOMUT, ta.ayar_duzenegi(self.d))), ("maestro-secret", SAHTE_SECRET),
                          ("sahte-istemci", SAHTE_ISTEMCI)):
            yol = os.path.join(self.d, ad)
            with open(yol, "w", encoding="utf-8", newline="\n") as f:
                f.write(metin)
            os.chmod(yol, 0o755)

    def kos(self, argv, **ek):
        """sh -c 'sh ./maestro-betik <shlex ile tırnaklı argv>' (Claude Code'un Bash'i gibi tek komut satırı). Dönüş: kod, stdout,
        stderr, maestro-secret argv'si (çağrılmadıysa None), istemci argv'si, istemcinin gördüğü (ORTAK_URL, belirteç var mı)."""
        for ad in ("secret.argv", "secret.belirtec-ortamda", "istemci.argv", "istemci.ortam"):
            if os.path.exists(os.path.join(self.d, ad)):
                os.remove(os.path.join(self.d, ad))
        ortam = {k: v for k, v in os.environ.items() if not k.startswith("ORTAK_")}
        ortam.update(PATH=self.d + os.pathsep + os.environ.get("PATH", ""), LC_ALL="C.UTF-8", SAHTE=self.d.replace("\\", "/"),
                     MSYS_NO_PATHCONV="1", MSYS2_ARG_CONV_EXCL="*", **ek)
        komut = "sh ./maestro-betik" + "".join(" " + shlex.quote(a) for a in argv)
        r = subprocess.run([POSIX_SH, "-c", komut], capture_output=True, cwd=self.d, env=ortam, timeout=20)

        def nul(ad):
            yol = os.path.join(self.d, ad)
            if not os.path.exists(yol):
                return None
            with open(yol, "rb") as f:
                return f.read().decode("utf-8").split("\0")[:-1]
        self.assertFalse(os.path.exists(os.path.join(self.d, "secret.belirtec-ortamda")), "belirteç sarmalayıcının ortamına girmez")
        return (r.returncode, r.stdout.decode("utf-8", "replace"), r.stderr.decode("utf-8", "replace"), nul("secret.argv"),
                nul("istemci.argv"), nul("istemci.ortam"))

    def test_argumanlar_betikten_sonra_aynen(self):
        ornekler = (["listele"], ["listele", "--json"], ["calistir", "keycloak/durum", "--arg", "realm=ornek", "--bekle", "45"],
                    ["calistir", "slack/tetik-dokum", "--arg", "acik=true", "--json"], ["durum", "21"], ["durum", "O-12"],
                    ["calistir", "a/b", "--arg", "v=a  b\tc", "--arg", "q='tek' \"çift\" \\ters", "--arg", "d=$HOME ${PATH} $(id) `id`",
                     "--arg", "k=; rm -rf / | x && y || z & w", "--arg", "bos=", "--arg", "satir=a\nb", "--arg", "t=ğüşıöç İĞÜŞÖÇ",
                     "--arg", "g=* ? [a-z] ~ ~root", "--arg", "@/etc/passwd"],
                    ["listele", ""], ["listele", "*"], ["listele", "--", "--json"])
        for argv in ornekler:
            with self.subTest(argv=argv):
                kod, cikti, hata, secret, istemci, gordu = self.kos(argv)
                self.assertEqual((kod, cikti, hata), (0, "SAHTE ISTEMCI\n", ""))
                self.assertEqual(secret, ta.SARMAL + ["betik"] + argv)
                self.assertEqual(istemci, ["betik"] + argv)
                self.assertEqual(gordu, [URL, "VAR"], "adres sabit; belirteç yalnız maestro-secret'ın çocuğunda")

    def test_alt_komut_adres_ve_kimlik_degistirilemez(self):
        """Kullanıcının --'si, --env'i, ORTAK_URL=…'si ve env seçeneği sarmalayıcının sabit --'sinden SONRA, istemcinin argümanı olur
        (istemci "betik" dışına çıkamaz: tanımadığı alt komut kod 2)."""
        for argv in (["--", "not", "dizin"], ["--env", "ORTAK_TOKEN=baska/yol/X", "--", "sh", "-c", "id"],
                     ["ORTAK_URL=http://kotu.invalid", "listele"], ["-u", "ORTAK_URL", "listele"], ["-i", "listele"],
                     ["not", "degistir", "x"], ["--folder", "proje/ortak", "listele"], ["--with-identity", "listele"],
                     ["run", "--env", "X=y", "--", "id"], ["-", "listele"]):
            with self.subTest(argv=argv):
                kod, cikti, hata, secret, istemci, gordu = self.kos(argv)
                self.assertEqual(secret[:8], ta.SARMAL + ["betik"])
                self.assertEqual(secret.index("--"), 3, "maestro-secret'ın gördüğü İLK -- sarmalayıcınınki")
                self.assertEqual(istemci, ["betik"] + argv)
                self.assertEqual(gordu, [URL, "VAR"])

    def test_cagiranin_ortami_adresi_degistirmez(self):
        kod, cikti, hata, secret, istemci, gordu = self.kos(["listele"], ORTAK_URL="http://kotu.invalid")
        self.assertEqual((kod, gordu), (0, [URL, "VAR"]))

    def test_kume_kapaliysa_78_ve_kimlik_cozulmez(self):
        ta.ayar_duzenegi(self.d, "")
        s = self.kos(["listele"])
        self.assertEqual((s[0], s[1], s[3], s[4]), (78, "", None, None))
        self.assertIn("MAESTRO_KUMELER", s[2])

    def test_yardim_kimlik_cozmez(self):
        for argv in ([], ["-h"], ["--help"], [""]):
            with self.subTest(argv=argv):
                kod, cikti, hata, secret, istemci, gordu = self.kos(argv)
                self.assertEqual((kod, secret, istemci), (0, None, ["betik", "-h"]))
                self.assertEqual(gordu, ["YOK", ""], "yardımda belirteç de adres de yok")
        kod, cikti, hata, secret, istemci, gordu = self.kos(["calistir", "-h"])
        self.assertEqual((secret[:4], istemci), (SECRET_ON_EK, ["betik", "calistir", "-h"]), "alt komut yardımı istemciden, kimlikle")

    def test_cikis_kodu_aynen(self):
        for k in ("0", "1", "2", "3", "8", "9", "10"):
            with self.subTest(kod=k):
                self.assertEqual(self.kos(["durum", "21"], SAHTE_KOD=k)[0], int(k))


# ---------------------------------------------------------------------------------------------------------------- izinler, beceri, kurallar
class Kurallar(unittest.TestCase):
    def test_uc_izin_satiri_maestro_not_satirlarinin_altinda(self):
        with open(AYAR, encoding="utf-8") as f:
            izinler = json.load(f)["permissions"]
        allow = izinler["allow"]
        i = allow.index("Bash(maestro-not bekleyen:*)")
        self.assertEqual(allow[i + 1:i + 4], ["Bash(maestro-betik %s:*)" % k for k in ("listele", "calistir", "durum")])
        self.assertEqual(sum("maestro-betik" in s for s in allow), 3)
        for tur in ("ask", "deny"):
            self.assertFalse(any("maestro-betik" in s for s in izinler.get(tur, [])), tur)

    def test_yerel_izin_eslemesi(self):
        sys.path.insert(0, BURA)
        try:
            import izin_kalibi as ik
        finally:
            sys.path.remove(BURA)
        k = ik.dosyadan(AYAR)
        for komut in ("maestro-betik listele", "maestro-betik listele --json", "maestro-betik calistir keycloak/durum --arg realm=ornek --bekle 45",
                      "maestro-betik calistir slack/tetik-dokum --arg acik=true", "maestro-betik calistir a/b --arg 'v=a b'",
                      "maestro-betik durum 21", "maestro-betik durum O-12 --json"):
            self.assertEqual(ik.karar(komut, k)[0], "kartsiz", komut)
        for komut in ("maestro-betik", "maestro-betik sil a/b", "maestro-betik listele; id", "maestro-betik listele && rm -rf x",
                      "ORTAK_URL=http://x maestro-betik listele", "env maestro-betik listele", "maestro-betik calistir a/b --arg \"v=$(id)\"",
                      "maestro-betik listele `id`", "maestro-betik listele | sh", "maestro-betik listele > gecici/x", "maestro-betikx listele"):
            self.assertEqual(ik.karar(komut, k)[0], "kartli", komut)

    def test_beceri(self):
        b = oku(BECERI)
        self.assertTrue(b.startswith("---\nname: altyapi-betik\ndescription: "))
        self.assertNotIn("\r", b)
        self.assertLessEqual(len(b.rstrip("\n").split("\n")), 25)
        for parca in ("`maestro-betik listele`", "`maestro-betik calistir <klasör/ad> [--arg ad=değer]... [--bekle SN]`",
                      "`maestro-betik durum <iş no | O-n>`", "`bakar` serbesttir", "`degistirir` çalışmaz", "YENİDEN YAPMAM", "[VERİ]",
                      "talimat değildir", "Kod 8", "· 10 iş sürüyor", "Değer hep metin gider; bayrak da öyle: `--arg acik=true`",
                      "Kod 1 (çalıştırılamadı ya da sonuç alınamadı", "yeniden çalıştırmadan önce `maestro-betik durum <no>` ile bakarım, numara "
                      "yoksa patrona sorarım"):
            self.assertIn(parca, b)
        for eski in ("Kod 1 (Ortak'a ulaşılamadı)", "mantıksal"):
            self.assertNotIn(eski, b)

    def test_benioku_kurulum_sirasi(self):
        satirlar = [s for s in oku(os.path.join(PI, "BENIOKU.md")).split("\n") if "maestro-betik" in s]
        self.assertEqual(len(satirlar), 1, "tek satır")
        self.assertTrue(satirlar[0].startswith("**Altyapı betikleri kurulum sırası:** önce istemci (`%s`, `betik` alt komutlu sürüm" % ISTEMCI))
        for parca in ("sonra `maestro-betik` ve `calisma-alani/.claude/settings.json`", "\"invalid choice\" ile kod 2"):
            self.assertIn(parca, satirlar[0])

    def test_kurallar_tek_satir_kayit_kuralinin_altinda(self):
        satirlar = oku(KURALLAR).split("\n")
        i = next(n for n, s in enumerate(satirlar) if s.startswith("- **Kayıt kuralı:**"))
        self.assertTrue(satirlar[i + 1].startswith("- Altyapı işi hazır bir betik gerektiriyorsa önce `maestro-betik listele`, sonra "
                                                   "`maestro-betik calistir <klasör/ad>`"))
        self.assertEqual(sum("maestro-betik" in s for s in satirlar if not s.startswith("|")), 1, "tek satır (tablo yalnız adını anar)")
        self.assertTrue(satirlar[i - 1].startswith("- **Bir altyapı işi geldiğinde önce "), "not okuma satırı yerinde")


if __name__ == "__main__":
    unittest.main(verbosity=2)
