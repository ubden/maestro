# -*- coding: utf-8 -*-
"""Konsolun bilgi alanları (2026-12-13, sunucu/pi/panel/panel.py):
  - "oto" olayının kapsam (dar | genis) ve uzakta (sor | gec) alanları: YALNIZ BİLGİ (konsolun Oto onay ipucu, konsol.js otoIpucu;
    sayfa tarafı oto_ipucu.test.mjs). Karar izin_istegi'nde kalır; bu alanlar karar yoluna girmez.
  - /api/durum'un ortak, kanarya, pi_kodu alanları (kenar çubuğu "Altyapı" listesi; sayfa tarafı altyapi_ek.test.mjs): dosya yok,
    bozuk, eski, düşen denetim, güncel; tarayıcıya ayrıntı / hata metni / yol gitmez; masaya hiçbiri gitmez.

Çalıştırma:  python -m unittest test_panel_arayuz_bilgi -v   (sunucu/posta içinde)
"""
import asyncio
import inspect
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest

BURA = os.path.dirname(os.path.abspath(__file__))
os.environ["MAESTRO_POSTA_KOK"] = BURA
sys.path.insert(0, BURA)
sys.path.insert(0, os.path.join(BURA, "..", "pi", "panel"))
from aiohttp.test_utils import make_mocked_request  # noqa: E402

import panel  # noqa: E402


class OtoBilgiAlanlari(unittest.TestCase):
    def setUp(self):
        self.ayar = {}
        eski = panel.ops_env
        panel.ops_env = lambda: dict(self.ayar)
        self.addCleanup(setattr, panel, "ops_env", eski)
        for ad in ("MAESTRO_OTO_KAPSAM", "MAESTRO_OTO_UZAKTA"):          # ortamdaki değer sınamayı bozmasın
            if ad in os.environ:
                self.addCleanup(os.environ.__setitem__, ad, os.environ.pop(ad))
        o = panel.OTURUM
        self.addCleanup(setattr, o, "oto_bitis", o.oto_bitis)

    def test_her_ayar_birlesimi(self):
        for kapsam, uzakta, beklenen in ((None, None, ("dar", "gec")), ("genis", None, ("genis", "gec")), ("genis", "gec", ("genis", "gec")),
                                         ("genis", "geç", ("genis", "gec")), (" GENIS ", "sor", ("genis", "sor")), ("dar", "gec", ("dar", "gec")),
                                         ("geniş", "x", ("dar", "sor")), ("", "", ("dar", "sor"))):
            self.ayar = {k: v for k, v in (("MAESTRO_OTO_KAPSAM", kapsam), ("MAESTRO_OTO_UZAKTA", uzakta)) if v is not None}
            o = panel.OTURUM.oto_durum()
            self.assertEqual(set(o), {"t", "acik", "kalan", "baslangic", "dakika", "kapsam", "uzakta", "slack"}, self.ayar)
            self.assertEqual((o["t"], o["kapsam"], o["uzakta"]), ("oto",) + beklenen, self.ayar)

    def test_slack_alani_yalniz_kume_kapaliyken(self):
        """`slack: false` → ipucunda "Slack'ten sorulur" cümlesi yok. Küme açıkken olay bu alanı hiç taşımaz (bugünkü olayla aynı)."""
        for kumeler, kapali in (("ortak,slack,s3", False), (" SLACK ", False), ("ortak,s3", True), ("slackx", True), ("", True), (None, True)):
            self.ayar = {} if kumeler is None else {"MAESTRO_KUMELER": kumeler}
            o = panel.OTURUM.oto_durum()
            self.assertEqual({k: v for k, v in o.items() if k == "slack"}, {"slack": False} if kapali else {}, kumeler)
            self.assertEqual(set(o) - {"slack"}, {"t", "acik", "kalan", "baslangic", "dakika", "kapsam", "uzakta"})

    def test_ortam_degiskeni_yedek_ve_acik_kalan_degismedi(self):
        os.environ["MAESTRO_OTO_KAPSAM"] = "genis"
        self.addCleanup(panel.ayar.yenile, True)
        self.addCleanup(os.environ.pop, "MAESTRO_OTO_KAPSAM", None)
        panel.ayar.yenile(True)
        self.assertEqual(panel.OTURUM.oto_durum()["kapsam"], "genis", "ops.env'de yoksa süreç ortamı (ayar katmanı; izin_istegi ile aynı okuma)")
        self.ayar = {"MAESTRO_OTO_KAPSAM": "dar"}
        self.assertEqual(panel.OTURUM.oto_durum()["kapsam"], "dar", "ops.env önce gelir")
        panel.OTURUM.oto_bitis = panel.oto_saati() + 120
        o = panel.OTURUM.oto_durum()
        self.assertTrue(o["acik"])
        self.assertTrue(115 <= o["kalan"] <= 120)
        panel.OTURUM.oto_bitis = 0
        self.assertEqual((panel.OTURUM.oto_durum()["acik"], panel.OTURUM.oto_durum()["kalan"]), (False, 0))

    def test_yalniz_bilgi_karar_yolu_ayni(self):
        """Bilgi işlevi izin_istegi'nin okumasının aynısıdır; izin_istegi onu çağırmaz (karar kendi okumasıyla)."""
        karar = inspect.getsource(panel.Oturum.izin_istegi)
        bilgi = inspect.getsource(panel.oto_kapsam_ayari)
        okuma = 'str(ayar_al("MAESTRO_OTO_KAPSAM")).strip().lower()'
        self.assertIn(okuma + ' == "genis"', karar)
        self.assertIn(okuma, bilgi)
        self.assertIn('return "genis" if v == "genis" else "dar"', bilgi)
        self.assertNotIn("oto_kapsam_ayari", karar)
        self.assertNotIn("oto_durum", karar)


# ---------- Altyapı listesinin üç satırı (2026-12-13): Ortak, Kanarya, Pi kodu ----------
GIZLI = ("GIZLI-AYRINTI-7f3a", "GIZLI-HATA-91c2", "/home/ubden/gizli-yol", "gizli-birim-x.service", "yeni_denetim_GIZLI", "maestro-secret run")


def kanarya_json(denetimler, ts=None):
    return {"son": {"an": "2026-12-13T10:00:00+0300", "ts": time.time() - 30 if ts is None else ts, "ok": all(x["ok"] for x in denetimler),
                    "sure_ms": 900, "denetimler": denetimler},
            "gecmis": [{"ts": 1.0, "ok": False, "dusen": ["slack"], "sure_ms": 5}], "ardisik": {"slack": 2}, "bildirim": {}}


def den(ad, ok, ayrinti="ok"):
    return {"ad": ad, "ok": ok, "sure_ms": 12, "ayrinti": ayrinti}


HEPSI = [den(a, True, "GIZLI-AYRINTI-7f3a " + a) for a in panel.KANARYA_ADLARI]


def fark(sonuc, zaman="2026-12-13T09:00:00+0300", **ek):
    return dict({"zaman": zaman, "komut": "fark", "commit": {"maestro": "a833f17", "ubden-deploys": "1234567"}, "degisen": 0, "sonuc": sonuc}, **ek)


def guncelle_json(calistirmalar, **ek):
    return dict({"taban": {"/home/ubden/gizli-yol": "x"}, "korunan": {}, "incelenen": {},
                 "kurulu_commit": {"maestro": "a833f17c0ffee0000000000000000000000000ab", "ubden-deploys": "1234567"},
                 "bekleyen": [], "calistirmalar": calistirmalar, "bildirim": {}}, **ek)


class AltyapiOzetleri(unittest.TestCase):
    def setUp(self):
        self.dizin = tempfile.mkdtemp(prefix="altyapi-ozet-")
        self.addCleanup(shutil.rmtree, self.dizin, True)
        eski = panel.ALTYAPI_DURUM_DIZINI
        panel.ALTYAPI_DURUM_DIZINI = self.dizin
        self.addCleanup(setattr, panel, "ALTYAPI_DURUM_DIZINI", eski)

    def yaz(self, ad, veri):
        with open(os.path.join(self.dizin, ad), "wb") as f:
            f.write(veri if isinstance(veri, bytes) else json.dumps(veri).encode("utf-8"))

    def test_dosya_yok(self):
        for islev, ad in ((panel.kanarya_ozeti, "kanarya.json"), (panel.guncelle_ozeti, "guncelle.json")):
            self.assertIsNone(panel.altyapi_json_oku(ad))
            self.assertEqual(panel.altyapi_ozet_oku(islev, ad), {"durum": "bilinmiyor"}, ad)
        self.assertEqual(panel.altyapi_yasla({"durum": "bilinmiyor"}, time.time(), eski_sn=1), {"durum": "bilinmiyor"})
        self.assertEqual(panel.altyapi_yasla(None, time.time()), {"durum": "bilinmiyor"})

    def test_bozuk_ya_da_beklenmeyen_yapi(self):
        bozuk = [b"{", b"\xff\xfe\x00", b"[]", b"null", b"5", json.dumps({"son": None}).encode(), json.dumps({"son": {"ts": "x", "denetimler": [den("panel", True)]}}).encode(),
                 json.dumps({"son": {"ts": 5.0, "denetimler": []}}).encode(), json.dumps({"son": {"ts": 5.0, "denetimler": [den("panel", "evet")]}}).encode(),
                 json.dumps({"son": {"ts": 5.0, "denetimler": {"panel": True}}}).encode(), json.dumps({"son": {"ts": True, "denetimler": [den("panel", True)]}}).encode(),
                 json.dumps({"son": {"ts": 5.0, "denetimler": [5]}}).encode()]
        for b in bozuk:
            self.yaz("kanarya.json", b)
            self.assertEqual(panel.altyapi_ozet_oku(panel.kanarya_ozeti, "kanarya.json"), {"durum": "bilinmiyor"}, b)
        for j in ([], {"kurulu_commit": []}, {"calistirmalar": {}}, {"bekleyen": "x"}, {"hata": "metin"}):
            self.yaz("guncelle.json", j)
            self.assertEqual(panel.altyapi_ozet_oku(panel.guncelle_ozeti, "guncelle.json"), {"durum": "bilinmiyor"}, j)
        self.yaz("kanarya.json", kanarya_json(HEPSI))
        eski = panel.ALTYAPI_DOSYA_SINIR
        panel.ALTYAPI_DOSYA_SINIR = 100
        self.addCleanup(setattr, panel, "ALTYAPI_DOSYA_SINIR", eski)
        self.assertEqual(panel.altyapi_ozet_oku(panel.kanarya_ozeti, "kanarya.json"), {"durum": "bilinmiyor"}, "sınırdan büyük dosya okunmaz")

    def test_kanarya_guncel_dusen_eski(self):
        simdi = time.time()
        self.yaz("kanarya.json", kanarya_json(HEPSI, ts=simdi - 130))
        o = panel.altyapi_yasla(panel.altyapi_ozet_oku(panel.kanarya_ozeti, "kanarya.json"), simdi, eski_sn=panel.KANARYA_ESKI_SN)
        self.assertEqual(o, {"durum": "tamam", "gecen": 11, "toplam": 11, "dusen": [], "atlanan": 0, "yas_sn": 130})
        dusen = HEPSI[:8] + [den("slack", False, "GIZLI-AYRINTI-7f3a maestro-secret run /home/ubden/gizli-yol"), den("yeni_denetim_GIZLI", False, "GIZLI-HATA-91c2"),
                             den("slack", False), {"ok": False, "ayrinti": "x"}, {"ad": ["liste"], "ok": False}]
        self.yaz("kanarya.json", kanarya_json(dusen, ts=simdi - 30))
        o = panel.altyapi_yasla(panel.altyapi_ozet_oku(panel.kanarya_ozeti, "kanarya.json"), simdi, eski_sn=panel.KANARYA_ESKI_SN)
        self.assertEqual(o, {"durum": "dusen", "gecen": 8, "toplam": 13, "dusen": ["Slack dinleyicisi", "bilinmeyen denetim"], "atlanan": 0, "yas_sn": 30},
                         "ad yalnız sabit sözlükten; kapalı kümede olmayan ya da adsız denetim 'bilinmeyen denetim'; aynı ad bir kez")
        self.yaz("kanarya.json", kanarya_json(HEPSI, ts=simdi - 2000))
        o = panel.altyapi_yasla(panel.altyapi_ozet_oku(panel.kanarya_ozeti, "kanarya.json"), simdi, eski_sn=panel.KANARYA_ESKI_SN)
        self.assertEqual((o["durum"], o["yas_sn"]), ("eski", 2000), "zamanlayıcı durmuşsa eski")
        self.yaz("kanarya.json", kanarya_json(HEPSI, ts=simdi + 50))
        self.assertEqual(panel.altyapi_yasla(panel.altyapi_ozet_oku(panel.kanarya_ozeti, "kanarya.json"), simdi)["yas_sn"], 0, "saat kayması: eksi yaş yok")

    def test_kanarya_atlanan_dusen_sayilmaz(self):
        """kanarya.py'nin tur bütçesi: süre yetmediği için atlanan denetim {"ok": False, "atlandi": True}. Düşen listesine girmez, "atlanan"
        sayısına girer; yalnız atlanan varsa durum "atlandi". Eski dosya (alan yok) ve bool olmayan atlandi aynen düşen sayılır."""
        simdi = time.time()

        def ozet(denetimler, ts=simdi - 30):
            self.yaz("kanarya.json", kanarya_json(denetimler, ts=ts))
            return panel.altyapi_yasla(panel.altyapi_ozet_oku(panel.kanarya_ozeti, "kanarya.json"), simdi, eski_sn=panel.KANARYA_ESKI_SN)

        def atl(ad):
            return dict(den(ad, False, "atlandı: tur süresi doldu GIZLI-AYRINTI-7f3a"), atlandi=True)
        self.assertEqual(ozet(HEPSI[:9] + [atl("ortak"), atl("engine")]),
                         {"durum": "atlandi", "gecen": 9, "toplam": 11, "dusen": [], "atlanan": 2, "yas_sn": 30}, "yalnız atlanan")
        self.assertEqual(ozet(HEPSI[:8] + [den("slack", False), atl("ortak"), atl("engine")]),
                         {"durum": "dusen", "gecen": 8, "toplam": 11, "dusen": ["Slack dinleyicisi"], "atlanan": 2, "yas_sn": 30}, "düşen + atlanan")
        self.assertEqual(ozet(HEPSI[:10] + [den("engine", False)]),
                         {"durum": "dusen", "gecen": 10, "toplam": 11, "dusen": ["Engine bağlantısı"], "atlanan": 0, "yas_sn": 30},
                         "eski biçimli dosya (atlandi alanı yok)")
        for deger in ("true", 1, None, [True], {"x": 1}):
            self.assertEqual(ozet(HEPSI[:10] + [dict(den("engine", False), atlandi=deger)]),
                             {"durum": "dusen", "gecen": 10, "toplam": 11, "dusen": ["Engine bağlantısı"], "atlanan": 0, "yas_sn": 30},
                             "atlandi bool değil: yok sayılır (%r)" % (deger,))
        self.assertEqual(ozet(HEPSI[:10] + [dict(den("engine", True), atlandi=True)])["durum"], "tamam", "geçen satır atlanan sayılmaz")
        o = ozet(HEPSI[:9] + [atl("ortak"), atl("engine")], ts=simdi - 2000)
        self.assertEqual((o["durum"], o["atlanan"]), ("eski", 2), "zamanlayıcı durmuşsa atlanan tur da eski")

    def test_kanarya_adlari_kanarya_ile_ayni(self):
        sys.path.insert(0, os.path.join(BURA, "..", "pi", "lib"))
        self.addCleanup(sys.path.remove, os.path.join(BURA, "..", "pi", "lib"))
        import kanarya
        self.assertEqual(panel.KANARYA_ADLARI, kanarya.AD, "kapalı küme kanarya.AD ile aynı kalmalı")
        self.assertEqual(panel.ORTAK_OLAY_ESKI_SN, kanarya.OLAY_ESIK_SN)

    def test_guncelle(self):
        simdi = time.time()
        z = time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime(simdi - 3600))
        tablo = [
            ("son fark yok", [fark("fark_yok", z)], "guncel"),
            ("depoda yeni", [fark("fark_var", z, farkli=2, eksik=0, korunan=1)], "yeni_var"),
            ("eksik de yeni sayılır", [fark("fark_var", z, eksik=1)], "yeni_var"),
            ("yalnız Pi'de değişmiş / korunan", [fark("fark_var", z, korunan=2, pi_degismis=0)], "pi_farkli"),
            ("yalnız bekleyen yüzünden fark_var", [fark("fark_var", z)], "guncel"),
            # Ş1(b): hedefli fark hedefleri yazılmadan düşebilir ({"komut": "fark", "sonuc": "hata"}); komut_durum gibi yalnız fark_var /
            # fark_yok sayılır, ondan önceki geçerli fark bulunur
            ("hedefsiz görünen hata kaydı yok sayılır", [fark("fark_yok", z), fark("hata", z, hata="GIZLI-HATA-91c2 /home/ubden/gizli-yol maestro-secret run")],
             "guncel"),
            ("yalnız hata kaydı: fark yok", [fark("hata", z)], None),
            ("hedefli fark ve başka komut sayılmaz", [fark("fark_var", z, farkli=3), fark("fark_yok", z, hedefler=["/home/ubden/gizli-yol"]),
                                                      {"zaman": z, "komut": "uygula", "sonuc": "hata", "hata": "GIZLI-HATA-91c2"}], "yeni_var"),
            ("hiç fark yok", [{"zaman": z, "komut": "uygula", "sonuc": "tamam"}], None),
            # Ş1(a): fark'tan sonra dosya kuran başarılı çalıştırma (guncelle.py: tamam / bekliyor / atlandi, degisen > 0) eski sonucu düşürür
            ("uygula sonrası eski 'depoda yeni var' gösterilmez", [fark("fark_var", z, farkli=2), {"zaman": z, "komut": "uygula", "sonuc": "tamam", "degisen": 3}], None),
            ("kur, yeniden başlatma bekliyor", [fark("fark_var", z, farkli=1), {"zaman": z, "komut": "kur", "sonuc": "bekliyor", "degisen": 1}], None),
            ("geri-al", [fark("fark_yok", z), {"zaman": z, "komut": "geri-al", "sonuc": "tamam", "degisen": 2}], None),
            ("uygula, bir kısmı atlanarak kurdu", [fark("fark_var", z, farkli=2, bilinmeyen=1), {"zaman": z, "komut": "uygula", "sonuc": "atlandi", "degisen": 1}], None),
            ("yeniden-baslat ertelenen dosyaları kurdu", [fark("fark_var", z, farkli=1), {"zaman": z, "komut": "yeniden-baslat", "sonuc": "tamam", "degisen": 1}], None),
            ("dosya kurmayan ya da başarısız çalıştırma fark'ı düşürmez", [fark("fark_var", z, farkli=2),
                                                                         {"zaman": z, "komut": "uygula", "sonuc": "fark_yok", "degisen": 0},
                                                                         {"zaman": z, "komut": "uygula", "sonuc": "atlandi", "degisen": 0},
                                                                         {"zaman": z, "komut": "uygula", "sonuc": "geri_alindi", "degisen": 2},
                                                                         {"zaman": z, "komut": "uygula", "sonuc": "hata_sagliksiz", "degisen": 2},
                                                                         {"zaman": z, "komut": "geri-al", "sonuc": "eksik", "degisen": 2},
                                                                         {"zaman": z, "komut": "uygula", "sonuc": "tamam", "degisen": "3"},
                                                                         {"zaman": z, "komut": "koru", "sonuc": "tamam"}], "yeni_var"),
            ("kurulumdan sonraki yeni fark gösterilir", [fark("fark_var", z, farkli=2), {"zaman": z, "komut": "uygula", "sonuc": "tamam", "degisen": 3},
                                                         fark("fark_yok", z)], "guncel"),
        ]
        for ad, cal, beklenen in tablo:
            o = panel.altyapi_yasla(panel.guncelle_ozeti(guncelle_json(cal)), simdi, kaynak="fark_ts", hedef="fark_yas_sn")
            self.assertEqual((o["durum"], o["commit"], o["fark"], o["bekleyen"], o["hata_isareti"]), ("tamam", "a833f17", beklenen, False, False), ad)
            self.assertEqual(o.get("fark_yas_sn"), 3600 if beklenen else None, ad)
        o = panel.guncelle_ozeti(guncelle_json([], bekleyen=[{"calistirma": "z", "birimler": ["gizli-birim-x.service"], "reload": [], "zaman": z}],
                                               hata={"zaman": z, "neden": "GIZLI-HATA-91c2"}))
        self.assertEqual((o["bekleyen"], o["hata_isareti"], o["fark"]), (True, True, None))
        for c in ("<b>a833f17</b>", "A833F17", "a83", 5, None):
            self.assertIsNone(panel.guncelle_ozeti(guncelle_json([], kurulu_commit={"maestro": c}))["commit"], c)
        self.assertEqual(panel.guncelle_ozeti({})["durum"], "tamam", "boş durum (ilk çalıştırma) okunur; satır 'fark bakılmadı' der")
        self.assertIsNone(panel.guncelle_ozeti(guncelle_json([fark("fark_yok", "dün")]))["fark_ts"], "bozuk zaman: yaş yok")

    def test_ortak_ozeti(self):
        m = 1000.0
        T = [({"son_basari_m": None, "son_hata": None}, {"durum": "bilinmiyor"}),
             ({"son_basari_m": None, "son_hata": "GIZLI-HATA-91c2"}, {"durum": "ulasilamiyor"}),
             ({"son_basari_m": m - 20, "son_hata": None}, {"durum": "tamam", "yas_sn": 20}),
             ({"son_basari_m": m - 400, "son_hata": None}, {"durum": "eski", "yas_sn": 400}),
             ({"son_basari_m": m - 400, "son_hata": "OrtakHatasi"}, {"durum": "ulasilamiyor", "yas_sn": 400}),
             # Ö2: tek düşen çekim, son başarı ORTAK_OLAY_ESKI_SN içindeyken satırı kırmızıya çevirmez
             ({"son_basari_m": m - 20, "son_hata": "OrtakHatasi"}, {"durum": "tamam", "yas_sn": 20}),
             ({"son_basari_m": m - 300, "son_hata": "OrtakHatasi"}, {"durum": "tamam", "yas_sn": 300}),
             ({"son_basari_m": m - 301, "son_hata": "OrtakHatasi"}, {"durum": "ulasilamiyor", "yas_sn": 301})]
        for e, beklenen in T:
            self.assertEqual(panel.ortak_ozeti(e, m), beklenen, e)


class AltyapiDosyaOkuma(unittest.TestCase):
    """Ş2: yalnız düz dosya; adlı boru ve aygıt beklemeden, simgesel bağ izlenmeden reddedilir; dosya tanıtıcısı her yolda kapanır."""

    def setUp(self):
        if os.name == "nt" or not hasattr(os, "mkfifo") or not os.path.isdir("/proc/self/fd"):
            self.skipTest("adlı boru, simgesel bağ ve /proc/self/fd Linux ister")
        self.dizin = tempfile.mkdtemp(prefix="altyapi-dosya-")
        self.addCleanup(shutil.rmtree, self.dizin, True)
        self.addCleanup(setattr, panel, "ALTYAPI_DURUM_DIZINI", panel.ALTYAPI_DURUM_DIZINI)
        panel.ALTYAPI_DURUM_DIZINI = self.dizin

    def suresiz_oku(self, ad, sure=3.0):
        """Asılırsa sınama da asılmasın: ayrı iş parçacığında, kısa zaman sınırıyla."""
        sonuc = []
        t = threading.Thread(target=lambda: sonuc.append(panel.altyapi_json_oku(ad)), daemon=True)
        t0 = time.monotonic()
        t.start()
        t.join(sure)
        self.assertFalse(t.is_alive(), "%s okunurken asıldı" % ad)
        self.assertLess(time.monotonic() - t0, 1.0, ad)
        return sonuc[0]

    def test_adli_boru_ve_aygit_beklemeden_reddedilir(self):
        os.mkfifo(os.path.join(self.dizin, "kanarya.json"))
        self.assertIsNone(self.suresiz_oku("kanarya.json"))
        self.assertEqual(panel.altyapi_ozet_oku(panel.kanarya_ozeti, "kanarya.json"), {"durum": "bilinmiyor"})
        if os.path.exists("/dev/zero"):                 # boyutu 0 görünen sınırsız aygıt
            panel.ALTYAPI_DURUM_DIZINI = "/dev"
            self.assertIsNone(self.suresiz_oku("zero"))

    def test_simgesel_bag_izlenmez_duz_dosya_okunur(self):
        gercek = os.path.join(self.dizin, "gercek.json")
        with open(gercek, "w", encoding="utf-8") as f:
            json.dump(kanarya_json(HEPSI), f)
        os.symlink(gercek, os.path.join(self.dizin, "kanarya.json"))
        self.assertIsNone(self.suresiz_oku("kanarya.json"), "simgesel bağ")
        self.assertEqual(panel.altyapi_ozet_oku(panel.kanarya_ozeti, "gercek.json")["durum"], "tamam", "geçerli düz dosya özetlenir")

    def test_sinir_ve_tanitici(self):
        yol = os.path.join(self.dizin, "kanarya.json")
        veri = json.dumps(kanarya_json(HEPSI)).encode("utf-8")
        with open(yol, "wb") as f:
            f.write(veri)
        self.addCleanup(setattr, panel, "ALTYAPI_DOSYA_SINIR", panel.ALTYAPI_DOSYA_SINIR)
        panel.ALTYAPI_DOSYA_SINIR = len(veri)
        self.assertIsInstance(panel.altyapi_json_oku("kanarya.json"), dict, "tam sınırda okunur")
        panel.ALTYAPI_DOSYA_SINIR = len(veri) - 1
        self.assertIsNone(panel.altyapi_json_oku("kanarya.json"), "sınırdan büyük düz dosya")
        panel.ALTYAPI_DOSYA_SINIR = 4 << 20
        os.mkfifo(os.path.join(self.dizin, "boru.json"))
        with open(os.path.join(self.dizin, "bozuk.json"), "wb") as f:
            f.write(b"{bozuk")
        once = len(os.listdir("/proc/self/fd"))
        for _ in range(20):
            for ad in ("kanarya.json", "boru.json", "bozuk.json", "yok.json"):
                panel.altyapi_json_oku(ad)
            panel.ALTYAPI_DOSYA_SINIR = 10
            panel.altyapi_json_oku("kanarya.json")
            panel.ALTYAPI_DOSYA_SINIR = 4 << 20
        self.assertEqual(len(os.listdir("/proc/self/fd")), once, "dosya tanıtıcısı her yolda kapanır")


class AltyapiDurumUcu(unittest.IsolatedAsyncioTestCase):
    if os.name == "nt":
        loop_factory = asyncio.SelectorEventLoop

    async def asyncSetUp(self):
        if not os.path.exists("/proc/meminfo"):
            self.skipTest("durum() /proc ister (Pi ya da Linux)")
        self.dizin = tempfile.mkdtemp(prefix="altyapi-uc-")
        self.addCleanup(shutil.rmtree, self.dizin, True)
        self.ayar = {"MAESTRO_KUMELER": "ortak,slack,s3"}
        for ad, deger in (("ALTYAPI_DURUM_DIZINI", self.dizin), ("sh", lambda *k, **kw: "active" if "is-active" in k else ""),
                          ("ops_env", lambda: dict(self.ayar))):
            self.addCleanup(setattr, panel, ad, getattr(panel, ad))
            setattr(panel, ad, deger)
        for b in (panel._DURUM, panel._DURUM_YAVAS):
            self.addCleanup(b.update, dict(b))
        panel._DURUM.update(an=0.0, veri=None, sozu=None, isl=None)
        panel._DURUM_YAVAS.update(an=0.0, veri=None)
        eski = dict(panel.ENGINE_OLAY)
        self.addCleanup(lambda: (panel.ENGINE_OLAY.clear(), panel.ENGINE_OLAY.update(eski)))
        panel.ENGINE_OLAY.update(son_basari=time.time() - 400, son_basari_m=time.monotonic() - 400, son_hata="GIZLI-HATA-91c2")
        with open(os.path.join(self.dizin, "kanarya.json"), "w", encoding="utf-8") as f:
            json.dump(kanarya_json(HEPSI[:9] + [den("slack", False, "GIZLI-AYRINTI-7f3a maestro-secret run /home/ubden/gizli-yol"),
                                                den("yeni_denetim_GIZLI", False, "GIZLI-HATA-91c2")]), f)
        with open(os.path.join(self.dizin, "guncelle.json"), "w", encoding="utf-8") as f:
            json.dump(guncelle_json([fark("hata", hata="GIZLI-HATA-91c2 /home/ubden/gizli-yol")],
                                    bekleyen=[{"calistirma": "z", "birimler": ["gizli-birim-x.service"], "reload": [], "zaman": "z"}]), f)

    async def iste(self, masa=False):
        r = make_mocked_request("GET", "/api/durum")
        if masa:
            r["masa"] = object()
        y = await panel.api_durum(r)
        return y.body.decode("utf-8") if isinstance(y.body, bytes) else y.text

    async def test_konsola_ozet_gider_ayrinti_gitmez(self):
        metin = await self.iste()
        j = json.loads(metin)
        self.assertEqual(j["kanarya"]["durum"], "dusen")
        self.assertEqual((j["kanarya"]["gecen"], j["kanarya"]["toplam"], j["kanarya"]["dusen"]), (9, 11, ["Slack dinleyicisi", "bilinmeyen denetim"]))
        self.assertLessEqual(j["kanarya"]["yas_sn"], 40)
        self.assertEqual(j["pi_kodu"], {"durum": "tamam", "commit": "a833f17", "fark": None, "bekleyen": True, "hata_isareti": False},
                         "hata sonuçlu fark kaydı son tam fark sayılmaz (Ş1b)")
        self.assertEqual((j["ortak"]["durum"], 398 <= j["ortak"]["yas_sn"] <= 405), ("ulasilamiyor", True))
        for g in GIZLI + ("ayrinti", "\"hata\":", "birimler", "gecmis", "ardisik"):
            self.assertNotIn(g, metin, "tarayıcıya giden yanıtta: " + g)
        for anahtar in ("kanarya", "pi_kodu", "ortak"):
            self.assertNotIn("ts", j[anahtar], "zaman damgası yaşa çevrilir")

    async def test_ortak_kumesi_kapaliysa_ariza_degil(self):
        """Bağlanacak Ortak yokken olay çekimi hiç başarı yazmaz: satır "ulaşılamıyor" değil "kapali" (konsolda soluk, uyarı sayılmaz)."""
        self.ayar = {}
        panel.ENGINE_OLAY.update(son_basari=None, son_basari_m=None, son_hata=panel.ORTAK_YOK)
        self.assertEqual(json.loads(await self.iste())["ortak"], {"durum": "kapali"})
        self.ayar = {"MAESTRO_KUMELER": "ortak"}                             # küme açık, adres ya da servis yok: arıza
        self.assertEqual(json.loads(await self.iste())["ortak"], {"durum": "ulasilamiyor"})

    async def test_masaya_gitmez(self):
        j = json.loads(await self.iste(masa=True))
        for anahtar in ("kanarya", "pi_kodu", "ortak"):
            self.assertNotIn(anahtar, j, "masa penceresine: " + anahtar)
        self.assertIn("orkestra", j)
        j2 = json.loads(await self.iste())
        self.assertTrue({"kanarya", "pi_kodu", "ortak", "surum"} <= set(j2), "masa isteği belleği bozmaz: konsol yine alır")

    async def test_dosyalar_yoksa_bilinmiyor_ve_yavas_blokta(self):
        os.remove(os.path.join(self.dizin, "kanarya.json"))
        with open(os.path.join(self.dizin, "guncelle.json"), "w", encoding="utf-8") as f:
            f.write("{bozuk")
        j = json.loads(await self.iste())
        self.assertEqual((j["kanarya"], j["pi_kodu"]), ({"durum": "bilinmiyor"}, {"durum": "bilinmiyor"}))
        with open(os.path.join(self.dizin, "kanarya.json"), "w", encoding="utf-8") as f:
            json.dump(kanarya_json(HEPSI), f)
        panel._DURUM["an"] -= panel.DURUM_OMRU + 0.1
        self.assertEqual(json.loads(await self.iste())["kanarya"], {"durum": "bilinmiyor"}, "dosya DURUM_YAVAS_OMRU içinde yeniden okunmaz")
        panel._DURUM_YAVAS["an"] -= panel.DURUM_YAVAS_OMRU + 0.1
        panel._DURUM["an"] -= panel.DURUM_OMRU + 0.1
        self.assertEqual(json.loads(await self.iste())["kanarya"]["durum"], "tamam")
        k = inspect.getsource(panel.durum)
        self.assertLess(k.index("DURUM_YAVAS_OMRU"), k.index('altyapi_ozet_oku(kanarya_ozeti'), "dosyalar seyrek dalda okunur")


if __name__ == "__main__":
    unittest.main()
