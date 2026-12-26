"""Ajanın yerel masa bileti soketi (sözleşme: Maestro deposu ajan/masayerel/BENIOKU.md).

Unix soketi /run/maestro-ajan/masa.sock, SOCK_STREAM. Her ileti tek satır UTF-8 JSON, "\\n" ile biter,
en çok 4096 bayt ("\\n" dahil). İstekler sırayla yanıtlanır; `istek` alanı yanıtta aynen döner.

Yaşam döngüsü: bilet kullanıldığı sürece bağlantı açık tutulur. Bağlantı kapanınca (çıkış, çökme) ajan bu
kullanıcının biletlerini iptal ettirir: açık masa WebSocket'i 4011 ile kapanır. Bu yüzden istemci her konuşmada
soketi açar, bileti alır, konuşma bitince kapatır. Bağlandıktan sonra ilk istek 10 sn içinde yazılmalıdır.

Bilet gizlidir: bu modül onu hiçbir yere yazmaz; Bilet nesnesinin repr'inde görünmez.
"""

import asyncio
import json
import re
import time
from dataclasses import dataclass, field

SOKET = "/run/maestro-ajan/masa.sock"
SATIR_SINIRI = 4096
YENILEME_PAYI_SN = 120      # ömrünün bu kadarı kalınca bilet yenilenir (sözleşme: ~2 dk)
ISTEK_SURESI_SN = 30        # bilet isteği merkezde en çok 15 sn bekler
BAGLANMA_SURESI_SN = 5

# hata kodu → (Türkçe açıklama, yeniden denenebilir mi)
HATALAR = {
    "soket_yok": ("Maestro ajanının masa soketi yok (ajan kapalı ya da --masa-yerel açılmamış)", False),
    "izin_yok": ("masa soketine erişim izni yok (yalnız izinli kullanıcı bağlanabilir)", False),
    "yetkisiz": ("ajan bu kullanıcıya bilet vermiyor (yapılandırma)", False),
    "mesgul": ("ajanın eşzamanlı bağlantı sınırı dolu", True),
    "cevrimdisi": ("ajan merkeze bağlı değil", True),
    "masa_yok": ("merkezde masa tüneli yapılandırılmamış", False),
    "masa_kapali": ("ajanda masa kapalı", False),
    "bilet_gecersiz": ("bilet geçersiz ya da süresi dolmuş", True),
    "cok_fazla_istek": ("bilet sınırı aşıldı (dakikada 6); ~1 dk bekleyin", True),
    "gecersiz_istek": ("ajan isteği geçersiz saydı", False),
    "ic_hata": ("merkezin yanıtı eksik", True),
    "baglanti_koptu": ("ajan bağlantıyı kapattı", True),
    "zaman_asimi": ("ajan zamanında yanıt vermedi", True),
    "bozuk_yanit": ("ajanın yanıtı okunamadı", True),
}

_BILET_RE = re.compile(r"[\x21-\x7e]{8,256}")      # yazdırılabilir ASCII, boşluksuz (biçim: m1.<hex>.<base64url>)
_UZUN = object()
_AJAN_RE = re.compile(r"aj_[0-9a-f]{12}")


class BiletHatasi(Exception):
    """kod: HATALAR anahtarı (ya da ajanın bilinmeyen kodu); neden: ekranda gösterilebilir kısa Türkçe metin."""

    def __init__(self, kod, neden=""):
        self.kod = str(kod)
        aciklama, self.yeniden = HATALAR.get(self.kod, (self.kod, False))
        self.neden = str(neden or aciklama)[:200]
        super().__init__(f"{self.kod}: {self.neden}")


@dataclass
class Bilet:
    bilet: str = field(repr=False)          # gizli
    son: float                              # bitiş, istemcinin time.monotonic() saatiyle
    sure_sn: int
    tunel: str
    ajan_id: str
    ad: str
    oturum: object = None

    def kalan(self, simdi):
        return self.son - simdi

    def ozet(self, simdi):
        """Gösterilebilir bilgi (bilet yok)."""
        return {"tunel": self.tunel, "ajan_id": self.ajan_id, "ad": self.ad, "oturum": self.oturum,
                "sure_sn": self.sure_sn, "kalan_sn": round(self.kalan(simdi), 1)}


def bilet_coz(y, simdi):
    """masa_bilet yanıtı → Bilet. Eksik ya da biçimsiz alan: BiletHatasi("bozuk_yanit")."""
    b, sure = y.get("bilet"), y.get("sure_sn")
    tunel, ajan = y.get("tunel"), y.get("ajan_id")
    if not isinstance(b, str) or not _BILET_RE.fullmatch(b):
        raise BiletHatasi("bozuk_yanit", "yanıtta geçerli bilet yok")
    if isinstance(sure, bool) or not isinstance(sure, int) or not 1 <= sure <= 86400:
        raise BiletHatasi("bozuk_yanit", "yanıtta geçerli sure_sn yok")
    if not isinstance(tunel, str) or not tunel.startswith(("https://", "http://")):
        raise BiletHatasi("bozuk_yanit", "yanıtta geçerli tünel adresi yok")
    if not isinstance(ajan, str) or not _AJAN_RE.fullmatch(ajan):
        raise BiletHatasi("bozuk_yanit", "yanıtta geçerli ajan kimliği yok")
    ad = y.get("ad") if isinstance(y.get("ad"), str) else ""
    oturum = y.get("oturum") if isinstance(y.get("oturum"), int) and not isinstance(y.get("oturum"), bool) else None
    return Bilet(bilet=b, son=simdi + sure, sure_sn=sure, tunel=tunel.rstrip("/"), ajan_id=ajan, ad=ad[:64], oturum=oturum)


class YerelMasa:
    """Ajanın yerel masa bileti soketi (asyncio). Bilet kullanıldığı sürece açık tutun.

        async with YerelMasa() as m:
            b = await m.bilet_al()          # ömrünün 2 dk'dan azı kaldıysa yeniler
            ...                              # b.tunel, b.bilet (gizli), b.ajan_id
        # çıkış: soket kapanır, ajan biletleri iptal ettirir
    """

    def __init__(self, yol=SOKET, saat=time.monotonic, istek_suresi=ISTEK_SURESI_SN):
        self.yol = yol
        self.saat = saat
        self.istek_suresi = istek_suresi
        self.bilet = None
        self._okuyucu = self._yazici = None
        self._gelen = None              # okunan satırlar; b"" = bağlantı kapandı, _UZUN = satır sınırı aşıldı
        self._okuma = None
        self._kapandi = False
        self._n = 0
        self._kilit = asyncio.Lock()

    async def __aenter__(self):
        await self.ac()
        return self

    async def __aexit__(self, *_):
        await self.kapat()

    async def ac(self):
        try:
            self._okuyucu, self._yazici = await asyncio.wait_for(
                asyncio.open_unix_connection(self.yol, limit=2 * SATIR_SINIRI), BAGLANMA_SURESI_SN)
        except FileNotFoundError:
            raise BiletHatasi("soket_yok") from None
        except PermissionError:
            raise BiletHatasi("izin_yok") from None
        except ConnectionRefusedError:
            raise BiletHatasi("soket_yok", "masa soketi bağlantıyı reddetti (ajan çalışmıyor olabilir)") from None
        except asyncio.TimeoutError:
            raise BiletHatasi("zaman_asimi", "masa soketine bağlanılamadı") from None
        except OSError as e:
            raise BiletHatasi("soket_yok", f"masa soketine bağlanılamadı ({type(e).__name__})") from None
        # Satırlar bağlanır bağlanmaz okunur: ajan izinsiz bağlantıya ilk satırda "yetkisiz" yazıp kapatır; okuma
        # isteği yazdıktan sonra başlasaydı yazma hatası (EPIPE) okuyucuya istisna olarak düşer, satır kaybolurdu.
        self._gelen = asyncio.Queue()
        self._kapandi = False
        self._okuma = asyncio.ensure_future(self._oku(self._okuyucu, self._gelen))

    async def _oku(self, okuyucu, gelen):
        try:
            while True:
                satir = await okuyucu.readline()
                if not satir:
                    break
                gelen.put_nowait(satir)
        except ValueError:                       # satır sınırı aşıldı
            gelen.put_nowait(_UZUN)
        except (ConnectionError, OSError):
            pass
        finally:
            if gelen is self._gelen:             # kapatılıp yeniden açıldıysa eski görev yeni bağlantıya dokunmaz
                self._kapandi = True
            gelen.put_nowait(b"")

    @property
    def acik(self):
        return self._yazici is not None and not self._yazici.is_closing() and not self._kapandi

    async def kapat(self):
        """Soketi kapatır: ajan bu kullanıcının biletlerini iptal ettirir."""
        y, self._yazici, self._okuyucu = self._yazici, None, None
        okuma, self._okuma = self._okuma, None
        self.bilet = None
        if okuma is not None:
            okuma.cancel()
        if y is None:
            return
        try:
            y.close()
            await asyncio.wait_for(y.wait_closed(), 2)
        except (OSError, asyncio.TimeoutError):
            pass

    @staticmethod
    def _coz(satir):
        if satir is _UZUN:
            raise BiletHatasi("bozuk_yanit", "ajanın yanıt satırı çok uzun")
        if not satir:
            raise BiletHatasi("baglanti_koptu")
        try:
            y = json.loads(satir)
        except ValueError:
            raise BiletHatasi("bozuk_yanit") from None
        if not isinstance(y, dict):
            raise BiletHatasi("bozuk_yanit")
        return y

    async def _satir_oku(self, sure):
        try:
            satir = await asyncio.wait_for(self._gelen.get(), sure)
        except asyncio.TimeoutError:
            raise BiletHatasi("zaman_asimi") from None
        return self._coz(satir)

    async def _yeniden_ac(self):
        """Bağlantı kapanmışsa yeniden açar. Ajan kapatmadan önce bir hata satırı yazdıysa (yetkisiz, mesgul) onu
        bildirir: yeniden açmak aynı sonucu verir."""
        bekleyen = None
        if self._gelen is not None:
            while not self._gelen.empty():
                s = self._gelen.get_nowait()
                if s:
                    bekleyen = s
                    break
        await self.kapat()
        if bekleyen is not None:
            try:
                y = self._coz(bekleyen)
            except BiletHatasi:
                y = {}
            if y.get("hata"):
                raise BiletHatasi(y["hata"], y.get("neden") if isinstance(y.get("neden"), str) else "")
        await self.ac()

    async def _istek(self, t, **alan):
        if not self.acik:
            await self._yeniden_ac()
        self._n += 1
        istek = str(self._n)
        satir = json.dumps({"t": t, "istek": istek, **alan}, ensure_ascii=False, separators=(",", ":")).encode() + b"\n"
        if len(satir) > SATIR_SINIRI:
            raise BiletHatasi("gecersiz_istek", "istek satırı 4096 baytı aşıyor")
        async with self._kilit:
            yazma_hatasi = False
            try:
                self._yazici.write(satir)
                await self._yazici.drain()
            except (ConnectionError, OSError):
                yazma_hatasi = True          # ajan ilk satırda "yetkisiz"/"mesgul" yazıp kapatmış olabilir
            try:
                y = await self._satir_oku(1.0 if yazma_hatasi else self.istek_suresi)
            except BiletHatasi:
                await self.kapat()
                raise
        if y.get("hata"):
            if y["hata"] in ("yetkisiz", "mesgul") or y.get("t") == "hata" and "istek" not in y:
                await self.kapat()           # ajan bu satırdan sonra bağlantıyı kapatır
            raise BiletHatasi(y["hata"], y.get("neden") if isinstance(y.get("neden"), str) else "")
        if yazma_hatasi:
            await self.kapat()
            raise BiletHatasi("baglanti_koptu")
        if "istek" in y and y["istek"] != istek:
            await self.kapat()
            raise BiletHatasi("bozuk_yanit", "yanıt başka bir isteğe ait")
        return y

    async def durum(self):
        """Ajanın merkeze bağlı olup olmadığı (bilet istemez, sınırlara sayılmaz)."""
        y = await self._istek("durum")
        return {k: y.get(k) for k in ("bagli", "ajan_id", "ad", "tunel", "oturum", "surum")}

    async def bilet_al(self):
        """Geçerli bilet; ömrünün YENILEME_PAYI_SN'den azı kaldıysa yeniler (yenileme reddedilirse yeni ister)."""
        if self.bilet is not None and self.saat() < self.bilet.son - YENILEME_PAYI_SN:
            return self.bilet
        eski = self.bilet
        try:
            y = await self._istek("masa_bilet_iste", **({"yenile": eski.bilet} if eski else {}))
        except BiletHatasi as h:
            if h.kod != "bilet_gecersiz" or eski is None:
                raise
            self.bilet = None
            y = await self._istek("masa_bilet_iste")
        self.bilet = bilet_coz(y, self.saat())
        return self.bilet

    async def yeni_bilet(self):
        """Eskisini yenilemeden yeni bilet (masa WebSocket'i 4011 ile kapandıysa ya da tünel 401 verdiyse)."""
        self.bilet = None
        return await self.bilet_al()

    async def iptal(self):
        """Bu kullanıcının bütün biletlerini düşürür (açık masa WebSocket'leri 4011 ile kapanır)."""
        await self._istek("masa_bilet_iptal")
        self.bilet = None
