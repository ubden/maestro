"""İndirmesiz dinleme zinciri (0.3.0): yerel enerji ses algılayıcısı ve ElevenLabs gerçek zamanlı konuşma tanıma.

Model ya da ikili İNDİRİLMEZ: algılayıcı yalnız enerjiye bakar (numpy bile gerekmez), tanıma bulutta (konsolla aynı
ElevenLabs bağlantısı). Maestro'nun televizyondaki yerli dinleyicisinin (Maestro deposu tv/…/dinleme/YerelVad.kt,
SttIstemcisi.kt, Iletiler.kt) Python karşılığıdır; sayılar aynıdır.

  YerelVad       kare (512 örnek, 32 ms) düzeyi → BASLADI / BITTI / YANLIS. İlk 15 kare tabanı ölçer (ortanca); kare
                 tabanın 10 dB üstünde VE -52 dBFS'ten yüksekse konuşma; art arda 3 kare (96 ms) başlatır, 800 ms sessizlik
                 bitirir, 200 ms'den kısası yanlış algılamadır; 12 sn'yi aşan "konuşma" gürültüdür (taban o bölümün en
                 düşüğüne çıkar). Konuşma dışında taban düşüşe hızlı, yükselişe yavaş uyarlanır.
  SttIstemcisi   wss://api.elevenlabs.io/v1/speech-to-text/realtime (scribe_v3_live, pcm_16000, tr, turn_prediction,
                 1,5 sn); tek kullanımlık belirteç panelden (masa tüneli, POST /api/stt-token: panel yalnız SENSEI etkin
                 uçken verir). Bağlantı kurulurken gelen ses kuyrukta bekler (en çok 700 parça). Olaylar:
                 partial_transcript, committed_transcript, *error* (konsol.js sttOlay ile aynı).
  Belirtec       bir sonraki belirteci önceden alır (12 dk'dan eskisi kullanılmaz): konuşma başlayınca bağlantı hemen açılır.
  duzey_zarf     mikrofon düzeyi → 0..1 (yüzün ince çerçeve dalgası; tabanın 3 dB üstü 0, 33 dB üstü 1).
"""

import asyncio
import base64
import json
import math
import time
from urllib.parse import urlencode

import aiohttp

from .baglanti import oturum_ac

STT_ADRES = "wss://api.elevenlabs.io/v1/speech-to-text/realtime"
STT_PARAMETRE = {"model_id": "scribe_v3_live", "audio_format": "pcm_16000", "language_code": "tr",
                 "commit_strategy": "turn_prediction", "vad_silence_threshold_secs": "1.5"}
HIZ = 16000
KARE_MS = 32
KUYRUK_EN_COK = 700
BELIRTEC_ESKI_SN = 12 * 60
ACILIS_SURESI_SN = 10


# ------------------------------------------------------------------ yerel ses algılayıcı

def kare_dbfs(pcm):
    """s16le kare → düzey (dBFS; sessizlikte -100). numpy varsa onunla, yoksa array ile."""
    n = len(pcm) // 2
    if n <= 0:
        return -100.0
    try:
        import numpy as np
        x = np.frombuffer(pcm[: n * 2], dtype="<i2").astype(np.float64)
        rms = math.sqrt(float(np.mean(x * x))) / 32768.0
    except ImportError:                          # pragma: no cover — SENSEI'de numpy kurulu
        import array
        import sys
        a = array.array("h")
        a.frombytes(pcm[: n * 2])
        if sys.byteorder == "big":
            a.byteswap()
        rms = math.sqrt(sum(v * v for v in a) / n) / 32768.0
    return -100.0 if rms <= 1e-5 else 20 * math.log10(rms)


class YerelVad:
    BASLADI, BITTI, YANLIS = "basladi", "bitti", "yanlis"
    ESIK_DB = 10.0
    EN_AZ_DBFS = -52.0
    BASLA_KARE = 3
    KURTARMA_MS = 800
    EN_KISA_MS = 200
    EN_UZUN_MS = 12_000
    KALIBRASYON_KARE = 15
    ON_TAMPON_KARE = 16

    def __init__(self, kare_ms=KARE_MS, esik_db=None, en_az_dbfs=None):
        self.kare_ms = kare_ms
        self.esik_db = self.ESIK_DB if esik_db is None else float(esik_db)
        self.en_az_dbfs = self.EN_AZ_DBFS if en_az_dbfs is None else float(en_az_dbfs)
        self.taban = -60.0
        self.son_dbfs = -100.0
        self.konusuyor = False
        self.kalibre = False
        self._kalibrasyon = []
        self._art = self._sessiz = self._sure = 0
        self._bolum_en_az = 0.0

    def sifirla(self):
        self.konusuyor = False
        self._art = self._sessiz = self._sure = 0

    def bastan(self):
        """Yeni mikrofon: taban yeniden ölçülür."""
        self.sifirla()
        self._kalibrasyon = []
        self.kalibre = False
        self.taban = -60.0

    def kare(self, pcm):
        return self.duzeyle(kare_dbfs(pcm))

    def duzeyle(self, db):
        """Düzeyi bilinen kare. Döner: "basladi" | "bitti" | "yanlis" | None."""
        self.son_dbfs = db
        if not self.kalibre:
            self._kalibrasyon.append(db)
            if len(self._kalibrasyon) >= self.KALIBRASYON_KARE:
                s = sorted(self._kalibrasyon)
                self.taban = min(-20.0, max(-90.0, s[len(s) // 2]))
                self.kalibre = True
                self._kalibrasyon = []
            return None
        konusma = db > max(self.taban + self.esik_db, self.en_az_dbfs)
        if not self.konusuyor:
            if db < self.taban:
                self.taban = self.taban * 0.7 + db * 0.3
            elif not konusma:
                self.taban += (db - self.taban) * 0.02
            self.taban = min(-20.0, max(-90.0, self.taban))
            if konusma:
                self._art += 1
                if self._art >= self.BASLA_KARE:
                    self.konusuyor, self._sessiz, self._sure, self._art = True, 0, self._art, 0
                    self._bolum_en_az = db
                    return self.BASLADI
            else:
                self._art = 0
            return None
        self._bolum_en_az = min(self._bolum_en_az, db)
        if konusma:
            self._sure += 1 + self._sessiz
            self._sessiz = 0
            if self._sure * self.kare_ms >= self.EN_UZUN_MS:        # bitmeyen "konuşma": sürekli gürültü
                self.taban = min(-20.0, max(-90.0, self._bolum_en_az))
                self.sifirla()
                return self.BITTI
            return None
        self._sessiz += 1
        if self._sessiz * self.kare_ms >= self.KURTARMA_MS:
            sure = self._sure * self.kare_ms
            self.sifirla()
            return self.BITTI if sure >= self.EN_KISA_MS else self.YANLIS
        return None


def duzey_zarf(db, taban):
    """Mikrofon düzeyi → yüzün ince dalgası için 0..1 (tabanın 3 dB üstü 0, 33 dB üstü 1; 2 ondalık)."""
    z = (db - (taban + 3.0)) / 30.0
    return round(min(1.0, max(0.0, z)), 2)


# ------------------------------------------------------------------ ElevenLabs gerçek zamanlı tanıma

def stt_adresi(jeton, adres=STT_ADRES):
    return adres + "?" + urlencode(dict(STT_PARAMETRE, token=jeton))


def parca_iletisi(pcm, kesinle=False):
    return json.dumps({"message_type": "input_audio_chunk", "audio_base_64": base64.b64encode(pcm).decode("ascii"),
                       "commit": bool(kesinle), "sample_rate": HIZ}, separators=(",", ":"))


def olay_coz(veri):
    """ElevenLabs iletisi → ("kismi", metin) | ("kesin", metin) | ("hata", tür, ileti) | ("bilgi", tür) | None."""
    try:
        o = json.loads(veri)
    except (ValueError, TypeError):
        return None
    if not isinstance(o, dict):
        return None
    tur = str(o.get("message_type") or "")
    if tur == "partial_transcript":
        return ("kismi", " ".join(str(o.get("text") or "").split()))
    if tur == "committed_transcript" or tur == "committed_transcript_with_timestamps":
        return ("kesin", " ".join(str(o.get("text") or "").split()))
    if "error" in tur.lower():
        return ("hata", tur, str(o.get("error") or o.get("message") or tur)[:160])
    return ("bilgi", tur)


class SttIstemcisi:
    """Tek tanıma bağlantısı. ac(jeton) bağlanır; gonder(pcm, kesinle) sıraya koyar (bağlantı kurulurken bekletir);
    olay(o) geri çağrısı olay_coz çıktısını alır; kapat() kapatır. Bağlantı hiçbir zaman söz metnini günlüğe yazmaz."""

    def __init__(self, olay=None, kapandi=None, oturum=None, adres=STT_ADRES, saat=time.monotonic):
        self.olay = olay or (lambda o: None)
        self.kapandi = kapandi or (lambda neden: None)
        self.adres = adres
        self.saat = saat
        self._oturum, self._kendi = oturum, oturum is None
        self.ws = None
        self.acik = False
        self.bitti = False
        self.kuyruk = []
        self.gonderilen_bayt = 0
        self.gonderilen_parca = 0
        self.alinan = {}
        self.acilis_ms = None
        self._yazici = None
        self._okuyucu = None
        self._giden = asyncio.Queue()
        self._bas = saat()

    def gonder(self, pcm, kesinle=False):
        if self.bitti:
            return
        if not self.acik:
            if len(self.kuyruk) < KUYRUK_EN_COK:
                self.kuyruk.append((bytes(pcm), kesinle))
            return
        self._giden.put_nowait((bytes(pcm), kesinle))

    async def ac(self, jeton):
        if self.bitti:
            return False
        if self._oturum is None:
            self._oturum = oturum_ac(timeout=aiohttp.ClientTimeout(total=None, sock_connect=ACILIS_SURESI_SN))
        try:
            self.ws = await asyncio.wait_for(self._oturum.ws_connect(
                stt_adresi(jeton, self.adres), heartbeat=20, autoping=True, max_msg_size=1 << 20), ACILIS_SURESI_SN)
        except aiohttp.WSServerHandshakeError as e:
            await self._bitir(f"el sıkışma reddedildi (HTTP {e.status})")
            return False
        except (asyncio.TimeoutError, aiohttp.ClientError, OSError) as e:
            await self._bitir(f"açılamadı ({type(e).__name__})")
            return False
        self.acilis_ms = round((self.saat() - self._bas) * 1000)
        self.acik = True
        for p, k in self.kuyruk:
            self._giden.put_nowait((p, k))
        self.kuyruk = []
        self._yazici = asyncio.ensure_future(self._yaz())
        self._okuyucu = asyncio.ensure_future(self._oku())
        return True

    async def _yaz(self):
        try:
            while True:
                p, k = await self._giden.get()
                if self.ws is None or self.ws.closed:
                    return
                await self.ws.send_str(parca_iletisi(p, k))
                self.gonderilen_bayt += len(p)
                self.gonderilen_parca += 1
        except (ConnectionError, RuntimeError, aiohttp.ClientError):
            return

    async def _oku(self):
        neden = "kapandı"
        try:
            async for m in self.ws:
                if m.type == aiohttp.WSMsgType.TEXT:
                    o = olay_coz(m.data)
                    if o is None:
                        continue
                    ad = o[1] if o[0] in ("bilgi", "hata") else ("partial_transcript" if o[0] == "kismi"
                                                                 else "committed_transcript")
                    self.alinan[ad] = self.alinan.get(ad, 0) + 1
                    try:
                        self.olay(o)
                    except Exception as e:          # noqa: BLE001 — geri çağrı hatası bağlantıyı düşürmesin
                        neden = f"olay işlenemedi ({type(e).__name__})"
                elif m.type == aiohttp.WSMsgType.ERROR:
                    neden = "hata"
                    break
            if self.ws is not None and self.ws.close_code is not None:
                neden = f"kapandı ({self.ws.close_code})"
        except (ConnectionError, RuntimeError, aiohttp.ClientError) as e:
            neden = f"koptu ({type(e).__name__})"
        await self._bitir(neden)

    async def _bitir(self, neden):
        if self.bitti:
            return
        self.bitti, self.acik = True, False
        if self._yazici is not None:
            self._yazici.cancel()
        if self.ws is not None and not self.ws.closed:
            try:
                await asyncio.wait_for(self.ws.close(), 3)
            except (asyncio.TimeoutError, ConnectionError, RuntimeError, aiohttp.ClientError):
                pass
        if self._kendi and self._oturum is not None and not self._oturum.closed:
            await self._oturum.close()
        try:
            self.kapandi(neden)
        except Exception:                           # noqa: BLE001
            pass

    async def kapat(self, neden="kapatıldı"):
        if self._okuyucu is not None and not self._okuyucu.done():
            self._okuyucu.cancel()
        await self._bitir(neden)

    def ozet(self):
        return {"acik": self.acik, "acilis_ms": self.acilis_ms, "gonderilen_bayt": self.gonderilen_bayt,
                "gonderilen_parca": self.gonderilen_parca, "alinan": dict(self.alinan)}


class Belirtec:
    """Tek kullanımlık tanıma belirteçleri: biri önceden hazır tutulur (12 dk'dan eskisi atılır). al_fn() → belirteç
    (panelden; panel yalnız etkin uçken verir). Belirteç hiçbir yere yazılmaz."""

    def __init__(self, al_fn, saat=time.monotonic):
        self.al_fn = al_fn
        self.saat = saat
        self._hazir = None              # (belirteç, alındığı an)
        self._gorev = None
        self.alinan = 0
        self.son_hata = None

    def temizle(self):
        self._hazir = None

    async def al(self):
        h, self._hazir = self._hazir, None
        if h is not None and self.saat() - h[1] < BELIRTEC_ESKI_SN:
            return h[0]
        j = await self.al_fn()
        self.alinan += 1
        return j

    def hazirla(self):
        """Arka planda bir sonrakini al (hata yalnız kaydedilir)."""
        if self._hazir is not None or (self._gorev is not None and not self._gorev.done()):
            return

        async def calis():
            try:
                j = await self.al_fn()
                self.alinan += 1
                self._hazir = (j, self.saat())
                self.son_hata = None
            except Exception as e:                  # noqa: BLE001
                self.son_hata = f"{type(e).__name__}: {getattr(e, 'kod', '') or e}"[:120]
        self._gorev = asyncio.ensure_future(calis())
