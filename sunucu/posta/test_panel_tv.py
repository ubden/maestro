# -*- coding: utf-8 -*-
"""TV kipi (Aşama 11; sunucu/pi/panel/tv_kipi.py ve panel.py kancaları): Fire TV uygulamasının masa bağlantısı yalnız
gösterir. Gerçek uygulama (uygulama()) ve aiohttp sınama istemcisiyle: /masa/tv sayfası masa sınıfına açık, bağlantı
televizyon sayılır (?tv=1 ya da ajanın tv_ekran yeteneği), onay ve söz yok sayılır, telefon bildirimini bastırmaz, sahibi
başında saymaz, turun sesi yalnız MAESTRO_TV_SES açıkken, [[EKRAN]] blokları MAESTRO_TV_EKRAN kapatılmadıkça gider.

Çalıştırma:  python -m unittest test_panel_tv -v   (sunucu/posta içinde)
"""
import asyncio
import json
import os
import sys
import unittest

BURA = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BURA)
sys.path.insert(0, os.path.join(BURA, "..", "pi", "panel"))
import aiohttp  # noqa: E402

import masa  # noqa: E402
import panel  # noqa: E402
import tv_kipi  # noqa: E402
from test_panel_masa import AJAN, PanelMasaTemel  # noqa: E402

TV = "aj_7e1e7e1e7e1e"


class TvKurallari(unittest.TestCase):
    def test_tv_sayilma(self):
        kayit = {"id": TV, "bilgi": {"os": "android", "yetenekler": ["tv_ekran", "ses_cikis", "izin"]}}
        self.assertTrue(tv_kipi.tv_ajani_mi(kayit))
        self.assertFalse(tv_kipi.tv_ajani_mi({"id": AJAN, "bilgi": {"os": "windows", "yetenekler": ["kabuk", "tv"]}}))
        self.assertFalse(tv_kipi.tv_ajani_mi(None))
        self.assertTrue(tv_kipi.tv_mi("1", None))            # sayfanın beyanı yetkiyi yalnız daraltır
        self.assertFalse(tv_kipi.tv_mi("0", None))
        self.assertFalse(tv_kipi.tv_mi(None, {"bilgi": "bozuk"}))

    def test_ayar_varsayilanlari(self):
        """Tek etkin ses ucu (2026-12-02): MAESTRO_TV_SES boş ya da 1 → geçiş (yalnız "televizyona geç" denince), 0 → kapalı,
        hep → eski "ek olarak" kipi."""
        self.assertEqual(tv_kipi.ayar({}), {"ses": "gecis", "ekran": True})
        self.assertEqual(tv_kipi.ayar({"MAESTRO_TV_SES": "1", "MAESTRO_TV_EKRAN": "0"}), {"ses": "gecis", "ekran": False})
        self.assertEqual(tv_kipi.ayar({"MAESTRO_TV_SES": "kapalı"})["ses"], "kapali")
        self.assertEqual(tv_kipi.ayar({"MAESTRO_TV_SES": "0"})["ses"], "kapali")
        self.assertEqual(tv_kipi.ayar({"MAESTRO_TV_SES": "hep"})["ses"], "hep")
        self.assertEqual(tv_kipi.ayar({"MAESTRO_TV_SES": "saçma"})["ses"], "gecis")

    def test_ses_hedefleri(self):
        class B:
            def __init__(self, tv=False, kapali=False, sayfa=False):
                self.tv, self.closed, self.tv_sayfa = tv, kapali, sayfa
        konsol, pc, tv, kapali_tv = B(), B(), B(True), B(True, True)
        hepsi = [konsol, pc, tv, kapali_tv]
        # ses ucu cihaz: televizyona hiç gitmez (kip ne olursa olsun, "hep" dışında)
        self.assertEqual(tv_kipi.ses_hedefleri(hepsi, hepsi, "gecis"), [konsol, pc])     # kendiliğinden tur: herkese, TV hariç
        self.assertEqual(tv_kipi.ses_hedefleri([pc], hepsi, "gecis"), [pc])
        self.assertEqual(tv_kipi.ses_hedefleri([pc], hepsi, "kapali", "televizyon"), [pc], "kapalı kipte ses ucu televizyon olamaz")
        # ses ucu televizyon: YALNIZ televizyon (kapanmış TV yok), soran cihaz çalmaz
        self.assertEqual(tv_kipi.ses_hedefleri([pc], hepsi, "gecis", "televizyon"), [tv])
        self.assertEqual(tv_kipi.ses_hedefleri(hepsi, hepsi, "hep", "televizyon"), [tv])
        # televizyon bağlı değilse soran cihaza düşer (tur sessiz kalmaz)
        self.assertEqual(tv_kipi.ses_hedefleri([pc], [konsol, pc, kapali_tv], "gecis", "televizyon"), [pc])
        # eski "ek olarak" kipi (hep): soran + televizyon, iki kez olmaz
        self.assertEqual(tv_kipi.ses_hedefleri([pc], hepsi, "hep"), [pc, tv])
        self.assertEqual(tv_kipi.ses_hedefleri([tv, pc], hepsi, "hep"), [pc, tv])
        # TV sayfası bağlıyken yerli arka plan istemcisi ses almaz (iki kez çalmasın)
        sayfa = B(True, sayfa=True)
        self.assertEqual(tv_kipi.ses_hedefleri([pc], [pc, tv, sayfa], "gecis", "televizyon"), [sayfa])
        self.assertEqual(tv_kipi.ekran_hedefleri(hepsi, True), [tv])
        self.assertEqual(tv_kipi.ekran_hedefleri(hepsi, False), [])

    def test_gosterim_kirpmasi_sayilir(self):
        """Televizyonda bilgi sessizce kaybolmaz (2026-12-02): uzun hücre 240 harfe dek gider, kısaltılan hücre/başlık sayılır
        (kirpik), uzun başlık ve not görünür "…" ile biter, kırpılan not işaretlenir."""
        hucre, uzun = "a" * 240, "b" * 300
        t = tv_kipi.gosterim_ogesi({"tur": "tablo", "id": "t", "sutunlar": ["Gün", "c" * 90] + ["x"] * 8,
                                    "satirlar": [["Pzt", hucre, uzun]] * 35, "baslik": "d" * 130}, lambda k: None)
        self.assertEqual(len(t["sutunlar"]), tv_kipi.TABLO_SUTUN_EN_COK)
        self.assertEqual(len(t["satirlar"]), tv_kipi.TABLO_SATIR_EN_COK)
        self.assertEqual(t["satirlar"][0][1], hucre, "sınırdaki hücre tam gider")
        self.assertEqual(len(t["satirlar"][0][2]), tv_kipi.TABLO_HUCRE_EN_COK)
        self.assertEqual((t["toplam"], t["sutun_toplam"], t["kirpik"]), (35, 10, 1 + 30))
        self.assertEqual((len(t["baslik"]), t["baslik"][-1]), (120, "…"))
        k = tv_kipi.gosterim_ogesi({"tur": "tablo", "id": "k", "sutunlar": ["a"], "satirlar": [["1"]], "not": "n"}, lambda k: None)
        self.assertEqual((k["kirpik"], k["toplam"], k["not"]), (0, 1, "n"))
        m = tv_kipi.gosterim_ogesi({"tur": "metin", "id": "m", "metin": "z" * 7000, "not": "y" * 250}, lambda k: None)
        self.assertEqual((len(m["metin"]), m["kirpik"], len(m["not"]), m["not"][-1]), (tv_kipi.METIN_EN_COK, True, 200, "…"))
        self.assertFalse(tv_kipi.gosterim_ogesi({"tur": "metin", "id": "m", "metin": "kısa"}, lambda k: None)["kirpik"])

    def test_yerlesim_ogeler_birlikte_gorunur(self):
        """2026-12-02 gece (gerçek kullanım: üç pencereden yalnız tek tablo tam ekran görünüyordu): 1 öğe tam sahne, 2 yan yana,
        3 bir büyük + iki küçük ya da üçlü sütun, 4 2x2, fazlası dengeli sahnelere bölünüp döner; tek başına sahne isteyen
        (video, ses, geniş tablo, uzun not, kalabalık grafik) kendi sahnesinde, öbürleriyle sırayla."""
        def tablo(i, sut=2, sat=3, hucre="12"):
            return {"id": i, "tur": "tablo", "sutunlar": ["Ad"] + ["S%d" % x for x in range(sut - 1)], "satirlar": [["s%d" % r] + [hucre] * (sut - 1) for r in range(sat)]}
        not_ = lambda i, n=40: {"id": i, "tur": "metin", "metin": "x" * n}
        grafik = lambda i, n=4, seri=1: {"id": i, "tur": "grafik", "grafik": "cubuk", "etiketler": [str(x) for x in range(n)],
                                         "seriler": [{"ad": "s", "veri": list(range(n))}] * seri}
        gorsel = {"id": "gs", "tur": "gorsel", "kaynak": "masa/tv/medya/x"}

        def duzen(ogeler):
            y = tv_kipi.gosterim_yerlesimi(ogeler)
            return y["ad"], [(s["duzen"], s["ogeler"]) for s in y["sahneler"]]
        self.assertEqual(duzen([]), ("bos", []))
        self.assertEqual(duzen([tablo("t")]), ("tek", [("tek", ["t"])]))
        self.assertEqual(duzen([tablo("t"), not_("m")]), ("yan_yana", [("yan_yana", ["t", "m"])]))
        # tablo + grafik + görsel: bir büyük (en kalabalık: tablo) + iki küçük
        self.assertEqual(duzen([grafik("g"), tablo("t", 3, 4), gorsel]), ("ana_iki", [("ana_iki", ["t", "g", "gs"])]))
        # üçü de dar sütuna uygun (kısa not, iki sütunlu tablo, formül): üçlü sütun
        self.assertEqual(duzen([not_("m"), tablo("t"), {"id": "f", "tur": "formul", "formuller": [{"latex": "a"}]}])[0], "uc_sutun")
        self.assertEqual(duzen([tablo("a"), tablo("b"), not_("m"), gorsel]), ("izgara_2x2", [("izgara_2x2", ["a", "b", "m", "gs"])]))
        # iki orta öğe 4'lü ızgaraya girmez: 2+2 sırayla
        orta = tablo("o", 3, 6)
        self.assertEqual(tv_kipi.gosterim_sinifi(orta)[0], "orta")
        self.assertEqual(duzen([orta, tablo("b"), not_("m"), gorsel])[1], [("yan_yana", ["o", "b"]), ("yan_yana", ["m", "gs"])])
        # beş hafif öğe: 4+1 değil dengeli 3+2
        ad, sahne = duzen([not_("m%d" % i) for i in range(5)])
        self.assertEqual((ad, [len(s[1]) for s in sahne]), ("sirali", [3, 2]))
        self.assertEqual([len(s["ogeler"]) for s in tv_kipi.gosterim_yerlesimi([not_("m%d" % i) for i in range(12)])["sahneler"]], [4, 4, 4])
        # geniş tablo + not + grafik: tablo tek başına, öbürleri yan yana, ikisi sırayla
        genis = tablo("t", 4, 7, "Tavuk sote, bulgur pilavı ve ayran")
        self.assertEqual(tv_kipi.gosterim_sinifi(genis)[0], "genis")
        self.assertEqual(duzen([genis, not_("m"), grafik("g")]), ("sirali", [("tek", ["t"]), ("yan_yana", ["m", "g"])]))
        self.assertEqual(duzen([not_("m"), genis, grafik("g")])[1], [("yan_yana", ["m", "g"]), ("tek", ["t"])], "sahneler ilk öğelerinin sırasıyla")
        # video ve ses tek başına (bir kez oynar), uzun not ve kalabalık grafik de
        self.assertEqual(duzen([{"id": "v", "tur": "video"}, not_("m")])[1], [("tek", ["v"]), ("tek", ["m"])])
        self.assertEqual(tv_kipi.gosterim_sinifi(not_("u", 900))[0], "genis")
        self.assertEqual(tv_kipi.gosterim_sinifi(grafik("k", 6, 4))[0], "genis")
        self.assertEqual(tv_kipi.yerlesim_ozeti(tv_kipi.gosterim_yerlesimi([genis, not_("m"), grafik("g")]), [genis, not_("m"), grafik("g")]),
                         "sirali[tek(tablo) | yan_yana(metin,grafik)]")
        o = tv_kipi.gosterim_olayi([tablo("a"), not_("b")], "ses_ucu", odak=["b", "yok"])
        self.assertEqual((o["t"], o["tam"], o["odak"], o["yerlesim"]["ad"]), ("masa_gosterim", True, ["b"], "yan_yana"))
        self.assertEqual(tv_kipi.gosterim_suresi_coz(""), 1800.0)
        self.assertEqual(tv_kipi.gosterim_suresi_coz("0"), 0.0)
        self.assertEqual(tv_kipi.gosterim_suresi_coz("2,5"), 150.0)

    def test_gosterim_paketi_bunu_ve_hepsi(self):
        p = {k: {"id": k} for k in ("a", "b", "c")}
        an, tur = {"a": 1.0, "b": 2.0, "c": 3.0}, {"a": 1, "b": 2, "c": 2}
        self.assertEqual([x["id"] for x in tv_kipi.gosterim_paketi(p, an, tur)], ["c", "b"], "bunu: son turun pencereleri (H3)")
        self.assertEqual([x["id"] for x in tv_kipi.gosterim_paketi(p, an, tur, hepsi=True)], ["c", "b", "a"], "hepsi: açık pencerelerin tamamı")

    def test_izin_listesi(self):
        for yontem, yol in (("GET", "/masa/tv"), ("HEAD", "/masa/tv"), ("GET", "/masa/tv.js")):
            self.assertTrue(masa.http_izinli(yontem, yol, yol), yol)
        for yontem, yol in (("POST", "/masa/tv"), ("GET", "/masa/tv/"), ("GET", "/masa/tv.html"), ("GET", "/tv.js")):
            self.assertFalse(masa.http_izinli(yontem, yol, yol), yol)
        self.assertTrue({"/masa/tv", "/masa/tv.js"} <= set(tv_kipi.STATIK))
        self.assertTrue(all(k.startswith("/masa/tv") and k.endswith((".js", "/masa/tv")) for k in tv_kipi.STATIK))   # TV ikinci aşama: modüller
        for yol, (dosya, _) in tv_kipi.STATIK.items():
            self.assertTrue(os.path.isfile(os.path.join(BURA, "..", "pi", "panel", "static", dosya)), dosya)


class PanelTv(PanelMasaTemel):
    async def tv_baglan(self, sorgu="?tv=1", ajan=TV):
        self.gelen, self.ikili = [], []
        ws = await self.c.ws_connect("/ws" + sorgu, headers=self.masa_basligi(**{"X-Maestro-Masa": ajan}))
        self.addAsyncCleanup(ws.close)
        await self.al(ws, "masa_durum")
        sunucu = next(w for w in panel.MASA_BAGLANTILAR if w.masa.ajan == ajan)
        return ws, sunucu

    async def test_sayfa_masa_sinifina_acik(self):
        r = await self.c.get("/masa/tv", headers=self.masa_basligi())
        self.assertEqual(r.status, 200)
        self.assertTrue(r.headers["Content-Type"].startswith("text/html"))
        govde = await r.text()
        self.assertIn('<base href="../">', govde)
        self.assertIn('src="masa/tv.js"', govde)
        self.assertNotRegex(govde, r"<script(?![^>]*\bsrc=)[^>]*>", "satır içi betik olmamalı (vekilin içerik politikası)")
        r = await self.c.get("/masa/tv.js", headers=self.masa_basligi())
        self.assertEqual(r.status, 200)
        self.assertTrue(r.headers["Content-Type"].startswith("text/javascript"))
        r = await self.c.post("/masa/tv", headers=self.masa_basligi())
        self.assertEqual(r.status, 404)

    async def test_y3_surum_ozeti_sayfada_baglanista_ve_degisince(self):
        """2026-12-02 ikinci sınama (Y3): panel güncellemesi televizyon sayfasına sayfa yenilenene dek ulaşmıyordu. Sayfa
        yüklendiği sürümü HTML'den bilir, panel güncel özeti bağlanışta ve dosyalar değişince yollar."""
        o = panel.statik_ozet()
        self.assertEqual(set(o), {"tv", "konsol"})
        r = await self.c.get("/masa/tv", headers=self.masa_basligi())
        self.assertIn('<meta name="maestro-surum" content="%s">' % o["tv"], await r.text())
        ws, _ = await self.tv_baglan()
        s = await self.al(ws, "masa_surum")
        self.assertEqual((s["tv"], s["konsol"]), (o["tv"], o["konsol"]))
        panel.SURUM_YAYINLANAN["ozet"] = None
        await panel.surum_denetle()                  # ilk bakış: yayın yok
        await self.sessiz(ws, "masa_surum")
        eski = dict(panel._STATIK_OZET)
        self.addCleanup(panel._STATIK_OZET.update, eski)
        panel.SURUM_YAYINLANAN["ozet"] = {"tv": "eski", "konsol": "eski"}
        await panel.surum_denetle()                  # kurulum dosyaları panel yeniden başlamadan değiştirdi
        self.assertEqual((await self.al(ws, "masa_surum"))["tv"], o["tv"])
        tv = open(os.path.join(os.path.dirname(panel.__file__), "static", "tv.js"), encoding="utf-8").read()
        self.assertRegex(tv, r"case 'masa_surum': surumDenetle\(o\)")
        self.assertRegex(tv, r"if \(calan \|\| kuyruk\.length \|\| T\.mesgul \|\| T\.kartlar\.size \|\| document\.body\.classList\.contains\('pano-acik'\)\)",
                         "yalnız uygun anda (ses, tur, kart, gösterim yokken) yenilenir")
        konsol = open(os.path.join(os.path.dirname(panel.__file__), "static", "konsol.js"), encoding="utf-8").read()
        self.assertNotIn("location.reload()", konsol.split("function surumGoster")[1].split("\n}")[0], "konsol kendiliğinden yenilenmez")
        self.assertIn("case 'masa_surum': surumGoster(o); break;", konsol)
        r = await self.c.get("/")
        self.assertIn('<meta name="maestro-surum" content="%s">' % o["konsol"], await r.text())

    async def test_beyanla_televizyon_sayilir(self):
        ws, s = await self.tv_baglan()
        self.assertTrue(s.tv)
        self.assertFalse(s.gorunur)                          # telefon bildirimlerini bastırmaz
        self.assertTrue(self.toplayici.var("televizyon kipinde", TV))
        # aynı masa sınıfı, beyansız ve yeteneksiz: eski davranış (masa penceresi)
        ws2, s2 = await self.tv_baglan(sorgu="", ajan=AJAN)
        self.assertFalse(s2.tv)
        self.assertTrue(s2.gorunur)

    async def test_sahibinin_sectigi_televizyon_beyanin_yerini_alir(self):
        """MAESTRO_TV_AJAN doluyken cihaz kendini televizyon diye tanıtıp nöbet önizlemesi alamaz; seçilen televizyon da beyanını
        bırakıp masa penceresi gibi davranamaz."""
        self.ayar["MAESTRO_TV_AJAN"] = TV
        self.ayar["MAESTRO_MASA_ONAY_AJAN"] = TV + "," + AJAN
        _, s = await self.tv_baglan(sorgu="?tv=1&sayfa=1", ajan=AJAN)
        self.assertEqual((s.tv, s.tv_sayfa), (False, False))
        self.assertTrue(self.toplayici.var("televizyon beyanı yok sayıldı", AJAN))
        self.assertEqual(list(panel.tv_sayfa_baglantilari()), [])
        _, s2 = await self.tv_baglan(sorgu="")
        self.assertTrue(s2.tv)
        self.assertFalse(panel.masa_onay_izinli(TV))
        self.assertTrue(panel.masa_onay_izinli(AJAN))
        kayit = {"id": AJAN, "bilgi": {"yetenekler": ["tv_ekran"]}}
        self.assertFalse(tv_kipi.tv_ajani_mi(kayit), "yetenek beyanı da yetmez")
        self.ayar["MAESTRO_TV_AJAN"] = ""
        self.assertTrue(tv_kipi.tv_ajani_mi(kayit), "ayar boşken bugünkü kural")

    async def test_yetenekle_televizyon_sayilir(self):
        panel.AG["liste"].append({"id": TV, "ad": "Salon TV", "durum": "etkin", "cevrimici": True,
                                  "bilgi": {"os": "android", "yetenekler": ["tv_ekran", "ses_cikis", "izin"]}})
        ws, s = await self.tv_baglan(sorgu="")
        self.assertTrue(s.tv)
        self.assertFalse(s.gorunur)

    async def test_onay_ve_soz_yok_sayilir_kart_gorunur(self):
        kayit = await self.kart("r1")
        ws, s = await self.tv_baglan()
        o = await self.al(ws, "onay", id="r1")
        self.assertEqual(o["ozet"], kayit["ozet"])           # kart salt okunur gösterilir
        await asyncio.sleep(masa.EL_EN_AZ_SN + 0.1)
        for ileti in ({"t": "onay_yanit", "id": "r1", "karar": "izin", "kaynak": "el", "ozet": kayit["ozet"]},
                      {"t": "kullanici", "metin": "dosyaları sil", "sesli": True},
                      {"t": "gorunur", "v": True}, {"t": "kes"}, {"t": "masa_merhaba", "nonce": "nonce-0123456789"}):
            await self.yolla(ws, **ileti)
        await self.yolla(ws, t="masa_tts", olay="basladi", an=1000.0)
        await self.sessiz(ws, "masa_onay_red")
        await self.sessiz(ws, "masa_karsilama")
        self.assertEqual(self.yanitlar(), [])                # onay Claude'a gitmedi
        self.assertIn("r1", panel.OTURUM.bekleyen)
        self.assertTrue(panel.OTURUM.kuyruk.empty())          # söz kuyruğa girmedi
        self.assertFalse(s.gorunur)
        self.assertTrue(self.toplayici.var("televizyon iletisi yok sayıldı", "onay_yanit"))
        self.assertTrue(self.toplayici.var("televizyon iletisi yok sayıldı", "kullanici"))
        self.assertFalse(self.toplayici.var("televizyon iletisi yok sayıldı", "masa_tts"))

    async def test_sahibi_basinda_saymaz(self):
        panel.OTURUM.baglantilar.discard(self.konsol)
        ws, s = await self.tv_baglan()
        self.assertFalse(panel.OTURUM.sahip_basinda(None))
        self.assertFalse(panel.gorunen_var())
        ws2, s2 = await self.tv_baglan(sorgu="", ajan=AJAN)       # masa penceresi (onay verebilen) sayar
        self.assertTrue(panel.OTURUM.sahip_basinda(None))

    async def test_ses_yalniz_ses_ucu_televizyonken(self):
        """Tek etkin ses ucu (2026-12-02): ses ucu "cihaz" iken televizyon ses almaz (MAESTRO_TV_SES=1 de); "televizyon" iken
        YALNIZ televizyon alır, konsol çalmaz; "hep" eski "ek olarak" kipidir; "0" iken ses ucu televizyon olsa da gitmez."""
        ws, s = await self.tv_baglan()
        o = panel.OTURUM
        self.addCleanup(o.ses_ucu.degistir, "cihaz", 0)
        konsol = {"tur": "konsol", "ws": self.konsol}
        self.assertNotIn(s, o.ses_hedefleri(None))           # kendiliğinden tur: televizyon hariç
        self.assertNotIn(s, o.ses_hedefleri(konsol))
        self.assertEqual(await o.ses_gonder(0, b"SES", None), len(o.baglantilar) - 1)
        await self.sessiz(ws, "ses")
        self.ayar["MAESTRO_TV_SES"] = "1"
        self.assertNotIn(s, o.ses_hedefleri(konsol), "1 artık geçiş: ses ucu değişmedikçe televizyona gitmez")
        o.ses_ucu.degistir("televizyon", 1.0)
        self.assertEqual(o.ses_hedefleri(konsol), [s])
        self.assertEqual(o.ses_hedefleri(None), [s], "kendiliğinden tur da yalnız televizyonda")
        await o.ses_gonder(3, b"SES-TV", konsol)
        b = await self.al(ws, "ses", sira=3)
        self.assertEqual(b["boyut"], 6)
        m = await ws.receive(timeout=2)
        self.assertEqual((m.type, m.data), (aiohttp.WSMsgType.BINARY, b"SES-TV"))
        self.ayar["MAESTRO_TV_SES"] = "0"
        self.assertNotIn(s, o.ses_hedefleri(konsol))
        o.ses_ucu.degistir("cihaz", 2.0)
        self.ayar["MAESTRO_TV_SES"] = "hep"
        o.baglantilar.add(self.konsol)                      # sahte sekme ikili ileti alamadığı için yukarıda düşmüştü
        self.assertEqual(o.ses_hedefleri(konsol), [self.konsol, s], "eski kip: soran + televizyon")

    async def test_ekran_blogu_televizyona(self):
        ws, s = await self.tv_baglan()
        t = {"ekran": [], "kaynak": {"tur": "konsol", "ws": self.konsol}}
        await panel.OTURUM.ekran_blogu(t, "https://ornek.com/rapor")
        e = await self.al(ws, "masa_ekran")
        self.assertEqual(e["metin"], "https://ornek.com/rapor")
        self.ayar["MAESTRO_TV_EKRAN"] = "0"
        await panel.OTURUM.ekran_blogu(t, "gizli kalacak")
        await self.sessiz(ws, "masa_ekran")


if __name__ == "__main__":
    unittest.main()
