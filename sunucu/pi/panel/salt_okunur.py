# -*- coding: utf-8 -*-
"""Salt okunur komut kanıtı (2026-12-03, sahibinin kararı: "Arama, görüntüleme, yani salt okunur işlemler onaysız geçebilir,
sorun yok").

Onay kapısı (panel.py `HER_ZAMAN_KORUMA`) panelin ve Slack dinleyicisinin kod dizinine YOL/AD nedeniyle takılan komutu da
korumaya alıyordu: Maestro panel kodunda `grep` yapınca otomatik onay açıkken bile kart çıkıyordu. Bu modül bir komutun
KANITLANABİLİR biçimde salt okunur olduğunu ve hiçbir gizli dosyaya dokunmadığını denetler; kanıtlanamayan her şey
korumada kalır (belirsizlikte koruma).

Kurallar (koordinatörün güvenlik sınırları, gevşetilmez):
- Yalnız tek komut ya da yalnız salt okunur komutlardan oluşan `|` borusu. Komutlar: grep/egrep/fgrep/rg, cat, head, tail
  (-f yok), sed -n (yalnız adres + p), wc, ls, stat, file, find (yalnız -name/-type/-maxdepth/-newer/-size/-print ve
  benzeri sınayıcılar; -exec/-delete/-fprint*/-ok yok), sort (-o yok), uniq (çıktı dosyası yok), cut. awk, python, sh,
  xargs, tee, dd, env, sudo YOK.
- Yönlendirme (`>`, `>>`, `<`, `<(`), komut yerine koyma (`$(...)`, ters tırnak), değişken (`$`), `;`, `&&`, `||`, `&`,
  tırnak dışında yeni satır, `#`, `{}`/`()`, ortam ataması: koruma. Tek istisna: `2>/dev/null` (yalnız hata çıktısını atar).
- Her dosya işleneni gerçek yoluna çözülür (sembolik bağ); gizli dosyaya çözülüyorsa koruma. Gizli: yerel anahtarlar,
  `*.pem`, `*.env`, `*.key`, `*.jsonl` günlükleri, `masa-ayar.json`, `push-aboneler.json`, `/etc/maestro/`, merkez anahtar
  dizinleri, ~/.ssh, adında anahtar/secret/token/credential/parola geçenler ve başkasının okuyamadığı (0600/0640) her dosya.
- Panel ve Slack kod dizininde (`~/maestro-panel`, `~/maestro-slack`) yalnız kod/belge uzantıları okunur: .py .js .mjs .html
  .css .md .txt .service .sh (yedekleri dahil: `panel.py.yedek-…`) ve adı/izni gizli olmayan .json.
- Özyinelemeli arama (grep -r, rg) gerçekten okunacak dosya kümesini dizini dolaşarak çıkarır: kümede gizli dosya ya da
  izinsiz uzantı varsa koruma (`grep -r . ~/maestro-panel` `.yerel-anahtar`ı da tarar → koruma; `--include=*.py` verilmişse
  geçer). Hariç tutma seçenekleri (`--exclude`, `!glob`) yok sayılır (küme yalnız büyür: güvenli taraf).
- Göreli yol yalnız çalışma dizini biliniyorsa çözülür; bilinmiyorsa koruma.

Arayüz: `denetle(komut, cwd=None, ev=None)` → (salt_okunur_mu, neden). `arac_denetle(arac, girdi, ev=None)`: Read/Grep/Glob.
"""
import fnmatch
import glob as _glob
import os
import re
import stat

KOMUTLAR = frozenset({"grep", "egrep", "fgrep", "rg", "cat", "head", "tail", "sed", "wc", "ls", "stat", "file", "find", "sort",
                      "uniq", "cut"})
KOD_UZANTI = re.compile(r"\.(?:py|js|mjs|html|css|md|txt|service|sh)(?:\.yedek[-\w.]*)?$|\.json$", re.I)
# Kaynak kod dosyası: ad kuralı (token, secret …) uygulanmaz; gerçek cihazda venv'deki `_tokenizer.py` yanlış pozitif verdi
# (2026-12-03 02:49). Kaynak kodda gizli değer yoksa sayılır; gizli kod dosyası kipinden (0600) ya da adından yakalanır.
KAYNAK_KOD = re.compile(r"\.(?:py|js|mjs|html|css|sh|service)(?:\.yedek[-\w.]*)?$", re.I)
GIZLI_ADLAR = frozenset({".yerel-anahtar", "yerel-anahtar", "vapid.pem", "masa-ayar.json", "push-aboneler.json", "ops.env",
                         ".credentials.json", "onaylar.json", ".netrc", ".pgpass"})
GIZLI_UZANTI = (".pem", ".env", ".key", ".jsonl", ".p12", ".pfx", ".crt", ".der", ".kdbx", ".gpg", ".asc")
GIZLI_AD_RE = re.compile(r"anahtar|secret|token|credential|parola|password|passwd|sifre|şifre|apikey|api[_-]key|private|"
                         r"id_rsa|id_ed25519|id_ecdsa|\.env\b", re.I)
EN_COK_DOSYA = 60000          # özyinelemeli dolaşmada bakılan en çok girdi (aşarsa belirsiz → koruma)
EV_DIZINI = None              # sınamalar için ev dizini (boş: ~)


class Belirsiz(Exception):
    """Ayrıştırma ya da kanıt belirsiz: komut korumada kalır."""


# ---------------------------------------------------------------------------------------------------- yollar
def _ev(ev):
    return os.path.realpath(ev or EV_DIZINI or os.path.expanduser("~"))


def kod_kokleri(ev=None):
    e = _ev(ev)
    return (os.path.join(e, "maestro-panel"), os.path.join(e, "maestro-slack"))


def gizli_dizinler(ev=None):
    e = _ev(ev)
    return ("/etc/maestro", os.path.join(e, ".local", "share", "maestro-merkez"), os.path.join(e, ".config", "maestro-merkez"),
            os.path.join(e, ".ssh"), os.path.join(e, ".gnupg"))


def _altinda(yol, kok):
    yol, kok = os.path.normcase(yol), os.path.normcase(kok)
    return yol == kok or yol.startswith(kok.rstrip(os.sep) + os.sep)


def gizli_mi(yol, ev=None):
    """Gerçek yol gizli bir dosya ya da dizin mi (ad, uzantı, yer ya da başkasının okuyamadığı dosya)."""
    ad = os.path.basename(yol.rstrip("/")) or yol
    if any(_altinda(yol, k) for k in gizli_dizinler(ev)):
        return True
    if ad.lower() in GIZLI_ADLAR or ad.lower().endswith(GIZLI_UZANTI):
        return True
    if GIZLI_AD_RE.search(ad) and not KAYNAK_KOD.search(ad):
        return True                       # adı gizli değer çağrıştıran veri dosyası (kaynak kodda ad kuralı yok: _tokenizer.py)
    try:
        st = os.stat(yol)
    except FileNotFoundError:
        return False                      # olmayan dosyadan bir şey okunmaz
    except OSError:
        return True                       # izin yok, döngü…: doğrulanamıyor
    if stat.S_ISREG(st.st_mode) and not st.st_mode & stat.S_IROTH:
        return True                       # 0600 / 0640: sahibi gizli saymış
    return False


def okunabilir_mi(yol, ev=None):
    """İçeriği okunacak dosya: gizli değil ve kod dizinindeyse izinli uzantıda. (izin, neden)."""
    if gizli_mi(yol, ev):
        return False, "gizli dosya: %s" % os.path.basename(yol)
    if any(_altinda(yol, k) for k in kod_kokleri(ev)) and os.path.isfile(yol) and not KOD_UZANTI.search(os.path.basename(yol)):
        return False, "kod dizininde izinsiz uzantı: %s" % os.path.basename(yol)
    return True, ""


def _coz(yol, cwd, ev):
    """Kelimeyi gerçek yola çözer (sembolik bağlar dahil). Göreli yol çalışma dizini olmadan çözülmez."""
    if yol == "-":
        return None                       # standart girdi
    if not os.path.isabs(yol):
        if not cwd:
            raise Belirsiz("göreli yol, çalışma dizini bilinmiyor: %s" % yol)
        yol = os.path.join(cwd, yol)
    return os.path.realpath(yol)


# ---------------------------------------------------------------------------------------------------- sözcükleyici
def sozcukle(komut, cwd=None, ev=None):
    """Kabuk metnini boru aşamalarına böler: [[kelime, …], …]. Tırnak kuralları bash'inkidir; kanıtlanamayan her yapı
    Belirsiz. Tırnaksız `~` evdir, tırnaksız joker (*?[) dosya adına açılır (bash gibi gizli dosyalar hariç)."""
    if not isinstance(komut, str) or not komut.strip():
        raise Belirsiz("boş komut")
    asamalar, kelimeler = [], []
    kel, tirnakli, joker, var = [], False, False, False
    i, n = 0, len(komut)

    def bitir():
        nonlocal kel, tirnakli, joker, var
        if var:
            kelimeler.append(_kelime_ac("".join(kel), tirnakli, joker, cwd, ev))
        kel, tirnakli, joker, var = [], False, False, False

    while i < n:
        c = komut[i]
        if c == "'":
            j = komut.find("'", i + 1)
            if j < 0:
                raise Belirsiz("kapanmayan tek tırnak")
            kel.append(komut[i + 1:j])
            tirnakli = var = True
            i = j + 1
            continue
        if c == '"':
            i += 1
            while True:
                if i >= n:
                    raise Belirsiz("kapanmayan çift tırnak")
                d = komut[i]
                if d == '"':
                    break
                if d == "\\" and i + 1 < n and komut[i + 1] in '$`"\\\n':
                    kel.append(komut[i + 1])
                    i += 2
                    continue
                if d == "`":
                    raise Belirsiz("ters tırnak")
                if d == "$" and i + 1 < n and (komut[i + 1].isalnum() or komut[i + 1] in "_{(@*#?$!-"):
                    raise Belirsiz("çift tırnak içinde değişken ya da komut yerine koyma")
                kel.append(d)
                i += 1
            tirnakli = var = True
            i += 1
            continue
        if c == "\\":
            if i + 1 >= n or komut[i + 1] == "\n":
                raise Belirsiz("satır devamı")
            kel.append(komut[i + 1])
            var = True
            i += 2
            continue
        if c in " \t":
            bitir()
            i += 1
            continue
        if c == "|":
            if i + 1 < n and komut[i + 1] in "|&":
                raise Belirsiz("|| ya da |&")
            bitir()
            if not kelimeler:
                raise Belirsiz("boş boru aşaması")
            asamalar.append(kelimeler)
            kelimeler = []
            i += 1
            continue
        if c == "2" and not var and komut.startswith("2>/dev/null", i) and (i + 11 >= n or komut[i + 11] in " \t|"):
            i += 11                       # tek istisna: hata çıktısını atmak
            continue
        if c in ";&<>`$(){}\n\r":
            raise Belirsiz("kabuk işleci: %r" % c)
        if c == "#" and not var:
            raise Belirsiz("yorum")
        if c == "~" and not var and (i + 1 >= n or komut[i + 1] in "/ \t|"):
            kel.append(_ev(ev))
            var = True
            i += 1
            continue
        if c in "*?[":
            joker = True
        kel.append(c)
        var = True
        i += 1
    bitir()
    if not kelimeler:
        raise Belirsiz("boş boru aşaması")
    asamalar.append(kelimeler)
    duz = [[k for parca in a for k in parca] for a in asamalar]
    for a in duz:
        if not a or "=" in a[0]:
            raise Belirsiz("ortam ataması")
    return duz


def _kelime_ac(metin, tirnakli, joker, cwd, ev):
    """Tırnaksız jokerli kelimeyi bash gibi açar (eşleşme yoksa kelime olduğu gibi kalır). Seçenek kelimesi (`--include=*.py`)
    açılsa bile yalnız aynı önekle daha dar bir değer olur: olduğu gibi bırakılır (küme yalnız büyür)."""
    if not joker:
        return [metin]
    if tirnakli:
        raise Belirsiz("tırnaklı ve tırnaksız jokerin karışımı")
    if metin.startswith("-"):
        return [metin]
    if not os.path.isabs(metin) and not cwd:
        raise Belirsiz("göreli joker, çalışma dizini bilinmiyor")
    taban = metin if os.path.isabs(metin) else os.path.join(cwd, metin)
    bulunan = sorted(_glob.glob(taban))
    return bulunan or [metin]


# ---------------------------------------------------------------------------------------------------- seçenek ayrıştırma
def _secenekler(kelimeler, kisa_arg, kisa_bayrak, uzun_arg, uzun_bayrak):
    """GNU tarzı seçenekleri ayırır: ([(ad, değer)], [konumsal]). Bilinmeyen seçenek Belirsiz."""
    secim, konum = [], []
    i = 0
    son = False
    while i < len(kelimeler):
        k = kelimeler[i]
        if son or k == "-" or not k.startswith("-"):
            konum.append(k)
            i += 1
            continue
        if k == "--":
            son = True
            i += 1
            continue
        if k.startswith("--"):
            ad, esit, deger = k[2:].partition("=")
            if ad in uzun_arg:
                if not esit:
                    if i + 1 >= len(kelimeler):
                        raise Belirsiz("--%s değeri yok" % ad)
                    deger = kelimeler[i + 1]
                    i += 1
                secim.append(("--" + ad, deger))
            elif ad in uzun_bayrak and not esit:
                secim.append(("--" + ad, None))
            elif ad in uzun_bayrak and ad in ("color", "colour"):
                secim.append(("--" + ad, deger))
            else:
                raise Belirsiz("bilinmeyen seçenek: --%s" % ad)
            i += 1
            continue
        j = 1
        while j < len(k):
            h = k[j]
            if h.isdigit() and "NUM" in kisa_bayrak:      # -5 bağlam / satır sayısı
                while j < len(k) and k[j].isdigit():
                    j += 1
                secim.append(("-NUM", None))
                continue
            if h in kisa_arg:
                deger = k[j + 1:]
                if not deger:
                    if i + 1 >= len(kelimeler):
                        raise Belirsiz("-%s değeri yok" % h)
                    deger = kelimeler[i + 1]
                    i += 1
                secim.append(("-" + h, deger))
                break
            if h in kisa_bayrak:
                secim.append(("-" + h, None))
                j += 1
                continue
            raise Belirsiz("bilinmeyen seçenek: -%s" % h)
        i += 1
    return secim, konum


# ---------------------------------------------------------------------------------------------------- dolaşma
def _dolas(kok, uygun, gizliyi_atla, izle, ev, sayac):
    """Özyinelemeli aramanın okuyacağı dosyalar: kok altındaki her dosya (uygun(ad, göreli) süzgeci), her biri okunabilir
    olmalı. izle: sembolik bağları izle (grep -R)."""
    for dizin, altlar, dosyalar in os.walk(kok, followlinks=izle):
        if gizliyi_atla:
            altlar[:] = [a for a in altlar if not a.startswith(".")]
        for ad in dosyalar:
            sayac[0] += 1
            if sayac[0] > EN_COK_DOSYA:
                raise Belirsiz("dolaşılacak dosya çok fazla")
            if gizliyi_atla and ad.startswith("."):
                continue
            tam = os.path.join(dizin, ad)
            if os.path.islink(tam) and not izle:
                continue                  # grep -r / rg kendi bulduğu sembolik bağı izlemez
            goreli = os.path.relpath(tam, kok)
            if not uygun(ad, goreli):
                continue
            gercek = os.path.realpath(tam)
            ok, neden = okunabilir_mi(gercek, ev)
            if not ok:
                raise Belirsiz(neden)


def _icerik_dosyalari(yollar, cwd, ev):
    for y in yollar:
        g = _coz(y, cwd, ev)
        if g is None:
            continue
        ok, neden = okunabilir_mi(g, ev)
        if not ok:
            raise Belirsiz(neden)


def _ust_veri_yollari(yollar, cwd, ev):
    """Yalnız ad/öznitelik okunan işlenenler (ls, stat, find kökü): gizli dosyaya ya da gizli dizine çözülmemeli."""
    for y in yollar:
        g = _coz(y, cwd, ev)
        if g is not None and gizli_mi(g, ev):
            raise Belirsiz("gizli yol: %s" % os.path.basename(g))


# ---------------------------------------------------------------------------------------------------- komutlar
GREP_KISA_ARG = set("efmABCdD")
GREP_KISA = set("abcEFGhHiIlLnoPqrRsTUvVwxyzZ") | {"NUM"}
GREP_UZUN_ARG = {"regexp", "file", "max-count", "after-context", "before-context", "context", "directories", "devices",
                 "include", "exclude", "exclude-dir", "exclude-from", "binary-files", "label"}
GREP_UZUN = {"recursive", "dereference-recursive", "ignore-case", "no-ignore-case", "line-number", "files-with-matches",
             "files-without-match", "count", "only-matching", "invert-match", "word-regexp", "line-regexp", "extended-regexp",
             "fixed-strings", "basic-regexp", "perl-regexp", "no-filename", "with-filename", "text", "null", "null-data",
             "quiet", "silent", "no-messages", "byte-offset", "initial-tab", "color", "colour", "line-buffered"}


def _grep(kelimeler, ilk, cwd, ev):
    secim, konum = _secenekler(kelimeler, GREP_KISA_ARG, GREP_KISA, GREP_UZUN_ARG, GREP_UZUN)
    ozyineli = izle = desen_ayri = False
    dahil = []
    for ad, deger in secim:
        if ad in ("-r", "--recursive") or (ad in ("-d", "--directories") and deger == "recurse"):
            ozyineli = True
        elif ad in ("-R", "--dereference-recursive"):
            ozyineli = izle = True
        elif ad in ("-e", "--regexp"):
            desen_ayri = True
        elif ad in ("-f", "--file", "--exclude-from"):
            if ad != "--exclude-from":
                desen_ayri = True
            _icerik_dosyalari([deger], cwd, ev)
        elif ad == "--include":
            dahil.append(deger)
    dosyalar = konum if desen_ayri else konum[1:]
    if not desen_ayri and not konum:
        raise Belirsiz("grep deseni yok")
    if not dosyalar:
        if not ozyineli:
            return                        # standart girdi (borunun önceki aşaması; ilk aşamada Claude'un kabuğunda boş)
        dosyalar = ["."]
    if not ozyineli:
        _icerik_dosyalari(dosyalar, cwd, ev)
        return
    sayac = [0]
    for d in dosyalar:
        g = _coz(d, cwd, ev)
        if g is None:
            continue
        ok, neden = okunabilir_mi(g, ev) if not os.path.isdir(g) else (not gizli_mi(g, ev), "gizli dizin: %s" % g)
        if not ok:
            raise Belirsiz(neden)
        if os.path.isdir(g):
            _dolas(g, lambda ad, _g: not dahil or any(fnmatch.fnmatch(ad, p) for p in dahil), False, izle, ev, sayac)


RG_KISA_ARG = set("efgmABCtTjMr")
RG_KISA = set("inlcwFSsovNHuIa.qx") | {"NUM"}
RG_UZUN_ARG = {"regexp", "file", "glob", "iglob", "type", "type-not", "max-count", "after-context", "before-context",
               "context", "max-depth", "threads", "max-columns", "replace", "colors", "sort", "sortr", "color"}
RG_UZUN = {"hidden", "no-ignore", "no-ignore-vcs", "no-ignore-dot", "no-ignore-parent", "ignore-case", "smart-case",
           "case-sensitive", "fixed-strings", "line-number", "no-line-number", "no-heading", "heading", "files",
           "files-with-matches", "files-without-match", "count", "count-matches", "word-regexp", "line-regexp",
           "only-matching", "invert-match", "no-filename", "with-filename", "text", "null", "quiet", "vimgrep", "json",
           "no-messages", "trim", "column", "stats", "unrestricted"}
RG_TUR = {"py": ["*.py", "*.pyi"], "js": ["*.js", "*.mjs", "*.cjs", "*.jsx"], "md": ["*.md", "*.markdown"],
          "sh": ["*.sh", "*.bash"], "html": ["*.html", "*.htm"], "css": ["*.css"], "json": ["*.json"], "txt": ["*.txt"]}


def _rg(kelimeler, ilk, cwd, ev):
    secim, konum = _secenekler(kelimeler, RG_KISA_ARG, RG_KISA, RG_UZUN_ARG, RG_UZUN)
    desen_ayri = sadece_ad = False
    gizli, u = False, 0
    dahil = []
    for ad, deger in secim:
        if ad in ("-e", "--regexp"):
            desen_ayri = True
        elif ad in ("-f", "--file"):
            desen_ayri = True
            _icerik_dosyalari([deger], cwd, ev)
        elif ad in ("--hidden", "-."):
            gizli = True
        elif ad == "-u":
            u += 1
        elif ad == "--unrestricted":
            u += 1
        elif ad in ("-g", "--glob", "--iglob"):
            if not deger.startswith("!"):
                dahil.append(deger)
        elif ad in ("-t", "--type"):
            if deger not in RG_TUR:
                raise Belirsiz("bilinmeyen rg türü: %s" % deger)
            dahil.extend(RG_TUR[deger])
        elif ad == "--files":
            sadece_ad = True
    if u >= 2:
        gizli = True
    dosyalar = konum if (desen_ayri or sadece_ad) else konum[1:]
    if not desen_ayri and not sadece_ad and not konum:
        raise Belirsiz("rg deseni yok")
    if not dosyalar:
        dosyalar = ["."]
    if sadece_ad:                         # yalnız dosya adları: içerik okunmaz
        _ust_veri_yollari(dosyalar, cwd, ev)
        return
    sayac = [0]
    for d in dosyalar:
        g = _coz(d, cwd, ev)
        if g is None:
            continue
        if not os.path.isdir(g):
            _icerik_dosyalari([g], cwd, ev)
            continue
        if gizli_mi(g, ev):
            raise Belirsiz("gizli dizin: %s" % g)

        def uygun(ad, goreli):
            return not dahil or any(fnmatch.fnmatch(ad, p) or fnmatch.fnmatch(goreli, p) for p in dahil)
        _dolas(g, uygun, not gizli, False, ev, sayac)


def _basit_okuyucu(kisa_arg, kisa, uzun_arg, uzun, en_cok_islenen=None):
    def denet(kelimeler, ilk, cwd, ev):
        _, konum = _secenekler(kelimeler, kisa_arg, kisa, uzun_arg, uzun)
        if en_cok_islenen is not None and len(konum) > en_cok_islenen:
            raise Belirsiz("fazla işlenen (çıktı dosyası olabilir)")
        _icerik_dosyalari(konum, cwd, ev)
    return denet


def _tail(kelimeler, ilk, cwd, ev):
    if any(k in ("-f", "-F", "--follow", "--retry") or (re.fullmatch(r"-[A-Za-z0-9]*[fF][A-Za-z0-9]*", k) and not k.startswith("--"))
           for k in kelimeler if k.startswith("-") and not re.fullmatch(r"-\d+", k)):
        raise Belirsiz("tail -f")
    _basit_okuyucu(set("nc"), set("qvz") | {"NUM"}, {"lines", "bytes"}, {"quiet", "silent", "verbose"})(kelimeler, ilk, cwd, ev)


SED_ADRES = r"(?:\d+|\$|/(?:[^/\\\n]|\\.)*/I?)"
SED_KOMUT = re.compile(r"\s*(?:%s(?:\s*,\s*%s)?)?\s*!?\s*p\s*" % (SED_ADRES, SED_ADRES))


def sed_betigi_uygun(betik):
    """Yalnız `[adres[,adres]][!]p` komutları (`;` ya da yeni satırla). `w`, `e`, `s///w`, `r` ve diğerleri yok."""
    i, n = 0, len(betik)
    while True:
        m = SED_KOMUT.match(betik, i)
        if not m or m.end() == i:
            return False
        i = m.end()
        if i >= n:
            return True
        if betik[i] not in ";\n":
            return False
        i += 1
        if i >= n or not betik[i:].strip():
            return True


def _sed(kelimeler, ilk, cwd, ev):
    secim, konum = _secenekler(kelimeler, set("e"), set("nErs"), {"expression"}, {"quiet", "silent", "regexp-extended",
                                                                                   "separate", "posix", "sandbox"})
    if not any(ad in ("-n", "--quiet", "--silent") for ad, _ in secim):
        raise Belirsiz("sed -n yok")
    betikler = [d for ad, d in secim if ad in ("-e", "--expression")]
    if not betikler:
        if not konum:
            raise Belirsiz("sed betiği yok")
        betikler, konum = [konum[0]], konum[1:]
    if not all(sed_betigi_uygun(b) for b in betikler):
        raise Belirsiz("sed betiği yalnız adres + p olmalı")
    _icerik_dosyalari(konum, cwd, ev)


LS_KISA = set("aAbBcdfFgGhHiklLmnNopqQrRsStuUvwxXZ1")


def _ls(kelimeler, ilk, cwd, ev):
    _, konum = _secenekler(kelimeler, set("IwT"), LS_KISA, {"ignore", "hide", "sort", "time-style", "color", "format", "time",
                                                            "block-size", "width", "indicator-style", "quoting-style"},
                           {"all", "almost-all", "human-readable", "si", "reverse", "recursive", "directory", "classify",
                            "group-directories-first", "inode", "numeric-uid-gid", "color", "full-time", "size", "literal"})
    _ust_veri_yollari(konum, cwd, ev)


def _stat(kelimeler, ilk, cwd, ev):
    _, konum = _secenekler(kelimeler, set("c"), set("Lft"), {"format", "printf"}, {"dereference", "file-system", "terse"})
    _ust_veri_yollari(konum, cwd, ev)


def _file(kelimeler, ilk, cwd, ev):
    _, konum = _secenekler(kelimeler, set(), set("biLhN"), set(), {"brief", "mime", "mime-type", "mime-encoding",
                                                                    "dereference", "no-dereference", "no-pad"})
    _icerik_dosyalari(konum, cwd, ev)


FIND_SINAYICI_ARG = {"-name", "-iname", "-path", "-ipath", "-wholename", "-type", "-maxdepth", "-mindepth", "-newer", "-size",
                     "-mtime", "-mmin", "-user", "-group", "-perm"}
FIND_SINAYICI = {"-print", "-print0", "-o", "-or", "-a", "-and", "-not", "!", "(", ")", "-prune", "-empty", "-true", "-false",
                 "-xdev", "-mount", "-depth", "-daystart", "-P"}


def _find(kelimeler, ilk, cwd, ev):
    i = 0
    while i < len(kelimeler) and kelimeler[i] == "-P":
        i += 1
    kokler = []
    while i < len(kelimeler) and not (kelimeler[i].startswith("-") or kelimeler[i] in ("!", "(", ")")):
        kokler.append(kelimeler[i])
        i += 1
    while i < len(kelimeler):
        k = kelimeler[i]
        if k in FIND_SINAYICI_ARG:
            if i + 1 >= len(kelimeler):
                raise Belirsiz("find %s değeri yok" % k)
            if k == "-newer":
                _ust_veri_yollari([kelimeler[i + 1]], cwd, ev)
            i += 2
            continue
        if k in FIND_SINAYICI:
            i += 1
            continue
        raise Belirsiz("izinsiz find sınayıcısı: %s" % k)
    _ust_veri_yollari(kokler or ["."], cwd, ev)


def _sort(kelimeler, ilk, cwd, ev):
    _basit_okuyucu(set("ktS"), set("bdfghinMRrsuVz") | {"NUM"}, {"key", "field-separator", "buffer-size"},
                   {"numeric-sort", "reverse", "unique", "human-numeric-sort", "version-sort", "ignore-case",
                    "general-numeric-sort", "month-sort", "stable", "ignore-leading-blanks", "dictionary-order"})(
        kelimeler, ilk, cwd, ev)


DENETCILER = {
    "grep": _grep, "egrep": _grep, "fgrep": _grep, "rg": _rg,
    "cat": _basit_okuyucu(set(), set("AbeEnstTuv"), set(), {"number", "number-nonblank", "squeeze-blank", "show-all",
                                                            "show-ends", "show-tabs", "show-nonprinting"}),
    "head": _basit_okuyucu(set("nc"), set("qvz") | {"NUM"}, {"lines", "bytes"}, {"quiet", "silent", "verbose"}),
    "tail": _tail, "sed": _sed,
    "wc": _basit_okuyucu(set(), set("clmwL"), set(), {"lines", "words", "chars", "bytes", "max-line-length"}),
    "ls": _ls, "stat": _stat, "file": _file, "find": _find, "sort": _sort,
    "uniq": _basit_okuyucu(set("fsw"), set("cdDiuz"), {"skip-fields", "skip-chars", "check-chars"},
                           {"count", "repeated", "unique", "ignore-case"}, en_cok_islenen=1),
    "cut": _basit_okuyucu(set("bcdf"), set("snz"), {"bytes", "characters", "delimiter", "fields", "output-delimiter"},
                          {"complement", "only-delimited"}),
}


def denetle(komut, cwd=None, ev=None):
    """(True, "") komut kanıtlanabilir biçimde salt okunur ve gizli dosyaya dokunmuyorsa; değilse (False, neden)."""
    try:
        asamalar = sozcukle(komut, cwd, ev)
        for sira, a in enumerate(asamalar):
            ad = a[0]
            if ad not in KOMUTLAR:
                raise Belirsiz("izin listesinde olmayan komut: %s" % ad[:40])
            DENETCILER[ad](a[1:], sira == 0, cwd, ev)
        return True, ""
    except Belirsiz as h:
        return False, str(h)
    except (OSError, ValueError, RecursionError) as h:
        return False, "denetlenemedi: %s" % type(h).__name__


def arac_denetle(arac, girdi, ev=None):
    """Bash dışındaki okuma araçları (Read, Grep, Glob) için aynı yol kuralı."""
    girdi = girdi if isinstance(girdi, dict) else {}
    try:
        if arac == "Read":
            yol = str(girdi.get("file_path") or "")
            if not os.path.isabs(yol):
                raise Belirsiz("göreli yol")
            ok, neden = okunabilir_mi(os.path.realpath(yol), ev)
            return (True, "") if ok else (False, neden)
        if arac == "Glob":
            yol = str(girdi.get("path") or "")
            if not yol or not os.path.isabs(yol):
                raise Belirsiz("Glob yolu yok ya da göreli")
            _ust_veri_yollari([yol], None, ev)
            return True, ""
        if arac == "Grep":
            yol = str(girdi.get("path") or "")
            if not yol or not os.path.isabs(yol):
                raise Belirsiz("Grep yolu yok ya da göreli")
            g = os.path.realpath(yol)
            if not os.path.isdir(g):
                ok, neden = okunabilir_mi(g, ev)
                return (True, "") if ok else (False, neden)
            if gizli_mi(g, ev):
                raise Belirsiz("gizli dizin")
            dahil = [str(girdi["glob"])] if girdi.get("glob") else []
            if girdi.get("type"):
                if girdi["type"] not in RG_TUR:
                    raise Belirsiz("bilinmeyen tür")
                dahil.extend(RG_TUR[girdi["type"]])
            _dolas(g, lambda ad, goreli: not dahil or any(fnmatch.fnmatch(ad, p) or fnmatch.fnmatch(goreli, p) for p in dahil),
                   True, False, ev, [0])
            return True, ""
        raise Belirsiz("araç desteklenmiyor: %s" % arac)
    except Belirsiz as h:
        return False, str(h)
    except (OSError, ValueError) as h:
        return False, "denetlenemedi: %s" % type(h).__name__
