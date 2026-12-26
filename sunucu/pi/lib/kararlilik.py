# -*- coding: utf-8 -*-
"""Bekçi (maestro-bekci) ve kanaryanın (maestro-kanarya) ortak parçaları (2026-12-01).

- durum dizini ~/.local/state/maestro (MAESTRO_DURUM_DIZINI), atomik JSON yazımı
- ayarlar: ayar.py (konsol > /etc/maestro/ops.env > ortam > varsayılan)
- sessiz saat (varsayılan 23-8, MAESTRO_SESSIZ_SAAT="23-8"): bu aralıkta TELEFON bildirimi gönderilmez, sabaha (sessiz saat
  bitince ilk çalıştırmaya) kalır; Slack DM her zaman gider. Sorun sabaha kadar düzeldiyse telefon bildirimi hiç gitmez.
- Bildirici: sahibine tek bildirim. Slack (DM; Slack bildirim biçimi kuralı: gönderen uygulama, üstte kaynak etiketi
  "MAESTRO_BILDIRIM_ETIKET · işlev" ve ayarlıysa MAESTRO_SLACK_SIMGE, renkli şeritli kompakt blok; durum değişince yeni mesaj
  atılmaz, ilk mesaj yerinde güncellenir, çözülünce başlık üstü çizilir) ve telefon (maestro-bildir). Aynı anahtar için açık alarm varken ikinci alarm yeni mesaj açmaz.
- Slack gönderimi ayrı süreçte: ayar.sir_komutu("slack", python3 kararlilik.py slack) (belirteç yalnız o süreçte; stdin
  {"yontem", "yuk"}, stdout {"ok", "kanal", "ts"}; yalnız sahibin DM'ine yazar). Slack kümesi kapalıysa süreç açılmaz.
- Olay birleştirme (2026-12-11, Aşama 1 madde 3): kaynaklar (bekçi, kanarya, ajan kopması, Zabbix duyurusu) aynı KONUDA
  (konu_anahtari: host / grup / servis) BIRLESTIRME_SN (10 dk) içinde ayrı Slack mesajı açmaz: ilk mesaj yerinde güncellenir ve
  her kaynak bir satır olur. Ortak defter ~/.local/state/maestro/birlesik.json (dosya kilidiyle; süreçler arası). Telefon
  bildirimi konu başına bir kez. Zabbix duyurusu yalnız AÇIK bir konuya katılır (kendisi yeni Slack mesajı açmaz: Zabbix
  kendi kanalına zaten yazar).
- Ardışık hata sayacı (2026-12-22; `ardisik`, kabuktan `python3 kararlilik.py ardisik`): zamanlayıcı araçları (maestro-alarm-duyur) tek düşüşte birimi düşürmez; art arda `esik` düşüşte birim düşer (görünür kalır) ve sahibine TEK uyarı gider,
  ilk başarıda aynı mesaj "düzeldi" olur. Durum ~/.local/state/maestro/ardisik-<ad>.json (yalnız sorun sürerken var).
"""
import contextlib
import json
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request

_DIZIN = os.path.dirname(os.path.abspath(__file__))
if _DIZIN not in sys.path:
    sys.path.insert(0, _DIZIN)
import ayar as _ayar  # noqa: E402

RENK = {"felaket": "#E01E5A", "yuksek": "#E01E5A", "orta": "#FFA059", "uyari": "#ECB22E", "bilgi": "#36C5F0", "duzeldi": "#2EB67D"}
EMOJI = {"felaket": "🚨", "yuksek": "🔴", "orta": "🟠", "uyari": "🟡", "bilgi": "🔵", "duzeldi": "✅"}
KAPALI = ("0", "hayir", "hayır", "false", "kapali", "kapalı")
BIRLESTIRME_SN = 600                       # aynı konudaki olaylar bu süre içinde tek Slack mesajında birleşir
SIDDET_SIRA = ("felaket", "yuksek", "orta", "uyari", "bilgi")
AZAMI_SATIR = 4                            # birleşik mesajın ayrıntısında en çok bu kadar kaynak satırı (kompakt biçim)


# ------------------------------------------------------------------------------------------------ ayar ve durum
def ayar(ad, varsayilan="", ortam=None, ops=None):
    """Etkin ayar (ayar.al). ortam ya da ops verilirse yalnız onlara bakılır: önce ortam, yoksa ops (sınamalar)."""
    if ortam is None and ops is None:
        return _ayar.al(ad, varsayilan)
    ortam = os.environ if ortam is None else ortam
    return ortam[ad] if ad in ortam else (ops or {}).get(ad, varsayilan)


def durum_dizin():
    """Durum dosyalarının dizini. Ayar içe aktarırken değil ilk kullanımda okunur (komutların --help'i hiçbir dosyaya bakmaz)."""
    return globals().get("DURUM_DIZIN") or _ayar.al("MAESTRO_DURUM_DIZINI") or os.path.join(os.path.expanduser("~"), ".local", "state", "maestro")


def __getattr__(ad):
    if ad == "DURUM_DIZIN":                # kr.DURUM_DIZIN okuyanlar (guncelle.py) için; sınamalar aynı adı atayarak değiştirir
        return durum_dizin()
    raise AttributeError(ad)


def kaynak_etiketi(islev):
    """Bildirimin kaynak etiketi: "<MAESTRO_BILDIRIM_ETIKET> · <işlev>"."""
    return "%s · %s" % (ayar("MAESTRO_BILDIRIM_ETIKET", "Maestro") or "Maestro", islev)


def json_oku(yol, varsayilan=None):
    try:
        with open(yol, encoding="utf-8") as f:
            j = json.load(f)
        return j if isinstance(j, dict) else (varsayilan if varsayilan is not None else {})
    except (OSError, ValueError):
        return varsayilan if varsayilan is not None else {}


def json_yaz(yol, veri):
    os.makedirs(os.path.dirname(yol) or ".", exist_ok=True)
    gecici = "%s.%d.yeni" % (yol, os.getpid())
    fd = os.open(gecici, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(veri, f, ensure_ascii=False, indent=1)
    os.replace(gecici, yol)


def sessiz_saat_coz(deger):
    """"23-8" → (23, 8). Geçersiz ya da boş: (23, 8). "kapali" → None (sessiz saat yok)."""
    d = str(deger or "").strip().lower()
    if d in KAPALI:
        return None
    try:
        a, b = (int(x) for x in d.split("-", 1))
        if 0 <= a <= 23 and 0 <= b <= 23 and a != b:
            return a, b
    except ValueError:
        pass
    return 23, 8


def sessiz_mi(an=None, aralik=(23, 8)):
    if aralik is None:
        return False
    s = time.localtime(time.time() if an is None else an).tm_hour
    a, b = aralik
    return (a <= s or s < b) if a > b else (a <= s < b)


# ------------------------------------------------------------------------------------------------ yoklama
def http_json(url, zaman_asimi=5.0, basliklar=None):
    """GET → (HTTP durumu, JSON ya da None, hata metni ya da None). Bağlantı/zaman aşımı: durum 0. basliklar: ek istek başlıkları."""
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=dict({"Accept": "application/json"}, **(basliklar or {}))),
                                    timeout=zaman_asimi) as r:
            govde, durum = r.read(65536), r.status
    except urllib.error.HTTPError as h:
        govde, durum = h.read(65536), h.code
    except (urllib.error.URLError, OSError, ValueError) as h:
        return 0, None, (type(getattr(h, "reason", h)).__name__ if isinstance(h, urllib.error.URLError) else type(h).__name__)
    try:
        return durum, json.loads(govde.decode("utf-8", "replace")), None
    except ValueError:
        return durum, None, "json_degil"


def tcp_acik(port, host="127.0.0.1", zaman_asimi=3.0):
    try:
        with socket.create_connection((host, port), timeout=zaman_asimi):
            return True
    except OSError:
        return False


def komut(argv, zaman_asimi=30, girdi=None):
    """(çıkış kodu, stdout, stderr); çalıştırılamazsa 127, zaman aşımında 124."""
    try:
        p = subprocess.run(argv, capture_output=True, text=True, timeout=zaman_asimi, input=girdi)
    except FileNotFoundError as h:
        return 127, "", str(h)
    except subprocess.TimeoutExpired:
        return 124, "", "zaman aşımı"
    except OSError as h:
        return 126, "", str(h)
    return p.returncode, p.stdout, p.stderr


def birim_durumu(birim, calistir=komut):
    """systemd --user biriminin durumu: {LoadState, ActiveState, SubState, Result, NRestarts, ...}."""
    kod, cikti, _ = calistir(["systemctl", "--user", "show", birim + ".service", "-p", "LoadState", "-p", "ActiveState", "-p", "SubState",
                              "-p", "Result", "-p", "NRestarts", "-p", "UnitFileState", "-p", "ActiveEnterTimestamp"], 15)
    d = {}
    for s in (cikti or "").splitlines():
        if "=" in s:
            k, v = s.split("=", 1)
            d[k] = v
    d["_kod"] = kod
    return d


# ------------------------------------------------------------------------------------------------ bildirim
def kac(s):
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def ust_satir(etiket):
    """Kaynak etiketi satırı (Slack bloğu): MAESTRO_SLACK_SIMGE ayarlıysa küçük resim, sonra kalın etiket."""
    simge = ayar("MAESTRO_SLACK_SIMGE", "")
    resim = [{"type": "image", "image_url": simge, "alt_text": ayar("MAESTRO_BILDIRIM_ETIKET", "Maestro") or "Maestro"}] if simge else []
    return {"type": "context", "elements": resim + [{"type": "mrkdwn", "text": "*%s*" % kac(etiket)}]}


def slack_yuku(etiket, baslik, ayrinti, siddet="yuksek", not_=None, cozuldu=False):
    """Slack bildirim biçimi kuralı (2026-11-27): üstte kaynak etiketi (simge + kalın işlev adı), renkli şeritli kompakt blok:
    durum + başlık tek satır, altında tek satır küçük ayrıntı. Çözülünce yeşil, ✅ ve başlığın üstü çizili."""
    renk = RENK["duzeldi" if cozuldu else siddet] if (cozuldu or siddet in RENK) else RENK["orta"]
    emoji = EMOJI["duzeldi"] if cozuldu else EMOJI.get(siddet, "🟠")
    b = kac(baslik)
    ust = "%s %s" % (emoji, ("~%s~" % b) if cozuldu else ("*%s*" % b))
    if not_:
        ust += "  _%s_" % kac(not_)
    return {
        "text": "%s %s%s" % (emoji, baslik, (" · " + not_) if not_ else ""),
        "blocks": [ust_satir(etiket)],
        "attachments": [{"color": renk, "blocks": [
            {"type": "section", "text": {"type": "mrkdwn", "text": ust}},
            {"type": "context", "elements": [{"type": "mrkdwn", "text": kac(ayrinti)[:1900] or " "}]}]}],
        "unfurl_links": False, "unfurl_media": False,
    }


def slack_surec(yontem, yuk, zaman_asimi=45, calistir=komut):
    """Slack çağrısını belirteçli alt süreçte yapar → {"ok", "kanal", "ts"} ya da {"ok": False, "hata"}. Slack kümesi kapalıysa süreç açılmaz."""
    try:
        argv = _ayar.sir_komutu("slack", ["/usr/bin/python3", os.path.abspath(__file__), "slack"], sirlar=("SLACK_BOT_TOKEN",))
    except _ayar.KumeKapali as h:
        return {"ok": False, "hata": str(h)}
    kod, cikti, hata = calistir(argv, zaman_asimi, json.dumps({"yontem": yontem, "yuk": yuk}, ensure_ascii=False))
    for s in reversed((cikti or "").splitlines()):
        if s.strip().startswith("{"):
            try:
                return json.loads(s)
            except ValueError:
                break
    return {"ok": False, "hata": "kod %s: %s" % (kod, (hata or "").strip()[-160:])}


def telefon(baslik, metin, calistir=komut):
    """maestro-bildir (panel üzerinden web push, zorla). True: en az bir cihaza gitti ya da panel kabul etti."""
    kod, cikti, _ = calistir(["maestro-bildir", baslik, metin], 40)
    return kod == 0


def konu_anahtari(host=None, grup=None, servis=None):
    """Birleştirme anahtarı: "host:<kısa ad>" (alan adı kırpılır, küçük harf) > "grup:<ad>" > "servis:<ad>"; hiçbiri yoksa None."""
    for tur, v in (("host", host), ("grup", grup), ("servis", servis)):
        v = " ".join(str(v or "").split()).lower()
        if v:
            if tur == "host" and not v.replace(".", "").isdigit():
                v = v.split(".")[0]
            return "%s:%s" % (tur, v[:80])
    return None


def yerel_konu():
    """Bu cihazın (Pi) konusu: bekçi ve kanarya aynı konuda birleşir. MAESTRO_BIRLESTIRME=0 birleştirmeyi kapatır (None)."""
    if str(ayar("MAESTRO_BIRLESTIRME", "1")).strip().lower() in KAPALI:
        return None
    return konu_anahtari(host=socket.gethostname())


def _guncelleme(yuk, s):
    return dict({x: y for x, y in yuk.items() if not x.startswith("unfurl")}, channel=s["kanal"], ts=s["ts"])


try:
    import fcntl
except ImportError:                                      # Windows (yalnız yerel sınama): kilitsiz
    fcntl = None


class Birlestirici:
    """Süreçler arası konu defteri (birlesik.json). Konu: {"slack": {kanal, ts}, "an", "son", "telefon", "kalemler": {kaynak: {...}}}.
    Konu AÇIK: çözülmemiş kalemi var. Yeni olay açık konuya ya da son değişikliği BIRLESTIRME_SN içinde olan konuya katılır (aynı mesaj
    yerinde güncellenir); değilse yeni mesaj açılır."""

    def __init__(self, yol=None, slack=slack_surec, simdi=None, pencere=BIRLESTIRME_SN, etiket=None):
        self.yol = yol or os.path.join(durum_dizin(), "birlesik.json")
        self.slack, self.pencere, self.etiket = slack, pencere, etiket or kaynak_etiketi("Olay")
        self.simdi = time.time() if simdi is None else simdi

    @contextlib.contextmanager
    def _defter(self):
        os.makedirs(os.path.dirname(self.yol) or ".", exist_ok=True)
        kilit = open(self.yol + ".kilit", "a+")
        try:
            if fcntl:
                fcntl.flock(kilit, fcntl.LOCK_EX)
            d = json_oku(self.yol, {})
            d.setdefault("konular", {})
            yield d
            for k in [k for k, v in d["konular"].items() if not self._acik(v) and self.simdi - float(v.get("son") or 0) > 2 * 86400]:
                d["konular"].pop(k, None)
            json_yaz(self.yol, d)
        finally:
            if fcntl:
                fcntl.flock(kilit, fcntl.LOCK_UN)
            kilit.close()

    @staticmethod
    def _acik(v):
        return any(not x.get("cozuldu") and not x.get("anlik") for x in (v.get("kalemler") or {}).values())

    def _taze(self, v):
        return bool(v) and (self._acik(v) or self.simdi - float(v.get("son") or 0) <= self.pencere)

    @staticmethod
    def _sirali(v):
        """Mesajdaki sıra: açıklar önce, sonra şiddet, sonra yaş. İlk AZAMI_SATIR kalem adıyla görünür, ötekiler yalnız sayılır."""
        return sorted((v.get("kalemler") or {}).values(), key=lambda x: (bool(x.get("cozuldu")), SIDDET_SIRA.index(x["siddet"]) if x.get("siddet") in SIDDET_SIRA else 9,
                                                                       x.get("an") or 0))

    def _yuk(self, v):
        """Konunun bütün kalemlerinden tek kompakt yük. Tek kalem: o kaynağın kendi yüküyle aynı."""
        k = self._sirali(v)
        acik = [x for x in k if not x.get("cozuldu")]
        if len(k) == 1:
            x = k[0]
            if x.get("cozuldu"):
                return slack_yuku(x["etiket"], x.get("cozum_baslik") or x["baslik"], x.get("cozum_ayrinti") or x["ayrinti"], "duzeldi",
                                  "düzeldi %s" % time.strftime("%H:%M", time.localtime(x["cozuldu"])), True)
            return slack_yuku(x["etiket"], x["baslik"], x["ayrinti"], x["siddet"], x.get("not_"))
        bas = acik[0] if acik else k[0]
        satirlar = []
        for x in k[:AZAMI_SATIR]:
            satirlar.append("%s %s: %s" % (EMOJI["duzeldi"] if x.get("cozuldu") else EMOJI.get(x.get("siddet"), "🟠"), x["etiket"].split("·")[-1].strip(),
                                           (x.get("cozum_baslik") or x["baslik"]) if x.get("cozuldu") else x["baslik"]))
        if len(k) > AZAMI_SATIR:
            satirlar.append("… %d kaynak daha" % (len(k) - AZAMI_SATIR))
        not_ = "%d kaynak · %s" % (len(k), "hepsi düzeldi %s" % time.strftime("%H:%M", time.localtime(self.simdi)) if not acik else "aynı konu")
        return slack_yuku(self.etiket, bas["baslik"], "\n".join(satirlar), bas.get("siddet") or "orta", not_, cozuldu=not acik)

    def _gonder(self, v):
        yuk = self._yuk(v)
        s = v.get("slack")
        if s and s.get("kanal") and s.get("ts"):
            r = self.slack("chat.update", _guncelleme(yuk, s))
        else:
            r = self.slack("chat.postMessage", yuk)
            if r.get("ok") and r.get("ts"):
                v["slack"] = {"kanal": r.get("kanal"), "ts": r.get("ts")}
        if r.get("ok"):
            for x in self._sirali(v)[:AZAMI_SATIR]:       # yalnız adıyla görünen kalem ulaşmış sayılır
                x["gitti"] = True
        return r

    def alarm(self, konu, kaynak, etiket, baslik, ayrinti, siddet="yuksek", not_=None, yalniz_katil=False, anlik=False):
        """Kaynağın olayını konuya yazar ve mesajı gönderir/günceller. Dönüş: {"ok", "slack", "yeni", "telefon"} ya da yalniz_katil
        verilmiş ve açık/taze konu yoksa None (hiçbir şey yapılmaz). anlik: çözülme sinyali olmayan tek seferlik olay (ajan kopması,
        Zabbix duyurusu): konuyu AÇIK tutmaz, yalnız BIRLESTIRME_SN boyunca katılım penceresi bırakır."""
        with self._defter() as d:
            v = d["konular"].get(konu)
            if not self._taze(v):
                if yalniz_katil:
                    return None
                v = d["konular"][konu] = {"an": self.simdi, "slack": None, "telefon": None, "kalemler": {}}
            eski = v["kalemler"].get(kaynak) or {}
            v["kalemler"][kaynak] = {"etiket": etiket, "baslik": baslik, "ayrinti": ayrinti, "siddet": siddet, "not_": not_,
                                     "an": eski.get("an") or self.simdi, "cozuldu": None, "anlik": bool(anlik),
                                     "gitti": bool(eski) and not eski.get("cozuldu") and eski.get("gitti", True)}
            v["son"] = self.simdi
            yeni = not (v.get("slack") or {}).get("ts")
            r = self._gonder(v)
            return {"ok": bool(r.get("ok")), "hata": r.get("hata"), "slack": v.get("slack"), "yeni": yeni, "telefon": v.get("telefon")}

    def telefon_isaretle(self, konu, durum):
        with self._defter() as d:
            v = d["konular"].get(konu)
            if v is not None and v.get("telefon") in (None, "bekliyor", "olmadi"):
                v["telefon"] = durum

    def vazgec(self, konu, kaynak):
        """Hiçbir mesajla ulaşmamış açık kalemi sessizce siler → silindi mi. Ulaşmışsa (başka kaynağın güncellemesiyle de) dokunmaz."""
        with self._defter() as d:
            v = d["konular"].get(konu) or {}
            x = (v.get("kalemler") or {}).get(kaynak)
            if not x or x.get("cozuldu") or x.get("gitti", True):
                return False
            del v["kalemler"][kaynak]
            if not v["kalemler"]:
                del d["konular"][konu]
            return True

    def duzeldi(self, konu, kaynak, baslik, ayrinti):
        """Kaynağın kalemini çözülmüş yapar; konunun başka açık kalemi varsa mesaj onları göstermeye devam eder."""
        with self._defter() as d:
            v = d["konular"].get(konu)
            if not v or kaynak not in (v.get("kalemler") or {}) or v["kalemler"][kaynak].get("cozuldu"):
                return None
            v["kalemler"][kaynak].update(cozuldu=self.simdi, cozum_baslik=baslik, cozum_ayrinti=ayrinti)
            v["son"] = self.simdi
            r = self._gonder(v)
            return {"ok": bool(r.get("ok")), "acik": self._acik(v), "slack": v.get("slack")}


class Bildirici:
    """Anahtar başına tek alarm. durum: kalıcı sözlük (çağıranın durum dosyasında "bildirim" alanı). slack/telefon: gönderici
    işlevleri (sınamada sahte). Gece (sessiz saat) telefon bildirimi "bekliyor" olarak kalır; sabah() gönderir.
    konu (2026-12-11): verilirse Slack mesajı Birlestirici üzerinden gider (aynı konudaki başka kaynaklarla tek mesaj) ve telefon
    bildirimi konu başına bir kez olur. konu yoksa eski davranış aynen."""

    def __init__(self, etiket, durum, slack=slack_surec, telefon_gonder=telefon, simdi=None, aralik=(23, 8), gunluk=None, konu=None, birlestirici=None):
        self.etiket, self.d = etiket, durum
        self.slack, self.tel = slack, telefon_gonder
        self.simdi = time.time() if simdi is None else simdi
        self.aralik = aralik
        self.gunluk = gunluk or (lambda *a: None)
        self.konu = konu
        self.bir = birlestirici or (Birlestirici(slack=slack, simdi=self.simdi) if konu else None)

    def acik(self, anahtar):
        return anahtar in self.d and not self.d[anahtar].get("cozuldu")

    def alarm(self, anahtar, baslik, ayrinti, siddet="yuksek", not_=None, telefon_iste=True, konu=None):
        """Yeni alarm ya da açık alarmın güncellemesi (aynı Slack mesajı yerinde). Telefon yalnız ilk kez istendiğinde."""
        k = self.d.get(anahtar)
        if k is None or k.get("cozuldu"):
            k = self.d[anahtar] = {"baslik": baslik, "an": self.simdi, "slack": None, "telefon": None}
        k.update(baslik=baslik, ayrinti=ayrinti, siddet=siddet, son=self.simdi)
        konu = konu or k.get("konu") or self.konu
        baska_tel = False
        if konu and self.bir is not None:
            k["konu"] = konu
            b = self.bir.alarm(konu, "%s|%s" % (self.etiket, anahtar), self.etiket, baslik, ayrinti, siddet, not_)
            r = {"ok": b["ok"], "hata": b.get("hata")}
            if b.get("slack"):
                k["slack"] = b["slack"]
            baska_tel = b.get("telefon") in ("gonderildi", "bekliyor")
        else:
            yuk = slack_yuku(self.etiket, baslik, ayrinti, siddet, not_)
            s = k.get("slack")
            if s and s.get("kanal") and s.get("ts"):
                r = self.slack("chat.update", _guncelleme(yuk, s))
            else:
                r = self.slack("chat.postMessage", yuk)
                if r.get("ok") and r.get("ts"):
                    k["slack"] = {"kanal": r.get("kanal"), "ts": r.get("ts")}
        self.gunluk("slack %s: %s" % (anahtar, "tamam" if r.get("ok") else r.get("hata")))
        if telefon_iste and k.get("telefon") is None:
            if baska_tel:
                k["telefon"] = "birlesik"                   # aynı konuda başka kaynak telefonu zaten çaldı / sabaha bekletti
            elif sessiz_mi(self.simdi, self.aralik):
                k["telefon"] = "bekliyor"
            else:
                k["telefon"] = "gonderildi" if self.tel(baslik, ayrinti[:170]) else "olmadi"
            if konu and self.bir is not None and k["telefon"] in ("gonderildi", "bekliyor"):
                self.bir.telefon_isaretle(konu, k["telefon"])
        return k

    def duzeldi(self, anahtar, baslik, ayrinti, not_="düzeldi"):
        k = self.d.get(anahtar)
        if k is None or k.get("cozuldu"):
            return None
        k.update(cozuldu=self.simdi)
        s = k.get("slack")
        if k.get("konu") and self.bir is not None and self.bir.duzeldi(k["konu"], "%s|%s" % (self.etiket, anahtar), baslik, ayrinti) is not None:
            pass
        else:
            yuk = slack_yuku(self.etiket, baslik, ayrinti, "duzeldi", "%s %s" % (not_, time.strftime("%H:%M", time.localtime(self.simdi))), True)
            if s and s.get("kanal") and s.get("ts"):
                self.slack("chat.update", _guncelleme(yuk, s))
            else:
                self.slack("chat.postMessage", yuk)
        if k.get("telefon") == "gonderildi":
            self.tel(baslik, "Düzeldi. " + ayrinti[:150])
        elif k.get("telefon") == "bekliyor":
            k["telefon"] = "gerek_kalmadi"
        return k

    def sabah(self):
        """Sessiz saatte bekletilen telefon bildirimlerini gönderir (alarm hâlâ açıksa)."""
        if sessiz_mi(self.simdi, self.aralik):
            return 0
        n = 0
        for k in self.d.values():
            if k.get("telefon") == "bekliyor" and not k.get("cozuldu"):
                k["telefon"] = "gonderildi" if self.tel(k.get("baslik") or "Maestro", "(gece) " + str(k.get("ayrinti") or "")[:160]) else "olmadi"
                n += 1
        return n

    def temizle(self, gun=7):
        for a in [a for a, k in self.d.items() if k.get("cozuldu") and self.simdi - k["cozuldu"] > gun * 86400]:
            self.d.pop(a, None)


# ------------------------------------------------------------------------------------------------ ardışık hata sayacı
def ardisik(ad, tamam, baslik, ayrinti="", esik=3, dizin=None, slack=slack_surec, simdi=None, konu=...):
    """Bir zamanlayıcı aracının sonucunu işler → art arda düşüş sayısı (0: sorun yok). esik'e varınca tek uyarı (Slack'e
    yazılamadıysa her turda yeniden, yazılınca durur); uyarı hiç gitmediyse "düzeldi" de gitmez; telefon yok. Çağıran, dönen sayı esik'ten küçükse 0 ile çıkar."""
    simdi = time.time() if simdi is None else simdi
    yol = os.path.join(dizin or durum_dizin(), "ardisik-%s.json" % ad)
    if tamam and not os.path.exists(yol):
        return 0
    d = json_oku(yol, {})
    n = d.get("n") if isinstance(d.get("n"), int) else 0
    b = d.get("bildirim") if isinstance(d.get("bildirim"), dict) else {}
    giden = []

    def gonder(yontem, yuk):
        if tamam and yontem == "chat.postMessage":       # düzelme yalnız var olan mesajı günceller, yeni mesaj açmaz
            return {"ok": False, "hata": "uyari_gitmemisti"}
        r = slack(yontem, yuk)
        giden.append(bool(r.get("ok")))
        return r
    bl = Bildirici(kaynak_etiketi("Arka plan"), b, slack=gonder, simdi=simdi, konu=yerel_konu() if konu is ... else konu)
    if tamam:
        os.remove(yol)                                   # önce sayaç: Slack yavaşsa ya da birim kesilirse sayı asılı kalmaz
        k = b.get(ad) or {}
        if bl.acik(ad) and not (k.get("konu") and bl.bir is not None and bl.bir.vazgec(k["konu"], "%s|%s" % (bl.etiket, ad))):
            bl.duzeldi(ad, baslik, "yeniden çalışıyor (%d düşüşten sonra)" % n)
        return 0
    n += 1
    d = {"n": n, "ilk": d.get("ilk") or int(simdi), "son": int(simdi), "bildirim": b, "uyarildi": bool(d.get("uyarildi"))}
    json_yaz(yol, d)                                     # bildirimden önce: birim zaman aşımına uğrasa da sayı kaybolmaz
    if n >= esik and not d["uyarildi"]:
        bl.alarm(ad, baslik, "%s · art arda %d düşüş" % (str(ayrinti)[:300], n), "uyari", telefon_iste=False)
        d["uyarildi"] = bool(giden and giden[-1])
        json_yaz(yol, d)
    return n


def _ardisik_komut(argv):
    """ardisik <ad> tamam|hata <esik> <başlık> [ayrıntı] → çıkış 1: art arda düşüş eşiğe vardı, 0: değil."""
    if len(argv) not in (4, 5) or argv[1] not in ("tamam", "hata") or not argv[2].isdigit() or int(argv[2]) < 1:
        print("kullanım: python3 kararlilik.py ardisik <ad> tamam|hata <esik> <başlık> [ayrıntı]", file=sys.stderr)
        return 2
    n = ardisik(argv[0], argv[1] == "tamam", argv[3], argv[4] if len(argv) == 5 else "", int(argv[2]))
    return 1 if n >= int(argv[2]) else 0


# ------------------------------------------------------------------------------------------------ Slack alt süreci
def _slack_cocuk():
    """Belirteçli süreç: stdin {"yontem", "yuk"} → stdout {"ok", "kanal", "ts"}. Yalnız sahibin DM'i."""
    for d in ("/usr/local/lib/maestro/posta", os.path.join(_DIZIN, "..", "..", "posta")):
        if os.path.isfile(os.path.join(d, "slack_posta.py")):
            sys.path.insert(0, os.path.abspath(d))
            break
    try:
        import slack_posta
        j = json.load(sys.stdin)
        yontem, yuk = j.get("yontem"), dict(j.get("yuk") or {})
        if yontem not in ("chat.postMessage", "chat.update"):
            raise ValueError("yontem")
        dm = slack_posta.dm_kanali()
        if yontem == "chat.update" and yuk.get("channel") != dm:
            raise ValueError("yalniz_dm")
        yuk["channel"] = dm
        r = slack_posta.cagir(yontem, yuk)
        print(json.dumps({"ok": True, "kanal": r.get("channel") or dm, "ts": r.get("ts") or yuk.get("ts")}))
        return 0
    except Exception as h:                                   # belirteç ya da gövde asla yazılmaz
        print(json.dumps({"ok": False, "hata": "%s:%s" % (type(h).__name__, str(getattr(h, "kod", "")) or str(h)[:60])}))
        return 1


if __name__ == "__main__":
    if sys.argv[1:2] == ["slack"]:
        sys.exit(_slack_cocuk())
    if sys.argv[1:2] == ["ardisik"]:
        sys.exit(_ardisik_komut(sys.argv[2:]))
    print("kullanım: python3 kararlilik.py slack  (stdin: {\"yontem\", \"yuk\"})", file=sys.stderr)
    sys.exit(2)
