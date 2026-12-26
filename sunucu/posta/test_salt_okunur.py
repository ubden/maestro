# -*- coding: utf-8 -*-
"""salt_okunur.py (2026-12-03): onay kapısının kod okuma muafiyeti için salt okunur komut kanıtı. Olumsuz ağırlıklı: kanıt
yoksa koruma. Sahte ev dizini: maestro-panel (kod, yedek, .yerel-anahtar, vapid.pem, masa-ayar.json, push-aboneler.json,
venv, ara-ses), maestro-slack, maestro/hafiza."""
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "pi", "panel"))
import salt_okunur as so  # noqa: E402

WINDOWS = os.name == "nt"


def yaz(yol, metin="x\n", kip=None):
    os.makedirs(os.path.dirname(yol), exist_ok=True)
    with open(yol, "w", encoding="utf-8") as f:
        f.write(metin)
    if kip is not None:
        os.chmod(yol, kip)


class SaltOkunurTemel(unittest.TestCase):
    def setUp(self):
        self.ev = os.path.realpath(tempfile.mkdtemp(prefix="so-ev-")).replace("\\", "/")
        self.addCleanup(shutil.rmtree, self.ev, True)
        self.p = self.ev + "/maestro-panel"
        yaz(self.p + "/panel.py", "HITAP_DURDURMA_SOZLERI = ('dur',)\nSENSEI_PENCERE_SN = 20\n")
        yaz(self.p + "/ses_ucu.py", "hitapsız = 1\n")
        yaz(self.p + "/ara_soz.py", "MAESTRO_HITAP_SN = 20\n")
        yaz(self.p + "/panel.py.yedek-el-20261201", "eski kod\n")
        yaz(self.p + "/static/konsol.js", "const a = 1;\n")
        yaz(self.p + "/static/marka/logo.png", "PNG")
        yaz(self.p + "/okunus.json", '{"a": 1}\n')
        yaz(self.p + "/durum.json", '{"model": "x"}\n')
        yaz(self.p + "/.yerel-anahtar", "GIZLI-ANAHTAR-DEGERI\n", 0o600)
        yaz(self.p + "/vapid.pem", "-----BEGIN PRIVATE KEY-----\n", 0o600)
        yaz(self.p + "/masa-ayar.json", '{"anahtar": 1}\n', 0o600)
        yaz(self.p + "/push-aboneler.json", '[]\n', 0o600)
        yaz(self.p + "/venv/lib/python3/site-packages/certifi/cacert.pem", "CERT")
        yaz(self.p + "/venv/lib/python3/site-packages/aiohttp/web.py", "def f(): pass\n")
        yaz(self.p + "/venv/lib/python3/site-packages/pip/_vendor/_tokenizer.py", "x = 1\n")   # gerçek cihazda yanlış pozitifti
        yaz(self.p + "/venv/lib/python3/site-packages/secrets_yardim.py", "x = 1\n")
        yaz(self.p + "/ara-ses/abc.mp3", "ID3")
        yaz(self.ev + "/maestro-slack/slack.py", "kanal = 1\n")
        yaz(self.ev + "/maestro/hafiza/altyapi.md", "20 saniye\n")
        yaz(self.ev + "/maestro/.claude/settings.json", '{"permissions": {}}\n')
        so.EV_DIZINI = self.ev
        self.addCleanup(setattr, so, "EV_DIZINI", None)

    def gecer(self, komut, cwd=None):
        ok, neden = so.denetle(komut, cwd=cwd)
        self.assertTrue(ok, "geçmeliydi: %s (neden: %s)" % (komut, neden))

    def koruma(self, komut, cwd=None, icerir=""):
        ok, neden = so.denetle(komut, cwd=cwd)
        self.assertFalse(ok, "korumada kalmalıydı: %s" % komut)
        if icerir:
            self.assertIn(icerir, neden)
        return neden


class GercekKomutlar(SaltOkunurTemel):
    """2026-12-03 02:22-02:23'te (SENSEI turu, otomatik onay açık) kart çıkaran gerçek komutlar: dördü de geçer."""

    def test_dort_gercek_komut(self):
        p = self.p
        self.gecer('grep -rniE "20 ?(sn|saniye)|HITAPSIZ|SENSEI_.*(PENCERE|SURE)" %s --include=*.py --include=*.env '
                   '--include=*.service -l' % p)
        self.gecer('grep -niE "hitaps|MAESTRO_[A-Z_]*(PENCERE|SURE|SN)[A-Z_]*.*20|20\\.0|= ?20\\b" %s/panel.py' % p)
        self.gecer('grep -rniE "MAESTRO_[A-Z_]*(HITAP|PENCERE|SONRA|ACIK|TUR_SN)[A-Z_]*" %s/panel.py %s/ara_soz.py' % (p, p))
        self.gecer('grep -rniE "hitapsiz|hitapsız|HITAP_SN|SENSEI_PENCERE|DINLE_SN|SOZ_SN" %s --include=*.py' % p)

    def test_ayni_gunun_alt_ajan_borulari(self):
        p = self.p
        self.gecer('grep -rnE "20(\\.0)?\\b" %s --include=*.py | grep -iE "hitap|sensei" | grep -v yedek | head -50' % p)
        self.gecer('grep -rniE "hitap" %s/panel.py %s/ses_ucu.py | grep -iE "sensei|sn|sure|süre" | head -30' % (p, p))
        self.gecer('grep -rnE "20000|20_000" %s --include=*.py --include=*.js --include=*.html 2>/dev/null | grep -vE "venv|yedek" | head' % p)
        # `; ls` zinciri ve python3 -c: korumada kalır
        self.koruma('grep -rnE "x" %s --include=*.py | head -40; ls %s' % (p, p), icerir="işleci")
        self.koruma("python3 -c \"import json;print(json.load(open('%s/masa-ayar.json')))\"" % p)


class Gecenler(SaltOkunurTemel):
    def test_okuma_komutlari(self):
        p = self.p
        for k in ("cat %s/panel.py" % p, "head -n 40 %s/panel.py" % p, "head -40 %s/panel.py" % p, "tail -n 20 %s/panel.py" % p,
                  "tail -5 %s/static/konsol.js" % p, "wc -l %s/panel.py %s/ses_ucu.py" % (p, p), "ls -la %s" % p,
                  "ls %s/static" % p, "stat %s/panel.py" % p, "file %s/panel.py" % p,
                  "find %s -maxdepth 2 -name '*.py' -type f" % p, "find %s -newer %s/panel.py -print" % (p, p),
                  "find %s \\( -name '*.js' -o -name '*.py' \\) -size +1k" % p,
                  "sed -n '1,20p' %s/panel.py" % p, "sed -n -e '/HITAP/p' %s/panel.py" % p, "sed -nE '5p;10,12p' %s/panel.py" % p,
                  "sort %s/okunus.json | uniq -c" % p, "cut -d= -f1 %s/panel.py | sort -u" % p,
                  "cat %s/panel.py.yedek-el-20261201" % p, "cat %s/durum.json" % p,
                  "grep -n HITAP %s/maestro-slack/slack.py %s/maestro/hafiza/altyapi.md" % (self.ev, self.ev),
                  "cat %s/maestro/.claude/settings.json" % self.ev,
                  "rg -n HITAP %s -g '*.py'" % p, "rg -n HITAP %s -t py" % p, "rg --files %s" % p,
                  "egrep -c 'a|b' %s/panel.py" % p, "grep -e HITAP -e SENSEI %s/panel.py" % p):
            self.gecer(k)

    def test_tirnak_icinde_isleçler_yanlis_pozitif_degil(self):
        p = self.p
        self.gecer('grep -n "a; rm -rf / && b || c > d < e" %s/panel.py' % p)
        self.gecer("grep -nE 'x$|^y|$(z)|`w`' %s/panel.py" % p)
        self.gecer('grep -n "fiyat \\$5" %s/panel.py' % p)
        self.gecer("grep -n 'çift alkış|şöyle|ığüşöç' %s/panel.py" % p)       # Türkçe karakterli desen

    def test_goreli_yol_calisma_dizini_bilinince(self):
        self.gecer("grep -n HITAP panel.py", cwd=self.p)
        self.gecer("grep -rn HITAP . --include=*.py", cwd=self.p)
        self.koruma("grep -n HITAP panel.py", icerir="çalışma dizini")
        self.koruma("grep -rn HITAP --include=*.py")                     # dosya yok: "." ve dizin bilinmiyor

    def test_kaynak_kodda_ad_kurali_yok(self):
        """2026-12-03 02:49, gerçek cihaz: venv'deki _tokenizer.py `grep -rn X ~/maestro-panel --include=*.py`'yi korumada
        bırakmıştı (adında "token")."""
        self.gecer("grep -rn HITAP_DURDURMA_SOZLERI %s --include=*.py" % self.p)
        self.gecer("cat %s/venv/lib/python3/site-packages/pip/_vendor/_tokenizer.py" % self.p)

    def test_ev_isareti(self):
        self.gecer("grep -n HITAP ~/maestro-panel/panel.py")
        self.gecer("grep -rn HITAP ~/maestro-panel --include=*.py")


class Korumada(SaltOkunurTemel):
    def test_zincir_ve_yonlendirme(self):
        p = self.p
        for k, beklenen in (("grep x %s/panel.py ; rm -rf /tmp/a" % p, "işleci"),
                            ("grep x %s/panel.py && rm a" % p, "işleci"),
                            ("grep x %s/panel.py || true" % p, "||"),
                            ("grep x %s/panel.py & sleep 1" % p, "işleci"),
                            ("cat %s/panel.py > /tmp/kopya" % p, "işleci"),
                            ("cat %s/panel.py >> /tmp/kopya" % p, "işleci"),
                            ("grep x < %s/panel.py" % p, "işleci"),
                            ("diff <(cat %s/panel.py) /dev/null" % p, "işleci"),
                            ("grep x $(echo %s/panel.py)" % p, "işleci"),
                            ("grep x `echo %s/panel.py`" % p, "işleci"),
                            ('grep x "$HOME/maestro-panel/panel.py"', "değişken"),
                            ("grep x %s/panel.py\nrm -rf /" % p, "işleci"),
                            ("grep x %s/panel.py 2>/tmp/hata" % p, "işleci"),
                            ("grep x %s/panel.py #yorum" % p, "yorum"),
                            ("cat %s/{panel,ses_ucu}.py" % p, "işleci"),
                            ("FOO=1 grep x %s/panel.py" % p, "ortam"),
                            ("grep x %s/panel.py \\\n" % p, "")):
            self.koruma(k, icerir=beklenen)

    def test_yasak_komutlar_ve_boru_sonlari(self):
        p = self.p
        for k in ("awk '{print}' %s/panel.py" % p, "python3 -c 'print(1)'", "sh -c 'cat %s/panel.py'" % p,
                  "grep x %s/panel.py | sh" % p, "grep x %s/panel.py | tee /tmp/a" % p, "grep x %s/panel.py | xargs rm" % p,
                  "cat %s/panel.py | dd of=/tmp/a" % p, "sudo cat %s/panel.py" % p, "env cat %s/panel.py" % p,
                  "/usr/bin/grep x %s/panel.py" % p, "cp %s/panel.py /tmp/" % p, "grep x %s/panel.py | sort -o /tmp/a" % p,
                  "sort --compress-program=sh %s/panel.py" % p, "uniq %s/panel.py /tmp/cikti" % p, "wc --files0-from=%s/panel.py" % p):
            self.koruma(k)

    def test_sed_yalniz_p(self):
        p = self.p
        for k in ("sed -i 's/a/b/' %s/panel.py" % p, "sed -n 's/a/b/w /tmp/x' %s/panel.py" % p, "sed -n '1w /tmp/x' %s/panel.py" % p,
                  "sed -n '1e rm -rf /' %s/panel.py" % p, "sed 's/a/b/' %s/panel.py" % p, "sed -n -f /tmp/betik %s/panel.py" % p,
                  "sed -n '1p;w /tmp/x' %s/panel.py" % p, "sed -n '1r /etc/passwd' %s/panel.py" % p):
            self.koruma(k)

    def test_find_tail(self):
        p = self.p
        for k in ("find %s -name '*.pyc' -delete" % p, "find %s -exec cat {} \\;" % p, "find %s -fprint /tmp/a" % p,
                  "find %s -ok rm {} \\;" % p, "find -L %s -name x" % p, "find %s -execdir ls \\;" % p,
                  "tail -f %s/panel.py" % p, "tail -F %s/panel.py" % p, "tail --follow %s/panel.py" % p, "tail -fn 5 %s/panel.py" % p):
            self.koruma(k)

    def test_gizli_dosyalar(self):
        p = self.p
        for k in ("cat %s/.yerel-anahtar" % p, "head %s/vapid.pem" % p, "grep x %s/masa-ayar.json" % p,
                  "cat %s/push-aboneler.json" % p, "head /etc/maestro/ops.env", "grep KEY %s/maestro/ops.env" % self.ev,
                  "cat %s/.local/share/maestro-merkez/yerel-anahtar" % self.ev, "stat %s/.yerel-anahtar" % p,
                  "ls -la %s/vapid.pem" % p, "cat %s/.ssh/id_ed25519" % self.ev, "grep -f %s/.yerel-anahtar %s/panel.py" % (p, p),
                  "cat %s/*" % p, "find /etc/maestro -name '*'", "cat %s/secret-token.txt" % p, "cat %s/api-token.json" % p):
            self.koruma(k)

    def test_ozyinelemeli_arama_gizli_dosyayi_tarar(self):
        """`grep -r . ~/maestro-panel`: .yerel-anahtar da taranır → koruma; --include yalnız izinli uzantı verirse geçer."""
        p = self.p
        self.koruma("grep -r . ~/maestro-panel", icerir="gizli dosya")
        self.koruma("grep -rn KEY %s" % p)
        self.koruma("grep -rn KEY %s --include=*" % p)
        self.koruma("grep -rn KEY %s --include=*.pem" % p, icerir="gizli")         # venv'deki .pem ve vapid.pem
        self.koruma("grep -rn KEY %s --include=*.py --include=.yerel-anahtar" % p)
        self.koruma("grep -rn KEY %s --include=*.mp3" % p, icerir="uzantı")
        self.koruma("grep -rn KEY %s --exclude=.yerel-anahtar" % p)                 # hariç tutma yok sayılır
        self.koruma("grep -R KEY %s --include=*.json" % p)
        self.koruma("rg KEY %s" % p, icerir="gizli")                                # vapid.pem gizli değil ama .pem
        self.koruma("rg --hidden KEY %s -g '*.py' -g '.yerel-anahtar'" % p)
        self.koruma("rg -uu KEY %s -g '*anahtar*'" % p)
        self.koruma("rg --pre cat KEY %s" % p)
        self.koruma("rg -L KEY %s -g '*.py'" % p)
        self.gecer("grep -rn KEY %s --include=*.py --include=*.js --include=*.md" % p)
        self.gecer("rg KEY %s -g '*.py'" % p)

    @unittest.skipIf(WINDOWS, "dosya kipi ve sembolik bağ Linux'ta sınanır")
    def test_sembolik_bag_ve_dosya_kipi(self):
        p = self.p
        os.symlink(p + "/.yerel-anahtar", p + "/zararsiz.py")
        self.koruma("cat %s/zararsiz.py" % p, icerir="gizli")
        self.koruma("grep -R KEY %s --include=*.py" % p, icerir="gizli")            # -R bağı izler
        self.gecer("grep -r KEY %s --include=*.py" % p)                              # -r izlemez
        os.symlink(p + "/.yerel-anahtar", self.ev + "/maestro/link")
        self.koruma("cat %s/maestro/link" % self.ev)
        yaz(p + "/ozel.py", "gizli\n", 0o600)                                        # başkasının okuyamadığı kod dosyası
        self.koruma("cat %s/ozel.py" % p, icerir="gizli")

    def test_bozuk_ve_belirsiz(self):
        for k in ("", "   ", "grep 'kapanmayan", 'grep "kapanmayan', "grep -Q x /a", "grep --bilinmeyen x /a", "| grep x",
                  "grep x /a |", "grep x /a | | head", "cat ~root/x"):
            self.koruma(k)


class AracDenetimi(SaltOkunurTemel):
    def test_read_grep_glob(self):
        p = self.p
        self.assertTrue(so.arac_denetle("Read", {"file_path": p + "/panel.py"})[0])
        self.assertFalse(so.arac_denetle("Read", {"file_path": p + "/.yerel-anahtar"})[0])
        self.assertFalse(so.arac_denetle("Read", {"file_path": p + "/static/marka/logo.png"})[0])
        self.assertTrue(so.arac_denetle("Grep", {"path": p, "glob": "*.py", "pattern": "x"})[0])
        self.assertTrue(so.arac_denetle("Grep", {"path": p, "type": "py", "pattern": "x"})[0])
        self.assertFalse(so.arac_denetle("Grep", {"path": p, "pattern": "x"})[0], "vapid.pem ve ara-ses taranır")
        self.assertTrue(so.arac_denetle("Glob", {"path": p, "pattern": "**/*"})[0], "yalnız adlar")
        self.assertFalse(so.arac_denetle("Glob", {"path": "/etc/maestro", "pattern": "*"})[0])
        self.assertFalse(so.arac_denetle("Write", {"file_path": p + "/panel.py"})[0])


if __name__ == "__main__":
    unittest.main()
