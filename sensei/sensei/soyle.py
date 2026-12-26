"""SENSEI'ye söylet: ekrandaki yüz konuşur, metin altyazı olur; ses dosyası ve hoparlör varsa ses de çalar.

Maestro'nun "SENSEI'yi konuştur / SENSEI şunu söylesin" isteği için (cihazda, servis kullanıcısıyla; ekran servisi çalışırken):

  sensei-soyle "Merhaba, ben Sensei."                  # kur.sh'in yazdığı sarmalayıcı (her dizinden çalışır)
  python3 -m sensei.soyle "Merhaba, ben Sensei."       # ~/sensei içinden
  sensei-soyle --durum dusunuyor --sure 2 "Buldum."    # önce 2 sn düşünen yüz, sonra söyler
  sensei-soyle --durum dinliyor --sure 5               # metinsiz: yalnız 5 sn dinleyen yüz (gösteri)
  sensei-soyle --ses /tmp/yanit.mp3 "Metin"            # yüzün çerçeve dalgası sesin zarfıyla oynar; hoparlör varsa çalar

Akış: yüz `konusuyor`a geçer (ekran kendiliğinden yüz sayfasına döner), metin sığıyorsa tek seferde, sığmıyorsa
cümle cümle altyazı olur, yüzün çerçeve dalgası (0.3.0 öncesi: ağız) her parçada zarfla oynar, sonunda `uyku`
(sayfaya dönüşü ekran kendisi yönetir).
Komut konuşma bitince döner. Maestro sayfasının "son olaylar"ına söylenen metin `maestro` olayı olarak yazılır.

Ses: SENSEI'nin kendi seslendirmesi yok; Maestro panelinin ElevenLabs sesi masa bağlantısından keyfi metin için
istenemez (panel yalnız sabit cümleler söyletir; BENIOKU "Komutlar"). --ses verilmezse dalga metnin hece sayısından
üretilen sentetik zarfla oynar. Hoparlör yoksa çıktıda "hoparlör yok, yalnız ekranda" yazar, çıkış yine 0'dır.
Hoparlör takılı olsa da --ses verilmezse yalnız altyazı gösterilir.

Çakışma: başka bir sensei-soyle sürüyorsa ya da yüz uyanıksa (ses istemcisinin turu, gösteri) "meşgul" der ve yüze
dokunmaz (--bekle SN ile bekler, --zorla ile yine de konuşur). Konuşurken başkası yüzü sürmeye başlarsa susar ve
yüzü ona bırakır (uykuya da almaz).

Çıkış kodları: 0 söylendi (hoparlör olmasa da), 1 beklenmeyen hata (ekran bir komutu reddetti), 2 kullanım hatası,
3 ekran servisi çalışmıyor, 4 meşgul, 5 yarıda kaldı (yüzü başkası aldı), 130/143 kesildi (Ctrl-C / SIGTERM; yüz
uykuya alınır).
"""

import argparse
import array
import asyncio
import fcntl
import json
import math
import os
import random
import re
import signal
import sys
import textwrap
import time
import wave
import zlib
from dataclasses import dataclass, field

from . import yuz as yz
from .denetim import SOKET, gonder
from .ses.durum import yuz_satirlari
from .ses_etiketi import etiketsiz

# Yüz sayfasının altyazısı: satır başına 44 karakter, iki satır (sayfalar/yuz.py: 448 px / JetBrains Mono Medium
# 16 px "M" genişliği 10,0 px; SENSEI'de ölçüldü. testler/test_soyle.py yazı tipi kuruluysa aynı hesabı yapar).
ALTYAZI_SUTUN = 44
ALTYAZI_SATIR = 2
METIN_EN_COK = 2000          # karakter (~2,5 dk konuşma; saniyede ~13-14 karakter)
HIZ = 5.5                    # sentetik konuşma hızı, hece/sn (Türkçe olağan konuşma ~5-6)
HIZ_ARALIK = (2.0, 12.0)
KELIME_ARASI_SN = 0.05
VIRGUL_SN = 0.25             # , ; : sonrası duraklama
NOKTA_SN = 0.45              # . ! ? … sonrası duraklama
KUYRUK_SN = 0.8              # son söz bittikten sonra altyazının ekranda kalma süresi
YOKLAMA_SN = 0.5             # konuşurken yüzün başkasına geçip geçmediğine bakma aralığı
SURE_VARSAYILAN = 3.0
SURE_ARALIK = (0.5, 120.0)   # --durum süresi (ekranın 5 dk'lık BAYAT_SN'sinin çok altında)
SESLI = frozenset("aeıioöuüâîû")
CUMLE_SONU = ".!?…"
YAN_CUMLE = ",;:"
KAPANIS = "\"'”’»)]"

# --durum adları → yüz sözleşmesindeki durum (sensei/yuz.py)
GOSTERI = {"dinliyor": "duyuyor", "duyuyor": "duyuyor", "anliyor": "anliyor", "dusunuyor": "dusunuyor",
           "onay": "onay", "hata": "hata", "mik_yok": "mik_yok"}
AD = {"uyku": "uyku", "duyuyor": "dinliyor", "anliyor": "anlıyor", "dusunuyor": "düşünüyor",
      "konusuyor": "konuşuyor", "onay": "onay bekliyor", "hata": "hata", "mik_yok": "mikrofon yok"}

CIKIS_TAMAM, CIKIS_HATA, CIKIS_KULLANIM, CIKIS_EKRAN_YOK, CIKIS_MESGUL, CIKIS_YARIDA = 0, 1, 2, 3, 4, 5

_CUMLE_RE = re.compile(r"(?:(?<=[.!?…])|(?<=[.!?…][\"'”’»)\]]))\s+")
_YAN_RE = re.compile(r"(?<=[,;:])\s+")


def _sayi(x):
    return f"{x:.1f}".replace(".", ",")


# ------------------------------------------------------------------ metin: parçalama, hece, sentetik zarf

def temizle(metin):
    """Denetim karakterleri boşluk olur, boşluk dizileri teke iner; markdown yıldızı, ters tırnak ve ses etiketleri
    ([laughs]; altyazıya yazılmaz) atılır."""
    s = "".join(c if c.isprintable() else " " for c in etiketsiz(str(metin or "")))
    s = s.replace("*", "").replace("`", "")
    return " ".join(s.split())


def _sigar(metin, sutun, satir):
    return len(textwrap.wrap(metin, width=sutun, break_long_words=True, break_on_hyphens=False)) <= satir


def _paketle(bolumler, sutun, satir):
    """Bölümleri (yan cümle ya da kelime) sığdığı kadar aynı parçaya koyar; sığmayan bölüm kelime kelime bölünür."""
    sonuc, simdiki = [], ""
    for b in bolumler:
        b = b.strip()
        if not b:
            continue
        aday = f"{simdiki} {b}".strip()
        if _sigar(aday, sutun, satir):
            simdiki = aday
            continue
        if simdiki:
            sonuc.append(simdiki)
            simdiki = ""
        if _sigar(b, sutun, satir):
            simdiki = b
            continue
        kelimeler = []
        for k in b.split():                       # tek satıra sığmayan kelime (adres, kimlik) satır boyunca kesilir
            kelimeler += [k[i:i + sutun] for i in range(0, len(k), sutun)]
        for k in kelimeler:
            aday = f"{simdiki} {k}".strip()
            if _sigar(aday, sutun, satir):
                simdiki = aday
            else:
                sonuc.append(simdiki)
                simdiki = k
    if simdiki:
        sonuc.append(simdiki)
    return sonuc


def parcala(metin, sutun=ALTYAZI_SUTUN, satir=ALTYAZI_SATIR):
    """Metni altyazı parçalarına böler: hepsi sığıyorsa tek parça, değilse cümle cümle; sığmayan cümle virgülden,
    o da yetmezse kelimeden bölünür. Her parça `satir` satıra kırpılmadan sığar; kelime kaybolmaz."""
    metin = temizle(metin)
    if not metin:
        return []
    if _sigar(metin, sutun, satir):
        return [metin]
    parcalar = []
    for cumle in _CUMLE_RE.split(metin):
        cumle = cumle.strip()
        if not cumle:
            continue
        if _sigar(cumle, sutun, satir):
            parcalar.append(cumle)
        else:
            parcalar += _paketle(_YAN_RE.split(cumle), sutun, satir)
    return parcalar


def hece_say(metin):
    """Türkçede her hecede bir ünlü vardır: hece ≈ ünlü sayısı. Rakam ~1,5 hece sayılır; ünlüsüz kelime (kısaltma:
    TV, SSH) harf harf okunur (en çok 6)."""
    toplam = 0.0
    for kelime in metin.split():
        k = kelime.lower()
        unlu = sum(1 for c in k if c in SESLI)
        rakam = sum(1 for c in k if c.isdigit())
        harf = sum(1 for c in k if c.isalpha())
        if unlu:
            toplam += unlu + 1.5 * rakam
        elif harf or rakam:
            toplam += min(harf, 6) + 1.5 * rakam
    return int(round(toplam))


def _son_isaret(metin):
    return metin.rstrip().rstrip(KAPANIS)[-1:]


def sentetik_zarf(parca, hiz=HIZ):
    """Parçanın sentetik konuşma süresi (sn) ve zarfı (yz.ZARF_ADIM adımlı 0..1 liste; yüzün çerçeve dalgasını sürer).
    Her hece 1/hiz sn'lik
    bir tepe; kelime arası kısa, virgülde ve cümle sonunda uzun sessizlik. Aynı metin hep aynı zarfı verir."""
    r = random.Random(zlib.crc32(parca.encode("utf-8")))
    hece_sn = 1.0 / hiz
    heceler, t = [], 0.0
    kelimeler = parca.split()
    for i, kelime in enumerate(kelimeler):
        for _ in range(hece_say(kelime)):
            heceler.append((t, t + hece_sn, r.uniform(0.5, 1.0)))
            t += hece_sn
        if i < len(kelimeler) - 1:
            son = _son_isaret(kelime)
            t += NOKTA_SN if son and son in CUMLE_SONU else VIRGUL_SN if son and son in YAN_CUMLE else KELIME_ARASI_SN
    if not heceler:
        return 0.0, []
    zarf, j = [], 0
    for i in range(max(1, math.ceil(t / yz.ZARF_ADIM))):
        an = (i + 0.5) * yz.ZARF_ADIM
        while j < len(heceler) and heceler[j][1] <= an:
            j += 1
        deger = 0.0
        if j < len(heceler) and heceler[j][0] <= an:
            b, e, tepe = heceler[j]
            deger = tepe * (0.35 + 0.65 * math.sin(math.pi * (an - b) / (e - b)))
        zarf.append(round(deger, 2))
    return t, zarf


@dataclass
class Parca:
    metin: str
    bas_sn: float      # konuşmanın başından
    sure_sn: float     # bu parçanın ekranda kaldığı süre (sonraki parçaya kadar; son parçada konuşmanın sonuna kadar)
    zarf: list


def konusma_plani(metin, hiz=HIZ, ses_suresi=None, ses_zarfi=None):
    """Metin → ([Parca], toplam sn). ses_suresi verilirse parçaların zamanları ses süresine orantılanır ve her parça
    gerçek zarfın kendi dilimini alır; verilmezse her parça kendi sentetik zarfını alır."""
    taslak = []
    parcalar = parcala(metin)
    for i, p in enumerate(parcalar):
        sure, zarf = sentetik_zarf(p, hiz)
        son = _son_isaret(p)
        ara = 0.0
        if i < len(parcalar) - 1:
            ara = NOKTA_SN if son and son in CUMLE_SONU else VIRGUL_SN if son and son in YAN_CUMLE else KELIME_ARASI_SN
        taslak.append((p, sure, ara, zarf))
    toplam = sum(s + a for _, s, a, _ in taslak)
    olcek = ses_suresi / toplam if ses_suresi and toplam > 0 else 1.0
    plan, t = [], 0.0
    for p, s, a, z in taslak:
        bas, uzunluk = t * olcek, (s + a) * olcek
        if ses_zarfi is not None:
            i0 = int(round(bas / yz.ZARF_ADIM))
            i1 = int(round((bas + uzunluk) / yz.ZARF_ADIM))
            z = list(ses_zarfi[i0:i1])
            bas = i0 * yz.ZARF_ADIM
        plan.append(Parca(p, bas, uzunluk, z))
        t += s + a
    return plan, toplam * olcek


# ------------------------------------------------------------------ ses dosyası

def wav_oku(yol):
    """16 bitlik mono ya da stereo WAV → uc.CozulmusSes (stereo ortalanarak tek kanala iner)."""
    from .ses import uc
    with wave.open(yol, "rb") as w:
        if w.getsampwidth() != 2:
            raise ValueError("WAV 16 bit olmalı")
        kanal, hiz = w.getnchannels(), w.getframerate()
        pcm = w.readframes(w.getnframes())
    if kanal == 2:
        a = array.array("h")
        a.frombytes(pcm[: len(pcm) // 4 * 4])
        pcm = array.array("h", ((a[i] + a[i + 1]) // 2 for i in range(0, len(a), 2))).tobytes()
    elif kanal != 1:
        raise ValueError(f"WAV mono ya da stereo olmalı ({kanal} kanal)")
    return uc.CozulmusSes(b"", pcm, hiz, len(pcm) / 2 / hiz, uc.zarf_hesapla(pcm, hiz))


async def ses_oku(yol):
    """mp3 (mpg123 ile) ya da WAV → (CozulmusSes | None, uyarı)."""
    from .ses import uc
    try:
        if yol.lower().endswith(".wav"):
            ses = wav_oku(yol)
        else:
            with open(yol, "rb") as f:
                ses = await uc.mp3_coz(f.read())
    except (OSError, wave.Error, EOFError, ValueError) as e:
        return None, f"ses dosyası okunamadı ({e})"
    if not ses.cozuldu or ses.sure_sn <= 0:
        return None, f"ses dosyası çözülemedi ({ses.hata or 'boş'})"
    return ses, ""


def hoparlor_bul(tercih=None):
    """Kullanılacak ALSA çalma aygıtı ya da None (ayar.json "ses.hoparlor", yoksa kendiliğinden; HDMI seçilmez)."""
    from .ses import ayar as ses_ayar
    from .ses import uc
    if tercih:
        return tercih
    ayar, _ = ses_ayar.yukle()
    return uc.hoparlor_bul(ayar["hoparlor"])


# ------------------------------------------------------------------ yüzü süren

class EkranYok(Exception):
    pass


@dataclass
class Sonuc:
    kod: int = CIKIS_TAMAM
    neden: str = ""
    parca: int = 0
    soylenen: int = 0
    sure_sn: float = 0.0
    ses: str = ""
    uyarilar: list = field(default_factory=list)


class Soyleyici:
    """Ekranın denetim soketine yuz/olay komutlarını yollayarak yüzü konuşturur.

    Sahiplik: yüz komutu sayısı (ekranın `durum` yanıtında yuz.mesaj_sayisi) bizim gönderdiklerimizle aynı kaldıkça
    yüz bizimdir; başkası (ses istemcisi, gösteri) komut gönderirse susulur. Kilit (/run/sensei/soyle.kilit) iki
    sensei-soyle'nin aynı anda konuşmasını önler; iz dosyası (soyle.iz) öldürülen bir sensei-soyle'nin uyanık bıraktığı
    yüzü "meşgul" sanmamak içindir."""

    def __init__(self, gonderici=None, *, saat=time.monotonic, uyu=asyncio.sleep, yaz=None, kilit_yolu=None,
                 iz_yolu=None, calici_fabrikasi=None, yoklama_sn=YOKLAMA_SN):
        self.gonderici = gonderici or gonder
        self.saat = saat
        self.uyu = uyu
        self.yaz = yaz or (lambda m: print(m, flush=True))
        kok = os.path.dirname(SOKET)
        self.kilit_yolu = kilit_yolu or os.path.join(kok, "soyle.kilit")
        self.iz_yolu = iz_yolu or os.path.join(kok, "soyle.iz")
        self.calici_fabrikasi = calici_fabrikasi
        self.yoklama_sn = yoklama_sn
        self.beklenen = None          # yüzün mesaj sayısı bizim son komutumuzdan sonra
        self.yuz_durumu = None        # bizim son verdiğimiz durum (None: yüze hiç dokunmadık)
        self.ilk_sayfa = None         # ilk komutumuzdan sonra ekranın sayfası
        self._sayfa_yazildi = False
        self._kilit = None
        self.duygu = None             # --duygu; uyku dışındaki her yüz komutuna eklenir (gözlerin ifadesi)

    # ---------------------------------------------------------- denetim soketi

    async def _istek(self, satir):
        try:
            return await asyncio.to_thread(self.gonderici, satir)
        except (FileNotFoundError, ConnectionRefusedError) as e:
            raise EkranYok(str(e)) from None

    async def _ekran(self):
        cevap = await self._istek("durum")
        try:
            d = json.loads(cevap)
        except ValueError:
            raise EkranYok(f"ekran anlaşılmayan yanıt verdi: {cevap[:80]}") from None
        if "hata" in d and "yuz" not in d:
            raise EkranYok(f"ekran: {d['hata']}")
        return d

    async def _yolla(self, **alanlar):
        """yuz komutu. Döner: yüz hâlâ bizim mi (yanıttaki durum beklediğimiz durum mu)."""
        hedef = alanlar.get("durum", self.yuz_durumu)
        if self.duygu and hedef != "uyku" and "duygu" not in alanlar:
            alanlar = dict(alanlar, duygu=self.duygu)
        sahip = True
        for satir in yuz_satirlari(alanlar):
            # Önce say: komut yoldayken kesilirsek (SIGTERM, SIGKILL) satır yine de ekrana ulaşır; sayaç ve iz
            # dosyası ekranla aynı kalsın (yoksa sonraki çağrı kendi kalıntısını "meşgul" sanar).
            self.beklenen = (self.beklenen or 0) + 1
            self.yuz_durumu = hedef
            self._iz_yaz()
            cevap = await self._istek(satir)
            try:
                c = json.loads(cevap)
            except ValueError:
                c = {"hata": cevap}
            if not c.get("tamam"):
                self.beklenen -= 1
                self._iz_yaz()
                raise RuntimeError(f"ekran komutu reddetti: {str(c.get('hata'))[:160]}")
            if self.ilk_sayfa is None:
                self.ilk_sayfa = c.get("sayfa")
            if c.get("durum") != hedef:
                sahip = False
        return sahip

    async def _olay(self, metin):
        a = {"tur": "maestro", "metin": metin[: yz.OLAY_METIN_EN_COK], "zaman": time.time()}
        try:
            await self._istek("olay " + json.dumps(a, ensure_ascii=False, separators=(",", ":")))
        except (EkranYok, OSError):
            pass

    async def _sahip_mi(self):
        y = (await self._ekran()).get("yuz") or {}
        return y.get("mesaj_sayisi") == self.beklenen and y.get("durum") == self.yuz_durumu

    async def _bekle(self, an):
        """`an`a kadar bekler; arada yüzün başkasına geçip geçmediğine bakar. Başkası aldıysa False."""
        while True:
            kalan = an - self.saat()
            if kalan <= 0:
                return True
            await self.uyu(min(kalan, self.yoklama_sn))
            if not await self._sahip_mi():
                return False

    # ---------------------------------------------------------- kilit ve iz

    def _kilitle(self):
        """True: kilit alındı (ya da kilit dosyası açılamadı: kilitsiz sürülür). False: başka sensei-soyle tutuyor."""
        if self._kilit is not None:
            return True
        try:
            f = open(self.kilit_yolu, "a")
        except OSError:
            return True
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            f.close()
            return False
        self._kilit = f
        return True

    def birak(self):
        if self._kilit is not None:
            self._kilit.close()
            self._kilit = None

    def _iz_oku(self):
        try:
            with open(self.iz_yolu, encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            return None

    def _iz_yaz(self):
        try:
            with open(self.iz_yolu, "w", encoding="utf-8") as f:
                json.dump({"pid": os.getpid(), "mesaj_sayisi": self.beklenen, "durum": self.yuz_durumu}, f)
        except OSError:
            pass

    def _mesgul_nedeni(self, d):
        y = d.get("yuz") or {}
        durum = y.get("durum")
        if durum in yz.DINLENME or durum is None:
            return None
        iz = self._iz_oku()
        if iz and iz.get("mesaj_sayisi") == y.get("mesaj_sayisi") and iz.get("durum") == durum:
            return None                    # öldürülmüş bir sensei-soyle'nin bıraktığı yüz; sonra kimse dokunmadı
        return (f"yüz şu an '{AD.get(durum, durum)}' durumunda (ses istemcisinin turu ya da başka bir gösteri "
                f"sürüyor; son komut {_sayi(y.get('son_mesaj_once_sn') or 0)} sn önce)")

    async def _hazirlan(self, bekle_sn, zorla):
        """Ekran var mı, kilit ve yüz boş mu. Döner: (ekran durumu, None) ya da (None, meşgul nedeni)."""
        son = self.saat() + max(0.0, bekle_sn)
        while True:
            d = await self._ekran()
            neden = None
            if not self._kilitle():
                neden = "başka bir sensei-soyle konuşuyor"
            elif not zorla:
                neden = self._mesgul_nedeni(d)
            if neden is None:
                return d, None
            if self.saat() >= son:
                self.birak()
                return None, neden
            await self.uyu(min(1.0, son - self.saat()))

    # ---------------------------------------------------------- ana akış

    async def calistir(self, metin="", durum=None, sure=SURE_VARSAYILAN, ses_yolu=None, hoparlor=None, sessiz=False,
                       hiz=HIZ, bekle_sn=0.0, zorla=False, duygu=None):
        s = Sonuc()
        if duygu:
            if duygu not in yz.DUYGULAR:
                raise ValueError(f"bilinmeyen duygu: {duygu!r}")
            self.duygu = duygu
        metin = temizle(metin)
        t_bas = self.saat()
        try:
            try:
                d, neden = await self._hazirlan(bekle_sn, zorla)
            except EkranYok as e:
                s.kod, s.neden = CIKIS_EKRAN_YOK, f"SENSEI ekran servisi çalışmıyor ({SOKET}: {e})"
                self.yaz(f"{s.neden}. Başlat: sudo systemctl start sensei-ekran")
                return s
            if neden:
                s.kod, s.neden = CIKIS_MESGUL, neden
                self.yaz(f"Meşgul: {neden}. Yüze dokunulmadı; biraz sonra yeniden deneyin (ya da --bekle SN).")
                return s
            y = d.get("yuz") or {}
            self.beklenen = y.get("mesaj_sayisi") or 0
            if d.get("kip") not in (None, "normal"):
                s.uyarilar.append(f"ekran şu an '{d['kip']}' kipinde; yüz görünmeyebilir")
            if zorla and y.get("durum") not in yz.DINLENME:
                s.uyarilar.append(f"--zorla: yüz '{AD.get(y.get('durum'), y.get('durum'))}' durumundaydı, ele alındı")
            ses, calici, ses_notu = await self._ses_hazirla(metin, ses_yolu, hoparlor, sessiz, s)
            if durum:
                if not await self._gosteri(durum, sure, bool(metin), s):
                    return s
            if metin:
                await self._konus(metin, hiz, ses, calici, ses_notu, s)
            if s.kod == CIKIS_TAMAM and self.yuz_durumu is not None:
                await self._yolla(durum="uyku")
                self.yaz(f"Bitti ({_sayi(self.saat() - t_bas)} sn): yüz uykuya döndü.")
            for u in s.uyarilar:
                self.yaz(f"uyarı: {u}")
            return s
        except EkranYok as e:
            s.kod, s.neden = CIKIS_EKRAN_YOK, f"ekran servisi konuşma sırasında yanıt vermedi ({e})"
            self.yaz(f"Hata: {s.neden}.")
            return s
        except RuntimeError as e:            # ekran bir komutu reddetti (sözleşme bozuk: olmamalı)
            s.kod, s.neden = CIKIS_HATA, str(e)
            self.yaz(f"Hata: {e}.")
            await self._kesildi()
            return s
        except asyncio.CancelledError:
            await self._kesildi()
            raise
        finally:
            s.sure_sn = round(self.saat() - t_bas, 2)
            self.birak()

    async def _kesildi(self):
        """Ctrl-C / SIGTERM / iç hata: yüz hâlâ bizimse uykuya al."""
        if self.yuz_durumu is not None and self.yuz_durumu != "uyku":
            try:
                if await self._sahip_mi():
                    await self._yolla(durum="uyku")
                    self.yaz("Yüz uykuya alındı.")
            except (EkranYok, OSError, RuntimeError):
                pass

    async def _ses_hazirla(self, metin, ses_yolu, hoparlor, sessiz, s):
        """Döner: (CozulmusSes | None, Calici | None, ses notu). Hoparlör yokken çıktı "hoparlör yok, yalnız ekranda"
        der (Maestro bunu kullanıcıya aktarır)."""
        if not metin:
            return None, None, ""
        ses, uyari = (None, "")
        if ses_yolu:
            ses, uyari = await ses_oku(ses_yolu)
            if uyari:
                s.uyarilar.append(uyari)
        if sessiz:
            s.ses = "istenmedi"
            return ses, None, "ses istenmedi (--sessiz); yalnız ekranda"
        if not hoparlor:
            s.ses = "hoparlör yok"
            zarf = (f"dalga ses dosyasının zarfıyla, {_sayi(ses.sure_sn)} sn" if ses
                    else "dalga metinden üretilen zarfla")
            return ses, None, f"hoparlör yok, yalnız ekranda ({zarf})"
        if ses is None:
            s.ses = "kaynak yok"
            return None, None, (f"hoparlör var ({hoparlor}) ama çalınacak ses yok (--ses verilmedi ya da okunamadı); "
                                "yalnız ekranda")
        fabrika = self.calici_fabrikasi
        if fabrika is None:
            from .ses.uc import AlsaCalici as fabrika
        s.ses = f"hoparlör: {hoparlor}"
        return ses, fabrika(hoparlor), f"hoparlörden çalınıyor ({hoparlor}, {_sayi(ses.sure_sn)} sn)"

    async def _gosteri(self, durum, sure, sonra_konusacak, s):
        """--durum: yüz `sure` sn bu durumda kalır. Döner: yüz hâlâ bizim mi."""
        self.yaz(f"Gösteri: yüz {_sayi(sure)} sn '{AD[durum]}'" + (", sonra konuşacak." if sonra_konusacak else "."))
        sahip = await self._yolla(durum=durum)
        self._sayfa_notu()
        if not sahip or not await self._bekle(self.saat() + sure):
            self._yarida(s, "gösteri sırasında")
            return False
        return True

    def _sayfa_notu(self):
        if self.ilk_sayfa not in (None, "yuz") and not self._sayfa_yazildi:
            self._sayfa_yazildi = True
            self.yaz(f"Not: ekran yüz sayfasına geçmedi (sayfa '{self.ilk_sayfa}': son 30 sn içinde elle sayfa "
                     "değiştirilmiş); yüz arka planda sürülüyor.")

    def _yarida(self, s, nerede):
        s.kod, s.neden = CIKIS_YARIDA, f"yüzü başkası aldı ({nerede})"
        sayi = f" {s.soylenen}/{s.parca} parça söylendi." if s.parca else ""
        self.yaz(f"Yarıda kaldı: yüzü başkası aldı (ses istemcisi ya da başka bir gösteri; {nerede}).{sayi} "
                 "Yüz ona bırakıldı.")

    async def _konus(self, metin, hiz, ses, calici, ses_notu, s):
        plan, toplam = konusma_plani(metin, hiz, ses.sure_sn if ses else None, ses.zarf if ses else None)
        s.parca = len(plan)
        await self._olay(metin)
        cal_gorevi, tamam = None, False
        t0 = self.saat()
        if calici is not None:
            cal_gorevi, t0 = await self._calmaya_basla(calici, ses, s)
            if cal_gorevi is None:
                ses_notu = (f"hoparlör açılamadı, yalnız ekranda (dalga ses dosyasının zarfıyla, "
                            f"{_sayi(ses.sure_sn)} sn)")
        self.yaz(f"SENSEI söylüyor: {len(plan)} parça, ~{_sayi(toplam)} sn. Ses: {ses_notu}.")
        try:
            for i, p in enumerate(plan):
                if i and not await self._bekle(t0 + p.bas_sn):
                    self._yarida(s, f"{i + 1}. parçadan önce")
                    return
                alan = {"metin": p.metin, "zarf": p.zarf, "bas": round(t0 + p.bas_sn, 3)}
                if i == 0:
                    alan["durum"] = "konusuyor"
                self.yaz(f"  [{i + 1}/{len(plan)}] {p.metin}")
                if not await self._yolla(**alan):
                    self._yarida(s, f"{i + 1}. parça")
                    return
                if i == 0:
                    self._sayfa_notu()
                s.soylenen = i + 1
            if not await self._bekle(t0 + toplam + KUYRUK_SN):
                self._yarida(s, "son parçadan sonra")
                return
            tamam = True
        finally:
            if cal_gorevi is not None:
                await self._calma_bitir(calici, cal_gorevi, s, kes=not tamam)

    async def _calmaya_basla(self, calici, ses, s):
        """Çalmayı başlatır; ilk örneğin çıktığı anı (bas) bekler. Çalınamazsa (aygıt açılamadı) None, şimdi."""
        basladi = asyncio.Event()
        kutu = []

        def geri(bas):
            kutu.append(bas)
            basladi.set()
        gorev = asyncio.ensure_future(calici.cal(ses, geri, etiket="soyle"))
        bekleme = asyncio.ensure_future(basladi.wait())
        await asyncio.wait({gorev, bekleme}, return_when=asyncio.FIRST_COMPLETED)
        bekleme.cancel()
        if kutu:
            return gorev, kutu[0]
        try:
            gorev.result()
        except Exception as e:               # noqa: BLE001 (HoparlorYok, SesUcuHatasi, aplay yok)
            s.uyarilar.append(f"ses çalınamadı: {e}")
            s.ses += " (çalınamadı)"
        return None, self.saat()

    async def _calma_bitir(self, calici, gorev, s, kes):
        """Çalma görevini bitirir: yarıda kalındıysa (başkası aldı, kesildi) ses hemen kesilir."""
        if not gorev.done():
            if kes:
                await calici.kes()
            try:
                await asyncio.wait_for(asyncio.shield(gorev), 10)
            except asyncio.TimeoutError:
                await calici.kes()
        try:
            gorev.result()
        except asyncio.CancelledError:
            pass
        except Exception as e:               # noqa: BLE001
            s.uyarilar.append(f"ses çalınamadı: {e}")


# ------------------------------------------------------------------ komut satırı

def _ayristirici():
    p = argparse.ArgumentParser(
        prog="sensei-soyle",
        description="SENSEI'ye söylet: ekrandaki yüz konuşur, metin altyazı olur (hoparlör yoksa yalnız ekranda).",
        epilog="Çıkış: 0 söylendi, 1 beklenmeyen hata, 2 kullanım, 3 ekran servisi yok, 4 meşgul, 5 yarıda kaldı "
               "(yüzü başkası aldı), 130/143 kesildi. Ayrıntı: ~/sensei/BENIOKU.md \"Komutlar\".")
    p.add_argument("metin", nargs="*", help="söylenecek metin (birden çok sözcük boşlukla birleştirilir)")
    p.add_argument("--durum", choices=sorted(GOSTERI),
                   help="önce yüzü bu durumda göster (--sure sn); metin yoksa yalnız bu (gösteri)")
    p.add_argument("--sure", type=float, default=SURE_VARSAYILAN,
                   help=f"--durum süresi, sn (varsayılan {_sayi(SURE_VARSAYILAN)}; "
                        f"{SURE_ARALIK[0]}..{SURE_ARALIK[1]:.0f})")
    p.add_argument("--ses", metavar="DOSYA", help="mp3 ya da WAV: yüzün dalgası bu sesin zarfıyla oynar, hoparlör varsa çalınır")
    p.add_argument("--hoparlor", metavar="AYGIT",
                   help="ALSA aygıtı (varsayılan: ayar.json ses.hoparlor ya da kendiliğinden; HDMI seçilmez)")
    p.add_argument("--sessiz", action="store_true", help="hoparlör olsa da çalma")
    p.add_argument("--hiz", type=float, default=HIZ, help=f"sentetik konuşma hızı, hece/sn (varsayılan {_sayi(HIZ)})")
    p.add_argument("--bekle", type=float, default=0.0, metavar="SN", help="meşgulse en çok bu kadar bekle")
    p.add_argument("--duygu", choices=list(yz.DUYGULAR),
                   help="konuşurken gözlerin ifadesi (ekranın yüz sözleşmesindeki duygu alanı); verilmezse ekran kendisi seçer")
    p.add_argument("--zorla", action="store_true",
                   help="yüz uyanık olsa da konuş (ses istemcisinin turunu bozar; yalnız elle)")
    return p


def secenekler(argv=None):
    p = _ayristirici()
    a = p.parse_args(argv)
    a.metin = temizle(" ".join(a.metin))
    if not a.metin and not a.durum:
        p.error("söylenecek metin ya da --durum gerekli")
    if len(a.metin) > METIN_EN_COK:
        p.error(f"metin çok uzun ({len(a.metin)} karakter; en çok {METIN_EN_COK})")
    if not SURE_ARALIK[0] <= a.sure <= SURE_ARALIK[1]:
        p.error(f"--sure {SURE_ARALIK[0]}..{SURE_ARALIK[1]:.0f} sn olmalı")
    if not HIZ_ARALIK[0] <= a.hiz <= HIZ_ARALIK[1]:
        p.error(f"--hiz {HIZ_ARALIK[0]:.0f}..{HIZ_ARALIK[1]:.0f} hece/sn olmalı")
    if not 0 <= a.bekle <= 600:
        p.error("--bekle 0..600 sn olmalı")
    if a.durum:
        a.durum = GOSTERI[a.durum]
    return a


async def _ana(a):
    soyleyici = Soyleyici()
    gorev = asyncio.current_task()
    dongu = asyncio.get_running_loop()
    sinyal = []

    def kes(sig):
        sinyal.append(sig)
        gorev.cancel()
    for sig in (signal.SIGTERM, signal.SIGINT):
        dongu.add_signal_handler(sig, kes, sig)
    hoparlor = None
    if a.metin and not a.sessiz:
        hoparlor = hoparlor_bul(a.hoparlor)
    try:
        s = await soyleyici.calistir(a.metin, durum=a.durum, sure=a.sure, ses_yolu=a.ses, hoparlor=hoparlor,
                                     sessiz=a.sessiz, hiz=a.hiz, bekle_sn=a.bekle, zorla=a.zorla, duygu=a.duygu)
        return s.kod
    except asyncio.CancelledError:
        return 143 if sinyal and sinyal[0] == signal.SIGTERM else 130


def main(argv=None):
    a = secenekler(argv)
    try:
        sys.exit(asyncio.run(_ana(a)))
    except KeyboardInterrupt:
        sys.exit(130)


if __name__ == "__main__":
    main()
