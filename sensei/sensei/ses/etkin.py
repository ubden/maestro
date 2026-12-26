"""Etkin uç istemcisi (ses istemcisi 0.3.0, SENSEI 0.6.0): SENSEI, Maestro'nun "aynı anda yalnız bir cihaz dinler"
düzeninde kendi mikrofonuyla dinleyen bir uçtur. 0.7.0 (ses istemcisi 0.4.0): SENSEI TAM uçtur, sesi de verir
(ses_verebilir her zaman true, hoparlör takılı olmasa da): panel yanıt sesini (SENSEI'nin
kendi ElevenLabs sesi; {"t":"ses","sira","boyut","soz","karakter"} + ikili mp3) bu bağlantıya yollar; mpg123 çözer,
aplay çalar. Çıkış aygıtı her çalmada (5 sn önbellek) kendiliğinden seçilir: HDMI dışı çalma aygıtı olan kart (USB
önce); yoksa ses sessizce atlanır, yüzün dalgası ve altyazı yine sesin süresine göre akar (günlükte bir kez bilgi).
Altyazı parçanın "soz" metnidir; sayfa en az okuma süresi kadar, ses daha uzunsa sesin sonuna dek kalır.

Sözleşme (Maestro deposu sunucu/pi/panel/panel.py "etkin uç", ses_ucu.py, ajan/MASA-TASARIM.md "Etkin uç"):
  - KALICI dinleme bağlantısı: masa bileti (ajanın yerel soketi, açık tutulur ve dakikada bir yenilenir) ile
    wss://<tünel>/ws?dinleme=1. Bağlanınca {"t":"gorunur","v":false} (telefon bildirimleri bastırılmasın) ve
    {"t":"uc","islem":"merhaba","surum":1,"tur":"sensei","dinleyebilir","ses_verebilir","neden","etkin_idi","aec":false}.
    Dinleyebilirlik ya da ses verebilirlik değişince {"islem":"durum"}. Kopunca artan beklemeyle yeniden bağlanılır.
  - Panel → masa_etkin_uc {acik, ben, uc, ad, tur, neden, ses}: "ben" ise SENSEI etkin uçtur (mikrofon tanımaya açık).
    masa_etkin_uc_red, masa_ses_ucu, masa_durum (araya.dur_hitap/hitap listeleri), masa_kapi (başka uçta Maestro
    konuşuyor: yerel kapı), masa_kapi_red (söz atıldı), tur olayları (kullanici yankısı, dusunuyor, delta, bitti, kartlar).
  - Yerel uyandırma (etkin değilken): ekrana dokunma (yüzdeki mikrofon düğmesi ya da 1-2,5 sn basılı tutma; ekran
    sensei/ses/komut.py soketine yazar) ve çift alkış → {"islem":"al","guclu":true}. Etkinken dokunma → {"islem":"birak"}.
    "Sensei, …" hitabı başka uçta söylenince devri panel yapar.
  - 0.7.0 (ses istemcisi 0.4.0) yerel uyandırma SÖZCÜĞÜ (ayar yerel_sozcuk, varsayılan açık; sensei/ses/sozcuk.py):
    etkin değilken ya da etkin ama takip penceresi dışındayken ses BULUTA GİTMEZ. Silero VAD → konuşma parçası → kalıcı
    whisper tiny işçisi (ilk ~1,6 sn) → "Sensei, …" / "Maestro, …" ise: etkin değilse {"islem":"al","neden":"sozcuk",
    "guclu":true}, takip penceresi açılır ve AYNI parça (ön tampon dahil) buluta aktarılır; ilk söz kaybolmaz, hitap
    metinde kalır (karakteri panel seçer). Uyanıştan sonraki ilk bulut dökümü de hitapla başlamalıdır (yerel_sozcuk_teyit).
    Pencere kapanınca tanıma bağlantısı kapanır, yerel dinlemeye dönülür. Maestro başka uçta konuşurken (masa_kapi)
    pencere dışında durdurma/hitap sözü de yerel dökümle aranır ({"t":"kes"}; bulut açılmadan).
  - Etkinken (takip penceresinde) zincir: arecord (16 kHz mono PCM16, 32 ms kare) → YerelVad (enerji) → konuşma başlayınca
    panelden tek kullanımlık belirteç (yalnız etkin uçken verilir) → ElevenLabs gerçek zamanlı tanıma (konsolla aynı
    parametreler) → kesin söz biriktirilir (tamam cümle 1,1 sn, yarım 2,8 sn) → {"t":"kullanici","mik":true,…}.
    Sessizlikte (stt_bosta_sn, 10) tanıma bağlantısı kapanır. Etkin değilken tanıma hiç açılmaz; mikrofon yerel
    uyandırma (sözcük, alkış) için açıktır; ikisi de kapalıysa (ayar, sessiz kip, gece) mikrofon tamamen kapanır.
  - Maestro başka uçta konuşurken (masa_kapi kapalı) yerel kapı: söz yalnız durdurma/hitap sözü için aranır; bulunursa
    {"t":"kes"} gider, hitaptan sonrası söz olur ({"kapi":"kes"}). Çift alkış da keser. SENSEI onay VERMEZ: onay_yanit
    hiç gönderilmez (bağlantı modülü engeller), kart "konsoldan ya da Slack'ten onaylayın" diye görünür.
  - Ekran: denetim soketine yuz (durum, altyazı, mikrofon düzeyi zarfı) ve dinleme (mikrofon göstergesi, pasif satır).
"""

import asyncio
import json
import math
import re
import os
import textwrap
import time
import traceback
from collections import deque

from . import ayar as ses_ayar
from .baglanti import BaglantiHatasi, MasaBaglantisi, stt_jetonu
from .bilet import BiletHatasi, YerelMasa
from .durum import DurumMakinesi, GecersizGecis
from .kapi import YerelKapi, bekleme_sn
from .durum import ZARF_PARCA
from ..ses_etiketi import etiketsiz
from .sozcuk import SozcukDinleyici, WhisperIsci, hitap_bul, kapi_kur, yuzdelik
from .stt import Belirtec, SttIstemcisi, YerelVad, duzey_zarf, kare_dbfs
from .tur import TurIzleyici
from .uc import ZARF_ADIM, AlsaCalici, AlsaYakalayici, SesUcuHatasi, hoparlor_bul, mikrofon_bul, mp3_coz

KESINLE_SN = 0.45            # söz bitip bu kadar sürede kesinleşmezse kesinleşme istenir (televizyon/konsol: 450 ms)
KESIN_BEKLE_SN = 2.6
AKIS_KUYRUK_SN = 1.3         # söz bittikten sonra da bu kadar ses tanımaya gider (konsol AKIS_KUYRUK_MS)
KAPI_BELIRSIZ_SN = 20.0      # masa_kapi kalan süre vermezse en çok bu kadar kapalı sayılır (panel 10 sn'de bir yineler)
VERI_YOK_SN = 3.0            # mikrofondan bu kadar veri gelmezse kopmuş sayılır (USB, düşük voltaj)
MIK_YOKLA_SN = 5.0           # açık mikrofondan daha uygunu (sonradan takılan USB mikrofon) bu sıklıkla aranır
TAM_SESSIZ_SN = 30.0         # bu kadar tam dijital sessizlik (-100 dBFS) gelirse aygıt yeniden açılır
YANKI_BEKLE_SN = 45.0        # gönderilen söz bu sürede panelde görünmezse tur bırakılır
TUR_SESSIZLIK_SN = 240.0     # tur sürerken bu kadar olay gelmezse (kart yokken) tur bırakılır
SAYFA_SUTUN, SAYFA_SATIR = 44, 2
SAYFA_EN_COK = 14
OKUMA_HIZI = 10.0            # yanıt sayfası: saniyede bu kadar harf (0.7.0: en az 5, en çok 12 sn; daha
                             # hızlısında tek sayfalık yanıt okunmadan geçiyordu). Son sayfa SON_SAYFA_EK_SN daha kalır.
SAYFA_EN_AZ_SN, SAYFA_EN_COK_SN, SON_SAYFA_EK_SN = 5.0, 12.0, 3.0
DINLEME_BOS_SN = 4.0         # "Siz: …" (dinliyor) ekranı bu kadar sn hiçbir şey olmazsa (VAD susmuş, kesinleşme beklenmiyor,
                             # birikim yok) temizlenir: bayat altyazı kalmaz (geç kısmi döküm yüzü takılı bırakabilir)
ZARF_ADIM_KARE = 3           # 3 kare ≈ 96 ms: yüzün zarf adımı (100 ms)
ZARF_GONDER_SN = 0.5
DINLEME_YENILE_SN = 30.0
YUZ_DENETLE_SN = 30.0
GERI_SN = (2, 5, 10, 30, 60)
# 0.7.0: panelin bu bağlantıya yolladığı yanıt sesi çözülüp çalınır (eski istemcinin _calma_dongusu'nun karşılığı).
CALMA_YOLU = True
CIKIS_ONBELLEK_SN = 5.0      # çıkış aygıtı (aplay -l karşılığı /proc/asound) bu sıklıkla yeniden bulunur: adaptör takılınca
# 0.7.1: yankıyı kökten önlemek için kendi sesimiz GERÇEKTEN çalarken (çıkış aygıtı var) mikrofon girişi yok
# sayılır; son parça bitince ayar calma_kuyruk_ms (varsayılan 400) sonra açılır. Tur sürerken parçalar arasında en çok
# ARA_BEKLE_SN sıradaki parça beklenir (mikrofon parça aralarında açılıp kapanmasın). Güvenlik: bir parça başladıktan
# sonra süresi + SUSTUR_AZAMI_EK_SN içinde açılmadıysa zorla açılır.
ARA_BEKLE_SN = 2.5
SUSTUR_AZAMI_EK_SN = 30.0
# Aygıt yokken (ses sessizce atlanır) mikrofon susturulmaz; yanıt altyazıdayken dinleme 0.7.0'daki gibidir: sanal çalma
# ve bitişinin SANAL_KUYRUK_SN içinde bulut dökümü yalnız durdurma/hitapla keser (panel de masa_tts ile aynı kapıyı tutar).
SANAL_KUYRUK_SN = 1.5
# 0.7.1 ("mikrofonu kapat" sözü dinlemeyi de kapatır): panel etkin ucu bu nedenle boşaltınca
# (SENSEI etkin uçken) mikrofon tümüyle kapanır: bulut, takip penceresi, yerel "Sensei" sözcüğü ve alkış. Açmak: dokunma ya da
# başka cihazdan "SENSEI'ye geç". Yeniden başlatmada korunmaz (açılışta yerel sözcük açık).
MIK_KAPAT_NEDEN = "mik_kapat"
# Mikrofon duyarlılığı: USB mikrofonun ALSA "Mic" yakalama kazancı kutudan 0/16 gelebiliyor (söz zor duyulur). Ses istemcisi mikrofonu her açışta (açılış, yeniden takma) kazancı kartın ADIYLA uygular (kart numarası değişebilir).
# Seçim ayar.json "mik_duyarlilik" (ayarlar → SES; uygulamanın kendi yazma yolu), varsayılan orta.
MIK_DUYARLILIK = {"dusuk": 8, "orta": 12, "yuksek": 16}
MIK_KAZANC_KONTROL = "Mic"
MIK_KAPALI_NOT = "mikrofon kapalı"
SES_BEKLE_SN = 1.5           # tur bitince ses parçası bu kadar beklenir; gelmezse yanıt metni sayfa sayfa (ses yok)
SES_KAPSAM_ORAN = 0.5        # seslendirilen metin yanıtın bu oranından azsa ses bitince yanıtın tamamı yazıyla da gösterilir
# Takip penceresini açan etkin uç nedenleri: birinin SENSEI'nin başında olduğunu gösterenler (dokunma, basılı tutma,
# alkış, ekran/komut sınaması), hitap devri ("Sensei, …" başka uçta) ve 0.7.0 yerel sözcük ("Sensei, …" burada).
# Uzaktan istek (maestro-ses-ucu sensei: "istek"), yeniden bağlanma ve başka nedenler pencere açmaz.
PENCERE_ACAN = frozenset({"dokunma", "basili_tutma", "alkis", "denetim", "komut", "hitap_devir", "sozcuk"})
ALKIS_DURUM_SN = 5.0
# 0.7.0 yerel sözcük: etkin değilken uyanınca panelin "etkin uç sensin" yanıtı bu kadar beklenir (ses tamponda tutulur);
# gelmezse ses atılır. Tampon en çok BEKLEYEN_EN_COK_KARE (15 sn; tanıma kuyruğu 700 parça).
DEVIR_BEKLE_SN = 5.0
BEKLEYEN_EN_COK_KARE = 470
SOZCUK_OZET_SN = 300.0       # günlüğe yerel sözcük özeti (denetim sayısı, uyanma, döküm süresi; metin yok) en sık
SOZCUK_GERI_SN = (5, 15, 60, 300)
SOZCUK_YOK_YOKLA_SN = 300.0  # model/sanal ortam yoksa bu aralıkla yeniden bakılır (kurulunca servis yeniden başlamadan)
SON_YANIT_SN = 90.0          # yerel kapının yankı denetimi: biten turun yanıtı bu kadar sn daha "Maestro'nun sözü" sayılır


SAYFA_NO_YERI = " (14/14)"    # çok sayfalı yanıtta her sayfanın sonundaki "(2/5)" için ayrılan yer


def _sigar(metin, sutun, satir):
    return len(textwrap.wrap(metin, width=sutun, break_long_words=True, break_on_hyphens=False)) <= satir


def sayfala(metin, sutun=SAYFA_SUTUN, satir=SAYFA_SATIR, en_cok=SAYFA_EN_COK):
    """Yanıt metni → ekran sayfaları (her biri en çok `satir` satır). Birden çok sayfa varsa her sayfa "(2/5)" ile biter:
    sürenin dolmasını bekleyen ya da dokunuşla ilerleyen bir yanıt olduğu yazıyla belli olur.
    Sığmazsa son sayfa "… (devamı konsolda)". Ses etiketleri ([laughs]) sayfaya girmez."""
    duz = " ".join(etiketsiz(str(metin or "")).split())
    if not duz:
        return []
    if _sigar(duz, sutun, satir):
        return [duz]
    sayfalar, cur = [], ""
    for w in duz.split(" "):
        aday = f"{cur} {w}" if cur else w
        if _sigar(aday + SAYFA_NO_YERI, sutun, satir):
            cur = aday
            continue
        if cur:
            sayfalar.append(cur)
        cur = w
        if not _sigar(cur + SAYFA_NO_YERI, sutun, satir):     # tek sözcük sayfaya sığmıyor (uzun adres vb.): kırp
            cur = cur[: sutun * satir - len(SAYFA_NO_YERI) - 2] + "…"
    if cur:
        sayfalar.append(cur)
    if len(sayfalar) > en_cok:
        sayfalar = sayfalar[:en_cok]
        ek = "… (devamı konsolda)"
        son = sayfalar[-1]
        while " " in son and not _sigar(son + ek + SAYFA_NO_YERI, sutun, satir):
            son = son.rsplit(" ", 1)[0]
        sayfalar[-1] = son + ek
    n = len(sayfalar)
    return [f"{s} ({i}/{n})" for i, s in enumerate(sayfalar, 1)]


def _parcala(metin, sutun=SAYFA_SUTUN, satir=SAYFA_SATIR):
    """Seslendirilen parçanın metni → altyazı sayfaları (numarasız; parça çoğunlukla tek cümledir)."""
    satirlar = textwrap.wrap(" ".join(etiketsiz(str(metin or "")).split()), width=sutun, break_long_words=True,
                             break_on_hyphens=False)
    return [" ".join(satirlar[i:i + satir]) for i in range(0, len(satirlar), satir)] or [str(metin or "")]


def sayfa_suresi(sayfa, son=False):
    return min(SAYFA_EN_COK_SN, max(SAYFA_EN_AZ_SN, len(sayfa) / OKUMA_HIZI)) + (SON_SAYFA_EK_SN if son else 0.0)


class GevsekTur(TurIzleyici):
    """Kalıcı dinleme bağlantısında kendi turumuz. Panel sözü kapıdan geçirirken değiştirebilir (hitaptan sonrası, yankı
    ayıklama): yankı, masa alanı bizim ajan kimliğimiz olan ilk `kullanici` olayıyla tanınır (metin eşleşmesi aranmaz)."""

    def isle(self, o):
        if o.get("t") == "kullanici" and o.get("masa") == self.ajan_id and not self.bizim:
            self.soz = " ".join(str(o.get("metin") or "").split())[:8000]
        return super().isle(o)


def _kip_sessiz(yol="/run/sensei/kip.json", simdi=None):
    """sensei-kip sessiz mi (ekranın yazdığı dosyadan; süresi dolduysa değil)."""
    try:
        with open(yol, encoding="utf-8") as f:
            k = json.load(f)
    except (OSError, ValueError):
        return False
    if not isinstance(k, dict):
        return False
    bitis = k.get("bitis")
    simdi = time.time() if simdi is None else simdi
    return bitis is None or (isinstance(bitis, (int, float)) and bitis > simdi)


def _gece_mi(simdi=None):
    """Gece sessiz saati (ayar.json duyuru_sessiz_saat, varsayılan [23, 8]) içinde mi."""
    from .. import ayar as ana_ayar
    from ..duyuru import sessiz_saat_mi
    try:
        aralik = ana_ayar.yukle().get("duyuru_sessiz_saat", [23, 8])
    except Exception:                               # noqa: BLE001
        aralik = [23, 8]
    return sessiz_saat_mi(time.localtime(simdi).tm_hour, aralik)


def _pencere_oku():
    """ayar.json "dinleme_pencere_sn" (ayarlar → SES; sensei-ayar): 5..300 tam sayı ya da None (ses ayarı geçerli)."""
    from .. import ayar as ana_ayar
    try:
        v = ana_ayar.yukle().get("dinleme_pencere_sn")
    except Exception:                               # noqa: BLE001
        return None
    return v if isinstance(v, int) and not isinstance(v, bool) and 5 <= v <= 300 else None


def _duyarlilik_oku():
    """ayar.json "mik_duyarlilik" (ayarlar → SES); geçersiz ya da okunamazsa "orta"."""
    from .. import ayar as ana_ayar
    try:
        d = ana_ayar.yukle().get("mik_duyarlilik", "orta")
    except Exception:                               # noqa: BLE001
        d = "orta"
    return d if d in MIK_DUYARLILIK else "orta"


async def _kazanc_uygula(aygit, kazanc):
    """amixer -c <KART ADI> sset Mic <kazanç>: (başarılı mı, kısa ileti). Kart adı ALSA aygıt adından (CARD=…)."""
    m = re.search(r"CARD=([^,]+)", str(aygit or "")) or re.search(r"hw:(\d+)", str(aygit or ""))
    if not m:
        return False, "kart adı bulunamadı"
    try:
        p = await asyncio.create_subprocess_exec("amixer", "-c", m.group(1), "sset", MIK_KAZANC_KONTROL, str(int(kazanc)),
                                                 stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
        out, err = await asyncio.wait_for(p.communicate(), 5)
    except (OSError, asyncio.TimeoutError) as e:
        return False, f"amixer çalışmadı: {type(e).__name__}"
    if p.returncode != 0:
        return False, (err or out).decode("utf-8", "replace").strip()[-160:] or f"çıkış {p.returncode}"
    db = re.search(r"\[(-?[\d.]+dB)\]", out.decode("utf-8", "replace"))
    return True, (db.group(1) if db else "uygulandı")


def _tepe_dbfs(pcm):
    """S16_LE baytlarının tepe düzeyi (dBFS)."""
    try:
        import numpy as np
        a = np.frombuffer(bytes(pcm), dtype="<i2")
        t = int(np.abs(a.astype(np.int32)).max()) if a.size else 0
    except Exception:                               # noqa: BLE001
        return -100.0
    return 20 * math.log10(t / 32768.0) if t > 0 else -100.0


class EtkinUcIstemcisi:
    def __init__(self, ayar=None, surucu=None, *, kayit=None, saat=time.monotonic, masa_fabrikasi=YerelMasa,
                 baglanti_fabrikasi=MasaBaglantisi, jeton_al=stt_jetonu, stt_fabrikasi=SttIstemcisi,
                 yakalayici_fabrikasi=AlsaYakalayici, mikrofon_bulucu=None, hoparlor_bulucu=None,
                 sessiz_mi=None, gece_mi=None, gunluk=None, alkis_fabrikasi=None, soket_yolu=None,
                 isci_fabrikasi=None, sozcuk_kapi_fabrikasi=None, cozucu=mp3_coz, calici_fabrikasi=AlsaCalici,
                 duyarlilik_oku=None, kazanc_uygula=None, pencere_oku=None):
        self.ayar = dict(ses_ayar.VARSAYILAN, **(ayar or {}))
        self.surucu = surucu
        self.kayit = kayit or (lambda m: print(m, flush=True))
        self.saat = saat
        self.masa_fabrikasi = masa_fabrikasi
        self.baglanti_fabrikasi = baglanti_fabrikasi
        self.jeton_al = jeton_al
        self.stt_fabrikasi = stt_fabrikasi
        self.yakalayici_fabrikasi = yakalayici_fabrikasi
        self.mikrofon_bulucu = mikrofon_bulucu or (lambda: mikrofon_bul(self.ayar["mikrofon"]))
        self.hoparlor_bulucu = hoparlor_bulucu or (lambda: hoparlor_bul(self.ayar["hoparlor"]))
        self.sessiz_mi = sessiz_mi or _kip_sessiz
        self.gece_mi = gece_mi or _gece_mi
        self.duyarlilik_oku = duyarlilik_oku or _duyarlilik_oku
        self.kazanc_uygula = kazanc_uygula or _kazanc_uygula
        self.mik_duyarlilik = self.duyarlilik_oku()
        p = (pencere_oku or _pencere_oku)()
        if p:
            self.ayar["takip_sn"] = p                # ayarlar → SES / sensei-ayar (ayar.json dinleme_pencere_sn)
        self._pencere_bildirilen = None
        self._kazanc_son = None                     # (aygıt, kazanç): son uygulanan
        self._kazanc_hata = None
        self._duzey_tepe = -100.0                   # "duzey" isteğinden bu yana en yüksek kare (ayarlar → SES çubuğu)
        self._seg_tepe = -100.0                     # süren konuşma parçasının tepesi (söz başına düzey günlüğü)
        self.gunluk = gunluk
        self.soket_yolu = soket_yolu or self.ayar["ses_soketi"]
        self.durum = DurumMakinesi(surucu, saat, izle=lambda d, a: self.kayit(f"yüz → {d}"))
        self.gecersiz_gecis = 0
        self._dur = asyncio.Event()
        # panel
        self.baglanti = None
        self.bilet = None
        self.ajan_id = None
        self.panel_bagli = False
        self.etkin = {"acik": None, "uc": None, "ad": "", "tur": None, "neden": ""}
        self.ben = False
        self.ben_idi = False                # kopmadan önce etkin miydi (yeniden bağlanınca etkin_idi)
        self.ses_hedef = "cihaz"            # masa_ses_ucu
        self.kapi = YerelKapi()
        self.kapi_bitis = -math.inf
        self.son_red = None
        self._uc_bildirilen = None
        # mikrofon
        self.mik = {"durum": "kapali", "aygit": None, "neden": "", "kare": 0, "bas": None, "tepe_db": -100.0,
                    "son_db": -100.0, "acilis": 0, "kopma": 0}
        self._mik_olay = asyncio.Event()
        self.vad = YerelVad(esik_db=self.ayar["dinleme_esik_db"], en_az_dbfs=self.ayar["dinleme_min_dbfs"])
        self.on_tampon = deque(maxlen=YerelVad.ON_TAMPON_KARE)
        h = int(self.ayar["alkis_hassasiyet"])
        if alkis_fabrikasi is None and self.ayar["uyandirma_alkis"]:
            from .alkis import AlkisAlgilayici, varsayilan_ayar
            alkis_fabrikasi = lambda: AlkisAlgilayici(varsayilan_ayar(h))     # noqa: E731
        self.alkis = alkis_fabrikasi() if alkis_fabrikasi is not None else None
        self._alkis_durum = (False, -math.inf)
        # tanıma
        self.belirtec = Belirtec(self._belirtec_al, saat)
        self.stt = None
        self.akis_bitis = -math.inf
        self.segment = 0
        self.kesin_seg = -1
        self.soz_bas = self.soz_bit = 0.0
        self.birikim = ""
        self.birikim_kapi = None
        self.birikim_bas = 0.0
        self.durduruldu = False
        self.segment_calmada = False
        self._zaman = {}                    # ad → asyncio.TimerHandle
        self.sinama = None                  # stt_dene sürerken kareler buraya
        self.takip_bitis = -math.inf         # takip penceresi: bu ana dek hitapsız söz de tura gider
        # tur
        self.tur = None
        self.tur_bas = None
        self.tur_son_olay = 0.0
        self._sayfalama = None
        self._ileri = None                  # yanıt gösterimi: dokunuş ("ileri") sonraki sayfaya geçirir
        self._son_altyazi = -math.inf
        # ekran
        self._zarf_kare = []
        self._zarf = []
        self._zarf_dolu = False
        self._dinleme_son = (None, -math.inf)
        self.sayac = dict.fromkeys(("soz", "red", "kes", "stt", "stt_hata", "belirtec_hata", "alkis", "alkis_al",
                                    "alkis_kes", "dokun", "kapi_red", "yerel_dur", "baglanti", "kopma", "hitapsiz",
                                    "sozcuk_denetim", "sozcuk_uyanma", "sozcuk_teyit", "sozcuk_teyitsiz", "sozcuk_kes",
                                    "sozcuk_vazgec", "sozcuk_hata", "mik_susturma", "dokunma_kes"), 0)
        self.son_hata = ""
        # 0.7.0 yerel uyandırma sözcüğü (sensei/ses/sozcuk.py). Dinleyici ve işçi calistir()'da kurulur.
        self.yerel_ayar = bool(self.ayar["yerel_sozcuk"])
        self.isci_fabrikasi = isci_fabrikasi or (lambda: WhisperIsci(
            self.ayar["whisper_python"], self.ayar["whisper_model"], is_parcacigi=int(self.ayar["whisper_is_parcacigi"]),
            kayit=self.kayit, saat=saat))
        self.sozcuk_kapi_fabrikasi = sozcuk_kapi_fabrikasi or (lambda: kapi_kur(self.ayar))
        self.isci = None
        self.sozcuk = None
        self.yerel = {"durum": "hazirlaniyor" if self.yerel_ayar else "kapali_ayar", "neden": "", "vad": None,
                      "vad_neden": ""}
        self._sozcuk_kural = (True, -math.inf)      # gece/sessiz kip kuralı (5 sn önbellek)
        self._aktarim = False                       # uyanan parçanın kalanı buluta akıyor
        self._bekleyen = None                       # etkin değilken uyanış: panelin yanıtı beklenirken ses
        self._teyit = False                         # yerel uyanış bulut dökümüyle doğrulanmayı bekliyor
        self._sozcuk_aldi = False                   # dinlemeyi yerel sözcük aldı (doğrulanmazsa bırakılır)
        self._seg_pencerede = False                 # bulut parçası takip penceresinde başladı
        self._olcum = deque(maxlen=200)             # denetim gecikmeleri (metin yok)
        self._sozcuk_ozet_son = (None, -math.inf)
        self._son_yanit = ("", -math.inf)
        self._son_yerel_kes = -math.inf
        self._etkin_an = -math.inf                  # SENSEI'nin en son etkin uç olduğu an
        # 0.7.0 ses verme (çalma yolu)
        self.cozucu = cozucu
        self.calici_fabrikasi = calici_fabrikasi
        self._ses_kuyruk = None                     # (başlık, çözme görevi); calistir()'da kurulur
        self._calici = None                         # şu an çalan AlsaCalici
        self._kes_olay = None                       # aygıtsız (sessiz) çalmayı yarıda kesmek için
        self._calma_suruyor = False
        self._susturuldu = False                    # 0.7.1: kendi sesimiz gerçekten çalıyor: mikrofon girişi yok sayılır
        self._ses_kesildi = False                   # ses kesildi (dokunma, "dur", masa_ses_kes): sıradaki parça beklenmez
        self._sanal_bitis = -math.inf               # aygıtsız (sessiz atlanan) çalmanın kuyruğu bu ana dek
        self.mik_kapatildi = False                  # 0.7.1: "mikrofonu kapat" dendi (dokunmaya dek mikrofon kapalı)
        self._cikis = (None, -math.inf)             # (çıkış aygıtı, bakıldığı an)
        self._cikis_bildirilen = "?"
        self._altyazi = deque()                     # seslendirilen parçaların altyazı sayfaları
        self._altyazi_sesli = False                 # _sayfalama sesli altyazı döngüsü mü
        self._ses_parca = 0                         # bu turda gelen ses parçası
        self._ses_soz_harf = 0                      # bu turda seslendirilen metin (harf)
        self._ses_sozsuz = 0                        # bu turda metinsiz gelen ses parçası
        self._ses_yanit = ""                        # bu turun yanıtı (tur bitince; kapsam denetimi)
        self.ses_ozet = {"parca": 0, "calinan": 0, "sessiz_atlanan": 0, "cozulemeyen": 0, "kesilen": 0,
                         "aygit": None, "son_hata": ""}

    # ================================================================ yardımcılar
    def _gorev(self, coro, ad="görev"):
        g = asyncio.ensure_future(coro)

        def bitti(t):
            if not t.cancelled() and t.exception() is not None:
                e = t.exception()
                self.kayit(f"! {ad} hata verdi: {type(e).__name__}: {e}")
        g.add_done_callback(bitti)
        return g

    def _sonra(self, ad, sn, f):
        self._iptal(ad)

        def calis():
            self._zaman.pop(ad, None)                # çalışan zamanlayıcı "bekliyor" sayılmasın
            f()
        self._zaman[ad] = asyncio.get_running_loop().call_later(sn, calis)

    def _iptal(self, ad):
        h = self._zaman.pop(ad, None)
        if h is not None:
            h.cancel()

    def _gec(self, yeni, **alan):
        try:
            return self.durum.gec(yeni, **alan)
        except GecersizGecis as e:
            self.gecersiz_gecis += 1
            self.kayit(f"! geçersiz yüz geçişi yok sayıldı: {e}")
            return False

    def _olay(self, tur, metin):
        if self.surucu is not None:
            self.surucu.olay(tur, metin)

    def ses_verebilir(self):
        """(bool, neden). 0.7.0: SENSEI tam uçtur, hoparlör takılı olmasa da "ses verebilirim" der (aygıt yokken ses sessizce atlanır, altyazı ve yüz sürer). Aygıtın
        olup olmadığı yalnız durumda (komut durum → ses.aygit) görünür. ayar hoparlor_ac false: ses yok (0.6 davranışı)."""
        if not self.ayar["hoparlor_ac"]:
            return False, "kapali_ayar"
        return (True, "") if CALMA_YOLU else (False, "calma_yolu_yok")

    def dinleyebilir(self):
        """(bool, neden): mikrofon var ve son açılış başarısız değil."""
        if self.mik["durum"] == "yok" or (self.mik["durum"] == "kapali" and self.mikrofon_bulucu() is None):
            return False, "mikrofon_yok"
        if self.mik["durum"] == "hata":
            return False, self.mik["neden"] or "kaynak_yok"
        return True, ""

    def alkis_acik(self):
        """Çift alkış dinlensin mi (ayar, sessiz kip, gece sessiz saati; 5 sn önbellek)."""
        if self.alkis is None:
            return False
        acik, an = self._alkis_durum
        simdi = self.saat()
        if simdi - an >= ALKIS_DURUM_SN:
            acik = not self.sessiz_mi() and (self.ayar["alkis_gece"] or not self.gece_mi())
            if acik != self._alkis_durum[0] and an > -math.inf:
                self.kayit(f"alkış {'açıldı' if acik else 'kapandı (sessiz kip ya da gece sessiz saati)'}")
            self._alkis_durum = (acik, simdi)
        return acik

    def sozcuk_acik(self):
        """0.7.0: yerel sözcük dinlenebilir mi (ayar açık, işçi hazır, gece/sessiz kip kuralı; 5 sn önbellek)."""
        if not self.yerel_ayar or self.sozcuk is None or self.isci is None or self.isci.durum != "hazir":
            return False
        if self.ayar["yerel_sozcuk_sessizde"]:
            return True
        acik, an = self._sozcuk_kural
        simdi = self.saat()
        if simdi - an >= ALKIS_DURUM_SN:
            acik = not self.sessiz_mi() and not self.gece_mi()
            if acik != self._sozcuk_kural[0] and an > -math.inf:
                self.kayit(f"yerel sözcük {'açıldı' if acik else 'kapandı (sessiz kip ya da gece sessiz saati)'}")
            self._sozcuk_kural = (acik, simdi)
        return acik

    def _bulut_mesgul(self, olay=None):
        """Pencere kapandıktan sonra da sürmesi gereken bulut işi: pencerede başlamış konuşmanın kalanı, kesinleşme,
        biriktirilmiş sözün gönderimi, uyanan parçanın aktarımı. Pencere dışında BAŞLAYAN konuşma sayılmaz."""
        s = self.stt
        if s is None or s.bitti:
            return False
        if self._aktarim or self.birikim or self.saat() < self.akis_bitis:
            return True
        if any(a in self._zaman for a in ("kesin", "kesin2", "gonder")):
            return True
        return self.vad.konusuyor and self._seg_pencerede and olay != YerelVad.BASLADI

    def _bulut_kipi(self, olay=None):
        """Bu kare bulut zincirinden mi geçer (etkin uç ve takip penceresi ya da pencerede başlamış iş). yerel_sozcuk
        kapalıysa 0.6.2 davranışı: etkin uçken her zaman."""
        if not self.ben:
            return False
        if not self.yerel_ayar:
            return True
        return self.acik_dinleme() or self._bulut_mesgul(olay)

    def _sozcuk_dinliyor(self):
        """Yerel sözcük şu an dinleniyor mu (mikrofon göstergesi "sozcuk")."""
        return self.panel_bagli and self.sozcuk_acik() and not (self.ben and self.acik_dinleme())

    def _hitapsiz_kabul(self):
        """Hitapsız söz tura gidebilir mi: takip penceresi açık ve yerel uyanış doğrulama beklemiyor."""
        return self.acik_dinleme() and not self._teyit

    def _hitapli(self, metin):
        if self.kapi.hitapla_basliyor(metin):
            return True
        return self._teyit and hitap_bul(metin, self.kapi.hitaplar, maestro=self.ayar["yerel_sozcuk_maestro"],
                                         gevsek=True) is not None

    def mik_gerekli(self):
        """Mikrofon açık olmalı mı: etkin uçken (tanıma), sınama sürerken, ya da panele bağlıyken yerel uyandırma (sözcük,
        alkış) dinleniyorsa."""
        if self.sinama is not None:
            return True
        if self.mik_kapatildi:
            return False                            # 0.7.1: "mikrofonu kapat" dendi
        return self.ben or (self.panel_bagli and (self.alkis_acik() or self.sozcuk_acik()))

    def calmada(self):
        """Maestro konuşuyor mu: başka uçta (panelin masa_kapi'si) ya da burada aygıtsız (sanal) çalma ve kısa kuyruğu.
        Bu sırada söz yalnız durdurma/hitap için aranır (yerel kapı). 0.7.1: kendi sesimiz GERÇEKTEN çalarken mikrofon
        susturulur (mik_susturuldu); sesle "dur" yolu o sırada yoktur (dokunma ve başka uçtan kesme vardır)."""
        return self.saat() < self.kapi_bitis or self._sanal_caliyor()

    def _sanal_caliyor(self):
        """Aygıt yokken ses parçası "çalıyor" (sessizce atlanıyor; altyazı ve yüz sürüyor) ya da kuyruğundayız."""
        return (self._calma_suruyor and not self._susturuldu) or self.saat() < self._sanal_bitis

    def mik_susturuldu(self):
        """0.7.1: kendi sesimiz çıkış aygıtından gerçekten çalıyor (ya da parça arası / kuyruk payı): mikrofon girişi
        VAD'e, yerel sözcüğe, alkışa ve buluta gitmez."""
        return self._susturuldu

    def mik_gostergesi(self):
        """kapali | bulut (ses ElevenLabs'e gidiyor) | sozcuk (yerel sözcük dinleniyor, ses cihazda) | dinliyor (etkin uç,
        takip penceresi: konuşunca buluta gider) | yerel (yalnız alkış/dokunma)."""
        if self.mik["durum"] != "acik":
            return "kapali"
        if self._susturuldu:
            return "konusuyor"                      # 0.7.1: kendi sesim çalıyor, mikrofon dinlemiyor
        if self.stt is not None and not self.stt.bitti:
            return "bulut"
        if self._sozcuk_dinliyor():
            return "sozcuk"
        return "dinliyor" if self.ben and self._bulut_kipi() else "yerel"

    def ses_yeri(self):
        """Yanıtlarımın sesi nerede (yalnız durum ve günlük; ekranda yazılmaz): ses ucu televizyonsa televizyon
        ("dinleme SENSEI'de, ses televizyonda" geçerli birleşim), değilse burada (0.7.0: SENSEI ses verir)."""
        if self.ses_hedef == "televizyon":
            return "televizyon"
        if self.ses_verebilir()[0]:
            return "burada"
        return "cihaz" if str(self.etkin.get("neden") or "").startswith("hitap") else "yok"

    def acik_dinleme(self):
        """Takip penceresi açık mı (yerel uyandırma ya da yanıttan sonra): hitapsız söz de tura gider."""
        return self.saat() < self.takip_bitis

    def takip_ac(self, neden=""):
        self.takip_bitis = self.saat() + float(self.ayar["takip_sn"])

        def bitti():
            if self.acik_dinleme():
                return
            if self._teyit:
                self._teyit = False
                self.sayac["sozcuk_teyitsiz"] += 1
                self.kayit("yerel uyanış doğrulanmadı (takip penceresinde hitaplı söz gelmedi)")
                if self._sozcuk_aldi and self.ben and self.baglanti is not None:
                    self._gorev(self.baglanti.uc("birak", neden="sozcuk_red"), "dinlemeyi bırak")
            self._sozcuk_aldi = False
            if self.yerel_ayar and self.ben and self.stt is not None and not self._bulut_mesgul():
                self._stt_kapat("takip penceresi bitti")
            if self.durum.durum == "hazir":
                self.durum.guncelle(metin=self.hazir_metni())
            self.dinleme_bildir()
        try:
            self._sonra("takip", float(self.ayar["takip_sn"]) + 0.05, bitti)
        except RuntimeError:                        # olay döngüsü yok (eşzamanlı sınama)
            pass
        if self.durum.durum == "hazir":
            self.durum.guncelle(metin=self.hazir_metni())
        self.dinleme_bildir()                       # 0.7.1: ekranda pencerenin kalan süresi

    def hazir_metni(self):
        if not self.acik_dinleme():
            if self.yerel_ayar and not self.sozcuk_acik():
                return "Dinlemem için mikrofona dokunun"     # yerel sözcük yok (model/işçi ya da gece kuralı)
            return "«Sensei, …» deyin ya da mikrofona dokunun"
        return "Dinliyorum…"        # 0.7.0: sesin nerede çaldığı ekranda yazılmaz (yalnız komut durum / Tanı)

    def bos_durum(self):
        return "hazir" if self.ben else "uyku"

    # ================================================================ ekran: dinleme göstergesi
    def dinleme_bildir(self, zorla=False):
        if self.surucu is None:
            return
        if not self.panel_bagli:
            uc = "yok"
        elif self.etkin.get("acik") is False:
            uc = "kapali"
        elif self.ben:
            uc = "ben"
        elif self.etkin.get("uc"):
            uc = "baska"
        else:
            uc = "bos"
        not_ = ""
        if self.mik_kapatildi:
            not_ = MIK_KAPALI_NOT                   # ekranda "mikrofon kapalı · açmak için dokunun"
        elif self.mik["durum"] == "yok":
            not_ = "mikrofon yok"
        elif self.mik["durum"] == "hata":
            not_ = "mikrofon açılamadı"
        a = {"mik": self.mik_gostergesi(), "uc": uc, "yer": (self.etkin.get("ad") or "")[:40] if uc == "baska" else "",
             "tur": (self.etkin.get("tur") or "") if uc == "baska" else "", "ses": self.ses_yeri(), "not": not_}
        # 0.7.1: takip penceresinin kalan süresi (dinlemenin ne zaman biteceği görünsün); ekran halka ve saniyeyle gösterir (gönderim yalnız pencere değişince: takip_ac / kapanış)
        acik = self.ben and self.acik_dinleme() and not self._susturuldu and not self.mik_kapatildi
        pencere = round(self.takip_bitis, 1) if acik else None
        onceki, an = self._dinleme_son
        if zorla or a != onceki or pencere != self._pencere_bildirilen or self.saat() - an >= DINLEME_YENILE_SN:
            self._dinleme_son = (a, self.saat())
            self._pencere_bildirilen = pencere
            kalan = round(max(0.0, self.takip_bitis - self.saat()), 1) if acik else 0.0
            self.surucu.dinleme(**a, pencere=kalan, pencere_sn=int(self.ayar["takip_sn"]))

    # ================================================================ panel bağlantısı
    async def _belirtec_al(self):
        b = self.bilet
        if b is None or self.baglanti is None:
            raise BaglantiHatasi("kapali", "panele bağlı değil")
        return await self.jeton_al(b.tunel, b.bilet)

    def _uc_alanlari(self):
        d, dn = self.dinleyebilir()
        s, sn = self.ses_verebilir()
        neden = dn or ("" if s else sn)
        return {"dinleyebilir": d, "ses_verebilir": s, "neden": neden, "aec": False}

    async def _uc_bildir(self, islem="durum"):
        b = self.baglanti
        if b is None or not b.acik:
            return
        a = self._uc_alanlari()
        if islem == "durum" and a == self._uc_bildirilen:
            return
        self._uc_bildirilen = a
        try:
            if islem == "merhaba":
                await b.uc("merhaba", surum=1, tur="sensei", etkin_idi=self.ben_idi, **a)
            else:
                await b.uc("durum", **a)
        except BaglantiHatasi:
            pass

    async def panel_dongusu(self):
        deneme = 0
        while not self._dur.is_set():
            neden, bekle = "", None
            baglanti = None
            try:
                async with self.masa_fabrikasi(self.ayar["masa_soketi"]) as masa:
                    b = await masa.bilet_al()
                    self.bilet, self.ajan_id = b, b.ajan_id
                    baglanti = self.baglanti_fabrikasi(b.tunel, sorgu="dinleme=1")
                    await baglanti.ac(b.bilet)
                    self.baglanti, self.panel_bagli = baglanti, True
                    self.sayac["baglanti"] += 1
                    deneme = 0
                    self.kayit(f"panele bağlandı (kalıcı dinleme bağlantısı): {b.ad or '?'} {b.ajan_id}")
                    await baglanti.gorunmez()
                    self._uc_bildirilen = None
                    await self._uc_bildir("merhaba")
                    self.dinleme_bildir(zorla=True)
                    self._mik_olay.set()
                    await self._baglanti_surdur(masa, baglanti)
                    neden = f"bağlantı kapandı (kod {baglanti.kapanis_kodu})"
            except BiletHatasi as h:
                neden = f"bilet alınamadı: {h.kod} ({h.neden})"
                if h.kod in ("masa_izin_yok", "yetkisiz", "izin_yok"):
                    bekle = 60
            except BaglantiHatasi as h:
                neden = f"bağlanılamadı: {h.kod} ({h.neden})"
            except asyncio.CancelledError:
                raise
            except Exception as e:                  # noqa: BLE001 — beklenmeyen hata servisi düşürmesin
                neden = f"beklenmeyen hata: {type(e).__name__}: {e}"
                self.kayit(traceback.format_exc().rstrip())
            finally:
                if self.baglanti is not None:
                    self.sayac["kopma"] += 1
                self.baglanti = None
                if self.panel_bagli:
                    self.panel_bagli = False
                    self.ben_idi = self.ben
                    if self.tur is not None:
                        self._tur_birak("koptu")
                    self._etkin_ayarla(False, "panel bağlantısı koptu")
                    self.etkin = {"acik": None, "uc": None, "ad": "", "tur": None, "neden": ""}
                    self.dinleme_bildir(zorla=True)
                    self._mik_olay.set()
                if baglanti is not None:
                    try:
                        await baglanti.kapat("yeniden")
                    except Exception:                   # noqa: BLE001
                        pass
            if self._dur.is_set():
                return
            if bekle is None:
                bekle = GERI_SN[min(deneme, len(GERI_SN) - 1)]
            deneme += 1
            self.son_hata = neden
            self.kayit(f"panel: {neden}; {bekle} sn sonra yeniden denenecek")
            try:
                await asyncio.wait_for(self._dur.wait(), bekle)
            except asyncio.TimeoutError:
                pass

    async def _baglanti_surdur(self, masa, baglanti):
        okuma = asyncio.ensure_future(self._olaylari_oku(baglanti))
        try:
            while not okuma.done():
                await asyncio.wait({okuma}, timeout=60)
                if okuma.done():
                    break
                try:
                    self.bilet = await masa.bilet_al()      # ömrü azaldıysa yeniler (açık WebSocket kapanmaz)
                except BiletHatasi as h:
                    self.kayit(f"bilet yenilenemedi: {h.kod}")
            if not okuma.cancelled() and okuma.exception() is not None:
                e = okuma.exception()
                if not isinstance(e, (ConnectionError, OSError, BaglantiHatasi)):
                    self.kayit(f"! olay okuma hata verdi: {type(e).__name__}: {e}")
        finally:
            if not okuma.done():
                okuma.cancel()

    async def _olaylari_oku(self, baglanti):
        async for o in baglanti.olaylar():
            try:
                self.olay_isle(o)
            except Exception as e:                  # noqa: BLE001 — tek olay hatası bağlantıyı düşürmesin
                self.kayit(f"! olay işlenemedi ({o.get('t')}): {type(e).__name__}: {e}")

    # ================================================================ panel olayları
    def olay_isle(self, o):
        t = o.get("t")
        if t == "ses":
            # 0.7.0: bu bağlantıya gelen her ses bizimdir (yönlendirmeye panel karar verir: kendi turumuz, başka cihazın
            # SENSEI turu, panelin sabit cümlesi); tur izleyicisine gitmez
            if isinstance(o.get("veri"), (bytes, bytearray)) and o["veri"]:
                self._ses_geldi(o)
            return
        if t == "masa_ses_kes":                     # başka uçta "dur" denildi: çalan sesimiz de durur
            self._sesi_kes("başka uçta durdurma")
            return
        if t == "masa_etkin_uc":
            self._etkin_olayi(o)
        elif t == "masa_etkin_uc_red":
            neden, metin = str(o.get("neden") or ""), str(o.get("metin") or "")
            self.son_red = neden
            self.kayit(f"panel dinleme isteğini reddetti: {neden}")
            if self._bekleyen is not None:
                self._bekleyen_vazgec("panel reddetti")
            if metin:
                self._kisa_hata(metin)
        elif t == "masa_ses_ucu":
            self.ses_hedef = str(o.get("hedef") or "cihaz")
            self.dinleme_bildir()
            if self.durum.durum == "hazir":
                self.durum.guncelle(metin=self.hazir_metni())
        elif t == "masa_durum":
            a = o.get("araya") if isinstance(o.get("araya"), dict) else {}
            self.kapi.listeler(a.get("dur_hitap") or a.get("durdur") or (), a.get("hitap") or ())
        elif t == "masa_kapi":
            an = self.saat()
            if o.get("kapali"):
                k = o.get("kalan_ms")
                ok = isinstance(k, (int, float)) and not isinstance(k, bool)
                self.kapi_bitis = an + (max(0.0, float(k)) / 1000.0 if ok else KAPI_BELIRSIZ_SN)
            else:
                self.kapi_bitis = -math.inf
        elif t == "masa_kapi_red":
            self.sayac["kapi_red"] += 1
            self.kayit(f"panel sözü attı: {o.get('neden')}{' (sessiz)' if o.get('sessiz') else ''}")
            if self.tur is not None and not self.tur.bizim:
                self._tur_birak("kapi_red")
                metin = str(o.get("metin") or "")
                if metin and not o.get("sessiz"):
                    self._kisa_hata(metin)
            return
        if self.tur is not None:
            if t not in ("masa_kapi", "masa_durum", "masa_ses_ucu", "masa_etkin_uc", "oto"):
                self.tur_son_olay = self.saat()
            for e in self.tur.isle(o):
                self._tur_eylemi(e)

    def _etkin_olayi(self, o):
        acik = o.get("acik") is not False
        self.etkin = {"acik": acik, "uc": o.get("uc"), "ad": str(o.get("ad") or ""), "tur": o.get("tur"),
                      "neden": str(o.get("neden") or "")}
        if isinstance(o.get("ses"), str):
            self.ses_hedef = o["ses"]
        self._etkin_ayarla(bool(o.get("ben")) and acik, self.etkin["neden"])
        self.dinleme_bildir()

    def _etkin_ayarla(self, ben, neden=""):
        if ben == self.ben:
            if ben and self.durum.durum == "hazir":
                self.durum.guncelle(metin=self.hazir_metni())
            return
        self.ben = ben
        if ben and self.mik_kapatildi:
            self.mik_kapatildi = False              # 0.7.1: dinleme yeniden SENSEI'ye verildi: mikrofon açılır
            self.kayit("mikrofon yeniden açıldı (dinleme SENSEI'ye verildi)")
        if not ben and MIK_KAPAT_NEDEN in str(neden or ""):
            self.mik_kapatildi = True               # 0.7.1: "mikrofonu kapat" dendi: dinleme tümüyle kapanır
            self.kayit("mikrofon kapatıldı (sözle istendi): bulut, yerel sözcük ve alkış dokunmaya dek kapalı")
        if ben:
            # "sozcuk" de pencere açar ama burada değil: _sozcuk_devir açar (uyanışın sesiyle ve bulut doğrulamasıyla).
            # Uyanışın sesi atıldıktan sonra geç gelen izin pencere açmaz (uzaktan istek gibi).
            if str(neden) in PENCERE_ACAN and str(neden) != "sozcuk":
                self.takip_bitis = self.saat() + float(self.ayar["takip_sn"])   # yerel uyandırma: hemen dinler
            self.kayit(f"etkin uç: SENSEI (neden={neden or '-'}); mikrofon tanımaya açık"
                       + ("" if self.acik_dinleme() else "; yalnız hitapla başlayan söz"))
            self._olay("bilgi", "Dinleme SENSEI'de" + (f" ({neden})" if neden else ""))
            self.vad.sifirla()
            self.durduruldu = False
            self.belirtec.hazirla()
            if self.acik_dinleme():
                self.takip_ac(neden)
            if self.tur is None and self._sayfalama is None:
                self._gec("hazir", metin=self.hazir_metni())
            self._etkin_an = self.saat()
            if self._bekleyen is not None and str(neden) == "hitap_devir":
                # aynı söz başka uçta duyulup tur oldu, panel hitapla dinlemeyi bize verdi: bekleyen ses yeniden gitmez
                self._bekleyen_vazgec("söz başka uçta duyuldu, panel hitap devri yaptı")
            if self._bekleyen is not None:              # yerel sözcükle uyanmıştık: bekleyen ses şimdi buluta
                b = self._bekleyen
                self.kayit(f"yerel hitap: dinleme geldi ({round((self.saat() - b['an']) * 1000)} ms); "
                           f"{len(b['kareler'])} kare buluta aktarılıyor")
                self._sozcuk_devir(b["kareler"], b["konusuyor"], b["bas"], b["kes"])
        else:
            yer = self.etkin.get("ad") or "hiçbir cihaz"
            self.kayit(f"etkin uç değil (şimdi: {yer}; neden={neden or '-'}); tanıma kapalı")
            self._stt_kapat("etkin değil")
            self.birikim, self.birikim_kapi = "", None
            for ad in ("gonder", "kesin", "kesin2", "bosta"):
                self._iptal(ad)
            self.belirtec.temizle()
            self._aktarim = self._teyit = self._sozcuk_aldi = False
            if self.sozcuk is not None and self._bekleyen is None:
                self.sozcuk.sifirla()
            if self.tur is None and self._sayfalama is None and self.durum.durum not in ("uyku", "mik_yok", "hata"):
                self._gec("uyku")
        self._mik_olay.set()

    def _kisa_hata(self, metin, sn=4.0):
        if self.tur is not None or self._sayfalama is not None:
            self._olay("bilgi", metin)
            return
        self._gec("hata", ileti=metin[:160])
        self._olay("bilgi", metin)
        self._sonra("hata_don", sn, lambda: self._gec(self.bos_durum(),
                                                       **({"metin": self.hazir_metni()} if self.ben else {})))

    # ================================================================ yerel istekler (ekran dokunuşu, komut)
    async def istek(self, j):
        islem = j.get("islem")
        neden = str(j.get("neden") or "dokunma")[:16]
        if islem == "durum":
            return dict(self.ozet(), tamam=True)
        if islem == "duzey":
            return self.duzey()
        if islem == "duyarlilik":
            return self.duyarlilik_ayarla(str(j.get("deger") or ""))
        if islem == "pencere":                      # ayarlar → SES / sensei-ayar: dinleme penceresi (sn)
            try:
                n = int(j.get("deger"))
            except (TypeError, ValueError):
                n = 0
            if not 5 <= n <= 300:
                return {"tamam": False, "hata": "pencere 5..300 sn olmalı"}
            self.ayar["takip_sn"] = n
            self.kayit(f"dinleme penceresi: {n} sn")
            return {"tamam": True, "pencere_sn": n}
        if islem == "stt_dene":
            return await self.stt_dene(float(j.get("sure") or 2.0))
        if islem == "sozcuk_dene":
            return await self.sozcuk_dene(float(j.get("sure") or 1.6), bool(j.get("goster")))
        if islem == "ses_dene":                     # SINAMA: yerel mp3 parçası panelden gelmiş gibi çalma yoluna
            yol = str(j.get("dosya") or "")
            try:
                with open(yol, "rb") as f:
                    veri = f.read(4 << 20)
            except OSError as e:
                return {"tamam": False, "hata": f"dosya okunamadı: {type(e).__name__}"}
            if not veri or self._ses_kuyruk is None:
                return {"tamam": False, "hata": "boş dosya ya da çalma yolu hazır değil"}
            self._ses_geldi({"t": "ses", "sira": 0, "boyut": len(veri), "masa": "sinama",
                             "soz": " ".join(str(j.get("metin") or "").split())[:600], "veri": veri})
            return {"tamam": True, "bayt": len(veri), "aygit": self._cikis_aygiti()}
        if islem == "soz_dene":                     # SINAMA: yazılı söz, mikrofondan gelmiş gibi tur olur (etkin uçken)
            metin = " ".join(str(j.get("metin") or "").split())[:400]
            if not self.ben or self.baglanti is None:
                return {"tamam": False, "hata": "SENSEI etkin uç değil (önce: maestro-ses-ucu sensei)"}
            if not metin or self.tur is not None:
                return {"tamam": False, "hata": "metin yok ya da tur sürüyor"}
            self.birikim, self.birikim_kapi, self.birikim_bas = metin, None, self.saat()
            self.soz_bit = self.saat()
            self._iptal("gonder")
            self._birikimi_gonder()
            return {"tamam": self.tur is not None, "sozcuk": len(metin.split())}
        if islem in ("sustur_dinle", "ileri") or (islem == "dokun" and self.konusuyor_mu()):
            # 0.7.1: SENSEI konuşurken (ses çalarken ya da yanıt altyazısı gösterilirken) dokunuş keser ve dinler
            if not self.konusuyor_mu():
                return {"tamam": True, "sonuc": "konuşma yok"}
            return await self._sustur_dinle(neden)
        if islem == "yanit_dene":                   # SINAMA: yanıt gösterimi (panelsiz; ses ve tur yok)
            metin = " ".join(str(j.get("metin") or "").split())[:4000]
            if not metin or self.tur is not None or self._sayfalama is not None:
                return {"tamam": False, "hata": "metin yok ya da tur/yanıt sürüyor"}
            self._sayfalama = self._gorev(self._yanit_goster(metin), "yanıt gösterimi (sınama)")
            return {"tamam": True, "sayfa": len(sayfala(metin)),
                    "sure_sn": round(sum(sayfa_suresi(p, i == len(sayfala(metin)) - 1)
                                         for i, p in enumerate(sayfala(metin))), 1)}
        if islem == "dokun" and self.mik_kapatildi:
            self.mik_kapatildi = False              # 0.7.1: kapatılmış mikrofon dokunuşla açılır ve dinleme alınır
            self.kayit("mikrofon dokunuşla yeniden açıldı")
            self._mik_olay.set()
            self.dinleme_bildir()
        if islem == "dokun":
            self.sayac["dokun"] += 1
            if self.ben and not self.acik_dinleme():
                self.takip_ac("dokunma")            # etkin ama hitap bekliyor: dokunmak uyandırır (konsolda çekirdeğe dokunma)
                return {"tamam": True, "sonuc": "dinliyorum (takip penceresi açıldı)"}
            islem = "birak" if self.ben else "al"
        if self.baglanti is None or not self.panel_bagli:
            return {"tamam": False, "hata": "Maestro'ya bağlı değil"}
        if islem == "al":
            d, dn = self.dinleyebilir()
            if not d:
                return {"tamam": False, "hata": f"dinleyemiyorum ({dn})"}
            if self.ben:
                return {"tamam": True, "sonuc": "zaten etkin uç"}
            await self.baglanti.uc("al", neden=neden, guclu=True, dinleyebilir=True)
            return {"tamam": True, "sonuc": f"dinleme istendi ({neden})"}
        if islem == "birak":
            if not self.ben:
                return {"tamam": True, "sonuc": "zaten etkin değil"}
            await self.baglanti.uc("birak", neden=neden)
            return {"tamam": True, "sonuc": f"dinleme bırakıldı ({neden})"}
        return {"tamam": False, "hata": "bilinmeyen işlem"}

    def _alkis(self):
        self.sayac["alkis"] += 1
        if not self.ben:
            if self.baglanti is not None and self.panel_bagli:
                self.sayac["alkis_al"] += 1
                self.kayit("çift alkış: dinleme isteniyor")
                self._gorev(self.baglanti.uc("al", neden="alkis", guclu=True, dinleyebilir=True), "alkış isteği")
        elif self.calmada():
            self.sayac["alkis_kes"] += 1
            self.kayit("çift alkış: Maestro'nun sesi kesiliyor")
            self._yerel_durdur("alkis")
        else:
            self.kayit("çift alkış: takip penceresi açıldı")
            self.takip_ac("alkis")

    # ================================================================ mikrofon
    async def mikrofon_dongusu(self):
        while not self._dur.is_set():
            if not self.mik_gerekli():
                if self.mik["durum"] in ("acik", "hata"):
                    self._mik_durumu("kapali", "")
                self._mik_olay.clear()
                try:
                    await asyncio.wait_for(self._mik_olay.wait(), 5.0)
                except asyncio.TimeoutError:
                    pass
                continue
            aygit = self.mikrofon_bulucu()
            if aygit is None:
                self._mik_durumu("yok", "mikrofon_yok")
                await self._bekle(5.0)
                continue
            await self._kazanci_uygula(aygit)
            y = self.yakalayici_fabrikasi(aygit)
            try:
                await y.ac()
            except SesUcuHatasi as h:
                self._mik_durumu("hata", "kaynak_yok", str(h))
                await self._bekle(5.0)
                continue
            self.mik.update(aygit=aygit, acilis=self.mik["acilis"] + 1, bas=self.saat(), kare=0, tepe_db=-100.0)
            self._mik_durumu("acik", "")
            self.vad.bastan()
            if self.alkis is not None:
                self.alkis.sifirla()
            sorun = None
            sessiz_bas = None
            son_veri = son_yoklama = self.saat()
            try:
                while not self._dur.is_set() and self.mik_gerekli():
                    try:
                        # kısa bekleme: mikrofon gereksiz olunca (etkin uç gitti, alkış kapandı) hemen kapansın;
                        # readexactly beklerken iptal edilirse tampondan bir şey tüketmez (kareler kaymaz)
                        kare = await asyncio.wait_for(y.kare(), 0.5)
                    except asyncio.TimeoutError:
                        if self.saat() - son_veri >= VERI_YOK_SN:
                            sorun = "veri gelmiyor"
                            break
                        continue
                    if kare is None:
                        sorun = "akış bitti"
                        break
                    son_veri = self.saat()
                    if son_veri - son_yoklama >= MIK_YOKLA_SN:
                        son_yoklama = son_veri
                        yeni = self.mikrofon_bulucu()
                        if yeni and yeni != aygit:
                            self.kayit(f"mikrofon değişti: {aygit} → {yeni}")
                            self._stt_kapat("mikrofon değişti")
                            break
                    db = self.kare_isle(kare)
                    if db <= -99.0:
                        sessiz_bas = sessiz_bas or self.saat()
                        if self.saat() - sessiz_bas >= TAM_SESSIZ_SN:
                            sorun = "tam sessizlik"
                            break
                    else:
                        sessiz_bas = None
            finally:
                await y.kapat()
            if sorun:
                self.mik["kopma"] += 1
                self._kazanc_son = None             # aygıt yeniden takıldıysa ALSA kazancı sıfırlanmıştır: yeniden uygula
                self.kayit(f"mikrofon: {sorun} ({aygit}); yeniden açılacak")
                self._mik_durumu("hata", "mikrofon_koptu", sorun)
                self._stt_kapat("mikrofon koptu")
                await self._bekle(2.0)

    async def _kazanci_uygula(self, aygit, zorla=False):
        """Seçili duyarlılığın kazancını mikrofonun kartına uygular (adla; değişmediyse bir şey yapmaz). Hata akışı
        durdurmaz; günlüğe değişince bir kez."""
        kazanc = MIK_DUYARLILIK.get(self.mik_duyarlilik, MIK_DUYARLILIK["orta"])
        if not zorla and self._kazanc_son == (aygit, kazanc):
            return
        try:
            ok, ileti = await self.kazanc_uygula(aygit, kazanc)
        except Exception as e:                      # noqa: BLE001
            ok, ileti = False, f"{type(e).__name__}: {e}"
        if ok:
            if self._kazanc_son is None or self._kazanc_son[1] != kazanc or self._kazanc_hata:
                self.kayit(f"mikrofon duyarlılığı: {self.mik_duyarlilik} ({MIK_KAZANC_KONTROL} {kazanc}/16; {ileti})")
            self._kazanc_son, self._kazanc_hata = (aygit, kazanc), None
        elif ileti != self._kazanc_hata:
            self._kazanc_hata = ileti
            self.kayit(f"mikrofon kazancı uygulanamadı ({aygit}): {ileti[:120]}")

    def duyarlilik_ayarla(self, ad):
        """Ayarlar → SES ya da komut: duyarlılık değişti (ayar.json'u ekran uygulaması yazar). Açık mikrofona hemen uygulanır."""
        if ad not in MIK_DUYARLILIK:
            return {"tamam": False, "hata": "duyarlılık dusuk, orta ya da yuksek olmalı"}
        self.mik_duyarlilik = ad
        if self.mik.get("aygit"):
            self._gorev(self._kazanci_uygula(self.mik["aygit"], zorla=True), "mikrofon kazancı")
        return {"tamam": True, "duyarlilik": ad, "kazanc": MIK_DUYARLILIK[ad]}

    def duzey(self):
        """Ayarlar → SES ekranının canlı düzey çubuğu: son kare, son istekten bu yana tepe, gürültü tabanı (dBFS)."""
        tepe, self._duzey_tepe = self._duzey_tepe, -100.0
        return {"tamam": True, "mik": self.mik["durum"], "son_db": round(self.mik["son_db"], 1), "tepe_db": round(tepe, 1),
                "taban_db": round(self.vad.taban, 1), "duyarlilik": self.mik_duyarlilik,
                "kazanc": MIK_DUYARLILIK.get(self.mik_duyarlilik), "kazanc_hata": self._kazanc_hata,
                "susturuldu": self._susturuldu, "kapatildi": self.mik_kapatildi, "cikis": self._cikis_aygiti()}

    async def _bekle(self, sn):
        try:
            await asyncio.wait_for(self._dur.wait(), sn)
        except asyncio.TimeoutError:
            pass

    def _mik_durumu(self, durum, neden, ayrinti=""):
        if (self.mik["durum"], self.mik["neden"]) != (durum, neden):
            if durum in ("yok", "hata") or self.mik["durum"] in ("yok", "hata"):
                self.kayit(f"mikrofon: {durum}" + (f" ({neden}{': ' + ayrinti if ayrinti else ''})" if neden else ""))
            self.mik["durum"], self.mik["neden"] = durum, neden
            if durum == "kapali":
                self._stt_kapat("mikrofon kapandı")
            self.dinleme_bildir()
            if self.baglanti is not None:
                self._gorev(self._uc_bildir("durum"), "uç durumu")

    def kare_isle(self, kare):
        """Tek mikrofon karesi (512 örnek). Döner: düzey (dBFS)."""
        an = self.saat()
        db = kare_dbfs(kare)
        self.mik["kare"] += 1
        self.mik["son_db"] = db
        self.mik["tepe_db"] = max(self.mik["tepe_db"], db)
        self._duzey_tepe = max(self._duzey_tepe, db)
        if self._susturuldu:
            return db                               # 0.7.1: kendi sesim çalıyor: kare alkışa, VAD'e, sözcüğe, buluta gitmez
        if self.alkis is not None and self.alkis_acik():
            try:
                if self.alkis.isle(kare):
                    self._alkis()
            except Exception as e:                  # noqa: BLE001
                self.kayit(f"! alkış algılayıcısı hata verdi: {type(e).__name__}")
        if self.sinama is not None:
            self.sinama.append(kare)
            return db
        olay = self.vad.duzeyle(db)
        if olay == YerelVad.BASLADI:
            self._seg_tepe = db
        elif self.vad.konusuyor:
            self._seg_tepe = max(self._seg_tepe, db)
        self._zarf_topla(db)
        if self.yerel_ayar and not self._yerel_kare(kare, db, an, olay):
            return db
        if not self.ben:
            return db
        if olay == YerelVad.BASLADI:
            self._konusma_basladi(an)
        elif olay == YerelVad.BITTI:
            self._konusma_bitti(an)
        elif olay == YerelVad.YANLIS:
            self._konusma_yanlis(an)
        s = self.stt
        if self.vad.konusuyor or an < self.akis_bitis:
            if s is not None and not s.bitti:
                s.gonder(kare)
        else:
            self.on_tampon.append(kare)
        return db

    # ================================================================ 0.7.0 yerel uyandırma sözcüğü
    def _yerel_kare(self, kare, db, an, olay):
        """Kare yerel sözcük yolunda mı işlendi. False: işlendi (bulut zinciri çalışmaz); True: bulut zinciri sürer
        (etkin uç ve takip penceresi ya da pencerede başlamış iş)."""
        if self._bekleyen is not None:
            self._bekleyen_kare(kare, db)
            return False
        if self._aktarim:
            self._sozcuk_kare(kare, db, an)
            return False
        if self.ben and self._bulut_kipi(olay):
            if self.sozcuk is not None and self.sozcuk.durum != SozcukDinleyici.BOS:
                self.sozcuk.sifirla()               # bulut kipine geçildi: yarım yerel parça bırakılır
            return True
        if self.ben and self.stt is not None:
            self._stt_kapat("takip penceresi bitti")   # pencere dışında bulut yok
        self.on_tampon.append(kare)                 # pencere açılınca (dokunma) bulutun ön tamponu taze olsun
        if self.sozcuk is not None:
            # 0.7.1: kendi sesimiz gerçekten çalarken kareler buraya hiç gelmez (mikrofon susturulur); aygıt yokken ses
            # duyulmaz, yanıttaki "Sensei" tetikleyemez
            if self.panel_bagli and self.sozcuk_acik():
                self._sozcuk_kare(kare, db, an)
            elif self.sozcuk.durum != SozcukDinleyici.BOS:
                self.sozcuk.sifirla()
        return False

    def _sozcuk_kare(self, kare, db, an):
        try:
            r = self.sozcuk.kare(kare, db)
        except Exception as e:                      # noqa: BLE001 — VAD hatası mikrofon döngüsünü düşürmesin
            self.sayac["sozcuk_hata"] += 1
            if self.sayac["sozcuk_hata"] <= 3:
                self.kayit(f"! yerel sözcük: kare işlenemedi: {type(e).__name__}: {e}")
            self.sozcuk.sifirla()
            return
        if r is None:
            return
        if r[0] == "denetle":
            self._denetle(r[1], r[2])
        elif r[0] in ("kare", "bitti") and self._aktarim:
            s = self.stt
            if s is not None and not s.bitti:
                s.gonder(r[1])
            if r[0] == "bitti":
                self._aktarim = False
                self._konusma_bitti(an)

    def _bekleyen_kare(self, kare, db):
        b = self._bekleyen
        if len(b["kareler"]) < BEKLEYEN_EN_COK_KARE:
            b["kareler"].append(kare)
        try:
            self.sozcuk.vad.kare(kare, db)
            b["konusuyor"] = bool(self.sozcuk.vad.konusuyor)
        except Exception:                           # noqa: BLE001
            b["konusuyor"] = False

    def _denetle(self, no, pcm):
        self.sayac["sozcuk_denetim"] += 1
        self.kayit(f"yerel sözcük parçası: tepe {_tepe_dbfs(pcm):.1f} dBFS, taban {self.vad.taban:.1f} dBFS "
                   f"({self.mik_duyarlilik})")
        self._gorev(self._denetim_yap(no, pcm, self.saat(), self.sozcuk.parca_bas), "yerel sözcük denetimi")

    async def _denetim_yap(self, no, pcm, an, bas):
        isci = self.isci
        try:
            if isci is None:
                raise RuntimeError("işçi yok")
            metin, sure = await isci.dok(pcm)
        except Exception as e:                      # noqa: BLE001 — işçi hatası istemciyi durdurmaz (gözetmen yeniden başlatır)
            self.sayac["sozcuk_hata"] += 1
            self.son_hata = f"yerel sözcük: {e}"[:160]
            self.kayit(f"yerel sözcük: döküm yapılamadı ({str(e)[:120]})")
            if self.sozcuk is not None:
                self._sozcuk_sonraki(self.sozcuk.sonuc(no, False))
            return
        self._denetim_sonucu(no, metin, sure, an, bas, len(pcm))

    def _sozcuk_sonraki(self, r):
        if r is not None and r[0] == "denetle":
            self._denetle(r[1], r[2])

    def _maestro_uyandirir(self):
        """"Maestro, …" yerelde uyandırır mı: ayar açık ve (SENSEI etkin uç ya da etkin uç boş). Başka uç (konsol,
        televizyon) dinlerken "Maestro, …" o uca söylenmiştir: SENSEI dinlemeyi ondan almaz, yalnız "Sensei, …" alır
        (aynı söz iki cihazdan iki tur olmasın; panelin çift söz denetimi konsolla SENSEI arasında yok)."""
        return bool(self.ayar["yerel_sozcuk_maestro"]) and (self.ben or not self.etkin.get("uc"))

    def _yerel_karar(self, metin):
        """Yerel döküm → ("uyan", karakter) | ("kes", karakter|None) | ("dur", None) | (None, None)."""
        kr = hitap_bul(metin, self.kapi.hitaplar, maestro=self._maestro_uyandirir())
        if self.ben and self.calmada():
            # Maestro başka uçta konuşuyor (etkin uç biziz, pencere dışı): kapi.sinifla (televizyonun YerelKapi'si)
            k = self.kapi.sinifla(metin, self._yanit_metni())
            if k[0] == "yalniz_dur":
                return ("dur", None)
            if k[0] == "kes":
                return ("kes", kr)
            return (None, None)
        if kr is not None:
            return ("uyan", kr)
        return (None, None)

    def _denetim_sonucu(self, no, metin, sure, an, bas, bayt):
        simdi = self.saat()
        if self.sozcuk is None or no != self.sozcuk.no:
            return                                  # bu arada bulut kipine geçildi ya da sıfırlandı
        bit = self.sozcuk.parca_bit
        karar, kr = self._yerel_karar(metin)
        self._olcum.append({"dok_ms": round(sure * 1000), "tur_ms": round((simdi - an) * 1000),
                            "bas_ms": round((simdi - bas) * 1000) if bas is not None else None,
                            "son_ms": round((simdi - bit) * 1000) if bit is not None else None,
                            "ses_sn": round(bayt / 32000.0, 2), "karar": karar or "", "an": round(time.time())})
        if karar == "dur":
            self.sayac["sozcuk_kes"] += 1
            self._yerel_kes("dur_sozu")
            self._sozcuk_sonraki(self.sozcuk.sonuc(no, False))
            return
        if karar not in ("uyan", "kes"):
            self._sozcuk_sonraki(self.sozcuk.sonuc(no, False))
            return
        kes = karar == "kes" or self.calmada()
        if kes:
            self.sayac["sozcuk_kes"] += 1
            self._yerel_kes("dur_sozu" if kr is None else "hitap")
        if self.ben and not kes and self.etkin.get("neden") == "hitap_devir" and bas is not None \
                and self._etkin_an >= bas - 1.0:
            # bu söz başka uçta da duyuldu ve panel hitapla dinlemeyi zaten bize verdi (söz orada tur oldu): ikinci kez
            # gönderilmez; pencere devirle açık
            self.kayit("yerel hitap: aynı söz başka uçta duyuldu (panel hitap devri yaptı); yeniden gönderilmedi")
            self._sozcuk_sonraki(self.sozcuk.sonuc(no, False))
            return
        r = self.sozcuk.sonuc(no, True)
        if r is None or r[0] != "uyandi":
            return
        _, kareler, konusuyor = r
        self.sayac["sozcuk_uyanma"] += 1
        o = self._olcum[-1]
        self.kayit(f"yerel hitap: {kr or 'durdurma'} (whisper {sure:.2f} sn; konuşma başından {o['bas_ms']} ms"
                   + (f", bitişinden {o['son_ms']} ms" if o["son_ms"] is not None else ", konuşma sürüyor")
                   + f"; {len(kareler)} kare, {len(metin.split())} sözcük)"
                   + ("" if self.ben else "; dinleme isteniyor"))
        if self.ben:
            self._sozcuk_devir(kareler, konusuyor, bas, kes)
            return
        if self.baglanti is None or not self.panel_bagli:
            self.sozcuk.birak()
            return
        self._bekleyen = {"kareler": list(kareler), "konusuyor": konusuyor, "bas": bas, "kes": kes, "an": simdi}
        self._sozcuk_aldi = True
        self._gorev(self.baglanti.uc("al", neden="sozcuk", guclu=True, dinleyebilir=True), "sözcük dinleme isteği")
        self._sonra("sozcuk_bekle", DEVIR_BEKLE_SN, lambda: self._bekleyen_vazgec("panel yanıt vermedi"))

    def _yerel_kes(self, neden):
        """Yerel dökümle durdurma: kısa sürede ikinci kez gönderilmez."""
        if self.saat() - self._son_yerel_kes < 2.0:
            return
        self._son_yerel_kes = self.saat()
        self._yerel_durdur(neden)

    def _bekleyen_vazgec(self, neden):
        b, self._bekleyen = self._bekleyen, None
        self._iptal("sozcuk_bekle")
        if b is None:
            return
        self.sayac["sozcuk_vazgec"] += 1
        self._sozcuk_aldi = False
        self.kayit(f"yerel hitap: dinleme alınamadı ({neden}); {len(b['kareler'])} kare atıldı (buluta gitmedi)")
        if self.sozcuk is not None:
            self.sozcuk.birak()

    def _sozcuk_devir(self, kareler, konusuyor, bas, kes):
        """Yerel hitap → takip penceresi ve AYNI parça buluta (ön tampon + uyanışa dek gelen ses; ilk söz kaybolmaz).
        Konuşma sürüyorsa bitene dek kareler aktarılır (_aktarim), sonra olağan bulut zinciri (kesinleşme) sürer."""
        an = self.saat()
        self._iptal("sozcuk_bekle")
        self._bekleyen = None
        pencere_acikti = self.acik_dinleme()
        self.takip_ac("sozcuk")
        self._teyit = bool(self.ayar["yerel_sozcuk_teyit"]) and not pencere_acikti and not kes
        self.segment += 1
        self.soz_bas, self.soz_bit = (bas if bas is not None else an), 0.0
        self.segment_calmada = self.calmada() or kes
        self.durduruldu = kes
        self._seg_pencerede = True
        for ad in ("gonder", "bosta", "kesin", "kesin2"):
            self._iptal(ad)
        if self._sayfalama is not None:
            self._sayfalama.cancel()
        s = self._stt_ac()
        if s is not None:
            for k in kareler:
                s.gonder(k)
        self.on_tampon.clear()
        if self.sozcuk is not None:
            self.sozcuk.devral(konusuyor)
        self._aktarim = bool(konusuyor)
        if not self.segment_calmada:
            self._gec("dinliyor", metin=self.birikim or None)
            self._dinleme_bekcisi()
        self.dinleme_bildir()
        if not konusuyor:
            self._konusma_bitti(an)

    def _teyit_bozuldu(self, neden):
        self._teyit = False
        self.sayac["sozcuk_teyitsiz"] += 1
        self.kayit(f"yerel uyanış bulutta doğrulanmadı ({neden}); söz atıldı, takip penceresi kapandı")
        self.takip_bitis = -math.inf
        self._iptal("takip")
        self.birikim, self.birikim_kapi = "", None
        self._iptal("gonder")
        self._aktarim = False
        if self.sozcuk is not None:
            self.sozcuk.sifirla()                   # yerel dinlemeye hemen dönülür
        self._stt_kapat("doğrulanmadı")
        if self._sozcuk_aldi and self.ben and self.baglanti is not None:
            self._gorev(self.baglanti.uc("birak", neden="sozcuk_red"), "dinlemeyi bırak")
        self._sozcuk_aldi = False
        self._bosa_don()
        self.dinleme_bildir()

    def _sozcuk_durumu(self, durum, neden=""):
        """İşçi/sözcük durumu değişti: günlük, ekran (Maestro sayfası olayı), mikrofon gereği, gösterge."""
        onceki = (self.yerel["durum"], self.yerel["neden"])
        self.yerel["durum"], self.yerel["neden"] = durum, neden
        if onceki == (durum, neden):
            return
        if durum == "hazir":
            b = self.isci.bilgi if self.isci is not None else {}
            self.kayit(f"yerel sözcük hazır: whisper tiny (pywhispercpp {b.get('surum')}, {b.get('is_parcacigi')} iş "
                       f"parçacığı, açılış {b.get('acilis_sn')} sn), VAD {self.yerel['vad']}"
                       + (f" (Silero yok: {self.yerel['vad_neden']})" if self.yerel["vad_neden"] else ""))
            if onceki[0] in ("yok", "hata"):
                self._olay("bilgi", "Yerel uyandırma sözcüğü yeniden hazır")
        elif durum in ("yok", "hata"):
            self.kayit(f"yerel sözcük kapalı ({durum}): {neden}; dokunma ve alkış sürer, pencere dışında bulut yok")
            if onceki[0] != durum:
                self._olay("bilgi", f"Yerel uyandırma sözcüğü kapalı: {neden}"[:160])
        self._mik_olay.set()
        if self.durum.durum == "hazir":
            self.durum.guncelle(metin=self.hazir_metni())
        self.dinleme_bildir()

    async def _isci_dongusu(self):
        """Gözetmen: işçiyi başlatır, çıkarsa artan beklemeyle yeniden başlatır; kurulum eksikse ara ara yeniden bakar."""
        deneme = 0
        while not self._dur.is_set():
            eksik = self.isci.eksik()
            if eksik:
                self._sozcuk_durumu("yok", eksik)
                await self._bekle(SOZCUK_YOK_YOKLA_SN)
                continue
            ok = await self.isci.baslat()
            if self._dur.is_set():
                return
            if ok:
                deneme = 0
                self._sozcuk_durumu("hazir")
                await self.isci.bekle()
                if self._dur.is_set():
                    return
                self.sozcuk.sifirla()
                self._sozcuk_durumu("hata", self.isci.neden or "işçi çıktı")
            else:
                self._sozcuk_durumu("hata", self.isci.neden or "işçi açılmadı")
            bekle = SOZCUK_GERI_SN[min(deneme, len(SOZCUK_GERI_SN) - 1)]
            deneme += 1
            await self._bekle(bekle)

    async def sozcuk_dene(self, sure=1.6, goster=False):
        """SINAMA: mikrofonun gerçek sesini `sure` sn alıp işçiye sorar (panele ve buluta hiçbir şey gitmez). Döner: döküm
        süresi, gidiş-dönüş, hitap eşleşmesi, sözcük sayısı; metin yalnız goster=True ise (günlüğe hiç yazılmaz)."""
        sure = max(0.5, min(3.0, float(sure)))
        if self.isci is None or self.isci.durum != "hazir":
            return {"tamam": False, "hata": f"yerel sözcük işçisi hazır değil ({self.yerel['durum']}: "
                                            f"{self.yerel['neden'] or '-'})"}
        if self.sinama is not None:
            return {"tamam": False, "hata": "başka bir sınama sürüyor"}
        self.sinama = []
        self._mik_olay.set()
        try:
            son = self.saat() + sure + 3.0
            while len(self.sinama) * 512 < sure * 16000 and self.saat() < son:
                await asyncio.sleep(0.05)
            kareler = self.sinama
        finally:
            self.sinama = None
        pcm = b"".join(kareler)[: int(sure * 16000) * 2]
        if not pcm:
            return {"tamam": False, "hata": "mikrofondan ses gelmedi"}
        t = self.saat()
        try:
            metin, dok = await self.isci.dok(pcm)
        except Exception as e:                      # noqa: BLE001
            return {"tamam": False, "hata": f"döküm yapılamadı: {e}"}
        kr = hitap_bul(metin, self.kapi.hitaplar, maestro=self.ayar["yerel_sozcuk_maestro"])
        r = {"tamam": True, "ses_sn": round(len(pcm) / 32000.0, 2), "dokum_sn": round(dok, 3),
             "gidis_donus_sn": round(self.saat() - t, 3), "eslesti": kr is not None, "karakter": kr,
             "sozcuk_sayisi": len(metin.split())}
        if goster:
            r["metin"] = metin
        return r

    def sozcuk_ozet(self):
        o = list(self._olcum)

        def dag(ad):
            v = [x[ad] for x in o if x.get(ad) is not None]
            return {"n": len(v), "p50": yuzdelik(v, 50), "p90": yuzdelik(v, 90), "en_cok": max(v) if v else None}
        return {"ayar": self.yerel_ayar, "durum": self.yerel["durum"], "neden": self.yerel["neden"],
                "dinliyor": self._sozcuk_dinliyor(), "vad": self.yerel["vad"], "vad_neden": self.yerel["vad_neden"],
                "dinleyici": self.sozcuk.durum if self.sozcuk is not None else None,
                "isci": self.isci.ozet() if self.isci is not None else None,
                "teyit_bekliyor": self._teyit, "devir_bekliyor": self._bekleyen is not None, "aktarim": self._aktarim,
                "olcum": {"dok_ms": dag("dok_ms"), "tur_ms": dag("tur_ms"), "bas_ms": dag("bas_ms"),
                          "son_ms": dag("son_ms")}}

    def _sozcuk_ozet_yaz(self):
        """Günlüğe kısa özet (en sık SOZCUK_OZET_SN; değişiklik varsa). Döküm metni yok."""
        anahtar = tuple(self.sayac[k] for k in ("sozcuk_denetim", "sozcuk_uyanma", "sozcuk_teyitsiz", "sozcuk_hata",
                                                "stt"))
        onceki, an = self._sozcuk_ozet_son
        if anahtar == onceki or self.saat() - an < SOZCUK_OZET_SN:
            return
        self._sozcuk_ozet_son = (anahtar, self.saat())
        if onceki is None:
            return
        d = self.sozcuk_ozet()["olcum"]["tur_ms"]
        self.kayit(f"yerel sözcük özeti: {anahtar[0]} denetim, {anahtar[1]} uyanma, {anahtar[2]} doğrulanmayan, "
                   f"{anahtar[3]} hata; tanıma bağlantısı toplam {anahtar[4]}; döküm gidiş-dönüş p50 {d['p50']} ms, "
                   f"p90 {d['p90']} ms (son {d['n']})")

    def _zarf_topla(self, db):
        self._zarf_kare.append(db)
        if len(self._zarf_kare) >= ZARF_ADIM_KARE:
            ort = 10 * math.log10(sum(10 ** (d / 10) for d in self._zarf_kare) / len(self._zarf_kare))
            self._zarf_kare = []
            self._zarf.append(duzey_zarf(ort, self.vad.taban))
            del self._zarf[:-20]

    # ================================================================ konuşma (etkin uçken)
    def _konusma_basladi(self, an):
        self.segment += 1
        self.soz_bas, self.soz_bit = an, 0.0
        self.segment_calmada = self.calmada()
        self.durduruldu = False
        self._seg_pencerede = self.acik_dinleme()
        for ad in ("gonder", "bosta", "kesin", "kesin2"):
            self._iptal(ad)
        if self._sayfalama is not None and not self.segment_calmada:
            self._sayfalama.cancel()                # Maestro konuşurken (yankı olabilir) yanıt gösterimi sürer
        s = self._stt_ac()
        if s is not None:
            for k in self.on_tampon:
                s.gonder(k)
        self.on_tampon.clear()
        if not self.segment_calmada:
            self._gec("dinliyor", metin=self.birikim or None)
            self._dinleme_bekcisi()
        self.dinleme_bildir()

    def _konusma_bitti(self, an):
        if self.soz_bas:
            # mikrofon mesafesini ayarlamak için söz başına tepe düzey; metin yok
            self.kayit(f"söz düzeyi: tepe {self._seg_tepe:.1f} dBFS, taban {self.vad.taban:.1f} dBFS, "
                       f"{max(0.0, an - self.soz_bas):.1f} sn ({self.mik_duyarlilik})")
        self.soz_bit = an
        self.akis_bitis = an + AKIS_KUYRUK_SN
        seg = self.segment

        def kesinle():
            s = self.stt
            if self.kesin_seg != seg and s is not None and not s.bitti:
                s.gonder(b"\0" * 3200, kesinle=True)
            self._sonra("kesin2", KESIN_BEKLE_SN, lambda: self._bosa_don() if self.durum.durum == "dinliyor"
                        and self.segment == seg and not self.birikim else None)
        self._sonra("kesin", KESINLE_SN, kesinle)
        if self.birikim:
            self._gonderimi_kur()
        self._bosta_kur()

    def _konusma_yanlis(self, an):
        self.akis_bitis = an + 0.3
        if self.durum.durum == "dinliyor" and not self.birikim:
            self._bosa_don()
        self._bosta_kur()

    def _dinleme_bekcisi(self):
        """"Siz: …" ekranının bekçisi: DINLEME_BOS_SN boyunca VAD susmuş, kesinleşme/gönderim beklenmiyor ve birikim yoksa
        hazır/uyku yüzüne dönülür. Bir şey sürüyorsa yeniden kurulur."""
        def denetle():
            if self.durum.durum != "dinliyor":
                return
            suruyor = (self.vad.konusuyor or self._aktarim
                       or any(a in self._zaman for a in ("kesin", "kesin2", "gonder")))
            if suruyor or self.birikim:
                self._sonra("dinleme_bos", DINLEME_BOS_SN, denetle)
                return
            self.kayit("dinleme ekranı boşta kaldı; temizlendi")
            self._bosa_don()
        self._sonra("dinleme_bos", DINLEME_BOS_SN, denetle)

    def _bosa_don(self):
        if self.birikim:
            self._gonderimi_kur()
            return
        if self.tur is None and self._sayfalama is None:
            self._gec(self.bos_durum(), **({"metin": self.hazir_metni()} if self.ben else {}))

    def _bosta_kur(self):
        def kapat():
            if not self.vad.konusuyor and not self.birikim and not self._aktarim:
                self._stt_kapat("sessizlik")
        self._sonra("bosta", float(self.ayar["stt_bosta_sn"]), kapat)

    def _stt_ac(self):
        s = self.stt
        if s is not None and not s.bitti:
            return s
        ref = {}

        def olay(o):
            if self.stt is ref.get("s"):
                self._stt_olay(o)

        def kapandi(neden):
            if self.stt is ref.get("s"):
                self.stt = None
                self.dinleme_bildir()
                if not neden.startswith(("kapatıldı", "kapandı (1000)", "sessizlik", "etkin değil")):
                    self.kayit(f"tanıma bağlantısı kapandı: {neden}")
        s = self.stt_fabrikasi(olay=olay, kapandi=kapandi)
        ref["s"] = s
        self.stt = s
        self.sayac["stt"] += 1
        self.dinleme_bildir()

        async def ac():
            try:
                jeton = await self.belirtec.al()
            except Exception as e:                  # noqa: BLE001
                self.sayac["belirtec_hata"] += 1
                kod = getattr(e, "kod", type(e).__name__)
                self.son_hata = f"belirteç: {kod}"
                self.kayit(f"konuşma tanıma belirteci alınamadı: {kod} ({getattr(e, 'neden', e)})")
                if self.stt is s:
                    await s.kapat("belirteç yok")
                    self.stt = None
                    self.dinleme_bildir()
                if self.durum.durum in ("dinliyor", "anliyor") and not self.birikim:
                    self._kisa_hata("Konuşma tanıma açılamadı")
                return
            if self.stt is s and not s.bitti:
                ok = await s.ac(jeton)
                if ok:
                    self.kayit(f"tanıma bağlantısı açıldı ({s.acilis_ms} ms)")
                self.belirtec.hazirla()
        self._gorev(ac(), "tanıma açılışı")
        return s

    def _stt_kapat(self, neden):
        s, self.stt = self.stt, None
        if s is not None:
            if neden in ("sessizlik", "takip penceresi bitti", "doğrulanmadı"):
                self.kayit(f"tanıma bağlantısı kapatıldı ({neden})")
            self._gorev(s.kapat(neden), "tanıma kapanışı")
            self.dinleme_bildir()

    def _stt_olay(self, o):
        if o[0] == "kismi":
            self._kismi(o[1])
        elif o[0] == "kesin":
            self._kesin(o[1])
        elif o[0] == "hata":
            self.sayac["stt_hata"] += 1
            self.son_hata = f"tanıma: {o[1]}"
            self.kayit(f"tanıma hatası: {o[1]} {o[2]}")
            self._stt_kapat("hata")
            if self.durum.durum in ("dinliyor", "anliyor"):
                self._bosa_don()

    def _yanit_metni(self):
        """Yerel kapının yankı denetimi için Maestro'nun o anki sözü: süren turun yanıtı, yoksa (sesi başka uçta hâlâ
        çalıyor olabilir) son SON_YANIT_SN içinde biten turun yanıtı."""
        if self.tur is not None:
            metin = self.tur.yanit[-600:]
        else:
            metin, an = self._son_yanit
            metin = metin[-600:] if self.saat() - an < SON_YANIT_SN else ""
        return metin

    def _kismi(self, t):
        if not t:
            return
        if not self.vad.konusuyor and self.durum.durum != "dinliyor":
            # Parça çözüldükten (hazır/anlıyor/konuşuyor) sonra gelen geç kısmi döküm yüzü
            # yeniden "Siz: …"ya çeviriyor ve geri dönüş zamanlayıcısı olmadığı için orada bırakıyordu. Geç döküm yok sayılır.
            return
        if (self.segment_calmada or self.calmada()) and not self.durduruldu:
            k = self.kapi.sinifla(t, self._yanit_metni())
            if k[0] in ("yalniz_dur", "kes"):
                self._yerel_durdur("dur_sozu")
            else:
                return                              # Maestro konuşuyor: sıradan söz ve yankı gösterilmez
        if self.ben:
            metin = ((self.birikim + " ") if self.birikim else "") + t
            if not self._hitapsiz_kabul() and not self._hitapli(metin):
                return                              # pencere dışı: yalnız hitapla başlayan söz gösterilir (konsol kuralı)
            self._gec("dinliyor", metin=metin)
            self._dinleme_bekcisi()

    def _kesin(self, t):
        self.kesin_seg = self.segment
        self._iptal("kesin")
        self._iptal("kesin2")
        t = (t or "").strip()
        if len(t) < 2:
            if self.durum.durum == "dinliyor":
                self._bosa_don()
            return
        if self.segment_calmada or self.calmada() or self.durduruldu:
            k = self.kapi.sinifla(t, self._yanit_metni())
            if k[0] == "kes":
                if not self.durduruldu:
                    self._yerel_durdur("dur_sozu")
                self._biriktir(k[1], "kes")
            elif k[0] == "yalniz_dur":
                if not self.durduruldu:
                    self._yerel_durdur("dur_sozu")
                self._bosa_don()
            else:
                self.sayac["red"] += 1
                self._bosa_don()
            return
        if not self._hitapsiz_kabul() and not self.birikim and not self._hitapli(t):
            # takip penceresi dışı: hitapsız söz ne gösterilir ne gönderilir (odadaki konuşma ekrana
            # yazılmasın). Hitapla başlamış birikime eklenen parça (bölünmüş söz) kabul edilir.
            # 0.7.0: yerel uyanıştan sonraki ilk söz de hitapla başlamalı (bulut teyidi; yanlış uyanma tur olmasın).
            if self._teyit:
                self._teyit_bozuldu(f"{len(t.split())} sözcük, hitap yok")
                return
            self.sayac["hitapsiz"] += 1
            self.kayit(f"hitapsız söz atıldı ({len(t.split())} sözcük; takip penceresi dışında yalnız "
                       "«Sensei, …» / «Maestro, …»)")
            self._bosa_don()
            return
        if self._teyit:
            self._teyit = False
            self.sayac["sozcuk_teyit"] += 1
            self.kayit("yerel uyanış bulutta doğrulandı (söz hitapla başlıyor)")
        self._biriktir(t, None)

    def _yerel_durdur(self, neden):
        self.durduruldu = True
        self.sayac["yerel_dur"] += 1
        b = self.baglanti
        if b is not None:
            self._gorev(b.kes(neden), "kes")
        kendi = self._calma_suruyor
        self._sesi_kes(neden)
        self.kayit(f"Maestro {'burada' if kendi else 'başka uçta'} konuşurken durdurma ({neden}): panele 'kes' gönderildi")

    def _biriktir(self, soz, kapi_karari):
        if not self.birikim:
            self.birikim_bas = self.soz_bas or self.saat()
        self.birikim = (self.birikim + " " + soz).strip() if self.birikim else soz
        if kapi_karari:
            self.birikim_kapi = kapi_karari
        self._gec("dinliyor", metin=self.birikim)
        self._dinleme_bekcisi()
        self._gonderimi_kur()

    def _gonderimi_kur(self):
        self._iptal("gonder")
        if self.vad.konusuyor or not self.birikim:
            return
        self._sonra("gonder", bekleme_sn(self.birikim), self._birikimi_gonder)

    def _birikimi_gonder(self):
        if self.vad.konusuyor or not self.birikim:
            return
        metin, kapi = self.birikim, self.birikim_kapi
        self.birikim, self.birikim_kapi = "", None
        an = self.saat()
        bas_ms = (an - self.birikim_bas) * 1000
        son_ms = (an - (self.soz_bit or an)) * 1000
        b = self.baglanti
        if not self.ben or b is None:
            self.son_hata = "söz gönderilemedi (etkin uç değil ya da bağlantı yok)"
            self._kisa_hata("Söz gönderilemedi")
            return
        if kapi != "kes" and not self._hitapsiz_kabul() and not self._hitapli(metin):
            self.sayac["hitapsiz"] += 1
            self.kayit(f"hitapsız söz atıldı ({len(metin.split())} sözcük; takip penceresi dışında yalnız "
                       "«Sensei, …» / «Maestro, …»)")
            self._bosa_don()
            return
        self.sayac["soz"] += 1
        self._teyit = self._sozcuk_aldi = False
        self._ses_parca = self._ses_soz_harf = self._ses_sozsuz = 0     # bu turun sesi (kapsam denetimi)
        self._ses_yanit = ""
        self._iptal("ses_bekle")
        self.tur = GevsekTur(self.ajan_id, metin)
        self.tur_bas = self.tur_son_olay = an
        self._gec("anliyor", metin=metin)
        self._olay("kullanici", metin)
        self.kayit(f"→ söz gönderiliyor ({len(metin.split())} sözcük{', kapı=' + kapi if kapi else ''})")
        self._gorev(self._soz_yolla(b, metin, bas_ms, son_ms, kapi), "söz gönderimi")
        self._sonra("yanki", YANKI_BEKLE_SN, self._yanki_gelmedi)

    async def _soz_yolla(self, b, metin, bas_ms, son_ms, kapi):
        try:
            await b.mik_soz(metin, bas_ms, son_ms, kapi)
        except (BaglantiHatasi, ValueError) as h:
            self.kayit(f"söz gönderilemedi: {h}")
            self._tur_birak("gonderilemedi")
            self._kisa_hata("Söz gönderilemedi")

    def _yanki_gelmedi(self):
        if self.tur is not None and not self.tur.bizim:
            self.kayit("söz panelde görünmedi; tur bırakıldı")
            self._tur_birak("yanki_yok")
            self._kisa_hata("Söz Maestro'ya ulaşmadı")

    # ================================================================ tur (kendi sözümüz)
    def _tur_eylemi(self, e):
        tur = e[0]
        iz = self.tur
        if tur == "tur_basladi":
            self._iptal("yanki")
            if not iz.kartlar and self.durum.durum not in ("dinliyor",):
                self._gec("dusunuyor", metin=iz.soz[-600:])
        elif tur == "dusunuyor":
            if not iz.kartlar and self.durum.durum in ("anliyor", "konusuyor"):
                self._gec("dusunuyor", metin=iz.yanit[-600:] or None)
        elif tur in ("yanit", "ara_soz"):
            if self.durum.durum == "dusunuyor" and self.saat() - self._son_altyazi >= 0.3:
                self._son_altyazi = self.saat()
                self.durum.guncelle(metin=e[1][-600:])
        elif tur == "onay":
            _, kimlik, konu = e
            self.kayit("← onay kartı (SENSEI onaylamaz; konsol/Slack/Ana PC)")
            self._olay("onay", konu)
            if self.durum.durum != "dinliyor":
                self._gec("onay", metin=konu)
        elif tur == "onay_kapandi":
            if iz.kartlar:
                self._gec("onay", metin=next(reversed(iz.kartlar.values())))
            elif iz.acik_tur and self.durum.durum == "onay":
                self._gec("dusunuyor", metin=iz.yanit[-600:] or None)
        elif tur == "sirada":
            if self.durum.durum == "anliyor":
                self.durum.guncelle(metin=f"Sırada… önümde {e[1]} iş var")
            self._sonra("yanki", YANKI_BEKLE_SN + 120.0 * e[1], self._yanki_gelmedi)
        elif tur == "soylendi":
            if self.durum.durum == "onay":
                self.durum.guncelle(ileti=e[2][:160])
            self._olay("maestro", e[2])
        elif tur == "karakter":
            if self.durum.durum not in ("uyku", "mik_yok", "hazir"):
                self.durum.guncelle(karakter=e[1])
        elif tur == "cift":
            if not e[1]:
                self.kayit("çift söz: tur başka cihazda; bırakılıyor")
                self._tur_birak("cift")
        elif tur == "reddedildi":
            self.kayit(f"panel sözü reddetti: {e[1]}")
            self._tur_birak("reddedildi")
            self._kisa_hata(e[1])
        elif tur == "panel_hatasi":
            self._olay("hata", e[1])
        elif tur == "tur_bitti":
            yanit = " ".join(iz.tum_yanit.split())
            self._son_yanit = (yanit, self.saat())
            if self.gunluk is not None:
                self.gunluk.yaz(tur="etkin_uc", sonuc="hata" if e[1] else "bitti", soz_uzunluk=len(iz.soz),
                                yanit_uzunluk=len(yanit), toplam_sn=round(self.saat() - (self.tur_bas or self.saat()), 2),
                                ses=self.ses_yeri(), kart=len(iz.kartlar))
            if yanit:
                self._olay("maestro", yanit[-300:])
            self.tur = None
            self._iptal("yanki")
            if self._susturuldu and not self._calma_suruyor:
                self._sustur_bitir_kur()            # tur bitti: sıradaki parça beklenmez, kuyruk payı sonra açılır
            self._ses_yanit = yanit
            if self._ses_parca > 0:
                # yanıt seslendirildi: altyazı sesle akıyor; bittiyse kapsam denetimi ve dinlemeye dönüş şimdi
                if self._sayfalama is None and not self._calma_suruyor:
                    self._sayfalama = self._gorev(self._ses_altyazi_dongusu(), "sesli yanıt altyazısı")
            elif yanit and self.durum.durum != "dinliyor":
                if self.ses_verebilir()[0]:
                    self._sonra("ses_bekle", SES_BEKLE_SN, lambda: self._ses_gelmedi(yanit))
                else:
                    self._sayfalama = self._gorev(self._yanit_goster(yanit), "yanıt gösterimi")
            elif self.durum.durum not in ("dinliyor",):
                if self.ben:
                    self.takip_ac("yanit")
                self._gec(self.bos_durum(), **({"metin": self.hazir_metni()} if self.ben else {}))
        elif tur in ("ses", "yabanci_ses"):
            pass                                    # 0.7.0: ses olay_isle'de doğrudan çalma kuyruğuna gider

    def _tur_birak(self, neden):
        self.tur = None
        self._iptal("yanki")
        if self.durum.durum in ("anliyor", "dusunuyor", "onay"):
            self._gec(self.bos_durum(), **({"metin": self.hazir_metni()} if self.ben else {}))

    async def _yanit_goster(self, yanit, karakter=None):
        """Yanıtın tamamı altyazı olarak sayfa sayfa (sesi başka yerde ya da hiçbir yerde çalıyor). Sayfa okunabilir sürede
        kalır (sayfa_suresi); ekrana dokunmak ("ileri") sonraki sayfaya geçirir, son sayfada kapatır."""
        sayfalar = sayfala(yanit)
        self.kayit(f"yanıt ekranda: {len(sayfalar)} sayfa, {len(yanit)} harf")
        try:
            if not await self._sayfalari_goster(sayfalar, karakter):
                return
            if self.ben:
                self.takip_ac("yanit")                   # yanıttan sonra seslenmeden devam edilebilir
            if self.durum.durum == "konusuyor":
                self._gec(self.bos_durum(), **({"metin": self.hazir_metni()} if self.ben else {}))
        finally:
            self._sayfalama = None
            self._ileri = None

    async def _sayfalari_goster(self, sayfalar, karakter=None):
        """Sayfalar okunabilir sürede (sayfa_suresi); dokunuş ("ileri") sonrakine geçirir. False: kullanıcı konuştu."""
        for i, sayfa in enumerate(sayfalar):
            if self.durum.durum == "dinliyor":
                return False
            self._gec("konusuyor", metin=sayfa, **({"karakter": karakter} if karakter else {}))
            self._ileri = asyncio.Event()
            try:
                await asyncio.wait_for(self._ileri.wait(), sayfa_suresi(sayfa, i == len(sayfalar) - 1))
            except asyncio.TimeoutError:
                pass
        return True

    # ================================================================ 0.7.0 ses verme: çalma yolu ve altyazı
    def _cikis_aygiti(self):
        """Çıkış aygıtı (ALSA adı) ya da None; CIKIS_ONBELLEK_SN önbellekli (adaptör takılınca yeniden başlatmadan
        ona geçilir). Değişince günlüğe bir satır."""
        a, an = self._cikis
        simdi = self.saat()
        if simdi - an >= CIKIS_ONBELLEK_SN:
            try:
                a = self.hoparlor_bulucu()
            except Exception:                       # noqa: BLE001
                a = None
            self._cikis = (a, simdi)
            self.ses_ozet["aygit"] = a
            if a != self._cikis_bildirilen:
                self._cikis_bildirilen = a
                self.kayit(f"ses çıkışı: {a}" if a else
                           "ses çıkışı yok (HDMI dışı çalma aygıtı yok): ses parçaları sessizce atlanır, yüz ve altyazı sürer")
        return a

    def _ses_geldi(self, o):
        """Panelden ses parçası: çözmeye hemen başlanır, sıraya girer (çalma döngüsü)."""
        if not self.ayar["hoparlor_ac"] or self._ses_kuyruk is None:
            return
        self.ses_ozet["parca"] += 1
        self._ses_parca += 1
        self._iptal("ses_bekle")
        self._calma_suruyor = True
        self._ses_kuyruk.put_nowait((o, asyncio.ensure_future(self.cozucu(bytes(o["veri"])))))

    async def _calma_dongusu(self):
        while True:
            o, gorev = await self._ses_kuyruk.get()
            self._calma_suruyor = True
            try:
                await self._parca_cal(o, gorev)
            except asyncio.CancelledError:
                raise
            except Exception as e:                  # noqa: BLE001 — tek parçanın hatası çalmayı durdurmasın
                self.ses_ozet["son_hata"] = f"{type(e).__name__}: {e}"[:160]
                self.kayit(f"! ses parçası çalınamadı: {self.ses_ozet['son_hata']}")
            finally:
                if self._ses_kuyruk.empty():
                    self._calma_suruyor = False
                    self._sustur_bitir_kur()

    # ---------------------------------------------------------------- 0.7.1 çalarken mikrofon susturma
    def _mik_sustur(self, sure_sn=0.0):
        """Kendi sesimiz çıkış aygıtından GERÇEKTEN çalmaya başladı: kareler hiçbir yere gitmez; tanıma bağlantısı kapanır, yarım konuşma ve yerel
        uyanış bırakılır. Parça aralarında açılıp kapanmaz (tek kapalı aralık)."""
        self._iptal("sustur_bitir")
        self._ses_kesildi = False
        self._sonra("sustur_azami", float(sure_sn) + SUSTUR_AZAMI_EK_SN, lambda: self._mik_ac(zorla=True))
        if self._susturuldu:
            return
        self._susturuldu = True
        self.sayac["mik_susturma"] += 1
        if self.vad.konusuyor:
            self._konusma_bitti(self.saat())
        self.vad.sifirla()
        if self.sozcuk is not None:
            self.sozcuk.sifirla()
        if self.alkis is not None:
            self.alkis.sifirla()
        self.on_tampon.clear()
        self._bekleyen_vazgec("kendi sesim çalıyor")
        self._aktarim = False
        self._stt_kapat("kendi sesim çalıyor")
        self.kayit("kendi sesim çalıyor: mikrofon dinlemiyor")
        self.dinleme_bildir()

    def konusuyor_mu(self):
        """SENSEI konuşuyor mu (ses çalıyor ya da yanıt altyazısı gösteriliyor): dokunuş sustur + dinle olur."""
        return self._calma_suruyor or self._susturuldu or self._sayfalama is not None or self.durum.durum == "konusuyor"

    async def _sustur_dinle(self, neden="dokunma"):
        """Konuşmayı (sesi ve altyazıyı) keser ve HEMEN dinlemeye geçer: mikrofon açılır (kuyruk payı beklenmez), etkin uçsa
        takip penceresi başlar ve yüz "dinliyorum"a döner; değilse dinleme istenir (güçlü)."""
        self.sayac["dokunma_kes"] += 1
        if self._calma_suruyor or self.tur is not None:
            self._yerel_durdur(neden)               # panele "kes" + kendi sesimiz (sıradakiler atılır)
        else:
            self._sesi_kes(neden)
        if self._sayfalama is not None:
            self._sayfalama.cancel()
            self._sayfalama = None
        self._altyazi.clear()
        self._calma_suruyor = False
        self._sanal_bitis = -math.inf
        self.durduruldu = False
        if self._susturuldu:
            self._mik_ac(zorla=True, sessiz=True)
        self._iptal("ses_bekle")
        self.kayit(f"dokunuşla susturuldu ({neden}); dinliyorum")
        if self.ben:
            self.takip_ac("dokunma")
            self._gec("hazir", metin=self.hazir_metni())
            self.dinleme_bildir()
            return {"tamam": True, "sonuc": "susturuldu; dinliyorum"}
        self._gec(self.bos_durum())
        if self.baglanti is not None and self.panel_bagli:
            d, dn = self.dinleyebilir()
            if d:
                await self.baglanti.uc("al", neden=neden, guclu=True, dinleyebilir=True)
                return {"tamam": True, "sonuc": "susturuldu; dinleme istendi"}
        return {"tamam": True, "sonuc": "susturuldu"}

    def _sustur_bitir_kur(self):
        """Çalma kuyruğu boşaldı (ya da ses kesildi): tur sürüyorsa ve ses kesilmediyse sıradaki parça ARA_BEKLE_SN
        beklenir; sonra kuyruk payı (calma_kuyruk_ms) ve mikrofon açılır."""
        if not self._susturuldu:
            return
        bekle = ARA_BEKLE_SN if (self.tur is not None and not self._ses_kesildi) else 0.0
        self._sonra("sustur_bitir", bekle + int(self.ayar["calma_kuyruk_ms"]) / 1000.0, self._mik_ac)

    def _mik_ac(self, zorla=False, sessiz=False):
        """Kendi sesimiz bitti (kuyruk payı geçti): mikrofon kaldığı kipte yeniden dinler; takip penceresi açıksa çalmanın
        bitişinden itibaren sayılır."""
        if not self._susturuldu:
            return
        if self._calma_suruyor and not zorla:
            return                                  # yeni parça çalıyor: bitince yeniden kurulur
        if zorla and not sessiz:
            self.kayit("! mikrofon susturması azami süreyi aştı; mikrofon açılıyor")
        self._iptal("sustur_bitir")
        self._iptal("sustur_azami")
        self._susturuldu = False
        self._ses_kesildi = False
        self.vad.sifirla()
        if self.sozcuk is not None:
            self.sozcuk.sifirla()
        if self.alkis is not None:
            self.alkis.sifirla()
        self.on_tampon.clear()
        if self.ben:
            self.takip_ac("ses_bitti")          # takip penceresi çalmanın bitişinden sayılır
        self.kayit("kendi sesim bitti: mikrofon yeniden dinliyor")
        self.dinleme_bildir()

    async def _parca_cal(self, o, gorev):
        kes = self._kes_olay = asyncio.Event()      # çözülürken de kesilebilsin
        try:
            ses = await gorev
        except asyncio.CancelledError:
            if not gorev.cancelled():
                raise
            return                                  # kesildi
        if kes.is_set():
            return
        if ses.hata:
            self.ses_ozet["cozulemeyen"] += 1
            self.ses_ozet["son_hata"] = ses.hata[:160]
            if self.ses_ozet["cozulemeyen"] <= 3:
                self.kayit(f"ses çözülemedi: {ses.hata[:120]}")
        soz = " ".join(str(o.get("soz") or "").split())
        karakter = o.get("karakter") if o.get("karakter") in ("maestro", "sensei") else None
        bas_kutu = []

        def basladi(bas):
            if bas_kutu:
                return
            bas_kutu.append(bas)
            self._tts_bildir("basladi", bas)
            self._ses_basladi(ses, bas, soz, karakter)
        aygit = self._cikis_aygiti() if ses.pcm else None
        calindi = False
        if aygit:
            c = self._calici = self.calici_fabrikasi(aygit)

            def gercek_basladi(bas):
                self._mik_sustur(ses.sure_sn)       # 0.7.1: ses gerçekten çıkıyor: mikrofon dinlemez
                basladi(bas)
            try:
                await c.cal(ses, gercek_basladi, etiket=o.get("masa") or "yanit")
                calindi = True
                self.ses_ozet["calinan"] += 1
            except SesUcuHatasi as h:
                self.ses_ozet["son_hata"] = str(h)[:160]
                self.kayit(f"ses çalınamadı ({aygit}): {str(h)[:120]}")
                self._cikis = (None, -math.inf)     # bir sonraki parçada aygıt yeniden aranır
            finally:
                self._calici = None
        if not calindi and not kes.is_set():
            # aygıt yok (ya da çalınamadı): ses sessizce atlanır; yüzün dalgası ve altyazı sesin süresince akar
            if not aygit:
                self.ses_ozet["sessiz_atlanan"] += 1
            if not bas_kutu:
                basladi(self.saat())
            kalan = bas_kutu[0] + ses.sure_sn - self.saat()
            if kalan > 0:
                try:
                    await asyncio.wait_for(kes.wait(), kalan)
                except asyncio.TimeoutError:
                    pass
            if not kes.is_set():
                self._sanal_bitis = max(self._sanal_bitis, self.saat() + SANAL_KUYRUK_SN)
        if bas_kutu:
            self._tts_bildir("bitti", self.saat())

    def _ses_basladi(self, ses, bas, soz, karakter):
        """Parça çalmaya başladı: takip penceresi (0.7.1: gerçek çalmada mikrofon susturulur, pencere çalmanın bitişinden
        sayılır), yüzün dalgası (sesin zarfı), altyazı sayfaları (parçanın metni; en az okuma süresi, ses uzunsa sesin
        sonuna dek)."""
        if self.ben:
            self.takip_ac("ses")
        if self.durum.durum not in ("dinliyor", "onay"):
            self._gec("konusuyor", zarf=list(ses.zarf[:ZARF_PARCA]), bas=round(bas, 3),
                      **({"karakter": karakter} if karakter else {}))
            if len(ses.zarf) > ZARF_PARCA:
                self._gorev(self._zarf_parcalari(ses.zarf, bas), "ses zarfı")
        if soz and self._sayfalama is not None and not self._altyazi_sesli:
            self._ses_soz_harf += len(soz)          # yanıt zaten yazıyla gösteriliyor (ses geç geldi): altyazı eklenmez
        elif soz:
            self._ses_soz_harf += len(soz)
            sayfalar = _parcala(soz)
            toplam = sum(len(p) for p in sayfalar) or 1
            birikim = 0
            for p in sayfalar:
                birikim += len(p)
                self._altyazi.append({"metin": p, "bitis": bas + ses.sure_sn * birikim / toplam, "karakter": karakter})
        else:
            self._ses_sozsuz += 1
        if self._sayfalama is None:
            self._sayfalama = self._gorev(self._ses_altyazi_dongusu(), "sesli yanıt altyazısı")

    async def _zarf_parcalari(self, zarf, bas):
        for i in range(ZARF_PARCA, len(zarf), ZARF_PARCA):
            await asyncio.sleep(max(0.0, bas + i * ZARF_ADIM - 0.05 - self.saat()))
            if self.durum.durum == "konusuyor":
                self.durum.guncelle(zarf=list(zarf[i:i + ZARF_PARCA]), bas=round(bas + i * ZARF_ADIM, 3))

    async def _ses_altyazi_dongusu(self):
        """Seslendirilen parçaların altyazısı: sayfa en az okuma süresi kadar, ses daha uzunsa sesin sonuna dek kalır
        (altyazı sesin gerisinde kalabilir, sesi beklemez). Ses bitip tur da bittiyse kapsam denetimi: seslendirilen
        metin yanıtın tamamını kapsamıyorsa yanıt yazıyla da gösterilir (her yanıt okunabilir kalsın)."""
        self._altyazi_sesli = True
        try:
            while True:
                if self._altyazi:
                    p = self._altyazi.popleft()
                    if self.durum.durum == "dinliyor":
                        self._altyazi.clear()
                        return
                    son = not self._altyazi and not self._calma_suruyor and self.tur is None
                    if self.durum.durum != "onay":
                        self._gec("konusuyor", metin=p["metin"], **({"karakter": p["karakter"]} if p["karakter"] else {}))
                    self._ileri = asyncio.Event()
                    try:
                        await asyncio.wait_for(self._ileri.wait(),
                                               max(sayfa_suresi(p["metin"], son), p["bitis"] - self.saat()))
                    except asyncio.TimeoutError:
                        pass
                    continue
                if self._calma_suruyor:
                    await asyncio.sleep(0.1)
                    continue
                break
            if self.tur is not None:                # tur sürüyor (ara söz seslendirildi): düşünüyor yüzüne dönülür
                if self.durum.durum == "konusuyor" and not self.tur.kartlar:
                    self._gec("dusunuyor", metin=self.tur.yanit[-600:] or None)
                return
            yanit = self._ses_yanit
            if yanit and (self._ses_sozsuz > 0 or self._ses_soz_harf < SES_KAPSAM_ORAN * len(yanit)):
                self.kayit(f"seslendirilen metin yanıtı kapsamıyor ({self._ses_soz_harf}/{len(yanit)} harf, "
                           f"{self._ses_sozsuz} metinsiz parça); yanıt yazıyla da gösteriliyor")
                if not await self._sayfalari_goster(sayfala(yanit)):
                    return
            self._ses_yanit = ""
            if self.ben:
                self.takip_ac("yanit")
            if self.durum.durum in ("konusuyor", "dusunuyor"):
                self._gec(self.bos_durum(), **({"metin": self.hazir_metni()} if self.ben else {}))
        finally:
            self._sayfalama = None
            self._ileri = None
            self._altyazi_sesli = False

    def _ses_gelmedi(self, yanit):
        """Tur bitti, SES_BEKLE_SN içinde ses gelmedi: yanıt yazıyla sayfa sayfa (0.6 davranışı)."""
        if self._ses_parca or self._sayfalama is not None or self.tur is not None or self.durum.durum == "dinliyor":
            return
        self.kayit("yanıtın sesi gelmedi; yanıt yazıyla gösteriliyor")
        self._sayfalama = self._gorev(self._yanit_goster(yanit), "yanıt gösterimi")

    def _sesi_kes(self, neden):
        """Kendi sesimizi durdur: sıradaki parçalar atılır, çalan kesilir, sesli altyazı kapanır."""
        vardi = self._calma_suruyor
        q = self._ses_kuyruk
        if q is not None:
            while not q.empty():
                _, g = q.get_nowait()
                g.cancel()
        if self._kes_olay is not None:
            self._kes_olay.set()
        c = self._calici
        if c is not None:
            self._gorev(c.kes(), "çalmayı kes")
        if vardi:
            self.ses_ozet["kesilen"] += 1
            self._altyazi.clear()
            if self._sayfalama is not None:
                self._sayfalama.cancel()
            self.kayit(f"kendi sesim kesildi ({neden})")
        if self._susturuldu:
            self._ses_kesildi = True
            self._sustur_bitir_kur()                # kesildi: kuyruk payı sonra mikrofon açılır

    def _tts_bildir(self, olay, an):
        """Panele çalma başı/sonu (masa_tts: başka uçların yerel kapısı; konsolun ve televizyonun yaptığı gibi)."""
        b = self.baglanti
        if b is None or not b.acik:
            return

        async def yolla():
            try:
                await b.tts_bildir(olay, an * 1000)
            except BaglantiHatasi:
                pass
        self._gorev(yolla(), "masa_tts")

    # ================================================================ sınama: tanıma bağlantısı (bir kez)
    async def stt_dene(self, sure=2.0):
        """Konuşma algılanmış gibi BİR KEZ: belirteç (panelden; yalnız etkin uçken), ElevenLabs bağlantısı, mikrofonun
        gerçek sesi en çok 3 sn, kesinleştirme, kapanış. Tanınan söz panele gitmez; yalnız uzunluğu döner."""
        sure = max(0.5, min(3.0, float(sure)))
        if not self.ben:
            return {"tamam": False, "hata": "SENSEI etkin uç değil (önce: python3 -m sensei.ses.komut al)"}
        if self.sinama is not None:
            return {"tamam": False, "hata": "başka bir sınama sürüyor"}
        self.sinama = []                            # olağan zincir (VAD → tanıma) sınama boyunca durur
        self.birikim, self.birikim_kapi = "", None
        self._stt_kapat("sınama")                   # ortam sesiyle açılmış olağan tanıma bağlantısı varsa kapanır
        r = {"tamam": False, "sure_sn": sure}
        t0 = self.saat()
        try:
            jeton = await self.belirtec.al()            # önceden alınmış belirteç varsa o (fazladan istek yok)
            r["belirtec"], r["belirtec_ms"] = True, round((self.saat() - t0) * 1000)
        except (BaglantiHatasi, OSError) as h:
            self.sinama = None
            r.update(belirtec=False, hata=f"belirteç alınamadı: {getattr(h, 'kod', '')} {getattr(h, 'neden', h)}")
            return r
        kesin = []
        s = self.stt_fabrikasi(olay=lambda o: kesin.append(o[1]) if o[0] == "kesin" else None)
        self.sinama = []
        self._mik_olay.set()
        self.dinleme_bildir()
        try:
            ok = await s.ac(jeton)
            r["baglandi"], r["acilis_ms"] = ok, s.acilis_ms
            if ok:
                self.kayit(f"sınama: tanıma bağlantısı açıldı ({s.acilis_ms} ms); {sure} sn ses gidiyor")
                son = self.saat() + sure
                while self.saat() < son:
                    kareler, self.sinama = self.sinama, []
                    for k in kareler:
                        s.gonder(k)
                    await asyncio.sleep(0.05)
                s.gonder(b"\0" * 3200, kesinle=True)
                await asyncio.sleep(2.5)
        finally:
            self.sinama = None
            await s.kapat("sınama bitti")
            self.dinleme_bildir()
        r.update(s.ozet())
        r["kesin_metin_uzunluk"] = len(" ".join(kesin))
        r["tamam"] = bool(r.get("baglandi")) and s.gonderilen_bayt > 0
        self.kayit(f"sınama bitti: bağlandı={r.get('baglandi')} gönderilen={s.gonderilen_bayt} bayt "
                   f"alınan={s.alinan}")
        return r

    # ================================================================ ekran döngüsü
    async def ekran_dongusu(self):
        son_yuz = self.saat()
        while not self._dur.is_set():
            await self._bekle(ZARF_GONDER_SN)
            if self.durum.durum in ("hazir", "dinliyor") and self._zarf:
                z, self._zarf = self._zarf[-6:], []
                dolu = any(v > 0.04 for v in z)
                if dolu or self._zarf_dolu:
                    self.durum.guncelle(zarf=z, bas=round(self.saat(), 3))
                self._zarf_dolu = dolu
            self.dinleme_bildir()
            self.durum.uyanik_tut()
            if self.yerel_ayar:
                self._sozcuk_ozet_yaz()
            if self.saat() - son_yuz >= YUZ_DENETLE_SN and self.surucu is not None:
                son_yuz = self.saat()
                beklenen = {"hazir": "dinliyor", "uyku": "uyku"}.get(self.durum.durum)
                if beklenen is not None and self.tur is None and self._sayfalama is None:
                    gercek = await asyncio.to_thread(self.surucu.ekran_durumu)
                    if gercek is not None and gercek != beklenen and gercek in ("uyku", "dinliyor"):
                        self.kayit(f"ekranın yüzü {gercek}, beklenen {beklenen}: yeniden kuruldu")
                        self.surucu.yuz(durum=beklenen, **({"metin": self.hazir_metni()} if beklenen == "dinliyor"
                                                          else {}))

    # ================================================================ servis
    async def calistir(self):
        """Servis: panel bağlantısı, mikrofon, ekran ve yerel soket. dur() ile biter."""
        if self.surucu is not None:
            self.surucu.yuz()
        sunucu = None
        try:
            from .komut import sunucu_ac
            sunucu = await sunucu_ac(self.istek, self.soket_yolu, self.kayit)
        except (OSError, AttributeError, NotImplementedError) as e:     # AttributeError: Unix soketsiz sistem (sınama)
            self.kayit(f"ses soketi açılamadı ({self.soket_yolu}): {e}; ekrandan dinleme isteği alınamaz")
        s, sn = self.ses_verebilir()
        if self.yerel_ayar:
            try:
                kapi, neden = self.sozcuk_kapi_fabrikasi()
                self.sozcuk = SozcukDinleyici(kapi, saat=self.saat)
                self.yerel["vad"], self.yerel["vad_neden"] = kapi.ad, neden
                self.isci = self.isci_fabrikasi()
            except Exception as e:                  # noqa: BLE001 — yerel sözcük kurulamazsa istemci yine çalışır
                self.sozcuk = self.isci = None
                self.yerel["durum"], self.yerel["neden"] = "hata", f"{type(e).__name__}: {e}"[:160]
                self.kayit(f"! yerel sözcük kurulamadı: {self.yerel['neden']}; dokunma ve alkış sürer")
        self.kayit(f"etkin uç istemcisi: mikrofon={self.mikrofon_bulucu() or 'yok'} ses_verebilir={'evet' if s else 'hayır (' + sn + ')'} "
                   f"alkış={'açık' if self.alkis is not None else 'kapalı'} yerel_sözcük="
                   + (f"açık (VAD {self.yerel['vad']}" + (f"; Silero yok: {self.yerel['vad_neden']}"
                                                          if self.yerel["vad_neden"] else "") + ")"
                      if self.sozcuk is not None else ("kapalı (ayar)" if not self.yerel_ayar else "kurulamadı")))
        self._ses_kuyruk = asyncio.Queue()
        if self.ayar["hoparlor_ac"]:
            self._cikis_aygiti()                    # açılışta bir kez: "ses çıkışı: …" ya da "yok" bilgisi
        gorevler = [asyncio.ensure_future(self.panel_dongusu()), asyncio.ensure_future(self.mikrofon_dongusu()),
                    asyncio.ensure_future(self.ekran_dongusu()), asyncio.ensure_future(self._calma_dongusu())]
        if self.isci is not None:
            gorevler.append(asyncio.ensure_future(self._isci_dongusu()))
        try:
            await self._dur.wait()
        finally:
            self._sesi_kes("kapanış")
            for g in gorevler:
                g.cancel()
            for g in gorevler:
                try:
                    await g
                except (asyncio.CancelledError, Exception):     # noqa: BLE001
                    pass
            if self.isci is not None:
                try:
                    await self.isci.kapat()
                except Exception:                   # noqa: BLE001
                    pass
            self._stt_kapat("kapatıldı")
            if sunucu is not None:
                sunucu.close()
                try:
                    os.unlink(self.soket_yolu)
                except OSError:
                    pass
            if self.surucu is not None:
                self.surucu.dinleme(mik="kapali", uc="yok", yer="", tur="", ses="", **{"not": ""})

    def dur(self):
        self._dur.set()

    def ozet(self):
        """Durum özeti (söz metni yok)."""
        s, sn = self.ses_verebilir()
        d, dn = self.dinleyebilir()
        return {"panel_bagli": self.panel_bagli, "etkin": dict(self.etkin), "ben": self.ben, "ses_ucu": self.ses_hedef,
                "dinleyebilir": d, "dinleyebilir_neden": dn, "ses_verebilir": s, "ses_neden": sn,
                "mik": dict(self.mik, gosterge=self.mik_gostergesi(), taban_db=round(self.vad.taban, 1),
                            duyarlilik=self.mik_duyarlilik, kazanc=MIK_DUYARLILIK.get(self.mik_duyarlilik),
                            kazanc_hata=self._kazanc_hata, kapatildi=self.mik_kapatildi,
                            son_db=round(self.mik["son_db"], 1), tepe_db=round(self.mik["tepe_db"], 1),
                            ornek_sn=round(self.mik["kare"] * 512 / max(0.001, self.saat() - self.mik["bas"]))
                            if self.mik["bas"] and self.mik["durum"] == "acik" else None),
                "alkis": self.alkis_acik() if self.alkis is not None else False,
                "tanima": self.stt.ozet() if self.stt is not None else None,
                "kapi_kapali": self.calmada(), "yuz": self.durum.durum, "tur": self.tur is not None,
                "takip_kalan_sn": round(max(0.0, self.takip_bitis - self.saat()), 1) if self.ben else None,
                "sozcuk": self.sozcuk_ozet(),
                "ses": dict(self.ses_ozet, caliyor=self._calma_suruyor, mik_susturuldu=self._susturuldu,
                            sirada=self._ses_kuyruk.qsize() if self._ses_kuyruk is not None else 0,
                            aygit=self._cikis[0]),
                "sayac": dict(self.sayac), "son_hata": self.son_hata, "son_red": self.son_red}
