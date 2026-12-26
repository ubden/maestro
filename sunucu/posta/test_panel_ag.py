# -*- coding: utf-8 -*-
"""Panelin ajan uçları (/api/ag/*) ve merkez olay akışının dinlenmesi (sunucu/pi/panel/panel.py): sahte bir merkezle
(aiohttp sınama sunucusu; /yerel/* yollarını ve SSE akışını taklit eder). Gerçek merkez, ağ ve Cloudflare kullanılmaz.
Tarayıcı kapısı test_panel_posta.py'deki gibi sınanır: Access anahtarları taklit, belirteç test_onay'ın anahtarıyla imzalı.

Çalıştırma:  python -m unittest test_panel_ag -v   (sunucu/posta içinde)
"""
import asyncio
import copy
import json
import logging
import os
import shutil
import socket
import sys
import tempfile
import time
import types
import unittest
from datetime import datetime, timedelta, timezone

BURA = os.path.dirname(os.path.abspath(__file__))
os.environ["MAESTRO_POSTA_KOK"] = BURA
sys.path.insert(0, BURA)
sys.path.insert(0, os.path.join(BURA, "..", "pi", "panel"))
import aiohttp  # noqa: E402
from aiohttp import web  # noqa: E402
from aiohttp.test_utils import TestClient, TestServer  # noqa: E402

import cf_erisim  # noqa: E402
import masa  # noqa: E402
import panel  # noqa: E402
from test_onay import AUD, TAKIM, jwks, jwt_uret  # noqa: E402

ANAHTAR = "merkez-yerel-anahtar-sinama-0123456789abcdef"
PC, PI, ESKI = "aj_0123456789ab", "aj_aaaaaaaaaaaa", "aj_bbbbbbbbbbbb"
TV = "tv_0123456789ab"
YAZMA_UCLARI = {"/api/ag/kod": {"ad": "x"}, "/api/ag/varsayilan": {"ajan": PI}, "/api/ag/ad": {"ajan": PC, "ad": "Yeni"},
                "/api/ag/iptal": {"ajan": PI, "onay": "Raspberry Pi"}, "/api/ag/kaldir": {"ajan": PC, "onay": "Ana PC"}, "/api/ag/uyandir": {"ajan": PI},
                "/api/ag/kisayol": {"ajan": PC, "kisayol": "ses_ac"}, "/api/ag/tv": {"cihaz": TV, "tus": "yukari"},
                "/api/ag/tv/bul": {}, "/api/ag/tv/ekle": {"adres": "192.168.1.60", "ad": "Yatak Odası TV"}, "/api/ag/tv/sil": {"cihaz": TV}}
YENI_YETENEK = ["kabuk", "claude", "dosya", "wol", "yokla", "oturum", "ekran", "pencere", "girdi", "kisayol"]   # Aşama 9 Windows ajanı


def ajanlar():
    kablolu, kablosuz = True, False
    return [
        {"id": PC, "ad": "Ana PC", "cevrimici": True, "varsayilan": True, "son_gorulme": "2026-11-29T10:00:00Z", "surum": "0.2.0", "durum": "etkin",
         "bilgi": {"os": "windows", "arch": "amd64", "host": "DESKTOP-ANA", "kullanici": "deniz", "yetenekler": ["kabuk", "claude", "dosya", "wol", "yokla"],
                   "ag": [{"ad": "Wi-Fi", "mac": "aa:bb:cc:dd:ee:01", "ip": "192.168.1.20", "cidr": "192.168.1.20/24", "kablolu": kablosuz}],
                   "uyanma": {"hizli_baslatma": True, "uyandiranlar": []}}},
        {"id": PI, "ad": "Raspberry Pi", "cevrimici": False, "varsayilan": False, "son_gorulme": "2026-11-29T09:57:00Z", "surum": "0.2.0", "durum": "etkin",
         "bilgi": {"os": "linux", "arch": "arm64", "host": "dugum4", "kullanici": "pi", "yetenekler": ["kabuk", "dosya", "wol", "yokla"],
                   "ag": [{"ad": "eth0", "mac": "aa:bb:cc:dd:ee:02", "ip": "192.168.1.30", "cidr": "192.168.1.30/24", "kablolu": kablolu}]}},
        {"id": ESKI, "ad": "Eski Laptop", "cevrimici": False, "varsayilan": False, "surum": "0.1.0", "durum": "iptal",
         "bilgi": {"os": "windows", "arch": "amd64", "host": "LAPTOP", "kullanici": "deniz", "yetenekler": [], "ag": []}},
    ]


class SahteMerkez:
    """maestro-merkez'in /yerel/* yüzeyinin sınama taklidi (yanıt biçimleri protokol/yerel.go ile aynı)."""

    def __init__(self):
        self.ajanlar = ajanlar()
        self.cagrilar = []                     # (yöntem, yol, gövde)
        self.olay_kuyrugu = asyncio.Queue()
        self.sse_sayisi = 0
        self.kodlar = []
        self.uyandir_yarim = False
        self.kaldir_hata = None                # /yerel/kendini-kaldir: (durum, hata) ise o hata döner
        self.surum = None                     # GET /yerel/surum gövdesi (protokol.SurumOzeti); None: eski merkez (uç yok, 404)
        self.gorev_bitti = None                # /yerel/gorev ve /yerel/ekran: None ise başarı; dict ise bu "bitti" satırı döner
        self.gorev_hata = None                 # (durum, hata): akış başlamadan HTTP hatası (yetenek_yok gibi)
        self.ekran_veri = bytes(range(256)) * 64   # sahte JPEG gövdesi (16 KiB)
        self.ekran_yollari = []
        self.merkez_surum = "0.4.4"            # GET /saglik (herkese açık)
        self.tvler = [{"id": TV, "ad": "Salon TV", "tur": "firetv", "seri": "G070GIZLISERI", "macler": ["aa:bb:cc:00:11:22"], "model": "AFTKA002",
                       "uretici": "Xiaomi", "surum": "Fire OS 8.1.8", "son_adres": "192.168.1.50", "port": 5555, "son_ag": "192.168.1.0/24",
                       "son_ajan": PC, "son_ajan_ad": "Ana PC", "son_gorulme": "2026-11-30T03:00:00Z", "eklenme": "2026-11-30T02:00:00Z", "ulasilabilir": True}]
        self.tv_eski = False                    # Aşama 10 öncesi merkez: /yerel/tv yok (404)
        self.tv_bitti = None                    # /yerel/tv: None ise başarı; dict ise bu "bitti" satırı döner
        self.tv_hata = None                     # (durum, hata): akış başlamadan HTTP hatası
        self.tv_gecikme = 0                     # sn: ekle bu kadar sürer (televizyonda izin bekleniyormuş gibi)
        self.tv_kapi = None                     # asyncio.Event: verilirse ekle, sınama kapıyı açana dek sürer
        self.tv_ekle_seri = "G070YENISERI"      # ekle: bağlanılan cihazın seri no'su (kayıtlı seri: kayıt güncellenir)
        self.tv_bul_sonuc = {                   # bul: merkezin TvSonuc'u (ilk ajan + diger + hatalar)
            "islem": "bul", "uzerinden": PC, "uzerinden_ad": "Ana PC", "aglar": ["192.168.1.0/24"],
            "bulunanlar": [
                {"adres": "192.168.1.50", "port": 5555, "ag": "192.168.1.0/24", "kaynaklar": ["adb", "ssdp"], "ad": "Salon", "model": "AFTKA002",
                 "uretici": "Xiaomi", "mac": "aa:bb:cc:00:11:22", "adb": "yetkili", "seri": "G070GIZLISERI", "kayitli": "Salon TV"},
                {"adres": "192.168.1.60", "port": 5555, "ag": "192.168.1.0/24", "kaynaklar": ["mdns", "adb", "telnet"], "ad": "Deniz’s Fire TV",
                 "model": "AFTBR92D74", "uretici": "Amazon", "mac": "aa:bb:cc:00:33:44", "adb": "eslesmemis"},
                {"adres": "8.8.8.8", "port": 5555, "ag": "8.8.8.0/24", "kaynaklar": ["adb"], "adb": "eslesmemis"},      # özel ağ dışı: atılır
                {"adres": "192.168.1.70", "port": 5556, "ag": "192.168.1.0/24", "kaynaklar": ["ssdp"], "ad": "Mutfak", "adb": "garip"}],
            "diger": [{"ajan": PI, "ajan_ad": "Raspberry Pi", "aglar": ["10.0.0.0/24"],
                       "bulunanlar": [{"adres": "10.0.0.9", "ag": "10.0.0.0/24", "kaynaklar": ["adb"], "adb": "tls", "seri": "TLSSERI"}]}],
            "hatalar": [{"ajan": ESKI, "ajan_ad": "Eski Laptop", "hata": "baglanti_koptu"}],
            "not": "kısa not"}
        self.saglik_basliklari = []
        self.uyandir_satirlari = [
            {"t": "cikti", "gorev": "", "akis": "err", "veri": "Uyandırma: Raspberry Pi → Ana PC üzerinden, ağ 192.168.1.0/24, yayın 192.168.1.255; MAC: aa:bb:cc:dd:ee:02 (kablolu)\n"},
            {"t": "cikti", "gorev": "", "akis": "err", "veri": "[bekleme] Raspberry Pi henüz çevrimiçi değil (15/90 sn)\n"},
            {"t": "cikti", "gorev": "", "akis": "err", "veri": "Raspberry Pi çevrimiçi oldu (21 sn)\n"},
            {"t": "bitti", "gorev": "", "kod": 0, "hata": "", "sonuc": {"hedef": PI, "hedef_ad": "Raspberry Pi", "uzerinden": PC, "uzerinden_ad": "Ana PC",
                                                                      "ag": "192.168.1.0/24", "yayin": "192.168.1.255", "macler": ["aa:bb:cc:dd:ee:02"],
                                                                      "beklendi": True, "uyandi": True, "sure_sn": 21}}]

    def bul(self, kimlik, etkin=True):
        return next((a for a in self.ajanlar if a["id"] == kimlik and (not etkin or a["durum"] == "etkin")), None)

    def uygulama(self):
        @web.middleware
        async def koru(req, handler):         # gerçek merkez gibi: tünelden gelen başlık ya da yanlış anahtar reddedilir
            if req.path == "/saglik":          # herkese açık uç (anahtar istemez)
                self.saglik_basliklari.append(dict(req.headers))
                return await handler(req)
            if "X-Forwarded-For" in req.headers or "Cf-Connecting-Ip" in req.headers:
                return web.json_response({"hata": "yasak"}, status=403)
            if req.headers.get("X-Maestro-Yerel") != ANAHTAR:
                return web.json_response({"hata": "yetkisiz"}, status=401)
            govde = None
            if req.can_read_body:
                govde = await req.json()
            self.cagrilar.append((req.method, req.path, govde))
            return await handler(req)

        async def liste(req):
            return web.json_response(copy.deepcopy(self.ajanlar))

        async def tek(req):
            a = self.bul(req.match_info["id"])
            return web.json_response(a) if a else web.json_response({"hata": "ajan_yok"}, status=404)

        async def kod(req):
            k = "".join(__import__("random").choice("0123456789ABCDEFGHJKMNPQRSTVWXYZ") for _ in range(8))
            self.kodlar.append(k)
            bitis = (datetime.now(timezone.utc) + timedelta(minutes=15)).isoformat().replace("+00:00", "Z")
            return web.json_response({"kod": k, "gecerlilik": bitis})

        async def varsayilan(req):
            a = self.bul((await req.json()).get("ajan"))
            if not a:
                return web.json_response({"hata": "ajan_yok"}, status=404)
            for b in self.ajanlar:
                b["varsayilan"] = b is a
            return web.json_response({"ok": True, "id": a["id"], "ad": a["ad"]})

        async def ad(req):
            a, yeni = self.bul(req.match_info["id"]), (await req.json()).get("ad")
            if not a:
                return web.json_response({"hata": "ajan_yok"}, status=404)
            if any(b is not a and b["durum"] == "etkin" and panel.ad_duzle(b["ad"]) == panel.ad_duzle(yeni) for b in self.ajanlar):
                return web.json_response({"hata": "ad_kullanimda"}, status=409)
            a["ad"] = yeni
            return web.json_response({"ok": True, "id": a["id"], "ad": yeni})

        async def iptal(req):
            a = self.bul(req.match_info["id"])
            if not a:
                return web.json_response({"hata": "ajan_yok"}, status=404)
            a.update(durum="iptal", cevrimici=False, varsayilan=False)
            return web.json_response({"ok": True, "id": a["id"], "ad": a["ad"]})

        async def kendini_kaldir(req):        # 2026-12-11: kod merkezde üretilir, panele hiç gelmez
            a = self.bul((await req.json()).get("ajan"))
            if not a:
                return web.json_response({"hata": "ajan_yok"}, status=404)
            if self.kaldir_hata:
                return web.json_response({"hata": self.kaldir_hata[1]}, status=self.kaldir_hata[0])
            a.update(durum="iptal", cevrimici=False, varsayilan=False)
            return web.json_response({"ok": True, "id": a["id"], "ad": a["ad"], "ayrildi": True, "iptal": True})

        async def uyandir(req):
            if not self.bul((await req.json()).get("hedef")):
                return web.json_response({"hata": "ajan_yok"}, status=404)
            y = web.StreamResponse(headers={"Content-Type": "application/x-ndjson; charset=utf-8"})
            await y.prepare(req)
            satirlar = self.uyandir_satirlari[:-1] if self.uyandir_yarim else self.uyandir_satirlari
            for s in satirlar:
                await y.write((json.dumps(s, ensure_ascii=False) + "\n").encode())
                await asyncio.sleep(0.01)
            return y

        async def olaylar(req):
            self.sse_sayisi += 1
            y = web.StreamResponse(headers={"Content-Type": "text/event-stream; charset=utf-8"})
            await y.prepare(req)
            await y.write(b": bagli\n\n")
            while True:
                o = await self.olay_kuyrugu.get()
                if o is None:                  # akışı kapat (merkez yeniden başlıyormuş gibi)
                    break
                await y.write(("event: %s\ndata: %s\n\n" % (o.get("olay", ""), json.dumps(o, ensure_ascii=False))).encode())
            return y

        async def surum(req):
            if self.surum is None:
                return web.Response(status=404, text="404 page not found")
            return web.json_response(self.surum)

        async def saglik(req):
            return web.json_response({"ok": True, "surum": self.merkez_surum})

        async def akis_bitti(req, satir):      # merkezin akışlı yanıtı: bir çıktı satırı (tarayıcıya gitmemeli), sonda bitti
            y = web.StreamResponse(headers={"Content-Type": "application/x-ndjson; charset=utf-8"})
            await y.prepare(req)
            await y.write((json.dumps({"t": "cikti", "gorev": "g_1", "akis": "err", "veri": "[ekran] ic ayrinti\n"}) + "\n").encode())
            await y.write((json.dumps(satir, ensure_ascii=False) + "\n").encode())
            return y

        async def gorev(req):
            j = await req.json()
            if self.gorev_hata:
                return web.json_response({"hata": self.gorev_hata[1]}, status=self.gorev_hata[0])
            if not self.bul(j.get("ajan")):
                return web.json_response({"hata": "ajan_yok"}, status=404)
            sonuc = {"ad": (j.get("arg") or {}).get("ad", ""), "yontem": "api", "ses": {"seviye": 35, "sessiz": False},
                     "on_plan": {"baslik": "Gizli Belge.docx - Word", "surec": "WINWORD.EXE"}, "pano": "gizli pano"}
            return await akis_bitti(req, self.gorev_bitti or {"t": "bitti", "gorev": "g_1", "kod": 0, "hata": "", "sonuc": sonuc})

        async def ekran(req):
            j = await req.json()
            if self.gorev_hata:
                return web.json_response({"hata": self.gorev_hata[1]}, status=self.gorev_hata[0])
            yol = j.get("yol") or ""
            self.ekran_yollari.append(yol)
            dosya = os.path.join(yol, "ekran-ana-pc-20261130-031500.jpg")
            if self.gorev_bitti is None:
                with open(dosya, "wb") as f:     # merkez görüntüyü istenen klasöre yazar (aynı makine, aynı kullanıcı)
                    f.write(self.ekran_veri)
            s = {"genislik": 1920, "yukseklik": 540, "bicim": "jpeg", "boyut": len(self.ekran_veri), "sha256": "x", "yol": dosya,
                 "monitorler": [{"no": 1}, {"no": 2}], "on_plan": {"baslik": "Gizli Belge.docx - Word"}, "zaman": "2026-11-30T03:15:00Z", "sure_ms": 140}
            return await akis_bitti(req, self.gorev_bitti or {"t": "bitti", "gorev": "g_2", "kod": 0, "hata": "", "sonuc": s})

        async def tv_liste(req):
            if self.tv_eski:
                return web.Response(status=404, text="404 page not found")
            return web.json_response(copy.deepcopy(self.tvler))

        async def tv(req):
            j = await req.json()
            if self.tv_eski:
                return web.Response(status=404, text="404 page not found")
            if self.tv_hata:
                return web.json_response({"hata": self.tv_hata[1]}, status=self.tv_hata[0])
            if j.get("islem") == "bul":
                return await akis_bitti(req, self.tv_bitti or {"t": "bitti", "gorev": "g_4", "kod": 0, "hata": "", "sonuc": copy.deepcopy(self.tv_bul_sonuc)})
            if j.get("islem") == "ekle":
                y = web.StreamResponse(headers={"Content-Type": "application/x-ndjson; charset=utf-8"})
                await y.prepare(req)             # gerçek merkez gibi: akış hemen açılır, izin beklenirken satır gelmez
                await y.write((json.dumps({"t": "cikti", "gorev": "g_5", "akis": "err", "veri": "[tv] ic ayrinti: izin bekleniyor\n"}) + "\n").encode())
                await asyncio.sleep(self.tv_gecikme)
                if self.tv_kapi:
                    await self.tv_kapi.wait()
                if self.tv_bitti:
                    await y.write((json.dumps(self.tv_bitti, ensure_ascii=False) + "\n").encode())
                    return y
                k = next((c for c in self.tvler if c["seri"] == self.tv_ekle_seri), None)
                if k is None:                      # merkez tvKaydet: yeni kayıt (aynı seri no varsa güncellenir)
                    k = {"id": "tv_%012x" % (0xbbbbbbbbbbbb + len(self.tvler)), "seri": self.tv_ekle_seri, "tur": "firetv", "macler": ["aa:bb:cc:00:33:44"],
                         "eklenme": "2026-11-30T12:00:00Z"}
                    self.tvler.append(k)
                ad = j.get("ad") or "Deniz's Fire TV"
                temel, n = ad, 2
                while any(c is not k and panel.ad_duzle(c.get("ad")) == panel.ad_duzle(ad) for c in self.tvler):
                    ad, n = "%s %d" % (temel, n), n + 1
                adres, _, port = (j.get("adres") or "").partition(":")
                k.update(ad=ad, model="AFTBR92D74", uretici="Amazon", surum="Fire OS 8.1.8.6", son_adres=adres, port=int(port or 5555),
                         son_ag="192.168.1.0/24", son_ajan=PC, son_ajan_ad="Ana PC", son_gorulme="2026-11-30T12:00:00Z")
                s = {"islem": "baglan", "cihaz": {"seri": self.tv_ekle_seri, "adres": adres, "port": int(port or 5555), "macler": ["aa:bb:cc:00:33:44"]},
                     "parmak_izi": "AB:CD:EF:01:23:45:67:89:AB:CD:EF:01:23:45:67:89", "kayit": copy.deepcopy(k), "uzerinden": PC, "uzerinden_ad": "Ana PC"}
                await y.write((json.dumps({"t": "bitti", "gorev": "g_5", "kod": 0, "hata": "", "sonuc": s}, ensure_ascii=False) + "\n").encode())
                return y
            if not any(c["id"] == j.get("cihaz") for c in self.tvler):
                return web.json_response({"hata": "tv_yok"}, status=404)
            s = {"islem": j.get("islem"), "tuslar": (j.get("arg") or {}).get("tuslar"), "uzerinden_ad": "Ana PC",
                 "cihaz": {"seri": "G070GIZLISERI", "adres": "192.168.1.50", "port": 5555, "macler": ["aa:bb:cc:00:11:22"]}}
            return await akis_bitti(req, self.tv_bitti or {"t": "bitti", "gorev": "g_3", "kod": 0, "hata": "", "sonuc": s})

        async def tv_sil(req):
            if self.tv_eski:
                return web.Response(status=404, text="404 page not found")
            k = next((c for c in self.tvler if c["id"] == req.match_info["id"]), None)
            if k is None:
                return web.json_response({"hata": "tv_yok"}, status=404)
            self.tvler.remove(k)
            return web.json_response({"ok": True, "id": k["id"], "ad": k["ad"]})

        app = web.Application(middlewares=[koru])
        app.router.add_get("/yerel/surum", surum)
        app.router.add_get("/saglik", saglik)
        app.router.add_get("/yerel/ajanlar", liste)
        app.router.add_get("/yerel/ajan/{id}", tek)
        app.router.add_post("/yerel/kod", kod)
        app.router.add_post("/yerel/varsayilan", varsayilan)
        app.router.add_post("/yerel/ajan/{id}/ad", ad)
        app.router.add_delete("/yerel/ajan/{id}", iptal)
        app.router.add_post("/yerel/kendini-kaldir", kendini_kaldir)
        app.router.add_post("/yerel/uyandir", uyandir)
        app.router.add_get("/yerel/olaylar", olaylar)
        app.router.add_post("/yerel/gorev", gorev)
        app.router.add_post("/yerel/ekran", ekran)
        app.router.add_get("/yerel/tv/cihazlar", tv_liste)
        app.router.add_post("/yerel/tv", tv)
        app.router.add_delete("/yerel/tv/cihaz/{id}", tv_sil)
        return app

    def yazmalar(self):
        return [c for c in self.cagrilar if c[0] != "GET"]


class SahteWS:
    def __init__(self):
        self.olaylar = []

    async def send_str(self, s):
        self.olaylar.append(json.loads(s))


class Toplayici(logging.Handler):
    def __init__(self):
        super().__init__(logging.DEBUG)
        self.kayitlar = []

    def emit(self, kayit):
        try:
            m = kayit.getMessage()
        except Exception:
            m = str(kayit.msg)
        self.kayitlar.append("%s %s %r" % (kayit.name, m, kayit.args))


def bos_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


class PanelAjanSinamalari(unittest.IsolatedAsyncioTestCase):
    if os.name == "nt":                     # Windows'ta aiodns seçici döngü ister (Pi'de gerekmez)
        loop_factory = asyncio.SelectorEventLoop

    async def asyncSetUp(self):
        self.dizin = tempfile.mkdtemp(prefix="panel-ag-")
        self.addCleanup(shutil.rmtree, self.dizin, ignore_errors=True)
        self.anahtar_yolu = os.path.join(self.dizin, "yerel-anahtar")
        with open(self.anahtar_yolu, "w", encoding="utf-8") as f:
            f.write(ANAHTAR + "\n")
        self.toplayici = Toplayici()
        kok = logging.getLogger()
        eski_duzey = kok.level
        kok.setLevel(logging.DEBUG)
        kok.addHandler(self.toplayici)
        self.addCleanup(kok.setLevel, eski_duzey)
        self.addCleanup(kok.removeHandler, self.toplayici)

        self.merkez = SahteMerkez()
        self.ms = TestServer(self.merkez.uygulama())
        await self.ms.start_server()
        self.addAsyncCleanup(self.ms.close)
        self.addAsyncCleanup(self.akislari_birak)
        self.ayar = {"MAESTRO_CF_TAKIM": TAKIM, "MAESTRO_CF_AUD": AUD, "MAESTRO_SAHIP_EPOSTA": "sahip@ornek.com"}
        anahtarlar = cf_erisim.anahtarlar_coz(jwks())

        def yama(ad, deger):
            eski = getattr(panel, ad)
            setattr(panel, ad, deger)
            self.addCleanup(setattr, panel, ad, eski)

        async def cf_anahtarlar(takim, yenile=False):
            return anahtarlar

        yama("AG_GENEL", "https://maestro.ornek.com/pwa/ajan")
        yama("AG_MERKEZ", str(self.ms.make_url("/")).rstrip("/"))
        yama("AG_ANAHTAR", self.anahtar_yolu)
        yama("AG_BEKLEME", 0.05)
        yama("AG_BEKLEME_EN_COK", 0.2)
        yama("ops_env", lambda: dict(self.ayar))
        yama("cf_anahtarlar", cf_anahtarlar)
        panel.AG.update(liste=[], erisim=None, neden="", zaman=0, uyan=None, surum={})
        self.addCleanup(panel.AG.update, liste=[], erisim=None, neden="", zaman=0, uyan=None, surum={})
        panel.AG_OZET["deneme"] = None
        self.addCleanup(panel.AG_OZET.update, deneme=None)
        panel.AG_TV_SON["cihaz"].clear()          # televizyon sıklık sınırı sınamalar arasında taşınmasın
        panel.AG_TV_SON["toplam"].clear()
        self.tv_yonetim_sifirla()                 # tarama/ekleme/silme sınırı ve süren iş
        self.addCleanup(self.tv_yonetim_sifirla)
        panel.OTURUM.http = aiohttp.ClientSession()
        self.addAsyncCleanup(self.oturum_kapat)
        panel.OTURUM.baglantilar.clear()
        panel.OTURUM.gecmis.clear()
        self.ws = SahteWS()
        panel.OTURUM.baglantilar.add(self.ws)
        self.addCleanup(panel.OTURUM.baglantilar.clear)
        app = panel.uygulama()
        app.on_startup.remove(panel.basla)
        app.on_cleanup.remove(panel.bitir)
        self.c = TestClient(TestServer(app))
        await self.c.start_server()
        self.addAsyncCleanup(self.c.close)
        self.kaynak = "http://" + str(self.c.make_url("/")).split("://", 1)[1].rstrip("/")

    async def akislari_birak(self):
        for _ in range(4):                  # açık SSE işleyicileri kapansın (sunucu kapanışı onları beklemesin)
            self.merkez.olay_kuyrugu.put_nowait(None)
        await asyncio.sleep(0)

    async def oturum_kapat(self):
        await panel.OTURUM.http.close()
        panel.OTURUM.http = None

    def olaylar(self, t):
        return [o for o in self.ws.olaylar if o.get("t") == t]

    def tarayici(self, **degisen):
        # Tünelden gelen gerçek bir istek gibi: Cf-* ve X-Forwarded-For de var; panel bunları merkeze İLETMEMELİ
        h = {"Origin": self.kaynak, "X-Maestro-Posta": "1", "Cf-Ray": "8e1f2a3b4c5d6e7f-IST", "Sec-Fetch-Site": "same-origin",
             "Cf-Connecting-Ip": "203.0.113.9", "X-Forwarded-For": "203.0.113.9", "Cf-Access-Jwt-Assertion": jwt_uret(email="sahip@ornek.com")}
        h.update(degisen)
        return {k: v for k, v in h.items() if v is not None}

    async def yaz(self, yol, govde, **baslik):
        return await self.c.post(yol, json=govde, headers=self.tarayici(**baslik))

    async def bekle(self, kosul, sure=5.0):
        for _ in range(int(sure / 0.02)):
            if kosul():
                return True
            await asyncio.sleep(0.02)
        self.fail("koşul %s sn içinde sağlanmadı" % sure)

    # ------------------------------------------------------------------ liste
    async def test_liste_ve_yeni_baglanan_tarayici(self):
        r = await self.c.get("/api/ag/ajanlar")
        j = await r.json()
        self.assertEqual((r.status, j["tamam"], j["erisim"]), (200, True, True))
        self.assertEqual([a["id"] for a in j["ajanlar"]], [PC, PI, ESKI])
        self.assertEqual(r.headers.get("Cache-Control"), "no-store")
        self.assertEqual(panel.AG["erisim"], True)
        self.assertEqual(len(self.olaylar("ag_liste")), 1, "ilk başarılı okuma tarayıcılara yayılır")
        await self.c.get("/api/ag/ajanlar")
        self.assertEqual(len(self.olaylar("ag_liste")), 1, "değişmeyen liste yeniden yayılmaz")
        r = await self.c.get("/api/ag/ajanlar", headers={"Origin": "https://kotu.example"})
        self.assertEqual(r.status, 403)
        async with self.c.ws_connect("/ws") as ws:
            gelen = [json.loads((await ws.receive(timeout=5)).data) for _ in range(5)]
        ag = next(o for o in gelen if o["t"] == "ag_liste")
        self.assertEqual(([a["id"] for a in ag["ajanlar"]], ag["erisim"]), ([PC, PI, ESKI], True))
        self.assertEqual([o["t"] for o in gelen][:4], ["gecmis", "oto", "pencereler", "posta_liste"], "mevcut sıra korunur")
        self.assertFalse(any(o.get("t", "").startswith("ajan_") for o in self.ws.olaylar + gelen), "ajan_ öneki alt ajanlarındır")

    async def test_surum_bilgisi_salt_okunur(self):
        # Yayındaki imzalı sürüm (merkezin /yerel/surum'u; maestro-ajan surum-bilgi ile aynı veri), merkezin sürümü (/saglik) ve
        # panelin yapı işareti; ajanın güncelleme durumu listede (bilgi.guncelleme) olduğu gibi gelir.
        self.merkez.surum = {"var": True, "surum": "0.4.4", "sira": 7, "gecerlilik": "2027-01-01T00:00:00Z", "anahtar": "birincil",
                             "platformlar": ["windows/amd64"], "alinma": "2026-11-30T08:00:00Z", "beklenmeyen": {"x": 1}}
        self.merkez.ajanlar[0]["bilgi"]["guncelleme"] = {"kip": "servis", "durum": "geri_alindi", "hedef_surum": "0.4.4",
                                                         "son_kontrol": "2026-11-30T08:01:00Z", "son_hata": "sağlık denetimi geçmedi"}
        r = await self.c.get("/api/ag/ajanlar")
        j = await r.json()
        self.assertEqual(r.status, 200)
        s = j["surum"]
        self.assertRegex(s["panel"], r"^[0-9a-f]{12}$")
        self.assertEqual(s["panel"], panel.PANEL_SURUM)
        self.assertEqual(s["merkez"], "0.4.4")
        self.assertEqual(s["yayinda"], {"var": True, "surum": "0.4.4", "sira": 7, "gecerlilik": "2027-01-01T00:00:00Z", "anahtar": "birincil",
                                        "alinma": "2026-11-30T08:00:00Z"}, "yalnız bilinen düz alanlar")
        self.assertEqual(j["ajanlar"][0]["bilgi"]["guncelleme"]["son_hata"], "sağlık denetimi geçmedi")
        self.assertEqual(self.olaylar("ag_liste")[-1]["surum"], s, "konsollar olayla da alır")
        self.assertNotIn("X-Maestro-Yerel", self.merkez.saglik_basliklari[-1], "herkese açık uca anahtar gitmez")
        self.assertIn(("GET", "/yerel/surum", None), self.merkez.cagrilar)
        self.assertNotIn("yenile=1", json.dumps(self.merkez.cagrilar), "S3 zorlanmaz")
        self.assertEqual(self.merkez.yazmalar(), [], "salt okunur")
        n = len(self.olaylar("ag_liste"))
        await self.c.get("/api/ag/ajanlar")
        self.assertEqual(len(self.olaylar("ag_liste")), n, "değişmeyen sürüm yeniden yayılmaz")
        self.merkez.surum = dict(self.merkez.surum, surum="0.4.5", sira=8)
        await self.c.get("/api/ag/ajanlar")
        self.assertEqual(self.olaylar("ag_liste")[-1]["surum"]["yayinda"]["surum"], "0.4.5", "yeni yayın yayılır")

    async def test_eski_merkezde_surum_ucu_yoksa_liste_calisir(self):
        self.merkez.merkez_surum = None
        r = await self.c.get("/api/ag/ajanlar")
        j = await r.json()
        self.assertEqual((r.status, j["tamam"], len(j["ajanlar"])), (200, True, 3))
        self.assertNotIn("yayinda", j["surum"])
        self.assertIn("HTTP 404", j["surum"]["yayinda_hata"])
        self.assertNotIn("merkez", j["surum"])

    def test_surum_rozeti_node(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node yok; elle: node --test sunucu/posta/ag_surum.test.mjs")
        p = __import__("subprocess").run([node, "--test", os.path.join(BURA, "ag_surum.test.mjs")], capture_output=True, timeout=120)
        cikti = p.stdout.decode("utf-8", "replace") + p.stderr.decode("utf-8", "replace")
        self.assertEqual(p.returncode, 0, cikti)
        self.assertRegex(cikti, r"fail 0")

    # ------------------------------------------------------------------ kenar çubuğu özeti (/api/ag/ozet)
    async def ozet(self, **baslik):
        r = await self.c.get("/api/ag/ozet", headers=baslik or None)
        return r, (await r.json() if r.content_type == "application/json" else None)

    def merkez_okumalari(self):
        return [c for c in self.merkez.cagrilar if c[1] == "/yerel/ajanlar"]

    def masa_baglantisi(self, ajan, kapaniyor=False, kapali=False):
        class Sahte:                                        # kümeye girebilmesi için varsayılan (kimlik) eşitliği
            pass
        ws = Sahte()
        ws.closed, ws.masa = kapali, types.SimpleNamespace(ajan=ajan, kapaniyor=kapaniyor)
        panel.MASA_BAGLANTILAR.add(ws)
        self.addCleanup(panel.MASA_BAGLANTILAR.discard, ws)
        return ws

    async def test_ozet_govde_bicimi_ve_gizli_alan_yok(self):
        self.merkez.surum = {"var": True, "surum": "0.4.4", "sira": 7, "suresi_doldu": False, "gecerlilik": "2027-01-01T00:00:00Z", "anahtar": "birincil",
                             "alinma": "2026-11-30T08:00:00Z", "hata": "s3 ayrintisi"}
        self.merkez.ajanlar[0]["bilgi"]["guncelleme"] = {"kip": "servis", "durum": "geri_alindi", "hedef_surum": "0.4.4", "son_hata": "sağlık denetimi geçmedi",
                                                         "son_kontrol": "2026-11-30T08:01:00Z", "yol": "C:/gizli/yol"}
        kuyruk = asyncio.Queue()
        panel.ONAY_DUYURU.add(kuyruk)
        self.addCleanup(panel.ONAY_DUYURU.discard, kuyruk)
        self.masa_baglantisi(PC)
        self.masa_baglantisi(PI, kapaniyor=True)           # pencere kapanıyor: sayılmaz
        self.masa_baglantisi(PI, kapali=True)              # soket kapanmış: sayılmaz
        r, j = await self.ozet()
        self.assertEqual(r.status, 200)
        self.assertEqual(r.headers.get("Cache-Control"), "no-store")
        self.assertEqual(j, {
            "tamam": True,
            "merkez": {"erisim": True, "surum": "0.4.4", "neden": ""},
            "yayinda": {"var": True, "surum": "0.4.4", "sira": 7, "suresi_doldu": False},
            "panel": panel.PANEL_SURUM,
            "ajan": {"cevrimici": 1, "toplam": 2, "liste": [
                {"ad": "Ana PC", "surum": "0.2.0", "cevrimici": True, "durum": "etkin", "bilgi": {"guncelleme": {"kip": "servis", "durum": "geri_alindi"}}},
                {"ad": "Raspberry Pi", "surum": "0.2.0", "cevrimici": False, "durum": "etkin", "bilgi": {}}]},
            "masa": {"baglanti": 1, "ajanlar": ["Ana PC"], "posta": False, "slack_dinleyici": True}})    # masadan posta onayı varsayılan kapalı
        self.assertRegex(j["panel"], r"^[0-9a-f]{12}$")
        ham = json.dumps(j, ensure_ascii=False)
        for gizli in (ANAHTAR, "aa:bb:cc", "192.168.", "DESKTOP-ANA", "dugum4", "birincil", "gecerlilik", "alinma", "s3 ayrintisi", "sağlık denetimi", "gizli",
                      "Eski Laptop", "aj_", "Cf-", "sahip@ornek.com"):
            self.assertNotIn(gizli, ham, gizli)
        self.assertEqual(self.merkez.yazmalar(), [], "salt okunur")

    async def test_ozet_masa_ayarlari_ops_env_den(self):
        self.ayar["MAESTRO_MASA_POSTA"] = "0"
        _, j = await self.ozet()
        self.assertEqual(j["masa"], {"baglanti": 0, "ajanlar": [], "posta": False, "slack_dinleyici": False})
        self.ayar["MAESTRO_MASA_POSTA"] = "1"
        _, j = await self.ozet()
        self.assertTrue(j["masa"]["posta"], "ops.env değişikliği yeniden başlatmadan geçerli")

    async def test_ozet_merkeze_her_istekte_gitmez(self):
        self.merkez.surum = {"var": True, "surum": "0.4.4", "sira": 7}
        _, j = await self.ozet()
        self.assertEqual((j["merkez"]["erisim"], j["ajan"]["toplam"]), (True, 2))
        self.assertEqual(len(self.merkez_okumalari()), 1)
        ilk = list(self.merkez.cagrilar)
        for _ in range(6):                                  # tarayıcı 5 sn'de bir sorar: panel eldeki durumla yanıtlar
            r, j = await self.ozet()
            self.assertEqual((r.status, j["ajan"]["toplam"]), (200, 2))
        self.assertEqual(self.merkez.cagrilar, ilk, "merkeze yeni istek gitmedi (durum olay akışıyla canlı tutulur)")
        # liste çok eskiyse (olay akışı sessiz kalmış olabilir) en çok AG_OZET_TTL sn'de bir tazelenir
        panel.AG["zaman"] = int(time.time()) - panel.AG_OZET_ESKI - 5
        await self.ozet()
        self.assertEqual(len(self.merkez_okumalari()), 1, "TTL dolmadan yeniden denenmez")
        panel.AG_OZET["deneme"] = time.monotonic() - panel.AG_OZET_TTL - 1
        await self.ozet()
        self.assertEqual(len(self.merkez_okumalari()), 2)
        self.assertGreater(panel.AG["zaman"], time.time() - 5)

    async def test_ozet_merkez_kapaliyken_sidebar_bozulmaz(self):
        yama = []
        gercek = panel.ag_yenile

        async def sayan():
            yama.append(1)
            return await gercek()
        panel.ag_yenile = sayan
        self.addCleanup(setattr, panel, "ag_yenile", gercek)
        iyi = panel.AG_MERKEZ
        panel.AG_MERKEZ = "http://127.0.0.1:%d" % bos_port()
        self.ayar["MAESTRO_MASA_POSTA"] = "1"
        self.masa_baglantisi(PC)
        for _ in range(4):
            r, j = await self.ozet()
            self.assertEqual(r.status, 200, "merkez kapalı olsa da uç 200 döner")
            self.assertEqual(j["merkez"], {"erisim": False, "surum": None, "neden": "merkez yanıt vermiyor"})
            self.assertEqual((j["yayinda"], j["ajan"]), (None, None))
            self.assertEqual(j["panel"], panel.PANEL_SURUM)
            self.assertEqual(j["masa"], {"baglanti": 1, "ajanlar": ["bilinmeyen"], "posta": True, "slack_dinleyici": False}, "merkeze bağlı olmayan alanlar durur")
        self.assertEqual(len(yama), 1, "başarısız denemeler de TTL ile sınırlı: merkez dövülmez")
        # merkez geri gelince TTL sonrası kendiliğinden toparlanır
        panel.AG_MERKEZ = iyi
        panel.AG_OZET["deneme"] = time.monotonic() - panel.AG_OZET_TTL - 1
        r, j = await self.ozet()
        self.assertEqual((j["merkez"]["erisim"], j["ajan"]["cevrimici"]), (True, 1))
        self.assertEqual(len(yama), 2)
        self.assertEqual(j["masa"]["ajanlar"], ["Ana PC"], "ad merkezden öğrenilince görünür")

    async def test_ozet_anahtar_yoksa_da_acik_ve_sakin(self):
        panel.AG_ANAHTAR = os.path.join(self.dizin, "yok")
        r, j = await self.ozet()
        self.assertEqual(r.status, 200)
        self.assertFalse(j["merkez"]["erisim"])
        self.assertIn("anahtarı okunamadı", j["merkez"]["neden"])
        self.assertNotIn(ANAHTAR, json.dumps(j))

    async def test_ozet_erisim_sinifi_ajan_uclariyla_ayni_ve_masaya_kapali(self):
        r, _ = await self.ozet(Origin="https://kotu.example")
        self.assertEqual(r.status, 403, "başka kaynak")
        for yontem in ("post", "put", "delete"):
            r = await getattr(self.c, yontem)("/api/ag/ozet", headers=self.tarayici())
            self.assertEqual(r.status, 405, yontem)
        r, _ = await self.ozet(**self.tarayici())                   # Access'li tarayıcı (tünel başlıklarıyla)
        self.assertEqual(r.status, 200)
        self.assertEqual(self.merkez.yazmalar(), [])
        for yontem, yol in (("GET", "/api/ag/ozet"), ("GET", "/api/ag/ozet/"), ("HEAD", "/api/ag/ozet")):
            self.assertFalse(masa.http_izinli(yontem, yol), "masa izin listesinde yok (varsayılan red): %s %s" % (yontem, yol))
        # masa sınıfı (anahtar + X-Maestro-Masa): işleyiciye ulaşmadan 404 (ayrıntı: test_panel_masa)
        eski = panel.yerel_anahtar
        panel.yerel_anahtar = lambda: ANAHTAR
        self.addCleanup(setattr, panel, "yerel_anahtar", eski)
        panel.AG_OZET["deneme"] = None
        okuma = len(self.merkez.cagrilar)
        r = await self.c.get("/api/ag/ozet", headers={"X-Maestro-Yerel": ANAHTAR, "X-Maestro-Masa": PC, "X-Maestro-Masa-Oturum": "1"})
        self.assertEqual(r.status, 404)
        self.assertEqual(await r.text(), "yok")
        self.assertEqual(len(self.merkez.cagrilar), okuma, "masa isteği merkeze hiçbir şey sormaz")

    async def test_ozet_statik_baglama(self):
        kok = os.path.join(BURA, "..", "pi", "panel", "static")
        with open(os.path.join(kok, "app.js"), encoding="utf-8") as f:
            app = f.read()
        self.assertIn("fetch('api/ag/ozet'", app)
        self.assertIn("dataset.masa === '1'", app)
        with open(os.path.join(kok, "ag.js"), encoding="utf-8") as f:
            self.assertIn("export { ajanOzeti, altyapiSatirlari };", f.read())
        r = await self.c.get("/app.js")
        self.assertEqual(r.status, 200)

    def test_altyapi_ozeti_node(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node yok; elle: node --test sunucu/posta/altyapi_ozet.test.mjs")
        p = __import__("subprocess").run([node, "--test", os.path.join(BURA, "altyapi_ozet.test.mjs")], capture_output=True, timeout=120)
        cikti = p.stdout.decode("utf-8", "replace") + p.stderr.decode("utf-8", "replace")
        self.assertEqual(p.returncode, 0, cikti)
        self.assertRegex(cikti, r"fail 0")

    def test_ajan_ayrintisi_node(self):
        # Ajanlar penceresinin ayrıntı görünümü (2026-12-01): yetenek grupları, izin özeti, yerel durum, zaman çizgisi.
        node = shutil.which("node")
        if not node:
            self.skipTest("node yok; elle: node --test sunucu/posta/ag_ayrinti.test.mjs")
        p = __import__("subprocess").run([node, "--test", os.path.join(BURA, "ag_ayrinti.test.mjs")], capture_output=True, timeout=120)
        cikti = p.stdout.decode("utf-8", "replace") + p.stderr.decode("utf-8", "replace")
        self.assertEqual(p.returncode, 0, cikti)
        self.assertRegex(cikti, r"fail 0")

    async def test_statik_ve_baglama(self):
        r = await self.c.get("/ag.js")
        self.assertEqual(r.status, 200)
        metin = await r.text()
        self.assertIn("maestro-ag", metin)
        self.assertIn("X-Maestro-Posta", metin)
        kok = os.path.join(BURA, "..", "pi", "panel", "static")
        with open(os.path.join(kok, "index.html"), encoding="utf-8") as f:
            self.assertIn('<script type="module" src="ag.js"></script>', f.read())
        with open(os.path.join(kok, "konsol.js"), encoding="utf-8") as f:
            self.assertIn("case 'ag_liste': case 'ag_olay':", f.read())

    async def test_marka_dosyalari_pwa_yolundan(self):
        # Marka (2026-12-01): hazır logolar static/marka/, yazı tipleri static/marka/yazi/; ikisi de /pwa/<ad> altından
        # (masa tünelinin izin listesinde, Access'te açık yol). Alt dizin ve gizli ad sunulmaz.
        for yol, tur in (("/pwa/ubden-monogram-on-dark.svg", "image/svg+xml"), ("/pwa/ubden-powered-lockup-on-dark.svg", "image/svg+xml"),
                         ("/pwa/sora-latin-v17.woff2", "font/woff2"), ("/pwa/inter-tr-v20.woff2", "font/woff2"), ("/pwa/ikon-192.png", "image/png")):
            r = await self.c.get(yol)
            self.assertEqual((r.status, r.headers.get("Content-Type")), (200, tur), yol)
            self.assertEqual(r.headers.get("X-Content-Type-Options"), "nosniff")
        for yol in ("/pwa/yazi", "/pwa/marka", "/pwa/..%2fpanel.py", "/pwa/panel.py", "/pwa/.gizli.svg", "/pwa/yok.woff2"):
            self.assertEqual((await self.c.get(yol)).status, 404, yol)
        self.assertTrue(masa.http_izinli("GET", "/pwa/sora-latin-v17.woff2"), "masa sayfası da marka dosyalarını alır")

    # ------------------------------------------------------------------ ajan ekle
    async def test_kod_uretimi_gunluge_ve_bellege_yazilmaz(self):
        r = await self.yaz("/api/ag/kod", {"ad": "  Ofis   PC "})
        j = await r.json()
        self.assertEqual(r.status, 200, j)
        self.assertEqual((j["tamam"], j["ad"], j["merkez"], j["indir"]), (True, "Ofis PC", "https://maestro.ornek.com/pwa/ajan", ""))
        self.assertEqual((j["s3"], j["surum_sayfasi"]), (False, "https://github.com/ubden/maestro/releases/latest"), "S3 kapalı: ajan elle indirilir")
        kod = j["kod"]
        self.assertEqual(self.merkez.kodlar, [kod])
        self.assertIn(("POST", "/yerel/kod", {"ad": "Ofis PC"}), self.merkez.cagrilar)
        self.assertIn("no-store", r.headers.get("Cache-Control", ""))
        self.assertTrue(j["gecerlilik"].endswith("Z"))
        # indirme kökü ayarı: yalnız güvenli https adresi kopyalanan komuta girer
        self.ayar["MAESTRO_AJAN_INDIR"] = "https://indir.ornek.com/maestro-ajan/"
        j2 = await (await self.yaz("/api/ag/kod", {})).json()
        self.assertEqual(j2["indir"], "https://indir.ornek.com/maestro-ajan")
        for kotu in ("http://indir.ornek.com/x", "https://x.ornek.com/$(id)", "https://x.ornek.com/a b", "https://x.ornek.com/\";rm"):
            self.ayar["MAESTRO_AJAN_INDIR"] = kotu
            self.assertEqual((await (await self.yaz("/api/ag/kod", {})).json())["indir"], "", kotu)
        kodlar = self.merkez.kodlar
        self.assertEqual(len(kodlar), 6)
        self.assertTrue(self.toplayici.kayitlar, "günlük toplayıcı çalışıyor olmalı (erişim günlükleri)")
        for k in kodlar:
            for kayit in self.toplayici.kayitlar:
                self.assertNotIn(k, kayit, "eşleştirme kodu günlüğe yazılmamalı")
            self.assertNotIn(k, json.dumps(panel.AG, default=str), "kod panel belleğinde tutulmaz")
            self.assertNotIn(k, json.dumps(self.ws.olaylar, ensure_ascii=False), "kod konsollara yayınlanmaz")
            self.assertNotIn(k, json.dumps(panel.OTURUM.gecmis, ensure_ascii=False))

    async def test_kod_yaniti_s3_kumesini_bildirir(self):
        """"Ajan ekle" penceresi komutu buna göre seçer. Küme açıkken yanıta yalnız `s3: true` eklenir; merkeze ek istek gitmez."""
        for kumeler, acik in (("ortak,slack,s3", True), (" S3 ", True), ("ortak,s3x", False), ("", False)):
            self.ayar["MAESTRO_KUMELER"] = kumeler
            n = len(self.merkez.cagrilar)
            j = await (await self.yaz("/api/ag/kod", {})).json()
            self.assertEqual(set(j), {"tamam", "kod", "gecerlilik", "ad", "merkez", "indir", "s3"} | (set() if acik else {"surum_sayfasi"}), kumeler)
            self.assertIs(j["s3"], acik, kumeler)
            self.assertEqual([c[:2] for c in self.merkez.cagrilar[n:]], [("POST", "/yerel/kod")])

    # ------------------------------------------------------------------ varsayılan, ad
    async def test_varsayilan_ve_yeniden_adlandirma(self):
        r = await self.yaz("/api/ag/varsayilan", {"ajan": PI})
        j = await r.json()
        self.assertEqual((r.status, j["tamam"], j["id"], j["ad"]), (200, True, PI, "Raspberry Pi"))
        self.assertEqual({a["id"]: a["varsayilan"] for a in j["ajanlar"]}, {PC: False, PI: True, ESKI: False})
        self.assertIn(("POST", "/yerel/varsayilan", {"ajan": PI}), self.merkez.cagrilar)
        self.assertTrue(any(a["varsayilan"] for o in self.olaylar("ag_liste") for a in o["ajanlar"] if a["id"] == PI), "değişen liste yayılır")
        n = len(self.merkez.cagrilar)
        for govde in ({"ajan": "Ana PC"}, {"ajan": ""}, {}, {"ajan": "aj_../../x"}):
            r = await self.yaz("/api/ag/varsayilan", govde)
            self.assertEqual(r.status, 400, govde)
        self.assertEqual(len(self.merkez.cagrilar), n, "ad ya da bozuk kimlik merkeze gitmez; yalnız aj_<12 hex>")

        r = await self.yaz("/api/ag/ad", {"ajan": PC, "ad": "  Çalışma \t PC "})
        j = await r.json()
        self.assertEqual((r.status, j["ad"]), (200, "Çalışma PC"))
        self.assertIn(("POST", "/yerel/ajan/%s/ad" % PC, {"ad": "Çalışma PC"}), self.merkez.cagrilar)
        r = await self.yaz("/api/ag/ad", {"ajan": PC, "ad": "raspberry pı"})
        j = await r.json()
        self.assertEqual((r.status, j["kod"], j["neden"]), (409, "ad_kullanimda", "bu ad başka bir ajanda kullanılıyor"))
        r = await self.yaz("/api/ag/ad", {"ajan": PC, "ad": "   "})
        self.assertEqual((r.status, (await r.json())["neden"]), (400, "ad boş olamaz"))
        r = await self.yaz("/api/ag/ad", {"ajan": "aj_ffffffffffff", "ad": "Kimse"})
        j = await r.json()
        self.assertEqual((r.status, j["kod"]), (404, "ajan_yok"))
        self.assertIn("bulunamadı", j["neden"])

    # ------------------------------------------------------------------ kimlik iptali
    async def test_iptal_ad_yazilarak_onaylanir(self):
        for yanlis in ("", "Raspberry", "Ana PC", "raspberry pi 2"):
            r = await self.yaz("/api/ag/iptal", {"ajan": PI, "onay": yanlis})
            j = await r.json()
            self.assertEqual((r.status, j["kod"]), (409, "onay_uyusmuyor"), yanlis)
            self.assertIn("Raspberry Pi", j["neden"])
        self.assertEqual([c for c in self.merkez.cagrilar if c[0] == "DELETE"], [], "onaysız iptal merkeze gitmez")
        r = await self.yaz("/api/ag/iptal", {"ajan": PI, "onay": "  RASPBERRY   PI "})     # büyük/küçük harf ve Türkçe I duyarsız
        j = await r.json()
        self.assertEqual((r.status, j["tamam"], j["ad"]), (200, True, "Raspberry Pi"), j)
        self.assertEqual([c[:2] for c in self.merkez.cagrilar if c[0] == "DELETE"], [("DELETE", "/yerel/ajan/" + PI)])
        self.assertEqual(next(a for a in j["ajanlar"] if a["id"] == PI)["durum"], "iptal")
        r = await self.yaz("/api/ag/iptal", {"ajan": PI, "onay": "Raspberry Pi"})
        self.assertEqual(r.status, 404, "iptal edilmiş ajan yeniden iptal edilemez")
        self.assertEqual(len([c for c in self.merkez.cagrilar if c[0] == "DELETE"]), 1)

    # ------------------------------------------------------------------ kaldır ve iptal et (2026-12-11)
    def kaldirmalar(self):
        return [c for c in self.merkez.cagrilar if c[1] == "/yerel/kendini-kaldir"]

    async def test_kaldir_onay_cevrimici_ve_yetenek_kapilari(self):
        r = await self.yaz("/api/ag/kaldir", {"ajan": PC, "onay": "Raspberry Pi"})
        j = await r.json()
        self.assertEqual((r.status, j["kod"]), (409, "onay_uyusmuyor"))
        r = await self.yaz("/api/ag/kaldir", {"ajan": PI, "onay": "Raspberry Pi"})          # çevrimdışı
        j = await r.json()
        self.assertEqual((r.status, j["kod"]), (409, "cevrimdisi"))
        self.assertIn("elle", j["neden"])
        r = await self.yaz("/api/ag/kaldir", {"ajan": PC, "onay": "ana pc"})                # çevrimiçi ama eski sürüm (yetenek yok)
        j = await r.json()
        self.assertEqual((r.status, j["kod"]), (409, "yetenek_yok"))
        self.assertEqual(self.kaldirmalar(), [], "kapılardan geçmeyen istek merkeze gitmez")
        self.assertEqual(self.merkez.bul(PC)["durum"], "etkin")
        self.assertEqual(self.merkez.bul(PI)["durum"], "etkin", "çevrimdışı ajan yalnız iptal edilmez (ayrı düğme)")

    async def test_kaldir_basarili_kimlik_iptal_ve_kod_panele_gelmez(self):
        self.merkez.bul(PC)["bilgi"]["yetenekler"].append("kendini_kaldir")
        r = await self.yaz("/api/ag/kaldir", {"ajan": PC, "onay": "  ANA   pc "})
        j = await r.json()
        self.assertEqual((r.status, j["tamam"], j["ad"], j["ayrildi"], j["iptal"]), (200, True, "Ana PC", True, True), j)
        self.assertEqual(self.kaldirmalar(), [("POST", "/yerel/kendini-kaldir", {"ajan": PC})], "panel yalnız kimliği gönderir")
        self.assertEqual(next(a for a in j["ajanlar"] if a["id"] == PC)["durum"], "iptal")
        self.assertNotIn("kod", j, "yanıtta kod alanı yok")
        r = await self.yaz("/api/ag/kaldir", {"ajan": PC, "onay": "Ana PC"})
        self.assertEqual(r.status, 404, "iptal edilmiş ajan yeniden kaldırılamaz")

    async def test_kaldir_merkez_hatalari_turkce(self):
        self.merkez.bul(PC)["bilgi"]["yetenekler"].append("kendini_kaldir")
        for (durum, hata), (bek_durum, parca) in {(409, "kod_reddedildi"): (409, "hiçbir şey silinmedi"), (409, "kaldirma_suruyor"): (409, "zaten sürüyor"),
                                                  (409, "desteklenmiyor"): (409, "elle"), (409, "baslatilamadi"): (502, "başlatamadı"),
                                                  (504, "zaman_asimi"): (504, "zamanında"), (409, "baglanti_koptu"): (502, "bilinmiyor"),
                                                  (409, "cevrimdisi"): (409, "çevrimdışı")}.items():
            self.merkez.kaldir_hata = (durum, hata)
            r = await self.yaz("/api/ag/kaldir", {"ajan": PC, "onay": "Ana PC"})
            j = await r.json()
            self.assertEqual((r.status, j["kod"]), (bek_durum, hata), hata)
            self.assertIn(parca, j["neden"], hata)
        self.assertEqual(self.merkez.bul(PC)["durum"], "etkin")

    async def test_kaldirildi_olayi_yayilir(self):
        await panel.ag_olay_isle("kaldirildi", json.dumps({"olay": "kaldirildi", "ajan": PC, "ad": "Ana PC", "neden": "ayrildi", "kod_sizinti": "X"}))
        o = self.olaylar("ag_olay")
        self.assertEqual([(x["olay"], x["ajan"], x["neden"]) for x in o], [("kaldirildi", PC, "ayrildi")])
        self.assertNotIn("kod_sizinti", o[0], "bilinmeyen alan tarayıcıya geçmez")

    def test_ad_duzle_merkezle_ayni(self):
        for a, b in (("Raspberry PI", "raspberry pı"), ("RASPBERRY Pİ", "raspberry pi"), ("Çalışma  Şube", "calisma sube"), ("Ev\tPC", "ev pc")):
            self.assertEqual(panel.ad_duzle(a), panel.ad_duzle(b), (a, b))
        self.assertNotEqual(panel.ad_duzle("Ana PC"), panel.ad_duzle("Ana PC 2"))

    # ------------------------------------------------------------------ uyandırma
    async def test_uyandir_akisi_oldugu_gibi_aktarilir(self):
        r = await self.yaz("/api/ag/uyandir", {"ajan": PI})
        self.assertEqual(r.status, 200)
        self.assertTrue(r.headers["Content-Type"].startswith("application/x-ndjson"))
        satirlar = [json.loads(s) for s in (await r.text()).splitlines() if s.strip()]
        self.assertEqual(satirlar, self.merkez.uyandir_satirlari)
        self.assertIn(("POST", "/yerel/uyandir", {"hedef": PI}), self.merkez.cagrilar)
        # akış bitti satırı olmadan koparsa panel kendisi kapatır
        self.merkez.uyandir_yarim = True
        satirlar = [json.loads(s) for s in (await (await self.yaz("/api/ag/uyandir", {"ajan": PI})).text()).splitlines() if s.strip()]
        self.assertEqual(satirlar[:-1], self.merkez.uyandir_satirlari[:-1])
        self.assertEqual((satirlar[-1]["t"], satirlar[-1]["kod"], satirlar[-1]["hata"]), ("bitti", -1, "merkez_koptu"))
        # akış başlamadan gelen merkez hatası düz JSON ve Türkçe
        r = await self.yaz("/api/ag/uyandir", {"ajan": "aj_ffffffffffff"})
        j = await r.json()
        self.assertEqual((r.status, j["kod"]), (404, "ajan_yok"))

    # ------------------------------------------------------------------ merkez kapalı
    async def test_merkez_kapaliyken_acik_hata(self):
        panel.AG_MERKEZ = "http://127.0.0.1:%d" % bos_port()
        r = await self.c.get("/api/ag/ajanlar")
        j = await r.json()
        self.assertEqual((r.status, j["tamam"], j["erisim"], j["neden"]), (503, False, False, "merkez yanıt vermiyor"))
        self.assertEqual(self.olaylar("ag_liste")[-1]["erisim"], False, "tarayıcılara bildirilir")
        for yol, govde in YAZMA_UCLARI.items():
            r = await self.yaz(yol, govde)
            j = await r.json()
            self.assertEqual((r.status, j["neden"], j.get("erisim")), (503, "merkez yanıt vermiyor", False), yol)
        # anahtar dosyası yoksa da açık söylenir
        panel.AG_ANAHTAR = os.path.join(self.dizin, "yok")
        r = await self.c.get("/api/ag/ajanlar")
        j = await r.json()
        self.assertEqual(r.status, 503)
        self.assertIn("anahtarı okunamadı", j["neden"])
        # konsolun geri kalanı çalışır
        self.assertEqual((await self.c.get("/ag.js")).status, 200)

    async def test_yanlis_anahtar_ve_tunel_basliklari_iletilmez(self):
        r = await self.yaz("/api/ag/varsayilan", {"ajan": PI})
        self.assertEqual(r.status, 200, "tarayıcının Cf-Connecting-Ip / X-Forwarded-For başlıkları merkeze gitmemeli")
        with open(self.anahtar_yolu, "w", encoding="utf-8") as f:
            f.write("baska-anahtar")
        r = await self.c.get("/api/ag/ajanlar")
        j = await r.json()
        self.assertEqual((r.status, j["erisim"]), (502, False))
        self.assertIn("anahtarı reddetti", j["neden"])

    # ------------------------------------------------------------------ kapı
    async def test_yazma_uclari_kapisiz_reddedilir(self):
        durumlar = {
            "yerel anahtar taşıyan istek": {"X-Maestro-Yerel": "x"},
            "Origin yok": {"Origin": None},
            "başka kaynak": {"Origin": "https://kotu.example"},
            "çapraz site": {"Sec-Fetch-Site": "cross-site"},
            "özel başlık yok": {"X-Maestro-Posta": None},
            "Cf-Ray yok": {"Cf-Ray": None},
            "belirteç yok": {"Cf-Access-Jwt-Assertion": None},
            "süresi dolmuş": {"Cf-Access-Jwt-Assertion": jwt_uret(exp=1)},
            "başka kişi": {"Cf-Access-Jwt-Assertion": jwt_uret(email="baskasi@ornek.com")},
        }
        for yol, govde in YAZMA_UCLARI.items():
            for ad, baslik in durumlar.items():
                with self.subTest(yol=yol, durum=ad):
                    r = await self.yaz(yol, govde, **baslik)
                    self.assertEqual(r.status, 403)
            r = await self.c.post(yol, json=govde)                       # yerel süreç, başlıksız
            self.assertEqual(r.status, 403, yol)
        self.ayar.pop("MAESTRO_SAHIP_EPOSTA")
        r = await self.yaz("/api/ag/kod", {})
        self.assertEqual(r.status, 403)
        self.assertEqual(self.merkez.yazmalar(), [], "kapıdan geçmeyen hiçbir istek merkeze yazmaz")
        self.assertEqual(self.merkez.kodlar, [])

    # ------------------------------------------------------------------ olay akışı
    async def test_olay_akisi_yayilir_ve_yeniden_baglanir(self):
        panel.AG_MERKEZ, gercek = "http://127.0.0.1:%d" % bos_port(), panel.AG_MERKEZ      # önce merkez kapalı
        gorev = asyncio.ensure_future(panel.ag_dinle())
        self.addAsyncCleanup(self.durdur, gorev)
        await self.bekle(lambda: any(o["erisim"] is False for o in self.olaylar("ag_liste")))
        self.assertEqual(self.merkez.sse_sayisi, 0)
        panel.AG_MERKEZ = gercek                                                            # merkez açıldı
        await self.bekle(lambda: self.merkez.sse_sayisi == 1)
        await self.bekle(lambda: self.olaylar("ag_liste") and self.olaylar("ag_liste")[-1]["erisim"] is True)
        # ajan bağlandı: olay ag_olay olarak yayılır, liste tazelenir
        next(a for a in self.merkez.ajanlar if a["id"] == PI)["cevrimici"] = True
        self.merkez.olay_kuyrugu.put_nowait({"olay": "baglandi", "zaman": "2026-11-29T10:01:00Z", "ajan": PI, "ad": "Raspberry Pi"})
        await self.bekle(lambda: self.olaylar("ag_olay"))
        self.assertEqual(self.olaylar("ag_olay")[0], {"t": "ag_olay", "olay": "baglandi", "zaman": "2026-11-29T10:01:00Z", "ajan": PI, "ad": "Raspberry Pi"})
        await self.bekle(lambda: any(a["id"] == PI and a["cevrimici"] for a in self.olaylar("ag_liste")[-1]["ajanlar"]))
        # görev olayı yayılır ama listeyi tazelemez; bilinmeyen olay yok sayılır
        n = sum(1 for c in self.merkez.cagrilar if c[1] == "/yerel/ajanlar")
        self.merkez.olay_kuyrugu.put_nowait({"olay": "bilinmeyen_olay", "zaman": "2026-11-29T10:02:00Z"})
        self.merkez.olay_kuyrugu.put_nowait({"olay": "gorev_bitti", "zaman": "2026-11-29T10:02:00Z", "ajan": PC, "ad": "Ana PC", "gorev": "g_0123456789ab", "tur": "kabuk", "kod": 0})
        await self.bekle(lambda: len(self.olaylar("ag_olay")) == 2)
        self.assertEqual((self.olaylar("ag_olay")[1]["olay"], self.olaylar("ag_olay")[1]["kod"]), ("gorev_bitti", 0))
        self.assertEqual(sum(1 for c in self.merkez.cagrilar if c[1] == "/yerel/ajanlar"), n)
        # Aşama 3 olayları (merkez yollarsa): neden ve son görülme aktarılır, liste tazelenir (kilit durumu bilgi.kilitli)
        next(a for a in self.merkez.ajanlar if a["id"] == PC)["bilgi"]["kilitli"] = True
        self.merkez.olay_kuyrugu.put_nowait({"olay": "bilgi_degisti", "zaman": "2026-11-29T10:03:00Z", "ajan": PC, "ad": "Ana PC"})
        await self.bekle(lambda: any(a["id"] == PC and a["bilgi"].get("kilitli") for a in self.olaylar("ag_liste")[-1]["ajanlar"]))
        self.merkez.olay_kuyrugu.put_nowait({"olay": "ajan_beklenmedik_koptu", "zaman": "2026-11-29T10:04:00Z", "ajan": PC, "ad": "Ana PC",
                                             "neden": "nabiz_yok", "son_gorulme": "2026-11-29T10:03:30Z"})
        await self.bekle(lambda: len(self.olaylar("ag_olay")) == 4)
        o = self.olaylar("ag_olay")[3]
        self.assertEqual((o["olay"], o["neden"], o["son_gorulme"]), ("ajan_beklenmedik_koptu", "nabiz_yok", "2026-11-29T10:03:30Z"))
        # akış koparsa yeniden bağlanır
        self.merkez.olay_kuyrugu.put_nowait(None)
        await self.bekle(lambda: self.merkez.sse_sayisi == 2)
        self.assertFalse(gorev.done())
        self.assertFalse(any(o.get("t", "").startswith("ajan_") for o in self.ws.olaylar))
        self.assertTrue(all(o.get("t", "").startswith("ag_") for o in self.ws.olaylar))

    # ------------------------------------------------------------------ kısayollar (Aşama 9.2)
    def kisayolcu(self, **ek):
        a = next(a for a in self.merkez.ajanlar if a["id"] == PC)
        a["bilgi"]["yetenekler"] = list(YENI_YETENEK)
        a.update(ek)
        panel.AG_KISAYOL_SON["ajan"].clear()
        panel.AG_KISAYOL_SON["toplam"].clear()
        self.addCleanup(panel.AG_KISAYOL_SON["ajan"].clear)
        self.addCleanup(panel.AG_KISAYOL_SON["toplam"].clear)
        d = os.path.join(self.dizin, "ekran")
        eski = panel.AG_EKRAN_DIZIN
        panel.AG_EKRAN_DIZIN = d
        self.addCleanup(setattr, panel, "AG_EKRAN_DIZIN", eski)
        return d

    def gorev_cagrilari(self):
        return [c for c in self.merkez.cagrilar if c[1] in ("/yerel/gorev", "/yerel/ekran")]

    async def test_kisayol_gorevi_ve_sonuc_ozeti(self):
        self.kisayolcu()
        r = await self.yaz("/api/ag/kisayol", {"ajan": PC, "kisayol": "ses_ac"})
        j = await r.json()
        self.assertEqual((r.status, j["tamam"], j["kisayol"]), (200, True, "ses_ac"), j)
        self.assertEqual(j["sonuc"], {"ad": "ses_ac", "yontem": "api", "ses": {"seviye": 35, "sessiz": False}})
        metin = json.dumps(j, ensure_ascii=False)
        for gizli in ("Gizli Belge", "WINWORD", "gizli pano", "ic ayrinti"):
            self.assertNotIn(gizli, metin, "tarayıcıya yalnız küçük sonuç gider")
        c = self.gorev_cagrilari()
        self.assertEqual(len(c), 1)
        self.assertEqual(c[0][2], {"ajan": PC, "tur": "kisayol", "arg": {"ad": "ses_ac"}, "bekle": True, "kaynak": "konsol:sahip@ornek.com",
                                   "zaman_asimi_sn": panel.AG_KISAYOL_SURE})
        # her düğme adı tablodaki görev türüne gider (uygulama_degistir: yön sabit)
        beklenen = {"kilitle": ("kilitle", {}), "masaustu_goster": ("kisayol", {"ad": "masaustu_goster"}), "ekran_kapat": ("kisayol", {"ad": "ekran_kapat"}),
                    "uygulama_degistir": ("kisayol", {"ad": "uygulama_degistir", "yon": "sonraki"}), "medya_oynat_duraklat": ("kisayol", {"ad": "medya_oynat_duraklat"}),
                    "ses_kis": ("kisayol", {"ad": "ses_kis"}), "ses_sessiz": ("kisayol", {"ad": "ses_sessiz"})}
        for ad, (tur, arg) in beklenen.items():
            panel.AG_KISAYOL_SON["ajan"].clear()
            r = await self.yaz("/api/ag/kisayol", {"ajan": PC, "kisayol": ad})
            self.assertEqual(r.status, 200, ad)
            self.assertEqual((self.gorev_cagrilari()[-1][2]["tur"], self.gorev_cagrilari()[-1][2]["arg"]), (tur, arg), ad)
        self.assertEqual(set(beklenen) | {"ses_ac", "ekran_goruntusu"}, set(panel.AG_KISAYOL))

    async def test_kisayol_yalniz_tablodaki_adlar_ve_alan_kabul_edilmez(self):
        self.kisayolcu()
        n = len(self.merkez.cagrilar)
        for govde in ({"ajan": PC, "kisayol": "klavye"}, {"ajan": PC, "kisayol": "ses_ayarla"}, {"ajan": PC, "kisayol": "pano_oku"},
                      {"ajan": PC, "kisayol": "uygulama_ac"}, {"ajan": PC}, {"ajan": "Ana PC", "kisayol": "ses_ac"}, {"ajan": PC, "kisayol": ["ses_ac"]}):
            r = await self.yaz("/api/ag/kisayol", govde)
            self.assertEqual(r.status, 400, govde)
        self.assertEqual(len(self.merkez.cagrilar), n, "geçersiz istek merkeze gitmez")
        # tarayıcının eklediği alanlar (değer, metin, hedef) görev argümanına girmez
        r = await self.yaz("/api/ag/kisayol", {"ajan": PC, "kisayol": "uygulama_degistir", "yon": "onceki", "metin": "x", "hedef": "cmd.exe", "arg": {"ad": "uygulama_ac"}})
        self.assertEqual(r.status, 200)
        self.assertEqual(self.gorev_cagrilari()[-1][2]["arg"], {"ad": "uygulama_degistir", "yon": "sonraki"})

    async def test_kisayol_yetenek_ve_cevrimici_denetimi(self):
        r = await self.yaz("/api/ag/kisayol", {"ajan": PC, "kisayol": "ses_ac"})   # PC eski: kisayol bildirmiyor
        j = await r.json()
        self.assertEqual((r.status, j["kod"]), (409, "yetenek_yok"))
        r = await self.yaz("/api/ag/kisayol", {"ajan": PI, "kisayol": "kilitle"})  # çevrimdışı
        self.assertEqual(((await r.json())["kod"], r.status), ("cevrimdisi", 409))
        r = await self.yaz("/api/ag/kisayol", {"ajan": ESKI, "kisayol": "kilitle"})
        self.assertEqual(r.status, 404)
        r = await self.yaz("/api/ag/kisayol", {"ajan": "aj_ffffffffffff", "kisayol": "kilitle"})
        self.assertEqual(r.status, 404)
        self.kisayolcu()
        a = next(a for a in self.merkez.ajanlar if a["id"] == PC)
        a["bilgi"]["yetenekler"] = ["kabuk", "oturum", "kisayol"]                  # ekran yok
        await panel.ag_yenile()
        r = await self.yaz("/api/ag/kisayol", {"ajan": PC, "kisayol": "ekran_goruntusu"})
        self.assertEqual(((await r.json())["kod"], r.status), ("yetenek_yok", 409))
        self.assertEqual(self.gorev_cagrilari(), [], "yeteneği olmayan işe görev gönderilmez")
        # merkez de reddederse (yarış: liste eski) aynı Türkçe yanıt
        a["bilgi"]["yetenekler"] = list(YENI_YETENEK)
        await panel.ag_yenile()
        self.merkez.gorev_hata = (409, "yetenek_yok")
        r = await self.yaz("/api/ag/kisayol", {"ajan": PC, "kisayol": "ses_kis"})
        j = await r.json()
        self.assertEqual((r.status, j["kod"]), (409, "yetenek_yok"))
        self.assertIn("desteklemiyor", j["neden"])

    async def test_kisayol_ajan_hatasi_turkce(self):
        self.kisayolcu()
        for hata, durum, parca in (("oturum_kilitli", 409, "kilitli"), ("yukseltilmis_pencere", 409, "yönetici"), ("zaman_asimi", 504, "zamanında"),
                                   ("bilinmeyen_hata", 502, "bilinmeyen_hata")):
            panel.AG_KISAYOL_SON["ajan"].clear()
            self.merkez.gorev_bitti = {"t": "bitti", "gorev": "g_1", "kod": -1, "hata": hata}
            r = await self.yaz("/api/ag/kisayol", {"ajan": PC, "kisayol": "masaustu_goster"})
            j = await r.json()
            self.assertEqual((r.status, j["tamam"], j["kod"]), (durum, False, hata), hata)
            self.assertIn(parca, j["neden"])

    async def test_kisayol_siklik_siniri(self):
        self.kisayolcu()
        self.assertEqual((await self.yaz("/api/ag/kisayol", {"ajan": PC, "kisayol": "ses_ac"})).status, 200)
        r = await self.yaz("/api/ag/kisayol", {"ajan": PC, "kisayol": "ses_kis"})
        j = await r.json()
        self.assertEqual((r.status, j["kod"]), (429, "hiz_siniri"))
        self.assertIn("Retry-After", r.headers)
        self.assertEqual(len(self.gorev_cagrilari()), 1, "sınırı aşan istek merkeze gitmez")
        # ekran görüntüsü ayrı ve daha seyrek sayılır; toplam sınır dakikada AG_KISAYOL_DAKIKA
        panel.AG_KISAYOL_SON["ajan"].clear()
        panel.AG_KISAYOL_SON["toplam"].clear()
        self.assertIsNone(panel.ag_kisayol_sinir(PI, "ekran_goruntusu", simdi=1000.0))
        self.assertIsNone(panel.ag_kisayol_sinir(PI, "kilitle", simdi=1000.0))
        self.assertIsNotNone(panel.ag_kisayol_sinir(PI, "ekran_goruntusu", simdi=1000.0 + panel.AG_KISAYOL_EKRAN_ARALIK - 0.1))
        self.assertIsNone(panel.ag_kisayol_sinir(PI, "ekran_goruntusu", simdi=1000.0 + panel.AG_KISAYOL_EKRAN_ARALIK))
        panel.AG_KISAYOL_SON["ajan"].clear()
        panel.AG_KISAYOL_SON["toplam"].clear()
        for i in range(panel.AG_KISAYOL_DAKIKA):
            self.assertIsNone(panel.ag_kisayol_sinir("aj_%012x" % i, "ses_ac", simdi=2000.0 + i))
        self.assertIsNotNone(panel.ag_kisayol_sinir("aj_ffffffffffff", "ses_ac", simdi=2000.0 + panel.AG_KISAYOL_DAKIKA))
        self.assertIsNone(panel.ag_kisayol_sinir("aj_ffffffffffff", "ses_ac", simdi=2061.0))

    async def test_ekran_goruntusu_satir_ici_ve_panelde_kalmaz(self):
        d = self.kisayolcu()
        r = await self.yaz("/api/ag/kisayol", {"ajan": PC, "kisayol": "ekran_goruntusu"})
        j = await r.json()
        self.assertEqual((r.status, j["tamam"], j["tur"]), (200, True, "image/jpeg"), j)
        self.assertEqual(__import__("base64").b64decode(j["veri"]), self.merkez.ekran_veri)
        self.assertEqual(j["sonuc"]["monitor_sayisi"], 2)
        self.assertEqual((j["sonuc"]["genislik"], j["sonuc"]["yukseklik"], j["sonuc"]["bicim"]), (1920, 540, "jpeg"))
        self.assertNotIn("Gizli Belge", json.dumps(j, ensure_ascii=False), "ön plan penceresinin başlığı tarayıcıya gitmez")
        self.assertNotIn("yol", j["sonuc"])
        self.assertIn("private", r.headers.get("Cache-Control", ""))
        c = self.gorev_cagrilari()[-1]
        self.assertEqual(c[1], "/yerel/ekran")
        self.assertEqual(c[2]["arg"], panel.AG_EKRAN_ARG)
        self.assertEqual(c[2]["kaynak"], "konsol:sahip@ornek.com")
        self.assertTrue(c[2]["yol"].startswith(d + os.sep) and c[2]["yol"].endswith(os.sep))
        self.assertEqual(os.listdir(d), [], "görüntü ve geçici klasör silinir")
        self.assertNotIn(j["veri"][:40], json.dumps(self.ws.olaylar, ensure_ascii=False), "konsollara yayınlanmaz")
        for kayit in self.toplayici.kayitlar:
            self.assertNotIn(j["veri"][:40], kayit, "günlüğe piksel yazılmaz")
        # merkez başka yere yazdığını söylerse (bozuk yanıt) panel dosyayı okumaz
        panel.AG_KISAYOL_SON["ajan"].clear()
        self.merkez.gorev_bitti = {"t": "bitti", "gorev": "g_2", "kod": 0, "hata": "", "sonuc": {"yol": self.anahtar_yolu, "bicim": "jpeg"}}
        r = await self.yaz("/api/ag/kisayol", {"ajan": PC, "kisayol": "ekran_goruntusu"})
        j = await r.json()
        self.assertEqual((r.status, j["kod"]), (502, "dosya_yok"))
        self.assertNotIn(ANAHTAR, json.dumps(j))
        self.assertEqual(os.listdir(d), [])
        # ajan hata verirse de geçici klasör kalmaz
        panel.AG_KISAYOL_SON["ajan"].clear()
        self.merkez.gorev_bitti = {"t": "bitti", "gorev": "g_2", "kod": -1, "hata": "oturum_kilitli"}
        r = await self.yaz("/api/ag/kisayol", {"ajan": PC, "kisayol": "ekran_goruntusu"})
        self.assertEqual(r.status, 409)
        self.assertEqual(os.listdir(d), [])

    def test_kisayol_tablosu_node(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node yok; elle: node --test sunucu/posta/ag_kisayol.test.mjs")
        p = __import__("subprocess").run([node, "--test", os.path.join(BURA, "ag_kisayol.test.mjs")], capture_output=True, timeout=120)
        cikti = p.stdout.decode("utf-8", "replace") + p.stderr.decode("utf-8", "replace")
        self.assertEqual(p.returncode, 0, cikti)
        self.assertRegex(cikti, r"fail 0")

    async def test_kisayol_masa_sinifina_kapali(self):
        for yontem, yol in (("POST", "/api/ag/kisayol"), ("POST", "/api/ag/kisayol/"), ("GET", "/api/ag/kisayol")):
            self.assertFalse(masa.http_izinli(yontem, yol), yol)
        eski = panel.yerel_anahtar
        panel.yerel_anahtar = lambda: ANAHTAR
        self.addCleanup(setattr, panel, "yerel_anahtar", eski)
        self.kisayolcu()
        r = await self.c.post("/api/ag/kisayol", json={"ajan": PC, "kisayol": "ekran_goruntusu"},
                              headers={"X-Maestro-Yerel": ANAHTAR, "X-Maestro-Masa": PC, "X-Maestro-Masa-Oturum": "1"})
        self.assertEqual((r.status, await r.text()), (404, "yok"))
        self.assertEqual(self.gorev_cagrilari(), [])

    # ------------------------------------------------------------------ televizyon kumandası (Aşama 10.4)
    def tv_cagrilari(self):
        return [c for c in self.merkez.cagrilar if c[1] == "/yerel/tv"]

    def tv_sinir_sifirla(self):
        panel.AG_TV_SON["cihaz"].clear()
        panel.AG_TV_SON["toplam"].clear()

    async def test_tv_liste_yalniz_kumanda_alanlari(self):
        r = await self.c.get("/api/ag/tv")
        j = await r.json()
        self.assertEqual((r.status, j["tamam"], [c["id"] for c in j["cihazlar"]]), (200, True, [TV]), j)
        c = j["cihazlar"][0]
        self.assertEqual((c["ad"], c["model"], c["ulasilabilir"], c["son_ajan_ad"]), ("Salon TV", "Xiaomi AFTKA002", True, "Ana PC"))
        metin = json.dumps(j)
        self.assertNotIn("G070GIZLISERI", metin, "seri no tarayıcıya gitmez")
        self.assertNotIn("aa:bb:cc", metin, "MAC tarayıcıya gitmez")
        self.assertEqual(r.headers.get("Cache-Control"), "no-store")
        self.assertEqual((await self.c.get("/api/ag/tv", headers={"Origin": "https://kotu.example"})).status, 403)
        self.merkez.tvler.append({"id": "tv_../../x", "ad": "Bozuk"})                   # biçimsiz kimlik listelenmez
        self.assertEqual(len((await (await self.c.get("/api/ag/tv")).json())["cihazlar"]), 1)
        self.merkez.tv_eski = True
        j = await (await self.c.get("/api/ag/tv")).json()
        self.assertEqual((j["tamam"], j["cihazlar"], j.get("merkez_eski")), (True, [], True), "eski merkezde pencere bozulmaz")
        self.assertEqual(self.merkez.yazmalar(), [])

    async def test_tv_tus_gorevi_ve_kucuk_sonuc(self):
        r = await self.yaz("/api/ag/tv", {"cihaz": TV, "tus": "yukari"})
        j = await r.json()
        self.assertEqual((r.status, j["tamam"], j["tus"]), (200, True, "yukari"), j)
        metin = json.dumps(j, ensure_ascii=False)
        for gizli in ("G070GIZLISERI", "192.168.1.50", "aa:bb:cc", "ic ayrinti"):
            self.assertNotIn(gizli, metin, "tarayıcıya yalnız küçük sonuç gider")
        self.assertEqual(self.tv_cagrilari()[-1][2], {"islem": "tus", "cihaz": TV, "arg": {"tuslar": ["yukari"]}, "kaynak": "konsol:sahip@ornek.com",
                                                      "zaman_asimi_sn": panel.AG_TV_SURE})
        beklenen = {ad: ("tus", {"tuslar": [ad]}) for ad in ("asagi", "sol", "sag", "tamam", "geri", "ana_ekran", "oynat_duraklat", "ses_kis", "ses_ac")}
        beklenen.update({"uyut": ("uyut", {}), "uyandir": ("uyandir", {})})
        for ad, (islem, arg) in beklenen.items():
            self.tv_sinir_sifirla()
            r = await self.yaz("/api/ag/tv", {"cihaz": TV, "tus": ad})
            self.assertEqual(r.status, 200, ad)
            self.assertEqual((self.tv_cagrilari()[-1][2]["islem"], self.tv_cagrilari()[-1][2]["arg"]), (islem, arg), ad)
        self.assertEqual(set(beklenen) | {"yukari"}, set(panel.AG_TV))
        # Wake-on-LAN ve yeni adres bilgisi düğmeye döner (ayrıntısı değil)
        self.tv_sinir_sifirla()
        self.merkez.tv_bitti = {"t": "bitti", "gorev": "g_3", "kod": 0, "hata": "", "sonuc": {"wol": True, "cihaz": {"adres_degisti": True, "adres": "192.168.1.77"}}}
        j = await (await self.yaz("/api/ag/tv", {"cihaz": TV, "tus": "uyandir"})).json()
        self.assertEqual(j["sonuc"], {"tus": "uyandir", "wol": True, "adres_degisti": True})

    async def test_tv_yalniz_tablodaki_adlar_alan_kabul_edilmez(self):
        n = len(self.merkez.cagrilar)
        for govde in ({"cihaz": TV, "tus": "kur"}, {"cihaz": TV, "tus": "ac"}, {"cihaz": TV, "tus": "yaz"}, {"cihaz": TV, "tus": "baglanti"},
                      {"cihaz": TV, "tus": "ekran"}, {"cihaz": TV, "tus": "19"}, {"cihaz": TV}, {"cihaz": "Salon TV", "tus": "yukari"},
                      {"cihaz": "tv_../../x", "tus": "yukari"}, {"cihaz": PC, "tus": "yukari"}, {"cihaz": TV, "tus": ["yukari"]}):
            r = await self.yaz("/api/ag/tv", govde)
            self.assertEqual(r.status, 400, govde)
        self.assertEqual(len(self.merkez.cagrilar), n, "geçersiz istek merkeze gitmez")
        r = await self.yaz("/api/ag/tv", {"cihaz": TV, "tus": "tamam", "islem": "kur", "arg": {"islem": "kur", "apk_url": "https://x"}, "paket": "com.x",
                                          "metin": "parola", "yerel_yol": "/etc/passwd", "uzerinden": PI})
        self.assertEqual(r.status, 200)
        self.assertEqual(self.tv_cagrilari()[-1][2], {"islem": "tus", "cihaz": TV, "arg": {"tuslar": ["tamam"]}, "kaynak": "konsol:sahip@ornek.com",
                                                      "zaman_asimi_sn": panel.AG_TV_SURE})

    async def test_tv_hatalar_turkce_ve_siklik_siniri(self):
        for hata, durum, parca in (("cihaz_bulunamadi", 409, "bulunamadı"), ("eslesme_yok", 409, "tanımıyor"), ("onay_bekleniyor", 409, "izin"),
                                   ("zaman_asimi", 504, "zamanında"), ("bilinmeyen_hata", 502, "bilinmeyen_hata")):
            self.tv_sinir_sifirla()
            self.merkez.tv_bitti = {"t": "bitti", "gorev": "g_3", "kod": -1, "hata": hata}
            r = await self.yaz("/api/ag/tv", {"cihaz": TV, "tus": "geri"})
            j = await r.json()
            self.assertEqual((r.status, j["tamam"], j["kod"]), (durum, False, hata), hata)
            self.assertIn(parca, j["neden"])
        self.merkez.tv_bitti = None
        self.tv_sinir_sifirla()
        r = await self.yaz("/api/ag/tv", {"cihaz": "tv_ffffffffffff", "tus": "geri"})      # merkezde kayıtlı değil
        self.assertEqual(((await r.json())["kod"], r.status), ("tv_yok", 404))
        self.tv_sinir_sifirla()
        self.merkez.tv_hata = (409, "ortak_ag_yok")
        r = await self.yaz("/api/ag/tv", {"cihaz": TV, "tus": "geri"})
        self.assertEqual(((await r.json())["kod"], r.status), ("ortak_ag_yok", 409))
        self.merkez.tv_hata = None
        self.tv_sinir_sifirla()
        self.assertEqual((await self.yaz("/api/ag/tv", {"cihaz": TV, "tus": "yukari"})).status, 200)
        r = await self.yaz("/api/ag/tv", {"cihaz": TV, "tus": "asagi"})
        self.assertEqual(((await r.json())["kod"], r.status), ("hiz_siniri", 429))
        self.assertIn("Retry-After", r.headers)
        n = len(self.tv_cagrilari())
        self.assertIsNone(panel.ag_tv_sinir(TV, "uyut", simdi=1000.0), "uyut/uyandır ayrı sayılır")
        self.assertIsNotNone(panel.ag_tv_sinir(TV, "uyandir", simdi=1000.0 + panel.AG_TV_GUC_ARALIK - 0.1))
        self.assertEqual(len(self.tv_cagrilari()), n, "sınırı aşan istek merkeze gitmez")
        self.tv_sinir_sifirla()
        for i in range(panel.AG_TV_DAKIKA):
            self.assertIsNone(panel.ag_tv_sinir("tv_%012x" % i, "yukari", simdi=3000.0 + i * 0.01))
        self.assertIsNotNone(panel.ag_tv_sinir("tv_ffffffffffff", "yukari", simdi=3001.0))
        self.tv_sinir_sifirla()
        self.merkez.tv_eski = True
        r = await self.yaz("/api/ag/tv", {"cihaz": TV, "tus": "geri"})
        self.assertEqual(((await r.json())["kod"], r.status), ("merkez_eski", 502))

    async def test_tv_masa_sinifina_kapali(self):
        for yontem, yol in (("POST", "/api/ag/tv"), ("POST", "/api/ag/tv/"), ("GET", "/api/ag/tv"), ("HEAD", "/api/ag/tv")):
            self.assertFalse(masa.http_izinli(yontem, yol), yol)
        eski = panel.yerel_anahtar
        panel.yerel_anahtar = lambda: ANAHTAR
        self.addCleanup(setattr, panel, "yerel_anahtar", eski)
        n = len(self.merkez.cagrilar)
        for yontem in ("post", "get"):
            r = await getattr(self.c, yontem)("/api/ag/tv", json={"cihaz": TV, "tus": "uyut"},
                                              headers={"X-Maestro-Yerel": ANAHTAR, "X-Maestro-Masa": PC, "X-Maestro-Masa-Oturum": "1"})
            self.assertEqual((r.status, await r.text()), (404, "yok"), yontem)
        self.assertEqual(len(self.merkez.cagrilar), n, "masa isteği merkeze hiçbir şey sormaz")

    def test_tv_tablosu_node(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node yok; elle: node --test sunucu/posta/ag_tv.test.mjs")
        p = __import__("subprocess").run([node, "--test", os.path.join(BURA, "ag_tv.test.mjs")], capture_output=True, timeout=120)
        cikti = p.stdout.decode("utf-8", "replace") + p.stderr.decode("utf-8", "replace")
        self.assertEqual(p.returncode, 0, cikti)
        self.assertRegex(cikti, r"fail 0")

    # ------------------------------------------------------------------ televizyon ekle: tara → listele → adla ekle, kaydı sil
    def tv_yonetim_sifirla(self):
        panel.AG_TV_YONETIM_SON["tur"].clear()
        panel.AG_TV_YONETIM_SON["toplam"].clear()
        panel.AG_TV_YONETIM["suren"] = None

    def tv_islem_cagrilari(self, islem):
        return [c for c in self.merkez.cagrilar if c[1] == "/yerel/tv" and (c[2] or {}).get("islem") == islem]

    async def test_tv_bul_gruplar_ve_gizli_alan_yok(self):
        r = await self.yaz("/api/ag/tv/bul", {})
        j = await r.json()
        self.assertEqual((r.status, j["tamam"]), (200, True), j)
        self.assertEqual(r.headers.get("Cache-Control"), "no-store")
        self.assertEqual(self.tv_islem_cagrilari("bul")[-1][2], {"islem": "bul", "arg": {}, "kaynak": "konsol:sahip@ornek.com",
                                                                 "zaman_asimi_sn": panel.AG_TV_BUL_SURE}, "uzerinden yoksa bütün tv ajanları")
        self.assertEqual([(g["ajan"], g["ajan_ad"], g["aglar"]) for g in j["gruplar"]],
                         [(PC, "Ana PC", ["192.168.1.0/24"]), (PI, "Raspberry Pi", ["10.0.0.0/24"])])
        self.assertEqual(j["gruplar"][0]["bulunanlar"], [
            {"adres": "192.168.1.50", "port": 5555, "ag": "192.168.1.0/24", "ad": "Salon", "model": "Xiaomi AFTKA002", "adb": "yetkili",
             "kaynaklar": ["ssdp", "adb"], "kayitli": "Salon TV"},
            {"adres": "192.168.1.60", "port": 5555, "ag": "192.168.1.0/24", "ad": "Deniz’s Fire TV", "model": "Amazon AFTBR92D74", "adb": "eslesmemis",
             "kaynaklar": ["mdns", "adb"], "kayitli": ""},
            {"adres": "192.168.1.70", "port": 5556, "ag": "192.168.1.0/24", "ad": "Mutfak", "model": "", "adb": "bilinmiyor", "kaynaklar": ["ssdp"], "kayitli": ""}],
            "özel ağ dışı adres atılır, bilinmeyen ADB durumu ve kaynak süzülür")
        self.assertEqual(j["gruplar"][1]["bulunanlar"][0]["adb"], "tls")
        self.assertEqual(j["hatalar"], [{"ajan_ad": "Eski Laptop", "kod": "baglanti_koptu", "neden": "işlem sürerken ajanın bağlantısı koptu"}])
        self.assertEqual(j["not"], "kısa not")
        metin = json.dumps(j, ensure_ascii=False)
        for gizli in ("G070GIZLISERI", "TLSSERI", "aa:bb:cc", "8.8.8.8", "ic ayrinti", ESKI):
            self.assertNotIn(gizli, metin, "seri no, MAC, ajan çıktısı ve özel ağ dışı adres tarayıcıya gitmez")
        # ajan seçimi: yalnız aj_<12 hex>; tarayıcının eklediği süre, adres ya da arg merkeze gitmez
        self.tv_yonetim_sifirla()
        r = await self.yaz("/api/ag/tv/bul", {"uzerinden": PC, "arg": {"sure_ms": 10000, "islem": "kur"}, "adres": "192.168.1.1", "sure_ms": 1})
        self.assertEqual(r.status, 200)
        self.assertEqual(self.tv_islem_cagrilari("bul")[-1][2], {"islem": "bul", "arg": {}, "kaynak": "konsol:sahip@ornek.com",
                                                                 "zaman_asimi_sn": panel.AG_TV_BUL_SURE, "uzerinden": PC})
        n = len(self.merkez.cagrilar)
        for govde in ({"uzerinden": "Ana PC"}, {"uzerinden": "aj_../../x"}, {"uzerinden": 5}, {"uzerinden": [PC]}, {"uzerinden": TV}):
            self.tv_yonetim_sifirla()
            r = await self.yaz("/api/ag/tv/bul", govde)
            self.assertEqual((r.status, (await r.json())["neden"]), (400, "geçersiz ajan kimliği"), govde)
        self.assertEqual(len(self.merkez.cagrilar), n, "geçersiz istek merkeze gitmez")

    async def test_tv_bul_hatalari_turkce(self):
        # bütün ajanlar başarısız: merkez kod -1 ve ilk hatayla biter; ajan hataları da Türkçe döner
        self.merkez.tv_bitti = {"t": "bitti", "gorev": "g_4", "kod": -1, "hata": "cevrimdisi",
                                "sonuc": {"islem": "bul", "bulunanlar": [], "hatalar": [{"ajan": PC, "ajan_ad": "Ana PC", "hata": "cevrimdisi"}]}}
        r = await self.yaz("/api/ag/tv/bul", {})
        j = await r.json()
        self.assertEqual((r.status, j["kod"], j["neden"]), (409, "cevrimdisi", "ajan çevrimdışı; işlem yapılmadı"), j)
        self.assertEqual(j["hatalar"], [{"ajan_ad": "Ana PC", "kod": "cevrimdisi", "neden": "ajan çevrimdışı; işlem yapılmadı"}])
        self.merkez.tv_bitti = None
        for durum, kod, parca in ((409, "yetenek_yok", "televizyon yeteneği"), (404, "ajan_yok", "ajan bulunamadı"), (409, "cevrimdisi", "çevrimdışı")):
            self.tv_yonetim_sifirla()
            self.merkez.tv_hata = (durum, kod)                     # akış başlamadan (uzerinden çözülemedi, tv ajanı yok)
            r = await self.yaz("/api/ag/tv/bul", {"uzerinden": PC})
            j = await r.json()
            self.assertEqual((r.status, j["kod"]), (durum, kod), kod)
            self.assertIn(parca, j["neden"])
        self.merkez.tv_hata = None
        self.tv_yonetim_sifirla()
        self.merkez.tv_eski = True
        r = await self.yaz("/api/ag/tv/bul", {})
        self.assertEqual(((await r.json())["kod"], r.status), ("merkez_eski", 502))

    async def test_tv_ekle_sozlesme_ve_kucuk_yanit(self):
        r = await self.yaz("/api/ag/tv/ekle", {"adres": " 192.168.1.60 ", "ad": "  Yatak \t Odası TV ", "uzerinden": PC})
        j = await r.json()
        self.assertEqual((r.status, j["tamam"]), (200, True), j)
        self.assertEqual(self.tv_islem_cagrilari("ekle")[-1][2], {
            "islem": "ekle", "adres": "192.168.1.60", "ad": "Yatak Odası TV", "arg": {"onay_bekle_sn": panel.AG_TV_EKLE_ONAY},
            "kaynak": "konsol:sahip@ornek.com", "zaman_asimi_sn": panel.AG_TV_EKLE_SURE, "uzerinden": PC})
        self.assertEqual((panel.AG_TV_EKLE_ONAY, panel.AG_TV_EKLE_SURE), (45, 75), "protokol.TvVarsayilanOnay ve merkezin onay+30 varsayılanı")
        self.assertLess(panel.AG_TV_EKLE_SURE + 15, 100, "yanıt Cloudflare'in 100 sn sınırından önce döner")
        self.assertEqual(j["cihaz"]["ad"], "Yatak Odası TV")
        self.assertRegex(j["cihaz"]["id"], r"^tv_[0-9a-f]{12}$")
        self.assertEqual((j["cihaz"]["son_adres"], j["cihaz"]["model"], j["uzerinden_ad"], j["yenilendi"], j["ad_degisti"]),
                         ("192.168.1.60", "Amazon AFTBR92D74", "Ana PC", False, False))
        metin = json.dumps(j, ensure_ascii=False)
        for gizli in ("G070YENISERI", "aa:bb:cc", "AB:CD:EF", "ic ayrinti"):
            self.assertNotIn(gizli, metin, "başarıda seri no, MAC, parmak izi ve ajan çıktısı gitmez")
        self.assertIn(j["cihaz"]["id"], [c["id"] for c in (await (await self.c.get("/api/ag/tv")).json())["cihazlar"]], "liste yenilenince görünür")
        # port: 5555 yazılmaz, başka port korunur; uzerinden yoksa merkez adresin ağındaki ajanı seçer
        for adres, giden in (("192.168.1.61:5555", "192.168.1.61"), ("192.168.1.61:5556", "192.168.1.61:5556")):
            self.tv_yonetim_sifirla()
            self.assertEqual((await self.yaz("/api/ag/tv/ekle", {"adres": adres, "ad": "Oda"})).status, 200, adres)
            self.assertEqual(self.tv_islem_cagrilari("ekle")[-1][2]["adres"], giden)
            self.assertNotIn("uzerinden", self.tv_islem_cagrilari("ekle")[-1][2])
        # tarayıcının eklediği alanlar (bekleme, zaman aşımı, işlem, cihaz, yol) merkeze gitmez
        self.tv_yonetim_sifirla()
        r = await self.yaz("/api/ag/tv/ekle", {"adres": "192.168.1.62", "ad": "Oda 2", "arg": {"onay_bekle_sn": 120, "islem": "kur"}, "islem": "kur",
                                               "zaman_asimi_sn": 900, "cihaz": TV, "yerel_yol": "/etc/passwd", "kaynak": "sahte"})
        self.assertEqual(r.status, 200)
        c = self.tv_islem_cagrilari("ekle")[-1][2]
        self.assertEqual((sorted(c), c["arg"], c["zaman_asimi_sn"], c["kaynak"]),
                         (["ad", "adres", "arg", "islem", "kaynak", "zaman_asimi_sn"], {"onay_bekle_sn": 45}, 75, "konsol:sahip@ornek.com"))

    async def test_tv_ekle_zaten_kayitli_ve_ad_cakismasi(self):
        self.merkez.tv_ekle_seri = "G070GIZLISERI"                  # Salon TV'nin seri no'su: merkez kaydı günceller
        r = await self.yaz("/api/ag/tv/ekle", {"adres": "192.168.1.50", "ad": "Salon TV"})
        j = await r.json()
        self.assertEqual((r.status, j["cihaz"]["id"], j["yenilendi"], j["ad_degisti"]), (200, TV, True, False), j)
        self.assertEqual(len(self.merkez.tvler), 1, "yeni kayıt açılmadı")
        self.merkez.tv_ekle_seri = "G070YENISERI"                   # başka televizyon, aynı ad: merkez "Salon TV 2" der
        self.tv_yonetim_sifirla()
        j = await (await self.yaz("/api/ag/tv/ekle", {"adres": "192.168.1.60", "ad": "salon tv"})).json()
        self.assertEqual((j["cihaz"]["ad"], j["yenilendi"], j["ad_degisti"]), ("salon tv 2", False, True))
        # merkezin listesi okunamazsa (yarış ya da hata) yenilendi bilinmiyor: null
        self.tv_yonetim_sifirla()
        gercek = panel.ag_istek

        async def liste_yok(yontem, yol, *a, **k):
            if yontem == "GET" and yol == "/yerel/tv/cihazlar":
                raise panel.AgHatasi(502, "x", "ic_hata")
            return await gercek(yontem, yol, *a, **k)
        panel.ag_istek = liste_yok
        self.addCleanup(setattr, panel, "ag_istek", gercek)
        j = await (await self.yaz("/api/ag/tv/ekle", {"adres": "192.168.1.60", "ad": "Salon TV 3"})).json()
        self.assertEqual((j["tamam"], j["yenilendi"]), (True, None))

    async def test_tv_ekle_adres_ve_ad_dogrulamasi(self):
        for s, beklenen in (("192.168.1.50", "192.168.1.50"), ("10.0.0.1", "10.0.0.1"), ("172.16.0.1", "172.16.0.1"), ("172.31.255.254", "172.31.255.254"),
                            ("192.168.0.1:1", "192.168.0.1:1"), ("192.168.1.5:5555", "192.168.1.5"), ("192.168.1.5:65535", "192.168.1.5:65535"),
                            (" 10.1.2.3 ", "10.1.2.3"), ("192.168.1.5\n", "192.168.1.5")):
            self.assertEqual(panel.ag_tv_adres(s), beklenen, s)
        for s in ("8.8.8.8", "127.0.0.1", "169.254.1.1", "100.64.0.1", "0.0.0.0", "255.255.255.255", "192.169.1.1", "172.32.0.1", "172.15.0.1",
                  "10.0.0.256", "010.0.0.1", "192.168.001.5", "192.168.1.5:0", "192.168.1.5:65536", "192.168.1.5:05555", "tv.local", "192.168.1.5/24",
                  "[::1]:5555", "fd00::1", "192.168.1.5:5555:1", "192.168.1", "", " ", "192.168.1.5\n\x00", None, 5, ["192.168.1.5"], {"a": 1}):
            self.assertEqual(panel.ag_tv_adres(s), "", repr(s))
        for s, beklenen in (("Salon TV", "Salon TV"), ("  Çocuk \t Odası  ", "Çocuk Odası"), ("Deniz’s Fire TV", "Deniz’s Fire TV"), ("Deniz's Fire TV", "Deniz's Fire TV"),
                            ("TV #1 & Co. (üst kat)", "TV #1 & Co. (üst kat)"), ("Salon/Mutfak_2: TV-3!", "Salon/Mutfak_2: TV-3!"), ("a" * 64, "a" * 64), ("İĞÜŞÖÇ", "İĞÜŞÖÇ")):
            self.assertEqual(panel.ag_tv_ad(s), beklenen, s)
        for s in ("", "   ", "a" * 65, "Salon<TV>", "Salon\x00TV", "Salon\x07", "rm -rf $HOME", "TV;reboot", "`id`", 'a"b', "a\\b", "x|y", "a=b", "%00",
                  "{tv}", None, 5, ["Salon"]):
            self.assertIsNone(panel.ag_tv_ad(s), repr(s))
        n = len(self.merkez.cagrilar)
        for govde in ({"adres": "8.8.8.8", "ad": "x"}, {"adres": "192.168.1.60:99999", "ad": "x"}, {"ad": "x"}, {"adres": ["192.168.1.60"], "ad": "x"},
                      {"adres": "192.168.1.60"}, {"adres": "192.168.1.60", "ad": "<script>"}, {"adres": "192.168.1.60", "ad": "a" * 65},
                      {"adres": "192.168.1.60", "ad": "TV", "uzerinden": "Ana PC"}, {"adres": "192.168.1.60", "ad": "TV", "uzerinden": TV}):
            r = await self.yaz("/api/ag/tv/ekle", govde)
            j = await r.json()
            self.assertEqual((r.status, j["tamam"]), (400, False), govde)
        self.assertEqual(len(self.merkez.cagrilar), n, "geçersiz istek merkeze gitmez")
        r = await self.yaz("/api/ag/tv/ekle", {"adres": "8.8.8.8", "ad": "x"})
        self.assertIn("özel ağdaki IPv4", (await r.json())["neden"])
        r = await self.yaz("/api/ag/tv/ekle", {"adres": "192.168.1.60", "ad": ""})
        self.assertIn("1-64 karakter", (await r.json())["neden"])

    async def test_tv_ekle_onay_bekleniyor_ve_hatalar_turkce(self):
        iz = "AB:CD:EF:01:23:45:67:89:AB:CD:EF:01:23:45:67:89"
        self.merkez.tv_bitti = {"t": "bitti", "gorev": "g_5", "kod": -1, "hata": "onay_bekleniyor",
                                "sonuc": {"islem": "baglan", "parmak_izi": iz, "uzerinden": PC, "uzerinden_ad": "Ana PC"}}
        r = await self.yaz("/api/ag/tv/ekle", {"adres": "192.168.1.60", "ad": "Salon TV"})
        j = await r.json()
        self.assertEqual((r.status, j["tamam"], j["kod"], j["parmak_izi"], j["uzerinden_ad"]), (409, False, "onay_bekleniyor", iz, "Ana PC"), j)
        self.assertIn("her zaman izin ver", j["neden"])
        self.assertEqual(len(self.merkez.tvler), 1, "izin verilmeden kayıt açılmaz")
        self.merkez.tv_bitti["sonuc"]["parmak_izi"] = "<img src=x>"         # biçimsiz parmak izi tarayıcıya gitmez
        self.tv_yonetim_sifirla()
        j = await (await self.yaz("/api/ag/tv/ekle", {"adres": "192.168.1.60", "ad": "Salon TV"})).json()
        self.assertNotIn("parmak_izi", j)
        for hata, durum, parca in (("onay_reddedildi", 409, "izin vermedi"), ("tls_gerekli", 409, "TLS"), ("adb_kapali", 409, "ADB yanıt vermiyor"),
                                   ("ag_disi", 409, "yerel ağında değil"), ("mesgul", 409, "sürüyor"), ("eslesme_yok", 409, "tanımıyor"),
                                   ("gecersiz_arg", 400, "geçersiz"), ("zaman_asimi", 504, "zamanında"), ("iptal", 504, "kesildi"),
                                   ("baglanti_koptu", 502, "koptu"), ("ic_hata", 502, "iç hata"), ("bilinmeyen_hata", 502, "bilinmeyen_hata")):
            self.tv_yonetim_sifirla()
            self.merkez.tv_bitti = {"t": "bitti", "gorev": "g_5", "kod": -1, "hata": hata, "sonuc": {"islem": "baglan"}}
            r = await self.yaz("/api/ag/tv/ekle", {"adres": "192.168.1.60", "ad": "Salon TV"})
            j = await r.json()
            self.assertEqual((r.status, j["tamam"], j["kod"]), (durum, False, hata), hata)
            self.assertIn(parca, j["neden"], hata)
        self.merkez.tv_bitti = None
        for durum, kod, parca in ((409, "ortak_ag_yok", "bu adresin ağında"), (409, "cevrimdisi", "ajan çevrimdışı"),
                                  (404, "ajan_yok", "ajan bulunamadı"), (409, "yetenek_yok", "televizyon yeteneği"), (400, "gecersiz_istek", "geçersiz")):
            self.tv_yonetim_sifirla()
            self.merkez.tv_hata = (durum, kod)                     # akış başlamadan
            r = await self.yaz("/api/ag/tv/ekle", {"adres": "192.168.1.60", "ad": "Salon TV", "uzerinden": PC})
            j = await r.json()
            self.assertEqual((r.status, j["kod"]), (durum, kod), kod)
            self.assertIn(parca, j["neden"], kod)
        self.merkez.tv_hata = None
        self.tv_yonetim_sifirla()
        self.merkez.tv_bitti = {"t": "bitti", "gorev": "g_5", "kod": 0, "hata": "", "sonuc": {"islem": "baglan", "kayit": {"id": "../x"}}}
        r = await self.yaz("/api/ag/tv/ekle", {"adres": "192.168.1.60", "ad": "Salon TV"})
        self.assertEqual(((await r.json())["kod"], r.status), ("bozuk_yanit", 502))
        self.merkez.tv_bitti = None
        self.tv_yonetim_sifirla()
        self.merkez.tv_eski = True
        r = await self.yaz("/api/ag/tv/ekle", {"adres": "192.168.1.60", "ad": "Salon TV"})
        self.assertEqual(((await r.json())["kod"], r.status), ("merkez_eski", 502))

    def test_tv_ekle_hata_tablosu_protokolle_ayni(self):
        # Ekleme ve taramada ajanın/merkezin döndürebildiği Aşama 10 kodları panel tablosunda Türkçe karşılığıyla durur.
        with open(os.path.join(BURA, "..", "..", "protokol", "asama10.go"), encoding="utf-8") as f:
            go = f.read()
        kodlar = dict(__import__("re").findall(r'(Hata[A-Za-z]+)\s+= "([a-z_]+)"', go))
        for ad in ("HataOnayBekleniyor", "HataOnayReddedildi", "HataEslesmeYok", "HataAdbKapali", "HataTLSGerekli", "HataAgDisi", "HataTvYok", "HataTvKomut"):
            self.assertIn(kodlar[ad], panel.AG_TV_YONETIM_HATA, ad)
        for kod, (durum, neden) in panel.AG_TV_YONETIM_HATA.items():
            self.assertIn(durum, (400, 404, 409, 429, 502, 504), kod)
            self.assertTrue(neden and neden == neden.strip(), kod)

    async def test_tv_ekle_bekler_tek_is_ve_zaman_asimi(self):
        # Ekleme sürerken (televizyonda izin bekleniyor) ikinci ekleme ya da tarama merkeze gitmez: 409 suruyor.
        self.merkez.tv_kapi = asyncio.Event()                      # süreyle değil sınamayla biter: yüklü makinede de üç istek arada kalır
        ilk = asyncio.ensure_future(self.yaz("/api/ag/tv/ekle", {"adres": "192.168.1.60", "ad": "Salon 2"}))
        await self.bekle(lambda: self.tv_islem_cagrilari("ekle"))
        self.assertEqual(panel.AG_TV_YONETIM["suren"], "ekle")
        for yol, govde in (("/api/ag/tv/ekle", {"adres": "192.168.1.61", "ad": "Oda"}), ("/api/ag/tv/bul", {}), ("/api/ag/tv/sil", {"cihaz": TV})):
            r = await self.yaz(yol, govde)
            j = await r.json()
            self.assertEqual((r.status, j["kod"]), (409, "suruyor"), yol)
            self.assertIn("zaten sürüyor", j["neden"])
        self.assertEqual(len(self.tv_islem_cagrilari("ekle")), 1)
        self.assertEqual(self.tv_islem_cagrilari("bul"), [])
        self.merkez.tv_kapi.set()
        r = await ilk
        self.merkez.tv_kapi = None
        self.assertEqual((r.status, (await r.json())["tamam"]), (200, True))
        self.assertIsNone(panel.AG_TV_YONETIM["suren"], "iş bitince kilit kalkar")
        # merkez zamanında yanıt vermezse panel bekleme sınırında keser: 504 zaman_asimi, kilit kalkar
        self.tv_yonetim_sifirla()
        eski = panel.AG_TV_EKLE_SURE
        panel.AG_TV_EKLE_SURE = -14.8                              # bekleme sınırı AG_TV_EKLE_SURE + 15 = 0,2 sn
        self.addCleanup(setattr, panel, "AG_TV_EKLE_SURE", eski)
        self.merkez.tv_gecikme = 1.0
        r = await self.yaz("/api/ag/tv/ekle", {"adres": "192.168.1.62", "ad": "Oda 3"})
        j = await r.json()
        self.assertEqual((r.status, j["kod"]), (504, "zaman_asimi"), j)
        self.assertIn("sonuç bilinmiyor", j["neden"])
        self.assertIsNone(panel.AG_TV_YONETIM["suren"])
        # merkez yarıda kapanırsa (bitti satırı yok): merkez_koptu, kilit kalkar
        panel.AG_TV_EKLE_SURE = eski
        self.merkez.tv_gecikme = 0
        self.tv_yonetim_sifirla()
        gercek = panel.ag_akis_sonu

        async def kopuk(r):
            r.close()
            return {"t": "bitti", "kod": -1, "hata": "merkez_koptu"}
        panel.ag_akis_sonu = kopuk
        self.addCleanup(setattr, panel, "ag_akis_sonu", gercek)
        r = await self.yaz("/api/ag/tv/ekle", {"adres": "192.168.1.63", "ad": "Oda 4"})
        self.assertEqual(((await r.json())["kod"], r.status), ("merkez_koptu", 502))
        self.assertIsNone(panel.AG_TV_YONETIM["suren"])

    async def test_tv_yonetim_siklik_siniri(self):
        self.assertEqual((await self.yaz("/api/ag/tv/bul", {})).status, 200)
        r = await self.yaz("/api/ag/tv/bul", {})
        j = await r.json()
        self.assertEqual((r.status, j["kod"]), (429, "hiz_siniri"))
        self.assertIn("Retry-After", r.headers)
        self.assertEqual(len(self.tv_islem_cagrilari("bul")), 1, "sınırı aşan istek merkeze gitmez")
        self.assertEqual((await self.yaz("/api/ag/tv/ekle", {"adres": "192.168.1.60", "ad": "Oda"})).status, 200, "işlemler ayrı sayılır")
        self.assertEqual((await self.yaz("/api/ag/tv/ekle", {"adres": "192.168.1.61", "ad": "Oda 2"})).status, 429)
        self.tv_yonetim_sifirla()
        self.assertIsNone(panel.ag_tv_yonetim_sinir("bul", simdi=1000.0))
        self.assertIsNotNone(panel.ag_tv_yonetim_sinir("bul", simdi=1000.0 + panel.AG_TV_YONETIM_ARALIK["bul"] - 0.1))
        self.assertIsNone(panel.ag_tv_yonetim_sinir("bul", simdi=1000.0 + panel.AG_TV_YONETIM_ARALIK["bul"]))
        self.assertIsNone(panel.ag_tv_yonetim_sinir("sil", simdi=1000.0))
        self.tv_yonetim_sifirla()
        for i in range(panel.AG_TV_YONETIM_DAKIKA):                 # toplam: dakikada AG_TV_YONETIM_DAKIKA
            self.assertIsNone(panel.ag_tv_yonetim_sinir(("bul", "ekle", "sil")[i % 3], simdi=2000.0 + i * 3.4))
        self.assertIsNotNone(panel.ag_tv_yonetim_sinir("sil", simdi=2000.0 + 59))
        self.assertLessEqual(panel.AG_TV_YONETIM_DAKIKA, 12)
        self.assertGreaterEqual(min(panel.AG_TV_YONETIM_ARALIK.values()), 2.0)

    async def test_tv_sil_kopru(self):
        r = await self.yaz("/api/ag/tv/sil", {"cihaz": TV})
        j = await r.json()
        self.assertEqual((r.status, j), (200, {"tamam": True, "id": TV, "ad": "Salon TV"}))
        self.assertIn(("DELETE", "/yerel/tv/cihaz/" + TV, None), self.merkez.cagrilar)
        self.assertEqual(self.merkez.tvler, [])
        self.tv_yonetim_sifirla()
        r = await self.yaz("/api/ag/tv/sil", {"cihaz": TV})
        j = await r.json()
        self.assertEqual((r.status, j["kod"]), (404, "tv_yok"))
        self.assertIn("kayıtlı değil", j["neden"])
        n = len(self.merkez.cagrilar)
        for govde in ({"cihaz": "Salon TV"}, {"cihaz": "tv_../../x"}, {"cihaz": PC}, {}, {"cihaz": [TV]}, {"cihaz": "tv_0123456789AB"}):
            self.tv_yonetim_sifirla()
            r = await self.yaz("/api/ag/tv/sil", govde)
            self.assertEqual((r.status, (await r.json())["neden"]), (400, "geçersiz cihaz kimliği"), govde)
        self.assertEqual(len(self.merkez.cagrilar), n, "geçersiz istek merkeze gitmez")
        self.tv_yonetim_sifirla()
        self.merkez.tv_eski = True
        r = await self.yaz("/api/ag/tv/sil", {"cihaz": TV})
        self.assertEqual(((await r.json())["kod"], r.status), ("merkez_eski", 502))

    async def test_tv_ekle_masa_sinifina_kapali(self):
        for yontem, yol in (("POST", "/api/ag/tv/bul"), ("POST", "/api/ag/tv/ekle"), ("POST", "/api/ag/tv/sil"), ("POST", "/api/ag/tv/ekle/"),
                            ("GET", "/api/ag/tv/bul")):
            self.assertFalse(masa.http_izinli(yontem, yol), yol)
        eski = panel.yerel_anahtar
        panel.yerel_anahtar = lambda: ANAHTAR
        self.addCleanup(setattr, panel, "yerel_anahtar", eski)
        n = len(self.merkez.cagrilar)
        for yol, govde in (("/api/ag/tv/bul", {}), ("/api/ag/tv/ekle", {"adres": "192.168.1.60", "ad": "Salon TV"}), ("/api/ag/tv/sil", {"cihaz": TV})):
            r = await self.c.post(yol, json=govde, headers={"X-Maestro-Yerel": ANAHTAR, "X-Maestro-Masa": PC, "X-Maestro-Masa-Oturum": "1"})
            self.assertEqual((r.status, await r.text()), (404, "yok"), yol)
        self.assertEqual(len(self.merkez.cagrilar), n, "masa isteği merkeze hiçbir şey sormaz")
        self.assertIsNone(panel.AG_TV_YONETIM["suren"])

    async def test_tv_ekle_statik_baglama(self):
        with open(os.path.join(BURA, "..", "pi", "panel", "static", "ag.js"), encoding="utf-8") as f:
            ag = f.read()
        for yol in ("/api/ag/tv/bul", "/api/ag/tv/ekle", "/api/ag/tv/sil"):
            self.assertIn("tvPost('%s'" % yol, ag, yol)
        self.assertIn("dugmeYap('Televizyon ekle')", ag)
        self.assertIn("her zaman izin ver", ag)
        self.assertEqual((await self.c.get("/ag.js")).status, 200)

    async def durdur(self, gorev):
        gorev.cancel()
        try:
            await gorev
        except asyncio.CancelledError:
            pass


if __name__ == "__main__":
    unittest.main(verbosity=2)
