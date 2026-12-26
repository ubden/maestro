# -*- coding: utf-8 -*-
"""Televizyonun kamerası (TV ikinci aşama, 2026-12-02): anlık görüntü, canlı görüntü ve nöbet kipinin panel tarafı (saf
kurallar; ağ ve dosya tv_asama2'de).

Sahibinin isteği: "Kamerayı kullanıp anlık görüntü almak istersek? Ya da canlı yayın açmak istersek açabiliriz. Bir nevi
güvenlik kamerası." Kararlar (sahibine bildirildi, itiraz yok): kamera açıkken televizyon ekranında HER ZAMAN belirgin
gösterge; canlı görüntüyü yalnız sahibi kendi konsolundan izler; sürekli kayıt YOK; anlık görüntü, canlı görüntü ve nöbet
kipini açmak kartsız (gündelik); kumandadan onay yok.

Akış: panel uygulamanın yerli kamera bağlantısına (/ws?tv=1&kamera=1; uygulama yalnız merkezde `el` izni açıkken kurar)
`tv_kamera` isteği yollar; isteğin rastgele belirteci (144 bit) yalnız o işin karelerini kabul eder: televizyon kareyi
POST /masa/tv/kamera/<belirteç> ile yükler (masa bileti + tünel; panel yalnız istenmiş, süresi dolmamış belirteci, yalnız
televizyon ajanından, yalnız JPEG ve boyut sınırında kabul eder). Kareler üçüncü tarafa gitmez (nöbet uyarısının Slack DM'i
sahibin kendi DM'idir; MAESTRO_NOBET_SLACK_GORUNTU=0 kapatır).
"""
import os
import re
import secrets
import time

import sese_hazirla

BELIRTEC_RE = re.compile(r"[A-Za-z0-9_-]{16,64}")
OLAY_RE = re.compile(r"[a-z0-9]{2,24}")
KARE_EN_COK = 900 * 1024                       # merkezin gövde sınırı 1 MiB; 1280x720 JPEG ~100-250 KB
KIPLER = ("goruntu", "canli", "nobet")
GORUNTU_SURE_SN = 20                           # anlık görüntünün belirteci
CANLI_DK_VARSAYILAN = 10
IZLEYICI_SN_VARSAYILAN = 20                    # canlı görüntüyü bu kadar kimse çekmezse kapanır ("izleyen yok")
NOBET_OLAY_KARE = 3


def _al(o, k, v=""):
    return str((o or {}).get(k, v) or "")          # o: panel.ops_env() (ayar.harita: konsol, ops.env ve ortam birleşik)


def _sayi(s, v, alt, ust, tur=int):
    try:
        return max(alt, min(ust, tur(str(s).strip().replace(",", "."))))
    except (TypeError, ValueError):
        return v


def acik_mi(s, varsayilan=True):
    s = str(s or "").strip().lower()
    if not s:
        return varsayilan
    return s not in ("0", "hayir", "hayır", "kapali", "kapalı", "false", "no", "off")


def ayar(o=None):
    """ops.env (yoksa ortam): MAESTRO_TV_KAMERA (0: kamera hiç açılmaz; varsayılan açık; merkezdeki el izni ayrıca üst
    sınırdır), MAESTRO_TV_KAMERA_KALITE (JPEG 30-95, 80), MAESTRO_TV_CANLI_FPS (1-5, 3), MAESTRO_TV_CANLI_KALITE (70),
    MAESTRO_TV_CANLI_DK (en çok süre, 10), MAESTRO_TV_CANLI_IZLEYICI_SN (izleyen yokken kapanma, 20)."""
    return {"acik": acik_mi(_al(o, "MAESTRO_TV_KAMERA")),
            "kalite": _sayi(_al(o, "MAESTRO_TV_KAMERA_KALITE"), 80, 30, 95),
            "canli_fps": _sayi(_al(o, "MAESTRO_TV_CANLI_FPS"), 3.0, 1.0, 5.0, float),
            "canli_kalite": _sayi(_al(o, "MAESTRO_TV_CANLI_KALITE"), 70, 30, 95),
            "canli_dk": _sayi(_al(o, "MAESTRO_TV_CANLI_DK"), CANLI_DK_VARSAYILAN, 1, 60, float),
            "izleyici_sn": _sayi(_al(o, "MAESTRO_TV_CANLI_IZLEYICI_SN"), IZLEYICI_SN_VARSAYILAN, 5, 300),
            "genislik": 1280, "yukseklik": 720}


SOI = bytes([0xFF, 0xD8, 0xFF])                      # JPEG başı (SOI + ilk işaretçinin FF'si)
EOI = bytes([0xFF, 0xD9])                            # JPEG sonu


def jpeg_mi(b):
    """Tam bir JPEG mi: başı SOI (FFD8FF) ve sonu EOI (FFD9). 2026-12-03 gerçek cihaz: kare 64 KiB'ta kesilip "tamam" diye
    kaydedilmişti (sağ alt köşe gri); sonu eksik kare artık kabul edilmez."""
    return (isinstance(b, (bytes, bytearray)) and 64 <= len(b) <= KARE_EN_COK and bytes(b[:3]) == b"\xff\xd8\xff"
            and bytes(b[-2:]) == b"\xff\xd9")


class Oturum:
    """Bir kamera işi: kip, belirteç, ajan, bitiş; anlık görüntüde bekleyen gelecek, canlıda son kare, nöbette olaylar."""

    def __init__(self, kip, ajan, sure_sn, simdi):
        self.kip, self.ajan = kip, ajan
        self.belirtec = secrets.token_urlsafe(18)
        self.basla = simdi
        self.bitis = simdi + sure_sn
        self.gelecek = None                    # anlık görüntü (asyncio.Future; tv_asama2 kurar)
        self.son_kare, self.kare_no, self.son_kare_an = b"", 0, 0.0
        self.son_sira = 0                      # canlı: uygulamanın kare sırası (0.3.2; yoksa her kare kabul)
        self.son_izleme = simdi
        self.olaylar = {}                      # nöbet: olay kimliği → {"an", "kareler": [ad], "skor"}
        self.kapandi = False


class Kayit:
    """Açık kamera işleri (kip başına en çok bir). `simdi`: tekdüze saat (sınamada değiştirilir)."""

    def __init__(self, simdi=time.monotonic):
        self._simdi = simdi
        self.k = {}

    def yeni(self, kip, ajan, sure_sn):
        assert kip in KIPLER
        eski = self.k.get(kip)
        if eski is not None:
            eski.kapandi = True
        o = Oturum(kip, ajan, sure_sn, self._simdi())
        self.k[kip] = o
        return o

    def kip(self, kip):
        o = self.k.get(kip)
        if o is None or o.kapandi or o.bitis < self._simdi():
            return None
        return o

    def bul(self, belirtec):
        b = str(belirtec or "")
        if not BELIRTEC_RE.fullmatch(b):
            return None
        for o in self.k.values():
            if not o.kapandi and o.bitis >= self._simdi() and secrets.compare_digest(o.belirtec, b):
                return o
        return None

    def kapat(self, kip):
        o = self.k.pop(kip, None)
        if o is not None:
            o.kapandi = True
        return o

    def suresi_dolanlar(self):
        an = self._simdi()
        return [o for o in self.k.values() if not o.kapandi and o.bitis < an]


def kare_karari(o, ajan, sorgu, govde):
    """Yüklenen kare kabul edilir mi: ("goruntu"|"canli"|"nobet", ek) ya da ("red", neden). `o`: belirtecin oturumu."""
    if o is None:
        return "red", "belirtec"
    if o.ajan and ajan != o.ajan:
        return "red", "ajan"
    if not jpeg_mi(govde):
        return "red", "jpeg"
    if o.kip == "nobet":
        olay, sira = str(sorgu.get("olay") or ""), str(sorgu.get("sira") or "")
        if not OLAY_RE.fullmatch(olay) or olay not in o.olaylar or not sira.isdigit() or not 1 <= int(sira) <= NOBET_OLAY_KARE:
            return "red", "olay"
        if len(o.olaylar[olay]["kareler"]) >= NOBET_OLAY_KARE:
            return "red", "olay_dolu"
        return "nobet", (olay, int(sira))
    return o.kip, None


def dosya_adi(an, onek="kamera"):
    """Anlık görüntünün ~/maestro/gelen/ adı: kamera-20261202-210412.jpg (gelen/ düzeni)."""
    return "%s-%s.jpg" % (onek, time.strftime("%Y%m%d-%H%M%S", time.localtime(an)))


def istek_olayi(kip, belirtec, a, **ek):
    """Uygulamaya giden istek (yerli kamera bağlantısı)."""
    o = {"t": "tv_kamera", "kip": kip, "belirtec": belirtec, "genislik": a["genislik"], "yukseklik": a["yukseklik"]}
    if kip == "goruntu":
        o.update(kalite=a["kalite"])
    elif kip == "canli":
        o.update(kalite=a["canli_kalite"], fps=a["canli_fps"], sure_sn=int(a["canli_dk"] * 60))
    o.update(ek)
    return o


def kapat_olayi(kip=None):
    o = {"t": "tv_kamera", "kip": "kapat"}
    if kip:
        o["hangi"] = kip
    return o


# Uygulamanın bildirdiği nedenler → sahibine söylenecek kısa açıklama
NEDEN = {
    "el_izni_kapali": "televizyonun kamera izni merkezde kapalı",
    "kamera_izni_yok": "televizyonda uygulamanın kamera izni yok",
    "kamera_yok": "televizyon kamerayı göremiyor",
    "kamera_koptu": "kamera bağlantısı koptu",
    "kamera_acilamadi": "kamera açılamadı",
    "arka_planda": "Maestro TV ekranda değil",
    "ekran_kapali": "televizyonun ekranı kapalı",
    "zaman_asimi": "televizyon zamanında kare göndermedi",
    "baglanti_yok": "televizyonun kamera bağlantısı yok (uygulama 0.3.0 ve el izni gerekir)",
    "kapali_ayar": "kamera ayarda kapalı (MAESTRO_TV_KAMERA)",
    "panel_kapatti": "canlı görüntü kapandı",
    "kare_eksik": "kare panele eksik ulaştı (bağlantı yarıda kesildi)",
    "kare_bozuk": "kare bozuk geldi (tam bir JPEG değil)",
    "kare_buyuk": "kare çok büyük",
    "sure_doldu": "canlı görüntünün süresi doldu",
    "pi_kare_yok": "Maestro'ya takılı kamera zamanında kare vermedi",
}


def neden_metni(neden):
    n = str(neden or "")
    if n.startswith("kamera_hatasi_"):
        return "kamera hata verdi (%s)" % n[len("kamera_hatasi_"):]
    if n.startswith("yukleme_"):
        return "kare panele yüklenemedi (%s)" % n[len("yukleme_"):]
    return NEDEN.get(n, n or "bilinmeyen neden")


CANLI_KAPAT_CUMLE = "Canlı görüntüyü kapattım."
CANLI_YOK_CUMLE = "Açık bir canlı görüntü yok."
ACAMADIM = "Canlı görüntüyü açamadım; %s."


def yer_ayarla(yer="Salon"):
    """Kameranın yeri geçen cümleler (MAESTRO_TV_KAMERA_YER). Panel açılışta ve ayar değişince çağırır."""
    global YER, KAMERA_ADI, GORUNTU_CUMLE, GORUNTU_KAYDETTIM, CANLI_CUMLE, GORUNTU_ALAMADIM, ALAMADIM
    YER = yer = str(yer or "Salon").replace("%", "")
    KAMERA_ADI, yerin = yer + " kamerası", sese_hazirla.yer_ekli(yer, "in")
    GORUNTU_CUMLE = (yerin + " görüntüsünü aldım; konsolda açtım.", yer + " kamerasından bir kare aldım; konsolda.")
    GORUNTU_KAYDETTIM = yerin + " görüntüsünü aldım ve kaydettim."
    CANLI_CUMLE = yer + " kamerasını konsolda canlı açtım; izleyen olmazsa %d saniyede, en geç %d dakikada kapanır."
    GORUNTU_ALAMADIM = yerin + " görüntüsünü alamadım"
    ALAMADIM = GORUNTU_ALAMADIM + "; %s."


yer_ayarla()
