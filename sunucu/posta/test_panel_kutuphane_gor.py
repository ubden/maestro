# -*- coding: utf-8 -*-
"""Kütüphane görüntüleyicilerinin vekil uçları (panel.py; 2026-12-10): sahte bir Ubden Ortak 0.4.10 servisiyle (bu dosyadaki
`Sahte410`; yanıt biçimleri ortak/sunucu.py, belge.py, yukleme.py ve video.py ile aynı). Gerçek servis, depo ve Cloudflare yok.

Sınananlar: kartta `gorunum` / kısa önizleme / ikizler (servis adresleri tarayıcıya gitmez), görünüm süzgeci ve sayıları; video
akışında `Range` iletimi (206 + Content-Range, sondan aralık, 416, çoklu aralık iletilmez), kullanıldıkça uzayan bilet ve tavanı;
medya boyut sınırı; korumalı SVG'nin türünü koruması, korumasızın eke dönmesi; arşivden tek giriş (yol BİLETE bağlı, dizin dışına
çıkan / bozuk yollar servise hiç iletilmez, etkin içerik ek olarak iner); arşiv / site dökümü (kapı, temizlik, site adresi
doğrulaması, 0.4.9'da 404); render kuyruğu ve iptal; parçalı yükleme (kapı, `kaynak` kapıdan, parça özeti, sınır, bitirme,
iptal, 0.4.9 iletisi); /kt/ statik yolu (dizin dışına çıkış yok, önbellek); Maestro'nun oturumuna ve masaya kapalılık.

`Sahte410` ayrıca yerel geliştirme sunucusunda (örnek dosyalarla ekran görüntüsü) kullanılır: `python -m unittest` dışında yan etkisi yok.

Çalıştırma:  python -m unittest test_panel_kutuphane_gor -v   (sunucu/posta içinde)
"""
import hashlib
import io
import json
import os
import re
import sys
import time
import unittest
import zipfile
from urllib.parse import unquote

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

TOKEN = "kutuphane-gor-sinama-belirteci-0123456789abcdef"
K = "/api/ortak/kutuphane"
VIDEO, SES, SVG, ZIP, GLB, METIN, SITE = ("a_0000000000000011", "a_0000000000000022", "a_0000000000000033", "a_0000000000000044", "a_0000000000000055", "a_0000000000000066",
                                         "a_0000000000000077")
KONSOL = "https://maestro.ornek.com"
CSP_KAPALI = "default-src 'none'; style-src 'unsafe-inline'; img-src data:; base-uri 'none'; form-action 'none'; frame-ancestors %s; sandbox" % KONSOL
MP4 = b"\x00\x00\x00\x18ftypmp42" + bytes(range(256)) * 2000          # ~512 KB "video"
BELIRTEC = "a_0000000000000077.1.6953a0b0." + "A" * 43
AKIS = ("mp4", "kisa", "webm", "mov", "mp3", "wav", "ogg", "m4a", "flac", "glb", "stl", "ply", "obj", "3mf")


def zip_uret(dosyalar):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        for ad, veri in dosyalar.items():
            z.writestr(ad, veri)
    return b.getvalue()


def ornekler():
    """Artefakt kimliği → {kart alanları, dosyalar: {biçim: (bayt, içerik türü)}, zip?: {yol: bayt}}. Küçük, uydurma içerik."""
    site = {"index.html": b"<!doctype html><link rel=stylesheet href=stil.css><h1>Site</h1><script src=uyg.js></script>", "stil.css": b"h1{color:teal}",
            "uyg.js": b"document.title='calisti'", "alt/sayfa.html": b"<p>alt</p>"}
    arsiv = {"BENIOKU.md": b"# Belge\n\nmetin", "src/ana.py": b"print('merhaba')\n", "src/veri.json": b'{"a": 1}', "gorsel/logo.svg": b"<svg xmlns='http://www.w3.org/2000/svg'><script>alert(1)</script></svg>",
             "sayfa.html": b"<script>alert(1)</script>", "bos adli dosya (1).txt": b"x", "türkçe/ş.txt": b"y"}
    return {
        VIDEO: {"baslik": "Tanıtım videosu", "tur": "video-mp4", "gorunum": "video", "alt": "video", "sure": 15.0, "dosyalar": {"mp4": (MP4, "video/mp4"), "kisa": (MP4[:4000], "video/mp4"),
                                                                                                                      "vtt": (b"WEBVTT\n\n00:00.000 --> 00:02.000\nMerhaba\n", "text/vtt")}},
        SES: {"baslik": "Sesli not", "tur": "diger", "gorunum": "ses", "alt": "ses", "sure": 2.0, "dosyalar": {"wav": (b"RIFF" + b"\x00" * 4000, "audio/wav")}},
        SVG: {"baslik": "Logo çizimi", "tur": "gorsel", "gorunum": "gorsel", "alt": "vektor", "dosyalar": {"svg": (b"<svg xmlns='http://www.w3.org/2000/svg'><script>alert(1)</script></svg>", "image/svg+xml"),
                                                                                                         "svgt": (b"<svg xmlns='http://www.w3.org/2000/svg'><rect width='4' height='4'/></svg>", "image/svg+xml")}},
        ZIP: {"baslik": "Proje arşivi", "tur": "diger", "gorunum": "agac", "alt": "arsiv", "dosyalar": {"zip": (zip_uret(arsiv), "application/zip")}, "zip": arsiv},
        GLB: {"baslik": "Küp modeli", "tur": "diger", "gorunum": "model3d", "alt": "model-3d", "dosyalar": {"glb": (b"glTF\x02\x00\x00\x00" + b"\x00" * 300, "model/gltf-binary")}},
        METIN: {"baslik": "Dağıtım betiği", "tur": "diger", "gorunum": "metin", "alt": "kod", "dil_ipucu": "python", "dosyalar": {"txt": (b"def f():\n    return 1\n", "text/plain; charset=utf-8")}},
        SITE: {"baslik": "Mini site", "tur": "diger", "gorunum": "html", "alt": "site-zip", "dosyalar": {"zip": (zip_uret(site), "application/zip")}, "zip": site, "giris": "index.html"},
    }


def aralik_coz(baslik, boy):
    m = re.fullmatch(r"bytes=(\d{0,12})-(\d{0,12})", (baslik or "").strip())
    if not m or (not m.group(1) and not m.group(2)):
        return None
    if not m.group(1):
        n = int(m.group(2))
        return (max(0, boy - n), boy - 1) if n and boy else False
    ilk, son = int(m.group(1)), min(int(m.group(2)) if m.group(2) else boy - 1, boy - 1)
    return (ilk, son) if ilk < boy and ilk <= son else False


class Sahte410:
    """Ubden Ortak 0.4.10 konsol yüzeyinin taklidi: artefaktlar (görünümlü), Range'li içerik, arşiv dökümü / tek giriş, site, render, parçalı yükleme."""

    def __init__(self, art=None, onizleme=None):
        self.art = art if art is not None else ornekler()
        self.onizleme = onizleme or {}                 # kimlik → (bayt, tür)
        self.cagrilar, self.basliklar, self.kabul, self.eski = [], [], {TOKEN}, False   # eski=True: 0.4.9 gibi davran (yeni uçlar 404)
        self.yuklemeler, self.render = {}, {VIDEO: {"is": 7, "durum": "tamam", "durum_adi": "tamam", "hata": None, "gece": False}}
        self.durum, self.sayac, self.site_basliklar, self.belirtec = {}, 0, [], BELIRTEC

    def kart(self, aid):
        a = self.art[aid]
        asil = next(iter(a["dosyalar"]))
        d = {"id": aid, "baslik": a["baslik"], "tur": a["tur"], "tur_adi": a.get("alt", "dosya"), "gorunum": a.get("gorunum", "kart"), "alt": a.get("alt", ""), "bicim": asil,
             "mime": a["dosyalar"][asil][1].split(";")[0], "icerik_url": "/api/v1/konsol/artefakt/%s/icerik?surum=1&bicim=%s" % (aid, asil),
             "ikizler": {b: "/api/v1/konsol/artefakt/%s/icerik?surum=1&bicim=%s" % (aid, b) for b in a["dosyalar"] if b in ("svgt", "liste", "metin")},
             "dil_ipucu": a.get("dil_ipucu"), "olcum": a.get("olcum") or {}, "uyari": a.get("uyari"), "ozet": a.get("ozet", "%s | örnek" % a.get("alt", "dosya")),
             "ajan": {"key": a.get("ajan", "maestro"), "ad": a.get("ajan_ad", "Maestro"), "avatar_url": None}, "sirket": a.get("sirket"), "etiketler": a.get("etiketler", ["örnek"]), "gorev": None,
             "gorev_url": None, "cari": None, "surum": a.get("surum", 1), "guncelleme": a.get("guncelleme", "2026-12-10T10:00:00+03:00"), "boyut": len(a["dosyalar"][asil][0]), "sayfa": a.get("sayfa"),
             "bicimler": [b for b in a["dosyalar"] if b not in ("kisa", "svgt", "liste", "metin")], "durum": self.durum.get(aid, "yayinda"), "genel": False,
             "onizleme_url": "/api/v1/konsol/artefakt/%s/onizleme?surum=1" % aid if aid in self.onizleme else None,
             "baglanti": "artefakt:" + aid, "derin_baglanti": KONSOL + "/#kutuphane/" + aid, "sure": a.get("sure"),
             "kisa_url": "/api/v1/konsol/artefakt/%s/icerik?surum=1&bicim=kisa" % aid if "kisa" in a["dosyalar"] else None, "render": self.render.get(aid)}
        return d

    def dokum(self, aid):
        a = self.art[aid]
        g = [{"yol": y, "boyut": len(v), "sikisik": len(v), "sifreli": False} for y, v in sorted(a["zip"].items())]
        return {"bicim": "zip", "giris_sayisi": len(g), "toplam_boyut": sum(x["boyut"] for x in g), "atlanan": 0, "girisler": g}

    def uygulama(self):
        s = self

        def yanit(durum, j):
            return web.json_response(j, status=durum)

        def yok(aid=""):
            return yanit(404, {"tamam": False, "kod": 4, "metin": "hata: artefakt yok ya da sana kapalı: %s" % aid})

        @web.middleware
        async def kimlik(req, handler):
            if req.path.startswith("/genel/"):
                return await handler(req)
            s.basliklar.append({k: v for k, v in req.headers.items() if k in ("Authorization", "Range", "If-Range", "X-Sha256", "Content-Type")})
            ham = await req.read() if req.can_read_body else b""
            try:
                govde = json.loads(ham.decode("utf-8")) if ham and req.method == "POST" else None
            except ValueError:
                govde = None
            s.cagrilar.append((req.method, req.path_qs, govde if req.method == "POST" else len(ham)))
            if req.headers.get("Authorization", "")[7:] not in s.kabul:
                return yanit(401, {"hata": "kimlik"})
            req["govde"], req["ham"] = govde or {}, ham
            return await handler(req)

        async def liste(req):
            q = req.query
            kartlar = [s.kart(a) for a in s.art if s.durum.get(a, "yayinda") == ("arsiv" if q.get("durum") == "arsiv" else "yayinda")]
            sayilar = {}
            for k in kartlar:
                sayilar[k["gorunum"]] = sayilar.get(k["gorunum"], 0) + 1
            if q.get("gorunum"):
                kartlar = [k for k in kartlar if k["gorunum"] == q["gorunum"]]
            if q.get("q"):
                kartlar = [k for k in kartlar if q["q"].lower() in k["baslik"].lower()]
            j = {"kartlar": kartlar, "toplam": len(kartlar), "sayfa": 1, "sayfa_boyu": 24, "sayfa_sayisi": 1, "turler": {"diger": len(kartlar)}, "depo": "yerel"}
            if not s.eski:
                j["gorunumler"] = dict(sayilar, uydurma=3)
            return yanit(200, j)

        async def ayrinti(req):
            aid = req.match_info["id"]
            if aid not in s.art:
                return yok(aid)
            a, k = s.art[aid], s.kart(aid)
            d = lambda b, v: {"bicim": b, "ad": "dosya.%s" % b, "mime": v[1], "boyut": len(v[0]), "sha256": hashlib.sha256(v[0]).hexdigest(), "sayfa": None, "s3": False, "sure": a.get("sure"),   # noqa: E731
                              "genislik": None, "yukseklik": None, "icerik_url": "/api/v1/konsol/artefakt/%s/icerik?surum=1&bicim=%s" % (aid, b), "indir_url": "/x"}
            turev = ("kisa", "svgt", "liste", "metin")
            surumler = [] if a.get("surumsuz") else [{"surum": 1, "yazar": k["ajan"], "notu": "", "olusturma": k["guncelleme"], "ozet": k["ozet"],
                                                      "ikizler": [{"bicim": b, "recete": b, "recete_surumu": 1, "mime": v[1], "boyut": len(v[0]), "icerik_url": "/gizli"} for b, v in a["dosyalar"].items() if b in turev],
                                                      "dosyalar": [d(b, v) for b, v in a["dosyalar"].items() if b not in turev], "onizleme_url": k["onizleme_url"]}]
            return yanit(200, {"kart": k, "olusturma": k["guncelleme"], "bitis": None, "proje": None, "sablon": None, "dil": "tr", "notlar": [], "disa_aktarim": [x["bicim"] for x in (surumler[0]["dosyalar"] if surumler else [])],
                               "duzenlenebilir": False, "surumler": surumler})

        async def kart_(req):
            aid = req.match_info["id"]
            return yanit(200, {"kart": s.kart(aid)}) if aid in s.art else yok(aid)

        def sun(req, veri, mime, bicim, indir=False, ad="dosya"):
            b = {"X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store", "Cross-Origin-Resource-Policy": "same-site", "ETag": '"%s"' % hashlib.sha256(veri).hexdigest()[:32],
                 "Content-Disposition": '%s; filename="%s.%s"' % ("attachment" if indir or bicim in ("svg", "zip", "glb") else "inline", ad, bicim)}
            if bicim == "html":
                b["Content-Security-Policy"] = "default-src 'none'; script-src 'unsafe-inline'; frame-ancestors %s; sandbox allow-scripts" % KONSOL
            elif bicim in ("svg", "svgt", "txt", "md", "json", "csv", "metin", "liste"):
                b["Content-Security-Policy"] = CSP_KAPALI if not (bicim == "svg" and s.eski) else "frame-ancestors " + KONSOL
            else:
                b["Content-Security-Policy"] = "frame-ancestors " + KONSOL
            if bicim in AKIS:
                b["Accept-Ranges"] = "bytes"
                ar = aralik_coz(req.headers.get("Range"), len(veri))
                if ar is False:
                    return web.Response(status=416, headers=dict(b, **{"Content-Range": "bytes */%d" % len(veri)}))
                if ar:
                    return web.Response(body=veri[ar[0]:ar[1] + 1], status=206, headers=dict(b, **{"Content-Type": mime, "Content-Range": "bytes %d-%d/%d" % (ar[0], ar[1], len(veri))}))
            return web.Response(body=veri, headers=dict(b, **{"Content-Type": mime}))

        async def dosya(req):
            aid, ne, q = req.match_info["id"], req.match_info["ne"], req.query
            if aid not in s.art:
                return yok(aid)
            a = s.art[aid]
            if ne == "liste":
                if s.eski or "zip" not in a:
                    return yanit(404 if s.eski else 400, {"tamam": False, "kod": 4 if s.eski else 2, "metin": "hata: bilinmeyen uç" if s.eski else "hata: bu artefaktın dosya dökümü yok (arşiv ya da site değil)"})
                c = dict(s.dokum(aid), id=aid, surum=1, gorunum=a["gorunum"], alt=a["alt"], tek_giris_acilir=True, dosya_url="/api/v1/konsol/artefakt/%s/dosya/" % aid)
                c["not"] = None
                if a.get("giris"):
                    c["site"] = {"giris": a["giris"], "kok": "", "belirtec": s.belirtec, "yol": "/genel/site/%s/" % s.belirtec, "adres": a.get("site_adres"), "gecerlilik_sn": 1800}
                c["girisler"] = c["girisler"] + list(a.get("kotu_girisler", []))
                return yanit(200, c)
            if ne == "onizleme":
                if aid not in s.onizleme:
                    return yok(aid)
                v, tur = s.onizleme[aid]
                return web.Response(body=v, content_type=tur, headers={"ETag": '"oniz"', "Cache-Control": "private, max-age=86400, immutable", "Content-Disposition": "inline"})
            if ne not in ("icerik", "indir"):
                return yanit(404, {"tamam": False, "kod": 4, "metin": "hata: bilinmeyen uç"})
            bicim = q.get("bicim") or next(iter(a["dosyalar"]))
            if bicim == "liste" and "zip" in a:
                return yanit(200, s.dokum(aid))
            if bicim == "izgara" and "csv" in a["dosyalar"]:
                satirlar = [r.split(",") for r in a["dosyalar"]["csv"][0].decode("utf-8").strip().split("\n")]
                return yanit(200, {"bicim": "izgara", "id": aid, "surum": 1, "ad": a["baslik"], "sayfalar": [], "sutunlar": [{"ad": x} for x in satirlar[0]], "satirlar": satirlar[1:], "toplam": None,
                                   "satir_sayisi": len(satirlar) - 1})
            if bicim not in a["dosyalar"]:
                return yanit(404, {"tamam": False, "kod": 4, "metin": "hata: dosya yok"})
            veri, mime = a["dosyalar"][bicim]
            return sun(req, veri, mime, bicim, indir=ne == "indir")

        async def giris(req):
            aid, yol = req.match_info["id"], req.match_info["yol"]
            a = s.art.get(aid)
            if s.eski or not a or "zip" not in a:
                return yok(aid)
            if yol not in a["zip"]:
                return yanit(404, {"tamam": False, "kod": 4, "metin": "hata: arşivde böyle bir dosya yok"})
            uz = yol.rsplit(".", 1)[-1].lower()
            mime = {"html": "text/html; charset=utf-8", "js": "text/javascript; charset=utf-8", "css": "text/css; charset=utf-8", "svg": "image/svg+xml", "json": "application/json",
                    "md": "text/plain; charset=utf-8", "txt": "text/plain; charset=utf-8", "py": "application/octet-stream", "png": "image/png"}.get(uz, "application/octet-stream")
            etkin = mime.split(";")[0] in ("text/html", "image/svg+xml", "text/javascript", "application/wasm")
            indir = req.query.get("indir") in ("1", "true")
            return web.Response(body=a["zip"][yol], headers={"Content-Type": mime, "X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store", "Content-Security-Policy": CSP_KAPALI,
                                                           "Content-Disposition": '%s; filename="%s"' % ("attachment" if indir or etkin or mime == "application/octet-stream" else "inline",
                                                                                                        re.sub(r"[^A-Za-z0-9._-]", "_", yol.rsplit("/", 1)[-1]))})

        async def islem(req):
            aid, ne = req.match_info["id"], req.match_info["ne"]
            if aid not in s.art:
                return yok(aid)
            if ne in ("arsivle", "geri-al"):
                s.durum[aid] = "arsiv" if ne == "arsivle" else "yayinda"
                return yanit(200, {"id": aid, "durum": s.durum[aid]})
            if ne == "yorum":
                return yanit(200, {"id": aid, "not_sayisi": 1, "goreve_yazildi": False, "gorev": None})
            return yanit(404, {"tamam": False, "kod": 4, "metin": "hata: bilinmeyen işlem"})

        async def render(req):
            return yanit(200, {"olcum": {"sirada": 1, "isleniyor": 0, "tamam": 4, "hata": 0, "iptal": 0, "ort_render_sn": 21.5, "toplam_render_sn": 86, "tepe_bellek_mb": 900, "en_eski_bekleyen_sn": 12,
                                         "gece": False, "ses": {"saglayici": "x", "bugun_karakter": 0, "gunluk_sinir": 1}},
                               "isler": [{"is": r["is"], "id": a, "baslik": s.art[a]["baslik"], "tur": "video", "durum": r["durum"], "ajan": "maestro", "oncelik": 0, "gece": False, "deneme": 1,
                                          "sure_sn": 20.0, "hata": r.get("hata"), "surum": 1, "olcum": {"gizli": "x"}, "olusturma": "2026-12-10T10:00:00+03:00", "bitis": None} for a, r in s.render.items()]
                               + [{"is": 99, "id": "../bozuk", "baslik": "x", "durum": "sirada"}]})

        async def render_iptal(req):
            aid = req.match_info["id"]
            r = s.render.get(aid)
            if not r or r["durum"] not in ("sirada", "isleniyor"):
                return yanit(409, {"tamam": False, "kod": 6, "metin": "hata: iptal edilecek açık iş yok (son iş: tamam)"})
            r.update(durum="iptal", durum_adi="iptal")
            return yanit(200, {"id": aid, "durum": "iptal"})

        async def yukleme_ac(req):
            g = req["govde"]
            if s.eski:
                return web.Response(status=404, text="Not Found")
            s.sayac += 1
            yid = "y_%024x" % s.sayac
            n = -(-int(g["boyut"]) // (8 << 20))
            s.yuklemeler[yid] = {"g": g, "parcalar": {}, "n": n}
            return yanit(200, {"yukleme": yid, "parca_boyu": 8 << 20, "parca_sayisi": n, "azami": 200 << 20, "gecerlilik_sn": 86400})

        async def yukleme_parca(req):
            y = s.yuklemeler.get(req.match_info["y"])
            if not y:
                return yanit(404, {"tamam": False, "kod": 4, "metin": "hata: yükleme oturumu yok ya da süresi doldu"})
            if req.headers.get("X-Sha256") != hashlib.sha256(req["ham"]).hexdigest():
                return yanit(409, {"tamam": False, "kod": 5, "metin": "hata: parça özeti tutmuyor"})
            y["parcalar"][int(req.match_info["n"])] = req["ham"]
            return yanit(200, {"tamam": True, "parca": int(req.match_info["n"]), "boyut": len(req["ham"])})

        async def yukleme_bitir(req):
            y = s.yuklemeler.pop(req.match_info["y"], None)
            if not y:
                return yanit(404, {"tamam": False, "kod": 4, "metin": "hata: yükleme oturumu yok ya da süresi doldu"})
            if len(y["parcalar"]) != y["n"]:
                return yanit(400, {"tamam": False, "kod": 2, "metin": "hata: eksik parça: 1"})
            veri, ad = b"".join(y["parcalar"][i] for i in sorted(y["parcalar"])), str(y["g"].get("ad") or "dosya.bin")
            uz = ad.rsplit(".", 1)[-1].lower()
            gor, alt, mime = {"glb": ("model3d", "model-3d", "model/gltf-binary"), "zip": ("agac", "arsiv", "application/zip"), "svg": ("gorsel", "vektor", "image/svg+xml"),
                              "wav": ("ses", "ses", "audio/wav"), "mp4": ("video", "video", "video/mp4"), "png": ("gorsel", "gorsel", "image/png"), "txt": ("metin", "metin", "text/plain; charset=utf-8"),
                              "py": ("metin", "kod", "text/plain; charset=utf-8"), "stl": ("model3d", "model-3d", "model/stl")}.get(uz, ("kart", "diger", "application/octet-stream"))
            aid = "a_%016x" % (0xabc0000 + len(s.art))
            art = {"baslik": y["g"].get("baslik") or ad.rsplit(".", 1)[0], "tur": "gorsel" if gor == "gorsel" else "diger", "gorunum": gor, "alt": alt, "etiketler": y["g"].get("etiketler") or [],
                   "dosyalar": {uz if gor != "metin" else "txt": (veri, mime)}, "guncelleme": time.strftime("%Y-%m-%dT%H:%M:%S+03:00")}
            if uz == "zip":
                try:
                    with zipfile.ZipFile(io.BytesIO(veri)) as z:
                        art["zip"] = {i.filename: z.read(i) for i in z.infolist() if not i.is_dir()}
                    if "index.html" in art["zip"]:
                        art.update(gorunum="html", alt="site-zip", giris="index.html")
                except zipfile.BadZipFile:
                    art.update(gorunum="kart")
            if uz == "svg":
                art["dosyalar"]["svgt"] = (re.sub(rb"<script.*?</script>", b"", veri, flags=re.S), mime)
            s.art[aid] = art
            return yanit(200, {"id": aid, "baglanti": "artefakt:" + aid, "surum": 1, "tur": art["tur"], "gorunum": art["gorunum"], "alt": art["alt"], "baslik": art["baslik"], "dosya": ad, "boyut": len(veri),
                               "sha256": hashlib.sha256(veri).hexdigest(), "bicim": uz, "olcum": {}, "uyari": None, "metin": "yüklendi"})

        async def yukleme_iptal(req):
            return yanit(200, {"tamam": True}) if s.yuklemeler.pop(req.match_info["y"], None) else yanit(404, {"tamam": False, "kod": 4, "metin": "hata: yükleme oturumu yok ya da süresi doldu"})

        async def genel_site(req):
            a, yol = s.art.get(SITE if req.match_info["b"] == BELIRTEC else req.match_info["b"].split(".")[0]), req.match_info["yol"] or "index.html"
            s.site_basliklar.append({k: v for k, v in req.headers.items() if k not in ("Authorization",)})
            if not a or yol not in a.get("zip", {}):
                return web.Response(status=404, text="")
            mime = {"html": "text/html; charset=utf-8", "js": "text/javascript; charset=utf-8", "css": "text/css; charset=utf-8", "png": "image/png", "svg": "image/svg+xml"}.get(yol.rsplit(".", 1)[-1], "application/octet-stream")
            return web.Response(body=a["zip"][yol], headers={"Content-Type": mime, "X-Content-Type-Options": "nosniff", "Access-Control-Allow-Origin": "*", "Content-Security-Policy":
                                ("default-src 'none'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; connect-src 'self'; frame-ancestors %s; sandbox allow-scripts allow-pointer-lock"
                                 if not getattr(s, "site_korumasiz", False) else "default-src 'self'; frame-ancestors %s") % (s.cerceve if hasattr(s, "cerceve") else KONSOL)})

        app = web.Application(middlewares=[kimlik], client_max_size=16 << 20)
        r = app.router
        r.add_get("/api/v1/konsol/artefakt", liste)
        r.add_get("/api/v1/konsol/render", render)
        r.add_post("/api/v1/konsol/render/{id}/iptal", render_iptal)
        r.add_get("/api/v1/konsol/artefakt/{id}", ayrinti)
        r.add_get("/api/v1/konsol/artefakt/{id}/kart", kart_)
        r.add_get("/api/v1/konsol/artefakt/{id}/dosya/{yol:.+}", giris)
        r.add_get("/api/v1/konsol/artefakt/{id}/{ne}", dosya)
        r.add_post("/api/v1/konsol/artefakt/{id}/{ne}", islem)
        r.add_post("/api/v1/yukleme", yukleme_ac)
        r.add_put("/api/v1/yukleme/{y}/parca/{n}", yukleme_parca)
        r.add_post("/api/v1/yukleme/{y}/bitir", yukleme_bitir)
        r.add_delete("/api/v1/yukleme/{y}", yukleme_iptal)
        r.add_get("/genel/site/{b}/{yol:.*}", genel_site)
        return app


class KutuphaneGorSinamalari(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.kut = Sahte410()
        self.ks = TestServer(self.kut.uygulama())
        await self.ks.start_server()
        self.addAsyncCleanup(self.ks.close)
        self.ayar = {"MAESTRO_CF_TAKIM": TAKIM, "MAESTRO_CF_AUD": AUD, "MAESTRO_SAHIP_EPOSTA": "sahip@ornek.com"}
        anahtarlar = cf_erisim.anahtarlar_coz(jwks())

        def yama(ad, deger):
            eski = getattr(panel, ad)
            setattr(panel, ad, deger)
            self.addCleanup(setattr, panel, ad, eski)

        async def cf_anahtarlar(takim, yenile=False):
            return anahtarlar

        async def ortak_token(yenile=False):
            return TOKEN

        yama("ORTAK_KOK", str(self.ks.make_url("/")).rstrip("/"))
        yama("ortak_token", ortak_token)
        yama("ops_env", lambda: dict(self.ayar))
        yama("cf_anahtarlar", cf_anahtarlar)
        for b in (panel.KUT_BILET, panel.KUT_KART):
            b.clear()
            self.addCleanup(b.clear)
        panel.KUT_ISLER.update(an=0.0, isler=None, hata=None)       # içe alma işleri belleği (v5: arşiv + koleksiyon tek kart) sınamalar arasında taşınmasın
        self.addCleanup(panel.KUT_ISLER.update, an=0.0, isler=None, hata=None)
        panel.OTURUM.http = aiohttp.ClientSession()
        self.addAsyncCleanup(self.oturum_kapat)
        app = panel.uygulama()
        app.on_startup.remove(panel.basla)
        app.on_cleanup.remove(panel.bitir)
        self.c = TestClient(TestServer(app))
        await self.c.start_server()
        self.addAsyncCleanup(self.c.close)
        self.kaynak = "http://" + str(self.c.make_url("/")).split("://", 1)[1].rstrip("/")

    async def oturum_kapat(self):
        await panel.OTURUM.http.close()
        panel.OTURUM.http = None

    def tarayici(self, **degisen):
        h = {"Origin": self.kaynak, "X-Maestro-Posta": "1", "Cf-Ray": "8e1f2a3b4c5d6e7f-IST", "Sec-Fetch-Site": "same-origin",
             "Cf-Connecting-Ip": "203.0.113.9", "X-Forwarded-For": "203.0.113.9", "Cf-Access-Jwt-Assertion": jwt_uret(email="sahip@ornek.com")}
        h.update(degisen)
        return {k: v for k, v in h.items() if v is not None}

    async def yaz(self, yol, govde, **baslik):
        return await self.c.post(yol, json=govde, headers=self.tarayici(**baslik))

    async def bilet(self, aid, **govde):
        r = await self.yaz("%s/%s/bilet" % (K, aid), dict({"amac": "icerik"}, **govde))
        j = await r.json()
        self.assertEqual((r.status, j.get("tamam")), (200, True), j)
        return j

    def servise_giden(self, parca):
        return [c for c in self.kut.cagrilar if parca in c[1]]

    # ------------------------------------------------------------------ kart ve liste
    async def test_kartta_gorunum_ve_servis_adresleri_gitmez(self):
        self.kut.art[GLB]["gorunum"] = "uydurma-gorunum"
        r = await self.c.get(K)
        j, ham = await r.json(), await r.text()
        k = {x["id"]: x for x in j["kartlar"]}
        self.assertEqual((k[VIDEO]["gorunum"], k[VIDEO]["kisa"], k[VIDEO]["sure"], k[SES]["kisa"]), ("video", True, 15.0, False))
        self.assertEqual((k[SVG]["ikizler"], k[METIN]["dil_ipucu"], k[ZIP]["alt"]), (["svgt"], "python", "arsiv"))
        self.assertNotIn("gorunum", k[GLB], "bilinmeyen görünüm tarayıcıya gitmez (sayfa türden türetir)")
        for iz in ("/api/v1/", "icerik_url", "kisa_url", "indir_url"):
            self.assertNotIn(iz, ham, "servisin dosya adresleri tarayıcıya verilmez: " + iz)
        self.assertEqual(j["gorunumler"].get("video"), 1)
        self.assertNotIn("uydurma", j["gorunumler"])
        a = await (await self.c.get("%s/%s" % (K, SVG))).json()
        self.assertEqual(a["surumler"][0]["ikizler"], [{"bicim": "svgt", "recete": "svgt", "mime": "image/svg+xml", "boyut": len(self.kut.art[SVG]["dosyalar"]["svgt"][0])}])
        self.assertNotIn("/gizli", json.dumps(a))

    async def test_gorunum_suzgeci_ve_eski_serviste_sayi_yok(self):
        son_liste = lambda: [c[1] for c in self.kut.cagrilar if c[1].startswith("/api/v1/konsol/artefakt")][-1]   # noqa: E731 (v5: liste, içe alma işleriyle koşut okunur)
        j = await (await self.c.get(K + "?gorunum=ses")).json()
        self.assertEqual([k["id"] for k in j["kartlar"]], [SES])
        self.assertIn("gorunum=ses", son_liste())
        await self.c.get(K + "?gorunum=../x&gorunum2=1")
        self.assertNotIn("gorunum", son_liste(), "kalıp dışı görünüm servise iletilmez")
        self.kut.eski = True
        j = await (await self.c.get(K)).json()
        self.assertIsNone(j["gorunumler"], "0.4.9: görünüm sayısı yok; sayfa süzgeci yüklenen kartlardan kurar")

    # ------------------------------------------------------------------ video akışı: Range
    async def test_range_iletilir_206_ve_content_range(self):
        b = await self.bilet(VIDEO, surum=1, bicim="mp4")
        r = await self.c.get(b["url"], headers={"Range": "bytes=1000-1999"})
        govde = await r.read()
        self.assertEqual((r.status, r.headers["Content-Range"], r.headers["Accept-Ranges"], r.headers["Content-Length"]), (206, "bytes 1000-1999/%d" % len(MP4), "bytes", "1000"))
        self.assertEqual(govde, MP4[1000:2000])
        self.assertEqual(self.kut.basliklar[-1].get("Range"), "bytes=1000-1999", "Range başlığı servise aynen iletilir")
        self.assertEqual((r.headers["Content-Type"], r.headers["X-Content-Type-Options"]), ("video/mp4", "nosniff"))
        self.assertTrue(r.headers["Content-Disposition"].startswith("inline"))
        self.assertEqual(r.headers["Content-Security-Policy"], "frame-ancestors 'self'")
        self.assertIn("no-store", r.headers["Cache-Control"])
        r = await self.c.get(b["url"], headers={"Range": "bytes=-500"})
        self.assertEqual((r.status, await r.read()), (206, MP4[-500:]), "sondan aralık")
        r = await self.c.get(b["url"], headers={"Range": "bytes=%d-" % (len(MP4) - 10)})
        self.assertEqual((r.status, len(await r.read())), (206, 10), "ucu açık aralık (ileri sarma)")
        r = await self.c.get(b["url"])
        self.assertEqual((r.status, len(await r.read()), r.headers.get("Accept-Ranges")), (200, len(MP4), "bytes"), "aralıksız istek tam dosya")
        self.assertNotIn("Content-Range", r.headers)

    async def test_range_gecersiz_ve_coklu_iletilmez_416_gecer(self):
        b = await self.bilet(VIDEO, surum=1, bicim="mp4")
        for kotu in ("bytes=0-10,20-30", "satir=0-10", "bytes=a-b", "bytes=-"):
            r = await self.c.get(b["url"], headers={"Range": kotu})
            self.assertEqual(r.status, 200, kotu)
            self.assertNotIn("Range", self.kut.basliklar[-1], "tek aralık kalıbına uymayan başlık iletilmez: " + kotu)
        r = await self.c.get(b["url"], headers={"Range": "bytes=%d-" % (len(MP4) + 5)})
        self.assertEqual((r.status, r.headers.get("Content-Range")), (416, "bytes */%d" % len(MP4)))
        r = await self.c.get(b["url"], headers={"Range": "bytes=0-99", "If-Range": '"abc"'})
        self.assertEqual((r.status, self.kut.basliklar[-1].get("If-Range")), (206, '"abc"'))
        r = await self.c.get("%s/%s/icerik?bilet=%s" % (K, VIDEO, "x" * 32), headers={"Range": "bytes=0-9"})
        self.assertEqual(r.status, 403, "biletsiz aralık isteği de açılmaz")
        r = await self.c.get("%s/%s/onizleme" % (K, VIDEO), headers={"Range": "bytes=0-9"})
        self.assertNotIn("Range", self.kut.basliklar[-1], "önizlemede aralık iletilmez")

    async def test_bilet_kullanildikca_uzar_tavani_asmaz(self):
        b = await self.bilet(VIDEO, surum=1, bicim="mp4")
        kayit = panel.KUT_BILET[b["bilet"]]
        kayit["bitis"] = time.monotonic() + 5                           # süresi dolmak üzere
        self.assertEqual((await self.c.get(b["url"], headers={"Range": "bytes=0-9"})).status, 206)
        self.assertGreater(kayit["bitis"], time.monotonic() + panel.KUT_BILET_OMRU - 5, "kullanılan içerik bileti uzar (uzun video kesilmez)")
        kayit["dogum"] = time.monotonic() - panel.KUT_BILET_AZAMI + 30  # tavana 30 sn kaldı
        kayit["bitis"] = time.monotonic() + 5
        await self.c.get(b["url"], headers={"Range": "bytes=0-9"})
        self.assertLess(kayit["bitis"], time.monotonic() + 31, "bilet doğumundan sonra en çok KUT_BILET_AZAMI yaşar")
        kayit["bitis"] = time.monotonic() - 1
        self.assertEqual((await self.c.get(b["url"])).status, 403, "süresi dolan bilet açmaz")
        i = await self.bilet(VIDEO, amac="indir", surum=1, bicim="mp4")
        once = panel.KUT_BILET[i["bilet"]]["bitis"]
        await self.c.get(i["url"])
        self.assertEqual(panel.KUT_BILET[i["bilet"]]["bitis"], once, "indirme bileti uzamaz")

    async def test_medya_boyut_siniri_ayri(self):
        eski = panel.KUT_AKIS_SINIR
        panel.KUT_AKIS_SINIR = 100_000
        self.addCleanup(setattr, panel, "KUT_AKIS_SINIR", eski)
        b = await self.bilet(VIDEO, surum=1, bicim="mp4")
        r = await self.c.get(b["url"])
        self.assertEqual((r.status, len(await r.read())), (200, len(MP4)), "video küçük (belge) sınırına takılmaz: akışla geçer")
        eski_m = panel.KUT_MEDYA_SINIR
        panel.KUT_MEDYA_SINIR = 200_000
        self.addCleanup(setattr, panel, "KUT_MEDYA_SINIR", eski_m)
        r = await self.c.get(b["url"])
        self.assertEqual((r.status, (await r.json())["kod"]), (413, "buyuk"))
        r = await self.c.get(b["url"], headers={"Range": "bytes=0-999"})
        self.assertEqual(r.status, 206, "sınırı aşan dosya da parça parça okunabilir")

    async def test_kisa_onizleme_ve_altyazi_biletle(self):
        b = await self.bilet(VIDEO, surum=1, bicim="kisa")
        r = await self.c.get(b["url"])
        self.assertEqual((r.status, len(await r.read())), (200, 4000))
        self.assertIn("bicim=kisa", self.kut.cagrilar[-1][1])
        b = await self.bilet(VIDEO, surum=1, bicim="vtt")
        r = await self.c.get(b["url"])
        self.assertEqual((r.status, r.content_type), (200, "text/vtt"))
        self.assertTrue((await r.text()).startswith("WEBVTT"))

    # ------------------------------------------------------------------ SVG
    async def test_svg_korumali_turunu_korur_korumasiz_eke_doner(self):
        b = await self.bilet(SVG, surum=1, bicim="svgt")
        r = await self.c.get(b["url"])
        self.assertEqual((r.status, r.content_type), (200, "image/svg+xml"), "temiz SVG <img> ile gösterilebilsin")
        self.assertTrue(r.headers["Content-Disposition"].startswith("attachment"), "adres doğrudan açılırsa belge olarak çalışmaz, iner")
        csp = r.headers["Content-Security-Policy"]
        self.assertRegex(csp, r"; sandbox; frame-ancestors 'self'$")
        self.assertIn("frame-ancestors 'self'", csp)
        self.assertNotIn("maestro.ornek.com", csp)
        self.assertNotIn("<script", await r.text())
        self.kut.eski = True                                            # korumasız (CSP sandbox yok) SVG: tür düşürülür
        b = await self.bilet(SVG, surum=1, bicim="svg")
        r = await self.c.get(b["url"])
        self.assertEqual((r.content_type, r.headers["Content-Disposition"].split(";")[0]), ("application/octet-stream", "attachment"))
        self.kut.eski = False
        b = await self.bilet(SVG, amac="indir", surum=1, bicim="svg")
        r = await self.c.get(b["url"])
        self.assertEqual((r.content_type, r.headers["Content-Disposition"].split(";")[0]), ("application/octet-stream", "attachment"), "indirilen özgün SVG tarayıcıda açılmaz")

    # ------------------------------------------------------------------ arşiv: döküm ve tek giriş
    async def test_dokum_kapida_temizlenir(self):
        r = await self.c.post("%s/%s/liste" % (K, ZIP), json={})
        self.assertEqual(r.status, 403, "döküm (dosya adları) yalnız sahibinin kapısından")
        self.assertEqual(self.servise_giden("/liste"), [])
        self.kut.art[ZIP]["kotu_girisler"] = [{"yol": "../../etc/passwd", "boyut": 1}, {"yol": "/kok", "boyut": 1}, {"yol": "a\\b", "boyut": 1}, {"yol": 7}, {"boyut": 3}, "bozuk",
                                              {"yol": "iyi/dosya.txt", "boyut": -5, "sifreli": 1}]
        r = await self.yaz("%s/%s/liste" % (K, ZIP), {"surum": 1})
        j = await r.json()
        yollar = [g["yol"] for g in j["girisler"]]
        self.assertEqual((r.status, j["tamam"], j["bicim"], j["tek_giris_acilir"], j["site"]), (200, True, "zip", True, None))
        self.assertIn("src/ana.py", yollar)
        self.assertIn("iyi/dosya.txt", yollar)
        for kotu in ("../../etc/passwd", "/kok", "a\\b"):
            self.assertNotIn(kotu, yollar)
        self.assertEqual(next(g for g in j["girisler"] if g["yol"] == "iyi/dosya.txt"), {"yol": "iyi/dosya.txt", "boyut": 0, "sifreli": True})
        self.assertNotIn("/api/v1/", await r.text())
        self.assertIn("surum=1", self.servise_giden("/liste")[-1][1])
        r = await self.yaz("%s/%s/liste" % (K, ZIP), {"surum": "1 OR 1"})
        self.assertEqual(r.status, 400)
        r = await self.yaz("%s/%s/liste" % (K, GLB), {})
        self.assertEqual((r.status, (await r.json())["kod"]), (400, "gecersiz"), "arşiv olmayan artefaktın dökümü yok")
        self.kut.eski = True
        r = await self.yaz("%s/%s/liste" % (K, ZIP), {})
        self.assertEqual((r.status, (await r.json())["kod"]), (404, "yok"), "0.4.9: uç yok")

    async def test_site_adresi_panelin_cerezsiz_vekili(self):
        self.kut.belirtec = BELIRTEC  # Bu örnekteki SITE kimliğine ait bilet.
        vekil = "/api/ortak/kutuphane/site/%s/" % BELIRTEC
        j = await (await self.yaz("%s/%s/liste" % (K, SITE), {})).json()
        self.assertEqual(j["site"], {"url": vekil, "giris": "index.html", "kok": "", "sure": 1800}, "servis siteyi dışarıya sunmuyor: çerçeve panelin vekilinden açılır")
        self.kut.art[SITE]["site_adres"] = "https://ortak.ornek.com/genel/site/%s/" % BELIRTEC
        j = await (await self.yaz("%s/%s/liste" % (K, SITE), {})).json()
        self.assertEqual(j["site"]["url"], "https://ortak.ornek.com/genel/site/%s/" % BELIRTEC, "servis ayrı kaynak verirse (SITE_GENEL_URL) o kullanılır")
        for kotu in ("https://kotu.example/genel/site/%s/../../x" % BELIRTEC, "https://kotu.example/x?y=/genel/site/%s/" % BELIRTEC, "https://a.b/genel/site/kisa/",
                     "https://a.b/genel/site/%s/index.html" % BELIRTEC, "https://kullanici:parola@a.b/genel/site/%s/" % BELIRTEC, "javascript:alert(1)", "http://a.b/genel/site/%s/" % BELIRTEC):
            self.kut.art[SITE]["site_adres"] = kotu
            j = await (await self.yaz("%s/%s/liste" % (K, SITE), {})).json()
            self.assertEqual(j["site"]["url"], vekil, "kalıba uymayan adres çerçeveye verilmez (vekile düşülür): " + kotu)
        self.kut.belirtec = "a_00000000000000ff.1.6953a0b0." + "A" * 43      # başka artefaktın belirteci
        j = await (await self.yaz("%s/%s/liste" % (K, SITE), {})).json()
        self.assertIsNone(j["site"], "belirteç bu artefakta ait değilse site açılmaz")

    async def test_site_vekili_kimlik_iletmez_csp_daraltir(self):
        vekil = "/api/ortak/kutuphane/site/%s/" % BELIRTEC
        r = await self.c.get(vekil, headers={"Cookie": "CF_Authorization=gizli-cerez; oturum=1", "Cf-Access-Jwt-Assertion": "gizli-jwt", "X-Maestro-Posta": "1", "Origin": "null"})
        self.assertEqual((r.status, r.content_type), (200, "text/html"), "kök → index.html; kapı aranmaz (yetki belirteçtir)")
        self.assertIn("<h1>Site</h1>", await r.text())
        giden = self.kut.site_basliklar[-1]
        for ad in ("Cookie", "Cf-Access-Jwt-Assertion", "X-Maestro-Posta", "Origin"):
            self.assertNotIn(ad, giden, "tarayıcının kimlik başlığı / çerezi servise iletilmez: " + ad)
        self.assertNotIn("gizli", json.dumps(giden))
        csp = r.headers["Content-Security-Policy"]
        kok = "%s%s" % (self.kaynak.split("://", 1)[1], vekil)
        self.assertNotIn("'self';", csp.replace("frame-ancestors 'self'", ""), "'self' kaynakları sitenin kendi köküne daraltılır")
        self.assertIn("script-src %s 'unsafe-inline'" % kok, csp)
        self.assertIn("connect-src %s" % kok, csp)
        self.assertRegex(csp, r"sandbox allow-scripts allow-pointer-lock; frame-ancestors 'self'$")
        self.assertNotIn("allow-same-origin", csp)
        self.assertNotIn("maestro.ornek.com", csp)
        self.assertEqual((r.headers["X-Content-Type-Options"], r.headers["Access-Control-Allow-Origin"]), ("nosniff", "*"))
        self.assertNotIn("Set-Cookie", r.headers)
        for yol, tur, iz in (("stil.css", "text/css", b"teal"), ("uyg.js", "text/javascript", b"calisti"), ("alt/sayfa.html", "text/html", b"alt"), ("index.html", "text/html", b"Site")):
            r = await self.c.get(vekil + yol)
            self.assertEqual((r.status, r.content_type), (200, tur), yol)
            self.assertIn(iz, await r.read())
        once = len(self.kut.site_basliklar)
        for kotu in ("../../../api/v1/konsol/artefakt", "%2e%2e/%2e%2e/x", "a/../../x", "a//b", "a\\b", "olmayan.html"):
            r = await self.c.get(vekil + kotu)
            self.assertEqual(r.status, 404, kotu)
        self.assertLessEqual(len(self.kut.site_basliklar) - once, 2, "dizin dışına çıkan yol servise iletilmez")
        for kotu in ("/api/ortak/kutuphane/site/kisa/index.html", "/api/ortak/kutuphane/site/%s" % BELIRTEC, "/api/ortak/kutuphane/site/../x/y"):
            self.assertEqual((await self.c.get(kotu)).status, 404, kotu)
        for yontem in ("post", "put", "delete"):
            self.assertEqual((await getattr(self.c, yontem)(vekil + "index.html")).status, 405, yontem)
        self.kut.site_korumasiz = True                                  # servis sandbox'sız yanıt verirse panel kaynağından SUNULMAZ
        r = await self.c.get(vekil + "index.html")
        self.assertEqual(r.status, 404)
        self.assertNotIn("Site", await r.text())

    async def test_giris_yolu_bilete_bagli_dizin_disina_cikis_yok(self):
        once = len(self.kut.cagrilar)
        for kotu in ("../ana.py", "src/../../etc/passwd", "/etc/passwd", "src\\ana.py", "src/./ana.py", "C:/Windows/win.ini", "src//ana.py", "src/\x00ana.py", "src/ana.py\n", "..",
                     ".", "", " src/ana.py", "a/" * 13 + "b", "a" * 700, "src/" + "b" * 241, None, 7, ["src/ana.py"], {"yol": "x"}, "src/ana.py/", "~/../x", "%2e%2e/../x"):
            r = await self.yaz("%s/%s/bilet" % (K, ZIP), {"amac": "dosya", "yol": kotu})
            self.assertEqual((r.status, (await r.json()).get("kod")), (400, "gecersiz"), repr(kotu))
        self.assertEqual(len(self.kut.cagrilar), once, "geçersiz yol için servise HİÇ istek gitmez")
        self.assertEqual(panel.kut_yol_temizle("%2e%2e/x"), "%2e%2e/x", "yüzde kodlu ad düz addır: servise yeniden kodlanarak gider")
        b = await self.bilet(ZIP, amac="dosya", yol="src/ana.py", surum=1)
        self.assertTrue(b["url"].startswith("%s/%s/dosya?bilet=" % (K, ZIP)))
        r = await self.c.get(b["url"] + "&yol=../../etc/passwd&surum=9&bicim=zip")
        self.assertEqual((r.status, await r.read()), (200, b"print('merhaba')\n"), "adrese eklenen yol / sürüm yok sayılır (bilet belirler)")
        self.assertEqual(self.kut.cagrilar[-1][1], "/api/v1/konsol/artefakt/%s/dosya/src/ana.py?surum=1" % ZIP)
        self.assertEqual((await self.c.get(b["url"].replace(ZIP, SITE))).status, 403, "bilet başka artefaktta geçmez")
        self.assertEqual((await self.c.get(b["url"].replace("/dosya?", "/icerik?"))).status, 403, "giriş bileti asıl içerik için geçmez")
        i = await self.bilet(ZIP, surum=1, bicim="zip")
        self.assertEqual((await self.c.get(i["url"].replace("/icerik?", "/dosya?"))).status, 403, "içerik bileti giriş için geçmez")

    async def test_giris_adlari_kodlanir_etkin_icerik_calismaz(self):
        for yol in ("bos adli dosya (1).txt", "türkçe/ş.txt"):
            b = await self.bilet(ZIP, amac="dosya", yol=yol)
            r = await self.c.get(b["url"])
            self.assertEqual(r.status, 200, yol)
            giden = self.kut.cagrilar[-1][1]
            self.assertNotIn(" ", giden)
            self.assertEqual(unquote(giden.split("/dosya/", 1)[1]), yol, "ad servise yüzde kodlu ve eksiksiz gider")
        b = await self.bilet(ZIP, amac="dosya", yol="%2e%2e/x")
        await self.c.get(b["url"])
        self.assertIn("/dosya/%252e%252e/x", self.kut.cagrilar[-1][1], "yüzde işareti de kodlanır: servis `..` görmez")
        for yol, beklenen in (("sayfa.html", "application/octet-stream"), ("gorsel/logo.svg", "image/svg+xml"), ("src/veri.json", "application/json"), ("BENIOKU.md", "text/plain")):
            b = await self.bilet(ZIP, amac="dosya", yol=yol)
            r = await self.c.get(b["url"])
            self.assertEqual((r.status, r.content_type), (200, beklenen), yol)
            self.assertRegex(r.headers["Content-Security-Policy"], r"sandbox; frame-ancestors 'self'$", "giriş her zaman korumalı alanda: " + yol)
            self.assertEqual(r.headers["X-Content-Type-Options"], "nosniff")
            if yol.endswith((".html", ".svg")):
                self.assertTrue(r.headers["Content-Disposition"].startswith("attachment"), "HTML / SVG girişi belge olarak açılmaz: " + yol)
        b = await self.bilet(ZIP, amac="dosya", yol="gorsel/logo.svg", indir=True)
        r = await self.c.get(b["url"])
        self.assertEqual((r.content_type, r.headers["Content-Disposition"].split(";")[0]), ("application/octet-stream", "attachment"))
        self.assertIn("indir=1", self.kut.cagrilar[-1][1])
        b = await self.bilet(ZIP, amac="dosya", yol="olmayan/dosya.txt")
        r = await self.c.get(b["url"])
        self.assertEqual((r.status, (await r.json())["kod"]), (404, "yok"))
        r = await self.c.post("%s/%s/bilet" % (K, ZIP), json={"amac": "dosya", "yol": "src/ana.py"})
        self.assertEqual(r.status, 403, "giriş bileti de yalnız kapıdan")

    # ------------------------------------------------------------------ render
    async def test_render_kuyrugu_ve_iptal(self):
        self.kut.render[VIDEO].update(durum="isleniyor", durum_adi="işleniyor")
        j = await (await self.c.get(K + "/render")).json()
        self.assertEqual((j["tamam"], j["olcum"]["sirada"], len(j["isler"])), (True, 1, 1), "kimliği bozuk iş atılır")
        self.assertEqual(set(j["isler"][0]), {"is", "id", "baslik", "tur", "durum", "sure_sn", "hata", "olusturma"})
        self.assertNotIn("ses", j["olcum"])
        r = await self.c.get(K + "/render", headers={"Origin": "https://kotu.example"})
        self.assertEqual(r.status, 403)
        r = await self.c.post("%s/%s/render-iptal" % (K, VIDEO), json={})
        self.assertEqual((r.status, self.servise_giden("/iptal")), (403, []), "iptal yalnız kapıdan")
        r = await self.yaz("%s/%s/render-iptal" % (K, VIDEO), {"kaynak": "konsol:sahte@kotu.example"})
        self.assertEqual((r.status, (await r.json())["durum"]), (200, "iptal"))
        self.assertEqual(self.servise_giden("/iptal")[-1][2], {"kaynak": "konsol:sahip@ornek.com"}, "`kaynak` kapının doğruladığı e-postadan")
        r = await self.yaz("%s/%s/render-iptal" % (K, VIDEO), {})
        self.assertEqual((r.status, (await r.json())["kod"]), (409, "cakisma"))

    # ------------------------------------------------------------------ yükleme
    async def test_yukleme_kapida_parcali_ve_kaynak_kapidan(self):
        veri = os.urandom(70_000)
        r = await self.c.post(K + "/yukleme", json={"ad": "kup.glb", "boyut": len(veri)})
        self.assertEqual((r.status, self.servise_giden("/yukleme")), (403, []), "yükleme yalnız sahibinin kapısından")
        r = await self.yaz(K + "/yukleme", {"ad": "C:\\Users\\x\\..\\kup.glb", "boyut": len(veri), "baslik": "  Küp \n modeli ", "etiketler": ["3b", 7, " model "], "kaynak": "konsol:sahte@kotu.example",
                                            "gorev": "UBD-1", "uydurma": {"x": 1}, "sha256": "zz"})
        j = await r.json()
        self.assertEqual((r.status, j["tamam"], j["parca_sayisi"], j["parca_boyu"]), (200, True, 1, 8 << 20), j)
        giden = self.servise_giden("/api/v1/yukleme")[-1][2]
        self.assertEqual(giden, {"ad": "kup.glb", "boyut": len(veri), "kaynak": "konsol:sahip@ornek.com", "baslik": "Küp modeli", "etiketler": ["3b", "model"]},
                         "yalnız bilinen alanlar; dosya adı yolsuz; `kaynak` kapıdan")
        yid = j["yukleme"]
        r = await self.c.put("%s/yukleme/%s/parca/1" % (K, yid), data=veri)
        self.assertEqual(r.status, 403, "parça da kapıdan")
        r = await self.c.put("%s/yukleme/%s/parca/1" % (K, yid), data=veri, headers=self.tarayici())
        self.assertEqual((r.status, (await r.json())["boyut"]), (200, len(veri)))
        self.assertEqual(self.kut.basliklar[-1].get("X-Sha256"), hashlib.sha256(veri).hexdigest(), "parça özeti panelde hesaplanır, servis doğrular")
        self.assertEqual(self.kut.yuklemeler[yid]["parcalar"][1], veri, "parça bayt bayt aynı")
        r = await self.yaz("%s/yukleme/%s/bitir" % (K, yid), {})
        j = await r.json()
        self.assertEqual((r.status, j["tamam"], j["gorunum"], j["alt"], j["baslik"]), (200, True, "model3d", "model-3d", "Küp modeli"), j)
        self.assertRegex(j["id"], r"^a_[0-9a-f]{16}$")
        kartlar = (await (await self.c.get(K)).json())["kartlar"]
        self.assertIn(j["id"], [k["id"] for k in kartlar], "yeni artefakt listede görünür")
        r = await self.yaz("%s/yukleme/%s/bitir" % (K, yid), {})
        self.assertEqual((r.status, (await r.json())["kod"]), (404, "yok"), "biten oturum yeniden bitirilemez")

    async def test_yukleme_sinirlari_iptal_ve_eski_servis(self):
        for govde in ({"ad": "", "boyut": 5}, {"ad": "x.bin", "boyut": 0}, {"ad": "x.bin", "boyut": "5"}, {"ad": "x.bin", "boyut": True}, {"ad": "x.bin", "boyut": panel.KUT_MEDYA_SINIR + 1}, {}):
            r = await self.yaz(K + "/yukleme", govde)
            self.assertEqual(r.status, 400, govde)
        self.assertEqual(self.servise_giden("/yukleme"), [])
        j = await (await self.yaz(K + "/yukleme", {"ad": "a.zip", "boyut": 10})).json()
        yid = j["yukleme"]
        eski = panel.KUT_PARCA
        panel.KUT_PARCA = 1000
        self.addCleanup(setattr, panel, "KUT_PARCA", eski)
        once = len(self.kut.cagrilar)
        r = await self.c.put("%s/yukleme/%s/parca/1" % (K, yid), data=b"x" * 1001, headers=self.tarayici())
        self.assertEqual((r.status, len(self.kut.cagrilar)), (413, once), "sınırı aşan parça servise iletilmez")
        panel.KUT_PARCA = eski
        for kotu in ("%s/yukleme/y_kisa/parca/1" % K, "%s/yukleme/%s/parca/0" % (K, yid), "%s/yukleme/%s/parca/abc" % (K, yid), "%s/yukleme/../x/parca/1" % K, "%s/yukleme/%s/parca/123456" % (K, yid)):
            r = await self.c.put(kotu, data=b"x", headers=self.tarayici())
            self.assertIn(r.status, (404, 405), kotu)
        self.assertEqual(len(self.kut.cagrilar), once)
        r = await self.c.delete("%s/yukleme/%s" % (K, yid))
        self.assertEqual(r.status, 403)
        r = await self.c.delete("%s/yukleme/%s" % (K, yid), headers=self.tarayici())
        self.assertEqual((r.status, yid in self.kut.yuklemeler), (200, False))
        r = await self.c.put("%s/yukleme/%s/parca/1" % (K, yid), data=b"x", headers=self.tarayici())
        self.assertEqual((r.status, (await r.json())["kod"]), (404, "yok"), "iptal edilen oturuma parça yazılmaz")
        self.kut.eski = True
        r = await self.yaz(K + "/yukleme", {"ad": "a.zip", "boyut": 10})
        j = await r.json()
        self.assertEqual((r.status, j["kod"]), (404, "yok"))
        self.assertIn("0.4.10", j["ayrinti"])

    # ------------------------------------------------------------------ statik ve kapalılık
    async def test_kt_statik_yolu(self):
        for ad in panel.KT_MODULLER:
            self.assertTrue(os.path.isfile(os.path.join(panel.KOK, *ad.split("/"))), "modül dosyası yok: " + ad)
            self.assertIn(ad, panel.STATIK_GRUPLARI["konsol"], "sayfa sürüm özeti görüntüleyici modüllerini kapsar")
        r = await self.c.get("/kt/gor-video.js")
        self.assertEqual((r.status, r.content_type, r.headers["Cache-Control"], r.headers["X-Content-Type-Options"]), (200, "text/javascript", "no-cache", "nosniff"))
        self.assertIn("export", await r.text())
        for kotu in ("/kt/../panel.py", "/kt/%2e%2e/panel.py", "/kt/..%2fpanel.py", "/kt/.gizli.js", "/kt/v/../../panel.py", "/kt/gor-video.js.yedek", "/kt/gor-video.py", "/kt/", "/kt/v/",
                     "/kt//gor-video.js", "/kt/gor-video.js/", "/kt/a\\b.js", "/kt/%00.js"):
            r = await self.c.get(kotu)
            self.assertEqual(r.status, 404, kotu)
            self.assertNotIn("def ", await r.text())
        vendor = [os.path.relpath(os.path.join(k, d), os.path.join(panel.KOK, "kt")).replace(os.sep, "/") for k, _, dl in os.walk(os.path.join(panel.KOK, "kt", "v")) for d in dl if d.endswith(".js")]
        self.assertTrue(vendor, "yerel kitaplıklar static/kt/v altında")
        r = await self.c.get("/kt/" + vendor[0])
        self.assertEqual(r.status, 200)
        self.assertIn("immutable", r.headers["Cache-Control"], "sürümlü kitaplık tarayıcı önbelleğinde kalır")
        html = await (await self.c.get("/")).text()
        self.assertNotIn("/kt/", html, "görüntüleyiciler ilk yüklemede istenmez (tembel import)")
        ana = await (await self.c.get("/kutuphane.js")).text()
        self.assertNotRegex(ana, r"(?m)^import[^\n]*kt/", "kutuphane.js görüntüleyicileri durağan içe almaz")

    def test_maestro_oturumuna_ve_masaya_kapali(self):
        for k in ("curl -s -X POST http://127.0.0.1:8081%s/yukleme -d '{}'" % K, "curl -s -X PUT http://127.0.0.1:8081%s/yukleme/y_000000000000000000000001/parca/1 --data-binary @x" % K,
                  "curl -s -X POST http://127.0.0.1:8081%s/%s/liste" % (K, ZIP), "curl -s -X POST http://127.0.0.1:8081%s/%s/render-iptal" % (K, VIDEO),
                  "curl -s http://127.0.0.1:8081%s/%s/dosya?bilet=x" % (K, ZIP)):
            self.assertTrue(panel.HER_ZAMAN_KORUMA.search(k), "koruma kalıbı yakalamalı: " + k)
        for yontem, yol in (("POST", K + "/yukleme"), ("PUT", K + "/yukleme/y_000000000000000000000001/parca/1"), ("POST", "%s/%s/liste" % (K, ZIP)), ("GET", "%s/%s/dosya" % (K, ZIP)),
                            ("GET", K + "/render"), ("POST", "%s/%s/render-iptal" % (K, VIDEO)), ("GET", "/kt/gor-video.js")):
            self.assertFalse(masa.http_izinli(yontem, yol, yol), "masa bağlantısına kapalı olmalı: %s %s" % (yontem, yol))


if __name__ == "__main__":
    if sys.platform == "win32":
        import asyncio
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    unittest.main()
