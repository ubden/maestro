# -*- coding: utf-8 -*-
"""guncelle.py (maestro-guncelle) sınamaları. Gerçek git, sudo, systemctl ve panel yok: sahte dünya (geçici klasörde "uzak" depolar,
Pi kökü, sahte saat, sahte komut çalıştırıcı ve /saglik). Ağa çıkan git (maestro-git) ile yerel git ayrı sahtelenir.
Çalıştırma: python -m unittest test_guncelle -v (sunucu/pi/lib içinde)."""
import contextlib
import errno
import hashlib
import io
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import guncelle as g  # noqa: E402

EV = "/home/ubden"
DEPO_KOKU = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", ".."))

HARITA = {"girdiler": [
    {"depo": "maestro", "kaynak": "sunucu/pi/panel/", "hedef": "~/maestro-panel/", "sahip": "ubden", "kip": "0644",
     "yeniden_baslat": "maestro-panel", "emin": True},
    {"depo": "maestro", "kaynak": "sunucu/pi/slack/slack.py", "hedef": "~/maestro-slack/slack.py", "sahip": "ubden", "kip": "0644",
     "yeniden_baslat": "maestro-slack", "emin": True},
    {"depo": "maestro", "kaynak": "sunucu/pi/bin/", "hedef": "/usr/local/bin/", "sahip": "root", "kip": "0755", "yeniden_baslat": "", "emin": True,
     "calistirilabilir": True},
    {"depo": "maestro", "kaynak": "sunucu/pi/lib/", "hedef": "/usr/local/lib/maestro/", "sahip": "root", "kip": "0644", "yeniden_baslat": "",
     "emin": True, "haric": ["sunucu/pi/lib/test_*.py"]},
    {"depo": "maestro", "kaynak": "sunucu/pi/systemd/kullanici/", "hedef": "~/.config/systemd/user/", "sahip": "ubden", "kip": "0644",
     "yeniden_baslat": "", "emin": True},
    {"depo": "maestro", "kaynak": "sunucu/pi/muzik/", "hedef": "~/araclar/muzik/", "sahip": "ubden", "kip": "0644", "yeniden_baslat": "",
     "emin": False},
    {"depo": "maestro", "kaynak": "sunucu/pi/olmayan/", "hedef": "~/maestro-uyan/olmayan/", "sahip": "ubden", "kip": "0644", "yeniden_baslat": "",
     "emin": True},
]}
OZEL = "ozel-depo"                       # güven dosyasında tanımlı özel ek depo (uydurma ad)
OZEL_HARITA = {"girdiler": [
    {"depo": OZEL, "kaynak": "ortak/istemci/maestro-*", "hedef": "/usr/local/lib/maestro/ortak/", "sahip": "root", "kip": "0755",
     "yeniden_baslat": "", "emin": True},
]}
# Yapıca geçerli, kimsenin olmayan örnek açık anahtar (32 sıfır bayt)
ORNEK_IMZACI = 'maestro-surum namespaces="git" ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAI%s\n' % ("A" * 43)
URL = {"maestro": g.ACIK_URL, OZEL: "https://github.com/ornek/ozel-depo"}

DEPO_MAESTRO = {
    "sunucu/pi/panel/panel.py": "panel v1\n",
    "sunucu/pi/panel/static/app.js": "app v1\n",
    "sunucu/pi/slack/slack.py": "slack v1\n",
    "sunucu/pi/bin/maestro-x": "#!/bin/sh\necho x\n",
    "sunucu/pi/lib/modul.py": "modul v1\n",
    "sunucu/pi/lib/test_modul.py": "sinama\n",
    "sunucu/pi/systemd/kullanici/maestro-y.service": "[Service]\n",
    "sunucu/pi/systemd/kullanici/maestro-y.timer": "[Timer]\n",
    "sunucu/pi/muzik/sakin.py": "muzik\n",
    "sunucu/pi/kurulum-haritasi.json": json.dumps(HARITA),
}
DEPO_OZEL = {
    "maestro/kurulum-haritasi.json": json.dumps(OZEL_HARITA),
    "ortak/istemci/maestro-defter": "defter v1\n",
    "ortak/istemci/engine-yukle": "engine\n",
    "ortak/BENIOKU.md": "x\n",
    "baska/BENIOKU.md": "x\n",
}


def yaz(yol, metin):
    os.makedirs(os.path.dirname(yol), exist_ok=True)
    with open(yol, "w", encoding="utf-8", newline="\n") as f:
        f.write(metin)


def oku(yol):
    with open(yol, encoding="utf-8") as f:
        return f.read()


def ozet(metin):
    return hashlib.sha256(metin.encode("utf-8")).hexdigest()


def sha(ad, n):
    return "%s%06d%s" % (ad[0], n, "a" * 33)


def bag_olur_mu():
    d = tempfile.mkdtemp(prefix="bag-")
    try:
        os.symlink(os.path.join(d, "yok"), os.path.join(d, "bag"))
        return True
    except (OSError, NotImplementedError, AttributeError):
        return False
    finally:
        shutil.rmtree(d, ignore_errors=True)


BAG = bag_olur_mu()


def guven_metni(imza="kapali", kimlikli=True, depolar=("maestro", OZEL), **ek):
    return json.dumps(dict({"surum": 1, "depolar": {a: {"url": URL[a], "imza": imza, "kimlikli": kimlikli} for a in depolar}}, **ek))


def yalin(argv):
    """Her yerel git çağrısının başındaki değişmez güvenlik seçenekleri (guncelle.YEREL_ONEK) olmadan argüman listesi."""
    onek = ["git"] + list(g.YEREL_ONEK)
    return ["git"] + list(argv[len(onek):]) if list(argv[:len(onek)]) == onek else list(argv)


class Dunya:
    """Sahte dış dünya: maestro-git (imza denetimi kapalı iki biçim: clone --quiet --depth 1 --sparse, -C pull --ff-only --quiet), yerel
    git (ls-files, sparse-checkout, config, status, rev-parse, cat-file, log, diff; sığ klonda klondan önceki commitler yok), sudo (komutu
    doğrudan çalıştırır), systemctl (birim durumları), /saglik, saat."""

    def __init__(self, kok):
        self.kok = kok
        self.uzak = {"maestro": os.path.join(kok, "uzak", "maestro"), OZEL: os.path.join(kok, "uzak", OZEL)}
        self.pi = os.path.join(kok, "pi")
        os.makedirs(self.pi)
        self.an = 1798000000.0
        self.cagrilar = []
        self.ag = []                        # bütün maestro-git çağrıları (sınama boyunca)
        self.birimler = {}                  # (kapsam, ad) -> durum
        self.cokecek = set()                # yeniden başlatılınca "failed" olan birimler
        self.cokme = None                   # işlev(ad) -> True: o an diskteki dosyalarla yeniden başlatılınca "failed"
        self.saglik_yok = False             # panel çalışıyor ama /saglik yanıt vermiyor
        self.ilk = {}                       # klon yolu -> klonlandığı commit (sığ: öncesi yok)
        self.mesgul_kadar = 0.0             # panel bu ana dek meşgul
        self.baslatma_siniri = False        # True: restart'ı "failed" biten birim başlatma sınırına takılır (StartLimitBurst);
        self.sinirda = set()                # sınırdaki birime restart reddedilir, reset-failed sınırı kaldırır
        self.reset = []                     # reset-failed çağrıları (birim adı)
        self.commit = {"maestro": 1, OZEL: 1}
        self.gunluk = {"maestro": [], OZEL: []}                # [(no, depo yolu, ileti)]
        self.icerik = {}                    # klon yolu -> {depo yolu: metin} (HEAD commit'inin bütün dosyaları; seyrek kapsam dışı da)
        self.izlenen, self.seyrek, self.bas = {}, {}, {}       # klon yolu -> izlenen dosyalar / seyrek kapsam (None: tam) / commit no
        self.git_hata = False
        self.etiket = "v0.7.24"             # git describe'ın vereceği en yakın sürüm etiketi (None: etiket yok)
        self.install_hata = None            # bu hedef yolunu içeren install başarısız
        self.install_kanca = None           # install'dan hemen önce çağrılır (hedef yolu)
        self.bozuk = None                   # bu adı içeren ilk install yanlış içerik yazar
        self.bos = 10 ** 12
        self.slack_cagri = []
        self.tel_cagri = []
        for ad, dosyalar in (("maestro", DEPO_MAESTRO), (OZEL, DEPO_OZEL)):
            for rel, metin in dosyalar.items():
                yaz(os.path.join(self.uzak[ad], rel), metin)
        yaz(self.fs(g.GUVEN_DOSYASI), guven_metni())

    # --- yardımcılar
    def fs(self, yol):
        return self.pi + yol

    def uzak_yaz(self, rel, metin, depo="maestro", ileti=None):
        yaz(os.path.join(self.uzak[depo], rel), metin)
        self.commit[depo] += 1
        self.gunluk[depo].append((self.commit[depo], rel, ileti or "degisti: " + rel))

    def uyu(self, sn):
        self.an += sn

    def simdi(self):
        return self.an

    def restartlar(self):
        return [c[-1] for c in self.cagrilar if "systemctl" in c and "restart" in c]

    # --- sahte dış dünya
    def slack(self, yontem, yuk):
        self.slack_cagri.append(yontem)
        return {"ok": True, "kanal": "D1", "ts": "1.%d" % len(self.slack_cagri)}

    def tel(self, baslik, metin):
        self.tel_cagri.append(baslik)
        return True

    def http(self, url, zaman_asimi=5.0):
        if self.birimler.get(("kullanici", "maestro-panel")) != "active":
            return 0, None, "ConnectionRefusedError"
        if self.saglik_yok:
            return 0, None, "timed out"
        mesgul = self.an < self.mesgul_kadar
        j = {"ok": True, "neden": [], "claude": {"mesgul": mesgul}, "kuyruk": 1 if mesgul else 0, "bekleyen_kart": 0, "arkaplan": 0}
        return 200, j, None

    def calistir(self, argv, zaman_asimi=30, girdi=None):
        argv = yalin(argv)
        self.cagrilar.append(list(argv))
        if argv[0] == "sudo":
            argv = argv[1:]
        a = argv[0]
        if a == "maestro-git":
            self.ag.append(list(argv))
            return self._git_ag(argv[1:])
        if a == "git":
            return self._git(argv[1:])
        if a == "systemctl":
            return self._systemctl(argv[1:])
        if a == "install":
            src, dst, kip = argv[-2], argv[-1], argv[argv.index("-m") + 1]
            if self.install_kanca:
                self.install_kanca(dst)
            if self.install_hata and self.install_hata in dst.replace("\\", "/"):
                return 1, "", "install: yazılamadı"
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            if self.bozuk and self.bozuk in dst:
                self.bozuk = None
                yaz(dst, "BOZUK\n")
            else:
                shutil.copyfile(src, dst)
            os.chmod(dst, int(kip, 8))
            return 0, "", ""
        if a == "mv":
            os.makedirs(os.path.dirname(argv[-1]), exist_ok=True)
            os.replace(argv[-2], argv[-1])
            return 0, "", ""
        if a == "cp":
            shutil.copy2(argv[-2], argv[-1])
            return 0, "", ""
        if a == "ln":
            if os.path.lexists(argv[-1]):
                os.remove(argv[-1])
            os.symlink(argv[-2], argv[-1])
            return 0, "", ""
        if a == "rm":
            for p in argv[1:]:
                if not p.startswith("-") and os.path.lexists(p):
                    os.remove(p)
            return 0, "", ""
        if a == "chmod":
            os.chmod(argv[-1], int(argv[-2], 8))
            return 0, "", ""
        if a == "chown":
            return 0, "", ""
        return 127, "", "bilinmeyen komut: %s" % a

    def _ad(self, yol):
        return os.path.basename(yol.rstrip("/\\"))

    def _esitle(self, yol):
        """Çalışma kopyasını uzaktaki (o anki commit) hâle getirir; izlenmeyen dosyalara dokunmaz (git gibi)."""
        ad = self._ad(yol)
        for rel in self.izlenen.get(yol, ()):
            p = os.path.join(yol, rel)
            if os.path.lexists(p):
                os.remove(p)
        izlenen = set()
        for kok, _, dosyalar in os.walk(self.uzak[ad]):
            for f in dosyalar:
                izlenen.add(os.path.relpath(os.path.join(kok, f), self.uzak[ad]).replace(os.sep, "/"))
        self.izlenen[yol] = izlenen
        self.icerik[yol] = {rel: oku(os.path.join(self.uzak[ad], rel)) for rel in izlenen}
        kapsam = self.seyrek.get(yol)
        for rel in izlenen:
            if kapsam is None or "/" not in rel or any(rel.startswith(k.rstrip("/") + "/") for k in kapsam):
                os.makedirs(os.path.dirname(os.path.join(yol, rel)), exist_ok=True)
                shutil.copy2(os.path.join(self.uzak[ad], rel), os.path.join(yol, rel))

    def _git_ag(self, a):
        if self.git_hata:
            return 128, "", "fatal: unable to access"
        if len(a) == 7 and a[:5] == ["clone", "--quiet", "--depth", "1", "--sparse"]:
            url, yol = a[5], a[6]
            ad = [k for k, v in URL.items() if v == url][0]
            os.makedirs(os.path.join(yol, ".git"))
            self.seyrek[yol], self.bas[yol] = [], self.commit[ad]          # --sparse: yalnız üst düzey dosyalar
            self.ilk[yol] = self.commit[ad]                                # --depth 1: yalnız bu commit
            self._esitle(yol)
            return 0, "", ""
        if len(a) == 5 and a[0] == "-C" and a[2:] == ["pull", "--ff-only", "--quiet"]:
            self.bas[a[1]] = self.commit[self._ad(a[1])]
            self._esitle(a[1])
            return 0, "", ""
        return 2, "", "maestro-git: desteklenmeyen çağrı"

    def _git(self, a):
        if a[0] != "-C":
            return 1, "", "bilinmeyen git"
        yol, alt, r = a[1], a[2], a[3:]
        ad = self._ad(yol)
        if alt == "ls-files" and r == ["-z"]:
            return 0, "".join(x + "\0" for x in sorted(self.izlenen[yol])), ""
        if alt == "sparse-checkout":
            self.seyrek[yol] = None if r == ["disable"] else r[1:]
            self._esitle(yol)
            return 0, "", ""
        if alt == "config" and r == ["--get", "core.sparseCheckout"]:
            return 0, "true\n" if self.seyrek.get(yol) is not None else "false\n", ""
        if alt == "config" and r == ["--local", "--get-all", "remote.origin.url"]:
            return 0, URL[ad] + "\n", ""
        if alt == "config" and r == ["--local", "--name-only", "--list", "-z"]:
            return 0, "core.bare\0remote.origin.url\0remote.origin.fetch\0branch.main.remote\0branch.main.merge\0", ""
        if alt == "status" and r == ["--porcelain", "--untracked-files=no"]:
            return 0, "", ""
        if alt == "cat-file" and r[0] == "blob":
            commit, rel = r[1].split(":", 1)
            if commit != sha(ad, self.bas[yol]) or rel not in self.icerik[yol]:
                return 128, "", "fatal: path does not exist"
            return 0, self.icerik[yol][rel], ""
        if alt == "symbolic-ref":
            return 0, "main\n", ""
        if alt == "describe":
            return (0, self.etiket + "\n", "") if self.etiket else (128, "", "fatal: No names found")
        if alt == "rev-parse" and r == ["HEAD"]:
            return 0, sha(ad, self.bas[yol]) + "\n", ""
        if alt == "cat-file" and r[0] == "-e":
            n = int(r[1][1:7])
            return (0, "", "") if self.ilk.get(yol, 1) <= n <= self.bas[yol] else (128, "", "fatal: Not a valid object name")
        if alt in ("log", "diff"):
            ayrac = r.index("--")
            yollar = r[ayrac + 1:]
            arg = [x for x in r[:ayrac] if not x.startswith("-") and not x.isdigit()]
            uclar = arg[0].split("..") if alt == "log" else arg[:2]
            try:
                eski, yeni = (int(x[1:7]) for x in uclar)
            except ValueError:
                return 128, "", "fatal: bad revision"
            sec = [(n, rel, ileti) for n, rel, ileti in self.gunluk[ad] if eski < n <= yeni
                   and any(rel == p or rel.startswith(p.rstrip("/") + "/") for p in yollar)]
            if alt == "log":
                sinir = int(r[r.index("-n") + 1]) if "-n" in r else len(sec)
                return 0, "".join("%s %s\n" % (sha(ad, n)[:7], ileti) for n, _, ileti in list(reversed(sec))[:sinir]), ""
            n = len({rel for _, rel, _ in sec})
            return 0, (" %d files changed, %d insertions(+)\n" % (n, n)) if n else "", ""
        return 1, "", "bilinmeyen git"

    def _systemctl(self, a):
        kapsam = "kullanici" if a and a[0] == "--user" else "sistem"
        a = a[1:] if kapsam == "kullanici" else a
        if a[0] == "daemon-reload":
            return 0, "", ""
        b = (kapsam, a[1])
        if a[0] == "is-active":
            d = self.birimler.get(b, "inactive")
            return (0 if d == "active" else 3), d + "\n", ""
        if a[0] == "reset-failed":
            self.reset.append(a[1])
            self.sinirda.discard((kapsam, a[1][:-len(".service")] if a[1].endswith(".service") else a[1]))
            return 0, "", ""
        if a[0] == "restart":
            if b in self.sinirda:              # systemd: "start of the service was attempted too often" (start-limit-hit)
                return 1, "", "Job for %s.service failed because start of the service was attempted too often." % a[1]
            self.birimler[b] = "failed" if a[1] in self.cokecek or (self.cokme and self.cokme(a[1])) else "active"
            if self.baslatma_siniri and self.birimler[b] == "failed":
                self.sinirda.add(b)            # çöküş döngüsü (Restart=always) sağlık beklemesi içinde sınırı doldurdu
            return 0, "", ""
        return 1, "", "bilinmeyen systemctl"


class Temel(unittest.TestCase):
    def setUp(self):
        self.gecici = tempfile.mkdtemp(prefix="guncelle-")
        self.d = Dunya(self.gecici)
        self.kendi = []
        self.ic_birimler = set()
        self.kimlik = {"root": (0, 0), "ubden": (1000, 1000)}
        self.kip_denetle = False

    def tearDown(self):
        shutil.rmtree(self.gecici, ignore_errors=True)

    def ortam(self):
        d = self.d
        self.cikti = io.StringIO()
        return g.Ortam(ev=EV, kok=d.pi, calistir=d.calistir, http=d.http, simdi=d.simdi, uyu=d.uyu, cikis=self.cikti,
                       git=["maestro-git"], git_yerel=["git"], sudo=["sudo"], systemctl=["systemctl"],
                       slack=d.slack, telefon=d.tel, kendi=[d.fs(x) for x in self.kendi], ic_birimler=self.ic_birimler,
                       bos_yer=lambda yol: d.bos, kimlik=self.kimlik, kip_denetle=self.kip_denetle)

    def calis(self, *argv):
        self.d.cagrilar = []
        kod = g.ana(list(argv), self.ortam())
        self.d.an += 2
        return kod, self.cikti.getvalue()

    def kurulu_yap(self, taban=True):
        """Pi'yi depoyla aynı yapar (sınamanın başlangıç durumu; kipler haritadaki gibi), ~/depolar klonlarıyla birlikte.
        taban: durum dosyasında taban kaydı (araçla kurulmuş gibi); False: elle kurulmuş Pi (ilk çalıştırma)."""
        h = g.hazirla(self.ortam(), {})
        for x in h["ogeler"]:
            yaz(self.d.fs(x["hedef"]), oku(x["kaynak_fs"]))
            os.chmod(self.d.fs(x["hedef"]), int(x["kip"], 8))
        if taban:
            yaz(self.d.fs(EV + "/.local/state/maestro/guncelle.json"),
                json.dumps({"taban": {x["hedef"]: x["yeni_ozet"] for x in h["ogeler"]}}))
        return h

    def durum(self):
        yol = self.d.fs(EV + "/.local/state/maestro/guncelle.json")
        return json.loads(oku(yol)) if os.path.exists(yol) else {}

    def yedek_kok(self):
        return self.d.fs(EV + "/.yedek/guncelle")

    def calistirmalar(self):
        k = self.yedek_kok()
        return sorted(x for x in os.listdir(k) if g.CALISTIRMA_RE.match(x)) if os.path.isdir(k) else []

    def kayit(self, run):
        return json.loads(oku(os.path.join(self.yedek_kok(), run, "kayit.json")))

    def pi_dosyalari(self):
        """Kurulu dosyalar (yerel kopyalar, yedekler, durum dizini ve güven dosyaları dışında): yol → (içerik, kip)."""
        s, guven = {}, [os.path.normpath(self.d.fs(x)) for x in (g.GUVEN_DOSYASI, g.IMZACILAR)]
        for kok, dizinler, dosyalar in os.walk(self.d.pi):
            dizinler[:] = [x for x in dizinler if x not in ("depolar", ".yedek", ".local")]
            for f in dosyalar:
                p = os.path.join(kok, f)
                if os.path.normpath(p) not in guven:
                    s[p] = (oku(p), os.lstat(p).st_mode)
        return s

    def bekleyen(self):
        return [(e.get("calistirma"), e.get("birimler")) for e in self.durum().get("bekleyen", [])]


class HaritaSinamasi(unittest.TestCase):
    def test_girdi_bicimleri(self):
        dosyalar = ["a/b/c.py", "a/b/d/e.py", "a/b/test_x.py", "a/f.txt", "o/i/maestro-x", "o/i/engine"]
        klasor = {"depo": "maestro", "kaynak": "a/b/", "hedef": "/h/", "haric": ["a/b/test_*.py"]}
        self.assertEqual(g.girdi_ac(klasor, dosyalar), [("a/b/c.py", "/h/c.py"), ("a/b/d/e.py", "/h/d/e.py")])
        self.assertEqual(g.girdi_ac({"kaynak": "a/b", "hedef": "/h"}, dosyalar)[0], ("a/b/c.py", "/h/c.py"))
        self.assertEqual(g.girdi_ac({"kaynak": "o/i/maestro-*", "hedef": "/z/"}, dosyalar), [("o/i/maestro-x", "/z/maestro-x")])
        self.assertEqual(g.girdi_ac({"kaynak": "a/**/*.py", "hedef": "/z"}, dosyalar),
                         [("a/b/c.py", "/z/b/c.py"), ("a/b/d/e.py", "/z/b/d/e.py"), ("a/b/test_x.py", "/z/b/test_x.py")])
        self.assertEqual(g.girdi_ac({"kaynak": "a/f.txt", "hedef": "/y/"}, dosyalar), [("a/f.txt", "/y/f.txt")])
        self.assertEqual(g.girdi_ac({"kaynak": "a/f.txt", "hedef": "/y/g.txt"}, dosyalar), [("a/f.txt", "/y/g.txt")])

    def test_ilk_eslesen_kazanir_ve_fazladan(self):
        h = [dict(depo="maestro", kaynak="a/b/c.py", hedef="/usr/local/lib/maestro/c.py", sahip="root", kip="644", yeniden_baslat="p", emin=True),
             dict(depo="maestro", kaynak="a/", hedef="~/maestro-panel/", sahip="ubden", kip="0644", yeniden_baslat="", emin=True),
             dict(depo="maestro", kaynak="yok/", hedef="~/maestro-uyan/yok/", sahip="ubden", kip="0644", yeniden_baslat="", emin=False)]
        ogeler, fazladan = g.plan_kur(h, {"maestro": ["a/b/c.py", "a/d.py"]}, EV)
        self.assertEqual([(x["kaynak"], x["hedef"], x["kip"], x["yeniden"]) for x in ogeler],
                         [("a/b/c.py", "/usr/local/lib/maestro/c.py", "0644", ["p"]), ("a/d.py", EV + "/maestro-panel/d.py", "0644", [])])
        self.assertEqual([x["kaynak"] for x in fazladan], ["yok/"])

    def test_ayni_hedef_hata(self):
        h = [dict(depo="maestro", kaynak="maestro-a", hedef="/usr/local/bin/maestro-a", sahip="root", kip="0644", yeniden_baslat="", emin=True),
             dict(depo="maestro", kaynak="b/maestro-a", hedef="/usr/local/bin/", sahip="root", kip="0644", yeniden_baslat="", emin=True)]
        with self.assertRaisesRegex(g.GuncelleHatasi, "aynı hedefe"):
            g.plan_kur(h, {"maestro": ["maestro-a", "b/maestro-a"]}, EV)

    def test_bicim_denetimi(self):
        self.assertTrue(g.harita_denetle([{"depo": "baska", "kaynak": "/a", "hedef": "rel", "sahip": "x", "kip": "rw", "emin": "evet",
                                           "yeniden_baslat": ["a b"]}]))
        self.assertEqual(g.seyrek_klasorler(HARITA["girdiler"] + OZEL_HARITA["girdiler"], OZEL), ["ortak/istemci"])

    def test_harita_yalniz_kendi_deposunu_anlatir(self):
        """Eski kod "depo" alanını zorunlu tutar (kendini yükseltme sırasında yeni haritayı o okur); yeni kodda yazılması isteğe bağlı,
        yazılırsa kendi deposu olmalı."""
        g_ = {"kaynak": "a", "hedef": "/usr/local/bin/maestro-a", "sahip": "root", "kip": "0755", "yeniden_baslat": "", "emin": True}
        self.assertEqual(g.harita_denetle([g_]), [])
        self.assertEqual(g.harita_denetle([dict(g_, depo="maestro")]), [])
        self.assertEqual(g.harita_denetle([dict(g_, depo=OZEL)], OZEL), [])
        for h in (g.harita_denetle([dict(g_, depo=OZEL)]), g.harita_denetle([dict(g_, depo="maestro")], OZEL)):
            self.assertIn("bir harita yalnız kendi deposunu anlatır", " ".join(h))
        self.assertEqual(g.harita_coz(json.dumps({"girdiler": [g_]}), "x", OZEL)[0]["depo"], OZEL)

    def test_ustte_alani(self):
        g_ = {"kaynak": "a", "hedef": "/usr/local/bin/maestro-a", "sahip": "root", "kip": "0755", "yeniden_baslat": "", "emin": True}
        self.assertEqual(g.harita_denetle([dict(g_, ustte=True)], OZEL), [])
        self.assertIn("ustte true/false", " ".join(g.harita_denetle([dict(g_, ustte="evet")], OZEL)))
        for v in (True, False):                                              # açık haritada alanın kendisi hata
            self.assertIn("ustte yalnız özel deponun haritasında", " ".join(g.harita_denetle([dict(g_, ustte=v)])))

    def test_ustte_plani(self):
        def girdi(depo, kaynak, hedef, **ek):
            return dict({"depo": depo, "kaynak": kaynak, "hedef": hedef, "sahip": "ubden", "kip": "0644", "yeniden_baslat": "", "emin": True}, **ek)
        h1 = "~/maestro/.claude/skills/"
        acik = girdi("maestro", "beceri/", h1)
        dosyalar = {"maestro": ["beceri/a.md", "beceri/b.md"], OZEL: ["ek/a.md", "ek/c.md", "ek2/a.md"]}
        with self.assertRaisesRegex(g.GuncelleHatasi, "aynı hedefe gidiyor: .*a.md.*maestro:beceri/a.md ve %s:ek/a.md" % OZEL):
            g.plan_kur([acik, girdi(OZEL, "ek/", h1)], dosyalar, EV)         # işaret yok: bugünkü gibi hata
        ogeler, _ = g.plan_kur([acik, girdi(OZEL, "ek/", h1, ustte=True, kip="0600")], dosyalar, EV)
        self.assertEqual([(x["depo"], x["kaynak"], x["kip"], x.get("ustte")) for x in ogeler],
                         [("maestro", "beceri/b.md", "0644", None), (OZEL, "ek/a.md", "0600", "maestro:beceri/a.md"),
                          (OZEL, "ek/c.md", "0600", None)])
        with self.assertRaisesRegex(g.GuncelleHatasi, "aynı hedefe"):         # işaret aynı deponun iki dosyasını ezmeye yetmez
            g.plan_kur([girdi(OZEL, "ek/", h1, ustte=True), girdi(OZEL, "ek2/", h1, ustte=True)], dosyalar, EV)
        with self.assertRaisesRegex(g.GuncelleHatasi, "grubun .kimlik."):
            g.plan_kur([dict(acik, grup="kimlik"), girdi(OZEL, "ek/", h1, ustte=True)], dosyalar, EV)

    def test_guven_siniri(self):
        def girdi(hedef, emin=True, sahip="root"):
            return {"depo": "maestro", "kaynak": "a", "hedef": hedef, "sahip": sahip, "kip": "0644", "yeniden_baslat": "", "emin": emin}
        for hedef in ("/etc/sudoers.d/x", "/etc/sudoers", "~/maestro/hafiza/", "~/maestro/hafiza/x.md", "/etc/maestro/ops.env",
                      "~/.ssh/authorized_keys", "~/.local/state/maestro/guncelle.json", "~/.yedek/x", "~/depolar/maestro/x",
                      "~/maestro-panel/ops.env", "/home/ubden/maestro-panel/x", "/etc/systemd/system/x.service", "~/maestro/",
                      "~/.local/bin/baska", "/opt/x", "/usr/local/binx/y", "/etc/cron.d/x"):
            with self.subTest(hedef):
                self.assertTrue(g.harita_denetle([girdi(hedef)]), hedef)
        for hedef, emin, sahip in (("/usr/local/bin/", True, "root"), ("/usr/local/lib/maestro/ortak/", True, "root"),
                                   ("~/maestro/CLAUDE.md", True, "ubden"), ("~/maestro/.claude/", True, "ubden"),
                                   ("/etc/systemd/system/maestro-yedek.timer", False, "root"),
                                   ("~/.claude/credentials/services.json", False, "ubden"),
                                   ("~/.local/bin/maestro-claude-anahtar", True, "ubden"), ("~/.config/systemd/user/", True, "ubden")):
            with self.subTest(hedef):
                self.assertEqual(g.harita_denetle([girdi(hedef, emin, sahip)]), [])
        with self.assertRaisesRegex(g.GuncelleHatasi, "izinli"):          # tek dosya önekinin altına açılan klasör girdisi
            g.plan_kur([dict(girdi("~/maestro/CLAUDE.md"), kaynak="a/")], {"maestro": ["a/x"]}, EV)
        with self.assertRaisesRegex(g.GuncelleHatasi, "env"):
            g.plan_kur([dict(girdi("~/maestro-panel/"), kaynak="a/")], {"maestro": ["a/ops.env"]}, EV)
        asil = g.IZINLI                                                    # izinli liste ileride genişlese de yasaklar geçerli
        g.IZINLI = asil + (("~/", "ubden", None, False), ("/etc/", "root", None, False))
        try:
            for hedef in ("~/maestro/hafiza/x.md", "~/.ssh/config", "/etc/maestro/x", "/etc/sudoers.d/x", "~/.yedek/x", "~/.local/state/x"):
                with self.subTest(hedef):
                    self.assertIn("yasak", g.izin_sorunu(hedef, True))
        finally:
            g.IZINLI = asil

    def test_bin_yalniz_calistirilabilir_ve_yedek_adlari_alinmaz(self):
        h = [{"depo": "maestro", "kaynak": "sunucu/pi/bin/", "hedef": "~/maestro/bin/", "sahip": "ubden", "kip": "0755", "yeniden_baslat": "",
              "emin": True, "calistirilabilir": True}]
        o, _ = g.plan_kur(h, {"maestro": ["sunucu/pi/bin/maestro-a", "sunucu/pi/bin/BENIOKU.md", "sunucu/pi/bin/maestro-a.yedek-1",
                                          "sunucu/pi/bin/kur.ps1", "sunucu/pi/bin/alt/x", "sunucu/pi/bin/b.sh", "sunucu/pi/bin/c.py",
                                          "sunucu/pi/bin/d.mjs", "sunucu/pi/bin/e.guncelle-yeni"]}, EV)
        self.assertEqual([x["hedef"] for x in o], [EV + "/maestro/bin/" + a for a in ("maestro-a", "b.sh", "c.py", "d.mjs")])
        with self.assertRaisesRegex(g.GuncelleHatasi, "izinli ad"):           # root sahipli /usr/local/bin/: yalnız maestro-*
            g.plan_kur([dict(h[0], hedef="/usr/local/bin/", sahip="root")], {"maestro": ["sunucu/pi/bin/b.sh"]}, EV)
        h2 = [dict(h[0], calistirilabilir=False, kaynak="a/", hedef="~/maestro-panel/", sahip="ubden")]
        o, _ = g.plan_kur(h2, {"maestro": ["a/p.py", "a/p.py.orig", "a/q.md.yedek-2", "a/r.bak", "a/s.eski", "a/t.onceki", "a/alt/u.py"]}, EV)
        self.assertEqual([x["kaynak"] for x in o], ["a/p.py", "a/alt/u.py"])


class GercekHarita(unittest.TestCase):
    """Depodaki gerçek sunucu/pi/kurulum-haritasi.json: biçim, güven sınırı, depoyla uyum (git ls-files), yönetilmeyenlerin dışarıda kalması."""

    def setUp(self):
        self.harita = g.harita_oku(os.path.join(DEPO_KOKU, g.HARITA))
        o = g.Ortam(ev=EV, git_yerel=["git"], ic_birimler=set(), kimlik={}, kip_denetle=False, durum_dizini=tempfile.gettempdir())
        try:
            self.dosyalar = g.depo_dosyalari(o, DEPO_KOKU)
        except g.GuncelleHatasi as e:
            self.skipTest("git ls-files çalışmadı: %s" % e)
        self.ogeler, self.fazladan = g.plan_kur(self.harita, {"maestro": self.dosyalar}, EV)

    AYAR = ["sunucu/pi/lib/ayar.py", "sunucu/pi/lib/ayar-sema.json"]

    def test_maestro_girdileri_depoda(self):
        """Ayar katmanı kendi dalıyla gelir: o dal birleşene dek yalnız iki girdisi karşılıksızdır, birleşince hiçbiri."""
        bos = [x["kaynak"] for x in self.fazladan if x["depo"] == "maestro"]
        self.assertEqual(bos, [x for x in self.AYAR if x not in self.dosyalar], "depoda karşılığı olmayan maestro girdisi")

    def test_ayar_katmani_en_basta(self):
        """Birimler ve komutlar ayar.py'yi çalıştırır, panel ile Slack dinleyicisi içe aktarır: ikisi de her şeyden önce kurulur."""
        ogeler, fazladan = g.plan_kur(self.harita, {"maestro": sorted(set(self.dosyalar) | set(self.AYAR))}, EV)
        self.assertEqual([(x["kaynak"], x["hedef"], x["sahip"], x["kip"], x["emin"], x["yeniden"]) for x in ogeler[:2]],
                         [(k, "/usr/local/lib/maestro/" + k.rsplit("/", 1)[1], "root", "0644", True, ["maestro-panel", "maestro-slack"])
                          for k in self.AYAR])
        self.assertEqual(fazladan, [])

    def test_kaldirilan_kurulum_klasoru_haritada_yok(self):
        """sunucu/kurulum/ betikleri depodan çıktı: Pi'deki hiçbir dosya oradan gelmez, notlar da oraya göndermez. Merkezin birimi ve
        kopma kancası sunucu/pi/ altındaki tek kaynaklarından kurulur; merkezin ikilisi haritada değildir."""
        self.assertNotRegex(oku(os.path.join(DEPO_KOKU, g.HARITA)), r"sunucu/kurulum|-kur\.sh|toparla|izin-sikilastir")
        kaynak = {x["hedef"]: x["kaynak"] for x in self.ogeler}
        self.assertEqual(kaynak[EV + "/.config/systemd/user/maestro-merkez.service"], "sunucu/pi/systemd/kullanici/maestro-merkez.service")
        self.assertEqual(kaynak["/usr/local/lib/maestro/ajan-kopma.py"], "sunucu/pi/lib/ajan-kopma.py")
        self.assertFalse([h for h in kaynak if h in ("/usr/local/bin/maestro-merkez", "/usr/local/bin/maestro-ajan")])

    def test_kendi_dosyalari_haritada(self):
        hedefler = {x["hedef"] for x in self.ogeler}
        for h in ("/usr/local/bin/maestro-guncelle", "/usr/local/lib/maestro/guncelle.py", "/usr/local/lib/maestro/kararlilik.py",
                  EV + "/.config/systemd/user/maestro-guncelle-fark.service", EV + "/.config/systemd/user/maestro-guncelle-fark.timer"):
            self.assertIn(h, hedefler)

    def test_yonetilmeyenler_disarida(self):
        for x in self.ogeler:
            h = x["hedef"]
            self.assertFalse(h.startswith(EV + "/maestro/hafiza"), h)
            self.assertFalse(h.startswith(EV + "/.local/state"), h)
            self.assertFalse(h.startswith("/etc/maestro"), h)
            self.assertFalse(h.startswith(EV + "/maestro/rutinler"), h)
            self.assertNotIn("maestro-ajan", h)
            self.assertFalse(os.path.basename(x["kaynak"]).startswith("test_"), h)
            self.assertFalse(x["kaynak"].startswith("sunucu/pi/calisma-alani/ek/"), h)
            self.assertIsNone(g.izin_sorunu(g.ev_bicimi(h, EV), x["emin"], x["sahip"], dosya=True), h)
            self.assertNotIn("cloudflared", h)
            self.assertIn(x["kip"], g.IZINLI_KIPLER, h)
            for b in x["yeniden"]:
                self.assertIsNone(g.birim_sorunu(b), (h, b))

    def test_github_ekip_kitapligi_kurulur_sinamalari_kurulmaz(self):
        """main'den gelen GitHub kimliği kitaplığı root kitaplık dizinine tam adıyla kurulur; sınama dosyaları (test_*.mjs dahil) kurulmaz."""
        self.assertIn("sunucu/pi/lib/test_github_ekip.mjs", self.dosyalar)
        self.assertEqual([(x["hedef"], x["sahip"], x["kip"], x["emin"], x["yeniden"]) for x in self.ogeler
                          if x["kaynak"] == "sunucu/pi/lib/github-ekip.mjs"],
                         [("/usr/local/lib/maestro/github-ekip.mjs", "root", "0644", True, [])])
        kurulan = {x["kaynak"] for x in self.ogeler}
        sinamalar = [d for d in self.dosyalar if d.rsplit("/", 1)[-1].startswith("test_")]
        self.assertTrue(sinamalar)
        self.assertEqual([d for d in sinamalar if d in kurulan], [])
        self.assertEqual([x["hedef"] for x in self.ogeler if x["hedef"].startswith("/usr/") and x["hedef"].endswith(".mjs")],
                         ["/usr/local/lib/maestro/github-ekip.mjs"])

    def test_kitaplik_kabuktan_once(self):
        """Kurulum sırası öğelerin sırasıdır: yeni maestro-kimlikli eski github-ekip.mjs ile hiç çalışmasın."""
        hedefler = [x["hedef"] for x in self.ogeler]
        self.assertLess(hedefler.index("/usr/local/lib/maestro/github-ekip.mjs"), hedefler.index("/usr/local/sbin/maestro-kimlikli"))

    def test_kimlik_grubu(self):
        """Birlikte kurulur: kimlik grubu dört dosya, BENIOKU 'Pi'de kurulum' sırasıyla (kitaplık, kabuk, maestro-git, maestro-gh);
        haritada başka grup yok."""
        self.assertEqual([x["hedef"] for x in self.ogeler if x.get("grup") == "kimlik"],
                         ["/usr/local/lib/maestro/github-ekip.mjs", "/usr/local/sbin/maestro-kimlikli", "/usr/local/bin/maestro-git",
                          "/usr/local/bin/maestro-gh"])
        self.assertEqual({x.get("grup") for x in self.ogeler} - {None}, {"kimlik"})

    def test_acik_harita_yalniz_bu_depoyu_anlatir(self):
        """Açık harita özel deponun adını, kişisel yolu ya da özel katman alanını taşımaz; "depo" yazılı kalır (kendini yükseltirken bu
        haritayı önceki sürüm okur ve alanı zorunlu tutar)."""
        metin = oku(os.path.join(DEPO_KOKU, g.HARITA))
        ham = json.loads(metin)["girdiler"]
        self.assertEqual({x.get("depo") for x in ham}, {g.ACIK_DEPO})
        self.assertFalse([x for x in ham if "ustte" in x])
        self.assertNotRegex(metin, r"/home/|deploys|\b20\d\d-\d\d")

    def test_kurulum_betigi_haritada_degil(self):
        """İlk kurulum betiği, Python bağımlılık listesi ve belge görseli üreten önizleme aracı klondan kullanılır, Pi'ye kurulmaz."""
        ek = ["sunucu/pi/kur.sh", "sunucu/pi/requirements.txt", "sunucu/posta/onizleme_belge.py"]
        ogeler, fazladan = g.plan_kur(self.harita, {"maestro": sorted(set(self.dosyalar) | set(ek))}, EV)
        self.assertEqual([x["hedef"] for x in ogeler if x["kaynak"] in ek], [])
        self.assertEqual((len(ogeler), fazladan), (len([x for x in self.ogeler if x["kaynak"] not in ek]), self.fazladan))

    def test_kuru_senaryo_haritada_degil(self):
        """Kuru senaryo koşucusu ve tohumu klondan koşulur. Hariç kuralı, dosyalar depoda olsa da olmasa da sorunsuzdur: kural
        olmasaydı tohumdaki .apk ve .md adları güven sınırında bütün planı durdururdu; komşu adlar kurulmaya devam eder."""
        ek = ["sunucu/pi/lib/senaryo_kuru.py", "sunucu/pi/lib/senaryo_tohum/yanitlar.json", "sunucu/pi/lib/senaryo_tohum/hafiza/sistem.md",
              "sunucu/pi/lib/senaryo_tohum/dosyalar/gelen/ornek.apk"]
        yalin = [x for x in self.dosyalar if x != ek[0] and not x.startswith("sunucu/pi/lib/senaryo_tohum/")]
        yok, yok_fazladan = g.plan_kur(self.harita, {"maestro": yalin}, EV)
        var, var_fazladan = g.plan_kur(self.harita, {"maestro": sorted(yalin + ek)}, EV)
        self.assertEqual((var, var_fazladan), (yok, yok_fazladan))
        self.assertEqual(yok_fazladan, self.fazladan)                        # eşleşmeyen hariç kalıbı "karşılığı yok" sayılmaz
        kurulan = {x["kaynak"] for x in var}
        self.assertLessEqual({"sunucu/pi/lib/senaryo.py", "sunucu/pi/lib/senaryolar.json"}, kurulan)
        kuralsiz = [dict(x, haric=[k for k in x.get("haric") or [] if "senaryo_" not in k]) for x in self.harita]
        with self.assertRaisesRegex(g.GuncelleHatasi, "izinli ad değil"):
            g.plan_kur(kuralsiz, {"maestro": sorted(yalin + ek)}, EV)

    def test_kaynaklar_lf(self):
        """Blob ile diskteki bayt aynı olmalı (kaynak_dogrula): kurulan hiçbir kaynakta eol=crlf yok."""
        p = subprocess.run(["git", "-C", DEPO_KOKU, "check-attr", "-z", "--stdin", "eol"], input="\0".join(x["kaynak"] for x in self.ogeler),
                           capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertNotIn("crlf", p.stdout)

    def test_zamanlayici_uygula_calistirmaz(self):
        servis = oku(os.path.join(DEPO_KOKU, "sunucu/pi/systemd/kullanici/maestro-guncelle-fark.service"))
        self.assertIn("ExecStart=/usr/local/bin/maestro-guncelle fark --bildir", servis)
        self.assertNotIn("uygula", servis)
        self.assertNotIn("network-online", servis)
        self.assertIn("SuccessExitStatus=1 75", servis)

    def test_sarmalayici_yuklenemezse_2(self):
        d = tempfile.mkdtemp(prefix="sarmal-")
        try:
            os.makedirs(os.path.join(d, "bin"))
            shutil.copy(os.path.join(DEPO_KOKU, "sunucu/pi/bin/maestro-guncelle"), os.path.join(d, "bin", "maestro-guncelle"))
            yaz(os.path.join(d, "lib", "guncelle.py"), "raise ImportError('bozuk')\n")
            p = subprocess.run([sys.executable, os.path.join(d, "bin", "maestro-guncelle"), "fark"], capture_output=True, timeout=60)
            self.assertEqual(p.returncode, 2, p.stderr)
        finally:
            shutil.rmtree(d, ignore_errors=True)


class Fark(Temel):
    def test_fark_yok(self):
        self.kurulu_yap()
        kod, c = self.calis("fark")
        self.assertEqual(kod, g.TAMAM, c)
        self.assertIn("Pi depoyla aynı.", c)
        self.assertIn("fazladan (haritada var, depoda yok) (1)", c)
        self.assertIn("maestro:sunucu/pi/olmayan/", c)
        self.assertIn("son kurulan commit bilinmiyor", c)
        s = self.durum()["son"]
        self.assertEqual((s["komut"], s["sonuc"], s["degisen"]), ("fark", "fark_yok", 0))
        self.assertEqual(s["commit"], {"maestro": "m000001", OZEL: "o000001"})
        self.assertEqual(self.durum()["taban"][EV + "/maestro-slack/slack.py"], ozet("slack v1\n"))   # aynı görülen: taban

    def test_tek_dosya_farki_hicbir_seyi_degistirmez(self):
        self.kurulu_yap()
        self.d.uzak_yaz("sunucu/pi/panel/panel.py", "panel v2\n")
        kod, c = self.calis("fark")
        self.assertEqual(kod, g.FARK_VAR, c)
        self.assertIn("farklı (1):", c)
        self.assertIn("~/maestro-panel/panel.py", c)
        self.assertIn("maestro m000001..m000002 (1 commit)", c)
        self.assertIn("  m000002 degisti: sunucu/pi/panel/panel.py", c)
        self.assertEqual(oku(self.d.fs(EV + "/maestro-panel/panel.py")), "panel v1\n")
        self.assertFalse(os.path.exists(self.yedek_kok()))
        kod, c = self.calis("fark", "--json")
        j = json.loads(c)
        self.assertEqual([x["hedef"] for x in j["farkli"]], [EV + "/maestro-panel/panel.py"])
        self.assertEqual(j["eksik"], [])
        self.assertEqual([x["kaynak"] for x in j["fazladan"]], ["sunucu/pi/olmayan/"])
        self.assertEqual(j["commit"]["maestro"], "m000002")
        self.assertFalse([c for c in self.d.cagrilar if "install" in c or "restart" in c])

    def test_commit_listesi_eski_yeni(self):
        self.kurulu_yap()
        self.assertEqual(self.calis("uygula")[0], g.TAMAM)                  # kurulu commit: m000001
        self.d.uzak_yaz("sunucu/pi/slack/slack.py", "slack v2\n", ileti="slack: düzelt")
        self.d.uzak_yaz("belgeler/not.md", "x\n", ileti="belge")             # haritanın dışı: listede yok
        for i in range(25):
            self.d.uzak_yaz("sunucu/pi/lib/modul.py", "modul v%d\n" % i, ileti="modul %d" % i)
        kod, c = self.calis("fark")
        self.assertEqual(kod, g.FARK_VAR, c)
        self.assertIn("maestro m000001..m000028 (20 commit+)  2 files changed", c)
        satirlar = [s for s in c.splitlines() if s.startswith("  m0000")]
        self.assertEqual(len(satirlar), 20)
        self.assertEqual(satirlar[0], "  m000028 modul 24")
        self.assertIn("… daha eski commitler de var", c)
        self.assertNotIn("belge", c)
        self.assertIn(OZEL + ": yeni commit yok (o000001)", c)

    def test_ilk_cekim_seyrek_klon_iki_ag_cagrisi(self):
        kod, c = self.calis("fark")
        self.assertEqual(kod, g.FARK_VAR)
        self.assertIn("maestro: ilk çekim", c)
        m, u =self.d.fs(EV + "/depolar/maestro"), self.d.fs(EV + "/depolar/" + OZEL)
        self.assertEqual(self.d.ag, [["maestro-git", "clone", "--quiet", "--depth", "1", "--sparse", URL["maestro"], m],
                                     ["maestro-git", "clone", "--quiet", "--depth", "1", "--sparse", URL[OZEL], u]])
        self.assertIn(["git", "-C", m, "sparse-checkout", "disable"], self.d.cagrilar)        # maestro: tam çalışma kopyası, ağsız
        self.assertIn(["git", "-C", u, "sparse-checkout", "set", "maestro", "ortak/istemci"], self.d.cagrilar)
        self.assertFalse([x for x in self.d.cagrilar if any("filter" in y for y in x)])
        self.assertFalse(os.path.exists(os.path.join(u, "ortak", "BENIOKU.md")))             # seyrek: kapsam dışı çekilmedi
        self.assertIn("eksik (depoda var, Pi'de yok)", c)
        self.assertNotIn("engine-yukle", c)
        self.assertNotIn("test_modul", c)

    def test_ag_cagrilari_yalniz_iki_bicim(self):
        self.calis("fark")
        self.d.uzak_yaz("sunucu/pi/slack/slack.py", "slack v2\n")
        self.calis("uygula")
        self.calis("geri-al")
        self.calis("fark")
        self.assertGreaterEqual(len(self.d.ag), 6)
        for x in self.d.ag:
            klon = len(x) == 8 and x[1:6] == ["clone", "--quiet", "--depth", "1", "--sparse"]
            cek = len(x) == 6 and x[1] == "-C" and x[3:] == ["pull", "--ff-only", "--quiet"]
            self.assertTrue(klon or cek, x)
        self.assertEqual(len([x for x in self.d.ag if x[1] == "clone"]), 2)

    def test_git_hatasi(self):
        self.d.git_hata = True
        kod, c = self.calis("fark")
        self.assertEqual(kod, g.HATA)
        self.assertIn("klonlanamadı", c)
        self.assertEqual(self.durum()["son"]["sonuc"], "hata")

    def test_bildir_ayni_kume_yinelenmez_duzelince_kapanir(self):
        self.kurulu_yap()
        self.d.uzak_yaz("sunucu/pi/panel/panel.py", "panel v2\n")
        self.assertEqual(self.calis("fark", "--bildir")[0], g.FARK_VAR)
        self.assertEqual(self.calis("fark", "--bildir")[0], g.FARK_VAR)
        self.assertEqual(self.d.slack_cagri, ["chat.postMessage"])          # aynı fark kümesi: ikinci gün hiç gönderilmez
        self.d.uzak_yaz("sunucu/pi/panel/panel.py", "panel v1\n")
        self.assertEqual(self.calis("fark", "--bildir")[0], g.TAMAM)
        self.assertEqual(self.d.slack_cagri, ["chat.postMessage", "chat.update"])   # düzeldi: aynı mesaj güncellenir
        self.assertEqual(self.calis("fark", "--bildir")[0], g.TAMAM)
        self.assertEqual(len(self.d.slack_cagri), 2)
        self.assertEqual(self.d.tel_cagri, [])

    def test_bildir_acik_alarm_yeni_farki_yutmaz(self):
        self.kurulu_yap()
        self.d.uzak_yaz("sunucu/pi/panel/panel.py", "panel v2\n")
        self.assertEqual(self.calis("fark", "--bildir")[0], g.FARK_VAR)
        ilk = self.durum()["bildirim"]["fark"]["imza"]
        self.d.uzak_yaz("sunucu/pi/slack/slack.py", "slack v2\n")             # alarm açıkken yeni bir dosya farkı
        self.assertEqual(self.calis("fark", "--bildir")[0], g.FARK_VAR)
        self.assertEqual(self.d.slack_cagri, ["chat.postMessage", "chat.update", "chat.postMessage"])   # eski kapandı, YENİ bildirim
        self.assertNotEqual(self.durum()["bildirim"]["fark"]["imza"], ilk)
        self.d.uzak_yaz("sunucu/pi/slack/slack.py", "slack v3\n")             # aynı dosya, yeni içerik: küme değişti
        self.assertEqual(self.calis("fark", "--bildir")[0], g.FARK_VAR)
        self.assertEqual(self.d.slack_cagri[-1], "chat.postMessage")
        self.assertEqual(len(self.d.slack_cagri), 5)
        self.assertEqual(self.calis("fark", "--bildir")[0], g.FARK_VAR)        # değişmedi: sessiz
        self.assertEqual(len(self.d.slack_cagri), 5)

    def test_cekim_hatasi_bir_kez_bildirilir(self):
        self.kurulu_yap()
        self.d.git_hata = True
        kod, c = self.calis("fark", "--bildir")
        self.assertEqual(kod, g.HATA, c)
        self.assertIn("çekilemedi", c)
        self.assertEqual(self.calis("fark", "--bildir")[0], g.HATA)
        self.assertEqual(self.d.slack_cagri, ["chat.postMessage"])          # aynı hata ertesi gün yinelenmez
        self.assertEqual(self.durum()["son_cekim_hatasi"], "maestro:cekim")
        self.d.git_hata = False
        self.assertEqual(self.calis("fark", "--bildir")[0], g.TAMAM)
        self.assertEqual(self.d.slack_cagri, ["chat.postMessage", "chat.update"])   # düzeldi: aynı mesaj güncellenir
        self.assertNotIn("son_cekim_hatasi", self.durum())

    def test_beklenmeyen_istisna_2_ve_iz(self):
        self.kurulu_yap()
        asil = g.fark_hesapla

        def boz(*a, **k):
            raise ValueError("beklenmedik")
        g.fark_hesapla = boz
        err = io.StringIO()
        try:
            with contextlib.redirect_stderr(err):
                kod, c = self.calis("fark")
        finally:
            g.fark_hesapla = asil
        self.assertEqual(kod, g.HATA, c)
        self.assertIn("Traceback", err.getvalue())
        self.assertIn("ValueError: beklenmedik", c)
        self.assertEqual(self.durum()["son"]["sonuc"], "hata")

    def test_artik_gecici_dosya_fark_soyler_uygula_temizler(self):
        self.kurulu_yap()
        artik = self.d.fs("/usr/local/bin/maestro-x" + g.GECICI_EK)
        yaz(artik, "yarım\n")
        kod, c = self.calis("fark")
        self.assertIn("artık geçici dosya: 1", c)
        self.assertTrue(os.path.exists(artik))
        kod, c = self.calis("uygula")
        self.assertEqual(kod, g.TAMAM, c)
        self.assertIn("1 artık geçici dosya", c)
        self.assertFalse(os.path.exists(artik))

    def test_depo_dosyalari_izlenen_ve_diskte_olan(self):
        o = self.ortam()
        yol = g.depo_cek(o, OZEL)[0]
        yaz(os.path.join(yol, "ortak", "istemci", "izlenmeyen"), "x\n")
        self.assertIn("ortak/BENIOKU.md", self.d.izlenen[yol])                       # izleniyor ama seyrek çekimin dışında
        self.assertEqual(g.depo_dosyalari(o, yol), ["maestro/kurulum-haritasi.json", "ortak/istemci/engine-yukle",
                                                         "ortak/istemci/maestro-defter"])

    def test_izlenmeyen_ve_yedek_adli_kurulmaz(self):
        self.kurulu_yap()
        yaz(self.d.fs(EV + "/depolar/maestro/sunucu/pi/bin/maestro-artik"), "#!/bin/sh\n")     # depoda izlenmeyen artık
        self.d.uzak_yaz("sunucu/pi/lib/modul.py.yedek-1", "eski\n")
        self.d.uzak_yaz("sunucu/pi/bin/BENIOKU.md", "x\n")
        kod, c = self.calis("fark")
        self.assertEqual(kod, g.TAMAM, c)
        self.assertIn("toplam 9 dosya: 9 aynı\n", c)
        self.assertNotIn("maestro-artik", c)
        self.assertFalse(os.path.exists(self.d.fs("/usr/local/lib/maestro/modul.py.yedek-1")))


@unittest.skipUnless(BAG, "sembolik bağ kurulamıyor")
class Bag(Temel):
    """Pi'de /usr/local/bin/<ad> → ~/.local/bin/<ad> bağları."""

    def bag_kur(self, icerik):
        yerel = self.d.fs(EV + "/.local/bin/maestro-x")
        yaz(yerel, icerik)
        genel = self.d.fs("/usr/local/bin/maestro-x")
        if os.path.lexists(genel):
            os.remove(genel)
        os.symlink(yerel, genel)
        return yerel, genel

    def test_bag_ayni_icerik_de_fark(self):
        self.kurulu_yap()
        _, genel = self.bag_kur("#!/bin/sh\necho x\n")
        kod, c = self.calis("fark")
        self.assertEqual(kod, g.FARK_VAR, c)
        self.assertIn("bağ (hedef sembolik bağ; uygula düz dosyayla değiştirir, bağın gösterdiği dosyaya dokunmaz) (1):", c)
        self.assertIn("/usr/local/bin/maestro-x  ← sunucu/pi/bin/maestro-x  [bağ → ", c)
        self.assertTrue(os.path.islink(genel))

    def test_bag_uygula_dosya_yapar_geri_al_bagi_kurar(self):
        self.kurulu_yap()
        yerel, genel = self.bag_kur("#!/bin/sh\necho ESKI\n")
        once = os.readlink(genel)
        kod, c = self.calis("uygula")                                        # bağın gösterdiği içerik ne depoda ne tabanda
        self.assertEqual(kod, g.FARK_VAR, c)
        self.assertIn("atlandı: Pi'de değişmiş", c)
        self.assertTrue(os.path.islink(genel))
        kod, c = self.calis("fark", "/usr/local/bin/maestro-x")
        self.assertIn("-echo ESKI", c)
        self.assertIn("+echo x", c)
        kod, c = self.calis("kur", "/usr/local/bin/maestro-x")
        self.assertEqual(kod, g.TAMAM, c)
        self.assertIn("bağ → dosya (Pi'de değişmiş): /usr/local/bin/maestro-x", c)
        self.assertFalse(os.path.islink(genel))
        self.assertEqual(oku(genel), "#!/bin/sh\necho x\n")
        self.assertEqual(oku(yerel), "#!/bin/sh\necho ESKI\n")                   # bağın hedefine dokunulmadı
        run = self.calistirmalar()[-1]
        yedek = os.path.join(self.yedek_kok(), run) + "/usr/local/bin/maestro-x"
        self.assertTrue(os.path.islink(yedek))
        self.assertEqual(os.readlink(yedek), once)
        r = self.kayit(run)["dosyalar"][0]
        self.assertEqual((r["eski_tur"], r["bag"]), ("bag", once))
        kod, c = self.calis("geri-al")
        self.assertEqual(kod, g.TAMAM, c)
        self.assertTrue(os.path.islink(genel))
        self.assertEqual(os.readlink(genel), once)
        self.assertEqual(oku(genel), "#!/bin/sh\necho ESKI\n")
        kod, c = self.calis("geri-al", self.calistirmalar()[-1])                # geri almanın geri alınması: yine düz dosya
        self.assertEqual(kod, g.TAMAM, c)
        self.assertFalse(os.path.islink(genel))
        self.assertEqual(oku(genel), "#!/bin/sh\necho x\n")

    def test_kirik_bag_cokmez_bilinmeyen_sayilir(self):
        """4. tur madde 6: kırık bağın içeriği bilinmez: taban olsa da "bilinmeyen", uygula sormadan kurmaz; fark HEDEF + kur kurar."""
        self.kurulu_yap()
        yerel, genel = self.bag_kur("#!/bin/sh\necho x\n")
        os.remove(yerel)
        kod, c = self.calis("fark")
        self.assertEqual(kod, g.FARK_VAR, c)
        self.assertIn("BİLİNMEYEN FARK", c)
        self.assertIn("kırık ya da okunamıyor]", c)
        self.assertNotIn("bağ (hedef sembolik bağ", c)
        kod, c = self.calis("uygula")
        self.assertEqual(kod, g.FARK_VAR, c)
        self.assertIn("atlandı: BİLİNMEYEN FARK", c)
        self.assertTrue(os.path.islink(genel))
        kod, c = self.calis("fark", "/usr/local/bin/maestro-x")
        self.assertIn("(kırık ya da okunamıyor)", c)
        kod, c = self.calis("kur", "/usr/local/bin/maestro-x")
        self.assertEqual(kod, g.TAMAM, c)
        self.assertFalse(os.path.islink(genel))
        self.assertEqual(oku(genel), "#!/bin/sh\necho x\n")


class Uygula(Temel):
    def test_eksik_dosya_root_install(self):
        self.kurulu_yap()
        os.remove(self.d.fs("/usr/local/bin/maestro-x"))
        kod, c = self.calis("fark")
        self.assertEqual(kod, g.FARK_VAR)
        self.assertIn("eksik (depoda var, Pi'de yok) (1):", c)
        self.assertIn("/usr/local/bin/maestro-x", c)
        kod, c = self.calis("uygula")
        self.assertEqual(kod, g.TAMAM, c)
        self.assertEqual(oku(self.d.fs("/usr/local/bin/maestro-x")), "#!/bin/sh\necho x\n")
        install = [x for x in self.d.cagrilar if x[:2] == ["sudo", "install"]]
        self.assertEqual(install[0][:9], ["sudo", "install", "-D", "-o", "root", "-g", "root", "-m", "0755"])
        self.assertTrue(install[0][-1].endswith("maestro-x.guncelle-yeni"))
        if os.name == "posix":
            self.assertEqual(os.stat(self.d.fs("/usr/local/bin/maestro-x")).st_mode & 0o777, 0o755)
        self.assertEqual(self.calis("fark")[0], g.TAMAM)
        s = self.durum()["calistirmalar"][-2]
        self.assertEqual((s["komut"], s["sonuc"], s["degisen"]), ("uygula", "tamam", 1))

    def test_emin_olmayan_atlanir(self):
        self.kurulu_yap()
        self.assertEqual(self.calis("uygula")[0], g.TAMAM)
        yol = self.d.fs(EV + "/.local/state/maestro/kurulu-surum.json")
        ilk, ilk_commit = json.loads(oku(yol)), self.durum()["kurulu_commit"]
        os.remove(self.d.fs(EV + "/araclar/muzik/sakin.py"))
        self.d.uzak_yaz("sunucu/pi/slack/slack.py", "slack v2\n")
        kod, c = self.calis("uygula")
        self.assertEqual(kod, g.TAMAM, c)
        self.assertIn("atlandı (emin değil; --hepsi ile kurulur) (1):", c)
        self.assertIn("~/araclar/muzik/sakin.py", c)
        self.assertFalse(os.path.exists(self.d.fs(EV + "/araclar/muzik/sakin.py")))
        self.assertEqual(oku(self.d.fs(EV + "/maestro-slack/slack.py")), "slack v2\n")
        self.assertEqual((json.loads(oku(yol)), self.durum()["kurulu_commit"]), (ilk, ilk_commit))   # eksik kurulum: son tam kurulum kalır
        kod, c = self.calis("uygula", "--hepsi")
        self.assertEqual(kod, g.TAMAM, c)
        self.assertNotEqual(self.durum()["kurulu_commit"], ilk_commit)
        self.assertEqual(json.loads(oku(yol))["commit"], self.durum()["kurulu_commit"]["maestro"][:7])
        self.assertTrue(os.path.exists(self.d.fs(EV + "/araclar/muzik/sakin.py")))

    def test_yalniz_kalip(self):
        self.kurulu_yap()
        self.d.uzak_yaz("sunucu/pi/slack/slack.py", "slack v2\n")
        self.d.uzak_yaz("sunucu/pi/lib/modul.py", "modul v2\n")
        kod, c = self.calis("uygula", "--yalniz", "/usr/local/lib/maestro/*")
        self.assertEqual(kod, g.TAMAM, c)
        self.assertEqual(oku(self.d.fs("/usr/local/lib/maestro/modul.py")), "modul v2\n")
        self.assertEqual(oku(self.d.fs(EV + "/maestro-slack/slack.py")), "slack v1\n")
        self.assertNotIn("kurulu_commit", self.durum())                     # kısmi kurulum: kurulu commit sayılmaz

    def test_panel_mesgul_bekler_vazgecer_sonra_baslatir(self):
        self.kurulu_yap()
        self.d.birimler[("kullanici", "maestro-panel")] = "active"
        self.d.mesgul_kadar = float("inf")
        self.d.uzak_yaz("sunucu/pi/panel/panel.py", "panel v2\n")
        bas = self.d.an
        kod, c = self.calis("uygula", "--panel-bekle", "30")
        self.assertEqual(kod, g.BEKLIYOR, c)
        self.assertIn("Dosyalar kuruldu, yeniden başlatma BEKLİYOR", c)
        self.assertGreaterEqual(self.d.an - bas, 30 * 60)
        self.assertEqual(self.d.restartlar(), [])
        self.assertEqual(oku(self.d.fs(EV + "/maestro-panel/panel.py")), "panel v2\n")
        self.assertEqual(self.bekleyen(), [(self.calistirmalar()[-1], ["maestro-panel"])])
        self.assertEqual(self.durum()["son"]["sonuc"], "bekliyor")
        kod, c = self.calis("fark")                                          # bekleyen yeniden başlatma: fark 1
        self.assertEqual(kod, g.FARK_VAR, c)
        self.assertIn("bekleyen yeniden başlatma: maestro-panel", c)
        # panel boşalınca sonraki uygula (fark olmasa da) bekleyen yeniden başlatmayı yapar
        self.d.mesgul_kadar = 0
        kod, c = self.calis("uygula")
        self.assertEqual(kod, g.TAMAM, c)
        self.assertEqual(self.d.restartlar(), ["maestro-panel"])
        self.assertEqual(self.bekleyen(), [])
        self.assertEqual(self.calis("fark")[0], g.TAMAM)

    def test_statik_panelle_birlikte_bekler(self):
        self.kurulu_yap()
        self.d.birimler[("kullanici", "maestro-panel")] = "active"
        self.d.mesgul_kadar = float("inf")
        self.d.uzak_yaz("sunucu/pi/panel/panel.py", "panel v2\n")
        self.d.uzak_yaz("sunucu/pi/panel/static/app.js", "app v2\n")
        kod, c = self.calis("uygula", "--panel-bekle", "0")
        self.assertEqual(kod, g.BEKLIYOR, c)
        self.assertEqual(oku(self.d.fs(EV + "/maestro-panel/panel.py")), "panel v2\n")
        self.assertEqual(oku(self.d.fs(EV + "/maestro-panel/static/app.js")), "app v1\n")
        self.assertIn("static/ dosyaları (1) KURULMADI", c)
        self.d.mesgul_kadar = 0
        kod, c = self.calis("uygula")
        self.assertEqual(kod, g.TAMAM, c)
        self.assertEqual(oku(self.d.fs(EV + "/maestro-panel/static/app.js")), "app v2\n")
        self.assertEqual(self.d.restartlar(), ["maestro-panel"])

    def test_panel_bosta_baslatilir_saglikli(self):
        self.kurulu_yap()
        self.d.birimler[("kullanici", "maestro-panel")] = "active"
        self.d.birimler[("kullanici", "maestro-slack")] = "active"
        self.d.mesgul_kadar = self.d.an + 70
        self.d.uzak_yaz("sunucu/pi/panel/panel.py", "panel v2\n")
        self.d.uzak_yaz("sunucu/pi/panel/static/app.js", "app v2\n")
        self.d.uzak_yaz("sunucu/pi/slack/slack.py", "slack v2\n")
        kod, c = self.calis("uygula")
        self.assertEqual(kod, g.TAMAM, c)
        self.assertEqual(self.d.restartlar(), ["maestro-slack", "maestro-panel"])   # her birim bir kez, panel en sonda
        self.assertIn("sağlık: maestro-panel tamam", c)
        self.assertIn("meşgul", c)
        self.assertEqual(oku(self.d.fs(EV + "/maestro-panel/static/app.js")), "app v2\n")
        run = self.calistirmalar()[-1]
        self.assertEqual(oku(self.d.fs(EV + "/.yedek/guncelle/%s%s/maestro-panel/panel.py" % (run, EV))), "panel v1\n")
        self.assertEqual(self.durum()["son"]["degisen"], 3)
        self.assertEqual(self.durum()["kurulu_commit"]["maestro"], sha("maestro", 4))
        self.assertEqual(self.durum()["taban"][EV + "/maestro-panel/static/app.js"], ozet("app v2\n"))

    def test_calismayan_birim_baslatilmaz(self):
        self.kurulu_yap()
        self.d.uzak_yaz("sunucu/pi/panel/panel.py", "panel v2\n")
        self.d.uzak_yaz("sunucu/pi/panel/static/app.js", "app v2\n")
        kod, c = self.calis("uygula")
        self.assertEqual(kod, g.TAMAM, c)
        self.assertEqual(self.d.restartlar(), [])
        self.assertIn("maestro-panel çalışmıyordu", c)
        self.assertEqual(oku(self.d.fs(EV + "/maestro-panel/static/app.js")), "app v2\n")   # panel çalışmıyorsa static beklemez

    def test_sagliksiz_hepsi_geri_alinir(self):
        self.kurulu_yap()
        self.d.birimler[("kullanici", "maestro-panel")] = "active"
        self.d.birimler[("kullanici", "maestro-uyan")] = "active"
        yeni = self.d.fs(EV + "/maestro-panel/yeni.py")
        self.d.cokme = lambda ad: ad == "maestro-panel" and os.path.exists(yeni)    # yeni kodla çöker, eskiyle sağlıklı
        self.d.uzak_yaz("sunucu/pi/panel/panel.py", "panel v2\n")
        self.d.uzak_yaz("sunucu/pi/panel/yeni.py", "yeni\n")
        self.d.uzak_yaz("sunucu/pi/bin/maestro-x", "#!/bin/sh\necho x2\n")
        kod, c = self.calis("uygula")
        self.assertEqual(kod, g.SAGLIKSIZ, c)
        self.assertIn("SAĞLIKSIZ: maestro-panel", c)
        self.assertIn("yedekten geri konuyor", c)
        self.assertEqual(oku(self.d.fs(EV + "/maestro-panel/panel.py")), "panel v1\n")
        self.assertEqual(oku(self.d.fs("/usr/local/bin/maestro-x")), "#!/bin/sh\necho x\n")
        self.assertFalse(os.path.exists(self.d.fs(EV + "/maestro-panel/yeni.py")))
        run = self.calistirmalar()[-1]
        tasinan = self.d.fs(EV + "/.yedek/guncelle/%s/geri-alinan%s/maestro-panel/yeni.py" % (run, EV))
        self.assertEqual(oku(tasinan), "yeni\n")                      # yeni dosya silinmedi, taşındı
        self.assertEqual(self.d.restartlar(), ["maestro-panel", "maestro-panel"])   # dosyası değişmeyen maestro-uyan'a dokunulmaz
        self.assertIn("geri alındıktan sonra maestro-panel (sağlıksızdı, beklemeden): tamam", c)
        self.assertEqual(self.durum()["son"]["sonuc"], "geri_alindi")
        self.assertEqual(self.kayit(run)["geri_alindi"], "otomatik")
        self.assertEqual(self.bekleyen(), [])
        self.assertNotIn("hata", self.durum())

    def test_geri_almadan_sonra_da_sagliksiz_hata_durumu(self):
        """Önemli 1: geri alınca yeniden başlatılır ve sağlığı yeniden denetlenir; hâlâ sağlıksızsa açık HATA (2, durum dosyasında
        işaret, ne yapılacağı iletide). İşaret, birim sağlıklı görülene dek fark'ı da 2 yapar."""
        self.kurulu_yap()
        self.d.birimler[("kullanici", "maestro-panel")] = "active"
        self.d.cokecek.add("maestro-panel")                                  # kod ne olursa olsun çöküyor (ör. bozuk ortam)
        self.d.uzak_yaz("sunucu/pi/panel/panel.py", "panel v2\n")
        kod, c = self.calis("uygula")
        self.assertEqual(kod, g.HATA, c)
        self.assertEqual(oku(self.d.fs(EV + "/maestro-panel/panel.py")), "panel v1\n")          # dosyalar yine geri kondu
        self.assertEqual(self.d.restartlar(), ["maestro-panel", "maestro-panel"])          # geri aldıktan sonra yeniden başlatıldı
        self.assertIn("HÂLÂ SAĞLIKSIZ", c)
        self.assertIn("HATA DURUMU", c)
        self.assertIn("ne yapılır: journalctl --user -u <birim>", c)
        self.assertIn("systemctl --user reset-failed <birim>", c)                # 4. tur madde 2: başlatma sınırı
        h = self.durum()["hata"]
        self.assertEqual((h["tur"], h["birimler"]), ("geri_alma_sonrasi_sagliksiz", ["maestro-panel"]))
        self.assertEqual(self.durum()["son"]["sonuc"], "hata_sagliksiz")
        kod, c = self.calis("fark")                                          # işaret açık ve birim hâlâ sağlıksız: 2
        self.assertEqual(kod, g.HATA, c)
        self.assertIn("HATA DURUMU", c)
        kod, c = self.calis("durum")
        self.assertEqual(kod, g.HATA, c)
        self.assertIn("HATA DURUMU", c)
        self.d.cokecek.clear()                                               # sahibi düzeltip elle yeniden başlattı
        self.d.birimler[("kullanici", "maestro-panel")] = "active"
        kod, c = self.calis("fark")
        self.assertEqual(kod, g.FARK_VAR, c)                                 # panel.py yine depodan geride (geri alınmıştı): 1
        self.assertIn("düzelmiş", c)
        self.assertNotIn("hata", self.durum())

    def test_kurulum_yarida_kalirsa_geri_konur(self):
        self.kurulu_yap()
        self.d.uzak_yaz("sunucu/pi/panel/panel.py", "panel v2\n")
        self.d.uzak_yaz("sunucu/pi/lib/modul.py", "modul v2\n")
        self.d.install_hata = "/usr/local/lib/maestro/modul.py"
        kod, c = self.calis("uygula")
        self.assertEqual(kod, g.HATA, c)
        self.assertEqual(oku(self.d.fs(EV + "/maestro-panel/panel.py")), "panel v1\n")
        self.assertEqual(oku(self.d.fs("/usr/local/lib/maestro/modul.py")), "modul v1\n")
        self.assertEqual(self.durum()["son"]["sonuc"], "hata")
        self.assertEqual(self.kayit(self.calistirmalar()[-1])["geri_alindi"], "otomatik")
        self.assertEqual(self.bekleyen(), [])
        self.assertNotIn("geri konamadı", c)

    def test_birim_dosyasi_daemon_reload_ve_zamanlayici(self):
        self.kurulu_yap()
        self.d.birimler[("kullanici", "maestro-y.timer")] = "active"
        self.d.uzak_yaz("sunucu/pi/systemd/kullanici/maestro-y.timer", "[Timer]\nOnCalendar=daily\n")
        self.d.uzak_yaz("sunucu/pi/systemd/kullanici/maestro-y.service", "[Service]\nType=oneshot\n")
        kod, c = self.calis("uygula")
        self.assertEqual(kod, g.TAMAM, c)
        self.assertIn(["systemctl", "--user", "daemon-reload"], self.d.cagrilar)
        reload_i = self.d.cagrilar.index(["systemctl", "--user", "daemon-reload"])
        restart_i = self.d.cagrilar.index(["systemctl", "--user", "restart", "maestro-y.timer"])
        self.assertLess(reload_i, restart_i)
        self.assertEqual(self.d.restartlar(), ["maestro-y.timer"])         # tek seferlik servis çalıştırılmaz

    def test_icinden_calistigi_birim_baslatilmaz(self):
        self.kurulu_yap()
        self.d.birimler[("kullanici", "maestro-slack")] = "active"
        self.ic_birimler = {"maestro-slack.service"}
        self.d.uzak_yaz("sunucu/pi/slack/slack.py", "slack v2\n")
        kod, c = self.calis("uygula")
        self.assertEqual(kod, g.BEKLIYOR, c)
        self.assertEqual(self.d.restartlar(), [])
        self.assertIn("içinden çalışıyor", c)
        self.assertIn("systemctl --user restart maestro-slack", c)
        self.assertEqual(oku(self.d.fs(EV + "/maestro-slack/slack.py")), "slack v2\n")

    def test_cgroup_okuma(self):
        yol = os.path.join(self.gecici, "cgroup")
        yaz(yol, "0::/user.slice/user-1000.slice/user@1000.service/app.slice/maestro-terminal.service\n")
        self.assertEqual(g.kendi_birimleri(yol), {"user@1000.service", "maestro-terminal.service"})
        self.assertEqual(g.kendi_birimleri(os.path.join(self.gecici, "yok")), set())

    def test_kendi_dosyasi_degisirse_soyler(self):
        self.kurulu_yap()
        self.kendi = ["/usr/local/lib/maestro/modul.py"]
        self.d.uzak_yaz("sunucu/pi/lib/modul.py", "modul v2\n")
        kod, c = self.calis("uygula")
        self.assertEqual(kod, g.TAMAM, c)
        self.assertIn("kendi dosyası değişti", c)
        self.assertIn("ESKİ kodla", c)

    def test_kilit_ikinci_calistirma_surer_der(self):
        self.kurulu_yap()
        self.d.uzak_yaz("sunucu/pi/panel/panel.py", "panel v2\n")
        once = len(self.durum().get("calistirmalar", []))
        with g.Kilit(self.d.fs(EV + "/.local/state/maestro/guncelle.kilit")):
            kod, c = self.calis("uygula")
        self.assertEqual(kod, g.SURUYOR)
        self.assertIn("sürüyor", c)
        self.assertEqual(oku(self.d.fs(EV + "/maestro-panel/panel.py")), "panel v1\n")
        self.assertEqual(self.d.cagrilar, [])
        self.assertEqual(once, len(self.durum().get("calistirmalar", [])))
        self.assertEqual(self.calis("uygula")[0], g.TAMAM)                 # kilit bırakılınca çalışır

    def test_yedek_siniri_eskiler_tasinir(self):
        self.kurulu_yap()
        for i in range(2, 9):                                              # 7 uygulama: panel.py'nin 7 yedeği olur
            self.d.uzak_yaz("sunucu/pi/panel/panel.py", "panel v%d\n" % i)
            self.assertEqual(self.calis("uygula")[0], g.TAMAM)
        hedef = EV + "/maestro-panel/panel.py"
        runs = self.calistirmalar()
        self.assertEqual(len(runs), 7)
        kalan = [r for r in runs if os.path.exists(os.path.join(self.yedek_kok(), r) + hedef)]
        self.assertEqual(kalan, runs[2:])
        for i, r in enumerate(runs[:2]):
            self.assertEqual(oku(os.path.join(self.yedek_kok(), "eski", r) + hedef), "panel v%d\n" % (i + 1))
        self.assertTrue(os.path.exists(os.path.join(self.yedek_kok(), runs[0], "kayit.json")))   # kayıt yerinde kalır
        # eski/ altına taşınan yedekten de geri alınır
        kod, c = self.calis("geri-al", runs[0])
        self.assertEqual(kod, g.TAMAM, c)
        self.assertEqual(oku(self.d.fs(hedef)), "panel v1\n")

    # --- kesinti, bekleyen, sağlıksızda geri alma
    def test_ctrl_c_panel_beklerken_bekleyen_kalir(self):
        self.kurulu_yap()
        self.d.birimler[("kullanici", "maestro-panel")] = "active"
        self.d.mesgul_kadar = float("inf")
        self.d.uzak_yaz("sunucu/pi/panel/panel.py", "panel v2\n")

        def kes(sn):
            raise KeyboardInterrupt
        self.d.uyu = kes
        try:
            kod, c = self.calis("uygula")
        finally:
            del self.d.uyu
        self.assertEqual(kod, 128 + signal.SIGINT, c)
        self.assertIn("KESİLDİ", c)
        self.assertEqual(oku(self.d.fs(EV + "/maestro-panel/panel.py")), "panel v2\n")
        self.assertEqual(self.durum()["son"]["sonuc"], "kesildi")
        self.assertEqual(self.bekleyen(), [(self.calistirmalar()[-1], ["maestro-panel"])])
        kod, c = self.calis("fark")
        self.assertEqual(kod, g.FARK_VAR, c)
        self.assertIn("bekleyen yeniden başlatma: maestro-panel", c)
        self.d.mesgul_kadar = 0
        self.assertEqual(self.calis("uygula")[0], g.TAMAM)
        self.assertEqual(self.d.restartlar(), ["maestro-panel"])
        self.assertEqual(self.calis("fark")[0], g.TAMAM)

    def test_kurulum_sirasinda_sigterm_geri_konur(self):
        self.kurulu_yap()
        self.d.uzak_yaz("sunucu/pi/panel/panel.py", "panel v2\n")
        self.d.uzak_yaz("sunucu/pi/bin/maestro-x", "#!/bin/sh\necho x2\n")
        self.d.uzak_yaz("sunucu/pi/lib/modul.py", "modul v2\n")
        sayac = []

        def kanca(dst):
            if "modul.py" in dst and not sayac:
                sayac.append(1)
                raise g.Kesildi(15)
        self.d.install_kanca = kanca
        kod, c = self.calis("uygula")
        self.assertEqual(kod, 128 + 15, c)
        self.assertIn("KESİLDİ", c)
        self.assertEqual(oku(self.d.fs(EV + "/maestro-panel/panel.py")), "panel v1\n")
        self.assertEqual(oku(self.d.fs("/usr/local/bin/maestro-x")), "#!/bin/sh\necho x\n")
        self.assertEqual(oku(self.d.fs("/usr/local/lib/maestro/modul.py")), "modul v1\n")
        self.assertEqual(self.durum()["son"]["sonuc"], "kesildi")
        self.assertEqual(self.kayit(self.calistirmalar()[-1])["geri_alindi"], "otomatik")
        self.assertEqual(self.bekleyen(), [])

    @unittest.skipUnless(os.name == "posix" and hasattr(signal, "SIGHUP"), "gerçek SIGHUP yalnız POSIX'te")
    def test_gercek_sighup_kurulumda(self):
        self.kurulu_yap()
        self.d.uzak_yaz("sunucu/pi/panel/panel.py", "panel v2\n")
        self.d.uzak_yaz("sunucu/pi/lib/modul.py", "modul v2\n")
        sayac = []

        def kanca(dst):
            if "modul.py" in dst and not sayac:
                sayac.append(1)
                signal.raise_signal(signal.SIGHUP)
        self.d.install_kanca = kanca
        kod, c = self.calis("uygula")
        self.assertEqual(kod, 128 + signal.SIGHUP, c)
        self.assertEqual(oku(self.d.fs(EV + "/maestro-panel/panel.py")), "panel v1\n")
        self.assertEqual(signal.getsignal(signal.SIGHUP), signal.SIG_DFL)    # işleyici geri kondu

    def test_ust_uste_bekleyenler_sagliksizda_hepsi_geri_alinir(self):
        self.kurulu_yap()
        self.d.birimler[("kullanici", "maestro-panel")] = "active"
        self.d.mesgul_kadar = float("inf")
        self.d.uzak_yaz("sunucu/pi/panel/panel.py", "panel A\n")
        self.assertEqual(self.calis("uygula", "--panel-bekle", "0")[0], g.BEKLIYOR)
        a = self.calistirmalar()[-1]
        self.d.uzak_yaz("sunucu/pi/panel/yeni.py", "B\n")
        self.assertEqual(self.calis("uygula", "--panel-bekle", "0")[0], g.BEKLIYOR)
        b = self.calistirmalar()[-1]
        self.assertEqual(self.bekleyen(), [(a, ["maestro-panel"]), (b, ["maestro-panel"])])
        self.d.mesgul_kadar = 0
        yeni = self.d.fs(EV + "/maestro-panel/yeni.py")
        self.d.cokme = lambda ad: ad == "maestro-panel" and os.path.exists(yeni)
        kod, c = self.calis("uygula")
        self.assertEqual(kod, g.SAGLIKSIZ, c)
        self.assertIn("(%s, %s)" % (b, a), c)                                # en yeniden eskiye
        self.assertEqual(oku(self.d.fs(EV + "/maestro-panel/panel.py")), "panel v1\n")
        self.assertFalse(os.path.exists(self.d.fs(EV + "/maestro-panel/yeni.py")))
        self.assertEqual((self.kayit(a)["geri_alindi"], self.kayit(b)["geri_alindi"]), ("otomatik", "otomatik"))
        self.assertEqual(self.bekleyen(), [])

    def test_geri_almada_panel_mesgulse_beklenir(self):
        self.kurulu_yap()
        d = self.d
        d.birimler[("kullanici", "maestro-panel")] = "active"
        d.birimler[("kullanici", "maestro-slack")] = "active"
        d.cokme = lambda ad: ad == "maestro-slack" and oku(d.fs(EV + "/maestro-slack/slack.py")) == "slack v2\n"
        d.uzak_yaz("sunucu/pi/panel/panel.py", "panel v2\n")
        d.uzak_yaz("sunucu/pi/slack/slack.py", "slack v2\n")
        bas = {"an": None}
        asil_http, asil_cal = d.http, d.calistir
        restart_mesgul = []

        def http(url, z=5.0):
            kod, j, h = asil_http(url, z)
            if j is not None and bas["an"] is not None and d.an > bas["an"]:
                j["claude"]["mesgul"] = True                 # panel yeniden başladıktan sonra sahibi bir tur başlattı
                j["kuyruk"] = 1
            return kod, j, h

        def cal(argv, z=30, girdi=None):
            if "restart" in argv and argv[-1] == "maestro-panel":
                restart_mesgul.append(bool(bas["an"] is not None and d.an > bas["an"]))
                if bas["an"] is None:
                    bas["an"] = d.an
            return asil_cal(argv, z, girdi)
        d.http, d.calistir = http, cal
        kod, c = self.calis("uygula")
        self.assertEqual(kod, g.SAGLIKSIZ, c)
        self.assertEqual(restart_mesgul, [False])                            # geri almada meşgul panel yeniden başlatılmadı
        self.assertEqual(oku(d.fs(EV + "/maestro-panel/panel.py")), "panel v1\n")
        self.assertEqual(oku(d.fs(EV + "/maestro-slack/slack.py")), "slack v1\n")
        self.assertEqual(self.bekleyen(), [(None, ["maestro-panel"])])
        self.assertIn("geri alınan dosyalarla yeniden başlatma bekliyor", c)
        d.http, d.calistir = asil_http, asil_cal
        ag = len(self.d.ag)
        kod, c = self.calis("yeniden-baslat")                                # açık alt komut: yalnız bekleyen yeniden başlatma
        self.assertEqual(kod, g.TAMAM, c)
        self.assertEqual(self.d.restartlar(), ["maestro-panel"])
        self.assertEqual(self.bekleyen(), [])
        self.assertEqual(len(self.d.ag), ag)                                 # depo çekilmedi

    # --- disk
    def test_disk_dolu_yedekte_temiz_geri_konur(self):
        self.kurulu_yap()
        self.d.uzak_yaz("sunucu/pi/panel/panel.py", "panel v2\n")
        self.d.uzak_yaz("sunucu/pi/slack/slack.py", "slack v2\n")
        self.d.uzak_yaz("sunucu/pi/lib/modul.py", "modul v2\n")
        asil = shutil.copy2
        sayac = {"n": 0}

        def dolu(src, dst, *a, **k):
            if "/.yedek/guncelle/" in str(dst).replace("\\", "/"):
                sayac["n"] += 1
                if sayac["n"] >= 3:                                          # ilk iki yedek sığdı, sonra disk doldu
                    raise OSError(errno.ENOSPC, "No space left on device")
            return asil(src, dst, *a, **k)
        g.shutil.copy2 = dolu
        try:
            kod, c = self.calis("uygula")
        finally:
            g.shutil.copy2 = asil
        self.assertEqual(kod, g.HATA, c)
        self.assertEqual(oku(self.d.fs(EV + "/maestro-panel/panel.py")), "panel v1\n")
        self.assertEqual(oku(self.d.fs(EV + "/maestro-slack/slack.py")), "slack v1\n")
        self.assertEqual(oku(self.d.fs("/usr/local/lib/maestro/modul.py")), "modul v1\n")
        self.assertNotIn("geri konamadı", c)
        self.assertEqual(self.kayit(self.calistirmalar()[-1])["geri_alindi"], "otomatik")
        self.assertEqual(self.bekleyen(), [])

    def test_geri_koyma_eksikse_kismi_ve_2(self):
        self.kurulu_yap()
        self.d.uzak_yaz("sunucu/pi/panel/panel.py", "panel v2\n")
        self.d.uzak_yaz("sunucu/pi/slack/slack.py", "slack v2\n")
        self.d.uzak_yaz("sunucu/pi/lib/modul.py", "modul v2\n")
        self.d.install_hata = "/usr/local/lib/maestro/modul.py"
        asil = g.yedek_bul
        g.yedek_bul = lambda o, c, h: None if h.endswith("/maestro-panel/panel.py") else asil(o, c, h)
        try:
            kod, c = self.calis("uygula")
        finally:
            g.yedek_bul = asil
        self.assertEqual(kod, g.HATA, c)
        self.assertIn("geri konamadı: ~/maestro-panel/panel.py", c)
        run = self.calistirmalar()[-1]
        self.assertEqual(self.kayit(run)["geri_alindi"], "kismi")
        self.assertEqual(self.durum()["son"]["geri_alindi"], "kismi")
        self.assertEqual(oku(self.d.fs(EV + "/maestro-slack/slack.py")), "slack v1\n")
        self.assertEqual([x for x, _ in self.bekleyen()], [run])             # eksik geri koymada bekleyen kaydı kalır

    def test_bos_yer_yetersizse_hicbir_sey_kurulmaz(self):
        self.kurulu_yap()
        self.d.uzak_yaz("sunucu/pi/panel/panel.py", "panel v2\n")
        self.d.bos = 10 * 2 ** 20
        kod, c = self.calis("uygula")
        self.assertEqual(kod, g.HATA, c)
        self.assertIn("yetersiz boş yer", c)
        self.assertEqual(oku(self.d.fs(EV + "/maestro-panel/panel.py")), "panel v1\n")
        self.assertEqual(self.calistirmalar(), [])
        self.assertEqual(self.bekleyen(), [])

    # --- Pi'de elle değişen, taban
    def test_pi_degismis_zorla_olmadan_kurulmaz(self):
        self.kurulu_yap()
        self.assertEqual(self.calis("fark")[0], g.TAMAM)                    # taban: aynı görülenler
        yaz(self.d.fs(EV + "/maestro-panel/panel.py"), "elle\n")
        self.d.uzak_yaz("sunucu/pi/panel/panel.py", "panel v2\n")
        self.d.uzak_yaz("sunucu/pi/slack/slack.py", "slack v2\n")
        kod, c = self.calis("fark")
        self.assertEqual(kod, g.FARK_VAR, c)
        self.assertIn("Pi'de değişmiş (ne depodaki ne son kurulan; uygula yalnız --zorla ile kurar) (1):", c)
        kod, c = self.calis("uygula")
        self.assertEqual(kod, g.FARK_VAR, c)
        self.assertIn("atlandı: Pi'de değişmiş (son kurulandan sonra elle değişmiş; --zorla ile kurulur, yedeklenir) (1):", c)
        self.assertEqual(oku(self.d.fs(EV + "/maestro-panel/panel.py")), "elle\n")
        self.assertEqual(oku(self.d.fs(EV + "/maestro-slack/slack.py")), "slack v2\n")
        kod, c = self.calis("uygula", "--zorla")
        self.assertEqual(kod, g.TAMAM, c)
        self.assertEqual(oku(self.d.fs(EV + "/maestro-panel/panel.py")), "panel v2\n")
        run = self.calistirmalar()[-1]
        self.assertEqual(oku(self.d.fs(EV + "/.yedek/guncelle/%s%s/maestro-panel/panel.py" % (run, EV))), "elle\n")
        self.assertEqual(self.durum()["taban"][EV + "/maestro-panel/panel.py"], ozet("panel v2\n"))

    def test_taban_yoksa_bilinmeyen_hicbir_bayrakla_kurulmaz(self):
        """ENGEL-1: taban kaydı yok ve Pi depodan farklı: bilinmeyen fark. uygula (--zorla --hepsi dahil) ezmez; karar dosya
        dosya: fark HEDEF (içerik), sonra kur HEDEF."""
        self.kurulu_yap(taban=False)
        panel = self.d.fs(EV + "/maestro-panel/panel.py")
        yaz(panel, "elle\n")
        self.d.uzak_yaz("sunucu/pi/panel/panel.py", "panel v2\n")
        kod, c = self.calis("fark")
        self.assertEqual(kod, g.FARK_VAR, c)
        self.assertIn("BİLİNMEYEN FARK (taban kaydı yok", c)
        self.assertIn("~/maestro-panel/panel.py  ← sunucu/pi/panel/panel.py", c)
        for argv in (["uygula"], ["uygula", "--zorla"], ["uygula", "--zorla", "--hepsi"], ["uygula", "--yalniz", "*panel.py"]):
            kod, c = self.calis(*argv)
            self.assertEqual(kod, g.FARK_VAR, (argv, c))
            self.assertIn("atlandı: BİLİNMEYEN FARK", c)
            self.assertEqual(oku(panel), "elle\n", argv)
        kod, c = self.calis("kur", "~/maestro-panel/panel.py")                 # incelemeden kurulmaz
        self.assertEqual(kod, g.HATA, c)
        self.assertIn("önce inceleyin: maestro-guncelle fark ~/maestro-panel/panel.py", c)
        self.assertEqual(oku(panel), "elle\n")
        kod, c = self.calis("fark", "~/maestro-panel/panel.py")
        self.assertEqual(kod, g.FARK_VAR, c)
        self.assertIn("--- Pi: ~/maestro-panel/panel.py", c)
        self.assertIn("-elle", c)
        self.assertIn("+panel v2", c)
        kod, c = self.calis("kur", "~/maestro-panel/panel.py")
        self.assertEqual(kod, g.TAMAM, c)
        self.assertEqual(oku(panel), "panel v2\n")
        run = self.calistirmalar()[-1]
        self.assertEqual(oku(self.d.fs(EV + "/.yedek/guncelle/%s%s/maestro-panel/panel.py" % (run, EV))), "elle\n")
        self.assertEqual(self.durum()["taban"][EV + "/maestro-panel/panel.py"], ozet("panel v2\n"))

    def test_geri_al_tabani_da_geri_koyar(self):
        self.kurulu_yap()
        self.d.uzak_yaz("sunucu/pi/panel/panel.py", "panel v2\n")
        self.calis("fark")
        self.assertEqual(self.calis("uygula")[0], g.TAMAM)
        self.assertEqual(self.calis("geri-al")[0], g.TAMAM)
        kod, c = self.calis("fark")
        self.assertEqual(kod, g.FARK_VAR, c)
        self.assertIn("farklı (1):", c)
        self.assertNotIn("Pi'de değişmiş (", c)

    # --- kip/sahip
    @unittest.skipUnless(os.name == "posix", "kip ve sahip yalnız POSIX'te")
    def test_kip_sapmasi_ayri_ve_yalniz_kip_ile(self):
        self.kip_denetle = True
        self.kimlik = {"root": (os.getuid(), os.getgid()), "ubden": (os.getuid(), os.getgid())}
        self.kurulu_yap()
        yol = self.d.fs("/usr/local/bin/maestro-x")
        os.chmod(yol, 0o644)
        kod, c = self.calis("fark")
        self.assertEqual(kod, g.FARK_VAR, c)
        self.assertIn("kip/sahip (içerik aynı; yalnız 'uygula --kip' düzeltir) (1):", c)
        self.assertIn("[kip 0644", c)
        kod, c = self.calis("uygula")
        self.assertEqual(kod, g.TAMAM, c)
        self.assertIn("kip/sahip farklı: 1 dosya", c)
        self.assertEqual(os.stat(yol).st_mode & 0o777, 0o644)
        self.assertFalse([x for x in self.d.cagrilar if "install" in x])
        kod, c = self.calis("uygula", "--kip")
        self.assertEqual(kod, g.TAMAM, c)
        self.assertEqual(os.stat(yol).st_mode & 0o777, 0o755)
        self.assertEqual(self.d.restartlar(), [])
        self.assertEqual(self.calis("fark")[0], g.TAMAM)
        self.assertEqual(self.calis("geri-al")[0], g.TAMAM)
        self.assertEqual(os.stat(yol).st_mode & 0o777, 0o644)

    # --- kaçan mutantlar için
    def test_geri_koyarken_eski_kip_ve_sahip(self):
        self.kurulu_yap()
        yol = self.d.fs("/usr/local/bin/maestro-x")
        if os.name == "posix":
            os.chmod(yol, 0o700)
        self.d.uzak_yaz("sunucu/pi/bin/maestro-x", "#!/bin/sh\necho x2\n")
        self.assertEqual(self.calis("uygula")[0], g.TAMAM)
        r = [x for x in self.kayit(self.calistirmalar()[-1])["dosyalar"] if x["hedef"] == "/usr/local/bin/maestro-x"][0]
        self.assertNotEqual(r["eski_kip"], "0755")
        kod, c = self.calis("geri-al")
        self.assertEqual(kod, g.TAMAM, c)
        ins = [x for x in self.d.cagrilar if x[:2] == ["sudo", "install"]][0]
        self.assertEqual(ins[ins.index("-m") + 1], r["eski_kip"])
        self.assertEqual((ins[ins.index("-o") + 1], ins[ins.index("-g") + 1]), (str(r["uid"]), str(r["gid"])))
        if os.name == "posix":
            self.assertEqual(os.stat(yol).st_mode & 0o777, 0o700)

    def test_kurulan_dosya_dogrulanir(self):
        self.kurulu_yap()
        self.d.uzak_yaz("sunucu/pi/panel/panel.py", "panel v2\n")
        self.d.uzak_yaz("sunucu/pi/bin/maestro-x", "#!/bin/sh\necho x2\n")
        self.d.bozuk = "maestro-x"
        kod, c = self.calis("uygula")
        self.assertEqual(kod, g.HATA, c)
        self.assertIn("doğrulanamadı: /usr/local/bin/maestro-x", c)
        self.assertEqual(oku(self.d.fs("/usr/local/bin/maestro-x")), "#!/bin/sh\necho x\n")
        self.assertEqual(oku(self.d.fs(EV + "/maestro-panel/panel.py")), "panel v1\n")

    def test_kayit_ve_bekleyen_kurulumdan_once_diskte(self):
        self.kurulu_yap()
        self.d.uzak_yaz("sunucu/pi/slack/slack.py", "slack v2\n")
        self.d.uzak_yaz("sunucu/pi/bin/maestro-x", "#!/bin/sh\necho x2\n")
        goruldu = []

        def kanca(dst):
            run = self.calistirmalar()[-1]
            hedefler = [r["hedef"] for r in self.kayit(run)["dosyalar"]]
            goruldu.append(("/usr/local/bin/maestro-x" in hedefler,
                            any(e["calistirma"] == run and "maestro-slack" in e["birimler"] for e in self.durum().get("bekleyen", []))))
        self.d.install_kanca = kanca
        self.assertEqual(self.calis("uygula")[0], g.TAMAM)
        self.assertEqual(goruldu, [(True, True)])
        self.assertEqual(self.bekleyen(), [])                               # başarıda silinir


class GeriAl(Temel):
    def test_son_uygulama_geri_alinir(self):
        self.kurulu_yap()
        self.d.birimler[("kullanici", "maestro-panel")] = "active"
        self.d.uzak_yaz("sunucu/pi/panel/panel.py", "panel v2\n")
        self.d.uzak_yaz("sunucu/pi/panel/yeni.py", "yeni\n")
        self.assertEqual(self.calis("uygula")[0], g.TAMAM)
        uygulama = self.calistirmalar()[-1]
        self.assertEqual(self.kayit(uygulama)["onceki_commit"], {})         # ilk uygulama, ama program ondan önce kuruluydu
        kod, c = self.calis("geri-al")
        self.assertEqual(kod, g.TAMAM, c)
        self.assertIn("geri-al %s" % uygulama, c)
        self.assertEqual(oku(self.d.fs(EV + "/maestro-panel/panel.py")), "panel v1\n")
        self.assertFalse(os.path.exists(self.d.fs(EV + "/maestro-panel/yeni.py")))
        self.assertEqual(self.d.restartlar(), ["maestro-panel"])
        self.assertEqual(self.durum()["son"]["geri_alinan"], uygulama)
        self.assertEqual(self.bekleyen(), [])
        # aynı uygulama ikinci kez geri alınmaz
        self.assertEqual(self.calis("geri-al")[0], g.HATA)
        # geri almanın kendisi de geri alınabilir (zaman damgası verilerek)
        geri = self.calistirmalar()[-1]
        kod, c = self.calis("geri-al", geri)
        self.assertEqual(kod, g.TAMAM, c)
        self.assertEqual(oku(self.d.fs(EV + "/maestro-panel/panel.py")), "panel v2\n")
        self.assertEqual(oku(self.d.fs(EV + "/maestro-panel/yeni.py")), "yeni\n")

    def test_verilen_zaman_damgasi(self):
        self.kurulu_yap()
        self.d.uzak_yaz("sunucu/pi/lib/modul.py", "modul v2\n")
        self.assertEqual(self.calis("uygula")[0], g.TAMAM)
        ilk = self.calistirmalar()[-1]
        self.d.uzak_yaz("sunucu/pi/slack/slack.py", "slack v2\n")
        self.assertEqual(self.calis("uygula")[0], g.TAMAM)
        kod, c = self.calis("geri-al", ilk)
        self.assertEqual(kod, g.TAMAM, c)
        self.assertEqual(oku(self.d.fs("/usr/local/lib/maestro/modul.py")), "modul v1\n")
        self.assertEqual(oku(self.d.fs(EV + "/maestro-slack/slack.py")), "slack v2\n")
        self.assertEqual(self.calis("geri-al", "20000101-000000")[0], g.HATA)

    # ---- zaman verilmeden: ilk kurulum geri alınmaz (yoksa programın bütün dosyaları kalkar)
    def ilk_kurulum(self):
        self.assertEqual(self.calis("uygula", "--hepsi")[0], g.TAMAM)
        run = self.calistirmalar()[-1]
        self.assertEqual(self.kayit(run)["onceki_commit"], {})
        return run

    def dokunulmaz(self, run):
        """Zamansız geri-al durur: dosyalar, kurulum kaydı ve kurulu commit yerinde; ileti nedeni ve iki yolu söyler."""
        kalan = lambda: [self.durum().get(a) for a in ("taban", "kurulu_commit", "bekleyen", "hata")]   # noqa: E731
        once = self.pi_dosyalari(), self.kayit(run), self.calistirmalar(), kalan()
        kod, c = self.calis("geri-al")
        self.assertEqual(kod, g.HATA, c)
        for parca in ("ilk kurulumun kendisi (%s)" % run, "Hiçbir dosyaya dokunulmadı", "maestro-guncelle uygula", "maestro-guncelle geri-al %s" % run):
            self.assertIn(parca, c)
        self.assertEqual((self.pi_dosyalari(), self.kayit(run), self.calistirmalar(), kalan()), once)

    def test_ilk_kurulum_zamansiz_geri_alinmaz(self):
        run = self.ilk_kurulum()
        self.dokunulmaz(run)
        # zaman açıkça verilirse bugünkü gibi geri alınır
        kod, c = self.calis("geri-al", run)
        self.assertEqual(kod, g.TAMAM, c)
        self.assertFalse(os.path.exists(self.d.fs(EV + "/maestro-panel/panel.py")))
        self.assertEqual((self.kayit(run)["geri_alindi"], self.durum()["kurulu_commit"]), (self.calistirmalar()[-1], {}))

    def test_guncelleme_geri_alinir_sonraki_ilk_kurulumda_durur(self):
        run = self.ilk_kurulum()
        self.d.uzak_yaz("sunucu/pi/panel/panel.py", "panel v2\n")
        self.d.uzak_yaz("sunucu/pi/panel/yeni.py", "yeni\n")
        self.assertEqual(self.calis("uygula")[0], g.TAMAM)
        kod, c = self.calis("geri-al")
        self.assertEqual(kod, g.TAMAM, c)
        self.assertEqual(oku(self.d.fs(EV + "/maestro-panel/panel.py")), "panel v1\n")
        self.dokunulmaz(run)

    def test_yarim_kalan_ilk_kurulum_da_ilk_kurulumdur(self):
        """Pi'de elle konmuş bir dosya yüzünden tam sayılmayan ilk kurulumun kaydında onceki_commit yoktur: kurulu commit de olmadığından
        ilk kurulum olduğu bilinir."""
        yaz(self.d.fs("/usr/local/lib/maestro/modul.py"), "elle konmuş\n")
        self.calis("uygula", "--hepsi")
        run = self.calistirmalar()[-1]
        self.assertNotIn("onceki_commit", self.kayit(run))
        self.dokunulmaz(run)

    def test_eski_ya_da_eksik_kayitta_durmaz(self):
        """Uzun süredir çalışan Pi: kurulu commit'i var ama kalan tek kayıt öncesini söylemiyor (eski güncelleyici, budanmış klasörler).
        Bugünkü gibi geri alınır. Program elle kurulmuşken yapılan ilk uygulama da öyle (test_son_uygulama_geri_alinir)."""
        run = self.ilk_kurulum()
        yol = os.path.join(self.yedek_kok(), run, "kayit.json")
        k = self.kayit(run)
        del k["onceki_commit"]
        yaz(yol, json.dumps(k))                                             # kurulu commit var, kayıt öncesini söylemiyor
        kod, c = self.calis("geri-al")
        self.assertEqual(kod, g.TAMAM, c)


class KapaliListeler(unittest.TestCase):
    """Önemli 7 ve 8: hedef kökleri ve adları, kipler, yeniden başlatılabilir birimler kapalı liste; drop-in, ssh, sudo, ağ, tünel,
    cloudflared hiçbir biçimde."""

    def girdi(self, **k):
        d = {"depo": "maestro", "kaynak": "a", "hedef": "~/maestro-panel/", "sahip": "ubden", "kip": "0644", "yeniden_baslat": "",
             "emin": False}
        d.update(k)
        return d

    def test_reddedilenler(self):
        r = self.girdi
        reddedilen = {
            "kip 0777": r(kip="0777"), "kip 0666": r(kip="0666"), "kip 0757": r(kip="0757"), "kip 0646": r(kip="0646"),
            "setuid 4755": r(kip="4755"), "setgid 2755": r(kip="2755"), "yapışkan 1777": r(kip="1777"),
            "ssh drop-in": r(hedef="/etc/systemd/system/ssh.service.d/x.conf", sahip="root"),
            "getty drop-in": r(hedef="/etc/systemd/system/getty@tty1.service.d/override.conf", sahip="root"),
            "maestro sistem drop-in": r(hedef="/etc/systemd/system/maestro-yedek.service.d/x.conf", sahip="root"),
            "wants": r(hedef="/etc/systemd/system/default.target.wants/maestro-yedek.service", sahip="root"),
            "sistem birimi adı listede yok": r(hedef="/etc/systemd/system/x.service", sahip="root"),
            "sistem birimi klasör": r(hedef="/etc/systemd/system/sshd.service", sahip="root"),
            "cloudflared birimi": r(hedef="/etc/systemd/system/cloudflared.service", sahip="root"),
            "cloudflared ayarı": r(hedef="/etc/cloudflared/config.yml", sahip="root"),
            "sbin sshd": r(hedef="/usr/local/sbin/sshd", sahip="root"),
            "bin systemctl gölgesi": r(hedef="/usr/local/bin/systemctl", sahip="root"),
            "bin sudo gölgesi": r(hedef="/usr/local/bin/sudo", sahip="root"),
            "lib uzantısız": r(hedef="/usr/local/lib/maestro/sitecustomize", sahip="root"),
            "lib başka .mjs": r(hedef="/usr/local/lib/maestro/baska.mjs", sahip="root"),
            "lib sınama .mjs": r(hedef="/usr/local/lib/maestro/test_github_ekip.mjs", sahip="root"),
            "lib github-ekip.mjs alt klasörde": r(hedef="/usr/local/lib/maestro/ortak/github-ekip.mjs", sahip="root"),
            "lib github-ekip.mjs benzeri": r(hedef="/usr/local/lib/maestro/github-ekipxmjs", sahip="root"),
            "lib github-ekip.mjs önekli": r(hedef="/usr/local/lib/maestro/xgithub-ekip.mjs", sahip="root"),
            "lib github-ekip.mjsx": r(hedef="/usr/local/lib/maestro/github-ekip.mjsx", sahip="root"),
            "lib github-ekip.mjs.py": r(hedef="/usr/local/lib/maestro/github-ekip.mjs.py", sahip="root"),
            "lib GitHub-ekip.mjs büyük harf": r(hedef="/usr/local/lib/maestro/GitHub-ekip.mjs", sahip="root"),
            "bin github-ekip.mjs": r(hedef="/usr/local/bin/github-ekip.mjs", sahip="root"),
            "sbin github-ekip.mjs": r(hedef="/usr/local/sbin/github-ekip.mjs", sahip="root"),
            "kullanıcı ssh birimi": r(hedef="~/.config/systemd/user/ssh-agent.service"),
            "kullanıcı tünel birimi": r(hedef="~/.config/systemd/user/maestro-tunel.service"),
            "kullanıcı birimi maestro dışı": r(hedef="~/.config/systemd/user/default.target.wants/x.service"),
            "sahip uyumsuz root kök": r(hedef="/usr/local/bin/", sahip="ubden"),
            "sahip uyumsuz ev kökü": r(hedef="~/maestro-panel/", sahip="root"),
            ".git": r(hedef="~/maestro-panel/.git/config"),
            "bashrc": r(hedef="~/.bashrc"),
            "ssh anahtarı": r(hedef="~/.ssh/authorized_keys"),
            "üst klasör": r(hedef="~/maestro-panel/../.bashrc"),
            "sudoers": r(hedef="/etc/sudoers", sahip="root"),
            "sudoers.d": r(hedef="/etc/sudoers.d/maestro", sahip="root"),
            "yeniden sistem:ssh": r(yeniden_baslat="sistem:ssh"),
            "yeniden sistem:networking": r(yeniden_baslat="sistem:networking"),
            "yeniden sistem:maestro-yedek": r(yeniden_baslat="sistem:maestro-yedek"),
            "yeniden ssh": r(yeniden_baslat="ssh"),
            "yeniden cloudflared": r(yeniden_baslat=["maestro-panel", "cloudflared"]),
            "yeniden --version": r(yeniden_baslat="--version"),
            "yeniden listede değil": r(yeniden_baslat="maestro-baska"),
            "yeniden sudo": r(yeniden_baslat="sudo.service"),
            "yeniden NetworkManager": r(yeniden_baslat="NetworkManager"),
            "yeniden tailscaled": r(yeniden_baslat="tailscaled"),
            "gizli bool değil": r(gizli="evet"),
            "grup büyük harf": r(grup="Kimlik"), "grup tire": r(grup="kim-lik"), "grup uzun": r(grup="a" * 17),
            "grup boş": r(grup=""), "grup sayı": r(grup=1), "grup null": r(grup=None), "grup satır sonu": r(grup="kimlik\n"),
            "grup Türkçe harf": r(grup="kimlikçi"), "grup rakam": r(grup="kimlik2"),
        }
        for ad, gd in reddedilen.items():
            with self.subTest(ad):
                self.assertTrue(g.harita_denetle([gd]), ad)
        self.assertIn("yasak", g.izin_sorunu("/etc/systemd/system/cloudflared.service", False, "root"))
        self.assertIn("yasak", g.izin_sorunu("/etc/cloudflared/", False, "root"))
        for ad in ("github-ekip.mjsx", "github-ekip.mjs.py", "GitHub-ekip.mjs"):    # kimlik kitaplığı yalnız tam, küçük harfli adıyla
            with self.subTest("kitaplık adı " + ad):
                self.assertIn("izinli ad değil", g.izin_sorunu("/usr/local/lib/maestro/" + ad, True, "root") or "", ad)
                with self.assertRaisesRegex(g.GuncelleHatasi, "izinli ad"):           # klasör girdisinden açılınca da
                    g.plan_kur([r(hedef="/usr/local/lib/maestro/", sahip="root", kaynak="l/", emin=True)], {"maestro": ["l/" + ad]}, EV)
        with self.assertRaisesRegex(g.GuncelleHatasi, "izinli ad"):     # klasör girdisi: açılan her dosyanın adı da denetlenir
            g.plan_kur([r(hedef="/usr/local/sbin/", sahip="root", kaynak="s/", emin=True)], {"maestro": ["s/sshd"]}, EV)
        with self.assertRaisesRegex(g.GuncelleHatasi, "izinli ad"):
            g.plan_kur([r(hedef="/usr/local/lib/maestro/", sahip="root", kaynak="l/", emin=True)],
                       {"maestro": ["l/sitecustomize"]}, EV)
        with self.assertRaisesRegex(g.GuncelleHatasi, "baska.mjs.*izinli ad"):     # .mjs'ten yalnız tam adıyla github-ekip.mjs
            g.plan_kur([r(hedef="/usr/local/lib/maestro/", sahip="root", kaynak="l/", emin=True)],
                       {"maestro": ["l/github-ekip.mjs", "l/baska.mjs"]}, EV)
        with self.assertRaisesRegex(g.GuncelleHatasi, "grup üyesi panel static"):  # static/ panelle ertelenir: grup bölünürdü
            g.plan_kur([r(hedef="~/maestro-panel/static/", kaynak="s/", emin=True, grup="arayuz")], {"maestro": ["s/app.js"]}, EV)

    def test_kabul_edilenler(self):
        r = self.girdi
        for ad, gd in {"0600": r(kip="0600"), "600": r(kip="600"), "panel ve slack": r(yeniden_baslat=["maestro-panel", "maestro-slack.service"]),
                       "gizli": r(gizli=True), "kullanıcı birim klasörü": r(hedef="~/.config/systemd/user/", yeniden_baslat="maestro-panel"),
                       "kullanıcı drop-in": r(hedef="~/.config/systemd/user/maestro-panel.service.d/"),
                       "sbin kimlikli": r(hedef="/usr/local/sbin/maestro-kimlikli", sahip="root", emin=True),
                       "lib github-ekip.mjs": r(hedef="/usr/local/lib/maestro/github-ekip.mjs", sahip="root", emin=True),
                       "grup": r(grup="kimlik"),
                       "yedek zamanlayıcısı": r(hedef="/etc/systemd/system/maestro-yedek.timer", sahip="root")}.items():
            with self.subTest(ad):
                self.assertEqual(g.harita_denetle([gd]), [], ad)

    def test_sistem_zamanlayicisi_ve_yabanci_zamanlayici_yeniden_baslatilmaz(self):
        o = g.Ortam(ev=EV, git_yerel=["git"], ic_birimler=set(), kimlik={}, kip_denetle=False, durum_dizini=tempfile.gettempdir())
        birimler, reload = g.birim_kumesi(o, [{"hedef": "/etc/systemd/system/maestro-yedek.timer", "birimler": []},
                                              {"hedef": EV + "/.config/systemd/user/maestro-y.timer", "birimler": []},
                                              {"hedef": EV + "/.config/systemd/user/ssh-x.timer", "birimler": []}])
        self.assertEqual(birimler, [("kullanici", "maestro-y.timer")])
        self.assertEqual(reload, {"sistem", "kullanici"})
        for b in (("sistem", "ssh"), ("sistem", "maestro-panel"), ("kullanici", "cloudflared"), ("kullanici", "maestro-baska"),
                  ("kullanici", "ssh-agent.timer"), ("kullanici", "--version")):
            self.assertFalse(g.birim_izinli(b), b)
        for b in (("kullanici", "maestro-panel"), ("kullanici", "maestro-slack.service"), ("kullanici", "maestro-y.timer")):
            self.assertTrue(g.birim_izinli(b), b)


class GuvenUygulama(Temel):
    def test_reddedilen_harita_hicbir_sey_kurmaz(self):
        self.kurulu_yap()
        self.d.uzak_yaz("sunucu/pi/panel/panel.py", "panel v2\n")
        h = json.loads(json.dumps(HARITA))
        h["girdiler"][1]["kip"] = "0777"
        self.d.uzak_yaz("sunucu/pi/kurulum-haritasi.json", json.dumps(h))
        kod, c = self.calis("uygula")
        self.assertEqual(kod, g.HATA, c)
        self.assertIn("kip 0777 izinli değil", c)
        self.assertFalse([x for x in self.d.cagrilar if "install" in x or "restart" in x or x[0] in ("mv", "cp", "ln", "rm")])
        self.assertEqual(oku(self.d.fs(EV + "/maestro-panel/panel.py")), "panel v1\n")

    def test_durumdaki_kurcalanmis_bekleyen_birim_yeniden_baslatilmaz(self):
        self.kurulu_yap()
        d = json.loads(oku(self.d.fs(EV + "/.local/state/maestro/guncelle.json")))
        d["bekleyen"] = [{"calistirma": None, "birimler": ["sistem:ssh", "cloudflared", "maestro-baska", "--version"], "reload": [],
                          "zaman": "x"}]
        yaz(self.d.fs(EV + "/.local/state/maestro/guncelle.json"), json.dumps(d))
        for b in (("sistem", "ssh"), ("kullanici", "cloudflared"), ("kullanici", "maestro-baska")):
            self.d.birimler[b] = "active"
        kod, c = self.calis("uygula")
        self.assertEqual(kod, g.TAMAM, c)
        self.assertEqual(self.d.restartlar(), [])
        self.assertFalse([x for x in self.d.cagrilar if "systemctl" in x and "restart" in x])
        self.assertIn("yeniden başlatılabilir birimler listesinde değil; dokunulmadı", c)
        self.assertEqual(self.bekleyen(), [])


class KimlikSirasi(Temel):
    """GitHub kimliği: github-ekip.mjs (kitaplık) maestro-kimlikli'den (kabuk) önce kurulur; uygula'da da, kur HEDEF...'de de (adların
    sırası ne olursa olsun). Kurulum yarıda kalırsa ikisi birlikte geri konur. Kimlik grubu (kitaplık, kabuk, maestro-git,
    maestro-gh) birlikte kurulur. Sahte dünyada depodaki GERÇEK harita kullanılır."""
    KITAPLIK, KABUK = "/usr/local/lib/maestro/github-ekip.mjs", "/usr/local/sbin/maestro-kimlikli"
    GIT, GH = "/usr/local/bin/maestro-git", "/usr/local/bin/maestro-gh"
    MODUL = "/usr/local/lib/maestro/modul.py"

    def setUp(self):
        super().setUp()
        for rel, metin in (("sunucu/pi/lib/github-ekip.mjs", "kitaplik v1\n"), ("sunucu/pi/lib/test_github_ekip.mjs", "sinama\n"),
                           ("sunucu/pi/sbin/maestro-kimlikli", "kabuk v1\n"), ("sunucu/pi/bin/maestro-git", "git v1\n"),
                           ("sunucu/pi/bin/maestro-gh", "gh v1\n"), (g.HARITA, oku(os.path.join(DEPO_KOKU, g.HARITA)))):
            self.d.uzak_yaz(rel, metin)
        self.kurulu_yap()

    def ikili(self):
        return oku(self.d.fs(self.KITAPLIK)), oku(self.d.fs(self.KABUK))

    def kurulanlar(self):
        return [c[-1].replace("\\", "/") for c in self.d.cagrilar if c[:2] == ["sudo", "install"]]

    def yeni_surum(self):
        self.d.uzak_yaz("sunucu/pi/lib/github-ekip.mjs", "kitaplik v2\n")
        self.d.uzak_yaz("sunucu/pi/sbin/maestro-kimlikli", "kabuk v2\n")

    def sira_denetle(self):
        s = [c[-1].replace("\\", "/") for c in self.d.cagrilar if c[:2] == ["sudo", "install"]]
        i = [n for n, p in enumerate(s) if p.endswith(self.KITAPLIK + g.GECICI_EK)]
        k = [n for n, p in enumerate(s) if p.endswith(self.KABUK + g.GECICI_EK)]
        self.assertEqual((len(i), len(k)), (1, 1), s)
        self.assertLess(i[0], k[0], s)
        self.assertFalse([p for p in s if p.rsplit("/", 1)[-1].startswith("test_")], s)

    def test_uygula_kitaplik_kabuktan_once(self):
        self.yeni_surum()
        kod, c = self.calis("uygula")
        self.assertEqual(kod, g.TAMAM, c)
        self.sira_denetle()
        self.assertEqual((oku(self.d.fs(self.KITAPLIK)), oku(self.d.fs(self.KABUK))), ("kitaplik v2\n", "kabuk v2\n"))
        self.assertFalse(os.path.exists(self.d.fs("/usr/local/lib/maestro/test_github_ekip.mjs")))

    def test_kur_adlarin_sirasindan_bagimsiz(self):
        self.yeni_surum()
        self.calis("fark")
        kod, c = self.calis("kur", self.KABUK, self.KITAPLIK)                   # adlar ters sırada
        self.assertEqual(kod, g.TAMAM, c)
        self.sira_denetle()

    def test_kabuk_kurulamazsa_kitaplik_da_geri_konur(self):
        self.yeni_surum()
        self.d.install_hata = self.KABUK
        kod, c = self.calis("uygula")
        self.assertEqual(kod, g.HATA, c)
        self.assertEqual((oku(self.d.fs(self.KITAPLIK)), oku(self.d.fs(self.KABUK))), ("kitaplik v1\n", "kabuk v1\n"))
        self.assertEqual(self.kayit(self.calistirmalar()[-1])["geri_alindi"], "otomatik")
        self.assertNotIn("geri konamadı", c)

    def test_ilk_kurulumda_kabuk_kurulamazsa_yeni_kitaplik_kalmaz(self):
        os.remove(self.d.fs(self.KITAPLIK))                                     # Pi'de kitaplık yok: "eksik"
        self.d.uzak_yaz("sunucu/pi/sbin/maestro-kimlikli", "kabuk v2\n")
        self.d.install_hata = self.KABUK
        kod, c = self.calis("uygula")
        self.assertEqual(kod, g.HATA, c)
        self.assertFalse(os.path.exists(self.d.fs(self.KITAPLIK)))
        self.assertEqual(oku(self.d.fs(self.KABUK)), "kabuk v1\n")
        run = self.calistirmalar()[-1]                                          # silinmedi: geri-alinan/ altına taşındı
        self.assertEqual(oku(self.yedek_kok() + "/" + run + "/geri-alinan" + self.KITAPLIK), "kitaplik v1\n")

    def test_dort_uye_harita_sirasiyla_kurulur(self):
        self.yeni_surum()
        self.d.uzak_yaz("sunucu/pi/bin/maestro-git", "git v2\n")
        self.d.uzak_yaz("sunucu/pi/bin/maestro-gh", "gh v2\n")
        kod, c = self.calis("uygula")
        self.assertEqual(kod, g.TAMAM, c)
        s = self.kurulanlar()
        sira = [[n for n, p in enumerate(s) if p.endswith(h + g.GECICI_EK)] for h in (self.KITAPLIK, self.KABUK, self.GIT, self.GH)]
        self.assertEqual([len(x) for x in sira], [1, 1, 1, 1], s)
        self.assertEqual([x[0] for x in sira], sorted(x[0] for x in sira), s)
        self.assertEqual((oku(self.d.fs(self.GIT)), oku(self.d.fs(self.GH))), ("git v2\n", "gh v2\n"))

    def test_uygula_grubun_farkli_uyesi_kurulamiyorsa_hicbiri_kurulmaz(self):
        """Kitaplık ve kabuk depoda yeni; kabuk Pi'de elle değişmiş (uygula --zorla olmadan kurmaz): kitaplık da kurulmaz; neden,
        kurulamayan üye ve karar yazılır; grup dışı dosya kurulur. --zorla ile grup birlikte kurulur."""
        self.yeni_surum()
        yaz(self.d.fs(self.KABUK), "kabuk Pi'de elle\n")
        self.d.uzak_yaz("sunucu/pi/lib/modul.py", "modul v2\n")
        kod, c = self.calis("uygula")
        self.assertEqual(kod, g.FARK_VAR, c)
        self.assertEqual(self.ikili(), ("kitaplik v1\n", "kabuk Pi'de elle\n"))
        self.assertEqual(oku(self.d.fs(self.MODUL)), "modul v2\n")                  # grup dışı etkilenmez
        self.assertFalse([p for p in self.kurulanlar() if "github-ekip" in p or "maestro-kimlikli" in p], c)
        for parca in ("atlandı: grup kimlik KURULMADI", "bekletildi: %s (farklı)" % self.KITAPLIK,
                      "bu çalıştırmada kurulamıyor: %s (Pi'de değişmiş; uygula yalnız --zorla ile kurar)" % self.KABUK,
                      "karar: önce inceleyin: maestro-guncelle fark %s" % self.KABUK,
                      "karar: hepsini birlikte kurmak: maestro-guncelle kur %s %s" % (self.KITAPLIK, self.KABUK),
                      "karar: ya da Pi'dekini korumak: maestro-guncelle koru %s" % self.KABUK):
            self.assertIn(parca, c)
        kod, c = self.calis("uygula", "--zorla")
        self.assertEqual(kod, g.TAMAM, c)
        self.sira_denetle()
        self.assertEqual(self.ikili(), ("kitaplik v2\n", "kabuk v2\n"))

    def test_yalniz_grubun_bir_uyesini_secerse_grup_kurulmaz(self):
        self.yeni_surum()
        kod, c = self.calis("uygula", "--yalniz", self.KABUK)
        self.assertEqual(kod, g.FARK_VAR, c)
        self.assertIn("bu çalıştırmada kurulamıyor: %s (--yalniz kalıbının dışında)" % self.KITAPLIK, c)
        self.assertEqual(self.ikili(), ("kitaplik v1\n", "kabuk v1\n"))

    def test_kur_grubun_tek_uyesini_adlandirinca_reddeder(self):
        self.yeni_surum()
        self.calis("fark")
        for ad, eksik in ((self.KABUK, self.KITAPLIK), (self.KITAPLIK, self.KABUK)):
            kod, c = self.calis("kur", ad)
            self.assertEqual(kod, g.HATA, c)
            self.assertIn("grup kimlik (birlikte kurulur): depodan farklı şu üyeleri de adlandırılmalı: %s (farklı)" % eksik, c)
            self.assertIn("maestro-guncelle kur %s %s" % (self.KITAPLIK, self.KABUK), c)
            self.assertIn("hiçbir dosya kurulmadı", c)
            self.assertEqual(self.kurulanlar(), [], c)
        self.assertEqual(self.ikili(), ("kitaplik v1\n", "kabuk v1\n"))

    def test_kur_tek_uye_oburleri_depoyla_ayniysa_kurulur(self):
        self.d.uzak_yaz("sunucu/pi/sbin/maestro-kimlikli", "kabuk v2\n")
        self.calis("fark")
        kod, c = self.calis("kur", self.KABUK)
        self.assertEqual(kod, g.TAMAM, c)
        self.assertEqual(self.ikili(), ("kitaplik v1\n", "kabuk v2\n"))

    def test_koru_grubu_pi_deki_haliyle_birakir(self):
        """Karar "koru": grup Pi'deki hâliyle kalır (öbür üyeler de kurulmaz); sahibin kararı olduğu için uygula 0 döner.
        Sonra "kur" bütün farklı üyelerle grubu birlikte kurar."""
        self.yeni_surum()
        yaz(self.d.fs(self.KABUK), "kabuk Pi'de elle\n")
        self.calis("fark", self.KABUK)
        kod, c = self.calis("koru", self.KABUK)
        self.assertEqual(kod, g.TAMAM, c)
        self.assertIn("grup kimlik (birlikte kurulur): bu dosya korundukça", c)
        kod, c = self.calis("uygula")
        self.assertEqual(kod, g.TAMAM, c)
        self.assertIn("atlandı: grup kimlik KURULMADI", c)
        self.assertIn("bu çalıştırmada kurulamıyor: %s (Pi'de değişmiş, korunuyor; uygula kurmaz)" % self.KABUK, c)
        self.assertEqual(self.ikili(), ("kitaplik v1\n", "kabuk Pi'de elle\n"))
        self.calis("fark", self.KABUK)                                       # korunan: kur'dan önce yeniden incelenir
        kod, c = self.calis("kur", self.KITAPLIK, self.KABUK)
        self.assertEqual(kod, g.TAMAM, c)
        self.assertEqual(self.ikili(), ("kitaplik v2\n", "kabuk v2\n"))

    def test_grup_uyesi_kurulumdan_once_degisirse_hicbiri_kurulmaz(self):
        self.yeni_surum()
        asil = g.bos_yer_denetle

        def araya(o, ogeler):                                                # sınıflandırmadan sonra, kurulumdan önce
            yaz(self.d.fs(self.KABUK), "kabuk araya girdi\n")
            return asil(o, ogeler)
        g.bos_yer_denetle = araya
        try:
            kod, c = self.calis("uygula")
        finally:
            g.bos_yer_denetle = asil
        self.assertEqual(kod, g.FARK_VAR, c)
        self.assertIn("KURULMADI: grup kimlik (birlikte kurulur): %s Pi'de değişmiş (kurulum sırasında); grubun hiçbir üyesi "
                      "kurulmadı" % self.KABUK, c)
        self.assertIn("UYARI: 2 dosya KURULMADI", c)
        self.assertEqual(self.ikili(), ("kitaplik v1\n", "kabuk araya girdi\n"))

    def test_grup_yarida_degisirse_calistirma_butun_geri_konur(self):
        self.yeni_surum()

        def kanca(dst):                                                      # kitaplık yazılırken kabuk Pi'de değişiyor
            if dst.replace("\\", "/").endswith(self.KITAPLIK + g.GECICI_EK):
                yaz(self.d.fs(self.KABUK), "kabuk araya girdi\n")
        self.d.install_kanca = kanca
        kod, c = self.calis("uygula")
        self.assertEqual(kod, g.HATA, c)
        self.assertIn("grup kimlik yarım kaldı", c)
        self.assertEqual(self.ikili(), ("kitaplik v1\n", "kabuk araya girdi\n"))
        self.assertEqual(self.kayit(self.calistirmalar()[-1])["geri_alindi"], "otomatik")

    def test_geri_al_kabugu_kitapliktan_once_geri_koyar(self):
        """Kabuk ile kitaplığın (ve iki sarmalayıcının) birlikte kurulduğu çalıştırmanın geri-al'ı ters sırada: maestro-gh,
        maestro-git, kabuk, sonra kitaplık (ara hâl eski kabuk + yeni kitaplık; yeni kabuk + eski kitaplık hiç olmaz)."""
        self.yeni_surum()
        self.d.uzak_yaz("sunucu/pi/bin/maestro-git", "git v2\n")
        self.d.uzak_yaz("sunucu/pi/bin/maestro-gh", "gh v2\n")
        self.assertEqual(self.calis("uygula")[0], g.TAMAM)
        kod, c = self.calis("geri-al")
        self.assertEqual(kod, g.TAMAM, c)
        s = self.kurulanlar()
        sira = [[n for n, p in enumerate(s) if p.endswith(h + g.GECICI_EK)] for h in (self.GH, self.GIT, self.KABUK, self.KITAPLIK)]
        self.assertEqual([len(x) for x in sira], [1, 1, 1, 1], s)
        self.assertLess(sira[2][0], sira[3][0], s)                           # kabuk kitaplıktan ÖNCE geri konur
        self.assertEqual([x[0] for x in sira], sorted(x[0] for x in sira), s)
        self.assertEqual(self.ikili(), ("kitaplik v1\n", "kabuk v1\n"))
        self.assertEqual((oku(self.d.fs(self.GIT)), oku(self.d.fs(self.GH))), ("git v1\n", "gh v1\n"))

    def test_geri_al_grup_geri_konamaz_ve_panel_bekliyorsa_eksik_ve_cikis_2(self):
        """Madde 3: grubun hiçbir üyesi geri konamıyor (kitaplığın yedeği bozuk) VE aynı çalıştırmanın paneli yeniden başlatma
        bekliyor: "EKSİK" satırı yazılır, bekleyen ayrıca yazılır, çıkış 2 (3 değil)."""
        self.yeni_surum()
        self.d.uzak_yaz("sunucu/pi/panel/panel.py", "panel v2\n")
        self.d.birimler[("kullanici", "maestro-panel")] = "active"
        self.assertEqual(self.calis("uygula")[0], g.TAMAM)
        run = self.calistirmalar()[-1]
        yaz(os.path.join(self.yedek_kok(), run) + self.KITAPLIK, "")
        self.d.mesgul_kadar = float("inf")
        kod, c = self.calis("geri-al", "--panel-bekle", "0")
        self.assertEqual(kod, g.HATA, c)
        self.assertIn("EKSİK: 2 dosya geri konamadı.", c)
        self.assertIn("Geri konabilen dosyalar geri kondu, yeniden başlatma BEKLİYOR: maestro-panel", c)
        self.assertEqual(self.ikili(), ("kitaplik v2\n", "kabuk v2\n"))
        self.assertEqual(oku(self.d.fs(EV + "/maestro-panel/panel.py")), "panel v1\n")
        self.assertEqual(self.bekleyen()[-1][1], ["maestro-panel"])

    def test_geri_al_grubun_bir_uyesi_geri_konamazsa_hicbiri_konmaz(self):
        """Kitaplığın yedeği bozuk: kabuk da geri konmaz (yeni kabuk + eski kitaplık kalmasın); grup dışı dosya geri konur."""
        self.yeni_surum()
        self.d.uzak_yaz("sunucu/pi/lib/modul.py", "modul v2\n")
        self.assertEqual(self.calis("uygula")[0], g.TAMAM)
        run = self.calistirmalar()[-1]
        yaz(os.path.join(self.yedek_kok(), run) + self.KITAPLIK, "")
        kod, c = self.calis("geri-al")
        self.assertEqual(kod, g.HATA, c)
        self.assertIn("%s: grup kimlik (birlikte kurulur) GERİ KONMADI" % self.KABUK, c)
        self.assertEqual(self.ikili(), ("kitaplik v2\n", "kabuk v2\n"))
        self.assertEqual(oku(self.d.fs(self.MODUL)), "modul v1\n")

    def test_geri_al_kabuk_geri_konamazsa_kitaplik_da_konmaz(self):
        self.yeni_surum()
        self.assertEqual(self.calis("uygula")[0], g.TAMAM)
        self.d.install_hata = self.KABUK
        kod, c = self.calis("geri-al")
        self.assertEqual(kod, g.HATA, c)
        self.assertIn("%s: grup kimlik (birlikte kurulur) GERİ KONMADI" % self.KITAPLIK, c)
        self.assertEqual(self.ikili(), ("kitaplik v2\n", "kabuk v2\n"))


class MerkezAyari(Temel):
    """Merkezin birimi ayar.py ile başlar: ayar.py birimden ve yeniden başlatmadan önce yerinde olmalı. Gerçek harita kullanılır."""
    AYAR, SEMA = "/usr/local/lib/maestro/ayar.py", "/usr/local/lib/maestro/ayar-sema.json"
    BIRIM = EV + "/.config/systemd/user/maestro-merkez.service"
    M = ("kullanici", "maestro-merkez")

    def setUp(self):
        super().setUp()
        self.d.uzak_yaz("sunucu/pi/systemd/kullanici/maestro-merkez.service", "birim v1\n")
        self.d.uzak_yaz(g.HARITA, oku(os.path.join(DEPO_KOKU, g.HARITA)))
        self.kurulu_yap()
        self.d.birimler[self.M] = "active"
        self.d.uzak_yaz("sunucu/pi/lib/ayar.py", "ayar v1\n")
        self.d.uzak_yaz("sunucu/pi/lib/ayar-sema.json", "{}\n")
        self.d.uzak_yaz("sunucu/pi/systemd/kullanici/maestro-merkez.service", "birim v2: ayar.py calistir merkez\n")
        self.d.cokme = lambda ad: ("ayar.py" in oku(self.d.fs(self.BIRIM)) and "merkez" in ad
                                   and not (os.path.exists(self.d.fs(self.AYAR)) and os.path.exists(self.d.fs(self.SEMA))))

    def test_ayar_birimden_ve_baslatmadan_once(self):
        kod, c = self.calis("uygula")
        self.assertEqual(kod, g.TAMAM, c)
        self.assertEqual(oku(self.d.fs(self.BIRIM)), "birim v2: ayar.py calistir merkez\n")
        self.assertEqual([x["hedef"] for x in self.kayit(self.calistirmalar()[-1])["dosyalar"]], [self.AYAR, self.SEMA, self.BIRIM])
        s = [" ".join(x).replace("\\", "/") for x in self.d.cagrilar]
        yer = [next(n for n, x in enumerate(s) if parca in x) for parca in (
            self.AYAR + g.GECICI_EK, self.SEMA + g.GECICI_EK, "daemon-reload", "restart maestro-merkez")]
        self.assertEqual(yer, sorted(yer), s)

    def test_ayar_kurulamazsa_birim_de_kurulmaz(self):
        self.d.install_hata = self.AYAR
        kod, c = self.calis("uygula")
        self.assertEqual(kod, g.HATA, c)
        self.assertEqual((oku(self.d.fs(self.BIRIM)), os.path.exists(self.d.fs(self.AYAR)), self.d.restartlar()), ("birim v1\n", False, []))

    def test_yalniz_birim_istenirse_merkez_eski_birimle_kalir(self):
        """Ayar katmanı olmadan yalnız birim kurulursa merkez kalkamaz: sağlık denetimi eski birimi geri koyar, merkez çalışır kalır."""
        kod, c = self.calis("uygula", "--yalniz", "*maestro-merkez.service")
        self.assertEqual(kod, g.SAGLIKSIZ, c)
        self.assertEqual((oku(self.d.fs(self.BIRIM)), self.d.birimler[self.M]), ("birim v1\n", "active"), c)


class PanelBilinmiyor(Temel):
    def test_saglik_yanit_vermezse_bos_sayilmaz(self):
        """Önemli 2: /saglik yanıt vermiyor = durum bilinmiyor; bilinmezken yeniden başlatma yok (bekleyen)."""
        self.kurulu_yap()
        self.d.birimler[("kullanici", "maestro-panel")] = "active"
        self.d.saglik_yok = True
        self.d.uzak_yaz("sunucu/pi/panel/panel.py", "panel v2\n")
        bas = self.d.an
        kod, c = self.calis("uygula", "--panel-bekle", "5")
        self.assertEqual(kod, g.BEKLIYOR, c)
        self.assertEqual(self.d.restartlar(), [])
        self.assertIn("/saglik yanıt vermiyor", c)
        self.assertIn("bilinmiyor", c)
        self.assertGreaterEqual(self.d.an - bas, 5 * 60)
        self.assertEqual(self.bekleyen(), [(self.calistirmalar()[-1], ["maestro-panel"])])
        self.d.saglik_yok = False
        kod, c = self.calis("yeniden-baslat")
        self.assertEqual(kod, g.TAMAM, c)
        self.assertEqual(self.d.restartlar(), ["maestro-panel"])

    def test_panel_mesgul_json_degilse_neden_doner(self):
        o = self.ortam()
        o.http = lambda url, z=5.0: (200, None, None)
        self.assertTrue(g.panel_mesgul(o))
        o.http = lambda url, z=5.0: (0, None, "timed out")
        self.assertIn("bilinmiyor", g.panel_mesgul(o)[0])
        o.http = lambda url, z=5.0: (200, {"ok": True, "claude": {"mesgul": False}, "kuyruk": 0, "bekleyen_kart": 0, "arkaplan": 0}, None)
        self.assertEqual(g.panel_mesgul(o), [])


class Bekleyen(Temel):
    def bekleyen_yap(self, *ek):
        self.kurulu_yap()
        self.d.birimler[("kullanici", "maestro-panel")] = "active"
        self.d.mesgul_kadar = float("inf")
        self.d.uzak_yaz("sunucu/pi/panel/panel.py", "panel v2\n")
        for rel, metin in ek:
            self.d.uzak_yaz(rel, metin)
        kod, c = self.calis("uygula", "--panel-bekle", "0")
        self.assertEqual(kod, g.BEKLIYOR, c)

    def test_durum_ve_gunluk_fark_her_seferinde_soyler_yeniden_baslat_tamamlar(self):
        """Önemli 3: disk ile çalışan süreç ayrıştı: durum ve günlük fark her seferinde söyler; yeniden-baslat tamamlar."""
        self.bekleyen_yap()
        for _ in range(2):
            kod, c = self.calis("durum")
            self.assertEqual(kod, g.FARK_VAR, c)
            self.assertIn("bekleyen yeniden başlatma: maestro-panel", c)
            self.assertIn("maestro-guncelle yeniden-baslat", c)
            kod, c = self.calis("fark", "--bildir")
            self.assertEqual(kod, g.FARK_VAR, c)
            self.assertIn("bekleyen yeniden başlatma: maestro-panel", c)
        self.assertEqual(self.d.slack_cagri, ["chat.postMessage"])          # bildirildi; aynı durum yinelenmez
        self.assertIn("bekleyen yeniden başlatma", self.durum()["bildirim"]["fark"]["baslik"])
        kod, c = self.calis("yeniden-baslat", "--panel-bekle", "0")         # hâlâ meşgul
        self.assertEqual(kod, g.BEKLIYOR, c)
        self.assertEqual(self.d.restartlar(), [])
        self.d.mesgul_kadar = 0
        kod, c = self.calis("yeniden-baslat")
        self.assertEqual(kod, g.TAMAM, c)
        self.assertEqual(self.d.restartlar(), ["maestro-panel"])
        self.assertEqual(self.bekleyen(), [])
        kod, c = self.calis("durum")
        self.assertNotIn("bekleyen yeniden başlatma", c)
        kod, c = self.calis("yeniden-baslat")
        self.assertEqual(kod, g.TAMAM, c)
        self.assertIn("Bekleyen yeniden başlatma yok.", c)
        self.assertEqual(self.calis("fark", "--bildir")[0], g.TAMAM)
        self.assertEqual(self.d.slack_cagri, ["chat.postMessage", "chat.update"])

    def test_yeniden_baslat_statigi_panelle_kurar(self):
        self.bekleyen_yap(("sunucu/pi/panel/static/app.js", "app v2\n"))
        self.assertEqual(oku(self.d.fs(EV + "/maestro-panel/static/app.js")), "app v1\n")
        self.d.mesgul_kadar = 0
        kod, c = self.calis("yeniden-baslat")
        self.assertEqual(kod, g.TAMAM, c)
        self.assertEqual(oku(self.d.fs(EV + "/maestro-panel/static/app.js")), "app v2\n")
        self.assertEqual(self.d.restartlar(), ["maestro-panel"])

    def test_yeniden_baslat_depo_degistiyse_eski_statikle_baslatmaz(self):
        self.bekleyen_yap(("sunucu/pi/panel/static/app.js", "app v2\n"))
        self.d.uzak_yaz("sunucu/pi/panel/static/app.js", "app v3\n")
        self.assertEqual(self.calis("fark")[0], g.FARK_VAR)                 # günlük fark depoyu çekti
        self.d.mesgul_kadar = 0
        kod, c = self.calis("yeniden-baslat")
        self.assertEqual(kod, g.HATA, c)
        self.assertIn("depo o çalıştırmadan", c)
        self.assertEqual(self.d.restartlar(), [])
        self.assertEqual(oku(self.d.fs(EV + "/maestro-panel/static/app.js")), "app v1\n")
        kod, c = self.calis("uygula")
        self.assertEqual(kod, g.TAMAM, c)
        self.assertEqual(oku(self.d.fs(EV + "/maestro-panel/static/app.js")), "app v3\n")
        self.assertEqual(self.d.restartlar(), ["maestro-panel"])


class DurumDosyasi(Temel):
    """Önemli 4: okunamayan durum dosyasında araç durur (hiçbir şey kurmaz, dosyalara dokunmaz); yazma atomik, önceki kopya durur."""

    def yol(self):
        return self.d.fs(EV + "/.local/state/maestro/guncelle.json")

    def test_bozuk_durumda_hicbir_sey_yapilmaz(self):
        self.kurulu_yap()
        self.d.uzak_yaz("sunucu/pi/panel/panel.py", "panel v2\n")
        self.assertEqual(self.calis("fark")[0], g.FARK_VAR)
        self.assertTrue(os.path.exists(self.yol() + ".onceki"))
        for bozuk in ('{"taban": {"x": "y"}, "bekleyen": [', "[]", '{"bekleyen": {"a": 1}}', '{"taban": ["x"]}',
                      '{"bekleyen": [{"calistirma": "x"}]}', "\0\0\0"):
            yaz(self.yol(), bozuk)
            for argv in (["uygula"], ["uygula", "--zorla", "--hepsi"], ["fark"], ["fark", "--bildir"], ["geri-al"],
                         ["kur", "~/maestro-panel/panel.py"], ["koru", "~/maestro-panel/panel.py"], ["yeniden-baslat"], ["durum"]):
                with self.subTest(bozuk=bozuk, argv=argv):
                    kod, c = self.calis(*argv)
                    self.assertEqual(kod, g.HATA, c)
                    self.assertIn("durum dosyası okunamadı", c)
                    self.assertIn("HİÇBİR ŞEY YAPILMADI", c)
                    self.assertIn("guncelle.json.onceki", c)
                    self.assertEqual(self.d.cagrilar, [])                    # ağ, sudo, install, systemctl yok
                    self.assertEqual(oku(self.yol()), bozuk)                  # bozuk dosyaya dokunulmadı
                    self.assertEqual(oku(self.d.fs(EV + "/maestro-panel/panel.py")), "panel v1\n")
        self.assertEqual(self.d.slack_cagri, [])
        shutil.copy(self.yol() + ".onceki", self.yol())                    # iletideki kurtarma yolu
        kod, c = self.calis("uygula")
        self.assertEqual(kod, g.TAMAM, c)
        self.assertEqual(oku(self.d.fs(EV + "/maestro-panel/panel.py")), "panel v2\n")

    def test_ana_dosya_yok_onceki_varsa_durur(self):
        self.kurulu_yap()
        self.calis("fark")
        os.remove(self.yol())
        kod, c = self.calis("uygula")
        self.assertEqual(kod, g.HATA, c)
        self.assertIn("bir önceki kopyası var", c)
        self.assertEqual(self.d.cagrilar, [])
        self.assertFalse(os.path.exists(self.yol()))

    def test_onceki_kopya_ve_atomik_yazma(self):
        self.kurulu_yap()
        ilk = oku(self.yol())
        self.calis("fark")
        self.assertEqual(oku(self.yol() + ".onceki"), ilk)                  # çalıştırmanın başındaki sağlam hâl
        self.d.uzak_yaz("sunucu/pi/panel/panel.py", "panel v2\n")
        self.calis("fark")
        ikinci = oku(self.yol())
        self.assertEqual(self.calis("uygula")[0], g.TAMAM)                  # birden çok yazım: .onceki bir kez döner
        self.assertEqual(oku(self.yol() + ".onceki"), ikinci)
        once = oku(self.yol())
        asil = g.os.replace

        def boz(a, b):
            if os.path.normcase(os.path.normpath(b)) == os.path.normcase(os.path.normpath(self.yol())):
                raise OSError(errno.EIO, "yazılamadı")
            return asil(a, b)
        g.os.replace = boz
        err = io.StringIO()
        try:
            with contextlib.redirect_stderr(err):
                kod, c = self.calis("fark")
        finally:
            g.os.replace = asil
        self.assertEqual(kod, g.HATA, c)                                     # yazılamadı: sıfır olmayan çıkış
        self.assertEqual(oku(self.yol()), once)                              # yarım dosya yok, eski hâl yerinde
        json.loads(oku(self.yol()))
        kalan = [f for f in os.listdir(os.path.dirname(self.yol())) if f.endswith(".yeni")]
        self.assertEqual(kalan, [])


class Cikis(Temel):
    """Önemli 5: beklenmeyen her hata sıfır olmayan çıkış (2); 1 yalnız "fark var"."""

    def test_durum_yazilamazsa_2(self):
        self.kurulu_yap()
        asil = g.durum_kaydet

        def boz(o, d):
            raise PermissionError(13, "Permission denied")
        g.durum_kaydet = boz
        err = io.StringIO()
        try:
            with contextlib.redirect_stderr(err):
                kod, c = self.calis("fark")
        finally:
            g.durum_kaydet = asil
        self.assertEqual(kod, g.HATA, c)
        self.assertIn("PermissionError", err.getvalue())

    def test_kilit_acilamazsa_2(self):
        asil = g.Kilit

        class Bozuk:
            def __init__(self, yol):
                raise OSError(errno.EROFS, "Read-only file system")
        g.Kilit = Bozuk
        err = io.StringIO()
        try:
            with contextlib.redirect_stderr(err):
                kod, c = self.calis("fark")
        finally:
            g.Kilit = asil
        self.assertEqual(kod, g.HATA)
        self.assertIn("Read-only", err.getvalue())

    @unittest.skipUnless(os.name == "posix" and hasattr(os, "geteuid") and os.geteuid() != 0, "kip ile salt okunur klasör yalnız POSIX'te")
    def test_salt_okunur_durum_klasoru_2(self):
        self.kurulu_yap()
        dz = os.path.dirname(self.d.fs(EV + "/.local/state/maestro/guncelle.json"))
        os.chmod(dz, 0o500)
        err = io.StringIO()
        try:
            with contextlib.redirect_stderr(err):
                kod, c = self.calis("fark")
        finally:
            os.chmod(dz, 0o700)
        self.assertEqual(kod, g.HATA, c)

    def test_sarmalayici_beklenmeyen_hata_2_fark_var_1(self):
        d = tempfile.mkdtemp(prefix="sarmal-")
        try:
            os.makedirs(os.path.join(d, "bin"))
            shutil.copy(os.path.join(DEPO_KOKU, "sunucu/pi/bin/maestro-guncelle"), os.path.join(d, "bin", "maestro-guncelle"))
            for govde, beklenen in (("raise RuntimeError('beklenmedik')", 2), ("return 1", 1), ("return 0", 0),
                                    ("raise KeyboardInterrupt", 130), ("raise SystemExit(75)", 75)):
                yaz(os.path.join(d, "lib", "guncelle.py"), "def ana():\n    %s\n" % govde)
                p = subprocess.run([sys.executable, "-B", os.path.join(d, "bin", "maestro-guncelle"), "fark"], capture_output=True,
                                   timeout=60)                               # -B: aynı boylu sahte modülün eski .pyc'si okunmasın
                self.assertEqual(p.returncode, beklenen, (govde, p.stderr))
        finally:
            shutil.rmtree(d, ignore_errors=True)


class IlkCalistirma(Temel):
    """ENGEL-1: tabansız ilk çalıştırmada elle değişmiş dosyalar; fark HEDEF içerik farkı; koru; kur."""

    def test_fark_hedef_icerik_siniri_ve_tam_dosya(self):
        self.kurulu_yap(taban=False)
        panel = self.d.fs(EV + "/maestro-panel/panel.py")
        yaz(panel, "".join("satir %d\n" % i for i in range(150)))
        self.d.uzak_yaz("sunucu/pi/panel/panel.py", "".join(("satir %d degisti\n" if i % 4 == 0 else "satir %d\n") % i for i in range(150)))
        self.calis("fark")
        ag = len(self.d.ag)
        kod, c = self.calis("fark", EV + "/maestro-panel/panel.py")
        self.assertEqual(kod, g.FARK_VAR, c)
        self.assertEqual(len(self.d.ag), ag)                                # depo çekilmedi
        self.assertIn("durum: BİLİNMEYEN FARK", c)
        self.assertIn("fark: +38 -38 satır", c)
        self.assertIn("-satir 0\n", c)
        self.assertIn("+satir 0 degisti", c)
        self.assertNotIn("+satir 148 degisti", c)                           # ekranda sınırlı (ilk 80 satır)
        self.assertIn("satır daha", c)
        dosya = self.d.fs(EV + "/.local/state/maestro/guncelle-fark/home__ubden__maestro-panel__panel.py.diff")
        self.assertIn("tam fark (", c)
        tam = oku(dosya)
        self.assertIn("+satir 148 degisti", tam)                            # tamamı dosyada
        self.assertIn("-satir 148\n", tam)
        if os.name == "posix":
            self.assertEqual(os.stat(dosya).st_mode & 0o777, 0o600)
        self.assertNotIn("degisti", oku(panel))                              # Pi'deki dosyaya dokunulmadı

    def test_gizli_olabilecek_dosyada_icerik_yok(self):
        self.kurulu_yap(taban=False)
        self.d.uzak_yaz("sunucu/pi/panel/token_ayar.py", "DEPO_GIZLI_DEGER\n")
        yaz(self.d.fs(EV + "/maestro-panel/token_ayar.py"), "PI_GIZLI_DEGER\n")
        self.calis("fark")
        kod, c = self.calis("fark", "~/maestro-panel/token_ayar.py")
        self.assertEqual(kod, g.FARK_VAR, c)
        self.assertIn("İÇERİK GÖSTERİLMEDİ", c)
        self.assertNotIn("GIZLI_DEGER", c)
        self.assertIn("fark: +1 -1 satır", c)
        fd = self.d.fs(EV + "/.local/state/maestro/guncelle-fark")
        self.assertFalse([f for f in (os.listdir(fd) if os.path.isdir(fd) else []) if "token" in f])
        kod, c = self.calis("kur", "~/maestro-panel/token_ayar.py")        # inceleme (özetle) kurmaya yeter
        self.assertEqual(kod, g.TAMAM, c)
        self.assertNotIn("GIZLI_DEGER", c)

    def test_koru_pi_dekini_korur_depo_geride_raporlanir(self):
        self.kurulu_yap(taban=False)
        panel = self.d.fs(EV + "/maestro-panel/panel.py")
        yaz(panel, "elle\n")
        self.d.uzak_yaz("sunucu/pi/panel/panel.py", "panel v2\n")
        kod, c = self.calis("koru", "~/maestro-panel/panel.py")
        self.assertEqual(kod, g.HATA, c)
        self.assertIn("önce inceleyin", c)
        self.assertNotIn(EV + "/maestro-panel/panel.py", self.durum().get("korunan", {}))
        self.calis("fark", "~/maestro-panel/panel.py")
        kod, c = self.calis("koru", "~/maestro-panel/panel.py")
        self.assertEqual(kod, g.TAMAM, c)
        self.assertFalse([x for x in self.d.cagrilar if x[0] in ("sudo", "install", "mv", "cp", "ln", "rm", "chmod", "chown", "maestro-git")])
        self.assertEqual(oku(panel), "elle\n")
        kod, c = self.calis("fark")
        self.assertEqual(kod, g.FARK_VAR, c)
        self.assertIn("Pi'de değişmiş, korunuyor (koru denmişti", c)
        self.assertNotIn("BİLİNMEYEN FARK", c)
        kod, c = self.calis("uygula", "--zorla", "--hepsi")
        self.assertEqual(kod, g.TAMAM, c)
        self.assertIn("atlandı: Pi'de değişmiş, korunuyor", c)
        self.assertEqual(oku(panel), "elle\n")
        kod, c = self.calis("durum")
        self.assertIn("Pi'de değişmiş, korunuyor (1", c)
        self.d.uzak_yaz("sunucu/pi/panel/panel.py", "panel v3\n")             # depo daha da ilerledi: yine korunur, raporlanır
        kod, c = self.calis("fark", "--bildir")
        self.assertEqual(kod, g.FARK_VAR, c)
        self.assertIn("Pi'de değişmiş, korunuyor", c)
        self.assertEqual(self.d.slack_cagri, ["chat.postMessage"])
        yaz(panel, "elle 2\n")                                                # Pi'deki yeniden değişti: artık korunan değil
        kod, c = self.calis("fark")
        self.assertIn("Pi'de değişmiş (ne depodaki ne son kurulan", c)
        kod, c = self.calis("kur", "~/maestro-panel/panel.py")
        self.assertEqual(kod, g.HATA, c)                                     # yeni içerik incelenmedi
        self.calis("fark", "~/maestro-panel/panel.py")
        kod, c = self.calis("kur", "~/maestro-panel/panel.py")
        self.assertEqual(kod, g.TAMAM, c)
        self.assertEqual(oku(panel), "panel v3\n")
        self.assertNotIn(EV + "/maestro-panel/panel.py", self.durum().get("korunan", {}))

    def test_kur_ya_hepsi_ya_hicbiri_ve_kalip_yok(self):
        self.kurulu_yap()
        self.d.uzak_yaz("sunucu/pi/panel/panel.py", "panel v2\n")
        self.calis("fark")
        for argv in (["kur", "~/maestro-panel/panel.py", "~/yok.py"], ["kur", "~/maestro-panel/*.py"],
                     ["kur", "~/maestro-panel/panel.py", "~/araclar/muzik/sakin.py-yok"]):
            kod, c = self.calis(*argv)
            self.assertEqual(kod, g.HATA, (argv, c))
            self.assertEqual(oku(self.d.fs(EV + "/maestro-panel/panel.py")), "panel v1\n")
            self.assertFalse([x for x in self.d.cagrilar if "install" in x])
        kod, c = self.calis("kur", "sunucu/pi/panel/panel.py")                 # depo yolu da olur; farklı (taban var): inceleme gerekmez
        self.assertEqual(kod, g.TAMAM, c)
        self.assertEqual(oku(self.d.fs(EV + "/maestro-panel/panel.py")), "panel v2\n")

    def test_geri_alma_korunani_geri_getirir(self):
        self.kurulu_yap(taban=False)
        panel = self.d.fs(EV + "/maestro-panel/panel.py")
        yaz(panel, "elle\n")
        self.d.uzak_yaz("sunucu/pi/panel/panel.py", "panel v2\n")
        self.calis("fark")
        self.calis("fark", "~/maestro-panel/panel.py")
        self.assertEqual(self.calis("koru", "~/maestro-panel/panel.py")[0], g.TAMAM)
        self.assertEqual(self.calis("kur", "~/maestro-panel/panel.py")[0], g.TAMAM)
        self.assertEqual(oku(panel), "panel v2\n")
        self.assertEqual(self.calis("geri-al")[0], g.TAMAM)
        self.assertEqual(oku(panel), "elle\n")
        self.assertIn(EV + "/maestro-panel/panel.py", self.durum()["korunan"])
        kod, c = self.calis("uygula")                                        # yeniden korunuyor: uygula kurmaz
        self.assertEqual(oku(panel), "elle\n")


class SaltOkur(Temel):
    """Kabul ölçütü 5: fark ve durum Pi'de hiçbir dosyayı değiştirmez (yalnız kendi durum/günlük dosyası); durum hiçbir şey yazmaz."""

    def anlik(self, haric=(EV + "/.local/state/maestro", EV + "/depolar")):
        s = {}
        for kok, dizinler, dosyalar in os.walk(self.d.pi):
            for f in dosyalar + dizinler:
                p = os.path.join(kok, f)
                rel = "/" + os.path.relpath(p, self.d.pi).replace(os.sep, "/")
                if any(rel == h or rel.startswith(h + "/") for h in haric):
                    continue
                st = os.lstat(p)
                icerik = None
                if os.path.isfile(p) and not os.path.islink(p):
                    with open(p, "rb") as fh:
                        icerik = fh.read()
                s[rel] = (st.st_mode, st.st_size, st.st_mtime_ns, icerik, os.readlink(p) if os.path.islink(p) else None)
        return s

    def test_fark_ve_durum_pi_dosyalarina_dokunmaz(self):
        self.kurulu_yap()
        self.d.uzak_yaz("sunucu/pi/panel/panel.py", "panel v2\n")
        yaz(self.d.fs(EV + "/maestro-slack/slack.py"), "elle\n")
        os.remove(self.d.fs("/usr/local/bin/maestro-x"))
        yaz(self.d.fs("/usr/local/lib/maestro/modul.py" + g.GECICI_EK), "yarım\n")
        once = self.anlik()
        for argv in (["fark"], ["fark", "--json"], ["fark", "--bildir"], ["fark", "~/maestro-slack/slack.py", "~/maestro-panel/panel.py"],
                     ["durum"]):
            kod, c = self.calis(*argv)
            self.assertIn(kod, (g.TAMAM, g.FARK_VAR), (argv, c))
            self.assertEqual(self.anlik(), once, argv)
            self.assertFalse([x for x in self.d.cagrilar if x[0] in ("sudo", "install", "mv", "cp", "ln", "rm", "chmod", "chown", "systemctl")],
                             argv)
        tam = self.anlik(haric=())
        ag = len(self.d.ag)
        kod, c = self.calis("durum")                                         # durum: kendi dosyası dahil hiçbir şey yazmaz, ağ yok
        self.assertEqual(self.anlik(haric=()), tam)
        self.assertEqual(len(self.d.ag), ag)
        self.assertEqual(self.d.cagrilar, [])


class SigKlon(Temel):
    def test_son_kurulan_commit_sig_klonda_yoksa_gecmis_yok(self):
        self.kurulu_yap()
        self.assertEqual(self.calis("uygula")[0], g.TAMAM)                  # kurulu commit: m000001
        self.d.uzak_yaz("sunucu/pi/slack/slack.py", "slack v2\n")
        shutil.rmtree(self.d.fs(EV + "/depolar/maestro"))                   # yeniden sığ klonlanır (m000002'den)
        self.d.uzak_yaz("sunucu/pi/lib/modul.py", "modul v2\n")
        kod, c = self.calis("fark")
        self.assertEqual(kod, g.FARK_VAR, c)
        self.assertIn("geçmiş yok: son kurulan commit m000001 sığ klonda bulunmuyor", c)
        self.assertIn("farklı (2):", c)
        j = json.loads(self.calis("fark", "--json")[1])
        self.assertIn("geçmiş yok", j["commitler"]["maestro"]["not"])


def _git_var():
    try:
        return subprocess.run(["git", "--version"], capture_output=True, timeout=30).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


class GitTemel(Temel):
    """Gerçek git: güven dosyasındaki https adresleri url.<yerel>.insteadOf ile yerel 'uzak' depolara gider; sahte maestro-git yalnız
    izinli biçimleri gerçek git'e geçirir. Kimliksiz depoda düz git'in ağ çağrısı da self.d.ag'a yazılır."""

    def setUp(self):
        super().setUp()
        bos = os.path.join(self.gecici, "genel.gitconfig")
        import pathlib
        yaz(bos, "".join('[url "%s"]\n\tinsteadOf = %s\n' % (pathlib.Path(self.d.uzak[ad]).as_uri(), URL[ad]) for ad in self.d.uzak))
        self.genv = dict(os.environ, GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=bos, GIT_TERMINAL_PROMPT="0",
                         GIT_CONFIG_COUNT="2", GIT_CONFIG_KEY_0="core.autocrlf", GIT_CONFIG_VALUE_0="false",
                         GIT_CONFIG_KEY_1="protocol.file.allow", GIT_CONFIG_VALUE_1="always")
        for k in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE"):
            self.genv.pop(k, None)
        for ad, yol in self.d.uzak.items():
            self.git("init", "-q", yol)
            self.git("-C", yol, "checkout", "-q", "-b", "main")
            self.commit(ad, "ilk")
        self.izinsiz = []
        asil = self.d.calistir

        def cal(argv, z=30, girdi=None):
            a = argv[1:] if argv[0] == "sudo" else argv
            argv = yalin(argv)
            if a[0] == "maestro-git":
                self.d.cagrilar.append(list(argv))
                self.d.ag.append(list(a))
                r = a[1:]
                klon = r[:-2] in [list(g.KLON), list(g.KLON_IMZALI)] and r[-2] in URL.values()
                cek = r[0] == "-C" and r[2:] in [list(g.CEK), list(g.CEK_IMZALI)]
                if not (klon or cek):
                    self.izinsiz.append(r)
                    return 2, "", "maestro-git: izinsiz biçim"
                return self.git_cal(r)
            if a[0] == "git":
                self.d.cagrilar.append(list(argv))
                if "clone" in a or "fetch" in a or "pull" in a:
                    self.d.ag.append(list(a))
                return self.git_cal(a[1:])
            return asil(argv, z, girdi)
        self.d.calistir = cal

    def git_cal(self, r):
        p = subprocess.run(["git"] + list(r), env=self.genv, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=300)
        return p.returncode, p.stdout, p.stderr

    def git(self, *r):
        kod, out, err = self.git_cal(r)
        self.assertEqual(kod, 0, (r, err))
        return out

    def commit(self, ad, ileti):
        yol = self.d.uzak[ad]
        self.git("-C", yol, "add", "-A")
        self.git("-C", yol, "-c", "user.name=sinama", "-c", "user.email=sinama@ornek", "commit", "-q", "--allow-empty", "-m", ileti)
        return self.git("-C", yol, "rev-parse", "HEAD").strip()


@unittest.skipUnless(_git_var(), "git yok")
class GercekGit(GitTemel):
    """Kabul ölçütü 3 (uçtan uca), imza denetimi kapalı. İlk çalıştırma: Pi'de üç dosya elle değişmiş, taban yok."""

    def test_ilk_calistirma_uc_elle_degismis_dosya(self):
        ogeler, _ = g.plan_kur(HARITA["girdiler"] + OZEL_HARITA["girdiler"], {"maestro": sorted(DEPO_MAESTRO), OZEL: sorted(DEPO_OZEL)}, EV)
        depo = dict(DEPO_MAESTRO, **DEPO_OZEL)
        for x in ogeler:                                                     # Pi elle kurulmuş: depoyla aynı
            yaz(self.d.fs(x["hedef"]), depo[x["kaynak"]])
        a, b, c3 = EV + "/maestro-panel/panel.py", "/usr/local/lib/maestro/modul.py", EV + "/maestro-slack/slack.py"
        for h, m in ((a, "panel elle\n"), (b, "modul elle\n"), (c3, "slack elle\n")):
            yaz(self.d.fs(h), m)
        for h in ("/usr/local/bin/maestro-x", EV + "/maestro-panel/static/app.js"):  # Pi'de eksik: güvenle kurulur
            os.remove(self.d.fs(h))
        yaz(os.path.join(self.d.uzak["maestro"], "BENIOKU.md"), "ikinci\n")
        ilk_commit = self.git("-C", self.d.uzak["maestro"], "rev-parse", "HEAD").strip()
        self.commit("maestro", "ikinci")                                     # sığ klon bu committen başlar; "ilk" klonda yok

        kod, c = self.calis("fark")
        self.assertEqual(kod, g.FARK_VAR, c)
        self.assertIn("BİLİNMEYEN FARK (taban kaydı yok, Pi'deki depodakinden farklı: Pi'de elle değişmiş olabilir; uygula ASLA kurmaz) (3):", c)
        for h in (a, b, c3):
            self.assertIn(h.replace(EV, "~"), c)
        self.assertIn("eksik (depoda var, Pi'de yok) (2):", c)
        m = self.d.fs(EV + "/depolar/maestro")
        self.assertEqual(self.git("-C", m, "rev-parse", "--is-shallow-repository").strip(), "true")
        self.assertEqual(self.git("-C", m, "rev-list", "--count", "HEAD").strip(), "1")
        kod, c = self.calis("fark", a, b, c3)
        self.assertEqual(kod, g.FARK_VAR, c)
        for satir in ("-panel elle", "+panel v1", "-modul elle", "+modul v1", "-slack elle", "+slack v1"):
            self.assertIn(satir, c)

        kod, c = self.calis("uygula")
        self.assertEqual(kod, g.FARK_VAR, c)
        self.assertIn("atlandı: BİLİNMEYEN FARK", c)
        self.assertEqual((oku(self.d.fs(a)), oku(self.d.fs(b)), oku(self.d.fs(c3))), ("panel elle\n", "modul elle\n", "slack elle\n"))
        self.assertEqual(oku(self.d.fs("/usr/local/bin/maestro-x")), DEPO_MAESTRO["sunucu/pi/bin/maestro-x"])
        self.assertEqual(oku(self.d.fs(EV + "/maestro-panel/static/app.js")), "app v1\n")

        kod, c = self.calis("kur", a)
        self.assertEqual(kod, g.TAMAM, c)
        self.assertEqual(oku(self.d.fs(a)), "panel v1\n")
        kod, c = self.calis("koru", b)
        self.assertEqual(kod, g.TAMAM, c)
        self.assertEqual(oku(self.d.fs(b)), "modul elle\n")

        runs = self.calistirmalar()
        kod, c = self.calis("uygula")                                        # ikinci uygula: yeni bir şey yapmaz
        self.assertEqual(kod, g.FARK_VAR, c)                                 # C kararı bekliyor
        self.assertIn("Kurulacak dosya yok", c)
        self.assertEqual(self.calistirmalar(), runs)
        self.assertFalse([x for x in self.d.cagrilar if "install" in x or "restart" in x])
        self.assertEqual((oku(self.d.fs(a)), oku(self.d.fs(b)), oku(self.d.fs(c3))), ("panel v1\n", "modul elle\n", "slack elle\n"))
        kod, c = self.calis("fark")
        self.assertIn("Pi'de değişmiş, korunuyor (koru denmişti", c)
        self.assertIn("BİLİNMEYEN FARK (taban kaydı yok, Pi'deki depodakinden farklı: Pi'de elle değişmiş olabilir; uygula ASLA kurmaz) (1):", c)

        yaz(os.path.join(self.d.uzak["maestro"], "sunucu/pi/panel/panel.py"), "panel v2\n")   # sığ klonda yeni commit: geçmiş var
        self.commit("maestro", "panel: v2")
        kod, c = self.calis("fark")
        self.assertIn("(1 commit)", c)
        self.assertIn("panel: v2", c)
        d = self.durum()
        self.assertNotIn("kurulu_commit", d)                                 # C karar bekliyor: hiçbir kurulum tam sayılmadı
        d.setdefault("kurulu_commit", {})["maestro"] = ilk_commit                           # klondan önceki commit: sığ klonda yok
        yaz(self.d.fs(EV + "/.local/state/maestro/guncelle.json"), json.dumps(d))
        kod, c = self.calis("fark")
        self.assertIn("geçmiş yok: son kurulan commit %s sığ klonda bulunmuyor" % ilk_commit[:7], c)
        self.assertEqual(self.izinsiz, [])
        for x in self.d.ag:
            self.assertFalse(any("filter" in y for y in x), x)


    # --- ana dala dönüş (2026-12-22): uzakta silinmiş dalda kalan kopya her gün "no such ref was fetched" ile düşüyordu
    def dalda_birak(self):
        self.kurulu_yap()
        m = self.d.fs(EV + "/depolar/maestro")
        self.git("-C", m, "checkout", "-q", "-b", "belge/silinmis")
        self.git("-C", m, "config", "branch.belge/silinmis.remote", "origin")
        self.git("-C", m, "config", "branch.belge/silinmis.merge", "refs/heads/belge/silinmis")
        yaz(os.path.join(self.d.uzak["maestro"], "sunucu/pi/panel/panel.py"), "panel v2\n")
        return m, self.commit("maestro", "panel: v2")

    def test_silinmis_dalda_temiz_kopya_ana_dala_doner(self):
        m, yeni = self.dalda_birak()
        with contextlib.redirect_stderr(io.StringIO()) as hata:
            kod, c = self.calis("fark")
        self.assertEqual(kod, g.FARK_VAR, c)
        self.assertIn("main dalına dönüldü", hata.getvalue())
        self.assertEqual(self.git("-C", m, "symbolic-ref", "--short", "HEAD").strip(), "main")
        self.assertEqual(self.git("-C", m, "rev-parse", "HEAD").strip(), yeni)
        self.assertIn("belge/silinmis", self.git("-C", m, "branch"))         # dal silinmez

    def test_kirli_dala_dokunulmaz_acik_ileti(self):
        m, _ = self.dalda_birak()
        once = self.git("-C", m, "rev-parse", "HEAD")
        yaz(os.path.join(m, "sunucu/pi/panel/panel.py"), "yarim is\n")
        n = len(self.d.ag)
        kod, c = self.calis("fark", "--bildir")
        self.assertEqual(kod, g.HATA)
        self.assertIn("belge/silinmis dalında ve kaydedilmemiş değişiklik var (1 dosya)", c)
        self.assertIn("checkout main", c)
        self.assertEqual(oku(os.path.join(m, "sunucu/pi/panel/panel.py")), "yarim is\n")
        self.assertEqual((self.git("-C", m, "symbolic-ref", "--short", "HEAD").strip(), self.git("-C", m, "rev-parse", "HEAD")),
                         ("belge/silinmis", once))
        self.assertEqual(len(self.d.ag), n)                                  # ağa çıkılmadı
        self.assertEqual(self.d.slack_cagri, ["chat.postMessage"])
        self.calis("fark", "--bildir")
        self.assertEqual(self.d.slack_cagri, ["chat.postMessage"])           # aynı neden yinelenmez

    def test_ayrik_head(self):
        m, yeni = self.dalda_birak()
        self.git("-C", m, "checkout", "-q", "--detach")
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(self.calis("fark")[0], g.FARK_VAR)              # commit bir dalda: güvenle dönülür
        self.assertEqual(self.git("-C", m, "rev-parse", "HEAD").strip(), yeni)
        self.git("-C", m, "checkout", "-q", "--detach")
        self.git("-C", m, "-c", "user.name=s", "-c", "user.email=s@ornek", "commit", "-q", "--allow-empty", "-m", "sahipsiz")
        once = self.git("-C", m, "rev-parse", "HEAD")
        kod, c = self.calis("fark")
        self.assertEqual(kod, g.HATA)
        self.assertIn("hiçbir dalda yok", c)
        self.assertEqual(self.git("-C", m, "rev-parse", "HEAD"), once)

    def test_yok_sayilan_yerel_dosya_ezilmez(self):
        """PR #28 QA: yan dalın yok saydığı ama main'de izlenen yerel dosyanın üstüne checkout sessizce yazıyordu."""
        self.kurulu_yap()
        m = self.d.fs(EV + "/depolar/maestro")
        self.git("-C", m, "checkout", "-q", "-b", "yan")
        self.git("-C", m, "rm", "-q", "--cached", "sunucu/pi/panel/panel.py")
        yaz(os.path.join(m, ".gitignore"), "panel.py\nserbest.txt\n")
        self.git("-C", m, "add", ".gitignore")
        self.git("-C", m, "-c", "user.name=s", "-c", "user.email=s@ornek", "commit", "-q", "-m", "yan")
        yerel = os.path.join(m, "sunucu/pi/panel/panel.py")
        yaz(yerel, "yerel, tek kopya\n")
        yaz(os.path.join(m, "serbest.txt"), "main'de yok\n")
        n = len(self.d.ag)
        kod, c = self.calis("fark")
        self.assertEqual(oku(yerel), "yerel, tek kopya\n")
        self.assertEqual(kod, g.HATA, c)
        self.assertIn("üstüne yazılacaktı", c)
        self.assertIn("sunucu/pi/panel/panel.py", c)
        self.assertEqual(self.git("-C", m, "symbolic-ref", "--short", "HEAD").strip(), "yan")
        self.assertEqual(len(self.d.ag), n)                                  # ağa çıkılmadı
        os.rename(yerel, yerel + ".sakla")                                   # sahibi taşıdı: main'de karşılığı olmayanlar engel değil
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertIn(self.calis("fark")[0], (g.TAMAM, g.FARK_VAR))
        self.assertEqual(self.git("-C", m, "symbolic-ref", "--short", "HEAD").strip(), "main")
        self.assertEqual(oku(os.path.join(m, "serbest.txt")), "main'de yok\n")

    def test_ayrik_head_etiket_dal_sayilmaz(self):
        self.kurulu_yap()
        m = self.d.fs(EV + "/depolar/maestro")
        self.git("-C", m, "checkout", "-q", "--detach")
        self.git("-C", m, "-c", "user.name=s", "-c", "user.email=s@ornek", "commit", "-q", "--allow-empty", "-m", "sahipsiz")
        self.git("-C", m, "tag", "yalniz-etiket")
        once = self.git("-C", m, "rev-parse", "HEAD")
        kod, c = self.calis("fark")
        self.assertEqual(kod, g.HATA)
        self.assertIn("hiçbir dalda yok", c)
        self.assertEqual(self.git("-C", m, "rev-parse", "HEAD"), once)

    def test_ertelenen_yeniden_baslatma_sagliksizsa_surum_eskiye_doner(self):
        """PR #28 QA: uygula çıkış 3, sonra yeniden-baslat sağlıksız: dosyalar geri dönüyor, sürüm yeni kalıyordu."""
        uzak = self.d.uzak["maestro"]
        self.git("-C", uzak, "tag", "v1.0.0")
        self.kurulu_yap()
        self.d.birimler[("kullanici", "maestro-panel")] = "active"
        self.assertEqual(self.calis("uygula")[0], g.TAMAM)
        yol = self.d.fs(EV + "/.local/state/maestro/kurulu-surum.json")
        ilk, ilk_commit = json.loads(oku(yol)), self.durum()["kurulu_commit"]
        self.assertEqual(ilk["surum"], "1.0.0")
        self.d.mesgul_kadar = float("inf")
        for n in (2, 3):                                                     # üst üste iki ertelenen kurulum
            yaz(os.path.join(uzak, "sunucu/pi/panel/panel.py"), "panel v%d\n" % n)
            self.commit("maestro", "panel: v%d" % n)
            self.git("-C", uzak, "tag", "v%d.0.0" % n)
            self.git("-C", self.d.fs(EV + "/depolar/maestro"), "fetch", "-q", "--tags", "origin")
            self.assertEqual(self.calis("uygula")[0], g.BEKLIYOR)
        self.assertEqual(json.loads(oku(yol))["surum"], "3.0.0")
        self.d.mesgul_kadar = 0
        self.d.cokme = lambda ad: oku(self.d.fs(EV + "/maestro-panel/panel.py")) == "panel v3\n"
        kod, c = self.calis("yeniden-baslat")
        self.assertEqual(kod, g.SAGLIKSIZ, c)
        self.assertEqual(oku(self.d.fs(EV + "/maestro-panel/panel.py")), "panel v1\n")
        self.assertEqual(json.loads(oku(yol)), ilk)
        self.assertEqual(self.durum()["kurulu_commit"], ilk_commit)

    def test_surum_en_yakin_etiketten(self):
        self.git("-C", self.d.uzak["maestro"], "tag", "v1.2.3")
        self.git("-C", self.d.uzak["maestro"], "tag", "baska-etiket")
        self.kurulu_yap()
        yaz(os.path.join(self.d.uzak["maestro"], "sunucu/pi/panel/panel.py"), "panel v2\n")
        yeni = self.commit("maestro", "panel: v2")
        self.assertEqual(self.calis("uygula")[0], g.TAMAM)
        s = json.loads(oku(self.d.fs(EV + "/.local/state/maestro/kurulu-surum.json")))
        self.assertEqual((s["surum"], s["commit"]), ("1.2.3", yeni[:7]))


class KuruluSurum(Temel):
    """kurulu-surum.json (2026-12-22): panel /saglik "surum" alanı bunu okur."""

    def surum(self):
        yol = self.d.fs(EV + "/.local/state/maestro/kurulu-surum.json")
        return json.loads(oku(yol)) if os.path.exists(yol) else None

    def test_uygula_yazar_fark_ve_kismi_kurulum_yazmaz(self):
        self.kurulu_yap()
        self.d.uzak_yaz("sunucu/pi/lib/modul.py", "modul v2\n")
        self.calis("fark")
        self.calis("uygula", "--yalniz", "*modul*")
        self.assertIsNone(self.surum())
        kod, c = self.calis("uygula")                                        # kurulacak dosya yok: yine de sürüm bilinir
        self.assertEqual(kod, g.TAMAM, c)
        s = self.surum()
        self.assertEqual((sorted(s), s["surum"], s["commit"]), (["commit", "surum", "tarih"], "0.7.24", sha("maestro", 2)[:7]))
        self.assertRegex(s["tarih"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d[+-]\d{4}$")
        self.calis("uygula")
        self.assertEqual(self.surum(), s)                                    # aynı commit: tarih değişmez

    def test_etiket_yoksa_surum_null(self):
        self.kurulu_yap()
        self.d.etiket = None
        self.calis("uygula")
        self.assertEqual((self.surum()["surum"], self.surum()["commit"]), (None, sha("maestro", 1)[:7]))

    def test_surum_yazilirken_kesilirse_geri_al_eski_surumu_bulur(self):
        """Yeni sürüm diske yazıldı, ardından süreç kesildi (kurulu_commit'ten önce ya da sonra)."""
        for kesilen, v in (("surum_yaz", 2), ("durum_kaydet", 3)):
            with self.subTest(kesilen=kesilen):
                if v == 2:
                    self.kurulu_yap()
                    self.calis("uygula")
                ilk, ilk_commit = self.surum(), self.durum()["kurulu_commit"]
                self.d.uzak_yaz("sunucu/pi/lib/modul.py", "modul v%d\n" % v)
                asil = getattr(g, kesilen)

                def kes(o, x):
                    asil(o, x)
                    if self.surum() != ilk:                                  # yeni sürüm yazıldıktan sonraki ilk çağrı
                        raise g.GuncelleHatasi("kesildi")
                with mock.patch.object(g, kesilen, kes):
                    self.assertEqual(self.calis("uygula")[0], g.HATA)
                self.assertNotEqual(self.surum(), ilk)
                kod, c = self.calis("geri-al")
                self.assertEqual(kod, g.TAMAM, c)
                self.assertEqual((self.surum(), self.durum()["kurulu_commit"]), (ilk, ilk_commit))

    def test_sagliksiz_geri_alinirsa_ve_elle_geri_alda_eski_surum(self):
        self.kurulu_yap()
        self.d.birimler[("kullanici", "maestro-panel")] = "active"
        self.calis("uygula")
        ilk = self.surum()
        self.d.uzak_yaz("sunucu/pi/panel/panel.py", "panel v2\n")
        self.d.etiket = "v0.8.0"
        self.d.cokme = lambda ad: oku(self.d.fs(EV + "/maestro-panel/panel.py")) == "panel v2\n"
        ilk_commit = self.durum()["kurulu_commit"]
        self.assertEqual(self.calis("uygula")[0], g.SAGLIKSIZ)
        self.assertEqual((self.surum(), self.durum()["kurulu_commit"]), (ilk, ilk_commit))
        self.d.cokme = None
        self.assertEqual(self.calis("uygula")[0], g.TAMAM)
        self.assertEqual(self.surum()["surum"], "0.8.0")
        self.assertEqual(self.calis("geri-al")[0], g.TAMAM)
        self.assertEqual((self.surum(), self.durum()["kurulu_commit"]), (ilk, ilk_commit))


# ------------------------------------------------------------------------------------------------ 4. tur: üçüncü gözden geçirmenin şartları
# Toctou, BaslatmaSiniri, YedekDogrulama, OkunamazBag, PanelYaris gözden geçirenin sınamalarından uyarlandı (test_gg3_ek.py).
class Toctou(Temel):
    def test_statik_panel_beklerken_pi_de_degisirse_ezilmez(self):
        """Şart 1: uygula static/'i "farklı" sınıflar, panelin boşalmasını bekler; bu arada Maestro Pi'de static dosyayı düzenler.
        O dosya kurulmaz ("Pi'de değişmiş (kurulum sırasında)"), çıkış sıfır değil; ötekiler kurulur."""
        self.kurulu_yap()
        d = self.d
        d.birimler[("kullanici", "maestro-panel")] = "active"
        d.uzak_yaz("sunucu/pi/panel/panel.py", "panel v2\n")
        d.uzak_yaz("sunucu/pi/panel/static/app.js", "app v2\n")
        d.mesgul_kadar = d.an + 600                                          # panel 10 dk meşgul (tur sürüyor)
        statik = d.fs(EV + "/maestro-panel/static/app.js")
        asil, bayrak = d.uyu, []

        def uyu(sn):
            if not bayrak:                                                   # bekleme sırasında Maestro static dosyayı düzenliyor
                yaz(statik, "Maestro'nun Pi'de yaptigi duzenleme\n")
                bayrak.append(1)
            asil(sn)
        d.uyu = uyu
        kod, c = self.calis("uygula", "--panel-bekle", "30")
        self.assertEqual(oku(statik), "Maestro'nun Pi'de yaptigi duzenleme\n", c)
        self.assertEqual(kod, g.FARK_VAR, c)
        self.assertIn("KURULMADI: Pi'de değişmiş (kurulum sırasında): ~/maestro-panel/static/app.js", c)
        self.assertIn("UYARI: 1 dosya KURULMADI", c)
        self.assertEqual(oku(d.fs(EV + "/maestro-panel/panel.py")), "panel v2\n")          # öteki kuruldu
        self.assertEqual(d.restartlar(), ["maestro-panel"])
        yedek = [f for _, _, fs in os.walk(self.yedek_kok()) for f in fs if f == "app.js"]
        self.assertEqual(yedek, [])                                          # kurulmadı, yedeklenmedi de
        kod, c = self.calis("fark")
        self.assertIn("Pi'de değişmiş (ne depodaki ne son kurulan", c)       # taban değişmedi: sonraki fark söyler
        self.assertIn("~/maestro-panel/static/app.js", c)

    def test_kur_hedef_yolunda_da_denetlenir(self):
        """Şart 1, kur HEDEF: incelemeden ve sınıflandırmadan sonra (kurulumdan hemen önce) Pi'de değişen dosya kurulmaz."""
        self.kurulu_yap(taban=False)
        panel = self.d.fs(EV + "/maestro-panel/panel.py")
        yaz(panel, "elle\n")
        self.calis("fark")
        self.calis("fark", "~/maestro-panel/panel.py")
        asil = g.bos_yer_denetle

        def araya(o, ogeler):                                                # kur sınıflandırdı; kurulumdan hemen önce Pi'de değişti
            yaz(panel, "elle, sonra yine degisti\n")
            return asil(o, ogeler)
        g.bos_yer_denetle = araya
        try:
            kod, c = self.calis("kur", "~/maestro-panel/panel.py")
        finally:
            g.bos_yer_denetle = asil
        self.assertEqual(kod, g.FARK_VAR, c)
        self.assertIn("KURULMADI: Pi'de değişmiş (kurulum sırasında): ~/maestro-panel/panel.py", c)
        self.assertEqual(oku(panel), "elle, sonra yine degisti\n")


class BaslatmaSiniri(Temel):
    """Şart 2. Pi birimleri: Restart=always, StartLimitBurst=3 / 600 sn. Hızlı çöken yeni kod sağlık beklemesi içinde başlatma
    sınırına takılır; sınırdaki birime restart reddedilir, reset-failed sonrası kabul edilir (sahte systemctl bunu taklit eder)."""

    def test_cokme_dongusunden_sonra_geri_alinan_panel_ayaga_kalkar(self):
        self.kurulu_yap()
        d = self.d
        d.baslatma_siniri = True
        d.birimler[("kullanici", "maestro-panel")] = "active"
        panel = d.fs(EV + "/maestro-panel/panel.py")
        d.cokme = lambda ad: ad == "maestro-panel" and oku(panel) == "panel v2\n"     # yalnız bozuk kodla çöker
        d.uzak_yaz("sunucu/pi/panel/panel.py", "panel v2\n")
        kod, c = self.calis("uygula")
        self.assertEqual(oku(panel), "panel v1\n")
        self.assertEqual(kod, g.SAGLIKSIZ, c)                                # geri alındı ve geri alınmış hâl sağlıklı
        self.assertEqual(d.birimler[("kullanici", "maestro-panel")], "active")
        self.assertEqual(d.reset, ["maestro-panel.service"])                 # yalnız geri alınan birim için
        self.assertIn("geri alındıktan sonra maestro-panel (sağlıksızdı, beklemeden): tamam", c)
        self.assertNotIn("hata", self.durum())

    def test_reset_failed_yalniz_geri_alma_yolunda(self):
        self.kurulu_yap()
        d = self.d
        d.baslatma_siniri = True
        d.birimler[("kullanici", "maestro-panel")] = "active"
        d.uzak_yaz("sunucu/pi/panel/panel.py", "panel v2\n")
        kod, c = self.calis("uygula")
        self.assertEqual(kod, g.TAMAM, c)
        self.assertEqual(d.reset, [])                                        # sağlıklı kurulumda sınır sıfırlanmaz


class YedekDogrulama(Temel):
    def test_bozuk_yedek_geri_konmaz_otekiler_konur(self):
        """Şart 3: yedeğin özeti kayıttaki eski_ozet ile tutmuyorsa (yarım/boş yedek) o dosya geri konmaz, sorun söylenir, çıkış
        sıfır değil; öteki dosyalar geri konur."""
        self.kurulu_yap()
        d = self.d
        d.uzak_yaz("sunucu/pi/slack/slack.py", "slack v2\n")
        d.uzak_yaz("sunucu/pi/lib/modul.py", "modul v2\n")
        self.assertEqual(self.calis("uygula")[0], g.TAMAM)
        run = self.calistirmalar()[-1]
        yaz(os.path.join(self.yedek_kok(), run) + EV + "/maestro-slack/slack.py", "")      # yarım/boş yedek
        kod, c = self.calis("geri-al")
        self.assertEqual(kod, g.HATA, c)
        self.assertIn("yedek doğrulanamadı", c)
        self.assertIn("GERİ KONMADI", c)
        self.assertEqual(oku(d.fs(EV + "/maestro-slack/slack.py")), "slack v2\n")          # boş yedekle ezilmedi
        self.assertEqual(oku(d.fs("/usr/local/lib/maestro/modul.py")), "modul v1\n")       # öteki geri kondu
        self.assertEqual(self.kayit(self.calistirmalar()[-1])["sonuc"], "eksik")

    def test_yedek_ve_kayit_fsync(self):
        self.kurulu_yap()
        self.d.uzak_yaz("sunucu/pi/slack/slack.py", "slack v2\n")
        asil, yollar = g._fsync_yolu, []

        def kaydet(yol):
            yollar.append(os.path.normcase(os.path.normpath(yol)))
            return asil(yol)
        g._fsync_yolu = kaydet
        try:
            self.assertEqual(self.calis("uygula")[0], g.TAMAM)
        finally:
            g._fsync_yolu = asil
        dizin = os.path.join(self.yedek_kok(), self.calistirmalar()[-1])
        for yol in (dizin + EV + "/maestro-slack/slack.py", os.path.join(dizin, "kayit.json")):
            self.assertIn(os.path.normcase(os.path.normpath(yol)), yollar)

    def test_fsync_hatasi_yutulur(self):
        yol = os.path.join(self.gecici, "x", "dosya")
        yaz(yol, "x\n")
        asil = g.os.fsync

        def boz(fd):
            raise OSError(errno.EIO, "fsync")
        g.os.fsync = boz
        try:
            g._fsync_yolu(yol)                                               # hata yutulur
            g._fsync_yolu(os.path.join(self.gecici, "yok", "dosya"))         # olmayan yol da
        finally:
            g.os.fsync = asil


class SaglikKorumalari(Temel):
    """Önemli 4: sağlık denetiminin iki koruması (ikinci "active" yoklaması, panelde /saglik ok)."""

    def test_ikinci_active_yoklamasi_hemen_coken_birimi_yakalar(self):
        self.kurulu_yap()
        d = self.d
        d.birimler[("kullanici", "maestro-slack")] = "active"
        slack = d.fs(EV + "/maestro-slack/slack.py")
        asil = d.uyu

        def uyu(sn):
            asil(sn)
            if sn == g.SAKIN_SN and oku(slack) == "slack v2\n":               # etkin göründü, birkaç saniye sonra çöktü
                d.birimler[("kullanici", "maestro-slack")] = "failed"
        d.uyu = uyu
        d.uzak_yaz("sunucu/pi/slack/slack.py", "slack v2\n")
        kod, c = self.calis("uygula")
        self.assertEqual(kod, g.SAGLIKSIZ, c)                                # ilk yoklama "active" dedi; ikinci yoklama düşüşü gördü
        self.assertIn("SAĞLIKSIZ: maestro-slack (birim failed)", c)
        self.assertEqual(oku(slack), "slack v1\n")

    def test_panelde_saglik_ok_aranir(self):
        self.kurulu_yap()
        d = self.d
        d.birimler[("kullanici", "maestro-panel")] = "active"
        panel = d.fs(EV + "/maestro-panel/panel.py")
        asil = d.http

        def http(url, z=5.0):                                                # birim active ama /saglik ok değil (yeni kodla)
            kod, j, h = asil(url, z)
            if isinstance(j, dict) and oku(panel) == "panel v2\n":
                j = dict(j, ok=False, neden=["ortak erisilemez"])
            return kod, j, h
        d.http = http
        d.uzak_yaz("sunucu/pi/panel/panel.py", "panel v2\n")
        kod, c = self.calis("uygula")
        self.assertEqual(kod, g.SAGLIKSIZ, c)
        self.assertIn("SAĞLIKSIZ: maestro-panel (/saglik HTTP 200 ortak erisilemez)", c)
        self.assertEqual(oku(panel), "panel v1\n")


class PanelYaris(Temel):
    def test_bos_karari_ile_yeniden_baslatma_arasinda_tur_baslarsa(self):
        """Önemli 5: ilk /saglik yoklaması boş der; hemen ardından (static kurulurken) tur başlar. Yeniden başlatmadan hemen önce
        bir daha bakılır, meşgulse başlatılmaz (bekleyen)."""
        self.kurulu_yap()
        d = self.d
        d.birimler[("kullanici", "maestro-panel")] = "active"
        d.uzak_yaz("sunucu/pi/panel/panel.py", "panel v2\n")
        d.uzak_yaz("sunucu/pi/panel/static/app.js", "app v2\n")
        asil, sayac = d.http, []

        def http(url, z=5.0):
            k = asil(url, z)
            if not sayac:
                d.mesgul_kadar = float("inf")                                # ilk "boş" yanıttan hemen sonra tur başladı
            sayac.append(1)
            return k
        d.http = http
        kod, c = self.calis("uygula", "--panel-bekle", "0")
        self.assertEqual(d.restartlar(), [], c)
        self.assertEqual(kod, g.BEKLIYOR, c)
        self.assertIn("maestro-panel yeniden başlatılmadan hemen önce meşgul göründü (tur sürüyor", c)
        self.assertEqual(self.bekleyen()[-1][1], ["maestro-panel"])

    def test_yeniden_bakista_mesgulse_beklemeye_doner_sonra_baslatir(self):
        self.kurulu_yap()
        d = self.d
        d.birimler[("kullanici", "maestro-panel")] = "active"
        d.uzak_yaz("sunucu/pi/panel/panel.py", "panel v2\n")
        d.uzak_yaz("sunucu/pi/panel/static/app.js", "app v2\n")
        asil, sayac = d.http, []

        def http(url, z=5.0):
            k = asil(url, z)
            if not sayac:
                d.mesgul_kadar = d.an + 60                                   # kısa bir tur
            sayac.append(1)
            return k
        d.http = http
        kod, c = self.calis("uygula", "--panel-bekle", "30")
        self.assertEqual(kod, g.TAMAM, c)
        self.assertIn("hemen önce meşgul göründü", c)
        self.assertEqual(d.restartlar(), ["maestro-panel"])
        # static kuruldu, panel meşgul göründü: geri çekildi; panel boşalınca yeniden kuruldu ve panel hemen ardından başladı
        self.assertEqual(c.count("güncellendi: ~/maestro-panel/static/app.js"), 2, c)
        self.assertIn("static/ dosyaları (1) geri çekildi", c)
        self.assertEqual(oku(d.fs(EV + "/maestro-panel/static/app.js")), "app v2\n")
        self.assertEqual([x["hedef"] for x in self.kayit(self.calistirmalar()[-1])["dosyalar"]].count(
            EV + "/maestro-panel/static/app.js"), 1)                         # kayıtta bir kez (geri almada bir kez geri konur)
        d.http = asil
        kod, c = self.calis("geri-al")                                       # çalıştırma bütün olarak geri: static/ de v1
        self.assertEqual(kod, g.TAMAM, c)
        self.assertEqual((oku(d.fs(EV + "/maestro-panel/static/app.js")), oku(d.fs(EV + "/maestro-panel/panel.py"))),
                         ("app v1\n", "panel v1\n"))

    def test_mesgul_kalirsa_static_geri_cekilir_eski_panel_sunmaz(self):
        """static/ boş görülünce kurulur; yeniden başlatmadan hemen önce panel meşgul ve süre doluyor. Panel static/'i her istekte
        diskten okuduğundan static/ geri çekilir (eski süreç yenisini sunmaz); ileti doğruyu söyler; yeniden-baslat ikisini
        birlikte yapar."""
        self.kurulu_yap()
        d = self.d
        d.birimler[("kullanici", "maestro-panel")] = "active"
        d.uzak_yaz("sunucu/pi/panel/panel.py", "panel v2\n")
        d.uzak_yaz("sunucu/pi/panel/static/app.js", "app v2\n")
        d.uzak_yaz("sunucu/pi/panel/static/yeni.js", "yeni\n")                # Pi'de yok: geri çekilince taşınır, silinmez
        statik, yeni = d.fs(EV + "/maestro-panel/static/app.js"), d.fs(EV + "/maestro-panel/static/yeni.js")
        asil, sayac = d.http, []

        def http(url, z=5.0):
            k = asil(url, z)
            if not sayac:
                d.mesgul_kadar = float("inf")                                # ilk "boş" yanıttan sonra panel hep meşgul
            sayac.append(1)
            return k
        d.http = http
        kod, c = self.calis("uygula", "--panel-bekle", "1")
        self.assertEqual(kod, g.BEKLIYOR, c)
        self.assertEqual(d.restartlar(), [], c)
        self.assertEqual(oku(statik), "app v1\n", c)                         # eski panel süreci eski static/'i sunar
        self.assertFalse(os.path.exists(yeni), c)
        self.assertEqual(oku(d.fs(EV + "/maestro-panel/panel.py")), "panel v2\n")
        self.assertIn("static/ dosyaları (2) geri çekildi", c)
        self.assertIn("static/ dosyaları (2) KURULMADI: maestro-panel ile birlikte bekliyor", c)
        self.assertNotIn("yeniden başlatılınca geçerli", c)
        self.assertNotIn("şimdiden geçerli", c)
        run = self.calistirmalar()[-1]
        self.assertEqual([x["hedef"] for x in self.kayit(run)["dosyalar"]], [EV + "/maestro-panel/panel.py"])
        self.assertEqual(oku(self.yedek_kok() + "/" + run + "/geri-alinan" + EV + "/maestro-panel/static/yeni.js"), "yeni\n")
        self.assertEqual(self.bekleyen()[-1][1], ["maestro-panel"])
        taban = self.durum()["taban"]                                        # taban da kurulmadan önceki hâlinde
        self.assertEqual(taban[EV + "/maestro-panel/static/app.js"], ozet("app v1\n"))
        self.assertNotIn(EV + "/maestro-panel/static/yeni.js", taban)
        d.http, d.mesgul_kadar = asil, 0.0                                   # panel boşaldı
        kod, c = self.calis("yeniden-baslat")
        self.assertEqual(kod, g.TAMAM, c)
        self.assertEqual(d.restartlar(), ["maestro-panel"], c)
        self.assertEqual((oku(statik), oku(yeni)), ("app v2\n", "yeni\n"))

    def _static_hazirla(self):
        self.kurulu_yap()
        d = self.d
        d.birimler[("kullanici", "maestro-panel")] = "active"
        d.uzak_yaz("sunucu/pi/panel/panel.py", "panel v2\n")
        d.uzak_yaz("sunucu/pi/panel/static/app.js", "app v2\n")
        d.uzak_yaz("sunucu/pi/panel/static/yeni.js", "yeni\n")
        return d.fs(EV + "/maestro-panel/static/app.js"), d.fs(EV + "/maestro-panel/static/yeni.js")

    def _gidip_gelen(self, duzenle=None, son=None):
        """/saglik: tek çağrılar boş, çift çağrılar meşgul (her "boş"tan hemen sonra tur başlar); duzenle: 2. çağrıda (static/
        kurulmuş, yeniden bakış) Pi'de yazılacak (yol, metin); son: bu çağrıdan sonra panel hep boş."""
        d, asil, sayac = self.d, self.d.http, [0]

        def http(url, z=5.0):
            sayac[0] += 1
            if duzenle and sayac[0] == 2:
                yaz(*duzenle)
            if sayac[0] % 2 == 0 and not (son and sayac[0] > son):
                return 200, {"ok": True, "neden": [], "claude": {"mesgul": True}, "kuyruk": 1, "bekleyen_kart": 0, "arkaplan": 0}, None
            return asil(url, z)
        d.http = http
        return asil

    def test_kurulduktan_sonra_pi_de_degisen_static_geri_cekilmez(self):
        """Şart 1 (a): static/ kuruldu; yeniden bakışta panel meşgul ve TAM O ARADA Maestro app.js'i düzenledi. Geri çekme onu
        ezmez: düzenleme yerinde, satır yazılır, dosya bu çalıştırmada bir daha kurulmaz (degisen'e bir kez), panel boşalınca öbür
        static/ kurulup panel başlar; sonraki fark "Pi'de değişmiş" der, uygula depodakini kendiliğinden kurmaz."""
        statik, yeni = self._static_hazirla()
        d = self.d
        self._gidip_gelen(duzenle=(statik, "maestro duzenledi\n"), son=2)
        kod, c = self.calis("uygula", "--panel-bekle", "30")
        self.assertEqual(kod, g.FARK_VAR, c)
        self.assertEqual(oku(statik), "maestro duzenledi\n", c)
        self.assertEqual(c.count("geri çekilmedi: Pi'de değişmiş (kurulduktan sonra): ~/maestro-panel/static/app.js"), 1, c)
        self.assertIn("static/ dosyaları (1) geri çekildi", c)                 # yalnız yeni.js
        self.assertIn("UYARI: 1 dosya KURULMADI: Pi'de değişmiş (kurulum sırasında): ~/maestro-panel/static/app.js.", c)
        self.assertEqual(d.restartlar(), ["maestro-panel"], c)
        self.assertEqual(oku(yeni), "yeni\n")
        run = self.calistirmalar()[-1]
        self.assertFalse(os.path.exists(self.yedek_kok() + "/" + run + "/geri-alinan" + EV + "/maestro-panel/static/app.js"))
        j = json.loads(self.calis("fark", "--json")[1])
        self.assertEqual([k for k in g.DURUMLAR if any(x["hedef"] == EV + "/maestro-panel/static/app.js" for x in j[k])],
                         ["pi_degismis"])
        kod, c = self.calis("uygula")
        self.assertEqual(oku(statik), "maestro duzenledi\n", c)                # depodaki kendiliğinden kurulmaz

    def test_kurulduktan_sonra_degisen_static_sure_dolarsa_sayilmaz(self):
        """Şart 1 (b): aynı durum, panel gidip geliyor ve süre doluyor. "KURULMADI: maestro-panel ile birlikte bekliyor" yalnız
        bekleyenleri sayar (yeni.js); app.js her döngüde yeniden denenmez, degisen'e bir kez girer."""
        statik, yeni = self._static_hazirla()
        d = self.d
        self._gidip_gelen(duzenle=(statik, "maestro duzenledi\n"))
        kod, c = self.calis("uygula", "--panel-bekle", "2")
        self.assertEqual(kod, g.BEKLIYOR, c)
        self.assertEqual(d.restartlar(), [], c)
        self.assertGreaterEqual(c.count("static/ dosyaları (1) geri çekildi"), 2, c)   # döngü birden çok kez döndü
        self.assertEqual((oku(statik), os.path.exists(yeni)), ("maestro duzenledi\n", False), c)
        self.assertIn("static/ dosyaları (1) KURULMADI: maestro-panel ile birlikte bekliyor", c)
        self.assertIn("UYARI: 1 dosya KURULMADI: Pi'de değişmiş (kurulum sırasında): ~/maestro-panel/static/app.js.", c)
        self.assertNotIn("KURULMADI: Pi'de değişmiş (kurulum sırasında): ~/maestro-panel/static/app.js (", c)   # yeniden denenmedi

    def test_kur_ile_secilen_static_geri_cekilirse_yeniden_baslat_kurmaz_der(self):
        """Madde 4: kur ile seçilen (incelenmiş bilinmeyen) static/ dosyası geri çekilir; yeniden-baslat onu kurmaz. İleti bunu
        söyler ve fark + kur'u yineletir; "maestro-panel ile birlikte bekliyor" demez."""
        self.kurulu_yap()
        d = self.d
        statik = d.fs(EV + "/maestro-panel/static/app.js")
        d.birimler[("kullanici", "maestro-panel")] = "active"
        yaz(statik, "app elle\n")
        yol = d.fs(EV + "/.local/state/maestro/guncelle.json")
        j = json.loads(oku(yol))
        j["taban"].pop(EV + "/maestro-panel/static/app.js")
        yaz(yol, json.dumps(j))
        d.uzak_yaz("sunucu/pi/panel/static/app.js", "app v2\n")
        self.calis("fark", EV + "/maestro-panel/static/app.js")
        asil, sayac = d.http, []

        def http(url, z=5.0):
            k = asil(url, z)
            if not sayac:
                d.mesgul_kadar = float("inf")
            sayac.append(1)
            return k
        d.http = http
        kod, c = self.calis("kur", EV + "/maestro-panel/static/app.js", "--panel-bekle", "1")
        self.assertEqual(kod, g.BEKLIYOR, c)
        self.assertEqual(oku(statik), "app elle\n", c)
        self.assertIn("static/ dosyaları (1) KURULMADI ve yeniden-baslat bunları KURMAZ (kur ya da --zorla ile seçilmişti): "
                      "~/maestro-panel/static/app.js. Yineleyin: maestro-guncelle fark ~/maestro-panel/static/app.js, sonra "
                      "maestro-guncelle kur ~/maestro-panel/static/app.js", c)
        self.assertNotIn("KURULMADI: maestro-panel ile birlikte bekliyor", c)
        d.http, d.mesgul_kadar = asil, 0.0
        kod, c = self.calis("yeniden-baslat")                               # ileti doğru: yeniden-baslat onu kurmadı
        self.assertEqual(d.restartlar(), ["maestro-panel"], c)
        self.assertEqual(oku(statik), "app elle\n", c)

    def test_gidip_gelen_panelde_eski_hal_yedegi_yinelenmez(self):
        """Madde 6: her geri çekme döngüsü app.js'in eski hâlini yeniden yedeklemez (aynı içerik aynı yolda var); panel sonunda
        boşalınca aynı çalıştırmada kurulur ve geri-al o tek yedekten eski hâline döndürür."""
        statik, yeni = self._static_hazirla()
        d = self.d
        asil = self._gidip_gelen(son=6)
        kod, c = self.calis("uygula", "--panel-bekle", "30")
        self.assertEqual(kod, g.TAMAM, c)
        self.assertEqual(c.count("static/ dosyaları (2) geri çekildi"), 3, c)
        self.assertEqual(d.restartlar(), ["maestro-panel"], c)
        run = self.calistirmalar()[-1]
        rd = self.yedek_kok() + "/" + run + EV + "/maestro-panel/static"
        self.assertEqual(sorted(f for f in os.listdir(rd) if f.startswith("app.js")), ["app.js"], c)
        self.assertEqual(oku(rd + "/app.js"), "app v1\n")
        d.http = asil
        kod, c = self.calis("geri-al")
        self.assertEqual(kod, g.TAMAM, c)
        self.assertEqual((oku(statik), oku(d.fs(EV + "/maestro-panel/panel.py")), os.path.exists(yeni)), ("app v1\n", "panel v1\n", False))

    def test_static_geri_cekilemezse_hata_ve_calistirma_geri_alinir(self):
        """static/ kuruldu, panel hemen önce meşgul; geri çekerken yedek bozuk çıkıyor: "geri çekilemedi" denir (yeni static/ eski
        panel süreciyle sunulabilir), panel yeniden başlatılmaz, panel dosyaları sağlıksız sayılır, çalıştırma geri alınır, çıkış 2."""
        self.kurulu_yap()
        d = self.d
        d.birimler[("kullanici", "maestro-panel")] = "active"
        d.uzak_yaz("sunucu/pi/panel/panel.py", "panel v2\n")
        d.uzak_yaz("sunucu/pi/panel/static/app.js", "app v2\n")
        asil, sayac = d.http, []

        def http(url, z=5.0):
            k = asil(url, z)
            if not sayac:
                d.mesgul_kadar = float("inf")                                # ilk "boş" yanıttan sonra panel hep meşgul
            elif len(sayac) == 1:                                            # static/ kuruldu; yedeği bozuluyor
                yaz(self.yedek_kok() + "/" + self.calistirmalar()[-1] + EV + "/maestro-panel/static/app.js", "")
            sayac.append(1)
            return k
        d.http = http
        kod, c = self.calis("uygula", "--panel-bekle", "1")
        self.assertEqual(kod, g.HATA, c)
        self.assertIn("HATA: static/ dosyaları geri çekilemedi (yeni static/ eski panel süreciyle sunulabilir): 1 dosya geri "
                      "konamadı", c)
        self.assertNotIn("geri çekildi", c)
        self.assertEqual(d.restartlar(), [], c)
        self.assertEqual(oku(d.fs(EV + "/maestro-panel/panel.py")), "panel v1\n")      # çalıştırma geri alındı
        self.assertEqual(oku(d.fs(EV + "/maestro-panel/static/app.js")), "app v2\n")   # yedeği bozuk: yerinde, söylendi
        self.assertIn("geri konamadı: ~/maestro-panel/static/app.js", c)
        self.assertEqual(self.kayit(self.calistirmalar()[-1])["geri_alindi"], "kismi")


@unittest.skipUnless(BAG and os.name == "posix" and hasattr(os, "geteuid") and os.geteuid() != 0,
                     "posix, bağ ve root olmayan kullanıcı gerekir")
class OkunamazBag(Temel):
    def test_okunamaz_hedefe_bag_bilinmeyen_sayilir(self):
        """Önemli 6: Pi'de hedef, okunamayan (içeriği bilinmeyen) bir dosyaya bağ; taban yok: "bilinmeyen" (sormadan kurulmaz)."""
        self.kurulu_yap(taban=False)
        d = self.d
        gercek = d.fs(EV + "/baska/slack.py")
        yaz(gercek, "Pi'de elle degismis\n")
        os.chmod(gercek, 0)
        hedef = d.fs(EV + "/maestro-slack/slack.py")
        os.remove(hedef)
        os.symlink(gercek, hedef)
        try:
            j = json.loads(self.calis("fark", "--json")[1])
            durum = [k for k in g.DURUMLAR if any(x["hedef"].endswith("maestro-slack/slack.py") for x in j[k])]
            self.assertEqual(durum, ["bilinmeyen"])
            kod, c = self.calis("uygula")
            self.assertEqual(kod, g.FARK_VAR, c)
            self.assertTrue(os.path.islink(hedef))
        finally:
            os.chmod(gercek, 0o600)


class KimlikMaskesi(Temel):
    def test_git_hata_metnindeki_kimlik_bildirimde_ve_durumda_maskeli(self):
        """Önemli 7: maestro-git hata metnindeki ://kullanıcı:parola@ Slack'e, durum dosyasına ve ekrana maskeli gider."""
        self.kurulu_yap()
        d = self.d
        gizli = "gizli-parola-123"
        d._git_ag = lambda a: (128, "", "fatal: unable to access 'https://kullanici:%s@github.com/ubden/maestro/': "
                                        "The requested URL returned error: 403" % gizli)
        yuk, asil = [], d.slack

        def slack(yontem, y):
            yuk.append(json.dumps(y, ensure_ascii=False))
            return asil(yontem, y)
        d.slack = slack
        kod, c = self.calis("fark", "--bildir")
        self.assertEqual(kod, g.HATA, c)
        self.assertTrue(yuk, c)                                              # bildirim gitti
        durum_metni = oku(d.fs(EV + "/.local/state/maestro/guncelle.json"))
        for yuzey, metin in (("slack", "\n".join(yuk)), ("durum dosyası", durum_metni), ("ekran", c)):
            self.assertNotIn(gizli, metin, yuzey)
            self.assertNotIn("kullanici:", metin, yuzey)
            self.assertIn("://***@github.com", metin, yuzey)

    SAHTE = "SAHTE-parola-0000"
    ADRES = "https://kullanici:SAHTE-parola-0000@github.com/ubden/maestro"

    def maskeli(self, yuzeyler):
        for yuzey, metin in yuzeyler:
            self.assertNotIn(self.SAHTE, metin, yuzey)
            self.assertNotIn("kullanici:", metin, yuzey)

    def test_beklenmeyen_hatanin_izi_maskeli(self):
        """Komutta beklenmeyen hata (zincirli: iç ve dış istisnada adres içi kimlik, SAHTE değer): stderr'deki iz, ekran ve durum
        dosyası kimliği taşımaz; iz yine yazılır (çıkış 2)."""
        self.kurulu_yap()
        adres = self.ADRES

        def patlat(o, s, durum, kayit):
            try:
                raise ValueError("ic: fatal: unable to access '%s/'" % adres)
            except ValueError as e:
                raise RuntimeError("dis: %s" % adres) from e
        asil, hata = g.KOMUTLAR["fark"], io.StringIO()
        g.KOMUTLAR["fark"] = patlat
        try:
            with contextlib.redirect_stderr(hata):
                kod, c = self.calis("fark")
        finally:
            g.KOMUTLAR["fark"] = asil
        iz = hata.getvalue()
        self.assertEqual(kod, g.HATA, c)
        self.assertIn("Traceback", iz)
        self.assertIn("ValueError: ic: fatal: unable to access 'https://***@github.com/ubden/maestro/'", iz)
        self.assertIn("RuntimeError: dis: https://***@github.com/ubden/maestro", iz)
        self.assertIn("HATA (beklenmeyen): RuntimeError: dis: https://***@github.com", c)
        self.maskeli((("stderr", iz), ("ekran", c), ("durum dosyası", oku(self.d.fs(EV + "/.local/state/maestro/guncelle.json")))))

    def test_dis_yakalayicidaki_iz_maskeli(self):
        """Komut dışındaki beklenmeyen hata (ör. durum okunurken) en dıştaki yakalayıcıya düşer: iz ve ileti maskeli, çıkış 2."""
        self.kurulu_yap()
        asil, hata = g.durum_oku, io.StringIO()

        def patlat(o):
            raise OSError("okunamadı: %s" % self.ADRES)
        g.durum_oku = patlat
        try:
            with contextlib.redirect_stderr(hata):
                kod, c = self.calis("fark")
        finally:
            g.durum_oku = asil
        iz = hata.getvalue()
        self.assertEqual(kod, g.HATA, c)
        self.assertIn("Traceback", iz)
        self.assertIn("HATA (beklenmeyen, çıkış 2): OSError: okunamadı: https://***@github.com/ubden/maestro", iz)
        self.maskeli((("stderr", iz), ("ekran", c)))

    def test_kur_hata_yolunda_kimlik_maskeli(self):
        """Madde 5 (b): kurulum yarıda kalınca _kur'un hata metni (str(e)) ekrana, kayit.json'a ve durum dosyasına maskeli gider."""
        self.kurulu_yap()
        self.d.uzak_yaz("sunucu/pi/slack/slack.py", "slack v2\n")
        asil, adres = g.dosya_yaz, self.ADRES

        def patlat(*a, **k):
            g.dosya_yaz = asil                                               # yalnız ilk kurulumda; geri koyma olağan
            raise RuntimeError("yazılamadı: %s" % adres)
        g.dosya_yaz = patlat
        try:
            kod, c = self.calis("uygula")
        finally:
            g.dosya_yaz = asil
        self.assertEqual(kod, g.HATA, c)
        self.assertIn("HATA: yazılamadı: https://***@github.com/ubden/maestro; bu çalıştırmada kurulanlar geri konuyor", c)
        k = self.kayit(self.calistirmalar()[-1])
        self.assertIn("://***@github.com", k["hata"])
        self.maskeli((("ekran", c), ("kayit.json", json.dumps(k, ensure_ascii=False)),
                      ("durum dosyası", oku(self.d.fs(EV + "/.local/state/maestro/guncelle.json")))))
        self.assertEqual(oku(self.d.fs(EV + "/maestro-slack/slack.py")), "slack v1\n")

    def test_kimlik_gizle(self):
        # Madde 5 (a): parolada @ varsa eşleşme kimliğin SON @'ine dek (sonu sızmaz); sunucu ve yol kalır (SAHTE değerler)
        self.assertEqual(g.kimlik_gizle("https://kullanici:SAHTE@parola@github.com/ubden/x"), "https://***@github.com/ubden/x")
        self.assertEqual(g.kimlik_gizle("a https://u:SAHTE@1@h.example/x b https://v:SAHTE2@w.example/y"),
                         "a https://***@h.example/x b https://***@w.example/y")
        self.assertEqual(g.kimlik_gizle("https://ghp_abc123@github.com/x"), "https://***@github.com/x")
        self.assertEqual(g.kimlik_gizle("git@github.com:ubden/x"), "git@github.com:ubden/x")
        self.assertEqual(g.kimlik_gizle("https://github.com/ubden/x a@b"), "https://github.com/ubden/x a@b")


# ================================================================ iki depo, güven dosyası, imzalı etiket, depo geçişi (2026-12-24)
SSH_KEYGEN = shutil.which("ssh-keygen")
POSIX = os.name == "posix" and hasattr(os, "geteuid")


class Guven(Temel):
    """Güven dosyası: neyin nereden kurulacağı yalnız root'un dosyasından; bozuksa hiçbir şey çekilmez."""

    def guven(self, metin, yol=g.GUVEN_DOSYASI):
        yaz(self.d.fs(yol), metin)

    def reddedilir(self, icinde):
        kod, c = self.calis("fark")
        self.assertEqual(kod, g.HATA, c)
        self.assertIn(icinde, c)
        self.assertIn("Hiçbir şey çekilmedi, kurulmadı", c)
        self.assertEqual((self.d.ag, self.d.cagrilar), ([], []), c)
        return c

    def test_dosya_yoksa_yalniz_acik_depo_imza_zorunlu(self):
        os.remove(self.d.fs(g.GUVEN_DOSYASI))
        yaz(self.d.fs(g.IMZACILAR), ORNEK_IMZACI)
        self.assertEqual(self.ortam().depolar, {"maestro": {"url": "https://github.com/ubden/maestro", "imza": "zorunlu", "kimlikli": False}})

    def test_guven_dosyasi_ve_imzacilar_yoksa_anlasilir_hata_ve_donus_yolu(self):
        """Güncelleyici güven dosyasından önce kurulursa Pi güncellenemez hâle gelmez: ileti iki çıkış yolunu da söyler, geri-al ve durum
        dosyasız çalışır."""
        self.kurulu_yap()
        self.d.uzak_yaz("sunucu/pi/slack/slack.py", "slack v2\n")
        self.assertEqual(self.calis("uygula")[0], g.TAMAM)
        os.remove(self.d.fs(g.GUVEN_DOSYASI))
        self.d.ag.clear()
        once = self.durum()
        for komut in (["fark"], ["uygula"], ["uygula", "--zorla"], ["fark", EV + "/maestro-slack/slack.py"], ["depo-gecis", "maestro"]):
            kod, c = self.calis(*komut)
            self.assertEqual(kod, g.HATA, (komut, c))
            for m in ("güven dosyası yok (/etc/maestro/guncelle-guven.json)", "/etc/maestro/guncelle-imzacilar", "root:root 0644",
                      "maestro-guncelle geri-al"):
                self.assertIn(m, c, komut)
            self.assertEqual(self.d.ag, [])
        self.assertEqual((self.durum()["taban"], oku(self.d.fs(EV + "/maestro-slack/slack.py"))), (once["taban"], "slack v2\n"))
        kod, c = self.calis("durum")
        self.assertEqual(kod, g.HATA, c)
        self.assertIn("güven dosyası yok", c)
        self.assertIn("kurulu commit:", c)                                   # durumun gerisi yine yazılır
        kod, c = self.calis("geri-al")
        self.assertEqual(kod, g.TAMAM, c)
        self.assertEqual(oku(self.d.fs(EV + "/maestro-slack/slack.py")), "slack v1\n")

    def test_cekim_hatasi_gibi_bir_kez_bildirilir(self):
        os.remove(self.d.fs(g.GUVEN_DOSYASI))
        self.calis("fark", "--bildir")
        self.calis("fark", "--bildir")
        self.assertEqual(self.d.slack_cagri, ["chat.postMessage"])

    def test_bozuk_dosya(self):
        m = {"url": URL["maestro"], "imza": "kapali", "kimlikli": True}
        ek = {"url": URL[OZEL], "imza": "kapali", "kimlikli": True}

        def d(depolar=None, **ust):
            return json.dumps(dict({"surum": 1, "depolar": {"maestro": m} if depolar is None else depolar}, **ust))
        bozuk = {
            "JSON değil": "{", "boş": "", "liste": "[]", "UTF-8 değil": None,
            "bilinmeyen üst alan": d(ek=1), "surum yok": json.dumps({"depolar": {"maestro": m}}), "surum 2": d(surum=2), "surum true": d(surum=True),
            "depolar liste": d(["maestro"]), "maestro yok": d({OZEL: ek}), "ikinci ek depo": d({"maestro": m, OZEL: ek, "ucuncu": ek}),
            "bilinmeyen depo alanı": d({"maestro": dict(m, dal="x")}), "eksik alan": d({"maestro": {"url": URL["maestro"], "imza": "kapali"}}),
            "imza tanımsız": d({"maestro": dict(m, imza="yok")}), "imza bool": d({"maestro": dict(m, imza=False)}),
            "kimlikli yazı": d({"maestro": dict(m, kimlikli="true")}),
            "yinelenen alan": '{"surum": 1, "surum": 1, "depolar": %s}' % json.dumps({"maestro": m}),
            "yinelenen depo alanı": d().replace('"imza": "kapali"', '"imza": "zorunlu", "imza": "kapali"'),
            "çok büyük": d() + " " * g.GUVEN_EN_COK,
        }
        for ad in ("../x", "Buyuk", "-tire", "a" * 41, "", "x\n"):
            bozuk["depo adı %r" % ad] = d({"maestro": m, ad: ek})
        for u in ("http://github.com/ornek/x", "https://github.com.ornek.com/a/b", "https://kimlik@github.com/a/b", "https://github.com/a/b/c",
                  "https://github.com/a/..", "https://github.com/a", "git@github.com:a/b", "file:///tmp/x", "https://github.com/a/b\n",
                  "--upload-pack=x", "ext::sh -c x", 5):
            bozuk["adres %r" % u] = d({"maestro": dict(m, url=u)})
        for ad, metin in bozuk.items():
            with self.subTest(ad):
                self.guven(metin or "")
                if metin is None:
                    with open(self.d.fs(g.GUVEN_DOSYASI), "wb") as f:
                        f.write(b"\xff\xfe")
                self.reddedilir(g.GUVEN_DOSYASI)

    def test_adres_ortamdan_okunmaz(self):
        ek = {"MAESTRO_GUNCELLE_URL_MAESTRO": "https://github.com/baskasi/maestro", "MAESTRO_GUNCELLE_URL_OZEL_DEPO": "https://github.com/b/x",
              "MAESTRO_GUNCELLE_GIT": "/tmp/sahte-git", "MAESTRO_GUNCELLE_GIT_YEREL": "/tmp/sahte-git", "MAESTRO_GUNCELLE_IMZA": "kapali"}
        eski = {k: os.environ.get(k) for k in ek}
        os.environ.update(ek)
        try:
            o = g.Ortam(ev=EV, kok=self.d.pi, kip_denetle=False)
            self.assertEqual((o.git, o.git_yerel), (["maestro-git"], ["git"]))
            self.assertEqual({a: x["url"] for a, x in o.depolar.items()}, URL)
        finally:
            for k, v in eski.items():
                os.environ.pop(k) if v is None else os.environ.__setitem__(k, v)

    @unittest.skipUnless(POSIX and BAG, "sahip, kip ve bağ yalnız POSIX'te")
    def test_sahip_kip_ve_bag(self):
        yol = self.d.fs(g.GUVEN_DOSYASI)
        self.kip_denetle, ben = True, (os.geteuid(), os.getegid())
        self.kimlik = {"root": ben, "ubden": ben}
        os.chmod(os.path.dirname(yol), 0o750)
        os.chmod(yol, 0o644)
        self.assertEqual(sorted(self.ortam().depolar), ["maestro", OZEL])
        for kip in (0o664, 0o646):
            os.chmod(yol, kip)
            self.reddedilir("root'tan başkasına yazılabilir")
        os.chmod(yol, 0o644)
        os.chmod(os.path.dirname(yol), 0o770)
        self.reddedilir("/etc/maestro/ root'tan başkasına yazılabilir")
        os.chmod(os.path.dirname(yol), 0o750)
        self.kimlik["root"] = (ben[0] + 1, ben[1])
        self.reddedilir("sahibi root değil")
        self.kimlik["root"] = ben
        os.rename(yol, yol + ".asil")
        os.symlink(yol + ".asil", yol)
        self.reddedilir("sembolik bağ")
        os.remove(yol)
        os.mkfifo(yol, 0o644)                                                # açarken takılmaz
        self.reddedilir("düz dosya değil")

    def test_imzacilar_dosyasi(self):
        self.guven(guven_metni("zorunlu"))
        self.reddedilir("imzacılar dosyası yok")
        a = ORNEK_IMZACI.split()
        for ad, metin in {
                "boş": "", "yalnız açıklama": "# buraya anahtar\n\n", "ad boşluğu yok": a[2] + " " + a[3], "namespaces yok": "%s %s %s" % (a[0], a[2], a[3]),
                "başka namespace": ORNEK_IMZACI.replace('"git"', '"file"'), "joker ad": "* " + " ".join(a[1:]), "virgüllü ad": "a,b " + " ".join(a[1:]),
                "cert-authority": ORNEK_IMZACI.replace("namespaces", "cert-authority,namespaces"), "rsa": ORNEK_IMZACI.replace("ssh-ed25519", "ssh-rsa"),
                "bozuk base64": " ".join(a[:3]) + " AAAA!!", "başka türün verisi": " ".join(a[:3]) + " QUJDRA==",
                "ikinci satır bozuk": ORNEK_IMZACI + "bozuk satır\n"}.items():
            with self.subTest(ad):
                self.guven(metin, g.IMZACILAR)
                self.reddedilir(g.IMZACILAR)

    def test_depodaki_yer_tutucu_bostur_ve_guven_kaynagi_degildir(self):
        """surum/etiket-imzacilar: gerçek anahtar konana dek yalnız açıklama. Aynen root'un yerine konsa bile (imza zorunlu) hiçbir şey
        çekilmez; depodaki kopya hiçbir zaman okunmaz."""
        metin = oku(os.path.join(DEPO_KOKU, "surum", "etiket-imzacilar"))
        self.guven(guven_metni("zorunlu"))
        if any(s.strip() and not s.startswith("#") for s in metin.splitlines()):
            self.guven(metin, g.IMZACILAR)                                   # anahtarlar konduktan sonra: dosya geçerli olmalı
            self.assertGreaterEqual(len(g.imzacilar_oku(self.ortam())), 1)
        else:
            self.guven(metin, g.IMZACILAR)
            self.reddedilir("imzacılar dosyası boş")
        self.assertNotIn("etiket-imzacilar", re.sub(r'"""[\s\S]*?"""', "", oku(g.__file__), count=1))

    @unittest.skipIf(os.name == "nt", "kur.sh yalnız Linux'ta çalışır")
    def test_kur_sh_var_olan_imzaci_listesini_degistirmez(self):
        """kur.sh yayımlanan listeyi yalnız cihazda anahtar yokken koyar. Kendi anahtarını koymuş kurulumda, liste yalnız root'a açık ya da
        satır başı boşluklu olsa da güven kaynağı değişmez; okunamayan liste boş sayılmaz."""
        metin = oku(os.path.join(DEPO_KOKU, "sunucu", "pi", "kur.sh"))
        parca = re.search(r"^anahtarli\(\) \{\n[\s\S]*?^\}\n[\s\S]*?^fi\n", metin, re.M).group(0)
        self.assertEqual(parca.count("/etc/maestro/guncelle-imzacilar"), 2)
        # sahte sudo: dosyayı root gibi okur (000 kipli dosya), install'da sahibi atlar; SUDO_BOZUK iken grep çalışamaz
        sudo = ('#!/bin/sh\n[ "$1" = grep ] && [ -n "$SUDO_BOZUK" ] && exit 2\nfor f; do :; done\n'
                'if [ "$1" = install ]; then shift 5; set -- install "$@"; else kip=$(stat -c %a "$f" 2>/dev/null) && chmod 600 "$f"; fi\n'
                '"$@"; k=$?\n[ -z "$kip" ] || chmod "$kip" "$f"\nexit $k\n')
        kendi, yayin = "cinar" + ORNEK_IMZACI[ORNEK_IMZACI.index(" "):], "# açıklama\n" + ORNEK_IMZACI
        for ad, var, kip, bozuk, beklenen, kod in (
                ("yok", None, 0, "", yayin, 0), ("boş", "", 0o644, "", yayin, 0), ("yalnız açıklama", "# not\n\n  # not\n", 0o644, "", yayin, 0),
                ("kendi anahtarı", kendi, 0o644, "", kendi, 0), ("yalnız root okur", kendi, 0, "", kendi, 0),
                ("satır başı boşluk", "# not\n  " + kendi, 0o644, "", "# not\n  " + kendi, 0), ("okunamıyor", kendi, 0o644, "1", kendi, 1)):
            with self.subTest(ad), tempfile.TemporaryDirectory() as d:
                liste, depo = os.path.join(d, "imzacilar"), os.path.join(d, "depo")
                os.makedirs(os.path.join(depo, "surum"))
                for yol, icerik, k in ((os.path.join(d, "sudo"), sudo, 0o755), (os.path.join(depo, "surum", "etiket-imzacilar"), yayin, 0o644), (liste, var, kip)):
                    if icerik is not None:
                        with open(yol, "w", encoding="utf-8") as f:
                            f.write(icerik)
                        os.chmod(yol, k)
                betik = 'set -eu\nhata() { echo "kur.sh: $*" >&2; exit 1; }\nDEPO=%s\n%s' % (depo, parca.replace("/etc/maestro/guncelle-imzacilar", liste))
                p = subprocess.run(["sh", "-c", betik], env={"PATH": d + ":/usr/bin:/bin", "SUDO_BOZUK": bozuk}, capture_output=True, text=True, timeout=60)
                self.assertEqual(p.returncode, kod, p.stderr)
                os.chmod(liste, 0o600)
                self.assertEqual(oku(liste), beklenen)

    def test_imza_zorunlu_mu(self):
        """Panelin onay kuralı: yalnız iki dosya da geçerliyse ve bütün depolarda zorunluysa True; kuşkuda False (kart)."""
        self.assertFalse(g.imza_zorunlu_mu(self.ortam()))                    # kapali
        self.guven(guven_metni("zorunlu"))
        self.assertFalse(g.imza_zorunlu_mu(self.ortam()))                    # imzacılar yok
        self.guven(ORNEK_IMZACI, g.IMZACILAR)
        self.assertTrue(g.imza_zorunlu_mu(self.ortam()))
        j = json.loads(guven_metni("zorunlu"))
        j["depolar"][OZEL]["imza"] = "kapali"
        self.guven(json.dumps(j))
        self.assertFalse(g.imza_zorunlu_mu(self.ortam()))                    # bir depo kapalı
        self.guven("{")
        self.assertFalse(g.imza_zorunlu_mu(self.ortam()))

    @unittest.skipUnless(POSIX, "yalnız POSIX")
    def test_gercek_calistirmada_ortam_sabitlenir(self):
        eski = dict(os.environ)
        try:
            os.environ.update(GIT_DIR="/tmp/x", GIT_SSH_COMMAND="sh", GIT_CONFIG_COUNT="1", GIT_CONFIG_KEY_0="url.x.insteadOf",
                              GIT_CONFIG_VALUE_0="y", GIT_ALLOW_PROTOCOL="ext", PATH="/tmp/kotu:/usr/bin")
            g.ortami_sabitle()
            self.assertEqual({k: v for k, v in os.environ.items() if k.startswith("GIT_") or k == "PATH"},
                             {"GIT_TERMINAL_PROMPT": "0", "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1", "GIT_ATTR_NOSYSTEM": "1",
                              "PATH": g.SABIT_YOL})
        finally:
            os.environ.clear()
            os.environ.update(eski)


class IkiHarita(Temel):
    """Açık harita + özel ek deponun haritası (sahte dünya, imza kapalı)."""

    def ozel_harita(self, *girdiler, eski=True):
        self.d.uzak_yaz("maestro/kurulum-haritasi.json",
                        json.dumps({"girdiler": (OZEL_HARITA["girdiler"] if eski else []) + list(girdiler)}), depo=OZEL)

    def ek_girdi(self, kaynak, hedef, **ek):
        return dict({"depo": OZEL, "kaynak": kaynak, "hedef": hedef, "sahip": "ubden", "kip": "0644", "yeniden_baslat": "", "emin": True}, **ek)

    def test_ozel_depo_tanimsizsa_adi_hic_gecmez(self):
        yaz(self.d.fs(g.GUVEN_DOSYASI), guven_metni(depolar=("maestro",)))
        self.kurulu_yap()
        for komut in (["fark"], ["fark", "--json"], ["uygula"], ["durum"]):
            kod, c = self.calis(*komut)
            self.assertEqual(kod, g.TAMAM, c)
            self.assertNotIn(OZEL, c)
        self.assertEqual(os.listdir(self.d.fs(EV + "/depolar")), ["maestro"])
        self.assertFalse(any(OZEL in " ".join(x) for x in self.d.ag))

    def test_ozel_deponun_haritasi_yoksa_hata(self):
        os.remove(os.path.join(self.d.uzak[OZEL], "maestro/kurulum-haritasi.json"))
        kod, c = self.calis("uygula")
        self.assertEqual(kod, g.HATA, c)
        self.assertIn("%s deposunda kurulum haritası yok (maestro/kurulum-haritasi.json" % OZEL, c)
        self.assertFalse([x for x in self.d.cagrilar if "install" in x])

    def test_acik_haritada_baska_depo_hata(self):
        h = json.loads(json.dumps(HARITA))
        h["girdiler"][0]["depo"] = OZEL
        self.d.uzak_yaz("sunucu/pi/kurulum-haritasi.json", json.dumps(h))
        kod, c = self.calis("uygula")
        self.assertEqual(kod, g.HATA, c)
        self.assertIn("bir harita yalnız kendi deposunu anlatır", c)

    def test_ayni_hedef_iki_depoda_isaretsiz_hicbir_sey_kurulmaz(self):
        self.kurulu_yap()
        self.d.uzak_yaz("sunucu/pi/panel/panel.py", "panel v2\n")
        self.d.uzak_yaz("maestro/ek/slack.py", "slack ozel\n", depo=OZEL)
        self.ozel_harita(self.ek_girdi("maestro/ek/slack.py", "~/maestro-slack/slack.py"))
        for komut in ("fark", "uygula"):
            kod, c = self.calis(komut)
            self.assertEqual(kod, g.HATA, c)
            self.assertIn("iki kaynak aynı hedefe gidiyor: %s/maestro-slack/slack.py (maestro:sunucu/pi/slack/slack.py ve %s:maestro/ek/slack.py)"
                          % (EV, OZEL), c)
        self.assertEqual(oku(self.d.fs(EV + "/maestro-panel/panel.py")), "panel v1\n")

    def test_ustte_ozel_kurulur_kalkinca_acik_doner(self):
        slack = self.d.fs(EV + "/maestro-slack/slack.py")
        self.kurulu_yap()
        self.d.uzak_yaz("maestro/ek/slack.py", "slack ozel\n", depo=OZEL)
        self.d.uzak_yaz("maestro/ek/yalniz-ozel.py", "ozel\n", depo=OZEL)
        self.ozel_harita(self.ek_girdi("maestro/ek/", "~/maestro-slack/", ustte=True, kip="0600"))
        kod, c = self.calis("fark")
        self.assertEqual(kod, g.FARK_VAR, c)
        self.assertIn("özel katman üstte (1):\n  ~/maestro-slack/slack.py  ← %s:maestro/ek/slack.py (açık depodaki kurulmaz: sunucu/pi/slack/slack.py)"
                      % OZEL, c)
        kod, c = self.calis("fark", "--json")
        self.assertEqual([(x["hedef"], x["depo"], x["kaynak"], x["alttaki"]) for x in json.loads(c)["ustte"]],
                         [(EV + "/maestro-slack/slack.py", OZEL, "maestro/ek/slack.py", "maestro:sunucu/pi/slack/slack.py")])
        kod, c = self.calis("uygula")
        self.assertEqual((kod, oku(slack)), (g.TAMAM, "slack ozel\n"), c)
        kod, c = self.calis("fark")                                          # özel katman üstteyken fark yok, açık olan "farklı" sayılmaz
        self.assertEqual(kod, g.TAMAM, c)
        # açık depodaki değişince de özel olan kalır
        self.d.uzak_yaz("sunucu/pi/slack/slack.py", "slack v2\n")
        kod, c = self.calis("fark")
        self.assertEqual((kod, oku(slack)), (g.TAMAM, "slack ozel\n"), c)
        # özel dosya kalkar: açık olan yeniden kurulur; öksüz ya da "Pi'de değişmiş" değil. Yalnız özelde olan ise öksüz kalır.
        for f in ("slack.py", "yalniz-ozel.py"):
            os.remove(os.path.join(self.d.uzak[OZEL], "maestro/ek", f))
        self.d.uzak_yaz("maestro/ek/baska.py", "baska\n", depo=OZEL)
        kod, c = self.calis("fark", "--json")
        j = json.loads(c)
        self.assertEqual(kod, g.FARK_VAR)
        self.assertEqual([(x["hedef"], x["depo"]) for x in j["farkli"]], [(EV + "/maestro-slack/slack.py", "maestro")])
        self.assertEqual((j["pi_degismis"], j["bilinmeyen"], j["ustte"], j["oksuz"]), ([], [], [], [EV + "/maestro-slack/yalniz-ozel.py"]))
        kod, c = self.calis("uygula")
        self.assertEqual((kod, oku(slack)), (g.TAMAM, "slack v2\n"), c)
        self.assertEqual(oku(self.d.fs(EV + "/maestro-slack/yalniz-ozel.py")), "ozel\n")

    def test_ustte_elle_degisen_pi_dosyasini_ezmez(self):
        """Pi'de elle değişmiş dosya özel katman üstteyken de "Pi'de değişmiş"tir."""
        self.kurulu_yap()
        yaz(self.d.fs(EV + "/maestro-slack/slack.py"), "elle\n")
        self.d.uzak_yaz("maestro/ek/slack.py", "slack ozel\n", depo=OZEL)
        self.ozel_harita(self.ek_girdi("maestro/ek/slack.py", "~/maestro-slack/slack.py", ustte=True))
        self.calis("fark")
        kod, c = self.calis("uygula")
        self.assertEqual((kod, oku(self.d.fs(EV + "/maestro-slack/slack.py"))), (g.FARK_VAR, "elle\n"), c)

    def test_haritalar_arasi_tasinan_ayni_icerik_ayni_sayilir(self):
        self.kurulu_yap()
        os.remove(os.path.join(self.d.uzak["maestro"], "sunucu/pi/slack/slack.py"))
        h = {"girdiler": [x for x in HARITA["girdiler"] if x["kaynak"] != "sunucu/pi/slack/slack.py"]}
        self.d.uzak_yaz("sunucu/pi/kurulum-haritasi.json", json.dumps(h))
        self.d.uzak_yaz("maestro/slack.py", "slack v1\n", depo=OZEL)
        self.ozel_harita(self.ek_girdi("maestro/slack.py", "~/maestro-slack/slack.py", yeniden_baslat="maestro-slack"))
        self.d.birimler[("kullanici", "maestro-slack")] = "active"
        self.assertEqual(self.calis("fark")[0], g.TAMAM)
        kod, c = self.calis("uygula")
        self.assertEqual(kod, g.TAMAM, c)
        self.assertEqual([x for x in self.d.cagrilar if "install" in x or "restart" in x], [])

    def test_haritadan_cikan_oksuz_dosya_yerinde_kalir(self):
        self.kurulu_yap()
        h = {"girdiler": [x for x in HARITA["girdiler"] if x["kaynak"] != "sunucu/pi/slack/slack.py"]}
        self.d.uzak_yaz("sunucu/pi/kurulum-haritasi.json", json.dumps(h))
        slack = EV + "/maestro-slack/slack.py"
        kod, c = self.calis("fark")
        self.assertEqual(kod, g.TAMAM, c)                                    # çıkış kodunu değiştirmez
        self.assertIn("yönetimden çıkan (daha önce kurulmuş, artık hiçbir haritada yok; dokunulmaz) (1):\n  ~/maestro-slack/slack.py", c)
        self.assertEqual(json.loads(self.calis("fark", "--json")[1])["oksuz"], [slack])
        self.assertEqual(self.calis("uygula")[0], g.TAMAM)
        self.assertEqual(oku(self.d.fs(slack)), "slack v1\n")
        os.remove(self.d.fs(slack))                                          # sahibi sildi: artık söylenmez
        self.assertEqual(json.loads(self.calis("fark", "--json")[1])["oksuz"], [])


class YeniSurumOnDenetimi(Temel):
    """uygula'dan önce: son "fark"ta görülen commit mi (imza kapalıyken) ve yeni sürümün istediği ayarlar tam mı."""

    def test_farktan_beri_degisen_uc_kurulmaz(self):
        self.kurulu_yap()
        self.d.uzak_yaz("sunucu/pi/panel/panel.py", "panel v2\n")
        self.calis("fark")
        self.d.uzak_yaz("sunucu/pi/slack/slack.py", "slack v2\n")            # görüldükten sonra birleşen
        self.calis("fark", EV + "/maestro-panel/panel.py")                   # HEDEF'li fark "görüldü" saymaz
        kod, c = self.calis("uygula")
        self.assertEqual(kod, g.HATA, c)
        self.assertIn("depo son 'fark'tan beri değişti (maestro m000002 → m000003)", c)
        self.assertIn("maestro-guncelle uygula --commit m000003", c)
        self.assertEqual(oku(self.d.fs(EV + "/maestro-panel/panel.py")), "panel v1\n")
        kod, c = self.calis("uygula", "--commit", "abcdef0")
        self.assertEqual(kod, g.HATA, c)
        self.assertEqual(self.calis("fark")[0], g.FARK_VAR)
        kod, c = self.calis("uygula")
        self.assertEqual((kod, oku(self.d.fs(EV + "/maestro-slack/slack.py"))), (g.TAMAM, "slack v2\n"), c)

    def test_commit_bilerek_gecer(self):
        o = self.ortam()
        durum = {"calistirmalar": [{"komut": "fark", "hedefler": [], "sonuc": "fark_var", "commit": {"maestro": "1" * 7, OZEL: "2" * 7}}]}
        h = {"commit": {"maestro": "a" * 40, OZEL: "b" * 40}}
        s = g._arguman(["uygula", "--commit", "a" * 7, "--commit", "b" * 40])
        g._fark_goruldu_mu(o, s, h, durum)
        with self.assertRaisesRegex(g.GuncelleHatasi, OZEL):
            g._fark_goruldu_mu(o, g._arguman(["uygula", "--commit", "a" * 7]), h, durum)
        for kotu in ("abc", "HEAD", "A" * 7, "-x"):
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                g._arguman(["uygula", "--commit=" + kotu])

    AYAR = "import sys\nprint('eksik: MAESTRO_X' if %d else 'tamam')\nsys.exit(%d if sys.argv[1:] == ['dogrula'] else 9)\n"

    def ayarli(self, kod):
        self.d.uzak_yaz("sunucu/pi/lib/ayar.py", self.AYAR % (kod, kod))
        asil = self.d.calistir

        def cal(argv, z=30, girdi=None):
            if argv[0] == sys.executable:
                self.ayar_cagri.append(argv)
                p = subprocess.run(argv, capture_output=True, text=True, encoding="utf-8", timeout=60)
                return p.returncode, p.stdout, p.stderr
            return asil(argv, z, girdi)
        self.ayar_cagri = []
        self.d.calistir = cal

    def test_eksik_ayarda_hicbir_sey_kurulmaz(self):
        self.kurulu_yap()
        self.d.uzak_yaz("sunucu/pi/panel/panel.py", "panel v2\n")
        self.ayarli(5)
        self.calis("fark")
        kod, c = self.calis("uygula")
        self.assertEqual(kod, g.HATA, c)
        self.assertIn("yeni sürümün istediği ayar eksik; hiçbir şey kurulmadı", c)
        self.assertIn("eksik: MAESTRO_X", c)
        self.assertEqual((oku(self.d.fs(EV + "/maestro-panel/panel.py")), self.calistirmalar()), ("panel v1\n", []))
        self.assertEqual(self.ayar_cagri, [[sys.executable, "-I", os.path.join(self.d.fs(EV + "/depolar/maestro"), *g.AYAR_KAYNAK.split("/")),
                                            "dogrula"]])

    def test_denetim_calismazsa_uyarir_kurar(self):
        self.kurulu_yap()
        self.ayarli(3)
        self.calis("fark")
        kod, c = self.calis("uygula")
        self.assertEqual(kod, g.TAMAM, c)
        self.assertIn("UYARI: yeni sürümün ayar denetimi çalışmadı (çıkış 3)", c)
        self.assertTrue(os.path.exists(self.d.fs("/usr/local/lib/maestro/ayar.py")))
        self.ayar_cagri.clear()
        self.assertEqual(self.calis("uygula")[0], g.TAMAM)                   # kurulacak dosya yok: denetim de koşmaz
        self.assertEqual(self.ayar_cagri, [])


class KayitGuveni(Temel):
    def test_kayittaki_hedef_guven_sinirinin_disindaysa_geri_konmaz(self):
        """kayit.json ~ altında: elle değiştirilmiş bir kayıt root'un başka bir dosyasının üstüne yazdıramaz."""
        self.kurulu_yap()
        self.d.uzak_yaz("sunucu/pi/lib/modul.py", "modul v2\n")
        self.calis("fark")
        self.assertEqual(self.calis("uygula")[0], g.TAMAM)
        run = self.calistirmalar()[-1]
        yol = os.path.join(self.yedek_kok(), run, "kayit.json")
        for hedef in ("/etc/sudoers.d/maestro", "/usr/local/lib/maestro/../../bin/maestro-x", EV + "/.ssh/authorized_keys"):
            k = json.loads(oku(yol))
            asil = k["dosyalar"][0]["hedef"]
            k["dosyalar"][0]["hedef"] = hedef
            yaz(yol, json.dumps(k))
            kod, c = self.calis("geri-al", run)
            self.assertEqual(kod, g.HATA, c)
            self.assertIn("güven sınırının dışında", c)
            self.assertFalse(os.path.lexists(self.d.fs("/etc/sudoers.d/maestro")))
            self.assertFalse(os.path.lexists(self.d.fs(EV + "/.ssh/authorized_keys")))
            k["dosyalar"][0]["hedef"] = asil
            yaz(yol, json.dumps(k))


class ImzaTemel(GitTemel):
    """Gerçek git + geçici SSH anahtarları (ssh-keygen); Pi'de iki depo da imza zorunlu, açık depo kimliksiz."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.anahtar_dizini = tempfile.mkdtemp(prefix="anahtar-")
        for ad in ("ana", "yedek", "yabanci"):
            subprocess.run([SSH_KEYGEN, "-q", "-t", "ed25519", "-N", "", "-C", "sinama", "-f", os.path.join(cls.anahtar_dizini, ad)], check=True,
                           capture_output=True, timeout=60)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.anahtar_dizini, ignore_errors=True)
        super().tearDownClass()

    def imzacilar_metni(self, *adlar):
        return "".join('maestro-surum%s namespaces="git" %s\n' % ("" if a == "ana" else "-" + a, " ".join(oku(os.path.join(self.anahtar_dizini, a + ".pub"))
                                                                                                    .split()[:2])) for a in adlar)

    def zorunlu_yap(self):
        j = json.loads(guven_metni("zorunlu"))
        j["depolar"]["maestro"]["kimlikli"] = False
        yaz(self.d.fs(g.GUVEN_DOSYASI), json.dumps(j))
        yaz(self.d.fs(g.IMZACILAR), "# sınama\n" + self.imzacilar_metni("ana", "yedek"))

    def setUp(self):
        super().setUp()
        self.zorunlu_yap()
        self.ilk_uc = {ad: self.git("-C", yol, "rev-parse", "HEAD").strip() for ad, yol in self.d.uzak.items()}
        for ad in self.d.uzak:
            self.etiketle(ad, "pi-20261224-1")

    def etiketle(self, ad, etiket, commit="HEAD", anahtar="ana", ek=()):
        """anahtar None: açıklamalı ama imzasız; "hafif": açıklamasız etiket."""
        r = ["-C", self.d.uzak[ad], "-c", "user.name=s", "-c", "user.email=s@ornek", "-c", "gpg.format=ssh"]
        if anahtar == "hafif":
            self.git(*(r + ["tag", *ek, etiket, commit]))
        elif anahtar is None:
            self.git(*(r + ["tag", "-a", "-m", "x", *ek, etiket, commit]))
        else:
            self.git(*(r + ["-c", "user.signingkey=" + os.path.join(self.anahtar_dizini, anahtar), "tag", "-s", "-m", "x", *ek, etiket, commit]))

    def degistir(self, rel, metin, ad="maestro"):
        yaz(os.path.join(self.d.uzak[ad], rel), metin)
        return self.commit(ad, "degisti: " + rel)

    def calis(self, *argv):
        with contextlib.redirect_stderr(io.StringIO()) as hata:
            sonuc = super().calis(*argv)
        self.hata = hata.getvalue()
        return sonuc

    def kopya(self, ad="maestro"):
        return self.d.fs(EV + "/depolar/" + ad)

    def bas(self, ad="maestro"):
        return self.git("-C", self.kopya(ad), "rev-parse", "HEAD").strip()

    def reddedilir(self, icinde, komut="uygula"):
        """Hata: ileti anlaşılır, kurulu dosyalar ve yerel kopyanın ucu yerinde."""
        once, bas = self.pi_dosyalari(), self.bas()
        kod, c = self.calis(komut)
        self.assertEqual(kod, g.HATA, c)
        self.assertIn(icinde, c)
        self.assertEqual((self.pi_dosyalari(), self.bas()), (once, bas))
        self.assertFalse([x for x in self.d.cagrilar if "install" in x or "restart" in x])
        return c


@unittest.skipUnless(_git_var() and SSH_KEYGEN, "git ya da ssh-keygen yok")
class ImzaliGit(ImzaTemel):
    def test_ilk_kurulum_ve_guncelleme(self):
        kod, c = self.calis("uygula", "--hepsi")
        self.assertEqual(kod, g.TAMAM, c)
        self.assertIn("maestro: pi-20261224-1 (imzalı)\n", c)
        self.assertEqual((oku(self.d.fs(EV + "/maestro-panel/panel.py")), oku(self.d.fs("/usr/local/lib/maestro/ortak/maestro-defter"))),
                         ("panel v1\n", "defter v1\n"))
        self.assertEqual([x[-6:-2] if "clone" in x else x[-4:] for x in self.d.ag],
                         [["--no-checkout", "--single-branch", "--branch", "main"], ["fetch", "--quiet", "--tags", "origin"]] * 2)
        self.assertEqual({x[0] for x in self.d.ag if URL[OZEL] in x or self.kopya(OZEL) + g.YENI_EK in x}, {"maestro-git"})
        for x in self.d.ag:                                                  # açık depo: kimliksiz düz git
            if x[0] == "git":
                self.assertEqual(tuple(x[1:1 + len(g.YEREL_ONEK + g.AG_ONEK)]), g.YEREL_ONEK + g.AG_ONEK)
        self.assertEqual(self.izinsiz, [])
        self.assertEqual(sorted(os.listdir(self.d.fs(EV + "/depolar"))), ["maestro", OZEL])
        self.assertEqual(sorted(x for x in os.listdir(self.kopya(OZEL)) if x != ".git"), ["maestro", "ortak"])   # seyrek: "baska/" gelmez
        for ad in ("maestro", OZEL):
            self.assertEqual(self.git("-C", self.kopya(ad), "status", "--porcelain"), "")
        # imzasız yeni commit kurulmaz, sayılır; harita dışı dosya sayılmaz
        self.degistir("sunucu/pi/panel/panel.py", "panel v2\n")
        self.degistir("BELGE.md", "belge\n")
        kod, c = self.calis("fark")
        self.assertEqual(kod, g.TAMAM, c)
        self.assertIn("maestro: pi-20261224-1 (imzalı); imza bekleyen 1 commit", c)
        kod, c = self.calis("fark", "--json")
        self.assertEqual(json.loads(c)["imza"]["maestro"], {"kip": "zorunlu", "etiket": "pi-20261224-1", "commit": self.ilk_uc["maestro"][:7],
                                                           "bekleyen": 1})
        self.assertEqual(self.calis("uygula")[0], g.TAMAM)
        self.assertEqual(oku(self.d.fs(EV + "/maestro-panel/panel.py")), "panel v1\n")
        kod, c = self.calis("durum")
        self.assertIn("güven: maestro imza zorunlu · %s imza zorunlu" % OZEL, c)
        self.assertIn("maestro: pi-20261224-1 (imzalı); imza bekleyen 1 commit", c)
        # yedek anahtarla imzalanan etiket: kurulur (uygula, fark'ta görülmese de: commit'i etiket bağlar)
        self.etiketle("maestro", "v0.8.0", anahtar="yedek")
        kod, c = self.calis("uygula")
        self.assertEqual((kod, oku(self.d.fs(EV + "/maestro-panel/panel.py"))), (g.TAMAM, "panel v2\n"), c)
        self.assertIn("maestro: v0.8.0 (imzalı)\n", c)
        self.assertEqual(json.loads(oku(self.d.fs(EV + "/.local/state/maestro/kurulu-surum.json")))["surum"], "0.8.0")
        self.assertEqual(self.calis("fark", EV + "/maestro-panel/panel.py")[0], g.TAMAM)

    def test_gecersiz_etiketler_yok_sayilir(self):
        self.kurulu_yap()
        self.degistir("sunucu/pi/panel/panel.py", "panel kotu\n")
        self.etiketle("maestro", "v0.9.0", anahtar="yabanci")
        self.etiketle("maestro", "v0.9.1", anahtar=None)
        self.etiketle("maestro", "v0.9.2", anahtar="hafif")
        self.etiketle("maestro", "surum-9")                                  # imza geçerli, ad kurala uymuyor
        self.etiketle("maestro", "v0.9.3-rc1")
        self.etiketle("maestro", "gecici-ad")                                # imza geçerli; aynı nesne başka adla gösterilir
        self.git("-C", self.d.uzak["maestro"], "update-ref", "refs/tags/v0.9.4", self.git("-C", self.d.uzak["maestro"], "rev-parse", "gecici-ad").strip())
        self.etiketle("maestro", "v0.9.5", commit="HEAD^{tree}")             # commit'i değil ağacı gösterir
        self.etiketle("maestro", "v0.9.6", commit="pi-20261224-1")           # etiketin etiketi
        kod, c = self.calis("uygula")
        self.assertEqual((kod, oku(self.d.fs(EV + "/maestro-panel/panel.py"))), (g.TAMAM, "panel v1\n"), c)
        self.assertIn("maestro: pi-20261224-1 (imzalı); imza bekleyen 1 commit", c)
        for e in ("v0.9.0", "v0.9.1", "v0.9.2", "v0.9.4"):
            self.assertIn("UYARI: imzası doğrulanmayan etiket yok sayıldı: %s (maestro)" % e, self.hata)
        for e in ("surum-9", "v0.9.3-rc1"):
            self.assertNotIn(e, self.hata)

    def test_imzali_etiket_yoksa_hicbir_sey_kurulmaz(self):
        self.git("-C", self.d.uzak["maestro"], "tag", "-d", "pi-20261224-1")
        kod, c = self.calis("uygula")
        self.assertEqual(kod, g.HATA, c)
        self.assertIn("maestro deposunda main üzerinde geçerli imzalı etiket yok; hiçbir şey kurulmadı", c)
        self.assertEqual(self.pi_dosyalari(), {})
        self.assertFalse(os.path.exists(self.kopya()))                       # asıl yerde yarım kopya kalmaz
        self.etiketle("maestro", "pi-20261224-1")                            # artık .yeni kenara alınır, kurulum sürer
        kod, c = self.calis("uygula")
        self.assertEqual(kod, g.TAMAM, c)
        self.assertIn("önceki yarım kopya kenara alındı", self.hata)

    def test_yeri_degisen_etiket(self):
        self.kurulu_yap()
        self.degistir("sunucu/pi/panel/panel.py", "panel v2\n")
        self.etiketle("maestro", "pi-20261224-1", ek=("-f",))
        self.reddedilir("maestro deposu çekilemedi (ağ, kimlik ya da uzakta yeri değişmiş etiket)")

    def test_baska_daldaki_imzali_commit(self):
        self.kurulu_yap()
        u = self.d.uzak["maestro"]
        self.git("-C", u, "checkout", "-q", "-b", "yan")
        self.degistir("sunucu/pi/panel/panel.py", "panel yan\n")
        self.etiketle("maestro", "v0.9.0")
        self.git("-C", u, "checkout", "-q", "main")
        kod, c = self.calis("uygula")
        self.assertEqual((kod, oku(self.d.fs(EV + "/maestro-panel/panel.py"))), (g.TAMAM, "panel v1\n"), c)
        # main'e merge commit'iyle gelse de yan dalın commit'i ilk ebeveyn zincirinde değildir
        self.degistir("BELGE.md", "x\n")
        self.git("-C", u, "-c", "user.name=s", "-c", "user.email=s@ornek", "merge", "-q", "--no-ff", "-m", "birlestir", "yan")
        kod, c = self.calis("uygula")
        self.assertEqual((kod, oku(self.d.fs(EV + "/maestro-panel/panel.py"))), (g.TAMAM, "panel v1\n"), c)

    def test_geriye_sarilmaz(self):
        self.kurulu_yap()
        self.degistir("sunucu/pi/panel/panel.py", "panel v2\n")
        self.etiketle("maestro", "v0.8.0")
        self.assertEqual(self.calis("uygula")[0], g.TAMAM)
        for y in (self.d.uzak["maestro"], self.kopya()):
            self.git("-C", y, "tag", "-d", "v0.8.0")                         # imzalı uç eski etikete düştü
        self.reddedilir("maestro deposu geriye sarılmadı")

    def test_uzakta_yeniden_yazilan_gecmis(self):
        self.kurulu_yap()
        self.degistir("sunucu/pi/panel/panel.py", "panel v2\n")
        self.etiketle("maestro", "v0.8.0")
        self.assertEqual(self.calis("uygula")[0], g.TAMAM)
        self.git("-C", self.d.uzak["maestro"], "reset", "-q", "--hard", self.ilk_uc["maestro"])
        self.degistir("sunucu/pi/panel/panel.py", "panel v3\n")
        self.etiketle("maestro", "v0.8.1")
        self.reddedilir("imzalı uçtan (v0.8.1")

    def test_cekmeyen_komutlar_imzasiz_uca_uymaz(self):
        self.kurulu_yap()
        self.degistir("sunucu/pi/panel/panel.py", "panel kotu\n")
        self.git("-C", self.kopya(), "pull", "-q", "--ff-only")              # biri kopyayı elle ilerletti
        for komut in (["fark", "~/maestro-panel/panel.py"], ["kur", "~/maestro-panel/panel.py"], ["koru", "~/maestro-panel/panel.py"]):
            kod, c = self.calis(*komut)
            self.assertEqual(kod, g.HATA, c)
            self.assertIn("imzalı bir etiketin commit'i değil", c)
        self.reddedilir("geriye sarılmadı")

    def test_adres_ve_ayar_denetimi_aga_cikmadan(self):
        """Adres güven dosyasından farklıysa ya da kopyanın ayarında/info'sunda beklenmeyen bir şey varsa ağa çıkılmaz."""
        self.kurulu_yap()
        m = self.kopya()
        yerel = lambda *r: self.git("-C", m, *r)                             # noqa: E731
        denemeler = [
            (lambda: yerel("config", "remote.origin.url", URL["maestro"] + ".git"), lambda: yerel("config", "remote.origin.url", URL["maestro"]),
             "adresi güven dosyasındakinden"),
            (lambda: yerel("config", "--add", "remote.origin.url", "https://github.com/baskasi/x"),
             lambda: yerel("config", "--replace-all", "remote.origin.url", URL["maestro"]), "adresi güven dosyasındakinden"),
            (lambda: yerel("config", "remote.origin.fetch", "+refs/heads/yan:refs/remotes/origin/main"),
             lambda: yerel("config", "remote.origin.fetch", g.IZINLI_FETCH[0]), "beklenmeyen dalları"),
            (lambda: yaz(os.path.join(m, ".git/info/attributes"), "*.py filter=x\n"), lambda: os.remove(os.path.join(m, ".git/info/attributes")),
             ".git/info/attributes içeriyor"),
            (lambda: yaz(os.path.join(m, ".git/info/grafts"), "x\n"), lambda: os.remove(os.path.join(m, ".git/info/grafts")), "info/grafts"),
        ]
        for anahtar, deger in (("core.sshCommand", "sh -c x"), ("url.https://github.com/baskasi/.insteadOf", "https://github.com/ubden/"),
                               ("include.path", "/tmp/x"), ("filter.x.smudge", "sh"), ("gpg.ssh.program", "/bin/true"), ("core.hooksPath", "/tmp"),
                               ("remote.origin.uploadpack", "x"), ("credential.helper", "x"), ("http.proxy", "x"), ("remote.origin.promisor", "true")):
            denemeler.append((lambda a=anahtar, d=deger: yerel("config", a, d), lambda a=anahtar: yerel("config", "--unset-all", a),
                              "izin verilmeyen anahtar var"))
        for boz, duzelt, ileti in denemeler:
            with self.subTest(ileti):
                boz()
                self.d.ag.clear()
                self.reddedilir(ileti)
                self.assertEqual(self.d.ag, [])
                duzelt()
        self.assertEqual(self.calis("fark")[0], g.TAMAM)

    def test_replace_kaydi_karari_etkilemez(self):
        self.kurulu_yap()
        kotu = self.degistir("sunucu/pi/panel/panel.py", "panel kotu\n")
        self.git("-C", self.kopya(), "fetch", "-q")
        self.git("-C", self.kopya(), "replace", self.ilk_uc["maestro"], kotu)
        kod, c = self.calis("uygula")
        self.assertEqual((kod, oku(self.d.fs(EV + "/maestro-panel/panel.py"))), (g.TAMAM, "panel v1\n"), c)

    def test_haritasi_bozuk_surume_hic_gecilmez(self):
        self.kurulu_yap()
        self.degistir("sunucu/pi/kurulum-haritasi.json", '{"girdiler": [{"kaynak": "a", "hedef": "/etc/sudoers"}]}')
        self.etiketle("maestro", "v0.8.0")
        self.reddedilir("kurulum haritası geçersiz")

    def test_sig_kopya_depo_gecisi_ister(self):
        yaz(self.d.fs(g.GUVEN_DOSYASI), guven_metni())
        self.kurulu_yap()                                                    # imza kapalıyken sığ klon
        self.zorunlu_yap()
        self.reddedilir("maestro-guncelle depo-gecis maestro")
        self.assertEqual(self.calis("depo-gecis", "maestro")[0], g.TAMAM)
        self.assertEqual(self.calis("depo-gecis", OZEL)[0], g.TAMAM)
        self.assertEqual(self.calis("fark")[0], g.TAMAM)


class ImzaCI(unittest.TestCase):
    def test_ci_de_imza_sinamalari_atlanmaz(self):
        if os.environ.get("CI"):
            self.assertTrue(_git_var() and SSH_KEYGEN, "CI'de git ve ssh-keygen zorunlu: imza sınamaları atlanamaz")


@unittest.skipUnless(_git_var() and SSH_KEYGEN, "git ya da ssh-keygen yok")
class KirliKlon(ImzaTemel):
    """Yerel kopyadaki elle değişiklik kurulmaz: git status'un gördüğü de görmediği de."""

    def setUp(self):
        super().setUp()
        self.kurulu_yap()
        self.kirli = os.path.join(self.kopya(), "sunucu/pi/panel/panel.py")

    def test_kaydedilmemis_degisiklik(self):
        yaz(self.kirli, "elle\n")
        self.reddedilir("kaydedilmemiş değişiklik var (1 dosya)")
        yaz(self.d.fs(g.GUVEN_DOSYASI), guven_metni())                       # imza kapalıyken de: main'deyken ağa çıkmadan durur
        self.d.ag.clear()
        self.reddedilir("main dalında ve kaydedilmemiş değişiklik var")
        self.assertEqual(self.d.ag, [])

    def test_gitin_gizledigi_degisiklik(self):
        for bayrak in ("--assume-unchanged", "--skip-worktree"):
            with self.subTest(bayrak):
                self.git("-C", self.kopya(), "update-index", bayrak, "sunucu/pi/panel/panel.py")
                yaz(self.kirli, "elle\n")
                self.assertEqual(self.git("-C", self.kopya(), "status", "--porcelain"), "")
                c = self.reddedilir("1 dosya imzalı commit'teki içerikle aynı değil")
                self.assertIn("sunucu/pi/panel/panel.py", c)
                kod, c = self.calis("kur", "~/maestro-panel/panel.py")
                self.assertEqual(kod, g.HATA, c)
                yaz(self.kirli, "panel v1\n")
                self.git("-C", self.kopya(), "update-index", bayrak.replace("--", "--no-"), "sunucu/pi/panel/panel.py")

    def test_denetimden_sonra_degisen_kaynak_kurulu_kalmaz(self):
        """kaynak_dogrula'dan sonra yerel kopyadaki dosya değişirse kurulan içeriğin özeti tutmaz: geri konur."""
        self.degistir("sunucu/pi/lib/modul.py", "modul v2\n")
        self.etiketle("maestro", "v0.8.0")
        self.d.install_kanca = lambda dst: yaz(os.path.join(self.kopya(), "sunucu/pi/lib/modul.py"), "araya giren\n")
        kod, c = self.calis("uygula")
        self.assertEqual(kod, g.HATA, c)
        self.assertEqual(oku(self.d.fs("/usr/local/lib/maestro/modul.py")), "modul v1\n")


@unittest.skipUnless(_git_var() and SSH_KEYGEN, "git ya da ssh-keygen yok")
class DepoGecis(ImzaTemel):
    """Yeni başlangıçlı (geçmişi ortak olmayan) depoya geçiş: yalnız yerel kopya değişir."""

    def setUp(self):
        super().setUp()
        yaz(self.d.fs(g.GUVEN_DOSYASI), guven_metni())                       # bugünkü Pi: imza kapalı, sığ kopya
        self.kurulu_yap()
        self.d.birimler[("kullanici", "maestro-panel")] = "active"
        yaz(self.d.fs(EV + "/maestro-slack/slack.py"), "slack elle\n")
        self.calis("fark")
        self.calis("fark", "~/maestro-slack/slack.py")
        self.assertEqual(self.calis("koru", "~/maestro-slack/slack.py")[0], g.TAMAM)
        self.assertIn(self.calis("uygula")[0], (g.TAMAM, g.FARK_VAR))
        self.eski = self.bas()
        self.yeni_baslangic()
        self.zorunlu_yap()
        self.once, self.once_durum = self.pi_dosyalari(), self.durum()

    def yeni_baslangic(self, etiket="v0.8.0"):
        u = self.d.uzak["maestro"]
        os.rename(os.path.join(u, ".git"), os.path.join(tempfile.mkdtemp(dir=self.gecici), "eski"))   # nesneler salt okunur
        yaz(os.path.join(u, "LICENSE"), "lisans\n")
        self.git("init", "-q", u)
        self.git("-C", u, "checkout", "-q", "-b", "main")
        self.commit("maestro", "yeni baslangic " + etiket)      # aynı saniyede iki kök commit aynı kimliği almasın
        self.etiketle("maestro", etiket)

    def degismedi(self):
        d = self.durum()
        self.assertEqual({k: d.get(k) for k in ("taban", "korunan", "kurulu_commit", "bekleyen", "hata")},
                         {k: self.once_durum.get(k) for k in ("taban", "korunan", "kurulu_commit", "bekleyen", "hata")})
        self.assertEqual(self.pi_dosyalari(), self.once)
        self.assertFalse([x for x in self.d.cagrilar if "install" in x or "restart" in x or x[0] == "sudo"])

    def gecis_klasorleri(self):
        k = self.d.fs(EV + g.GECIS_DIZINI)
        return sorted("%s/%s" % (z, x) for z in os.listdir(k) for x in os.listdir(os.path.join(k, z))) if os.path.isdir(k) else []

    def test_gecis_ve_geri(self):
        self.assertTrue(self.once_durum["korunan"])
        self.reddedilir("maestro-guncelle depo-gecis maestro")               # sığ kopya
        self.once_durum = self.durum()
        kod, c = self.calis("depo-gecis", "maestro")
        self.assertEqual(kod, g.TAMAM, c)
        self.degismedi()
        yeni = self.bas()
        self.assertNotEqual(yeni, self.eski)
        self.assertIn("maestro: v0.8.0 (imzalı)", c)
        self.assertIn("%s → %s" % (self.eski[:7], yeni[:7]), c)
        self.assertIn("geri: maestro-guncelle depo-gecis maestro --geri", c)
        self.assertEqual(self.git("-C", self.kopya(), "rev-parse", "--is-shallow-repository").strip(), "false")
        self.assertEqual([x.split("/")[1] for x in self.gecis_klasorleri()], ["maestro"])
        self.assertEqual(self.calis("depo-gecis", OZEL)[0], g.TAMAM)         # ikinci depo: yalnız sığ kopyadan tama
        self.degismedi()
        kod, c = self.calis("fark")
        self.assertEqual(kod, g.FARK_VAR, c)                                 # yalnız korunan dosya
        self.assertIn("korunuyor (koru denmişti", c)
        self.assertIn("yerel kopyada bulunmuyor", c)                         # eski kurulu commit yeni geçmişte yok: hata değil
        self.assertEqual(json.loads(self.calis("fark", "--json")[1])["farkli"], [])
        kod, c = self.calis("durum")
        self.assertIn("depo geçişi: maestro %s" % yeni[:7], c)
        kod, c = self.calis("uygula")
        self.assertEqual((kod, self.pi_dosyalari()), (g.TAMAM, self.once), c)
        self.once_durum = self.durum()

        os.remove(self.d.fs(g.GUVEN_DOSYASI))                                # geri dönüş güven dosyasını istemez
        kod, c = self.calis("depo-gecis", "maestro", "--geri")
        self.assertEqual((kod, self.bas()), (g.TAMAM, self.eski), c)
        self.degismedi()
        self.assertNotIn("maestro", self.durum()["gecis"])
        self.assertEqual(sorted(x.split("/")[1] for x in self.gecis_klasorleri()), ["maestro" + g.YENI_EK, OZEL])
        yaz(self.d.fs(g.GUVEN_DOSYASI), guven_metni())
        kod, c = self.calis("depo-gecis", "maestro", "--geri")
        self.assertEqual(kod, g.HATA, c)
        self.assertIn("geri alınacak depo geçişi yok", c)

    def test_gecmisi_ortak_olmayan_tam_kopya(self):
        self.assertEqual(self.calis("depo-gecis", "maestro")[0], g.TAMAM)
        self.assertEqual(self.calis("depo-gecis", OZEL)[0], g.TAMAM)
        self.yeni_baslangic("v0.8.1")
        self.reddedilir("geçmişi yerel kopyayla ortak değil (yeni başlangıçlı depo): hiçbir şey kurulmadı. Geçmek için: maestro-guncelle depo-gecis maestro")

    def test_ikinci_tasima_basarisizsa_eski_kopya_yerinde(self):
        asil, yeni = g.os.rename, self.kopya() + g.YENI_EK

        def dene(istisna):
            def rename(a, b):
                if a == yeni and b == self.kopya():
                    raise istisna
                return asil(a, b)
            g.os.rename = rename
            try:
                return self.calis("depo-gecis", "maestro")
            finally:
                g.os.rename = asil
        kod, c = dene(OSError(28, "yer yok"))
        self.assertEqual((kod, self.bas()), (g.HATA, self.eski), c)
        self.assertIn("eski kopya yerinde", c)
        self.degismedi()
        self.assertEqual(self.durum().get("gecis"), {})
        kod, c = dene(KeyboardInterrupt())
        self.assertNotEqual(kod, g.TAMAM)
        self.assertEqual(self.bas(), self.eski)
        self.assertEqual(self.durum().get("gecis"), {})

    def test_yeni_kopya_hazirlanamazsa_dokunulmaz(self):
        for boz, ileti in ((lambda: self.git("-C", self.d.uzak["maestro"], "tag", "-d", "v0.8.0"), "geçerli imzalı etiket yok"),
                           (lambda: shutil.move(self.d.uzak["maestro"], self.d.uzak["maestro"] + "-yok"), "klonlanamadı")):
            boz()
            kod, c = self.calis("depo-gecis", "maestro")
            self.assertEqual((kod, self.bas()), (g.HATA, self.eski), c)
            self.assertIn(ileti, c)
            self.degismedi()

    def test_yarim_yeni_kopya_silinmez_kenara_alinir(self):
        yaz(self.kopya() + g.YENI_EK + "/onemli.txt", "x\n")
        self.assertEqual(self.calis("depo-gecis", "maestro")[0], g.TAMAM)
        yarim = [x for x in self.gecis_klasorleri() if x.endswith(".yarim")]
        self.assertEqual(len(yarim), 1)
        self.assertEqual(oku(self.d.fs(EV + g.GECIS_DIZINI + "/" + yarim[0] + "/onemli.txt")), "x\n")

    def test_reddedilen_durumlar(self):
        def dene(ileti, *komut):
            kod, c = self.calis("depo-gecis", *komut)
            self.assertEqual((kod, self.bas()), (g.HATA, self.eski), c)
            self.assertIn(ileti, c)
        dene("güven dosyasında tanımlı değil", "baska")
        dene("depo adı geçersiz", "../maestro")
        yol = self.d.fs(EV + "/.local/state/maestro/guncelle.json")
        d = self.durum()
        yaz(yol, json.dumps(dict(d, bekleyen=[{"calistirma": "x", "birimler": ["maestro-panel"], "dosyalar": []}])))
        dene("bekleyen yeniden başlatma var", "maestro")
        yaz(yol, json.dumps(dict(d, gecis={"maestro": {"eski": EV + "/maestro-panel"}})))
        dene("yerinde değil", "maestro", "--geri")
        yaz(yol, json.dumps(d))
        # kurulu bir dosyanın yerinde klasör: plan kurulamaz, geçiş yapılmaz
        os.remove(self.d.fs("/usr/local/lib/maestro/modul.py"))
        os.makedirs(self.d.fs("/usr/local/lib/maestro/modul.py"))
        dene("geçiş yapılmadı, eski kopya yerinde", "maestro")
        shutil.move(self.kopya(), self.kopya() + "-baska")
        kod, c = self.calis("depo-gecis", "maestro")
        self.assertEqual(kod, g.HATA, c)
        self.assertIn("geçiş gerekmez", c)


if __name__ == "__main__":
    unittest.main()
