"""Wi-Fi: NetworkManager (nmcli) ile tarama, kayıtlı ağlar, unutma ve GÜVENLİ GEÇİŞ (Pillow'suz).

Güvenli geçiş (baglan / yeniden_baglan), cihaza uzaktan erişimi koparmamak için:

  1. Bağlı ağın profili (eski) not edilir. Eski profil hiçbir durumda silinmez ve değiştirilmez.
  2. NetworkManager "checkpoint"i alınır (wlan0, CHECKPOINT_SN): bu süreç ölse bile NM, checkpoint yok edilmezse
     süre dolunca KENDİSİ eski duruma döner ve yeni eklenen profili siler (DELETE_NEW_CONNECTIONS). Checkpoint
     alınamazsa (yetki yok) yalnız aşağıdaki elle dönüşle sürülür.
  3. Yeni ağ için profil eklenir (yalnız ağ seçilip parola girildiyse; parola komut satırına değil, /run/sensei'de
     0600 geçici dosyaya yazılır ve nmcli'ye `passwd-file` ile verilir, hemen silinir), `nmcli con up` çalışır.
  4. GECIS_SN (45 sn) içinde: etkinleşme + IPv4 adresi + internet (TCP 1.1.1.1:443 …) ya da Maestro sağlık ucu.
  5. Doğrulanırsa checkpoint yok edilir: yeni profil kalır (autoconnect, eski profillerden yüksek öncelik);
     doğrulanamazsa checkpoint geri alınır (NM eski profili yeniden etkinleştirir, yeni profili siler), eski
     profil etkin değilse ayrıca `nmcli con up <eski>`; yeni profil kaldıysa silinir.

Sonuç: "baglandi" | "geri_donuldu" ("Bağlanamadı, eski ağa dönüldü") | "donulemedi" (eski ağa da dönülemedi; NM
kendi otomatik bağlanmasıyla dener) | "hata" (başlamadan: ör. yetki). Parola hiçbir sonuca, günlüğe yazılmaz.

Yetki: servis kullanıcısı için polkit kuralı sistem/50-sensei.rules (kur.sh kurar).

Komut satırı (cihazda, servis kullanıcısıyla; sınama ve tanı):
  python3 -m sensei.wifi durum | tara | kayitli
  python3 -m sensei.wifi kuru                         # yetkiler, checkpoint al/yok et, sahte profil ekle/sil (ağ değişmez)
  python3 -m sensei.wifi yeniden-baglan --sonuc F     # bağlı ağa güvenli yeniden bağlan; sonuç JSON F'ye
  python3 -m sensei.wifi dene-yok-ag --sonuc F        # var olmayan gizli ağa geçmeyi dener → eski ağa dönmeli
"""

import json
import os
import re
import secrets
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from dataclasses import asdict, dataclass, field

from . import ayar as ayar_modulu

ARAYUZ = "wlan0"
GECIS_SN = 45.0                  # yeni ağı doğrulama süresi (etkinleşme + IP + internet)
CHECKPOINT_SN = 150              # NM'nin kendiliğinden geri alma süresi (süreç ölürse güvenlik ağı)
DONUS_SN = 40.0                  # eski ağın yeniden etkinleşmesini bekleme
NM = "org.freedesktop.NetworkManager"
NM_YOL = "/org/freedesktop/NetworkManager"
CP_SIL_YENI = 0x02               # NM_CHECKPOINT_CREATE_FLAG_DELETE_NEW_CONNECTIONS
PROFIL_ONEK = "sensei-"
PAROLA_EN_AZ, PAROLA_EN_COK = 8, 63          # WPA parola (ASCII 32..126)
KILIT_YOLU = "/run/sensei/wifi.kilit"


# ---------------------------------------------------------------- nmcli çıktısı

def alanlari_bol(satir):
    """nmcli -t satırı → alanlar (kaçışlı '\\:' ve '\\\\' çözülür)."""
    alanlar, parca, i = [], [], 0
    while i < len(satir):
        c = satir[i]
        if c == "\\" and i + 1 < len(satir):
            parca.append(satir[i + 1])
            i += 2
            continue
        if c == ":":
            alanlar.append("".join(parca))
            parca = []
        else:
            parca.append(c)
        i += 1
    alanlar.append("".join(parca))
    return alanlar


def kacis_coz(deger):
    """nmcli -g tek alan çıktısındaki kaçışları çözer."""
    return re.sub(r"\\(.)", r"\1", deger)


def guvenlik_turu(sec):
    """nmcli SECURITY → "acik" | "psk" | "sae" | "kurumsal" | "wep"."""
    parca = (sec or "").upper().replace("--", " ").split()
    if not parca or parca == ["OWE"]:
        return "acik"
    if any("802.1X" in p or "EAP" in p for p in parca):
        return "kurumsal"
    wpa = [p for p in parca if p.startswith("WPA")]
    if wpa:
        return "sae" if wpa == ["WPA3"] else "psk"      # yalnız WPA3: SAE; WPA2/WPA3 geçiş ağı wpa-psk ile bağlanır
    if "WEP" in parca:
        return "wep"
    return "psk"


@dataclass
class Ag:
    ssid: str
    sinyal: int                  # 0..100 (nmcli SIGNAL)
    guvenlik: str                # nmcli SECURITY (ham)
    tur: str                     # guvenlik_turu
    bagli: bool = False
    kayitli: bool = False
    kanal: str = ""


TUR_SIRASI = ("acik", "wep", "psk", "sae", "kurumsal")     # güvenlik türü, gevşekten sıkıya


def tarama_coz(cikti):
    """`nmcli -t -f IN-USE,SSID,SIGNAL,SECURITY,CHAN dev wifi list` → [Ag]; SSID başına tek kayıt, sinyal sırasıyla.
    Sinyal ve kanal en güçlü yayından, güvenlik EN SIKI olandan alınır: parolalı bir ağın aynı adlı açık ikizi daha
    güçlü yayınlansa da ağ "açık" görünmez. Gizli (adsız) ağlar atlanır."""
    agl = {}
    for satir in (cikti or "").splitlines():
        if not satir.strip():
            continue
        a = alanlari_bol(satir)
        if len(a) < 5:
            continue
        kullanimda, ssid, sinyal, sec, kanal = a[0], a[1], a[2], a[3], a[4]
        if not ssid:
            continue
        try:
            sinyal = max(0, min(100, int(sinyal)))
        except ValueError:
            sinyal = 0
        yeni = Ag(ssid, sinyal, sec, guvenlik_turu(sec), kullanimda.strip() == "*", False, kanal)
        eski = agl.get(ssid)
        if eski is None:
            agl[ssid] = yeni
        else:
            eski.bagli = eski.bagli or yeni.bagli
            fark = TUR_SIRASI.index(yeni.tur) - TUR_SIRASI.index(eski.tur)
            if fark > 0 or (fark == 0 and yeni.sinyal > eski.sinyal):
                eski.guvenlik, eski.tur = yeni.guvenlik, yeni.tur
            if yeni.sinyal > eski.sinyal:
                eski.sinyal, eski.kanal = yeni.sinyal, yeni.kanal
    return sorted(agl.values(), key=lambda g: (not g.bagli, -g.sinyal, g.ssid.lower()))


@dataclass
class Profil:
    ad: str
    uuid: str
    ssid: str = ""
    oncelik: int = 0
    otomatik: bool = True
    aktif: bool = False


def profiller_coz(cikti):
    """`nmcli -t -f NAME,UUID,TYPE,AUTOCONNECT,AUTOCONNECT-PRIORITY,DEVICE con show` → Wi-Fi profilleri."""
    sonuc = []
    for satir in (cikti or "").splitlines():
        a = alanlari_bol(satir)
        if len(a) < 6 or a[2] not in ("802-11-wireless", "wifi"):
            continue
        try:
            oncelik = int(a[4])
        except ValueError:
            oncelik = 0
        sonuc.append(Profil(a[0], a[1], "", oncelik, a[3] == "yes", bool(a[5])))
    return sonuc


def parola_gecerli(parola):
    return (isinstance(parola, str) and PAROLA_EN_AZ <= len(parola) <= PAROLA_EN_COK
            and all(32 <= ord(c) <= 126 for c in parola))


def hata_metni(err):
    """nmcli hata iletisi → kısa Türkçe neden (parola içermez: parola komut satırında hiç yok)."""
    e = " ".join((err or "").split())
    k = e.lower()
    if "secrets were required" in k or "no secrets" in k or "802-1x" in k or "psk" in k:
        return "parola yanlış ya da eksik"
    if "no network with ssid" in k or "ssid-not-found" in k or "could not be found" in k \
            or ("not found" in k and "ssid" in k):
        return "ağ bulunamadı"
    if "timeout" in k or "timed out" in k:
        return "zaman aşımı"
    if "not authorized" in k or "insufficient privileges" in k or "permission" in k:
        return "yetki yok (polkit kuralı kurulu mu?)"
    if "ip configuration could not be reserved" in k or "dhcp" in k:
        return "IP alınamadı"
    return (e[:80] + "…") if len(e) > 80 else (e or "bilinmeyen hata")


# ---------------------------------------------------------------- komut ve denetimler

class Komut:
    """nmcli/busctl çalıştırıcı (sınamada sahtesi verilir). calistir(argv, sure) → (rc, out, err)."""

    def calistir(self, argv, sure=30.0):
        try:
            p = subprocess.run(argv, capture_output=True, text=True, timeout=sure,
                               env=dict(os.environ, LC_ALL="C", LANG="C"))
            return p.returncode, p.stdout, p.stderr
        except subprocess.TimeoutExpired:
            return 124, "", "timeout"
        except OSError as e:
            return 127, "", f"{type(e).__name__}: {e.strerror or e}"


def internet_denetle(zaman_asimi=3.0):
    """İnternet: bilinen adreslere TCP; olmazsa, tanımlıysa Maestro sağlık ucu (DNS + TLS). True/False."""
    for hedef in (("1.1.1.1", 443), ("8.8.8.8", 53), ("9.9.9.9", 443)):
        try:
            with socket.create_connection(hedef, timeout=zaman_asimi):
                return True
        except OSError:
            continue
    adres = ayar_modulu.yukle().get("maestro_saglik_url")
    if not adres:
        return False
    try:
        istek = urllib.request.Request(adres, headers={"User-Agent": "SENSEI-wifi"})
        with urllib.request.urlopen(istek, timeout=5) as y:
            return y.status == 200
    except Exception:
        return False


@dataclass
class Sonuc:
    durum: str                   # baglandi | geri_donuldu | donulemedi | hata
    neden: str = ""
    ssid: str = ""               # hedef ağ
    eski_ssid: str = ""
    ip: str = ""
    sure_sn: float = 0.0
    checkpoint: bool = False
    olaylar: list = field(default_factory=list)     # (sn, evre) zaman çizelgesi

    def sozluk(self):
        return asdict(self)


class Wifi:
    def __init__(self, komut=None, saat=time.monotonic, uyku=time.sleep, internet=internet_denetle,
                 arayuz=ARAYUZ, gecis_sn=GECIS_SN, donus_sn=DONUS_SN, gecici_dizin=None):
        self.k = komut or Komut()
        self.saat, self.uyku, self.internet = saat, uyku, internet
        self.arayuz = arayuz
        self.gecis_sn, self.donus_sn = gecis_sn, donus_sn
        self.gecici_dizin = gecici_dizin
        self._kilit = threading.Lock()

    # ------------------------------------------------------------ yardımcılar
    def _nmcli(self, *arg, sure=20.0):
        return self.k.calistir(["nmcli", *arg], sure)

    def _busctl(self, *arg, sure=30.0):
        return self.k.calistir(["busctl", f"--timeout={int(sure)}", "call", NM, *arg], sure + 5)

    def ip(self):
        rc, out, _ = self._nmcli("-g", "IP4.ADDRESS", "dev", "show", self.arayuz, sure=5)
        if rc != 0:
            return ""
        for s in out.splitlines():
            s = kacis_coz(s.strip()).split("|")[0].strip()
            if s:
                return s.split("/")[0]
        return ""

    def profiller(self):
        """Kayıtlı Wi-Fi profilleri (SSID'leriyle)."""
        rc, out, err = self._nmcli("-t", "-f", "NAME,UUID,TYPE,AUTOCONNECT,AUTOCONNECT-PRIORITY,DEVICE",
                                   "con", "show", sure=10)
        if rc != 0:
            raise RuntimeError(hata_metni(err))
        liste = profiller_coz(out)
        for p in liste:
            rc, out, _ = self._nmcli("-g", "802-11-wireless.ssid", "con", "show", "uuid", p.uuid, sure=5)
            p.ssid = kacis_coz(out.strip()) if rc == 0 else ""
        return liste

    def aktif(self):
        """Etkin Wi-Fi profili (Profil) ya da None."""
        try:
            for p in self.profiller():
                if p.aktif:
                    return p
        except RuntimeError:
            return None
        return None

    def durum(self):
        p = self.aktif()
        return {"profil": p.ad if p else None, "uuid": p.uuid if p else None, "ssid": p.ssid if p else None,
                "ip": self.ip() if p else ""}

    def tara(self, yeniden=True):
        """Görünen ağlar (sinyal sırasıyla), kayıtlı olanlar işaretli. Tarama izni yoksa son tarama sonucu."""
        argv = ["-t", "-f", "IN-USE,SSID,SIGNAL,SECURITY,CHAN", "dev", "wifi", "list", "ifname", self.arayuz]
        rc, out, err = self._nmcli(*argv, "--rescan", "yes" if yeniden else "no", sure=25)
        if rc != 0 and yeniden:
            rc, out, err = self._nmcli(*argv, "--rescan", "no", sure=10)
        if rc != 0:
            raise RuntimeError(hata_metni(err))
        agl = tarama_coz(out)
        try:
            kayitli = {p.ssid for p in self.profiller()}
        except RuntimeError:
            kayitli = set()
        for g in agl:
            g.kayitli = g.ssid in kayitli
        return agl

    def unut(self, uuid):
        """Kayıtlı profili siler. Etkin profil silinmez."""
        p = next((x for x in self.profiller() if x.uuid == uuid), None)
        if p is None:
            return False, "profil yok"
        if p.aktif:
            return False, "bağlı ağ unutulamaz"
        rc, _, err = self._nmcli("con", "delete", "uuid", uuid, sure=15)
        return (rc == 0), ("" if rc == 0 else hata_metni(err))

    # ------------------------------------------------------------ checkpoint (NM'nin kendi geri alması)
    def _cihaz_yolu(self):
        rc, out, _ = self._busctl(NM_YOL, NM, "GetDeviceByIpIface", "s", self.arayuz, sure=10)
        m = re.search(r'"(/org/freedesktop/NetworkManager/Devices/\d+)"', out or "")
        return m.group(1) if rc == 0 and m else None

    def checkpoint_al(self, sure=CHECKPOINT_SN):
        aygit = self._cihaz_yolu()
        if not aygit:
            return None
        rc, out, _ = self._busctl(NM_YOL, NM, "CheckpointCreate", "aouu", "1", aygit, str(int(sure)),
                                  str(CP_SIL_YENI), sure=15)
        m = re.search(r'"(/org/freedesktop/NetworkManager/Checkpoint/\d+)"', out or "")
        return m.group(1) if rc == 0 and m else None

    def checkpoint_yok_et(self, cp):
        rc, _, _ = self._busctl(NM_YOL, NM, "CheckpointDestroy", "o", cp, sure=15)
        return rc == 0

    def checkpoint_geri_al(self, cp):
        rc, _, _ = self._busctl(NM_YOL, NM, "CheckpointRollback", "o", cp, sure=60)
        return rc == 0

    # ------------------------------------------------------------ güvenli geçiş
    def _parola_dosyasi(self, parola):
        dizin = self.gecici_dizin or ("/run/sensei" if os.path.isdir("/run/sensei") and os.access("/run/sensei", os.W_OK)
                                      else None)
        fd, yol = tempfile.mkstemp(prefix="wifi-", dir=dizin)     # 0600
        with os.fdopen(fd, "w", encoding="ascii") as f:
            f.write(f"802-11-wireless-security.psk:{parola}\n")
        return yol

    def _profil_ekle(self, ssid, tur, gizli, oncelik):
        mevcut = set()
        try:
            mevcut = {p.ad for p in self.profiller()}
        except RuntimeError:
            pass
        ad = PROFIL_ONEK + re.sub(r"[^\w.-]", "_", ssid)[:24]
        taban, n = ad, 2
        while ad in mevcut:
            ad, n = f"{taban}-{n}", n + 1
        arg = ["con", "add", "type", "wifi", "ifname", self.arayuz, "con-name", ad, "ssid", ssid,
               "connection.autoconnect", "yes", "connection.autoconnect-priority", str(oncelik)]
        if tur == "psk":
            arg += ["wifi-sec.key-mgmt", "wpa-psk"]
        elif tur == "sae":
            arg += ["wifi-sec.key-mgmt", "sae"]
        if gizli:
            arg += ["802-11-wireless.hidden", "yes"]
        rc, out, err = self._nmcli(*arg, sure=15)
        if rc != 0:
            raise RuntimeError(hata_metni(err))
        m = re.search(r"\(([0-9a-f-]{36})\)", out)
        if m:
            return m.group(1), ad
        rc, out, _ = self._nmcli("-g", "connection.uuid", "con", "show", "id", ad, sure=5)
        return out.strip(), ad

    def _dogrula(self, son, ilerleme):
        """Son ana dek IP + internet. (ip, neden) — ip boşsa doğrulanamadı."""
        ilerleme("ip_bekleniyor")
        ip = ""
        while self.saat() < son:
            ip = self.ip()
            if ip:
                break
            self.uyku(1.0)
        if not ip:
            return "", "IP alınamadı"
        ilerleme("internet_denetleniyor")
        while self.saat() < son:
            if self.internet():
                return ip, ""
            self.uyku(2.0)
        return "", "internet yok"

    def aktif_uuid(self):
        rc, out, _ = self._nmcli("-t", "-f", "UUID,DEVICE", "con", "show", "--active", sure=5)
        for s in out.splitlines() if rc == 0 else ():
            a = alanlari_bol(s)
            if len(a) >= 2 and a[1] == self.arayuz:
                return a[0]
        return None

    def _eski_etkin_mi(self, eski_uuid):
        return self.aktif_uuid() == eski_uuid and bool(self.ip())

    def gecis(self, ssid, parola=None, tur="psk", gizli=False, ilerleme=None, profil_uuid=None):
        """Güvenli geçiş (yukarıdaki adımlar). profil_uuid: var olan profili etkinleştir (parola istenmez).
        Döner: Sonuc. Aynı anda tek geçiş (süreç içinde ve dosya kilidiyle süreçler arasında)."""
        t0 = self.saat()
        olaylar = []

        def evre(ad):
            olaylar.append((round(self.saat() - t0, 1), ad))
            if ilerleme:
                try:
                    ilerleme(ad)
                except Exception:
                    pass

        if not self._kilit.acquire(blocking=False):
            return Sonuc("hata", "başka bir Wi-Fi işlemi sürüyor", ssid)
        dosya_kilit = _dosya_kilidi()
        try:
            if dosya_kilit is False:
                return Sonuc("hata", "başka bir Wi-Fi işlemi sürüyor", ssid)
            return self._gecis(ssid, parola, tur, gizli, profil_uuid, t0, evre, olaylar)
        finally:
            if dosya_kilit:
                dosya_kilit.close()
            self._kilit.release()

    def _gecis(self, ssid, parola, tur, gizli, profil_uuid, t0, evre, olaylar):
        evre("hazirlik")
        if profil_uuid is None and tur in ("psk", "sae") and not parola_gecerli(parola):
            return Sonuc("hata", f"parola {PAROLA_EN_AZ}-{PAROLA_EN_COK} karakter olmalı", ssid, olaylar=olaylar)
        if tur in ("kurumsal", "wep"):
            return Sonuc("hata", "bu ağ türü desteklenmiyor", ssid, olaylar=olaylar)
        try:
            liste = self.profiller()
        except RuntimeError as e:
            return Sonuc("hata", str(e), ssid, olaylar=olaylar)
        eski = next((p for p in liste if p.aktif), None)
        sonuc = Sonuc("hata", "", ssid, eski.ssid if eski else "", olaylar=olaylar)
        cp = self.checkpoint_al()
        sonuc.checkpoint = cp is not None
        evre("checkpoint" if cp else "checkpoint_yok")
        yeni_uuid, gecici = None, None
        try:
            if profil_uuid is None:
                oncelik = max([p.oncelik for p in liste] + [0]) + 1
                try:
                    yeni_uuid, _ = self._profil_ekle(ssid, tur, gizli, oncelik)
                except RuntimeError as e:
                    sonuc.neden = str(e)
                    if cp:
                        self.checkpoint_yok_et(cp)
                    return self._bitir(sonuc, t0)
                hedef = yeni_uuid
            else:
                hedef = profil_uuid
            evre("etkinlestiriliyor")
            son = t0 + self.gecis_sn
            arg = ["--wait", str(max(5, int(son - self.saat()))), "con", "up", "uuid", hedef]
            if parola and profil_uuid is None:
                gecici = self._parola_dosyasi(parola)
                arg += ["passwd-file", gecici]
            rc, _, err = self._nmcli(*arg, sure=max(5.0, son - self.saat()) + 5)
            if gecici:
                _sil(gecici)
                gecici = None
            if rc == 0:
                ip, neden = self._dogrula(son, evre)
            else:
                ip, neden = "", hata_metni(err)
            if ip:
                if cp:
                    self.checkpoint_yok_et(cp)
                if yeni_uuid and parola:
                    self._parola_kalici(yeni_uuid, parola)
                sonuc.durum, sonuc.ip, sonuc.neden = "baglandi", ip, ""
                evre("baglandi")
                return self._bitir(sonuc, t0)
            sonuc.neden = neden
            # ---- geri dönüş
            evre("geri_donuluyor")
            if cp:
                self.checkpoint_geri_al(cp)
                cp = None
            if eski is not None:
                son2 = self.saat() + self.donus_sn
                while self.saat() < son2 and not self._eski_etkin_mi(eski.uuid):
                    self.uyku(2.0)
                if not self._eski_etkin_mi(eski.uuid):
                    evre("elle_donus")
                    self._nmcli("--wait", "30", "con", "up", "uuid", eski.uuid, sure=40)
                    son3 = self.saat() + 15
                    while self.saat() < son3 and not self._eski_etkin_mi(eski.uuid):
                        self.uyku(1.0)
            if yeni_uuid:
                self._nmcli("con", "delete", "uuid", yeni_uuid, sure=15)      # checkpoint sildiyse hata verir: önemsiz
            if eski is not None and self._eski_etkin_mi(eski.uuid):
                sonuc.durum, sonuc.ip = "geri_donuldu", self.ip()
                evre("geri_donuldu")
            else:
                sonuc.durum = "donulemedi"
                evre("donulemedi")
            return self._bitir(sonuc, t0)
        finally:
            if gecici:
                _sil(gecici)
            # beklenmedik çıkışta checkpoint açık kalır: NM süresi dolunca kendisi geri alır

    def _parola_kalici(self, uuid, parola):
        """passwd-file ile verilen parolayı NM profile yazdı mı? (Değer okunur, yalnız karşılaştırılır, yazılmaz.)
        Yazmadıysa profile işlenir (o an kısa süre komut satırında görünür; olağan yol değil)."""
        rc, out, _ = self._nmcli("-s", "-g", "802-11-wireless-security.psk", "con", "show", "uuid", uuid, sure=5)
        if rc == 0 and kacis_coz(out.strip()) == parola:
            return True
        rc, _, _ = self._nmcli("con", "modify", "uuid", uuid, "wifi-sec.psk", parola, sure=10)
        return rc == 0

    def _bitir(self, sonuc, t0):
        sonuc.sure_sn = round(self.saat() - t0, 1)
        return sonuc

    def baglan(self, ssid, parola=None, tur="psk", gizli=False, ilerleme=None):
        """Yeni ağa güvenli geçiş (yeni profil). Açık ağda parola None."""
        return self.gecis(ssid, parola if tur in ("psk", "sae") else None, tur, gizli, ilerleme)

    def profille_baglan(self, profil, ilerleme=None):
        """Kayıtlı profili güvenli geçişle etkinleştir (bağlı olanı seçmek = yeniden bağlan)."""
        return self.gecis(profil.ssid or profil.ad, ilerleme=ilerleme, profil_uuid=profil.uuid)

    def yeniden_baglan(self, ilerleme=None):
        p = self.aktif()
        if p is None:
            return Sonuc("hata", "bağlı Wi-Fi ağı yok")
        return self.profille_baglan(p, ilerleme)


def _sil(yol):
    try:
        os.unlink(yol)
    except OSError:
        pass


def _dosya_kilidi():
    """Süreçler arası kilit (ekran servisi + komut satırı). Alınamazsa False; kilit dizini yoksa None."""
    import fcntl
    yol = KILIT_YOLU if os.path.isdir(os.path.dirname(KILIT_YOLU)) and os.access(os.path.dirname(KILIT_YOLU), os.W_OK) \
        else os.path.join(tempfile.gettempdir(), "sensei-wifi.kilit")
    try:
        f = open(yol, "w")
    except OSError:
        return None
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        f.close()
        return False
    return f


# ---------------------------------------------------------------- komut satırı (tanı ve gerçek sınama)

def _kuru(w):
    """Ağı değiştirmeden: yetkiler, checkpoint al/yok et, sahte profil ekle/sil."""
    sonuc = {}
    rc, out, _ = w.k.calistir(["nmcli", "-t", "general", "permissions"], 10)
    izin = dict(alanlari_bol(s)[:2] for s in out.splitlines() if ":" in s)
    for ad in ("network-control", "settings.modify.system", "wifi.scan", "checkpoint-rollback"):
        sonuc["izin_" + ad] = izin.get("org.freedesktop.NetworkManager." + ad)
    cp = w.checkpoint_al(sure=60)
    sonuc["checkpoint_al"] = bool(cp)
    sonuc["checkpoint_yok_et"] = w.checkpoint_yok_et(cp) if cp else None
    # sahte profil hiç otomatik bağlanmaz (autoconnect no), etkinleştirilmez; eklenir ve silinir
    rc, out, err = w._nmcli("con", "add", "type", "wifi", "ifname", w.arayuz, "con-name", "sensei-kuru-deneme",
                            "ssid", "sensei-kuru-deneme", "connection.autoconnect", "no",
                            "wifi-sec.key-mgmt", "wpa-psk", sure=15)
    m = re.search(r"\(([0-9a-f-]{36})\)", out or "")
    sonuc["profil_ekle"] = bool(rc == 0 and m) or f"hata: {hata_metni(err)}"
    if m:
        rc, _, _ = w._nmcli("con", "delete", "uuid", m.group(1), sure=10)
        sonuc["profil_sil"] = rc == 0
    sonuc["aktif"] = w.durum()
    return sonuc


def main():
    import argparse
    p = argparse.ArgumentParser(prog="python3 -m sensei.wifi", description=__doc__.splitlines()[0])
    p.add_argument("komut", choices=["durum", "tara", "kayitli", "kuru", "yeniden-baglan", "dene-yok-ag"])
    p.add_argument("--sonuc", help="sonuç JSON dosyası (yeniden-baglan, dene-yok-ag)")
    a = p.parse_args()
    w = Wifi()
    t0 = time.monotonic()

    def ilerleme(evre):
        print(f"+{time.monotonic() - t0:5.1f}s {evre}", flush=True)

    if a.komut == "durum":
        veri = w.durum()
    elif a.komut == "tara":
        veri = [asdict(g) for g in w.tara()]
    elif a.komut == "kayitli":
        veri = [asdict(x) for x in w.profiller()]
    elif a.komut == "kuru":
        veri = _kuru(w)
    elif a.komut == "yeniden-baglan":
        veri = w.yeniden_baglan(ilerleme).sozluk()
    else:
        # var olmayan gizli ağ: NM eski ağı bırakıp onu arar, bulamaz → eski ağa dönülmeli. Parola rastgele (gizli değil).
        ssid = "sensei-yok-" + secrets.token_hex(3)
        veri = w.baglan(ssid, "deneme-" + secrets.token_hex(6), "psk", gizli=True, ilerleme=ilerleme).sozluk()
    veri = {"komut": a.komut, "zaman": time.strftime("%Y-%m-%dT%H:%M:%S"), "sonuc": veri}
    metin = json.dumps(veri, ensure_ascii=False, indent=2)
    if a.sonuc:
        with open(a.sonuc, "w", encoding="utf-8") as f:
            f.write(metin + "\n")
    print(metin)
    if a.komut in ("yeniden-baglan", "dene-yok-ag"):
        sys.exit(0 if veri["sonuc"]["durum"] in ("baglandi", "geri_donuldu") else 1)


if __name__ == "__main__":
    main()
