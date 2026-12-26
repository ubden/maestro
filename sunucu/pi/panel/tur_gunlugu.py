# -*- coding: utf-8 -*-
"""Tur günlüğü ve gecikme bütçesi (2026-12-01).

Panel her tur için TEK SATIR JSON yazar: ~/.local/state/maestro/turlar.jsonl (ayar MAESTRO_TUR_GUNLUGU: dosya yolu ya da
"0" kapalı). Dosya EN_BUYUK'u (~10 MB) geçince turlar.jsonl.1'e döner (tek eski dosya tutulur, eskisi silinir).

KURAL: söz metni, yanıt metni, komut, araç girdisi YAZILMAZ. Yalnız uzunluk, sayı, süre, kod ve kaynak türü yazılır; cihaz
adı (SENSEI, Ana PC) ve ajan kimliği gizli değildir.

Satır (v=1):
  ts, an            sözün alındığı an (epoch, yerel ISO)
  kaynak            konsol | masa | slack | rutin | beceri (Ortak 0.5.14 otomatik revize) | kapanis | kendiliginden | ic (bağlantısız)
  ajan, cihaz       masa turunda ajan kimliği ve adı
  karakter          maestro | sensei
  niyet_yolu        yerel (hızlı yol, Claude'suz) | llm
  niyet, devret     hızlı yol niyeti; eşleşip Claude'a devredildiyse nedeni
  sesli, model, soz_uzunluk
  kuyruk_sn         söz alındı → işlenmeye başladı (önündeki turlar)
  ilk_metin_sn      söz alındı → ilk yanıt metni (ana ajan)
  ilk_ses_sn        söz alındı → ilk ses parçası bir bağlantıya ulaştı (sesli turda)
  toplam_sn         söz alındı → tur bitti
  arac, alt_ajan    araç çağrısı sayısı (alt ajanlarınki dahil), alt ajan sayısı
  araclar           (2026-12-02 denetimi: 12-01 11:59-12:00'de üç tur 39,5 sn sürdü, hangi aracın beklettiği görülemedi) en
                    çok ARAC_EN_COK araç: [{"ad", "sn", "hata"?, "ust"?}]. ad: araç adı; Bash'te yalnız PROGRAM adı (ilk sözcük;
                    maestro-* araçlarında alt komutla: "Bash:maestro-ajan tv"); komutun geri kalanı ve girdi yazılmaz.
                    sn: tool_use → tool_result (yanıt gelmediyse alan yok); ust: alt ajanın aracı.
  kart              {istek, izin, oto, ret, sure, kapandi}: onay kartları ve sonuçları
  kartsiz           kart istemeden çalışan araç çağrısı (arac - kart.istek, alt sınır 0)
  tts_karakter, hata, kod, iptal, sonuc
  (2026-12-01, doğal konuşma ölçümü; belgeler/arastirma/dogal-konusma.md (D))
  norm_isabet       sese hazırlama süzgecinin tür başına isabeti ({url: 1, sayi: 3, ...}; metin yok)
  ara_soz, ara_kategori   söylenen ara söz sayısı ve kategorileri
  uslup             (2026-12-02) yanıttaki üslup ihlali sayısı ("… yeter", "söyleyin", "sen" hitabı; sese_hazirla.uslup_ihlalleri)
  ekran, ekran_kanal      [[EKRAN]] bloğu sayısı; SENSEI turunda ayrıntının gittiği kanal (slack | bildirim)
  konusma_sn        bağlantıya ulaşan sesin süresi (yanıtın konuşulan süresi)
  kisma, geri_acma, kesinti   araya girme: şüpheyle kısma, yanlış alarmda geri açma, doğrulanmış kesinti sayıları
  tepki_ms, erken_kesme, duyulan_sn   kesintiye tepki (istemci bildirir), asistan başladıktan sonra 1,5 sn içinde kesinti,
                    kesintiye kadar duyulan süre
  (2026-12-02 gece, etkin uç)
  etkin_uc, soz_uc, soz_uc_tur, soz_yolu   turun başındaki dinleme yeri, sözün geldiği uç (adı; türü konsol | televizyon |
                    sensei | masa) ve yolu (mik | yazi | slack | ic)
  ses_yeri          sesli turda sesin gittiği yer: yok | konsol | televizyon | sensei | masa ("+" ile birden çok; SENSEI
                    hoparlörsüzken onun turunda çoğu zaman "yok" ya da devrin geldiği uç)
  ses_karakter      (2026-12-03) sesli turda yanıtın kimin sesiyle sentezlendiği: maestro | sensei (SENSEI karakterinin kendi
                    sesi MAESTRO_KARAKTER_SESLERI'nde tanımlıysa "sensei"; değilse Maestro'nun sesi)
Ses çoğu zaman tur bittikten (satır yazıldıktan) SONRA çalar: o sırada gelen kısma/kesinti bildirimleri "ek" satırıdır
({"v":1, "ek": true, "ts": <turun ts'i>, ...alanlar}); maestro-tur-ozet ek satırı turuna ekler.
"""
import json
import os
import re
import time

SURUM = 1
AYAR = "MAESTRO_TUR_GUNLUGU"
VARSAYILAN_YOL = os.path.join(os.path.expanduser("~"), ".local", "state", "maestro", "turlar.jsonl")
EN_BUYUK = 10 * 1024 * 1024
KAPALI = ("0", "hayir", "hayır", "false", "kapali", "kapalı")
KART_ALANLARI = ("istek", "izin", "oto", "ret", "sure", "kapandi")
ARAC_EN_COK = 24
_PROGRAM_RE = re.compile(r"[A-Za-z0-9_.+-]{1,40}")
_ALT_KOMUT_RE = re.compile(r"[a-z][a-z0-9_-]{0,19}")


def arac_adi(ad, girdi=None):
    """Günlüğe yazılacak araç adı: araç adı; Bash'te yalnız program adı (yol atılır; maestro-* için alt komut da).
    Komutun geri kalanı, dosya yolu ve girdi YAZILMAZ."""
    a = str(ad or "?")[:60]
    if a != "Bash" or not isinstance(girdi, dict):
        return a
    sozcukler = str(girdi.get("command") or "").split()
    while sozcukler and ("=" in sozcukler[0] or sozcukler[0] in ("sudo", "timeout", "nice", "env", "time")):
        sozcukler = sozcukler[1:]                          # ortam öneki ve sarmalayıcı atılır
        if sozcukler and sozcukler[0][:1].isdigit():       # timeout 30 komut
            sozcukler = sozcukler[1:]
    if not sozcukler:
        return "Bash"
    p = sozcukler[0].rsplit("/", 1)[-1]
    if not _PROGRAM_RE.fullmatch(p):
        return "Bash"
    if p == "maestro-api" and len(sozcukler) > 2 and sozcukler[1] in ("GET", "POST", "PUT", "PATCH", "DELETE")             and _ALT_KOMUT_RE.fullmatch(sozcukler[2]):
        p += " %s %s" % (sozcukler[1], sozcukler[2])        # yöntem ve servis adı (yol ve gövde yazılmaz)
    elif p.startswith("maestro-") and len(sozcukler) > 1 and _ALT_KOMUT_RE.fullmatch(sozcukler[1]):
        p += " " + sozcukler[1]
    return "Bash:" + p


def arac_basla(o, kimlik, ad, girdi=None, ust=None, an=None):
    """Turun ölçümüne araç başlangıcı (tool_use). Döner: kayıt ya da None (sınır doldu)."""
    if o is None:
        return None
    l = o.setdefault("araclar", [])
    if len(l) >= ARAC_EN_COK:
        return None
    k = {"id": str(kimlik or ""), "ad": arac_adi(ad, girdi), "bas": an if an is not None else time.time()}
    if ust:
        k["ust"] = True
    l.append(k)
    return k


def arac_bitti(o, kimlik, hata=False, an=None):
    """tool_result: süre yazılır."""
    for k in (o or {}).get("araclar") or ():
        if k.get("id") == str(kimlik or "") and "sn" not in k:
            k["sn"] = round(max(0.0, (an if an is not None else time.time()) - k["bas"]), 2)
            if hata:
                k["hata"] = True
            return k
    return None


def yol_coz(ayar):
    """Ayar değeri → dosya yolu ya da None (kapalı). Boş: varsayılan yol."""
    a = str(ayar or "").strip()
    if a.lower() in KAPALI:
        return None
    if not a:
        return VARSAYILAN_YOL
    return os.path.expanduser(a)


def olcum(alindi=None, basladi=None, kaynak="ic", ajan=None, cihaz=None, karakter="maestro", niyet_yolu="llm", niyet=None,
          devret=None, sesli=False, model=None, soz_uzunluk=0):
    """Bir turun ölçüm sözlüğü (bellekte; tur sürerken doldurulur, bitince satira() ile satıra çevrilir)."""
    an = time.time()
    return {"alindi": alindi or an, "basladi": basladi or alindi or an, "kaynak": kaynak, "ajan": ajan, "cihaz": cihaz,
            "karakter": karakter, "niyet_yolu": niyet_yolu, "niyet": niyet, "devret": devret, "sesli": bool(sesli),
            "model": model, "soz_uzunluk": int(soz_uzunluk or 0), "ilk_metin": None, "ilk_ses": None, "bitti": None,
            "arac": 0, "alt_ajan": 0, "kart": {k: 0 for k in KART_ALANLARI}, "tts_karakter": 0, "hata": False, "kod": None,
            "iptal": None, "sonuc": None, "yazildi": False}


def _fark(a, b):
    if a is None or b is None:
        return None
    return round(max(0.0, b - a), 3)


def satira(o):
    """Ölçüm → günlük satırı (sözlük). Metin alanı yoktur."""
    al = o.get("alindi") or time.time()
    kart = {k: int((o.get("kart") or {}).get(k, 0)) for k in KART_ALANLARI}
    return {
        "v": SURUM, "ts": round(al, 3), "an": time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime(al)),
        "kaynak": o.get("kaynak") or "ic", "ajan": o.get("ajan"), "cihaz": o.get("cihaz"), "karakter": o.get("karakter"),
        "niyet_yolu": o.get("niyet_yolu"), "niyet": o.get("niyet"), "devret": o.get("devret"), "sesli": bool(o.get("sesli")),
        "model": o.get("model"), "soz_uzunluk": int(o.get("soz_uzunluk") or 0),
        "kuyruk_sn": _fark(al, o.get("basladi")), "ilk_metin_sn": _fark(al, o.get("ilk_metin")),
        "ilk_ses_sn": _fark(al, o.get("ilk_ses")), "toplam_sn": _fark(al, o.get("bitti")),
        "arac": int(o.get("arac") or 0), "alt_ajan": int(o.get("alt_ajan") or 0), "kart": kart,
        "kartsiz": max(0, int(o.get("arac") or 0) - kart["istek"]), "tts_karakter": int(o.get("tts_karakter") or 0),
        **({"araclar": [{x: k[x] for x in ("ad", "sn", "hata", "ust") if x in k} for k in o["araclar"]]} if o.get("araclar") else {}),
        "hata": bool(o.get("hata")), "kod": o.get("kod"), "iptal": o.get("iptal"), "sonuc": o.get("sonuc"),
        **_konusma_alanlari(o),
        # etkin uç (2026-12-02 gece): turun başındaki dinleme yeri, sözün geldiği uç (adı ve türü) ve yolu (mik | yazi | slack | ic),
        # sesli turda sesin gittiği yer (yok | konsol | televizyon | sensei | masa; "+" ile birden çok); yoksa yazılmaz
        **{a: str(o[a])[:60] for a in ("etkin_uc", "soz_uc", "soz_uc_tur", "soz_yolu", "ses_yeri", "ses_karakter")
           if o.get(a)},
    }


KONUSMA_SAYI = ("ara_soz", "ekran", "kisma", "geri_acma", "kesinti", "uslup")


def _konusma_alanlari(o):
    """Doğal konuşma ölçümü (2026-12-01): yalnız sayı, süre ve tür adı (metin yok). Yoksa alan yazılmaz (eski satırlar gibi)."""
    s = {}
    for k in KONUSMA_SAYI:
        if o.get(k):
            s[k] = int(o[k])
    for k in ("norm_isabet", "ara_kategori"):
        if isinstance(o.get(k), dict) and o[k]:
            s[k] = {str(a): int(b) for a, b in o[k].items() if isinstance(b, int)}
    for k in ("konusma_sn", "duyulan_sn"):
        if isinstance(o.get(k), (int, float)):
            s[k] = round(float(o[k]), 2)
    if isinstance(o.get("tepki_ms"), (int, float)):
        s["tepki_ms"] = int(o["tepki_ms"])
    if o.get("erken_kesme"):
        s["erken_kesme"] = True
    if o.get("ekran_kanal"):
        s["ekran_kanal"] = str(o["ekran_kanal"])
    return s


def ek_satiri(o, ek):
    """Tur yazıldıktan sonra gelen ölçüm (ses tur bitince de çalar): turun ts'iyle bağlanan ek satır."""
    al = o.get("alindi") or time.time()
    return {"v": SURUM, "ek": True, "ts": round(al, 3), **_konusma_alanlari(ek)}


def ek_yaz(o, ek, yol, en_buyuk=EN_BUYUK):
    """Ek satırı ekler (yol yoksa ya da ek boşsa yazılmaz). Hiçbir zaman istisna atmaz. Yazılan satırı ya da None döner."""
    if o is None or not yol:
        return None
    s = ek_satiri(o, ek or {})
    if len(s) <= 3:
        return None
    try:
        os.makedirs(os.path.dirname(yol), exist_ok=True)
        don(yol, en_buyuk)
        fd = os.open(yol, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        try:
            os.write(fd, (json.dumps(s, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8"))
        finally:
            os.close(fd)
    except (OSError, ValueError):
        return None
    return s


def don(yol, en_buyuk=EN_BUYUK):
    """Dosya sınırı geçtiyse turlar.jsonl → turlar.jsonl.1 (eski .1 silinir)."""
    try:
        if os.path.getsize(yol) >= en_buyuk:
            os.replace(yol, yol + ".1")
    except (OSError, ValueError):
        pass


def yaz(o, yol, en_buyuk=EN_BUYUK):
    """Ölçümü bir kez satır olarak ekler. Hiçbir zaman istisna atmaz (günlük turu bozmamalı). Yazılan satırı ya da None döner."""
    if o is None or o.get("yazildi") or not yol:
        return None
    o["yazildi"] = True
    if o.get("bitti") is None:
        o["bitti"] = time.time()
    s = satira(o)
    try:
        os.makedirs(os.path.dirname(yol), exist_ok=True)
        don(yol, en_buyuk)
        fd = os.open(yol, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        try:
            os.write(fd, (json.dumps(s, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8"))
        finally:
            os.close(fd)
    except (OSError, ValueError):
        return None
    return s
