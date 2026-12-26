# -*- coding: utf-8 -*-
"""Maestro Pi'ye takılı USB kamera (2026-12-06): anlık görüntü, canlı görüntü ve nöbet kipinin kaynağı.

Neden: Fire TV'nin Android'i harici USB kamerayı kamera olarak görmeyi bıraktı (Camera2 listesi boş, 2026-12-06); kamera Pi'de
çalışıyor (UVC, /dev/video0). Pi kamerası varsa kamera işleri önce ondan yapılır, yoksa eskisi gibi televizyona düşülür.

Kurallar (sahibinin kararları): ağır paket yok (yalnız Pillow ve v4l2-ctl; ffmpeg ve numpy YOK); kamera YALNIZ bir iş isteyince
açılır (anlık görüntü, canlı pencere, nöbet), işi bitince ve tüketici kalmayınca kapanır; kayıt yok (nöbet olay kareleri hariç).
Tek yakalama süreci tüm tüketiciler arasında paylaşılır (canlı izleyici ile nöbet aynı anda çalışabilir; kamera iki kez açılmaz).

Bu modül ağ ve panel durumundan bağımsızdır: cihaz bulma, JPEG kare ayıklama, Pillow ile küçük gri kare ve hareket algılama
(ImageChops farkı), JPEG temizleme ve paylaşımlı yakalayıcı. Panel yapıştırıcısı tv_asama2'dedir.
"""
import asyncio
import io
import os
import time

SYS_KOK = "/sys/class/video4linux"
DEV_KOK = "/dev"
SOI = b"\xff\xd8\xff"
EOI = b"\xff\xd9"
TAMPON_EN_COK = 8 << 20                       # bozuk akışta tampon bu kadar büyürse sıfırlanır
KUCUK = (160, 90)                             # hareket algılama kare boyutu (gri)

# duyarlılık → (piksel farkı eşiği 0-255, değişen alan oranı). Düşük: yalnız büyük ve belirgin hareket; yüksek: küçük hareket.
# (piksel farkı eşiği, değişen piksel oranı). Geniş açılı kamerada insan karenin küçük bir parçasıdır; eski
# "orta" (24, %2) belirgin harekette bile tetiklenmiyordu. Oranlar 160x90 karede ~0,4% = ~58 piksel düzeyine indirildi.
ESIKLER = {"dusuk": (26, 0.012), "orta": (18, 0.004), "yuksek": (12, 0.002)}


def _al(o, k, v=""):
    return str((o or {}).get(k, v) or "")          # o: panel.ops_env() (ayar.harita: konsol, ops.env ve ortam birleşik)


def _sayi(s, v, alt, ust, tur=int):
    try:
        return max(alt, min(ust, tur(str(s).strip().replace(",", "."))))
    except (TypeError, ValueError):
        return v


def ayar(o=None):
    """ops.env (yoksa ortam): MAESTRO_KAMERA_KAYNAK (auto: Pi'de kamera varsa Pi, yoksa televizyon | pi | tv),
    MAESTRO_KAMERA_AYGIT (auto ya da /dev/videoN), MAESTRO_KAMERA_GENISLIK/_YUKSEKLIK (1280x720), MAESTRO_KAMERA_FPS (yakalama
    hızı, 1-30; varsayılan 8; kareler paylaşılır, tüketiciler kendi hızını seçer)."""
    k = _al(o, "MAESTRO_KAMERA_KAYNAK", "auto").strip().lower()
    return {"kaynak": k if k in ("auto", "pi", "tv") else "auto",
            "aygit": _al(o, "MAESTRO_KAMERA_AYGIT", "auto").strip() or "auto",
            "genislik": _sayi(_al(o, "MAESTRO_KAMERA_GENISLIK"), 1280, 320, 1920),
            "yukseklik": _sayi(_al(o, "MAESTRO_KAMERA_YUKSEKLIK"), 720, 240, 1080),
            "fps": _sayi(_al(o, "MAESTRO_KAMERA_FPS"), 8, 1, 30)}


def cihaz_bul(sys_kok=SYS_KOK, dev_kok=DEV_KOK):
    """Takılı UVC kameranın yakalama düğümü (/dev/videoN) ya da None. Düğümler: index 0 görüntü, index 1 üstveri; yalnız
    uvcvideo sürücüsünün index 0'ı alınır (Pi'nin kendi pispbe/rpi-hevc düğümleri kamera değildir)."""
    try:
        adlar = sorted(os.listdir(sys_kok), key=lambda a: (len(a), a))
    except OSError:
        return None
    for ad in adlar:
        if not ad.startswith("video") or not ad[5:].isdigit():
            continue
        try:
            with open(os.path.join(sys_kok, ad, "index"), encoding="ascii") as f:
                if f.read().strip() != "0":
                    continue
            surucu = os.path.basename(os.readlink(os.path.join(sys_kok, ad, "device", "driver")))
        except (OSError, ValueError):
            continue
        if surucu == "uvcvideo":
            yol = os.path.join(dev_kok, ad)
            return yol if os.path.exists(yol) else None
    return None


def aygit_sec(a, sys_kok=SYS_KOK, dev_kok=DEV_KOK):
    """Ayara göre aygıt: kaynak tv → None; aygıt elle verilmişse o; yoksa cihaz_bul."""
    if a["kaynak"] == "tv":
        return None
    if a["aygit"] != "auto":
        return a["aygit"] if os.path.exists(a["aygit"]) else None
    return cihaz_bul(sys_kok, dev_kok)


# ---------------------------------------------------------------------------------------------------- JPEG ve kare işleme
def kare_bol(tampon):
    """Ham MJPEG akışı → (tam kareler, kalan). Kare: FFD8FF ile başlar, sonraki FFD8FF'e kadar sürer, FFD9 ile biter (entropi
    verisinde FF hep 00 ile kaçar; FFD8FF kare başından başka yerde olmaz). Son (yarım olabilen) parça kalanda bekler."""
    t = bytes(tampon)
    konumlar, i = [], t.find(SOI)
    while i != -1:
        konumlar.append(i)
        i = t.find(SOI, i + 3)
    if not konumlar:
        return [], b""
    kareler = []
    for n in range(len(konumlar) - 1):
        k = t[konumlar[n]:konumlar[n + 1]]
        son = k.rfind(EOI)
        if son != -1 and len(k) - (son + 2) < 16:     # sonda birkaç dolgu baytı olabilir
            kareler.append(k[:son + 2])
    return kareler, t[konumlar[-1]:]


def jpeg_mi(b):
    return isinstance(b, (bytes, bytearray)) and len(b) >= 64 and bytes(b[:3]) == SOI and bytes(b[-2:]) == EOI


def jpeg_temizle(veri, kalite=85, en_genislik=None):
    """UVC MJPEG karelerinde Huffman tabloları olmayabilir (bazı görüntüleyiciler çözemez, Slack da); Pillow ile yeniden kodlanıp
    standart JPEG yapılır. Bozuk karede ValueError."""
    from PIL import Image
    try:
        im = Image.open(io.BytesIO(veri))
        im.load()
    except Exception as h:
        raise ValueError("kare çözülemedi: %s" % type(h).__name__) from None
    if im.mode != "RGB":
        im = im.convert("RGB")
    if en_genislik and im.width > en_genislik:
        im = im.resize((en_genislik, round(im.height * en_genislik / im.width)))
    c = io.BytesIO()
    im.save(c, "JPEG", quality=int(kalite))
    return c.getvalue()


def gri_kucuk(veri, boyut=KUCUK):
    """JPEG → küçük gri kare (draft kipiyle hızlı çözüm, kutu süzgeciyle gürültü azaltma). Bozuksa ValueError."""
    from PIL import Image
    try:
        im = Image.open(io.BytesIO(veri))
        im.draft("L", (boyut[0] * 2, boyut[1] * 2))
        return im.convert("L").resize(boyut, Image.BOX)
    except Exception as h:
        raise ValueError("kare çözülemedi: %s" % type(h).__name__) from None


def fark_orani(a, b, piksel_esik):
    """İki gri kare arasında farkı eşiği aşan piksellerin oranı. Ortalama parlaklık farkı (otomatik pozlama, ışık yanması) önce
    düşülür: tüm sahne bir anda aydınlansa da hareket sayılmaz."""
    from PIL import ImageChops, ImageStat
    kayma = round(ImageStat.Stat(a).mean[0] - ImageStat.Stat(b).mean[0])
    if kayma:
        tablo = [max(0, min(255, i + kayma)) for i in range(256)]
        b = b.point(tablo)
    h = ImageChops.difference(a, b).histogram()
    return sum(h[int(piksel_esik):]) / float(a.width * a.height)


class HareketAlgila:
    """Ardışık gri karelerin farkından hareket: oran eşiği art arda `art_arda` karede aşılırsa olay; olaydan sonra `soguma_sn`
    boyunca yenisi yok (tv_nobet ayarı: duyarlılık, soğuma). Durumu bellekte; karede kimlik ya da yüz tanıma yoktur."""

    def __init__(self, duyarlilik="orta", soguma_sn=30.0, art_arda=2):
        self.piksel, self.oran = ESIKLER.get(duyarlilik, ESIKLER["orta"])
        self.soguma_sn, self.art_arda = float(soguma_sn), int(art_arda)
        self.onceki, self.say, self.soguma_bitis, self.son_skor = None, 0, -1e18, 0.0

    def isle(self, gri, simdi):
        """Yeni kare. Döner: None | {"skor": 0-1, "an": simdi}."""
        onceki, self.onceki = self.onceki, gri
        if onceki is None or onceki.size != gri.size:
            return None
        self.son_skor = skor = fark_orani(onceki, gri, self.piksel)
        self.say = self.say + 1 if skor >= self.oran else 0
        if self.say >= self.art_arda and simdi >= self.soguma_bitis:
            self.say, self.soguma_bitis = 0, simdi + self.soguma_sn
            return {"skor": round(skor, 3), "an": simdi}
        return None


# ---------------------------------------------------------------------------------------------------- paylaşımlı yakalama
async def _surec_baslat(argv):
    return await asyncio.create_subprocess_exec(*argv, stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE,
                                                stderr=asyncio.subprocess.DEVNULL)


class Yakalayici:
    """v4l2-ctl ile tek MJPEG akışı; tüketici (anlık görüntü, canlı, nöbet) `ac(ad)` ile kaydolur, `birak(ad)` ile ayrılır. İlk
    tüketici akışı başlatır, sonuncusu ayrılınca DURDURMA_SN sonra akış kapanır (kamera boşuna açık kalmaz). Süreç ölürse (kablo
    çıkması, başka süreç kamerayı aldı) kısa beklemelerle yeniden denenir; `hata` bunu söyler, kare gelince temizlenir.
    En son kare `son`, sıra numarası `no` (tüketiciler yeni kareyi `sonraki` ile bekler); açılıştaki ISINMA_KARE kare (pozlama
    oturana dek soluk görüntü) atılır."""
    ISINMA_KARE = 6
    DURDURMA_SN = 4.0
    YENIDEN_SN = (2.0, 5.0, 15.0, 30.0)

    def __init__(self, aygit, genislik=1280, yukseklik=720, fps=8, baslat=None, saat=time.monotonic):
        self.aygit, self.genislik, self.yukseklik, self.fps = aygit, int(genislik), int(yukseklik), int(fps)
        self._baslat = baslat or _surec_baslat
        self._saat = saat
        self.son, self.no, self.an = b"", 0, 0.0
        self.hata, self.hata_an = "", None
        self.calisiyor = False
        self._tuketici = set()
        self._gorev = None
        self._durdurma = None
        self._ev = None
        self._surec = None

    def argv(self):
        return ["v4l2-ctl", "-d", self.aygit,
                "--set-fmt-video=width=%d,height=%d,pixelformat=MJPG" % (self.genislik, self.yukseklik),
                "--set-parm=%d" % self.fps, "--stream-mmap=3", "--stream-count=0", "--stream-to=-"]

    def tuketici_sayisi(self):
        return len(self._tuketici)

    def ac(self, ad):
        self._tuketici.add(ad)
        if self._durdurma is not None:
            self._durdurma.cancel()
            self._durdurma = None
        if self._gorev is None or self._gorev.done():
            self._ev = asyncio.Event()
            self._gorev = asyncio.ensure_future(self._calis())

    def birak(self, ad):
        self._tuketici.discard(ad)
        if not self._tuketici and self._gorev is not None and not self._gorev.done() and self._durdurma is None:
            self._durdurma = asyncio.ensure_future(self._gec_durdur())

    async def _gec_durdur(self):
        try:
            await asyncio.sleep(self.DURDURMA_SN)
        except asyncio.CancelledError:
            return
        self._durdurma = None
        if not self._tuketici:
            await self.durdur()

    async def durdur(self):
        g, self._gorev = self._gorev, None
        if self._durdurma is not None and self._durdurma is not asyncio.current_task():
            self._durdurma.cancel()
        self._durdurma = None
        if g is not None and not g.done():
            g.cancel()
            try:
                await g
            except (asyncio.CancelledError, Exception):
                pass
        self.calisiyor = False

    def _yayinla(self):
        ev, self._ev = self._ev, asyncio.Event()
        if ev is not None:
            ev.set()

    async def sonraki(self, no, zaman_asimi=5.0):
        """`no`'dan yeni bir kare gelene dek bekler. True: geldi; False: zaman aşımı ya da kamera başlatılamıyor."""
        son = self._saat() + zaman_asimi
        while self.no <= no:
            kalan = son - self._saat()
            if kalan <= 0 or self._gorev is None:
                return False
            ev = self._ev
            try:
                await asyncio.wait_for(ev.wait(), min(kalan, 1.0))
            except asyncio.TimeoutError:
                pass
        return True

    def _hata(self, neden):
        if not self.hata:
            self.hata_an = self._saat()
        self.hata = neden

    async def _calis(self):
        deneme = 0
        try:
            while self._tuketici:
                kare_aldi = False
                try:
                    self._surec = p = await self._baslat(self.argv())
                except (OSError, FileNotFoundError):
                    self._hata("kamera_acilamadi")
                    p = None
                if p is not None:
                    try:
                        kare_aldi = await self._oku(p)
                    finally:
                        self.calisiyor = False
                        try:
                            p.kill()
                        except (ProcessLookupError, OSError):
                            pass
                        try:
                            await asyncio.wait_for(p.wait(), 3)
                        except Exception:
                            pass
                        self._surec = None
                    self._hata("kamera_koptu" if kare_aldi else "kamera_acilamadi")
                deneme = 0 if kare_aldi else min(deneme + 1, len(self.YENIDEN_SN) - 1)
                if not self._tuketici:
                    break
                await asyncio.sleep(self.YENIDEN_SN[deneme])
        except asyncio.CancelledError:
            raise
        finally:
            self.calisiyor = False

    async def _oku(self, p):
        tampon, atilan, aldi = b"", 0, False
        while True:
            try:
                parca = await asyncio.wait_for(p.stdout.read(262144), 10)
            except asyncio.TimeoutError:
                return aldi                                  # 10 sn veri yok: takıldı, yeniden başlat
            if not parca:
                return aldi
            tampon += parca
            if len(tampon) > TAMPON_EN_COK:
                tampon = b""
                continue
            kareler, tampon = kare_bol(tampon)
            for k in kareler:
                atilan += 1
                if atilan <= self.ISINMA_KARE:
                    continue
                self.son, self.an = k, self._saat()
                self.no += 1
                self.hata, self.hata_an = "", None
                self.calisiyor, aldi = True, True
                self._yayinla()
