"""guncelle.sh ve kur.sh: sahte kök dizinde uçtan uca (bwrap; systemctl, nmcli, apt ve kullanıcı araçları sahte).

Gerçek olanlar: iki betik, sensei.ayar, sensei.denetim istemcisi, tar ve flock. Sahte ekran servisi, birimdeki
WorkingDirectory'den sürümü okuyup denetim soketinde yanıt verir. bwrap yoksa (ya da kullanıcı ad alanı kapalıysa) atlanır.
"""
import json
import os
import shutil
import signal
import stat
import subprocess
import sys
import tarfile
import tempfile
import time
import unittest

YENI = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ADRES = "https://maestro.example.com/pwa/ajan/saglik"
ESKI_SURUM = "0.7.2"

SAHTE = {
    "systemctl": r'''#!/bin/bash
D=/sahte
echo "systemctl $*" >> $D/cagri
oldur() { [ ! -f "$D/$1.pid" ] || { kill "$(cat "$D/$1.pid")" 2>/dev/null; rm -f "$D/$1.pid"; }; }
baslat() {
  oldur "$1"; rm -f "$D/$1.acik"
  local kok surum
  kok="$(sed -n 's/^WorkingDirectory=//p' "/etc/systemd/system/$1.service")"
  surum="$(sed -n 's/^SURUM = "\(.*\)"/\1/p' "$kok/sensei/__init__.py" | head -n 1)"
  if [ -f "$D/bozuk-$1" ] && [ "$(cat "$D/bozuk-$1")" = "$surum" ]; then return 0; fi
  if [ "$1" = sensei-ekran ]; then
    rm -f /run/sensei/denetim.sock
    setsid python3 $D/ekran.py "$kok" "$surum" </dev/null >/dev/null 2>&1 9>&- &
    echo $! > "$D/$1.pid"
    for _ in $(seq 100); do [ -S /run/sensei/denetim.sock ] && break; /usr/bin/sleep 0.05; done
  fi
  touch "$D/$1.acik"
}
islem="$1"; shift
sessiz=0; adlar=()
for a in "$@"; do case "$a" in --quiet) sessiz=1 ;; -*) ;; *) adlar+=("${a%.service}") ;; esac; done
case "$islem" in
  stop) for a in "${adlar[@]}"; do oldur "$a"; rm -f "$D/$a.acik"; done ;;
  start|restart) for a in "${adlar[@]}"; do baslat "$a"; done ;;
  is-active)
    if [ -f "$D/${adlar[0]}.acik" ]; then [ $sessiz = 1 ] || echo active
    else [ $sessiz = 1 ] || echo inactive; exit 3; fi ;;
esac
exit 0
''',
    "nmcli": '#!/bin/bash\necho "nmcli $*" >> /sahte/cagri\ncase "$*" in *GENERAL.CONNECTION*) echo Ornek-Ev ;; esac\nexit 0\n',
    "usermod": '#!/bin/bash\n[ ! -f /sahte/usermod-hata ] || { echo "sahte hata" >&2; exit 6; }\n',
    "dpkg": "#!/bin/bash\nexit 0\n",
    "apt-get": "#!/bin/bash\nexit 9\n",
    "iw": "#!/bin/bash\nexit 0\n",
    "runuser": '#!/bin/bash\n[ "$1" = -u ] && shift 2\n[ "$1" = -- ] && shift\nexec "$@"\n',
    "sleep": "#!/bin/bash\nexec /usr/bin/sleep 0.05\n",
}

EKRAN = r'''
import json, os, socket, sys
kok, surum = sys.argv[1:]
s = socket.socket(socket.AF_UNIX); s.bind("/run/sensei/denetim.sock"); s.listen(5)
while True:
    b, _ = s.accept()
    b.recv(1024)
    with open(kok + "/ayar.json", encoding="utf-8") as f:
        a = json.load(f)
    adres = a.get("maestro_saglik_url") or ("eski" if surum == "%s" else "")    # eskide koddaki varsayılan
    d = {"surum": surum, "dokunmatik_kalibre": bool(a.get("dokunmatik")),
         "veri": {"maestro_bagli": bool(adres) and not os.path.exists("/sahte/merkez-yok")}}
    b.sendall((json.dumps(d) + "\n").encode())
    b.close()
''' % ESKI_SURUM


def _yaz(yol, metin, kip=0o644):
    os.makedirs(os.path.dirname(yol), exist_ok=True)
    with open(yol, "w", encoding="utf-8", newline="\n") as f:
        f.write(metin)
    os.chmod(yol, kip)


def _oku(yol):
    with open(yol, encoding="utf-8") as f:
        return f.read()


def _bwrap_var():
    if not sys.platform.startswith("linux") or not shutil.which("bwrap"):
        return False
    try:
        return subprocess.run(["bwrap", "--unshare-user", "--uid", "0", "--gid", "0", "--unshare-net", "--ro-bind", "/", "/",
                               "--proc", "/proc", "--dev", "/dev", "true"],
                              stdin=subprocess.DEVNULL, capture_output=True, timeout=20).returncode == 0
    except subprocess.SubprocessError:
        return False


@unittest.skipUnless(_bwrap_var(), "bwrap yok ya da kullanıcı ad alanı kapalı")
class Guncelle(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="sensei-guncelle-")
        self.addCleanup(self._temizle)
        for alt in ("etc/polkit-1/rules.d", "etc/systemd/system", "etc/sensei", "var/backups", "run/lock", "run/sensei",
                    "local/bin", "local/lib/sensei", "home", "sahte/bin", "tmp"):
            os.makedirs(self.y(alt))
        self.kok = self.y("home/sensei")
        _yaz(self.y("etc/passwd"), "root:x:0:0:root:/root:/bin/bash\n")
        _yaz(self.y("etc/group"), "root:x:0:\n")
        for ad, metin in SAHTE.items():
            _yaz(self.y("sahte/bin", ad), metin, 0o755)
        _yaz(self.y("sahte/ekran.py"), EKRAN)
        # kurulu eski sürüm
        _yaz(self.kok + "/sensei/__init__.py", f'SURUM = "{ESKI_SURUM}"\n')
        shutil.copy(os.path.join(YENI, "sensei", "denetim.py"), self.kok + "/sensei/denetim.py")
        _yaz(self.kok + "/sensei/yalniz_eskide.py", "x = 1\n")
        _yaz(self.kok + "/dogrulama/eski.txt", "eski\n")
        _yaz(self.kok + "/kur.sh", "# eski\n")
        self.ayar = {"dokunmatik": {"a": [1, 0, 0]}, "parlaklik": 70}
        _yaz(self.kok + "/ayar.json", json.dumps(self.ayar))
        _yaz(self.kok + "/replikler-ek.json", '{"replikler": []}\n')
        for b in ("sensei-ekran", "sensei-ses"):
            _yaz(self.y(f"etc/systemd/system/{b}.service"), "# eski birim\nWorkingDirectory=/home/sensei\n")
        _yaz(self.y("etc/systemd/system/sensei-ariza@.service"), "# eski birim\n")
        _yaz(self.y("etc/polkit-1/rules.d/50-sensei.rules"), "// eski kural\n")
        # yeni kaynak: bu deponun kendisi
        self.kaynak = self.y("home/ornek")
        shutil.copytree(YENI, self.kaynak, ignore=shutil.ignore_patterns("__pycache__", "ayar.json", "dogrulama", "imaj"))
        self.yeni_surum = self.surum(self.kaynak)
        self.assertNotEqual(self.yeni_surum, ESKI_SURUM)
        self.assertEqual(self.calistir("systemctl", "restart", "sensei-ekran", "sensei-ses")[0], 0)
        os.unlink(self.y("sahte/cagri"))

    def y(self, *parca):
        return os.path.join(self.d, *parca)

    def _temizle(self):
        pid = self.y("sahte/sensei-ekran.pid")
        if os.path.exists(pid):
            try:
                os.kill(int(_oku(pid)), signal.SIGTERM)
            except (OSError, ValueError):
                pass
        shutil.rmtree(self.d, ignore_errors=True)

    def calistir(self, *komut, **ortam):
        """(çıkış kodu, çıktı). Girdi /dev/null, ağ kapalı, çıktı dosyaya: arkada kalan süreç sınamayı bekletemez."""
        env = {"PATH": "/sahte/bin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C.UTF-8", "HOME": "/root",
               "SENSEI_DOGRULAMA_SN": "1", **ortam}
        bag = ["--ro-bind", "/usr", "/usr"]
        for ad in ("bin", "sbin", "lib", "lib64"):
            if os.path.islink("/" + ad):
                bag += ["--symlink", os.readlink("/" + ad), "/" + ad]
            elif os.path.isdir("/" + ad):
                bag += ["--ro-bind", "/" + ad, "/" + ad]
        for ic, dis in (("/etc", "etc"), ("/var", "var"), ("/run", "run"), ("/usr/local", "local"), ("/home", "home"),
                        ("/sahte", "sahte"), ("/tmp", "tmp")):
            bag += ["--bind", self.y(dis), ic]
        with tempfile.TemporaryFile("w+", encoding="utf-8") as f:
            p = subprocess.run(["bwrap", "--unshare-user", "--uid", "0", "--gid", "0", "--unshare-net", *bag,
                                "--proc", "/proc", "--dev", "/dev", "--chdir", "/", *komut],
                               env=env, stdin=subprocess.DEVNULL, stdout=f, stderr=subprocess.STDOUT, timeout=60)
            f.seek(0)
            return p.returncode, f.read()

    def guncelle(self, *arg, betik="/home/ornek/guncelle.sh", **ortam):
        kod, self.cikti = self.calistir("bash", betik, *arg, **ortam)
        return kod

    def surum(self, kok=None):
        return next((s.split('"')[1] for s in _oku((kok or self.kok) + "/sensei/__init__.py").splitlines()
                     if s.startswith("SURUM")), None)

    def calisan(self):
        kod, cikti = self.calistir("env", "PYTHONPATH=/home/sensei", "python3", "-P", "-m", "sensei.denetim", "durum")
        return json.loads(cikti)["surum"] if kod == 0 else None

    def ses_calisiyor(self):
        return self.calistir("systemctl", "is-active", "--quiet", "sensei-ses")[0] == 0

    def yedekler(self):
        d = self.y("var/backups/sensei")
        return sorted(os.listdir(d)) if os.path.isdir(d) else []

    def cagri(self):
        yol = self.y("sahte/cagri")
        return _oku(yol) if os.path.exists(yol) else ""

    def ayar_oku(self):
        return json.loads(_oku(self.kok + "/ayar.json"))

    def eskisi_duruyor(self):
        self.assertEqual(self.surum(), ESKI_SURUM, self.cikti)
        self.assertEqual(self.calisan(), ESKI_SURUM, self.cikti)
        self.assertTrue(self.ses_calisiyor())
        self.assertTrue(os.path.exists(self.kok + "/sensei/yalniz_eskide.py"))
        self.assertFalse(os.path.exists(self.kok + "/sensei/ayar.py"))
        self.assertEqual(_oku(self.kok + "/dogrulama/eski.txt"), "eski\n")
        self.assertEqual(_oku(self.kok + "/kur.sh"), "# eski\n")
        self.assertIn("# eski birim", _oku(self.y("etc/systemd/system/sensei-ekran.service")))
        self.assertIn("// eski kural", _oku(self.y("etc/polkit-1/rules.d/50-sensei.rules")))
        self.assertFalse(os.path.exists(self.kok + "/.guncelle"))

    # ---- başarılı yol

    def test_basarili(self):
        self.assertEqual(self.guncelle("/home/sensei", SENSEI_MAESTRO_URL=ADRES, SENSEI_HITAP="Ayşe Hanım"), 0, self.cikti)
        self.assertEqual((self.surum(), self.calisan()), (self.yeni_surum, self.yeni_surum))
        self.assertTrue(self.ses_calisiyor())
        # cihaza özgü dosyalar duruyor, yeni anahtarlar eklendi
        self.assertEqual(self.ayar_oku(), dict(self.ayar, maestro_saglik_url=ADRES, hitap="Ayşe Hanım"))
        self.assertEqual(_oku(self.kok + "/replikler-ek.json"), '{"replikler": []}\n')
        for artik in ("sensei/yalniz_eskide.py", "dogrulama", ".guncelle"):
            self.assertFalse(os.path.exists(os.path.join(self.kok, artik)), artik)
        # birimler dolduruldu, sertleştirme ve arıza kullanıcısı geldi
        ekran, ses, ariza = (_oku(self.y("etc/systemd/system", b)) for b in
                             ("sensei-ekran.service", "sensei-ses.service", "sensei-ariza@.service"))
        self.assertNotRegex(ekran + ses + ariza, r"(?m)^[^#\n]*@K")
        for metin in (ekran, ses):
            for s in ("NoNewPrivileges=yes", "PrivateTmp=yes", "ProtectKernelModules=yes", "RestrictSUIDSGID=yes"):
                self.assertIn("\n" + s + "\n", metin)
        self.assertRegex(ariza, r"(?m)^User=root$")                 # sahte kökte servis kullanıcısı root
        self.assertIn("\nSupplementaryGroups=systemd-journal\n", ariza)
        self.assertNotIn("ipv4.dns", self.cagri())                  # DNS istenmedi: profile yazılmadı
        # yedek: yalnız root okur, eskisinin tamamı içinde, günlük yanında
        [zaman] = self.yedekler()
        yedek = self.y("var/backups/sensei", zaman)
        self.assertEqual(stat.S_IMODE(os.stat(yedek).st_mode), 0o700)
        with tarfile.open(yedek + "/kok.tar.gz") as t:
            adlar = t.getnames()
        self.assertIn("./sensei/yalniz_eskide.py", adlar)
        self.assertIn("./dogrulama/eski.txt", adlar)
        self.assertIn("yedek:", _oku(yedek + "/gunluk.txt"))

    def test_dns_istenirse_yazilir(self):
        self.assertEqual(self.guncelle("/home/sensei", SENSEI_MAESTRO_URL=ADRES, SENSEI_DNS="192.0.2.1 1.1.1.1"), 0, self.cikti)
        self.assertRegex(self.cagri(), r"nmcli .*ipv4\.dns 192\.0\.2\.1 1\.1\.1\.1")

    def test_yeniden_kosma_ve_yedek_sayisi(self):
        self.assertEqual(self.guncelle("/home/sensei", SENSEI_MAESTRO_URL=ADRES), 0, self.cikti)
        for _ in range(3):
            time.sleep(1.1)                                         # yedek adı saniyeye kadar
            self.assertEqual(self.guncelle("/home/sensei"), 0, self.cikti)      # adres artık ayar.json'da
        self.assertEqual(len(self.yedekler()), 3)
        self.assertEqual(self.calisan(), self.yeni_surum)
        self.assertEqual(self.ayar_oku(), dict(self.ayar, maestro_saglik_url=ADRES))

    def test_ses_kapali_secenegi_calisan_sesi_geri_acar(self):
        self.assertEqual(self.guncelle("/home/sensei", SENSEI_MAESTRO_URL=ADRES, SENSEI_SES_KAPALI="1"), 0, self.cikti)
        self.assertTrue(self.ses_calisiyor())

    # ---- başlamadan durma: hiçbir şey değişmez

    def _dokunulmadi(self):
        self.eskisi_duruyor()
        self.assertEqual(self.yedekler(), [])
        self.assertNotIn("systemctl stop", self.cagri())
        self.assertEqual(self.ayar_oku(), self.ayar)

    def test_merkez_adresi_yok(self):
        self.assertEqual(self.guncelle("/home/sensei"), 2, self.cikti)
        self.assertIn("Maestro adresi tanımlı değil", self.cikti)
        self._dokunulmadi()
        self.assertEqual(self.guncelle("--merkezsiz", "/home/sensei"), 0, self.cikti)
        self.assertEqual(self.calisan(), self.yeni_surum)

    def test_gecersiz_adres(self):
        self.assertEqual(self.guncelle("/home/sensei", SENSEI_MAESTRO_URL="maestro.example.com"), 2, self.cikti)
        self._dokunulmadi()

    def test_bozuk_kaynak(self):
        for ad, boz in (("python", lambda: _yaz(self.kaynak + "/sensei/ayarlar.py", "def x(:\n")),
                        ("kur.sh sözdizimi", lambda: _yaz(self.kaynak + "/kur.sh", "if [ 1 = 1 ; then\n")),
                        ("kur.sh yok", lambda: os.unlink(self.kaynak + "/kur.sh")),
                        ("sürüm yok", lambda: _yaz(self.kaynak + "/sensei/__init__.py", ""))):
            with self.subTest(ad):
                boz()
                self.assertEqual(self.guncelle("/home/sensei", SENSEI_MAESTRO_URL=ADRES), 2, self.cikti)
                self._dokunulmadi()

    def test_yanlis_dizin(self):
        for hedef in (["/home/ornek"], ["/home/yok"], ["/home"], [], ["/home/sensei", "/home"], ["--bilinmeyen", "/home/sensei"]):
            with self.subTest(hedef):
                self.assertEqual(self.guncelle(*hedef, SENSEI_MAESTRO_URL=ADRES), 2, self.cikti)
        self._dokunulmadi()

    # ---- yarıda hata: kendiliğinden geri alma

    def _geri_alindi(self):
        self.assertIn("geri alındı", self.cikti)
        self.eskisi_duruyor()
        self.assertEqual(len(self.yedekler()), 1)
        self.assertEqual(self.ayar_oku()["dokunmatik"], self.ayar["dokunmatik"])       # ayar.json geri alınmaz

    def test_yeni_ekran_baslamiyor(self):
        _yaz(self.y("sahte/bozuk-sensei-ekran"), self.yeni_surum)
        self.assertEqual(self.guncelle("/home/sensei", SENSEI_MAESTRO_URL=ADRES), 1, self.cikti)
        self.assertIn("sensei-ekran çalışmıyor", self.cikti)
        self._geri_alindi()

    def test_yeni_ses_baslamiyor(self):
        _yaz(self.y("sahte/bozuk-sensei-ses"), self.yeni_surum)
        self.assertEqual(self.guncelle("/home/sensei", SENSEI_MAESTRO_URL=ADRES), 1, self.cikti)
        self.assertIn("sensei-ses çalışmıyor", self.cikti)
        self._geri_alindi()

    def test_merkeze_baglanamiyor(self):
        _yaz(self.y("sahte/merkez-yok"), "")
        self.assertEqual(self.guncelle("/home/sensei", SENSEI_MAESTRO_URL=ADRES), 1, self.cikti)
        self.assertIn("merkezine bağlanılamadı", self.cikti)
        self._geri_alindi()

    def test_kur_yarida_kaliyor(self):
        _yaz(self.y("sahte/usermod-hata"), "")
        self.assertEqual(self.guncelle("/home/sensei", SENSEI_MAESTRO_URL=ADRES), 1, self.cikti)
        self._geri_alindi()

    # ---- elle geri alma

    def test_elle_geri_alma(self):
        self.assertEqual(self.guncelle("--geri-al"), 2, self.cikti)                    # yedek yokken
        self.assertEqual(self.guncelle("/home/sensei", SENSEI_MAESTRO_URL=ADRES), 0, self.cikti)
        self.assertEqual(self.guncelle("--geri-al", "20200101-000000"), 2, self.cikti)
        self.assertEqual(self.calisan(), self.yeni_surum)
        self.assertEqual(self.guncelle("--geri-al", betik="/home/sensei/guncelle.sh"), 0, self.cikti)
        self.eskisi_duruyor()
        self.assertEqual(self.ayar_oku()["maestro_saglik_url"], ADRES)

    def test_bozuk_yedek_bugunku_kodu_silmez(self):
        self.assertEqual(self.guncelle("/home/sensei", SENSEI_MAESTRO_URL=ADRES), 0, self.cikti)
        _yaz(self.y("var/backups/sensei", self.yedekler()[0], "kok.tar.gz"), "bozuk")
        self.assertEqual(self.guncelle("--geri-al"), 1, self.cikti)
        self.assertIn("yedek açılamadı", self.cikti)
        self.assertEqual(self.surum(), self.yeni_surum)

    # ---- PIN dizini

    def test_pin_sembolik_bagi_izlenmez(self):
        hedef, pin, kilit = self.y("etc/baska"), self.y("etc/sensei/ayarlar-pin"), self.y("etc/sensei/pin-kilit.json")
        _yaz(hedef, "x", 0o644)
        os.symlink("/etc/baska", pin)
        _yaz(kilit, "{}", 0o640)
        self.assertEqual(self.guncelle("/home/sensei", SENSEI_MAESTRO_URL=ADRES), 0, self.cikti)
        self.assertEqual(stat.S_IMODE(os.stat(hedef).st_mode), 0o644)
        self.assertEqual(stat.S_IMODE(os.stat(kilit).st_mode), 0o640)
        os.unlink(pin)
        _yaz(pin, "ozet", 0o644)
        time.sleep(1.1)
        self.assertEqual(self.guncelle("/home/sensei"), 0, self.cikti)
        self.assertEqual((stat.S_IMODE(os.stat(pin).st_mode), _oku(pin)), (0o600, "ozet"))


if __name__ == "__main__":
    unittest.main()
