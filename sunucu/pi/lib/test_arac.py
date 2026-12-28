# -*- coding: utf-8 -*-
"""maestro-arac (sunucu/pi/bin) sınamaları: Ortak'ın genel araç kapısının Pi sarmalayıcısı (istemci: ubden-deploys ortak/istemci/maestro-ortak
`arac`; istemcinin kendi sınamaları ortak/istemci/test_arac.py: liste, bilgi, girdi kuralları, reddedilen adlar, yinelememe).

- Metin: tek exec satırı (ayar.py calistir ortak -- <istemci> arac "$@"); maestro-betik'in aynısı, alt komut arac. Betikte ne adres ne
  belirteç adı geçer; "$@" tek ve tırnaklı; eval, $*, ters tırnak, yönlendirme yok.
- Gerçek sh'de gerçek ayar.py (sahte ops.env), sahte maestro-secret (infisical.mjs run gibi) ve sahte istemciyle: argümanlar AYNEN "arac"tan sonra gider; alt komut, adres
  ve kimlik değişmez; -h / argümansız kimlik çözmeden istemcinin yardımı; çıkış kodu aynen; standart girdi bayt bayt geçer.
- İzinler: allow'da maestro-betik satırlarının hemen altında `liste`, `bilgi` ve YALNIZ (1) salt okuyan ve (2) kararı Ortak'ın kendi onay
  kartına bırakan araçlar; (3) doğrudan yazan / dışarı gönderen ve istemcinin reddettiği araçlar allow'da yok (yerel izin eşleyicisiyle kartlı).
  Listeler aşağıda TEK yerde; Ortak 0.5.20 araclar.py ile (sahip rolünün gördüğü 100 araç) karşılaştırılarak çıkarıldı.
- Kural metinleri: whatsapp becerisi (gerçek çağrı biçimi) ve CLAUDE.md araçlar satırı (en çok ~200 karakterlik ek).
sh yoksa (Windows'ta Git Bash dışı) gerçek kabuk sınamaları atlanır.
Çalıştırma:  python -W error -m unittest test_arac -v   (sunucu/pi/lib içinde)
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
PI = os.path.dirname(BURA)
BIN = os.path.join(PI, "bin", "maestro-arac")
AYAR = os.path.join(PI, "calisma-alani", ".claude", "settings.json")
CLAUDE = os.path.join(PI, "calisma-alani", "CLAUDE.md")
BECERI = os.path.join(PI, "calisma-alani", ".claude", "skills", "whatsapp", "SKILL.md")
ISTEMCI = "/usr/local/lib/maestro/ortak/maestro-ortak"
AYAR_KOMUT = "/usr/bin/python3 -I /usr/local/lib/maestro/ayar.py"   # mutlak yol: PATH'ten aranmaz
URL = "https://ortak.ornek.com/memory"
SIR = "proje/ortak/ORTAK_TOKEN"
OPS = "MAESTRO_KUMELER=ortak\nORTAK_URL=%s\nMAESTRO_SIR_ORTAK_TOKEN=%s\n" % (URL, SIR)
SECRET_ON_EK = ["run", "--env", "ORTAK_TOKEN=" + SIR, "--"]
SARMAL = SECRET_ON_EK + ["/usr/bin/env", "ORTAK_URL=" + URL, "./sahte-istemci"]     # maestro-secret'ın gördüğü argv'nin sabit başı
POSIX_SH = shutil.which("sh") if os.name == "posix" else None


def ayar_duzenegi(dizin, ops=OPS, secret="./maestro-secret"):
    """Gerçek ayar.py'yi `dizin`deki ops.env ve sahte maestro-secret ile çalıştıran başlatıcı kurar; sarmalayıcıda AYAR_KOMUT yerine
    yazılacak komutu döndürür. Böylece betiğin tek satırı uçtan uca (küme, başvuru, adres, exec) sınanır."""
    with open(os.path.join(dizin, "ops.env"), "w", encoding="utf-8", newline="\n") as f:
        f.write(ops)
    with open(os.path.join(dizin, "ayar-sahte.py"), "w", encoding="utf-8", newline="\n") as f:
        f.write("import sys\nsys.dont_write_bytecode = True\nsys.path.insert(0, %r)\nimport ayar\nayar.OPS, ayar.KOPYA, ayar.SECRET = %r, %r, %r\n"
                "sys.exit(ayar.ana(sys.argv[1:]))\n" % (BURA, os.path.join(dizin, "ops.env"), os.path.join(dizin, "yok.json"), secret))
    return shlex.quote(sys.executable) + " -I ./ayar-sahte.py"

# (1) salt okuyan: yazar=False (olgu_ara: yazar=True ama araclar.SALT_OKUNUR'da; yalnız okur). REST'e özgü okumalar: defter_ozet,
#     posta_sablon_uret (şablonu işler, taslak açmaz), dogrula (bütünlük denetimi).
OKUYAN = ("defter_bugun", "defter_hafta", "defter_listele", "defter_goster", "defter_ozet", "defter_takvim", "taahhut_listele", "hafiza_ara",
          "hafiza_oku", "olgu_ara", "kisi_ara", "eylem_listele", "posta_gelen", "posta_bekleyen", "posta_oku", "posta_gonderen_tani", "muhatap_bul",
          "posta_ara", "posta_ek_metin", "posta_eslestir", "posta_sablon_listele", "posta_sablon_uret", "engine_ajanlar", "engine_gorev_durum",
          "engine_bekleyenler", "engine_bitenler", "engine_devirler", "muhasebe_ozet", "muhasebe_faturalar", "muhasebe_cari", "muhasebe_ekstre", "muhasebe_giderler",
          "onay_listele", "oto_onay_listele", "yol_ara", "yol_listele", "kullanim_ozet", "artefakt_ara", "artefakt_oku", "belge_sablon_listele",
          "video_kareler", "ses_listele", "kutu_ara", "kutu_oku", "bildirim_kurali_listele", "altyapi_oku", "beceri_listele", "beceri_adaylar",
          "dogrula")
# (2) yazar ama kararı Ortak'ın kendi onay kartına bırakır: whatsapp.py arac_gonder ("Hiçbir koşulda göndermez", INSERT INTO onay + kart);
#     yol.py arac_oner (öneri + INSERT INTO onay + kart; onaysız kullanılmaz); altyapi_betik (listele / durum okuma, bakar betik doğrudan
#     — var olan `maestro-betik calistir` izni gibi —, degistirir "kim çağırırsa çağırsın" kart).
KARTA_BIRAKAN = ("whatsapp_gonder", "yol_oner", "altyapi_betik")
# (3) doğrudan yazan / dışarı gönderen / para ya da kota harcayan: Pi'de izin kartına düşer (allow yok).
DOGRUDAN = ("defter_kalem_ekle", "defter_donem_kapat", "defter_kanit_ekle", "defter_eslestir", "taahhut_ekle", "taahhut_kapat", "yetki_denetle",
            "olgu_yaz", "eylem_ekle", "posta_taslak", "posta_taslak_sil", "slack_yaz", "engine_gorev_ac",
            "engine_gorev_yorum", "engine_devir_bitir", "muhasebe_ekstre_pdf", "artefakt_sil", "belge_olustur", "artefakt_guncelle", "artefakt_paylas",
            "artefakt_yukle", "donustur", "donusum_durum", "artefakt_metin", "artefakt_ice_al", "gorsel_uret", "video_uret", "video_durum", "ses_uret",
            "ses_efekt", "muzik_uret", "asistana_sor", "gorev_devret", "whatsapp_sahibe", "bildirim_kurali_ekle", "bildirim_kurali_sil",
            "bildirim_olay", "altyapi_not_yaz", "beceri_oner", "beceri_aday_kapat")
# İstemcinin reddettiği (sunucuya hiç gitmez): ortak/istemci/maestro-ortak ARAC_RED + `_karar` soneki. posta_gonder: gönderim
# yalnız posta penceresindeki Gönder ile (maestro-mail taslak). yetki_yaz (kalıcı gönderim yetkisi) ve defter_geri_al (yönetim; yazmaları
# geri alır): karar sahibinindir.
REDDEDILEN = ("gizli_deger_yaz", "gizli_deger_sil", "onay_karar", "yol_karar", "yol_emekli", "oto_onay_kapat", "posta_gonder", "yetki_yaz",
              "defter_geri_al")
# Allow'da başka bir aracın öneki olan ad (muhasebe_ekstre ⊂ muhasebe_ekstre_pdf) `:*` ile yazılmaz: yalnız çıplak ad ve `--` ile başlayan
# seçenekler (eşleştirici önek eşleşmesi yapsa da sözcük sınırına baksa da öbür ad geçmez).
DAR_BICIM = {"muhasebe_ekstre": ("", " --girdi:*", " --girdi-dosya:*", " --json:*")}

SAHTE_SECRET = r'''#!/bin/sh
# infisical.mjs run gibi: İLK "--" kendi seçeneklerinin sonu; gerisi kabuksuz çalışır (exec: standart girdi aynen geçer), belirteç yalnız
# çocuğun ortamına girer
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
cat > "$SAHTE/istemci.stdin"
echo "SAHTE ISTEMCI"
exit "${SAHTE_KOD:-0}"
'''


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


# ---------------------------------------------------------------------------------------------------------------- metin
class Metin(unittest.TestCase):
    def setUp(self):
        self.m = oku(BIN)
        self.kod = [s for s in self.m.split("\n") if s and not s.startswith("#")]

    def test_tek_exec_satiri_maestro_betik_kalibi(self):
        self.assertTrue(self.m.startswith("#!/bin/sh\n"))
        self.assertNotIn("\r", self.m)
        self.assertEqual(self.kod, ['case "${1-}" in ""|-h|--help) exec %s arac -h ;; esac' % ISTEMCI,
                                    'exec %s calistir ortak -- %s arac "$@"' % (AYAR_KOMUT, ISTEMCI)])
        betik = [s for s in oku(os.path.join(PI, "bin", "maestro-betik")).split("\n") if s and not s.startswith("#")]
        self.assertEqual([s.replace(" betik ", " arac ") for s in betik], self.kod, "maestro-betik'in aynısı, alt komut arac")

    def test_belirtec_ve_adres_betikte_gecmez_genisletme_ve_yonlendirme_yok(self):
        kod = "\n".join(self.kod)
        self.assertNotRegex(kod, r"ORTAK_|MAESTRO_|https?://", "adres, belirteç ve başvuru ops.env'den; ortamdan okunan ORTAK_* yok")
        for yasak in ("export", "eval", "$*", "`", "$(", "set ", "read ", "<", ">", "&", "IFS", "source", ". /", "shift", "cat", "tee"):
            self.assertNotIn(yasak, kod, yasak)
        self.assertEqual(kod.count('"$@"'), 1)
        self.assertEqual(re.findall(r"\$\{?[A-Za-z0-9_@*#?]", kod), ["${1", "$@"], "başka genişletme yok")
        self.assertEqual(kod.count(" arac "), 2, "alt komut sabit: arac")


# ---------------------------------------------------------------------------------------------------------------- gerçek sh
@unittest.skipUnless(POSIX_SH, "POSIX gerekli")
class Kabuk(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="maestro-arac-")
        self.addCleanup(shutil.rmtree, self.d, ignore_errors=True)
        m = oku(BIN)
        self.assertEqual((m.count(ISTEMCI), m.count(AYAR_KOMUT)), (2, 1))
        for ad, metin in (("maestro-arac", m.replace(ISTEMCI, "./sahte-istemci").replace(AYAR_KOMUT, ayar_duzenegi(self.d))), ("maestro-secret", SAHTE_SECRET),
                          ("sahte-istemci", SAHTE_ISTEMCI)):
            yol = os.path.join(self.d, ad)
            with open(yol, "w", encoding="utf-8", newline="\n") as f:
                f.write(metin)
            os.chmod(yol, 0o755)

    def kos(self, argv, stdin=b"", **ek):
        """sh -c 'sh ./maestro-arac <shlex ile tırnaklı argv>' (Claude Code'un Bash'i gibi tek komut satırı). Dönüş: kod, stdout, stderr,
        maestro-secret argv'si (çağrılmadıysa None), istemci argv'si, istemcinin gördüğü (ORTAK_URL, belirteç var mı), istemcinin stdin'i."""
        for ad in ("secret.argv", "secret.belirtec-ortamda", "istemci.argv", "istemci.ortam", "istemci.stdin"):
            if os.path.exists(os.path.join(self.d, ad)):
                os.remove(os.path.join(self.d, ad))
        ortam = {k: v for k, v in os.environ.items() if not k.startswith("ORTAK_")}
        ortam.update(PATH=self.d + os.pathsep + os.environ.get("PATH", ""), LC_ALL="C.UTF-8", SAHTE=self.d.replace("\\", "/"),
                     MSYS_NO_PATHCONV="1", MSYS2_ARG_CONV_EXCL="*", **ek)
        komut = "sh ./maestro-arac" + "".join(" " + shlex.quote(a) for a in argv)
        r = subprocess.run([POSIX_SH, "-c", komut], input=stdin, capture_output=True, cwd=self.d, env=ortam, timeout=20)

        def nul(ad):
            yol = os.path.join(self.d, ad)
            if not os.path.exists(yol):
                return None
            with open(yol, "rb") as f:
                return f.read().decode("utf-8").split("\0")[:-1]

        def ham(ad):
            yol = os.path.join(self.d, ad)
            if not os.path.exists(yol):
                return None
            with open(yol, "rb") as f:
                return f.read()
        self.assertFalse(os.path.exists(os.path.join(self.d, "secret.belirtec-ortamda")), "belirteç sarmalayıcının ortamına girmez")
        return (r.returncode, r.stdout.decode("utf-8", "replace"), r.stderr.decode("utf-8", "replace"), nul("secret.argv"),
                nul("istemci.argv"), nul("istemci.ortam"), ham("istemci.stdin"))

    def test_argumanlar_aractan_sonra_aynen(self):
        ornekler = (["liste"], ["liste", "--ara", "whatsapp", "--json"], ["bilgi", "whatsapp_gonder"],
                    ["whatsapp_gonder", "--girdi-dosya", "gecici/wa.json"],
                    ["muhasebe_cari", "--girdi", '{"ara": "a  b\tc", "q": "\'tek\' \\"çift\\" \\ters $HOME ${PATH} $(id) `id`"}'],
                    ["slack_yaz", "--girdi", '{"metin": "k=; rm -rf / | x && y || z & w\nikinci satır ğüşıöç İĞÜŞÖÇ"}'],
                    ["x", "*", "?", "[a-z]", "~", "~root"], ["liste", ""], ["--", "--json"], ["onay_karar", "--girdi", '{"id": "O-1"}'])
        for argv in ornekler:
            with self.subTest(argv=argv):
                kod, cikti, hata, secret, istemci, gordu, _ = self.kos(argv)
                self.assertEqual((kod, cikti, hata), (0, "SAHTE ISTEMCI\n", ""))
                self.assertEqual(secret, SARMAL + ["arac"] + argv)
                self.assertEqual(istemci, ["arac"] + argv)
                self.assertEqual(gordu, [URL, "VAR"], "adres sabit; belirteç yalnız maestro-secret'ın çocuğunda")

    def test_alt_komut_adres_ve_kimlik_degistirilemez(self):
        """Kullanıcının --'si, --env'i, ORTAK_URL=…'si ve env seçeneği sarmalayıcının sabit --'sinden SONRA, istemcinin argümanı olur
        (istemci "arac" dışına çıkamaz: tanımadığı ad ya da seçenek kod 2, argümanı yinelemez)."""
        for argv in (["--", "not", "dizin"], ["--env", "ORTAK_TOKEN=baska/yol/X", "--", "sh", "-c", "id"], ["ORTAK_URL=http://kotu.invalid", "liste"],
                     ["-u", "ORTAK_URL", "liste"], ["-i", "liste"], ["gizli", "yaz", "proje/x/K", "--uret"], ["betik", "calistir", "a/b"],
                     ["not", "degistir", "x"], ["--folder", "proje/ortak", "liste"], ["--with-identity", "liste"], ["run", "--env", "X=y", "--", "id"],
                     ["-", "liste"]):
            with self.subTest(argv=argv):
                kod, cikti, hata, secret, istemci, gordu, _ = self.kos(argv)
                self.assertEqual(secret[:8], SARMAL + ["arac"])
                self.assertEqual(secret.index("--"), 3, "maestro-secret'ın gördüğü İLK -- sarmalayıcınınki")
                self.assertEqual(istemci, ["arac"] + argv)
                self.assertEqual(gordu, [URL, "VAR"])

    def test_cagiranin_ortami_adresi_degistirmez(self):
        kod, cikti, hata, secret, istemci, gordu, _ = self.kos(["liste"], ORTAK_URL="http://kotu.invalid")
        self.assertEqual((kod, gordu), (0, [URL, "VAR"]))

    def test_kume_kapaliysa_78_ve_kimlik_cozulmez(self):
        for ops, parca in (("", "MAESTRO_KUMELER"), ("MAESTRO_KUMELER=ortak\n", "ORTAK_URL")):
            with self.subTest(ops=ops):
                ayar_duzenegi(self.d, ops)
                kod, cikti, hata, secret, istemci, _, _ = self.kos(["liste"], ORTAK_URL="http://kotu.invalid")
                self.assertEqual((kod, cikti, secret, istemci), (78, "", None, None))
                self.assertIn(parca, hata)
                self.assertEqual(hata.count("\n"), 1, "tek satır neden")

    def test_yardim_kimlik_cozmez(self):
        for argv in ([], ["-h"], ["--help"], [""]):
            with self.subTest(argv=argv):
                kod, cikti, hata, secret, istemci, gordu, _ = self.kos(argv)
                self.assertEqual((kod, secret, istemci), (0, None, ["arac", "-h"]))
                self.assertEqual(gordu, ["YOK", ""], "yardımda belirteç de adres de yok")
        kod, cikti, hata, secret, istemci, gordu, _ = self.kos(["liste", "-h"])
        self.assertEqual((secret[:4], istemci), (SECRET_ON_EK, ["arac", "liste", "-h"]), "alt komut yardımı istemciden, kimlikle")

    def test_cikis_kodu_aynen(self):
        for k in ("0", "1", "2", "3", "4", "6", "8", "10"):
            with self.subTest(kod=k):
                self.assertEqual(self.kos(["muhasebe_ozet"], SAHTE_KOD=k)[0], int(k))

    def test_standart_girdi_istemciye_bayt_bayt_gecer(self):
        for girdi in (b'{"alici": "+90 555 000 00 00"}\n', b'{"a": 1}\r\n\r\n', "ğüş\x01 \t".encode(), b""):
            with self.subTest(girdi=girdi):
                sonuc = self.kos(["whatsapp_gonder"], stdin=girdi)
                self.assertEqual((sonuc[0], sonuc[6]), (0, girdi))


# ---------------------------------------------------------------------------------------------------------------- izinler
class Izinler(unittest.TestCase):
    def test_listeler_ayrik_ve_tam(self):
        kumeler = (OKUYAN, KARTA_BIRAKAN, DOGRUDAN, REDDEDILEN)
        hepsi = [a for k in kumeler for a in k]
        self.assertEqual(len(hepsi), len(set(hepsi)), "bir araç tek listede")
        self.assertEqual((len(OKUYAN), len(KARTA_BIRAKAN), len(DOGRUDAN), len(REDDEDILEN), len(hepsi)), (49, 3, 40, 9, 101),
                         "sahip rolünün gördüğü 101 araç (95 MCP + 6 REST'e özgü; Ortak 0.5.37)")
        self.assertTrue(all(re.fullmatch(r"[a-z][a-z0-9_]{1,63}", a) for a in hepsi))
        self.assertFalse([a for a in OKUYAN + KARTA_BIRAKAN + DOGRUDAN if a.endswith("_karar")], "_karar ile biten her araç istemcide reddedilir")

    def test_allow_satirlari_yalniz_okuyan_ve_karta_birakan(self):
        allow = izinler()["allow"]
        beklenen = [s for a in ("liste", "bilgi") + OKUYAN + KARTA_BIRAKAN
                    for s in (["Bash(maestro-arac %s%s)" % (a, e) for e in DAR_BICIM[a]] if a in DAR_BICIM else ["Bash(maestro-arac %s:*)" % a])]
        i = allow.index("Bash(maestro-betik durum:*)")
        self.assertEqual(allow[i + 1:i + 1 + len(beklenen)], beklenen, "maestro-betik satırlarının hemen altında, tek blok")
        self.assertEqual([s for s in allow if "maestro-arac" in s], beklenen, "başka maestro-arac satırı yok")
        for a in DOGRUDAN + REDDEDILEN:
            self.assertFalse([s for s in allow if re.search(r"maestro-arac\s+%s\b" % a, s)], a)
        for tur in ("ask", "deny"):
            self.assertFalse(any("maestro-arac" in s for s in izinler().get(tur, [])), tur)

    def test_yerel_izin_eslemesi(self):
        ik, k = eslestirici()
        for a in OKUYAN + KARTA_BIRAKAN:
            for ek in ("", " --girdi-dosya gecici/%s.json" % a, " --girdi '{\"a\": 1}' --json"):
                with self.subTest(komut=a + ek):
                    self.assertEqual(ik.karar("maestro-arac %s%s" % (a, ek), k)[0], "kartsiz")
        for komut in ("maestro-arac liste", "maestro-arac liste --ara whatsapp", "maestro-arac bilgi whatsapp_gonder --json"):
            self.assertEqual(ik.karar(komut, k)[0], "kartsiz", komut)
        for a in DOGRUDAN + REDDEDILEN + ("x_karar", "yukleme"):
            with self.subTest(komut=a):
                self.assertEqual(ik.karar("maestro-arac %s --girdi-dosya gecici/x.json" % a, k)[0], "kartli")
        for komut in ("maestro-arac", "maestro-arac -h", "maestro-arac muhasebe_ekstre_pdf --girdi-dosya gecici/x.json",
                      "maestro-arac muhasebe_ekstrex", "maestro-arac whatsapp_gonderx", "maestro-arac liste; id", "maestro-arac liste && rm -rf x",
                      "ORTAK_URL=http://x maestro-arac liste", "env maestro-arac liste", "maestro-arac hafiza_ara --girdi \"$(cat x)\"",
                      "maestro-arac liste `id`", "maestro-arac liste | sh", "maestro-arac liste > gecici/x",
                      "maestro-arac whatsapp_gonder <<'S'\n{}\nS", "maestro-aracx liste"):
            with self.subTest(komut=komut):
                self.assertEqual(ik.karar(komut, k)[0], "kartli", komut)

    def test_onek_cakisan_ad_yildizli_satirla_yazilamaz(self):
        """Genel kural: allow'da `:*` ile yazılan hiçbir ad, allow'da olmayan başka bir aracın (ya da reddedilen adın) öneki değildir; öyleyse
        o ad DAR_BICIM'le yazılır (çıplak ad + `--` ile başlayan seçenekler). Bugün tek çift: muhasebe_ekstre ⊂ muhasebe_ekstre_pdf."""
        allow = izinler()["allow"]
        adlar = set(OKUYAN + KARTA_BIRAKAN + DOGRUDAN + REDDEDILEN) | {"liste", "bilgi", "yukleme", "x_karar"}
        satirlar = [m.group(1) for m in (re.fullmatch(r"Bash\(maestro-arac (.+)\)", s) for s in allow) if m]
        izinli = {s.split(" ")[0].replace(":*", "") for s in satirlar}
        for s in satirlar:
            ad, _, kalan = s.partition(" ")
            if ad.endswith(":*"):
                ad = ad[:-2]
                onek_olan = sorted(b for b in adlar - izinli if b != ad and b.startswith(ad))
                self.assertEqual(onek_olan, [], "`maestro-arac %s:*` izinsiz adların öneki: DAR_BICIM ile yaz" % ad)
            else:
                self.assertTrue(kalan == "" or (kalan.startswith("--") and kalan.endswith(":*") and " " not in kalan), s)
        cakisan = sorted((a, b) for a in izinli for b in adlar - izinli if b != a and b.startswith(a))
        self.assertEqual(cakisan, [("muhasebe_ekstre", "muhasebe_ekstre_pdf")])
        self.assertEqual(set(DAR_BICIM), {a for a, _ in cakisan}, "çakışan her ad dar biçimde, dar biçimdeki her ad çakışan")

    def test_izinsiz_ad_hicbir_allow_satiriyla_eslesmez(self):
        """İki varsayım altında: (a) `Bash(P:*)` saf önek eşleşmesi (komut P ile başlar), `Bash(P)` tam eşitlik; (b) sözcük sınırı (izin_kalibi).
        İzinsiz (3), reddedilen ve sahte adların hiçbir biçimi allow'la geçmez; izinli adlar iki varsayımda da geçer."""
        allow = [s[5:-1] for s in izinler()["allow"] if s.startswith("Bash(maestro-arac")]
        ik, k = eslestirici()

        def onekle_gecer(komut):
            return any(komut.startswith(p[:-2]) if p.endswith(":*") else komut == p for p in allow)
        bicimler = ("", " --girdi-dosya gecici/x.json", " --girdi '{\"a\": 1}'", " --json")
        for a in DOGRUDAN + REDDEDILEN + ("muhasebe_ekstre_pdf", "x_karar", "yukleme"):
            for e in bicimler:
                with self.subTest(komut=a + e):
                    self.assertFalse(onekle_gecer("maestro-arac %s%s" % (a, e)))
                    self.assertEqual(ik.karar("maestro-arac %s%s" % (a, e), k)[0], "kartli")
        for a in OKUYAN + KARTA_BIRAKAN:
            for e in bicimler:
                with self.subTest(komut=a + e):
                    self.assertTrue(onekle_gecer("maestro-arac %s%s" % (a, e)))
        for komut in ("maestro-arac muhasebe_ekstre_pdf", "maestro-arac muhasebe_ekstre_pdf --girdi-dosya gecici/x.json",
                      "maestro-arac muhasebe_ekstre_pdf --json", "maestro-arac muhasebe_ekstrex --girdi '{}'", "maestro-arac muhasebe_ekstre=x",
                      "maestro-arac muhasebe_ekstre x"):
            with self.subTest(komut=komut):
                self.assertFalse(onekle_gecer(komut), komut)
                self.assertEqual(ik.karar(komut, k)[0], "kartli", komut)


# ---------------------------------------------------------------------------------------------------------------- kural metinleri
class KuralMetinleri(unittest.TestCase):
    def test_whatsapp_becerisi_gercek_cagri_bicimi(self):
        b = oku(BECERI)
        self.assertTrue(b.startswith("---\nname: whatsapp\ndescription: "))
        self.assertNotIn("\r", b)
        self.assertLessEqual(len(b.rstrip("\n").split("\n")), 40)
        for parca in ("`maestro-arac whatsapp_gonder --girdi-dosya gecici/", "Write ile `gecici/<ad>.json`", "heredoc, boru yok",
                      "`maestro-arac bilgi <araç>`", "Başka WhatsApp aracıyla (doğrudan gönderen bağlayıcı) müşteriye mesaj yollamam.",
                      "Araç GÖNDERMEZ", "kod 10", "kartı ben onaylamam", "yeniden çağırmam", "Kod 8", "`maestro-arac onay_listele`",
                      "`maestro-arac whatsapp_sahibe --girdi-dosya gecici/", "`maestro-arac bildirim_kurali_ekle --girdi-dosya gecici/",
                      "`maestro-arac bildirim_kurali_listele`", "`maestro-arac bildirim_kurali_sil", "[SINAMA]", "`odeme_alindi`",
                      "Doğrudan yazan ya da gönderen araçlar (`whatsapp_sahibe`, `bildirim_kurali_ekle`, `bildirim_kurali_sil`) Pi'de izin "
                      "kartına düşer, otomatik onayda da",
                      "WhatsApp Business bağlayıcısının (MCP) GÖNDEREN araçlarını müşteriye mesaj için kullanmam; gönderim yalnız "
                      "`whatsapp_gonder` ve onay kartıyla."):
            self.assertIn(parca, b)
        for eski in ("`maestro-ortak` REST", "ÇAĞIRMA", "kullan.\n", "ver;", "bak;"):
            self.assertNotIn(eski, b.split("---", 2)[2], "eski / ikinci tekil biçim: " + eski)
        ornek = json.loads(re.search(r"`(\{\"alici\".*?\})`", b).group(1))
        self.assertEqual((ornek["alici"], ornek["sablon"], len(ornek["degiskenler"])), ("+90 555 000 00 00", "odeme_alindi", 4), "sahte numara")
        anilan = set(re.findall(r"maestro-arac ([a-z][a-z0-9_]+)", b)) - {"bilgi", "liste"}
        self.assertTrue(anilan)
        self.assertTrue(anilan <= set(OKUYAN + KARTA_BIRAKAN + DOGRUDAN), "anılan her araç sınıflanmış: %s" % anilan)

    def test_claude_md_araclar_satiri(self):
        satirlar = oku(CLAUDE).split("\n")
        bulunan = [s for s in satirlar if s.startswith("- Araçlar:") and "maestro-arac" in s]   # talimat maddesi de adı anar (yol listesi)
        self.assertEqual(len(bulunan), 1, "tek Araçlar satırı")
        s = bulunan[0]
        self.assertTrue(s.startswith("- Araçlar: `maestro-api <METOD> <servis> <yol>`"))
        ek = s[s.index("`maestro-arac liste"):s.index("`maestro-zabbix ")]
        self.assertLessEqual(len(ek), 200)
        for parca in ("`maestro-arac liste | bilgi <ad> | <ad> --girdi-dosya …`", "WhatsApp", "bildirim kuralları", "muhasebe", "posta", "kullanım",
                      "\"bende yok\" demeden önce `maestro-arac liste --ara …`"):
            self.assertIn(parca, ek)
        self.assertLess(s.index("`maestro-gh` (GitHub)"), s.index("`maestro-arac liste"), "maestro-gizli ile maestro-gh arası değişmedi")


if __name__ == "__main__":
    unittest.main(verbosity=2)
