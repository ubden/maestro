# -*- coding: utf-8 -*-
"""Panelin yerel hızlı yolu (2026-12-01; sunucu/pi/panel/panel.py Oturum.hizli_dene + hizli_yurut): eşleşen söz Claude'a
gitmeden yürütülür, sonuç cihazdan okunup tek cümleyle (sesli turda TTS ile) yanıtlanır; eşleşmeyen, kaynağı belirsiz ya da
yürütücünün devrettiği söz Claude'a gider (ikinci kez yayınlanmadan). Claude süreci, merkez, SENSEI sarmalayıcısı ve
ElevenLabs taklit edilir.

Çalıştırma:  python -m unittest test_panel_hizli -v   (sunucu/posta içinde)
"""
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
from test_panel_kaynak import SENSEI, KaynakTemel  # noqa: E402
from test_panel_masa import AJAN  # noqa: E402

TV = "tv_0123456789ab"


def hizli_saat(utc, ofset):
    return panel.hizli.saat_metni(utc, None, ofset)


class HizliTemel(KaynakTemel):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.yama("HIZLI_BEKLE", {"guc": 0, "on_plan": 0, "kilit": 0})
        self.komutlar, self.komut_yanit = [], {}

        async def komut(argv, sure=45):
            self.komutlar.append(list(argv))
            y = self.komut_yanit.get(argv[1], (0, {"tamam": True}, ""))
            return y(argv) if callable(y) else y
        self.yama("hizli_komut", komut)
        self.merkez, self.merkez_yanit = [], []

        async def merkez(yol, govde, sure):
            self.merkez.append((yol, govde))
            return self.merkez_yanit.pop(0) if self.merkez_yanit else {"kod": 0, "sonuc": {}}
        self.yama("hizli_merkez", merkez)
        eski_istek = panel.ag_istek

        async def ag_istek(yontem, yol, govde=None, sure=15, akis=False):
            if yol == "/yerel/tv/cihazlar":
                return 200, [{"id": TV, "ad": "Salon TV"}]
            return await eski_istek(yontem, yol, govde, sure, akis)
        self.yama("ag_istek", ag_istek)
        panel.HIZLI_RUTIN_ONBELLEK.update(zaman=0.0, liste=[])
        self.addCleanup(panel.HIZLI_RUTIN_ONBELLEK.update, zaman=0.0, liste=[])
        self.rutin_dizin = tempfile.mkdtemp(prefix="rutin-")
        self.addCleanup(shutil.rmtree, self.rutin_dizin, ignore_errors=True)
        self.addCleanup(setattr, panel.rutin, "RUTIN_DIZIN", panel.rutin.RUTIN_DIZIN)
        self.addCleanup(setattr, panel.rutin, "DURUM_DIZIN", panel.rutin.DURUM_DIZIN)
        panel.rutin.RUTIN_DIZIN = self.rutin_dizin
        panel.rutin.DURUM_DIZIN = os.path.join(self.rutin_dizin, "durum")
        panel.OTURUM.yerel_notlar.clear()

    def soz(self, metin, sesli=False, ws=None, ajan=None):
        m = {"metin": metin, "sesli": sesli, "ekler": [], "ws": ws or self.konsol}
        if ajan:
            m["masa"] = ajan
        return m

    def cumle(self):
        d = self.yayin("delta")
        return d[-1]["metin"] if d else None


class Zaman(HizliTemel):
    async def test_zamanlayici_kurulur_claude_harcanmaz_ses_ve_not(self):
        bitis = time.time() + 300
        self.komut_yanit["kur"] = (0, {"tamam": True, "kayit": {"id": 7, "tur": "zamanlayici", "etiket": "çay", "sure_sn": 300,
                                                               "sonraki_utc": bitis}, "kod": 0}, "")
        m = self.soz("Maestro, çay için 5 dakikalık zamanlayıcı kurar mısın?", sesli=True)
        self.assertTrue(await panel.OTURUM.hizli_dene(m))
        self.assertEqual(self.komutlar, [["maestro-sensei-zaman", "kur", "--sure=5 dakikalık", "--etiket=çay"]])
        beklenen = "Çay için 5 dakikalık zamanlayıcı kurdum, bitişi %s." % time.strftime("%H:%M", time.localtime(bitis))
        self.assertEqual(self.cumle(), beklenen)
        k = self.yayin("kullanici")[-1]
        self.assertTrue(k["yerel"])
        self.assertTrue(self.yayin("bitti")[-1]["yerel"])
        self.assertEqual(self.icerik(), [], "Claude'a hiçbir şey yazılmadı")
        self.assertIn(panel.sese_metni(beklenen), [t for _, t in self.http.istekler], "cümle seslendirildi (süzgeçten geçmiş hâli)")
        self.assertIn("beş dakikalık", panel.sese_metni(beklenen), "sayı Türkçe okunur (sese hazırlama, 2026-12-01)")
        self.assertFalse(panel.OTURUM.mesgul)
        self.assertTrue(panel.OTURUM.bos.is_set())
        self.assertTrue(self.toplayici.var("niyet_yolu=yerel", "niyet=zaman_kur"))
        self.assertEqual(panel.OTURUM.gecmis[-1]["metin"], beklenen)
        # sonraki Claude turu yapılanı not olarak görür; not bir kez gider
        await panel.OTURUM.gonder(self.soz("onu 10 dakikaya çıkar"))
        self.assertIn("[Yerel hızlı yol (sen değil, panel yaptı):", self.icerik()[-1])
        self.assertIn("zamanlayıcı kurdum", self.icerik()[-1])
        self.assertTrue(self.toplayici.var("niyet_yolu=llm"))
        await self.bitir()
        await panel.OTURUM.gonder(self.soz("teşekkürler"))
        self.assertEqual(self.icerik()[-1], "teşekkürler")
        await self.bitir()

    async def test_saat_senseinin_diliminde(self):
        self.yama("HIZLI_SENSEI_TZ", {"ofset": None})
        u = int(time.time()) // 60 * 60 + 600
        self.komut_yanit["liste"] = (0, {"tamam": True, "liste": [], "zaman": {"tz": "UTC +0"}}, "")
        self.assertTrue(await panel.OTURUM.hizli_dene(self.soz("alarmları göster")))
        self.assertEqual(panel.HIZLI_SENSEI_TZ["ofset"], 0, "dilim SENSEI'nin yanıtından öğrenilir")
        self.komut_yanit["alarm"] = (0, {"tamam": True, "kayit": {"id": 9, "tur": "alarm", "sonraki_utc": u}}, "")
        self.assertTrue(await panel.OTURUM.hizli_dene(self.soz("alarm kur saat 7")))
        self.assertEqual(self.cumle(), "Alarm kurdum: %s." % hizli_saat(u, 0))

    async def test_sensei_cevrimdisi_ve_cihazda_komut_yok(self):
        self.komut_yanit["kur"] = (74, None, "çevrimdışı")
        self.assertTrue(await panel.OTURUM.hizli_dene(self.soz("10 dakika say")))
        self.assertEqual(self.cumle(), "SENSEI çevrimdışı; zamanlayıcıyı kuramadım.")
        self.komut_yanit["alarm"] = (127, None, "yok")
        self.assertTrue(await panel.OTURUM.hizli_dene(self.soz("yarın 7'de uyandır")))
        self.assertEqual(self.komutlar[-1], ["maestro-sensei-zaman", "alarm", "--saat", "07:00", "--yarin", "--etiket=uyandırma"])
        self.assertEqual(self.cumle(), "SENSEI'de zamanlayıcı özelliği henüz kurulu değil; alarmı kuramadım.")

    async def test_sure_anlasilmazsa_claudea_devreder_tek_yayin(self):
        self.komut_yanit["kur"] = (2, {"tamam": False, "hata": "süre anlaşılmadı"}, "")
        m = self.soz("on dokuz buçuk saniye say")
        self.assertFalse(await panel.OTURUM.hizli_dene(m))
        self.assertTrue(m["yayinlandi"])
        await panel.OTURUM.gonder(m)
        self.assertEqual(len(self.yayin("kullanici")), 1, "söz bir kez yayınlandı")
        self.assertEqual(self.icerik()[-1], "on dokuz buçuk saniye say")
        self.assertTrue(self.toplayici.var("hızlı yol devretti", "sure_anlasilmadi"))
        await self.bitir()

    async def test_kalan_iptal_sustur(self):
        liste = {"tamam": True, "liste": [{"id": 3, "tur": "zamanlayici", "etiket": "çay", "kalan_sn": 250, "sonraki_utc": time.time() + 250},
                                          {"id": 4, "tur": "alarm", "etiket": "uyandırma", "kalan_sn": 30000, "sonraki_utc": time.time() + 30000}]}
        self.komut_yanit["liste"] = (0, liste, "")
        self.assertTrue(await panel.OTURUM.hizli_dene(self.soz("kaç dakika kaldı")))
        self.assertEqual(self.cumle(), "Çay için 4 dakika 10 saniye kaldı.")
        self.komut_yanit["iptal"] = lambda argv: (0, {"tamam": True, "iptal": [int(argv[2])]}, "")
        self.assertTrue(await panel.OTURUM.hizli_dene(self.soz("zamanlayıcıyı iptal et")))
        self.assertEqual(self.komutlar[-1], ["maestro-sensei-zaman", "iptal", "3"])
        self.assertEqual(self.cumle(), "Çay zamanlayıcısını iptal ettim.")
        self.komut_yanit["sustur"] = (5, {"tamam": False}, "")
        self.assertTrue(await panel.OTURUM.hizli_dene(self.soz("sustur")))
        self.assertEqual(self.cumle(), "Çalan bir zil yok.")
        self.komut_yanit["sustur"] = (0, {"tamam": True, "sustu": 1}, "")
        self.assertTrue(await panel.OTURUM.hizli_dene(self.soz("alarmı sustur")))
        self.assertEqual(self.cumle(), "Susturdum.")

    async def test_belirsizlikte_devret(self):
        iki = {"tamam": True, "liste": [{"id": 3, "tur": "zamanlayici", "etiket": "çay", "kalan_sn": 250},
                                        {"id": 5, "tur": "zamanlayici", "etiket": "makarna", "kalan_sn": 500}]}
        self.komut_yanit["liste"] = (0, iki, "")
        self.assertFalse(await panel.OTURUM.hizli_dene(self.soz("zamanlayıcıyı iptal et")), "hangisi belli değil")
        panel.OTURUM.mesgul = False
        panel.OTURUM.bos.set()
        self.komut_yanit["liste"] = (0, {"tamam": True, "liste": []}, "")
        self.assertFalse(await panel.OTURUM.hizli_dene(self.soz("ne kadar kaldı")), "zamanlayıcı yokken 'ne kadar kaldı' başka şey olabilir")
        panel.OTURUM.mesgul = False
        panel.OTURUM.bos.set()
        self.assertTrue(await panel.OTURUM.hizli_dene(self.soz("kaç dakika kaldı")))
        self.assertEqual(self.cumle(), "Kurulu zamanlayıcı yok.")


class Cihaz(HizliTemel):
    async def test_televizyon_uyut_ve_durum_okunur(self):
        self.merkez_yanit = [{"kod": 0, "sonuc": {}}, {"kod": 0, "sonuc": {"durum": {"guc": "uykuda"}}}]
        self.assertTrue(await panel.OTURUM.hizli_dene(self.soz("televizyonu kapat")))
        self.assertEqual([(y, g["islem"], g["cihaz"]) for y, g in self.merkez], [("/yerel/tv", "uyut", TV), ("/yerel/tv", "durum", TV)])
        self.assertTrue(self.merkez[0][1]["kaynak"].startswith("hizli:"))
        self.assertEqual(self.cumle(), "Televizyon uykuda.")
        self.merkez, self.merkez_yanit = [], [{"kod": 0, "sonuc": {}}, {"kod": 0, "sonuc": {"durum": {"guc": "uyanik"}}}]
        self.assertTrue(await panel.OTURUM.hizli_dene(self.soz("televizyonu uyut")))
        self.assertIn("hâlâ açık", self.cumle(), "doğrulanamayan iş 'tamam' denmez")
        self.merkez, self.merkez_yanit = [], [{"kod": 0, "sonuc": {}}, {"kod": -1, "hata": "zaman_asimi"}]
        self.assertTrue(await panel.OTURUM.hizli_dene(self.soz("televizyonu aç")))
        self.assertEqual(self.cumle(), "Televizyona uyandırma komutunu gönderdim; durumunu doğrulayamadım.")
        self.merkez, self.merkez_yanit = [], [{"kod": 100, "hata": "cihaz_bulunamadi"}]
        self.assertTrue(await panel.OTURUM.hizli_dene(self.soz("televizyonu aç")))
        self.assertEqual(self.cumle(), "Televizyonu açamadım: televizyon kapalı ya da ağda değil.")
        self.assertEqual(len(self.merkez), 1, "ulaşılamayan televizyonda durum okunmaz, yeniden denenmez")

    async def test_televizyon_acik_mi_tek_okuma(self):
        """2026-12-01: kapalı televizyonda "açık mı" ~40 sn sürmüş, bir kez "bilmiyorum" denmişti. Hızlı yol tek okuma yapar
        (15 sn sınırla); kapalı ya da ağda değilse bunu net söyler, yeniden denemez."""
        self.merkez_yanit = [{"kod": 0, "sonuc": {"durum": {"guc": "uyanik", "on_plan": "com.netflix.ninja"}}}]
        self.assertTrue(await panel.OTURUM.hizli_dene(self.soz("Televizyon açık mı?")))
        self.assertEqual(self.cumle(), "Televizyon açık.")
        self.assertEqual([(y, g["islem"], g["cihaz"], g["zaman_asimi_sn"]) for y, g in self.merkez], [("/yerel/tv", "durum", TV, 15)])
        for yanit, beklenen in (({"kod": 0, "sonuc": {"durum": {"guc": "uykuda"}}}, "Televizyon uykuda."),
                                ({"kod": 0, "sonuc": {"durum": {"guc": "uyukluyor"}}}, "Televizyon açık, ekran koruyucuda."),
                                ({"kod": -1, "hata": "cihaz_ulasilamiyor"}, "Televizyon kapalı ya da ağda değil."),
                                ({"kod": 100, "hata": "cihaz_bulunamadi"}, "Televizyon kapalı ya da ağda değil."),
                                ({"kod": 100, "hata": "adb_kapali"}, "Televizyon kapalı ya da ağda değil."),
                                ({"kod": -1, "hata": "zaman_asimi"}, "Televizyon yanıt vermedi; büyük olasılıkla kapalı ya da ağda değil."),
                                ({"kod": -1, "hata": "ortak_ag_yok"}, "Televizyonun durumunu okuyamadım: televizyonun ağında çevrimiçi ajan yok."),
                                ({"kod": 0, "sonuc": {}}, "Televizyona ulaştım ama gücünü okuyamadım.")):
            with self.subTest(yanit):
                self.merkez, self.merkez_yanit = [], [yanit]
                self.assertTrue(await panel.OTURUM.hizli_dene(self.soz("televizyon kapalı mı")))
                self.assertEqual(self.cumle(), beklenen)
                self.assertEqual(len(self.merkez), 1, "tek okuma")
        self.assertEqual(self.icerik(), [], "Claude'a gitmedi")
        self.assertTrue(self.toplayici.var("niyet_yolu=yerel", "niyet=tv_durum", "sonuc=ulasilamadi"))

    async def test_televizyon_acik_mi_senseiden_ve_tekrari(self):
        self.merkez_yanit = [{"kod": -1, "hata": "cihaz_ulasilamiyor"}]
        m1 = self.soz("Sensei, televizyon şu an açık mı?", ajan=SENSEI)
        m1["_alindi"] = time.time()                      # alınma anı (kuyruğun yazdığı): tekrar bastırma buna bakar
        self.assertTrue(await panel.OTURUM.hizli_dene(m1), "SENSEI'den de hızlı yol")
        self.assertEqual(self.cumle(), "Televizyon kapalı ya da ağda değil.")
        m2 = self.soz("Sensei, televizyon şu an açık mı?", ajan=SENSEI)
        m2["_alindi"] = m1["_alindi"] + 1.0
        self.assertTrue(await panel.OTURUM.hizli_dene(m2))
        self.assertEqual(self.cumle(), "Televizyon kapalı ya da ağda değil.", "soru tekrarında aynı yanıt (\"Zaten yaptım.\" değil)")
        self.assertEqual(len(self.merkez), 1, "ikinci söz yeniden okumaz")

    async def test_kapali_televizyonu_uyut(self):
        self.merkez_yanit = [{"kod": -1, "hata": "cihaz_ulasilamiyor"}]
        self.assertTrue(await panel.OTURUM.hizli_dene(self.soz("televizyonu kapat")))
        self.assertEqual(self.cumle(), "Televizyon zaten kapalı ya da ağda değil.")
        self.assertEqual(len(self.merkez), 1)
        self.merkez, self.merkez_yanit = [], [{"kod": -1, "hata": "cihaz_ulasilamiyor"}]
        self.assertTrue(await panel.OTURUM.hizli_dene(self.soz("televizyonun sesini kıs")))
        self.assertEqual(self.cumle(), "Televizyonun sesini ayarlayamadım: televizyon kapalı ya da ağda değil.")

    async def test_televizyon_sesi_ve_uygulama(self):
        self.merkez_yanit = [{"kod": 0, "sonuc": {"ses": {"seviye": 3, "en_cok": 15, "yuzde": 20}}}]
        self.assertTrue(await panel.OTURUM.hizli_dene(self.soz("televizyonun sesini yüzde 20 yap")))
        self.assertEqual(self.merkez[-1][1]["arg"], {"ses": "ayarla", "deger": 20})
        self.assertEqual(self.cumle(), "Televizyonun sesi yüzde 20.")
        self.merkez_yanit = [{"kod": 0, "sonuc": {"paket": "com.netflix.ninja"}}, {"kod": 0, "sonuc": {"durum": {"guc": "uyanik", "on_plan": "com.netflix.ninja"}}}]
        self.assertTrue(await panel.OTURUM.hizli_dene(self.soz("televizyonda Netflix'i aç")))
        self.assertEqual(self.cumle(), "Netflix açıldı.")
        self.assertFalse(await panel.OTURUM.hizli_dene(self.soz("Netflix'i aç")), "televizyon anılmadı, konsoldan: belirsiz")

    async def test_ana_pc_ses_kilit_medya(self):
        self.merkez_yanit = [{"kod": 0, "sonuc": {"ad": "ses_ayarla", "ses": {"seviye": 30, "sessiz": False}}}]
        self.assertTrue(await panel.OTURUM.hizli_dene(self.soz("sesi 30'a ayarla")))
        yol, g = self.merkez[-1]
        self.assertEqual((yol, g["ajan"], g["tur"], g["arg"]), ("/yerel/gorev", AJAN, "kisayol", {"ad": "ses_ayarla", "deger": 30}))
        self.assertEqual(self.cumle(), "Bilgisayarın sesi yüzde 30.")
        self.merkez_yanit = [{"kod": 0, "sonuc": {}}, {"kod": 0, "sonuc": {"oturumlar": [{"oturum": 1, "etkin": True, "kilitli": True}]}}]
        self.assertTrue(await panel.OTURUM.hizli_dene(self.soz("ekranı kilitle")))
        self.assertEqual([g["tur"] for _, g in self.merkez[-2:]], ["kilitle", "oturum_bilgi"])
        self.assertEqual(self.cumle(), "Ana PC kilitlendi.")
        self.merkez_yanit = [{"kod": 0, "sonuc": {}}]
        self.assertTrue(await panel.OTURUM.hizli_dene(self.soz("müziği durdur")))
        self.assertEqual(self.merkez[-1][1]["arg"], {"ad": "medya_oynat_duraklat"})
        self.assertIn("göremiyorum", self.cumle(), "durumu okunamayan iş dürüstçe söylenir")

    async def test_ana_pc_cevrimdisi(self):
        panel.AG["liste"][0]["cevrimici"] = False
        self.assertTrue(await panel.OTURUM.hizli_dene(self.soz("sesi kıs")))
        self.assertEqual(self.cumle(), "Ana PC çevrimdışı.")
        self.assertEqual(self.merkez, [])

    async def test_senseiden_cihazsiz_ses_claudea_gider(self):
        m = self.soz("sesi kıs", ajan=SENSEI)
        self.assertFalse(await panel.OTURUM.hizli_dene(m))
        self.assertNotIn("yayinlandi", m, "kaynak reddinde hiçbir şey yayınlanmaz")
        self.assertEqual(self.yayin("kullanici"), [])
        self.assertTrue(self.toplayici.var("niyet_yolu=llm", "cihaz_belirsiz"))
        self.merkez_yanit = [{"kod": 0, "sonuc": {"paket": "com.netflix.ninja"}}, {"kod": 0, "sonuc": {"durum": {"guc": "uyanik", "on_plan": "x"}}}]
        self.assertTrue(await panel.OTURUM.hizli_dene(self.soz("Netflix'i aç", ajan=SENSEI)), "SENSEI'den televizyon sayılır")
        self.assertIn("ön planda henüz görünmüyor", self.cumle())


class Genel(HizliTemel):
    async def test_ayar_kapali_ve_eslesmeyen(self):
        self.ayar["MAESTRO_HIZLI_YOL"] = "0"
        self.assertFalse(await panel.OTURUM.hizli_dene(self.soz("10 dakika say")))
        del self.ayar["MAESTRO_HIZLI_YOL"]
        self.assertFalse(await panel.OTURUM.hizli_dene(self.soz("yedekler ne durumda")))
        self.assertFalse(await panel.OTURUM.hizli_dene(dict(self.soz("10 dakika say"), slack={"kanal": "D1"})))
        self.assertFalse(await panel.OTURUM.hizli_dene(dict(self.soz("10 dakika say"), ekler=["gelen/a.png"])))
        self.assertEqual(self.komutlar, [])

    async def test_hata_sozu_kaybettirmez_durum_temizlenir(self):
        async def patla(e, kaynak):
            raise RuntimeError("deneme")
        self.yama("hizli_yurut", patla)
        m = self.soz("10 dakika say")
        with self.assertRaises(RuntimeError):
            await panel.OTURUM.hizli_dene(m)
        self.assertFalse(panel.OTURUM.mesgul)
        self.assertTrue(panel.OTURUM.bos.is_set())
        self.assertTrue(m["yayinlandi"], "calistir sözü Claude'a ikinci yayın olmadan verir")

    async def test_rutin_tetigi_ve_maestro_turu_sirasi(self):
        r = {"ad": "deneme_modu", "baslik": "Deneme modu", "tetik": ["deneme modu"],
             "adimlar": [{"tur": "soyle", "metin": "Deneme modu hazır."},
                         {"tur": "maestro_turu", "istem": "takvimde bugün ne var, kısa söyle"}]}
        with open(os.path.join(self.rutin_dizin, "deneme_modu.json"), "w", encoding="utf-8") as f:
            json.dump(r, f, ensure_ascii=False)
        m = self.soz("Maestro, deneme modu", sesli=True)
        self.assertTrue(await panel.OTURUM.hizli_dene(m))
        self.assertEqual(self.cumle(), "Deneme modu hazır.")
        sira = await self.soz_al()
        self.assertEqual(sira["metin"], "[Rutin · Deneme modu] takvimde bugün ne var, kısa söyle")
        self.assertTrue(sira["hizli_yok"] and sira["sesli"])
        self.assertIs(sira["ws"], self.konsol, "Maestro turu aynı cihazdan yanıtlanır")
        self.assertFalse(await panel.OTURUM.hizli_dene(sira), "rutinin Maestro turu hızlı yola girmez")
        self.assertTrue(self.toplayici.var("rutin: ad=deneme_modu durum=tamam"))
        self.assertTrue(await panel.OTURUM.hizli_dene(self.soz("deneme modu")))
        self.assertEqual(self.cumle(), "Deneme modu az önce çalıştı; yinelemedim.", "10 sn içinde ikinci tetik")


if __name__ == "__main__":
    unittest.main()
