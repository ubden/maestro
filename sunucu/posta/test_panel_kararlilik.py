# -*- coding: utf-8 -*-
"""Panelin kararlılık parçaları (2026-12-01; sunucu/pi/panel/panel.py + tur_gunlugu.py):
- tur günlüğü: her tura tek JSON satırı (kaynak, yol, süreler, araç ve kart sayıları); SÖZ METNİ YAZILMAZ; dönme; kapatma
- /saglik: arka plan görevi, kuyruk, takılan tur, art arda hata; yalnız cihazın içinden
- hızlı yolda tekrar bastırma: aynı bağlantıdan aynı iş 3 sn içinde ikinci kez yürütülmez
Claude süreci, ElevenLabs, merkez ve SENSEI sarmalayıcısı taklit edilir.

Çalıştırma:  python -m unittest test_panel_kararlilik -v   (sunucu/posta içinde)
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
import tur_gunlugu  # noqa: E402
from test_panel_hizli import HizliTemel  # noqa: E402
from test_panel_kaynak import SENSEI  # noqa: E402

GIZLI_SOZ = "Zürafa-Kırk-Yedi gizli cümlem budur"


class GunlukTemel(HizliTemel):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.gunluk = os.path.join(self.dizin, "durum", "turlar.jsonl")
        self.ayar["MAESTRO_TUR_GUNLUGU"] = self.gunluk
        self.assertIsNone(panel.TUR_GUNLUGU["yol"], "açılış çalışmadan yol yok: sınamalar gerçek günlüğe yazmaz")
        panel.TUR_GUNLUGU["yol"] = panel.tur_gunlugu_yolu()          # basla'nın yaptığı
        self.addCleanup(panel.TUR_GUNLUGU.update, yol=None)
        panel.OTURUM.son_turlar.clear()
        panel.OTURUM.hizli_son.clear()
        panel.OTURUM.kart_olcum.clear()
        panel.OTURUM.kesildi = False

    def satirlar(self):
        if not os.path.isfile(self.gunluk):
            return []
        with open(self.gunluk, encoding="utf-8") as f:
            return [json.loads(s) for s in f if s.strip()]

    def ham(self):
        with open(self.gunluk, encoding="utf-8") as f:
            return f.read()

    def kuyruktan(self, m):
        """Sözü kuyruğa koyup (alınma anı yazılır) geri alır: calistir'in yerine."""
        panel.OTURUM.sira_ekle(m)
        x = panel.OTURUM.kuyruk.get_nowait()
        panel.OTURUM.sira.clear()
        x["_basladi"] = time.time()
        return x


class TurGunlugu(GunlukTemel):
    async def test_llm_turu_sureler_arac_kart_ve_soz_yazilmaz(self):
        self.yama("ONAY_SURESI", 30)
        m = self.kuyruktan(self.soz(GIZLI_SOZ, sesli=True))
        await panel.OTURUM.gonder(m)
        await self.metin("Hemen bakıyorum. ")
        await self.arac("tu1", komut="ls")
        await self.arac("tu2", komut="rm -rf /tmp/deneme")
        await self.izin("r1", komut="rm -rf /tmp/deneme")
        await panel.OTURUM.onay_yanitla("r1", False)
        await self.metin("Silmedim, reddettiniz. ")
        await self.bitir()
        s = self.satirlar()
        self.assertEqual(len(s), 1)
        s = s[0]
        self.assertEqual((s["v"], s["kaynak"], s["niyet_yolu"], s["karakter"], s["sesli"]), (1, "konsol", "llm", "maestro", True))
        self.assertEqual(s["soz_uzunluk"], len(GIZLI_SOZ))
        self.assertEqual((s["arac"], s["alt_ajan"], s["kartsiz"]), (2, 0, 1))
        self.assertEqual(s["kart"], {"istek": 1, "izin": 0, "oto": 0, "ret": 1, "sure": 0, "kapandi": 0})
        for alan in ("kuyruk_sn", "ilk_metin_sn", "ilk_ses_sn", "toplam_sn"):
            self.assertIsInstance(s[alan], float, alan)
        self.assertLessEqual(s["ilk_metin_sn"], s["toplam_sn"])
        self.assertLessEqual(s["ilk_ses_sn"], s["toplam_sn"])
        self.assertFalse(s["hata"])
        self.assertEqual(s["sonuc"], "tamam")
        ham = self.ham()
        for parca in ("Zürafa", "Kırk-Yedi", "gizli", "rm -rf", "bakıyorum", "/tmp/deneme"):
            self.assertNotIn(parca, ham, "günlükte söz, yanıt ya da komut olmaz")
        # 2026-12-02 denetimi: araç adı (Bash'te yalnız program adı) günlükte; komutun geri kalanı yok
        self.assertEqual([a["ad"] for a in s["araclar"]], ["Bash:ls", "Bash:rm"])
        self.assertEqual(panel.OTURUM.kart_olcum, {}, "kapanan kartın ölçümü bırakılır")

    async def test_otomatik_onay_ve_hata(self):
        panel.OTURUM.oto_bitis = panel.oto_saati() + 60
        await panel.OTURUM.gonder(self.kuyruktan(self.soz("yaz")))
        await self.izin("r2", komut="touch /tmp/x")
        await panel.OTURUM.isle({"type": "result", "is_error": True})
        s = self.satirlar()[-1]
        self.assertEqual(s["kart"]["oto"], 1)
        self.assertTrue(s["hata"])
        self.assertEqual((s["kod"], s["sonuc"]), ("claude_hata", "hata"))
        self.assertIsNone(s["ilk_ses_sn"], "yazılı turda ilk ses yok")

    async def test_yerel_hizli_yol_satiri(self):
        self.komut_yanit["liste"] = (0, {"tamam": True, "liste": []}, "")
        m = self.kuyruktan(self.soz("kaç dakika kaldı", sesli=True))
        self.assertTrue(await panel.OTURUM.hizli_dene(m))
        s = self.satirlar()[-1]
        self.assertEqual((s["niyet_yolu"], s["niyet"], s["sonuc"], s["arac"]), ("yerel", "zaman_kalan", "tamam", 0))
        self.assertIsInstance(s["ilk_ses_sn"], float)
        self.assertIsInstance(s["ilk_metin_sn"], float)

    async def test_hizli_yol_devredince_llm_satirinda_neden(self):
        m = self.kuyruktan(self.soz("sesi kıs", ajan=SENSEI))
        self.assertFalse(await panel.OTURUM.hizli_dene(m))
        self.assertEqual(self.satirlar(), [], "devredilen söz yerel satır yazmaz")
        await panel.OTURUM.gonder(m)
        await self.bitir()
        s = self.satirlar()[-1]
        self.assertEqual((s["kaynak"], s["niyet_yolu"], s["niyet"], s["devret"], s["ajan"]), ("masa", "llm", "pc_ses", "cihaz_belirsiz", SENSEI))
        self.assertEqual(s["cihaz"], "SENSEI")

    async def test_slack_rutin_kendiliginden_kaynak_turleri(self):
        f = asyncio.get_running_loop().create_future()
        await panel.OTURUM.gonder(self.kuyruktan({"metin": "durum?", "sesli": False, "ekler": [], "slack": {"kanal": "D1", "ts": "1.1"}, "gelecek": f}))
        await self.bitir()
        await panel.OTURUM.gonder(self.kuyruktan({"metin": "[Rutin · Günaydın] takvim", "sesli": False, "ekler": [], "ws": None, "rutin": True,
                                                  "hizli_yok": True}))
        await self.bitir()
        await panel.OTURUM.isle({"type": "assistant", "message": {"content": [{"type": "text", "text": "arka plan bitti"}]}})
        await self.bitir()
        self.assertEqual([s["kaynak"] for s in self.satirlar()], ["slack", "rutin", "kendiliginden"])

    async def test_oturum_kapanirsa_satir_hata(self):
        await panel.OTURUM.gonder(self.kuyruktan(self.soz("uzun iş")))
        await panel.OTURUM.kapat()
        s = self.satirlar()[-1]
        self.assertTrue(s["hata"])
        self.assertEqual(s["kod"], "oturum_kapandi")
        panel.OTURUM.p = self.surec

    async def test_kesildi_ve_ayar_kapali(self):
        await panel.OTURUM.gonder(self.kuyruktan(self.soz("anlat")))
        panel.OTURUM.kesildi = True
        await self.bitir()
        self.assertEqual(self.satirlar()[-1]["iptal"], "kesildi")
        panel.OTURUM.kesildi = False
        self.ayar["MAESTRO_TUR_GUNLUGU"] = "0"
        panel.TUR_GUNLUGU["yol"] = panel.tur_gunlugu_yolu()
        self.assertIsNone(panel.TUR_GUNLUGU["yol"])
        await panel.OTURUM.gonder(self.kuyruktan(self.soz("anlat")))
        await self.bitir()
        self.assertEqual(len(self.satirlar()), 1, "ayar 0: yazılmaz")
        self.assertEqual(len(panel.OTURUM.son_turlar), 2, "sağlık özeti için bellekte yine tutulur")

    async def test_kapanis_turu_satiri(self):
        panel.OTURUM.soz_sayisi = 1
        panel.OTURUM.mesgul = False
        self.ayar["MAESTRO_HAFIZA_KAPANIS_SN"] = "10"

        async def bitir_sonra():
            for _ in range(200):
                if panel.OTURUM.t is not None and panel.OTURUM.t.get("sessiz"):
                    break
                await asyncio.sleep(0.01)
            await panel.OTURUM.isle({"type": "control_request", "request_id": "k1", "request": {"subtype": "can_use_tool", "tool_name": "Bash", "input": {}}})
            await panel.OTURUM.isle({"type": "result"})
        asyncio.get_running_loop().create_task(bitir_sonra())
        s = await panel.OTURUM.hafiza_kapanis("sifirla")
        self.assertEqual(s["durum"], "tamam")
        r = self.satirlar()[-1]
        self.assertEqual((r["kaynak"], r["niyet"], r["kart"]["ret"], r["hata"]), ("kapanis", "kapanis_sifirla", 1, False))


class AracAdi(unittest.TestCase):
    def test_yalniz_program_adi_ve_sure(self):
        ad = tur_gunlugu.arac_adi
        self.assertEqual(ad("Bash", {"command": "maestro-ajan tv durum salon --zaman-asimi 15"}), "Bash:maestro-ajan tv")
        self.assertEqual(ad("Bash", {"command": "FOO=1 timeout 30 /usr/bin/systemctl show x; date"}), "Bash:systemctl")
        self.assertEqual(ad("Bash", {"command": "maestro-api GET dokploy /api/project.all"}), "Bash:maestro-api GET dokploy", "yol yazılmaz")
        self.assertEqual(ad("Bash", {"command": "maestro-api GET /x"}), "Bash:maestro-api")
        self.assertEqual(ad("Bash", {"command": "$(echo gizli)"}), "Bash")
        self.assertEqual(ad("Read", {"file_path": "/etc/x"}), "Read")
        o = tur_gunlugu.olcum()
        tur_gunlugu.arac_basla(o, "a1", "Bash", {"command": "sleep 39"}, an=100.0)
        tur_gunlugu.arac_bitti(o, "a1", an=139.5)
        self.assertEqual(tur_gunlugu.satira(o)["araclar"], [{"ad": "Bash:sleep", "sn": 39.5}])
        for i in range(tur_gunlugu.ARAC_EN_COK + 5):
            tur_gunlugu.arac_basla(o, "x%d" % i, "Read")
        self.assertEqual(len(o["araclar"]), tur_gunlugu.ARAC_EN_COK)
        self.assertNotIn("araclar", tur_gunlugu.satira(tur_gunlugu.olcum()), "araçsız turda alan yok")


class Donme(unittest.TestCase):
    def test_sinirda_eski_dosyaya_doner_ve_bir_kez_yazar(self):
        import tempfile
        d = tempfile.mkdtemp(prefix="tur-")
        yol = os.path.join(d, "a", "turlar.jsonl")
        o = tur_gunlugu.olcum(kaynak="konsol")
        self.assertIsNotNone(tur_gunlugu.yaz(o, yol, en_buyuk=200))
        self.assertIsNone(tur_gunlugu.yaz(o, yol, en_buyuk=200), "aynı ölçüm iki kez yazılmaz")
        for _ in range(3):
            tur_gunlugu.yaz(tur_gunlugu.olcum(kaynak="masa"), yol, en_buyuk=200)
        self.assertTrue(os.path.isfile(yol + ".1"))
        self.assertLess(os.path.getsize(yol), 1000)
        self.assertEqual(tur_gunlugu.yol_coz("0"), None)
        self.assertEqual(tur_gunlugu.yol_coz(""), tur_gunlugu.VARSAYILAN_YOL)
        self.assertIsNone(tur_gunlugu.yaz(tur_gunlugu.olcum(), os.path.join(d, "\0yok")), "yazılamayan yol istisna atmaz")


class Saglik(GunlukTemel):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        panel.GOREVLER.clear()
        self.addCleanup(panel.GOREVLER.clear)
        panel.SAGLIK["nabiz"] = time.monotonic()
        panel.SAGLIK["gecikmeler"].clear()

    async def al(self, **basliklar):
        r = await self.c.get("/saglik", headers=basliklar)
        return r.status, (await r.json() if r.status in (200, 503) else await r.text())

    async def test_saglikli_ve_alanlar(self):
        surekli = asyncio.get_running_loop().create_task(asyncio.sleep(60))
        self.addCleanup(surekli.cancel)
        panel.GOREVLER["calistir"] = surekli
        durum, j = await self.al()
        self.assertEqual(durum, 200)
        self.assertTrue(j["ok"])
        self.assertEqual(j["gorevler"], {"calistir": "calisiyor"})
        self.assertEqual(j["baglanti"]["konsol"], 1)
        self.assertIn("slack_dinleyici", j["baglanti"])
        self.assertIsNone(j["son_tur"])

    async def test_surum_alani(self):
        d = tempfile.mkdtemp(prefix="surum-")
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        self.addCleanup(setattr, panel, "ALTYAPI_DURUM_DIZINI", panel.ALTYAPI_DURUM_DIZINI)
        panel.ALTYAPI_DURUM_DIZINI = d
        _, j = await self.al()
        self.assertIn("surum", j)
        self.assertIsNone(j["surum"])                                        # dosya yok: null
        tam = {"surum": "0.7.24", "commit": "adeaf66", "tarih": "2026-12-22T03:20:00+0100"}
        for yazilan, beklenen in ((json.dumps(tam), tam), (json.dumps(dict(tam, surum=None)), dict(tam, surum=None)),
                                  (json.dumps(dict(tam, surum="<b>", tarih=5, ek="x")), dict(tam, surum=None, tarih=None)),
                                  (json.dumps(dict(tam, commit="$(x)")), None), ("{bozuk", None), ("[]", None)):
            with open(os.path.join(d, "kurulu-surum.json"), "w", encoding="utf-8") as f:
                f.write(yazilan)
            durum, j = await self.al()
            self.assertEqual((durum, j["surum"]), (200, beklenen), yazilan)

    @unittest.skipUnless(os.path.isdir("/proc/self"), "Linux ister")
    async def test_cocuk_once_olsun(self):
        """Bellek sınırında çekirdek paneli değil claude'u ve onun araçlarını seçer; torun puanı devralır, yabancı sürece dokunulmaz."""
        p = await asyncio.create_subprocess_exec("sh", "-c", "read x; cat /proc/self/oom_score_adj", stdin=asyncio.subprocess.PIPE,
                                                 stdout=asyncio.subprocess.PIPE)
        panel.cocuk_once_olsun(p)
        cikti, _ = await p.communicate(b"\n")
        self.assertEqual(int(cikti), panel.COCUK_OOM_PUANI)
        with open("/proc/%d/oom_score_adj" % os.getppid()) as f:
            once = f.read()
        panel.cocuk_once_olsun(type("P", (), {"pid": os.getppid()})())
        with open("/proc/%d/oom_score_adj" % os.getppid()) as f:
            self.assertEqual(f.read(), once)
        panel.cocuk_once_olsun(object())                                     # pid'siz sahte süreç: sessiz

    async def test_gorev_durdu_503(self):
        async def bos():
            return None
        g = asyncio.get_running_loop().create_task(bos())
        await g
        panel.GOREVLER["calistir"] = g
        durum, j = await self.al()
        self.assertEqual(durum, 503)
        self.assertEqual(j["neden"], ["gorev_durdu:calistir"])

    async def test_kuyruk_takildi_ve_tur_takildi(self):
        panel.OTURUM.mesgul = False
        panel.OTURUM.sira.append({"metin": "x", "_alindi": time.time() - 120})
        durum, j = await self.al()
        self.assertEqual((durum, j["neden"], j["kuyruk"]), (503, ["kuyruk_takildi"], 1))
        await panel.OTURUM.gonder(self.kuyruktan(self.soz("uzun")))
        panel.OTURUM.son_cikti = time.time() - 1300
        panel.OTURUM.sira[:] = [{"metin": "x", "_alindi": time.time() - 30}]
        durum, j = await self.al()
        self.assertEqual((durum, j["uyari"], j["neden"]), (200, ["tur_takildi"], []), "takılan tur yalnız uyarı")
        panel.OTURUM.sira[:] = [{"metin": "x", "_alindi": time.time() - 700}]
        durum, j = await self.al()
        self.assertEqual((durum, j["neden"]), (503, ["tur_takildi_kuyruk_bekliyor"]))
        panel.OTURUM.sira.clear()
        await self.bitir()

    async def test_art_arda_hata_uyari_ve_son_tur(self):
        for _ in range(3):
            await panel.OTURUM.gonder(self.kuyruktan(self.soz("x")))
            await panel.OTURUM.isle({"type": "result", "is_error": True})
        durum, j = await self.al()
        self.assertEqual(durum, 200)
        self.assertIn("art_arda_hata", j["uyari"])
        self.assertEqual(j["art_arda_hata"], 3)
        self.assertEqual((j["son_tur"]["hata"], j["son_tur"]["kod"]), (True, "claude_hata"))

    async def test_nabiz_yok_ve_dongu_yavas(self):
        panel.GOREVLER["nabiz"] = asyncio.get_running_loop().create_task(asyncio.sleep(60))
        self.addCleanup(panel.GOREVLER["nabiz"].cancel)
        panel.SAGLIK["nabiz"] = time.monotonic() - 30
        panel.SAGLIK["gecikmeler"].append((time.monotonic(), 3.5))
        durum, j = await self.al()
        self.assertEqual((durum, j["neden"]), (503, ["nabiz_yok"]))
        self.assertIn("dongu_yavas", j["uyari"])
        self.assertEqual(j["dongu"]["en_cok_gecikme_ms_60sn"], 3500)

    async def test_tunelden_ve_masadan_kapali(self):
        durum, _ = await self.al(**{"Cf-Ray": "abc"})
        self.assertEqual(durum, 403)
        r = await self.c.get("/saglik", headers={"X-Maestro-Yerel": "yanlis", "X-Maestro-Masa": "aj_0123456789ab"})
        self.assertIn(r.status, (403, 404))


class TekrarBastirma(GunlukTemel):
    async def test_ayni_baglantidan_ayni_is_uc_saniyede_bir_kez(self):
        bitis = time.time() + 600
        self.komut_yanit["kur"] = (0, {"tamam": True, "kayit": {"id": 7, "tur": "zamanlayici", "sure_sn": 600, "sonraki_utc": bitis}}, "")
        m1 = self.kuyruktan(self.soz("10 dakika say", sesli=True))
        self.assertTrue(await panel.OTURUM.hizli_dene(m1))
        m2 = self.kuyruktan(self.soz("10 dakika say", sesli=True))
        m2["_alindi"] = m1["_alindi"] + 1.2
        self.assertTrue(await panel.OTURUM.hizli_dene(m2))
        self.assertEqual(self.cumle(), "Zaten yaptım.")
        self.assertEqual(len(self.komutlar), 1, "ikinci söz yürütülmedi")
        self.assertTrue(self.toplayici.var("tekrarı bastırıldı", "niyet=zaman_kur"))
        self.assertEqual(self.satirlar()[-1]["sonuc"], "tekrar_bastirildi")
        self.assertIn("Zaten yaptım.", [t for _, t in self.http.istekler], "sesli turda söylenir")
        # 3 sn'den sonra yeniden yürür
        m3 = self.kuyruktan(self.soz("10 dakika say"))
        m3["_alindi"] = m1["_alindi"] + 3.5
        self.assertTrue(await panel.OTURUM.hizli_dene(m3))
        self.assertEqual(len(self.komutlar), 2)

    async def test_baska_baglanti_ya_da_baska_arguman_yurur(self):
        self.komut_yanit["kur"] = (0, {"tamam": True, "kayit": {"id": 7, "tur": "zamanlayici", "sure_sn": 600, "sonraki_utc": time.time() + 600}}, "")
        m1 = self.kuyruktan(self.soz("10 dakika say"))
        self.assertTrue(await panel.OTURUM.hizli_dene(m1))
        await self.sensei_baglan()                       # kapanışı sınama temizliği yapar
        m2 = self.kuyruktan(self.soz("10 dakika say", ws=self.sunucu_ws(SENSEI), ajan=SENSEI))
        m2["_alindi"] = m1["_alindi"] + 0.5
        self.assertTrue(await panel.OTURUM.hizli_dene(m2), "başka cihaz: çift söz ayıklaması onun işi, burada yürür")
        m3 = self.kuyruktan(self.soz("5 dakika say"))
        m3["_alindi"] = m1["_alindi"] + 0.7
        self.assertTrue(await panel.OTURUM.hizli_dene(m3))
        self.assertEqual(len(self.komutlar), 3)

    async def test_onceki_hataliysa_sonucu_soyler(self):
        self.komut_yanit["kur"] = (74, None, "çevrimdışı")
        m1 = self.kuyruktan(self.soz("10 dakika say"))
        self.assertTrue(await panel.OTURUM.hizli_dene(m1))
        m2 = self.kuyruktan(self.soz("10 dakika say"))
        m2["_alindi"] = m1["_alindi"] + 1
        self.assertTrue(await panel.OTURUM.hizli_dene(m2))
        self.assertEqual(self.cumle(), "Az önce denedim: SENSEI çevrimdışı; zamanlayıcıyı kuramadım.")
        self.assertEqual(len(self.komutlar), 1)

    async def test_alinma_ani_yoksa_bastirmaz(self):
        self.komut_yanit["sustur"] = (0, {"tamam": True, "sustu": 1}, "")
        self.assertTrue(await panel.OTURUM.hizli_dene(self.soz("sustur")))
        self.assertTrue(await panel.OTURUM.hizli_dene(self.soz("sustur")))
        self.assertEqual(len(self.komutlar), 2)


if __name__ == "__main__":
    unittest.main()
