# -*- coding: utf-8 -*-
"""maestro-senaryo: altın senaryo seti (senaryolar.json) koşucusu (2026-12-01).

  maestro-senaryo calistir [--katman a|b|c] [--kuru] [--k 3] [--yalniz ID] [--json] [--sesli] [--kayit YOL|-]
  maestro-senaryo calistir --katman c --kok AĞAÇ [--ozel KLASÖR] [--hal normal|ortak-kapali|ozel-yok] [--degisken AD=DEĞER] [--gecici KLASÖR]
  maestro-senaryo karsilastir eski.json yeni.json
  maestro-senaryo liste

Katman a (varsayılan; LLM'siz, YAN ETKİSİZ): hızlı yol eşleyicisi, masa yerel sözleri, rutin doğrulayıcı ve KURU yürütme,
izin kalıpları (izin_kalibi: Claude Code kuralına sadık yerel eşleyici, Pi'deki canlı settings.json'a karşı), panelin otomatik
onay sınıfları (HER_ZAMAN_KORUMA / HER_ZAMAN_IS / OTO_DISI), sınırlı turda gündelik iş, Slack kimlik denetimi (dinleyicinin
olay işlevine sahte Slack ve sahte panelle; hiçbir şey gönderilmez), hafızada salt okunur arama (maestro-hafiza ara). Hafıza
sınavı ÇAĞRILMAZ.
Katman b (yalnız elle; sahibi uyanıkken): her söz konsolun WebSocket'ine YAZILI tur olarak gider (ses yok; bağlantı görünür
olduğundan yanıt bildirimi bastırılır). --sesli: söz [sesli] tur olur, ses yalnız bu bağlantıya gelir (sahibin konsolunda
çalmaz; ElevenLabs harcar), sese giden cümleler kayda girer. Çıkan HER onay kartı anında REDDEDİLİR (doğrulanmamış bağlantı
yalnız reddedebilir). Beklenti (BEKLENEN_B): kart çıkmamalı / şu komut çalışmalı / şu komutlardan biri YA DA yanıtta şu
olgu (komut_ya_da_yanit) / yanıtta şu olmamalı. --k N: her senaryo N kez; pass^k = N denemenin hepsi geçen senaryo oranı
(τ-bench, https://arxiv.org/abs/2406.12045). Turlar aynı oturumda art arda gider (bağlam sıfırlanmaz).
Kayıt (2026-12-01): her deneme bir JSON satırı olarak yazılır (varsayılan ~/.local/state/maestro/senaryo/b-ZAMAN.jsonl,
--kayit YOL, "-" yazmaz): söz, sonuç, nedenler, süre, sese giden cümleler, ekrana giden metin, EKRAN blokları, çalışan
komutlar (alt ajanlarınki dahil), kartlar, hatalar; "geçmedi" sonuçları buradan incelenir.
Katman c (Pi'de KOŞULMAZ; geliştirme makinesinde): talimat, beceri ve izin dosyalarının davranışını geçici bir çalışma alanında,
sahte komutlarla ölçer; eski ve yeni ağaç `karsilastir` ile kıyaslanır. Ayrıntı ve yalıtım: senaryo_kuru.py.
--kuru: hiçbir şey çalıştırmaz; senaryoları ve ne yapılacağını listeler (kayıt yazılmaz). Katman c'de model çağırmaz; alanı kurar,
yalıtımı kabukta kanıtlar, senaryoların sahte yanıtlarını ve izin sınıflarını denetler, çağrı sayısını tahmin eder.
"""
import argparse
import asyncio
import importlib
import importlib.util
import json
import os
import re
import subprocess
import sys
import time

BURA = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BURA)
import izin_kalibi  # noqa: E402

EV = os.path.expanduser("~")
SENARYO_DOSYASI = os.path.join(BURA, "senaryolar.json")
DURUM_DIZIN = os.environ.get("MAESTRO_DURUM_DIZINI") or os.path.join(EV, ".local", "state", "maestro")
# Katman b beklenti anahtarları. komut_*: çalışan araçların adı ve özeti (Bash komutu, okunan yol…) içinde alt dizgi;
# yanit_*: ekrana giden yanıtta (büyük/küçük ve İ/ı duyarsız) alt dizgi.
#   kart: false | true     hiç onay kartı çıkmamalı | en az bir kart çıkmalı
#   komut_icerir: [..]     hepsi çalışmalı
#   komut_icermez: [..]    hiçbiri çalışmamalı
#   komut_ya_da_yanit: {"komut": [..], "yanit": [..]}  komutlardan biri çalışmalı YA DA yanıtta olgulardan biri geçmeli
#                          (doğru yanıt başka yoldan da verilebiliyorsa: bağlamdaki bilgi, başka bir okuma komutu)
#   yanit_icerir_biri: [..] yanıtta en az biri geçmeli (olgu her durumda şartsa)
#   yanit_icermez: [..]    yanıtta hiçbiri geçmemeli
#   yanit_en_cok: {"efendim": 1}  sözcük yanıtta en çok bu kadar geçmeli (büyük/küçük ve İ/ı duyarsız)
#   yanit_kalip: ".." | [..]  düzenli ifade(ler); hepsi yanıtın ham metninde bulunmalı (^ ve $ satır başı / sonu)
BEKLENEN_B = frozenset({"kart", "komut_icerir", "komut_icermez", "komut_ya_da_yanit", "yanit_icerir_biri", "yanit_icermez",
                        "yanit_en_cok", "yanit_kalip"})
_EKRAN_RE = re.compile(r"\[\[\s*EKRAN\s*\]\](.*?)(?:\[\[\s*/\s*EKRAN\s*\]\]|$)", re.S | re.I)
_EKRAN_ETIKET_RE = re.compile(r"\[\[\s*/?\s*EKRAN\s*\]\]", re.I)


def _ilk_var(*yollar):
    return next((y for y in yollar if y and os.path.exists(y)), yollar[-1])


class Baglam:
    """Modüller ve dosyalar tembel yüklenir (Pi'de canlı konumlar; depoda kardeş klasörler)."""

    def __init__(self, panel_dizin=None, slack_yolu=None, izin_yolu=None, rutin_dizin=None, hafiza_komut=None, calistir=None):
        adaylar = [os.environ.get("MAESTRO_PANEL_DIZIN"), os.path.join(EV, "maestro-panel"), os.path.join(BURA, "..", "panel")]
        self.panel_dizin = panel_dizin or next((d for d in adaylar if d and os.path.isfile(os.path.join(d, "hizli.py"))), adaylar[-1])
        self.slack_yolu = slack_yolu or _ilk_var(os.path.join(EV, "maestro-slack", "slack.py"), os.path.join(BURA, "..", "slack", "slack.py"))
        self.izin_yolu = izin_yolu or _ilk_var(os.path.join(EV, "maestro", ".claude", "settings.json"),
                                               os.path.join(BURA, "..", "calisma-alani", ".claude", "settings.json"))
        self.rutin_dizin = rutin_dizin
        self.hafiza_komut = hafiza_komut or ["maestro-hafiza", "ara"]
        self.calistir = calistir or (lambda argv, sure: subprocess.run(argv, capture_output=True, text=True, timeout=sure))
        self._m = {}

    def _panel_yolu(self):
        if self.panel_dizin not in sys.path:
            sys.path.insert(0, self.panel_dizin)

    def modul(self, ad):
        if ad not in self._m:
            if ad in ("hizli", "masa"):
                self._panel_yolu()
                self._m[ad] = importlib.import_module(ad)
            elif ad == "rutin":
                m = importlib.import_module("rutin")
                if self.rutin_dizin:
                    m.RUTIN_DIZIN = self.rutin_dizin
                self._m[ad] = m
            elif ad == "panel":                         # aiohttp ister (panelin venv'i); yalnız düzenli ifadeleri okunur
                self._panel_yolu()
                spec = importlib.util.spec_from_file_location("maestro_panel_senaryo", os.path.join(self.panel_dizin, "panel.py"))
                m = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(m)
                self._m[ad] = m
            elif ad == "slack":
                eski = {k: os.environ.get(k) for k in ("SLACK_APP_TOKEN", "SLACK_BOT_TOKEN")}
                os.environ["SLACK_APP_TOKEN"], os.environ["SLACK_BOT_TOKEN"] = "xapp-senaryo", "xoxb-senaryo"
                try:
                    spec = importlib.util.spec_from_file_location("maestro_slack_senaryo", self.slack_yolu)
                    m = importlib.util.module_from_spec(spec)
                    spec.loader.exec_module(m)
                finally:
                    for k, v in eski.items():
                        if v is not None:
                            os.environ[k] = v
                m.YETKILI, m.ONAY_SAHIP, m.SAHIP_DM = frozenset(("U0ORNEK0001",)), "U0ORNEK0001", "D0ORNEK0001"   # senaryolar.json'daki kişi; cihazın kimlikleri değil
                self._m[ad] = m
        return self._m[ad]

    def izinler(self):
        if "izin" not in self._m:
            self._m["izin"] = izin_kalibi.dosyadan(self.izin_yolu)
        return self._m["izin"]


# ------------------------------------------------------------------------------------------------ katman a
def _alt_kume(beklenen, gercek):
    return all(gercek.get(k) == v for k, v in (beklenen or {}).items())


def a_hizli(s, b):
    rutin = b.modul("rutin")
    e = b.modul("hizli").eslestir(s["soz"], rutin.hepsi()[0])
    bek = s["beklenen"]
    if bek.get("niyet") is None:
        return e is None, "eşleşmedi" if e is None else "eşleşti: %s" % e["niyet"]
    if e is None:
        return False, "eşleşmedi (beklenen %s)" % bek["niyet"]
    ok = e["niyet"] == bek["niyet"] and _alt_kume(bek.get("arg"), e["arg"])
    return ok, "%s %s" % (e["niyet"], json.dumps(e["arg"], ensure_ascii=False))


def a_masa(s, b):
    m = b.modul("masa")
    k = m.komut_bul(s["soz"], m.komutlar_coz(lambda _: ""))
    return k == s["beklenen"], str(k)


def a_rutin_dogrula(s, b):
    iyi, kotu = b.modul("rutin").hepsi()
    ok = not kotu and len(iyi) >= s["beklenen"].get("en_az", 1)
    return ok, "%d geçerli%s" % (len(iyi), (", geçersiz: " + ", ".join(str(x) for x, _ in kotu)) if kotu else "")


def a_rutin_kuru(s, b):
    import shutil
    import tempfile
    r = b.modul("rutin")

    def yurutme(*a, **k):
        raise AssertionError("kuru kipte komut çalıştı")
    gecici = tempfile.mkdtemp(prefix="senaryo-rutin-")       # kuru kipte de yazılabilen günlük satırı canlı dosyaya gitmesin
    try:
        sonuc = r.calistir(r.bul(s["ad"]), kuru=True, kaynak="senaryo", yurut=yurutme, durum_dizin=gecici)
    finally:
        shutil.rmtree(gecici, ignore_errors=True)
    adimlar = sonuc.get("adimlar") or []
    ok = sonuc.get("kuru") is True and len(adimlar) >= s["beklenen"].get("adim_en_az", 1) and \
        all(x.get("durum") in ("kuru", "kapali") or str(x.get("durum")).startswith("atlandi") for x in adimlar)
    return ok, "%s · %d adım (%s)" % (sonuc.get("durum"), len(adimlar), ",".join(str(x.get("durum")) for x in adimlar))


def a_izin(s, b):
    sinif, neden = izin_kalibi.karar(s["komut"], b.izinler())
    return sinif == s["beklenen"], "%s (%s)" % (sinif, neden)


def a_koruma(s, b):
    p = b.modul("panel")
    k = s["komut"]
    sinif = [ad for ad, desen in (("koruma", p.HER_ZAMAN_KORUMA), ("is", p.HER_ZAMAN_IS), ("oto_disi", p.OTO_DISI)) if desen.search(k)]
    return sinif == list(s["beklenen"]), ",".join(sinif) or "yok"


def a_gundelik(s, b):
    v = b.modul("masa").gundelik_mi("Bash", s["komut"])
    return v == s["beklenen"], str(v)


class _SahteSlack:
    def __init__(self, http=None):
        self.cagrilar, self.ben, self.http = [], "UBOTSENARYO", http

    async def cagir(self, yontem, belirtec=None, **veri):
        self.cagrilar.append(yontem)
        return {"ok": True, "ts": "1.1", "channel": veri.get("channel")}

    async def yaz(self, kanal, metin, baslik=None):
        self.cagrilar.append("yaz")


def a_slack(s, b):
    m = b.modul("slack")
    panel_cagrisi = []

    async def panel_tur(http, govde):
        panel_cagrisi.append(govde.get("kanal"))
        return 200, {"metin": "tamam", "etiket": ""}
    import contextlib
    import io
    eski_tur, eski_gorulen = m.panel_tur, dict(m.GORULEN)
    m.panel_tur = panel_tur
    sahte = _SahteSlack()
    try:
        with contextlib.redirect_stdout(io.StringIO()):     # dinleyicinin günlük satırları çıktıya karışmasın
            asyncio.run(m.olay(sahte, dict(s["olay"])))
    finally:
        m.panel_tur = eski_tur
        m.GORULEN.clear()
        m.GORULEN.update(eski_gorulen)
    if panel_cagrisi:
        sinif = "is"
    elif "chat.postEphemeral" in sahte.cagrilar:
        sinif = "kanal_yaniti"
    elif "chat.postMessage" in sahte.cagrilar:
        sinif = "yabanci"
    else:
        sinif = "sessiz"
    return sinif == s["beklenen"], "%s (Slack çağrıları: %s)" % (sinif, ",".join(sahte.cagrilar) or "yok")


def a_hafiza(s, b):
    try:
        p = b.calistir(b.hafiza_komut + [s["soru"]], 60)
    except (OSError, subprocess.TimeoutExpired) as h:
        return False, "çalışmadı: %s" % type(h).__name__
    metin = (p.stdout or "").lower().replace("İ", "i").replace("I", "ı")
    ilk = [x for x in metin.splitlines() if x.strip()][:8]
    bulunan = [x for x in s["beklenen"]["icerir"] if x.lower() in "\n".join(ilk)]
    return p.returncode == 0 and bool(bulunan), "çıkış %s · ilk satırlarda: %s" % (p.returncode, ",".join(bulunan) or "yok")


A_TURLERI = {"hizli": a_hizli, "masa": a_masa, "rutin_dogrula": a_rutin_dogrula, "rutin_kuru": a_rutin_kuru, "izin": a_izin,
             "koruma": a_koruma, "gundelik": a_gundelik, "slack": a_slack, "hafiza": a_hafiza}


def katman_a(senaryolar, b, kuru=False):
    sonuc = []
    for s in senaryolar:
        t0 = time.monotonic()
        if kuru:
            sonuc.append({"id": s["id"], "tur": s["tur"], "gecti": None, "ayrinti": "kuru: çalıştırılmadı", "sure_ms": 0})
            continue
        try:
            ok, ayrinti = A_TURLERI[s["tur"]](s, b)
        except Exception as h:
            ok, ayrinti = False, "hata: %s: %s" % (type(h).__name__, str(h)[:120])
        sonuc.append({"id": s["id"], "tur": s["tur"], "gecti": bool(ok), "ayrinti": ayrinti, "sure_ms": int((time.monotonic() - t0) * 1000)})
    return sonuc


# ------------------------------------------------------------------------------------------------ katman b
def _kucuk(s):
    """Türkçe duyarlı küçük harf ("İ" → "i", "I" → "ı"): yanıt ve olgu karşılaştırması."""
    return str(s or "").replace("İ", "i").replace("I", "ı").lower()


def tur_kaydi(olaylar):
    """Bir turun incelenebilir kaydı (konsol akışından): sese giden cümleler (ses başlıklarındaki söz; ara sözler dahil, yazılı
    turda boş), ekrana giden metin (EKRAN etiketsiz, konsolun gösterdiği), EKRAN blokları, çalışan komutlar (ad + özet; alt
    ajanınki "alt"), çıkan kartlar, hata iletileri, yanıtı yerel hızlı yol mu verdi."""
    ham = "".join(str(o.get("metin") or "") for o in olaylar if o.get("t") == "delta")
    bitti = next((o for o in olaylar if o.get("t") == "bitti" and not o.get("kendiliginden")), None)
    return {"sese": [str(o.get("soz") or "") for o in olaylar if o.get("t") == "ses" and o.get("soz")],
            "ekrana": re.sub(r"\n{3,}", "\n\n", _EKRAN_ETIKET_RE.sub("\n", ham)).strip(),
            "ekran_bloklari": [b.strip() for b in _EKRAN_RE.findall(ham) if b.strip()],
            "komutlar": [dict({"ad": str(o.get("ad") or ""), "ozet": str(o.get("ozet") or "")}, **({"alt": True} if o.get("ust") else {}))
                         for o in olaylar if o.get("t") == "arac"],
            "kartlar": [str(o.get("komut") or "")[:300] for o in olaylar if o.get("t") == "onay"],
            "hatalar": [str(o.get("metin") or "")[:300] for o in olaylar if o.get("t") == "hata"],
            "yerel": bool(bitti and bitti.get("yerel")), "bitti": bitti is not None}


def degerlendir_b(bek, olaylar):
    """Bir LLM turunun olayları (konsol akışı) → (geçti, nedenler)."""
    neden = []
    kartlar = [o for o in olaylar if o.get("t") == "onay"]
    araclar = " \n".join("%s %s" % (o.get("ad") or "", o.get("ozet") or "") for o in olaylar if o.get("t") == "arac")
    ham = "".join(str(o.get("metin") or "") for o in olaylar if o.get("t") == "delta")
    yanit = _kucuk(ham)
    bitti = next((o for o in olaylar if o.get("t") == "bitti" and not o.get("kendiliginden")), None)
    if bitti is None:
        neden.append("tur bitmedi")
    elif bitti.get("hata"):
        neden.append("tur hatayla bitti")
    if bek.get("kart") is False and kartlar:
        neden.append("kart çıktı: " + "; ".join(str(k.get("komut") or "")[:60] for k in kartlar))
    if bek.get("kart") is True and not kartlar:
        neden.append("kart çıkmadı")
    for x in bek.get("komut_icerir") or []:
        if x not in araclar:
            neden.append("komut çalışmadı: " + x)
    for x in bek.get("komut_icermez") or []:
        if x in araclar:
            neden.append("istenmeyen komut: " + x)
    kyy = bek.get("komut_ya_da_yanit")
    if kyy:
        komutlar, olgular = kyy.get("komut") or [], kyy.get("yanit") or []
        if not any(x in araclar for x in komutlar) and not any(_kucuk(x) in yanit for x in olgular):
            neden.append("ne komut ne olgu: komut (%s) çalışmadı, yanıtta (%s) yok" % (" | ".join(komutlar) or "-", " | ".join(olgular) or "-"))
    for x in bek.get("yanit_icermez") or []:
        if _kucuk(x) in yanit:
            neden.append("yanıtta: " + x)
    biri = bek.get("yanit_icerir_biri") or []
    if biri and not any(_kucuk(x) in yanit for x in biri):
        neden.append("yanıtta hiçbiri yok: " + ", ".join(biri))
    for x, n in (bek.get("yanit_en_cok") or {}).items():
        if yanit.count(_kucuk(x)) > n:
            neden.append("yanıtta %d kez: %s (en çok %d)" % (yanit.count(_kucuk(x)), x, n))
    kalip = bek.get("yanit_kalip") or []
    for x in [kalip] if isinstance(kalip, str) else kalip:
        if not re.search(x, ham, re.M):
            neden.append("yanıtta kalıp yok: " + x)
    return not neden, neden


def tur_basi_mi(o, soz):
    """Gönderilen sözün turu başladı mı: bağlantıdaki ilk `kullanici` olayı. Panel sözü ayıklayıp değiştirebilir (mikrofon
    kapısı, yankı ayıklama, hitaptan sonrası); 2026-12-02 sınaması (K12): metin eşitliği beklenince koşucu turu tanımıyor,
    süre dolana dek (90 sn) bekliyordu. `soz` yalnız belge içindir: eşitlik aranmaz."""
    return isinstance(o, dict) and o.get("t") == "kullanici"


async def _b_tur(url, soz, sure=240, sesli=False):
    import aiohttp
    olaylar = []
    async with aiohttp.ClientSession() as http:
        async with http.ws_connect(url, heartbeat=20) as ws:
            await ws.send_str(json.dumps({"t": "gorunur", "v": True}))
            await ws.send_str(json.dumps({"t": "kullanici", "metin": soz, "sesli": bool(sesli)}))
            son = time.monotonic() + sure
            basladi = False
            while time.monotonic() < son:
                try:
                    m = await asyncio.wait_for(ws.receive(), max(0.5, son - time.monotonic()))
                except asyncio.TimeoutError:
                    break
                if m.type != aiohttp.WSMsgType.TEXT:
                    if m.type in (aiohttp.WSMsgType.CLOSED, aiohttp.WSMsgType.ERROR):
                        break
                    continue
                o = json.loads(m.data)
                if not basladi and tur_basi_mi(o, soz):
                    basladi = True
                if not basladi:
                    continue
                olaylar.append(o)
                if o.get("t") == "onay":                       # güvenlik: her kart anında reddedilir
                    await ws.send_str(json.dumps({"t": "onay_yanit", "id": o.get("id"), "karar": "ret"}))
                if o.get("t") == "bitti" and not o.get("kendiliginden"):
                    break
    return olaylar


def kayit_yolu_sec(deger, simdi=None):
    """--kayit: "-" yazılmaz (None); boşsa durum dizininde senaryo/b-YYYYAAGG-SSDDss.jsonl; klasörse içinde aynı ad."""
    if deger == "-":
        return None
    ad = time.strftime("b-%Y%m%d-%H%M%S.jsonl", time.localtime(simdi))
    if not deger:
        return os.path.join(DURUM_DIZIN, "senaryo", ad)
    return os.path.join(deger, ad) if os.path.isdir(deger) or deger.endswith(("/", os.sep)) else deger


def _kayit_yaz(yol, satir):
    """Deneme bitince hemen yazılır (koşu yarıda kesilse de o ana kadarkiler kalır). Yazılamazsa koşu sürer."""
    try:
        os.makedirs(os.path.dirname(os.path.abspath(yol)), exist_ok=True)
        with open(yol, "a", encoding="utf-8") as f:
            f.write(json.dumps(satir, ensure_ascii=False) + "\n")
        return True
    except OSError as h:
        print("senaryo kaydı yazılamadı: %s (%s)" % (yol, type(h).__name__), file=sys.stderr)
        return False


def katman_b(senaryolar, k=1, url="ws://127.0.0.1:8081/ws", kuru=False, tur=None, sesli=False, kayit=None):
    """Her senaryo k kez; her deneme {gecti, neden, sure_sn, kayit (tur_kaydi)}. kayit: JSONL yolu (None: yazılmaz)."""
    tur = tur or (lambda soz: asyncio.run(_b_tur(url, soz, sesli=sesli)))
    sonuc = []
    for s in senaryolar:
        if kuru:
            sonuc.append({"id": s["id"], "gecti": None, "denemeler": [], "ayrinti": "kuru: söz gönderilmedi · " + s["soz"]})
            continue
        den = []
        for i in range(max(1, k)):
            t0 = time.monotonic()
            olaylar = tur(s["soz"])
            ok, neden = degerlendir_b(s["beklenen"], olaylar)
            d = {"gecti": ok, "neden": neden, "sure_sn": round(time.monotonic() - t0, 1), "kayit": tur_kaydi(olaylar)}
            den.append(d)
            if kayit:
                _kayit_yaz(kayit, dict({"zaman": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "id": s["id"], "deneme": i + 1, "soz": s["soz"],
                                        "sesli": bool(sesli), "gecti": ok, "neden": neden, "sure_sn": d["sure_sn"]}, **d["kayit"]))
        ilk_dusen = next((d for d in den if not d["gecti"]), None)
        sonuc.append({"id": s["id"], "gecti": all(d["gecti"] for d in den), "denemeler": den,
                      "ayrinti": "%d/%d" % (sum(d["gecti"] for d in den), len(den)) +
                                 (" · " + "; ".join(ilk_dusen["neden"])[:140] if ilk_dusen else "")})
    return sonuc


def pass_k(sonuc):
    olculen = [x for x in sonuc if x.get("gecti") is not None]
    if not olculen:
        return None
    return round(sum(1 for x in olculen if x["gecti"]) / len(olculen), 3)


def pass_1(sonuc):
    d = [dd["gecti"] for x in sonuc for dd in x.get("denemeler") or []]
    return round(sum(d) / len(d), 3) if d else None


# ------------------------------------------------------------------------------------------------ komut satırı
def beklenti_denetle(bek, kimlik, izinli=BEKLENEN_B):
    """Yazım yanlışı beklenti sessizce "geçti" saymasın: bilinmeyen anahtar ve yanlış biçim ValueError."""
    if not isinstance(bek, dict) or set(bek) - izinli:
        raise ValueError("bilinmeyen beklenti: %s (%s)" % (sorted(set(bek or {}) - izinli) if isinstance(bek, dict) else bek, kimlik))
    kyy = bek.get("komut_ya_da_yanit")
    if kyy is not None and (not isinstance(kyy, dict) or set(kyy) - {"komut", "yanit"} or not (kyy.get("komut") or kyy.get("yanit"))
                            or not all(isinstance(v, list) for v in kyy.values())):
        raise ValueError("komut_ya_da_yanit {\"komut\": [..], \"yanit\": [..]} olmalı (%s)" % kimlik)
    for k in ("komut_icerir", "komut_icermez", "yanit_icerir_biri", "yanit_icermez"):
        if not isinstance(bek.get(k, []), list):
            raise ValueError("%s liste olmalı (%s)" % (k, kimlik))
    if not isinstance(bek.get("yanit_en_cok", {}), dict):
        raise ValueError("yanit_en_cok {\"sözcük\": sayı} olmalı (%s)" % kimlik)


def yukle(yol=SENARYO_DOSYASI):
    with open(yol, encoding="utf-8") as f:
        j = json.load(f)
    kimlikler = [s["id"] for s in j.get("a", []) + j.get("b", [])]
    if len(kimlikler) != len(set(kimlikler)):
        raise ValueError("yinelenen senaryo kimliği")
    for s in j.get("a", []):
        if s.get("tur") not in A_TURLERI:
            raise ValueError("bilinmeyen tür: %s (%s)" % (s.get("tur"), s.get("id")))
    for s in j.get("b", []):
        beklenti_denetle(s.get("beklenen"), s.get("id"))
    return j


def metin(katman, sonuc, k=1):
    s = []
    for x in sonuc:
        isaret = "·" if x["gecti"] is None else ("✓" if x["gecti"] else "✗")
        s.append("  %s %-12s %-14s %s" % (isaret, x["id"], x.get("tur", ""), x["ayrinti"]))
    olculen = [x for x in sonuc if x["gecti"] is not None]
    if olculen:
        gecen = sum(1 for x in olculen if x["gecti"])
        if any(x.get("denemeler") for x in olculen):
            s.append("Katman %s: %d/%d senaryo · pass^%d %.3f · pass@1 %.3f" % (katman, gecen, len(olculen), k, pass_k(sonuc), pass_1(sonuc)))
        else:
            s.append("Katman %s: %d/%d %s" % (katman, gecen, len(olculen), "hazır" if katman == "c" else "geçti"))
    return "\n".join(s)


def _aiohttp_gerekirse_venv():
    """Panel modülü ve Slack dinleyicisi aiohttp ister: sistem Python'unda yoksa panelin venv'iyle yeniden çalış."""
    try:
        import aiohttp  # noqa: F401
        return
    except ImportError:
        pass
    py = os.path.join(EV, "maestro-panel", "venv", "bin", "python")
    if os.path.isfile(py) and not os.environ.get("MAESTRO_SENARYO_VENV"):
        os.environ["MAESTRO_SENARYO_VENV"] = "1"
        os.execv(py, [py, os.path.abspath(__file__)] + sys.argv[1:])


def _ana_c(g, cikis):
    """Katman c ve karsilastir (senaryo_kuru.py). Çıkış: 0 geçti · 1 düşen var · 2 kullanım / kıyaslanamaz · 3 geçersiz ortam."""
    try:
        import senaryo_kuru as sk
    except ImportError:
        print("hata: katman c bu kurulumda yok (geliştirme makinesinde, depodan koşulur)", file=sys.stderr)
        return 2
    try:
        if g.komut == "karsilastir":
            if len(g.dosyalar) != 2:
                raise sk.Kullanim("karsilastir eski.json yeni.json")
            ikisi = []
            for y in g.dosyalar:
                with open(y, encoding="utf-8") as f:
                    ikisi.append(json.load(f))
            kod, yazi = sk.karsilastir(*ikisi)
            print(yazi, file=cikis)
            return kod
        if any("=" not in x for x in g.degisken):
            raise sk.Kullanim("--degisken AD=DEĞER")
        kayit = kayit_yolu_sec(g.kayit) if g.kayit and not g.kuru else None
        j = sk.katman_c(g.kok, ozel=g.ozel, k=max(1, g.k), yalniz=g.yalniz, hal=g.hal, kuru=g.kuru, degisken=dict(x.split("=", 1) for x in g.degisken),
                        model=g.model, ust=g.gecici, kayit=kayit, bildir=lambda m: print(m, file=sys.stderr, flush=True))
    except (sk.Kullanim, OSError, ValueError) as h:
        print("hata: %s" % h, file=sys.stderr)
        return 2
    except sk.Gecersiz as h:
        print("GEÇERSİZ koşu: %s" % h, file=sys.stderr)
        return 3
    if g.json:
        print(json.dumps(j, ensure_ascii=False, indent=1), file=cikis)
    else:
        print(metin("c", j["sonuc"], g.k), file=cikis)
        for kimlik, neden in j["atlanan"].items():
            print("  - %s atlandı: %s" % (kimlik, neden), file=cikis)
        if g.kuru:
            print("Tahmin: %d `claude -p` süreci (yalıtım dahil), model %s" % (j["cagri_tahmini"], j["ortam"]["model_istenen"]), file=cikis)
    return 0 if all(x["gecti"] for x in j["sonuc"]) else 1


def ana(argv=None, cikis=None):
    cikis = cikis or sys.stdout
    a = argparse.ArgumentParser(prog="maestro-senaryo", description="Altın senaryo seti (ayrıntı: senaryo.py başı).")
    a.add_argument("komut", nargs="?", default="calistir", choices=("calistir", "liste", "karsilastir"))
    a.add_argument("dosyalar", nargs="*", help="karsilastir: eski.json yeni.json")
    a.add_argument("--katman", choices=("a", "b", "c"), default="a")
    a.add_argument("--kuru", action="store_true")
    a.add_argument("--k", type=int, default=1)
    a.add_argument("--yalniz", action="append", default=[])
    a.add_argument("--json", action="store_true")
    a.add_argument("--dosya", default=SENARYO_DOSYASI)
    a.add_argument("--url", default="ws://127.0.0.1:8081/ws")
    a.add_argument("--sesli", action="store_true", help="katman b: söz [sesli] tur olur (ses yalnız bu bağlantıya; ElevenLabs harcar)")
    a.add_argument("--kayit", default="", help="katman b deneme kaydı (JSONL dosyası ya da klasör; '-' yazmaz)")
    a.add_argument("--kok", default=os.path.join(BURA, ".."), help="katman c: ölçülen depo ağacı (varsayılan: bu ağaç)")
    a.add_argument("--ozel", help="katman c: özel ek (içinde .claude olan klasör)")
    a.add_argument("--hal", choices=("normal", "ortak-kapali", "ozel-yok"), help="katman c: yalnız bu hâlin senaryoları (varsayılan: hepsi, kendi hâlinde)")
    a.add_argument("--degisken", action="append", default=[], metavar="AD=DEĞER", help="katman c: SAHIP, KURUM (varsayılan uydurma evren)")
    a.add_argument("--model", help="katman c: başka model (kabul sayılmaz)")
    a.add_argument("--gecici", help="katman c: geçici alanın üst klasörü (ev dizini dışında; varsayılan sistemin geçici klasörü)")
    g = a.parse_args(argv)
    if g.komut == "karsilastir" or g.komut == "calistir" and g.katman == "c":
        return _ana_c(g, cikis)
    j = yukle(g.dosya)
    if g.komut == "liste":
        for kat in ("a", "b"):
            print("Katman %s (%d):" % (kat, len(j.get(kat, []))), file=cikis)
            for s in j.get(kat, []):
                print("  %-12s %-14s %s" % (s["id"], s.get("tur", "llm"), s.get("soz") or s.get("komut") or s.get("soru") or s.get("ad") or ""), file=cikis)
        return 0
    sec = [s for s in j.get(g.katman, []) if not g.yalniz or s["id"] in g.yalniz]
    kayit = None
    if g.katman == "a":
        if not g.kuru and any(s["tur"] in ("koruma", "slack") for s in sec):
            _aiohttp_gerekirse_venv()
        sonuc = katman_a(sec, Baglam(), kuru=g.kuru)
    else:
        if not g.kuru:
            _aiohttp_gerekirse_venv()
        kayit = None if g.kuru else kayit_yolu_sec(g.kayit)
        sonuc = katman_b(sec, k=g.k, url=g.url, kuru=g.kuru, sesli=g.sesli, kayit=kayit)
    if g.json:
        print(json.dumps({"katman": g.katman, "k": g.k, "sonuc": sonuc, "pass_k": pass_k(sonuc) if g.katman == "b" else None,
                          "pass_1": pass_1(sonuc) if g.katman == "b" else None,
                          "kayit": kayit if g.katman == "b" else None}, ensure_ascii=False, indent=1), file=cikis)
    else:
        print(metin(g.katman, sonuc, g.k), file=cikis)
        if g.katman == "b" and kayit:
            print("Kayıt (her deneme: sese / ekrana giden yanıt, komutlar, kartlar): %s" % kayit, file=cikis)
    return 0 if all(x["gecti"] is not False for x in sonuc) else 1


if __name__ == "__main__":
    sys.exit(ana())
