# -*- coding: utf-8 -*-
"""Sahte Pi: güncelleyicinin GERÇEK depo ağaçlarıyla uçtan uca sınaması. Ağ, sudo, systemd ve gerçek Pi yok; git ve ssh-keygen gerçek.
Sahte Pi'de her adımda O AN KURULU olan guncelle.py çalışır: kendini yükseltme (eski kod + yeni harita, yeni kod + eski durum dosyası)
gerçekte olduğu gibi denenir.

Yeni ağaç: bu çalışma kopyasındaki sunucu/pi. Eski ağaç: ESKI_COMMIT (tek haritalı düzenin son sürümü) ya da MAESTRO_SAHTE_PI_ESKI
klasörü; ikisi de yoksa (ör. geçmişsiz klon) yalnız yükseltme sınamaları atlanır. Özel ek depo: MAESTRO_SAHTE_PI_OZEL klasörü (içinde
maestro/kurulum-haritasi.json) ya da burada üretilen küçük örnek.
Çalıştırma: cd sunucu/pi/lib && python3 -m unittest test_sahte_pi"""
import contextlib
import importlib.util
import io
import json
import os
import pathlib
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import guncelle as g  # noqa: E402
import test_guncelle as tg  # noqa: E402
from test_guncelle import EV, oku, yaz  # noqa: E402

ESKI_COMMIT = "6b0a5e5"
LIB, BIN = "/usr/local/lib/maestro", "/usr/local/bin"
KENDI = LIB + "/guncelle.py"
PANEL = EV + "/maestro-panel/panel.py"
KAPSAM = ("sunucu/pi", "sunucu/posta", "surum/etiket-imzacilar")      # açık haritanın kaynakları (fazlası sınamayı yavaşlatır)
OZEL_KLASORLER = ("maestro", "ortak/istemci", "araclar")     # özel depodan sahte uzağa konanlar


def git_oku(*args, girdi=None):
    p = subprocess.run(["git", "-C", tg.DEPO_KOKU] + list(args), input=girdi, capture_output=True, timeout=300)
    if p.returncode:
        raise OSError(p.stderr.decode("utf-8", "replace")[-300:])
    return p.stdout


def calisma_agaci():
    """Bu kopyadaki KAPSAM (izlenen ve yeni dosyalar, diskteki içerikle): {depo yolu: (kip, bayt)}."""
    agac = {}
    yollar = git_oku("ls-files", "-z", "--cached", "--others", "--exclude-standard", "--", *KAPSAM).decode("utf-8")
    for rel in yollar.split("\0"):
        p = os.path.join(tg.DEPO_KOKU, *rel.split("/"))
        if rel and os.path.isfile(p):
            with open(p, "rb") as f:
                agac[rel] = ("100644", f.read())
    return agac


def commit_agaci(commit):
    agac, satirlar = {}, [s for s in git_oku("ls-tree", "-r", "-z", commit, "--", *KAPSAM).decode("utf-8").split("\0") if s]
    ham = git_oku("cat-file", "--batch", girdi="".join(s.split("\t")[0].split(" ")[2] + "\n" for s in satirlar).encode())
    i = 0
    for s in satirlar:
        son = ham.index(b"\n", i)
        n = int(ham[i:son].split(b" ")[2])
        agac[s.split("\t", 1)[1]] = ("100644", ham[son + 1:son + 1 + n])
        i = son + 1 + n + 1
    return agac


def klasor_agaci(kok, klasorler=("",)):
    agac = {}
    for k in klasorler:
        for dizin, alt, dosyalar in os.walk(os.path.join(kok, *k.split("/"))):
            alt[:] = [x for x in alt if x not in (".git", "node_modules", "__pycache__")]
            for f in dosyalar:
                p = os.path.join(dizin, f)
                with open(p, "rb") as d:
                    agac[os.path.relpath(p, kok).replace(os.sep, "/")] = ("100644", d.read().replace(b"\r\n", b"\n"))
    return agac


def eski_agac():
    kok = os.environ.get("MAESTRO_SAHTE_PI_ESKI")
    if kok:
        return klasor_agaci(kok, ("sunucu/pi", "sunucu/posta"))
    try:
        return commit_agaci(ESKI_COMMIT)
    except (OSError, subprocess.SubprocessError):
        return None


ESKI = eski_agac() if tg._git_var() else None
ESKI_NEDEN = "eski ağaç yok: %s bu kopyada değil, MAESTRO_SAHTE_PI_ESKI tanımsız" % ESKI_COMMIT


@unittest.skipUnless(tg._git_var() and tg.SSH_KEYGEN and tg.POSIX, "git, ssh-keygen ya da POSIX yok")
class SahtePi(unittest.TestCase):
    """Ortak dünya: çıplak "uzak" depolar, sahte Pi kökü, sahte sudo / systemctl / sağlık. Bilinmeyen komut sınamayı düşürür."""
    ozel_ad, ozel_url = tg.OZEL, tg.URL[tg.OZEL]

    @classmethod
    def setUpClass(cls):
        cls.anahtar_dizini = tempfile.mkdtemp(prefix="anahtar-")
        subprocess.run([tg.SSH_KEYGEN, "-q", "-t", "ed25519", "-N", "", "-C", "sinama", "-f", os.path.join(cls.anahtar_dizini, "ana")], check=True,
                       capture_output=True, timeout=60)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.anahtar_dizini, ignore_errors=True)

    def setUp(self):
        self.gecici = tempfile.mkdtemp(prefix="sahte-pi-")
        self.addCleanup(shutil.rmtree, self.gecici, True)
        self.d = tg.Dunya(self.gecici)
        shutil.rmtree(self.d.fs("/etc"))                                     # güven dosyası sınamaya göre konur
        self.url = {"maestro": g.ACIK_URL, self.ozel_ad: self.ozel_url}
        self.uzak = {ad: os.path.join(self.gecici, "ciplak", "%d.git" % i) for i, ad in enumerate(self.url)}
        genel = os.path.join(self.gecici, "genel.gitconfig")
        yaz(genel, "".join('[url "%s"]\n\tinsteadOf = %s\n' % (pathlib.Path(self.uzak[ad]).as_uri(), u) for ad, u in self.url.items())
            + '[protocol "file"]\n\tallow = always\n[user]\n\tname = sinama\n\temail = sinama@ornek\n[uploadpack]\n\tallowFilter = false\n')
        self.genv = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.genv.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=genel, GIT_TERMINAL_PROMPT="0")
        self.no, self.ayar_sonuc, self.ayar_cagri, self.bilinmeyen, self.ag = 0, (0, "", ""), 0, [], []
        for ad in self.uzak:
            self.yeni_uzak(ad)
        for b in ("maestro-panel", "maestro-slack", "maestro-uyan", "maestro-merkez", "maestro-terminal"):
            self.d.birimler[("kullanici", b)] = "active"
        ben = (os.geteuid(), os.getegid())
        self.kimlik = {"root": ben, "ubden": ben}

    def tearDown(self):
        self.assertEqual(self.bilinmeyen, [], "sahte Pi'nin tanımadığı komut çalıştırıldı")

    # --- uzak depolar
    def git(self, *r, girdi=None):
        p = subprocess.run(["git"] + list(r), env=self.genv, input=girdi, capture_output=True, timeout=300)
        self.assertEqual(p.returncode, 0, (r, p.stderr.decode("utf-8", "replace")[-500:]))
        return p.stdout.decode("utf-8", "replace").strip()

    def yeni_uzak(self, ad):
        shutil.rmtree(self.uzak[ad], ignore_errors=True)
        self.git("init", "-q", "--bare", "-b", "main", self.uzak[ad])

    def birlestir(self, ad, agac, ileti="degisiklik"):
        """main'e, ağacı verilen bir commit ekler (squash birleştirme gibi)."""
        self.no += 1
        p = subprocess.run(["git", "-C", self.uzak[ad], "rev-parse", "-q", "--verify", "refs/heads/main"], env=self.genv, capture_output=True, timeout=60)
        akis = [b"commit refs/heads/main\ncommitter s <s@ornek> %d +0000\ndata %d\n%s\n" % (1798000000 + self.no, len(ileti.encode()), ileti.encode())]
        if p.returncode == 0:
            akis.append(b"from %s\n" % p.stdout.strip())
        akis.append(b"deleteall\n")
        for rel, (kip, veri) in sorted(agac.items()):
            akis.append(b"M %s inline %s\ndata %d\n%s\n" % (kip.encode(), rel.encode("utf-8"), len(veri), veri))
        self.git("-C", self.uzak[ad], "fast-import", "--quiet", "--date-format=raw", girdi=b"".join(akis))
        return self.git("-C", self.uzak[ad], "rev-parse", "refs/heads/main")

    def etiketle(self, ad, etiket):
        self.git("-C", self.uzak[ad], "-c", "gpg.format=ssh", "-c", "user.signingkey=" + os.path.join(self.anahtar_dizini, "ana"),
                 "tag", "-s", "-m", etiket, etiket, "main")

    # --- sahte Pi
    def guven(self, imza, depolar=None, kimlikli=True):
        yaz(self.d.fs(g.GUVEN_DOSYASI), json.dumps({"surum": 1, "depolar": {a: {"url": self.url[a], "imza": imza, "kimlikli": kimlikli}
                                                                          for a in depolar or self.url}}))
        os.chmod(self.d.fs(g.GUVEN_DOSYASI), 0o644)
        os.chmod(self.d.fs("/etc/maestro"), 0o750)

    def imzacilar(self):
        yaz(self.d.fs(g.IMZACILAR), 'maestro-surum namespaces="git" %s\n' % " ".join(oku(os.path.join(self.anahtar_dizini, "ana.pub")).split()[:2]))
        os.chmod(self.d.fs(g.IMZACILAR), 0o644)

    def calistir(self, argv, zaman_asimi=30, girdi=None):
        a = argv[1:] if argv[0] == "sudo" else argv
        if a[0] == "maestro-git":
            self.ag.append(a)
            r = list(a[1:])
            izinli = [list(x) for x in (g.KLON, g.KLON_IMZALI)] if r[0] != "-C" else [list(x) for x in (g.CEK, g.CEK_IMZALI)]
            if (r[:-2] if r[0] != "-C" else r[2:]) not in izinli:
                self.bilinmeyen.append(argv)
                return 2, "", "izinsiz biçim"
            a = ["git"] + r
        if a[0] == "git":
            if argv[0] == "git" and ("clone" in a or "fetch" in a or "pull" in a):
                self.ag.append(a)
            p = subprocess.run(a, env=self.genv, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
            return p.returncode, p.stdout, p.stderr
        if a[0] == sys.executable:
            self.assertEqual((a[1], a[2:]), ("-I", [os.path.join(self.d.fs(EV + "/depolar/maestro"), "sunucu/pi/lib/ayar.py"), "dogrula"]))
            self.ayar_cagri += 1
            return self.ayar_sonuc
        if a[0] == "true":                                                   # birimsiz kurulum: MAESTRO_GUNCELLE_SYSTEMCTL=true
            return 0, "", ""
        sonuc = self.d.calistir(argv, zaman_asimi, girdi)
        if sonuc[0] == 127:
            self.bilinmeyen.append(argv)
        return sonuc

    def modul(self, yol):
        """Verilen klasördeki guncelle.py (yanındaki kararlilik.py ile), taze yüklenir."""
        eski = {k: sys.modules.pop(k, None) for k in ("kararlilik",)}
        yol_once = list(sys.path)
        yazma, sys.dont_write_bytecode = sys.dont_write_bytecode, True
        try:
            sp = importlib.util.spec_from_file_location("guncelle_kurulu", os.path.join(yol, "guncelle.py"))
            m = importlib.util.module_from_spec(sp)
            sp.loader.exec_module(m)
            return m
        finally:
            sys.dont_write_bytecode, sys.path[:] = yazma, yol_once
            sys.modules.pop("kararlilik", None)
            sys.modules.update({k: v for k, v in eski.items() if v is not None})

    def calis(self, *argv, modul=None, systemctl=("systemctl",)):
        """O an Pi'de kurulu olan güncelleyiciyi çalıştırır (modul: ilk kurulumda henüz kurulu olmayan)."""
        m = modul or self.modul(self.d.fs(LIB))
        cikti = io.StringIO()
        self.d.cagrilar = []
        o = m.Ortam(ev=EV, kok=self.d.pi, calistir=self.calistir, http=self.d.http, simdi=self.d.simdi, uyu=self.d.uyu, cikis=cikti, sudo=["sudo"],
                    systemctl=list(systemctl), slack=self.d.slack, telefon=self.d.tel, kendi=[self.d.fs(KENDI)], ic_birimler=set(),
                    bos_yer=lambda yol: self.d.bos, kimlik=self.kimlik, kip_denetle=True)
        with contextlib.redirect_stderr(io.StringIO()) as hata:
            kod = m.ana(list(argv), o)
        self.hata = hata.getvalue()
        self.d.an += 2
        return kod, cikti.getvalue()

    def tamam(self, *argv, kod=0, modul=None):
        k, c = self.calis(*argv, modul=modul)
        self.assertEqual(k, kod, (argv, c, self.hata))
        return c

    def fark(self, kod):
        return json.loads(self.tamam("fark", "--json", kod=kod))

    def kurulanlar(self):
        return sorted({x[-1][len(self.d.pi):].replace(g.GECICI_EK, "") for x in self.d.cagrilar if "install" in x or x[0] == "mv" or x[:2] == ["sudo", "mv"]})

    def durum(self):
        return json.loads(oku(self.d.fs(EV + "/.local/state/maestro/guncelle.json")))

    def pi_dosyalari(self):
        s = {}
        for kok, dizinler, dosyalar in os.walk(self.d.pi):
            dizinler[:] = [x for x in dizinler if os.path.join(kok, x)[len(self.d.pi):] not in (EV + "/depolar", EV + "/.yedek", EV + "/.local/state",
                                                                                              "/etc/maestro")]
            for f in dosyalar:
                p = os.path.join(kok, f)
                with open(p, "rb") as d:
                    s[p[len(self.d.pi):]] = (d.read(), os.lstat(p).st_mode)
        return s

    def degistir(self, agac, rel, ek):
        kip, veri = agac[rel]
        return dict(agac, **{rel: (kip, veri + ek)})


def ornek_ozel_agac(ad, eski_girdiler):
    """Eski haritanın özel depo girdilerine uyan küçük ağaç; haritalı hâli aynı girdileri + beceri ve çalışma alanı eklerini taşır."""
    agac = {}
    for x in eski_girdiler:
        rel = x["kaynak"].replace("*", "ornek")
        agac[rel] = ("100644", b"{}\n" if rel.endswith(".json") else b"#!/usr/bin/env python3\nprint('ornek')\n")
    ek = [{"depo": ad, "kaynak": "maestro/calisma-alani/.claude/skills/", "hedef": "~/maestro/.claude/skills/", "sahip": "ubden", "kip": "0644",
           "yeniden_baslat": "", "emin": True, "ustte": True},
          {"depo": ad, "kaynak": "maestro/calisma-alani/.claude/", "hedef": "~/maestro/.claude/", "sahip": "ubden", "kip": "0600",
           "yeniden_baslat": "", "emin": True, "gizli": True, "ustte": True}]
    haritali = dict(agac)
    haritali["maestro/kurulum-haritasi.json"] = ("100644", json.dumps({"surum": 1, "girdiler": eski_girdiler + ek}).encode())
    haritali["maestro/calisma-alani/.claude/rules/ozel.md"] = ("100644", b"ozel ek\n")
    haritali["maestro/calisma-alani/.claude/skills/ornek-beceri/SKILL.md"] = ("100644", b"---\nname: ornek-beceri\n---\n")
    return agac, haritali


@unittest.skipUnless(ESKI, ESKI_NEDEN)
class KendiniYukseltme(SahtePi):
    """Tek haritalı düzenden iki haritalı, sonra imzalı düzene geçiş; her adımda Pi'de kurulu olan kod çalışır."""

    def setUp(self):
        kok = tempfile.mkdtemp(prefix="eski-lib-")
        self.addCleanup(shutil.rmtree, kok, True)
        for f in ("guncelle.py", "kararlilik.py"):
            with open(os.path.join(kok, f), "wb") as d:
                d.write(ESKI["sunucu/pi/lib/" + f][1])
        self.eski_modul = self.modul(kok)
        self.ozel_ad = self.eski_modul.DEPOLAR[1]
        self.ozel_url = self.eski_modul.VARSAYILAN_URL[self.ozel_ad]
        self.assertEqual(self.eski_modul.VARSAYILAN_URL["maestro"], g.ACIK_URL)
        super().setUp()
        eski_girdiler = [x for x in json.loads(ESKI["sunucu/pi/kurulum-haritasi.json"][1])["girdiler"] if x["depo"] == self.ozel_ad]
        self.assertEqual(len(eski_girdiler), 5)
        disaridan = os.environ.get("MAESTRO_SAHTE_PI_OZEL")
        if disaridan:
            self.ozel_haritali = klasor_agaci(disaridan, OZEL_KLASORLER)
            self.ozel_haritasiz = {k: v for k, v in self.ozel_haritali.items() if not k.startswith("maestro/")}
        else:
            self.ozel_haritasiz, self.ozel_haritali = ornek_ozel_agac(self.ozel_ad, eski_girdiler)
        self.yeni = calisma_agaci()
        # Bugünkü Pi: eski harita ve eski kodla, güncelleyicinin kendisi kurdu
        self.birlestir("maestro", ESKI, "eski")
        self.birlestir(self.ozel_ad, self.ozel_haritasiz, "eski")
        self.tamam("uygula", "--hepsi", modul=self.eski_modul)
        self.tamam("fark")
        # Sahibinin elle değiştirip "koru" dediği bir dosya da olsun
        self.korunan = EV + "/maestro-slack/slack.py"
        with open(self.d.fs(self.korunan), "ab") as f:
            f.write(b"# elle\n")
        self.calis("fark", self.korunan)
        self.tamam("koru", self.korunan)
        self.ozel_hedefler = sorted(h for h in self.durum()["taban"] if h.startswith((LIB + "/ortak/", EV + "/.claude/bin/", EV + "/.claude/credentials/")))
        self.assertGreaterEqual(len(self.ozel_hedefler), 5)

    def ozel_kip(self, rel):
        """Özel haritanın bu dosyaya verdiği kip; birden çok girdi uyuyorsa "ustte" olan geçerlidir."""
        girdiler = json.loads(self.ozel_haritali["maestro/kurulum-haritasi.json"][1])["girdiler"]
        uyan = [x for x in girdiler if x["depo"] == self.ozel_ad
                and re.match(re.escape(x["kaynak"]).replace(r"\*", "[^/]*") + ("" if x["kaynak"].endswith("/") else r"\Z"), rel)]
        return int(max(uyan, key=lambda x: bool(x.get("ustte")))["kip"], 8)

    def yukselt(self, guven=True):
        """1. özel depoya harita; 2. güven dosyası; 3. yeni kod ve harita aynı commit'te; 4. eski kod kendini kurar."""
        self.birlestir(self.ozel_ad, self.ozel_haritali, "harita")
        self.assertEqual(self.fark(1)["farkli"], [])                         # eski kod için etkisiz (1: korunan dosya)
        if guven:
            self.guven("kapali")
            self.assertEqual(self.fark(1)["farkli"], [])
        self.birlestir("maestro", self.yeni, "iki harita, güven dosyası")
        self.calis("fark")
        kod, c = self.calis("uygula", "--yalniz", "*guncelle*")
        self.assertEqual(kod, 0, (c, self.hata))
        beklenen = sorted(h for h, rel in ((KENDI, "sunucu/pi/lib/guncelle.py"), (BIN + "/maestro-guncelle", "sunucu/pi/bin/maestro-guncelle"))
                          if ESKI[rel][1] != self.yeni[rel][1])
        self.assertEqual([x for x in self.kurulanlar()], beklenen, c)
        self.assertEqual(self.d.restartlar(), [])
        with open(self.d.fs(KENDI), "rb") as f:
            self.assertEqual(f.read(), self.yeni["sunucu/pi/lib/guncelle.py"][1])

    def test_bastan_sona(self):
        once_durum = self.durum()
        self.yukselt()
        # 5. yeni kod, eski durum dosyası: beş özel hedef yine yönetiliyor ve aynı
        j = self.fark(1)
        self.assertEqual([x for x in j["oksuz"] if x in self.ozel_hedefler], [])
        bozuk = {x["hedef"] for alan in ("farkli", "eksik", "bilinmeyen", "pi_degismis", "engel", "kip", "bag") for x in j[alan]}
        self.assertEqual(bozuk & set(self.ozel_hedefler), set())
        self.assertEqual(j["imza"], {"maestro": {"kip": "kapali"}, self.ozel_ad: {"kip": "kapali"}})
        d = self.durum()
        self.assertEqual({h: d["taban"][h] for h in self.ozel_hedefler}, {h: once_durum["taban"][h] for h in self.ozel_hedefler})
        self.assertEqual(d["korunan"], once_durum["korunan"])
        c = self.tamam("uygula", "--hepsi")
        self.assertTrue(os.access(self.d.fs(BIN + "/maestro-etiket"), os.X_OK), c)
        for rel in self.ozel_haritali:
            if rel.startswith("maestro/calisma-alani/.claude/"):
                p = self.d.fs(EV + "/maestro/.claude/" + rel[len("maestro/calisma-alani/.claude/"):])
                self.assertEqual(os.stat(p).st_mode & 0o777, self.ozel_kip(rel), rel)
        j = self.fark(1)                                                     # yalnız korunan dosya
        self.assertEqual([x["hedef"] for alan in ("farkli", "eksik", "bilinmeyen", "pi_degismis", "engel", "kip", "bag") for x in j[alan]], [])
        self.assertEqual([x["hedef"] for x in j["korunan"]], [self.korunan])

        # İmzalı düzen: etiketler, imzacılar ve zorunlu güven dosyası, yeni başlangıçlı açık depo
        self.yeni_uzak("maestro")
        self.birlestir("maestro", self.yeni, "yeni başlangıç")
        self.etiketle("maestro", "pi-20261224-1")
        self.etiketle(self.ozel_ad, "pi-20261224-1")
        self.imzacilar()
        self.guven("zorunlu")
        once, once_durum = self.pi_dosyalari(), self.durum()
        c = self.tamam("fark", kod=2)
        self.assertIn("maestro-guncelle depo-gecis maestro", c)
        for ad in (self.ozel_ad, "maestro"):
            self.assertIn("Tamam: ~/depolar/%s" % ad, self.tamam("depo-gecis", ad))
            self.assertEqual((self.kurulanlar(), self.d.restartlar()), ([], []))
        d = self.durum()
        self.assertEqual((self.pi_dosyalari(), d["taban"], d["korunan"], d["kurulu_commit"]),
                         (once, once_durum["taban"], once_durum["korunan"], once_durum["kurulu_commit"]))
        j = self.fark(1)
        self.assertEqual([x["hedef"] for alan in ("farkli", "eksik", "bilinmeyen", "pi_degismis", "engel", "kip", "bag") for x in j[alan]], [])
        self.assertEqual({ad: x["etiket"] for ad, x in j["imza"].items()}, {"maestro": "pi-20261224-1", self.ozel_ad: "pi-20261224-1"})

        # Zararsız deneme değişikliği: imzasızken kurulmaz, etiketlenince kurulur
        self.birlestir("maestro", self.degistir(self.yeni, "sunucu/pi/panel/panel.py", b"# deneme\n"), "deneme")
        self.assertEqual(self.fark(1)["imza"]["maestro"]["bekleyen"], 1)
        self.assertIn("Kurulacak dosya yok", self.tamam("uygula"))
        self.etiketle("maestro", "pi-20261224-2")
        c = self.tamam("uygula")
        simdi = self.pi_dosyalari()
        self.assertEqual(([y for y in simdi if simdi[y] != once.get(y)], self.d.restartlar()), ([PANEL], ["maestro-panel"]), c)
        self.tamam("geri-al")
        self.assertEqual(self.pi_dosyalari()[PANEL], once[PANEL])

        # Geçişin geri dönüşü: eski kopya ve eski güven dosyası
        self.assertIn("eski kopyasına döndü", self.tamam("depo-gecis", "maestro", "--geri"))
        self.assertEqual(self.pi_dosyalari(), once)

    def test_geri_donus_eski_kod_yeni_harita_ve_durumla_calisir(self):
        self.yukselt()
        self.fark(1)                                                         # yeni kod durum dosyasına yeni alanlar yazdı
        self.assertIn("imza", self.durum())
        self.tamam("geri-al")
        with open(self.d.fs(KENDI), "rb") as f:
            self.assertEqual(f.read(), ESKI["sunucu/pi/lib/guncelle.py"][1])
        j = self.fark(1)                                                     # eski kod: harita daralmış, güncelleyici yine "farklı"
        self.assertIn(KENDI, [x["hedef"] for x in j["farkli"]])
        self.birlestir("maestro", ESKI, "geri alındı")                       # PR geri alınınca bugünkü hâl
        self.assertEqual(self.fark(1)["farkli"], [])
        self.assertIn("Kurulacak dosya yok", self.tamam("uygula"))

    def test_guven_dosyasi_konmadan_kurulursa(self):
        """Yanlış sıra: yeni kod güven dosyasından önce. Hiçbir şey bozulmaz; iki çıkış yolu da çalışır."""
        self.yukselt(guven=False)
        once, durum = self.pi_dosyalari(), self.durum()
        for komut in (["fark"], ["uygula"], ["uygula", "--zorla", "--hepsi"], ["kur", PANEL]):
            n = len(self.ag)
            c = self.tamam(*komut, kod=2)
            self.assertIn("güven dosyası yok (/etc/maestro/guncelle-guven.json)", c)
            self.assertIn("maestro-guncelle geri-al", c)
            self.assertEqual((len(self.ag), self.pi_dosyalari()), (n, once))
        self.assertEqual(self.durum()["taban"], durum["taban"])
        self.tamam("geri-al")                                                # 1. yol: önceki sürüm
        self.assertIn(KENDI, [x["hedef"] for x in self.fark(1)["farkli"]])
        self.tamam("uygula", "--yalniz", "*guncelle*")
        self.tamam("fark", kod=2)
        self.guven("kapali")                                                 # 2. yol: güven dosyası
        self.assertEqual([x for x in self.fark(1)["oksuz"] if x in self.ozel_hedefler], [])
        self.tamam("uygula")


class SifirdanKurulum(SahtePi):
    """Yalnız açık depo, imza zorunlu, boş bir Pi: topluluktan birinin ilk kurulumu ve sonraki bozulmalar."""

    def setUp(self):
        super().setUp()
        self.yeni = calisma_agaci()
        self.birlestir("maestro", self.yeni, "ilk")
        self.etiketle("maestro", "v1.0.0")
        self.imzacilar()                                                     # güven dosyası yok: yalnız açık depo, imza zorunlu

    def kur(self):
        return self.tamam("uygula", "--hepsi", modul=g)

    def fazladan(self, j):
        """Karşılıksız girdiler; ayar katmanı kendi dalıyla gelene dek onun iki girdisi beklenir."""
        self.assertEqual([x["kaynak"] for x in j["fazladan"]], [x for x in tg.GercekHarita.AYAR if x not in self.yeni])

    def test_yalniz_acik_depo(self):
        c = self.kur()
        self.assertIn("maestro: v1.0.0 (imzalı)", c)
        self.assertNotIn(self.ozel_ad, c)
        self.assertEqual({x[0] for x in self.ag}, {"git"})                   # kimlik istemez
        self.assertEqual(os.listdir(self.d.fs(EV + "/depolar")), ["maestro"])
        self.fazladan(self.fark(0))
        self.assertIn("güven: maestro imza zorunlu", self.tamam("durum"))
        self.assertEqual(json.loads(oku(self.d.fs(EV + "/.local/state/maestro/kurulu-surum.json")))["surum"], "1.0.0")

    def test_kurulum_betigi_akisi(self):
        """Özel deposu ve systemd'si olmayan kurulum: güncelleyici kullanıcının kendi klonundan çalışır, ana dal etiketten ileridedir.
        İlk koşu etiketli sürümü kurar, ikincisi bir şey yapmaz; betik ve bağımlılık listesi klonda durur, Pi'ye kurulmaz."""
        ek = {"sunucu/pi/kur.sh": ("100644", b"#!/bin/sh\n"), "sunucu/pi/requirements.txt": ("100644", b"aiohttp\n")}
        self.yeni = dict(self.yeni, **ek)
        self.birlestir("maestro", self.yeni, "kur.sh")
        self.etiketle("maestro", "v1.0.1")
        self.birlestir("maestro", self.degistir(self.yeni, "sunucu/pi/panel/panel.py", b"# etiketsiz\n"), "etiketsiz")
        for beklenen in ("dosya kuruldu", "Kurulacak dosya yok"):
            kod, c = self.calis("uygula", "--hepsi", modul=g, systemctl=("true",))
            self.assertEqual(kod, 0, (c, self.hata))
            self.assertIn(beklenen, c)
            self.assertIn("maestro: v1.0.1 (imzalı)", c)
        self.assertNotIn("# etiketsiz", oku(self.d.fs(PANEL)))
        self.assertEqual([y for y in self.pi_dosyalari() if y.endswith(("/kur.sh", "/requirements.txt"))], [])
        for rel in ek:
            self.assertTrue(os.path.isfile(self.d.fs(EV + "/depolar/maestro/" + rel)), rel)
        j = self.fark(0)
        self.assertEqual((list(j["imza"]), j["oksuz"], j["ustte"]), (["maestro"], [], []))
        self.fazladan(j)
        self.tamam("durum")

    def test_catal_imzasiz_ve_ozel_deposuz(self):
        """Yalnız açık depo, imza kapalı (çatal): ilk uygula önceden fark istemez; sonra değişen uç için önce fark."""
        os.remove(self.d.fs(g.IMZACILAR))
        self.guven("kapali", ["maestro"], kimlikli=False)
        self.kur()
        self.assertEqual(self.fark(0)["imza"], {"maestro": {"kip": "kapali"}})
        self.birlestir("maestro", self.degistir(self.yeni, "sunucu/pi/panel/panel.py", b"# catal\n"), "yeni")
        self.assertIn("maestro-guncelle fark", self.tamam("uygula", kod=2))
        self.fark(1)
        self.tamam("uygula")
        self.assertIn("# catal", oku(self.d.fs(PANEL)))
        self.assertEqual({x[0] for x in self.ag}, {"git"})

    def test_klondan_ayri_surecle_calisir(self):
        """Kurulum betiğinin çağrı biçimi: python3 -I <klon>/sunucu/pi/lib/guncelle.py (yanındaki kararlilik.py'yi kendi bulur). durum
        hiçbir şey yazmaz; güven dosyaları konmamış makinede çıkışı 2'dir ama yine sonuna kadar yazar, iz bırakmaz."""
        ev = os.path.join(self.gecici, "bos-ev")
        os.makedirs(ev)
        cevre = dict(self.genv, HOME=ev, MAESTRO_GUNCELLE_GIT="git", MAESTRO_GUNCELLE_SUDO="sudo", MAESTRO_GUNCELLE_SYSTEMCTL="true",
                     PYTHONIOENCODING="utf-8")
        for argv in (["--help"], ["durum"]):
            p = subprocess.run([sys.executable, "-I", "-B", os.path.join(os.path.dirname(os.path.abspath(g.__file__)), "guncelle.py")] + argv,
                               env=cevre, capture_output=True, text=True, encoding="utf-8", timeout=60, cwd=self.gecici)
            guvensiz = argv == ["durum"] and not os.path.exists(g.IMZACILAR) and not os.path.exists(g.GUVEN_DOSYASI)
            self.assertEqual((p.returncode, p.stderr), (2 if guvensiz else 0, ""), (argv, p.stdout))
            if guvensiz:
                self.assertIn("güven dosyası yok (%s)" % g.GUVEN_DOSYASI, p.stdout)
        self.assertIn("durum dosyası yok (ilk çalıştırma)", p.stdout)
        self.assertIn("kurulu commit: yok", p.stdout)
        self.assertEqual(os.listdir(ev), [])

    def test_kurulan_betikler_ve_moduller(self):
        """Kurulan ağaçta sözdizimi: python derlenir, kabuk betikleri sh/bash -n, node betikleri --check; JSON okunur. Kurulan güncelleyici
        ve etiket komutu kurulu yerlerinden yüklenip yardım verir."""
        self.kur()
        node, sorun = shutil.which("node"), []
        for yol, (veri, kip) in self.pi_dosyalari().items():
            (ilk, ikinci), p = (veri.split(b"\n", 2) + [b""])[:2], self.d.fs(yol)
            # "''''exec …python" ikinci satırı: kabuk kullanıcının venv yorumlayıcısını bulur, gövde Python'dur
            if yol.endswith(".py") or (ilk.startswith(b"#!") and (b"python" in ilk or ikinci.startswith(b"''''exec "))):
                try:
                    compile(veri, yol, "exec")
                except SyntaxError as e:
                    sorun.append("%s: %s" % (yol, e))
            elif yol.endswith(".json"):
                try:
                    json.loads(veri)
                except ValueError as e:
                    sorun.append("%s: %s" % (yol, e))
            elif ilk.startswith(b"#!") and (b"sh" in ilk.split(b"/")[-1]):
                kabuk = "bash" if b"bash" in ilk else "sh"
                r = subprocess.run([kabuk, "-n", p], capture_output=True, text=True, timeout=60)
                if r.returncode:
                    sorun.append("%s: %s" % (yol, r.stderr[-200:]))
            if ilk.startswith((b"#!/usr/bin/env python", b"#!/bin/sh", b"#!/bin/bash", b"#!/usr/bin/env node", b"#!/usr/bin/env bash")) and \
                    yol.startswith((BIN + "/", "/usr/local/sbin/")) and not kip & 0o111:
                sorun.append("%s çalıştırılamaz (kip %o)" % (yol, kip))
        mjs = [self.d.fs(y) for y in self.pi_dosyalari() if y.endswith(".mjs")] if node else []
        for p in mjs:
            r = subprocess.run([node, "--check", p], capture_output=True, text=True, timeout=60)
            if r.returncode:
                sorun.append("%s: %s" % (p, r.stderr[-200:]))
        self.assertEqual(sorun, [])
        for ad in ("maestro-guncelle", "maestro-etiket"):
            kod = "import runpy, sys; sys.path.insert(0, %r); sys.argv = [%r, '--help']; runpy.run_path(%r, run_name='__main__')"
            r = subprocess.run([sys.executable, "-B", "-c", kod % (self.d.fs(LIB), ad, self.d.fs(BIN + "/" + ad))], capture_output=True, text=True,
                               encoding="utf-8", timeout=60, cwd=self.gecici, env=dict(self.genv, PYTHONIOENCODING="utf-8"))
            self.assertEqual((r.returncode, r.stderr), (0, ""), ad)

    def yeni_surum(self, etiket="v1.0.1"):
        a = self.degistir(self.yeni, "sunucu/pi/lib/kararlilik.py", b"# sahte yeni surum\n")
        self.yeni = self.degistir(a, "sunucu/pi/panel/panel.py", b"# sahte yeni surum\n")
        self.birlestir("maestro", self.yeni, "yeni")
        self.etiketle("maestro", etiket)

    def test_kurulum_ortasinda_sigterm(self):
        self.kur()
        once = self.pi_dosyalari()
        self.yeni_surum()
        bir = []

        def kanca(dst):
            if dst.replace(g.GECICI_EK, "").endswith("kararlilik.py") and not bir:
                bir.append(1)
                signal.raise_signal(signal.SIGTERM)
        self.d.install_kanca = kanca
        kod, c = self.calis("uygula")
        self.assertEqual((kod, bir), (128 + signal.SIGTERM, [1]), c)
        self.assertEqual(self.pi_dosyalari(), once)
        self.d.install_kanca = None
        self.tamam("uygula")                                                 # sonraki çalıştırma tamamlar
        self.tamam("fark")

    def test_sagliksiz_panel_geri_alinir(self):
        self.kur()
        once = self.pi_dosyalari()
        self.yeni_surum()
        self.d.cokme = lambda ad: ad == "maestro-panel" and "# sahte yeni surum" in oku(self.d.fs(PANEL))
        kod, c = self.calis("uygula")
        self.assertEqual((kod, self.pi_dosyalari()), (4, once), c)
        self.assertEqual(self.d.birimler[("kullanici", "maestro-panel")], "active")

    def test_disk_dolu(self):
        self.kur()
        once, bas = self.pi_dosyalari(), self.d.bos
        self.yeni_surum()
        self.d.bos = 1000
        self.tamam("uygula", kod=2)
        self.assertEqual(self.pi_dosyalari(), once)
        self.d.bos = bas
        self.tamam("uygula")

    def test_imzacilar_dosyasi_kaybolursa(self):
        self.kur()
        once = self.pi_dosyalari()
        self.yeni_surum()
        os.remove(self.d.fs(g.IMZACILAR))
        n = len(self.ag)
        for komut in ("fark", "uygula"):
            c = self.tamam(komut, kod=2)
            self.assertIn(g.IMZACILAR, c)
        self.assertEqual((len(self.ag), self.pi_dosyalari()), (n, once))
        self.imzacilar()
        self.tamam("uygula")

    def test_eksik_ayarda_kurulmaz(self):
        self.kur()
        once = self.pi_dosyalari()
        self.yeni = dict(self.yeni, **{g.AYAR_KAYNAK: ("100644", b"import sys\nsys.exit(5)\n")})
        self.yeni_surum()
        self.ayar_sonuc = (5, "eksik: MAESTRO_X\n", "")
        self.assertIn("eksik: MAESTRO_X", self.tamam("uygula", kod=2))
        self.assertEqual(self.pi_dosyalari(), once)
        self.ayar_sonuc = (0, "", "")
        self.tamam("uygula")
        self.tamam("fark")


if __name__ == "__main__":
    unittest.main()
