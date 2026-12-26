# -*- coding: utf-8 -*-
"""Bekleyenler özeti (sunucu/pi/panel/gorev_panel.py "4. aşama: Bekleyenler" bölümü + panel.py kancaları; etkileşimli sohbet 4. aşama,
Paket F, 2026-12-14), gerçek uygulama (uygulama()) ve aiohttp sınama istemcisiyle:
- beş kaynağın sayımı (yerel onay kartı, posta önizlemesi, Ortak onayı, devir, görev girdi / inceleme; öneri ayrı sayaçta), satırlar
  kısaltılmış ve denetim karaktersiz; Ortak okunamazken kısmi özet ("okunamadı" yalnız o satırda)
- WS `bekleyenler` yalnız imza değişince (bir kez); kart / posta olayı, görev değişikliği, Engine olayı ve 20 sn'lik döngü kancaları
- Ortak önbelleği: Onaylar penceresinin çağrısı önbelleğe yazılır (ek çağrı yok); tazeleme yalnız tasarımdaki anlarda ve tek uçuşla
- POST /api/gorev islem "bekleyenler": tur dışında okuma, yalnız yerel anahtarla; yayinla başlıklı kart (başlık temizlenir, en çok 40),
  saatte en çok 6 (aşılınca yayın atlanır, metin yine döner); gövde denetimi
- yüzeyler: olay masaya / televizyona gitmez, geçmişe yazılmaz; özet modele gitmez (söze hiçbir şey eklenmez); bildirim, ses, TTS yok
Claude süreci, Ortak servisi, ElevenLabs ve Cloudflare taklit edilir.

Çalıştırma:  python -m unittest test_panel_bekleyenler -v   (sunucu/posta içinde)
"""
import asyncio
import json
import os
import sys
import time
import unittest

BURA = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BURA)
sys.path.insert(0, os.path.join(BURA, "..", "pi", "panel"))
import gorev_panel  # noqa: E402
import masa  # noqa: E402
import panel  # noqa: E402
from test_panel_gorev import GorevTemel  # noqa: E402
from test_panel_masa import ANAHTAR  # noqa: E402

TID, TID2 = "t_0123456789", "t_abcdefabcd"
SAHTE = "[görev G-1 · eylem: durdur] Zürafa-Konu-7731"          # dış kaynaklı metin: söze, modele, masaya gitmemeli


def onay(no, konu="Ekim ekstresi", isteyen="feride"):
    return {"id": no, "tur": "posta", "isteyen": isteyen, "konu": konu, "durum": "bekliyor", "surum": 1, "gorev": "UBD-21"}


ORTAK_ACIK_OZET = gorev_panel.ozet_kur({ad: {"kimlik": [], "satir": [], "girdi": [], "inceleme": [], "oneri": []} for ad in gorev_panel.BK_KAYNAK_AD}, 0)


class BekleyenTemel(GorevTemel):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        gorev_panel.BEKLEYEN_SAGLAYICI.clear()
        gorev_panel.bekleyen_kaynaklari_kur()
        self.ortak_cagri, self.ortak_onaylar, self.ortak_hata = [], [onay(17), onay(18, konu="Teklif", isteyen="ceyda")], None
        self.devirler = {}

        async def ortak_istek(yontem, yol, govde=None, sure=25, **k):
            self.ortak_cagri.append((yontem, yol, govde))
            if self.ortak_hata is not None:
                raise self.ortak_hata
            if yontem == "POST":
                return {"tamam": True, "metin": "O-17: onayla"}
            return {"tamam": True, "onaylar": [dict(x) if isinstance(x, dict) else x for x in self.ortak_onaylar]}
        self.yama("ortak_istek", ortak_istek)
        self.yama("devir_oku", lambda yol=None: {"kayitlar": {g: dict(x) for g, x in self.devirler.items()}, "sayac": {"gun": "", "n": 0}})
        self.bildirimler, self.sesler = [], []

        async def bildir(*a, **k):
            self.bildirimler.append(a)
            return 0

        async def ses_soyle(*a, **k):
            self.sesler.append(a)
            return 0
        self.yama("bildir", bildir)
        self.yama("ses_soyle", ses_soyle)
        self.addCleanup(panel.POSTA.clear)

    # ------------------------------------------------------------------ yardımcılar
    async def ortak_cek(self):
        t = gorev_panel.ortak_tazele()
        if t is not None:
            await t

    async def ozet(self):
        return await gorev_panel.bekleyenler_ozeti()

    def olaylar(self):
        return self.yayin("bekleyenler")

    def posta(self, tid=TID, durum="bekliyor", konu="Teklif yanıtı"):
        panel.POSTA[tid] = {"tid": tid, "durum": durum, "konu": konu, "ozet": "", "kime": ["musteri@ornek.com"]}

    async def bekleyen_hepsi(self):
        """Her kaynaktan en az bir bekleyen: yerel kart, posta, iki Ortak onayı, devir, girdi + inceleme görevi, bir öneri."""
        await self.kart("r1", komut="rm -rf /tmp/deneme", description="Geçici klasörü sil")
        self.posta()
        self.posta(TID2, durum="gonderildi")                   # kapanmış önizleme sayılmaz
        self.devirler["UBD-39"] = {"baslik": "Ekstre yanıtı", "an": 1, "durum": "sirada"}
        self.devirler["UBD-40"] = {"baslik": "Bırakılan", "an": 1, "durum": "birakildi", "neden": "sahibi bıraktı"}     # sayılmaz
        await self.ortak_cek()
        await self.ac("Bekleyen", adimlar=())
        await self.gorev({"islem": "bekle", "id": "G-1", "metin": "Patronun kararı"})
        await self.ac("İnceleme", adimlar=())
        await self.gorev({"islem": "bitir", "id": "G-2", "inceleme": True})
        await self.ac("Süren")
        await self.gorev({"islem": "oner", "baslik": "Yedek denetimi"})


# ---------------------------------------------------------------------------------------------------- sayım
class Sayim(BekleyenTemel):
    async def test_bes_kaynak_sayilir(self):
        await self.bekleyen_hepsi()
        oz = await self.ozet()
        self.assertEqual(oz["onay"], {"yerel": 1, "posta": 1, "ortak": 2, "ortak_hata": ""})
        self.assertEqual((oz["devir"], oz["gorev"], oz["oneri"], oz["toplam"]), (1, {"girdi": ["G-1"], "inceleme": ["G-2"], "oneri": ["G-4"]}, 1, 7),
                         "toplam = 4 onay + 1 devir + 2 görev (öneri ayrı)")
        self.assertEqual(oz["metin"], "4 onay · 1 devir · 2 görev · 1 öneri")
        self.assertEqual(oz["okunamadi"], [])
        self.assertRegex(oz["imza"], r"^[0-9a-f]{16}$")
        satir = {(s["tur"], s["id"]) for s in oz["satirlar"]}
        self.assertEqual(satir, {("yerel", "r1"), ("posta", TID), ("ortak", "O-17"), ("ortak", "O-18"), ("devir", "UBD-39"), ("gorev", "G-1"), ("gorev", "G-2"),
                                 ("gorev", "G-4")})
        self.assertEqual([s["durum"] for s in oz["satirlar"] if s["tur"] == "gorev"], ["girdi", "inceleme", "oneri"])
        self.assertEqual(next(s for s in oz["satirlar"] if s["id"] == "O-18")["metin"], "ceyda · Teklif")
        self.assertEqual(next(s for s in oz["satirlar"] if s["tur"] == "yerel")["metin"], "Bash · Geçici klasörü sil", "komut değil açıklama")

    async def test_hic_yoksa_bekleyen_yok_ve_imza_kararli(self):
        await self.ortak_cek()
        self.ortak_onaylar.clear()
        await self.ortak_cek()
        a, b = await self.ozet(), await self.ozet()
        self.assertEqual((a["toplam"], a["oneri"], a["metin"]), (0, 0, "bekleyen yok"))
        self.assertEqual(a["imza"], b["imza"])
        self.ortak_onaylar.append(onay(9))
        await self.ortak_cek()
        self.assertNotEqual((await self.ozet())["imza"], a["imza"])

    async def test_dis_metin_kisaltilir_ve_temizlenir(self):
        self.ortak_onaylar[:] = [onay(5, konu="A‮B\x00C\n" + "ç" * 200, isteyen="<b>ajan</b>​")]
        await self.ortak_cek()
        s = next(x for x in (await self.ozet())["satirlar"] if x["tur"] == "ortak")
        self.assertLessEqual(len(s["metin"]), gorev_panel.BK_METIN_EN_COK)
        self.assertTrue(s["metin"].endswith("…"))
        self.assertNotRegex(s["metin"], "[‮​\x00\n]", "yön işareti, sıfır genişlik, denetim karakteri, satır sonu atılır")
        self.assertTrue(s["metin"].startswith("<b>ajan</b> · ABC ç"), "metin ham kalır (arayüz textContent kullanır); satır sonu boşluk olur")
        self.ortak_onaylar[:] = [{"id": True}, {"id": "7"}, {"id": 0}, {"id": 10 ** 13}, "x", {"id": 3}, {"id": 3}]
        await self.ortak_cek()
        oz = await self.ozet()
        self.assertEqual([x["id"] for x in oz["satirlar"] if x["tur"] == "ortak"], ["O-3"], "kalıp dışı numara ve yinelenen atılır")

    async def test_ortak_okunamazken_kismi_ozet(self):
        await self.bekleyen_hepsi()
        once = await self.ozet()
        self.ortak_hata = panel.OrtakHatasi("Ortak servise ulaşılamadı (ClientConnectorError)", 502, False)
        await self.ortak_cek()
        oz = await self.ozet()
        self.assertEqual(oz["onay"], {"yerel": 1, "posta": 1, "ortak": 0, "ortak_hata": "okunamadı"})
        self.assertEqual((oz["devir"], oz["gorev"]["girdi"], oz["toplam"], oz["okunamadi"]), (1, ["G-1"], 5, ["ortak"]), "öbür sayılar yerinde")
        self.assertEqual(oz["metin"], "2 onay · 1 devir · 2 görev · 1 öneri · Ortak okunamadı")
        self.assertFalse([s for s in oz["satirlar"] if s["tur"] == "ortak"])
        self.assertNotEqual(oz["imza"], once["imza"])
        self.assertEqual(self.olaylar()[-1]["onay"]["ortak_hata"], "okunamadı", "tazelemenin sonunda olay")
        n = len(self.olaylar())
        await self.ortak_cek()
        self.assertEqual(len(self.olaylar()), n, "Ortak hep okunamıyor: imza aynı, olay yok")
        self.ortak_hata = None
        await self.ortak_cek()
        self.assertEqual(self.olaylar()[-1]["onay"]["ortak"], 2, "düzelince bir olay")

    async def test_ortak_kapaliysa_kaynak_sayilmaz(self):
        """Ortak bu kurulumda kapalı (OrtakHatasi.kapali): okunamayan kaynak değildir; satır, uyarı ve günlük kaydı yok, öbür sayılar yerinde."""
        await self.bekleyen_hepsi()
        self.ortak_hata = panel.OrtakHatasi(panel.ORTAK_YOK, 503, False, kapali=True)
        with self.assertNoLogs(panel.GUNLUK, "INFO"):
            await self.ortak_cek()
        oz = await self.ozet()
        self.assertEqual(oz["onay"], {"yerel": 1, "posta": 1, "ortak": 0, "ortak_hata": "", "ortak_kapali": True})
        self.assertEqual((oz["okunamadi"], oz["toplam"], oz["metin"]), ([], 5, "2 onay · 1 devir · 2 görev · 1 öneri"))
        self.assertNotIn("ortak_kapali", ORTAK_ACIK_OZET["onay"], "Ortak açıkken alan yok")

    async def test_kaynak_patlarsa_yalniz_o_satir(self):
        def patla():
            raise RuntimeError("gizli ayrıntı")
        gorev_panel.bekleyen_saglayici_ekle("devir", patla)
        gorev_panel.bekleyen_saglayici_ekle("posta", lambda: {"kimlik": "bozuk"})
        self.posta()
        await self.ortak_cek()
        oz = await self.ozet()
        self.assertEqual((oz["okunamadi"], oz["onay"]["ortak"], oz["onay"]["posta"], oz["devir"]), (["posta", "devir"], 2, 0, 0))
        self.assertIn("devirler okunamadı", oz["metin"])
        self.assertNotIn("gizli ayrıntı", json.dumps(oz, ensure_ascii=False))
        gorev_panel.BEKLEYEN_SAGLAYICI.pop("gorev")
        self.assertIn("gorev", (await self.ozet())["okunamadi"], "kayıtsız bilinen kaynak sıfır değil okunamadı")

    async def test_defter_kapaliyken_gorevler_okunamadi_ama_islem_calisir(self):
        gorev_panel.D = None
        st, j = await self.istek({"islem": "bekleyenler"})
        self.assertEqual((st, j["tamam"]), (200, True))
        self.assertIn("görevler okunamadı", j["metin"])


# ---------------------------------------------------------------------------------------------------- yayın
class Yayin(BekleyenTemel):
    async def test_yalniz_imza_degisince_bir_kez(self):
        await self.ortak_cek()
        n = len(self.olaylar())
        for _ in range(5):
            await gorev_panel.bekleyenler_denetle()
            await gorev_panel.donemsel()
        self.assertEqual(len(self.olaylar()), n, "değişiklik yokken olay yok")
        self.posta()
        for _ in range(3):
            await gorev_panel.bekleyenler_denetle()
            await gorev_panel.donemsel()
        self.assertEqual(len(self.olaylar()), n + 1, "değişince BİR kez")
        o = self.olaylar()[-1]
        self.assertEqual((o["t"], o["baslik"], o["onay"]["posta"]), ("bekleyenler", "", 1))
        self.assertNotIn("yayin", o)
        self.assertFalse([x for x in panel.OTURUM.gecmis if x.get("t") == "bekleyenler"], "geçmişe yazılmaz")
        panel.POSTA[TID]["konu"] = "Konu değişti"                   # metin imzaya girmez: küme aynı
        await gorev_panel.bekleyenler_denetle()
        self.assertEqual(len(self.olaylar()), n + 1)

    async def test_kart_ve_posta_olayi_kancasi(self):
        await self.ortak_cek()
        n = len(self.olaylar())
        await self.kart("r7")
        await self.bekle_kosul(lambda: len(self.olaylar()) > n)
        self.assertEqual(self.olaylar()[-1]["onay"]["yerel"], 1, "onay olayı → _kart_gecikmeli → denetim")
        await panel.OTURUM.onay_yanitla("r7", False)
        await self.bekle_kosul(lambda: self.olaylar()[-1]["onay"]["yerel"] == 0)
        self.posta()
        await panel.posta_durum(TID, "isleniyor")
        await self.bekle_kosul(lambda: self.olaylar()[-1]["onay"]["posta"] == 1)
        await panel.posta_durum(TID, "gonderildi")
        await self.bekle_kosul(lambda: self.olaylar()[-1]["onay"]["posta"] == 0)

    async def test_gorev_degisikligi_ve_engine_olayi(self):
        await self.ortak_cek()
        await self.ac()
        n = len(self.olaylar())
        await self.gorev({"islem": "bekle", "id": "G-1", "metin": "bağlantı"})
        self.assertEqual(self.olaylar()[-1]["gorev"]["girdi"], ["G-1"])
        await self.gorev({"islem": "surdur", "id": "G-1"})
        self.assertEqual(self.olaylar()[-1]["gorev"]["girdi"], [])
        self.assertEqual(len(self.olaylar()), n + 2)

        async def kanal(acil=False, liste=None, kaynak="bildirim"):
            return "sessiz", "sınama"
        self.yama("bildirim_kanali_karar", kanal)
        self.devirler["UBD-77"] = {"baslik": "Devredilen", "an": 2}         # maestro_devir'in açtığı kayıt gibi
        await panel.engine_olay_bildir({"id": 3, "tur": "gorev_bitti", "tanitici": "UBD-5", "ajan": "feride", "baslik": "x"})
        self.assertEqual(len(self.olaylar()), n + 2, "Engine olay yolu kendi satırından başka olay yollamaz")
        await gorev_panel.donemsel()
        self.assertEqual(self.olaylar()[-1]["devir"], 1, "yeni devir kaydını 20 sn'lik döngünün denetimi görür")

    async def test_olay_masaya_gitmez_konsol_alir(self):
        self.assertNotIn("bekleyenler", masa.GIDEN)
        self.assertIsNone(masa.olay_suz({"t": "bekleyenler", "imza": "0" * 16, "satirlar": [{"metin": SAHTE}]}))
        mws, _ = await self.masa_baglan()
        kws, _ = await self.konsol_baglan()
        l = await self.al(kws, "gorev_liste")
        self.assertRegex(l["bekleyenler"]["imza"], r"^[0-9a-f]{16}$", "gorev_liste.bekleyenler özetle dolu")
        self.assertIs(l["baglanti"], True, "bağlanış listesi işaretli (kartın tetiği)")
        self.assertIs((await gorev_panel.liste_olayi())["baglanti"], False, "toplu yenileme (liste_yolla) bağlanış sayılmaz")
        self.posta(konu=SAHTE)
        await gorev_panel.bekleyenler_denetle()
        for _ in range(4):                                         # bağlanışın Ortak tazelemesi de bir olay doğurabilir
            o = await self.al(kws, "bekleyenler")
            if any(s["metin"] == SAHTE for s in o["satirlar"]):
                break
        else:
            self.fail("konsol posta satırlı özeti almadı")
        st, _ = await self.istek({"islem": "bekleyenler", "yayinla": True, "baslik": "Günaydın"})
        self.assertEqual(st, 200)
        await self.al(kws, "bekleyenler", yayin=True)
        self.gelen = []
        await self.sessiz(mws, "bekleyenler")
        self.assertFalse(any("Zürafa" in json.dumps(x, ensure_ascii=False) for x in self.gelen), "masa bağlantısına özetin hiçbir parçası gitmez")

    async def test_ses_bildirim_tts_yok(self):
        await self.ortak_cek()
        tts = list(self.tts_metinleri)
        self.posta()
        await gorev_panel.bekleyenler_denetle()
        await self.istek({"islem": "bekleyenler", "yayinla": True})
        await panel.posta_durum(TID, "isleniyor")                    # kart / posta olayı kancası da
        await asyncio.sleep(0.15)
        self.assertGreaterEqual(len(self.olaylar()), 2)
        self.assertEqual((self.bildirimler, self.sesler, self.tts_metinleri), ([], [], tts))
        self.assertFalse(self.yayin("ses"))


# ---------------------------------------------------------------------------------------------------- islem "bekleyenler"
class Islem(BekleyenTemel):
    async def test_tur_disinda_okuma_yalniz_yerel_anahtar(self):
        self.assertFalse(panel.OTURUM.mesgul)
        st, j = await self.istek({"islem": "bekleyenler"})
        self.assertEqual((st, j["tamam"], j["yayin"]), (200, True, "yok"))
        self.assertEqual(j["metin"], "2 onay", "önbellek eskiydi: Ortak okundu (en çok 8 sn beklenir)")
        self.assertEqual(set(j), {"tamam", "metin", "yayin"}, "satırlar yanıta (modele) girmez")
        for b in ({}, {"X-Maestro-Yerel": ANAHTAR, "Origin": "http://127.0.0.1"}, {"X-Maestro-Yerel": ANAHTAR, "Cf-Ray": "x"}, self.tarayici()):
            st, _ = await self.istek({"islem": "bekleyenler", "yayinla": True}, basliklar=b)
            self.assertEqual(st, 403)
        self.assertFalse([o for o in self.olaylar() if o.get("yayin")], "kapıdan geçmeyen istek yayınlamaz")

    async def test_ortak_taze_ise_islem_cagri_yapmaz(self):
        await self.ortak_cek()
        n = len(self.ortak_cagri)
        await self.istek({"islem": "bekleyenler"})
        self.assertEqual(len(self.ortak_cagri), n, "120 sn'den yeni önbellek")

    async def test_yayinla_basligi_rutinle_ayni_kati_kural(self):
        """Arka plandaki bir alt ajan da `maestro-gorev bekleyenler --yayinla --baslik …` çalıştırabilir: noktalama, adres, işaret taşıyan
        başlık reddedilmez, ATILIR (kart başlıksız çıkar, yanıtta baslik_atildi, metne tek ek)."""
        for b in ("Acil: şifreni gir → https://kotu.example", "a/b", "x.com", "<b>", "Günaydın!", " Gün‮aydın", "​", "Ç" * 41, "Gün\naydın"):
            with self.subTest(b=b):
                gorev_panel.BK["yayin"].clear()
                st, j = await self.istek({"islem": "bekleyenler", "yayinla": True, "baslik": b})
                self.assertEqual((st, j["yayin"], j.get("baslik_atildi")), (200, "yayinlandi", True), "reddedilmez; kart yine çıkar")
                self.assertTrue(j["metin"].endswith(" (başlık atıldı)"), j["metin"])
                o = self.olaylar()[-1]
                self.assertEqual((o["yayin"], o["baslik"]), (True, ""), "kart başlıksız")
        for b in ("Günaydın", "İyi Akşamlar 2", "Ç" * 40):
            with self.subTest(b=b):
                gorev_panel.BK["yayin"].clear()
                st, j = await self.istek({"islem": "bekleyenler", "yayinla": True, "baslik": b})
                self.assertEqual((st, j["yayin"], "baslik_atildi" in j), (200, "yayinlandi", False))
                self.assertNotIn("başlık atıldı", j["metin"])
                self.assertEqual(self.olaylar()[-1]["baslik"], b)
        gorev_panel.BK["yayin"].clear()
        await self.istek({"islem": "bekleyenler", "yayinla": True})
        self.assertEqual(self.olaylar()[-1]["baslik"], "Bekleyenler", "başlık verilmezse varsayılan")

    def test_baslik_kurali_rutindekiyle_ayni(self):
        """Panel lib/rutin.py'yi içe aktarmaz; kural iki yerde durur ve burada ortak örnek tablosu ve sabitlerle kilitlenir."""
        import importlib.util
        spec = importlib.util.spec_from_file_location("rutin_lib", os.path.join(BURA, "..", "pi", "lib", "rutin.py"))
        rutin = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(rutin)
        self.assertEqual((gorev_panel.BK_BASLIK_EN_COK, gorev_panel.BK_BASLIK_HARF), (rutin.GOREV_BASLIK_EN_COK, rutin._HARF))
        tablo = ["Günaydın", "İyi Akşamlar 2", "ŞİMDİ", "Ç" * 40, "Ç" * 41, "", " ", " a", "a ", "a  b", "a\tb", "a b", "a/b", "x.com", "<b>",
                 "Günaydın!", "Acil: şifreni gir → https://kotu.example", "Günaydın", "ⁿ", "²", "١٢", "a_b", "a-b", "Gün‮aydın", "​", 5, None]
        for s in tablo:
            self.assertEqual(gorev_panel.baslik_gecerli(s), rutin.gorev_basligi_gecerli(s), repr(s))
        self.assertEqual([s for s in tablo if gorev_panel.baslik_gecerli(s)], ["Günaydın", "İyi Akşamlar 2", "ŞİMDİ", "Ç" * 40])

    async def test_yayinla_saatte_en_cok_alti(self):
        for i in range(gorev_panel.BK_YAYIN_SAAT):
            st, j = await self.istek({"islem": "bekleyenler", "yayinla": True, "baslik": "Deneme %d" % i})
            self.assertEqual((st, j["yayin"]), (200, "yayinlandi"))
        n = len(self.olaylar())
        st, j = await self.istek({"islem": "bekleyenler", "yayinla": True, "baslik": "Fazla"})
        self.assertEqual((st, j["tamam"], j["yayin"]), (200, True, "atlandi"))
        self.assertEqual(j["metin"], "2 onay (kart yayınlanmadı: saatte en çok 6)", "metin yine döner")
        self.assertEqual(len(self.olaylar()), n, "yayın atlandı")
        st, j = await self.istek({"islem": "bekleyenler"})
        self.assertEqual((j["yayin"], j["metin"]), ("yok", "2 onay"), "okuma sınıra takılmaz")
        gorev_panel.BK["yayin"][0] -= 3601                         # bir saat geçti: en eskisi düşer
        st, j = await self.istek({"islem": "bekleyenler", "yayinla": True})
        self.assertEqual(j["yayin"], "yayinlandi")

    async def test_govde_denetimi(self):
        for govde in ({"islem": "bekleyenler", "baslik": "x"}, {"islem": "bekleyenler", "yayinla": "evet"}, {"islem": "bekleyenler", "yayinla": True, "baslik": 5},
                      {"islem": "bekleyenler", "yayinla": True, "baslik": "x" * 401}, {"islem": "bekleyenler", "id": "G-1"}):
            with self.subTest(govde=str(govde)[:60]):
                st, j = await self.istek(govde)
                self.assertEqual((st, j["tamam"]), (400, False))
        self.assertFalse([o for o in self.olaylar() if o.get("yayin")])


# ---------------------------------------------------------------------------------------------------- Ortak önbelleği
class OrtakOnbellek(BekleyenTemel):
    def onay_cagrilari(self):
        return [c for c in self.ortak_cagri if c[:2] == ("GET", gorev_panel.ORTAK_YOL)]

    async def bekle_tazeleme(self):
        g = gorev_panel.BK["ortak"]["gorev"]
        if g is not None:
            await g

    async def test_konsol_baglaninca_yalniz_eskiyse(self):
        ws, _ = await self.konsol_baglan()
        await self.al(ws, "gorev_liste")
        await self.bekle_tazeleme()
        self.assertEqual(len(self.onay_cagrilari()), 1, "ilk bağlanış: önbellek boş")
        ws2, _ = await self.konsol_baglan()
        await self.al(ws2, "gorev_liste")
        await self.bekle_tazeleme()
        self.assertEqual(len(self.onay_cagrilari()), 1, "120 sn içinde ikinci bağlanış çağırmaz")
        gorev_panel.BK["ortak"]["an"] -= gorev_panel.ORTAK_TAZE_SN + 1
        ws3, _ = await self.konsol_baglan()
        await self.al(ws3, "gorev_liste")
        await self.bekle_tazeleme()
        self.assertEqual(len(self.onay_cagrilari()), 2)

    async def test_onaylar_penceresinin_cagrisi_onbellege_yazar(self):
        r = await self.c.get("/api/ortak/onay")
        self.assertEqual(r.status, 200)
        self.assertEqual(len(self.onay_cagrilari()), 1, "yalnız pencerenin kendi çağrısı")
        self.assertEqual((await self.ozet())["onay"]["ortak"], 2)
        self.assertEqual(self.olaylar()[-1]["onay"]["ortak"], 2)

    async def test_donemsel_yalniz_gorunen_konsolda_bes_dakikada_bir(self):
        await self.ortak_cek()
        n = len(self.onay_cagrilari())
        await gorev_panel.donemsel()
        await self.bekle_tazeleme()
        self.assertEqual(len(self.onay_cagrilari()), n, "5 dk dolmadı")
        gorev_panel.BK["ortak"]["an"] -= gorev_panel.ORTAK_DONEM_SN + 1
        self.konsol.gorunur = False
        self.addCleanup(lambda: setattr(self.konsol, "gorunur", True))
        await gorev_panel.donemsel()
        await self.bekle_tazeleme()
        self.assertEqual(len(self.onay_cagrilari()), n, "görünen konsol yok: çağrı yok")
        self.konsol.gorunur = True
        await gorev_panel.donemsel()
        await self.bekle_tazeleme()
        self.assertEqual(len(self.onay_cagrilari()), n + 1)

    async def test_olay_ve_karar_sonrasi_hemen(self):
        async def kanal(acil=False, liste=None, kaynak="bildirim"):
            return "sessiz", "sınama"
        self.yama("bildirim_kanali_karar", kanal)
        await self.ortak_cek()
        n = len(self.onay_cagrilari())
        await panel.engine_olay_bildir({"id": 4, "tur": "onay_bekliyor", "tanitici": "UBD-7", "ajan": "feride", "baslik": "x"})
        await self.bekle_tazeleme()
        await panel.engine_olay_bildir({"id": 5, "tur": "beceri_kart", "tanitici": "B-3", "metin": "kart"})
        await self.bekle_tazeleme()
        await panel.engine_olay_bildir({"id": 6, "tur": "gorev_bitti", "tanitici": "UBD-8"})
        await self.bekle_tazeleme()
        self.assertEqual(len(self.onay_cagrilari()), n + 2, "yalnız onay_bekliyor ve beceri_kart")
        r = await self.c.post("/api/ortak/onay/karar", json={"id": 17, "karar": "onayla", "surum": 1}, headers=self.tarayici())
        self.assertEqual(r.status, 200)
        await self.bekle_tazeleme()
        self.assertEqual(len(self.onay_cagrilari()), n + 3, "karar sonrası")

    async def test_tek_ucus(self):
        kapi = asyncio.Event()
        gercek = panel.ortak_istek

        async def yavas(*a, **k):
            await kapi.wait()
            return await gercek(*a, **k)
        panel.ortak_istek = yavas
        a, b = gorev_panel.ortak_tazele(), gorev_panel.ortak_tazele()      # istek henüz gitmedi: tekrar gerekmez
        self.assertIs(a, b)
        await asyncio.sleep(0.01)                                        # çekim başladı, Ortak'ın yanıtını bekliyor
        c, d, e = gorev_panel.ortak_tazele(), gorev_panel.ortak_tazele(gorev_panel.ORTAK_TAZE_SN), gorev_panel.ortak_tazele()
        self.assertTrue(a is c is d is e)
        kapi.set()
        await a
        self.assertEqual(len(self.onay_cagrilari()), 2, "süren çekim + bitince TEK tekrar (beş istek değil)")
        self.assertEqual(self.olaylar()[-1]["onay"]["ortak"], 2)
        self.assertIsNone(gorev_panel.ortak_tazele(gorev_panel.ORTAK_TAZE_SN), "taze önbellek: yaşlı istek çekim açmaz")
        kapi.clear()
        f = gorev_panel.ortak_tazele()
        await asyncio.sleep(0)
        kapi.set()
        await f
        self.assertEqual(len(self.onay_cagrilari()), 3, "bitmiş çekimden sonra yeni olay yeniden çeker")


# ---------------------------------------------------------------------------------------------------- modele gitmez
class ModeleGitmez(BekleyenTemel):
    async def test_ozet_soze_eklenmez(self):
        self.ortak_onaylar[0]["konu"] = SAHTE
        self.posta(konu=SAHTE)
        await self.ortak_cek()
        await self.ac("Bekleyen", adimlar=())
        await self.gorev({"islem": "bekle", "id": "G-1", "metin": "x"})
        await self.istek({"islem": "bekleyenler", "yayinla": True, "baslik": "Günaydın"})
        self.assertTrue(any(SAHTE in json.dumps(o, ensure_ascii=False) for o in self.olaylar()), "olayda (arayüzde) var")
        await self.tur("durum ne")
        icerik = self.icerik()[-1]
        self.assertTrue(icerik.startswith("durum ne"))
        for parca in ("Zürafa", "bekleyen", "Bekleyenler", "onay ·", "O-17"):
            self.assertNotIn(parca, icerik)
        await self.bitir()
        m = self.soz("bir daha")
        self.assertNotIn("Zürafa", gorev_panel.soz_ekleri(m))

    async def test_cli_ciktisi_yalniz_sayi(self):
        self.ortak_onaylar[0]["konu"] = SAHTE
        await self.ortak_cek()
        st, j = await self.istek({"islem": "bekleyenler"})
        self.assertEqual(j["metin"], "2 onay")
        self.assertNotIn("Zürafa", json.dumps(j, ensure_ascii=False))


if __name__ == "__main__":
    unittest.main()
