# -*- coding: utf-8 -*-
"""Maestro rutinleri (2026-12-01): JSON tanım, şema doğrulayıcı ve LLM'siz yürütücü.

Rutin, ~/maestro/rutinler/<ad>.json dosyasıdır (dosya adı = "ad"). Patron sesle ya da yazıyla tetikler ("film modu"),
panelin yerel hızlı yolu ya da `maestro-rutin calistir <ad>` yürütür. Adımlar sırayla, LLM'siz çalışır; yalnız son adım
`maestro_turu` ise (isteğe bağlı) Maestro'ya tek bir istem gider (takvimi oku, sorunları söyle gibi).

Şema (bilinmeyen alan, bilinmeyen adım, beyaz liste dışı komut, kabuk meta karakteri → reddedilir):
  {"ad": "film_modu", "baslik": "Film modu", "aciklama": "…",
   "tetik": ["film modu", "film modunu aç"],          # 1..12 söz; panel bunları tam eşleşmeyle tanır
   "zaman": {"cron": "30 7 * * 1-5", "etkin": false},  # isteğe bağlı; varsayılan kapalı (maestro-rutin zaman-denetle)
   "kosullar": [{"saat_araligi": ["07:00", "11:00"]}], # isteğe bağlı; hepsi tutmazsa rutin çalışmaz
   "sure_siniri": 120,                                # sn (10..600)
   "yanit": "Film modu hazır.",                       # isteğe bağlı; bütün adımlar olursa söylenecek cümle
   "adimlar": [
     {"tur": "komut", "komut": ["maestro-ajan", "tv", "uyandir", "salon"], "aciklama": "televizyonu uyandır"},
     {"tur": "bekle", "sn": 2},
     {"tur": "soyle", "metin": "İyi seyirler."},
     {"tur": "kosul", "kosul": {"ajan_cevrimdisi": "Ana PC"}, "atla": 1},
     {"tur": "ses_ucu", "hedef": "televizyon", "karsilama": false},
     {"tur": "maestro_turu", "istem": "takvimde bugün ne var, kısa söyle", "istege_bagli": true}]}
  Her adımda "etkin": false adımı atlar (kuru çıktıda "kapalı" görünür).
  ses_ucu (2026-12-02, yapı taşı): "televizyon" Maestro'nun sesini televizyona geçirir (panelin "televizyona geç" sırası:
  kapalıysa uyandır, Maestro TV'yi öne al, sayfanın bağlanmasını bekle; karsilama true ise televizyondan kısa karşılama),
  "cihaz" soran cihaza döndürür. Adım sırasında yürür (panel geri çağrısı; komut satırında panelin yerel /api/ses-ucu ucu);
  olmazsa rutin durmaz, özet "şu adım olmadı" der. Rutinin söyle adımları ve son cümlesi o an etkin ses ucundan çıkar.

Koşullar (her biri tek anahtar): saat_araligi ["SS:DD","SS:DD"] (gece yarısını aşabilir), gunler ["hafta_ici"] ya da
["pzt","sal",…], ajan_cevrimici / ajan_cevrimdisi "<ajan adı>", tv_uyanik / tv_uykuda "<cihaz>".

Komut beyaz listesi (kabuksuz çalışır; her argüman denetlenir): maestro-ajan tv (uyut|uyandir|durum|ac|kapat|ses|tus),
maestro-ajan kisayol <ajan> <gündelik kısayol>, maestro-ajan uyandir <ajan>, maestro-ajan kilitle --ajan <ajan>,
maestro-sensei-soyle, maestro-sensei-zaman, maestro-sensei-duyur, maestro-sensei-kip, maestro-bildir, maestro-tv-nobet
(ac|kapat|durum; TV ikinci aşama: "çıkıyorum" rutinine {"tur": "komut", "komut": ["maestro-tv-nobet", "ac"]} adımı), maestro-gorev
YALNIZ `bekleyenler --yayinla --baslik "<en çok 40 karakter: harf, rakam, tek boşluk>"` (4. aşama: günaydın rutininin modelsiz
Bekleyenler kartı; görev defterini değiştiren ya da okuyup modele döken hiçbir alt komut rutinden çalışmaz).

Yürütücü: bir adım düşerse rutin durmaz, özet cümlesi "şu adım olmadı" der; toplam süre sınırı; aynı rutin 10 sn içinde
ikinci kez çalışmaz (yinelendi); kuru kip hiçbir komut çalıştırmaz (yerel koşullar saat/gün hesaplanır). Her çalıştırma
~/.local/state/maestro/rutin-gunluk.jsonl dosyasına tek satır yazılır (adım, çıkış kodu, süre).
"""
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
import time
import unicodedata
from urllib.parse import urlsplit

EV = os.path.expanduser("~")
RUTIN_DIZIN = os.environ.get("MAESTRO_RUTIN_DIZIN") or os.path.join(EV, "maestro", "rutinler")
DURUM_DIZIN = os.environ.get("MAESTRO_RUTIN_DURUM") or os.path.join(EV, ".local", "state", "maestro")
YINELEME_SN = 10.0
PANEL = "http://127.0.0.1:8081"                     # panelin yerel ucu (komut satırı yolları); sabit, ortamdan okunmaz
SURE_VARSAYILAN, SURE_ARALIK = 120, (10, 600)
ADIM_SURE_VARSAYILAN, ADIM_SURE_EN_COK = 45, 150
ADIM_EN_COK, TETIK_EN_COK = 20, 12
AD_RE = re.compile(r"[a-z0-9][a-z0-9_]{1,39}")
SAAT_RE = re.compile(r"([01]?\d|2[0-3]):([0-5]\d)")
CIHAZ_RE = re.compile(r"[\w .'’()-]{1,40}")         # ajan/televizyon adı ("Ana PC", "salon", "Salon TV")
KISA_RE = re.compile(r"[a-z0-9_]{2,40}")
TUS_RE = re.compile(r"[a-z_]{2,20}(\+[a-z_]{2,20}){0,7}")
YASAK_KARAKTER = re.compile(r"[;&|`$<>\\]")
_YASAK_KATEGORI = ("Cc", "Cf", "Zl", "Zp", "Cs", "Co", "Cn")
GUNLER = ("pzt", "sal", "car", "per", "cum", "cmt", "paz")
GUN_GRUP = {"hafta_ici": GUNLER[:5], "hafta_sonu": GUNLER[5:], "her_gun": GUNLER}
KOSUL_TURLERI = ("saat_araligi", "gunler", "ajan_cevrimici", "ajan_cevrimdisi", "tv_uyanik", "tv_uykuda")
ADIM_TURLERI = ("komut", "bekle", "soyle", "kosul", "ses_ucu", "maestro_turu")
RUTIN_ALANLARI = {"ad", "baslik", "aciklama", "tetik", "zaman", "kosullar", "sure_siniri", "yanit", "adimlar"}
ADIM_ALANLARI = {"komut": {"tur", "komut", "aciklama", "etkin", "zaman_asimi"}, "bekle": {"tur", "sn", "etkin"},
                 "soyle": {"tur", "metin", "etkin"}, "kosul": {"tur", "kosul", "atla", "etkin", "aciklama"},
                 "ses_ucu": {"tur", "hedef", "karsilama", "etkin"},
                 "maestro_turu": {"tur", "istem", "istege_bagli", "etkin"}}
SES_UCLARI = ("televizyon", "cihaz")
SES_UCU_SURE = 120                                   # sn: televizyona geçiş en çok bu kadar beklenir (uyandırma + açılış)
TV_ISLEM = {"uyut": 0, "uyandir": 0, "durum": 0, "ac": 1, "kapat": 1, "ses": None, "tus": None}
TV_SES = ("ac", "kis", "sessiz", "ayarla", "durum")
KISAYOL_DEGERLI = {"ses_ac", "ses_kis", "ses_ayarla", "parlaklik"}
KISAYOL = KISAYOL_DEGERLI | {"ses_sessiz", "ses_durum", "medya_oynat_duraklat", "medya_sonraki", "medya_onceki",
                             "masaustu_goster", "ekran_kapat", "adres_ac"}
SENSEI_DURUMLAR = ("dinliyor", "duyuyor", "anliyor", "dusunuyor", "onay", "hata", "mik_yok")
SENSEI_DUYGULAR = ("notr", "mutlu", "merakli", "uykulu", "saskin", "uzgun", "odakli", "dusunceli", "masum", "yaramaz", "gururlu",
                   "sitemkar", "heyecanli")   # maestro-sensei-soyle --duygu (2026-12-11)
ZAMAN_ALT = ("kur", "alarm", "hatirlat", "liste", "iptal", "sustur")
TEKRARLAR = ("yok", "gunluk", "hafta_ici", "hafta_sonu", "haftalik")


class RutinHatasi(ValueError):
    pass


# ---------------------------------------------------------------------------------------------------- yardımcılar
def _metin(deger, ad, en_cok, bos_olur=False):
    if not isinstance(deger, str):
        raise RutinHatasi("%s metin olmalı" % ad)
    m = unicodedata.normalize("NFC", deger)
    for c in m:
        if unicodedata.category(c) in _YASAK_KATEGORI:
            raise RutinHatasi("%s: satır sonu ya da denetim karakteri var (U+%04X)" % (ad, ord(c)))
    m = m.strip()
    if not m and not bos_olur:
        raise RutinHatasi("%s boş" % ad)
    if len(m) > en_cok:
        raise RutinHatasi("%s en çok %d karakter olabilir (%d)" % (ad, en_cok, len(m)))
    return m


def _sayi(deger, ad, alt, ust, tam=False):
    if isinstance(deger, bool) or not isinstance(deger, (int, float)) or deger != deger:
        raise RutinHatasi("%s sayı olmalı" % ad)
    if tam and int(deger) != deger:
        raise RutinHatasi("%s tam sayı olmalı" % ad)
    if not alt <= deger <= ust:
        raise RutinHatasi("%s %g ile %g arasında olmalı" % (ad, alt, ust))
    return int(deger) if tam else float(deger)


def _arg_temiz(a, en_cok=400):
    """Komut argümanı: metin, denetim karakteri ve kabuk meta karakteri yok (komut kabuksuz çalışsa da reddedilir)."""
    if not isinstance(a, str):
        raise RutinHatasi("komut argümanı metin olmalı")
    if YASAK_KARAKTER.search(a) or "$(" in a:
        raise RutinHatasi("komutta kabuk meta karakteri var: %r" % a[:60])
    for c in a:
        if unicodedata.category(c) in _YASAK_KATEGORI:
            raise RutinHatasi("komutta denetim karakteri var (U+%04X)" % ord(c))
    if len(a) > en_cok:
        raise RutinHatasi("komut argümanı çok uzun (%d)" % len(a))
    return a


def _ayir(arg, degerli, bayraklar=()):
    """Argümanları (konumsal, {bayrak: değer}) olarak ayırır; tanınmayan bayrak reddedilir. `--` sonrası konumsaldır."""
    kon, bay, i = [], {}, 0
    while i < len(arg):
        t = arg[i]
        if t == "--":
            kon.extend(arg[i + 1:])
            break
        if t.startswith("--"):
            ad, _, deger = t.partition("=")
            if ad in degerli:
                if not _:
                    if i + 1 >= len(arg):
                        raise RutinHatasi("%s değer ister" % ad)
                    i += 1
                    deger = arg[i]
                bay[ad] = deger
            elif ad in bayraklar and not _:
                bay[ad] = True
            else:
                raise RutinHatasi("izin verilmeyen bayrak: %s" % ad)
        elif t.startswith("-") and len(t) > 1 and not re.fullmatch(r"-\d+", t):
            raise RutinHatasi("izin verilmeyen bayrak: %s" % t)
        else:
            kon.append(t)
        i += 1
    return kon, bay


def _cihaz(a, ad="cihaz"):
    if not CIHAZ_RE.fullmatch(a or ""):
        raise RutinHatasi("%s adı geçersiz: %r" % (ad, (a or "")[:40]))
    return a


def _yuzde(a, ad):
    if not re.fullmatch(r"\d{1,3}", a or "") or int(a) > 100:
        raise RutinHatasi("%s 0-100 arasında tam sayı olmalı" % ad)


def _http(s):
    try:
        u = urlsplit(s)
    except ValueError:
        return False
    return u.scheme in ("http", "https") and bool(u.hostname) and not u.username and not re.search(r"\s", s)


# ---------------------------------------------------------------------------------------------------- komut beyaz listesi
def komut_dogrula(komut):
    """Rutin adımının komutu (liste ya da tek satır) → denetlenmiş argv listesi. Beyaz liste dışı her şey RutinHatasi."""
    if isinstance(komut, str):
        _arg_temiz(komut, 2400)
        try:
            argv = shlex.split(komut)
        except ValueError as e:
            raise RutinHatasi("komut ayrıştırılamadı: %s" % e)
    elif isinstance(komut, list):
        argv = list(komut)
    else:
        raise RutinHatasi("komut liste ya da metin olmalı")
    if not argv:
        raise RutinHatasi("komut boş")
    for a in argv:
        _arg_temiz(a, 2000)
    ikili, arg = argv[0], argv[1:]
    if ikili == "maestro-ajan":
        _maestro_ajan(arg)
    elif ikili == "maestro-sensei-soyle":
        kon, bay = _ayir(arg, {"--durum", "--sure", "--bekle", "--duygu"})
        if bay.get("--durum") and bay["--durum"] not in SENSEI_DURUMLAR:
            raise RutinHatasi("maestro-sensei-soyle --durum geçersiz")
        if "--duygu" in bay and bay["--duygu"] not in SENSEI_DUYGULAR:
            raise RutinHatasi("maestro-sensei-soyle --duygu geçersiz")
        for k in ("--sure", "--bekle"):
            if k in bay and not re.fullmatch(r"\d{1,3}(\.\d)?", bay[k]):
                raise RutinHatasi("maestro-sensei-soyle %s sayı olmalı" % k)
        if len(kon) > 1 or (not kon and "--durum" not in bay):
            raise RutinHatasi("maestro-sensei-soyle: tek metin ya da --durum")
        if kon:
            _metin(kon[0], "söylenecek metin", 2000)
    elif ikili == "maestro-sensei-zaman":
        _sensei_zaman(arg)
    elif ikili == "maestro-sensei-duyur":
        kon, bay = _ayir(arg, {"--siddet", "--sure", "--kaynak"})
        if len(kon) != 1:
            raise RutinHatasi("maestro-sensei-duyur: tek metin")
        _metin(kon[0], "duyuru", 400)
        if bay.get("--siddet", "bilgi") not in ("bilgi", "uyari", "kritik"):
            raise RutinHatasi("maestro-sensei-duyur --siddet bilgi|uyari|kritik")
        if "--sure" in bay and not re.fullmatch(r"\d{1,3}", bay["--sure"]):
            raise RutinHatasi("maestro-sensei-duyur --sure tam sayı")
        if "--kaynak" in bay and not re.fullmatch(r"[a-z0-9][a-z0-9_.-]{0,23}", bay["--kaynak"]):
            raise RutinHatasi("maestro-sensei-duyur --kaynak geçersiz")
    elif ikili == "maestro-sensei-kip":
        kon, bay = _ayir(arg, {"--sure", "--dene"})
        if len(kon) != 1 or kon[0] not in ("sessiz", "normal", "durum"):
            raise RutinHatasi("maestro-sensei-kip sessiz|normal|durum")
        if "--dene" in bay and bay["--dene"] not in ("1", "2", "3"):
            raise RutinHatasi("maestro-sensei-kip --dene 1-3")
        if "--sure" in bay and (kon[0] != "sessiz" or not re.fullmatch(r"\d{1,4}", bay["--sure"]) or not 1 <= int(bay["--sure"]) <= 1440):
            raise RutinHatasi("maestro-sensei-kip --sure 1-1440 dakika (yalnız sessiz)")
    elif ikili == "maestro-tv-nobet":                  # TV ikinci aşama (2026-12-02): "çıkıyorum" rutinine nöbet adımı
        if len(arg) != 1 or arg[0] not in ("ac", "kapat", "durum"):
            raise RutinHatasi("maestro-tv-nobet ac|kapat|durum")
    elif ikili == "maestro-bildir":
        if not 1 <= len(arg) <= 2:
            raise RutinHatasi("maestro-bildir \"<başlık>\" [\"<metin>\"]")
        _metin(arg[0], "bildirim başlığı", 80)
        if len(arg) == 2:
            _metin(arg[1], "bildirim metni", 300)
    elif ikili == "maestro-gorev":                     # 4. aşama (2026-12-14): sabah özetinin Bekleyenler kartı; başka alt komut rutinden çalışmaz
        if len(arg) != 4 or arg[:3] != ["bekleyenler", "--yayinla", "--baslik"] or not gorev_basligi_gecerli(arg[3]):
            raise RutinHatasi("maestro-gorev: rutinde yalnız bekleyenler --yayinla --baslik \"<en çok %d karakter: harf, rakam, tek boşluk>\""
                              % GOREV_BASLIK_EN_COK)
    else:
        raise RutinHatasi("komut beyaz listede değil: %s" % ikili[:40])
    return argv


GOREV_BASLIK_EN_COK = 40
_HARF = ("Lu", "Ll", "Lt", "Lo")


def gorev_basligi_gecerli(s):
    """`maestro-gorev bekleyenler` kartının başlığı: 1-40 karakter; yalnız harf, ASCII rakam ve sözcükler arasında tek boşluk (NFC)."""
    return (isinstance(s, str) and 0 < len(s) <= GOREV_BASLIK_EN_COK and s == unicodedata.normalize("NFC", s) and s == s.strip(" ")
            and "  " not in s and all(c == " " or c in "0123456789" or unicodedata.category(c) in _HARF for c in s))


def _maestro_ajan(arg):
    if not arg:
        raise RutinHatasi("maestro-ajan alt komutu yok")
    alt, kalan = arg[0], arg[1:]
    if alt == "tv":
        kon, bay = _ayir(kalan, {"--uzerinden"})
        if "--uzerinden" in bay:
            _cihaz(bay["--uzerinden"], "ajan")
        if len(kon) < 2 or kon[0] not in TV_ISLEM:
            raise RutinHatasi("maestro-ajan tv: yalnız %s <cihaz>" % "|".join(TV_ISLEM))
        islem, cihaz, ek = kon[0], kon[1], kon[2:]
        _cihaz(cihaz)
        if islem == "ses":
            if not ek or ek[0] not in TV_SES or len(ek) > 2:
                raise RutinHatasi("maestro-ajan tv ses <cihaz> ac|kis|sessiz|ayarla|durum [N]")
            if len(ek) == 2:
                _yuzde(ek[1], "tv ses değeri")
            elif ek[0] == "ayarla":
                raise RutinHatasi("tv ses ayarla değer ister")
        elif islem == "tus":
            if not 1 <= len(ek) <= 10 or not all(TUS_RE.fullmatch(t) for t in ek):
                raise RutinHatasi("maestro-ajan tv tus <cihaz> <tuş…> (1-10 sabit tuş adı)")
        elif len(ek) != TV_ISLEM[islem] or (ek and not KISA_RE.fullmatch(ek[0].lower())):
            raise RutinHatasi("maestro-ajan tv %s: argüman sayısı ya da uygulama adı geçersiz" % islem)
        return
    if alt == "kisayol":
        kon, bay = _ayir(kalan, {"--hedef", "--sessiz"})
        if len(kon) < 2 or len(kon) > 3:
            raise RutinHatasi("maestro-ajan kisayol <ajan> <kısayol> [değer]")
        _cihaz(kon[0], "ajan")
        ad = kon[1]
        if ad not in KISAYOL:
            raise RutinHatasi("kısayol beyaz listede değil: %s" % ad[:40])
        if len(kon) == 3:
            if ad not in KISAYOL_DEGERLI:
                raise RutinHatasi("%s değer almaz" % ad)
            _yuzde(kon[2], ad)
        elif ad in ("ses_ayarla",):
            raise RutinHatasi("ses_ayarla değer ister")
        if "--sessiz" in bay and (ad != "ses_sessiz" or bay["--sessiz"] not in ("true", "false")):
            raise RutinHatasi("--sessiz yalnız ses_sessiz ile (true|false)")
        if ad == "adres_ac":
            if not _http(bay.get("--hedef", "")):
                raise RutinHatasi("adres_ac --hedef yalnız http/https adres")
        elif "--hedef" in bay:
            raise RutinHatasi("--hedef yalnız adres_ac ile")
        return
    if alt == "uyandir":
        kon, bay = _ayir(kalan, {"--bekle", "--uzerinden"})
        if len(kon) != 1:
            raise RutinHatasi("maestro-ajan uyandir <ajan>")
        _cihaz(kon[0], "ajan")
        if "--bekle" in bay and (not re.fullmatch(r"\d{1,3}", bay["--bekle"]) or int(bay["--bekle"]) > 120):
            raise RutinHatasi("uyandir --bekle 0-120")
        if "--uzerinden" in bay:
            _cihaz(bay["--uzerinden"], "ajan")
        return
    if alt == "kilitle":
        kon, bay = _ayir(kalan, {"--ajan"})
        if kon or "--ajan" not in bay:
            raise RutinHatasi("maestro-ajan kilitle --ajan <ajan>")
        _cihaz(bay["--ajan"], "ajan")
        return
    raise RutinHatasi("maestro-ajan %s beyaz listede değil" % alt[:30])


def _sensei_zaman(arg):
    if not arg or arg[0] not in ZAMAN_ALT:
        raise RutinHatasi("maestro-sensei-zaman %s" % "|".join(ZAMAN_ALT))
    alt = arg[0]
    kon, bay = _ayir(arg[1:], {"--sure", "--saat", "--etiket", "--tekrar"}, ("--yarin",))
    if alt in ("liste", "sustur") and (kon or bay):
        raise RutinHatasi("maestro-sensei-zaman %s argüman almaz" % alt)
    if alt == "iptal" and (len(kon) != 1 or bay or not re.fullmatch(r"\d{1,6}|hepsi", kon[0])):
        raise RutinHatasi("maestro-sensei-zaman iptal <no|hepsi>")
    if alt in ("kur", "alarm", "hatirlat") and kon:
        raise RutinHatasi("maestro-sensei-zaman %s: konumsal argüman yok" % alt)
    if alt == "kur" and "--sure" not in bay:
        raise RutinHatasi("kur --sure ister")
    if alt == "alarm" and "--saat" not in bay:
        raise RutinHatasi("alarm --saat ister")
    if "--saat" in bay and not re.fullmatch(r"([01]?\d|2[0-3])[:.][0-5]\d", bay["--saat"]):
        raise RutinHatasi("--saat SS:DD")
    if "--sure" in bay:
        _metin(bay["--sure"], "--sure", 40)
    if "--etiket" in bay:
        _metin(bay["--etiket"], "--etiket", 40)
    if "--tekrar" in bay and bay["--tekrar"] not in TEKRARLAR:
        raise RutinHatasi("--tekrar %s" % "|".join(TEKRARLAR))


# ---------------------------------------------------------------------------------------------------- şema
def _kosul_dogrula(k):
    if not isinstance(k, dict) or len(k) != 1:
        raise RutinHatasi("koşul tek anahtarlı nesne olmalı (%s)" % ", ".join(KOSUL_TURLERI))
    (tur, deger), = k.items()
    if tur == "saat_araligi":
        if not isinstance(deger, list) or len(deger) != 2 or not all(isinstance(x, str) and SAAT_RE.fullmatch(x) for x in deger):
            raise RutinHatasi("saat_araligi [\"SS:DD\", \"SS:DD\"]")
    elif tur == "gunler":
        if not isinstance(deger, list) or not deger or not all(x in GUNLER or x in GUN_GRUP for x in deger):
            raise RutinHatasi("gunler: %s ya da hafta_ici/hafta_sonu/her_gun" % ",".join(GUNLER))
    elif tur in ("ajan_cevrimici", "ajan_cevrimdisi", "tv_uyanik", "tv_uykuda"):
        if not isinstance(deger, str):
            raise RutinHatasi("%s cihaz adı ister" % tur)
        _cihaz(deger)
    else:
        raise RutinHatasi("bilinmeyen koşul: %s" % str(tur)[:30])
    return {tur: deger}


def _alanlar(nesne, izinli, ad):
    fazla = set(nesne) - izinli
    if fazla:
        raise RutinHatasi("%s: bilinmeyen alan: %s" % (ad, ", ".join(sorted(str(x) for x in fazla))[:80]))


def dogrula(r, dosya_adi=None):
    """Rutin sözlüğünü doğrular; temizlenmiş kopyasını döner (komutlar argv listesine çevrilir). Hata: RutinHatasi."""
    if not isinstance(r, dict):
        raise RutinHatasi("rutin bir JSON nesnesi olmalı")
    _alanlar(r, RUTIN_ALANLARI, "rutin")
    ad = r.get("ad")
    if not isinstance(ad, str) or not AD_RE.fullmatch(ad):
        raise RutinHatasi("ad küçük harf, rakam ve _ olmalı (2-40), ör. film_modu")
    if dosya_adi is not None and dosya_adi != ad:
        raise RutinHatasi("dosya adı ad alanıyla aynı olmalı (%s.json)" % ad)
    t = {"ad": ad, "baslik": _metin(r.get("baslik") or ad.replace("_", " ").capitalize(), "baslik", 60)}
    if "aciklama" in r:
        t["aciklama"] = _metin(r["aciklama"], "aciklama", 300, bos_olur=True)
    tetik = r.get("tetik")
    if not isinstance(tetik, list) or not 1 <= len(tetik) <= TETIK_EN_COK:
        raise RutinHatasi("tetik 1-%d sözden oluşan liste olmalı" % TETIK_EN_COK)
    t["tetik"] = []
    for s in tetik:
        s = _metin(s, "tetik sözü", 60)
        if len(s) < 3 or not any(c.isalpha() for c in s):
            raise RutinHatasi("tetik sözü çok kısa: %r" % s)
        t["tetik"].append(s)
    if "zaman" in r:
        z = r["zaman"]
        if not isinstance(z, dict):
            raise RutinHatasi("zaman nesne olmalı")
        _alanlar(z, {"cron", "etkin"}, "zaman")
        cron_coz(z.get("cron"))
        if not isinstance(z.get("etkin", False), bool):
            raise RutinHatasi("zaman.etkin true|false")
        t["zaman"] = {"cron": z["cron"], "etkin": bool(z.get("etkin", False))}
    kos = r.get("kosullar", [])
    if not isinstance(kos, list) or len(kos) > 5:
        raise RutinHatasi("kosullar en çok 5 koşul")
    t["kosullar"] = [_kosul_dogrula(k) for k in kos]
    t["sure_siniri"] = _sayi(r.get("sure_siniri", SURE_VARSAYILAN), "sure_siniri", *SURE_ARALIK, tam=True)
    if "yanit" in r:
        t["yanit"] = _metin(r["yanit"], "yanit", 300)
    adimlar = r.get("adimlar")
    if not isinstance(adimlar, list) or not 1 <= len(adimlar) <= ADIM_EN_COK:
        raise RutinHatasi("adimlar 1-%d adımlık liste olmalı" % ADIM_EN_COK)
    t["adimlar"] = []
    for i, a in enumerate(adimlar, 1):
        try:
            t["adimlar"].append(_adim_dogrula(a))
        except RutinHatasi as h:
            raise RutinHatasi("adım %d: %s" % (i, h))
    mt = [i for i, a in enumerate(t["adimlar"]) if a["tur"] == "maestro_turu"]
    if len(mt) > 1 or (mt and mt[0] != len(t["adimlar"]) - 1):
        raise RutinHatasi("maestro_turu en çok bir tane olur ve son adımdır")
    for i, a in enumerate(t["adimlar"]):
        if a["tur"] == "kosul" and i + a["atla"] >= len(t["adimlar"]):
            raise RutinHatasi("adım %d: koşulun atlayacağı adım yok" % (i + 1))
    return t


def _adim_dogrula(a):
    if not isinstance(a, dict) or a.get("tur") not in ADIM_TURLERI:
        raise RutinHatasi("bilinmeyen adım türü (%s)" % ", ".join(ADIM_TURLERI))
    tur = a["tur"]
    _alanlar(a, ADIM_ALANLARI[tur], tur)
    t = {"tur": tur}
    if not isinstance(a.get("etkin", True), bool):
        raise RutinHatasi("etkin true|false")
    if a.get("etkin") is False:
        t["etkin"] = False
    if tur == "komut":
        t["komut"] = komut_dogrula(a.get("komut"))
        t["aciklama"] = _metin(a.get("aciklama") or " ".join(t["komut"][:4]), "aciklama", 80)
        t["zaman_asimi"] = _sayi(a.get("zaman_asimi", ADIM_SURE_VARSAYILAN), "zaman_asimi", 1, ADIM_SURE_EN_COK, tam=True)
    elif tur == "bekle":
        t["sn"] = _sayi(a.get("sn"), "sn", 0.1, 60)
    elif tur == "soyle":
        t["metin"] = _metin(a.get("metin"), "metin", 300)
    elif tur == "kosul":
        t["kosul"] = _kosul_dogrula(a.get("kosul"))
        t["atla"] = _sayi(a.get("atla", 1), "atla", 1, ADIM_EN_COK, tam=True)
        if a.get("aciklama"):
            t["aciklama"] = _metin(a["aciklama"], "aciklama", 80)
    elif tur == "ses_ucu":
        if a.get("hedef") not in SES_UCLARI:
            raise RutinHatasi("ses_ucu hedef: televizyon | cihaz")
        if not isinstance(a.get("karsilama", False), bool):
            raise RutinHatasi("ses_ucu karsilama true|false")
        t["hedef"] = a["hedef"]
        t["karsilama"] = bool(a.get("karsilama", False))
    elif tur == "maestro_turu":
        t["istem"] = _metin(a.get("istem"), "istem", 500)
        t["istege_bagli"] = bool(a.get("istege_bagli", True))
    return t


# ---------------------------------------------------------------------------------------------------- yükleme
def yukle(yol):
    with open(yol, encoding="utf-8") as f:
        ham = json.load(f)
    return dogrula(ham, os.path.splitext(os.path.basename(yol))[0])


def hepsi(dizin=None):
    """Dizindeki rutinler: ([geçerli rutin], [(dosya, hata)]). Geçersiz rutin listelenir ama hiçbir zaman çalışmaz."""
    dizin = dizin or RUTIN_DIZIN
    iyi, kotu = [], []
    try:
        adlar = sorted(x for x in os.listdir(dizin) if x.endswith(".json"))
    except OSError:
        return iyi, kotu
    for x in adlar:
        try:
            iyi.append(yukle(os.path.join(dizin, x)))
        except (OSError, ValueError) as h:
            kotu.append((x, str(h)))
    return iyi, kotu


def bul(ad, dizin=None):
    if not isinstance(ad, str) or not AD_RE.fullmatch(ad):
        raise RutinHatasi("geçersiz rutin adı")
    yol = os.path.join(dizin or RUTIN_DIZIN, ad + ".json")
    if not os.path.isfile(yol):
        raise RutinHatasi("rutin yok: %s" % ad)
    return yukle(yol)


# ---------------------------------------------------------------------------------------------------- cron
_CRON_ARALIK = ((0, 59), (0, 23), (1, 31), (1, 12), (0, 7))


def cron_coz(ifade):
    """"dk sa gün ay haftagünü" (5 alan; *, a-b, a,b, */n, a-b/n; haftagünü 0 ve 7 pazar) → beş küme."""
    if not isinstance(ifade, str) or len(ifade) > 100:
        raise RutinHatasi("cron metin olmalı")
    alanlar = ifade.split()
    if len(alanlar) != 5:
        raise RutinHatasi("cron beş alanlı olmalı: dk sa gün ay haftagünü")
    sonuc = []
    for alan, (alt, ust) in zip(alanlar, _CRON_ARALIK):
        kume = set()
        for parca in alan.split(","):
            m = re.fullmatch(r"(\*|\d{1,2}(?:-\d{1,2})?)(?:/(\d{1,2}))?", parca)
            if not m:
                raise RutinHatasi("cron alanı anlaşılmadı: %r" % parca)
            aralik, adim = m.group(1), int(m.group(2) or 1)
            if aralik == "*":
                a, b = alt, ust
            elif "-" in aralik:
                a, b = (int(x) for x in aralik.split("-"))
            else:
                a = b = int(aralik)
            if not (alt <= a <= b <= ust) or adim < 1:
                raise RutinHatasi("cron değeri aralık dışında: %r" % parca)
            kume.update(range(a, b + 1, adim))
        sonuc.append(kume)
    if 7 in sonuc[4]:
        sonuc[4].add(0)
    return sonuc


def cron_tutar(ifade, an):
    dk, sa, gun, ay, hg = cron_coz(ifade)
    t = time.localtime(an)
    haftagunu = (t.tm_wday + 1) % 7                 # cron: 0 pazar
    return t.tm_min in dk and t.tm_hour in sa and t.tm_mday in gun and t.tm_mon in ay and haftagunu in hg


# ---------------------------------------------------------------------------------------------------- yürütme
def _durum_oku(yol):
    try:
        with open(yol, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _durum_yaz(yol, d):
    os.makedirs(os.path.dirname(yol), exist_ok=True)
    fd, gecici = tempfile.mkstemp(prefix=".rutin-", dir=os.path.dirname(yol))
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False)
    os.replace(gecici, yol)


def _gunluge(yol, kayit):
    try:
        os.makedirs(os.path.dirname(yol), exist_ok=True)
        with open(yol, "a", encoding="utf-8") as f:
            f.write(json.dumps(kayit, ensure_ascii=False) + "\n")
    except OSError:
        pass


def _yurut(argv, zaman_asimi):
    """Komutu kabuksuz çalıştırır: (çıkış kodu, son çıktı satırı)."""
    try:
        r = subprocess.run(argv, capture_output=True, timeout=zaman_asimi, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        return 124, "zaman aşımı"
    except OSError as e:
        return 127, "çalıştırılamadı: %s" % e.strerror
    cikti = (r.stdout or b"").decode("utf-8", "replace").strip().splitlines() + \
        (r.stderr or b"").decode("utf-8", "replace").strip().splitlines()
    return r.returncode, (cikti[-1] if cikti else "")[:200]


def _saat_dk(s):
    m = SAAT_RE.fullmatch(s)
    return int(m.group(1)) * 60 + int(m.group(2))


def kosul_yerel(k, an):
    """Yalnız yerelde hesaplanan koşullar (saat, gün): True/False; başka koşulda None."""
    tur, deger = next(iter(k.items()))
    t = time.localtime(an)
    if tur == "saat_araligi":
        simdi, bas, bit = t.tm_hour * 60 + t.tm_min, _saat_dk(deger[0]), _saat_dk(deger[1])
        return bas <= simdi < bit if bas <= bit else (simdi >= bas or simdi < bit)
    if tur == "gunler":
        gunler = set()
        for x in deger:
            gunler.update(GUN_GRUP.get(x, (x,)))
        return GUNLER[t.tm_wday] in gunler
    return None


def _ad_esit(a, b):
    def d(s):
        return " ".join(unicodedata.normalize("NFC", str(s or "")).replace("I", "ı").replace("İ", "i").lower().split())
    return d(a) == d(b)


def kosul_denetle(k, an, yurut=_yurut):
    """Koşul → (sonuç True/False/None (okunamadı), açıklama)."""
    yerel = kosul_yerel(k, an)
    if yerel is not None:
        return yerel, "yerel"
    tur, deger = next(iter(k.items()))
    if tur.startswith("ajan_"):
        try:
            r = subprocess.run(["maestro-ajan", "liste", "--json"], capture_output=True, timeout=20, stdin=subprocess.DEVNULL)
            liste = json.loads((r.stdout or b"[]").decode("utf-8", "replace") or "[]") if r.returncode == 0 else None
        except (OSError, subprocess.SubprocessError, ValueError):
            liste = None
        if not isinstance(liste, list):
            return None, "ajan listesi okunamadı"
        a = next((x for x in liste if isinstance(x, dict) and x.get("durum") != "iptal" and _ad_esit(x.get("ad"), deger)), None)
        if a is None:
            return None, "ajan bulunamadı: %s" % deger
        cevrimici = bool(a.get("cevrimici"))
        return (cevrimici if tur == "ajan_cevrimici" else not cevrimici), "çevrimiçi" if cevrimici else "çevrimdışı"
    if tur.startswith("tv_"):
        try:
            r = subprocess.run(["maestro-ajan", "tv", "durum", deger, "--json"], capture_output=True, timeout=40, stdin=subprocess.DEVNULL)
            j = json.loads((r.stdout or b"{}").decode("utf-8", "replace") or "{}") if r.returncode == 0 else None
        except (OSError, subprocess.SubprocessError, ValueError):
            j = None
        guc = ((j or {}).get("durum") or {}).get("guc") if isinstance(j, dict) else None
        if not guc:
            return (False if tur == "tv_uyanik" else None), "televizyon durumu okunamadı"
        uyanik = guc == "uyanik"
        return (uyanik if tur == "tv_uyanik" else not uyanik), guc
    return None, "bilinmeyen koşul"


def kosul_metni(k):
    tur, deger = next(iter(k.items()))
    return {"saat_araligi": lambda: "saat %s-%s arası" % tuple(deger), "gunler": lambda: "gün: %s" % ",".join(deger),
            "ajan_cevrimici": lambda: "%s çevrimiçiyse" % deger, "ajan_cevrimdisi": lambda: "%s çevrimdışıysa" % deger,
            "tv_uyanik": lambda: "televizyon (%s) uyanıksa" % deger,
            "tv_uykuda": lambda: "televizyon (%s) uykudaysa" % deger}[tur]()


def adim_metni(a):
    tur = a["tur"]
    if tur == "komut":
        return "%s  [%s]" % (a["aciklama"], " ".join(shlex.quote(x) for x in a["komut"]))
    if tur == "bekle":
        return "%g sn bekle" % a["sn"]
    if tur == "soyle":
        return "söyle: %s" % a["metin"]
    if tur == "kosul":
        return "koşul: %s; değilse sonraki %d adımı atla" % (kosul_metni(a["kosul"]), a["atla"])
    if tur == "ses_ucu":
        return ("sesi televizyona geçir" + (" (karşılamalı)" if a.get("karsilama") else "")) if a["hedef"] == "televizyon" \
            else "sesi soran cihaza döndür"
    return "Maestro'ya sor%s: %s" % (" (isteğe bağlı)" if a.get("istege_bagli") else "", a["istem"])


def _yerel_ac(istek, sure):
    """Panelin yerel ucuna istek vekilsiz ve yönlendirmesiz: ortamdaki http_proxy / no_proxy okunmaz, yönlendirme izlenmez (3xx
    HTTPError olur); yerel anahtar başka adrese gitmez."""
    import urllib.request

    class _Yonlendirmesiz(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *a, **k):
            return None
    return urllib.request.build_opener(urllib.request.ProxyHandler({}), _Yonlendirmesiz()).open(istek, timeout=sure)


def _panel_ses_ucu(hedef, karsilama):
    """ses_ucu adımı komut satırından (maestro-rutin calistir, zaman-denetle): panelin yerel ucu. (çıkış kodu, kısa metin)."""
    import urllib.error
    import urllib.request
    try:
        with open(os.path.join(EV, "maestro-panel", ".yerel-anahtar")) as f:
            anahtar = f.read().strip()
        ist = urllib.request.Request(PANEL + "/api/ses-ucu", data=json.dumps({"hedef": hedef, "karsilama": bool(karsilama)}).encode(),
                                     headers={"Content-Type": "application/json", "X-Maestro-Yerel": anahtar})
        with _yerel_ac(ist, SES_UCU_SURE) as y:
            j = json.loads(y.read().decode() or "{}")
    except (OSError, ValueError, urllib.error.URLError) as e:
        return 127, "panele ulaşılamadı: %s" % (getattr(e, "reason", None) or e)
    return (0 if j.get("tamam") else 1), str(j.get("cumle") or "")[:200]


def calistir(r, kuru=False, simdi=None, yurut=_yurut, kosul=kosul_denetle, uyu=time.sleep, saat=time.monotonic,
             durum_dizin=None, kaynak="elle", ses_ucu=_panel_ses_ucu):
    """Rutini yürütür; sonucu sözlük olarak döner (adımlar, söylenecekler, maestro_turu istemi, özet cümlesi).
    `maestro_turu` adımını YÜRÜTMEZ: istemini sonuca koyar, çağıran (panel ya da CLI) karar verir. `ses_ucu(hedef,
    karsilama)` → (çıkış kodu, metin): ses_ucu adımını yürüten (panel kendi geri çağrısını verir; komut satırında yerel uç)."""
    an = time.time() if simdi is None else simdi
    dz = durum_dizin or DURUM_DIZIN
    son_yol, gunluk_yol = os.path.join(dz, "rutin-son.json"), os.path.join(dz, "rutin-gunluk.jsonl")
    sonuc = {"ad": r["ad"], "baslik": r["baslik"], "kuru": bool(kuru), "kaynak": kaynak, "adimlar": [], "soyle": [],
             "maestro_turu": None, "durum": "tamam", "olmayan": []}
    t0 = saat()
    if not kuru:
        son = _durum_oku(son_yol)
        onceki = son.get(r["ad"])
        if isinstance(onceki, (int, float)) and 0 <= an - onceki < YINELEME_SN:
            sonuc.update(durum="yinelendi", ozet_cumle="%s az önce çalıştı; yinelemedim." % r["baslik"], sure=0.0)
            return sonuc
        son[r["ad"]] = an
        try:
            _durum_yaz(son_yol, {k: v for k, v in son.items() if isinstance(v, (int, float)) and an - v < 3600})
        except OSError:
            pass
    for k in r.get("kosullar", []):
        if kuru:
            ok, neden = kosul_yerel(k, an), "kuru"
        else:
            ok, neden = kosul(k, an)
        if ok is False or (ok is None and not kuru):
            sonuc.update(durum="kosul_yok", ozet_cumle="%s çalışmadı: %s değil." % (r["baslik"], kosul_metni(k)) if ok is False
                         else "%s çalışmadı: koşul okunamadı (%s)." % (r["baslik"], neden), sure=round(saat() - t0, 2))
            _gunluge(gunluk_yol, _gunluk_kaydi(sonuc, an))
            return sonuc
    atla = 0
    for no, a in enumerate(r["adimlar"], 1):
        kayit = {"no": no, "tur": a["tur"], "ozet": adim_metni(a)}
        sonuc["adimlar"].append(kayit)
        kalan = r["sure_siniri"] - (saat() - t0)
        if atla:
            atla -= 1
            kayit["durum"] = "atlandi_kosul"
            continue
        if a.get("etkin") is False:
            kayit["durum"] = "kapali"
            continue
        if kalan <= 0 and a["tur"] != "maestro_turu":
            kayit["durum"] = "atlandi_sure"
            sonuc["olmayan"].append(a.get("aciklama") or a["tur"])
            continue
        b = saat()
        if a["tur"] == "komut":
            if kuru:
                kayit["durum"] = "kuru"
            else:
                kod, cikti = yurut(a["komut"], max(1, min(a["zaman_asimi"], kalan)))
                kayit.update(kod=kod, cikti=cikti, durum="tamam" if kod == 0 else "hata")
                if kod != 0:
                    sonuc["olmayan"].append(a["aciklama"])
        elif a["tur"] == "bekle":
            if not kuru:
                uyu(min(a["sn"], max(0.0, kalan)))
            kayit["durum"] = "kuru" if kuru else "tamam"
        elif a["tur"] == "soyle":
            sonuc["soyle"].append(a["metin"])
            kayit["durum"] = "kuru" if kuru else "tamam"
        elif a["tur"] == "kosul":
            if kuru:
                ok = kosul_yerel(a["kosul"], an)
                kayit["durum"] = "kuru"
                kayit["sonuc"] = "denetlenmedi" if ok is None else ("tutar" if ok else "tutmaz")
            else:
                ok, neden = kosul(a["kosul"], an)
                kayit.update(durum="tamam", sonuc="tutar" if ok else ("tutmaz" if ok is False else "okunamadi"), neden=neden)
                if not ok:
                    atla = a["atla"]
        elif a["tur"] == "ses_ucu":
            if kuru:
                kayit["durum"] = "kuru"
            else:
                try:
                    kod, cikti = ses_ucu(a["hedef"], a.get("karsilama", False))
                except Exception as e:               # geri çağrı zaman aşımı ya da panel hatası: rutin durmaz
                    kod, cikti = 1, type(e).__name__
                kayit.update(kod=kod, cikti=str(cikti or "")[:200], durum="tamam" if kod == 0 else "hata")
                if kod != 0:
                    sonuc["olmayan"].append("televizyona geçiş" if a["hedef"] == "televizyon" else "soran cihaza dönüş")
        elif a["tur"] == "maestro_turu":
            sonuc["maestro_turu"] = a["istem"]
            kayit["durum"] = "kuru" if kuru else "maestroya"
        kayit["sure"] = round(saat() - b, 2)
    sonuc["sure"] = round(saat() - t0, 2)
    if sonuc["olmayan"]:
        sonuc["durum"] = "kismen"
    sonuc["ozet_cumle"] = ozet_cumlesi(r, sonuc)
    if not kuru:
        _gunluge(gunluk_yol, _gunluk_kaydi(sonuc, an))
    return sonuc


def ozet_cumlesi(r, s):
    if s["kuru"]:
        return "%s (kuru): %d adım yazdırıldı, hiçbiri yürütülmedi." % (r["baslik"], len(s["adimlar"]))
    olmayan = s["olmayan"]
    if not olmayan:
        if s["soyle"]:
            return " ".join(s["soyle"])
        return r.get("yanit") or "%s tamam." % r["baslik"]
    bas = " ".join(s["soyle"]) + " " if s["soyle"] else ""
    if len(olmayan) == 1:
        return bas + "%s: şu adım olmadı: %s." % (r["baslik"], olmayan[0])
    return bas + "%s: %d adım olmadı: %s." % (r["baslik"], len(olmayan), ", ".join(olmayan[:4]))


def _gunluk_kaydi(s, an):
    return {"zaman": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(an)), "ad": s["ad"], "kaynak": s.get("kaynak"),
            "durum": s["durum"], "sure": s.get("sure"),
            "adimlar": [{k: v for k, v in a.items() if k in ("no", "tur", "durum", "kod", "sure", "sonuc")} for a in s["adimlar"]],
            "maestro_turu": bool(s.get("maestro_turu"))}


# ---------------------------------------------------------------------------------------------------- komut satırı
def _yaz(s, cikis=None):
    print(s, file=cikis or sys.stdout)


def _panel_tur(ad):
    """Zaman tetikli rutinin maestro_turu adımı: panelin yerel ucu (yalnız rutin adı gider; istem panelde dosyadan okunur)."""
    import urllib.request
    with open(os.path.join(EV, "maestro-panel", ".yerel-anahtar")) as f:
        anahtar = f.read().strip()
    ist = urllib.request.Request(PANEL + "/api/rutin/tur", data=json.dumps({"rutin": ad}).encode(),
                                 headers={"Content-Type": "application/json", "X-Maestro-Yerel": anahtar})
    with _yerel_ac(ist, 15) as y:
        return json.loads(y.read().decode() or "{}")


def ana(argv=None, cikis=None):
    import argparse
    p = argparse.ArgumentParser(prog="maestro-rutin", description="Maestro rutinleri: listele, göster, çalıştır, doğrula.",
                                epilog="Rutin dosyaları: %s/<ad>.json. Ayrıntı: rutinler skill'i." % RUTIN_DIZIN)
    alt = p.add_subparsers(dest="komut", required=True)
    li = alt.add_parser("liste")
    li.add_argument("--json", action="store_true")
    g = alt.add_parser("goster")
    g.add_argument("ad")
    g.add_argument("--json", action="store_true")
    c = alt.add_parser("calistir")
    c.add_argument("ad")
    c.add_argument("--kuru", action="store_true", help="hiçbir komut çalıştırmaz; adımları yazar")
    c.add_argument("--json", action="store_true")
    d = alt.add_parser("dogrula")
    d.add_argument("dosya", nargs="?", help="rutin dosyası (ya da --metin)")
    d.add_argument("--metin", help="rutin JSON'u metin olarak (kaydetmeden önce denetlemek için)")
    z = alt.add_parser("zaman-denetle", help="zaman tetikleyicisi etkin rutinlerden şu dakikaya düşenleri çalıştırır")
    z.add_argument("--kuru", action="store_true")
    z.add_argument("--simdi", help="YYYY-MM-DD SS:DD (sınama için)")
    try:
        a = p.parse_args(argv)
    except SystemExit as e:
        return 2 if e.code else 0
    try:
        if a.komut == "liste":
            iyi, kotu = hepsi()
            if a.json:
                _yaz(json.dumps({"rutinler": iyi, "gecersiz": [{"dosya": x, "hata": h} for x, h in kotu]}, ensure_ascii=False), cikis)
                return 0
            if not iyi and not kotu:
                _yaz("Rutin yok (%s)." % RUTIN_DIZIN, cikis)
            for r in iyi:
                z = r.get("zaman")
                _yaz("%-20s %-24s %2d adım  tetik: %s%s" % (r["ad"], r["baslik"], len(r["adimlar"]), " | ".join(r["tetik"][:4]),
                                                          "  zaman: %s (%s)" % (z["cron"], "etkin" if z["etkin"] else "kapalı") if z else ""), cikis)
            for x, h in kotu:
                _yaz("GEÇERSİZ %s: %s" % (x, h), cikis)
            return 0
        if a.komut == "goster":
            r = bul(a.ad)
            if a.json:
                _yaz(json.dumps(r, ensure_ascii=False), cikis)
                return 0
            _yaz("%s (%s)%s" % (r["baslik"], r["ad"], " — " + r["aciklama"] if r.get("aciklama") else ""), cikis)
            _yaz("tetik: " + " | ".join(r["tetik"]), cikis)
            for k in r["kosullar"]:
                _yaz("koşul: " + kosul_metni(k), cikis)
            for i, x in enumerate(r["adimlar"], 1):
                _yaz("%2d. %s%s" % (i, adim_metni(x), "  (kapalı)" if x.get("etkin") is False else ""), cikis)
            return 0
        if a.komut == "calistir":
            r = bul(a.ad)
            s = calistir(r, kuru=a.kuru, kaynak="komut")
            if a.json:
                _yaz(json.dumps(s, ensure_ascii=False), cikis)
            else:
                for x in s["adimlar"]:
                    _yaz("%2d. [%s%s] %s%s" % (x["no"], x["durum"], " %s" % x["kod"] if "kod" in x else "", x["ozet"],
                                              "  → " + x["cikti"] if x.get("cikti") and x.get("kod") else ""), cikis)
                _yaz("Özet: " + s["ozet_cumle"], cikis)
                if s.get("maestro_turu"):
                    _yaz(("Maestro'ya istem (kuru; yürütme): " if a.kuru else "Maestro'ya istem (bu turda sen yanıtla): ") + s["maestro_turu"], cikis)
            return {"tamam": 0, "kismen": 1, "yinelendi": 0, "kosul_yok": 3}.get(s["durum"], 1)
        if a.komut == "dogrula":
            if a.metin is not None:
                ham, ad = json.loads(a.metin), None
            elif a.dosya:
                with open(a.dosya, encoding="utf-8") as f:
                    ham = json.load(f)
                ad = os.path.splitext(os.path.basename(a.dosya))[0]
            else:
                _yaz("dosya ya da --metin gerekli", sys.stderr)
                return 2
            r = dogrula(ham, ad)
            _yaz("Geçerli: %s (%s), %d adım; tetik: %s" % (r["baslik"], r["ad"], len(r["adimlar"]), " | ".join(r["tetik"])), cikis)
            for i, x in enumerate(r["adimlar"], 1):
                _yaz("%2d. %s%s" % (i, adim_metni(x), "  (kapalı)" if x.get("etkin") is False else ""), cikis)
            return 0
        if a.komut == "zaman-denetle":
            an = time.mktime(time.strptime(a.simdi, "%Y-%m-%d %H:%M")) if a.simdi else time.time()
            iyi, _ = hepsi()
            n = 0
            for r in iyi:
                z = r.get("zaman")
                if not z or not z["etkin"] or not cron_tutar(z["cron"], an):
                    continue
                n += 1
                s = calistir(r, kuru=a.kuru, simdi=an, kaynak="zaman")
                _yaz("%s: %s — %s" % (r["ad"], s["durum"], s["ozet_cumle"]), cikis)
                if s.get("maestro_turu") and not a.kuru and s["durum"] in ("tamam", "kismen"):
                    try:
                        _panel_tur(r["ad"])
                    except Exception as e:
                        _yaz("%s: Maestro turu panele iletilemedi: %s" % (r["ad"], e), sys.stderr)
            if not n:
                _yaz("Bu dakikaya düşen etkin zamanlı rutin yok.", cikis)
            return 0
    except (RutinHatasi, ValueError, OSError) as h:
        _yaz("maestro-rutin: %s" % h, sys.stderr)
        return 2
    return 2


if __name__ == "__main__":
    sys.exit(ana())
