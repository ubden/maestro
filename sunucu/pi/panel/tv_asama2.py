# -*- coding: utf-8 -*-
"""TV ikinci aşama (2026-12-02): panel tarafının yapıştırıcısı. Grafana panoları (tv_pano), kumanda (TV sayfasının "pencereyi
kapat" iletisi), kamera (tv_kamera: anlık ve canlı görüntü) ve nöbet kipi (tv_nobet).

panel.py yalnız küçük kancalarla bağlanır (hepsi "TV ikinci aşama" yorumlu):
  - import ve kur(sys.modules[__name__]) : bu modül panelin durumuna (OTURUM, tv_hazirla, ops_env, GUNLUK...) P ile erişir
  - yollar(app)                          : /masa/tv/grafana/*, /masa/tv/kamera/*, /api/tv-pano, /api/tv-kamera, /api/tv-nobet,
                                           /api/tv/kamera/*, /api/tv/nobet/*
  - masa_ileti(ws, j)                    : televizyonun yeni iletileri (izinli listeler: tv_kipi.GELEN_* değil, burada; dar)
  - hizli(e, kaynak)                     : hızlı yol niyetleri (grafana_pano, kamera, nobet)
  - dongu()                              : 5 sn'lik denetim (canlı görüntünün izleyeni, nöbetin sağlığı, eski karelerin silinmesi)
  - baglanti_isaretle(ws, req)           : uygulamanın yerli kamera bağlantısı (?kamera=1)
Saf kurallar ayrı modüllerdedir ve sınanır; burada ağ, dosya ve panel durumu.
"""
import asyncio
import json
import os
import secrets
import time

import kamera_pin
import pi_kamera
import sese_hazirla
import tv_kamera
import tv_kipi
import tv_nobet
import tv_pano

P = None                      # panel modülü (kur)
GRAFANA = None                # tv_pano.GrafanaVekili
PANO = {"uid": None, "dondur": False, "an": 0.0}   # televizyonda açık Grafana panosu (sayfanın bildirdiği ve panelin yolladığı)


class ModulVekili:
    """Panel sys.modules'a girmeden yüklendiğinde (senaryo sınaması importlib ile yükler) modülün canlı globals'ı: okuma ve
    yazma doğrudan o sözlüğe gider, sonradan değişen (sınamada yamalanan) adlar da görülür."""

    def __init__(self, g):
        object.__setattr__(self, "_g", g)

    def __getattr__(self, ad):
        try:
            return self._g[ad]
        except KeyError:
            raise AttributeError(ad) from None

    def __setattr__(self, ad, deger):
        self._g[ad] = deger


def kur(panel_modulu):
    global P, GRAFANA
    P = panel_modulu if not isinstance(panel_modulu, dict) else ModulVekili(panel_modulu)
    GRAFANA = tv_pano.GrafanaVekili(grafana_belirtec, P.GUNLUK)
    nobet_yukle()


def yollar(app):
    app.router.add_route("*", tv_pano.KOK + "/{yol:.*}", grafana_istek)
    app.router.add_post("/api/tv-pano", api_tv_pano)
    app.router.add_post("/masa/tv/kamera/{belirtec}", kamera_yukle)       # televizyonun karesi (belirteçli; masa bağlantısı)
    app.router.add_post("/api/tv-kamera", api_tv_kamera)                   # maestro-tv-kamera (yerel)
    app.router.add_post("/api/tv/kamera/kare", api_canli_kare)             # konsolun canlı penceresi (sahibin doğrulanmış isteği + PIN belirteci)
    app.router.add_post("/api/tv/kamera/pin", api_kamera_pin)              # canlı izleme PIN'i (sahibin doğrulanmış isteği)
    app.router.add_post("/api/tv-nobet", api_tv_nobet)                     # maestro-tv-nobet (yerel)
    app.router.add_post("/api/tv/nobet/kare", api_nobet_kare)              # konsolun nöbet kayıtları (sahibin doğrulanmış isteği)
    app.router.add_post("/api/tv/nobet/ac-kayitlar", api_nobet_kayitlar)  # konsoldaki nöbet rozeti (sahibin doğrulanmış isteği)


def baglanti_isaretle(ws, req):
    """ws_masa kancası (bağlantı setlere eklendikten sonra): uygulamanın yerli kamera bağlantısı (?kamera=1) yayına girmez
    (OTURUM.baglantilar'dan çıkar: altyazı, ses, gösterim, kapı ve etkin uç kararları onu görmez); yalnız tv_kamera alır."""
    if getattr(ws, "tv", False) and str(req.query.get("kamera") or "") == "1":
        ws.tv_kamera, ws.tv_sayfa = True, False
        P.OTURUM.baglantilar.discard(ws)
        KAMERA_BAG.add(ws)
        P.GUNLUK.info("masa bağlantısı televizyonun yerli kamera bağlantısı: ajan=%s (yalnız kamera istekleri)", ws.masa.ajan)
        if NOBET["durum"] != "kapali":                 # nöbet sürüyordu (uygulama ya da panel yeniden başladı): istek yeniden
            P.masa_gorev(nobet_sur())
        return True
    if tv_kipi.tv_sayfasi(ws) and NOBET["durum"] != "kapali":   # yeniden bağlanan TV sayfası Nöbetçi görünümünü hemen alsın
        n = NOBET
        P.masa_gorev(ws.send_str(json.dumps(tv_nobet.sayfa_olayi(n["durum"], n["olay"], n["son_an"], n["baslangic"], n["neden"]),
                                            ensure_ascii=False)))
    return False


async def konsol_baglandi(ws):
    """ws_konsol kancası: yeni konsol sekmesi nöbet durumunu alır (rozet)."""
    if NOBET["durum"] != "kapali":
        n = NOBET
        await ws.send_str(json.dumps(tv_nobet.konsol_olayi(n["durum"], n["olay"], n["son_an"], n["baslangic"], n["neden"]), ensure_ascii=False))


# ---------------------------------------------------------------------------------------------------- Grafana
async def grafana_belirtec():
    """Grafana hizmet hesabının belirteci: MAESTRO_TV_GRAFANA_TOKEN ayarı, yoksa gizli değer kaynağı (maestro-secret; başvuru
    MAESTRO_SIR_TV_GRAFANA_TOKEN). Değer günlüğe yazılmaz; panel belleğinde tutulur (401'de bir kez yenilenir)."""
    t = P.ayar_al("MAESTRO_TV_GRAFANA_TOKEN", "").strip()
    if t:
        return t
    try:
        p = await asyncio.create_subprocess_exec(
            *P.ayar.sir_komutu("grafana", ["/usr/bin/python3", "-I", "-c",
                                           "import os,sys;sys.stdout.write(os.environ.get('TV_GRAFANA_TOKEN',''))"]),
            stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
        out, err = await asyncio.wait_for(p.communicate(), 40)
    except Exception as h:
        P.GUNLUK.warning("Grafana belirteci alınamadı (maestro-secret): %s", str(h)[:120])
        return ""
    t = out.decode("utf-8", "replace").strip()
    if p.returncode != 0 or not t:
        P.GUNLUK.warning("Grafana belirteci alınamadı (maestro-secret çıkış %s): %s", p.returncode, err.decode("utf-8", "replace")[-160:])
        return ""
    P.GUNLUK.info("Grafana belirteci gizli değer kaynağından alındı")
    return t


def masa_tv_mi(req):
    """İstek televizyon uygulamasının masa bağlantısından mı (tünel kimliği + ajanın tv_ekran yeteneği)."""
    k = req.get("masa")
    return k is not None and tv_kipi.tv_ajani_mi(P.ag_satiri(k.ajan))


async def grafana_istek(req):
    """/masa/tv/grafana/*: yalnız televizyonun masa bağlantısı ve özellik açıkken (MAESTRO_TV_GRAFANA)."""
    a = tv_pano.ayar(P.ops_env())
    if not a["acik"] or not masa_tv_mi(req):
        return P.web.Response(status=404, text="yok")
    return await GRAFANA.isle(req, a, P.web)


async def tv_sayfalarina(olay):
    veri = json.dumps(olay, ensure_ascii=False)
    n = 0
    for w in P.tv_sayfa_baglantilari():
        try:
            await w.send_str(veri)
            n += 1
        except Exception:
            pass
    return n


async def pano_islem(islem, ad="", kaynak=None):
    """Grafana panosu televizyonda: liste | ac <ad|uid> | dondur | kapat → {"tamam", "cumle", "durum", ...}."""
    a = tv_pano.ayar(P.ops_env())
    if not a["acik"]:
        return {"tamam": False, "cumle": "Televizyonda Grafana panoları ayarda kapalı.", "durum": "hata"}
    if islem == "liste":
        return {"tamam": True, "cumle": tv_pano.liste_cumlesi(a["panolar"]), "panolar": tv_pano.pano_listesi(a["panolar"]),
                "acik": PANO["uid"], "durum": "tamam"}
    if islem == "kapat":
        if not PANO["uid"]:
            if P.tv_gosterim_var():                    # "panoyu kapat": Grafana yoksa televizyondaki gösterim panosu
                await P.tv_gosterim_kapat()
                return {"tamam": True, "cumle": tv_pano.KAPAT_CUMLE, "durum": "tamam"}
            return {"tamam": True, "cumle": tv_pano.YOK_CUMLE, "durum": "tamam"}
        await tv_sayfalarina(tv_pano.kapat_olayi())
        PANO.update(uid=None, dondur=False, an=time.time())
        P.GUNLUK.info("Grafana panosu televizyonda kapatıldı")
        return {"tamam": True, "cumle": tv_pano.KAPAT_CUMLE, "durum": "tamam"}
    if islem == "ac":
        uid = tv_pano.pano_bul(ad, a["panolar"]) if ad else a["panolar"][0]
        if not uid:
            return {"tamam": False, "cumle": tv_pano.BILINMEYEN_CUMLE % ", ".join(tv_pano.PANO_AD.get(u, u) for u in a["panolar"]),
                    "durum": "bilinmiyor"}
        olay = tv_pano.ac_olayi(uid, a)
    elif islem == "dondur":
        olay = tv_pano.dondur_olayi(a, tv_pano.pano_bul(ad, a["panolar"]) if ad else None)
        uid = olay["uid"]
    else:
        return {"tamam": False, "cumle": "Bilinmeyen pano işlemi.", "durum": "hata"}
    if not P.tv_sayfa_baglantilari():
        ok, neden, ek = await P.tv_hazirla(kaynak)
        if not ok:
            return {"tamam": False, "cumle": tv_kipi.gecemedim_cumlesi(neden, ek, "Panoyu televizyonda açamadım"), "durum": "hata",
                    "neden": neden}
    if not await tv_sayfalarina(olay):
        return {"tamam": False, "cumle": tv_kipi.gecemedim_cumlesi("baglanmadi", "", "Panoyu televizyonda açamadım"), "durum": "hata"}
    PANO.update(uid=uid, dondur=islem == "dondur", an=time.time())
    P.GUNLUK.info("Grafana panosu televizyona: %s (%s)", uid, islem)
    if islem == "dondur":
        return {"tamam": True, "cumle": tv_pano.DONDUR_CUMLE % (len(a["panolar"]), a["dondur_sn"]), "durum": "tamam", "uid": uid}
    return {"tamam": True, "cumle": tv_pano.AC_CUMLE[0] % tv_pano.PANO_AD.get(uid, uid), "durum": "tamam", "uid": uid}


async def api_tv_pano(req):
    """POST /api/tv-pano {islem: liste|ac|dondur|kapat, ad?}: maestro-tv-pano (yerel; kartsız dar yol)."""
    if not P.yerel_istek(req):
        return P.web.json_response({"tamam": False, "neden": "yalnız yerel"}, status=403)
    try:
        j = await req.json()
    except Exception:
        j = {}
    j = j if isinstance(j, dict) else {}
    islem = str(j.get("islem") or "")
    if islem not in ("liste", "ac", "dondur", "kapat"):
        return P.web.json_response({"tamam": False, "neden": "islem liste, ac, dondur ya da kapat olmalı"}, status=400)
    s = await pano_islem(islem, str(j.get("ad") or "")[:80])
    return P.web.json_response(s, status=200 if s.get("tamam") else 409)


# ---------------------------------------------------------------------------------------------------- kamera (anlık, canlı)
KAMERA = tv_kamera.Kayit()
KAMERA_BAG = set()                       # uygulamanın yerli kamera bağlantıları (?kamera=1)
KAMERA_DURUM = {"son": {}, "an": 0.0}    # televizyonun son kamera durumu (tv_kamera_durum)
CANLI_PENCERE = "tv-kamera-canli"
KAMERA_BAGLANMA_SN = 8.0                 # uygulama öne gelince kamera bağlantısının kurulması en çok bu kadar beklenir


# ---------------------------------------------------------------------------------------------------- Pi kamerası (2026-12-06)
# Maestro Pi'ye USB kamera takılıysa (pi_kamera.cihaz_bul) anlık görüntü, canlı görüntü ve nöbet önce ondan yapılır; yoksa
# (ya da MAESTRO_KAMERA_KAYNAK=tv) eski televizyon yolu çalışır. Kamera yalnız iş varken açık: tüketici kalmayınca kapanır.
PI = {"yak": None}
NOBET_PI = {"gorev": None}
NOBET_PI_KARE_SN = 1.0                   # olay karelerinin aralığı (1 şimdi, 2 ve 3 sonraki saniyelerde)
PI_ILK_KARE_SN = 10.0                    # kamera ilk kareyi en çok bu kadar beklenir (açılış ve pozlama)
PI_CANLI_ILK_SURE_SN = 60.0              # canlı pencere açılınca PIN girmeye zaman: izleyen yok sayımı bu kadar ertelenir


def pi_aygit():
    return pi_kamera.aygit_sec(pi_kamera.ayar(P.ops_env()))


def pi_modu():
    """Kamera işleri Pi'deki kameradan mı yapılır (kamera takılı ve kaynak tv'ye zorlanmamış)."""
    return pi_aygit() is not None


def pi_yakalayici():
    a, ay = pi_kamera.ayar(P.ops_env()), pi_aygit()
    y = PI["yak"]
    if y is None or y.aygit != ay:
        PI["yak"] = y = pi_kamera.Yakalayici(ay, a["genislik"], a["yukseklik"], a["fps"])
    return y


async def pi_kare(ad, en_eski_sn=1.5):
    """Pi kamerasından tek ham kare (tüketici `ad` kaydolup ayrılır). Akış zaten açıksa (canlı, nöbet) en son kare, değilse yenisi
    beklenir. KameraHatasi: kamera_acilamadi | kamera_koptu | pi_kare_yok."""
    y = pi_yakalayici()
    y.ac(ad)
    try:
        taze = y.calisiyor and y.son and time.monotonic() - y.an <= en_eski_sn
        if not taze and not await y.sonraki(y.no, PI_ILK_KARE_SN):
            raise KameraHatasi(y.hata or "pi_kare_yok")
        return y.son
    finally:
        y.birak(ad)


class KameraHatasi(Exception):
    def __init__(self, neden):
        super().__init__(neden)
        self.neden = neden


def kamera_baglantisi():
    for w in [w for w in KAMERA_BAG if getattr(w, "closed", False)]:
        KAMERA_BAG.discard(w)
    l = list(KAMERA_BAG)
    return l[-1] if l else None


async def kameraya(olay):
    w = kamera_baglantisi()
    if w is None:
        return False
    try:
        await w.send_str(json.dumps(olay, ensure_ascii=False))
        return True
    except Exception:
        return False


def tv_ajani():
    """Kameranın ajanı: yerli kamera bağlantısının ya da TV sayfasının ajanı (yoksa None)."""
    w = kamera_baglantisi() or next(iter(P.tv_sayfa_baglantilari()), None)
    return w.masa.ajan if w is not None and getattr(w, "masa", None) is not None else None


async def kamera_hazirla(kaynak, bas=None):
    """Kamera işi için televizyon hazır: (ayar, None) ya da (None, cümle). Maestro TV ekranda değilse "televizyona geç"
    zinciriyle uyandırılır ve öne alınır (tv_hazirla); kamera bağlantısı beklenir; merkezdeki el izni üst sınırdır."""
    bas = bas or tv_kamera.GORUNTU_ALAMADIM
    a = tv_kamera.ayar(P.ops_env())
    if not a["acik"]:
        return None, "%s; %s." % (bas, tv_kamera.neden_metni("kapali_ayar"))
    ajan = tv_ajani()
    if ajan and not P.ajan_izinleri(ajan).get("el"):
        return None, "%s; %s." % (bas, tv_kamera.neden_metni("el_izni_kapali"))
    if not P.tv_sayfa_baglantilari() or P.tv_ekran_kapali():
        ok, neden, ek = await P.tv_hazirla(kaynak)
        if not ok:
            return None, tv_kipi.gecemedim_cumlesi(neden, ek, bas)
    son = time.monotonic() + KAMERA_BAGLANMA_SN
    while kamera_baglantisi() is None and time.monotonic() < son:
        await asyncio.sleep(0.3)
    ajan = tv_ajani()
    if ajan and not P.ajan_izinleri(ajan).get("el"):
        return None, "%s; %s." % (bas, tv_kamera.neden_metni("el_izni_kapali"))
    if kamera_baglantisi() is None:
        return None, "%s; %s." % (bas, tv_kamera.neden_metni("baglanti_yok"))
    return a, None


def pencere_ac(p):
    """Konsolda pencere (maestro-goster'in pencere düzeni; televizyona GİTMEZ: yalniz_konsol). Kamera görüntüsü ve canlı
    pencere yalnız sahibin konsollarında görünür."""
    p = dict(p, yalniz_konsol=True)
    P.PENCERELER.pop(p["id"], None)
    P.PENCERELER[p["id"]] = p
    P.PENCERE_AN[p["id"]] = time.time()
    P.PENCERE_TUR_NO[p["id"]] = None
    while len(P.PENCERELER) > P.PENCERE_EN_COK:
        eski = next(iter(P.PENCERELER))
        P.pencereyi_unut(eski)
        asyncio.ensure_future(P.OTURUM.yayinla({"t": "pencere_kapat", "id": eski}, kaydet=False))
    return asyncio.ensure_future(P.OTURUM.yayinla({"t": "pencere_ac", "p": p}, kaydet=False))


async def pencere_kapa(kimlik):
    if P.pencereyi_unut(kimlik):
        await P.OTURUM.yayinla({"t": "pencere_kapat", "id": kimlik}, kaydet=False)


async def kamera_goruntu(kaynak=None, goster=True):
    """Anlık görüntü: kamera (Pi'de takılıysa o, değilse televizyon) tek kare çeker, panel ~/maestro/gelen/ altına kaydeder ve
    (goster) konsolda pencere açar."""
    if pi_modu():
        return await pi_goruntu(goster)
    a, hata = await kamera_hazirla(kaynak)
    if hata:
        return {"tamam": False, "cumle": hata, "durum": "hata"}
    o = KAMERA.yeni("goruntu", tv_ajani(), tv_kamera.GORUNTU_SURE_SN)
    o.gelecek = asyncio.get_running_loop().create_future()
    if not await kameraya(tv_kamera.istek_olayi("goruntu", o.belirtec, a)):
        KAMERA.kapat("goruntu")
        return {"tamam": False, "cumle": tv_kamera.ALAMADIM % tv_kamera.neden_metni("baglanti_yok"), "durum": "hata"}
    try:
        durum, veri = await asyncio.wait_for(o.gelecek, 16)
    except asyncio.TimeoutError:
        durum, veri = "hata", "zaman_asimi"
    finally:
        KAMERA.kapat("goruntu")
    if durum != "tamam":
        P.GUNLUK.warning("televizyon kamerası: anlık görüntü alınamadı (%s)", veri)
        return {"tamam": False, "cumle": tv_kamera.ALAMADIM % tv_kamera.neden_metni(veri), "durum": "hata", "neden": veri}
    return await goruntu_kaydet(veri, goster, "televizyon kamerası")


async def goruntu_kaydet(veri, goster, etiket):
    an = time.time()
    ad = tv_kamera.dosya_adi(an)
    os.makedirs(P.GELEN, exist_ok=True)
    yol = os.path.join(P.GELEN, ad)
    await asyncio.to_thread(_yaz, yol, veri)
    P.GUNLUK.info("%s: anlık görüntü %s (%d bayt)", etiket, ad, len(veri))
    if goster:
        pencere_ac({"id": "kamera-" + time.strftime("%H%M%S", time.localtime(an)), "tur": "gorsel", "kaynak": "/gelen/" + ad,
                    "baslik": tv_kamera.KAMERA_ADI + " · " + time.strftime("%H:%M", time.localtime(an)), "boyut": "buyuk"})
    return {"tamam": True, "cumle": tv_kamera.GORUNTU_CUMLE[0] if goster else tv_kamera.GORUNTU_KAYDETTIM, "durum": "tamam",
            "dosya": "gelen/" + ad, "yol": yol, "boyut": len(veri)}


def _yaz(yol, veri):
    with open(yol, "wb") as f:
        f.write(veri)


async def kamera_canli(kaynak=None):
    """Canlı görüntü konsolda (yalnız sahibin doğrulanmış konsolu kareleri çekebilir); izleyen yoksa ya da süre dolunca kapanır."""
    if pi_modu():
        return await pi_canli()
    a, hata = await kamera_hazirla(kaynak, "Canlı görüntüyü açamadım")
    if hata:
        return {"tamam": False, "cumle": hata, "durum": "hata"}
    o = KAMERA.yeni("canli", tv_ajani(), a["canli_dk"] * 60)
    if not await kameraya(tv_kamera.istek_olayi("canli", o.belirtec, a)):
        KAMERA.kapat("canli")
        return {"tamam": False, "cumle": tv_kamera.ACAMADIM % tv_kamera.neden_metni("baglanti_yok"), "durum": "hata"}
    pencere_ac({"id": CANLI_PENCERE, "tur": "kamera", "baslik": tv_kamera.KAMERA_ADI + " · canlı", "fps": a["canli_fps"], "boyut": "buyuk",
                "not": "Yalnız bu konsolda; kayıt yok. Pencereyi kapatınca kamera kapanır."})
    P.GUNLUK.info("televizyon kamerası: canlı görüntü açıldı (%s kare/sn, en çok %s dk)", a["canli_fps"], a["canli_dk"])
    return {"tamam": True, "cumle": tv_kamera.CANLI_CUMLE % (a["izleyici_sn"], a["canli_dk"]), "durum": "tamam"}


async def kamera_canli_kapat(neden="istek", pencere=True):
    o = KAMERA.kapat("canli")
    await kameraya(tv_kamera.kapat_olayi("canli"))
    if pencere:
        await pencere_kapa(CANLI_PENCERE)
    if o is not None:
        P.GUNLUK.info("%s: canlı görüntü kapandı (%s; %d kare)", "Pi kamerası" if getattr(o, "pi", False) else "televizyon kamerası",
                      neden, o.kare_no)
    return o is not None


async def pi_goruntu(goster):
    """Pi kamerasından anlık görüntü (kare standart JPEG'e çevrilir; UVC karelerinde Huffman tabloları olmayabilir)."""
    a = tv_kamera.ayar(P.ops_env())
    try:
        ham = await pi_kare("goruntu")
        veri = await asyncio.to_thread(pi_kamera.jpeg_temizle, ham, a["kalite"])
    except KameraHatasi as h:
        neden = h.neden
    except ValueError:
        neden = "kare_bozuk"
    else:
        s = await goruntu_kaydet(veri, goster, "Pi kamerası")
        return s
    P.GUNLUK.warning("Pi kamerası: anlık görüntü alınamadı (%s)", neden)
    return {"tamam": False, "cumle": tv_kamera.ALAMADIM % tv_kamera.neden_metni(neden), "durum": "hata", "neden": neden}


async def pi_canli():
    """Pi kamerasından canlı görüntü: konsolun canlı penceresi sahibin doğrulanmış isteğiyle (ve PIN belirteciyle) kareleri çeker.
    Kare üretimi tek yakalamayı paylaşır; izleyen yoksa ya da süre dolunca kapanır (denetle)."""
    d = kamera_pin.KAPI.durum()
    if d not in ("yok", "tamam"):
        P.GUNLUK.warning("canlı kamera: PIN dosyası %s; canlı izleme kapalı", d)
        return {"tamam": False, "cumle": tv_kamera.ACAMADIM % "canlı izleme PIN dosyası okunamıyor (güvenlik için kapalı)", "durum": "hata"}
    ka = tv_kamera.ayar(P.ops_env())
    try:
        ham = await pi_kare("canli_deneme")
        ilk = await asyncio.to_thread(pi_kamera.jpeg_temizle, ham, ka["canli_kalite"])
    except KameraHatasi as h:
        P.GUNLUK.warning("Pi kamerası: canlı görüntü açılamadı (%s)", h.neden)
        return {"tamam": False, "cumle": tv_kamera.ACAMADIM % tv_kamera.neden_metni(h.neden), "durum": "hata", "neden": h.neden}
    except ValueError:
        return {"tamam": False, "cumle": tv_kamera.ACAMADIM % tv_kamera.neden_metni("kare_bozuk"), "durum": "hata", "neden": "kare_bozuk"}
    o = KAMERA.yeni("canli", None, ka["canli_dk"] * 60)
    o.pi = True
    o.son_kare, o.kare_no, o.son_kare_an = ilk, 1, time.monotonic()
    o.son_izleme = time.monotonic() + PI_CANLI_ILK_SURE_SN
    o.gorev = asyncio.ensure_future(pi_canli_gorevi(o, ka))
    pencere_ac({"id": CANLI_PENCERE, "tur": "kamera", "baslik": tv_kamera.KAMERA_ADI + " · canlı", "fps": ka["canli_fps"], "boyut": "buyuk",
                "pin": kamera_pin.KAPI.gerekli(),
                "not": "Maestro'daki kamera; kayıt yok. Pencereyi kapatınca kamera kapanır."})
    P.GUNLUK.info("canlı kamera AÇILDI (Pi kamerası; %s kare/sn, en çok %s dk, PIN %s)", ka["canli_fps"], ka["canli_dk"],
                  "gerekli" if kamera_pin.KAPI.gerekli() else "tanımlı değil")
    return {"tamam": True, "cumle": tv_kamera.CANLI_CUMLE % (ka["izleyici_sn"], ka["canli_dk"]), "durum": "tamam"}


async def pi_canli_gorevi(o, ka):
    """Canlı oturumun kare üreticisi: yakalamadan en son kareyi canli_fps hızıyla standart JPEG'e çevirip oturuma koyar."""
    y = pi_yakalayici()
    y.ac("canli")
    aralik, son_no, sessiz_an = 1.0 / ka["canli_fps"], y.no, None
    try:
        while not o.kapandi:
            if await y.sonraki(son_no, 2.0):
                son_no, sessiz_an = y.no, None
                try:
                    o.son_kare = await asyncio.to_thread(pi_kamera.jpeg_temizle, y.son, ka["canli_kalite"])
                except ValueError:
                    continue
                o.kare_no, o.son_kare_an = o.kare_no + 1, time.monotonic()
            else:
                sessiz_an = sessiz_an or time.monotonic()
                if time.monotonic() - sessiz_an > 20:
                    P.masa_gorev(kamera_canli_kapat(y.hata or "kamera_koptu"))
                    break
            await asyncio.sleep(aralik)
    finally:
        y.birak("canli")


async def api_kamera_pin(req):
    """POST /api/tv/kamera/pin {pin}: canlı izleme PIN'i (sahibin doğrulanmış konsolu). Doğruysa kısa ömürlü belirteç; yanlış
    denemeler sayılır, 5. yanlışta 15 dk kilit. PIN günlüğe yazılmaz."""
    iddia, neden = await P.erisim_dogrula(req)
    if not iddia:
        return P.web.json_response({"tamam": False, "neden": neden}, status=403)
    try:
        j = await req.json()
    except Exception:
        j = {}
    pin = str((j if isinstance(j, dict) else {}).get("pin") or "")[:16]
    sonuc, ek = kamera_pin.KAPI.dene(pin)
    o = KAMERA.kip("canli")
    if o is not None:
        o.son_izleme = max(o.son_izleme, time.monotonic())            # PIN girerken pencere "izleyen yok" diye kapanmasın
    if sonuc == "tamam":
        P.GUNLUK.info("canlı kamera: PIN doğru")
        return P.web.json_response({"tamam": True, "belirtec": ek, "sure_sn": int(kamera_pin.BELIRTEC_SN)},
                                   headers={"Cache-Control": "no-store"})
    if sonuc == "yanlis":
        P.GUNLUK.warning("canlı kamera: yanlış PIN (%d deneme hakkı kaldı)", ek)
        return P.web.json_response({"tamam": False, "neden": "pin_yanlis", "kalan_deneme": ek}, status=403)
    if sonuc == "kilitli":
        P.GUNLUK.warning("canlı kamera: PIN kilitli (%d sn)", ek)
        return P.web.json_response({"tamam": False, "neden": "kilitli", "kalan_sn": ek}, status=429, headers={"Retry-After": str(ek)})
    P.GUNLUK.warning("canlı kamera: PIN dosyası %s; canlı izleme kapalı", ek)
    return P.web.json_response({"tamam": False, "neden": "pin_kapali"}, status=503)


async def govde_oku(req, sinir):
    """İsteğin gövdesinin TAMAMI → (bayt, neden|None). aiohttp'nin StreamReader.read(n)'i yalnız o an tampondakini verir
    (2026-12-03 gerçek cihaz: anlık görüntü tam 65536 baytta kesildi, "tamam" sayıldı); gövde sonuna dek okunur.
    neden: "kare_buyuk" (sınır aşıldı) | "kare_eksik" (Content-Length tutmuyor)."""
    beklenen = req.content_length
    if beklenen is not None and beklenen > sinir:
        return b"", "kare_buyuk"
    parcalar, n = [], 0
    while True:
        p = await req.content.read(64 << 10)
        if not p:
            break
        n += len(p)
        if n > sinir:
            return b"", "kare_buyuk"
        parcalar.append(p)
    g = b"".join(parcalar)
    if beklenen is not None and len(g) != beklenen:
        return g, "kare_eksik"
    return g, None


async def kamera_yukle(req):
    """POST /masa/tv/kamera/{belirtec}: televizyonun karesi. Yalnız televizyon ajanının masa bağlantısı, yalnız o an istenmiş
    belirteç, yalnız TAM JPEG (FFD8…FFD9, Content-Length tutarlı) ve boyut sınırında (tv_kamera.kare_karari)."""
    if not masa_tv_mi(req):
        return P.web.Response(status=404, text="yok")
    govde, eksik = await govde_oku(req, tv_kamera.KARE_EN_COK)
    o = KAMERA.bul(req.match_info.get("belirtec"))
    if eksik:
        tur, ek = "red", eksik
    else:
        tur, ek = tv_kamera.kare_karari(o, req["masa"].ajan, req.rel_url.query, govde)
        if tur == "red" and ek == "jpeg" and bytes(govde[:3]) == tv_kamera.SOI:
            ek = "kare_bozuk"                              # JPEG başlıyor ama sonu yok: yolda kesilmiş
    if tur == "red":
        P.GUNLUK.warning("televizyon karesi reddedildi (%s): %d bayt", ek, len(govde))
        if o is not None and o.kip == "goruntu" and ek in ("kare_eksik", "kare_bozuk", "kare_buyuk") \
                and o.gelecek is not None and not o.gelecek.done():
            o.gelecek.set_result(("hata", ek))                # anlık görüntü: bozuk kare "tamam" sayılmaz, nedeni söylenir
        return P.web.Response(status=404 if ek == "belirtec" else 413 if ek == "kare_buyuk" else 400, text=ek)
    if tur == "goruntu":
        if o.gelecek is not None and not o.gelecek.done():
            o.gelecek.set_result(("tamam", bytes(govde)))
        return P.web.json_response({"tamam": True})
    if tur == "canli":
        an = time.monotonic()
        a = tv_kamera.ayar(P.ops_env())
        if an - o.son_izleme > a["izleyici_sn"]:            # izleyen yok: kamera kapanır
            await kamera_canli_kapat("izleyen_yok")
            return P.web.Response(status=410, text="izleyen yok")
        sira = str(req.rel_url.query.get("n") or "")
        if sira.isdigit() and len(sira) <= 9:               # 0.3.2: üst üste yüklenen karelerin sırası; eskisi yenisini ezmesin
            if int(sira) <= o.son_sira:
                return P.web.json_response({"tamam": True, "eski": True})
            o.son_sira = int(sira)
        o.son_kare, o.kare_no, o.son_kare_an = bytes(govde), o.kare_no + 1, an
        return P.web.json_response({"tamam": True})
    return await nobet_karesi(o, ek, bytes(govde))


async def api_canli_kare(req):
    """POST /api/tv/kamera/kare {n}: konsolun canlı penceresi en son kareyi çeker (sahibin Cloudflare Access oturumu ve
    X-Maestro-Posta: erisim_dogrula). 200 JPEG (X-Kare-No) | 204 yeni kare yok | 410 canlı görüntü yok."""
    iddia, neden = await P.erisim_dogrula(req)
    if not iddia:
        return P.web.json_response({"tamam": False, "neden": neden}, status=403)
    if not kamera_pin.KAPI.gecerli(req.headers.get("X-Kamera-Belirtec")):     # PIN tanımlıysa belirteç şart (2026-12-06)
        return P.web.json_response({"tamam": False, "neden": "pin_gerekli"}, status=403)
    try:
        j = await req.json()
    except Exception:
        j = {}
    o = KAMERA.kip("canli")
    if o is None:
        return P.web.Response(status=410, text="canlı görüntü yok")
    o.son_izleme = time.monotonic()
    n = j.get("n") if isinstance(j, dict) else None
    if not o.son_kare or n == o.kare_no:
        return P.web.Response(status=204, headers={"Cache-Control": "no-store"})
    return P.web.Response(body=o.son_kare, content_type="image/jpeg",
                          headers={"Cache-Control": "no-store", "X-Kare-No": str(o.kare_no), "X-Content-Type-Options": "nosniff"})


async def api_tv_kamera(req):
    """POST /api/tv-kamera {islem: goruntu|canli|kapat|durum, goster?}: maestro-tv-kamera (yerel; kartsız dar yol)."""
    if not P.yerel_istek(req):
        return P.web.json_response({"tamam": False, "neden": "yalnız yerel"}, status=403)
    try:
        j = await req.json()
    except Exception:
        j = {}
    j = j if isinstance(j, dict) else {}
    islem = str(j.get("islem") or "")
    if islem == "goruntu":
        s = await kamera_goruntu(None, goster=bool(j.get("goster")))
    elif islem == "canli":
        s = await kamera_canli(None)
    elif islem == "kapat":
        s = {"tamam": True, "cumle": tv_kamera.CANLI_KAPAT_CUMLE if await kamera_canli_kapat() else tv_kamera.CANLI_YOK_CUMLE}
    elif islem == "durum":
        y = PI["yak"]
        s = {"tamam": True, "kaynak": "pi" if pi_modu() else "tv", "pi_aygit": pi_aygit(),
             "pi": {"calisiyor": bool(y and y.calisiyor), "tuketici": y.tuketici_sayisi() if y else 0, "hata": (y.hata if y else "")},
             "pin": kamera_pin.KAPI.durum(),
             "kamera_baglantisi": kamera_baglantisi() is not None, "canli": KAMERA.kip("canli") is not None,
             "son_durum": KAMERA_DURUM["son"], "ayar": tv_kamera.ayar(P.ops_env())}
    else:
        return P.web.json_response({"tamam": False, "neden": "islem goruntu, canli, kapat ya da durum olmalı"}, status=400)
    return P.web.json_response(s, status=200 if s.get("tamam") else 409)


async def kamera_durumu(ws, j):
    """Uygulamanın tv_kamera_durum iletisi (yalnız kamera bağlantısından)."""
    KAMERA_DURUM.update(son={k: j.get(k) for k in ("durum", "kip", "neden", "olay", "cozunurluk") if k in j}, an=time.time())
    kip, durum, neden = str(j.get("kip") or ""), str(j.get("durum") or ""), str(j.get("neden") or "")[:60]
    if kip == "goruntu" and durum == "hata":
        o = KAMERA.kip("goruntu")
        if o is not None and o.gelecek is not None and not o.gelecek.done():
            o.gelecek.set_result(("hata", neden or "kamera"))
    elif kip == "canli" and durum in ("kapali", "hata") and KAMERA.kip("canli") is not None and neden != "istek":
        await kamera_canli_kapat(neden or durum)
    elif kip == "nobet":
        await nobet_durumu(j)



# ---------------------------------------------------------------------------------------------------- nöbet kipi (4. aşama)
# Zincir "televizyona geç" gibi (kamera_hazirla → tv_hazirla): uyandır, Maestro TV'yi öne al, bağlanmasını bekle, nöbeti
# başlat ve uygulamanın "açık" demesini bekle; olmazsa nöbet AÇILMAZ (yarım durum yok). Onay cümlesi soran cihazdan.
NOBET = {"durum": "kapali", "baslangic": None, "olay": 0, "ilk_an": None, "son_an": None, "neden": "", "slack": {},
         "bildirim_an": 0.0, "durdu_bildirildi": False, "kamera_yok_an": None, "bekleyen": None, "temizlik_an": 0.0}
NOBET_SLACK_KILIT = None
NOBET_BEKLE_SN = 12.0
NOBET_KAMERA_YOK_SN = 30.0
NOBET_OTURUM_SN = 30 * 86400
NOBET_TEMIZLIK_SN = 3600.0


def nobet_dizin():
    return tv_nobet.ayar(P.ops_env())["dizin"]


def nobet_kaydet():
    """Durum dosyası (panel yeniden başlayınca nöbet unutulmasın): <dizin>/durum.json."""
    try:
        d = nobet_dizin()
        os.makedirs(d, mode=0o700, exist_ok=True)
        s = {k: NOBET[k] for k in ("durum", "baslangic", "olay", "ilk_an", "son_an", "neden", "slack")}
        y = os.path.join(d, "durum.json")
        with open(y + ".tmp", "w", encoding="utf-8") as f:
            json.dump(s, f, ensure_ascii=False)
        os.replace(y + ".tmp", y)
    except OSError as h:
        P.GUNLUK.warning("nöbet durumu yazılamadı: %s", h)


def nobet_yukle():
    try:
        with open(os.path.join(nobet_dizin(), "durum.json"), encoding="utf-8") as f:
            s = json.load(f)
    except (OSError, ValueError):
        return
    if isinstance(s, dict) and s.get("durum") in ("acik", "duraklatildi"):
        for k in ("baslangic", "olay", "ilk_an", "son_an", "slack"):
            if k in s:
                NOBET[k] = s[k]
        NOBET.update(durum="duraklatildi", neden="panel")
        P.GUNLUK.info("nöbet kipi panel yeniden başlayınca duraklatıldı; televizyonun kamera bağlantısı gelince sürecek")


def nobet_jsonl(satir):
    try:
        d = nobet_dizin()
        os.makedirs(d, mode=0o700, exist_ok=True)
        with open(os.path.join(d, "olaylar.jsonl"), "a", encoding="utf-8") as f:
            f.write(satir + "\n")
    except OSError as h:
        P.GUNLUK.warning("nöbet kaydı yazılamadı: %s", h)


def nobet_olaylari(gun=None):
    a = tv_nobet.ayar(P.ops_env())
    try:
        with open(os.path.join(a["dizin"], "olaylar.jsonl"), encoding="utf-8") as f:
            satirlar = f.readlines()
    except OSError:
        return []
    return tv_nobet.kayit_oku(satirlar, time.time() - (gun or a["sakla_gun"]) * 86400)


async def nobet_yayinla(hareket=False):
    """Durum TV sayfasına (Nöbetçi görünümü) ve konsollara (rozet)."""
    n = NOBET
    await tv_sayfalarina(tv_nobet.sayfa_olayi(n["durum"], n["olay"], n["son_an"], n["baslangic"], n["neden"], hareket))
    await P.OTURUM.yayinla(tv_nobet.konsol_olayi(n["durum"], n["olay"], n["son_an"], n["baslangic"], n["neden"]), kaydet=False)


async def nobet_komut(argv, girdi=None, sure=60):
    try:
        p = await asyncio.create_subprocess_exec(*argv, stdin=asyncio.subprocess.PIPE if girdi is not None else asyncio.subprocess.DEVNULL,
                                                 stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
        out, err = await asyncio.wait_for(p.communicate(girdi.encode("utf-8") if girdi is not None else None), sure)
    except Exception as h:
        return 127, None, str(h)[:160]
    j = None
    for satir in reversed(out.decode("utf-8", "replace").splitlines()):
        if satir.strip().startswith("{"):
            try:
                j = json.loads(satir)
                break
            except ValueError:
                continue
    return p.returncode, j, err.decode("utf-8", "replace")[-200:]


async def slack_calistir(girdi):
    """Slack yardımcısı (iç onay yardımcısının düzeni: bot belirteci yalnız ona, maestro-secret ile). Slack kümesi kapalıysa çalışmaz."""
    try:
        argv = P.ayar.sir_komutu("slack", ["/usr/bin/python3", "-I", os.path.join(P.POSTA_KOK, "slack_nobet.py")], ["SLACK_BOT_TOKEN"])
    except P.ayar.KumeKapali as e:
        return P.ayar.KAPALI_KOD, None, str(e)
    return await nobet_komut(argv, json.dumps(girdi, ensure_ascii=False))


async def nobet_slack(gorsel=None, yorum=""):
    """Nöbet oturumunun Slack DM'i: aynı mesaj güncellenir; görsel iş parçacığına (MAESTRO_NOBET_SLACK_GORUNTU)."""
    global NOBET_SLACK_KILIT
    a = tv_nobet.ayar(P.ops_env())
    if not a["slack"]:
        return
    if NOBET_SLACK_KILIT is None:
        NOBET_SLACK_KILIT = asyncio.Lock()
    async with NOBET_SLACK_KILIT:
        n = NOBET
        girdi = {"yuk": tv_nobet.slack_mesaji(n["durum"], n["olay"], n["ilk_an"], n["son_an"], n["neden"], a["duyarlilik"], n["baslangic"])}
        girdi.update({k: v for k, v in (n.get("slack") or {}).items() if k in ("kanal", "ts")})
        if gorsel and a["slack_goruntu"]:
            girdi.update(gorsel=gorsel, yorum=yorum)
        kod, j, ek = await slack_calistir(girdi)
        if isinstance(j, dict) and j.get("tamam"):
            n["slack"] = {"kanal": j.get("kanal"), "ts": j.get("ts")}
            nobet_kaydet()
            if gorsel and j.get("gorsel") not in (None, "yuklendi"):
                P.GUNLUK.warning("nöbet görseli Slack'e yüklenemedi: %s", j.get("gorsel"))
        else:
            P.GUNLUK.warning("nöbet Slack DM'i gönderilemedi (çıkış %s): %s", kod, (j or {}).get("hata") or ek)


def sensei_var():
    """SENSEI cihazı tanımlı mı (MAESTRO_SENSEI_AJAN ya da adı SENSEI olan ajan). Tanımsızken nöbet komutu hiç çalıştırılmaz;
    ajan listesi henüz okunmadıysa False: ilk okumadan sonra döngü bildirir."""
    return bool(P.AG["zaman"] and P.sensei_ucu())


async def nobet_sensei(metin, siddet="uyari"):
    """Eski yol (SENSEI 0.6.1 öncesi): nöbet olayını SENSEI'ye duyuru olarak. Yeni SENSEI'de nobet_sensei_bildir kullanılır;
    bu yalnız SENSEI nöbet komutunu tanımadığında (çıkış 2/127) yedektir."""
    a = tv_nobet.ayar(P.ops_env())
    if a["sensei"]:
        kod, _, ek = await nobet_komut(["maestro-sensei-duyur", metin[:200], "--siddet", siddet, "--kaynak", "nobet"], sure=40)
        if kod not in (0,):
            P.GUNLUK.info("nöbet: SENSEI duyurusu gitmedi (çıkış %s)", kod)


# SENSEI'de kalıcı nöbet göstergesi (2026-12-03; sahibinin sözü: "SENSEI de nöbette gözüne geçsin; … 'ev şu an nöbet kipinde'
# diye bir ibaresi de olsun"). Doğruluk kaynağı panel: durum değişince (aç, duraklat, sür, kapat, hareket) ve açıkken
# NOBET_SENSEI_ACIK_SN'de bir SÜRELİ durum gider (maestro-sensei-kip nobet …, kartsız dar yol); SENSEI ttl içinde yenilenmezse
# "nöbet durumu bilinmiyor" der (yanlışlıkla "nöbette" kalmaz). SENSEI çevrimdışıysa nöbet akışı etkilenmez: hata yutulur,
# çıkış kodu değişince günlüğe yazılır; son deneme başarısızsa yenileme sık sürer, SENSEI dönünce güncel durumu alır. SENSEI
# nöbet komutunu tanımıyorsa (eski sürüm: çıkış 2/127) eski duyuru yolu (nobet_sensei) kullanılır.
NOBET_SENSEI_ACIK_SN = 60.0
NOBET_SENSEI_KAPALI_SN = 900.0
NOBET_SENSEI_TTL = {"acik": 180, "duraklatildi": 180, "kapali": 2700}
NOBET_SENSEI = {"an": 0.0, "basari": None, "durum": None, "kod": None, "suruyor": False, "bekleyen": False, "eski": False}


def nobet_sensei_argv():
    n = NOBET
    d = n["durum"] if n["durum"] in NOBET_SENSEI_TTL else "kapali"
    argv = ["maestro-sensei-kip", "nobet", d, "--ttl", str(NOBET_SENSEI_TTL[d])]
    if d != "kapali":
        if n.get("baslangic"):
            argv += ["--bas", str(int(n["baslangic"]))]
        argv += ["--olay", str(int(n.get("olay") or 0))]
        if n.get("son_an"):
            argv += ["--son", str(int(n["son_an"]))]
        if d == "duraklatildi" and n.get("neden"):
            argv += ["--neden", tv_nobet.neden_metni(n["neden"])[:60]]
    return argv


async def nobet_sensei_bildir(duyuru=None):
    """SENSEI'ye güncel nöbet durumu. duyuru: (metin, şiddet) eski SENSEI için yedek duyuru. Sürerken gelen istek beklenir ve
    biten çağrı en güncel durumu bir kez daha yollar (sıra karışmaz). Döner: son çıkış kodu ya da None."""
    a = tv_nobet.ayar(P.ops_env())
    s = NOBET_SENSEI
    if not a["sensei"] or not sensei_var():
        return None
    if s["suruyor"]:
        s["bekleyen"] = True
        return None
    s["suruyor"] = True
    kod = None
    try:
        while True:
            s["bekleyen"] = False
            argv = nobet_sensei_argv()
            s["an"] = time.monotonic()
            kod, j, ek = await nobet_komut(argv, sure=45)
            onceki = s["kod"]
            s["kod"] = kod
            if kod == 0:
                s.update(basari=time.time(), durum=argv[2], eski=False)
                if onceki not in (0, None):
                    P.GUNLUK.info("nöbet: SENSEI yeniden ulaşılabilir; güncel durum gösteriliyor (%s)", argv[2])
            elif kod in (2, 127):
                s["eski"] = True
                if onceki != kod:
                    P.GUNLUK.info("nöbet: SENSEI nöbet göstergesini tanımıyor (çıkış %s); eski duyuru yolu", kod)
            elif onceki != kod:
                P.GUNLUK.info("nöbet: SENSEI'ye bildirilemedi (çıkış %s); nöbet sürer, SENSEI dönünce güncellenir", kod)
            if not s["bekleyen"]:
                break
    finally:
        s["suruyor"] = False
    if s["eski"] and duyuru:
        await nobet_sensei(*duyuru)
    return kod


def nobet_sensei_ozet():
    """maestro-tv-nobet durum: SENSEI nöbeti gösteriyor mu (son başarılı bildirim ttl içinde ve durum aynı)."""
    s = NOBET_SENSEI
    if not tv_nobet.ayar(P.ops_env())["sensei"]:
        return {"gosteriyor": False, "neden": "kapali_ayar"}
    if not sensei_var():
        return {"gosteriyor": False, "neden": "tanimsiz"}
    d = NOBET["durum"] if NOBET["durum"] in NOBET_SENSEI_TTL else "kapali"
    taze = s["basari"] is not None and time.time() - s["basari"] < NOBET_SENSEI_TTL.get(s["durum"] or "kapali", 180)
    o = {"gosteriyor": bool(taze and s["durum"] == d and d != "kapali"), "son_bildirim": tv_nobet.saat(s["basari"]) if s["basari"] else None,
         "durum": s["durum"], "cikis": s["kod"]}
    if s["eski"]:
        o["neden"] = "eski_surum"
    elif s["kod"] not in (0, None):
        o["neden"] = "ulasilamadi"
    return o


def nobet_uyar_izinli():
    """Telefon ve SENSEI uyarıları arası en az MAESTRO_NOBET_BILDIRIM_DK (Slack her olayda güncellenir)."""
    a = tv_nobet.ayar(P.ops_env())
    if time.time() - NOBET["bildirim_an"] < a["bildirim_dk"] * 60:
        return False
    NOBET["bildirim_an"] = time.time()
    return True


async def nobet_ac(kaynak=None):
    a = tv_nobet.ayar(P.ops_env())
    if NOBET["durum"] == "acik" and KAMERA.kip("nobet") is not None:
        return {"tamam": True, "cumle": tv_nobet.ZATEN_ACIK, "durum": "tamam"}
    if pi_modu():
        return await pi_nobet_ac(kaynak, a)
    ka, hata = await kamera_hazirla(kaynak, "Nöbet kipini açamadım")
    if hata:
        return {"tamam": False, "cumle": hata, "durum": "hata"}
    o = KAMERA.yeni("nobet", tv_ajani(), NOBET_OTURUM_SN)
    gelecek = asyncio.get_running_loop().create_future()
    NOBET["bekleyen"] = gelecek
    if not await kameraya(tv_nobet.istek_olayi(o.belirtec, a, ka["genislik"], ka["yukseklik"])):
        NOBET["bekleyen"] = None
        KAMERA.kapat("nobet")
        return {"tamam": False, "cumle": tv_nobet.ACAMADIM % tv_nobet.neden_metni("baglanti_yok"), "durum": "hata"}
    try:
        durum, neden = await asyncio.wait_for(gelecek, NOBET_BEKLE_SN)
    except asyncio.TimeoutError:
        durum, neden = "hata", "zaman_asimi"
    finally:
        NOBET["bekleyen"] = None
    if durum not in ("acik", "duraklatildi"):
        KAMERA.kapat("nobet")
        await kameraya(tv_kamera.kapat_olayi("nobet"))
        P.GUNLUK.warning("nöbet kipi açılamadı: %s", neden)
        return {"tamam": False, "cumle": tv_nobet.ACAMADIM % tv_nobet.neden_metni(neden), "durum": "hata", "neden": neden}
    an = time.time()
    NOBET.update(durum=durum, baslangic=an, olay=0, ilk_an=None, son_an=None, neden=neden if durum != "acik" else "", slack={},
                 durdu_bildirildi=False, kamera_yok_an=None, bildirim_an=0.0)
    nobet_kaydet()
    nobet_jsonl(tv_nobet.durum_satiri("acik", "", an))
    await nobet_yayinla()
    P.GUNLUK.info("nöbet kipi açıldı (duyarlılık %s, soğuma %s sn, arka plan %s)", a["duyarlilik"], a["soguma_sn"], a["arka"])
    P.masa_gorev(nobet_sensei_bildir(("Nöbet kipi açık", "bilgi")))
    if durum == "acik" and a["tv_ikaz"]:
        P.masa_gorev(nobet_tv_ikaz())
    if durum == "duraklatildi":
        return {"tamam": True, "cumle": "Nöbet kipini açtım ama şu an duraklatılmış: %s." % tv_nobet.neden_metni(neden), "durum": "kismen"}
    return {"tamam": True, "cumle": tv_nobet.acildi_cumlesi(), "durum": "tamam"}


NOBET_IKAZ_BEKLE_SN = 2.5     # soran cihaz televizyonsa onay cümlesi ("Nöbet kipi açıldı.") bitsin, ikaz üstüne binmesin


async def nobet_tv_ikaz(metin=None):
    """Nöbet açılınca televizyonun KENDİ hoparlöründen sesli ikaz (sahibin isteği, 2026-12-05): "Nöbet kipi devrede. Ev güvenlik
    sistemleri aktif." Onay cümlesi soran cihazdan söylenir (ses ucu taşınmaz); bu, televizyonda duyulan ayrı ikazdır. Ses
    üretilemez ya da televizyon sesi alamazsa yalnız günlüğe yazılır, nöbet etkilenmez. Döner: ses giden bağlantı sayısı."""
    metin = metin or tv_nobet.IKAZ
    await asyncio.sleep(NOBET_IKAZ_BEKLE_SN)
    if NOBET["durum"] != "acik":                      # bu arada kapandı ya da duraklatıldı
        return 0
    try:
        veri = await P.masa_ses_uret(metin, True)
    except Exception as h:
        P.GUNLUK.warning("nöbet ikazı seslendirilemedi: %s", str(h)[:120])
        return 0
    if not veri:
        P.GUNLUK.warning("nöbet ikazı seslendirilemedi (ses anahtarı yok ya da hata)")
        return 0
    n = 0
    for ws in P.tv_sayfa_baglantilari():
        if not P.baglanti_ses_alabilir(ws):
            continue
        try:
            if await P.ses_cifti(ws, {"t": "ses", "sira": -1, "boyut": len(veri), "masa": "soyle", "kod": "nobet_ikaz",
                                      "soz": metin[:400]}, veri):
                n += 1
        except Exception:
            pass
    P.GUNLUK.info("nöbet ikazı televizyonda söylendi: %d bağlantı", n)
    return n


KAPANIS_NEDENI = {"istek": "İstek üzerine kapatıldı.", "el_izni_kapali": "Televizyonun kamera izni merkezde kapatıldı."}


async def nobet_kapat(neden="istek"):
    if NOBET["durum"] == "kapali":
        return {"tamam": True, "cumle": tv_nobet.ZATEN_KAPALI, "durum": "tamam"}
    KAMERA.kapat("nobet")
    await kameraya(tv_kamera.kapat_olayi("nobet"))
    await pi_nobet_durdur()
    n = NOBET["olay"]
    NOBET.update(durum="kapali", neden="", durdu_bildirildi=False, kamera_yok_an=None)
    nobet_kaydet()
    nobet_jsonl(tv_nobet.durum_satiri("kapali", neden, time.time()))
    await nobet_yayinla()
    if NOBET.get("slack"):
        P.masa_gorev(nobet_slack())
    P.masa_gorev(nobet_sensei_bildir(("Nöbet kipi kapandı", "bilgi")))
    P.masa_gorev(P.bildir("Nöbet kipi kapandı", KAPANIS_NEDENI.get(neden, KAPANIS_NEDENI["istek"]), "nobet", zorla=True))   # kapanış sessiz kalmaz
    P.GUNLUK.info("nöbet kipi kapandı (%s; %d olay)", neden, n)
    return {"tamam": True, "cumle": tv_nobet.KAPANDI_OLAYLI % n if n else tv_nobet.KAPANDI, "durum": "tamam"}


async def nobet_sur():
    """Kamera bağlantısı yeniden geldi (uygulama yeniden başladı, panel yeniden başladı): nöbet isteği yeniden gider."""
    if NOBET["durum"] == "kapali" or pi_nobet_calisiyor() or pi_modu():   # Pi kamerasındaki nöbet televizyonun bağlantısına bağlı değil
        return                                           # (pi_modu: panel yeni başladı, Pi görevi birazdan sürer; TV'ye istek GİTMEZ)
    a = tv_nobet.ayar(P.ops_env())
    ka = tv_kamera.ayar(P.ops_env())
    o = KAMERA.kip("nobet") or KAMERA.yeni("nobet", tv_ajani(), NOBET_OTURUM_SN)
    if await kameraya(tv_nobet.istek_olayi(o.belirtec, a, ka["genislik"], ka["yukseklik"])):
        P.GUNLUK.info("nöbet isteği televizyona yeniden gönderildi")


async def nobet_durum_degisti(durum, neden):
    """Televizyonun bildirdiği nöbet durumu (açıkken): duraklama sahibine BİR KEZ bildirilir, sürünce not düşülür."""
    if NOBET["durum"] == "kapali":
        return
    if durum == "duraklatildi" and NOBET["durum"] != "duraklatildi":
        NOBET.update(durum="duraklatildi", neden=neden)
        nobet_kaydet()
        nobet_jsonl(tv_nobet.durum_satiri("duraklatildi", neden, time.time()))
        await nobet_yayinla()
        if not NOBET["durdu_bildirildi"]:
            NOBET["durdu_bildirildi"] = True
            m = tv_nobet.DURDU % tv_nobet.neden_metni(neden)
            P.GUNLUK.warning("nöbet kipi duraklatıldı: %s", neden)
            if tv_nobet.ayar(P.ops_env())["push"]:
                P.masa_gorev(P.bildir("Nöbet kipi durdu", m, "nobet", zorla=True))
            P.masa_gorev(nobet_slack())
        P.masa_gorev(nobet_sensei_bildir())
    elif durum == "acik" and NOBET["durum"] == "duraklatildi":
        NOBET.update(durum="acik", neden="", durdu_bildirildi=False)
        nobet_kaydet()
        nobet_jsonl(tv_nobet.durum_satiri("acik", "surdu", time.time()))
        await nobet_yayinla()
        P.GUNLUK.info("nöbet kipi yeniden çalışıyor")
        P.masa_gorev(nobet_slack())
        P.masa_gorev(nobet_sensei_bildir())


async def nobet_durumu(j):
    durum, neden = str(j.get("durum") or ""), str(j.get("neden") or "")[:60]
    g = NOBET.get("bekleyen")
    if g is not None and not g.done():
        g.set_result((durum, neden))
        return
    if pi_modu() or pi_nobet_calisiyor():
        # Kaynak Pi kamerası (2026-12-06): televizyon uygulamasının kendi kamerasıyla ilgili bildirimi nöbetin durumunu DEĞİŞTİRMEZ
        # (yeniden başlatmadan kalan bir nöbet isteği "kamera_yok" deyip 15 sn'de bir duraklat/sürdür döngüsü yapıyordu).
        if durum in ("duraklatildi", "hata") and NOBET["durum"] != "kapali":
            await kameraya(tv_kamera.kapat_olayi("nobet"))   # uygulamadaki artık isteği bitir
        return
    if durum in ("acik", "duraklatildi"):
        await nobet_durum_degisti(durum, neden)
    elif durum == "kapali" and NOBET["durum"] != "kapali" and neden not in ("istek",):
        if neden == "el_izni_kapali":                    # izin üst sınırdır: nöbet kapanır ve söylenir
            await nobet_kapat("el_izni_kapali")
        else:
            await nobet_durum_degisti("duraklatildi", neden or "kamera_koptu")
            P.masa_gorev(nobet_sur())
    elif durum == "hata":
        await nobet_durum_degisti("duraklatildi", neden)


def pi_nobet_calisiyor():
    g = NOBET_PI["gorev"]
    return g is not None and not g.done()


async def pi_nobet_ac(kaynak, a):
    """Nöbet Pi kamerasından: önce kamera gerçekten kare veriyor mu (vermiyorsa nöbet AÇILMAZ ve nedeni söylenir), sonra durum,
    bildirimler ve hareket görevi. Televizyondaki Nöbetçi görünümü yardımcıdır: açılamazsa nöbet yine açılır."""
    try:
        await pi_kare("nobet_deneme")
    except KameraHatasi as h:
        P.GUNLUK.warning("nöbet kipi açılamadı (Pi kamerası): %s", h.neden)
        return {"tamam": False, "cumle": tv_nobet.ACAMADIM % tv_kamera.neden_metni(h.neden), "durum": "hata", "neden": h.neden}
    if not P.tv_sayfa_baglantilari() or P.tv_ekran_kapali():
        try:
            ok, neden, _ = await asyncio.wait_for(P.tv_hazirla(kaynak), 45)
        except Exception as h:
            ok, neden = False, type(h).__name__
        if not ok:
            P.GUNLUK.warning("nöbet: televizyonda Nöbetçi görünümü açılamadı (%s); nöbet Pi kamerasından sürer", neden)
    an = time.time()
    KAMERA.yeni("nobet", None, NOBET_OTURUM_SN)
    NOBET.update(durum="acik", baslangic=an, olay=0, ilk_an=None, son_an=None, neden="", slack={},
                 durdu_bildirildi=False, kamera_yok_an=None, bildirim_an=0.0)
    nobet_kaydet()
    nobet_jsonl(tv_nobet.durum_satiri("acik", "", an))
    await nobet_yayinla()
    pi_nobet_baslat()
    P.GUNLUK.info("nöbet kipi açıldı (Pi kamerası; duyarlılık %s, soğuma %s sn)", a["duyarlilik"], a["soguma_sn"])
    P.masa_gorev(nobet_sensei_bildir(("Nöbet kipi açık", "bilgi")))
    if a["tv_ikaz"]:
        P.masa_gorev(nobet_tv_ikaz())
    return {"tamam": True, "cumle": tv_nobet.acildi_cumlesi(), "durum": "tamam"}


def pi_nobet_baslat():
    if not pi_nobet_calisiyor():
        NOBET_PI["gorev"] = asyncio.ensure_future(pi_nobet_gorevi())


async def pi_nobet_surdur():
    """Panel yeniden başlayınca (durum duraklatıldı/panel) nöbet Pi kamerasından sürer; ilk kare gelince "açık" olur."""
    if KAMERA.kip("nobet") is None:
        KAMERA.yeni("nobet", None, NOBET_OTURUM_SN)
    pi_nobet_baslat()
    P.GUNLUK.info("nöbet Pi kamerasından sürdürülüyor")


async def pi_nobet_durdur():
    g, NOBET_PI["gorev"] = NOBET_PI["gorev"], None
    if g is not None and not g.done() and g is not asyncio.current_task():
        g.cancel()
        try:
            await g
        except (asyncio.CancelledError, Exception):
            pass


async def pi_nobet_gorevi():
    """Hareket algılama: yakalamadan en son kare ~2 kare/sn küçük gri kareye çevrilir, bir öncekiyle farkı eşiği art arda aşarsa
    olay. Kamera 30 sn kare vermezse nöbet duraklar (BİR KEZ bildirilir); kare gelince kendiliğinden sürer."""
    y = pi_yakalayici()
    y.ac("nobet")
    a = tv_nobet.ayar(P.ops_env())
    algila = pi_kamera.HareketAlgila(a["duyarlilik"], a["soguma_sn"])
    aralik, son_no, sessiz_an = 1.0 / max(1.0, min(a["fps"], 2.0)), y.no, None
    onizleme_an = 0.0
    tepe, tepe_an = 0.0, time.monotonic()
    try:
        while NOBET["durum"] != "kapali":
            if await y.sonraki(son_no, 3.0):
                son_no, sessiz_an = y.no, None
                if NOBET["durum"] == "duraklatildi":
                    await nobet_durum_degisti("acik", "")
                try:
                    gri = await asyncio.to_thread(pi_kamera.gri_kucuk, y.son)
                except ValueError:
                    gri = None
                s = algila.isle(gri, time.monotonic()) if gri is not None else None
                tepe = max(tepe, algila.son_skor)
                if time.monotonic() - tepe_an >= 60.0:      # tanı: eşik ayarı için dakikada bir en yüksek hareket skoru
                    P.GUNLUK.info("nöbet: son 60 sn en yüksek hareket skoru %.4f (eşik %.4f, piksel %d)", tepe, algila.oran, algila.piksel)
                    tepe, tepe_an = 0.0, time.monotonic()
                if s:
                    await pi_nobet_olayi(y, s)
                if time.monotonic() - onizleme_an >= NOBET_ONIZLEME_SN:
                    onizleme_an = time.monotonic()
                    await pi_nobet_onizleme(y)
            else:
                sessiz_an = sessiz_an or time.monotonic()
                if time.monotonic() - sessiz_an > NOBET_KAMERA_YOK_SN and NOBET["durum"] == "acik":
                    await nobet_durum_degisti("duraklatildi", y.hata or "kamera_koptu")
            await asyncio.sleep(aralik)
    except asyncio.CancelledError:
        raise
    except Exception:
        P.GUNLUK.exception("Pi nöbet görevi")
    finally:
        y.birak("nobet")


NOBET_ONIZLEME_SN = 1.0       # televizyondaki Nöbetçi görünümünün köşe önizlemesi: saniyede bir küçük kare
NOBET_ONIZLEME_EN = 320


async def pi_nobet_onizleme(y):
    """Nöbetçi görünümündeki köşe önizlemesi (2026-12-06): kamera Pi'deyken kare televizyonun uygulamasından gelmez; panel
    küçük bir kareyi (320 px, yalnız açık televizyon sayfalarına, kaydedilmez) yollar. Ekran kapalıysa ya da sayfa yoksa atlanır."""
    baglar = list(P.tv_sayfa_baglantilari())
    if not baglar or P.tv_ekran_kapali() or not y.son:
        return 0
    try:
        veri = await asyncio.to_thread(pi_kamera.jpeg_temizle, y.son, 55, NOBET_ONIZLEME_EN)
    except ValueError:
        return 0
    import base64
    ileti = json.dumps({"t": "tv_nobet_kare", "kare": "data:image/jpeg;base64," + base64.b64encode(veri).decode()})
    n = 0
    for ws in baglar:
        try:
            await ws.send_str(ileti)
            n += 1
        except Exception:
            pass
    return n


async def pi_nobet_olayi(y, s):
    """Hareket: olay kaydı ve bildirim zinciri nobet_olayi'nda (televizyon yoluyla aynı); olay kareleri 1 sn arayla 3 adet."""
    o = KAMERA.kip("nobet") or KAMERA.yeni("nobet", None, NOBET_OTURUM_SN)
    olay = secrets.token_hex(6)
    await nobet_olayi(None, {"olay": olay, "skor": s["skor"], "bolgeler": []})
    if olay in o.olaylar:
        P.masa_gorev(pi_nobet_kareleri(olay, o, y))


async def pi_nobet_kareleri(olay, o, y):
    kalite = tv_nobet.ayar(P.ops_env())["kalite"]
    for sira in (1, 2, 3):
        if sira > 1:
            await asyncio.sleep(NOBET_PI_KARE_SN)
        if NOBET["durum"] == "kapali" or not y.son:
            return
        try:
            veri = await asyncio.to_thread(pi_kamera.jpeg_temizle, y.son, kalite)
        except ValueError:
            continue
        await nobet_karesi(o, (olay, sira), veri)


async def nobet_olayi(ws, j):
    """Uygulamanın hareket olayı (tv_nobet_olay): yalnız nöbet açıkken ve geçerli olay kimliğiyle kaydedilir."""
    o = KAMERA.kip("nobet")
    olay = str(j.get("olay") or "")
    if o is None or NOBET["durum"] == "kapali" or not tv_kamera.OLAY_RE.fullmatch(olay) or olay in o.olaylar:
        return
    an = time.time()
    skor = j.get("skor") if isinstance(j.get("skor"), (int, float)) else 0
    o.olaylar[olay] = {"an": an, "kareler": [], "skor": skor}
    while len(o.olaylar) > 50:
        o.olaylar.pop(next(iter(o.olaylar)))
    NOBET["olay"] += 1
    NOBET["ilk_an"] = NOBET["ilk_an"] or an
    NOBET["son_an"] = an
    if NOBET["durum"] == "duraklatildi":           # olay geldiyse kamera çalışıyor demektir
        NOBET.update(durum="acik", neden="", durdu_bildirildi=False)
    nobet_kaydet()
    nobet_jsonl(tv_nobet.olay_satiri(olay, an, skor, j.get("bolgeler") if isinstance(j.get("bolgeler"), list) else []))
    await nobet_yayinla(hareket=True)
    P.GUNLUK.warning("nöbet: hareket (olay %d, skor %.2f)", NOBET["olay"], float(skor))
    a = tv_nobet.ayar(P.ops_env())
    izinli = nobet_uyar_izinli()
    if izinli and a["push"]:
        P.masa_gorev(P.bildir("Nöbet: " + sese_hazirla.kucuk_bas(tv_nobet.HAREKET), "%s · %s" % (tv_nobet.saat(an), tv_nobet.KAMERA_ADI), "nobet", zorla=True))
    # SENSEI: her harekette durum (son hareket anı artınca SENSEI kısa tepki verir); eski SENSEI'ye sınırlı duyuru
    P.masa_gorev(nobet_sensei_bildir(("%s · %s" % (tv_nobet.HAREKET, tv_nobet.saat(an)), "uyari") if izinli else None))
    P.masa_gorev(nobet_slack())                   # metin hemen; ilk kare gelince iş parçacığına görsel


async def nobet_karesi(o, ek, govde):
    olay, sira = ek
    a = tv_nobet.ayar(P.ops_env())
    d = os.path.join(a["dizin"], "kareler")
    ad = tv_nobet.kare_adi(olay, sira)
    yol = os.path.join(d, ad)

    def yaz():
        os.makedirs(d, mode=0o700, exist_ok=True)
        fd = os.open(yol, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(govde)
    try:
        await asyncio.to_thread(yaz)
    except OSError as h:
        P.GUNLUK.warning("nöbet karesi yazılamadı: %s", h)
        return P.web.Response(status=500, text="yazılamadı")
    o.olaylar[olay]["kareler"].append(ad)
    nobet_jsonl(tv_nobet.kare_satiri(olay, ad, time.time()))
    if sira == 1:
        P.masa_gorev(nobet_slack(gorsel=yol, yorum="%s · hareket" % time.strftime("%H:%M:%S", time.localtime(o.olaylar[olay]["an"]))))
    return P.web.json_response({"tamam": True})


def nobet_temizle():
    """Saklama süresini aşan kareler silinir, kayıt dosyası kısalır (MAESTRO_NOBET_SAKLA_GUN)."""
    a = tv_nobet.ayar(P.ops_env())
    d = os.path.join(a["dizin"], "kareler")
    n = 0
    try:
        dosyalar = [(f, os.path.getmtime(os.path.join(d, f))) for f in os.listdir(d)]
    except OSError:
        dosyalar = []
    for f in tv_nobet.silinecekler(dosyalar, time.time(), a["sakla_gun"]):
        try:
            os.remove(os.path.join(d, f))
            n += 1
        except OSError:
            pass
    y = os.path.join(a["dizin"], "olaylar.jsonl")
    try:
        with open(y, encoding="utf-8") as f:
            satirlar = f.readlines()
        sinir = time.time() - a["sakla_gun"] * 86400
        kalan = [s for s in satirlar if _satir_an(s) >= sinir]
        if len(kalan) != len(satirlar):
            with open(y + ".tmp", "w", encoding="utf-8") as f:
                f.writelines(kalan)
            os.replace(y + ".tmp", y)
    except OSError:
        pass
    if n:
        P.GUNLUK.info("nöbet: %d eski kare silindi (%g günden eski)", n, a["sakla_gun"])
    return n


def _satir_an(s):
    try:
        return float(json.loads(s).get("an") or 0)
    except (ValueError, AttributeError, TypeError):
        return 0.0


async def nobet_denetle():
    s = NOBET_SENSEI
    if not s["suruyor"] and tv_nobet.ayar(P.ops_env())["sensei"]:
        aralik = NOBET_SENSEI_ACIK_SN if (NOBET["durum"] != "kapali" or s["kod"] not in (0,)) else NOBET_SENSEI_KAPALI_SN
        if s["eski"]:
            aralik = NOBET_SENSEI_KAPALI_SN          # eski SENSEI: sık denemenin anlamı yok
        if time.monotonic() - s["an"] >= aralik or s["an"] == 0.0:
            s["an"] = time.monotonic()
            P.masa_gorev(nobet_sensei_bildir())
    if NOBET["durum"] != "kapali" and pi_nobet_calisiyor():
        NOBET["kamera_yok_an"] = None                    # Pi kamerasındaki nöbetin sağlığını kendi görevi izler
    elif NOBET["durum"] != "kapali" and pi_modu():
        await pi_nobet_surdur()                          # panel yeniden başladı: nöbet Pi kamerasından sürer
    elif NOBET["durum"] != "kapali":
        if kamera_baglantisi() is None:
            if NOBET["kamera_yok_an"] is None:
                NOBET["kamera_yok_an"] = time.monotonic()
            elif time.monotonic() - NOBET["kamera_yok_an"] > NOBET_KAMERA_YOK_SN and NOBET["durum"] == "acik":
                await nobet_durum_degisti("duraklatildi", "baglanti_yok")
        else:
            NOBET["kamera_yok_an"] = None
    if time.monotonic() - NOBET["temizlik_an"] > NOBET_TEMIZLIK_SN:
        NOBET["temizlik_an"] = time.monotonic()
        await asyncio.to_thread(nobet_temizle)


async def nobet_kayitlari_ac():
    a = tv_nobet.ayar(P.ops_env())
    olaylar = await asyncio.to_thread(nobet_olaylari)
    pencere_ac(tv_nobet.pencere_ogesi(olaylar, NOBET["durum"], NOBET["baslangic"], a["sakla_gun"]))
    if not olaylar:
        return {"tamam": True, "cumle": "Kayıtlı nöbet olayı yok; konsolda boş listeyi açtım.", "durum": "tamam"}
    return {"tamam": True, "cumle": "Nöbet kayıtlarını konsolda açtım; %d olay." % len(olaylar), "durum": "tamam"}


async def nobet_ozet():
    olaylar = await asyncio.to_thread(nobet_olaylari, 1)
    if NOBET["durum"] != "kapali" and NOBET["baslangic"]:
        olaylar = [o for o in olaylar if o["an"] >= NOBET["baslangic"]]
    return {"tamam": True, "cumle": tv_nobet.ozet_cumlesi(NOBET["durum"], olaylar, baslangic=NOBET["baslangic"]),
            "durum": "tamam", "nobet": NOBET["durum"], "olay": len(olaylar), "sensei": nobet_sensei_ozet()}


async def api_tv_nobet(req):
    """POST /api/tv-nobet {islem: ac|kapat|durum|olaylar}: maestro-tv-nobet (yerel; kartsız dar yol)."""
    if not P.yerel_istek(req):
        return P.web.json_response({"tamam": False, "neden": "yalnız yerel"}, status=403)
    try:
        j = await req.json()
    except Exception:
        j = {}
    islem = str((j if isinstance(j, dict) else {}).get("islem") or "")
    if islem == "ac":
        s = await nobet_ac(None)
    elif islem == "kapat":
        s = await nobet_kapat()
    elif islem == "durum":
        s = await nobet_ozet()
    elif islem == "olaylar":
        s = await nobet_kayitlari_ac()
        s["olaylar"] = [{"an": o["an"], "kareler": o["kareler"]} for o in (await asyncio.to_thread(nobet_olaylari))[-20:]]
    else:
        return P.web.json_response({"tamam": False, "neden": "islem ac, kapat, durum ya da olaylar olmalı"}, status=400)
    return P.web.json_response(s, status=200 if s.get("tamam") else 409)


async def api_nobet_kayitlar(req):
    """POST /api/tv/nobet/ac-kayitlar: konsoldaki rozete tıklayınca "nöbet kayıtları" penceresi açılır."""
    iddia, neden = await P.erisim_dogrula(req)
    if not iddia:
        return P.web.json_response({"tamam": False, "neden": neden}, status=403)
    return P.web.json_response(await nobet_kayitlari_ac())


async def api_nobet_kare(req):
    """POST /api/tv/nobet/kare {ad}: konsolun nöbet kayıtları penceresindeki kare (sahibin doğrulanmış isteği)."""
    iddia, neden = await P.erisim_dogrula(req)
    if not iddia:
        return P.web.json_response({"tamam": False, "neden": neden}, status=403)
    try:
        j = await req.json()
    except Exception:
        j = {}
    ad = str((j if isinstance(j, dict) else {}).get("ad") or "")
    if not tv_nobet.KARE_ADI_RE.fullmatch(ad):
        return P.web.Response(status=404, text="yok")
    yol = os.path.join(nobet_dizin(), "kareler", ad)
    if not os.path.isfile(yol):
        return P.web.Response(status=404, text="yok")
    return P.web.FileResponse(yol, headers={"Content-Type": "image/jpeg", "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})


# ---------------------------------------------------------------------------------------------------- televizyonun iletileri
# Televizyondan panele gelebilen yeni iletiler (dar): TV sayfası yalnız SAYFA_GELEN'i, uygulamanın yerli kamera bağlantısı
# yalnız KAMERA_GELEN'i gönderebilir. Gerisi tv_kipi kuralına (yok sayılır) düşer.
SAYFA_GELEN = frozenset({"tv_pano_durum", "tv_pencere_kapat"})
KAMERA_GELEN = frozenset({"tv_kamera_durum", "tv_nobet_olay"})


async def masa_ileti(ws, j):
    """True: ileti burada işlendi (panel başka bakmaz)."""
    t = j.get("t")
    if getattr(ws, "tv_kamera", False):              # yerli kamera bağlantısı: yalnız KAMERA_GELEN (gerisi sessizce yok sayılır)
        if t == "tv_kamera_durum":
            await kamera_durumu(ws, j)
        elif t == "tv_nobet_olay":
            await nobet_olayi(ws, j)
        return True
    if tv_kipi.tv_sayfasi(ws) and t in SAYFA_GELEN:
        if t == "tv_pano_durum":                       # sayfa panoyu kumandayla kapattı ya da dönerken değiştirdi
            uid = j.get("uid")
            if j.get("acik") is False:
                if PANO["uid"]:
                    P.GUNLUK.info("Grafana panosu televizyonda kumandayla kapatıldı")
                PANO.update(uid=None, dondur=False, an=time.time())
            elif isinstance(uid, str) and tv_pano.UID_RE.fullmatch(uid):
                PANO.update(uid=uid, an=time.time())
        elif t == "tv_pencere_kapat":
            await pencere_kapat(str(j.get("id") or "")[:24], bool(j.get("hepsi")))
        return True
    return False


async def pencere_kapat(kimlik, hepsi=False):
    """Kumandadan "pencereyi kapat" (TV sayfası; 2026-12-02): konsoldaki pencere de kapanır (pano konsolun kümesini yansıtır)."""
    if hepsi:
        P.pencereleri_unut()
        await P.OTURUM.yayinla({"t": "pencere_kapat", "hepsi": True}, kaydet=False)
        await P.tv_gosterim_kapat(neden="kumanda")
        P.GUNLUK.info("kumanda: bütün gösterim pencereleri kapatıldı")
        return
    if not kimlik or kimlik not in P.PENCERELER:
        return
    P.pencereyi_unut(kimlik)
    await P.OTURUM.yayinla({"t": "pencere_kapat", "id": kimlik}, kaydet=False)
    await P.tv_gosterim_kapat(kimlik, neden="kumanda")
    P.GUNLUK.info("kumanda: gösterim penceresi kapatıldı: %s", kimlik)


# ---------------------------------------------------------------------------------------------------- hızlı yol
async def hizli(e, kaynak):
    """Bu modülün niyetleri: sonuç sözlüğü ({"cumle", "durum"}) ya da None (başkasının niyeti)."""
    n, a = e["niyet"], e.get("arg") or {}
    if n == "nobet":
        i = a.get("islem")
        if i == "durum" and a.get("baglam") and NOBET["durum"] == "kapali" and not NOBET["son_an"]:
            return {"devret": True, "neden": "nobet_yok"}    # "bir şey oldu mu": nöbet hiç açılmadıysa başka anlam
        s = await (nobet_ac(kaynak) if i == "ac" else nobet_kapat() if i == "kapat" else nobet_kayitlari_ac() if i == "olaylar"
                   else nobet_ozet())
        return {"cumle": s["cumle"], "durum": s.get("durum") or "tamam"}
    if n == "kamera":
        i = a.get("islem")
        if i == "goruntu":
            s = await kamera_goruntu(kaynak, goster=True)
        elif i == "canli":
            s = await kamera_canli(kaynak)
        else:
            s = {"cumle": tv_kamera.CANLI_KAPAT_CUMLE if await kamera_canli_kapat() else tv_kamera.CANLI_YOK_CUMLE, "durum": "tamam"}
        return {"cumle": s["cumle"], "durum": s.get("durum") or "tamam"}
    if n == "grafana_pano":
        s = await pano_islem(a.get("islem") or "ac", a.get("ad") or "", kaynak)
        if s.get("durum") == "bilinmiyor":
            return {"devret": True, "neden": "pano_bilinmiyor"}
        return {"cumle": s["cumle"], "durum": s.get("durum") or "tamam"}
    return None


DONGU_SN = 5.0


async def dongu():
    """Panelin görevi (basla): DONGU_SN'de bir denetim."""
    while True:
        await asyncio.sleep(DONGU_SN)
        try:
            await denetle()
        except asyncio.CancelledError:
            raise
        except Exception:
            P.GUNLUK.exception("TV ikinci aşama denetimi")


async def denetle():
    """Canlı görüntü: izleyen yoksa ya da süre dolduysa kapanır."""
    o = KAMERA.kip("canli")
    if o is not None and time.monotonic() - o.son_izleme > tv_kamera.ayar(P.ops_env())["izleyici_sn"]:
        await kamera_canli_kapat("izleyen_yok")
    for o in KAMERA.suresi_dolanlar():
        if o.kip == "canli":
            await kamera_canli_kapat("sure_doldu")
    await nobet_denetle()


async def pencere_kapandi(kimlik):
    """Konsolda pencere kapandı (api_pencere_kapat kancası): canlı pencere kapanınca kamera da kapanır."""
    if kimlik == CANLI_PENCERE or kimlik is None:
        await kamera_canli_kapat("pencere", pencere=False)


async def kapat():
    if GRAFANA is not None:
        await GRAFANA.kapat()
