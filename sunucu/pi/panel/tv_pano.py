# -*- coding: utf-8 -*-
"""Grafana panoları televizyonda (TV ikinci aşama, 2026-12-02).

Panel, Grafana'ya (MAESTRO_TV_GRAFANA_ADRES) yalnız-okuma bir hizmet hesabının belirteciyle (Viewer; TV_GRAFANA_TOKEN)
bağlanır ve televizyona `/masa/tv/grafana/...` altında TERS VEKİL olarak sunar.
Belirteç televizyona hiç gitmez (yalnız panelden Grafana'ya giden isteğin başlığında). Televizyon masa tünelinden gelir
(uygulamanın yerel vekili → merkez /pwa/ajan/masa/* → panel); yol ve sorgu kuralları tünelinkiyle aynıdır (TunelKurallari).

Neler geçer (gerisi 404, günlüğe yazılır):
  - GET /d/<uid>[/<ad>]: yalnız izinli pano kimlikleri (MAESTRO_TV_GRAFANA_PANOLAR; boşsa özellik kapalı).
    Grafana'nın sayfası yeniden yazılır (sayfa_yaz): satır içi betikler (bootData) panelin sunduğu dış betiğe taşınır (vekilin
    içerik politikası satır içi betiğe izin vermez), <base> göreli yapılır ve önyükleme betiği Grafana'ya alt yolu
    (appSubUrl = televizyonun gizli önekli /masa/tv/grafana kökü) sayfanın kendi adresinden bildirir. Grafana Live
    (WebSocket) kapatılır: tünel WebSocket'i yalnız /ws'de geçirir; panolar `refresh` ile yenilenir.
  - GET /public/...: Grafana'nın durağan dosyaları (veri yok).
  - GET API_GET kalıpları: pano tanımı (yalnız izinli kimlikler), kütüphane panelleri, açıklamalar (yalnız izinli pano),
    kullanıcı tercihleri, eklenti ayarları, veri kaynağı tanımı gibi panonun açılması için gerekenler. Arama, klasör listesi,
    yönetim, kullanıcılar, kuruluşlar, uyarı kuralları YOK.
  - POST /api/ds/query: yalnız izinli veri kaynaklarına (zabbix) sorgu; sorgu sayısı ve gövde sınırlı. POST
    /api/frontend-metrics gibi zararsız istatistik çağrıları Grafana'ya gitmez, panel 204 döner.
Kiosk kipi: televizyon `d/<uid>?kiosk&refresh=1m` açar (sorgu tünel harfleriyle). Hizmet hesabı Viewer olduğu için Grafana'da
yazma zaten yok; vekil ayrıca pano ve veri kaynağı sınırı koyar.

Saf işlevler + aiohttp işleyicisi (isle). panel.py küçük kancalarla kullanır ("Grafana TV" yorumlu).
"""
import asyncio
import hashlib
import json
import re
import time

import hizli
import masa

KOK = "/masa/tv/grafana"
# İzinli panolar (MAESTRO_TV_GRAFANA_PANOLAR): [(uid, ad, sözler)]; sıra "panoları sırayla döndür" sırasıdır. ayar() ayarın ham
# metni değişince üçünü birden yeniden kurar. PANO_EK: panoya özel Grafana sorgu eki (ör. tek ekrana tasarlanmış panoda
# "autofitpanels": Grafana'nın ızgarası sabit satır yüksekliği kullanır, ölçeği tutmayan televizyonda paneller sığdırılır).
PANOLAR, PANO_AD, PANO_EK, _PANO_HAM = [], {}, {}, None
VERI_KAYNAKLARI = frozenset({"zabbix", "__expr__"})
UID_RE = re.compile(r"[A-Za-z0-9_-]{1,40}")
EK_RE = re.compile(r"[A-Za-z0-9_.&=-]{1,80}")            # yalnız tünelin geçirdiği sorgu harfleri
SORGU_EN_COK = 40
GOVDE_EN_COK = 256 * 1024
YENILE_VARSAYILAN = "1m"
DONDUR_SN_VARSAYILAN = 60

# Grafana'nın panoyu açarken yaptığı okuma istekleri (GET; yol Grafana köküne göre). "uid" grubu varsa izinli pano olmalı.
API_GET = [
    re.compile(r"/api/dashboards/uid/(?P<uid>[A-Za-z0-9_-]{1,40})"),
    re.compile(r"/apis/dashboard\.grafana\.app/[a-z0-9]{1,16}/namespaces/[A-Za-z0-9_-]{1,40}/dashboards/(?P<uid>[A-Za-z0-9_-]{1,40})(?:/dto)?"),
    re.compile(r"/api/library-elements/[A-Za-z0-9_-]{1,64}"),
    re.compile(r"/api/annotations"),                          # sorgudaki dashboardUID ayrıca denetlenir
    re.compile(r"/api/user"), re.compile(r"/api/user/preferences"), re.compile(r"/api/user/orgs"), re.compile(r"/api/user/teams"),
    re.compile(r"/api/user/stars"),
    re.compile(r"/api/org/preferences"),
    re.compile(r"/api/frontend/settings"),
    re.compile(r"/api/plugins/[A-Za-z0-9_-]{1,80}/settings"),
    re.compile(r"/api/plugins/[A-Za-z0-9_-]{1,80}/resources/[A-Za-z0-9_/-]{1,80}"),
    re.compile(r"/api/datasources/uid/(?P<ds>[A-Za-z0-9_-]{1,40})"),
    re.compile(r"/api/datasources/uid/(?P<ds>[A-Za-z0-9_-]{1,40})/health"),
    re.compile(r"/api/access-control/user/actions"),
    re.compile(r"/api/folders/[A-Za-z0-9_-]{1,40}"),
    re.compile(r"/apis/folder\.grafana\.app/[a-z0-9]{1,16}/namespaces/[A-Za-z0-9_-]{1,40}/folders/[A-Za-z0-9_-]{1,40}(?:/parents|/counts|/access)?"),
    re.compile(r"/apis/[a-z]{1,40}\.grafana\.app/?(?:[a-z0-9]{1,16}/?)?"),          # API keşfi (kaynak listesi; veri yok)
    re.compile(r"/apis/preferences\.grafana\.app/[a-z0-9]{1,16}/namespaces/[A-Za-z0-9_-]{1,40}/preferences/merged"),
    re.compile(r"/ofrep/v1/evaluate/flags(?:/[A-Za-z0-9_.-]{1,80})?"),
    re.compile(r"/api/health"), re.compile(r"/api/login/ping"),
    re.compile(r"/api/search/sorting"),
    re.compile(r"/api/dashboards/uid/(?P<uid>[A-Za-z0-9_-]{1,40})/public-dashboards"),
    re.compile(r"/apis/features\.grafana\.app/[A-Za-z0-9_/.-]{1,120}"),
    re.compile(r"/apis/iam\.grafana\.app/[a-z0-9]{1,16}/namespaces/[A-Za-z0-9_-]{1,40}/display"),
    re.compile(r"/api/news"),
    re.compile(r"/api/gnet/plugins/[A-Za-z0-9_-]{1,80}"),
]
# Grafana'ya gitmeyen, panelin kendisinin "yok/boş" dediği zararsız istekler (istatistik, uyarı sayacı...).
YEREL_BOS = [re.compile(r"/api/frontend-metrics"), re.compile(r"/api/ma/events"), re.compile(r"/api/live/.*"),
             re.compile(r"/api/prometheus/grafana/api/v1/rules"), re.compile(r"/api/alertmanager/.*"),
             re.compile(r"/api/user/helpflags/.*"), re.compile(r"/api/search"), re.compile(r"/api/playlists.*"),
             re.compile(r"/api/user/auth-tokens.*"), re.compile(r"/api/usage/.*")]


def bos_govde(yol):
    """YEREL_BOS isteğine Grafana'nın BEKLEDİĞİ biçimde boş yanıt (2026-12-05): gövdesiz 204, uyarı katmanında "Cannot read
    properties of undefined (reading 'groups')" hatasını ekrana basıyordu (kural listesi yanıtında data.groups aranır).
    None: gövdesiz 204 kalır (istatistik, yardım bayrakları...)."""
    if yol == "/api/prometheus/grafana/api/v1/rules":
        return {"status": "success", "data": {"groups": [], "totals": {}}}
    if yol.startswith("/api/alertmanager/") or yol == "/api/search" or yol.startswith("/api/playlists"):
        return []
    return None


def _al(o, k, v=""):
    return str((o or {}).get(k, v) or "")          # o: panel.ops_env() (ayar.harita: konsol, ops.env ve ortam birleşik)


def _duz(s):
    return " ".join(hizli.duzle(s)[0])


def pano_coz(ham):
    """MAESTRO_TV_GRAFANA_PANOLAR → [(uid, ad, (söz…), ek)]. JSON listesi [{"uid", "ad", "sozler": […], "ek"}] ya da yalnız
    virgüllü uid listesi. uid'si geçersiz öğe atlanır; sözler hızlı yolun düzlemesinden geçer ("Özet" = "ozet")."""
    ham = str(ham or "").strip()
    if ham.startswith("["):
        try:
            l = json.loads(ham)
        except (ValueError, RecursionError):
            return []
    else:
        l = [{"uid": u.strip()} for u in ham.split(",")]
    sonuc = []
    for x in l:
        uid = x.get("uid") if isinstance(x, dict) else None
        if not isinstance(uid, str) or not UID_RE.fullmatch(uid) or any(uid == u for u, _, _, _ in sonuc):
            continue
        ad = " ".join(str(x.get("ad") or uid).split())[:60]
        sozler = x.get("sozler") if isinstance(x.get("sozler"), list) else []
        ek = x.get("ek") if isinstance(x.get("ek"), str) and EK_RE.fullmatch(x["ek"]) else ""
        sonuc.append((uid, ad, tuple(filter(None, (_duz(s) for s in sozler if isinstance(s, str)))), ek))
    return sonuc


def _panolari_kur(ham):
    global PANOLAR, PANO_AD, PANO_EK, _PANO_HAM
    if ham != _PANO_HAM:
        l = pano_coz(ham)
        PANOLAR, PANO_AD, PANO_EK, _PANO_HAM = [x[:3] for x in l], {x[0]: x[1] for x in l}, {x[0]: x[3] for x in l if x[3]}, ham
    return tuple(PANO_AD)


def ayar(o=None):
    """Ayar sözlüğü → {"adres", "panolar", "yenile", "dondur_sn", "acik"}.
    MAESTRO_TV_GRAFANA=0 özelliği kapatır; MAESTRO_TV_GRAFANA_ADRES (yalnız https) ya da MAESTRO_TV_GRAFANA_PANOLAR (pano_coz)
    boşsa özellik kapalıdır; MAESTRO_TV_GRAFANA_YENILE (Grafana refresh, ör. 1m); MAESTRO_TV_GRAFANA_DONDUR_SN (sırayla döndürme aralığı)."""
    panolar = _panolari_kur(_al(o, "MAESTRO_TV_GRAFANA_PANOLAR"))
    yenile = _al(o, "MAESTRO_TV_GRAFANA_YENILE", YENILE_VARSAYILAN).strip()
    if not re.fullmatch(r"\d{1,3}[smh]", yenile):
        yenile = YENILE_VARSAYILAN
    try:
        dondur = max(15, min(3600, int(float(_al(o, "MAESTRO_TV_GRAFANA_DONDUR_SN", str(DONDUR_SN_VARSAYILAN))))))
    except ValueError:
        dondur = DONDUR_SN_VARSAYILAN
    try:
        olcek = max(25, min(100, int(_al(o, "MAESTRO_TV_GRAFANA_OLCEK", str(OLCEK_VARSAYILAN)))))
    except ValueError:
        olcek = OLCEK_VARSAYILAN
    adres = _al(o, "MAESTRO_TV_GRAFANA_ADRES").rstrip("/")
    if not re.fullmatch(r"https://[A-Za-z0-9.-]{1,120}(?::\d{1,5})?", adres):
        adres = ""
    return {"adres": adres, "panolar": panolar, "yenile": yenile, "dondur_sn": dondur, "olcek": olcek,
            "acik": bool(adres and panolar) and masa.acik_mi(_al(o, "MAESTRO_TV_GRAFANA"), True),
            "gunluk": masa.acik_mi(_al(o, "MAESTRO_TV_GRAFANA_GUNLUK"), False)}


def pano_listesi(panolar, yenile=None):
    """İzinli panolar → [{"uid", "ad"}] (bilinmeyen uid'nin adı uid'dir); yenile verilirse her birinin kiosk adresi de."""
    return [dict({"uid": u, "ad": PANO_AD.get(u, u)}, **({"adres": kiosk_adresi(u, yenile)} if yenile else {})) for u in panolar]


def pano_bul(soz, panolar):
    """Sözdeki pano adı ("özet", "topoloji panosu", "NOC") → uid ya da None. Düzleme hızlı yolunkiyle aynı (Türkçe harf → ASCII)."""
    n = _duz(soz)
    n = re.sub(r"^(?:grafana(?:daki)? |grafanadan )", "", n)
    if not n:
        return None
    if n in panolar:
        return n
    for u, ad, takma in PANOLAR:
        if u not in panolar:
            continue
        adlar = set(takma) | {_duz(ad), u.replace("-", " ")}
        if n in adlar or n.rstrip("i") in adlar or (n.endswith("u") and n[:-1] in adlar):
            return u
    return None


# Grafana 12+ kiosk kipinde zaman seçici ve değişkenler yine görünür; televizyonda gizlenir (sorgu tünel harfleriyle).
KIOSK_EK = "_dash.hideTimePicker&_dash.hideVariables&_dash.hideLinks"
# Grafana görünümünün ölçeği (yüzde; uygulama setInitialScale): 50 → 1920x1080 ekranda 1920 CSS px (panolar masaüstü düzeninde,
# TV özeti tasarlandığı boyutta). MAESTRO_TV_GRAFANA_OLCEK ile değişir (100: 960 CSS px).
OLCEK_VARSAYILAN = 50


def kiosk_adresi(uid, yenile=YENILE_VARSAYILAN):
    """Televizyonun açacağı göreli adres (sayfanın tabanına göre): masa/tv/grafana/d/<uid>?kiosk&refresh=1m&…."""
    ek = PANO_EK.get(uid)
    return "masa/tv/grafana/d/%s?kiosk&refresh=%s&%s%s" % (uid, yenile, KIOSK_EK, ("&" + ek) if ek else "")


# ---------------------------------------------------------------------------------------------------- istek kararı
def _sorgu(sorgu):
    d = {}
    for p in str(sorgu or "").split("&"):
        if not p:
            continue
        k, _, v = p.partition("=")
        d.setdefault(k, v)
    return d


def karar(yontem, yol, sorgu, panolar):
    """Televizyonun Grafana isteği (yol: /masa/tv/grafana'dan sonrası, "/" ile) → (tür, ek):
      ("sayfa", uid)      pano sayfası (yeniden yazılır)
      ("boot", ad)        panelin önyükleme betiği
      ("gec", None)       Grafana'ya olduğu gibi (GET/HEAD)
      ("sorgu", None)     POST /api/ds/query (gövde ayrıca denetlenir)
      ("bos", None)       panel 204/boş döner (Grafana'ya gitmez)
      ("red", neden)      404"""
    if not isinstance(yol, str) or not yol.startswith("/") or ".." in yol or "//" in yol:
        return "red", "yol"
    m = re.fullmatch(r"/d/(?P<uid>[A-Za-z0-9_-]{1,40})(?:/[A-Za-z0-9_-]{1,120})?", yol)
    if m:
        if yontem not in ("GET", "HEAD"):
            return "red", "yontem"
        return ("sayfa", m.group("uid")) if m.group("uid") in panolar else ("red", "pano_izinli_degil")
    m = re.fullmatch(r"/_maestro/(?P<ad>boot-[0-9a-f]{16})\.js", yol)
    if m:
        return ("boot", m.group("ad")) if yontem in ("GET", "HEAD") else ("red", "yontem")
    if yol == "/_maestro/olay":                             # önyükleme betiğinin tanı olayı (hata, yükleme süresi; 2026-12-03)
        return ("olay", None) if yontem == "POST" else ("red", "yontem")
    for k in YEREL_BOS:
        if k.fullmatch(yol):
            return "bos", None
    if yol.startswith("/public/") and re.fullmatch(r"/public/[A-Za-z0-9._~/-]{1,240}", yol):
        return ("gec", None) if yontem in ("GET", "HEAD") else ("red", "yontem")
    if yol == "/api/ds/query":
        return ("sorgu", None) if yontem == "POST" else ("red", "yontem")
    if yol == "/ofrep/v1/evaluate/flags" and yontem == "POST":   # özellik bayrakları (OpenFeature; okuma, gövde: bağlam)
        return "bayrak", None
    m = re.fullmatch(r"/api/datasources/uid/(?P<ds>[A-Za-z0-9_-]{1,40})/resources/zabbix-api", yol)
    if m and yontem == "POST":                               # Zabbix eklentisinin okuma çağrıları (yalnız *.get; gövde denetlenir)
        return ("zabbix", None) if m.group("ds") in VERI_KAYNAKLARI else ("red", "veri_kaynagi")
    if yontem not in ("GET", "HEAD"):
        return "red", "yontem"
    for k in API_GET:
        m = k.fullmatch(yol)
        if not m:
            continue
        g = m.groupdict()
        if g.get("uid") and g["uid"] not in panolar:
            return "red", "pano_izinli_degil"
        if g.get("ds") and g["ds"] not in VERI_KAYNAKLARI:
            return "red", "veri_kaynagi"
        if yol == "/api/annotations":
            s = _sorgu(sorgu)
            if s.get("dashboardUID") and s["dashboardUID"] not in panolar:
                return "red", "pano_izinli_degil"
        return "gec", None
    return "red", "izin_listesinde_degil"


ZABBIX_OKUMA = re.compile(r"(?:[a-z]{1,40}\.get|apiinfo\.version)")


def zabbix_denetle(govde):
    """Zabbix eklentisinin kaynak çağrısı (POST .../resources/zabbix-api): yalnız okuma yöntemleri (*.get, apiinfo.version).
    "" (geçer) ya da neden. Zabbix'teki "grafana" kullanıcısı zaten salt okunur; bu ikinci kapıdır."""
    if not isinstance(govde, (bytes, bytearray)) or len(govde) > 64 * 1024:
        return "govde_buyuk"
    try:
        j = json.loads(govde.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return "json"
    yontem = j.get("method") if isinstance(j, dict) else None
    return "" if isinstance(yontem, str) and ZABBIX_OKUMA.fullmatch(yontem) else "zabbix_yontemi"


def sorgu_denetle(govde):
    """POST /api/ds/query gövdesi: JSON, en çok SORGU_EN_COK sorgu, her sorgunun veri kaynağı izinli. "" (geçer) ya da neden."""
    if not isinstance(govde, (bytes, bytearray)) or len(govde) > GOVDE_EN_COK:
        return "govde_buyuk"
    try:
        j = json.loads(govde.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return "json"
    q = j.get("queries") if isinstance(j, dict) else None
    if not isinstance(q, list) or not q or len(q) > SORGU_EN_COK:
        return "sorgu_sayisi"
    for s in q:
        if not isinstance(s, dict):
            return "sorgu"
        ds = s.get("datasource")
        uid = ds.get("uid") if isinstance(ds, dict) else ds
        if str(uid or "") not in VERI_KAYNAKLARI:
            return "veri_kaynagi"
    return ""


# ---------------------------------------------------------------------------------------------------- sayfa yeniden yazımı
_BETIK_RE = re.compile(r"<script(?P<oz>[^>]*)>(?P<ic>.*?)</script>", re.S | re.I)
_BASE_RE = re.compile(r"<base\s+href=\"[^\"]*\"\s*/?>", re.I)
# Önyükleme betiğinin başı ve sonu: kök sayfanın kendi adresinden (gizli önek panelde bilinmez), Grafana'ya alt yol ve Live kapalı.
# Televizyondaki Grafana'nın tanısı (2026-12-03, gerçek cihazda pano yükleyicide kaldı; WebView konsoluna erişim yok): sayfa
# hataları, yüklenemeyen kaynaklar, işlenmemiş ret, console.error ve 5/15/30/60/120. saniyede yükleme özeti panele gider
# (POST _maestro/olay; en çok 60 olay); panel günlüğe yazar. Veri yok (yalnız ileti, dosya adı, sayılar).
TANI_BETIGI = r"""(function () {
  var k = window.__maestroGrafanaKok, n = 0, t0 = Date.now();
  function yolla(o) {
    if (n++ >= 60) return;
    try { o.an = Date.now() - t0; var x = new XMLHttpRequest(); x.open('POST', k + '/_maestro/olay', true);
      x.setRequestHeader('Content-Type', 'application/json'); x.send(JSON.stringify(o)); } catch (e) {}
  }
  window.__maestroOlay = yolla;
  addEventListener('error', function (e) {
    var h = e.target && e.target !== window && (e.target.src || e.target.href);
    if (h) yolla({ t: 'kaynak', ad: String(h).slice(-140) });
    else yolla({ t: 'hata', m: String(e.message || '').slice(0, 300), k: String(e.filename || '').slice(-120), s: e.lineno || 0 });
  }, true);
  addEventListener('unhandledrejection', function (e) {
    var r = e.reason; yolla({ t: 'ret', m: String((r && (r.stack || r.message)) || r).slice(0, 500) });
  });
  var ce = console.error;
  console.error = function () {
    try { yolla({ t: 'konsol', m: Array.prototype.map.call(arguments, function (a) { return String((a && (a.stack || a.message)) || a); }).join(' ').slice(0, 400) }); } catch (e) {}
    return ce.apply(console, arguments);
  };
  function ozet(ad) {
    var p = performance.getEntriesByType('resource'), b = 0, en = 0, yavas = '', ym = 0;
    p.forEach(function (r) { b += r.encodedBodySize || 0; if (r.responseEnd > en) en = r.responseEnd;
      if (r.duration > ym) { ym = r.duration; yavas = r.name.slice(-60); } });
    var m = performance.memory || {};
    yolla({ t: 'zaman', ad: ad, kaynak: p.length, bayt: b, son_kaynak_ms: Math.round(en), en_yavas: yavas, en_yavas_ms: Math.round(ym),
      panel: document.querySelectorAll('.react-grid-item, [data-viz-panel-key]').length,
      yukleyici: !!document.querySelector('.preloader'), bellek_mb: m.usedJSHeapSize ? Math.round(m.usedJSHeapSize / 1048576) : null });
  }
  [5, 15, 30, 60, 120].forEach(function (s) { setTimeout(function () { ozet(s + 'sn'); }, s * 1000); });
  var ilk = 0, sayac = setInterval(function () {      // ilk panel ve "hazır" (yükleniyor göstergesi kalmadı) anı
    var p = document.querySelectorAll('.react-grid-item, [data-viz-panel-key]').length;
    var y = document.querySelectorAll('[aria-label="Panel loading bar"], [data-testid="Spinner"], .panel-loading').length;
    if (p && !ilk) { ilk = Date.now(); yolla({ t: 'ilk_panel', panel: p }); }
    if (p && !y) { clearInterval(sayac); ozet('hazir'); }
    if (Date.now() - t0 > 180000) clearInterval(sayac);
  }, 1000);
  // Soğuk yüklemede bir parça (chunk) yolda düşerse Grafana yükleyicide sonsuza dek kalır (2026-12-02 gerçek cihaz: 4 dk logo):
  // 75 sn'de hiç panel yoksa sayfa BİR KEZ yeniden yüklenir (inen parçalar önbellekte; ikinci yükleme hızlıdır).
  setTimeout(function () {
    if (document.querySelectorAll('.react-grid-item, [data-viz-panel-key]').length) return;
    var a = 'maestroYeniden:' + location.pathname;
    try { if (sessionStorage.getItem(a)) { yolla({ t: 'acilmadi' }); return; } sessionStorage.setItem(a, '1'); } catch (e) { return; }
    yolla({ t: 'yeniden' });
    setTimeout(function () { location.reload(); }, 300);
  }, 75000);
})();
"""

BOOT_ON = ("/* Maestro TV: Grafana önyüklemesi (panel üretti). Satır içi betikler buraya taşındı (vekilin içerik politikası). */\n"
           "window.__maestroGrafanaKok = new URL('.', document.baseURI).pathname.replace(/\\/$/, '');\n" + TANI_BETIGI)
BOOT_SON = ("\n;(function () {\n"
            "  var k = window.__maestroGrafanaKok, b = window.grafanaBootData; if (!b || !b.settings) return;\n"
            "  var s = b.settings; s.appSubUrl = k; s.appUrl = location.origin + k + '/';\n"
            "  s.liveEnabled = false; s.reportingEnabled = false; s.feedbackLinksEnabled = false;\n"
            "  try { s.featureToggles = s.featureToggles || {}; s.featureToggles.grafanaAPIServerWithExperimentalAPIs = s.featureToggles.grafanaAPIServerWithExperimentalAPIs || false; } catch (e) {}\n"
            "  if (b.user) { b.user.gravatarUrl = k + '/public/img/user_profile.png'; }\n"
            "  document.documentElement.classList.add('maestro-tv');\n"
            "})();\n")


def sayfa_yaz(html, derinlik):
    """Grafana'nın sayfası → (yeni HTML, önyükleme betiği). derinlik: /masa/tv/grafana'dan sonraki bölüm sayısı ("d/<uid>": 2).
    Satır içi betikler (src'siz) sırasıyla birleştirilip tek dış betiğe taşınır; betik ilk modül betiğinden (uygulama paketi)
    hemen önce yüklenir. <base href="/"> → göreli kök ("../" × (derinlik-1)). nonce öznitelikleri kaldırılır."""
    ic = []

    def topla(m):
        if re.search(r"\bsrc\s*=", m.group("oz"), re.I):
            return "<script%s></script>" % re.sub(r"\s+nonce=\"[^\"]*\"", "", m.group("oz"))
        ic.append(m.group("ic"))
        return ""
    yeni = _BETIK_RE.sub(topla, html)
    boot = BOOT_ON + "\n;\n".join(ic) + BOOT_SON
    ad = "boot-" + hashlib.sha256(boot.encode("utf-8")).hexdigest()[:16]
    taban = "../" * max(1, int(derinlik) - 1)
    yeni, n = _BASE_RE.subn('<base href="%s" />' % taban, yeni, count=1)
    if not n:
        yeni = yeni.replace("<head>", '<head><base href="%s" />' % taban, 1)
    etiket = '<script src="_maestro/%s.js"></script>' % ad
    i = yeni.find("<script")
    yeni = (yeni[:i] + etiket + "\n" + yeni[i:]) if i >= 0 else yeni.replace("</body>", etiket + "</body>", 1)
    return yeni, ad, boot


def olay_metni(govde):
    """Önyükleme betiğinin tanı olayı → günlük satırı (yalnız bilinen alanlar, yazdırılabilir, kısaltılmış)."""
    try:
        o = json.loads(bytes(govde).decode("utf-8", "replace"))
    except ValueError:
        return "(bozuk olay)"
    if not isinstance(o, dict):
        return "(bozuk olay)"
    l = []
    for k in ("t", "ad", "an", "m", "k", "s", "kaynak", "bayt", "son_kaynak_ms", "en_yavas", "en_yavas_ms", "panel", "yukleyici",
              "bellek_mb"):
        if k in o:
            d = re.sub(r"[^\x20-\x7e\u00a0-\u024f]", " ", str(o[k]))[:500]
            l.append("%s=%s" % (k, d))
    return " ".join(l)


# ---------------------------------------------------------------------------------------------------- aiohttp işleyicisi
class GrafanaVekili:
    """Panelin Grafana vekili: belirteç (önbellek), önyükleme betikleri, aiohttp oturumu. `belirtec_kaynagi()` → belirteç
    (async; maestro-secret ile ya da ops.env'den); `gunluk`: logging.Logger."""

    def __init__(self, belirtec_kaynagi, gunluk, oturum_yap=None, simdi=time.monotonic):
        self._kaynak = belirtec_kaynagi
        self._gunluk = gunluk
        self._oturum_yap = oturum_yap
        self._oturum = None
        self._belirtec = None
        self._belirtec_an = 0.0
        self._kilit = asyncio.Lock()
        self.bootlar = {}
        self._simdi = simdi
        self.sayac = {"gec": 0, "red": 0, "sayfa": 0, "sorgu": 0}

    async def belirtec(self, yenile=False):
        async with self._kilit:
            if self._belirtec and not yenile:
                return self._belirtec
            if yenile and self._simdi() - self._belirtec_an < 30:      # 401 fırtınasında Infisical'i dövme
                return self._belirtec
            self._belirtec = await self._kaynak()
            self._belirtec_an = self._simdi()
            return self._belirtec

    async def oturum(self):
        if self._oturum is None or self._oturum.closed:
            if self._oturum_yap is not None:
                self._oturum = self._oturum_yap()
            else:
                import aiohttp
                self._oturum = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=60, sock_connect=10))
        return self._oturum

    async def kapat(self):
        if self._oturum is not None and not self._oturum.closed:
            await self._oturum.close()

    async def iste(self, a, yontem, yol, sorgu, govde=None, tur=None):
        """Grafana'ya istek (belirteçle; 401'de belirteç bir kez tazelenir). aiohttp yanıtı döner (çağıran kapatır)."""
        o = await self.oturum()
        url = a["adres"] + yol + (("?" + sorgu) if sorgu else "")
        for deneme in (0, 1):
            b = await self.belirtec(yenile=deneme == 1)
            if not b:
                raise PermissionError("belirtec_yok")
            bas = {"Authorization": "Bearer " + b, "Accept": "*/*", "X-Grafana-Org-Id": "1", "Accept-Encoding": "gzip"}
            if tur:
                bas["Content-Type"] = tur
            y = await o.request(yontem, url, headers=bas, data=govde, allow_redirects=False)
            if y.status != 401 or deneme == 1:
                return y
            y.release()
        return y

    async def isle(self, req, a, web):
        """aiohttp işleyicisi (panel.py yalnız masa bağlantısından ve özellik açıkken çağırır). `a`: ayar(); `web`: aiohttp.web."""
        yol = "/" + req.match_info.get("yol", "")
        sorgu = req.rel_url.raw_query_string
        tur, ek = karar(req.method, yol, sorgu, a["panolar"])
        if tur == "red":
            self.sayac["red"] += 1
            if self.sayac["red"] <= 50 or self.sayac["red"] % 100 == 0:
                self._gunluk.warning("Grafana vekili reddetti (%s): %s %s", ek, req.method, yol[:120])
            return web.json_response({"hata": "yok", "neden": ek}, status=404, headers={"Cache-Control": "no-store"})
        if tur == "bos":
            g = bos_govde(yol)
            if g is not None:
                return web.json_response(g, headers={"Cache-Control": "no-store"})
            return web.Response(status=204, headers={"Cache-Control": "no-store"})
        if tur == "olay":
            govde = await req.content.read(8192)
            self._gunluk.info("Grafana (televizyon): %s", olay_metni(govde))
            return web.Response(status=204, headers={"Cache-Control": "no-store"})
        if tur == "boot":
            b = self.bootlar.get(ek)
            if b is None:
                return web.Response(status=404, text="yok")
            return web.Response(body=b.encode("utf-8"), content_type="text/javascript", charset="utf-8",
                                headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})
        govde = None
        if tur == "sorgu":
            govde = await req.read()
            neden = sorgu_denetle(govde)
            if neden:
                self.sayac["red"] += 1
                self._gunluk.warning("Grafana vekili sorguyu reddetti (%s)", neden)
                return web.json_response({"hata": "sorgu", "neden": neden}, status=400)
            self.sayac["sorgu"] += 1
        elif tur == "bayrak":
            govde = await req.read()
            if len(govde) > 16 * 1024:
                return web.json_response({"hata": "govde_buyuk"}, status=413)
        elif tur == "zabbix":
            govde = await req.read()
            neden = zabbix_denetle(govde)
            if neden:
                self.sayac["red"] += 1
                self._gunluk.warning("Grafana vekili Zabbix çağrısını reddetti (%s)", neden)
                return web.json_response({"hata": "zabbix", "neden": neden}, status=400)
        try:
            y = await self.iste(a, "POST" if tur in ("sorgu", "bayrak", "zabbix") else req.method, yol,
                                sorgu if tur != "sayfa" else self._sayfa_sorgusu(sorgu),
                                govde, "application/json" if tur in ("sorgu", "bayrak", "zabbix") else None)
        except PermissionError:
            return web.json_response({"hata": "belirtec_yok"}, status=503)
        except Exception as h:
            self._gunluk.warning("Grafana'ya ulaşılamadı: %s %s: %s", req.method, yol[:80], str(h)[:120])
            return web.json_response({"hata": "grafana"}, status=502)
        try:
            if tur == "sayfa":
                metin = await y.text()
                if y.status != 200:
                    self._gunluk.warning("Grafana pano sayfası %s döndü: %s", y.status, ek)
                    return web.Response(status=502, text="Grafana %s" % y.status)
                html, ad, boot = sayfa_yaz(metin, yol.strip("/").count("/") + 1)
                self.bootlar[ad] = boot
                while len(self.bootlar) > 16:
                    self.bootlar.pop(next(iter(self.bootlar)))
                self.sayac["sayfa"] += 1
                self._gunluk.info("Grafana panosu televizyona: %s", ek)
                return web.Response(body=html.encode("utf-8"), content_type="text/html", charset="utf-8",
                                    headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})
            self.sayac["gec"] += 1
            bas = {"X-Content-Type-Options": "nosniff"}
            for k in ("Content-Type", "Cache-Control", "ETag", "Last-Modified", "Expires"):
                if k in y.headers:
                    bas[k] = y.headers[k]
            if yol.startswith("/api") or yol.startswith("/apis"):
                bas["Cache-Control"] = "no-store"
            if req.method == "HEAD":
                return web.Response(status=y.status, headers=bas)
            if y.status in (204, 304):
                return web.Response(status=y.status, headers=bas)
            r = web.StreamResponse(status=y.status, headers=bas)
            await r.prepare(req)
            bayt, t0 = 0, time.monotonic()
            try:
                async for parca in y.content.iter_chunked(64 << 10):
                    bayt += len(parca)
                    await r.write(parca)
                await r.write_eof()
            except Exception as h:                           # yarıda kesilen akış (televizyon vazgeçti ya da tünel koptu)
                self._gunluk.warning("Grafana akışı kesildi: %s %s: %d bayt, %d ms (%s)", req.method, yol[:100], bayt,
                                     int((time.monotonic() - t0) * 1000), type(h).__name__)
                raise
            if a.get("gunluk") or y.status >= 400:
                self._gunluk.info("Grafana %s %s %s: %d bayt, %d ms", y.status, req.method, yol[:100], bayt,
                                  int((time.monotonic() - t0) * 1000))
            return r
        finally:
            y.release()

    @staticmethod
    def _sayfa_sorgusu(sorgu):
        """Pano sayfası Grafana'dan kiosk kipinde istenir (sorgu televizyonunkidir; yalnız tünel harfleri)."""
        s = str(sorgu or "")
        return s if "kiosk" in s.split("&") or s.startswith("kiosk") else ("kiosk" + ("&" + s if s else ""))


# ---------------------------------------------------------------------------------------------------- televizyon olayları
def ac_olayi(uid, a, neden="istek"):
    """TV sayfasına: panoyu aç ({"t": "tv_pano", "islem": "ac", ...}). Liste kumandayla sol/sağ geçiş içindir."""
    return {"t": "tv_pano", "islem": "ac", "uid": uid, "ad": PANO_AD.get(uid, uid), "adres": kiosk_adresi(uid, a["yenile"]),
            "liste": pano_listesi(a["panolar"], a["yenile"]), "yenile": a["yenile"], "olcek": a.get("olcek", OLCEK_VARSAYILAN),
            "neden": neden}


def dondur_olayi(a, baslangic=None):
    """Panolar sırayla döner (aralık dondur_sn); ilk pano `baslangic` ya da listenin başı."""
    l = list(a["panolar"])
    uid = baslangic if baslangic in l else l[0]
    o = ac_olayi(uid, a, "dondur")
    o["dondur_sn"] = a["dondur_sn"]
    return o


def kapat_olayi(neden="istek"):
    return {"t": "tv_pano", "islem": "kapat", "neden": neden}


AC_CUMLE = ("%s panosunu televizyonda açtım.", "%s televizyonda.")
DONDUR_CUMLE = "Panoları televizyonda sırayla döndürüyorum; %d pano, her biri %d saniye."
KAPAT_CUMLE = "Panoyu kapattım."
YOK_CUMLE = "Televizyonda açık bir pano yok."
BILINMEYEN_CUMLE = "Hangi panoyu istediğinizi anlayamadım; açabildiklerim: %s."


def liste_cumlesi(panolar):
    return "Televizyonda açabildiğim panolar: %s." % ", ".join(PANO_AD.get(u, u) for u in panolar)
