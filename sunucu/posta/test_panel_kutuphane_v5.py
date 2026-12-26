# -*- coding: utf-8 -*-
"""Kütüphane v5 (panel.py; 2026-12-10): içe alınmış arşiv + koleksiyon = TEK kart; koleksiyonun içe alma hali (Ortak 0.5.3 `durum.hal`).

SAHİBİNİN ŞİKÂYETİ (regresyon): "Bir zip koleksiyona eklenince / içe alınınca kütüphanede hem zip hem koleksiyon ayrı ayrıymış gibi görünüyor."
Sahte servis: test_panel_kutuphane_050.Sahte050 + koleksiyon artefaktları (liste kartı olarak) + değiştirilebilir iş listesi.

Sınananlar:
  * ana ızgara, "Arşiv" görünüm süzgeci ve arama: arşivin kartı yok, koleksiyon kartı `kaynak_arsiv` taşır; sayılar tutarlı.
  * arama yalnız zip'i bulduysa koleksiyon kartı zip'in YERİNE konur.
  * içe alınmamış zip, iptal edilmiş içe almanın zip'i tek başına arşiv kartı olarak kalır.
  * aynı arşivden iki koleksiyon (iptal + tamam): en yeni tamamlanmış olan görünür, üyesiz iptal kopyası listelenmez.
  * arşive alınmış kayıtlar: ikisi de arşivdeyse arşiv listesinde tek kart; durumları farklıysa zip kendi listesinde kalır ve `koleksiyon_id` taşır.
  * Ortak 0.5.4 alanları (`koleksiyon_id`, `kaynak_arsiv`) iş listesinin önündedir; iş listesi okunamazsa hiçbir kart gizlenmez.
  * koleksiyon sayfası: `kaynak_arsiv` ve `durum.hal`; içe alma işinde `icerik.hal`; tanınmayan hal geçmez.
  * iptal / içe al sonrası iş belleği atılır (liste eski eşlemeyle dönmez); açık iş sürerken de tek kart.

Çalıştırma:  python -m unittest test_panel_kutuphane_v5 -v   (sunucu/posta içinde)
"""
import os
import sys
import unittest

BURA = os.path.dirname(os.path.abspath(__file__))
os.environ["MAESTRO_POSTA_KOK"] = BURA
sys.path.insert(0, BURA)
sys.path.insert(0, os.path.join(BURA, "..", "pi", "panel"))
from aiohttp import web  # noqa: E402

import panel  # noqa: E402
import test_panel_kutuphane_gor as taban  # noqa: E402
import test_panel_kutuphane_050 as t050  # noqa: E402
from test_panel_kutuphane_050 import ARSIV, HAM_ARSIV, K, KOL, Sahte050  # noqa: E402

KOL_IPTAL, KOL_ESKI, ARSIV2, KOL2 = "a_00000000000000c7", "a_00000000000000c8", "a_00000000000000a7", "a_00000000000000c9"
KOL_KART = {"tur": "koleksiyon", "gorunum": "agac", "alt": "koleksiyon", "dosyalar": {"json": (b"{}", "application/json")}}


def is_(no, durum, arsiv, koleksiyon, uye=9, **ek):
    return dict({"is": no, "durum": durum, "arsiv": arsiv, "koleksiyon": koleksiyon, "sayim": {"toplam": 12, "islenen": uye, "bekleyen": 0}, "tahmin": {"toplam_usd": 0.01, "dosya": 12, "tur": {"pdf": 3}},
                 "icerik": {"uye": uye, "dizinde": uye, "yuzde": 100, "bitti": True}, "hata": None}, **ek)


class SahteV5(Sahte050):
    """0.5.3 taklidi: koleksiyonlar da artefakt kartıdır (ana listede görünür); iş listesi ve koleksiyon sayfası sınamadan değiştirilir."""

    def __init__(self):
        super().__init__()
        self.art[KOL] = dict(KOL_KART, baslik="Yapay Arşiv", ozet="koleksiyon | 9 belge: pdf 3, xlsx 1 | 85 pasaj")
        self.is_hata, self.kol_ek, self.kart_ek = False, {}, {}

    def kart(self, aid):
        return dict(super().kart(aid), **self.kart_ek.get(aid, {}))

    def uygulama(self):
        s, app = self, super().uygulama()

        @web.middleware
        async def v5(req, handler):
            if req.path == "/api/v1/konsol/ice-alma" and s.is_hata:
                return web.json_response({"tamam": False, "kod": 4, "metin": "hata: bilinmeyen uç"}, status=404)
            if req.path == "/api/v1/konsol/koleksiyon/" + KOL and s.kol_ek:
                return web.json_response(dict({"id": KOL, "baslik": "Yapay Arşiv", "ozet": "", "gizlilik": "genel", "sirket": None, "durum": {"uye": 9, "bitti": True, "yuzde": 100},
                                               "isler": s.isler, "uyeler": []}, **s.kol_ek))
            return await handler(req)
        app.middlewares.insert(1, v5)                        # kimlik denetiminden sonra, 0.5.0 uçlarından önce
        return app


class KutuphaneV5Sinamalari(t050.Kutuphane050Sinamalari):
    async def asyncSetUp(self):
        gercek = t050.Sahte050
        t050.Sahte050 = SahteV5
        try:
            await super().asyncSetUp()
        finally:
            t050.Sahte050 = gercek
        panel.KUT_ISLER.update(an=0.0, isler=None, hata=None)
        self.addCleanup(panel.KUT_ISLER.update, an=0.0, isler=None, hata=None)

    async def liste(self, sorgu=""):
        panel.KUT_ISLER.update(an=0.0, isler=None, hata=None)
        panel.KUT_KART.clear()
        d, j = await self.oku(K + sorgu)
        self.assertEqual(d, 200, j)
        return j, {k["id"]: k for k in j["kartlar"]}

    # ---------------------------------------------------------------- sahibinin şikâyeti
    async def test_regresyon_ice_alinmis_arsiv_ana_izgarada_tek_kart(self):
        ham = [k["id"] for k in (await (await panel.OTURUM.http.get(panel.ORTAK_KOK + "/api/v1/konsol/artefakt", headers={"Authorization": "Bearer " + taban.TOKEN})).json())["kartlar"]]
        self.assertIn(ARSIV, ham)
        self.assertIn(KOL, ham, "servis ikisini de ayrı kart olarak veriyor (şikâyetin kaynağı)")
        j, k = await self.liste()
        self.assertNotIn(ARSIV, k, "içe alınmış arşivin ayrı kartı YOK")
        self.assertIn(KOL, k)
        self.assertEqual(k[KOL]["kaynak_arsiv"], {"id": ARSIV, "ad": "Yapay Arşiv.zip", "boyut": k[KOL]["kaynak_arsiv"]["boyut"], "bicim": "zip", "durum": "yayinda"})
        self.assertGreater(k[KOL]["kaynak_arsiv"]["boyut"], 100)
        self.assertEqual(j["toplam"], len(ham) - 2, "toplam: iç arşiv (1) + birleşen arşiv (1) düşülür")
        self.assertEqual(len(j["kartlar"]), j["toplam"])
        self.assertEqual(j["gorunumler"]["agac"], len([x for x in j["kartlar"] if x.get("gorunum") == "agac"]), "\"Arşiv\" çipinin sayısı ızgaradaki kartlarla aynı (canlıda 2 yazıp 1 kart gösteriyordu)")
        self.assertIn(HAM_ARSIV, k, "içe alınmamış zip tek başına arşiv kartı olarak kalır")
        self.assertNotIn("kaynak_arsiv", k[HAM_ARSIV])
        self.assertNotIn("koleksiyon_id", k[HAM_ARSIV])
        self.assertIn(taban.ZIP, k, "hiç içe alınmamış öbür arşiv de durur")

    async def test_regresyon_arsiv_suzgecinde_ve_aramada_tek_kart(self):
        j, k = await self.liste("?gorunum=agac")
        self.assertNotIn(ARSIV, k)
        self.assertEqual(k[KOL]["kaynak_arsiv"]["id"], ARSIV)
        self.assertEqual(j["gorunumler"]["agac"], len([x for x in j["kartlar"] if x.get("gorunum") == "agac"]), "çip sayısı birleşmiş kartlarla aynı")
        j, k = await self.liste("?q=Yapay")
        self.assertEqual(list(k), [KOL], "arama ikisini de bulur: tek kart (koleksiyon)")
        self.assertEqual(j["toplam"], 1)
        self.kut.art[KOL]["baslik"] = "Bambaşka ad"          # arama yalnız zip'i bulur: koleksiyon kartı zip'in YERİNE konur
        j, k = await self.liste("?q=Yapay")
        self.assertEqual(list(k), [KOL])
        self.assertEqual((k[KOL]["baslik"], k[KOL]["kaynak_arsiv"]["ad"]), ("Bambaşka ad", "Yapay Arşiv.zip"))
        self.assertEqual(j["toplam"], 1)
        j, k = await self.liste("?q=Bamba")                  # arama yalnız koleksiyonu bulur: kaynak satırı yine dolu (arşiv kartı ayrıca okunur)
        self.assertEqual(list(k), [KOL])
        self.assertEqual(k[KOL]["kaynak_arsiv"]["id"], ARSIV)

    async def test_iptal_edilen_ice_almanin_zipi_tek_basina_kalir(self):
        self.kut.isler = [is_(2, "iptal", ARSIV, KOL, uye=0)]
        self.kut.durum[KOL] = "arsiv"                        # 0.5.3: üyesiz iptal koleksiyonu servis arşive alır
        j, k = await self.liste()
        self.assertIn(ARSIV, k, "içe alınmamış sayılır: arşiv kartı durur")
        self.assertNotIn("koleksiyon_id", k[ARSIV])
        self.assertNotIn(KOL, k)
        j, k = await self.liste("?durum=arsiv")
        self.assertIn(KOL, k, "iptal edilmiş boş koleksiyon arşiv listesinde")
        self.assertEqual(k[KOL]["kaynak_arsiv"]["durum"], "yayinda")

    async def test_ayni_arsivden_iki_koleksiyon_en_yeni_tamamlanan_gorunur(self):
        self.kut.art[KOL_IPTAL] = dict(KOL_KART, baslik="Yapay Arşiv")
        self.kut.art[KOL_ESKI] = dict(KOL_KART, baslik="Yapay Arşiv (ilk)")
        self.kut.isler = [is_(7, "tamam", ARSIV, KOL), is_(6, "iptal", ARSIV, KOL_IPTAL, uye=0), is_(3, "tamam", ARSIV, KOL_ESKI, uye=4)]
        j, k = await self.liste()
        self.assertNotIn(ARSIV, k)
        self.assertNotIn(KOL_IPTAL, k, "iptal edilmiş ÜYESİZ kopya listelenmez")
        self.assertEqual(k[KOL]["kaynak_arsiv"]["id"], ARSIV, "en yeni tamamlanan")
        self.assertIn(KOL_ESKI, k, "üyeleri olan eski koleksiyon silinmez / gizlenmez")
        self.assertEqual(k[KOL_ESKI]["kaynak_arsiv"]["id"], ARSIV)
        self.kut.isler = [is_(8, "iptal", ARSIV, KOL_IPTAL, uye=3), is_(7, "tamam", ARSIV, KOL)]   # yeniden içe alma iptal edildi ama dosya bıraktı: görünür kalır
        j, k = await self.liste()
        self.assertIn(KOL_IPTAL, k)
        self.assertNotIn(ARSIV, k)

    async def test_acik_ice_alma_surerken_de_tek_kart(self):
        self.kut.isler = [is_(4, "isleniyor", ARSIV, KOL, uye=2, icerik={"uye": 2, "yuzde": 20, "bitti": False, "hal": "isleniyor"})]
        j, k = await self.liste()
        self.assertNotIn(ARSIV, k)
        self.assertEqual(k[KOL]["kaynak_arsiv"]["id"], ARSIV)
        d, i = await self.oku(K + "/ice-alma")
        self.assertEqual(i["isler"][0]["icerik"]["hal"], "isleniyor")

    async def test_arsive_alinmis_kayitlarda_tutarli(self):
        self.kut.durum.update({ARSIV: "arsiv", KOL: "arsiv"})     # ikisi de arşivde: arşiv listesinde tek kart, yayında listesinde hiçbiri
        j, k = await self.liste("?durum=arsiv")
        self.assertNotIn(ARSIV, k)
        self.assertEqual(k[KOL]["kaynak_arsiv"], dict(k[KOL]["kaynak_arsiv"], id=ARSIV, durum="arsiv"))
        j, k = await self.liste()
        self.assertNotIn(ARSIV, k)
        self.assertNotIn(KOL, k)
        self.kut.durum.update({ARSIV: "arsiv", KOL: "yayinda"})   # zip arşivde, koleksiyon yayında: zip arşiv listesinin tek temsilcisi (bağlantısıyla)
        j, k = await self.liste("?durum=arsiv")
        self.assertEqual((k[ARSIV]["koleksiyon_id"], k[ARSIV]["koleksiyon_durum"], k[ARSIV]["koleksiyon_baslik"]), (KOL, "yayinda", "Yapay Arşiv"))
        j, k = await self.liste()
        self.assertEqual((k[KOL]["kaynak_arsiv"]["id"], k[KOL]["kaynak_arsiv"]["durum"]), (ARSIV, "arsiv"))
        self.kut.durum.update({ARSIV: "yayinda", KOL: "arsiv"})   # koleksiyon arşive alındı, zip yayında: zip geri görünür
        j, k = await self.liste()
        self.assertEqual((k[ARSIV]["koleksiyon_id"], k[ARSIV]["koleksiyon_durum"]), (KOL, "arsiv"))

    async def test_servis_054_alanlari_is_listesinin_onunde(self):
        self.kut.isler = []                                  # iş listesi boş (40 işten eski): eşleme yalnız kart alanlarından
        self.kut.art[ARSIV2] = dict(self.kut.art[HAM_ARSIV], baslik="Eski arşiv")
        self.kut.art[KOL2] = dict(KOL_KART, baslik="Eski koleksiyon")
        self.kut.kart_ek = {ARSIV2: {"koleksiyon_id": KOL2}, KOL2: {"kaynak_arsiv": {"id": ARSIV2, "ad": "ozgun ad.zip", "boyut": 4321, "gizli": "x"}},
                            ARSIV: {"koleksiyon_id": "<script>"}, KOL: {"kaynak_arsiv": "bozuk"}}
        j, k = await self.liste()
        self.assertNotIn(ARSIV2, k)
        self.assertEqual(k[KOL2]["kaynak_arsiv"], {"id": ARSIV2, "ad": "ozgun ad.zip", "boyut": k[KOL2]["kaynak_arsiv"]["boyut"], "bicim": "zip", "durum": "yayinda"})
        self.assertIn(ARSIV, k, "bozuk alan eşleme kurmaz")
        self.assertNotIn("koleksiyon_id", k[ARSIV], "bozuk değer tarayıcıya geçmez")
        self.assertNotIn("kaynak_arsiv", k[KOL])
        self.kut.kart_ek = {KOL2: {"kaynak_arsiv": ARSIV2}}  # yalnız koleksiyon tarafı, kimlik olarak
        j, k = await self.liste()
        self.assertNotIn(ARSIV2, k)
        self.assertEqual(k[KOL2]["kaynak_arsiv"]["ad"], "Eski arşiv.zip")

    async def test_is_listesi_okunamazsa_hicbir_kart_gizlenmez(self):
        self.kut.is_hata = True
        j, k = await self.liste()
        self.assertIn(ARSIV, k)
        self.assertIn(KOL, k)
        self.assertNotIn("kaynak_arsiv", k[KOL])
        self.kut.is_hata = False
        del self.kut.art[KOL]                               # iş koleksiyonu gösteriyor ama koleksiyon kartı yok (silinmiş / kapalı): arşiv görünür kalır
        j, k = await self.liste()
        self.assertIn(ARSIV, k)
        self.assertNotIn("koleksiyon_id", k[ARSIV])

    async def test_koleksiyon_sayfasi_kaynak_ve_hal(self):
        self.kut.kol_ek = {"durum": {"uye": 9, "bitti": True, "yuzde": 100, "hal": "tamam"}}
        d, j = await self.oku("%s/%s/koleksiyon" % (K, KOL))
        self.assertEqual(d, 200, j)
        self.assertEqual(j["durum"]["hal"], "tamam")
        self.assertEqual((j["kaynak_arsiv"]["id"], j["kaynak_arsiv"]["ad"], j["kaynak_arsiv"]["durum"]), (ARSIV, "Yapay Arşiv.zip", "yayinda"))
        self.kut.kol_ek = {"durum": {"uye": 0, "bitti": True, "hal": "<b>iptal"}, "isler": []}
        self.kut.isler = []
        d, j = await self.oku("%s/%s/koleksiyon" % (K, KOL))
        self.assertIsNone(j["durum"]["hal"], "tanınmayan hal geçmez")
        self.assertIsNone(j["kaynak_arsiv"], "iş yoksa kaynak da yok")
        self.kut.kol_ek = {"durum": {"uye": 0, "bitti": True, "hal": "iptal"}, "isler": [], "kaynak_arsiv": {"id": ARSIV, "ad": "servis adı.zip"}}
        d, j = await self.oku("%s/%s/koleksiyon" % (K, KOL))
        self.assertEqual((j["durum"]["hal"], j["kaynak_arsiv"]["id"], j["kaynak_arsiv"]["ad"]), ("iptal", ARSIV, "servis adı.zip"))
        r = await self.c.get("%s/%s/koleksiyon" % (K, KOL), headers={"Origin": "https://kotu.example"})
        self.assertEqual(r.status, 403)

    async def test_iptal_sonrasi_is_bellegi_atilir(self):
        j, k = await self.liste()
        self.assertNotIn(ARSIV, k)
        d, _ = await self.oku(K)                             # bellek dolu
        self.assertIsNotNone(panel.KUT_ISLER["isler"])
        d, j = await self.gonder("%s/ice-alma/1/iptal" % K)
        self.assertEqual(d, 200, j)
        self.assertIsNone(panel.KUT_ISLER["isler"], "iptal sonrası eşleme servisten yeniden kurulur")
        d, j = await self.oku(K)
        self.assertIn(ARSIV, [x["id"] for x in j["kartlar"]], "iptal edilen içe almanın zip'i yeniden tek başına")
        d, j = await self.gonder("%s/%s/ice-al" % (K, HAM_ARSIV))
        self.assertIsNone(panel.KUT_ISLER["isler"])

    async def test_koleksiyon_arsivlenince_kaynak_arsiv_de_ayni_duruma_gelir(self):
        """Tek kart tek birim: koleksiyon arşive alınırken zip listede tek başına geri belirmez (ikisi birlikte arşive gider / geri gelir)."""
        d, j = await self.gonder("%s/%s/arsivle" % (K, KOL))
        self.assertEqual(d, 200, j)
        self.assertEqual((j["durum"], j["kaynak"]), ("arsiv", {"id": ARSIV, "ad": "Yapay Arşiv.zip", "tamam": True}))
        self.assertEqual((self.kut.durum.get(KOL), self.kut.durum.get(ARSIV)), ("arsiv", "arsiv"))
        j, k = await self.liste()
        self.assertNotIn(ARSIV, k, "zip ana ızgarada geri belirmedi")
        self.assertNotIn(KOL, k)
        j, k = await self.liste("?durum=arsiv")
        self.assertNotIn(ARSIV, k)
        self.assertEqual(k[KOL]["kaynak_arsiv"]["durum"], "arsiv")
        d, j = await self.gonder("%s/%s/geri-al" % (K, KOL))
        self.assertEqual((j["durum"], j["kaynak"]["tamam"]), ("yayinda", True))
        self.assertEqual((self.kut.durum.get(KOL), self.kut.durum.get(ARSIV)), ("yayinda", "yayinda"))
        # kaynak arşivin KENDİSİ arşivlenirse koleksiyona dokunulmaz; sıradan belge ve kaynaksız koleksiyonda ek işlem yok
        d, j = await self.gonder("%s/%s/arsivle" % (K, ARSIV))
        self.assertEqual((j["durum"], j.get("kaynak"), self.kut.durum.get(KOL)), ("arsiv", None, "yayinda"))
        d, j = await self.gonder("%s/%s/arsivle" % (K, taban.ZIP))
        self.assertNotIn("kaynak", j, "sıradan belgede yanıt biçimi eskisi gibi")
        d, j = await self.gonder("%s/%s/arsivle" % (K, KOL))      # kaynak zaten arşivde: yeniden işlem yok
        self.assertEqual((j["durum"], j.get("kaynak")), ("arsiv", None))
        # arşivi DAHA YENİ bir koleksiyon temsil ediyorsa eski koleksiyon arşivlenirken zip'e dokunulmaz
        self.kut.durum.clear()
        self.kut.art[KOL_ESKI] = dict(KOL_KART, baslik="Yapay Arşiv (ilk)")
        self.kut.isler = [is_(7, "tamam", ARSIV, KOL), is_(3, "tamam", ARSIV, KOL_ESKI, uye=4)]
        panel.KUT_ISLER.update(an=0.0, isler=None, hata=None)
        d, j = await self.gonder("%s/%s/arsivle" % (K, KOL_ESKI))
        self.assertEqual((j.get("kaynak"), self.kut.durum.get(ARSIV)), (None, None))
        yazilan = [c for c in self.kut.cagrilar if c[0] == "POST" and c[1].endswith(("/arsivle", "/geri-al"))]
        self.assertTrue(all(c[2].get("kaynak") == "konsol:sahip@ornek.com" for c in yazilan), "kaynak arşivin işlemi de sahibin kimliğiyle yazılır")
        r = await self.c.post("%s/%s/arsivle" % (K, KOL), json={}, headers={"Origin": self.kaynak})
        self.assertIn(r.status, (401, 403), "kapısız istek reddedilir (kaynak arşiv işlemi de yapılmaz)")

    async def test_servis_054_listesi_arsivi_kendisi_gizlerse_kaynak_arsivin_kartindan_tamamlanir(self):
        self.kut.isler = []
        self.kut.kart_ek = {KOL: {"kaynak_arsiv": {"id": ARSIV, "baslik": "Yapay Arşiv"}}, ARSIV: {"koleksiyon_id": KOL}}
        gizli = self.kut.art.pop(ARSIV)                      # 0.5.4: içe alınmış arşiv liste yanıtında yok…
        j, k = await self.liste()
        self.assertEqual(k[KOL]["kaynak_arsiv"], {"id": ARSIV, "ad": "Yapay Arşiv", "boyut": None, "bicim": None, "durum": None}, "arşivin kartı okunamazsa servisin başlığı yeter")
        self.kut.art[ARSIV] = gizli                           # …ama kimliğiyle açılabilir: boyut / biçim / durum oradan
        panel.KUT_KART.clear()                              # "yok" yanıtı 30 sn bellekte kalır
        d, j = await self.oku("%s/%s/kart" % (K, ARSIV))
        self.assertEqual(j["kart"]["koleksiyon_id"], KOL)
        d, j = await self.oku("%s/%s/koleksiyon" % (K, KOL))
        self.assertEqual((j["kaynak_arsiv"]["ad"], j["kaynak_arsiv"]["bicim"]), ("Yapay Arşiv.zip", "zip"))

    async def test_koleksiyon_uyeleri_listesinde_birlestirme_yok(self):
        d, j = await self.oku("%s?koleksiyon=%s" % (K, KOL))
        self.assertEqual(d, 200)
        self.assertIn(ARSIV, [x["id"] for x in j["kartlar"]], "koleksiyon sayfasının üye sorgusu olduğu gibi geçer")

    async def test_tembel_modul_sunulur_ve_surum_ozetine_girer(self):
        r = await self.c.get("/tembel.js")
        self.assertEqual((r.status, r.headers["Content-Type"].split(";")[0]), (200, "text/javascript"))
        self.assertIn("tembel.js", panel.STATIK_GRUPLARI["konsol"], "yeni sürüm bildirimi tembel.js değişince de çıkar")
        for ad in ("kutuphane.js", "terminal.js", "saglayici.js"):
            self.assertIn(ad, panel.STATIK_GRUPLARI["konsol"])
            self.assertEqual((await self.c.get("/" + ad)).status, 200, "tembel yüklenen modül sunulmaya devam eder")
        html = await (await self.c.get("/")).text()
        self.assertIn('src="tembel.js"', html)
        self.assertNotIn('src="kutuphane.js"', html)
        self.assertNotIn('src="terminal.js"', html)

    async def test_saglik_dns_sayaclari(self):
        eski = panel.DNS["cozumleyici"]
        self.addCleanup(panel.DNS.__setitem__, "cozumleyici", eski)
        panel.DNS["cozumleyici"] = None
        j = await (await self.c.get("/saglik")).json()
        self.assertNotIn("dns", j, "giden oturum panelin çözümleyicisiyle kurulmadıysa alan yok")
        panel.DNS["cozumleyici"] = panel.KaliciCozumleyici(ic=object())
        j = await (await self.c.get("/saglik")).json()
        self.assertEqual({a: v for a, v in j["dns"].items() if a != "sicak"}, {"taze": 0, "eski": 0, "ag": 0, "hata": 0, "en_uzun_ms": 0, "son_ms": 0, "ad": 0})
        self.assertEqual(sorted(j["dns"]["sicak"]), ["en_uzun_ms", "hata", "istek", "son_ms"])

    async def test_baglanti_sicak_tutulur_yalniz_konsol_acikken(self):
        """v5: yeni TCP bağlantısı 3 sn sürebilir (SYN yeniden iletimi). Konsol açıkken Ortak bağlantısı boşta kalmaz."""
        eski_bag, eski_son = set(panel.OTURUM.baglantilar), panel.ORTAK.get("son_istek", 0.0)
        self.addCleanup(lambda: (panel.OTURUM.baglantilar.clear(), panel.OTURUM.baglantilar.update(eski_bag), panel.ORTAK.__setitem__("son_istek", eski_son)))
        panel.OTURUM.baglantilar.clear()
        panel.ORTAK["son_istek"] = 0.0
        self.assertEqual(await panel.ortak_sicak_tut_bir(), "atlandi", "konsol bağlı değil: istek atılmaz")
        panel.OTURUM.baglantilar.add(object())
        once = dict(panel.SICAK)
        self.assertIn(await panel.ortak_sicak_tut_bir(), ("tamam", "hata"))
        self.assertEqual(panel.SICAK["istek"], once["istek"] + 1)
        self.assertEqual(await panel.ortak_sicak_tut_bir(), "atlandi", "az önce kullanıldı: yeniden atılmaz")
        await self.oku(K + "/ice-alma")                      # gerçek bir Ortak isteği de sayacı sıfırlar
        self.assertEqual(await panel.ortak_sicak_tut_bir(), "atlandi")
        panel.ORTAK["son_istek"] -= panel.SICAK_BOSTA + 1
        self.assertIn(await panel.ortak_sicak_tut_bir(), ("tamam", "hata"))
        self.assertTrue(panel.SICAK_BOSTA < panel.SICAK_ARA < panel.HTTP_BAGLANTI_OMRU, "ısıtma aralığı bağlantı ömründen kısa")
        import inspect
        k = inspect.getsource(panel.ortak_sicak_tut_bir)
        self.assertNotIn("Authorization", k, "sağlık yoklaması belirteç taşımaz")
        self.assertIn('ORTAK_KOK + "/saglik"', k)
        self.assertIn("sicak=asyncio.create_task(ortak_sicak_tut())", inspect.getsource(panel.basla))


def load_tests(loader, tests, pattern):
    """Yalnız bu dosyanın sınamaları (üst sınıfınkiler kendi dosyalarında koşar)."""
    return unittest.TestSuite(KutuphaneV5Sinamalari(ad) for ad in sorted(vars(KutuphaneV5Sinamalari)) if ad.startswith("test_"))


if __name__ == "__main__":
    unittest.main()
