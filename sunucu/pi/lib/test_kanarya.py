# -*- coding: utf-8 -*-
"""maestro-kanarya (kanarya.py): sahte komut/HTTP ile denetimler, geçmiş (288), 3 ardışık düşüşte tek bildirim, düzelince tek
"düzeldi", bir denetimin hatası ötekileri durdurmaz, hızlı yol örnekleri gerçek eşleyiciyle.

Çalıştırma:  python -m unittest test_kanarya -v   (sunucu/pi/lib içinde)
"""
import io
import json
import os
import re
import shutil
import sys
import tempfile
import time
import unittest
from unittest import mock

BURA = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BURA)
import ayar  # noqa: E402
import kanarya  # noqa: E402
import kararlilik as kr  # noqa: E402
import test_ayar as ta  # noqa: E402

PANEL_DIZIN = os.path.join(BURA, "..", "panel")
GUNDUZ = time.mktime((2026, 12, 1, 14, 0, 0, 0, 0, -1))
SAAT = 1765000000.0                                   # d_ortak'ın "şimdi"si (Ortam.saat); panelin son_basari'si buna göre
ORTAK_KOK = "https://ortak.ornek.com"
ORTAK_SAGLIK = ORTAK_KOK + "/saglik"
AYAR = {"MAESTRO_KUMELER": "ortak,engine,slack,s3", "SLACK_YETKILI": "U0ORNEK0001", "SLACK_SAHIP": "U0ORNEK0001", "SLACK_SAHIP_DM": "D0ORNEK0001",
        "ORTAK_URL": ORTAK_KOK, "MAESTRO_SENSEI_AJAN": "aj_000000000001",
        "MAESTRO_S3_ENDPOINT": "https://s3.ornek.com", "MAESTRO_S3_BUCKET": "ornek-maestro"}      # bütün denetimler açık
PANEL_SAGLIK = "http://127.0.0.1:8081/saglik"
ENGINE_KOMUT = ["maestro-engine", "ajanlar", "--json"]


def engine_ajanlar(*durumlar):
    """maestro-engine ajanlar --json çıktısı (Ortak engine.arac_ajanlar veri alanı; tek satır)."""
    return json.dumps({"ajanlar": [{"ad": "ajan%d" % i, "gorunen": "Ajan %d" % i, "unvan": "u", "bolum": "teknoloji", "yonetici": False, "durum": d}
                                   for i, d in enumerate(durumlar)]}) + "\n"


class Sahte:
    def __init__(self):
        self.yanit = {
            # gerçek komut gibi çok satırlı (girintili) JSON: 2026-12-01'de Pi'de ilk çalıştırmada yakalanan hata
            "maestro-ajan": (0, json.dumps([{"id": "aj_1", "ad": "SENSEI", "cevrimici": True}, {"id": "aj_2", "ad": "Ana PC", "cevrimici": False}],
                                           indent=2), ""),
            "maestro-hafiza": (0, "kayıt: 25 (özgün dosyalı: 0) · arşiv metni: 26.6 KB\n  bilgi: 14\n", ""),
            ayar.SECRET: (0, "katalog/\nnotlar/\n", ""),
            "maestro-sensei-kip": (0, '{"sessiz":false,"tamam":true,"kod":0}\n', ""),
            "maestro-sensei-zaman": (0, '{"liste":[],"zaman":{"esitleme":"esitlendi"},"tamam":true,"kod":0}\n', ""),
            "systemctl": (0, "active\n", ""),
            "sudo": (0, "05:22:11 baglandi\n", ""),
            "maestro-engine": (0, engine_ajanlar("idle", "running", "idle", None), ""),
        }
        self.http_yanit = {"http://127.0.0.1:8085/saglik": (200, {"ok": True, "surum": "0.7.12"}, None),
                           PANEL_SAGLIK: (200, {"ok": True, "uyari": [], "baglanti": {"slack_dinleyici": 1}, "calisma_sn": 5000,
                                                "engine_olay": {"son_basari": int(SAAT) - 40, "son_hata": None, "imlec": 1234, "yas_sn": 40}}, None),
                           ORTAK_SAGLIK: (200, {"durum": "tamam"}, None)}
        self.komutlar = []
        self.istekler = []
        self.sureler = []                      # (komut adı ya da adres, verilen zaman aşımı)
        self.basliklar = []
        self.m = 1000.0                        # sahte monotonik saat; gecikme: ad/adres → her çağrının harcadığı süre
        self.gecikme = {}

    @staticmethod
    def _sira(y):
        """Yanıt listesi: her çağrıda sıradaki (sonuncusu kalır); tek yanıt: hep o."""
        return (y.pop(0) if len(y) > 1 else y[0]) if isinstance(y, list) else y

    def monotonik(self):
        return self.m

    def calistir(self, argv, zaman_asimi=30, girdi=None):
        self.komutlar.append(list(argv))
        self.sureler.append((argv[0], zaman_asimi))
        self.m += self.gecikme.get(argv[0], 0.0)
        y = self._sira(self.yanit.get(argv[0], (127, "", "yok")))
        if isinstance(y, Exception):
            raise y
        return y

    def http(self, url, zaman_asimi=5.0, basliklar=None):
        self.istekler.append(url)
        self.sureler.append((url, zaman_asimi))
        self.basliklar.append(basliklar)
        self.m += self.gecikme.get(url, 0.0)
        return self._sira(self.http_yanit.get(url, (0, None, "ConnectionRefusedError")))

    def panel_olay(self, **degisen):
        """Panel /saglik yanıtının engine_olay alanını değiştirir (None verilen anahtar silinmez, None olur)."""
        self.http_yanit[PANEL_SAGLIK][1]["engine_olay"].update(degisen)


class Kanarya(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="kanarya-")
        self.addCleanup(shutil.rmtree, self.d, ignore_errors=True)
        ta.yalit(self), ta.ayarla(**AYAR)      # gerçek ops.env sınamaya karışmasın
        self.yol = os.path.join(self.d, "kanarya.json")
        self.s = Sahte()
        self.slack, self.tel = [], []
        self.slack_kanca = None                # Slack gönderiminden hemen önce çağrılır (bildirim anındaki durumu görmek / süreci "öldürmek")
        self.an = GUNDUZ

    def ortam(self):
        return kanarya.Ortam(calistir=self.s.calistir, http=self.s.http, panel_dizin=PANEL_DIZIN, saat=lambda: SAAT, monotonik=self.s.monotonik)

    def tek(self, ad):
        """Yalnız bir denetim (maestro-kanarya --yalniz AD gibi) → sonuç satırı."""
        return kanarya.denetle(self.ortam(), {ad})[0]

    def tur(self):
        d = kr.json_oku(self.yol, {})

        def slack(yontem, yuk):
            if self.slack_kanca:
                self.slack_kanca(yontem, yuk)
            self.slack.append((yontem, yuk))
            return {"ok": True, "kanal": "D1", "ts": "1.%d" % len(self.slack)}

        def tel(b, m):
            self.tel.append(b)
            return True
        bl = kr.Bildirici(kr.kaynak_etiketi("Kanarya"), d.setdefault("bildirim", {}), slack=slack, telefon_gonder=tel, simdi=self.an, aralik=(23, 8))
        son = kanarya.calistir(self.ortam(), durum_yolu=self.yol, bildirici=bl, simdi=self.an, durum=d)
        self.an += 300
        return son

    def test_hepsi_gecer_ve_ayrintilar(self):
        son = self.tur()
        self.assertTrue(son["ok"], son)
        a = {x["ad"]: x for x in son["denetimler"]}
        self.assertEqual(list(a), [n for n, _ in kanarya.DENETIMLER])
        self.assertEqual(a["ajanlar"]["ayrinti"], "1/2 çevrimiçi (SENSEI)")
        self.assertEqual(a["hafiza"]["ayrinti"], "kayıt: 25 (özgün dosyalı: 0)")
        self.assertTrue(a["hizli_yol"]["ok"], a["hizli_yol"])
        self.assertEqual(a["hizli_yol"]["ayrinti"], "5/5 doğru")
        self.assertIn("panele bağlı", a["slack"]["ayrinti"])
        s3 = next(k for k in self.s.komutlar if k[0] == ayar.SECRET)
        self.assertIn("lsf", s3)
        self.assertNotIn("rcat", s3)
        self.assertEqual(s3[s3.index("--s3-endpoint") + 1], "https://s3.ornek.com")
        self.assertEqual(s3[-1], ":s3:ornek-maestro/hafiza/")
        self.assertNotIn("kapali", son)
        self.assertEqual(a["ortak"]["ayrinti"], "servis tamam · olay çekimi 40 sn önce (imleç 1234)")
        self.assertEqual(a["engine"]["ayrinti"], "3/4 ajan canlı durumlu (idle 2, running 1)")
        self.assertEqual(self.s.istekler.count(PANEL_SAGLIK), 1, "ortak, panelin bu turda okunan /saglik'ini kullanır (ikinci istek yok)")
        self.assertIn(ORTAK_SAGLIK, self.s.istekler)
        self.assertFalse([u for u in self.s.istekler if "olaylar" in u], "olaylar ucu çağrılmaz (Ortak orada teslim imlecini yazar)")
        d = kr.json_oku(self.yol)
        self.assertEqual(len(d["gecmis"]), 1)
        self.assertEqual(self.slack, [])

    def test_engine_yalniz_salt_okunur_alt_komut(self):
        """Yan etkisizlik: turda maestro-engine yalnız `ajanlar --json` ile çağrılır (ac, yorum, slack, beceri … asla)."""
        for _ in range(2):
            self.tur()
        engine = [k for k in self.s.komutlar if k[0] == "maestro-engine"]
        self.assertEqual(engine, [ENGINE_KOMUT, ENGINE_KOMUT])

    def test_kapali_kume_denetlenmez_eksik_kume_duser(self):
        ta.ayarla()                                                         # yalnız çekirdek: kümeler kapalı, SENSEI cihazı tanımsız
        son = self.tur()
        self.assertEqual([x["ad"] for x in son["denetimler"]], ["merkez", "ajanlar", "panel", "hafiza", "hizli_yol"])
        self.assertTrue(son["ok"], son)
        self.assertEqual(son["kapali"], ["engine", "ortak", "s3", "sensei_kip", "sensei_zaman", "slack"])
        self.assertIn("kapalı: engine, ortak", kanarya.metin(son))
        self.assertFalse([k for k in self.s.komutlar if k[0] == ayar.SECRET])
        ta.ayarla(**dict(AYAR, MAESTRO_S3_BUCKET=""))
        x = self.tek("s3")
        self.assertEqual((x["ok"], x["ayrinti"]), (False, "S3 depolama için eksik ayar: MAESTRO_S3_BUCKET"))

    def test_ortak_adres_ve_baslik(self):
        """Kanarya, panelin ve maestro-engine sarmalayıcısının kullandığı adrese açık User-Agent'la gider (kimlik başlığı yok)."""
        self.tek("ortak")
        i = self.s.istekler.index("https://ortak.ornek.com/saglik")
        self.assertEqual(self.s.basliklar[i], {"User-Agent": "maestro-kanarya/1"})
        self.assertEqual(self.s.sureler[i], ("https://ortak.ornek.com/saglik", 5.0))

    def test_engine_ortak_var_engine_yok(self):
        # Ortak Engine'e ulaşamayınca engine_ajanlar yine 0 döner, durumlar boş (engine.arac_ajanlar hatayı yutar)
        self.s.yanit["maestro-engine"] = (0, engine_ajanlar(None, None, None), "")
        x = self.tek("engine")
        self.assertEqual((x["ok"], x["ayrinti"]), (False, "Ortak yanıt verdi, Engine'den canlı durum gelmedi (3 ajan)"))
        self.s.yanit["maestro-engine"] = (1, "", "hata: servise ulaşılamadı: [Errno 111] Connection refused\n")
        x = self.tek("engine")
        self.assertFalse(x["ok"])
        self.assertTrue(x["ayrinti"].startswith("çıkış 1 hata: servise ulaşılamadı"), x)
        self.s.yanit["maestro-engine"] = (124, "", "zaman aşımı")
        self.assertEqual(self.tek("engine")["ayrinti"], "çıkış 124 zaman aşımı")
        self.s.yanit["maestro-engine"] = (0, "[VERİ] bozuk\n", "")
        self.assertFalse(self.tek("engine")["ok"])
        self.s.yanit["maestro-engine"] = (0, engine_ajanlar(), "")
        self.assertIn("(0 ajan)", self.tek("engine")["ayrinti"])

    def test_ortak_servis_dusuk(self):
        self.s.http_yanit[ORTAK_SAGLIK] = (0, None, "URLError")
        x = self.tek("ortak")
        self.assertEqual((x["ok"], x["ayrinti"]), (False, "servis: HTTP 0 URLError · olay çekimi 40 sn önce (imleç 1234)"))
        self.s.http_yanit[ORTAK_SAGLIK] = (503, {"durum": "hata"}, None)
        self.assertTrue(self.tek("ortak")["ayrinti"].startswith("servis: HTTP 503 hata · "))
        self.s.http_yanit[ORTAK_SAGLIK] = (200, None, "json_degil")       # Traefik / vekil sayfası
        self.assertFalse(self.tek("ortak")["ok"])

    def test_ortak_olay_cekimi_eski_ve_esik_ayari(self):
        self.s.panel_olay(yas_sn=900, son_hata="Ortak servise ulaşılamadı (ClientConnectorError)")
        x = self.tek("ortak")
        self.assertEqual((x["ok"], x["ayrinti"]), (False, "olay çekimi eski: 900 sn önce (eşik 300) · son hata: Ortak servise ulaşılamadı "
                                                         "(ClientConnectorError) · servis tamam"))
        ta.ayarla(MAESTRO_KANARYA_OLAY_SN="1200", **AYAR)
        self.assertTrue(self.tek("ortak")["ok"])
        for gecersiz in ("abc", "10", "-5"):                                 # geçersiz ya da 60'tan küçük: varsayılan 300
            ta.ayarla(MAESTRO_KANARYA_OLAY_SN=gecersiz, **AYAR)
            self.assertEqual(kanarya._olay_esik(), kanarya.OLAY_ESIK_SN, gecersiz)
        self.s.panel_olay(yas_sn=300)                                        # eşik dahil
        self.assertTrue(self.tek("ortak")["ok"])

    def test_ortak_yas_sn_saat_atlamasindan_etkilenmez_eski_panelde_son_basari(self):
        # duvar saati 2 saat ileri atladı: son_basari'ya göre 7240 sn, panelin monotonik yaşı 40 sn → yas_sn esas
        self.s.panel_olay(son_basari=int(SAAT) - 7240, yas_sn=40)
        x = self.tek("ortak")
        self.assertEqual((x["ok"], x["ayrinti"]), (True, "servis tamam · olay çekimi 40 sn önce (imleç 1234)"))
        self.s.http_yanit[PANEL_SAGLIK][1]["engine_olay"].pop("yas_sn")      # eski panel (yas_sn yok): son_basari'ya düşer
        x = self.tek("ortak")
        self.assertEqual((x["ok"], x["ayrinti"]), (False, "olay çekimi eski: 7240 sn önce (eşik 300) · servis tamam"))
        self.s.panel_olay(son_basari=int(SAAT) - 60)
        self.assertEqual(self.tek("ortak")["ayrinti"], "servis tamam · olay çekimi 60 sn önce (imleç 1234)")

    def test_ortak_panel_yeni_basladi_hic_basarisiz_eski_panel_panel_yok(self):
        p = self.s.http_yanit[PANEL_SAGLIK][1]
        self.s.panel_olay(son_basari=None, yas_sn=None)
        p["calisma_sn"] = 20
        x = self.tek("ortak")
        self.assertEqual((x["ok"], x["ayrinti"]), (True, "servis tamam · panel yeni başladı (20 sn), olay çekimi bekleniyor"))
        p["calisma_sn"] = 4000
        self.s.panel_olay(son_hata="bilinmeyen konsol ucu")
        x = self.tek("ortak")
        self.assertEqual((x["ok"], x["ayrinti"]), (False, "olay çekimi hiç başarılı olmadı (panel 4000 sn açık) · son hata: bilinmeyen konsol ucu "
                                                         "· servis tamam"))
        p.pop("engine_olay")
        x = self.tek("ortak")
        self.assertEqual((x["ok"], x["ayrinti"]), (False, "olay çekimi bilinmiyor: panel engine_olay vermiyor (eski panel?) · servis tamam"))
        self.s.http_yanit.pop(PANEL_SAGLIK)                                  # panel yanıt vermedi: (b) düşüş sayılmaz, panel denetimi yakalar
        x = self.tek("ortak")
        self.assertEqual((x["ok"], x["ayrinti"]), (True, "servis tamam · olay çekimi bilinmiyor (panel yanıt vermedi)"))
        self.s.http_yanit[ORTAK_SAGLIK] = (503, {"durum": "hata"}, None)    # (a) kötüyse yine düşer
        self.assertEqual(self.tek("ortak")["ayrinti"], "servis: HTTP 503 hata · olay çekimi bilinmiyor (panel yanıt vermedi)")

    def test_yalniz_ortak_paneli_bir_kez_kendisi_okur(self):
        x = self.tek("ortak")
        self.assertTrue(x["ok"], x)
        self.assertEqual(self.s.istekler, [ORTAK_SAGLIK, PANEL_SAGLIK])
        self.assertEqual(self.s.komutlar, [], "ortak denetimi komut (maestro-secret / Infisical) çalıştırmaz")

    def test_engine_uc_ardisik_dususte_var_olan_bildirim_ve_json(self):
        self.s.yanit["maestro-engine"] = (0, engine_ajanlar(None, None), "")
        for _ in range(3):
            self.assertFalse(self.tur()["ok"])
        self.assertEqual(len(self.slack), 1)
        self.assertIn("Engine bağlantısı", self.slack[0][1]["text"])
        self.assertIn("Engine'den canlı durum gelmedi", json.dumps(self.slack[0][1], ensure_ascii=False))
        self.assertEqual(kr.json_oku(self.yol)["ardisik"]["engine"], 3)
        c = io.StringIO()
        self.assertEqual(kanarya.ana(["durum", "--json", "--durum", self.yol], c), 0)
        son = json.loads(c.getvalue())["son"]
        self.assertEqual([x["ad"] for x in son["denetimler"]][-2:], ["ortak", "engine"])
        self.s.yanit["maestro-engine"] = (0, engine_ajanlar("idle"), "")
        self.assertTrue(self.tur()["ok"])
        self.assertEqual(self.slack[-1][0], "chat.update", "düzelince aynı mesaj yerinde güncellenir")

    # ------------------------------------------------------------------ yeniden deneme (Infisical / Ortak zinciri)

    def test_yeniden_deneme_hizli_dusus_ikinci_deneme_basarili(self):
        """Pi'den yeni bağlantı arada anında düşer: zincirden geçen denetim hızlı düşüşte bir kez daha dener, KALAN süreyle."""
        for ad, komut, sure in (("engine", "maestro-engine", 20), ("s3", ayar.SECRET, 40), ("hafiza", "maestro-hafiza", 40)):
            iyi = self.s.yanit[komut]
            self.s.yanit[komut] = [(1, "", "[infisical] fetch failed\n"), iyi]
            self.s.gecikme[komut] = 2.0
            self.s.sureler.clear()
            x = self.tek(ad)
            self.assertTrue(x["ok"], x)
            self.assertEqual([z for k, z in self.s.sureler if k == komut], [sure, sure - 2.0], "ikinci deneme kalan süreyle")
        self.s.http_yanit[ORTAK_SAGLIK] = [(0, None, "OSError"), (200, {"durum": "tamam"}, None)]     # EHOSTUNREACH: anında
        self.s.gecikme[ORTAK_SAGLIK] = 0.5
        self.s.sureler.clear()
        x = self.tek("ortak")
        self.assertTrue(x["ok"], x)
        self.assertEqual([z for k, z in self.s.sureler if k == ORTAK_SAGLIK], [5.0, 4.5])

    def test_yeniden_deneme_iki_deneme_de_duser_ve_zincir_disinda_yok(self):
        self.s.yanit["maestro-engine"] = (1, "", "[infisical] fetch failed\n")
        x = self.tek("engine")
        self.assertEqual((x["ok"], x["ayrinti"]), (False, "çıkış 1 [infisical] fetch failed"))
        self.assertEqual(self.s.komutlar.count(ENGINE_KOMUT), 2, "yalnız bir kez daha")
        self.s.http_yanit[ORTAK_SAGLIK] = (0, None, "OSError")
        self.assertFalse(self.tek("ortak")["ok"])
        self.assertEqual(self.s.istekler.count(ORTAK_SAGLIK), 2)
        for ad, komut in (("ajanlar", "maestro-ajan"), ("sensei_kip", "maestro-sensei-kip")):    # Infisical zincirinden geçmeyenler: aynen
            self.s.yanit[komut] = (1, "", "x")
            self.s.komutlar.clear()
            self.assertFalse(self.tek(ad)["ok"])
            self.assertEqual(len(self.s.komutlar), 1, ad)

    def test_zaman_asiminda_ve_yavas_dususte_yeniden_deneme_yok(self):
        iyi = self.s.yanit["maestro-engine"]
        self.s.yanit["maestro-engine"] = [(124, "", "zaman aşımı"), iyi]
        self.assertEqual(self.tek("engine")["ayrinti"], "çıkış 124 zaman aşımı")
        self.assertEqual(self.s.komutlar.count(ENGINE_KOMUT), 1, "zaman aşımı yeniden denenmez (torun süreçler yaşar)")
        iyi = self.s.yanit[ayar.SECRET]
        self.s.yanit[ayar.SECRET] = [(1, "", "[infisical] fetch failed\n"), iyi]
        self.s.gecikme[ayar.SECRET] = 12.0                               # 10 sn'den uzun süren düşüş bağlantı aksaması değil
        self.assertFalse(self.tek("s3")["ok"])
        self.assertEqual(sum(1 for k in self.s.komutlar if k[0] == ayar.SECRET), 1)
        self.s.http_yanit[ORTAK_SAGLIK] = [(0, None, "timeout"), (200, {"durum": "tamam"}, None)]
        self.s.gecikme[ORTAK_SAGLIK] = 5.0                                    # HTTP zaman aşımı: 5 sn'nin tamamı harcandı
        self.assertFalse(self.tek("ortak")["ok"])
        self.assertEqual(self.s.istekler.count(ORTAK_SAGLIK), 1)

    def test_http_yaniti_geldiyse_yeniden_deneme_yok(self):
        for yanit in ((503, {"durum": "hata"}, None), (404, None, "json_degil"), (200, None, "json_degil")):
            self.s.http_yanit[ORTAK_SAGLIK] = [yanit, (200, {"durum": "tamam"}, None)]
            self.s.istekler.clear()
            self.assertFalse(self.tek("ortak")["ok"], yanit)
            self.assertEqual(self.s.istekler.count(ORTAK_SAGLIK), 1, yanit)

    # ------------------------------------------------------------------ tur sonucu bildirimden önce yazılır

    def test_tur_sonucu_bildirimden_once_yazilir_bildirimde_olurse_sayac_kalir(self):
        self.s.yanit["maestro-engine"] = (0, engine_ajanlar(None), "")
        gorulen = []
        self.slack_kanca = lambda yontem, yuk: gorulen.append(kr.json_oku(self.yol))
        for _ in range(3):
            self.tur()
        self.assertEqual(len(gorulen), 1)
        self.assertEqual((gorulen[0]["ardisik"]["engine"], len(gorulen[0]["gecmis"])), (3, 3), "bildirim anında dosyada bu turun sonucu var")
        self.assertEqual(gorulen[0]["son"]["ts"], round(self.an - 300, 1))

        class Olduruldu(BaseException):                                     # systemd TimeoutStartSec doldu, süreç bildirim sırasında öldü
            pass

        def ol(yontem, yuk):
            raise Olduruldu()
        self.yol = os.path.join(self.d, "ikinci.json")
        self.slack.clear()
        self.tel.clear()
        self.slack_kanca = None
        for _ in range(2):
            self.tur()
        self.slack_kanca = ol
        with self.assertRaises(Olduruldu):
            self.tur()
        self.an += 300
        d = kr.json_oku(self.yol)
        self.assertEqual((d["ardisik"]["engine"], len(d["gecmis"])), (3, 3), "sayaç ve tur kaybolmadı")
        self.assertNotIn("denetim:engine", d.get("bildirim") or {})
        self.slack_kanca = None
        self.tur()
        self.assertEqual((len(self.slack), len(self.tel)), (1, 1), "sonraki tur alarmı bir kez verir")
        self.assertEqual(kr.json_oku(self.yol)["ardisik"]["engine"], 4)
        self.tur()
        self.assertEqual(len(self.slack), 1, "sürdükçe yeni bildirim yok")
        self.s.yanit["maestro-engine"] = (0, engine_ajanlar("idle"), "")
        self.tur()
        self.assertEqual((len(self.slack), self.slack[-1][0]), (2, "chat.update"), "düzelince tek güncelleme")

    def test_ikinci_bildirimde_olurse_ilk_alarmin_kaydi_dosyada(self):
        """Durum dosyası her alarm / düzeldi bildiriminden sonra da yazılır: tur süresi ikinci bildirimde dolarsa ilk alarm tekrarlanmaz."""
        self.s.yanit["maestro-sensei-kip"] = (74, "", "SENSEI çevrimdışı")       # DENETIMLER sırasında engine'den önce
        self.s.yanit["maestro-engine"] = (0, engine_ajanlar(None), "")
        for _ in range(2):
            self.tur()
        self.assertEqual(self.slack, [])

        def ikincide_ol():
            n = []

            def kanca(yontem, yuk):                                           # turun ikinci Slack bildiriminde süreç ölür (süre doldu)
                n.append(yontem)
                if len(n) >= 2:
                    raise SystemExit(1)
            return kanca

        def kesik_tur():
            with self.assertRaises(SystemExit):
                self.tur()
            self.an += 300
            return kr.json_oku(self.yol)

        self.s.http_yanit[ORTAK_SAGLIK] = (503, {"durum": "hata"}, None)    # 3. turdan başlar: 5. turda eşiğe varır
        self.slack_kanca = ikincide_ol()
        d = kesik_tur()                                                       # 3. tur: sensei_kip alarmı gider, engine alarmında ölür
        k = d["bildirim"]["denetim:sensei_kip"]
        self.assertEqual((k["slack"], k["telefon"]), ({"kanal": "D1", "ts": "1.1"}, "gonderildi"), "ilk alarmın kaydı dosyada")
        self.assertNotIn("denetim:engine", d["bildirim"])
        self.assertEqual((d["ardisik"]["sensei_kip"], d["ardisik"]["engine"]), (3, 3))
        self.slack_kanca = None
        self.tur()                                                            # 4. tur
        self.assertEqual(len(self.slack), 2, "ilk alarm yeniden gönderilmez, ikincisi bir kez gider")
        self.assertIn("SENSEI kip köprüsü", self.slack[0][1]["text"])
        self.assertIn("Engine bağlantısı", self.slack[1][1]["text"])
        self.assertEqual(len(self.tel), 2)

        self.s.yanit["maestro-sensei-kip"] = (0, '{"tamam":true}', "")
        self.slack_kanca = ikincide_ol()
        d = kesik_tur()                                                       # 5. tur: sensei_kip düzeldi gider, ortak alarmında ölür
        self.assertEqual(self.slack[-1][0], "chat.update")
        self.assertTrue(d["bildirim"]["denetim:sensei_kip"].get("cozuldu"), "düzeldi kaydı dosyada")
        self.assertNotIn("denetim:ortak", d["bildirim"])
        self.slack_kanca = None
        self.tur()                                                            # 6. tur: düzeldi tekrarlanmaz, ortak alarmı bir kez
        self.assertEqual([y for y, _ in self.slack], ["chat.postMessage", "chat.postMessage", "chat.update", "chat.postMessage"])
        self.assertIn("Ortak bağlantısı", self.slack[-1][1]["text"])
        self.assertEqual(len(self.tel), 4)                                    # sensei, engine, sensei düzeldi, ortak

    def test_uc_ardisik_dususte_tek_bildirim_duzelince_tek_duzeldi(self):
        self.s.yanit["maestro-sensei-kip"] = (74, "", "SENSEI çevrimdışı")
        for _ in range(2):
            self.assertFalse(self.tur()["ok"])
        self.assertEqual(self.slack, [])
        self.tur()
        self.assertEqual(len(self.slack), 1)
        self.assertIn("SENSEI kip köprüsü", self.slack[0][1]["text"])
        self.assertEqual(len(self.tel), 1)
        for _ in range(3):
            self.tur()
        self.assertEqual(len(self.slack), 1, "sürdükçe yeni bildirim yok")
        self.s.yanit["maestro-sensei-kip"] = (0, '{"tamam":true}', "")
        self.assertTrue(self.tur()["ok"])
        self.assertEqual(self.slack[-1][0], "chat.update")
        self.assertEqual(len(self.tel), 2)
        self.tur()
        self.assertEqual(len(self.slack), 2)

    def test_denetim_hatasi_otekileri_durdurmaz_panel_yoksa_slack_duser(self):
        self.s.yanit["maestro-hafiza"] = RuntimeError("patladı")
        self.s.http_yanit.pop("http://127.0.0.1:8081/saglik")
        son = self.tur()
        a = {x["ad"]: x for x in son["denetimler"]}
        self.assertEqual(a["hafiza"]["ayrinti"], "denetim hatası: RuntimeError")
        self.assertFalse(a["panel"]["ok"])
        self.assertFalse(a["slack"]["ok"])
        self.assertTrue(a["merkez"]["ok"])

    def test_slack_kopuk_gunlugu(self):
        self.s.yanit["sudo"] = (0, "05:22:11 baglandi\n06:00:00 baglanti koptu: x\n", "")
        a = {x["ad"]: x for x in self.tur()["denetimler"]}
        self.assertFalse(a["slack"]["ok"])

    # ------------------------------------------------------------------ tur bütçesi (TUR_BUTCE_SN)

    def test_olagan_tur_degismez_zaman_asimlari_ve_cikti_aynen(self):
        """Hepsi geçerken bütçe görünmez: her çağrı kendi zaman aşımını alır, satır / geçmiş biçimi ve metin aynen."""
        son = self.tur()
        self.assertEqual(self.s.sureler, [("http://127.0.0.1:8085/saglik", 5.0), ("maestro-ajan", 20), (PANEL_SAGLIK, 5.0), ("maestro-hafiza", 40),
                                          (ayar.SECRET, 40), ("maestro-sensei-kip", 20), ("maestro-sensei-zaman", 20), ("systemctl", 10),
                                          ("sudo", 15), (ORTAK_SAGLIK, 5.0), ("maestro-engine", 20)])
        self.assertEqual({tuple(sorted(x)) for x in son["denetimler"]}, {("ad", "ayrinti", "ok", "sure_ms")})
        self.assertEqual(sorted(kr.json_oku(self.yol)["gecmis"][-1]), ["dusen", "ok", "sure_ms", "ts"])
        self.assertNotIn("ardisik_atlanan", kr.json_oku(self.yol), "atlanan yoksa durum dosyası eskisiyle aynı")
        m = kanarya.metin(son).splitlines()
        self.assertRegex(m[0], r"^Kanarya · \S+ · HEPSİ GEÇTİ · \d+ ms$")
        self.assertEqual([s[:4] for s in m[1:]], ["  ✓ "] * len(kanarya.DENETIMLER))

    def test_butce_dolunca_kalanlar_atlanir_sayac_ve_bildirim_degismez(self):
        """Bir çağrı zaman aşımını aşıp (öldürülemeyen süreç gibi) bütçeyi bitirir: kalanlar çalıştırılmaz, "atlandı" kaydedilir; bütçeyi bitiren
        gerçek düşüş düşmüş sayılır, atlananlar ne geçer ne düşer (sahte alarm yok). Dış çağrısı olmayan hizli_yol bütçe bitse de koşar."""
        self.s.yanit["maestro-hafiza"] = (124, "", "zaman aşımı")
        self.s.gecikme["maestro-hafiza"] = 250.0
        for _ in range(4):
            son = self.tur()
        a = {x["ad"]: x for x in son["denetimler"]}
        self.assertEqual(list(a), [n for n, _ in kanarya.DENETIMLER], "atlananlar da sonuçta, sıra aynı")
        atlanan = [n for n, x in a.items() if x.get("atlandi")]
        self.assertEqual(atlanan, ["s3", "sensei_kip", "sensei_zaman", "slack", "ortak", "engine"])
        for n in atlanan:
            self.assertEqual((a[n]["ok"], a[n]["ayrinti"]), (False, "atlandı: tur süresi doldu"), n)
        self.assertEqual((a["hizli_yol"]["ok"], "atlandi" in a["hizli_yol"]), (True, False))
        self.assertEqual((a["hafiza"]["ok"], a["hafiza"]["ayrinti"], "atlandi" in a["hafiza"]), (False, "çıkış 124 zaman aşımı", False))
        self.assertFalse(son["ok"])
        cagrilan = {k[0] for k in self.s.komutlar} | set(self.s.istekler)
        for ad in (ayar.SECRET, "maestro-sensei-kip", "maestro-sensei-zaman", "systemctl", "sudo", ORTAK_SAGLIK, "maestro-engine"):
            self.assertNotIn(ad, cagrilan, "atlanan denetim çalıştırılmaz")
        d = kr.json_oku(self.yol)
        self.assertEqual((d["gecmis"][-1]["dusen"], d["gecmis"][-1]["atlanan"]), (["hafiza"], atlanan))
        self.assertEqual(d["ardisik"]["hafiza"], 4)
        self.assertEqual({n: d["ardisik"].get(n, 0) for n in atlanan}, dict.fromkeys(atlanan, 0), "atlanan düşüş sayılmaz")
        dusus = [y for _, y in self.slack if "düşüyor" in y["text"]]
        self.assertEqual(len(dusus), 1, "yalnız gerçek düşüşün alarmı (atlanma uyarıları ayrı: test_surekli_atlanan_…)")
        self.assertIn("Kanarya: Hafıza düşüyor", dusus[0]["text"])
        self.assertEqual(len(self.tel), 1, "telefon yalnız gerçek düşüşte")
        m = kanarya.metin(son).splitlines()
        self.assertTrue(m[0].endswith("· DÜŞEN VAR · 6 ATLANDI (tur süresi doldu) · %d ms" % son["sure_ms"]), m[0])
        self.assertTrue(m[-1].startswith("  – engine "), m[-1])
        c = io.StringIO()
        self.assertEqual(kanarya.ana(["durum", "--durum", self.yol], c), 0)
        self.assertIn("6 ATLANDI", c.getvalue())
        self.s.gecikme.pop("maestro-hafiza")                                 # takılma geçti: hepsi koşar, hafıza düzelir
        self.s.yanit["maestro-hafiza"] = Sahte().yanit["maestro-hafiza"]
        son = self.tur()
        self.assertTrue(son["ok"], son)
        self.assertNotIn("atlanan", kr.json_oku(self.yol)["gecmis"][-1])
        self.assertEqual(self.slack[-1][0], "chat.update")

    def test_atlanan_gercek_dususu_gizlemez_acik_alarm_acik_kalir(self):
        self.s.yanit["maestro-engine"] = (0, engine_ajanlar(None), "")      # engine gerçekten düşüyor
        for _ in range(2):
            self.tur()
        self.s.gecikme["maestro-hafiza"] = 250.0                            # bu turda bütçe hafızada biter: engine atlanır
        son = self.tur()
        self.assertTrue(son["denetimler"][-1].get("atlandi"), son["denetimler"][-1])
        self.assertEqual(kr.json_oku(self.yol)["ardisik"]["engine"], 2, "atlanan tur sayacı ne sıfırlar ne artırır")
        self.assertEqual(self.slack, [])
        self.s.gecikme.pop("maestro-hafiza")
        self.tur()
        self.assertEqual((kr.json_oku(self.yol)["ardisik"]["engine"], len(self.slack)), (3, 1), "üçüncü gerçek düşüşte alarm")
        self.s.gecikme["maestro-hafiza"] = 250.0
        self.s.yanit["maestro-engine"] = (0, engine_ajanlar("idle"), "")    # düzeldi ama bu tur atlanıyor: düzeldi gitmez
        self.tur()
        self.assertEqual(len(self.slack), 1)
        self.assertIsNone(kr.json_oku(self.yol)["bildirim"]["denetim:engine"].get("cozuldu"), "atlanan tur açık alarmı kapatmaz")
        self.s.gecikme.pop("maestro-hafiza")
        self.assertTrue(self.tur()["ok"])
        self.assertEqual((len(self.slack), self.slack[-1][0]), (2, "chat.update"), "gerçekten geçince tek düzeldi")

    def test_cagri_kalan_butceyi_asmaz_yarida_kalan_atlanir(self):
        """Tek tek denetimler de kalan bütçeyi aşmaz. Kırpılan çağrısıyla bütçe sonuna kadar sürüp düşen ya da bir sonraki çağrısına bütçe
        kalmayan denetim atlanır (yarıda); kırpılsa da geçen ya da bütçe bitmeden düşen denetim aynen."""
        def ajanlar(butce, yanit, gecikme):
            self.s.yanit["maestro-ajan"], self.s.gecikme["maestro-ajan"] = yanit, gecikme
            self.s.sureler.clear()
            x = kanarya.denetle(self.ortam(), {"ajanlar"}, butce=butce)[0]
            self.assertEqual(self.s.sureler, [("maestro-ajan", butce)], "zaman aşımı (20) kalan bütçeye kırpıldı")
            return x
        x = ajanlar(8.0, (124, "", "zaman aşımı"), 8.0)
        self.assertEqual((x["ok"], x.get("atlandi"), x["ayrinti"]), (False, True, "atlandı: tur süresi doldu (yarıda kesildi: çıkış 124 zaman aşımı)"))
        x = ajanlar(8.0, (1, "", "bozuk"), 0.5)                              # bütçe bitmeden düştü: gerçek düşüş
        self.assertEqual((x["ok"], x.get("atlandi"), x["ayrinti"]), (False, None, "çıkış 1 bozuk"))
        x = ajanlar(8.0, Sahte().yanit["maestro-ajan"], 7.5)                 # kırpıldı ama geçti
        self.assertEqual((x["ok"], x.get("atlandi")), (True, None))
        self.s.gecikme = {"systemctl": 10.0}                                 # slack: systemctl'den sonra journalctl'e 0,5 sn kalır
        self.s.komutlar.clear()
        x = {y["ad"]: y for y in kanarya.denetle(self.ortam(), {"panel", "slack"}, butce=10.5)}
        self.assertTrue(x["panel"]["ok"])
        self.assertEqual((x["slack"]["ok"], x["slack"]["ayrinti"]), (False, "atlandı: tur süresi doldu (yarıda kesildi)"))
        self.assertEqual([k[0] for k in self.s.komutlar], ["systemctl"], "bütçesiz kalan çağrı başlamaz")
        self.s.komutlar.clear()
        self.s.istekler.clear()
        den = kanarya.denetle(self.ortam(), butce=0.5)
        self.assertEqual({(y["ok"], y.get("atlandi"), y["ayrinti"]) for y in den if y["ad"] not in kanarya.BUTCESIZ},
                         {(False, True, "atlandı: tur süresi doldu")})
        self.assertEqual((self.s.komutlar, self.s.istekler), ([], []))

    def test_yeniden_denemeye_butce_yetmezse_ilk_gercek_sonuc_doner(self):
        """Ö1: hafıza bütçenin son anında 0,5 sn'de çıkış 1 verir; yeniden denemeye bütçe kalmaz → ilk (gerçek) sonuç: denetim DÜŞER."""
        self.s.yanit["maestro-hafiza"] = (1, "", "[infisical] fetch failed\n")
        self.s.gecikme["maestro-hafiza"] = 0.5
        x = kanarya.denetle(self.ortam(), {"hafiza"}, butce=1.25)[0]
        self.assertEqual((x["ok"], x.get("atlandi"), x["ayrinti"]), (False, None, "çıkış 1 [infisical] fetch failed"))
        self.assertEqual(self.s.sureler, [("maestro-hafiza", 1.25)], "yeniden deneme başlamadı (kalan 0,75 sn)")

    def test_kirpilan_cagriya_gercek_yanit_geldiyse_dusus_atlandi_olmaz(self):
        """Ö1: ortak'ın sağlık ucu kırpılmış çağrıda hızlı yanıt verir ama olay çekimi gerçekten eski → DÜŞER. Kırpılan çağrının KENDİSİ zaman
        aşımıyla biterse (HTTP 0) yarıda kesilmiş sayılır."""
        self.s.panel_olay(yas_sn=900)
        self.s.gecikme[ORTAK_SAGLIK] = 0.5
        x = {y["ad"]: y for y in kanarya.denetle(self.ortam(), {"panel", "ortak"}, butce=1.25)}
        self.assertEqual(self.s.sureler, [(PANEL_SAGLIK, 1.25), (ORTAK_SAGLIK, 1.25)], "ikisi de kalan bütçeye kırpıldı")
        self.assertEqual((x["ortak"]["ok"], x["ortak"].get("atlandi"), x["ortak"]["ayrinti"]),
                         (False, None, "olay çekimi eski: 900 sn önce (eşik 300) · servis tamam"))
        self.s.http_yanit[ORTAK_SAGLIK] = (0, None, "timeout")              # karşıt: kırpılan sağlık çağrısı bütçenin sonunda zaman aşımı
        self.s.gecikme[ORTAK_SAGLIK] = 1.25
        x = {y["ad"]: y for y in kanarya.denetle(self.ortam(), {"panel", "ortak"}, butce=1.25)}
        self.assertEqual((x["ortak"]["ok"], x["ortak"].get("atlandi")), (False, True))
        self.assertTrue(x["ortak"]["ayrinti"].startswith("atlandı: tur süresi doldu (yarıda kesildi: servis: HTTP 0 timeout"), x["ortak"])

    def test_hizli_yol_butceden_bagimsiz_kosar(self):
        """Ö5: hizli_yol dış çağrı yapmaz; bütçe bitmiş olsa da koşar (atlanmaz), ötekiler atlanır ve çağrı yapılmaz."""
        den = {x["ad"]: x for x in kanarya.denetle(self.ortam(), butce=0.5)}
        self.assertEqual((den["hizli_yol"]["ok"], den["hizli_yol"]["ayrinti"], "atlandi" in den["hizli_yol"]), (True, "5/5 doğru", False))
        self.assertEqual([n for n, x in den.items() if x.get("atlandi")], [n for n, _ in kanarya.DENETIMLER if n != "hizli_yol"])
        self.assertEqual((self.s.komutlar, self.s.istekler), ([], []))

    # ------------------------------------------------------------------ sürekli atlanan denetim (ardisik_atlanan)

    def test_surekli_atlanan_denetim_esikte_tek_uyari_yinelenmez_kosunca_sifirlanir(self):
        """Ş2: her tur GEÇEN bir denetim (ortak) bütçeyi bitirir, engine gerçekten düşükken hep atlanır. ESIK-1 turda uyarı yok; ESIK. turda ayrı
        anahtarla tek uyarı (telefon yok); sonra yinelenmez. Koşunca sayaç sıfırlanır; koşup DÜŞEN engine'in gerçek alarmı henüz yokken uyarı
        açık kalır (kapanış yok), yeniden ESIK tur atlanırsa yeni uyarı gitmez. Gerçek düşüş sayacı (ardisik) atlanan turlarda değişmez."""
        self.s.yanit["maestro-engine"] = (0, engine_ajanlar(None), "")       # engine gerçekten düşük
        self.s.gecikme[ORTAK_SAGLIK] = 200.0                                 # ortak geçer ama bütçeyi bitirir: engine her tur atlanır
        for i in range(kanarya.ESIK - 1):
            son = self.tur()
            self.assertEqual([x["ad"] for x in son["denetimler"] if x.get("atlandi")], ["engine"])
        d = kr.json_oku(self.yol)
        self.assertEqual((self.slack, d["ardisik_atlanan"], d["ardisik"].get("engine", 0)), ([], {"engine": kanarya.ESIK - 1}, 0))
        self.tur()                                                            # ESIK. tur
        self.assertEqual(len(self.slack), 1)
        self.assertEqual(self.slack[0][0], "chat.postMessage")
        self.assertIn("Engine bağlantısı 3 turdur denetlenemiyor (tur süresi yetmiyor)", json.dumps(self.slack[0][1], ensure_ascii=False))
        self.assertEqual(self.tel, [], "acil değil: telefon yok")
        d = kr.json_oku(self.yol)
        self.assertIn("atlama:engine", d["bildirim"])
        self.assertNotIn("denetim:engine", d["bildirim"], "gerçek düşüş alarmı değil")
        for _ in range(3):
            self.tur()
        d = kr.json_oku(self.yol)
        self.assertEqual((len(self.slack), d["ardisik_atlanan"]["engine"], d["ardisik"].get("engine", 0)), (1, kanarya.ESIK + 3, 0),
                         "eşiğin üstünde yinelenmez; gerçek düşüş sayacına dokunulmaz")
        self.s.gecikme.pop(ORTAK_SAGLIK)                                     # engine yeniden koşar (düşük)
        self.tur()
        d = kr.json_oku(self.yol)
        self.assertNotIn("ardisik_atlanan", d, "koşunca sıfırlanır")
        self.assertEqual(d["ardisik"]["engine"], 1)
        self.assertIsNone(d["bildirim"]["atlama:engine"].get("cozuldu"), "düştü, gerçek alarm yok: uyarı açık kalır")
        self.assertEqual(([y for y, _ in self.slack], self.tel), (["chat.postMessage"], []), "kapanış gitmez")
        self.s.gecikme[ORTAK_SAGLIK] = 200.0                                 # yeniden ESIK tur atlanır
        for _ in range(kanarya.ESIK):
            self.tur()
        self.assertEqual(kr.json_oku(self.yol)["ardisik_atlanan"]["engine"], kanarya.ESIK)
        self.assertEqual([y for y, _ in self.slack], ["chat.postMessage"], "uyarı hâlâ açık: yeni uyarı gitmez")
        self.assertEqual(kr.json_oku(self.yol)["ardisik"]["engine"], 1, "gerçek düşüş sayacı atlanan turlarda değişmedi")

    def _atlama_uyarisi_ac(self):
        """engine (düşük) ESIK tur atlanır: atlama:engine uyarısı açık (tek postMessage, ts 1.1, telefon yok); sonra engine yeniden koşar."""
        self.s.yanit["maestro-engine"] = (0, engine_ajanlar(None), "")
        self.s.gecikme[ORTAK_SAGLIK] = 200.0
        for _ in range(kanarya.ESIK):
            self.tur()
        self.assertEqual(([y for y, _ in self.slack], self.tel), (["chat.postMessage"], []))
        self.s.gecikme.pop(ORTAK_SAGLIK)

    def test_atlama_uyarisi_kosup_dusen_denetimde_gercek_alarm_yokken_acik_kalir(self):
        """Uyarı açıkken engine koşar ve DÜŞER (ardışık 1 < ESIK): kapanış gitmez ("düzeldi" izlenimi yok), uyarı açık kalır; atlama sayacı
        sıfırlanır, gerçek düşüş sayacı olağan artar."""
        self._atlama_uyarisi_ac()
        self.tur()
        d = kr.json_oku(self.yol)
        self.assertEqual(([y for y, _ in self.slack], self.tel), (["chat.postMessage"], []), "Slack çağrısı yok")
        self.assertIsNone(d["bildirim"]["atlama:engine"].get("cozuldu"))
        self.assertNotIn("denetim:engine", d["bildirim"])
        self.assertNotIn("ardisik_atlanan", d)
        self.assertEqual(d["ardisik"]["engine"], 1)

    def test_atlama_uyarisi_gercek_alarm_acilinca_ondan_sonra_devredilir(self):
        """Engine koşup düşmeyi sürdürür: ESIK-1 düşüşe dek Slack çağrısı yok; ESIK. düşüşte ÖNCE gerçek alarm (yeni mesaj, telefon), SONRA
        atlama uyarısı kendi mesajında kapanır; kapanış "düzeldi" / "yeniden geçiyor" demez, devri söyler. Sonraki turda yinelenmez."""
        self._atlama_uyarisi_ac()
        for _ in range(kanarya.ESIK - 1):
            self.tur()
        self.assertEqual(len(self.slack), 1)
        self.tur()
        d = kr.json_oku(self.yol)
        self.assertEqual(d["ardisik"]["engine"], kanarya.ESIK)
        self.assertEqual([y for y, _ in self.slack], ["chat.postMessage", "chat.postMessage", "chat.update"], "önce alarm, sonra kapanış")
        alarm, kapanis = self.slack[1][1], self.slack[2][1]
        self.assertIn("Kanarya: Engine bağlantısı düşüyor", alarm["text"])
        self.assertEqual(self.tel, ["Kanarya: Engine bağlantısı düşüyor"], "gerçek alarm telefonla (bugünkü gibi)")
        self.assertEqual(kapanis["ts"], "1.1", "atlama uyarısının kendi mesajı güncellenir")
        for yok in ("düzeldi", "yeniden geçiyor", "yeniden denetleniyor"):
            self.assertNotIn(yok, json.dumps(kapanis, ensure_ascii=False))
        self.assertIn("gerçek düşüş alarmına devredildi", kapanis["text"])
        self.assertTrue(d["bildirim"]["atlama:engine"].get("cozuldu"))
        self.assertIsNone(d["bildirim"]["denetim:engine"].get("cozuldu"))
        self.tur()
        self.assertEqual((len(self.slack), len(self.tel)), (3, 1), "devirden sonra yinelenmez")

    def test_atlama_uyarisi_onceden_acik_gercek_alarma_ilk_kosuda_devredilir(self):
        """Gerçek alarm zaten açıkken engine ESIK tur atlanır (uyarı), sonra koşup yine düşer: yeni alarm yok, uyarı o turda devredilir."""
        self.s.yanit["maestro-engine"] = (0, engine_ajanlar(None), "")
        for _ in range(kanarya.ESIK):
            self.tur()
        self.s.gecikme[ORTAK_SAGLIK] = 200.0
        for _ in range(kanarya.ESIK):
            self.tur()
        self.assertEqual(([y for y, _ in self.slack], len(self.tel)), (["chat.postMessage"] * 2, 1), "gerçek alarm + atlama uyarısı")
        self.s.gecikme.pop(ORTAK_SAGLIK)
        self.tur()
        self.assertEqual([y for y, _ in self.slack], ["chat.postMessage"] * 2 + ["chat.update"])
        self.assertEqual(self.slack[2][1]["ts"], "1.2")
        self.assertIn("gerçek düşüş alarmına devredildi", self.slack[2][1]["text"])
        self.assertEqual(len(self.tel), 1)

    def test_atlama_uyarisi_kosup_gecen_denetimde_tek_kapanis(self):
        """Uyarı açıkken engine koşar ve GEÇER: bugünkü gibi aynı mesajda tek kapanış (telefon yok). Kapandıktan sonra yeniden ESIK tur atlanırsa
        yeni uyarı (yeni mesaj)."""
        self._atlama_uyarisi_ac()
        self.s.yanit["maestro-engine"] = Sahte().yanit["maestro-engine"]
        self.assertTrue(self.tur()["ok"])
        d = kr.json_oku(self.yol)
        self.assertEqual(([y for y, _ in self.slack], self.tel), (["chat.postMessage", "chat.update"], []))
        self.assertEqual(self.slack[1][1]["ts"], "1.1")
        self.assertIn("Engine bağlantısı yeniden denetleniyor", self.slack[1][1]["text"])
        self.assertTrue(d["bildirim"]["atlama:engine"].get("cozuldu"))
        self.assertNotIn("denetim:engine", d["bildirim"])
        self.s.gecikme[ORTAK_SAGLIK] = 200.0
        for _ in range(kanarya.ESIK):
            self.tur()
        self.assertEqual([y for y, _ in self.slack], ["chat.postMessage", "chat.update", "chat.postMessage"], "yeniden bir uyarı (yeni mesaj)")

    def test_atlama_uyarisi_acikken_dusup_yeniden_atlanan_denetim_yeni_uyari_gondermez(self):
        """Uyarı açık + engine koştu ve düştü (alarm yok, uyarı açık kaldı) + sonraki turlar yine atlanır: sayaç ESIK'i geçse de yeni uyarı yok."""
        self._atlama_uyarisi_ac()
        self.tur()
        self.s.gecikme[ORTAK_SAGLIK] = 200.0
        for _ in range(kanarya.ESIK + 1):
            self.tur()
        d = kr.json_oku(self.yol)
        self.assertEqual(d["ardisik_atlanan"]["engine"], kanarya.ESIK + 1)
        self.assertEqual(([y for y, _ in self.slack], self.tel), (["chat.postMessage"], []), "açık uyarı varken yeni uyarı gitmez")
        self.assertIsNone(d["bildirim"]["atlama:engine"].get("cozuldu"))
        self.assertEqual(d["ardisik"]["engine"], 1)

    def test_eski_ya_da_bozuk_atlama_sayaci_bos_sayilir(self):
        """Ş2: eski durum dosyasında ardisik_atlanan yok (boş sözlük); bozuk değer sıfırdan sayılır. Gerçek düşüş sayacı aynen kalır."""
        kr.json_yaz(self.yol, {"gecmis": [{"ts": 1.0, "ok": False, "dusen": ["engine"], "sure_ms": 5}], "ardisik": {"engine": 2}, "bildirim": {}})
        self.s.gecikme[ORTAK_SAGLIK] = 200.0
        self.tur()
        d = kr.json_oku(self.yol)
        self.assertEqual((d["ardisik_atlanan"], d["ardisik"]["engine"]), ({"engine": 1}, 2))
        for bozuk in ([3], "x", {"engine": "x"}, {"engine": True}, {"engine": -4}):
            d["ardisik_atlanan"] = bozuk
            kr.json_yaz(self.yol, d)
            self.tur()
            d = kr.json_oku(self.yol)
            self.assertEqual(d["ardisik_atlanan"], {"engine": 1}, bozuk)
        self.assertEqual(self.slack, [])

    def test_gecmis_sinirli_ve_durum_komutu(self):
        d = {"gecmis": [{"ts": i, "ok": True, "dusen": []} for i in range(400)]}
        kr.json_yaz(self.yol, d)
        self.tur()
        self.assertEqual(len(kr.json_oku(self.yol)["gecmis"]), kanarya.GECMIS)
        c = io.StringIO()
        self.assertEqual(kanarya.ana(["durum", "--durum", self.yol], c), 0)
        self.assertIn("Geçmiş: 288 tur", c.getvalue())
        self.assertEqual(kanarya.ana(["durum", "--durum", os.path.join(self.d, "yok.json")], io.StringIO()), 1)


class EnKotu:
    """Sahte ortam: her çağrı zaman aşımının TAMAMINI harcar (asim > 0: üstüne asim sn daha; zaman aşımını aşan gerçek süre: DNS çözümü,
    urllib'in işlem başına zaman aşımı, öldürülemeyen süreç). senaryo: zaman_asimi (hepsi 124 / HTTP 0), yavas_basari (yanıt gelir ama son
    anda; en uzun dallar: slack'te systemctl + journalctl), hizli_sonra_asim (her çağrı önce hızlı düşer, yeniden denemesi zaman aşımına uğrar)."""

    def __init__(self, senaryo, asim=0.0):
        self.senaryo, self.s, self.m, self.gorulen, self.asim = senaryo, Sahte(), 0.0, set(), asim

    def monotonik(self):
        return self.m

    def _ilk_hizli(self, anahtar, z):
        if self.senaryo == "hizli_sonra_asim" and anahtar not in self.gorulen:
            self.gorulen.add(anahtar)
            self.m += min(kanarya.HIZLI_DUSUS_SN, z - 1) - 0.01
            return True
        self.m += z + self.asim
        return False

    def calistir(self, argv, z, girdi=None):
        if self._ilk_hizli(tuple(argv), z):
            return 1, "", "[infisical] fetch failed"
        return self.s.calistir(argv, z) if self.senaryo == "yavas_basari" else (124, "", "zaman aşımı")

    def http(self, url, z, basliklar=None):
        if self._ilk_hizli(url, z):
            return 0, None, "OSError"
        return self.s.http(url, z) if self.senaryo == "yavas_basari" else (0, None, "timeout")


class Butce(unittest.TestCase):
    """Süre bütçesi: denetimlerin en kötü toplamı (yeniden deneme dahil) ≤ TUR_BUTCE_SN ve TUR_BUTCE_SN + bir alarmın bildirimi <
    maestro-kanarya.service TimeoutStartSec (zamanlayıcı 300 sn). Değerler koddan ölçülür (sahte saat); bir zaman aşımı değişirse bu sınama
    bütçeyi yeniden hesaplatır. Zaman aşımını aşan çağrılarda tur bütçeyle sınırlanır (en çok son başlayan çağrının aşımı kadar taşar)."""
    BIRIM = os.path.join(BURA, "..", "systemd", "kullanici")

    def setUp(self):
        ta.yalit(self), ta.ayarla(**AYAR)

    def tur(self, senaryo, butce=kanarya.TUR_BUTCE_SN, asim=0.0):
        f = EnKotu(senaryo, asim)
        den = kanarya.denetle(kanarya.Ortam(calistir=f.calistir, http=f.http, panel_dizin=PANEL_DIZIN, saat=lambda: SAAT, monotonik=f.monotonik),
                              butce=butce)
        return f.m, den

    def tur_suresi(self, senaryo):
        sure, den = self.tur(senaryo)
        self.assertEqual([x["ad"] for x in den if x.get("atlandi")], [], "zaman aşımlarına uyan turda hiçbir denetim atlanmaz")
        return sure

    def birim(self, ad, anahtar):
        with open(os.path.join(self.BIRIM, ad), encoding="utf-8") as f:
            return re.search(r"^%s=(\S+)$" % anahtar, f.read(), re.M).group(1)

    def test_en_kotu_tur_ve_bir_alarm_birimin_suresine_sigar(self):
        s = {x: self.tur_suresi(x) for x in ("zaman_asimi", "yavas_basari", "hizli_sonra_asim")}
        # merkez 5 + ajanlar 20 + panel 5 + hafiza 40 + s3 40 + sensei_kip 20 + sensei_zaman 20 + slack 10+15 + hizli_yol 0 + ortak 5 + engine 20
        self.assertAlmostEqual(s["yavas_basari"], 200, delta=0.01)
        self.assertLessEqual(s["hizli_sonra_asim"], s["yavas_basari"], "yeniden deneme kendi zaman aşımının içinde kalır")
        en_kotu = max(s.values())
        self.assertLessEqual(en_kotu, kanarya.TUR_BUTCE_SN)
        sureler = []
        kr.slack_surec("chat.postMessage", {}, calistir=lambda argv, z, girdi=None: (sureler.append(z), (0, '{"ok": true}', ""))[1])
        kr.telefon("b", "m", calistir=lambda argv, z, girdi=None: (sureler.append(z), (0, "", ""))[1])
        bildirim = sum(sureler)
        self.assertEqual(bildirim, 85)                                      # Slack 45 + telefon 40
        sinir = int(self.birim("maestro-kanarya.service", "TimeoutStartSec"))
        self.assertEqual(sinir, 290)
        self.assertLess(kanarya.TUR_BUTCE_SN + bildirim, sinir)             # 200 + 85 = 285 < 290
        self.assertEqual(self.birim("maestro-kanarya.timer", "OnUnitActiveSec"), "5min")
        self.assertLess(sinir, 300)

    def test_hepsi_zaman_asimina_duserse_tur_butcede_biter(self):
        """Hepsi zaman aşımına düşer, bütçe toplamdan küçük (60 < 185): tur tam bütçede biter; bütçeyi geçen denetim yarıda, sonrakiler atlanır."""
        sure, den = self.tur("zaman_asimi", butce=60)
        self.assertAlmostEqual(sure, 60, delta=0.01)                         # merkez 5 + ajanlar 20 + panel 5 + hafiza 40→30 (kırpıldı)
        a = {x["ad"]: x for x in den}
        self.assertEqual([n for n, x in a.items() if not x["ok"] and not x.get("atlandi")], ["merkez", "ajanlar", "panel"])
        self.assertEqual(a["hafiza"]["ayrinti"], "atlandı: tur süresi doldu (yarıda kesildi: çıkış 124 zaman aşımı)")
        self.assertEqual([n for n, x in a.items() if x["ayrinti"] == "atlandı: tur süresi doldu"],
                         ["s3", "sensei_kip", "sensei_zaman", "slack", "ortak", "engine"])
        self.assertTrue(all(x.get("atlandi") for x in den[3:] if x["ad"] != "hizli_yol"))
        self.assertTrue(a["hizli_yol"]["ok"], "dış çağrısı olmayan hizli_yol bütçe bitse de koşar")

    def test_zaman_asimini_asan_cagrilarla_tur_butceyi_asmaz(self):
        """Her çağrı zaman aşımını 30 sn aşar: bütçesiz tur 185 + 10 × 30 = 485 sn sürerdi (birimin 290 sn'si içinde öldürülür, bildirim gitmez);
        bütçeyle en çok TUR_BUTCE_SN + bir aşım (son başlayan çağrı kalan bütçeye kırpılır, aşımı onun dışında)."""
        sure, den = self.tur("zaman_asimi", asim=30.0)
        self.assertLessEqual(sure, kanarya.TUR_BUTCE_SN + 30.0)
        a = {x["ad"]: x for x in den}
        self.assertEqual([n for n, x in a.items() if not x["ok"] and not x.get("atlandi")], ["merkez", "ajanlar", "panel", "hafiza"])
        self.assertEqual([n for n, x in a.items() if x.get("atlandi")], ["s3", "sensei_kip", "sensei_zaman", "slack", "ortak", "engine"])
        self.assertIn("yarıda kesildi", a["s3"]["ayrinti"])                 # 190. sn'de başladı, 10 sn'ye kırpıldı (zaman aşımıyla bitti)


class HttpBaslik(unittest.TestCase):
    def test_http_json_ek_baslik_var_olan_cagrilar_aynen(self):
        import http.server
        import threading
        gelen = []

        class Isleyici(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                gelen.append((self.headers.get("User-Agent"), self.headers.get("Accept")))
                govde = b'{"durum": "tamam"}'
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(govde)))
                self.end_headers()
                self.wfile.write(govde)

            def log_message(self, *a):
                pass
        s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Isleyici)
        threading.Thread(target=s.serve_forever, daemon=True).start()
        self.addCleanup(s.server_close)
        self.addCleanup(s.shutdown)
        url = "http://127.0.0.1:%d/saglik" % s.server_address[1]
        self.assertEqual(kr.http_json(url, 3.0, basliklar=kanarya.ORTAK_BASLIK), (200, {"durum": "tamam"}, None))
        self.assertEqual(kr.http_json(url, 3.0), (200, {"durum": "tamam"}, None))
        self.assertEqual(gelen[0], ("maestro-kanarya/1", "application/json"))
        self.assertTrue(gelen[1][0].startswith("Python-urllib/"), gelen)      # başlıksız çağrı (bekçi, merkez, panel) değişmedi
        self.assertEqual(gelen[1][1], "application/json")


if __name__ == "__main__":
    unittest.main()
