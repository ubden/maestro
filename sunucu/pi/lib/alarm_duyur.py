#!/usr/bin/env python3
"""maestro-alarm-duyur: Zabbix'teki yeni ve önemli sunucu sorunlarını SENSEI'nin ekranında duyurur (2026-12-01).

  maestro-alarm-duyur                    # bir tur: sorunları al, yenileri ve çözülenleri duyur, durumu yaz
  maestro-alarm-duyur --kuru             # Zabbix'i okur; duyurmaz, durum ve önbellek YAZMAZ; ne duyuracağını yazar
  maestro-alarm-duyur --kuru --yeni-say  # gösterim: açık sorunların hepsini yeniymiş gibi değerlendirir
  maestro-alarm-duyur --json             # özeti tek satır JSON yazar

systemd --user zamanlayıcısı (maestro-alarm-duyur.timer) dakikada bir çalıştırır. Kurallar:
- Zabbix yalnız OKUNUR (maestro-zabbix problem_get / hostgroup_get / host_get; toplu okuma tek SSH oturumunda).
- Önem Felaket (5) ve Yüksek (4) → `maestro-sensei-duyur --siddet kritik`, Orta (3) → `--siddet uyari`; Uyarı ve altı duyurulmaz.
  Duyurulan sorun çözülünce → `--siddet bilgi "Çözüldü: …"`. Metin "<host>: <Türkçeleştirilmiş kısa ad>" (en çok 400 karakter).
- Tekilleştirme eventid ile; durum ~/.local/state/maestro/alarm-duyur.json (atomik yazılır).
- Bastırılmış (suppressed) ve bakımdaki hostun sorunu duyurulmaz; bastırma kalkınca sorun hâlâ açıksa duyurulur.
- İlk çalıştırmada (ya da durum dosyası yok, bozuk ya da 1 saatten eski) açık sorunlar yalnız kaydedilir, duyurulmaz.
- Bir turda en çok 3 duyuru: fazlası 2 tekil + tek "Ve N sorun daha" özeti (özetlenenler duyurulmuş sayılır).
- Duyuru başarısızsa sorun bir sonraki turda yeniden denenir (en çok 3 kez), sonra bırakılır.
- Müşteri hostları (grubu MAESTRO_ALARM_MUSTERI_ONEKI ile başlayan; boşsa müşteri ayrımı yok): MAESTRO_ALARM_MUSTERI = uyari
  (varsayılan; en çok uyarı düzeyi) | kapali (duyurulmaz) | tam (kendi sunucumuz gibi). MAESTRO_ALARM_DUYUR=0 duyuruyu tamamen
  kapatır (Zabbix'e de gidilmez). Ayarlar ayar.py'den okunur. Gece sessiz saatini SENSEI uygular.
- Host bilgisi (ad, grup, bakım) ~/.cache/maestro/alarm-duyur-hostlar.json önbelleğinde (30 dk; bilinmeyen tetikleyici
  görülürse en erken 10 dk'da bir tazelenir).
Sahtelemek için: MAESTRO_ZABBIX_KOMUT (varsayılan maestro-zabbix), MAESTRO_SENSEI_DUYUR_KOMUT (varsayılan maestro-sensei-duyur).
- Geçici bağlantı hatası (SSH / Infisical bağlanamadı, zaman aşımı) aynı turda en çok 2 kez yinelenir. Yine okunamazsa tur boş geçer
  ve çıkış 0'dır; art arda DUSUS_ESIK (5) turda okunamazsa çıkış 1 (birim düşer) ve sahibine tek uyarı (kararlilik.ardisik).
Çıkış: 0 tamam (duyuru başarısız olsa da), 1 Zabbix okunamadı (zamanlayıcıda art arda 5. turdan sonra; --kuru'da hemen), 2 kullanım hatası.
"""
import argparse
import json
import os
import re
import shlex
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ayar as _ayar  # noqa: E402
import kararlilik as kr  # noqa: E402

SURUM = 1
ONEMLER = ("3", "4", "5")
ONEM_SIDDET = {"5": "kritik", "4": "kritik", "3": "uyari"}
ONEM_AD = {"5": "Felaket", "4": "Yüksek", "3": "Orta"}
SIDDET_SIRA = {"kritik": 0, "uyari": 1, "bilgi": 2}
EN_COK_DUYURU = 3
DENEME_EN_COK = 3
HOST_OMUR_SN = 1800
HOST_ERKEN_SN = 600
DURUM_ESKI_SN = 3600
METIN_EN_COK = 400
DUYURU_SURE = 25
PROBLEM_LIMIT = 300
DUSUS_ESIK = 5                          # art arda bu kadar tur okunamazsa birim düşer ve uyarı gider
YINELE_EN_COK, YINELE_ARA_SN, YINELE_BUTCE_SN = 2, 3, 25
# Yalnız bağlantı kurulamadı türü: kimlik ya da araç hatası yinelenmez (art arda başarısız SSH girişi sunucuda engellenir)
GECICI_RE = re.compile(r"No route to host|Network is unreachable|Connection (?:timed out|refused|reset|closed)|Temporary failure in name"
                       r"|aborted due to timeout|fetch failed|kex_exchange_identification", re.I)
KAPALI = ("0", "hayir", "hayır", "false", "kapali", "kapalı", "no", "off")
EV = os.path.expanduser("~")
DURUM_YOLU = os.path.join(EV, ".local", "state", "maestro", "alarm-duyur.json")
ONBELLEK_YOLU = os.path.join(EV, ".cache", "maestro", "alarm-duyur-hostlar.json")


def gunluk(*parca):
    print("alarm-duyur: " + " ".join(str(p) for p in parca), file=sys.stderr, flush=True)


# ------------------------------------------------------------------------------------------------------------ ayarlar
def ayarlar(ortam=None, ops=None):
    """{"duyur": bool, "musteri": "uyari" | "kapali" | "tam"} (ayar.al). ortam ya da ops verilirse yalnız onlara bakılır (sınamalar)."""
    def al(k):
        if ortam is None and ops is None:
            return _ayar.al(k, "")
        v = (os.environ if ortam is None else ortam).get(k)
        return v if v not in (None, "") else (ops or {}).get(k, "")
    duyur = str(al("MAESTRO_ALARM_DUYUR")).strip().lower() not in KAPALI
    m = str(al("MAESTRO_ALARM_MUSTERI")).strip().lower().replace("ı", "i")
    return {"duyur": duyur, "musteri": m if m in ("uyari", "kapali", "tam") else "uyari"}


# ------------------------------------------------------------------------------------------------------------ Türkçeleştirme
# Şablon öneki ("VMware Guest: ") yalnız bu genel cihaz sınıflarında atılır; "Docker:", "Nginx:" gibi servis adları kalır.
GENEL_ONEKLER = frozenset({
    "vmware guest", "vmware hypervisor", "vmware", "linux", "windows", "network generic device", "generic snmp",
    "generic by snmp", "icmp ping", "zabbix server", "zabbix proxy", "linux by zabbix agent", "windows by zabbix agent",
    "linux by zabbix agent active", "windows by zabbix agent active", "os", "system", "host", "mikrotik", "cisco ios",
})
_ONEK_RE = re.compile(r"(?P<on>[^:\[\]]{2,60}): (?P<kalan>.+)", re.S)
# (kalıp, şablon): kalıp ada (ya da önek atılmış kalana) tam uyar; şablondaki {x} adlandırılmış gruptur. Sıra önemlidir.
CEVIRI = [
    (r"Interface (?P<a>.+?)(?: ?\(.*\))?: Link down", "{a} arayüzünde bağlantı koptu"),
    (r"Interface (?P<a>.+?)(?: ?\(.*\))?: High (?:input|output|bandwidth) (?:usage|utilization).*", "{a} arayüzünde trafik yüksek"),
    (r"Interface (?P<a>.+?)(?: ?\(.*\))?: High error rate.*", "{a} arayüzünde hata oranı yüksek"),
    (r"Unavailable by ICMP ping", "ping yanıtı yok"),
    (r"High ICMP ping loss", "ping kaybı yüksek"),
    (r"High ICMP ping response time", "ping gecikmesi yüksek"),
    (r"Datastore free space is critically low \(\[(?P<a>[^\]]+)\] free space < (?P<e>[\d.]+)%\)",
     "{a} veri deposunda boş alan kritik düzeyde az (eşik %{e})"),
    (r"Datastore free space is low \(\[(?P<a>[^\]]+)\] free space < (?P<e>[\d.]+)%\)", "{a} veri deposunda boş alan az (eşik %{e})"),
    (r"\[(?P<a>[^\]]+)\]: Free space is critically low.*", "{a} veri deposunda boş alan kritik düzeyde az"),
    (r"\[(?P<a>[^\]]+)\]: Free space is low.*", "{a} veri deposunda boş alan az"),
    (r"Datastore free space is critically low.*", "veri deposunda boş alan kritik düzeyde az"),
    (r"Datastore free space is low.*", "veri deposunda boş alan az"),
    (r"\[(?P<a>[^\]]+)\]: Disk space is critically low.*", "{a} diskinde yer kritik düzeyde az"),
    (r"\[(?P<a>[^\]]+)\]: Disk space is low.*", "{a} diskinde yer az"),
    (r"\[(?P<a>[^\]]+)\]: Running out of free inodes.*", "{a} diskinde inode azalıyor"),
    (r"Disk space is critically low.*", "diskte yer kritik düzeyde az"),
    (r"Disk space is low.*", "diskte yer az"),
    (r"High CPU utilization.*", "işlemci kullanımı yüksek"),
    (r"High memory utilization.*", "bellek kullanımı yüksek"),
    (r"Lack of available memory.*", "kullanılabilir bellek az"),
    (r"High swap space usage.*", "takas alanı kullanımı yüksek"),
    (r"Load average is too high.*", "sistem yükü çok yüksek"),
    (r"VM has been restarted.*", "sanal makine yeniden başladı"),
    (r"(?:Host|System|Server|Device) has been restarted.*", "yeniden başladı"),
    (r"[^:]*has been restarted.*", "yeniden başladı"),
    (r"VM is not running.*", "sanal makine çalışmıyor"),
    (r"VMware Tools is not running.*", "VMware Tools çalışmıyor"),
    (r"Snapshot consolidation needed.*", "anlık görüntü birleştirme gerekli"),
    (r"Hypervisor is in the maintenance mode.*", "hipervizör bakım kipinde"),
    (r"Zabbix agent(?: active checks)? (?:is|are) not available.*", "Zabbix ajanına ulaşılamıyor"),
    (r"(?:SSL )?[Cc]ertificate (?:has )?expired.*", "sertifikanın süresi doldu"),
    (r"(?:SSL )?[Cc]ertificate expires in less than (?P<g>\d+) days?.*", "sertifikanın süresi {g} gün içinde doluyor"),
    (r"(?:SSL )?[Cc]ertificate (?:expires|will expire) soon.*", "sertifikanın süresi yakında doluyor"),
    (r"Failed to fetch info data \(or no data for (?P<d>\d+)m\)", "bilgi alınamıyor (ya da {d} dakikadır veri yok)"),
    (r"Failed to fetch (?P<a>[^:]+?) data.*", "{a} verisi alınamıyor"),
    (r"No data (?:received )?for (?P<d>\d+)m.*", "{d} dakikadır veri yok"),
    (r"Process (?P<a>[^:]+?) is not running.*", "{a} süreci çalışmıyor"),
    (r"Port (?P<a>\d+) is down.*", "{a} portu kapalı"),
    (r"(?P<a>[^:]+?) service is (?:down|not running).*", "{a} servisi çalışmıyor"),
    (r"Service is (?:down|not running).*", "servis çalışmıyor"),
    (r"Too many processes.*", "süreç sayısı çok fazla"),
    (r"Getting closer to process limit.*", "süreç sınırına yaklaşıyor"),
    (r"(?:System )?[Tt]ime is out of sync.*", "saat eşitlenmemiş"),
    (r"Operating system description has changed.*", "işletim sistemi bilgisi değişti"),
    (r"(?P<a>[^:]+?) is not running(?: \(.*\))?", "{a} çalışmıyor"),
    (r"(?P<a>[^:]+?) is down", "{a} kapalı"),
]
_CEVIRI = [(re.compile(k, re.I | re.S), s) for k, s in CEVIRI]


def _cevir(metin):
    for k, s in _CEVIRI:
        m = k.fullmatch(metin.strip())
        if m:
            return s.format(**{a: (v or "").strip() for a, v in m.groupdict().items()})
    return None


def temiz(metin):
    """Tek satır, yazdırılabilir karakterler, tek boşluk (SENSEI'nin metin kuralı)."""
    return " ".join("".join(c if c.isprintable() else " " for c in str(metin or "")).split())


def kisa_ad(ad):
    """Zabbix sorun adı → kısa Türkçe ad. Önce adın tamamı, sonra şablon öneki ayrılarak çevrilir; genel cihaz sınıfı
    öneki atılır, servis adı öneki kalır. Tanınmayan ad olduğu gibi kalır."""
    ad = temiz(ad)
    c = _cevir(ad)
    if c:
        return c
    m = _ONEK_RE.fullmatch(ad)
    if m:
        on, kalan = m.group("on").strip(), m.group("kalan").strip()
        c = _cevir(kalan)
        if c:
            return c if on.lower() in GENEL_ONEKLER else "%s: %s" % (on, c)
    return ad


def _kirp(metin, en=METIN_EN_COK):
    metin = temiz(metin)
    return metin if len(metin) <= en else metin[:en - 1].rstrip() + "…"


def sorun_metni(yer, ad):
    """"<host ya da yer>: <kısa ad>" (yer: host sözlüğü {"ad"} ya da metin; boşsa yalnız ad)."""
    yer = yer.get("ad") if isinstance(yer, dict) else yer
    return _kirp(("%s: %s" % (yer, kisa_ad(ad))) if yer else kisa_ad(ad))


# ------------------------------------------------------------------------------------------------------------ dosyalar
def json_oku(yol):
    """(veri, durum): durum "yok" | "bozuk" | "tamam"."""
    try:
        with open(yol, encoding="utf-8") as f:
            veri = json.load(f)
    except FileNotFoundError:
        return None, "yok"
    except (OSError, ValueError, UnicodeDecodeError):
        return None, "bozuk"
    return veri, "tamam" if isinstance(veri, dict) else "bozuk"


def json_yaz(yol, veri):
    """Atomik yazım: geçici dosya + os.replace (yarım dosya kalmaz)."""
    os.makedirs(os.path.dirname(yol), mode=0o700, exist_ok=True)
    gecici = "%s.%d.gecici" % (yol, os.getpid())
    with open(gecici, "w", encoding="utf-8") as f:
        json.dump(veri, f, ensure_ascii=False, separators=(",", ":"))
        f.flush()
        os.fsync(f.fileno())
    os.replace(gecici, yol)


class Kilit:
    """Aynı anda tek gerçek çalıştırma (fcntl yoksa kilitsiz)."""

    def __init__(self, yol):
        self.yol, self.f = yol, None

    def al(self):
        try:
            import fcntl
        except ImportError:
            return True
        os.makedirs(os.path.dirname(self.yol), mode=0o700, exist_ok=True)
        self.f = open(self.yol, "a")
        try:
            fcntl.flock(self.f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return True
        except OSError:
            self.f.close()
            self.f = None
            return False

    def birak(self):
        if self.f:
            self.f.close()


# ------------------------------------------------------------------------------------------------------------ Zabbix
class ZabbixHatasi(Exception):
    pass


class Zabbix:
    """maestro-zabbix alt süreci. `toplu` okumaları tek SSH oturumunda yapar; eski zabbix.py'de (toplu yok) tek tek çağırır."""

    def __init__(self, komut=None, calistir=subprocess.run):
        self.komut = shlex.split(komut or os.environ.get("MAESTRO_ZABBIX_KOMUT") or "maestro-zabbix")
        self.calistir = calistir
        self.ssh = 0
        self.toplu_var = True

    def _cagir(self, arg, sure):
        self.ssh += 1
        try:
            return self.calistir(self.komut + arg, capture_output=True, text=True, timeout=sure)
        except subprocess.TimeoutExpired:
            raise ZabbixHatasi("maestro-zabbix %d sn'de bitmedi" % sure)
        except OSError as e:
            raise ZabbixHatasi("maestro-zabbix çalıştırılamadı: %s" % e)

    def tek(self, arac, arg):
        r = self._cagir([arac, json.dumps(arg)], 90)
        if r.returncode:
            raise ZabbixHatasi("%s: %s" % (arac, ((r.stderr or "") + (r.stdout or "")).strip()[-300:] or "çıkış %d" % r.returncode))
        try:
            return json.loads(r.stdout)
        except ValueError:
            raise ZabbixHatasi("%s: yanıt JSON değil" % arac)

    def toplu(self, cagrilar):
        """[(araç, arg)] → [{"arac", "sonuc"} | {"arac", "hata"}] (sıra korunur)."""
        cikti = []
        for i in range(0, len(cagrilar), 100):
            parca = cagrilar[i:i + 100]
            if self.toplu_var:
                r = self._cagir(["toplu", json.dumps([[a, g] for a, g in parca])], min(300, 30 + 30 * len(parca)))
                if r.returncode == 0:
                    try:
                        j = json.loads(r.stdout)
                    except ValueError:
                        j = None
                    if isinstance(j, list) and len(j) == len(parca):
                        cikti.extend(j)
                        continue
                    raise ZabbixHatasi("toplu yanıt anlaşılamadı")
                hata = ((r.stderr or "") + (r.stdout or "")).strip()
                if "toplu" in hata and "araç hata" not in hata and "MCP hatası" not in hata:
                    raise ZabbixHatasi(hata[-300:])            # yeni zabbix.py, bağlantı sorunu
                self.toplu_var = False                         # eski zabbix.py: "toplu" diye bir araç yok
                gunluk("maestro-zabbix toplu'yu bilmiyor (eski sürüm): tek tek çağrılıyor")
            for a, g in parca:
                try:
                    cikti.append({"arac": a, "sonuc": self.tek(a, g)})
                except ZabbixHatasi as e:
                    cikti.append({"arac": a, "hata": str(e)})
        return cikti


def _sonuclar(zarf):
    if isinstance(zarf, dict) and isinstance(zarf.get("results"), list):
        return zarf["results"], bool(zarf.get("truncated"))
    if isinstance(zarf, list):
        return zarf, False
    return [], False


def sorunlari_al(zbx):
    zarf = zbx.tek("problem_get", {"severities": [3, 4, 5], "recent": True, "limit": PROBLEM_LIMIT})
    sonuc, kesik = _sonuclar(zarf)
    if kesik:
        gunluk("uyarı: problem_get kesildi (%d sonuç); en yeniler alındı" % len(sonuc))
    return [p for p in sonuc if isinstance(p, dict) and str(p.get("eventid") or "").isdigit()]


def sorunlari_al_yineleyerek(zbx, uyu=time.sleep, saat=time.monotonic):
    """sorunlari_al; geçici bağlantı hatasında en çok YINELE_EN_COK kez daha, YINELE_BUTCE_SN içinde başlayarak."""
    t0 = saat()
    for deneme in range(YINELE_EN_COK + 1):
        try:
            return sorunlari_al(zbx)
        except ZabbixHatasi as e:
            if deneme == YINELE_EN_COK or not GECICI_RE.search(str(e)) or saat() - t0 > YINELE_BUTCE_SN:
                raise
            uyu(YINELE_ARA_SN)


def musteri_oneki():
    return _ayar.al("MAESTRO_ALARM_MUSTERI_ONEKI", "").strip().strip("/")


def musteri_grubu(ad):
    on = musteri_oneki()
    return bool(on) and (ad == on or ad.startswith(on + "/"))


def grup_etiketi(gruplar):
    """Host bulunamadığında yer belirteci: en derin grup (müşteri öneki atılır, "/" → " · ")."""
    if not gruplar:
        return ""
    g = sorted(gruplar, key=lambda x: (-x.count("/"), -len(x)))[0]
    if musteri_grubu(g):
        g = g[len(musteri_oneki()) + 1:] or g
    return " · ".join(x for x in g.split("/") if x)


def gruplari_al(zbx):
    gruplar, _ = _sonuclar(zbx.tek("hostgroup_get", {"limit": 1000}))
    return [{"id": str(g["groupid"]), "ad": temiz(g.get("name"))} for g in gruplar
            if isinstance(g, dict) and str(g.get("groupid") or "").isdigit()]


def host_cagrilari(gruplar):
    return [("host_get", {"groupids": [g["id"]], "limit": 500}) for g in gruplar]


def host_derle(gruplar, yanitlar, simdi):
    """Grup başına host_get yanıtları → önbellek {"zaman", "gruplar", "tetikler": {triggerid: hostid}, "hostlar": {hostid:
    {ad, gruplar, bakim, musteri}}, "kesik": [grup], "bulunamayan": [triggerid]}. Kesilen (boyut sınırı) grubun dönen
    hostları yine kullanılır (her dönen host tamdır; eksik olan, sığmayan hostlardır)."""
    tetikler, hostlar, kesik = {}, {}, []
    for g, y in zip(gruplar, yanitlar):
        if "hata" in y:
            kesik.append(g["ad"])
            continue
        liste, k = _sonuclar(y.get("sonuc"))
        if k:
            kesik.append(g["ad"])
        for h in liste:
            if not isinstance(h, dict) or not str(h.get("hostid") or "").isdigit():
                continue
            hid = str(h["hostid"])
            kayit = hostlar.setdefault(hid, {"ad": temiz(h.get("name") or h.get("host") or hid)[:120], "gruplar": [],
                                              "bakim": str(h.get("maintenance_status") or "0") == "1"})
            if g["ad"] and g["ad"] not in kayit["gruplar"]:
                kayit["gruplar"].append(g["ad"])
            for t in h.get("triggers") or []:
                if isinstance(t, dict) and str(t.get("triggerid") or "").isdigit():
                    tetikler[str(t["triggerid"])] = hid
    for h in hostlar.values():
        h["musteri"] = any(musteri_grubu(x) for x in h["gruplar"])
    return {"surum": SURUM, "zaman": simdi, "gruplar": gruplar, "tetikler": tetikler, "hostlar": hostlar, "kesik": kesik,
            "bulunamayan": []}


def uyelik_cagrilari(gruplar, eidler):
    """Olayların hangi gruplarda olduğu (problem_get grup ve olay süzgeciyle; yanıtlar küçüktür)."""
    return [("problem_get", {"groupids": [g["id"]], "eventids": list(eidler), "recent": True, "limit": max(1, len(eidler))})
            for g in gruplar]


def uyelik_coz(gruplar, yanitlar):
    u = {}
    for g, y in zip(gruplar, yanitlar):
        for p in _sonuclar(y.get("sonuc"))[0] if "hata" not in y else ():
            if isinstance(p, dict) and p.get("eventid") is not None:
                u.setdefault(str(p["eventid"]), []).append(g["ad"])
    return u


def olay_bilgisi(p, onbellek, uyelik):
    """{"ad": host ya da grup etiketi ("" bilinmiyorsa), "bakim", "musteri"}. Müşteri: olayın grup üyeliği (yoksa hostun
    önbellekteki grupları)."""
    host = host_bul(onbellek, p.get("objectid"))
    gruplar = (uyelik or {}).get(str(p.get("eventid")))
    musteri = any(musteri_grubu(g) for g in gruplar) if gruplar else bool(host and host.get("musteri"))
    return {"ad": host["ad"] if host else grup_etiketi(gruplar), "bakim": bool(host and host.get("bakim")), "musteri": musteri}


def host_bul(onbellek, triggerid):
    if not onbellek:
        return None
    hid = (onbellek.get("tetikler") or {}).get(str(triggerid))
    return (onbellek.get("hostlar") or {}).get(hid) if hid else None


# ------------------------------------------------------------------------------------------------------------ karar
def _acik_mi(p):
    return str(p.get("r_eventid") or "0") == "0"


def _siddet(onem, musteri, ayar):
    s = ONEM_SIDDET.get(str(onem))
    if s and musteri:
        if ayar["musteri"] == "kapali":
            return None
        if ayar["musteri"] == "uyari":
            return "uyari"
    return s


def degerlendir(sorunlar, durum, bilgi, ayar, sessiz_kayit=False, yeni_say=False):
    """Bu turun planı: (yeni_durum, adaylar, sayac). adaylar: {"tur": "yeni" | "cozuldu", "eventid", "siddet", "metin",
    "onem", "clock"}. bilgi(p) → olay_bilgisi sözlüğü. sessiz_kayit: ilk çalıştırma / eski durum (yeni sorunlar duyurulmadan
    kaydedilir)."""
    eski_olaylar = (durum or {}).get("olaylar") or {}
    yeni_durum, adaylar = {}, []
    sayac = {"acik": 0, "cozulen": 0, "yeni": 0, "sessiz": 0, "bastirildi": 0, "vazgecildi": 0, "musteri_kapali": 0}
    for p in sorunlar:
        eid, onem = str(p["eventid"]), str(p.get("severity") or "")
        if onem not in ONEMLER:
            continue
        tid = str(p.get("objectid") or "")
        if not _acik_mi(p):
            sayac["cozulen"] += 1
            e = eski_olaylar.get(eid)
            if e and e.get("d") in ("duyuruldu", "cozum_bekliyor") and ayar["duyur"]:
                if e.get("d") == "cozum_bekliyor" and int(e.get("n") or 0) >= DENEME_EN_COK:
                    sayac["vazgecildi"] += 1
                    continue
                yeni_durum[eid] = dict(e)
                adaylar.append({"tur": "cozuldu", "eventid": eid, "siddet": "bilgi", "onem": onem, "clock": p.get("clock"),
                                "metin": _kirp("Çözüldü: " + (e.get("x") or sorun_metni(bilgi(p)["ad"], p.get("name")))), "host": e.get("h")})
            continue
        sayac["acik"] += 1
        b = bilgi(p)
        musteri = b["musteri"]
        siddet = _siddet(onem, musteri, ayar)
        bastirildi = str(p.get("suppressed") or "0") == "1" or b["bakim"]
        kayit = {"t": tid, "o": onem, "c": str(p.get("clock") or ""), "ad": temiz(p.get("name"))[:200], "m": musteri, "n": 0}
        e = None if yeni_say else eski_olaylar.get(eid)
        if e is None:
            sayac["yeni"] += 1
            if sessiz_kayit:
                d = "sessiz"
            elif siddet is None or not ayar["duyur"]:
                d = "sessiz"
                if siddet is None:
                    sayac["musteri_kapali"] += 1
            elif bastirildi:
                d = "bastirildi"
            else:
                d = "aday"
        else:
            kayit["n"] = int(e.get("n") or 0)
            d = e.get("d") or "sessiz"
            if d in ("bastirildi", "bekliyor"):
                if siddet is None or not ayar["duyur"]:
                    d = "sessiz"
                elif bastirildi:
                    d = "bastirildi"
                elif d == "bekliyor" and kayit["n"] >= DENEME_EN_COK:
                    d = "vazgecildi"
                else:
                    d = "aday"
        if d == "aday":
            kayit["x"] = sorun_metni(b["ad"], p.get("name"))
            kayit["h"] = b["ad"]
            adaylar.append({"tur": "yeni", "eventid": eid, "siddet": siddet, "onem": onem, "clock": p.get("clock"),
                            "metin": kayit["x"], "host": b["ad"]})
            d = "bekliyor"                       # duyuru başarılı olursa "duyuruldu"
        if d in sayac:
            sayac[d] += 1
        kayit["d"] = d
        yeni_durum[eid] = kayit
    return yeni_durum, adaylar, sayac


def planla(adaylar, en_cok=EN_COK_DUYURU):
    """Hız sınırı: en çok `en_cok` duyuru. Fazlası (en_cok - 1) tekil + tek özet ("Ve N sorun daha")."""
    sirali = sorted(adaylar, key=lambda a: (SIDDET_SIRA.get(a["siddet"], 9), a["tur"] != "yeni", -int(a.get("onem") or 0),
                                            -int(str(a.get("clock") or "0") or 0)))
    if len(sirali) <= en_cok:
        return [dict(a, olaylar=[a["eventid"]]) for a in sirali]
    tekil, kalan = sirali[:en_cok - 1], sirali[en_cok - 1:]
    kritik = sum(1 for a in kalan if a["tur"] == "yeni" and a["siddet"] == "kritik")
    uyari = sum(1 for a in kalan if a["tur"] == "yeni" and a["siddet"] == "uyari")
    cozuldu = sum(1 for a in kalan if a["tur"] == "cozuldu")
    parcalar = [x for x in ("%d kritik" % kritik if kritik else "", "%d uyarı" % uyari if uyari else "",
                            "%d çözüldü" % cozuldu if cozuldu else "") if x]
    hostlar = []
    for a in kalan:
        h = a.get("host") or ""
        if a["tur"] == "yeni" and h and h not in hostlar:
            hostlar.append(h)
    metin = "Ve %d sorun daha: %s" % (len(kalan), ", ".join(parcalar))
    if hostlar:
        metin += " (" + ", ".join(hostlar[:6]) + (", …" if len(hostlar) > 6 else "") + ")"
    siddet = "kritik" if kritik else "uyari" if uyari else "bilgi"
    ozet = {"tur": "ozet", "siddet": siddet, "metin": _kirp(metin), "olaylar": [a["eventid"] for a in kalan],
            "turler": {a["eventid"]: a["tur"] for a in kalan}}
    return [dict(a, olaylar=[a["eventid"]]) for a in tekil] + [ozet]


# ------------------------------------------------------------------------------------------------------------ duyuru
def duyur(metin, siddet, komut=None, calistir=subprocess.run):
    """maestro-sensei-duyur alt süreci → (çıkış kodu, SENSEI'nin bildirdiği durum)."""
    k = shlex.split(komut or os.environ.get("MAESTRO_SENSEI_DUYUR_KOMUT") or "maestro-sensei-duyur")
    try:
        r = calistir(k + ["--siddet", siddet, "--kaynak", "zabbix", "--", metin], capture_output=True, text=True,
                     timeout=DUYURU_SURE)
    except subprocess.TimeoutExpired:
        return 124, "zaman_asimi"
    except OSError:
        return 127, "komut_yok"
    durum = ""
    for satir in reversed((r.stdout or "").strip().splitlines()):
        satir = satir.strip()
        if satir.startswith("{"):
            try:
                durum = str(json.loads(satir).get("durum") or "")
            except ValueError:
                pass
            break
    return r.returncode, durum


ZABBIX_ETIKET = "Zabbix · Monitor"
ZABBIX_SIDDET = {"kritik": "yuksek", "uyari": "orta", "bilgi": "bilgi"}


def birlestir(p, birlestirici=None):
    """Aşama 1 madde 3 (2026-12-11): duyurulan Zabbix olayı, aynı host için AÇIK (ya da 10 dk içinde değişmiş) bir Maestro Slack mesajı
    varsa ona satır olarak katılır; çözülünce satırı düzelir. Kendisi yeni Slack mesajı AÇMAZ (Zabbix kendi kanalına zaten yazar).
    Dönüş: "katildi" | "duzeldi" | None (konu yok / kapalı). Hata yutulur (duyuruyu etkilemez)."""
    host = p.get("host")
    if not host or p.get("tur") not in ("yeni", "cozuldu"):
        return None
    try:
        if str(kr.ayar("MAESTRO_BIRLESTIRME", "1")).strip().lower() in kr.KAPALI:
            return None
        b = birlestirici or kr.Birlestirici()
        konu, kaynak = kr.konu_anahtari(host=host), "Zabbix|%s" % p.get("eventid")
        if p["tur"] == "cozuldu":
            return "duzeldi" if b.duzeldi(konu, kaynak, p["metin"], "🗂️ Zabbix") else None
        r = b.alarm(konu, kaynak, ZABBIX_ETIKET, p["metin"], "🗂️ Zabbix · %s" % ONEM_AD.get(str(p.get("onem")), "?"),
                    ZABBIX_SIDDET.get(p.get("siddet"), "orta"), yalniz_katil=True, anlik=True)
        return "katildi" if r else None
    except Exception as e:                               # noqa: BLE001
        gunluk("birleştirme yapılamadı (%s)" % type(e).__name__)
        return None


def tur(zbx=None, ayar=None, durum_yolu=DURUM_YOLU, onbellek_yolu=ONBELLEK_YOLU, kuru=False, yeni_say=False,
        duyurucu=duyur, simdi=None, katilimci=None, uyu=time.sleep):
    """Bir çalıştırma. Döner: özet sözlüğü ("kod": 0 tamam, 1 Zabbix okunamadı)."""
    t0 = time.time()
    simdi = time.time() if simdi is None else simdi
    ayar = ayarlar() if ayar is None else ayar
    ozet = {"kuru": kuru, "yeni_say": yeni_say, "kod": 0, "duyurular": [], "ssh": 0}
    if not ayar["duyur"]:
        ozet["kapali"] = True
        gunluk("kapalı (MAESTRO_ALARM_DUYUR=0): Zabbix'e gidilmedi")
        return ozet
    zbx = zbx or Zabbix()
    durum, d_hal = json_oku(durum_yolu)
    eski_sn = simdi - float((durum or {}).get("son") or 0) if d_hal == "tamam" else None
    sessiz_kayit = d_hal != "tamam" or (eski_sn is not None and eski_sn > DURUM_ESKI_SN)
    ozet["ilk"] = d_hal != "tamam"
    if d_hal == "bozuk":
        gunluk("durum dosyası bozuk: ilk çalıştırma gibi (açık sorunlar duyurulmadan kaydedilir)")
    elif d_hal == "tamam" and sessiz_kayit:
        gunluk("durum %d dk eski: yeni sorunlar duyurulmadan kaydedilir" % (eski_sn // 60))
    try:
        sorunlar = sorunlari_al_yineleyerek(zbx, uyu)
    except ZabbixHatasi as e:
        ozet.update(kod=1, hata=str(e), ssh=zbx.ssh, sure=round(time.time() - t0, 1))
        return ozet
    onbellek, o_hal = json_oku(onbellek_yolu)
    onbellek = onbellek if o_hal == "tamam" and (onbellek or {}).get("surum") == SURUM else None
    # Host ve grup bilgisi yalnız duyurulabilecek AÇIK bir sorun varsa gerekir (ilk çalıştırmada ve sakin turda SSH 1 kalır).
    # Çözülme metni durumda saklıdır ("x"). Host önbelleği 30 dk geçerli; önbellekte olmayan tetikleyici görülürse en erken
    # 10 dk'da bir tazelenir (tazelemeden sonra da bulunamayan tetikleyici bir daha erken tazeleme yaptırmaz).
    eski_olaylar = (durum or {}).get("olaylar") or {}
    ilgili = [p for p in sorunlar if str(p.get("severity")) in ONEMLER and _acik_mi(p) and (
        yeni_say or (not sessiz_kayit and str(p["eventid"]) not in eski_olaylar)
        or (eski_olaylar.get(str(p["eventid"])) or {}).get("d") in ("bastirildi", "bekliyor"))]
    uyelik = {}
    if ilgili:
        yas = simdi - float((onbellek or {}).get("zaman") or 0)
        bulunamayan = set((onbellek or {}).get("bulunamayan") or [])
        bilinmeyen = [p for p in ilgili if host_bul(onbellek, p.get("objectid")) is None
                      and str(p.get("objectid")) not in bulunamayan]
        host_gerek = onbellek is None or yas > HOST_OMUR_SN or (bool(bilinmeyen) and yas > HOST_ERKEN_SN)
        eidler = [str(p["eventid"]) for p in ilgili][:200]
        try:
            gruplar = (onbellek or {}).get("gruplar") if not host_gerek else None
            if not gruplar:
                gruplar = gruplari_al(zbx)
            cagrilar = (host_cagrilari(gruplar) if host_gerek else []) + uyelik_cagrilari(gruplar, eidler)
            yanit = zbx.toplu(cagrilar)
            n = len(gruplar)
            if host_gerek:
                onbellek = host_derle(gruplar, yanit[:n], simdi)
                ozet["host_tazelendi"] = True
                if onbellek["kesik"]:
                    gunluk("host_get kesilen gruplar (dönen hostlar kullanıldı):", ", ".join(onbellek["kesik"])[:300])
            uyelik = uyelik_coz(gruplar, yanit[-n:])
            yeni_bulunamayan = [str(p.get("objectid")) for p in ilgili if host_bul(onbellek, p.get("objectid")) is None]
            if onbellek is not None and (host_gerek or set(yeni_bulunamayan) - bulunamayan):
                onbellek["bulunamayan"] = sorted(bulunamayan | set(yeni_bulunamayan))[-500:]
                if not kuru:
                    json_yaz(onbellek_yolu, onbellek)
        except (ZabbixHatasi, OSError) as e:
            gunluk("host/grup bilgisi alınamadı (eldekiyle sürüyor):", e)
    yeni_durum, adaylar, sayac = degerlendir(sorunlar, durum, lambda p: olay_bilgisi(p, onbellek, uyelik), ayar,
                                             sessiz_kayit=sessiz_kayit and not yeni_say, yeni_say=yeni_say)
    plan = planla(adaylar)
    ozet.update(sayac)
    for p in plan:
        kayit = {"tur": p["tur"], "siddet": p["siddet"], "metin": p["metin"], "olay_sayisi": len(p["olaylar"])}
        if kuru:
            kayit["sonuc"] = "kuru"
            ozet["duyurular"].append(kayit)
            continue
        kod, s_durum = duyurucu(p["metin"], p["siddet"])
        kayit.update(sonuc="tamam" if kod == 0 else "hata", cikis=kod, durum=s_durum)
        if kod == 0:                                     # sınamada (sahte duyurucu) katılımcı verilmedikçe birleştirmeye gidilmez
            k_ = katilimci or (birlestir if duyurucu is duyur else None)
            if k_ is not None:
                b_ = k_(p)
                if b_:
                    kayit["birlesik"] = b_
        ozet["duyurular"].append(kayit)
        turler = p.get("turler") or {p["eventid"]: p["tur"]}
        for eid in p["olaylar"]:
            k = yeni_durum.get(eid)
            if k is None:
                continue
            if kod == 0:
                if turler.get(eid) == "cozuldu":
                    yeni_durum.pop(eid, None)
                else:
                    k.update(d="duyuruldu", n=0)
            else:
                k["n"] = int(k.get("n") or 0) + 1
                k["d"] = "cozum_bekliyor" if turler.get(eid) == "cozuldu" else "bekliyor"
        gunluk("duyuru %s [%s] çıkış=%d%s: %s" % (p["tur"], p["siddet"], kod, " durum=" + s_durum if s_durum else "", p["metin"]))
    ozet.update(ssh=zbx.ssh, sure=round(time.time() - t0, 1))
    if not kuru:
        json_yaz(durum_yolu, {"surum": SURUM, "son": simdi, "olaylar": yeni_durum})
    return ozet


def ozet_satirlari(o):
    s = []
    bas = "alarm-duyur%s:" % (" (KURU)" if o.get("kuru") else "")
    if o.get("kapali"):
        return [bas + " kapalı (MAESTRO_ALARM_DUYUR=0)"]
    if o.get("kod"):
        return [bas + " Zabbix okunamadı: %s (%d SSH, %.1f sn)" % (o.get("hata"), o.get("ssh", 0), o.get("sure", 0))]
    s.append("%s %d açık sorun (Orta ve üstü), %d çözülen; yeni %d, sessiz kaydedilen %d, bastırılmış/bakımda %d, "
             "vazgeçilen %d; %d SSH, %.1f sn%s" % (bas, o.get("acik", 0), o.get("cozulen", 0), o.get("yeni", 0), o.get("sessiz", 0),
                                                   o.get("bastirildi", 0), o.get("vazgecildi", 0), o.get("ssh", 0), o.get("sure", 0),
                                                   " (host bilgisi tazelendi)" if o.get("host_tazelendi") else ""))
    if o.get("ilk") and not o.get("yeni_say"):
        s.append("  ilk çalıştırma: açık sorunlar duyurulmadan kaydedil%s" % ("irdi" if o.get("kuru") else "di"))
    if not o.get("duyurular"):
        s.append("  duyurulacak bir şey yok")
    for d in o.get("duyurular") or []:
        s.append("  %s [%s] %s%s" % ("duyurulurdu" if d.get("sonuc") == "kuru" else "duyuruldu" if d.get("sonuc") == "tamam"
                                     else "DUYURULAMADI (çıkış %s)" % d.get("cikis"), d["siddet"], d["metin"],
                                     "" if d.get("olay_sayisi", 1) == 1 or d.get("tur") == "ozet" else " (%d sorun)" % d["olay_sayisi"]))
    return s


def ana(argv=None):
    p = argparse.ArgumentParser(prog="maestro-alarm-duyur", description=__doc__.split("\n\n")[0],
                                formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__.split("\n\n", 1)[1])
    p.add_argument("--kuru", action="store_true", help="duyurma, durum ve önbellek yazma; ne duyurulacağını yaz")
    p.add_argument("--yeni-say", action="store_true", help="(yalnız --kuru ile) açık sorunların hepsini yeni say")
    p.add_argument("--json", action="store_true", help="özeti JSON yaz")
    p.add_argument("--durum", default=DURUM_YOLU, help=argparse.SUPPRESS)
    p.add_argument("--onbellek", default=ONBELLEK_YOLU, help=argparse.SUPPRESS)
    try:
        a = p.parse_args(argv)
    except SystemExit as e:
        return 2 if e.code else 0
    if a.yeni_say and not a.kuru:
        print("maestro-alarm-duyur: --yeni-say yalnız --kuru ile", file=sys.stderr)
        return 2
    kilit = None
    if not a.kuru:
        kilit = Kilit(a.durum + ".kilit")
        if not kilit.al():
            gunluk("başka bir çalıştırma sürüyor; atlandı")
            return 0
    try:
        o = tur(durum_yolu=a.durum, onbellek_yolu=a.onbellek, kuru=a.kuru, yeni_say=a.yeni_say)
    finally:
        if kilit:
            kilit.birak()
    if a.json:
        print(json.dumps(o, ensure_ascii=False))
    else:
        for s in ozet_satirlari(o):
            print(s, flush=True)
    kod = o.get("kod", 0)
    if a.kuru or o.get("kapali"):
        return kod
    n = kr.ardisik("alarm-duyur", kod == 0, "Zabbix okunamıyor: sunucu alarmları duyurulmuyor", o.get("hata") or "", DUSUS_ESIK,
                   os.path.dirname(os.path.abspath(a.durum)))
    if 0 < n < DUSUS_ESIK:
        gunluk("geçici sayıldı (art arda %d/%d); sonraki tur dener" % (n, DUSUS_ESIK))
    return 1 if n >= DUSUS_ESIK else 0


if __name__ == "__main__":
    sys.exit(ana())
