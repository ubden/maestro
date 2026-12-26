"""Yüz sayfası: SENSEI'nin ifadeli gözleri (Cozmo/Vector tarzı), çerçeve dalgası ve altyazı.

Ağız yok, gözler iri. Konuşurken (zarf sürerken) göz alanını çevreleyen çerçevenin üst ve alt kenarı ses
zarfıyla dalgalanır (dalga merkezden kenarlara yayılır). Göz mantığı (ifadeler, renkler, kırpma, bakış, kaş,
boşta yaşam) sensei/goz.py'de; burada yalnız çizim. Durumu denetim soketindeki `yuz` komutu sürer (sensei/yuz.py).

Göz çizimi: parıltı (bulanık hale) → koyu kenar halkası → gözün asıl rengi (ekrana sabit tarama çizgili) →
iç üst köşede beyaza yakın ışık yansıması (+ altında küçük ikinci nokta; bakışın tersine hafif kayar) →
güçlü ifadelerde kısa süreli ince kaş. Göz maskesi iki kat büyük çizilip küçültülür (yumuşak kenar).

SPI bütçesi: panel yalnız değişen satırları tam satır genişliğinde alır ve sürücü bir karede yazılan bütün
bantları TEK dikdörtgende birleştirir: bir karenin maliyeti değişen bölgelerin kapsamıdır (en üst satırdan en
alta). Sayfa beş bölgeye ayrılır (üst şerit, üst dalga, gözler, alt dalga, altyazı); yuz.Planlayici her karede
kapsamı BUTCE'yi (gözler giderken BUYUK_BUTCE'yi) aşmayan bölgeleri günceller, kalanlar sonraki kareye kalır.
Böylece konuşurken üst ve alt dalga sırayla (kenar başına saniyede ~5 kez) güncellenir, aradaki göz satırları
boşuna gitmez. Göz içi dikey gradyansızdır: göz kayınca ya da kırpınca yalnız kenar satırları değişir.
"""

import math
import random
import time
from functools import lru_cache

from PIL import Image, ImageChops, ImageDraw, ImageFilter

from .. import goz as gz
from .. import replik as rp
from .. import tema
from .. import yuz as yz
from ..veri import guc_coz
from ..zaman import ayristir as zay
from .temel import Sayfa

ORTA = 240

# Bölgeler: [üst, alt) satır aralıkları. Çizimler bu aralıkların dışına taşmaz (testte denetlenir).
UST = (6, 22)            # üst şerit yazıları (durum etiketi, SS:DD)
DALGA_UST = (26, 48)     # çerçevenin üst kenarı
GOZ = gz.GOZ_BOLGE       # (48, 230): gözler ve kaşlar
DALGA_ALT = (230, 252)   # çerçevenin alt kenarı
ALTYAZI = (256, 302)     # altında sayfa noktaları (308-312)
BOLGELER = {"ust": UST, "dalga_ust": DALGA_UST, "goz": GOZ, "dalga_alt": DALGA_ALT, "altyazi": ALTYAZI}
TAM_KARE_ESIGI = 240     # cerceve.TAM_KARE_ESIGI ile aynı (cerceve Linux'a bağlı; eşitliği test denetler)
BUTCE = 100              # kare kapsamı (satır): ör. alt dalga + altyazı (72); üst + alt dalga (226) birlikte gitmez
BUYUK_BUTCE = 210        # gözler giderken: göz + tek dalga bandı (204)
ALTYAZI_EN_AZ_SN = 0.25  # altyazı en çok saniyede 4 kez

DALGA_UST_Y = 37         # çerçeve kenarlarının dinlenme çizgisi
DALGA_ALT_Y = 241

PAY = 8                  # göz parıltısı için kenar payı
ORNEK = 2                # göz maskesi bu kat büyük çizilip küçültülür (yumuşak kenar)
KAVIS_GEN = 0.8          # derin alt kesiğin (mutlu "◠") göz genişliğine oranı (uçlar yuvarlak kalır)
KAVIS_GENIS = 1.25       # sığ alt kesiğin oranı (alt köşelerde sivri uç kalmasın)
PARILTI = 0.45           # hale: gözün rengine oran
TARAMA_KOYU = 190        # her 3. ekran satırı göz içinde %75 parlaklık (0-255; 255 = tarama yok)
HALKA_PX = 3             # kenar halkası kalınlığı
HALKA_KOYU = 0.55        # halka rengi: göz renginin zemine karışımı
ISIK = (236, 252, 255)   # ışık yansıması rengi (beyaza yakın)
ISIK_YER = (0.20, 0.22)  # yansımanın merkezi: göz merkezinden içe (gen oranı), üstten aşağı (yuk oranı)
ISIK_R = (0.105, 0.05)   # büyük ve küçük yansımanın yarıçapı (gen oranı)
KAS_KALIN = 3            # kaş çizgisi (px)

# Altyazı (sensei/soyle.py da bu genişlik ve yazı tipinden sütun sayısı çıkarır: 448 px / 16 px Medium = 44)
ALT_SATIR_Y = (274, 296)
ALT_TEK_Y = 285
ALT_GEN = 448            # px; satır genişliği (16 px kenar payı)
ALT_BOY = 16

ONAY_METNI = "Konsoldan ya da Slack'ten onaylayın"
DINLIYOR_METNI = "Dinliyorum…"
KUCUK_BOY = 12           # pasif dinleme satırı ("dinleme televizyonda"): küçük, sakin
# Mikrofon düğmesi (0.6.0): çerçevenin sağ alt iç köşesinde, göz bölgesinin içinde (gözler x ≤ ~420'ye uzanır).
# Kalibre ekranda dokunmak dinlemeyi alır/bırakır; renk gizlilik göstergesidir (soluk: yalnız yerel uyandırma,
# camgöbeği: dinliyor, kırmızı: ses tanıma için buluta gidiyor).
MIK_DUGME = (448, 212, 11)            # merkez x, y, yarıçap
SUSTUR_IPUCU = "susturmak için ekrana dokunun"   # 0.7.1: SENSEI konuşurken üst şeridin sağında
SUSTUR_IPUCU_KISA = "susturmak için dokunun"       # karakter adıyla birlikte (şeride sığsın)
MIK_DOKUNMA = (408, 176, 480, 246)    # dokunma alanı (cömert: parmak)


# ---------------------------------------------------------------- gözler

# Bulanık maskede kenardan ~2-3,5 px içerisi 214-245 arası değer alır: bunu 0-255'e yayar (yumuşak iç kenar)
_ICE_CEK = [min(255, max(0, (v - 214) * 255 // 31)) for v in range(256)]


@lru_cache(maxsize=16)
def _tarama(w, h, faz):
    """Ekrana sabit tarama deseni: sprite satırı j → ekran satırı (y0 + j); faz = y0 % 3."""
    sutun = Image.new("L", (1, h), 255)
    sutun.putdata([TARAMA_KOYU if (faz + j) % 3 == 2 else 255 for j in range(h)])
    return sutun.resize((w, h), Image.Resampling.NEAREST)


def _ust_kapak_y(x, xc, y0, yuk, gen, ust, ust_aci, ust_kavis, yon):
    """Üst kapak kenarının x'teki satırı (1x koordinat)."""
    u = (x - xc) / (gen / 2)
    egim = math.tan(math.radians(ust_aci)) * yon
    return y0 + ust + egim * (x - xc) - (ust_kavis / 20) * 0.10 * yuk * (1 - min(1.0, u * u))


@lru_cache(maxsize=192)
def _goz_sprite(gen, yuk, yaricap, ust, ust_aci, ust_kavis, alt, alt_aci, kavis, ic_sag, faz, isik, halka):
    """(hale, kenar, iç, ışık) maskeleri; boyut (gen + 2·PAY, yuk + 2·PAY). isik: (dx, dy) | None."""
    w, h = gen + 2 * PAY, yuk + 2 * PAY
    S = ORNEK
    m = Image.new("L", (w * S, h * S), 0)
    d = ImageDraw.Draw(m)
    x0, y0, x1, y1 = PAY, PAY, PAY + gen, PAY + yuk          # 1x koordinatlar (sağ/alt kenar dahil değil)
    r = max(0.0, min(yaricap, gen / 2, yuk / 2))
    d.rounded_rectangle((x0 * S, y0 * S, x1 * S - 1, y1 * S - 1), radius=round(r * S), fill=255)
    xc = (x0 + x1) / 2
    yon = 1 if ic_sag else -1          # iç köşe sağda mı (sol göz)
    if ust > 0 or ust_aci or ust_kavis:
        nokta = [(x * S, _ust_kapak_y(x, xc, y0, yuk, gen, ust, ust_aci, ust_kavis, yon) * S)
                 for x in (x0 - 1 + (x1 - x0 + 2) * i / 24 for i in range(25))]
        d.polygon([(0, 0), (w * S, 0), (w * S, nokta[-1][1]), *reversed(nokta), (0, nokta[0][1])], fill=0)
    if alt > 0 or alt_aci:
        k = kavis / 20
        e = math.tan(math.radians(alt_aci)) * yon
        # kavisli kesiğin genişliği derinliğe bağlı: derin kesik (mutlu "◠") gözden dar, alt uçlar yuvarlak kalır;
        # sığ kesik (heyecanlı, gururlu) gözden geniş, alt köşelerde sivri uç bırakmaz
        oran = min(1.0, (alt / yuk) / 0.6) if yuk else 0.0
        yarim = (x1 - x0) / 2 * (KAVIS_GENIS + (KAVIS_GEN - KAVIS_GENIS) * oran)
        nokta = []
        for i in range(33):
            x = x0 - 1 + (x1 - x0 + 2) * i / 32
            u = (x - xc) / yarim
            kat = k * math.sqrt(max(0.0, 1 - u * u)) + (1 - k)
            nokta.append((x * S, (y1 - alt * kat - e * (x - xc)) * S))
        d.polygon([(0, nokta[0][1]), *nokta, (w * S, nokta[-1][1]), (w * S, h * S), (0, h * S)], fill=0)
    isik_m = None
    if isik is not None:                # ışık yansıması: iç üst köşe; göz maskesiyle kesişir (kapak örterse gizlenir)
        ix = xc + yon * ISIK_YER[0] * gen + isik[0]
        kapak = _ust_kapak_y(ix, xc, y0, yuk, gen, ust, ust_aci, ust_kavis, yon)
        r1, r2 = max(3.0, ISIK_R[0] * gen), max(2.0, ISIK_R[1] * gen)
        iy = max(y0 + ISIK_YER[1] * yuk, kapak + r1 + 5) + isik[1]
        im = Image.new("L", (w * S, h * S), 0)
        idr = ImageDraw.Draw(im)
        idr.ellipse(((ix - r1) * S, (iy - r1) * S, (ix + r1) * S, (iy + r1) * S), fill=255)
        if not kavis:                   # mutlu "◠" gözde ikinci nokta kesiğe denk gelir: yalnız büyük yansıma
            jx, jy = ix + yon * r1 * 0.25, iy + r1 + r2 + 4
            idr.ellipse(((jx - r2) * S, (jy - r2) * S, (jx + r2) * S, (jy + r2) * S), fill=235)
        isik_m = ImageChops.multiply(im, m).resize((w, h), Image.Resampling.BOX)
    m = m.resize((w, h), Image.Resampling.BOX)
    hale = m.filter(ImageFilter.GaussianBlur(3)).point(lambda v: int(v * PARILTI))
    tarama = _tarama(w, h, faz) if TARAMA_KOYU < 255 else None
    if halka and yuk >= 24:
        # iç = kenardan ~HALKA_PX içeri çekilmiş maske (bulanıklaştır + eşik; MinFilter'dan ~8 kat ucuz)
        ic = m.filter(ImageFilter.GaussianBlur(HALKA_PX / 1.5)).point(_ICE_CEK)
        kenar = m
    else:
        ic, kenar = m, None
    if tarama is not None:
        ic = ImageChops.multiply(ic, tarama)
        kenar = ImageChops.multiply(kenar, tarama) if kenar is not None else None
    return hale, kenar, ic, isik_m


@lru_cache(maxsize=32)
def _kas_sprite(yari, aci, kavis, ic_sag):
    """İnce kaş yayı maskesi; boyut (2·yari + 2·PAY, ...); merkez (yari + PAY, ortadaki satır)."""
    S = ORNEK
    e = math.tan(math.radians(aci)) * (1 if ic_sag else -1)      # + iç ucu yukarı
    dikey = abs(e) * yari + kavis + KAS_KALIN + 4
    w, h = 2 * (yari + PAY), 2 * round(dikey) + 2
    cy = h / 2
    m = Image.new("L", (w * S, h * S), 0)
    d = ImageDraw.Draw(m)
    nokta = []
    for i in range(17):
        x = -yari + 2 * yari * i / 16
        u = x / yari
        nokta.append(((x + yari + PAY) * S, (cy - e * x - kavis * (1 - u * u)) * S))
    d.line(nokta, fill=255, width=KAS_KALIN * S)
    for x, y in (nokta[0], nokta[-1]):         # yuvarlak uçlar
        rr = KAS_KALIN * S / 2
        d.ellipse((x - rr, y - rr, x + rr, y + rr), fill=255)
    return m.resize((w, h), Image.Resampling.BOX)


def _yapistir(img, renk, maske, x, y, bolge):
    """Maskeyi bölgenin satırlarına kırparak yapıştırır (komşu bölgeye taşmasın)."""
    ust, alt = bolge
    if y < ust:
        maske = maske.crop((0, ust - y, maske.width, maske.height))
        y = ust
    if y + maske.height > alt:
        maske = maske.crop((0, 0, maske.width, max(0, alt - y)))
    if maske.height > 0:
        img.paste(renk, (x, y), maske)


def _goz_ciz(img, d, k, halka=True):
    kenar_renk = tema.karistir(k.renk, tema.ZEMIN, HALKA_KOYU)
    parlak = max(k.renk) / 255
    isik_renk = tema.karistir(ISIK, tema.ZEMIN, min(1.0, 0.25 + parlak))
    for g, ic_sag in ((k.sol, True), (k.sag, False)):
        x = g.cx - g.gen // 2 - PAY
        y = g.cy - g.yuk // 2 - PAY
        hale, kenar, ic, isik = _goz_sprite(g.gen, g.yuk, g.yaricap, g.ust, g.ust_aci, g.ust_kavis, g.alt, g.alt_aci,
                                            g.kavis, ic_sag, y % 3, k.parilti, halka)
        _yapistir(img, k.renk, hale, x, y, GOZ)
        if kenar is not None:
            _yapistir(img, kenar_renk, kenar, x, y, GOZ)
        _yapistir(img, k.renk, ic, x, y, GOZ)
        if isik is not None:
            _yapistir(img, isik_renk, isik, x, y, GOZ)
    for kas, ic_sag in ((k.kas_sol, True), (k.kas_sag, False)):
        if kas is None:
            continue
        m = _kas_sprite(kas.yari, kas.aci, kas.kavis, ic_sag)
        _yapistir(img, k.renk, m, kas.cx - kas.yari - PAY, kas.y - m.height // 2, GOZ)
    if k.z:      # uyurken sağ gözün üstünde yükselen "z"ler
        for i in range(k.z):
            f = tema.font(12 + 4 * i, "Bold")
            d.text((ORTA + gz.GOZ_ARA + 44 + 14 * i, 128 - 18 * i), "z", font=f,
                   fill=tema.karistir(k.renk, tema.ZEMIN, 0.6 + 0.2 * i), anchor="ls")


# ---------------------------------------------------------------- çerçeve dalgası

def _dalga_hedef(y, mono, renk=None):
    renk = renk or gz.DURUM_RENK.get(y.durum, tema.VURGU)
    ince = y.durum in ("dinliyor", "duyuyor")        # 0.6.0: dinlerken mikrofon düzeyi, ince ve yarım genlik
    sapma = gz.dalga(y.zarf, y.bas, mono, gz.DINLEME_DALGA_OLCEK if ince else 1.0)
    return (sapma, renk, tema.karistir(renk, tema.ZEMIN, 0.32), ince)


def _dalga_hedef_uyari(u, mono):
    renk = u["renk"]
    return (gz.dalga(u["zarf"], u["bas"], mono), renk, tema.karistir(renk, tema.ZEMIN, 0.32))


def _tr_buyuk(metin):
    return metin.replace("i", "İ").replace("ı", "I").upper()


def geri_sayim_metni(zaman):
    """Üst şeritteki geri sayım: en yakın zamanlayıcı ("ÇAY 09:41 +1"); zaman: ((etiket, kalan sn), ...)."""
    if not zaman:
        return ""
    etiket, kalan = zaman[0]
    s = f"{_tr_buyuk(etiket)[:10] if etiket else 'SÜRE'} {zay.geri_sayim(kalan)}"
    return s + (f" +{len(zaman) - 1}" if len(zaman) > 1 else "")


def _dalga_ciz(d, p, taban, yon):
    sapma, renk, soluk = p[:3]
    ince = len(p) > 3 and p[3]
    x0, x1 = gz.DALGA_X
    if sapma is None:
        d.line((x0, taban, x1, taban), fill=soluk)
        return
    pts = [(x, taban + yon * s) for x, s in zip(gz.DALGA_XLER, sapma)]
    if ince:
        d.line(pts, fill=tema.karistir(renk, tema.ZEMIN, 0.35), width=2)
        d.line(pts, fill=renk, width=1)
        return
    d.line(pts, fill=tema.karistir(renk, tema.ZEMIN, 0.35), width=4)
    d.line(pts, fill=renk, width=2)


# ---------------------------------------------------------------- altyazı

def _altyazi_hedef(y, sutun, replik=None, pasif="", pencere=0.0):
    """("metin", satırlar, renk) | ("uyari", satırlar, renk1, renk2) | ("kucuk", satırlar, renk). replik: o an gösterilen
    replik metni; pasif (0.6.0): yüz dinlenirken etkin uç başka yerdeyse sakin satır ("dinleme televizyonda …")."""
    if replik:
        return ("metin", tuple(yz.sigdir(replik, sutun, 1, bastan=False)), tema.VURGU)
    s = y.durum
    if s == "dinliyor":
        metin = y.metin or DINLIYOR_METNI
        if metin == DINLIYOR_METNI and pencere > 0:
            metin = f"Dinliyorum · {int(math.ceil(pencere / 5.0) * 5)} sn"   # 0.7.1: pencerenin kalanı (5 sn adımlı)
        return ("metin", tuple(yz.sigdir(metin, sutun, bastan=False)), tema.SOLUK)
    if s == "onay":
        alt = yz.sigdir(y.metin, sutun, 1, bastan=False)
        # ileti: panelin o an söylediği sabit cümle (masa_soylendi, ör. "telefonunuza gönderdim"); üçgen 2 sütun yer
        ust = (yz.sigdir(y.ileti, sutun - 3, 1, bastan=False) or [ONAY_METNI])[0]
        return ("uyari", (ust, *alt), tema.UYARI, tema.YAZI)
    if s == "mik_yok":
        alt = yz.sigdir(y.ileti, sutun, 1, bastan=False)
        return ("uyari", ("Mikrofon bulunamadı", *alt), tema.UYARI, tema.SOLUK)
    if s == "hata":
        return ("metin", tuple(yz.sigdir(y.ileti or "Bir hata oluştu", sutun, bastan=False)), tema.KOTU)
    if s == "duyuyor":
        if not y.metin:
            return ("metin", ("Dinliyorum…",), tema.SOLUK)
        # 0.6.0: canlı döküm "Siz: …" (sığmayan baş kırpılır; önek ilk görünen satırda kalır)
        satirlar = yz.sigdir(y.metin, sutun - 5)
        if satirlar:
            satirlar[0] = "Siz: " + satirlar[0]
        return ("metin", tuple(satirlar), tema.YAZI)
    if s == "konusuyor":
        return ("metin", tuple(yz.sigdir(y.metin, sutun)), tema.VURGU)
    if s in ("anliyor", "dusunuyor"):
        return ("metin", tuple(yz.sigdir(y.metin, sutun)), tema.SOLUK)
    # Beklemede altyazı boş kalır; satırı replikler kullanır (sabit "ses istemcisi bağlanmadı" yazısı yok).
    # 0.6.0: etkin uç başka yerdeyse replik yokken küçük, sakin dinleme satırı.
    if pasif and s in yz.DINLENME:
        return ("kucuk", (pasif[:70],), tema.SOLUK)
    return ("metin", (), tema.SOLUK)


def _altyazi_ciz(d, p):
    tur, satirlar = p[0], p[1]
    if not satirlar:
        return
    if tur == "kucuk":
        d.text((ORTA, ALT_TEK_Y), satirlar[0], font=tema.font(KUCUK_BOY, "Medium"), fill=p[2], anchor="ms")
        return
    f = tema.font(ALT_BOY, "Medium")
    konumlar = ALT_SATIR_Y if len(satirlar) > 1 else (ALT_TEK_Y,)
    for i, (metin, y) in enumerate(zip(satirlar, konumlar)):
        if tur == "uyari":
            renk = p[2] if i == 0 else p[3]
            fi = tema.font(ALT_BOY, "Bold") if i == 0 else f
            w = fi.getlength(metin)
            if i == 0:   # uyarı üçgeni yazının solunda
                x = ORTA - (w + 22) / 2
                tema.ucgen(d, x, y, 15, renk, tema.ZEMIN)
                d.text((x + 22, y), metin, font=fi, fill=renk, anchor="ls")
                continue
            d.text((ORTA, y), metin, font=fi, fill=renk, anchor="ms")
        else:
            d.text((ORTA, y), metin, font=f, fill=p[2], anchor="ms")


# ---------------------------------------------------------------- mikrofon düğmesi (0.6.0)

MIK_RENK = {"soluk": tema.SOLUK, "camgobegi": tema.VURGU_SOLUK, "vurgu": tema.VURGU, "kirmizi": tema.KOTU}


def mik_ciz(d, x, y, r, renk, dolu=False):
    """Küçük mikrofon simgesi: halka, kapsül, kavis ve ayak (r yarıçaplı daire içinde)."""
    if dolu:
        d.ellipse((x - r, y - r, x + r, y + r), fill=tema.karistir(renk, tema.ZEMIN, 0.25), outline=renk, width=2)
    else:
        d.ellipse((x - r, y - r, x + r, y + r), outline=renk, width=1)
    k = max(2, r // 4)
    d.rounded_rectangle((x - k, y - r // 2 - 1, x + k, y + r // 6), radius=k, fill=renk)
    d.arc((x - k - 3, y - r // 2 + 1, x + k + 3, y + r // 3 + 1), 0, 180, fill=renk, width=1)
    d.line((x, y + r // 3 + 1, x, y + r // 2 + 2), fill=renk, width=1)


def _pencere_orani(dinleme):
    """0.7.1: takip penceresinin kalan oranı (0..1; 1/20 adımlı: halka iki saniyede bir kısalır) ya da 0."""
    if not dinleme or dinleme.get("uc") != "ben":
        return 0.0
    kalan, toplam = float(dinleme.get("pencere_kalan") or 0.0), float(dinleme.get("pencere_sn") or 0.0)
    if kalan <= 0 or toplam <= 0:
        return 0.0
    return math.ceil(min(1.0, kalan / toplam) * 20) / 20


def _mik_hedef(dinleme):
    """Göz bölgesindeki mikrofon düğmesinin görünümü: None (gösterilmez) | (renk adı, dolu, pencere oranı)."""
    if not dinleme or (dinleme.get("uc") == "yok" and dinleme.get("mik") == "kapali"):
        return None
    ad = yz.mik_renk_adi(dinleme) or "soluk"
    return ad, dinleme.get("uc") == "ben", _pencere_orani(dinleme)


# ---------------------------------------------------------------- sayfa

def goz_ayari(ayar):
    """ayar.json'daki goz_<ad> anahtarları → goz.AYAR biçimi."""
    ayar = ayar or {}
    return {ad: bool(ayar.get("goz_" + ad, v)) for ad, v in gz.AYAR.items()}


class Yuz(Sayfa):
    ad = "yuz"

    def __init__(self, tohum=None, replik_havuzu=rp.HAVUZ_YOLU):
        self.plan = yz.Planlayici(BOLGELER, BUTCE, {"altyazi": ALTYAZI_EN_AZ_SN}, BUYUK_BUTCE)
        self.tohum = tohum
        self.yasam = None               # goz.GozYasami (ilk karede, o karenin zamanıyla kurulur)
        self.replikci = None            # replik.Replikci (ilk karede)
        self._replik_havuzu = replik_havuzu
        self._replik_metin = None       # son karede görünen söz (göründüğü an bir kez kırpmak için)
        self._baslangic = time.monotonic()   # servis başlangıcı (repliklerin "yeni_uyandi" koşulu)
        self._mik = (None, -math.inf)   # (kayıt aygıtı var mı, ne zaman bakıldı)
        self._bos = yz.YuzDurumu()      # Baglam'da yüz yoksa (önizleme, profil)
        self._bekliyor = False
        self._hazir = None
        self._sutun = None
        self._ayar = dict(gz.AYAR)
        self._son_mono = 0.0            # son hazırlanan karenin zamanı

    # Üst şerit planlayıcıdan gelir: durum etiketi de bütçeye dahil.
    @property
    def baslik(self):
        ust = self.plan.gosterilen.get("ust")
        return ust[0] if ust else "YÜZ"

    def sag_baslik(self, b):
        ust = self.plan.gosterilen.get("ust")
        return ust[1] if ust else time.strftime("%H:%M", b.lt)

    @property
    def sag_renk(self):
        ust = self.plan.gosterilen.get("ust")
        return ust[2] if ust and len(ust) > 2 else None

    @property
    def mik_renk(self):
        """Üst şeritteki mikrofon göstergesi (planlayıcının gösterdiği): None ya da renk adı."""
        ust = self.plan.gosterilen.get("ust")
        return ust[3] if ust and len(ust) > 3 else None

    def acildi(self):
        """Sayfa ekrana yeni geldi: ilk karede bütün bölgeler birlikte (zaten tam kare)."""
        self.plan.sifirla()

    def _durum(self, b):
        return b.yuz or self._bos

    @staticmethod
    def _mono(b):
        return b.mono if b.mono is not None else time.monotonic()

    def hazirla(self, b):
        """Bu karenin bölge hedeflerini hesaplar, bütçeye göre hangilerinin çizileceğini seçer."""
        y, mono = self._durum(b), self._mono(b)
        if self._sutun is None:
            self._sutun = int(ALT_GEN // tema.font(ALT_BOY, "Medium").getlength("M"))
        self._ayar = goz_ayari(b.ayar)
        self._son_mono = mono
        if self.yasam is None:
            self.yasam = gz.GozYasami(mono, self.tohum, self._ayar)
        self.yasam.ayar = self._ayar
        duygu = getattr(y, "duygu", "")
        u = getattr(b, "uyari", None)                   # uyarı perdesi (zil, duyuru): yüzün üstüne gelir
        sessiz = bool(getattr(b, "sessiz", False))      # sensei-kip sessiz: replik yok, dinlenirken uykulu gözler
        # 0.6.1: ev nöbet kipindeyken yüz dinlenirken gözler "nöbette" (istemcinin istediği duygu ve replik önce gelir;
        # sessiz kipin uykulu gözünü geçersiz kılar). Etkin uçta "dinliyorum" yüzü önceliklidir (dinlenme değil).
        nobette = bool(getattr(b, "nobette", False)) and y.durum in yz.DINLENME and not getattr(y, "duygu", "")
        if sessiz and y.durum in yz.DINLENME and not duygu and not nobette:
            duygu = "uykulu"
        g = self._replik(b, y, mono, duygu, engel=u is not None or sessiz)
        replik_duygu = (g.duygu if g.duygu in gz.IFADELER else "notr") if g else ""
        if nobette and not duygu and not replik_duygu:
            duygu = "nobette"
        saat = time.strftime("%H:%M", b.lt)
        sayim = geri_sayim_metni(getattr(b, "zaman", ()))
        dinleme = getattr(b, "dinleme", None) or {}
        mik = yz.mik_renk_adi(dinleme)
        if u is not None:
            k = self.yasam.kare(mono, u["durum"], u["duygu"], u["degisim"], renk=u["renk"])
            dalga = _dalga_hedef_uyari(u, mono)
            altyazi = u["altyazi"]
            ust = ("YÜZ · " + u["etiket"], u["sag"] or sayim or saat, tema.VURGU if not u["sag"] and sayim else None, mik)
        else:
            karakter = getattr(y, "karakter", "") if y.durum not in yz.DINLENME else ""
            renk = gz.MAESTRO_RENK if karakter == "maestro" and y.durum not in gz.DURUM_RENK else None
            k = self.yasam.kare(mono, y.durum, duygu or replik_duygu, y.degisim, renk=renk)
            dalga = _dalga_hedef(y, mono, renk)
            altyazi = _altyazi_hedef(y, self._sutun, g.metin if g else None, yz.pasif_satir(dinleme),
                                     float(dinleme.get("pencere_kalan") or 0.0) if dinleme.get("uc") == "ben" else 0.0)
            sag = (sayim + " · " + saat) if sayim else saat
            if karakter:
                sag = karakter.upper() + " · " + sag
            if y.durum == "konusuyor":          # 0.7.1: konuşurken ekranın herhangi bir yerine dokunmak keser ve dinler
                sag = (karakter.upper() + " · " + SUSTUR_IPUCU_KISA) if karakter else SUSTUR_IPUCU
            etiket = ("NÖBETTE" if nobette else "SESSİZ" if sessiz and y.durum in yz.DINLENME
                      else self.yasam.etiket(y.durum))
            ust = ("YÜZ · " + etiket, sag,
                   tema.VURGU if sayim else (gz.MAESTRO_RENK if karakter == "maestro" else None), mik)
        hedef = {
            "ust": ust,
            "dalga_ust": dalga,
            "goz": (k, self._ayar["halka"], _mik_hedef(dinleme)),
            "dalga_alt": dalga,
            "altyazi": altyazi,
        }
        self.plan.planla(hedef, mono)
        self._bekliyor = self.plan.bekliyor(hedef)
        self._hazir = b

    def _replik(self, b, y, mono, duygu, engel=False):
        """O anki replik gösterimi (goz ifadesi + söz) ya da None. Gözler önce ifadeye geçer, söz sonra görünür.
        engel: uyarı perdesi var (replik çıkmaz)."""
        if self.replikci is None:
            havuz, kaynak, sayac = rp.havuz_yukle(self._replik_havuzu, b.ayar.get("hitap", ""),
                                                  rp.EK_YOLU if self._replik_havuzu else None)
            atlanan = {k: v for k, v in sayac.items() if v}
            print(f"replik havuzu: {len(havuz)} replik ({kaynak})"
                  + (f"; atlanan/düzeltilen: {atlanan}" if atlanan else ""), flush=True)
            self.replikci = rp.Replikci(havuz, mono, ayar=b.ayar,
                                        rastgele=None if self.tohum is None else random.Random(self.tohum))
        self.replikci.ayar_guncelle(b.ayar, mono)     # ayarlar sayfasından değiştiyse (yeniden başlatmadan)
        ruh = self.yasam.ruh
        uygun = (y.durum in yz.DINLENME and not duygu and not engel and ruh in ("uyanik", "uykulu", "uyuyor")
                 and not (y.durum == "mik_yok" and mono - y.degisim < yz.DONUS_SN))
        g = self.replikci.adim(mono, uygun, lambda: self._replik_baglami(b, y, mono), ifade=self.yasam.ifade,
                               ruh=ruh, mizac=self.yasam.mizac_agirlik(mono))
        metin = g.metin if g else None
        if metin and metin != self._replik_metin and g.duygu == "notr":
            self.yasam.kirp(mono)           # nötr sözde göz, söz göründüğü an bir kez kırpar
        self._replik_metin = metin
        return g

    def _replik_baglami(self, b, y, mono):
        du = b.durum
        s = b.sistem.olc() if b.sistem is not None else {}
        simdi_sorun, _ = guc_coz(du.guc_kod) if du is not None else (None, None)
        ext5v = du.guc_ext5v if du is not None else None
        sessiz = [mono - y.son_mesaj]
        if b.son_dokunus is not None:
            sessiz.append(mono - b.son_dokunus)
        if b.olaylar:
            sessiz.append(b.simdi - b.olaylar[-1]["zaman"])
        mik, t = self._mik
        if mono - t > 60:                   # /proc/asound dakikada bir okunur
            mik = rp.kayit_aygiti_var()
            self._mik = (mik, mono)
        if y.durum == "mik_yok":
            mik = False
        return rp.baglam_kur(
            b.lt, sicaklik=s.get("sicaklik"), calisma_sn=s.get("calisma_sn"),
            maestro_bagli=du.maestro_bagli if du is not None else None,
            voltaj_dusuk=bool(simdi_sorun and "DÜŞÜK VOLTAJ" in simdi_sorun)
            or (ext5v is not None and ext5v < rp.VOLTAJ_ESIK_V),
            sessiz_sn=min(sessiz), servis_sn=mono - self._baslangic, mik_var=mik)

    def replik_iste(self, mono):
        """Denetim `replik` komutu. Sayfa hiç çizilmediyse (replikçi yok) False."""
        if self.replikci is None:
            return False
        self.replikci.iste(mono)
        return True

    def tutuyor(self):
        """Replik sürüyor: bekleme döngüsü saate geçmesin (söz yarıda kesilmesin)."""
        return bool(self.replikci and self.replikci.suruyor(self._son_mono))

    def aralik(self, b):
        """İstenen kare aralığı (sn); None = olağan 1 Hz."""
        y, mono = self._durum(b), self._mono(b)
        u = getattr(b, "uyari", None)
        if u is not None and yz.zarf_etkin(u["zarf"], u["bas"], mono):
            return yz.ZARF_ADIM             # zil/kritik duyuru: çerçeve dalgası
        if yz.zarf_etkin(y.zarf, y.bas, mono):
            return yz.ZARF_ADIM             # konuşurken 10 kare/sn (göz animasyonu da bu hızda örneklenir)
        if self._bekliyor:
            return gz.ANIM_SN               # bekleyen bölgeler (durum geçişi kademesi) bitsin
        if self.yasam is not None and self.yasam.hareketli:
            return gz.ANIM_SN
        if self.yasam is not None:
            sonraki = self.yasam.sonraki
            if self.replikci is not None and self.replikci.sonraki_olay(mono) > mono:
                sonraki = min(sonraki, self.replikci.sonraki_olay(mono))
            kalan = sonraki - mono
            if kalan < 1.0:
                return max(0.02, kalan)     # sıradaki kırpma/bakış/replik tam zamanında başlasın
        return None

    def ozet(self, mono=None):
        """Denetim `durum` yanıtı için: göz yaşamı, ekranda gösterilen göz, replik."""
        if self.yasam is None:
            return None
        o = self.yasam.ozet(mono)
        if self.replikci is not None:
            o["replik"] = self.replikci.ozet(self._son_mono if mono is None else mono)
        g = self.plan.gosterilen.get("goz")
        if g is not None:
            k = g[0]
            o["gosterilen_yuk"] = [k.sol.yuk, k.sag.yuk]
            o["gosterilen_cx"] = [k.sol.cx, k.sag.cx]
            o["gosterilen_renk"] = list(k.renk)
            o["gosterilen_kas"] = bool(k.kas_sol or k.kas_sag)
        o["ayar"] = self._ayar
        return o

    def ciz(self, img, d, b):
        if self._hazir is not b:
            self.hazirla(b)
        g = self.plan.gosterilen
        # durağan süsler (her karede aynı: panele gitmez): çerçevenin köşeleri
        tema.koseler(d, 10, DALGA_UST_Y, 469, DALGA_ALT_Y, tema.CIZGI2, 10, hepsi=True)
        _dalga_ciz(d, g["dalga_ust"], DALGA_UST_Y, -1)
        _dalga_ciz(d, g["dalga_alt"], DALGA_ALT_Y, 1)
        k, halka = g["goz"][:2]
        _goz_ciz(img, d, k, halka)
        mh = g["goz"][2] if len(g["goz"]) > 2 else None
        if mh is not None:
            mik_ciz(d, *MIK_DUGME, MIK_RENK.get(mh[0], tema.SOLUK), dolu=mh[1])
            if len(mh) > 2 and mh[2] > 0:           # 0.7.1: takip penceresi açık: azalan halka (saat yönünde)
                x, y, r = MIK_DUGME
                d.arc((x - r - 4, y - r - 4, x + r + 4, y + r + 4), -90, -90 + 360 * mh[2],
                      fill=MIK_RENK.get(mh[0], tema.VURGU), width=2)
        _altyazi_ciz(d, g["altyazi"])

    def dokun(self, x, y, b):
        """Kalibre dokunuş: mikrofon düğmesi dinlemeyi alır/bırakır (ses istemcisine iletilir); başka yer sayfa çevirir."""
        g = self.plan.gosterilen.get("goz")
        x0, y0, x1, y1 = MIK_DOKUNMA
        if g is not None and len(g) > 2 and g[2] is not None and x0 <= x <= x1 and y0 <= y <= y1:
            f = getattr(b, "mik_dokun", None)
            if f is not None:
                f("dokunma")
                return True
        y_ = getattr(b, "yuz", None)
        f = getattr(b, "yanit_dokun", None)
        if y_ is not None and y_.durum == "konusuyor" and f is not None:
            f()                                     # 0.7.1: konuşurken dokunuş susturur ve dinler (uygulama da yakalar)
            return True
        return False
