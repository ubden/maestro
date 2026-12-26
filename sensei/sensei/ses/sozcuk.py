"""Yerel uyandırma sözcüğü (ses istemcisi 0.4.0, SENSEI 0.7.0): "Sensei, …" / "Maestro, …" cihazın kendisinde tanınır.

Takip penceresi dışında ses BULUTA GİTMEZ. Zincir (Maestro Pi'deki maestro-uyan'dan ve konsolun yerel uyandırmasından
uyarlandı; Maestro deposu sunucu/pi/uyan/uyan.py, sunucu/pi/panel/static/konsol.js "Yerel uyandırma"):

  mikrofon karesi (512 örnek, 32 ms)
    → KonusmaKapisi: SileroKapi (onnxruntime + silero_vad.onnx v5; yoksa EnerjiKapi: televizyonun enerji VAD'i)
    → SozcukDinleyici: konuşma parçası (0,3 sn ön tampon dahil); VAD başlangıcından DENETIM_SN sonra ya da konuşma
      bitince parçanın başı (en çok ~1,6 sn) BİR KEZ whisper'a sorulur; bu sırada kareler biriktirilmeye devam eder
    → WhisperIsci: kalıcı alt süreç (sozcuk_isci.py, pywhispercpp + ggml-tiny.bin, düşük öncelik), istemcinin olay
      döngüsünü bloklamaz
    → hitap_bul: döküm hitapla mı başlıyor ("sensei"/"maestro"; panelin listesi + bulanık eşleme)
    → eşleşirse "uyandi": parçanın TÜM sesi (ön tampon + o ana dek gelen) istemciye verilir, istemci aynı parçayı
      buluta aktarır (ilk söz kaybolmaz) ve konuşma bitene dek gelen kareleri de aktarır.

Bu modül ses aygıtı, ağ ya da panel bilmez; saf mantık (SozcukDinleyici, hitap_bul) ve işçi istemcisi (WhisperIsci).
Hiçbir yerde döküm metni günlüğe yazılmaz.
"""

import asyncio
import json
import math
import os
import re
import shutil
import sys
import time
from collections import deque

from . import kapi as kp
from .stt import YerelVad

HIZ = 16000
KARE_ORNEK = 512
KARE_SN = KARE_ORNEK / HIZ          # 0,032
ON_TAMPON_SN = 0.3                  # konuşma başlamadan önceki ses (sözün ilk hecesi kaybolmasın)
DENETIM_SN = 1.3                    # VAD başlangıcından bu kadar sonra (ya da konuşma bitince) whisper'a sorulur
EN_KISA_SN = 0.25                   # bundan kısa konuşma sorulmaz (öksürük, tık)
EN_UZUN_PARCA_SN = 8.0              # bitmeyen "konuşma" (televizyon): parça burada kesilir, yeni parça başlar
TAMPON_EN_COK_SN = 15.0             # uyanıştan sonra buluta aktarılmayı bekleyen en çok ses


def varsayilan_yollar():
    ev = os.path.join(os.path.expanduser("~"), ".local", "share", "sensei")
    return {"python": os.path.join(ev, "venv", "bin", "python"),
            "whisper_model": os.path.join(ev, "modeller", "ggml-tiny.bin"),
            "silero_model": os.path.join(ev, "modeller", "silero_vad.onnx")}


# ------------------------------------------------------------------ hitap eşleme

# Düzlenmiş (kapi.duzle: Türkçe harfler ASCII) TEK sözcük. Sensei: sensei, sensey, senseyi, sensi, sensay, sensai, zensei,
# sansei; DIŞARIDA: sense, sansa/sansi ("şansa", "şansı"), sensin ("sensin"), sensiz. Maestro: maestro, mayestro, maistro,
# mastro, mestro, maestra; DIŞARIDA: metro, mete, meta, master, mastir.
_SENSEI = re.compile(r"[sz]en{1,2}s{1,2}(?:e[iy]{1,2}i?|a[iy]|i)|[sz]an{1,2}s{1,2}e[iy]{1,2}i?")
_SENSEI_IKI = frozenset({("sen", "sei"), ("sen", "say"), ("sen", "sai"), ("zen", "sei")})
# "sen şey" gündelik konuşmada çok geçer: yalnız bulut teyidinde (iki ayrı tanıyıcı aynı yeri duyduysa) kabul edilir
_SENSEI_IKI_GEVSEK = frozenset({("sen", "sey")})
_MAESTRO = re.compile(r"m[ae]?[aeiy]{0,2}s{1,2}t{1,2}r[aoeui]")


def _karakter(w):
    if _SENSEI.fullmatch(w):
        return "sensei"
    if _MAESTRO.fullmatch(w):
        return "maestro"
    return None


def hitap_bul(metin, hitaplar=(), maestro=True, gevsek=False):
    """Söz bir hitapla mı başlıyor → "sensei" | "maestro" | None. hitaplar: panelin listesi (kapi.YerelKapi.hitaplar,
    düzlenmiş sözcük demetleri; tam eşleşme). Bulanık eşleme yalnız İLK sözcükte ("hey" atlanır). gevsek (bulut teyidi):
    baştaki tek bir dolgu sözcüğü ("ee", "tamam") atlanabilir ve "sen şey" de sayılır. maestro=False: Maestro hitabı yok."""
    tum = kp.sozcukler(metin)
    for atla in ((0, 1) if gevsek else (0,)):
        k = tum[atla:]
        if k[:1] == ["hey"]:
            k = k[1:]
        if not k:
            continue
        iki = tuple(k[:2])
        kr = _karakter(k[0])
        if kr is None and (iki in _SENSEI_IKI or (gevsek and iki in _SENSEI_IKI_GEVSEK)):
            kr = "sensei"
        if kr is None:
            for h in hitaplar:
                if tuple(k[:len(h)]) == tuple(h) or tuple(tum[atla:atla + len(h)]) == tuple(h):
                    kr = "maestro" if any(_MAESTRO.fullmatch(x) for x in h) else "sensei"
                    break
        if kr == "maestro" and not maestro:
            kr = None
        if kr is not None:
            return kr
    return None


# ------------------------------------------------------------------ konuşma kapıları (VAD)

def _stderr_sustur():
    """onnxruntime'ın (Debian paketi) oturum açılışında stderr'e bastığı ~115 KB "Schema error" satırlarını yutar."""
    class Sus:
        def __enter__(self):
            try:
                sys.stderr.flush()
                self.eski = os.dup(2)
                self.bos = os.open(os.devnull, os.O_WRONLY)
                os.dup2(self.bos, 2)
            except OSError:
                self.eski = None
            return self

        def __exit__(self, *a):
            if self.eski is not None:
                os.dup2(self.eski, 2)
                os.close(self.eski)
                os.close(self.bos)
            return False
    return Sus()


class SileroKapi:
    """Silero VAD v5 (ONNX, 512 örneklik 16 kHz kareler; durumlu). Olasılık ESIK üstünde BASLA_KARE kare → "basladi",
    konuşurken BIRAK_ESIK altında BITIS_KARE kare (~0,4 sn) → "bitti". Kare başına ~0,26 ms (SENSEI, tek iş parçacığı)."""

    ad = "silero"
    ESIK, BIRAK_ESIK = 0.5, 0.35
    BASLA_KARE = 2
    BITIS_KARE = 12

    def __init__(self, model_yolu):
        if not model_yolu or not os.path.isfile(model_yolu):
            raise FileNotFoundError(f"Silero modeli yok ({model_yolu})")
        import numpy as np
        import onnxruntime as ort
        self.np = np
        sec = ort.SessionOptions()
        sec.intra_op_num_threads = sec.inter_op_num_threads = 1
        sec.log_severity_level = 3
        with _stderr_sustur():
            self.oturum = ort.InferenceSession(model_yolu, sess_options=sec, providers=["CPUExecutionProvider"])
        self._sr = np.array(HIZ, dtype=np.int64)
        self.son = 0.0
        self.sifirla()

    def sifirla(self):
        np = self.np
        self._durum = np.zeros((2, 1, 128), dtype=np.float32)
        self._baglam = np.zeros((1, 64), dtype=np.float32)
        self.konusuyor = False
        self._art = self._sessiz = 0

    def olasilik(self, pcm):
        np = self.np
        x = np.frombuffer(pcm[: KARE_ORNEK * 2], dtype="<i2").astype(np.float32) / 32768.0
        if len(x) < KARE_ORNEK:
            x = np.concatenate([x, np.zeros(KARE_ORNEK - len(x), dtype=np.float32)])
        g = np.concatenate([self._baglam, x.reshape(1, -1)], axis=1)
        cikti, self._durum = self.oturum.run(None, {"input": g, "state": self._durum, "sr": self._sr})
        self._baglam = g[:, -64:]
        return float(cikti[0][0])

    def kare(self, pcm, db=None):
        p = self.son = self.olasilik(pcm)
        if not self.konusuyor:
            self._art = self._art + 1 if p >= self.ESIK else 0
            if self._art >= self.BASLA_KARE:
                self.konusuyor, self._sessiz, self._art = True, 0, 0
                return "basladi"
            return None
        self._sessiz = self._sessiz + 1 if p < self.BIRAK_ESIK else 0
        if self._sessiz >= self.BITIS_KARE:
            self.konusuyor, self._sessiz = False, 0
            return "bitti"
        return None


class EnerjiKapi:
    """Silero yoksa: etkin uçtaki enerji VAD'i (stt.YerelVad; televizyonla aynı sayılar). Konuşmayı değil enerjiyi
    görür: televizyon ve gürültü de parça açar (whisper daha sık çalışır)."""

    ad = "enerji"
    BITIS_KARE = round(YerelVad.KURTARMA_MS / (KARE_SN * 1000))

    def __init__(self, esik_db=None, en_az_dbfs=None):
        self.vad = YerelVad(esik_db=esik_db, en_az_dbfs=en_az_dbfs)

    @property
    def konusuyor(self):
        return self.vad.konusuyor

    def sifirla(self):
        self.vad.sifirla()

    def kare(self, pcm, db=None):
        if db is None:
            from .stt import kare_dbfs
            db = kare_dbfs(pcm)
        o = self.vad.duzeyle(db)
        if o == YerelVad.BASLADI:
            return "basladi"
        if o in (YerelVad.BITTI, YerelVad.YANLIS):
            return "bitti"
        return None


def kapi_kur(ayar):
    """Ayara göre konuşma kapısı → (kapı, Silero kullanılamıyorsa nedeni ya da "")."""
    yol = ayar.get("silero_model") or varsayilan_yollar()["silero_model"]
    try:
        return SileroKapi(yol), ""
    except Exception as e:                          # noqa: BLE001 — model/onnxruntime yoksa enerjiye düşülür
        neden = f"{type(e).__name__}: {e}"[:160]
        return EnerjiKapi(ayar.get("dinleme_esik_db"), ayar.get("dinleme_min_dbfs")), neden


# ------------------------------------------------------------------ parça → denetim → uyanış

class SozcukDinleyici:
    """Konuşma parçalarını whisper denetimine hazırlar ve uyanışta parçanın tüm sesini verir. Saf mantık.

    kare(pcm, db) dönüşü:
      None
      ("denetle", no, pcm)   parçanın başı (ön tampon dahil, en çok on_tampon + denetim_sn) whisper'a sorulsun
      ("kare", pcm)          uyanıştan sonra konuşma sürüyor: bu kare de buluta (ya da devir bekleyen tampona)
      ("bitti", pcm)         uyanıştan sonra konuşma bitti (bu kare dahil)
    sonuc(no, eslesti) dönüşü:
      None | ("uyandi", kareler, konusuyor) | ("denetle", no, pcm) (denetim sürerken başlamış yeni parça)
    Durumlar: bos → parca → denetim → (uyandi | red | bos)."""

    BOS, PARCA, DENETIM, RED, UYANDI = "bos", "parca", "denetim", "red", "uyandi"

    def __init__(self, vad, saat=time.monotonic, on_tampon_sn=ON_TAMPON_SN, denetim_sn=DENETIM_SN,
                 en_kisa_sn=EN_KISA_SN, en_uzun_sn=EN_UZUN_PARCA_SN, tampon_en_cok_sn=TAMPON_EN_COK_SN):
        self.vad = vad
        self.saat = saat
        self.on_kare = max(1, round(on_tampon_sn / KARE_SN))
        self.denetim_kare = max(1, round(denetim_sn / KARE_SN))
        self.en_kisa_kare = max(1, round(en_kisa_sn / KARE_SN))
        self.en_uzun_kare = max(self.denetim_kare + 1, round(en_uzun_sn / KARE_SN))
        self.en_cok_kare = max(self.en_uzun_kare, round(tampon_en_cok_sn / KARE_SN))
        self.on = deque(maxlen=self.on_kare)
        self.no = 0
        self.parca_bas = None           # VAD başlangıcı (saat)
        self.parca_bit = None           # VAD bitişi (saat; denetim sürerken bittiyse)
        self.sifirla()

    def sifirla(self):
        """Her şeyi bırak (bulut kipine geçildi, ayar kapandı): bekleyen denetimin sonucu yok sayılır."""
        self.durum = self.BOS
        self.kareler = []
        self.konusma_kare = 0
        self.yeni_bas = None
        self.parca_bitti = False
        self.on.clear()
        self.no += 1
        try:
            self.vad.sifirla()
        except Exception:                           # noqa: BLE001
            pass

    def birak(self):
        """Uyanış kullanılmadı (devir zaman aşımı, panel reddetti): yeni parçaya hazır, VAD durumu korunur."""
        self.durum = self.BOS
        self.kareler = []
        self.konusma_kare = 0
        self.yeni_bas = None
        self.no += 1

    def devral(self, konusuyor):
        """Uyanışın sesi istemciye geçti (devir): konuşma sürüyorsa bitene dek kareler ("kare"/"bitti") verilir."""
        self.kareler = []
        self.yeni_bas = None
        self.konusma_kare = 0
        self.durum = self.UYANDI if konusuyor else self.BOS
        self.no += 1

    @property
    def konusuyor(self):
        return bool(self.vad.konusuyor)

    def _kuyruk_kare(self):
        """VAD'in bitişi bildirmeden önce beklediği sessiz kare sayısı (konuşmanın asıl bitişi bu kadar öncedir)."""
        return int(getattr(self.vad, "BITIS_KARE", 0) or 0)

    def _bitis_ani(self):
        return self.saat() - self._kuyruk_kare() * KARE_SN

    def _parca_ac(self, kareler, konusma_kare):
        self.durum = self.PARCA
        self.kareler = kareler
        self.konusma_kare = konusma_kare
        self.parca_bas = self.saat()
        self.parca_bit = None
        self.parca_bitti = False
        self.yeni_bas = None

    def _denetle(self):
        self.durum = self.DENETIM
        self.no += 1
        n = self.on_kare + self.denetim_kare
        return ("denetle", self.no, b"".join(self.kareler[:n]))

    def kare(self, pcm, db=None):
        olay = self.vad.kare(pcm, db)
        d = self.durum
        if d == self.BOS:
            if self.vad.konusuyor:
                self._parca_ac(list(self.on) + [pcm], 1)
                self.on.clear()
                return None
            self.on.append(pcm)
            return None
        if d == self.PARCA:
            self.kareler.append(pcm)
            if self.vad.konusuyor:
                self.konusma_kare += 1
                if self.konusma_kare >= self.denetim_kare:
                    return self._denetle()
                return None
            self.parca_bit, self.parca_bitti = self._bitis_ani(), True
            if self.konusma_kare - self._kuyruk_kare() < self.en_kisa_kare:
                for k in self.kareler[-self.on_kare:]:
                    self.on.append(k)
                self.durum, self.kareler = self.BOS, []
                return None
            return self._denetle()
        if d == self.DENETIM:
            if len(self.kareler) < self.en_cok_kare:
                self.kareler.append(pcm)
            if olay == "bitti" and not self.parca_bitti:
                self.parca_bit, self.parca_bitti = self._bitis_ani(), True
            elif olay == "basladi" and self.parca_bitti and self.yeni_bas is None:
                self.yeni_bas = len(self.kareler) - 1
            return None
        if d == self.RED:
            self.on.append(pcm)
            self.konusma_kare += 1
            if not self.vad.konusuyor or self.konusma_kare >= self.en_uzun_kare:
                self.durum, self.kareler, self.konusma_kare = self.BOS, [], 0
            return None
        if d == self.UYANDI:
            if not self.vad.konusuyor or self.konusma_kare >= self.en_cok_kare:
                self.durum, self.kareler, self.konusma_kare = self.BOS, [], 0
                return ("bitti", pcm)
            self.konusma_kare += 1
            return ("kare", pcm)
        return None

    def sonuc(self, no, eslesti):
        """Bekleyen denetimin sonucu. Eski (sıfırlanmış) denetimin sonucu None döner."""
        if no != self.no or self.durum != self.DENETIM:
            return None
        if eslesti:
            kareler, self.kareler = self.kareler, []
            konusuyor = self.vad.konusuyor
            self.durum = self.UYANDI if konusuyor else self.BOS
            self.konusma_kare = len(kareler)
            return ("uyandi", kareler, konusuyor)
        if self.yeni_bas is not None:               # denetim sürerken yeni parça başladı: o da bir kez sorulur
            bas = max(0, self.yeni_bas - self.on_kare)
            kareler = self.kareler[bas:]
            konusma = len(self.kareler) - self.yeni_bas
            self._parca_ac(kareler, konusma)
            if not self.vad.konusuyor:
                self.parca_bit, self.parca_bitti = self._bitis_ani(), True
                if konusma - self._kuyruk_kare() < self.en_kisa_kare:
                    self.durum, self.kareler = self.BOS, []
                    return None
                return self._denetle()
            if konusma >= self.denetim_kare:
                return self._denetle()
            return None
        if self.vad.konusuyor and not self.parca_bitti:
            self.durum = self.RED                   # aynı parçanın kalanı sorulmaz (hitap başta olmalı)
            for k in self.kareler[-self.on_kare:]:
                self.on.append(k)
        else:
            self.durum = self.BOS
        self.kareler = []
        return None


# ------------------------------------------------------------------ whisper işçisi (kalıcı alt süreç)

class IsciHatasi(Exception):
    pass


class WhisperIsci:
    """sozcuk_isci.py'yi pywhispercpp kurulu sanal ortamın python'uyla, düşük öncelikte (nice 15) çalıştırır; model bir
    kez yüklenir. dok(pcm) → (metin, döküm sn). Zaman aşımında süreç öldürülür (istemcinin gözetmeni yeniden başlatır)."""

    ACILIS_SN = 90.0
    DOKUM_ZAMAN_ASIMI_SN = 6.0
    NICE = 15

    def __init__(self, python=None, model=None, betik=None, is_parcacigi=3, kayit=None, saat=time.monotonic,
                 oncelik=True):
        y = varsayilan_yollar()
        self.python = python or y["python"]
        self.model = model or y["whisper_model"]
        self.betik = betik or os.path.join(os.path.dirname(os.path.abspath(__file__)), "sozcuk_isci.py")
        self.is_parcacigi = int(is_parcacigi)
        self.oncelik = oncelik
        self.kayit = kayit or (lambda m: None)
        self.saat = saat
        self.durum = "kapali"           # kapali | basliyor | hazir | hata
        self.neden = ""
        self.surec = None
        self.bilgi = {}
        self.istek = 0
        self.hata = 0
        self.baslatma = 0
        self.son_sure = None
        self._kilit = None
        self._no = 0
        self._stderr = None
        self._son_stderr = ""

    def eksik(self):
        """Kurulum eksikse nedeni, değilse "". (İndirme yapılmaz; BENIOKU "Kurulum".)"""
        if not (os.path.isfile(self.python) and os.access(self.python, os.X_OK)):
            return f"pywhispercpp sanal ortamı yok ({self.python})"
        if not os.path.isfile(self.model):
            return f"whisper modeli yok ({self.model})"
        if not os.path.isfile(self.betik):
            return f"işçi betiği yok ({self.betik})"
        return ""

    def _komut(self):
        k = [self.python, "-I", self.betik, self.model, str(self.is_parcacigi)]
        nice = shutil.which("nice") if self.oncelik else None
        if nice:
            try:
                artis = max(0, self.NICE - os.nice(0))
            except (AttributeError, OSError):
                artis = 10
            k = [nice, "-n", str(artis)] + k
        return k

    async def baslat(self):
        if self._kilit is None:
            self._kilit = asyncio.Lock()
        eksik = self.eksik()
        if eksik:
            self.durum, self.neden = "hata", eksik
            return False
        self.durum, self.neden = "basliyor", ""
        self.baslatma += 1
        t0 = self.saat()
        try:
            self.surec = await asyncio.create_subprocess_exec(
                *self._komut(), stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE, limit=1 << 16)
        except (OSError, ValueError) as e:
            self.durum, self.neden = "hata", f"başlatılamadı: {type(e).__name__}: {e}"[:160]
            return False
        self._son_stderr = ""
        self._stderr = asyncio.ensure_future(self._stderr_oku(self.surec))
        try:
            satir = await asyncio.wait_for(self.surec.stdout.readline(), self.ACILIS_SN)
            ilk = json.loads(satir) if satir else {}
        except (asyncio.TimeoutError, ValueError) as e:
            ilk = {"hazir": False, "hata": f"açılış yanıtı yok ({type(e).__name__})"}
        if not ilk.get("hazir"):
            await self._oldur()
            neden = str(ilk.get("hata") or "işçi açılmadı")
            if not ilk and self._son_stderr:
                neden += f" ({self._son_stderr[:120]})"
            self.durum, self.neden = "hata", neden[:200]
            return False
        self.bilgi = {k: ilk.get(k) for k in ("yukleme_sn", "isinma_sn", "surum", "is_parcacigi")}
        self.bilgi["acilis_sn"] = round(self.saat() - t0, 2)
        self.durum, self.neden = "hazir", ""
        return True

    async def _stderr_oku(self, surec):
        """İşçinin stderr'i okunur ve atılır (whisper.cpp kayıtları; döküm metni içermez). Yalnız son satırın başı
        açılış hatası nedeni olarak tutulur."""
        try:
            while True:
                s = await surec.stderr.readline()
                if not s:
                    return
                t = s.decode("utf-8", "replace").strip()
                if t and not t.startswith(("whisper_", "ggml_", "Schema error")):
                    self._son_stderr = t[:160]
        except (asyncio.CancelledError, ValueError, OSError):
            return

    async def bekle(self):
        """İşçi süreci bitene dek bekler (gözetmen için). Döner: çıkış kodu ya da None."""
        s = self.surec
        if s is None:
            return None
        kod = await s.wait()
        if self.durum == "hazir":
            self.durum, self.neden = "hata", f"işçi çıktı (kod {kod})"
        return kod

    async def dok(self, pcm):
        if self.durum != "hazir" or self.surec is None:
            raise IsciHatasi(self.neden or "işçi hazır değil")
        async with self._kilit:
            self._no += 1
            no = self._no
            self.istek += 1
            s = self.surec
            try:
                s.stdin.write((json.dumps({"no": no, "bayt": len(pcm)}) + "\n").encode("ascii") + pcm)
                await asyncio.wait_for(s.stdin.drain(), 2.0)
                while True:
                    satir = await asyncio.wait_for(s.stdout.readline(), self.DOKUM_ZAMAN_ASIMI_SN)
                    if not satir:
                        raise IsciHatasi("işçi kapandı")
                    y = json.loads(satir)
                    if y.get("no") == no:
                        break
            except (asyncio.TimeoutError, ConnectionError, BrokenPipeError, OSError, ValueError, IsciHatasi) as e:
                self.hata += 1
                neden = "zaman aşımı" if isinstance(e, asyncio.TimeoutError) else f"{type(e).__name__}: {e}"[:120]
                self.durum, self.neden = "hata", f"döküm: {neden}"
                await self._oldur()
                raise IsciHatasi(self.neden) from None
            if y.get("hata"):
                self.hata += 1
                raise IsciHatasi(str(y["hata"])[:120])
            self.son_sure = y.get("sure")
            return str(y.get("metin") or ""), float(y.get("sure") or 0.0)

    async def _oldur(self):
        s = self.surec
        if s is None:
            return
        if s.returncode is None:
            try:
                s.kill()
            except ProcessLookupError:
                pass
        try:
            await asyncio.wait_for(s.wait(), 3.0)
        except asyncio.TimeoutError:
            pass
        if self._stderr is not None and not self._stderr.done():
            self._stderr.cancel()

    async def kapat(self):
        s = self.surec
        if s is not None and s.returncode is None:
            try:
                s.stdin.close()
                await asyncio.wait_for(s.wait(), 2.0)
            except (asyncio.TimeoutError, OSError, AttributeError):
                pass
        await self._oldur()
        self.durum = "kapali"

    def ozet(self):
        s = self.surec
        return {"durum": self.durum, "neden": self.neden, "pid": s.pid if s is not None and s.returncode is None else None,
                "istek": self.istek, "hata": self.hata, "baslatma": self.baslatma, "son_sure": self.son_sure,
                **self.bilgi}


def yuzdelik(degerler, y):
    if not degerler:
        return None
    s = sorted(degerler)
    return s[min(len(s) - 1, max(0, math.ceil(y / 100.0 * len(s)) - 1))]
