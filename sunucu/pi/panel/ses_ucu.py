# -*- coding: utf-8 -*-
"""Tek etkin ses ucu ve yankı önlemi (2026-12-02). Sahibinin geri bildirimi: "Maestro web arayüzünden konuşuyorum, TV sesi
okuyor, sonra TV'nin okuduğu sesi panel bir daha okuyor (dinliyor), döngüye giriyoruz." Saf: ağ, dosya ve saat yok (an
çağırandan gelir); panel.py küçük kancalarla kullanır ("ses ucu" ya da "mikrofon kapısı" yorumlu).

Ses ucu: bir anda TEK etkin ses ucu vardır.
  "cihaz"      (varsayılan) turun sesi soran cihazda çalar: bugünkü davranış, SENSEI karakter devri kuralları aynen.
  "televizyon" turun sesi YALNIZ televizyondaki Maestro'da çalar (karakter ne olursa olsun; ses kimliği karakterinki kalır);
               konsol ve masa sayfası o turu çalmaz, altyazıyı gösterir. Dinleme etkin uçtadır (2026-12-02 gece, aşağıda
               EtkinUc): televizyon dinleyebiliyorsa televizyon, değilse soran cihaz.
Durum yalnız bellektedir: panel yeniden başlayınca "cihaz"a döner (bilerek; televizyon o sırada kapalı olabilir).

MAESTRO_TV_SES (kip_coz):
  0      kapalı: televizyona hiç ses gitmez; "televizyona geç" reddedilir.
  1      geçiş (VARSAYILAN, boş da bu): televizyona yalnız "televizyona geç" denince ve ses ucu televizyonken gider.
  hep    eski kip (2026-12-01): her turun sesi soran cihaza EK OLARAK televizyona da gider; ses ucu televizyonsa yalnız
         televizyona. İki hoparlör ve yankı riski yüzünden varsayılan değil; mikrofon kapısı onu da korur.
Eski "açık" yazımları (evet, acik, true) geçiş sayılır: 0.7.18'de MAESTRO_TV_SES=1 olan kurulum, kurulumdan sonra her turu
televizyona yollamayı bırakır (döngünün kaynağı buydu).

Mikrofon kapısı (Calma, kapali_mi, kapi_durumu): her bağlantının "Maestro'nun sesi çalıyor" aralıkları panelin saatiyle
tutulur. Sayfa çalma başını ve sonunu bildiriyorsa (masa_tts: konsol, masa penceresi, TV sayfası) bildirimden; bildirmiyorsa
(eski konsol, SENSEI ses istemcisi, televizyonun yerli arka plan çalıcısı) gönderilen MP3'ün süresinden tahminle. Bir sözün
aralığı [baş, son], sözün geldiği bağlantı DIŞINDAKİ bir bağlantının çalma aralığıyla (bitişten sonra kuyruk payı dahil)
örtüşüyorsa kapı kapalıdır: söz Maestro'nun kendi sesi sayılır; ne olacağına masa.kapi_sinifla karar verir (yalnız açık
durdurma sözü ve hitap keser, soru çalarken kısa cevap geçer). Kuyruk payı (oda yankısı, televizyon gecikmesi, tanıma
gecikmesi) MAESTRO_SES_KAPI_KUYRUK_MS (ms, 0..10000; varsayılan 1500).

İçerik süzgeci (SonSoylenen + masa.yanki_sozu_mu): son MAESTRO_YANKI_PENCERE_SN saniyede (0..60; 0 kapatır; varsayılan 8)
seslendirilen Maestro metni (ara sözler ve panelin sabit sözleri dahil; sese giden hâli). Kapı açıkken de uygulanır: kapının
kaçırdığı yankının (tahmini kayan uç, geç gelen döküm) ikinci savunması.
"""
import collections
import math
import random

UCLAR = ("cihaz", "televizyon")
KIP_KAPALI, KIP_GECIS, KIP_HEP = "kapali", "gecis", "hep"
KUYRUK_MS, KUYRUK_ALT, KUYRUK_UST = 1500, 0, 10000
# Televizyonun kuyruk payı (2026-12-02 ikinci sınama, Y2): televizyonun "bitti" raporu sesin odada bitmesinden önce gelir
# (WebView/HDMI gecikmesi) ve konsolun tanıyıcısı sözü bir süre sonra kesinleştirir; 1,5 sn'lik ortak pay "Saat üç yirmi iki"
# yankısını kaçırdı. Ölçülmedi: günlükteki "çalma rapor: bitti N ms önce; söz X-Y sn önce" satırlarına göre ayarlanır.
KUYRUK_TV_MS = 3000
KISA_SN, KISA_UST = 6.0, 30.0
PENCERE_SN, PENCERE_UST = 8.0, 60.0
SOZ_GERI_SN = 4.0            # sözün zamanı bildirilmemişse (soz_once_ms yok: eski sayfa, SENSEI istemcisi) varıştan bu kadar geri
SOZ_EN_UZUN_MS = 120000      # bildirilen söz aralığı bundan eski olamaz (bozuk değer kapıyı sonsuza kapatmasın)
# "başladı" bildirilip "bitti" gelmezse (sayfa koptu, ileti kayboldu): tahmini bitişten en çok bu kadar sonra bitmiş sayılır.
# 2026-12-02 akşam: 30 sn'ydi; kaybolan bir "bitti" kapıyı yarım dakika kapalı tutuyor, sahibinin sözünü yutabiliyordu. Tahmin
# MP3 süresini gönderim anından sayar; televizyon geç başlayabilir (çözme, kuyruk), 8 sn bu payı karşılar.
ACIK_EN_COK_SN = 8.0
ARALIK_EN_COK = 32

_ACIK = ("", "1", "gecis", "geçiş", "evet", "acik", "açık", "true", "on")
_HEP = ("hep", "her_zaman", "herzaman", "ek")
_KAPALI = ("0", "hayir", "hayır", "kapali", "kapalı", "false", "off")


def kip_coz(deger):
    """MAESTRO_TV_SES → "kapali" | "gecis" | "hep". Tanınmayan değer geçiştir (en dar etkili ve güvenli kip)."""
    d = " ".join(str(deger if deger is not None else "").split()).lower()
    if d in _HEP:
        return KIP_HEP
    if d in _KAPALI:
        return KIP_KAPALI
    return KIP_GECIS


def _sayi(deger, varsayilan, alt, ust):
    try:
        n = float(str(deger).strip().replace(",", "."))
    except (TypeError, ValueError):
        return varsayilan
    return n if math.isfinite(n) and alt <= n <= ust else varsayilan


def kuyruk_ms_coz(deger):
    """MAESTRO_SES_KAPI_KUYRUK_MS → tam sayı ms (0..10000; boş ya da bozuksa 1500)."""
    return int(_sayi(deger, KUYRUK_MS, KUYRUK_ALT, KUYRUK_UST))


def kuyruk_tv_ms_coz(deger, genel_ms=KUYRUK_MS):
    """MAESTRO_SES_KAPI_KUYRUK_TV_MS → televizyon ucunun kuyruk payı (ms; 0..10000; genelden az değil). Boş ya da bozuksa
    genelin iki katı (varsayılan 1500 → 3000; genel 0 ise 0)."""
    vars_ = min(KUYRUK_UST, 2 * genel_ms) if genel_ms != KUYRUK_MS else KUYRUK_TV_MS
    return int(max(_sayi(deger, vars_, KUYRUK_ALT, KUYRUK_UST), genel_ms))


def kisa_sn_coz(deger):
    """MAESTRO_KAPI_KISA_SN → uzak uç sustuktan sonra çok kısa sözün yankı sayıldığı süre (sn; 0..30; 0 kapalı; varsayılan 6)."""
    return float(_sayi(deger, KISA_SN, 0.0, KISA_UST))


def _kuyruk(kuyruk_sn, k):
    """kuyruk_sn sayı ya da bağlantı → sn işlevi (uç başına pay: televizyon daha uzun)."""
    return kuyruk_sn(k) if callable(kuyruk_sn) else kuyruk_sn


def son_bitis(calmalar, an):
    """Bağlantıların en son çalma bitişi (hâlâ çalıyorsa math.inf; hiç çalma yoksa None)."""
    en = None
    for _, c in calmalar:
        for _, e in c.araliklar(an):
            x = math.inf if e is None else e
            en = x if en is None else max(en, x)
    return en


def pencere_sn_coz(deger):
    """MAESTRO_YANKI_PENCERE_SN → saniye (0..60; 0 içerik süzgecini kapatır; boş ya da bozuksa 8)."""
    return float(_sayi(deger, PENCERE_SN, 0.0, PENCERE_UST))


# ---------------------------------------------------------------------------------------------------- ses ucu
class SesUcu:
    """Etkin ses ucu. `ad`: televizyondaki Maestro'nun görünen adı (göstergede), `kaynak`: geçişi isteyen turun kaynağı
    (televizyon koparsa haber oraya verilir)."""

    def __init__(self):
        self.hedef, self.an, self.neden, self.ad, self.kaynak = "cihaz", 0.0, "baslangic", "", None

    def televizyon(self):
        return self.hedef == "televizyon"

    def degistir(self, hedef, an, neden="", ad="", kaynak=None):
        """Ucu değiştirir; değiştiyse True. Geçersiz hedef ValueError."""
        if hedef not in UCLAR:
            raise ValueError("geçersiz ses ucu: %r" % (hedef,))
        degisti = hedef != self.hedef
        self.hedef, self.an, self.neden = hedef, float(an), str(neden or "")
        self.ad = str(ad or "")[:60] if hedef == "televizyon" else ""
        self.kaynak = kaynak if hedef == "televizyon" else None
        return degisti

    def olay(self, kip):
        """Sayfalara giden durum (konsolda "ses: televizyon" göstergesi; masa ve TV sayfası da alır)."""
        return {"t": "masa_ses_ucu", "hedef": self.hedef, "ad": self.ad, "kip": kip, "neden": self.neden}


# ---------------------------------------------------------------------------------------------------- mikrofon kapısı
def _gecerli_an(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


class Calma:
    """Tek bağlantının Maestro'nun sesini çaldığı aralıklar (panelin saatiyle, sn). Bildirim yoksa tahmin (gönderilen sesin
    süresi, sırayla: parça önceki bitmeden gelirse arkasına eklenir); sayfa bir kez bildirince yalnız bildirim sayılır."""

    def __init__(self):
        self.rapor = collections.deque(maxlen=ARALIK_EN_COK)    # [baş, son|None]
        self.tahmin = collections.deque(maxlen=ARALIK_EN_COK)   # [baş, son]
        self.raporlu = False

    def gonderildi(self, an, sn):
        """Bu bağlantıya sn saniyelik ses gönderildi."""
        sn = max(0.0, float(sn or 0.0)) if _gecerli_an(sn) else 0.0
        if self.tahmin and self.tahmin[-1][1] >= an:
            self.tahmin[-1][1] += sn
        else:
            self.tahmin.append([an, an + sn])

    def tahmini_bitis(self):
        return self.tahmin[-1][1] if self.tahmin else 0.0

    def bildir(self, olay, an):
        """Sayfanın masa_tts bildirimi ("basladi" | "bitti"); geçersizse False."""
        if olay not in ("basladi", "bitti") or not _gecerli_an(an):
            return False
        self.raporlu = True
        acik = self.rapor[-1] if self.rapor and self.rapor[-1][1] is None else None
        if olay == "basladi":
            if acik is not None:
                acik[1] = max(an, acik[0])
            self.rapor.append([an, None])
        elif acik is not None:
            acik[1] = max(an, acik[0])
        return True

    def kes(self, an):
        """Ses bu bağlantıda kesildi (durdurma sözü): açık aralıklar şimdi biter."""
        if self.tahmin and self.tahmin[-1][1] > an:
            self.tahmin[-1][1] = max(an, self.tahmin[-1][0])
        if self.rapor and self.rapor[-1][1] is None:
            self.rapor[-1][1] = max(an, self.rapor[-1][0])

    def araliklar(self, an):
        """[(baş, son|None)]: son None hâlâ çalıyor demektir (bildirilmiş ama bitmemiş)."""
        if not self.raporlu:
            return [(b, e) for b, e in self.tahmin if e > b]
        l = []
        for b, e in self.rapor:
            if e is None:
                sinir = max(self.tahmini_bitis(), b) + ACIK_EN_COK_SN
                e = None if an < sinir else sinir
            l.append((b, e))
        return l

    def caliyor(self, an):
        return any(e is None or e > an for _, e in self.araliklar(an))

    def ozet(self, an):
        """Günlük için son aralığın durumu: "rapor: sürüyor (bitti bekleniyor)", "rapor: bitti 2300 ms önce", "tahmin: bitişe
        1200 ms" gibi (kapı kararının verisi; bir sonraki sefer çalma aralığının doğruluğuna bakılsın)."""
        l = self.araliklar(an)
        if not l:
            return "aralık yok"
        b, e = l[-1]
        kaynak = "rapor" if self.raporlu else "tahmin"
        if e is None:
            return "%s: sürüyor (bitti bekleniyor, %d ms önce başladı)" % (kaynak, int((an - b) * 1000))
        if e > an:
            return "%s: bitişe %d ms" % (kaynak, int((e - an) * 1000))
        return "%s: bitti %d ms önce" % (kaynak, int((an - e) * 1000))


def soz_araligi(once, an, geri_sn=SOZ_GERI_SN):
    """Sayfanın bildirdiği [sözün başından bu yana ms, sonundan bu yana ms] → panelin saatiyle (baş, son). Saat farkı yok
    (göreli süre). Yoksa ya da bozuksa (an - geri_sn, an): bilinmeyen zaman kapıyı kapalı yöne yorar."""
    if isinstance(once, (list, tuple)) and len(once) == 2 and all(_gecerli_an(x) and 0 <= x <= SOZ_EN_UZUN_MS for x in once) \
            and once[0] >= once[1]:
        return an - once[0] / 1000.0, an - once[1] / 1000.0
    return an - geri_sn, an


def kapali_mi(calmalar, bas, bit, kuyruk_sn, an):
    """Söz [bas, bit] başka bir bağlantının çalma aralığıyla (bitişten sonra kuyruk_sn dahil) örtüşüyor mu. calmalar:
    [(anahtar, Calma)] (sözün geldiği bağlantı hariç). Örtüşen ilk anahtar ya da None."""
    for k, c in calmalar:
        for b, e in c.araliklar(an):
            son = math.inf if e is None else e + _kuyruk(kuyruk_sn, k)
            if bas <= son and bit >= b:
                return k
    return None


def kapi_ortusme(calmalar, bas, bit, kuyruk_sn, an):
    """kapali_mi'nin ayrıntılı hâli: (anahtar, çalmanın gerçek bitişi | None: hâlâ çalıyor) ya da (None, None). Birden çok
    aralık örtüşürse en geç biten. 2026-12-02 gece: sözün çalma bitişinden SONRA sürüp sürmediğine bakmak için (kuyruk payı
    yalnız yankı çıkarma penceresidir, sözü atma gerekçesi değildir)."""
    en, anahtar = None, None
    for k, c in calmalar:
        for b, e in c.araliklar(an):
            son = math.inf if e is None else e + _kuyruk(kuyruk_sn, k)
            if bas <= son and bit >= b:
                gercek = math.inf if e is None else e
                if en is None or gercek > en:
                    en, anahtar = gercek, k
    if anahtar is None:
        return None, None
    return anahtar, (None if en == math.inf else en)


def kapi_durumu(calmalar, an, kuyruk_sn):
    """Bir bağlantının kapısı şu an: başka bağlantılardan biri çalıyor ya da kuyruk payındaysa kapalı.
    {"kapali": bool, "bitis": açılacağı an (None: bilinmiyor, "bitti" bekleniyor), "anahtar": en geç açılan bağlantı}."""
    en, anahtar = None, None
    for k, c in calmalar:
        for _, e in c.araliklar(an):
            son = math.inf if e is None else e + _kuyruk(kuyruk_sn, k)
            if son > an and (en is None or son > en):
                en, anahtar = son, k
    if en is None:
        return {"kapali": False, "bitis": None, "anahtar": None}
    return {"kapali": True, "bitis": None if en == math.inf else en, "anahtar": anahtar}


# ---------------------------------------------------------------------------------------------------- içerik süzgeci
class SonSoylenen:
    """Son seslendirilen Maestro metinleri (sese giden hâli): (an, tahmini bitiş, metin, soru mu). Aynı parça birden çok
    bağlantıya gidince bir kez tutulur."""

    def __init__(self, en_cok=32):
        self.l = collections.deque(maxlen=en_cok)

    def ekle(self, metin, an, bitis, soru=False):
        m = " ".join(str(metin or "").split())
        if not m:
            return
        if self.l and self.l[-1]["metin"] == m and an - self.l[-1]["an"] < 2.0:
            self.l[-1]["bitis"] = max(self.l[-1]["bitis"], bitis)
            return
        self.l.append({"metin": m, "an": an, "bitis": max(an, bitis), "soru": bool(soru)})

    def metin(self, an, pencere_sn):
        return " ".join(x["metin"] for x in self.l if x["bitis"] + pencere_sn >= an)

    def soru(self, an, pencere_sn):
        """Son seslendirilen parça soru muydu (ve pencerenin içinde mi): kısa cevap ("evet") kapıya ve süzgece takılmaz."""
        son = self.l[-1] if self.l else None
        return bool(son and son["soru"] and son["bitis"] + pencere_sn >= an)


# ---------------------------------------------------------------------------------------------------- etkin uç (2026-12-02 gece)
# Sahibinin kararı: "Her cihaz kendi mikrofonundan; aynı anda da sadece biri dinler. Böylece yankı da gider." Bir anda TEK
# etkin uç vardır: hem Maestro'nun sesinin çaldığı hem dinlenen cihaz. Öbür cihazların konuşma tanıması KAPALIDIR (bağlantı
# yok, ses buluta gitmez); yalnız yerel uyandırma (konsolda mikrofon düğmesi / çekirdeğe dokunma / alkış, Ana PC'de pencerenin
# açılması / çift alkış / tepsi, televizyonda kumandanın Seç tuşu) çalışır ve o cihazı etkin uç yapar.
# Uç anahtarı panelde: konsol sekmesi "konsol:<kimlik>", masa bağlantıları (Ana PC penceresi, SENSEI, televizyon) "ajan:<aj_…>"
# (aynı ajanın bütün bağlantıları tek uç), uç protokolünü bilmeyen eski istemci "eski:<n>".
# Değişim kuralları (belgede tablo: sunucu/pi/panel/ses_ucu.py, ajan/MASA-TASARIM.md "Etkin uç"):
#   güçlü üstlenme (yerel uyandırma, söz "televizyona geç", hitapla devir)  her zaman alır (izin ve dinleyebilirlik şartıyla)
#   zayıf üstlenme (sayfa açılışı "Her zaman dinle", yeniden bağlanma)      yalnız etkin uç boşken ya da zaten kendisiyse
#   bırakma (konsolda mikrofonu kapatmak, televizyonda Seç ile kapatmak)    etkin uç BOŞALIR (kimse dinlemez)
#   uç gitti (bağlantı koptu, pencere kapandı, dinleyemez oldu, TV uyudu)    bir ÖNCEKİ uca döner (hâlâ dinleyebiliyorsa), yoksa boş
#   hitap "Sensei, …" (etkin uçta; SENSEI dinleyebiliyorsa)                 etkin uç SENSEI'ye geçer (devir: geldiği uç tutulur);
#                                                                             SENSEI hoparlörsüzse ses geldiği uçta kalır (aşağıda)
#   hitap "Maestro, …" (SENSEI'de, uç oraya devirle geldiyse)               devrin geldiği uca döner
# Söz kabulü: yeni istemcinin mikrofon sözü yalnız sözün bittiği anda etkin uçtaysa kabul edilir (yarış: geçmişten bakılır);
# eski istemcinin sözü etkin uç boşken kabul edilir ve onu etkin uç yapar, başka uç etkinken reddedilir (günlüğe yazılır).
# Durum yalnız bellektedir: panel yeniden başlayınca boş; önceden etkin olan istemci yeniden bağlanınca zayıf üstlenir.
ETKIN_UC_GECMIS = 32


def etkin_uc_acik_mi(deger):
    """MAESTRO_ETKIN_UC: boş ya da açık değer → True (varsayılan açık); "kapali"/"0"/"hayir"… → False (bugünkü davranış)."""
    d = " ".join(str(deger if deger is not None else "").split()).lower()
    return d not in _KAPALI


def basinda_sn_coz(deger, varsayilan=120.0):
    """MAESTRO_TV_BASINDA_SN → saniye (0..3600; 0: televizyon hiç "başında" saymaz; boş ya da bozuksa 120, karakter süresi).
    MAESTRO_SENSEI_BASINDA_SN de bununla çözülür (varsayılanı televizyonunki)."""
    return float(_sayi(deger, varsayilan, 0.0, 3600.0))


SENSEI_NOT_SN = 600.0


def sensei_not_sn_coz(deger):
    """MAESTRO_SENSEI_SES_NOT_SN → "sesim şimdilik buradan" notunun en sık söylenme aralığı (sn; 0..86400; 0 kapatır; boş ya
    da bozuksa 600)."""
    return float(_sayi(deger, SENSEI_NOT_SN, 0.0, 86400.0))


class EtkinUc:
    """Etkin uç (dinleme yeri) ve kısa geçmişi. `onceki`: uç gidince dönülecek yer; `devir`: hitapla SENSEI'ye geçildiyse
    geçişin geldiği uç ("Maestro, …" ile oraya dönülür)."""

    def __init__(self):
        self.uc, self.an, self.neden, self.onceki, self.devir = None, 0.0, "baslangic", None, None
        self.gecmis = collections.deque([(0.0, None)], maxlen=ETKIN_UC_GECMIS)

    def degistir(self, uc, an, neden, devir=None):
        """Etkin ucu değiştirir (None: boş); değiştiyse True. Önceki uç (boş değilse) `onceki` olur."""
        if uc == self.uc:
            return False
        if self.uc is not None:
            self.onceki = self.uc
        if self.onceki == uc:
            self.onceki = None
        self.uc, self.an, self.neden = uc, float(an), str(neden or "")
        self.devir = devir if uc is not None else None
        self.gecmis.append((float(an), uc))
        return True

    def birak(self, an, neden):
        """Etkin uç kendisi bıraktı (mikrofonu kapattı, Seç ile kapattı): boşalır ve bırakan uç "önceki" olarak tutulmaz
        (sonra gelen bir uç giderse dinleme bırakılmış yere kendiliğinden dönmez)."""
        d = self.degistir(None, an, neden)
        self.onceki = None
        return d

    def etkin_miydi(self, uc, an):
        """`an` anında etkin uç `uc` muydu (geçmişten; söz bittiği anda etkin olan uç sözünü kaybetmez)."""
        if uc is None:
            return False
        sonuc = None
        for t, u in self.gecmis:
            if t <= an:
                sonuc = u
            else:
                break
        return sonuc == uc

    def unut(self, uc):
        """Kalıcı olarak giden uç (bağlantısı kapandı, geri gelmedi) önceki/devir olarak tutulmaz."""
        if self.onceki == uc:
            self.onceki = None
        if self.devir == uc:
            self.devir = None


def ustlen_karari(etkin, uc, guclu, dinleyebilir, izin_neden="", acik=True):
    """Üstlenme isteği: (verildi mi, ret nedeni). izin_neden: uç izinliyse "", değilse "izin_kapali" / "kapali_ayar"
    (televizyona ses kapalı). Ayar kapalıysa "etkin_uc_kapali"."""
    if not acik:
        return False, "etkin_uc_kapali"
    if izin_neden:
        return False, izin_neden
    if not dinleyebilir:
        return False, "dinleyemez"
    if guclu or etkin is None or etkin == uc:
        return True, ""
    return False, "baska_uc"


def soz_karari(e, uc, yeni, bit, acik=True):
    """Mikrofondan gelen sözün etkin uç kuralı: "kabul" | "ustlen" (eski istemci, etkin uç boş: söz geçer, uç etkin olur) |
    "red" (söz etkin uç dışından: eski istemci ya da yarış). `bit`: sözün bittiği an (panelin saatiyle)."""
    if not acik:
        return "kabul"
    if uc is not None and (e.uc == uc or e.etkin_miydi(uc, bit)):
        return "kabul"
    if not yeni and e.uc is None:
        return "ustlen"
    return "red"


def gitti_karari(e, uc, uygun):
    """Uç gitti (bağlantısı kapandı ya da artık dinleyemiyor): etkin uç oysa nereye: ("onceki", hedef) önceki uç hâlâ uygunsa,
    ("bos", None) değilse; etkin uç değilse ("degisme", None). `uygun(uc)`: uç dinleyebilir ve izinli mi."""
    if uc is None or e.uc != uc:
        return "degisme", None
    o = e.onceki
    if o is not None and o != uc and uygun(o):
        return "onceki", o
    return "bos", None


def hitap_devri(e, kaynak_uc, hitap, sensei_uc, sensei_hazir, uygun):
    """Hitapla devir (sahibinin kuralı, 2026-12-02 gece): etkin uçta "Sensei, …" denir ve SENSEI'nin ses ucu varsa (mikrofon +
    hoparlör bağlı, çevrimiçi) etkin uç SENSEI'ye geçer; SENSEI'de "Maestro, …" denir ve uç oraya devirle geldiyse devrin
    geldiği uca döner. (yeni uç, neden) ya da (None, "") (bugünkü davranış: karakter aynı uçtan yanıtlar).
    `sensei_hazir`: SENSEI dinleyebiliyor. Hoparlörü yoksa (ses_verebilir:false) devir yine olur; sesin nerede kalacağına
    panel karar verir (etkin_hitap: ses sözün geldiği uçta kalır)."""
    if kaynak_uc is None or e.uc != kaynak_uc:
        return None, ""
    if hitap == "sensei" and sensei_uc and sensei_hazir and kaynak_uc != sensei_uc:
        return sensei_uc, "hitap_devir"
    if hitap == "maestro" and sensei_uc and kaynak_uc == sensei_uc and e.devir and e.devir != kaynak_uc and uygun(e.devir):
        return e.devir, "hitap_donus"
    return None, ""


UC_RED_METNI = {
    "etkin_uc_kapali": "Etkin uç ayarda kapalı (MAESTRO_ETKIN_UC); televizyon dinlemez.",
    "kapali_ayar": "Televizyona ses ayarda kapalı; dinleme açılamaz.",
    "izin_kapali": "Bu cihazın dinleme izni kapalı (konsolda ajan izinleri).",
    "dinleyemez": "Bu cihaz şu an dinleyemiyor.",
    "baska_uc": "",
}


# ---------------------------------------------------------------------------------------------------- SENSEI dinleme ucu (2026-12-02 gece)
# SENSEI etkin uç düzenine kalıcı bir "dinleme bağlantısı"yla (/ws?dinleme=1) katılır; şimdilik hoparlörü yoktur ("uc"
# merhaba/durum/al iletisinde ses_verebilir:false). Kural: dinleme SENSEI'de olabilir, ses başka yerde (ya da hiçbir yerde);
# "dinleme televizyondaysa ses de televizyondadır" değişmezi aynen sürer. Ses veremeyen uca hiçbir ses gitmez; SENSEI'nin
# mikrofonundan gelen turun sesi ses ucu televizyonsa televizyonda, "cihaz"sa hitapla devrin geldiği uçta (hâlâ çalabiliyorsa)
# çalar, yoksa hiçbir yerde (yanıt SENSEI'nin ekranında yazıyla). Hitapla SENSEI'ye geçişte bir kez kısa not (SENSEI'nin
# sesiyle, devrin geldiği uçtan; MAESTRO_SENSEI_SES_NOT_SN'de bir). Uygulaması panel.py "etkin uç" bölümünde.
# Karakter cihaza sabit (2026-12-03 gece, sahibinin kararı: "SENSEI sesi sadece SENSEI'de kalacak. 'Televizyona geçer misin'
# dersem 'artık konuşmayı Maestro'ya veriyorum, ben bu kutunun içinden çıkamam' gibi şeyler söyleyip TV'de Maestro devam
# edecek: 'geldim patron, SENSEI'den konuşmayı devraldım' diyecek gibi."). SENSEI'den başka cihaza geçişte önce SENSEI kendi
# cihazında devreder (SENSEI_DEVREDER, kendi sesiyle), sonra hedefte Maestro devralır (MAESTRO_DEVRALDI); ters yönde önce
# Maestro sözün geldiği cihazda bırakır (MAESTRO_BIRAKIR), SENSEI kendi cihazında karşılar (SENSEI_KARSILAR). "siz" hitabı,
# emir kipi yok (CLAUDE.md üslup kuralı).
SENSEI_DEVREDER = ("Artık konuşmayı Maestro'ya veriyorum; ben bu kutunun içinden çıkamam!",
                   "Sözü Maestro'ya bırakıyorum; ben buradan çıkamıyorum ama ekranım hep burada!",
                   "Maestro'ya devrediyorum efendim; bu kutu bana dar ama evim burası!")
MAESTRO_DEVRALDI = ("Geldim efendim; konuşmayı SENSEI'den devraldım.", "Buradayım efendim; sözü SENSEI'den aldım.",
                    "Devraldım efendim; buradan devam ediyorum.")
MAESTRO_BIRAKIR = ("Sözü SENSEI'ye bırakıyorum.", "Konuşmayı SENSEI'ye veriyorum.", "SENSEI devralıyor, efendim.")
SENSEI_KARSILAR = ("Buradayım efendim; sizi dinliyorum!", "Devraldım efendim; buyurun!", "SENSEI burada; dinliyorum!")
SENSEI_BAGLI_DEGIL = "SENSEI şu an bağlı değil."
# "Mikrofonu kapat" (2026-12-03 gece, sahibinin kararı: "Mikrofonu kapat dersem dinlemeyi de kapatsın"): uç dinlemeyi bırakır,
# başka cihaza devretmez; kısa onay o cihazın karakteriyle.
MIK_KAPATTIM = ("Mikrofonu kapattım.", "Tamam, mikrofon kapalı.", "Mikrofonu kapattım; artık dinlemiyorum.")
SENSEI_MIK_KAPATTIM = ("Mikrofonu kapattım; ekranıma dokunduğunuzda yeniden açılır.",
                       "Tamam, kulaklarımı kapattım; ekranıma dokununca açılır!")


def sec(cumleler):
    """Çeşitli cümlelerden biri (aynı cümle her seferinde tekrarlanmasın)."""
    return random.choice(tuple(cumleler))


SENSEI_SES_NOTU = "Sesim şimdilik buradan; dinleme bende!"
SENSEI_DINLEME = "Dinleme SENSEI'de."
SENSEI_SES_TV = "Ses televizyonda kalıyor."
SENSEI_SES_KALIYOR = "Sesim şimdilik %s üzerinde kalıyor."
SENSEI_SES_YOK = "Sesim şimdilik hiçbir cihazdan çıkmıyor; yanıtlarım SENSEI'nin ekranında yazılı."
SENSEI_GECEMEDIM = "SENSEI'ye geçemedim; SENSEI şu an dinleyemiyor."
SENSEI_BIRAKILDI = "SENSEI artık dinlemiyor; şu an hiçbir cihaz dinlemiyor."


def ses_verebilir_karari(bildirimler):
    """Ucun bağlantılarının ses_verebilir bildirimlerinden (True / False / None: bildirmedi) ucun kararı: biri True dediyse
    True; hiçbiri True demedi ve biri False dediyse False; hiç bildirilmediyse True (konsol, Ana PC, televizyon bugünkü gibi)."""
    l = list(bildirimler)
    if any(x is True for x in l):
        return True
    return not any(x is False for x in l)
