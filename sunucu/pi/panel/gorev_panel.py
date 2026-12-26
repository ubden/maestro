# -*- coding: utf-8 -*-
"""Görev defteri: panel yapıştırıcısı (etkileşimli sohbet, 3. aşama, Paket C; 2026-12-14). Çekirdek gorev_defteri.py (saf); bu modül
ağ, WebSocket ve akış kancalarıdır. Sınama: sunucu/posta/test_panel_gorev.py.

panel.py yalnız küçük kancalarla bağlanır (hepsi "görev defteri (3. aşama)" yorumlu; panelin durumuna P ile erişilir, döngüsel içe aktarma
yok):
  - kur(panel modülü) modül düzeyinde; acilis() basla'da (depo PANEL_KOK/gorevler: Pi'de ~/maestro-panel/gorevler); yollar(app)
  - ws_konsol: konsol_baglandi(ws) (gorev_liste), odak(j) (kullanici iletisinin `gorev` alanı)
  - Oturum.gonder: yanki(m, olay) (düğme sözünün balonu), soz_ekleri(m, slack) (odak satırı, panel notları, açılış notu)
  - Oturum.isle: arac_basladi, arac_sonucu, ilerleme, arka_plan_bitti, tur_bitti; Oturum.kapat: oturum_kapandi; Oturum.baslat (taze
    bağlam): taze_baglam; sahip_sozu / iptal_duyur / dur_kapat: soz_gitmedi
  - engine_olay_bildir: engine_olayi (var olan Engine olay yolu; yeni ağ çağrısı yok); kart_esitle_dongusu: donemsel; /saglik: saglik()

Kurallar:
- Defteri yalnız panel yazar. Değiştiren her işlem çekirdeğin işlevinden geçer; dışarıya (WS, HTTP) yalnız gd.disa_aktar /
  disa_aktar_liste kopyası gider, Defter.al / liste'nin canlı kaydı verilmez, ona yazılmaz.
- POST /api/gorev (maestro-gorev): yalnız yerel anahtarla (P.yerel_istek: tünel ve tarayıcı başlığı, Origin reddedilir). Değiştiren
  işlem yalnız ETKİN ana turda (maestro-kart emsali: hızlı yol, kapanış turu, beceri turu ve tur dışı 409); okuma (liste, goster,
  bekleyenler) tur dışında da (emsal: maestro-kart liste). Gövde en çok 64 KB, JSON nesnesi. Beklenmeyen hata 500 ve genel ileti; iz yalnız günlüğe.
- Sahibin düğmeleri: kayıt işaretleri (arsivle, geri-al, gizle, kapat) modelsizdir; iş başlatan / durduran düğme etiketli sözdür:
  etiketi ([görev G-n · eylem: …]) ve cümleyi panel çekirdekten kurar, istemciden yalnız eylemin adı (ve yorumda sahibin metni) gelir.
  Söz hizli_yok ile sıraya girer (P.etiketli_soz_koy); kuyruk doluysa 429, aynı (kimlik, eylem) 5 sn içinde 409; söz Claude'a gitmeden
  iptal edilirse (Durdur, sira_iptal) kilit kalkar.
- Olaylar masaya ve televizyona gitmez (masa_hali=None; masa.GIDEN'de yoklar): gorev_liste (bağlanınca), gorev_durum (geçmişe yazılmaz),
  gorev_satir (geçmişe yazılır; yalnız açılış, girdi / inceleme / bitti / öneri geçişinde), bekleyenler (geçmişe yazılmaz).
- Panelin gördüğü olgular (oto): işaretli Agent / Task (ya da arka plan Bash) açıklaması "G-12/3 …" → kosu_bagla; bitişinde kosu_bitti
  (adım tamam / hata; görev durumu DEĞİŞMEZ, "bitti" hiçbir zaman otomatik değildir); oturum kapanınca ve panel açılınca kosular_kopar;
  Engine gorev_bitti / gorev_engellendi; saatte bir bayat_uygula, günde bir arsiv_temizle.
- Maestro'ya haber ek tur açmaz: panel notları bir sonraki olağan (Slack dışı) turun sonuna tek satır; taze bağlamın ilk turuna açık
  görevlerin dökümü (bir kez). Notlar ayraçsızdır ve yine nötrleyiciden (ekart.isaret_notrle) geçer: çerçeveli sahte başlık etiket kuramaz.
- Bekleyenler (4. aşama, Paket F; tasarım 2(a), 2(b)): sahibini bekleyen her şeyin modelsiz özeti; ayrıntı aşağıdaki bölümün başında.
"""
import asyncio
import collections
import copy
import hashlib
import inspect
import json
import os
import time
import unicodedata

from aiohttp import web

import ekart
import gorev_defteri as gd

P = None                        # panel modülü (kur)
D = None                        # gd.Defter (acilis); None iken bütün kancalar boş geçer (sınamalarda basla çalışmaz)
GOVDE_EN_COK = 64 * 1024        # POST /api/gorev gövdesi (bayt)
DUGME_GOVDE_EN_COK = 16 * 1024  # sahibin düğme uçları (yorum en çok 2000 karakter)
OKUMA = frozenset({"liste", "goster"})
DONEM_BAYAT_SN, DONEM_ARSIV_SN = 3600, 86400
ILERLEME_SN = 2.0               # canlı sayaç yayını: görev başına en çok bu aralıkla
NOT_EN_COK = gd.SINIR["not"]
KOSU_NEDEN = {"oturum": "oturum kapandı", "panel": "panel yeniden başladı", "durdur": "tur durduruldu", "tur": "tur sonuç gelmeden bitti"}
ISARET_YAZI = {"kapat": "kapat", "gizle": "gizle", "arsivle": "arsivle", "geri-al": "arsivle"}
KIMLIK_YOL = r"G-[1-9][0-9]{0,8}"

KOSU = {}                       # bağlı koşu (tool_use kimliği) -> {"gid", "arkaplan"}; bu panel sürecinin bildiği bağlar
CANLI = {}                      # bağlı koşu -> {"arac", "jeton"} (task_progress ve alt ajanın araç çağrıları; bellekte)
NOTLAR = []                     # bir sonraki turda Maestro'ya söylenecek panel olaylarının görevleri (tur_notu; en çok 5)
SAHIP_NOTLARI = []              # sahibin modelsiz işaretinden not ("İncelemeyi kapat"; tur_notu yalnız panel olayını söyler)
BEKLEYEN_SAGLAYICI = {}         # 4. aşama (Paket F): bekleyenler özetinin kaynakları, ad -> işlev() (eşzamanlı ya da async)
BK = {}                         # Bekleyenler: son yayınlanan imza, --yayinla anları, Ortak onay önbelleği (_durum_sifirla kurar)
_BK_HATALI = set()              # okunamayan kaynaklar (günlüğe yalnız durum değişince yazılır; 20 sn'lik döngü günlüğü doldurmasın)
DURUM = {}
_YAYIN = {}                     # görev -> son gorev_durum anı (monotonik; canlı sayaç yayınının aralığı)
_BAYAT = {}                     # görev -> sayfalara son giden bayat düzeyi (rozet değişince yayın)


class _Vekil:
    """Panel sys.modules'a girmeden yüklendiğinde (importlib) modülün canlı globals'ı (tv_asama2.ModulVekili kalıbı)."""

    def __init__(self, g):
        object.__setattr__(self, "_g", g)

    def __getattr__(self, ad):
        try:
            return self._g[ad]
        except KeyError:
            raise AttributeError(ad) from None


def kur(panel_modulu):
    global P
    P = panel_modulu if not isinstance(panel_modulu, dict) else _Vekil(panel_modulu)
    _durum_sifirla()
    bekleyen_kaynaklari_kur()


def _durum_sifirla():
    KOSU.clear()
    CANLI.clear()
    del NOTLAR[:]
    del SAHIP_NOTLARI[:]
    _YAYIN.clear()
    _BAYAT.clear()
    DURUM.clear()
    DURUM.update(acilis_gerek=False, tur=None, dokunulan=set(), bayat=0.0, arsiv=0.0, hata="", gun="", ac=0)
    g = (BK.get("ortak") or {}).get("gorev")
    if g is not None and not g.done():
        try:
            g.cancel()
        except RuntimeError:                     # döngüsü kapanmış görev (sınamada bir önceki döngü)
            pass
    BK.clear()
    BK.update(imza=None, yayin=collections.deque(),
              ortak={"liste": None, "hata": "bekleniyor", "an": -1e9, "gorev": None, "tekrar": False, "giden": False})
    _BK_HATALI.clear()


def depo_yolu():
    return os.path.join(P.PANEL_KOK, "gorevler")


def acilis(klasor=None, an=None):
    """basla kancası: defter belleğe alınır (bozuk dosya .bozuk adına taşınır, öbürleri yüklenir); süren koşu bağları kopar (panel
    yeniden başladı); bakım (bayat, arşiv) bir kez yapılır. Hata paneli durdurmaz: defter kapalı kalır, /saglik söyler."""
    global D
    _durum_sifirla()
    try:
        d = gd.yukle(klasor or depo_yolu())
    except Exception as e:                       # noqa: BLE001  (panel defter olmadan da açılır)
        D = None
        DURUM["hata"] = type(e).__name__
        P.GUNLUK.error("görev defteri açılamadı (%s); görev uçları kapalı", type(e).__name__)
        return None
    D = d
    if d.bozuk:
        P.GUNLUK.warning("görev defteri: %d bozuk dosya .bozuk adına taşındı (%s)", len(d.bozuk), ", ".join(d.bozuk[:5]))
    try:
        for g in gd.kosular_kopar(d, KOSU_NEDEN["panel"], an=an):
            _not_ekle(g["id"])
        for g in gd.bayat_uygula(d, an=an):
            _not_ekle(g["id"])
        gd.arsiv_temizle(d, an=an, arsiv_gun=P.ayar_al("MAESTRO_GOREV_ARSIV_GUN"))
    except Exception:                            # noqa: BLE001
        P.GUNLUK.exception("görev defteri: açılış bakımı")
    DURUM["bayat"] = DURUM["arsiv"] = time.monotonic()
    s = d.saglik()
    P.GUNLUK.info("görev defteri açıldı: %d görev (%d açık, %d öneri, %d arşiv, %d bozuk)", s["gorev"], s["acik"], s["oneri"], s["arsiv"], s["bozuk"])
    return d


def saglik():
    """/saglik'in "gorev" alanı (ok / neden'e girmez): çekirdeğin sayıları (bozuk dosya dahil; çekirdek alan eklerse o da geçer) + bugünkü
    açılış sayısı ve bu süreçte bağlı koşu sayısı."""
    if D is None:
        return {"acik_defter": False, "hata": DURUM.get("hata") or "açılmadı"}
    return dict(D.saglik(), acik_defter=True, ac_bugun=DURUM["ac"] if DURUM["gun"] == time.strftime("%Y-%m-%d") else 0, kosu=len(KOSU))


# ---------------------------------------------------------------------------------------------------- görünüm ve yayın
def olgular():
    """gorunum'un panelden bildikleri: açık 2. aşama kartları (EKART), açık devirler (devir.json), canlı koşu sayaçları. Ortak onayları ve
    yerel onay kartının hangi koşudan geldiği bu sürümde yok (4. aşama / sonraki iş)."""
    o = {"kosu": {k: dict(v) for k, v in CANLI.items()}}
    try:
        o["kart"] = [k for k, v in P.EKART.kartlar.items() if v.get("durum") == "acik"]
    except Exception:                            # noqa: BLE001
        pass
    try:
        o["devir"] = list(P.devir_oku()["kayitlar"])
    except Exception:                            # noqa: BLE001
        pass
    return o


def _disa(gid, an=None):
    try:
        return gd.disa_aktar(D, gid, olgular(), an)
    except gd.GorevHatasi:
        return None


async def yayinla(gid, once=..., an=None):
    """gorev_durum (kaydın kopyası + görünüm; geçmişe yazılmaz) ve once verildiyse gerekiyorsa gorev_satir (geçmişe yazılır). İkisi de
    masaya / televizyona gitmez. an: görünümün anı (bayat rozeti; yoksa defterin saati)."""
    g = _disa(gid, an) if D is not None else None
    if g is None:
        return
    _YAYIN[gid], _BAYAT[gid] = time.monotonic(), g["gorunum"]["bayat_duzey"]
    await P.OTURUM.yayinla({"t": "gorev_durum", "gorev": g}, kaydet=False, masa_hali=None)
    if once is not ...:
        olay = gd.satir_olayi(once, g)
        if olay:
            await P.OTURUM.yayinla({"t": "gorev_satir", "id": g["id"], "olay": olay, "baslik": g["baslik"]}, masa_hali=None)


async def _degisti(g, bilgi=None, satir=False, notla=False, an=None):
    """Değişen görev (çekirdeğin döndürdüğü kopya): yayın (üst görevin görünümü de: acik_alt), istenirse Maestro'ya not. Hata yayını
    keser ama çağırana yükselmez (defter zaten değişti)."""
    try:
        if notla:
            _not_ekle(g["id"])
        await yayinla(g["id"], (bilgi or {}).get("once") if satir else ..., an)
        if g.get("ust"):
            await yayinla(g["ust"], an=an)
    except Exception:                            # noqa: BLE001
        P.GUNLUK.exception("görev defteri: yayın")
    await bekleyenler_denetle()                  # Bekleyenler: girdi / inceleme / öneri kümesi değiştiyse olay (hata yükselmez)


async def liste_olayi(baglanti=False):
    """gorev_liste; baglanti=True yalnız konsolun bağlandığı anda (Bekleyenler kartının "konsol bağlanınca" tetiği; liste_yolla'nın
    toplu yenilemesi bu anı taklit etmez)."""
    an = int(time.time())
    gorevler = gd.disa_aktar_liste(D, olgular(), an)
    _BAYAT.update((g["id"], g["gorunum"]["bayat_duzey"]) for g in gorevler)
    return {"t": "gorev_liste", "gorevler": gorevler, "bekleyenler": await bekleyenler_ozeti(), "baglanti": bool(baglanti), "an": an}


async def konsol_baglandi(ws):
    """ws_konsol kancası: yeni konsol sekmesi defterin yetkili listesini ve Bekleyenler özetini alır (masa bağlantısı bu yoldan geçmez).
    Ortak onay önbelleği ORTAK_TAZE_SN'den eskiyse arka planda bir kez tazelenir (bağlantı beklemez; değişirse `bekleyenler` gelir)."""
    ortak_tazele(ORTAK_TAZE_SN)
    if D is None:
        return
    try:
        await ws.send_str(json.dumps(await liste_olayi(baglanti=True), ensure_ascii=False))
    except Exception:                            # noqa: BLE001
        P.GUNLUK.exception("görev defteri: liste")


async def liste_yolla():
    """Bütün konsol sekmelerine yetkili liste (arşiv temizliği gibi toplu değişiklikten sonra). Masa ve televizyon almaz."""
    if D is None:
        return
    veri = json.dumps(await liste_olayi(), ensure_ascii=False)
    for w in list(P.OTURUM.baglantilar):
        if getattr(w, "masa", None) is not None or getattr(w, "closed", False):
            continue
        try:
            await w.send_str(veri)
        except Exception:                        # noqa: BLE001
            pass


# ---------------------------------------------------------------------------------------------------- 4. aşama: Bekleyenler (Paket F)
# Sahibini bekleyen her şeyin modelsiz özeti (tasarım 2(a), 2(b), 3). Beş kaynak kur()'da BEKLEYEN_SAGLAYICI'ya kaydolur:
#   yerel  OTURUM.bekleyen (açık izin kartları)                    posta  POSTA, açık durumlar (P.POSTA_ACIK_DURUM)
#   ortak  panelin Ortak onay önbelleği (aşağıda)                  devir  devir_oku() kayıtları (Ortak'ta açık devirler)
#   gorev  etkin görevler: görünen durumu girdi / inceleme; ayrı sayaçta oneri
# Okunamayan (ya da biçim dışı, kayıtsız) kaynak "okunamadı" yazılır, öbürleri gösterilir. Ortak bu kurulumda kapalıysa (OrtakHatasi.kapali)
# okunamayan kaynak değildir: sayısı 0, satırı yok, onay.ortak_kapali: true. İmza: kümenin kimliklerinden kararlı özet
# (sha256, 16 hane). WS `bekleyenler` YALNIZ imza değişince (bekleyenler_denetle) ya da `maestro-gorev bekleyenler --yayinla` ile
# (başlıklı; saatte en çok BK_YAYIN_SAAT) gider: geçmişe yazılmaz, masaya / televizyona gitmez; bildirim, ses, TTS yok. Satır metinleri
# (konu, ajan adı: dış kaynaklı) kısaltılır ve yalnız arayüze gider (textContent); modele giden tek şey islem "bekleyenler"in tek satır
# sayı özetidir. Ortak önbelleği yeni dış çağrı döngüsü kurmaz: Onaylar penceresinin zaten yaptığı GET yanıtı önbelleğe yazılır
# (ortak_onay_bellek); aynı GET yalnız tasarımdaki anlarda ve tek uçuşla yinelenir: onay_bekliyor / beceri_kart olayı ve karar sonrası
# (hemen), konsol bağlanınca ve islem "bekleyenler"de önbellek ORTAK_TAZE_SN'den eskiyse, görünen konsol varken ORTAK_DONEM_SN'de bir
# (var olan 20 sn'lik kart döngüsünün donemsel kancası).
BK_KAYNAK_AD = {"yerel": "onay kartları", "posta": "posta önizlemeleri", "ortak": "Ortak", "devir": "devirler", "gorev": "görevler"}
BK_GORUNEN = ("girdi", "inceleme", "oneri")
BK_SATIR_EN_COK, BK_METIN_EN_COK, BK_KIMLIK_EN_COK = 5, 70, 80   # kaynak (görevde durum) başına karta giden satır; satır metni; kimlik
BK_BASLIK_EN_COK, BK_BASLIK_VARSAYILAN, BK_YAYIN_SAAT = 40, "Bekleyenler", 6
BK_GOVDE = frozenset({"islem", "yayinla", "baslik"})
ORTAK_YOL = "/api/v1/konsol/onay?durum=bekliyor"   # Onaylar penceresinin çağrısıyla aynı (api_ortak_liste)
ORTAK_TAZE_SN, ORTAK_DONEM_SN, ORTAK_SURE, ORTAK_BEKLE_SN = 120.0, 300.0, 10, 8.0
ORTAK_TETIK = frozenset({"onay_bekliyor", "beceri_kart"})


def bekleyen_saglayici_ekle(ad, islev):
    """Bekleyenler özetinin bir kaynağı. islev() → JSON'a çevrilebilir değer (eşzamanlı ya da async); bilinen adlar (BK_KAYNAK_AD) özete
    girer, aynı adla yeniden kayıt öncekinin yerini alır (sınamada sahte kaynak)."""
    if not isinstance(ad, str) or not callable(islev):
        raise ValueError("bekleyen sağlayıcısı: ad ve işlev gerekli")
    BEKLEYEN_SAGLAYICI[ad] = islev


async def bekleyenler():
    """Kayıtlı kaynakların ham değeri {ad: değer}; okunamayan kaynak {"hata": "okunamadı"} (öbürleri gösterilir). Günlüğe yalnız kaynak
    okunamaz olunca ve düzelince yazılır."""
    sonuc = {}
    for ad, islev in list(BEKLEYEN_SAGLAYICI.items()):
        try:
            v = islev()
            sonuc[ad] = (await v) if inspect.isawaitable(v) else v
            if ad in _BK_HATALI:
                _BK_HATALI.discard(ad)
                P.GUNLUK.info("bekleyenler: %s yeniden okunuyor", ad)
        except Exception:                        # noqa: BLE001
            if ad not in _BK_HATALI:
                _BK_HATALI.add(ad)
                P.GUNLUK.warning("bekleyenler: %s okunamadı", ad)
            sonuc[ad] = {"hata": "okunamadı"}
    return sonuc


def _kisa(v, n=BK_METIN_EN_COK):
    """Dış kaynaklı metin → tek satır; denetim ve biçim karakterleri (yön işaretleri dahil) atılır; en çok n karakter (yalnız görüntü)."""
    if not isinstance(v, str):
        return ""
    s = " ".join("".join(" " if c.isspace() else c for c in v if c.isspace() or unicodedata.category(c)[0] != "C").split())
    return s if len(s) <= n else s[:n - 1].rstrip() + "…"


BK_BASLIK_HARF = ("Lu", "Ll", "Lt", "Lo")      # lib/rutin.py gorev_basligi_gecerli / _HARF ile AYNI kural (test_panel_bekleyenler kilitler)


def baslik_gecerli(s):
    """--yayinla başlığı: rutin beyaz listesinin KATI kuralı (lib/rutin.py gorev_basligi_gecerli; panel o modülü içe aktarmaz): 1-40
    karakter, NFC, yalnız harf, ASCII rakam ve sözcükler arasında tek boşluk. Noktalama, adres, işaret yok (sahte uyarı başlığı basılamaz)."""
    return (isinstance(s, str) and 0 < len(s) <= BK_BASLIK_EN_COK and s == unicodedata.normalize("NFC", s) and s == s.strip(" ")
            and "  " not in s and all(c == " " or c in "0123456789" or unicodedata.category(c) in BK_BASLIK_HARF for c in s))


def _k_yerel():
    l = [(k, v) for k, v in list(P.OTURUM.bekleyen.items()) if isinstance(k, str) and isinstance(v, dict)]
    return {"kimlik": [k for k, _ in l],
            "satir": [{"id": k, "metin": " · ".join(x for x in (_kisa(v.get("arac"), 30), _kisa(v.get("aciklama"))) if x)} for k, v in l[:BK_SATIR_EN_COK]]}


def _k_posta():
    l = [(t, p) for t, p in list(P.POSTA.items()) if isinstance(p, dict) and p.get("durum") in P.POSTA_ACIK_DURUM]
    return {"kimlik": [t for t, _ in l], "satir": [{"id": t, "metin": _kisa(p.get("konu")) or "(konu yok)"} for t, p in l[:BK_SATIR_EN_COK]]}


def _k_ortak():
    o = BK["ortak"]
    if o["hata"] == "kapali":
        return {"kimlik": [], "satir": [], "kapali": True}
    if o["liste"] is None or o["hata"]:
        return {"hata": o["hata"] or "okunamadı"}
    return {"kimlik": [x["id"] for x in o["liste"]], "satir": o["liste"][:BK_SATIR_EN_COK]}


def _k_devir():
    l = sorted(((g, x) for g, x in P.devir_oku()["kayitlar"].items() if not P.devir_gizli(x)), key=lambda x: (float(x[1].get("an") or 0), x[0]))
    return {"kimlik": [g for g, _ in l], "satir": [{"id": g, "metin": _kisa(x.get("baslik")) or "(başlık yok)"} for g, x in l[:BK_SATIR_EN_COK]]}


def _k_gorev():
    if D is None:
        return {"hata": "okunamadı"}
    o, an, l = olgular(), int(time.time()), []
    with D.kilit:
        for g in D.liste():
            d = gd.gorunum(g, o, an)["durum"]
            if d in BK_GORUNEN:
                l.append((d, g.get("guncellendi") or 0, g["id"], g["baslik"]))
    l.sort(key=lambda x: (-x[1], x[2]))
    v = {d: [x[2] for x in l if x[0] == d] for d in BK_GORUNEN}
    v["kimlik"] = [x[2] for x in l]
    v["satir"] = [{"id": x[2], "durum": d, "metin": _kisa(x[3], 60)} for d in BK_GORUNEN for x in [y for y in l if y[0] == d][:BK_SATIR_EN_COK]]
    return v


def bekleyen_kaynaklari_kur():
    """Beş yerleşik kaynağı kaydeder (kur; sınamalar defteri kapatırken yeniden kurar)."""
    for ad, islev in (("yerel", _k_yerel), ("posta", _k_posta), ("ortak", _k_ortak), ("devir", _k_devir), ("gorev", _k_gorev)):
        bekleyen_saglayici_ekle(ad, islev)


def _kimlikli(v):
    return isinstance(v, dict) and not v.get("hata") and isinstance(v.get("kimlik"), list) and all(isinstance(x, str) for x in v["kimlik"])


def _satirlar(v, tur, en_cok=BK_SATIR_EN_COK):
    l = []
    for x in v.get("satir") if isinstance(v.get("satir"), list) else ():
        if isinstance(x, dict) and isinstance(x.get("id"), str) and x["id"] and len(l) < en_cok:
            s = {"tur": tur, "id": x["id"][:BK_KIMLIK_EN_COK], "metin": _kisa(x.get("metin"))}
            if tur == "gorev":
                if x.get("durum") not in BK_GORUNEN:
                    continue
                s["durum"] = x["durum"]
            l.append(s)
    return l


def ozet_kur(ham, an=None):
    """Kaynakların ham değeri (bekleyenler()) → özet (tasarım 3: `bekleyenler` olayının alanları, "t" ve "baslik" hariç). SAF: aynı girdiye
    aynı çıktı. Hata bildiren, biçim dışı ya da kayıtsız bilinen kaynak "okunamadı" (sayısı 0; imzada ayrı işaret: düzelince olay gider).
    toplam = onay (yerel + posta + ortak) + devir + görev (girdi + inceleme); oneri ayrı sayaç."""
    ham = ham if isinstance(ham, dict) else {}
    okunamadi, satir, parca = [], [], []
    v = {}
    for ad in BK_KAYNAK_AD:
        x = ham.get(ad)
        if ad == "gorev" and _kimlikli(x) and not all(isinstance(x.get(d), list) and all(isinstance(i, str) for i in x[d]) for d in BK_GORUNEN):
            x = None
        if _kimlikli(x):
            v[ad] = x
        else:
            v[ad] = None
            okunamadi.append(ad)
    ortak_hata = ""
    if v["ortak"] is None:
        h = ham.get("ortak")
        ortak_hata = "bekleniyor" if isinstance(h, dict) and h.get("hata") == "bekleniyor" else "okunamadı"
        parca.append("o?:" + ortak_hata)
    for ad, on in (("yerel", "y"), ("posta", "p"), ("ortak", "o"), ("devir", "d")):
        if v[ad] is not None:
            parca += ["%s:%s" % (on, k) for k in v[ad]["kimlik"]]
            satir += _satirlar(v[ad], ad)
    g = {d: list(v["gorev"][d]) if v["gorev"] is not None else [] for d in BK_GORUNEN}
    for d in BK_GORUNEN:
        parca += ["g:%s:%s" % (d, k) for k in g[d]]
    if v["gorev"] is not None:
        satir += _satirlar(v["gorev"], "gorev", BK_SATIR_EN_COK * len(BK_GORUNEN))
    parca += ["x:" + ad for ad in okunamadi if ad != "ortak"]
    sayi = {ad: len(v[ad]["kimlik"]) if v[ad] is not None else 0 for ad in ("yerel", "posta", "ortak", "devir")}
    oz = {"imza": hashlib.sha256("\n".join(sorted(parca)).encode("utf-8")).hexdigest()[:16],
          "toplam": sayi["yerel"] + sayi["posta"] + sayi["ortak"] + sayi["devir"] + len(g["girdi"]) + len(g["inceleme"]), "oneri": len(g["oneri"]),
          "onay": dict({"yerel": sayi["yerel"], "posta": sayi["posta"], "ortak": sayi["ortak"], "ortak_hata": ortak_hata},
                       **({"ortak_kapali": True} if v["ortak"] is not None and v["ortak"].get("kapali") is True else {})),
          "devir": sayi["devir"], "gorev": g, "okunamadi": okunamadi, "satirlar": satir, "an": int(time.time()) if an is None else int(an)}
    oz["metin"] = ozet_metni(oz)
    return oz


def ozet_metni(oz):
    """Tek satır sayı özeti ("2 onay · 1 devir · 1 görev · 1 öneri"; hiçbiri yoksa "bekleyen yok"). Dış kaynaklı metin girmez: modele
    yalnız bu satır döner (maestro-gorev bekleyenler)."""
    o, g = oz["onay"], oz["gorev"]
    p = ["%d %s" % (n, ad) for n, ad in ((o["yerel"] + o["posta"] + o["ortak"], "onay"), (oz["devir"], "devir"),
                                         (len(g["girdi"]) + len(g["inceleme"]), "görev")) if n] or ["bekleyen yok"]
    if oz["oneri"]:
        p.append("%d öneri" % oz["oneri"])
    p += ["%s %s" % (BK_KAYNAK_AD[ad], "okunuyor" if ad == "ortak" and o["ortak_hata"] == "bekleniyor" else "okunamadı") for ad in oz["okunamadi"]]
    return " · ".join(p)


async def bekleyenler_ozeti():
    return ozet_kur(await bekleyenler())


def _olay(oz, baslik="", yayin=False):
    return dict({"t": "bekleyenler"}, **oz, baslik=baslik, **({"yayin": True} if yayin else {}))


async def bekleyenler_denetle():
    """Özeti kurar; imza son yayınlanandan farklıysa konsollara `bekleyenler` (geçmişe yazılmaz; masaya / televizyona gitmez). Kart ve
    posta olayı (panel.py _kart_gecikmeli), görev değişikliği, Ortak tazelemesi ve 20 sn'lik döngü çağırır. Hata yayını keser,
    çağırana yükselmez. Döner: yayınlandı mı."""
    try:
        oz = await bekleyenler_ozeti()
        if oz["imza"] == BK["imza"]:
            return False
        BK["imza"] = oz["imza"]                 # karşılaştırma ve yazma arasında bekleme yok: eşzamanlı iki denetim aynı olayı iki kez yollamaz
        await P.OTURUM.yayinla(_olay(oz), kaydet=False, masa_hali=None)
        return True
    except Exception:                            # noqa: BLE001
        P.GUNLUK.exception("bekleyenler: denetim")
        return False


async def bekleyenler_yayinla(baslik):
    """--yayinla: özet konsola başlıklı kart olarak (imza aynı olsa da; arayüz tek kartı yerinde günceller). Saatte en çok BK_YAYIN_SAAT;
    aşılırsa yayın atlanır. → (özet, yayınlandı mı)."""
    oz, q, m = await bekleyenler_ozeti(), BK["yayin"], time.monotonic()
    while q and m - q[0] >= 3600:
        q.popleft()
    if len(q) >= BK_YAYIN_SAAT:
        P.GUNLUK.info("bekleyenler: başlıklı kart atlandı (saatte en çok %d)", BK_YAYIN_SAAT)
        return oz, False
    q.append(m)
    BK["imza"] = oz["imza"]
    await P.OTURUM.yayinla(_olay(oz, baslik, yayin=True), kaydet=False, masa_hali=None)
    return oz, True


def _ortak_satirlar(l):
    s, gorulen = [], set()
    for x in l if isinstance(l, list) else ():
        no = x.get("id") if isinstance(x, dict) else None
        if isinstance(no, int) and not isinstance(no, bool) and 0 < no < 10 ** 12 and no not in gorulen:
            gorulen.add(no)
            s.append({"id": "O-%d" % no, "metin": " · ".join(y for y in (_kisa(x.get("isteyen"), 30), _kisa(x.get("konu"))) if y)})
    return s


async def ortak_onay_bellek(onaylar):
    """panel.py api_ortak_liste kancası: Onaylar penceresinin zaten yaptığı GET (bekleyen onaylar) yanıtı önbelleğe yazılır; ek çağrı yok."""
    BK["ortak"].update(liste=_ortak_satirlar(onaylar), hata="", an=time.monotonic())
    await bekleyenler_denetle()


def _gorunen_konsol():
    return any(getattr(w, "masa", None) is None and getattr(w, "gorunur", True) and not getattr(w, "closed", False)
               for w in list(P.OTURUM.baglantilar))


def ortak_tazele(yas=0.0):
    """Ortak onay önbelleğini arka planda tazeler (tek uçuş: süren çekim varsa o döner). yas > 0: son deneme yas sn'den yeniyse hiçbir şey
    (hata da deneme sayılır: Ortak'a ulaşılamazken her olayda yinelenmez). yas = 0 (olay, karar sonrası): hemen; istek Ortak'a gitmişken
    gelirse çekim bittiğinde bir kez daha (henüz gitmemişse gerek yok). → görev ya da None. Çekim sonunda bekleyenler_denetle."""
    o = BK["ortak"]
    try:
        dongu = asyncio.get_running_loop()
    except RuntimeError:
        return None
    g = o["gorev"]
    if g is not None and not g.done() and g.get_loop() is dongu:
        if not yas and o["giden"]:
            o["tekrar"] = True
        return g
    if yas and time.monotonic() - o["an"] < yas:
        return None
    o.update(an=time.monotonic(), tekrar=False, giden=False)
    o["gorev"] = dongu.create_task(_ortak_cek())
    return o["gorev"]


async def _ortak_cek():
    o = BK["ortak"]
    while True:
        o.update(tekrar=False, giden=True, an=time.monotonic())
        try:
            l = P.ortak_satirlar(await P.ortak_istek("GET", ORTAK_YOL, sure=ORTAK_SURE), "onaylar")
            o.update(liste=_ortak_satirlar(l), hata="")
        except asyncio.CancelledError:
            raise
        except Exception as e:                   # noqa: BLE001  (OrtakHatasi ya da beklenmeyen: satır "okunamadı", öbürleri gösterilir)
            hata = "kapali" if getattr(e, "kapali", False) else "okunamadı"
            if hata != "kapali" and o["hata"] != hata:
                P.GUNLUK.info("bekleyenler: Ortak onayları okunamadı (%s)", type(e).__name__)
            o.update(liste=None, hata=hata)
        o["giden"] = False
        if not o["tekrar"]:
            break
    await bekleyenler_denetle()


async def _bekleyen_donemsel():
    """donemsel kancası (20 sn): görünen konsol varken Ortak önbelleği ORTAK_DONEM_SN'de bir; imza denetimi (devir dosyası gibi kancasız
    değişiklikler en geç burada görünür)."""
    try:
        if _gorunen_konsol():
            ortak_tazele(ORTAK_DONEM_SN)
    except Exception:                            # noqa: BLE001
        P.GUNLUK.exception("bekleyenler: dönemsel")
    await bekleyenler_denetle()


async def api_bekleyenler(j):
    """islem "bekleyenler" (OKUMA: tur dışında da; sabah rutininin adımı modelsiz çağırır). Gövde {"islem", "yayinla"?: bool, "baslik"?: metin
    (yalnız yayinla ile)}. Önbellek ORTAK_TAZE_SN'den eskiyse Ortak en çok ORTAK_BEKLE_SN beklenir. Yanıt {"tamam", "metin": tek satır sayı
    özeti, "yayin": "yok" | "yayinlandi" | "atlandi"}; özetin satırları yanıta girmez (modele gitmez)."""
    if set(j) - BK_GOVDE:
        return _ret(400, "bekleyenler: bilinmeyen alan (%s)" % ", ".join(sorted(str(k)[:20] for k in set(j) - BK_GOVDE))[:120])
    yayinla, baslik = j.get("yayinla", False), j.get("baslik")
    if not isinstance(yayinla, bool) or (baslik is not None and (not isinstance(baslik, str) or len(baslik) > 400)):
        return _ret(400, "bekleyenler: yayinla evet/hayır, baslik en çok 400 karakterlik metin olmalı")
    if baslik is not None and not yayinla:
        return _ret(400, "bekleyenler: baslik yalnız yayinla ile verilir")
    try:
        t = ortak_tazele(ORTAK_TAZE_SN)
        if t is not None:
            await asyncio.wait({t}, timeout=ORTAK_BEKLE_SN)
        atildi = False
        if yayinla:                              # kurala uymayan başlık reddedilmez: atılır, kart başlıksız çıkar
            b, atildi = (BK_BASLIK_VARSAYILAN, False) if baslik is None else (baslik, False) if baslik_gecerli(baslik) else ("", True)
            oz, oldu = await bekleyenler_yayinla(b)
        else:
            oz, oldu = await bekleyenler_ozeti(), None
    except Exception:                            # noqa: BLE001
        P.GUNLUK.exception("bekleyenler: beklenmeyen hata")
        return _ret(500, "bekleyenler iç hatası; ayrıntı panel günlüğünde")
    metin = oz["metin"] + (" (kart yayınlanmadı: saatte en çok %d)" % BK_YAYIN_SAAT if oldu is False else "") + (" (başlık atıldı)" if atildi else "")
    return _yanit(dict({"tamam": True, "metin": metin, "yayin": "yok" if oldu is None else "yayinlandi" if oldu else "atlandi"},
                       **({"baslik_atildi": True} if atildi else {})))


# ---------------------------------------------------------------------------------------------------- Maestro'ya notlar
def _not_ekle(gid):
    if gid in NOTLAR:
        NOTLAR.remove(gid)
    NOTLAR.append(gid)
    del NOTLAR[:-NOT_EN_COK]


def _sahip_notu(metin):
    SAHIP_NOTLARI.append(metin)
    del SAHIP_NOTLARI[:-NOT_EN_COK]


def notlar_satiri():
    """Bekleyen panel notları → tek satır (gd.tur_notu; sahibin "İncelemeyi kapat"ı ayrıca) ya da ""; okununca boşalır. En çok 300."""
    s = gd.tur_notu(D, list(NOTLAR)) if NOTLAR and D is not None else ""
    if SAHIP_NOTLARI:
        ek = "; ".join(SAHIP_NOTLARI)
        s = (s + "; " + ek) if s else gd.NOT_ON + ek
    del NOTLAR[:]
    del SAHIP_NOTLARI[:]
    n = gd.SINIR["not_satiri"]
    return s if len(s) <= n else s[:n - 1] + "…"


def taze_baglam():
    """Oturum.baslat kancası (--resume olmadan açılış): yeni Claude bağlamının ilk turuna açık görevlerin dökümü eklenir (bir kez)."""
    DURUM["acilis_gerek"] = True


def soz_ekleri(m, slack=False):
    """Oturum.gonder kancası (söz, notlar ve özet kurulduktan sonra): "" ya da "\\n\\n" ile ayrılmış satırlar. Sıra: odak satırı (sahibin
    sözü konsolda seçili görevle geldiyse; gd.kayit_satiri odak), panel notları (Slack turunda beklerler), açılış notu (taze bağlamın ilk
    turu; açık görev yoksa hiçbir şey). Satırlar ayraçsızdır ve yine nötrleyiciden geçer. Sonuç sözde saklanır: API yedeğinde yeniden
    gönderilen söz aynı ekleri taşır (notlar ikinci kez tüketilmez)."""
    if D is None:
        return ""
    if "_gorev_ek" in m:
        return m["_gorev_ek"]
    try:
        satirlar = []
        gid = m.get("gorev_odak")
        if isinstance(gid, str) and not isinstance(m.get("gorev"), dict):
            with D.kilit:
                g = D.al(gid)
                g = copy.deepcopy(g) if g is not None and not g.get("arsiv") else None
            if g is not None:
                satirlar.append(gd.kayit_satiri(g, olgular(), int(time.time()), odak=True))
        if not slack:
            satirlar.append(notlar_satiri())
        if DURUM["acilis_gerek"]:
            DURUM["acilis_gerek"] = False
            satirlar.append(gd.acilis_notu(D))
        ek = "".join("\n\n" + ekart.isaret_notrle(s) for s in satirlar if s)
    except Exception:                            # noqa: BLE001  (not yardımcıdır: söz notsuz gider)
        P.GUNLUK.exception("görev defteri: söz ekleri")
        ek = ""
    m["_gorev_ek"] = ek
    return ek


def odak(j):
    """ws_konsol kancası: kullanici iletisinin `gorev` alanı ("G-n": konsolda seçili görev; Paket D) → {"gorev_odak": kimlik} ya da {}.
    Biçim dışı, defterde olmayan ya da arşivdeki kimlik yok sayılır."""
    gid = j.get("gorev") if isinstance(j, dict) else None
    if D is None or not isinstance(gid, str) or not gd.KIMLIK_RE.fullmatch(gid):
        return {}
    with D.kilit:
        g = D.al(gid)
        return {"gorev_odak": gid} if g is not None and not g.get("arsiv") else {}


def yanki(m, olay):
    """Oturum.gonder kancası (yankı yayınlanmadan önce). Düğme sözü (m["gorev"]: yalnız panel koyar): balon "Görev G-12 · Durdur" (yorumda
    sahibin metni) ve olay["gorev"] = {id, eylem}; sözün sonundaki kayıt satırı gönderim anındaki defterden yenilenir. Odakta yazılan söz:
    olay["gorev"] = {id, odak: true} (metin aynen)."""
    x = m.get("gorev")
    if isinstance(x, dict):
        gid, eylem = x.get("id"), x.get("eylem")
        if not (isinstance(gid, str) and gd.KIMLIK_RE.fullmatch(gid) and isinstance(eylem, str) and eylem in gd.EYLEM_YAZI):
            return
        olay["gorev"] = {"id": gid, "eylem": eylem}
        bas, _, son = str(m.get("metin") or "").rpartition("\n\n")   # cümle (ya da yorum) + boş satır + kayıt satırı (satır sonsuz)
        olay["metin"] = bas if eylem == "yorum" and bas else gd.soz_gorunen(gid, eylem)
        if D is not None and bas and son.startswith(gd.KAYIT_ON):
            try:
                with D.kilit:
                    g = D.al(gid)
                    g = copy.deepcopy(g) if g is not None else None
                if g is not None:
                    m["metin"] = bas + "\n\n" + gd.kayit_satiri(g, olgular(), int(time.time()))
            except Exception:                    # noqa: BLE001  (eski satır kalır)
                P.GUNLUK.exception("görev defteri: kayıt satırı")
    elif isinstance(m.get("gorev_odak"), str):
        olay["gorev"] = {"id": m["gorev_odak"], "odak": True}


def soz_gitmedi(m):
    """Düğme sözü Claude'a gitmeden iptal edildi (Durdur, sira_iptal, dur_kapat): 5 sn'lik yineleme kilidi kalkar (düğme yeniden basılabilir)."""
    x = m.get("gorev") if isinstance(m, dict) else None
    if isinstance(x, dict):
        P._SOZ_SON.pop(("gorev", x.get("id"), x.get("eylem")), None)


# ---------------------------------------------------------------------------------------------------- akış kancaları (alt ajan, Engine)
def _tur_anahtari():
    """Etkin ana turun tekil kimliği: ("ana", Oturum.tur_no). Tek kalıcı oturum vardır ve tur_no süreç boyunca yalnız artar (yardımcı
    süreçler: MCP oturumu, devir oturumu kendi sayaçlarını tutmaz ve bu uca ulaşamaz); tur başına 3 açılış / 1 öneri sınırı buna dayanır."""
    return ("ana", P.OTURUM.tur_no)


def _dokunuldu(tur, gid):
    if DURUM["tur"] != tur:
        DURUM["tur"], DURUM["dokunulan"] = tur, set()
    DURUM["dokunulan"].add(gid)


def _tek_dokunulan():
    """İşaretsiz alt ajan: bu turda /api/gorev ile dokunulan TEK görev varsa o (görev düzeyi bağ); yoksa None (tahmin edilmez)."""
    if P.OTURUM.t is None or DURUM["tur"] != _tur_anahtari() or len(DURUM["dokunulan"]) != 1:
        return None
    return next(iter(DURUM["dokunulan"]))


async def _canli_yayin(gid):
    if time.monotonic() - _YAYIN.get(gid, -1e9) >= ILERLEME_SN:
        await yayinla(gid)


async def arac_basladi(b, ust=None):
    """Oturum.isle kancası (tool_use). YALNIZ ana ajanın (ust yok) Agent / Task (ya da run_in_background Bash) çağrısı: açıklaması
    "G-12/3 …" ya da "G-12 …" ile başlıyorsa
    kosu_bagla (adım sirada / hata ise oto suruyor; görev yoksa, kapalıysa ya da adım bitmişse çekirdek bağı görev düzeyine alır ya da
    hiç kurmaz). İşaretsiz ana ajan Agent'ı: bu turda dokunulan tek görev varsa görev düzeyi bağ. Bağlı alt ajanın kendi araç çağrısı
    canlı sayacı artırır."""
    if D is None or not isinstance(b, dict):
        return
    try:
        if ust:                                  # alt ajanın kendi araç çağrısı: yalnız canlı sayaç; işaret ve bağ yalnız ana ajanınkinde
            if ust in KOSU:
                c = CANLI.setdefault(ust, {"arac": 0, "jeton": 0})
                c["arac"] += 1
                await _canli_yayin(KOSU[ust]["gid"])
            return
        girdi = b.get("input") if isinstance(b.get("input"), dict) else {}
        ad, kimlik = b.get("name"), b.get("id")
        if ad in ("Agent", "Task"):
            tur = "ajan"
        elif ad == "Bash" and girdi.get("run_in_background") is True:
            tur = "arkaplan"
        else:
            return
        isaret = gd.isaret_coz(girdi.get("description"))
        if isaret is not None:
            gid, adim = isaret
        elif tur == "ajan":
            gid, adim = _tek_dokunulan(), None
        else:
            return
        if gid is None:
            return
        tip = girdi.get("subagent_type") if tur == "ajan" else ""
        sonuc = gd.kosu_bagla(D, gid, kimlik, tur=tur, ad=tip if isinstance(tip, str) else "", adim=adim)
        if sonuc is None:
            P.GUNLUK.info("görev defteri: %s işaretli koşu bağlanmadı (görev yok, kapalı ya da koşu bağlı)", gid)
            return
        g, bilgi = sonuc
        KOSU[kimlik] = {"gid": gid, "arkaplan": tur == "arkaplan" or girdi.get("run_in_background") is True}
        CANLI.setdefault(kimlik, {"arac": 0, "jeton": 0})
        P.GUNLUK.info("görev defteri: %s %s bağlandı (adım %s%s)", gid, gd.KOSU_YAZI[tur], bilgi.get("adim") or "-", "" if isaret else ", işaretsiz")
        await _degisti(g)
    except Exception:                            # noqa: BLE001  (akış işlemeyi durdurmaz)
        P.GUNLUK.exception("görev defteri: koşu bağı")


async def _kosu_bitir(kimlik, hata):
    k, c = KOSU.pop(kimlik, None), CANLI.pop(kimlik, {})
    if D is None or k is None:
        return
    sonuc = gd.kosu_bitti(D, kimlik, hata=hata, arac=c.get("arac"), jeton=c.get("jeton"))
    if sonuc is not None:
        await _degisti(sonuc[0], notla=True)


async def arac_sonucu(b):
    """Oturum.isle kancası (tool_result; "Async agent launched" atlamasından ÖNCE). Bağlı koşunun sonucu → kosu_bitti (hata: is_error).
    Arka plan ajanının başlatma yanıtı ve arka plan Bash'in yanıtı bitiş değildir (task_notification bekler)."""
    if D is None or not isinstance(b, dict):
        return
    kimlik = b.get("tool_use_id")
    k = KOSU.get(kimlik)
    if k is None:
        return
    try:
        if k["arkaplan"] or str(P.sonuc_metni(b.get("content"))).startswith("Async agent launched"):
            k["arkaplan"] = True
            return
        await _kosu_bitir(kimlik, bool(b.get("is_error")))
    except Exception:                            # noqa: BLE001
        P.GUNLUK.exception("görev defteri: koşu sonucu")


async def arka_plan_bitti(kimlik, hata):
    """Oturum.isle kancası (task_notification): bağlı arka plan koşusu bitti."""
    if D is not None and kimlik in KOSU:
        try:
            await _kosu_bitir(kimlik, bool(hata))
        except Exception:                        # noqa: BLE001
            P.GUNLUK.exception("görev defteri: arka plan sonucu")


async def ilerleme(kimlik, arac=None, jeton=None):
    """Oturum.isle kancası (task_progress): bağlı koşunun canlı sayaçları (bellekte); görev başına en çok 2 sn'de bir gorev_durum."""
    k = KOSU.get(kimlik)
    if D is None or k is None:
        return
    c = CANLI.setdefault(kimlik, {"arac": 0, "jeton": 0})
    for alan, v in (("arac", arac), ("jeton", jeton)):
        if isinstance(v, int) and not isinstance(v, bool) and v >= 0:
            c[alan] = max(c[alan], v)
    try:
        await _canli_yayin(k["gid"])
    except Exception:                            # noqa: BLE001
        P.GUNLUK.exception("görev defteri: ilerleme")


async def _kosu_kopar(kimlik, neden):
    k, _ = KOSU.pop(kimlik, None), CANLI.pop(kimlik, None)
    if D is None or k is None:
        return
    sonuc = gd.kosu_kopar(D, kimlik, neden)
    if sonuc is not None:
        await _degisti(sonuc[0], notla=True)


async def tur_bitti(durduruldu=False):
    """Oturum.isle kancası (result): ön planda bağlanıp sonucu gelmemiş koşu (Durdur'la kesilen alt ajan) koptu (gd.kosu_kopar; adım hata,
    hiçbir zaman tamam değil; neden sabit ve ayraçsız); arka plandakiler sürer. Görev durumu değişmez."""
    neden = KOSU_NEDEN["durdur" if durduruldu else "tur"]
    for kimlik in [k for k, v in KOSU.items() if not v["arkaplan"]]:
        try:
            await _kosu_kopar(kimlik, neden)
        except Exception:                        # noqa: BLE001
            P.GUNLUK.exception("görev defteri: tur sonu")


async def oturum_kapandi():
    """Oturum.kapat kancası (boşta kapanış, sıfırlama, Durdur'un süreç kapatması, API yedeği geçişi, panel kapanışı): sürecin koşuları onunla
    biter; defterdeki süren bağlar `koptu`, adımları hata (oto). Maestro'ya not."""
    KOSU.clear()
    CANLI.clear()
    if D is None:
        return
    try:
        degisen = gd.kosular_kopar(D, KOSU_NEDEN["oturum"])
    except Exception:                            # noqa: BLE001
        P.GUNLUK.exception("görev defteri: oturum kapanışı")
        return
    for g in degisen:
        await _degisti(g, notla=True)


async def engine_olayi(o):
    """engine_olay_bildir kancası (Ortak'ın olay akışı; yeni ağ çağrısı yok): gorev_bitti → engine_bitti (bağın adımı tamam; adımsız ya da
    son adımsa görev "incelemeye hazır", sohbete satır), gorev_engellendi → engine_engellendi. Olay yalnız Maestro'nun açtığı Engine
    görevleri için gelir; başka yoldan açılmış Engine kaydında görev bayat kuralına düşer. Bekleyenler: onay_bekliyor / beceri_kart Ortak onay
    önbelleğini tazeler (tek uçuş, arka planda; bitince imza denetimi). maestro_devir'in açtığı devir kaydını 20 sn'lik döngünün denetimi
    görür (Engine olay yolu kendi yayınından başka olay yollamaz)."""
    if not isinstance(o, dict):
        return
    tur, ubd = o.get("tur"), o.get("tanitici")
    if tur in ORTAK_TETIK:
        ortak_tazele()
    if D is None or tur not in ("gorev_bitti", "gorev_engellendi") or not isinstance(ubd, str) or not gd.UBD_RE.fullmatch(ubd):
        return
    try:
        for g, bilgi in (gd.engine_bitti(D, ubd) if tur == "gorev_bitti" else gd.engine_engellendi(D, ubd)):
            await _degisti(g, bilgi, satir=True, notla=True)
    except Exception:                            # noqa: BLE001  (Engine bildirimi sürer)
        P.GUNLUK.exception("görev defteri: Engine olayı")


async def donemsel(an=None):
    """kart_esitle_dongusu kancası (20 sn'lik var olan döngü; ayrı zamanlayıcı yok): saatte bir bayat_uygula (72 saat: durduruldu, not)
    ve bayat rozeti değişen görevin yayını; günde bir arsiv_temizle (değiştiyse konsollara liste). Bekleyenler: _bekleyen_donemsel."""
    await _bekleyen_donemsel()
    if D is None:
        return
    m = time.monotonic()
    try:
        if m - DURUM["bayat"] >= DONEM_BAYAT_SN:
            DURUM["bayat"] = m
            for g in gd.bayat_uygula(D, an=an):
                await _degisti(g, notla=True, an=an)
            simdi = int(time.time()) if an is None else an
            with D.kilit:
                degisen = [g["id"] for g in D.liste() if g["id"] in _BAYAT and gd.bayat(g, simdi) != _BAYAT[g["id"]]]
            for gid in degisen:
                await yayinla(gid, an=an)
        if m - DURUM["arsiv"] >= DONEM_ARSIV_SN:
            DURUM["arsiv"] = m
            s = gd.arsiv_temizle(D, an=an, arsiv_gun=P.ayar_al("MAESTRO_GOREV_ARSIV_GUN"))
            for gid in s["silinen"]:                # silinen görevin yayın kayıtları da düşer
                _YAYIN.pop(gid, None)
                _BAYAT.pop(gid, None)
            if any(s.values()):
                await liste_yolla()
    except Exception:                            # noqa: BLE001  (döngü durmaz)
        P.GUNLUK.exception("görev defteri: dönemsel bakım")


# ---------------------------------------------------------------------------------------------------- uçlar
def _yanit(govde, kod=200):
    return web.json_response(govde, status=kod, headers={"Cache-Control": "no-store"})


def _ret(kod, metin):
    return _yanit({"tamam": False, "metin": metin}, kod)


def _etkin_tur():
    """Değiştiren işlemin turu → (t, "") ya da (None, neden). maestro-kart emsali: etkin ana tur (hızlı yolda self.t yok), kapanış ve
    beceri turu değil; sahibin Durdur'a bastığı tur da değil (süren alt ajan ya da yarım kalan komut defteri değiştiremez)."""
    o = P.OTURUM
    if o.kapanis_suruyor:
        return None, "oturum kapanıyor; görev defteri değişmez"
    t = o.t if o.mesgul and o.t is not None and not o.t.get("sessiz") else None
    if t is None:
        return None, "görev defteri yalnız tur içinde değişir"
    if t.get("durduruldu"):
        return None, "tur durduruldu; görev defteri değişmez"
    if t.get("beceri"):
        return None, "otomatik beceri turunda görev defteri değişmez"
    return t, ""


def _kaynak(t):
    if t.get("slack") is not None:
        return "slack"
    if t.get("ic") in ("rutin", "beceri"):
        return t["ic"]
    if t.get("kendiliginden"):
        return "kendiliginden"
    k = (t.get("kaynak") or {}).get("tur")
    return k if k in ("konsol", "masa") else "konsol"


async def api_gorev(req):
    """POST /api/gorev: `maestro-gorev` (Paket B). Gövde gd.uygula sözleşmesi. Yanıt: 200 {"tamam": true, "metin", "gorev"}; ret: HTTP kodu
    GorevHatasi.kod (400 geçersiz, 404 yok, 409 durum / tur dışı, 429 sınır, 500 yazma), gövde {"tamam": false, "metin"}."""
    if not P.yerel_istek(req):
        return _ret(403, "yalnız yerel")
    if (req.content_length or 0) > GOVDE_EN_COK:
        return _ret(413, "gövde en çok %d bayt" % GOVDE_EN_COK)
    ham = await req.read()
    if len(ham) > GOVDE_EN_COK:
        return _ret(413, "gövde en çok %d bayt" % GOVDE_EN_COK)
    try:
        j = json.loads(ham.decode("utf-8"))
    except (UnicodeDecodeError, ValueError, RecursionError):
        j = None
    if not isinstance(j, dict):
        return _ret(400, "gövde JSON nesnesi olmalı")
    islem = j.get("islem")
    if islem == "bekleyenler":                   # 4. aşama (Paket F): okuma, tur dışında da; defter kapalıyken de (görevler "okunamadı")
        return await api_bekleyenler(j)
    if D is None:
        return _ret(503, "görev defteri açılamadı")
    tur_no, kaynak = None, "konsol"
    if isinstance(islem, str) and islem in gd.ISLEMLER and islem not in OKUMA:
        t, neden = _etkin_tur()
        if t is None:
            return _ret(409, neden)
        tur_no, kaynak = _tur_anahtari(), _kaynak(t)
    try:
        r = gd.uygula(D, j, tur_no=tur_no, kim="maestro", kaynak=kaynak)
    except gd.GorevHatasi as h:
        return _ret(h.kod, h.metin)
    except Exception:                            # noqa: BLE001  (iz yalnız günlüğe; yanıtta genel ileti)
        P.GUNLUK.exception("görev defteri: beklenmeyen hata (işlem %s)", islem if isinstance(islem, str) and islem in gd.ISLEMLER else "?")
        return _ret(500, "görev defteri iç hatası; ayrıntı panel günlüğünde")
    g = r.get("gorev")
    if tur_no is not None and isinstance(g, dict):
        _dokunuldu(tur_no, g["id"])
        if islem == "ac":
            gun = time.strftime("%Y-%m-%d")
            DURUM["ac"] = (DURUM["ac"] if DURUM["gun"] == gun else 0) + 1
            DURUM["gun"] = gun
        await _degisti(g, r.get("bilgi"), satir=True)
    return _yanit({"tamam": True, "metin": r["metin"], "gorev": g})


async def api_gorevler(req):
    """GET /api/gorevler[?arsiv=1]: konsolun listesi (ayni_kaynak). Kayıt metinleri ham gider; arayüz yalnız textContent kullanır."""
    if not P.ayni_kaynak(req):
        return web.Response(status=403, text="kaynak reddedildi")
    if D is None:
        return _ret(503, "görev defteri açılamadı")
    an = int(time.time())
    return _yanit({"tamam": True, "gorevler": gd.disa_aktar_liste(D, olgular(), an, arsiv=req.query.get("arsiv") == "1"), "an": an})


async def api_gorev_ayrinti(req):
    """GET /api/gorevler/{id}: tek görev, tarihçesiyle (ayni_kaynak)."""
    if not P.ayni_kaynak(req):
        return web.Response(status=403, text="kaynak reddedildi")
    if D is None:
        return _ret(503, "görev defteri açılamadı")
    try:
        return _yanit({"tamam": True, "gorev": gd.disa_aktar(D, req.match_info["id"], olgular())})
    except gd.GorevHatasi as h:
        return _ret(h.kod, h.metin)


async def api_gorev_isaret(req):
    """POST /api/gorevler/{id}/{arsivle|geri-al|gizle|kapat}: sahibin modelsiz kayıt işareti (ag_kapi: posta Gönder'in kapısı). "kapat"
    ("İncelemeyi kapat": inceleme → bitti) Maestro'ya bir sonraki turda tek satır not bırakır; ek tur açmaz."""
    if (req.content_length or 0) > DUGME_GOVDE_EN_COK:
        return _ret(413, "gövde çok büyük")
    _, ret = await P.ag_kapi(req)
    if ret is not None:
        return ret
    if D is None:
        return _ret(503, "görev defteri açılamadı")
    gid, islem = req.match_info["id"], req.match_info["islem"]
    try:
        if islem == "kapat":
            g, b = gd.kapat(D, gid)
        elif islem == "gizle":
            g, b = gd.gizle(D, gid)
        else:
            g, b = gd.arsivle(D, gid, geri=islem == "geri-al")
    except gd.GorevHatasi as h:
        return _ret(h.kod, h.metin)
    except Exception:                            # noqa: BLE001
        P.GUNLUK.exception("görev defteri: beklenmeyen hata (işaret %s)", islem)
        return _ret(500, "görev defteri iç hatası; ayrıntı panel günlüğünde")
    if islem == "kapat":
        _sahip_notu("%s: patron incelemeyi kapattı (bitti)" % gid)
    P.GUNLUK.info("görev defteri: %s %s (sahip, %s)", gid, islem, req.get("ag_eposta") or "-")
    await _degisti(g, b, satir=True)
    return _yanit({"tamam": True, "metin": gd.kisa_cikti(ISARET_YAZI[islem], g, b), "gorev": _disa(gid)})


async def api_gorev_soz(req):
    """POST /api/gorevler/{id}/soz {eylem, metin?, b?, sesli?, tts_model?, cid?}: sahibin görev düğmesi (ag_kapi). Doğrulama sırası: görev
    var mı (404); eylem bilinen bir ad mı, metin yalnız yorumda (400); eylem görünen durumda geçerli mi (409, gd.soz_gecerli); kuyruk dolu
    (429); aynı (kimlik, eylem) 5 sn içinde (409). Etiket ve cümle çekirdekten (gd.etiketli_soz), istemciden yalnız eylemin adı ve yorumun
    metni gelir (yorum gonder'de nötrlenir; en çok 2000). Söz hizli_yok ile sıraya girer."""
    if (req.content_length or 0) > DUGME_GOVDE_EN_COK:
        return _ret(413, "gövde çok büyük")
    j, ret = await P.ag_kapi(req)
    if ret is not None:
        return ret
    if D is None:
        return _ret(503, "görev defteri açılamadı")
    gid = req.match_info["id"]
    with D.kilit:
        g = D.al(gid)
        g = copy.deepcopy(g) if g is not None else None
    if g is None:
        return _ret(404, "%s yok" % gid)
    eylem, metin = j.get("eylem"), j.get("metin")
    if not isinstance(eylem, str) or eylem not in gd.SOZ_GECERLI:
        return _ret(400, "bilinmeyen eylem")
    if eylem != "yorum" and metin not in (None, ""):
        return _ret(400, "metin yalnız yorum eyleminde verilir")
    try:
        etiket, govde = gd.etiketli_soz(g, eylem, metin if eylem == "yorum" else "", olgular(), int(time.time()))
    except gd.GorevHatasi as h:
        return _ret(h.kod, h.metin)
    anahtar = ("gorev", gid, eylem)
    engel = P.etiketli_soz_engeli(anahtar)
    if engel:
        return _ret(engel[0], engel[1])
    cid = j.get("cid") if isinstance(j.get("cid"), str) and P.CID_RE.fullmatch(j["cid"]) else None
    onunde = P.etiketli_soz_koy(etiket, govde, ws=P.konsol_bid(j.get("b")), sesli=j.get("sesli") is True, tts_model=j.get("tts_model"),
                                anahtar=anahtar, ek=dict({"gorev": {"id": gid, "eylem": eylem}}, **({"cid": cid} if cid else {})))
    P.GUNLUK.info("görev düğmesi: %s %s sıraya girdi (önünde %d)", gid, eylem, onunde)
    return _yanit({"tamam": True, "sirada": onunde})


def yollar(app):
    app.router.add_post("/api/gorev", api_gorev)                                                             # maestro-gorev (yerel anahtar)
    app.router.add_get("/api/gorevler", api_gorevler)                                                        # konsol: liste (aynı kaynak)
    app.router.add_get("/api/gorevler/{id:%s}" % KIMLIK_YOL, api_gorev_ayrinti)                              # konsol: ayrıntı (aynı kaynak)
    app.router.add_post("/api/gorevler/{id:%s}/{islem:arsivle|geri-al|gizle|kapat}" % KIMLIK_YOL, api_gorev_isaret)   # ag_kapi
    app.router.add_post("/api/gorevler/{id:%s}/soz" % KIMLIK_YOL, api_gorev_soz)                             # ag_kapi; etiketli söz
