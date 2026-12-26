"""Yüz sayfası çizimi: bütün durumlardan ve boşta yaşamdan geçen bir benzetim.

Her karede değişen satırlar (1) TAM_KARE_ESIGI'ni aşmamalı (aşarsa panele tam kare gider,
animasyon takılır), (2) yalnız o karede işlenen bölgelerin satırlarında olmalı (bölge dışına
taşan çizim bütçe hesabını bozar). Ayrıca olay yokken kareler aynı kalmalı (panele bir şey gitmemeli).
Yazı tipleri gerekir: Pi'de çalışır, yoksa atlanır. Çalıştırma: python3 -m unittest discover -s testler -v
"""

import math
import os
import sys
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np  # noqa: E402

from sensei import goz as gz  # noqa: E402
from sensei import replik as rp  # noqa: E402
from sensei import tema  # noqa: E402
from sensei import yuz as y  # noqa: E402
from sensei.sayfalar import yuz as ys  # noqa: E402
from sensei.sayfalar.temel import Baglam, ekran_koseleri, sayfa_noktalari, ust_serit  # noqa: E402

try:
    from sensei.cerceve import TAM_KARE_ESIGI  # Linux (fcntl)
except ImportError:
    TAM_KARE_ESIGI = None

BOLGELER = {ad: [aralik] for ad, aralik in ys.BOLGELER.items()}
SAKIN = {"goz_nefes": False, "goz_mikro_sakkad": False}     # kendiliğinden küçük oynamalar kapalı


def fontlar_var():
    if TAM_KARE_ESIGI is None:
        return False
    try:
        tema.font(10)
        return True
    except OSError:
        return False


class Benzetim:
    """uygulama.py'deki çizim sırasını taklit eder (fb'ye yazmaz)."""

    def __init__(self, duvar0, tohum=11, ayar=None):
        self.sayfa = ys.Yuz(tohum=tohum, replik_havuzu=None)    # gömülü yedek havuz: sınama dosyaya bağlı olmasın
        self.zemin = tema.zemin_olustur(480, 320)
        self.onceki = None
        self.duvar0 = duvar0
        self.ayar = ayar or {}

    def kare(self, yd, mono, **ek):
        duvar = self.duvar0 + mono
        b = Baglam(duvar, time.localtime(duvar), None, None, self.ayar, 480, 320, 0, 4, yuz=yd, mono=mono, **ek)
        img = self.zemin.copy()
        d = tema.Cizici(img)
        self.sayfa.hazirla(b)
        ust_serit(d, 480, self.sayfa.baslik, self.sayfa.sag_baslik(b), self.sayfa.sag_renk)
        self.sayfa.ciz(img, d, b)
        ekran_koseleri(d, 480, 320)
        sayfa_noktalari(d, 480, 320, 0, 4)
        a = np.asarray(img)
        degisen = None if self.onceki is None else np.flatnonzero((a != self.onceki).any(axis=(1, 2)))
        self.onceki = a
        return degisen, list(self.sayfa.plan.son_secilen), self.sayfa.aralik(b)


def senaryo(t0):
    """(zaman, alanlar) listesi: gösteri aracıyla aynı akış, arada duygu istekleri ve uzun bir boşta dönem."""
    olaylar = [(t0, {"durum": "uyku"}), (t0 + 20, {"durum": "duyuyor"})]
    soz = ("Sensei, bu bir deneme cümlesi: beni duyuyor musun, uzun bir söz iki satıra "
           "sığmazsa baştan kırpılıp son kelimeler görünür kalıyor mu?").split()
    t = t0 + 21
    for i in range(1, len(soz) + 1):
        olaylar.append((t, {"metin": " ".join(soz[:i])}))
        t += 0.3
    olaylar.append((t + 1, {"durum": "anliyor", "metin": " ".join(soz)}))
    olaylar.append((t + 4, {"durum": "dusunuyor"}))
    t += 8
    yanit = ("Bu bir gösteri yanıtıdır. Ses istemcisi bağlandığında Maestro'nun yanıtı burada "
             "altyazı olarak akar, çerçeve de sesin genliğine göre dalgalanır.").split()
    zarf = tuple(round(0.5 + 0.5 * np.sin(i * 0.9) * np.sin(i * 0.23), 2) for i in range(120))
    olaylar.append((t, {"durum": "konusuyor", "metin": yanit[0], "zarf": zarf, "bas": t + 0.2}))
    for i in range(2, len(yanit) + 1):
        t += 0.4
        olaylar.append((t, {"metin": " ".join(yanit[:i])}))
    olaylar.append((t - 3, {"duygu": "mutlu"}))
    olaylar.sort(key=lambda o: o[0])
    t += 6
    olaylar += [(t, {"durum": "onay", "metin": "sunucu-01 üzerinde bir konteyneri yeniden başlat"}),
                (t + 5, {"durum": "hata", "ileti": "Maestro'ya bağlanılamadı"}),
                (t + 9, {"durum": "mik_yok", "ileti": "USB mikrofon takılı değil"}),
                (t + 35, {"durum": "uyku"}),
                (t + 40, {"duygu": "saskin"}), (t + 42, {"duygu": "uzgun"}), (t + 44, {"duygu": ""})]
    return olaylar, t + 330          # boşta ~5 dk: uykulanır, uyur, uyanır


@unittest.skipUnless(fontlar_var(), "JetBrains Mono / DejaVu yazı tipi yok (Pi'de çalıştırın)")
class CizimButcesi(unittest.TestCase):
    def test_altyazi_sutunu_replikle_ayni(self):
        self.assertEqual(int(ys.ALT_GEN // tema.font(ys.ALT_BOY, "Medium").getlength("M")), rp.SUTUN)

    def test_esik_sayfayla_ayni(self):
        self.assertEqual(ys.TAM_KARE_ESIGI, TAM_KARE_ESIGI)
        self.assertLess(ys.BUTCE, TAM_KARE_ESIGI)

    def test_bolgeler_ortusmez(self):
        araliklar = sorted(r for rs in BOLGELER.values() for r in rs)
        for (a0, a1), (b0, b1) in zip(araliklar, araliklar[1:]):
            self.assertLessEqual(a1, b0)
        self.assertLessEqual(ys.ALTYAZI[1], 306)         # sayfa noktaları 308-312

    def test_benzetim(self):
        t0 = 1000.0
        # duvar saati dakika sınırını konuşma sırasında geçsin (üst şeritte SS:DD değişir)
        duvar0 = (time.time() // 60) * 60 + 45 - t0 - 60
        olaylar, bitis = senaryo(t0)
        yd = y.YuzDurumu(t0)
        bz = Benzetim(duvar0, ayar={"replik_gece": []})        # gece kuralı kapalı: sınama her saatte aynı
        mono, i = t0, 0
        replikler, replik_gorundu = [], set()
        sayac = {"kare": 0, "degisen": 0, "en_cok_satir": 0, "asim": 0, "durum_kare": {}, "satir": 0,
                 "kapsam": 0, "en_genis": 0, "eski_esik": 0}
        ruhlar, ifadeler = [], set()
        while mono < bitis:
            while i < len(olaylar) and olaylar[i][0] <= mono:
                yd.uygula(olaylar[i][1], olaylar[i][0])
                i += 1
            degisen, secilen, aralik = bz.kare(yd, mono)
            sayac["kare"] += 1
            ya = bz.sayfa.yasam
            ifadeler.add(ya.ifade)
            rc = bz.sayfa.replikci
            if rc.suruyor(mono):
                self.assertIn(yd.durum, y.DINLENME, f"etkin durumda replik @ {mono - t0:.1f}")
                if ya.ruh != "uyanik":
                    self.assertEqual(rc.duygu, "uykulu")            # gözler uykuluyken yalnız uykulu söz
                self.assertLessEqual(len(rc.aktif), rp.SUTUN)       # tek satır
                if bz.sayfa.plan.gosterilen["altyazi"][1] == (rc.aktif,) and rc.aktif not in replik_gorundu:
                    # söz ilk göründüğü karede gözler replik ifadesine geçişi bitirmiş olmalı
                    replik_gorundu.add(rc.aktif)
                    self.assertEqual(ya.ifade, rc.duygu if rc.duygu in gz.IFADELER else "notr")
                    self.assertGreaterEqual(mono - ya._gecis_bas, gz.GECIS_SN - 1e-9,
                                            f"@{mono - t0:.2f} bas={rc.bas - t0:.2f} {rc.aktif!r} {rc.duygu}")
                if not replikler or replikler[-1] != rc.aktif:
                    replikler.append(rc.aktif)
            if yd.durum == "uyku" and (not ruhlar or ruhlar[-1] != ya.ruh):
                ruhlar.append(ya.ruh)
            if aralik is not None:
                self.assertTrue(0.02 <= aralik < 1.0, aralik)
            if degisen is not None and len(degisen):
                sayac["degisen"] += 1
                sayac["satir"] += len(degisen)
                sayac["durum_kare"][yd.durum] = sayac["durum_kare"].get(yd.durum, 0) + 1
                sayac["en_cok_satir"] = max(sayac["en_cok_satir"], len(degisen))
                kapsam = int(degisen[-1] - degisen[0] + 1)     # sürücü bantları birleştirir: SPI maliyeti
                sayac["kapsam"] += kapsam
                sayac["en_genis"] = max(sayac["en_genis"], kapsam)
                self.assertLessEqual(kapsam, ys.BUYUK_BUTCE, f"{yd.durum} @ {mono - t0:.2f}: {secilen}")
                if len(degisen) > TAM_KARE_ESIGI:
                    sayac["asim"] += 1
                if len(degisen) > 60:              # eski TAM_KARE_ESIGI (60): bu kare tam kare (320 satır) olurdu
                    sayac["eski_esik"] += 1
                izinli = np.zeros(320, bool)
                for ad in secilen:
                    for y0, y1 in BOLGELER[ad]:
                        izinli[y0:y1] = True
                tasan = [int(r) for r in degisen if not izinli[r]]
                self.assertEqual(tasan, [], f"{yd.durum} @ {mono - t0:.2f}: bölge dışı satırlar {tasan[:8]} "
                                            f"(işlenen {secilen})")
                self.assertLessEqual(len(degisen), TAM_KARE_ESIGI, f"{yd.durum} @ {mono - t0:.2f}: {secilen}")
            # sonraki kare: sayfanın istediği aralık ya da sonraki olay (komut gelince kare hemen çizilir)
            sonraki = mono + (aralik or 1.0)
            if i < len(olaylar):
                sonraki = min(sonraki, max(olaylar[i][0], mono + 0.03))
            mono = sonraki
        sure = bitis - t0
        print(f"\n  benzetim {sure:.0f} sn: {sayac['kare']} kare ({sayac['kare'] / sure:.2f}/sn), "
              f"{sayac['degisen']} değişen, değişen karede ort. {sayac['satir'] / max(1, sayac['degisen']):.0f} "
              f"satır, en çok {sayac['en_cok_satir']} satır, eşik aşımı {sayac['asim']}; kapsam ort. "
              f"{sayac['kapsam'] / max(1, sayac['degisen']):.0f}, en geniş {sayac['en_genis']} satır, SPI tahmini "
              f"{sayac['kapsam'] * 960 / sure / 1000:.0f} KB/sn (eski 60 eşiğinde {sayac['eski_esik']} kare tam "
              f"kare olurdu); "
              f"durum başına değişen kare {sayac['durum_kare']}; boşta ruh hâlleri {ruhlar}")
        print(f"  replikler: {replikler}")
        self.assertEqual(sayac["asim"], 0)
        self.assertGreaterEqual(len(replikler), 1)
        self.assertTrue({"uyanik", "uykulu", "uyuyor", "uyaniyor"} <= set(ruhlar), ruhlar)
        self.assertTrue({"mutlu", "saskin", "uzgun", "endiseli", "arayan", "dusunceli", "odakli"} <= ifadeler,
                        ifadeler)

    def test_dinleme_etkin_uc(self):
        """0.6.0: etkin uçta "dinliyor" (mikrofon düzeyi ince dalga, 0,5 sn'de bir yeni zarf), konuşma ("Siz: …" canlı
        döküm), pasif satır, mikrofon düğmesi ve göstergesi: değişen satırlar seçilen bölgelerde, kapsam bütçede; düğmeye
        dokunmak isteği iletir; pasif satır yalnız dinlenirken."""
        t0 = 3000.0
        yd = y.YuzDurumu(t0)
        bz = Benzetim((time.time() // 60) * 60 + 5 - t0, ayar=SAKIN)
        dinleme = {"mik": "dinliyor", "uc": "ben", "yer": "", "tur": "", "ses": "yok", "not": ""}
        istekler = []
        mono, olay_t = t0, t0
        yd.uygula({"durum": "dinliyor", "metin": "Dinliyorum · yanıt bu ekranda"}, t0)
        en_genis, kare_say = 0, 0
        while mono < t0 + 12:
            if mono >= olay_t:                       # istemci 0,5 sn'de bir son 0,6 sn'nin düzeyini yollar
                z = tuple(round(0.5 + 0.4 * math.sin(mono * 3 + k), 2) for k in range(6))
                yd.uygula({"zarf": z, "bas": mono}, mono)
                olay_t = mono + 0.5
            if abs(mono - (t0 + 6)) < 0.05:
                yd.uygula({"durum": "duyuyor", "metin": "Sensei bugün hava nasıl olacak, yağmur var mı"}, mono)
            degisen, secilen, aralik = bz.kare(yd, mono, dinleme=dinleme, mik_dokun=istekler.append)
            kare_say += 1
            if degisen is not None and len(degisen):
                kapsam = int(degisen[-1] - degisen[0] + 1)
                en_genis = max(en_genis, kapsam)
                self.assertLessEqual(kapsam, ys.BUYUK_BUTCE, f"{yd.durum} @ {mono - t0:.2f}: {secilen}")
                izinli = np.zeros(320, bool)
                for ad in secilen:
                    for y0, y1 in BOLGELER[ad]:
                        izinli[y0:y1] = True
                tasan = [int(r) for r in degisen if not izinli[r]]
                self.assertEqual(tasan, [], f"{yd.durum} @ {mono - t0:.2f}: bölge dışı {tasan[:8]} ({secilen})")
            mono += min(aralik or 1.0, max(0.03, olay_t - mono))
        g = bz.sayfa.plan.gosterilen
        self.assertEqual(g["altyazi"][1][0][:5], "Siz: ", "canlı döküm 'Siz:' önekli")
        self.assertEqual(g["goz"][2][:2], ("vurgu", True), "etkin uçta düğme dolu ve camgöbeği")
        self.assertEqual(bz.sayfa.mik_renk, "vurgu")
        self.assertTrue(g["dalga_ust"][3], "dinlerken dalga ince")
        b = Baglam(0, time.localtime(), None, None, {}, 480, 320, 0, 4, yuz=yd, mono=mono, dinleme=dinleme,
                   mik_dokun=istekler.append)
        self.assertTrue(bz.sayfa.dokun(448, 212, b))
        self.assertEqual(istekler, ["dokunma"])
        self.assertFalse(bz.sayfa.dokun(240, 150, b), "başka yer: sayfa çevirir (işlenmez)")
        # pasif: dinleme televizyonda; replik yokken küçük satır, mikrofon yalnız yerel (soluk)
        yd.uygula({"durum": "uyku"}, mono)
        pasif = {"mik": "yerel", "uc": "baska", "yer": "Örnek TV ekranı", "tur": "televizyon", "ses": "televizyon", "not": ""}
        bz.sayfa.replikci = None
        for k in range(3):
            bz.kare(yd, mono + 0.5 * k, dinleme=pasif)
        g = bz.sayfa.plan.gosterilen
        self.assertEqual(g["altyazi"][0], "kucuk")
        self.assertIn("televizyonda", g["altyazi"][1][0])
        self.assertEqual(g["goz"][2][:2], ("soluk", False))
        # 0.7.0: yerel sözcük dinlenirken soluk camgöbeği gösterge ve «Sensei» deyin; satır ekrana sığar
        for uc in ("bos", "baska"):
            sozcuk = dict(pasif, mik="sozcuk", uc=uc)
            for k in range(3):
                bz.kare(yd, mono + 2 + 0.5 * k, dinleme=sozcuk)
            g = bz.sayfa.plan.gosterilen
            self.assertEqual(g["altyazi"][0], "kucuk")
            satir = g["altyazi"][1][0]
            self.assertIn("«Sensei» deyin", satir)
            self.assertLessEqual(tema.font(ys.KUCUK_BOY, "Medium").getlength(satir), 480 - 24, satir)
            self.assertEqual(g["goz"][2][:2], ("camgobegi", False))
            self.assertEqual(bz.sayfa.mik_renk, "camgobegi")
        print(f"\n  dinleme benzetimi: {kare_say} kare, en geniş kapsam {en_genis} satır")

    def test_pencere_halkasi_ve_kalan_sure(self):
        """0.7.1: takip penceresi açıkken mikrofon düğmesinde azalan
        halka (1/20 adım) ve altyazıda kalan saniye (5 sn adım); çizim bölgelerde kalır; konuşurken şeritte ipucu."""
        t0 = 5000.0
        yd = y.YuzDurumu(t0)
        bz = Benzetim((time.time() // 60) * 60 + 5 - t0, ayar=SAKIN)
        yd.uygula({"durum": "dinliyor", "metin": "Dinliyorum…"}, t0)
        mono = t0
        for k in range(40):
            kalan = max(0.0, 31.0 - (mono - t0))
            dinleme = {"mik": "dinliyor", "uc": "ben", "yer": "", "tur": "", "ses": "burada", "not": "",
                       "pencere_kalan": kalan, "pencere_sn": 40.0}
            degisen, secilen, aralik = bz.kare(yd, mono, dinleme=dinleme)
            if degisen is not None and len(degisen):
                izinli = np.zeros(320, bool)
                for ad in secilen:
                    for y0, y1 in BOLGELER[ad]:
                        izinli[y0:y1] = True
                self.assertEqual([int(r) for r in degisen if not izinli[r]], [], f"@{mono - t0:.2f} {secilen}")
            if k == 2:
                g = bz.sayfa.plan.gosterilen
                self.assertIn(g["goz"][2][2], (0.75, 0.8), "30/40 → 0,75 (1/20 adım; göz bölgesi bütçeyle bir adım geç)")
                self.assertEqual(g["altyazi"][1][0], "Dinliyorum · 30 sn")
            mono += 0.5
        yd.uygula({"durum": "konusuyor", "metin": "Saat on dört otuz."}, mono)
        for k in range(3):
            bz.kare(yd, mono + 0.3 * k, dinleme=dict(dinleme, pencere_kalan=0.0))
        self.assertEqual(bz.sayfa.sag_baslik(None), ys.SUSTUR_IPUCU)
        self.assertEqual(bz.sayfa.plan.gosterilen["goz"][2][2], 0.0)

    def test_olay_yokken_panele_bir_sey_gitmez(self):
        """Uyanık boşta: kendiliğinden olaylar kapalıyken kareler birebir aynı."""
        yd = y.YuzDurumu(0.0)
        bz = Benzetim((time.time() // 60) * 60, ayar=SAKIN)    # dakika başı: SS:DD sınamada değişmesin
        bz.kare(yd, 0.0)
        ya = bz.sayfa.yasam
        ya.sonraki_kirpma = ya.sonraki_bakis = ya.ruh_bitis = ya.sonraki_mikro = math.inf
        for t in (0.5, 1.0, 2.0, 3.0, 4.0):
            degisen, _, aralik = bz.kare(yd, t)
            if t >= 1.0:
                self.assertEqual(len(degisen), 0, t)
                self.assertIsNone(aralik)

    def test_uyari_perdesi_karakter_ve_geri_sayim(self):
        """0.5.0: zil ve kritik duyuru perdesi, Maestro karakteriyle konuşma, geri sayım bandı, sessiz kip:
        değişen satırlar seçilen bölgelerde, kapsam bütçede; gözlerin rengi perdeye/karaktere uyar."""
        from sensei import uyari as uy
        t0 = 2000.0
        yd = y.YuzDurumu(t0)
        bz = Benzetim((time.time() // 60) * 60 + 5 - t0, ayar=SAKIN)
        saat = [t0]
        yon = uy.UyariYoneticisi(saat=lambda: saat[0], kayit=lambda m: None)
        yon.ekle(uy.Uyari("zil", "zil", "Süre doldu: çay", "10 dk zamanlayıcı · dokunun, susar", sure_sn=120))
        renkler, kare_sayisi = {}, 0

        def adim(mono, bitis, **ek):
            nonlocal kare_sayisi
            while mono < bitis:
                saat[0] = mono
                degisen, secilen, aralik = bz.kare(yd, mono, uyari=yon.gorunum(mono), **ek)
                kare_sayisi += 1
                if degisen is not None and len(degisen):
                    kapsam = int(degisen[-1] - degisen[0] + 1)
                    self.assertLessEqual(kapsam, ys.BUYUK_BUTCE, f"@{mono - t0:.2f}: {secilen}")
                    izinli = np.zeros(320, bool)
                    for ad in secilen:
                        for y0, y1 in BOLGELER[ad]:
                            izinli[y0:y1] = True
                    self.assertEqual([int(r) for r in degisen if not izinli[r]], [], f"@{mono - t0:.2f} {secilen}")
                mono += aralik or 1.0
            return mono
        mono = adim(t0, t0 + 8, zaman=(("çay", 300.0),))
        renkler["zil"] = bz.sayfa.yasam.son.renk
        self.assertTrue(bz.sayfa.baslik.endswith("ZİL"))
        self.assertIn("uyari", bz.sayfa.plan.gosterilen["altyazi"][0])
        yon.dokun()
        yon.ekle(uy.Uyari("duyuru", "kritik", "zabbix", "srv1 erişilemiyor. " * 8, kaynak="zabbix"))
        mono = adim(mono, mono + 10)
        renkler["kritik"] = bz.sayfa.yasam.son.renk
        self.assertIn("KRİTİK", bz.sayfa.baslik)
        # 0.5.1: kaynak "çözüldü" dedi: kritik perde kapanır, kısa çözüldü görünümü (yeşil, mutlu → sakin), sonra biter
        biten, gor = yon.coz(lambda u: u.siddet == "kritik", metin="Çözüldü: srv1 erişilemiyor.", kaynak="zabbix")
        self.assertEqual([n for _, n in biten], ["cozuldu"])
        mono = adim(mono, gor.bas + uy.COZULDU_SAKIN_SN - 0.2)
        self.assertIn("ÇÖZÜLDÜ", bz.sayfa.baslik)
        self.assertEqual(bz.sayfa.yasam.ifade, "mutlu")
        renkler["cozuldu"] = bz.sayfa.yasam.son.renk
        mono = adim(mono, gor.bas + uy.COZULDU_SN - 0.1)
        self.assertEqual(bz.sayfa.yasam.ifade, "notr")
        saat[0] = gor.bas + uy.COZULDU_SN
        self.assertEqual([n for _, n in yon.adim()], ["sure"])
        self.assertIsNone(yon.etkin)
        mono = adim(max(mono, saat[0]), saat[0] + 2)
        self.assertNotIn("ÇÖZÜLDÜ", bz.sayfa.baslik)
        yd.uygula({"durum": "konusuyor", "metin": "Yedekler tamam.", "karakter": "maestro",
                   "zarf": (0.6,) * 40, "bas": mono}, mono)
        mono = adim(mono, mono + 5)
        renkler["maestro"] = bz.sayfa.yasam.son.renk
        self.assertTrue(bz.sayfa.sag_baslik(None).startswith("MAESTRO"))
        yd.uygula({"durum": "konusuyor", "karakter": "sensei", "zarf": (0.6,) * 20, "bas": mono}, mono)
        mono = adim(mono, mono + 3)
        renkler["sensei"] = bz.sayfa.yasam.son.renk
        yd.uygula({"durum": "uyku"}, mono)
        mono = adim(mono, mono + 3, zaman=(("çay", 61.0), ("", 900.0)), sessiz=True)
        self.assertIn("ÇAY 01:01 +1", bz.sayfa.sag_baslik(None))
        self.assertEqual(bz.sayfa.sag_renk, tema.VURGU)
        self.assertTrue(bz.sayfa.baslik.endswith("SESSİZ"))
        self.assertEqual(bz.sayfa.yasam.ifade, "uykulu")
        self.assertIsNone(bz.sayfa.replikci.aktif if bz.sayfa.replikci.suruyor(mono) else None)
        # renkler: zil kehribar, kritik kırmızı, Maestro kehribar-beyaz, SENSEI camgöbeği (parlaklığa göre ölçekli)
        def baskin(r):
            return max(range(3), key=lambda i: r[i])
        self.assertEqual(baskin(renkler["kritik"]), 0)
        self.assertGreater(renkler["kritik"][0], 2 * renkler["kritik"][2])
        self.assertEqual(baskin(renkler["cozuldu"]), 1)                  # çözüldü: yeşil
        self.assertGreater(renkler["zil"][0], renkler["zil"][2])
        self.assertGreater(renkler["maestro"][0], renkler["maestro"][2])
        self.assertGreater(renkler["sensei"][2], renkler["sensei"][0])
        self.assertGreater(kare_sayisi, 100)

    def test_konusurken_kare_araligi(self):
        yd = y.YuzDurumu(0.0)
        yd.uygula({"durum": "konusuyor", "zarf": (0.8,) * 50, "bas": 10.0}, 10.0)
        bz = Benzetim((time.time() // 60) * 60 - 10, ayar=SAKIN)
        bz.kare(yd, 10.0)
        _, _, aralik = bz.kare(yd, 10.1)
        self.assertIn(aralik, (gz.ANIM_SN, y.ZARF_ADIM))
        ya = bz.sayfa.yasam
        ya.sonraki_kirpma = ya.sonraki_bakis = math.inf
        for t in (16.0, 17.0, 18.0):                # zarf bitti, olay yok → 1 Hz
            _, _, aralik = bz.kare(yd, t)
        self.assertIsNone(aralik)


if __name__ == "__main__":
    unittest.main()
