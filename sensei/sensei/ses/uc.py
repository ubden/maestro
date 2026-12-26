"""Ses uçları: yakalama (mikrofon) ve çalma (hoparlör), mp3 çözme, ses zarfı (yüzün çerçeve dalgası), ALSA aygıt bulma.

Biçimler:
  yakalama  16 kHz, mono, 16 bit küçük uçlu ham PCM; KARE_ORNEK (512) örneklik kareler = 32 ms
            (ElevenLabs gerçek zamanlı STT'nin pcm_16000 biçimi; Silero VAD'ın kare boyu).
  çalma     panelden gelen mp3 (ElevenLabs mp3_44100_128) mpg123 ile CALMA_HIZI Hz mono S16_LE'ye çözülür;
            zarf (yüzün çerçeve dalgasını sürer) bu PCM'in 100 ms'lik RMS'inden çıkar (yüz sözleşmesi: 0..1, 100 ms adım).

Uygulamalar:
  SahteYakalayici  WAV dosyasından okur (16 kHz mono 16 bit)                         sınandı
  SahteCalici      gelen sesi diske yazar (mp3 + çözülmüş WAV), süresi kadar bekler   sınandı, gerçek denemede kullanıldı
  AlsaYakalayici   arecord -D <aygıt> -f S16_LE -r 16000 -c 1 -t raw                   cihazda çalışıyor
  AlsaCalici       aplay -D <aygıt> -t raw -f S16_LE -r 22050 -c 1                     cihazda çalışıyor
"""

import asyncio
import math
import os
import re
import sys
import time
import wave
from dataclasses import dataclass, field

YAKALAMA_HIZI = 16000
KARE_ORNEK = 512
KARE_BAYT = KARE_ORNEK * 2
CALMA_HIZI = 22050
ZARF_ADIM = 0.1
# Zarf ölçeği: 100 ms RMS (dBFS) → 0..1. Gerçek bir TTS yanıtında (ElevenLabs mp3_44100_128) konuşma
# pencereleri medyan -19,7, %90 -11,0, en çok -10,1 dBFS: -40/-9 ile medyan ≈0,65, en yüksek ≈0,97 (doyma yok).
# Tek örnekten ayarlandı; hoparlörle bakılıp gerekirse değiştirilir.
ZARF_ALT_DB = -40.0          # bu düzey ve altı 0 (sessizlik)
ZARF_UST_DB = -9.0           # bu düzey ve üstü 1
TAHMINI_BIT_HIZI = 128000    # mp3 çözülemezse süre tahmini (mp3_44100_128)
HDMI_KALIBI = re.compile(r"hdmi", re.I)
CALMA_EK_SN = 10.0           # aplay sesin süresinden bu kadar uzun sürerse takılmış sayılır (USB koptu, düşük voltaj)


class SesUcuHatasi(Exception):
    pass


class MikrofonYok(SesUcuHatasi):
    pass


class HoparlorYok(SesUcuHatasi):
    pass


# ------------------------------------------------------------------ mp3 çözme ve zarf

@dataclass
class CozulmusSes:
    mp3: bytes = field(repr=False)
    pcm: bytes = field(repr=False)       # CALMA_HIZI Hz mono s16le; boş: çözülemedi
    hiz: int
    sure_sn: float
    zarf: tuple
    hata: str = ""

    @property
    def cozuldu(self):
        return bool(self.pcm)


def zarf_hesapla(pcm, hiz, adim=ZARF_ADIM):
    """s16le mono PCM → 0..1 genlik dizisi (adim sn'lik pencerelerin RMS'i, dB ölçeğinde, 2 ondalık)."""
    n = max(1, int(hiz * adim))
    pcm = pcm[: len(pcm) // 2 * 2]
    if not pcm:
        return ()
    try:
        import numpy as np
        a = np.frombuffer(pcm, dtype="<i2").astype(np.float64) / 32768.0
        parca = len(a) // n
        rms = []
        if parca:
            rms = [float(x) for x in np.sqrt((a[: parca * n].reshape(parca, n) ** 2).mean(axis=1))]
        if len(a) > parca * n:
            rms.append(float(np.sqrt((a[parca * n:] ** 2).mean())))
    except ImportError:
        import array
        a = array.array("h")
        a.frombytes(pcm)
        if sys.byteorder == "big":
            a.byteswap()
        rms = []
        for i in range(0, len(a), n):
            k = a[i:i + n]
            rms.append(math.sqrt(sum(x * x for x in k) / len(k)) / 32768.0)
    zarf = []
    for r in rms:
        db = 20 * math.log10(r) if r > 1e-9 else -200.0
        z = (db - ZARF_ALT_DB) / (ZARF_UST_DB - ZARF_ALT_DB)
        zarf.append(round(min(1.0, max(0.0, z)), 2))
    return tuple(zarf)


async def mp3_coz(veri, hiz=CALMA_HIZI, mpg123="mpg123", sure=30.0):
    """mp3 baytları → CozulmusSes. mpg123 yoksa ya da çözemezse pcm boş, süre bit hızından tahmin."""
    tahmini = len(veri) * 8 / TAHMINI_BIT_HIZI
    try:
        p = await asyncio.create_subprocess_exec(
            mpg123, "-q", "-s", "-m", "-r", str(hiz), "-e", "s16", "-",
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    except FileNotFoundError:
        return CozulmusSes(veri, b"", hiz, tahmini, (), "mpg123 yok (apt install mpg123)")
    try:
        cikti, hata = await asyncio.wait_for(p.communicate(veri), sure)
    except asyncio.TimeoutError:
        p.kill()
        await p.wait()
        return CozulmusSes(veri, b"", hiz, tahmini, (), "mpg123 zaman aşımı")
    pcm = cikti[: len(cikti) // 2 * 2]
    if p.returncode != 0 or not pcm:
        ileti = (hata or b"").decode("utf-8", "replace").strip().splitlines()
        return CozulmusSes(veri, b"", hiz, tahmini, (), "mp3 çözülemedi" + (f": {ileti[-1][:120]}" if ileti else ""))
    return CozulmusSes(veri, pcm, hiz, len(pcm) / 2 / hiz, zarf_hesapla(pcm, hiz))


def wav_yaz(yol, pcm, hiz, kanal=1):
    with wave.open(yol, "wb") as w:
        w.setnchannels(kanal)
        w.setsampwidth(2)
        w.setframerate(hiz)
        w.writeframes(pcm)


# ------------------------------------------------------------------ ALSA aygıtları

@dataclass(frozen=True)
class Aygit:
    kart: int
    kart_id: str
    surucu: str
    ad: str
    aygit: int
    calma: bool
    yakalama: bool

    @property
    def alsa(self):
        return f"plughw:CARD={self.kart_id},DEV={self.aygit}"

    @property
    def hdmi(self):
        return bool(HDMI_KALIBI.search(self.kart_id) or HDMI_KALIBI.search(self.surucu) or HDMI_KALIBI.search(self.ad))


_KART_RE = re.compile(r"^\s*(\d+)\s+\[(\S+)\s*\]:\s*(\S+)\s+-\s+(.*?)\s*$")
_PCM_RE = re.compile(r"^(\d+)-(\d+):")


def aygitlari_coz(kartlar_metni, pcm_metni):
    """/proc/asound/cards ve /proc/asound/pcm içeriği → [Aygit]."""
    kartlar = {}
    for satir in kartlar_metni.splitlines():
        m = _KART_RE.match(satir)
        if m:
            kartlar[int(m.group(1))] = (m.group(2), m.group(3), m.group(4))
    sonuc = []
    for satir in pcm_metni.splitlines():
        m = _PCM_RE.match(satir)
        if not m:
            continue
        kart, aygit = int(m.group(1)), int(m.group(2))
        if kart not in kartlar:
            continue
        kid, surucu, ad = kartlar[kart]
        sonuc.append(Aygit(kart, kid, surucu, ad, aygit, "playback" in satir, "capture" in satir))
    return sonuc


def aygitlari_oku(kok="/proc/asound"):
    try:
        with open(os.path.join(kok, "cards"), encoding="utf-8", errors="replace") as f:
            kartlar = f.read()
        with open(os.path.join(kok, "pcm"), encoding="utf-8", errors="replace") as f:
            pcm = f.read()
    except OSError:
        return []
    return aygitlari_coz(kartlar, pcm)


def mikrofon_bul(tercih=None, aygitlar=None):
    """Kullanılacak yakalama aygıtı (ALSA adı) ya da None. Ayarda verilmişse o (varlığı açılışta anlaşılır).

    Yalnız yakalama yapan kart (USB mikrofon) önce gelir. Hoparlörün takıldığı jak adaptörü (AB13X) de yakalama girişi
    gösterir ama ona mikrofon bağlı değildir; kart sırası açılışta değiştiği için ilk karta bakmak yetmez (yoksa
    adaptör dinlenir, hiçbir söz duyulmaz). Başka mikrofon yoksa yine o kullanılır."""
    if tercih:
        return tercih
    liste = list(aygitlar if aygitlar is not None else aygitlari_oku())
    calan = {a.kart for a in liste if a.calma}
    adaylar = [a for a in liste if a.yakalama]
    adaylar.sort(key=lambda a: (a.hdmi, a.kart in calan, a.surucu != "USB-Audio", a.kart, a.aygit))
    return adaylar[0].alsa if adaylar else None


def hoparlor_bul(tercih=None, aygitlar=None):
    """Kullanılacak çalma aygıtı ya da None. HDMI çıkışları (vc4hdmi) kendiliğinden seçilmez; USB ses kartı
    (sürücü USB-Audio: hoparlör jak adaptörü, USB hoparlör) önce gelir (0.7.0)."""
    if tercih:
        return tercih
    adaylar = [a for a in (aygitlar if aygitlar is not None else aygitlari_oku()) if a.calma and not a.hdmi]
    adaylar.sort(key=lambda a: (a.surucu != "USB-Audio", a.kart, a.aygit))
    return adaylar[0].alsa if adaylar else None


# ------------------------------------------------------------------ soyut uçlar

class Yakalayici:
    """Mikrofon: ac(), sonra kare() her çağrıda KARE_BAYT'lık PCM (None: akış bitti), kapat()."""

    async def ac(self):
        raise NotImplementedError

    async def kare(self):
        raise NotImplementedError

    async def kapat(self):
        pass


class Calici:
    """Hoparlör: cal(ses, basladi) sesi sonuna dek çalar (True) ya da kes() ile yarıda kalır (False).
    basladi(bas): ilk örneğin hoparlörden çıktığı an (time.monotonic()); ağız zarfı buna hizalanır."""

    async def cal(self, ses, basladi=None, etiket="yanit"):
        raise NotImplementedError

    async def kes(self):
        pass

    async def kapat(self):
        pass


# ------------------------------------------------------------------ sahte uçlar (donanımsız)

class SahteYakalayici(Yakalayici):
    """WAV dosyasından (16 kHz, mono, 16 bit) kare kare okur. gercek_zaman: kareler 32 ms arayla gelir."""

    def __init__(self, yol, gercek_zaman=False):
        self.yol = yol
        self.gercek_zaman = gercek_zaman
        self._pcm = b""
        self._i = 0
        self._t0 = None

    async def ac(self):
        try:
            with wave.open(self.yol, "rb") as w:
                if w.getnchannels() != 1 or w.getsampwidth() != 2 or w.getframerate() != YAKALAMA_HIZI:
                    raise SesUcuHatasi(f"WAV 16 kHz, mono, 16 bit olmalı ({w.getframerate()} Hz, "
                                       f"{w.getnchannels()} kanal, {8 * w.getsampwidth()} bit)")
                self._pcm = w.readframes(w.getnframes())
        except (OSError, wave.Error, EOFError) as e:
            raise MikrofonYok(f"WAV okunamadı: {e}") from None
        self._i, self._t0 = 0, time.monotonic()

    async def kare(self):
        if self._i >= len(self._pcm):
            return None
        k = self._pcm[self._i:self._i + KARE_BAYT]
        self._i += KARE_BAYT
        if len(k) < KARE_BAYT:
            k += b"\0" * (KARE_BAYT - len(k))
        if self.gercek_zaman:
            hedef = self._t0 + self._i / 2 / YAKALAMA_HIZI
            await asyncio.sleep(max(0.0, hedef - time.monotonic()))
        return k


class SahteCalici(Calici):
    """Hoparlör yerine diske yazar: <klasör>/<sıra>-<etiket>.mp3 (+ çözüldüyse .wav). gercek_zaman: sesin
    süresi kadar bekler (yüz konuşur gibi görünür); değilse hemen döner."""

    def __init__(self, klasor=None, gercek_zaman=True):
        self.klasor = klasor
        self.gercek_zaman = gercek_zaman
        self.calinan = []                # [{"dosya", "sure_sn", "zarf", "kesildi"}]
        self._kes = asyncio.Event()

    async def cal(self, ses, basladi=None, etiket="yanit"):
        no = len(self.calinan)
        dosya = None
        if self.klasor:
            os.makedirs(self.klasor, exist_ok=True)
            dosya = os.path.join(self.klasor, f"{no:03d}-{etiket}.mp3")
            with open(dosya, "wb") as f:
                f.write(ses.mp3)
            if ses.pcm:
                wav_yaz(dosya[:-4] + ".wav", ses.pcm, ses.hiz)
        self._kes.clear()
        bas = time.monotonic()
        if basladi:
            basladi(bas)
        kesildi = False
        if self.gercek_zaman and ses.sure_sn > 0:
            try:
                await asyncio.wait_for(self._kes.wait(), ses.sure_sn)
                kesildi = True
            except asyncio.TimeoutError:
                pass
        self.calinan.append({"dosya": dosya, "sure_sn": round(ses.sure_sn, 2), "zarf": len(ses.zarf),
                             "kesildi": kesildi, "hata": ses.hata})
        return not kesildi

    async def kes(self):
        self._kes.set()


# ------------------------------------------------------------------ ALSA uçları

class AlsaYakalayici(Yakalayici):
    """arecord ile yakalama."""

    def __init__(self, aygit, arecord="arecord"):
        self.aygit = aygit
        self.arecord = arecord
        self._p = None

    async def ac(self):
        if not self.aygit:
            raise MikrofonYok("yakalama aygıtı yok")
        try:
            self._p = await asyncio.create_subprocess_exec(
                self.arecord, "-q", "-D", self.aygit, "-f", "S16_LE", "-r", str(YAKALAMA_HIZI), "-c", "1",
                "-t", "raw", stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
        except FileNotFoundError:
            raise MikrofonYok("arecord yok (apt install alsa-utils)") from None
        await asyncio.sleep(0.3)
        if self._p.returncode is not None:
            hata = (await self._p.stderr.read()).decode("utf-8", "replace").strip()
            self._p = None
            raise MikrofonYok(f"arecord açılamadı: {hata[:160]}")

    async def kare(self):
        if self._p is None:
            return None
        try:
            return await self._p.stdout.readexactly(KARE_BAYT)
        except asyncio.IncompleteReadError:
            return None

    async def kapat(self):
        p, self._p = self._p, None
        if p is not None and p.returncode is None:
            p.terminate()
            try:
                await asyncio.wait_for(p.wait(), 2)
            except asyncio.TimeoutError:
                p.kill()


def zil_sesi(yol=None, hiz=CALMA_HIZI):
    """Zamanlayıcı/alarm zili: `yol` (16 bit WAV) varsa o, yoksa sentetik iki tonlu bip (numpy; 1,2 sn'lik desen:
    880 Hz + 1320 Hz, 0,15 sn açık, 0,1 sn ara, iki kez, sonra 0,8 sn sessiz). Döner: CozulmusSes (mp3 boş)."""
    if yol and os.path.exists(yol):
        try:
            with wave.open(yol, "rb") as w:
                if w.getsampwidth() == 2 and w.getnchannels() == 1:
                    pcm, h = w.readframes(w.getnframes()), w.getframerate()
                    return CozulmusSes(b"", pcm, h, len(pcm) / 2 / h, zarf_hesapla(pcm, h))
        except (OSError, wave.Error, EOFError):
            pass
    import numpy as np
    t = np.arange(int(0.15 * hiz)) / hiz
    bip = 0.35 * np.sin(2 * np.pi * 880 * t) + 0.15 * np.sin(2 * np.pi * 1320 * t)
    kenar = np.minimum(1.0, np.minimum(t, t[::-1]) / 0.01)          # 10 ms yumuşak giriş/çıkış (çıt olmasın)
    bip = bip * kenar
    ara = np.zeros(int(0.10 * hiz))
    desen = np.concatenate([bip, ara, bip, np.zeros(int(0.80 * hiz))])
    pcm = (desen * 32767).astype("<i2").tobytes()
    return CozulmusSes(b"", pcm, hiz, len(pcm) / 2 / hiz, zarf_hesapla(pcm, hiz))


class ZilCalici:
    """Zili hoparlörden döngüyle çalar (aplay; ayrı iş parçacığı, eşzamansız olmayan ekran servisi için).
    Hoparlör yoksa hiçbir şey çalmaz ("hoparlör yok" döner). aygit_bulucu() her baslat()ta yeniden bakılır (hoparlör
    sonradan takılabilir). aplay erken biterse (aygıtta o an SENSEI'nin sesi çalıyor, USB koptu) durdurulana dek
    YENIDEN_SN'de bir yeniden açılır: alarm sessiz kalmasın. aplay açık kalıp okumayı bırakırsa (yazma TAKILMA_SN dönmez)
    öldürülür, aynı yeniden deneme yürür."""

    YENIDEN_SN = 1.0
    TAKILMA_SN = 5.0                                          # olağan yazma en çok bir aplay dönemi (ms'ler) bekler

    def __init__(self, aygit_bulucu=None, ses=None, popen=None, kayit=None, aplay="aplay"):
        import subprocess
        import threading
        self._threading = threading
        self.aygit_bulucu = aygit_bulucu or hoparlor_bul
        self.ses = ses
        self.popen = popen or subprocess.Popen
        self.kayit = kayit or (lambda m: print(m, flush=True))
        self.aplay = aplay
        self._dur = threading.Event()
        self._is = None
        self._p = None
        self.son_not = ""

    @property
    def caliyor(self):
        return self._is is not None and self._is.is_alive()

    def baslat(self):
        if self.caliyor:
            return "zaten çalıyor"
        aygit = self.aygit_bulucu()
        if not aygit:
            self.son_not = "hoparlör yok: zil sessiz (yalnız ekran)"
            return self.son_not
        if self.ses is None:
            self.ses = zil_sesi()
        self._dur.clear()
        self._is = self._threading.Thread(target=self._calis, args=(aygit,), name="zil", daemon=True)
        self._is.start()
        self.son_not = f"zil çalıyor ({aygit})"
        return self.son_not

    def _calis(self, aygit):
        bildirildi = False
        while not self._dur.is_set():
            if not self._bir_kez(aygit) or self._dur.is_set():
                return
            if not bildirildi:
                bildirildi = True
                self.kayit(f"zil: ses çıkışı kapandı ya da meşgul ({aygit}); yeniden deneniyor")
            self._dur.wait(self.YENIDEN_SN)
            aygit = self.aygit_bulucu() or aygit

    def _bir_kez(self, aygit):
        """aplay'i açar, durdurulana ya da aplay bitene dek besler. False: aplay hiç açılamadı (yeniden denenmez)."""
        import subprocess
        try:
            p = self._p = self.popen([self.aplay, "-q", "-D", aygit, "-t", "raw", "-f", "S16_LE", "-r",
                                      str(self.ses.hiz), "-c", "1", "-"], stdin=subprocess.PIPE,
                                     stderr=subprocess.DEVNULL)
        except OSError as e:
            self.kayit(f"zil: aplay açılamadı ({e})")
            return False
        bitti, son = self._threading.Event(), [time.monotonic()]

        def bekci():
            while not bitti.wait(self.TAKILMA_SN / 5):
                if time.monotonic() - son[0] > self.TAKILMA_SN:
                    try:
                        p.kill()                              # borunun okuyan ucu kapanır, takılı yazma BrokenPipe ile döner
                    except OSError:
                        pass
                    return
        self._threading.Thread(target=bekci, name="zil-bekci", daemon=True).start()
        try:
            while not self._dur.is_set():
                for i in range(0, len(self.ses.pcm), 4096):
                    if self._dur.is_set():
                        break
                    p.stdin.write(self.ses.pcm[i:i + 4096])
                    son[0] = time.monotonic()
                p.stdin.flush()
        except (BrokenPipeError, ValueError, OSError):
            pass
        finally:
            bitti.set()
            try:
                p.terminate()
            except OSError:
                pass
        return True

    def durdur(self):
        self._dur.set()
        p = self._p
        if p is not None:
            try:
                p.terminate()
            except OSError:
                pass
        if self._is is not None:
            self._is.join(timeout=2)
        self._is = self._p = None


class AlsaCalici(Calici):
    """aplay ile çalma (mpg123 ile çözülmüş PCM). aplay sesin süresi + CALMA_EK_SN içinde bitmezse öldürülür
    (SesUcuHatasi): takılan bir aygıt çalma sırasını sonsuza dek tutmasın.
    gecikme_sn: yazmaya başlamakla sesin duyulması arasındaki tahmini gecikme (donanımla ayarlanacak)."""

    def __init__(self, aygit, aplay="aplay", gecikme_sn=0.1):
        self.aygit = aygit
        self.aplay = aplay
        self.gecikme_sn = gecikme_sn
        self._p = None

    async def cal(self, ses, basladi=None, etiket="yanit"):
        if not self.aygit:
            raise HoparlorYok("çalma aygıtı yok")
        if not ses.pcm:
            raise SesUcuHatasi(ses.hata or "ses çözülemedi")
        try:
            p = self._p = await asyncio.create_subprocess_exec(
                self.aplay, "-q", "-D", self.aygit, "-t", "raw", "-f", "S16_LE", "-r", str(ses.hiz), "-c", "1", "-",
                stdin=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
        except FileNotFoundError:
            raise HoparlorYok("aplay yok (apt install alsa-utils)") from None
        if basladi:
            basladi(time.monotonic() + self.gecikme_sn)

        async def besle():
            try:
                for i in range(0, len(ses.pcm), 8192):
                    p.stdin.write(ses.pcm[i:i + 8192])
                    await p.stdin.drain()
                p.stdin.close()
            except (BrokenPipeError, ConnectionResetError):
                pass
            await p.wait()
        try:
            await asyncio.wait_for(besle(), ses.sure_sn + CALMA_EK_SN)
        except asyncio.TimeoutError:
            raise SesUcuHatasi("aplay takıldı (ses aygıtı yanıt vermiyor)") from None
        finally:
            self._p = None
            if p.returncode is None:             # takıldı ya da görev iptal edildi: aplay arkada kalmasın
                try:
                    p.kill()
                except ProcessLookupError:
                    pass
        if p.returncode not in (0, -15, -9):
            hata = (await p.stderr.read()).decode("utf-8", "replace").strip()
            raise SesUcuHatasi(f"aplay hata verdi ({p.returncode}): {hata[:160]}")
        return p.returncode == 0

    async def kes(self):
        p = self._p
        if p is not None and p.returncode is None:
            p.terminate()
