# -*- coding: utf-8 -*-
"""Orkestra (2026-12-01; sunucu/pi/panel/panel.py): konsoldaki "Orkestra" bölümünün ve çekirdeğin uydularının verisi. Üyeler
alt ajan tanım dosyalarından (ad, kısa rol, model), süren alt ajanlar oturumun olay akışından (Agent/Task tool_use →
tool_result; arka plan ajanı task_notification ile; MCP yardımcı oturumu) sunucuda tutulur: sayfa yenilenince doğru görünür.
Masa penceresine yalnız sayılar gider. Claude süreci taklit edilir.

Çalıştırma:  python -m unittest test_panel_orkestra -v   (sunucu/posta içinde)
"""
import asyncio
import json
import os
import shutil
import sys
import tempfile
import time
import unittest

BURA = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BURA)
sys.path.insert(0, os.path.join(BURA, "..", "pi", "panel"))
import panel  # noqa: E402

DEPO_AJANLAR = os.path.join(BURA, "..", "pi", "calisma-alani", ".claude", "agents")


class WS:
    def __init__(self):
        self.olaylar, self.closed = [], False

    async def send_str(self, s):
        self.olaylar.append(json.loads(s))

    def orkestra(self):
        return [o for o in self.olaylar if o.get("t") == "orkestra"]


def arac(kimlik, ad="Agent", tur="kesif", aciklama="Disk durumunu topla", ust=None):
    return {"type": "assistant", "parent_tool_use_id": ust, "message": {"content": [
        {"type": "tool_use", "id": kimlik, "name": ad, "input": {"subagent_type": tur, "description": aciklama, "prompt": "..."}}]}}


def sonuc(kimlik, metin="tamam", ust=None):
    return {"type": "user", "parent_tool_use_id": ust, "message": {"content": [
        {"type": "tool_result", "tool_use_id": kimlik, "content": [{"type": "text", "text": metin}]}]}}


class UyeDosyalari(unittest.TestCase):
    def setUp(self):
        self.dizin = tempfile.mkdtemp(prefix="orkestra-")
        self.addCleanup(shutil.rmtree, self.dizin, ignore_errors=True)

    def yaz(self, ad, metin):
        with open(os.path.join(self.dizin, ad), "w", encoding="utf-8", newline="") as f:
            f.write(metin)

    def test_depodaki_tanimlar(self):
        u = panel.orkestra_uyeleri(DEPO_AJANLAR)
        self.assertEqual([x["ad"] for x in u], ["arastirma", "kesif", "kod", "operasyon", "sensei"])
        bul = {x["ad"]: x for x in u}
        self.assertEqual(bul["kesif"]["etiket"], "Keşif")
        self.assertEqual(bul["kesif"]["rol"], "Salt okunur keşif")
        self.assertEqual(bul["kesif"]["model"], "haiku")
        self.assertEqual(bul["arastirma"]["rol"], "Web araştırması ve belge okuma")
        self.assertEqual(bul["operasyon"]["rol"], "Sunucu ve servis işlemleri")
        self.assertEqual(bul["sensei"]["etiket"], "SENSEI")
        self.assertEqual(bul["sensei"]["rol"], "Maestro'nun ekranlı yardımcısı")   # kendi adı atılır, uzunsa "ve"den önce
        for x in u:
            self.assertLessEqual(len(x["rol"]), panel.ORKESTRA_ROL_EN_COK + 1, x)
            self.assertTrue(x["aciklama"])

    def test_on_bilgi_ayristirma_ve_yedekler(self):
        self.yaz("tirnakli.md", '\ufeff---\r\nname: "tirnakli"\r\ndescription: \'Bir şey yapar. İkinci cümle.\'\r\nmodel: opus\r\n---\r\ngövde\r\n')
        self.yaz("adsiz.md", "---\ndescription: Adı dosyadan alınır\n---\n")
        self.yaz("bozuk.md", "başlık yok\nname: olmaz\n")
        self.yaz(".gizli.md", "---\nname: gizli\n---\n")
        self.yaz("not.txt", "---\nname: txt\n---\n")
        u = {x["ad"]: x for x in panel.orkestra_uyeleri(self.dizin)}
        self.assertEqual(set(u), {"tirnakli", "adsiz", "bozuk"})
        self.assertEqual((u["tirnakli"]["rol"], u["tirnakli"]["model"], u["tirnakli"]["etiket"]), ("Bir şey yapar", "opus", "Tirnakli"))
        self.assertEqual(u["adsiz"]["rol"], "Adı dosyadan alınır")
        self.assertEqual((u["bozuk"]["rol"], u["bozuk"]["model"]), ("", ""))
        self.assertEqual(panel.orkestra_adi("islem"), "İslem")

    def test_onbellek_dosya_degisince_yenilenir(self):
        self.yaz("a.md", "---\nname: a\ndescription: Birinci\n---\n")
        self.assertEqual(panel.orkestra_uyeleri(self.dizin)[0]["rol"], "Birinci")
        self.assertIs(panel.orkestra_uyeleri(self.dizin), panel.orkestra_uyeleri(self.dizin))
        self.yaz("b.md", "---\nname: b\ndescription: İkinci\n---\n")
        self.assertEqual([x["ad"] for x in panel.orkestra_uyeleri(self.dizin)], ["a", "b"])

    def test_okunamayan_dizin_bos(self):
        self.assertEqual(panel.orkestra_uyeleri(os.path.join(self.dizin, "yok")), [])

    def test_uzun_rol_kisalir(self):
        rol, ilk = panel.orkestra_rolu("Çok uzun bir tanım cümlesi olup hiçbir bağlaç içermeyen ve yine de devam edip giden açıklama metni.")
        self.assertTrue(rol.endswith("…"), rol)
        self.assertLessEqual(len(rol), panel.ORKESTRA_ROL_EN_COK + 1)
        self.assertTrue(ilk.startswith("Çok uzun"))


class OrkestraOturum(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.eski_dizin = panel.ORKESTRA_DIZIN
        panel.ORKESTRA_DIZIN = DEPO_AJANLAR
        self.o = panel.Oturum()
        self.o.mesgul = True                       # tur içinde (kendiliğinden tur açılmasın)
        self.ws = WS()
        self.o.baglantilar.add(self.ws)

    async def asyncTearDown(self):
        panel.ORKESTRA_DIZIN = self.eski_dizin

    def son(self):
        return self.ws.orkestra()[-1]

    async def test_alt_ajan_baslar_ve_biter(self):
        await self.o.isle(arac("tu_1", tur="kesif", aciklama="Diskleri tara"))
        s = self.son()
        self.assertEqual([x["uye"] for x in s["suren"]], ["kesif"])
        self.assertEqual((s["suren"][0]["etiket"], s["suren"][0]["ozet"], s["suren"][0]["arkaplan"]), ("Keşif", "Diskleri tara", False))
        self.assertEqual(len(s["uyeler"]), 5)
        self.assertIn("arac", [o["t"] for o in self.ws.olaylar], "konsolun ajan penceresi olayı değişmedi")
        await self.o.isle(arac("tu_2", tur="sensei", aciklama="Zamanlayıcıyı kur"))
        self.assertEqual([x["uye"] for x in self.son()["suren"]], ["kesif", "sensei"])
        await self.o.isle(sonuc("tu_1"))
        self.assertEqual([x["id"] for x in self.son()["suren"]], ["tu_2"])
        await self.o.isle(sonuc("tu_2"))
        self.assertEqual(self.son()["suren"], [])
        z = [o["zaman"] for o in self.ws.orkestra()]
        self.assertEqual(z, sorted(z), "zaman artar: sayfa eski hâli yeninin üstüne yazmaz")

    async def test_uye_olmayan_tur_gecici_satir(self):
        await self.o.isle(arac("tu_g", tur="", aciklama="Genel iş"))
        await self.o.isle(arac("tu_x", tur="Explore"))
        g = {x["id"]: x for x in self.son()["suren"]}
        self.assertEqual((g["tu_g"]["uye"], g["tu_g"]["etiket"]), ("", "Genel amaçlı"))
        self.assertEqual((g["tu_x"]["uye"], g["tu_x"]["etiket"]), ("", "Explore"))

    async def test_arac_cagrisi_orkestraya_girmez(self):
        await self.o.isle({"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "b1", "name": "Bash", "input": {"command": "ls"}}]}})
        self.assertEqual(self.ws.orkestra(), [])
        self.assertEqual(self.o.orkestra_durumu()["suren"], [])

    async def test_arka_plan_ajani_bildirime_kadar_surer(self):
        await self.o.isle(arac("tu_a", tur="arastirma"))
        await self.o.isle(sonuc("tu_a", "Async agent launched successfully. agentId: x"))
        s = self.son()["suren"]
        self.assertEqual((len(s), s[0]["arkaplan"]), (1, True))
        self.assertNotIn("arac_sonuc", [o["t"] for o in self.ws.olaylar], "pencere de açık kalır (eski davranış)")
        await self.o.isle({"type": "system", "subtype": "task_notification", "tool_use_id": "tu_a", "status": "completed", "summary": "bitti"})
        self.assertEqual(self.son()["suren"], [])

    async def test_yenilenen_sayfa_ve_durum_ucu(self):
        await self.o.isle(arac("tu_1", tur="kod", aciklama="Testleri çalıştır"))
        # yeni bağlanan sayfa: aynı hâl; geçen süre sunucuda hesaplanır
        self.o.orkestra["tu_1"]["bas"] -= 75
        s = self.o.orkestra_durumu()
        self.assertEqual((s["suren"][0]["uye"], s["suren"][0]["gecen"] >= 75), ("kod", True))
        eski_oturum, eski_durum = panel.OTURUM, panel.durum
        panel.OTURUM, panel.durum = self.o, lambda: {"surecler": [{"mb": 310, "sn": 42, "komut": "konsol"}]}
        try:
            r = await panel.api_durum({})
            d = json.loads(r.text)
            self.assertEqual(d["surecler"], [{"mb": 310, "sn": 42, "komut": "konsol"}], "Claude süreçleri özeti ayrı kalır")
            self.assertNotIn("kapasite", d, "uzak oturum kapasitesi kaldırıldı (2026-12-10)")
            self.assertEqual((d["orkestra"]["suren"][0]["ozet"], len(d["orkestra"]["uyeler"])), ("Testleri çalıştır", 5))
            r = await panel.api_durum({"masa": object()})     # masa penceresi: yalnız sayılar
            m = json.loads(r.text)["orkestra"]
            self.assertNotIn("uyeler", m)
            self.assertEqual(set(m["suren"][0]), {"id", "tur", "uye", "gecen", "arkaplan", "etiket"})
        finally:
            panel.OTURUM, panel.durum = eski_oturum, eski_durum

    async def test_tur_bitince_on_plandakiler_duser_arka_plan_kalir(self):
        self.o.orkestra["on"] = {"tur": "kesif", "ozet": "", "bas": time.time(), "arkaplan": False}
        self.o.orkestra["arka"] = {"tur": "kod", "ozet": "", "bas": time.time(), "arkaplan": True}
        self.o.orkestra["mcp-1"] = {"tur": "mcp oturumu", "ozet": "", "bas": time.time(), "arkaplan": False}
        await self.o.orkestra_cikar(*[k for k, v in self.o.orkestra.items() if not v.get("arkaplan") and v.get("tur") != "mcp oturumu"])
        self.assertEqual(list(self.o.orkestra), ["arka", "mcp-1"])
        await self.o.kapat()                           # süreç kapandı: sürecin alt ajanları biter, MCP oturumu ayrı süreç
        self.assertEqual(list(self.o.orkestra), ["mcp-1"])
        self.assertEqual([x["id"] for x in self.son()["suren"]], ["mcp-1"])

    async def test_eski_kayit_duser_ve_sinir(self):
        self.o.orkestra["eski"] = {"tur": "kod", "ozet": "", "bas": time.time() - panel.ORKESTRA_SURE - 5, "arkaplan": True}
        self.assertEqual(self.o.orkestra_durumu()["suren"], [])
        for i in range(40):
            await self.o.orkestra_ekle("k%d" % i, "kesif", "")
        self.assertEqual(len(self.o.orkestra), 32)
        await self.o.orkestra_ekle("k39", "kesif", "")   # aynı kimlik ikinci kez eklenmez
        self.assertEqual(len(self.o.orkestra), 32)

    async def test_orkestra_olayi_masaya_gitmez(self):
        import masa
        self.assertIsNone(masa.olay_suz(self.o.orkestra_durumu()))

    def test_statik_baglama(self):
        kok = os.path.join(BURA, "..", "pi", "panel", "static")
        with open(os.path.join(kok, "konsol.js"), encoding="utf-8") as f:
            konsol = f.read()
        for parca in ("case 'orkestra':", "maestro-orkestra", "maestro-cekirdek"):
            self.assertTrue(parca in konsol, "konsol.js: " + parca)
        with open(os.path.join(kok, "app.js"), encoding="utf-8") as f:
            app = f.read()
        for parca in ("maestro-orkestra", "maestro-cekirdek", "d.orkestra"):
            self.assertTrue(parca in app, "app.js: " + parca)
        with open(os.path.join(kok, "index.html"), encoding="utf-8") as f:
            sayfa = f.read()
        for kimlik in ('id="uyeler"', 'id="surecS"', 'id="mik"', 'id="ekBtn"', 'id="kameraBtn"', 'id="dosyaSec"', 'id="kameraSec"',
                       'id="yazi"', 'id="gonder"', 'id="giris"', 'id="ekler"', 'id="ekMenu"'):
            self.assertTrue(kimlik in sayfa, "index.html: " + kimlik)
        self.assertFalse('class="marka"><img' in sayfa, "başlıkta monogram yok (sözcük marka)")
        self.assertFalse('id="uzakD"' in sayfa or "Uzak oturum" in sayfa, "Orkestra kartında uzak oturum satırı yok (2026-12-10)")

    async def test_reddedilen_arac_sonucu_konsolda_turkce(self):
        """Ajan / araç penceresine giden özet: reddedilen araç sonucu kısa Türkçesiyle; öteki hata sonucu aynen (2026-12-14)."""
        await self.o.isle({"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "b1", "name": "Bash",
                                                                         "input": {"command": "maestro-zabbix --help"}}]}})
        await self.o.isle({"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "b1", "is_error": True,
                                                                    "content": AracRedMetni.RED}]}})
        await self.o.isle(sonuc("tu_k", "Exit code 2: kullanım hatası", ust="tu_ust"))
        await self.o.isle(sonuc("tu_d", AracRedMetni.RED))   # hata işaretsiz (ör. okunan dosyanın içeriği): olduğu gibi
        s = [(x["id"], x["ozet"], x["hata"]) for x in self.ws.olaylar if x.get("t") == "arac_sonuc"]
        self.assertEqual(s, [("b1", "Reddedildi: araç çalışmadı.", True), ("tu_k", "Exit code 2: kullanım hatası", False),
                             ("tu_d", panel.kisalt(AracRedMetni.RED, 600), False)])


class AracRedMetni(unittest.TestCase):
    """Claude Code'un reddedilen / durdurulan araç sonucu (baştaki sabit cümleyle tanınır) konsolda "Reddedildi: araç çalışmadı."
    olur; başka hata metinleri aynen kalır. Yalnız gösterim: sonuc_metni modele giden hiçbir şeyi üretmez."""
    RED = ("The user doesn't want to proceed with this tool use. The tool use was rejected (eg. if it was a file edit, the new_string was "
           "NOT written to the file). STOP what you are doing and wait for the user to tell you how to proceed. If the user's choice "
           "reveals a lasting preference, consider saving that to memory for future sessions.")

    def test_red_metni_turkce(self):
        for icerik in (self.RED, [{"type": "text", "text": self.RED}], "\n " + self.RED, self.RED.split(" The tool use")[0]):
            with self.subTest(icerik=str(icerik)[:40]):
                self.assertEqual(panel.sonuc_metni(icerik, True), "Reddedildi: araç çalışmadı.")

    def test_hata_isaretsiz_sonuc_gizlenmez(self):
        """Gözden geçirme (2026-12-14): ret metni yalnız hata işaretli sonuçta tanınır; dış bir içerik (dosya, sayfa, araç çıktısı)
        aynı İngilizce cümleyle başlarsa olduğu gibi görünür."""
        for icerik in (self.RED, [{"type": "text", "text": self.RED}]):
            with self.subTest(icerik=str(icerik)[:40]):
                self.assertEqual(panel.sonuc_metni(icerik), self.RED)
                self.assertEqual(panel.sonuc_metni(icerik, False), self.RED)

    def test_baska_metinler_aynen(self):
        for m in ("Exit code 1\nls: cannot access 'x': No such file or directory", "Permission to use Bash has been denied.",
                  "Kapanış turunda yalnız maestro-hafiza ile hafıza kaydı yapılır; bu araç reddedildi.",
                  "The user doesn't want to take this action right now.", "Hata: The user doesn't want to proceed with this tool use.",
                  "Async agent launched successfully. agentId: x", "kaydedildi: 20261214-x", ""):
            for hata in (False, True):
                with self.subTest(m=m[:40], hata=hata):
                    self.assertEqual(panel.sonuc_metni(m, hata), m)
        self.assertEqual(panel.sonuc_metni("[Subagent hand-back] uyarı\n\nrapor"), "rapor", "alt ajan önekinin atılması aynı")


if __name__ == "__main__":
    unittest.main()
