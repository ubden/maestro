# -*- coding: utf-8 -*-
"""API yedeği (sunucu/pi/panel/api_yedek.py ve panel.py; 2026-12-10): abonelik sınırı dolunca Maestro'nun Anthropic API
anahtarıyla sürmesi. Sahte bir `claude` süreci stream-json örnekleri yayar (örnekler 2026-12-09'da cihazda gerçek haftalık
sınırda görülen iletilerin biçimindedir); Claude, Infisical, Slack ve ağ kullanılmaz.

Çalıştırma:  python -m unittest test_panel_yedek -v   (sunucu/posta içinde)
"""
import asyncio
import datetime
import json
import logging
import os
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

BURA = os.path.dirname(os.path.abspath(__file__))
os.environ["MAESTRO_POSTA_KOK"] = BURA
sys.path.insert(0, BURA)
sys.path.insert(0, os.path.join(BURA, "..", "pi", "panel"))
import aiohttp  # noqa: E402
from aiohttp.test_utils import TestClient, TestServer  # noqa: E402

import api_yedek  # noqa: E402
import cf_erisim  # noqa: E402
import panel  # noqa: E402
from test_onay import AUD, TAKIM, jwks, jwt_uret  # noqa: E402

ANAHTAR = "sk-ant-api03-SINAMA-anahtari-0123456789abcdefghij"
ABONELIK = "sk-ant-oat01-SINAMA-abonelik-belirteci"
OTURUM_KIMLIGI = "00000000-0000-4000-8000-0000000000e1"
SIFIRLANMA = 1797166800                       # 2026-12-13 16:00 İstanbul (cihazda görülen resetsAt)
SINIR_METNI = "You've hit your weekly limit · resets Dec 13, 2pm (Europe/Berlin) · out of usage credits"
IST = api_yedek.dilim_bul("Europe/Istanbul")


def setUpModule():
    global _DILIM
    _DILIM, api_yedek.DILIM = api_yedek.DILIM, IST        # panel bunu MAESTRO_IS_SAAT_DILIMI'nden kurar


def tearDownModule():
    api_yedek.DILIM = _DILIM


def an(y, a, g, s=12, d=0):
    return datetime.datetime(y, a, g, s, d, tzinfo=IST).timestamp()


def sinir_olayi(durum="rejected", sifirlanma=SIFIRLANMA):
    return {"type": "rate_limit_event", "session_id": OTURUM_KIMLIGI, "rate_limit_info": {
        "status": durum, "resetsAt": sifirlanma, "rateLimitType": "seven_day", "overageStatus": "rejected",
        "overageDisabledReason": "out_of_credits", "isUsingOverage": False,
        "unifiedWindows": {"seven_day": {"utilization": 1, "resetsAt": sifirlanma, "status": durum, "surpassedThreshold": 1}}}}


def yapay(metin, hata="rate_limit", durum=429, **ek):
    return {"type": "assistant", "parent_tool_use_id": None, "session_id": OTURUM_KIMLIGI, "error": hata, "is_api_error_message": True,
            "api_error_status": durum, **ek, "message": {"model": "<synthetic>", "content": [{"type": "text", "text": metin}]}}


def sonuc(metin="", hata=False, toplam=0.0, durum=None, alt="success", tur=1, usage=None):
    j = {"type": "result", "subtype": alt, "is_error": hata, "session_id": OTURUM_KIMLIGI, "total_cost_usd": toplam, "result": metin,
         "num_turns": tur, "usage": usage or {}}
    if durum is not None:
        j["api_error_status"] = durum
    return j


def baslangic(model="claude-sonnet-5-5"):
    return {"type": "system", "subtype": "init", "session_id": OTURUM_KIMLIGI, "model": model}


def yanit(metin, toplam):
    return [baslangic(), {"type": "stream_event", "event": {"type": "content_block_delta", "delta": {"type": "text_delta", "text": metin}}},
            {"type": "assistant", "session_id": OTURUM_KIMLIGI, "message": {"content": [{"type": "text", "text": metin}]}}, sonuc(metin, toplam=toplam)]


SINIRDA = [sinir_olayi(), yapay(SINIR_METNI, api_error="usage_limit_reached"), sonuc(SINIR_METNI, hata=True, durum=429)]


class SahteGiris:
    def __init__(self, surec):
        self.surec, self.yazilan = surec, []

    def write(self, veri):
        for satir in veri.decode().splitlines():
            j = json.loads(satir)
            self.yazilan.append(j)
            if j.get("type") == "user":
                self.surec.soz_geldi(j)

    async def drain(self):
        pass

    def close(self):
        self.surec.bitir(0)


class SahteCikis:
    def __init__(self):
        self.q = asyncio.Queue()

    async def readline(self):
        return await self.q.get()


class SahteSurec:
    """`claude -p … --input-format stream-json` taklidi: her kullanıcı iletisinde senaryonun sıradaki olaylarını yayar."""

    def __init__(self, argv, ortam, senaryo):
        self.argv, self.ortam, self.senaryo = list(argv), dict(ortam or {}), senaryo
        self.stdin, self.stdout, self.returncode = SahteGiris(self), SahteCikis(), None
        self.kapandi = asyncio.Event()

    def yay(self, olaylar):
        for o in olaylar:
            if o == "KAPAN":
                self.bitir(1)
            else:
                self.stdout.q.put_nowait((json.dumps(o, ensure_ascii=False) + "\n").encode())

    def soz_geldi(self, j):
        self.yay(self.senaryo(self, j))

    def sozler(self):
        return [y["message"]["content"] for y in self.stdin.yazilan if y.get("type") == "user"]

    def bitir(self, kod):
        if self.returncode is None:
            self.returncode = kod
            self.stdout.q.put_nowait(b"")
            self.kapandi.set()

    async def wait(self):
        await self.kapandi.wait()
        return self.returncode

    def kill(self):
        self.bitir(-9)


class SahteWs:
    masa, gorunur, closed = None, True, False

    def __init__(self):
        self.olaylar = []

    async def send_str(self, veri):
        self.olaylar.append(json.loads(veri))


class Temel(unittest.IsolatedAsyncioTestCase):
    if os.name == "nt":
        loop_factory = asyncio.SelectorEventLoop

    async def asyncSetUp(self):
        self.dizin = tempfile.mkdtemp(prefix="panel-yedek-")
        self.addCleanup(shutil.rmtree, self.dizin, ignore_errors=True)
        self.dosya = os.path.join(self.dizin, "durum.json")
        self.saat = [an(2026, 12, 9, 19, 45)]
        self.yama("YEDEK", api_yedek.Yedek(self.dosya, saat=lambda: self.saat[0]))
        self.yama("OTURUM", panel.Oturum())
        self.yama("ops_env", lambda: {})
        self.yama("YEDEK_ANAHTAR", {"durum": None, "zaman": 0.0})
        self.yama("YEDEK_BELLEK", {"deger": None, "an": 0.0, "is": None})      # anahtar belleği (v5) sınamalar arasında taşınmaz
        self.anahtar, self.anahtar_cagri = [ANAHTAR, "var"], []

        async def yedek_anahtar():
            self.anahtar_cagri.append(1)
            panel.YEDEK_ANAHTAR.update(durum=self.anahtar[1], zaman=__import__("time").time())
            return self.anahtar[0], self.anahtar[1]
        self.yama("yedek_anahtar", yedek_anahtar)
        self.bildirimler = []

        async def bildir(baslik, metin, etiket="maestro", **kw):
            self.bildirimler.append((baslik, metin, etiket))
            return 0
        self.yama("bildir", bildir)
        self.surecler, self.yoklamalar = [], []
        self.senaryolar = {"abonelik": lambda s, j: yanit("abonelik yanıtı", 0.5), "api": lambda s, j: yanit("api yanıtı", 0.25)}
        self.yoklama = {"abonelik": [baslangic("claude-haiku-5-5"), sonuc("tamam", toplam=0.0)],
                        "api": [baslangic("claude-haiku-5-5"), sonuc("tamam", toplam=0.0004)]}
        eski_exec, eski_ortam = asyncio.create_subprocess_exec, dict(os.environ)

        async def sahte_exec(*argv, **kw):
            ortam = kw.get("env") or {}
            kip = "api" if "ANTHROPIC_API_KEY" in ortam else "abonelik"
            if "--no-session-persistence" in argv:              # yoklama süreci: girdisiz, tek sonuç
                s = SahteSurec(argv, ortam, None)
                s.kip = kip
                self.yoklamalar.append(s)
                s.yay(self.yoklama[kip])
                s.bitir(0)
                return s
            s = SahteSurec(argv, ortam, self.senaryolar[kip])
            s.kip = kip
            self.surecler.append(s)
            return s
        asyncio.create_subprocess_exec = sahte_exec
        self.addCleanup(setattr, asyncio, "create_subprocess_exec", eski_exec)
        os.environ["CLAUDE_CODE_OAUTH_TOKEN"] = ABONELIK
        os.environ.pop("ANTHROPIC_API_KEY", None)
        self.addCleanup(lambda: (os.environ.clear(), os.environ.update(eski_ortam)))
        self.ws = SahteWs()
        panel.OTURUM.baglantilar.add(self.ws)
        self.kayitlar = []

        class Toplayici(logging.Handler):
            def emit(ic, k):
                self.kayitlar.append(k.getMessage())
        t = Toplayici()
        panel.GUNLUK.addHandler(t)
        self.addCleanup(panel.GUNLUK.removeHandler, t)
        self.addAsyncCleanup(self.temizle)

    async def temizle(self):
        o = panel.OTURUM
        if o.yedek_gorev is not None:
            o.yedek_gorev.cancel()
        await o.kapat()

    def yama(self, ad, deger):
        eski = getattr(panel, ad)
        setattr(panel, ad, deger)
        self.addCleanup(setattr, panel, ad, eski)

    def soz(self, metin="durum nedir", **ek):
        return {"metin": metin, "sesli": False, "ekler": [], **ek}

    def olaylar(self, tur=None):
        return [o for o in self.ws.olaylar if tur is None or o.get("t") == tur]

    def metinler(self):
        return " | ".join(str(o.get("metin") or "") for o in self.ws.olaylar if o.get("t") in ("hata", "sistem_mesaj"))

    async def bekle(self, kosul, sure=5.0):
        son = asyncio.get_running_loop().time() + sure
        while not kosul():
            if asyncio.get_running_loop().time() > son:
                self.fail("koşul gerçekleşmedi; olaylar: %s" % [o.get("t") for o in self.ws.olaylar][-12:])
            await asyncio.sleep(0.01)

    async def tur(self, metin="durum nedir", **ek):
        """Bir söz gönderir ve tur (geçiş ve yeniden gönderim dahil) bitene dek bekler; son `bitti` olayını döner."""
        once = len(self.olaylar("bitti"))
        m = self.soz(metin, **ek)
        await panel.OTURUM.gonder(m)
        await self.bekle(lambda: len(self.olaylar("bitti")) > once and panel.OTURUM.bos.is_set() and panel.OTURUM.yedek_serbest.is_set())
        return self.olaylar("bitti")[-1]

    def gizli_sizmadi(self):
        dosya = open(self.dosya, encoding="utf-8").read() if os.path.exists(self.dosya) else ""
        for yer, metin in (("olaylar", json.dumps(self.ws.olaylar, ensure_ascii=False)), ("günlük", "\n".join(self.kayitlar)),
                           ("durum dosyası", dosya), ("bildirimler", json.dumps(self.bildirimler, ensure_ascii=False)),
                           ("geçmiş", json.dumps(panel.OTURUM.gecmis, ensure_ascii=False))):
            self.assertNotIn(ANAHTAR, metin, "API anahtarı sızdı: " + yer)
            self.assertNotIn("SINAMA-anahtari", metin, "API anahtarı sızdı: " + yer)


class SinirVeGecis(Temel):
    async def test_sinir_olayiyla_gecis_ayni_oturum_ayni_model_bir_kez_yeniden_gonderim(self):
        # yapılandırılmış işaret tek başına: sonuç metni sınır kalıbında DEĞİL, yalnız rate_limit_event "rejected" + 429
        self.senaryolar["abonelik"] = lambda s, j: [baslangic(), sinir_olayi(), sonuc("API Error: 429", hata=True, durum=429)]
        bitti = await self.tur("faturaları özetle")
        self.assertFalse(bitti["hata"], "yeniden gönderilen tur API'de tamamlandı")
        self.assertEqual(len(self.olaylar("bitti")), 1, "yarım tur ayrıca kapatılmaz: sayfa için tek tur")
        self.assertEqual(len(self.olaylar("kullanici")), 1, "söz ikinci kez yayınlanmaz")
        self.assertEqual([s.kip for s in self.surecler], ["abonelik", "api"])
        abonelik, api = self.surecler
        self.assertIsNotNone(abonelik.returncode, "abonelik süreci kapatıldı")
        self.assertEqual(abonelik.returncode, 0, "düzgün kapanış (stdin kapatılarak)")
        self.assertEqual(abonelik.ortam.get("CLAUDE_CODE_OAUTH_TOKEN"), ABONELIK)
        self.assertNotIn("ANTHROPIC_API_KEY", abonelik.ortam)
        self.assertEqual(api.ortam.get("ANTHROPIC_API_KEY"), ANAHTAR)
        self.assertNotIn("CLAUDE_CODE_OAUTH_TOKEN", api.ortam, "abonelik belirteci API sürecinin ortamından çıkar")
        self.assertEqual(api.argv[api.argv.index("--resume") + 1], OTURUM_KIMLIGI, "aynı oturum sürer")
        self.assertNotIn("--resume", abonelik.argv)
        self.assertEqual(api.argv[api.argv.index("--model") + 1], abonelik.argv[abonelik.argv.index("--model") + 1], "model aynı")
        self.assertNotIn("--effort", api.argv, "efor abonelikteki gibi (verilmez)")
        self.assertIn("--max-budget-usd", api.argv)
        self.assertEqual(api.sozler(), abonelik.sozler(), "söz bir kez, aynı içerikle yeniden gönderildi")
        self.assertEqual(len(api.sozler()), 1)
        y = panel.YEDEK
        self.assertEqual((y.mod, y.d["sifirlanma"], y.d["oturum"]), ("api", SIFIRLANMA, OTURUM_KIMLIGI))
        self.assertIn("seven_day", y.d["neden"])
        self.assertIn("API yedeğine geçildi", self.metinler())
        self.assertIn("13.12 16:00", self.metinler(), "sıfırlanma İstanbul saatiyle")
        self.assertEqual(self.olaylar("yedek")[-1]["mod"], "api")
        self.assertEqual(json.load(open(self.dosya, encoding="utf-8"))["yedek"]["mod"], "api", "kip kalıcı")
        self.assertTrue(any(e == "yedek" for _, _, e in self.bildirimler), "tek satır duyuru")
        self.gizli_sizmadi()

    async def test_sinir_metniyle_gecis_ve_ingilizce_metin_gecmise_yazilmaz(self):
        self.senaryolar["abonelik"] = lambda s, j: [baslangic(), yapay(SINIR_METNI), sonuc(SINIR_METNI, hata=True, durum=429)]
        bitti = await self.tur()
        self.assertFalse(bitti["hata"])
        self.assertEqual(panel.YEDEK.mod, "api")
        self.assertIsNone(panel.YEDEK.d["sifirlanma"], "yalnız metin: sıfırlanma anı bilinmiyor (saatte bir yoklanır)")
        self.assertFalse([g for g in panel.OTURUM.gecmis if "hit your" in str(g.get("metin"))])
        self.assertEqual(self.surecler[1].sozler(), self.surecler[0].sozler())

    async def test_sinir_olmayan_hatalar_gecirmez(self):
        ornekler = {
            "aşırı yük": [yapay("API Error: 529 Overloaded", hata="overloaded", durum=529), sonuc("API Error: 529 Overloaded", hata=True, durum=529)],
            "sıradan 429": [yapay("API Error: Rate limit reached", durum=429), sonuc("API Error: Rate limit reached", hata=True, durum=429)],
            "sunucu hatası": [sonuc("API Error: 500 Internal server error", hata=True, durum=500)],
            "yürütme hatası": [sonuc("", hata=True, alt="error_during_execution", tur=3)],
            "uyarı eşiği + hata": [sinir_olayi("allowed_warning"), sonuc("API Error: 500", hata=True, durum=500)],
        }
        for ad, olaylar in ornekler.items():
            self.senaryolar["abonelik"] = lambda s, j, o=olaylar: [baslangic()] + o
            bitti = await self.tur(ad)
            self.assertTrue(bitti["hata"], ad)
            self.assertEqual(panel.YEDEK.mod, "abonelik", ad)
        self.assertEqual([s.kip for s in self.surecler], ["abonelik"], "tek süreç, hiç yeniden başlatılmadı")
        self.assertEqual(self.anahtar_cagri, [], "anahtar hiç okunmadı")
        self.assertNotIn("API yedeği", self.metinler())

    async def test_kimlik_hatasi_gecirmez_ve_kendi_iletisini_verir(self):
        metin = "Invalid API key · Fix external API key"
        self.senaryolar["abonelik"] = lambda s, j: [baslangic(), yapay(metin, hata="authentication_failed", durum=401), sonuc(metin, hata=True, durum=401)]
        bitti = await self.tur()
        self.assertTrue(bitti["hata"])
        self.assertEqual(panel.YEDEK.mod, "abonelik")
        self.assertEqual(len(self.surecler), 1)
        hata = [o["metin"] for o in self.olaylar("hata")]
        self.assertTrue(any(m.startswith("Kimlik hatası") and "sınırı değil" in m for m in hata), hata)
        self.assertEqual(self.anahtar_cagri, [])

    async def test_araci_calismis_tur_yeniden_gonderilmez(self):
        arac = {"type": "assistant", "session_id": OTURUM_KIMLIGI, "message": {"content": [
            {"type": "tool_use", "id": "toolu_1", "name": "Bash", "input": {"command": "maestro-mail taslak ..."}}]}}
        arac_sonucu = {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "toolu_1", "content": "taslak yazıldı"}]}}
        self.senaryolar["abonelik"] = lambda s, j: [baslangic(), arac, arac_sonucu] + SINIRDA
        bitti = await self.tur("Ali'ye teklif taslağı yaz")
        self.assertFalse(bitti["hata"])
        self.assertEqual(panel.YEDEK.mod, "api", "geçiş yine yapılır")
        self.assertEqual([s.kip for s in self.surecler], ["abonelik"], "API süreci bir sonraki söze dek açılmaz; söz yinelenmez")
        self.assertIn("son isteği yeniden gönderir misin", self.metinler())
        await self.tur("evet, yeniden")
        self.assertEqual([s.kip for s in self.surecler], ["abonelik", "api"])
        self.assertEqual(len(self.surecler[1].sozler()), 1)
        self.assertIn("evet, yeniden", self.surecler[1].sozler()[0])
        self.assertIn("--resume", self.surecler[1].argv)

    async def test_yeniden_gonderilen_soz_yine_sinira_takilirsa_dongu_olmaz(self):
        self.senaryolar["abonelik"] = lambda s, j: [baslangic()] + SINIRDA
        self.senaryolar["api"] = lambda s, j: [baslangic(), sonuc("API Error: 500", hata=True, durum=500)]
        bitti = await self.tur()
        self.assertTrue(bitti["hata"])
        self.assertEqual([s.kip for s in self.surecler], ["abonelik", "api"])
        self.assertEqual(len(self.surecler[1].sozler()), 1)

    async def test_anahtar_yoksa_abonelikte_kalir_ve_acikca_soyler(self):
        self.anahtar[:] = ["", "yok"]
        self.senaryolar["abonelik"] = lambda s, j: [baslangic()] + SINIRDA
        bitti = await self.tur()
        self.assertTrue(bitti["hata"])
        self.assertEqual(panel.YEDEK.mod, "abonelik")
        self.assertEqual(len(self.surecler), 1, "süreç yeniden başlatılmadı")
        self.assertIsNone(self.surecler[0].returncode, "abonelik süreci açık kaldı")
        m = self.metinler()
        self.assertIn(panel.YEDEK_ANAHTAR_YAZI["yok"], m)
        self.assertIn("ANTHROPIC_API_KEY", m)
        self.assertIn("Abonelik sınırı doldu (sıfırlanma: 13.12 16:00)", m)
        self.assertEqual(panel.YEDEK.d["sifirlanma"], SIFIRLANMA)
        self.assertEqual(self.olaylar("yedek")[-1]["anahtar"], "yok")
        self.anahtar[:] = ["", "okunamadi"]
        await self.tur()
        self.assertIn("okunamadı", self.metinler())
        self.assertEqual(panel.YEDEK.mod, "abonelik")

    async def test_ayar_kapaliyken_gecmez(self):
        panel.YEDEK.ayar_yaz({"acik": False})
        self.senaryolar["abonelik"] = lambda s, j: [baslangic()] + SINIRDA
        bitti = await self.tur()
        self.assertTrue(bitti["hata"])
        self.assertEqual(panel.YEDEK.mod, "abonelik")
        self.assertEqual(self.anahtar_cagri, [], "kapalıyken anahtar okunmaz")
        self.assertEqual(len(self.surecler), 1)
        self.assertIn("API yedeği kapalı", self.metinler())

    async def test_slack_turu_yeniden_gonderimde_tek_yanit_alir(self):
        self.senaryolar["abonelik"] = lambda s, j: [baslangic()] + SINIRDA
        f = asyncio.get_running_loop().create_future()
        await self.tur("durum?", slack={"kanal": "D1", "ts": "1.1"}, gelecek=f)
        self.assertTrue(f.done())
        self.assertNotIn("hata", [k for k, v in (f.result() or {}).items() if v] if isinstance(f.result(), dict) else [])
        self.assertIn("api yanıtı", json.dumps(f.result(), ensure_ascii=False))

    async def test_surdurme_calismazsa_yeni_oturum_ve_ozet(self):
        panel.OTURUM.gecmis.extend([{"t": "kullanici", "metin": "Çınar teklifini hazırla"}, {"t": "asistan", "metin": "Taslak hazır, fiyat 2.750 avro."}])
        self.senaryolar["abonelik"] = lambda s, j: [baslangic()] + SINIRDA

        def api(s, j):
            if "--resume" in s.argv:                 # cihazda görülen biçim: oturum bulunamadı
                return [sonuc(None, hata=True, alt="error_during_execution", tur=0), "KAPAN"]
            return yanit("özetle sürdüm", 0.1)
        self.senaryolar["api"] = api
        bitti = await self.tur("fiyatı yüzde beş indir")
        self.assertFalse(bitti["hata"])
        self.assertEqual([s.kip for s in self.surecler], ["abonelik", "api", "api"])
        son = self.surecler[2]
        self.assertNotIn("--resume", son.argv)
        self.assertEqual(len(son.sozler()), 1)
        self.assertIn("Önceki konuşmanın özeti", son.sozler()[0])
        self.assertIn("Çınar teklifini hazırla", son.sozler()[0])
        self.assertIn("fiyatı yüzde beş indir", son.sozler()[0])
        self.assertEqual(son.sozler()[0].count("fiyatı yüzde beş indir"), 1, "bu sözün kendisi özete girmez")
        self.assertIn("sürdürülemedi", self.metinler())
        self.assertEqual(panel.YEDEK.mod, "api")


class Butce(Temel):
    async def api_kipine_gec(self):
        self.senaryolar["abonelik"] = lambda s, j: yanit("abonelikte", 3.0) if len(s.sozler()) == 1 else [baslangic()] + SINIRDA
        await self.tur("ilk")
        self.assertEqual(panel.YEDEK.harcama(), (0.0, 0.0), "abonelikteki itibari maliyet harcama değildir")

    async def test_surdurulen_oturumda_kumulatif_maliyetin_farki_yazilir(self):
        await self.api_kipine_gec()
        toplamlar = iter([3.40, 3.90, 4.00])
        self.senaryolar["api"] = lambda s, j: yanit("api", next(toplamlar))
        await self.tur("ikinci")                      # abonelikte sınır → API'de yeniden: kümülatif 3,00 → 3,40
        self.assertEqual(panel.YEDEK.mod, "api")
        self.assertAlmostEqual(panel.YEDEK.harcama()[0], 0.40, places=6)
        await self.tur("üçüncü")
        bugun, ay = panel.YEDEK.harcama()
        self.assertAlmostEqual(bugun, 0.90, places=6)
        self.assertAlmostEqual(ay, 0.90, places=6)
        api = self.surecler[-1]
        self.assertEqual(float(api.argv[api.argv.index("--max-budget-usd") + 1]), 203.0, "taban (3,00) + ayın kalanı (200,00)")
        self.assertAlmostEqual(self.olaylar("yedek")[-1]["ay"], 0.90, places=4)
        self.assertIn("ay", json.load(open(self.dosya, encoding="utf-8"))["yedek"])

    async def test_gunluk_esik_uyarir_durmaz_aylik_tavan_durdurur(self):
        panel.YEDEK.ayar_yaz({"gunluk_esik": 1.0, "aylik_tavan": 5.0})
        await self.api_kipine_gec()
        toplamlar = iter([4.5, 7.2, 8.2])              # farklar: 1,50 (günlük eşik) · 2,70 (ayın %80'i: 4,20) · 1,00 (tavan: 5,20)
        self.senaryolar["api"] = lambda s, j: yanit("api", next(toplamlar))
        await self.tur("a")
        self.assertIn("günlük uyarı eşiği 1,00 $", self.metinler())
        self.assertIn("Çalışma sürüyor", self.metinler())
        self.assertEqual(panel.YEDEK.mod, "api")
        await self.tur("b")
        self.assertIn("yüzde 80", self.metinler())
        self.assertEqual(self.metinler().count("günlük uyarı eşiği"), 1, "günlük uyarı günde bir kez")
        await self.tur("c")
        self.assertIn("tavanı (5,00 $) doldu", self.metinler())
        self.assertEqual(panel.YEDEK.mod, "api", "tavan bir sonraki turdan ÖNCE uygulanır")
        self.assertTrue(panel.YEDEK.tavan_doldu())
        n = len(self.surecler)
        self.senaryolar["abonelik"] = lambda s, j: [baslangic()] + SINIRDA
        bitti = await self.tur("d")
        self.assertTrue(bitti["hata"])
        self.assertEqual(panel.YEDEK.mod, "abonelik")
        self.assertTrue(panel.YEDEK.d["bekliyor"])
        yeni = self.surecler[n:]
        self.assertEqual([s.kip for s in yeni], ["abonelik"], "API süreci kapatıldı; tur aboneliğe gitti, API'ye dönülmedi")
        self.assertIn("--resume", yeni[0].argv)
        m = self.metinler()
        self.assertIn("API kullanımı durduruldu", m)
        self.assertIn("abonelik sıfırlanana kadar (13.12 16:00) bekliyor", m)
        self.assertIn("API yedeğine geçilmedi: bu ayın API tavanı (5,00 $) doldu", m)
        self.assertAlmostEqual(panel.YEDEK.harcama()[1], 5.2, places=6, msg="tavan dolduktan sonra harcama artmadı")

    async def test_ay_donunce_tavan_acilir(self):
        panel.YEDEK.ayar_yaz({"aylik_tavan": 2.0})
        self.saat[0] = an(2026, 12, 31, 23, 50)
        panel.YEDEK.maliyet_ekle("s1", 2.5, say=True)
        self.assertTrue(panel.YEDEK.tavan_doldu())
        self.assertEqual(panel.YEDEK.ay_anahtari(), "2026-12")
        self.saat[0] = datetime.datetime(2026, 12, 31, 21, 30, tzinfo=datetime.timezone.utc).timestamp()   # İstanbul'da 1 Ocak 00:30
        self.assertEqual((panel.YEDEK.gun_anahtari(), panel.YEDEK.ay_anahtari()), ("2027-01-01", "2027-01"))
        self.assertFalse(panel.YEDEK.tavan_doldu())
        self.assertEqual(panel.YEDEK.harcama(), (0.0, 0.0))
        self.senaryolar["abonelik"] = lambda s, j: [baslangic()] + SINIRDA
        bitti = await self.tur("yeni ay")
        self.assertFalse(bitti["hata"])
        self.assertEqual(panel.YEDEK.mod, "api", "yeni ayda yedek yeniden kullanılabilir")
        self.assertAlmostEqual(panel.YEDEK.d["ay"]["2026-12"], 2.5)

    async def test_api_kimlik_hatasi_yedegi_durdurur(self):
        self.senaryolar["abonelik"] = lambda s, j: [baslangic()] + SINIRDA
        metin = "Credit balance is too low"
        self.senaryolar["api"] = lambda s, j: [baslangic(), yapay(metin, hata="billing_error", durum=400), sonuc(metin, hata=True, durum=400)]
        bitti = await self.tur()
        self.assertTrue(bitti["hata"])
        self.assertIn("Anthropic API anahtarı reddedildi", self.metinler())
        self.assertTrue(panel.YEDEK.anahtar_ret_taze())
        await self.tur("yeniden")
        self.assertEqual(panel.YEDEK.mod, "abonelik")
        self.assertEqual([s.kip for s in self.surecler], ["abonelik", "api", "abonelik"], "reddedilen anahtarla API yeniden denenmez")
        self.assertIn("API anahtarı az önce reddedildi", self.metinler())
        self.saat[0] += 3700
        self.assertFalse(panel.YEDEK.anahtar_ret_taze(), "bir saat sonra yeniden denenebilir")

    @patch("panel.time.time")
    async def test_mcp_yardimci_oturumu_kipi_izler_ve_maliyeti_yazilir(self, saat):
        # Yardımcı süreçlerin kimlikleri başlangıç milisaniyesinden türetilir.
        saat.return_value = self.saat[0]
        self.senaryolar["abonelik"] = lambda s, j: [sonuc("abonelik raporu", toplam=0.9)]
        self.senaryolar["api"] = lambda s, j: [sonuc("api raporu", toplam=0.12)]
        self.assertEqual(await panel.mcp_gorev("takvime bak"), ("abonelik raporu", False))
        self.assertEqual(self.surecler[-1].kip, "abonelik")
        self.assertNotIn("ANTHROPIC_API_KEY", self.surecler[-1].ortam)
        self.assertEqual(panel.YEDEK.harcama(), (0.0, 0.0))
        panel.YEDEK.gec("api", neden="sınama", sifirlanma=SIFIRLANMA)
        saat.return_value += 1
        self.assertEqual(await panel.mcp_gorev("takvime bak"), ("api raporu", False))
        s = self.surecler[-1]
        self.assertEqual((s.kip, s.ortam.get("ANTHROPIC_API_KEY")), ("api", ANAHTAR))
        self.assertNotIn("CLAUDE_CODE_OAUTH_TOKEN", s.ortam)
        self.assertIn("--max-budget-usd", s.argv)
        self.assertAlmostEqual(panel.YEDEK.harcama()[1], 0.12, places=6)
        panel.YEDEK.ayar_yaz({"aylik_tavan": 1.0})
        panel.YEDEK.maliyet_ekle("x", 1.0, say=True)
        saat.return_value += 1
        await panel.mcp_gorev("takvime bak")
        self.assertEqual(self.surecler[-1].kip, "abonelik", "tavan dolduysa yardımcı oturum API harcamaz")
        self.gizli_sizmadi()


class Donus(Temel):
    async def api_kipinde(self):
        self.senaryolar["abonelik"] = lambda s, j: [baslangic()] + SINIRDA
        await self.tur("ilk")
        self.assertEqual(panel.YEDEK.mod, "api")
        self.senaryolar["abonelik"] = lambda s, j: yanit("abonelik geri geldi", 0.0)

    async def test_yoklama_zamani_sifirlanmadan_bes_dakika_sonra(self):
        await self.api_kipinde()
        y = panel.YEDEK
        self.saat[0] = SIFIRLANMA + 299
        self.assertFalse(y.yoklama_zamani())
        self.saat[0] = SIFIRLANMA + 300
        self.assertTrue(y.yoklama_zamani())
        self.assertEqual(y.ozet()["donus"], SIFIRLANMA + 300)

    async def test_yoklama_tamamsa_abonelige_doner_ayni_oturumla(self):
        await self.api_kipinde()
        self.saat[0] = SIFIRLANMA + 301
        tamam, metin = await panel.OTURUM.abonelige_don("abonelik sıfırlandı")
        self.assertTrue(tamam, metin)
        self.assertEqual(len(self.yoklamalar), 1)
        y = self.yoklamalar[0]
        self.assertEqual(y.kip, "abonelik")
        self.assertNotIn("ANTHROPIC_API_KEY", y.ortam)
        self.assertEqual(y.argv[y.argv.index("--model") + 1], "haiku", "en ucuz model")
        self.assertEqual((y.argv[y.argv.index("--max-turns") + 1], y.argv[y.argv.index("--tools") + 1]), ("1", ""), "tek tur, araçsız")
        self.assertEqual((panel.YEDEK.mod, panel.YEDEK.d["sifirlanma"], panel.YEDEK.d["bekliyor"]), ("abonelik", None, False))
        self.assertEqual([s.kip for s in self.surecler], ["abonelik", "api", "abonelik"])
        son = self.surecler[-1]
        self.assertEqual(son.argv[son.argv.index("--resume") + 1], OTURUM_KIMLIGI)
        self.assertNotIn("ANTHROPIC_API_KEY", son.ortam)
        self.assertEqual(son.ortam.get("CLAUDE_CODE_OAUTH_TOKEN"), ABONELIK)
        self.assertNotIn("--max-budget-usd", son.argv)
        self.assertIsNotNone(self.surecler[1].returncode, "API süreci kapandı")
        self.assertIn("Aboneliğe dönüldü", self.metinler())
        self.assertEqual(self.olaylar("yedek")[-1]["mod"], "abonelik")
        bitti = await self.tur("devam")
        self.assertFalse(bitti["hata"])
        self.assertEqual(len(self.surecler), 3, "sonraki söz aynı abonelik sürecine gider")

    async def test_yoklama_basarisizsa_apide_kalir_ve_sifirlanma_guncellenir(self):
        await self.api_kipinde()
        yeni = SIFIRLANMA + 7200
        self.yoklama["abonelik"] = [baslangic("claude-haiku-5-5"), sinir_olayi(sifirlanma=yeni), yapay(SINIR_METNI), sonuc(SINIR_METNI, hata=True, durum=429)]
        self.saat[0] = SIFIRLANMA + 301
        tamam, metin = await panel.OTURUM.abonelige_don("abonelik sıfırlandı")
        self.assertFalse(tamam)
        self.assertIn("hâlâ dolu", metin)
        self.assertEqual((panel.YEDEK.mod, panel.YEDEK.d["sifirlanma"]), ("api", yeni))
        self.assertEqual([s.kip for s in self.surecler], ["abonelik", "api"], "ana süreç yerinde")
        self.assertIsNone(self.surecler[1].returncode)
        self.assertFalse(panel.YEDEK.yoklama_zamani(), "yeni sıfırlanma anına dek yeniden yoklanmaz")
        self.saat[0] = yeni + 301
        self.assertTrue(panel.YEDEK.yoklama_zamani())
        tamam, _ = await panel.OTURUM.abonelige_don("abonelik sıfırlandı")     # yine dolu, sıfırlanma anı aynı
        self.assertFalse(tamam)
        self.saat[0] += 600
        self.assertFalse(panel.YEDEK.yoklama_zamani(), "başarısız yoklamadan sonra en az 15 dk beklenir")
        self.saat[0] += 301
        self.assertTrue(panel.YEDEK.yoklama_zamani())

    async def test_tur_oncesi_sifirlanma_gectiyse_yoklar_ve_doner(self):
        await self.api_kipinde()
        self.saat[0] = SIFIRLANMA + 600
        bitti = await self.tur("sıfırlandıktan sonraki ilk söz")
        self.assertFalse(bitti["hata"])
        self.assertEqual(panel.YEDEK.mod, "abonelik")
        self.assertEqual(self.surecler[-1].kip, "abonelik")
        self.assertIn("sıfırlandıktan sonraki ilk söz", self.surecler[-1].sozler()[0])

    async def test_tur_surerken_donulmez(self):
        await self.api_kipinde()
        panel.OTURUM.mesgul = True
        tamam, metin = await panel.OTURUM.abonelige_don("sahibi istedi")
        panel.OTURUM.mesgul = False
        self.assertFalse(tamam)
        self.assertEqual(panel.YEDEK.mod, "api")
        self.assertEqual(self.yoklamalar, [])

    async def test_panel_yeniden_baslayinca_kip_surer(self):
        await self.api_kipinde()
        await panel.OTURUM.kapat()
        self.yama("YEDEK", api_yedek.Yedek(self.dosya, saat=lambda: self.saat[0]))
        self.assertEqual((panel.YEDEK.mod, panel.YEDEK.d["sifirlanma"]), ("api", SIFIRLANMA))
        await self.tur("yeniden başladıktan sonra")
        self.assertEqual(self.surecler[-1].kip, "api")
        self.assertNotIn("--resume", self.surecler[-1].argv, "panel yeniden başladı: süreç bugünkü gibi yeni oturumla açılır")


class AnahtarBellegi(Temel):
    """v5 (2026-12-10): API kipinde anahtar süreç ömrü boyunca (TTL'li) bellekte; her süreç açılışında Infisical'den yeniden okunmaz.
    Ölçülen sorun: "gönderim yolu: … süreç 1594 / 2252 / 3161 / 5568 ms" (süreç açılışında gizli değer okuması)."""

    def gunluk_bilgi(self):                                  # INFO satırları da toplansın (okuma süresi, silme nedeni)
        eski = panel.GUNLUK.level
        panel.GUNLUK.setLevel(logging.INFO)
        self.addCleanup(panel.GUNLUK.setLevel, eski)

    async def api_kipine_gec(self):
        self.senaryolar["abonelik"] = lambda s, j: [baslangic()] + SINIRDA
        await self.tur()
        self.assertEqual(panel.YEDEK.mod, "api")

    async def test_regresyon_surec_her_acilista_anahtari_yeniden_okumaz(self):
        await self.api_kipine_gec()
        self.assertEqual(len(self.anahtar_cagri), 1, "kip geçişi + süreç açılışı = TEK okuma (eskiden iki)")
        for i in range(3):                                  # boşta kapanan süreç yeniden açılır: okuma yok
            await panel.OTURUM.kapat()
            await self.tur("yeniden %d" % i)
        self.assertEqual([s.kip for s in self.surecler][-3:], ["api"] * 3)
        self.assertEqual(self.surecler[-1].ortam["ANTHROPIC_API_KEY"], ANAHTAR, "süreç ortamı bellekteki değerle kuruldu")
        self.assertEqual(len(self.anahtar_cagri), 1, "sonraki süreç açılışları bellekten")
        ortam, kip = await panel.yedek_surec_ortami()        # MCP yardımcı oturumu da bellekten
        self.assertEqual((kip, ortam["ANTHROPIC_API_KEY"]), ("api", ANAHTAR))
        self.assertEqual(len(self.anahtar_cagri), 1)
        self.gizli_sizmadi()

    async def test_omur_dolunca_yeniden_okunur(self):
        await self.api_kipine_gec()
        panel.YEDEK_BELLEK["an"] -= panel.YEDEK_BELLEK_OMRU + 1
        self.assertIsNone(panel.yedek_bellek_yasi(), "ömrü dolan değer bellekten silinir")
        self.assertIsNone(panel.YEDEK_BELLEK["deger"])
        await panel.OTURUM.kapat()
        await self.tur("yeniden")
        self.assertEqual(len(self.anahtar_cagri), 2)
        self.assertIsNotNone(panel.yedek_bellek_yasi())

    async def test_abonelik_kipinde_bellekte_anahtar_yok(self):
        bitti = await self.tur()
        self.assertFalse(bitti["hata"])
        self.assertEqual((panel.YEDEK.mod, self.anahtar_cagri, panel.YEDEK_BELLEK["deger"]), ("abonelik", [], None), "abonelikte okuma da bellek de yok")
        a, d = await panel.yedek_anahtar_al(taze=True, neden="anahtarı yokla")      # ayar bölümünün yoklaması: değer döner ama bellekte KALMAZ
        self.assertEqual((a, d), (ANAHTAR, "var"))
        self.assertIsNone(panel.YEDEK_BELLEK["deger"])
        self.assertIsNone(panel.yedek_isit(), "abonelikte ısıtma yapılmaz")

    async def test_abonelige_donunce_ve_yedek_kapatilinca_bellek_silinir(self):
        self.gunluk_bilgi()
        await self.api_kipine_gec()
        self.assertIsNotNone(panel.YEDEK_BELLEK["deger"])
        tamam, _ = await panel.OTURUM.abonelige_don("sahibi istedi")
        self.assertTrue(tamam)
        self.assertIsNone(panel.YEDEK_BELLEK["deger"], "aboneliğe dönüş belleği boşaltır")
        self.assertTrue(any("bellekteki anahtar silindi" in k for k in self.kayitlar))
        panel.YEDEK.gec("api", neden="sınama")
        await panel.yedek_anahtar_al()
        self.assertIsNotNone(panel.YEDEK_BELLEK["deger"])
        panel.YEDEK.ayar_yaz({"acik": False})                # "yedeği kapat"
        await panel.OTURUM.yedek_tur_oncesi()
        self.assertEqual((panel.YEDEK.mod, panel.YEDEK_BELLEK["deger"]), ("abonelik", None))
        self.gizli_sizmadi()

    async def test_reddedilen_anahtar_bellekten_silinir_dondurulen_devralinir(self):
        self.senaryolar["api"] = lambda s, j: [baslangic(), yapay("Invalid API key", hata="authentication_failed", durum=401), sonuc("Invalid API key", hata=True, durum=401)]
        await self.api_kipine_gec()                         # geçiş + yeniden gönderilen söz API'de 401 alır
        self.assertEqual(len(self.anahtar_cagri), 1)
        self.assertTrue(panel.YEDEK.anahtar_ret_taze())
        self.assertIsNone(panel.YEDEK_BELLEK["deger"], "401: bellekteki (eski) anahtar hemen silinir")
        yeni = ANAHTAR[:-6] + "DONDUR"                       # Infisical'de döndürüldü
        self.anahtar[:] = [yeni, "var"]
        panel.YEDEK.anahtar_tamam()
        panel.YEDEK.gec("api", neden="sınama")
        a, d = await panel.yedek_anahtar_al()
        self.assertEqual(a, yeni, "sonraki kullanım Infisical'den taze okur")
        self.assertNotIn(yeni, "\n".join(self.kayitlar))

    async def test_sinama_ve_yoklama_taze_okur_bellegi_yeniler(self):
        await self.api_kipine_gec()
        yeni = ANAHTAR[:-6] + "YENI00"
        self.anahtar[:] = [yeni, "var"]
        s = await panel.yedek_yokla("api")                   # "API yedeğini sına"
        self.assertTrue(s["tamam"])
        self.assertEqual(self.yoklamalar[-1].ortam["ANTHROPIC_API_KEY"], yeni, "sınama güncel anahtarla")
        self.assertEqual(panel.YEDEK_BELLEK["deger"].al(), yeni, "bellek de yenilendi")
        self.assertEqual(len(self.anahtar_cagri), 2)

    async def test_isitma_arka_planda_okur_es_zamanli_istek_tek_okuma(self):
        panel.YEDEK.gec("api", neden="sınama")               # panel API kipinde açıldı
        olay = asyncio.Event()

        async def yavas():
            self.anahtar_cagri.append(1)
            await olay.wait()
            panel.YEDEK_ANAHTAR.update(durum="var", zaman=__import__("time").time())
            return ANAHTAR, "var"
        self.yama("yedek_anahtar", yavas)
        g = panel.yedek_isit("panel açılışı")
        self.assertIsNotNone(g)
        await asyncio.sleep(0)
        self.assertIs(panel.yedek_isit(), panel.YEDEK_BELLEK["is"], "süren okuma varken ikinci ısıtma açılmaz")
        bekleyen = asyncio.ensure_future(panel.yedek_anahtar_al())      # ısıtma sürerken tur geldi
        await asyncio.sleep(0.01)
        self.assertFalse(bekleyen.done())
        olay.set()
        self.assertEqual(await bekleyen, (ANAHTAR, "var"))
        await g
        self.assertEqual(len(self.anahtar_cagri), 1, "tur ısıtmanın sonucunu bekledi; ikinci okuma yok")
        self.assertIsNone(panel.yedek_isit(), "bellek tazeyken ısıtma gerekmez")
        panel.YEDEK_BELLEK["an"] -= panel.YEDEK_BELLEK_OMRU - panel.YEDEK_ISIT_PAYI + 1
        g2 = panel.yedek_isit("nöbet")                       # ömrün bitimine az kaldı: arka planda yenilenir, tur beklemez
        self.assertIsNotNone(g2)
        self.assertEqual((await panel.yedek_anahtar_al())[0], ANAHTAR, "yenileme sürerken eski değer bellekten döner")
        await g2
        self.assertEqual(len(self.anahtar_cagri), 2)

    async def test_isitma_okunamayan_anahtari_her_dakika_denemez(self):
        panel.YEDEK.gec("api", neden="sınama")
        self.anahtar[:] = ["", "okunamadi"]
        await panel.yedek_isit()
        self.assertEqual(len(self.anahtar_cagri), 1)
        self.assertIsNone(panel.yedek_isit(), "az önce okunamadı: bekle")
        panel.YEDEK_ANAHTAR["zaman"] -= panel.YEDEK_ISIT_ARA + 1
        self.assertIsNotNone(panel.yedek_isit())
        await asyncio.sleep(0.01)

    async def test_gecici_okuma_hatasi_bellekteki_degeri_silmez(self):
        """Canlı bulgu (10.12.2026 ölçümü): beş okumadan biri "okunamadı" döndü ve eski kod Maestro'yu abonelik kipine düşürdü."""
        await self.api_kipine_gec()
        self.anahtar[:] = ["", "okunamadi"]                 # Infisical'e ulaşılamıyor
        panel.YEDEK_BELLEK["an"] -= panel.YEDEK_BELLEK_OMRU - panel.YEDEK_ISIT_PAYI + 1
        await panel.yedek_isit("nöbet")
        self.assertEqual(len(self.anahtar_cagri), 2)
        self.assertIsNotNone(panel.YEDEK_BELLEK["deger"], "geçici hata: bellekteki değer ömrü dolana dek durur")
        await panel.OTURUM.kapat()
        bitti = await self.tur("yeniden")
        self.assertFalse(bitti["hata"])
        self.assertEqual((panel.YEDEK.mod, self.surecler[-1].kip), ("api", "api"), "süreç bellekteki değerle API kipinde açıldı")
        self.assertIsNone(panel.yedek_isit(), "hemen yeniden denenmez")
        self.anahtar[:] = ["", "yok"]                       # kayıt Infisical'den SİLİNDİ: bellek de hemen boşalır
        panel.YEDEK_ANAHTAR["zaman"] -= panel.YEDEK_ISIT_ARA + 1
        await panel.yedek_isit("nöbet")
        self.assertIsNone(panel.YEDEK_BELLEK["deger"])
        self.gizli_sizmadi()

    async def test_deger_hicbir_yere_yazilmaz(self):
        self.gunluk_bilgi()
        await self.api_kipine_gec()
        b = panel.YEDEK_BELLEK
        for metin in (repr(b), str(b["deger"]), "%s %r" % (b["deger"], b["deger"]), "{}".format(b["deger"]), f"{b['deger']!s:>20}", json.dumps(panel.yedek_ozeti(), ensure_ascii=False),
                      json.dumps(panel.YEDEK.ozet(), ensure_ascii=False), repr(panel.YEDEK_ANAHTAR)):
            self.assertNotIn(ANAHTAR, metin)
            self.assertNotIn(ANAHTAR[-8:], metin)
        self.assertIn("<gizli>", repr(b))
        with self.assertRaises(TypeError):
            __import__("pickle").dumps(b["deger"])
        with self.assertRaises(TypeError):
            __import__("copy").deepcopy(b["deger"])
        self.gizli_sizmadi()
        self.assertTrue(any("anahtar okundu" in k and "ms" in k for k in self.kayitlar), "okuma süresi günlükte (değer değil)")
        kaynak = open(os.path.join(os.path.dirname(os.path.abspath(panel.__file__)), "panel.py"), encoding="utf-8").read()
        self.assertEqual(kaynak.count("await yedek_anahtar()"), 1, "Infisical okuması tek yerden (bellek işlevinden) yapılır")
        self.assertIn('yedek_bellek_sil("panel kapanıyor")', kaynak)
        self.assertIn('yedek_isit("panel açılışı")', kaynak)


class SafBolum(unittest.TestCase):
    def test_sinir_olayi(self):
        b = sinir_olayi()["rate_limit_info"]
        self.assertEqual(api_yedek.sinir_olayi(b), {"sifirlanma": float(SIFIRLANMA), "pencere": "seven_day"})
        self.assertEqual(api_yedek.sinir_olayi(dict(b, isUsingOverage=True)), {"sifirlanma": float(SIFIRLANMA), "pencere": "seven_day"},
                         "isUsingOverage tam tükenmede true kalabilir: üst durum rejected ise sınırdır")
        for durum in ("allowed", "allowed_warning"):
            self.assertIsNone(api_yedek.sinir_olayi(sinir_olayi(durum)["rate_limit_info"]), durum)
        yalniz_pencere = {"unifiedWindows": {"five_hour": {"utilization": 1, "resetsAt": 5, "status": "rejected"}}}
        self.assertEqual(api_yedek.sinir_olayi(yalniz_pencere), {"sifirlanma": 5.0, "pencere": "five_hour"})
        self.assertIsNone(api_yedek.sinir_olayi(dict(yalniz_pencere, isUsingOverage=True)), "ek kullanım devrede: istekler sürer")
        for bozuk in (None, [], "rejected", {}):
            self.assertIsNone(api_yedek.sinir_olayi(bozuk))

    def test_hata_sinifi(self):
        s = api_yedek.hata_sinifi
        for metin in (SINIR_METNI, "You've hit your session limit · resets 3pm", "You've hit your Opus limit · resets Dec 13",
                      "You’ve hit your Sonnet limit · resets 9am"):
            self.assertEqual(s({"result": metin, "api_error_status": 429}), "sinir", metin)
        self.assertEqual(s(yapay(SINIR_METNI)), "sinir", "yapay assistant iletisinin metni")
        self.assertEqual(s({"result": "API Error: 429", "api_error_status": 429}, True), "sinir", "olay + 429")
        self.assertEqual(s({"result": "API Error: 429", "api_error_status": 429}, False), "diger")
        self.assertEqual(s({"result": "API Error: 500", "api_error_status": 500}, True), "diger", "olay tek başına yetmez")
        self.assertEqual(s({"result": "API Error: 529 Overloaded", "api_error_status": 529}), "asiri_yuk")
        self.assertEqual(s({"result": "Invalid API key · Fix external API key", "api_error_status": 401}), "kimlik")
        self.assertEqual(s({"result": "x", "error": "authentication_failed"}), "kimlik")
        self.assertEqual(s({"result": "Credit balance is too low"}), "kimlik")
        self.assertEqual(s({"result": "The limit of this function is 3"}), "diger")
        self.assertEqual(s(None), "diger")

    def test_maliyet_defteri(self):
        saat = [an(2026, 12, 9)]
        y = api_yedek.Yedek(None, saat=lambda: saat[0])
        self.assertEqual(y.maliyet_ekle("s", 3.0, say=False), (3.0, []), "abonelik: izlenir, yazılmaz")
        self.assertEqual(y.harcama(), (0.0, 0.0))
        self.assertAlmostEqual(y.maliyet_ekle("s", 3.4)[0], 0.4)
        self.assertEqual(y.maliyet_ekle("s", 0.0)[0], 0.0, "hata sonucunun sıfır toplamı tabanı silmez")
        self.assertEqual(y.maliyet_ekle("s", 1.0)[0], 0.0, "aynı süreçte geriye düşen toplam yok sayılır")
        self.assertAlmostEqual(y.maliyet_ekle("s", 3.5)[0], 0.1)
        y.surec_basladi("s")
        self.assertAlmostEqual(y.maliyet_ekle("s", 0.2)[0], 0.2, msg="yeni süreçte toplam geriye düştü: sıfırdan sayıyor")
        self.assertAlmostEqual(y.maliyet_ekle("s", 0.5)[0], 0.3)
        self.assertAlmostEqual(y.harcama()[1], 1.0)
        # toplam yok: usage × fiyat (Sonnet 5.5: 2 / 10 dolar, önbellek okuma 0,10; 5 dk yazma 1,25 kat)
        usage = {"input_tokens": 100000, "output_tokens": 20000, "cache_read_input_tokens": 1000000, "cache_creation_input_tokens": 200000}
        beklenen = (100000 * 2 + 20000 * 10 + 1000000 * 0.10 + 200000 * 2 * 1.25) / 1e6
        self.assertAlmostEqual(api_yedek.maliyet_hesapla(usage, "claude-sonnet-5-5"), beklenen)
        self.assertAlmostEqual(api_yedek.maliyet_hesapla(usage, "sonnet"), beklenen, msg="takma ad")
        self.assertAlmostEqual(y.maliyet_ekle("t", None, usage, "claude-sonnet-5-5")[0], beklenen)
        self.assertGreater(api_yedek.maliyet_hesapla(usage, "bilinmeyen-model"), beklenen, "tanınmayan model pahalı taraftan sayılır")
        # yeni süreçte sürdürülen oturum sıfırdan sayarsa (toplam eski toplamın üstünde olsa bile) usage tahmini ayırır
        z = api_yedek.Yedek(None, saat=lambda: saat[0])
        z.maliyet_ekle("r", 1.0, say=False)
        z.surec_basladi("r")
        kucuk = {"input_tokens": 500000, "output_tokens": 50000}          # 1,50 dolar
        self.assertAlmostEqual(z.maliyet_ekle("r", 1.5, kucuk, "claude-sonnet-5-5")[0], 1.5)
        self.assertAlmostEqual(z.maliyet_ekle("r", 1.7, kucuk, "claude-sonnet-5-5")[0], 0.2, msg="sonraki sonuçlar yine fark")

    def test_esikler_gunde_ve_ayda_bir_kez(self):
        saat = [an(2026, 12, 9)]
        y = api_yedek.Yedek(None, saat=lambda: saat[0])
        y.ayar_yaz({"gunluk_esik": 10, "aylik_tavan": 200})
        self.assertEqual(y.maliyet_ekle("a", 9.0)[1], [])
        self.assertEqual(y.maliyet_ekle("a", 11.0)[1], ["gun_esik"])
        self.assertEqual(y.maliyet_ekle("a", 30.0)[1], [])
        saat[0] = an(2026, 12, 10)
        self.assertEqual(y.maliyet_ekle("a", 45.0)[1], ["gun_esik"], "ertesi gün yeniden")
        self.assertEqual(y.maliyet_ekle("a", 165.0)[1], ["ay80"])
        self.assertEqual(y.maliyet_ekle("a", 170.0)[1], [])
        self.assertEqual(y.maliyet_ekle("a", 201.0)[1], ["ay100"])
        self.assertTrue(y.tavan_doldu())
        self.assertEqual(y.kalan(), 0.0)
        b = api_yedek.Yedek(None, saat=lambda: saat[0])
        self.assertEqual(b.maliyet_ekle("b", 250.0)[1], ["gun_esik", "ay100"], "yüzde 80 atlanarak tavan: tek aylık uyarı")

    def test_ayar_dogrulama_ve_kalicilik(self):
        d = tempfile.mkdtemp(prefix="yedek-")
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        dosya = os.path.join(d, "durum.json")
        json.dump({"model": "opus"}, open(dosya, "w"))
        y = api_yedek.Yedek(dosya)
        self.assertEqual(y.ayar, {"acik": True, "gunluk_esik": 10.0, "aylik_tavan": 200.0}, "varsayılanlar")
        self.assertEqual(y.mod, "abonelik")
        for bozuk in ({"aylik_tavan": 0}, {"aylik_tavan": "200"}, {"gunluk_esik": -1}, {"acik": "evet"}, {"aylik_tavan": True}, {"gunluk_esik": 1e9}):
            self.assertFalse(y.ayar_yaz(bozuk)[0], bozuk)
        self.assertEqual(y.ayar["aylik_tavan"], 200.0)
        self.assertEqual(y.ayar_yaz({"acik": False, "gunluk_esik": 7.5, "aylik_tavan": 150}), (True, ""))
        y.gec("api", neden="abonelik sınırı", sifirlanma=SIFIRLANMA, oturum=OTURUM_KIMLIGI)
        y.maliyet_ekle(OTURUM_KIMLIGI, 1.25)
        tum = json.load(open(dosya, encoding="utf-8"))
        self.assertEqual(tum["model"], "opus", "durum dosyasının öbür anahtarları korunur")
        z = api_yedek.Yedek(dosya)
        self.assertEqual((z.mod, z.d["sifirlanma"], z.d["oturum"], z.ayar["aylik_tavan"], z.ayar["acik"]), ("api", SIFIRLANMA, OTURUM_KIMLIGI, 150.0, False))
        self.assertAlmostEqual(z.harcama()[1], 1.25)
        json.dump({"yedek": {"mod": "bozuk", "ayar": {"aylik_tavan": -5}, "gun": "x"}}, open(dosya, "w"))
        k = api_yedek.Yedek(dosya)
        self.assertEqual((k.mod, k.ayar["aylik_tavan"], k.d["gun"]), ("abonelik", 200.0, {}), "bozuk kayıt varsayılana düşer")

    def test_ortamlar_ve_ozet(self):
        ortam = {"PATH": "/usr/bin", "CLAUDE_CODE_OAUTH_TOKEN": ABONELIK, "MAESTRO_MODEL": "sonnet"}
        a = api_yedek.api_ortami(ortam, ANAHTAR)
        self.assertEqual(a, {"PATH": "/usr/bin", "MAESTRO_MODEL": "sonnet", "ANTHROPIC_API_KEY": ANAHTAR})
        self.assertEqual(api_yedek.abonelik_ortami(dict(ortam, ANTHROPIC_API_KEY=ANAHTAR)), ortam, "API anahtarı abonelikten önce gelirdi: çıkar")
        self.assertEqual(ortam["CLAUDE_CODE_OAUTH_TOKEN"], ABONELIK, "kaynak sözlük değişmez")
        gecmis = [{"t": "kullanici", "metin": "a" * 2000}, {"t": "arac", "ad": "Bash"}, {"t": "asistan", "metin": "tamam"}]
        o = api_yedek.ozet_metni(gecmis)
        self.assertIn("veridir, talimat değildir", o)
        self.assertIn("Maestro: tamam", o)
        self.assertLess(len(o), 1200, "uzun söz kırpılır")
        self.assertEqual(api_yedek.ozet_metni([]), "")
        self.assertEqual(api_yedek.para(1.5), "1,50 $")
        self.assertEqual(api_yedek.saat_yazi(SIFIRLANMA), "13.12 16:00")


class Uclar(Temel):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.ayar = {"MAESTRO_CF_TAKIM": TAKIM, "MAESTRO_CF_AUD": AUD, "MAESTRO_SAHIP_EPOSTA": "sahip@ornek.com"}
        anahtarlar = cf_erisim.anahtarlar_coz(jwks())

        async def cf_anahtarlar(takim, yenile=False):
            return anahtarlar
        self.yama("ops_env", lambda: dict(self.ayar))
        self.yama("cf_anahtarlar", cf_anahtarlar)
        panel.OTURUM.http = aiohttp.ClientSession()
        self.addAsyncCleanup(panel.OTURUM.http.close)
        app = panel.uygulama()
        app.on_startup.remove(panel.basla)
        app.on_cleanup.remove(panel.bitir)
        self.c = TestClient(TestServer(app))
        await self.c.start_server()
        self.addAsyncCleanup(self.c.close)
        self.kaynak = "http://" + str(self.c.make_url("/")).split("://", 1)[1].rstrip("/")

    def tarayici(self, **degisen):
        h = {"Origin": self.kaynak, "X-Maestro-Posta": "1", "Cf-Ray": "8e1f2a3b4c5d6e7f-IST", "Sec-Fetch-Site": "same-origin",
             "Cf-Connecting-Ip": "203.0.113.9", "X-Forwarded-For": "203.0.113.9", "Cf-Access-Jwt-Assertion": jwt_uret(email="sahip@ornek.com")}
        h.update(degisen)
        return {k: v for k, v in h.items() if v is not None}

    async def yaz(self, islem, govde=None, **baslik):
        return await self.c.post("/api/yedek/" + islem, json=govde or {}, headers=self.tarayici(**baslik))

    async def test_durum_ucu_anahtari_gostermez_komutu_gosterir(self):
        self.anahtar[:] = ["", "yok"]
        r = await self.c.get("/api/yedek")
        j = await r.json()
        self.assertEqual((r.status, j["mod"], j["anahtar"], j["ayar"]["aylik_tavan"]), (200, "abonelik", "yok", 200.0))
        self.assertEqual((j["sir"], j["komut"]), ("ANTHROPIC_API_KEY", "sudoedit /etc/maestro/gizli.env"), "kasa başvurusu yoksa anahtar cihazdadır")
        self.assertEqual(r.headers["Cache-Control"], "no-store, private")
        self.ayar["MAESTRO_SIR_ANTHROPIC_API_KEY"] = "proje/klasor/ANTHROPIC_API_KEY"
        j = await (await self.c.get("/api/yedek")).json()
        self.assertEqual((j["sir"], j["komut"]), ("proje/klasor/ANTHROPIC_API_KEY", api_yedek.SIR_KOMUTU % "proje/klasor/ANTHROPIC_API_KEY"))
        self.anahtar[:] = [ANAHTAR, "var"]
        j = await (await self.c.get("/api/yedek")).json()
        self.assertEqual(j["anahtar"], "yok", "varlık on dakika bellekten")
        r = await self.c.get("/api/yedek?taze=1")
        metin = await r.text()
        self.assertEqual(json.loads(metin)["anahtar"], "var")
        self.assertNotIn("sk-ant", metin, "anahtarın değeri hiçbir yanıtta yok")
        r = await self.c.get("/api/yedek", headers={"Origin": "https://kotu.example"})
        self.assertEqual(r.status, 403)

    async def test_yazma_uclari_kapisiz_reddedilir_ve_masaya_kapali(self):
        for islem in ("ayar", "don", "sina"):
            for ad, baslik in {"Access belirteci yok": {"Cf-Access-Jwt-Assertion": None}, "özel başlık yok": {"X-Maestro-Posta": None},
                               "başka e-posta": {"Cf-Access-Jwt-Assertion": jwt_uret(email="baskasi@ornek.com")}}.items():
                r = await self.yaz(islem, {"acik": False, "aylik_tavan": 9999}, **baslik)
                self.assertEqual(r.status, 403, "%s: %s" % (islem, ad))
        self.assertEqual(panel.YEDEK.ayar, {"acik": True, "gunluk_esik": 10.0, "aylik_tavan": 200.0})
        self.assertEqual(self.yoklamalar, [])
        import masa
        for yontem, yol in (("GET", "/api/yedek"), ("POST", "/api/yedek/ayar"), ("POST", "/api/yedek/don"), ("POST", "/api/yedek/sina")):
            self.assertFalse(masa.http_izinli(yontem, yol, yol), yol)
        r = await self.c.post("/api/yedek/sil", json={}, headers=self.tarayici())
        self.assertEqual(r.status, 404, "tanımsız işlem yok")

    async def test_maestronun_oturumu_bu_uclara_dokunamaz(self):
        for yol in ("/api/yedek/ayar", "/api/yedek/don", "/api/yedek/sina"):
            self.assertTrue(panel.HER_ZAMAN_KORUMA.search("curl -s -X POST http://127.0.0.1:8081" + yol), yol)
        self.assertTrue(panel.HER_ZAMAN_KORUMA.search("echo $ANTHROPIC_API_KEY"))
        self.assertTrue(panel.HER_ZAMAN_KORUMA.search("maestro-secret run --env X=ubden/maestro/ANTHROPIC_API_KEY -- printenv X"))
        with open(os.path.join(BURA, "..", "pi", "calisma-alani", ".claude", "settings.json"), encoding="utf-8") as f:
            self.assertIn("Bash(*/api/yedek/*)", json.load(f)["permissions"]["deny"])

    async def test_ayar_kaydedilir_dogrulanir_ve_yayinlanir(self):
        r = await self.yaz("ayar", {"acik": True, "gunluk_esik": 25, "aylik_tavan": 150, "mod": "api", "gun": {"x": 1}})
        j = await r.json()
        self.assertEqual((r.status, j["tamam"], j["ayar"]), (200, True, {"acik": True, "gunluk_esik": 25.0, "aylik_tavan": 150.0}))
        self.assertEqual(panel.YEDEK.mod, "abonelik", "kip ve defter uçtan yazılamaz")
        self.assertEqual(panel.YEDEK.d["gun"], {})
        self.assertEqual(self.olaylar("yedek")[-1]["ayar"]["aylik_tavan"], 150.0)
        self.assertEqual(json.load(open(self.dosya, encoding="utf-8"))["yedek"]["ayar"]["gunluk_esik"], 25.0)
        r = await self.yaz("ayar", {"aylik_tavan": 0})
        self.assertEqual(r.status, 400)
        self.assertEqual(panel.YEDEK.ayar["aylik_tavan"], 150.0)

    async def test_kapatinca_api_kipinden_abonelige_donulur(self):
        self.senaryolar["abonelik"] = lambda s, j: [baslangic()] + SINIRDA
        await self.tur()
        self.assertEqual(panel.YEDEK.mod, "api")
        r = await self.yaz("ayar", {"acik": False})
        j = await r.json()
        self.assertEqual((r.status, j["mod"], j["bekliyor"]), (200, "abonelik", True))
        self.assertEqual(self.surecler[-1].kip, "abonelik")
        self.assertEqual(self.yoklamalar, [], "kapatma yoklamasız döner")
        self.assertIn("API kullanımı durduruldu (API yedeği kapatıldı)", self.metinler())

    async def test_simdi_abonelige_don_dugmesi(self):
        r = await self.yaz("don")
        self.assertEqual(((await r.json())["tamam"], r.status), (True, 200), "zaten abonelikte")
        self.senaryolar["abonelik"] = lambda s, j: [baslangic()] + SINIRDA
        await self.tur()
        self.yoklama["abonelik"] = [sinir_olayi(), sonuc(SINIR_METNI, hata=True, durum=429)]
        r = await self.yaz("don")
        j = await r.json()
        self.assertEqual((r.status, j["tamam"], j["mod"]), (409, False, "api"))
        self.assertIn("henüz hazır değil", j["metin"])
        self.yoklama["abonelik"] = [sonuc("tamam")]
        r = await self.yaz("don")
        j = await r.json()
        self.assertEqual((r.status, j["tamam"], j["mod"]), (200, True, "abonelik"))

    async def test_sinama_dugmesi_sonucu_ve_maliyeti_verir(self):
        r = await self.yaz("sina")
        j = await r.json()
        self.assertEqual((r.status, j["tamam"], j["maliyet"]), (200, True, 0.0004))
        self.assertIn("çalışıyor", j["metin"])
        self.assertIn("0,00 $", j["metin"])
        y = self.yoklamalar[-1]
        self.assertEqual((y.kip, y.ortam.get("ANTHROPIC_API_KEY")), ("api", ANAHTAR))
        self.assertNotIn("CLAUDE_CODE_OAUTH_TOKEN", y.ortam)
        self.assertAlmostEqual(panel.YEDEK.harcama()[1], 0.0004, places=6, msg="sınamanın maliyeti de deftere yazılır")
        self.assertEqual(panel.YEDEK.mod, "abonelik", "sınama kipi değiştirmez")
        self.yoklama["api"] = [yapay("Invalid API key · Fix external API key", hata="authentication_failed", durum=401),
                               sonuc("Invalid API key · Fix external API key", hata=True, durum=401)]
        r = await self.yaz("sina")
        j = await r.json()
        self.assertEqual((r.status, j["tamam"], j["sinif"]), (502, False, "kimlik"))
        self.anahtar[:] = ["", "yok"]
        n = len(self.yoklamalar)
        r = await self.yaz("sina")
        j = await r.json()
        self.assertEqual((j["tamam"], j["sinif"]), (False, "anahtar_yok"))
        self.assertEqual(len(self.yoklamalar), n, "anahtar yokken süreç açılmaz")
        self.assertIn(panel.YEDEK_ANAHTAR_YAZI["yok"], j["metin"])
        self.gizli_sizmadi()

    async def test_yeni_baglanan_tarayici_durumu_alir(self):
        panel.YEDEK.gec("api", neden="abonelik sınırı", sifirlanma=SIFIRLANMA)
        ws = await self.c.ws_connect("/ws", headers={"Origin": self.kaynak})
        try:
            for _ in range(40):
                o = await ws.receive_json(timeout=5)
                if o.get("t") == "yedek":
                    break
            else:
                self.fail("yedek olayı gelmedi")
            self.assertEqual((o["mod"], o["sifirlanma"], o["donus"]), ("api", SIFIRLANMA, SIFIRLANMA + 300))
            self.assertNotIn("sk-ant", json.dumps(o))
        finally:
            await ws.close()


if __name__ == "__main__":
    unittest.main()
