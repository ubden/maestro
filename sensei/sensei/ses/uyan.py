"""Uyandırma hattı: mikrofon kareleri → (a) çift alkış, (b) VAD kapısı → sözcük doğrulayıcı → `uyandi`.

  kaynak (ses ucu, 16 kHz mono s16le, 512 örneklik kareler = 32 ms)
    ├─ AlkisAlgilayici (sensei/ses/alkis.py; Go algılayıcısının karşılığı) ─────────────── Uyanis("alkis")
    └─ VAD kapısı (SileroVAD: onnxruntime + silero_vad.onnx varsa; yoksa EnerjiVAD)
         └─ konuşma parçası (en çok 1,8 sn, 0,3 sn ön tampon) → SozcukDogrulayici
              (WhisperDogrulayici: whisper.cpp `whisper-cli` + ggml-tiny.bin; bulanık eşleme
               sensei | sensey | sensi | sen sey | senseyi …) ────────────────────────────── Uyanis("sozcuk")

Doğrulayıcı yoksa (ikili ya da model yok) hat çalışmayı REDDETMEZ: yalnız çift alkışla uyanır, bunu bir kez
günlüğe ve ekrana (Maestro sayfasına olay) yazar. Model/ikili İNDİRİLMEZ (BENIOKU "Kurulum").
Doğrulama ayrı süreçte (whisper-cli) ve sırayla çalışır; bu sırada kareler okunmaya ve alkış dinlenmeye devam eder.
Televizyon kipi (ayar tv_kipi / ayarla_tv()): VAD eşiği tv_esik_db yükselir, alkış hassasiyeti 2 düşer, "sensei"
yalnız sözün İLK sözcüğüyse kabul edilir (dizilerde geçen "sensei" uyandırmasın).
Yanlış uyanma sayacı (günlük, bellekte; yerel gece yarısı sıfırlanır): uyanıştan sonraki dinleme penceresinde hiç
konuşma gelmezse istemci yanlis_isaretle() çağırır. Sayaçlar ozet() ile; ses servisi ekrana `ses-durum` ile yollar
(`python3 -m sensei.denetim durum` → "ses").
"""

import asyncio
import dataclasses
import math
import os
import re
import shutil
import subprocess
import tempfile
import time
import wave
from collections import deque
from dataclasses import dataclass, field

import numpy as np

from .alkis import AlkisAlgilayici, varsayilan_ayar
from .istemci import Uyandirici
from .uc import KARE_BAYT, YAKALAMA_HIZI

ON_TAMPON_SN = 0.3
EN_UZUN_PARCA_SN = 1.8          # Maestro'nun uyan.py'si gibi: yalnız baştaki 1,8 sn incelenir
EN_KISA_PARCA_SN = 0.25
DOGRULAMA_ARA_SN = 1.0          # iki doğrulama arası en az (işlemciyi korur)
DOGRULAMA_ZAMAN_ASIMI_SN = 8.0
_ASCII = str.maketrans("çğıöşüâîû", "cgiosuaiu")
# tam eşleşme: s/z + e/a + n + s + (e/a + y/i [+ ı/i/e] | i | e/a [+y])  → sensei, sensey, senseyi, sensi, sensay, zensei
_SENSEI = re.compile(r"[sz][ae]n{1,2}s{1,2}(?:[ae][iy]{1,2}[iıe]?|[iı]|[ae]y?)")


def varsayilan_model_yollari():
    ev = os.path.expanduser("~")
    return (os.path.join(ev, ".local", "share", "sensei", "modeller", "ggml-tiny.bin"),
            os.path.join(ev, ".local", "share", "pywhispercpp", "models", "ggml-tiny.bin"))


def sozcuk_eslesir(metin, yalniz_ilk=False):
    """whisper metni "sensei" hitabıyla mı başlıyor (bulanık). İlk üç sözcüğe bakılır; "sen sey" gibi bölünmüşse ilk
    iki sözcük birleştirilir. yalniz_ilk: yalnız ilk sözcük (TV kipi)."""
    sade = re.sub(r"[^a-z0-9ıi\s]", " ", str(metin or "").replace("İ", "i").replace("I", "ı").lower()
                  .translate(_ASCII))
    sozcukler = sade.split()[:3]
    adaylar = []
    for i, s in enumerate(sozcukler[:1] if yalniz_ilk else sozcukler):
        adaylar.append(s)
        if i + 1 < len(sozcukler) and s in ("sen", "san", "sem", "zen"):
            adaylar.append(s + sozcukler[i + 1])
    return any(_SENSEI.fullmatch(a) for a in adaylar)


def kare_dbfs(x):
    e = float(np.mean(x * x)) if len(x) else 0.0
    return 10 * math.log10(e) if e > 1e-12 else -120.0


# ------------------------------------------------------------------ VAD

class EnerjiVAD:
    """Basit enerji VAD'i: uyarlanır gürültü tabanı (aşağı hızlı, yukarı yavaş); kare, tabanın esik_db üstündeyse
    konuşma. en_az_kare ardışık konuşma karesiyle "basladi", bitis_kare sessiz kareyle "bitti"."""

    ad = "enerji"

    def __init__(self, esik_db=12.0, en_az_kare=3, bitis_kare=10, mutlak_min_dbfs=-55.0):
        self.esik_db = esik_db
        self.en_az_kare, self.bitis_kare = en_az_kare, bitis_kare
        self.mutlak_min_dbfs = mutlak_min_dbfs
        self.taban = None
        self._ust = 0
        self._sessiz = 0
        self.konusuyor = False

    def _konusma_mi(self, x):
        db = kare_dbfs(x)
        if self.taban is None:
            self.taban = db
        konusma = db >= self.taban + self.esik_db and db >= self.mutlak_min_dbfs
        if not konusma:                       # taban yalnız sessiz karelerde uyarlanır
            d = db - self.taban
            self.taban += (0.3 if d < 0 else 0.02) * d
        return konusma

    def kare(self, x):
        """→ "basladi" | "suruyor" | "bitti" | None"""
        k = self._konusma_mi(x)
        if not self.konusuyor:
            self._ust = self._ust + 1 if k else 0
            if self._ust >= self.en_az_kare:
                self.konusuyor, self._sessiz = True, 0
                return "basladi"
            return None
        self._sessiz = 0 if k else self._sessiz + 1
        if self._sessiz >= self.bitis_kare:
            self.konusuyor, self._ust = False, 0
            return "bitti"
        return "suruyor"


class VadYok(Exception):
    pass


class SileroVAD(EnerjiVAD):
    """Silero VAD v5 (ONNX; 512 örneklik 16 kHz kareler). onnxruntime (apt: python3-onnxruntime) ve model dosyası
    gerekir; yoksa VadYok. Eski kipte cihazda DENENMEDİ."""

    ad = "silero"

    def __init__(self, model_yolu, esik=0.5, en_az_kare=3, bitis_kare=10):
        super().__init__(en_az_kare=en_az_kare, bitis_kare=bitis_kare)
        if not model_yolu or not os.path.exists(model_yolu):
            raise VadYok(f"Silero modeli yok ({model_yolu})")
        try:
            import onnxruntime as ort
        except ImportError:
            raise VadYok("onnxruntime yok (apt install python3-onnxruntime)") from None
        sec = ort.SessionOptions()
        sec.intra_op_num_threads = sec.inter_op_num_threads = 1
        self.oturum = ort.InferenceSession(model_yolu, sess_options=sec, providers=["CPUExecutionProvider"])
        self.esik = esik
        self._durum = np.zeros((2, 1, 128), dtype=np.float32)
        self._baglam = np.zeros((1, 64), dtype=np.float32)
        self._sr = np.array(YAKALAMA_HIZI, dtype=np.int64)

    def olasilik(self, x):
        girdi = np.concatenate([self._baglam, x.astype(np.float32).reshape(1, -1)], axis=1)
        cikti, self._durum = self.oturum.run(None, {"input": girdi, "state": self._durum, "sr": self._sr})
        self._baglam = girdi[:, -64:]
        return float(cikti[0][0])

    def _konusma_mi(self, x):
        return self.olasilik(x) >= self.esik


# ------------------------------------------------------------------ sözcük doğrulayıcı

class SozcukDogrulayici:
    """Arayüz: hazir (bool), neden (hazır değilse), async dogrula(pcm s16le) → (eşleşti mi, tanınan metin)."""

    hazir = False
    neden = "doğrulayıcı yok"

    async def dogrula(self, pcm, yalniz_ilk=False):
        raise NotImplementedError


_PYWHISPERCPP = (
    "import sys\n"
    "from pywhispercpp.model import Model\n"
    "m = Model(sys.argv[1], n_threads=int(sys.argv[3]), print_realtime=False, print_progress=False,"
    " redirect_whispercpp_logs_to=None)\n"
    "p = m.transcribe(sys.argv[2], language='tr', single_segment=True, no_context=True, suppress_blank=True,"
    " temperature=0.0, audio_ctx=256, max_tokens=12)\n"
    "print(' '.join(x.text for x in p))\n")


class WhisperDogrulayici(SozcukDogrulayici):
    """whisper.cpp ile kısa parçayı tanır, sozcuk_eslesir ile bakar. İki yol (DENENMEDİ: SENSEI'de ikisi de yok):
      (a) komut satırı `whisper-cli` (ayar whisper_ikili ya da PATH/~/.local/bin/whisper-cli; kaynaktan derlenir)
      (b) Maestro Pi'deki yol: pywhispercpp kurulu bir sanal ortamın python'u (ayar whisper_python; ör.
          ~/.local/share/sensei/venv/bin/python): her doğrulamada kısa bir alt süreç, Maestro'nun uyan.py ayarları
          (tiny, tr, single_segment, audio_ctx=256, max_tokens=12). Model yolu dosya olarak verilir: indirme yapılmaz.
    Model: ayar whisper_model ya da ~/.local/share/sensei/modeller/ggml-tiny.bin (pywhispercpp yerinde de aranır)."""

    def __init__(self, ikili=None, model=None, is_parcacigi=2, calistir=None, python=None):
        aday = [ikili] if ikili else [shutil.which("whisper-cli"),
                                      os.path.expanduser("~/.local/bin/whisper-cli"), "/usr/local/bin/whisper-cli"]
        self.ikili = next((a for a in aday if a and os.path.exists(a) and os.access(a, os.X_OK)), None)
        self.python = python if python and os.path.exists(python) and os.access(python, os.X_OK) else None
        modeller = [model] if model else list(varsayilan_model_yollari())
        self.model = next((m for m in modeller if m and os.path.exists(m)), None)
        self.is_parcacigi = is_parcacigi
        self.calistir = calistir
        if self.ikili is None and self.python is None:
            self.hazir, self.neden = False, "whisper.cpp yok (whisper-cli ya da pywhispercpp'li python)"
        elif self.model is None:
            self.hazir, self.neden = False, f"whisper modeli yok ({modeller[0]})"
        else:
            self.hazir, self.neden = True, ""

    async def dogrula(self, pcm, yalniz_ilk=False):
        if not self.hazir:
            raise RuntimeError(self.neden)
        with tempfile.TemporaryDirectory(prefix="sensei-uyan-") as d:
            yol = os.path.join(d, "parca.wav")
            with wave.open(yol, "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(YAKALAMA_HIZI)
                w.writeframes(pcm)
            if self.ikili:
                komut = [self.ikili, "-m", self.model, "-f", yol, "-l", "tr", "-nt", "-np", "-t",
                         str(self.is_parcacigi), "-ac", "256"]
            else:
                komut = [self.python, "-c", _PYWHISPERCPP, self.model, yol, str(self.is_parcacigi)]
            if self.calistir is not None:
                metin = await self.calistir(komut)
            else:
                p = await asyncio.create_subprocess_exec(*komut, stdout=asyncio.subprocess.PIPE,
                                                         stderr=asyncio.subprocess.DEVNULL)
                try:
                    cikti, _ = await asyncio.wait_for(p.communicate(), DOGRULAMA_ZAMAN_ASIMI_SN)
                except asyncio.TimeoutError:
                    p.kill()
                    await p.wait()
                    return False, ""
                metin = cikti.decode("utf-8", "replace")
        metin = " ".join(metin.split())
        return sozcuk_eslesir(metin, yalniz_ilk), metin[:80]


# ------------------------------------------------------------------ sayaç

@dataclass
class Uyanis:
    tur: str                    # alkis | sozcuk
    an: float                   # monotonic
    ayrinti: dict = field(default_factory=dict)


class UyanmaSayaci:
    """Günlük sayaçlar (bellekte; yerel tarih değişince sıfırlanır)."""

    ALANLAR = ("uyanma", "alkis", "sozcuk", "yanlis", "dogrulama", "dogrulama_red", "vad_parca")

    def __init__(self, tarih=None):
        self.tarih_fn = tarih or (lambda: time.strftime("%Y-%m-%d"))
        self.tarih = self.tarih_fn()
        self.sayac = dict.fromkeys(self.ALANLAR, 0)

    def _gun(self):
        t = self.tarih_fn()
        if t != self.tarih:
            self.tarih, self.sayac = t, dict.fromkeys(self.ALANLAR, 0)

    def say(self, ad, n=1):
        self._gun()
        self.sayac[ad] = self.sayac.get(ad, 0) + n

    def ozet(self):
        self._gun()
        return dict(self.sayac, tarih=self.tarih)


# ------------------------------------------------------------------ hat

class UyanHatti(Uyandirici):
    yok = False

    def __init__(self, ayar=None, alkis=None, vad=None, dogrulayici=None, kayit=None, olay=None,
                 saat=time.monotonic, sayac=None):
        ayar = dict(ayar or {})
        super().__init__(ayar.get("uyandirma_sozcugu", "sensei"))
        self.ayar = ayar
        self.kayit = kayit or (lambda m: print(m, flush=True))
        self.olay = olay or (lambda tur, metin: None)
        self.saat = saat
        self.sayac = sayac or UyanmaSayaci()
        self.hassasiyet = int(ayar.get("alkis_hassasiyet", 5))
        self.alkis_acik = bool(ayar.get("uyandirma_alkis", True))
        self.alkis = alkis if alkis is not None else (
            AlkisAlgilayici(varsayilan_ayar(self.hassasiyet)) if self.alkis_acik else None)
        self.vad = vad if vad is not None else self._vad_kur()
        self.dogrulayici = dogrulayici if dogrulayici is not None else (
            WhisperDogrulayici(ayar.get("whisper_ikili"), ayar.get("whisper_model"), python=ayar.get("whisper_python"))
            if ayar.get("uyandirma_sozcuk", True) else SozcukDogrulayici())
        self.tv = False
        self._esik_taban = getattr(self.vad, "esik_db", None)
        self._on = deque(maxlen=max(1, round(ON_TAMPON_SN * YAKALAMA_HIZI / (KARE_BAYT // 2))))
        self._parca = None              # konuşma parçası (bytearray) ya da None
        self._dogrulama = None          # sürmekte olan doğrulama görevi
        self._son_dogrulama = -math.inf
        self.uyanislar = 0
        self.son_uyanis = None
        self._dogrulayici_yok_yazildi = False
        self.tv_ayarla(bool(ayar.get("tv_kipi", False)))

    def _vad_kur(self):
        yol = self.ayar.get("silero_model") or os.path.expanduser("~/.local/share/sensei/modeller/silero_vad.onnx")
        try:
            return SileroVAD(yol)
        except VadYok as e:
            self.vad_neden = str(e)
            return EnerjiVAD(esik_db=float(self.ayar.get("vad_esik_db", 12.0)))

    # ------------------------------------------------------------ ayar noktaları
    def tv_ayarla(self, acik):
        """Televizyon açık: VAD eşiği tv_esik_db yükselir, alkış hassasiyeti 2 düşer, sözcük yalnız ilk sözcükse."""
        self.tv = bool(acik)
        ek = float(self.ayar.get("tv_esik_db", 8.0)) if self.tv else 0.0
        if self._esik_taban is not None and hasattr(self.vad, "esik_db"):
            self.vad.esik_db = self._esik_taban + ek
        if self.alkis is not None and isinstance(self.alkis, AlkisAlgilayici):
            h = max(1, self.hassasiyet - 2) if self.tv else self.hassasiyet
            if self.alkis.ayar.hassasiyet != h:
                self.alkis.ayar = varsayilan_ayar(h)
        return self.tv

    def dogrulayici_hazir(self):
        return bool(getattr(self.dogrulayici, "hazir", False))

    def baslangic_notu(self):
        """Doğrulayıcı yoksa bir kez günlüğe ve ekrana yazar. Döner: not ya da ""."""
        if self.dogrulayici_hazir() or self._dogrulayici_yok_yazildi:
            return ""
        self._dogrulayici_yok_yazildi = True
        neden = getattr(self.dogrulayici, "neden", "doğrulayıcı yok")
        metin = (f"Uyandırma: sözcük doğrulayıcı yok ({neden}); yalnız çift alkışla uyanır" if self.alkis is not None
                 else f"Uyandırma: sözcük doğrulayıcı yok ({neden}) ve alkış kapalı: uyandırma yok")
        self.kayit(metin)
        self.olay("bilgi", metin)
        return metin

    # ------------------------------------------------------------ kare işleme (eşzamanlı çekirdek)
    def kare_isle(self, kare, an=None):
        """Bir kare (s16le bytes). Döner: Uyanis | ("dogrula", pcm) | None."""
        an = self.saat() if an is None else an
        x = np.frombuffer(kare[: len(kare) // 2 * 2], dtype="<i2").astype(np.float64) / 32768.0
        if self.alkis is not None:
            bulunan = self.alkis.isle(x)
            if bulunan:
                a = bulunan[-1]
                self._parca = None
                return self._uyandi("alkis", an, {"aralik_ms": round(a.aralik_ms), "seviye": [round(a.seviye1, 1),
                                                                                         round(a.seviye2, 1)]})
        if not self.dogrulayici_hazir():
            return None
        olay = self.vad.kare(x)
        if self._parca is None:
            self._on.append(bytes(kare))
            if olay == "basladi":
                self._parca = bytearray(b"".join(self._on))
                self._on.clear()
            return None
        self._parca += kare
        dolu = len(self._parca) >= EN_UZUN_PARCA_SN * YAKALAMA_HIZI * 2
        if olay == "bitti" or dolu:
            pcm, self._parca = bytes(self._parca), None
            self.sayac.say("vad_parca")
            if len(pcm) >= EN_KISA_PARCA_SN * YAKALAMA_HIZI * 2:
                return ("dogrula", pcm[: int(EN_UZUN_PARCA_SN * YAKALAMA_HIZI) * 2])
        return None

    def _uyandi(self, tur, an, ayrinti):
        self.uyanislar += 1
        self.son_uyanis = an
        self.sayac.say("uyanma")
        self.sayac.say(tur)
        return Uyanis(tur, an, ayrinti)

    def yanlis_isaretle(self, neden="sessiz"):
        """Uyanış yanlıştı (ardından söz gelmedi ya da "ben çağırmadım" dendi)."""
        self.sayac.say("yanlis")
        self.kayit(f"uyandırma: yanlış uyanma ({neden}); bugün {self.sayac.ozet()['yanlis']}")

    # ------------------------------------------------------------ eşzamansız döngü
    async def bekle(self, yakalayici):
        """Uyandırılana kadar kareleri okur. Döner: Uyanis ya da None (akış bitti: mikrofon gitti)."""
        while True:
            if self._dogrulama is not None and self._dogrulama.done():
                gorev, self._dogrulama = self._dogrulama, None
                try:
                    eslesti, _ = gorev.result()
                except Exception as e:          # noqa: BLE001 — doğrulayıcı hatası uyandırmayı durdurmasın
                    self.kayit(f"uyandırma: doğrulama hata verdi: {type(e).__name__}: {e}")
                    eslesti = False
                if eslesti:
                    return self._uyandi("sozcuk", self.saat(), {})
                self.sayac.say("dogrulama_red")
            kare = await yakalayici.kare()
            if kare is None:
                if self._dogrulama is not None:
                    self._dogrulama.cancel()
                    self._dogrulama = None
                return None
            r = self.kare_isle(kare)
            if isinstance(r, Uyanis):
                if self._dogrulama is not None:
                    self._dogrulama.cancel()
                    self._dogrulama = None
                return r
            if isinstance(r, tuple) and r[0] == "dogrula":
                simdi = self.saat()
                if self._dogrulama is None and simdi - self._son_dogrulama >= DOGRULAMA_ARA_SN:
                    self._son_dogrulama = simdi
                    self.sayac.say("dogrulama")
                    self._dogrulama = asyncio.ensure_future(self.dogrulayici.dogrula(r[1], yalniz_ilk=self.tv))

    def sifirla(self):
        if self.alkis is not None:
            self.alkis.sifirla()
        self._parca = None
        self._on.clear()

    def ozet(self):
        return {"alkis": self.alkis is not None, "alkis_hassasiyet": getattr(getattr(self.alkis, "ayar", None),
                                                                            "hassasiyet", None),
                "vad": getattr(self.vad, "ad", "?"), "vad_neden": getattr(self, "vad_neden", None),
                "dogrulayici": self.dogrulayici_hazir(),
                "dogrulayici_neden": None if self.dogrulayici_hazir() else getattr(self.dogrulayici, "neden", None),
                "tv_kipi": self.tv, "sayac": self.sayac.ozet()}


def alkis_ayarini_degistir(algilayici, **alanlar):
    """Sınama ve ayar için: algılayıcının eşiklerinden bazılarını değiştirir."""
    algilayici.ayar = dataclasses.replace(algilayici.ayar, **alanlar)
    return algilayici.ayar
