"""Yerel uyandırma sözcüğü (SENSEI 0.7.0, ses istemcisi 0.4.0): hitap eşleme, parça → denetim → uyanış mantığı, kalıcı
whisper işçisinin istemcisi (sahte işçi süreciyle) ve EtkinUcIstemcisi'nin yerel sözcük davranışı (sahte panel, sahte
tanıma, sahte mikrofon, sahte işçi; ağ ve ses aygıtı yok, Windows'ta da koşar). Gerçek işçi ve Silero sınaması yalnız
modeller kurulu cihazda (SENSEI) koşar.
"""

import asyncio
import os
import sys
import tempfile
import textwrap
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from sensei import yuz as yz  # noqa: E402
from sensei.ses import etkin as et  # noqa: E402
from sensei.ses import kapi as kp  # noqa: E402
from sensei.ses import sozcuk as sz  # noqa: E402
from sensei.ses import stt as st  # noqa: E402
from test_ses_etkin import (AJAN, SahteAlkis, SahteBaglanti, SahteMasa, SahteMikrofon, SahteStt,  # noqa: E402
                            SahteSurucu, kare)


# ------------------------------------------------------------------ hitap eşleme

class Hitap(unittest.TestCase):
    def setUp(self):
        self.liste = kp.YerelKapi().hitaplar

    def test_sensei_bicimleri(self):
        for m in ("Sensei, saat kaç?", "sensei", "Sensey hava nasıl", "Senseyi", "Sensi.", "Sensay!", "Zensei",
                  "Sen sei, bak", "Hey Sensei!", "SENSEİ", "Sansei saat kaç"):
            self.assertEqual(sz.hitap_bul(m, self.liste), "sensei", m)

    def test_maestro_bicimleri(self):
        for m in ("Maestro, televizyonu aç", "Mayestro", "Maistro.", "Mastro bak", "Hey Maestro", "Mestro"):
            self.assertEqual(sz.hitap_bul(m, self.liste), "maestro", m)
        self.assertIsNone(sz.hitap_bul("Maestro, televizyonu aç", self.liste, maestro=False), "Maestro kapalı")
        self.assertEqual(sz.hitap_bul("Sensei", self.liste, maestro=False), "sensei")

    def test_benzer_sozcukler_uyandirmaz(self):
        """Gündelik Türkçede geçen yakın sözcükler (şans, sensin, metro…) ve baştan başka söz."""
        for m in ("Şansı yok", "şansa bak", "Sensin o", "sensiz olmaz", "Metro kapalı", "Mete geldi", "Meta",
                  "Master", "bugün hava güzel", "Sen şey yaptın mı", "Bugün Sensei'ye sordum", "", "Altyazı M.K.",
                  "Abone olmayı unutmayın"):
            self.assertIsNone(sz.hitap_bul(m, self.liste), m)

    def test_bulut_teyidi_gevsek(self):
        """Bulut dökümünde: baştaki tek dolgu atlanır, "sen şey" de sayılır (yerel whisper zaten duymuştu)."""
        self.assertEqual(sz.hitap_bul("Ee, Sensei saat kaç", self.liste, gevsek=True), "sensei")
        self.assertEqual(sz.hitap_bul("Sen şey, saat kaç", self.liste, gevsek=True), "sensei")
        self.assertIsNone(sz.hitap_bul("Ee, Sensei saat kaç", self.liste))
        self.assertIsNone(sz.hitap_bul("bugün de Sensei yok", self.liste, gevsek=True), "üçüncü sözcük sayılmaz")

    def test_panel_listesi(self):
        k = kp.YerelKapi()
        k.listeler(["dur"], ["sensei", "kanka sensei"])
        self.assertEqual(sz.hitap_bul("Kanka Sensei, bak", k.hitaplar), "sensei")


# ------------------------------------------------------------------ parça → denetim → uyanış (saf mantık)

class SahteVad:
    """Sırayla verilen konuşma durumlarıyla (True/False) süren VAD; BITIS_KARE 0."""
    BITIS_KARE = 0

    def __init__(self):
        self.konusuyor = False
        self.sonraki = False

    def sifirla(self):
        self.konusuyor = False

    def kare(self, pcm, db=None):
        once, self.konusuyor = self.konusuyor, self.sonraki
        if self.konusuyor and not once:
            return "basladi"
        if once and not self.konusuyor:
            return "bitti"
        return None


class Dinleyici(unittest.TestCase):
    def setUp(self):
        self.v = SahteVad()
        self.d = sz.SozcukDinleyici(self.v, on_tampon_sn=0.096, denetim_sn=0.32, en_kisa_sn=0.096, en_uzun_sn=0.64,
                                    tampon_en_cok_sn=1.6)
        self.no = 0

    def ver(self, konusma, n):
        """n kare; her kare benzersiz (sırası okunabilsin). Dönen olaylar."""
        self.v.sonraki = konusma
        olaylar = []
        for _ in range(n):
            self.no += 1
            r = self.d.kare(self.no.to_bytes(4, "big"))
            if r is not None:
                olaylar.append(r)
        return olaylar

    @staticmethod
    def sira(pcm):
        return [int.from_bytes(pcm[i:i + 4], "big") for i in range(0, len(pcm), 4)]

    def test_on_tampon_dahil_ilk_pencere_sorulur(self):
        self.assertEqual(self.ver(False, 5), [])
        o = self.ver(True, 10)
        self.assertEqual(len(o), 1)
        self.assertEqual(o[0][0], "denetle")
        self.assertEqual(self.sira(o[0][2]), list(range(3, 6)) + list(range(6, 16)),
                         "3 kare ön tampon + 10 kare konuşma (denetim_sn)")
        self.assertEqual(self.ver(True, 5), [], "denetim sürerken yeni soru yok")

    def test_kisa_konusma_sorulmaz(self):
        self.ver(False, 4)
        self.assertEqual(self.ver(True, 2), [])
        self.assertEqual(self.ver(False, 3), [], "3 kareden kısa: sorulmaz")

    def test_uyanis_tum_sesi_verir_sonra_akis(self):
        self.ver(False, 4)
        no = self.ver(True, 10)[0][1]
        self.ver(True, 4)                           # denetim sürerken gelen kareler de birikir
        r = self.d.sonuc(no, True)
        self.assertEqual(r[0], "uyandi")
        self.assertTrue(r[2], "konuşma sürüyor")
        self.assertEqual([self.sira(k)[0] for k in r[1]], list(range(2, 19)), "ön tampon + parça + denetim süresi")
        self.d.devral(True)
        self.assertEqual([x[0] for x in self.ver(True, 3)], ["kare"] * 3)
        self.assertEqual([x[0] for x in self.ver(False, 2)], ["bitti"], "konuşma bitince bir kez bitti")
        self.assertEqual(self.d.durum, "bos")

    def test_red_sonra_ayni_parca_sorulmaz_yeni_parca_sorulur(self):
        self.ver(False, 4)
        no = self.ver(True, 10)[0][1]
        self.assertIsNone(self.d.sonuc(no, False))
        self.assertEqual(self.d.durum, "red")
        self.assertEqual(self.ver(True, 5), [], "aynı parçanın kalanı sorulmaz")
        self.ver(False, 3)
        o = self.ver(True, 10)
        self.assertEqual([x[0] for x in o], ["denetle"], "yeni parça bir kez sorulur")

    def test_bitmeyen_konusma_kesilir(self):
        self.ver(False, 4)
        no = self.ver(True, 10)[0][1]
        self.d.sonuc(no, False)
        o = self.ver(True, 30)
        self.assertEqual([x[0] for x in o], ["denetle"], "en_uzun_sn sonra yeni parça açılır")

    def test_denetim_sirasinda_baslayan_yeni_parca(self):
        self.ver(False, 4)
        o = self.ver(True, 4) + self.ver(False, 1)    # kısa parça bitti → sorulur
        self.assertEqual(o[0][0], "denetle")
        self.ver(False, 2)
        self.ver(True, 12)                           # sonuç gelmeden yeni parça
        r = self.d.sonuc(o[0][1], False)
        self.assertEqual(r[0], "denetle", "yeni parça hemen sorulur")
        self.assertEqual(self.sira(r[2])[0], self.no - 12 - 3 + 1, "yeni parçanın ön tamponuyla")

    def test_eski_sonuc_yok_sayilir(self):
        self.ver(False, 4)
        no = self.ver(True, 10)[0][1]
        self.d.sifirla()
        self.assertIsNone(self.d.sonuc(no, True))


# ------------------------------------------------------------------ işçi istemcisi (gerçek alt süreç, sahte işçi)

SAHTE_ISCI = textwrap.dedent('''\
    import json, sys, time
    mod = open(sys.argv[1]).read().strip()
    o = sys.stdout.buffer
    if mod == "acilmaz":
        o.write(b'{"hazir": false, "hata": "model bozuk"}\\n'); o.flush(); sys.exit(3)
    o.write(b'{"hazir": true, "yukleme_sn": 0.0, "isinma_sn": 0.0, "surum": "sahte", "is_parcacigi": 1}\\n'); o.flush()
    i = sys.stdin.buffer
    while True:
        s = i.readline()
        if not s:
            break
        r = json.loads(s)
        pcm = i.read(r["bayt"])
        if mod == "yavas":
            time.sleep(30)
        if mod == "cokus":
            sys.exit(1)
        o.write((json.dumps({"no": r["no"], "metin": "Sensei %d bayt" % len(pcm), "sure": 0.01}) + "\\n").encode())
        o.flush()
''')


class Isci(unittest.IsolatedAsyncioTestCase):
    def isci(self, mod):
        d = tempfile.mkdtemp(prefix="sensei-isci-")
        betik = os.path.join(d, "isci.py")
        model = os.path.join(d, "model.bin")
        with open(betik, "w", encoding="utf-8") as f:
            f.write(SAHTE_ISCI)
        with open(model, "w", encoding="utf-8") as f:
            f.write(mod)
        i = sz.WhisperIsci(sys.executable, model, betik=betik, is_parcacigi=1, oncelik=False)
        self.addAsyncCleanup(i.kapat)
        return i

    async def test_dokum_ve_kapanis(self):
        i = self.isci("tamam")
        self.assertEqual(i.eksik(), "")
        self.assertTrue(await i.baslat())
        self.assertEqual(i.durum, "hazir")
        metin, sure = await i.dok(b"\0" * 3200)
        self.assertEqual((metin, sure), ("Sensei 3200 bayt", 0.01))
        self.assertEqual((await i.dok(b"\1\0" * 800))[0], "Sensei 1600 bayt", "kalıcı süreç: ikinci istek")
        await i.kapat()
        self.assertEqual(i.durum, "kapali")

    async def test_acilmayan_isci(self):
        i = self.isci("acilmaz")
        self.assertFalse(await i.baslat())
        self.assertEqual(i.durum, "hata")
        self.assertIn("model bozuk", i.neden)

    async def test_zaman_asimi_sureci_oldurur(self):
        i = self.isci("yavas")
        i.DOKUM_ZAMAN_ASIMI_SN = 0.5
        self.assertTrue(await i.baslat())
        with self.assertRaises(sz.IsciHatasi):
            await i.dok(b"\0" * 3200)
        self.assertEqual(i.durum, "hata")
        self.assertIsNotNone(i.surec.returncode, "süreç öldürüldü (gözetmen yeniden başlatır)")

    async def test_coken_isci(self):
        i = self.isci("cokus")
        self.assertTrue(await i.baslat())
        with self.assertRaises(sz.IsciHatasi):
            await i.dok(b"\0" * 3200)
        self.assertEqual(i.durum, "hata")

    async def test_eksik_kurulum(self):
        i = sz.WhisperIsci("/yok/python", "/yok/model.bin")
        self.assertIn("sanal ortam", i.eksik())
        self.assertFalse(await i.baslat())
        i = sz.WhisperIsci(sys.executable, "/yok/model.bin")
        self.assertIn("whisper modeli yok", i.eksik())


@unittest.skipUnless(os.path.isfile(sz.varsayilan_yollar()["whisper_model"])
                     and os.access(sz.varsayilan_yollar()["python"], os.X_OK), "yalnız modeller kurulu cihazda (SENSEI)")
class GercekIsci(unittest.IsolatedAsyncioTestCase):
    async def test_gercek_isci_acilir_ve_doker(self):
        i = sz.WhisperIsci(is_parcacigi=2)
        self.addAsyncCleanup(i.kapat)
        self.assertTrue(await i.baslat(), i.neden)
        self.assertEqual(i.bilgi["surum"], "1.5.1")
        metin, sure = await i.dok(b"\0" * 32000)
        self.assertIsInstance(metin, str)
        self.assertGreater(sure, 0)
        self.assertIsNone(sz.hitap_bul(metin), "sessizlik uyandırmaz")


@unittest.skipUnless(os.path.isfile(sz.varsayilan_yollar()["silero_model"]), "yalnız Silero modeli kurulu cihazda")
class GercekSilero(unittest.TestCase):
    def test_sessizlik_konusma_degil(self):
        k = sz.SileroKapi(sz.varsayilan_yollar()["silero_model"])
        olaylar = [k.kare(b"\0" * 1024) for _ in range(40)]
        self.assertEqual([o for o in olaylar if o], [])
        self.assertLess(k.son, 0.5)


# ------------------------------------------------------------------ istemci: yerel sözcük davranışı

class SahteIsci:
    def __init__(self, eksik=""):
        self.durum, self.neden, self._eksik = "kapali", "", eksik
        self.bilgi = {"surum": "sahte", "is_parcacigi": 1, "acilis_sn": 0.0}
        self.yanitlar, self.istekler = [], []
        self.hata_ver = False
        self._bitti = None

    def eksik(self):
        return self._eksik

    async def baslat(self):
        self.durum = "hazir"
        self._bitti = asyncio.Event()
        return True

    async def bekle(self):
        await self._bitti.wait()
        return 0

    async def dok(self, pcm):
        self.istekler.append(len(pcm))
        if self.hata_ver:
            raise sz.IsciHatasi("sahte çöküş")
        return (self.yanitlar.pop(0) if self.yanitlar else ""), 0.01

    async def kapat(self):
        self.durum = "kapali"
        if self._bitti is not None:
            self._bitti.set()

    def ozet(self):
        return {"durum": self.durum}


class YerelSozcuk(unittest.IsolatedAsyncioTestCase):
    """Sahte işçi + enerji kapısı (Silero'suz): -30 dBFS kare konuşma, -65 dBFS sessizlik."""

    ayar = {}
    isci_eksik = ""
    cikis = None                 # ses çıkış aygıtı (None: yok)

    async def asyncSetUp(self):
        SahteBaglanti.hepsi, SahteStt.hepsi = [], []
        SahteMikrofon.q, SahteMikrofon.acilis, SahteMikrofon.kapanis = asyncio.Queue(), 0, 0
        self.jetonlar = 0
        self.kazanclar = []
        self.yama(et, "_duyarlilik_oku", lambda: "orta")
        self.yama(et, "_kazanc_uygula", self._sahte_kazanc)
        self.yama(et, "_pencere_oku", lambda: None)
        for ad, deger in (("KESINLE_SN", 0.05), ("bekleme_sn", lambda b: 0.05), ("ZARF_GONDER_SN", 0.05),
                          ("KESIN_BEKLE_SN", 0.1), ("AKIS_KUYRUK_SN", 0.1)):
            self.yama(et, ad, deger)
        self.surucu = SahteSurucu()
        self.kayitlar = []
        self.isci = SahteIsci(self.isci_eksik)
        d = tempfile.mkdtemp(prefix="sensei-sozcuk-")
        ayar = dict({"stt_bosta_sn": 3, "yerel_sozcuk": True}, **self.ayar)
        self.ist = et.EtkinUcIstemcisi(
            ayar, self.surucu, kayit=self.kayitlar.append, masa_fabrikasi=SahteMasa,
            baglanti_fabrikasi=SahteBaglanti, jeton_al=self.jeton_al, stt_fabrikasi=SahteStt,
            yakalayici_fabrikasi=SahteMikrofon, mikrofon_bulucu=lambda: "plughw:CARD=Device,DEV=0",
            hoparlor_bulucu=lambda: self.cikis, sessiz_mi=lambda: False, gece_mi=lambda: True,
            alkis_fabrikasi=SahteAlkis, soket_yolu=os.path.join(d, "ses.sock"),
            isci_fabrikasi=lambda: self.isci, sozcuk_kapi_fabrikasi=lambda: (sz.EnerjiKapi(), ""),
            **self.istemci_ek())
        self.gorev = asyncio.ensure_future(self.ist.calistir())
        await self.kosul(lambda: SahteBaglanti.hepsi and self.ist.panel_bagli)
        self.b = SahteBaglanti.hepsi[-1]
        if not self.isci_eksik and self.ist.yerel_ayar:
            await self.kosul(lambda: self.ist.yerel["durum"] == "hazir")

    def istemci_ek(self):
        """Alt sınıflar istemciye ek parametre verir (ör. sahte ses çözücü ve çalıcı)."""
        return {}

    async def asyncTearDown(self):
        self.ist.dur()
        try:
            await asyncio.wait_for(self.gorev, 5)
        except (asyncio.TimeoutError, asyncio.CancelledError):
            pass

    async def _sahte_kazanc(self, aygit, kazanc):
        self.kazanclar.append((aygit, kazanc))
        return True, "+17.85dB"

    def yama(self, nesne, ad, deger):
        eski = getattr(nesne, ad)
        setattr(nesne, ad, deger)
        self.addCleanup(setattr, nesne, ad, eski)

    async def jeton_al(self, tunel, bilet):
        self.jetonlar += 1
        return "jeton-%d" % self.jetonlar

    async def kosul(self, f, sure=3.0):
        son = asyncio.get_running_loop().time() + sure
        while not f():
            if asyncio.get_running_loop().time() > son:
                self.fail("koşul gerçekleşmedi; kayıt: %s" % self.kayitlar[-8:])
            await asyncio.sleep(0.01)

    def giden(self, t, **esit):
        return [m for m in self.b.giden if m.get("t") == t and all(m.get(k) == v for k, v in esit.items())]

    def ekran_metinleri(self):
        return " ".join(str(y.get("metin") or "") for y in self.surucu.yuzler)

    async def panel(self, **o):
        self.b.q.put_nowait(o)
        await asyncio.sleep(0.02)

    async def sesler(self, db, n):
        for _ in range(n):
            SahteMikrofon.q.put_nowait(kare(db))
        await self.kosul(lambda: SahteMikrofon.q.empty())
        await asyncio.sleep(0.02)

    async def bos_uc(self):
        await self.panel(t="masa_etkin_uc", acik=True, ben=False, uc=None, ad="", tur=None, neden="", ses="cihaz")
        await self.kosul(lambda: self.ist.mik["durum"] == "acik")
        await self.sesler(-65.0, st.YerelVad.KALIBRASYON_KARE + 12)

    async def etkin_pencere_disi(self):
        await self.panel(t="masa_etkin_uc", acik=True, ben=True, uc="ajan:" + AJAN, ad="SENSEI", tur="sensei",
                         neden="yeniden", ses="cihaz")
        await self.kosul(lambda: self.ist.ben and self.ist.mik["durum"] == "acik")
        self.assertFalse(self.ist.acik_dinleme())
        await self.sesler(-65.0, st.YerelVad.KALIBRASYON_KARE + 12)

    async def parca(self, dokum, konusma=45, sessiz=30):
        """Bir konuşma parçası: işçi `dokum` yanıtını verir."""
        n = len(self.isci.istekler)
        self.isci.yanitlar.append(dokum)
        await self.sesler(-30.0, konusma)
        await self.kosul(lambda: len(self.isci.istekler) > n)
        await asyncio.sleep(0.05)
        await self.sesler(-65.0, sessiz)


class YerelSozcukDavranisi(YerelSozcuk):
    async def test_etkin_degilken_hitap_al_pencere_ve_ayni_parca_bulutta(self):
        await self.bos_uc()
        self.assertEqual(self.ist.mik_gostergesi(), "sozcuk", "yerel sözcük: gösterge soluk camgöbeği")
        await self.kosul(lambda: self.surucu.dinlemeler and self.surucu.dinlemeler[-1]["mik"] == "sozcuk")
        self.assertIn("«Sensei» deyin", yz.pasif_satir(self.surucu.dinlemeler[-1]))
        await self.parca("Sensei, saat kaç?")
        self.assertEqual(self.isci.istekler[0], (9 + 41) * 1024, "ön tampon + ilk 1,3 sn (1,6 sn) sorulur")
        await self.kosul(lambda: self.giden("uc", islem="al", neden="sozcuk"))
        self.assertTrue(self.giden("uc", islem="al")[0]["guclu"])
        self.assertEqual(SahteStt.hepsi, [], "etkin uç gelene dek bulut yok")
        self.assertEqual(self.jetonlar, 0)
        await self.panel(t="masa_etkin_uc", acik=True, ben=True, uc="ajan:" + AJAN, ad="SENSEI", tur="sensei",
                         neden="sozcuk", ses="cihaz")
        await self.kosul(lambda: SahteStt.hepsi and SahteStt.hepsi[-1].acik)
        s = SahteStt.hepsi[-1]
        self.assertGreaterEqual(len(s.giden), 9 + 45, "ön tampon dahil aynı parça buluta (ilk söz kaybolmaz)")
        self.assertTrue(self.ist.acik_dinleme(), "takip penceresi açıldı")
        s.olay(("kesin", "Sensei, saat kaç?"))
        await self.kosul(lambda: self.giden("kullanici"))
        k = self.giden("kullanici")[0]
        self.assertEqual(k["metin"], "Sensei, saat kaç?", "hitap metinde kalır, tek tur")
        self.assertEqual(self.ist.sayac["sozcuk_teyit"], 1)

    async def test_baska_uc_dinlerken_maestro_almaz_sensei_alir(self):
        """Konsol dinlerken "Maestro, …" konsola söylenmiştir: SENSEI dinlemeyi almaz; "Sensei, …" alır."""
        await self.panel(t="masa_etkin_uc", acik=True, ben=False, uc="konsol:k_aaaaaaaaaa", ad="konsol", tur="konsol",
                         neden="soz", ses="cihaz")
        await self.kosul(lambda: self.ist.mik["durum"] == "acik")
        await self.sesler(-65.0, st.YerelVad.KALIBRASYON_KARE + 12)
        await self.parca("Maestro, hava nasıl")
        await asyncio.sleep(0.1)
        self.assertEqual(self.giden("uc", islem="al"), [])
        await self.parca("Sensei, hava nasıl")
        await self.kosul(lambda: self.giden("uc", islem="al", neden="sozcuk"))

    async def test_hitap_devri_gelirse_ayni_soz_ikinci_kez_gitmez(self):
        """Söz başka uçta da duyulup panel hitapla dinlemeyi SENSEI'ye verdiyse bekleyen ses buluta gitmez."""
        await self.panel(t="masa_etkin_uc", acik=True, ben=False, uc="konsol:k_aaaaaaaaaa", ad="konsol", tur="konsol",
                         neden="soz", ses="cihaz")
        await self.kosul(lambda: self.ist.mik["durum"] == "acik")
        await self.sesler(-65.0, st.YerelVad.KALIBRASYON_KARE + 12)
        await self.parca("Sensei, saat kaç")
        await self.kosul(lambda: self.giden("uc", islem="al", neden="sozcuk"))
        await self.panel(t="masa_etkin_uc", acik=True, ben=True, uc="ajan:" + AJAN, ad="SENSEI", tur="sensei",
                         neden="hitap_devir", ses="cihaz")
        await self.kosul(lambda: self.ist.ben)
        await asyncio.sleep(0.05)
        self.assertEqual(SahteStt.hepsi, [], "aynı söz yeniden buluta gitmedi")
        self.assertEqual(self.ist.sayac["sozcuk_vazgec"], 1)
        self.assertTrue(self.ist.acik_dinleme(), "hitap devri pencereyi açar")

    async def test_hitapsiz_parca_hicbir_sey_gondermez_ekrana_yazilmaz(self):
        await self.bos_uc()
        await self.parca("Bugün hava çok güzel")
        await asyncio.sleep(0.1)
        self.assertEqual(self.giden("uc", islem="al"), [])
        self.assertEqual(SahteStt.hepsi, [], "bulut açılmadı")
        self.assertEqual(self.jetonlar, 0)
        self.assertNotIn("hava", self.ekran_metinleri())
        self.assertFalse(any("hava" in k for k in self.kayitlar), "günlükte metin yok")
        self.assertEqual(self.ist.sayac["sozcuk_denetim"], 1)

    async def test_etkin_pencere_disinda_bulut_acilmaz_hitapla_acilir(self):
        await self.etkin_pencere_disi()
        self.assertEqual(self.ist.mik_gostergesi(), "sozcuk")
        await self.parca("Ne diyordun sen")
        self.assertEqual(SahteStt.hepsi, [], "pencere dışında konuşma buluta gitmez")
        await self.parca("Maestro, televizyonu kapat")
        await self.kosul(lambda: SahteStt.hepsi and SahteStt.hepsi[-1].acik)
        self.assertEqual(self.giden("uc", islem="al"), [], "zaten etkin: al yok")
        self.assertTrue(self.ist.acik_dinleme())
        SahteStt.hepsi[-1].olay(("kesin", "Maestro, televizyonu kapat."))
        await self.kosul(lambda: self.giden("kullanici"))
        self.assertEqual(self.giden("kullanici")[0]["metin"], "Maestro, televizyonu kapat.")

    async def test_pencere_kapaninca_bulut_kapanir(self):
        self.ist.ayar["takip_sn"] = 0.4
        await self.panel(t="masa_etkin_uc", acik=True, ben=True, uc="ajan:" + AJAN, ad="SENSEI", tur="sensei",
                         neden="dokunma", ses="cihaz")
        await self.kosul(lambda: self.ist.ben and self.ist.mik["durum"] == "acik")
        await self.sesler(-65.0, st.YerelVad.KALIBRASYON_KARE + 2)
        await self.sesler(-30.0, 8)
        await self.kosul(lambda: SahteStt.hepsi and SahteStt.hepsi[-1].acik)
        self.assertEqual(self.ist.mik_gostergesi(), "bulut")
        self.assertEqual(self.isci.istekler, [], "pencere içinde yerel denetim yok")
        await self.sesler(-65.0, 30)
        await asyncio.sleep(0.5)
        await self.sesler(-65.0, 5)
        await self.kosul(lambda: SahteStt.hepsi[-1].bitti)
        self.assertFalse(self.ist.acik_dinleme())
        self.assertEqual(self.ist.mik_gostergesi(), "sozcuk", "yerel dinlemeye dönüldü")
        self.assertTrue(any("takip penceresi bitti" in k for k in self.kayitlar))
        await self.sesler(-65.0, st.YerelVad.KALIBRASYON_KARE + 2)   # enerji kapısı ilk kez ses görüyor: taban
        await self.parca("Bugün ne yapsak")
        self.assertEqual(len(SahteStt.hepsi), 1, "pencere dışında yeni bulut bağlantısı yok")

    async def test_maestro_baska_ucta_konusurken_yerel_dur(self):
        await self.etkin_pencere_disi()
        await self.panel(t="masa_kapi", kapali=True, kalan_ms=8000, soru=False, uc="televizyon", kuyruk_ms=1500)
        await self.parca("Bugün hava güzel")
        self.assertEqual(self.giden("kes"), [])
        await self.parca("Dur.")
        await self.kosul(lambda: self.giden("kes"))
        self.assertEqual(self.giden("kes")[0]["neden"], "dur_sozu")
        self.assertEqual(SahteStt.hepsi, [], "yalnız durdurma: bulut açılmadı")
        self.assertEqual(self.giden("kullanici"), [])

    async def test_bulut_dogrulamazsa_soz_gitmez_dinleme_birakilir(self):
        await self.bos_uc()
        await self.parca("Sensei")
        await self.kosul(lambda: self.giden("uc", islem="al", neden="sozcuk"))
        await self.panel(t="masa_etkin_uc", acik=True, ben=True, uc="ajan:" + AJAN, ad="SENSEI", tur="sensei",
                         neden="sozcuk", ses="cihaz")
        await self.kosul(lambda: SahteStt.hepsi and SahteStt.hepsi[-1].acik)
        SahteStt.hepsi[-1].olay(("kismi", "bugün ne"))
        SahteStt.hepsi[-1].olay(("kesin", "bugün ne yesek"))
        await self.kosul(lambda: self.giden("uc", islem="birak", neden="sozcuk_red"))
        await asyncio.sleep(0.1)
        self.assertEqual(self.giden("kullanici"), [], "yanlış uyanış tur olmadı")
        self.assertFalse(self.ist.acik_dinleme())
        self.assertNotIn("yesek", self.ekran_metinleri())
        self.assertEqual(self.ist.sayac["sozcuk_teyitsiz"], 1)

    async def test_panel_yanit_vermezse_ses_atilir(self):
        self.yama(et, "DEVIR_BEKLE_SN", 0.2)
        await self.bos_uc()
        await self.parca("Sensei bak")
        await self.kosul(lambda: self.ist.sayac["sozcuk_vazgec"] == 1)
        await self.panel(t="masa_etkin_uc", acik=True, ben=True, uc="ajan:" + AJAN, ad="SENSEI", tur="sensei",
                         neden="sozcuk", ses="cihaz")
        await asyncio.sleep(0.1)
        self.assertEqual(SahteStt.hepsi, [], "atılan ses geç gelen izinle buluta gitmez")

    async def test_isci_cokerse_istemci_surer(self):
        await self.bos_uc()
        self.isci.hata_ver = True
        await self.parca("Sensei")
        await self.kosul(lambda: self.ist.sayac["sozcuk_hata"] == 1)
        self.assertTrue(self.ist.panel_bagli)
        self.assertEqual(self.giden("uc", islem="al"), [])
        self.isci.hata_ver = False
        await self.parca("Sensei, merhaba")
        await self.kosul(lambda: self.giden("uc", islem="al", neden="sozcuk"))

    async def test_alkis_ve_dokunma_surer(self):
        await self.bos_uc()
        r = await self.ist.istek({"islem": "dokun", "neden": "dokunma"})
        self.assertTrue(r["tamam"])
        self.assertTrue(self.giden("uc", islem="al", neden="dokunma"))

    async def test_durum_ozeti_metin_icermez(self):
        await self.bos_uc()
        await self.parca("Gizli bir cümle")
        o = self.ist.ozet()["sozcuk"]
        self.assertEqual(o["durum"], "hazir")
        self.assertTrue(o["dinliyor"])
        self.assertEqual(o["olcum"]["tur_ms"]["n"], 1)
        self.assertNotIn("Gizli", repr(self.ist.ozet()))


class YerelSozcukIsciYok(YerelSozcuk):
    isci_eksik = "whisper modeli yok (/yok/ggml-tiny.bin)"

    async def test_isci_yoksa_sozcuk_kapali_bulut_da_yok(self):
        await self.kosul(lambda: self.ist.yerel["durum"] == "yok")
        self.assertIn(("bilgi", "Yerel uyandırma sözcüğü kapalı: whisper modeli yok (/yok/ggml-tiny.bin)"),
                      self.surucu.olaylar, "ekranda dürüst durum")
        await self.panel(t="masa_etkin_uc", acik=True, ben=True, uc="ajan:" + AJAN, ad="SENSEI", tur="sensei",
                         neden="yeniden", ses="cihaz")
        await self.kosul(lambda: self.ist.ben and self.ist.mik["durum"] == "acik")
        self.assertEqual(self.ist.hazir_metni(), "Dinlemem için mikrofona dokunun", "«Sensei» sözü verilmez")
        self.assertEqual(self.ist.mik_gostergesi(), "yerel")
        await self.sesler(-65.0, 20)
        await self.sesler(-30.0, 20)
        await self.sesler(-65.0, 30)
        self.assertEqual(SahteStt.hepsi, [], "pencere dışında bulut yok (sözcük olmasa da)")
        r = await self.ist.istek({"islem": "dokun"})
        self.assertIn("takip", r["sonuc"], "dokunma pencereyi açar")
        await self.sesler(-30.0, 8)
        await self.kosul(lambda: SahteStt.hepsi and SahteStt.hepsi[-1].acik)


class YerelSozcukGece(YerelSozcuk):
    ayar = {"yerel_sozcuk_sessizde": False}

    async def test_gece_kurali_kapaliysa_sozcuk_dinlenmez(self):
        """yerel_sozcuk_sessizde false: gece sessiz saatinde (sınamada hep gece) sözcük yok, alkış da yok: mikrofon kapalı."""
        await self.panel(t="masa_etkin_uc", acik=True, ben=False, uc=None, ad="", tur=None, neden="", ses="cihaz")
        await asyncio.sleep(0.1)
        self.assertFalse(self.ist.sozcuk_acik())
        self.ist._mik_olay.set()
        await self.kosul(lambda: self.ist.mik["durum"] == "kapali")


if __name__ == "__main__":
    unittest.main()
