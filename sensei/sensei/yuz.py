"""Yüz: sesli asistanın ekrandaki durumu (saf mantık; çizim sayfalar/yuz.py'de).

Bu modül Pillow'a ve çerçeve arabelleğine dokunmaz; birim testleri her yerde çalışır.

Denetim soketi sözleşmesi (bağlantı başına tek satır, en çok 4096 bayt, UTF-8):

  yuz {"durum": "...", "metin": "...", "zarf": [0..1, ...], "bas": <time.monotonic()>, "ileti": "...",
       "duygu": "..."}
    durum  uyku | dinliyor | duyuyor | anliyor | dusunuyor | konusuyor | onay | hata | mik_yok
           (0.6.0) dinliyor: SENSEI etkin uç, mikrofon açık, konuşma bekleniyor (dikkatli gözler, metin: kısa not,
           zarf: mikrofon düzeyi → ince çerçeve dalgası); duyuyor: konuşma algılandı (metin: canlı döküm, "Siz: …").
           Verilmezse durum değişmez (yalnız metin/zarf güncellenir; {} = "hâlâ buradayım").
           Bilinmeyen durum reddedilir. Durum değişince verilmeyen alanlar temizlenir.
    metin  duyuyor: kullanıcının sözü (canlı altyazı); konusuyor: Maestro'nun yanıtı;
           anliyor/dusunuyor: soluk altyazı; onay: onaylanacak işin kısa adı.
    zarf   0..1 genlikler, 100 ms adım (yüzün çerçevesindeki dalga bununla oynar; eskiden ağız).
           Her gönderim öncekinin yerine geçer.
    bas    zarfın ilk örneğinin çalındığı an, time.monotonic() cinsinden (aynı makine). Yoksa ya
           da bir saatten uzaksa alındığı an sayılır.
    ileti  hata ve mik_yok için kısa açıklama.
    duygu  isteğe bağlı göz ifadesi (DUYGULAR); verilmezse durumdan türer, "" türetmeye döndürür.
           Bilinmeyen duygu yok sayılır. Durum değişince (yeniden verilmezse) temizlenir.
    karakter  "maestro" | "sensei" | "" (0.5.0, hitapla devir): yanıtı kim veriyor. Yüz sayfasında küçük etiket;
           Maestro konuşurken gözler kehribar-beyaz, SENSEI kendi renginde. Bilinmeyen değer yok sayılır. Durum
           değişince KORUNUR, yalnız dinlenmeye (uyku/mik_yok) geçince temizlenir.
  Geçersiz alanlar (yanlış tür, sayı olmayan zarf öğesi, NaN, bilinmeyen duygu) sessizce yok sayılır.

  olay {"zaman": <epoch sn | ISO 8601 | "SS:DD[:ss]">, "tur": "kullanici|maestro|onay|hata|bilgi",
        "metin": "..."}
    Maestro sayfasındaki "son olaylar" listesine eklenir (son 20 kayıt, yalnız bellekte).
    metin zorunlu; geçersiz tur "bilgi", geçersiz zaman "şimdi" sayılır.

Sayfa yönlendirme (Yonlendirici): yüz ana sayfadır. Elle gezinilmiyorken ve yüz dinlenirken
(uyku/mik_yok) ne görüneceğini döngü kipi belirler (BeklemeDongusu; varsayılan "yalnız yüz", ayarla "yüz + saat":
YUZ_DONGU_SN yüz, SAAT_DONGU_SN saat arasında gidip gelir, ya da "yalnız saat"); yüz uyanıkken (dinliyor,
düşünüyor, konuşuyor, onay, hata …) hep yüz görünür. Elle sayfa değiştirilince döngü durur; ayardaki
`bekleme_donus_sn` (120 sn) dokunulmazsa ana sayfaya (yüz) dönülür ve döngü baştan başlar. Elle gezinirken yüz
uyanırsa (son ELLE_KORUMA_SN içinde sayfa değiştirilmediyse) yüz sayfasına geçilir, uykuya dönüşten DONUS_SN sonra
elle seçilmiş sayfaya dönülür. Kendiliğinden (döngüdeyken) uyanışta yüz uyuduktan sonra DONUS_SN ekranda kalır.
BAYAT_SN boyunca hiç `yuz` komutu gelmezse (istemci çöktüyse) yüz kendiliğinden uykuya geçer.
"""

import json
import math
import textwrap
import time
from datetime import datetime

DURUMLAR = ("uyku", "dinliyor", "duyuyor", "anliyor", "dusunuyor", "konusuyor", "onay", "hata", "mik_yok")
DINLENME = ("uyku", "mik_yok")   # bu durumlarda dönüş sayacı işler, ekran 1 Hz'e iner
ETIKET = {
    "uyku": "UYKU",
    "dinliyor": "DİNLİYORUM",
    "duyuyor": "DUYUYORUM",
    "anliyor": "ANLIYOR",
    "dusunuyor": "DÜŞÜNÜYOR",
    "konusuyor": "KONUŞUYOR",
    "onay": "ONAY BEKLİYOR",
    "hata": "HATA",
    "mik_yok": "MİKROFON YOK",
}

# İstemcinin isteyebileceği göz ifadeleri (çizimi sensei/goz.py IFADELER)
DUYGULAR = ("notr", "mutlu", "merakli", "uykulu", "saskin", "uzgun", "odakli", "dusunceli",
            "masum", "yaramaz", "gururlu", "sitemkar", "heyecanli")
KARAKTERLER = ("maestro", "sensei")

ZARF_ADIM = 0.1          # sn; zarf örnekleri arası
ZARF_EN_COK = 1200       # örnek (120 sn); 4096 bayt sınırı zaten bundan önce gelir
BAS_PAYI = 3600.0        # sn; bas bundan uzaksa yok sayılır (başka saat)
METIN_EN_COK = 600       # karakter
ILETI_EN_COK = 160
DONUS_SN = 20.0          # uykudan bu kadar sonra önceki sayfaya dön
ELLE_KORUMA_SN = 30.0    # elle sayfa değiştirildiyse bu süre yüz sayfasına zorla geçme
BAYAT_SN = 300.0         # bu kadar komut gelmezse uyanık durumdan uykuya geç
BAYAT_KONUSMA_SN = 60.0  # "konusuyor" için daha kısa: konuşma parçaları birkaç sn'de bir gelir; yarıda kalan bir söyletme
                         # (sensei-soyle çıkış 5) yüzü 'konuşuyor'da asılı bırakıp sonrakileri 5 dk "meşgul" yapmasın
YUZ_DONGU_SN = 10.0      # dinlenirken döngüde yüzün ekranda kaldığı süre (ayar: yuz_dongu_yuz_sn)
SAAT_DONGU_SN = 5.0      # döngüde saatin ekranda kaldığı süre (ayar: yuz_dongu_saat_sn; 0 = döngü yok)

OLAY_TURLERI = ("kullanici", "maestro", "onay", "hata", "bilgi")
OLAY_EN_COK = 20
OLAY_METIN_EN_COK = 300


# ---------------------------------------------------------------- ayrıştırma

def _temiz_metin(deger, en_cok):
    """Dize değilse None; denetim karakterleri ve boşluk dizileri tek boşluğa iner, uzunluk kırpılır."""
    if not isinstance(deger, str):
        return None
    s = "".join(c if c.isprintable() else " " for c in deger)
    return " ".join(s.split())[:en_cok]


def _sayi(deger):
    """Sonlu int/float ise float, değilse None (bool sayı sayılmaz)."""
    if isinstance(deger, bool) or not isinstance(deger, (int, float)):
        return None
    deger = float(deger)
    return deger if math.isfinite(deger) else None


def _json_nesne(govde):
    try:
        veri = json.loads(govde)
    except (ValueError, TypeError):
        raise ValueError("geçersiz JSON") from None
    if not isinstance(veri, dict):
        raise ValueError("JSON nesnesi bekleniyor")
    return veri


def ayristir_yuz(govde):
    """`yuz` komutunun JSON gövdesi → geçerli alanlar sözlüğü. Bilinmeyen durumda ValueError."""
    veri = _json_nesne(govde)
    alanlar = {}
    if "durum" in veri:
        durum = veri["durum"]
        if not isinstance(durum, str) or durum.strip().lower() not in DURUMLAR:
            raise ValueError(f"bilinmeyen durum: {durum!r}")
        alanlar["durum"] = durum.strip().lower()
    metin = _temiz_metin(veri.get("metin"), METIN_EN_COK)
    if metin is not None:
        alanlar["metin"] = metin
    ileti = _temiz_metin(veri.get("ileti"), ILETI_EN_COK)
    if ileti is not None:
        alanlar["ileti"] = ileti
    zarf = veri.get("zarf")
    if isinstance(zarf, list):
        sayilar = [_sayi(v) for v in zarf[:ZARF_EN_COK]]
        if all(v is not None for v in sayilar):
            alanlar["zarf"] = tuple(min(1.0, max(0.0, v)) for v in sayilar)
    bas = _sayi(veri.get("bas"))
    if bas is not None:
        alanlar["bas"] = bas
    duygu = veri.get("duygu")
    if isinstance(duygu, str) and duygu.strip().lower() in DUYGULAR + ("",):
        alanlar["duygu"] = duygu.strip().lower()
    karakter = veri.get("karakter")
    if isinstance(karakter, str) and karakter.strip().lower() in KARAKTERLER + ("",):
        alanlar["karakter"] = karakter.strip().lower()
    return alanlar


def _zaman_coz(deger, simdi):
    """olay zamanı → epoch sn. Anlaşılmazsa simdi."""
    sayi = _sayi(deger)
    if sayi is not None:
        if sayi > 1e11:          # milisaniye verilmiş
            sayi /= 1000.0
        return sayi if 1e9 < sayi < 1e10 else simdi
    if isinstance(deger, str) and deger.strip():
        s = deger.strip()
        try:
            return datetime.fromisoformat(s).timestamp()   # saat dilimsizse yerel saat
        except ValueError:
            pass
        parca = s.split(":")
        if 2 <= len(parca) <= 3 and all(p.isdigit() for p in parca):
            sa, dk, sn = (int(p) for p in parca + ["0"] * (3 - len(parca)))
            if sa < 24 and dk < 60 and sn < 60:
                lt = time.localtime(simdi)
                return time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, sa, dk, sn, 0, 0, -1))
    return simdi


def ayristir_olay(govde, simdi=None):
    """`olay` komutunun JSON gövdesi → {"zaman", "tur", "metin"}. Metin yoksa ValueError."""
    simdi = time.time() if simdi is None else simdi
    veri = _json_nesne(govde)
    metin = _temiz_metin(veri.get("metin"), OLAY_METIN_EN_COK)
    if not metin:
        raise ValueError("olay metni gerekli")
    tur = veri.get("tur")
    tur = tur.strip().lower() if isinstance(tur, str) else ""
    return {
        "zaman": _zaman_coz(veri.get("zaman"), simdi),
        "tur": tur if tur in OLAY_TURLERI else "bilgi",
        "metin": metin,
    }


# ---------------------------------------------------------------- dinleme göstergesi (0.6.0)
# Ses istemcisi `dinleme <json>` komutuyla bildirir (etkin uç düzeni; bkz. sensei/ses/etkin.py). Ekran bunu üst şeritte
# mikrofon göstergesi (her sayfada: mikrofon açıkken her zaman görünür, gizlilik) ve yüz sayfasında "dinleme: televizyonda"
# gibi sakin bir satır olarak gösterir. Alanlar:
#   mik  kapali | yerel (yalnız yerel uyandırma: alkış; ses buluta gitmez) | dinliyor (etkin uç, tanıma kapalı) |
#        bulut (konuşma tanıma bağlantısı açık: ses ElevenLabs'e gidiyor) | sozcuk (0.7.0: cihaz "Sensei" sözcüğünü
#        kendisi dinliyor; ses buluta gitmez; soluk camgöbeği) | konusuyor (0.7.1: kendi sesim hoparlörden çalıyor,
#        mikrofon dinlemiyor; üst şeritte gösterge yok, yüzde "susturmak için dokunun")
#   uc   ben | baska | bos | kapali (panelde etkin uç kapalı) | yok (panele bağlı değil)
#   yer  etkin ucun adı (baska iken), tur: televizyon | konsol | masa | sensei
#   ses  yanıtlarımın sesi nerede: yok (hiçbir yerde: yanıt ekranda) | televizyon | cihaz (sözün geldiği uç) | burada
# DINLEME_BAYAT_SN içinde güncellenmezse (ses istemcisi durdu) gösterge kapanır: mikrofon da ses istemcisiyle kapanır.
DINLEME_MIK = ("kapali", "yerel", "dinliyor", "bulut", "sozcuk", "konusuyor")
DINLEME_UC = ("ben", "baska", "bos", "kapali", "yok")
DINLEME_BAYAT_SN = 90.0
_YER_EKI = {"televizyon": "televizyonda", "konsol": "konsolda"}


def ayristir_dinleme(govde):
    """`dinleme` komutunun JSON gövdesi → alanlar. Geçersiz mik/uc ValueError; öbür geçersiz alanlar yok sayılır."""
    veri = _json_nesne(govde)
    a = {}
    mik = veri.get("mik", "kapali")
    if mik not in DINLEME_MIK:
        raise ValueError(f"bilinmeyen mik: {mik!r}")
    uc = veri.get("uc", "yok")
    if uc not in DINLEME_UC:
        raise ValueError(f"bilinmeyen uc: {uc!r}")
    a["mik"], a["uc"] = mik, uc
    for k, n in (("yer", 40), ("tur", 12), ("ses", 16), ("not", 60)):
        v = _temiz_metin(veri.get(k), n)
        a[k] = v or ""
    # 0.7.1: takip penceresinin kalan süresi (sn, gönderildiği anda) ve toplamı; geçersizse 0
    for k, ust in (("pencere", 600.0), ("pencere_sn", 600.0)):
        v = veri.get(k, 0)
        a[k] = float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v <= ust else 0.0
    return a


class DinlemeDurumu:
    """Ses istemcisinin son bildirdiği dinleme durumu (yalnız bellekte)."""

    def __init__(self):
        self.alanlar = {"mik": "kapali", "uc": "yok", "yer": "", "tur": "", "ses": "", "not": ""}
        self.an = -math.inf

    def uygula(self, alanlar, simdi):
        self.alanlar = dict(alanlar)
        self.an = simdi

    def gecerli(self, simdi):
        """Bayatsa (ses istemcisi DINLEME_BAYAT_SN'dir sessiz) mikrofon kapalı ve bağlantı yok sayılır. 0.7.1:
        pencere_kalan = gönderildiğinden bu yana geçen süre düşülmüş kalan (sn)."""
        if simdi - self.an > DINLEME_BAYAT_SN:
            return {"mik": "kapali", "uc": "yok", "yer": "", "tur": "", "ses": "", "not": "", "pencere_kalan": 0.0,
                    "pencere_sn": 0.0}
        a = dict(self.alanlar)
        a["pencere_kalan"] = max(0.0, float(a.get("pencere") or 0.0) - (simdi - self.an))
        a["pencere_sn"] = float(a.get("pencere_sn") or 0.0)
        return a

    def ozet(self, simdi):
        return dict(self.gecerli(simdi), yas_sn=None if self.an == -math.inf else round(simdi - self.an, 1))


def pasif_satir(d):
    """Yüz dinlenirken (etkin uç başka yerde) altyazı yerinde küçük, sakin satır; yoksa "". 0.7.0: yerel sözcük
    dinleniyorsa (mik "sozcuk") «Sensei» denebileceği söylenir."""
    if d.get("not") == "mikrofon kapalı":
        return "mikrofon kapalı · açmak için dokunun"   # 0.7.1: "mikrofonu kapat" denmiş
    uc = d.get("uc")
    sozcuk = d.get("mik") == "sozcuk"
    if uc == "baska":
        yer = _YER_EKI.get(d.get("tur")) or (f"{d['yer']}'de" if d.get("yer") else "başka cihazda")
        if sozcuk:
            return f"dinleme {yer} · «Sensei» deyin ya da dokunun"
        return f"dinleme {yer} · buraya almak için mikrofona dokunun"
    if uc == "bos":
        if sozcuk:
            return "hiçbir cihaz dinlemiyor · «Sensei» deyin ya da dokunun"
        return "şu an hiçbir cihaz dinlemiyor · dinlemem için dokunun"
    return d.get("not") or ""


def mik_renk_adi(d):
    """Üst şerit mikrofon göstergesinin rengi: None (mikrofon kapalı; 0.7.1 "konusuyor": kendi sesim çalarken mikrofon
    dinlemez) | "soluk" | "camgobegi" (0.7.0: yerel sözcük, soluk camgöbeği) | "vurgu" | "kirmizi"."""
    return {"yerel": "soluk", "sozcuk": "camgobegi", "dinliyor": "vurgu", "bulut": "kirmizi"}.get(d.get("mik"))


# ---------------------------------------------------------------- durum makinesi ve sayfa yönlendirme

class YuzDurumu:
    """Yüzün durumu ve yüz sayfasına geçiş/dönüş kararları. Zamanlar time.monotonic() cinsinden."""

    def __init__(self, simdi=None):
        simdi = time.monotonic() if simdi is None else simdi
        self.durum = "uyku"
        self.metin = ""
        self.ileti = ""
        self.zarf = ()
        self.bas = simdi
        self.duygu = ""             # istemcinin istediği göz ifadesi ("" = durumdan türet)
        self.karakter = ""          # yanıtı veren karakter: "maestro" | "sensei" | "" (dinlenmeye geçince silinir)
        self.degisim = simdi        # son durum değişimi
        self.son_mesaj = simdi      # son `yuz` komutu
        self.mesaj_sayisi = 0       # 0: ses istemcisi hiç bağlanmadı
        self.dinlenme_t = simdi     # dinlenme durumuna giriş anı
        self.donus_no = None        # kendiliğinden geçişte bırakılan sayfa (dönülecek yer)
        self.elle_t = -math.inf     # son elle sayfa değiştirme

    def uygula(self, alanlar, simdi):
        """Ayrıştırılmış alanları uygular. Durum değiştiyse True."""
        yeni = alanlar.get("durum", self.durum)
        degisti = yeni != self.durum
        if degisti:
            self.durum = yeni
            self.degisim = simdi
            self.metin, self.ileti, self.zarf, self.bas, self.duygu = "", "", (), simdi, ""
            if yeni in DINLENME:
                self.dinlenme_t = simdi
                self.karakter = ""
        if "duygu" in alanlar:
            self.duygu = alanlar["duygu"]
        if "karakter" in alanlar and self.durum not in DINLENME:
            self.karakter = alanlar["karakter"]
        if "metin" in alanlar:
            self.metin = alanlar["metin"]
        if "ileti" in alanlar:
            self.ileti = alanlar["ileti"]
        bas = alanlar.get("bas")
        if bas is not None and abs(bas - simdi) > BAS_PAYI:
            bas = None
        if "zarf" in alanlar:
            self.zarf = alanlar["zarf"]
            self.bas = simdi if bas is None else bas
        elif bas is not None:
            self.bas = bas
        self.son_mesaj = simdi
        self.mesaj_sayisi += 1
        return degisti

    def komut(self, alanlar, no, yuz_no, simdi, hatirla=True):
        """`yuz` komutunu uygular; gösterilecek sayfa numarasını döndürür.

        hatirla=False: o anki sayfa elle seçilmedi (bekleme döngüsü), uykudan sonra ona dönülmez."""
        degisti = self.uygula(alanlar, simdi)
        if degisti and self.durum != "uyku" and no != yuz_no:
            if simdi - self.elle_t < ELLE_KORUMA_SN:
                return no                   # elle seçim korunur
            self.donus_no = no if hatirla else None
            return yuz_no
        return no

    def elle_degisti(self, simdi):
        """Sayfa elle değiştirildi: seçim korunur, kendiliğinden dönüş iptal."""
        self.elle_t = simdi
        self.donus_no = None

    def zamanla(self, no, yuz_no, simdi):
        """Zaman aşımları. (yeni sayfa no, olay) döndürür; olay None | "bayat" | "donus"."""
        olay = None
        sinir = BAYAT_KONUSMA_SN if self.durum == "konusuyor" else BAYAT_SN
        if self.durum not in DINLENME and simdi - self.son_mesaj > sinir:
            self.uygula({"durum": "uyku"}, simdi)
            self.mesaj_sayisi -= 1          # bu bir istemci mesajı değil
            olay = "bayat"
        if self.donus_no is not None and self.durum in DINLENME and simdi - self.dinlenme_t >= DONUS_SN:
            hedef, self.donus_no = self.donus_no, None
            if no == yuz_no:
                return hedef, "donus"
        return no, olay

    def sayfayi_tutuyor(self, no, yuz_no):
        """Genel "120 sn dokunulmazsa saate dön" kuralı şimdilik işlemesin mi?"""
        return no == yuz_no and (self.durum not in DINLENME or self.donus_no is not None)

    def ozet(self, simdi=None):
        simdi = time.monotonic() if simdi is None else simdi
        return {
            "durum": self.durum,
            "metin_uzunluk": len(self.metin),
            "ileti": self.ileti,
            "duygu": self.duygu,
            "karakter": self.karakter,
            "zarf_ornek": len(self.zarf),
            "zarf_kalan_sn": round(max(0.0, self.bas + len(self.zarf) * ZARF_ADIM - simdi), 2),
            "durum_yas_sn": round(simdi - self.degisim, 1),
            "son_mesaj_once_sn": round(simdi - self.son_mesaj, 1),
            "mesaj_sayisi": self.mesaj_sayisi,
            "donus_bekliyor": self.donus_no is not None,
        }


DONGU_KIPLERI = ("yuz", "yuz_saat", "saat")   # yalnız yüz | yüz + saat (süreli) | yalnız saat


class BeklemeDongusu:
    """Dinlenirken ekranda ne görüneceği. Kipler (ayar `yuz_dongu_kip`):

      yuz       yalnız yüz (varsayılan: otomatik sayfa geçişi kapalı)
      yuz_saat  yuz_sn yüz, saat_sn saat, … (saat_sn ya da yuz_sn 0 ise hep yüz: eski ayarlarla uyum)
      saat      yalnız saat: yüz uyuduktan sonraki ilk yüz evresinden (ilk_yuz_sn) sonra hep saat

    baslat(ilk=True): yüz uyanıkken her an çağrılır; uykuya dönünce ilk yüz evresi ilk_yuz_sn sürer
    (eski "uykudan 20 sn sonra saate dön" kuralı).
    """

    def __init__(self, yuz_sn=YUZ_DONGU_SN, saat_sn=SAAT_DONGU_SN, ilk_yuz_sn=DONUS_SN, kip="yuz_saat"):
        self.yuz_sn, self.saat_sn, self.ilk_yuz_sn = float(yuz_sn), float(saat_sn), float(ilk_yuz_sn)
        self.kip = kip if kip in DONGU_KIPLERI else "yuz_saat"
        self.evre = "yuz"
        self.bas = None
        self.sure = self.yuz_sn
        self.gecis = 0              # baslat'tan beri evre değişimi sayısı

    def _ilk_sure(self, ilk):
        if ilk:
            return max(self.yuz_sn, self.ilk_yuz_sn)
        return 0.0 if self.kip == "saat" else self.yuz_sn

    def baslat(self, simdi, ilk=False):
        self.evre, self.bas, self.gecis = "yuz", simdi, 0
        self.sure = self._ilk_sure(ilk)

    def ayarla(self, yuz_sn=None, saat_sn=None, kip=None):
        """Süreleri/kipi yeniden başlatmadan değiştirir; süren evre yeni süresiyle sürer (başlangıcı korunur)."""
        if yuz_sn is not None:
            self.yuz_sn = float(yuz_sn)
        if saat_sn is not None:
            self.saat_sn = float(saat_sn)
        if kip is not None and kip in DONGU_KIPLERI:
            self.kip = kip
        if self.bas is not None and self.sure != 0.0:
            if self.evre == "saat":
                self.sure = self.saat_sn
            elif self.gecis:            # ilk (uykudan sonraki) yüz evresi değilse
                self.sure = self.yuz_sn

    def hep_yuz(self):
        return self.kip == "yuz" or (self.kip == "yuz_saat" and (self.yuz_sn <= 0 or self.saat_sn <= 0))

    def adim(self, simdi):
        """Sürenin dolduğu evreyi değiştirir; o anki evreyi ("yuz" | "saat") döndürür."""
        if self.bas is None:
            self.baslat(simdi)
        if self.hep_yuz():
            if self.evre != "yuz":
                self.evre, self.bas, self.sure = "yuz", simdi, self.yuz_sn
                self.gecis += 1
            return "yuz"
        if self.kip == "saat":
            if self.evre == "yuz" and simdi - self.bas >= self.sure:
                self.evre, self.bas, self.sure = "saat", simdi, self.saat_sn
                self.gecis += 1
            return self.evre
        if simdi - self.bas >= self.sure:
            self.evre = "saat" if self.evre == "yuz" else "yuz"
            self.sure = self.saat_sn if self.evre == "saat" else self.yuz_sn
            self.bas = simdi
            self.gecis += 1
        return self.evre

    def kalan(self, simdi):
        if self.bas is None or self.hep_yuz() or (self.kip == "saat" and self.evre == "saat"):
            return None
        return max(0.0, self.sure - (simdi - self.bas))


class Yonlendirici:
    """Hangi sayfanın görüneceği (saf mantık; uygulama.py her döngüde karar() çağırır).

    Kipler: otomatik (döngü; yüz uyanıksa yüz) ve elle (sayfa elle değiştirildi; döngü durur,
    elle_sn hareketsizlikten sonra ana sayfaya, yani yüze, dönülür). elle_sn 0 ise elle kip bitmez.
    """

    def __init__(self, yuz_no, saat_no, simdi, elle_sn=120.0, yuz_sn=YUZ_DONGU_SN, saat_sn=SAAT_DONGU_SN,
                 kip="yuz_saat"):
        self.yuz_no, self.saat_no = yuz_no, saat_no
        self.elle_sn = float(elle_sn or 0)
        self.elle = False
        self.son_etkinlik = simdi
        self.dongu = BeklemeDongusu(yuz_sn, saat_sn, kip=kip)
        self._etkindi = False       # önceki kararda yüz uyanıktı (uykuya dönüş anını yakalamak için)

    def ayarla(self, elle_sn=None, yuz_sn=None, saat_sn=None, kip=None):
        """Ayarlar sayfasından: yeniden başlatmadan uygulanır."""
        if elle_sn is not None:
            self.elle_sn = float(elle_sn or 0)
        self.dongu.ayarla(yuz_sn, saat_sn, kip)

    def etkinlik(self, simdi):
        """Ekrana dokunuldu (elle kipte bekleme süresi baştan)."""
        self.son_etkinlik = simdi

    def elle_secti(self, simdi):
        """Sayfa elle değiştirildi. Elle kip yeni başladıysa True."""
        yeni = not self.elle
        self.elle = True
        self.son_etkinlik = simdi
        return yeni

    def ana(self, simdi):
        """Otomatik kipe dön (ör. kalibrasyon bitti), döngü baştan."""
        self.elle = False
        self.son_etkinlik = simdi
        self.dongu.baslat(simdi)

    def karar(self, no, yd, simdi, tut=False, etkin=False):
        """(gösterilecek sayfa, neden). neden: None | "bayat" | "donus" | "ana" | "dongu" | "etkin".
        tut: yüz sayfası şu an bırakılmamalı (replik sürüyor): döngünün yüz evresi uzar.
        etkin: yüzde uyarı perdesi var (zil, duyuru): otomatik kipte yüz uyanık sayılır (döngü saate geçmez)."""
        yeni, olay = yd.zamanla(no, self.yuz_no, simdi)
        if yeni != no:                       # uykudan DONUS_SN sonra elle seçilmiş sayfaya dönüş
            self.son_etkinlik = simdi
            return yeni, "donus"
        if self.yuz_no is None:
            return no, olay
        if self.elle:
            if self.elle_sn and simdi - self.son_etkinlik > self.elle_sn \
                    and not yd.sayfayi_tutuyor(no, self.yuz_no):
                self.elle = False
                self._etkindi = False
                self.dongu.baslat(simdi)
                return self.yuz_no, "ana"
            return no, olay
        if etkin or yd.durum not in DINLENME or yd.donus_no is not None:
            self._etkindi = True
            return self.yuz_no, ("etkin" if no != self.yuz_no else olay)
        if self._etkindi:                    # yüz az önce uyudu: önce DONUS_SN yüz, sonra döngü
            self._etkindi = False
            self.dongu.baslat(min(simdi, yd.dinlenme_t), ilk=True)
        if tut and no == self.yuz_no and self.dongu.evre == "yuz" and self.dongu.bas is not None:
            return no, olay                  # süresi dolsa da yüz kalır; tut bitince saate geçilir
        evre = self.dongu.adim(simdi)
        hedef = self.saat_no if evre == "saat" and self.saat_no is not None else self.yuz_no
        return hedef, ("dongu" if hedef != no else olay)

    def ozet(self, simdi):
        kalan = self.dongu.kalan(simdi)
        return {
            "kip": "elle" if self.elle else "otomatik",
            "dongu_kip": self.dongu.kip if not self.dongu.hep_yuz() else "yuz",
            "evre": self.dongu.evre,
            "evre_kalan_sn": None if kalan is None else round(kalan, 1),
            "evre_gecis": self.dongu.gecis,
            "elle_kalan_sn": round(max(0.0, self.elle_sn - (simdi - self.son_etkinlik)), 1)
            if self.elle and self.elle_sn else None,
        }


# ---------------------------------------------------------------- altyazı ve zarf

def sigdir(metin, sutun, satir=2, bastan=True):
    """Metni en çok `satir` satıra, satır başına `sutun` karaktere sığdırır (eş aralıklı yazı tipi).

    bastan=True (altyazı): sığmayan kısım BAŞTAN kırpılır (canlı altyazıda son söz görünür kalır);
    kırpıldıysa ilk görünen satır "…" ile başlar. bastan=False (onay konusu, hata iletisi): baş
    görünür kalır, son satır "…" ile biter.
    """
    metin = " ".join((metin or "").split())
    if not metin or sutun < 2 or satir < 1:
        return []
    satirlar = textwrap.wrap(metin, width=sutun, break_long_words=True, break_on_hyphens=False)
    if len(satirlar) <= satir:
        return satirlar
    if not bastan:
        gorunen = satirlar[:satir]
        son = gorunen[-1] + "…"
        if len(son) > sutun:
            parca = gorunen[-1].rsplit(" ", 1)
            son = parca[0] + "…" if len(parca) == 2 else gorunen[-1][:sutun - 1] + "…"
        gorunen[-1] = son
        return gorunen
    gorunen = satirlar[-satir:]
    ilk = "…" + gorunen[0]
    if len(ilk) > sutun:
        parca = gorunen[0].split(" ", 1)
        ilk = "…" + parca[1] if len(parca) == 2 else "…" + gorunen[0][len(ilk) - sutun:]
    gorunen[0] = ilk
    return gorunen


def zarf_degeri(zarf, bas, simdi, adim=ZARF_ADIM):
    """Zarfın `simdi` anındaki genliği (örnekler arası doğrusal; öncesi ve sonrası 0)."""
    if not zarf:
        return 0.0
    t = (simdi - bas) / adim
    if t < 0 or t >= len(zarf):
        return 0.0
    i = int(t)
    a = zarf[i]
    b = zarf[i + 1] if i + 1 < len(zarf) else 0.0
    return a + (b - a) * (t - i)


def zarf_etkin(zarf, bas, simdi, adim=ZARF_ADIM):
    """Ağız şu an (ya da birazdan) oynuyor mu: kare hızını yükseltmek için."""
    return bool(zarf) and bas - 2.0 <= simdi < bas + len(zarf) * adim + 0.3


# ---------------------------------------------------------------- kare bütçesi

class Planlayici:
    """Her karede hangi bölgelerin güncelleneceğini seçer.

    Panelin sürücüsü bir karede yazılan bütün bantları TEK dikdörtgende birleştirip gönderir (ölçüm:
    ekranın üst ve alt kenarındaki iki ince bant aynı karede değişince aradaki ~200 satır da gitti,
    SPI'nin %70'i doldu). Bu yüzden bir karenin maliyeti değişen satır sayısı değil, seçilen bölgelerin
    KAPSAMI'dır (en üst satırdan en alt satıra). Sayfa her bölge için o anki "hedef" görünümü verir; planlayıcı
    kapsamı bütçeyi aşmayacak bölgeleri "gösterilen"e işler, kalanlar sonraki karelere kalır (çizim
    gösterilen değerlerden yapıldığı için bekleyen bölgenin pikselleri değişmez).
    Öncelik: en uzun süredir güncellenmemiş bölge (o hep gider). Seçimde bütçeden büyük bir bölge (gözler) varsa
    o kare için sınır buyuk_butce olur: gözlerin yanına yalnız kapsamı az büyüten komşu bölgeler eklenir.
    en_az_aralik: bölge başına en kısa yenileme aralığı.
    """

    def __init__(self, bolgeler, butce, en_az_aralik=None, buyuk_butce=None):
        self.bolgeler = dict(bolgeler)      # ad → (üst, alt) satır aralığı [üst, alt); eşitlikte bu sıra
        self.butce = butce
        self.buyuk_butce = butce if buyuk_butce is None else buyuk_butce
        self.en_az = dict(en_az_aralik or {})
        self.gosterilen = {}
        self.son = {}
        self.son_secilen = []
        self.taze = True

    def sifirla(self):
        """Sonraki planda bütün bölgeler birlikte işlenir (sayfa yeni açıldı: tam kare zaten gidecek)."""
        self.taze = True

    def planla(self, hedef, simdi):
        if self.taze:
            self.taze = False
            self.gosterilen = dict(hedef)
            self.son = {ad: simdi for ad in hedef}
            self.son_secilen = list(hedef)
            return self.son_secilen
        bekleyen = [ad for ad in self.bolgeler if hedef.get(ad) != self.gosterilen.get(ad)]
        # sıra: bölgenin yeniden güncellenebilir olduğu an (son + en kısa aralık); böylece altyazı, kendi
        # aralığı dolmadan "en eski" sayılıp yanına aldığı alt dalgayla üst dalgayı aç bırakmaz
        bekleyen.sort(key=lambda ad: self.son.get(ad, -math.inf) + self.en_az.get(ad, 0.0))
        uygun = [ad for ad in bekleyen if simdi - self.son.get(ad, -math.inf) >= self.en_az.get(ad, 0.0)]
        secilen, ust, alt, buyuk = [], 0, 0, False
        for ad in uygun:
            y0, y1 = self.bolgeler[ad]
            b = buyuk or y1 - y0 > self.butce
            if not secilen:                 # en eski bekleyen hep gider (bütçeden büyükse de)
                secilen, ust, alt, buyuk = [ad], y0, y1, b
                continue
            if max(alt, y1) - min(ust, y0) <= (self.buyuk_butce if b else self.butce):
                secilen.append(ad)
                ust, alt, buyuk = min(ust, y0), max(alt, y1), b
        for ad in secilen:
            self.gosterilen[ad] = hedef[ad]
            self.son[ad] = simdi
        self.son_secilen = secilen
        return secilen

    def bekliyor(self, hedef):
        return any(hedef.get(ad) != self.gosterilen.get(ad) for ad in self.bolgeler)
