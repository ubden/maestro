# -*- coding: utf-8 -*-
"""MCP sunucu durumu toplayıcısı (2026-12-10): konsolun "MCP" sayfası (static/mcp.js; GET /api/mcp/durum) için.

Kaynaklar (yalnız OKUNUR; bu modül hiçbirini değiştirmez):
  ~/.claude.json                     kullanıcı kapsamı `mcpServers`, proje girdisi (`projects[<çalışma dizini>]`: yerel sunucular,
                                     `disabledMcpServers`, `enabledMcpjsonServers` / `disabledMcpjsonServers`)
  <çalışma dizini>/.mcp.json         proje kapsamı sunucular (varsa)
  ~/.claude/.credentials.json        `mcpOAuth`: giriş kayıtları. Yalnız sunucu adı, adresin makine adı, bitiş anı ve belirtecin
                                     VAR / YOK bilgisi dışarı çıkar; belirteç değeri hiçbir sonuca, günlüğe ya da hataya yazılmaz
  panelin kendi bilgisi              ana oturumun MCP ayarı (panel boş ayarla açar), yardımcı oturumun kural metninde adı geçenler,
                                     yardımcı oturumun son açılış iletisi (hangi sunucu bağlandı, kaç araç) ve son araç çağrıları

Yoklama modelsizdir: http sunucusuna kısa süreli JSON-RPC `initialize` (kimliksiz; kayıtlı ve süresi dolmamış giriş ya da gizli
değer yardımcısı varsa kimlikli), olursa `tools/list` ile araç sayısı. stdio sunucusu BAŞLATILMAZ: komutun varlığına ve yardımcı
oturumun son açılış sonucuna bakılır. Yoklama sonucu ~60 sn, araç sayısı 10 dk bellekte kalır. Belirteç yenileme (refresh) burada
YAPILMAZ: Claude Code'un kayıtlı yenileme belirtecini döndürmek onun oturumunu bozardı; süresi dolmuş erişim belirteci kimliksiz
yoklanır ve "ilk kullanımda yenilenir" diye gösterilir.

Tarayıcıya giden kayıtta adres yolu, sorgu, başlık değeri, ortam değişkeni değeri, komut argümanı (betik yolu dışında) YOKTUR.
"""
import asyncio
import datetime
import json
import os
import re
import shutil
import subprocess
import time
from urllib.parse import urlsplit

import aiohttp

YOKLAMA_OMRU = 60.0                      # sn
ARAC_OMRU = 600.0                        # sn
YOKLAMA_SURE = 8.0                       # sn; tek http isteği
YARDIMCI_SURE = 15.0                     # sn; headersHelper komutu
TEKRAR_BEKLE = 1.0                       # sn; ulaşılamayan http sunucusu bu kadar sonra bir kez daha yoklanır
TAZE_ARALIK = 10.0                       # sn; "yeniden yokla" en sık bu aralıkla gerçekten yoklar
GOVDE_SINIR = 256 * 1024
AD_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._: -]{0,79}")
GIZLI_AD = re.compile(r"(?i)token|secret|key|password|parola|bearer|authorization|cookie")
BASLIK_AD = re.compile(r"[A-Za-z0-9-]{1,64}")
DILIM = None                             # panel MAESTRO_IS_SAAT_DILIMI'nden kurar (api_yedek.dilim_bul); None: cihazın dilimi
INIT = {"jsonrpc": "2.0", "id": 1, "method": "initialize",
        "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "maestro-panel", "version": "1"}}}
GIRIS_YARDIMI = ("Yeniden giriş (yalnız sahibi, Maestro'nun cihazında): 1) Konsoldaki Terminal sayfasını ya da SSH oturumunu aç. "
                 "2) `cd ~/maestro && claude` çalıştır, açılınca `/mcp` yaz. 3) Listeden sunucuyu seç, \"Authenticate\" de. "
                 "4) Çıkan adresi kendi tarayıcında aç ve girişi tamamla; tarayıcı `localhost` adresine dönüp açılamazsa adres "
                 "çubuğundaki tam adresi kopyalayıp terminaldeki isteme yapıştır. 5) Bu sayfada \"Yeniden yokla\" de.")


def iso(saniye):
    return datetime.datetime.fromtimestamp(saniye, datetime.timezone.utc).isoformat(timespec="seconds") if saniye else None


def gun_yazi(ms):
    """Bitiş anı (ms) → "09.01.2027 14:05" (DILIM)."""
    return datetime.datetime.fromtimestamp(ms / 1000, DILIM).strftime("%d.%m.%Y %H:%M")


# ---------------------------------------------------------------- yapılandırma (saf)
def _kayit(ad, s, kapsam):
    """Tek sunucu tarifi → iç kayıt. `_` ile başlayan alanlar (tam adres, başlıklar, yardımcı komutu, komut yolu) YALNIZ sunucu
    tarafındaki yoklama içindir; `disari` onları atar."""
    if not isinstance(ad, str) or not AD_RE.fullmatch(ad) or not isinstance(s, dict):
        return None
    url = s.get("url") if isinstance(s.get("url"), str) else ""
    tur = str(s.get("type") or ("http" if url else "stdio")).lower()
    tur = {"streamable-http": "http", "streamablehttp": "http"}.get(tur, tur)
    k = {"ad": ad, "kapsam": kapsam, "tur": tur if tur in ("http", "sse", "stdio") else ("http" if url else "stdio"), "kapali": False}
    if url:
        try:
            u = urlsplit(url)
            host, port = u.hostname or "", u.port
        except ValueError:
            u, host, port = None, "", None
        k["gecersiz"] = not (u is not None and u.scheme in ("http", "https") and re.fullmatch(r"[A-Za-z0-9.-]{1,253}", host))
        k["host"] = host + (":%d" % port if port else "")
        k["_url"] = "" if k["gecersiz"] else url
        b = s.get("headers") if isinstance(s.get("headers"), dict) else {}
        k["_basliklar"] = {str(a): str(v) for a, v in b.items() if BASLIK_AD.fullmatch(str(a)) and isinstance(v, str)}
        k["baslik_adlari"] = sorted(k["_basliklar"])
        k["_yardimci"] = s["headersHelper"] if isinstance(s.get("headersHelper"), str) and s["headersHelper"].strip() else ""
        k["yardimci"] = bool(k["_yardimci"])
        k["oauth_ayar"] = isinstance(s.get("oauth"), dict)
    else:
        komut = s.get("command") if isinstance(s.get("command"), str) else ""
        arg = [a for a in (s.get("args") if isinstance(s.get("args"), list) else []) if isinstance(a, str)]
        betik = next((a for a in arg if (a.startswith(("/", "~/", "./")) or os.path.isabs(a)) and re.search(r"\.(?:m?js|cjs|py|sh|ts)$", a)), "")
        k["_komut"], k["_betik"] = komut, os.path.expanduser(betik)
        k["komut"] = os.path.basename(komut)[:60]
        k["betik"] = "/".join(re.split(r"[\\/]", betik)[-2:])[:80] if betik else ""     # yol gizli değildir; öbür argümanlar gösterilmez
        k["env_adlari"] = sorted(str(a)[:60] for a in (s.get("env") if isinstance(s.get("env"), dict) else {}))[:20]
    return k


def yapilandirma(claude_json, calisma, mcp_json=None):
    """Claude Code'un göreceği sunucular → [iç kayıt]. Öncelik Claude Code'daki gibidir: yerel (proje girdisi) > proje
    (.mcp.json) > kullanıcı. `kapali`: proje girdisindeki kapalı listesi; .mcp.json sunucusu ayrıca açıkça onaylanmış olmalı."""
    j = claude_json if isinstance(claude_json, dict) else {}
    projeler = j.get("projects") if isinstance(j.get("projects"), dict) else {}
    proje = projeler.get(calisma) if isinstance(projeler.get(calisma), dict) else {}
    liste = lambda ad: {x for x in (proje.get(ad) if isinstance(proje.get(ad), list) else []) if isinstance(x, str)}   # noqa: E731
    kapali, izinli, reddedilen = liste("disabledMcpServers"), liste("enabledMcpjsonServers"), liste("disabledMcpjsonServers")
    hepsi_izinli = proje.get("enableAllProjectMcpServers") is True
    mj = mcp_json.get("mcpServers") if isinstance(mcp_json, dict) else None
    l, gorulen = [], set()
    for kapsam, kaynak in (("yerel", proje.get("mcpServers")), ("proje", mj), ("kullanici", j.get("mcpServers"))):
        for ad, s in (kaynak.items() if isinstance(kaynak, dict) else ()):
            if ad in gorulen:
                continue
            k = _kayit(ad, s, kapsam)
            if not k:
                continue
            gorulen.add(ad)
            if ad in kapali:
                k["kapali"], k["kapali_neden"] = True, "bu çalışma dizininde kapatılmış"
            elif kapsam == "proje" and ad in reddedilen:
                k["kapali"], k["kapali_neden"] = True, ".mcp.json sunucusu reddedilmiş"
            elif kapsam == "proje" and not (hepsi_izinli or ad in izinli):
                k["kapali"], k["kapali_neden"] = True, ".mcp.json sunucusu henüz onaylanmamış"
            l.append(k)
    return l


def ana_oturum_adlari(ana_ayar):
    """Ana oturumun `--strict-mcp-config --mcp-config <ayar>` ile gördüğü sunucu adları (panel boş ayarla açar: [])."""
    try:
        s = json.loads(ana_ayar).get("mcpServers")
    except (ValueError, AttributeError, TypeError):
        return []
    return sorted(a for a in s if isinstance(a, str)) if isinstance(s, dict) else []


def kuralda_gecenler(kural, adlar):
    """Yardımcı oturumun kural metninde adı geçen sunucular (kelime sınırıyla; `gcloud`, `gcloud_storage` ayrı sayılır)."""
    return {a for a in adlar if re.search(r"(?<![A-Za-z0-9_-])%s(?![A-Za-z0-9_-])" % re.escape(a), kural or "")}


def disari(k):
    """İç kayıt → tarayıcıya gidebilecek alanlar."""
    d = {"ad": k["ad"], "tur": k["tur"], "kapsam": k["kapsam"]}
    if k["tur"] == "stdio":
        d["hedef"] = " · ".join(x for x in (k.get("komut"), k.get("betik")) if x) or "?"
        d["ortam"] = list(k.get("env_adlari") or [])
    else:
        d["hedef"] = k.get("host") or "?"
    if k.get("kapali"):
        d["kapali_neden"] = k.get("kapali_neden") or "kapalı"
    return d


# ---------------------------------------------------------------- giriş kayıtları (belirteç değeri DIŞARI ÇIKMAZ)
def _ms(v):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v <= 0:
        return None
    return int(v * 1000 if v < 1e11 else v)


def oauth_kayitlari(kimlik_json):
    """`mcpOAuth` → {sunucu adı: [{"host", "var", "bitis", "yenileme"}]}. Belirteçler yalnız var / yok diye okunur."""
    o = kimlik_json.get("mcpOAuth") if isinstance(kimlik_json, dict) else None
    c = {}
    for v in (o.values() if isinstance(o, dict) else ()):
        if not isinstance(v, dict) or not isinstance(v.get("serverName"), str):
            continue
        try:
            host = urlsplit(str(v.get("serverUrl") or "")).hostname or ""
        except ValueError:
            host = ""
        c.setdefault(v["serverName"], []).append({"host": host, "var": bool(v.get("accessToken")), "bitis": _ms(v.get("expiresAt")),
                                                  "yenileme": bool(v.get("refreshToken"))})
    return c


def oauth_sec(kayitlar, ad, host):
    """Sunucunun giriş kaydı: adı ve makine adı tutan; belirteci olan önce."""
    host = (host or "").split(":")[0]
    l = [x for x in kayitlar.get(ad, []) if not x["host"] or not host or x["host"] == host]
    return sorted(l, key=lambda x: (not x["var"], -(x["bitis"] or 0)))[0] if l else None


def oauth_belirteci(kimlik_json, ad, url, simdi_ms):
    """Kimlikli yoklama için erişim belirteci: yalnız ad VE adres birebir tutuyorsa ve süresi dolmamışsa; yoksa ''.
    Dönen değer yalnız o sunucuya `Authorization` başlığı olarak gider, hiçbir yerde saklanmaz."""
    o = kimlik_json.get("mcpOAuth") if isinstance(kimlik_json, dict) else None
    for v in (o.values() if isinstance(o, dict) else ()):
        if not isinstance(v, dict) or v.get("serverName") != ad or v.get("serverUrl") != url:
            continue
        t, bitis = v.get("accessToken"), _ms(v.get("expiresAt"))
        if isinstance(t, str) and re.fullmatch(r"[\x21-\x7e]{8,8192}", t) and (bitis is None or bitis > simdi_ms + 60000):
            return t
    return ""


def kimlik_bilgisi(k, oauth, simdi_ms):
    """Kimlik türü ve giriş durumu (yoklamadan önceki bilgi) → {"tur": yok|anahtar|oauth|yerel|bilinmiyor, "giris": var|gerekli|yok,
    "yazi", "bitis", "yenilenecek"}."""
    if k["tur"] == "stdio":
        n = len(k.get("env_adlari") or [])
        return {"tur": "yerel", "giris": "yok", "bitis": None, "yazi": "yerel süreç" + (" · %d ortam değişkeni" % n if n else "")}
    if k.get("yardimci"):
        return {"tur": "anahtar", "giris": "yok", "bitis": None, "yazi": "API anahtarı · gizli değer yardımcısı"}
    if any(GIZLI_AD.search(a) for a in k.get("baslik_adlari") or []):
        return {"tur": "anahtar", "giris": "yok", "bitis": None, "yazi": "API anahtarı · yapılandırmada"}
    o = oauth_sec(oauth, k["ad"], k.get("host"))
    if o and o["var"]:
        if o["bitis"] is None:
            return {"tur": "oauth", "giris": "var", "bitis": None, "yazi": "OAuth · giriş var"}
        if o["bitis"] > simdi_ms:
            return {"tur": "oauth", "giris": "var", "bitis": iso(o["bitis"] / 1000), "yazi": "OAuth · giriş var · bitiş " + gun_yazi(o["bitis"])}
        if o["yenileme"]:
            return {"tur": "oauth", "giris": "var", "bitis": iso(o["bitis"] / 1000), "yenilenecek": True,
                    "yazi": "OAuth · giriş var · erişim belirteci ilk kullanımda yenilenir"}
        return {"tur": "oauth", "giris": "gerekli", "bitis": iso(o["bitis"] / 1000), "yazi": "OAuth · giriş gerekli (süresi doldu: %s)" % gun_yazi(o["bitis"])}
    if o or k.get("oauth_ayar"):
        return {"tur": "oauth", "giris": "gerekli", "bitis": None, "yazi": "OAuth · giriş gerekli"}
    return {"tur": "bilinmiyor", "giris": "yok", "bitis": None, "yazi": "kimlik bilgisi yok"}


# ---------------------------------------------------------------- yoklama
def rpc_coz(govde, icerik_turu=""):
    """Yanıt gövdesinden (JSON ya da SSE) ilk JSON-RPC nesnesi; yoksa None."""
    metin = govde.decode("utf-8", "replace") if isinstance(govde, (bytes, bytearray)) else str(govde or "")
    adaylar = [metin.strip()]
    if "event-stream" in (icerik_turu or "") or metin.lstrip().startswith(("event:", "data:", ":")):
        adaylar = [s[5:].strip() for s in metin.splitlines() if s.startswith("data:")]
    for a in adaylar:
        try:
            j = json.loads(a)
        except ValueError:
            continue
        if isinstance(j, list):
            j = next((x for x in j if isinstance(x, dict)), None)
        if isinstance(j, dict) and ("result" in j or "error" in j):
            return j
    return None


def yoklama_sonucu(durum, rpc):
    """HTTP durumu + JSON-RPC yanıtı → tamam | giris | hata."""
    if durum in (401, 403):
        return "giris"
    if 200 <= durum < 300 and isinstance(rpc, dict) and isinstance(rpc.get("result"), dict):
        return "tamam"
    return "hata"


async def _govde(r, sure):
    """Gövdeyi sınırla oku: JSON'da sona kadar, SSE'de ilk tam `data:` olayına kadar (akış açık kalabilir)."""
    b, sse, bitis = b"", "event-stream" in r.headers.get("Content-Type", ""), time.monotonic() + sure
    while len(b) < GOVDE_SINIR:
        kalan = bitis - time.monotonic()
        if kalan <= 0:
            break
        try:
            p = await asyncio.wait_for(r.content.readany(), kalan)
        except asyncio.TimeoutError:
            break
        if not p:
            break
        b += p
        if sse and re.search(rb"(?m)^data:.*\r?\n\r?\n", b):
            break
    return b[:GOVDE_SINIR]


async def _rpc(http, url, govde, basliklar, sure):
    b = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json", "User-Agent": "maestro-panel/1"}
    b.update(basliklar or {})
    async with http.post(url, json=govde, headers=b, allow_redirects=False, timeout=aiohttp.ClientTimeout(total=sure)) as r:
        ham = await _govde(r, sure) if r.status < 300 else b""
        return r.status, rpc_coz(ham, r.headers.get("Content-Type", "")), r.headers.get("Mcp-Session-Id", "")


async def http_yokla(http, url, basliklar=None, sure=YOKLAMA_SURE, arac=True):
    """`initialize` (+ başarılıysa `tools/list`) → {"sonuc": tamam|giris|hata|ulasilamadi, "http", "ms", "arac": n|None}.
    Hata sınıfının adı dışında ayrıntı dönmez (adres ve başlık değeri hata metnine girmesin)."""
    t0 = time.monotonic()
    try:
        durum, rpc, oturum = await _rpc(http, url, INIT, basliklar, sure)
    except (aiohttp.ClientError, asyncio.TimeoutError, OSError, ValueError) as h:
        return {"sonuc": "ulasilamadi", "http": 0, "ms": None, "arac": None, "neden": "zaman aşımı" if isinstance(h, asyncio.TimeoutError) else type(h).__name__}
    c = {"sonuc": yoklama_sonucu(durum, rpc), "http": durum, "ms": int((time.monotonic() - t0) * 1000), "arac": None}
    if c["sonuc"] != "tamam" or not arac:
        return c
    ek = dict(basliklar or {})
    if oturum and re.fullmatch(r"[\x21-\x7e]{1,256}", oturum):
        ek["Mcp-Session-Id"] = oturum
    surum = (rpc["result"].get("protocolVersion") if isinstance(rpc["result"].get("protocolVersion"), str) else "") or INIT["params"]["protocolVersion"]
    if re.fullmatch(r"[0-9A-Za-z.-]{1,32}", surum):
        ek["MCP-Protocol-Version"] = surum
    try:
        await _rpc(http, url, {"jsonrpc": "2.0", "method": "notifications/initialized"}, ek, sure)
        n, imlec = 0, None
        for sayfa in range(10):
            d, j, _ = await _rpc(http, url, dict({"jsonrpc": "2.0", "id": 2 + sayfa, "method": "tools/list"}, **({"params": {"cursor": imlec}} if imlec else {})), ek, sure)
            araclar = j["result"].get("tools") if d < 300 and isinstance(j, dict) and isinstance(j.get("result"), dict) else None
            if not isinstance(araclar, list):
                n = None if sayfa == 0 else n
                break
            n += len(araclar)
            imlec = j["result"].get("nextCursor")
            if not isinstance(imlec, str) or not imlec:
                break
        c["arac"] = n
        if "Mcp-Session-Id" in ek:
            async with http.delete(url, headers=ek, allow_redirects=False, timeout=aiohttp.ClientTimeout(total=3)):
                pass
    except (aiohttp.ClientError, asyncio.TimeoutError, OSError, ValueError, KeyError, TypeError):
        pass
    return c


def _yardimci_calistir(komut, sure, ortam):
    try:
        r = subprocess.run(komut, shell=True, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=sure, env=ortam)
        return json.loads(r.stdout.decode("utf-8", "replace")) if r.returncode == 0 else None
    except (OSError, subprocess.SubprocessError, ValueError):
        return None


async def yardimci_basliklari(komut, sure=YARDIMCI_SURE, ortam=None):
    """`headersHelper` komutunu Claude Code'un yaptığı gibi kabukta çalıştırır → {başlık: değer} | None. Çıktı günlüğe yazılmaz.
    Komut ayrı bir iş parçacığında koşar (olay döngüsünün türünden bağımsız); süre aşımında süreç öldürülür."""
    j = await asyncio.to_thread(_yardimci_calistir, komut, sure, ortam)
    if not isinstance(j, dict):
        return None
    b = {str(a): v for a, v in j.items() if BASLIK_AD.fullmatch(str(a)) and isinstance(v, str) and re.fullmatch(r"[ -~]{1,8192}", v)}
    return b or None


def komut_bul(komut, yol, ek_dizinler=()):
    """stdio komutu → ("var" | "yol_disi" | "yok"): panelin PATH'inde (yardımcı oturum onu devralır), yalnız ek dizinlerde, hiçbirinde."""
    if not komut:
        return "yok"
    if os.path.isabs(komut):
        return "var" if os.path.isfile(komut) and os.access(komut, os.X_OK) else "yok"
    if shutil.which(komut, path=yol or os.defpath):
        return "var"
    return "yol_disi" if any(os.path.isfile(os.path.join(d, komut)) and os.access(os.path.join(d, komut), os.X_OK) for d in ek_dizinler) else "yok"


YOKLAMA_YAZI = {"tamam": "yanıt veriyor", "giris": "erişilebilir · kimlik istiyor", "hata": "yanıt verdi ama MCP el sıkışması olmadı", "ulasilamadi": "ulaşılamadı",
                "komut_var": "komut var", "komut_yok": "komut bulunamadı", "yol_disi": "komut var ama panelin PATH'inde değil", "betik_yok": "betik dosyası yok",
                "gecersiz": "adres geçersiz", "yapilmadi": "yoklanmadı"}
BASLANGIC_YAZI = {"connected": "bağlandı", "failed": "bağlanamadı", "needs-auth": "giriş istedi", "pending": "bekliyordu", "disabled": "kapalıydı"}


def genel_durum(kimlik, yoklama, baslangic):
    """Tek sunucunun özeti → (düzey: iyi | bilgi | uyari | kotu, yazı). Güncel yoklama, yardımcı oturumun eski açılış sonucundan
    önce gelir; açılış sonucu yalnız yoklamanın karar veremediği yerde (stdio, kimlik isteyen http) kullanılır."""
    y, sb = yoklama.get("sonuc"), (baslangic or {}).get("durum")
    if y in ("ulasilamadi", "komut_yok", "betik_yok", "gecersiz"):
        return "kotu", YOKLAMA_YAZI[y]
    if yoklama.get("yardimci_hata"):
        return "kotu", "gizli değer yardımcısı çalışmadı: anahtar alınamıyor"
    if y == "tamam":
        return "iyi", "hazır" + (" · kimlikli yoklandı" if yoklama.get("kimlikli") else "")
    if kimlik.get("giris") == "gerekli" or (sb == "needs-auth" and y != "komut_var"):
        return "uyari", "giriş gerekli"
    if y == "hata":
        return "uyari", "%s (HTTP %s)" % (YOKLAMA_YAZI[y], yoklama.get("http") or "?")
    if y == "yol_disi":
        return ("iyi", "hazır · son açılışta bağlandı") if sb == "connected" else ("kotu", "komut panelin PATH'inde değil: yardımcı oturumda başlamaz")
    if sb == "connected":
        return "iyi", "hazır · son açılışta bağlandı"
    if sb == "failed":
        return "kotu", "son açılışta bağlanamadı"
    if y == "giris":
        if kimlik.get("tur") == "anahtar":
            return "uyari", "anahtar okunamadı ya da reddedildi"
        return "bilgi", "erişilebilir · giriş kayıtlı (doğrulanmadı)"
    if y == "komut_var":
        return "bilgi", "komut var · henüz açılış kaydı yok"
    return "uyari", "bilinmiyor"


# ---------------------------------------------------------------- toplayıcı
class Toplayici:
    def __init__(self, ev, calisma, kural="", ana_ayar='{"mcpServers":{}}', kayit_yolu=None, ortam=None, ek_dizinler=None, saat=None):
        self.ev, self.calisma, self.kural, self.ana_ayar, self.kayit_yolu = ev, calisma, kural, ana_ayar, kayit_yolu
        self.ortam = os.environ if ortam is None else ortam
        self.saat = saat or time.time                # duvar saati (sınamada sabitlenir)
        self.ek_dizinler = [os.path.join(ev, d) for d in (".local/bin", ".npm-global/bin", "bin")] if ek_dizinler is None else list(ek_dizinler)
        self.yoklama, self.arac = {}, {}             # ad -> (an, sonuç) ; ad -> (an, sayı)
        self.son_taze, self.son_yoklama, self.kilit = 0.0, 0.0, asyncio.Lock()
        self.kayit = {"baslangic": None, "kullanim": {}}
        self._yazildi = 0.0
        try:
            with open(kayit_yolu, encoding="utf-8") as f:
                j = json.load(f)
            if isinstance(j, dict):
                self.kayit["baslangic"] = j.get("baslangic") if isinstance(j.get("baslangic"), dict) else None
                self.kayit["kullanim"] = {str(a): float(v) for a, v in (j.get("kullanim") or {}).items() if isinstance(v, (int, float))}
        except (OSError, ValueError, TypeError, AttributeError):
            pass

    # ---- panelin bildirdikleri (yardımcı oturum) ----
    def _yaz(self, hemen=False):
        if not self.kayit_yolu or (not hemen and time.time() - self._yazildi < 30):
            return
        self._yazildi = time.time()
        try:
            gecici = self.kayit_yolu + ".yeni"
            with open(gecici, "w", encoding="utf-8") as f:
                json.dump(self.kayit, f, ensure_ascii=False)
            os.replace(gecici, self.kayit_yolu)
        except OSError:
            pass

    def oturum_basladi(self, j):
        """Yardımcı oturumun açılış iletisi (`system` / `init`): sunucu durumları ve sunucu başına araç sayısı."""
        if not isinstance(j, dict):
            return
        durumlar = {str(s.get("name"))[:80]: str(s.get("status"))[:20] for s in (j.get("mcp_servers") if isinstance(j.get("mcp_servers"), list) else [])
                    if isinstance(s, dict) and isinstance(s.get("name"), str)}
        sayi = {}
        for a in (j.get("tools") if isinstance(j.get("tools"), list) else []):
            s = arac_sunucusu(a)
            if s:
                sayi[s] = sayi.get(s, 0) + 1
        self.kayit["baslangic"] = {"zaman": self.saat(), "sunucular": durumlar, "arac": sayi}
        self._yaz(hemen=True)

    def arac_kullanildi(self, arac_adi):
        s = arac_sunucusu(arac_adi)
        if s:
            self.kayit["kullanim"][s] = self.saat()
            self._yaz()

    # ---- kaynak dosyalar ----
    def _oku(self, yol):
        try:
            with open(yol, encoding="utf-8") as f:
                j = json.load(f)
            return (j if isinstance(j, dict) else {}), True
        except FileNotFoundError:
            return {}, None
        except (OSError, ValueError):
            return {}, False

    def kaynaklar(self):
        cj, c_tamam = self._oku(os.path.join(self.ev, ".claude.json"))
        kj, k_tamam = self._oku(os.path.join(self.ev, ".claude", ".credentials.json"))
        mj, _ = self._oku(os.path.join(self.calisma, ".mcp.json"))
        return cj, kj, mj, {"yapilandirma": c_tamam, "giris_kayitlari": k_tamam}

    # ---- yoklama ----
    async def _tek(self, http, k, kj, simdi_ms, say=True):
        if k["tur"] == "stdio":
            d = komut_bul(k.get("_komut"), self.ortam.get("PATH"), self.ek_dizinler)
            if d != "yok" and k.get("_betik") and not os.path.isfile(k["_betik"]):
                return {"sonuc": "betik_yok"}
            return {"sonuc": {"var": "komut_var", "yol_disi": "yol_disi", "yok": "komut_yok"}[d]}
        if k.get("gecersiz") or not k.get("_url"):
            return {"sonuc": "gecersiz"}
        if http is None:
            return {"sonuc": "yapilmadi"}
        basliklar, kimlikli, yardimci_hata = dict(k.get("_basliklar") or {}), bool(k.get("_basliklar")), False
        if k.get("_yardimci"):
            b = await yardimci_basliklari(k["_yardimci"], ortam=dict(self.ortam))
            if b:
                basliklar.update(b)
                kimlikli = True
            else:
                yardimci_hata = True                      # Claude Code da bu komutu çalıştırır: başlık gelmezse sunucuya bağlanamaz
        elif not kimlikli:
            t = oauth_belirteci(kj, k["ad"], k["_url"], simdi_ms)
            if t:
                basliklar["Authorization"] = "Bearer " + t
                kimlikli = True
        s = await http_yokla(http, k["_url"], basliklar, arac=say)
        if s["sonuc"] == "ulasilamadi":                   # geçici ad çözme / bağlantı hatası tek başına "sorunlu" demek olmasın: bir kez daha
            await asyncio.sleep(TEKRAR_BEKLE)
            s = await http_yokla(http, k["_url"], basliklar, arac=say)
        s["kimlikli"] = kimlikli
        if yardimci_hata:
            s["yardimci_hata"], s["neden"] = True, "gizli değer yardımcısı başlık vermedi"
        return s

    async def _yokla(self, http, kayitlar, kj, taze):
        simdi = time.monotonic()
        if taze and simdi - self.son_taze < TAZE_ARALIK:
            taze = False
        gerekli = [k for k in kayitlar if not k.get("kapali") and (taze or k["ad"] not in self.yoklama or simdi - self.yoklama[k["ad"]][0] > YOKLAMA_OMRU)]
        if not gerekli:
            return
        if taze:
            self.son_taze = simdi
        sinir, simdi_ms = asyncio.Semaphore(6), int(self.saat() * 1000)
        say = {k["ad"]: taze or k["ad"] not in self.arac or simdi - self.arac[k["ad"]][0] > ARAC_OMRU for k in gerekli}   # araç sayısı bellekte tazeyse yeniden sayılmaz
        sonuclar = await asyncio.gather(*[self._tek_sar(http, k, kj, simdi_ms, sinir, say[k["ad"]]) for k in gerekli])
        for ad, an, s, arac in sonuclar:
            self.yoklama[ad] = (an, s)
            if isinstance(arac, int):
                self.arac[ad] = (an, arac)
        self.son_yoklama = self.saat()

    async def _tek_sar(self, http, k, kj, simdi_ms, sinir, say):
        async with sinir:
            try:
                s = await self._tek(http, k, kj, simdi_ms, say)
            except Exception as h:                        # noqa: BLE001  (tek sunucunun hatası sayfayı düşürmesin; ayrıntı dışarı çıkmaz)
                s = {"sonuc": "ulasilamadi", "http": 0, "ms": None, "neden": type(h).__name__}
        return k["ad"], time.monotonic(), s, s.pop("arac", None)

    # ---- sonuç ----
    async def durum(self, http, taze=False):
        cj, kj, mj, okundu = self.kaynaklar()
        kayitlar = yapilandirma(cj, self.calisma, mj)
        async with self.kilit:                            # aynı anda tek yoklama turu (birkaç sekme = tek tur)
            await self._yokla(http, kayitlar, kj, taze)
        oauth, simdi_ms, simdi = oauth_kayitlari(kj), int(self.saat() * 1000), time.monotonic()
        del kj
        ana = set(ana_oturum_adlari(self.ana_ayar))
        kural = self.kural(kayitlar) if callable(self.kural) else self.kural
        kuralda = kuralda_gecenler(kural, [k["ad"] for k in kayitlar])
        bas = self.kayit.get("baslangic") or {}
        gruplar = {"ana": [], "yardimci": [], "kapali": []}
        ozet = {"toplam": 0, "iyi": 0, "bilgi": 0, "uyari": 0, "kotu": 0, "kapali": 0}
        for k in sorted(kayitlar, key=lambda x: x["ad"].lower()):
            d = disari(k)
            ozet["toplam"] += 1
            if k.get("kapali"):
                d["durum"] = {"duzey": "kapali", "yazi": d["kapali_neden"]}
                d["kimlik"] = kimlik_bilgisi(k, oauth, simdi_ms)
                ozet["kapali"] += 1
                gruplar["kapali"].append(d)
                continue
            an, y = self.yoklama.get(k["ad"], (simdi, {"sonuc": "yapilmadi"}))
            y = dict(y)
            kimlik = kimlik_bilgisi(k, oauth, simdi_ms)
            if kimlik["tur"] == "bilinmiyor":             # kayıt yok: yoklama söyler
                kimlik = ({"tur": "yok", "giris": "yok", "bitis": None, "yazi": "kimlik gerekmez"} if y["sonuc"] == "tamam" else
                          {"tur": "oauth", "giris": "gerekli", "bitis": None, "yazi": "giriş gerekli (kayıtlı giriş yok)"} if y["sonuc"] == "giris" else kimlik)
            sb = {"durum": bas["sunucular"][k["ad"]], "zaman": iso(bas.get("zaman"))} if isinstance(bas.get("sunucular"), dict) and k["ad"] in bas["sunucular"] else None
            if sb:
                sb["yazi"] = BASLANGIC_YAZI.get(sb["durum"], sb["durum"])
            arac = None
            if k["ad"] in self.arac:
                arac = {"sayi": self.arac[k["ad"]][1], "kaynak": "tools/list"}
            elif isinstance(bas.get("arac"), dict) and isinstance(bas["arac"].get(k["ad"]), int):
                arac = {"sayi": bas["arac"][k["ad"]], "kaynak": "son yardımcı oturum"}
            duzey, yazi = genel_durum(kimlik, y, sb)
            d.update(kimlik=kimlik, arac=arac, son_baslangic=sb, son_kullanim=iso(self.kayit["kullanim"].get(k["ad"])), kuralda=k["ad"] in kuralda,
                     yoklama={"sonuc": y["sonuc"], "yazi": YOKLAMA_YAZI.get(y["sonuc"], y["sonuc"]), "http": y.get("http") or None, "ms": y.get("ms"),
                              "kimlikli": bool(y.get("kimlikli")), "neden": y.get("neden"), "yas": int(max(0, simdi - an)),
                              "yardimci_hata": bool(y.get("yardimci_hata"))},
                     durum={"duzey": duzey, "yazi": yazi})
            ozet[duzey] += 1
            gruplar["ana" if k["ad"] in ana else "yardimci"].append(d)
        return {"zaman": iso(self.saat()), "yoklama_zamani": iso(self.son_yoklama), "ozet": ozet, "okundu": okundu,
                "gruplar": [
                    {"id": "ana", "ad": "Maestro ana oturum", "sunucular": gruplar["ana"],
                     "not": "Ana oturum hız ve bağlam için MCP sunucusu yüklemeden açılır (boş MCP ayarı, katı kip). MCP gereken işi `maestro-mcp` ile yardımcı oturuma verir."
                     if not ana else "Ana oturumun açılış ayarında tanımlı sunucular."},
                    {"id": "yardimci", "ad": "Yardımcı MCP oturumu", "sunucular": gruplar["yardimci"],
                     "not": "Maestro bir MCP işi verdiğinde açılan ayrı oturum; bu cihazda tanımlı bütün açık sunucuları yükler. Araç çağrıları konsolda onay kartına düşer."},
                    {"id": "kapali", "ad": "Tanımlı ama kapalı", "sunucular": gruplar["kapali"], "not": "Yapılandırmada duran ama bu çalışma dizininde kapatılmış ya da onaylanmamış sunucular."}],
                "son_yardimci": iso(bas.get("zaman")),
                "hesap_baglayicilari": not bool(self.ortam.get("CLAUDE_CODE_OAUTH_TOKEN")),
                "giris_yardimi": GIRIS_YARDIMI, "omur": {"yoklama": int(YOKLAMA_OMRU), "arac": int(ARAC_OMRU)}}


def arac_sunucusu(arac_adi):
    """`mcp__<sunucu>__<araç>` → sunucu adı; değilse ''."""
    m = re.fullmatch(r"mcp__(.+?)__.+", arac_adi) if isinstance(arac_adi, str) else None
    return m.group(1)[:80] if m else ""
