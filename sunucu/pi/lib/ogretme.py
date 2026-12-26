"""Göstererek öğretme (Otonom Aşama 3, 2026-12-11): Ana PC'de sahibinin Chrome'unda alınan Playwright kaydını (playwright-cli
recording-stop çıktısı) tekrar edilebilir, parametreli ve kapılı bir betiğe çevirir. Saf işlevler (sınanır: test_ogretme.py);
komut satırı bin/maestro-ogren.

Kurallar (araştırma raporu, 2026-12-11):
  - Seçici: getByRole + ad, getByLabel, getByPlaceholder, getByText, getByTestId kabul; DİNAMİK KİMLİK yasak (#ember123, #c-4f2a91,
    :r1:, [id="…123…"], yalnız sayılı nth=, xpath mutlak yol). Dinamik kimlikli satır varsa betik REDDEDİLİR (satırlar listelenir).
  - Yazılan her değer (fill / type / pressSequentially) parametreye çevrilir: betikte değer kalmaz, P.<ad> kalır. Parola alanı
    (parola, şifre, password, passcode) "gizli" parametre olur; değeri hiçbir zaman saklanmaz, koşuda Infisical başvurusuyla
    verilir. Yüklenen dosya (setInputFiles) dosya parametresi olur (P.gorsel).
  - ONAY KAPISI: yayın düğmesi tıklamasının (Yayınla, Paylaş, Gönder, Post, Publish, Share, Submit …; son eşleşen) ÖNÜNE
    "if (P.kuru) { ekran görüntüsü; return 'KURU_TAMAM' }" konur. Kuru koşu son düğmeye kadar gider ve durur; gerçek koşu
    yalnız onaydan sonra (maestro-ogren yayinla; panelde her zaman sorulan kart). Yayın düğmesi bulunamazsa betik "kapisiz"
    işaretlenir ve yayinla onu çalıştırmaz.
  - Dil: kayıt Türkçe arayüzle alındıysa ilk gezinmeden sonra sayfa dili denetlenir (P.dil); arayüz dili değişmişse betik
    yazmadan durur (seçici adları dile bağlıdır).
  - İz ve video kapalıdır; ham kayıt işlendikten sonra Pi'de ve Ana PC'de silinir.
"""
import hashlib
import json
import re
import unicodedata

SURUM = 1

# Yayın düğmesi adları (küçük harf, aksansız karşılaştırılır).
YAYIN_SOZLERI = ("yayinla", "yayimla", "paylas", "gonder", "post", "publish", "share", "submit", "tweet", "kaydet ve yayinla")
PAROLA_SOZLERI = ("parola", "sifre", "password", "passcode", "passwort", "kennwort", "pin")

_AWAIT = re.compile(r"^\s*(?:await|const|let)\s+")
_DEGER_YONTEM = re.compile(r"\.(fill|type|pressSequentially)\(\s*(?P<q>['\"`])(?P<deger>(?:\\.|(?!(?P=q)).)*)(?P=q)\s*(?P<ek>,[^)]*)?\)\s*;?\s*$")
_DOSYA_YONTEM = re.compile(r"\.setInputFiles\((?P<arg>.*)\)\s*;?\s*$")
_AD = re.compile(r"name:\s*(['\"])(?P<ad>(?:\\.|(?!\1).)*)\1")
_SECICI_METNI = re.compile(r"getBy(?:Label|Placeholder|Text|Title|AltText)\(\s*(['\"])(?P<ad>(?:\\.|(?!\1).)*)\1")
_GOTO = re.compile(r"page\.goto\(\s*(['\"])(?P<url>[^'\"]+)\1")
_TIKLA = re.compile(r"\.(click|dblclick|check|press)\(")

# Dinamik kimlik kalıpları: kimlik içinde 3+ ardışık rakam ya da 6+ onaltılı karakter, React/Radix :r1: kimlikleri, ember/yui/ext
# önekleri, mutlak xpath.
_DINAMIK = [
    (re.compile(r"#[A-Za-z_-]*\d{3,}"), "sayılı kimlik (#…123)"),
    (re.compile(r"#[\w-]*[0-9a-f]{6,}", re.I), "rastgele görünen kimlik (#…4f2a91)"),
    (re.compile(r"\[id\s*[*^$]?=\s*['\"]?[^\]'\"]*\d{3,}"), "sayılı id özniteliği"),
    (re.compile(r"\\?:r[0-9a-z]+\\?:"), "React/Radix kimliği (:r1:)"),
    (re.compile(r"#(?:ember|yui|ext-gen|mat-input-|cdk-)\w*", re.I), "çerçeve kimliği (ember/yui/ext/mat)"),
    (re.compile(r"xpath=/(?:html|/)", re.I), "mutlak xpath"),
    (re.compile(r"\.(?:css|locator)\(\s*['\"][^'\"]*(?:nth-child\(\d+\)[^'\"]*){2,}"), "zincirli nth-child"),
]
# Sahibinin Chrome'una bağlanma sayfası ve eklentinin kendi sayfaları betiğe girmez.
_ATLA = re.compile(r"chrome-extension://|chrome://|playwright\.dev/.*connect|page\.close\(\)")


def duz(s):
    """Küçük harf, aksansız (ı → i)."""
    s = str(s or "").replace("ı", "i").replace("İ", "i")
    return "".join(c for c in unicodedata.normalize("NFKD", s.lower()) if not unicodedata.combining(c))


def ad_uret(kaynak, kullanilan, onek="metin"):
    """Seçici adından parametre adı: küçük harf, aksansız, [a-z0-9_], en çok 24; çakışırsa _2, _3."""
    a = re.sub(r"[^a-z0-9]+", "_", duz(kaynak)).strip("_")[:24].strip("_")
    if not a or not a[0].isalpha():
        a = onek + ("_" + a if a else "")
    a = a[:32]
    sonuc, n = a, 2
    while sonuc in kullanilan or sonuc in ("kuru", "ekran", "dil"):
        sonuc, n = "%s_%d" % (a, n), n + 1
    kullanilan.add(sonuc)
    return sonuc


def secici_adi(satir):
    m = _AD.search(satir) or _SECICI_METNI.search(satir)
    return m.group("ad") if m else ""


def js_metni(s):
    """JS dize sabitini çözer (yalnız yaygın kaçışlar)."""
    return re.sub(r"\\(['\"`\\nt])", lambda m: {"n": "\n", "t": "\t"}.get(m.group(1), m.group(1)), s)


def isle(ham, dil="tr"):
    """Ham kaydı işler. Dönüş: {betik, parametreler, uyarilar, ret, kapi, adimlar, ozet}.

    parametreler: [{ad, tur: metin|gizli|dosya, secici, uzunluk}] — kaydedilen DEĞER hiçbir alanda yoktur.
    ret: dinamik kimlikli satırlar [{satir, neden, kod}]; boş değilse betik kullanılmaz.
    kapi: yayın düğmesinin satırı (1'den) ya da None (kapısız)."""
    satirlar = [s.rstrip() for s in str(ham or "").replace("\r\n", "\n").split("\n")]
    kullanilan, params, uyarilar, ret, govde = set(), [], [], [], []
    ilk_goto = None
    for no, s in enumerate(satirlar, 1):
        if not s.strip():
            continue
        if not _AWAIT.match(s):
            uyarilar.append("satır %d await/const ile başlamıyor, atlandı" % no)
            continue
        if _ATLA.search(s):
            uyarilar.append("satır %d tarayıcı/eklenti sayfası, atlandı" % no)
            continue
        for desen, neden in _DINAMIK:
            if desen.search(s):
                ret.append({"satir": no, "neden": neden, "kod": _deger_gizle(s)})
                break
        m = _DEGER_YONTEM.search(s)
        if m:
            secici = secici_adi(s)
            gizli = any(k in duz(secici) for k in PAROLA_SOZLERI) or "type: 'password'" in s
            ad = ad_uret(("parola_" + secici) if gizli and "parola" not in duz(secici) else (secici or "metin"), kullanilan)
            params.append({"ad": ad, "tur": "gizli" if gizli else "metin", "secici": secici[:80], "uzunluk": len(js_metni(m.group("deger")))})
            s = s[:m.start()] + ".%s(P.%s%s);" % (m.group(1), ad, m.group("ek") or "")
        m = _DOSYA_YONTEM.search(s)
        if m:
            ad = ad_uret("gorsel" if not any(p["tur"] == "dosya" for p in params) else "dosya", kullanilan, "dosya")
            params.append({"ad": ad, "tur": "dosya", "secici": secici_adi(s)[:80], "uzunluk": 0})
            s = s[:m.start()] + ".setInputFiles(P.%s);" % ad
        govde.append({"no": no, "kod": s.strip()})
        if ilk_goto is None and _GOTO.search(s):
            ilk_goto = len(govde) - 1
    # Onay kapısı: son yayın tıklaması
    kapi = None
    for i in range(len(govde) - 1, -1, -1):
        k = govde[i]["kod"]
        if _TIKLA.search(k) and any(w in duz(secici_adi(k)) for w in YAYIN_SOZLERI):
            kapi = i
            break
    cikti = ["  // maestro-ogren isle (sürüm %d): değerler P'den gelir; P.kuru iken yayın düğmesinden önce durulur." % SURUM]
    for i, g in enumerate(govde):
        if i == kapi:
            cikti.append("  // ONAY KAPISI: bundan sonrası yalnız sahibinin onayıyla (maestro-ogren yayinla) çalışır.")
            cikti.append("  if (P.kuru) { await page.screenshot({ path: P.ekran }); return 'KURU_TAMAM'; }")
        cikti.append("  " + g["kod"])
        if i == ilk_goto and dil:
            cikti.append("  if (P.dil) { const _dil = await page.evaluate(() => document.documentElement.lang || ''); "
                         "if (!_dil.toLowerCase().startsWith(P.dil)) throw new Error('arayüz dili değişmiş: ' + _dil + ' (kayıt ' + P.dil + ')'); }")
    if kapi is None:
        uyarilar.append("yayın düğmesi (Yayınla/Paylaş/Gönder/Post) bulunamadı: betik KAPISIZ; yayinla çalıştırmaz")
        cikti.append("  if (P.kuru) { await page.screenshot({ path: P.ekran }); return 'KURU_TAMAM'; }")
    cikti.append("  await page.waitForTimeout(3000);")
    cikti.append("  return page.url();")
    if not govde:
        ret.append({"satir": 0, "neden": "kayıtta eylem yok", "kod": ""})
    betik = "\n".join(cikti) + "\n"
    return {
        "betik": betik, "parametreler": params, "uyarilar": uyarilar, "ret": ret,
        "kapi": (govde[kapi]["no"] if kapi is not None else None), "adimlar": len(govde), "dil": dil,
        "ozet": hashlib.sha256(betik.encode()).hexdigest()[:16], "surum": SURUM,
    }


def _deger_gizle(s):
    m = _DEGER_YONTEM.search(s)
    if m:
        return s[:m.start()] + ".%s(<değer gizli>)" % m.group(1)
    return s[:200]


def param_ozeti(param, dosyalar):
    """Kuru koşu ile gerçek koşunun aynı girdiyle yapıldığını bağlayan özet (değerin kendisi saklanmaz)."""
    h = hashlib.sha256()
    for k in sorted(param):
        h.update(("p:%s=%s\n" % (k, param[k])).encode())
    for k in sorted(dosyalar):
        h.update(("d:%s=%s\n" % (k, dosyalar[k])).encode())
    return h.hexdigest()[:24]


def eksik_parametreler(meta, param, dosyalar):
    """Betiğin istediği ama verilmeyen parametreler."""
    var = set(param) | set(dosyalar)
    return [p["ad"] for p in meta.get("parametreler", []) if p["ad"] not in var]


def meta_json(sonuc, ad, ajan, kaynak_ozet):
    m = {k: sonuc[k] for k in ("parametreler", "uyarilar", "ret", "kapi", "adimlar", "dil", "ozet", "surum")}
    m.update({"ad": ad, "ajan": ajan, "ham_ozet": kaynak_ozet})
    return json.dumps(m, ensure_ascii=False, indent=2) + "\n"
