"""SENSEI 0.7.0 ses verme (ses istemcisi 0.4.0): panelden gelen ses parçasının çözülüp çalınması, çıkış aygıtının
kendiliğinden seçimi (aygıt yokken sessiz atlama, takılınca yeniden başlatmadan geçiş), yüzün dalgası, altyazının sesle
akışı ve kapsam denetimi, kendi sesimiz çalarken yankı kuralları (bulutta yalnız durdurma/hitap, yerel sözcük bastırılır),
masa_ses_kes ve sınama komutları. Sahte çözücü ve çalıcı; ağ ve ses aygıtı yok, Windows'ta da koşar."""

import asyncio
import json
import os
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from sensei import yuz as yz  # noqa: E402
from sensei.ses import etkin as et  # noqa: E402
from sensei.ses import stt as st  # noqa: E402
from sensei.ses import uc  # noqa: E402
from test_ses_etkin import AJAN, SahteMikrofon, SahteStt  # noqa: E402
from test_ses_sozcuk import YerelSozcuk  # noqa: E402


async def sahte_coz(veri):
    """mp3 yerine: her bayt 10 ms ses (b"x" * 30 → 0,3 sn); zarf 0,1 sn adımlı."""
    sure = len(veri) / 100.0
    if veri.startswith(b"BOZUK"):
        return uc.CozulmusSes(veri, b"", 22050, sure, (), "mp3 çözülemedi: sahte")
    pcm = b"\x00\x10" * int(22050 * sure)
    return uc.CozulmusSes(veri, pcm, 22050, sure, tuple(0.5 for _ in range(max(1, round(sure / uc.ZARF_ADIM)))))


class SahteCalici:
    hepsi = []

    def __init__(self, aygit):
        self.aygit = aygit
        self.calinan = []
        self.kesildi = False
        self._kes = asyncio.Event()
        SahteCalici.hepsi.append(self)

    async def cal(self, ses, basladi=None, etiket="yanit"):
        self.calinan.append((ses.sure_sn, etiket))
        if basladi:
            basladi(time.monotonic())
        try:
            await asyncio.wait_for(self._kes.wait(), ses.sure_sn)
        except asyncio.TimeoutError:
            return True
        return False

    async def kes(self):
        self.kesildi = True
        self._kes.set()


class Calma(YerelSozcuk):
    ayar = {"yerel_sozcuk": False, "calma_kuyruk_ms": 100}

    def istemci_ek(self):
        SahteCalici.hepsi = []
        return {"cozucu": sahte_coz, "calici_fabrikasi": SahteCalici}

    async def asyncSetUp(self):
        self.yama(et, "CIKIS_ONBELLEK_SN", 0.0)
        self.yama(et, "SAYFA_EN_AZ_SN", 0.3)
        self.yama(et, "SON_SAYFA_EK_SN", 0.0)
        self.yama(et, "SES_BEKLE_SN", 0.2)
        self.yama(et, "SANAL_KUYRUK_SN", 0.2)
        self.yama(et, "ARA_BEKLE_SN", 0.5)
        await super().asyncSetUp()

    async def ses(self, veri, soz="", karakter="sensei", sira=0):
        await self.panel(t="ses", sira=sira, boyut=len(veri), soz=soz, karakter=karakter, veri=veri)

    async def etkin(self, neden="dokunma"):
        await self.panel(t="masa_etkin_uc", acik=True, ben=True, uc="ajan:" + AJAN, ad="SENSEI", tur="sensei",
                         neden=neden, ses="cihaz")
        await self.kosul(lambda: self.ist.ben)

    def metinler(self):
        return [y.get("metin") for y in self.surucu.yuzler if y.get("metin")]


class CalmaYolu(Calma):
    async def test_aygit_yokken_sessiz_atlanir_yuz_ve_altyazi_surer(self):
        await self.ses(b"x" * 30, soz="Saat on dört otuz.")
        await self.kosul(lambda: self.giden("masa_tts", olay="bitti"))
        self.assertEqual(SahteCalici.hepsi, [], "aygıt yok: aplay çalışmaz")
        self.assertTrue(self.giden("masa_tts", olay="basladi"), "panele çalma başı (yankı kapısı)")
        k = [y for y in self.surucu.yuzler if y.get("durum") == "konusuyor" or "zarf" in y]
        self.assertTrue(any(y.get("zarf") for y in k), "yüzün dalgası sesin zarfıyla")
        self.assertIn("Saat on dört otuz.", self.metinler(), "altyazı parçanın metni")
        await self.ses(b"x" * 10, soz="İkinci.")
        await self.kosul(lambda: len(self.giden("masa_tts", olay="bitti")) == 2)
        yok = [k for k in self.kayitlar if k.startswith("ses çıkışı yok")]
        self.assertEqual(len(yok), 1, "aygıt yok bilgisi günlükte en çok bir kez")
        self.assertEqual(self.ist.ses_ozet["sessiz_atlanan"], 2)
        self.assertFalse(any("hata" in k.lower() for k in self.kayitlar if "ses" in k), self.kayitlar)

    async def test_adaptor_takilinca_yeniden_baslatmadan_calar(self):
        await self.ses(b"x" * 10, soz="Bir.")
        await self.kosul(lambda: self.giden("masa_tts", olay="bitti"))
        self.cikis = "plughw:CARD=Adaptor,DEV=0"
        await self.ses(b"x" * 10, soz="İki.")
        await self.kosul(lambda: SahteCalici.hepsi and SahteCalici.hepsi[-1].calinan)
        self.assertEqual(SahteCalici.hepsi[-1].aygit, "plughw:CARD=Adaptor,DEV=0")
        self.assertIn("ses çıkışı: plughw:CARD=Adaptor,DEV=0", self.kayitlar)

    async def test_cozulemeyen_ses_turu_bozmaz(self):
        await self.ses(b"BOZUK" + b"x" * 5, soz="Bozuk parça.")
        await self.kosul(lambda: self.ist.ses_ozet["cozulemeyen"] == 1)
        await self.ses(b"x" * 10, soz="Sağlam parça.")
        await self.kosul(lambda: "Sağlam parça." in self.metinler())

    async def test_sesli_tur_altyazi_sesle_ve_sonra_dinleme(self):
        await self.etkin()
        await self.sesler(-65.0, st.YerelVad.KALIBRASYON_KARE + 2)
        r = await self.ist.istek({"islem": "soz_dene", "metin": "Sensei, saat kaç?"})
        self.assertTrue(r["tamam"])
        await self.panel(t="kullanici", metin="Sensei, saat kaç?", masa=AJAN, karakter="sensei")
        await self.panel(t="delta", metin="Saat on dört otuz.")
        await self.ses(b"x" * 20, soz="Saat on dört otuz.")
        await self.panel(t="bitti", karakter="sensei")
        await self.kosul(lambda: self.ist.durum.durum == "hazir", 4)
        self.assertIn("Saat on dört otuz.", self.metinler())
        self.assertFalse(any("kapsamıyor" in k for k in self.kayitlar), "ses yanıtı kapsadı: yazı tekrar gösterilmez")
        self.assertTrue(self.ist.acik_dinleme(), "yanıttan sonra takip penceresi")

    async def test_ses_yaniti_kapsamazsa_yanitin_tamami_yaziyla(self):
        await self.etkin()
        await self.sesler(-65.0, st.YerelVad.KALIBRASYON_KARE + 2)
        await self.ist.istek({"islem": "soz_dene", "metin": "Sensei, anlat."})
        await self.panel(t="kullanici", metin="Sensei, anlat.", masa=AJAN, karakter="sensei")
        yanit = "Kısa giriş. " + "Uzun ayrıntı cümlesi burada sürüyor ve seslendirilmedi. " * 4
        await self.panel(t="delta", metin=yanit)
        await self.ses(b"x" * 10, soz="Kısa giriş.")
        await self.panel(t="bitti", karakter="sensei")
        await self.kosul(lambda: any("kapsamıyor" in k for k in self.kayitlar), 4)
        await self.kosul(lambda: any(m and m.startswith("Kısa giriş. Uzun") for m in self.metinler()), 4)

    async def test_ses_gelmezse_yanit_yaziyla(self):
        await self.etkin()
        await self.sesler(-65.0, st.YerelVad.KALIBRASYON_KARE + 2)
        await self.ist.istek({"islem": "soz_dene", "metin": "Sensei, saat kaç?"})
        await self.panel(t="kullanici", metin="Sensei, saat kaç?", masa=AJAN, karakter="sensei")
        await self.panel(t="delta", metin="Saat on dört otuz.")
        await self.panel(t="bitti", karakter="sensei")
        await self.kosul(lambda: any("sesi gelmedi" in k for k in self.kayitlar), 3)
        await self.kosul(lambda: any(y.get("durum") == "konusuyor" and y.get("metin") == "Saat on dört otuz."
                                     for y in self.surucu.yuzler) or (self.ist.durum.durum == "konusuyor"), 3)

    async def test_masa_ses_kes_ve_dokunma_ileri(self):
        self.cikis = "plughw:CARD=Adaptor,DEV=0"
        await self.ses(b"x" * 300, soz="Uzun bir yanıt cümlesi.")
        await self.kosul(lambda: SahteCalici.hepsi and SahteCalici.hepsi[-1].calinan)
        await self.ses(b"x" * 300, soz="Sıradaki parça.")
        self.assertTrue(self.ist.mik_susturuldu(), "kendi sesimiz gerçekten çalarken mikrofon susturulur")
        self.assertFalse(self.ist.calmada(), "0.7.1: gerçek çalmada yerel kapı (sesle dur) yok")
        await self.panel(t="masa_ses_kes")
        await self.kosul(lambda: SahteCalici.hepsi[-1].kesildi)
        await self.kosul(lambda: not self.ist._calma_suruyor)
        self.assertEqual(len(SahteCalici.hepsi), 1, "sıradaki parça atıldı")
        self.assertEqual(self.ist.ses_ozet["kesilen"], 1)
        await self.kosul(lambda: not self.ist.mik_susturuldu(), 2)   # başka uçtan kesme: kuyruk sonra mikrofon açılır

    async def test_ses_dene_komutu(self):
        d = tempfile.mkdtemp(prefix="sensei-ses-")
        yol = os.path.join(d, "parca.mp3")
        with open(yol, "wb") as f:
            f.write(b"x" * 10)
        r = await self.ist.istek({"islem": "ses_dene", "dosya": yol, "metin": "Sınama parçası."})
        self.assertTrue(r["tamam"])
        self.assertIsNone(r["aygit"])
        await self.kosul(lambda: "Sınama parçası." in self.metinler())
        r = await self.ist.istek({"islem": "ses_dene", "dosya": os.path.join(d, "yok.mp3")})
        self.assertFalse(r["tamam"])

    async def test_soz_dene_yalniz_etkinken(self):
        r = await self.ist.istek({"islem": "soz_dene", "metin": "Sensei, merhaba"})
        self.assertFalse(r["tamam"])
        self.assertEqual(self.giden("kullanici"), [])


class CalarkenSusturma(Calma):
    """0.7.1: kendi sesimiz GERÇEKTEN çalarken mikrofon girişi hiçbir yere gitmez; son parça
    bitince kuyruk payı sonra açılır; parça aralarında açılıp kapanmaz; dokunma keser ve dinler; aygıt yokken susturulmaz."""

    async def test_calarken_kareler_hicbir_yere_gitmez_bitince_acilir(self):
        self.cikis = "plughw:CARD=Adaptor,DEV=0"
        await self.etkin()
        await self.sesler(-65.0, st.YerelVad.KALIBRASYON_KARE + 2)
        stt_once = len(SahteStt.hepsi)
        await self.ses(b"x" * 60, soz="Bugün hava güneşli ve sıcak olacak.")
        await self.kosul(lambda: self.ist.mik_susturuldu())
        self.assertEqual(self.ist.mik_gostergesi(), "konusuyor")
        await self.kosul(lambda: self.surucu.dinlemeler and self.surucu.dinlemeler[-1]["mik"] == "konusuyor")
        self.ist._alkis_durum = (True, self.ist.saat())      # alkış açık (gece kuralı sınamada atlanır)
        self.ist.alkis.sonraki = True                         # alkışa kare giderse alkış sayılırdı
        kare_once = self.ist.mik["kare"]
        await self.sesler(-30.0, 12)                # hoparlörden geri gelen kendi sesimiz
        self.assertGreater(self.ist.mik["kare"], kare_once, "yakalama sürer")
        self.assertEqual(len(SahteStt.hepsi), stt_once, "bulut açılmaz")
        self.assertFalse(self.ist.vad.konusuyor, "VAD'e gitmez")
        self.assertEqual(self.ist.sayac["alkis"], 0, "alkışa gitmez")
        self.assertEqual(self.giden("kullanici"), [])
        self.ist.alkis.sonraki = False
        await self.kosul(lambda: not self.ist.mik_susturuldu(), 3)
        self.assertGreaterEqual(self.ist.takip_bitis, self.ist.saat() + float(self.ist.ayar["takip_sn"]) - 0.6,
                                "takip penceresi çalmanın bitişinden sayılır")
        self.assertTrue(any("kendi sesim bitti: mikrofon yeniden dinliyor" in k for k in self.kayitlar))
        await self.sesler(-30.0, 8)
        await self.kosul(lambda: len(SahteStt.hepsi) > stt_once and SahteStt.hepsi[-1].acik)
        self.assertEqual(self.ist.sayac["mik_susturma"], 1)

    async def test_parca_araliginda_acilip_kapanmaz(self):
        self.cikis = "plughw:CARD=Adaptor,DEV=0"
        await self.etkin()
        await self.sesler(-65.0, st.YerelVad.KALIBRASYON_KARE + 2)
        await self.ist.istek({"islem": "soz_dene", "metin": "Sensei, anlat."})
        await self.panel(t="kullanici", metin="Sensei, anlat.", masa=AJAN, karakter="sensei")
        await self.ses(b"x" * 20, soz="Birinci cümle.")
        await self.kosul(lambda: self.ist.mik_susturuldu())
        await self.kosul(lambda: not self.ist._calma_suruyor)
        await asyncio.sleep(0.3)                    # parça arası (ARA_BEKLE_SN 0,5 + kuyruk 0,1 içinde)
        self.assertTrue(self.ist.mik_susturuldu(), "tur sürüyor: parça arasında mikrofon açılmaz")
        await self.ses(b"x" * 20, soz="İkinci cümle.")
        await self.kosul(lambda: len(SahteCalici.hepsi) == 2 and SahteCalici.hepsi[-1].calinan)
        await self.panel(t="bitti", karakter="sensei")
        await self.kosul(lambda: not self.ist.mik_susturuldu(), 3)
        self.assertEqual(self.ist.sayac["mik_susturma"], 1, "tek kapalı aralık")

    async def test_calarken_dokunma_keser_ve_hemen_dinler(self):
        self.cikis = "plughw:CARD=Adaptor,DEV=0"
        await self.etkin()
        await self.ses(b"x" * 300, soz="Uzun bir yanıt.")
        await self.kosul(lambda: self.ist.mik_susturuldu())
        self.ist.takip_bitis = 0.0
        r = await self.ist.istek({"islem": "sustur_dinle", "neden": "dokunma"})
        self.assertEqual(r["sonuc"], "susturuldu; dinliyorum")
        self.assertFalse(self.ist.mik_susturuldu(), "mikrofon HEMEN açılır (kuyruk beklenmez)")
        self.assertTrue(self.ist.acik_dinleme(), "takip penceresi başlar")
        await self.kosul(lambda: SahteCalici.hepsi[-1].kesildi)
        self.assertTrue(self.giden("kes"), "panele kes (başka uçlar ve tur)")
        self.assertEqual(self.ist.durum.durum, "hazir")
        await self.ses(b"x" * 300, soz="Bir daha.")
        await self.kosul(lambda: self.ist.mik_susturuldu())
        r = await self.ist.istek({"islem": "dokun", "neden": "dokunma"})
        self.assertEqual(r["sonuc"], "susturuldu; dinliyorum", "mikrofon düğmesi de keser (dinlemeyi bırakmaz)")
        self.assertEqual(self.giden("uc", islem="birak"), [])
        self.assertEqual(self.ist.sayac["dokunma_kes"], 2)

    async def test_etkin_degilken_dokunma_dinlemeyi_ister(self):
        self.cikis = "plughw:CARD=Adaptor,DEV=0"
        await self.ses(b"x" * 300, soz="SENSEI konuşuyor.")
        await self.kosul(lambda: self.ist.mik_susturuldu() or self.ist._calma_suruyor)
        r = await self.ist.istek({"islem": "sustur_dinle", "neden": "dokunma"})
        self.assertEqual(r["sonuc"], "susturuldu; dinleme istendi")
        self.assertTrue(self.giden("uc", islem="al", neden="dokunma"))

    async def test_aygit_yokken_mikrofon_susturulmaz(self):
        await self.etkin()
        await self.sesler(-65.0, st.YerelVad.KALIBRASYON_KARE + 2)
        await self.ses(b"x" * 100, soz="Uzunca bir cümle.")
        await self.kosul(lambda: self.ist._calma_suruyor)
        self.assertFalse(self.ist.mik_susturuldu())
        self.assertNotEqual(self.ist.mik_gostergesi(), "konusuyor")
        await self.sesler(-30.0, 8)
        await self.kosul(lambda: SahteStt.hepsi and SahteStt.hepsi[-1].acik)
        self.assertEqual(self.ist.sayac["mik_susturma"], 0)
        r = await self.ist.istek({"islem": "sustur_dinle", "neden": "dokunma"})
        self.assertEqual(r["sonuc"], "susturuldu; dinliyorum", "aygıt yokken de (altyazı) dokunuş susturur ve dinler")


class AygitsizCalarkenKapi(Calma):
    """Aygıt yokken (ses sessizce atlanır) yanıt altyazıdayken dinleme 0.7.0'daki gibi: bulut dökümü yalnız
    durdurma/hitapla keser."""

    async def test_aygitsiz_calarken_siradan_soz_atilir_dur_keser(self):
        await self.etkin()
        await self.sesler(-65.0, st.YerelVad.KALIBRASYON_KARE + 2)
        await self.ses(b"x" * 400, soz="Bugün hava güneşli ve sıcak olacak.")
        await self.kosul(lambda: self.ist._calma_suruyor)
        await self.sesler(-30.0, 8)
        await self.kosul(lambda: SahteStt.hepsi and SahteStt.hepsi[-1].acik)
        s = SahteStt.hepsi[-1]
        s.olay(("kesin", "bugün hava güneşli ve sıcak"))
        await self.sesler(-65.0, 30)
        await asyncio.sleep(0.2)
        self.assertEqual(self.giden("kullanici"), [], "sanal çalma sırasında sıradan söz tur olmaz")
        self.assertEqual(self.giden("kes"), [])
        await self.sesler(-30.0, 8)
        await self.kosul(lambda: len(SahteStt.hepsi) >= 1 and not SahteStt.hepsi[-1].bitti)
        SahteStt.hepsi[-1].olay(("kesin", "dur"))
        await self.kosul(lambda: self.giden("kes"))
        await self.kosul(lambda: not self.ist._calma_suruyor)
        self.assertEqual(self.giden("kullanici"), [])
        self.assertEqual(self.ist.sayac["mik_susturma"], 0)


class MikrofonSecimi(Calma):
    async def test_daha_uygun_mikrofon_takilinca_gecilir(self):
        """Açılışta yalnız jak adaptörü varken sonradan takılan USB mikrofona servis yeniden başlamadan geçilir."""
        self.yama(et, "MIK_YOKLA_SN", 0.0)
        await self.etkin()
        await self.kosul(lambda: self.ist.mik["durum"] == "acik")
        self.ist.mikrofon_bulucu = lambda: "plughw:CARD=Mic,DEV=0"
        await self.sesler(-65.0, 2)
        await self.kosul(lambda: self.ist.mik["aygit"] == "plughw:CARD=Mic,DEV=0" and self.ist.mik["durum"] == "acik")
        self.assertEqual(self.kazanclar[-1], ("plughw:CARD=Mic,DEV=0", 12))
        self.assertEqual(self.ist.mik["kopma"], 0)
        self.assertTrue(any("mikrofon değişti" in k for k in self.kayitlar))

    async def test_kopan_mikrofona_kazanc_yeniden_uygulanir(self):
        """USB kopup geri gelince ALSA kazancı sıfırlanır; aynı adlı aygıt açılırken yeniden uygulanmalı."""
        await self.etkin()
        await self.kosul(lambda: self.ist.mik["durum"] == "acik")
        n = len(self.kazanclar)
        SahteMikrofon.q.put_nowait(None)                       # akış bitti
        await self.kosul(lambda: len(self.kazanclar) > n, 5.0)
        self.assertEqual(self.ist.mik["kopma"], 1)

    async def test_duzey_hoparloru_hic_calmadan_bilir(self):
        """Ayarlar → SES: servis yeni başladıysa (henüz ses çalmadı) hoparlör "takılı değil" görünüyordu."""
        self.ist.hoparlor_bulucu = lambda: "plughw:CARD=Audio,DEV=0"
        self.assertEqual((await self.ist.istek({"islem": "duzey"}))["cikis"], "plughw:CARD=Audio,DEV=0")


class Duyarlilik(Calma):
    """0.7.1: mikrofon duyarlılığı kartın adıyla her açılışta uygulanır; değişince açık mikrofona hemen; düzey ve söz düzeyi."""

    async def test_acilista_ve_degisince_kazanc(self):
        await self.etkin()
        await self.kosul(lambda: self.ist.mik["durum"] == "acik")
        self.assertEqual(self.kazanclar[0], ("plughw:CARD=Device,DEV=0", 12), "açılışta orta = 12")
        self.assertTrue(any("mikrofon duyarlılığı: orta" in k for k in self.kayitlar))
        r = await self.ist.istek({"islem": "duyarlilik", "deger": "yuksek"})
        self.assertEqual(r["kazanc"], 16)
        await self.kosul(lambda: self.kazanclar[-1] == ("plughw:CARD=Device,DEV=0", 16))
        self.assertFalse((await self.ist.istek({"islem": "duyarlilik", "deger": "cok"}))["tamam"])
        await self.sesler(-65.0, st.YerelVad.KALIBRASYON_KARE + 2)
        await self.sesler(-20.0, 10)
        d = await self.ist.istek({"islem": "duzey"})
        self.assertGreaterEqual(d["tepe_db"], -21.0)
        self.assertEqual(d["duyarlilik"], "yuksek")
        self.assertLess((await self.ist.istek({"islem": "duzey"}))["tepe_db"], -21.0, "tepe okununca sıfırlanır")
        await self.sesler(-65.0, 40)
        await self.kosul(lambda: any(k.startswith("söz düzeyi: tepe -20.0 dBFS") for k in self.kayitlar))


class Pencere(Calma):
    """0.7.1: takip penceresi 40 sn, ayarlanabilir; kalan süre ekrana gider."""

    async def test_pencere_ayari_ve_ekrana_kalan_sure(self):
        self.assertEqual(self.ist.ayar["takip_sn"], 40, "varsayılan 40 sn")
        r = await self.ist.istek({"islem": "pencere", "deger": 60})
        self.assertEqual(r["pencere_sn"], 60)
        self.assertFalse((await self.ist.istek({"islem": "pencere", "deger": 2}))["tamam"])
        await self.etkin()
        await self.kosul(lambda: self.surucu.dinlemeler and self.surucu.dinlemeler[-1].get("pencere", 0) > 55)
        self.assertEqual(self.surucu.dinlemeler[-1]["pencere_sn"], 60)
        d = yz.ayristir_dinleme(json.dumps(self.surucu.dinlemeler[-1]))
        dd = yz.DinlemeDurumu()
        dd.uygula(d, 100.0)
        self.assertAlmostEqual(dd.gecerli(110.0)["pencere_kalan"], d["pencere"] - 10, places=1)
        self.assertEqual(dd.gecerli(100.0 + d["pencere"] + 1)["pencere_kalan"], 0.0)
        self.ist.takip_bitis = 0.0
        self.ist.dinleme_bildir()
        await self.kosul(lambda: self.surucu.dinlemeler[-1].get("pencere") == 0.0)


class MikrofonuKapat(Calma):
    """0.7.1: "mikrofonu kapat" sözü dinlemeyi de kapatır."""
    ayar = {"yerel_sozcuk": True, "calma_kuyruk_ms": 100}

    async def test_mikrofonu_kapat_dokunana_dek_kapali(self):
        await self.etkin()
        await self.kosul(lambda: self.ist.mik["durum"] == "acik")
        kapanis = __import__("test_ses_etkin").SahteMikrofon.kapanis
        await self.panel(t="masa_etkin_uc", acik=True, ben=False, uc=None, ad="", tur=None, neden="birakti:mik_kapat",
                         ses="cihaz")
        await self.kosul(lambda: not self.ist.ben)
        self.assertTrue(self.ist.mik_kapatildi)
        self.assertFalse(self.ist.mik_gerekli(), "yerel sözcük ve alkış da kapalı")
        await self.kosul(lambda: self.ist.mik["durum"] == "kapali", 3)
        self.assertGreater(__import__("test_ses_etkin").SahteMikrofon.kapanis, kapanis, "mikrofon aygıtı kapandı")
        await self.kosul(lambda: self.surucu.dinlemeler and self.surucu.dinlemeler[-1].get("not") == "mikrofon kapalı")
        self.assertEqual(yz.pasif_satir(self.surucu.dinlemeler[-1]), "mikrofon kapalı · açmak için dokunun")
        r = await self.ist.istek({"islem": "dokun", "neden": "dokunma"})
        self.assertTrue(r["tamam"])
        self.assertFalse(self.ist.mik_kapatildi)
        self.assertTrue(self.giden("uc", islem="al", neden="dokunma"))

    async def test_baska_uc_kapatinca_sensei_etkilenmez(self):
        await self.panel(t="masa_etkin_uc", acik=True, ben=False, uc="konsol:k_aaaaaaaaaa", ad="konsol", tur="konsol",
                         neden="soz", ses="cihaz")
        await self.panel(t="masa_etkin_uc", acik=True, ben=False, uc=None, ad="", tur=None, neden="birakti:mik_kapat",
                         ses="cihaz")
        await asyncio.sleep(0.05)
        self.assertFalse(self.ist.mik_kapatildi, "yalnız SENSEI etkin uçken onun mikrofonu kapanır")

    async def test_dinleme_yeniden_verilince_acilir(self):
        await self.etkin()
        await self.panel(t="masa_etkin_uc", acik=True, ben=False, uc=None, ad="", tur=None, neden="birakti:mik_kapat",
                         ses="cihaz")
        await self.kosul(lambda: self.ist.mik_kapatildi)
        await self.etkin(neden="istek")
        self.assertFalse(self.ist.mik_kapatildi)
        self.assertTrue(self.ist.mik_gerekli())


class CalarkenSozcuk(Calma):
    ayar = {"yerel_sozcuk": True, "calma_kuyruk_ms": 100}

    async def test_calarken_yerel_sozcuk_bastirilir(self):
        self.cikis = "plughw:CARD=Adaptor,DEV=0"
        await self.panel(t="masa_etkin_uc", acik=True, ben=False, uc=None, ad="", tur=None, neden="", ses="cihaz")
        await self.kosul(lambda: self.ist.mik["durum"] == "acik")
        await self.sesler(-65.0, st.YerelVad.KALIBRASYON_KARE + 12)
        await self.ses(b"x" * 300, soz="Sensei olarak söylüyorum, hava güzel.")
        await self.kosul(lambda: self.ist.mik_susturuldu())
        self.isci.yanitlar.append("Sensei olarak söylüyorum")
        await self.sesler(-30.0, 45)
        await self.sesler(-65.0, 30)
        self.assertEqual(self.isci.istekler, [], "kendi sesimiz çalarken whisper'a sorulmaz")
        self.assertEqual(self.giden("uc", islem="al"), [])
        await self.kosul(lambda: not self.ist.mik_susturuldu(), 6)
        await self.sesler(-65.0, 10)
        await self.parca("Sensei, dur bakalım")
        await self.kosul(lambda: self.giden("uc", islem="al", neden="sozcuk"))


if __name__ == "__main__":
    unittest.main()
