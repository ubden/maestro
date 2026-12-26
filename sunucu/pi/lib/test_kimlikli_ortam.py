# -*- coding: utf-8 -*-
"""Sertleştirme (2026-12-14): maestro-kimlikli genel yolunun ortamı, kimlik yardımcılarına mutlak yol, korunan klasörlere yazma.

- Genel yol (api, secret, hafiza, zabbix): root kabuğu çağıranın ortamını TAŞIMAZ. sudo env_reset'e karşın vekil değişkenlerini
  bırakır (Raspberry Pi OS sudoers env_keep); vekil belirteçli isteği başka adrese götürmesin. Root aşamasındaki ikililer mutlak
  yolla çağrılır. Sahte root ortamında (id 0; mutlak yollar sınama sahtelerine çevrilir; PATH'te aynı adlı ikinci sahteler işaret
  bırakır) çağıran vekil, yorumlayıcı ve kitaplık yönlendiren değişkenlerle ve yerel ayarlarla çalışır:
    * env -i'den sonraki root süreçlerinin (kimlik dosyasını okuyan sh, setpriv) ortamında çağırandan gelen HİÇBİR değişken yok;
    * yerel ayarlar setpriv'ten SONRA kullanıcı olarak çalışan env'in argümanıdır;
    * argümanlar, çalışma dizini, standart girdi, çıkış kodu ve sinyal aynen; zincir exec'tir (node root kabuğunun PID'iyle çalışır);
    * kimlik ve yerel sır hiçbir sürecin argümanında yok; PATH'teki sahte env / setpriv / node hiç çalışmaz.
- Kasa kimliği: yeni yardımcı (INFISICAL_KIMLIK_FD bilen) yalnız fd 3'ten alır; eskisi ortamdan alır. İkisinde de `run` ile
  çalıştırılan komutun ortamında kimlik yok; `--with-identity` verilince var.
- Kasasız kurulum: `yerel:<AD>` başvuruları gizli.env'den; kasa yardımcısı çalışmaz. ops.env okuyucusu ayar.py ile aynı sonucu verir.
- Mutlak yol ve sabit yorumlayıcı: maestro-secret'ı çağıran her sarmalayıcı /usr/local/bin/maestro-secret'ı; sudo'lu sarmalayıcılar
  /usr/bin/sudo'yu ve /usr/local/sbin/maestro-kimlikli'yi; belirteçli çocuk /usr/bin/python3 -I'yı çağırır. Yardımcı ve yorumlayıcı
  yolu hiçbir ortam değişkeninden kurulmaz (kaynak taraması; yalnız kurulu kopyada kapalı sınama kapıları). PATH'e konan aynı adlı
  sahte dosya çalışmaz (gerçek kabukta ve Python'da).
- Korunan klasörler: settings.json deny'da Edit / Write / MultiEdit / NotebookEdit için ~/.local/bin, ~/.claude/bin,
  ~/.claude/credentials, ~/.config/maestro, ~/.yedek, /usr/local, /etc/maestro; çalışma alanının meşru yazma yolları açık kalır.
Root kabuğu sınamaları yalnız POSIX'te (Pi, WSL) koşar; metin sınamaları her yerde.
Çalıştırma:  python3 -m pytest -q test_kimlikli_ortam.py   (sunucu/pi/lib içinde)
"""
import ast
import fnmatch
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import unittest

BURA = os.path.dirname(os.path.abspath(__file__))
PI = os.path.dirname(BURA)
BIN = os.path.join(PI, "bin")
KIMLIKLI = os.path.join(PI, "sbin", "maestro-kimlikli")
AYAR = os.path.join(PI, "calisma-alani", ".claude", "settings.json")
SH = shutil.which("sh")
POSIX_KABUK = bool(SH) and os.name == "posix" and os.path.isdir("/proc/self") and os.path.exists("/usr/bin/env")

SECURE_PATH = "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"   # Raspberry Pi OS sudoers secure_path
GENEL_YOL = "GENEL_YOL=" + SECURE_PATH
KIMLIK_DOSYASI = "/etc/maestro/infisical.env"
ENV, SETPRIV, NODE = "/usr/bin/env", "/usr/bin/setpriv", "/usr/bin/node"
SECRET, SUDO, KIMLIKLI_YOLU = "/usr/local/bin/maestro-secret", "/usr/bin/sudo", "/usr/local/sbin/maestro-kimlikli"
PYTHON = ["/usr/bin/python3", "-I"]
SIR_ID, SIR = "sahte-kimlik-id-7c1e", "sahte-kimlik-sir-4b9d"
KIMLIK_ADLARI = ("INFISICAL_UNIVERSAL_AUTH_CLIENT_ID", "INFISICAL_UNIVERSAL_AUTH_CLIENT_SECRET")
# Çağıranın vekili ve yorumlayıcı / kitaplık yönlendiren değişkenler: genel yolda hiçbiri root kabuğundan öteye geçmez.
VEKIL = ("http_proxy", "HTTP_PROXY", "https_proxy", "HTTPS_PROXY", "ftp_proxy", "FTP_PROXY", "all_proxy", "ALL_PROXY", "RSYNC_PROXY",
         "no_proxy", "NO_PROXY")
YONLENDIREN = ("NODE_OPTIONS", "NODE_PATH", "NODE_EXTRA_CA_CERTS", "PYTHONPATH", "PYTHONSTARTUP", "PYTHONHOME", "SSL_CERT_FILE",
               "SSL_CERT_DIR", "REQUESTS_CA_BUNDLE", "CURL_CA_BUNDLE", "LD_PRELOAD", "LD_LIBRARY_PATH", "BASH_ENV", "ENV")
# sudo'nun da geçirdiği ya da çağıranın verebileceği öteki değişkenler: geçmez (ortamdan adres / ayar okuyan yardımcılar dahil).
OTEKI = {"SUDO_USER": "kullanici", "SUDO_UID": "1000", "SUDO_GID": "1000", "SUDO_COMMAND": "/usr/local/sbin/maestro-kimlikli", "SHELL": "/bin/bash",
         "MAIL": "/var/mail/root", "DISPLAY": ":0", "XAUTHORITY": "/home/kullanici/.Xauthority", "ORTAK_URL": "http://kotu.invalid",
         "UBDEN_INFISICAL_CONFIG": "/tmp/kotu-infisical.json", "UBDEN_ARACLAR": "/tmp/kotu", "MAESTRO_X": "1", "HOME": "/root",
         "MAESTRO_KULLANICI": "kotu", "MAESTRO_KUMELER": "kotu", "INFISICAL_KIMLIK_FD": "9", "USER": "root", "LOGNAME": "root"}
# Geçen yerel ayarlar (kabuktaki ${AD+"AD=$AD"} listesi, bu sırayla): değerleri aynen, YALNIZ node'a.
IZINLI = {"TERM": "xterm-256color", "COLORTERM": "truecolor", "TZ": "Europe/Istanbul", "LANG": "tr_TR.UTF-8", "LANGUAGE": "tr:en",
          "LC_ALL": "C.UTF-8", "LC_CTYPE": "C.UTF-8", "LC_COLLATE": "C", "LC_MESSAGES": "C", "LC_MONETARY": "tr_TR.UTF-8",
          "LC_NUMERIC": "C", "LC_TIME": "tr_TR.UTF-8"}
ZOR = ["a b", "$(id)", "`id`", "", "--env", "X=y", "satır\nsonu", "'tek' \"çift\"", "*", "~", "-", "ğüşıöç"]
OPS, SIRLAR = "/etc/maestro/ops.env", "/etc/maestro/gizli.env"


def oku(yol):
    with open(yol, encoding="utf-8", newline="") as f:
        return f.read()


def bin_dosyalari():
    """bin/ altındaki komut dosyaları (başka sınamaların içe aktarmasıyla oluşan __pycache__ gibi klasörler hariç)."""
    return sorted(a for a in os.listdir(BIN) if os.path.isfile(os.path.join(BIN, a)))


def kod_satirlari(metin):
    return [s for s in metin.split("\n") if s.strip() and not s.lstrip().startswith("#")]


def genel_blok(metin):
    """maestro-kimlikli'nin genel yolu: GENEL_YOL satırından dosyanın sonuna."""
    i = metin.index("\n" + GENEL_YOL + "\n")
    return metin[i + 1:]


# ---------------------------------------------------------------------------------------------------------------- metin
class GenelYolMetni(unittest.TestCase):
    def setUp(self):
        self.metin = oku(KIMLIKLI)
        self.blok = genel_blok(self.metin)
        self.kod = kod_satirlari(self.blok)

    def test_her_cikis_bos_ortamla_ve_exec(self):
        self.assertEqual(self.metin.count(GENEL_YOL), 1, "PATH sabit: sudo secure_path ile aynı")
        kok = [s.strip() for s in self.kod if s.lstrip().startswith("exec /usr/bin/env -i")]
        self.assertEqual(len(kok), 4, "sırsız, yerel, yeni yardımcı, eski yardımcı")
        for s in kok:
            self.assertTrue(s.startswith('exec %s -i PATH="$GENEL_YOL" HOME="$ev" USER="$kul" LOGNAME="$kul"' % ENV), s)
        self.assertEqual(self.kod[-1], '  maestro-kimlikli "$KIMLIK" --reuid="$kul" --regid="$gid" --init-groups -- %s "$@"' % ENV)
        self.assertEqual(self.blok.count('--reuid="$kul" --regid="$gid" --init-groups -- '), 4, "her çıkış yetki bırakır")

    def test_root_asamasinda_her_ikili_mutlak_yolla(self):
        for s in self.kod:
            with self.subTest(s):
                self.assertFalse(re.search(r"(?<![/\w.$-])(env|sh|setpriv|node|id|sudo|grep|getent)(?![\w.-])", s.replace("maestro-kimlikli", "")),
                                 "PATH'ten aranan ikili")
        for yol in (ENV, "/bin/sh", SETPRIV, NODE):
            self.assertIn(yol, self.blok)
        self.assertNotRegex(self.metin, r"(?<!/usr/bin/)\bgetent ")

    def test_izinli_liste_yalniz_yerel_ayarlar_ve_root_asamasindan_once_unset(self):
        adlar = re.findall(r'\$\{([A-Za-z_]+)\+"\1=\$\1"\}', self.blok)
        self.assertEqual(adlar, list(IZINLI), "izinli değişkenler tam bu liste, bu sırayla")
        self.assertFalse(set(adlar) & set(VEKIL + YONLENDIREN + KIMLIK_ADLARI + tuple(OTEKI)))
        self.assertEqual(len(re.findall(r"\$\{[A-Za-z_]+\+", self.blok)), len(IZINLI), "başka koşullu genişletme yok")
        unset = [s for s in self.kod if s.startswith("unset TERM")]
        self.assertEqual(len(unset), 1)
        self.assertEqual(set(unset[0].split()[1:]), set(IZINLI) | {"LD_PRELOAD", "LD_LIBRARY_PATH"})
        sira = [self.blok.index(p) for p in ("set -- $kimlik_fd ", "unset TERM", "exec %s -i " % ENV)]
        self.assertEqual(sira, sorted(sira), "önce argümanlara alınır, sonra unset, sonra env -i")

    def test_kimlik_argumanda_degil_ve_bos_ortamdan_sonra_okunur(self):
        self.assertFalse(re.findall(r"\$\{?INFISICAL_[A-Z_]+", self.blok.replace("i=$INFISICAL_UNIVERSAL_AUTH_CLIENT_ID; s=$INFISICAL_UNIVERSAL_AUTH_CLIENT_SECRET", "")),
                         "kimlik değeri yalnız iç kabuğun iki değişkeninde")
        self.assertEqual(self.metin.count(KIMLIK_DOSYASI), 1, "kimlik dosyasının yolu tek yerde")
        self.assertEqual(self.blok.count('. "$d"'), 2, "genel yolda dosyayı yalnız env -i'den sonraki kabuk okur")
        self.assertNotIn('. "$KIMLIK"', self.blok)

    def test_ayar_ortamdan_okunmaz(self):
        """Çağıranın MAESTRO_* ve kasa değişkenleri root kabuğunda hiç kullanılmaz: ayar yalnız ops.env'den (d_<AD>)."""
        kod = "\n".join(kod_satirlari(self.metin))
        self.assertFalse(re.findall(r"\$\{?MAESTRO_\w+", kod))
        self.assertFalse(re.findall(r"^\s*\.\s+\"?\$(?:OPS|SIRLAR)", kod, re.M), "ops.env ve gizli.env kaynak olarak okunmaz")

    @unittest.skipUnless(SH, "sh yok")
    def test_sh_n(self):
        self.assertEqual(subprocess.run([SH, "-n", KIMLIKLI]).returncode, 0)


# ---------------------------------------------------------------------------------------------------------------- root kabuğu
# Sahte kasa yardımcısı (node): argv, ortam, girdi ve (verildiyse) fd 3'teki kimliği döker. `run` komutunu gerçek yardımcı gibi
# çalıştırır: eski sürüm kendi ortamını olduğu gibi geçirir, yeni sürüm kimliği yalnız --with-identity ile koyar.
SAHTE_NODE = r'''#!%(py)s -I
import json, os, signal, sys
with open("/proc/self/environ", "rb") as f:
    ortam = dict(x.decode("utf-8", "surrogateescape").split("=", 1) for x in f.read().split(b"\0") if x)
kimlik = os.fdopen(int(ortam["INFISICAL_KIMLIK_FD"])).read() if "INFISICAL_KIMLIK_FD" in ortam else None
argv = sys.argv[1:]
calistir = argv[1:2] == ["run"] and os.path.exists(%(kok)r + "/calistir")
girdi = "" if calistir else sys.stdin.buffer.read().decode("utf-8", "surrogateescape")
with open(%(dokum)r, "w", encoding="utf-8") as f:
    json.dump({"argv": argv, "ortam": ortam, "cwd": os.getcwd(), "pid": os.getpid(), "girdi": girdi, "kimlik": kimlik}, f)
if calistir:
    i = argv.index("--")
    cocuk = {k: v for k, v in ortam.items() if k != "INFISICAL_KIMLIK_FD"}
    if kimlik is not None and "--with-identity" in argv[:i]:
        cocuk.update(zip(%(adlar)r, kimlik.split("\n")))
    for a, b in zip(argv[:i], argv[1:i]):
        if a == "--env":
            cocuk[b.split("=", 1)[0]] = "kasadan:" + b.split("=", 1)[1]
    os.execvpe(argv[i + 1], argv[i + 1:], cocuk)
if "--sinyal" in argv:
    os.kill(os.getpid(), signal.SIGTERM)
sys.exit(7)
'''
# Çalıştırılan komut: ortamını, argümanlarını, girdisini ve açık dosya tanıtıcılarını döker
COCUK = r'''#!%(py)s -I
import json, os, sys
fdler = sorted(int(x) for x in os.listdir("/proc/self/fd") if os.path.exists("/proc/self/fd/" + x))
with open(%(dokum)r, "w", encoding="utf-8") as f:
    json.dump({"argv": sys.argv[1:], "ortam": dict(os.environ), "girdi": sys.stdin.read(), "pid": os.getpid(), "cwd": os.getcwd(), "fd3": 3 in fdler}, f)
sys.exit(5)
'''
# Sahte env / setpriv: kendi argv'sini ve başlangıç ortamını (/proc/$$/environ) döker; env gerçeğine, setpriv "--"dan sonrasına geçer.
SAHTE_ENV = """#!/bin/sh
i=0; while [ -e '%(kok)s/env.'$i ]; do i=$((i+1)); done
printf '%%s\\0' "$@" > '%(kok)s/env.'$i.argv
cat /proc/$$/environ > '%(kok)s/env.'$i
exec /usr/bin/env "$@"
"""
SAHTE_SETPRIV = """#!/bin/sh
printf '%%s\\0' "$@" > '%(kok)s/setpriv.argv'
cat /proc/$$/environ > '%(kok)s/setpriv.ortam'
while [ "$#" -gt 0 ] && [ "$1" != "--" ]; do shift; done
shift
exec "$@"
"""
SAHTE_GETENT = """#!/bin/sh
[ "$1" = passwd ] || exit 2
grep "^$2:" '%(kok)s/passwd'
"""
AYARLAR = {"MAESTRO_KULLANICI": "kullanici", "MAESTRO_KUMELER": "ortak,s3,zabbix", "MAESTRO_SIR_AWS_ACCESS_KEY_ID": "proje/s3/ACCESS_KEY",
           "MAESTRO_SIR_AWS_SECRET_ACCESS_KEY": "proje/s3/SECRET_KEY", "MAESTRO_SIR_ZBX_TOKEN": "proje/zabbix/API_TOKEN"}
SIL = ["-u", KIMLIK_ADLARI[0], "-u", KIMLIK_ADLARI[1]]


def nul_oku(yol):
    with open(yol, "rb") as f:
        return f.read().decode("utf-8", "surrogateescape").split("\0")[:-1]


def ortam_oku(yol):
    return dict(x.split("=", 1) for x in nul_oku(yol) if "=" in x) if os.path.exists(yol) else None


@unittest.skipUnless(POSIX_KABUK, "root kabuğu akışı POSIX içindir (sahte setpriv / env / node ve /proc; Pi ve WSL'de çalışır)")
class KabukKoku(unittest.TestCase):
    """Sahte root: maestro-kimlikli kopyasında mutlak yollar ve üç ayar dosyası sınama köküne çevrilir."""

    def setUp(self):
        self.kok = tempfile.mkdtemp(prefix="kimlikli-ortam-")
        self.addCleanup(shutil.rmtree, self.kok, ignore_errors=True)
        self.mutlak = os.path.join(self.kok, "mutlak")          # betikteki mutlak yolların yerine geçen sahteler
        self.yol = os.path.join(self.kok, "yol")                # PATH'teki aynı adlı sahteler: çalışırlarsa işaret bırakır
        self.ev = os.path.join(self.kok, "ev dizini")
        self.calisma = os.path.join(self.kok, "çalışma dizini")
        for d in (self.mutlak, self.yol, os.path.join(self.ev, ".claude", "bin"), self.calisma):
            os.makedirs(d)
        self.dokum, self.kaynak_ortam = os.path.join(self.kok, "node.json"), os.path.join(self.kok, "kaynak-ortam")
        self.cocuk_dokum, self.cocuk = os.path.join(self.kok, "cocuk.json"), os.path.join(self.mutlak, "cocuk")
        self.yaz(os.path.join(self.yol, "id"), "#!/bin/sh\necho 0\n")
        for ad in ("env", "setpriv", "node", "sh", "getent", "grep"):
            self.yaz(os.path.join(self.yol, ad), "#!/bin/sh\n: > '%s/yoldan-%s'\nexit 97\n" % (self.kok, ad))
        alan = {"kok": self.kok, "py": sys.executable, "dokum": self.dokum, "adlar": KIMLIK_ADLARI}
        for ad, icerik in (("env", SAHTE_ENV), ("setpriv", SAHTE_SETPRIV), ("node", SAHTE_NODE), ("getent", SAHTE_GETENT)):
            self.yaz(os.path.join(self.mutlak, ad), icerik % alan)
        self.yaz(self.cocuk, COCUK % {"py": sys.executable, "dokum": self.cocuk_dokum})
        self.yaz(os.path.join(self.kok, "passwd"), "root:x:0:0:root:/root:/bin/sh\nkullanici:x:1000:1001:Deniz Akar,,,:%s:/bin/bash\n"
                 "baska:x:1002:1002::/home/baska:/bin/sh\nkokuid:x:0:5::/home/k:/bin/sh\nkokgid:x:5:0::/home/k:/bin/sh\nevsiz:x:6:6:::/bin/sh\n" % self.ev)
        self.betik = {"api": os.path.join(self.ev, ".claude", "bin", "api.mjs"), "secret": os.path.join(self.ev, ".claude", "bin", "infisical.mjs")}
        for y in self.betik.values():
            self.yaz(y, "// eski sürüm\n", 0o644)
        # kimlik dosyası (kabuk kaynak olarak okur): okunduğu andaki ortam da dökülür (vekil ve yerel ayar o an da yok olmalı)
        self.kimlik, self.ops, self.sirlar = (os.path.join(self.kok, a) for a in ("infisical.env", "ops.env", "gizli.env"))
        self.yaz(self.kimlik, "INFISICAL_UNIVERSAL_AUTH_CLIENT_ID=%s\nINFISICAL_UNIVERSAL_AUTH_CLIENT_SECRET=%s\n/usr/bin/env > '%s'\n"
                 % (SIR_ID, SIR, self.kaynak_ortam), 0o600)
        self.ayarla()
        self.genel = "%s:/usr/bin:/bin" % self.yol
        metin = oku(KIMLIKLI)
        for y in ("env", "setpriv", "node", "getent"):
            metin = re.sub("/usr/bin/" + y + r"(?=[\s\"'])", os.path.join(self.mutlak, y), metin)
        for eski, yeni in ((GENEL_YOL, "GENEL_YOL='%s'" % self.genel), ("OPS=" + OPS, "OPS='%s'" % self.ops),
                           ("SIRLAR=" + SIRLAR, "SIRLAR='%s'" % self.sirlar), ("KIMLIK=" + KIMLIK_DOSYASI, "KIMLIK='%s'" % self.kimlik)):
            self.assertEqual(metin.count("\n" + eski + "\n"), 1, eski)
            metin = metin.replace("\n" + eski + "\n", "\n" + yeni + "\n")
        self.kopya = os.path.join(self.kok, "maestro-kimlikli")
        self.yaz(self.kopya, metin)
        self.sabit = {"HOME": self.ev, "USER": "kullanici", "LOGNAME": "kullanici", "PATH": self.genel}
        self.yetki = ["--reuid=kullanici", "--regid=1001", "--init-groups", "--"]

    @staticmethod
    def yaz(yol, icerik, kip=0o755):
        with open(yol, "w", encoding="utf-8", newline="\n") as f:
            f.write(icerik)
        os.chmod(yol, kip)

    def ayarla(self, **degisen):
        o = {k: v for k, v in dict(AYARLAR, **degisen).items() if v is not None}
        self.yaz(self.ops, "".join("%s=%s\n" % kv for kv in o.items()), 0o644)

    def yeni_yardimci(self):
        self.yaz(self.betik["secret"], "// yeni sürüm\nconst fd = process.env.INFISICAL_KIMLIK_FD;\n", 0o644)

    def cagiran_ortami(self, izinli=True, **ek):
        """sudo'dan sonraki root kabuğunun ortamı gibi: vekil ve yönlendiren değişkenler, sudo'nun ve çağıranın öteki değişkenleri.
        PATH'in başında aynı adlı sahte env / setpriv / node / sh var (yalnız id gerçek gibi davranır)."""
        o = {"PATH": "%s:%s" % (self.yol, os.environ.get("PATH", "/usr/bin:/bin"))}
        o.update({ad: "http://127.0.0.1:9/vekil" for ad in VEKIL})
        o.update({ad: "/tmp/kotu-" + ad.lower() for ad in YONLENDIREN})
        o.update(LD_PRELOAD="", LD_LIBRARY_PATH="/kimlikli-ortam-yok", PYTHONHOME="/kimlikli-ortam-yok")
        o.update(OTEKI)
        if izinli:
            o.update(IZINLI)
        o.update(ek)
        return {k: v for k, v in o.items() if v is not None}

    def calis(self, *argv, girdi=b"", izinli=True, **ek):
        for f in os.listdir(self.kok):
            if f.startswith(("env.", "setpriv.", "node.json", "cocuk.json", "kaynak-ortam", "yoldan-")):
                os.remove(os.path.join(self.kok, f))
        p = subprocess.Popen([SH, self.kopya] + list(argv), cwd=self.calisma, env=self.cagiran_ortami(izinli, **ek),
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        _, hata = p.communicate(girdi, timeout=30)
        self.assertEqual(sorted(f for f in os.listdir(self.kok) if f.startswith("yoldan-")), [], "PATH'teki sahte çalıştı: %r" % hata)
        return p, hata.decode("utf-8", "replace")

    def envler(self):
        """Çalışan env süreçleri (sırayla): argv ve başlangıç ortamı. İlki hesap kaydını okuyan `env -i getent`."""
        n = 0
        while os.path.exists(os.path.join(self.kok, "env.%d" % n)):
            n += 1
        return [(nul_oku(os.path.join(self.kok, "env.%d.argv" % i)), ortam_oku(os.path.join(self.kok, "env.%d" % i))) for i in range(n)]

    def kos(self, *argv, **ek):
        p, hata = self.calis(*argv, **ek)
        with open(self.dokum, encoding="utf-8") as f:
            d = json.load(f)
        d["setpriv"] = nul_oku(os.path.join(self.kok, "setpriv.argv"))
        d["setpriv_ortam"] = ortam_oku(os.path.join(self.kok, "setpriv.ortam"))
        d["env"] = self.envler()
        with open(self.kaynak_ortam, encoding="utf-8") as f:
            d["kaynak"] = dict(s.split("=", 1) for s in f.read().splitlines() if "=" in s)
        return p, hata, d

    def cocuk_oku(self):
        with open(self.cocuk_dokum, encoding="utf-8") as f:
            return json.load(f)

    def atamalar(self, izinli=True):
        return ["%s=%s" % kv for kv in IZINLI.items()] if izinli else []

    def kimlikli_sabitler(self):
        return dict(self.sabit, INFISICAL_UNIVERSAL_AUTH_CLIENT_ID=SIR_ID, INFISICAL_UNIVERSAL_AUTH_CLIENT_SECRET=SIR)

    def pwdsiz(self, ortam):
        o = dict(ortam)
        self.assertEqual(o.pop("PWD", self.calisma), self.calisma, "kabuk PWD'si (varsa) çalışma dizini")
        return o

    def surec_yok(self):
        for f in (self.dokum, self.cocuk_dokum, os.path.join(self.kok, "setpriv.argv")):
            self.assertFalse(os.path.exists(f), f)


class GenelYolKabuk(KabukKoku):
    def test_root_asamasinda_cagirandan_degisken_yok_node_da_yerel_ayarlar_var(self):
        for yeni in (False, True):
            if yeni:
                self.yeni_yardimci()
            # eski yardımcı kimliği ortamdan, yenisi yalnız fd 3'ten alır
            surec = self.sabit if yeni else self.kimlikli_sabitler()
            for izinli in (True, False):
                with self.subTest(yeni=yeni, izinli=izinli):
                    p, hata, d = self.kos("secret", "check", "proje", izinli=izinli)
                    self.assertEqual(p.returncode, 7, hata)
                    self.assertEqual(len(d["env"]), 3, "hesap kaydı, root env -i, kullanıcının env'i")
                    self.assertEqual(d["env"][0][0], ["-i", os.path.join(self.mutlak, "getent"), "passwd", "kullanici"])
                    (env0_argv, env0), (env1_argv, env1) = d["env"][1:]
                    for ad in list(IZINLI) + ["LD_PRELOAD", "LD_LIBRARY_PATH"]:
                        self.assertNotIn(ad, env0, "root env -i'nin ortamında: " + ad)
                    self.assertEqual(self.pwdsiz(d["kaynak"]), self.kimlikli_sabitler(), "kimlik dosyası okunurken (set -a ile kimlik)")
                    self.assertEqual(self.pwdsiz(d["setpriv_ortam"]), surec, "root setpriv'in ortamı")
                    self.assertEqual(self.pwdsiz(env1), surec, "kullanıcının env'inin başlangıç ortamı")
                    beklenen = dict(surec, **(IZINLI if izinli else {}))
                    if yeni:
                        beklenen["INFISICAL_KIMLIK_FD"] = "3"
                    self.assertEqual(self.pwdsiz(d["ortam"]), beklenen, "node'un ortamı")
                    self.assertEqual(d["kimlik"], "%s\n%s\n" % (SIR_ID, SIR) if yeni else None)
                    kuyruk = (["INFISICAL_KIMLIK_FD=3"] if yeni else []) + self.atamalar(izinli) + \
                        [os.path.join(self.mutlak, "node"), self.betik["secret"], "check", "proje"]
                    self.assertEqual(env0_argv[:7], ["-i", "PATH=" + self.genel, "HOME=" + self.ev, "USER=kullanici", "LOGNAME=kullanici", "/bin/sh", "-c"])
                    self.assertEqual(env0_argv[8:], ["maestro-kimlikli", self.kimlik] + self.yetki + [os.path.join(self.mutlak, "env")] + kuyruk)
                    self.assertEqual(d["setpriv"], self.yetki + [os.path.join(self.mutlak, "env")] + kuyruk)
                    self.assertEqual(env1_argv, kuyruk)

    def test_argumanlar_dizin_girdi_ve_cikis_kodu_aynen(self):
        girdi = "standart girdi\nikinci satır ğüş\0bayt".encode("utf-8")
        sil = [os.path.join(self.mutlak, "env")] + SIL                  # eski yardımcıda komutun önüne eklenir
        for yeni in (False, True):
            if yeni:
                self.yeni_yardimci()
                sil = []
            durumlar = (                                              # api: maestro-api'nin kabuğa verdiği biçim (servis, metot, yol)
                (["api", "chatwoot", "GET", "/x"] + ZOR, [self.betik["api"], "chatwoot", "GET", "/x"] + ZOR),
                (["secret", "run", "--env", "A=proje/x/K", "--"] + ZOR, [self.betik["secret"], "run", "--env", "A=proje/x/K", "--"] + sil + ZOR),
                (["secret", "run", "--env", "A=proje/x/K", "--", "sh", "--", "x"], [self.betik["secret"], "run", "--env", "A=proje/x/K", "--"] + sil + ["sh", "--", "x"]),
                (["secret", "run", "--with-identity", "--", "x"], [self.betik["secret"], "run", "--with-identity", "--", "x"]),
                (["hafiza", "ara"] + ZOR, [self.betik["secret"], "run", "--env", "AWS_ACCESS_KEY_ID=proje/s3/ACCESS_KEY", "--env",
                                           "AWS_SECRET_ACCESS_KEY=proje/s3/SECRET_KEY", "--"] + sil + ["python3", "/usr/local/lib/maestro/hafiza.py", "ara"] + ZOR),
                (["zabbix", "sorun"] + ZOR, [self.betik["secret"], "run", "--env", "ZBX_TOKEN=proje/zabbix/API_TOKEN", "--"] + sil +
                 ["python3", "/usr/local/lib/maestro/zabbix.py", "sorun"] + ZOR),
            )
            for argv, node_argv in durumlar:
                for izinli in (True, False):
                    with self.subTest(yeni=yeni, arac=argv[:2], izinli=izinli):
                        p, hata, d = self.kos(*argv, girdi=girdi, izinli=izinli)
                        self.assertEqual(p.returncode, 7, hata)
                        self.assertEqual(d["argv"], node_argv)
                        self.assertEqual(d["cwd"], self.calisma)
                        self.assertEqual(d["girdi"].encode("utf-8", "surrogateescape"), girdi)

    def test_zincir_exec_sinyal_ve_kimlik_argumanda_yok(self):
        for yeni in (False, True):
            if yeni:
                self.yeni_yardimci()
            with self.subTest(yeni=yeni):
                p, hata, d = self.kos("secret", "check", "--sinyal")
                self.assertEqual(p.returncode, -signal.SIGTERM, "node'un sinyali çağırana olduğu gibi")
                self.assertEqual(d["pid"], p.pid, "root kabuğu → env -i → sh → setpriv → env → node: hepsi exec (ara süreç yok)")
                for parca in d["setpriv"] + d["argv"] + [x for e in d["env"] for x in e[0]]:
                    self.assertNotIn(SIR, parca)
                    self.assertNotIn(SIR_ID, parca)

    def test_calistirilan_komutta_kasa_kimligi_yok_istenirse_var(self):
        self.yaz(os.path.join(self.kok, "calistir"), "")
        for yeni in (False, True):
            if yeni:
                self.yeni_yardimci()
            for kimlikle in (False, True):
                with self.subTest(yeni=yeni, kimlikle=kimlikle):
                    ek = ["--with-identity"] if kimlikle else []
                    p, hata = self.calis("secret", "run", "--env", "A=proje/x/K", *ek, "--", self.cocuk, "a b", "--", "", girdi="girdi ğ\n".encode())
                    self.assertEqual(p.returncode, 5, hata)
                    c = self.cocuk_oku()
                    self.assertEqual((c["argv"], c["girdi"], c["pid"], c["ortam"]["A"]), (["a b", "--", ""], "girdi ğ\n", p.pid, "kasadan:proje/x/K"))
                    beklenen = {KIMLIK_ADLARI[0]: SIR_ID, KIMLIK_ADLARI[1]: SIR} if kimlikle else {}
                    self.assertEqual({k: v for k, v in c["ortam"].items() if k.startswith("INFISICAL")}, beklenen)

    def test_bilinmeyen_arac(self):
        p, _ = self.calis("baska")
        self.assertEqual(p.returncode, 2)
        self.surec_yok()


class YerelSirKabuk(KabukKoku):
    """Kasasız kurulum: sırlar gizli.env'de. infisical.env ve kasa yardımcısı hiç yok."""

    def setUp(self):
        super().setUp()
        os.remove(self.kimlik)
        shutil.rmtree(os.path.join(self.ev, ".claude"))
        self.yaz(self.sirlar, "# sırlar\nORTAK_TOKEN=\"tırnaklı $(id) `x` \\n ğ\"\nBASKA=gorunmesin-51\n ZBX_TOKEN = zbx-61 \nBOS=\n", 0o600)

    def test_yalniz_istenen_ad_komutun_ortaminda_hicbir_argumanda_yok(self):
        p, hata = self.calis("secret", "run", "--env", "TOKEN=yerel:ORTAK_TOKEN", "-e", "ZBX_TOKEN=yerel:ZBX_TOKEN", "--", self.cocuk, "a b", "--", "",
                             girdi="girdi\n".encode())
        self.assertEqual(p.returncode, 5, hata)
        c = self.cocuk_oku()
        self.assertEqual((c["argv"], c["girdi"], c["pid"], c["cwd"], c["fd3"]), (["a b", "--", ""], "girdi\n", p.pid, self.calisma, False))
        self.assertEqual({k: c["ortam"].get(k) for k in ("TOKEN", "ZBX_TOKEN")}, {"TOKEN": "tırnaklı $(id) `x` \\n ğ", "ZBX_TOKEN": "zbx-61"})
        ortam = self.pwdsiz(c["ortam"])
        for ad in list(ortam):
            if ad in ("TOKEN", "ZBX_TOKEN", "_") or ad in IZINLI:
                ortam.pop(ad)
        self.assertEqual(ortam, self.sabit, "başka sır ve çağıranın değişkeni yok")
        for parca in nul_oku(os.path.join(self.kok, "setpriv.argv")) + [x for e in self.envler() for x in e[0]]:
            for s in ("zbx-61", "tırnaklı", "gorunmesin-51"):
                self.assertNotIn(s, parca)
        self.assertEqual(nul_oku(os.path.join(self.kok, "setpriv.argv"))[:4], self.yetki)
        self.assertFalse(os.path.exists(self.dokum), "kasa yardımcısı çalışmaz")

    def test_eksik_ve_karisik(self):
        for argv, kod, kalip in (
                (["--env", "A=yerel:YOK", "--", "x"], 78, "YOK yok"), (["--env", "A=yerel:BOS", "--", "x"], 78, "BOS yok"),
                (["--env", "A=yerel:ZBX_TOKEN", "--env", "B=proje/x/K", "--", "x"], 2, "birlikte"),
                (["--env", "A=yerel:ZBX_TOKEN", "--folder", "proje/x", "--", "x"], 2, "birlikte"),
                (["--env", "A=yerel:ZBX_TOKEN", "--with-identity", "--", "x"], 2, "--with-identity"),
                (["--env", "A=yerel:zbx", "--", "x"], 2, "başvuru"), (["--env", "A=yerel:ZBX_TOKEN;id", "--", "x"], 2, "başvuru"),
                (["--env", "a b=yerel:ZBX_TOKEN", "--", "x"], 2, "geçersiz ad"), (["--env", "A=yerel:ZBX_TOKEN", "--"], 2, "kullanım"),
                (["--env", "A=yerel:ZBX_TOKEN"], 2, "kullanım"), (["--env"], 78, "kasa kimliği"),
                (["--env", "A=proje/x/K", "--", "x"], 78, "kasa kimliği")):
            with self.subTest(argv):
                p, hata = self.calis("secret", "run", *argv)
                self.assertEqual((p.returncode, hata.count("\n")), (kod, 1), hata)
                self.assertIn(kalip, hata)
                self.assertNotIn("zbx-61", hata)
                self.surec_yok()
        os.remove(self.sirlar)
        p, hata = self.calis("secret", "run", "--env", "A=yerel:ZBX_TOKEN", "--", "x")
        self.assertEqual(p.returncode, 78, hata)
        self.assertIn("yerel sır dosyası yok", hata)

    def test_hafiza_ve_zabbix(self):
        """Küme kapalıyken hafıza sırsız çalışır (yerel arşiv), Zabbix 78 ile tek satır neden yazar; açıkken sır gizli.env'den gelir."""
        sahte = os.path.join(self.mutlak, "python3")
        os.rename(self.cocuk, sahte)
        metin = oku(self.kopya).replace("python3 /usr/local/lib", "'%s' /usr/local/lib" % sahte)
        self.yaz(self.kopya, metin)
        self.ayarla(MAESTRO_KUMELER="", MAESTRO_SIR_AWS_ACCESS_KEY_ID=None, MAESTRO_SIR_AWS_SECRET_ACCESS_KEY=None, MAESTRO_SIR_ZBX_TOKEN=None)
        p, hata = self.calis("hafiza", "ara", "a b", girdi=b"x")
        self.assertEqual(p.returncode, 5, hata)
        c = self.cocuk_oku()
        self.assertEqual((c["argv"], c["girdi"], c["pid"]), (["/usr/local/lib/maestro/hafiza.py", "ara", "a b"], "x", p.pid))
        self.assertFalse([k for k in c["ortam"] if k.startswith(("AWS", "INFISICAL"))])
        p, hata = self.calis("zabbix", "sorun")
        self.assertEqual((p.returncode, hata), (78, "maestro-kimlikli: Zabbix kapalı: %s içinde MAESTRO_KUMELER'e 'zabbix' eklenince açılır\n" % self.ops))
        self.ayarla(MAESTRO_KUMELER="S3 , Zabbix", MAESTRO_SIR_AWS_ACCESS_KEY_ID=None, MAESTRO_SIR_AWS_SECRET_ACCESS_KEY=None, MAESTRO_SIR_ZBX_TOKEN=None)
        p, hata = self.calis("zabbix", "sorun")
        self.assertEqual((p.returncode, self.cocuk_oku()["ortam"]["ZBX_TOKEN"]), (5, "zbx-61"), hata)
        p, hata = self.calis("hafiza", "ara")
        self.assertEqual(p.returncode, 78, hata)
        self.assertIn("AWS_ACCESS_KEY_ID yok", hata)
        # başvuru yazılı, küme kapalı: sessizce yerel arşive geçilmez (anahtar istenir; hafiza.py nedenini söyler)
        self.ayarla(MAESTRO_KUMELER="ortak", MAESTRO_SIR_AWS_ACCESS_KEY_ID="yerel:ZBX_TOKEN", MAESTRO_SIR_AWS_SECRET_ACCESS_KEY="yerel:ORTAK_TOKEN")
        p, hata = self.calis("hafiza", "ara")
        self.assertEqual((p.returncode, self.cocuk_oku()["ortam"]["AWS_ACCESS_KEY_ID"]), (5, "zbx-61"), hata)


class KullaniciKurali(KabukKoku):
    def test_kullanici_ops_env_den_yoksa_cagirandan(self):
        for ayar, sudo in (("kullanici", "kullanici"), ("kullanici", None), (None, "kullanici")):
            with self.subTest(ayar=ayar, sudo=sudo):
                self.ayarla(MAESTRO_KULLANICI=ayar)
                p, hata, d = self.kos("secret", "check", SUDO_USER=sudo)
                self.assertEqual((p.returncode, d["setpriv"][:4]), (7, self.yetki), hata)

    def test_uyusmazlik_ve_gecersiz_hesap(self):
        for ayar, sudo, kod, kalip in (
                (None, None, 78, "MAESTRO_KULLANICI"), ("kullanici", "baska", 1, "kullanıcısı değil"), ("kullanici", "root", 1, "kullanıcısı değil"),
                ("root", None, 1, "geçersiz"), (None, "root", 1, "geçersiz"), ("a b", None, 1, "geçersiz"), ("-x", None, 1, "geçersiz"),
                ("x;id", None, 1, "geçersiz"), ("Buyuk", None, 1, "geçersiz"), ("a" * 33, None, 1, "geçersiz"), ("yok", None, 1, "bulunamadı"),
                ("kokuid", None, 1, "kullanılamaz"), ("kokgid", None, 1, "kullanılamaz"), ("evsiz", None, 1, "ev dizini yok")):
            with self.subTest(ayar=ayar, sudo=sudo):
                self.ayarla(MAESTRO_KULLANICI=ayar)
                p, hata = self.calis("secret", "check", SUDO_USER=sudo)
                self.assertEqual((p.returncode, hata.count("\n")), (kod, 1), hata)
                self.assertIn(kalip, hata)
                self.surec_yok()

    def test_ops_env_yoksa_cagiranla_calisir(self):
        os.remove(self.ops)
        p, hata, d = self.kos("api", "x")
        self.assertEqual((p.returncode, d["setpriv"][:4]), (7, self.yetki), hata)


ZOR_AYAR = ("\ufeffMAESTRO_KULLANICI = ilk \r\n#MAESTRO_KULLANICI=yorum\n  export  A_1=\"tırnak içi # = \\n $HOME $(id) `id`\"  \nB_='tek \"çift\" '\n"
            "C_=\"eşleşmeyen'\nD_=\"\nE_=\"\"\nF_=\nkucuk=x\nG H=x\n1A=x\nesitsiz\n=degersiz\nexport=x\n\tI_\t=\ta  b\t\nJ_=a=b=c\nK_=*\nL_=\\\nM_=~\n"
            "N_=çok   boşluk\u00a0son\nA_1=son yazılan geçer\n \ufeffO_=bom satır başında değil\nP_='\nR_=''\nS_=a'b'\nT_= # yorum değil\nMAESTRO_KULLANICI=son")


# karar satırını, denetimin sonucunu ve belirteci sınamanın yazdığı dosyalardan veren github-ekip yerine geçen node
SAHTE_EKIP = """#!/bin/sh
{ printf '%%s' "$2"; printf ' %%s' "$@"; echo; } | cut -d' ' -f1,4- >> '%(kok)s/kipler'
case "$2" in
  karar) cat '%(kok)s/karar' ;;
  denetle) env > '%(kok)s/denetle.ortam'; cat > '%(kok)s/denetle.girdi'; exit "$(cat '%(kok)s/denetle')" ;;
  belirtec) cat > /dev/null; printf ghs_sahte-belirtec ;;
  iptal) cat > /dev/null ;;
esac
"""


@unittest.skipUnless(POSIX_KABUK, "root kabuğu akışı POSIX içindir (Pi ve WSL'de çalışır)")
class ItmeDenetimi(unittest.TestCase):
    """MAESTRO_ITME_DENETIMI: yazma yetkili git belirteci yalnız denetle 0 ile biterse üretilir. Denetimin kendisi: test_github_ekip.mjs."""

    def setUp(self):
        self.kok = tempfile.mkdtemp(prefix="itme-denetimi-")
        self.addCleanup(shutil.rmtree, self.kok, ignore_errors=True)
        bin_ = os.path.join(self.kok, "bin")
        os.makedirs(bin_)
        for ad, icerik in (("id", "#!/bin/sh\necho 0\n"), ("node", SAHTE_EKIP % {"kok": self.kok}),
                           ("setpriv", "#!/bin/sh\nwhile [ \"$1\" != -- ]; do shift; done\nshift\nexec \"$@\"\n"),
                           ("getent", "#!/bin/sh\necho 'kullanici:x:1000:1001::%s:/bin/sh'\n" % self.kok)):
            KabukKoku.yaz(os.path.join(bin_, ad), icerik)
        self.koy("infisical.env", "INFISICAL_UNIVERSAL_AUTH_CLIENT_ID=%s\nINFISICAL_UNIVERSAL_AUTH_CLIENT_SECRET=%s\n" % (SIR_ID, SIR))
        metin = oku(KIMLIKLI).replace("/usr/bin/getent ", bin_ + "/getent ")
        for eski, yeni in (("EKIP_YOL=/usr/local/bin:/usr/bin:/bin", "EKIP_YOL='%s:/usr/bin:/bin'" % bin_), ("OPS=" + OPS, "OPS='%s/ops.env'" % self.kok),
                           ("KIMLIK=" + KIMLIK_DOSYASI, "KIMLIK='%s/infisical.env'" % self.kok)):
            self.assertEqual(metin.count("\n" + eski + "\n"), 1, eski)
            metin = metin.replace("\n" + eski + "\n", "\n" + yeni + "\n")
        self.koy("maestro-kimlikli", metin)
        self.ortam = {"PATH": bin_ + ":/usr/bin:/bin", "SUDO_USER": "kullanici", "MAESTRO_ITME_DENETIMI": "", "EKIP_ITME_DENETIMI": "/bin/true"}

    def koy(self, ad, icerik):
        KabukKoku.yaz(os.path.join(self.kok, ad), icerik)

    def kos(self, satir, *argv, kapsam="yazma", kod=0):
        for ad in ("kipler", "denetle.ortam", "denetle.girdi"):
            if os.path.exists(os.path.join(self.kok, ad)):
                os.remove(os.path.join(self.kok, ad))
        self.koy("ops.env", "MAESTRO_KULLANICI=kullanici\nMAESTRO_KUMELER=github\nMAESTRO_GITHUB_HESAPLAR=ornek-kurulus\n"
                 "MAESTRO_SIR_GITHUB_APP_ID=proje/github/APP_ID\nMAESTRO_SIR_GITHUB_PRIVATE_KEY=proje/github/PRIVATE_KEY\n" + satir)
        self.koy("karar", "hesap=ornek-kurulus belirtec=%s kapsam=%s depo=maestro\n" % ("evet" if kapsam else "hayir", kapsam or "okuma"))
        self.koy("denetle", "%d\n" % kod)
        r = subprocess.run([SH, os.path.join(self.kok, "maestro-kimlikli")] + list(argv), cwd=self.kok, env=self.ortam, input=b"girdi",
                           capture_output=True, timeout=30)
        kipler = oku(os.path.join(self.kok, "kipler")).splitlines()
        return r.returncode, [s.split(" ")[0] for s in kipler], r.stderr.decode("utf-8"), kipler

    def test_push_ancak_denetim_gecerse(self):
        yol = "MAESTRO_ITME_DENETIMI=/usr/local/bin/ornek-denetim\n"
        tam, denetimli = ["karar", "belirtec", "calistir", "iptal"], ["karar", "denetle", "belirtec", "calistir", "iptal"]
        for satir in ("", "MAESTRO_ITME_DENETIMI=\n", "MAESTRO_ITME_DENETIMI=\"\"\n", "#" + yol):
            with self.subTest(bos=satir):
                self.assertEqual(self.kos(satir, "git", "push", kod=1)[:3], (0, tam, ""))
        for satir in (yol, 'export MAESTRO_ITME_DENETIMI="/usr/local/bin/ornek-denetim"\r\n'):
            kod, kipler, hata, satirlar = self.kos(satir, "git", "--yapan", "X", "-C", "/klon", "push")
            self.assertEqual((kod, kipler, hata), (0, denetimli, ""))
            self.assertEqual(satirlar[1], "denetle git --yapan X -C /klon push")
            ortam = dict(s.split("=", 1) for s in oku(os.path.join(self.kok, "denetle.ortam")).splitlines())
            self.assertEqual(ortam["EKIP_ITME_DENETIMI"], "/usr/local/bin/ornek-denetim", "ops.env'den, çağıranın ortamından değil")
            self.assertEqual(sorted(set(ortam) - {"PWD", "OLDPWD", "_", "SHLVL"}), ["EKIP_BOT", "EKIP_HESAPLAR", "EKIP_ITME_DENETIMI", "HOME", "LANG", "LOGNAME", "PATH", "USER"])
            self.assertEqual(oku(os.path.join(self.kok, "denetle.girdi")), "", "girdi kapalı")
        for kod in (1, 2, 78, 124, 137, 255):
            with self.subTest(kod=kod):
                r = self.kos(yol, "git", "push", kod=kod)
                self.assertEqual(r[:2], (1, ["karar", "denetle"]), "belirteç üretilmez")
                self.assertEqual(r[2], "" if kod == 1 else "maestro-kimlikli: itme denetimi tamamlanmadı; itme yapılmadı\n")   # 1: nedeni denetle yazdı
        self.assertEqual(self.kos("MAESTRO_ITME_DENETIMI=1\n", "git", "push", kod=1)[:2], (1, ["karar", "denetle"]), "yol olmayan değer denetimi kapatmaz")

    def test_push_disinda_denetlenmez(self):
        yol = "MAESTRO_ITME_DENETIMI=/usr/local/bin/ornek-denetim\n"
        for argv, kapsam, beklenen in ((("git", "fetch"), "okuma", ["karar", "belirtec", "calistir", "iptal"]), (("git", "status"), None, ["karar", "calistir"]),
                                       (("gh", "pr", "create"), "yazma", ["karar", "belirtec", "calistir", "iptal"])):
            with self.subTest(argv):
                self.assertEqual(self.kos(yol, *argv, kapsam=kapsam, kod=1)[:2], (0, beklenen))

    def test_ayar_dosyasi_okunamazsa_itme_yok(self):
        self.kos("", "git", "push")
        os.remove(os.path.join(self.kok, "ops.env"))
        os.remove(os.path.join(self.kok, "kipler"))
        r = subprocess.run([SH, os.path.join(self.kok, "maestro-kimlikli"), "git", "push"], cwd=self.kok, env=self.ortam, capture_output=True, timeout=30)
        self.assertEqual(r.returncode, 78)
        self.assertFalse(os.path.exists(os.path.join(self.kok, "kipler")), "hiçbir süreç başlamadı")


@unittest.skipUnless(POSIX_KABUK, "POSIX kabuğu ister")
class AyarOkuyucu(unittest.TestCase):
    """Kabuktaki dosya_oku ile ayar.py ops_oku aynı dosyadan aynı değerleri çıkarır (iki okuyucu ayrışmasın)."""

    def test_ayni_sonuc(self):
        sys.path.insert(0, BURA)
        import ayar
        d = tempfile.mkdtemp(prefix="dosya-oku-")
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        metin = oku(KIMLIKLI)
        islev = metin[metin.index("BUYUK=ABC"):metin.index('dosya_oku "$OPS"')]
        adlar = ["MAESTRO_KULLANICI", "A_1"] + [h + "_" for h in "BCDEFIJKLMNOPRST"]
        for i, icerik in enumerate((ZOR_AYAR, ZOR_AYAR + "\n", ZOR_AYAR.replace("\n", "\r\n"), "", "\n\n", "A_1=yalnız")):
            yol = os.path.join(d, "ops%d.env" % i)
            with open(yol, "w", encoding="utf-8", newline="") as f:
                f.write(icerik)
            beklenen = ayar.ops_oku(yol)
            r = subprocess.run([SH, "-euc", islev + 'dosya_oku "$@"\nshift\nfor a in "$@"; do eval "printf \'%s\\0\' \\"\\$d_$a\\""; done', "sh", yol] + adlar,
                               capture_output=True, timeout=20)
            self.assertEqual(r.returncode, 0, r.stderr)
            with self.subTest(i):
                self.assertEqual(dict(zip(adlar, r.stdout.decode("utf-8").split("\0"))), {a: beklenen.get(a) or "" for a in adlar})
                if len(icerik) > 100:
                    self.assertGreaterEqual(len([a for a in adlar if beklenen.get(a)]), 13, "zor değerler gerçekten okundu")


# ---------------------------------------------------------------------------------------------------------------- mutlak yol
SECRET_KABUK = {"maestro-arac": ["liste"], "maestro-betik": ["listele"], "maestro-defter": ["bugun"], "maestro-engine": ["bugun"],
                "maestro-gizli": ["yaz", "proje/x/K", "--uret"], "maestro-ortak-ara": ["sunucu"], "maestro-mail": ["kutular"],
                "maestro-claude-anahtar": []}
SECRET_PYTHON = {"maestro-bul": ["sunucu adresi", "--sure", "2"], "maestro-not": ["dizin"], "maestro-medya": ["ses_listele"],
                 "maestro-s3": ["varsayilan", "s3", "ls"]}
AYAR_YOLU = "/usr/local/lib/maestro/ayar.py"           # sır ve ayar isteyen her sarmalayıcının tek kapısı (calistir)
SUDO_KABUK = ("maestro-secret", "maestro-api", "maestro-gh", "maestro-git", "maestro-hafiza", "maestro-zabbix")
SAHTE_ADLAR = ("maestro-secret", "maestro-hafiza", "maestro-s3", "sudo", "maestro-kimlikli")


def python_mu(metin):
    return metin.startswith("#!") and "python" in metin.split("\n", 1)[0]


class MutlakYolMetni(unittest.TestCase):
    def test_bin_hicbir_yerde_adla_cagirmaz(self):
        """bin/ altındaki hiçbir komut maestro-secret'ı, maestro-kimlikli'yi ya da sudo'yu PATH'ten (adıyla) çağırmaz."""
        for ad in bin_dosyalari():
            metin = oku(os.path.join(BIN, ad))
            with self.subTest(ad):
                if python_mu(metin):
                    self.assertFalse(re.findall(r"""["'](maestro-secret|maestro-kimlikli|sudo|maestro-hafiza|maestro-s3)["']""", metin),
                                     "string sabiti olarak çıplak ad")
                else:
                    for s in kod_satirlari(metin):
                        self.assertFalse(re.search(r"(^|[\s;&|(])(maestro-secret|maestro-kimlikli|sudo)(\s|$)", s), s)

    def test_sarmalayicilar_mutlak_yolla(self):
        for ad in SECRET_KABUK:
            with self.subTest(ad):
                satirlar = [s for s in kod_satirlari(oku(os.path.join(BIN, ad))) if "ayar.py" in s]
                if ad == "maestro-claude-anahtar":                     # ayarı da okur: ayar.py bir işlevin içinden, yine mutlak yolla
                    self.assertEqual(satirlar, ['ayar() { /usr/bin/python3 -I %s "$@"; }' % AYAR_YOLU])
                else:
                    self.assertTrue([s for s in satirlar if "/usr/bin/python3 -I %s calistir " % AYAR_YOLU in s])
                for s in satirlar:
                    self.assertEqual(s.count("ayar.py"), s.count("/usr/bin/python3 -I %s " % AYAR_YOLU), s)
                self.assertNotIn("maestro-secret", "\n".join(kod_satirlari(oku(os.path.join(BIN, ad)))), "başvurular ops.env'den gelir")
        for ad in SUDO_KABUK:
            with self.subTest(ad):
                satirlar = [s for s in kod_satirlari(oku(os.path.join(BIN, ad))) if "sudo" in s]
                self.assertTrue(satirlar)
                for s in satirlar:
                    self.assertIn("exec %s -n %s " % (SUDO, KIMLIKLI_YOLU), s)
        for ad in SECRET_PYTHON:
            with self.subTest(ad):
                kaynak = oku(os.path.join(BIN, ad))
                if ad == "maestro-s3":                                 # profil başvuruları kendi dosyasından: ayar.SECRET (mutlak yol)
                    self.assertIn("[ayar.SECRET, \"run\"]", kaynak)
                else:
                    self.assertRegex(kaynak, r'\nAYAR = (?:\["/usr/bin/python3", "-I", )?"%s"' % re.escape(AYAR_YOLU), "modül sabiti")
        self.assertIn('\nSECRET = "%s" ' % SECRET, oku(os.path.join(BURA, "ayar.py")), "ayar.py maestro-secret'ı mutlak yolla çağırır")

    def test_kasa_yardimcisi_yalniz_gecitten(self):
        """~/.claude/bin'deki kasa yardımcılarını (infisical.mjs, api.mjs) maestro-kimlikli'den başka hiçbir kod çalıştırmaz: sırla başlatılan
        komutta kasanın kimliği yoktur, doğrudan çağıran komut "kimlik tanımlı değil" ile düşer."""
        for kok, _, adlar in os.walk(PI):
            if set(os.path.relpath(kok, PI).split(os.sep)) & {"static", "araclar", "__pycache__", "node_modules", "venv"}:
                continue                                               # araclar/: sahibin PC'sinde koşar
            for ad in adlar:
                yol = os.path.join(kok, ad)
                if yol == KIMLIKLI or ad.startswith("test_") or not (ad.endswith((".py", ".sh", ".mjs", ".service")) or "." not in ad):
                    continue
                with self.subTest(os.path.relpath(yol, PI)):
                    metin = oku(yol)
                    if ad.endswith(".py") or python_mu(metin):         # yalnız string sabitleri (belge metinleri hariç)
                        agac = ast.parse(metin)
                        belge = {id(d.body[0].value) for d in ast.walk(agac)
                                 if isinstance(d, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
                                 and d.body and isinstance(d.body[0], ast.Expr)}
                        parca = [d.value for d in ast.walk(agac)
                                 if isinstance(d, ast.Constant) and isinstance(d.value, str) and id(d) not in belge]
                    else:
                        parca = [s for s in kod_satirlari(metin) if not s.lstrip().startswith("//")]
                    self.assertFalse([p for p in parca if re.search(r"\.claude\W+bin\W+(?:infisical|api)\.mjs", p)])

    def test_kurulum_haritasi_hedefleri(self):
        """Mutlak yollar kurulum haritasının hedefleriyle aynı: bin/ → /usr/local/bin/, sbin/maestro-kimlikli → /usr/local/sbin/."""
        with open(os.path.join(PI, "kurulum-haritasi.json"), encoding="utf-8") as f:
            girdiler = json.load(f)["girdiler"]
        hedef = {g["kaynak"]: g["hedef"] for g in girdiler if g["depo"] == "maestro"}
        self.assertEqual(hedef["sunucu/pi/bin/"], "/usr/local/bin/")
        self.assertEqual(hedef["sunucu/pi/sbin/maestro-kimlikli"], KIMLIKLI_YOLU)
        for ad in ("maestro-secret", "maestro-hafiza", "maestro-s3"):
            self.assertNotIn("sunucu/pi/bin/" + ad, hedef, ad + " genel bin/ girdisiyle /usr/local/bin'e kurulur")


@unittest.skipUnless(POSIX_KABUK, "gerçek kabuk ve Python alt süreci POSIX içindir")
@unittest.skipIf(any(os.path.exists(y) for y in (SECRET, KIMLIKLI_YOLU, "/usr/local/bin/maestro-hafiza", "/usr/local/bin/maestro-s3")),
                 "kurulu kimlik zinciri var (Pi): gerçek yardımcı çalışırdı")
class MutlakYolKabuk(unittest.TestCase):
    """PATH'in başına konan sahte maestro-secret / maestro-hafiza / maestro-s3 / sudo hiç çalışmaz (çağrılırsa işaret bırakır)."""

    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="mutlak-yol-")
        self.addCleanup(shutil.rmtree, self.d, ignore_errors=True)
        self.sahte = os.path.join(self.d, "sahte")
        self.ev = os.path.join(self.d, "ev")
        os.makedirs(self.sahte)
        os.makedirs(self.ev)
        for ad in SAHTE_ADLAR:
            yol = os.path.join(self.sahte, ad)
            with open(yol, "w", encoding="utf-8", newline="\n") as f:
                f.write("#!/bin/sh\n: > '%s'\nexit 0\n" % os.path.join(self.d, "cagrildi-" + ad))
            os.chmod(yol, 0o755)

    def ortam(self):
        return {"PATH": "%s:/usr/bin:/bin" % self.sahte, "HOME": self.ev, "LC_ALL": "C.UTF-8", "PYTHONDONTWRITEBYTECODE": "1"}

    def cagrilanlar(self):
        return sorted(f for f in os.listdir(self.d) if f.startswith("cagrildi-"))

    def test_kabuk_sarmalayicilari(self):
        for ad, argv in SECRET_KABUK.items():
            with self.subTest(ad):
                r = subprocess.run([SH, os.path.join(BIN, ad)] + argv, capture_output=True, env=self.ortam(), cwd=self.d, timeout=30,
                                   stdin=subprocess.DEVNULL)
                self.assertNotEqual(r.returncode, 0, "kurulu maestro-secret yok: komut çalışamaz")
                self.assertEqual(self.cagrilanlar(), [], "PATH'teki sahte çalıştı")

    def test_python_sarmalayicilari(self):
        for ad, argv in SECRET_PYTHON.items():
            with self.subTest(ad):
                subprocess.run([sys.executable, os.path.join(BIN, ad)] + argv, capture_output=True, env=self.ortam(), cwd=self.d,
                               timeout=60, stdin=subprocess.DEVNULL)
                self.assertEqual(self.cagrilanlar(), [], "PATH'teki sahte çalıştı")


# ---------------------------------------------------------------------------------------------------------------- yol ortamdan gelmez
# Belirteç işleyen Python sarmalayıcılarında yardımcı / yorumlayıcı yolu taşıyan modül sabitleri: yalnız düz metinden (ve birbirinden)
# kurulur; çağrı (os.environ.get, os.getenv, shutil.which ...) ya da öznitelik (sys.executable) yok.
YOL_SABITLERI = {"AYAR", "HAFIZA", "PYTHON", "S3", "ISTEMCI", "ISTEMCI_YOLU", "ISTEMCI_DIZINI", "ORTAK_KIMLIK", "HAFIZA_ARA",
                 "ORTAK_ISTEMCI", "PROFILLER", "KABUK"}
# Ortamdan okunmasına izin verilen anahtarlar: belirteç ve sarılma işareti (yol değil).
ORTAM_IZINLI = {"ORTAK_TOKEN", "MAESTRO_MEDYA_SARILI"}
# Yalnız depodaki kopyada açık sınama kapıları (kurulu kopya /usr/ altında: okunmaz); kapının denetimi aynı işlevde durmalı.
SINAMA_KAPISI = re.compile(r"MAESTRO_(?:BUL_[A-Z_]+|NOT_(?!YEDEK$)[A-Z_]+)")      # MAESTRO_NOT_YEDEK ayardır (ayar.al)
# maestro-s3'ün iç kabuğu aws'i yalnız root'un yazdığı iki yerden çalıştırır.
S3_AWS = ["/usr/local/bin/aws", "/usr/bin/aws"]


def sabit_ifade_mi(dugum, adlar):
    if isinstance(dugum, ast.Constant) and isinstance(dugum.value, str):
        return True
    if isinstance(dugum, (ast.List, ast.Tuple)):
        return all(sabit_ifade_mi(e, adlar) for e in dugum.elts)
    if isinstance(dugum, ast.BinOp) and isinstance(dugum.op, ast.Add):
        return sabit_ifade_mi(dugum.left, adlar) and sabit_ifade_mi(dugum.right, adlar)
    return isinstance(dugum, ast.Name) and dugum.id in adlar


class YardimciYoluOrtamdanGelmez(unittest.TestCase):
    def agac(self, ad):
        return ast.parse(oku(os.path.join(BIN, ad)))

    def test_python_yol_sabitleri_duz_metin(self):
        for ad in SECRET_PYTHON:
            with self.subTest(ad):
                agac, goruldu = self.agac(ad), set()
                for d in agac.body:
                    if isinstance(d, ast.Assign):
                        hedefler = [t for t in d.targets if isinstance(t, (ast.Name, ast.Tuple))]
                        adlar = [n.id for t in hedefler for n in ([t] if isinstance(t, ast.Name) else t.elts) if isinstance(n, ast.Name)]
                        if set(adlar) & YOL_SABITLERI:
                            goruldu |= set(adlar)
                            self.assertTrue(sabit_ifade_mi(d.value, YOL_SABITLERI), "%s: %s düz metin değil" % (ad, adlar))
                self.assertLessEqual({"maestro-s3": {"PROFILLER", "KABUK"}, "maestro-not": {"AYAR", "ISTEMCI"}}.get(ad, {"AYAR", "PYTHON"}), goruldu)

    def test_python_sys_executable_ve_ortamdan_yol_yok(self):
        for ad in SECRET_PYTHON:
            with self.subTest(ad):
                agac = self.agac(ad)
                ust = {c: p for p in ast.walk(agac) for c in ast.iter_child_nodes(p)}
                kaynak = oku(os.path.join(BIN, ad))
                for n in ast.walk(agac):
                    if isinstance(n, ast.Attribute) and n.attr == "executable" and getattr(n.value, "id", "") == "sys":
                        self.fail("%s: sys.executable (PATH'ten bulunmuş yorumlayıcı olabilir)" % ad)
                    if isinstance(n, ast.Call):
                        f = ast.unparse(n.func)
                        if f in ("os.environ.get", "os.getenv", "shutil.which") or (f.endswith(".get") and "environ" in f):
                            anahtar = n.args[0].value if n.args and isinstance(n.args[0], ast.Constant) else None
                            self.assertIn(anahtar, ORTAM_IZINLI, "%s: ortamdan okunan %s" % (ad, ast.unparse(n)))
                    if isinstance(n, ast.Subscript) and ast.unparse(n.value) == "os.environ":
                        self.assertIn(getattr(n.slice, "value", None), ORTAM_IZINLI, "%s: %s" % (ad, ast.unparse(n)))
                    if isinstance(n, ast.Constant) and isinstance(n.value, str) and SINAMA_KAPISI.fullmatch(n.value):
                        islev = n
                        while islev in ust and not isinstance(islev, ast.FunctionDef):
                            islev = ust[islev]
                        self.assertIsInstance(islev, ast.FunctionDef, "%s: sınama kapısı %s işlev dışında" % (ad, n.value))
                        self.assertIn('.startswith("/usr/")', ast.get_source_segment(kaynak, islev),
                                      "%s: %s kurulu kopyada kapalı olmalı" % (ad, n.value))

    def test_kabuk_exec_komutu_duz_mutlak_yol(self):
        """Belirteç işleyen kabuk sarmalayıcılarında çalıştırılan her yardımcı düz mutlak yoldur ($ ile kurulmaz)."""
        for ad in list(SECRET_KABUK) + list(SUDO_KABUK):
            with self.subTest(ad):
                for s in kod_satirlari(oku(os.path.join(BIN, ad))):
                    for m in re.finditer(r"(?:^|[;)&|]\s*|\s)exec\s+(\S+)", s):
                        self.assertRegex(m.group(1), r"^/[\w/.-]+$", s)
        kabuk = next(ast.literal_eval(d.value) for d in self.agac("maestro-s3").body
                     if isinstance(d, ast.Assign) and d.targets[0].id == "KABUK")
        self.assertEqual(re.findall(r"exec (\S+)", kabuk), S3_AWS)
        self.assertNotIn("$HOME", kabuk, "program ev dizininden seçilmez")
        for ad in ("HOME=/nonexistent", "PYTHONPATH", "PYTHONHOME", "PYTHONNOUSERSITE=1", "AWS_CONFIG_FILE=/dev/null", "AWS_SHARED_CREDENTIALS_FILE=/dev/null"):
            self.assertIn(ad, kabuk, "ev dizinindeki ayar, takma ad ve paket okunmaz")


# ---------------------------------------------------------------------------------------------------------------- korunan klasörler (deny)
DENY_ARACLAR = ("Edit", "Write", "MultiEdit", "NotebookEdit")
DENY_YOLLAR = ("~/.local/bin/**", "//home/ubden/.local/bin/**", "~/.claude/bin/**", "//home/ubden/.claude/bin/**",
               "~/.claude/credentials/**", "//home/ubden/.claude/credentials/**", "~/.config/maestro/**", "//home/ubden/.config/maestro/**",
               "~/.yedek/**", "//home/ubden/.yedek/**", "//usr/local/**", "/usr/local/**", "//etc/maestro/**", "/etc/maestro/**")
EV, CALISMA = "/home/ubden", "/home/ubden/maestro"


def mutlak_desen(yol):
    """Claude Code yol kuralı → mutlak glob (~ ev dizini, // kök, / çalışma alanına göre); ** her derinlik."""
    if yol.startswith("~/"):
        return EV + yol[1:]
    if yol.startswith("//"):
        return yol[1:]
    return CALISMA + yol if yol.startswith("/") else CALISMA + "/" + yol


def desen_eslesir(desen, yol):
    return re.fullmatch(re.escape(mutlak_desen(desen)).replace(r"\*\*", ".*").replace(r"\*", "[^/]*"), yol) is not None


class KorunanKlasorDeny(unittest.TestCase):
    def setUp(self):
        with open(AYAR, encoding="utf-8") as f:
            self.izin = json.load(f)["permissions"]

    def test_her_arac_her_yol_deny(self):
        deny = self.izin["deny"]
        for y in DENY_YOLLAR:
            for a in DENY_ARACLAR:
                self.assertIn("%s(%s)" % (a, y), deny)
        self.assertEqual(len(deny), len(set(deny)), "deny'da yinelenen satır yok")
        for a in DENY_ARACLAR:
            self.assertFalse([s for s in self.izin["allow"] + self.izin["ask"] if s.startswith(a + "(") and
                              any(k in s for k in (".local/bin", ".claude/bin", ".claude/credentials", ".config/maestro", ".yedek",
                                                   "/usr/local", "/etc/maestro"))], a)

    def test_korunan_yollar_reddedilir_calisma_alani_acik(self):
        yazma = [s[s.index("(") + 1:-1] for s in self.izin["deny"] if s.startswith("Write(")]
        for yol in ("/home/ubden/.local/bin/maestro-secret", "/home/ubden/.local/bin/python3", "/home/ubden/.claude/bin/infisical.mjs",
                    "/home/ubden/.claude/credentials/services.json", "/home/ubden/.config/maestro/claude.env", "/home/ubden/.yedek/x/y",
                    "/usr/local/bin/maestro-secret", "/usr/local/sbin/maestro-kimlikli", "/usr/local/lib/maestro/rutin.py",
                    "/etc/maestro/ops.env"):
            with self.subTest(yol):
                self.assertTrue(any(desen_eslesir(d, yol) for d in yazma), "reddedilmeli: " + yol)
        for yol in ("/home/ubden/maestro/gecici/a.json", "/home/ubden/maestro/hafiza/x.md", "/home/ubden/maestro/gelen/a.png",
                    "/home/ubden/maestro/raporlar/r.md", "/home/ubden/maestro/.local/bin-notlari.md", "/home/ubden/.local/share/x",
                    "/home/ubden/maestro/usr/localx", "/tmp/x"):
            with self.subTest(yol):
                self.assertFalse(any(desen_eslesir(d, yol) for d in yazma), "açık kalmalı: " + yol)
        for s in ("Write(hafiza/**)", "Edit(hafiza/**)", "Write(raporlar/**)", "Write(gecici/**)", "Edit(gecici/**)", "Edit(raporlar/beceri/**)"):
            self.assertIn(s, self.izin["allow"], "çalışma alanının meşru yazmaları değişmedi")


if __name__ == "__main__":
    unittest.main(verbosity=2)
