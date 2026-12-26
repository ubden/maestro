"""Etkin uç istemcisi (ses istemcisi 0.3.0, SENSEI 0.6.0): yerel kapı ve biriktirme kuralları, yerel VAD, ElevenLabs
iletileri, yanıt sayfalama ve EtkinUcIstemcisi'nin uçtan uca davranışı (sahte panel bağlantısı, sahte tanıma, sahte
mikrofon; ağ ve ses aygıtı yok, Windows'ta da koşar). Yerel denetim soketi sınaması yalnız Linux'ta.

Sözleşme: Maestro panel.py "etkin uç" (uc merhaba/durum/al/birak, masa_etkin_uc, masa_kapi, masa_kapi_red), konsol.js ve
televizyonun yerli dinleyicisi (YerelVad.kt, YerelKapi.kt, Metin.kt) ile aynı sayılar.
"""

import asyncio
import json
import re
import math
import os
import socket
import struct
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sensei import yuz as yz  # noqa: E402
from sensei.ses import etkin as et  # noqa: E402
from sensei.ses import kapi as kp  # noqa: E402
from sensei.ses import stt as st  # noqa: E402
from sensei.ses.baglanti import GIDEBILIR, MasaBaglantisi  # noqa: E402

AJAN = "aj_0123456789ab"


def kare(db, n=512):
    """dBFS düzeyinde 1 kHz sinüs karesi (s16le)."""
    if db <= -100:
        return b"\0" * (2 * n)
    a = math.sqrt(2) * 10 ** (db / 20) * 32767
    return struct.pack("<%dh" % n, *(int(a * math.sin(2 * math.pi * 1000 * i / 16000)) for i in range(n)))


# ------------------------------------------------------------------ saf kurallar

class Kapi(unittest.TestCase):
    def setUp(self):
        self.k = kp.YerelKapi()

    def test_duzle(self):
        self.assertEqual(kp.duzle("İstanbul'a GİT, ışık!"), "istanbul a git isik")
        self.assertEqual(kp.sozcukler("Maestro,  dur."), ["maestro", "dur"])

    def test_yarim_ve_bekleme(self):
        self.assertFalse(kp.yarim("Saat kaç?"))
        self.assertTrue(kp.yarim("Saat kaç ve"))
        self.assertTrue(kp.yarim("hava nasıl,"))
        self.assertTrue(kp.yarim("hava nasıl"))
        self.assertEqual(kp.bekleme_sn("Saat kaç?"), kp.BEKLE_TAMAM_SN)
        self.assertEqual(kp.bekleme_sn("şunu da"), kp.BEKLE_YARIM_SN)

    def test_sinifla(self):
        self.assertEqual(self.k.sinifla("dur"), ("yalniz_dur",))
        self.assertEqual(self.k.sinifla("Maestro dur."), ("yalniz_dur",))
        self.assertEqual(self.k.sinifla("Sensei, hava nasıl?"), ("kes", "hava nasıl?"))
        self.assertEqual(self.k.sinifla("Maestro'ya söyle ışığı kapatsın"), ("kes", "söyle ışığı kapatsın"))
        self.assertEqual(self.k.sinifla("bugün hava güzel"), ("yok",))
        self.assertEqual(self.k.sinifla(""), ("yok",))
        # durdurma sözcüğü Maestro'nun o anki metninde ve söz o metnin tekrarı: yankı
        self.assertEqual(self.k.sinifla("tamam şimdi açıyorum", "Tamam, şimdi açıyorum."), ("yanki",))

    def test_panel_listesi(self):
        self.k.listeler(["dur", "tamam"], ["maestro"])
        self.assertEqual(self.k.sinifla("Sensei hava nasıl"), ("yok",), "liste panelden: sensei yok")
        self.k.listeler([], [])
        self.assertEqual(self.k.sinifla("dur")[0], "yalniz_dur", "boş liste öncekini silmez")

    def test_hitapla_basliyor(self):
        self.assertTrue(self.k.hitapla_basliyor("Sensei, saat kaç?"))
        self.assertTrue(self.k.hitapla_basliyor("hey Maestro ışığı aç"))
        self.assertFalse(self.k.hitapla_basliyor("sabah gelmiş şey diyor"))
        self.assertFalse(self.k.hitapla_basliyor("bunu Sensei'ye sor"), "hitap başta olmalı")

    def test_sensei_hitabi(self):
        self.assertTrue(kp.sensei_hitabi_mi("Sensei, saat kaç?"))
        self.assertFalse(kp.sensei_hitabi_mi("Maestro, saat kaç?"))


class Vad(unittest.TestCase):
    def kalibre(self, v, db=-65.0):
        for _ in range(st.YerelVad.KALIBRASYON_KARE):
            self.assertIsNone(v.duzeyle(db))
        self.assertTrue(v.kalibre)
        self.assertAlmostEqual(v.taban, db)

    def test_konusma_bas_son(self):
        v = st.YerelVad()
        self.kalibre(v)
        olaylar = [v.duzeyle(-30.0) for _ in range(10)] + [v.duzeyle(-65.0) for _ in range(30)]
        self.assertEqual(olaylar.index("basladi"), 2, "96 ms (3 kare)")
        self.assertEqual([o for o in olaylar if o], ["basladi", "bitti"])
        self.assertEqual(olaylar.index("bitti") - 10, 24, "800 ms sessizlik (25. sessiz kare)")

    def test_kisa_ses_yanlis(self):
        v = st.YerelVad()
        self.kalibre(v)
        olaylar = [v.duzeyle(-30.0) for _ in range(4)] + [v.duzeyle(-65.0) for _ in range(30)]
        self.assertEqual([o for o in olaylar if o], ["basladi", "yanlis"])

    def test_esikler(self):
        v = st.YerelVad()
        self.kalibre(v, -75.0)
        self.assertFalse(any(v.duzeyle(-56.0) for _ in range(10)), "tabanın üstünde ama -52 dBFS altı: konuşma değil")
        v2 = st.YerelVad()
        self.kalibre(v2, -45.0)
        self.assertFalse(any(v2.duzeyle(-40.0) for _ in range(10)), "tabanın 10 dB üstü değil")

    def test_bitmeyen_gurultu_tabani_yukseltir(self):
        v = st.YerelVad()
        self.kalibre(v)
        olaylar = [v.duzeyle(-35.0) for _ in range(400)]
        self.assertIn("bitti", olaylar)
        self.assertGreater(v.taban, -40.0)

    def test_kare_dbfs_ve_zarf(self):
        self.assertAlmostEqual(st.kare_dbfs(kare(-20.0)), -20.0, delta=0.2)
        self.assertEqual(st.kare_dbfs(kare(-200)), -100.0)
        self.assertEqual(st.duzey_zarf(-62.0, -65.0), 0.0)
        self.assertEqual(st.duzey_zarf(-20.0, -65.0), 1.0)
        self.assertAlmostEqual(st.duzey_zarf(-47.0, -65.0), 0.5)


class ElevenLabs(unittest.TestCase):
    def test_adres_konsolla_ayni(self):
        a = st.stt_adresi("GIZLI")
        self.assertTrue(a.startswith("wss://api.elevenlabs.io/v1/speech-to-text/realtime?"))
        for p in ("model_id=scribe_v3_live", "audio_format=pcm_16000", "language_code=tr",
                  "commit_strategy=turn_prediction", "vad_silence_threshold_secs=1.5", "token=GIZLI"):
            self.assertIn(p, a)

    def test_parca_ve_olaylar(self):
        o = json.loads(st.parca_iletisi(b"\x01\x02", True))
        self.assertEqual(o, {"message_type": "input_audio_chunk", "audio_base_64": "AQI=", "commit": True,
                             "sample_rate": 16000})
        self.assertEqual(st.olay_coz('{"message_type":"partial_transcript","text":" saat  kaç "}'), ("kismi", "saat kaç"))
        self.assertEqual(st.olay_coz('{"message_type":"committed_transcript","text":"Saat kaç?"}'), ("kesin", "Saat kaç?"))
        self.assertEqual(st.olay_coz('{"message_type":"auth_error","error":"bad"}')[:2], ("hata", "auth_error"))
        self.assertEqual(st.olay_coz('{"message_type":"session_started"}'), ("bilgi", "session_started"))
        self.assertIsNone(st.olay_coz("bozuk"))


class Sayfalama(unittest.TestCase):
    def test_sayfalar_iki_satira_sigar(self):
        metin = "Bugün hava güneşli, en yüksek on dört derece. " * 8
        s = et.sayfala(metin)
        self.assertGreater(len(s), 2)
        for i, p in enumerate(s, 1):
            self.assertLessEqual(len(yz.sigdir(p, 44, 2)), 2)
            self.assertNotIn("…", "".join(yz.sigdir(p, 44, 2)), "sayfa numarasıyla da kırpılmadan sığar")
            self.assertTrue(p.endswith(f" ({i}/{len(s)})"), "çok sayfalı yanıtta sayfa numarası")
        self.assertEqual(" ".join(re.sub(r" \(\d+/\d+\)$", "", p) for p in s).split(), metin.split())
        self.assertEqual(et.sayfala("Saat on dört otuz."), ["Saat on dört otuz."], "tek sayfada numara yok")
        self.assertEqual(et.sayfala("  "), [])
        uzun = et.sayfala("x" * 300 + " son")
        self.assertTrue(all(len(yz.sigdir(p, 44, 2)) <= 2 for p in uzun), "bölünemeyen uzun sözcük de sığar")

    def test_uzun_yanit_konsola_yonlendirir(self):
        s = et.sayfala("kelime " * 2000)
        self.assertEqual(len(s), et.SAYFA_EN_COK)
        self.assertTrue(s[-1].endswith(f"… (devamı konsolda) ({et.SAYFA_EN_COK}/{et.SAYFA_EN_COK})"), s[-1])
        self.assertLessEqual(len(yz.sigdir(s[-1], 44, 2)), 2)
        self.assertNotIn("…", yz.sigdir(s[-1], 44, 2)[0][:1], "son sayfa baştan kırpılmaz")
        self.assertEqual(et.sayfa_suresi("x"), 5.0, "kısa sayfa da okunabilir sürede (0.7.0)")
        self.assertEqual(et.sayfa_suresi("x" * 500), 12.0)
        self.assertEqual(et.sayfa_suresi("x", son=True), 8.0, "son sayfa biraz daha kalır")


class Dinleme(unittest.TestCase):
    def test_ayristir(self):
        a = yz.ayristir_dinleme('{"mik":"bulut","uc":"baska","yer":"Örnek TV ekranı","tur":"televizyon","ses":"yok"}')
        self.assertEqual((a["mik"], a["uc"], a["tur"]), ("bulut", "baska", "televizyon"))
        with self.assertRaises(ValueError):
            yz.ayristir_dinleme('{"mik":"acik"}')
        with self.assertRaises(ValueError):
            yz.ayristir_dinleme('{"uc":"hepsi"}')

    def test_pasif_satir_ve_renk(self):
        self.assertEqual(yz.pasif_satir({"uc": "baska", "tur": "televizyon"}),
                         "dinleme televizyonda · buraya almak için mikrofona dokunun")
        self.assertTrue(yz.pasif_satir({"uc": "baska", "tur": "masa", "yer": "Ana PC"}).startswith("dinleme Ana PC'de"))
        self.assertEqual(yz.pasif_satir({"uc": "ben"}), "")
        self.assertEqual(yz.mik_renk_adi({"mik": "bulut"}), "kirmizi")
        self.assertIsNone(yz.mik_renk_adi({"mik": "kapali"}))
        # 0.7.0: yerel sözcük dinlenirken soluk camgöbeği ve «Sensei» deyin
        self.assertEqual(yz.mik_renk_adi({"mik": "sozcuk"}), "camgobegi")
        self.assertEqual(yz.ayristir_dinleme('{"mik":"sozcuk","uc":"bos"}')["mik"], "sozcuk")
        self.assertIn("«Sensei» deyin", yz.pasif_satir({"mik": "sozcuk", "uc": "bos"}))
        self.assertIn("«Sensei» deyin", yz.pasif_satir({"mik": "sozcuk", "uc": "baska", "tur": "televizyon"}))
        self.assertNotIn("Sensei", yz.pasif_satir({"mik": "yerel", "uc": "bos"}), "sözcük yokken söz vermez")

    def test_bayat_gosterge_kapanir(self):
        d = yz.DinlemeDurumu()
        d.uygula({"mik": "dinliyor", "uc": "ben", "yer": "", "tur": "", "ses": "yok", "not": ""}, 100.0)
        self.assertEqual(d.gecerli(150.0)["mik"], "dinliyor")
        self.assertEqual(d.gecerli(100.0 + yz.DINLEME_BAYAT_SN + 1)["mik"], "kapali", "ses istemcisi durdu: gösterge kapanır")


# ------------------------------------------------------------------ sahte uçlar

class SahteBilet:
    bilet = "m1." + "x" * 30
    tunel = "https://maestro.ornek/pwa/ajan/masa"
    ajan_id = AJAN
    ad = "SENSEI"
    sure_sn = 600


class SahteMasa:
    def __init__(self, yol):
        self.yol = yol

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    async def bilet_al(self):
        return SahteBilet()


class SahteBaglanti(MasaBaglantisi):
    hepsi = []

    def __init__(self, tunel, oturum=None, sorgu=""):
        super().__init__(tunel, oturum, sorgu)
        self.giden = []
        self.q = asyncio.Queue()
        self._acik = False
        SahteBaglanti.hepsi.append(self)

    @property
    def acik(self):
        return self._acik

    async def ac(self, bilet):
        self._acik = True

    async def gonder(self, ileti):
        assert ileti.get("t") in GIDEBILIR, ileti
        self.giden.append(ileti)

    async def olaylar(self):
        while True:
            o = await self.q.get()
            if o is None:
                return
            yield o

    async def kapat(self, neden="bitti"):
        self._acik = False
        self.q.put_nowait(None)


class SahteStt:
    hepsi = []

    def __init__(self, olay=None, kapandi=None):
        self.olay, self.kapandi = olay or (lambda o: None), kapandi or (lambda n: None)
        self.giden, self.bitti, self.acik, self.jeton = [], False, False, None
        self.acilis_ms, self.alinan, self.gonderilen_bayt = 5, {"session_started": 1}, 0
        SahteStt.hepsi.append(self)

    async def ac(self, jeton):
        self.jeton, self.acik = jeton, True
        return True

    def gonder(self, pcm, kesinle=False):
        self.giden.append((len(pcm), kesinle))
        self.gonderilen_bayt += len(pcm)

    async def kapat(self, neden="kapatıldı"):
        if not self.bitti:
            self.bitti, self.acik = True, False
            self.kapandi(neden)

    def ozet(self):
        return {"acik": self.acik, "gonderilen_bayt": self.gonderilen_bayt, "alinan": dict(self.alinan)}


class SahteMikrofon:
    def __init__(self, aygit):
        self.q = SahteMikrofon.q

    async def ac(self):
        SahteMikrofon.acilis += 1

    async def kare(self):
        return await self.q.get()

    async def kapat(self):
        SahteMikrofon.kapanis += 1


class SahteSurucu:
    def __init__(self):
        self.yuzler, self.olaylar, self.dinlemeler = [], [], []
        self.son_gonderim = 0.0
        self.gonderici = None

    def yuz(self, **a):
        self.yuzler.append(a)

    def olay(self, tur, metin, zaman=None):
        self.olaylar.append((tur, metin))

    def dinleme(self, **a):
        self.dinlemeler.append(a)

    def ekran_durumu(self):
        return None


class SahteAlkis:
    def __init__(self):
        self.sonraki = False

    def isle(self, x):
        if self.sonraki:
            self.sonraki = False
            return [object()]
        return []

    def sifirla(self):
        pass


class Istemci(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        SahteBaglanti.hepsi, SahteStt.hepsi = [], []
        SahteMikrofon.q, SahteMikrofon.acilis, SahteMikrofon.kapanis = asyncio.Queue(), 0, 0
        self.jetonlar = 0
        self.kazanclar = []
        self.yama(et, "_duyarlilik_oku", lambda: "orta")
        self.yama(et, "_kazanc_uygula", self._sahte_kazanc)
        self.yama(et, "_pencere_oku", lambda: None)
        self.yama(et, "KESINLE_SN", 0.05)
        self.yama(et, "bekleme_sn", lambda b: 0.05)
        self.yama(et, "ZARF_GONDER_SN", 0.05)
        self.yama(et, "SES_BEKLE_SN", 0.1)
        self.surucu = SahteSurucu()
        self.alkis = SahteAlkis()
        self.kayitlar = []
        self.sessiz = False
        d = tempfile.mkdtemp(prefix="sensei-etkin-")
        # 0.7.0: bu sınıf 0.6.x davranışını sınar (yerel sözcük kapalı = eski davranış); yerel sözcük test_ses_sozcuk.py
        self.ist = et.EtkinUcIstemcisi(
            {"stt_bosta_sn": 3, "yerel_sozcuk": False}, self.surucu, kayit=self.kayitlar.append, masa_fabrikasi=SahteMasa,
            baglanti_fabrikasi=SahteBaglanti, jeton_al=self.jeton_al, stt_fabrikasi=SahteStt,
            yakalayici_fabrikasi=SahteMikrofon, mikrofon_bulucu=lambda: "plughw:CARD=Device,DEV=0",
            hoparlor_bulucu=lambda: None, sessiz_mi=lambda: self.sessiz, gece_mi=lambda: False,
            alkis_fabrikasi=lambda: self.alkis, soket_yolu=os.path.join(d, "ses.sock"))
        self.gorev = asyncio.ensure_future(self.ist.calistir())
        await self.kosul(lambda: SahteBaglanti.hepsi and self.ist.panel_bagli)
        self.b = SahteBaglanti.hepsi[-1]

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

    def yuz_durumlari(self):
        return [y["durum"] for y in self.surucu.yuzler if "durum" in y]

    async def panel(self, **o):
        self.b.q.put_nowait(o)
        await asyncio.sleep(0.02)

    async def etkin_ol(self):
        await self.panel(t="masa_etkin_uc", acik=True, ben=True, uc="ajan:" + AJAN, ad="SENSEI", tur="sensei",
                         neden="dokunma", ses="cihaz")
        await self.kosul(lambda: self.ist.ben and self.ist.mik["durum"] == "acik")

    async def sesler(self, db, n):
        for _ in range(n):
            SahteMikrofon.q.put_nowait(kare(db))
        await self.kosul(lambda: SahteMikrofon.q.empty())
        await asyncio.sleep(0.01)

    async def kalibre(self):
        await self.sesler(-65.0, st.YerelVad.KALIBRASYON_KARE + 2)

    async def konus(self, kesin):
        """Konuşma: VAD başlar, tanıma açılır, kesin söz gelir, konuşma biter."""
        await self.sesler(-30.0, 8)
        await self.kosul(lambda: SahteStt.hepsi and SahteStt.hepsi[-1].acik)
        s = SahteStt.hepsi[-1]
        s.olay(("kismi", kesin[: len(kesin) // 2]))
        s.olay(("kesin", kesin))
        await self.sesler(-65.0, 30)
        return s

    async def test_tanisma_kalici_dinleme_baglantisi(self):
        self.assertEqual(self.b.ws_adres, "wss://maestro.ornek/pwa/ajan/masa/ws?dinleme=1")
        await self.kosul(lambda: self.giden("uc", islem="merhaba"))
        self.assertEqual(self.b.giden[0], {"t": "gorunur", "v": False}, "önce görünmez")
        m = self.giden("uc", islem="merhaba")[0]
        # 0.7.0: SENSEI tam uç, hoparlör yokken de "ses verebilirim" (aygıt yokken ses sessiz atlanır)
        self.assertEqual((m["tur"], m["dinleyebilir"], m["ses_verebilir"], m["neden"], m["aec"], m["etkin_idi"]),
                         ("sensei", True, True, "", False, False))
        await self.kosul(lambda: self.surucu.dinlemeler)
        self.assertEqual(self.surucu.dinlemeler[-1]["uc"], "bos")

    async def test_etkin_degilken_tanima_acilmaz_alkis_dinlemeyi_ister(self):
        await self.panel(t="masa_etkin_uc", acik=True, ben=False, uc="ajan:aj_tv", ad="Örnek TV ekranı",
                         tur="televizyon", neden="kumanda", ses="televizyon")
        await self.kosul(lambda: self.ist.mik["durum"] == "acik", 3)
        self.assertEqual(self.ist.mik_gostergesi(), "yerel", "yalnız yerel uyandırma: gösterge soluk")
        await self.kalibre()
        await self.sesler(-30.0, 10)
        await self.sesler(-65.0, 30)
        self.assertEqual(SahteStt.hepsi, [], "etkin değilken tanıma bağlantısı açılmaz")
        self.assertEqual(self.jetonlar, 0, "belirteç istenmez")
        d = self.surucu.dinlemeler[-1]
        self.assertEqual((d["uc"], d["tur"], d["ses"]), ("baska", "televizyon", "televizyon"))
        self.alkis.sonraki = True
        await self.sesler(-30.0, 1)
        await self.kosul(lambda: self.giden("uc", islem="al", neden="alkis"))
        self.assertTrue(self.giden("uc", islem="al")[0]["guclu"])

    async def test_alkis_sessiz_kipte_kapali_mikrofon_kapanir(self):
        self.sessiz = True
        self.ist._alkis_durum = (True, -math.inf)
        await self.panel(t="masa_etkin_uc", acik=True, ben=False, uc=None, ad="", tur=None, neden="", ses="cihaz")
        await self.kosul(lambda: not self.ist.alkis_acik())
        self.ist._mik_olay.set()
        await self.kosul(lambda: self.ist.mik["durum"] == "kapali")
        self.assertEqual(self.ist.mik_gostergesi(), "kapali", "ne etkin ne alkış: mikrofon kapalı")

    async def test_tam_tur_ses_yokken_yanit_ekranda(self):
        await self.etkin_ol()
        self.assertEqual(self.yuz_durumlari()[-1], "dinliyor")
        self.assertEqual(self.surucu.yuzler[-1].get("metin", ""), "Dinliyorum…", "sesin yeri ekranda yazılmaz (0.7.0)")
        await self.kalibre()
        s = await self.konus("Saat kaç?")
        self.assertEqual(s.jeton, "jeton-1")
        self.assertGreaterEqual(len(s.giden), 8 + 2, "ön tampon + konuşma kareleri tanımaya gitti")
        await self.kosul(lambda: self.giden("kullanici"))
        k = self.giden("kullanici")[0]
        self.assertEqual((k["metin"], k["sesli"], k["mik"]), ("Saat kaç?", True, True))
        self.assertEqual(len(k["soz_once_ms"]), 2)
        self.assertGreaterEqual(k["soz_once_ms"][0], k["soz_once_ms"][1])
        self.assertIn("duyuyor", [yz_ for yz_ in self.yuz_durumlari()])
        await self.panel(t="kullanici", metin="saat kaç?", masa=AJAN, karakter="sensei")
        await self.panel(t="dusunuyor")
        await self.panel(t="delta", metin="Saat on dört otuz iki. ")
        await self.panel(t="bitti", karakter="sensei")
        await self.kosul(lambda: "konusuyor" in self.yuz_durumlari())
        self.assertEqual([y.get("metin") for y in self.surucu.yuzler if y.get("durum") == "konusuyor"][0],
                         "Saat on dört otuz iki.")
        self.assertIn(("maestro", "Saat on dört otuz iki."), self.surucu.olaylar)
        self.assertEqual(self.giden("onay_yanit"), [], "SENSEI onay vermez")

    async def test_maestro_baska_ucta_konusurken_yalniz_dur_ve_hitap(self):
        await self.etkin_ol()
        await self.kalibre()
        await self.panel(t="masa_kapi", kapali=True, kalan_ms=5000, soru=False, uc="televizyon", kuyruk_ms=1500)
        await self.konus("bugün hava çok güzel")
        await asyncio.sleep(0.15)
        self.assertEqual(self.giden("kullanici"), [], "Maestro konuşurken sıradan söz gitmez")
        self.assertEqual(self.giden("kes"), [])
        await self.konus("dur")
        await self.kosul(lambda: self.giden("kes"))
        self.assertEqual(self.giden("kes")[0]["neden"], "dur_sozu")
        await asyncio.sleep(0.15)
        self.assertEqual(self.giden("kullanici"), [], "yalnız durdurma: tur yok")
        await self.konus("Sensei, hava nasıl?")
        await self.kosul(lambda: self.giden("kullanici"))
        k = self.giden("kullanici")[0]
        self.assertEqual((k["metin"], k["kapi"]), ("hava nasıl?", "kes"))

    async def test_takip_penceresi_disinda_yalniz_hitapli_soz(self):
        """Etkin uç olur olmaz odadaki konuşma tur olmasın: pencere dışında (yeniden bağlanma
        ile etkin, ya da yanıttan/uyandırmadan takip_sn sonra) yalnız "Sensei, …" / "Maestro, …" gider."""
        await self.panel(t="masa_etkin_uc", acik=True, ben=True, uc="ajan:" + AJAN, ad="SENSEI", tur="sensei",
                         neden="yeniden", ses="cihaz")
        await self.kosul(lambda: self.ist.ben and self.ist.mik["durum"] == "acik")
        self.assertFalse(self.ist.acik_dinleme(), "yeniden bağlanmayla etkin: pencere kapalı")
        self.assertIn("Sensei", self.surucu.yuzler[-1].get("metin", ""))
        await self.kalibre()
        await self.konus("Sabah gelmiş, şey diyor.")
        await asyncio.sleep(0.2)
        self.assertEqual(self.giden("kullanici"), [], "hitapsız ortam sözü tur olmaz")
        self.assertEqual(self.ist.sayac["hitapsiz"], 1)
        metinler = " ".join(str(y.get("metin") or "") for y in self.surucu.yuzler)
        self.assertNotIn("Sabah", metinler, "hitapsız söz ekrana da yazılmaz (gizlilik)")
        await self.konus("Sensei, saat kaç?")
        await self.kosul(lambda: self.giden("kullanici"))
        self.assertEqual(self.giden("kullanici")[0]["metin"], "Sensei, saat kaç?")
        # dokunma: etkin ama pencere kapalıyken uyandırır (bırakmaz)
        self.ist.takip_bitis = -math.inf
        r = await self.ist.istek({"islem": "dokun"})
        self.assertIn("takip", r["sonuc"])
        self.assertTrue(self.ist.acik_dinleme())
        self.assertEqual(self.giden("uc", islem="birak"), [])

    async def test_gec_kismi_dokum_yuzu_takili_birakmaz(self):
        """Parça çözülüp yüz hazır olduktan sonra gelen geç kısmi döküm yüzü "Siz: …"da bırakmaz."""
        await self.etkin_ol()
        await self.kalibre()
        await self.sesler(-30.0, 8)
        await self.kosul(lambda: SahteStt.hepsi and SahteStt.hepsi[-1].acik)
        await self.sesler(-65.0, 30)
        await self.kosul(lambda: self.ist.durum.durum == "hazir", 5)
        SahteStt.hepsi[-1].olay(("kismi", "geç gelen parça"))
        await asyncio.sleep(0.1)
        self.assertEqual(self.ist.durum.durum, "hazir", "geç döküm yüzü değiştirmez")
        self.assertNotIn("geç gelen", " ".join(str(y.get("metin") or "") for y in self.surucu.yuzler))

    async def test_dinleme_bekcisi_bayat_altyaziyi_temizler(self):
        self.yama(et, "DINLEME_BOS_SN", 0.15)
        await self.etkin_ol()
        self.ist._gec("dinliyor", metin="takılı söz")
        self.ist._dinleme_bekcisi()
        await self.kosul(lambda: self.ist.durum.durum == "hazir", 2)
        self.assertTrue(any("boşta kaldı" in k for k in self.kayitlar))

    async def test_yanit_okunabilir_surede_dokunus_susturur_ve_dinler(self):
        self.yama(et, "SAYFA_EN_AZ_SN", 5.0)
        await self.etkin_ol()
        metin = "Bugün hava güneşli, en yüksek on dört derece; akşam yağmur bekleniyor, şemsiye alın. " * 2
        r = await self.ist.istek({"islem": "yanit_dene", "metin": metin})
        self.assertTrue(r["tamam"])
        self.assertGreaterEqual(r["sayfa"], 3)
        self.assertGreaterEqual(r["sure_sn"], 5.0 * r["sayfa"])
        await self.kosul(lambda: self.ist.durum.durum == "konusuyor")
        await asyncio.sleep(0.3)
        self.assertEqual(self.ist.durum.durum, "konusuyor", "ilk sayfa birkaç sn kalır")
        self.ist.takip_bitis = 0.0
        # 0.7.1: konuşurken dokunuş sayfa çevirmez, susturur ve hemen dinler
        r2 = await self.ist.istek({"islem": "sustur_dinle", "neden": "dokunma"})
        self.assertEqual(r2["sonuc"], "susturuldu; dinliyorum")
        await self.kosul(lambda: self.ist.durum.durum == "hazir", 2)
        self.assertTrue(self.ist.acik_dinleme(), "dokunuştan sonra takip penceresi")
        self.assertIsNone(self.ist._sayfalama)
        self.assertEqual((await self.ist.istek({"islem": "ileri"}))["sonuc"], "konuşma yok")

    async def test_yanit_sayfalari_kendiliginden_ilerler(self):
        self.yama(et, "SAYFA_EN_AZ_SN", 0.1)
        self.yama(et, "SAYFA_EN_COK_SN", 0.1)
        self.yama(et, "SON_SAYFA_EK_SN", 0.0)
        await self.etkin_ol()
        metin = "Bugün hava güneşli, en yüksek on dört derece; akşam yağmur bekleniyor, şemsiye alın. " * 2
        r = await self.ist.istek({"islem": "yanit_dene", "metin": metin})
        await self.kosul(lambda: self.ist.durum.durum == "hazir" and self.ist._sayfalama is None, 3)
        sayfalar = {y["metin"] for y in self.surucu.yuzler if "metin" in y and y.get("metin") in et.sayfala(metin)}
        self.assertEqual(len(sayfalar), r["sayfa"], "her sayfa gösterildi")
        self.assertTrue(self.ist.acik_dinleme(), "yanıttan sonra takip penceresi")

    async def test_dokunma_al_birak_ve_red(self):
        r = await self.ist.istek({"islem": "dokun", "neden": "dokunma"})
        self.assertTrue(r["tamam"])
        self.assertTrue(self.giden("uc", islem="al", neden="dokunma", guclu=True))
        await self.etkin_ol()
        r = await self.ist.istek({"islem": "dokun"})
        self.assertTrue(self.giden("uc", islem="birak"))
        await self.panel(t="masa_etkin_uc", acik=True, ben=False, uc=None, ad="", tur=None, neden="birakti:dokunma")
        await self.kosul(lambda: not self.ist.ben)
        self.assertEqual(self.yuz_durumlari()[-1], "uyku")
        await self.panel(t="masa_etkin_uc_red", neden="izin_kapali", metin="Bu cihazın dinleme izni kapalı.")
        await self.kosul(lambda: "hata" in self.yuz_durumlari())

    async def test_stt_bosta_kapanir_ve_etkin_bitince_kapanir(self):
        await self.etkin_ol()
        self.ist.ayar["stt_bosta_sn"] = 0.2
        await self.kalibre()
        await self.sesler(-30.0, 8)
        await self.kosul(lambda: SahteStt.hepsi and SahteStt.hepsi[-1].acik)
        self.assertEqual(self.ist.mik_gostergesi(), "bulut", "ses buluta giderken gösterge kırmızı")
        await self.sesler(-65.0, 30)
        await self.kosul(lambda: SahteStt.hepsi[-1].bitti, 2)
        self.assertEqual(self.ist.mik_gostergesi(), "dinliyor")
        await self.sesler(-30.0, 8)
        await self.kosul(lambda: len(SahteStt.hepsi) == 2 and SahteStt.hepsi[-1].acik)
        await self.panel(t="masa_etkin_uc", acik=True, ben=False, uc="konsol:k_aaaaaaaaaa", ad="konsol", tur="konsol",
                         neden="dugme")
        await self.kosul(lambda: SahteStt.hepsi[-1].bitti)
        self.assertEqual(self.surucu.dinlemeler[-1]["uc"], "baska")

    async def test_mikrofon_kopunca_yeniden_acilir(self):
        await self.etkin_ol()
        SahteMikrofon.q.put_nowait(None)
        await self.kosul(lambda: SahteMikrofon.acilis >= 2, 6)
        self.assertGreaterEqual(self.ist.mik["kopma"], 1)
        await self.kosul(lambda: self.giden("uc", islem="durum", dinleyebilir=False))
        await self.kosul(lambda: self.ist.mik["durum"] == "acik", 6)

    async def test_kapi_red_turu_birakir(self):
        await self.etkin_ol()
        await self.kalibre()
        await self.konus("disk ne durumda?")
        await self.kosul(lambda: self.giden("kullanici"))
        await self.panel(t="masa_kapi_red", neden="etkin_uc", metin="Dinleme şu an konsol üzerinde.", sessiz=False)
        await self.kosul(lambda: self.ist.tur is None)
        self.assertIn("hata", self.yuz_durumlari())

    async def test_stt_dene_yalniz_etkinken(self):
        r = await self.ist.istek({"islem": "stt_dene", "sure": 0.5})
        self.assertFalse(r["tamam"])
        self.assertEqual(self.jetonlar, 0)
        await self.etkin_ol()
        self.yama(asyncio, "sleep", _hizli_uyku(asyncio.sleep))
        for _ in range(5):
            SahteMikrofon.q.put_nowait(kare(-40.0))
        r = await self.ist.istek({"islem": "stt_dene", "sure": 0.5})
        self.assertTrue(r["belirtec"])
        self.assertTrue(r["baglandi"])
        self.assertEqual(self.jetonlar, 1, "bir kez")
        self.assertTrue(SahteStt.hepsi[-1].bitti, "sınamadan sonra bağlantı kapandı")
        self.assertEqual(self.giden("kullanici"), [], "sınamanın sözü panele gitmez")

    async def test_yeniden_baglaninca_etkin_idi(self):
        await self.etkin_ol()
        await self.b.kapat("sinama")
        await self.kosul(lambda: len(SahteBaglanti.hepsi) >= 2, 6)
        self.b = SahteBaglanti.hepsi[-1]
        await self.kosul(lambda: self.giden("uc", islem="merhaba"))
        self.assertTrue(self.giden("uc", islem="merhaba")[0]["etkin_idi"])


def _hizli_uyku(asil):
    async def uyku(sn, *a, **k):
        return await asil(min(sn, 0.05), *a, **k)
    return uyku


@unittest.skipUnless(hasattr(socket, "AF_UNIX") and sys.platform.startswith("linux"), "Unix soketi (Linux) gerekir")
class Soket(unittest.IsolatedAsyncioTestCase):
    async def test_istek_yanit(self):
        from sensei.ses import komut
        d = tempfile.mkdtemp(prefix="sensei-soket-")
        yol = os.path.join(d, "ses.sock")

        async def isleyici(j):
            return {"tamam": True, "islem": j["islem"]}
        s = await komut.sunucu_ac(isleyici, yol)
        try:
            c = await asyncio.to_thread(komut.gonder, {"islem": "durum"}, yol)
            self.assertEqual(c, {"tamam": True, "islem": "durum"})
            c = await asyncio.to_thread(komut.gonder, {"islem": "hack"}, yol)
            self.assertFalse(c["tamam"])
            self.assertEqual(os.stat(yol).st_mode & 0o777, 0o600)
        finally:
            s.close()


if __name__ == "__main__":
    unittest.main()
