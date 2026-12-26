"""AYAR sayfası: PIN korumalı ayarlar (Wi-Fi, ekran döngüsü, yüz ve replikler, cihaz, bağlantı, ses yeri).

Erişim: sayfa göstergesinin sonundaki sayfa (kaydırarak ya da kalibrasyonsuzken dokunarak gelinir). Dokunmatik kalibre
değilse PIN tuş takımı ve klavye isabet edemez: sayfa önce kalibrasyonu ister (ekrana 3 sn basılı tutmak; kalibrasyon
PIN istemez, bitince bu sayfaya dönülür). PIN /etc/sensei/ayarlar-pin özetiyle doğrulanır (sensei/pin.py).

Ekranlar: kalibrasyonsuz, pin_yok, kilit (PIN) → menu → wifi (tarama, parola + klavye, bağlanıyor, sonuç, kayıtlı),
dongu, yuz, cihaz (saat dilimi), baglanti, ses (yer tutucu); ortak onay ve bilgi pencereleri.

Kurallar: sayfadan çıkınca (kaydırma, başka sayfa) ve 60 sn dokunulmazsa kilitlenir, ana sayfaya dönülür (uygulama
zaman_asimi() ile sorar); Wi-Fi işlemi sürerken (mesgul) bu süre işlemez. Sayfa açıkken bekleme döngüsü ve replikler
durur, yüzün uyanması sayfayı değiştirmez (yuzu_engelle). Ayarlar ayar.json'a yazılır ve yeniden başlatmadan uygulanır
(uygulama.ayar_degistir). Parola ve PIN hiçbir yere (günlük, ayar.json, denetim durumu) yazılmaz.

Uzun işler (Wi-Fi, saat dilimi, bağlantı bilgisi, yeniden başlatma) ayrı iş parçacığında; sonuçları hazirla()
ana iş parçacığında işler. Uygulama arayüzü (eylemci): ayar_degistir, kalibrasyonu_baslat, renk_goster,
ekrani_yeniden_baslat, cihaz_komutu, saat_dilimi_ayarla, saat_dilimi.
"""

import os
import subprocess
import threading
import time
from dataclasses import dataclass

from .. import SURUM, ayarlar as ay, klavye as kv, pin as pn, tema
from ..veri import guc_coz, sinyal_seviyesi, sure_metni
from ..zaman import ayristir as zay
from .temel import Sayfa

ZAMAN_ASIMI_SN = 60.0
ZAMAN_SATIR = 3              # Zamanlayıcılar ekranında görünen kayıt
HIZLI_DK = (1, 5, 10, 15, 30)
VURGU_SN = 0.3
SATIR_SAYISI = 5             # listelerde görünen satır
GERI = (6, 262, 474, 298)    # alt şerit düğmesi


@dataclass
class Dugme:
    ad: str
    kutu: tuple              # (x0, y0, x1, y1), kenarlar dahil
    etiket: str = ""
    tur: str = "normal"      # normal | birincil | secili | uyari | tehlike | pasif (basılmaz) | soluk (basılır)
    alt: str = ""            # ikinci satır (küçük)
    boy: int = 14
    gizli: bool = False      # isabet alanı var, çizilmez (liste satırları)


def _icinde(k, x, y, pay=0):
    return k[0] - pay <= x <= k[2] + pay and k[1] - pay <= y <= k[3] + pay


def isabet(dugmeler, x, y, pay=10):
    """İçine düşülen düğme; yoksa pay içinde en yakını (kutu kenarına uzaklık)."""
    for g in dugmeler:
        if _icinde(g.kutu, x, y):
            return g
    en, en_u = None, None
    for g in dugmeler:
        x0, y0, x1, y1 = g.kutu
        u = max(x0 - x, 0, x - x1) + max(y0 - y, 0, y - y1)
        if u <= pay and (en_u is None or u < en_u):
            en, en_u = g, u
    return en


class _Is:
    """Arka plan işi: fn(is_) çalışır; sonuç/hata ana iş parçacığında hazirla() ile işlenir."""

    def __init__(self, ad, fn, bitince, esli=False):
        self.ad, self.fn, self.bitince = ad, fn, bitince
        self.ilerleme = ""
        self.bas = time.monotonic()
        self.sonuc = self.hata = None
        self.bitti = False
        if esli:
            self._calis()
        else:
            threading.Thread(target=self._calis, name="ayar-" + ad, daemon=True).start()

    def _calis(self):
        try:
            self.sonuc = self.fn(self)
        except Exception as e:      # noqa: BLE001 — ekranda gösterilir
            self.hata = e
        self.bitti = True


def _sinyal_seviye(yuzde):
    return 4 if yuzde >= 75 else 3 if yuzde >= 55 else 2 if yuzde >= 35 else 1 if yuzde >= 15 else 0


def _komut(argv, sure=10):
    try:
        p = subprocess.run(argv, capture_output=True, text=True, timeout=sure, env=dict(os.environ, LC_ALL="C"))
        return p.returncode, p.stdout.strip(), p.stderr.strip()
    except (OSError, subprocess.SubprocessError) as e:
        return 127, "", type(e).__name__


def baglanti_bilgisi(masa_soketi="/run/maestro-ajan/masa.sock"):
    """Maestro ajanı ve tünel (salt bilgi): servis durumları + ajanın masa soketinden merkez bağlantısı."""
    bilgi = {"ajan_servis": _komut(["systemctl", "is-active", "maestro-ajan"])[1] or "?",
             "tunel_servis": _komut(["systemctl", "is-active", "cloudflared"])[1] or "?",
             "tunel_acilista": _komut(["systemctl", "is-enabled", "cloudflared"])[1] or "?",
             "ajan": None, "ajan_hata": None}
    try:
        import asyncio
        from ..ses.bilet import YerelMasa

        async def sor():
            async with YerelMasa(masa_soketi) as m:
                return await asyncio.wait_for(m.durum(), 5)
        bilgi["ajan"] = asyncio.run(sor())
    except Exception as e:          # noqa: BLE001
        bilgi["ajan_hata"] = getattr(e, "neden", None) or type(e).__name__
    return bilgi


class Ayar(Sayfa):
    ad = "ayar"
    yuzu_engelle = True          # açıkken yüzün uyanması sayfayı değiştirmez

    def __init__(self, wifi=None, pin_yolu=None, saat=time.monotonic, esli=False, bilgi_toplayici=None):
        if wifi is None:
            from ..wifi import Wifi
            wifi = Wifi()
        self.wifi = wifi
        self.pin_yolu = pin_yolu or pn.PIN_YOLU
        self.saat = saat
        self.esli = esli             # sınama: işler hemen (aynı iş parçacığında) çalışır
        self.bilgi_toplayici = bilgi_toplayici or baglanti_bilgisi
        self.e = None                # eylemci (uygulama)
        self.ekran = "kilit"
        self.acik = False
        self.pin_girdi = ""
        self.kilit = pn.PinKilidi(yol=os.path.join(os.path.dirname(self.pin_yolu), pn.KILIT_ADI), simdi=self.saat())
        self.pin_ileti = ("PIN girin", tema.SOLUK)
        self.son_dokunus = saat()
        self.is_ = None
        self.agl = []
        self.profiller = []
        self.kaydirma = 0
        self.liste_hata = ""
        self.klavye = kv.Klavye()
        self.goster = False
        self.secili = None           # seçilen ağ (wifi.Ag)
        self.wifi_sonuc = None       # son geçiş sonucu (wifi.Sonuc)
        self.pencere = None          # onay/bilgi: {"tur", "baslik", "satirlar", "evet", "eylem", "donus", "renk"}
        self.bilgi = None            # bağlantı ekranı
        self.ileti = ""              # alt bilgi satırı (cihaz, saat dilimi)
        self._vurgu = (None, -1.0)
        self._son_b = None
        self._pin_onbellek = None

    # ------------------------------------------------------------ uygulama kancaları
    def uygulamaya_bagla(self, eylemci):
        self.e = eylemci

    @property
    def baslik(self):
        adlar = {"menu": "", "wifi": "WI-FI", "tarama": "WI-FI · AĞLAR", "parola": "WI-FI · PAROLA",
                 "baglaniyor": "WI-FI", "sonuc": "WI-FI", "kayitli": "WI-FI · KAYITLI", "dongu": "EKRAN DÖNGÜSÜ",
                 "yuz": "YÜZ VE REPLİKLER", "cihaz": "CİHAZ", "saat_dilimi": "CİHAZ · SAAT DİLİMİ",
                 "baglanti": "BAĞLANTI", "ses": "SES", "zaman": "ZAMANLAYICILAR"}
        alt = adlar.get(self.ekran, "") if self.acik else ""
        return "AYARLAR" + (" · " + alt if alt else "")

    @property
    def tam_ekran(self):
        """Klavye ekranında sayfa noktaları ve köşeler çizilmez (alan klavyenin)."""
        return self.acik and self.ekran == "parola"

    @property
    def gizli_dokunus(self):
        """Dokunuş yeri günlüğe yazılmaz: PIN tuş takımı ya da parola klavyesi açık."""
        return not self.acik or self.ekran == "parola"

    def acildi(self):
        self.son_dokunus = self.saat()

    def ayrildi(self):
        """Sayfadan çıkıldı: kilitlenir, girilen PIN ve parola silinir."""
        self.kilitle()

    def kilitle(self):
        self.acik = False
        self.ekran = "kilit"
        self.pin_girdi = ""
        self.klavye.temizle()
        self.goster = False
        self.pencere = None
        self.pin_ileti = ("PIN girin", tema.SOLUK)

    def mesgul(self):
        return self.is_ is not None and not self.is_.bitti and self.is_.ad in ("baglan", "cihaz", "saat_dilimi")

    def zaman_asimi(self, simdi):
        if self.mesgul():
            return False
        return simdi - self.son_dokunus > ZAMAN_ASIMI_SN

    def kaydirma_serbest(self):
        """Yatay kaydırma sayfa değiştirsin mi: yalnız kilit ve menü ekranında (yazarken yanlışlıkla çıkılmasın)."""
        return not self.acik or self.ekran == "menu"

    def aralik(self, b):
        if self.ekran == "ses":
            return 0.2                  # 0.7.1: canlı düzey çubuğu
        if self.is_ is not None and not self.is_.bitti:
            return 0.25
        if self.is_ is not None and self.is_.bitti:
            return 0.05
        kalan = self._vurgu[1] + VURGU_SN - self.saat()
        if kalan > 0:
            return max(0.03, kalan)
        return None

    def ozet(self):
        """Denetim `durum` için (gizli değer yok)."""
        return {"ekran": self._etkin_ekran(self._son_b) if self._son_b else self.ekran, "acik": self.acik,
                "is": None if self.is_ is None else {"ad": self.is_.ad, "bitti": self.is_.bitti,
                                                     "ilerleme": self.is_.ilerleme},
                "kilit_kalan_sn": round(self.kilit.kalan(self.saat()), 1), "yanlis": self.kilit.yanlis,
                "parola_uzunluk": len(self.klavye.metin), "liste": len(self.agl),
                "wifi_sonuc": None if self.wifi_sonuc is None else
                {k: v for k, v in self.wifi_sonuc.sozluk().items() if k != "olaylar"}}

    # ------------------------------------------------------------ yardımcılar
    def _kalibre(self, b):
        dm = (b.ayar or {}).get("dokunmatik") if b is not None else None
        return bool(dm and dm.get("matris"))

    def _etkin_ekran(self, b):
        if b is not None and not self._kalibre(b):
            return "kalibrasyonsuz"
        if not self.acik:
            return "kilit" if self._pin_durumu() == "tamam" else "pin_yok"
        return self.ekran

    def _pin_durumu(self):
        """PIN dosyasının durumu (2 sn önbellek: her karede dosya okunmasın; pin_ayarla sonrası kendiliğinden)."""
        simdi = self.saat()
        if self._pin_onbellek is None or simdi - self._pin_onbellek[1] > 2.0:
            self._pin_onbellek = (pn.oku(self.pin_yolu)[1], simdi)
        return self._pin_onbellek[0]

    def _is_baslat(self, ad, fn, bitince):
        self.is_ = _Is(ad, fn, bitince, esli=self.esli)

    def _git(self, ekran):
        self.ekran = ekran
        self.kaydirma = 0

    def _pencere(self, baslik, satirlar, evet=None, eylem=None, donus=None, renk=tema.VURGU):
        self.pencere = {"baslik": baslik, "satirlar": list(satirlar), "evet": evet, "eylem": eylem,
                        "donus": donus or self.ekran, "renk": renk}
        self.ekran = "pencere"

    def _ayar(self, degisiklik):
        if self.e is not None:
            self.e.ayar_degistir(degisiklik)

    # ------------------------------------------------------------ hazırla: biten işler
    def hazirla(self, b):
        self._son_b = b
        for _ in range(3):          # bitince yeni iş başlatabilir (unut → listeyi yenile)
            i = self.is_
            if i is None or not i.bitti:
                break
            self.is_ = None
            try:
                i.bitince(i.sonuc, i.hata)
            except Exception as e:  # noqa: BLE001
                self._pencere("HATA", [type(e).__name__], renk=tema.KOTU, donus="menu")

    # ------------------------------------------------------------ düğmeler (geometri: çizim ve isabet ortak)
    def dugmeler(self, b):
        ekran = self._etkin_ekran(b)
        f = getattr(self, "_d_" + ekran, None)
        return f(b) if f else []

    def _d_pin_yok(self, b):
        return [Dugme("cik", GERI, "‹ ÇIK")]

    def _d_kilit(self, b):
        g = []
        for i, et in enumerate(["1", "2", "3", "4", "5", "6", "7", "8", "9", "SİL", "0", "TAMAM"]):
            r, c = divmod(i, 3)
            x0, y0 = 170 + c * 104, 30 + r * 68
            ad = {"SİL": "sil", "TAMAM": "tamam"}.get(et, "r" + et)
            tur = "birincil" if et == "TAMAM" else "normal"
            g.append(Dugme(ad, (x0, y0, x0 + 96, y0 + 62), et, tur, boy=24 if et.isdigit() else 14))
        g.append(Dugme("cik", (6, 248, 160, 296), "‹ ÇIK"))
        return g

    def _d_menu(self, b):
        du, a = b.durum, b.ayar
        wifi_alt = (du.wifi_ssid or "bağlı değil") + (f" · {du.wifi_dbm} dBm" if du.wifi_dbm is not None else "")
        kip, yuz_sn, saat_sn, _ = ay.dongu_oku(a)
        dongu_alt = _tr_kucuk(dict(ay.DONGU_KIPLERI)[kip]) + (f" · {yuz_sn}/{saat_sn} sn" if kip == "yuz_saat" else "")
        rep = ay.REPLIK_ARALIK[ay.replik_aralik_no(a)][0]
        yuz_alt = (f"replik {rep}" if a.get("replik", True) else "replik kapalı") + \
            (" · gece sessiz" if ay.gece_oku(a)[0] == "sessiz" else "")
        s = b.sistem.olc() if b.sistem is not None else {}
        t = s.get("sicaklik")
        cihaz_alt = f"{SURUM}" + (f" · {t:.0f} °C" if t is not None else "")
        bag_alt = "Maestro " + ("tanımlı değil" if not du.maestro_url else "bağlı" if du.maestro_bagli
                                else "kopuk" if du.maestro_bagli is False else "?")
        zl = self._zaman_listesi()
        zaman_alt = (f"{len(zl)} bekliyor · " + _zaman_kisa(zl[0])) if zl else "bekleyen yok"
        hucre = [("wifi", "WI-FI", wifi_alt, "normal"), ("dongu", "EKRAN DÖNGÜSÜ", dongu_alt, "normal"),
                 ("yuz", "YÜZ VE REPLİKLER", yuz_alt, "normal"), ("cihaz", "CİHAZ", cihaz_alt, "normal"),
                 ("baglanti", "BAĞLANTI", bag_alt, "normal"), ("zaman", "ZAMANLAYICILAR", zaman_alt, "normal"),
                 ("ses", "SES", "mikrofon " + _tr_kucuk(ay.MIK_DUYARLILIK[ay.mik_duyarlilik_no(a)][1])
                  + f" · pencere {int(a.get('dinleme_pencere_sn', 40))} sn", "normal")]
        sd = self._sessiz_durumu()
        if sd is not None:      # sessiz kip aç/kapa (menüde doğrudan; ayrı ekran yok)
            alt = ("AÇIK · " + (time.strftime("%H:%M'e dek", time.localtime(sd["bitis"])) if sd.get("bitis")
                                else "süresiz")) if sd.get("sessiz") else "kapalı · dokun: aç"
            hucre.append(("!sessiz_kip", "SESSİZ KİP", alt, "secili" if sd.get("sessiz") else "normal"))
        g = []
        for i, (ad, et, alt, tur) in enumerate(hucre):
            r, c = divmod(i, 2)
            x0, y0 = (6, 244)[c], 30 + r * 56
            g.append(Dugme(ad[1:] if ad.startswith("!") else "m_" + ad, (x0, y0, x0 + 230, y0 + 52), et, tur, alt,
                           boy=14))
        g.append(Dugme("kilitle", (6, 260, 474, 298), "KİLİTLE VE ÇIK"))
        return g

    def _d_wifi(self, b):
        return [Dugme("tara", (6, 158, 236, 204), "AĞLARI TARA", "birincil"),
                Dugme("kayitli", (244, 158, 474, 204), "KAYITLI AĞLAR"),
                Dugme("geri_menu", GERI, "‹ GERİ")]

    def _liste_dugmeleri(self, n, onek):
        g = []
        for i in range(min(SATIR_SAYISI, max(0, n - self.kaydirma))):
            y0 = 30 + i * 46
            g.append(Dugme(f"{onek}{self.kaydirma + i}", (6, y0, 406, y0 + 42), gizli=True))
        ust = "pasif" if self.kaydirma == 0 else "normal"
        alt = "pasif" if self.kaydirma + SATIR_SAYISI >= n else "normal"
        g += [Dugme("yukari", (414, 30, 474, 140), "", ust), Dugme("asagi", (414, 146, 474, 256), "", alt)]
        return g

    def _d_tarama(self, b):
        g = [] if self.is_ is not None else self._liste_dugmeleri(len(self.agl), "ag_")
        return g + [Dugme("geri_wifi", (6, 262, 236, 298), "‹ GERİ"),
                    Dugme("yeniden_tara", (244, 262, 474, 298), "YENİDEN TARA",
                          "pasif" if self.is_ is not None else "normal")]

    def _d_kayitli(self, b):
        g = [] if self.is_ is not None else self._liste_dugmeleri(len(self.profiller), "pr_")
        return g + [Dugme("geri_wifi", GERI, "‹ GERİ")]

    def _d_parola(self, b):
        from ..wifi import parola_gecerli
        return [Dugme("iptal", (4, 28, 96, 64), "‹ İPTAL", boy=13),
                Dugme("goster", (372, 28, 476, 64), "GİZLE" if self.goster else "GÖSTER",
                      "secili" if self.goster else "normal", boy=13),
                Dugme("baglan", (372, 68, 476, 108), "BAĞLAN",
                      "birincil" if parola_gecerli(self.klavye.metin) else "pasif", boy=13)]

    def _d_baglaniyor(self, b):
        return []

    def _d_sonuc(self, b):
        return [Dugme("tamam_wifi", GERI, "TAMAM", "birincil")]

    def _stepper(self, ad, y, etkin=True, x_eksi=232):
        tur = "normal" if etkin else "pasif"
        return [Dugme(ad + "-", (x_eksi, y, x_eksi + 64, y + 44), "−", tur, boy=22),
                Dugme(ad + "+", (410, y, 474, y + 44), "+", tur, boy=22)]

    def _d_dongu(self, b):
        kip, _, _, _ = ay.dongu_oku(b.ayar)
        g = []
        for i, (k, et) in enumerate(ay.DONGU_KIPLERI):
            x0 = 6 + i * 158
            g.append(Dugme("kip_" + k, (x0, 30, x0 + 152, 76), et, "secili" if k == kip else "normal", boy=13))
        g += self._stepper("yuz_sn", 88, kip == "yuz_saat")
        g += self._stepper("saat_sn", 142, kip == "yuz_saat")
        g += self._stepper("donus", 196)
        return g + [Dugme("geri_menu", GERI, "‹ GERİ")]

    def _d_yuz(self, b):
        a = b.ayar
        rep = bool(a.get("replik", True))
        gece, _, _ = ay.gece_oku(a)
        g = [Dugme("replik", (6, 30, 196, 72), "REPLİK", "secili" if rep else "normal", "AÇIK" if rep else "KAPALI",
                   boy=13)]
        g += [Dugme("aralik-", (246, 30, 304, 72), "−", "normal" if rep else "pasif", boy=22),
              Dugme("aralik+", (416, 30, 474, 72), "+", "normal" if rep else "pasif", boy=22)]
        g.append(Dugme("gece", (6, 80, 196, 122), "GECE SESSİZLİĞİ", "secili" if gece == "sessiz" else "normal",
                       {"kapali": "KAPALI", "sessiz": "AÇIK", "seyrek": "SEYREK"}[gece], boy=13))
        etkin = "normal" if gece != "kapali" else "pasif"
        g += [Dugme("gbas-", (112, 130, 160, 172), "−", etkin, boy=22),
              Dugme("gbas+", (206, 130, 254, 172), "+", etkin, boy=22),
              Dugme("gbit-", (332, 130, 380, 172), "−", etkin, boy=22),
              Dugme("gbit+", (426, 130, 474, 172), "+", etkin, boy=22)]
        for i, (k, et) in enumerate(ay.GOZ_AYARLARI):
            x0 = 6 + i * 118
            acik = bool(a.get(k, True))
            g.append(Dugme(k, (x0, 200, x0 + 112, 248), et, "secili" if acik else "normal", "AÇIK" if acik else "KAPALI",
                           boy=13))
        return g + [Dugme("geri_menu", GERI, "‹ GERİ")]

    def _d_cihaz(self, b):
        hucre = [("saat_dilimi", "SAAT DİLİMİ", "normal"), ("kalibre", "DOKUNMATİK AYARI", "normal"),
                 ("renk", "RENK SINAMASI", "normal"), ("ekran_yeniden", "EKRANI YENİDEN BAŞLAT", "normal"),
                 ("cihaz_yeniden", "CİHAZI YENİDEN BAŞLAT", "uyari"), ("kapat", "CİHAZI KAPAT", "tehlike")]
        g = []
        for i, (ad, et, tur) in enumerate(hucre):
            r, c = divmod(i, 2)
            x0, y0 = (6, 244)[c], 106 + r * 50
            g.append(Dugme(ad, (x0, y0, x0 + 230, y0 + 44), et, tur, boy=13))
        return g + [Dugme("geri_menu", GERI, "‹ GERİ")]

    def _d_saat_dilimi(self, b):
        simdiki = self.e.saat_dilimi() if self.e is not None else ""
        g = []
        dilimler = ay.saat_dilimleri(simdiki)
        adim, boy = (52, 46) if len(dilimler) <= 3 else (41, 37)      # alttaki ileti satırına (y 236) taşmasın
        for i, tz in enumerate(dilimler):
            g.append(Dugme("tz_" + tz, (6, 74 + i * adim, 474, 74 + boy + i * adim), tz,
                           "secili" if tz == simdiki else "normal"))
        return g + [Dugme("geri_cihaz", GERI, "‹ GERİ")]

    def _d_baglanti(self, b):
        return [Dugme("yenile_bilgi", (6, 262, 236, 298), "YENİLE", "pasif" if self.is_ else "normal"),
                Dugme("geri_menu", (244, 262, 474, 298), "‹ GERİ")]

    def _sessiz_durumu(self):
        f = getattr(self.e, "sessiz_durum", None)
        try:
            v = f() if f else None
        except Exception:               # noqa: BLE001
            return None
        return v if isinstance(v, dict) else None

    def _zaman_listesi(self):
        f = getattr(self.e, "zaman_liste", None)
        try:
            v = f() if f else []
        except Exception:               # noqa: BLE001 — ekranı bozmasın
            return []
        return [k for k in v if isinstance(k, dict) and "id" in k] if isinstance(v, list) else []

    def _d_zaman(self, b):
        g = []
        for i, k in enumerate(self._zaman_listesi()[:ZAMAN_SATIR]):
            y0 = 30 + i * 44
            g.append(Dugme(f"zm_{k['id']}", (6, y0, 474, y0 + 40), gizli=True))
        etkin = "birincil" if getattr(self.e, "zaman_kur_sure", None) else "pasif"
        for i, dk in enumerate(HIZLI_DK):
            x0 = 6 + i * 94
            g.append(Dugme(f"hz_{dk}", (x0, 196, x0 + 90, 250), f"{dk} DK", etkin, boy=15))
        return g + [Dugme("geri_menu", GERI, "‹ GERİ")]

    def _d_ses(self, b):
        return self._stepper("mik_duy", 32) + self._stepper("pencere", 84) + [Dugme("geri_menu", GERI, "‹ GERİ")]

    def _d_pencere(self, b):
        p = self.pencere or {}
        if p.get("evet"):
            tur = "tehlike" if p.get("renk") == tema.KOTU else "uyari" if p.get("renk") == tema.UYARI else "birincil"
            return [Dugme("p_iptal", (36, 196, 234, 244), "İPTAL"), Dugme("p_evet", (246, 196, 444, 244), p["evet"], tur)]
        return [Dugme("p_tamam", (36, 196, 444, 244), "TAMAM", "birincil")]

    # ------------------------------------------------------------ dokunma
    def dokun(self, x, y, b):
        self.son_dokunus = self.saat()
        b = b if b is not None else self._son_b
        ekran = self._etkin_ekran(b)
        if ekran == "kalibrasyonsuz":
            return False        # uygulama kalibrasyonsuz dokunuşu buraya getirmez; yine de: sonraki sayfa
        if ekran == "parola":
            t = kv.bul(self.klavye.katman, x, y)
            if t is not None:
                self.klavye.bas(t)
                self._vurgu = ("tus", self.saat())
                return True
        g = isabet(self.dugmeler(b), x, y)
        if g is None or g.tur == "pasif":
            return True
        self._vurgu = (g.ad, self.saat())
        self._eylem(g.ad, b)
        return True

    def dikey_kaydir(self, dy):
        """Listelerde dikey kaydırma (dy < 0: yukarı sürükleme = aşağı in)."""
        if self.ekran in ("tarama", "kayitli") and self.acik:
            n = len(self.agl) if self.ekran == "tarama" else len(self.profiller)
            adim = max(1, int(abs(dy) // 46))
            self._kaydir(-adim if dy > 0 else adim, n)
            self.son_dokunus = self.saat()
            return True
        return False

    def _kaydir(self, adim, n):
        self.kaydirma = max(0, min(max(0, n - SATIR_SAYISI), self.kaydirma + adim))

    def _eylem(self, ad, b):
        a = b.ayar if b is not None else {}
        # --- kilit
        if ad.startswith("r") and ad[1:].isdigit() and len(ad) == 2:
            if len(self.pin_girdi) < pn.UZUNLUK[1]:
                self.pin_girdi += ad[1]
            return
        if ad == "sil":
            self.pin_girdi = self.pin_girdi[:-1]
            return
        if ad == "tamam":
            self._pin_dene()
            return
        if ad == "cik":
            self.kilitle()
            if self.e is not None:
                self.e.ana_sayfaya_don()
            return
        # --- menü
        if ad == "kilitle":
            self.kilitle()
            if self.e is not None:
                self.e.ana_sayfaya_don()
            return
        if ad == "sessiz_kip":
            f = getattr(self.e, "sessiz_degistir", None)
            if f:
                f()
            return
        if ad.startswith("m_"):
            hedef = ad[2:]
            self.ileti = ""
            self._git(hedef)
            if hedef == "baglanti":
                self._bilgi_topla()
            return
        if ad == "geri_menu":
            self._git("menu")
            return
        if ad in ("pencere-", "pencere+"):
            dg = ay.pencere_sn(a, -1 if ad.endswith("-") else +1)
            self._ayar(dg)
            f = getattr(self.e, "ses_pencere", None)
            if f:
                f(dg["dinleme_pencere_sn"])
            return
        if ad in ("mik_duy-", "mik_duy+"):
            dg = ay.mik_duyarlilik(a, -1 if ad.endswith("-") else +1)
            self._ayar(dg)
            f = getattr(self.e, "ses_duyarlilik", None)
            if f:
                f(dg["mik_duyarlilik"])
            return
        if ad in ("geri_wifi", "tamam_wifi"):
            self._git("wifi")
            return
        # --- Wi-Fi
        if ad in ("tara", "yeniden_tara"):
            self._tara()
            return
        if ad == "kayitli":
            self._profilleri_yukle()
            return
        if ad == "yukari":
            self._kaydir(-SATIR_SAYISI + 1, len(self.agl if self.ekran == "tarama" else self.profiller))
            return
        if ad == "asagi":
            self._kaydir(SATIR_SAYISI - 1, len(self.agl if self.ekran == "tarama" else self.profiller))
            return
        if ad.startswith("ag_"):
            self._ag_sec(self.agl[int(ad[3:])])
            return
        if ad.startswith("pr_"):
            self._profil_sec(self.profiller[int(ad[3:])])
            return
        if ad == "iptal":
            self.klavye.temizle()
            self.goster = False
            self._git("tarama")
            return
        if ad == "goster":
            self.goster = not self.goster
            return
        if ad == "baglan":
            self._baglan_parola()
            return
        # --- ekran döngüsü
        if ad.startswith("kip_"):
            self._ayar(ay.dongu_kip(a, ad[4:]))
            return
        if ad in ("yuz_sn-", "yuz_sn+", "saat_sn-", "saat_sn+", "donus-", "donus+"):
            anahtar = {"yuz_sn": "yuz_dongu_yuz_sn", "saat_sn": "yuz_dongu_saat_sn", "donus": "bekleme_donus_sn"}
            self._ayar(ay.dongu_sure(a, anahtar[ad[:-1]], +1 if ad[-1] == "+" else -1))
            return
        # --- yüz ve replikler
        if ad == "replik":
            self._ayar(ay.degistir(a, "replik"))
            return
        if ad in ("aralik-", "aralik+"):
            self._ayar(ay.replik_aralik(a, +1 if ad[-1] == "+" else -1))
            return
        if ad == "gece":
            self._ayar(ay.gece_degistir(a))
            return
        if ad in ("gbas-", "gbas+", "gbit-", "gbit+"):
            self._ayar(ay.gece_saat(a, 0 if ad.startswith("gbas") else 1, +1 if ad[-1] == "+" else -1))
            return
        if ad in dict(ay.GOZ_AYARLARI):
            self._ayar(ay.degistir(a, ad))
            return
        # --- cihaz
        if ad == "saat_dilimi":
            self.ileti = ""
            self._git("saat_dilimi")
            return
        if ad == "geri_cihaz":
            self._git("cihaz")
            return
        if ad.startswith("tz_"):
            tz = ad[3:]
            self._pencere("SAAT DİLİMİ", [f"Saat dilimi {tz} olsun mu?", "Saat ve tarih hemen değişir."], "DEĞİŞTİR",
                          lambda: self._saat_dilimi(tz), donus="saat_dilimi", renk=tema.UYARI)
            return
        if ad == "kalibre":
            if self.e is not None:
                self.e.kalibrasyonu_baslat(donus=True)
            return
        if ad == "renk":
            if self.e is not None:
                self.e.renk_goster(10)
            return
        if ad == "ekran_yeniden":
            self._pencere("EKRANI YENİDEN BAŞLAT", ["Ekran servisi yeniden başlar (~5 sn).", "Ayarlar kilitlenir."],
                          "BAŞLAT", lambda: self.e and self.e.ekrani_yeniden_baslat(), donus="cihaz", renk=tema.UYARI)
            return
        if ad == "cihaz_yeniden":
            self._pencere("EMİN MİSİNİZ?", ["Cihaz yeniden başlatılacak.", "Ekran ve SSH ~1 dk gider."], "YENİDEN BAŞLAT",
                          lambda: self._cihaz("reboot"), donus="cihaz", renk=tema.UYARI)
            return
        if ad == "kapat":
            self._pencere("EMİN MİSİNİZ?", ["Cihaz kapatılacak.", "Yeniden açmak için güç kablosunu",
                                            "çıkarıp takmak gerekir."], "KAPAT",
                          lambda: self._cihaz("poweroff"), donus="cihaz", renk=tema.KOTU)
            return
        # --- zamanlayıcılar
        if ad.startswith("hz_") and ad[3:].isdigit():
            f = getattr(self.e, "zaman_kur_sure", None)
            if f:
                tamam, metin = f(int(ad[3:]) * 60)
                self.ileti = metin if tamam else f"Kurulamadı: {metin}"
            return
        if ad.startswith("zm_") and ad[3:].isdigit():
            kimlik = int(ad[3:])
            k = next((x for x in self._zaman_listesi() if x["id"] == kimlik), None)
            ad_ = _zaman_kisa(k) if k else f"#{kimlik}"
            self._pencere("İPTAL EDİLSİN Mİ?", [f"#{kimlik} {ad_}", "Kayıt silinir, çalmaz."], "İPTAL ET",
                          lambda: self._zaman_iptal(kimlik), donus="zaman", renk=tema.UYARI)
            return
        # --- bağlantı
        if ad == "yenile_bilgi":
            self._bilgi_topla()
            return
        # --- pencere
        if ad == "p_iptal" or ad == "p_tamam":
            p = self.pencere or {}
            self.pencere = None
            self.ekran = p.get("donus", "menu")
            return
        if ad == "p_evet":
            p = self.pencere or {}
            self.pencere = None
            self.ekran = p.get("donus", "menu")
            if p.get("eylem"):
                p["eylem"]()
            return

    # ------------------------------------------------------------ PIN
    def _pin_dene(self):
        satir, durum = pn.oku(self.pin_yolu)
        if durum != "tamam":
            self.pin_girdi = ""
            self.pin_ileti = ({"yok": "PIN tanımlı değil", "okunamadi": "PIN dosyası okunamadı",
                               "bozuk": "PIN dosyası bozuk"}[durum], tema.KOTU)
            return
        girdi, self.pin_girdi = self.pin_girdi, ""
        if not girdi:
            return
        sonuc, kalan = self.kilit.dene(girdi, satir, self.saat())
        if sonuc == "dogru":
            self.acik = True
            self._git("menu")
            self.pin_ileti = ("PIN girin", tema.SOLUK)
            print("ayarlar: PIN doğru, ayarlar açıldı", flush=True)
        elif sonuc == "yanlis":
            self.pin_ileti = (f"Yanlış PIN · {self.kilit.kalan_hak()} hak", tema.UYARI)
            print(f"ayarlar: yanlış PIN ({self.kilit.yanlis}. ardışık)", flush=True)
        else:
            self.pin_ileti = ("Kilitli", tema.KOTU)
            print(f"ayarlar: yanlış PIN, {kalan:.0f} sn kilit", flush=True)

    # ------------------------------------------------------------ Wi-Fi işleri
    def _tara(self):
        self._git("tarama")
        self.liste_hata = ""

        def bitince(sonuc, hata):
            if hata is not None:
                self.agl, self.liste_hata = [], str(hata) or type(hata).__name__
            else:
                self.agl = sonuc
            self.kaydirma = 0
        self._is_baslat("tara", lambda i: self.wifi.tara(True), bitince)

    def _profilleri_yukle(self):
        self._git("kayitli")
        self.liste_hata = ""

        def bitince(sonuc, hata):
            self.profiller = [] if hata is not None else sorted(sonuc, key=lambda p: (not p.aktif, -p.oncelik, p.ad))
            self.liste_hata = "" if hata is None else (str(hata) or type(hata).__name__)
        self._is_baslat("kayitli", lambda i: self.wifi.profiller(), bitince)

    def _ag_sec(self, g):
        self.secili = g
        if g.bagli:
            self._pencere("BAĞLI AĞ", [g.ssid, "Yeniden bağlanılsın mı? Bağlantı birkaç", "saniye kopar; olmazsa geri dönülür."],
                          "BAĞLAN", lambda: self._baslat_gecis(g, kip="yeniden"), donus="tarama")
        elif g.kayitli:
            self._pencere("KAYITLI AĞ", [g.ssid, "Kayıtlı profille bağlanılsın mı?",
                                         f"{int(self.wifi.gecis_sn)} sn'de doğrulanamazsa eski ağa dönülür."],
                          "BAĞLAN", lambda: self._baslat_gecis(g, kip="kayitli"), donus="tarama")
        elif g.tur in ("kurumsal", "wep"):
            self._pencere("DESTEKLENMİYOR", [g.ssid, "Bu ağ türü (kurumsal/WEP) buradan", "kurulamaz."], donus="tarama",
                          renk=tema.UYARI)
        elif g.tur == "acik":
            self._pencere("AÇIK AĞ", [g.ssid, "Parolasız ağ. Bağlanılsın mı?",
                                      f"{int(self.wifi.gecis_sn)} sn'de doğrulanamazsa eski ağa dönülür."],
                          "BAĞLAN", lambda: self._baslat_gecis(g), donus="tarama", renk=tema.UYARI)
        else:
            self.klavye = kv.Klavye()
            self.goster = False
            self._git("parola")

    def _baglan_parola(self):
        from ..wifi import parola_gecerli
        parola = self.klavye.metin
        if self.secili is None or not parola_gecerli(parola):
            return
        self.klavye.temizle()       # ekran tamponunda kalmasın; iş parçacığına yalnız değer gider
        self.goster = False
        self._baslat_gecis(self.secili, parola=parola)

    def _baslat_gecis(self, g, parola=None, kip="yeni"):
        """kip: yeni (yeni profil; parola ya da açık ağ) | kayitli (SSID'nin kayıtlı profili) | yeniden (bağlı ağ)."""
        from ..wifi import Sonuc
        self._git("baglaniyor")
        self.wifi_sonuc = None
        print(f"ayarlar: Wi-Fi geçişi başladı → {g.ssid!r} ({kip}, {g.tur})", flush=True)

        def is_(i):
            def ilerle(evre):
                i.ilerleme = evre
            if kip == "yeniden":
                return self.wifi.yeniden_baglan(ilerle)
            if kip == "kayitli":
                profil = next((p for p in self.wifi.profiller() if p.ssid == g.ssid), None)
                if profil is None:
                    return Sonuc("hata", "kayıtlı profil bulunamadı", g.ssid)
                return self.wifi.profille_baglan(profil, ilerle)
            return self.wifi.baglan(g.ssid, parola, g.tur, ilerleme=ilerle)

        def bitince(sonuc, hata):
            if hata is not None:
                sonuc = Sonuc("hata", type(hata).__name__, g.ssid)
            self.wifi_sonuc = sonuc
            self.son_dokunus = self.saat()          # sonuç ekranı 60 sn görünür kalsın
            print(f"ayarlar: Wi-Fi geçişi bitti: {sonuc.durum} ({sonuc.neden or 'sorun yok'}; "
                  f"{sonuc.sure_sn} sn; checkpoint {'var' if sonuc.checkpoint else 'yok'})", flush=True)
            self._git("sonuc")
        self._is_baslat("baglan", is_, bitince)

    def _profil_sec(self, p):
        if p.aktif:
            self._pencere("BAĞLI AĞ", [p.ssid or p.ad, "Bağlı ağ unutulamaz."], donus="kayitli")
            return

        def unut():
            def bitince(sonuc, hata):
                ok, neden = sonuc if hata is None else (False, type(hata).__name__)
                if not ok:
                    self._pencere("UNUTULAMADI", [p.ssid or p.ad, neden], donus="kayitli", renk=tema.UYARI)
                else:
                    self._profilleri_yukle()
            self._is_baslat("unut", lambda i: self.wifi.unut(p.uuid), bitince)
        self._pencere("UNUT", [p.ssid or p.ad, "Bu kayıtlı ağ silinsin mi?", "(parolası da silinir)"], "UNUT", unut,
                      donus="kayitli", renk=tema.KOTU)

    # ------------------------------------------------------------ cihaz / bağlantı işleri
    def _cihaz(self, komut):
        def bitince(sonuc, hata):
            ok, metin = sonuc if hata is None else (False, type(hata).__name__)
            if not ok:
                self._pencere("YAPILAMADI", [metin], donus="cihaz", renk=tema.KOTU)
        self.ileti = {"reboot": "Yeniden başlatılıyor…", "poweroff": "Kapatılıyor…"}[komut]
        self._is_baslat("cihaz", lambda i: self.e.cihaz_komutu(komut), bitince)

    def _saat_dilimi(self, tz):
        def bitince(sonuc, hata):
            ok, metin = sonuc if hata is None else (False, type(hata).__name__)
            self.ileti = metin if ok else ""
            if not ok:
                self._pencere("YAPILAMADI", [metin], donus="saat_dilimi", renk=tema.KOTU)
        self._is_baslat("saat_dilimi", lambda i: self.e.saat_dilimi_ayarla(tz), bitince)

    def _zaman_iptal(self, kimlik):
        f = getattr(self.e, "zaman_iptal", None)
        ids = f(kimlik) if f else []
        self.ileti = f"İptal edildi: #{kimlik}" if ids else f"#{kimlik} bulunamadı"

    def _bilgi_topla(self):
        def bitince(sonuc, hata):
            self.bilgi = sonuc if hata is None else {"hata": type(hata).__name__}
        self._is_baslat("bilgi", lambda i: self.bilgi_toplayici(), bitince)

    # ------------------------------------------------------------ çizim
    def ciz(self, img, d, b):
        if self._son_b is not b:
            self.hazirla(b)
        ekran = self._etkin_ekran(b)
        vurgu = self._vurgu[0] if self.saat() - self._vurgu[1] < VURGU_SN else None
        ciz_ek = getattr(self, "_c_" + ekran, None)
        if ciz_ek:
            ciz_ek(img, d, b)
        for g in self.dugmeler(b):
            if g.gizli:
                if g.ad == vurgu:       # basılan satır kısa süre parlar
                    x0, y0, x1, y1 = g.kutu
                    d.rectangle((x0 + 1, y0 + 1, x1 - 1, y1 - 1), outline=tema.VURGU)
                continue
            _dugme_ciz(d, g, g.ad == vurgu)

    def _c_kalibrasyonsuz(self, img, d, b):
        gen = b.gen
        tema.panel(d, 20, 44, gen - 20, 250, "DOKUNMATİK AYARI GEREKLİ")
        satirlar = [("Ayarlar için önce dokunmatik ayarlanmalı:", tema.YAZI),
                    ("PIN tuşları ve klavye isabet istiyor.", tema.SOLUK),
                    ("", None),
                    ("Ekrana 3 saniye basılı tutun:", tema.VURGU),
                    ("5 hedef çıkar, sırayla dokunun.", tema.YAZI),
                    ("Bitince bu sayfaya dönülür. PIN istemez.", tema.SOLUK),
                    ("", None),
                    ("Kısa dokunuş: sonraki sayfa", tema.SOLUK)]
        f = tema.font(14, "Medium")
        for i, (s, renk) in enumerate(satirlar):
            if s:
                d.text((gen / 2, 92 + i * 20), s, font=f, fill=renk, anchor="ms")

    def _c_pin_yok(self, img, d, b):
        tema.panel(d, 20, 44, b.gen - 20, 240, "PIN TANIMLI DEĞİL")
        f = tema.font(14, "Medium")
        for i, (s, renk) in enumerate([("Ayarlar PIN olmadan açılmaz.", tema.YAZI),
                                       ("SSH'tan PIN belirleyin:", tema.SOLUK),
                                       ("python3 -m sensei.pin_ayarla", tema.VURGU),
                                       (f"durum: {self._pin_durumu()}", tema.SOLUK)]):
            d.text((b.gen / 2, 100 + i * 26), s, font=f, fill=renk, anchor="ms")

    def _c_kilit(self, img, d, b):
        tema.panel(d, 6, 30, 160, 240, "AYARLAR")
        tema.yaz(d, (16, 66), "PIN", tema.font(11, "SemiBold"), tema.SOLUK, 2)
        n = len(self.pin_girdi)
        for i in range(n):                          # girilen haneler yalnız nokta
            cx = 22 + i * 18
            d.ellipse((cx - 6, 92, cx + 6, 104), fill=tema.VURGU)
        if n == 0:
            d.line((16, 104, 150, 104), fill=tema.CIZGI2)
        kalan = self.kilit.kalan(self.saat())
        metin, renk = self.pin_ileti
        if kalan > 0:
            metin, renk = f"Kilitli: {int(kalan) + 1} sn", tema.KOTU
        elif self.pin_ileti[0] == "Kilitli":
            metin, renk = "Yeniden deneyin", tema.UYARI
        f = tema.font(12, "Medium")
        d.text((16, 136), tema.kisalt(metin, f, 138), font=f, fill=renk, anchor="ls")
        if self.kilit.yanlis and kalan == 0:
            d.text((16, 156), "5 yanlışta kilit", font=tema.font(10), fill=tema.SOLUK, anchor="ls")
        d.text((16, 200), f"{int(ZAMAN_ASIMI_SN)} sn dokunulmazsa", font=tema.font(10), fill=tema.SOLUK, anchor="ls")
        d.text((16, 214), "ana sayfaya dönülür", font=tema.font(10), fill=tema.SOLUK, anchor="ls")

    def _c_menu(self, img, d, b):
        pass

    def _c_wifi(self, img, d, b):
        du = b.durum
        tema.panel(d, 6, 30, 474, 150, "BAĞLI AĞ", du.arayuz or "bağlantı yok")
        kx, vx = 18, 112
        f, fk = tema.font(15, "Medium"), tema.font(10)

        def satir(y, k, v, renk=tema.YAZI):
            tema.yaz(d, (kx, y), k, fk, tema.SOLUK, 1.2)
            d.text((vx, y), tema.kisalt(v, f, 350), font=f, fill=renk, anchor="ls")
        satir(66, "AĞ", du.wifi_ssid or "bağlı değil", tema.YAZI if du.wifi_ssid else tema.KOTU)
        if du.wifi_dbm is not None:
            seviye = sinyal_seviyesi(du.wifi_dbm)
            renk = tema.IYI if seviye >= 3 else (tema.UYARI if seviye == 2 else tema.KOTU)
            tema.yaz(d, (kx, 92), "SİNYAL", fk, tema.SOLUK, 1.2)
            tema.sinyal(d, vx, 92, seviye, renk)
            d.text((vx + 26, 92), f"{du.wifi_dbm} dBm", font=f, fill=tema.YAZI, anchor="ls")
        satir(116, "IP", du.ip or "yok", tema.YAZI if du.ip else tema.KOTU)
        satir(140, "İNTERNET", "var" if du.internet else ("yok" if du.internet is False else "?"),
              tema.IYI if du.internet else tema.KOTU)
        s = self.wifi_sonuc
        if s is not None:
            metin, renk = _sonuc_metni(s)
            d.text((240, 236), tema.kisalt(f"Son işlem: {metin} · {s.ssid}", tema.font(12, "Medium"), 460),
                   font=tema.font(12, "Medium"), fill=renk, anchor="ms")
        else:
            d.text((240, 236), "Yeni ağ 45 sn'de doğrulanamazsa eski ağa dönülür", font=tema.font(11), fill=tema.SOLUK,
                   anchor="ms")

    def _liste_ciz(self, d, satirlar, n, bos):
        """satirlar: [(sol simge cizici|None, metin, sağ etiket, renk)] görünen kısım."""
        if self.is_ is not None and self.is_.ad in ("tara", "kayitli", "unut"):
            tema.yaz(d, (210, 140), "TARANIYOR…" if self.is_.ad == "tara" else "YÜKLENİYOR…",
                     tema.font(16, "SemiBold"), tema.VURGU, 2, "ms")
            gecen = self.saat() - self.is_.bas
            tema.cubuk(d, 90, 156, 240, 6, min(1.0, gecen / 8.0), tema.VURGU)
            self._oklar(d, n)
            return
        if self.liste_hata:
            d.text((210, 130), "Okunamadı:", font=tema.font(14, "Medium"), fill=tema.KOTU, anchor="ms")
            d.text((210, 152), tema.kisalt(self.liste_hata, tema.font(12), 380), font=tema.font(12), fill=tema.SOLUK,
                   anchor="ms")
        elif n == 0:
            d.text((210, 140), bos, font=tema.font(14, "Medium"), fill=tema.SOLUK, anchor="ms")
        f, fe = tema.font(15, "Medium"), tema.font(10, "SemiBold")
        for i, (simge, metin, sag, renk) in enumerate(satirlar):
            y0 = 30 + i * 46
            d.rectangle((6, y0, 406, y0 + 42), fill=tema.CAM, outline=tema.CIZGI)
            tema.koseler(d, 6, y0, 406, y0 + 42, tema.VURGU_SOLUK, 6)
            x = 16
            if simge:
                simge(d, x, y0 + 30)
                x += 28
            sag_w = fe.getlength(sag) + 6 if sag else 0
            d.text((x, y0 + 27), tema.kisalt(metin, f, 390 - x - sag_w), font=f, fill=tema.YAZI, anchor="ls")
            if sag:
                d.text((398, y0 + 26), sag, font=fe, fill=renk, anchor="rs")
        self._oklar(d, n)

    def _oklar(self, d, n):
        if n > SATIR_SAYISI:
            d.text((444, 252), f"{self.kaydirma + 1}-{min(n, self.kaydirma + SATIR_SAYISI)}/{n}", font=tema.font(9),
                   fill=tema.SOLUK, anchor="ms")

    def _c_tarama(self, img, d, b):
        gorunen = self.agl[self.kaydirma:self.kaydirma + SATIR_SAYISI]
        satirlar = []
        for g in gorunen:
            seviye = _sinyal_seviye(g.sinyal)
            renk = tema.IYI if seviye >= 3 else (tema.UYARI if seviye == 2 else tema.KOTU)

            def simge(d, x, y, seviye=seviye, renk=renk):
                tema.sinyal(d, x, y, seviye, renk)
            if g.bagli:
                sag, srenk = "BAĞLI", tema.IYI
            elif g.kayitli:
                sag, srenk = "KAYITLI", tema.VURGU
            else:
                sag = {"acik": "AÇIK", "kurumsal": "KURUMSAL", "wep": "WEP", "sae": "WPA3"}.get(g.tur, "")
                srenk = tema.UYARI if g.tur in ("acik", "kurumsal", "wep") else tema.SOLUK
            satirlar.append((simge, g.ssid, sag, srenk))
        self._liste_ciz(d, satirlar, len(self.agl), "Ağ bulunamadı")

    def _c_kayitli(self, img, d, b):
        gorunen = self.profiller[self.kaydirma:self.kaydirma + SATIR_SAYISI]
        satirlar = [(None, p.ssid or p.ad, "BAĞLI" if p.aktif else f"öncelik {p.oncelik}",
                     tema.IYI if p.aktif else tema.SOLUK) for p in gorunen]
        self._liste_ciz(d, satirlar, len(self.profiller), "Kayıtlı Wi-Fi ağı yok")
        if self.profiller and not self.is_:
            d.text((210, 258), "Unutmak için ağa dokunun (bağlı olan hariç)", font=tema.font(10), fill=tema.SOLUK,
                   anchor="ms")

    def _c_parola(self, img, d, b):
        g = self.secili
        f = tema.font(14, "Medium")
        tema.yaz(d, (104, 51), "AĞ", tema.font(10), tema.SOLUK, 1.2)
        d.text((130, 51), tema.kisalt(g.ssid if g else "?", f, 236), font=f, fill=tema.YAZI, anchor="ls")
        d.rectangle((4, 68, 366, 108), fill=tema.CAM, outline=tema.VURGU_SOLUK)
        tema.koseler(d, 4, 68, 366, 108, tema.VURGU, 6)
        metin = self.klavye.metin
        fp = tema.font(18, "Medium")
        if metin:
            sutun = int(340 // fp.getlength("M"))
            gor = kv.gorunen(metin, self.goster, sutun)
            d.text((14, 96), gor, font=fp, fill=tema.YAZI, anchor="ls")
            imlec = 14 + fp.getlength(gor) + 2
            d.line((imlec, 76, imlec, 100), fill=tema.VURGU, width=2)
        else:
            d.text((14, 94), "Parola (8-63 karakter)", font=tema.font(13), fill=tema.SOLUK, anchor="ls")
            d.line((14, 76, 14, 100), fill=tema.VURGU, width=2)
        d.text((360, 104), str(len(metin)), font=tema.font(9), fill=tema.SOLUK, anchor="rs")
        son = self.klavye.son_tus if self.saat() - self._vurgu[1] < VURGU_SN and self._vurgu[0] == "tus" else None
        fk, fk2 = tema.font(17, "Medium"), tema.font(12, "SemiBold")
        for t in self.klavye.tuslar():
            x0, y0, x1, y1 = t.kutu
            secili = t.eylem == "katman" and t.deger == self.klavye.katman
            dolgu = tema.karistir(tema.VURGU, tema.ZEMIN, 0.45) if t == son else \
                tema.karistir(tema.VURGU, tema.ZEMIN, 0.22) if secili else tema.CAM
            d.rectangle((x0, y0, x1, y1), fill=dolgu, outline=tema.VURGU if secili else tema.CIZGI2)
            renk = tema.VURGU if t.eylem == "katman" else tema.YAZI
            ff = fk if t.eylem == "yaz" else fk2
            d.text(((x0 + x1) / 2, (y0 + y1) / 2 + 1), t.etiket, font=ff, fill=renk, anchor="mm")

    def _c_baglaniyor(self, img, d, b):
        g = self.secili
        tema.panel(d, 20, 40, 460, 290, "BAĞLANIYOR")
        f = tema.font(16, "SemiBold")
        d.text((240, 84), tema.kisalt(g.ssid if g else "?", f, 400), font=f, fill=tema.YAZI, anchor="ms")
        evreler = [("checkpoint", "Güvenlik noktası alındı"), ("etkinlestiriliyor", "Ağa bağlanılıyor"),
                   ("ip_bekleniyor", "IP adresi bekleniyor"), ("internet_denetleniyor", "İnternet denetleniyor"),
                   ("geri_donuluyor", "Eski ağa dönülüyor")]
        simdiki = self.is_.ilerleme if self.is_ is not None else ""
        sira = [e for e, _ in evreler]
        n = sira.index(simdiki) if simdiki in sira else (0 if simdiki == "checkpoint_yok" else -1)
        fe = tema.font(13, "Medium")
        for i, (e, et) in enumerate(evreler):
            y = 118 + i * 24
            if e == "geri_donuluyor" and simdiki != e:
                continue
            renk = tema.VURGU if i == n else (tema.IYI if i < n and e != "geri_donuluyor" else tema.SOLUK)
            if e == "geri_donuluyor":
                renk = tema.UYARI
            tema.led(d, 60, y - 5, renk, 4)
            d.text((76, y), et, font=fe, fill=renk if i <= n else tema.SOLUK, anchor="ls")
        gecen = self.saat() - self.is_.bas if self.is_ is not None else 0
        sinir = self.wifi.gecis_sn
        tema.cubuk(d, 60, 244, 360, 7, min(1.0, gecen / sinir), tema.UYARI if gecen > sinir else tema.VURGU)
        d.text((240, 272), f"{int(gecen)} sn · {int(sinir)} sn'de doğrulanamazsa eski ağa dönülür",
               font=tema.font(11), fill=tema.SOLUK, anchor="ms")

    def _c_sonuc(self, img, d, b):
        s = self.wifi_sonuc
        if s is None:
            return
        metin, renk = _sonuc_metni(s)
        tema.panel(d, 20, 40, 460, 250, "SONUÇ")
        tema.yaz(d, (240, 96), metin.upper() if s.durum == "baglandi" else "BAĞLANAMADI", tema.font(22, "SemiBold"),
                 renk, 2, "ms")
        alt = {"geri_donuldu": "Eski ağa dönüldü", "donulemedi": "Eski ağa da dönülemedi!",
               "hata": "Başlatılamadı"}.get(s.durum, "")
        f = tema.font(14, "Medium")
        if alt:
            d.text((240, 124), alt, font=f, fill=renk, anchor="ms")
        satirlar = [("AĞ", s.ssid)]
        if s.durum == "baglandi":
            satirlar.append(("IP", s.ip))
        elif s.durum == "geri_donuldu":
            satirlar.append(("ŞU AN", f"{s.eski_ssid} · {s.ip}"))
        if s.neden:
            satirlar.append(("NEDEN", s.neden))
        if s.durum == "donulemedi":
            satirlar.append(("NOT", "NetworkManager kendisi deneyecek"))
        satirlar.append(("SÜRE", f"{s.sure_sn:.0f} sn"))
        for i, (k, v) in enumerate(satirlar[:5]):
            y = 156 + i * 20
            tema.yaz(d, (44, y), k, tema.font(10), tema.SOLUK, 1.2)
            d.text((120, y), tema.kisalt(v or "-", tema.font(13, "Medium"), 320), font=tema.font(13, "Medium"),
                   fill=tema.YAZI, anchor="ls")

    def _deger(self, d, x, y, metin, etkin=True):
        d.text((x, y), metin, font=tema.font(17, "SemiBold"), fill=tema.YAZI if etkin else tema.SOLUK, anchor="ms")

    def _etiket(self, d, y, metin, etkin=True, alt=None):
        tema.yaz(d, (14, y), metin, tema.font(11, "SemiBold"), tema.VURGU if etkin else tema.SOLUK, 1.4)
        if alt:
            d.text((14, y + 16), alt, font=tema.font(10), fill=tema.SOLUK, anchor="ls")

    def _c_dongu(self, img, d, b):
        kip, yuz_sn, saat_sn, donus = ay.dongu_oku(b.ayar)
        sureli = kip == "yuz_saat"
        self._etiket(d, 108, "YÜZ SÜRESİ", sureli, "yüz + saat kipinde")
        self._deger(d, 353, 116, ay.sure_etiket(yuz_sn), sureli)
        self._etiket(d, 162, "SAAT SÜRESİ", sureli, "yüz + saat kipinde")
        self._deger(d, 353, 170, ay.sure_etiket(saat_sn or 5), sureli)
        self._etiket(d, 216, "YÜZE DÖNÜŞ", True, "elle gezinmeden sonra")
        self._deger(d, 353, 224, ay.sure_etiket(donus))
        aciklama = {"yuz": "Dinlenirken hep yüz (otomatik geçiş yok)",
                    "yuz_saat": f"Dinlenirken {yuz_sn} sn yüz, {saat_sn} sn saat",
                    "saat": "Yüz uyuyunca 20 sn sonra hep saat"}[kip]
        d.text((240, 254), aciklama, font=tema.font(10), fill=tema.SOLUK, anchor="ms")

    def _c_yuz(self, img, d, b):
        a = b.ayar
        rep = bool(a.get("replik", True))
        tema.yaz(d, (206, 48), "SIK", tema.font(10), tema.SOLUK, 1.2)
        tema.yaz(d, (206, 62), "LIK", tema.font(10), tema.SOLUK, 1.2)
        self._deger(d, 360, 58, "~" + ay.REPLIK_ARALIK[ay.replik_aralik_no(a)][0], rep)
        gece, bas, bit = ay.gece_oku(a)
        etkin = gece != "kapali"
        aciklama = ({"sessiz": [f"{bas:02d}:00-{bit:02d}:00 arası", "replik çıkmaz"],
                     "seyrek": [f"{bas:02d}:00-{bit:02d}:00 arası", "replikler seyrek"]}.get(gece)
                    or ["Kapalı: replikler", "her saatte aynı sıklıkta"])
        for i, s in enumerate(aciklama):
            d.text((210, 98 + i * 16), s, font=tema.font(11), fill=tema.YAZI if etkin and i == 0 else tema.SOLUK,
                   anchor="ls")
        tema.yaz(d, (14, 148), "BAŞLA", tema.font(10), tema.SOLUK if not etkin else tema.VURGU, 1.2)
        tema.yaz(d, (14, 162), "saat", tema.font(10), tema.SOLUK, 1.2)
        self._deger(d, 183, 158, f"{bas:02d}", etkin)
        tema.yaz(d, (270, 148), "BİTİR", tema.font(10), tema.SOLUK if not etkin else tema.VURGU, 1.2)
        tema.yaz(d, (270, 162), "saat", tema.font(10), tema.SOLUK, 1.2)
        self._deger(d, 403, 158, f"{bit:02d}", etkin)
        tema.yaz(d, (14, 192), "GÖZ AYRINTILARI", tema.font(11, "SemiBold"), tema.VURGU, 1.4)
        d.text((470, 192), "hemen uygulanır, kaydedilir", font=tema.font(10), fill=tema.SOLUK, anchor="rs")

    def _c_cihaz(self, img, d, b):
        s = b.sistem.olc() if b.sistem is not None else {}
        du = b.durum
        tema.panel(d, 6, 30, 474, 100)
        t = s.get("sicaklik")
        v = du.guc_ext5v
        simdi_sorun, gecmis = guc_coz(du.guc_kod)
        guc = f"{v:.2f} V" if v is not None else "?"
        guc_renk = tema.KOTU if simdi_sorun else (tema.UYARI if gecmis or (v is not None and v < 4.95) else tema.YAZI)
        tz = self.e.saat_dilimi() if self.e is not None else ""
        hucre = [("SÜRÜM", f"ekran {SURUM}", tema.YAZI), ("ÇALIŞMA", sure_metni(s.get("calisma_sn")), tema.YAZI),
                 ("SICAKLIK", f"{t:.1f} °C" if t is not None else "?",
                  tema.KOTU if t and t >= 80 else tema.UYARI if t and t >= 70 else tema.YAZI),
                 ("GİRİŞ 5V", guc + (" · düştü" if gecmis and not simdi_sorun else " · DÜŞÜK" if simdi_sorun else ""),
                  guc_renk),
                 ("SAAT", time.strftime("%H:%M", b.lt) + " " + time.strftime("%Z", b.lt), tema.YAZI),
                 ("DİLİM", tz or "?", tema.YAZI)]
        f, fk = tema.font(12, "Medium"), tema.font(9)
        for i, (k, deg, renk) in enumerate(hucre):
            r, c = divmod(i, 2)
            x, y = (16, 248)[c], 50 + r * 20
            tema.yaz(d, (x, y), k, fk, tema.SOLUK, 1.0)
            d.text((x + 66, y), tema.kisalt(deg, f, 154), font=f, fill=renk, anchor="ls")
        if self.ileti:
            d.text((240, 258), self.ileti, font=tema.font(12, "Medium"), fill=tema.UYARI, anchor="ms")

    def _c_saat_dilimi(self, img, d, b):
        tz = self.e.saat_dilimi() if self.e is not None else "?"
        f = tema.font(14, "Medium")
        d.text((240, 48), f"Şu an: {tz} ({time.strftime('%Z %z', b.lt)})", font=f, fill=tema.YAZI, anchor="ms")
        d.text((240, 66), "Seçince onay sorulur; saat hemen değişir.", font=tema.font(11), fill=tema.SOLUK, anchor="ms")
        if self.is_ is not None and self.is_.ad == "saat_dilimi":
            d.text((240, 246), "Uygulanıyor…", font=tema.font(12, "Medium"), fill=tema.VURGU, anchor="ms")
        elif self.ileti:
            d.text((240, 246), self.ileti, font=tema.font(12, "Medium"), fill=tema.IYI, anchor="ms")

    def _c_baglanti(self, img, d, b):
        du = b.durum
        f, fk = tema.font(13, "Medium"), tema.font(10)

        def satir(y, k, v, renk):
            tema.yaz(d, (18, y), k, fk, tema.SOLUK, 1.2)
            tema.led(d, 128, y - 5, renk, 4)
            d.text((142, y), tema.kisalt(v, f, 320), font=f, fill=tema.YAZI, anchor="ls")
        tema.panel(d, 6, 30, 474, 92, "MAESTRO SUNUCUSU")
        if not du.maestro_url:
            satir(70, "SAĞLIK", "tanımlı değil", tema.SOLUK)
        elif du.maestro_bagli:
            satir(70, "SAĞLIK", f"bağlı · {du.maestro_surum}" + (f" · {du.maestro_gecikme_ms} ms"
                                                                if du.maestro_gecikme_ms else ""), tema.IYI)
        else:
            satir(70, "SAĞLIK", "kopuk" + (f" · {du.maestro_hata}" if du.maestro_hata else "")
                  if du.maestro_bagli is False else "deneniyor", tema.KOTU if du.maestro_bagli is False else tema.SOLUK)
        bilgi = self.bilgi
        tema.panel(d, 6, 98, 474, 178, "MAESTRO AJANI")
        tema.panel(d, 6, 184, 474, 254, "TÜNEL (cloudflared)")
        if bilgi is None or (self.is_ is not None and self.is_.ad == "bilgi"):
            d.text((240, 140), "okunuyor…", font=f, fill=tema.SOLUK, anchor="ms")
            return
        if "hata" in bilgi:
            d.text((240, 140), f"okunamadı: {bilgi['hata']}", font=f, fill=tema.KOTU, anchor="ms")
            return
        sv = bilgi.get("ajan_servis")
        satir(136, "SERVİS", sv, tema.IYI if sv == "active" else tema.KOTU)
        aj = bilgi.get("ajan")
        if aj:
            satir(156, "MERKEZ", ("bağlı" if aj.get("bagli") else "bağlı değil") + f" · {aj.get('ad') or '?'} "
                  f"{aj.get('surum') or ''}", tema.IYI if aj.get("bagli") else tema.KOTU)
        else:
            satir(156, "MERKEZ", f"soket: {bilgi.get('ajan_hata') or '?'}", tema.KOTU)
        tv = bilgi.get("tunel_servis")
        satir(222, "SERVİS", f"{tv} · açılışta {bilgi.get('tunel_acilista')}", tema.IYI if tv == "active" else tema.KOTU)
        d.text((240, 244), "Salt bilgi: buradan değiştirilmez", font=fk, fill=tema.SOLUK, anchor="ms")

    def _c_zaman(self, img, d, b):
        zl = self._zaman_listesi()
        f, fk = tema.font(15, "Medium"), tema.font(12, "SemiBold")
        if not zl:
            d.text((240, 84), "Bekleyen zamanlayıcı ya da alarm yok", font=tema.font(14, "Medium"), fill=tema.SOLUK,
                   anchor="ms")
            d.text((240, 108), "Kurmak: aşağıdaki düğmeler ya da sensei-zaman", font=tema.font(11), fill=tema.SOLUK,
                   anchor="ms")
        for i, k in enumerate(zl[:ZAMAN_SATIR]):
            y0 = 30 + i * 44
            d.rectangle((6, y0, 474, y0 + 40), fill=tema.CAM, outline=tema.CIZGI)
            tema.koseler(d, 6, y0, 474, y0 + 40, tema.VURGU_SOLUK, 6)
            sol = f"#{k['id']} " + {"zamanlayici": "Zamanlayıcı", "alarm": "Alarm",
                                    "hatirlatma": "Hatırlatma"}.get(k["tur"], k["tur"])
            if k.get("etiket"):
                sol += f" · {k['etiket']}"
            if k["tur"] == "zamanlayici":
                sag, renk = zay.geri_sayim(k["kalan_sn"]), tema.VURGU
            else:
                sag, renk = k["sonraki_yerel"][11:16] + " · " + k.get("tekrar_adi", ""), tema.YAZI
            sag_w = fk.getlength(sag) + 8
            d.text((18, y0 + 26), tema.kisalt(sol, f, 440 - sag_w), font=f, fill=tema.YAZI, anchor="ls")
            d.text((462, y0 + 26), sag, font=fk, fill=renk, anchor="rs")
        if len(zl) > ZAMAN_SATIR:
            d.text((240, 172), f"+{len(zl) - ZAMAN_SATIR} kayıt daha (sensei-zaman liste)", font=tema.font(10),
                   fill=tema.SOLUK, anchor="ms")
        elif zl:
            d.text((240, 172), "İptal etmek için kayda dokunun", font=tema.font(10), fill=tema.SOLUK, anchor="ms")
        tema.yaz(d, (14, 190), "HIZLI ZAMANLAYICI", tema.font(10, "SemiBold"), tema.VURGU, 1.4)
        if self.ileti:
            d.text((470, 190), tema.kisalt(self.ileti, tema.font(10), 250), font=tema.font(10), fill=tema.IYI,
                   anchor="rs")

    def _c_ses(self, img, d, b):
        """0.7.1: mikrofon duyarlılığı (DÜŞÜK/ORTA/YÜKSEK = ALSA "Mic" 8/12/16) ve canlı düzey çubuğu (ses istemcisinden)."""
        a = b.ayar
        _, et, kazanc = ay.MIK_DUYARLILIK[ay.mik_duyarlilik_no(a)]
        self._etiket(d, 52, "MİKROFON DUYARLILIĞI", True, f"kazanç {kazanc}/16")
        self._deger(d, 353, 62, et)
        self._etiket(d, 104, "DİNLEME PENCERESİ", True, "yanıttan sonra «Sensei» demeden")
        self._deger(d, 353, 114, f"{int(a.get('dinleme_pencere_sn', 40))} sn")
        z = getattr(self.e, "ses_duzey", None)
        dz = z() if z else None
        tema.yaz(d, (14, 152), "DÜZEY", tema.font(10, "SemiBold"), tema.VURGU, 1.4)
        x0, x1, y0, y1 = 14, 466, 158, 174
        d.rectangle((x0, y0, x1, y1), outline=tema.CIZGI2)

        def x(db):
            return x0 + (x1 - x0) * (max(-70.0, min(0.0, db)) + 70.0) / 70.0
        f = tema.font(11, "Medium")
        if not dz or dz.get("mik") != "acik":
            neden = "ses istemcisine ulaşılamadı" if not dz else \
                "mikrofon kapalı (açmak için yüze dokunun)" if dz.get("kapatildi") else "mikrofon kapalı"
            d.text((240, 194), neden, font=f, fill=tema.SOLUK, anchor="ms")
        else:
            son, tepe, taban = dz.get("son_db", -100.0), dz.get("tepe_db", -100.0), dz.get("taban_db", -100.0)
            renk = tema.KOTU if tepe > -3 else tema.UYARI if tepe > -10 else tema.IYI
            d.rectangle((x0 + 1, y0 + 1, max(x0 + 1, x(max(son, tepe))), y1 - 1), fill=renk)
            d.line((x(taban), y0 - 3, x(taban), y1 + 3), fill=tema.YAZI)
            d.text((14, 194), f"şimdi {max(son, tepe):.0f} dBFS · gürültü tabanı {taban:.0f} dBFS", font=f,
                   fill=tema.YAZI, anchor="ls")
            if dz.get("susturuldu"):
                d.text((466, 194), "SENSEI konuşuyor", font=f, fill=tema.SOLUK, anchor="rs")
            if dz.get("kazanc_hata"):
                d.text((466, 194), "kazanç uygulanamadı", font=f, fill=tema.KOTU, anchor="rs")
        f2 = tema.font(10)
        d.text((240, 214), "Konuştuğunuz yerden çubuğa bakın: yeşil iyi; kırmızıya değiyorsa", font=f2,
               fill=tema.SOLUK, anchor="ms")
        d.text((240, 228), "düşürün, tabanın az üstündeyse yükseltin.", font=f2, fill=tema.SOLUK, anchor="ms")
        cikis = (dz or {}).get("cikis")
        d.text((240, 250), "hoparlör: " + (cikis or "takılı değil (takılınca kendiliğinden)"),
               font=f2, fill=tema.SOLUK, anchor="ms")

    def _c_pencere(self, img, d, b):
        p = self.pencere or {}
        renk = p.get("renk", tema.VURGU)
        d.rectangle((24, 40, 456, 256), fill=tema.CAM, outline=renk)
        tema.koseler(d, 24, 40, 456, 256, renk, 10)
        tema.yaz(d, (240, 74), p.get("baslik", ""), tema.font(17, "SemiBold"), renk, 1.6, "ms")
        f = tema.font(14, "Medium")
        for i, s in enumerate(p.get("satirlar", [])[:4]):
            d.text((240, 106 + i * 22), tema.kisalt(s, f, 400), font=f, fill=tema.YAZI if i == 0 else tema.SOLUK,
                   anchor="ms")


def _tr_kucuk(metin):
    return metin.replace("I", "ı").replace("İ", "i").lower()


def _zaman_kisa(k):
    """Menü ve onay penceresi için tek satır: "çay 09:41" ya da "alarm 07:00"."""
    if not k:
        return ""
    ad = k.get("etiket") or {"zamanlayici": "süre", "alarm": "alarm", "hatirlatma": "hatırlatma"}.get(k["tur"], "")
    if k["tur"] == "zamanlayici":
        return f"{ad} {zay.geri_sayim(k['kalan_sn'])}"
    return f"{ad} {k['sonraki_yerel'][11:16]}"


def _sonuc_metni(s):
    return {"baglandi": ("Bağlandı", tema.IYI), "geri_donuldu": ("Bağlanamadı, eski ağa dönüldü", tema.UYARI),
            "donulemedi": ("Bağlanamadı, eski ağa dönülemedi", tema.KOTU),
            "hata": ("Yapılamadı", tema.KOTU)}.get(s.durum, (s.durum, tema.SOLUK))


_TUR_RENK = {"normal": tema.VURGU_SOLUK, "birincil": tema.VURGU, "secili": tema.VURGU, "uyari": tema.UYARI,
             "tehlike": tema.KOTU, "pasif": tema.CIZGI, "soluk": tema.CIZGI}


def _dugme_ciz(d, g, basili=False):
    x0, y0, x1, y1 = g.kutu
    renk = _TUR_RENK.get(g.tur, tema.VURGU_SOLUK)
    if basili:
        dolgu = tema.karistir(renk, tema.ZEMIN, 0.45)
    elif g.tur == "secili":
        dolgu = tema.karistir(tema.VURGU, tema.ZEMIN, 0.20)
    else:
        dolgu = tema.CAM
    d.rectangle((x0, y0, x1, y1), fill=dolgu, outline=tema.karistir(renk, tema.ZEMIN, 0.55))
    tema.koseler(d, x0, y0, x1, y1, renk, 7)
    yazi = {"pasif": tema.SOLUK, "soluk": tema.SOLUK, "birincil": tema.VURGU, "uyari": tema.UYARI,
            "tehlike": tema.KOTU}.get(g.tur, tema.YAZI)
    if g.etiket in ("−", "+"):           # eksi/artı: yazı tipindeki eksi ince, çizgiyle
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        d.rectangle((cx - 9, cy - 1, cx + 9, cy + 1), fill=yazi)
        if g.etiket == "+":
            d.rectangle((cx - 1, cy - 9, cx + 1, cy + 9), fill=yazi)
        return
    if g.ad in ("yukari", "asagi"):
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        k = 12 if g.ad == "yukari" else -12
        d.polygon([(cx - 14, cy + k / 2), (cx + 14, cy + k / 2), (cx, cy - k / 2)], fill=yazi)
        return
    f = tema.font(g.boy, "SemiBold" if g.boy <= 16 else "Medium")
    maks = x1 - x0 - 12
    etiket = tema.kisalt(g.etiket, f, maks)
    cx = (x0 + x1) / 2
    if g.alt:
        fa = tema.font(11, "Medium")
        if (y1 - y0) >= 50:     # menü kutusu: başlık + özet
            ust, alt = (30, 52) if (y1 - y0) >= 60 else (24, 43)
            tema.yaz(d, (x0 + 14, y0 + ust), etiket, f, yazi, 1.2)
            d.text((x0 + 14, y0 + alt), tema.kisalt(g.alt, fa, maks - 6), font=fa,
                   fill=tema.SOLUK if g.tur not in ("pasif", "soluk") else tema.CIZGI2, anchor="ls")
            return
        d.text((cx, y0 + (y1 - y0) / 2 - 2), etiket, font=f, fill=yazi, anchor="ms")
        d.text((cx, y0 + (y1 - y0) / 2 + 14), g.alt, font=fa,
               fill=tema.VURGU if g.tur == "secili" else tema.SOLUK, anchor="ms")
        return
    d.text((cx, (y0 + y1) / 2 + 1), etiket, font=f, fill=yazi, anchor="mm")
