# -*- coding: utf-8 -*-
"""Birimler ve komutlar sahte kökte, kasasız kurulumda (Infisical yok; sırlar /etc/maestro/gizli.env'de).

- Her kullanıcı biriminin ExecCondition ve ExecStart satırı gerçek zincirle çalışır: ayar.py, maestro-secret, maestro-kimlikli'nin
  depodaki hâli (yalnız mutlak yollar sınama köküne çevrilir); zincirin sonundaki program ortamını dökün bir sahtedir.
  Kümeler açıkken hepsi açılır ve sırlar yalnız isteyen birime gider; kümeler kapalıyken birim atlanır ya da sırsız açılır, hiçbiri
  hata saymaz; küme açık ama sır eksikse çıkış 78'dir ve Restart=always bunu yinelemez.
- Terminal: ttyd köken denetimi (-O) açık; ayar boşken düz kabuk, komut yalnız MAESTRO_TERMINAL_KOMUT'tan.
- Ayarsız komutlar: maestro-s3, -parti, -paylas, -logo, -gorsel, -yedek, -oturum-denetim gömülü adrese ya da kovaya düşmez.

Çalıştırma:  python -m unittest test_birim_kok -v   (sunucu/pi/lib içinde; metin sınamaları dışında POSIX ister)
"""
import datetime
import glob
import importlib.util
import json
import os
import shlex
import shutil
import stat
import subprocess
import sys
import unittest

import test_birim_ortami as tb
import test_kimlikli_ortam as tk

PI, BIN, SH = tk.PI, tk.BIN, tk.SH
BIRIMLER = os.path.join(PI, "systemd")
NODE = shutil.which("node")
ACIK = {"MAESTRO_KULLANICI": "kullanici", "MAESTRO_KUMELER": "ortak,engine,slack,posta,s3,zabbix", "ORTAK_URL": "https://ortak.ornek.com/memory",
        "MAESTRO_ENGINE_ADRES": "https://engine.ornek.com", "MAESTRO_S3_ENDPOINT": "https://depo.ornek.com", "MAESTRO_S3_BUCKET": "ornek-kova",
        "MAESTRO_ZABBIX_SSH": "ornek/zabbix", "SLACK_YETKILI": "U0ORNEK0001", "SLACK_SAHIP": "U0ORNEK0001", "SLACK_SAHIP_DM": "D0ORNEK0001"}
YEREL = {"SLACK_BOT_TOKEN": "bot-11", "SLACK_APP_TOKEN": "app-12", "AWS_ACCESS_KEY_ID": "aws-13", "AWS_SECRET_ACCESS_KEY": "aws-14",
         "ZBX_TOKEN": "zbx-15", "ORTAK_TOKEN": "ortak-16", "CLAUDE_CODE_OAUTH_TOKEN": "sk-ant-" + "oat-deneme", "GORUNMESIN": "baska-17"}
GERCEK = ("maestro-secret", "maestro-hafiza", "maestro-claude-anahtar", "maestro-s3")        # sahtesi değil kendisi çalışır


def birim(yol):
    """Birim ve drop-in'leri → {anahtar: [değer, …]}"""
    d = {}
    for y in [yol] + sorted(glob.glob(glob.escape(yol) + ".d/*.conf")):
        for k, v in tb.satirlar(tk.oku(y)):
            d.setdefault(k, []).append(v)
    return d


def kullanici_birimleri():
    return {os.path.basename(y): birim(y) for y in sorted(glob.glob(os.path.join(BIRIMLER, "kullanici", "*.service")))}


class BirimMetni(unittest.TestCase):
    def test_kapali_kume_bekciyi_uyandirmaz(self):
        """Küme isteyen birim: sürekli servis 78'de yeniden başlamaz; zamanlayıcı işi ExecCondition ile atlanır ya da 78'i başarı sayar."""
        for ad, b in kullanici_birimleri().items():
            with self.subTest(ad):
                if "calistir" in b["ExecStart"][-1]:
                    self.assertEqual((b["Restart"], b["RestartPreventExitStatus"]), (["always"], ["78"]))
        for ad, kume in (("maestro-slack", "slack"), ("maestro-alarm-duyur", "zabbix"), ("maestro-posta-nobet", "posta")):
            self.assertEqual(kullanici_birimleri()[ad + ".service"]["ExecCondition"], ["/usr/bin/python3 -I /usr/local/lib/maestro/ayar.py kume " + kume])

    def test_terminal_koken_denetimi_ve_sabit_adres(self):
        """-O kalkarsa tarayıcıda açık herhangi bir site terminalin WebSocket'ine yazabilir."""
        p = shlex.split(kullanici_birimleri()["maestro-terminal.service"]["ExecStart"][-1])
        self.assertIn("-O", p[:p.index("/usr/local/bin/maestro-terminal")])
        self.assertEqual([p[i + 1] for i, x in enumerate(p) if x == "-i"], ["127.0.0.1"])
        self.assertEqual(p[-1], "/usr/local/bin/maestro-terminal", "komut argümanla verilmez")

    def test_birimlerde_sabit_ev_ve_kasa_yolu_yok(self):
        for y in filter(os.path.isfile, glob.glob(os.path.join(BIRIMLER, "**", "*.*"), recursive=True)):
            with self.subTest(os.path.relpath(y, BIRIMLER)):
                self.assertNotRegex(tk.oku(y), r"/home/|maestro-secret|--env ")

    def test_yedek_birimi_depo_kimligi_yoksa_atlanir(self):
        self.assertEqual(birim(os.path.join(BIRIMLER, "sistem", "maestro-yedek.service"))["ConditionPathExists"], ["/etc/maestro/restic.env"])


@unittest.skipUnless(tk.POSIX_KABUK, "gerçek kabuk POSIX içindir (Pi, WSL)")
class Kok(tk.KabukKoku):
    """KabukKoku'nun sahte root'u + depodaki ayar.py ve sarmalayıcıların yolları çevrilmiş kopyaları. Kasa hiç kurulu değil."""

    def setUp(self):
        super().setUp()
        os.remove(self.kimlik)
        shutil.rmtree(os.path.join(self.ev, ".claude"))
        self.lib, self.bin = os.path.join(self.kok, "lib"), os.path.join(self.kok, "bin")
        for d in (self.lib, self.bin, os.path.join(self.ev, ".local", "bin"), os.path.join(self.ev, "maestro")):
            os.makedirs(d)
        self.sudo = os.path.join(self.kok, "sudo")
        self.yaz(self.sudo, "#!/bin/sh\n[ \"$1\" = -n ] || exit 96\nshift\nexec /usr/bin/env -i PATH='%s:/usr/bin:/bin' HOME=/root SUDO_USER=kullanici %s \"$@\"\n"
                 % (self.yol, SH))
        self.yaz(self.kopya, self.cevir(tk.oku(self.kopya)))
        self.yaz(os.path.join(self.lib, "ayar.py"), self.cevir(tk.oku(os.path.join(tk.BURA, "ayar.py"))), 0o644)
        shutil.copy(os.path.join(tk.BURA, "ayar-sema.json"), self.lib)
        for ad in GERCEK:
            self.kur(ad)
        shutil.copy(os.path.join(self.bin, "maestro-claude-anahtar"), os.path.join(self.ev, ".local", "bin"))
        self.cocuk_metni = tk.COCUK % {"py": sys.executable, "dokum": self.cocuk_dokum}
        self.yaz(os.path.join(self.lib, "hafiza.py"), self.cocuk_metni)
        self.ayarla(**ACIK)
        self.sir_yaz(**YEREL)

    def cevir(self, metin):
        for a, b in (("/usr/local/sbin/maestro-kimlikli", self.kopya), ("/usr/local/lib/maestro", self.lib), ("/usr/local/bin/", self.bin + "/"),
                     ("/usr/bin/sudo", self.sudo), ("/etc/maestro/", self.kok + "/"), ("/usr/bin/getent", os.path.join(self.mutlak, "getent"))):
            metin = metin.replace(a, b)
        return metin

    def kur(self, ad):
        """Depodaki komutun yolları çevrilmiş kopyası"""
        yol = os.path.join(self.bin, ad)
        self.yaz(yol, self.cevir(tk.oku(os.path.join(BIN, ad))))
        return yol

    def ayarla(self, **degisen):
        o = {k: v for k, v in degisen.items() if v is not None} if degisen else {}
        self.yaz(self.ops, "".join("%s=%s\n" % kv for kv in o.items()), 0o644)

    def sir_yaz(self, **sir):
        self.yaz(self.sirlar, "".join("%s=%s\n" % kv for kv in sir.items()), 0o600)

    def calistir(self, argv, girdi="", **ek):
        for f in (self.cocuk_dokum,):
            if os.path.exists(f):
                os.remove(f)
        return subprocess.run(argv, capture_output=True, text=True, input=girdi, cwd=self.calisma, timeout=60,
                              env=dict({"PATH": "/usr/bin:/bin", "HOME": self.ev, "USER": "kullanici", "LC_ALL": "C.UTF-8"}, **ek))

    def acildi(self):
        return self.cocuk_oku() if os.path.exists(self.cocuk_dokum) else None


class Birimler(Kok):
    def argv(self, satir):
        """systemd satırı → çevrilmiş argv; depoda gerçeği kullanılmayan her program sahtedir."""
        p = [x.replace("%h", self.ev) for x in shlex.split(self.cevir(satir.replace("%h", "@EV@")).replace("@EV@", "%h"))]
        programlar = [i for i, x in enumerate(p) if i == 0 or p[i - 1] == "--" or os.path.basename(p[0]) == "python3" and i == 1 and x.startswith("/")]
        for i in programlar:
            if not os.path.exists(p[i]) or p[i] == "/usr/bin/tmux":
                if p[i].startswith("/usr/"):
                    p[i] = os.path.join(self.bin, os.path.basename(p[i]))
                os.makedirs(os.path.dirname(p[i]), exist_ok=True)
                self.yaz(p[i], self.cocuk_metni)
        return p

    def ac(self, b):
        """systemd'nin yaptığı: ExecCondition 1..254 ise atla; sonra ExecStart. → ("atlandi" | çıkış kodu, hata metni)"""
        for s in b.get("ExecCondition", ()):
            r = self.calistir(self.argv(s))
            if r.returncode:
                self.assertEqual(r.returncode, 78, r.stderr)
                return "atlandi", r.stderr
        r = self.calistir(self.argv(b["ExecStart"][-1]))
        return r.returncode, r.stderr

    def sirlari(self, ortam):
        return {k for k, v in ortam.items() if v in YEREL.values()}

    def test_kumeler_acikken_hepsi_acilir_sirlar_yalniz_isteyene(self):
        beklenen = {"maestro-slack.service": {"SLACK_BOT_TOKEN", "SLACK_APP_TOKEN"}, "maestro-merkez.service": {"AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY"},
                    "maestro-hafiza-bakim.service": {"AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY"}}
        birimler = kullanici_birimleri()
        self.assertGreater(len(birimler), 14)
        for ad, b in birimler.items():
            with self.subTest(ad):
                kod, hata = self.ac(b)
                if ad == "maestro-claude-anahtar.service":
                    self.assertEqual(kod, 0, hata)
                    y = os.path.join(self.ev, ".config", "maestro", "claude.env")
                    self.assertEqual(tk.oku(y), "CLAUDE_CODE_OAUTH_TOKEN=%s\n" % YEREL["CLAUDE_CODE_OAUTH_TOKEN"])
                    self.assertEqual(stat.S_IMODE(os.stat(y).st_mode), 0o600)
                    continue
                self.assertEqual(kod, 5, "%s açılmadı: %s" % (ad, hata))
                self.assertEqual(self.sirlari(self.acildi()["ortam"]), beklenen.get(ad, set()))
        self.assertFalse(os.path.exists(self.dokum), "kasa yardımcısı çalışmaz")

    def test_kumeler_ve_sirlar_yokken_hicbiri_hata_vermez(self):
        os.remove(self.sirlar)
        for ayarlar in ({"MAESTRO_KULLANICI": "kullanici"}, {}):
            self.ayarla(**ayarlar)
            for ad, b in kullanici_birimleri().items():
                with self.subTest(ad, ayarlar=ayarlar):
                    kod, hata = self.ac(b)
                    if ad in ("maestro-slack.service", "maestro-alarm-duyur.service", "maestro-posta-nobet.service"):
                        self.assertEqual((kod, hata.count("\n"), self.acildi()), ("atlandi", 1, None), hata)
                    elif ad == "maestro-claude-anahtar.service":
                        self.assertEqual((kod, b["SuccessExitStatus"]), (78, ["78"]), hata)
                    else:
                        self.assertEqual(kod, 5, hata)
                        self.assertFalse([k for k in self.acildi()["ortam"] if k.startswith(("AWS_", "SLACK_", "INFISICAL"))])

    def test_kume_acik_sir_eksikse_78_ve_yinelenmez(self):
        self.sir_yaz(GORUNMESIN="baska-17")
        for ad in ("maestro-slack.service", "maestro-merkez.service"):
            with self.subTest(ad):
                b = kullanici_birimleri()[ad]
                kod, hata = self.ac(b)
                self.assertEqual((str(kod), self.acildi()), (b["RestartPreventExitStatus"][0], None), hata)
                self.assertRegex(hata, r"(SLACK_BOT_TOKEN|AWS_ACCESS_KEY_ID) yok")
                self.assertNotIn("baska-17", hata)

    def test_kopma_kancasi_ops_env_den(self):
        """Kanca birimin Environment satırından değil ops.env'den gelir (maestro-kimlikli ortamı boşaltır)."""
        kanca = "/usr/bin/python3 /usr/local/lib/maestro/ajan-kopma.py"
        self.ayarla(**dict(ACIK, MAESTRO_KOPMA_KANCASI=kanca))
        self.assertEqual(self.ac(kullanici_birimleri()["maestro-merkez.service"])[0], 5)
        self.assertEqual(self.acildi()["ortam"]["MAESTRO_KOPMA_KANCASI"], kanca)


class Terminal(Kok):
    def setUp(self):
        super().setUp()
        self.yaz(os.path.join(self.bin, "tmux"), self.cocuk_metni)
        self.betik = self.kur("maestro-terminal")

    def tmux(self):
        r = self.calistir([self.betik], PATH=self.bin + ":/usr/bin:/bin")
        self.assertEqual(r.returncode, 5, r.stderr)
        return self.acildi()

    def test_varsayilan_duz_kabuk_komut_yalniz_ayardan(self):
        for ayarlar in ({}, {"MAESTRO_TERMINAL_KOMUT": ""}):
            self.ayarla(**ayarlar)
            c = self.tmux()
            self.assertEqual((c["argv"], c["cwd"]), (["new-session", "-A", "-s", "terminal", "exec bash -l"], os.path.join(self.ev, "maestro")))
        os.remove(self.ops)
        self.assertEqual(self.tmux()["argv"][-1], "exec bash -l", "ops.env okunamazsa da kabuk açılır")
        self.ayarla(MAESTRO_TERMINAL_KOMUT="claude --continue")
        self.assertEqual(self.tmux()["argv"], ["new-session", "-A", "-s", "terminal", "claude --continue; exec bash -l"])

    def test_konsol_kopyasi_komutu_degistiremez(self):
        """Terminal komutu yalnız cihazda değişir: konsoldan gelen değer yok sayılır."""
        y = os.path.join(self.ev, ".config", "maestro")
        os.makedirs(y)
        self.yaz(os.path.join(y, "ayar.json"), json.dumps({"bicim": 1, "surum": 1, "ayarlar": {"MAESTRO_TERMINAL_KOMUT": "kotu"}}), 0o600)
        self.assertEqual(self.tmux()["argv"][-1], "exec bash -l")


class AyarsizKomutlar(Kok):
    def s3(self, *argv, **ek):
        return self.calistir([sys.executable, "-I", os.path.join(self.bin, "maestro-s3"), *argv], **ek)

    def test_s3_varsayilan_ve_profil(self):
        self.yaz(os.path.join(self.bin, "aws"), self.cocuk_metni)
        self.yaz(os.path.join(self.ev, ".local", "bin", "aws"), "#!/bin/sh\nexit 99\n")      # ev dizinindeki kopya çalışmaz
        self.yaz(os.path.join(self.lib, "s3-profiller.json"), json.dumps({"profiller": {
            "arsiv": {"erisim": "yerel:ORTAK_TOKEN", "gizli": "yerel:ZBX_TOKEN", "uc": "arsiv.ornek.com", "bolge": "orta-1", "not": "eski dosyalar"},
            "uzak": {"erisim": "yerel:ORTAK_TOKEN", "gizli": "yerel:ZBX_TOKEN", "uc_basvuru": "yerel:GORUNMESIN", "bolge_basvuru": "yerel:SLACK_BOT_TOKEN"}}}))
        for profil, uc, bolge, anahtar in (("varsayilan", "https://depo.ornek.com", "us-east-1", "aws-13"), ("arsiv", "https://arsiv.ornek.com", "orta-1", "ortak-16"),
                                           ("uzak", "https://baska-17", "bot-11", "ortak-16")):
            with self.subTest(profil):
                r = self.s3(profil, "s3", "ls", "s3://kova/a b")
                self.assertEqual(r.returncode, 5, r.stderr)
                c = self.acildi()
                self.assertEqual(c["argv"], ["--endpoint-url", uc, "s3", "ls", "s3://kova/a b"])
                self.assertEqual((c["ortam"]["AWS_DEFAULT_REGION"], c["ortam"]["AWS_ACCESS_KEY_ID"]), (bolge, anahtar))
                self.assertEqual([c["ortam"].get(a) for a in ("HOME", "AWS_CONFIG_FILE", "AWS_SHARED_CREDENTIALS_FILE", "PYTHONNOUSERSITE")],
                                 ["/nonexistent", "/dev/null", "/dev/null", "1"], "ev dizinindeki aws ayarı, takma adı ve Python paketi okunmaz")
        r = self.s3("liste")
        self.assertEqual((r.returncode, r.stdout.split("\n")[0]), (0, "profiller: arsiv (eski dosyalar) | uzak (s3-profiller.json) | varsayilan (bu cihazın deposu: ornek-kova)"))
        for argv in (["yok", "s3", "ls"], ["arsiv"]):
            self.assertEqual((self.s3(*argv).returncode, self.acildi()), (1, None), argv)

    @unittest.skipIf(os.path.exists("/usr/bin/aws"), "bu makinede /usr/bin/aws var")
    def test_s3_aws_yoksa_127(self):
        self.yaz(os.path.join(self.ev, ".local", "bin", "aws"), "#!/bin/sh\nexit 99\n")
        r = self.s3("varsayilan", "s3", "ls")
        self.assertEqual((r.returncode, r.stderr.strip().split("\n")[-1], self.acildi()), (127, "aws yok: sudo apt install awscli", None))

    def test_s3_kapaliyken_78(self):
        self.ayarla(MAESTRO_KULLANICI="kullanici")
        r = self.s3("varsayilan", "s3", "ls")
        self.assertEqual((r.returncode, r.stderr.count("\n")), (78, 1), r.stderr)
        r = self.s3("liste")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("profiller: yok (", r.stdout)

    def test_parti_esitle(self):
        betik, dizin = self.kur("maestro-parti"), os.path.join(self.ev, "maestro", "muzik", "parti")
        os.makedirs(dizin)
        self.yaz(os.path.join(dizin, "bir.mp3"), "x", 0o644)
        self.yaz(os.path.join(self.bin, "maestro-s3"), "#!/bin/sh\nprintf '%%s\\n' \"$@\" > '%s'\n" % self.dokum)
        r = self.calistir([sys.executable, betik, "esitle"])
        self.assertEqual((r.returncode, tk.oku(self.dokum).split("\n")[:4]), (0, ["varsayilan", "s3", "sync", "s3://ornek-kova/muzik/parti/"]), r.stderr)
        os.remove(self.dokum)
        self.ayarla(MAESTRO_KULLANICI="kullanici")
        r = self.calistir([sys.executable, betik, "esitle"])
        self.assertEqual((r.returncode, json.loads(r.stdout)["parcalar"], os.path.exists(self.dokum)), (78, ["bir.mp3"], False))

    def test_paylas_adresi_ayardan(self):
        betik, gelen = self.kur("maestro-paylas"), os.path.join(self.ev, "maestro", "gelen")
        os.makedirs(gelen)
        self.yaz(os.path.join(gelen, "a.png"), "x", 0o644)
        r = self.calistir([sys.executable, betik, "gelen/a.png"])
        self.assertEqual((r.returncode, r.stdout), (78, ""), r.stderr)
        self.assertEqual(os.listdir(os.path.join(self.ev, "maestro-panel", "static", "paylas")), [], "adres yokken dosya da konmaz")
        self.ayarla(MAESTRO_KONSOL_ADRES="maestro.ornek.com, yedek.ornek.com")
        r = self.calistir([sys.executable, betik, "gelen/a.png"])
        self.assertRegex(r.stdout, r"^https://maestro\.ornek\.com/paylas/[0-9a-f]{32}\.png\n$")

    @unittest.skipUnless(importlib.util.find_spec("PIL"), "Pillow yok")
    def test_logo_ayarsizsa_78_ayarliyken_marka_dosyasi(self):
        from PIL import Image
        betik, gelen, marka = self.kur("maestro-logo"), os.path.join(self.ev, "maestro", "gelen"), os.path.join(self.kok, "marka")
        os.makedirs(gelen)
        os.makedirs(marka)
        Image.new("RGB", (400, 300), "white").save(os.path.join(gelen, "a.png"))
        r = self.calistir([sys.executable, betik, "gelen/a.png"])
        self.assertEqual((r.returncode, sorted(os.listdir(gelen))), (78, ["a.png"]), r.stderr)
        for ad, renk in (("koyu.png", "white"), ("acik.png", "red")):
            Image.new("RGBA", (100, 40), renk).save(os.path.join(marka, ad))
        self.ayarla(MAESTRO_MARKA_DIZINI=marka)
        self.yaz(os.path.join(self.lib, "marka.json"), json.dumps({"logo": {"yatay": {"koyu": "koyu.png", "acik": "acik.png"}}, "kisa": {}}), 0o644)
        r = self.calistir([sys.executable, betik, "gelen/a.png"])
        self.assertEqual(r.returncode, 0, r.stderr)
        g = Image.open(os.path.join(gelen, "a-logolu.png")).convert("RGB")
        self.assertIn((255, 0, 0), [r for _, r in g.getcolors(1 << 20)], "açık zeminde 'acik' dosyası")

    def test_yedek_kullanici_ve_dosyalar(self):
        betik = self.kur("maestro-yedek")
        self.yaz(os.path.join(self.bin, "restic"), "#!/bin/sh\necho \"$RESTIC_REPOSITORY\" \"$@\" >> '%s'\n" % self.dokum)
        self.yaz(os.path.join(self.kok, "restic.env"), "RESTIC_REPOSITORY=s3:https://depo.ornek.com/ornek-kova/yedek\n", 0o600)
        yol = self.bin + ":/usr/bin:/bin"
        gorev = os.path.join(self.ev, "maestro-panel", "gorevler")
        for klasor_var in (False, True):
            if klasor_var:
                os.makedirs(gorev)
                os.remove(self.dokum)
            r = self.calistir([SH, betik], PATH=yol)
            self.assertEqual(r.returncode, 0, r.stderr)
            satir = next(s for s in tk.oku(self.dokum).split("\n") if " backup " in s)
            self.assertTrue(satir.startswith("s3:https://depo.ornek.com/ornek-kova/yedek backup --tag maestro "), satir)
            self.assertIn(" %s/maestro " % self.ev, satir)
            self.assertTrue(satir.endswith((" " + gorev if klasor_var else "") + " " + self.ops), "olmayan yol verilmez: " + satir)
            self.assertNotIn("gizli.env", satir)
            self.assertIn(" forget --tag maestro ", tk.oku(self.dokum), "görev klasörü yokken de forget çalışır")
        os.remove(self.dokum)
        for ayarlar, ek, kod in (({}, {}, 78), ({}, {"SUDO_USER": "root"}, 78), ({"MAESTRO_KULLANICI": "yok"}, {}, 1)):
            self.ayarla(**ayarlar)
            r = self.calistir([SH, betik], PATH=yol, **ek)
            self.assertEqual((r.returncode, os.path.exists(self.dokum)), (kod, False), r.stderr)

    @unittest.skipUnless(NODE, "node gerekli")
    def test_oturum_denetim_slack_kapaliyken_yalniz_gunluk(self):
        betik, ayar = self.kur("maestro-oturum-denetim"), os.path.join(self.ev, ".config", "maestro")
        os.makedirs(ayar)
        bitis = (datetime.date.today() + datetime.timedelta(days=20)).isoformat()
        self.yaz(os.path.join(ayar, "claude.env"), "MAESTRO_ANAHTAR_BITIS=%s\n" % bitis, 0o600)
        for ayarlar, neden in (({}, "MAESTRO_SLACK_KANAL_ALARM"), ({"MAESTRO_SLACK_KANAL_ALARM": "C0ORNEK0001"}, "Slack bagli degil")):
            with self.subTest(neden):
                self.ayarla(**ayarlar)
                r = self.calistir([NODE, betik])
                self.assertIn(neden, r.stdout + r.stderr)
                self.assertFalse(os.path.exists(os.path.join(self.ev, ".local", "state", "maestro-oturum.json")), "gönderilmeyen mesaj gönderilmiş sayılmaz")
                self.assertEqual(r.returncode, 0, r.stderr)


if __name__ == "__main__":
    unittest.main()
