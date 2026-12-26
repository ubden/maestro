# -*- coding: utf-8 -*-
"""maestro-bekci (bekci.py) ve ortak parçalar (kararlilik.py): sahte systemd/HTTP/TCP ile karar tablosu, sınırlı yeniden
başlatma (3 ardışık → 1; 10 dk'da 3 → dur), yavaş deneme, elle durdurulan birim, systemd'nin vazgeçmesi, Slack dinleyicisi,
panel uyarıları, bildirim (yerinde güncelleme, gece telefonu sabaha), kuru kip.

Çalıştırma:  python -m unittest test_bekci -v   (sunucu/pi/lib içinde)
"""
import json
import os
import shutil
import signal
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ayar  # noqa: E402
import bekci  # noqa: E402
import kararlilik as kr  # noqa: E402
import test_ayar as ta  # noqa: E402

GUNDUZ = time.mktime((2026, 12, 1, 14, 0, 0, 0, 0, -1))
GECE = time.mktime((2026, 12, 2, 2, 0, 0, 0, 0, -1))


class SahteSystemd:
    def __init__(self):
        self.birimler = {}
        self.komutlar = []

    def kur(self, ad, aktif="active", sonuc="success", yuklu="loaded"):
        self.birimler[ad] = {"LoadState": yuklu, "ActiveState": aktif, "SubState": "running" if aktif == "active" else "dead", "Result": sonuc}

    def __call__(self, argv, zaman_asimi=30, girdi=None):
        self.komutlar.append(list(argv))
        if argv[:3] == ["systemctl", "--user", "show"]:
            b = self.birimler.get(argv[3].replace(".service", ""), {"LoadState": "not-found", "ActiveState": "inactive", "Result": "success"})
            return 0, "\n".join("%s=%s" % kv for kv in b.items()), ""
        if argv[:3] == ["systemctl", "--user", "restart"]:
            return 0, "", ""
        return 0, "", ""

    def yeniden(self):
        return [a[3] for a in self.komutlar if a[:3] == ["systemctl", "--user", "restart"]]


class SahteBildirim:
    def __init__(self):
        self.slack, self.telefon, self.ts = [], [], 0

    def slack_gonder(self, yontem, yuk):
        self.slack.append((yontem, yuk))
        if yontem == "chat.postMessage":
            self.ts += 1
            return {"ok": True, "kanal": "D1", "ts": "1.%d" % self.ts}
        return {"ok": True, "kanal": yuk.get("channel"), "ts": yuk.get("ts")}

    def tel(self, baslik, metin):
        self.telefon.append(baslik)
        return True


class BekciTemel(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="bekci-")
        self.addCleanup(shutil.rmtree, self.d, ignore_errors=True)
        self.yol = os.path.join(self.d, "bekci.json")
        self.sd = SahteSystemd()
        self.bl = SahteBildirim()
        self.panel = (200, {"ok": True, "uyari": [], "baglanti": {"slack_dinleyici": 1}}, None)
        self.http = {}
        self.tcp = set()
        self.an = GUNDUZ
        self.ayar = {"MAESTRO_BEKCI": "ac", "MAESTRO_BEKCI_YAVAS_DK": "30", "MAESTRO_SESSIZ_SAAT": "23-8"}

    def ortam(self):
        def http(url, zaman_asimi=5.0):
            if url == bekci.PANEL_SAGLIK:
                return self.panel
            return self.http.get(url, (0, None, "ConnectionRefusedError"))
        return bekci.Ortam(calistir=self.sd, http=http, tcp=lambda port, **k: port in self.tcp, simdi=self.an)

    def tur(self, hedefler, kuru=False, ileri=60):
        d = kr.json_oku(self.yol, {})
        bl = kr.Bildirici(kr.kaynak_etiketi("Bekçi"), d.setdefault("bildirim", {}), slack=self.bl.slack_gonder, telefon_gonder=self.bl.tel,
                          simdi=self.an, aralik=(23, 8))
        r = bekci.calistir(hedefler, ortam=self.ortam(), durum_yolu=self.yol, kuru=kuru, bildirici=bl, ayarlar=self.ayar, durum=d)
        self.an += ileri
        return r

    def durum(self, birim):
        return kr.json_oku(self.yol, {}).get("hedefler", {}).get(birim, {})


PANEL = [bekci.hedef_coz("maestro-panel:panel")]


class Karar(BekciTemel):
    def test_saglikli_hicbir_sey_yapilmaz(self):
        self.sd.kur("maestro-panel")
        r = self.tur(PANEL)
        self.assertEqual(r["hedefler"][0]["sonuc"], "saglikli")
        self.assertEqual(self.sd.yeniden(), [])
        self.assertEqual(self.bl.slack, [])

    def test_uc_ardisik_basarisizlikta_bir_kez_yeniden_baslatir(self):
        self.sd.kur("maestro-panel")
        self.panel = (0, None, "timeout")
        for i in range(2):
            self.assertIsNone(self.tur(PANEL)["hedefler"][0]["is"])
        self.assertEqual(self.sd.yeniden(), [])
        r = self.tur(PANEL)
        self.assertEqual(r["hedefler"][0]["is"], "yeniden")
        self.assertEqual(self.sd.yeniden(), ["maestro-panel.service"])
        self.assertEqual(len(self.bl.slack), 1)
        self.assertIn("yeniden başlattım", self.bl.slack[0][1]["text"])
        self.assertEqual(self.bl.telefon, [], "yeniden başlatma yalnız Slack'e yazılır")
        self.assertEqual(self.durum("maestro-panel")["ardisik"], 0, "sayaç sıfırlanır: bir sonraki için yine 3 tur")
        # düzelir: aynı mesaj yerinde güncellenir, üstü çizili
        self.panel = (200, {"ok": True, "uyari": []}, None)
        r = self.tur(PANEL)
        self.assertEqual(r["hedefler"][0]["is"], "duzeldi")
        self.assertEqual(self.bl.slack[-1][0], "chat.update")
        self.assertEqual(self.bl.slack[-1][1]["ts"], "1.1")
        self.assertIn("~", self.bl.slack[-1][1]["attachments"][0]["blocks"][0]["text"]["text"])

    def test_on_dakikada_uc_yeniden_baslatmadan_sonra_durur_ve_telefon(self):
        self.sd.kur("maestro-panel")
        self.panel = (503, {"ok": False, "neden": ["gorev_durdu:calistir"]}, None)
        islem = [self.tur(PANEL)["hedefler"][0]["is"] for _ in range(12)]
        self.assertEqual(islem.count("yeniden"), 3)
        self.assertEqual(islem.count("dur"), 1)
        self.assertEqual(len(self.sd.yeniden()), 3, "10 dk'da en çok 3")
        self.assertTrue(self.durum("maestro-panel")["durdu"])
        self.assertEqual(len(self.bl.telefon), 1, "durunca telefon (gündüz)")
        self.assertIn("durdum", self.bl.slack[-1][1]["text"])
        self.assertIn("gorev_durdu:calistir", json.dumps(self.bl.slack[-1][1], ensure_ascii=False))
        # durduktan sonra hızlı yeniden başlatma yok; 30 dk sonra tek yavaş deneme
        self.tur(PANEL)
        self.assertEqual(len(self.sd.yeniden()), 3)
        self.an += 1800
        r = self.tur(PANEL)
        self.assertEqual(r["hedefler"][0]["is"], "yavas")
        self.assertEqual(len(self.sd.yeniden()), 4)
        self.assertIn(["systemctl", "--user", "reset-failed", "maestro-panel.service"], self.sd.komutlar)
        self.panel = (200, {"ok": True, "uyari": []}, None)
        self.assertEqual(self.tur(PANEL)["hedefler"][0]["is"], "duzeldi")
        self.assertEqual(len(self.bl.telefon), 2, "telefona giden alarmın düzeldisi de telefona")
        self.assertFalse(self.durum("maestro-panel").get("durdu"))

    def test_pencere_dolunca_yeniden_baslatabilir(self):
        self.sd.kur("maestro-panel")
        self.panel = (0, None, "timeout")
        for _ in range(9):
            self.tur(PANEL, ileri=200)          # 3 turda bir yeniden başlatma, 10 dk'lık pencere kayar
        self.assertEqual(len(self.sd.yeniden()), 3)
        self.assertFalse(self.durum("maestro-panel").get("durdu"), "yeniden başlatmalar 10 dk'ya sığmadı: durmaz")

    def test_elle_durdurulana_dokunmaz_yuklu_olmayan_atlanir(self):
        self.sd.kur("maestro-panel", aktif="inactive", sonuc="success")
        for _ in range(5):
            self.assertEqual(self.tur(PANEL)["hedefler"][0]["sonuc"], "kapali_elle")
        r = self.tur([bekci.hedef_coz("yok-birim:etkin")])
        self.assertEqual(r["hedefler"][0]["sonuc"], "yok")
        self.assertEqual(self.sd.yeniden(), [])
        self.assertEqual(self.bl.slack, [])

    def test_systemd_vazgectiyse_bekcinin_butcesiyle_dener(self):
        self.sd.kur("maestro-merkez", aktif="failed", sonuc="start-limit-hit")
        h = [bekci.hedef_coz("maestro-merkez:http:http://127.0.0.1:8085/saglik")]
        islem = [self.tur(h)["hedefler"][0] for _ in range(3)]
        self.assertEqual([x["sonuc"] for x in islem], ["systemd_vazgecti"] * 3)
        self.assertEqual([x["is"] for x in islem], [None, None, "yeniden"], "önyüklemede geç gelen ağ: birim ölü kalmaz")
        self.assertIn(["systemctl", "--user", "reset-failed", "maestro-merkez.service"], self.sd.komutlar)
        islem = [self.tur(h)["hedefler"][0]["is"] for _ in range(6)]
        self.assertEqual(islem.count("yeniden"), 2)
        self.assertEqual([self.tur(h)["hedefler"][0]["is"] for _ in range(3)][-1], "dur", "bütçe bitince durur")
        self.assertIn("durdum", json.dumps(self.bl.slack[-1][1], ensure_ascii=False))
        self.an += 1800
        self.assertEqual(self.tur(h)["hedefler"][0]["is"], "yavas")

    def test_cokmus_birim_once_reset_failed(self):
        self.sd.kur("maestro-uyan", aktif="failed", sonuc="exit-code")
        h = [bekci.hedef_coz("maestro-uyan:tcp:8083")]
        for _ in range(3):
            self.tur(h)
        self.assertEqual(self.sd.yeniden(), ["maestro-uyan.service"])
        self.assertIn(["systemctl", "--user", "reset-failed", "maestro-uyan.service"], self.sd.komutlar)

    def test_remote_control_yeniden_baslatilmaz_yalniz_bildirilir(self):
        self.sd.kur("maestro", aktif="failed", sonuc="exit-code")
        h = [bekci.hedef_coz("maestro:etkin")]
        islem = [self.tur(h)["hedefler"][0]["is"] for _ in range(5)]
        self.assertEqual(islem, [None, None, "bildir", None, None])
        self.assertEqual(self.sd.yeniden(), [])
        self.assertEqual(len(self.bl.telefon), 1)

    def test_gozlem_kipi_ve_kapali(self):
        self.sd.kur("maestro-panel")
        self.panel = (0, None, "timeout")
        self.ayar["MAESTRO_BEKCI"] = "gozlem"
        islem = [self.tur(PANEL)["hedefler"][0]["is"] for _ in range(4)]
        self.assertEqual(islem, [None, None, "bildir", None])
        self.assertEqual(self.sd.yeniden(), [])
        self.ayar["MAESTRO_BEKCI"] = "0"
        r = self.tur(PANEL)
        self.assertEqual((r["kip"], r["hedefler"]), ("kapali", []))

    def test_slack_dinleyicisi_panele_bagli_degilse_hasta_panel_yoksa_suclanmaz(self):
        self.sd.kur("maestro-slack")
        h = [bekci.hedef_coz("maestro-slack:slack")]
        self.panel = (200, {"ok": True, "baglanti": {"slack_dinleyici": 0}}, None)
        self.assertEqual(self.tur(h)["hedefler"][0]["sonuc"], "hasta")
        self.panel = (0, None, "timeout")
        self.assertEqual(self.tur(h)["hedefler"][0]["sonuc"], "saglikli")

    def test_panel_uyarisi_tek_bildirim_yeniden_baslatma_yok(self):
        self.sd.kur("maestro-panel")
        self.panel = (200, {"ok": True, "uyari": ["tur_takildi"]}, None)
        for _ in range(3):
            self.tur(PANEL)
        self.assertEqual(self.sd.yeniden(), [])
        self.assertEqual(len(self.bl.slack), 1)
        self.assertIn("takılmış", self.bl.slack[0][1]["text"])
        self.panel = (200, {"ok": True, "uyari": []}, None)
        self.tur(PANEL)
        self.assertEqual(self.bl.slack[-1][0], "chat.update")

    def test_kuru_kip_hicbir_sey_yapmaz_yazmaz(self):
        self.sd.kur("maestro-panel")
        self.panel = (0, None, "timeout")
        for _ in range(4):
            r = self.tur(PANEL, kuru=True)
        self.assertEqual(self.sd.yeniden(), [])
        self.assertFalse(os.path.exists(self.yol))
        self.assertEqual(self.bl.slack, [])
        self.assertIn("KURU", bekci.metin(r))


class GeceTelefonu(BekciTemel):
    def test_gece_telefon_sabaha_kalir_duzelirse_hic_gitmez(self):
        self.an = GECE
        self.sd.kur("maestro", aktif="failed", sonuc="exit-code")
        h = [bekci.hedef_coz("maestro:etkin")]
        for _ in range(3):
            self.tur(h)
        self.assertEqual(self.bl.telefon, [], "gece yalnız Slack")
        self.assertEqual(len(self.bl.slack), 1)
        self.an = time.mktime((2026, 12, 2, 8, 5, 0, 0, 0, -1))
        self.tur(h)
        self.assertEqual(len(self.bl.telefon), 1, "sabah, sorun sürüyorsa telefon")

    def test_gece_duzelirse_telefon_yok(self):
        self.an = GECE
        self.sd.kur("maestro", aktif="failed", sonuc="exit-code")
        h = [bekci.hedef_coz("maestro:etkin")]
        for _ in range(3):
            self.tur(h)
        self.sd.kur("maestro")
        self.tur(h)
        self.an = time.mktime((2026, 12, 2, 9, 0, 0, 0, 0, -1))
        self.tur(h)
        self.assertEqual(self.bl.telefon, [])


EV = "/home/kullanici"
SERVIS_CG = "0::/user.slice/user-1000.slice/user@1000.service/app.slice/maestro-tarayici.service\n"
PANEL_CG = "0::/user.slice/user-1000.slice/user@1000.service/app.slice/maestro-panel.service\n"
KAPSAM_CG = "0::/user.slice/user-1000.slice/user@1000.service/app.slice/app-org.chromium.Chromium-%d.scope\n"
INIT_CG = "0::/user.slice/user-1000.slice/user@1000.service/init.scope\n"
# Pi'de ölçülen GERÇEK biçim (Chromium 156, 2026-12-13): Chromium süreç başlığını yeniden yazar; /proc/<pid>/cmdline boşlukla
# birleşmiş TEK dizgidir (içinde tek NUL: sondaki); Debian sarmalayıcısı baştaki bayrakları ekler; --type= alt süreçlerde aynı
# dizginin içindedir. comm "chromium", exe /usr/lib/chromium/chromium. Ebeveyn (sh) NUL ile ayrılmış kalır.
DEBIAN = ("/usr/lib/chromium/chromium --show-component-extension-options --enable-gpu-rasterization --no-default-browser-check "
          "--disable-pings --media-router=0 --enable-remote-extensions --load-extension --use-angle=gles ")
GERCEK_SERVIS = (DEBIAN + "--headless=new --remote-debugging-address=127.0.0.1 --remote-debugging-port=9223 "
                 "--user-data-dir=/home/kullanici/.cache/maestro-tarayici --no-first-run --no-default-browser-check --disable-sync "
                 "--disable-background-networking --disable-component-update --disable-extensions --mute-audio --window-size=1280,900 "
                 "--lang=tr-TR --renderer-process-limit=3 about:blank")
GERCEK_ALT = ("/usr/lib/chromium/chromium --type=%s --crashpad-handler-pid=0 --enable-crash-reporter=,Debian "
              "--user-data-dir=/home/kullanici/.cache/maestro-tarayici --change-stack-guard-on-fork=enable --lang=tr-TR --shared-files "
              "--field-trial-handle=3,i,1,2,262144 --variations-seed-version")
GERCEK_BASIBOS = (DEBIAN + "--headless=new --no-sandbox --use-gl=angle --use-angle=swiftshader --enable-unsafe-swiftshader "
                  "--ignore-gpu-blocklist --window-size=1280,800 --remote-debugging-port=9333 --user-data-dir=/tmp/ipv2chk/prof "
                  "--noerrdialogs --no-first-run --ozone-platform=headless http://127.0.0.1:8765/index.html?belirtec=GIZLI123")
SERVIS_ARGV = GERCEK_SERVIS.split()
BASIBOS_ARGV = GERCEK_BASIBOS.split()


class SahteProc:
    """Sahte /proc: stat (22. alan başlangıç), status (Uid), cmdline, exe bağı, cgroup, uptime. Tarayıcı süreçlerinin cmdline'ı
    varsayılan olarak Pi'deki gerçek biçimdir (boşlukla birleşmiş tek dizgi + tek NUL; tek=False: NUL ile ayrılmış öğeler); exe
    bağı tarayıcı adlarında kurulur (exe=None: okunamaz). Sinyaller kaydedilir; 'tepki' sözlüğü sinyale verilecek tepkiyi seçer:
    "olur" (süreç kaybolur), "kill" (yalnız KILL ile), "zombi", "kayip" (ESRCH)."""
    HZ = 100
    UPTIME = 100000.0

    def __init__(self, kok):
        self.kok = kok
        self.sinyaller = []
        self.tepki = {}
        os.makedirs(kok, exist_ok=True)
        with open(os.path.join(kok, "uptime"), "w") as f:
            f.write("%.2f 1.00\n" % self.UPTIME)

    def ekle(self, pid, argv, ad=None, ppid=1, uid=1000, yas_sn=3600, cgroup=None, durum="S", baslangic=None, tek=None, exe="oto"):
        d = os.path.join(self.kok, str(pid))
        os.makedirs(d, exist_ok=True)
        argv = argv.split() if isinstance(argv, str) else list(argv)
        tarayici = bool(argv) and os.path.basename(argv[0]) in bekci.TARAYICI_ADLARI
        tek = tarayici if tek is None else tek
        if exe == "oto":
            exe = (argv[0] if argv[0].startswith("/") else "/usr/bin/" + argv[0]) if tarayici else None
        if os.path.lexists(os.path.join(d, "exe")):           # aynı pid'de yeni süreç
            os.remove(os.path.join(d, "exe"))
        if exe:
            os.symlink(exe, os.path.join(d, "exe"))
        ad = ad if ad is not None else os.path.basename(argv[0])[:15] if argv else "kworker"
        bas = baslangic if baslangic is not None else int((self.UPTIME - yas_sn) * self.HZ)
        alan = [durum, str(ppid)] + ["0"] * 17 + [str(bas), "0", "0"]
        with open(os.path.join(d, "stat"), "w") as f:
            f.write("%d (%s) %s\n" % (pid, ad, " ".join(alan)))
        with open(os.path.join(d, "status"), "w") as f:
            f.write("Name:\t%s\nUid:\t%d\t%d\t%d\t%d\nGid:\t1000\t1000\t1000\t1000\n" % (ad, uid, uid, uid, uid))
        with open(os.path.join(d, "cmdline"), "wb") as f:
            f.write(" ".join(argv).encode() + b"\0" if tek else b"".join(a.encode() + b"\0" for a in argv))
        with open(os.path.join(d, "cgroup"), "w") as f:
            f.write(cgroup if cgroup is not None else KAPSAM_CG % pid)
        return bas

    def sil(self, pid):
        shutil.rmtree(os.path.join(self.kok, str(pid)), ignore_errors=True)

    def servis(self, betik_pid=500, tarayici_pid=501, yas_sn=7200):
        """maestro-tarayici.service: sh betiği (servis grubunda) + ana Chromium (kendi kapsamında) + alt süreçler (servis grubunda)."""
        self.ekle(betik_pid, ["/bin/sh", "/usr/local/lib/maestro/tarayici-servis.sh"], ad="tarayici-servi", cgroup=SERVIS_CG, yas_sn=yas_sn)
        self.ekle(tarayici_pid, GERCEK_SERVIS, ppid=betik_pid, yas_sn=yas_sn)
        for i, tur in enumerate(("zygote", "gpu-process", "utility", "renderer")):
            self.ekle(tarayici_pid + 1 + i, GERCEK_ALT % tur, ppid=tarayici_pid, cgroup=SERVIS_CG, yas_sn=yas_sn)

    def basibos(self, pid=900, yas_sn=70 * 60, ebeveyn=800, argv=GERCEK_BASIBOS, node=True):
        """Bugünkü olay: panelin turundan açılan node betiği ve onun Chromium'u; alt süreçler panelin grubunda. node=False: betik
        bitmiş, tarayıcı öksüz kalmış (Pi'de ölçülen: ebeveyni systemd --user)."""
        if node:
            self.ekle(ebeveyn, ["node", "/tmp/onizleme-x/bak.mjs"], ad="node", cgroup=PANEL_CG, yas_sn=yas_sn + 5)
        else:
            self.ekle(ebeveyn, ["/usr/lib/systemd/systemd", "--user"], ad="systemd", cgroup=INIT_CG, yas_sn=yas_sn + 86400)
        bas = self.ekle(pid, argv, ppid=ebeveyn, yas_sn=yas_sn)
        self.ekle(pid + 1, (GERCEK_ALT % "gpu-process") + " --use-angle=swiftshader", ppid=pid, cgroup=PANEL_CG, yas_sn=yas_sn)
        self.ekle(pid + 2, GERCEK_ALT % "renderer", ppid=pid, cgroup=PANEL_CG, yas_sn=yas_sn)
        return bas

    def gonder(self, pid, sig):
        self.sinyaller.append((pid, sig))
        t = self.tepki.get(pid, "olur")
        if t == "olur" or (t == "kill" and sig == signal.SIGKILL):
            self.sil(pid)
        elif t == "zombi":
            with open(os.path.join(self.kok, str(pid), "stat")) as f:
                s = f.read()
            with open(os.path.join(self.kok, str(pid), "stat"), "w") as f:
                f.write(s.replace(") S ", ") Z ", 1))
        elif t == "kayip":
            raise ProcessLookupError(pid)



class SahteSaat:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t

    def uyku(self, sn):
        self.t += sn


class Tarayici(BekciTemel):
    """Başıboş tarayıcı bekçisi (2026-12-13): servis tarayıcısına, eşik altına, alt süreçlere, başka kullanıcıya dokunulmaz;
    eşik üstü başıboş TERM, direnirse KILL; yoklama ile sinyal arasında kaybolan ya da pid'i başka sürece geçen süreç."""

    def setUp(self):
        super().setUp()
        self.p = SahteProc(os.path.join(self.d, "proc"))
        self.saat = SahteSaat()
        self.ss = bekci.SurecOrtami(kok=self.p.kok, gonder=self.p.gonder, uid=1000, ev=EV, hz=SahteProc.HZ, saat=self.saat, uyku=self.saat.uyku)

    def ortam(self):
        o = super().ortam()
        o.surecler = self.ss
        return o

    def tur_t(self, **kw):
        self.sd.kur("maestro-panel")
        return self.tur(PANEL, **kw)

    def test_servis_tarayicisina_ve_alt_sureclere_dokunulmaz(self):
        self.p.servis(yas_sn=5 * 3600)
        r = self.tur_t()
        self.assertEqual(self.p.sinyaller, [])
        self.assertEqual((r["tarayici"]["ana_surec"], r["tarayici"]["servis"], r["tarayici"]["islem"]), (1, 1, []))
        self.assertEqual(self.bl.slack, [])

    def test_esik_alti_basibosa_dokunulmaz(self):
        self.p.basibos(yas_sn=bekci.TARAYICI_ESIK_SN - 30)
        r = self.tur_t()
        self.assertEqual(self.p.sinyaller, [])
        self.assertEqual(r["tarayici"]["genc"], 1)

    def test_esik_ustu_basibos_term_alir_tek_satir_komut_satiri_yazilmaz(self):
        self.p.servis()
        self.p.basibos(pid=900, yas_sn=70 * 60)
        r = self.tur_t()
        self.assertEqual(self.p.sinyaller, [(900, signal.SIGTERM)], "yalnız ana süreç; servis ve alt süreçler değil")
        x = r["tarayici"]["islem"]
        self.assertEqual([(y["pid"], y["sonuc"]) for y in x], [(900, "TERM")])
        satir = "başıboş tarayıcı durduruldu: pid 900, yaş 70 dk, profil /tmp/ipv2chk/prof"
        self.assertEqual(x[0]["satir"], satir)
        self.assertIn("  " + satir, bekci.metin(r).splitlines(), "günlüğe tek satır")
        self.assertEqual(len(self.bl.slack), 1)
        self.assertEqual(self.bl.telefon, [], "telefon yok")
        hepsi = json.dumps([self.bl.slack, r, kr.json_oku(self.yol)], ensure_ascii=False)
        for gizli in ("GIZLI123", "8765", "swiftshader", "9333"):
            self.assertNotIn(gizli, hepsi, "komut satırı (adres, belirteç) yazılmaz")
        self.assertIn(satir, json.dumps(kr.json_oku(self.yol)["tarayici"]["gecmis"], ensure_ascii=False))
        # sonraki turda başıboş yok: bildirim yerinde "düzeldi"
        r = self.tur_t()
        self.assertEqual(r["tarayici"]["islem"], [])
        self.assertEqual(self.bl.slack[-1][0], "chat.update")
        self.assertIn("kalmadı", json.dumps(self.bl.slack[-1][1], ensure_ascii=False))

    def test_terme_direnen_kill_alir(self):
        self.p.basibos(pid=900)
        self.p.tepki[900] = "kill"
        r = self.tur_t()
        self.assertEqual(self.p.sinyaller, [(900, signal.SIGTERM), (900, signal.SIGKILL)])
        self.assertEqual(r["tarayici"]["islem"][0]["sonuc"], "KILL")
        self.assertIn("(KILL)", r["tarayici"]["islem"][0]["satir"])
        self.assertGreaterEqual(self.saat.t, bekci.TARAYICI_TERM_BEKLE_SN, "KILL'den önce bekleme süresi doldu")

    def test_zombi_kalan_kapanmis_sayilir(self):
        self.p.basibos(pid=900)
        self.p.tepki[900] = "zombi"
        r = self.tur_t()
        self.assertEqual(self.p.sinyaller, [(900, signal.SIGTERM)])
        self.assertEqual(r["tarayici"]["islem"][0]["sonuc"], "TERM")

    def test_alt_surecler_baska_kullanici_ve_adi_uymayan_hedef_alinmaz(self):
        eski = 3 * 3600
        self.p.ekle(700, ["/usr/lib/chromium/chromium", "--type=renderer"], ppid=1, cgroup=PANEL_CG, yas_sn=eski)
        self.p.ekle(701, ["/usr/lib/chromium/chromium", "--headless=new"], uid=1001, yas_sn=eski)
        self.p.ekle(702, ["node", "/tmp/x/chromium.mjs", "--user-data-dir=/tmp/p"], ad="node", yas_sn=eski)
        self.p.ekle(703, ["/usr/bin/python3", "-m", "chromium"], ad="python3", yas_sn=eski)
        self.p.ekle(704, ["/usr/lib/chromium/chromium", "--headless=new"], ad="bash", yas_sn=eski)   # ad (comm) uymuyor
        self.p.ekle(705, ["/usr/lib/chromium/chromium-browser"], ad="chromium-browse", yas_sn=eski, durum="Z")
        r = self.tur_t()
        self.assertEqual(self.p.sinyaller, [])
        self.assertEqual(r["tarayici"]["ana_surec"], 0)

    def test_desteklenen_adlar(self):
        for i, (yol, ad) in enumerate((("/usr/bin/chromium-browser", "chromium-browse"), ("/opt/x/chrome", "chrome"),
                                        ("/opt/y/headless_shell", "headless_shell"), ("chromium", "chromium"),
                                        ("/opt/z/chrome-headless-shell", "chrome-headless"))):
            self.p.ekle(910 + i, [yol, "--headless"], ad=ad, yas_sn=3 * 3600)
        self.tur_t()
        self.assertEqual(sorted(p for p, _ in self.p.sinyaller), [910, 911, 912, 913, 914])

    def test_servis_taklidi_tek_isaretle_yetinilmez(self):
        """Bayraklar servisinkiyle aynı ama ebeveyn servis grubunda değil: başıboş. Ebeveyn servis grubunda ama profil başka: başıboş."""
        self.p.ekle(800, ["node", "x.mjs"], ad="node", cgroup=PANEL_CG)
        self.p.ekle(900, SERVIS_ARGV, ppid=800, yas_sn=3600)
        self.p.ekle(500, ["/bin/sh", "/usr/local/lib/maestro/tarayici-servis.sh"], ad="tarayici-servi", cgroup=SERVIS_CG)
        self.p.ekle(901, [a if not a.startswith("--user-data-dir=") else "--user-data-dir=/tmp/baska" for a in SERVIS_ARGV], ppid=500, yas_sn=3600)
        self.p.ekle(902, SERVIS_ARGV + ["--user-data-dir=/tmp/ikinci"], ppid=500, yas_sn=3600)       # ikinci profil bayrağı
        self.p.ekle(501, ["/bin/sh", "/tmp/tarayici-servis.sh"], ad="sh", cgroup=SERVIS_CG)            # betik başka yerde
        self.p.ekle(903, SERVIS_ARGV, ppid=501, yas_sn=3600)
        self.p.ekle(904, SERVIS_ARGV, ppid=4242, yas_sn=3600)                                          # ebeveyni yok (öksüz)
        self.tur_t()
        self.assertEqual(sorted(p for p, _ in self.p.sinyaller), [900, 901, 902, 903, 904])

    def test_gercek_bicim_uc_ornek(self):
        """Pi'de ölçülen biçim: servis ana süreci, alt süreç (--type= tek dizginin içinde) ve bugünkü başıboş ana süreç (öksüz)."""
        self.p.servis(betik_pid=500, tarayici_pid=501, yas_sn=5 * 3600)
        self.p.basibos(pid=900, ebeveyn=906, node=False)
        with open(os.path.join(self.p.kok, "501", "cmdline"), "rb") as f:
            self.assertEqual(f.read().count(b"\0"), 1, "sahte veri gerçek biçimde: tek NUL")
        s = bekci.surec_oku(self.p.kok, 501)
        self.assertEqual((s["tek_dizgi"], s["argv"][0], s["exe"], s["ad"]), (True, "/usr/lib/chromium/chromium", "/usr/lib/chromium/chromium", "chromium"))
        self.assertEqual(bekci.bayrak(s["argv"], "--remote-debugging-port"), ["9223"])
        self.assertEqual(bekci.servise_ait_mi(s, bekci.surec_oku(self.p.kok, 500), EV), (True, ""))
        alt = bekci.surec_oku(self.p.kok, 504)
        self.assertTrue(alt["tek_dizgi"] and bekci.tarayici_adi_mi(alt))
        self.assertFalse(bekci.tarayici_ana_mi(alt, 1000), "--type=renderer tek dizginin içinde de alt süreç")
        liste = {x["pid"]: x for x in bekci.tarayicilar(self.ss)}
        self.assertEqual(sorted(liste), [501, 900], "yalnız iki ana süreç; alt süreçler yok")
        self.assertTrue(liste[501]["servis"])
        self.assertEqual((liste[900]["servis"], liste[900]["neden"], liste[900]["profil"]), (False, "ebeveyn servis grubunda değil", "/tmp/ipv2chk/prof"))
        r = self.tur_t()
        self.assertEqual(self.p.sinyaller, [(900, signal.SIGTERM)])
        self.assertEqual((r["tarayici"]["ana_surec"], r["tarayici"]["servis"]), (2, 1))

    def test_nul_ile_ayrilmis_bicim_de_okunur(self):
        self.p.ekle(500, ["/bin/sh", "/usr/local/lib/maestro/tarayici-servis.sh"], ad="tarayici-servi", cgroup=SERVIS_CG)
        self.p.ekle(501, SERVIS_ARGV, ppid=500, tek=False)
        self.p.ekle(502, ["/usr/lib/chromium/chromium", "--type=gpu-process"], ppid=501, tek=False, cgroup=SERVIS_CG)
        self.p.ekle(900, BASIBOS_ARGV, ppid=1, tek=False)
        self.assertFalse(bekci.surec_oku(self.p.kok, 501)["tek_dizgi"])
        liste = {x["pid"]: x["servis"] for x in bekci.tarayicilar(self.ss)}
        self.assertEqual(liste, {501: True, 900: False})

    def test_ad_komut_satirindan_degil_comm_ve_exe_bagindan(self):
        eski = 3 * 3600
        self.p.ekle(910, GERCEK_BASIBOS, exe="/usr/bin/python3.13", yas_sn=eski)              # comm chromium ama exe başka
        self.p.ekle(911, GERCEK_BASIBOS, exe=None, yas_sn=eski)                               # exe okunamaz: comm yeter
        self.p.ekle(912, GERCEK_BASIBOS, exe="/usr/lib/chromium/chromium (deleted)", yas_sn=eski)   # paket güncellendi
        self.p.ekle(913, "/opt/z/chrome-headless-shell --headless", ad="chrome-headless", yas_sn=eski)
        self.p.ekle(914, "/usr/lib/chromium/chromium --headless", ad="python3", exe="/usr/lib/chromium/chromium", yas_sn=eski)   # comm başka
        self.p.ekle(915, "node /tmp/x/chromium --user-data-dir=/tmp/p", ad="node", exe="/usr/bin/node", yas_sn=eski)
        self.tur_t()
        self.assertEqual(sorted(p for p, _ in self.p.sinyaller), [911, 912, 913])

    def test_bosluklu_profil_yolu_belirsiz_servis_sayilmaz(self):
        """Tek dizgide boşluk içeren profil yolu bölünmüş görünür; profil değerinden sonra bayrak olmayan bir öğe varsa servis
        SAYILMAZ (kapalı yön: eşik aşılınca durdurulur). NUL ile ayrılmış biçimde yol tam okunur, belirsizlik yoktur."""
        self.p.ekle(500, ["/bin/sh", "/usr/local/lib/maestro/tarayici-servis.sh"], ad="tarayici-servi", cgroup=SERVIS_CG)
        bosluklu = GERCEK_SERVIS.replace("--user-data-dir=/home/kullanici/.cache/maestro-tarayici ", "--user-data-dir=/home/kullanici/.cache/maestro-tarayici eski ")
        self.p.ekle(901, bosluklu, ppid=500, yas_sn=3600)
        s = bekci.surec_oku(self.p.kok, 901)
        self.assertEqual(bekci.servise_ait_mi(s, bekci.surec_oku(self.p.kok, 500), EV), (False, "profil yolu belirsiz (tek dizgi komut satırı)"))
        self.p.ekle(902, [a if not a.startswith("--user-data-dir=") else "--user-data-dir=/home/kullanici/.cache/maestro-tarayici eski" for a in SERVIS_ARGV],
                    ppid=500, tek=False, yas_sn=3600)
        self.p.ekle(903, SERVIS_ARGV, ppid=500, tek=False, yas_sn=3600)
        liste = {x["pid"]: x["servis"] for x in bekci.tarayicilar(self.ss)}
        self.assertEqual(liste, {901: False, 902: False, 903: True})
        self.tur_t()
        self.assertEqual(sorted(p for p, _ in self.p.sinyaller), [901, 902])

    def test_yalniz_cgroup_farkli_basibos(self):
        """Ebeveyn servis betiği gibi görünüyor (aynı komut), bayraklar servisinki; ama ebeveyn servis grubunda değil."""
        self.p.ekle(500, ["/bin/sh", "/usr/local/lib/maestro/tarayici-servis.sh"], ad="tarayici-servi", cgroup=PANEL_CG)
        self.p.ekle(501, GERCEK_SERVIS, ppid=500, yas_sn=3600)
        self.assertEqual([(x["servis"], x["neden"]) for x in bekci.tarayicilar(self.ss)], [(False, "ebeveyn servis grubunda değil")])
        self.tur_t()
        self.assertEqual(self.p.sinyaller, [(501, signal.SIGTERM)])

    def test_yalniz_kapi_farkli_basibos(self):
        """Her şey servisinki, yalnız hata ayıklama kapısı 9223 değil."""
        self.p.ekle(500, ["/bin/sh", "/usr/local/lib/maestro/tarayici-servis.sh"], ad="tarayici-servi", cgroup=SERVIS_CG)
        self.p.ekle(501, GERCEK_SERVIS.replace("--remote-debugging-port=9223", "--remote-debugging-port=9333"), ppid=500, yas_sn=3600)
        self.p.ekle(502, GERCEK_SERVIS.replace(" --remote-debugging-port=9223", ""), ppid=500, yas_sn=3600)       # kapısız
        self.assertEqual({x["pid"]: x["neden"] for x in bekci.tarayicilar(self.ss)},
                         {501: "hata ayıklama kapısı servisinki değil", 502: "hata ayıklama kapısı servisinki değil"})
        self.tur_t()
        self.assertEqual(sorted(p for p, _ in self.p.sinyaller), [501, 502])

    def test_yoklama_ile_sinyal_arasinda_kaybolan_ya_da_pidi_degisen(self):
        bas = self.p.basibos(pid=900)
        self.p.basibos(pid=950, ebeveyn=850)
        self.p.basibos(pid=960, ebeveyn=860)
        self.p.tepki[960] = "kayip"                   # doğrulamadan sonra, sinyal anında kayboldu (ESRCH)
        oku = self.ss.oku
        sayac = {}

        def yaris(pid):
            sayac[pid] = sayac.get(pid, 0) + 1
            if pid == 900 and sayac[pid] == 2:        # tarandıktan sonra kayboldu
                self.p.sil(900)
            if pid == 950 and sayac[pid] == 2:        # tarandıktan sonra aynı pid'de başka (yeni) süreç
                self.p.ekle(950, BASIBOS_ARGV, ppid=850, yas_sn=10)
            return oku(pid)
        self.ss.oku = yaris
        r = self.tur_t()
        self.assertEqual(self.p.sinyaller, [(960, signal.SIGTERM)], "kaybolana ve pid'i değişene sinyal gitmez")
        self.assertNotEqual(bas, 0)
        self.assertEqual(r["tarayici"]["islem"], [])
        self.assertEqual(sorted(r["tarayici"]["kaybolan"]), [900, 950, 960])
        self.assertTrue(os.path.isdir(os.path.join(self.p.kok, "950")), "yeni süreç yerinde")

    def test_denetimin_hatasi_oteki_isleri_etkilemez(self):
        class Bozuk:
            uid = 1000

            def calisma_suresi(self):
                raise RuntimeError("bozuk /proc")
        o = super().ortam()
        o.surecler = Bozuk()
        self.sd.kur("maestro-panel")
        self.panel = (0, None, "timeout")
        d = kr.json_oku(self.yol, {})
        bl = kr.Bildirici(kr.kaynak_etiketi("Bekçi"), d.setdefault("bildirim", {}), slack=self.bl.slack_gonder, telefon_gonder=self.bl.tel, simdi=self.an, aralik=(23, 8))
        r = None
        for _ in range(3):
            r = bekci.calistir(PANEL, ortam=o, durum_yolu=self.yol, bildirici=bl, ayarlar=self.ayar, durum=d)
        self.assertEqual(r["hedefler"][0]["is"], "yeniden", "panel denetimi sürdü")
        self.assertIn("bozuk", r["tarayici"]["hata"])
        self.assertIn("tarayıcı denetimi yapılamadı", bekci.metin(r))
        self.assertTrue(os.path.exists(self.yol), "durum yazıldı")

    def test_kuru_ve_gozlem_kipi_sinyal_gondermez(self):
        self.p.basibos(pid=900)
        r = self.tur_t(kuru=True)
        self.assertEqual(self.p.sinyaller, [])
        self.assertIn("YAPILACAK: durdur", bekci.metin(r))
        self.assertEqual(self.bl.slack, [])
        self.ayar["MAESTRO_BEKCI"] = "gozlem"
        for _ in range(3):
            r = self.tur_t()
        self.assertEqual(self.p.sinyaller, [])
        self.assertEqual(len(self.bl.slack), 1, "gözlemde tek bildirim, her dakika yeniden yazılmaz")
        self.assertIn("gözlem kipi", r["tarayici"]["islem"][0]["satir"])

    def test_eski_sinamalar_ve_sahte_kok_gercek_procka_dokunmaz(self):
        o = bekci.Ortam(calistir=self.sd)
        self.assertIsNone(o.surecler, "ortam verilen çağrıda denetim yalnız surecler verilirse")
        with self.assertRaises(ValueError):
            bekci.SurecOrtami(kok=self.p.kok)
        self.p.basibos(pid=900)
        r = bekci.calistir(PANEL, ortam=BekciTemel.ortam(self), durum_yolu=self.yol, kuru=True, ayarlar=self.ayar, durum={})
        self.assertNotIn("tarayici", r)
        self.assertEqual(self.p.sinyaller, [])

    def test_root_olarak_calismaz(self):
        self.p.basibos(pid=900, argv=BASIBOS_ARGV)
        self.ss.uid = 0
        r = self.tur_t()
        self.assertEqual(self.p.sinyaller, [])
        self.assertIn("root", r["tarayici"]["hata"])

    def test_proc_okuma_tuhaf_ad_ve_eksik_dosya(self):
        self.p.ekle(42, ["/usr/lib/chromium/chromium"], ad="a) (b c")
        s = bekci.surec_oku(self.p.kok, 42)
        self.assertEqual((s["ad"], s["durum"], s["ppid"], s["uid"]), ("a) (b c", "S", 1, (1000,) * 4))
        self.assertEqual(bekci.komut_satiri(b"/bin/sh\0/usr/local/lib/maestro/tarayici-servis.sh\0"),
                         (["/bin/sh", "/usr/local/lib/maestro/tarayici-servis.sh"], False))
        self.assertEqual(bekci.komut_satiri(b"/usr/lib/chromium/chromium --type=zygote --x=1  \0"),
                         (["/usr/lib/chromium/chromium", "--type=zygote", "--x=1"], True))
        self.assertEqual(bekci.komut_satiri(b""), ([], False))
        self.assertIsNone(bekci.surec_oku(self.p.kok, 43))
        os.remove(os.path.join(self.p.kok, "42", "status"))
        self.assertIsNone(bekci.surec_oku(self.p.kok, 42))
        self.assertEqual(bekci.cgroup_yolu(SERVIS_CG).rsplit("/", 1)[-1], "maestro-tarayici.service")
        self.assertEqual(bekci.cgroup_yolu("12:pids:/a/b\n1:name=systemd:/x/maestro-tarayici.service\n"), "/x/maestro-tarayici.service")


SLACK_KIMLIK = {"SLACK_YETKILI": "U0ORNEK0001", "SLACK_SAHIP": "U0ORNEK0001", "SLACK_SAHIP_DM": "D0ORNEK0001"}   # biri eksikse küme kapalı sayılır


class Ortak(unittest.TestCase):
    def test_kapali_kumenin_hizmeti_hedef_degil(self):
        ta.yalit(self), ta.ayarla()
        birimler = [h["birim"] for h in bekci.HEDEFLER]
        self.assertEqual([h["birim"] for h in bekci.varsayilan_hedefler()], [b for b in birimler if b != "maestro-slack"])
        ta.ayarla(MAESTRO_KUMELER="slack", MAESTRO_BEKCI="gozlem", **SLACK_KIMLIK)
        self.assertEqual([h["birim"] for h in bekci.varsayilan_hedefler()], birimler)
        self.assertEqual(bekci.ayarlari_oku()["MAESTRO_BEKCI"], "gozlem")

    def test_sessiz_saat(self):
        self.assertEqual(kr.sessiz_saat_coz("23-8"), (23, 8))
        self.assertEqual(kr.sessiz_saat_coz("bozuk"), (23, 8))
        self.assertIsNone(kr.sessiz_saat_coz("kapali"))
        self.assertTrue(kr.sessiz_mi(GECE, (23, 8)))
        self.assertFalse(kr.sessiz_mi(GUNDUZ, (23, 8)))
        self.assertTrue(kr.sessiz_mi(GUNDUZ, (13, 15)))
        self.assertFalse(kr.sessiz_mi(GECE, None))

    def test_slack_yuku_bicim_kurali(self):
        y = kr.slack_yuku("Maestro · Bekçi", "Panel <yok> & çöktü", "ayrıntı", "yuksek")
        self.assertEqual(y["blocks"][0]["type"], "context", "kaynak etiketi üstte")
        self.assertEqual(y["blocks"][0]["elements"], [{"type": "mrkdwn", "text": "*Maestro · Bekçi*"}], "simge ayarlı değilse resim yok")
        ta.yalit(self), ta.ayarla(MAESTRO_SLACK_SIMGE="https://ornek.com/simge.png", MAESTRO_BILDIRIM_ETIKET="Atölye")
        self.assertEqual(kr.kaynak_etiketi("Bekçi"), "Atölye · Bekçi")
        self.assertEqual(kr.slack_yuku("E", "B", "a")["blocks"][0]["elements"][0], {"type": "image", "image_url": "https://ornek.com/simge.png", "alt_text": "Atölye"})
        self.assertNotIn("username", y)
        self.assertNotIn("icon_url", y)
        self.assertEqual(y["attachments"][0]["color"], kr.RENK["yuksek"])
        self.assertIn("&lt;yok&gt; &amp;", y["attachments"][0]["blocks"][0]["text"]["text"])
        c = kr.slack_yuku("E", "B", "a", "yuksek", "düzeldi 08:00", cozuldu=True)
        self.assertEqual(c["attachments"][0]["color"], kr.RENK["duzeldi"])
        self.assertTrue(c["attachments"][0]["blocks"][0]["text"]["text"].startswith("✅ ~B~"))

    def test_slack_alt_sureci_ciktiyi_okur_belirteci_gormez(self):
        cagri = []

        def calistir(argv, zaman_asimi=30, girdi=None):
            cagri.append((argv, girdi))
            return 0, 'gürültü\n{"ok": true, "kanal": "D1", "ts": "2.2"}\n', ""
        ta.yalit(self)
        r = kr.slack_surec("chat.postMessage", {"text": "x"}, calistir=calistir)
        self.assertEqual((r["ok"], cagri), (False, []), "Slack kümesi kapalı: süreç açılmaz")
        self.assertIn("MAESTRO_KUMELER", r["hata"])
        ta.ayarla(MAESTRO_KUMELER="slack", MAESTRO_SIR_SLACK_BOT_TOKEN="proje/klasor/AD", **SLACK_KIMLIK)
        r = kr.slack_surec("chat.postMessage", {"text": "x"}, calistir=calistir)
        self.assertEqual(r, {"ok": True, "kanal": "D1", "ts": "2.2"})
        self.assertEqual(cagri[0][0][:5], [ayar.SECRET, "run", "--env", "SLACK_BOT_TOKEN=proje/klasor/AD", "--"])
        self.assertEqual(json.loads(cagri[0][1])["yontem"], "chat.postMessage")
        r = kr.slack_surec("chat.postMessage", {}, calistir=lambda *a, **k: (1, "", "hata"))
        self.assertFalse(r["ok"])

    def test_json_yaz_atomik(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        y = os.path.join(d, "a", "b.json")
        kr.json_yaz(y, {"a": 1})
        self.assertEqual(kr.json_oku(y), {"a": 1})
        self.assertEqual(os.listdir(os.path.dirname(y)), ["b.json"])
        with open(y, "w") as f:
            f.write("{bozuk")
        self.assertEqual(kr.json_oku(y, {"v": 1}), {"v": 1})

    def test_hedef_coz(self):
        self.assertEqual(bekci.hedef_coz("x:tcp:80")["arg"], "80")
        self.assertFalse(bekci.hedef_coz("maestro:etkin")["yeniden"])
        with self.assertRaises(ValueError):
            bekci.hedef_coz("x:bilinmez")


if __name__ == "__main__":
    unittest.main()
