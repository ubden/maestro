"""Masa WebSocket'i: biletle Maestro panelinin masa akışına bağlantı.

Karşı taraf (Maestro deposu): panel sunucu/pi/panel/panel.py (ws_masa, masa_ileti), masa.py (olay_suz, GELEN,
GIDEN), merkez sunucu/merkez/masa_vekil.go (tünel), ajan/masayerel/BENIOKU.md "Tüneli kullanma".

- Adres: tünel https://… ise wss://<aynı yol>/ws. Yalnız HTTPS/WSS; düz http/ws yalnız 127.0.0.1/localhost
  (sınamalar için). Yönlendirme izlenmez (YonlendirmeReddi): tünelin SON adresi verilmelidir.
- Bilet YALNIZ X-Maestro-Bilet başlığıyla gider; URL'ye, sorguya, Sec-WebSocket-Protocol'e konmaz. Origin,
  Cookie, Authorization gönderilmez (merkez atar, panel tarayıcı başlığı taşıyan masa isteğini reddeder).
- Panel → istemci: metin iletileri (JSON, "t" alanı). Ses iki iletidir: {"t":"ses","sira":n,"boyut":b[,"masa":..]}
  başlığı ve ardından ikili mp3. Başlık ile ikili arasına başka metin iletisi girebilir (panel aynı bağlantıya
  başka yayın da yazar); tarayıcıdaki gibi bekleyen başlık sıradaki ikiliyle eşlenir.
- İstemci → panel: yalnız GIDEBILIR türleri. onay_yanit HİÇ gönderilmez: SENSEI onay vermez ve reddetmez
  (kart "konsoldan ya da Slack'ten onaylayın" diye yalnız gösterilir).
"""

import asyncio
import json
import secrets
from urllib.parse import urlsplit, urlunsplit

import aiohttp

from . import KULLANICI_AJANI

BASLIK_BILET = "X-Maestro-Bilet"
KAPANIS_BILET = 4011                 # masa WebSocket'i bilet bittiği için kapandı (protokol.KapanisMasaBilet)
ILETI_SINIRI = 1 << 20               # panelin max_msg_size'ı ve tünelin ileti sınırı
BAGLANMA_SURESI_SN = 20
NABIZ_SN = 25

# Panelin masa bağlantısından kabul ettiği türlerden (masa.GELEN) SENSEI'nin kullandıkları. "onay_yanit" ve
# "masa_soyle" bilerek yok.
GIDEBILIR = frozenset({"kullanici", "kes", "gorunur", "masa_merhaba", "masa_tts", "masa_kapat", "uc"})
# 0.3.0: etkin uç (Maestro panel.py "etkin uç"): kalıcı dinleme bağlantısı /ws?dinleme=1 ve uç iletileri
UC_ISLEMLERI = frozenset({"merhaba", "durum", "al", "birak"})
YEREL_ANLAR = ("127.0.0.1", "localhost", "::1")


class BaglantiHatasi(Exception):
    """kod: adres | yetkisiz (401: yeni bilet gerekir) | yasak (403) | yok (404) | cok_fazla_istek (429) |
    panel_yok (502/503) | http_<durum> | ag | zaman_asimi | kapali | bozuk_yanit"""

    def __init__(self, kod, neden="", durum=None):
        self.kod, self.neden, self.durum = kod, neden or kod, durum
        super().__init__(f"{kod}: {self.neden}")


_DURUM_KODU = {401: ("yetkisiz", "bilet reddedildi"), 403: ("yasak", "tünel isteği reddetti"),
               404: ("yok", "tünelde masa yolu yok"), 429: ("cok_fazla_istek", "tünel sınırı aşıldı"),
               502: ("panel_yok", "merkez panele ulaşamadı"), 503: ("panel_yok", "panel hazır değil")}


def _durum_hatasi(durum):
    kod, neden = _DURUM_KODU.get(durum, (f"http_{durum}", f"tünel HTTP {durum} döndü"))
    return BaglantiHatasi(kod, neden, durum)


def _adres_bol(tunel):
    try:
        u = urlsplit(tunel)
    except ValueError:
        raise BaglantiHatasi("adres", "tünel adresi okunamadı") from None
    if u.username or u.password or u.query or u.fragment or not u.hostname:
        raise BaglantiHatasi("adres", "tünel adresi kimlik, sorgu ya da parça içermemeli")
    if u.scheme == "https":
        return u, "wss"
    if u.scheme == "http" and u.hostname in YEREL_ANLAR:
        return u, "ws"
    raise BaglantiHatasi("adres", "tünel adresi https olmalı")


def ws_adresi(tunel, sorgu=""):
    """https://maestro.example.com/pwa/ajan/masa → wss://maestro.example.com/pwa/ajan/masa/ws (sorgu: "dinleme=1")"""
    u, sema = _adres_bol(tunel)
    return urlunsplit((sema, u.netloc, u.path.rstrip("/") + "/ws", sorgu or "", ""))


def http_adresi(tunel, yol):
    u, _ = _adres_bol(tunel)
    return urlunsplit((u.scheme, u.netloc, u.path.rstrip("/") + "/" + yol.lstrip("/"), "", ""))


class YonlendirmeReddi(aiohttp.ClientError):
    """Karşı taraf başka adrese yönlendirdi."""


async def _yonlendirme(oturum, baglam, p):
    raise YonlendirmeReddi("yönlendirme reddedildi")


def oturum_ac(**kw):
    """Yönlendirmeyi reddeden aiohttp oturumu: aiohttp yönlendirmede özel başlıkları (masa bileti) yeni konağa da
    taşır ve ws_connect'in bunu kapatan parametresi yoktur."""
    izleme = aiohttp.TraceConfig()
    izleme.on_request_redirect.append(_yonlendirme)
    return aiohttp.ClientSession(trace_configs=[izleme], **kw)


def _basliklar(bilet):
    return {BASLIK_BILET: bilet, "User-Agent": KULLANICI_AJANI}


class MasaBaglantisi:
    """Tek masa WebSocket'i. Bağlantı yalnız konuşma süresince açık tutulur.

        b = MasaBaglantisi(bilet.tunel)
        await b.ac(bilet.bilet)
        await b.gorunmez()
        await b.soz_gonder("Merhaba")
        async for olay in b.olaylar(): ...     # ses olayında "veri" (mp3 baytları) vardır
        await b.kapat("bitti")
    """

    def __init__(self, tunel, oturum=None, sorgu=""):
        self.tunel = tunel
        self.ws_adres = ws_adresi(tunel, sorgu)
        self._oturum, self._kendi_oturumu = oturum, oturum is None
        self.ws = None
        self.kapanis_kodu = None
        self.gonderilen = []                 # gönderilen iletilerin türleri (tanı ve sınama)

    async def _oturum_al(self):
        if self._oturum is None or self._oturum.closed:
            self._oturum = oturum_ac(timeout=aiohttp.ClientTimeout(total=None, sock_connect=15))
            self._kendi_oturumu = True
        return self._oturum

    async def ac(self, bilet):
        oturum = await self._oturum_al()
        try:
            self.ws = await asyncio.wait_for(oturum.ws_connect(
                self.ws_adres, headers=_basliklar(bilet), heartbeat=NABIZ_SN, autoping=True,
                max_msg_size=ILETI_SINIRI, compress=0), BAGLANMA_SURESI_SN)
        except aiohttp.WSServerHandshakeError as e:
            await self._oturumu_kapat()
            raise _durum_hatasi(e.status) from None
        except asyncio.TimeoutError:
            await self._oturumu_kapat()
            raise BaglantiHatasi("zaman_asimi", "masa WebSocket'i zamanında açılmadı") from None
        except aiohttp.ClientError as e:
            await self._oturumu_kapat()
            raise BaglantiHatasi("ag", f"masa WebSocket'i açılamadı ({type(e).__name__})") from None
        self.kapanis_kodu = None
        return self

    @property
    def acik(self):
        return self.ws is not None and not self.ws.closed

    async def gonder(self, ileti):
        t = ileti.get("t") if isinstance(ileti, dict) else None
        if t not in GIDEBILIR:
            raise ValueError(f"masa bağlantısından gönderilmeyen ileti türü: {t!r}")
        if not self.acik:
            raise BaglantiHatasi("kapali", "masa WebSocket'i kapalı")
        try:
            await self.ws.send_str(json.dumps(ileti, ensure_ascii=False, separators=(",", ":")))
        except (ConnectionError, RuntimeError, aiohttp.ClientError):
            raise BaglantiHatasi("kapali", "masa WebSocket'ine yazılamadı") from None
        self.gonderilen.append(t)

    async def gorunmez(self):
        """Masa bağlantısı görünür sayılırsa panel telefon bildirimlerini bastırır; SENSEI ekranı "bakan biri"
        sayılmaz."""
        await self.gonder({"t": "gorunur", "v": False})

    async def merhaba(self, karsilama=False):
        """Panel bundan sonra bekleyen onay kartlarını bu bağlantıya sesle okur (karsilama=False: karşılama
        cümlesi yok)."""
        await self.gonder({"t": "masa_merhaba", "nonce": secrets.token_hex(12), "karsilama": bool(karsilama)})

    async def soz_gonder(self, metin, sesli=True):
        metin = " ".join(str(metin).split())[:8000]
        if not metin:
            raise ValueError("boş söz")
        await self.gonder({"t": "kullanici", "metin": metin, "sesli": bool(sesli)})
        return metin

    async def kes(self, neden=""):
        """Maestro'nun o anki seslendirmesini keser (panel: OTURUM.kesildi; başka uçta çalan ses de durur)."""
        await self.gonder({"t": "kes", **({"neden": str(neden)[:16]} if neden else {})})

    async def uc(self, islem, **alan):
        """Etkin uç iletisi (merhaba | durum | al | birak; panel.uc_ileti)."""
        if islem not in UC_ISLEMLERI:
            raise ValueError(f"bilinmeyen uç işlemi: {islem!r}")
        await self.gonder(dict({"t": "uc", "islem": islem}, **alan))

    async def mik_soz(self, metin, bas_ms, son_ms, kapi=None):
        """Mikrofondan tanınan söz (etkin uç kuralı ve mikrofon kapısı panelde; soz_once_ms: sözün başından ve sonundan
        bu yana geçen ms; kapi: yerel kapının kararı "kes" ise hitaptan sonrası)."""
        metin = " ".join(str(metin).split())[:8000]
        if not metin:
            raise ValueError("boş söz")
        ileti = {"t": "kullanici", "metin": metin, "sesli": True, "mik": True,
                 "soz_once_ms": [max(0, int(bas_ms)), max(0, int(son_ms))]}
        if kapi:
            ileti["kapi"] = kapi
        await self.gonder(ileti)
        return metin

    async def tts_bildir(self, olay, an_ms):
        """Ses çalmaya başladı / bitti (panelin yankı denetimi; an: istemcinin tekdüze saati, ms)."""
        await self.gonder({"t": "masa_tts", "olay": olay, "an": round(float(an_ms), 1)})

    async def olaylar(self):
        """Panelden gelen olaylar (sözlük). Ses olayı başlık + "veri" (bytes). Bağlantı kapanınca biter;
        kapanış kodu kapanis_kodu'nda."""
        bekleyen = None
        try:
            async for msg in self.ws:
                if msg.type == aiohttp.WSMsgType.TEXT:
                    try:
                        o = json.loads(msg.data)
                    except ValueError:
                        continue
                    if not isinstance(o, dict) or not isinstance(o.get("t"), str):
                        continue
                    if o["t"] == "ses":
                        bekleyen = o
                        continue
                    yield o
                elif msg.type == aiohttp.WSMsgType.BINARY:
                    if bekleyen is not None:
                        o, bekleyen = dict(bekleyen, veri=bytes(msg.data)), None
                        yield o
                elif msg.type == aiohttp.WSMsgType.ERROR:
                    break
        finally:
            self.kapanis_kodu = self.ws.close_code if self.ws is not None else None

    async def kapat(self, neden="bitti"):
        """masa_kapat bildirir ve WebSocket'i kapatır (1000)."""
        if self.acik:
            try:
                await self.gonder({"t": "masa_kapat", "neden": str(neden)[:40]})
            except BaglantiHatasi:
                pass
            try:
                await asyncio.wait_for(self.ws.close(code=1000, message=b"masa_kapat"), 3)
            except (asyncio.TimeoutError, ConnectionError, RuntimeError, aiohttp.ClientError):
                pass
        if self.ws is not None and self.kapanis_kodu is None:
            self.kapanis_kodu = self.ws.close_code
        await self._oturumu_kapat()

    async def _oturumu_kapat(self):
        if self._kendi_oturumu and self._oturum is not None and not self._oturum.closed:
            await self._oturum.close()


async def stt_jetonu(tunel, bilet, oturum=None):
    """POST {tünel}/api/stt-token: ElevenLabs gerçek zamanlı STT'nin tek kullanımlık jetonu (gizli; yazmayın).
    Tarayıcı bu jetonla wss://api.elevenlabs.io/v1/speech-to-text/realtime'a bağlanır (konsol.js sttAc)."""
    kendi = oturum is None
    oturum = oturum or oturum_ac()
    try:
        async with oturum.post(http_adresi(tunel, "api/stt-token"), headers=_basliklar(bilet),
                               timeout=aiohttp.ClientTimeout(total=20)) as r:
            if r.status != 200:
                try:
                    j = await r.json(content_type=None)
                    neden = str(j.get("hata") or "")[:120] if isinstance(j, dict) else ""
                except (ValueError, aiohttp.ClientError):
                    neden = ""
                h = _durum_hatasi(r.status)
                if neden:
                    h.neden = f"{h.neden}: {neden}"
                raise h
            try:
                j = await r.json(content_type=None)
            except ValueError:
                raise BaglantiHatasi("bozuk_yanit", "STT jetonu yanıtı JSON değil") from None
            jeton = j.get("token") if isinstance(j, dict) else None
            if not isinstance(jeton, str) or not jeton:
                raise BaglantiHatasi("bozuk_yanit", "yanıtta STT jetonu yok")
            return jeton
    except asyncio.TimeoutError:
        raise BaglantiHatasi("zaman_asimi", "STT jetonu zamanında gelmedi") from None
    except aiohttp.ClientError as e:
        raise BaglantiHatasi("ag", f"STT jetonu alınamadı ({type(e).__name__})") from None
    finally:
        if kendi:
            await oturum.close()
