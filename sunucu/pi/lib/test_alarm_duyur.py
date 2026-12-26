# -*- coding: utf-8 -*-
"""maestro-alarm-duyur (sunucu/pi/lib/alarm_duyur.py) ve maestro-zabbix toplu (zabbix.py) sınamaları. Zabbix ve SENSEI
sahtedir: maestro-zabbix alt süreci sahte `calistir` ile (toplu dahil), duyuru sahte `duyurucu` ile.

Çalıştırma:  python -m unittest test_alarm_duyur -v   (sunucu/pi/lib içinde)
"""
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stdout, redirect_stderr
from unittest import mock

BURA = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BURA)
import alarm_duyur as ad  # noqa: E402
import ayar  # noqa: E402
import test_ayar as ta  # noqa: E402
import zabbix as zb  # noqa: E402

BIZIM = {"groupid": "1", "name": "Bizim/Sunucular"}
MUSTERI = {"groupid": "2", "name": "Müşteriler/Poyraz/Sunucular"}
AP = {"groupid": "3", "name": "Müşteriler/Poyraz/Ağ/Access Point"}
UYE = {"1": "1", "2": "2", "3": "3"}   # tetikleyicinin ilk hanesi → grubu (1001 → 1); 9999 hiçbir grupta
ACIK = {"duyur": True, "musteri": "uyari"}


def host(hid, ad_, tetikler, bakim=False):
    return {"hostid": hid, "host": "h" + hid, "name": ad_, "maintenance_status": "1" if bakim else "0",
            "triggers": [{"triggerid": t, "description": "x"} for t in tetikler]}


def sorun(eid, tid, onem="4", ad_="Linux: High CPU utilization (over 90% for 5m)", cozuldu=False, bastirildi=False, clock=None):
    return {"eventid": str(eid), "objectid": str(tid), "severity": str(onem), "name": ad_, "clock": str(clock or 1796000000 + int(eid)),
            "r_eventid": "9%s" % eid if cozuldu else "0", "suppressed": "1" if bastirildi else "0", "acknowledged": "0"}


class SahteZabbix:
    """maestro-zabbix'in komut satırını taklit eder (tek araç ve toplu)."""

    def __init__(self, sorunlar=(), bakim=False, toplu_var=True):
        self.sorunlar = list(sorunlar)
        self.bakim = bakim
        self.toplu_var = toplu_var
        self.cagrilar = []

    def arac(self, ad_, arg):
        if ad_ == "problem_get":
            l = self.sorunlar
            if "groupids" in arg:
                l = [p for p in l if UYE.get(p["objectid"][0]) == arg["groupids"][0] and p["objectid"] != "9999"]
            if "eventids" in arg:
                l = [p for p in l if p["eventid"] in arg["eventids"]]
            return {"results": l, "count": len(l), "truncated": False}
        if ad_ == "hostgroup_get":
            return {"results": [BIZIM, MUSTERI, AP], "count": 3, "truncated": False}
        if ad_ == "host_get":
            g = arg["groupids"][0]
            hostlar = {"1": [host("101", "srv1-ornek", ["1001", "1002", "1003", "1004", "1005", "1006"], self.bakim)],
                       "2": [host("201", "poyraz-dc", ["2001"])], "3": []}[g]
            return {"results": hostlar, "count": len(hostlar), "truncated": g == "3"}
        raise AssertionError("beklenmeyen araç " + ad_)

    def __call__(self, argv, **k):
        self.cagrilar.append(argv[1:])
        if argv[1] == "toplu":
            if not self.toplu_var:      # eski zabbix.py: "toplu" bir araç adı sanılır
                return subprocess.CompletedProcess(argv, 1, "", "araç hata döndürdü: Unknown tool: toplu")
            liste = json.loads(argv[2])
            return subprocess.CompletedProcess(argv, 0, json.dumps([{"arac": a, "sonuc": self.arac(a, g)} for a, g in liste]), "")
        return subprocess.CompletedProcess(argv, 0, json.dumps(self.arac(argv[1], json.loads(argv[2]))), "")


class SahteDuyuru:
    def __init__(self, kodlar=None):
        self.cagrilar, self.kodlar = [], list(kodlar or [])

    def __call__(self, metin, siddet):
        self.cagrilar.append((siddet, metin))
        kod = self.kodlar.pop(0) if self.kodlar else 0
        return kod, "gosteriliyor" if kod == 0 else ""


class Temel(unittest.TestCase):
    def setUp(self):
        ta.yalit(self), ta.ayarla(MAESTRO_ALARM_MUSTERI_ONEKI="Müşteriler")
        self.d = tempfile.mkdtemp(prefix="alarm-duyur-")
        self.addCleanup(shutil.rmtree, self.d, ignore_errors=True)
        self.durum = os.path.join(self.d, "durum", "alarm-duyur.json")
        self.onbellek = os.path.join(self.d, "onbellek", "hostlar.json")
        self.simdi = 1796100000.0

    def tur(self, zbx, duyuru=None, ayar=ACIK, **k):
        duyuru = duyuru or SahteDuyuru()
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            o = ad.tur(zbx=ad.Zabbix(komut="sahte-zbx", calistir=zbx), ayar=ayar, durum_yolu=self.durum,
                       onbellek_yolu=self.onbellek, duyurucu=duyuru, simdi=k.pop("simdi", self.simdi), **k)
        return o, duyuru

    def durum_yaz(self, olaylar, son=None):
        ad.json_yaz(self.durum, {"surum": 1, "son": self.simdi - 60 if son is None else son, "olaylar": olaylar})

    def olaylar(self):
        return ad.json_oku(self.durum)[0]["olaylar"]


class Kopuk:
    """İlk n çağrısı bağlantı hatası veren maestro-zabbix."""

    def __init__(self, n, hata="ssh: connect to host 192.0.2.1 port 22: No route to host", asil=None):
        self.n, self.hata, self.asil, self.sayi = n, hata, asil or SahteZabbix(), 0

    def __call__(self, argv, **k):
        self.sayi += 1
        if self.sayi <= self.n:
            return subprocess.CompletedProcess(argv, 255, "", self.hata)
        return self.asil(argv, **k)


class GeciciHata(Temel):
    """2026-12-22: 3 günde 101 kez düşen birim: bağlantı hatası aynı turda yinelenir, tek tur birimi düşürmez."""

    def test_ayni_turda_yinelenir(self):
        bekleme = []
        z = Kopuk(2)
        o, _ = self.tur(z, uyu=bekleme.append)
        self.assertEqual((o["kod"], z.sayi, bekleme), (0, 3, [ad.YINELE_ARA_SN] * 2))
        z = Kopuk(99)
        o, _ = self.tur(z, uyu=lambda s: None)
        self.assertEqual((o["kod"], z.sayi), (1, 3))

    def test_kimlik_hatasi_yinelenmez(self):
        z = Kopuk(99, "ssh: Permission denied (publickey)")
        self.assertEqual(self.tur(z, uyu=lambda s: self.fail("yinelenmemeli"))[0]["kod"], 1)
        self.assertEqual(z.sayi, 1)

    def test_butce_dolunca_yinelenmez(self):
        an = iter([0, 100])
        with self.assertRaises(ad.ZabbixHatasi):
            ad.sorunlari_al_yineleyerek(ad.Zabbix(komut="x", calistir=Kopuk(99)), lambda s: self.fail("süre dolmuştu"), lambda: next(an))

    def test_ana_besinci_dususte_duser(self):
        slack = []
        kod = {"kod": 1, "hata": "No route to host"}
        asil = ad.kr.ardisik

        def sayac(*a):
            return asil(*a, slack=lambda y, yuk: slack.append((y, yuk["text"])) or {"ok": True, "kanal": "D1", "ts": "1.1"}, konu=None)
        eski = (ad.tur, ad.kr.ardisik)
        self.addCleanup(lambda: (setattr(ad, "tur", eski[0]), setattr(ad.kr, "ardisik", eski[1])))
        ad.tur, ad.kr.ardisik = (lambda **k: dict(kod)), sayac

        def calis(*ek):
            with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                return ad.ana(["--durum", self.durum, *ek])
        self.assertEqual(calis("--kuru"), 1)                                 # elle bakışta hata hemen görünür, sayılmaz
        self.assertEqual([calis() for _ in range(7)], [0, 0, 0, 0, 1, 1, 1])
        self.assertEqual([y for y, _ in slack], ["chat.postMessage"])        # tek uyarı
        kod["kod"] = 0
        self.assertEqual((calis(), calis()), (0, 0))
        self.assertEqual([y for y, _ in slack], ["chat.postMessage", "chat.update"])
        kod["kod"] = 1
        self.assertEqual(calis(), 0)                                         # sayaç sıfırlandı


class Akis(Temel):
    def test_ilk_calistirma_yalniz_kaydeder(self):
        z = SahteZabbix([sorun(1, 1001, "5"), sorun(2, 1002, "3")])
        o, d = self.tur(z)
        self.assertEqual(d.cagrilar, [])
        self.assertTrue(o["ilk"])
        self.assertEqual({k: v["d"] for k, v in self.olaylar().items()}, {"1": "sessiz", "2": "sessiz"})
        self.assertEqual(o["ssh"], 1, "ilk çalıştırmada host bilgisine gidilmez")
        o, d = self.tur(SahteZabbix([sorun(1, 1001, "5"), sorun(2, 1002, "3")]), simdi=self.simdi + 60)
        self.assertEqual(d.cagrilar, [], "ilk çalıştırmada kaydedilenler sonra da duyurulmaz")

    def test_birlestirme_katilimcisi(self):
        """2026-12-11: duyurusu başarılı her yeni / çözülen olay host adıyla katılımcıya verilir (birleştirme); başarısız duyuru verilmez."""
        self.durum_yaz({})
        gorulen = []
        z = SahteZabbix([sorun(10, 1001, "5", "Network Generic Device: Unavailable by ICMP ping"), sorun(11, 1002, "4", "x")])
        o, d = self.tur(z, duyuru=SahteDuyuru([0, 1]), katilimci=lambda p: gorulen.append((p["tur"], p["host"])) or "katildi")
        self.assertEqual(gorulen, [("yeni", "srv1-ornek")])
        self.assertEqual([x.get("birlesik") for x in o["duyurular"]], ["katildi", None])
        self.assertEqual(self.olaylar()["10"]["h"], "srv1-ornek")
        o, d = self.tur(SahteZabbix([sorun(10, 1001, "5", cozuldu=True)]), simdi=self.simdi + 60,
                        katilimci=lambda p: gorulen.append((p["tur"], p["host"])) or "duzeldi")
        self.assertIn(("cozuldu", "srv1-ornek"), gorulen)

    def test_yeni_kritik_ve_uyari(self):
        self.durum_yaz({})
        z = SahteZabbix([sorun(10, 1001, "5", "Network Generic Device: Unavailable by ICMP ping"),
                         sorun(11, 1002, "4", "VMware Guest: [/]: Disk space is low"),
                         sorun(12, 1003, "3", "Docker: Failed to fetch info data (or no data for 30m)"),
                         sorun(13, 1004, "2", "Uyarı düzeyi: duyurulmaz")])
        o, d = self.tur(z)
        self.assertEqual(d.cagrilar, [("kritik", "srv1-ornek: ping yanıtı yok"), ("kritik", "srv1-ornek: / diskinde yer az"),
                                      ("uyari", "srv1-ornek: Docker: bilgi alınamıyor (ya da 30 dakikadır veri yok)")])
        self.assertEqual({k: v["d"] for k, v in self.olaylar().items()}, {"10": "duyuruldu", "11": "duyuruldu", "12": "duyuruldu"})
        self.assertTrue(o["host_tazelendi"])
        self.assertEqual(o["ssh"], 3, "problem_get + hostgroup_get + toplu host_get")
        self.assertTrue(os.path.isfile(self.onbellek))
        o, d = self.tur(SahteZabbix(z.sorunlar), simdi=self.simdi + 60)
        self.assertEqual(d.cagrilar, [], "aynı sorun ikinci kez duyurulmaz (tekilleştirme)")
        self.assertEqual(o["ssh"], 1, "sakin turda tek SSH")

    def test_cozulme(self):
        self.durum_yaz({"20": {"d": "duyuruldu", "n": 0, "x": "srv1-ornek: sanal makine yeniden başladı"}, "21": {"d": "sessiz", "n": 0}})
        z = SahteZabbix([sorun(20, 1001, "4", "VMware Guest: VM has been restarted", cozuldu=True),
                         sorun(21, 1002, "4", cozuldu=True)])
        o, d = self.tur(z)
        self.assertEqual(d.cagrilar, [("bilgi", "Çözüldü: srv1-ornek: sanal makine yeniden başladı")],
                         "yalnız duyurulmuş sorunun çözülmesi duyurulur")
        self.assertEqual(self.olaylar(), {})

    def test_kaybolan_sorun_sessizce_duser(self):
        self.durum_yaz({"30": {"d": "duyuruldu", "n": 0}})
        o, d = self.tur(SahteZabbix([]))
        self.assertEqual((d.cagrilar, self.olaylar()), ([], {}))

    def test_bastirilmis_ve_bakimda(self):
        self.durum_yaz({})
        z = SahteZabbix([sorun(40, 1001, "5", bastirildi=True)])
        o, d = self.tur(z)
        self.assertEqual(d.cagrilar, [])
        self.assertEqual(self.olaylar()["40"]["d"], "bastirildi")
        o, d = self.tur(SahteZabbix([sorun(40, 1001, "5")]), simdi=self.simdi + 60)
        self.assertEqual([s for s, _ in d.cagrilar], ["kritik"], "bastırma kalkınca hâlâ açıksa duyurulur")
        self.durum_yaz({})
        os.remove(self.onbellek)
        o, d = self.tur(SahteZabbix([sorun(41, 1002, "5")], bakim=True))
        self.assertEqual(d.cagrilar, [], "bakımdaki host duyurulmaz")
        self.assertEqual(self.olaylar()["41"]["d"], "bastirildi")

    def test_musteri_ayari(self):
        for ayar, beklenen in (("uyari", [("uyari", "poyraz-dc: işlemci kullanımı yüksek")]), ("kapali", []),
                               ("tam", [("kritik", "poyraz-dc: işlemci kullanımı yüksek")])):
            with self.subTest(ayar=ayar):
                self.durum_yaz({})
                if os.path.exists(self.onbellek):
                    os.remove(self.onbellek)
                o, d = self.tur(SahteZabbix([sorun(50, 2001, "5")]), ayar={"duyur": True, "musteri": ayar})
                self.assertEqual(d.cagrilar, beklenen)
                self.assertTrue(self.olaylar()["50"]["m"])

    def test_hiz_siniri_ve_ozet(self):
        self.durum_yaz({})
        z = SahteZabbix([sorun(60 + i, 1001 + i, "4" if i < 3 else "3") for i in range(5)] + [sorun(70, 2001, "5")])
        o, d = self.tur(z)
        self.assertEqual(len(d.cagrilar), 3, "turda en çok 3 duyuru")
        self.assertEqual([s for s, _ in d.cagrilar[:2]], ["kritik", "kritik"])
        siddet, metin = d.cagrilar[2]
        self.assertEqual(siddet, "kritik")
        self.assertTrue(metin.startswith("Ve 4 sorun daha: 1 kritik, 3 uyarı"), metin)
        self.assertIn("srv1-ornek", metin)
        self.assertTrue(all(v["d"] == "duyuruldu" for v in self.olaylar().values()), "özetlenenler duyurulmuş sayılır")
        o, d = self.tur(SahteZabbix(z.sorunlar), simdi=self.simdi + 60)
        self.assertEqual(d.cagrilar, [], "birikme yok")

    def test_basarisiz_duyuru_yeniden_denenir(self):
        self.durum_yaz({})
        z = SahteZabbix([sorun(80, 1001, "5")])
        o, d = self.tur(z, duyuru=SahteDuyuru([74]))
        self.assertEqual(self.olaylar()["80"], dict(self.olaylar()["80"], d="bekliyor", n=1))
        self.assertEqual(o["duyurular"][0]["sonuc"], "hata")
        for i in (2, 3):
            o, d = self.tur(SahteZabbix(z.sorunlar), duyuru=SahteDuyuru([74]), simdi=self.simdi + 60 * i)
            self.assertEqual(len(d.cagrilar), 1)
            self.assertEqual(self.olaylar()["80"]["n"], i)
        o, d = self.tur(SahteZabbix(z.sorunlar), simdi=self.simdi + 300)
        self.assertEqual(d.cagrilar, [], "üç denemeden sonra bırakılır")
        self.assertEqual(self.olaylar()["80"]["d"], "vazgecildi")
        self.durum_yaz({})
        o, d = self.tur(SahteZabbix([sorun(81, 1001, "5")]), duyuru=SahteDuyuru([3]))
        o, d = self.tur(SahteZabbix([sorun(81, 1001, "5")]), simdi=self.simdi + 60)
        self.assertEqual(len(d.cagrilar), 1, "ikinci denemede gitti")
        self.assertEqual(self.olaylar()["81"]["d"], "duyuruldu")

    def test_bozuk_durum_ilk_calistirma_gibi(self):
        os.makedirs(os.path.dirname(self.durum))
        with open(self.durum, "w") as f:
            f.write("{bozuk")
        o, d = self.tur(SahteZabbix([sorun(90, 1001, "5")]))
        self.assertEqual(d.cagrilar, [])
        self.assertEqual(self.olaylar()["90"]["d"], "sessiz")

    def test_eski_durum_sessiz_kaydeder(self):
        self.durum_yaz({"91": {"d": "duyuruldu", "n": 0, "x": "srv1-ornek: işlemci kullanımı yüksek"}}, son=self.simdi - 2 * 3600)
        o, d = self.tur(SahteZabbix([sorun(91, 1001, "5", cozuldu=True), sorun(92, 1002, "5")]))
        self.assertEqual([m for _, m in d.cagrilar], ["Çözüldü: srv1-ornek: işlemci kullanımı yüksek"],
                         "eski durumda yeni sorun sessiz, çözülme yine duyurulur")
        self.assertEqual(self.olaylar()["92"]["d"], "sessiz")

    def test_kuru_hicbir_sey_yazmaz(self):
        z = SahteZabbix([sorun(100, 1001, "5"), sorun(101, 2001, "4"), sorun(102, 1002, "3", bastirildi=True)])
        o, d = self.tur(z, kuru=True)
        self.assertEqual(d.cagrilar, [])
        self.assertFalse(os.path.exists(self.durum) or os.path.exists(self.onbellek))
        self.assertTrue(o["ilk"])
        o, d = self.tur(SahteZabbix(z.sorunlar), kuru=True, yeni_say=True)
        self.assertEqual(d.cagrilar, [])
        self.assertEqual([(x["siddet"], x["metin"]) for x in o["duyurular"]],
                         [("kritik", "srv1-ornek: işlemci kullanımı yüksek"), ("uyari", "poyraz-dc: işlemci kullanımı yüksek")])
        self.assertFalse(os.path.exists(self.durum) or os.path.exists(self.onbellek))
        satirlar = ad.ozet_satirlari(o)
        self.assertIn("duyurulurdu [kritik] srv1-ornek: işlemci kullanımı yüksek", "\n".join(satirlar))

    def test_kapali_zabbixe_gitmez(self):
        z = SahteZabbix([sorun(110, 1001, "5")])
        o, d = self.tur(z, ayar={"duyur": False, "musteri": "uyari"})
        self.assertTrue(o["kapali"])
        self.assertEqual((z.cagrilar, d.cagrilar), ([], []))

    def test_eski_zabbix_toplu_yoksa_tek_tek(self):
        self.durum_yaz({})
        z = SahteZabbix([sorun(120, 2001, "4")], toplu_var=False)
        o, d = self.tur(z)
        self.assertEqual(d.cagrilar, [("uyari", "poyraz-dc: işlemci kullanımı yüksek")])
        self.assertEqual([c[0] for c in z.cagrilar], ["problem_get", "hostgroup_get", "toplu"] + ["host_get"] * 3 + ["problem_get"] * 3)

    def test_bilinmeyen_host_yalniz_ad(self):
        self.durum_yaz({})
        o, d = self.tur(SahteZabbix([sorun(130, 9999, "5", "Network Generic Device: Unavailable by ICMP ping")]))
        self.assertEqual(d.cagrilar, [("kritik", "ping yanıtı yok")])

    def test_kesik_grupta_host_yerine_grup_etiketi(self):
        self.durum_yaz({})
        z = SahteZabbix([sorun(140, 3001, "4", "Network Generic Device: Unavailable by ICMP ping")])
        o, d = self.tur(z)
        self.assertEqual(d.cagrilar, [("uyari", "Poyraz · Ağ · Access Point: ping yanıtı yok")], "müşteri: grup üyeliğinden")
        self.assertEqual(ad.json_oku(self.onbellek)[0]["bulunamayan"], ["3001"])
        z2 = SahteZabbix([sorun(140, 3001, "4"), sorun(141, 3001, "4", bastirildi=True)])
        o, d = self.tur(z2, simdi=self.simdi + 900)
        self.assertNotIn("host_tazelendi", o, "bulunamayan tetikleyici 30 dk dolmadan yeniden tazeleme yaptırmaz")
        self.assertEqual([c[0] for c in z2.cagrilar], ["problem_get", "toplu"], "önbellekteki gruplarla yalnız üyelik")

    def test_cozulme_metni_durumdan(self):
        self.durum_yaz({"150": {"d": "duyuruldu", "n": 0, "x": "eski-ad: ping yanıtı yok"}})
        o, d = self.tur(SahteZabbix([sorun(150, 1001, "5", cozuldu=True)]))
        self.assertEqual(d.cagrilar, [("bilgi", "Çözüldü: eski-ad: ping yanıtı yok")])
        self.assertEqual(o["ssh"], 1, "çözülme için host bilgisine gidilmez")


class Ceviri(unittest.TestCase):
    def test_turkcelestirme(self):
        ornek = {
            "Network Generic Device: Unavailable by ICMP ping": "ping yanıtı yok",
            "VMware Hypervisor: Datastore free space is low ([datastore1] free space < 20%)":
                "datastore1 veri deposunda boş alan az (eşik %20)",
            "VMware Guest: [/]: Disk space is critically low": "/ diskinde yer kritik düzeyde az",
            "VMware Guest: VM is not running": "sanal makine çalışmıyor",
            "Docker: Failed to fetch info data (or no data for 30m)": "Docker: bilgi alınamıyor (ya da 30 dakikadır veri yok)",
            "Interface Gi0/1(uplink): Link down": "Gi0/1 arayüzünde bağlantı koptu",
            "Linux: Zabbix agent is not available (for 3m)": "Zabbix ajanına ulaşılamıyor",
            "Nginx: Service is down": "Nginx: servis çalışmıyor",
            "Linux: Load average is too high (per CPU load over 1.5 for 5m)": "sistem yükü çok yüksek",
            "Cert: SSL certificate expires in less than 7 days": "Cert: sertifikanın süresi 7 gün içinde doluyor",
            "Some unknown thing happened": "Some unknown thing happened",
            "Bilinmeyen: tanınmayan iş": "Bilinmeyen: tanınmayan iş",
        }
        for ham, beklenen in ornek.items():
            with self.subTest(ham=ham):
                self.assertEqual(ad.kisa_ad(ham), beklenen)

    def test_metin_kurali(self):
        m = ad.sorun_metni({"ad": "srv\n1"}, "x" * 600)
        self.assertLessEqual(len(m), 400)
        self.assertTrue(m.startswith("srv 1: "))
        self.assertTrue(all(c.isprintable() for c in m))


class Ayar(unittest.TestCase):
    def test_ops_ve_ortam(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        yol = os.path.join(d, "ops.env")
        with open(yol, "w", encoding="utf-8") as f:
            f.write("# yorum\nMAESTRO_ALARM_MUSTERI=\"kapalı\"\nexport MAESTRO_ALARM_DUYUR=1\n")
        ops = ayar.ops_oku(yol)
        self.assertEqual(ad.ayarlar({}, ops), {"duyur": True, "musteri": "kapali"})
        self.assertEqual(ad.ayarlar({"MAESTRO_ALARM_MUSTERI": "tam", "MAESTRO_ALARM_DUYUR": "0"}, ops), {"duyur": False, "musteri": "tam"})
        self.assertEqual(ad.ayarlar({}, {}), {"duyur": True, "musteri": "uyari"})
        self.assertEqual(ad.ayarlar({"MAESTRO_ALARM_MUSTERI": "saçma"}, {}), {"duyur": True, "musteri": "uyari"})
        self.assertEqual(ayar.ops_oku(os.path.join(d, "yok")), {})

    def test_ayar_katmanindan_ve_onek(self):
        ta.yalit(self), ta.ayarla(MAESTRO_ALARM_MUSTERI="tam", MAESTRO_ALARM_DUYUR="0")
        self.assertEqual(ad.ayarlar(), {"duyur": False, "musteri": "tam"})
        for ad_ in ("Müşteriler/Poyraz", "Poyraz", "/x", ""):
            self.assertFalse(ad.musteri_grubu(ad_), "önek boş: müşteri ayrımı yok")
        self.assertEqual(ad.grup_etiketi(["Müşteriler/Poyraz/Ağ"]), "Müşteriler · Poyraz · Ağ")
        ta.ayarla(MAESTRO_ALARM_MUSTERI_ONEKI="Müşteriler")
        self.assertEqual([ad.musteri_grubu(x) for x in ("Müşteriler", "Müşteriler/Poyraz", "Müşterilerimiz/X", "Bizim/Sunucular")], [True, True, False, False])
        self.assertEqual(ad.grup_etiketi(["Müşteriler/Poyraz/Ağ"]), "Poyraz · Ağ")

    def test_zabbix_sunucusu_ayardan(self):
        ta.yalit(self), ta.ayarla()
        with redirect_stderr(io.StringIO()) as h, self.assertRaises(SystemExit):
            zb._ssh("uzak", "girdi", 5)
        self.assertIn("MAESTRO_ZABBIX_SSH", h.getvalue())
        ta.ayarla(MAESTRO_ZABBIX_SSH="proje/srv1-ornek")
        with mock.patch.object(zb.subprocess, "run") as run:
            zb._ssh("uzak", "girdi", 5)
        self.assertEqual(run.call_args[0][0], ["/usr/local/bin/maestro-secret", "ssh", "proje/srv1-ornek", "--", "uzak"],
                         "kasanın kimliği bu süreçte yoktur: yardımcı doğrudan değil, geçitten çağrılır")
        self.assertEqual(run.call_args[1]["input"], "girdi", "belirteç standart girdiden gider")

    def test_cli_yeni_say_yalniz_kuru(self):
        with redirect_stderr(io.StringIO()):
            self.assertEqual(ad.ana(["--yeni-say"]), 2)

    def test_duyur_alt_sureci(self):
        cagri = []

        def calistir(argv, **k):
            cagri.append(argv)
            return subprocess.CompletedProcess(argv, 0, '{"tamam":true,"durum":"sessiz_saat","kimlik":3,"kod":0}\n', "")
        kod, durum = ad.duyur("-5 derece", "uyari", komut="sahte duyur", calistir=calistir)
        self.assertEqual((kod, durum), (0, "sessiz_saat"))
        self.assertEqual(cagri[0], ["sahte", "duyur", "--siddet", "uyari", "--kaynak", "zabbix", "--", "-5 derece"])
        self.assertEqual(ad.duyur("x", "bilgi", komut="/yok/boyle-bir-komut-yok")[0], 127)


class Toplu(unittest.TestCase):
    def setUp(self):
        self.ssh = []
        os.environ["ZBX_TOKEN"] = "sahte-belirtec"
        self.addCleanup(os.environ.pop, "ZBX_TOKEN", None)
        self.eski = zb._ssh
        self.addCleanup(setattr, zb, "_ssh", self.eski)

        def sahte(uzak, girdi, sure):
            self.ssh.append((uzak, girdi, sure))
            satirlar = girdi.split("\n")
            self.assertEqual(satirlar[0], "sahte-belirtec")
            self.assertEqual(satirlar[-1], "", "son gövde de satır sonuyla bitmeli (uzakta read)")
            parca = []
            for g in satirlar[1:-1]:
                ad_ = json.loads(g)["params"]["name"]
                if ad_ == "problem_get":
                    parca.append('data: {"jsonrpc":"2.0","id":1,"result":{"content":[{"type":"text","text":"{\\"results\\":[],\\"count\\":0}"}]}}')
                else:
                    parca.append('{"jsonrpc":"2.0","id":1,"result":{"isError":true,"content":[{"type":"text","text":"yok"}]}}')
            return subprocess.CompletedProcess([], 0, "".join(p + "\n" + zb.TOPLU_AYRAC + "\n" for p in parca), "")
        zb._ssh = sahte

    def test_yazma_araci_reddedilir(self):
        for kotu in ('[["problem_close", {}]]', '[["problem_get", {}], ["maintenance_create", {}]]', '[]', '{}', 'x',
                     '[["problem_get", []]]', '[["../x_get", {}]]', json.dumps([["problem_get", {}]] * 101)):
            with self.subTest(kotu=kotu[:40]):
                with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as c:
                    zb.main(["toplu", kotu])
                self.assertEqual(c.exception.code, 2)
        self.assertEqual(self.ssh, [], "reddedilen toplu çağrıda SSH açılmaz")

    def test_tek_ssh_ve_cozumleme(self):
        out = io.StringIO()
        with redirect_stdout(out):
            zb.main(["toplu", '[["problem_get", {"limit": 1}], {"arac": "host_get", "arg": {}}]'])
        self.assertEqual(len(self.ssh), 1)
        self.assertEqual(self.ssh[0][0], zb.UZAK_TOPLU)
        j = json.loads(out.getvalue())
        self.assertEqual(j[0], {"arac": "problem_get", "sonuc": {"results": [], "count": 0}})
        self.assertEqual(j[1]["arac"], "host_get")
        self.assertIn("araç hata", j[1]["hata"])

    def test_tek_arac_eskisi_gibi(self):
        def sahte(uzak, girdi, sure):
            self.ssh.append(uzak)
            return subprocess.CompletedProcess([], 0, '{"jsonrpc":"2.0","id":1,"result":{"content":[{"type":"text","text":"tamam"}]}}', "")
        zb._ssh = sahte
        out = io.StringIO()
        with redirect_stdout(out):
            zb.main(["problem_get", '{"limit": 1}'])
        self.assertEqual((self.ssh, out.getvalue()), ([zb.UZAK], "tamam\n"))


class SorunListesi(unittest.TestCase):
    """maestro-zabbix sorunlar: tek okumayla açık sorunlar ve sunucu adları (ad, alarm_duyur önbelleğinden)."""
    HOSTLAR = {"tetikler": {"11": "1", "12": "2"}, "hostlar": {"1": {"ad": "Örnek Sunucu", "bakim": False}, "2": {"ad": "Örnek Yedek", "bakim": True}}}

    @staticmethod
    def sorun(tetik, onem, ad_, clock, **k):
        return dict({"eventid": "9" + tetik, "objectid": tetik, "severity": onem, "name": ad_, "clock": str(clock), "suppressed": "0",
                     "acknowledged": "0"}, **k)

    def test_sira_ad_ve_isaretler(self):
        z = {"results": [self.sorun("12", "3", "Disk az", 1000 - 7200), self.sorun("11", "5", "Ping\nyok", 1000 - 120),
                         self.sorun("13", "3", "Yük", 1000 - 200000, acknowledged="1", suppressed="1"), self.sorun("11", "2", "Küçük", 0)]}
        self.assertEqual(zb.sorun_listesi(z, self.HOSTLAR, simdi=1000).split("\n"), [
            "Açık sorun: 4 (Felaket 1, Orta 2, Uyarı 1)",
            "Felaket · Örnek Sunucu · Ping yok · 2 dk önce başladı",
            "Orta · Örnek Yedek · Disk az · 2 sa önce başladı · bakımda",
            "Orta · sunucu bilinmiyor (tetikleyici 13) · Yük · 2 gün önce başladı · bastırılmış · görüldü",
            "Orta altındakiler yazılmadı: maestro-zabbix sorunlar 0"])
        self.assertIn("Uyarı · Örnek Sunucu · Küçük", zb.sorun_listesi(z, self.HOSTLAR, 0, 1000))

    def test_bos_kesik_ve_onbelleksiz(self):
        self.assertEqual(zb.sorun_listesi({"results": []}, {}), "Açık sorun: 0 (yok)")
        self.assertIn("liste kesildi", zb.sorun_listesi({"results": [self.sorun("11", "4", "x", 0)], "truncated": True}, None))

    def test_komut_tek_okuma_yapar(self):
        cagri = []

        def sahte(yontem, parametre=None):
            cagri.append((yontem, parametre["name"]))
            return {"content": [{"type": "text", "text": json.dumps({"results": [self.sorun("11", "4", "Ping yok", int(time.time()))]})}]}
        with tempfile.TemporaryDirectory() as d:
            yol = os.path.join(d, "h.json")
            with open(yol, "w", encoding="utf-8") as f:
                json.dump(self.HOSTLAR, f)
            for dosya, beklenen in ((yol, "Yüksek · Örnek Sunucu"), (yol + ".yok", "Yüksek · sunucu bilinmiyor")):
                out = io.StringIO()
                with mock.patch.object(zb, "cagir", sahte), mock.patch.object(zb, "HOSTLAR", dosya), redirect_stdout(out):
                    zb.main(["sorunlar"])
                self.assertIn(beklenen, out.getvalue())
        self.assertEqual(cagri, [("tools/call", "problem_get")] * 2)
        for kotu in (["sorunlar", "9"], ["sorunlar", "3", "x"], ["sorunlar", "3\n"]):
            with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as c:
                zb.main(kotu)
            self.assertEqual(c.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
