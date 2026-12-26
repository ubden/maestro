# -*- coding: utf-8 -*-
"""Sese hazırlama süzgeci (2026-12-01; belgeler/arastirma/dogal-konusma.md Bölüm 4.5 ve (F) tablosu).

TTS'e giden HER metin parçası (yanıt cümleleri, ara sözler, hızlı yol cümleleri, panelin sabit sözleri, masa okumaları) TTS'e
girmeden hemen önce buradan geçer. Saf ve deterministiktir; aiohttp'ye, panele, ağa bağlı değildir. Altyazı ve konsol
metni DEĞİŞMEZ: yalnız sese giden kopya süzülür (panel.py TTS.isle, masa_ses_uret).

Karar (F tablosu): okunamayan şey (tam bağlantı, kimlik/UUID/hash, anahtar, dosya yolu, komut, kod, JSON, tablo, IBAN, uzun
sayı, IP) SESLE OKUNMAZ; yerine kısa bir ifade ("ekranda") girer. Ayrıntı ekrana değil Slack'e ya da konsola gidiyorsa
(yer) bu ifade de, modelin kendi "ekrana yazdım" sözü de yerin adını alır ("Slack'e yazdım"). Kısa alan adı, e-posta (kısa), telefon, sayı, tarih, saat,
para, yüzde, birim, sürüm Türkçe okunuşuyla yazılır. Kısaltma ve ürün adları okunuş sözlüğünden (okunus.json). Markdown,
emoji, madde işareti atılır ya da konuşma biçimine çevrilir. Belirsiz olan olduğu gibi bırakılır (yanlış pozitif yerine).

- hazirla(metin, ...) -> str ; ayrinti(metin, ...) -> Sonuc (metin, isabet sayaçları, gizlenenler, tamamen_gizli)
- sayi_oku, sira_oku, ondalik_oku, ek_uyumla: yerleşik Türkçe sayı okuyucu ve ek uyumu (harici paket yok)
- Akis: akışta gelen parçaları güvenle cümlelere böler; [[EKRAN]]…[[/EKRAN]] blokları ve ``` kod blokları parça sınırında
  bölünse de doğru ayrılır (yarım etiket bir sonraki parçaya kadar tutulur)
- EkranSuzgeci: yalnız [[EKRAN]] bloklarını ayırır (masa altyazısı için; metnin geri kalanı olduğu gibi geçer)
- etiketsiz(metin): ekrandaki/bildirimdeki metinden EKRAN etiketlerini ve ses etiketlerini kaldırır (içerik kalır); maskele(metin): anahtarlar
- Ses etiketleri (2026-12-11; SES_ETIKETLERI): izin listesindeki [laughs] sese aynen gider (hazirla), yazıdan çıkar
  (ses_etiketsiz, akışta YaziSuzgeci); kod, bağlantı, JSON ve listede olmayan parantez dokunulmaz
- Girdi işaretleri (2026-12-13): yanıt bloğunun EN BAŞINDAKİ panel işaretleri ([sesli], [SENSEI], [Slack] …; kapalı küme
  çağırandan) hem yazıdan hem sesten atılır (girdi_isaretsiz, akışta GirdiIsaretiSuzgeci); ortadaki köşeli metne dokunulmaz
- Gösterim özeti ve kart kimliği (2026-12-14): `durum`, `adimlar`, `ilerleme` bloklarının sayıları tek cümleyle söylenir
  (gosterim_ozeti; konsolun çözücüsüyle aynı satırlar; alan ve toplam uzunluk sınırlı); kart ve görev kimliği (K-12, G-3)
  bağlamı kimlik olduğunu söylüyorsa sese girmez ("kart K-3", "(K-1)", "`K-4`"; "G-20 zirvesi" okunur)

Sınama: sunucu/posta/test_sese_hazirla.py (örnekler: sunucu/posta/sese_hazirla_ornekleri.json).
"""
from __future__ import annotations

import collections
import datetime
import json
import os
import re
import unicodedata

# ---------------------------------------------------------------------------------------------------- Türkçe sayı okuyucu
_BIR = ("", "bir", "iki", "üç", "dört", "beş", "altı", "yedi", "sekiz", "dokuz")
_ON = ("", "on", "yirmi", "otuz", "kırk", "elli", "altmış", "yetmiş", "seksen", "doksan")
_BUYUK = ((10 ** 18, "kentilyon"), (10 ** 15, "katrilyon"), (10 ** 12, "trilyon"), (10 ** 9, "milyar"), (10 ** 6, "milyon"),
          (10 ** 3, "bin"))
UNLULER = "aeıioöuüâîû"
_RAKAM = ("sıfır", "bir", "iki", "üç", "dört", "beş", "altı", "yedi", "sekiz", "dokuz")
_SERT = "çfhkpsşt"


def _yuzler(n):
    y, k = divmod(n, 100)
    o, b = divmod(k, 10)
    s = []
    if y:
        s.append("yüz" if y == 1 else _BIR[y] + " yüz")
    if o:
        s.append(_ON[o])
    if b:
        s.append(_BIR[b])
    return " ".join(s)


def sayi_oku(n):
    """Tamsayının Türkçe okunuşu: 0 → sıfır, 101 → yüz bir, 1000 → bin, 1_000_000 → bir milyon, -5 → eksi beş."""
    n = int(n)
    if n == 0:
        return "sıfır"
    if n < 0:
        return "eksi " + sayi_oku(-n)
    if n >= 10 ** 21:
        return rakam_oku(str(n))
    parca = []
    for deger, ad in _BUYUK:
        if n >= deger:
            q, n = divmod(n, deger)
            parca.append("bin" if deger == 1000 and q == 1 else _yuzler(q) + " " + ad)
    if n:
        parca.append(_yuzler(n))
    return " ".join(parca)


def rakam_oku(s):
    """Rakam rakam okunuş: "0123" → "sıfır bir iki üç" (harf varsa olduğu gibi)."""
    return " ".join(_RAKAM[int(c)] if c.isdigit() else c for c in str(s) if not c.isspace())


def _son_unlu(kelime):
    for c in reversed(kelime.lower()):
        if c in UNLULER:
            return c
    return "e"


def _dar(kelime):
    """Dört yönlü (ı/i/u/ü) ünlü uyumu: sözcüğün son ünlüsüne göre."""
    u = _son_unlu(kelime)
    return "ı" if u in "aıâ" else "i" if u in "eiî" else "u" if u in "ouû" else "ü"


def _genis(kelime):
    """İki yönlü (a/e) ünlü uyumu."""
    return "a" if _son_unlu(kelime) in "aıouâû" else "e"


def _degismez_unluler(ek):
    """Ekte ünlü uyumuna girmeyen ünlülerin konumları: bulunma ekinden sonraki "-ki" (-daki, -teki, -ndaki; ardından gelen
    ekler "-ki"ye uyar: -dakiler). 2026-12-02 sınaması K8: "Ormax'taki" → "Ormaks'takı" okunuyordu."""
    return {m.end() - 1 for m in re.finditer(r"(?<=[dt][aeıi])ki|^ki(?=$|l|n|m)", ek)} if "ki" in ek else set()


def _uyum_sinifi(kelime):
    """Ekin biçimini belirleyen ses özellikleri: son ünlünün dar/geniş uyumu, son ses ünlü mü, sert ünsüz mü."""
    son = kelime[-1:].lower()
    return _dar(kelime), _genis(kelime), son in UNLULER, son in _SERT


def ek_okunusa(yazim, okunus, ek):
    """Kesme işaretli ek, okunuşu sözlükten gelen adda: yazılışla okunuşun uyum sınıfı (son ünlü, son ses) aynıysa ek YAZILDIĞI
    gibi kalır (yazan eki zaten doğru uyumlamıştır; "-ki", "-ken" gibi değişmez ünlüler bozulmaz); değilse okunuşa göre
    yeniden uyumlanır ("-ki" yine değişmez). Yalnız ek döner (kesme işaretsiz)."""
    if _uyum_sinifi(yazim) == _uyum_sinifi(okunus):
        return ek
    return ek_uyumla(okunus, ek)[len(okunus):]


def ek_uyumla(kelime, ek):
    """Sözcüğe Türkçe eki ünlü ve ünsüz uyumuyla ekler: ("beş", "i") → "beşi", ("dört", "ü") → "dördü", ("lira", "ye") →
    "liraya", ("dolar", "ye") → "dolara", ("dört", "te") → "dörtte", ("ey pi ay", "yi") → "ey pi ayı". Ek, okunuşu
    değişmiş bir sözcüğe yazılmış olabilir (TL'ye → lira): ünlüler ve kaynaştırma harfi okunuşa göre yeniden seçilir."""
    ek = str(ek or "").lower()
    if not ek:
        return kelime
    son = kelime[-1:].lower()
    sesli_bitti = son in UNLULER
    if not sesli_bitti and len(ek) >= 2 and (ek[0] in "yns" and ek[1] in UNLULER or ek[:3] in ("yla", "yle")):
        ek = ek[1:]                                      # kaynaştırma harfi ünsüzle biten sözcükte düşer ("ile": -la/-le)
    elif sesli_bitti and ek[0] in UNLULER:
        ek = "y" + ek                                    # ünlüyle biten sözcüğe ünlüyle başlayan ek: y girer
    sabit = _degismez_unluler(ek)
    sonuc, onceki = [], kelime
    for i, c in enumerate(ek):
        if i in sabit:
            pass                                         # "-ki" ünlü uyumuna girmez: Ormaks'taki, liradaki (K8)
        elif c in "ıiuü":
            c = _dar(onceki)
        elif c in "ae":
            c = _genis(onceki)
        sonuc.append(c)
        onceki += c
    ek = "".join(sonuc)
    if ek[0] in "dt":                                    # ünsüz benzeşmesi: sert ünsüzden sonra t, değilse d
        ek = ("t" if son in _SERT else "d") + ek[1:]
    elif ek[0] == "c" and son in _SERT:
        ek = "ç" + ek[1:]
    if ek[0] in UNLULER and kelime.endswith("dört"):
        kelime = kelime[:-1] + "d"                       # dört + ünlü → dördü, dördüncü
    return kelime + ek


def sira_oku(n):
    """Sıra sayı: 1 → birinci, 3 → üçüncü, 4 → dördüncü, 6 → altıncı, 10 → onuncu, 100 → yüzüncü."""
    s = sayi_oku(n)
    son = s.split()[-1]
    u = _dar(son)
    return ek_uyumla(s, ("nc" + u) if son[-1] in UNLULER else (u + "nc" + u))


def ondalik_oku(tam, kesir, bucuk=False, yarim=False):
    """Ondalık okunuş: ("3", "5") → "üç virgül beş"; bucuk ve kesir "5" → "üç buçuk"; yarim ve "0,5" → "yarım". Kesrin
    baştaki sıfırları okunur: ("0", "05") → "sıfır virgül sıfır beş"."""
    tam, kesir = str(tam or "0"), str(kesir or "")
    if kesir == "5" and bucuk:
        if not tam.strip("0") and yarim:
            return "yarım"
        return sayi_oku(int(tam)) + " buçuk"
    if not kesir:
        return sayi_oku(int(tam))
    sifir = len(kesir) - len(kesir.lstrip("0"))
    k = ["sıfır"] * sifir + ([sayi_oku(int(kesir))] if kesir.strip("0") else [])
    return sayi_oku(int(tam)) + " virgül " + " ".join(k or ["sıfır"])


def buyuk_bas(s):
    """Türkçe büyük harfle başlatma ("iki" → "İki")."""
    if not s:
        return s
    return ("İ" if s[0] == "i" else "I" if s[0] == "ı" else s[0].upper()) + s[1:]


def kucuk_bas(s):
    """Cümle başındaki sözcüğün cümle içindeki hâli: ilk harf küçük (Türkçe: İ → i, I → ı)."""
    return ("i" if s[0] == "İ" else "ı" if s[0] == "I" else s[0].lower()) + s[1:] if s else s


def ozel_ad_ekli(ad, ek):
    """Cihaz ya da kişi adına kesme işaretiyle ek: ("Ana PC", "de") → "Ana PC'de", ("Ofis 3", "de") → "Ofis 3'te". Ünlüsü olmayan
    son sözcük (PC, TV) harf harf okunur, uyum son harfin adına göredir."""
    son = (str(ad).split() or [""])[-1]
    m = re.search(r"\d{1,6}$", son)
    if m:
        son = sayi_oku(int(m.group()))
    elif son and not any(c in UNLULER for c in son.lower()):
        son = son[-1].lower() + ("a" if son[-1].lower() in "hk" else "e")
    return "%s'%s" % (ad, ek_uyumla(son, ek)[len(son):])


def yer_ekli(yer, hal):
    """Yer adının çekimi (kesme işaretsiz): hal "in" (Salonun, Bahçenin, Mutfağın), "de" (Salonda, Oturma odasında), "i" (Salonu)."""
    k = str(yer).strip().lower()
    unlu, iyelik = k[-1:] in UNLULER, " " in k and k[-2:-1] == "s" and k[-1:] in "ıiuü"      # "Oturma odası": araya n girer
    if hal == "de":
        return yer + ("n" if iyelik else "") + ("t" if k[-1:] in _SERT else "d") + _genis(k)
    if k[-1:] == "k" and k[-2:-1] in UNLULER and sum(c in UNLULER for c in k.split()[-1]) > 1:
        yer = yer[:-1] + "ğ"
    if hal == "in":
        return yer + ("n" if unlu else "") + _dar(k) + "n"
    return yer + ("n" if iyelik else "y" if unlu else "") + _dar(k)


# ---------------------------------------------------------------------------------------------------- okunuş sözlüğü
PANEL_DIZIN = os.path.dirname(os.path.abspath(__file__))
SOZLUK_YOLU = os.path.join(PANEL_DIZIN, "okunus.json")
SOZLUK_OZEL = "/usr/local/lib/maestro/okunus-ozel.json"      # kurulumun kendi adları ve adresleri (depoda durmaz)
SOZLUK_EK = "/etc/maestro/okunus.json"
SOZLUK_ALANLARI = ("kisaltma", "ad", "alan_adi", "ip")
_SOZLUK = {"imza": None, "veri": None}
_EK = r"(?:['’]([A-Za-zÇĞİÖŞÜçğıöşüÂÎÛâîû]{1,12}))?"   # sayıya/ada kesme işaretiyle eklenen ek


def _json_oku(yol):
    try:
        with open(yol, encoding="utf-8") as f:
            j = json.load(f)
        return j if isinstance(j, dict) else {}
    except (OSError, ValueError):
        return {}


def _imza(yol):
    try:
        s = os.stat(yol)
        return (s.st_mtime_ns, s.st_size)
    except OSError:
        return None


def sozluk(yollar=None):
    """Okunuş sözlüğü: depodaki okunus.json + okunus-ozel.json (kurulumun kendi adları) + /etc/maestro/okunus.json (sahibinin eki); aynı
    anahtarda sonraki dosya geçerlidir, "" girdiyi kapatır. Dosyaların değişme anına göre önbellekli. {kisaltma, ad, alan_adi, ip} (str → str) ve derlenmiş kalıplar."""
    yollar = tuple(yollar or (SOZLUK_YOLU, SOZLUK_OZEL, SOZLUK_EK))
    imza = tuple((y, _imza(y)) for y in yollar)
    if _SOZLUK["imza"] == imza and _SOZLUK["veri"] is not None:
        return _SOZLUK["veri"]
    veri = {k: {} for k in SOZLUK_ALANLARI}
    for y in yollar:
        j = _json_oku(y)
        for k in SOZLUK_ALANLARI:
            d = j.get(k)
            if not isinstance(d, dict):
                continue
            for a, b in d.items():
                if isinstance(a, str) and isinstance(b, str) and a.strip() and len(a) <= 80 and len(b) <= 120:
                    if b.strip():
                        veri[k][a.strip()] = b.strip()
                    else:
                        veri[k].pop(a.strip(), None)
    veri["_ad_kucuk"] = {a.lower(): b for a, b in veri["ad"].items()}
    veri["_alan_kucuk"] = {a.lower(): b for a, b in veri["alan_adi"].items()}
    veri["_kisaltma_re"] = re.compile(r"(?<![\w'’.-])(%s)(?![\w-])%s" % (
        "|".join(re.escape(k) for k in sorted(veri["kisaltma"], key=len, reverse=True)), _EK)) if veri["kisaltma"] else None
    veri["_ad_re"] = re.compile(r"(?<![\w'’.-])(%s)(?![\w-])%s" % (
        "|".join(re.escape(k) for k in sorted(veri["ad"], key=len, reverse=True)), _EK), re.I) if veri["ad"] else None
    _SOZLUK.update(imza=imza, veri=veri)
    return veri


# ---------------------------------------------------------------------------------------------------- kural tabloları
AYLAR = ("", "Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık")
BIRIMLER = {
    "TB": "terabayt", "GB": "gigabayt", "MB": "megabayt", "KB": "kilobayt", "kB": "kilobayt", "PB": "petabayt",
    "TiB": "terabayt", "GiB": "gigabayt", "MiB": "megabayt", "KiB": "kilobayt",
    "Gbps": "gigabit", "Mbps": "megabit", "kbps": "kilobit", "Gbit": "gigabit", "Mbit": "megabit",
    "ms": "milisaniye", "µs": "mikrosaniye", "sn": "saniye", "s": "saniye", "dk": "dakika", "sa": "saat",
    "°C": "derece", "°": "derece", "km": "kilometre", "cm": "santimetre", "mm": "milimetre", "m": "metre",
    "kg": "kilogram", "g": "gram", "mg": "miligram", "lt": "litre", "ml": "mililitre",
    "kWh": "kilovat saat", "kW": "kilovat", "W": "vat", "mAh": "miliamper saat",
    "GHz": "gigahertz", "MHz": "megahertz", "kHz": "kilohertz", "Hz": "hertz", "dB": "desibel", "rpm": "devir",
}
PARA = {"₺": ("lira", "kuruş"), "TL": ("lira", "kuruş"), "TRY": ("lira", "kuruş"), "$": ("dolar", "sent"),
        "USD": ("dolar", "sent"), "€": ("euro", "sent"), "EUR": ("euro", "sent"), "£": ("sterlin", "peni"),
        "GBP": ("sterlin", "peni")}
# Noktalı kısaltmalar. Adres kısaltmasından sonraki nokta hiç cümle sonu sayılmaz; genel kısaltmada ardından küçük harf
# gelirse sayılmaz (Akis).
ADRES_KISALTMA = {"Cd": "Caddesi", "Cad": "Caddesi", "Sk": "Sokağı", "Sok": "Sokağı", "Mah": "Mahallesi",
                  "Blv": "Bulvarı", "Apt": "Apartmanı", "Dr": "Doktor", "Prof": "Profesör", "Doç": "Doçent",
                  "Av": "Avukat", "Sn": "Sayın", "Şti": "Şirketi", "Ltd": "Limited"}
GENEL_KISALTMA = {"vb": "ve benzeri", "vs": "vesaire", "örn": "örneğin", "yak": "yaklaşık", "bkz": "bakınız"}
TLD = ("com", "net", "org", "io", "co", "dev", "app", "ai", "tr", "de", "uk", "eu", "info", "me", "tv", "cloud", "xyz",
       "biz", "one", "link", "site", "online", "tech", "gov", "edu", "us", "ca", "nl", "fr", "ru", "gg", "page", "studio",
       "store", "shop", "live", "news", "blog", "email", "digital", "network", "systems", "legal", "law", "group", "media",
       "design", "software", "agency", "ly", "so")
KOMUTLAR = ("sudo", "docker", "docker-compose", "npm", "npx", "yarn", "pnpm", "git", "systemctl", "journalctl", "curl", "wget",
            "ssh", "scp", "rsync", "kubectl", "helm", "pip", "pip3", "python", "python3", "node", "apt", "apt-get", "chmod",
            "chown", "rm", "cp", "mv", "ls", "cat", "grep", "tail", "head", "find", "sed", "awk", "tar", "unzip", "make",
            "cargo", "dotnet", "infisical", "gh", "ffmpeg", "tmux", "crontab", "kill", "pkill", "restic", "rclone", "psql",
            "mysql", "redis-cli", "openssl", "ping", "dig", "nslookup", "traceroute", "ufw", "iptables", "nano", "vim")
# Gizlenen şeyin nerede olduğu ({yer}): turun ekranına göre. EKRANA_BIRAKTIM: yalnız kod/tablo/JSON'dan oluşan, hiç
# söylenmeyen parçalar için turda en çok bir kez söylenen cümle.
YERLER = {"ekran": ("ekranda", "ekrana"), "slack": ("Slack'te", "Slack'e"), "konsol": ("konsolda", "konsola")}
EKRANA_BIRAKTIM = "Ayrıntıyı {yere} bıraktım."
GIZLI_IFADE = "gizli bir değer, sesle söylemiyorum"
GIZLI_TURLER = frozenset({"url", "eposta", "uuid", "hash", "kimlik", "anahtar", "yol", "komut", "kod", "kod_blogu", "json",
                          "tablo", "ip", "iban", "kart", "uzun_sayi"})
BLOK_TURLERI = frozenset({"kod_blogu", "json", "tablo"})   # yalnız bunlardan oluşan parça hiç söylenmez

KOD_ISARET = "\ue010"            # Akis: cümle içindeki ``` bloğunun yeri (hazirla "kod ekranda"ya çevirir)
# Sohbetin gösterim blokları (md.js, 2026-12-10): kaynağı okunmaz, yerine kısa adı söylenir ("şema ekranda"). Çit adı → söz;
# Akis'te her sözün kendi işareti vardır (KOD_ISARET'in yanındaki özel kullanım karakterleri).
GOSTERIM_SOZ = {"mermaid": "şema", "sema": "şema", "diyagram": "şema", "kartlar": "özet kartları", "kart": "özet kartları",
                "cards": "özet kartları", "cubuk": "karşılaştırma grafiği", "cubuklar": "karşılaştırma grafiği",
                "bar": "karşılaştırma grafiği", "bars": "karşılaştırma grafiği", "baglantilar": "bağlantılar",
                "baglanti": "bağlantılar", "links": "bağlantılar", "kaynaklar": "kaynaklar", "kaynak": "kaynaklar",
                "sources": "kaynaklar",
                # 2026-12-14 (etkileşimli sohbet 1. aşama): adım listesi, ilerleme çubukları, durum özeti; yalnız Türkçe adlar
                # (md.js BLOK_ADI ile aynı: İngilizce adlı kod bloğu gösterim sayılmaz)
                "adimlar": "adımlar", "adim": "adımlar", "ilerleme": "ilerleme", "durum": "durum özeti"}
_GOSTERIM_ISARET = {soz: chr(0xE011 + i) for i, soz in enumerate(sorted(set(GOSTERIM_SOZ.values())))}
_BLOK_ISARETLERI = {KOD_ISARET: "kod", **{v: k for k, v in _GOSTERIM_ISARET.items()}}
_NOT_SOZ = {"not": "Not", "note": "Not", "bilgi": "Not", "info": "Not", "uyari": "Uyarı", "warning": "Uyarı", "dikkat": "Uyarı",
            "caution": "Uyarı", "ipucu": "İpucu", "tip": "İpucu", "onemli": "Önemli", "important": "Önemli"}
_CIP_BAG = r"\[[^\]\n]{1,120}\]\(https?://[^\s)]{1,600}\)"
_CIP_RE = re.compile(r"[ \t]*\(\s*%s(?:\s*[,;·]\s*%s)*\s*\)" % (_CIP_BAG, _CIP_BAG))   # (kaynak çipleri): okunmaz
_GORSEL_RE = re.compile(r"!\[([^\]\n]{0,200})\]\([^)\s]{1,3000000}\)")
_NOT_RE = re.compile(r"^([ \t]*>[ \t]?)\[!([^\]\n]{1,20})\][+-]?[ \t]*(.*)$", re.M)

# ---------------------------------------------------------------------------------------------------- ses etiketleri (audio tags)
# Sahibinin kararı (2026-12-11): Maestro'nun konuşma sesi (eleven_v4 / eleven_v4_turbo) duyguyu ElevenLabs ses etiketleriyle
# verir. Kaynak: elevenlabs.io/blog/elevenlabs-audio-tags-list (Eleven v4 Audio Tags list, 2026-11-23 güncel). TEK YER: izin
# listesi buradadır. SES yolunda listedeki etiket (kod ve [[EKRAN]] dışındaki düz metinde) TTS'e AYNEN gider; YAZI yolunda
# (konsol, masa altyazısı, bildirim, Slack, sohbet geçmişi) çıkarılır. Listede olmayan köşeli parantez eskisi gibi işlenir.
# Virgüllü birleşik etiket ([whispering, playful]) her parçası listedeyse geçer. Küçük harf; karşılaştırma büyük/küçük duyarsız.
# 2026-12-11 sınaması (TTS + speech-to-text geri çevirme): v4 ve v4_turbo etiketi sözcük olarak okumadı, ilk ses gecikmesi
# değişmedi. "whisper" ve "short pause" sayfadaki "whispers"/"pause" etiketlerinin doğal dil biçimi (sayfa: etiket listesi
# sabit değildir); sahibinin örneğinde geçer, aynı sınamada okunmadığı doğrulandı.
_ETIKET_DUYGU = ("excited", "playful", "amazed", "powerful", "proud", "optimistic", "startled", "mad", "aggressive", "bitter",
                 "critical", "repelled", "anxious", "stressed", "scared", "threatened", "vulnerable", "confused", "busy", "tired",
                 "bored", "distant", "despair", "let down", "peaceful", "content", "curious", "thoughtful", "trusting",
                 # sayfanın doğal dil örnekleri
                 "jittery", "intrigued", "smug", "puzzled", "disgusted", "frazzled", "hopeful", "nervous", "triumphant",
                 "mischievous", "fearful", "tense", "cautious", "hurried", "impatient")
_ETIKET_SOYLEYIS = ("whispers", "whispering", "whisper", "shouts", "softly", "quietly", "low", "threatening", "hushed",
                    "barely audible", "booming", "disbelief", "slowly", "rushed", "drawn out", "snappy", "speedy", "speeding up",
                    "british accent", "french accent", "australian accent", "irish accent", "pirate voice")
# Anlık olaylar: yalnız yazıldığı yerde olur, sonraki cümleye taşınmaz (Akis).
_ETIKET_TEPKI = ("pause", "long pause", "short pause", "slightly pause", "laughs", "sighs", "gasps", "clears throat", "crying",
                 "starts crying", "gulp", "thunder rumbling", "footsteps", "door creaking", "clapping", "owl hooting",
                 "twig snapping", "many footsteps", "zipper opening", "dog barking")
SES_ETIKETLERI = frozenset(_ETIKET_DUYGU + _ETIKET_SOYLEYIS + _ETIKET_TEPKI)
TEPKI_ETIKETLERI = frozenset(_ETIKET_TEPKI)
# Etiketi destekleyen TTS modelleri (sayfa: "Audio Tags work ... on Eleven v4, Eleven v4 Turbo, and Eleven v3"). Başka model
# seçilirse etiket sese de gitmez (okunmasın diye tamamen silinir).
ETIKETLI_MODELLER = frozenset({"eleven_v4", "eleven_v4_turbo", "eleven_v3"})
_ETIKET_EN_UZUN = 80
_ETIKET_RE = re.compile(r"(?<![\w\]\[!\\])\[([^\[\]\n`]{1,%d})\](?![(\[:])" % _ETIKET_EN_UZUN)
_SATIR_ICI_KOD_RE = re.compile(r"(`+)(?!`).*?(?<!`)\1(?!`)")
_CIT_SATIR_RE = re.compile(r"^[ \t]{0,3}(`{3,}|~{3,})")


def _etiket_parcalari(ic):
    return [" ".join(p.split()).lower() for p in str(ic).split(",")]


def ses_etiketi_mi(ic):
    """Köşeli parantezin içi ("laughs", "whispering, playful") izin listesindeki bir ses etiketi mi."""
    p = _etiket_parcalari(ic)
    return 1 <= len(p) <= 3 and all(x in SES_ETIKETLERI for x in p)


def _tasinan_mi(ic):
    """Etiket sonraki cümlelere taşınan bir ton mu (duygu, söyleyiş; tepki/duraksama/efekt değil)."""
    return ses_etiketi_mi(ic) and not any(x in TEPKI_ETIKETLERI for x in _etiket_parcalari(ic))


def _kodsuz_etiketler(metin):
    """Satır içi kod dışındaki ses etiketleri: [(baş, son, iç)]."""
    kod = [(k.start(), k.end()) for k in _SATIR_ICI_KOD_RE.finditer(metin)]
    return [(e.start(), e.end(), e.group(1)) for e in _ETIKET_RE.finditer(metin)
            if ses_etiketi_mi(e.group(1)) and not any(a <= e.start() < b for a, b in kod)]


_ISARET = ""                 # yazı yolunda silinecek etiketin yeri (boşluk toparlama için)
_KOD_YER_TABAN = 0xE100            # yazı yolunda satır içi kodun geçici yeri (dokunulmaz)


def _duz_satir_sil(satir):
    """Kod olmayan tek satırdan ses etiketlerini çıkarır; satır içi kod (`arr[0]`, `[laughs]`) dokunulmaz."""
    if "[" not in satir:
        return satir
    kodlar = []

    def kod_tut(k):
        kodlar.append(k.group(0))
        return chr(_KOD_YER_TABAN + len(kodlar) - 1)
    s = _SATIR_ICI_KOD_RE.sub(kod_tut, satir) if "`" in satir else satir
    s2 = _ETIKET_RE.sub(lambda e: _ISARET if ses_etiketi_mi(e.group(1)) else e.group(0), s)
    if s2 == s:
        return satir
    s2 = re.sub(r"^([ \t]*)(?:%s[ \t]*)+" % _ISARET, r"\1", s2)                                    # satır başı
    s2 = re.sub(r"[ \t]*(?:%s[ \t]*)+(?=[.,!?…;:)\]}”’»]|$)" % _ISARET, "", s2)                     # noktalama / satır sonu önü
    s2 = re.sub(r"[ \t]*(?:%s[ \t]*)+" % _ISARET, lambda m: " " if re.search(r"[ \t]", m.group(0)) else "", s2)
    if kodlar:
        s2 = re.sub("[%s-%s]" % (chr(_KOD_YER_TABAN), chr(_KOD_YER_TABAN + len(kodlar) - 1)),
                    lambda m: kodlar[ord(m.group(0)) - _KOD_YER_TABAN], s2)
    return s2


class _SatirDurumu:
    """Yazı yolunda satırın türü için durum: ``` / ~~~ çit içi, önceki satır (girintili kod bloğu boş satırdan sonra başlar)."""
    __slots__ = ("cit", "onceki")

    def __init__(self):
        self.cit, self.onceki = None, "bos"

    def tur(self, satir):
        """Satırın türü (durumu DEĞİŞTİRMEZ): "kod" (dokunulmaz) | "metin"."""
        if self.cit is not None or _CIT_SATIR_RE.match(satir):
            return "kod"
        if re.match(r"^(?: {4}|\t)", satir) and self.onceki in ("bos", "girinti"):
            return "kod"
        if satir.lstrip().startswith("|"):
            return "kod"                                 # tablo satırı
        return "metin"

    def ilerle(self, satir):
        c = _CIT_SATIR_RE.match(satir)
        if self.cit is not None:
            if c and c.group(1)[0] == self.cit[0] and len(c.group(1)) >= len(self.cit) and not satir[c.end():].strip():
                self.cit, self.onceki = None, "bos"     # çit kapandı: ardından girintili kod başlayabilir
                return
            self.onceki = "kod"
            return
        if c:
            self.cit, self.onceki = c.group(1), "kod"
            return
        if not satir.strip():
            self.onceki = "bos"
        elif re.match(r"^(?: {4}|\t)", satir) and self.onceki in ("bos", "girinti"):
            self.onceki = "girinti"
        else:
            self.onceki = "metin"


def ses_etiketsiz(metin):
    """YAZI yolu: izin listesindeki ses etiketleri çıkarılır (çevresindeki fazla boşluk toparlanır). ``` / ~~~ kod blokları,
    girintili kod, tablo satırları, `satır içi kod`, markdown bağlantısı ([x](url)), görsel, [!NOT] ve listede olmayan köşeli
    parantez (arr[0], JSON dizisi) DOKUNULMAZ. [[EKRAN]] blokları da aynı kuralla işlenir (içindeki kod ve tablo korunur)."""
    metin = str(metin or "")
    if "[" not in metin:
        return metin
    d, cikti = _SatirDurumu(), []
    for satir in metin.split("\n"):
        cikti.append(satir if d.tur(satir) == "kod" else _duz_satir_sil(satir))
        d.ilerle(satir)
    return "\n".join(cikti)


class YaziSuzgeci:
    """Akışta yazıya giden metinden (konsol deltası, masa altyazısı) ses etiketlerini çıkarır: ekle(parca) -> geçen metin;
    bitir() tutulanı verir. Tamamlanmamış etiket ("[la" + "ughs]"), satır sonundaki etiket (ardından "(" gelirse bağlantıdır),
    kapanmamış satır içi kod ve satır sonu boşluğu bir sonraki parçaya kadar tutulur; böylece verilen metin geri alınmaz."""

    def __init__(self):
        self.d = _SatirDurumu()
        self.satir, self.verilen = "", ""

    def _fark(self, islenmis):
        if islenmis.startswith(self.verilen):
            r = islenmis[len(self.verilen):]
        else:                                            # beklenmez: ortak önekten sonrası
            n = 0
            while n < min(len(islenmis), len(self.verilen)) and islenmis[n] == self.verilen[n]:
                n += 1
            r = islenmis[n:]
        self.verilen = islenmis
        return r

    def _isle(self, satir):
        return satir if self.d.tur(satir) == "kod" else _duz_satir_sil(satir)

    @staticmethod
    def _guvenli(p):
        g = len(p)
        son_kod = max([k.end() for k in _SATIR_ICI_KOD_RE.finditer(p)] or [0])
        j = p.find("`", son_kod)
        if j >= 0:
            g = j
        while g > 0:
            q = p[:g]
            k = q.rfind("[")
            if k >= 0 and "]" not in q[k:] and g - k <= _ETIKET_EN_UZUN + 1:
                g = k
                continue
            e = re.search(r"\[([^\[\]\n]{1,%d})\]$" % _ETIKET_EN_UZUN, q)
            if e and ses_etiketi_mi(e.group(1)):
                g = e.start()
                continue
            r = len(q.rstrip(" \t"))
            if r < g:
                g = r
                continue
            break
        return g

    def ekle(self, parca, son=False):
        self.satir += str(parca or "")
        cikti = []
        while "\n" in self.satir:
            satir, self.satir = self.satir.split("\n", 1)
            cikti.append(self._fark(self._isle(satir)) + "\n")
            self.d.ilerle(satir)
            self.verilen = ""
        if son:
            if self.satir:
                cikti.append(self._fark(self._isle(self.satir)))
            self.satir, self.verilen = "", ""
        elif self.satir:
            if self.d.tur(self.satir) == "kod":
                cikti.append(self._fark(self.satir))
            else:
                g = self._guvenli(self.satir)
                if g:
                    cikti.append(self._fark(_duz_satir_sil(self.satir[:g])))
        return "".join(cikti)

    def bitir(self):
        return self.ekle("", son=True)


# ---------------------------------------------------------------------------------------------------- girdi işaretleri (2026-12-13)
# Panel sahibinin sözünü modele köşeli işaretlerle verir ("[sesli][SENSEI][ayrıntı:konsol] …", "[Slack] …"; panel.py Oturum.gonder).
# 13.12.2026'da Maestro iki sesli yanıtının başına "[sesli]" yazdı (girdinin işaretini taklit etti): işaret konsolda göründü ve sese
# gitti. Yanıt metin bloğunun EN BAŞINDAKİ (baştaki boşluk ve art arda işaretler dahil) işaretler atılır. Küme kapalıdır ve çağırandan
# gelir (panel.py girdi_isaretleri: panelin gerçekten ürettiği işaretler); izin listesindeki ses etiketi ([thoughtful]), harfsiz ya da
# tek harfli içerik ([1], [x]) kümeye hiç girmez. Yanıtın ortasındaki köşeli metne, [[EKRAN]] bloğuna ve koda (girintili kod dahil)
# dokunulmaz. Karşılaştırma büyük/küçük harf duyarsızdır (’ → ').
def _isaret_anahtari(s):
    return str(s or "").replace("’", "'").lower()


def isaret_kumesi(isaretler):
    """Kapalı işaret kümesi (küçük harfli anahtarlar): yalnız tek satırlık "[…]" biçimi; ses etiketi, "[[…" ve en az iki harfli
    olmayan içerik ([1], [x], [ ]) girmez."""
    k = set()
    for x in isaretler or ():
        x = str(x or "").strip()
        ic = x[1:-1].strip()
        if not (x.startswith("[") and x.endswith("]")) or x.startswith("[[") or "\n" in x or "[" in ic or "]" in ic:
            continue
        if len(re.findall(r"[^\W\d_]", ic)) < 2 or ses_etiketi_mi(ic):
            continue
        k.add(_isaret_anahtari(x))
    return frozenset(k)


def _ses_etiketi_oneki(ic):
    """Köşeli parantezin henüz kapanmamış içi ("short pa", "whispering, pla") izin listesindeki bir ses etiketinin başı olabilir mi."""
    p = str(ic).split(",")
    son = p[-1].lstrip().lower()
    return len(p) <= 3 and all(" ".join(x.split()).lower() in SES_ETIKETLERI for x in p[:-1]) and any(e.startswith(son) for e in SES_ETIKETLERI)


def _isaret_boyu(s, j, kume, son):
    """s[j:] bir girdi işaretiyle mi başlıyor → işaretin uzunluğu | 0 (değil) | None (karar için metin bekle; son=False iken).
    Kümedeki "[…]" ancak ardından "(" (bağlantı: [Slack](https://…)), ":" ([Slack]: …) ya da işaret olmayan "[" ([[EKRAN]], [1])
    GELMİYORSA işarettir; "]" metnin sonundaysa son=True'da işarettir. Ardından gelen "[" kümeden GEÇERLİ bir işaretse
    ([sesli][SENSEI] …) ikisi de işarettir: zincir sonuna dek denetlenir. Ardından gelen "[" izin listesindeki bir ses etiketiyse
    ([sesli][thoughtful] …) işaret yine işarettir; ses etiketi kalır. Yarım ses etiketi beklenir; tur / blok sonunda yarımsa işaret değildir."""
    ilk, p = None, j
    while True:
        kalan = s[p:]
        k = kalan.find("]") if kalan.startswith("[") else -2
        if k == -1:                                      # "[ses" + "li] …": işaretin (ya da işaretten sonraki ses etiketinin) kalanı gelecek
            bekle = not son and "\n" not in kalan and (any(x.startswith(_isaret_anahtari(kalan)) for x in kume)
                                                       or (ilk is not None and _ses_etiketi_oneki(kalan[1:])))
            return None if bekle else 0
        if k < 0:
            return 0
        if _isaret_anahtari(kalan[:k + 1]) not in kume:
            return ilk if ilk is not None and ses_etiketi_mi(kalan[1:k]) else 0   # [sesli][thoughtful]: işaret atılır, etiket kalır
        if ilk is None:
            ilk = k + 1
        sonra = kalan[k + 1:k + 2]
        if not sonra:
            return ilk if son else None
        if sonra in "(:":
            return 0
        if sonra != "[":
            return ilk
        p += k + 1


def _bas_isaret_coz(metin, kume, son):
    """Metnin başındaki işaretler → ("bekle", "") daha fazla metin gerekir (son=False iken: başta yalnız boşluk ya da bir işaretin
    öneki var, ya da işaretin ardındaki karakter henüz gelmedi) | ("atildi", işaretlerden sonraki metin; baştaki boşluk atılmış) |
    ("yok", metin aynen)."""
    s = str(metin or "")
    i = len(s) - len(s.lstrip())
    if i == len(s):
        return ("yok", s) if son else ("bekle", "")
    girinti = s[s.rfind("\n", 0, i) + 1:i]
    if "\t" in girinti or len(girinti) >= 4:         # girintili kod bloğu: dokunulmaz
        return ("yok", s)
    j, atildi = i, False
    while True:
        kalan = s[j:]
        if not kalan:
            if not son:
                return ("bekle", "")
            return ("atildi", "") if atildi else ("yok", s)
        n = _isaret_boyu(s, j, kume, son)
        if n is None:
            return ("bekle", "")
        if n:
            j += n
            j += len(s[j:]) - len(s[j:].lstrip())
            atildi = True
            continue
        return ("atildi", kalan) if atildi else ("yok", s)


def girdi_isaretsiz(metin, isaretler):
    """Yanıt metin bloğunun başındaki girdi işaretleri atılır (işaretten sonraki boşluk da); başta işaret yoksa metin aynen döner.
    isaretler: işaret dizgeleri ("[sesli]", "[SENSEI]" …) ya da isaret_kumesi sonucu."""
    kume = isaretler if isinstance(isaretler, frozenset) else isaret_kumesi(isaretler)
    return _bas_isaret_coz(metin, kume, True)[1]


class GirdiIsaretiSuzgeci:
    """Akışta yanıtın başındaki girdi işaretlerini atar (girdi_isaretsiz'in akış biçimi; panel.py: yazı ve ses yolunun ikisinden de
    önce): ekle(parca) -> geçen metin; bitir() tutulanı verir. Blok başında yalnız boşluk ya da bir işaretin öneki ("[ses") varken
    metin tutulur; karar verilince tutulan metin (işaretler atılmış) bir kez verilir, sonrası olduğu gibi akar. yeni_blok(): sonraki
    metin yeni bir yanıt bloğunun başıdır (araç çağrısından sonraki metin); önceki bloğun tutulan kalanı bırakılmaz, sonraki ekle'nin
    başında verilir. sil(metin): aynı kümeyle tek parça metin (sohbet geçmişi, Slack)."""

    def __init__(self, isaretler=()):
        self.kume = isaretler if isinstance(isaretler, frozenset) else isaret_kumesi(isaretler)
        self.tampon, self.gecti, self.kalan = "", False, ""

    def ekle(self, parca):
        once, self.kalan = self.kalan, ""
        if self.gecti:
            return once + str(parca or "")
        self.tampon += str(parca or "")
        durum, metin = _bas_isaret_coz(self.tampon, self.kume, False)
        if durum == "bekle":
            return once
        self.tampon, self.gecti = "", True
        return once + metin

    def bitir(self):
        once, self.kalan = self.kalan, ""
        metin = "" if self.gecti else _bas_isaret_coz(self.tampon, self.kume, True)[1]
        self.tampon, self.gecti = "", True
        return once + metin

    def yeni_blok(self):
        self.kalan = self.bitir()
        self.gecti = False

    def sil(self, metin):
        return _bas_isaret_coz(metin, self.kume, True)[1]


def _duz_ad(s):
    return str(s or "").replace("İ", "i").replace("I", "ı").lower().translate(str.maketrans("çğıöşüâîû", "cgiosuaiu")).strip()


def _blok_sozu(blok):
    """``` bloğunun sesteki adı: gösterim bloğuysa kısa adı ("şema"), değilse "kod". blok: çit işaretli ya da işaretsiz metin."""
    m = re.match(r"\s*(?:`{3,})?[ \t]*([^\s`]*)", str(blok or ""))
    return GOSTERIM_SOZ.get(_duz_ad(m.group(1)) if m else "", "kod")


def _sessiz_blok(blok):
    """Yanıt sonu öneri satırları (md.js `oneri`, 2026-12-14 4. aşama): ne kaynağı ne adı okunur ("kod ekranda" da denmez)."""
    m = re.match(r"\s*(?:`{3,})?[ \t]*([^\s`]*)", str(blok or ""))
    return bool(m) and _duz_ad(m.group(1)) == "oneri"


# Gösterim özeti (2026-12-14; canlı turda durum bloğu "durum özeti ekranda", kart cümlesi "K-1" diye okundu). `durum`, `adimlar` ve
# `ilerleme` bloklarının SAYILARI tek cümleyle söylenir: "13 gecikmiş, 7 kanıtsız, 2 bugün vadeli; ayrıntı ekranda", "5 adımdan 3'ü
# tamam, biri sürüyor; ayrıntı ekranda", "yüzde 60". Sayılan satırlar konsolun çözücüsüyle aynıdır (static/md.js durumCoz: tür başına
# tek satır, en çok 3; adimlarCoz: durum alanı yoksa "bekliyor"; ilerlemeCoz: yüzdesi çözülemeyen satır yok). Etiket ve başlık metni
# KORUNMAZ: sonraki kurallardan (bağlantı, yol, kimlik, sayı) geçer. Hiç satırı çözülemeyen ya da kapanmamış blokta bugünkü davranış
# (yalnız adı: "durum özeti ekranda"). En çok OZET_EN_COK öğe söylenir; "ayrıntı <yer>" sözü AYRINTI_ISARET'ten korunarak girer.
AYRINTI_ISARET = "\ue01f"
_BLOK_ISARETLERI[AYRINTI_ISARET] = "ayrıntı"         # hazirla: "ayrıntı ekranda" (korunur; yer adını alır)
OZET_EN_COK = 4
# Güvenlik gözden geçirmesi (2026-12-14): öğe etiketi, sayı alanı ve iş adı en çok OZET_ALAN_EN_COK karakter (sözcük sınırında kesilir);
# blok başına okunan özet en çok OZET_TOPLAM_EN_COK karakter (sığmayan öğe atılır, "ayrıntı <yer>" eklenir).
OZET_ALAN_EN_COK = 60
OZET_TOPLAM_EN_COK = 300
_DURUM_TUR = {"iyi": "iyi", "saglikli": "iyi", "ok": "iyi", "good": "iyi", "yesil": "iyi", "✅": "iyi", "🟢": "iyi",
              "uyari": "uyari", "warning": "uyari", "warn": "uyari", "dikkat": "uyari", "sari": "uyari", "⚠": "uyari", "🟡": "uyari",
              "kritik": "kritik", "critical": "kritik", "hata": "kritik", "error": "kritik", "kirmizi": "kritik", "❌": "kritik", "🔴": "kritik"}
_DURUM_SOZ = {"iyi": "iyi", "uyari": "uyarı", "kritik": "kritik"}
_ADIM_DURUM = {"tamam": "tamam", "bitti": "tamam", "ok": "tamam", "tamamlandi": "tamam", "done": "tamam", "✓": "tamam", "✔": "tamam",
               "✅": "tamam", "☑": "tamam", "suruyor": "suruyor", "calisiyor": "suruyor", "devam": "suruyor", "devam ediyor": "suruyor",
               "running": "suruyor", "⏳": "suruyor", "▶": "suruyor", "🔄": "suruyor", "bekliyor": "bekliyor", "sirada": "bekliyor",
               "pending": "bekliyor", "○": "bekliyor", "⏸": "bekliyor", "hata": "hata", "basarisiz": "hata", "failed": "hata", "error": "hata",
               "✗": "hata", "✘": "hata", "❌": "hata", "atlandi": "atlandi", "skipped": "atlandi", "⏭": "atlandi"}
_ADIM_SOZ = (("tamam", "tamam"), ("suruyor", "sürüyor"), ("hata", "hatalı"), ("atlandi", "atlandı"), ("bekliyor", "bekliyor"))
_YUZDE_SOZ = {"bitti": 100, "tamam": 100, "tamamlandi": 100, "done": 100, "hata": -1, "basarisiz": -1, "failed": -1, "error": -1}
_DURUM_SINIR = 3                     # md.js SINIR.durum


def _alan_anahtari(s):
    """md.js alanAnahtari: işaretler (* ` _) ve değişke seçici atılır, Türkçe küçük harf, sade harf."""
    return _duz_ad(re.sub(r"[*`_]", "", str(s or ""))).replace("\ufe0f", "")


def _js_sayi(s):
    """md.js sayiCoz: dizgideki ilk sayı ("1.234,5", "0.042", "%12", "420 ms") ya da None."""
    m = re.search(r"[-−]?\d[\d.,]*", str(s or ""))
    if not m:
        return None
    t = m.group(0).replace("−", "-").rstrip(".,")
    if re.fullmatch(r"-?[1-9]\d{0,2}(?:\.\d{3})+(?:,\d+)?", t):
        t = t.replace(".", "").replace(",", ".", 1)
    elif re.fullmatch(r"-?\d{1,3}(?:,\d{3})+(?:\.\d+)?", t):
        t = t.replace(",", "")
    else:
        t = t.replace(",", ".", 1)
    try:
        return float(t)
    except ValueError:
        return None


def _blok_satirlari(govde, adlar):
    """md.js blokSatirlari: `|` içeren satırların alanları; ayraç satırı ve ilk satırdaki alan adları başlığı atlanır, baştaki ve
    sondaki tek `|` ile madde işareti atılır. `|` içermeyen satırlar (bloğun başlığı) sayılmaz."""
    satirlar = []
    for s in (x.strip() for x in str(govde or "").split("\n")):
        if not s or "|" not in s or re.fullmatch(r"[\s|:-]+", s):
            continue
        s = re.sub(r"\s*\|\s*$", "", re.sub(r"^\s*\|\s*", "", s))
        a = [x.strip() for x in re.sub(r"^\s*[-*•]\s+", "", s).split("|")]
        if not satirlar and len(a) == len(adlar) and all(_alan_anahtari(x) == n for x, n in zip(a, adlar)):
            continue
        satirlar.append(a)
    return satirlar


def _yuzde_coz(s):
    """md.js yuzdeCoz: "60" "%60" "3/5" "bitti" "hata" → (yüzde 0-100 | None, durum) ya da None."""
    if s is None:
        return None
    soz = _YUZDE_SOZ.get(_alan_anahtari(s), 0)
    if soz == -1:
        return None, "hata"
    kesir = re.match(r"[^\d]*(\d[\d.,]*)\s*/\s*(\d[\d.,]*)", str(s))
    if soz == 100:
        n = 100.0
    elif kesir:
        pay, payda = _js_sayi(kesir.group(1)), _js_sayi(kesir.group(2))
        n = pay / payda * 100 if pay is not None and payda and payda > 0 else None
    else:
        n = _js_sayi(s)
    if n is None:
        return None
    y = 100 if n >= 100 else 0 if n <= 0 else min(99, max(1, int(n)))
    return y, "tamam" if n >= 100 else "bekliyor" if n <= 0 else "suruyor"


def _ozet_alani(s):
    """Etiket / sayı alanı / iş adı: boşluklar tekleşir; OZET_ALAN_EN_COK'u aşan metin sözcük sınırında kesilir."""
    s = " ".join(str(s or "").split())
    if len(s) <= OZET_ALAN_EN_COK:
        return s
    k = s.rfind(" ", 0, OZET_ALAN_EN_COK + 1)
    return s[:k if k > 0 else OZET_ALAN_EN_COK].rstrip(" ,;:-")


def _ozet_birlestir(ogeler, ayrinti):
    """En çok OZET_EN_COK öğe, toplam en çok OZET_TOPLAM_EN_COK karakter (ilk öğe her zaman); dışarıda kalan varsa "ayrıntı"."""
    secilen = []
    for o in ogeler[:OZET_EN_COK]:
        if secilen and len(", ".join(secilen + [o])) > OZET_TOPLAM_EN_COK:
            break
        secilen.append(o)
    return ", ".join(secilen), ayrinti or len(secilen) < len(ogeler)


def gosterim_ozeti(blok):
    """`durum` / `adimlar` / `ilerleme` bloğunun sesteki özeti: (cümle, "ayrıntı <yer>" eklensin mi) ya da None (başka blok ya da
    hiç satırı çözülemedi: bugünkü davranış). blok: çit işaretli ya da işaretsiz kapanmış blok metni. Sayılar rakamla kalır (sonraki
    sayı kuralı okur; "3'si" → "üçü")."""
    s = re.sub(r"`{3,}\s*$", "", re.sub(r"^\s*`{3,}", "", str(blok or "")))
    ilk, _, govde = s.partition("\n")
    tur = GOSTERIM_SOZ.get(_duz_ad((ilk.split() or [""])[0]))
    if tur == "durum özeti":
        ogeler = []
        for a in _blok_satirlari(govde, ("tur", "sayi", "etiket")):
            t = _DURUM_TUR.get(_alan_anahtari(a[0]), "")
            if not t or any(x == t for x, _ in ogeler) or len(a) < 2 or _js_sayi(a[1]) is None:
                continue
            ogeler.append((t, "%s %s" % (_ozet_alani(a[1]), _ozet_alani(", ".join(x for x in a[2:] if x)) or _DURUM_SOZ[t])))
        if not ogeler:
            return None
        return _ozet_birlestir([o for _, o in ogeler[:_DURUM_SINIR]], True)
    if tur == "adımlar":
        say = collections.Counter()
        for a in _blok_satirlari(govde, ("durum", "baslik", "sonuc")):
            d = _ADIM_DURUM.get(_alan_anahtari(a[0]), "")
            if (a[1] if len(a) > 1 else "") if d else a[0]:
                say[d or "bekliyor"] += 1
        n = sum(say.values())
        if not n:
            return None
        parca = [(say[k], soz) for k, soz in _ADIM_SOZ if say[k]]
        if n == 1:
            return "1 adım %s" % parca[0][1], True
        if len(parca) == 1:
            return "%d adımın hepsi %s" % (n, parca[0][1]), True
        parca = [p for p in parca if p[1] != "bekliyor"]     # bekleyenler toplamdan anlaşılır: "5 adımdan 3'ü tamam, biri sürüyor"
        return "%d adımdan %s" % (n, ", ".join("%d'si %s" % p for p in parca[:OZET_EN_COK])), True
    if tur == "ilerleme":
        ogeler = []
        for a in _blok_satirlari(govde, ("ad", "is", "yuzde")):
            y = _yuzde_coz(a[2] if len(a) >= 3 else a[1] if len(a) == 2 else None)
            if a[0] and y:
                ogeler.append((_ozet_alani(a[1] if len(a) >= 3 and a[1] else a[0]), "hata" if y[1] == "hata" else "bitti" if y[0] == 100
                               else "yüzde %d" % y[0]))
        if not ogeler:
            return None
        if len(ogeler) == 1:
            return ogeler[0][1], False
        return _ozet_birlestir(["%s %s" % o for o in ogeler], False)
    return None


def _ozet_sozu(ozet):
    """Özetin metne giren hâli: cümle + (gerekiyorsa) "; ayrıntı <yer>" işareti."""
    return " %s%s " % (ozet[0], ("; " + AYRINTI_ISARET) if ozet[1] else "")


# Kart ve görev kimliği (maestro-kart "K-12", panelin görev kaydı "G-3"): YALNIZ bağlamı kimlik olduğunu söylüyorsa sesle okunmaz
# (güvenlik gözden geçirmesi: "G-20 zirvesinde", "K-9 köpek birimi", "G-7 ülkeleri" okunmaya devam eder). Bağlam: (a) "kart" / "görev"
# sözcüğünün hemen yanında ("kart K-3", "K-3 kartından", "G-12 görevini"); (b) parantez ya da ters tırnak içinde ("(K-1)", "`K-4`");
# (c) "[kart K-n]", "(kart K-n)" ve "gorev://G-n" biçimleri (bütünüyle gider). Yalnız büyük K / G, tire ve sıfırla başlamayan sayı
# (ekart.KIMLIK_RE); kesmeli ek de gider.
_KIMLIK = r"[KG]-[1-9][0-9]{0,8}"
_KART_SOZ = r"(?:[Kk]art|KART|[Gg][öo]rev|G[ÖO]REV)[A-Za-zÇĞİÖŞÜçğıöşüÂÎÛâîû]*"
_KART_KAP_RE = re.compile(r"[(\[][ \t]*(?:%s[ \t]+)?%s[ \t]*[)\]]|(?<![\w/])[Gg][öo]rev://G-[1-9][0-9]{0,8}(?![\w-])" % (_KART_SOZ, _KIMLIK))
_KART_KIMLIK_RE = re.compile(r"(?<![\w`-])(`?)%s\1(?:['’][A-Za-zÇĞİÖŞÜçğıöşüÂÎÛâîû]{1,12})?(?![\w`-])" % _KIMLIK)
_KART_ONCE_RE = re.compile(r"(?<!\w)%s[ \t:]*$" % _KART_SOZ)
_KART_SONRA_RE = re.compile(r"[ \t]+%s(?!\w)" % _KART_SOZ)


def _kart_kimligi_sil(metin, is_):
    """Bağlamı kimlik olduğunu söyleyen K-n / G-n silinir (isabet "kart_kimligi"); öteki K-n / G-n olduğu gibi kalır."""
    def kap(m):
        is_.isabet["kart_kimligi"] += 1
        return ""

    def sil(m):
        s, a, b = m.string, m.start(), m.end()
        bas = s.rfind("\n", 0, a) + 1
        son = s.find("\n", b)
        sol, sag = s[bas:a], s[b:son if son >= 0 else len(s)]
        kapanis = sag.find(")")
        parantez = sol.rfind("(") > sol.rfind(")") and kapanis >= 0 and not 0 <= sag.find("(") < kapanis
        if m.group(1) or parantez or _KART_ONCE_RE.search(sol[-40:]) or _KART_SONRA_RE.match(sag):
            is_.isabet["kart_kimligi"] += 1
            return ""
        return m.group(0)
    return _KART_KIMLIK_RE.sub(sil, _KART_KAP_RE.sub(kap, metin))
_KORU_TABAN = 0xF0000            # korunan okunuş: tek özel kullanım karakteri chr(_KORU_TABAN + sıra); rakam içermez
_KORU_RE = re.compile("[\U000F0000-\U000FFFFD]")
EKRAN_AC, EKRAN_KAPA = "[[EKRAN]]", "[[/EKRAN]]"
_EKRAN_RE = re.compile(r"\[\[\s*EKRAN\s*\]\](.*?)(?:\[\[\s*/\s*EKRAN\s*\]\]|$)", re.S | re.I)
_EKRAN_ETIKET_RE = re.compile(r"\[\[\s*/?\s*EKRAN\s*\]\]", re.I)
_HARF = "A-Za-zÇĞİÖŞÜçğıöşüÂÎÛâîû"
_SAYI = r"\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+(?:[.,]\d+)?"
# Modelin KENDİ yazdığı yer sözü (2026-12-01): ayrıntı Slack'e ya da konsola giderken "ekrana yazdım" denmesin. Yalnız teslim
# fiiliyle gelen "ekrana" ("ekrana yazdım / gönderdim / bıraktım", araya en çok iki sözcük) ve yan cümle sonundaki "ekranda"
# ("Ayrıntı ekranda.") yerin adını alır. "ekranına", "ekrandaki", "Ekrana getirdim" (maestro-goster penceresi), "ekranda film
# oynuyor" dokunulmaz. Süzgecin kendi koyduğu "ekranda" zaten turun yeriyle yazılır (_Is.yer).
_YER_DATIF_RE = re.compile(r"(?<![\w'’])([Ee])krana((?:\s+[%s]+){0,2}?\s+(?:yaz|gönder|bırak|koy|ilet|ekle|aktar|yolla|at)[%s]*)"
                           % (_HARF, _HARF))
_YER_BULUNMA_RE = re.compile(r"(?<![\w'’])([Ee])kranda(?=[ \t]*(?:[.!?…,;:\n]|$))")


class Sonuc:
    __slots__ = ("metin", "isabet", "gizlenen", "tamamen_gizli")

    def __init__(self, metin, isabet, gizlenen, tamamen_gizli):
        self.metin, self.isabet, self.gizlenen, self.tamamen_gizli = metin, isabet, gizlenen, tamamen_gizli

    def __repr__(self):
        return "Sonuc(%r, %r, gizli=%s)" % (self.metin, dict(self.isabet), self.tamamen_gizli)


class _Is:
    """Tek hazırlama işinin durumu: korunan okunuşlar, isabet sayaçları, gizlenenler."""

    def __init__(self, kip, yer, bugun, s):
        self.kip, self.bugun, self.s = kip, bugun, s
        self.yer_ad = yer if yer in YERLER else "ekran"
        self.yer, self.yere = YERLER[self.yer_ad]
        self.koru, self.gizlenen, self.blok_tur = [], [], []
        self.isabet = collections.Counter()

    def k(self, metin, tur, ham=None):
        """Okunuşu koru (sonraki kurallar ona dokunmaz) ve isabeti say; gizlenen türde ham değeri (anahtar maskeli) yaz."""
        self.isabet[tur] += 1
        if tur in GIZLI_TURLER and ham is not None:
            self.gizlenen.append((tur, "•••" + str(ham)[-4:] if tur == "anahtar" else str(ham)))
        if tur in BLOK_TURLERI:
            self.blok_tur.append(tur)
        self.koru.append((metin, tur))
        return chr(_KORU_TABAN + len(self.koru) - 1)


# ---------------------------------------------------------------------------------------------------- yardımcı okunuşlar
def _sayi_coz(s):
    """Sayı dizgisi → (tam, kesir). Türkçe yazım: nokta binlik (1.234), virgül ondalık (3,5); tek ya da iki haneli nokta
    kesri ondalıktır (3.5, 2.50)."""
    s = s.strip()
    if re.fullmatch(r"\d{1,3}(?:\.\d{3})+(?:,\d+)?", s) and not s.startswith("0"):
        tam, _, kesir = s.partition(",")
        return tam.replace(".", ""), kesir
    m = re.fullmatch(r"(\d+)[.,](\d+)", s)
    if m:
        return m.group(1), m.group(2)
    return s, ""


def _sayi_metni(s, bucuk=False, yarim=False):
    tam, kesir = _sayi_coz(s)
    return ondalik_oku(tam, kesir, bucuk=bucuk, yarim=yarim)


def _son_ekle(metin, ek):
    """Okunuşun son sözcüğüne eki uyumla ekler ("on dört otuz" + "da" → "on dört otuzda")."""
    if not ek:
        return metin
    bas, _, son = metin.rpartition(" ")
    return (bas + " " if bas else "") + ek_uyumla(son, ek)


def alan_adi_oku(host, sz=None):
    """Alan adının okunuşu: sözlükte (tam ya da sonek) varsa o; yoksa "www" atılır, etiketler " nokta " ile ve sözlükteki
    adlarla okunur. Uzun adın yalnız son iki (com.tr gibi uzantıda üç) etiketi okunur."""
    sz = sz or sozluk()
    h = host.lower().strip(".")
    if h.startswith("www."):
        h = h[4:]
    if h in sz["_alan_kucuk"]:
        return sz["_alan_kucuk"][h]
    etiket = h.split(".")
    for i in range(1, len(etiket) - 1):
        if ".".join(etiket[i:]) in sz["_alan_kucuk"]:
            return sz["_alan_kucuk"][".".join(etiket[i:])]
    if len(h) > 28 or len(etiket) > 3:
        n = 3 if len(etiket) >= 3 and etiket[-2] in ("com", "net", "org", "gov", "edu", "co", "gen", "bel", "k12", "av") else 2
        etiket = etiket[-n:]
    parca = []
    for e in etiket:
        if e.isdigit():
            parca.append(sayi_oku(int(e)))
            continue
        o = sz["kisaltma"].get(e) or sz["_ad_kucuk"].get(e.lower())
        parca.append(o if o and " nokta " not in o else e.replace("-", " tire "))
    return " nokta ".join(parca)


def _eposta_oku(adres, sz):
    yerel, _, alan = adres.partition("@")
    y = re.sub(r"\d+", lambda m: " %s " % (sayi_oku(int(m.group())) if len(m.group()) <= 4 else rakam_oku(m.group())), yerel)
    y = y.replace(".", " nokta ").replace("_", " alt çizgi ").replace("-", " tire ").replace("+", " artı ")
    return "%s, et, %s" % (" ".join(y.split()), alan_adi_oku(alan, sz))


def _saat_metni(sa, dk):
    s, dk = sayi_oku(int(sa)), int(dk)
    if dk == 0:
        return s
    return s + " " + ("sıfır " + sayi_oku(dk) if dk < 10 else sayi_oku(dk))


def _tarih_metni(yil, ay, gun, bugun=None):
    try:
        d = datetime.date(int(yil), int(ay), int(gun))
    except (ValueError, TypeError):
        return None
    if isinstance(bugun, datetime.date):
        fark = (d - bugun).days
        if fark in (-1, 0, 1):
            return ("dün", "bugün", "yarın")[fark + 1]
    return "%s %s %s" % (sayi_oku(d.day), AYLAR[d.month], sayi_oku(d.year))


# ---------------------------------------------------------------------------------------------------- kalıplar
_URL_RE = re.compile(r"(?:\b(?:https?|ftp|wss?)://|\bwww\.)[^\s<>\"'`)\]]+", re.I)
_ALAN_RE = re.compile(r"(?<![@\w/.\-])((?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+(?:%s))(?::(\d{2,5}))?(/[^\s<>\"'`)\]]*)?(?![\w-])"
                      % "|".join(sorted(TLD, key=len, reverse=True)), re.I)
_EPOSTA_RE = re.compile(r"(?<![\w.+-])[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+(?![\w-])")
_UUID_RE = re.compile(r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b")
_ANAHTAR_RE = re.compile(r"(?<![\w-])(?:sk-[A-Za-z0-9_-]{8,}|sk_(?:live|test)_[A-Za-z0-9]{8,}|pk_(?:live|test)_[A-Za-z0-9]{8,}|"
                         r"gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|xox[abposr]-[A-Za-z0-9-]{10,}|xapp-[A-Za-z0-9-]{10,}|"
                         r"AKIA[0-9A-Z]{16}|AIza[0-9A-Za-z_-]{30,}|eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}(?:\.[A-Za-z0-9_-]+)?)")
_HASH_RE = re.compile(r"(?<![\w-])(?:[0-9a-fA-F]{16,}|(?=[0-9a-f]*\d)(?=[0-9a-f]*[a-f])[0-9a-f]{7,15})(?![\w-])")
_KIMLIK_RE = re.compile(r"(?<![\w.-])(?=[A-Za-z0-9_-]*\d)(?=[A-Za-z0-9_-]*[A-Za-z])[A-Za-z0-9][A-Za-z0-9_-]{11,}(?![\w-])")
_IBAN_RE = re.compile(r"\b[A-Z]{2}\d{2}(?:[ ]?[A-Z0-9]{4}){3,7}(?:[ ]?[A-Z0-9]{1,4})?\b")
_KART_RE = re.compile(r"(?<![\d.,])\d{4}(?:[ -]\d{4}){3}(?!\d)")
_YOL_WIN_RE = re.compile(r"(?<!\w)[A-Za-z]:\\(?:[^\\\s\"'’`<>|]+\\)*[^\\\s\"'’`<>|.,;:!?)]*(?:\.[^\\\s\"'’`<>|.,;:!?)]+)?" + _EK)
_YOL_UNIX_RE = re.compile(r"(?:(?<![\w:/.\-])(?:~|\.{1,2})?(?:/[\w@+\-]+(?:\.[\w@+\-]+)*){2,}/?|(?<![\w/])~(?:/[\w@+\-]+(?:\.[\w@+\-]+)*)+/?)" + _EK)
_KOMUT_RE = re.compile(r"(?:^|(?<=[\s:(\"']))(?:\$\s+)?(?:sudo\s+)?(?:%s|maestro-[\w-]+)(?=\s)"
                       r"(?:\s+(?!--?[A-Za-z])[^\s]+){0,8}?\s+--?[A-Za-z][\w-]*(?:[^\n.;,!?]|\.(?=\S))*"
                       % "|".join(re.escape(k) for k in sorted(KOMUTLAR, key=len, reverse=True)), re.M)
_SUDO_RE = re.compile(r"(?:^|(?<=[\s:(\"']))(?:\$\s+)?sudo\s+[^\n.;,!?]+", re.M)
_ISTEM_RE = re.compile(r"^[ \t]*\$[ \t]+\S[^\n]*", re.M)
# 2026-12-02 ikinci sınama (Y6): "Pi 192.0.2.5 adresinde" sese "Pi adres ekranda adresinde" gidiyordu: ardından gelen
# "adres…" sözcüğü de alınır ("Pi ekrandaki adresinde").
_IP_RE = re.compile(r"(?<![\d.])(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})(?::(\d{1,5}))?(?![\d.]\d|\d)(?:\s+(?P<adres>[Aa]dres\w*))?")
# IP bloğu (2026-12-02 sınaması K7: "192.0.2.x bloğunda değil, 203.0.113.x bloğunda" sese "yüz doksan iki nokta sıfır
# nokta iki.x" diye, "192.0.2.0/24" "adres ekranda/yirmi dört" diye gidiyordu): CIDR ve joker son bölüm (.x, .*, .0/24)
# tek parça; sayılarla okunmaz, yerinde (ekranda) denir.
_IP_BLOK_RE = re.compile(r"(?<![\d.])(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(?:(\d{1,3})/(\d{1,2})|[xX*]{1,3})(?![\w.]\w|\w)"
                         r"(?:\s+(?P<blok>(?:blo[gğk]|aral[ıi][gğk]|a[gğ][ıi]?)\w*))?")
_ADRES_ONCE_RE = re.compile(r"(?:\badres(?:i|im|in|imiz|leri)?|\bIP)\s*[:=]?\s*$", re.I)
_PORT_RE = re.compile(r"(?:^|(?<=\s)|(?<=\())(?:port\s*)?:(\d{2,5})\b(?!\s*[:.]\d)", re.I)
_TEL_RE = re.compile(r"(?<![\d+])(\+90[\s-]?|0)?\(?([2-5]\d{2})\)?[\s-](\d{3})[\s-]?(\d{2})[\s-]?(\d{2})(?!\d)|"
                     r"(?<![\d+])(\+90|0)([2-5]\d{2})(\d{3})(\d{2})(\d{2})(?!\d)")
_UZUN_RE = re.compile(r"(?<![\d.,\w])\d{10,}(?![\d\w])")
_ISO_RE = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})(?:[T ](\d{2}):(\d{2})(?::(\d{2})(?:\.\d+)?)?(?:Z|[+-]\d{2}:?\d{2})?)?(?![\d:])" + _EK)
_TARIH_RE = re.compile(r"(?<![\d.:])(\d{1,2})[./](\d{1,2})[./](\d{4}|\d{2})(?![\d.]\d|\d)" + _EK)
_SAAT_RE = re.compile(r"(?<![\d:.,])([01]?\d|2[0-3]):([0-5]\d)(?::([0-5]\d))?(?![\d:])" + _EK)
_SAAT_NOKTA_RE = re.compile(r"(?:(?<=saat )|(?<=Saat ))([01]?\d|2[0-3])\.([0-5]\d)(?!\d)" + _EK + r"|"
                            r"(?<![\d.,])([01]?\d|2[0-3])\.([0-5]\d)['’]((?:d|t)[ae])\b")
_SURUM_RE = re.compile(r"(?:(?<![\w.])[vV]|(?<=sürüm )|(?<=sürümü )|(?<=versiyon )|(?<=version )|(?<=Sürüm )|(?<=Versiyon ))"
                       r"(\d+(?:\.\d+){1,3})(?![\d.]\d)" + _EK + r"|(?<![\w.])(\d+\.\d+\.\d+(?:\.\d+)?)(?![\d.]\d)" + _EK)
_PARA_ON_RE = re.compile(r"([₺$€£])\s?(" + _SAYI + r")" + _EK)
_PARA_SON_RE = re.compile(r"(?<![\w.,])(" + _SAYI + r")\s?(₺|TL|TRY|USD|EUR|GBP|\$|€|£)(?![\w])" + _EK)
_YUZDE_RE = re.compile(r"%\s?(" + _SAYI + r")" + _EK + r"|(?<![\w.,])(" + _SAYI + r")\s?%" + _EK)
_BIRIM_RE = re.compile(r"(?<![\w.,])(" + _SAYI + r")\s?(%s)(/sn?|/sa)?(?![\wµ°])" %
                       "|".join(re.escape(b) for b in sorted(BIRIMLER, key=len, reverse=True)) + _EK)
_BIRIM_KUCUK_RE = re.compile(r"(?<![\w.,])(" + _SAYI + r")\s?([tTgGmMkK][bB])(?!\w)" + _EK)
_ARALIK_RE = re.compile(r"(?<![\w.,\-])(\d{1,6})\s?[-–]\s?(\d{1,6})(?![\w.,\-])")
_SIRA_RE = re.compile(r"(?<![\w.,])(\d{1,4})\.(?=\s+[a-zçğıöşü])")
_SIRA_EK_RE = re.compile(r"(?<![\w.,])(\d{1,6})['’](?:inci|ıncı|uncu|üncü|nci|ncı|ncu|ncü)\b")
_SAYI_RE = re.compile(r"(?<![\w.,\-])([-−])?(" + _SAYI + r")(?!\w)(?![.,]\d)" + _EK)
_YAKLASIK_RE = re.compile(r"(?:^|(?<=\s))[~≈]\s?(?=\d)")
_ARTI_RE = re.compile(r"(?<=\d)\s?\+\s?(?=\d)")
_ADRES_NO_RE = re.compile(r"\b(No|Kat|Daire)\s?:\s?(\d+)")
_KISALTMA_NOKTA_RE = re.compile(r"(?<![\w.])(%s)\." % "|".join(sorted(list(ADRES_KISALTMA) + list(GENEL_KISALTMA), key=len, reverse=True)))
_LISTE_SATIR_RE = re.compile(r"^\s*(?:[-*•▪◦]|\d{1,2}[.)])\s+(.+?)\s*$")
_TABLO_AYRAC_RE = re.compile(r"^\s*\|?\s*:?-{3,}:?\s*(?:\|\s*:?-{3,}:?\s*)*\|?\s*$")
_EMOJI_RE = re.compile("[\U0001F000-\U0001FAFF\U0001F1E6-\U0001F1FF\u2600-\u27BF\u2B00-\u2BFF\u2300-\u23FF\uFE0F\u200D\u20E3"
                       "\u2122\u00A9\u00AE]")
_OK_RE = re.compile(r"\s*(?:→|⇒|⟶|->|=>)\s*")
_YINELEME_RE = re.compile(r"\b((?:[Kk]omut|[Kk]od|[Aa]dres|[Vv]eri|[Tt]ablo|[Yy]aklaşık|IBAN|[Kk]imli[kğ]\w*))\s+(?i:\1)\b")


# ---------------------------------------------------------------------------------------------------- kurallar
def _ad_mi(icerik):
    """Satır içi kod bir ad mı (`Portainer`, `maestro-hafiza`): öyleyse kendisi okunur."""
    c = icerik.strip()
    if not re.fullmatch(r"[%s0-9][%s0-9 '’-]{0,40}" % (_HARF, _HARF), c):
        return False
    s = c.split()
    return len(s) <= 3 and not re.search(r"\d{3,}", c) and not any(x.startswith("-") for x in s) \
        and not (len(s) > 1 and (s[0] in KOMUTLAR or s[0].startswith("maestro-")))


def _json_say(metin):
    try:
        j = json.loads(metin)
    except ValueError:
        return None
    if isinstance(j, list):
        return len(j)
    if isinstance(j, dict):
        for k in ("count", "total", "sayi", "adet", "toplam", "n"):
            if isinstance(j.get(k), int) and not isinstance(j.get(k), bool):
                return j[k]
        for v in j.values():
            if isinstance(v, list):
                return len(v)
        return -1
    return None


def _json_bloklari(metin):
    """Metindeki JSON nesne/dizileri (dengeli parantez; içinde "anahtar": ya da birden çok öğe): [(baş, son, sayı)]."""
    sonuc, i = [], 0
    while True:
        m = re.search(r"[{\[]", metin[i:])
        if not m:
            return sonuc
        bas = i + m.start()
        ac = metin[bas]
        kapa = "}" if ac == "{" else "]"
        derin, j, tirnak = 0, bas, False
        while j < len(metin):
            c = metin[j]
            if tirnak:
                if c == "\\":
                    j += 1
                elif c == '"':
                    tirnak = False
            elif c == '"':
                tirnak = True
            elif c in "{[":
                derin += 1
            elif c in "}]":
                derin -= 1
                if derin == 0:
                    break
            j += 1
        if j >= len(metin) or metin[j] != kapa:
            i = bas + 1
            continue
        parca = metin[bas:j + 1]
        if re.search(r'"[^"\n]{1,60}"\s*:', parca) or (ac == "[" and re.match(r"\[\s*[{\"]", parca) and "," in parca):
            sonuc.append((bas, j + 1, _json_say(parca)))
        i = j + 1


def _tablolari_cevir(metin, is_):
    satirlar = metin.split("\n")
    cikti, i = [], 0
    while i < len(satirlar):
        if satirlar[i].count("|") >= 2:
            j = i
            while j < len(satirlar) and satirlar[j].count("|") >= 2:
                j += 1
            blok = satirlar[i:j]
            ayrac = sum(1 for s in blok if _TABLO_AYRAC_RE.match(s))
            if ayrac or len(blok) >= 2:
                n = len(blok) - ayrac - (1 if ayrac else 0)
                ifade = ("%s satırlık tablo %s" % (sayi_oku(n), is_.yer)) if n > 0 else "tablo %s" % is_.yer
                cikti.append(is_.k(ifade, "tablo", "\n".join(blok)) + ".")
                i = j
                continue
        cikti.append(satirlar[i])
        i += 1
    return "\n".join(cikti)


def _listeyi_cevir(metin, is_):
    """Madde işaretli / numaralı satırlar (en az iki) → "İki şey var: a ve b." (beşten çoksa ilk üçü, tamamı ekranda)."""
    satirlar = metin.split("\n")
    cikti, i = [], 0
    while i < len(satirlar):
        if not _LISTE_SATIR_RE.match(satirlar[i]):
            cikti.append(satirlar[i])
            i += 1
            continue
        ogeler = []
        while i < len(satirlar):
            m = _LISTE_SATIR_RE.match(satirlar[i])
            if not m:
                break
            ogeler.append(m.group(1).strip().rstrip(".;,"))
            i += 1
        if len(ogeler) < 2:
            cikti.append(ogeler[0] + ".")
            continue
        is_.isabet["liste"] += 1
        onceki = next((x for x in reversed(cikti) if x.strip()), "")
        iki_nokta = onceki.rstrip().endswith(":")
        n = len(ogeler)
        if n > 5:
            giris = "ilk üçü " if iki_nokta else "%s madde var; ilk üçü: " % buyuk_bas(sayi_oku(n))
            cikti.append(giris + ", ".join(ogeler[:2]) + " ve " + ogeler[2] + ". Tamamı %s." % is_.yer)
        else:
            giris = "" if iki_nokta else "%s şey var: " % buyuk_bas(sayi_oku(n))
            cikti.append(giris + ", ".join(ogeler[:-1]) + " ve " + ogeler[-1] + ".")
    return "\n".join(cikti)


def _url_ifadesi(url, is_):
    u = re.sub(r"^(?:https?|ftp|wss?)://", "", url, flags=re.I)
    host, _, yol = u.partition("/")
    host = host.split("@")[-1]
    host, _, port = host.partition(":")
    ad = alan_adi_oku(host, is_.s) if host else "bir"
    yol = yol.split("#")[0]
    if yol.strip("/") or "?" in u:
        return "%s bağlantısı %s" % (ad, is_.yer)
    if port.isdigit():
        return "%s, %s numaralı port" % (ad, sayi_oku(int(port)))
    return ad


def _kuyruk_ayir(s, karakterler=".,;:!?'’"):
    kalan = ""
    while s and s[-1] in karakterler:
        kalan, s = s[-1] + kalan, s[:-1]
    return s, kalan


def _kural_url(metin, is_):
    def url(m):
        u, kalan = _kuyruk_ayir(m.group(0))
        while u.endswith(")") and u.count("(") < u.count(")"):
            u, kalan = u[:-1], ")" + kalan
        return is_.k(_url_ifadesi(u, is_), "url", u) + kalan
    metin = _URL_RE.sub(url, metin)

    def alan(m):
        host, port, yol = m.group(1), m.group(2), m.group(3) or ""
        yol, kalan = _kuyruk_ayir(yol, ".,;:!?")
        if yol.strip("/"):                               # F3: yalnız alan adı söylenir, yol ekrana kalır
            return is_.k(alan_adi_oku(host, is_.s), "url", host + yol) + kalan
        if port:
            return is_.k("%s, %s numaralı port" % (alan_adi_oku(host, is_.s), sayi_oku(int(port))), "alan_adi") + kalan
        return is_.k(alan_adi_oku(host, is_.s), "alan_adi") + kalan
    return _ALAN_RE.sub(alan, metin)


def _kural_eposta(metin, is_):
    def degis(m):
        a = m.group(0)
        yerel, _, alan = a.partition("@")
        if is_.kip == "kart" or (len(yerel) <= 12 and len(alan) <= 20 and alan.count(".") <= 2):
            return is_.k(_eposta_oku(a, is_.s), "eposta_okundu")
        return is_.k("e-posta adresi %s" % is_.yer, "eposta", a)
    return _EPOSTA_RE.sub(degis, metin)


def _kural_kimlik(metin, is_):
    metin = _ANAHTAR_RE.sub(lambda m: is_.k(GIZLI_IFADE, "anahtar", m.group(0)), metin)
    metin = _UUID_RE.sub(lambda m: is_.k(is_.yer, "uuid", m.group(0)), metin)

    def iban(m):
        duz = re.sub(r"\s", "", m.group(0))
        if not re.search(r"\d{6,}", duz):
            return m.group(0)
        return is_.k("%s, son dört hanesi %s" % (is_.yer, rakam_oku(duz[-4:])), "iban", m.group(0))
    metin = _IBAN_RE.sub(iban, metin)
    metin = _KART_RE.sub(lambda m: is_.k("%s, son dört hanesi %s" % (is_.yer, rakam_oku(m.group(0)[-4:])),
                                         "kart", m.group(0)), metin)
    metin = _HASH_RE.sub(lambda m: m.group(0) if m.group(0).isdigit() else is_.k(is_.yer, "hash", m.group(0)), metin)

    def kimlik(m):
        x = m.group(0)
        rakam = sum(c.isdigit() for c in x)
        if rakam < 3 or rakam / len(x) < 0.2:
            return x                                     # eleven_v4_turbo gibi adlar kimlik değildir
        if len(x) >= 32 and re.search(r"[a-z]", x) and re.search(r"[A-Z]", x):
            return is_.k(GIZLI_IFADE, "anahtar", x)
        return is_.k(is_.yer, "kimlik", x)
    return _KIMLIK_RE.sub(kimlik, metin)


def _yol_ifadesi(yol, ek, is_):
    parca = [x for x in re.split(r"[\\/]", yol) if x and x not in ("~", ".", "..") and not re.fullmatch(r"[A-Za-z]:", x)]
    if not parca:
        return "klasör %s" % is_.yer
    son = parca[-1]
    if "." in son.strip(".") and len(son) <= 40 and not yol.endswith(("/", "\\")):
        ad, _, uz = son.rpartition(".")
        ad = ad.lstrip(".").replace("_", " ").replace("-", " ")
        s = ("%s nokta %s" % (ad, uz)) if ad else "nokta " + uz
        return (s + "'" + ek) if ek else s + " dosyası"
    s = son.replace("_", " ").replace("-", " ")
    return (s + "'" + ek) if ek else s + " klasörü"


def _kural_yol(metin, is_):
    def degis(m):
        tam = m.group(0)
        yol = tam[:m.start(1) - m.start(0) - 1] if m.group(1) else tam
        return is_.k(_yol_ifadesi(yol, m.group(1), is_), "yol", yol)
    metin = _YOL_WIN_RE.sub(degis, metin)
    return _YOL_UNIX_RE.sub(degis, metin)


def _kural_komut(metin, is_):
    for kalip in (_ISTEM_RE, _KOMUT_RE, _SUDO_RE):
        metin = kalip.sub(lambda m: is_.k("komut %s" % is_.yer, "komut", m.group(0).strip()), metin)
    return metin


def _kural_ag(metin, is_):
    def yer_sozu(m, ne="adres"):
        # "IP adresi 10.0.0.5" → "ay pi adresi ekranda" ("adresi adres ekranda" yinelemesi olmasın; K7)
        return is_.yer if _ADRES_ONCE_RE.search(m.string[max(0, m.start() - 16):m.start()]) else "%s %s" % (ne, is_.yer)

    def blok(m):
        if any(int(m.group(i)) > 255 for i in range(1, 4)) or (m.group(4) and int(m.group(4)) > 255):
            return m.group(0)
        if m.group(4) is None and int(m.group(1)) < 10:     # "1.2.3.x" sürüm olabilir: dokunulmaz
            return m.group(0)
        if m.group("blok"):                                  # "192.168.0.x bloğunda" → "ekrandaki adres bloğunda"
            return is_.k("%ski adres %s" % (is_.yer, m.group("blok")), "ip", m.group(0))
        return is_.k(yer_sozu(m, "adres bloğu"), "ip", m.group(0))

    def ip(m):
        parca = [int(m.group(i)) for i in range(1, 5)]
        if any(p > 255 for p in parca):
            return m.group(0)
        ad = is_.s["ip"].get(".".join(str(p) for p in parca))
        port = m.group(5)
        adres = m.group("adres")
        if ad:
            return is_.k(ad + (", %s numaralı port" % sayi_oku(int(port)) if port else "") + (" " + adres if adres else ""), "ip_ad")
        if adres:                                            # "… 10.0.0.5 adresinde" → "… ekrandaki adresinde"
            return is_.k("%ski %s" % (is_.yer, adres), "ip", m.group(0))
        return is_.k(yer_sozu(m), "ip", m.group(0))
    metin = _IP_BLOK_RE.sub(blok, metin)
    metin = _IP_RE.sub(ip, metin)
    return _PORT_RE.sub(lambda m: is_.k("%s numaralı port" % sayi_oku(int(m.group(1))), "port"), metin)


def _kural_telefon(metin, is_):
    def grup(g):
        if not int(g):
            return " ".join(["sıfır"] * len(g))
        return ("sıfır " if g.startswith("0") else "") + sayi_oku(int(g))

    def degis(m):
        if m.group(2):
            on, alan, a, b, c = m.group(1), m.group(2), m.group(3), m.group(4), m.group(5)
        else:
            on, alan, a, b, c = m.group(6), m.group(7), m.group(8), m.group(9), m.group(10)
        bas = "artı doksan " if on and on.startswith("+") else "sıfır " if on else ""
        return is_.k("%s%s, %s, %s, %s" % (bas, grup(alan), grup(a), grup(b), grup(c)), "telefon")
    return _TEL_RE.sub(degis, metin)


def _kural_zaman(metin, is_):
    def iso(m):
        t = _tarih_metni(m.group(1), m.group(2), m.group(3), is_.bugun)
        if t is None:
            return m.group(0)
        goreli = t in ("dün", "bugün", "yarın")
        if m.group(4) is not None:
            return is_.k(_son_ekle("%s saat %s" % (t, _saat_metni(m.group(4), m.group(5))), m.group(7)), "tarih")
        return is_.k(t if goreli else _son_ekle(t, m.group(7)), "tarih")
    metin = _ISO_RE.sub(iso, metin)

    def tarih(m):
        y = m.group(3)
        t = _tarih_metni(int(y) + (2000 if len(y) == 2 else 0), m.group(2), m.group(1), is_.bugun)
        if t is None:
            return m.group(0)
        return is_.k(t if t in ("dün", "bugün", "yarın") else _son_ekle(t, m.group(4)), "tarih")
    metin = _TARIH_RE.sub(tarih, metin)
    metin = _SAAT_RE.sub(lambda m: is_.k(_son_ekle(_saat_metni(m.group(1), m.group(2)), m.group(4)), "saat"), metin)

    def nokta(m):
        if m.group(1) is not None:
            return is_.k(_son_ekle(_saat_metni(m.group(1), m.group(2)), m.group(3)), "saat")
        return is_.k(_son_ekle(_saat_metni(m.group(4), m.group(5)), m.group(6)), "saat")
    return _SAAT_NOKTA_RE.sub(nokta, metin)


def _kural_surum(metin, is_):
    def degis(m):
        s, ek = (m.group(1), m.group(2)) if m.group(1) else (m.group(3), m.group(4))
        if not m.group(1) and re.fullmatch(r"\d{1,3}(?:\.\d{3})+", s):
            return m.group(0)                            # 1.000.000 binlik ayırıcılı sayıdır, sürüm değil
        return is_.k(_son_ekle(" nokta ".join(sayi_oku(int(p)) for p in s.split(".")), ek), "surum")
    return _SURUM_RE.sub(degis, metin)


def _para_metni(sayi, birim, ek):
    ana, alt = PARA[birim]
    tam, kesir = _sayi_coz(sayi)
    s = sayi_oku(int(tam)) + " " + ana
    if kesir and int(kesir):
        s += " " + sayi_oku(int((kesir + "0")[:2])) + " " + alt
    return _son_ekle(s, ek)


def _kural_para_yuzde_birim(metin, is_):
    metin = _PARA_ON_RE.sub(lambda m: is_.k(_para_metni(m.group(2), m.group(1), m.group(3)), "para"), metin)
    metin = _PARA_SON_RE.sub(lambda m: is_.k(_para_metni(m.group(1), m.group(2), m.group(3)), "para"), metin)

    def yuzde(m):
        sayi, ek = (m.group(1), m.group(2)) if m.group(1) else (m.group(3), m.group(4))
        return is_.k(_son_ekle("yüzde " + _sayi_metni(sayi, bucuk=True), ek), "yuzde")
    metin = _YUZDE_RE.sub(yuzde, metin)

    def birim_metni(sayi, okunus, bolu, ek):
        deger = _sayi_metni(sayi, bucuk=True, yarim=True)
        if bolu:
            return is_.k(_son_ekle("%s %s %s" % ("saniyede" if bolu.startswith("/s") else "saatte", deger, okunus), ek), "birim")
        return is_.k(_son_ekle("%s %s" % (deger, okunus), ek), "birim")
    metin = _BIRIM_RE.sub(lambda m: birim_metni(m.group(1), BIRIMLER[m.group(2)], m.group(3), m.group(4)), metin)
    return _BIRIM_KUCUK_RE.sub(lambda m: birim_metni(m.group(1), BIRIMLER[m.group(2).upper()], None, m.group(3)), metin)


def _kural_sayi(metin, is_):
    metin = _UZUN_RE.sub(lambda m: is_.k("%s, sonu %s" % (is_.yer, rakam_oku(m.group(0)[-4:])), "uzun_sayi", m.group(0)), metin)
    metin = _SIRA_EK_RE.sub(lambda m: is_.k(sira_oku(int(m.group(1))), "sira"), metin)
    metin = _SIRA_RE.sub(lambda m: is_.k(sira_oku(int(m.group(1))), "sira"), metin)
    metin = _ARALIK_RE.sub(lambda m: is_.k("%s ile %s" % (sayi_oku(int(m.group(1))), sayi_oku(int(m.group(2)))), "aralik"), metin)

    def sayi(m):
        eksi, s, ek = m.group(1), m.group(2), m.group(3)
        okunus = ("eksi " if eksi else "") + _sayi_metni(s)
        tur = "ondalik" if re.fullmatch(r"\d+[.,]\d+", s) and not re.fullmatch(r"\d{1,3}(?:\.\d{3})+", s) else "sayi"
        return is_.k(_son_ekle(okunus, ek), tur)
    return _SAYI_RE.sub(sayi, metin)


def _kural_noktali_kisaltma(metin, is_):
    metin = _ADRES_NO_RE.sub(lambda m: is_.k({"No": "numara", "Kat": "kat", "Daire": "daire"}[m.group(1)] + " " +
                                             sayi_oku(int(m.group(2))), "kisaltma"), metin)
    return _KISALTMA_NOKTA_RE.sub(lambda m: is_.k(ADRES_KISALTMA.get(m.group(1)) or GENEL_KISALTMA[m.group(1)], "kisaltma"), metin)


def _kural_yer_sozu(metin, is_):
    """Modelin "ekrana yazdım" / "ekranda" sözü, ayrıntı ekrana değil Slack'e ya da konsola gidiyorsa yerin adıyla değişir
    ("Slack'e yazdım", "Konsolda."). Yer "ekran" iken dokunulmaz; ters yön ("Slack'e yazdım" → "ekrana") yapılmaz: Slack'e
    yazmak gerçek bir iş de olabilir. Korunan okunuşlar (bağlantı, yol, kod) bu aşamada yer tutucudur, değişmez."""
    if is_.yer_ad == "ekran":
        return metin

    def bas(harf, s):
        return buyuk_bas(s) if harf == "E" else s

    def datif(m):                                        # "ekrana da yazdım" → "Slack'e de yazdım" (bağlacın ünlü uyumu)
        kalan = re.sub(r"^(\s+)d[ae](?=\s)", lambda x: x.group(1) + "d" + _genis(is_.yere), m.group(2))
        return bas(m.group(1), is_.yere) + kalan
    metin, n1 = _YER_DATIF_RE.subn(datif, metin)
    metin, n2 = _YER_BULUNMA_RE.subn(lambda m: bas(m.group(1), is_.yer), metin)
    if n1 + n2:
        is_.isabet["yer_duzeltme"] += n1 + n2
    return metin


def _kural_sozluk(metin, is_):
    sz = is_.s
    if sz.get("_kisaltma_re") is not None:
        metin = sz["_kisaltma_re"].sub(lambda m: is_.k(_son_ekle(sz["kisaltma"][m.group(1)], m.group(2)), "kisaltma"), metin)
    if sz.get("_ad_re") is not None:
        def ad(m):
            o = sz["_ad_kucuk"].get(m.group(1).lower())
            if o is None or o == m.group(1):
                return m.group(0)
            ek = m.group(2)
            return is_.k(o + ("'" + ek_okunusa(m.group(1), o, ek) if ek else ""), "alias")
        metin = sz["_ad_re"].sub(ad, metin)
    return metin


def _markdown(metin, is_):
    once = metin
    metin = re.sub(r"^[ \t]{0,3}#{1,6}[ \t]+(.+?)[ \t]*#*[ \t]*$", lambda m: m.group(1).rstrip(".:") + ".", metin, flags=re.M)
    metin = re.sub(r"^[ \t]*>[ \t]?", "", metin, flags=re.M)
    metin = re.sub(r"^[ \t]*(?:-{3,}|\*{3,}|_{3,})[ \t]*$", "", metin, flags=re.M)
    metin = re.sub(r"\*\*(.+?)\*\*|__(.+?)__", lambda m: m.group(1) or m.group(2), metin, flags=re.S)
    metin = re.sub(r"(?<![\w*])\*(?![\s*])(.+?)(?<![\s*])\*(?![\w*])", r"\1", metin)
    metin = re.sub(r"(?<![\w_])_(?![\s_])(.+?)(?<![\s_])_(?![\w_])", r"\1", metin)
    metin = re.sub(r"~~(.+?)~~", r"\1", metin)
    if metin != once:
        is_.isabet["markdown"] += 1
    return metin


def _temizle(metin, is_):
    e = _EMOJI_RE.sub("", metin)
    if e != metin:
        is_.isabet["emoji"] += 1
    metin = _OK_RE.sub(", ", e)
    metin = re.sub(r"\s&\s", " ve ", metin)
    metin = re.sub(r"(?<=[a-zçğıöşü]{2})/(?=[a-zçğıöşü]{2})", " ya da ", metin)

    def parantez(m):
        ic = m.group(1).strip()
        is_.isabet["parantez"] += 1
        return "" if not ic or len(ic.split()) > 6 else ", " + ic + ","
    metin = re.sub(r"\s*\(([^()\n]{0,120})\)", parantez, metin)
    metin = re.sub(r"[\[\]{}<>|*_#`^\\]", " ", metin)
    metin = re.sub(r",\s*,", ",", metin)
    return re.sub(r",\s*([.!?…:;])", r"\1", metin)


def _koruma_coz(metin, is_):
    for _ in range(4):                                   # iç içe korumalar için birkaç tur
        yeni = _KORU_RE.sub(lambda m: is_.koru[ord(m.group()) - _KORU_TABAN][0], metin)
        if yeni == metin:
            break
        metin = yeni
    return metin


# Üslup güvenlik ağı (2026-12-02 ikinci sınama, K4: SENSEI "süreyi söylemeniz yeter" dedi). Patrona yol dikte eden ve "sen"
# diye hitap eden kalıplar YENİDEN YAZILMAZ (anlamı bozma riski); yalnız yakalanır, panel günlüğe "üslup ihlali" ve tur
# satırına "uslup" sayısı yazar (ölçülebilsin). Kural CLAUDE.md "Patron"da.
USLUP_KALIPLARI = (
    ("yeter", re.compile(r"\b(?:\w+(?:man[ıi]z|men[ıi]z|mak|mek|mas[ıi]|mesi)|evet|hayır|tamam|bir\s+\w+)\s+(?:yeter|yeterli|kâfi|kafi)"
                         r"(?:dir|olur|olacaktır)?\b", re.I)),
    ("buyruk", re.compile(r"\b(?:söyleyin|deyin|bildirin|söyleyiniz|deyiniz)\b", re.I)),
    ("sen", re.compile(r"\b(?:istersen|söyle|bak|dinle|yaparsın|bilirsin|sana|senin|seni)\b(?![''’]\w)", re.I)),
)


def uslup_ihlalleri(metin):
    """Yanıt metnindeki üslup ihlalleri: [(tür, eşleşen kısım)] (en çok 5). [[EKRAN]] blokları ve tırnak içi alıntılar sayılmaz."""
    m = _EKRAN_RE.sub(" ", str(metin or ""))
    m = re.sub(r"[\"“”«»][^\"“”«»\n]{0,200}[\"“”«»]", " ", m)       # alıntı: patronun ya da başkasının sözü
    l = []
    for tur, kalip in USLUP_KALIPLARI:
        for e in kalip.finditer(m):
            l.append((tur, e.group(0)[:40]))
    return l[:5]


def ayrinti(metin, kip="yanit", yer="ekran", bugun=None, sz=None, etiket=True):
    """Metnin sese hazırlanmış hâli ve ayrıntısı (Sonuc). kip: "yanit" (varsayılan) | "kart" (onay kartı okuması: e-posta
    adresleri her zaman okunur; sesle onayın güvenliği adresin duyulmasına bağlıdır). yer: "ekran" | "slack" | "konsol"
    (gizlenen şeyin nerede olduğu). bugun: datetime.date (verilirse tarih dün/bugün/yarın olarak söylenir). etiket: True ise
    izin listesindeki ses etiketleri ([laughs]) sese aynen gider; False ise (etiketsiz model) hiç okunmadan silinir."""
    is_ = _Is(kip, yer, bugun, sz or sozluk())
    m = unicodedata.normalize("NFC", str(metin or ""))
    # 1. EKRAN blokları ve kod blokları hiç okunmaz
    for _ in _EKRAN_RE.findall(m):
        is_.isabet["ekran"] += 1
    m = _EKRAN_ETIKET_RE.sub("", _EKRAN_RE.sub(" ", m))

    def blok(x):                                         # kapanmış durum / adimlar / ilerleme bloğunun sayıları söylenir
        ham = x.group(0)
        if _sessiz_blok(ham):
            return " "
        ozet = gosterim_ozeti(ham) if len(ham) >= 6 and ham.endswith("```") else None
        if ozet:
            is_.isabet["gosterim_ozeti"] += 1
            return _ozet_sozu(ozet)
        return " " + is_.k("%s %s" % (_blok_sozu(ham), is_.yer), "kod_blogu", ham) + " "
    m = re.sub(r"```.*?(?:```|$)", blok, m, flags=re.S)
    for isaret, soz in _BLOK_ISARETLERI.items():
        if isaret in m:
            m = m.replace(isaret, " " + is_.k("%s %s" % (soz, is_.yer), "kod_blogu", "```") + " ")
    # 1b. sohbet gösterimi (md.js): kaynak çipleri okunmaz, görselin adresi okunmaz, [!NOT] işareti söze döner
    m = _CIP_RE.sub(lambda x: is_.isabet.update(["kaynak_cipi"]) or "", m)
    m = _GORSEL_RE.sub(lambda x: " " + is_.k("görsel %s" % is_.yer, "kod", x.group(0)[:200]) + " ", m)
    m = _NOT_RE.sub(lambda x: x.group(1) + (_NOT_SOZ[_duz_ad(x.group(2))] + ": " if _duz_ad(x.group(2)) in _NOT_SOZ else "") + x.group(3), m)
    m = _kart_kimligi_sil(m, is_)                    # kart / görev kimliği (bağlamıyla): sese girmez
    # 1c. ses etiketleri (2026-12-11): satır içi kod dışındaki izin listesi etiketi korunur (sonraki kurallar ve köşeli
    # parantez temizliği dokunmaz) ya da etiketsiz modelde silinir. Kod blokları ve EKRAN 1. adımda zaten çıktı.
    if "[" in m:
        for bas, son, ic in reversed(_kodsuz_etiketler(m)):
            m = m[:bas] + (is_.k(m[bas:son], "ses_etiketi") if etiket else " ") + m[son:]
    # 2. satır yapısı: tablo, JSON, liste
    m = _tablolari_cevir(m, is_)
    for bas, son, n in reversed(_json_bloklari(m)):
        ifade = ("%s kayıt, ayrıntı %s" % (sayi_oku(n), is_.yer)) if isinstance(n, int) and n >= 0 else "veri %s" % is_.yer
        m = m[:bas] + is_.k(ifade, "json", m[bas:son]) + m[son:]
    m = _listeyi_cevir(m, is_)

    # 3. satır içi kod ve markdown bağlantısı
    def satir_ici(x):
        c = x.group(1)
        if _ad_mi(c):
            return c
        ic = ayrinti(c, kip, yer, bugun, is_.s, etiket=False)
        if set(ic.isabet) & GIZLI_TURLER and len(ic.metin.split()) <= 6:
            is_.gizlenen.extend(ic.gizlenen)
            return is_.k(ic.metin.rstrip("."), "kod")
        return is_.k("kod %s" % is_.yer, "kod", c)
    m = re.sub(r"`([^`\n]{1,300})`", satir_ici, m)
    m = re.sub(r"\[([^\]\n]{1,120})\]\([^)\s]{1,600}\)", lambda x: is_.isabet.update(["baglanti_etiketi"]) or x.group(1), m)
    # 4. güvenlik: anahtar, bağlantı, e-posta, komut, yol, zaman, kimlik, IP, telefon
    m = _ANAHTAR_RE.sub(lambda x: is_.k(GIZLI_IFADE, "anahtar", x.group(0)), m)
    m = _kural_url(m, is_)
    m = _kural_eposta(m, is_)
    m = _kural_komut(m, is_)
    m = _kural_yol(m, is_)
    m = _kural_noktali_kisaltma(m, is_)
    m = _kural_zaman(m, is_)
    m = _kural_kimlik(m, is_)
    m = _kural_ag(m, is_)
    m = _kural_telefon(m, is_)
    # 5. sayısal okunuşlar
    m = _ARTI_RE.sub(" artı ", _YAKLASIK_RE.sub("yaklaşık ", m))
    m = _kural_surum(m, is_)
    m = _kural_para_yuzde_birim(m, is_)
    m = _kural_sayi(m, is_)
    # 6. modelin yer sözü (ayrıntı Slack'e ya da konsola gidiyorsa), kısaltma ve adlar, markdown, emoji, noktalama
    m = _kural_yer_sozu(m, is_)
    m = _kural_sozluk(m, is_)
    m = _markdown(m, is_)
    m = _temizle(m, is_)
    kalan = _KORU_RE.sub(lambda x: "" if is_.koru[ord(x.group()) - _KORU_TABAN][1] in BLOK_TURLERI | {"ses_etiketi"} else "x", m)
    if is_.blok_tur and not re.search(r"\w", kalan):
        return Sonuc("", is_.isabet, is_.gizlenen, True)   # yalnız kod/tablo/JSON: hiç söylenmez
    if is_.isabet["ses_etiketi"] and not re.search(r"\w", kalan):
        return Sonuc("", is_.isabet, is_.gizlenen, False)  # yalnız etiket: tek başına TTS'e gitmez
    m = _koruma_coz(m, is_)
    parca = []
    for s in (x.strip() for x in m.split("\n")):        # noktalamasız satır sonu cümle sonudur
        if not s:
            continue
        if parca and not re.search(r"[.!?…:;,]$", parca[-1]):
            parca[-1] += "."
        parca.append(s)
    m = re.sub(r"\s+", " ", " ".join(parca)).strip()
    m = re.sub(r"\s+([.,!?;:…])", r"\1", m)
    m = re.sub(r"([!?])\1+", r"\1", m)
    m = re.sub(r"\.{4,}", "...", re.sub(r"(?<!\.)\.\.(?!\.)", ".", m))   # üç nokta duraksamadır (v4 etiket rehberi): kalır
    m = re.sub(r"^[,.;:\s-]+", "", m)
    m = _YINELEME_RE.sub(r"\1", m)                    # "Komut komut ekranda" → "Komut ekranda"
    m = re.sub(r"[,;:\s-]+$", "", m)
    if m and re.search(r"[\w)\"'’]$", m):
        m += "."
    return Sonuc(m, is_.isabet, is_.gizlenen, False)


def hazirla(metin, kip="yanit", yer="ekran", bugun=None, sayac=None, gizlenen=None, sz=None, etiket=True):
    """Sese giden metin. `sayac` (collections.Counter) verilirse tür başına isabetler eklenir; `gizlenen` (list) verilirse
    sese girmeyen şeyler (tür, ham değer; anahtarlar maskeli) eklenir. Yalnız kod/tablo/JSON'dan oluşan parça "" döner.
    etiket: ses etiketleri sese gitsin mi (ayrinti)."""
    s = ayrinti(metin, kip, yer, bugun, sz, etiket)
    if sayac is not None:
        sayac.update(s.isabet)
    if gizlenen is not None:
        gizlenen.extend(s.gizlenen)
    return s.metin


def etiketsiz(metin):
    """Ekranda, bildirimde ya da Slack'te gösterilecek metin: EKRAN etiketleri satır sonuna döner, içerik kalır; ses
    etiketleri ([laughs]) çıkarılır (ses_etiketsiz: kod, bağlantı, JSON dokunulmaz)."""
    return re.sub(r"\n{3,}", "\n\n", ses_etiketsiz(_EKRAN_ETIKET_RE.sub("\n", str(metin or "")))).strip()


def maskele(metin):
    """Slack'e ya da başka kanala giden ayrıntıda anahtar ve parola benzeri değerler maskelenir (yalnız son dört karakter)."""
    m = _ANAHTAR_RE.sub(lambda x: "•••" + x.group(0)[-4:], str(metin or ""))

    def uzun(x):
        s = x.group(0)
        if re.search(r"[a-z]", s) and re.search(r"[A-Z]", s) and re.search(r"\d", s):
            return "•••" + s[-4:]
        return s
    m = re.sub(r"(?<![\w-])[A-Za-z0-9_+/=-]{32,}(?![\w-])", uzun, m)
    return re.sub(r"(?i)((?:parola|şifre|password|passwd|secret|token|api[_-]?key)\s*[:=]\s*)\S+", r"\1•••", m)


# ---------------------------------------------------------------------------------------------------- akış: blok ayırıcı ve cümle bölücü
def _kismi_onek(metin, etiketler):
    """Metnin sonu bir etiketin başlangıcı olabilir mi: tutulacak karakter sayısı (büyük/küçük duyarsız)."""
    en, m = 0, metin.lower()
    for e in etiketler:
        e = e.lower()
        for n in range(min(len(e) - 1, len(m)), 0, -1):
            if m.endswith(e[:n]):
                en = max(en, n)
                break
    return en


def _bul(metin, etiket):
    if etiket.startswith("[["):
        m = re.search(re.escape(etiket).replace("EKRAN", "(?i:EKRAN)"), metin)
        return (m.start(), m.end()) if m else (-1, -1)
    i = metin.find(etiket)
    return (i, i + len(etiket)) if i >= 0 else (-1, -1)


class _Ayirici:
    """Akıştaki metni ("metin", s), ("ekran", s), ("kod", s) parçalarına ayırır. Etiket parça sınırında bölünürse yarım
    etiket bir sonraki parçaya kadar tutulur. kod=False: ``` blokları metnin parçası kalır (yalnız EKRAN ayrılır). Açılmamış
    kapanış etiketi atılır; kapanmamış blok sonda (son=True) bloğun kendisi sayılır (sese gitmez)."""
    EN_BLOK = 20000

    def __init__(self, kod=True):
        self.kod = kod
        self.ham, self.blok, self.blok_metin = "", None, ""

    def ekle(self, parca, son=False):
        self.ham += str(parca or "")
        cikti = []
        while True:
            if self.blok is None:
                adaylar = [("ekran",) + _bul(self.ham, EKRAN_AC), ("kapa",) + _bul(self.ham, EKRAN_KAPA)]
                if self.kod:
                    adaylar.append(("kod",) + _bul(self.ham, "```"))
                adaylar = [a for a in adaylar if a[1] >= 0]
                if not adaylar:
                    tut = 0 if son else _kismi_onek(self.ham, (EKRAN_AC, EKRAN_KAPA) + (("```",) if self.kod else ()))
                    if len(self.ham) > tut:
                        cikti.append(("metin", self.ham[:len(self.ham) - tut]))
                    self.ham = self.ham[len(self.ham) - tut:]
                    break
                tur, bas, bitis = min(adaylar, key=lambda a: a[1])
                if bas:
                    cikti.append(("metin", self.ham[:bas]))
                self.ham = self.ham[bitis:]
                if tur != "kapa":
                    self.blok = tur
            else:
                kapa = EKRAN_KAPA if self.blok == "ekran" else "```"
                bas, bitis = _bul(self.ham, kapa)
                if bas < 0:
                    tut = 0 if son else _kismi_onek(self.ham, (kapa,))
                    self.blok_metin = (self.blok_metin + self.ham[:len(self.ham) - tut])[-self.EN_BLOK:]
                    self.ham = self.ham[len(self.ham) - tut:]
                    if son:                                  # kapanmamış kod bloğu "kod_yarim": özeti söylenmez (Akis)
                        cikti.append(("kod_yarim" if self.blok == "kod" else self.blok, self.blok_metin))
                        self.blok, self.blok_metin = None, ""
                    break
                cikti.append((self.blok, (self.blok_metin + self.ham[:bas])[-self.EN_BLOK:]))
                self.ham = self.ham[bitis:]
                self.blok, self.blok_metin = None, ""
        return cikti


class EkranSuzgeci:
    """Yalnız EKRAN bloklarını ayırır (masa altyazısı): ekle(parca) -> (geçen metin, [ekran blokları]); bitir() aynı."""

    def __init__(self):
        self.a = _Ayirici(kod=False)

    @staticmethod
    def _bol(parcalar):
        metin, ekran = [], []
        for tur, s in parcalar:
            (metin if tur == "metin" else ekran).append(s)
        return "".join(metin), [e.strip() for e in ekran if e.strip()]

    def ekle(self, parca):
        return self._bol(self.a.ekle(parca))

    def bitir(self):
        return self._bol(self.a.ekle("", son=True))


_ADRES_NOKTA = frozenset(k.lower() for k in ADRES_KISALTMA) | {"no", "st", "mr", "mrs", "ms"}
_GENEL_NOKTA = frozenset(k.lower() for k in GENEL_KISALTMA)


class Akis:
    """Akışta gelen yanıt metnini sese gidecek cümlelere böler (panel.py TTS.ekle). Çıktı [(tür, metin)]: "ses" (cümle),
    "ekran" ([[EKRAN]] bloğu: sese gitmez, ekrana gider), "kod" (``` bloğu: sese gitmez; cümledeki yerine KOD_ISARET ya da
    kapanmış durum / adimlar / ilerleme bloğunun gosterim_ozeti cümlesi).

    Cümle sonu: [.!?…] + boşluk ("3.5" bölünmez) ve parça en az EN_KISA harf (çok kısa cümle sonrakiyle birleşir; eski
    TTS.SON kuralı). Sayıdan ya da genel kısaltmadan sonraki nokta ("3. sırada", "vb. şeyler") ardından küçük harf gelirse
    cümle sonu değildir (ardındaki harf gelene kadar beklenir); adres kısaltmasından ("Cd. No:12") sonraki nokta hiç değildir.
    EN_UZUN'u aşan noktalamasız metin son boşluktan bölünür (bağlantı ve kimlik boşluk içermediği için bölünmez)."""
    EN_KISA = 14
    EN_UZUN = 400

    # Ses etiketleri (2026-12-11): her cümle ayrı TTS isteğidir; ElevenLabs'te ton satır boyunca sürer. Bu yüzden son ton
    # etiketi ([whisper], [thoughtful]) yeni bir ton etiketi gelene dek sonraki cümlelerin başına eklenir (tepki, duraksama ve
    # efekt taşınmaz). Yalnız etiketten oluşan parça tek başına gitmez, sonraki cümlenin başına eklenir; tur sonunda atılır.
    # Etiket cümle içinde parça sınırında bölünse de tampon cümle sonuna dek tuttuğu için bütün kalır.

    def __init__(self):
        self.ayirici = _Ayirici(kod=True)
        self.tampon = ""
        self.ton = None                 # taşınan son ton etiketi ("[whisper]")
        self.bekleyen = ""              # yalnız etiketten oluşan parça: sonraki cümleye eklenir

    def _etiketle(self, parca):
        """Sese gidecek cümle: bekleyen etiket ve taşınan ton başa eklenir; ton güncellenir. Yalnız etiketse None (beklet)."""
        etiketler = _kodsuz_etiketler(parca)
        if etiketler and not re.search(r"\w", "".join(
                parca[a:b] for a, b in zip([0] + [e[1] for e in etiketler], [e[0] for e in etiketler] + [len(parca)]))):
            self.bekleyen = (self.bekleyen + " " + parca.strip()).strip()
            return None
        bas = parca.lstrip()
        ilk = _kodsuz_etiketler(bas)
        basta_ton = bool(ilk) and ilk[0][0] == 0 and _tasinan_mi(ilk[0][2])
        on = self.bekleyen
        if self.ton and not basta_ton and not any(_tasinan_mi(e[2]) for e in _kodsuz_etiketler(on)):
            on = (self.ton + " " + on).strip()
        self.bekleyen = ""
        for e in _kodsuz_etiketler(on + " " + parca):
            if _tasinan_mi(e[2]):
                self.ton = "[%s]" % e[2].strip()
        return (on + " " + parca) if on else parca

    def _sinir(self, son):
        t = self.tampon
        for m in re.finditer(r"[.!?…]+(?=\s)", t):
            e = m.end()
            if e < self.EN_KISA:
                continue
            if t[m.start()] == "." and e - m.start() == 1:
                onceki = re.search(r"(\w+)$", t[:m.start()])
                sozc = onceki.group(1).lower() if onceki else ""
                if sozc in _ADRES_NOKTA:
                    continue
                if sozc.isdigit() or sozc in _GENEL_NOKTA:
                    sonra = re.match(r"\s+(\S)", t[e:])
                    if not sonra:
                        return e if son else None
                    if sonra.group(1).islower():
                        continue
            return e
        if len(t) > self.EN_UZUN:
            k = t.rfind(" ", 0, self.EN_UZUN)
            k = k if k > self.EN_KISA else self.EN_UZUN
            a = t.rfind("[", 0, k)                       # etiketin ortasından bölünmez ("[clears throat]")
            if a > self.EN_KISA and "]" not in t[a:k] and k - a <= _ETIKET_EN_UZUN:
                k = a
            return k
        return None

    def _cumleler(self, son):
        cikti = []
        while True:
            e = self._sinir(son)
            if e is None:
                break
            parca, self.tampon = self.tampon[:e], self.tampon[e:].lstrip()
            if parca.strip():
                parca = self._etiketle(parca)
                if parca is not None:
                    cikti.append(("ses", parca))
        if son:
            if self.tampon.strip():
                parca = self._etiketle(self.tampon)
                if parca is not None:
                    cikti.append(("ses", parca))
            # tur sonu ya da araç öncesi: yalnız etiket atılır; araçtan sonraki metin yeni söz, ton taşınmaz
            self.tampon, self.bekleyen, self.ton = "", "", None
        return cikti

    def _isle(self, parcalar, son):
        cikti = []
        for tur, s in parcalar:
            if tur == "metin":
                self.tampon += s
            elif tur == "ekran":
                if s.strip():
                    cikti.append(("ekran", s.strip()))
            elif _sessiz_blok(s):                        # öneri satırları: cümleye yer tutucu da girmez
                continue
            else:                                        # "kod" ya da kapanmamış "kod_yarim"
                ozet = gosterim_ozeti(s) if tur == "kod" else None
                self.tampon += _ozet_sozu(ozet) if ozet else " " + _GOSTERIM_ISARET.get(_blok_sozu(s), KOD_ISARET) + " "
                if s.strip():
                    cikti.append(("kod", s.strip()))
        cikti.extend(self._cumleler(son))
        return cikti

    def ekle(self, parca):
        return self._isle(self.ayirici.ekle(parca), False)

    def bosalt(self):
        """Araç çağrısı öncesi ya da tur sonu: açık blok kapanır, tampondaki cümle beklemeden çıkar."""
        return self._isle(self.ayirici.ekle("", son=True), True)
