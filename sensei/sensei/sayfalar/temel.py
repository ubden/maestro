"""Sayfa temel sınıfı ve tüm sayfalarda ortak HUD çerçevesi (üst şerit, köşeler, sayfa noktaları)."""

import time
from collections import OrderedDict
from dataclasses import dataclass

from .. import tema

UST_SERIT_ALT = 24      # üst şeridin alt çizgisi
ICERIK_UST = 30
ICERIK_ALT = 298        # altında sayfa noktaları


@dataclass
class Baglam:
    simdi: float
    lt: time.struct_time
    durum: object       # veri.Durum
    sistem: object      # veri.SistemOlcer
    ayar: dict
    gen: int
    yuk: int
    no: int
    toplam: int
    yuz: object = None      # yuz.YuzDurumu (yoksa yüz sayfası "uyku" çizer)
    olaylar: tuple = ()     # son olaylar (eskiden yeniye), `olay` komutundan
    mono: float = None      # time.monotonic() (yüz animasyonları; yoksa sayfa kendisi okur)
    son_dokunus: float = None   # son dokunuş/elle sayfa seçimi, monotonic (yüzün replikleri için)
    uyari: dict = None          # görünen uyarı perdesi (uyari.UyariYoneticisi.gorunum): zil, duyuru
    zaman: tuple = ()           # etkin zamanlayıcılar, en yakın önce: ((etiket, kalan sn), ...) (geri sayım bandı)
    duyurular: tuple = ()       # son duyurular (eskiden yeniye; Maestro sayfası)
    sessiz: bool = False        # sensei-kip sessiz: replik yok, dinlenirken gözler uykulu
    dinleme: dict = None        # 0.6.0: ses istemcisinin dinleme durumu (yuz.DinlemeDurumu.gecerli: mik, uc, yer, tur, ses)
    mik_dokun: object = None    # 0.6.0: mik_dokun(neden): dinlemeyi al/bırak isteğini ses istemcisine iletir
    yanit_dokun: object = None  # 0.7.1: SENSEI konuşurken dokunuş → sustur ve dinle
    nobet: tuple = None         # 0.6.1: ev nöbet kipi ibaresi (nobet.NobetDurumu.ibare: sol, sağ, renk adı) ya da None
    nobette: bool = False       # 0.6.1: nöbet açık (yüz dinlenirken gözler "nöbette")


class Sayfa:
    """Yeni sayfa: bundan türet, ad/baslik ver, ciz() yaz, sayfalar/__init__.py listesine ekle.

    ciz() her saniye tüm sayfayı baştan çizer; fb'ye yalnız değişen pikseller gider,
    bu yüzden sayfanın kendisi "neresi değişti" hesabı yapmak zorunda değildir.

    İsteğe bağlı kancalar (yüz sayfası kullanır): aralik(b) → saniyeden kısa kare aralığı ya da
    None; hazirla(b) → üst şerit çizilmeden önce çağrılır; acildi() → sayfa ekrana yeni geldi.
    """

    ad = "sayfa"        # denetim komutlarında kullanılan makine adı
    baslik = "SAYFA"    # üst şeritte görünen ad

    def sag_baslik(self, b):
        return time.strftime("%H:%M:%S", b.lt)

    def ciz(self, img, d, b):
        raise NotImplementedError

    def dokun(self, x, y, b):
        """Kalibre ekran koordinatında dokunuş. İşlendiyse True (değilse sonraki sayfaya geçilir)."""
        return False


_SERIT_ONBELLEK = OrderedDict()   # (gen, başlık, sağ) → zemin + şerit kesiti (satır 0-24)
SERIT_ONBELLEK_EN_COK = 32


MIK_RENKLERI = {"soluk": tema.SOLUK, "camgobegi": tema.VURGU_SOLUK, "vurgu": tema.VURGU, "kirmizi": tema.KOTU}


def ust_serit(d, gen, baslik, sag, sag_renk=None, mik=None):
    """Üst şerit. Sayfa çizilmeden önce, taze zemin üstüne çağrılır: aynı başlık için çizilmiş kesit yapıştırılır
    (harf aralıklı yazı her karede baştan çizilince kare başına ~1,5 ms tutuyordu). sag_renk: sağ yazının rengi
    (yüz sayfasında geri sayım; None: soluk). mik (0.6.0): mikrofon açıkken sağ uçta gösterge (gizlilik; her sayfada):
    "soluk" yalnız yerel uyandırma (alkış), "camgobegi" (0.7.0) "Sensei" sözcüğü cihazda dinleniyor, "vurgu" dinliyor,
    "kirmizi" ses tanıma için buluta gidiyor; None: mikrofon kapalı."""
    img = getattr(d, "_hedef", None)
    anahtar = (gen, baslik, sag, sag_renk, mik)
    if img is not None:
        kesit = _SERIT_ONBELLEK.get(anahtar)
        if kesit is not None:
            _SERIT_ONBELLEK.move_to_end(anahtar)
            img.paste(kesit, (0, 0))
            return
    _ust_serit_ciz(d, gen, baslik, sag, sag_renk, mik)
    if img is not None:
        _SERIT_ONBELLEK[anahtar] = img.crop((0, 0, gen, UST_SERIT_ALT + 1))
        while len(_SERIT_ONBELLEK) > SERIT_ONBELLEK_EN_COK:
            _SERIT_ONBELLEK.popitem(last=False)


def _mik_isareti(d, x, y, renk):
    """Üst şeritte küçük mikrofon: kapsül + kavis + ayak (x: orta, y: kapsülün üstü)."""
    d.rounded_rectangle((x - 2, y, x + 2, y + 7), radius=2, fill=renk)
    d.arc((x - 5, y + 1, x + 5, y + 10), 0, 180, fill=renk, width=1)
    d.line((x, y + 10, x, y + 12), fill=renk, width=1)


def _ust_serit_ciz(d, gen, baslik, sag, sag_renk=None, mik=None):
    f_marka = tema.font(12, "Bold")
    w = tema.yaz(d, (11, 17), "SENSEI", f_marka, tema.VURGU, 3.2)
    tema.yaz(d, (11 + w + 12, 17), "// " + baslik, tema.font(10), tema.SOLUK, 1.6)
    sag_x = gen - 11
    if mik in MIK_RENKLERI:
        _mik_isareti(d, gen - 15, 6, MIK_RENKLERI[mik])
        sag_x -= 16
    if sag:
        tema.yaz(d, (sag_x, 17), sag, tema.font(10, "Medium"), sag_renk or tema.SOLUK, 1.0, "rs")
    d.line((0, UST_SERIT_ALT, gen, UST_SERIT_ALT), fill=tema.CIZGI)
    d.line((0, UST_SERIT_ALT, 64, UST_SERIT_ALT), fill=tema.VURGU_SOLUK)
    d.line((gen - 64, UST_SERIT_ALT, gen, UST_SERIT_ALT), fill=tema.VURGU_SOLUK)


NOBET_RENKLERI = {"kirmizi": tema.KOTU, "kehribar": tema.UYARI, "soluk": tema.SOLUK}
NOBET_BOY = 10
NOBET_ORTA_BOSLUK = 40      # sayfa noktalarının iki yanında boş kalan (px)


def _sigdir_px(f, metin, en):
    while metin and f.getlength(metin) > en:
        metin = metin[:-2].rstrip() + "…" if len(metin) > 2 else ""
    return metin


def nobet_ibaresi(d, gen, yuk, ibare, toplam=5):
    """0.6.1: evin nöbet kipi, HER sayfanın en altında (sayfa noktalarının iki yanı, satır ~304-317): solda küçük dolu
    daire + "EV NÖBET KİPİNDE", sağda "22:33'ten beri · hareket 22:41" (bir küçük boy). Renk: kırmızı (açık), kehribar (duraklatıldı),
    soluk ("bilinmiyor"). ibare None ise hiçbir şey çizilmez."""
    if not ibare:
        return
    sol, sag, renk_adi = ibare
    renk = NOBET_RENKLERI.get(renk_adi, tema.SOLUK)
    f = tema.font(NOBET_BOY, "Medium")
    noktalar = (toplam - 1) * 8 + NOBET_ORTA_BOSLUK / 2
    y = yuk - 5
    sol_en = gen / 2 - noktalar - 30
    d.ellipse((16, y - 8, 22, y - 2), fill=renk)
    d.text((27, y), _sigdir_px(f, sol, sol_en), font=f, fill=renk, anchor="ls")
    if sag:
        fs = tema.font(NOBET_BOY - 1, "Medium")
        d.text((gen - 16, y), _sigdir_px(fs, sag, gen / 2 - noktalar - 20), font=fs, fill=renk, anchor="rs")


def ekran_koseleri(d, gen, yuk):
    tema.koseler(d, 0, 0, gen - 1, yuk - 1, tema.VURGU_SOLUK, 12, hepsi=True)


def sayfa_noktalari(d, gen, yuk, no, toplam):
    aralik = 16
    x = gen / 2 - (toplam - 1) * aralik / 2
    y = yuk - 10
    for i in range(toplam):
        cx = x + i * aralik
        if i == no:
            d.rectangle((cx - 6, y - 2, cx + 6, y + 2), fill=tema.VURGU)
        else:
            d.rectangle((cx - 2, y - 2, cx + 2, y + 2), outline=tema.CIZGI2)
