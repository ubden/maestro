"""Uyarı perdesi: yüz sayfasının üstüne gelen zil (zamanlayıcı/alarm/hatırlatma) ve duyurular (saf mantık; Pillow'suz).

Öncelik: zil > kritik > uyari > bilgi. Aynı anda tek perde görünür; yüksek öncelikli gelen gösterileni sıraya geri iter.
- zil: dokununca ya da `sustur` ile susar; ZIL_SN (2 dk) dolunca kendiliğinden susar ("zaman_asimi" = kaçtı). Konuşma
  turunu beklemez (zaman önemli).
- duyuru: bilgi/uyari `sure_sn` (varsayılan 10/20 sn) görünür, kritik dokunulana kadar (en çok KRITIK_EN_COK_SN 10 dk).
  sensei-soyle ile aynı çakışma kuralı: yüz uyanıksa (ses istemcisinin turu, sensei-soyle) duyuru SIRAYA girer; tur
  başlarken görünen bilgi/uyari duyurusu sıraya geri döner (kritik kalır). Kritik en çok KRITIK_BEKLEME_SN bekler,
  sonra tur sürse de gösterilir. Uzun metin PARCA_SN'de bir değişen parçalarla (iki satır, 44 sütun) gösterilir.
- çözülme (coz(), 0.5.1): kaynağı "çözüldü" bildirdiğinde eşleşen duyuru perdeleri (görünen ve sıradaki) kapanır;
  görünen kapandıysa ve yüz boşsa yerine COZULDU_SN'lik kısa "çözüldü" görünümü gelir (yeşil, önce rahatlamış sonra
  sakin gözler; siddet "cozuldu"). Bu görünüm sıraya dönmez: tur başlarsa ya da daha önemli perde gelirse biter.
  Hangi perdenin eşleştiğine çağıran karar verir (duyuru.cozer_mi: aynı kaynak + aynı anahtar ya da aynı metin).
Görünüm (gorunum()): gözlerin durumu/duygusu/rengi, çerçeve dalgasının zarfı, altyazı satırları, üst şerit etiketi.
"""

import itertools
import math
import time
from dataclasses import dataclass, field

from . import goz as gz
from . import yuz as yz
from .soyle import parcala

ONCELIK = {"cozuldu": 0, "bilgi": 0, "uyari": 1, "kritik": 2, "zil": 3, "nobet": 2}
NOBET_SN = 8.0              # nöbet hareket tepkisi (0.6.1): gözler irkilir, çerçeve kırmızı yanar, "Hareket: SS:DD"
SIDDETLER = ("bilgi", "uyari", "kritik")
SURE_VARSAYILAN = {"bilgi": 10.0, "uyari": 20.0}
KRITIK_EN_COK_SN = 600.0
KRITIK_BEKLEME_SN = 120.0
ZIL_SN = 120.0
PARCA_SN = 4.0
IFADE_DEGISIM_SN = 4.5      # zil ve kritikte kaşlı iki ifade arasında gidip gelir (kaş yeniden görünsün)
SIRA_EN_COK = 20
COZULDU_SN = 5.0            # "çözüldü" görünümü (kapanan perdenin yerine) bu kadar kalır
COZULDU_SAKIN_SN = 2.5      # ilk bu kadar rahatlamış (mutlu, yeşil), sonra sakin (nötr, yumuşak renk)

ETIKET = {"bilgi": "BİLGİ", "uyari": "UYARI", "kritik": "KRİTİK", "zil": "ZİL", "cozuldu": "ÇÖZÜLDÜ",
          "nobet": "NÖBET · HAREKET"}
# gözler: (yüz durumu, duygular) — durumun rengi goz.DURUM_RENK'ten (onay kehribar, hata kırmızı)
GOZ = {"bilgi": ("anliyor", ("merakli",)), "uyari": ("onay", ("odakli", "merakli")),
       "kritik": ("hata", ("saskin", "uzgun")), "zil": ("onay", ("heyecanli", "saskin")),
       "cozuldu": ("anliyor", ("mutlu", "notr")), "nobet": ("hata", ("saskin", "nobette"))}
RENK = {"bilgi": gz.VURGU, "uyari": gz.UYARI, "kritik": gz.KOTU, "zil": gz.UYARI, "cozuldu": gz.IYI, "nobet": gz.KOTU}
COZULDU_SAKIN_RENK = gz.karistir(gz.IYI, gz.VURGU, 0.5)
YAZI_RENK = {"bilgi": gz.YAZI, "uyari": gz.UYARI, "kritik": gz.KOTU, "zil": gz.YAZI, "cozuldu": gz.IYI, "nobet": gz.KOTU}
# çerçeve dalgası (yz.ZARF_ADIM = 100 ms adım)
DESEN = {"zil": (0.9, 0.9, 0.15, 0.9, 0.9, 0.15, 0, 0, 0, 0, 0, 0),
         "kritik": (0.8, 0.85, 0.6, 0.3) + (0,) * 26,
         "uyari": (0.5, 0.8, 0.8, 0.6, 0.3, 0.1),
         "bilgi": (0.4, 0.6, 0.5, 0.2),
         "cozuldu": (0.3, 0.45, 0.35, 0.2, 0.1),
         "nobet": (1.0, 1.0, 0.9, 0.7, 0.5, 0.3, 0.15, 0, 0, 0, 1.0, 0.9, 0.6, 0.3, 0.1)}
TEKRARLI = ("zil", "kritik")


@dataclass
class Uyari:
    tur: str                    # zil | duyuru
    siddet: str                 # bilgi | uyari | kritik | zil | cozuldu (çözülme görünümü)
    baslik: str                 # zil: "Süre doldu: çay"; duyuru: kaynak ("zabbix") ya da ""
    metin: str                  # zil: ikinci satır; duyuru: metin
    sure_sn: float = None       # bilgi/uyari: görünme süresi; zil: kalan çalma; kritik: None (dokununca)
    kaynak: str = ""
    ates_id: str = ""
    zaman_id: int = 0
    kimlik: int = 0
    gelis: float = 0.0          # sıraya giriş (monotonic)
    bas: float = None           # gösterime başlama (monotonic; None: sırada)
    parcalar: tuple = field(default_factory=tuple)
    anahtar: str = ""           # duyurunun olay anahtarı (ör. "zabbix:123"; çözülme eşleştirmesi için, isteğe bağlı)

    @property
    def oncelik(self):
        return ONCELIK[self.siddet]

    def sozluk(self, simdi=None):
        d = {"kimlik": self.kimlik, "tur": self.tur, "siddet": self.siddet, "kaynak": self.kaynak,
             "metin_uzunluk": len(self.metin), "parca": len(self.parcalar), "gosteriliyor": self.bas is not None}
        if self.anahtar:
            d["anahtar"] = self.anahtar
        if self.zaman_id:
            d["zaman_id"] = self.zaman_id
        if simdi is not None and self.bas is not None:
            d["gecen_sn"] = round(simdi - self.bas, 1)
        return d


class UyariYoneticisi:
    def __init__(self, saat=time.monotonic, kayit=None):
        self.saat = saat
        self.kayit = kayit or (lambda m: print(m, flush=True))
        self.etkin = None
        self.sira = []
        self._sayac = itertools.count(1)

    # ------------------------------------------------------------ ekleme
    def ekle(self, u, bos=True):
        """Perde ekler. Döner: "gosteriliyor" | "sirada"."""
        simdi = self.saat()
        u.kimlik = next(self._sayac)
        u.gelis = simdi
        if u.tur == "duyuru":
            u.parcalar = tuple(parcala(u.metin)) or ("",)
            if u.sure_sn is None and u.siddet in SURE_VARSAYILAN:
                u.sure_sn = SURE_VARSAYILAN[u.siddet]
        elif u.tur == "nobet":
            u.parcalar = (u.metin,)
            u.sure_sn = u.sure_sn or NOBET_SN
            self.sira = [x for x in self.sira if x.tur != "nobet"]       # yalnız en son hareket
        else:
            u.parcalar = (u.metin,)
            if u.sure_sn is None:
                u.sure_sn = ZIL_SN
        if self.etkin is None and self._izinli(u, bos, simdi):
            self._goster(u, simdi)
            return "gosteriliyor"
        if u.tur == "nobet" and self.etkin is not None and self.etkin.tur == "nobet":
            self._goster(u, simdi)                       # yeni hareket görünen tepkinin yerine geçer (süre baştan)
            return "gosteriliyor"
        if self.etkin is not None and u.oncelik > self.etkin.oncelik and self._izinli(u, bos, simdi):
            self._geri_it(self.etkin)
            self._goster(u, simdi)
            return "gosteriliyor"
        self.sira.append(u)
        if len(self.sira) > SIRA_EN_COK:                # en eski düşük öncelikli düşer
            dusen = min(self.sira, key=lambda x: (x.oncelik, -x.gelis))
            self.sira.remove(dusen)
            self.kayit(f"uyarı: sıra dolu, #{dusen.kimlik} ({dusen.siddet}) düştü")
        return "sirada"

    @staticmethod
    def _izinli(u, bos, simdi):
        if u.tur in ("zil", "nobet") or bos:        # nöbet tepkisi kısa: konuşma sürerken de görünür
            return True
        return u.siddet == "kritik" and simdi - u.gelis >= KRITIK_BEKLEME_SN

    def _goster(self, u, simdi):
        u.bas = simdi
        self.etkin = u

    def _geri_it(self, u):
        """Gösterilen perde sıraya döner (süresi baştan sayılır). "Çözüldü" görünümü sıraya dönmez, biter."""
        self.etkin = None
        if u.siddet == "cozuldu":
            return
        u.bas = None
        self.sira.insert(0, u)

    # ------------------------------------------------------------ adım
    def adim(self, bos=True):
        """Zaman aşımları ve sıradakinin gösterimi. Döner: biten perdeler [(Uyari, neden)].
        neden: zaman_asimi (zil 2 dk, kritik 10 dk) | sure (bilgi/uyari süresi doldu)."""
        simdi = self.saat()
        biten = []
        u = self.etkin
        if u is not None:
            gecen = simdi - u.bas
            if u.tur == "zil" and gecen >= u.sure_sn:
                biten.append((u, "zaman_asimi"))
                self.etkin = None
            elif u.siddet == "kritik" and gecen >= KRITIK_EN_COK_SN:
                biten.append((u, "zaman_asimi"))
                self.etkin = None
            elif u.tur == "duyuru" and u.siddet != "kritik" and u.sure_sn and gecen >= u.sure_sn:
                biten.append((u, "sure"))
                self.etkin = None
            elif u.tur == "nobet" and gecen >= u.sure_sn:
                biten.append((u, "sure"))
                self.etkin = None
            elif u.siddet == "cozuldu" and not bos:
                biten.append((u, "sure"))                # konuşma başladı: kısa çözüldü görünümü sıraya dönmez
                self.etkin = None
            elif u.tur == "duyuru" and u.siddet != "kritik" and not bos:
                self._geri_it(u)                         # konuşma başladı: duyuru sıraya döner
        for z in [x for x in self.sira if x.tur == "nobet" and simdi - x.gelis >= 2 * NOBET_SN]:
            self.sira.remove(z)                          # bayat nöbet tepkisi gösterilmez
            biten.append((z, "sure"))
        for z in [x for x in self.sira if x.tur == "zil" and simdi - x.gelis >= ZIL_SN + 1]:
            self.sira.remove(z)                          # sırada beklerken (başka zil çalarken) süresi doldu
            biten.append((z, "zaman_asimi"))
        if self.etkin is None and self.sira:
            adaylar = [x for x in self.sira if self._izinli(x, bos, simdi)]
            if adaylar:
                sec = max(adaylar, key=lambda x: (x.oncelik, -x.gelis))
                self.sira.remove(sec)
                if sec.tur == "zil":
                    sec.sure_sn = max(5.0, ZIL_SN - (simdi - sec.gelis))
                self._goster(sec, simdi)
        return biten

    def dokun(self):
        """Görünen perdeyi kapatır. Döner: (Uyari, "dokunus") ya da None."""
        u, self.etkin = self.etkin, None
        return (u, "dokunus") if u is not None else None

    def coz(self, eslesir, metin="", kaynak="", bos=True):
        """Çözülme bildirimi: eslesir(u) doğru olan duyuru perdeleri (görünen ve sıradaki; zil ve çözüldü görünümü
        hariç) kapanır. Görünen kapandıysa ve yüz boşsa yerine COZULDU_SN'lik "çözüldü" görünümü (metin: altyazı)
        gösterilir. Eşleşmeyen perdeye dokunulmaz. Döner: (biten [(Uyari, "cozuldu")], görünüm Uyari | None)."""
        def uygun(x):
            return x.tur == "duyuru" and x.siddet != "cozuldu" and eslesir(x)
        simdi = self.saat()
        biten = [(x, "cozuldu") for x in self.sira if uygun(x)]
        if biten:
            self.sira = [x for x in self.sira if not uygun(x)]
        gorunum = None
        if self.etkin is not None and uygun(self.etkin):
            biten.insert(0, (self.etkin, "cozuldu"))
            self.etkin = None
            if bos:
                gorunum = Uyari("duyuru", "cozuldu", kaynak, metin, sure_sn=COZULDU_SN, kaynak=kaynak)
                gorunum.kimlik = next(self._sayac)
                gorunum.gelis = simdi
                gorunum.parcalar = tuple(parcala(metin)) or ("",)
                self._goster(gorunum, simdi)
        return biten, gorunum

    def sustur(self):
        """Bütün ziller (görünen ve sıradaki) susar. Döner: [(Uyari, "sustur")]."""
        biten = [(z, "sustur") for z in self.sira if z.tur == "zil"]
        self.sira = [x for x in self.sira if x.tur != "zil"]
        if self.etkin is not None and self.etkin.tur == "zil":
            biten.insert(0, (self.etkin, "sustur"))
            self.etkin = None
        return biten

    def zaman_iptal(self, zaman_idler):
        """İptal edilen zamanlayıcıların zilleri kalkar. Döner: [(Uyari, "iptal")]."""
        ids = set(zaman_idler)
        biten = [(z, "iptal") for z in self.sira if z.tur == "zil" and z.zaman_id in ids]
        self.sira = [x for x in self.sira if not (x.tur == "zil" and x.zaman_id in ids)]
        if self.etkin is not None and self.etkin.tur == "zil" and self.etkin.zaman_id in ids:
            biten.insert(0, (self.etkin, "iptal"))
            self.etkin = None
        return biten

    def caliyor(self):
        return self.etkin is not None and self.etkin.tur == "zil"

    # ------------------------------------------------------------ görünüm
    def gorunum(self, simdi=None):
        """Yüz sayfası için görünen perde ya da None."""
        u = self.etkin
        if u is None:
            return None
        simdi = self.saat() if simdi is None else simdi
        gecen = max(0.0, simdi - u.bas)
        durum, duygular = GOZ[u.siddet]
        renk = RENK[u.siddet]
        if u.siddet == "cozuldu":           # sakinleşen yüz: önce rahatlamış (mutlu), sonra sakin (nötr)
            sakin = gecen >= COZULDU_SAKIN_SN
            duygu = duygular[1] if sakin else duygular[0]
            renk = COZULDU_SAKIN_RENK if sakin else renk
        elif u.siddet in TEKRARLI:
            duygu = duygular[int(gecen // IFADE_DEGISIM_SN) % len(duygular)]
        else:
            duygu = duygular[0]
        desen = DESEN[u.siddet]
        if u.siddet in TEKRARLI:
            n = min(yz.ZARF_EN_COK, max(len(desen), math.ceil((u.sure_sn or KRITIK_EN_COK_SN) / yz.ZARF_ADIM)))
            zarf = tuple(desen[i % len(desen)] for i in range(n))
        else:
            zarf = desen
        i = int(gecen // PARCA_SN) % len(u.parcalar)
        if u.tur == "nobet":     # 0.6.1: "Hareket: 22:41" + ikinci satır (kaynak)
            satirlar = ((yz.sigdir(u.baslik, 41, 1, bastan=False) or [""])[0],
                        (yz.sigdir(u.metin, 44, 1, bastan=False) or [""])[0])
            altyazi = ("uyari", tuple(s for s in satirlar if s), gz.KOTU, gz.YAZI)
            etiket = ETIKET["nobet"]
        elif u.tur == "zil":     # ilk satırın solunda uyarı üçgeni: 3 sütun daha az
            satirlar = ((yz.sigdir(u.baslik, 41, 1, bastan=False) or [""])[0],
                        (yz.sigdir(u.metin, 44, 1, bastan=False) or [""])[0])
            altyazi = ("uyari", tuple(s for s in satirlar if s), gz.UYARI, gz.YAZI)
            etiket = ETIKET["zil"]
        else:
            satirlar = tuple(yz.sigdir(u.parcalar[i], 44, 2, bastan=False))
            altyazi = ("metin", satirlar, YAZI_RENK[u.siddet])
            etiket = ETIKET[u.siddet] + (f" · {u.kaynak.upper()}" if u.kaynak else "")
        sag = f"{i + 1}/{len(u.parcalar)}" if len(u.parcalar) > 1 else ""
        return {"kimlik": u.kimlik, "tur": u.tur, "siddet": u.siddet, "durum": durum, "duygu": duygu,
                "renk": renk, "zarf": zarf, "bas": u.bas, "altyazi": altyazi, "etiket": etiket, "sag": sag,
                "degisim": u.bas}

    def ozet(self):
        simdi = self.saat()
        return {"etkin": self.etkin.sozluk(simdi) if self.etkin else None,
                "sira": [u.sozluk() for u in self.sira]}
