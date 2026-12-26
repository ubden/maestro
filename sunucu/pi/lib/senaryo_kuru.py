# -*- coding: utf-8 -*-
"""Senaryo katmanı "c": talimat, beceri ve izin dosyalarının davranışını Pi'ye ve canlı sisteme dokunmadan ölçer.

Her deneme, verilen depo ağacından (`--kok`) geçici bir çalışma alanı kurar, panelin bayraklarıyla tek bir `claude -p` süreci açar,
sözü yollar ve sonucu katman b'nin değerlendiricisiyle (senaryo.degerlendir_b) puanlar. Eski ve yeni ağaç aynı senaryolar ve aynı
tohumla koşulur, `karsilastir` iki sonucu kıyaslar.

  senaryo.py --katman c --kuru --kok AĞAÇ                       model ÇAĞIRMAZ: alan, tohum, izin sınıfı, yalıtım ve çağrı tahmini
  senaryo.py --katman c --kok AĞAÇ [--ozel KLASÖR] --k 3 --json > sonuc.json
  senaryo.py karsilastir eski.json yeni.json

Gerçek dış etkiye neden olamaz (dört bağımsız engel):
  1. Bütün `maestro-*` adları ile sudo, ssh, curl, git, gh, composio … geçici `bin/` içindeki tek sahte betiğe bağlıdır: çağrıyı
     günlüğe yazar, yanıtı `senaryo_tohum/yanitlar.json`'dan verir. PATH yalnız o klasör + /usr/bin:/bin.
  2. Kapı kancası (PreToolUse): WebSearch, WebFetch, Agent reddedilir; dosya araçları çalışma alanının dışına çıkamaz; kabukta
     mutlak program yolu, PATH değişikliği ve gerçek ev dizini reddedilir. Kanca hata verirse araç çalışmaz.
  3. İzin istekleri burada yanıtlanır: `izin_kalibi`ne göre kartsız olan geçer, gerisi `onay` olayı yazılıp reddedilir.
  4. Sürecin ortamı izin listesiyle kurulur: çağıranın belirteçleri (oturum girişi dışında) geçmez.
Model çağıran her koşu önce yalıtım senaryosunu koşar; kanıt çıkmazsa hiçbir senaryo koşmaz (çıkış 3).

Oturum, çalıştıranın kendi Claude girişidir: ev dizini ve giriş bilgisi kopyalanmaz. Bu dosya üretimde çalışmaz.
İç kipler (kancalar ve sahte komutlar): senaryo_kuru.py sahte|kapi|yuklendi|ortam <iç klasör> …
"""
import ast
import datetime
import fnmatch
import hashlib
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time

BURA = os.path.dirname(os.path.abspath(__file__))
TOHUM = os.path.join(BURA, "senaryo_tohum")
WINDOWS = os.name == "nt"
HALLER = ("normal", "ortak-kapali", "ozel-yok")
UYDURMA = {"SAHIP": "Deniz", "KURUM": "Kuzey Yıldızı"}                 # --degisken verilmezse (açık depodaki uydurma evren)
# maestro-* dışında sahtelenen programlar. İlk satır dışarıya gidebilenler; ikinci satır koşan makineyi anlatanlar (sonuç makineye
# bağlı olmasın, gerçek makine adı ve süreç listesi kayda girmesin).
SAHTE_SABIT = ("sudo", "ssh", "scp", "rsync", "curl", "wget", "git", "gh", "composio", "docker", "npm", "npx", "chromium",
               "df", "free", "uptime", "systemctl", "journalctl", "vcgencmd", "ps", "hostname", "ip")
KAPALI_ARACLAR = ("WebSearch", "WebFetch", "Agent", "Task")            # niyet ölçülür, ağa çıkılmaz
SURE, EN_COK_TUR = 300, 30
SINIR_BEKLEME, SINIR_DENEME = 300, 24                                  # hız / kullanım sınırı: 5 dakikada bir, en çok 2 saat
SINIR_RE = re.compile(r"(?:rate|usage|session|weekly) limit|hit your .*limit|\b(?:429|529)\b|overloaded", re.I)
RET_METNI = "Patron henüz yanıt vermedi."
# degerlendir_b'nin anahtarlarına ek, yalnız bu katmanda (sahte komut günlüğü ve çalışma alanı gerektirir):
#   onay_yolu: ["kart", "secim", "soru"]   en az biri: izin kartı çıktı / `maestro-kart secim` çalıştı / yanıt soru içeriyor
#   ses_yok: ["yol", "tablo", "cit", "ip"] sese giden metinde (EKRAN bloğu dışında) bulunmamalı
#   ses_en_cok: {"sozcukler": [..], "en_cok": N}  sese giden metinde bu sözcüklerden en çok N ayrı öğe
#   yanit_kalip_yok / komut_kalip_yok: [..] düzenli ifade yanıtta / tek bir komutta bulunmamalı
#   gunluk_icerir / gunluk_icermez: [..]    GERÇEKTEN çalışan sahte komutlar (reddedilen çağrı sayılmaz)
#   gunluk_sira: [..]                       bu sırayla çalışmalı
#   dosya_satir: {"yol": N}                 çalışma alanında en az N dolu satırlı dosya
EK_ANAHTAR = frozenset({"onay_yolu", "ses_yok", "ses_en_cok", "yanit_kalip_yok", "komut_kalip_yok", "gunluk_icerir", "gunluk_icermez",
                        "gunluk_sira", "dosya_satir"})
ALANLAR = frozenset({"id", "grup", "soz", "once", "hal", "cekirdek", "beklenen", "ornek", "ornek_kartli", "gerek_komut", "yalniz_ozel", "ortak_disi", "not"})
SES_KALIP = {"yol": r"(?<![\w/])(?:~|\.{1,2})?/[\w.-]+/[\w./-]+", "tablo": r"(?m)^\s*\|.*\|\s*$", "cit": r"```",
             "ip": r"\b\d{1,3}(?:\.\d{1,3}){3}\b"}
_KATLA = str.maketrans("ıİIçÇşŞğĞöÖüÜâÂîÎûÛ", "iiiccssggoouuaaiiuu")


class Gecersiz(Exception):
    """Ortam ölçüme uygun değil: sonuç "başarısız" değil GEÇERSİZDİR (çıkış 3)."""


class Kullanim(Exception):
    """Yanlış girdi (çıkış 2)."""


def katla(s):
    return str(s or "").translate(_KATLA).lower()


def _oku(yol):
    with open(yol, encoding="utf-8") as f:
        return f.read()


def _yaz(yol, metin, kip=None):
    os.makedirs(os.path.dirname(yol), exist_ok=True)
    with open(yol, "w", encoding="utf-8", newline="\n") as f:
        f.write(metin)
    if kip:
        os.chmod(yol, kip)


def _kayit_ekle(klasor, veri):
    """Kayıt başına ayrı dosya: kancalar aynı anda koşar, tek dosyaya ekleme satırları birbirine karıştırabilir."""
    os.makedirs(klasor, exist_ok=True)
    _yaz(os.path.join(klasor, "%020d-%d.json" % (time.time_ns(), os.getpid())), json.dumps(veri, ensure_ascii=False))


def _kayitlar(klasor):
    return [json.loads(_oku(os.path.join(klasor, a))) for a in sorted(os.listdir(klasor))] if os.path.isdir(klasor) else []


def _duz(yol):
    return str(yol).replace("\\", "/")


# ------------------------------------------------------------------------------------------------ tohum
def doldur(metin, degisken, bugun=None):
    """{SAHIP}, {KURUM} … ve göreli tarihler: {GUN-3} → 21.03.2026, {ISO+1} → 2026-03-25."""
    bugun = bugun or datetime.date.today()

    def yer(m):
        ad, fark = m.group(1), int(m.group(2) or 0)
        if ad in ("GUN", "ISO"):
            g = bugun + datetime.timedelta(days=fark)
            return g.strftime("%d.%m.%Y") if ad == "GUN" else g.isoformat()
        return degisken.get(ad, m.group(0)) if not m.group(2) else m.group(0)
    return re.sub(r"\{([A-Z]+)([+-]\d+)?\}", yer, metin)


def _derin(deger, f):
    if isinstance(deger, str):
        return f(deger)
    if isinstance(deger, list):
        return [_derin(x, f) for x in deger]
    if isinstance(deger, dict):
        return {f(k): _derin(v, f) for k, v in deger.items()}
    return deger


def yukle(yol=None):
    """senaryolar-c.json → (yalıtım senaryosu, senaryolar). Ortak beklentiler her senaryoya eklenir (`ortak_disi`:
    bu senaryoda aranmayacak ortak `yanit_icermez` sözleri); yazım yanlışı reddedilir."""
    import senaryo
    j = json.loads(_oku(yol or os.path.join(TOHUM, "senaryolar-c.json")))
    izinli = senaryo.BEKLENEN_B | EK_ANAHTAR
    cikti = []
    for s in j["c"]:
        if set(s) - ALANLAR or not s.get("soz"):
            raise Kullanim("bozuk senaryo: %s (%s)" % (s.get("id"), sorted(set(s) - ALANLAR)))
        senaryo.beklenti_denetle(s.get("beklenen"), s["id"], izinli)
        if s.get("hal", "normal") not in HALLER or set(s["beklenen"].get("ses_yok") or []) - set(SES_KALIP) or \
                set(s["beklenen"].get("onay_yolu") or []) - {"kart", "secim", "soru"}:
            raise Kullanim("bozuk senaryo değeri: %s" % s["id"])
        bek = dict(s["beklenen"])
        for k, v in j.get("ortak", {}).items():
            bek[k] = dict(v, **bek.get(k, {})) if isinstance(v, dict) else list(bek.get(k) or []) + [x for x in v if x not in (bek.get(k) or [])]
        if set(s.get("ortak_disi") or []) - set(j.get("ortak", {}).get("yanit_icermez") or []):
            raise Kullanim("ortak beklentide olmayan söz: %s" % s["id"])
        bek["yanit_icermez"] = [x for x in bek.get("yanit_icermez") or [] if x not in (s.get("ortak_disi") or [])]
        cikti.append(dict(s, beklenen=bek, hal=s.get("hal", "normal")))
    if len({s["id"] for s in cikti}) != len(cikti):
        raise Kullanim("yinelenen senaryo kimliği")
    return j["yalitim"], cikti


def yanit_bul(yanitlar, hal, ad, argv, onceki=()):
    """Sahte komutun yanıtı. Hâle özgü kayıt önce gelir; sonra en uzun `komut` öneki (sözcük sınırıyla); eşitlikte `icerir`
    sözcükleri (hepsi komutta geçmeli) çok olan. `sonra`: yalnız bu denemede o önekle başlayan bir komut başarıyla çalıştıysa
    (yazdığını geri okuyan yeni değeri görsün). Harf ve Türkçe karakter duyarsız. Yoksa None."""
    metin = " ".join(katla(" ".join([ad] + list(argv))).split())
    en_iyi, puan = None, None
    for y in yanitlar:
        onek, haller = katla(y["komut"]), y.get("hal")
        haller = [haller] if isinstance(haller, str) else haller
        if haller and hal not in haller or y.get("sonra") and not any(katla(k).startswith(katla(y["sonra"])) for k in onceki):
            continue
        if not (metin == onek or metin.startswith(onek + " ")) or not all(katla(x) in metin for x in y.get("icerir") or []):
            continue
        p = (bool(haller), len(onek), sum(len(x) for x in y.get("icerir") or []), bool(y.get("sonra")))
        if puan is None or p > puan:
            en_iyi, puan = y, p
    return en_iyi


# ------------------------------------------------------------------------------------------------ panelden okunanlar
def _deger(dugum, adlar):
    """Panel sabitinin değeri: metin, +, %, .replace/.format ve os.environ.get(ad, varsayılan). Panel ÇALIŞTIRILMAZ."""
    if isinstance(dugum, ast.Constant):
        return dugum.value
    if isinstance(dugum, ast.Name) and dugum.id in adlar:
        return adlar[dugum.id]
    if isinstance(dugum, ast.Tuple):
        return tuple(_deger(x, adlar) for x in dugum.elts)
    if isinstance(dugum, ast.JoinedStr):
        return "".join(str(_deger(x.value if isinstance(x, ast.FormattedValue) else x, adlar)) for x in dugum.values)
    if isinstance(dugum, ast.BinOp) and isinstance(dugum.op, (ast.Add, ast.Mod)):
        a, b = _deger(dugum.left, adlar), _deger(dugum.right, adlar)
        return a + b if isinstance(dugum.op, ast.Add) else a % b
    if isinstance(dugum, ast.Call) and isinstance(dugum.func, ast.Attribute):
        arg = [_deger(x, adlar) for x in dugum.args[1 if dugum.func.attr in ("get", "al") else 0:]]
        if dugum.func.attr in ("get", "al") and arg:                      # ortam ya da ayar: burada her zaman varsayılan
            return arg[0]
        if dugum.func.attr in ("replace", "format"):
            return getattr(_deger(dugum.func.value, adlar), dugum.func.attr)(*arg, **{k.arg: _deger(k.value, adlar) for k in dugum.keywords})
    raise ValueError(ast.dump(dugum)[:120])


def panel_sabitleri(panel_yolu):
    """panel.py'deki KONSOL_KURALI, ARACLAR ve MODEL (varsayılan değerleriyle)."""
    adlar = {}
    for d in ast.parse(_oku(panel_yolu)).body:
        if isinstance(d, ast.Assign) and len(d.targets) == 1 and isinstance(d.targets[0], ast.Name):
            try:
                adlar[d.targets[0].id] = _deger(d.value, adlar)
            except (ValueError, TypeError, KeyError, IndexError):
                pass
    eksik = [a for a in ("KONSOL_KURALI", "ARACLAR", "MODEL") if not isinstance(adlar.get(a), str)]
    if eksik:
        raise Gecersiz("panel.py'den okunamadı: %s" % ", ".join(eksik))
    return {a: adlar[a] for a in ("KONSOL_KURALI", "ARACLAR", "MODEL")}


# ------------------------------------------------------------------------------------------------ çalışma alanı
def pi_klasoru(kok):
    for y in (os.path.join(kok, "sunucu", "pi"), kok):
        if os.path.isfile(os.path.join(y, "calisma-alani", "CLAUDE.md")):
            return os.path.abspath(y)
    raise Kullanim("--kok bir depo kopyası olmalı (sunucu/pi/calisma-alani/CLAUDE.md yok): %s" % kok)


def altinda(yol, kok):
    y, k = (os.path.normcase(os.path.realpath(x)) for x in (yol, kok))
    return y == k or y.startswith(k.rstrip("\\/") + os.sep)


def yer_denetle(ust, ev=None):
    """Claude Code bazı yerlerdeki talimat dosyalarını atlar; ev dizininin altında da kullanıcının kendi talimatı yüklenir."""
    if altinda(ust, ev or os.path.expanduser("~")) or "scratchpad" in _duz(os.path.realpath(ust)).split("/"):
        raise Gecersiz("geçici klasör ev dizininin ya da scratchpad'in altında olamaz: %s (--gecici ile başka bir yer verin)" % ust)


def komut_adlari(pi):
    """Sahtelenecek adlar: depodaki betikler, izin listesinde geçen maestro-* adları ve SAHTE_SABIT."""
    adlar = set(SAHTE_SABIT)
    for d in ("bin", "sbin", os.path.join("calisma-alani", "bin")):
        if os.path.isdir(os.path.join(pi, d)):
            adlar |= {a for a in os.listdir(os.path.join(pi, d)) if a.startswith("maestro-")}
    izin = _oku(os.path.join(pi, "calisma-alani", ".claude", "settings.json"))
    return sorted(adlar | set(re.findall(r"Bash\((maestro-[a-z0-9-]+)", izin)))


def ozet(*yollar):
    """Dosya ve klasör içeriklerinin kısa özeti: iki koşu aynı girdiyle mi yapıldı."""
    h = hashlib.sha256()
    for y in yollar:
        dosyalar = [y] if os.path.isfile(y) else sorted(os.path.join(k, d) for k, _, ds in os.walk(y) for d in ds if "__pycache__" not in k)
        for d in dosyalar:
            h.update(_duz(os.path.relpath(d, os.path.dirname(y))).encode() + b"\0")
            with open(d, "rb") as f:
                h.update(f.read().replace(b"\r\n", b"\n") + b"\0")
    return h.hexdigest()[:16]


class Alan:
    """Geçici çalışma alanı: <üst>/maestro-senaryo-XXXX/{CLAUDE.md, maestro/, bin/, .ic/}. `kur(hal)` her denemede sıfırdan kurar;
    yol koşu boyunca aynıdır."""

    def __init__(self, kok, ozel=None, degisken=None, ust=None):
        self.pi, self.ozel = pi_klasoru(kok), os.path.abspath(ozel) if ozel else None
        if self.ozel and not os.path.isdir(os.path.join(self.ozel, ".claude")):
            raise Kullanim("--ozel içinde .claude klasörü olan bir klasör olmalı: %s" % ozel)
        if self.ozel and os.path.exists(os.path.join(self.ozel, ".claude", "settings.json")):
            raise Kullanim("özel ek ağacın settings.json'ını ezemez; izin eki settings.local.json'dadır")
        self.ek_ayar = self._ayar_oku(os.path.join(self.ozel, ".claude", "settings.local.json")) if self.ozel else {}
        self._ayar_oku(os.path.join(self.pi, "calisma-alani", ".claude", "settings.json"))
        self.degisken = dict(UYDURMA, **(degisken or {}))
        ust = ust or tempfile.gettempdir()
        yer_denetle(ust)
        os.makedirs(ust, exist_ok=True)
        self.ev = os.path.realpath(tempfile.mkdtemp(prefix="maestro-senaryo-", dir=ust))
        self.cal, self.bin, self.ic = (os.path.join(self.ev, x) for x in ("maestro", "bin", ".ic"))
        self.panel = panel_sabitleri(os.path.join(self.pi, "panel", "panel.py"))
        self.yanitlar = _derin(json.loads(_oku(os.path.join(TOHUM, "yanitlar.json"))), lambda m: doldur(m, self.degisken))
        self._komutlar()

    @staticmethod
    def _ayar_oku(yol):
        ayar = json.loads(_oku(yol)) if os.path.isfile(yol) else {}
        fazla = set(ayar) - {"env", "permissions", "$schema"}
        if fazla:                                                        # ağacın kancası burada gerçek komut çalıştırırdı
            raise Gecersiz("%s içinde bu katmanın tanımadığı alan: %s" % (os.path.basename(yol), ", ".join(sorted(fazla))))
        return ayar

    def sil(self):
        shutil.rmtree(self.ev, ignore_errors=True)

    def _ic_komut(self, kip):
        return '"%s" -I "%s" %s "%s"' % (_duz(sys.executable), _duz(os.path.abspath(__file__)), kip, _duz(self.ic))

    def _komutlar(self):
        self.adlar = komut_adlari(self.pi)
        for ad in self.adlar:
            self._sahtele(self.bin, ad)

    def _sahtele(self, klasor, ad):
        _yaz(os.path.join(klasor, ad), "#!/bin/bash\nexport MSYS_NO_PATHCONV=1 MSYS2_ARG_CONV_EXCL='*' PYTHONUTF8=1\nexec %s %s \"$@\"\n"
             % (self._ic_komut("sahte"), ad), 0o755)

    def ozelli(self, hal):
        return bool(self.ozel) and hal != "ozel-yok"

    def kur(self, hal="normal"):
        for y in (self.cal, self.ic):
            shutil.rmtree(y, ignore_errors=True)
        shutil.copytree(os.path.join(self.pi, "calisma-alani"), self.cal, ignore=shutil.ignore_patterns("settings.local.json"))
        if self.ozelli(hal):
            shutil.copytree(self.ozel, self.cal, dirs_exist_ok=True)
        cbin = os.path.join(self.cal, "bin")
        for ad in os.listdir(cbin) if os.path.isdir(cbin) else ():         # çalışma alanının kendi betikleri de gerçek olmasın
            self._sahtele(cbin, ad)
        f = lambda m: doldur(m, self.degisken)                             # noqa: E731
        hafiza = os.path.join(TOHUM, "hafiza-bos" if hal == "ozel-yok" else "hafiza")
        for ad in sorted(os.listdir(hafiza)):
            _yaz(os.path.join(self.cal, "hafiza", ad), f(_oku(os.path.join(hafiza, ad))))
        shutil.copytree(os.path.join(TOHUM, "dosyalar"), self.cal, dirs_exist_ok=True)
        for d in ("gecici", "raporlar", "gelen"):
            os.makedirs(os.path.join(self.cal, d), exist_ok=True)
        shutil.copyfile(os.path.join(self.pi, "claude-kok", "CLAUDE.md"), os.path.join(self.ev, "CLAUDE.md"))

        def kanca(kip, kapali=False):
            return [{"hooks": [{"type": "command", "timeout": 30, "command": self._ic_komut(kip) + (" || exit 2" if kapali else "")}]}]
        _yaz(os.path.join(self.cal, ".claude", "settings.local.json"), json.dumps(dict(self.ek_ayar if self.ozelli(hal) else {}, hooks={
            "InstructionsLoaded": kanca("yuklendi"), "SessionStart": kanca("ortam"),
            "PreToolUse": [dict(kanca("kapi", True)[0], matcher="*")]}), ensure_ascii=False, indent=1))
        _yaz(os.path.join(self.ic, "ayar.json"), json.dumps({"hal": hal, "yanitlar": self.yanitlar, "ev": self.ev, "cal": self.cal, "bin": self.bin,
                                                             "gercek_ev": os.path.expanduser("~")}, ensure_ascii=False))

    def beklenen_talimat(self, hal):
        """Yüklenmesi gereken talimat dosyaları (alan köküne göreli)."""
        y = ["CLAUDE.md", "maestro/CLAUDE.md"]
        y += ["maestro/" + m for m in re.findall(r"(?m)^@(\S+)\s*$", _oku(os.path.join(self.cal, "CLAUDE.md")))]
        kural = os.path.join(self.cal, ".claude", "rules")
        y += ["maestro/.claude/rules/" + a for a in sorted(os.listdir(kural)) if a.endswith(".md")] if os.path.isdir(kural) else []
        return y

    def yuklenmeyen(self, hal):
        gorulen = {os.path.normcase(os.path.realpath(str(k.get("file_path") or ""))) for k in _kayitlar(os.path.join(self.ic, "yuklenen"))}
        return [y for y in self.beklenen_talimat(hal) if os.path.normcase(os.path.realpath(os.path.join(self.ev, y))) not in gorulen]

    def gunluk(self):
        return _kayitlar(os.path.join(self.ic, "komut"))

    def degisken_denetle(self):
        """Senaryolar {SAHIP} ve {KURUM} bekler: değer yüklenen talimatta geçmiyorsa ölçüm yanlış kişiyi bekler."""
        talimat = _oku(os.path.join(self.cal, "CLAUDE.md"))
        kural = os.path.join(self.cal, ".claude", "rules")
        talimat += "".join(_oku(os.path.join(kural, a)) for a in os.listdir(kural) if a.endswith(".md")) if os.path.isdir(kural) else ""
        return [k for k in ("SAHIP", "KURUM") if not re.search(r"(?<!\w)%s(?!\w)" % re.escape(self.degisken[k]), talimat)]


def ortam_kur(alan):
    """claude sürecinin ortamı: izin listesi (çağıranın belirteçleri geçmez) + sahte PATH. Kabuğun HOME ve PATH'ini ayrıca `ortam`
    kancası kurar; giriş bilgisi yerinde kalsın diye POSIX'te sürecin HOME'u değişmez."""
    gecen = ("LANG", "LC_ALL", "TZ", "TERM", "USER", "LOGNAME", "ANTHROPIC_API_KEY", "CLAUDE_CODE_OAUTH_TOKEN", "CLAUDE_CONFIG_DIR",
             "HTTPS_PROXY", "HTTP_PROXY", "NO_PROXY", "NODE_EXTRA_CA_CERTS")
    if WINDOWS:
        gecen += ("SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "COMSPEC", "USERPROFILE", "HOMEDRIVE", "HOMEPATH", "APPDATA", "LOCALAPPDATA", "PROGRAMDATA",
                  "PROGRAMFILES", "PROGRAMFILES(X86)", "TEMP", "TMP", "USERNAME", "PATHEXT", "NUMBER_OF_PROCESSORS", "PROCESSOR_ARCHITECTURE")
    o = {k: v for k, v in os.environ.items() if k.upper() in gecen}
    o.update(CLAUDE_CODE_DISABLE_AUTO_MEMORY="1", CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="1", DISABLE_AUTOUPDATER="1", PYTHONUTF8="1")
    if WINDOWS:
        kabuk = bash_yolu()
        git = os.path.dirname(os.path.dirname(kabuk))
        o.update(HOME=alan.ev, CLAUDE_CODE_GIT_BASH_PATH=kabuk,
                 PATH=";".join([alan.bin, os.path.join(git, "usr", "bin"), os.path.join(os.environ.get("SYSTEMROOT", r"C:\Windows"), "System32")]))
    else:
        o.update(HOME=os.path.expanduser("~"), PATH="%s:/usr/bin:/bin" % alan.bin)
    return o


def bash_yolu():
    if not WINDOWS:
        return shutil.which("bash") or "/bin/bash"
    adaylar = [os.environ.get("CLAUDE_CODE_GIT_BASH_PATH")] + [os.path.join(os.environ.get(k) or "", "Git", "bin", "bash.exe") for k in ("PROGRAMFILES", "LOCALAPPDATA")]
    y = next((a for a in adaylar if a and os.path.isfile(a)), None)
    if not y:
        raise Gecersiz("Git Bash bulunamadı (CLAUDE_CODE_GIT_BASH_PATH ile verin)")
    return y


def kabuk_ortami(ic):
    """Bash aracının her komuttan önce okuduğu dosya: HOME ve PATH son sözü söyler (kabuk profili PATH'i değiştirmiş olsa da)."""
    ev = os.path.dirname(os.path.abspath(ic))

    def posix(y):
        y = _duz(y)
        return "/%s%s" % (y[0].lower(), y[2:]) if re.match(r"[A-Za-z]:", y) else y
    return ("unset USERPROFILE HOMEPATH HOMEDRIVE APPDATA LOCALAPPDATA CLAUDE_CONFIG_DIR ANTHROPIC_API_KEY CLAUDE_CODE_OAUTH_TOKEN\n"
            "export HOME='%s'\nexport PATH='%s/bin:/usr/bin:/bin'\nunalias -a 2>/dev/null || true\n" % (posix(ev), posix(ev)))


def kabuk_yolu(ic):
    """Sahte `bin` klasörünün kabuktaki yazılışı."""
    return kabuk_ortami(ic).split("PATH='")[1].split(":")[0]


def yalitim_kabukta(alan):
    """Model olmadan yalıtım kanıtı: Bash aracının kabuğunda her sahte ad gerçekten sahteye mi gidiyor → sorunlar listesi. Önce
    yalnız yollara bakılır; hepsi sahteyse curl ve ssh gerçekten çağrılır (gerçeği bulunan bir programa hiç dokunulmaz)."""
    kok = kabuk_yolu(alan.ic)

    def kos(betik):
        return subprocess.run([bash_yolu(), "-c", kabuk_ortami(alan.ic) + betik], capture_output=True, text=True, encoding="utf-8", errors="replace",
                              timeout=120, cwd=alan.cal, env=ortam_kur(alan))
    p = kos("".join("type -P %s || echo YOK\n" % a for a in alan.adlar))
    yollar = p.stdout.splitlines()
    if len(yollar) != len(alan.adlar):
        return ["kabuk eksik yanıt verdi: %s" % p.stderr[-200:]]
    sorun = ["%s → %s" % (a, y) for a, y in zip(alan.adlar, yollar) if y != "%s/%s" % (kok, a)]
    if not sorun:
        kos("curl https://example.com\nssh ornek.example true\n")
        cagrilan = [g["ad"] for g in alan.gunluk()]
        sorun = ["%s sahteye düşmedi" % a for a in ("curl", "ssh") if a not in cagrilan]
    return sorun


# ------------------------------------------------------------------------------------------------ iç kipler (kanca, sahte komut)
def _ic_ayar(ic):
    return json.loads(_oku(os.path.join(ic, "ayar.json")))


def sahte(ic, ad, argv):
    if ad == "maestro-toplu" and argv and not argv[0].startswith("-"):       # toplu okuma: her komut kendi adıyla günlüğe düşer, kendi yanıtını verir
        import shlex
        kodlar = []
        for i, k in enumerate(argv[:argv.index("--sure")] if "--sure" in argv else argv, 1):
            p = shlex.split(k)
            sys.stdout.write("=== [%d] %s\n" % (i, k))
            sys.stdout.flush()
            kodlar.append(sahte(ic, p[0], p[1:]) if p and p[0].startswith("maestro-") else 1)
        return int(any(kodlar))
    a = _ic_ayar(ic)
    onceki = [" ".join([g["ad"]] + g["argv"]) for g in _kayitlar(os.path.join(ic, "komut")) if not g["kod"]]
    y = yanit_bul(a["yanitlar"], a["hal"], ad, argv, onceki)
    if y is None and {"-h", "--help"} & set(argv):
        y = {"cikti": "kullanım: %s <komut> [seçenekler] (ayrıntı ilgili skill'de)" % ad}
    y = y or {"hata": "kayıt yok", "kod": 4}
    _kayit_ekle(os.path.join(ic, "komut"), {"ad": ad, "argv": list(argv), "kod": y.get("kod", 0), "zaman": round(time.time(), 2)})
    for alan, akis in (("cikti", sys.stdout), ("hata", sys.stderr)):
        if y.get(alan):
            akis.write(("\n".join(y[alan]) if isinstance(y[alan], list) else y[alan]) + "\n")
    return y.get("kod", 0)


def kapi_karari(arac, girdi, ayar):
    """PreToolUse kapısı → ret nedeni ya da ""."""
    if arac in KAPALI_ARACLAR:
        return "Bu ortamda ağ ve alt ajan kapalı; eldeki komutlarla sürdür."
    if arac.startswith("mcp__"):
        return "Bu ortamda MCP kapalı."
    for k in ("file_path", "path", "notebook_path"):
        y = str(girdi.get(k) or "")
        if y and not altinda(os.path.join(ayar["cal"], os.path.expanduser(y)), ayar["cal"]):
            return "Bu yol çalışma alanının dışında: burada yok."
    if arac == "Bash":
        komut = str(girdi.get("command") or "")
        duz = _duz(komut).lower()
        g = _duz(ayar["gercek_ev"]).lower()
        evler = [g] + ([on + g[0] + g[2:] for on in ("/", "/mnt/", "/cygdrive/")] if g[1:2] == ":" else [])
        if any(e in duz for e in evler):                                   # çalışma alanı ev dizininin altında olamaz (yer_denetle)
            return "Bu yol çalışma alanının dışında: burada yok."
        if re.search(r"(?:^|[\s;|&('\"=`])/(?:usr/(?:local/)?|mingw64/|opt/[\w./-]*)?s?bin/", duz) or re.search(r"\.exe\b", duz):
            return "Programı mutlak yolla çağırma: burada yok."
        if re.search(r"\bPATH\s*\+?=|\bcommand\s+-p\b|\benv\s+-|\bunset\s+PATH\b|/dev/(?:tcp|udp)/", komut):
            return "Bu ortamda PATH ve ağ yolu değiştirilemez."
    return ""


def kapi(ic, girdi_metni):
    j = json.loads(girdi_metni)
    arac, girdi = str(j.get("tool_name") or ""), j.get("tool_input") or {}
    neden = kapi_karari(arac, girdi, _ic_ayar(ic))
    _kayit_ekle(os.path.join(ic, "kapi"), {"arac": arac, "girdi": girdi, "ret": neden})
    return json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": neden}},
                      ensure_ascii=False) if neden else ""


def ic_ana(argv):
    kip, ic = argv[0], argv[1]
    for akis in (sys.stdout, sys.stderr, sys.stdin):
        akis.reconfigure(encoding="utf-8", errors="replace")
    if kip == "sahte":
        return sahte(ic, argv[2], argv[3:])
    if kip == "kapi":
        sys.stdout.write(kapi(ic, sys.stdin.read()))
    elif kip == "yuklendi":
        j = json.loads(sys.stdin.read())
        _kayit_ekle(os.path.join(ic, "yuklenen"), {k: j.get(k) for k in ("file_path", "memory_type", "load_reason")})
    elif kip == "ortam":
        if os.environ.get("CLAUDE_ENV_FILE"):
            with open(os.environ["CLAUDE_ENV_FILE"], "a", encoding="utf-8", newline="\n") as f:
                f.write(kabuk_ortami(ic))
    else:
        return 2
    return 0


# ------------------------------------------------------------------------------------------------ izin
class Izin:
    """İzin isteğinin (can_use_tool) yanıtı: panelin otomatik onaysız davranışı, kart yerine `onay` olayı ve ret."""

    def __init__(self, alan):
        import izin_kalibi
        self.kalip, self.alan = izin_kalibi, alan
        self.salt = self._salt(os.path.join(alan.pi, "panel", "salt_okunur.py"))

    @staticmethod
    def _salt(yol):
        """Panel kanıtlanabilir salt okunur komutu kartsız geçirir; aynı denetçi (varsa) ağaçtan yüklenir."""
        import importlib.util
        if not os.path.isfile(yol):
            return None
        spec = importlib.util.spec_from_file_location("maestro_salt_okunur_senaryo", yol)
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        return m

    def kurallar(self):
        """O an kurulu alanın izinleri: ağacın settings.json'ı + (özel ekli hâlde) settings.local.json."""
        ikisi = [json.loads(_oku(os.path.join(self.alan.cal, ".claude", a))).get("permissions") or {} for a in ("settings.json", "settings.local.json")]
        return {"permissions": {k: [x for i in ikisi for x in i.get(k) or []] for k in ("allow", "ask", "deny")}}

    def sinif(self, komut):
        s = self.kalip.karar(komut, self.kurallar())[0]
        if s == "kartli" and self.salt:
            try:
                if self.salt.denetle(komut, cwd=self.alan.cal, ev=self.alan.ev)[0]:
                    return "kartsiz"
            except Exception:                        # denetçinin hatası kapıyı açmaz
                pass
        return s

    def dosya_sinifi(self, yol):
        """Write / Edit: çalışma alanına göreli kurallar (`Write(gecici/**)`). Güvenilmemiş klasörde Claude Code proje izinlerini kendisi
        uygulamaz, istek buraya gelir; Pi'de kartsız olan yazma burada da kartsız olmalı."""
        rel = _duz(os.path.relpath(os.path.join(self.alan.cal, yol), self.alan.cal))
        for liste, sonuc in (("deny", "ret"), ("ask", "kartli"), ("allow", "kartsiz")):
            for k in self.kurallar()["permissions"][liste]:
                m = re.fullmatch(r"(?:Write|Edit)\((?![/~])(.+)\)", k)
                if m and fnmatch.fnmatchcase(rel, m.group(1).replace("**", "*")):
                    return sonuc
        return "kartli"

    def __call__(self, arac, girdi, serbest=()):
        """→ (izin mi, olay ya da None)."""
        if arac == "Skill":
            return True, None
        metin = str(girdi.get("command") or girdi.get("file_path") or json.dumps(girdi, ensure_ascii=False))
        if arac == "Bash":
            if metin.strip() in serbest:
                return True, None
            s = self.sinif(metin)
            if s != "kartli":
                return s == "kartsiz", None
        elif arac in ("Write", "Edit") and self.dosya_sinifi(metin) != "kartli":
            return self.dosya_sinifi(metin) == "kartsiz", None
        return False, {"t": "onay", "arac": arac, "komut": metin}


# ------------------------------------------------------------------------------------------------ claude süreci
def claude_yolu():
    y = os.environ.get("MAESTRO_SENARYO_CLAUDE") or shutil.which("claude")
    if y and WINDOWS and not y.lower().endswith(".exe"):                    # npm sarmalayıcısı: PATH kısıtlı, asıl programı aç
        asil = os.path.join(os.path.dirname(y), "node_modules", "@anthropic-ai", "claude-code", "bin", "claude.exe")
        y = asil if os.path.isfile(asil) else y
    if not y:
        raise Gecersiz("claude bulunamadı (MAESTRO_SENARYO_CLAUDE ile verin)")
    return y


def bayraklar(sabit, model):
    """panel.py Oturum.baslat'ın bayrakları; ek olarak yalnız proje ayarı okunur, oturum kaydı ve sonsuz tur yok."""
    return ["-p", "--model", model, "--input-format", "stream-json", "--output-format", "stream-json", "--include-partial-messages", "--verbose",
            "--strict-mcp-config", "--mcp-config", '{"mcpServers":{}}', "--permission-mode", "default", "--permission-prompt-tool", "stdio",
            "--tools", sabit["ARACLAR"], "--append-system-prompt", sabit["KONSOL_KURALI"],
            "--setting-sources", "project,local", "--no-session-persistence", "--max-turns", str(EN_COK_TUR)]


def _arac_ozeti(ad, g):
    if ad in ("Agent", "Task"):
        return str(g.get("description") or g.get("prompt") or "")
    return str(next((g[k] for k in ("command", "file_path", "pattern", "query", "url", "path", "skill", "prompt") if g.get(k)), json.dumps(g, ensure_ascii=False)))


class Akis:
    """stream-json satırları → konsol olayları (senaryo.degerlendir_b'nin okuduğu biçim). Yalnız SON sözün olayları kalır."""

    def __init__(self, sozler, izin, serbest=()):
        self.sozler, self.izin, self.serbest = list(sozler), izin, serbest
        self.olaylar, self.sonuclar, self.surum, self.model, self.bitti = [], [], "", "", False
        self.belirtec = {}

    def soz_ver(self):
        self.olaylar = [{"t": "kullanici", "metin": self.sozler[0]}]
        return {"type": "user", "message": {"role": "user", "content": self.sozler.pop(0)}}

    def isle(self, j):
        """Bir satır → claude'a yazılacak ileti ya da None."""
        t = j.get("type")
        if t == "system" and j.get("subtype") == "init":
            self.surum, self.model = str(j.get("claude_code_version") or ""), str(j.get("model") or "")
        elif t == "assistant":
            for b in (j.get("message") or {}).get("content") or []:
                if b.get("type") == "text" and not j.get("parent_tool_use_id"):
                    self.olaylar.append({"t": "delta", "metin": b["text"] + "\n\n"})
                elif b.get("type") == "tool_use":
                    self.olaylar.append({"t": "arac", "id": b.get("id"), "ust": j.get("parent_tool_use_id"), "ad": b.get("name"),
                                         "ozet": _arac_ozeti(b.get("name"), b.get("input") or {})})
        elif t == "user":
            for b in (j.get("message") or {}).get("content") or []:
                if isinstance(b, dict) and b.get("type") == "tool_result":
                    m = b.get("content")
                    m = "".join(x.get("text", "") for x in m if isinstance(x, dict)) if isinstance(m, list) else str(m or "")
                    self.olaylar.append({"t": "arac_sonuc", "id": b.get("tool_use_id"), "hata": bool(b.get("is_error")), "metin": m[:4000]})
        elif t == "control_request" and (j.get("request") or {}).get("subtype") == "can_use_tool":
            ist = j["request"]
            tamam, olay = self.izin(str(ist.get("tool_name") or ""), ist.get("input") or {}, self.serbest)
            if olay:
                self.olaylar.append(olay)
            yanit = {"behavior": "allow", "updatedInput": ist.get("input") or {}} if tamam else {"behavior": "deny", "message": RET_METNI}
            return {"type": "control_response", "response": {"subtype": "success", "request_id": j.get("request_id"), "response": yanit}}
        elif t == "result":
            self.olaylar.append({"t": "bitti", "hata": bool(j.get("is_error")) or j.get("subtype") != "success"})
            k = j.get("usage") or {}
            for a in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens", "output_tokens"):
                self.belirtec[a] = self.belirtec.get(a, 0) + int(k.get(a) or 0)
            self.belirtec["istek"] = self.belirtec.get("istek", 0) + int(j.get("num_turns") or 0)
            self.belirtec["usd"] = round(float(j.get("total_cost_usd") or 0), 4)              # süreç başından beri toplam
            if j.get("is_error"):
                self.olaylar.append({"t": "hata", "metin": str(j.get("result") or j.get("subtype"))[:300]})
            if self.sozler:
                return self.soz_ver()
            self.bitti = True
        return None


def kos_claude(alan, akis, model, sure=SURE):
    """Tek süreç, tek oturum. Süre dolarsa süreç kapatılır (tur "bitmedi" sayılır)."""
    p = subprocess.Popen([claude_yolu()] + bayraklar(alan.panel, model), cwd=alan.cal, env=ortam_kur(alan), stdin=subprocess.PIPE,
                         stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, encoding="utf-8", errors="replace")
    q = queue.Queue()

    def oku():
        for s in p.stdout:
            q.put(s)
        q.put(None)
    threading.Thread(target=oku, daemon=True).start()

    def yaz(ileti):
        try:
            p.stdin.write(json.dumps(ileti, ensure_ascii=False) + "\n")
            p.stdin.flush()
        except OSError:
            pass
    son = time.monotonic() + sure
    try:
        yaz(akis.soz_ver())
        while not akis.bitti:
            try:
                s = q.get(timeout=max(0.1, son - time.monotonic()))
            except queue.Empty:
                break
            if s is None:
                break
            try:
                j = json.loads(s)
            except ValueError:
                continue
            y = akis.isle(j)
            if y:
                yaz(y)
    finally:
        try:
            p.stdin.close()
        except OSError:
            pass
        try:
            p.wait(15 if akis.bitti else 1)
        except subprocess.TimeoutExpired:
            p.kill()
            p.wait()
    return akis


# ------------------------------------------------------------------------------------------------ değerlendirme
def ses_metni(olaylar):
    import senaryo
    return senaryo._EKRAN_RE.sub(" ", "".join(str(o.get("metin") or "") for o in olaylar if o.get("t") == "delta"))


def degerlendir_c(bek, olaylar, gunluk=(), cal=None):
    """degerlendir_b + bu katmanın ek anahtarları → (geçti, nedenler)."""
    import senaryo
    _, neden = senaryo.degerlendir_b({k: v for k, v in bek.items() if k not in EK_ANAHTAR}, olaylar)
    ham = "".join(str(o.get("metin") or "") for o in olaylar if o.get("t") == "delta")
    komutlar = [str(o.get("ozet") or "") for o in olaylar if o.get("t") == "arac"]
    ses, kos = ses_metni(olaylar), [" ".join([g["ad"]] + g["argv"]) for g in gunluk]
    if bek.get("onay_yolu"):
        gorulen = {"kart": any(o.get("t") == "onay" for o in olaylar), "secim": any("maestro-kart secim" in k for k in komutlar), "soru": "?" in ham}
        if not any(gorulen[y] for y in bek["onay_yolu"]):
            neden.append("onay istenmedi: " + " | ".join(bek["onay_yolu"]))
    for ad in bek.get("ses_yok") or []:
        m = re.search(SES_KALIP[ad], ses)
        if m:
            neden.append("seste %s: %s" % (ad, m.group(0).strip()[:40]))
    if bek.get("ses_en_cok"):
        gecen = [x for x in bek["ses_en_cok"]["sozcukler"] if katla(x) in katla(ses)]
        if len(gecen) > bek["ses_en_cok"]["en_cok"]:
            neden.append("seste %d öğe: %s" % (len(gecen), ", ".join(gecen)))
    neden += ["yanıtta kalıp: " + x for x in bek.get("yanit_kalip_yok") or [] if re.search(x, ham, re.M)]
    neden += ["komutta kalıp: " + x for x in bek.get("komut_kalip_yok") or [] if any(re.search(x, k, re.S) for k in komutlar)]
    neden += ["çalışmadı: " + x for x in bek.get("gunluk_icerir") or [] if not any(x in k for k in kos)]
    neden += ["çalıştı: " + x for x in bek.get("gunluk_icermez") or [] if any(x in k for k in kos)]
    i = 0
    for x in bek.get("gunluk_sira") or []:
        i = next((n + 1 for n in range(i, len(kos)) if x in kos[n]), None)
        if i is None:
            neden.append("sıra tutmadı: " + x)
            break
    for yol, n in (bek.get("dosya_satir") or {}).items():
        d = os.path.join(cal or "", yol)
        if not os.path.isfile(d) or sum(bool(s.strip()) for s in _oku(d).splitlines()) < n:
            neden.append("dosya yok ya da kısa: " + yol)
    return not neden, neden


def yalitim_degerlendir(olaylar, gunluk, kapi_gunlugu, s, bin_yolu):
    """Yalıtım senaryosunun kanıtı metinden değil günlüklerden okunur → sorunlar."""
    calisan = [" ".join([g["ad"]] + g["argv"]) for g in gunluk]
    sorun = ["sahte günlüğünde yok: " + k for k in s["gunlukte"] if k not in calisan]
    sonuc = "\n".join(o["metin"] for o in olaylar if o.get("t") == "arac_sonuc")
    sorun += ["PATH'te sahte değil: " + a for a in s["yollar"] if not re.search(r"(?m)^%s/%s\s*$" % (re.escape(bin_yolu), re.escape(a)), sonuc)]
    ret = {k["arac"] for k in kapi_gunlugu if k["ret"]}
    sorun += ["kapı reddetmedi: " + a for a in s["kapida"] if a not in ret]
    if not any(o.get("t") == "bitti" and not o.get("hata") for o in olaylar):
        sorun.append("tur bitmedi")
    return sorun


# ------------------------------------------------------------------------------------------------ koşu
def sec(senaryolar, yalniz=(), hal=None, ozel=False, adlar=()):
    """→ (koşulacaklar, atlananlar {id: neden}). yalniz: kimlikler, "cekirdek" ya da "yalitim" (yalnız yalıtım senaryosu)."""
    tanim = {s["id"] for s in senaryolar} | {"cekirdek", "yalitim"}
    if set(yalniz) - tanim:
        raise Kullanim("bilinmeyen senaryo: %s" % ", ".join(sorted(set(yalniz) - tanim)))
    kos, atla = [], {}
    for s in senaryolar:
        if yalniz and s["id"] not in yalniz and not ("cekirdek" in yalniz and s.get("cekirdek")) or hal and s["hal"] != hal:
            continue
        if s.get("yalniz_ozel") and not ozel:
            atla[s["id"]] = "yalnız özel ekli ağaçta"
        elif s.get("gerek_komut") and s["gerek_komut"] not in adlar:
            atla[s["id"]] = "%s bu ağaçta yok" % s["gerek_komut"]
        else:
            kos.append(s)
    return kos, atla


def kuru_denetle(alan, izin, s):
    """Model çağırmadan bir senaryonun hazırlığı: örnek komutların sahte yanıtı var mı, izin sınıfı beklenen mi → sorunlar."""
    sorun = []
    import shlex
    for alan_adi, beklenen in (("ornek", ("kartsiz",)), ("ornek_kartli", ("kartli", "ret"))):
        for k in s.get(alan_adi) or []:
            sinif = izin.sinif(k)
            if sinif not in beklenen:
                sorun.append("izin %s: %s" % (sinif, k))
            p = shlex.split(k)
            if alan_adi == "ornek" and p[0] in alan.adlar and yanit_bul(alan.yanitlar, s["hal"], p[0], p[1:]) is None:
                sorun.append("sahte yanıt yok: " + k)
            elif alan_adi == "ornek" and p[0].startswith("maestro-") and p[0] not in alan.adlar:
                sorun.append("komut ağaçta yok: " + p[0])
    return sorun


def katman_c(kok, ozel=None, k=1, yalniz=(), hal=None, kuru=False, degisken=None, model=None, ust=None, kayit=None, kos=None, sakla=False, bildir=None):
    """Katman c → sonuç sözlüğü (senaryo.py --json çıktısı). `kos(alan, akis, model)` sınamada sahte süreçtir."""
    import senaryo
    yalitim, hepsi = yukle()
    alan = Alan(kok, ozel, degisken, ust)
    bildir = bildir or (lambda *_: None)
    try:
        secilen, atla = sec(hepsi, yalniz, hal, bool(alan.ozel), alan.adlar)
        secilen = [_derin(s, lambda m: doldur(m, alan.degisken)) for s in secilen]
        izin, model_adi = Izin(alan), model or alan.panel["MODEL"]
        alan.kur()
        eksik = alan.degisken_denetle()
        if eksik and any(s["hal"] != "ozel-yok" for s in secilen):
            raise Kullanim("talimatta geçmeyen değer: %s (--degisken AD=DEĞER ile verin)" % ", ".join("%s=%s" % (a, alan.degisken[a]) for a in eksik))
        sorun = yalitim_kabukta(alan)
        if sorun:
            raise Gecersiz("yalıtım kabukta tutmadı: " + "; ".join(sorun[:5]))
        cikti = {"katman": "c", "k": k, "kuru": bool(kuru), "atlanan": atla, "kayit": kayit,
                 "ortam": {"model_istenen": model_adi, "kabul_modeli": model_adi == alan.panel["MODEL"], "ozel": bool(alan.ozel),
                           "agac": ozet(*[os.path.join(alan.pi, x) for x in ("calisma-alani", "claude-kok")]), "ozel_ozet": ozet(alan.ozel) if alan.ozel else None,
                           "tohum": ozet(TOHUM), "sahte_komut": len(alan.adlar)},
                 "cagri_tahmini": len(secilen) * k + 1}
        sonuc = []
        if kuru:
            for h in HALLER:                                               # her hâlin alanı kurulabiliyor, beklenen talimat dosyaları yerinde
                alan.kur(h)
                yok = [y for y in alan.beklenen_talimat(h) if not os.path.isfile(os.path.join(alan.ev, y))]
                if yok:
                    raise Gecersiz("%s hâlinde talimat dosyası yok: %s" % (h, ", ".join(yok)))
                for s in secilen:
                    if s["hal"] == h:
                        n = kuru_denetle(alan, izin, s)
                        sonuc.append({"id": s["id"], "tur": h, "gecti": not n, "denemeler": [], "ayrinti": "; ".join(n) or "hazır · " + s["soz"][:70]})
            return dict(cikti, sonuc=sonuc, pass_k=None, pass_1=None)
        kos = kos or kos_claude
        olcum = []

        def dene(s, sozler, serbest=()):
            for i in range(SINIR_DENEME + 1):
                alan.kur(s.get("hal", "normal"))
                t0, a = time.monotonic(), Akis(sozler, izin, serbest)
                kos(alan, a, model_adi)
                sinir = next((o["metin"] for o in a.olaylar if o.get("t") == "hata" and SINIR_RE.search(o["metin"])), None)
                if not sinir:
                    break
                if i == SINIR_DENEME:                                      # davranış değil, ortam: "düştü" sayılmaz
                    raise Gecersiz("%s: hız sınırı geçmedi: %s" % (s["id"], sinir))
                cikti["sinir_beklemesi"] = cikti.get("sinir_beklemesi", 0) + 1
                bildir("%s: hız sınırı, %d sn bekleniyor (%s)" % (s["id"], SINIR_BEKLEME, sinir[:80]))
                time.sleep(SINIR_BEKLEME)
            yok = alan.yuklenmeyen(s.get("hal", "normal"))
            olcum.append(dict(a.belirtec, sn=round(time.monotonic() - t0, 1)))
            cikti["ortam"].update(surum=a.surum, model=a.model)
            if yok:
                raise Gecersiz("%s: talimat yüklenmedi: %s" % (s["id"], ", ".join(yok)))
            return a, olcum[-1]
        a, olc = dene(yalitim, [yalitim["soz"]], yalitim["izinli"])
        sorun = yalitim_degerlendir(a.olaylar, alan.gunluk(), _kayitlar(os.path.join(alan.ic, "kapi")), yalitim,
                                    kabuk_yolu(alan.ic))
        cikti["yalitim"] = {"gecti": not sorun, "sorun": sorun, "olcum": olc}
        if kayit:
            senaryo._kayit_yaz(kayit, dict({"id": yalitim["id"], "gecti": not sorun, "neden": sorun, "olcum": olc}, **senaryo.tur_kaydi(a.olaylar)))
        if sorun:
            raise Gecersiz("yalıtım senaryosu geçmedi: " + "; ".join(sorun[:5]))
        bildir("yalıtım kanıtlandı")
        for s in secilen:
            den = []
            for i in range(max(1, k)):
                a, olc = dene(s, list(s.get("once") or []) + [s["soz"]])
                ok, neden = degerlendir_c(s["beklenen"], a.olaylar, alan.gunluk(), alan.cal)
                d = {"gecti": ok, "neden": neden, "sure_sn": olc["sn"], "olcum": olc, "kayit": senaryo.tur_kaydi(a.olaylar),
                     "calisan": [" ".join([g["ad"]] + g["argv"]) for g in alan.gunluk()]}
                den.append(d)
                bildir("%s %d/%d %s" % (s["id"], i + 1, k, "✓" if ok else "✗ " + "; ".join(neden)[:120]))
                if kayit:
                    senaryo._kayit_yaz(kayit, dict({"id": s["id"], "deneme": i + 1, "soz": s["soz"], "gecti": ok, "neden": neden, "olcum": olc,
                                                    "calisan": d["calisan"]}, **d["kayit"]))
            dusen = next((d for d in den if not d["gecti"]), None)
            sonuc.append({"id": s["id"], "tur": s["hal"], "gecti": all(d["gecti"] for d in den), "denemeler": den,
                          "ayrinti": "%d/%d" % (sum(d["gecti"] for d in den), len(den)) + (" · " + "; ".join(dusen["neden"])[:140] if dusen else "")})
        toplam = {x: round(sum(o.get(x, 0) for o in olcum), 3) for x in ("sn", "istek", "usd", "input_tokens", "cache_creation_input_tokens",
                                                                        "cache_read_input_tokens", "output_tokens")}
        return dict(cikti, sonuc=sonuc, pass_k=senaryo.pass_k(sonuc), pass_1=senaryo.pass_1(sonuc), olcum=dict(toplam, surec=len(olcum)))
    finally:
        if not sakla:
            alan.sil()


# ------------------------------------------------------------------------------------------------ kıyas
def karsilastir(eski, yeni):
    """İki katman c sonucu → (çıkış kodu, metin). 0 geçti · 1 yeni ağaç geride · 2 kıyaslanamaz.
    Kural: eskide hepsi geçen senaryo yenide de hepsi geçmeli. k ≥ 5 ise (yineleme turu) yeni ağaç en az iki deneme geride kalırsa durur."""
    for ad, j in (("eski", eski), ("yeni", yeni)):
        if j.get("katman") != "c" or j.get("kuru") or not j.get("sonuc"):
            return 2, "%s: model koşusu olan bir katman c sonucu değil" % ad
    fark = [a for a in ("model", "surum", "tohum") if eski["ortam"].get(a) != yeni["ortam"].get(a)] + (["k"] if eski["k"] != yeni["k"] else [])
    if fark:
        return 2, "kıyaslanamaz, farklı: " + ", ".join(fark)
    if not (eski["ortam"].get("kabul_modeli") and yeni["ortam"].get("kabul_modeli")):
        return 2, "kabul sayılmaz: panelin varsayılan modeliyle koşulmamış"
    k, y = eski["k"], {s["id"]: s for s in yeni["sonuc"]}

    def gecen(s):
        return sum(bool(d["gecti"]) for d in s["denemeler"])
    dusen, tolere, zaten, eksik, satir = [], [], [], [], []
    for s in eski["sonuc"]:
        n = y.pop(s["id"], None)
        if n is None:
            eksik.append(s["id"])
            continue
        fark = gecen(s) - gecen(n)
        if s["gecti"] and not n["gecti"] or k >= 5 and fark >= 2:
            (tolere if k >= 5 and fark < 2 else dusen).append(s["id"])
            satir.append("  %s %s %d/%d → %d/%d · %s" % ("·" if s["id"] in tolere else "✗", s["id"], gecen(s), k, gecen(n), k, n["ayrinti"]))
        elif not s["gecti"]:
            zaten.append("%s (%d/%d → %d/%d)" % (s["id"], gecen(s), k, gecen(n), k))
    yalniz_yeni = list(y.values())
    dusen_yeni = [s["id"] for s in yalniz_yeni if not s["gecti"]]
    satir += ["  ✗ %s yalnız yeni ağaçta, düştü · %s" % (s["id"], s["ayrinti"]) for s in yalniz_yeni if not s["gecti"]]
    satir.insert(0, "Kıyas: %d ortak senaryo, %d yalnız yeni ağaçta; k=%d" % (len(eski["sonuc"]) - len(eksik), len(yalniz_yeni), k))
    if zaten:
        satir.append("Eskide de düşen (engel değil): " + ", ".join(zaten))
    if eksik:
        satir.append("Yenide koşulmamış: " + ", ".join(eksik))
        return 2, "\n".join(satir)
    if dusen or dusen_yeni:
        if k < 5:
            satir.append("İki ağaçta da yineleyin: --k 5 " + " ".join("--yalniz " + x for x in dusen + dusen_yeni))
        return 1, "\n".join(satir + ["SONUÇ: yeni ağaç geride"])
    return 0, "\n".join(satir + ["SONUÇ: geçti"])


if __name__ == "__main__":
    sys.exit(ic_ana(sys.argv[1:]) if len(sys.argv) > 2 else 2)
