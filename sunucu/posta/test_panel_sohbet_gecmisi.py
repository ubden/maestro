"""Konsol arşivi, bu bağlantının profili ve parti denetimi."""
import json
from pathlib import Path
from unittest.mock import AsyncMock, patch

from test_panel_masa import PanelMasaTemel, panel


class KonsolGecmisi(PanelMasaTemel):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.arsiv = panel.SohbetArsivi(self.dizin + "/sohbet")
        self.enterContext(patch.object(panel.OTURUM, "arsiv", self.arsiv))
        self.gelen, self.ikili = [], []

    async def test_gecmis_kapisi_ve_arsivin_yeniden_okunmasi(self):
        o = panel.OTURUM
        await o.yayinla({"t": "kullanici", "metin": "İlk söz", "belgeler": ["özel ek"]})
        await o.yayinla({"t": "asistan", "metin": "parola=deneme123 passwd=ornek42"})
        await o.yayinla({"t": "arac", "metin": "araç içeriği"})
        await o.yayinla({"t": "kullanici", "metin": "iç tur", "ic": "rutin"})
        canli = self.yayin("kullanici")[0]
        self.assertGreater(canli["saat"], 0)
        self.assertEqual(canli["saat"], o.gecmis[0]["saat"])
        url = "/api/sohbet/gecmis"
        for baslik, durum in (({}, 403), (self.masa_basligi(), 404)):
            self.assertEqual((await self.c.post(url, headers=baslik)).status, durum)
        r = await self.c.post(url, headers=self.tarayici())
        self.assertEqual(r.headers["Cache-Control"], "no-store")
        self.assertEqual((await r.json())["sohbetler"][0]["baslik"], "İlk söz")
        r = await self.c.post(url + "/" + o.sohbet_id, headers=self.tarayici())
        iletiler = (await r.json())["iletiler"]
        self.assertEqual([i["metin"] for i in iletiler], ["İlk söz", "parola=[gizli] passwd=[gizli]"])
        self.assertEqual(iletiler[0]["saat"], canli["saat"])
        self.assertEqual(panel.SohbetArsivi(self.arsiv.dizin).oku(o.sohbet_id)["iletiler"], iletiler)
        ham = next(Path(self.arsiv.dizin).glob("*.jsonl")).read_text()
        for yasak in ("deneme123", "ornek42", "özel ek", "araç içeriği", "iç tur"):
            self.assertNotIn(yasak, ham)
        for k, durum in (("yanlis", 400), ("0" * 16, 404)):
            self.assertEqual((await self.c.post(url + "/" + k, headers=self.tarayici())).status, durum)

    async def test_gizli_alanlar_json_ve_duz_metinde_arsivden_once_maskelenir(self):
        alanlar = ("client_secret", "access_key", "api-access-token")
        degerler = {ad: f"sentetik-{i}" for i, ad in enumerate(alanlar)}
        veri = {"client_secret": [degerler["client_secret"]], "access_key": degerler["access_key"],
                "api-access-token": {"alt": degerler["api-access-token"]}, "durum": "açık"}
        duz = " ".join(f"{ad}={deger}" for ad, deger in degerler.items())
        o = panel.OTURUM
        await o.yayinla({"t": "kullanici", "metin": json.dumps(veri, ensure_ascii=False)})
        await o.yayinla({"t": "asistan", "metin": duz})
        yanit = await self.c.post("/api/sohbet/gecmis/" + o.sohbet_id, headers=self.tarayici())
        self.assertEqual(yanit.status, 200)
        ilk, ikinci = (await yanit.json())["iletiler"]
        self.assertEqual(json.loads(ilk["metin"]), dict.fromkeys(alanlar, "[gizli]") | {"durum": "açık"})
        self.assertEqual(ikinci["metin"], " ".join(f"{ad}=[gizli]" for ad in alanlar))
        ham = next(Path(self.arsiv.dizin).glob("*.jsonl")).read_text()
        for deger in degerler.values():
            self.assertNotIn(deger, ham)

    async def test_json_anahtari_unicode_kacisiyla_yazildiginda_maskelenir(self):
        veri = {"ayar": {"şifre": ["sentetik-deneme"], "ölçü": "açık"}}
        metin = "Ayarlar: " + json.dumps(veri, ensure_ascii=True)
        o = panel.OTURUM
        await o.yayinla({"t": "kullanici", "metin": metin})
        beklenen = "Ayarlar: " + json.dumps({"ayar": {"şifre": "[gizli]", "ölçü": "açık"}}, ensure_ascii=True)
        ham = next(Path(self.arsiv.dizin).glob("*.jsonl")).read_text(encoding="utf-8")
        self.assertNotIn("sentetik-deneme", ham)
        self.assertEqual(json.loads(ham)["metin"], beklenen)
        yanit = await self.c.post("/api/sohbet/gecmis/" + o.sohbet_id, headers=self.tarayici())
        self.assertEqual(yanit.status, 200)
        self.assertEqual((await yanit.json())["iletiler"][0]["metin"], beklenen)

    async def test_saklama_ve_boyut_siniri(self):
        arsiv = self.arsiv
        eski = Path(arsiv.dizin) / "2000-01-01.1.jsonl"
        eski.write_text("eski")
        arsiv.parca_bayt = 200
        for i in range(12):
            arsiv.ekle("a" * 16, {"t": "asistan", "saat": i, "metin": "yanıt " + str(i)})
        yollar = list(Path(arsiv.dizin).glob("*.jsonl"))
        self.assertFalse(eski.exists())
        self.assertEqual(len(yollar), 2)
        self.assertTrue(all(p.stat().st_size <= 200 for p in yollar))
        self.assertEqual(arsiv.oku("a" * 16)["iletiler"][-1]["metin"], "yanıt 11")

    async def test_kesintiden_sonraki_ilk_ileti_okunur(self):
        arsiv, kim = self.arsiv, "a" * 16
        arsiv.ekle(kim, {"t": "kullanici", "saat": 1, "metin": "Önce"})
        with next(Path(arsiv.dizin).glob("*.jsonl")).open("ab") as f:
            f.write(b'{"metin":')
        arsiv.ekle(kim, {"t": "asistan", "saat": 2, "metin": "Sonra"})
        self.assertEqual([o["metin"] for o in arsiv.oku(kim)["iletiler"]], ["Önce", "Sonra"])

    async def test_profil_ve_parti_yalniz_dogrulanmis_konsolda(self):
        self.yama("parti_parcalari", lambda: ["parca.mp3"])
        self.enterContext(patch.dict(panel.PARTI, acik=False, hedef=None, parcalar=[]))
        normal = await self.c.ws_connect("/ws", headers=self.tarayici())
        self.addAsyncCleanup(normal.close)
        await self.yolla(normal, t="profil")
        self.assertEqual((await self.al(normal, "profil"))["eposta"], "sahip@ornek.com")
        self.yama("parti_tv_hazirla", AsyncMock())
        await panel.parti_isle("ac", "tv")
        tv = await self.al(normal, "parti")
        self.assertEqual((tv["acik"], tv["hedef"]), (False, "tv"))
        yeni = await self.c.ws_connect("/ws", headers=self.tarayici())
        self.addAsyncCleanup(yeni.close)
        self.assertTrue((await self.al(yeni, "erisim"))["parti"])
        await self.yolla(normal, t="parti_kip", islem="kapat")
        self.assertFalse((await self.al(normal, "parti"))["acik"])
        self.assertFalse(panel.PARTI["acik"])
        for islem in ("ac", "kapat"):
            await self.yolla(normal, t="parti_kip", islem=islem)
            self.assertEqual((await self.al(normal, "parti"))["acik"], islem == "ac")
        await self.yolla(normal, t="parti_kip", islem="ac", hedef="tv")
        await self.al(normal, "hata")
        self.assertFalse(panel.PARTI["acik"])
        for ws in panel.OTURUM.baglantilar:
            if getattr(ws, "erisim", None):
                ws.erisim["bitis"] = 0
        for ileti in ({"t": "profil"}, {"t": "parti_kip", "islem": "ac"}):
            await self.yolla(normal, **ileti)
            await self.al(normal, "konsol_red", istek=ileti["t"])
        self.assertFalse(panel.PARTI["acik"])
