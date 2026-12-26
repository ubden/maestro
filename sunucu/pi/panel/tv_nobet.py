# -*- coding: utf-8 -*-
"""Nöbet kipi (TV ikinci aşama, 2026-12-02): televizyonun kamerasıyla ev güvenliği, panelin saf kuralları.

Sahibinin sözleri: "Bir nevi güvenlik kamerası olarak kullanabilirim. Alarm, monitoring, uyarı özelliklerini açabilirim."
"Nöbet kipini aç deyince arayüzde de Tesla gibi Nöbetçi açılsın." "TV açık değilken, örneğin konsolda ya da Ana PC'den 'nöbet
kipini aç', 'ev güvenliğini başlat' dersem TV'de uygulama açılır, Nöbetçi aktif olur, 'nöbet kipi açıldı' der, olur biter."

Kararlar: nöbet kipi varsayılan KAPALI, yalnız sahibinin sözüyle açılır (kartsız); açma zinciri "televizyona geç" gibi
(uyandır → Maestro TV'yi öne al → bağlanmasını bekle → kamerayı nöbette başlat), onay cümlesi SORAN cihazdan söylenir (ses ucu
televizyona taşınmaz); başarısızlıkta net neden ve nöbet AÇILMAZ (yarım durum yok). Hareket cihazda algılanır; olayda 1-3 kare
panele gelir; panel olayı kaydeder (JSONL + kareler, MAESTRO_NOBET_SAKLA_GUN, varsayılan 7 gün), sahibine Slack DM (ortak
bildirim biçimi: aynı mesaj güncellenir, ilk kare iş parçacığına eklenir; MAESTRO_NOBET_SLACK_GORUNTU=0 görüntüsüz), telefon
bildirimi ve SENSEI duyurusu yollar. Sürekli kayıt YOK. Televizyon uyur ya da uygulama önden çekilirse nöbet "duraklatıldı"
olur, sahibine BİR KEZ bildirilir, koşul dönünce kendiliğinden sürer.

Saf işlevler: ayar, sözler ve cümleler, olay kaydı satırları, saklama süresi, Slack yükü. Ağ, dosya ve panel durumu tv_asama2'de.
"""
import json
import os
import random
import re
import time

import sese_hazirla

DURUMLAR = ("kapali", "acik", "duraklatildi")
OLAY_RE = re.compile(r"[a-z0-9]{2,24}")
KARE_ADI_RE = re.compile(r"(?P<olay>[a-z0-9]{2,24})-(?P<sira>[1-3])\.jpg")
# Panel ayardan kurar (panel.ayar_uygula): MAESTRO_SLACK_SIMGE (boşsa simge yok), MAESTRO_BILDIRIM_ETIKET ve konsolun adresi
# (MAESTRO_KONSOL_ADRES'in ilki, "https://…/"; boşsa "Kayıtlar" düğmesi yok).
SIMGE, ETIKET, KONSOL = "", "Maestro", ""
ISLEV = "Nöbet"
RENK = {"olay": "#E01E5A", "acik": "#2BAC76", "duraklatildi": "#ECB22E", "kapali": "#97AAB3"}


def _al(o, k, v=""):
    return str((o or {}).get(k, v) or "")          # o: panel.ops_env() (ayar.harita: konsol, ops.env ve ortam birleşik)


def _acik(s, v):
    s = str(s or "").strip().lower()
    if not s:
        return v
    return s not in ("0", "hayir", "hayır", "kapali", "kapalı", "false", "no", "off")


def _sayi(s, v, alt, ust, tur=int):
    try:
        return max(alt, min(ust, tur(str(s).strip().replace(",", "."))))
    except (TypeError, ValueError):
        return v


def ayar(o=None):
    """ops.env (yoksa ortam): MAESTRO_NOBET_DUYARLILIK (dusuk|orta|yuksek), _SOGUMA_SN (30), _FPS (3; 1-4), _KALITE (80),
    _SLACK (1), _SLACK_GORUNTU (1), _PUSH (1), _SENSEI (1), _TV_IKAZ (1: nöbet açılınca televizyon sesli "Nöbet kipi devrede, ev güvenlik sistemleri aktif" der), _ARKA (0: yalnız Maestro TV önde ve ekran açıkken; 1: arka planda
    da sürer, ekranda gösterge olmaz), _SAKLA_GUN (7), _DIZIN (~/.local/state/maestro/nobet), _ONIZLEME (1: Nöbetçi
    görünümünde küçük önizleme; kareler cihazda kalır), _BILDIRIM_DK (telefon/SENSEI uyarıları arası en az, 5)."""
    d = _al(o, "MAESTRO_NOBET_DUYARLILIK", "orta").strip().lower()
    return {"duyarlilik": d if d in ("dusuk", "orta", "yuksek") else "orta",
            "soguma_sn": _sayi(_al(o, "MAESTRO_NOBET_SOGUMA_SN"), 30, 5, 600),
            "fps": _sayi(_al(o, "MAESTRO_NOBET_FPS"), 3.0, 1.0, 4.0, float),
            "kalite": _sayi(_al(o, "MAESTRO_NOBET_KALITE"), 80, 30, 95),
            "slack": _acik(_al(o, "MAESTRO_NOBET_SLACK"), True),
            "slack_goruntu": _acik(_al(o, "MAESTRO_NOBET_SLACK_GORUNTU"), True),
            "push": _acik(_al(o, "MAESTRO_NOBET_PUSH"), True),
            "sensei": _acik(_al(o, "MAESTRO_NOBET_SENSEI"), True),
            "arka": _acik(_al(o, "MAESTRO_NOBET_ARKA"), False),
            "onizleme": _acik(_al(o, "MAESTRO_NOBET_ONIZLEME"), True),
            "tv_ikaz": _acik(_al(o, "MAESTRO_NOBET_TV_IKAZ"), True),
            "sakla_gun": _sayi(_al(o, "MAESTRO_NOBET_SAKLA_GUN"), 7.0, 0.5, 90.0, float),
            "bildirim_dk": _sayi(_al(o, "MAESTRO_NOBET_BILDIRIM_DK"), 5.0, 0.0, 120.0, float),
            "dizin": os.path.expanduser(_al(o, "MAESTRO_NOBET_DIZIN", "~/.local/state/maestro/nobet"))}


def istek_olayi(belirtec, a, genislik=1280, yukseklik=720):
    """Uygulamaya: nöbeti başlat (yerli kamera bağlantısı)."""
    return {"t": "tv_kamera", "kip": "nobet", "belirtec": belirtec, "duyarlilik": a["duyarlilik"], "soguma_sn": a["soguma_sn"],
            "fps": a["fps"], "kalite": a["kalite"], "onizleme": a["onizleme"], "arka": a["arka"], "sure_sn": 3600,
            "genislik": genislik, "yukseklik": yukseklik}


# ---------------------------------------------------------------------------------------------------- cümleler
IKAZ = "Nöbet kipi devrede. Ev güvenlik sistemleri aktif."     # televizyonun KENDİ hoparlöründen, nöbet açılınca (2026-12-05)
ACILDI = ()                                # yer_ayarla kurar
ZATEN_ACIK = "Nöbet kipi zaten açık."
KAPANDI = "Nöbet kipini kapattım."
KAPANDI_OLAYLI = "Nöbet kipini kapattım; nöbette %d hareket kaydedildi."
ZATEN_KAPALI = "Nöbet kipi zaten kapalı."
ACAMADIM = "Nöbet kipini açamadım; %s."
DURDU = "Nöbet kipi durdu: %s. Koşul düzelince kendiliğinden sürecek."
SURDU = "Nöbet kipi yeniden çalışıyor."


def yer_ayarla(yer="Salon"):
    """Nöbet yerinin adı geçen cümleler (MAESTRO_TV_KAMERA_YER). Panel açılışta ve ayar değişince çağırır."""
    global KAMERA_ADI, HAREKET, ACILDI
    yer = str(yer or "Salon")
    KAMERA_ADI, HAREKET = yer + " kamerası", sese_hazirla.yer_ekli(yer, "de") + " hareket"
    ACILDI = ("Nöbet kipi açıldı.", "Nöbetteyim; %s izliyorum." % sese_hazirla.kucuk_bas(sese_hazirla.yer_ekli(yer, "i")),
              "Nöbet kipi açık; bir şey olursa haber veririm.")


yer_ayarla()
NEDEN = {
    "arka_planda": "televizyonda başka bir uygulama açıldı",
    "ekran_kapali": "televizyonun ekranı kapandı",
    "kamera_koptu": "kamera bağlantısı koptu",
    "kamera_yok": "televizyon kamerayı göremiyor",
    "kamera_izni_yok": "televizyonda uygulamanın kamera izni yok",
    "el_izni_kapali": "televizyonun kamera izni merkezde kapalı",
    "baglanti_yok": "televizyonun kamera bağlantısı koptu",
    "panel": "panel yeniden başladı",
    "zaman_asimi": "televizyon nöbeti başlattığını bildirmedi",
    "kamera_acilamadi": "kamera açılamadı",
    "pi_kare_yok": "Maestro'ya takılı kamera kare vermiyor",
}


def neden_metni(n):
    n = str(n or "")
    if n.startswith("kamera_hatasi_"):
        return "kamera hata verdi (%s)" % n[len("kamera_hatasi_"):]
    return NEDEN.get(n, n or "bilinmeyen neden")


def acildi_cumlesi(rnd=random):
    return rnd.choice(ACILDI)


def saat(an):
    return time.strftime("%H:%M", time.localtime(an))


# Saatin ayrılma eki okunuşa göre (tv-nobet.js tvSaatEki ile aynı kural): "21:04'ten", "22:33'ten", "21:20'den", "10:30'dan",
# "21:00'den". 2026-12-03 gerçek kullanım: sabit "'dan" "22:33'dan beri" yazıyordu.
_BIRLER = {"1": "'den", "2": "'den", "3": "'ten", "4": "'ten", "5": "'ten", "6": "'dan", "7": "'den", "8": "'den", "9": "'dan"}
_ONLAR = {"0": "'dan", "1": "'dan", "2": "'den", "3": "'dan", "4": "'tan", "5": "'den"}


def saat_eki(saat_metni):
    m = re.fullmatch(r"(\d\d):(\d\d)", str(saat_metni or ""))
    if not m:
        return "'den"
    p = m.group(1) if m.group(2) == "00" else m.group(2)
    return _BIRLER[p[1]] if p[1] != "0" else _ONLAR[p[0]]


def beri(an):
    """'22:33'ten beri'"""
    s = saat(an)
    return s + saat_eki(s) + " beri"


def ozet_cumlesi(durum, olaylar, simdi=None, baslangic=None):
    """"Nöbet kipi açık mı" / "bir şey oldu mu": durum + son olayların kısa özeti (en çok 3 saat)."""
    simdi = simdi if simdi is not None else time.time()
    if durum == "kapali" and not olaylar:
        return "Nöbet kipi kapalı; kayıtlı hareket yok."
    bas = {"acik": "Nöbet kipi açık", "duraklatildi": "Nöbet kipi duraklatıldı", "kapali": "Nöbet kipi kapalı"}[durum]
    if baslangic and durum != "kapali":
        bas += " (%s)" % beri(baslangic)
    if not olaylar:
        return bas + "; hareket olmadı." if durum != "kapali" else bas + "."
    son = sorted(olaylar, key=lambda o: o.get("an", 0))[-3:]
    return "%s; %d hareket, son%s %s." % (bas, len(olaylar), "ları" if len(son) > 1 else "u",
                                          ", ".join(saat(o.get("an", 0)) for o in son))


# ---------------------------------------------------------------------------------------------------- kayıt
def olay_satiri(olay, an, skor, bolgeler):
    return json.dumps({"t": "olay", "olay": olay, "an": round(float(an), 3), "skor": round(float(skor or 0), 3),
                       "bolgeler": [int(b) for b in (bolgeler or [])[:64] if isinstance(b, int)]}, ensure_ascii=False)


def kare_satiri(olay, ad, an):
    return json.dumps({"t": "kare", "olay": olay, "ad": ad, "an": round(float(an), 3)}, ensure_ascii=False)


def durum_satiri(durum, neden, an):
    return json.dumps({"t": "durum", "durum": durum, "neden": str(neden or "")[:60], "an": round(float(an), 3)}, ensure_ascii=False)


def kayit_oku(satirlar, en_eski=0.0):
    """JSONL satırları → olaylar listesi [{"olay", "an", "skor", "kareler": [ad]}] (en_eski'den yeni, eskiden yeniye)."""
    olay = {}
    for s in satirlar:
        try:
            j = json.loads(s)
        except (ValueError, TypeError):
            continue
        if not isinstance(j, dict) or float(j.get("an") or 0) < en_eski:
            continue
        if j.get("t") == "olay" and OLAY_RE.fullmatch(str(j.get("olay") or "")):
            olay[j["olay"]] = {"olay": j["olay"], "an": float(j["an"]), "skor": j.get("skor", 0), "kareler": []}
        elif j.get("t") == "kare" and j.get("olay") in olay and KARE_ADI_RE.fullmatch(str(j.get("ad") or "")):
            olay[j["olay"]]["kareler"].append(j["ad"])
    return sorted(olay.values(), key=lambda o: o["an"])


def kare_adi(olay, sira):
    a = "%s-%d.jpg" % (olay, int(sira))
    if not KARE_ADI_RE.fullmatch(a):
        raise ValueError("kare adı")
    return a


def silinecekler(dosyalar, simdi, sakla_gun):
    """[(ad, değişiklik zamanı)] → saklama süresini aşan kare adları."""
    sinir = simdi - sakla_gun * 86400
    return [ad for ad, an in dosyalar if KARE_ADI_RE.fullmatch(ad) and an < sinir]


def pencere_ogesi(olaylar, durum, baslangic=None, sakla_gun=7):
    """Konsoldaki "nöbet kayıtları" penceresi (pencere.js cizNobet): en yeni önde, en çok 60."""
    l = []
    for o in sorted(olaylar, key=lambda x: x.get("an", 0), reverse=True)[:60]:
        l.append({"olay": o["olay"], "saat": time.strftime("%d.%m %H:%M:%S", time.localtime(o["an"])),
                  "not": "hareket · skor %.2f" % float(o.get("skor") or 0), "kareler": list(o.get("kareler") or [])[:3]})
    oz = {"acik": "Nöbet kipi açık", "duraklatildi": "Nöbet kipi duraklatıldı", "kapali": "Nöbet kipi kapalı"}[durum]
    if baslangic and durum != "kapali":
        oz += " · %s" % beri(baslangic)
    return {"id": "tv-nobet-kayit", "tur": "nobet", "baslik": "Nöbet kayıtları", "olaylar": l, "boyut": "buyuk",
            "ozet": "%s · %d olay · kareler %g gün saklanır" % (oz, len(olaylar), sakla_gun)}


# ---------------------------------------------------------------------------------------------------- Slack (ortak bildirim biçimi)
def _kac(s):
    return str(s or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def slack_mesaji(durum, olay_sayisi, ilk_an=None, son_an=None, neden="", duyarlilik="orta", baslangic=None):
    """Nöbet oturumunun Slack DM'i (chat.postMessage / chat.update yükü; kanal ve ts hariç). Kural: gönderen uygulamanın kendisi (username/icon_url YOK); gönderen adının altında üst düzey context
    (küçük simge + kalın etiket · Nöbet); içerik renkli şeritli attachments içinde kompakt Block Kit: bir satır
    başlık + saat (sağda tek düğme), altında tek satır küçük ayrıntı. Durum değişince aynı mesaj güncellenir; nöbet kapanınca
    başlığın üstü çizilir, şerit yeşile döner."""
    if olay_sayisi > 0 and durum != "kapali":
        renk, emoji = RENK["olay"], "🚨"
        bas = "*%s* · %s" % (_kac(HAREKET), saat(ilk_an or time.time()))
        if olay_sayisi > 1:
            bas += "  _(+%d olay, son %s)_" % (olay_sayisi - 1, saat(son_an or ilk_an or time.time()))
    elif durum == "duraklatildi":
        renk, emoji, bas = RENK["duraklatildi"], "🟡", "*Nöbet kipi duraklatıldı* · %s" % _kac(neden_metni(neden))
    elif durum == "kapali":
        renk, emoji = RENK["kapali"], "✅"
        bas = "~Nöbet kipi~ kapandı" + (" · %d hareket" % olay_sayisi if olay_sayisi else " · hareket yok")
    else:
        renk, emoji, bas = RENK["acik"], "🛡️", "*Nöbet kipi açık* · %s" % saat(baslangic or time.time())
    if durum == "duraklatildi" and olay_sayisi > 0:
        bas += "  _(duraklatıldı: %s)_" % _kac(neden_metni(neden))
    ayr = ["📷 %s" % _kac(KAMERA_ADI), "🎚️ duyarlılık %s" % {"dusuk": "düşük", "orta": "orta", "yuksek": "yüksek"}.get(duyarlilik, duyarlilik)]
    if baslangic:
        ayr.append("🕐 nöbet %s" % beri(baslangic))
    if olay_sayisi:
        ayr.append("📊 %d olay" % olay_sayisi)
    bolum = {"type": "section", "text": {"type": "mrkdwn", "text": "%s %s" % (emoji, bas), "verbatim": True}}
    if durum != "kapali" and KONSOL:
        bolum["accessory"] = {"type": "button", "text": {"type": "plain_text", "text": "Kayıtlar", "emoji": True},
                              "url": KONSOL + "?nobet=1", "action_id": "nobet_kayitlar"}
    metin = "%s %s" % (emoji, re.sub(r"[*_~]", "", bas))
    return {"text": metin,
            "blocks": [{"type": "context", "elements": ([{"type": "image", "image_url": SIMGE, "alt_text": ETIKET}] if SIMGE else [])
                        + [{"type": "mrkdwn", "text": "*%s* · %s" % (_kac(ETIKET), ISLEV)}]}],
            "attachments": [{"color": renk, "fallback": metin, "blocks": [
                bolum, {"type": "context", "elements": [{"type": "mrkdwn", "text": " · ".join(ayr)}]}]}],
            "unfurl_links": False, "unfurl_media": False}


def sayfa_olayi(durum, olay_sayisi, son_an=None, baslangic=None, neden="", hareket=False):
    """TV sayfasına (Nöbetçi görünümü): {"t": "tv_nobet", ...}."""
    return {"t": "tv_nobet", "durum": durum, "olay": int(olay_sayisi), "son_olay": son_an, "baslangic": baslangic,
            "neden": neden_metni(neden) if neden else "", "hareket": bool(hareket)}


def konsol_olayi(durum, olay_sayisi, son_an=None, baslangic=None, neden=""):
    """Konsollara (rozet): {"t": "tv_nobet_durum", ...}."""
    return {"t": "tv_nobet_durum", "durum": durum, "olay": int(olay_sayisi), "son_olay": son_an, "baslangic": baslangic,
            "neden": neden_metni(neden) if neden else ""}
