# -*- coding: utf-8 -*-
"""Masa bağlantısı (Aşama 7.4): PC'deki saydam "masa" penceresinin panel tarafındaki kuralları.

Saf işlevler ve küçük durum nesneleri; aiohttp'ye ve panelin genel durumuna bağlı değildir. panel.py kullanır,
sunucu/posta/test_masa.py ile test_panel_masa.py sınar. Tasarım ve gerekçeler: ajan/MASA-TASARIM.md.

- Sınıflama: istek ancak panelin yerel anahtarı (sabit zamanlı karşılaştırma) VE X-Maestro-Masa: aj_<12 hex> birlikte
  gelirse masa bağlantısıdır. Anahtarsız masa başlığı (yerel bir süreç de yazabilir) reddedilir.
- İzin listeleri: masa bağlantısının ulaşabileceği HTTP uçları, alabileceği ve gönderebileceği WebSocket iletileri.
  Listede olmayan her şey reddedilir (varsayılan ret).
- Onay kuralı (onay_karari): masadan gelen onay_yanit'in tek karar yeri (posta kartları dahil; sahibin 2026-11-30 kararı).
- Posta: kart bilgisi (posta_bilgisi), sesli özet (posta_okuma_metni), ayarlar (posta_ayari; MAESTRO_MASA_POSTA=1
  açar), saatlik sınır (Kota).
- Söz eşleme (soz_duzle, soz_eslesir) ve yankı denetimi (yanki_var); sayfadaki karşılıkları konsol.js'in
  MASA-SAF bölümündedir, ikisi aynı örneklerle sınanır (sunucu/posta/masa_ornekleri.json).
- Aşama 8.3 (sahibin 2026-11-30 kararı): yerel sözlerin tek kaynağı (VARSAYILAN_KOMUT_SOZLERI: "bilgisayarı bırak",
  "kamera ile kontrolü aç/kapat", kamera açıkken "dur"; komut_duzle, komut_eslesir, komut_bul) ve sayfanın söyletebildiği
  sabit cümleler (veda, kamera yanıtları; soyle_metni).
"""
from __future__ import annotations

import collections
import difflib
import hashlib
import hmac
import json
import math
import os
import re
import shlex
import time
import unicodedata
from dataclasses import dataclass
from urllib.parse import urlsplit

# ---------------------------------------------------------------------------------------------------- sınıflama
BASLIK_MASA = "X-Maestro-Masa"
BASLIK_OTURUM = "X-Maestro-Masa-Oturum"
BASLIK_YEREL = "X-Maestro-Yerel"
AJAN_RE = re.compile(r"aj_[0-9a-f]{12}")
OTURUM_RE = re.compile(r"[0-9]{1,10}")
# Merkez panele giden masa isteğinden bunları atar (masatunel.IstekBasliklari izin listesi); biri varsa istek merkezden
# gelmemiştir (tarayıcı, Cloudflare tüneli ya da başka bir yerel süreç): masa sayılmaz, reddedilir.
YABANCI_BASLIKLAR = ("Origin", "Cookie", "Authorization", "Referer", "Cf-Ray", "Cf-Connecting-Ip", "Cdn-Loop",
                     "Cf-Access-Jwt-Assertion", "Cf-Access-Authenticated-User-Email", "X-Forwarded-For", "X-Maestro-Posta")
RED_NEDENI = {
    "anahtarsiz": "masa başlığı geçerli yerel anahtar olmadan geldi",
    "ajan_yok": "masa oturumu başlığı ajan kimliği olmadan geldi",
    "yinelenen": "masa başlığı birden çok kez geldi",
    "ajan_bicimi": "ajan kimliği biçimi geçersiz",
    "oturum_bicimi": "masa oturumu biçimi geçersiz",
    "yabanci_baslik": "masa isteğinde tarayıcı ya da tünel başlığı var",
}


@dataclass(frozen=True)
class MasaKimligi:
    ajan: str
    oturum: int | None = None


def _degerler(basliklar, ad):
    """Başlığın bütün değerleri (aiohttp'nin CIMultiDict'i ya da sınamalardaki düz sözlük; ad büyük/küçük harf duyarsız)."""
    if hasattr(basliklar, "getall"):
        return list(basliklar.getall(ad, []))
    a = ad.lower()
    return [v for k, v in basliklar.items() if str(k).lower() == a]


def anahtar_gecerli(gelen, anahtar):
    """Sabit zamanlı karşılaştırma; boş ya da kısa anahtar hiçbir zaman geçerli değildir (boş == boş kabul edilmez)."""
    anahtar = str(anahtar or "")
    if len(anahtar) < 16 or not isinstance(gelen, str):
        return False
    return hmac.compare_digest(gelen.encode("utf-8", "replace"), anahtar.encode("utf-8", "replace"))


def sinifla(basliklar, anahtar):
    """İsteği masa açısından sınıflar. `anahtar`: panelin yerel anahtarı ya da onu döndüren işlev (yalnız masa başlığı
    varsa çağrılır). Döner (sınıf, kimlik, neden):
      ("diger", None, "")            masa başlığı yok: tarayıcı ya da düz yerel istek (eski kurallar geçerli)
      ("masa", MasaKimligi, "")      geçerli masa bağlantısı
      ("red", None, <RED_NEDENI>)    masa başlığı var ama geçersiz: istek reddedilmeli ve günlüğe yazılmalı"""
    masa = _degerler(basliklar, BASLIK_MASA)
    oturum = _degerler(basliklar, BASLIK_OTURUM)
    if not masa and not oturum:
        return "diger", None, ""
    yerel = _degerler(basliklar, BASLIK_YEREL)
    deger = anahtar() if callable(anahtar) else anahtar
    if len(yerel) != 1 or not anahtar_gecerli(yerel[0], deger):
        return "red", None, "anahtarsiz"
    if not masa:
        return "red", None, "ajan_yok"
    if len(masa) > 1 or len(oturum) > 1:
        return "red", None, "yinelenen"
    if not AJAN_RE.fullmatch(masa[0]):
        return "red", None, "ajan_bicimi"
    o = None
    if oturum:
        if not OTURUM_RE.fullmatch(oturum[0]) or int(oturum[0]) > 0xFFFFFFFF:
            return "red", None, "oturum_bicimi"
        o = int(oturum[0])
    if any(_degerler(basliklar, b) for b in YABANCI_BASLIKLAR):
        return "red", None, "yabanci_baslik"
    return "masa", MasaKimligi(masa[0], o), ""


def kimlik_gunluk(basliklar):
    """Günlük için başlıktaki ajan kimliği: biçime uyuyorsa kendisi, değilse 'biçimsiz' (değer günlüğe yazılmaz)."""
    m = _degerler(basliklar, BASLIK_MASA)
    return m[0] if len(m) == 1 and AJAN_RE.fullmatch(m[0]) else ("yok" if not m else "biçimsiz")


# ---------------------------------------------------------------------------------------------------- izin listeleri
# Masa bağlantısının ulaşabildiği HTTP uçları (yöntem, yol). Merkezin varsayılan tünel listesinin (sunucu/merkez/masa_kural.go)
# panel tarafındaki aynası; panel bunu ayrıca uygular çünkü merkez her masa isteğine panelin yerel anahtarını ekler ve
# anahtarlı iç uçlar (/api/mcp, /api/pencere, /api/bildir, /api/posta/yayinla, /api/onay-slack/*) yalnız anahtara bakar.
HTTP_TAM = {
    "/": ("GET", "HEAD"), "/app.js": ("GET", "HEAD"), "/konsol.js": ("GET", "HEAD"), "/pencere.js": ("GET", "HEAD"),
    "/posta.js": ("GET", "HEAD"), "/ag.js": ("GET", "HEAD"), "/md.js": ("GET", "HEAD"), "/three.module.min.js": ("GET", "HEAD"),
    "/api/durum": ("GET",), "/api/stt-token": ("POST",), "/ws": ("GET",), "/masa/ayar": ("GET", "HEAD"),
    "/masa/tv": ("GET", "HEAD"), "/masa/tv.js": ("GET", "HEAD"),          # TV kipi (Aşama 11): tv_kipi.STATIK
    "/masa/tv-grafana.js": ("GET", "HEAD"), "/masa/tv-kumanda.js": ("GET", "HEAD"),   # TV ikinci aşama: sayfanın modülleri
    "/masa/tv-nobet.js": ("GET", "HEAD"), "/masa/parti.js": ("GET", "HEAD"),   # parti modu (2026-12-07)
}
# tek bölüm: /vad/<ad>, /pwa/<ad>; /masa/tv/medya/<belirteç> (2026-12-02): televizyona gönderilen gösterimin dosyası, yalnız o an
# televizyona verilmiş rastgele belirteçle (tv_kipi.TvMedya; merkezin izin listesi /masa/* önekini zaten geçirir)
HTTP_ONEK = {"/vad/": ("GET", "HEAD"), "/pwa/": ("GET", "HEAD"), "/masa/tv/medya/": ("GET", "HEAD"),
             "/masa/tv/kamera/": ("POST",)}          # TV ikinci aşama: kamera karesi (yalnız istenmiş belirteçle; tv_kamera)
# çok bölümlü önek (TV ikinci aşama, 2026-12-02): /masa/tv/grafana/... televizyona Grafana panoları (tv_pano: yol ve yöntem orada
# ayrıca daraltılır; yalnız televizyon ajanı). Yol yine yalnız izinli harfler; "//" ve "/." yok.
HTTP_AGAC = {"/masa/tv/grafana/": ("GET", "HEAD", "POST")}
_YOL_RE = re.compile(r"/[A-Za-z0-9._~/-]{0,255}")


def http_izinli(yontem, yol_ham, yol=None):
    """Masa bağlantısının bu isteği yapmasına izin var mı. `yol_ham` kodlaması çözülmemiş yol, `yol` çözülmüş hâli:
    ikisi farklıysa (yüzde kodlaması) reddedilir. Yalnız [A-Za-z0-9._~/-], boş bölüm ve nokta ile başlayan bölüm yok."""
    if not isinstance(yol_ham, str) or (yol is not None and yol != yol_ham) or not _YOL_RE.fullmatch(yol_ham):
        return False
    if "//" in yol_ham or "/." in yol_ham:
        return False
    if yontem in HTTP_TAM.get(yol_ham, ()):
        return True
    for onek, yontemler in HTTP_ONEK.items():
        kalan = yol_ham[len(onek):]
        if yol_ham.startswith(onek) and kalan and "/" not in kalan and yontem in yontemler:
            return True
    for onek, yontemler in HTTP_AGAC.items():
        if yol_ham.startswith(onek) and len(yol_ham) > len(onek) and yontem in yontemler:
            return True
    return False


# Masa sayfasından panele gelebilen WebSocket iletileri. Konsolun öbür iletileri (oto_onay, model, sifirla, uyan_ses ve
# bilinmeyen her tür) masadan yok sayılır ve günlüğe yazılır.
# masa_mik (2026-12-01): kamera açıkken el işaretiyle mikrofon kapatıldı/açıldı; panel yalnız günlüğe yazar (onay yetkisi yok).
# uc (2026-12-02 gece): etkin uç iletileri (merhaba, durum, üstlenme, bırakma); karar panelde (ses_ucu.EtkinUc).
# dur (2026-12-14): süren turu durdurur (panel Oturum.durdur); televizyon bağlantısından yine yok sayılır (tv_kipi.gelen_izinli).
GELEN = frozenset({"kullanici", "onay_yanit", "kes", "gorunur", "masa_merhaba", "masa_tts", "masa_kapat", "masa_soyle", "araya", "masa_mik",
                   "uc", "dur"})
# Panelden masa sayfasına giden olaylar. Gerisi (ajan/araç pencereleri, gösterim pencereleri, ajan listesi, kullanım,
# model, erişim, sistem mesajları) masaya gitmez; onay ve posta olayları masaya özel biçime çevrilir.
GIDEN = frozenset({"kullanici", "delta", "dusunuyor", "kendiliginden", "bitti", "ara_soz", "hata", "sistem", "ses", "gecis",
                   "onay_sonuc", "oto", "sifirlandi"})


def gelen_izinli(tur):
    return isinstance(tur, str) and tur in GELEN


def genel_suz(g):
    """Genel ayarın masaya giden kısmı: adres, Engine adresi ve hitap gitmez."""
    return {k: g[k] for k in ("saat_dilimi", "is_saat_dilimi", "ana_pc") if k in g} if isinstance(g, dict) else {}


def olay_suz(olay, kart=None, posta=None):
    """Yayınlanan olayın masa bağlantısına giden hâli; None: masaya gitmez. `kart(olay)` onay olayını, `posta(olay)` posta
    olaylarını masa biçimine çevirir (panel.py verir; panelin bekleyen kartlarına bakar)."""
    if not isinstance(olay, dict):
        return None
    t = olay.get("t")
    if t == "gecmis":                                          # sohbet geçmişi masaya gitmez; bekleyen kartlar ayrıca gider
        return {"t": "gecmis", "olaylar": [], "mesgul": bool(olay.get("mesgul"))}
    if t == "genel":
        return {"t": "genel", "genel": genel_suz(olay.get("genel"))}
    if t == "onay":
        return kart(olay) if kart and not olay.get("oto") else None
    if t in ("posta_ac", "posta_durum", "posta_kapat"):
        return posta(olay) if posta else None
    if t == "kullanici":                                       # ekler (/gelen/* görselleri) masada açılmaz
        return {k: v for k, v in olay.items() if k != "ekler"}
    if t in GIDEN or (isinstance(t, str) and t.startswith("masa_")):
        return olay
    return None


# ---------------------------------------------------------------------------------------------------- kart türü ve özet
# Dışarıya ileti gönderen iş: e-posta (MCP bağlayıcıları, Graph sendMail, sendmail/msmtp/swaks, smtplib) ve benzer
# "gönder" araçları. Bilerek geniş: yanlış pozitif yalnız posta önlemlerinin (daha uzun bekleme, alıcı/kutu/konu içeren
# sesli özet, Slack ve konsol duyurusu, saatlik sınır; kapatma anahtarı kapalıysa masadan hiç) uygulanması demektir.
POSTA_KALIBI = re.compile(
    r"send[_-]?(?:mail|email|message)|sendmail|/sendMail\b|\bsmtp|msmtp|swaks|\bmutt\b|\bmail\s+-s\b|"
    r"(?:gmail|outlook|e?mail|resend|sendgrid|postmark|mailgun)[\w.-]*(?:send|reply|forward)", re.I)
TURLER = ("siradan", "posta", "her_zaman")


def kart_turu(arac, komut, her_zaman):
    """Onay kartının masa açısından türü: her_zaman (panelin HER_ZAMAN_SOR kalıbı) > posta (dışarıya ileti) > siradan."""
    if her_zaman:
        return "her_zaman"
    if POSTA_KALIBI.search("%s %s" % (arac or "", komut or "")):
        return "posta"
    return "siradan"


def kart_ozeti(kimlik, arac, komut, girdi):
    """Onayın bağlandığı içerik özeti. Posta onayıyla (posta._ozet_hesapla, ic_onay.py) aynı yöntem: SHA-256(kurallı JSON:
    sort_keys, ayraçlar ",", ":", UTF-8). Kart kimliği de özetin içindedir: başka karta ait özet hiçbir kartı onaylamaz."""
    kurulu = {"id": str(kimlik), "arac": str(arac), "komut": str(komut),
              "girdi": girdi if isinstance(girdi, (dict, list)) else str(girdi)}
    metin = json.dumps(kurulu, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(metin.encode("utf-8")).hexdigest()


def ozet_uyusuyor(gelen, beklenen):
    return isinstance(gelen, str) and isinstance(beklenen, str) and len(beklenen) == 64 and \
        hmac.compare_digest(gelen.encode("utf-8", "replace"), beklenen.encode())


# ---------------------------------------------------------------------------------------------------- söz eşleme
VARSAYILAN_ONAY_SOZLERI = ("onaylıyorum", "evet onaylıyorum", "onayla", "evet onayla", "onay veriyorum")
VARSAYILAN_RET_SOZLERI = ("reddet", "reddediyorum", "hayır reddet", "iptal et", "vazgeç")
VARSAYILAN_KAPAT_SOZLERI = ("kapat", "kapan", "masayı kapat")
_TR_ASCII = str.maketrans({"ç": "c", "ğ": "g", "ı": "i", "ö": "o", "ş": "s", "ü": "u", "â": "a", "î": "i", "û": "u"})


def soz_duzle(s):
    """Tanınan sözü karşılaştırma biçimine indirir: NFC, Türkçe büyük/küçük harf (I→ı, İ→i), küçük harf, Türkçe harfler
    ASCII'ye (tanıyıcının şapka/nokta farkı sonucu değiştirmesin), harf ve rakam dışı her şey boşluk, boşluklar teke.
    konsol.js sozDuzle ile birebir aynı sonucu verir (masa_ornekleri.json)."""
    s = unicodedata.normalize("NFC", str(s if s is not None else ""))
    s = s.replace("I", "ı").replace("İ", "i").lower().replace("̇", "").translate(_TR_ASCII)
    s = "".join(c if c.isalnum() else " " for c in s)
    return " ".join(s.split())


def soz_eslesir(soz, sozluk):
    """Söz, düzlenmiş hâliyle sözlükteki bir girdiye TAM eşit mi (fazladan sözcük, olumsuz ek kabul edilmez)."""
    d = soz_duzle(soz)
    return bool(d) and any(d == soz_duzle(x) for x in sozluk)


def soz_iceriyor(metin, sozluk):
    """Metin sözlükteki bir girdiyi tam sözcük dizisi olarak içeriyor mu (kartı okurken yankı tuzağını önlemek için)."""
    d = " %s " % soz_duzle(metin)
    return any(soz_duzle(x) and (" %s " % soz_duzle(x)) in d for x in sozluk)


# ---------------------------------------------------------------------------------------------------- yerel sözler (Aşama 8.3)
# Sahibin 2026-11-30 kararı: masa penceresinde şu sözler YERELDE işlenir, Maestro'ya (Claude oturumuna) GÖNDERİLMEZ.
#   birak        → pencere kısa bir vedayla (sesli + altyazı) kapanır; mikrofon ve kamera kapanır
#   kamera_ac    → kamera ile el kontrolü açılır (ajanın ayrı el penceresi; el kontrolü BEKLEME'de başlar: fareyi ancak
#                  açık avuç etkin yapar); ajan desteklemiyorsa (eski sürüm) "yok" der, sayfa bunu dürüstçe söyler
#   kamera_kapat → kamera ve el kontrolü kapanır (pencere açık kalır)
#   el_dur       → YALNIZ kamera açıkken yerel: el kontrolü BEKLEME'ye, basılı düğmeler bırakılır (kamera açık kalır).
#                  Kamera kapalıyken "dur" eskisi gibi işlenir (Maestro konuşurken sözünü keser, değilse Maestro'ya gider).
# TEK KAYNAK burasıdır: sayfa listeleri masa_durum'un `komut_sozleri` alanından alır (konsol.js'te varsayılan yoktur). Ayar:
# /etc/maestro/ops.env MAESTRO_MASA_BIRAK_SOZLERI, MAESTRO_MASA_KAMERA_AC_SOZLERI, MAESTRO_MASA_KAMERA_KAPAT_SOZLERI,
# MAESTRO_MASA_EL_DUR_SOZLERI ("a|b|c"; sozluk_coz kuralı: en çok 12 girdi, 40 harf). Eşleme `komut_eslesir`: düzlenmiş söz,
# baştaki/sondaki hitap ("Maestro") ve nezaket ("lütfen") atıldıktan sonra bir girdiye TAM eşit olmalı; cümlenin içinde
# geçmesi yetmez.
def _komut_uret(nesneler, fiiller, ekler=()):
    """Nesne × fiil kalıpları (sıra korunur, yinelenen atılır)."""
    return tuple(dict.fromkeys(["%s %s" % (n, f) for n in nesneler for f in fiiller] + list(ekler)))


# 2026-12-02 akşam (sahibi: "PC'yi bırak, kontrol bırak gibi şeylerde pencerede kalıba uymuyor"): eş anlamlı fiil ve nesne
# kümeleri, tanıyıcının eş sesli yanlışları dahil ("kontrolü" → "Ctrl", "PC'yi" → "pisiyi"). Tam eşleşme kuralı aynı:
# olumsuz ve soru kipleri ("bırakma", "bıraksam mı") eşleşmez; rica eki (bırakır mısın) ve dolgu (şimdi, artık) atılır.
_BIRAK_NESNE = ("bilgisayarı", "bilgisayar", "kontrolü", "kontrol", "ctrl", "pc yi", "pcyi", "pc", "pisiyi", "pisi", "makineyi",
                "fareyi", "klavyeyi", "bilgisayarın kontrolünü", "bilgisayarın kullanımını")
_BIRAK_FIIL = ("bırak", "bana bırak", "bırakabilirsin", "bana bırakabilirsin", "bana ver", "geri ver", "bana geri ver", "teslim et",
               "bana teslim et")
_KAMERA_NESNE = ("kamera ile kontrolü", "kamerayla kontrolü", "kamera ile kontrol", "kamerayla kontrol", "kamera kontrolünü",
                 "kamera kontrolü", "el kontrolünü", "el kontrolü", "el ile kontrolü", "el ile kontrol", "elle kontrolü", "elle kontrol",
                 "kamerayı", "kamera", "el takibini", "hareket kontrolünü")
VARSAYILAN_KOMUT_SOZLERI = {
    "birak": _komut_uret(_BIRAK_NESNE, _BIRAK_FIIL, ("bilgisayarın kullanımını bırak", "bilgisayardan çık", "bilgisayardan çekil")),
    "kamera_ac": _komut_uret(_KAMERA_NESNE, ("aç", "başlat", "etkinleştir", "devreye al", "çalıştır"),
                             ("el kontrolüne geç", "kamera kontrolüne geç", "elle kontrole geç", "el ile kontrole geç",
                              "kamerayla kontrole geç", "kamera ile kontrole geç", "elle kontrol et", "el ile kontrol et",
                              "kamerayla kontrol et", "kamera ile kontrol et")),
    "kamera_kapat": _komut_uret(_KAMERA_NESNE, ("kapat", "bitir", "sonlandır", "devreden çıkar", "iptal et"),
                                ("eli bırak", "el kontrolünü bırak", "kamerayı bırak", "kamera kontrolünü bırak", "elle kontrolü bırak",
                                 "el kontrolünden çık", "kamera kontrolünden çık")),
    "el_dur": ("dur", "durdur", "el kontrolünü durdur", "eli durdur", "dur dur", "bekle"),
}
KOMUT_AYARLARI = {"birak": "MAESTRO_MASA_BIRAK_SOZLERI", "kamera_ac": "MAESTRO_MASA_KAMERA_AC_SOZLERI",
                  "kamera_kapat": "MAESTRO_MASA_KAMERA_KAPAT_SOZLERI", "el_dur": "MAESTRO_MASA_EL_DUR_SOZLERI"}
KOMUT_SIRASI = ("birak", "kamera_ac", "kamera_kapat", "el_dur")
# Düzlenmiş biçimde; sözün başında ve sonunda birer kez atılır (sırası önemsiz). Tanıyıcının "Maestro" yazımları konsol.js'in
# UYAN kalıbından. konsol.js MASA-SAF'taki MASA_HITAP / MASA_NEZAKET ile aynı olmalı (masa_ornekleri.json "komut").
HITAPLAR = ("hey maestro", "maestro", "mayestro", "maistro", "mastro")
NEZAKET = ("lutfen",)
# Dolgu ve yer sözleri (2026-12-01): "tamam", "hadi", "bakalım", "Ana PC'de" gibi baştaki/sondaki sözler anlamı değiştirmez
# (pencere zaten o bilgisayardadır). Hitap ve nezaket gibi her uçta birer kez atılır. konsol.js MASA_DOLGU ile aynı olmalı.
DOLGULAR = ("hadi", "haydi", "tamam", "peki", "simdi", "artik", "bakalim", "o zaman", "ana pc de", "ana pcde", "ana pc den", "bu bilgisayarda", "bilgisayarda", "pcde", "pc de")
# Sahibin 2026-12-01 bildirimi: "kamera ile kontrol açar mısın" gibi rica biçimleri eşleşmeyip Maestro'ya gidiyordu. Sözün
# SONUNDAKİ rica eki yalın emre indirilir (düzlenmiş biçimde; uzun kalıp önce). konsol.js MASA_KUYRUK ile aynı olmalı.
EYLEM_KUYRUKLARI = (("acabilir misin", "ac"), ("acar misin", "ac"), ("acarmisin", "ac"), ("acsana", "ac"), ("acalim", "ac"), ("kapatabilir misin", "kapat"), ("kapatir misin", "kapat"), ("kapatirmisin", "kapat"), ("kapatsana", "kapat"), ("kapatalim", "kapat"), ("birakabilir misin", "birak"), ("birakir misin", "birak"), ("birakirmisin", "birak"), ("biraksana", "birak"), ("verir misin", "ver"), ("verirmisin", "ver"), ("acabilir misiniz", "ac"), ("acar misiniz", "ac"), ("acin", "ac"), ("aciver", "ac"), ("kapatabilir misiniz", "kapat"), ("kapatir misiniz", "kapat"), ("kapatin", "kapat"), ("kapativer", "kapat"), ("birakabilir misiniz", "birak"), ("birakir misiniz", "birak"), ("birakin", "birak"), ("birakiver", "birak"))


def _kenar_at(sozcukler, adaylar, bastan):
    for a in sorted(adaylar, key=lambda x: -len(x.split())):
        p = a.split()
        if len(sozcukler) > len(p) and (sozcukler[:len(p)] if bastan else sozcukler[-len(p):]) == p:
            return (sozcukler[len(p):] if bastan else sozcukler[:-len(p)]), True
    return sozcukler, False


def komut_duzle(s):
    """Yerel sözün karşılaştırma biçimi: soz_duzle, sonra baştaki ve sondaki hitap ("Maestro,") ve nezaket ("lütfen") birer
    kez atılır. Yalnız hitaptan oluşan söz değişmez (boş söz olmaz). konsol.js komutDuzle ile birebir."""
    k = soz_duzle(s).split()
    for bastan in (True, False):
        kalan = [HITAPLAR, NEZAKET, DOLGULAR]
        degisti = True
        while degisti and kalan:
            degisti = False
            for grup in list(kalan):
                k, at = _kenar_at(k, grup, bastan)
                if at:
                    kalan.remove(grup)
                    degisti = True
    for kalip, yalin in EYLEM_KUYRUKLARI:
        p = kalip.split()
        if len(k) > len(p) and k[-len(p):] == p:
            k = k[:-len(p)] + [yalin]
            break
    return " ".join(k)


def komut_eslesir(soz, sozluk):
    """Söz (komut_duzle ile) sözlükteki bir girdiye TAM eşit mi."""
    d = komut_duzle(soz)
    return bool(d) and any(d == komut_duzle(x) for x in sozluk)


def komut_bul(soz, komutlar):
    """Sözün yerel komutu ("birak", "kamera_ac", "kamera_kapat", "el_dur") ya da None. `komutlar`: {ad: sözlük}; sıra
    sabittir (KOMUT_SIRASI). "el_dur"u yalnız kamera açıkken yerel saymak sayfanın işidir (konsol.js masaSoz)."""
    for ad in KOMUT_SIRASI:
        if komut_eslesir(soz, komutlar.get(ad, ())):
            return ad
    return None


def komutlar_coz(al):
    """ops.env'den yerel söz listeleri (al: anahtar → metin); geçersiz liste varsayılana döner."""
    return {ad: sozluk_coz(al(KOMUT_AYARLARI[ad]), v) for ad, v in VARSAYILAN_KOMUT_SOZLERI.items()}


def sozluk_coz(metin, varsayilan):
    """Ayardaki sözlük ("a|b|c"): her girdi düzlenince boş olmamalı, en çok 40 harf, en çok 12 girdi; yoksa varsayılan."""
    if not isinstance(metin, str) or not metin.strip():
        return tuple(varsayilan)
    girdiler = [x.strip() for x in metin.split("|") if x.strip()]
    if not girdiler or len(girdiler) > 12 or any(len(x) > 40 or not soz_duzle(x) for x in girdiler):
        return tuple(varsayilan)
    return tuple(girdiler)


# ---------------------------------------------------------------------------------------------------- yankı
YANKI_KUYRUK_MS = 800      # oynatma bittikten sonra da bu kadar süre duyulan söz yankı sayılır (hoparlör/oda kuyruğu)
EN_COK_ARALIK = 64


def _sayi(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x) and 0 <= x < 1e12


def yanki_var(bas, bit, araliklar, kuyruk=YANKI_KUYRUK_MS):
    """Sözün [bas, bit] aralığı (sayfanın saatiyle, ms) Maestro'nun sesinin çaldığı aralıklardan biriyle (bitişten sonra
    `kuyruk` ms dahil) örtüşüyor mu. Bitişi bildirilmemiş (hâlâ çalan) aralık sonsuz sayılır. Bozuk ya da eksik zaman
    örtüşme sayılır (kapalı kalır)."""
    if not (_sayi(bas) and _sayi(bit)) or bit < bas:
        return True
    for b, e in araliklar:
        son = math.inf if e is None else e + kuyruk
        if bas <= son and bit >= b:
            return True
    return False


# ---------------------------------------------------------------------------------------------------- onay kuralı
EL_EN_AZ_SN = 1.0          # kart bu bağlantıda en az bu kadar görünmeden elle onay kabul edilmez (okumadan basılmasın)
POSTA_EL_EN_AZ_SN = 2.0    # posta kartında bu süre (ayar MAESTRO_MASA_POSTA_EL_SN, POSTA_EL_ALT..POSTA_EL_UST); hiçbir zaman EL_EN_AZ_SN'den kısa değil
POSTA_EL_ALT, POSTA_EL_UST = 1.0, 30.0
RET_METNI = {
    "baglanti": "Masa bağlantısı kapalı.",
    "bekliyor_degil": "Bu kart artık beklemiyor.",
    "karar": "Geçersiz karar.",
    "kaynak": "Onayın kaynağı belirsiz (ses ya da el olmalı).",
    "tur": "Kartın türü bilinmiyor.",
    "her_zaman": "Bu iş masadan onaylanamaz: yalnız konsoldan ya da Slack'ten onaylanır.",
    "cihaz": "Bu cihazdan onay kapalı; konsoldan ya da Slack'ten yanıtlayabilirsiniz.",      # MAESTRO_MASA_ONAY_AJAN'da yok
    "posta": "Posta gönderimi konsoldan ya da Slack'ten onaylanır.",      # kapatma anahtarı kapalı (MAESTRO_MASA_POSTA=0)
    "ozet": "Kart değişmiş; yeni hâli ekranda, yeniden yanıtlayabilirsiniz.",
    "yineleme": "Bu karta masadan zaten yanıt verildi.",
    "gosterilmedi": "Kart bu pencerede gösterilmedi.",
    "cok_hizli": "Kart okunmadan onaylanamaz; bir an sonra yeniden basabilirsiniz.",
    "seslendirilmedi": "Kart henüz sesle okunmadı; sesle onay okuma bitince alınır, düğme de kullanılabilir.",
    "posta_okuma": "Postanın alıcısı, gönderen kutusu ya da konusu sesle tam okunmadı (onay sözü içeriyor ya da karttan "
                   "çıkarılamadı); sesle onaylanamaz, ekrandaki Onayla düğmesi kullanılabilir.",
    "soz": "Onay sözü tanınmadı; sesle onay “onaylıyorum” sözüyle alınır.",
    "yanki": "Söz Maestro'nun kendi sesiyle örtüştü (yankı); ses bitince yeniden söyleyebilirsiniz.",
    "posta_duyuru": "Masadan posta onayı şu an Slack'e duyurulamıyor (Slack dinleyicisi bağlı değil); bu posta konsoldan "
                    "ya da Slack'ten onaylanabilir.",
    # Bu kodu panel üretmez: ajanın masa vekili (ajan/masavekil, dokunusSuz) kanıtsız elle onayı merkeze iletmeden reddeder ve
    # sayfaya masa_onay_red {kod: "dokunus"} yollar. Cümle burada da durur ki kodların tek listesi bu olsun.
    "dokunus": "Onay gerçek bir dokunuşla verilmedi; konsoldan ya da Slack'ten onaylayabilirsiniz.",
    "posta_kota": "Masadan bir saatte onaylanabilecek posta sınırı doldu; bu posta konsoldan ya da Slack'ten onaylanabilir.",
}
RET_GENEL = "Onay kabul edilmedi; konsoldan ya da Slack'ten yanıtlayabilirsiniz."      # RET_METNI'nde olmayan kod
POSTA_NOTU = ("Alıcı, gönderen kutu ve konu sesle okunduktan sonra onay sözüyle ya da Onayla düğmesiyle gönderilir; "
              "her masa onayı Slack'e ve konsola yazılır.")
TUR_NOTU = {
    "siradan": "Sesle (“onaylıyorum”) ya da Onayla düğmesiyle onaylanır.",
    "posta": POSTA_NOTU,
    "her_zaman": RET_METNI["her_zaman"],
}


@dataclass(frozen=True)
class OnayIstegi:
    """Masadan gelen tek onay_yanit'in karar için gereken her şeyi (panel doldurur). Güvenlikle ilgili her alanın varsayılanı
    kapalı yöndedir: panel bir alanı vermeyi unutursa onay reddedilir."""
    karar: str                       # "izin" | "ret"
    kaynak: str                      # "ses" | "el" (sayfanın beyanı; sunucu ikisini ayırt edemez: bilinen zayıflık)
    tur: str                         # kart_turu(): "siradan" | "posta" | "her_zaman"
    bekliyor: bool                   # kart hâlâ bekliyor mu
    baglanti_acik: bool = True       # isteğin geldiği masa bağlantısı açık ve kayıtlı mı
    ozet_uyusuyor: bool = False      # sayfanın gönderdiği özet kartın özetine eşit mi
    yanitlandi: bool = False         # bu bağlantı bu karta (bu özetle) daha önce yanıt verdi mi (yineleme)
    gosterim_sn: float | None = None  # kart (bu özetle) bu bağlantıya gösterileli kaç sn; None: gösterilmedi
    seslendirildi: bool = False      # kartın sesli okuması (bu özetle) bu bağlantıya gönderildi mi
    soz_gecerli: bool = False        # tanınan söz kartın türünün onay sözlüğünde tam eşleşiyor mu (posta: posta sözlüğü)
    yanki: bool = True               # söz Maestro'nun sesiyle örtüşüyor mu (bilinmiyorsa örtüşür sayılır)
    cihaz_izinli: bool = False       # sahibi bu cihaza onay hakkı verdi mi (MAESTRO_MASA_ONAY_AJAN)
    # yalnız posta kartında bakılanlar
    posta_acik: bool = False         # masadan posta onayı açık mı (MAESTRO_MASA_POSTA; varsayılan kapalı)
    okuma_tam: bool = False          # sesli özet alıcıları, gönderen kutuyu ve konuyu eksiksiz okudu mu (bu özetle)
    duyuru_hazir: bool = False       # onay sahibine Slack'ten hemen duyurulabilir mi (duyuruyu destekleyen dinleyici bağlı)
    kota_var: bool = False           # saatlik masadan posta onayı sınırı dolmadı mı
    el_en_az_sn: float | None = None  # elle onayın en kısa gösterim süresi; None: türe göre (EL_EN_AZ_SN / POSTA_EL_EN_AZ_SN)


def el_esigi(tur, el_en_az_sn=None):
    """Elle onayın en kısa gösterim süresi (sn): verilen değer ya da türün varsayılanı; hiçbir zaman EL_EN_AZ_SN'den kısa değil."""
    varsayilan = POSTA_EL_EN_AZ_SN if tur == "posta" else EL_EN_AZ_SN
    d = el_en_az_sn if isinstance(el_en_az_sn, (int, float)) and not isinstance(el_en_az_sn, bool) and math.isfinite(el_en_az_sn) \
        else varsayilan
    return max(EL_EN_AZ_SN, float(d))


def onay_karari(i):
    """Masa bağlantısından gelen onay_yanit için TEK karar yeri. (kabul, neden kodu) döner; neden metni RET_METNI'nde.

    | İş                       | Sesle | Elle  |
    | Sıradan kart             | kabul | kabul |
    | Posta gönderme           | kabul | kabul | (sahibin kararı 2026-11-30; MASA-TASARIM.md "Posta kararı")
    | "Her zaman sor" listesi  | ret   | ret   |
    Onay yalnız sahibinin seçtiği cihazlardan alınır (cihaz_izinli). Reddetmek (karar "ret") kart bekliyorsa her zaman kabul. Onay kartın kimliğine ve özetine bağlıdır; aynı karta (aynı
    özetle) ikinci yanıt yok. Elle onay kart bu bağlantıda en az el_esigi() kadar görünmeden kabul edilmez. Sesle onay yalnız
    kart bu bağlantıda bu özetle sesle okunduktan sonra, tam onay sözüyle ve Maestro'nun sesiyle örtüşmeden.
    Posta kartında ek olarak: kapatma anahtarı açık olmalı (kapalıysa 7.4 davranışı: masadan ret), sesle onayda sesli özet
    alıcıları, gönderen kutuyu ve konuyu eksiksiz okumuş olmalı, onay Slack'e duyurulabilmeli ve saatlik sınır dolmamış olmalı.
    Posta sözlüğü ve daha uzun bekleme panelin verdiği alanlardır (soz_gecerli, el_en_az_sn)."""
    if not i.baglanti_acik:
        return False, "baglanti"
    if not i.bekliyor:
        return False, "bekliyor_degil"
    if i.karar == "ret":
        return True, "ret"
    if i.karar != "izin":
        return False, "karar"
    if i.kaynak not in ("ses", "el"):
        return False, "kaynak"
    if not i.cihaz_izinli:
        return False, "cihaz"
    if i.tur == "her_zaman":
        return False, "her_zaman"
    if i.tur not in ("siradan", "posta"):
        return False, "tur"
    posta = i.tur == "posta"
    if posta and not i.posta_acik:
        return False, "posta"
    if not i.ozet_uyusuyor:
        return False, "ozet"
    if i.yanitlandi:
        return False, "yineleme"
    if i.gosterim_sn is None:
        return False, "gosterilmedi"
    if i.kaynak == "el":
        if i.gosterim_sn < el_esigi(i.tur, i.el_en_az_sn):
            return False, "cok_hizli"
    else:
        if not i.seslendirildi:
            return False, "seslendirilmedi"
        if posta and not i.okuma_tam:
            return False, "posta_okuma"
        if not i.soz_gecerli:
            return False, "soz"
        if i.yanki:
            return False, "yanki"
    if posta and not i.duyuru_hazir:
        return False, "posta_duyuru"
    if posta and not i.kota_var:
        return False, "posta_kota"
    return True, i.kaynak


def kart_masa_alani(tur, posta_acik=False, posta_el_sn=None, cihaz_izinli=False):
    """Masa sayfasına giden kartta neyin gösterileceği; kuralın kendisinden türetilir (ayrı bir tablo yok). `posta_acik`:
    kapatma anahtarı, `cihaz_izinli`: cihazın onay hakkı (panel ayardan verir; verilmezse kapalı sayılır). `bekle_ms`: sayfada Onayla'nın kapalı kalacağı süre."""
    el_sn = posta_el_sn if tur == "posta" else None

    def olur(kaynak):
        return onay_karari(OnayIstegi(karar="izin", kaynak=kaynak, tur=tur, bekliyor=True, ozet_uyusuyor=True,
                                      gosterim_sn=1e9, seslendirildi=True, soz_gecerli=True, yanki=False, posta_acik=posta_acik,
                                      okuma_tam=True, duyuru_hazir=True, kota_var=True, el_en_az_sn=el_sn, cihaz_izinli=cihaz_izinli))[0]
    not_ = RET_METNI["cihaz"] if not cihaz_izinli else TUR_NOTU.get(tur, "") if tur != "posta" or posta_acik else RET_METNI["posta"]
    return {"tur": tur, "el": olur("el"), "ses": olur("ses"), "not": not_, "bekle_ms": int(round(el_esigi(tur, el_sn) * 1000)) + 200}


OKUMA_GUVENLI = "Onayınızı bekleyen bir iş var. Ayrıntı ekranda."


def _sozsuz(metin, sozlukler):
    return not any(soz_iceriyor(metin, s) for s in sozlukler)


def _son_emniyet(metin, sozlukler):
    """Okunacak metnin tamamı hiçbir sözlükten bir söz içermemeli (ayarlanmış sözlük sabit sözcükleri de kapsayabilir):
    içerirse genel cümle, o da içerirse hiçbir şey okunmaz (boş metin: kart okunamadı)."""
    if _sozsuz(metin, sozlukler):
        return metin
    return OKUMA_GUVENLI if _sozsuz(OKUMA_GUVENLI, sozlukler) else ""


def kart_okuma_metni(arac, aciklama, komut, tur, sozlukler=()):
    """Kartın masada sesle okunacak metni. Onay/ret/kapat sözlerinden birini sözcük dizisi olarak içeren açıklama ya da komut
    okunmaz ("Ayrıntı ekranda."): modelin yazdığı metin Maestro'nun sesiyle "onaylıyorum" dedirtemesin (yankı tuzağı).
    Posta kartının alıcılı özeti posta_okuma_metni'dir; buradaki posta metni kapatma anahtarı kapalıykenki 7.4 metnidir."""
    if tur == "her_zaman":
        return _son_emniyet("Onayınızı bekleyen bir iş var. Bu iş yalnız konsoldan ya da Slack'ten onaylanır.", sozlukler)
    if tur == "posta":
        return _son_emniyet("Onayınızı bekleyen bir posta gönderimi var. Posta gönderimi konsoldan ya da Slack'ten onaylanır.", sozlukler)
    oz = " ".join(str(aciklama or komut or "").replace("`", " ").split())
    if len(oz) > 160:
        oz = oz[:159].rstrip() + "… devamı ekranda"
    if not oz or not _sozsuz(oz, sozlukler):
        oz = "Ayrıntı ekranda"
    ad = " ".join(str(arac or "iş").split())[:40]
    if not _sozsuz(ad, sozlukler):
        ad = "İş"
    return _son_emniyet("Onayınızı bekleyen bir iş var. %s: %s." % (ad, oz.rstrip(".")), sozlukler)


# ---------------------------------------------------------------------------------------------------- posta kartı
# Sahibin kararı (2026-11-30): posta gönderimi masadan sesle ve elle onaylanabilir; Maestro'nun PC'de sahte tıklama ya da
# sahte ses üretebileceği riski bilerek kabul edildi. Önlemler: alıcı/kutu/konu içeren sesli özet (bu özetle okunmuş ve eksiksiz
# olmalı), ayrı posta sözlüğü, daha uzun bekleme, her onayın Slack'e ve konsola hemen duyurulması, saatlik sınır, kapatma anahtarı.
POSTA_SAATLIK = 10              # bir saatte masadan en çok bu kadar posta onayı (ayar MAESTRO_MASA_POSTA_SAATLIK, 1..100)
POSTA_KOTA_PENCERE_SN = 3600
POSTA_SESLI_ALICI = 6           # sesli özet en çok bu kadar alıcı okur; fazlası varsa özet tam sayılmaz (sesle onay yok)
POSTA_GOVDE_EN_COK = 400        # masa kartındaki gövde parçası (düz metin; HTML hiçbir zaman)
POSTA_KONU_SESLI = 160
KAPALI_DEGERLER = ("0", "hayir", "hayır", "false", "kapali", "kapalı")     # panel.onay_slack_acik ile aynı
POSTA_OKUMA_BAS = "Onayınızı bekleyen bir posta gönderimi var."
_DENETIM_HEPSI = re.compile("[\x00-\x1f\x7f​-‏‪-‮⁠-⁩﻿]")   # denetim ve yön karakterleri
_ADRES_RE =re.compile(r"[^\s<>,;:\"'()\[\]{}]+@[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?")
_POSTA_ANAHTAR = {
    "kime": ("to", "recipient", "recipients", "to_recipients", "torecipients", "to_address", "to_addresses", "kime"),
    "bilgi": ("cc", "cc_recipients", "ccrecipients", "bilgi"),
    "gizli": ("bcc", "bcc_recipients", "bccrecipients", "gizli"),
    "kutu": ("from", "sender", "from_email", "from_address", "mailbox", "user_id", "userid", "kutu", "gonderen"),
    "konu": ("subject", "konu", "title"),
}


def acik_mi(deger, varsayilan=True):
    """Ayar değeri açık mı ("0", "hayır", "false", "kapalı" kapalıdır; boş ya da yok: varsayılan)."""
    s = "" if deger is None else str(deger).strip().lower()
    return varsayilan if not s else s not in KAPALI_DEGERLER


def posta_el_coz(deger):
    try:
        n = float(str(deger).strip().replace(",", "."))
    except (TypeError, ValueError):
        return POSTA_EL_EN_AZ_SN
    return n if math.isfinite(n) and POSTA_EL_ALT <= n <= POSTA_EL_UST else POSTA_EL_EN_AZ_SN


def saatlik_coz(deger):
    try:
        n = int(str(deger).strip())
    except (TypeError, ValueError):
        return POSTA_SAATLIK
    return n if 1 <= n <= 100 else POSTA_SAATLIK


def posta_ayari(al, onay_sozleri=VARSAYILAN_ONAY_SOZLERI):
    """Masadan posta onayının ayarları. `al(ad)`: /etc/maestro/ops.env (yoksa ortam) değeri, yoksa "". Kapatma anahtarı
    MAESTRO_MASA_POSTA (varsayılan kapalı: masadan posta onayı yok, 7.4 davranışı; 1 açar), sözlük MAESTRO_MASA_POSTA_SOZLERI
    (varsayılan onay sözlüğü), bekleme MAESTRO_MASA_POSTA_EL_SN (varsayılan 2,0), sınır MAESTRO_MASA_POSTA_SAATLIK (10)."""
    return {"acik": acik_mi(al("MAESTRO_MASA_POSTA"), False),
            "sozler": sozluk_coz(al("MAESTRO_MASA_POSTA_SOZLERI"), onay_sozleri),
            "el_sn": posta_el_coz(al("MAESTRO_MASA_POSTA_EL_SN")),
            "saatlik": saatlik_coz(al("MAESTRO_MASA_POSTA_SAATLIK"))}


class Kota:
    """Kayan pencereli sayaç: son `pencere` sn'de kabul edilen masadan posta onayları (bütün masa bağlantıları için tek)."""

    def __init__(self, pencere=POSTA_KOTA_PENCERE_SN, simdi=time.monotonic):
        self.pencere, self._simdi = pencere, simdi
        self.anlar = collections.deque(maxlen=1000)

    def _temizle(self):
        sinir = self._simdi() - self.pencere
        while self.anlar and self.anlar[0] <= sinir:
            self.anlar.popleft()

    def kalan(self, sinir):
        self._temizle()
        return max(0, int(sinir) - len(self.anlar))

    def say(self):
        self._temizle()
        self.anlar.append(self._simdi())


def _tek_satir(s, en=None):
    s = " ".join(_DENETIM_HEPSI.sub(" ", str(s if s is not None else "")).split())
    return s[:en] if en else s


def adres(s):
    """'Ad <adres>' ya da 'adres' dizgisinden adres (görünen ad okunmaz: ad yanıltabilir, gidilen yer adrestir)."""
    s = _tek_satir(s)
    m = re.search(r"<([^<>]+)>\s*$", s)
    return (m.group(1) if m else s).strip()


def _adresler(deger):
    cikti = []

    def ekle(x, d):
        if d > 4 or len(cikti) > 100:
            return
        if isinstance(x, str):
            cikti.extend(_ADRES_RE.findall(x))
        elif isinstance(x, (list, tuple)):
            for y in x:
                ekle(y, d + 1)
        elif isinstance(x, dict):
            for k, v in x.items():
                if str(k).lower() in ("emailaddress", "address", "email", "adres", "mail", "value"):
                    ekle(v, d + 1)
    ekle(deger, 0)
    return list(dict.fromkeys(cikti))


def posta_bilgisi(girdi):
    """Claude izin kartının girdisinden (MCP posta araçlarının alanları; Graph sendMail gövdesindeki message) alıcılar, gönderen
    kutu ve konu. Bulunamayan alan boş kalır (konu alanı hiç yoksa None): eksik bilgiyle sesli özet tam sayılmaz, sesle onay
    olmaz (elle onay kart ekranda okunarak verilir). Kabuk komutu (sendmail, curl ...) çözümlenmez."""
    bos = {"kime": [], "bilgi": [], "gizli": [], "kutu": "", "konu": None}
    if not isinstance(girdi, dict):
        return bos
    katmanlar = [girdi] + [v for k, v in girdi.items() if str(k).lower() == "message" and isinstance(v, dict)]
    alanlar = {}
    for kat in katmanlar:
        for k, v in kat.items():
            alanlar.setdefault(str(k).lower(), v)
    sonuc = dict(bos)
    for ad in ("kime", "bilgi", "gizli"):
        sonuc[ad] = list(dict.fromkeys(a for k in _POSTA_ANAHTAR[ad] if k in alanlar for a in _adresler(alanlar[k])))
    for k in _POSTA_ANAHTAR["kutu"]:
        a = _adresler(alanlar.get(k)) if k in alanlar else []
        if a:
            sonuc["kutu"] = a[0]
            break
    for k in _POSTA_ANAHTAR["konu"]:
        if isinstance(alanlar.get(k), str):
            sonuc["konu"] = alanlar[k]
            break
    return sonuc


def posta_okuma_metni(alicilar, kutu, konu, sozlukler=()):
    """Posta kartının sesli özeti: gönderen kutu, alıcılar (yalnız adresler) ve konu; gövde OKUNMAZ. (metin, tam) döner.
    `tam` False ise sesle onay geçersizdir (onay_karari "posta_okuma"): bilgi eksik (kutu ya da alıcı karttan çıkmadı, konu
    alanı yok), POSTA_SESLI_ALICI'dan çok alıcı, konu kısaltıldı ya da bir parça sözlüklerden birinin sözünü içeriyor (o
    parça okunmaz: Maestro'nun sesi hiçbir zaman onay/ret/kapat sözü söylemez). `alicilar`: kime + bilgi + gizli."""
    tam, parcalar = True, [POSTA_OKUMA_BAS]
    k = adres(kutu)
    if not k:
        parcalar.append("Gönderen kutu karttan okunamadı.")
        tam = False
    elif len(k) > 120 or not _sozsuz(k, sozlukler):
        parcalar.append("Gönderen kutu ekranda.")
        tam = False
    else:
        parcalar.append("Gönderen: %s." % k)
    liste = list(dict.fromkeys(a for a in (adres(x) for x in (alicilar or [])) if a))
    if not liste:
        parcalar.append("Alıcı karttan okunamadı.")
        tam = False
    else:
        okunan = []
        for a in liste[:POSTA_SESLI_ALICI]:
            if len(a) > 120 or not _sozsuz(a, sozlukler):
                tam = False
                okunan.append("bir adres ekranda")
            else:
                okunan.append(a)
        kalan = len(liste) - len(okunan)
        if kalan > 0:
            tam = False
        parcalar.append(("Alıcı: " if len(liste) == 1 else "Alıcılar: ") + ", ".join(okunan) +
                        (" ve %d alıcı daha, ekranda" % kalan if kalan > 0 else "") + ".")
    if konu is None:
        parcalar.append("Konu karttan okunamadı.")
        tam = False
    else:
        kn = _tek_satir(konu)
        if not kn:
            parcalar.append("Konu yok.")
        elif not _sozsuz(kn, sozlukler):
            parcalar.append("Konu ekranda.")
            tam = False
        else:
            if len(kn) > POSTA_KONU_SESLI:
                kn, tam = kn[:POSTA_KONU_SESLI - 1].rstrip() + "… devamı ekranda", False
            parcalar.append("Konu: %s." % kn.rstrip("."))
    metin = " ".join(parcalar)
    son = _son_emniyet(metin, sozlukler)
    return son, tam and son == metin


def duyuru_satiri(kaynak, alicilar, konu, ajan, ad=""):
    """Masadan posta onayının duyuru satırı (konsol; Slack'teki aynı satırı slack_onay.masa_duyuru_mesaji kurar):
    "Masadan sesle onaylandı: <alıcılar>, <konu>, ajan <ad> (<kimlik>)". Gövde hiçbir zaman yazılmaz."""
    ne = "sesle" if kaynak in ("ses", "masa-ses") else "elle"
    a = list(dict.fromkeys(x for x in (adres(y) for y in (alicilar or [])) if x))
    alici = (", ".join(a[:6]) + (" +%d" % (len(a) - 6) if len(a) > 6 else "")) if a else "alıcı karttan okunamadı"
    k = "(konu karttan okunamadı)" if konu is None else (_tek_satir(konu, 160) or "(konu yok)")
    adi = _tek_satir(ad, 64)
    kim = (adi + " (%s)" % ajan) if adi and ajan else (adi or ajan or "?")
    return "Masadan %s onaylandı: %s, %s, ajan %s" % (ne, alici, k, kim)


def posta_govde_kisa(metin, en=POSTA_GOVDE_EN_COK):
    """Masa kartındaki gövde parçası: düz metin, denetim/yön karakterleri ayıklanmış, tek boşluklu, en çok `en` harf."""
    s = _tek_satir(metin)
    return s if len(s) <= en else s[:en - 1].rstrip() + "…"


# ---------------------------------------------------------------------------------------------------- bağlantı durumu
class MasaBaglanti:
    """Tek masa WebSocket'inin onay için tuttuğu durum: hangi kart (hangi özetle) ne zaman gösterildi, hangisi sesle okundu,
    hangisine yanıt verildi, sayfanın bildirdiği ses çalma aralıkları (yankı denetimi). Posta taslağı kartlarının kimliği
    "posta:<tid>"dir; taslak değişince özeti değişir ve gösterim, okuma ve yanıt yeni özet için yeniden gerekir."""

    def __init__(self, kimlik, simdi=time.monotonic):
        self.ajan, self.oturum = kimlik.ajan, kimlik.oturum
        self._simdi = simdi
        self.acilis = simdi()
        self.merhaba = False          # sayfa masa_merhaba yolladı (karşılama ve kart okuma bundan sonra)
        self.kapaniyor = False        # sayfa masa_kapat yolladı
        self.gosterilen = collections.OrderedDict()   # kart kimliği -> (özet, an)
        self.okunan = set()           # (kart kimliği, özet): sesli okuması gönderildi
        self.eksik = set()            # (kart kimliği, özet): okundu ama posta özeti eksik okundu (sesle onay yok)
        self.okunuyor = set()
        self.yanitlanan = set()       # izin kartı: kimlik; posta taslağı: (kimlik, özet)
        self.tts = collections.deque(maxlen=EN_COK_ARALIK)   # [baş, bitiş|None] sayfa saatiyle (ms)
        self.yok_sayilan = 0          # izin listesi dışı ileti sayısı (günlük taşmasın diye)
        self.soyle = collections.deque()                      # masa_soyle istek anları (dakikalık sınır)

    def soyle_izinli(self):
        """Sabit söz isteği bu bağlantıda dakikalık sınırın içinde mi (içindeyse sayılır)."""
        simdi = self._simdi()
        while self.soyle and simdi - self.soyle[0] > 60:
            self.soyle.popleft()
        if len(self.soyle) >= SOYLE_DAKIKADA:
            return False
        self.soyle.append(simdi)
        return True

    def gosterildi(self, kimlik, ozet):
        eski = self.gosterilen.get(kimlik)
        if eski is None or eski[0] != ozet:
            self.gosterilen[kimlik] = (ozet, self._simdi())
            while len(self.gosterilen) > 64:
                self.gosterilen.popitem(last=False)

    def gosterim_suresi(self, kimlik, ozet):
        g = self.gosterilen.get(kimlik)
        return None if g is None or g[0] != ozet else max(0.0, self._simdi() - g[1])

    def kart_kapandi(self, kimlik):
        self.gosterilen.pop(kimlik, None)
        self.okunan = {k for k in self.okunan if k[0] != kimlik}
        self.eksik = {k for k in self.eksik if k[0] != kimlik}

    def okuma_tam(self, kimlik, ozet):
        return (kimlik, ozet) in self.okunan and (kimlik, ozet) not in self.eksik

    def tts_bildir(self, olay, an):
        """Sayfanın "ses çalmaya başladı / bitti" bildirimi. Geçersiz bildirim yok sayılır (False)."""
        if olay not in ("basladi", "bitti") or not _sayi(an):
            return False
        acik = self.tts[-1] if self.tts and self.tts[-1][1] is None else None
        if olay == "basladi":
            if acik is not None:
                acik[1] = max(an, acik[0])
            self.tts.append([an, None])
        elif acik is not None:
            acik[1] = max(an, acik[0])
        return True

    def yanki(self, bas, bit, kuyruk=YANKI_KUYRUK_MS):
        return yanki_var(bas, bit, [(b, e) for b, e in self.tts], kuyruk)


# ---------------------------------------------------------------------------------------------------- ajan başına ayar
VARSAYILAN_AYAR = {"dinleme": True, "hassasiyet": 5}


def ayar_coz(kayit):
    """Saklanan ajan ayarını doğrular; eksik ya da bozuk alan varsayılana döner (varsayılan: dinleme açık, hassasiyet 5)."""
    k = kayit if isinstance(kayit, dict) else {}
    d = k.get("dinleme")
    h = k.get("hassasiyet")
    return {"dinleme": d if isinstance(d, bool) else VARSAYILAN_AYAR["dinleme"],
            "hassasiyet": h if isinstance(h, int) and not isinstance(h, bool) and 1 <= h <= 10 else VARSAYILAN_AYAR["hassasiyet"]}


def ayar_guncelle(eski, istek):
    """Konsoldan gelen değişikliği uygular; geçersiz değer ValueError (Türkçe neden). En az bir alan değişmeli."""
    yeni = ayar_coz(eski)
    if not isinstance(istek, dict):
        raise ValueError("geçersiz istek")
    if "dinleme" not in istek and "hassasiyet" not in istek:
        raise ValueError("dinleme ya da hassasiyet verilmeli")
    if "dinleme" in istek:
        if not isinstance(istek["dinleme"], bool):
            raise ValueError("dinleme true ya da false olmalı")
        yeni["dinleme"] = istek["dinleme"]
    if "hassasiyet" in istek:
        h = istek["hassasiyet"]
        if not isinstance(h, int) or isinstance(h, bool) or not 1 <= h <= 10:
            raise ValueError("hassasiyet 1 ile 10 arasında bir tamsayı olmalı")
        yeni["hassasiyet"] = h
    return yeni


# ---------------------------------------------------------------------------------------------------- alkış mikrofonu (2026-12-01)
# Konsoldaki ajan kartından seçilen kayıt aygıtı: masa-ayar.json'da ajanın kaydında "mikrofon": {"kimlik", "ad"}; alan yoksa
# Windows'un varsayılan kayıt aygıtı (bugünkü davranış). Ajan GET /masa/ayar ile okur; aygıt takılı değilse varsayılanı dinler,
# takılınca ona döner. Seçenekler ajanın bildirdiği listeden gelir (bilgi.masa.mikrofonlar); panel listeye bakmaz (çevrimdışı
# ajan için de seçilebilir). Sınırlar protokol.MikrofonKimlikEnCok / MikrofonAdEnCok ile aynı (UTF-8 bayt).
MIKROFON_KIMLIK_EN_COK = 256
MIKROFON_AD_EN_COK = 160
_DENETIM_KARAKTERI = re.compile(r"[\x00-\x1f\x7f-\x9f]")


def _mikrofon_alani(deger, sinir):
    """Tek alan: metin, kırpılmış, sınır içinde ve denetim karakteri yok; değilse None."""
    if not isinstance(deger, str):
        return None
    d = deger.strip()
    if len(d.encode("utf-8")) > sinir or _DENETIM_KARAKTERI.search(d):
        return None
    return d


def mikrofon_coz(kayit):
    """Saklanan seçim → {"kimlik", "ad"} ya da None (Windows varsayılanı). Bozuk ya da boş kayıt da None."""
    if not isinstance(kayit, dict):
        return None
    k = _mikrofon_alani(kayit.get("kimlik", ""), MIKROFON_KIMLIK_EN_COK)
    a = _mikrofon_alani(kayit.get("ad", ""), MIKROFON_AD_EN_COK)
    if k is None or a is None or not (k or a):
        return None
    return {"kimlik": k, "ad": a}


def mikrofon_istegi(deger):
    """Konsoldan gelen seçim (/api/masa/ayar "mikrofon"): null ya da "" → None (Windows varsayılanı); {"kimlik", "ad"} doğrulanır.
    Geçersizse ValueError (Türkçe neden)."""
    if deger is None or deger == "":
        return None
    if not isinstance(deger, dict):
        raise ValueError("mikrofon {kimlik, ad} ya da null olmalı")
    for alan, sinir in (("kimlik", MIKROFON_KIMLIK_EN_COK), ("ad", MIKROFON_AD_EN_COK)):
        v = deger.get(alan, "")
        if not isinstance(v, str):
            raise ValueError("mikrofon %s metin olmalı" % alan)
        if len(v.strip().encode("utf-8")) > sinir:
            raise ValueError("mikrofon %s en çok %d bayt olabilir" % (alan, sinir))
        if _DENETIM_KARAKTERI.search(v):
            raise ValueError("mikrofon %s denetim karakteri içeremez" % alan)
    m = mikrofon_coz(deger)
    if m is None:
        raise ValueError("mikrofon kimliği ya da adı verilmeli")
    return m


# ---------------------------------------------------------------------------------------------------- ajan izinleri (2026-12-01)
# Sahibinin kararı: her ajanın Maestro'ya söz/komut gönderip gönderemeyeceği MERKEZDE saklanır (ajanlar.json "izinler":
# {masa, dinleme, el}) ve merkez + panel tarafından zorlanır; ajana güvenilmez. Panel izni merkezin ajan listesinin
# (GET /yerel/ajanlar) satırından okur. Satırda alan yoksa (eski merkez) ya da ajan listede yoksa "hepsi açık" sayılır:
# birincil kapı merkezdir (izin kapalı ajana bilet vermez, biletleri ve masa bağlantılarını keser); panel ikinci kapıdır.
# 2026-12-11 (göstererek öğretme): "ogretme" = Maestro bu cihazda sahibinin tarayıcıda gösterdiği işi
# kaydedebilir mi. Varsayılan KAPALI (eski merkezde de kapalı sayılır); kapıyı merkez tutar (403 ogretme_kapali).
IZIN_ADLARI = ("masa", "dinleme", "el", "ogretme")
VARSAYILAN_IZIN = {"masa": True, "dinleme": True, "el": True, "ogretme": False}
KAPANIS_IZIN = 4011         # masa izni kapanınca açık masa bağlantısının kapanış kodu (merkezin KapanisMasaBilet'i; "izin_kapali")


def izin_bilinir(kayit):
    """Merkezin ajan satırı izinleri taşıyor mu (yeni merkez)."""
    return isinstance(kayit, dict) and isinstance(kayit.get("izinler"), dict)


def izin_coz(kayit):
    """Ajan satırından izinler {masa, dinleme, el} (bool). Alan yoksa ya da satır yoksa hepsi açık (eski merkez); alan var ama
    bir değer bool değilse o izin KAPALI sayılır (bozuk veri açılmaz)."""
    if not izin_bilinir(kayit):
        return dict(VARSAYILAN_IZIN)
    iz = kayit["izinler"]
    return {ad: iz.get(ad) is True for ad in IZIN_ADLARI}


def etkin_dinleme(eski_dinleme, izin):
    """Ajanın gerçekten dinleyip dinlemeyeceği (GET /masa/ayar "dinleme"; 0.7.13 ajanı yalnız bunu okur): panelin eski ajan
    başına dinleme ayarı (taşınana dek; yoksa açık) VE masa izni VE dinleme izni."""
    return eski_dinleme is not False and izin.get("masa") is True and izin.get("dinleme") is True


def izin_istegi(istek):
    """Konsoldan gelen izin değişikliği (/api/ag/izin): yalnız verilen izinler; değer bool olmalı, en az biri verilmeli.
    Geçersizse ValueError (Türkçe neden)."""
    if not isinstance(istek, dict):
        raise ValueError("geçersiz istek")
    secim = {}
    for ad in IZIN_ADLARI:
        if ad in istek:
            if not isinstance(istek[ad], bool):
                raise ValueError("%s true ya da false olmalı" % ad)
            secim[ad] = istek[ad]
    if not secim:
        raise ValueError("masa, dinleme, el ya da ogretme verilmeli")
    return secim


def izin_ozeti(izin, adlar=IZIN_ADLARI):
    """Günlük için kısa özet: "masa=kapalı dinleme=açık"."""
    return " ".join("%s=%s" % (ad, "açık" if izin.get(ad) else "kapalı") for ad in adlar if ad in izin)


# ---------------------------------------------------------------------------------------------------- ayarlar
VARSAYILAN_KARSILAMA = "Merhaba efendim, bu bilgisayarın kullanımını devraldım."
VARSAYILAN_SESSIZLIK_SN = 60
NONCE_RE = re.compile(r"[A-Za-z0-9_-]{8,64}")
_DENETIM = re.compile(r"[\x00-\x1f\x7f​-‏‪-‮⁠-⁩﻿]")


def karsilama_coz(metin):
    m = " ".join(str(metin or "").split())
    return m if m and len(m) <= 200 and not _DENETIM.search(m) else VARSAYILAN_KARSILAMA


def sessizlik_coz(deger):
    try:
        n = int(str(deger).strip())
    except (TypeError, ValueError):
        return VARSAYILAN_SESSIZLIK_SN
    return n if 10 <= n <= 3600 else VARSAYILAN_SESSIZLIK_SN


# ---------------------------------------------------------------------------------------------------- sabit masa sözleri (Aşama 8.3)
# Sayfanın masa_soyle {kod} ile panele söyletebildiği SABİT cümleler (keyfi metin söyletilemez). Veda: "bilgisayarı bırak"
# sözünde ve ikinci çift alkışta pencere kapanmadan önce (karşılamanın üslubuyla); ayar MAESTRO_MASA_VEDA. Kamera cümleleri
# "kamera ile kontrolü aç/kapat" sözünün yanıtıdır (ajanın masa_kamera_durum'una göre): "kamera_yok" yalnız kamerası
# olmayan (eski sürüm) ajanda; "kamera_hazirlaniyor" ilk açılışta el takibi dosyaları indirilirken.
VARSAYILAN_VEDA = "Kontrol sizde, efendim."
SABIT_SOZLER = {
    "kamera_yok": "Kamera ile kontrol bu sürümde yok; kamera kapalı.",
    "kamera_hazirlaniyor": "El takibi dosyaları indiriliyor; biraz sürebilir.",
    "kamera_acildi": "Kamera açık. Açık avucunuzu gösterin.",
    "kamera_kapandi": "Kamera kapalı.",
    "kamera_hata": "Kamera açılamadı.",
    # 2026-12-01: el izni merkezden (konsoldaki ajan kartından) kapalı; ajan masa_kamera_durum {durum: "izin_yok"} yollar.
    "kamera_izin_yok": "Bu bilgisayarda kamera ile kontrol kapalı; konsoldaki ajan kartından açılır.",
}
SOYLE_KODLARI = ("veda",) + tuple(SABIT_SOZLER)
SOYLE_DAKIKADA = 8          # bir masa bağlantısı dakikada en çok bu kadar sabit söz isteyebilir


def veda_coz(metin):
    m = " ".join(str(metin or "").split())
    return m if m and len(m) <= 120 and not _DENETIM.search(m) else VARSAYILAN_VEDA


def soyle_metni(kod, veda=VARSAYILAN_VEDA, sozlukler=()):
    """masa_soyle kodunun cümlesi; bilinmeyen kod "". Cümle bir onay/ret/kapat ya da yerel söz içeriyorsa söylenmez ("";
    Maestro'nun sesi hiçbir koşulda bir sözlük sözü söylemez: ayarlı veda bile)."""
    if kod == "veda":
        metin = veda_coz(veda)
    else:
        metin = SABIT_SOZLER.get(kod) if isinstance(kod, str) else None
    if not metin:
        return ""
    return metin if _sozsuz(metin, sozlukler) else ""


# Panelin KENDİSİNİN (sayfa isteyemez: SOYLE_KODLARI'nda yok) bir masa bağlantısına söylettiği sabit cümleler (2026-12-01).
# Ekransız ses terminalinden (SENSEI) gelen turda onay kartı çıkınca: bildirim gittiyse "telefonunuza gönderdim", hiçbir
# aboneye gitmediyse konsolu ve Slack'i söyler (gönderilmeyen bildirime "gönderdim" denmez). Keyfi metin söyletilmez.
PANEL_SOZLERI = {
    "onay_telefonda": "Bunun için onayınız gerekiyor; telefonunuza gönderdim.",
    "onay_konsolda": "Bunun için onayınız gerekiyor; konsoldan ya da Slack'ten onaylayın.",
    # Maestro↔SENSEI devri bir turda sınırı aştı (hitapla devir, 2026-12-01): panel turu keser ve bunu söyler.
    "devir_siniri": "Bu işte SENSEI'yle çok kez el değiştirdik; burada durdum. Nasıl devam edeyim, efendim?",
}


def panel_soz_metni(kod, sozlukler=()):
    metin = PANEL_SOZLERI.get(kod) if isinstance(kod, str) else None
    return metin if metin and _sozsuz(metin, sozlukler) else ""


# ---------------------------------------------------------------------------------------------------- tur kaynağı (2026-12-01)
# Sahibinin kararı: masadan (özellikle onay veremeyen ses terminali SENSEI'den) gelen turda otomatik onay yalnız gündelik işlere
# (A sınıfı: televizyon, ekrana bakma, adlı kısayollar, dosya, uyandırma, kilitleme) uygulanır; gerisi kart ister. Hangi masa
# bağlantısının "sınırlı" sayılacağı ajan yeteneğinden gelir, ayarla değişir (MAESTRO_MASA_OTO_SINIRLI):
#   boş / "yetenek"  masa_yerel yetenekli ajan (SENSEI gibi onay veremeyen ses terminali) ya da ajan listesinde bulunamayan ajan
#   "hepsi"          her masa bağlantısı (Ana PC masa penceresi dahil)
#   "kapali" / "0"   hiçbiri (eski davranış)
#   "aj_..|aj_.."    yalnız bu ajanlar
SINIRLI_YETENEK = "masa_yerel"


def oto_sinirli_mi(ajan, ayar, ajan_kaydi):
    """Bu ajanın masa bağlantısından gelen turda otomatik onay gündelik işlerle mi sınırlı. `ajan_kaydi`: merkezin listesindeki
    kayıt (dict) ya da None (bulunamadı: yetenek kipinde sınırlı sayılır; bilinmeyen ajan güvenli yöne)."""
    d = " ".join(str(ayar or "").split()).lower()
    if d in KAPALI_DEGERLER:
        return False
    if d == "hepsi":
        return True
    if d and d != "yetenek":
        return str(ajan) in {x.strip() for x in re.split(r"[|,\s]+", d) if AJAN_RE.fullmatch(x.strip())}
    if not isinstance(ajan_kaydi, dict):
        return True
    b = ajan_kaydi.get("bilgi") if isinstance(ajan_kaydi.get("bilgi"), dict) else {}
    y = b.get("yetenekler") if isinstance(b.get("yetenekler"), list) else []
    return SINIRLI_YETENEK in y


_ETIKET_RE = re.compile(r"[^\w .'-]+")


def kaynak_etiketi(ad, ajan):
    """Masadan gelen sözün Claude'a giden metnindeki kaynak etiketi: "[SENSEI] " gibi (ajanın adı; yoksa kimliği). Köşeli
    parantez, denetim karakteri ve satır sonu atılır, en çok 32 harf."""
    a = " ".join(_ETIKET_RE.sub(" ", str(ad or "")).split())[:32].strip()
    if not a:
        a = str(ajan) if AJAN_RE.fullmatch(str(ajan or "")) else "masa"
    return "[%s] " % a


_SES_ID_RE = re.compile(r"[A-Za-z0-9]{8,40}")


def ses_haritasi_coz(metin):
    """MAESTRO_MASA_SESLERI ("aj_..=SES_ID|aj_..=SES_ID"): ajan → ElevenLabs ses kimliği. Geçersiz girdi atlanır."""
    h = {}
    for parca in re.split(r"[|,\s]+", str(metin or "")):
        if "=" not in parca:
            continue
        ajan, ses = (x.strip() for x in parca.split("=", 1))
        if AJAN_RE.fullmatch(ajan) and _SES_ID_RE.fullmatch(ses):
            h[ajan] = ses
    return h


# ---------------------------------------------------------------------------------------------------- gündelik işler (A sınıfı)
# Sahibinin 2026-12-01 kararıyla kartsız olan işler (Pi'deki ~/maestro/.claude/settings.json allow satırları). Sınırlı turda otomatik onay YALNIZ buna uyan karta uygulanır;
# izin listesiyle aynı sınıfı tanımlar ama ondan bağımsızdır (kart, izin listesine uymayan bir yazımla gelmiş olabilir:
# tek tırnaklı ajan adı gibi). Bilerek dar: kabuk işleci, değişken, yönlendirme, merkez/veri bayrağı, üzerine yazma,
# dosyayı açma (--ac), hedef klasör seçimi yoksa ve komut tam olarak tanınıyorsa True. fare ve klavye (ajan 0.7.11
# yayınlanınca kartsız olacak) ile adim / adim-onayli (ajan 0.9.0) burada YOK: sınırlı turda kart ister.
GUNDELIK_TV = frozenset({"liste", "durum", "uygulamalar", "bul", "ekran", "tus", "ac", "kapat", "ses", "uyut", "uyandir",
                         "baglanti", "yaz"})
GUNDELIK_KISAYOL = frozenset({"ses_ac", "ses_kis", "ses_sessiz", "ses_ayarla", "ses_durum", "medya_oynat_duraklat",
                              "medya_sonraki", "medya_onceki", "masaustu_goster", "ekran_kapat", "parlaklik",
                              "uygulama_degistir", "pencere_kucult", "pencere_tam_ekran", "adres_ac"})
GUNDELIK_PENCERE = frozenset({"odakla", "kucult", "tasi", "monitor", "sonraki_monitor", "onceki_monitor", "buyut", "geri",
                              "boyut", "yasla_sol", "yasla_sag", "yasla_ust", "yasla_alt"})
GUNDELIK_YALIN = frozenset({"ekran", "pencereler", "ogeler", "oturumlar", "uyandir", "kilitle"})
INDIR_PI_HEDEF = os.path.join(os.path.expanduser("~"), "maestro", "gelen", "")          # panel kullanıcısının gelen klasörü
_INDIR_PI_KISA = re.compile(r"(?:^|\s)~/maestro/gelen/(?=\s|$)")                        # tırnaksız ~: kabuk aynı yola açar (tırnaklıysa açmaz)
_KABUK_ISLECI = re.compile(r"[;&|`$<>(){}\\\n\r]")
# değer alan bayraklar (maestro-ajan girdi/dosya/tv komutları); bool bayraklar değer almaz
_DEGERLI = frozenset({"--kaynak", "--zaman-asimi", "--oturum", "--yon", "--sessiz", "--metin", "--hedef", "--hedef-arg",
                      "--monitor", "--bolge", "--olcek", "--en-buyuk", "--kalite", "-o", "--tutamac", "--baslik", "--surec",
                      "--x", "--y", "--genislik", "--yukseklik", "--ajan", "--kaynak-ajan", "--uzerinden", "--ag", "--bekle",
                      "--sure", "--tekrar", "--uygulama", "--n", "--ara", "--en-cok"})
_YASAK_BAYRAK = re.compile(r"-{1,2}(merkez|veri|ustune-yaz|ac|hedef-yol)(=.*)?")


def _bayrak_adi(t):
    return "--" + t.lstrip("-").split("=", 1)[0] if t.startswith("-") and len(t) > 1 and not re.match(r"-[0-9]", t) else ""


def _konumsal(tokenler):
    """Bayrakları (değerleriyle) ayıklar; (konumsal, bayrak adları) döner. "--" sonrası hepsi konumsaldır."""
    kon, bay, i = [], [], 0
    while i < len(tokenler):
        t = tokenler[i]
        if t == "--":
            kon.extend(tokenler[i + 1:])
            break
        ad = _bayrak_adi(t)
        if ad:
            bay.append(ad)
            if "=" not in t and (ad in _DEGERLI or t == "-o"):
                i += 1
            i += 1
            continue
        kon.append(t)
        i += 1
    return kon, bay


def gundelik_mi(arac, komut):
    """Kart, sahibinin kartsız saydığı gündelik sınıfta mı (A). Yalnız Bash ve yalnız `maestro-ajan`."""
    if str(arac or "") != "Bash" or not isinstance(komut, str) or not komut.strip() or _KABUK_ISLECI.search(komut):
        return False
    try:
        t = shlex.split(komut)
    except ValueError:
        return False
    if len(t) < 3 or t[0] != "maestro-ajan":
        return False
    if any(_YASAK_BAYRAK.fullmatch(x) for x in t):
        return False
    alt, kalan = t[1], t[2:]
    kon, bay = _konumsal(kalan)
    if alt in GUNDELIK_YALIN:
        return True
    if alt == "tv":
        return bool(kon) and kon[0] in GUNDELIK_TV
    if alt == "kisayol":
        if len(kon) < 2 or len(kon) > 3 or kon[1] not in GUNDELIK_KISAYOL:
            return False
        if kon[1] == "adres_ac":
            return False if len(kon) != 2 else _http_adresi(_bayrak_degeri(kalan, "--hedef"))
        return "--hedef" not in bay and "--hedef-arg" not in bay and "--metin" not in bay
    if alt == "pencere":
        return len(kon) == 2 and kon[1] in GUNDELIK_PENCERE
    if alt == "dosya":
        if not kon:
            return False
        if kon[0] in ("al", "aktar"):
            return True
        if kon[0] == "gonder":
            return "--hedef" not in bay
        if kon[0] == "indir-pi":
            return len(kon) == 3 and kon[1].startswith("s3://") and (
                kon[2] == INDIR_PI_HEDEF or kon[2] == "~/maestro/gelen/" and bool(_INDIR_PI_KISA.search(komut)))
    return False


# ---------------------------------------------------------------------------------------------------- hitap ve karakter (2026-12-01)
# Sahibinin kararı: dinleyen, uyandırılan cihazın mikrofonudur; turu kimin
# yanıtlayacağını HİTAP belirler. "Sensei, …" → SENSEI karakteri (yanıt SENSEI'nin sesiyle, mümkünse SENSEI cihazında);
# "Maestro, …" → Maestro. Hitap yoksa o cihazda son konuşulan karakter sürer; KARAKTER_SURESI_SN sonra cihazın sahibi
# karaktere döner (SENSEI cihazında SENSEI, Ana PC penceresinde ve konsolda Maestro). Yazımlar düzlenmiş biçimdedir
# (soz_duzle: Türkçe harf ASCII'ye); tanıyıcının sık yanlış yazımları dahildir.
KARAKTERLER = ("maestro", "sensei")
HITAP_SOZLERI = {
    "maestro": HITAPLAR,
    "sensei": ("hey sensei", "sensei", "sensey", "sensi", "senseyi", "sensay", "sen sei"),
}
KARAKTER_SURESI_SN = 120
# Hitap sözcüğünü ek izlerse (kesme işareti düzlemede boşluk olur: "Sensei'ye söyle" → "sensei ye soyle") söz hitap
# değil, o karakterden SÖZ EDİLEN bir cümledir ("SENSEI'nin ekranını aç"): hitap sayılmaz.
_HITAP_EKLERI = frozenset({"ye", "ya", "yi", "yu", "e", "a", "i", "u", "nin", "nun", "in", "un", "de", "da", "den", "dan",
                           "te", "ta", "ten", "tan", "le", "la", "yle", "yla", "ce", "ca", "cim", "cum", "ler", "lar"})
_HITAP_ADAYLARI = sorted(((k, tuple(h.split())) for k, hs in HITAP_SOZLERI.items() for h in hs), key=lambda x: -len(x[1]))


# Baştaki ad ÖZNE olabilir (2026-12-02 sınaması K3: "SENSEI şu an sessiz kipte mi?" hitap sayılıp sonraki 2 dakika SENSEI
# ağzından yanıtlandı). Ad virgülsüz başta ve ardından yalnız cihazın durumunu soran 3. kişi yüklem geliyorsa ("… sessiz kipte
# mi", "… açık mı", "… çalışıyor mu", "… ne durumda") söz o karakterden SÖZ EDER: hitap değildir. 2. kişi ("… sessiz kipte
# misin", "… saat kaç", "… televizyonu aç") ve virgüllü seslenme ("Sensei, sessiz kipte mi?") hitaptır. Bilerek dar: başka bir
# öznesi olan soru ("Sensei hava güzel mi") hitap kalır.
_OZNE_DOLGU = ("su an", "simdi", "hala", "acaba", "gercekten", "bu arada")
_OZNE_YUKLEM = re.compile(
    r"(?:(?:sessiz (?:kipte|kipde|modda|modunda)|sessizde|acik|kapali|cevrimici|cevrimdisi|online|offline|bagli|uyanik|uykuda|hazir|"
    r"mesgul|ayakta|aktif|etkin|calisir durumda|calisiyor|konusuyor|dinliyor|acildi|kapandi|uyudu|uyandi|yanit veriyor)"
    r" (?:mi|mu|midir|mudur|miydi|muydu)|ne durumda|nerede|ne yapiyor|[a-z]+(?:iyor|uyor|di|du|ti|tu|mis|mus|acak|ecek) (?:mi|mu|miydi|muydu))")


def _ozne_mi(kalan):
    """Hitap adından sonraki (düzlenmiş) sözcükler yalnız cihazın durumunu soran 3. kişi yüklem mi."""
    s = " ".join(kalan)
    degisti = True
    while degisti:
        degisti = False
        for d in _OZNE_DOLGU:
            if s.startswith(d + " "):
                s, degisti = s[len(d) + 1:], True
    return bool(_OZNE_YUKLEM.fullmatch(s))


def _baslik_noktalama(metin, n):
    """Özgün sözde baştaki n sözcüğün hemen ardından virgül, ünlem ya da iki nokta var mı ("Sensei, …": açık seslenme)."""
    return bool(re.match(r"\W*" + r"\W+".join([r"[^\W_]+"] * n) + r"\s*[,!:;]", unicodedata.normalize("NFC", str(metin or ""))))


def hitap_coz(metin):
    """Söz bir hitapla başlıyor ya da bitiyorsa karakter ("maestro" | "sensei"), değilse None. Baştaki hitap öncelikli.
    "Sensei, televizyonu aç" → sensei; "televizyonu aç Maestro" → maestro; "Sensei'ye söyle …" → None (söz edilen);
    "SENSEI şu an sessiz kipte mi?" → None (özne; 2026-12-02 sınaması K3)."""
    k = soz_duzle(metin).split()
    if not k:
        return None
    for kr, p in _HITAP_ADAYLARI:
        n = len(p)
        if len(k) >= n and tuple(k[:n]) == p and (len(k) == n or k[n] not in _HITAP_EKLERI):
            if len(k) > n and not _baslik_noktalama(metin, n) and _ozne_mi(k[n:]):
                return None
            return kr
    for kr, p in _HITAP_ADAYLARI:
        n = len(p)
        if len(k) > n and tuple(k[-n:]) == p:
            return kr
    return None


def sensei_ajani_mi(ajan, ajan_kaydi=None, ayar=""):
    """Ajan SENSEI cihazı mı: ayar (MAESTRO_SENSEI_AJAN = aj_…) verilmişse ona eşitlik, yoksa ajanın adı "SENSEI"."""
    a = str(ayar or "").strip()
    if AJAN_RE.fullmatch(a):
        return str(ajan) == a
    ad = ajan_kaydi.get("ad") if isinstance(ajan_kaydi, dict) else ""
    return soz_duzle(ad) == "sensei"


def cihaz_sahibi(ajan, ajan_kaydi=None, ayar=""):
    """Cihazın varsayılan karakteri: SENSEI cihazında "sensei", öbür masa pencerelerinde ve konsolda (ajan None) "maestro"."""
    return "sensei" if ajan and sensei_ajani_mi(ajan, ajan_kaydi, ayar) else "maestro"


def karakter_sec(hitap, onceki, simdi, varsayilan, sure=KARAKTER_SURESI_SN):
    """Turun karakteri ve nedeni: hitap varsa o ("hitap"); yoksa bu cihazda son konuşulan karakter `sure` sn içindeyse o
    ("surdu"); değilse cihazın sahibi ("varsayilan"). `onceki`: (karakter, an) ya da None."""
    if hitap in KARAKTERLER:
        return hitap, "hitap"
    if isinstance(onceki, tuple) and len(onceki) == 2 and onceki[0] in KARAKTERLER and _sayi(onceki[1]) \
            and 0 <= simdi - onceki[1] <= sure:
        return onceki[0], "surdu"
    return (varsayilan if varsayilan in KARAKTERLER else "maestro"), "varsayilan"


def karakter_etiketi(karakter):
    """Claude'a giden söz etiketi: SENSEI'ye hitap edilen turda "[SENSEI'ye]", Maestro'da boş (eski biçim)."""
    return "[SENSEI'ye]" if karakter == "sensei" else ""


def karakter_sesleri_coz(metin):
    """MAESTRO_KARAKTER_SESLERI ("sensei=SES_ID|maestro=SES_ID"): karakter → ElevenLabs ses kimliği; geçersiz girdi atlanır."""
    h = {}
    for parca in re.split(r"[|,\s]+", str(metin or "")):
        if "=" not in parca:
            continue
        k, ses = (x.strip() for x in parca.split("=", 1))
        if k.lower() in KARAKTERLER and _SES_ID_RE.fullmatch(ses):
            h[k.lower()] = ses
    return h


def karakter_sesi(karakter, karakter_sesleri, cihaz_sesi=None):
    """Turun ses kimliği (None: panelin varsayılan sesi). Önce karakterin sesi (MAESTRO_KARAKTER_SESLERI), yoksa karakterin
    cihazının ajan başına sesi (MAESTRO_MASA_SESLERI; çağıran verir: SENSEI karakterinde SENSEI cihazının, Maestro'da
    sorulan cihaz Maestro'nunsa onun sesi). SENSEI cihazında "Maestro, …" SENSEI'nin sesiyle çalmaz."""
    return (karakter_sesleri or {}).get(karakter) or cihaz_sesi or None


def ses_karakteri(karakter, ses_id):
    """Turun sesi kimin sesi (2026-12-03, tur günlüğü ve sohbet etiketi `ses_karakter`): karakterin kendi sesi bulunduysa
    karakter; bulunmadıysa "maestro" (panelin varsayılan sesi MAESTRO_SES Maestro'nun sesidir: SENSEI karakterine ses
    tanımlı değilse SENSEI de Maestro'nun sesiyle konuşur)."""
    return karakter if ses_id and karakter in KARAKTERLER else "maestro"


# Çift söz (2026-12-01): iki masa bağlantısı (ör. Ana PC penceresi ve SENSEI) aynı sözü CIFT_SN içinde ve yüksek benzerlikle
# gönderirse tek tur sayılır. Kazanan ilk gelendir; söz hitaplıysa hitap edilen karakterin cihazı kazanır.
CIFT_SN = 2.0
CIFT_ESIK = 0.8


def soz_benzerligi(a, b):
    """İki sözün benzerliği 0..1 (düzlenmiş metinler; tanıyıcının küçük farklarına toleranslı)."""
    x, y = soz_duzle(a), soz_duzle(b)
    if not x or not y:
        return 0.0
    if x == y:
        return 1.0
    return difflib.SequenceMatcher(None, x, y, autojunk=False).ratio()


def cift_bul(son_sozler, ajan, metin, an, sure=CIFT_SN, esik=CIFT_ESIK):
    """Yeni söz, BAŞKA bir ajandan son `sure` sn içinde gelmiş benzer bir sözün eşi mi: eşleşen en yeni kayıt ya da None.
    `son_sozler`: {"ajan", "metin", "an", ...} sözlükleri (an: monotonic sn)."""
    en = None
    for k in son_sozler:
        if not isinstance(k, dict) or k.get("ajan") == ajan or not _sayi(k.get("an")):
            continue
        if 0 <= an - k["an"] <= sure and soz_benzerligi(k.get("metin"), metin) >= esik:
            if en is None or k["an"] > en["an"]:
                en = k
    return en


def cift_kazanan(ilk_ajan, ikinci_ajan, hitap, sahip):
    """Çift sözde hangisi tur olur: ("ilk" | "ikinci", neden). `sahip(ajan)`: o cihazın karakteri. Hitap edilen karakter
    yalnız ikincinin cihazının sahibiyse ikinci kazanır ("hitap"); değilse ilk gelen ("ilk_gelen")."""
    if hitap in KARAKTERLER and sahip(ikinci_ajan) == hitap and sahip(ilk_ajan) != hitap:
        return "ikinci", "hitap"
    return "ilk", "ilk_gelen"


CIFT_METNI = {"ilk_gelen": "Bu söz başka bir cihazda da duyuldu; orada yanıtlanıyor.",
              "hitap": "Bu söz hitap edilen cihazda yanıtlanıyor."}

# Maestro↔SENSEI devri (2026-12-01): bir turda ana ajanın `sensei` alt ajanına verdiği iş sayısı bu sınırı aşarsa panel
# turu keser ve PANEL_SOZLERI["devir_siniri"]'ni söyler (ayar MAESTRO_SENSEI_DEVIR, 1..10).
SENSEI_DEVIR_EN_COK = 3


def devir_siniri_coz(deger):
    try:
        n = int(str(deger).strip())
    except (TypeError, ValueError):
        return SENSEI_DEVIR_EN_COK
    return n if 1 <= n <= 10 else SENSEI_DEVIR_EN_COK


def _bayrak_degeri(tokenler, ad):
    for i, t in enumerate(tokenler):
        if t == "--":
            break
        if _bayrak_adi(t) == ad:
            if "=" in t:
                return t.split("=", 1)[1]
            return tokenler[i + 1] if i + 1 < len(tokenler) else ""
    return ""


def _http_adresi(s):
    """Yalnız http/https, makine adı var, boşluk ve denetim karakteri yok, en çok 2048 harf (ajandaki adres_ac kuralı)."""
    s = str(s or "")
    if not s or len(s) > 2048 or re.search(r"[\s\x00-\x1f\x7f]", s):
        return False
    try:
        u = urlsplit(s)
    except ValueError:
        return False
    return u.scheme in ("http", "https") and bool(u.hostname)


# ---------------------------------------------------------------------------------------------------- araya girme (2026-12-01)
# Üç kademeli araya girme (belgeler/arastirma/dogal-konusma.md B2): asistan konuşurken kullanıcı konuşursa (1) şüphe: ses kısılır,
# (2) doğrulama: döküm kesme sözüyse ya da en az iki sözcüğün hepsi geri bildirim değilse ses durur, söz yeni tur olur,
# (3) geri alma: yalnız geri bildirim, sözcüksüz ses ya da boş döküm ise ses kaldığı yerden geri açılır. TEK KAYNAK burasıdır:
# sayfa listeleri masa_durum'un (masada) ve araya_ayar'ın (konsolda) `araya` alanından alır; konsol.js ARAYA-SAF bölümündeki
# arayaSinifla bu araya_sinifla ile aynı örneklerle sınanır (sunucu/posta/araya_ornekleri.json). Kip: MAESTRO_ARAYA_GIRME =
# eski | uc_kademe (varsayılan uc_kademe; yalnız Ana PC penceresi ve konsol; SENSEI istemcisi kendi kuralıyla çalışır).
# Eski durdurma sözleri (konsol.js DUR_SOZ, DUR_OBEK) kesme listesindedir; "tamam" artık geri bildirimdir (kesmez), "tamam
# yeter", "tamam dur" ve "tamam tamam" keser.
GERI_BILDIRIM_SOZLERI = ("hı hı", "hıhı", "hı", "ıhı", "evet", "tamam", "peki", "anladım", "aynen", "tabii", "tabi", "olur",
                         "doğru", "ha", "he", "hmm", "hm", "ııı", "ıı", "öyle mi", "güzel", "iyi", "tamamdır", "ya", "haa")
# Sözcük olmayan geri bildirim sesleri: art arda söylenmeleri ("hı hı") yine geri bildirimdir. Öbür geri bildirim sözcüklerinin
# tekrarı ("tamam tamam", "evet evet") sabırsızlıktır: keser.
SOZCUKSUZ_SESLER = ("hı", "hıhı", "ıhı", "ha", "he", "hmm", "hm", "ııı", "ıı", "haa", "ya")
KESME_SOZLERI = ("dur", "durdur", "bekle", "bir dakika", "bir saniye", "sus", "yeter", "yeter artık", "tamam yeter", "dur bir",
                 "hayır", "yok", "iptal", "pardon", "dinle", "kes", "stop", "tekrar", "yavaş", "dur dur")
# Asistanın son cümlesi soruyken bu kısa yanıtlar kesinti değil CEVAPTIR: ses kesilmez, çalma bitince yanıt olarak gönderilir.
CEVAP_SOZLERI = ("evet", "hayır", "tamam", "olur", "peki", "yok", "tabii", "tabi", "aynen", "doğru", "evet lütfen", "hayır gerek yok",
                 "tamamdır", "olmaz", "istemiyorum", "istiyorum", "lütfen")
# 2026-12-02 akşam (sahibinin kararı): varsayılan "hitap": Maestro konuşurken (kendi hoparlöründen de) YALNIZ durdurma sözü
# ve hitap keser (DURDURMA_SOZLERI + "Maestro"/"Sensei", çift alkış); ses kısılmaz (sıradan söz, "hı hı", uzun cümle Maestro'yu
# bölmesin), söz Maestro'nun metninden hizalanarak ayıklanır (kapi_karar, kip hitap). "uc_kademe" ve "eski" seçenek.
ARAYA_KIPLERI = ("hitap", "eski", "uc_kademe")
# İlk koruma (2026-12-01; belgeler/arastirma/dogal-konusma.md B2/B3): asistan konuşmaya başladıktan sonraki ilk_koruma_ms içinde sıradan
# ses ve söz araya girme sayılmaz (tarayıcının yankı gidericisi henüz oturmamıştır; kullanıcının cümlesinin kuyruğu ve
# asistanın kendi yankısı yanlış tetikliyordu): ses kısılmaz, uzun konuşma kesmez, sorunun cevabı beklenmez. O sürede yalnız
# açık durdurma sözü (DURDURMA_SOZLERI) ya da hitap ("Maestro", "Sensei") keser; çift alkış sayfanın araya girme makinesine
# girmez, koruma onun yolunu değiştirmez. Konuşmanın başı: ses çalmıyorken gelen ilk parça; ilk_bosluk_ms'den kısa ara (parçalar arası) aynı konuşmadır.
# Ayar MAESTRO_ARAYA_ILK_SN (saniye, 0..10, ondalık olabilir; 0 kapatır; varsayılan ARAYA_ILK_SN).
ARAYA_ILK_SN = 3.0
DURDURMA_SOZLERI = ("dur", "durdur", "dur dur", "sus", "yeter", "yeter artık", "kes", "stop")
# Sahibinin kesin kararı (2026-12-02 akşam): "Maestro nerede konuşursa konuşsun dur, tamam, maestro, yeter sadece bunlar
# durdursun." Hitap kuralının (kapı: uzak uç; yerel araya girme: hitap kipi) listesi TEK KAYNAK burası: DURDURMA_SOZLERI
# + "tamam" (+ hitaplar "Maestro"/"Sensei"); sayfalar araya ayarının `dur_hitap` alanından alır. MAESTRO_DURDURMA_SOZLERI
# ("a|b"; sozluk_coz kuralı) listeye EKLENİR. "tamam" Maestro'nun kendi cümlesinde geçiyorsa yankısı kesmez (kapi_ayir
# çıkarır); soru çalarken kısa cevaptır (ses durur, cevap tura gider). uc_kademe kipi kendi listesiyle (DURDURMA_SOZLERI,
# "tamam" orada geri bildirimdir) değişmeden kalır.
HITAP_DURDURMA_SOZLERI = DURDURMA_SOZLERI + ("tamam",)


def durdurma_sozleri(al):
    return HITAP_DURDURMA_SOZLERI + tuple(x for x in sozluk_coz(al("MAESTRO_DURDURMA_SOZLERI"), ()) if x not in HITAP_DURDURMA_SOZLERI)
ARAYA_SURELER = {"suphe_ms": 120, "dogrulama_ms": 700, "uzun_ms": 1200, "geri_ms": 1200, "kis_oran": 0.25, "kis_rampa_ms": 80,
                 "acma_rampa_ms": 300, "dur_sonum_ms": 120, "yanki_oran": 0.6, "ilk_koruma_ms": int(ARAYA_ILK_SN * 1000),
                 "ilk_bosluk_ms": 1000}


def araya_kipi(deger):
    d = " ".join(str(deger or "").split()).lower()
    return d if d in ARAYA_KIPLERI else "hitap"


def araya_ilk_coz(deger):
    """MAESTRO_ARAYA_ILK_SN → saniye (0..10; "1,5" olur; geçersiz ya da boşsa ARAYA_ILK_SN)."""
    try:
        n = float(str(deger).strip().replace(",", "."))
    except (TypeError, ValueError):
        return ARAYA_ILK_SN
    return n if math.isfinite(n) and 0 <= n <= 10 else ARAYA_ILK_SN


def araya_ayari(al):
    """Sayfaya giden araya girme ayarı (masa_durum.araya ve konsolun araya_ayar olayı): kip, listeler, süreler; 2026-12-02'den
    beri yankı süzgecinin eşikleri de (yanki_suzgec; mikrofon kapısı ve içerik süzgeci aynı listeleri kullanır)."""
    sure = dict(ARAYA_SURELER, ilk_koruma_ms=int(round(araya_ilk_coz(al("MAESTRO_ARAYA_ILK_SN")) * 1000)))
    return {"kip": araya_kipi(al("MAESTRO_ARAYA_GIRME")), "geri_bildirim": list(GERI_BILDIRIM_SOZLERI),
            "sozcuksuz": list(SOZCUKSUZ_SESLER), "kesme": list(KESME_SOZLERI), "cevap": list(CEVAP_SOZLERI),
            "durdur": list(DURDURMA_SOZLERI), "hitap": sorted({h for hs in HITAP_SOZLERI.values() for h in hs}), "sure": sure,
            "yanki_suzgec": dict(YANKI_SUZGEC), "kapi": kapi_ayari(al), "dur_hitap": list(durdurma_sozleri(al))}


def _parcala(sozcukler, ogeler):
    """Sözcük dizisi listedeki öğelere (çok sözcüklü olabilir) bütünüyle bölünebiliyor mu: öğe listesi ya da None."""
    duz = sorted({tuple(soz_duzle(x).split()) for x in ogeler if soz_duzle(x)}, key=len, reverse=True)
    sonuc, i = [], 0
    while i < len(sozcukler):
        for o in duz:
            if tuple(sozcukler[i:i + len(o)]) == o:
                sonuc.append(o)
                i += len(o)
                break
        else:
            return None
    return sonuc


def _icerir(sozcukler, oge):
    o = soz_duzle(oge).split()
    return bool(o) and any(sozcukler[i:i + len(o)] == o for i in range(len(sozcukler) - len(o) + 1))


def araya_sinifla(metin, soru=False, yanit="", liste=None):
    """Asistan konuşurken duyulan dökümün sınıfı (B2). `soru`: çalan (ya da az önce biten) cümle soru mu; `yanit`:
    asistanın o anki yanıtının metni (yankı denetimi; söylenen ve yazılan metin birlikte). `liste`: araya_ayari() biçimi.
      "kes"           durdur, söz yeni tur olur: kesme sözü ya da hitap (yankı değilse); en az iki sözcük ve hepsi geri
                      bildirim değil; geri bildirim sözcüğünün tekrarı ("tamam tamam") ya da emirle birleşmesi ("tamam dur")
      "cevap"         soru çalarken kısa yanıt ("evet", "hayır", "tamam"): ses kesilmez, çalma bitince yanıt olarak gider
      "geri_bildirim" "hı hı", "evet", "tamam": kesmez, ses geri açılır
      "yanki"         asistanın kendi sözü mikrofondan döndü (sözcüklerin en az %60'ı yanıtta): kesmez
      "belirsiz"      liste dışı tek sözcük: tek başına kesmez (konuşma uzun_ms'yi aşarsa sayfa keser)
      "bos"           sözcük yok
    konsol.js arayaSinifla ile birebir (araya_ornekleri.json)."""
    a = liste or araya_ayari(lambda k: "")
    k = soz_duzle(metin).split()
    if not k:
        return "bos"
    y = set(soz_duzle(yanit).split())
    yanki = len(y) > 0 and sum(1 for w in k if w in y) / len(k) >= a["sure"]["yanki_oran"]
    hitap = {tuple(soz_duzle(h).split()) for h in a["hitap"]}
    if any(k[i:i + len(h)] == list(h) for h in hitap for i in range(len(k) - len(h) + 1)):
        ad_yanitta = any(all(w in y for w in h) for h in hitap)
        return "yanki" if ad_yanitta and yanki else "kes"
    if yanki and len(k) >= 2:
        return "yanki"
    if soru and len(k) <= 3 and _parcala(k, a["cevap"]) is not None:
        return "cevap"
    for s in a["kesme"]:
        if _icerir(k, s) and not all(w in y for w in soz_duzle(s).split()):
            return "kes"
    p = _parcala(k, a["geri_bildirim"])
    if p is not None and len(k) <= 3 and len(p) <= 2:
        sozcuksuz = {tuple(soz_duzle(x).split()) for x in a["sozcuksuz"]}
        if len(p) == 2 and p[0] == p[1] and p[0] not in sozcuksuz:
            return "kes"
        return "geri_bildirim"
    if yanki:
        return "yanki"
    return "kes" if len(k) >= 2 else "belirsiz"


# ---------------------------------------------------------------------------------------------------- mikrofon kapısı (2026-12-02)
# Tek etkin ses ucu (ses_ucu.py): başka bir uçta (ör. televizyonda) Maestro'nun sesi çalarken ya da kuyruk payında duyulan söz
# Maestro'nun kendi sesi sayılır. Burada TEK KAYNAK: sayfalar (konsol.js kapiSinifla, yankiSozu) aynı listeleri araya ayarından
# alır, ortak örnekler sunucu/posta/kapi_ornekleri.json. Araya girmenin ilk korumasıyla aynı dar kural: yalnız açık durdurma
# sözü (DURDURMA_SOZLERI) ve hitap ("Maestro", "Sensei"; Maestro'nun o anki metninde geçmiyorsa) keser; soru çalarken kısa
# cevap ("evet", "hayır") geçer. Çift alkış sayfanın kendi yolundadır (kapıya girmez, keser).
# İçerik süzgeci (ikinci savunma): kapı açıkken de, söz son birkaç saniyede seslendirilen metinle yüksek oranda örtüşüyorsa
# tur başlamaz. Eşikler (YANKI_SUZGEC): en az iki sözcük; iki sözcükte ikisi de ve sırası; üç ve fazlasında sözcüklerin en az
# %70'i ve ardışık ikililerin en az %50'si metinde (Türkçe sık sözcüklerin rastlantısal örtüşmesi tek başına yetmesin).
YANKI_SUZGEC = {"en_az": 2, "tek_oran": 0.7, "ikili_oran": 0.5}


def _durdurma_ogeleri(a):
    return list(a.get("durdur") or ()) + list(a.get("hitap") or ())


def kapi_sinifla(metin, soru=False, yanit="", liste=None):
    """Mikrofon kapısı kapalıyken duyulan sözün sınıfı. `soru`: son çalan cümle soru mu; `yanit`: son seslendirilen metin.
      "yalniz_dur" yalnız durdurma sözü ve hitaptan oluşuyor ("dur", "Maestro", "Sensei dur"): çalan ses kesilir, tur başlamaz
      "kes"   durdurma sözü ya da hitap ve başka söz ("Maestro, televizyonu kapat"): ses kesilir, söz tur olur
      "cevap" soru çalarken kısa yanıt ("evet", "hayır", "tamam"): ses kesilmez, söz tur olur
      "yanki" geri kalan her şey: Maestro'nun kendi sesi sayılır, tur başlamaz
      "bos"   sözcük yok
    konsol.js kapiSinifla ile birebir (kapi_ornekleri.json)."""
    a = liste or araya_ayari(lambda k: "")
    k = soz_duzle(metin).split()
    if not k:
        return "bos"
    y = set(soz_duzle(yanit).split())
    ogeler = _durdurma_ogeleri(a)
    if soru and len(k) <= 3 and _parcala(k, a["cevap"]) is not None:        # 2026-12-02 akşam: "tamam" hem durdurur hem cevaptır
        return "cevap"
    if any(_icerir(k, s) and not all(w in y for w in soz_duzle(s).split()) for s in ogeler):
        return "yalniz_dur" if _parcala(k, ogeler + list(a.get("kesme") or ()) + ["lütfen"]) is not None else "kes"
    return "yanki"


def yanki_sozu_mu(metin, yanit, soru=False, liste=None):
    """İçerik süzgeci: tanınan söz son seslendirilen Maestro metniyle (`yanit`) yüksek oranda örtüşüyor mu (True: tur
    başlamaz). Durdurma sözü ve hitap (metinde geçmiyorsa) ile soru bekleyen durumda kısa cevap hiçbir zaman takılmaz; tek
    sözcük karar için yetmez. konsol.js yankiSozu ile birebir (kapi_ornekleri.json)."""
    a = liste or araya_ayari(lambda k: "")
    s = a.get("yanki_suzgec") or YANKI_SUZGEC
    kd = soz_duzle(metin).split()
    if any(_icerir(kd, o) and not all(w in set(soz_duzle(yanit).split()) for w in soz_duzle(o).split()) for o in _durdurma_ogeleri(a)):
        return False
    if soru and len(kd) <= 3 and _parcala(kd, a["cevap"]) is not None:
        return False
    # 2026-12-02 ikinci sınama (Y2): televizyon "Saat üç yirmi iki" dedi, tanıyıcı "Saat 15.20." yazdı, sözcükler tutmadı ve
    # Maestro kendine yanıt verdi. Sözcüklerle karşılaştırmanın yanında birimlerle de bakılır: sayı öbekleri (rakam ya da yazı,
    # saat, yüzde, ondalık) tek birimdir ("#"), türü komşu sözcükten gelir ("saat #"). İkisinden biri tutarsa yankıdır.
    if _yanki_ortusur(kd, soz_duzle(yanit).split(), s):
        return True
    return _yanki_ortusur([d for d, _ in _kapi_birimler(metin)], [d for d, _ in _kapi_birimler(yanit)], s)


def _yanki_ortusur(k, ys, s):
    if len(k) < max(2, int(s["en_az"])) or not ys:
        return False
    y = set(ys)
    tek = sum(1 for w in k if w in y) / len(k)
    yi = set(zip(ys, ys[1:]))
    ikili = list(zip(k, k[1:]))
    oran = sum(1 for p in ikili if p in yi) / len(ikili)
    if len(k) == 2:
        return tek == 1 and oran == 1
    return tek >= s["tek_oran"] and oran >= s["ikili_oran"]


# Mikrofon kapısı, ikinci sürüm (2026-12-02 akşam; sahibinin gerçek kullanımı): televizyon konuşurken konsolun tanıdığı metin
# çoğu zaman KARIŞIMDIR (Maestro'nun televizyondan gelen sözcükleri + odadaki konuşma); tarayıcının yankı gidericisi
# televizyonun sesini bilmez. Sözden, Maestro'nun son seslendirdiği metinle sıra korumalı ve bulanık hizalanan sözcükler
# ÇIKARILIR (kapi_ayir: ek/ünlü farkı ve tek harf tanıma hatası tolere edilir, art arda sayılar tek birim sayılır). Kalanda
# durdurma sözü ya da hitap varsa uzaktaki ses kesilir ve hitaptan sonraki kısım tur olur; soru çalarken kısa cevap geçer.
# Gerisi kipe bağlı (MAESTRO_KAPI_KIP):
#   hitap  (VARSAYILAN; sahibinin kararı: "Maestro konuşurken ben dur, Maestro demedikçe konuşmayı araya almıyor") gerisi
#          sessizce atılır; odadaki sıradan konuşma Maestro'yu kesmez.
#   icerik kalan anlamlı bir sözse (en az `en_az` önemli sözcük ve [kalan oranı ≥ `oran` ya da art arda en az `dizi`
#          sözcük]) sahibin sözü sayılır: uzaktaki ses kesilir, tur olarak YALNIZ kalan gider.
KAPI_KIPLERI = ("hitap", "icerik")
KAPI_VARSAYILAN = {"kip": "hitap", "en_az": 4, "oran": 0.5, "dizi": 3}
_KAPI_SAYI = frozenset(("sifir", "bir", "iki", "uc", "dort", "bes", "alti", "yedi", "sekiz", "dokuz", "on", "yirmi", "otuz", "kirk",
                        "elli", "altmis", "yetmis", "seksen", "doksan", "yuz", "bin", "milyon", "milyar", "bucuk", "yuzde",
                        "virgul", "nokta"))


def kapi_ayari(al):
    """MAESTRO_KAPI_KIP (hitap | icerik; varsayılan hitap), MAESTRO_KAPI_EN_AZ (1..20; 4), MAESTRO_KAPI_ORAN (0..1; 0.5),
    MAESTRO_KAPI_DIZI (1..20; 3). Son üçü yalnız icerik kipinde kullanılır."""
    kip = " ".join(str(al("MAESTRO_KAPI_KIP") or "").split()).lower()

    def sayi(anahtar, vars_, alt, ust, tam):
        try:
            n = float(str(al(anahtar)).strip().replace(",", "."))
        except (TypeError, ValueError):
            return vars_
        if not (math.isfinite(n) and alt <= n <= ust):
            return vars_
        return int(n) if tam else n
    return {"kip": kip if kip in KAPI_KIPLERI else KAPI_VARSAYILAN["kip"],
            "en_az": sayi("MAESTRO_KAPI_EN_AZ", KAPI_VARSAYILAN["en_az"], 1, 20, True),
            "oran": sayi("MAESTRO_KAPI_ORAN", KAPI_VARSAYILAN["oran"], 0.0, 1.0, False),
            "dizi": sayi("MAESTRO_KAPI_DIZI", KAPI_VARSAYILAN["dizi"], 1, 20, True)}


def _kapi_birimler(metin):
    """Söz → [(düzlenmiş biçim, [özgün sözcükler])]; art arda sayı sözcükleri ve rakamlar tek birim ("#")."""
    oz = soz_duzle_ozgun(metin)
    l = []
    for d, o in zip(soz_duzle(metin).split(), oz):
        if d.isdigit() or d in _KAPI_SAYI:
            if l and l[-1][0] == "#":
                l[-1][1].append(o)
                continue
            d = "#"
        l.append((d, [o]))
    return l


def soz_duzle_ozgun(s):
    """soz_duzle ile sözcük sözcük hizalı özgün sözcükler (harfler değişmez; noktalama boşluk). konsol.js sozOzgun ile birebir."""
    s = unicodedata.normalize("NFC", str(s if s is not None else "")).replace("̇", "")
    return "".join(c if c.isalnum() else " " for c in s).split()


def _bir_fark(a, b):
    if abs(len(a) - len(b)) > 1:
        return False
    i = 0
    while i < min(len(a), len(b)) and a[i] == b[i]:
        i += 1
    if len(a) == len(b):
        return a[i + 1:] == b[i + 1:]
    return a[i + 1:] == b[i:] if len(a) > len(b) else a[i:] == b[i + 1:]


def _kapi_benzer(a, b):
    """Aynı sözcük sayılır mı: eşit; ya da ikisi de en az 4 harfken ortak başlangıç ≥ 4 (Türkçe ek farkı: "kasımın"/"kasım")
    ya da tek harf farkı (tanıma hatası). Sayı birimi ("#") yalnız sayı birimine eşit. En çok 3 harflik sözcük YALNIZ kendisine
    eşittir (2026-12-02 ikinci sınama, Y1: Maestro'nun "bu"su "buraya dön"deki "buraya" ile eşleşip dönüş sözünü yankı
    saydırıyordu)."""
    if a == b:
        return True
    if a == "#" or b == "#":
        return False
    k = min(len(a), len(b))
    if k <= 3:
        return False
    p = 0
    while p < k and a[p] == b[p]:
        p += 1
    return p >= min(4, k) or (k >= 4 and _bir_fark(a, b))


_CUMLE_SONU_RE = re.compile(r"(?<=[.!?…])\s+")


def _yanit_birimleri(yanit):
    """Maestro'nun metninin birimleri ve cümle sonlarının birim konumları (cümleler ayrı birimlenir: sayı öbeği cümle sınırını
    aşmaz)."""
    y, sonlar = [], set()
    for c in _CUMLE_SONU_RE.split(str(yanit or "")):
        b = [d for d, _ in _kapi_birimler(c)]
        if b:
            y.extend(b)
            sonlar.add(len(y) - 1)
    return y, sonlar


def _kapi_hizala(metin, yanit, sonlar=None, tam=None):
    """(birimler, es): es[i] sözün i. biriminin hizalandığı Maestro birimi (-1: hizalanmadı). LCS, bulanık eşleme.
    sonlar (set): verilirse Maestro metninin cümle sonu birim konumlarıyla doldurulur. tam (list): verilirse her birim için
    hizalandığı Maestro birimine harfi harfine eşit mi."""
    u = _kapi_birimler(metin)
    y, cs = _yanit_birimleri(yanit)
    if sonlar is not None:
        sonlar.update(cs)
    n, m = len(u), len(y)
    es = [-1] * n
    if not n or not m:
        return u, es
    L = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(n - 1, -1, -1):
        for j in range(m - 1, -1, -1):
            L[i][j] = L[i + 1][j + 1] + 1 if _kapi_benzer(u[i][0], y[j]) else max(L[i + 1][j], L[i][j + 1])
    i = j = 0
    while i < n and j < m:
        if _kapi_benzer(u[i][0], y[j]) and L[i][j] == L[i + 1][j + 1] + 1:
            es[i] = j
            i += 1
            j += 1
        elif L[i + 1][j] >= L[i][j + 1]:
            i += 1
        else:
            j += 1
    if tam is not None:
        tam.extend(e >= 0 and u[q][0] == y[e] for q, e in enumerate(es))
    return u, es


YANKI_AYIKLA_DIZI = 4       # sözden çıkarılan en kısa yankı dizisi (birim): sahibin kısa tekrarı ("şu an", "bu gece") korunur
YANKI_AYIKLA_SN = 30.0      # son bu kadar saniyede seslendirilen metne karşı (televizyonun gecikmesi ne olursa olsun)
YANKI_KAPLAMA = 0.6         # yankı dizileri hep birlikte sözün en az bu oranını kaplıyorsa söz çoğunlukla yankıdır: hepsi çıkar
YANKI_AYIKLA_BASLA_SN = 15.0  # zamandan bağımsız ayıklama yalnız çalmanın bitişinden en çok bu kadar sonra başlayan sözde (Y4)


def _onemsiz_sozcukler(a):
    return {w for x in list(a.get("geri_bildirim") or ()) + list(a.get("sozcuksuz") or ()) for w in soz_duzle(x).split()}


def yanki_maskesi(u, es, onemsiz=frozenset(), en_az_dizi=YANKI_AYIKLA_DIZI, kaplama=YANKI_KAPLAMA, cumle_sonu=None, tam=None):
    """Sözün hangi birimleri yankı olarak TUR METNİNDEN ÇIKARILIR (2026-12-02 sınaması, H2: kapı, Maestro'nun az önceki
    cümlesiyle ortak iki birimlik dizileri sahibin sözünden siliyordu: "…şu an kaç derece?" → "şu an" gitti; "bu gece
    çalışmasın iptal et" → "çalışmasın iptal et"). Yanlış silme, yankının geçmesinden daha zararlıdır (sahibin isteği bozulur;
    geçen yankıya model [[SESSIZ]] ile susabilir), bu yüzden şüphede silinmez. Çıkan yalnız:
      - art arda en az `en_az_dizi` birim hizalanan (Maestro'nun metninde de art arda) KESİNTİSİZ diziler (tek tanıma hatası:
        bir birim değişmiş, eklenmiş ya da yutulmuş olabilir); ve bunlardan
      - SÖZÜN BAŞINDAKİ dizi (önünde yalnız mırıltı/geri bildirim sözcükleri olabilir: yankı önce gelir, sahibin sözü sonra),
      - ya da diziler hep birlikte sözün en az `kaplama` oranını kaplıyorsa (söz çoğunlukla yankı) hepsi.
    Zamanlama koşulu çağırandadır: kapı (kapi_karar) yalnız çalma sırasında/kuyruğunda başlayan sözde çağrılır; zamandan
    bağımsız ayıklama (yanki_ayikla) son YANKI_AYIKLA_SN saniyede seslendirilen metne bakar. konsol.js kapiMaske ile birebir.
    cumle_sonu (zamandan bağımsız ayıklama; 2026-12-02 ikinci sınama, Y4): verilirse dizi ayrıca Maestro'nun bir CÜMLESİNİN
    SONUNDA bitmeli (en çok bir birim eksik: tanıyıcı son sözcüğü yutabilir): yankı cümlenin kuyruğudur ya da tamamıdır;
    sahibin Maestro'yu alıntılayan sorusu ("son yedek dün öğlen çalıştıysa…") cümlenin ortasında kesilir, silinmez."""
    n = len(u)
    diziler, i = [], 0
    while i < n:
        if es[i] < 0:
            i += 1
            continue
        j, esle = i, 1
        while True:
            # sonraki hizalanan birim: arada en çok bir hizalanmayan birim (tanıyıcı sözcüğü değiştirdi/ekledi: "var" → "bar")
            # ve Maestro'nun metninde en çok bir birim atlama (yuttu); 2026-12-02 ikinci sınama: kısa sözcükler artık yalnız
            # tam eşleştiği için ("ay"/"ayı") gerçek yankı dizisi tek hatayla bölünmesin
            k = j + 1 if j + 1 < n and es[j + 1] >= 0 else j + 2
            atlama = k - j + es[k] - es[j] > 2 if k < n and es[k] >= 0 else False
            # atlamalı adım yalnız iki yanı harfi harfine eşleşen birimler arasında (tam): bulanık ek farkı ("toplantım" /
            # "toplantınız") ile atlama birlikte sahibin sorusunu ("yarın sabah toplantım var mı") yankı saydırmasın
            if k < n and es[k] >= 0 and 0 < es[k] - es[j] <= 2 and (not atlama or tam is None or (tam[j] and tam[k])):
                j, esle = k, esle + 1
            else:
                break
        if esle >= en_az_dizi and (cumle_sonu is None or es[j] in cumle_sonu or es[j] + 1 in cumle_sonu):
            diziler.append((i, j))
        i = j + 1
    sil = [False] * n
    if not diziler:
        return sil
    if sum(j - i + 1 for i, j in diziler) >= kaplama * n:
        secilen = diziler
    else:
        bas = 0
        while bas < n and es[bas] < 0 and u[bas][0] in onemsiz:
            bas += 1
        secilen = [d for d in diziler if d[0] <= bas][:1]
    for i, j in secilen:
        for q in range(i, j + 1):
            sil[q] = True
    return sil


KISA_ARTIK_EN_COK = 2       # uzak uç sustuktan hemen sonra gelen bu kadar (ya da daha az) sözcüklük söz yankı artığı sayılır


KUYRUK_YANKI_EN_COK = 6     # bu kadar sözcüğe kadar olan söz, Maestro'nun son cümlesinin bozuk tanınmış kuyruğu olabilir
KUYRUK_YANKI_SON = 8        # Maestro'nun sözünün karşılaştırılan son sözcükleri
KUYRUK_YANKI_BASLA_SN = 1.5 # söz, uzak ucun bitişinden en çok bu kadar sonra başladıysa kuyruk yankısı aranır (panelde)


def _kuyruk_yankisi(k, yanit):
    """Kısa söz (3..KUYRUK_YANKI_EN_COK sözcük), Maestro'nun sözünün SONUNUN bozuk tanınmış hâli mi (2026-12-02 gece, gerçek
    mikrofon: televizyondan "Her şey rahat, patron." → tanınan "Her şeyi rahat bakıyorum." tur oldu, Maestro kendine yanıt
    verdi). Sözcüklerin en az yarısı (ve en az ikisi) Maestro'nun son sözcükleriyle aynı sırada eşleşmeli, eşleşmelerden biri
    son üç sözcükte olmalı. Zaman koşulu (söz uzak ucun bitişine çok yakın başladı) panelde."""
    if len(k) > KUYRUK_YANKI_EN_COK:
        return False
    son = soz_duzle(yanit).split()[-KUYRUK_YANKI_SON:]
    # Yankı, Maestro'nun son sözcüklerini SIRAYLA ve neredeyse kesintisiz izler: ilk sözcük eşleşir, eşleşmeler arasında
    # Maestro'nun en çok bir sözcüğü atlanır ve son eşleşme cümlenin son iki sözcüğündedir. Sahibin aynı sözcükleri kullanan
    # yeni isteği ("bu gece çalışmasın iptal et" ↔ "Yedek bu gece üç kırk birde çalışacak.") bu kalıba uymaz, tur olur.
    j, n, onceki, ilk = 0, 0, None, False
    for sira, w in enumerate(k):
        for i in range(j, len(son)):
            if son[i] == w or _kapi_benzer(w, son[i]):
                if onceki is not None and i - onceki > 2:
                    return False
                n, j, onceki = n + 1, i + 1, i
                ilk = ilk or sira == 0
                break
    return ilk and n >= 2 and n * 2 >= len(k) and onceki is not None and onceki >= len(son) - 2


def kisa_artik(metin, yanit="", soru=False, liste=None, kuyruk=False):
    """Uzak uç (televizyon) sustuktan hemen sonra gelen söz çok kısa bir yankı artığı mı (2026-12-02 ikinci sınama, Y2: gerçek
    mikrofonda yankının ayıklanmasından kalan "Hı te" tur oldu, Maestro "Tam anlayamadım…" diye kendine soru sordu). Döner None
    (tur olur) ya da neden: "yanki" (bir birimi Maestro'nun son metninde geçiyor), "anlamsiz" (yalnız mırıltı/geri bildirim
    ya da en çok iki harfli parça: "hı te"). Ortak birimi olmayan anlamlı kısa istek ("hava nasıl") tur olur (şüphede atılmaz).
    Hitap, durdurma sözü ve Maestro soru sorduysa kısa cevap her zaman tur olur; yerel komutu ("buraya dön") panel ayrıca korur.
    Zaman koşulu (uzak ucun bitişinden en çok MAESTRO_KAPI_KISA_SN sonra başladı) panelde."""
    a = liste or araya_ayari(lambda k: "")
    k = soz_duzle(metin).split()
    if not k:
        return None
    ogeler = list(a.get("dur_hitap") or a.get("durdur") or ()) + list(a.get("hitap") or ())
    if any(_icerir(k, s) for s in ogeler):
        return None
    if soru and _parcala(k, a["cevap"]) is not None:
        return None
    if len(k) > KISA_ARTIK_EN_COK:
        return "kuyruk" if kuyruk and _kuyruk_yankisi(k, yanit) else None
    y = {d for d, _ in _kapi_birimler(yanit)} | set(soz_duzle(yanit).split())
    if any(d in y for d, _ in _kapi_birimler(metin)):
        return "yanki"
    onemsiz = _onemsiz_sozcukler(a)
    if all(w in onemsiz or (len(w) <= 2 and not w.isdigit()) for w in k):
        return "anlamsiz"
    return None


def yanki_ayikla(metin, yanit, en_az_dizi=YANKI_AYIKLA_DIZI, liste=None):
    """Zamanlamadan BAĞIMSIZ yankı ayıklama (2026-12-02 gece; sahibinin gerçek görüşmesi: Maestro'nun önceki yanıtı
    televizyonun gecikmeli sesinden kelimesi kelimesine tur oldu). Sözden yalnız yanki_maskesi'nin yankı saydığı diziler
    çıkarılır (art arda en az `en_az_dizi` birim; sözün başında ya da sözün büyük bölümü; Maestro'nun cümlesinin sonunda biten).
    Kısa ortak ifade ("bu gece", "raporu muhasebeye gönder"), sözün ortasındaki ortak dizi ve Maestro'nun cümlesinin ortasından
    alıntı sahibinin olabilir: kalır. Zaman koşulu (söz, çalmanın bitişinden en çok YANKI_AYIKLA_BASLA_SN sonra başladı) panelde.
    Döner {"metin": kalan (özgün sözcükler), "toplam", "cikarilan", "onemli": kalandaki geri bildirim olmayan sözcük sayısı}."""
    a = liste or araya_ayari(lambda k: "")
    sonlar, tam = set(), []
    u, es = _kapi_hizala(metin, yanit, sonlar, tam)
    onemsiz = _onemsiz_sozcukler(a)
    sil = yanki_maskesi(u, es, onemsiz, en_az_dizi, cumle_sonu=sonlar, tam=tam)
    kalan = [b for b, s in zip(u, sil) if not s]
    return {"metin": " ".join(w for _, ws in kalan for w in ws), "toplam": sum(len(ws) for _, ws in u),
            "cikarilan": sum(len(ws) for (_, ws), s in zip(u, sil) if s), "onemli": sum(1 for d, _ in kalan if d not in onemsiz)}


# Sessiz geç (2026-12-02 gece): yanıtı yalnız bu işaret olan tur ne seslendirilir ne altyazı/ekran üretir. Model, kendi önceki
# sözünün yankısı gibi görünen söze (patrona "bu yankı" diye anlatmadan) böyle yanıt verir.
SESSIZ_ISARET = "[[SESSIZ]]"


def sessiz_durumu(metin):
    """Akan yanıtın başı: "olasi" (henüz işaretin öneki), "tam" (yalnız işaret), "fazla" (işaretten sonra metin var: işaret
    atılır, kalan gösterilir) ya da "degil"."""
    k = str(metin or "").lstrip()
    if not k:
        return "olasi"
    if k.startswith(SESSIZ_ISARET):
        return "tam" if not k[len(SESSIZ_ISARET):].strip() else "fazla"
    return "olasi" if SESSIZ_ISARET.startswith(k) else "degil"


def kapi_ayir(metin, yanit):
    """Sözü Maestro'nun son seslendirdiği metinle (`yanit`) sıra korumalı hizalar (en uzun ortak alt dizi, bulanık eşleme).
    Döner: (birimler, her birim için 0 kaldı | 1 tek eşleşme, sözün en az yarısı eşleştiği için çıkarıldı | 2 art arda en az
    iki birimlik eşleşmenin parçası). Bu sınıf yalnız KARAR içindir (hitap/cevap/içerik Maestro'nun kendi sözcükleriyle
    tetiklenmesin); tur metninden yalnız yanki_maskesi'nin yankı saydığı diziler atılır (2026-12-02 sınaması, H2).
    konsol.js kapiAyir ile birebir."""
    u, _es, cik = _kapi_ayir(metin, yanit)
    return u, cik


def _kapi_ayir(metin, yanit, tam=None):
    u, es = _kapi_hizala(metin, yanit, tam=tam)
    n = len(u)
    cok = n > 0 and sum(1 for x in es if x >= 0) * 2 >= n
    cik = []
    for i in range(n):
        if es[i] < 0:
            cik.append(0)
            continue
        dizide = (i > 0 and es[i - 1] >= 0 and es[i - 1] == es[i] - 1) or (i + 1 < n and es[i + 1] >= 0 and es[i + 1] == es[i] + 1)
        cik.append(2 if dizide else 1 if cok else 0)
    return u, es, cik


def _ogeler_duz(ogeler):
    return sorted({tuple(soz_duzle(x).split()) for x in ogeler if soz_duzle(x)}, key=len, reverse=True)


def _oge_bul(kn, i, duz):
    for o in duz:
        if tuple(kn[i:i + len(o)]) == o:
            return len(o)
    return 0


def _hitap_sonrasi(kn, ko, ogeler, kesme, izin=None):
    """Kalanın tur olacak kısmı: ilk durdurma sözü ya da hitaptan sonrası (ardındaki kesme/hitap/nezaket sözleri de atılır);
    sonrası boşsa kalanın o sözler çıkarılmış hâli. kn düzlenmiş, ko özgün sözcükler (hizalı). izin (kn ile hizalı): hitap
    yalnız izinli sözcükte başlayabilir (Maestro'nun kendi metninden gelen "Maestro" sözcüğü hitap sayılmaz)."""
    duz, atla = _ogeler_duz(ogeler), _ogeler_duz(list(ogeler) + list(kesme) + ["lütfen"])
    if izin is not None and len(izin) != len(kn):
        izin = None
    for i in range(len(kn)):
        n = _oge_bul(kn, i, duz) if izin is None or izin[i] else 0
        if n:
            j = i + n
            while j < len(kn):
                m = _oge_bul(kn, j, atla)
                if not m:
                    break
                j += m
            if j < len(kn):
                return " ".join(ko[j:])
            break
    l, i = [], 0
    while i < len(kn):
        n = _oge_bul(kn, i, atla)
        if n:
            i += n
        else:
            l.append(ko[i])
            i += 1
    return " ".join(l)


def kapi_karar(metin, soru=False, yanit="", liste=None):
    """Başka bir uçta Maestro konuşurken (ya da kuyruk payında) duyulan sözün kararı:
    {"karar": yalniz_dur | kes | sahip | cevap | yanki | bos, "metin": tur olacak metin, "toplam", "cikarilan", "kalan"
    (özgün sözcük sayıları; KARAR için çıkarılan), "kip", "tur_aday" (Maestro sustuktan sonra da süren sözde tur olacak
    metin), "tur_cikarilan", "tur_onemli"}. Karar için Maestro'nun metniyle hizalanan sözcükler çıkarılır (kapi_ayir); tur
    metninden ise yalnız yanki_maskesi'nin yankı saydığı diziler (en az 4 birim, sözün başında ya da büyük bölümü; H2).
    "kes"te tur metni hitaptan sonrası, "sahip" yalnız icerik kipinde. konsol.js kapiKarar ile birebir (kapi_ornekleri.json)."""
    a = liste or araya_ayari(lambda k: "")
    ka = a.get("kapi") or KAPI_VARSAYILAN
    toplam = len(soz_duzle_ozgun(metin))
    onemsiz = _onemsiz_sozcukler(a)
    tam = []
    u, es, cik = _kapi_ayir(metin, yanit, tam)
    sil = yanki_maskesi(u, es, onemsiz, tam=tam)
    kalan = [b for b, c in zip(u, cik) if not c]
    kn = soz_duzle(" ".join(w for _, ws in kalan for w in ws)).split()
    tk = [b for b, s in zip(u, sil) if not s]                              # tur metninin adayı: yalnız yankı dizileri atılır
    to = [w for _, ws in tk for w in ws]
    tn = soz_duzle(" ".join(to)).split()
    yset = set(soz_duzle(yanit).split())
    # tur sözcüğü hitap başı olabilir mi: kararda kaldıysa ya da Maestro'nun metninde aynen geçmiyorsa (Y1)
    tz = [not c or soz_duzle(w) not in yset for (_, ws), c, s in zip(u, cik, sil) if not s for w in ws]
    sonuc = {"metin": "", "toplam": toplam, "cikarilan": sum(len(ws) for (_, ws), c in zip(u, cik) if c),
             "kip": "icerik" if ka.get("kip") == "icerik" else "hitap", "aday": " ".join(w for _, ws in kalan for w in ws),
             # hiçbir şey çıkmadıysa sözün kendisi (kesme işareti, noktalama korunur: "Pi'nin")
             "tur_aday": " ".join(to) if any(sil) else " ".join(str(metin or "").split()),
             "tur_cikarilan": sum(len(ws) for (_, ws), s in zip(u, sil) if s),
             "tur_onemli": sum(1 for d, _ in tk if d not in onemsiz),
             "onemli": sum(1 for d, _ in kalan if d not in onemsiz)}
    sonuc["kalan"] = toplam - sonuc["cikarilan"]
    if not u:
        return dict(sonuc, karar="bos")
    ogeler = list(a.get("dur_hitap") or a.get("durdur") or ()) + list(a.get("hitap") or ())   # hitap kuralının listesi
    kesme = list(a.get("kesme") or ())
    if soru and kn and len(kn) <= 3 and _parcala(kn, a["cevap"]) is not None:     # soru çalarken "tamam", "evet": cevap
        return dict(sonuc, karar="cevap", metin=" ".join(w for _, ws in kalan for w in ws))
    kd = soz_duzle(metin).split()
    butun = any(_icerir(kd, s) and not all(w in yset for w in soz_duzle(s).split()) for s in ogeler)   # Y1: bütünde, yankıda yoksa
    if (kn and any(_icerir(kn, s) for s in ogeler)) or butun:
        tur = _hitap_sonrasi(tn, to, ogeler, kesme, tz)
        if _parcala(kn or kd, ogeler + kesme + ["lütfen"]) is not None or all(w in onemsiz for w in soz_duzle(tur).split()):
            return dict(sonuc, karar="yalniz_dur")                             # "hı hı tamam": ses durur, tur yok
        return dict(sonuc, karar="kes", metin=tur)
    if sonuc["kip"] == "icerik":
        onemli = sum(1 for d, _ in kalan if d not in onemsiz)
        dizi = en = 0
        for c in cik:
            dizi = 0 if c else dizi + 1
            en = max(en, dizi)
        if onemli >= int(ka.get("en_az", 4)) and (onemli / len(u) >= float(ka.get("oran", 0.5)) or en >= int(ka.get("dizi", 3))):
            return dict(sonuc, karar="sahip", metin=" ".join(to))
    return dict(sonuc, karar="yanki")
