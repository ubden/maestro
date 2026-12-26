"""/dev/fb0 yazıcısı: RGB görüntüyü panelin piksel biçimine çevirir, yalnız değişen bölgeyi yazar.

Neden pwrite, neden satır satır:
  ili9486 bir SPI DRM sürücüsüdür; /dev/fb0 DRM'in fbdev öykünmesidir. write() ile yazılan
  bayt aralığı çekirdekte "hasar" (damage) dikdörtgenine çevrilir ve yalnız o dikdörtgen SPI
  ile panele gönderilir. Tek satırlık bir yazımda çekirdek yatay aralığı da daraltır; çok
  satırlık yazımda tüm satır genişliğini gönderir. Bu yüzden dar bir bölgeyi satır satır,
  tam genişlikli bir bandı tek seferde yazıyoruz. SPI ~2,2 MB/sn: tam ekran ~140 ms.

Çekirdek tuzağı (drm_fb_helper_memory_range_to_clip): tek satırlık yazım satırın tam sonunda
bitiyorsa x2 sıfıra düşer ve güncelleme kaybolabilir. Sağ kenara değen bölgeleri bu yüzden
tam genişlikli ve en az iki satırlı yazıyoruz.

G/Ç hatası (0.5.1): pwrite kısa yazarsa kalan baytlar yazılır, hiç yazamazsa OSError. Hata olursa çağıran
(uygulama.gonder) gecersiz() ile sonraki kareyi tam gönderir ve art arda hatalarda yeniden_ac() ile aygıtı
kapatıp yeniden açar.
"""

import errno
import fcntl
import os
import struct
import time

import numpy as np

FBIOGET_VSCREENINFO = 0x4600
BANT_BOSLUGU = 6  # bu kadar satırdan yakın değişiklikler aynı banda katılır
# Bundan çok satır değiştiyse tam kare gönderilir. Satırlar hep tam genişlikte gittiği için SPI maliyeti
# değişen satır sayısıyla doğru orantılı (~0,44 ms/satır; tam kare 320 satır ≈ 140 ms): 120 satırlık bir göz
# kırpması bandı ~52 ms'de gider, tam kareye çevirmek 140 ms'ye çıkarırdı. Eşik yalnız ekranın çoğu
# değiştiğinde (sayfa geçişi) tek yazıma düşmek için var. Ölçüm: GELISTIRME.md "Ekran bütçesi".
TAM_KARE_ESIGI = 240


def _sysfs_oku(yol, varsayilan=None):
    try:
        with open(yol) as f:
            return f.read().strip()
    except OSError:
        return varsayilan


def _ekran_bilgisi(fd):
    """FBIOGET_VSCREENINFO'nun ilk 20 alanı (xres, yres, …, bpp, gri, r/g/b/saydam ofset-uzunluk-msb)."""
    return struct.unpack_from("20I", fcntl.ioctl(fd, FBIOGET_VSCREENINFO, bytes(160)))


class Cerceve:
    def __init__(self, aygit="/dev/fb0", renk_sirasi="RGB", ters=False):
        self.aygit = aygit
        self.fd = os.open(aygit, os.O_RDWR)
        (xres, yres, _xv, _yv, _xo, _yo, bpp, _gri,
         r_ofs, r_uz, _r_msb, g_ofs, g_uz, _g_msb, b_ofs, b_uz, _b_msb,
         _t_ofs, _t_uz, _t_msb) = _ekran_bilgisi(self.fd)
        if bpp != 16:
            raise RuntimeError(f"{aygit}: {bpp} bpp desteklenmiyor (yalnız 16 bpp RGB565)")
        ad = os.path.basename(aygit)
        stride = _sysfs_oku(f"/sys/class/graphics/{ad}/stride")
        self.stride = int(stride) if stride else xres * 2
        self.ad = _sysfs_oku(f"/sys/class/graphics/{ad}/name", "?")
        self.gen, self.yuk, self.bpp = xres, yres, bpp
        # Kanal yerleşimi donanımdan okunur (fbset: rgba 5/11,6/5,5/0)
        self.kanallar = {"r": (r_ofs, r_uz), "g": (g_ofs, g_uz), "b": (b_ofs, b_uz)}
        self.renk_sirasi = "RGB"
        self.ters = False
        self.ayarla(renk_sirasi, ters)
        self.ekran = None  # panelde olduğunu bildiğimiz içerik (uint16 HxW); None = bilinmiyor
        # yazim/piksel/bayt: pwrite sayısı ve hacmi; tam_kare: tam ekran gönderimi (ilk kare, geçersiz
        # kılma ya da eşik aşımı); esik_asimi: TAM_KARE_ESIGI'den çok satır değiştiği için tam kare;
        # kismi_kare: yalnız değişen bantların gittiği kare; satir: kısmi karelerde değişen satır toplamı;
        # kisa_yazim: pwrite'ın kısa yazıp kalanın ayrıca yazıldığı sayı; yeniden_acma: G/Ç hatası sonrası aygıt açma
        self.istatistik = {"yazim": 0, "piksel": 0, "bayt": 0, "tam_kare": 0, "esik_asimi": 0,
                           "kismi_kare": 0, "satir": 0, "kisa_yazim": 0, "yeniden_acma": 0}

    def ayarla(self, renk_sirasi="RGB", ters=False):
        self.renk_sirasi = "BGR" if str(renk_sirasi).upper() == "BGR" else "RGB"
        self.ters = bool(ters)
        self.gecersiz()

    def gecersiz(self):
        """Sonraki gönderimde tüm ekranın yeniden yazılmasını sağlar."""
        self.ekran = None

    def bilgi(self):
        return {
            "aygit": self.aygit, "ad": self.ad, "gen": self.gen, "yuk": self.yuk,
            "bpp": self.bpp, "stride": self.stride,
            "kanallar": {k: {"ofset": o, "uzunluk": u} for k, (o, u) in self.kanallar.items()},
            "renk_sirasi": self.renk_sirasi, "ters": self.ters,
        }

    def paketle(self, rgb):
        """HxWx3 uint8 RGB → HxW uint16 (panelin bit yerleşimine göre)."""
        kaynak_r, kaynak_b = (0, 2) if self.renk_sirasi == "RGB" else (2, 0)
        (ro, ru), (go, gu), (bo, bu) = self.kanallar["r"], self.kanallar["g"], self.kanallar["b"]
        r = rgb[..., kaynak_r].astype(np.uint16)
        g = rgb[..., 1].astype(np.uint16)
        b = rgb[..., kaynak_b].astype(np.uint16)
        v = ((r >> (8 - ru)) << ro) | ((g >> (8 - gu)) << go) | ((b >> (8 - bu)) << bo)
        if self.ters:
            v ^= 0xFFFF
        return v.astype("<u2", copy=False)

    def gonder(self, rgb):
        """Görüntüyü panele gönderir; yalnız değişen bantlar yazılır. Yazılan dikdörtgenleri döndürür."""
        yeni = self.paketle(rgb)
        if self.ekran is None:
            self._yaz(yeni, 0, 0, self.gen, self.yuk)
            self.ekran = yeni.copy()
            self.istatistik["tam_kare"] += 1
            return [(0, 0, self.gen, self.yuk)]
        fark = yeni != self.ekran
        satirlar = np.flatnonzero(fark.any(axis=1))
        if satirlar.size == 0:
            return []
        kopuk = np.flatnonzero(np.diff(satirlar) > BANT_BOSLUGU)
        baslar = np.concatenate(([satirlar[0]], satirlar[kopuk + 1]))
        sonlar = np.concatenate((satirlar[kopuk], [satirlar[-1]]))
        # Çok satır değiştiyse (ör. dakika değişimi, sayfa geçişi) tüm kareyi tek seferde gönder.
        if satirlar.size > TAM_KARE_ESIGI:
            self._yaz(yeni, 0, 0, self.gen, self.yuk)
            self.ekran = yeni.copy()
            self.istatistik["tam_kare"] += 1
            self.istatistik["esik_asimi"] += 1
            return [(0, 0, self.gen, self.yuk)]
        self.istatistik["kismi_kare"] += 1
        self.istatistik["satir"] += int(satirlar.size)
        yazilan = []
        for i, (y0, y1) in enumerate(zip(baslar.tolist(), sonlar.tolist())):
            # Her zaman TAM SATIR genişliği: dar dikdörtgen gönderimi panelde görüntüyü kaydırıyor
            # (saat "yamuk" görünüyordu; bellekteki kare düzgündü).
            x0, x1 = 0, self.gen
            if i:
                # Çekirdek bantları tek dikdörtgende birleştirmesin diye kısa ara
                time.sleep(0.004)
            kutu = self._yaz(yeni, x0, y0, x1, y1 + 1)
            bx0, by0, bx1, by1 = kutu
            self.ekran[by0:by1, bx0:bx1] = yeni[by0:by1, bx0:bx1]
            yazilan.append(kutu)
        return yazilan

    def _yaz(self, v, x0, y0, x1, y1):
        if x1 >= self.gen:
            # Sağ kenara değiyor: tam genişlik, en az iki satır (çekirdek tuzağı, üstte açıklama)
            x0, x1 = 0, self.gen
            if y1 - y0 < 2:
                if y1 < self.yuk:
                    y1 += 1
                else:
                    y0 -= 1
        if x0 == 0 and x1 == self.gen and self.stride == self.gen * 2:
            self._pwrite_tam(np.ascontiguousarray(v[y0:y1]).tobytes(), y0 * self.stride)
        else:
            blok = np.ascontiguousarray(v[y0:y1, x0:x1])
            for i in range(y1 - y0):
                self._pwrite_tam(blok[i].tobytes(), (y0 + i) * self.stride + x0 * 2)
        self.istatistik["yazim"] += 1
        self.istatistik["piksel"] += (x1 - x0) * (y1 - y0)
        self.istatistik["bayt"] += (x1 - x0) * (y1 - y0) * 2
        return (x0, y0, x1, y1)

    def _pwrite_tam(self, veri, ofset):
        """pwrite kısa yazabilir: kalan baytlar da yazılır. Hiç yazamazsa (0 bayt) OSError(EIO)."""
        kalan = memoryview(veri)
        while kalan:
            n = os.pwrite(self.fd, kalan, ofset)
            if n <= 0:
                raise OSError(errno.EIO, f"{self.aygit}: pwrite 0 bayt yazdı (ofset {ofset})")
            kalan = kalan[n:]
            ofset += n
            if kalan:
                self.istatistik["kisa_yazim"] += 1

    def yeniden_ac(self):
        """G/Ç hatasından sonra aygıtı kapatıp yeniden açar; sonraki kare tam gider. Ekran geometrisi değiştiyse
        RuntimeError (aygıt açık kalmaz; sonraki deneme yine dener). Açılamazsa OSError."""
        self.kapat()
        self.fd = -1
        self.ekran = None
        fd = os.open(self.aygit, os.O_RDWR)
        try:
            bilgi = _ekran_bilgisi(fd)
            if (bilgi[0], bilgi[1], bilgi[6]) != (self.gen, self.yuk, self.bpp):
                raise RuntimeError(f"{self.aygit}: ekran geometrisi değişti ({bilgi[0]}x{bilgi[1]} {bilgi[6]} bpp)")
        except BaseException:
            os.close(fd)
            raise
        self.fd = fd
        self.istatistik["yeniden_acma"] += 1

    def kapat(self):
        if self.fd < 0:
            return
        try:
            os.close(self.fd)
        except OSError:
            pass
