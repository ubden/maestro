# -*- coding: utf-8 -*-
"""maestro-kanarya: yan etkisiz sentetik denetimler (2026-12-01).

systemd --user zamanlayıcısı maestro-kanarya.timer (5 dk) KURULU AMA KAPALI gelir; açmak: systemctl --user enable --now
maestro-kanarya.timer. Elle: maestro-kanarya [calistir] [--json] | durum [--json].

Denetimler (hiçbiri bir şey değiştirmez, ses ya da bildirim üretmez):
  merkez        GET 127.0.0.1:8085/saglik → ok
  ajanlar       maestro-ajan liste --json → çevrimiçi sayısı (sayı ayrıntıdır; komut ve JSON geçerliyse ok)
  panel         GET 127.0.0.1:8081/saglik → ok (uyarılar ayrıntıda)
  hafiza        maestro-hafiza durum → "kayıt:" satırı
  s3            S3'ten küçük okuma: rclone lsf (hafıza kovasının kökü; maestro-hafiza'nın kullandığı anahtarlarla)
  sensei_kip    maestro-sensei-kip durum → tamam
  sensei_zaman  maestro-sensei-zaman liste → tamam
  slack         maestro-slack etkin + panelin onay akışına bağlı (panel /saglik) + günlükte son bağlantı olayı "baglandi"
  hizli_yol     hızlı yol eşleyicisi 5 örnek sözü doğru sınıflandırıyor mu (~/maestro-panel/hizli.py; yürütmeden)
  ortak         Ortak'ın kimliksiz sağlık ucu (GET <ORTAK_URL>/saglik) + panelin son başarılı Engine olay çekimi (/saglik engine_olay.yas_sn) eşikten taze mi
                (MAESTRO_KANARYA_OLAY_SN, varsayılan 300); olaylar ucunu kendisi çağırmaz (Ortak orada panelin teslim imlecini yazar)
  engine        Engine'e Ortak üzerinden: maestro-engine ajanlar --json (salt okunur GET agents) en az bir ajanın canlı durumunu getiriyor mu
Kümesi kapalı (MAESTRO_KUMELER'de olmayan) s3, slack, ortak, engine ve cihazı tanımsız (MAESTRO_SENSEI_AJAN boş) sensei_* denetlenmez.
Infisical / Ortak zincirinden geçenler (hafiza, s3, ortak, engine) hızlı düşüşte (bağlantı aksaması) bir kez, kalan süreyle yeniden denenir.
Komut zaman aşımında (124) torun süreçler (sudo / maestro-secret zincirinde node, hedef komut) kendi bitene kadar yaşar (Pi, 2026-12-12).
Sonuç: ~/.local/state/maestro/kanarya.json ("son" + son 288 sonuç ≈ 24 saat). Bir denetim ESIK (3) ardışık turda düşerse
sahibine TEK bildirim (Slack DM; telefon sessiz saatte sabaha), düzelince tek "düzeldi" (Slack mesajı yerinde güncellenir).
Tur bütçesi (TUR_BUTCE_SN, aşağıda): dolunca kalan denetimler çalıştırılmaz, "atlandı: tur süresi doldu" (geçmedi, düşmedi de sayılmaz;
dış çağrı yapmayan hizli_yol bütçeden bağımsız koşar). Bir denetim ESIK ardışık turda atlanırsa ayrı anahtarla TEK uyarı (Slack; telefon
yok): denetlenemeyen gerçek düşüş süresiz gizli kalmasın. Denetim koşup geçince uyarı aynı mesajda kapanır (yeni mesaj gitmez); koşup
düşerse gerçek düşüş alarmı açılana dek açık kalır ve alarmdan sonra ona devredilir ("düzeldi" izlenimi vermez).
"""
import argparse
import importlib
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ayar  # noqa: E402
import kararlilik as kr  # noqa: E402

ESIK = 3
GECMIS = 288
PANEL_DIZIN = os.environ.get("MAESTRO_PANEL_DIZIN") or os.path.join(os.path.expanduser("~"), "maestro-panel")
KUME = {"s3": "s3", "slack": "slack", "ortak": "ortak", "engine": "engine"}   # denetim → kümesi (kapalıysa denetlenmez)
# Hızlı yol örnekleri: (söz, beklenen niyet ya da None = Claude'a gitmeli). Kapsamlı liste senaryolar.json ve hizli_ornekleri.json.
HIZLI_ORNEKLER = [("10 dakika say", "zaman_kur"), ("televizyonu kapat", "tv_guc"), ("sesi 30'a ayarla", "pc_ses"),
                  ("kaç dakika kaldı", "zaman_kalan"), ("yedekler ne durumda", None)]
AD = {"merkez": "Ajan merkezi", "ajanlar": "Ajan listesi", "panel": "Panel", "hafiza": "Hafıza", "s3": "S3 okuma",
      "sensei_kip": "SENSEI kip köprüsü", "sensei_zaman": "SENSEI zamanlayıcı köprüsü", "slack": "Slack dinleyicisi",
      "hizli_yol": "Hızlı yol eşleyicisi", "ortak": "Ortak bağlantısı", "engine": "Engine bağlantısı"}
ORTAK_BASLIK = {"User-Agent": "maestro-kanarya/1"}
OLAY_ESIK_SN = 300                     # panelin son başarılı Engine olay çekimi bundan eskiyse "ortak" düşer (panel 30 sn'de bir çeker)
HIZLI_DUSUS_SN = 10.0                  # bundan kısa sürede (zaman aşımı olmadan) düşen deneme bağlantı aksaması sayılır: bir kez daha, kalan süreyle
# Süre bütçesi (maestro-kanarya.service TimeoutStartSec=290, zamanlayıcı 300 sn): denetimlerin en kötü toplamı 200 sn (yeniden deneme kendi
# zaman aşımının içinde kalır) + bir alarmın bildirimi 85 sn (Slack 45 + telefon 40) = 285 sn. test_kanarya.Butce sahte saatle sabitler.
# Tur bütçesi (2026-12-13): yukarıdaki 200 sn artık toplamın kendisi değil, ÜST SINIR. Gerçek süre zaman aşımını aşabilir (urllib'in zaman
# aşımı işlem başınadır, DNS çözümü onun dışındadır; yavaş bir sunucu ya da öldürülemeyen süreç); denetle her çağrının zaman aşımını kalan
# bütçeye kırpar, kalan ASGARI_SN'den azsa denetimi ya da çağrıyı başlatmaz. Kendi zaman aşımlarına uyan bir turda hiçbir denetim atlanmaz.
TUR_BUTCE_SN = 200.0
ASGARI_SN = 1.0                        # kalan bütçe bundan azsa denetim / çağrı başlamaz (bu sürede anlamlı yanıt beklenmez)
ATLANDI = "atlandı: tur süresi doldu"
BUTCESIZ = ("hizli_yol",)              # dış çağrı yapmayan (yerel eşleyici) denetim: bütçe dolsa da koşar, boşuna atlanmaz


def _son_json(cikti):
    """Çıktının tamamı JSON'sa onu (maestro-ajan liste --json çok satırlıdır), değilse son JSON satırını döner."""
    try:
        return json.loads(cikti)
    except (ValueError, TypeError):
        pass
    for s in reversed((cikti or "").splitlines()):
        if s.strip().startswith(("{", "[")):
            try:
                return json.loads(s)
            except ValueError:
                continue
    return None


class TurSuresiDoldu(Exception):
    """Kalan tur bütçesi ASGARI_SN'den az: çağrı başlatılmaz, denetim atlanmış sayılır."""


class Ortam:
    """Denetimlerin dışarıya açılan kapısı. calistir / http çağrılarının zaman aşımı kalan tur bütçesini aşmaz (son_an: denetle koyar)."""

    def __init__(self, calistir=kr.komut, http=kr.http_json, panel_dizin=PANEL_DIZIN, saat=time.time, monotonik=time.monotonic):
        self._calistir, self._http, self.panel_dizin, self.saat, self.monotonik = calistir, http, panel_dizin, saat, monotonik
        self.panel = None
        self.panel_denendi = False
        self.son_an = None                 # tur bütçesinin bittiği monotonik an; None: sınırsız
        self.kirpik_asim = False           # bu denetimde kalan bütçeye KIRPILAN bir çağrı kendi zaman aşımıyla bitti (komut 124, HTTP 0)

    def kalan(self):
        return float("inf") if self.son_an is None else self.son_an - self.monotonik()

    def _sure(self, zaman_asimi):
        """Çağrının zaman aşımı: kendi değeri, kalan bütçeden büyükse kalan bütçe. Kalan ASGARI_SN'den azsa çağrı hiç başlamaz."""
        k = self.kalan()
        if k < ASGARI_SN:
            raise TurSuresiDoldu()
        return min(zaman_asimi, k)

    def calistir(self, argv, zaman_asimi):
        z = self._sure(zaman_asimi)
        s = self._calistir(argv, z)
        if z < zaman_asimi and s[0] == 124:
            self.kirpik_asim = True        # yanıtı bütçe kesti; hızlı gelen gerçek yanıt (çıkış 1 gibi) bayrak koymaz
        return s

    def http(self, url, zaman_asimi, **ek):
        z = self._sure(zaman_asimi)
        s = self._http(url, z, **ek)
        if z < zaman_asimi and s[0] == 0:
            self.kirpik_asim = True        # HTTP durumu gelmedi (zaman aşımı); gelen yanıt (200, 503 …) gerçektir
        return s


def _bir_kez_daha(o, zaman_asimi, dene, gecici):
    """Pi'den internete yeni TCP bağlantısı arada anında düşebilir (EHOSTUNREACH / zaman aşımı) ve Infisical
    (maestro-secret, maestro-kimlikli) ile Ortak zincirinde hiçbir katman yeniden denemez. dene(sure) → sonuç. gecici(sonuç) doğruysa ve deneme
    HIZLI_DUSUS_SN'den (ve süresinin bir saniye eksiğinden) kısa sürdüyse bir kez daha denenir, KALAN süreyle: iki deneme birlikte zaman_asimi'ni
    aşmaz (denetimin en kötü süresi değişmez). Zaman aşımı yeniden denenmez (torun süreçler öldürülmez; yığılmasın). Tur bütçesi yeniden
    denemeye yetmiyorsa (TurSuresiDoldu) ilk, gerçek sonuç döner: hızlı gelen düşüş "atlandı"ya dönmez."""
    t0 = o.monotonik()
    s = dene(zaman_asimi)
    gecen = o.monotonik() - t0
    if gecici(s) and gecen < min(HIZLI_DUSUS_SN, zaman_asimi - 1):
        try:
            s = dene(zaman_asimi - gecen)
        except TurSuresiDoldu:
            pass
    return s


def _zincir_komutu(o, argv, zaman_asimi):
    """Infisical / Ortak zincirinden geçen komut: çıkış ≠ 0 ve zaman aşımı (124) değilse hızlı düşüş sayılır."""
    return _bir_kez_daha(o, zaman_asimi, lambda z: o.calistir(argv, z), lambda s: s[0] not in (0, 124))


def d_merkez(o):
    durum, j, hata = o.http("http://127.0.0.1:8085/saglik", 5.0)
    if durum == 200 and isinstance(j, dict) and j.get("ok"):
        return True, "sürüm %s" % j.get("surum", "?")
    return False, "HTTP %s %s" % (durum, hata or "")


def d_ajanlar(o):
    kod, cikti, hata = o.calistir(["maestro-ajan", "liste", "--json"], 20)
    j = _son_json(cikti) if kod == 0 else None
    if not isinstance(j, list):
        return False, "çıkış %s %s" % (kod, (hata or "").strip()[-80:])
    acik = [str(a.get("ad") or a.get("id")) for a in j if isinstance(a, dict) and a.get("cevrimici")]
    return True, "%d/%d çevrimiçi (%s)" % (len(acik), len(j), ", ".join(acik) or "-")


def d_panel(o):
    durum, j, hata = o.http("http://127.0.0.1:8081/saglik", 5.0)
    o.panel = j if isinstance(j, dict) else None
    o.panel_denendi = True
    if durum in (200, 503) and isinstance(j, dict):
        ek = (" · uyarı: " + ",".join(j["uyari"])) if j.get("uyari") else ""
        return bool(j.get("ok")), ("ok" if j.get("ok") else ",".join(j.get("neden") or [])) + ek
    return False, "HTTP %s %s" % (durum, hata or "")


def d_hafiza(o):
    kod, cikti, hata = _zincir_komutu(o, ["maestro-hafiza", "durum"], 40)     # maestro-kimlikli hafiza: Infisical zinciri
    ilk = (cikti or "").strip().splitlines()[:1]
    if kod == 0 and ilk and ilk[0].startswith("kayıt:"):
        return True, ilk[0].split(" · ")[0]
    return False, "çıkış %s %s" % (kod, (hata or "").strip()[-80:])


def s3_komutu():
    bolge = kr.ayar("MAESTRO_S3_REGION")
    return ayar.sir_komutu("s3", ["rclone", "--s3-provider", "Other", "--s3-env-auth", "--s3-endpoint", kr.ayar("MAESTRO_S3_ENDPOINT")] +
                           (["--s3-region", bolge] if bolge else []) +
                           ["-q", "lsf", "--max-depth", "1", ":s3:%s/hafiza/" % kr.ayar("MAESTRO_S3_BUCKET")])


def d_s3(o):
    kod, cikti, hata = _zincir_komutu(o, s3_komutu(), 40)
    if kod == 0 and "notlar/" in (cikti or ""):
        return True, "hafıza kovası okundu (%d girdi)" % len((cikti or "").split())
    return False, "çıkış %s %s" % (kod, (hata or "").strip()[-80:])


def _sensei(o, argv):
    kod, cikti, hata = o.calistir(argv, 20)      # normalde <1 sn (yerel merkez); 30 → 20: süre bütçesi (yukarıda)
    j = _son_json(cikti)
    return kod, j, hata


def d_sensei_kip(o):
    kod, j, hata = _sensei(o, ["maestro-sensei-kip", "durum"])
    if kod == 0 and isinstance(j, dict) and j.get("tamam"):
        return True, "sessiz" if j.get("sessiz") else "normal"
    return False, "çıkış %s %s" % (kod, (hata or "").strip()[-80:])


def d_sensei_zaman(o):
    kod, j, hata = _sensei(o, ["maestro-sensei-zaman", "liste"])
    if kod == 0 and isinstance(j, dict) and j.get("tamam"):
        z = j.get("zaman") or {}
        return True, "%d kayıt · eşitleme %s" % (len(j.get("liste") or []), z.get("esitleme", "?"))
    return False, "çıkış %s %s" % (kod, (hata or "").strip()[-80:])


def d_slack(o):
    kod, cikti, _ = o.calistir(["systemctl", "--user", "is-active", "maestro-slack.service"], 10)
    if (cikti or "").strip() != "active":
        return False, "servis %s" % ((cikti or "").strip() or "?")
    p = o.panel
    if p is None:
        return False, "panel yanıt vermedi; dinleyicinin bağlantısı bilinmiyor"
    n = (p.get("baglanti") or {}).get("slack_dinleyici")
    if not isinstance(n, int) or n < 1:
        return False, "panelin onay akışına bağlı değil"
    kod, cikti, _ = o.calistir(["sudo", "-n", "journalctl", "_SYSTEMD_USER_UNIT=maestro-slack.service", "-n", "400", "-o", "cat", "--no-pager"], 15)
    son = None
    for s in (cikti or "").splitlines() if kod == 0 else []:
        if "baglanti koptu" in s or "baglandi" in s:
            son = s.strip()
    if son is not None and "baglanti koptu" in son:
        return False, "Slack bağlantısı kopuk (günlük: %s)" % son[:60]
    return True, "panele bağlı" + (" · Slack: %s" % son[:30] if son else " · günlük okunamadı")


def d_hizli_yol(o):
    try:
        if o.panel_dizin not in sys.path:
            sys.path.insert(0, o.panel_dizin)
        hizli = importlib.import_module("hizli")
    except Exception as h:
        return False, "eşleyici yüklenemedi: %s" % type(h).__name__
    yanlis = []
    for soz, beklenen in HIZLI_ORNEKLER:
        e = hizli.eslestir(soz, ())
        if (e or {}).get("niyet") != beklenen:
            yanlis.append("%s→%s" % (soz, (e or {}).get("niyet")))
    return (not yanlis), ("%d/%d doğru" % (len(HIZLI_ORNEKLER) - len(yanlis), len(HIZLI_ORNEKLER))) + ("; yanlış: " + "; ".join(yanlis) if yanlis else "")


def _olay_esik():
    """MAESTRO_KANARYA_OLAY_SN; geçersiz ya da 60'tan küçükse OLAY_ESIK_SN (panel 30 sn'de bir çeker)."""
    try:
        v = int(str(kr.ayar("MAESTRO_KANARYA_OLAY_SN", "")).strip() or OLAY_ESIK_SN)
    except ValueError:
        return OLAY_ESIK_SN
    return v if v >= 60 else OLAY_ESIK_SN


def _panel_saglik(o):
    """d_panel'in bu turda okuduğu /saglik (ikinci istek yok); d_panel çalışmadıysa (--yalniz ortak) bir kez okunur."""
    if not o.panel_denendi:
        d_panel(o)
    return o.panel


def d_ortak(o):
    """(a) Ortak'a ulaşılıyor mu: kimliksiz sağlık ucu (ortak/sunucu.py _saglik: yalnız {"durum": "tamam"} ya da 503; belirteç, Infisical, araç
    çağrısı yok; panelin bağlantı ısıtmasıyla aynı uç); HTTP durumu gelmediyse (bağlantı düzeyi) bir kez daha. (b) Panelin son başarılı Engine olay
    çekimi eşikten taze mi: panel /saglik → engine_olay.yas_sn (monotonik; saat atlamasından etkilenmez), yoksa son_basari (eski panel). Panel
    yanıt vermediyse (b) düşüş sayılmaz (panel denetimi yakalar). Olaylar ucu burada ÇAĞRILMAZ: Ortak o uçta istemcinin teslim imlecini yazar
    (kopru.teslim_yaz). Kötü kısım ayrıntıda önce."""
    kotu, iyi = [], []
    durum, j, hata = _bir_kez_daha(o, 5.0, lambda z: o.http(kr.ayar("ORTAK_URL").rstrip("/") + "/saglik", z, basliklar=ORTAK_BASLIK), lambda s: s[0] == 0)
    if durum == 200 and isinstance(j, dict) and j.get("durum") == "tamam":
        iyi.append("servis tamam")
    else:
        kotu.append("servis: HTTP %s %s" % (durum, (j.get("durum") if isinstance(j, dict) else None) or hata or ""))
    esik = _olay_esik()
    p = _panel_saglik(o)
    e = p.get("engine_olay") if isinstance(p, dict) else None
    if p is None:
        iyi.append("olay çekimi bilinmiyor (panel yanıt vermedi)")
    elif not isinstance(e, dict):
        kotu.append("olay çekimi bilinmiyor: panel engine_olay vermiyor (eski panel?)")
    else:
        son, ek = e.get("son_basari"), (" · son hata: %s" % str(e["son_hata"])[:80]) if e.get("son_hata") else ""
        yas = e.get("yas_sn")
        if isinstance(yas, (int, float)) and not isinstance(yas, bool):
            yas = max(0, int(yas))
        elif isinstance(son, (int, float)) and not isinstance(son, bool) and son > 0:
            yas = max(0, int(o.saat() - son))
        else:
            yas = None
        if yas is not None:
            if yas <= esik:
                iyi.append("olay çekimi %d sn önce (imleç %s)%s" % (yas, e.get("imlec"), ek))
            else:
                kotu.append("olay çekimi eski: %d sn önce (eşik %d)%s" % (yas, esik, ek))
        elif isinstance(p.get("calisma_sn"), int) and p["calisma_sn"] <= esik:
            iyi.append("panel yeni başladı (%d sn), olay çekimi bekleniyor%s" % (p["calisma_sn"], ek))
        else:
            kotu.append("olay çekimi hiç başarılı olmadı (panel %s sn açık)%s" % (p.get("calisma_sn", "?"), ek))
    return not kotu, " · ".join(kotu + iyi)


def d_engine(o):
    """Engine'e Ortak üzerinden ulaşılıyor mu: `maestro-engine ajanlar --json` → Ortak `engine_ajanlar` (yazar değil, salt okunur) → Engine'e tek
    `GET /api/companies/<id>/agents`. Ajan uyandırmaz, görev açmaz, model çalıştırmaz. Ortak Engine'e ulaşamazsa da başarı döner ama ajanların
    canlı durumu boş gelir (engine.arac_ajanlar hatayı yutar): en az bir ajanın durumu dolu olmalı."""
    kod, cikti, hata = _zincir_komutu(o, ["maestro-engine", "ajanlar", "--json"], 20)     # maestro-secret (Infisical) + Ortak
    j = _son_json(cikti) if kod == 0 else None
    liste = j.get("ajanlar") if isinstance(j, dict) else None
    if not isinstance(liste, list):
        return False, "çıkış %s %s" % (kod, (hata or "").strip()[-80:])
    durumlu = [a for a in liste if isinstance(a, dict) and a.get("durum")]
    if not durumlu:
        return False, "Ortak yanıt verdi, Engine'den canlı durum gelmedi (%d ajan)" % len(liste)
    say = {}
    for a in durumlu:
        say[str(a["durum"])] = say.get(str(a["durum"]), 0) + 1
    return True, "%d/%d ajan canlı durumlu (%s)" % (len(durumlu), len(liste), ", ".join("%s %d" % kv for kv in sorted(say.items())))


DENETIMLER = [("merkez", d_merkez), ("ajanlar", d_ajanlar), ("panel", d_panel), ("hafiza", d_hafiza), ("s3", d_s3),
              ("sensei_kip", d_sensei_kip), ("sensei_zaman", d_sensei_zaman), ("slack", d_slack), ("hizli_yol", d_hizli_yol),
              ("ortak", d_ortak), ("engine", d_engine)]


def kapali_denetimler():
    """Bu kurulumda denetlenmeyenler: kümesi kapalı olanlar ve SENSEI cihazı tanımsızsa köprüleri. Açık ama eksik küme kapalı değildir, düşer."""
    acik = ayar.acik_kumeler()
    return {ad for ad, k in KUME.items() if k not in acik} | (set() if kr.ayar("MAESTRO_SENSEI_AJAN") else {"sensei_kip", "sensei_zaman"})


def denetle(o, secim=None, butce=TUR_BUTCE_SN):
    """Denetimler sırayla, tek tur bütçesiyle (butce sn, o.monotonik). Kalan bütçe ASGARI_SN'den azsa denetim çalıştırılmaz; çalışan denetimin
    her çağrısı kalan bütçeyle sınırlanır (Ortam._sure). İkisi de "atlandı" satırıdır: ok False (geçmedi), atlandi True (düşmedi de; sayaç ve
    bildirim için bkz. calistir). Yarıda kalan denetim de atlanır: bütçe bittiği için başlatılamayan çağrısı varsa (yeniden deneme değil: o
    ilk sonucu döndürür, _bir_kez_daha) ya da kırpılan çağrısı kendisi zaman aşımıyla bitip denetim düştüyse (o düşüş bütçeden, hizmetten
    değil). Kırpılmış çağrısıyla geçen, kırpılan çağrısına gerçek yanıt gelen ya da bütçe bitmeden düşen denetim aynen. BUTCESIZ denetim
    (dış çağrısı yok) bütçe dolsa da koşar."""
    o.son_an = o.monotonik() + butce
    sonuc, kapali = [], kapali_denetimler()
    for ad, f in DENETIMLER:
        if ad in kapali or (secim and ad not in secim):
            continue
        t0 = time.monotonic()
        o.kirpik_asim, atlandi = False, False
        if o.kalan() < ASGARI_SN and ad not in BUTCESIZ:
            ok, ayrinti, atlandi = False, ATLANDI, True
        else:
            try:
                neden = ayar.kume_neden(KUME[ad]) if ad in KUME else None      # küme açık ama ayarı eksik
                ok, ayrinti = (False, neden) if neden else f(o)
                if not ok and o.kirpik_asim and o.kalan() < ASGARI_SN:
                    ayrinti, atlandi = "%s (yarıda kesildi: %s)" % (ATLANDI, ayrinti), True
            except TurSuresiDoldu:
                ok, ayrinti, atlandi = False, ATLANDI + " (yarıda kesildi)", True
            except Exception as h:                   # bir denetimin hatası ötekileri durdurmaz
                ok, ayrinti = False, "denetim hatası: %s" % type(h).__name__
        x = {"ad": ad, "ok": bool(ok), "sure_ms": int((time.monotonic() - t0) * 1000), "ayrinti": str(ayrinti)[:200]}
        if atlandi:
            x["atlandi"] = True
        sonuc.append(x)
    return sonuc


def calistir(ortam=None, durum_yolu=None, bildirici=None, simdi=None, secim=None, ayarlar=None, durum=None):
    """Bir tur. durum: önceden okunmuş durum (bildirici onun "bildirim" alanını tutuyorsa aynı nesne verilmeli)."""
    o = ortam or Ortam()
    simdi = time.time() if simdi is None else simdi
    durum_yolu = durum_yolu or os.path.join(kr.durum_dizin(), "kanarya.json")
    d = durum if durum is not None else kr.json_oku(durum_yolu, {})
    t0 = time.monotonic()
    den = denetle(o, secim)
    son = {"an": time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime(simdi)), "ts": round(simdi, 1), "ok": all(x["ok"] for x in den),
           "sure_ms": int((time.monotonic() - t0) * 1000), "denetimler": den}
    kapali = sorted(kapali_denetimler())
    if kapali:
        son["kapali"] = kapali
    gecmis = (d.get("gecmis") or [])[-(GECMIS - 1):]
    kayit = {"ts": son["ts"], "ok": son["ok"], "dusen": [x["ad"] for x in den if not x["ok"] and not x.get("atlandi")],
             "sure_ms": son["sure_ms"]}
    atlanan = [x["ad"] for x in den if x.get("atlandi")]
    if atlanan:
        kayit["atlanan"] = atlanan              # yalnız atlanan varsa: olağan kayıt aynen
    gecmis.append(kayit)
    ardisik = d.get("ardisik") or {}
    atlama = d.get("ardisik_atlanan")
    atlama = dict(atlama) if isinstance(atlama, dict) else {}   # eski durum dosyasında alan yok: boş
    # Atlanan denetimin gerçek düşüş sayacı olduğu gibi kalır ve düşüş bildirimi olmaz: artsaydı bütçe yüzünden sahte alarm, sıfırlansaydı ya
    # da "düzeldi" gitseydi süren gerçek düşüş gizlenirdi (bir sonraki koşusu kaldığı yerden sayar; açık alarm açık kalır). Atlanmanın kendi
    # sayacı ayrıdır (ardisik_atlanan): ESIK turda bir kez uyarır (aşağıda); denetim koşunca (geçsin ya da düşsün) düşer.
    for x in den:
        if x.get("atlandi"):
            n = atlama.get(x["ad"])
            atlama[x["ad"]] = (n if isinstance(n, int) and not isinstance(n, bool) and n > 0 else 0) + 1
        else:
            ardisik[x["ad"]] = 0 if x["ok"] else ardisik.get(x["ad"], 0) + 1
            atlama.pop(x["ad"], None)
    d.update(son=son, gecmis=gecmis, ardisik=ardisik)
    _atlama_yaz(d, atlama)
    kr.json_yaz(durum_yolu, d)          # bildirimden ÖNCE: bildirim sırasında birimin süresi dolarsa tur ve ardışık sayaç kaybolmasın
    bl = bildirici or kr.Bildirici(kr.kaynak_etiketi("Kanarya"), d.setdefault("bildirim", {}), simdi=simdi,
                                   aralik=kr.sessiz_saat_coz((ayarlar or {}).get("MAESTRO_SESSIZ_SAAT") or kr.ayar("MAESTRO_SESSIZ_SAAT", "23-8")),
                                   konu=kr.yerel_konu())
    for x in den:
        a, u = "denetim:" + x["ad"], "atlama:" + x["ad"]
        if x.get("atlandi"):
            if atlama.get(x["ad"], 0) >= ESIK and not bl.acik(u):
                bl.alarm(u, "Kanarya: %s denetlenemiyor" % AD.get(x["ad"], x["ad"]),
                         "🐤 %s · %s %d turdur denetlenemiyor (tur süresi yetmiyor)" % (x["ad"], AD.get(x["ad"], x["ad"]), atlama[x["ad"]]),
                         "uyari", telefon_iste=False)
                kr.json_yaz(durum_yolu, d)
            continue
        if x["ok"] and bl.acik(u):              # yeniden koştu ve geçti: uyarı aynı mesajda kapanır (birleşik konu açık kalmasın); yeni mesaj, telefon yok
            bl.duzeldi(u, "%s yeniden denetleniyor" % AD.get(x["ad"], x["ad"]), "🐤 %s · %s" % (x["ad"], x["ayrinti"]), not_="yeniden denetlendi")
            kr.json_yaz(durum_yolu, d)
        if x["ok"]:
            if bl.acik(a):
                bl.duzeldi(a, "%s yeniden geçiyor" % AD.get(x["ad"], x["ad"]), "🐤 %s · %s" % (x["ad"], x["ayrinti"]))
                kr.json_yaz(durum_yolu, d)      # her bildirimden sonra: sonraki bildirimde süre dolarsa bu bildirimin kaydı kalır
        elif ardisik[x["ad"]] >= ESIK and not bl.acik(a):
            bl.alarm(a, "Kanarya: %s düşüyor" % AD.get(x["ad"], x["ad"]),
                     "🐤 %s · ❗ %s · %d ardışık tur (5 dk arayla)" % (x["ad"], x["ayrinti"], ardisik[x["ad"]]), "orta")
            kr.json_yaz(durum_yolu, d)
        # Koştu ve düştü: uyarı yalnız gerçek düşüş alarmı açıksa (önceden ya da az önce açıldı) ve ondan SONRA kapanır; alarm henüz yoksa
        # (ardışık düşüş < ESIK) açık kalır, Slack çağrısı yok ("düzeldi" izlenimi vermesin; sonraki turda geçerse ya da alarm açılırsa kapanır).
        if not x["ok"] and bl.acik(u) and bl.acik(a):
            bl.duzeldi(u, "%s denetlendi, düşüyor" % AD.get(x["ad"], x["ad"]), "🐤 %s · ❗ %s" % (x["ad"], x["ayrinti"]),
                       not_="gerçek düşüş alarmına devredildi")
            kr.json_yaz(durum_yolu, d)
    bl.sabah()
    bl.temizle()
    d.update(son=son, gecmis=gecmis, ardisik=ardisik)
    _atlama_yaz(d, atlama)
    kr.json_yaz(durum_yolu, d)
    return son


def _atlama_yaz(d, atlama):
    """ardisik_atlanan yalnız atlanan denetim varken dosyada durur: olağan turun durum dosyası eskisiyle aynı."""
    if atlama:
        d["ardisik_atlanan"] = atlama
    else:
        d.pop("ardisik_atlanan", None)


def metin(son, d=None):
    dusen = [x for x in son["denetimler"] if not x["ok"] and not x.get("atlandi")]
    atlanan = [x for x in son["denetimler"] if x.get("atlandi")]
    bas = "HEPSİ GEÇTİ" if son["ok"] else " · ".join((["DÜŞEN VAR"] if dusen or not atlanan else []) +
                                                     (["%d ATLANDI (tur süresi doldu)" % len(atlanan)] if atlanan else []))
    s = ["Kanarya · %s · %s · %d ms" % (son["an"], bas, son["sure_ms"])]
    for x in son["denetimler"]:
        s.append("  %s %-13s %5d ms  %s" % ("✓" if x["ok"] else ("–" if x.get("atlandi") else "✗"), x["ad"], x["sure_ms"], x["ayrinti"]))
    if son.get("kapali"):
        s.append("  kapalı: " + ", ".join(son["kapali"]))
    if d:
        g = d.get("gecmis") or []
        if g:
            s.append("Geçmiş: %d tur, %d tamamen geçti; ardışık düşüş: %s" % (
                len(g), sum(1 for x in g if x["ok"]),
                ", ".join("%s %d" % kv for kv in sorted((d.get("ardisik") or {}).items()) if kv[1]) or "yok"))
    return "\n".join(s)


def ana(argv=None, cikis=None):
    cikis = cikis or sys.stdout
    a = argparse.ArgumentParser(prog="maestro-kanarya", description="Yan etkisiz sentetik denetimler (ayrıntı: kanarya.py başı).")
    a.add_argument("komut", nargs="?", default="calistir", choices=("calistir", "durum"))
    a.add_argument("--json", action="store_true")
    a.add_argument("--durum", dest="durum_yolu")
    a.add_argument("--yalniz", action="append", default=[], help="yalnız bu denetim (birden çok verilebilir)")
    g = a.parse_args(argv)
    yol = g.durum_yolu or os.path.join(kr.durum_dizin(), "kanarya.json")
    if g.komut == "durum":
        d = kr.json_oku(yol, {})
        if not d.get("son"):
            print("Kanarya hiç çalışmadı.", file=cikis)
            return 1
        print(json.dumps(d, ensure_ascii=False, indent=1) if g.json else metin(d["son"], d), file=cikis)
        return 0
    son = calistir(durum_yolu=yol, secim=set(g.yalniz) or None)
    print(json.dumps(son, ensure_ascii=False, indent=1) if g.json else metin(son, kr.json_oku(yol, {})), file=cikis)
    return 0 if son["ok"] else 1


if __name__ == "__main__":
    sys.exit(ana())
