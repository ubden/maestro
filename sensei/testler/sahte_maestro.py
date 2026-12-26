"""Sınama yardımcıları: sahte Maestro ajanı (yerel masa bileti soketi) ve sahte masa tüneli + panel (aiohttp).

Sözleşmeler Maestro deposundan: ajan/masayerel/BENIOKU.md (soket), sunucu/pi/panel/panel.py ws_masa ve
masa.py olay_suz (WebSocket). Gerçek ajan/merkez/panel kodu değil; yalnız istemcinin gördüğü davranış.
"""

import asyncio
import base64
import json
import os
import secrets

from aiohttp import WSMsgType, web

AJAN_ID = "aj_0123456789ab"


def yeni_bilet():
    return "m1." + secrets.token_hex(8) + "." + base64.urlsafe_b64encode(secrets.token_bytes(32)).decode().rstrip("=")


class SahteAjan:
    """Yerel masa bileti soketi. Bağlantı kapanınca o bağlantının biletleri iptal edilir (iptal_dinleyici)."""

    def __init__(self, klasor, sure_sn=600):
        self.yol = os.path.join(klasor, "masa.sock")
        self.tunel = "http://127.0.0.1:1/pwa/ajan/masa"
        self.sure_sn = sure_sn
        self.istekler = []          # (bağlantı no, istek)
        self.gecerli = {}           # bilet -> bağlantı no
        self.bagli = True
        self.hata = None            # bilet isteklerine bu hata kodu döner
        self.ilk_satir = None       # bağlanınca bu satır yazılır ve bağlantı kapanır (yetkisiz, mesgul)
        self.yanit_degistir = None  # callable(yanit) -> yanit (bozuk yanıt sınamaları)
        self.acilan = self.kapanan = 0
        self.iptal_dinleyici = None
        self._n = 0
        self.sunucu = None

    async def basla(self):
        self.sunucu = await asyncio.start_unix_server(self._baglanti, path=self.yol)
        return self

    async def dur(self):
        if self.sunucu is not None:
            self.sunucu.close()
            await self.sunucu.wait_closed()

    def bilet_istekleri(self):
        return [i for _, i in self.istekler if i.get("t") == "masa_bilet_iste"]

    async def _baglanti(self, r, w):
        self._n += 1
        self.acilan += 1
        no, benim = self._n, set()
        try:
            if self.ilk_satir is not None:
                w.write((json.dumps(self.ilk_satir) + "\n").encode())
                await w.drain()
                return
            while True:
                satir = await r.readline()
                if not satir:
                    break
                y = json.loads(satir)
                self.istekler.append((no, y))
                t = y.get("t")
                yanit = {"t": t, "istek": y.get("istek")}
                if t == "durum":
                    yanit.update(bagli=self.bagli, ajan_id=AJAN_ID, ad="SENSEI", tunel=self.tunel, oturum=1000,
                                 surum="sahte")
                elif t == "masa_bilet_iste":
                    if self.hata:
                        yanit.update(hata=self.hata, neden="sahte neden")
                    elif "yenile" in y and y["yenile"] not in self.gecerli:
                        yanit.update(hata="bilet_gecersiz", neden="geçersiz")
                    else:
                        b = yeni_bilet()
                        self.gecerli[b] = no
                        benim.add(b)
                        yanit.update(bilet=b, sure_sn=self.sure_sn, bitis="2026-12-01T12:10:00Z", tunel=self.tunel,
                                     ajan_id=AJAN_ID, ad="SENSEI", oturum=1000)
                elif t == "masa_bilet_iptal":
                    iptal = [b for b in benim if b in self.gecerli]
                    for b in iptal:
                        del self.gecerli[b]
                    if iptal and self.iptal_dinleyici:
                        await self.iptal_dinleyici(iptal)
                else:
                    yanit = {"t": "hata", "istek": y.get("istek"), "hata": "gecersiz_istek", "neden": "bilinmeyen tür"}
                if self.yanit_degistir is not None:
                    yanit = self.yanit_degistir(yanit)
                w.write(yanit if isinstance(yanit, bytes) else (json.dumps(yanit) + "\n").encode())
                await w.drain()
        except (ConnectionError, ValueError):
            pass
        finally:
            self.kapanan += 1
            iptal = [b for b in benim if b in self.gecerli]
            for b in iptal:
                del self.gecerli[b]
            if iptal and self.iptal_dinleyici:
                await self.iptal_dinleyici(iptal)
            w.close()


def kullanici_yankisi(ileti):
    return {"t": "kullanici", "metin": ileti["metin"], "sesli": bool(ileti.get("sesli")), "masa": AJAN_ID}


def ses(veri=b"ID3sahte-mp3", sira=0, **ek):
    return {"t": "ses", "sira": sira, "boyut": len(veri), "veri": veri, **ek}


async def varsayilan_senaryo(masa, ws, kayit, j):
    """Panelin olağan turu: söz yankısı, düşünme, iki delta, bir ses, bitti."""
    if j.get("t") != "kullanici":
        return
    for o in (kullanici_yankisi(j), {"t": "dusunuyor"}, {"t": "delta", "metin": "Merhaba "},
              {"t": "delta", "metin": "dünya."}, ses(), {"t": "bitti", "ilk": 0.4, "sure": 1.0, "hata": False}):
        await masa.gonder(ws, o)


class SahteMasa:
    """Masa tüneli + panel: /pwa/ajan/masa/ws (WebSocket), /pwa/ajan/masa/api/stt-token (POST)."""

    def __init__(self, ajan):
        self.ajan = ajan
        self.el_sikismalar = []      # her el sıkışmanın başlıkları, sorgusu, gelen iletileri
        self.senaryo = varsayilan_senaryo
        self.ret_401 = 0
        self.mesgul = False
        self.mesgul_sirasi = None    # her bağlantı için sırayla mesgul değeri
        self.ilk_olaylar = []
        self.stt_cagri = 0
        ajan.iptal_dinleyici = self._iptal
        self._runner = None

    async def basla(self):
        app = web.Application()
        app.router.add_get("/pwa/ajan/masa/ws", self._ws)
        app.router.add_post("/pwa/ajan/masa/api/stt-token", self._stt)
        self._runner = web.AppRunner(app)
        await self._runner.setup()
        site = web.TCPSite(self._runner, "127.0.0.1", 0)
        await site.start()
        port = self._runner.addresses[0][1]
        self.tunel = f"http://127.0.0.1:{port}/pwa/ajan/masa"
        self.ajan.tunel = self.tunel
        return self

    async def dur(self):
        for k in self.el_sikismalar:
            ws = k.get("ws")
            if ws is not None and not ws.closed:
                await ws.close()
        if self._runner is not None:
            await self._runner.cleanup()

    def gelen(self, no=None):
        """Bütün (ya da no'lu) bağlantıların istemciden aldığı iletiler."""
        k = self.el_sikismalar if no is None else [self.el_sikismalar[no]]
        return [j for x in k for j in x["gelen"]]

    async def gonder(self, ws, o):
        if o.get("t") == "ses":
            await ws.send_str(json.dumps({k: v for k, v in o.items() if k != "veri"}))
            await ws.send_bytes(o["veri"])
        else:
            await ws.send_str(json.dumps(o, ensure_ascii=False))

    async def _iptal(self, biletler):
        for k in self.el_sikismalar:
            ws = k.get("ws")
            if k["bilet"] in biletler and ws is not None and not ws.closed:
                await ws.close(code=4011, message=b"oturum_ayrildi")

    async def _ws(self, req):
        bilet = req.headers.get("X-Maestro-Bilet")
        kayit = {"basliklar": dict(req.headers), "sorgu": req.query_string, "gelen": [], "bilet": bilet}
        self.el_sikismalar.append(kayit)
        if self.ret_401 > 0:
            self.ret_401 -= 1
            return web.json_response({"hata": "yetkisiz"}, status=401)
        if bilet not in self.ajan.gecerli:
            return web.json_response({"hata": "yetkisiz"}, status=401)
        ws = web.WebSocketResponse(max_msg_size=1 << 20)
        await ws.prepare(req)
        kayit["ws"] = ws
        mesgul = self.mesgul_sirasi.pop(0) if self.mesgul_sirasi else self.mesgul
        await ws.send_str(json.dumps({"t": "gecmis", "olaylar": [], "mesgul": mesgul}))
        await ws.send_str(json.dumps({"t": "oto", "acik": False, "kalan": 0}))
        await ws.send_str(json.dumps({"t": "masa_durum", "ajan": AJAN_ID, "oturum": 1000, "ad": "SENSEI"}))
        for o in self.ilk_olaylar:
            await self.gonder(ws, o)
        async for msg in ws:
            if msg.type == WSMsgType.TEXT:
                j = json.loads(msg.data)
                kayit["gelen"].append(j)
                await self.senaryo(self, ws, kayit, j)
        return ws

    async def _stt(self, req):
        self.stt_cagri += 1
        if req.headers.get("X-Maestro-Bilet") not in self.ajan.gecerli:
            return web.json_response({"hata": "yetkisiz"}, status=401)
        return web.json_response({"token": "sahte-stt-jetonu"})
