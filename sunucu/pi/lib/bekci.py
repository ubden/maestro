# -*- coding: utf-8 -*-
"""maestro-bekci: Pi servislerinin bekçisi ve SINIRLI kendini onarma (2026-12-01).

systemd --user zamanlayıcısı (maestro-bekci.timer) dakikada bir çalıştırır. Her hedef için:
  1. systemd durumu (systemctl --user show): yüklü değilse atlanır; elle durdurulmuş (inactive, Result=success) birime dokunulmaz;
     systemd'nin kendi sınırı dolmuşsa (Result=start-limit-hit: 10 dk'da 3 başlatma, birim dosyalarında) başarısızlık sayılır
     ve bekçinin bütçesiyle (reset-failed + restart) denenir: önyüklemede ağ geç gelince birim ölü kalmaz.
  2. Etkinse hedefin yoklaması: panel /saglik (ok), merkez /saglik, Slack dinleyicisi (etkin + panelin onay akışına bağlı:
     panel /saglik baglanti.slack_dinleyici >= 1; panel yanıt vermiyorsa dinleyici suçlanmaz), uyandırma ve terminal (TCP),
     remote-control (yalnız etkin mi).
  3. Karar: ESIK (3) ardışık başarısızlıkta servis BİR kez yeniden başlatılır (systemctl --user reset-failed + restart;
     reset-failed systemd'nin başlatma sayacını da sıfırlar, sınırı bekçinin kendi bütçesi korur). PENCERE_SN (600) içinde EN_COK (3) yeniden başlatmadan sonra bekçi DURUR: o hedefi artık hızlı yeniden
     başlatmaz, sahibine haber verir (Slack DM her zaman; telefon gece 23-08 arası sabaha kalır). Durduktan sonra YAVAS_DK (30)
     dakikada bir tek deneme yapar (ağ kesintisi gibi geçici nedenler kendiliğinden düzelsin; 0 kapatır). Düzelince tek
     "düzeldi" (Slack mesajı yerinde güncellenir). Her yeniden başlatma Slack'te aynı mesajı günceller (telefon yok).
     remote-control (maestro.service) yeniden başlatılmaz (uzaktan oturumları keser): yalnız bildirilir.
  Panelin uyarıları (takılan tur, art arda hata) yeniden başlatma değil, tek bildirimdir.
  Başıboş tarayıcı (2026-12-13; tarayici_denetle): bu kullanıcının maestro-tarayici.service'e ait OLMAYAN Chromium ana süreci
  TARAYICI_ESIK_SN'den (10 dk) uzun yaşamışsa TERM, TARAYICI_TERM_BEKLE_SN içinde kapanmazsa KILL alır; günlüğe ve Slack'e
  tek satır (pid, yaş, profil yolu; komut satırı yazılmaz). Eşiğin altındakine, alt süreçlere (--type=), başka kullanıcıya ve
  adı (comm ve exe bağı; komut satırı değil) chromium / chromium-browser / chrome / headless_shell / chrome-headless-shell
  olmayana dokunulmaz. Komut satırı Chromium'da boşlukla birleşmiş tek dizgidir; ikisi de okunur. Gözlem kipinde yalnız
  bildirilir. Bu denetimin hatası öteki hedefleri etkilemez.

Komutlar: maestro-bekci [calistir] [--kuru] [--json] | durum [--json] | sifirla <birim>
  --kuru: yoklar ve ne yapacağını yazar; yeniden başlatmaz, bildirmez, durum dosyasına yazmaz.
Ayarlar (ayar.py): MAESTRO_BEKCI=0 (kapalı) | gozlem (yeniden başlatmaz, bildirir) | ac (varsayılan);
MAESTRO_BEKCI_YAVAS_DK (30), MAESTRO_SESSIZ_SAAT ("23-8"). Durum: ~/.local/state/maestro/bekci.json.
Sınama: --hedef birim:tur[:arg] (birden çok; varsayılan hedeflerin yerine), --durum DOSYA, --sina-bildirim DOSYA (bildirimler
dosyaya yazılır, Slack ve telefona gitmez).
"""
import argparse
import json
import os
import signal
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ayar  # noqa: E402
import kararlilik as kr  # noqa: E402

ESIK = 3
PENCERE_SN = 600
EN_COK = 3
YAVAS_DK = 30
PANEL_SAGLIK = "http://127.0.0.1:8081/saglik"
HEDEFLER = [
    {"birim": "maestro-panel", "tur": "panel", "ad": "Panel (konsol ve ses)", "yeniden": True},
    {"birim": "maestro-merkez", "tur": "http", "arg": "http://127.0.0.1:8085/saglik", "ad": "Ajan merkezi", "yeniden": True},
    {"birim": "maestro-slack", "tur": "slack", "ad": "Slack dinleyicisi", "yeniden": True, "kume": "slack"},
    {"birim": "maestro-uyan", "tur": "tcp", "arg": "8083", "ad": "Uyandırma tanıyıcısı", "yeniden": True},
    {"birim": "maestro-terminal", "tur": "tcp", "arg": "7681", "ad": "Tarayıcı terminali", "yeniden": True},
]


def hedef_coz(s):
    """"birim:tur[:arg]" → hedef (sınama ve elle çalıştırma)."""
    p = str(s).split(":", 2)
    if len(p) < 2 or p[1] not in ("panel", "http", "slack", "tcp", "etkin"):
        raise ValueError("hedef biçimi birim:tur[:arg] (tur: panel|http|slack|tcp|etkin): %s" % s)
    return {"birim": p[0], "tur": p[1], "arg": p[2] if len(p) > 2 else None, "ad": p[0], "yeniden": p[1] != "etkin"}


class Ortam:
    """Dış dünya (sınamada sahtesi verilir): systemd, HTTP, TCP, zaman. surecler: başıboş tarayıcı denetiminin süreç ortamı
    (SurecOrtami); None ise denetim yapılmaz (eski sınamalar gerçek /proc'a hiç dokunmaz; gerçek çalıştırmada calistir verir)."""

    def __init__(self, calistir=kr.komut, http=kr.http_json, tcp=kr.tcp_acik, simdi=None, surecler=None):
        self.calistir, self.http, self.tcp = calistir, http, tcp
        self.simdi = time.time() if simdi is None else simdi
        self.surecler = surecler
        self._panel = ...

    def birim(self, ad):
        return kr.birim_durumu(ad, self.calistir)

    def panel(self, url=PANEL_SAGLIK):
        if self._panel is ...:
            self._panel = self.http(url, 5.0)
        return self._panel

    def yeniden_baslat(self, birim):
        """Önce reset-failed: hem "failed" durumunu hem systemd'nin başlatma sayacını sıfırlar. Bekçinin yeniden başlatmaları da
        o sayaca girdiği için bu yapılmazsa bekçinin bütçesi systemd'nin 10 dk'da 3 sınırına takılır; bekçinin kendi bütçesi
        (EN_COK / PENCERE_SN) sınırı korur."""
        self.calistir(["systemctl", "--user", "reset-failed", birim + ".service"], 15)
        kod, _, hata = self.calistir(["systemctl", "--user", "restart", birim + ".service"], 60)
        return kod == 0, (hata or "").strip()[-160:]


def yokla(h, o):
    """Hedefin durumu: (sonuc, neden, uyari). sonuc: saglikli | hasta | kapali_elle | systemd_vazgecti | yok."""
    b = o.birim(h["birim"])
    if b.get("LoadState") not in ("loaded",):
        return "yok", "birim yüklü değil (%s)" % (b.get("LoadState") or "?"), []
    aktif, sonuc = b.get("ActiveState"), b.get("Result")
    if aktif == "failed":
        if sonuc == "start-limit-hit":
            return "systemd_vazgecti", "systemd 10 dk'da 3 başlatmadan sonra vazgeçti", []
        return "hasta", "birim çöktü (%s)" % (sonuc or "?"), []
    if aktif == "inactive":
        if sonuc in ("success", "", None):
            return "kapali_elle", "elle durdurulmuş", []
        return "hasta", "birim kapalı (%s)" % sonuc, []
    if aktif != "active":
        return "hasta", "birim %s/%s" % (aktif, b.get("SubState")), []
    t = h["tur"]
    if t == "etkin":
        return "saglikli", "", []
    if t == "tcp":
        return ("saglikli", "", []) if o.tcp(int(h.get("arg") or 0)) else ("hasta", "port %s yanıt vermiyor" % h.get("arg"), [])
    if t in ("panel", "http"):
        durum, j, hata = o.panel(h.get("arg") or PANEL_SAGLIK) if t == "panel" else o.http(h.get("arg"), 5.0)
        if durum == 0:
            return "hasta", "sağlık ucu yanıt vermiyor (%s)" % (hata or "?"), []
        if not isinstance(j, dict) or not j.get("ok"):
            return "hasta", "sağlık ucu: HTTP %s %s" % (durum, ",".join((j or {}).get("neden") or []) if isinstance(j, dict) else (hata or "")), []
        return "saglikli", "", list(j.get("uyari") or []) if t == "panel" else []
    if t == "slack":
        durum, j, _ = o.panel()
        if durum == 0 or not isinstance(j, dict):
            return "saglikli", "panel yanıt vermiyor; dinleyici değerlendirilmedi", []
        n = (j.get("baglanti") or {}).get("slack_dinleyici")
        if isinstance(n, int) and n < 1:
            return "hasta", "panelin onay akışına bağlı değil", []
        return "saglikli", "", []
    return "hasta", "bilinmeyen tür", []


def karar_ver(h, sonuc, st, simdi, kip, yavas_sn):
    """Hedefin durum kaydı (st) güncellenir; yapılacak iş döner: None | ("yeniden", neden) | ("dur", neden) |
    ("yavas", neden) | ("bildir", neden) | ("duzeldi", None)."""
    st.setdefault("ardisik", 0)
    st.setdefault("yeniden", [])
    st["yeniden"] = [x for x in st["yeniden"] if simdi - x < PENCERE_SN]
    onceki_sorun = bool(st.get("durdu") or st.get("alarm"))
    if sonuc in ("saglikli", "kapali_elle", "yok"):
        st["ardisik"] = 0
        st.pop("durdu", None)
        return ("duzeldi", None) if onceki_sorun and sonuc == "saglikli" else None
    # systemd'nin vazgeçmesi (start-limit-hit) de başarısızlıktır: bekçi kendi bütçesiyle (reset-failed + restart) dener. Böylece
    # önyüklemede ağ ya da Infisical geç gelince birim 3 hızlı denemede ölü kalmaz; bekçinin bütçesi de bitince durur.
    st["ardisik"] += 1
    if st.get("durdu"):
        return ("yavas", "bekci") if yavas_sn and simdi - st.get("son_deneme", 0) >= yavas_sn and h["yeniden"] and kip == "ac" else None
    if st["ardisik"] < ESIK:
        return None
    if not h["yeniden"] or kip != "ac":
        return ("bildir", "yeniden başlatılmaz" if not h["yeniden"] else "gözlem kipi") if not st.get("alarm") else None
    if len(st["yeniden"]) >= EN_COK:
        st["durdu"] = simdi
        st["son_deneme"] = simdi
        return ("dur", "bekci")
    return ("yeniden", None)


# ------------------------------------------------------------------------------------------- başıboş tarayıcı (2026-12-13)
# Olay: Maestro'nun alt ajanı kendi başsız Chromium'unu açıp (yazılımla WebGL) kapatmadı; 70 dk dört çekirdek. Olağan yol
# (maestro-tarayici.service) sınırlıdır; bu denetim servis DIŞINDAKİ tarayıcının en çok birkaç dakika yaşamasını sağlar.
TARAYICI_ADLARI = ("chromium", "chromium-browser", "chrome", "headless_shell", "chrome-headless-shell")   # süreç adı 15 harfe kırpılır
TARAYICI_ESIK_SN = 600                  # servise ait olmayan ana süreç en çok bu kadar yaşar (bekçi dakikada bir çalışır)
TARAYICI_TERM_BEKLE_SN = 5              # TERM'den sonra KILL'e kadar (bekçinin TimeoutStartSec'i 50 sn)
TARAYICI_SERVIS = "maestro-tarayici.service"
TARAYICI_BETIK = "/usr/local/lib/maestro/tarayici-servis.sh"
TARAYICI_PORT = "9223"
TARAYICI_PROFIL = os.path.join(".cache", "maestro-tarayici")       # ev dizinine göre
TARAYICI_ANAHTAR = "tarayici:basibos"


def komut_satiri(ham):
    """/proc/<pid>/cmdline → (argv, tek_dizgi). Olağan biçim NUL ile ayrılmış öğelerdir. Chromium süreç başlığını yeniden yazar:
    komut satırı boşlukla birleşmiş TEK dizgi olur (içinde tek NUL: sondaki; Pi'de ölçüldü, 2026-12-13). Tek dizgi boşluktan
    bölünür; boşluk içeren bir değer (yol) bu biçimde bölünmüş görünür, ayırt edilemez: tek_dizgi=True çağırana bunu söyler."""
    ogeler = [x.decode("utf-8", "replace") for x in ham.split(b"\0")]
    while ogeler and ogeler[-1] == "":
        ogeler.pop()
    if len(ogeler) == 1 and " " in ogeler[0].strip():
        return ogeler[0].split(), True
    return ogeler, False


def surec_oku(kok, pid):
    """/proc/<pid> → {"pid", "ppid", "ad", "exe", "durum", "baslangic", "uid", "argv", "tek_dizgi", "cgroup"} ya da None. Süreç
    okuma sırasında kaybolabilir (yarış): her okuma hatası "yok" sayılır, istisna dışarı çıkmaz. baslangic: önyüklemeden beri
    saat tıkı (stat 22. alan); pid yeniden kullanılırsa değişir. ad: çekirdeğin süreç adı (comm, 15 harf); exe: /proc/<pid>/exe
    bağının hedefi (okunamazsa None)."""
    d = os.path.join(kok, str(pid))
    try:
        with open(os.path.join(d, "stat"), "rb") as f:
            stat = f.read().decode("utf-8", "replace")
        with open(os.path.join(d, "status"), "rb") as f:
            status = f.read().decode("utf-8", "replace")
        with open(os.path.join(d, "cmdline"), "rb") as f:
            cmd = f.read()
        try:
            with open(os.path.join(d, "cgroup"), "rb") as f:
                cgroup = f.read().decode("utf-8", "replace")
        except OSError:
            cgroup = ""
        try:
            exe = os.readlink(os.path.join(d, "exe"))
        except OSError:
            exe = None
    except (OSError, ValueError):
        return None
    ac, kapa = stat.find("("), stat.rfind(")")      # ad boşluk ve parantez içerebilir: son ")" esas
    alan = stat[kapa + 1:].split() if 0 <= ac < kapa else []
    if len(alan) < 20:
        return None
    try:
        ppid, baslangic = int(alan[1]), int(alan[19])
        uid = next(tuple(int(x) for x in s.split()[1:5]) for s in status.splitlines() if s.startswith("Uid:"))
    except (ValueError, StopIteration):
        return None
    argv, tek = komut_satiri(cmd)
    return {"pid": int(pid), "ppid": ppid, "ad": stat[ac + 1:kapa], "exe": exe, "durum": alan[0], "baslangic": baslangic, "uid": uid,
            "argv": argv, "tek_dizgi": tek, "cgroup": cgroup}


def cgroup_yolu(metin):
    """cgroup v2 satırı ("0::/user.slice/.../maestro-tarayici.service") → yol; yoksa son satırın yolu."""
    satirlar = [s for s in str(metin or "").splitlines() if s.strip()]
    for s in satirlar:
        if s.startswith("0::"):
            return s[3:].strip()
    return satirlar[-1].split(":", 2)[-1].strip() if satirlar else ""


def bayrak(argv, ad):
    """--ad=deger bayraklarının değerleri (Chromium yalnız bu biçimi kullanır)."""
    return [a[len(ad) + 1:] for a in argv[1:] if a.startswith(ad + "=")]


def tarayici_adi_mi(s):
    """Ad komut satırından DEĞİL (Chromium onu yeniden yazar): çekirdeğin süreç adı (comm) ve /proc/<pid>/exe bağı. exe
    okunamazsa yalnız comm. Paket güncellemesinden sonra exe "… (deleted)" biter."""
    if s["ad"] not in {a[:15] for a in TARAYICI_ADLARI}:
        return False
    exe = s.get("exe")
    if exe:
        exe = exe[:-len(" (deleted)")] if exe.endswith(" (deleted)") else exe
        return os.path.basename(exe) in TARAYICI_ADLARI
    return True


def tarayici_ana_mi(s, uid):
    """Bu kullanıcının (gerçek, etkin, saklı, dosya uid'leri) canlı, adı tarayıcı olan ANA süreci mi? Alt süreçler (zygote,
    GPU, renderer, yardımcı) --type= taşır (tek dizgide de bir öğe olarak): onlar hedef değildir (ana süreç kapanınca kendileri
    kapanır)."""
    if not s or s["uid"] != (uid,) * 4 or s["durum"] in ("Z", "X") or not tarayici_adi_mi(s):
        return False
    return not any(a.startswith("--type=") for a in s["argv"])


def servise_ait_mi(s, ebeveyn, ev):
    """Ana süreç maestro-tarayici.service'in mi? Dört işaretin HEPSİ gerekir (Chromium'un ana süreci kendini
    app-org.chromium.Chromium-<pid>.scope'a taşıdığı için kendi cgroup'una bakılamaz):
      1. ebeveyni maestro-tarayici.service cgroup'unda, 2. ebeveyni servis betiği (TARAYICI_BETIK),
      3. tek --user-data-dir ve o da ~/.cache/maestro-tarayici, 4. tek --remote-debugging-port ve o da 9223.
    Bayraklar (3, 4) ve betik adı (2) aynı kullanıcı tarafından taklit edilebilir; 1 yalnız cgroup'a bilerek yazılarak.
    Amaç kazara açılan tarayıcıdır, aynı kullanıcı hakkıyla çalışan kasıtlı bir süreç değil. Komut satırı tek dizgiyse ve profil
    değerinden sonraki öğe bir bayrak değilse yol boşluk içeriyor olabilir: belirsiz, servis SAYILMAZ (kapalı yön). Döner:
    (bool, neden)."""
    if not ebeveyn:
        return False, "ebeveyn okunamadı"
    if os.path.basename(cgroup_yolu(ebeveyn["cgroup"])) != TARAYICI_SERVIS:
        return False, "ebeveyn servis grubunda değil"
    if TARAYICI_BETIK not in ebeveyn["argv"][:2]:
        return False, "ebeveyn servis betiği değil"
    profil = os.path.normpath(os.path.join(ev, TARAYICI_PROFIL))
    if [os.path.normpath(x) for x in bayrak(s["argv"], "--user-data-dir")] != [profil]:
        return False, "profil servisinki değil"
    if s.get("tek_dizgi"):
        i = next(j for j, a in enumerate(s["argv"]) if a.startswith("--user-data-dir="))
        if i + 1 < len(s["argv"]) and not s["argv"][i + 1].startswith("-"):
            return False, "profil yolu belirsiz (tek dizgi komut satırı)"
    if bayrak(s["argv"], "--remote-debugging-port") != [TARAYICI_PORT]:
        return False, "hata ayıklama kapısı servisinki değil"
    return True, ""


def _temiz(metin, sinir=120):
    """Günlüğe giden yol: denetim karakteri yok, kısa (satır enjeksiyonu olmasın)."""
    t = "".join(c if c.isprintable() else "?" for c in str(metin))
    return t if len(t) <= sinir else t[:sinir - 1] + "…"


class SurecOrtami:
    """Başıboş tarayıcı denetiminin dış dünyası: /proc, sinyal, saat. Gerçek kullanımda kok="/proc"; sinyal pidfd ile gider
    (açılan pidfd o sürece bağlıdır; ardından başlangıç zamanı yeniden doğrulanır: pid başka sürece geçmişse sinyal gitmez).
    Sınamada sahte kök ve gonder verilir; sahte kökle gerçek sinyal göndermek reddedilir."""

    def __init__(self, kok="/proc", gonder=None, uid=None, ev=None, hz=None, saat=time.monotonic, uyku=time.sleep):
        if gonder is None and kok != "/proc":
            raise ValueError("sahte /proc ile gerçek sinyal gönderilmez: gonder verin")
        self.kok, self.gonder = kok, gonder or os.kill
        self.pidfd = gonder is None and hasattr(os, "pidfd_open") and hasattr(signal, "pidfd_send_signal")
        self.uid = os.getuid() if uid is None else uid
        self.ev = ev or os.path.expanduser("~")
        self.hz = hz or os.sysconf("SC_CLK_TCK")
        self.saat, self.uyku = saat, uyku

    def pidler(self):
        try:
            return sorted(int(x) for x in os.listdir(self.kok) if x.isdigit())
        except OSError:
            return []

    def oku(self, pid):
        return surec_oku(self.kok, pid)

    def calisma_suresi(self):
        with open(os.path.join(self.kok, "uptime")) as f:
            return float(f.read().split()[0])

    def yasiyor(self, pid, baslangic):
        s = self.oku(pid)
        return bool(s) and s["baslangic"] == baslangic and s["durum"] not in ("Z", "X")

    def sinyal(self, pid, baslangic, sig):
        """Döner: gitti | yok (süreç kalmamış) | baska (pid başka sürecin: sinyal yok) | hata: <tür>."""
        fd = None
        try:
            if self.pidfd:
                try:
                    fd = os.pidfd_open(pid)
                except ProcessLookupError:
                    return "yok"
                except OSError:                          # çekirdek desteklemiyor: doğrulama + kill
                    fd = None
            s = self.oku(pid)
            if not s or s["durum"] in ("Z", "X"):
                return "yok"
            if s["baslangic"] != baslangic or not tarayici_ana_mi(s, self.uid):
                return "baska"
            if fd is not None:
                signal.pidfd_send_signal(fd, sig)
            else:
                self.gonder(pid, sig)
            return "gitti"
        except ProcessLookupError:
            return "yok"
        except OSError as h:
            return "hata: %s" % type(h).__name__
        finally:
            if fd is not None:
                os.close(fd)


def tarayicilar(ss):
    """Bu kullanıcının tarayıcı ana süreçleri: [{"pid", "baslangic", "yas_sn", "profil", "servis", "neden"}]."""
    simdi = ss.calisma_suresi()
    liste = []
    for pid in ss.pidler():
        s = ss.oku(pid)
        if not tarayici_ana_mi(s, ss.uid):
            continue
        ait, neden = servise_ait_mi(s, ss.oku(s["ppid"]) if s["ppid"] > 0 else None, ss.ev)
        profil = bayrak(s["argv"], "--user-data-dir")
        liste.append({"pid": s["pid"], "baslangic": s["baslangic"], "yas_sn": max(0, int(simdi - s["baslangic"] / float(ss.hz))),
                      "profil": _temiz(profil[-1]) if profil else "varsayılan", "servis": ait, "neden": neden})
    return liste


def tarayici_satiri(x):
    """Günlük ve bildirim satırı (komut satırının tamamı yazılmaz: adres ve belirteç taşıyabilir)."""
    ne = {"TERM": "başıboş tarayıcı durduruldu", "KILL": "başıboş tarayıcı durduruldu", "durdur": "başıboş tarayıcı",
          "gozlem": "başıboş tarayıcı (gözlem kipi: durdurmadım)"}.get(x["sonuc"], "başıboş tarayıcı durdurulamadı")
    ek = {"TERM": "", "KILL": " (KILL)", "durdur": " · YAPILACAK: durdur", "gozlem": ""}.get(x["sonuc"], " (%s)" % x["sonuc"])
    return "%s: pid %d, yaş %d dk, profil %s%s" % (ne, x["pid"], x["yas_sn"] // 60, x["profil"], ek)


def tarayici_denetle(ss, kip, kuru, bl, d):
    """Servise ait olmayan, TARAYICI_ESIK_SN'yi aşmış ana süreçlere TERM; TARAYICI_TERM_BEKLE_SN içinde kapanmayana KILL.
    kip gozlem: yalnız bildirir. kuru: hiçbir şey yapmaz, yazmaz. Döner: rapor parçası."""
    if ss.uid == 0:
        return {"hata": "root olarak çalışmaz"}
    hepsi = tarayicilar(ss)
    hedef = [x for x in hepsi if not x["servis"] and x["yas_sn"] >= TARAYICI_ESIK_SN]
    r = {"ana_surec": len(hepsi), "servis": sum(1 for x in hepsi if x["servis"]),
         "genc": sum(1 for x in hepsi if not x["servis"] and x["yas_sn"] < TARAYICI_ESIK_SN), "islem": []}
    if kuru or kip != "ac":
        r["islem"] = [dict(x, sonuc="durdur" if kuru else "gozlem") for x in hedef]
    else:
        sonuc = {x["pid"]: ss.sinyal(x["pid"], x["baslangic"], signal.SIGTERM) for x in hedef}
        yasayan = [x for x in hedef if sonuc[x["pid"]] == "gitti"]
        for x in yasayan:
            sonuc[x["pid"]] = "TERM"
        bitis = ss.saat() + TARAYICI_TERM_BEKLE_SN
        while yasayan and ss.saat() < bitis:
            ss.uyku(0.25)
            yasayan = [x for x in yasayan if ss.yasiyor(x["pid"], x["baslangic"])]
        for x in yasayan:                                # TERM'e direndi: KILL (aynı doğrulamayla)
            k = ss.sinyal(x["pid"], x["baslangic"], signal.SIGKILL)
            sonuc[x["pid"]] = "KILL" if k == "gitti" else ("TERM" if k in ("yok", "baska") else k)
        r["islem"] = [dict(x, sonuc=sonuc[x["pid"]]) for x in hedef if sonuc[x["pid"]] not in ("yok", "baska")]
        r["kaybolan"] = [x["pid"] for x in hedef if sonuc[x["pid"]] in ("yok", "baska")]
    for x in r["islem"]:
        for k in ("baslangic", "neden", "servis"):
            x.pop(k, None)
        x["satir"] = tarayici_satiri(x)
    if kuru:
        return r
    if r["islem"] and (kip == "ac" or not bl.acik(TARAYICI_ANAHTAR)):    # gözlemde her dakika yeniden yazılmaz
        bl.alarm(TARAYICI_ANAHTAR, "Başıboş tarayıcı durduruldu" if kip == "ac" else "Başıboş tarayıcı var",
                 "\n".join("🖥️ " + x["satir"] for x in r["islem"]), "uyari", telefon_iste=False)
        if kip == "ac":
            g = d.setdefault("tarayici", {})
            g["gecmis"] = ((g.get("gecmis") or []) + [{"an": bl.simdi, "satir": x["satir"]} for x in r["islem"]])[-10:]
    elif not r["islem"] and not hedef and bl.acik(TARAYICI_ANAHTAR):
        bl.duzeldi(TARAYICI_ANAHTAR, "Başıboş tarayıcı kalmadı", "🖥️ servis dışında 10 dk'yı aşan tarayıcı yok")
    return r


AYAR_ADLARI ={"MAESTRO_BEKCI": "ac", "MAESTRO_BEKCI_YAVAS_DK": str(YAVAS_DK), "MAESTRO_SESSIZ_SAAT": "23-8"}


def ayarlari_oku():
    return {k: kr.ayar(k, v) for k, v in AYAR_ADLARI.items()}


def varsayilan_hedefler():
    """HEDEFLER; kümesi kapalı hizmet (ör. Slack dinleyicisi) çıkarılır: bilerek çalışmayan hizmet yeniden başlatılmaz."""
    acik = ayar.acik_kumeler()
    return [h for h in HEDEFLER if "kume" not in h or h["kume"] in acik]


def calistir(hedefler=None, ortam=None, durum_yolu=None, kuru=False, bildirici=None, ayarlar=None, durum=None):
    """Bir tur. durum: önceden okunmuş durum sözlüğü (yoksa dosyadan). bildirici verilmezse durum["bildirim"] üzerinde kurulur.
    Döner: {"an", "kip", "kuru", "hedefler": [{birim, sonuc, neden, uyari, is, ...}], "tarayici": {...}}. Başıboş tarayıcı
    denetimi ortam verilmezse gerçek /proc ile, verilirse yalnız ortam.surecler varsa yapılır."""
    gercek = ortam is None
    o = ortam or Ortam()
    simdi = o.simdi
    ay = dict(AYAR_ADLARI, **(ayarlar if ayarlar is not None else ayarlari_oku()))
    kip = str(ay["MAESTRO_BEKCI"]).strip().lower() or "ac"
    kip = "kapali" if kip in kr.KAPALI else ("gozlem" if kip.startswith("g") else "ac")
    try:
        yavas_dk = float(ay["MAESTRO_BEKCI_YAVAS_DK"])
    except ValueError:
        yavas_dk = YAVAS_DK
    yavas_sn = max(0.0, yavas_dk) * 60
    durum_yolu = durum_yolu or os.path.join(kr.durum_dizin(), "bekci.json")
    d = durum if durum is not None else kr.json_oku(durum_yolu, {})
    d.setdefault("hedefler", {})
    d.setdefault("bildirim", {})
    rapor = {"an": time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime(simdi)), "kip": kip, "kuru": kuru, "hedefler": []}
    if kip == "kapali":
        return rapor
    bl = bildirici or kr.Bildirici(kr.kaynak_etiketi("Bekçi"), d["bildirim"], simdi=simdi, aralik=kr.sessiz_saat_coz(ay["MAESTRO_SESSIZ_SAAT"]), konu=kr.yerel_konu())
    for h in hedefler or varsayilan_hedefler():
        sonuc, neden, uyari = yokla(h, o)
        st = json.loads(json.dumps(d["hedefler"].get(h["birim"], {}))) if kuru else d["hedefler"].setdefault(h["birim"], {})
        is_ = karar_ver(h, sonuc, st, simdi, kip, yavas_sn)
        satir = {"birim": h["birim"], "sonuc": sonuc, "neden": neden, "uyari": uyari, "ardisik": st.get("ardisik", 0),
                 "yeniden_10dk": len(st.get("yeniden", [])), "durdu": bool(st.get("durdu")), "is": is_[0] if is_ else None}
        rapor["hedefler"].append(satir)
        anahtar = "birim:" + h["birim"]
        if kuru:
            continue
        st["son"], st["son_an"] = sonuc, simdi
        if is_ and is_[0] == "yeniden":
            ok, hata = o.yeniden_baslat(h["birim"])
            st["yeniden"].append(simdi)
            st["ardisik"] = 0
            st["alarm"] = True
            satir["yeniden_10dk"] = len(st["yeniden"])
            bl.alarm(anahtar, "%s yanıt vermedi, yeniden başlattım" % h["ad"],
                     "🖥️ %s · ❗ %s · 🔁 10 dk'da %d/%d%s" % (h["birim"], neden, len(st["yeniden"]), EN_COK, "" if ok else " · başlatılamadı: " + hata),
                     "orta", telefon_iste=False)
        elif is_ and is_[0] == "dur":
            st["alarm"] = True
            ne = "10 dk'da %d kez yeniden başlattım, düzelmedi" % EN_COK
            bl.alarm(anahtar, "%s çalışmıyor; durdum" % h["ad"],
                     "🖥️ %s · ❗ %s · %s. %s" % (h["birim"], neden, ne, ("%d dk'da bir tek deneme yapacağım." % round(yavas_sn / 60)) if yavas_sn and h["yeniden"] and kip == "ac" else "Elle bakılmalı."),
                     "yuksek", telefon_iste=True)
        elif is_ and is_[0] == "yavas":
            ok, hata = o.yeniden_baslat(h["birim"])
            st["son_deneme"] = simdi
            satir["yavas_deneme"] = ok
        elif is_ and is_[0] == "bildir":
            st["alarm"] = True
            bl.alarm(anahtar, "%s çalışmıyor" % h["ad"], "🖥️ %s · ❗ %s · %s" % (h["birim"], neden, is_[1]), "yuksek", telefon_iste=True)
        elif is_ and is_[0] == "duzeldi":
            st.pop("alarm", None)
            bl.duzeldi(anahtar, "%s yeniden çalışıyor" % h["ad"], "🖥️ %s · ✅ sağlık yoklaması geçti" % h["birim"])
        # panelin uyarıları: yeniden başlatma yok, tek bildirim; uyarı kalkınca düzeldi
        for u in ("tur_takildi", "art_arda_hata"):
            ua = "uyari:%s:%s" % (h["birim"], u)
            if u in uyari and not bl.acik(ua):
                bl.alarm(ua, {"tur_takildi": "Maestro'nun turu takılmış görünüyor", "art_arda_hata": "Maestro'da art arda hatalı turlar"}[u],
                         "🖥️ %s · ⏱️ panel /saglik uyarısı: %s · yeniden başlatmadım" % (h["birim"], u), "uyari", telefon_iste=False)
            elif u not in uyari and bl.acik(ua) and sonuc == "saglikli":
                bl.duzeldi(ua, "Uyarı kalktı: %s" % u, "🖥️ %s" % h["birim"])
    if gercek or o.surecler is not None:
        try:                                            # bu denetimin hatası öteki işleri (durum, bildirim) etkilemez
            rapor["tarayici"] = tarayici_denetle(o.surecler or SurecOrtami(), kip, kuru, bl, d)
        except Exception as h:
            rapor["tarayici"] = {"hata": "%s: %s" % (type(h).__name__, _temiz(h, 160))}
    if not kuru:
        bl.sabah()
        bl.temizle()
        d["son"] = {"an": simdi, "ozet": {x["birim"]: x["sonuc"] for x in rapor["hedefler"]}}
        kr.json_yaz(durum_yolu, d)
    return rapor


def metin(r):
    s = ["Bekçi · %s · kip %s%s" % (r["an"], r["kip"], " · KURU (hiçbir şey yapılmadı)" if r.get("kuru") else "")]
    if r["kip"] == "kapali":
        s.append("MAESTRO_BEKCI=0: kapalı.")
    for x in r["hedefler"]:
        s.append("  %-17s %-16s%s%s%s" % (x["birim"], x["sonuc"], (" · " + x["neden"]) if x["neden"] else "",
                                          (" · uyarı: " + ",".join(x["uyari"])) if x["uyari"] else "",
                                          (" · YAPILACAK: %s" % x["is"] if r.get("kuru") else " · yapıldı: %s" % x["is"]) if x["is"] else ""))
    t = r.get("tarayici") or {}
    s.extend("  " + x["satir"] for x in t.get("islem") or [])      # durdurulan başına tek satır (günlük)
    if t.get("hata"):
        s.append("  tarayıcı denetimi yapılamadı: %s" % t["hata"])
    return "\n".join(s)


def sina_bildirici(yol, simdi=None):
    """--sina-bildirim: Slack ve telefon yerine dosyaya yazan gönderici (Pi'de sahte servisle sınama)."""
    def yaz(tur, veri):
        with open(yol, "a", encoding="utf-8") as f:
            f.write(json.dumps({"an": time.time(), "tur": tur, "veri": veri}, ensure_ascii=False) + "\n")

    def slack(yontem, yuk):
        yaz("slack:" + yontem, yuk.get("text"))
        return {"ok": True, "kanal": "DSINAMA", "ts": "%.6f" % time.time()}

    def tel(baslik, metin_):
        yaz("telefon", baslik + " · " + metin_)
        return True
    return slack, tel


def ana(argv=None, cikis=None):
    cikis = cikis or sys.stdout
    a = argparse.ArgumentParser(prog="maestro-bekci", description="Maestro Pi servislerinin bekçisi (ayrıntı: bekci.py başı).")
    a.add_argument("komut", nargs="?", default="calistir", choices=("calistir", "durum", "sifirla"))
    a.add_argument("birim", nargs="?")
    a.add_argument("--kuru", action="store_true")
    a.add_argument("--json", action="store_true")
    a.add_argument("--hedef", action="append", default=[])
    a.add_argument("--durum", dest="durum_yolu")
    a.add_argument("--sina-bildirim")
    g = a.parse_args(argv)
    yol = g.durum_yolu or os.path.join(kr.durum_dizin(), "bekci.json")
    if g.komut == "durum":
        d = kr.json_oku(yol, {})
        if g.json:
            print(json.dumps(d, ensure_ascii=False, indent=1), file=cikis)
            return 0
        son = d.get("son") or {}
        print("Son çalıştırma: %s" % (time.strftime("%d.%m %H:%M:%S", time.localtime(son["an"])) if son.get("an") else "yok"), file=cikis)
        for b, st in sorted((d.get("hedefler") or {}).items()):
            print("  %-17s %-16s ardışık %d · 10 dk'da yeniden başlatma %d%s%s" % (
                b, st.get("son", "?"), st.get("ardisik", 0), len([x for x in st.get("yeniden", []) if time.time() - x < PENCERE_SN]),
                " · DURDU" if st.get("durdu") else "", " · alarm açık" if st.get("alarm") else ""), file=cikis)
        acik = [k for k, v in (d.get("bildirim") or {}).items() if not v.get("cozuldu")]
        print("Açık bildirim: %s" % (", ".join(acik) if acik else "yok"), file=cikis)
        gecmis = (d.get("tarayici") or {}).get("gecmis") or []
        if gecmis:
            print("Son başıboş tarayıcı (%s): %s" % (time.strftime("%d.%m %H:%M", time.localtime(gecmis[-1]["an"])), gecmis[-1]["satir"]), file=cikis)
        return 0
    if g.komut == "sifirla":
        if not g.birim:
            print("kullanım: maestro-bekci sifirla <birim>", file=sys.stderr)
            return 2
        d = kr.json_oku(yol, {})
        st = (d.get("hedefler") or {}).pop(g.birim, None)
        kr.json_yaz(yol, d)
        print("%s: %s" % (g.birim, "sıfırlandı" if st is not None else "kayıt yoktu"), file=cikis)
        return 0
    try:
        hedefler = [hedef_coz(x) for x in g.hedef] or None
    except ValueError as h:
        print(h, file=sys.stderr)
        return 2
    d = kr.json_oku(yol, {})
    bildirici = None
    if g.sina_bildirim:                         # sınama: Slack ve telefon yerine dosya; sessiz saat yok
        slack, tel = sina_bildirici(g.sina_bildirim)
        bildirici = kr.Bildirici(kr.kaynak_etiketi("Bekçi"), d.setdefault("bildirim", {}), slack=slack, telefon_gonder=tel, aralik=None)
    r = calistir(hedefler, durum_yolu=yol, kuru=g.kuru, bildirici=bildirici, durum=d)
    print(json.dumps(r, ensure_ascii=False, indent=1) if g.json else metin(r), file=cikis)
    return 0


if __name__ == "__main__":
    sys.exit(ana())
