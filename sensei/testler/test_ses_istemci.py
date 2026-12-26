"""Ses istemcisi bütünleşik sınaması: gerçek SesIstemcisi + MasaBaglantisi + YerelMasa, karşısında sahte ajan
soketi ve sahte masa tüneli/paneli (testler/sahte_maestro.py). Ses sahte çalıcıyla "çalınır" (beklemeden), mp3
çözümü sahte (zarf yapay). Ekran komutları kaydedilir, ekranın ayrıştırıcısıyla denetlenir.

Linux + aiohttp gerekir (SENSEI). Çalıştırma: python3 -m unittest discover -s testler -v
"""

import asyncio
import json
import os
import shutil
import socket
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

try:
    import aiohttp  # noqa: F401
    from sahte_maestro import AJAN_ID, SahteAjan, SahteMasa, kullanici_yankisi, ses, varsayilan_senaryo  # noqa: E402
    from sensei import yuz as yz  # noqa: E402
    from sensei.ses import baglanti as bg  # noqa: E402
    from sensei.ses.durum import YuzSurucu  # noqa: E402
    from sensei.ses.istemci import SesIstemcisi  # noqa: E402
    from sensei.ses.uc import CozulmusSes, SahteCalici  # noqa: E402
    HAZIR = hasattr(socket, "AF_UNIX") and sys.platform.startswith("linux")
except ImportError:
    HAZIR = False


async def sahte_coz(veri):
    return CozulmusSes(veri, b"\0\0" * 2205, 22050, 0.1, (0.2, 0.8))


@unittest.skipUnless(HAZIR, "Linux ve aiohttp gerekir")
class IstemciSinama(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.klasor = tempfile.mkdtemp(prefix="sis")
        self.ajan = await SahteAjan(self.klasor).basla()
        self.masa = await SahteMasa(self.ajan).basla()
        self.izler = []
        self.surucu = YuzSurucu(None, kayit=self.izler.append)
        # sahte ses 0,1 sn "çalar": panelin bitti'si ses sürerken gelir (gerçekteki gibi; durum dizisi belirli olur)
        self.calici = SahteCalici(os.path.join(self.klasor, "ses"), gercek_zaman=True)

    async def asyncTearDown(self):
        await self.masa.dur()
        await self.ajan.dur()
        shutil.rmtree(self.klasor, ignore_errors=True)

    def istemci(self, **ayar):
        a = {"masa_soketi": self.ajan.yol, "hata_gosterim_sn": 0, **ayar}
        return SesIstemcisi(a, self.surucu, self.calici, cozucu=sahte_coz, izle=self.izler.append)

    def yuz_alanlari(self):
        sonuc = []
        for s in self.surucu.gonderilen:
            komut, govde = s.split(" ", 1)
            sonuc.append((komut, yz.ayristir_yuz(govde) if komut == "yuz" else yz.ayristir_olay(govde)))
        return sonuc

    def turler(self):
        return [j["t"] for j in self.masa.gelen()]

    async def test_olagan_tur(self):
        s = await self.istemci().soz_isle("  Saat  kaç? ")
        self.assertTrue(s.basarili, (s.neden, s.hata, self.izler))
        self.assertEqual(s.yanit, "Merhaba dünya.")
        self.assertEqual(s.durumlar, ["anliyor", "dusunuyor", "konusuyor", "uyku"])
        self.assertEqual(len(s.sesler), 1)
        self.assertIsNotNone(s.yanki_sn)
        # panele gidenler: önce gorunur:false, sonra söz; onay_yanit hiç yok; en sonda masa_kapat
        gelen = self.masa.gelen()
        self.assertEqual(gelen[0], {"t": "gorunur", "v": False})
        self.assertEqual(gelen[1], {"t": "kullanici", "metin": "Saat kaç?", "sesli": True})
        self.assertEqual(gelen[-1]["t"], "masa_kapat")
        self.assertEqual([j["olay"] for j in gelen if j["t"] == "masa_tts"], ["basladi", "bitti"])
        self.assertNotIn("onay_yanit", self.turler())
        self.assertTrue(set(self.turler()) <= bg.GIDEBILIR)
        # bilet yalnız başlıkta; tarayıcı başlıkları yok
        el = self.masa.el_sikismalar[0]
        self.assertEqual(el["sorgu"], "")
        self.assertTrue(el["bilet"].startswith("m1."))
        for b in ("Origin", "Cookie", "Authorization", "Sec-WebSocket-Protocol"):
            self.assertNotIn(b, el["basliklar"])
        self.assertTrue(el["basliklar"]["User-Agent"].startswith("SENSEI-ses/"))
        # konuşma bitince bilet soketi kapandı, bilet iptal
        await asyncio.sleep(0.05)
        self.assertEqual(self.ajan.gecerli, {})
        # ekran: her komut ekranın ayrıştırıcısından geçiyor; konuşurken zarf ve bas var
        alanlar = self.yuz_alanlari()
        konus = [a for k, a in alanlar if k == "yuz" and a.get("durum") == "konusuyor"][0]
        self.assertEqual((konus["zarf"], konus["metin"]), ((0.2, 0.8), "Merhaba dünya."))
        self.assertIn("bas", konus)
        olaylar = [(a["tur"], a["metin"]) for k, a in alanlar if k == "olay"]
        self.assertEqual(olaylar, [("kullanici", "Saat kaç?"), ("maestro", "Merhaba dünya.")])
        self.assertTrue(os.path.isfile(os.path.join(self.klasor, "ses", "000-yanit.mp3")))

    async def test_sessiz_yanit(self):
        async def senaryo(masa, ws, kayit, j):
            if j["t"] == "kullanici":
                for o in (kullanici_yankisi(j), {"t": "delta", "metin": "Tamam."}, {"t": "bitti"}):
                    await masa.gonder(ws, o)
        self.masa.senaryo = senaryo
        s = await self.istemci(sesli_yanit=False).soz_isle("deneme")
        self.assertTrue(s.basarili)
        self.assertIs(self.masa.gelen()[1]["sesli"], False)
        self.assertEqual(s.durumlar, ["anliyor", "dusunuyor", "uyku"])

    async def test_onceki_tur_yok_sayilir(self):
        async def senaryo(masa, ws, kayit, j):
            if j["t"] != "kullanici":
                return
            for o in ({"t": "delta", "metin": "eski tur"}, ses(b"eski"), {"t": "bitti"}, kullanici_yankisi(j),
                      {"t": "delta", "metin": "yeni"}, ses(b"yeni"), {"t": "bitti"}):
                await masa.gonder(ws, o)
        self.masa.senaryo = senaryo
        self.masa.mesgul = True
        s = await self.istemci().soz_isle("soru")
        self.assertTrue(s.basarili)
        self.assertEqual(s.yanit, "yeni")
        self.assertEqual([x["bayt"] for x in s.sesler], [4])
        self.assertEqual(s.yok_sayilan, 3)

    async def test_onay_karti_gosterilir_onaylanmaz(self):
        kart = {"t": "onay", "id": "req_1", "arac": "Bash", "komut": "systemctl restart nginx", "aciklama": "",
                "ozet": "a" * 64, "masa": {"tur": "siradan", "el": True, "ses": True, "not": "", "bekle_ms": 1200}}

        async def senaryo(masa, ws, kayit, j):
            if j["t"] != "kullanici":
                return
            await masa.gonder(ws, kullanici_yankisi(j))
            await masa.gonder(ws, kart)
            await asyncio.sleep(0.8)
            for o in ({"t": "onay_sonuc", "id": "req_1", "karar": "izin", "kaynak": "konsol"},
                      {"t": "delta", "metin": "Yeniden başlattım."}, ses(), {"t": "bitti"}):
                await masa.gonder(ws, o)
        self.masa.senaryo = senaryo
        s = await self.istemci().soz_isle("nginx'i yeniden başlat")
        self.assertTrue(s.basarili)
        self.assertEqual(s.kartlar, ["Bash: systemctl restart nginx"])
        self.assertEqual(s.durumlar, ["anliyor", "dusunuyor", "onay", "dusunuyor", "konusuyor", "uyku"])
        self.assertNotIn("onay_yanit", self.turler())
        onay = [a for k, a in self.yuz_alanlari() if k == "yuz" and a.get("durum") == "onay"][0]
        self.assertEqual(onay["metin"], "Bash: systemctl restart nginx")
        self.assertIn(("onay", "Bash: systemctl restart nginx"),
                      [(a["tur"], a["metin"]) for k, a in self.yuz_alanlari() if k == "olay"])

    async def test_baglaninca_bekleyen_kart(self):
        self.masa.ilk_olaylar = [{"t": "onay", "id": "req_9", "arac": "Edit", "komut": "/etc/x", "masa": {"tur": "siradan"}}]

        async def senaryo(masa, ws, kayit, j):
            if j["t"] != "kullanici":
                return
            await asyncio.sleep(0.6)
            for o in ({"t": "onay_sonuc", "id": "req_9", "karar": "ret", "kaynak": "slack"}, kullanici_yankisi(j),
                      {"t": "delta", "metin": "Tamam."}, {"t": "bitti"}):
                await masa.gonder(ws, o)
        self.masa.senaryo = senaryo
        s = await self.istemci().soz_isle("x")
        self.assertTrue(s.basarili, s.hata)
        self.assertEqual(s.durumlar, ["anliyor", "onay", "anliyor", "dusunuyor", "uyku"])

    async def test_kuyruk_dolu(self):
        async def senaryo(masa, ws, kayit, j):
            if j["t"] == "kullanici":
                await masa.gonder(ws, {"t": "hata", "metin": "kuyruk dolu, önceki iş bitsin"})
        self.masa.senaryo = senaryo
        s = await self.istemci().soz_isle("x")
        self.assertEqual(s.neden, "reddedildi")
        self.assertIn("kuyruk dolu", s.hata)
        self.assertEqual(s.durumlar, ["anliyor", "hata", "uyku"])
        hata = [a for k, a in self.yuz_alanlari() if k == "yuz" and a.get("durum") == "hata"][0]
        self.assertIn("kuyruk dolu", hata["ileti"])

    async def test_401_yeni_biletle_bir_kez(self):
        self.masa.ret_401 = 1
        s = await self.istemci().soz_isle("x")
        self.assertTrue(s.basarili, s.hata)
        self.assertEqual(len(self.ajan.bilet_istekleri()), 2)
        self.assertEqual(len(self.masa.el_sikismalar), 2)

    async def test_401_iki_kez_hata(self):
        self.masa.ret_401 = 2
        s = await self.istemci().soz_isle("x")
        self.assertEqual(s.neden, "baglanti")
        self.assertIn("bilet reddedildi", s.hata)
        self.assertEqual(s.durumlar, ["anliyor", "hata", "uyku"])

    async def test_4011_ile_kopunca_yeniden_baglanir(self):
        async def senaryo(masa, ws, kayit, j):
            if j["t"] != "kullanici":
                return
            await masa.gonder(ws, kullanici_yankisi(j))
            await masa.gonder(ws, {"t": "delta", "metin": "Bakıyorum. "})
            await ws.close(code=4011, message=b"oturum_ayrildi")
        self.masa.senaryo = senaryo
        self.masa.mesgul_sirasi = [False, True]
        ilk = True

        async def ikinci(masa, ws, kayit, j):
            nonlocal ilk
            if j["t"] == "kullanici":
                await senaryo(masa, ws, kayit, j)
            elif j["t"] == "gorunur" and len(masa.el_sikismalar) == 2 and ilk:
                ilk = False
                for o in ({"t": "delta", "metin": "Bitti."}, ses(), {"t": "bitti"}):
                    await masa.gonder(ws, o)
        self.masa.senaryo = ikinci
        s = await self.istemci().soz_isle("uzun iş")
        self.assertTrue(s.basarili, (s.neden, s.hata))
        self.assertEqual(s.yeniden_baglanti, 1)
        self.assertEqual(s.yanit, "Bakıyorum. Bitti.")
        self.assertEqual(len(self.ajan.bilet_istekleri()), 2)
        self.assertEqual([j["t"] for j in self.masa.gelen(1)][0], "gorunur")
        self.assertNotIn("kullanici", [j["t"] for j in self.masa.gelen(1)])     # söz yinelenmez

    async def test_kopunca_tur_bitmisse(self):
        async def senaryo(masa, ws, kayit, j):
            if j["t"] == "kullanici":
                await masa.gonder(ws, kullanici_yankisi(j))
                await ws.close(code=4011)
        self.masa.senaryo = senaryo
        self.masa.mesgul_sirasi = [False, False]
        s = await self.istemci().soz_isle("x")
        self.assertEqual((s.neden, s.hata, s.yeniden_baglanti), ("bitti", "", 1))

    async def test_iki_kez_kopunca_hata(self):
        async def senaryo(masa, ws, kayit, j):
            if j["t"] == "kullanici":
                await masa.gonder(ws, kullanici_yankisi(j))
                await ws.close(code=4011)
            elif j["t"] == "gorunur" and len(masa.el_sikismalar) > 1:
                await ws.close(code=1011)
        self.masa.senaryo = senaryo
        self.masa.mesgul_sirasi = [False, True]
        s = await self.istemci().soz_isle("x")
        self.assertEqual(s.neden, "koptu")
        self.assertIn("1011", s.hata)

    async def test_sigorta(self):
        async def senaryo(masa, ws, kayit, j):
            if j["t"] == "kullanici":
                await masa.gonder(ws, kullanici_yankisi(j))
        self.masa.senaryo = senaryo
        s = await self.istemci(en_uzun_oturum_sn=1.2).soz_isle("x")
        self.assertEqual((s.neden, s.hata), ("sigorta", ""))
        self.assertEqual(s.durumlar[-1], "uyku")
        self.assertEqual(self.turler()[-1], "masa_kapat")
        self.assertEqual(self.masa.gelen()[-1]["neden"], "sigorta")
        self.assertTrue(any(k == "olay" and "Oturum sınırı" in a["metin"] for k, a in self.yuz_alanlari()))

    async def test_sessizlik(self):
        async def senaryo(masa, ws, kayit, j):
            if j["t"] == "kullanici":
                await masa.gonder(ws, kullanici_yankisi(j))
        self.masa.senaryo = senaryo
        s = await self.istemci(sessizlik_sn=1.0).soz_isle("x")
        self.assertEqual(s.neden, "sessizlik")
        self.assertEqual(s.durumlar, ["anliyor", "dusunuyor", "hata", "uyku"])

    async def test_onay_beklerken_sessizlik_islemez(self):
        async def senaryo(masa, ws, kayit, j):
            if j["t"] != "kullanici":
                return
            await masa.gonder(ws, kullanici_yankisi(j))
            await masa.gonder(ws, {"t": "onay", "id": "req_2", "arac": "Bash", "komut": "x", "masa": {"tur": "her_zaman"}})
            await asyncio.sleep(1.8)
            await masa.gonder(ws, {"t": "onay_sonuc", "id": "req_2", "karar": "sure", "kaynak": "sure"})
            await masa.gonder(ws, {"t": "bitti"})
        self.masa.senaryo = senaryo
        s = await self.istemci(sessizlik_sn=1.0).soz_isle("x")
        self.assertTrue(s.basarili, (s.neden, s.hata))

    async def test_yanki_gelmezse(self):
        async def senaryo(masa, ws, kayit, j):
            pass
        self.masa.senaryo = senaryo
        s = await self.istemci(yanki_bekleme_sn=1.0).soz_isle("x")
        self.assertEqual(s.neden, "yanki_yok")
        self.assertEqual(s.durumlar, ["anliyor", "hata", "uyku"])

    async def test_sirada_bekleme_uzar(self):
        # Maestro meşgul: panel sözü sıraya alır, masa_sira {n} yollar; yankı ancak 1,6 sn sonra gelir.
        # yanki_bekleme_sn 1,0 tek başına yetmezdi (test_yanki_gelmezse); n × sira_bekleme_sn eklenir.
        async def senaryo(masa, ws, kayit, j):
            if j["t"] != "kullanici":
                return
            await masa.gonder(ws, {"t": "masa_sira", "n": 2})
            await asyncio.sleep(1.6)
            await varsayilan_senaryo(masa, ws, kayit, j)
        self.masa.senaryo = senaryo
        s = await self.istemci(yanki_bekleme_sn=1.0, sira_bekleme_sn=1.0, en_uzun_oturum_sn=10).soz_isle("x")
        self.assertTrue(s.basarili, (s.neden, s.hata))
        self.assertEqual(s.sira, 2)
        self.assertGreaterEqual(s.yanki_sn, 1.5)
        alanlar = self.yuz_alanlari()
        self.assertIn("Sırada… önümde 2 iş var", [a.get("metin") for k, a in alanlar if k == "yuz"])
        self.assertIn(("bilgi", "Maestro meşgul: söz sırada (önünde 2 iş)"),
                      [(a["tur"], a["metin"]) for k, a in alanlar if k == "olay"])

    async def test_sirada_da_sinir_var(self):
        async def senaryo(masa, ws, kayit, j):
            if j["t"] == "kullanici":
                await masa.gonder(ws, {"t": "masa_sira", "n": 1})
        self.masa.senaryo = senaryo
        s = await self.istemci(yanki_bekleme_sn=0.5, sira_bekleme_sn=0.5).soz_isle("x")
        self.assertEqual(s.neden, "yanki_yok")
        self.assertIn("sırada", s.hata)

    async def test_panel_sozu_altyazi(self):
        # masa_soylendi: panelin sabit cümlesi altyazı olur; sesi (masa="soyle") çalarken altyazı o cümledir.
        # Onay durumunda uyarı satırı (ileti) o cümle olur.
        kart = {"t": "onay", "id": "req_5", "arac": "Bash", "komut": "reboot", "masa": {"tur": "siradan"}}

        async def senaryo(masa, ws, kayit, j):
            if j["t"] != "kullanici":
                return
            for o in (kullanici_yankisi(j), kart,
                      {"t": "masa_soylendi", "kod": "onay_telefonda", "metin": "Onayı telefonunuza gönderdim."},
                      {"t": "onay_sonuc", "id": "req_5", "karar": "izin", "kaynak": "konsol"},
                      {"t": "masa_soylendi", "kod": "veda", "metin": "Görüşürüz."},
                      ses(b"soyle-mp3", sira=-1, masa="soyle", kod="veda"),
                      {"t": "delta", "metin": "Tamam."}, ses(), {"t": "bitti"}):
                await masa.gonder(ws, o)
        self.masa.senaryo = senaryo
        s = await self.istemci().soz_isle("x")
        self.assertTrue(s.basarili, (s.neden, s.hata))
        self.assertEqual(s.soylenen, ["Onayı telefonunuza gönderdim.", "Görüşürüz."])
        alanlar = [a for k, a in self.yuz_alanlari() if k == "yuz"]
        self.assertIn({"ileti": "Onayı telefonunuza gönderdim."}, alanlar)
        konus = [a for a in alanlar if a.get("durum") == "konusuyor"]
        self.assertEqual(konus[0]["metin"], "Görüşürüz.")
        self.assertIn(("maestro", "Görüşürüz."), [(a["tur"], a["metin"]) for k, a in self.yuz_alanlari() if k == "olay"])

    async def test_soket_yok(self):
        s = await self.istemci(masa_soketi=os.path.join(self.klasor, "yok.sock")).soz_isle("x")
        self.assertEqual(s.neden, "bilet")
        self.assertIn("soketi yok", s.hata)
        self.assertEqual(s.durumlar, ["anliyor", "hata", "uyku"])

    async def test_ajan_cevrimdisi(self):
        self.ajan.hata = "cevrimdisi"
        s = await self.istemci().soz_isle("x")
        self.assertEqual(s.neden, "bilet")
        self.assertEqual(self.masa.el_sikismalar, [])

    async def test_yonlendirme_izlenmez(self):
        """Tünel başka adrese yönlendirirse bağlanılmaz: bilet başlığı yönlendirilen konağa gitmez."""
        from aiohttp import web
        istek = []

        async def hedef(r):
            istek.append(("hedef", dict(r.headers)))
            return web.json_response({"token": "sizinti"})

        async def yonlendir(r):
            istek.append(("ilk", r.path))
            raise web.HTTPTemporaryRedirect(f"http://127.0.0.1:{kapi[1]}{r.path}")
        kapi, kosucular = [], []
        for isleyici in (yonlendir, hedef):
            u = web.Application()
            u.router.add_route("*", "/{yol:.*}", isleyici)
            k = web.AppRunner(u)
            await k.setup()
            kosucular.append(k)
            s = web.TCPSite(k, "127.0.0.1", 0)
            await s.start()
            kapi.append(s._server.sockets[0].getsockname()[1])
        try:
            tunel = f"http://127.0.0.1:{kapi[0]}/pwa/ajan/masa"
            with self.assertRaises(bg.BaglantiHatasi):
                await bg.stt_jetonu(tunel, "m1.sahte.bilet")
            b = bg.MasaBaglantisi(tunel)
            with self.assertRaises(bg.BaglantiHatasi):
                await b.ac("m1.sahte.bilet")
            await b.kapat()
        finally:
            for k in kosucular:
                await k.cleanup()
        self.assertEqual([ad for ad, _ in istek], ["ilk", "ilk"])

    async def test_gunlukte_konusma_metni_yok(self):
        async def senaryo(masa, ws, kayit, j):
            if j.get("t") != "kullanici":
                return
            for o in (kullanici_yankisi(j), {"t": "dusunuyor"}, {"t": "ara_soz", "metin": "GIZLI-ARA sürüyor"},
                      {"t": "delta", "metin": "GIZLI-YANIT"}, ses(), {"t": "bitti", "ilk": 0.4, "sure": 1.0, "hata": False}):
                await masa.gonder(ws, o)
        self.masa.senaryo = senaryo
        s = await self.istemci().soz_isle("GIZLI-SORU")
        self.assertTrue(s.basarili)
        self.assertTrue(any("ara söz (" in str(i) for i in self.izler), self.izler)
        for gizli in ("GIZLI-ARA", "GIZLI-YANIT", "GIZLI-SORU"):
            self.assertFalse([i for i in self.izler if gizli in str(i)], gizli)

    async def test_kart_sesli_oku_merhaba(self):
        s = await self.istemci(kart_sesli_oku=True).soz_isle("x")
        self.assertTrue(s.basarili)
        m = self.masa.gelen()[1]
        self.assertEqual(m["t"], "masa_merhaba")
        self.assertIs(m["karsilama"], False)
        self.assertRegex(m["nonce"], r"^[A-Za-z0-9_-]{8,64}$")

    async def test_gecersiz_gecis_yok(self):
        ist = self.istemci()
        await ist.soz_isle("a")
        await ist.soz_isle("b")
        self.assertEqual(ist.gecersiz_gecis, [])

    async def test_stt_jetonu(self):
        from sensei.ses.bilet import YerelMasa
        async with YerelMasa(self.ajan.yol) as m:
            b = await m.bilet_al()
            self.assertEqual(await bg.stt_jetonu(b.tunel, b.bilet), "sahte-stt-jetonu")
            with self.assertRaises(bg.BaglantiHatasi) as c:
                await bg.stt_jetonu(b.tunel, "m1.gecersiz.bilet")
            self.assertEqual(c.exception.kod, "yetkisiz")


@unittest.skipUnless(HAZIR, "Linux ve aiohttp gerekir")
class Servis(unittest.IsolatedAsyncioTestCase):
    async def test_mikrofon_yoksa_mik_yok(self):
        surucu = YuzSurucu(None)
        ist = SesIstemcisi({}, surucu, None, mikrofon_bulucu=lambda: None)
        g = asyncio.create_task(ist.calistir(mik_denetim_sn=0.05))
        await asyncio.sleep(0.2)
        g.cancel()
        self.assertEqual(ist.durum.durum, "mik_yok")
        self.assertEqual([d for _, d in ist.durum.gecmis], ["mik_yok"])          # bir kez gösterilir
        yuz = [json.loads(s[4:]) for s in surucu.gonderilen if s.startswith("yuz ")]
        self.assertEqual(yuz[0], {})                                              # "istemci bağlandı"
        self.assertEqual(yuz[1]["durum"], "mik_yok")

    async def test_mikrofon_takilinca_uyku(self):
        aygit = [None]
        ist = SesIstemcisi({}, YuzSurucu(None), None, mikrofon_bulucu=lambda: aygit[0])
        g = asyncio.create_task(ist.calistir(mik_denetim_sn=0.05))
        await asyncio.sleep(0.15)
        aygit[0] = "plughw:CARD=Mic,DEV=0"
        await asyncio.sleep(0.15)
        g.cancel()
        self.assertEqual([d for _, d in ist.durum.gecmis], ["mik_yok", "uyku"])


class Adres(unittest.TestCase):
    @unittest.skipUnless(HAZIR, "aiohttp gerekir")
    def test_ws_adresi(self):
        self.assertEqual(bg.ws_adresi("https://maestro.example.com/pwa/ajan/masa"),
                         "wss://maestro.example.com/pwa/ajan/masa/ws")
        self.assertEqual(bg.ws_adresi("https://m.ornek/pwa/ajan/masa/"), "wss://m.ornek/pwa/ajan/masa/ws")
        self.assertEqual(bg.ws_adresi("http://127.0.0.1:8080/x"), "ws://127.0.0.1:8080/x/ws")
        self.assertEqual(bg.http_adresi("https://m.ornek/pwa/ajan/masa", "api/stt-token"),
                         "https://m.ornek/pwa/ajan/masa/api/stt-token")

    @unittest.skipUnless(HAZIR, "aiohttp gerekir")
    def test_guvensiz_adres_reddedilir(self):
        for a in ("http://maestro.example.com/pwa/ajan/masa", "ws://x/y", "https://k:p@m.ornek/x",
                  "https://m.ornek/x?bilet=1", "https:///x"):
            with self.assertRaises(bg.BaglantiHatasi, msg=a):
                bg.ws_adresi(a)

    @unittest.skipUnless(HAZIR, "aiohttp gerekir")
    def test_onay_yaniti_gonderilemez(self):
        b = bg.MasaBaglantisi("https://m.ornek/x")

        async def dene():
            for t in ("onay_yanit", "masa_soyle", "oto_onay", "sifirla", None):
                with self.assertRaises(ValueError):
                    await b.gonder({"t": t})
        asyncio.run(dene())


if __name__ == "__main__":
    unittest.main()
