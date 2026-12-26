#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Maestro'nun ayar katmanı: bütün MAESTRO_* / SLACK_* ayarları tek yerden, bellekten okunur (yalnız standart kitaplık).

Öncelik: konsol (Ortak'taki değerin yerel kopyası, KOPYA) > /etc/maestro/ops.env (OPS) > ortam > şemadaki tarafsız varsayılan.
- `cihaz` sınıfı (kimlik, onay kapısı, güven sınırı) yalnız OPS'tan okunur; ortam ancak OPS dosyası hiç yoksa geçerlidir.
- `gizli` sınıfı hiçbir listede değeriyle görünmez ve kopyadan okunmaz. harita() bu değerleri de taşır: API yanıtına, günlüğe
  ya da hata iletisine topluca YAZILMAZ.
- Kopyadaki geçersiz, bilinmeyen ya da `cihaz` / `gizli` değer yok sayılır, alt katman geçerli olur. OPS ve ortamdaki değer türe
  uymasa da olduğu gibi kalır (okuyan bugünkü gibi yorumlar). İkisinde de hata listesine yalnız anahtarın ADI yazılır.
- OPS'ta MAESTRO_AYAR_DB=0: konsol katmanı kapanır.
Dosyaların yeri ortamdan DEĞİŞTİRİLEMEZ (sınamalar modül değişkenlerini değiştirir). Sır değeri burada durmaz, yalnız başvurusu.

  harita() → dict (yalnız atanmış anahtarlar; DEĞİŞTİRİLMEZ)      al(ad, varsayilan=None)      kaynak(ad)      yenile() → değişenler
  dogrula(ad, deger) → (değer, None) | (None, neden)              kopya_yaz(surum, ayarlar)    eksikler()      sir_komutu(kume, komut)

Kabuktan (python3 -I /usr/local/lib/maestro/ayar.py …):
  al <AD> | al --json <AD…>                          değer (atanmamışsa varsayılan)
  calistir <küme>[,<küme>…] [--sir AD]… -- <komut…>  sırları ve ayarları ortamına koyup komutu çalıştırır (exec)
  kume <ad>                                          küme açık ve tamsa 0 (systemd ExecCondition)
  dogrula                                            açık kümelerin eksiklerini ve geçersiz ayarları yazar
Çıkış: 0 tamam · 1 ağ · 2 kullanım · 3 yetki · 4 yok · 5 eksik ayar · 6 çakışma · 78 küme kapalı ya da eksik
"""
import json
import os
import re
import sys
import time

OPS = "/etc/maestro/ops.env"
KOPYA = os.path.join(os.path.expanduser("~"), ".config", "maestro", "ayar.json")
SEMA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ayar-sema.json")
SECRET = "/usr/local/bin/maestro-secret"        # mutlak yol: PATH'teki ~/.local/bin'e konan aynı adlı dosya çalışmaz
ENV = "/usr/bin/env"
BICIM = 1
DEGER_SINIR = 8192                              # bayt
KOPYA_SINIR = 2 << 20
AD_RE = re.compile(r"[A-Z][A-Z0-9_]{1,63}")
KOPYA_AD_RE = re.compile(r"(?:MAESTRO|SLACK)_[A-Z0-9_]{1,60}")
_ADRES_RE = re.compile(r"https?://(?:[A-Za-z0-9](?:[A-Za-z0-9.-]{0,251}[A-Za-z0-9])?|\[[0-9A-Fa-f:]{2,45}\])(?::\d{1,5})?(?:/[A-Za-z0-9._~%/-]*)?")
_DILIM_RE = re.compile(r"[A-Za-z][A-Za-z0-9_+-]{0,40}(?:/[A-Za-z0-9_+-]{1,40}){0,2}")
_DILIM_DIZINI = "/usr/share/zoneinfo"
_EVET = frozenset(("1", "evet", "acik", "açık", "ac", "aç", "true", "yes", "on"))
_HAYIR = frozenset(("0", "hayir", "hayır", "kapali", "kapalı", "false", "no", "off"))
KAPALI_KOD = 78                                 # EX_CONFIG: birimde RestartPreventExitStatus=78

_D = None       # (harita, kaynak, hata adları, imza, sürüm, çekilme anı): tek atamayla değişir, okuyan yarım durum görmez
_S = None       # (yol, imza, şema)


class KumeKapali(Exception):
    """Küme kapalı ya da zorunlu ayarı eksik; metni kullanıcıya gösterilir."""


# ------------------------------------------------------------------------------------------------ katmanlar
def _imza(yol):
    """(mtime_ns, boy, inode); dosya hiç yoksa None. Var ama bakılamıyorsa boş demet (var sayılır)."""
    try:
        s = os.stat(yol)
        return s.st_mtime_ns, s.st_size, s.st_ino
    except (FileNotFoundError, NotADirectoryError):
        return None
    except OSError:
        return ()


def ops_oku(yol=None):
    """AD=değer satırları: boş ve # satırı atlanır, baştaki `export ` atılır, eşleşen dış tırnak soyulur. Okunamazsa boş."""
    d = {}
    try:
        with open(yol or OPS, encoding="utf-8-sig", errors="replace") as f:
            for s in f:
                s = s.strip()
                if not s or s[0] == "#" or "=" not in s:
                    continue
                k, v = s.split("=", 1)
                k, v = k.strip(), v.strip()
                if k.startswith("export "):
                    k = k[7:].strip()
                if len(v) >= 2 and v[0] == v[-1] and v[0] in "'\"":
                    v = v[1:-1]
                if AD_RE.fullmatch(k):
                    d[k] = v
    except OSError:
        pass
    return d


def sema():
    """Şema; okunamazsa boş ({"ayarlar": {}, "kumeler": {}}): o zaman konsol ve ortam katmanları kapanır, yalnız OPS okunur."""
    global _S
    imza = _imza(SEMA)
    if _S is None or _S[:2] != (SEMA, imza):
        try:
            with open(SEMA, encoding="utf-8") as f:
                j = json.load(f)
            j = j if j.get("bicim") == BICIM else {}
        except (OSError, ValueError, AttributeError):
            j = {}
        _S = (SEMA, imza, {"ayarlar": j.get("ayarlar") or {}, "kumeler": j.get("kumeler") or {}, "gruplar": j.get("gruplar") or {}})
    return _S[2]


def _kopya_oku():
    """(sürüm, çekilme anı, {ad: değer}) ya da dosya yoksa (0, "", {}), bozuksa None."""
    try:
        with open(KOPYA, encoding="utf-8") as f:
            j = json.loads(f.read(KOPYA_SINIR))
        if j["bicim"] != BICIM or not isinstance(j["surum"], int) or not isinstance(j["ayarlar"], dict):
            return None
        return j["surum"], str(j.get("cekildi") or ""), j["ayarlar"]
    except FileNotFoundError:
        return 0, "", {}
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        return None


def _imzalar():
    return _imza(OPS), _imza(KOPYA), _imza(SEMA), (OPS, KOPYA, SEMA)


def _kur():
    """Haritayı baştan kurar. İmza okumadan ÖNCE alınır: arada değişen dosya bir sonraki yenile()'de görülür."""
    global _D
    imza, s = _imzalar(), sema()["ayarlar"]
    h, k, hata = {}, {}, []
    if not s:
        hata.append("sema")
    ops = ops_oku()
    ops_var = imza[0] is not None
    for ad, t in s.items():
        v = os.environ.get(ad)
        if v is not None and not (ops_var and t.get("sinif") == "cihaz"):
            h[ad], k[ad] = v.strip(), "ortam"
    for ad, v in ops.items():
        h[ad], k[ad] = v, "ops"
    hata += [ad for ad in h if ad in s and h[ad] and _denetle(s[ad], h[ad])[1]]
    surum, cekildi = 0, ""
    if _evet_mi(h.get("MAESTRO_AYAR_DB", "1")):
        kopya = _kopya_oku()
        if kopya is None:
            hata.append("kopya")
        else:
            surum, cekildi, ayarlar = kopya
            for ad, v in ayarlar.items():
                t = s.get(ad)
                deger, neden = _denetle(t, v) if t and t.get("sinif") in ("korumali", "olagan") else (None, "sınıf")
                if neden is None:
                    h[ad], k[ad] = deger, "konsol"
                elif KOPYA_AD_RE.fullmatch(ad):
                    hata.append(ad)
    _D = (h, k, sorted(set(hata)), imza, surum, cekildi)
    return _D


def harita():
    """Atanmış ayarlar (varsayılan içermez). İlk çağrı kurar, sonrakiler bellekten; dönen sözlük DEĞİŞTİRİLMEZ."""
    return (_D or _kur())[0]


def al(ad, varsayilan=None):
    """Etkin değer: harita → şemadaki varsayılan → `varsayilan` (şemadaki boşsa ya da ad şemada yoksa)."""
    v = (_D or _kur())[0].get(ad)
    if v is not None:
        return v
    t = _S[2]["ayarlar"].get(ad)
    v = t.get("varsayilan") if t else None
    return v if v or varsayilan is None and v is not None else varsayilan


def kaynak(ad):
    """"konsol" | "ops" | "ortam" | "varsayilan"."""
    return (_D or _kur())[1].get(ad, "varsayilan")


def yenile(zorla=False):
    """Dosyalardan biri değiştiyse haritayı yeniden kurar → değeri değişen adlar (küme). Yoklama: üç stat."""
    eski = _D
    if eski is not None and not zorla and _imzalar() == eski[3]:
        return set()
    yeni = _kur()
    if eski is None:
        return set()
    return {ad for ad in set(eski[0]) | set(yeni[0]) if eski[0].get(ad) != yeni[0].get(ad)}


def durum():
    """{"surum", "yas_sn", "hata", "db"}: /saglik için. yas_sn: kopyanın yazılmasından bu yana (yoksa None). Değer içermez."""
    _, _, hata, imza, surum, _ = _D or _kur()
    yas = max(0, int(time.time() - imza[1][0] / 1e9)) if imza[1] else None
    return {"surum": surum, "yas_sn": yas, "hata": list(hata), "db": _evet_mi(al("MAESTRO_AYAR_DB", "1"))}


# ------------------------------------------------------------------------------------------------ türler
def _evet_mi(v):
    return str(v).strip().lower() not in _HAYIR


def _denetle(t, v):
    """Değeri şema satırına göre denetler → (olağan biçim, None) | (None, neden). Neden metni değeri içermez."""
    if not isinstance(v, str):
        return None, "metin olmalı"
    v = v.strip()
    if len(v.encode("utf-8", "replace")) > DEGER_SINIR:
        return None, "en çok %d bayt olabilir" % DEGER_SINIR
    if re.search(r"[\x00-\x1f\x7f\ufffd]", v):
        return None, "satır sonu ya da denetim karakteri içeremez"
    tur, desen = t.get("tur"), t.get("desen")
    if not v:
        return (v, None) if not t.get("varsayilan") else (None, "boş olamaz")
    if tur == "sayi":
        v = v.replace(",", ".")
        if not re.fullmatch(r"-?\d{1,12}(?:\.\d{1,6})?", v):
            return None, "sayı olmalı"
        if "." in v and not t.get("ondalik"):
            return None, "tam sayı olmalı"
        if not t.get("alt", float("-inf")) <= float(v) <= t.get("ust", float("inf")):
            return None, "%s ile %s arasında olmalı" % (t.get("alt", "…"), t.get("ust", "…"))
        return v, None
    if tur == "evet_hayir":
        k = v.lower()
        return ("1", None) if k in _EVET else ("0", None) if k in _HAYIR else (None, "1 ya da 0 olmalı")
    if tur == "secim":
        secenek = t.get("secenek") or ()
        k = v if v in secenek else v.lower()
        k = (t.get("es") or {}).get(k, k)
        return (k, None) if k in secenek else (None, "şunlardan biri olmalı: " + ", ".join(secenek))
    if tur == "liste":
        oge = [x.strip() for x in v.split(",") if x.strip()]
        if desen and not all(re.fullmatch(desen, x) for x in oge):
            return None, "virgüllü listedeki bir öğe beklenen biçimde değil"
        return ",".join(oge), None
    if tur == "adres":
        return (v.rstrip("/"), None) if _ADRES_RE.fullmatch(v) else (None, "http:// ya da https:// ile başlayan adres olmalı (kullanıcı adı ve sorgu olmadan)")
    if tur == "yol":
        return (v, None) if re.fullmatch(r"/.*[^/]", v) else (None, "mutlak yol olmalı (/ ile başlar)")
    if tur == "saat_dilimi":
        tamam = _DILIM_RE.fullmatch(v) and (not os.path.isdir(_DILIM_DIZINI) or os.path.isfile(_DILIM_DIZINI + "/" + v))
        return (v, None) if tamam else (None, "saat dilimi adı olmalı (ör. Europe/Lisbon)")
    if tur == "json":
        try:
            tamam = isinstance(json.loads(v), (dict, list))
        except (ValueError, RecursionError):
            tamam = False
        return (v, None) if tamam else (None, "JSON nesnesi ya da listesi olmalı")
    return (v, None) if not desen or re.fullmatch(desen, v) else (None, "beklenen biçimde değil")


def dogrula(ad, deger):
    """(olağan değer, None) | (None, "neden"). Yalnız tür denetimi; sınıfa (kim değiştirebilir) çağıran bakar."""
    t = sema()["ayarlar"].get(ad)
    return _denetle(t, deger) if t else (None, "bilinmeyen ayar")


# ------------------------------------------------------------------------------------------------ kopya
def kopya_yaz(surum, ayarlar):
    """Ortak'tan çekilen ayarları KOPYA'ya yazar (0600, atomik) → yazıldı ya da zaten aynı: True. Eldekinden düşük sürüm yazılmaz (False).
    Şemada olmayan ad da saklanır (süzme okurken yapılır): şema güncellenince yeniden çekmek gerekmez. Etkisi yenile() ile görülür."""
    if not isinstance(surum, int) or isinstance(surum, bool) or surum < 0:
        raise ValueError("surum")
    temiz = {ad: v for ad, v in sorted(ayarlar.items())
             if isinstance(v, str) and isinstance(ad, str) and KOPYA_AD_RE.fullmatch(ad) and len(v.encode("utf-8", "replace")) <= DEGER_SINIR}
    eski = _kopya_oku()
    if eski and _imza(KOPYA):
        if surum < eski[0]:
            return False
        if surum == eski[0] and temiz == eski[2]:
            return True
    dizin = os.path.dirname(KOPYA)
    os.makedirs(dizin, mode=0o700, exist_ok=True)
    gecici = "%s.%d.yeni" % (KOPYA, os.getpid())
    try:
        os.unlink(gecici)
    except FileNotFoundError:
        pass
    fd = os.open(gecici, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            json.dump({"bicim": BICIM, "surum": surum, "cekildi": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "ayarlar": temiz}, f, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(gecici, KOPYA)
    except BaseException:
        try:
            os.unlink(gecici)
        except OSError:
            pass
        raise
    return True


# ------------------------------------------------------------------------------------------------ kümeler ve süreç başlatma
def acik_kumeler():
    """Açık kümelerin adları: her zaman açık olanlar ve MAESTRO_KUMELER'de yazılı (bilinen) kümeler."""
    k = sema()["kumeler"]
    istenen = [x.strip().lower() for x in al("MAESTRO_KUMELER", "").split(",")]
    return [ad for ad, t in k.items() if t.get("hep_acik") or ad in istenen]


def eksikler():
    """Açık kümelerde boş kalan zorunlu ayarlar: [(küme, ad)]. MAESTRO_KUMELER'de bilinmeyen küme: (küme, "MAESTRO_KUMELER")."""
    k = sema()["kumeler"]
    bilinmeyen = [(x.strip(), "MAESTRO_KUMELER") for x in al("MAESTRO_KUMELER", "").split(",") if x.strip() and x.strip().lower() not in k]
    return [(ad, a) for ad in acik_kumeler() for a in k[ad].get("zorunlu") or () if not al(a)] + bilinmeyen


def kume_neden(ad):
    """Küme kullanılabiliyorsa None, değilse tek satır neden."""
    t = sema()["kumeler"].get(ad)
    if not t:
        return "bilinmeyen küme: %s" % ad
    if ad not in acik_kumeler():
        return "%s kapalı: %s içinde MAESTRO_KUMELER'e '%s' eklenince açılır" % (t.get("ad") or ad, OPS, ad)
    eksik = [a for a in t.get("zorunlu") or () if not al(a)]
    return "%s için eksik ayar: %s" % (t.get("ad") or ad, ", ".join(eksik)) if eksik else None


def basvuru(ad):
    """Sırrın başvurusu: MAESTRO_SIR_<AD> ya da `yerel:<AD>`. Biçimi bozuksa KumeKapali."""
    v = al("MAESTRO_SIR_" + ad, "") or "yerel:" + ad
    if dogrula("MAESTRO_SIR_" + ad, v)[1]:
        raise KumeKapali("MAESTRO_SIR_%s geçerli bir başvuru değil (kasa yolu ya da yerel:%s)" % (ad, ad))
    return v


def sir_komutu(kume, komut, sirlar=None):
    """Kümenin sırları ve ayarlarıyla çalışacak komutun argv listesi (kabuk yok):
      maestro-secret run --env AD=<başvuru> … -- /usr/bin/env ANAHTAR=değer … <komut…>
    Ayarlar komutun önünde verilir, çünkü maestro-secret çağıranın ortamını taşımaz. Sır yoksa maestro-secret atlanır.
    kume: ad, "a,b" ya da dizi; ilki açık ve tam olmalı (yoksa KumeKapali), sonrakiler ve kümenin `ek` kümeleri yalnız açıksa eklenir.
    sirlar: verilirse yalnız bu sırlar geçer (en az yetki); kümelerde olmayan ad ValueError."""
    adlar = [x.strip() for x in kume.split(",")] if isinstance(kume, str) else list(kume)
    komut = [str(x) for x in komut]
    if not komut or komut[0].startswith("-") or "=" in komut[0]:
        raise ValueError("komut")
    neden = kume_neden(adlar[0])
    if neden:
        raise KumeKapali(neden)
    k = sema()["kumeler"]
    secilen = [adlar[0]]
    for ad in adlar[1:] + list(k[adlar[0]].get("ek") or ()):
        if ad not in k:
            raise ValueError("bilinmeyen küme: %s" % ad)
        if ad in secilen or ad not in acik_kumeler():
            continue
        neden = kume_neden(ad)
        if neden:
            sys.stderr.write("uyarı: %s; bu küme olmadan sürüyor\n" % neden)
        else:
            secilen.append(ad)
    sir = list(dict.fromkeys(s for ad in secilen for s in k[ad].get("sir") or ()))
    if sirlar is not None:
        if set(sirlar) - {s for ad in adlar for s in k[ad].get("sir") or ()}:
            raise ValueError("kümede olmayan sır")
        sir = [s for s in sir if s in sirlar]
    h, ortam = harita(), []
    for a in dict.fromkeys(a for ad in secilen for a in k[ad].get("ayar") or ()):
        v = al(a, "")
        if a in h or v:
            ortam.append("%s=%s" % (a, v))
    komut = ([ENV] + ortam if ortam else []) + komut
    if not sir:
        return komut
    return [SECRET, "run"] + [x for s in sir for x in ("--env", "%s=%s" % (s, basvuru(s)))] + ["--"] + komut


# ------------------------------------------------------------------------------------------------ Ortak
class OrtakHatasi(Exception):
    """kod: 1 ağ, 2 geçersiz istek, 3 yetki, 4 yok, 6 çakışma (sürüm değişti). Metin belirteç ve değer içermez."""

    def __init__(self, kod, metin, http=0):
        super().__init__(metin)
        self.kod, self.http = kod, http


class ayar_ortak:
    """Ortak'taki ayarlara tek yol (panel ve maestro-ayar). Eşzamanlı çalışır: panel bir iş parçacığında çağırır. Yönlendirme ve vekil
    izlenmez; adres https'tir (http yalnız bu cihaza). Hata: OrtakHatasi."""

    def __init__(self, belirtec, adres=None, zaman_asimi=15):
        self.adres = (al("ORTAK_URL", "") if adres is None else adres).rstrip("/")
        if not re.match(r"https://|http://(?:127\.0\.0\.1|localhost|\[::1\])(?::\d+)?(?:/|$)", self.adres) or not _ADRES_RE.fullmatch(self.adres):
            raise OrtakHatasi(2, "ORTAK_URL ayarlanmamış ya da https değil")
        self._belirtec, self.zaman_asimi = belirtec, zaman_asimi

    def _istek(self, yol, govde=None, basliklar=None, zaman_asimi=None):
        """→ (HTTP durumu, ETag, sözlük). 304'te sözlük None."""
        import urllib.error
        import urllib.request

        class Yonlendirme(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *a, **k):
                return None
        b = dict({"Authorization": "Bearer " + self._belirtec, "Accept": "application/json", "User-Agent": "maestro-ayar/1"}, **(basliklar or {}))
        veri = None
        if govde is not None:
            veri, b["Content-Type"] = json.dumps(govde, ensure_ascii=False).encode("utf-8"), "application/json"
        istek = urllib.request.Request(self.adres + "/api/v1/konsol/ayar" + yol, data=veri, headers=b, method="GET" if govde is None else "POST")
        try:
            with urllib.request.build_opener(urllib.request.ProxyHandler({}), Yonlendirme()).open(istek, timeout=zaman_asimi or self.zaman_asimi) as r:
                j = json.loads(r.read(4 << 20).decode("utf-8"))
                if not isinstance(j, dict):
                    raise ValueError
                return r.status, r.headers.get("ETag") or "", j
        except urllib.error.HTTPError as h:
            if h.code == 304:
                return 304, h.headers.get("ETag") or "", None
            try:
                metin = " ".join(str(json.loads(h.read(65536).decode("utf-8", "replace")).get("metin") or "").split())[:300]
            except (OSError, ValueError, AttributeError):
                metin = ""
            kod = {400: 2, 401: 3, 403: 3, 404: 4, 409: 6}.get(h.code, 1)
            raise OrtakHatasi(kod, metin or "Ortak HTTP %d döndü" % h.code, h.code) from None
        except (OSError, ValueError) as h:              # URLError ve zaman aşımı OSError'dur; bozuk JSON ValueError
            raise OrtakHatasi(1, "Ortak'a ulaşılamadı (%s)" % type(getattr(h, "reason", None) or h).__name__) from None

    def liste(self, kapsam="maestro"):
        return self._istek("?kapsam=" + kapsam)[2]

    def cek(self, surum=None):
        """Maestro ayarları → (sürüm, {ad: değer}); `surum` verilir ve değişmemişse None (304)."""
        kod, _, j = self._istek("?kapsam=maestro", basliklar={"If-None-Match": '"maestro-%d"' % surum} if surum else None)
        if kod == 304:
            return None
        try:
            return int(j["surum"]), {str(x["anahtar"]): x["deger"] for x in j["ayarlar"] if isinstance(x.get("deger"), str)}
        except (KeyError, TypeError, ValueError, AttributeError):
            raise OrtakHatasi(1, "Ortak yanıtı beklenen biçimde değil") from None

    def yaz(self, degerler, surum, neden, kaynak="maestro", kapsam="maestro"):
        """{ad: değer | None (varsayılana dön)}: hep ya hiç. `surum` bakılan sürümdür; değiştiyse OrtakHatasi kod 6."""
        return self._istek("/" + kapsam, {"degerler": degerler, "surum": surum, "neden": neden, "kaynak": kaynak}, zaman_asimi=75)[2]

    def sina(self, degerler, kapsam="maestro"):
        return self._istek("/%s/sina" % kapsam, {"degerler": degerler}, zaman_asimi=75)[2]

    def gecmis(self, ad=None, limit=20, kapsam="maestro"):
        return self._istek("/%s/gecmis?limit=%d%s" % (kapsam, limit, "&ad=" + ad if ad and AD_RE.fullmatch(ad) else ""))[2]


# ------------------------------------------------------------------------------------------------ komut satırı
def _yaz_hata(metin):
    sys.stderr.write(metin + "\n")


def _komut_al(argv):
    js = argv[:1] == ["--json"]
    adlar = argv[1:] if js else argv
    if not adlar or not js and len(adlar) != 1:
        _yaz_hata("kullanım: ayar.py al <AD> | al --json <AD…>")
        return 2
    s = sema()["ayarlar"]
    for ad in adlar:
        if s.get(ad, {}).get("sinif") == "gizli":
            _yaz_hata("hata: %s gizlidir, değeri yazılmaz" % ad)
            return 3
        if ad not in s:
            _yaz_hata("hata: bilinmeyen ayar: %s" % ad)
            return 4
    print(json.dumps({ad: al(ad, "") for ad in adlar}, ensure_ascii=False) if js else al(adlar[0], ""))
    return 0


def _komut_calistir(argv):
    if "--" not in argv or not argv or argv[0] == "--":
        _yaz_hata("kullanım: ayar.py calistir <küme>[,<küme>…] [--sir AD]… -- <komut…>")
        return 2
    n = argv.index("--")
    secenek, komut = argv[1:n], argv[n + 1:]
    if len(secenek) % 2 or any(x != "--sir" for x in secenek[::2]):
        _yaz_hata("hata: anlaşılmayan seçenek (yalnız --sir AD)")
        return 2
    try:
        tam = sir_komutu(argv[0], komut, secenek[1::2] or None)
    except KumeKapali as h:
        _yaz_hata(str(h))
        return KAPALI_KOD
    except ValueError as h:
        _yaz_hata("hata: %s" % h)
        return 2
    sys.stdout.flush()
    sys.stderr.flush()
    try:
        os.execvp(tam[0], tam)
    except FileNotFoundError:
        _yaz_hata("hata: komut bulunamadı: %s" % tam[0])
        return 127
    except OSError as h:
        _yaz_hata("hata: komut çalıştırılamadı: %s (%s)" % (tam[0], type(h).__name__))
        return 126


def _komut_kume(argv):
    if len(argv) != 1:
        _yaz_hata("kullanım: ayar.py kume <ad>")
        return 2
    neden = kume_neden(argv[0])
    if neden:
        _yaz_hata(neden)
    return KAPALI_KOD if neden else 0


def dogrula_raporu():
    """(çıkış kodu, satırlar): açık kümelerin eksikleri (5) ve geçersiz ayar adları (uyarı). Değer yazılmaz."""
    k, eksik = sema()["kumeler"], eksikler()
    s = ["eksik: %s (%s)" % (a, k[ad].get("ad") or ad) if ad in k else "bilinmeyen küme: %s (MAESTRO_KUMELER)" % ad for ad, a in eksik]
    s += ["uyarı: %s geçersiz ya da burada değiştirilemez" % ad for ad in durum()["hata"]]
    s.append("açık kümeler: " + ", ".join(acik_kumeler()))
    return (5 if eksik else 0), s


def ana(argv):
    for akis in (sys.stdout, sys.stderr):
        if hasattr(akis, "reconfigure"):
            akis.reconfigure(encoding="utf-8")
    komut = argv[0] if argv else ""
    if komut in ("-h", "--help", "yardim"):
        print(__doc__)
        return 0
    if komut == "al":
        return _komut_al(argv[1:])
    if komut == "calistir":
        return _komut_calistir(argv[1:])
    if komut == "kume":
        return _komut_kume(argv[1:])
    if komut == "dogrula" and len(argv) == 1:
        kod, satirlar = dogrula_raporu()
        print("\n".join(satirlar))
        return kod
    _yaz_hata("kullanım: ayar.py al | calistir | kume | dogrula (ayrıntı: --help)")
    return 2


if __name__ == "__main__":
    sys.exit(ana(sys.argv[1:]))
