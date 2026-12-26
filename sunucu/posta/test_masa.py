# -*- coding: utf-8 -*-
"""Masa kuralları (sunucu/pi/panel/masa.py, Aşama 7.4): bağlantı sınıflaması, izin listeleri, onay kuralı (bütün
birleşimler), söz eşleme ve yankı (sayfayla ortak örnekler: masa_ornekleri.json), kart türü ve özeti, bağlantı durumu,
ajan başına ayar. Saf işlevler; ağ ve aiohttp kullanılmaz. Sayfadaki karşılıkların Node sınaması da buradan koşulur.

Çalıştırma:  python -m unittest test_masa -v   (sunucu/posta içinde)
"""
import hashlib
import itertools
import json
import os
import re
import shutil
import subprocess
import sys
import unittest

BURA = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BURA)
sys.path.insert(0, os.path.join(BURA, "..", "pi", "panel"))
import masa  # noqa: E402
import slack_onay  # noqa: E402
import slack_onizleme  # noqa: E402

ANAHTAR = "panel-yerel-anahtar-sinama-0123456789"
AJAN = "aj_0123456789ab"
with open(os.path.join(BURA, "masa_ornekleri.json"), encoding="utf-8") as _f:
    ORNEK = json.load(_f)


class Siniflama(unittest.TestCase):
    """Bütün birleşimler: anahtar × masa başlığı × oturum başlığı × tarayıcı/tünel başlıkları."""
    ANAHTARLAR = {"gecerli": ANAHTAR, "yanlis": "x" * len(ANAHTAR), "bos": "", "yok": None, "kisa_dogru": ANAHTAR[:8]}
    MASALAR = {"gecerli": AJAN, "buyuk_harf": "aj_0123456789AB", "kisa": "aj_0123", "uzun": AJAN + "0", "onsuz": "0123456789ab",
               "bos": "", "yok": None, "bosluklu": " " + AJAN}
    OTURUMLAR = {"yok": None, "gecerli": "1", "sifir": "0", "en_buyuk": "4294967295", "tasan": "4294967296", "harf": "1a", "eksi": "-1", "bos": ""}
    YABANCI = {"yok": {}, "origin": {"Origin": "http://127.0.0.1:1"}, "cf_ray": {"Cf-Ray": "abc-IST"},
               "jwt": {"Cf-Access-Jwt-Assertion": "eyJ.x.y"}, "cookie": {"Cookie": "maestro_masa=x"}, "xff": {"X-Forwarded-For": "1.2.3.4"}}

    @staticmethod
    def beklenen(anahtar, masa_d, oturum, yabanci):
        if masa_d is None and oturum is None:
            return "diger"
        if anahtar != ANAHTAR:
            return "red"
        if masa_d is None or masa_d != AJAN:
            return "red"
        if oturum is not None and not (oturum.isdigit() and len(oturum) <= 10 and int(oturum) <= 4294967295):
            return "red"
        return "red" if yabanci else "masa"

    def test_butun_birlesimler(self):
        n = 0
        for (an, a), (mn, m), (on, o), (yn, y) in itertools.product(self.ANAHTARLAR.items(), self.MASALAR.items(),
                                                                     self.OTURUMLAR.items(), self.YABANCI.items()):
            b = dict(y)
            if a is not None:
                b["X-Maestro-Yerel"] = a
            if m is not None:
                b["X-Maestro-Masa"] = m
            if o is not None:
                b["X-Maestro-Masa-Oturum"] = o
            sinif, kimlik, neden = masa.sinifla(b, ANAHTAR)
            with self.subTest(anahtar=an, masa=mn, oturum=on, yabanci=yn):
                self.assertEqual(sinif, self.beklenen(a, m, o, y))
                if sinif == "masa":
                    self.assertEqual(kimlik, masa.MasaKimligi(AJAN, int(o) if o is not None else None))
                    self.assertEqual(neden, "")
                elif sinif == "red":
                    self.assertIsNone(kimlik)
                    self.assertIn(neden, masa.RED_NEDENI)
            n += 1
        self.assertEqual(n, 5 * 8 * 8 * 6)

    def test_sahte_baslik_anahtarsiz_reddedilir_neden_anahtarsiz(self):
        for anahtar in (None, "", "yanlis-anahtar-0123456789", ANAHTAR + " "):
            b = {"X-Maestro-Masa": AJAN}
            if anahtar is not None:
                b["X-Maestro-Yerel"] = anahtar
            self.assertEqual(masa.sinifla(b, ANAHTAR), ("red", None, "anahtarsiz"))

    def test_panel_anahtari_bos_ya_da_kisaysa_hic_kimse_masa_olamaz(self):
        for panel_anahtari in ("", "kisa", None):
            self.assertEqual(masa.sinifla({"X-Maestro-Masa": AJAN, "X-Maestro-Yerel": panel_anahtari or ""}, panel_anahtari)[0], "red")

    def test_anahtar_islevi_yalniz_masa_basligi_varsa_cagrilir(self):
        cagri = []

        def anahtar():
            cagri.append(1)
            return ANAHTAR
        self.assertEqual(masa.sinifla({"X-Maestro-Yerel": ANAHTAR}, anahtar), ("diger", None, ""))
        self.assertEqual(cagri, [])
        self.assertEqual(masa.sinifla({"X-Maestro-Yerel": ANAHTAR, "X-Maestro-Masa": AJAN}, anahtar)[0], "masa")
        self.assertEqual(cagri, [1])

    def test_yinelenen_baslik_ve_buyuk_kucuk_harf(self):
        from multidict import CIMultiDict
        b = CIMultiDict([("x-maestro-yerel", ANAHTAR), ("X-MAESTRO-MASA", AJAN)])
        self.assertEqual(masa.sinifla(b, ANAHTAR)[0], "masa")
        b.add("X-Maestro-Masa", "aj_bbbbbbbbbbbb")
        self.assertEqual(masa.sinifla(b, ANAHTAR), ("red", None, "yinelenen"))
        b = CIMultiDict([("X-Maestro-Yerel", ANAHTAR), ("X-Maestro-Yerel", ANAHTAR), ("X-Maestro-Masa", AJAN)])
        self.assertEqual(masa.sinifla(b, ANAHTAR), ("red", None, "anahtarsiz"))
        self.assertEqual(masa.kimlik_gunluk({"X-Maestro-Masa": "kotu"}), "biçimsiz")
        self.assertEqual(masa.kimlik_gunluk({"X-Maestro-Masa": AJAN}), AJAN)


class IzinListeleri(unittest.TestCase):
    IZINLI = [("GET", "/"), ("HEAD", "/"), ("GET", "/app.js"), ("GET", "/konsol.js"), ("GET", "/pencere.js"), ("GET", "/posta.js"),
              ("GET", "/ag.js"), ("GET", "/three.module.min.js"), ("GET", "/vad/ort.wasm.min.js"), ("GET", "/vad/silero_vad_v5.onnx"),
              ("HEAD", "/vad/bundle.min.js"), ("GET", "/pwa/ikon-192.png"), ("GET", "/api/durum"), ("POST", "/api/stt-token"),
              ("GET", "/ws"), ("GET", "/masa/ayar"), ("HEAD", "/masa/ayar")]
    YASAK = [("POST", "/api/mcp"), ("POST", "/api/onay"), ("GET", "/api/onay-slack/akis"), ("POST", "/api/onay-slack/karar"),
             ("POST", "/api/posta/yayinla"), ("POST", "/api/posta/onay"), ("POST", "/api/posta/kapat"), ("POST", "/api/posta/yenile"),
             ("GET", "/api/ag/ajanlar"), ("POST", "/api/ag/kod"), ("POST", "/api/ag/iptal"), ("POST", "/api/ag/kaldir"), ("POST", "/api/masa/ayar"),
             ("GET", "/api/ayar"), ("GET", "/sw.js"), ("GET", "/api/push-anahtar"), ("POST", "/api/push-abone"), ("POST", "/api/push-dene"),
             ("POST", "/api/pencere"), ("POST", "/api/pencere-kapat"), ("POST", "/api/bildir"), ("POST", "/api/yukle"),
             ("GET", "/gelen/x.png"), ("GET", "/paylas/" + "a" * 32 + ".png"), ("GET", "/terminal/"), ("POST", "/"),
             ("POST", "/api/durum"), ("GET", "/api/stt-token"), ("POST", "/ws"), ("POST", "/masa/ayar"), ("DELETE", "/masa/ayar"),
             ("GET", "/vad/"), ("GET", "/vad/a/b.js"), ("GET", "/vad/../panel.py"), ("GET", "/vad/.gizli"), ("GET", "//ws"),
             ("GET", "/masa/ayar/"), ("GET", "/masa/baska"), ("GET", "/ws/"), ("GET", "/konsol.js/"), ("GET", "/api/durum%2f")]

    def test_http(self):
        for yontem, yol in self.IZINLI:
            with self.subTest(yontem=yontem, yol=yol):
                self.assertTrue(masa.http_izinli(yontem, yol, yol))
        for yontem, yol in self.YASAK:
            with self.subTest(yontem=yontem, yol=yol):
                self.assertFalse(masa.http_izinli(yontem, yol, yol))

    def test_kodlanmis_yol_reddedilir(self):
        self.assertFalse(masa.http_izinli("GET", "/vad/%2e%2e%2fpanel.py", "/vad/../panel.py"))
        self.assertFalse(masa.http_izinli("GET", "/konsol%2Ejs", "/konsol.js"))
        self.assertFalse(masa.http_izinli("GET", "/" + "a" * 300, None))

    def test_websocket_gelen(self):
        for t in ("kullanici", "onay_yanit", "kes", "gorunur", "masa_merhaba", "masa_tts", "masa_kapat", "masa_soyle", "masa_mik"):
            self.assertTrue(masa.gelen_izinli(t), t)
        for t in ("oto_onay", "model", "sifirla", "uyan_ses", "onay", "ses", "posta_onay", "ag_kod", "pencere_kapat", "masa_ayar",
                  "masa_kamera", "masa_birak", "masa_soylendi", "masa_etkinlik", "masa_isaret",
                  "", None, 3, ["kullanici"], "KULLANICI", "kullanici "):
            self.assertFalse(masa.gelen_izinli(t), repr(t))

    def test_giden_suzgec(self):
        kart = lambda o: {"t": "onay", "id": o["id"], "masa": {"tur": "siradan"}}  # noqa: E731
        posta = lambda o: {"t": "masa_posta", "tid": o.get("tid") or o["p"]["tid"]}  # noqa: E731
        gecen = ["kullanici", "delta", "dusunuyor", "kendiliginden", "bitti", "ara_soz", "hata", "sistem", "ses", "onay_sonuc", "oto",
                 "sifirlandi", "masa_karsilama", "masa_durum"]
        for t in gecen:
            self.assertIsNotNone(masa.olay_suz({"t": t, "metin": "x"}, kart, posta), t)
        for t in ("pencere_ac", "pencere_kapat", "pencereler", "ag_liste", "ag_olay", "kullanim", "model", "erisim", "sistem_mesaj",
                  "arac", "arac_sonuc", "ajan_metin", "gorev", "posta_liste", "uyan_sonuc", "onay_red", "oto_red", "bilinmeyen", None):
            self.assertIsNone(masa.olay_suz({"t": t}, kart, posta), t)
        self.assertEqual(masa.olay_suz({"t": "gecmis", "olaylar": [{"t": "asistan", "metin": "gizli"}], "mesgul": True}),
                         {"t": "gecmis", "olaylar": [], "mesgul": True})
        self.assertEqual(masa.olay_suz({"t": "kullanici", "metin": "a", "ekler": ["gelen/x.png"]}), {"t": "kullanici", "metin": "a"})
        self.assertEqual(masa.olay_suz({"t": "onay", "id": "r1"}, kart, posta)["masa"], {"tur": "siradan"})
        self.assertIsNone(masa.olay_suz({"t": "onay", "id": "r1", "oto": True}, kart, posta), "otomatik onaylanan kart masaya gitmez")
        self.assertIsNone(masa.olay_suz({"t": "onay", "id": "r1"}), "kart işlevi yoksa onay gitmez")
        self.assertEqual(masa.olay_suz({"t": "posta_ac", "p": {"tid": "t_0123456789", "html": "<b>"}}, kart, posta)["t"], "masa_posta")
        self.assertIsNone(masa.olay_suz("metin"))


class KartTuruVeOzet(unittest.TestCase):
    def test_tur(self):
        self.assertEqual(masa.kart_turu("Bash", "ls -la", False), "siradan")
        self.assertEqual(masa.kart_turu("Bash", "maestro-mail taslak sahip@ornek.com --kime a@b.c", False), "siradan")
        self.assertEqual(masa.kart_turu("Bash", "maestro-ajan kod", True), "her_zaman")
        self.assertEqual(masa.kart_turu("Bash", "curl -X POST https://graph.microsoft.com/v1.0/users/x/sendMail", True), "her_zaman")
        for arac, komut in [("MCP · Gmail__send_message", "{}"), ("MCP · claude_ai_Gmail__reply", "{}"), ("Bash", "sendmail a@b.c < x"),
                            ("Bash", "echo x | mail -s konu a@b.c"), ("Bash", "swaks --to a@b.c"), ("Bash", "python3 -c 'import smtplib'"),
                            ("Bash", "curl https://graph.microsoft.com/v1.0/me/sendMail"), ("MCP · Resend__send-email", "{}"),
                            ("MCP · Outlook__forward", "{}"), ("Bash", "msmtp a@b.c")]:
            with self.subTest(arac=arac, komut=komut):
                self.assertEqual(masa.kart_turu(arac, komut, False), "posta")

    def test_ozet_posta_ile_ayni_yontem_ve_icerige_bagli(self):
        girdi = {"command": "ls -la", "description": "listele"}
        beklenen = hashlib.sha256(json.dumps({"id": "r1", "arac": "Bash", "komut": "ls -la", "girdi": girdi}, ensure_ascii=False,
                                             sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
        oz = masa.kart_ozeti("r1", "Bash", "ls -la", girdi)
        self.assertEqual(oz, beklenen)
        self.assertEqual(oz, masa.kart_ozeti("r1", "Bash", "ls -la", dict(reversed(list(girdi.items())))), "anahtar sırası önemsiz")
        for degisen in [("r2", "Bash", "ls -la", girdi), ("r1", "Write", "ls -la", girdi), ("r1", "Bash", "ls -lah", girdi),
                        ("r1", "Bash", "ls -la", dict(girdi, cwd="/"))]:
            self.assertNotEqual(masa.kart_ozeti(*degisen), oz, degisen)
        self.assertTrue(masa.ozet_uyusuyor(oz, oz))
        self.assertFalse(masa.ozet_uyusuyor(oz.upper(), oz))
        self.assertFalse(masa.ozet_uyusuyor(None, oz))
        self.assertFalse(masa.ozet_uyusuyor("", ""))


class Soz(unittest.TestCase):
    def test_duzleme_ortak_ornekler(self):
        for girdi, beklenen in ORNEK["duzle"]:
            with self.subTest(girdi=girdi):
                self.assertEqual(masa.soz_duzle(girdi), beklenen)

    def test_sozluk_ornekleri(self):
        self.assertEqual(tuple(ORNEK["sozluk"]), masa.VARSAYILAN_ONAY_SOZLERI, "örnek sözlük varsayılanla aynı olmalı")
        for s in ORNEK["kabul"]:
            with self.subTest(kabul=s):
                self.assertTrue(masa.soz_eslesir(s, ORNEK["sozluk"]))
        for s in ORNEK["ret"]:
            with self.subTest(ret=s):
                self.assertFalse(masa.soz_eslesir(s, ORNEK["sozluk"]))

    def test_ozel_durumlar(self):
        self.assertFalse(masa.soz_eslesir("onaylamıyorum", masa.VARSAYILAN_ONAY_SOZLERI), "olumsuz ek")
        self.assertFalse(masa.soz_eslesir("onayla lütfen", masa.VARSAYILAN_ONAY_SOZLERI), "fazla sözcük")
        self.assertTrue(masa.soz_eslesir("ONAYLIYORUM", masa.VARSAYILAN_ONAY_SOZLERI), "büyük I → ı")
        self.assertTrue(masa.soz_eslesir("Onaylıyorum.", masa.VARSAYILAN_ONAY_SOZLERI), "noktalama")
        self.assertFalse(masa.soz_eslesir(None, masa.VARSAYILAN_ONAY_SOZLERI))
        self.assertFalse(masa.soz_eslesir("onayla", ()), "boş sözlük")
        self.assertFalse(masa.soz_eslesir("", ("",)), "boş söz boş girdiyle eşleşmez")
        self.assertTrue(masa.soz_eslesir("Masayı kapat!", masa.VARSAYILAN_KAPAT_SOZLERI))
        self.assertTrue(masa.soz_iceriyor("Bunu onaylıyorum, tamam", masa.VARSAYILAN_ONAY_SOZLERI))
        self.assertFalse(masa.soz_iceriyor("onaylamıyorum", masa.VARSAYILAN_ONAY_SOZLERI))
        self.assertFalse(masa.soz_iceriyor("Onayınızı bekleyen bir iş var.", masa.VARSAYILAN_ONAY_SOZLERI))

    def test_sozluk_ayari(self):
        v = masa.VARSAYILAN_ONAY_SOZLERI
        self.assertEqual(masa.sozluk_coz("tamam onayla | evet", v), ("tamam onayla", "evet"))
        for kotu in (None, "", "  ", "|||", "a|" + "b" * 41, "|".join(["x%d" % i for i in range(13)]), "geçerli|...", 5):
            self.assertEqual(masa.sozluk_coz(kotu, v), v, repr(kotu))


class YerelSozler(unittest.TestCase):
    """Aşama 8.3 (sahibin 2026-11-30 kararı): "bilgisayarı bırak" ve "kamera ile kontrolü aç/kapat" yerelde işlenir, Maestro'ya
    gitmez. Tek kaynak masa.VARSAYILAN_KOMUT_SOZLERI; sayfa (konsol.js) aynı örneklerle sınanır (masa_ornekleri.json "komut")."""
    O = ORNEK["komut"]

    def test_tek_kaynak_ornekle_ayni(self):
        self.assertEqual({k: tuple(v) for k, v in self.O["sozler"].items()}, masa.VARSAYILAN_KOMUT_SOZLERI)
        self.assertEqual(tuple(self.O["kapat_sozluk"]), masa.VARSAYILAN_KAPAT_SOZLERI)
        self.assertEqual(set(masa.KOMUT_AYARLARI), set(masa.VARSAYILAN_KOMUT_SOZLERI))
        for ad, l in masa.VARSAYILAN_KOMUT_SOZLERI.items():
            # 2026-12-02 akşam: varsayılanlar nesne × fiil üretilmiş kümedir; 12 girdi sınırı yalnız ops.env içindir
            self.assertEqual(len(set(l)), len(l), ad)
            self.assertEqual(masa.sozluk_coz(None, l), l)

    def test_duzleme_ortak_ornekler(self):
        for girdi, beklenen in self.O["duzle"]:
            with self.subTest(girdi=girdi):
                self.assertEqual(masa.komut_duzle(girdi), beklenen)

    def test_kabul_ve_ret(self):
        k = masa.VARSAYILAN_KOMUT_SOZLERI
        for soz, ad in self.O["kabul"]:
            with self.subTest(kabul=soz):
                self.assertEqual(masa.komut_bul(soz, k), ad)
        for soz in self.O["ret"]:
            with self.subTest(ret=soz):
                self.assertIsNone(masa.komut_bul(soz, k))
        for soz in self.O["kapat_kabul"]:
            self.assertTrue(masa.komut_eslesir(soz, masa.VARSAYILAN_KAPAT_SOZLERI), soz)
        for soz in self.O["kapat_ret"]:
            self.assertFalse(masa.komut_eslesir(soz, masa.VARSAYILAN_KAPAT_SOZLERI), soz)

    def test_yerel_sozler_birbirine_ve_onay_sozlerine_karismaz(self):
        hepsi = [(ad, masa.komut_duzle(x)) for ad, l in masa.VARSAYILAN_KOMUT_SOZLERI.items() for x in l]
        self.assertEqual(len({d for _, d in hepsi}), len(hepsi), "aynı söz iki komutta olmamalı")
        for _, d in hepsi:
            for s in itertools.chain(masa.VARSAYILAN_ONAY_SOZLERI, masa.VARSAYILAN_RET_SOZLERI, masa.VARSAYILAN_KAPAT_SOZLERI):
                self.assertNotEqual(d, masa.komut_duzle(s))

    def test_ayar_ve_bozuk_liste(self):
        al = {"MAESTRO_MASA_BIRAK_SOZLERI": "bırak artık|işi bırak", "MAESTRO_MASA_KAMERA_AC_SOZLERI": "|".join("x%d" % i for i in range(13))}.get
        k = masa.komutlar_coz(lambda a: al(a, ""))
        self.assertEqual(k["birak"], ("bırak artık", "işi bırak"))
        self.assertEqual(k["kamera_ac"], masa.VARSAYILAN_KOMUT_SOZLERI["kamera_ac"], "13 girdi: varsayılana döner")
        self.assertEqual(masa.komut_bul("Maestro, işi bırak", k), "birak")
        self.assertIsNone(masa.komut_bul("bilgisayarı bırak", k), "ayar varsayılanın yerine geçer")
        self.assertIsNone(masa.komut_bul("bilgisayarı bırak", {}))

    def test_sabit_sozler(self):
        sozlukler = (masa.VARSAYILAN_ONAY_SOZLERI, masa.VARSAYILAN_RET_SOZLERI, masa.VARSAYILAN_KAPAT_SOZLERI) + \
            tuple(masa.VARSAYILAN_KOMUT_SOZLERI.values())
        self.assertEqual(masa.soyle_metni("veda", "", sozlukler), "Kontrol sizde, efendim.")
        self.assertEqual(masa.soyle_metni("veda", "  Görüşmek   üzere patron. ", sozlukler), "Görüşmek üzere patron.")
        self.assertEqual(masa.soyle_metni("veda", "Bilgisayarı bırak", sozlukler), "", "veda bir yerel söz söyleyemez")
        self.assertEqual(masa.soyle_metni("veda", "Onaylıyorum patron", sozlukler), "", "veda bir onay sözü söyleyemez")
        self.assertEqual(masa.veda_coz("x" * 121), masa.VARSAYILAN_VEDA)
        for kod in masa.SABIT_SOZLER:
            m = masa.soyle_metni(kod, sozlukler=sozlukler)
            self.assertTrue(m, kod)
            for s in itertools.chain(*sozlukler):
                self.assertFalse(masa.soz_iceriyor(m, [s]), (kod, s))
        self.assertIn("bu sürümde yok", masa.soyle_metni("kamera_yok"))
        for kotu in ("", "baska", None, ["veda"], {"kod": "veda"}, "VEDA"):
            self.assertEqual(masa.soyle_metni(kotu), "", repr(kotu))
        self.assertEqual(set(masa.SOYLE_KODLARI), {"veda", "kamera_yok", "kamera_hazirlaniyor", "kamera_acildi", "kamera_kapandi", "kamera_hata",
                                                   "kamera_izin_yok"})
        self.assertEqual(masa.soyle_metni("kamera_acildi"), "Kamera açık. Açık avucunuzu gösterin.")
        self.assertEqual(set(masa.KOMUT_SIRASI), set(masa.VARSAYILAN_KOMUT_SOZLERI))

    def test_sabit_soz_dakikalik_sinir(self):
        an = [0.0]
        b = masa.MasaBaglanti(masa.MasaKimligi(AJAN, 1), simdi=lambda: an[0])
        self.assertTrue(all(b.soyle_izinli() for _ in range(masa.SOYLE_DAKIKADA)))
        self.assertFalse(b.soyle_izinli())
        an[0] = 61.0
        self.assertTrue(b.soyle_izinli())


class Yanki(unittest.TestCase):
    def test_ortak_ornekler(self):
        for o in ORNEK["yanki"]:
            with self.subTest(o["not"]):
                self.assertEqual(masa.yanki_var(o["bas"], o["bit"], [tuple(a) for a in o["araliklar"]], ORNEK["kuyruk"]), o["sonuc"])
        self.assertEqual(ORNEK["kuyruk"], masa.YANKI_KUYRUK_MS)

    def test_baglanti_kaydi(self):
        m = masa.MasaBaglanti(masa.MasaKimligi(AJAN, 1))
        self.assertFalse(m.yanki(100, 200), "ses çalmadıysa yankı yok")
        self.assertTrue(m.tts_bildir("basladi", 1000))
        self.assertTrue(m.yanki(5000, 5100), "bitişi bildirilmemiş çalma sonsuz sayılır")
        self.assertTrue(m.tts_bildir("bitti", 3000))
        self.assertTrue(m.yanki(3500, 3600), "kuyrukta")
        self.assertFalse(m.yanki(3900, 4200), "kuyruktan sonra")
        for kotu in (("baska", 1), ("basladi", -1), ("basladi", float("nan")), ("bitti", "3"), ("basladi", True), ("basladi", None)):
            self.assertFalse(m.tts_bildir(*kotu), kotu)
        self.assertTrue(m.tts_bildir("bitti", 3100), "açık aralık yokken bitti: yok sayılır ama geçerli")
        self.assertEqual([list(x) for x in m.tts], [[1000, 3000]])
        m.tts_bildir("basladi", 6000)
        m.tts_bildir("basladi", 6500)                                   # bitti kaçtı: önceki kapanır
        m.tts_bildir("bitti", 6400)                                     # geriye giden saat: başlangıçtan önceye kapanmaz
        self.assertEqual([list(x) for x in m.tts], [[1000, 3000], [6000, 6500], [6500, 6500]])
        for i in range(100):
            m.tts_bildir("basladi", 10000 + i)
        self.assertEqual(len(m.tts), masa.EN_COK_ARALIK)


class OnayKurali(unittest.TestCase):
    """Kural tablosu bütün girdilerin bütün birleşimleriyle; beklenen sonuç tablodan bağımsız yazılmış bir kahinle bulunur.
    Tablo sahibin 2026-11-30 kararıdır: posta gönderimi masadan sesle ve elle (önlemlerle), "her zaman sor" hiç."""
    TABLO = {("siradan", "ses"): True, ("siradan", "el"): True, ("posta", "ses"): True, ("posta", "el"): True,
             ("her_zaman", "ses"): False, ("her_zaman", "el"): False}
    ALAN = {"karar": ("izin", "ret", "", "belki"), "kaynak": ("ses", "el", "?"), "tur": ("siradan", "posta", "her_zaman", "bilinmeyen"),
            "bekliyor": (True, False), "baglanti_acik": (True, False), "ozet_uyusuyor": (True, False), "yanitlandi": (True, False),
            "gosterim_sn": (None, 0.2, 1.5, 5.0), "seslendirildi": (True, False), "soz_gecerli": (True, False), "yanki": (True, False),
            "posta_acik": (True, False), "okuma_tam": (True, False), "duyuru_hazir": (True, False), "kota_var": (True, False),
            "cihaz_izinli": (True, False)}

    def kahin(self, i):
        if not (i.baglanti_acik and i.bekliyor):
            return False
        if i.karar == "ret":
            return True                                         # reddetmek her yoldan serbest
        if i.karar != "izin" or not i.cihaz_izinli or not self.TABLO.get((i.tur, i.kaynak), False):
            return False
        posta = i.tur == "posta"
        if posta and not i.posta_acik:                          # kapatma anahtarı: 7.4 davranışı
            return False
        if not i.ozet_uyusuyor or i.yanitlandi or i.gosterim_sn is None:
            return False
        if i.kaynak == "el":
            tamam = i.gosterim_sn >= (2.0 if posta else 1.0)    # varsayılan bekleme: posta 2,0 sn, öbürü 1,0 sn
        else:
            tamam = i.seslendirildi and i.soz_gecerli and not i.yanki and (i.okuma_tam or not posta)
        return tamam and (not posta or (i.duyuru_hazir and i.kota_var))

    def test_butun_birlesimler(self):
        self.assertEqual((masa.EL_EN_AZ_SN, masa.POSTA_EL_EN_AZ_SN), (1.0, 2.0), "kahin varsayılan beklemeleri bilir")
        adlar = list(self.ALAN)
        sayac = {True: 0, False: 0}
        for degerler in itertools.product(*self.ALAN.values()):
            i = masa.OnayIstegi(**dict(zip(adlar, degerler)))
            kabul, neden = masa.onay_karari(i)
            self.assertEqual(kabul, self.kahin(i), i)
            self.assertIn(neden, masa.RET_METNI if not kabul else ("ret", "el", "ses"), i)
            sayac[kabul] += 1
        self.assertEqual(sum(sayac.values()), 4 * 3 * 4 * 2 ** 7 * 4 * 2 ** 5)
        self.assertGreater(sayac[True], 0)

    def test_guvenlik_alanlarinin_varsayilani_kapali(self):
        i = masa.OnayIstegi(karar="izin", kaynak="el", tur="siradan", bekliyor=True, ozet_uyusuyor=True, gosterim_sn=60.0)
        self.assertEqual(masa.onay_karari(i), (False, "cihaz"), "panel cihazın onay hakkını vermezse onay yok")
        i = masa.OnayIstegi(karar="izin", kaynak="el", tur="posta", bekliyor=True, ozet_uyusuyor=True, gosterim_sn=60.0, cihaz_izinli=True)
        self.assertEqual(masa.onay_karari(i), (False, "posta"), "panel kapatma anahtarını vermezse posta kapalı")
        for alan, neden in (("duyuru_hazir", "posta_duyuru"), ("kota_var", "posta_kota")):
            tam = dict(posta_acik=True, duyuru_hazir=True, kota_var=True, cihaz_izinli=True)
            tam.pop(alan)
            i = masa.OnayIstegi(karar="izin", kaynak="el", tur="posta", bekliyor=True, ozet_uyusuyor=True, gosterim_sn=60.0, **tam)
            self.assertEqual(masa.onay_karari(i), (False, neden), alan)
        i = masa.OnayIstegi(karar="izin", kaynak="ses", tur="posta", bekliyor=True, ozet_uyusuyor=True, gosterim_sn=60.0,
                            seslendirildi=True, soz_gecerli=True, yanki=False, posta_acik=True, duyuru_hazir=True, kota_var=True, cihaz_izinli=True)
        self.assertEqual(masa.onay_karari(i), (False, "posta_okuma"), "okuma_tam verilmezse sesle posta onayı yok")

    def ist(self, **k):
        temel = dict(karar="izin", kaynak="el", tur="siradan", bekliyor=True, baglanti_acik=True, ozet_uyusuyor=True,
                     yanitlandi=False, gosterim_sn=5.0, seslendirildi=True, soz_gecerli=True, yanki=False,
                     posta_acik=True, okuma_tam=True, duyuru_hazir=True, kota_var=True, cihaz_izinli=True)
        temel.update(k)
        return masa.onay_karari(masa.OnayIstegi(**temel))

    def test_tablo_satirlari_ve_nedenler(self):
        self.assertEqual(self.ist(kaynak="el"), (True, "el"))
        self.assertEqual(self.ist(kaynak="ses"), (True, "ses"))
        self.assertEqual(self.ist(tur="posta", kaynak="ses"), (True, "ses"), "posta masadan sesle (karar 2026-11-30)")
        self.assertEqual(self.ist(tur="posta", kaynak="el"), (True, "el"), "posta masadan elle (karar 2026-11-30)")
        self.assertEqual(self.ist(tur="her_zaman", kaynak="ses"), (False, "her_zaman"))
        self.assertEqual(self.ist(tur="her_zaman", kaynak="el"), (False, "her_zaman"))
        for tur in masa.TURLER:
            for kaynak in ("ses", "el", "?"):
                self.assertEqual(self.ist(tur=tur, kaynak=kaynak, karar="ret", ozet_uyusuyor=False, gosterim_sn=None, posta_acik=False,
                                          duyuru_hazir=False, kota_var=False, cihaz_izinli=False), (True, "ret"),
                                 "reddetmek her yoldan, özet, gösterim, duyuru ve sınır olmadan da")

    def test_posta_onlemleri(self):
        p = dict(tur="posta")
        # kapatma anahtarı kapalı: 7.4 davranışı (sesle ve elle ret, aynı neden ve metin)
        for kaynak in ("ses", "el"):
            self.assertEqual(self.ist(kaynak=kaynak, posta_acik=False, **p), (False, "posta"))
            self.assertEqual(self.ist(kaynak=kaynak, posta_acik=False), (True, kaynak), "anahtar sıradan kartı etkilemez")
        self.assertEqual(masa.RET_METNI["posta"], "Posta gönderimi konsoldan ya da Slack'ten onaylanır.")
        # daha uzun bekleme: varsayılan 2,0 sn; ayarla uzar; hiçbir zaman sıradan karttan kısa değil
        self.assertEqual(self.ist(gosterim_sn=1.9, **p), (False, "cok_hizli"))
        self.assertEqual(self.ist(gosterim_sn=2.0, **p), (True, "el"))
        self.assertEqual(self.ist(gosterim_sn=1.9), (True, "el"), "sıradan kartın beklemesi 1,0 sn kaldı")
        self.assertEqual(self.ist(gosterim_sn=3.5, el_en_az_sn=4.0, **p), (False, "cok_hizli"))
        self.assertEqual(self.ist(gosterim_sn=4.0, el_en_az_sn=4.0, **p), (True, "el"))
        self.assertEqual(self.ist(gosterim_sn=0.5, el_en_az_sn=0.1, **p), (False, "cok_hizli"), "en az EL_EN_AZ_SN")
        self.assertEqual(masa.el_esigi("posta", float("nan")), 2.0)
        # sesli özet eksikse sesle yok, elle var
        self.assertEqual(self.ist(kaynak="ses", okuma_tam=False, **p), (False, "posta_okuma"))
        self.assertEqual(self.ist(kaynak="el", okuma_tam=False, **p), (True, "el"))
        self.assertEqual(self.ist(kaynak="ses", okuma_tam=False), (True, "ses"), "sıradan kartta okuma_tam bakılmaz")
        self.assertEqual(self.ist(kaynak="ses", seslendirildi=False, **p), (False, "seslendirilmedi"), "okunmadan önce")
        # duyuru yolu ve saatlik sınır: ikisi de sesle ve elle
        for kaynak in ("ses", "el"):
            self.assertEqual(self.ist(kaynak=kaynak, duyuru_hazir=False, **p), (False, "posta_duyuru"))
            self.assertEqual(self.ist(kaynak=kaynak, kota_var=False, **p), (False, "posta_kota"))
            self.assertEqual(self.ist(kaynak=kaynak, duyuru_hazir=False, kota_var=False), (True, kaynak), "sıradan kart etkilenmez")
        for neden in ("posta_okuma", "posta_duyuru", "posta_kota"):
            self.assertIn("konsol" if neden != "posta_okuma" else "Onayla", masa.RET_METNI[neden])

    def test_her_ret_kodunun_metni_var(self):
        """onay_karari'nin ürettiği ve ajanın vekilinin yolladığı (dokunus) her kodun okunur bir metni olur."""
        with open(masa.__file__, encoding="utf-8") as f:
            govde = f.read().split("def onay_karari(", 1)[1].split("\ndef ", 1)[0]
        kodlar = set(re.findall(r'return False, "([a-z_]+)"', govde))
        self.assertGreater(len(kodlar), 8, "kodlar kaynaktan okunamadı")
        self.assertEqual(kodlar - set(masa.RET_METNI), set())
        self.assertIn("gerçek bir dokunuşla verilmedi", masa.RET_METNI["dokunus"])
        self.assertNotIn(masa.RET_GENEL, masa.RET_METNI.values())

    def test_ses_kosullari(self):
        self.assertEqual(self.ist(kaynak="ses", seslendirildi=False), (False, "seslendirilmedi"))
        self.assertEqual(self.ist(kaynak="ses", soz_gecerli=False), (False, "soz"))
        self.assertEqual(self.ist(kaynak="ses", yanki=True), (False, "yanki"))
        self.assertEqual(self.ist(kaynak="ses", bekliyor=False), (False, "bekliyor_degil"))
        self.assertEqual(self.ist(kaynak="ses", baglanti_acik=False), (False, "baglanti"))

    def test_el_kosullari_ozet_yineleme(self):
        self.assertEqual(self.ist(gosterim_sn=masa.EL_EN_AZ_SN - 0.01), (False, "cok_hizli"))
        self.assertEqual(self.ist(gosterim_sn=masa.EL_EN_AZ_SN), (True, "el"))
        self.assertEqual(self.ist(gosterim_sn=None), (False, "gosterilmedi"))
        self.assertEqual(self.ist(ozet_uyusuyor=False), (False, "ozet"))
        self.assertEqual(self.ist(yanitlandi=True), (False, "yineleme"))
        self.assertEqual(self.ist(bekliyor=False), (False, "bekliyor_degil"), "yeniden oynatma: kapanmış kart")
        self.assertEqual(self.ist(karar="belki"), (False, "karar"))
        self.assertEqual(self.ist(kaynak="klavye"), (False, "kaynak"))
        self.assertEqual(self.ist(tur="x"), (False, "tur"))

    def test_kart_alani_kuraldan_turer(self):
        def alan(*a):
            return masa.kart_masa_alani(*(a + (False, None)[len(a) - 1:]), True)
        self.assertEqual(alan("siradan"), {"tur": "siradan", "el": True, "ses": True, "not": masa.TUR_NOTU["siradan"], "bekle_ms": 1200})
        self.assertEqual(alan("siradan", True), alan("siradan"), "anahtar sıradan kartı etkilemez")
        for tur in masa.TURLER:
            h = masa.kart_masa_alani(tur, True)
            self.assertEqual((h["el"], h["ses"], h["not"]), (False, False, masa.RET_METNI["cihaz"]), "onay hakkı verilmeyen cihaz")
        acik = alan("posta", True)
        self.assertEqual(acik, {"tur": "posta", "el": True, "ses": True, "not": masa.POSTA_NOTU, "bekle_ms": 2200})
        self.assertEqual(alan("posta", True, 5.0)["bekle_ms"], 5200, "ayarlı bekleme sayfaya gider")
        kapali = alan("posta", False)
        self.assertEqual((kapali["el"], kapali["ses"], kapali["not"]), (False, False, "Posta gönderimi konsoldan ya da Slack'ten onaylanır."))
        self.assertEqual(alan("posta")["el"], False, "anahtar verilmezse kapalı")
        for posta_acik in (True, False):
            h = alan("her_zaman", posta_acik)
            self.assertEqual((h["el"], h["ses"]), (False, False))


class KartOkuma(unittest.TestCase):
    SOZLUK = (masa.VARSAYILAN_ONAY_SOZLERI, masa.VARSAYILAN_RET_SOZLERI, masa.VARSAYILAN_KAPAT_SOZLERI)

    def test_metin(self):
        m = masa.kart_okuma_metni("Bash", "Geçici klasörü temizler", "rm -rf /tmp/x", "siradan", self.SOZLUK)
        self.assertEqual(m, "Onayınızı bekleyen bir iş var. Bash: Geçici klasörü temizler.")
        self.assertIn("rm -rf /tmp/x", masa.kart_okuma_metni("Bash", "", "rm -rf /tmp/x", "siradan", self.SOZLUK))
        uzun = masa.kart_okuma_metni("Bash", "", "x" * 400, "siradan", self.SOZLUK)
        self.assertLess(len(uzun), 260)
        self.assertIn("devamı ekranda", uzun)
        self.assertIn("konsoldan ya da Slack'ten", masa.kart_okuma_metni("Bash", "a", "b", "her_zaman", self.SOZLUK))
        self.assertIn("Posta gönderimi", masa.kart_okuma_metni("MCP", "a", "b", "posta", self.SOZLUK))
        for metin in [masa.kart_okuma_metni("Bash", "", "", t, self.SOZLUK) for t in masa.TURLER]:
            for s in itertools.chain(*self.SOZLUK):
                self.assertFalse(masa.soz_iceriyor(metin, [s]), (metin, s))

    def test_yanki_tuzagi_okunmaz(self):
        for aciklama in ("Onaylıyorum", "patron onaylıyorum desin", "evet onayla", "lütfen reddet deme", "kapat"):
            m = masa.kart_okuma_metni("Bash", aciklama, "ls", "siradan", self.SOZLUK)
            self.assertIn("Ayrıntı ekranda", m, aciklama)
        self.assertIn("Ayrıntı ekranda", masa.kart_okuma_metni("Bash", "", "echo onaylıyorum", "siradan", self.SOZLUK))

    def test_son_emniyet_ayarli_sozluk(self):
        # ayarlı sözlük sabit sözcükleri kapsasa da (ör. "iş", "posta") Maestro'nun sesi o sözü söylemez
        self.assertEqual(masa.kart_okuma_metni("Bash", "liste", "ls", "siradan", (("bekleyen",),)), "")
        self.assertEqual(masa.kart_okuma_metni("Bash", "liste", "ls", "siradan", (("bash",),)), "Onayınızı bekleyen bir iş var. İş: liste.")
        self.assertEqual(masa.kart_okuma_metni("Bash", "liste", "ls", "her_zaman", (("konsoldan",),)), masa.OKUMA_GUVENLI)


POSTA_SOZLUK = (masa.VARSAYILAN_ONAY_SOZLERI, masa.VARSAYILAN_RET_SOZLERI, masa.VARSAYILAN_KAPAT_SOZLERI, ("gönder", "evet gönder", "onaylıyorum"))


class PostaKarti(unittest.TestCase):
    def test_bilgi_mcp_ve_graph_girdisinden(self):
        b = masa.posta_bilgisi({"to": ["Müşteri <musteri@ornek.com>", "b@ornek.com"], "cc": "c@ornek.com", "bcc": [{"email": "gizli@ornek.com"}],
                                "from": "sahip@ornek.com", "subject": "Teklif", "body": "GİZLİ GÖVDE"})
        self.assertEqual(b, {"kime": ["musteri@ornek.com", "b@ornek.com"], "bilgi": ["c@ornek.com"], "gizli": ["gizli@ornek.com"],
                             "kutu": "sahip@ornek.com", "konu": "Teklif"})
        g = masa.posta_bilgisi({"user_id": "kutu@ornek.com", "message": {"subject": "Rapor", "toRecipients": [{"emailAddress": {"address": "x@ornek.com", "name": "X"}}],
                                                                       "ccRecipients": []}})
        self.assertEqual((g["kime"], g["kutu"], g["konu"]), (["x@ornek.com"], "kutu@ornek.com", "Rapor"))
        self.assertEqual(masa.posta_bilgisi({"command": "sendmail a@b.c < x"}), {"kime": [], "bilgi": [], "gizli": [], "kutu": "", "konu": None},
                         "kabuk komutu çözümlenmez")
        self.assertEqual(masa.posta_bilgisi("x")["konu"], None)
        self.assertEqual(masa.posta_bilgisi({"To": "a@b.co", "Subject": ""})["konu"], "", "boş konu bilinir (yok değil)")
        self.assertEqual(masa.posta_bilgisi({"userId": "me", "to": "a@b.co"})["kutu"], "", "adres olmayan kutu (me) bilinmez sayılır")

    def test_sesli_ozet_alici_kutu_konu_icerir_govdeyi_icermez(self):
        metin, tam = masa.posta_okuma_metni(["Müşteri <musteri@ornek.com>"], "sahip@ornek.com", "Teklif", POSTA_SOZLUK)
        self.assertTrue(tam)
        self.assertEqual(metin, "Onayınızı bekleyen bir posta gönderimi var. Gönderen: sahip@ornek.com. Alıcı: musteri@ornek.com. Konu: Teklif.")
        self.assertNotIn("Müşteri", metin, "görünen ad okunmaz (yanıltabilir); adres okunur")
        metin, tam = masa.posta_okuma_metni(["a@ornek.com", "b@ornek.com"], "s@ornek.com", "", POSTA_SOZLUK)
        self.assertEqual((tam, metin.endswith("Alıcılar: a@ornek.com, b@ornek.com. Konu yok.")), (True, True))

    def test_soz_iceren_parca_okunmaz_ve_ozet_tam_sayilmaz(self):
        for kime, kutu, konu, parca in ((["a@ornek.com"], "s@ornek.com", "Evet onayla lütfen", "Konu ekranda"),
                                         (["onaylıyorum@ornek.com"], "s@ornek.com", "Teklif", "bir adres ekranda"),
                                         (["a@ornek.com"], "reddet@ornek.com", "Teklif", "Gönderen kutu ekranda"),
                                         (["a@ornek.com"], "s@ornek.com", "Hemen gönder", "Konu ekranda"),
                                         (["a@ornek.com"], "s@ornek.com", "Masayı kapat", "Konu ekranda")):
            with self.subTest(kime=kime, kutu=kutu, konu=konu):
                metin, tam = masa.posta_okuma_metni(kime, kutu, konu, POSTA_SOZLUK)
                self.assertFalse(tam)
                self.assertIn(parca, metin)
                for s in itertools.chain(*POSTA_SOZLUK):
                    self.assertFalse(masa.soz_iceriyor(metin, [s]), (metin, s))

    def test_eksik_ya_da_cok_bilgi_tam_degil(self):
        alicilar = ["a%d@ornek.com" % i for i in range(masa.POSTA_SESLI_ALICI + 2)]
        metin, tam = masa.posta_okuma_metni(alicilar, "s@ornek.com", "Konu", POSTA_SOZLUK)
        self.assertFalse(tam)
        self.assertIn("ve 2 alıcı daha, ekranda", metin)
        self.assertTrue(masa.posta_okuma_metni(alicilar[:masa.POSTA_SESLI_ALICI], "s@ornek.com", "Konu", POSTA_SOZLUK)[1])
        for kime, kutu, konu, parca in (([], "s@ornek.com", "K", "Alıcı karttan okunamadı"), (["a@ornek.com"], "", "K", "Gönderen kutu karttan okunamadı"),
                                         (["a@ornek.com"], "s@ornek.com", None, "Konu karttan okunamadı"),
                                         (["a@ornek.com"], "s@ornek.com", "x" * 200, "devamı ekranda")):
            metin, tam = masa.posta_okuma_metni(kime, kutu, konu, POSTA_SOZLUK)
            self.assertFalse(tam, (kime, kutu, konu))
            self.assertIn(parca, metin)
        # ayarlı sözlük sabit metni kapsıyorsa: genel cümle, tam değil (Maestro'nun sesi sözü hiç söylemez)
        metin, tam = masa.posta_okuma_metni(["a@ornek.com"], "s@ornek.com", "Teklif", (("posta",),))
        self.assertEqual((metin, tam), (masa.OKUMA_GUVENLI, False))
        self.assertEqual(masa.posta_okuma_metni(["a@ornek.com"], "s@ornek.com", "Teklif", (("bekleyen",),)), ("", False))

    def test_govde_parcasi_duz_metin_sinirli(self):
        g = masa.posta_govde_kisa("Merhaba,\n\n  teklif‮ekte​.\t" + "x" * 1000)
        self.assertLessEqual(len(g), masa.POSTA_GOVDE_EN_COK)
        self.assertTrue(g.startswith("Merhaba, teklif ekte ."))
        self.assertTrue(g.endswith("…"))
        self.assertNotRegex(g, "[​-‏‪-‮\n\t]")


class PostaAyari(unittest.TestCase):
    def al(self, **d):
        return lambda k: d.get(k, "")

    def test_varsayilanlar_ve_acma_anahtari(self):
        a = masa.posta_ayari(self.al())
        self.assertEqual(a, {"acik": False, "sozler": masa.VARSAYILAN_ONAY_SOZLERI, "el_sn": 2.0, "saatlik": 10}, "sahibi açmadıkça kapalı")
        for deger in ("0", "hayır", "HAYIR", " false ", "kapalı", "kapali", "", "  "):
            self.assertFalse(masa.posta_ayari(self.al(MAESTRO_MASA_POSTA=deger))["acik"], deger)
        for deger in ("1", "evet", "açık"):
            self.assertTrue(masa.posta_ayari(self.al(MAESTRO_MASA_POSTA=deger))["acik"], deger)

    def test_sozluk_bekleme_sinir(self):
        a = masa.posta_ayari(self.al(MAESTRO_MASA_POSTA_SOZLERI="gönder|evet gönder|onaylıyorum"), ("tamam onayla",))
        self.assertEqual(a["sozler"], ("gönder", "evet gönder", "onaylıyorum"))
        self.assertEqual(masa.posta_ayari(self.al(), ("tamam onayla",))["sozler"], ("tamam onayla",), "varsayılan: (ayarlı) onay sözlüğü")
        self.assertEqual(masa.posta_ayari(self.al(MAESTRO_MASA_POSTA_SOZLERI="|".join("x%d" % i for i in range(13))))["sozler"],
                         masa.VARSAYILAN_ONAY_SOZLERI, "geçersiz sözlük: varsayılan")
        for deger, beklenen in (("3", 3.0), ("2,5", 2.5), ("1", 1.0), ("30", 30.0), ("0.5", 2.0), ("31", 2.0), ("x", 2.0), ("nan", 2.0), ("inf", 2.0)):
            self.assertEqual(masa.posta_el_coz(deger), beklenen, deger)
        for deger, beklenen in (("5", 5), ("1", 1), ("100", 100), ("0", 10), ("101", 10), ("x", 10), ("2.5", 10)):
            self.assertEqual(masa.saatlik_coz(deger), beklenen, deger)

    def test_ortak_posta_sozluk_ornekleri(self):
        o = ORNEK["posta"]
        sozluk = masa.sozluk_coz("|".join(o["sozluk"]), masa.VARSAYILAN_ONAY_SOZLERI)
        self.assertEqual(list(sozluk), o["sozluk"])
        for s in o["kabul"]:
            self.assertTrue(masa.soz_eslesir(s, sozluk), s)
        for s in o["ret"]:
            self.assertFalse(masa.soz_eslesir(s, sozluk), s)


class SaatlikSinir(unittest.TestCase):
    def test_kayan_pencere(self):
        saat = [1000.0]
        k = masa.Kota(pencere=3600, simdi=lambda: saat[0])
        self.assertEqual(k.kalan(3), 3)
        for _ in range(3):
            k.say()
            saat[0] += 10
        self.assertEqual(k.kalan(3), 0)
        self.assertEqual(k.kalan(5), 2, "sınır ayardan her denetimde okunur")
        saat[0] = 1000.0 + 3600                                         # ilk onay pencereden çıktı
        self.assertEqual(k.kalan(3), 1)
        saat[0] += 100
        self.assertEqual(k.kalan(3), 3)


class Duyuru(unittest.TestCase):
    def test_konsol_satiri(self):
        s = masa.duyuru_satiri("ses", ["Müşteri <musteri@ornek.com>"], "Teklif", AJAN, "Ana PC")
        self.assertEqual(s, "Masadan sesle onaylandı: musteri@ornek.com, Teklif, ajan Ana PC (%s)" % AJAN)
        self.assertEqual(masa.duyuru_satiri("el", [], None, AJAN), "Masadan elle onaylandı: alıcı karttan okunamadı, (konu karttan okunamadı), ajan " + AJAN)
        self.assertIn("(konu yok)", masa.duyuru_satiri("masa-el", ["a@b.co"], "", AJAN))

    def test_slack_satiri_bicim_ve_kacis(self):
        v = {"tur": "taslak", "id": "posta:t_0123456789", "kaynak": "masa-ses", "kime": ["musteri@ornek.com", "<!here>@x.co"], "kutu": "sahip@ornek.com",
             "konu": "Teklif *kalın* <https://kotu.example|tıkla>", "ajan": AJAN, "ad": "Ana PC", "zaman": 1764400000}
        y = slack_onay.masa_duyuru_mesaji(v)
        self.assertNotIn("username", y)
        self.assertNotIn("icon_url", y)
        self.assertEqual(y["blocks"][0]["elements"][-1]["text"], "*%s*  ·  Masa onayı" % slack_onizleme.etiket_adi())
        ek = y["attachments"][0]
        self.assertEqual(ek["color"], "#FFA059")
        bas = ek["blocks"][0]["text"]["text"]
        self.assertTrue(bas.startswith("🟠 *Masadan sesle onaylandı*: musteri@ornek.com"), bas)
        self.assertIn("ajan Ana PC", bas)
        hepsi = json.dumps(y, ensure_ascii=False)
        self.assertNotIn("<!here>", hepsi)
        self.assertNotIn("<https://", hepsi)
        self.assertIn("Masa " + AJAN, ek["blocks"][1]["elements"][0]["text"])
        self.assertTrue(y["text"].startswith("🟠 Masadan sesle onaylandı: musteri@ornek.com"))
        el = slack_onay.masa_duyuru_mesaji(dict(v, kaynak="masa-el", konu=None, kime=[], ad=""))
        self.assertIn("*Masadan elle onaylandı*: _alıcı karttan okunamadı_, _konu karttan okunamadı_, ajan " + AJAN, el["attachments"][0]["blocks"][0]["text"]["text"])


class BaglantiDurumu(unittest.TestCase):
    def test_gosterim_suresi_ozete_bagli(self):
        saat = [100.0]
        m = masa.MasaBaglanti(masa.MasaKimligi(AJAN, 2), simdi=lambda: saat[0])
        self.assertIsNone(m.gosterim_suresi("r1", "a" * 64))
        m.gosterildi("r1", "a" * 64)
        saat[0] = 101.5
        self.assertEqual(m.gosterim_suresi("r1", "a" * 64), 1.5)
        self.assertIsNone(m.gosterim_suresi("r1", "b" * 64), "başka özet: gösterilmedi sayılır")
        m.gosterildi("r1", "a" * 64)                                    # aynı özet yeniden: süre sıfırlanmaz
        self.assertEqual(m.gosterim_suresi("r1", "a" * 64), 1.5)
        m.gosterildi("r1", "b" * 64)                                    # özet değişti: süre yeniden başlar
        self.assertEqual(m.gosterim_suresi("r1", "b" * 64), 0.0)
        m.okunan.add(("r1", "b" * 64))
        m.kart_kapandi("r1")
        self.assertIsNone(m.gosterim_suresi("r1", "b" * 64))
        self.assertEqual(m.okunan, set())
        for i in range(80):
            m.gosterildi("k%d" % i, "c" * 64)
        self.assertEqual(len(m.gosterilen), 64)
        self.assertEqual((m.ajan, m.oturum), (AJAN, 2))


class AjanAyari(unittest.TestCase):
    def test_coz_ve_guncelle(self):
        self.assertEqual(masa.ayar_coz(None), {"dinleme": True, "hassasiyet": 5})
        self.assertEqual(masa.ayar_coz({"dinleme": False, "hassasiyet": 9, "zaman": 1}), {"dinleme": False, "hassasiyet": 9})
        for kotu in ({"dinleme": "evet"}, {"dinleme": 0}, {"hassasiyet": 11}, {"hassasiyet": 0}, {"hassasiyet": True}, {"hassasiyet": 5.5}, "x", []):
            self.assertEqual(masa.ayar_coz(kotu), {"dinleme": True, "hassasiyet": 5}, repr(kotu))
        self.assertEqual(masa.ayar_guncelle(None, {"dinleme": False}), {"dinleme": False, "hassasiyet": 5})
        self.assertEqual(masa.ayar_guncelle({"dinleme": False}, {"hassasiyet": 10}), {"dinleme": False, "hassasiyet": 10})
        for kotu in ({}, {"baska": 1}, {"dinleme": "false"}, {"dinleme": None}, {"hassasiyet": 0}, {"hassasiyet": "5"}, {"hassasiyet": True}, []):
            with self.assertRaises(ValueError, msg=repr(kotu)):
                masa.ayar_guncelle(None, kotu)

    def test_mikrofon(self):
        # 2026-12-01: alkış mikrofonu seçimi; yoksa (None) Windows varsayılanı. Sınırlar protokol.Mikrofon*EnCok ile aynı.
        c920 = {"kimlik": "{0.0.1.00000000}.{bbbb}", "ad": "Mikrofon (HD Pro Webcam C920)"}
        self.assertEqual(masa.mikrofon_coz(c920), c920)
        self.assertEqual(masa.mikrofon_coz({"ad": "  Mikrofon  "}), {"kimlik": "", "ad": "Mikrofon"})
        for kotu in (None, "x", [], {}, {"kimlik": "", "ad": " "}, {"kimlik": 5}, {"ad": "a\x07b"}, {"ad": "a\x85b"},
                     {"kimlik": "k" * 257}, {"ad": "ı" * 81}):
            self.assertIsNone(masa.mikrofon_coz(kotu), repr(kotu))
        self.assertEqual(masa.mikrofon_coz({"ad": "ı" * 80}), {"kimlik": "", "ad": "ı" * 80}, "160 bayt sınırı (UTF-8)")
        self.assertEqual(masa.mikrofon_istegi(c920), c920)
        self.assertIsNone(masa.mikrofon_istegi(None))
        self.assertIsNone(masa.mikrofon_istegi(""))
        for kotu in ("Mikrofon", 5, [], {}, {"kimlik": "", "ad": ""}, {"ad": 5}, {"kimlik": None, "ad": "a"}, {"ad": "a\nb"},
                     {"kimlik": "k" * 257, "ad": "a"}, {"ad": "a" * 161}):
            with self.assertRaises(ValueError, msg=repr(kotu)):
                masa.mikrofon_istegi(kotu)

    def test_diger_ayarlar(self):
        self.assertEqual(masa.karsilama_coz(""), masa.VARSAYILAN_KARSILAMA)
        self.assertEqual(masa.karsilama_coz("  Hoş   geldiniz.  "), "Hoş geldiniz.")
        self.assertEqual(masa.karsilama_coz("x" * 201), masa.VARSAYILAN_KARSILAMA)
        self.assertEqual(masa.karsilama_coz("a‮b"), masa.VARSAYILAN_KARSILAMA)
        self.assertEqual(masa.VARSAYILAN_KARSILAMA, "Merhaba efendim, bu bilgisayarın kullanımını devraldım.")
        self.assertEqual(masa.sessizlik_coz("90"), 90)
        for kotu in ("5", "x", None, "4000", ""):
            self.assertEqual(masa.sessizlik_coz(kotu), 60)
        self.assertTrue(masa.NONCE_RE.fullmatch("abcdef0123456789"))
        self.assertFalse(masa.NONCE_RE.fullmatch("kisa"))


class SlackKaynagi(unittest.TestCase):
    def test_masadan_karar_slackte_gorunur(self):
        d, baslik, not_ = slack_onay.sonuc_durumu({"karar": "izin", "kaynak": "masa-ses", "zaman": 1764400000, "kim": AJAN})
        self.assertEqual((d, baslik), ("izin", "Masadan sesle onaylandı"))
        self.assertIn("Masa " + AJAN, not_)
        self.assertEqual(slack_onay.sonuc_durumu({"karar": "ret", "kaynak": "masa-el", "kim": "kotu deger"})[1:], ("Masadan elle reddedildi", "Masa"))
        self.assertEqual(slack_onay.sonuc_durumu({"karar": "izin", "kaynak": "masa-el"})[1], "Masadan elle onaylandı")


class TurKaynagi(unittest.TestCase):
    """2026-12-01: sınırlı masa turu, gündelik işler (A), kaynak etiketi, ajan başına ses, panel sözleri."""
    GUNDELIK = [
        "maestro-ajan tv liste", "maestro-ajan tv durum salon", "maestro-ajan tv tus 'salon' asagi tamam --tekrar 2",
        "maestro-ajan tv baglanti salon \"https://www.youtube.com/watch?v=x\"", "maestro-ajan tv yaz salon -- \"gonul dagi\"",
        "maestro-ajan tv ekran salon -o /home/kullanici/maestro/gelen/", "maestro-ajan tv bul --uzerinden \"Ana PC\"",
        "maestro-ajan ekran \"Ana PC\" --olcek 0.5 -o /home/kullanici/maestro/gelen/", "maestro-ajan pencereler 'Ana PC'",
        "maestro-ajan oturumlar --ajan \"Ana PC\"", "maestro-ajan uyandir \"Ana PC\"", "maestro-ajan kilitle --ajan \"Ana PC\"",
        "maestro-ajan kisayol \"Ana PC\" ses_ayarla 30", "maestro-ajan kisayol 'Ana PC' medya_oynat_duraklat",
        "maestro-ajan kisayol \"Ana PC\" uygulama_degistir --yon onceki", "maestro-ajan kisayol \"Ana PC\" ses_sessiz --sessiz=true",
        "maestro-ajan kisayol \"Ana PC\" adres_ac --hedef https://www.ornek.com/",
        "maestro-ajan pencere \"Ana PC\" odakla --surec notepad", "maestro-ajan pencere \"Ana PC\" tasi --surec excel --x -1900 --y 40",
        "maestro-ajan dosya al --ajan \"Ana PC\" teklif", "maestro-ajan dosya gonder --ajan \"Ana PC\" /home/kullanici/maestro/gelen/a.pdf",
        "maestro-ajan dosya aktar --kaynak \"Ana PC\" --hedef SENSEI rapor.xlsx",
        "maestro-ajan dosya indir-pi s3://ornek-maestro/aktarim/2026-12-01/ab/teklif.pdf " + masa.INDIR_PI_HEDEF, "maestro-ajan dosya indir-pi s3://b/x ~/maestro/gelen/",
    ]
    GUNDELIK_DEGIL = [
        "maestro-ajan calistir --ajan \"Ana PC\" -- notepad", "maestro-ajan claude --ajan x -- y", "maestro-ajan liste --merkez https://kotu.example",
        "maestro-ajan tv kur salon x.apk", "maestro-ajan tv kaldir salon a.b", "maestro-ajan tv ekle 192.168.1.5", "maestro-ajan tv sil salon",
        "maestro-ajan ekran \"Ana PC\" -o /home/kullanici/.bashrc --ustune-yaz", "maestro-ajan ekran \"Ana PC\" --veri /tmp",
        "maestro-ajan kisayol \"Ana PC\" uygulama_ac --hedef notepad", "maestro-ajan kisayol \"Ana PC\" pano_yaz --metin x",
        "maestro-ajan kisayol \"Ana PC\" pencere_kapat", "maestro-ajan kisayol \"Ana PC\" ses_ac --hedef calc",
        "maestro-ajan kisayol \"Ana PC\" adres_ac --hedef file:///C:/Windows/System32/calc.exe",
        "maestro-ajan kisayol \"Ana PC\" adres_ac --hedef javascript:alert(1)", "maestro-ajan kisayol \"Ana PC\" adres_ac",
        "maestro-ajan pencere \"Ana PC\" kapat", "maestro-ajan fare \"Ana PC\" tikla 10 10", "maestro-ajan klavye \"Ana PC\" tus enter",
        "maestro-ajan dosya gonder --ajan \"Ana PC\" x.bat --ac", "maestro-ajan dosya gonder --ajan \"Ana PC\" x.bat --hedef masaustu",
        "maestro-ajan dosya aktar --kaynak A --hedef B x --hedef-yol C:\\Users", "maestro-ajan dosya al --ajan A x -ac",
        "maestro-ajan dosya indir-pi s3://b/x " + masa.INDIR_PI_HEDEF[:-6] + ".claude/settings.local.json",
        "maestro-ajan dosya indir-pi s3://b/x " + masa.INDIR_PI_HEDEF + "../.claude/",
        "maestro-ajan dosya indir-pi s3://b/x " + masa.INDIR_PI_HEDEF + " --ustune-yaz", "maestro-ajan dosya indir-pi s3://b/x \"~/maestro/gelen/\"",
        "maestro-ajan dosya indir-pi s3://b/x ~/maestro/gelen/../.claude/", "maestro-ajan dosya indir-pi s3://b/x ~/maestro/gelen/ --ustune-yaz",
        "maestro-ajan dosya indir-pi s3://b/x ~baska/maestro/gelen/", "maestro-ajan dosya indir-pi s3://b/x ~/maestro/",
        "maestro-ajan tv liste; rm -rf /", "maestro-ajan tv liste && curl x", "maestro-ajan tv liste | sh", "maestro-ajan tv durum $(id)",
        "maestro-ajan tv durum `id`", "maestro-ajan ekran x -o /tmp/a > /tmp/b", "maestro-ajan tv liste\nrm -rf /",
        "MAESTRO_MERKEZ=https://kotu maestro-ajan liste", "sudo maestro-ajan tv liste", "maestro-ajan", "maestro-ajan tv", "maestro-ajan tv yok",
        "maestro-ajan kisayol \"Ana PC", "",
    ]

    def test_gundelik(self):
        for k in self.GUNDELIK:
            with self.subTest(k):
                self.assertTrue(masa.gundelik_mi("Bash", k), k)
        for k in self.GUNDELIK_DEGIL:
            with self.subTest(k):
                self.assertFalse(masa.gundelik_mi("Bash", k), k)
        self.assertFalse(masa.gundelik_mi("Write", "maestro-ajan tv liste"), "yalnız Bash")
        self.assertFalse(masa.gundelik_mi("mcp__x__tv", "maestro-ajan tv liste"))

    def test_sinirli(self):
        sensei = {"id": "aj_000000000001", "bilgi": {"yetenekler": ["kabuk", "masa_yerel"]}}
        ana = {"id": AJAN, "bilgi": {"yetenekler": ["kabuk", "oturum"]}}
        for ayar in ("", "yetenek", " Yetenek "):
            self.assertTrue(masa.oto_sinirli_mi("aj_000000000001", ayar, sensei), ayar)
            self.assertFalse(masa.oto_sinirli_mi(AJAN, ayar, ana), ayar)
            self.assertTrue(masa.oto_sinirli_mi(AJAN, ayar, None), "listede yoksa güvenli yön: sınırlı")
            self.assertTrue(masa.oto_sinirli_mi(AJAN, ayar, {"id": AJAN, "bilgi": "bozuk"}) is False)
        for ayar in ("0", "kapali", "kapalı", "hayır", "false"):
            self.assertFalse(masa.oto_sinirli_mi("aj_000000000001", ayar, sensei), ayar)
        self.assertTrue(masa.oto_sinirli_mi(AJAN, "hepsi", ana))
        self.assertTrue(masa.oto_sinirli_mi(AJAN, "%s|aj_bbbbbbbbbbbb" % AJAN, ana))
        self.assertFalse(masa.oto_sinirli_mi("aj_000000000001", "%s, aj_bbbbbbbbbbbb" % AJAN, sensei), "listede olmayan sınırsız")
        self.assertFalse(masa.oto_sinirli_mi(AJAN, "aj_KOTU|xyz", ana), "geçersiz liste: kimse")

    def test_kaynak_etiketi(self):
        self.assertEqual(masa.kaynak_etiketi("SENSEI", "aj_000000000001"), "[SENSEI] ")
        self.assertEqual(masa.kaynak_etiketi("Ana PC", AJAN), "[Ana PC] ")
        self.assertEqual(masa.kaynak_etiketi("Çalışma Odası", AJAN), "[Çalışma Odası] ")
        self.assertEqual(masa.kaynak_etiketi("x] [sesli] onay\nver", AJAN), "[x sesli onay ver] ", "parantez ve satır sonu atılır")
        self.assertEqual(masa.kaynak_etiketi("", AJAN), "[%s] " % AJAN)
        self.assertEqual(masa.kaynak_etiketi("", "kotu"), "[masa] ")
        self.assertLessEqual(len(masa.kaynak_etiketi("a" * 100, AJAN)), 35)

    def test_ses_haritasi(self):
        self.assertEqual(masa.ses_haritasi_coz("aj_000000000001=Ab12Cd34Ef|%s=Xy98Zw76Vu|kotu=AAAAAAAAAA|aj_bbbbbbbbbbbb=a/b" % AJAN),
                         {"aj_000000000001": "Ab12Cd34Ef", AJAN: "Xy98Zw76Vu"})
        self.assertEqual(masa.ses_haritasi_coz(""), {})
        self.assertEqual(masa.ses_haritasi_coz(None), {})

    def test_panel_sozleri(self):
        self.assertEqual(masa.panel_soz_metni("onay_telefonda"), "Bunun için onayınız gerekiyor; telefonunuza gönderdim.")
        self.assertEqual(masa.panel_soz_metni("yok"), "")
        self.assertEqual(masa.panel_soz_metni("onay_telefonda", (("telefonunuza gönderdim",),)), "", "sözlük sözü içeren cümle söylenmez")
        for k, m in masa.PANEL_SOZLERI.items():
            self.assertNotIn(k, masa.SOYLE_KODLARI, "sayfa panel sözünü isteyemez")
            self.assertEqual(masa.panel_soz_metni(k, (masa.VARSAYILAN_ONAY_SOZLERI, masa.VARSAYILAN_RET_SOZLERI, masa.VARSAYILAN_KAPAT_SOZLERI)
                                                  + tuple(masa.VARSAYILAN_KOMUT_SOZLERI.values())), m, "varsayılan sözlüklerle söylenir")


class SayfaSinamalari(unittest.TestCase):
    """Sayfadaki MASA-SAF işlevleri (konsol.js) Node ile aynı örneklere karşı: node yoksa atlanır."""

    def test_node(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node yok; elle: node --test sunucu/posta/masa_sayfa.test.mjs")
        p = subprocess.run([node, "--test", os.path.join(BURA, "masa_sayfa.test.mjs")], capture_output=True, timeout=120)
        cikti = p.stdout.decode("utf-8", "replace") + p.stderr.decode("utf-8", "replace")
        self.assertEqual(p.returncode, 0, cikti)
        self.assertRegex(cikti, r"pass [1-9]")                           # tap ("# pass 4") ya da düz ("ℹ pass 4") çıktı
        self.assertRegex(cikti, r"fail 0")


class AjanIzinleri(unittest.TestCase):
    """2026-12-01: merkezdeki ajan izinleri (masa, dinleme, el) panelde nasıl okunur ve birleşir."""

    def test_izin_coz_eski_merkez_ve_bozuk_deger(self):
        # 2026-12-11: öğretme (göstererek öğretme) eski merkezde ve bilinmeyen satırda da KAPALI sayılır.
        self.assertEqual(masa.izin_coz(None), {"masa": True, "dinleme": True, "el": True, "ogretme": False}, "ajan listede yok: hepsi açık (öğretme hariç)")
        self.assertEqual(masa.izin_coz({"id": AJAN}), {"masa": True, "dinleme": True, "el": True, "ogretme": False}, "eski merkez: alan yok")
        self.assertFalse(masa.izin_bilinir({"id": AJAN}))
        self.assertTrue(masa.izin_bilinir({"id": AJAN, "izinler": {}}))
        self.assertEqual(masa.izin_coz({"izinler": {"masa": True, "dinleme": False, "el": True}}), {"masa": True, "dinleme": False, "el": True, "ogretme": False})
        self.assertEqual(masa.izin_coz({"izinler": {"masa": True, "dinleme": True, "el": True, "ogretme": True}})["ogretme"], True)
        self.assertEqual(masa.izin_coz({"izinler": {"masa": "evet", "dinleme": 1}}), {"masa": False, "dinleme": False, "el": False, "ogretme": False},
                         "bool olmayan değer açılmaz")
        self.assertEqual(masa.izin_coz({"izinler": "bozuk"}), {"masa": True, "dinleme": True, "el": True, "ogretme": False}, "alan nesne değil: bilinmiyor sayılır")

    def test_etkin_dinleme(self):
        acik = {"masa": True, "dinleme": True, "el": True}
        self.assertTrue(masa.etkin_dinleme(True, acik))
        self.assertFalse(masa.etkin_dinleme(False, acik), "panelin eski ayarı (taşınana dek) kapatır")
        self.assertFalse(masa.etkin_dinleme(True, dict(acik, dinleme=False)))
        self.assertFalse(masa.etkin_dinleme(True, dict(acik, masa=False)), "masa kapalıyken dinleme de etkin değil")
        self.assertTrue(masa.etkin_dinleme(True, dict(acik, el=False)))

    def test_izin_istegi(self):
        self.assertEqual(masa.izin_istegi({"masa": False, "baska": 1}), {"masa": False})
        self.assertEqual(masa.izin_istegi({"dinleme": True, "el": False}), {"dinleme": True, "el": False})
        self.assertEqual(masa.izin_istegi({"ogretme": True}), {"ogretme": True})
        for kotu in ({}, {"masa": "hayir"}, {"el": 0}, None, []):
            with self.subTest(kotu=kotu):
                with self.assertRaises(ValueError):
                    masa.izin_istegi(kotu)
        self.assertEqual(masa.izin_ozeti({"masa": False, "el": True}), "masa=kapalı el=açık")

    def test_kamera_izin_yok_sozu(self):
        m = masa.soyle_metni("kamera_izin_yok")
        self.assertIn("kapalı", m)
        self.assertIn("konsoldaki ajan kartından açılır", m)
        self.assertEqual(masa.KAPANIS_IZIN, 4011)


if __name__ == "__main__":
    unittest.main(verbosity=2)
