#!/usr/bin/env python3
"""Maestro uzun süreli hafızası: küçük yerel dizin (SQLite FTS5) + S3'te soğuk arşiv.

Katmanlar:
  sıcak  : hafiza/patron.md, hafiza/KATALOG.md ve hafiza/duzeltmeler.md (her oturumda bağlamda; boyutu sınırlı)
  dizin  : hafiza/.dizin/hafiza.db (başlık, özet, etiket ve tam metin araması, aday kuyruğu; git ve yedek dışı)
  ılık   : hafiza/.dizin/ilik/<id>.md (son okunan/yazılan kayıtların yerel kopyası; 30 gün sonra silinir)
  soğuk  : s3://<MAESTRO_S3_BUCKET>/hafiza/notlar/<id>.md ve .../ham/<id>.<uzantı> (asıl kayıtlar ve özgün dosyalar);
           s3 kümesi kapalıysa aynı düzenle hafiza/.arsiv/ altında

Arama arşivden sonra hafiza/*.md dosyalarının bölümlerini ve .claude/skills/*/SKILL.md başlık ve açıklamalarını da tarar.
Kayıt alanları: durum (calisiyor | kismen | denenmedi | bilgi) ve dogrulama (tarih, neyle görüldü); "calisiyor" doğrulamasız yazılmaz.
guncelle --metin eski metni silmez, notun sonunda "## Önceki (tarih)" bölümüne taşır (son 3 sürüm).

Öğrenme ve güven (2026-12-01 gece):
  köken   : kaynak_turu = patron_soyledi | gozlem | cikarim | dis_icerik. "calisiyor" yalnız patron_soyledi ya da gozlem
            kökenli ve doğrulamalı kayda yazılır; "nasil" + "calisiyor" ayrıca doğrulayıcı ister (işin olduğunu gösteren
            komut ya da gözlem). Eski kayıtların kökeni kaynak/güven alanlarından çıkarılır (koken_esle).
  aday    : alt ajanlar ve gece özeti kalıcı öneriyi arşive değil aday kuyruğuna yazar (aday ekle); onaylanınca arşive girer.
  düzeltme: patronun düzeltmesi "tercih" kaydı olur (durum aday; aynı konuda ikinci düzeltme ya da --teyit ile etkin);
            etkinler hafiza/duzeltmeler.md'ye yazılır. Eski kayıt silinmez, yenisi yerine_gecer ile bağlanır.
  bayatlık: son doğrulamadan bu yana tür ve duruma göre ömür (OMUR); ömrü geçen kayıt aramada işaretlenir.
  sıralama: metin puanı (bm25) × (1 + güven, yenilik ve kullanım ağırlıkları); yerine yenisi yazılmış kayıt geride kalır.
            Ayrıca başlık/etiket kapsamı öne, eksik kavram geriye çeker; `ara` ve sınav tek kavramı eksik kayıtları da
            "kısmi" diye alır (BASLIK_AGIRLIK, EKSIK_AGIRLIK, KISMI_ESIK).
  sınav   : hafiza_sinav.py + hafiza_sinav.json; gerçek kayıtlara dayalı sorularda ilk-1 / ilk-3 isabet.
Çalışma alanı kökü MAESTRO_CALISMA ortam değişkeniyle değiştirilebilir (varsayılan ~/maestro).

Gece bakımı (bakim) ayrıca hafiza/sistem.md'yi ajan/TV listesiyle karşılaştırır, gece özetini yazar (gece_ozet.py), eski
adayları temizler, bayat kayıtları sayar ve hafıza sınavını koşar.

Komutlar: ekle, ara, oku, guncelle, dogrula, duzeltme, aday, unut, katalog, durum, sinav, bakim, gece-ozet, yeniden-kur
(ayrıntı: maestro-hafiza <komut> -h)
"""
import argparse, glob, json, math, os, re, sqlite3, sys, time    # subprocess ve hashlib kullanıldığı yerde: `ara` ikisini de yüklemez

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))   # hızlı yol `python3 -I`: betik klasörü yolda değildir
import ayar  # noqa: E402

# ---------------------------------------------------------------- arama sözlükleri (genişletmesi kolay)
# Eş anlamlılar: satırdaki ifadelerden biri sorguda geçerse hepsi aranır. Türkçe harf ve büyük/küçük farkı yok sayılır
# (büşra = busra). Çok sözcüklü ifade belgede yan yana (araya en çok iki sözcük girerek) aranır. Bu kuruluma özel gruplar (aile,
# cihaz adları) MAESTRO_HAFIZA_ES_ANLAM ayarından gelir (ozel_es_anlam).
ES_ANLAM = (
    ("tv", "televizyon"),
    ("eşim", "karım"),
    ("pc", "bilgisayar"),
    ("kamera", "el kontrolü", "el hareketi"),
    ("apk", "uygulama kur", "uygulama yükle"),
    ("konuştur", "söylet"),
    ("wol", "wake on lan"),
    ("model", "cihaz", "envanter"),                       # bir cihazın modeli cihaz (envanter) kaydındadır; "marka" alınmaz:
                                                          # şirketin marka (kurumsal kimlik) kayıtlarıyla karışır
    ("ip", "192.168"),                                    # evdeki adresler özel aralıkta (192.168.x.x) yazılır
    ("adres aralığı", "ip aralığı", "alt ağ", "192.168"),
)
# Durak sözcükleri sorgudan atılır: soru ve bağlaç sözcükleri aramaya bir şey katmaz, "herhangi biri" düşüşünde gürültü getirir.
DURAK = """ne neyi neler nedir neydi nerede nereye nereden nasıl niye niçin neden hangi hangisi kim kimin kaç
ile ve veya ya yada ama fakat ki de da mi mı mu mü misin mısın musun müsün midir mıdır mudur müdür
bir bu şu o bunu şunu onu bunun şunun onun bana beni benim sana seni senin bize bizi bizim
için gibi kadar daha çok en hiç her şey şeyi hakkında hakkındaki üzerine dair ilgili var yok
lütfen acaba bilgi biliyor biliyorsun hatırlıyor hatırlıyorsun
yaptık yaptım yaptın yaptınız yapmıştık yapmıştım konuştuk konuşmuştuk konuştum""".split()
# Tarih sözcükleri: "30 Kasım" → "11 30", "dün" / "bugün" → o günün ay ve günü (kayıtlarda tarih YYYY-AA-GG yazılır).
AYLAR = ("ocak", "subat", "mart", "nisan", "mayis", "haziran", "temmuz", "agustos", "eylul", "ekim", "kasim", "aralik")
GORELI_GUN = {"dun": 1, "bugun": 0}
# Sorgu sözcüklerinden kırpılan çekim ekleri, katlanmış yazımla (ı→i, ü→u, ö→o, ş→s, ç→c, ğ→g): (ek, kırpınca kalacak en kısa kök).
# Kök önek olarak arandığı için bir harf fazla kırpmak zararsızdır; kısa kök ise alakasız kayıt getirir.
EKLER = tuple(sorted((
    ("lardan", 3), ("lerden", 3), ("larda", 3), ("lerde", 3), ("larin", 3), ("lerin", 3), ("lari", 3), ("leri", 3), ("lara", 3), ("lere", 3),
    ("siyla", 3), ("siyle", 3), ("suyla", 3), ("suyle", 3),                  # kamerasıyla → kamera
    ("iyla", 3), ("iyle", 3), ("uyla", 3), ("uyle", 3),                      # hareketiyle → hareket
    ("iyor", 3), ("uyor", 3), ("irim", 3), ("urum", 3),                      # çalışıyor → çalış, kapatırım → kapat
    ("abilir", 3), ("ebilir", 3), ("abil", 3), ("ebil", 3),                  # konuşabiliyor → konuş
    ("daki", 3), ("deki", 3), ("taki", 3), ("teki", 3), ("ndan", 3), ("nden", 3), ("sini", 3), ("sunu", 3),
    ("dan", 3), ("den", 3), ("tan", 3), ("ten", 3), ("nin", 3), ("nun", 3), ("yla", 3), ("yle", 3), ("lar", 3), ("ler", 3),
    ("mak", 3), ("mek", 3), ("ini", 4), ("unu", 4),
    ("yi", 3), ("yu", 3), ("ya", 3), ("ye", 3), ("da", 3), ("de", 3), ("ta", 3), ("te", 3), ("la", 3), ("le", 3),
    ("im", 4), ("um", 4), ("in", 4), ("un", 4), ("si", 4), ("su", 4),
    ("a", 4), ("e", 4), ("i", 4), ("u", 4),
), key=lambda e: -len(e[0])))
NASIL_AGIRLIK = 1.5           # sorguda "nasıl" varsa "nasil" türündeki kayıtlar öne alınır
ZAYIF_ESIK = 0.4              # zayıf eşleşmede en iyi sonucun puanının bu oranından azını alan kayıtlar gösterilmez
# Kavram kapsamı (2026-12-01, sınavdan): bm25 uzun gövdeli kayıtta başlık eşleşmesini de küçültür. Son puan ayrıca
#   × (1 + BASLIK_AGIRLIK × başlık/etiket kapsamı) × (1 - EKSIK_AGIRLIK × eksik kavram payı)
# ile çarpılır. Paylar kavramların nadirliğiyle (idf) tartılır; 3 harften kısa, eş anlam tablosunda olmayan sözcük ("al", "iş")
# ağırlıksızdır. Arama komutu ve sınav, en az üç ağırlıklı kavramlı soruda tek kavramı eksik kayıtları da (kısmi) alır.
BASLIK_AGIRLIK = 1.0
EKSIK_AGIRLIK = 0.5
KISMI_ESIK = 0.5              # kısmi aday: eksik kavramın payı en çok bu kadar (sorgunun bilgisinin yarısı kayıtta olmalı)
KISMI_LIMIT = 400             # kısmi adaylar için bakılan en çok satır
DOSYA_DISI = ("KATALOG.md", "INDEX.md", "duzeltmeler.md")   # arşivden üretilen ya da yalnız dosya listesi olan dosyalar aranmaz

# ---------------------------------------------------------------- öğrenme ve güven ayarları (2026-12-01 gece)
# Köken (kaynak_turu): bilgi nereden geldi. Kısa adı aramada türün yanında görünür ("nasil · gözlem").
KOKENLER = {"patron_soyledi": "patron", "gozlem": "gözlem", "cikarim": "çıkarım", "dis_icerik": "dış"}
CALISIYOR_KOKEN = ("patron_soyledi", "gozlem")   # "calisiyor" yalnız bu kökenlerle (ve doğrulamayla) yazılır
# Ömür tablosu: son doğrulamadan kaç gün sonra kayıt "eski" sayılır. Yukarıdan aşağı ilk eşleşen satır uygulanır;
# None = süresiz. Etiketler katlanmış yazımla (sınır → sinir).
OMUR = (
    ("tur", ("tercih", "kisi", "karar", "olay", "belge", "foto"), None),    # tercih, kişi, karar ve geçmişteki olay eskimez
    ("durum", ("kismen", "denenmedi"), 14),                                 # "kurulu ama denenmedi" gibi şimdiki durum bilgisi
    ("etiket", ("cihaz", "envanter", "surum", "adres", "ip", "sinir"), 14),  # cihaz adresi, sürüm, sınırlar
    ("tur", ("nasil",), 90),                                                # nasıl yapılır
    ("tur", ("bilgi", "proje"), 180),
)
# Sıralama: son puan = metin puanı (bm25) × (1 + Σ ağırlık × değer); değerler 0-1 arasıdır. Ağırlıklar küçük tutulur: metin
# eşleşmesi belirleyicidir, bunlar yalnız yakın puanları ayırır (test_hafiza_ogrenme.Siralama ve hafıza sınavı sabitler).
SIRA_AGIRLIK = {"guven": 0.10, "yenilik": 0.05, "kullanim": 0.05}
GUVEN_DEGERI = {"patron_soyledi": 1.0, "gozlem": 0.75, "cikarim": 0.35, "dis_icerik": 0.0}
YENILIK_YARILANMA = 60        # gün: yenilik değeri 0,5^(son güncellemeden bu yana gün / 60)
KULLANIM_DOYMA = 20           # kullanım değeri log(1+n) / log(1+20), en çok 1
ESKI_SURUM_CARPANI = 0.7      # yerine yenisi yazılmış kaydın puanı bu oranla geri çekilir
KULLANIM_ARALIK = 600         # sn: aynı kaydın bu süre içinde yeniden okunması ikinci kullanım sayılmaz
DUZELTME_ETIKET = "duzeltme"
DUZELTME_SINIR = 1500         # karakter; hafiza/duzeltmeler.md her oturumda bağlamda
DUZELTME_EN_YENI = 3          # duzeltmeler.md'ye tekrar sayısından bağımsız giren en yeni düzeltme sayısı
ADAY_ESKIME_GUN = 30          # gece bakımı bundan eski adayları (bekleyen dahil) siler

# ---------------------------------------------------------------- yollar ve sabitler
S3 = ":s3:%s/hafiza" % ayar.al("MAESTRO_S3_BUCKET", "")
TURLER = ("bilgi", "karar", "tercih", "proje", "kisi", "belge", "foto", "olay", "nasil")
DURUMLAR = {"calisiyor": "çalışıyor", "kismen": "kısmen", "denenmedi": "denenmedi", "bilgi": "bilgi", "aday": "aday", "etkin": "etkin"}
DURUM_SECIM = ("calisiyor", "kismen", "denenmedi", "bilgi")   # --durum ile verilebilenler; aday/etkin yalnız düzeltmelerde
GECMIS_SINIR = 3              # guncelle --metin ile saklanan önceki sürüm sayısı
KATALOG_SINIR = 6000          # karakter; katalog her oturumda bağlamda olduğu için küçük kalmalı
TR = str.maketrans("çğıöşüâîû", "cgiosuaiu")
ALANLAR = ("id", "baslik", "tur", "etiketler", "ozet", "durum", "dogrulama", "son_dogrulama", "dogrulayici", "kaynak", "guven",
           "kaynak_turu", "yerine_gecer", "tekrar", "aday", "olusturma", "guncelleme", "ham")
JSON_ALANLAR = ("baslik", "ozet", "dogrulama", "dogrulayici", "aday")
EK_SUTUNLAR = (("durum", "TEXT"), ("dogrulama", "TEXT"), ("kaynak_turu", "TEXT"), ("son_dogrulama", "TEXT"), ("dogrulayici", "TEXT"),
               ("yerine_gecer", "TEXT"), ("tekrar", "INTEGER DEFAULT 0"), ("kullanim", "INTEGER DEFAULT 0"), ("son_kullanim", "TEXT"))
ONCEKI = re.compile(r"^## Önceki \(([^)\n]*)\)[ \t]*$", re.M)
TARIH_RE = re.compile(r"(20\d\d)-([01]\d)-([0-3]\d)(?:[ T]([0-2]\d):([0-5]\d))?")


def yollari_kur(calisma=None):
    """Çalışma alanı kökünü ayarlar: verilen yol, MAESTRO_CALISMA ya da ~/maestro."""
    global CALISMA, KOK, DIZIN, GELEN, DB, ILIK, KATALOG, SKILLER, DUZELTMELER
    CALISMA = (calisma or os.environ.get("MAESTRO_CALISMA") or os.path.expanduser("~/maestro")).rstrip("/\\")
    KOK, GELEN, SKILLER = CALISMA + "/hafiza", CALISMA + "/gelen", CALISMA + "/.claude/skills"
    DIZIN = KOK + "/.dizin"
    DB, ILIK, KATALOG = DIZIN + "/hafiza.db", DIZIN + "/ilik", KOK + "/KATALOG.md"
    DUZELTMELER = KOK + "/duzeltmeler.md"


yollari_kur()


def hata(m, kod=1):
    print(m, file=sys.stderr)
    sys.exit(kod)


def yerel_arsiv(a, girdi=None, izin=False):
    """rclone'un burada kullanılan beş komutu, S3 yerine hafiza/.arsiv/ altında (s3 kümesi kapalı kurulum)."""
    a = [KOK + "/.arsiv" + x[len(S3):] if x.startswith(S3 + "/") else x for x in a]
    try:
        if a[0] == "cat":
            with open(a[1], "rb") as f:
                return f.read()
        if a[0] == "lsf":
            return "".join(x + "\n" for x in sorted(os.listdir(a[1]))).encode()
        if a[0] == "deletefile":
            os.remove(a[1])
            return b""
        if a[0] == "copyto":
            with open(a[1], "rb") as f:
                girdi = f.read()
        os.makedirs(os.path.dirname(a[-1]), exist_ok=True)
        with open(a[-1] + ".yeni", "wb") as f:
            f.write(girdi or b"")
        os.replace(a[-1] + ".yeni", a[-1])
        return b""
    except OSError as e:
        if izin or a[0] == "lsf":
            return b""
        hata("yerel arşiv hatası: %s" % e)


RCLONE_SN = {"copyto": 600}       # sn, ötekiler 60: susan depo turu kilitlemesin (rclone'un kendi denemeleri saatleri bulur)


def rclone(*a, girdi=None, izin=False):
    """izin: hata boş sonuç sayılır; süre aşımı her zaman hatadır. Başarısız deletefile'da dosyanın gerçekten olmadığı listeden
    doğrulanır (rclone susan depoda da "doesn't exist" der): silinemeyen kayıt silinmiş gibi gösterilmez."""
    if "s3" not in ayar.acik_kumeler():
        if os.environ.get("AWS_ACCESS_KEY_ID"):          # kayıtlar iki yere bölünmesin
            hata("S3 anahtarı verilmiş ama s3 kümesi kapalı: %s içinde MAESTRO_KUMELER'e 's3' eklenmeli" % ayar.OPS)
        return yerel_arsiv(a, girdi, izin)
    neden = ayar.kume_neden("s3")
    if neden:
        hata(neden)
    import subprocess
    bolge = ayar.al("MAESTRO_S3_REGION", "")
    komut = ["rclone", "--s3-provider", "Other", "--s3-env-auth", "--s3-endpoint", ayar.al("MAESTRO_S3_ENDPOINT")] + \
            (["--s3-region", bolge] if bolge else []) + ["--s3-acl", "private", "--s3-no-check-bucket", "-q"]
    try:
        r = subprocess.run(komut + list(a), input=girdi, capture_output=True, timeout=RCLONE_SN.get(a[0], 60))
    except subprocess.TimeoutExpired as e:
        hata("S3 hatası: depo %d sn içinde yanıt vermedi (%s)" % (e.timeout, a[0]))
    except OSError as e:
        if izin and a[0] != "deletefile":
            return b""
        hata("S3 hatası: rclone çalıştırılamadı (%s)" % e)
    if r.returncode:
        if a[0] == "deletefile" and izin:
            izin = not depoda_var(a[1])
        if not izin:
            hata("S3 hatası: " + r.stderr.decode("utf-8", "replace")[-300:])
    return r.stdout


def depoda_var(yol):
    """Klasör listesinden bakar; liste okunamazsa S3 hatası (yok sayılmaz)."""
    klasor, ad = yol.rsplit("/", 1)
    return ad in rclone("lsf", klasor + "/").decode("utf-8", "replace").split("\n")


def oku_dosya(yol):
    with open(yol, encoding="utf-8", errors="replace") as f:
        return f.read()


def yaz_dosya(yol, metin):
    with open(yol, "w", encoding="utf-8") as f:
        f.write(metin)


def katla(s):
    """Türkçe harfleri sadeleştirir (İ/ı, ç, ş, ğ, ö, ü) ki arama büyük/küçük ve aksan farkına takılmasın."""
    s = s.replace("İ", "i").replace("I", "ı").lower().translate(TR)
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def simdi():
    return time.strftime("%Y-%m-%d %H:%M")


def etiket_listesi(s):
    return [e.strip().lower() for e in (s or "").split(",") if e.strip()]


# ---------------------------------------------------------------- durum ve doğrulama alanları
def durum_coz(s):
    """'çalışıyor', 'Kısmen (ses yok)' gibi yazımları kanonik değere çevirir; tanınmazsa boş."""
    w = katla(s or "").split()
    return w[0] if w and w[0] in DURUMLAR else ""


def durum_arg(s):
    if durum_coz(s) not in DURUM_SECIM or len(katla(s).split()) != 1:
        raise argparse.ArgumentTypeError("durum şunlardan biri olmalı: " + ", ".join(DURUM_SECIM))
    return durum_coz(s)


def koken_arg(s):
    es = {"patron": "patron_soyledi", "patron soyledi": "patron_soyledi", "gozlem": "gozlem", "cikarim": "cikarim",
          "dis": "dis_icerik", "dis icerik": "dis_icerik", "disaridan": "dis_icerik"}
    v = es.get(katla(s or ""))
    if not v:
        raise argparse.ArgumentTypeError("kaynak türü şunlardan biri olmalı: " + ", ".join(KOKENLER))
    return v


def alan_denetle(durum, dogrulama, koken=None, tur=None, dogrulayici=None, nasil_zorunlu=True):
    """Yazma kapısı. calisiyor: doğrulama zorunlu; köken patron_soyledi ya da gozlem olmalı; 'nasil' kaydında doğrulayıcı da."""
    if durum != "calisiyor":
        return
    if not (dogrulama or "").strip():
        hata("--durum calisiyor için --dogrulama gerekli: ne zaman ve neyle gerçekten görüldü "
             "(ör. \"2026-12-01, Salon TV'de ekran görüntüsüyle\"). Gerçek cihazda görülmediyse --durum kismen ya da denenmedi kullan.")
    if koken and koken not in CALISIYOR_KOKEN:
        hata("köken '%s' olan kayıt 'çalışıyor' olamaz: %s. Gerçek cihazda kendin gördüysen --kaynak-turu gozlem (patron söylediyse "
             "patron_soyledi) ve --dogrulama ver; görmediysen --durum kismen ya da denenmedi kullan." % (
                 koken, "dış içerik (web, e-posta, belge, ekran metni) doğrulanmış sayılmaz" if koken == "dis_icerik" else "çıkarım gözlem değildir"))
    if tur == "nasil" and nasil_zorunlu and not (dogrulayici or "").strip():
        hata("--tur nasil ve --durum calisiyor için --dogrulayici gerekli: işin olduğunu gösteren komut ya da gözlem "
             "(ör. \"maestro-ajan tv durum salon → ön planda com.netflix.ninja\").")


def gecmis_ayir(govde):
    """Gövdeyi şimdiki metin ve önceki sürümlere ayırır: (şimdiki, [(tarih, metin), ...])."""
    p = ONCEKI.split(govde or "")
    return p[0].strip(), [(p[i], p[i + 1].strip()) for i in range(1, len(p) - 1, 2)]


def gecmis_birlestir(simdiki, gecmis):
    return simdiki.strip() + "".join("\n\n## Önceki (%s)\n\n%s" % (t, m) for t, m in gecmis)


def son_alanlar(metin):
    """Metnin sonundaki eski usul 'Doğrulama: …' ve 'Durum: …' satırlarını okur: (durum, dogrulama). Metne dokunmaz."""
    durum = dogrulama = ""
    for s in reversed((metin or "").rstrip().split("\n")):
        m = re.match(r"\s*([^:\n]{4,14}?)\s*:\s*(.+?)\s*$", s)
        ad = katla(m.group(1)) if m else ""
        if ad == "durum" and not durum and durum_coz(m.group(2)):
            durum = durum_coz(m.group(2))
        elif ad == "dogrulama" and not dogrulama:
            dogrulama = m.group(2).strip("* ")
        else:
            break
    return durum, dogrulama


def alanlari_bul(k, govde):
    """Kaydın durum ve doğrulaması: önce not başlığındaki alanlar, yoksa şimdiki metnin sonundaki eski usul satırlar."""
    d, g = son_alanlar(gecmis_ayir(govde)[0])
    return durum_coz(k.get("durum", "")) or d, (k.get("dogrulama") or "").strip() or g


# ---------------------------------------------------------------- köken, bayatlık ve sıralama
def koken_esle(kaynak, guven, etiketler=""):
    """Köken alanı olmayan (eski) kayıt için köken: güven 'disaridan' ya da kaynak 'web' → dis_icerik (metnin kendisi dışarıdan);
    gece özeti etiketli → cikarim (modelin özeti); kaynak 'sistem' → gozlem; geri kalanı (sohbet; patronun verdiği foto/pdf) →
    patron_soyledi. Güven alanı eskiden hep varsayılan 'patron' yazıldığı için kaynak alanı önce gelir."""
    if guven == "disaridan" or kaynak == "web":
        return "dis_icerik"
    if "gece ozeti" in {katla(e) for e in etiket_listesi(etiketler)}:
        return "cikarim"
    if kaynak == "sistem":
        return "gozlem"
    return "patron_soyledi"


def koken_bul(k):
    v = k.get("kaynak_turu") or ""
    return v if v in KOKENLER else koken_esle(k.get("kaynak", "sohbet"), k.get("guven", "patron"), k.get("etiketler", ""))


def tarih_ayikla(s):
    """Metindeki ilk 'YYYY-AA-GG[ SS:DD]' tarihi 'YYYY-AA-GG SS:DD' biçiminde; yoksa boş."""
    m = TARIH_RE.search(s or "")
    return "%s-%s-%s %s:%s" % (m.group(1), m.group(2), m.group(3), m.group(4) or "00", m.group(5) or "00") if m else ""


def gun_farki(tarih, an=None):
    """Tarihten bu yana geçen tam gün; çözülemezse None."""
    t = tarih_ayikla(tarih)
    if not t:
        return None
    try:
        e = time.mktime(time.strptime(t, "%Y-%m-%d %H:%M"))
    except (ValueError, OverflowError):
        return None
    return max(0, int(((an if an is not None else time.time()) - e) // 86400))


def dogrulama_ani(dogrulama, an=None):
    """Yeni doğrulamanın anı: metinde geçmişte kalan bir tarih varsa o, yoksa şimdi."""
    an = an or simdi()
    t = tarih_ayikla(dogrulama)
    return t if t and t <= an else an


def son_dogrulama_bul(k, dogrulama=None):
    """Son doğrulama: alan; yoksa doğrulama metnindeki tarih (gelecekte değilse); yoksa güncelleme ya da oluşturma tarihi."""
    if k.get("son_dogrulama"):
        return k["son_dogrulama"]
    t = tarih_ayikla(dogrulama if dogrulama is not None else k.get("dogrulama"))
    if t and t <= simdi():
        return t
    return k.get("guncelleme") or k.get("olusturma") or ""


def omur(tur, durum, etiketler):
    """Ömür tablosundan kaydın ömrü (gün) ya da None (süresiz)."""
    et = {katla(e) for e in etiket_listesi(etiketler)}
    for alan, degerler, gun in OMUR:
        if (alan == "tur" and tur in degerler) or (alan == "durum" and durum in degerler) or (alan == "etiket" and et & set(degerler)):
            return gun
    return None


def bayat_gun(tur, durum, etiketler, son_dogrulama, an=None):
    """Ömrü geçmiş kayıtta son doğrulamadan bu yana geçen gün; ömrü geçmemişse ya da süresizse None."""
    o, g = omur(tur, durum, etiketler), gun_farki(son_dogrulama, an)
    return g if o is not None and g is not None and g > o else None


def sira_carpani(koken, tarih, kullanim, eski, an=None):
    """Metin puanının çarpanı (1'den büyük daha iyi): güven + yenilik + kullanım; yerine yenisi yazılmışsa geri çekilir."""
    g = gun_farki(tarih, an)
    yenilik = 0.5 ** ((g if g is not None else 365) / YENILIK_YARILANMA)
    kul = min(1.0, math.log1p(max(0, kullanim or 0)) / math.log1p(KULLANIM_DOYMA))
    c = 1.0 + SIRA_AGIRLIK["guven"] * GUVEN_DEGERI.get(koken, 0.5) + SIRA_AGIRLIK["yenilik"] * yenilik + SIRA_AGIRLIK["kullanim"] * kul
    return c * (ESKI_SURUM_CARPANI if eski else 1.0)


# ---------------------------------------------------------------- dizin
def db():
    os.makedirs(ILIK, exist_ok=True)
    c = sqlite3.connect(DB)
    c.execute("PRAGMA secure_delete=ON")       # silinen metin dosyada iz bırakmasın
    c.executescript("""
      CREATE TABLE IF NOT EXISTS kayit(id TEXT PRIMARY KEY, baslik TEXT, tur TEXT, etiketler TEXT, ozet TEXT, kaynak TEXT, guven TEXT,
        olusturma TEXT, guncelleme TEXT, ham TEXT, boyut INTEGER, erisim INTEGER DEFAULT 0, son_erisim TEXT, durum TEXT, dogrulama TEXT,
        kaynak_turu TEXT, son_dogrulama TEXT, dogrulayici TEXT, yerine_gecer TEXT, tekrar INTEGER DEFAULT 0, kullanim INTEGER DEFAULT 0,
        son_kullanim TEXT);
      CREATE VIRTUAL TABLE IF NOT EXISTS ara USING fts5(id UNINDEXED, baslik, etiketler, ozet, govde, tokenize='unicode61');
      CREATE TABLE IF NOT EXISTS silinen(tarih TEXT, ifade TEXT, adet INTEGER);
      CREATE TABLE IF NOT EXISTS adaylar(id TEXT PRIMARY KEY, olusturma TEXT, yazan TEXT, karar TEXT DEFAULT 'bekliyor', karar_tarihi TEXT,
        kayit TEXT, hedef TEXT, baslik TEXT, notu TEXT, neden TEXT, alanlar TEXT, govde TEXT);
    """)
    sutunlar = {r[1] for r in c.execute("PRAGMA table_info(kayit)")}
    for ad, tip in EK_SUTUNLAR:                # eski dizini yerinde yükselt (NULL = henüz doldurulmadı)
        if ad not in sutunlar:
            try:
                c.execute("ALTER TABLE kayit ADD COLUMN %s %s" % (ad, tip))
                if ad == "kullanim":
                    c.execute("UPDATE kayit SET kullanim=coalesce(erisim,0)")   # eski okuma sayısı kullanımın başlangıcı
            except sqlite3.OperationalError:
                pass                           # aynı anda başka bir süreç eklemiş
    c.commit()
    if c.execute("SELECT 1 FROM kayit WHERE durum IS NULL LIMIT 1").fetchone():
        durum_doldur(c)
    if c.execute("SELECT 1 FROM kayit WHERE kaynak_turu IS NULL LIMIT 1").fetchone():
        koken_doldur(c)
    return c


def durum_doldur(c):
    """Yükseltmeden önce yazılmış kayıtların durum/doğrulamasını notlarından okur (önce yerel kopya, yoksa S3)."""
    for (i,) in c.execute("SELECT id FROM kayit WHERE durum IS NULL").fetchall():
        yerel = "%s/%s.md" % (ILIK, i)
        if not os.path.isfile(yerel) and "AWS_ACCESS_KEY_ID" not in os.environ:
            continue                           # kimliksiz hızlı yol (`ara`): S3'e bakılamaz; sonraki kimlikli komut doldurur
        metin = oku_dosya(yerel) if os.path.isfile(yerel) else rclone("cat", "%s/notlar/%s.md" % (S3, i), izin=True).decode("utf-8", "replace")
        if not metin:
            print("uyarı: %s notu okunamadı; durumu boş bırakıldı (yeniden-kur düzeltir)" % i, file=sys.stderr)
        k, govde = not_coz(metin) if metin else ({}, "")
        c.execute("UPDATE kayit SET durum=?, dogrulama=? WHERE id=?", alanlari_bul(k, govde) + (i,))
    c.commit()


def koken_doldur(c):
    """Köken alanından önce yazılmış kayıtlar: köken eski kaynak/güven/etiket alanlarından (koken_esle), son doğrulama doğrulama
    metnindeki tarihten ya da güncelleme tarihinden. Notlara dokunmaz (not okunurken aynı eşleme uygulanır)."""
    for i, kaynak, guven, et, dogr, gunc, olus in c.execute(
            "SELECT id,kaynak,guven,etiketler,dogrulama,guncelleme,olusturma FROM kayit WHERE kaynak_turu IS NULL").fetchall():
        k = {"kaynak": kaynak or "sohbet", "guven": guven or "patron", "etiketler": et or "", "dogrulama": dogr or "",
             "guncelleme": gunc or "", "olusturma": olus or ""}
        c.execute("UPDATE kayit SET kaynak_turu=?, son_dogrulama=coalesce(son_dogrulama,?) WHERE id=?", (koken_bul(k), son_dogrulama_bul(k), i))
    c.commit()


def not_metni(k, govde):
    bas = "\n".join("%s: %s" % (a, json.dumps(k[a], ensure_ascii=False) if a in JSON_ALANLAR else k[a]) for a in ALANLAR if k.get(a))
    return "---\n%s\n---\n\n%s\n" % (bas, govde.strip())


def not_coz(metin):
    m = re.match(r"---\n(.*?)\n---\n\n?(.*)", metin, re.S)
    if not m:
        return {}, metin
    k = {}
    for s in m.group(1).splitlines():
        if ": " in s:
            a, v = s.split(": ", 1)
            try:
                k[a] = json.loads(v) if a in JSON_ALANLAR else v
            except ValueError:
                k[a] = v
    return k, m.group(2)


def _tam(s):
    try:
        return int(s or 0)
    except (TypeError, ValueError):
        return 0


def dizine_yaz(c, k, govde):
    durum, dogrulama = alanlari_bul(k, govde)
    dy = (k.get("dogrulayici") or "").strip()
    # Aramaya yalnız ŞİMDİKİ metin girer: "## Önceki (tarih)" bölümleri notta kalır ama aranmaz (2026-12-02 sınaması K13:
    # yanlış ad düzeltildikten sonra eski ad "Ela Mert Var" önceki sürümden aramada eşleşiyordu). Var olan dizin için:
    # maestro-hafiza yeniden-kur.
    simdiki = gecmis_ayir(govde)[0]
    c.execute("DELETE FROM ara WHERE id=?", (k["id"],))
    c.execute("INSERT INTO ara(id,baslik,etiketler,ozet,govde) VALUES(?,?,?,?,?)",
              (k["id"], katla(k["baslik"]), katla(k.get("etiketler", "")), katla(k.get("ozet", "")), katla(simdiki + ("\n" + dy if dy else ""))))
    c.execute("""INSERT INTO kayit(id,baslik,tur,etiketler,ozet,kaynak,guven,olusturma,guncelleme,ham,boyut,durum,dogrulama,
        kaynak_turu,son_dogrulama,dogrulayici,yerine_gecer,tekrar) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
      ON CONFLICT(id) DO UPDATE SET baslik=excluded.baslik,tur=excluded.tur,etiketler=excluded.etiketler,ozet=excluded.ozet,
      kaynak=excluded.kaynak,guven=excluded.guven,guncelleme=excluded.guncelleme,ham=excluded.ham,boyut=excluded.boyut,
      durum=excluded.durum,dogrulama=excluded.dogrulama,kaynak_turu=excluded.kaynak_turu,son_dogrulama=excluded.son_dogrulama,
      dogrulayici=excluded.dogrulayici,yerine_gecer=excluded.yerine_gecer,tekrar=excluded.tekrar""",
              (k["id"], k["baslik"], k.get("tur", "bilgi"), k.get("etiketler", ""), k.get("ozet", ""), k.get("kaynak", "sohbet"),
               k.get("guven", "patron"), k.get("olusturma", ""), k.get("guncelleme", ""), k.get("ham", ""), len(govde), durum, dogrulama,
               koken_bul(k), son_dogrulama_bul(k, dogrulama), dy, k.get("yerine_gecer", ""), _tam(k.get("tekrar"))))


def sakla(k, govde):
    metin = not_metni(k, govde)
    rclone("rcat", "%s/notlar/%s.md" % (S3, k["id"]), girdi=metin.encode())
    yaz_dosya("%s/%s.md" % (ILIK, k["id"]), metin)
    c = db()
    dizine_yaz(c, k, govde)
    c.commit()


def pdf_metni(yol):
    import subprocess
    try:
        r = subprocess.run(["pdftotext", "-layout", "-enc", "UTF-8", yol, "-"], capture_output=True, timeout=120)
        return r.stdout.decode("utf-8", "replace").strip()[:150000]
    except Exception:
        return ""


def kayit_hazirla(a, govde):
    """ekle ve aday ekle için alanları doğrular, kaydı kurar (kimliksiz). Döner: (k, gövde).
    nasıl şablonu: --onkosul ve --adimlar gövdeye bölüm olarak eklenir; --dogrulayici not başlığında durur."""
    govde = govde or ""
    sablon = [(ad, (getattr(a, alan, None) or "").strip()) for ad, alan in (("Önkoşul", "onkosul"), ("Adımlar", "adimlar"))]
    sablon = ["## %s\n\n%s" % (ad, v) for ad, v in sablon if v]
    if sablon:
        govde = (govde.strip() + "\n\n" if govde.strip() else "") + "\n\n".join(sablon)
    if not a.baslik.strip() or not (govde.strip() or getattr(a, "ham", None)):
        hata("başlık ve içerik (--metin, stdin ya da --ham) gerekli")
    d_son, g_son = son_alanlar(govde)          # eski usul metin sonu satırları da alan sayılır
    durum, dogrulama = a.durum or d_son, (a.dogrulama or "").strip() or g_son
    acik = getattr(a, "kaynak_turu", None)
    koken = acik or koken_esle(a.kaynak, a.guven, a.etiket)
    if acik and acik != "dis_icerik" and a.guven == "disaridan":
        hata("--guven disaridan ile --kaynak-turu %s çelişiyor" % acik)
    dogrulayici = (getattr(a, "dogrulayici", None) or "").strip()
    alan_denetle(durum, dogrulama, koken, a.tur, dogrulayici)
    an = simdi()
    ilk = next((s for s in govde.strip().split("\n") if s.strip() and not s.startswith("#")), "")
    k = {"baslik": a.baslik.strip()[:120], "tur": a.tur, "etiketler": ", ".join(etiket_listesi(a.etiket)),
         "ozet": (a.ozet or ilk)[:240], "durum": durum, "dogrulama": dogrulama,
         "kaynak": a.kaynak, "guven": "disaridan" if koken == "dis_icerik" else a.guven, "kaynak_turu": koken,
         "olusturma": an, "guncelleme": an}
    if dogrulama:
        k["son_dogrulama"] = dogrulama_ani(dogrulama, an)
    if dogrulayici:
        k["dogrulayici"] = dogrulayici[:300]
    return k, govde, bool(acik)


def kayit_yaz(k, govde, ham=None):
    """Kaydı arşive yazar (kimlik verir, varsa özgün dosyayı yükler, kataloğu yeniler); kimliği döner."""
    import hashlib
    sha = hashlib.sha256((k["baslik"] + govde + simdi() + repr(time.time())).encode()).hexdigest()[:6]
    k["id"] = "%s-%s-%s" % (time.strftime("%Y%m%d"), re.sub(r"\s+", "-", katla(k["baslik"]))[:32].strip("-") or "kayit", sha)
    if ham:
        yol = os.path.realpath(ham)
        if not (yol.startswith(GELEN + "/") or yol.startswith("/tmp/")) or not os.path.isfile(yol):
            hata("özgün dosya yalnız %s ya da /tmp altından alınır: %s" % (GELEN, ham))
        uz = os.path.splitext(yol)[1].lower()[:8] or ".bin"
        k["ham"] = "%s%s" % (k["id"], uz)
        rclone("copyto", yol, "%s/ham/%s" % (S3, k["ham"]))
        if uz == ".pdf":
            cikan = pdf_metni(yol)
            if cikan:
                govde = govde.strip() + "\n\n## Belgeden çıkarılan metin\n\n" + cikan
    sakla(k, govde)
    katalog_yaz()
    return k["id"]


METIN_DOSYA_YARDIM = ("içeriği UTF-8 dosyadan oku (önce Write ile gecici/ altına yaz; heredoc'lu komut onay kartı çıkarabilir, "
                      "2026-12-02 sınaması)")


def metin_al(a, stdin=True):
    """--metin, --metin-dosya ya da (stdin=True ise) standart girdi; hiçbiri yoksa None."""
    if a.metin is not None:
        return a.metin
    yol = getattr(a, "metin_dosya", None)
    if yol:
        try:
            with open(os.path.expanduser(yol), encoding="utf-8") as f:
                return f.read()
        except (OSError, UnicodeDecodeError) as h:
            hata("--metin-dosya okunamadı: %s (%s)" % (yol, type(h).__name__))
    return sys.stdin.read() if stdin else None


def k_ekle(a):
    govde = metin_al(a)
    k, govde, acik = kayit_hazirla(a, govde)
    kimlik = kayit_yaz(k, govde, a.ham)
    print("kaydedildi: %s%s%s · köken: %s%s" % (kimlik, (" (özgün dosya: " + k["ham"] + ")") if k.get("ham") else "",
                                               (" · durum: " + DURUMLAR[k["durum"]]) if k["durum"] else "", KOKENLER[k["kaynak_turu"]],
                                               "" if acik else " (varsayılan; kendi gözleminse --kaynak-turu gozlem)"))
    return kimlik


# ---------------------------------------------------------------- arama
DURAK_K = {katla(s) for s in DURAK}


def kok(t):
    """Katlanmış sözcüğün sonundaki yaygın çekim eklerini kırpar (en çok iki ek; tek harfli ek yalnız son ek olarak)."""
    for tur in (0, 1):
        ek = next((e for e, enaz in EKLER if t.endswith(e) and len(t) - len(e) >= enaz and (tur == 0 or len(e) > 1)), None)
        if not ek:
            break
        t = t[:-len(ek)]
        if len(ek) == 1:
            break
    return t


def ozel_es_anlam(metin):
    """MAESTRO_HAFIZA_ES_ANLAM → [(ifade, ...), ...]. Gruplar "|", ifadeler "," ile ayrılır (eşim,karım,Büşra|araba,otomobil);
    ikiden az ifadeli grup atılır. Boş ya da bozuk metinde boş liste."""
    gruplar = [tuple(dict.fromkeys(y for y in (" ".join(x.split()) for x in g.split(",")) if katla(y))) for g in str(metin or "").split("|")]
    return [g for g in gruplar if len(g) >= 2]


def _es_hazirla(ozel=None):
    """ES_ANLAM + bu kurulumun grupları (ozel verilmezse ayardan). Özel grup, ortak ifadesi olan hazır grubun YERİNE geçer."""
    sozluk, gruplar = list(ES_ANLAM), []
    for yeni in ozel_es_anlam(ayar.al("MAESTRO_HAFIZA_ES_ANLAM", "") if ozel is None else ozel):
        ifadeler = {katla(x) for x in yeni}
        ayni = [n for n, g in enumerate(sozluk) if g in ES_ANLAM and ifadeler & {katla(x) for x in g}]
        if ayni:
            sozluk = [yeni if n == ayni[0] else g for n, g in enumerate(sozluk) if n not in ayni[1:]]
        else:
            sozluk.append(yeni)
    for grup in sozluk:
        uyeler = [[(t, kok(t)) for t in katla(ifade).split()] for ifade in grup]
        gruplar.append([u for u in uyeler if u])
    return gruplar


ES_GRUPLAR = _es_hazirla()


def _tarihler(sz, an=None):
    """Sözcük listesinde '30 kasım' çiftini ve 'dün' / 'bugün' sözcüğünü ay ve gün sayılarına çevirir (kayıttaki 2026-11-30
    tarihi '2026', '11', '30' diye dizinlenir). Gün başı gece özetiyle aynıdır (04:00)."""
    sonuc, i = [], 0
    while i < len(sz):
        ham, t, _ = sz[i]
        ay = next((n for n, a in enumerate(AYLAR, 1) if i + 1 < len(sz) and sz[i + 1][1].startswith(a)), 0)
        if t.isdigit() and 1 <= int(t) <= 31 and ay:
            sonuc += [(sz[i + 1][0], "%02d" % ay, "%02d" % ay), (ham, "%02d" % int(t), "%02d" % int(t))]
            i += 2
            continue
        if t in GORELI_GUN:
            g = time.localtime((an if an is not None else time.time()) - 4 * 3600 - GORELI_GUN[t] * 86400)
            sonuc += [(ham, "%02d" % g.tm_mon, "%02d" % g.tm_mon), (ham, "%02d" % g.tm_mday, "%02d" % g.tm_mday)]
        elif len(t) >= 2:                      # tek haneli sayı yalnız tarihte anlamlı
            sonuc.append(sz[i])
        i += 1
    return sonuc


def _sozcukler(q):
    """Sorguyu (yazıldığı gibi, katlanmış, kök) üçlülerine ayırır; kesme işaretinden sonraki ek ve durak sözcükleri atılır,
    tarih sözcükleri ay ve gün sayısına çevrilir."""
    q = re.sub(r"(\w)['’‘`´]\w+", r"\1", q)    # SENSEI'yi → SENSEI, Büşra'nın → Büşra
    sonuc = []
    for ham in re.findall(r"\w+", q):
        for t in katla(ham).split():
            if (len(t) >= 2 or t.isdigit()) and t not in DURAK_K:
                sonuc.append((ham, t, kok(t)))
    return _tarihler(sonuc)


def _uyar(t, tk, uye_t, uye_k):
    return t == uye_t or tk == uye_k or (len(uye_k) >= 4 and t.startswith(uye_k))


def _tam_mi(k):
    """Tek sözcüklük terim tam mı aranır: sayı ("20" yılı yakalamasın) ve 3 harften kısa sözcük ("al" alkışı, "ip" iptali
    yakalamasın; TV'de, PC'si gibi ekler kesmeyle ayrıldığı için kısa sözcük dizinde tek başına durur). Gerisi önektir."""
    return k.isdigit() or len(k) < 3


def _terim(uye):
    """FTS5 terimi ve en uzun parçanın boyu: tek sözcük önek (kısa sözcük ve sayı tam), çok sözcük yakınlık (NEAR)."""
    if len(uye) == 1:
        return ('"%s"' if _tam_mi(uye[0][1]) else '"%s"*') % uye[0][1], len(uye[0][1])
    return "NEAR(%s, 2)" % " ".join('"%s"*' % k for _, k in uye), max(len(k) for _, k in uye)


def _yumusak(t, k):
    """Ünsüz yumuşaması: ek kırpılınca kökün sonunda kalan g/b sözlük biçiminde k/p'dir (aralığı → aralık, rengi → renk,
    kitabı → kitap). Döner: sözlük biçimi ya da None. (d/t alınmaz: geçmiş zamanla karışır, kurdu → kurt.)"""
    if k != t and len(k) >= 4 and k[-1] in "gb" and t[len(k)] in "aeiou":
        return k[:-1] + {"g": "k", "b": "p"}[k[-1]]
    return None


def kavramlar(q):
    """Sorguyu kavramlara ayırır: her kavram bir sözcük ya da eş anlam tablosuyla eşleşen bir ifadedir.
    Döner: [{"ad": sorgudaki yazım, "terimler": [(fts, uzunluk)], "kokler": [kök, ...], "es": eş anlamdan mı,
    "uyeler": [[(sözcük, kök), ...], ...] (başlık eşleşmesi için), "kisa": 3 harften kısa, eş anlamsız tek sözcük mü}]"""
    sz, sonuc, i = _sozcukler(q), [], 0
    while i < len(sz):
        en_iyi, n = None, 1
        for grup in ES_GRUPLAR:
            for uye in grup:
                m = len(uye)
                if m >= n and i + m <= len(sz) and all(_uyar(sz[i + j][1], sz[i + j][2], *uye[j]) for j in range(m)):
                    if en_iyi is None or m > n:
                        en_iyi, n = grup, m
        kendi = [(sz[i][1], sz[i][2])] if n == 1 else []
        uyeler = ([kendi] if kendi else []) + (en_iyi or [])
        if kendi and _yumusak(*kendi[0]):
            uyeler.insert(1, [(kendi[0][0], _yumusak(*kendi[0]))])
        sonuc.append({"ad": " ".join(s[0] for s in sz[i:i + n]),
                      "terimler": list(dict.fromkeys(_terim(u) for u in uyeler)),
                      "kokler": list(dict.fromkeys(k for u in uyeler for _, k in u)), "es": bool(en_iyi), "uyeler": uyeler,
                      "kisa": not en_iyi and len(sz[i][2]) < 3 and not sz[i][2].isdigit()})
        i += n
    return sonuc


def _ifade(kv, kisa_at):
    """Kavramın FTS5 ifadesi. kisa_at: 3 harften kısa parçalar atılır; eş anlam tablosundaki kısa sözcükler (tv, pc, apk)
    ve sayılar (tarihin ay ve günü) gürültü değil, seçilmiş sözcük olduğu için kalır."""
    t = [f for f, n in kv["terimler"] if not kisa_at or n >= 3 or kv.get("es") or f.strip('"').isdigit()]
    return "" if not t else t[0] if len(t) == 1 else "(" + " OR ".join(t) + ")"


def sorgu_kur(q, hepsi=True):
    """Sorgunun FTS5 ifadesi: hepsi=True her kavram gerekli; False herhangi biri yeter ve 3 harften kısa parçalar atılır."""
    return (" AND " if hepsi else " OR ").join(x for x in (_ifade(k, not hepsi) for k in kavramlar(q)) if x)


ARSIV_SQL = """SELECT k.id,k.olusturma,k.tur,k.baslik,k.ozet,k.etiketler,k.ham,coalesce(k.durum,''),
  bm25(ara, 0, 6.0, 4.0, 3.0, 1.0) * (CASE WHEN k.tur='nasil' THEN ? ELSE 1.0 END) AS skor,
  coalesce(k.kaynak_turu,''), coalesce(nullif(k.guncelleme,''),k.olusturma,''), coalesce(k.kullanim,0),
  EXISTS(SELECT 1 FROM kayit y WHERE y.yerine_gecer=k.id)
  FROM ara JOIN kayit k ON k.id=ara.id WHERE ara MATCH ? ORDER BY skor LIMIT ?"""


def _satirlar(c, s, nasil, limit):
    try:
        return c.execute(ARSIV_SQL, (nasil, s, limit)).fetchall()
    except sqlite3.OperationalError:
        return []


def _kimlikler(c, s):
    try:
        return {r[0] for r in c.execute("SELECT id FROM ara WHERE ara MATCH ?", (s,))}
    except sqlite3.OperationalError:
        return set()


def _alanda(kv, sozcukler):
    """Kavram (üyelerinden biri) verilen katlanmış sözcüklerde geçiyor mu: tek sözcük önek (kısa ve sayı tam), çok sözcük hepsi."""
    def uyar(k, tam):
        return any(s == k if tam else s.startswith(k) for s in sozcukler)
    return any(uyar(u[0][1], _tam_mi(u[0][1])) if len(u) == 1 else all(uyar(k, False) for _, k in u) for u in kv["uyeler"])


def _arsiv(c, kv_ifade, bag, limit, nasil=1.0, zayif=False, esnek=False):
    """Arşiv satırları (ilk 8 sütun) ve kısmi satırların eksik kavramları ({kimlik: [ad]}).
    kv_ifade: [(kavram, FTS5 ifadesi)]; bag: " AND " (hepsi) ya da " OR " (herhangi biri).
    Son puan = metin puanı (bm25, eksi) × sıralama çarpanı (güven, yenilik, kullanım; yerine yenisi yazılan geride)
      × (1 + BASLIK_AGIRLIK × başlık/etiket kapsamı) × (1 - EKSIK_AGIRLIK × eksik kavram payı).
    esnek ve AND'de, hepsini içeren kayıt varsa ve en az üç ağırlıklı kavram varsa, tek ağırlıklı kavramı eksik kayıtlar da
    aday olur (bm25 aynı ifadelerin OR'uyla hesaplanır; AND'deki değerle aynıdır). Zayıf eşleşmede son puanı en iyinin çok
    gerisinde kalanlar elenir."""
    ifade = bag.join(s for _, s in kv_ifade)
    r = _satirlar(c, ifade, nasil, max(limit * 4, 40))
    if not r:
        return [], {}
    n_top = c.execute("SELECT count(*) FROM ara").fetchone()[0] or 1
    kume = [_kimlikler(c, s) for _, s in kv_ifade]
    # idf (her zaman artı): nadir kavram daha ağır; kısa eş anlamsız sözcük ağırlıksız
    w = [0.0 if kv.get("kisa") else math.log(1 + (n_top - len(k) + 0.5) / (len(k) + 0.5)) for (kv, _), k in zip(kv_ifade, kume)]
    toplam = sum(w)
    if esnek and bag == " AND " and sum(1 for x in w if x > 0) >= 3:
        var = {x[0] for x in r}
        for x in _satirlar(c, " OR ".join(s for _, s in kv_ifade), nasil, KISMI_LIMIT):
            eksik = [a for k, a in zip(kume, w) if a > 0 and x[0] not in k]
            if x[0] not in var and len(eksik) <= 1 and sum(eksik) <= KISMI_ESIK * toplam:
                r.append(x)
                var.add(x[0])
    an, puan, kismi = time.time(), {}, {}
    for x in r:
        p = x[8] * sira_carpani(x[9], x[10], x[11], x[12], an)
        if toplam:
            sozcukler = katla("%s %s" % (x[3] or "", x[5] or "")).split()
            eksik = [j for j, k in enumerate(kume) if x[0] not in k]
            bas = sum(w[j] for j, (kv, _) in enumerate(kv_ifade) if j not in eksik and w[j] and _alanda(kv, sozcukler))
            p *= (1 + BASLIK_AGIRLIK * bas / toplam) * (1 - EKSIK_AGIRLIK * sum(w[j] for j in eksik) / toplam)
            if bag == " AND " and any(w[j] for j in eksik):
                kismi[x[0]] = [kv_ifade[j][0]["ad"] for j in eksik if w[j]]
        puan[x[0]] = p
    if zayif:
        en = min(puan.values())
        r = [x for x in r if puan[x[0]] <= en * ZAYIF_ESIK]
    r.sort(key=lambda x: puan[x[0]])
    r = [x[:8] for x in r[:limit]]
    return r, {x[0]: kismi[x[0]] for x in r if x[0] in kismi}


def _say(c, s):
    try:
        return c.execute("SELECT count(*) FROM ara WHERE ara MATCH ?", (s,)).fetchone()[0]
    except sqlite3.OperationalError:
        return 0


def md_bolumleri(metin):
    """Markdown metnini başlıklarına göre böler: [(bölüm adı, satır no, gövde)]. Alt başlıkta üst başlık da adda yer alır."""
    sonuc, ust, ad, no, govde, kod = [], {}, "", 1, [], False

    def bitir():
        if "".join(govde).strip():
            sonuc.append((ad, no, "\n".join(govde).strip()))

    for i, s in enumerate(metin.split("\n"), 1):
        if s.lstrip().startswith("```"):
            kod = not kod
        m = None if kod else re.match(r"(#{1,4})\s+(.+?)\s*#*\s*$", s)
        if not m:
            govde.append(s)
            continue
        bitir()
        sev = len(m.group(1))
        ust = {k: v for k, v in ust.items() if k < sev}
        ust[sev] = m.group(2)
        ad = " / ".join(ust[k] for k in sorted(ust) if k >= 2) or m.group(2)
        no, govde = i, []
    bitir()
    return sonuc


def dosya_ogeleri():
    """Aranacak dosya bölümleri ve skill'ler: [{"etiket", "baslik", "govde"}]."""
    ogeler = []
    for yol in sorted(glob.glob(os.path.join(KOK, "*.md"))):
        ad = os.path.basename(yol)
        if ad in DOSYA_DISI:
            continue
        try:
            metin = oku_dosya(yol)
        except OSError:
            continue
        for bolum, satir, govde in md_bolumleri(metin):
            ogeler.append({"etiket": "dosya: hafiza/%s%s (satır %d)" % (ad, ", bölüm: " + bolum if bolum else "", satir),
                           "baslik": bolum, "govde": govde})
    for yol in sorted(glob.glob(os.path.join(SKILLER, "*", "SKILL.md"))):
        try:
            metin = oku_dosya(yol)
        except OSError:
            continue
        on = re.match(r"---\n(.*?)\n---\n?(.*)", metin, re.S)
        alan = dict(s.split(":", 1) for s in on.group(1).splitlines() if ":" in s) if on else {}
        ad = alan.get("name", "").strip() or os.path.basename(os.path.dirname(yol))
        bas = re.search(r"^#\s+(.+)$", on.group(2) if on else metin, re.M)
        ogeler.append({"etiket": "skill: " + ad, "baslik": ad + " " + (bas.group(1) if bas else ""),
                       "govde": alan.get("description", "").strip()})
    return ogeler


class DosyaDizini:
    """hafiza/*.md bölümleri ve skill başlıkları için bellekte kurulan küçük FTS5 dizini (arşivle aynı sorgu kuralları)."""

    def __init__(self):
        self.ogeler = dosya_ogeleri()
        self.c = sqlite3.connect(":memory:")
        self.c.execute("CREATE VIRTUAL TABLE d USING fts5(no UNINDEXED, baslik, govde, tokenize='unicode61')")
        self.c.executemany("INSERT INTO d VALUES(?,?,?)", [(i, katla(o["baslik"]), katla(o["govde"])) for i, o in enumerate(self.ogeler)])

    def ara(self, s, limit):
        try:
            r = self.c.execute("SELECT no FROM d WHERE d MATCH ? ORDER BY bm25(d, 0, 4.0, 1.0) LIMIT ?", (s, limit)).fetchall()
        except sqlite3.OperationalError:
            return []
        return [self.ogeler[n] for (n,) in r]

    def say(self, s):
        try:
            return self.c.execute("SELECT count(*) FROM d WHERE d MATCH ?", (s,)).fetchone()[0]
        except sqlite3.OperationalError:
            return 0


def arama_sonuc(c, q, limit, dz=None, dosya_limit=0, esnek=False):
    """Önce her kavramı içerenler (arşiv ve dosyalar). Hiçbiri yoksa zayıf eşleşme: 3 harften kısa parçalar atılır,
    önce sorguda geçip dizinde bulunan kavramların hepsi, sonra herhangi biri aranır. esnek: tek kavramı eksik kayıtlar da
    (kısmi) sıralamaya girer (arama komutu ve sınav; düzeltme, gece özeti ve unut katı kalır).
    Döner: {"r": arşiv satırları, "d": dosya/skill öğeleri, "zayif": bool, "eksik": hiçbir yerde geçmeyen sözcükler,
    "kismi": {kimlik: [eksik kavram]}}."""
    kav = kavramlar(q)
    nasil = NASIL_AGIRLIK if "nasil" in katla(q).split() else 1.0
    bos = {"r": [], "d": [], "zayif": False, "eksik": [], "kismi": {}}

    def bak(kv_ifade, bag, zayif=False):
        r, kismi = _arsiv(c, kv_ifade, bag, limit, nasil, zayif, esnek)
        d = dz.ara(bag.join(s for _, s in kv_ifade), dosya_limit) if dz and dosya_limit else []
        return {"r": r, "d": d, "zayif": zayif, "eksik": [], "kismi": kismi}

    tam = [(k, f) for k, f in ((k, _ifade(k, False)) for k in kav) if f]
    if not tam:
        return bos
    s = bak(tam, " AND ")
    if s["r"] or s["d"]:
        return s
    kisa = [(k, f) for k, f in ((k, _ifade(k, True)) for k in kav) if f]
    var = [(k, f) for k, f in kisa if _say(c, f) or (dz and dz.say(f))]
    eksik = [k["ad"] for k, f in kisa if not any(f == v for _, v in var)]
    for bag in (" AND ", " OR "):
        if var and (bag == " AND " or len(var) > 1):
            s = bak(var, bag, True)
            if s["r"] or s["d"]:
                s["eksik"] = eksik
                return s
    return dict(bos, eksik=eksik)


def arama(c, q, limit, dz=None, dosya_limit=0, esnek=False):
    """arama_sonuc'un kısa biçimi. Döner: (arşiv satırları, dosya/skill öğeleri, zayıf mı, hiçbir yerde geçmeyen sözcükler)."""
    s = arama_sonuc(c, q, limit, dz, dosya_limit, esnek)
    return s["r"], s["d"], s["zayif"], s["eksik"]


def bul(c, q, limit):
    """Yalnız arşivde arar (dosyasız); satırları döner."""
    return arama(c, q, limit)[0]


def _kisalt(s, n=200):
    s = re.sub(r"\s+", " ", s).strip()
    return s if len(s) <= n else s[:n - 1] + "…"


def _parca(govde, kavram_kokleri):
    """Bölümden sorgunun en çok kavramını içeren ilk satır (hiçbiri yoksa ilk satır)."""
    satirlar = [s.strip().lstrip("-*#> \t").replace("**", "") for s in govde.split("\n") if s.strip()]
    puan = lambda s: sum(any(" " + k in " " + katla(s) for k in kokler if len(k) >= 2) for kokler in kavram_kokleri)  # noqa: E731
    en = max(satirlar, key=puan, default="")
    return _kisalt(en if en and puan(en) else (satirlar[0] if satirlar else ""))


def kayit_notlari(c, ids, an=None):
    """Kimlik → {"koken", "notlar"}: aramada ve okumada gösterilen kısa uyarılar (eski, yerine yenisi var, doğrulayıcı yok)."""
    if not ids:
        return {}
    q = ",".join("?" * len(ids))
    yeni = {}
    for eski, kimlik in c.execute("SELECT yerine_gecer, id FROM kayit WHERE yerine_gecer IN (%s) ORDER BY olusturma" % q, list(ids)):
        yeni[eski] = kimlik
    sonuc = {}
    for i, tur, durum, et, sd, dy, koken in c.execute(
            "SELECT id,tur,coalesce(durum,''),coalesce(etiketler,''),coalesce(son_dogrulama,''),coalesce(dogrulayici,''),"
            "coalesce(kaynak_turu,'') FROM kayit WHERE id IN (%s)" % q, list(ids)):
        n = []
        g = bayat_gun(tur, durum, et, sd, an)
        if g is not None:
            n.append("eski: %d gün önce doğrulandı; kullanmadan önce doğrula" % g)
        if i in yeni:
            n.append("yerine yenisi var: %s" % yeni[i])
        if tur == "nasil" and durum == "calisiyor" and not dy:
            n.append("doğrulayıcı yok")
        sonuc[i] = {"koken": koken, "notlar": n}
    return sonuc


def k_ara(a):
    c = db()
    s = arama_sonuc(c, a.sorgu, a.limit, DosyaDizini(), max(2, a.limit // 2), esnek=True)
    r, d, zayif, eksik = s["r"], s["d"], s["zayif"], s["eksik"]
    if not r and not d:
        print("kayıt bulunamadı: %s" % a.sorgu)
        return
    if zayif:
        print("Zayıf eşleşme: sözcüklerin hepsini birlikte içeren kayıt yok; aşağıdakiler yalnız bir kısmını içeriyor%s.\n"
              % ((" (hiç geçmeyen: %s)" % ", ".join(eksik)) if eksik else ""))
    ek = kayit_notlari(c, [x[0] for x in r])
    for i, tarih, tur, baslik, ozet, etiket, ham, durum in r:
        u = ek.get(i, {})
        kismi = "" if zayif or i not in s["kismi"] else "  (kısmi: %s geçmiyor)" % ", ".join("'%s'" % k for k in s["kismi"][i])
        print("%s | %s | %s · %s | %s%s%s%s%s%s\n    %s%s" % (
            i, tarih[:10], tur, KOKENLER.get(u.get("koken"), "?"), ("[%s] " % DURUMLAR[durum]) if durum in DURUMLAR else "", baslik,
            " | ek: " + ham if ham else "", "".join("  (%s)" % n for n in u.get("notlar", [])), "  (zayıf eşleşme)" if zayif else "",
            kismi, ozet, ("  [" + etiket + "]") if etiket else ""))
    if not r:
        print("arşivde kayıt yok: %s" % a.sorgu)
    if d:
        kokler = [kv["kokler"] for kv in kavramlar(a.sorgu)]
        print("\nDosyalar ve skill'ler%s:" % (" (zayıf eşleşme)" if zayif else ""))
        for o in d:
            print("%s\n    %s" % (o["etiket"], _parca(o["govde"], kokler)))
    print("\n%d kayıt%s. Tamamını okumak için: maestro-hafiza oku <id>%s" % (
        len(r), (", %d dosya/skill bölümü" % len(d)) if d else "", "; dosya bölümünü Read ile (satırdan), skill'i Skill aracıyla aç" if d else ""))


# ---------------------------------------------------------------- okuma, güncelleme, doğrulama, silme
def getir(i):
    yerel = "%s/%s.md" % (ILIK, i)
    if os.path.isfile(yerel):
        return oku_dosya(yerel)
    uzak = "%s/notlar/%s.md" % (S3, i)
    metin = rclone("cat", uzak, izin=True).decode("utf-8", "replace")
    if not metin:
        hata(("S3 hatası: %s okunamadı, kayıt depoda duruyor" if depoda_var(uzak) else "kayıt bulunamadı: %s") % i)
    yaz_dosya(yerel, metin)
    return metin


def k_oku(a):
    c = db()
    an = simdi()
    sinir = time.strftime("%Y-%m-%d %H:%M", time.localtime(time.time() - KULLANIM_ARALIK))
    for i in a.id:
        if not re.fullmatch(r"[a-z0-9-]+", i):
            hata("geçersiz kimlik: " + i)
        metin = getir(i)
        k, govde = not_coz(metin)
        c.execute("UPDATE kayit SET erisim=erisim+1, son_erisim=? WHERE id=?", (time.strftime("%Y-%m-%d"), i))
        c.execute("UPDATE kayit SET kullanim=coalesce(kullanim,0)+1, son_kullanim=? WHERE id=? AND (son_kullanim IS NULL OR son_kullanim<=?)",
                  (an, i, sinir))
        for n in kayit_notlari(c, [i]).get(i, {}).get("notlar", []):
            print("not: %s" % n)
        if a.ham:
            if not k.get("ham"):
                hata("bu kaydın özgün dosyası yok")
            os.makedirs(GELEN, exist_ok=True)
            hedef = "%s/%s" % (GELEN, k["ham"])
            rclone("copyto", "%s/ham/%s" % (S3, k["ham"]), hedef)
            print("özgün dosya indirildi: gelen/%s (Read aracıyla açılabilir)" % k["ham"])
        else:
            print(metin if not a.kisa else (govde[:a.kisa] + ("…" if len(govde) > a.kisa else "")))
    c.commit()


def k_guncelle(a):
    yeni = metin_al(a, stdin=False)
    if yeni is None and not sys.stdin.isatty():
        s = sys.stdin.read()
        yeni = s if s.strip() else None
    k, govde = not_coz(getir(a.id))
    if not k:
        hata("kayıt çözülemedi: " + a.id)
    eski_durum, eski_dogrulama = alanlari_bul(k, govde)
    d_son, g_son = son_alanlar(gecmis_ayir(yeni)[0]) if yeni is not None else ("", "")
    yeni_durum, yeni_dogrulama = a.durum or d_son, (a.dogrulama or "").strip() or g_son
    alan_denetle(yeni_durum, yeni_dogrulama)
    acik_koken = getattr(a, "kaynak_turu", None)
    koken = acik_koken or koken_bul(k)
    durum_son, dogrulama_son = yeni_durum or eski_durum, yeni_dogrulama or eski_dogrulama
    dogrulayici = (getattr(a, "dogrulayici", None) or "").strip() or (k.get("dogrulayici") or "")
    tur_son = a.tur or k.get("tur")
    if yeni_durum or acik_koken or a.tur:     # bu çağrı durumu, kökeni ya da türü değiştiriyorsa kapı tam uygulanır
        alan_denetle(durum_son, dogrulama_son, koken, tur_son, dogrulayici, nasil_zorunlu=(yeni_durum == "calisiyor" or a.tur == "nasil"))
    degisti = False
    if yeni is not None:                       # eski metin silinmez: "## Önceki (tarih)" bölümüne taşınır
        simdiki, gecmis = gecmis_ayir(govde)
        yeni_simdiki = gecmis_ayir(yeni)[0]    # yeni metindeki geçmiş bölümlerini araç yönetir
        if yeni_simdiki != simdiki:
            degisti = True
            if simdiki:
                gecmis = [(k.get("guncelleme") or k.get("olusturma") or "?", simdiki)] + gecmis
        govde = gecmis_birlestir(yeni_simdiki, gecmis[:GECMIS_SINIR])
    for alan, deger in (("baslik", a.baslik), ("ozet", a.ozet), ("tur", a.tur)):
        if deger:
            k[alan] = deger
    if a.etiket:
        k["etiketler"] = ", ".join(etiket_listesi(a.etiket))
    k["durum"], k["dogrulama"] = durum_son, dogrulama_son
    k["kaynak_turu"] = koken
    if koken == "dis_icerik":
        k["guven"] = "disaridan"
    if dogrulayici:
        k["dogrulayici"] = dogrulayici[:300]
    if yeni_dogrulama:
        k["son_dogrulama"] = dogrulama_ani(yeni_dogrulama)
    k["guncelleme"] = simdi()
    sakla(k, govde)
    katalog_yaz()
    print("güncellendi: " + a.id + ((" · durum: " + DURUMLAR[k["durum"]]) if k["durum"] else "") + " · köken: " + KOKENLER[koken])
    if degisti and not yeni_durum and eski_durum:
        print("not: durum [%s] korundu; yeni metin yeni bir denemeyi anlatıyorsa --durum ve --dogrulama ile yenile." % DURUMLAR[eski_durum])
    if durum_son == "calisiyor" and koken not in CALISIYOR_KOKEN:
        print("not: köken '%s' ile 'çalışıyor' kural dışı; gördüysen --kaynak-turu gozlem, görmediysen --durum kismen ver." % koken)
    if tur_son == "nasil" and durum_son == "calisiyor" and not dogrulayici:
        print("not: doğrulayıcı yok; işin olduğunu gösteren komutu --dogrulayici ile ekle.")
    return a.id


def k_dogrula(a):
    """Doğrulamayı tazeler: dogrulama metni ve son doğrulama anı (şimdi); kayıt metni değişmez, geçmiş açılmaz."""
    k, govde = not_coz(getir(a.id))
    if not k:
        hata("kayıt çözülemedi: " + a.id)
    dogrulama = (a.dogrulama or "").strip()
    if not dogrulama:
        hata("--dogrulama gerekli: ne zaman ve neyle görüldü")
    eski_durum, _ = alanlari_bul(k, govde)
    durum = a.durum or eski_durum
    koken = a.kaynak_turu or koken_bul(k)
    dogrulayici = (a.dogrulayici or "").strip() or (k.get("dogrulayici") or "")
    alan_denetle(durum, dogrulama, koken, k.get("tur"), dogrulayici)
    k["durum"], k["dogrulama"], k["kaynak_turu"], k["son_dogrulama"] = durum, dogrulama, koken, simdi()
    if koken == "dis_icerik":
        k["guven"] = "disaridan"
    if dogrulayici:
        k["dogrulayici"] = dogrulayici[:300]
    sakla(k, govde)
    print("doğrulandı: %s · son doğrulama: %s%s · köken: %s" % (a.id, k["son_dogrulama"], (" · durum: " + DURUMLAR[durum]) if durum else "",
                                                              KOKENLER[koken]))
    return a.id


def silinen_izini_temizle(c):
    """Silinen kaydın sözleri katalogda ve veritabanı dosyasında kalmaz. Katalog yazılamasa da veritabanı temizlenir; hata yutulmaz."""
    try:
        katalog_yaz()
    finally:
        c.execute("INSERT INTO ara(ara) VALUES('optimize')")
        c.commit()
        c.execute("VACUUM")


def k_unut(a):
    c = db()
    zayif = False
    if a.id:
        r = c.execute("SELECT id,olusturma,tur,baslik,ozet,etiketler,ham,coalesce(durum,'') FROM kayit WHERE id IN (%s)"
                      % ",".join("?" * len(a.id)), a.id).fetchall()
    elif a.sorgu:
        r, _, zayif, _ = arama(c, a.sorgu, 100)
    else:
        hata("--sorgu ya da --id gerekli")
    if not r:
        if a.onayla:                                             # önceki koşu sildi ama temizliği yarıda kaldıysa aynı komut bitirir
            silinen_izini_temizle(c)
        print("eşleşen kayıt yok")
        return
    if zayif:
        print("Zayıf eşleşme: aşağıdakiler sorgunun yalnız bir kısmını içeriyor; silinecekleri tek tek seç.\n")
    for i, tarih, tur, baslik, ozet, etiket, ham, _ in r:
        print("%s | %s | %s%s" % (i, tarih[:10], baslik, " | ek: " + ham if ham else ""))
    if not a.onayla:
        print("\n%d kayıt silinecek. Patron onaylarsa aynı komutu --id ile ve --onayla ekleyerek çalıştır (yalnız onaylanan kimlikleri ver)." % len(r))
        return
    iz = None
    try:
        for i, _, _, _, _, _, ham, _ in r:                       # önce ek, sonra not, en son dizin; her kayıt ayrı işlenir: S3 yarıda düşerse
            if ham:                                              # kalan kayıt aramada görünür ve aynı komut kaldığı yerden bitirir
                rclone("deletefile", "%s/ham/%s" % (S3, ham), izin=True)
            rclone("deletefile", "%s/notlar/%s.md" % (S3, i), izin=True)
            for yol in ["%s/%s.md" % (ILIK, i)] + (["%s/%s" % (GELEN, ham)] if ham else []):
                if os.path.isfile(yol):
                    os.remove(yol)
            c.execute("DELETE FROM kayit WHERE id=?", (i,))
            c.execute("DELETE FROM ara WHERE id=?", (i,))
            if iz is None:                                       # yazma kilidi ağ beklerken tutulmaz
                iz = c.execute("INSERT INTO silinen VALUES(?,?,0)", (time.strftime("%Y-%m-%d %H:%M"), (a.sorgu or "kimlikle")[:80])).lastrowid
            c.execute("UPDATE silinen SET adet=adet+1 WHERE rowid=?", (iz,))
            c.commit()
    finally:
        c.rollback()                                         # hatayla kesilen kaydın yarım işlemi: kayıt dizinde kalır, aynı komut bitirir
        if iz is not None:
            silinen_izini_temizle(c)
    print("\n%d kayıt silindi: S3'teki not ve özgün dosya, yerel kopya ve dizin satırı. Katalog yenilendi." % len(r))
    print("Not: bu konu geçmiş sohbet dökümlerinde ve gece yedeklerinde en çok saklama süresi kadar kalabilir.")


# ---------------------------------------------------------------- düzeltmeden öğrenme
def duzeltme_mi(etiketler):
    return DUZELTME_ETIKET in etiket_listesi(etiketler)


def duzeltme_bul(c, konu):
    """Aynı konudaki en uygun, yerine yenisi yazılmamış düzeltme kaydı: (kimlik, tekrar) ya da None. Bulanık eşleşme
    arama kurallarıyladır (ek kırpma, eş anlam); yalnız tam eşleşme sayılır, zayıf eşleşme ayrı konu demektir."""
    r, _, zayif, _ = arama(c, konu, 10)
    if zayif:
        return None
    for satir in r:
        x = c.execute("SELECT id, coalesce(tekrar,0), etiketler, tur FROM kayit k WHERE id=? AND NOT EXISTS("
                      "SELECT 1 FROM kayit y WHERE y.yerine_gecer=k.id)", (satir[0],)).fetchone()
        if x and x[3] == "tercih" and duzeltme_mi(x[2]):
            return x[0], max(1, x[1])
    return None


def k_duzeltme(a):
    konu, yanlis, dogru = (a.konu or "").strip(), (a.yanlis or "").strip(), (a.dogru or "").strip()
    if not konu or not dogru:
        hata("--konu ve --dogru gerekli")
    c = db()
    onceki = None if a.ayri else duzeltme_bul(c, konu)
    tekrar = onceki[1] + 1 if onceki else 1
    durum = "etkin" if (onceki or a.teyit) else "aday"
    an = simdi()
    metin = "Konu: %s\nYanlış (ne yaptım): %s\nDoğru (patron ne istiyor): %s" % (konu, yanlis or "-", dogru)
    if onceki:
        metin += "\n\nAynı konuda önceki düzeltme: %s (bu, %d. düzeltme)." % (onceki[0], tekrar)
    k = {"baslik": ("Düzeltme: " + konu)[:120], "tur": "tercih",
         "etiketler": ", ".join(dict.fromkeys([DUZELTME_ETIKET] + etiket_listesi(a.etiket))),
         "ozet": _kisalt("Doğrusu: %s%s" % (dogru, (" (yanlış: %s)" % yanlis) if yanlis else ""), 240), "durum": durum,
         "dogrulama": "%s, patronun düzeltmesi%s" % (an, " ve teyidi" if a.teyit else (", aynı konuda %d. kez" % tekrar if onceki else "")),
         "son_dogrulama": an, "kaynak": "sohbet", "guven": "patron", "kaynak_turu": "patron_soyledi", "tekrar": str(tekrar),
         "olusturma": an, "guncelleme": an}
    if onceki:
        k["yerine_gecer"] = onceki[0]
    kimlik = kayit_yaz(k, metin)
    print("düzeltme kaydedildi: %s · durum: %s · tekrar: %d%s" % (kimlik, durum, tekrar, (" · yerine geçtiği: " + onceki[0]) if onceki else ""))
    if durum == "etkin":
        print("etkin: hafiza/duzeltmeler.md dosyasına yazıldı (her oturumda yüklenir).")
    else:
        print("aday: aynı konuda ikinci düzeltme gelirse ya da patron açıkça teyit ederse (--teyit) etkin olur.")
    return kimlik


def duzeltmeler_yaz(c):
    """Etkin ve yerine yenisi yazılmamış düzeltmeler → hafiza/duzeltmeler.md (en çok DUZELTME_SINIR karakter): en yeni
    DUZELTME_EN_YENI tanesi her zaman, kalanı tekrar sayısına göre. Dosya yalnız içerik değişince yazılır."""
    satirlar = [r for r in c.execute(
        "SELECT id, baslik, ozet, olusturma, coalesce(tekrar,1), etiketler FROM kayit k WHERE tur='tercih' AND durum='etkin' "
        "AND NOT EXISTS(SELECT 1 FROM kayit y WHERE y.yerine_gecer=k.id) ORDER BY olusturma DESC, rowid DESC").fetchall() if duzeltme_mi(r[5])]
    sira = satirlar[:DUZELTME_EN_YENI] + sorted(satirlar[DUZELTME_EN_YENI:], key=lambda r: (r[4], r[3]), reverse=True)
    bas = ("# Düzeltmeler\n\nPatronun düzelttiği ve teyitli (etkin) davranışlarım; bunlara her zaman uyarım. Bu dosyayı "
           "`maestro-hafiza duzeltme` yazar; elle düzenlenmez.\n\n")
    govde, kalan = [], 0
    for i, baslik, ozet, tarih, tekrar, _ in sira:
        s = "- **%s**: %s (%s%s)" % (re.sub(r"^Düzeltme:\s*", "", baslik), ozet, tarih[:10], ", %d kez" % tekrar if tekrar > 1 else "")
        if len(bas) + sum(len(x) + 1 for x in govde) + len(s) + 80 > DUZELTME_SINIR:
            kalan += 1
            continue
        govde.append(s)
    if kalan:
        govde.append("- … ve %d düzeltme daha: `maestro-hafiza ara \"düzeltme\"`" % kalan)
    metin = bas + ("\n".join(govde) if govde else "Henüz etkin düzeltme yok.") + "\n"
    try:
        if os.path.isfile(DUZELTMELER) and oku_dosya(DUZELTMELER) == metin:
            return
        os.makedirs(KOK, exist_ok=True)
        yaz_dosya(DUZELTMELER, metin)
    except OSError as e:
        print("uyarı: duzeltmeler.md yazılamadı: %s" % e, file=sys.stderr)


# ---------------------------------------------------------------- aday kuyruğu
def aday_yaz(c, k, govde, yazan, hedef="", notu=""):
    for _ in range(8):
        import hashlib
        kimlik = "a%s-%s" % (time.strftime("%Y%m%d"), hashlib.sha256((k["baslik"] + govde + repr(time.time())).encode()).hexdigest()[:4])
        if not c.execute("SELECT 1 FROM adaylar WHERE id=?", (kimlik,)).fetchone():
            break
    c.execute("INSERT INTO adaylar(id,olusturma,yazan,karar,hedef,baslik,notu,alanlar,govde) VALUES(?,?,?,?,?,?,?,?,?)",
              (kimlik, simdi(), (yazan or "belirsiz")[:40], "bekliyor", hedef or "", k["baslik"], notu or "", json.dumps(k, ensure_ascii=False), govde))
    c.commit()
    katalog_yaz()
    return kimlik


def k_aday_ekle(a):
    if getattr(a, "ham", None):
        hata("özgün dosyalı kayıt aday olarak yazılamaz; dosyayı ana oturum saklar")
    c = db()
    if a.hedef and not c.execute("SELECT 1 FROM kayit WHERE id=?", (a.hedef,)).fetchone():
        hata("hedef kayıt yok: %s (güncelleme önerisi var olan bir kayda yapılır)" % a.hedef)
    govde = metin_al(a)
    k, govde, acik = kayit_hazirla(a, govde)
    kimlik = aday_yaz(c, k, govde, a.yazan, a.hedef, a.notu)
    print("aday yazıldı: %s (arşive girmedi; onay bekliyor)%s · köken: %s%s" % (
        kimlik, (" · güncelleme önerisi: " + a.hedef) if a.hedef else "", KOKENLER[k["kaynak_turu"]], "" if acik else " (varsayılan)"))
    return kimlik


def _aday(c, kimlik, karar="bekliyor"):
    r = c.execute("SELECT id,olusturma,yazan,karar,karar_tarihi,kayit,hedef,baslik,notu,neden,alanlar,govde FROM adaylar WHERE id=?",
                  (kimlik,)).fetchone()
    if not r:
        hata("aday yok: " + kimlik)
    d = dict(zip(("id", "olusturma", "yazan", "karar", "karar_tarihi", "kayit", "hedef", "baslik", "notu", "neden", "alanlar", "govde"), r))
    d["alanlar"] = json.loads(d["alanlar"] or "{}")
    if karar and d["karar"] != karar:
        hata("aday %s zaten %s (%s)" % (kimlik, d["karar"], d["karar_tarihi"] or ""))
    return d


def _aday_satiri(d):
    k = d["alanlar"]
    return "%s | %s | %s | %s · %s | %s%s%s%s\n    %s" % (
        d["id"], d["olusturma"], d["yazan"], k.get("tur", "?"), KOKENLER.get(k.get("kaynak_turu"), "?"),
        ("[%s] " % DURUMLAR[k["durum"]]) if k.get("durum") in DURUMLAR else "", d["baslik"],
        ("  (güncelleme önerisi: %s)" % d["hedef"]) if d["hedef"] else "",
        ("  [%s%s]" % (d["karar"], (" → " + d["kayit"]) if d["kayit"] else "")) if d["karar"] != "bekliyor" else "",
        k.get("ozet", "") + (("\n    not: " + d["notu"]) if d["notu"] else ""))


def k_aday_liste(a):
    c = db()
    q = "SELECT id FROM adaylar%s ORDER BY olusturma" % ("" if a.hepsi else " WHERE karar='bekliyor'")
    ids = [r[0] for r in c.execute(q)]
    if not ids:
        print("bekleyen aday yok" if not a.hepsi else "aday yok")
        return
    for i in ids:
        print(_aday_satiri(_aday(c, i, None)))
    n = c.execute("SELECT count(*) FROM adaylar WHERE karar='bekliyor'").fetchone()[0]
    print("\n%d bekleyen aday. Uygun bir anda patrona sor: isterse `maestro-hafiza aday onayla <id>`, istemezse `aday reddet <id>`; "
          "tamamı için `aday oku <id>`." % n)


def k_aday_oku(a):
    c = db()
    d = _aday(c, a.id, None)
    print(_aday_satiri(d))
    k = d["alanlar"]
    for alan in ("etiketler", "dogrulama", "dogrulayici"):
        if k.get(alan):
            print("%s: %s" % (alan, k[alan]))
    if d["neden"]:
        print("ret nedeni: " + d["neden"])
    print("\n" + d["govde"].strip())


def k_aday_onayla(a):
    c = db()
    d = _aday(c, a.id)
    k, govde = d["alanlar"], d["govde"]
    for alan in ("baslik", "ozet", "tur", "durum"):
        if getattr(a, alan, None):
            k[alan] = getattr(a, alan)
    if a.etiket:
        k["etiketler"] = ", ".join(etiket_listesi(a.etiket))
    if a.kaynak_turu:
        k["kaynak_turu"] = a.kaynak_turu
        k["guven"] = "disaridan" if a.kaynak_turu == "dis_icerik" else ("patron" if k.get("guven") == "disaridan" else k.get("guven", "patron"))
    if a.dogrulama:
        k["dogrulama"], k["son_dogrulama"] = a.dogrulama.strip(), dogrulama_ani(a.dogrulama)
    if a.dogrulayici:
        k["dogrulayici"] = a.dogrulayici.strip()[:300]
    an = simdi()
    if d["hedef"]:
        if not c.execute("SELECT 1 FROM kayit WHERE id=?", (d["hedef"],)).fetchone():
            hata("hedef kayıt artık yok: %s; adayı reddet ya da yeni kayıt olarak yaz" % d["hedef"])
        simdiki = gecmis_ayir(not_coz(getir(d["hedef"]))[1])[0]
        ek = "%s\n\n## Ek (%s, %s önerisi)\n\n%s" % (simdiki, an[:10], d["yazan"], govde.strip())
        kayit = _guncelle(d["hedef"], ek, durum=a.durum, dogrulama=a.dogrulama, kaynak_turu=a.kaynak_turu, dogrulayici=a.dogrulayici)
    else:
        alan_denetle(k.get("durum", ""), k.get("dogrulama", ""), koken_bul(k), k.get("tur"), k.get("dogrulayici"))
        k["olusturma"] = k["guncelleme"] = an
        k["aday"] = "%s (%s, %s)" % (d["id"], d["yazan"], d["olusturma"])
        k.pop("id", None)
        kayit = kayit_yaz(k, govde)
    c = db()
    c.execute("UPDATE adaylar SET karar='onaylandi', karar_tarihi=?, kayit=? WHERE id=?", (an, kayit, d["id"]))
    c.commit()
    katalog_yaz()
    print("onaylandı: %s → arşive %s: %s" % (d["id"], "eklendi (güncelleme)" if d["hedef"] else "yazıldı", kayit))
    return kayit


def k_aday_reddet(a):
    c = db()
    d = _aday(c, a.id)
    c.execute("UPDATE adaylar SET karar='reddedildi', karar_tarihi=?, neden=? WHERE id=?", (simdi(), (a.neden or "")[:300], d["id"]))
    c.commit()
    katalog_yaz()
    print("reddedildi: %s (%s); arşive yazılmadı. Aday %d gün sonra temizlenir." % (d["id"], d["baslik"], ADAY_ESKIME_GUN))


def aday_temizle(gun):
    """Bekleyen dahil, `gun` günden eski adayları siler; {karar: adet} döner."""
    c = db()
    esik = time.strftime("%Y-%m-%d %H:%M", time.localtime(time.time() - gun * 86400))
    sayim = dict(c.execute("SELECT karar, count(*) FROM adaylar WHERE olusturma<? GROUP BY karar", (esik,)).fetchall())
    if sayim:
        c.execute("DELETE FROM adaylar WHERE olusturma<?", (esik,))
        c.commit()
        katalog_yaz()
    return sayim


def k_aday_temizle(a):
    s = aday_temizle(a.gun)
    print("aday temizliği (%d günden eski): %s" % (a.gun, ", ".join("%s %d" % x for x in sorted(s.items())) if s else "silinecek aday yok"))


# ---------------------------------------------------------------- katalog ve bakım
def katalog_yaz():
    c = db()
    toplam = c.execute("SELECT count(*), min(olusturma), max(olusturma) FROM kayit").fetchone()
    bekleyen = c.execute("SELECT count(*) FROM adaylar WHERE karar='bekliyor'").fetchone()[0]
    satirlar = ["# Hafıza kataloğu", "",
                "Bu dosya uzun süreli hafızanın içindekiler sayfasıdır; kayıtların kendisi S3 arşivindedir.",
                "Eski bir konu sorulduğunda: `maestro-hafiza ara \"<anahtar sözcükler>\"` → ilgili kimlik için `maestro-hafiza oku <id>`.", ""]
    if bekleyen:
        satirlar += ["**Bekleyen aday: %d** (alt ajan ya da gece özeti önerisi; arşive girmedi). Uygun bir anda patrona sor: "
                     "`maestro-hafiza aday liste`, onay → `aday onayla <id>`, ret → `aday reddet <id>`." % bekleyen, ""]
    if not toplam[0]:
        satirlar.append("Henüz kayıt yok.")
    else:
        satirlar.append("Toplam %d kayıt (%s → %s)." % (toplam[0], toplam[1][:10], toplam[2][:10]))
        etiketler = {}
        for i, baslik, etiket, tarih in c.execute("SELECT id,baslik,etiketler,olusturma FROM kayit ORDER BY olusturma DESC"):
            for e in [x.strip() for x in etiket.split(",") if x.strip()] or ["etiketsiz"]:
                d = etiketler.setdefault(e, {"n": 0, "ilk": tarih, "son": tarih, "ornek": []})
                d["n"] += 1
                d["ilk"] = min(d["ilk"], tarih)
                d["son"] = max(d["son"], tarih)
                if len(d["ornek"]) < 3:
                    d["ornek"].append(baslik)
        satirlar += ["", "## Konular", ""]
        for e, d in sorted(etiketler.items(), key=lambda x: (-x[1]["n"], x[0])):
            satirlar.append("- **%s** (%d; %s → %s): %s" % (e, d["n"], d["ilk"][:7], d["son"][:7], "; ".join(d["ornek"])))
        satirlar += ["", "## Son kayıtlar", ""]
        for i, tarih, tur, baslik in c.execute("SELECT id,olusturma,tur,baslik FROM kayit ORDER BY olusturma DESC LIMIT 8"):
            satirlar.append("- %s · %s · %s (`%s`)" % (tarih[:10], tur, baslik, i))
    metin = "\n".join(satirlar)
    if len(metin) > KATALOG_SINIR:          # bütçeyi aşarsa en az kayıtlı konular tek satırda toplanır
        bas, son = metin.split("## Konular")[0], "## Son kayıtlar" + metin.split("## Son kayıtlar")[1]
        konular = [s for s in metin.split("## Konular")[1].split("## Son kayıtlar")[0].strip().split("\n") if s]
        tut = []
        while konular and len(bas) + len(son) + sum(len(x) + 1 for x in tut) + len(konular[0]) < KATALOG_SINIR - 300:
            tut.append(konular.pop(0))
        kalan = ", ".join(re.sub(r"^- \*\*(.+?)\*\* \((\d+).*", r"\1 (\2)", s) for s in konular)
        metin = bas + "## Konular\n\n" + "\n".join(tut) + ("\n- Diğer konular: " + kalan[:1200] if kalan else "") + "\n\n" + son
    yaz_dosya(KATALOG, metin + "\n")
    duzeltmeler_yaz(c)


def k_katalog(a):
    katalog_yaz()
    print(oku_dosya(KATALOG))


def bayat_kayitlar(c, an=None):
    """Ömrü geçmiş kayıtlar: [(gün, kimlik, başlık)], en eskisi önce."""
    r = []
    for i, baslik, tur, durum, et, sd in c.execute(
            "SELECT id,baslik,tur,coalesce(durum,''),coalesce(etiketler,''),coalesce(son_dogrulama,'') FROM kayit"):
        g = bayat_gun(tur, durum, et, sd, an)
        if g is not None:
            r.append((g, i, baslik))
    return sorted(r, reverse=True)


def k_durum(a):
    c = db()
    n, boyut = c.execute("SELECT count(*), coalesce(sum(boyut),0) FROM kayit").fetchone()
    ekli = c.execute("SELECT count(*) FROM kayit WHERE ham!=''").fetchone()[0]
    sil = c.execute("SELECT coalesce(sum(adet),0), count(*) FROM silinen").fetchone()
    ilik = len([f for f in os.listdir(ILIK) if f.endswith(".md")])
    print("kayıt: %d (özgün dosyalı: %d) · arşiv metni: %.1f KB · yerel dizin: %.1f KB · yerel kopya: %d · katalog: %d karakter · silinen: %d kayıt (%d işlem)" % (
        n, ekli, boyut / 1024, os.path.getsize(DB) / 1024, ilik, os.path.getsize(KATALOG) if os.path.isfile(KATALOG) else 0, sil[0], sil[1]))
    for tur, adet in c.execute("SELECT tur, count(*) FROM kayit GROUP BY tur ORDER BY 2 DESC"):
        print("  %s: %d" % (tur, adet))
    sayim = dict(c.execute("SELECT coalesce(durum,''), count(*) FROM kayit GROUP BY 1").fetchall())
    print("durum: " + " · ".join("%s %d" % (DURUMLAR.get(d, "belirtilmemiş"), sayim.get(d, 0)) for d in list(DURUMLAR) + [""] if sayim.get(d) or d in DURUM_SECIM or d == ""))
    koken = dict(c.execute("SELECT coalesce(kaynak_turu,''), count(*) FROM kayit GROUP BY 1").fetchall())
    print("köken: " + " · ".join("%s %d" % (KOKENLER[x], koken.get(x, 0)) for x in KOKENLER))
    kural = c.execute("SELECT count(*) FROM kayit WHERE durum='calisiyor' AND kaynak_turu NOT IN (%s)" % ",".join("?" * len(CALISIYOR_KOKEN)),
                      CALISIYOR_KOKEN).fetchone()[0]
    dsiz = c.execute("SELECT count(*) FROM kayit WHERE tur='nasil' AND durum='calisiyor' AND coalesce(dogrulayici,'')=''").fetchone()[0]
    bayat = bayat_kayitlar(c)
    print("bayat (ömrü geçmiş): %d · doğrulayıcısız çalışan 'nasil': %d · köken kuralı dışında 'çalışıyor': %d · en çok kullanılan: %s" % (
        len(bayat), dsiz, kural, ", ".join("%s (%d)" % (b[:40], k) for b, k in c.execute(
            "SELECT baslik, kullanim FROM kayit WHERE kullanim>0 ORDER BY kullanim DESC LIMIT 3")) or "-"))
    ad = dict(c.execute("SELECT karar, count(*) FROM adaylar GROUP BY karar").fetchall())
    dz = dict(c.execute("SELECT coalesce(durum,''), count(*) FROM kayit WHERE tur='tercih' AND (', '||etiketler||',') LIKE ? GROUP BY 1",
                        ("%, " + DUZELTME_ETIKET + ",%",)).fetchall())
    print("aday: %d bekliyor, %d onaylandı, %d reddedildi · düzeltme: %d etkin, %d aday" % (
        ad.get("bekliyor", 0), ad.get("onaylandi", 0), ad.get("reddedildi", 0), dz.get("etkin", 0), dz.get("aday", 0)))


def k_sinav(a):
    import hafiza_sinav as hs
    c = db()
    s = hs.kos(c, lambda q, n: arama(c, q, n, esnek=True)[0], hs.yukle(a.veri) if a.veri else hs.yukle())
    esik = a.esik if a.esik is not None else hs.ESIK_ILK3
    s["esik_ilk3"] = esik
    print(json.dumps(s, ensure_ascii=False, indent=1) if a.json else hs.rapor(s, esik))
    if not s["sayilan"] or s["oran3"] < esik:
        sys.exit(1)


def k_bakim(a):
    """Gece bakımı: eski yerel kopyaları ve gelen dosyaları temizler, dizinin dökümünü S3'e yazar, kataloğu yeniler."""
    simdi_, silinen = time.time(), 0
    for klasor, gun in ((ILIK, 30), (GELEN, 7)):
        if os.path.isdir(klasor):
            for f in os.listdir(klasor):
                yol = os.path.join(klasor, f)
                if os.path.isfile(yol) and simdi_ - os.path.getmtime(yol) > gun * 86400:
                    os.remove(yol)
                    silinen += 1
    c = db()
    alanlar = ("id", "baslik", "tur", "etiketler", "ozet", "kaynak", "olusturma", "ham", "durum", "dogrulama", "kaynak_turu", "son_dogrulama",
               "dogrulayici", "yerine_gecer", "tekrar", "kullanim")
    dokum = "\n".join(json.dumps(dict(zip(alanlar, r)), ensure_ascii=False)
                      for r in c.execute("SELECT %s FROM kayit ORDER BY olusturma" % ",".join(alanlar)))
    rclone("rcat", S3 + "/katalog/dizin.jsonl", girdi=(dokum + "\n").encode())
    aday_alan = ("id", "olusturma", "yazan", "karar", "karar_tarihi", "kayit", "hedef", "baslik", "notu", "neden", "alanlar", "govde")
    aday_dokum = "\n".join(json.dumps(dict(zip(aday_alan, r)), ensure_ascii=False)
                           for r in c.execute("SELECT %s FROM adaylar ORDER BY olusturma" % ",".join(aday_alan)))
    rclone("rcat", S3 + "/katalog/adaylar.jsonl", girdi=(aday_dokum + "\n").encode())
    katalog_yaz()
    rclone("copyto", KATALOG, S3 + "/katalog/KATALOG.md")
    print("bakım tamam: %d eski yerel dosya silindi, dizin ve aday dökümü ve katalog S3'e yazıldı" % silinen)
    # Ek adımlar (2026-12-01): hiçbiri asıl bakımı bozmaz; hata günlüğe uyarı olarak düşer.
    for ad, is_ in (("sistem haritası denetimi", sistem_haritasi_denetle), ("gece özeti", gece_ozeti_bakim),
                    ("aday temizliği", aday_bakim), ("bayat kayıt sayımı", bayat_bakim), ("hafıza sınavı", sinav_bakim),
                    ("kalıp taraması", kalip_bakim)):
        try:
            is_()
        except SystemExit as e:
            print("uyarı: %s yarıda kaldı (%s)" % (ad, e.code), file=sys.stderr)
        except Exception as e:  # noqa: BLE001
            print("uyarı: %s yapılamadı: %s: %s" % (ad, type(e).__name__, e), file=sys.stderr)


def aday_bakim():
    s = aday_temizle(ADAY_ESKIME_GUN)
    n = db().execute("SELECT count(*) FROM adaylar WHERE karar='bekliyor'").fetchone()[0]
    print("aday: %d bekliyor; temizlenen (%d günden eski): %s" % (n, ADAY_ESKIME_GUN, ", ".join("%s %d" % x for x in sorted(s.items())) or "0"))


def bayat_bakim():
    b = bayat_kayitlar(db())
    print("bayat kayıt: %d%s" % (len(b), (" (en eski: %s)" % "; ".join("%s, %d gün" % (bas[:50], g) for g, _, bas in b[:3])) if b else ""))


def kalip_bakim():
    """Kayıtsız öğrenme (Aşama 3.1, 2026-12-11): tur günlüğünden tekrar eden araç dizileri → rutin / beceri ADAYI (kalip.py).
    Kendiliğinden kayıt yok; çıktı hafiza/bekleyen.md'de [gece-bakimi:kalip] satırı. Kapatmak: ops.env MAESTRO_KALIP=0."""
    if ayar.al("MAESTRO_KALIP", "1").strip().lower() in ("0", "hayir", "hayır", "false", "kapali", "kapalı"):
        print("kalıp taraması kapalı (MAESTRO_KALIP=0)")
        return
    import kalip
    kalip.tara()


def sinav_bakim():
    import hafiza_sinav as hs
    c = db()
    s = hs.kos(c, lambda q, n: arama(c, q, n, esnek=True)[0], hs.yukle())
    print(hs.rapor(s, hs.ESIK_ILK3, kisa=True))


# ---------------------------------------------------------------- gece özeti ve sistem haritası (2026-12-01)
def gece_ozeti_bakim():
    if ayar.al("MAESTRO_GECE_OZET", "1").strip().lower() in ("0", "hayir", "hayır", "false", "kapali", "kapalı"):
        print("gece özeti kapalı (MAESTRO_GECE_OZET=0)")
        return
    gece_ozeti()


def _ad_alanlari(alanlar):
    return argparse.Namespace(baslik=alanlar["baslik"], tur=alanlar["tur"], etiket=alanlar.get("etiket", ""), ozet=alanlar.get("ozet", ""),
                              kaynak="sistem", guven="patron", ham=None, durum=alanlar.get("durum") or None,
                              dogrulama=alanlar.get("dogrulama") or None, metin=alanlar["metin"],
                              kaynak_turu=alanlar.get("kaynak_turu") or None, onkosul=None, adimlar=None, dogrulayici=None)


def _ekle(alanlar):
    return k_ekle(_ad_alanlari(alanlar))


def _guncelle(kimlik, metin, ozet=None, durum=None, dogrulama=None, kaynak_turu=None, dogrulayici=None):
    a = argparse.Namespace(id=kimlik, baslik=None, ozet=ozet, etiket=None, metin=metin, tur=None, durum=durum, dogrulama=dogrulama,
                           kaynak_turu=kaynak_turu, dogrulayici=dogrulayici)
    return k_guncelle(a)


def gece_ozeti(gun=None, kuru=False, zorla=False, yalniz_dokum=False, cagir=None):
    """Son günün oturum kayıtlarından günün olayları (gün kimlikli tek "olay" kaydı, doğrudan arşive) ve kaçan kalıcı bilgiler
    (aday kuyruğuna; son 48 saatte aynı konuda kayıt ya da aynı öneriyle bekleyen aday varsa atla). Ayrıntı: gece_ozet.py.
    kuru: ne yazılacağını göster, yazma."""
    import gece_ozet as go
    gun = gun or go.varsayilan_gun()
    if not re.fullmatch(r"\d{4}-\d\d-\d\d", gun):
        hata("gün YYYY-AA-GG olmalı: " + gun)
    bas, bit = go.pencere(gun)
    durum_yolu = DIZIN + "/gece-ozet.json"
    os.makedirs(DIZIN, exist_ok=True)
    try:
        with open(durum_yolu, encoding="utf-8") as f:
            yapilan = json.load(f)
    except (OSError, ValueError):
        yapilan = {}
    if not (kuru or zorla or yalniz_dokum) and gun in (yapilan.get("gunler") or {}):
        print("gece özeti: %s zaten yapıldı (%s); yeniden yapmak için --zorla" % (gun, yapilan["gunler"][gun]))
        return
    turlar = go.turlari_topla(go.OTURUM_DIZINI, bas, bit)
    sozler = [t for t in turlar if not t["kapanis"]]
    metin, atilan = go.dokum(turlar)
    print("gece özeti %s (%s → %s): %d söz, %d kapanış turu, döküm %d karakter%s" % (
        gun, time.strftime("%d.%m %H:%M", time.localtime(bas)), time.strftime("%d.%m %H:%M", time.localtime(bit)), len(sozler),
        len(turlar) - len(sozler), len(metin), (", en eski %d tur sığmadı" % atilan) if atilan else ""))
    if yalniz_dokum:
        print(metin)
        return
    if bit > time.time():
        print("not: gün penceresi henüz bitmedi; özet eksik olabilir")

    def isaretle(ozet):
        if kuru:
            return
        g = yapilan.setdefault("gunler", {})
        g[gun] = "%s · %s" % (time.strftime("%Y-%m-%d %H:%M"), ozet)
        for eski in sorted(g)[:-60]:
            g.pop(eski, None)
        yaz_dosya(durum_yolu, json.dumps(yapilan, ensure_ascii=False, indent=1))
    if not sozler:
        print("gece özeti: bu günde patron sözü yok; model çağrılmadı")
        isaretle("söz yok")
        return
    c = db()
    mevcut = [dict(zip(("id", "baslik", "tur", "ozet", "olusturma", "guncelleme"), r)) for r in c.execute(
        "SELECT id,baslik,tur,ozet,olusturma,guncelleme FROM kayit WHERE baslik NOT LIKE ? "
        "ORDER BY max(coalesce(olusturma,''),coalesce(guncelleme,'')) DESC LIMIT ?", (go.OLAY_ONEK + "%", go.MEVCUT_EN_COK))]
    yanit, maliyet = (cagir or go.claude_cagir)(go.istem(gun, metin, mevcut))
    s = go.yanit_coz(yanit)
    esik = time.strftime("%Y-%m-%d %H:%M", time.localtime(time.time() - 48 * 3600))

    def yakin_kayit(k):
        r, _, zayif, _ = arama(c, k["arama"], 5)
        if zayif:
            return None
        for satir in r:
            g = c.execute("SELECT coalesce(guncelleme,''), baslik FROM kayit WHERE id=?", (satir[0],)).fetchone() or ("", "")
            if not str(g[1]).startswith(go.OLAY_ONEK) and max(satir[1] or "", g[0]) >= esik:   # günlük olay kaydı sayılmaz
                return satir[0]
        return None

    def bekleyen_aday(k):
        if k["islem"] == "guncelle":
            r = c.execute("SELECT id FROM adaylar WHERE karar='bekliyor' AND hedef=? AND govde=?", (k["id"], k["metin"])).fetchone()
        else:
            r = c.execute("SELECT id FROM adaylar WHERE karar='bekliyor' AND hedef='' AND baslik=?", (k["baslik"],)).fetchone()
        return r[0] if r else None
    plan = go.kararlar(s["kalici"], {r[0] for r in c.execute("SELECT id FROM kayit")}, yakin_kayit, bekleyen_aday)
    olay = go.olay_kaydi(gun, s["olaylar"], soz_sayisi=len(sozler)) if s["olaylar"] else None
    eski_olay = c.execute("SELECT id FROM kayit WHERE baslik=? AND tur='olay'", (olay["baslik"],)).fetchone() if olay else None
    print("model: %s · maliyet %.4f USD · %d olay · %d kalıcı öneri" % (go.MODEL, maliyet, len(s["olaylar"]), len(s["kalici"])))
    if olay:
        print("\n[%s] %s\n%s" % ("güncelle " + eski_olay[0] if eski_olay else "ekle", olay["baslik"], olay["metin"]))
    for islem, k, neden in plan:
        print("\n[%s%s] %s (%s, %s; etiket: %s)%s\n  özet: %s\n  metin: %s" % (
            "atla" if islem == "atla" else "aday " + islem, (" " + k["id"]) if islem == "guncelle" else "", k["baslik"], k["tur"], k["durum"],
            k["etiket"], ("\n  neden: " + neden) if neden else "", k["ozet"], k["metin"]))
    if kuru:
        print("\n(kuru çalıştırma: hiçbir şey yazılmadı)")
        return
    yazilan, aday, hatali = [], [], 0
    if olay:
        try:
            if eski_olay:
                yazilan.append(("güncellendi", _guncelle(eski_olay[0], olay["metin"], ozet=olay["ozet"])))
            else:
                yazilan.append(("eklendi", _ekle(dict(olay, kaynak_turu="cikarim"))))
        except SystemExit:
            hatali += 1
    for islem, k, neden in plan:
        if islem == "atla":
            continue
        try:
            notu = ""
            if k["durum"] == "calisiyor":         # gece özeti çıkarımdır: "çalışıyor" ancak onaylayan gözlemle verebilir
                notu = "Gece özeti 'çalışıyor' önerdi (doğrulama: %s). Kendin gördüysen onaylarken --kaynak-turu gozlem --durum calisiyor ver." % (
                    k["dogrulama"] or "-")
                k = dict(k, durum="kismen")
            alanlar = dict(k, kaynak_turu="cikarim")
            ka, govde, _ = kayit_hazirla(_ad_alanlari(alanlar), k["metin"])
            aday.append(aday_yaz(c, ka, govde, "gece-ozeti", hedef=k["id"] if islem == "guncelle" else "", notu=notu))
        except SystemExit:
            hatali += 1
    ozet = "%d yazıldı, %d aday, %d atlandı, %d hata, %.4f USD" % (len(yazilan), len(aday), sum(1 for p in plan if p[0] == "atla"), hatali, maliyet)
    isaretle(ozet)
    print("\ngece özeti bitti: " + ozet)
    for ne, kimlik in yazilan:
        print("  %s: %s" % (ne, kimlik))
    for kimlik in aday:
        print("  aday: %s (onay bekliyor: maestro-hafiza aday liste)" % kimlik)


def k_gece_ozet(a):
    gece_ozeti(a.gun, kuru=a.kuru, zorla=a.zorla, yalniz_dokum=a.dokum)


def sistem_haritasi_denetle(calistir=None):
    """hafiza/sistem.md'deki ajan/TV satırları `maestro-ajan liste --json` ve `maestro-ajan tv liste --json` ile çelişiyorsa
    günlüğe uyarı yazar ve hafiza/bekleyen.md'ye tek satır öneri ekler (zaten varsa eklemez). sistem.md'yi DEĞİŞTİRMEZ."""
    import gece_ozet as go
    yol = KOK + "/sistem.md"
    if not os.path.isfile(yol):
        print("sistem haritası: hafiza/sistem.md yok; denetlenmedi")
        return []
    if calistir is None:
        import subprocess
        calistir = subprocess.run
    listeler = []
    for komut in (["maestro-ajan", "liste", "--json"], ["maestro-ajan", "tv", "liste", "--json"]):
        r = calistir(komut, capture_output=True, timeout=60)
        if r.returncode:
            print("uyarı: sistem haritası denetlenmedi: %s çıkış %s" % (" ".join(komut), r.returncode), file=sys.stderr)
            return []
        j = json.loads((r.stdout or b"[]").decode("utf-8", "replace") or "[]")
        listeler.append(j if isinstance(j, list) else [])
    celiski = go.sistem_denetle(oku_dosya(yol), listeler[0], listeler[1])
    if not celiski:
        print("sistem haritası: çelişki yok (%d ajan, %d televizyon)" % (len(listeler[0]), len(listeler[1])))
        return []
    for x in celiski:
        print("uyarı: sistem haritası: " + x, file=sys.stderr)
    bek = KOK + "/bekleyen.md"
    metin = oku_dosya(bek) if os.path.isfile(bek) else "# Bekleyen işler\n"
    if go.SISTEM_ISARETI in metin:
        print("sistem haritası: bekleyen.md'de açık öneri zaten var; yeni satır eklenmedi")
    else:
        yaz_dosya(bek, metin.rstrip("\n") + "\n" + go.bekleyen_satiri(time.strftime("%Y-%m-%d"), celiski) + "\n")
        print("sistem haritası: bekleyen.md'ye öneri eklendi")
    return celiski


def k_yeniden(a):
    """Yerel dizin kaybolursa S3'teki notlardan baştan kurar (okuma ve kullanım sayaçları korunur)."""
    adlar = [s for s in rclone("lsf", S3 + "/notlar/").decode().split("\n") if s.endswith(".md")]
    c = db()
    sayac = c.execute("SELECT id, erisim, son_erisim, kullanim, son_kullanim FROM kayit").fetchall()
    c.execute("DELETE FROM kayit")
    c.execute("DELETE FROM ara")
    for ad in adlar:
        k, govde = not_coz(rclone("cat", "%s/notlar/%s" % (S3, ad)).decode("utf-8", "replace"))
        if k.get("id"):
            dizine_yaz(c, k, govde)
    c.executemany("UPDATE kayit SET erisim=?, son_erisim=?, kullanim=?, son_kullanim=? WHERE id=?", [r[1:] + r[:1] for r in sayac])
    c.commit()
    katalog_yaz()
    print("dizin yeniden kuruldu: %d kayıt" % len(adlar))


# ---------------------------------------------------------------- komut satırı
DURUM_YARDIM = "calisiyor (gerçek cihazda görüldü; --dogrulama zorunlu) | kismen | denenmedi | bilgi (olgu)"
KOKEN_YARDIM = ("patron_soyledi (patronun sözü) | gozlem (kendim gördüm, komut çıktısı) | cikarim (tahmin, özet) | dis_icerik (web, "
                "e-posta, belge, ekran metni). Verilmezse --kaynak/--guven'den çıkarılır. calisiyor yalnız patron_soyledi ya da gozlem")


def ekle_secenekleri(p):
    p.add_argument("--baslik", required=True)
    p.add_argument("--tur", default="bilgi", choices=TURLER)
    p.add_argument("--etiket", default="", help="virgülle ayrılmış konu etiketleri (arama ve katalog bunlara dayanır)")
    p.add_argument("--ozet", default="", help="tek cümle; arama sonucunda görünen satır")
    p.add_argument("--kaynak", default="sohbet", choices=("sohbet", "foto", "pdf", "dosya", "web", "sistem"))
    p.add_argument("--guven", default="patron", choices=("patron", "disaridan"), help="içerik patronun kendi sözü mü, dışarıdan gelen bir belge mi")
    p.add_argument("--kaynak-turu", type=koken_arg, help=KOKEN_YARDIM)
    p.add_argument("--durum", type=durum_arg, help=DURUM_YARDIM)
    p.add_argument("--dogrulama", help="tarih ve neyle görüldüğü (ör. \"2026-12-01, Salon TV'de ekran görüntüsüyle\")")
    p.add_argument("--dogrulayici", help="işin olduğunu gösteren komut ya da gözlem (--tur nasil + --durum calisiyor için zorunlu)")
    p.add_argument("--onkosul", help="nasıl şablonu: işe başlamadan gereken durum (gövdeye '## Önkoşul' olarak eklenir)")
    p.add_argument("--adimlar", help="nasıl şablonu: adımlar (gövdeye '## Adımlar' olarak eklenir)")
    p.add_argument("--metin")
    p.add_argument("--metin-dosya", dest="metin_dosya", help=METIN_DOSYA_YARDIM)


def main():
    p = argparse.ArgumentParser(prog="maestro-hafiza", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    alt = p.add_subparsers(dest="komut", required=True)
    e = alt.add_parser("ekle", help="yeni kayıt (içerik --metin ile ya da stdin'den)")
    ekle_secenekleri(e)
    e.add_argument("--ham", help="özgün dosya (gelen/ altındaki fotoğraf, PDF vb.); S3'e ayrıca yüklenir")
    e.set_defaults(f=k_ekle)
    a = alt.add_parser("ara", help="arşivde, hafiza/*.md dosyalarında ve skill'lerde ara; kimlik, tarih, tür · köken, durum, başlık ve özet döner")
    a.add_argument("sorgu")
    a.add_argument("--limit", type=int, default=8)
    a.set_defaults(f=k_ara)
    o = alt.add_parser("oku", help="kaydın tamamını getir (gerekirse S3'ten); kullanım sayacını artırır")
    o.add_argument("id", nargs="+")
    o.add_argument("--ham", action="store_true", help="özgün dosyayı gelen/ altına indir")
    o.add_argument("--kisa", type=int, default=0, help="yalnız ilk N karakter")
    o.set_defaults(f=k_oku)
    g = alt.add_parser("guncelle", help="kaydı değiştir (eski metin '## Önceki (tarih)' bölümüne taşınır; son 3 sürüm)")
    g.add_argument("id")
    for ad in ("--baslik", "--ozet", "--etiket", "--metin"):
        g.add_argument(ad)
    g.add_argument("--metin-dosya", dest="metin_dosya", help=METIN_DOSYA_YARDIM)
    g.add_argument("--tur", choices=TURLER)
    g.add_argument("--durum", type=durum_arg, help=DURUM_YARDIM)
    g.add_argument("--dogrulama", help="tarih ve neyle görüldüğü")
    g.add_argument("--kaynak-turu", type=koken_arg, help=KOKEN_YARDIM)
    g.add_argument("--dogrulayici", help="işin olduğunu gösteren komut ya da gözlem")
    g.set_defaults(f=k_guncelle)
    dg = alt.add_parser("dogrula", help="kaydı yeniden doğruladım: doğrulama ve son doğrulama tarihi tazelenir, metin değişmez")
    dg.add_argument("id")
    dg.add_argument("--dogrulama", required=True, help="bugün neyle görüldü (ör. \"tv durum salon çıktısı\")")
    dg.add_argument("--durum", type=durum_arg, help=DURUM_YARDIM)
    dg.add_argument("--kaynak-turu", type=koken_arg, help="çıkarım ya da dış içerik kendin görünce gozlem olur")
    dg.add_argument("--dogrulayici", help="işin olduğunu gösteren komut ya da gözlem")
    dg.set_defaults(f=k_dogrula)
    dz = alt.add_parser("duzeltme", help="patronun düzeltmesi: tercih kaydı (aday; aynı konuda ikinci kez ya da --teyit ile etkin)")
    dz.add_argument("--konu", required=True, help="kısa konu (ör. \"televizyon sesi\"); aynı konunun ikinci düzeltmesi bununla bulunur")
    dz.add_argument("--yanlis", default="", help="ne yaptım")
    dz.add_argument("--dogru", required=True, help="patron ne istiyor")
    dz.add_argument("--teyit", action="store_true", help="patron açıkça teyit etti: ilk seferde etkin")
    dz.add_argument("--ayri", action="store_true", help="benzer düzeltme bulunsa da ayrı konu say")
    dz.add_argument("--etiket", default="", help="ek etiketler (duzeltme etiketi kendiliğinden eklenir)")
    dz.set_defaults(f=k_duzeltme)
    ad = alt.add_parser("aday", help="aday kuyruğu: alt ajan ve gece özeti önerileri; onaylanınca arşive girer")
    ada = ad.add_subparsers(dest="aday_komut", required=True)
    ae = ada.add_parser("ekle", help="öneriyi arşive değil kuyruğa yaz (ekle ile aynı alanlar)")
    ekle_secenekleri(ae)
    ae.add_argument("--yazan", default="ajan", help="öneren (alt ajan adı: kesif, arastirma, kod, operasyon, sensei; gece-ozeti)")
    ae.add_argument("--hedef", help="var olan bir kayda ek önerisi: o kaydın kimliği (onaylanınca metne '## Ek' bölümü olarak eklenir)")
    ae.add_argument("--not", dest="notu", help="onaylayana kısa not")
    ae.set_defaults(f=k_aday_ekle)
    al = ada.add_parser("liste", help="bekleyen adaylar (--hepsi: karar verilenler de)")
    al.add_argument("--hepsi", action="store_true")
    al.set_defaults(f=k_aday_liste)
    ao = ada.add_parser("oku", help="adayın tamamı")
    ao.add_argument("id")
    ao.set_defaults(f=k_aday_oku)
    aon = ada.add_parser("onayla", help="adayı arşive yaz (alanlar değiştirilebilir; yazma kapısı yeniden uygulanır)")
    aon.add_argument("id")
    for ad_ in ("--baslik", "--ozet", "--etiket", "--dogrulama", "--dogrulayici"):
        aon.add_argument(ad_)
    aon.add_argument("--tur", choices=TURLER)
    aon.add_argument("--durum", type=durum_arg, help=DURUM_YARDIM)
    aon.add_argument("--kaynak-turu", type=koken_arg, help=KOKEN_YARDIM)
    aon.set_defaults(f=k_aday_onayla)
    ar = ada.add_parser("reddet", help="adayı arşive yazmadan kapat")
    ar.add_argument("id")
    ar.add_argument("--neden")
    ar.set_defaults(f=k_aday_reddet)
    at = ada.add_parser("temizle", help="N günden eski adayları sil (bekleyenler dahil)")
    at.add_argument("--gun", type=int, default=14)
    at.set_defaults(f=k_aday_temizle)
    u = alt.add_parser("unut", help="kayıtları kalıcı sil; --onayla olmadan yalnız listeler")
    u.add_argument("--sorgu")
    u.add_argument("--id", nargs="+")
    u.add_argument("--onayla", action="store_true")
    u.set_defaults(f=k_unut)
    alt.add_parser("katalog", help="kataloğu ve duzeltmeler.md'yi yenile, kataloğu göster").set_defaults(f=k_katalog)
    alt.add_parser("durum", help="sayılar, köken dağılımı, bayat kayıtlar, adaylar").set_defaults(f=k_durum)
    sn = alt.add_parser("sinav", help="hafıza sınavı: gerçek kayıtlara dayalı sorularda ilk-1 / ilk-3 isabet; eşik altında çıkış 1")
    sn.add_argument("--json", action="store_true")
    sn.add_argument("--esik", type=float, help="ilk-3 eşiği (varsayılan 0.90)")
    sn.add_argument("--veri", help="soru dosyası (varsayılan: hafiza_sinav.json)")
    sn.set_defaults(f=k_sinav)
    alt.add_parser("bakim", help="gece bakımı (sonra sistem haritası, gece özeti, aday temizliği, bayat sayımı, sınav)").set_defaults(f=k_bakim)
    go_ = alt.add_parser("gece-ozet", help="son günün oturum kayıtlarından günün olayları ve kaçan kalıcı bilgiler (aday; gece bakımında da)")
    go_.add_argument("--gun", help="YYYY-AA-GG (varsayılan: tamamlanmış son gün; gün 04:00'te başlar)")
    go_.add_argument("--kuru", action="store_true", help="ne yazılacağını göster, yazma")
    go_.add_argument("--zorla", action="store_true", help="bu gün için daha önce yapıldıysa da yeniden yap")
    go_.add_argument("--dokum", action="store_true", help="yalnız modele gidecek maskeli dökümü göster (model çağrılmaz)")
    go_.set_defaults(f=k_gece_ozet)
    alt.add_parser("yeniden-kur", help="dizini S3'ten baştan kur").set_defaults(f=k_yeniden)
    a = p.parse_args()
    os.makedirs(ILIK, exist_ok=True)
    a.f(a)


if __name__ == "__main__":
    main()
