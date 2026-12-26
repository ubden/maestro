"""Göz yaşamı: Cozmo/Vector tarzı ifadeli gözlerin saf mantığı (Pillow'suz; çizim sayfalar/yuz.py'de).

Model (Anki Cozmo/Vector "procedural face" ilkelerinden; pycozmo ve expressive-eyes depolarından yalnız fikir
alındı, kod kopyalanmadı; ölçüler ve zamanlamalar bu ekran, 480x320 SPI panel, için seçildi):

  - Her göz enden uzun, köşeleri iyice yuvarlatılmış bir dikdörtgendir; kenarında koyu halka, iç üst
    köşesinde ışık yansıması (parıltı) vardır: düz renk blok değil, göz olduğu belli olsun.
  - Duygu çoğunlukla göz kapaklarıyla verilir: üst kapak (oran + eğim + kavis; nötrde bile hafif kavisli kapak;
    iç köşe aşağıda = odaklı/kızgın, dış köşe aşağıda = üzgün/uykulu), alt kapak (yukarı kavis = mutlu "◠").
  - Kaş yalnız güçlü ifadelerde ve kısa süre (KAS_SN) görünür: şaşkın (iki kaş yukarı yay), meraklı (tek kaş),
    üzgün/hata (iç ucu kalkık eğik kaş). Nötrde kaş yok.
  - İfadeler arası geçiş ara değerlemeyle (GECIS_SN), bakış kayması ani (sakkad), arada 1-2 piksellik mikro
    sakkadlar; bakılan yöndeki göz büyür, öteki küçülür (paralaks); kırpmada göz kapanırken biraz genişler;
    uyanıkken çok hafif "nefes" (göz boyu ±1 px, saniyede bir adım); ara sıra çift kırpma.
  - Boşta (uyku/mik_yok) gözler kendi kendine yaşar: etrafa bakar, kırpar, ara sıra merak, mutluluk,
    şaşkınlık gösterir; zamanla uykulanır, uyur (kapalı, "nefes alan" gözler), sonra uyanır.

SPI bütçesi: panel yalnız değişen satırları alır, satır tam genişlikte gider (cerceve.py). Bu yüzden göz içi
dikey gradyansız çizilir (şekil değişince yalnız kenar satırları değişir), bütün değerler tam piksele yuvarlanır
(olay yokken kare kare aynı kalır) ve her animasyon ANIM_SN aralıklı birkaç kareyle sınırlıdır. Olay yokken sayfa
saniyede bir çizilir; sıradaki olayın anı `sonraki`'de durur.

Açılıp kapatılabilen özellikler (ayar.json, `goz_<ad>`): AYAR sözlüğü.
"""

import math
import random
from typing import NamedTuple

from . import yuz as yz

# ---------------------------------------------------------------- renkler (tema.py ile aynı; Pillow'suz)


def karistir(on, arka, oran):
    """on rengini arka üzerine oran (0..1) saydamlıkla bindirilmiş düz renk (tema.karistir ile aynı)."""
    return tuple(round(arka[i] + (on[i] - arka[i]) * oran) for i in range(3))


ZEMIN = (4, 8, 13)
VURGU = (92, 225, 255)
VURGU_SOLUK = (61, 142, 166)
YAZI = (217, 244, 251)
SOLUK = (115, 150, 164)
IYI = (88, 240, 176)
UYARI = (255, 181, 71)
KOTU = (255, 93, 108)

# Duygu renkleri temadan türer: camgöbeği taban; mutluluk/yaramazlık yeşile, düşünce ve üzüntü maviye/mora,
# şaşkınlık/masumluk beyaza, gurur soluk altına (kehribar + beyaz), sitem soluk pembeye kayar; uyku sönükleşir. Durumun kendi rengi varsa (onay kehribar, hata kırmızı, mikrofon yok gri)
# o geçerlidir (DURUM_RENK).
RENK = {
    "notr": VURGU,
    "odakli": karistir(YAZI, VURGU, 0.25),
    "merakli": VURGU,
    "dusunceli": karistir((168, 140, 255), VURGU, 0.6),
    "mutlu": karistir(IYI, VURGU, 0.7),
    "saskin": karistir(YAZI, VURGU, 0.55),
    "uzgun": karistir((70, 120, 255), VURGU, 0.6),
    "uykulu": karistir(VURGU_SOLUK, VURGU, 0.6),
    "uyuyor": VURGU_SOLUK,
    "endiseli": UYARI,
    "arayan": SOLUK,
    "masum": karistir(YAZI, VURGU, 0.35),
    "yaramaz": karistir(IYI, VURGU, 0.45),
    "gururlu": karistir(UYARI, YAZI, 0.5),        # soluk altın
    "sitemkar": karistir(KOTU, YAZI, 0.45),       # soluk pembe
    "heyecanli": karistir(YAZI, karistir(IYI, VURGU, 0.6), 0.35),
    "dikkatli": karistir(YAZI, VURGU, 0.15),      # etkin uç, dinliyor (0.6.0): parlak camgöbeği
    "nobette": karistir(YAZI, KOTU, 0.18),        # ev nöbet kipinde (0.6.1): televizyondaki Nöbetçi kırmızısı ailesi
}
DURUM_RENK = {"onay": UYARI, "hata": KOTU, "mik_yok": SOLUK}
# Hitapla devir (0.5.0): yanıtı Maestro karakteri verirken gözler kehribar-beyaz; SENSEI kendi renginde (camgöbeği).
MAESTRO_RENK = (255, 222, 168)

# Açılıp kapatılabilen özellikler: ayar.json'da "goz_parilti": false gibi (servis yeniden başlatılınca).
AYAR = {
    "parilti": True,       # iç üst köşede ışık yansıması
    "kas": True,           # güçlü ifadelerde kısa süreli kaş
    "paralaks": True,      # bakılan yöndeki göz büyür, öteki küçülür
    "nefes": True,         # uyanıkken göz boyu ±1 px salınım
    "mikro_sakkad": True,  # 1-2 piksellik küçük bakış sıçramaları
    "halka": True,         # göz kenarında koyu halka (çizim)
}

# ---------------------------------------------------------------- yerleşim ve zamanlama

ORTA = 240
GOZ_Y = 144               # göz merkezi (taban); üstte kaşa yer var
GOZ_ARA = 90              # göz merkezinin yüz ortasından yatay uzaklığı
GOZ_BOLGE = (48, 230)     # gözlerin ve kaşların çizildiği satırlar (sayfalar/yuz.py GOZ ile aynı)
BAKIS_X = 30              # bakış kayması sınırı (px)
BAKIS_Y = (-10, 8)
KAPALI_YUK = 6            # kırpmada gözün en ince hâli (px)
PARALAKS = (0.10, 0.08, 0.08)   # yakın göz genişlik/boy büyümesi, uzak göz küçülmesi (tam yana bakışta)
KIRPMA_GENISLEME = 0.10   # kapanırken genişleme (sıkış-uzama)
NEFES_PX = 1.2            # uyanık göz boyu salınımı (yuvarlanınca -1/0/+1 px)
NEFES_UYANIK_SN = 5.0
PARILTI_KAYMA = (0.15, 0.2)  # parıltı bakışın tersine bu oranda kayar

ANIM_SN = 0.08            # animasyon sürerken kare aralığı (~12 kare/sn)
GECIS_SN = 0.32           # ifade geçişi (4 kare)
SAKKAD_SN = 0.12          # bakış kayması (2 kare)
MIKRO_SAKKAD_ARA = (1.2, 3.2)
BOSLUK_SN = 1.6           # bu kadar kare çizilmediyse (sayfa görünmüyordu) bekleyen geçişler atlanır
NEFES_SN = 6.0            # uykuda parlaklık döngüsü (saniyede bir adım)
KAS_SN = 2.5              # kaşın ifade başladıktan sonra görünme süresi

# Kırpma: (bitiş sn, açıklık) adımları; son adımdan sonra göz açık (1.0)
KIRPMA = ((0.08, 0.42), (0.16, 0.05), (0.24, 0.45), (0.32, 0.85))
YAVAS_KIRPMA = ((0.12, 0.62), (0.24, 0.3), (0.48, 0.05), (0.64, 0.3), (0.80, 0.62), (0.92, 0.85))
CIFT_KIRPMA_ORANI = 0.15

# Boşta yaşam (uyku ve mik_yok): uyanık → uykulu → uyuyor → uyanıyor → uyanık …
RUH_SURE = {"uyanik": (50.0, 120.0), "uykulu": (7.0, 12.0), "uyuyor": (45.0, 150.0)}
UYANMA = ((0.0, "uykulu"), (0.9, "notr"), (1.7, "saskin"), (2.4, "notr"))   # (başlangıç sn, ifade)
UYANMA_SN = 3.0
MIKRO_ARA = (9.0, 22.0)   # uyanıkken iki "kendiliğinden ifade" arası (hangisi: mizaca göre, MIZACLAR)
RUH_ETIKET = {"uyanik": "BEKLEMEDE", "uykulu": "UYKULU", "uyuyor": "UYUYOR", "uyaniyor": "UYANIYOR"}

# Durum → ifade (istemci `duygu` vermezse). Boşta durumların ifadesi boşta yaşamdan gelir.
DURUM_IFADE = {"dinliyor": "dikkatli", "duyuyor": "odakli", "anliyor": "merakli", "dusunuyor": "dusunceli", "konusuyor": "notr",
               "onay": "endiseli", "hata": "uzgun", "mik_yok": "arayan"}

# Kırpma aralığı (sn) bağlama göre
KIRPMA_ARA = {"uykulu": (2.0, 4.0), "odakli": (3.0, 6.5), "konusuyor": (2.0, 4.5)}
KIRPMA_ARA_VARSAYILAN = (3.0, 6.5)
BOSTA_BAKIS_ARA = (1.5, 4.5)  # uyanık boştayken iki bakış kayması arası


# ---------------------------------------------------------------- şekil

class Goz(NamedTuple):
    """Tek göz. dx/dy taban merkeze göre (dx + = yüzden dışa), açılar derece."""
    gen: float = 104.0
    yuk: float = 136.0
    yaricap: float = 40.0
    dx: float = 0.0
    dy: float = 0.0
    ust: float = 0.0        # üst kapağın örttüğü oran (üstten)
    ust_aci: float = 0.0    # + iç köşe aşağıda (odaklı/kızgın), - dış köşe aşağıda (üzgün/uykulu)
    ust_kavis: float = 0.0  # + kapak kenarı ortada yukarı kavisli (doğal göz kapağı)
    alt: float = 0.0        # alt kapağın örttüğü oran (alttan)
    alt_aci: float = 0.0    # + iç köşe yukarıda
    kavis: float = 0.0      # 0 düz alt kapak, 1 yay (mutlu: göz "◠" olur)


class Ifade(NamedTuple):
    sol: Goz
    sag: Goz
    renk: tuple = VURGU
    parlak: float = 1.0


class Kas(NamedTuple):
    """Kaş: göz üstünden yükseklik (px), eğim (derece; + iç ucu yukarıda), yay yüksekliği (px), göz enine oranı."""
    yukseklik: float
    aci: float
    kavis: float
    oran: float


def _s(g, ad, parlak=1.0):
    return Ifade(g, g, RENK[ad], parlak)


NOTR = Goz(ust=0.15, ust_aci=-3, ust_kavis=1.0)     # nötrde de kubbe biçimli, dışa hafif eğik üst kapak
IFADELER = {
    "notr": _s(NOTR, "notr"),
    "odakli": _s(Goz(gen=108, yuk=134, yaricap=40, dx=-4, ust=0.18, ust_aci=7, ust_kavis=0.6), "odakli"),
    "merakli": Ifade(Goz(gen=110, yuk=142, yaricap=44, dy=-4, ust=0.08, ust_kavis=0.8),
                     Goz(gen=98, yuk=116, yaricap=36, dy=6, ust=0.22, ust_aci=-6, ust_kavis=0.6), RENK["merakli"]),
    "dusunceli": _s(Goz(gen=100, yuk=124, yaricap=38, ust=0.26, ust_aci=5, ust_kavis=0.6), "dusunceli"),
    "mutlu": _s(Goz(gen=116, yuk=92, yaricap=46, dy=-8, alt=0.60, kavis=1.0), "mutlu"),
    "saskin": _s(Goz(gen=112, yuk=142, yaricap=48, dx=4), "saskin"),
    "uzgun": _s(Goz(gen=102, yuk=118, yaricap=36, dy=8, ust=0.30, ust_aci=-16), "uzgun"),
    "endiseli": _s(Goz(gen=102, yuk=126, yaricap=38, dy=4, ust=0.24, ust_aci=-8, ust_kavis=0.8), "endiseli"),
    "arayan": Ifade(Goz(gen=102, yuk=112, yaricap=36, ust=0.16), Goz(gen=102, yuk=124, yaricap=38, ust=0.14,
                                                                       ust_kavis=1.0), RENK["arayan"]),
    "uykulu": _s(Goz(gen=106, yuk=122, yaricap=38, dy=8, ust=0.52, ust_aci=-5, ust_kavis=0.5), "uykulu", 0.85),
    "uyuyor": _s(Goz(gen=100, yuk=8, yaricap=4, dy=18), "uyuyor", 0.75),
    # masum: iri, yukarı bakan, iç köşeleri kalkık "yavru" gözler
    "masum": _s(Goz(gen=110, yuk=140, yaricap=48, dy=-2, ust=0.08, ust_aci=-9, ust_kavis=0.8), "masum"),
    # yaramaz: bir göz açık, öteki içe eğik kapakla kısık (sırıtış), yan bakış
    "yaramaz": Ifade(Goz(gen=106, yuk=130, yaricap=42, ust=0.12, ust_aci=-4, ust_kavis=0.8),
                     Goz(gen=104, yuk=104, yaricap=36, dy=8, ust=0.30, ust_aci=12, alt=0.14, kavis=1.0),
                     RENK["yaramaz"]),
    # gururlu: yarı kapalı üst kapak, hafif yukarı kavisli alt kapak (kendinden memnun), yukarı bakış
    "gururlu": _s(Goz(gen=110, yuk=116, yaricap=40, dy=-2, ust=0.30, ust_aci=-3, ust_kavis=0.4, alt=0.14,
                      kavis=1.0), "gururlu"),
    # sitemkâr: kısık, içe eğik kapak (kaşlar çatık), yan bakış
    "sitemkar": _s(Goz(gen=104, yuk=112, yaricap=36, dy=4, ust=0.30, ust_aci=11, ust_kavis=0.2), "sitemkar"),
    # heyecanlı: iri, alt kapak hafif gülümser
    "heyecanli": _s(Goz(gen=114, yuk=144, yaricap=48, dy=-2, alt=0.14, kavis=1.0), "heyecanli"),
    # dikkatli (0.6.0, etkin uç "dinliyorum"): açık, hafif kalkık, kapak ince; bakış karşısındakinde (saatlerce sürebilir: sakin)
    "dikkatli": _s(Goz(gen=108, yuk=140, yaricap=44, dy=-2, ust=0.06, ust_aci=-1, ust_kavis=0.8), "dikkatli"),
    # nöbette (0.6.1): tetikte, kısık (üst kapak düz ve hafif içe eğik), alt kapak hafif kalkık; bakış yavaşça tarar
    "nobette": _s(Goz(gen=112, yuk=112, yaricap=38, dy=2, ust=0.24, ust_aci=5, ust_kavis=0.3, alt=0.08), "nobette"),
}
# Kaşlar: (sol, sağ); None = o gözde kaş yok
KASLAR = {
    "saskin": (Kas(16, 0, 6, 0.74), Kas(16, 0, 6, 0.74)),
    "merakli": (Kas(14, 0, 5, 0.70), None),
    "uzgun": (Kas(12, 14, 2, 0.72), Kas(12, 14, 2, 0.72)),
    "masum": (Kas(12, 10, 3, 0.66), Kas(12, 10, 3, 0.66)),
    "yaramaz": (Kas(14, -6, 5, 0.70), None),
    "sitemkar": (Kas(10, -14, 1, 0.72), Kas(10, -14, 1, 0.72)),
    "heyecanli": (Kas(16, 0, 6, 0.74), Kas(16, 0, 6, 0.74)),
}
# Mizaç: boşta kendiliğinden ifadeleri ve replik seçimini birlikte ağırlıklandıran ruh hâli (MIZAC_SURE'de bir değişir)
MIZACLAR = {
    "neseli": {"mutlu": 3.0, "heyecanli": 2.0, "gururlu": 1.5, "yaramaz": 1.0},
    "merakli": {"merakli": 3.0, "dusunceli": 2.0, "saskin": 2.0, "masum": 1.0},
    "sakin": {"notr": 2.0, "masum": 1.5, "dusunceli": 1.5, "mutlu": 1.0},
    "yaramaz": {"yaramaz": 3.0, "gururlu": 2.0, "sitemkar": 1.5, "mutlu": 1.0},
}
MIZAC_SURE = (240.0, 600.0)
MIKRO_SURE = {"merakli": (2.0, 3.5), "mutlu": (1.6, 2.8), "saskin": (0.9, 1.3), "dusunceli": (2.0, 3.0),
              "heyecanli": (1.2, 2.0), "gururlu": (1.8, 2.8), "yaramaz": (1.8, 3.0), "masum": (1.8, 2.8),
              "sitemkar": (1.5, 2.5)}
MIKRO_YOK_AGIRLIK = 1.5   # mikro ifade anı geldiğinde hiçbir şey yapmama ağırlığı
assert set(yz.DUYGULAR) <= set(IFADELER)
assert set(DURUM_IFADE.values()) <= set(IFADELER)


def _ara(a, b, u):
    return a + (b - a) * u


def ara_goz(a, b, u):
    return Goz(*(_ara(x, y, u) for x, y in zip(a, b)))


def ara_ifade(a, b, u):
    return Ifade(ara_goz(a.sol, b.sol, u), ara_goz(a.sag, b.sag, u),
                 tuple(_ara(x, y, u) for x, y in zip(a.renk, b.renk)), _ara(a.parlak, b.parlak, u))


def yumusak(u):
    """Yumuşak başlayıp yumuşak biten geçiş eğrisi (0..1 → 0..1)."""
    u = min(1.0, max(0.0, u))
    return u * u * (3 - 2 * u)


def kirpma_acikligi(t, adimlar=KIRPMA):
    """Kırpma başlangıcından t sn sonra gözün açıklığı (1 açık, ~0 kapalı)."""
    if t < 0:
        return 1.0
    for son, a in adimlar:
        if t < son:
            return a
    return 1.0


class CizimGozu(NamedTuple):
    """Ekrana çizilecek tek göz; hepsi tam sayı (aynı değer = aynı pikseller)."""
    cx: int
    cy: int
    gen: int
    yuk: int
    yaricap: int
    ust: int        # px
    ust_aci: int    # derece
    ust_kavis: int  # 0..20
    alt: int        # px
    alt_aci: int
    kavis: int      # 0..20


class CizimKasi(NamedTuple):
    cx: int
    y: int          # kaşın uçlarının satırı (yay yukarı kalkar)
    yari: int       # yarı uzunluk
    aci: int
    kavis: int


class Kare(NamedTuple):
    sol: CizimGozu
    sag: CizimGozu
    renk: tuple     # parlaklık uygulanmış son renk
    z: int          # uyurken "z" sayısı (0..3)
    kas_sol: object = None      # CizimKasi | None
    kas_sag: object = None
    parilti: object = None      # (dx, dy) parıltının bakışa göre kayması | None (gizli)


def yerlestir(g, yon, gx, gy, acik, paralaks=True, nefes_px=0):
    """Goz → (CizimGozu, kırpmasız üst kenar satırı). yon -1 sol göz, +1 sağ göz; (gx, gy) bakış;
    acik kırpma açıklığı."""
    k = min(1.0, abs(gx) / BAKIS_X) if paralaks else 0.0
    yakin = gx * yon > 0                  # bakılan yöndeki göz büyür, öteki küçülür
    b_gen, b_yuk, kucul = PARALAKS
    gen = g.gen * (1.0 + b_gen * k if yakin else 1.0 - kucul * k)
    yuk = g.yuk * (1.0 + b_yuk * k if yakin else 1.0 - kucul * k)
    if yuk > 20:
        yuk += nefes_px
    acik_ust = round(GOZ_Y + g.dy + gy) - round(yuk) // 2
    if acik < 1.0 and yuk > KAPALI_YUK:
        yuk = max(KAPALI_YUK, yuk * acik)
        gen *= 1.0 + KIRPMA_GENISLEME * (1.0 - acik)
    r = min(g.yaricap * (1.0 + b_yuk * k if yakin else 1.0), yuk / 2, gen / 2)
    c = CizimGozu(
        cx=round(ORTA + yon * (GOZ_ARA + g.dx) + gx), cy=round(GOZ_Y + g.dy + gy),
        gen=round(gen), yuk=round(yuk), yaricap=round(r),
        ust=round(g.ust * yuk), ust_aci=round(g.ust_aci), ust_kavis=round(g.ust_kavis * 20),
        alt=round(g.alt * yuk), alt_aci=round(g.alt_aci), kavis=round(g.kavis * 20))
    return c, acik_ust


def kas_yerlestir(kas, c, acik_ust):
    """Kaşı gözün (kırpmasız) üst kenarına göre yerleştirir; göz bölgesinin dışına çıkmaz."""
    yari = round(c.gen * kas.oran / 2)
    egim = abs(math.tan(math.radians(kas.aci))) * yari
    y = max(GOZ_BOLGE[0] + 3 + round(kas.kavis + egim), acik_ust - round(kas.yukseklik))
    return CizimKasi(cx=c.cx, y=y, yari=yari, aci=round(kas.aci), kavis=round(kas.kavis))


# ---------------------------------------------------------------- çerçeve dalgası

DALGA_X = (24, 456)       # dalganın yatay aralığı (uçlarda genlik 0: köşeler kıpırdamaz)
DALGA_ADIM = 6            # px; nokta aralığı
DALGA_GENLIK = 8          # px; en büyük sapma
DALGA_HIZ = 700.0         # px/sn; zarf merkezden kenarlara bu hızla yayılır
DALGA_BOY = 46.0          # px; dalga boyu
DALGA_HZ = 1.6            # dalga merkezden dışa doğru akar (kenar başına ~5 kare/sn güncellenir)
DALGA_XLER = tuple(range(DALGA_X[0], DALGA_X[1] + 1, DALGA_ADIM))
DINLEME_DALGA_OLCEK = 0.5   # dinlerken (dinliyor/duyuyor) dalga konuşmadakinin yarısı: ince, mikrofon düzeyiyle


def dalga(zarf, bas, simdi, olcek=1.0):
    """Zarfın sürdüğü çerçeve dalgası: DALGA_XLER noktalarındaki tam sayı sapmalar; hepsi 0 ise None.
    olcek: genlik katı (0.6.0: dinlerken mikrofon düzeyi ince dalga, DINLEME_DALGA_OLCEK)."""
    if not zarf:
        return None
    x0, x1 = DALGA_X
    yari = (x1 - x0) / 2
    sapma = []
    for x in DALGA_XLER:
        d = abs(x - ORTA)
        a = yz.zarf_degeri(zarf, bas, simdi - d / DALGA_HIZ)
        if a <= 0.0:
            sapma.append(0)
            continue
        pencere = math.sin(math.pi * (x - x0) / (x1 - x0)) ** 0.7 * (1.0 - 0.3 * d / yari)
        sapma.append(round(olcek * DALGA_GENLIK * a * pencere * math.sin(2 * math.pi * (d / DALGA_BOY - DALGA_HZ * simdi))))
    return tuple(sapma) if any(sapma) else None


# ---------------------------------------------------------------- göz yaşamı

class GozYasami:
    """Gözün o anki görünümü: taban ifade (durum/duygu ya da boşta yaşam), geçişler, kırpma, bakış.

    kare(simdi, ...) her çizilen karede bir kez çağrılır (zamanlayıcıları ilerletir) ve Kare döndürür.
    Sonra: `hareketli` (animasyon sürüyor: ANIM_SN aralıkla çiz), `sonraki` (sıradaki olayın anı).
    ayar: AYAR anahtarlarından değişenler (sayfa her karede verir).
    """

    def __init__(self, simdi=0.0, tohum=None, ayar=None):
        self.r = random.Random(tohum)
        self.ayar = dict(AYAR, **(ayar or {}))
        notr = IFADELER["notr"]
        self._kaynak = self._hedef = notr
        self._gecis_bas = -math.inf
        self._bakis_kaynak = self._bakis_hedef = (0.0, 0.0)
        self._bakis_bas = -math.inf
        self._bakis_sira = 0
        self._mikro_ofset = (0, 0)
        self.sonraki_mikro_sakkad = simdi + self.r.uniform(*MIKRO_SAKKAD_ARA)
        self._kirpma_bas = -math.inf
        self._kirpma_adim = KIRPMA
        self._cift = False
        self.sonraki_kirpma = simdi + self.r.uniform(1.5, 3.5)
        self.sonraki_bakis = simdi + self.r.uniform(0.8, 2.0)
        self.ruh = "uyanik"
        self.ruh_bas = simdi
        self.ruh_bitis = simdi + self.r.uniform(*RUH_SURE["uyanik"])
        self.mizac = self.r.choice(sorted(MIZACLAR))
        self.mizac_bitis = simdi + self.r.uniform(*MIZAC_SURE)
        self.mikro = None
        self.mikro_bitis = -math.inf
        self.sonraki_mikro = simdi + self.r.uniform(*MIKRO_ARA)
        self._durum = None
        self._son_kare = None
        self.ifade = "notr"
        self._ifade_bas = simdi
        self.hareketli = False
        self.sonraki = math.inf
        self.son = None
        self.acik = 1.0

    # ------------------------------------------------------------ ana adım
    def kare(self, simdi, durum="uyku", duygu="", degisim=0.0, renk=None):
        """renk: gözün rengini zorla (uyarı perdesi, Maestro karakteri); None: durum/ifadeden."""
        ilk = self._son_kare is None
        if not ilk and simdi - self._son_kare > BOSLUK_SN:
            self._yeniden_basla(simdi)
        self._son_kare = simdi
        if durum != self._durum:
            onceki, self._durum = self._durum, durum
            self._durum_degisti(simdi, onceki, durum)

        ad = self._taban(simdi, durum, duygu, degisim)
        if ad != self.ifade:
            self.ifade, self._ifade_bas = ad, simdi
        hedef = IFADELER[ad]._replace(renk=tuple(renk) if renk else DURUM_RENK.get(durum, RENK[ad]))
        if hedef != self._hedef:
            self._kaynak = hedef if ilk else self._ifade_simdi(simdi)   # ilk karede geçiş yok
            self._hedef = hedef
            self._gecis_bas = -math.inf if ilk else simdi
        gecis = simdi - self._gecis_bas < GECIS_SN
        uyuyor = ad == "uyuyor"

        # kırpma
        if self._kirpma_bas > -math.inf and simdi - self._kirpma_bas >= self._kirpma_adim[-1][0]:
            self._kirpma_bas = -math.inf
            if self._cift:
                self._cift = False
                self.sonraki_kirpma = min(self.sonraki_kirpma, simdi + 0.1)
        kirpar = not uyuyor and self._hedef.sol.yuk > 20
        if not kirpar:
            self._kirpma_bas = -math.inf
            self.sonraki_kirpma = max(self.sonraki_kirpma, simdi + 1.0)
        elif self._kirpma_bas == -math.inf and simdi >= self.sonraki_kirpma and not gecis:
            self._kirpma_bas = simdi
            self._kirpma_adim = YAVAS_KIRPMA if ad == "uykulu" else KIRPMA
            if not self._cift and self.r.random() < CIFT_KIRPMA_ORANI:
                self._cift = True
            baglam = ad if ad in KIRPMA_ARA else durum
            self.sonraki_kirpma = simdi + self.r.uniform(*KIRPMA_ARA.get(baglam, KIRPMA_ARA_VARSAYILAN))

        # bakış ve mikro sakkad
        if simdi >= self.sonraki_bakis:
            hedef_bakis, ara = self._bakis_sec(ad, durum)
            if hedef_bakis != self._bakis_hedef:
                self._bakis_kaynak = self._bakis_simdi(simdi)
                self._bakis_hedef = hedef_bakis
                self._bakis_bas = simdi
            self._mikro_ofset = (0, 0)
            self.sonraki_bakis = simdi + ara
            self.sonraki_mikro_sakkad = max(self.sonraki_mikro_sakkad, simdi + MIKRO_SAKKAD_ARA[0])
        mikro_acik = self.ayar["mikro_sakkad"] and not uyuyor and ad != "uykulu"
        if mikro_acik and simdi >= self.sonraki_mikro_sakkad:
            if simdi - self._bakis_bas >= SAKKAD_SN and not gecis:
                r = self.r
                self._mikro_ofset = (0, 0) if r.random() < 0.3 else (r.choice((-2, -1, 1, 2)), r.choice((-1, 0, 1)))
            self.sonraki_mikro_sakkad = simdi + self.r.uniform(*MIKRO_SAKKAD_ARA)
        elif not mikro_acik:
            self._mikro_ofset = (0, 0)

        # birleştir
        ifade = self._ifade_simdi(simdi)
        gx, gy = self._bakis_simdi(simdi)
        gx, gy = gx + self._mikro_ofset[0], gy + self._mikro_ofset[1]
        acik = kirpma_acikligi(simdi - self._kirpma_bas, self._kirpma_adim) if self._kirpma_bas > -math.inf else 1.0
        self.acik = acik
        nefes = 0
        if self.ayar["nefes"] and not uyuyor:
            nefes = round(NEFES_PX * math.sin(2 * math.pi * math.floor(simdi) / NEFES_UYANIK_SN))
        paralaks = self.ayar["paralaks"]
        sol, sol_ust = yerlestir(ifade.sol, -1, gx, gy, acik, paralaks, nefes)
        sag, sag_ust = yerlestir(ifade.sag, +1, gx, gy, acik, paralaks, nefes)
        parlak = ifade.parlak
        z = 0
        if uyuyor and not gecis:
            t = math.floor(simdi)            # saniyede bir adım: seyrek "nefes"
            parlak *= 0.8 + 0.2 * math.sin(2 * math.pi * t / NEFES_SN)
            z = int(t) % 4
        parlak = round(parlak * 20) / 20
        renk = tuple(round(v) for v in karistir(ifade.renk, ZEMIN, parlak))
        kas_sol = kas_sag = None
        kaslar = KASLAR.get(ad)
        if kaslar and self.ayar["kas"] and simdi - self._ifade_bas < KAS_SN \
                and simdi - self._gecis_bas >= GECIS_SN / 2:
            if kaslar[0]:
                kas_sol = kas_yerlestir(kaslar[0], sol, sol_ust)
            if kaslar[1]:
                kas_sag = kas_yerlestir(kaslar[1], sag, sag_ust)
        parilti = None
        if self.ayar["parilti"] and acik >= 0.6 and min(sol.yuk, sag.yuk) >= 40:
            parilti = (round(-gx * PARILTI_KAYMA[0]), round(-gy * PARILTI_KAYMA[1]))
        k = Kare(sol, sag, renk, z, kas_sol, kas_sag, parilti)
        self.son = k

        kirpiyor = self._kirpma_bas > -math.inf
        bakiyor = simdi - self._bakis_bas < SAKKAD_SN
        self.hareketli = gecis or kirpiyor or bakiyor
        adaylar = [self.sonraki_bakis]
        if kirpar:
            adaylar.append(self.sonraki_kirpma)
        if mikro_acik:
            adaylar.append(self.sonraki_mikro_sakkad)
        if kaslar and self.ayar["kas"]:
            adaylar.append(self._ifade_bas + KAS_SN)
        if durum in yz.DINLENME and not duygu:
            adaylar.append(self.ruh_bitis)
            if self.ruh == "uyanik":
                adaylar.append(self.mikro_bitis if self.mikro else self.sonraki_mikro)
            elif self.ruh == "uyaniyor":
                adaylar += [self.ruh_bas + t for t, _ in UYANMA if self.ruh_bas + t > simdi]
        if durum == "mik_yok":
            adaylar.append(degisim + yz.DONUS_SN)
        gelecek = [t for t in adaylar if t > simdi]
        self.sonraki = min(gelecek) if gelecek else math.inf
        return k

    # ------------------------------------------------------------ yardımcılar
    def _ifade_simdi(self, simdi):
        u = (simdi - self._gecis_bas) / GECIS_SN
        if u >= 1.0:
            return self._hedef
        return ara_ifade(self._kaynak, self._hedef, yumusak(u))

    def _bakis_simdi(self, simdi):
        t = simdi - self._bakis_bas
        if t >= SAKKAD_SN:
            return self._bakis_hedef
        u = 0.65 if t < SAKKAD_SN / 2 else 1.0
        (x0, y0), (x1, y1) = self._bakis_kaynak, self._bakis_hedef
        return (x0 + (x1 - x0) * u, y0 + (y1 - y0) * u)

    def _yeniden_basla(self, simdi):
        """Sayfa bir süre görünmedi: yarım kalan geçişleri bitmiş say, olayları şimdiden planla."""
        self._kaynak = self._hedef
        self._gecis_bas = -math.inf
        self._bakis_kaynak = self._bakis_hedef
        self._bakis_bas = -math.inf
        self._kirpma_bas = -math.inf
        self._cift = False
        self.sonraki_kirpma = max(self.sonraki_kirpma, simdi + self.r.uniform(0.8, 2.5))
        self.sonraki_bakis = max(self.sonraki_bakis, simdi + self.r.uniform(0.5, 1.5))
        self.sonraki_mikro_sakkad = max(self.sonraki_mikro_sakkad, simdi + self.r.uniform(*MIKRO_SAKKAD_ARA))

    def _durum_degisti(self, simdi, onceki, durum):
        if durum in yz.DINLENME:
            if onceki not in yz.DINLENME:       # konuşma/iş bitti ya da açılış: uyanık başla
                self._ruh_kur("uyanik", simdi)
            return
        uykudaydi = onceki in yz.DINLENME and self.ruh in ("uyuyor", "uykulu", "uyaniyor")
        self.mikro = None
        self.sonraki_bakis = simdi            # yeni duruma hemen bak
        if uykudaydi:                         # uyandırıldı: geçiş bitince çift kırp
            self._cift = True
            self.sonraki_kirpma = simdi + GECIS_SN + 0.04
        else:
            self.sonraki_kirpma = max(simdi + GECIS_SN + 0.3, min(self.sonraki_kirpma, simdi + 2.5))

    def kirp(self, simdi):
        """Hemen (sıradaki karede) bir kez kırp."""
        self.sonraki_kirpma = min(self.sonraki_kirpma, simdi)

    def mizac_agirlik(self, simdi=None):
        """O anki mizacın duygu ağırlıkları (replik seçimi de bunu kullanır). simdi verilirse süresi dolan mizaç değişir."""
        if simdi is not None and simdi >= self.mizac_bitis:
            self.mizac = self.r.choice([m for m in sorted(MIZACLAR) if m != self.mizac])
            self.mizac_bitis = simdi + self.r.uniform(*MIZAC_SURE)
        return MIZACLAR[self.mizac]

    def _ruh_kur(self, ruh, t):
        self.ruh, self.ruh_bas = ruh, t
        self.ruh_bitis = t + (UYANMA_SN if ruh == "uyaniyor" else self.r.uniform(*RUH_SURE[ruh]))
        self.mikro = None
        if ruh == "uyanik":
            self.sonraki_mikro = t + self.r.uniform(*MIKRO_ARA)
        elif ruh == "uyaniyor":
            self._cift = True
            self.sonraki_kirpma = t + UYANMA[1][0] + 0.06

    def _ruh_ilerle(self):
        sira = {"uyanik": "uykulu", "uykulu": "uyuyor", "uyuyor": "uyaniyor", "uyaniyor": "uyanik"}
        self._ruh_kur(sira[self.ruh], self.ruh_bitis)

    def _taban(self, simdi, durum, duygu, degisim):
        if duygu in IFADELER:
            return duygu
        if durum == "mik_yok" and simdi - degisim < yz.DONUS_SN:
            return "arayan"
        if durum not in yz.DINLENME:
            return DURUM_IFADE.get(durum, "notr")
        while simdi >= self.ruh_bitis:
            self._ruh_ilerle()
        if self.ruh == "uyanik":
            if self.mikro and simdi >= self.mikro_bitis:
                self.mikro = None
                self.sonraki_mikro = simdi + self.r.uniform(*MIKRO_ARA)
            if self.mikro is None and simdi >= self.sonraki_mikro:
                ad, sure = self._mikro_sec(simdi)
                if ad:
                    self.mikro, self.mikro_bitis = ad, simdi + sure
                    self.sonraki_bakis = simdi
                else:
                    self.sonraki_mikro = simdi + self.r.uniform(*MIKRO_ARA)
            return self.mikro or "notr"
        if self.ruh == "uyaniyor":
            t = simdi - self.ruh_bas
            ad = UYANMA[0][1]
            for bas, a in UYANMA:
                if t >= bas:
                    ad = a
            return ad
        return self.ruh

    def _mikro_sec(self, simdi):
        """Kendiliğinden ifade: mizacın ağırlıklarıyla (ya da hiç). (ad | None, süre)"""
        agirlik = self.mizac_agirlik(simdi)
        adaylar = [ad for ad in agirlik if ad in MIKRO_SURE]
        secim = self.r.choices(adaylar + [None], weights=[agirlik[a] for a in adaylar] + [MIKRO_YOK_AGIRLIK])[0]
        if secim is None:
            return None, 0.0
        return secim, self.r.uniform(*MIKRO_SURE[secim])

    def _bakis_sec(self, ad, durum):
        """(hedef (gx, gy), sonraki bakışa kadar sn)"""
        r = self.r
        self._bakis_sira += 1
        sira = self._bakis_sira % 2
        if ad == "uyuyor":
            return (0.0, 0.0), 5.0
        if ad == "uykulu":
            return (r.uniform(-8, 8), r.uniform(2, 8)), r.uniform(3.0, 6.0)
        if ad == "arayan":
            return ((-BAKIS_X if sira else BAKIS_X), r.uniform(-2, 4)), r.uniform(0.9, 1.8)
        if ad == "dusunceli":
            return ((-22.0 if sira else 22.0), -10.0), r.uniform(1.6, 3.2)
        if ad == "merakli":
            return ((r.choice((-16.0, 16.0)) if durum in yz.DINLENME else r.uniform(-10, 10)), -2.0), r.uniform(1.5, 3.0)
        if ad in ("mutlu", "saskin", "heyecanli"):
            return (0.0, -2.0), r.uniform(1.5, 3.0)
        if ad == "masum":
            return (r.uniform(-4, 4), -4.0), r.uniform(2.0, 3.5)
        if ad == "gururlu":
            return (r.uniform(-8, 8), -6.0), r.uniform(2.0, 3.5)
        if ad in ("yaramaz", "sitemkar"):
            return (r.choice((-18.0, 18.0)), 2.0), r.uniform(1.8, 3.2)
        if durum == "onay":
            return ((0.0, 8.0) if sira else (r.uniform(-6, 6), 0.0)), r.uniform(1.5, 3.0)
        if durum == "hata":
            return (r.uniform(-8, 8), r.uniform(4, 8)), r.uniform(3.0, 6.0)
        if ad == "odakli":
            return (r.uniform(-6, 6), r.uniform(-3, 3)), r.uniform(2.5, 6.0)
        if ad == "nobette":                     # nöbette: soldan sağa ve geri yavaş tarama (adım adım)
            yol = (-26.0, -13.0, 0.0, 13.0, 26.0, 13.0, 0.0, -13.0)
            return (yol[self._bakis_sira % len(yol)], 1.0), r.uniform(1.1, 1.5)
        if ad == "dikkatli":                    # dinlerken: çoğunlukla karşısındakine, arada küçük kayma
            if r.random() < 0.6:
                return (0.0, 0.0), r.uniform(3.0, 7.0)
            return (r.uniform(-8, 8), r.uniform(-3, 2)), r.uniform(1.5, 3.5)
        if durum == "konusuyor":
            if r.random() < 0.4:
                return (0.0, 0.0), r.uniform(1.8, 4.5)
            return (r.uniform(-14, 14), r.uniform(-4, 4)), r.uniform(1.8, 4.5)
        # boşta, uyanık: etrafa bakın
        if r.random() < 0.3:
            return (0.0, 0.0), r.uniform(*BOSTA_BAKIS_ARA)
        return (r.uniform(-BAKIS_X, BAKIS_X), r.uniform(*BAKIS_Y)), r.uniform(*BOSTA_BAKIS_ARA)

    # ------------------------------------------------------------ durum
    def etiket(self, durum):
        """Üst şeritteki durum etiketi: boşta ruh hâli, değilse durumun adı."""
        if durum == "uyku":
            return RUH_ETIKET.get(self.ruh, "UYKU")
        return yz.ETIKET.get(durum, durum.upper())

    def ozet(self, simdi=None):
        k = self.son
        return {
            "ifade": self.ifade,
            "ruh": self.ruh,
            "mizac": self.mizac,
            "mikro": self.mikro,
            "renk": list(k.renk) if k else None,
            "kirpma_acikligi": round(self.acik, 2),
            "bakis": [round(v, 1) for v in self._bakis_hedef],
            "kas": bool(k and (k.kas_sol or k.kas_sag)),
            "hareketli": self.hareketli,
            "sonraki_sn": None if simdi is None or self.sonraki == math.inf else round(self.sonraki - simdi, 2),
            "goz_yuk": [k.sol.yuk, k.sag.yuk] if k else None,
        }
