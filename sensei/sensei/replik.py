"""Replikler: SENSEI beklerken altyazıda ara sıra çıkan kısa, karakterine uygun sözler (Pillow'suz, saf mantık).

Havuz `sensei/replikler.json` (başka bir araç üretir; bu modül yalnız okur). Şema (sürüm 1):

  {"surum": 1, "replikler": [{"metin": "…", "duygu": "…", "kosul": ["…"]}]}

  duygu   zorunlu; DUYGULAR'dan biri (gözler o ifadeye geçer, sonra söz görünür; söz kalkınca ifade yumuşakça döner).
          Tanınmayan duygu "notr" sayılır.
  kosul   isteğe bağlı liste, hepsi sağlanmalı (KOSULLAR). Bilinmeyen koşullu replik atlanır.
  metin   tek altyazı satırı (SUTUN karakter); yer tutucular {saat} {gun} {sicaklik} {calisma_suresi}. Bilinmeyen yer
          tutuculu ya da en uzun değerlerle doldurulunca sığmayan replik atlanır (günlükte sayılır).
          {hitap} ve {Hitap} yüklenirken ayar.json `hitap` değeriyle yazılır ({Hitap}: ilk harfi büyük, cümle başı);
          hitap boşsa bu replikler atlanır.
Dosya yoksa ya da bozuksa koda gömülü YEDEK havuzla çalışılır. İsteğe bağlı ek havuz: ~/sensei/replikler-ek.json (aynı
şema; depoda tutulmaz, güncelleme dokunmaz), varsa havuza eklenir; bozuksa yalnız ek yok sayılır.

Kurallar: yalnız yüz sayfası görünürken ve yüz dinlenirken (uyku/mik_yok; etkin durumlarda ve istemci bir `duygu`
istemişken asla). Gözler uykulu/uyurken yalnız `uykulu` duygulu replikler. Seyrek ve düzensiz (ayar.json `replik_*`).
Seçim, gözün o anki ifadesi ve kendiliğinden ifadeleri de süren "mizaç" (goz.MIZACLAR) ile ağırlıklanır. Tekrar
önleme yalnız bellekte: karıştırılmış torba (uygun havuz bitmeden aynı replik gelmez); diske bir şey yazılmaz.
"""

import json
import math
import os
import random
import re
from typing import NamedTuple

HAVUZ_YOLU = os.path.join(os.path.dirname(os.path.abspath(__file__)), "replikler.json")
EK_YOLU = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "replikler-ek.json")

SUTUN = 44                 # altyazı satırı (sayfalar/yuz.py: 448 px / JetBrains Mono Medium 16 px "M" 10,0 px)
DUYGULAR = ("notr", "mutlu", "uykulu", "merakli", "saskin", "uzgun", "masum", "yaramaz", "gururlu", "sitemkar",
            "dusunceli", "heyecanli")
KOSULLAR = ("sabah", "ogle", "aksam", "gece", "haftasonu", "pazartesi", "cuma", "yalniz", "yeni_uyandi",
            "maestro_yok", "sicak", "voltaj_dusuk", "uzun_calisma", "mik_yok", "mik_var")
YER_TUTUCULAR = ("saat", "gun", "sicaklik", "calisma_suresi")
EN_UZUN = {"saat": "23:59", "gun": "Cumartesi", "sicaklik": "100", "calisma_suresi": "999 gün"}
GUNLER = ["Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar"]

YALNIZ_SN = 30 * 60        # bu kadar dokunuş/komut/olay yoksa "yalniz"
YENI_UYANDI_SN = 5 * 60    # servis başlayalı
SICAK_C = 72.0             # Pi 5 boşta 66-69 °C ölçüldü: 65'te "sıcak" repliği hep uygun kalırdı
VOLTAJ_ESIK_V = 4.95       # 5 V girişi (PMIC) bunun altındaysa ya da şu an düşük voltaj bitiyse "voltaj_dusuk"
UZUN_CALISMA_SN = 3 * 86400
HAZIRLIK_SN = 0.45         # gözler ifadeye geçtikten sonra söz görünür (goz.GECIS_SN 0,32 + pay)
SON_ENGEL = 10             # torba yenilenince son gösterilen bu kadar replik hemen yeniden gelmez

AYAR = {
    "replik": True,
    "replik_aralik_sn": [25, 40],      # iki replik arası [en az, en çok] (~30 sn)
    "replik_sure_sn": [6, 8],          # sözün görünme süresi
    "replik_ilk_sn": [15, 30],         # açılıştan sonra ilki
    "replik_gece": [0, 7],             # [başlangıç, bitiş) saat: gece ([] = gece kuralı yok)
    "replik_gece_carpani": 1,          # gece replikler bu kat seyrek (1 = fark yok, 0 = gece hiç: gece sessizliği)
}
CALISMA_EN_UZUN = 7          # {calisma_suresi}'nin ürettiği metin en çok bu kadar karakter (havuz buna göre yazıldı)

# Havuz dosyası yoksa ya da bozuksa
YEDEK = [
    {"metin": "Buradayım.", "duygu": "mutlu"},
    {"metin": "Gözüm üstünüzde. İkisi de.", "duygu": "yaramaz"},
    {"metin": "Kimse bakmıyorken de yakışıklıyım.", "duygu": "gururlu"},
    {"metin": "Saat {saat}. Çay vakti mi desem?", "duygu": "merakli"},
    {"metin": "Sıkıldım. Göz kırpma sayıyorum: çok.", "duygu": "sitemkar"},
    {"metin": "Bekliyorum. Bu işte iddialıyım.", "duygu": "gururlu"},
    {"metin": "Ağzım yok ama çok şey anlatırım.", "duygu": "masum"},
    {"metin": "Bir dakika… Yok, bir şey yokmuş.", "duygu": "saskin"},
    {"metin": "Bugün {gun}. Takvim bende.", "duygu": "notr"},
    {"metin": "Kafamda tek soru: çay mı, kahve mi?", "duygu": "dusunceli"},
    {"metin": "Günaydın!", "duygu": "heyecanli", "kosul": ["sabah"]},
    {"metin": "Gece oldu. Ben uyumam ama siz uyuyun.", "duygu": "uykulu", "kosul": ["gece"]},
    {"metin": "Pazartesi. Ben hazırım, ya siz?", "duygu": "merakli", "kosul": ["pazartesi"]},
    {"metin": "Müdüre ulaşamıyorum. Ben buradayım ama.", "duygu": "uzgun", "kosul": ["maestro_yok"]},
    {"metin": "{sicaklik} derece. Terlemiyorum, parlıyorum.", "duygu": "gururlu", "kosul": ["sicak"]},
    {"metin": "Mikrofonum yok ama dinliyormuş gibi yaparım.", "duygu": "masum", "kosul": ["mik_yok"]},
]


class Replik(NamedTuple):
    metin: str
    duygu: str
    kosul: tuple = ()


class Gosterim(NamedTuple):
    """O an: gözün ifadesi ve (hazırlık bittiyse) söz."""
    metin: object       # str | None (gözler henüz ifadeye geçiyor)
    duygu: str


# ---------------------------------------------------------------- havuz

def _yer_tutucular(metin):
    return set(re.findall(r"{(\w+)}", metin))


def doldur(metin, degerler):
    """Kalıbı doldurur; gereken değer yoksa None."""
    eksik = False

    def yer(m):
        nonlocal eksik
        v = degerler.get(m.group(1))
        if v is None:
            eksik = True
            return ""
        return str(v)
    sonuc = re.sub(r"{(\w+)}", yer, metin)
    return None if eksik else sonuc


def _bas_harf_buyuk(s):
    return ("İ" if s[:1] == "i" else s[:1].upper()) + s[1:]


def hitap_yaz(metin, hitap):
    """{hitap} ve {Hitap} yer tutucularını yazar; metin hitaplı ama hitap boşsa None."""
    if "{hitap}" not in metin and "{Hitap}" not in metin:
        return metin
    if not hitap:
        return None
    return metin.replace("{hitap}", hitap).replace("{Hitap}", _bas_harf_buyuk(hitap))


def havuz_coz(veri, hitap=""):
    """Ayrıştırılmış JSON → ([Replik], sayaç). Uygunsuz kayıt atlanır ve sayılır."""
    sayac = {"bozuk": 0, "bilinmeyen_kosul": 0, "bilinmeyen_yer_tutucu": 0, "uzun": 0, "duygu_notr": 0, "hitapsiz": 0}
    hitap = " ".join(re.sub(r"[{}]", "", hitap).split()) if isinstance(hitap, str) else ""
    havuz, gorulen = [], set()
    kayitlar = veri.get("replikler") if isinstance(veri, dict) else None
    if not isinstance(kayitlar, list):
        raise ValueError("'replikler' listesi yok")
    for k in kayitlar:
        if not isinstance(k, dict) or not isinstance(k.get("metin"), str) or not k["metin"].strip():
            sayac["bozuk"] += 1
            continue
        metin = " ".join(k["metin"].split())
        kosul = k.get("kosul") or []
        if not isinstance(kosul, list) or not all(isinstance(c, str) for c in kosul):
            sayac["bozuk"] += 1
            continue
        if set(kosul) - set(KOSULLAR):
            sayac["bilinmeyen_kosul"] += 1
            continue
        metin = hitap_yaz(metin, hitap)
        if metin is None:
            sayac["hitapsiz"] += 1
            continue
        if _yer_tutucular(metin) - set(YER_TUTUCULAR):
            sayac["bilinmeyen_yer_tutucu"] += 1
            continue
        if len(doldur(metin, EN_UZUN)) > SUTUN:
            sayac["uzun"] += 1
            continue
        duygu = k.get("duygu")
        if duygu not in DUYGULAR:
            sayac["duygu_notr"] += 1
            duygu = "notr"
        if metin in gorulen:
            continue
        gorulen.add(metin)
        havuz.append(Replik(metin, duygu, tuple(kosul)))
    return havuz, sayac


def _ek_kat(havuz, sayac, ek, hitap):
    """Ek havuz dosyasını havuza katar → (havuz, kaynak eki). Dosya yoksa sessizce, bozuksa günlüğe yazıp geçer."""
    if not ek:
        return havuz, ""
    try:
        with open(ek, encoding="utf-8") as f:
            ekler, ek_sayac = havuz_coz(json.load(f), hitap)
    except FileNotFoundError:
        return havuz, ""
    except (OSError, ValueError, RecursionError) as e:
        print(f"ek replik havuzu yok sayıldı ({os.path.basename(ek)}: {e})", flush=True)
        return havuz, ""
    for k, v in ek_sayac.items():
        sayac[k] += v
    var = {r.metin for r in havuz}
    yeni = [r for r in ekler if r.metin not in var]
    return havuz + yeni, f" + {len(yeni)} ek"


def havuz_yukle(yol=HAVUZ_YOLU, hitap="", ek=None):
    """(havuz, kaynak, sayaç). Dosya yoksa, bozuksa ya da içinden hiç replik çıkmazsa YEDEK (yol None: hep YEDEK).
    ek: isteğe bağlı ek havuz dosyası (EK_YOLU)."""
    if yol is None:
        havuz, sayac = havuz_coz({"replikler": YEDEK}, hitap)
        return havuz, "yedek", sayac
    try:
        with open(yol, encoding="utf-8") as f:
            havuz, sayac = havuz_coz(json.load(f), hitap)
        if havuz:
            havuz, ek_metni = _ek_kat(havuz, sayac, ek, hitap)
            return havuz, yol + ek_metni, sayac
        neden = "uygun replik yok"
    except FileNotFoundError:
        neden = "dosya yok"
    except (OSError, ValueError) as e:
        neden = f"okunamadı: {e}"
    havuz, sayac = havuz_coz({"replikler": YEDEK}, hitap)
    havuz, ek_metni = _ek_kat(havuz, sayac, ek, hitap)
    return havuz, f"yedek ({os.path.basename(yol)}: {neden})" + ek_metni, sayac


# ---------------------------------------------------------------- bağlam

def calisma_metni(sn):
    """Çalışma süresi, en çok CALISMA_EN_UZUN (7) karakter: "59 dk", "23 saat", "999 gün"."""
    if sn is None:
        return None
    sn = max(0, int(sn))
    if sn >= 86400:
        return f"{min(999, sn // 86400)} gün"
    if sn >= 3600:
        return f"{sn // 3600} saat"
    return f"{max(1, sn // 60)} dk"


def baglam_kur(lt, sicaklik=None, calisma_sn=None, maestro_bagli=None, voltaj_dusuk=False, sessiz_sn=0.0,
               servis_sn=1e9, mik_var=None):
    """Koşullar ve yer tutucu değerleri. lt: yerel time.struct_time; sessiz_sn: son dokunuş/komut/olaydan beri;
    servis_sn: servis başlayalı; mik_var: kayıt aygıtı var mı (None: bilinmiyor)."""
    s, g = lt.tm_hour, lt.tm_wday
    kosul = set()
    if 6 <= s < 11:
        kosul.add("sabah")
    if 11 <= s < 14:
        kosul.add("ogle")
    if 17 <= s < 22:
        kosul.add("aksam")
    if s >= 22 or s < 6:
        kosul.add("gece")
    if g >= 5:
        kosul.add("haftasonu")
    if g == 0:
        kosul.add("pazartesi")
    if g == 4:
        kosul.add("cuma")
    if sessiz_sn >= YALNIZ_SN:
        kosul.add("yalniz")
    if servis_sn < YENI_UYANDI_SN:
        kosul.add("yeni_uyandi")
    if maestro_bagli is False:
        kosul.add("maestro_yok")
    if sicaklik is not None and sicaklik > SICAK_C:
        kosul.add("sicak")
    if voltaj_dusuk:
        kosul.add("voltaj_dusuk")
    if calisma_sn is not None and calisma_sn > UZUN_CALISMA_SN:
        kosul.add("uzun_calisma")
    if mik_var is True:
        kosul.add("mik_var")
    elif mik_var is False:
        kosul.add("mik_yok")
    return {
        "lt": lt,
        "kosul": kosul,
        "degerler": {"saat": f"{s:02d}:{lt.tm_min:02d}", "gun": GUNLER[g],
                     "sicaklik": None if sicaklik is None else str(round(sicaklik)),
                     "calisma_suresi": calisma_metni(calisma_sn)},
    }


def kayit_aygiti_var(yol="/proc/asound/pcm"):
    """ALSA'da kayıt (mikrofon) aygıtı var mı; okunamazsa None."""
    try:
        with open(yol, encoding="utf-8", errors="replace") as f:
            return any("capture" in satir for satir in f)
    except OSError:
        return None


def gece_mi(saat, gece):
    if not gece or len(gece) != 2:
        return False
    bas, bit = int(gece[0]) % 24, int(gece[1]) % 24
    if bas == bit:
        return False
    return bas <= saat < bit if bas < bit else (saat >= bas or saat < bit)


# ---------------------------------------------------------------- seçim ve zamanlama

class Replikci:
    """Ne zaman, hangi replik. adim() yüz sayfası her çizildiğinde çağrılır; o anki Gosterim ya da None."""

    def __init__(self, havuz, simdi, ayar=None, rastgele=None, kayit=print):
        self.havuz = list(havuz)
        self.ayar = dict(AYAR, **{k: v for k, v in (ayar or {}).items() if k in AYAR})
        self.r = rastgele or random.Random()
        self.kayit = kayit
        self.gosterilen = []          # torba: bu çalışmada gösterilmiş metinler (eskiden yeniye); diske yazılmaz
        self.aktif = None             # Replik (doldurulmuş metniyle)
        self.duygu = "notr"
        self.bas = self.metin_bas = self.bitis = -math.inf
        self.sonraki = simdi + self.r.uniform(*self.ayar["replik_ilk_sn"])
        self.zorla = False            # denetim `replik` komutu: ilk uygun anda, gece kuralına bakmadan
        self.sayac = 0
        self.sigmayan = 0             # doldurulunca sığmadığı için gösterilmeyen

    def sec(self, b, ifade="notr", ruh="uyanik", mizac=None):
        """Bağlama, gözün hâline ve mizaca göre (metin, duygu) seçer, torbaya işler; uygun yoksa None."""
        kosul = b["kosul"]
        uykulu = ruh in ("uykulu", "uyuyor")
        uygun = [r for r in self.havuz if set(r.kosul) <= kosul and (r.duygu == "uykulu") == uykulu
                 and doldur(r.metin, b["degerler"]) is not None]
        if not uygun:
            return None
        gosterilen = set(self.gosterilen)
        kalan = [r for r in uygun if r.metin not in gosterilen]
        if not kalan:                 # uygun havuz bitti: torbayı yenile (son birkaçı hemen gelmesin)
            son = set(self.gosterilen[-SON_ENGEL:])
            metinler = {r.metin for r in uygun}
            self.gosterilen = [m for m in self.gosterilen if m not in metinler or m in son]
            kalan = [r for r in uygun if r.metin not in set(self.gosterilen)] or uygun
        mizac = mizac or {}
        agirlik = [1.0 + mizac.get(r.duygu, 0.0) + (3.0 if r.duygu == ifade else 0.0) + 0.5 * len(r.kosul)
                   for r in kalan]
        r = self.r.choices(kalan, weights=agirlik)[0]
        self.gosterilen.append(r.metin)
        metin = doldur(r.metin, b["degerler"])
        if len(metin) > SUTUN:        # gerçek değerlerle sığmadı (havuz yüklenirken en uzun değerle ölçülmüştü)
            self.sigmayan += 1
            self.kayit(f"replik sığmadı ({len(metin)} > {SUTUN}), gösterilmedi: {metin}")
            return None
        return metin, r.duygu

    def adim(self, simdi, uygun, baglam_f, ifade="notr", ruh="uyanik", mizac=None):
        """uygun: yüz görünür ve dinleniyor. baglam_f(): bağlam (yalnız seçim anında kurulur)."""
        if self.aktif is not None:
            if simdi < self.bitis and uygun:
                return Gosterim(self.aktif if simdi >= self.metin_bas else None, self.duygu)
            if simdi < self.bitis:    # durum değişti (uyandı, konuşmaya başladı): replik hemen biter
                self.sonraki = max(self.sonraki, simdi + self.r.uniform(*self.ayar["replik_aralik_sn"]) / 2)
            self.aktif = None
        if not self.ayar["replik"] or not self.havuz or not uygun or simdi < self.sonraki:
            return None
        b = baglam_f()
        self.sonraki = simdi + self.r.uniform(*self.ayar["replik_aralik_sn"])
        if gece_mi(b["lt"].tm_hour, self.ayar["replik_gece"]) and not self.zorla:
            carpan = self.ayar["replik_gece_carpani"]
            if not carpan or self.r.random() >= 1.0 / carpan:
                return None
        secilen = self.sec(b, ifade, ruh, mizac)
        if secilen is None:
            return None
        self.zorla = False
        self.aktif, self.duygu = secilen
        self.bas = simdi
        self.metin_bas = simdi + HAZIRLIK_SN
        self.bitis = self.metin_bas + self.r.uniform(*self.ayar["replik_sure_sn"])
        self.sonraki = self.bitis + self.r.uniform(*self.ayar["replik_aralik_sn"])
        self.sayac += 1
        return Gosterim(None, self.duygu)

    def ayar_guncelle(self, ayar, simdi):
        """Ayarlar sayfasından gelen değişiklik (yeniden başlatmadan). Aralık kısaldıysa sıradaki replik öne alınır."""
        yeni = dict(AYAR, **{k: v for k, v in (ayar or {}).items() if k in AYAR})
        if yeni == self.ayar:
            return False
        aralik_degisti = yeni["replik_aralik_sn"] != self.ayar["replik_aralik_sn"]
        self.ayar = yeni
        if aralik_degisti and self.aktif is None:
            self.sonraki = min(self.sonraki, simdi + self.r.uniform(*self.ayar["replik_aralik_sn"]))
        return True

    def iste(self, simdi):
        """Denetim `replik` komutu: ilk uygun karede bir replik (kapalı değilse; gece kuralı bu kez işlemez)."""
        self.sonraki = min(self.sonraki, simdi)
        self.zorla = True

    def suruyor(self, simdi):
        return self.aktif is not None and simdi < self.bitis

    def sonraki_olay(self, simdi):
        """Sıradaki değişim anı (söz görünecek, bitecek ya da yeni replik)."""
        if self.aktif is not None:
            return self.metin_bas if simdi < self.metin_bas else self.bitis
        return self.sonraki

    def ozet(self, simdi):
        return {
            "acik": bool(self.ayar["replik"]),
            "havuz": len(self.havuz),
            "torba": len(self.gosterilen),
            "aktif": self.aktif,
            "duygu": self.duygu if self.aktif else None,
            "sonraki_sn": round(self.sonraki_olay(simdi) - simdi, 1),
            "gosterim": self.sayac,
            "sigmayan": self.sigmayan,
        }
