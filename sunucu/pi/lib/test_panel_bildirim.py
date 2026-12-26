# -*- coding: utf-8 -*-
"""Panel (panel/panel.py) Aşama 1 parçaları (2026-12-11): bağlama göre kanal (bildirim_kanali, pc_basinda, gece_mi) ve Engine → Maestro olay
çekmesi (engine_olay_bir: başlangıç imleci, yeni olaylar sırayla, imleç kalıcı, 404'te sessiz bekleme, olay metni). Ağ, ses ve push sahtedir.
panel.py'nin bağımlılıkları (aiohttp …) yoksa sınama atlanır; Pi'de panelin sanal ortamıyla çalıştırılır:

  ~/maestro-panel/venv/bin/python -m unittest test_panel_bildirim -v   (MAESTRO_PANEL_DIZIN=~/maestro-panel, sunucu/pi/lib içinde)
"""
import asyncio
import importlib.util
import os
import sys
import tempfile
import time
import unittest

BURA = os.path.dirname(os.path.abspath(__file__))
PANEL = os.path.join(os.environ.get("MAESTRO_PANEL_DIZIN") or os.path.join(BURA, "..", "panel"), "panel.py")

try:
    sys.path.insert(0, os.path.dirname(PANEL))
    _spec = importlib.util.spec_from_file_location("panel_sinama", PANEL)
    pn = importlib.util.module_from_spec(_spec)
    _spec.loader.exec_module(pn)
except Exception as _h:                                  # noqa: BLE001 - bağımlılık yok: atla
    pn, NEDEN = None, "%s: %s" % (type(_h).__name__, _h)
else:
    NEDEN = ""

GUNDUZ = time.mktime((2026, 12, 11, 14, 0, 0, 0, 0, -1))
GECE = time.mktime((2026, 12, 11, 2, 0, 0, 0, 0, -1))


@unittest.skipIf(pn is None, "panel yüklenemedi (%s)" % NEDEN)
class Kanal(unittest.TestCase):
    def test_gece_ve_acil(self):
        self.assertTrue(pn.gece_mi(GECE, (23, 8)))
        self.assertFalse(pn.gece_mi(GUNDUZ, (23, 8)))
        self.assertFalse(pn.gece_mi(GECE, ()))                     # "kapali": sessiz saat yok
        orijinal = pn.gece_mi
        try:
            pn.gece_mi = lambda an=None, aralik=None: True
            self.assertEqual(pn.bildirim_kanali(False, gorunen=True, pc=True), "sessiz")       # gece: acil olmayan hiçbir yere
            self.assertEqual(pn.bildirim_kanali(True, gorunen=False, pc=False), "telefon")     # gece acil: telefona
            pn.gece_mi = lambda an=None, aralik=None: False
            self.assertEqual(pn.bildirim_kanali(False, gorunen=True, pc=False), "yerel")
            self.assertEqual(pn.bildirim_kanali(False, gorunen=False, pc=True), "yerel")
            self.assertEqual(pn.bildirim_kanali(False, gorunen=False, pc=False), "telefon")
        finally:
            pn.gece_mi = orijinal

    def test_pc_basinda(self):
        pc = {"id": "aj_1", "ad": "Ana PC", "cevrimici": True, "bilgi": {"os": "windows", "kilitli": False, "son_girdi_sn": 40}}
        self.assertTrue(pn.pc_basinda([pc], esik=300))
        self.assertFalse(pn.pc_basinda([dict(pc, bilgi=dict(pc["bilgi"], son_girdi_sn=900))], esik=300))
        self.assertFalse(pn.pc_basinda([dict(pc, bilgi=dict(pc["bilgi"], kilitli=True))], esik=300))
        self.assertFalse(pn.pc_basinda([dict(pc, cevrimici=False)], esik=300))
        eski = {"id": "aj_1", "ad": "Ana PC", "cevrimici": True, "bilgi": {"os": "windows", "kilitli": False}}
        self.assertFalse(pn.pc_basinda([eski], esik=300), "ajan son girdiyi bildirmiyorsa kilitsiz PC başında sayılmaz")
        self.assertFalse(pn.pc_basinda([pc], esik=0))
        # 0.7.23: yalnız sahibin PC'si (MAESTRO_PC_BASINDA_AJAN, varsayılan "Ana PC"); sunucu ve başkasının PC'si sayılmaz
        for ad in ("Server Bir (Poyraz)", "Busra'nın PC"):
            self.assertFalse(pn.pc_basinda([dict(pc, ad=ad)], esik=300), ad)
        self.assertTrue(pn.pc_basinda([dict(pc, ad="ANA pc")], esik=300), "ad düzlenerek karşılaştırılır")
        self.assertTrue(pn.pc_durumu([dict(pc, ad="Ofis PC")], esik=300, ajanlar={"ofis pc"})[0])

    def test_son_girdi_mutlak_an(self):            # 0.7.23: merkez bilgi.son_girdi (RFC 3339) verir; yaş karar anında hesaplanır
        an = time.time()
        iso = lambda t: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))
        pc = {"id": "aj_1", "ad": "Ana PC", "cevrimici": True, "bilgi": {"os": "windows", "kilitli": False, "son_girdi": iso(an - 60), "son_girdi_sn": 1}}
        self.assertAlmostEqual(pn.son_girdi_yasi(pc, an), 60, delta=1.5)
        self.assertTrue(pn.pc_basinda([pc], an=an, esik=300))
        self.assertFalse(pn.pc_basinda([pc], an=an + 600, esik=300), "mutlak an eskidikçe başında sayılmaz (önbellekteki son_girdi_sn değil)")
        tamam, neden = pn.pc_durumu([pc], an=an, esik=300)
        self.assertTrue(tamam)
        self.assertIn("Ana PC: son girdi 60 sn önce", neden)
        self.assertIn("son girdi yok", pn.pc_durumu([{"ad": "Ana PC", "cevrimici": True, "bilgi": {"os": "windows"}}], esik=300)[1])
        self.assertIn("kilitli", pn.pc_durumu([dict(pc, bilgi=dict(pc["bilgi"], kilitli=True))], esik=300)[1])
        eski = {"cevrimici": True, "bilgi": {"os": "windows", "son_girdi_sn": 10}}   # yalnız _sn: listenin yaşı eklenir
        self.assertAlmostEqual(pn.son_girdi_yasi(eski, an, liste_zamani=an - 30), 40, delta=0.5)
        self.assertIsNone(pn.son_girdi_yasi({"bilgi": {"os": "windows", "son_girdi": "bozuk"}}, an))

    def test_karar_gunluge_ve_gerekce(self):
        orijinal = (pn.gece_mi, pn.gorunen_var)
        pc = {"id": "aj_1", "ad": "Ana PC", "cevrimici": True, "bilgi": {"os": "windows", "kilitli": False, "son_girdi_sn": 5}}
        try:
            pn.gece_mi = lambda an=None, aralik=None: False
            pn.gorunen_var = lambda: False
            pn.AG["zaman"] = time.time()
            with self.assertLogs(pn.GUNLUK, "INFO") as g:
                self.assertEqual(asyncio.run(pn.bildirim_kanali_karar(False, liste=[pc], kaynak="sinama"))[0], "yerel")
                k, neden = asyncio.run(pn.bildirim_kanali_karar(False, liste=[dict(pc, bilgi=dict(pc["bilgi"], son_girdi_sn=4000))], kaynak="sinama"))
            self.assertEqual(k, "telefon")
            self.assertIn("4000 sn", neden)
            self.assertTrue(any("kanal kararı: sinama → yerel" in m for m in g.output))
        finally:
            pn.gece_mi, pn.gorunen_var = orijinal


@unittest.skipIf(pn is None, "panel yüklenemedi (%s)" % NEDEN)
class ZamanliTur(unittest.TestCase):
    def test_api_yedeginde_atlanir(self):
        self.assertTrue(pn.zamanli_tur_atlanir("api"))
        self.assertIsNone(pn.zamanli_tur_atlanir("abonelik"))


@unittest.skipIf(pn is None, "panel yüklenemedi (%s)" % NEDEN)
class EngineOlay(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.yol = os.path.join(self.d, "imlec.json")
        pn.ENGINE_OLAY.update(son=None, yok=False, hata=0, bildirilen=0)
        self.giden, self.bildirilen = [], []

    def istek(self, yanit):
        async def f(yontem, yol, sure=25):
            self.giden.append(yol)
            if isinstance(yanit, Exception):
                raise yanit
            return yanit
        return f

    async def bildirici(self, o):
        self.bildirilen.append(o["id"])

    def bir(self, yanit):
        return asyncio.run(pn.engine_olay_bir(self.istek(yanit), self.bildirici, self.yol))

    def test_baslangic_sonra_yeni_olaylar(self):
        self.assertEqual(self.bir({"tamam": True, "son": 41, "olaylar": []}), "baslangic")
        self.assertIn("son=0", self.giden[-1])
        self.assertEqual(pn.engine_olay_imlec_oku(self.yol), 41)
        pn.ENGINE_OLAY["son"] = None                     # panel yeniden başladı: imleç dosyadan
        o = [{"id": 43, "tur": "gorev_bitti"}, {"id": 42, "tur": "gorev_engellendi"}, {"id": 40, "tur": "gorev_bitti"}]
        self.assertEqual(self.bir({"tamam": True, "son": 43, "olaylar": o}), "tamam:2")
        self.assertIn("son=41", self.giden[-1])
        self.assertEqual(self.bildirilen, [42, 43], "eski olay atlanır, yeniler sırayla")
        self.assertEqual(pn.engine_olay_imlec_oku(self.yol), 43)
        self.assertEqual(self.bir({"tamam": True, "son": 43, "olaylar": []}), "tamam:0")
        self.assertEqual(self.bildirilen, [42, 43])

    def test_uc_yoksa_sessiz(self):
        self.assertEqual(self.bir(pn.OrtakHatasi("bilinmeyen konsol ucu", 404)), "yok")
        self.assertTrue(pn.ENGINE_OLAY["yok"])
        self.assertEqual(self.bir(pn.OrtakHatasi("ulaşılamadı", 502, False)), "hata")
        self.assertIsNone(pn.engine_olay_imlec_oku(self.yol))

    def test_metin(self):
        soz, satir, acil = pn.engine_olay_metni({"tur": "gorev_bitti", "gorunen": "Harun Sezer", "baslik": "Fragman  taslağı", "tanitici": "UBD-901"})
        self.assertEqual(soz, "Harun bitirdi: Fragman taslağı")
        self.assertIn("(UBD-901)", satir)
        self.assertFalse(acil)
        self.assertTrue(pn.engine_olay_metni({"tur": "gorev_engellendi", "ajan": "irmak"})[2])
        self.assertTrue(pn.engine_olay_metni({"tur": "onay_bekliyor", "ajan": "irmak", "baslik": "x"})[2])

    def test_beceri_olay_metni(self):                 # Ortak 0.5.12: beceri olayının satırını Ortak verir; kart acil, aday / yayın değil
        soz, satir, acil = pn.engine_olay_metni({"tur": "beceri_kart", "tanitici": "B-3", "metin": "Beceri önerisi kartı onayını bekliyor: altyapi-ozet v1 (O-9)"})
        self.assertTrue(acil)
        self.assertEqual(soz, "Beceri önerisi kartı onayını bekliyor: altyapi-ozet v1 (O-9)")
        self.assertIn("(B-3)", satir)
        self.assertFalse(pn.engine_olay_metni({"tur": "beceri_aday", "tanitici": "A-1", "metin": "Beceri adayı"})[2])

    def test_beceri_pi_kopyasi_belirtec_yoksa_dosya_yazmaz(self):
        async def istek(yontem, yol, govde=None, sure=25):
            self.assertEqual((yontem, yol), ("POST", "/api/v1/konsol/beceri/4/yayin-belirteci"))
            return {"tamam": True, "belirtec": "kisa"}
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(asyncio.run(pn.beceri_pi_kopya({"tanitici": "B-4"}, istek, d)), "hata:belirtec")
            self.assertEqual(os.listdir(d), [])
        self.assertEqual(asyncio.run(pn.beceri_pi_kopya({"tanitici": "UBD-4"}, istek)), "hata:kimlik")


@unittest.skipIf(pn is None, "panel yüklenemedi (%s)" % NEDEN)
class BeceriRevize(unittest.TestCase):
    """Ortak 0.5.14: beceri_revize olayı → bekleyen kayıt; hesap sınırdaysa tur açılmaz; açıksa sessiz Maestro turu (beceri bayraklı); Ortak'ta sürüm
    revize_maestro'dan çıkınca kayıt silinir; deneme sınırı."""
    OLAY = {"id": 1201, "tur": "beceri_revize", "tanitici": "B-8", "baslik": "altyapi-ozet v7", "ajan": "gokhan",
            "metin": "altyapi-ozet: inceleme değişiklik istedi, Maestro düzeltiyor — tur 1/3 · B-8 v7 · 1 önemli, 2 küçük · inceleme https://x/UBD-902"}

    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.yol = os.path.join(self.d, "beceri-revize.json")
        self.konan, self.asama, self.sorulan = [], "revize_maestro", []
        pn.OTURUM.son_kullanici_turu = None          # sınamalar panelin gerçek açılış anına bağlı kalmasın (açılış: test_panel_acilisi_…)
        self.addCleanup(setattr, pn.OTURUM, "son_kullanici_turu", None)
        self.addCleanup(pn.OTURUM.son_turlar.clear)
        pn.BECERI_REVIZE["konusma"] = False
        self.addCleanup(pn.BECERI_REVIZE.__setitem__, "konusma", False)

    async def istek(self, yontem, yol, sure=25):
        self.sorulan.append(yol)
        return {"id": 8, "asama": self.asama}

    def bir(self, sinir=None, simdi=None, son_kullanici=...):
        return asyncio.run(pn.beceri_revize_bir(self.istek, self.konan.append, self.yol, simdi=simdi, sinir=sinir, son_kullanici=son_kullanici))

    def test_sahibinin_konusmasina_girmez(self):
        """Sahibi konuşurken (son yanıttan üç dakika sonra) tur araya girmesin. Tur, sahibinin son turundan
        BECERI_REVIZE_SESSIZ_SN geçmeden açılmaz; kayıt bekler: deneme artmaz, son değişmez, Ortak'a sorulmaz."""
        pn.beceri_revize_ekle(self.OLAY, self.yol)
        an = 100000.0
        with self.assertLogs(pn.GUNLUK, "INFO") as g:
            self.assertEqual(self.bir(simdi=an, son_kullanici=an - 3 * 60), "konusma")
        self.assertEqual(sum("beceri revize turu bekliyor" in x for x in g.output), 1, "beklemeye girişte bir günlük satırı")
        with self.assertNoLogs(pn.GUNLUK, "INFO"):
            self.assertEqual(self.bir(simdi=an + 120, son_kullanici=an - 3 * 60), "konusma", "sonraki yoklamalarda satır yinelenmez")
        k = pn.beceri_revize_oku(self.yol)["8"]
        self.assertEqual((k["deneme"], k["son"], self.konan, self.sorulan), (0, 0, [], []))
        self.assertEqual(self.bir(simdi=an, son_kullanici=an - 16 * 60), "sirada:8")
        self.assertFalse(pn.BECERI_REVIZE["konusma"], "bekleme bitince sıfırlanır")
        k = pn.beceri_revize_oku(self.yol)["8"]
        self.assertEqual((k["deneme"], k["son"], len(self.konan)), (1, an, 1))
        self.assertEqual(self.bir(simdi=an + 60, son_kullanici=an - 16 * 60), "bekliyor:8", "tekrar aralığı aynı kalır")
        self.assertEqual(self.bir(sinir="API yedeğinde", simdi=an, son_kullanici=an - 60), "sinir:8", "hesap sınırı önce gelir")
        self.assertEqual(pn.BECERI_REVIZE_SESSIZ_SN, 15 * 60)

    def test_panel_acilisi_yakin_konusma_sayilir(self):
        """son_kullanici_turu yalnız bellekte; None başlasaydı panel yeniden başlayınca ilk yoklamada
        (120. sn) tur hemen açılırdı. Açılış anı sahibinin son turu sayılır: açılıştan 15 dk geçmeden açılmaz, geçince açılır."""
        pn.beceri_revize_ekle(self.OLAY, self.yol)
        acilis = pn.Oturum().son_kullanici_turu                                        # yeni başlayan panelin oturumu
        self.assertAlmostEqual(acilis, time.time(), delta=5)
        pn.OTURUM.son_kullanici_turu = acilis
        self.assertEqual(self.bir(simdi=acilis + pn.BECERI_REVIZE_ARA), "konusma", "açılıştan sonraki ilk yoklama tur açmaz")
        self.assertEqual(pn.beceri_revize_oku(self.yol)["8"]["deneme"], 0)
        self.assertEqual(self.bir(simdi=acilis + 16 * 60), "sirada:8", "açılıştan 15 dk sonra açılır")

    def test_son_kullanici_turu_tur_kaydindan_otomatik_tur_sayilmaz(self):
        pn.beceri_revize_ekle(self.OLAY, self.yol)
        for kaynak in ("beceri", "rutin", "kendiliginden", "kapanis", "ic"):
            pn.OTURUM.tur_kaydet(pn.tur_gunlugu.olcum(kaynak=kaynak))
        self.assertIsNone(pn.OTURUM.son_kullanici_turu, "panelin kendi otomatik turu kullanıcı turu sayılmaz")
        self.assertEqual(self.bir(simdi=time.time() + 60), "sirada:8", "az önce yalnız otomatik turlar vardı: açılır")
        for kaynak in ("slack", "masa", "konsol"):
            o = pn.tur_gunlugu.olcum(kaynak=kaynak)
            pn.OTURUM.tur_kaydet(o)
            self.assertEqual(pn.OTURUM.son_kullanici_turu, o["bitti"], kaynak)
        son = pn.OTURUM.son_kullanici_turu
        self.assertEqual(self.bir(simdi=son + 180), "konusma", "sahibinin son turu üç dakika önce (panelden okunur)")
        self.assertEqual(pn.beceri_revize_oku(self.yol)["8"]["deneme"], 1, "beklerken deneme artmadı")
        self.assertEqual(self.bir(simdi=son + pn.BECERI_REVIZE_TEKRAR_SN + 120), "sirada:8", "sahibi uzun süredir sessiz: açılır")

    def test_kayit_sinir_tur_ve_kapanis(self):
        self.assertEqual(pn.beceri_revize_ekle(self.OLAY, self.yol), 8)
        self.assertEqual(pn.beceri_revize_ekle(self.OLAY, self.yol), 8)                 # aynı sürüm ikinci kez eklenmez
        k = pn.beceri_revize_oku(self.yol)["8"]
        self.assertEqual((k["ad"], k["surum"], k["tur"], k["deneme"]), ("altyapi-ozet", 7, "tur 1/3", 0))
        self.assertEqual(self.bir(sinir="API yedeğinde"), "sinir:8")                    # hesap sınırda: Ortak'a sorulmaz, tur yok
        self.assertEqual((self.konan, self.sorulan), ([], []))
        self.assertEqual(self.bir(simdi=1000.0), "sirada:8")
        m = self.konan[-1]
        self.assertTrue(m["beceri"] and m["hizli_yok"] and not m["sesli"] and m["ws"] is None)
        self.assertIn("maestro-engine beceri liste B-8", m["metin"])
        self.assertIn("--ust 8", m["metin"])
        self.assertIn("raporlar/beceri/altyapi-ozet/", m["metin"])
        self.assertEqual(self.bir(simdi=1100.0), "bekliyor:8")                          # tekrar aralığı dolmadan ikinci tur yok
        self.asama = "bitti"                                                           # Maestro yeni sürümü verdi
        self.assertEqual(self.bir(simdi=1000.0 + pn.BECERI_REVIZE_TEKRAR_SN + 1), "kapandi:8")
        self.assertEqual(pn.beceri_revize_oku(self.yol), {})
        self.assertEqual(len(self.konan), 1)

    def test_deneme_siniri(self):
        pn.beceri_revize_ekle(self.OLAY, self.yol)
        an = 1000.0
        for _ in range(pn.BECERI_REVIZE_DENEME):
            self.assertEqual(self.bir(simdi=an), "sirada:8")
            an += pn.BECERI_REVIZE_TEKRAR_SN + 1
        orijinal = pn.OTURUM.yayinla

        async def yayinla(olay, kaydet=True):
            self.bildirim = olay
        pn.OTURUM.yayinla = yayinla
        try:
            self.assertEqual(self.bir(simdi=an), "birakildi:8")
        finally:
            pn.OTURUM.yayinla = orijinal
        self.assertIn("elle bakılmalı", self.bildirim["metin"])
        self.assertEqual(len(self.konan), pn.BECERI_REVIZE_DENEME)

    def test_hesap_siniri(self):
        self.assertIn("API yedeğinde", pn.hesap_siniri(an=100.0, mod="api", sifir=0))
        self.assertIn("abonelik sınırı", pn.hesap_siniri(an=100.0, mod="abonelik", sifir=200.0))
        self.assertIsNone(pn.hesap_siniri(an=300.0, mod="abonelik", sifir=200.0))

    def test_olay_metni_acil_degil(self):
        soz, satir, acil = pn.engine_olay_metni(self.OLAY)
        self.assertFalse(acil)
        self.assertTrue(soz.startswith("altyapi-ozet: inceleme değişiklik istedi, Maestro düzeltiyor — tur 1/3"))


if __name__ == "__main__":
    unittest.main()
