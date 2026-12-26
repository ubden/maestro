"""Veri toplayıcılar: Maestro sağlık yoklaması, ağ/Wi-Fi/internet, güç (vcgencmd), sistem ölçümleri.

Arka plan iş parçacıkları çoğu zaman uyur; ekran saniyede bir Durum nesnesini okur.
Uydurma veri yok: bilinmeyen alan None kalır, arayüz bunu "?" ya da "henüz yok" diye gösterir.
"""

import json
import os
import socket
import ssl
import subprocess
import threading
import time
import urllib.error
import urllib.request

from . import SURUM

KULLANICI_AJANI = f"SENSEI-ekran/{SURUM}"


class Durum:
    """İş parçacıklarının yazdığı, ekranın okuduğu paylaşılan durum (tek atamalar GIL ile atomik)."""

    def __init__(self):
        # Maestro
        self.maestro_bagli = None          # None: henüz denenmedi (maestro_url boşsa hiç denenmez)
        self.maestro_surum = None
        self.maestro_son_basari = None     # epoch sn
        self.maestro_son_deneme = None
        self.maestro_sonraki = None
        self.maestro_gecikme_ms = None
        self.maestro_hata = None
        self.maestro_url = None
        # Ağ
        self.internet = None
        self.arayuz = None
        self.ip = None
        self.wifi_ssid = None
        self.wifi_dbm = None
        # Güç
        self.guc_kod = None
        self.guc_ext5v = None
        self.guc_cekirdek_v = None

    def sozluk(self):
        return {k: v for k, v in vars(self).items()}


# ---------------------------------------------------------------- Maestro

def _hata_metni(e):
    if isinstance(e, urllib.error.HTTPError):
        return f"HTTP {e.code}"
    if isinstance(e, urllib.error.URLError):
        if not isinstance(e.reason, BaseException):
            return "bağlantı hatası"
        e = e.reason
    if isinstance(e, socket.gaierror):
        return "DNS çözülemedi"
    if isinstance(e, (TimeoutError, socket.timeout)):
        return "zaman aşımı"
    if isinstance(e, ConnectionRefusedError):
        return "bağlantı reddedildi"
    if isinstance(e, ssl.SSLError):
        return "TLS hatası"
    if isinstance(e, (ValueError, UnicodeDecodeError)):
        return "geçersiz yanıt"
    if isinstance(e, OSError):
        return "ağ hatası"
    return type(e).__name__


class MaestroYoklayici(threading.Thread):
    def __init__(self, durum, url, aralik_sn=30, zaman_asimi_sn=5):
        super().__init__(daemon=True, name="maestro")
        self.durum = durum
        self.url = url
        self.aralik = max(5, int(aralik_sn))
        self.zaman_asimi = zaman_asimi_sn
        self.simdi = threading.Event()
        durum.maestro_url = url

    def run(self):
        if not self.url:                   # adres tanımlı değil: Maestro'suz kullanım
            return
        while True:
            self.yokla()
            self.durum.maestro_sonraki = time.time() + self.aralik
            self.simdi.wait(self.aralik)
            self.simdi.clear()

    def yokla(self):
        d = self.durum
        d.maestro_son_deneme = time.time()
        try:
            istek = urllib.request.Request(
                self.url, headers={"User-Agent": KULLANICI_AJANI, "Accept": "application/json"})
            t0 = time.monotonic()
            with urllib.request.urlopen(istek, timeout=self.zaman_asimi) as yanit:
                govde = yanit.read(8192)
            d.maestro_gecikme_ms = int((time.monotonic() - t0) * 1000)
            veri = json.loads(govde.decode("utf-8"))
            if not isinstance(veri, dict):
                raise ValueError("nesne değil")
            if veri.get("ok") is True:
                d.maestro_surum = str(veri.get("surum") or "?")
                d.maestro_son_basari = time.time()
                d.maestro_hata = None
                d.maestro_bagli = True
            else:
                d.maestro_hata = "ok=false"
                d.maestro_bagli = False
        except Exception as e:  # her türlü hata "kopuk" demektir
            d.maestro_hata = _hata_metni(e)
            d.maestro_bagli = False


# ---------------------------------------------------------------- Ağ

def varsayilan_arayuz():
    try:
        with open("/proc/net/route") as f:
            next(f)
            for satir in f:
                alan = satir.split()
                if len(alan) > 2 and alan[1] == "00000000":
                    return alan[0]
    except (OSError, StopIteration):
        pass
    return None


def yerel_ip():
    """Varsayılan rotanın kaynak adresi (UDP connect paket göndermez)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("1.1.1.1", 53))
        return s.getsockname()[0]
    except OSError:
        return None
    finally:
        s.close()


def internet_var():
    for hedef in (("1.1.1.1", 443), ("8.8.8.8", 53), ("9.9.9.9", 443)):
        try:
            with socket.create_connection(hedef, timeout=3):
                return True
        except OSError:
            continue
    return False


def wifi_dbm(arayuz="wlan0"):
    try:
        with open("/proc/net/wireless") as f:
            for satir in f:
                if satir.strip().startswith(arayuz + ":"):
                    alan = satir.split()
                    return int(float(alan[3]))
    except (OSError, ValueError, IndexError):
        pass
    return None


def wifi_ssid():
    """Bağlı ağın SSID'si (nmcli; tarama başlatmaz)."""
    try:
        cikti = subprocess.run(
            ["nmcli", "-t", "-f", "ACTIVE,SSID", "dev", "wifi", "list", "--rescan", "no"],
            capture_output=True, text=True, timeout=5).stdout
        for satir in cikti.splitlines():
            if satir.startswith("yes:"):
                return satir[4:].replace("\\:", ":").replace("\\\\", "\\") or None
    except (OSError, subprocess.SubprocessError):
        pass
    return None


def sinyal_seviyesi(dbm):
    if dbm is None:
        return 0
    if dbm >= -55:
        return 4
    if dbm >= -65:
        return 3
    if dbm >= -75:
        return 2
    if dbm >= -85:
        return 1
    return 0


class AgIzleyici(threading.Thread):
    def __init__(self, durum, aralik_sn=10):
        super().__init__(daemon=True, name="ag")
        self.durum = durum
        self.aralik = aralik_sn
        self._son_ssid = 0.0

    def run(self):
        while True:
            try:
                self.olc()
            except Exception as e:
                print(f"ağ ölçümü hatası: {e}", flush=True)
            time.sleep(self.aralik)

    def olc(self):
        d = self.durum
        d.arayuz = varsayilan_arayuz()
        d.ip = yerel_ip() if d.arayuz else None
        d.wifi_dbm = wifi_dbm("wlan0")
        simdi = time.monotonic()
        if d.wifi_dbm is None:
            d.wifi_ssid = None
        elif d.wifi_ssid is None or simdi - self._son_ssid > 30:
            d.wifi_ssid = wifi_ssid()
            self._son_ssid = simdi
        d.internet = True if d.maestro_bagli else internet_var()


# ---------------------------------------------------------------- Güç

GUC_BITLERI = {
    0: "DÜŞÜK VOLTAJ",
    1: "FREKANS SINIRI",
    2: "KISITLAMA",
    3: "SICAKLIK SINIRI",
}


def guc_coz(kod):
    """vcgencmd get_throttled kodu → (şu anki sorunlar, açılıştan beri olmuş sorunlar)."""
    if kod is None:
        return None, None
    simdi = [ad for bit, ad in GUC_BITLERI.items() if kod & (1 << bit)]
    gecmis = [ad for bit, ad in GUC_BITLERI.items() if kod & (1 << (bit + 16))]
    return simdi, gecmis


def _vcgencmd(*arg):
    try:
        return subprocess.run(["vcgencmd", *arg], capture_output=True, text=True, timeout=3).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def _volt(metin):
    # "EXT5V_V volt(24)=4.87894000V" ya da "volt=0.9369V"
    try:
        return float(metin.rsplit("=", 1)[1].rstrip("V"))
    except (IndexError, ValueError):
        return None


class GucIzleyici(threading.Thread):
    def __init__(self, durum, aralik_sn=30):
        super().__init__(daemon=True, name="guc")
        self.durum = durum
        self.aralik = aralik_sn

    def run(self):
        while True:
            self.olc()
            time.sleep(self.aralik)

    def olc(self):
        d = self.durum
        cikti = _vcgencmd("get_throttled")
        try:
            d.guc_kod = int(cikti.split("=")[1], 16)
        except (IndexError, ValueError):
            d.guc_kod = None
        d.guc_ext5v = _volt(_vcgencmd("pmic_read_adc", "EXT5V_V"))
        d.guc_cekirdek_v = _volt(_vcgencmd("measure_volts", "core"))


# ---------------------------------------------------------------- Sistem

def _oku(yol):
    try:
        with open(yol, "rb") as f:
            return f.read().decode("utf-8", "replace").strip("\x00\n ")
    except OSError:
        return None


class SistemOlcer:
    """İstendiğinde ölçer, sonucu 2 sn önbellekte tutar (sistem sayfası saniyede bir çizilir)."""

    def __init__(self):
        self._son = None
        self._t = 0.0
        self._onceki_cpu = None
        self._onceki_surec = None
        self.tik = os.sysconf("SC_CLK_TCK")
        model = _oku("/proc/device-tree/model") or "?"
        self.model = model.replace("Raspberry Pi", "Pi").replace(" Model", "").replace(" Rev ", " r")
        self.cekirdek = os.uname().release.split("+")[0]
        self.ad = socket.gethostname()
        # İlk örnekler hemen alınır: sayfaya ilk geçişte de yüzde gösterilebilsin
        self._cpu_ornek()
        self.surec()

    def _cpu_ornek(self):
        """Son örnekten beri tüm sistem CPU yüzdesi (ilk çağrıda None)."""
        try:
            with open("/proc/stat") as f:
                deger = [int(v) for v in f.readline().split()[1:9]]
        except (OSError, ValueError):
            return None
        bos, toplam = deger[3] + deger[4], sum(deger)
        yuzde = None
        if self._onceki_cpu:
            dt = toplam - self._onceki_cpu[0]
            if dt > 0:
                yuzde = 100.0 * (1 - (bos - self._onceki_cpu[1]) / dt)
        self._onceki_cpu = (toplam, bos)
        return yuzde

    def surec_toplam(self):
        """Süreç başından beri: (CPU sn, yaş sn, RSS MB). Ortalama CPU% = 100*cpu/yaş."""
        try:
            with open("/proc/self/stat") as f:
                alan = f.read().rsplit(")", 1)[1].split()
            cpu_sn = (int(alan[11]) + int(alan[12])) / self.tik
            yas = float(_oku("/proc/uptime").split()[0]) - int(alan[19]) / self.tik
        except (OSError, IndexError, ValueError, AttributeError):
            return None, None, None
        rss = None
        for satir in (_oku("/proc/self/status") or "").splitlines():
            if satir.startswith("VmRSS:"):
                rss = int(satir.split()[1]) / 1024
        return cpu_sn, yas, rss

    def surec(self):
        """Bu sürecin CPU yüzdesi (son ölçümden beri) ve RSS (MB)."""
        try:
            with open("/proc/self/stat") as f:
                alan = f.read().rsplit(")", 1)[1].split()
            cpu_sn = (int(alan[11]) + int(alan[12])) / self.tik
        except (OSError, IndexError, ValueError):
            return None, None
        simdi = time.monotonic()
        yuzde = None
        if self._onceki_surec:
            dt = simdi - self._onceki_surec[0]
            if dt > 0:
                yuzde = 100.0 * (cpu_sn - self._onceki_surec[1]) / dt
        self._onceki_surec = (simdi, cpu_sn)
        rss = None
        for satir in (_oku("/proc/self/status") or "").splitlines():
            if satir.startswith("VmRSS:"):
                rss = int(satir.split()[1]) / 1024
        return yuzde, rss

    def olc(self):
        simdi = time.monotonic()
        if self._son and simdi - self._t < 2.0:
            return self._son
        s = {"ad": self.ad, "model": self.model, "cekirdek": self.cekirdek}
        s["cpu"] = self._cpu_ornek()
        s["yuk"] = os.getloadavg()
        t = _oku("/sys/class/thermal/thermal_zone0/temp")
        s["sicaklik"] = int(t) / 1000 if t and t.isdigit() else None
        bellek = {}
        for satir in (_oku("/proc/meminfo") or "").splitlines():
            ad, _, deger = satir.partition(":")
            if ad in ("MemTotal", "MemAvailable"):
                bellek[ad] = int(deger.split()[0]) / 1024
        if len(bellek) == 2:
            s["bellek_top_mb"] = bellek["MemTotal"]
            s["bellek_kul_mb"] = bellek["MemTotal"] - bellek["MemAvailable"]
        st = os.statvfs("/")
        s["disk_top_gb"] = st.f_blocks * st.f_frsize / 2 ** 30     # GiB (df -h ile aynı)
        s["disk_kul_gb"] = (st.f_blocks - st.f_bfree) * st.f_frsize / 2 ** 30
        u = _oku("/proc/uptime")
        s["calisma_sn"] = float(u.split()[0]) if u else None
        s["surec_cpu"], s["surec_mb"] = self.surec()
        self._son, self._t = s, simdi
        return s


# ---------------------------------------------------------------- Biçim

def sure_metni(sn):
    if sn is None:
        return "?"
    sn = int(sn)
    gun, sn = divmod(sn, 86400)
    saat, sn = divmod(sn, 3600)
    dk = sn // 60
    if gun:
        return f"{gun} gün {saat} sa"
    if saat:
        return f"{saat} sa {dk} dk"
    return f"{dk} dk"


def once_metni(sn):
    sn = max(0, int(sn))
    if sn < 60:
        return f"{sn} sn önce"
    if sn < 3600:
        return f"{sn // 60} dk önce"
    if sn < 86400:
        return f"{sn // 3600} sa önce"
    return f"{sn // 86400} gün önce"
