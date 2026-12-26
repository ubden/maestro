# -*- coding: utf-8 -*-
"""Konsol onay kartının Slack DM'i: saf işlevler (kart sözlüğü + sonuç -> Slack yükü), gizli değer maskeleyici ve
düğme değeri çözücü. Ağa gitmez. Yalnız Slack dinleyicisi (`~/maestro-slack/slack.py`) kullanır.

Kart panelin yerel akışından (`GET /api/onay-slack/akis`) gelir: id, nonce, arac, komut, komut_uzunluk, aciklama, dizin,
her_zaman, zaman, bitis. `nonce` panelin kart başına ürettiği rastgele değerdir; yalnız düğme değerine girer, mesaj
metnine ve diske yazılmaz (`kart_ozeti` onu atar).

Biçim (Slack bildirim kuralı; posta önizlemesiyle aynı, bkz. slack_onizleme.py):
- Gönderen uygulamanın kendisidir: `username` / `icon_url` KULLANILMAZ.
- Gönderen adının altında üst düzey `context` etiketi: küçük simge + kalın ad · Onay (slack_onizleme.ust_satir).
- İçerik renkli şeritli tek `attachments` girdisinde, kompakt: durum + araç satırı, komut kod bloğunda (~600 karakter,
  en çok 12 satır, "… (N karakter daha)"), tek satır ayrıntı (açıklama, dizin, her zaman sorulur, son saat), Onayla/Reddet.
- Sonuç gelince aynı mesaj güncellenir (`chat.update`): başlığa kısa not ("Onaylandı · 14:32 · Slack"), araç adının
  üstü çizilir, düğmeler kalkar.

Komut ve açıklama modelden gelir, güvenilmezdir:
- Slack mrkdwn denetim karakterleri (&, <, >) kaçışlanır: bağlantı, `<@U..>` / `<!here>` anması kurulamaz; metin
  nesneleri `verbatim: true` (çıplak adres, #kanal, @ad bağlantıya dönmez).
- Kod bloğunda art arda gelen ` karakterleri sıfır genişlikli boşlukla ayrılır: komut ``` ile bloğu erken kapatıp
  biçimli metin yazamaz. Denetim ve yön karakterleri (RTL override gibi, komutu gözle farklı gösterebilir) görünür
  bir işarete (�) çevrilir.
- Gizli değere benzeyenler (Bearer ..., password=..., bilinen belirteç önekleri, uzun rastgele diziler, adresteki
  parola) Slack'te maskelenir; kaç değerin maskelendiği yazılır. Maskenin içine yalnız düz değer girer, kabuk denetim
  karakteri girmez: maskeleme çalışacak kodu gizleyemez. Konsol kartı bundan etkilenmez.
- Komut kısaltıldıysa (600 karakter / 12 satır) Slack'te Onayla düğmesi yoktur, yalnız Reddet: patron görmediği bir
  parçayı Slack'ten onaylayamaz (panel de `slackta_tam` ile denetler); onay konsoldan verilir.
- Araç ÇIKTISI hiçbir zaman gelmez ve yazılmaz.

Masa posta duyurusu (Aşama 7.4, sahibin 2026-11-30 kararı): `masa_duyuru_mesaji` masadan kabul edilen her posta onayını
DM'e YENİ satır olarak kurar (bildirim düşsün; bir güvenlik duyurusudur, kartın durum güncellemesi değil): alıcılar, konu,
ajan, gönderen kutu, saat; gövde ve komut gelmez. Aynı kaçış kuralları (notr) geçerlidir.

Onay izi (sahibin 2026-12-01 kararı): giden mesaj ve altyapı değişikliği kartları (panelde OTO_DISI ya da HER_ZAMAN_IS) nasıl
sonuçlanırsa sonuçlansın DM'de tek kompakt satır bırakır. Kart Slack'e düğmeli düşmüşse o mesaj yerinde güncellenir; hiç
düşmemişse (otomatik onaylandı) `mesaj(kart, sonuc, kisa=True)` ile YENİ, kapanmış hâlde bir mesaj yazılır. İz satırında: kart
özeti (araç, kısaltılmış ve maskeli komut; posta aracında alıcı ve konu), nasıl sonuçlandığı (başlıkta; otomatik onayda
sahibin o turdaki son sözü "sözlü teyit" olarak, en çok 120 karakter, maskeli ve kaçışlı), saat ve turun kaynağı (konsol, Ana
PC penceresi, SENSEI, Slack). Kartta `etiket: "SENSEI"` varsa üst etiket "SENSEI"dir (simgesi MAESTRO_SLACK_SENSEI_SIMGE).
Slack'ten başlatılan işteki "her zaman sor" koruma kartı (`yalniz_ret`) Slack'ten onaylanamaz: Onayla düğmesi yoktur.
"""
from __future__ import annotations

import json
import re
import time

from slack_onizleme import SENSEI_ETIKET, _duz, _md, kac, notr, ust_satir  # noqa: F401 (kac: slack.py)

ISLEV = "Onay"
IZ_ISLEV = "Onay izi"                          # otomatik onaylanan kartın yeni iz mesajı
KOMUT_EN_COK, SATIR_EN_COK = 600, 12          # kod bloğunda gösterilen en çok karakter / satır
IZ_KOMUT_EN_COK, IZ_SATIR_EN_COK = 200, 4      # iz mesajında (kompakt) komut
SOZ_EN_COK = 120                               # sözlü teyit alıntısı
KOD_KACISLI_EN_COK = 2400                      # kaçışlanmış kod bloğu (Slack bölüm metni en çok 3000)
ID_RE = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")
NONCE_RE = re.compile(r"^[A-Za-z0-9_-]{16,64}$")
EYLEMLER = ("onay_izin", "onay_ret")

# durum: (emoji, başlık, şerit rengi, düğmeli mi, araç adının üstü çizili mi)
DURUMLAR = {
    "bekliyor": ("🟡", "Onay bekliyor", "#FFC859", True, False),
    "izin": ("✅", "Onaylandı", "#2EB67D", False, True),
    "oto": ("✅", "Otomatik onaylandı", "#2EB67D", False, True),
    "ret": ("⛔", "Reddedildi", "#97AAB3", False, True),
    "sure": ("⌛", "Süre doldu", "#97AAB3", False, True),
    "kapandi": ("⚪", "Oturum kapandı", "#97AAB3", False, True),
    "gecersiz": ("⚪", "Artık geçerli değil", "#97AAB3", False, True),
}
HER_ZAMAN = ("🟠", "#FFA059")                  # bekliyor + otomatik onayda bile sorulan komut
KAYNAKLI = {("izin", "konsol"): "Konsoldan onaylandı", ("izin", "bildirim"): "Telefondan onaylandı",
            ("ret", "konsol"): "Konsoldan reddedildi", ("ret", "bildirim"): "Telefondan reddedildi",
            # Aşama 7.4: PC'deki masa penceresinden (sesle ya da düğmeyle); panel kim alanına ajan kimliğini koyar
            ("izin", "masa-ses"): "Masadan sesle onaylandı", ("izin", "masa-el"): "Masadan elle onaylandı",
            ("ret", "masa-ses"): "Masadan sesle reddedildi", ("ret", "masa-el"): "Masadan elle reddedildi"}

_DENETIM = re.compile(r"[\x00-\x08\x0b-\x1f\x7f\u200b-\u200f\u202a-\u202e\u2060-\u2069\ufeff]")
_ZWSP = "\u200b"
_GIZLE = "••••"

# Maskelenen değer yalnız "durgun" karakterlerden oluşabilir: kabuk denetim karakterleri ($ ( ) ` < > { } ; | & ' " \ * ?
# boşluk) asla maskenin içine girmez. Böylece "API_KEY=$(curl ...)" gibi bir komutta çalışacak kod maskelenip patrondan
# gizlenemez: yalnız düz bir değer gizlenir, ardından gelen kod görünür kalır.
_DURGUN = r"A-Za-z0-9._~+/=%,:-"
_ANAHTAR_ADI = (r"(?:pass(?:word|wd)?|pwd|parola|şifre|sifre|secret|token|api[-_]?key|apikey|access[-_]?token|client[-_]?secret|"
                r"private[-_]?key|authorization|cookie|x-maestro-yerel|xi-api-key|api-access-token|x-n8n-api-key)")
# Sıra önemli: önce anahtar=değer ve başlıklar (anahtar adı görünür kalır), sonra tanınan belirteçler, en son uzun diziler.
_GIZLI = [
    (re.compile(r"(?i)\b(bearer|basic|token)(\s+)([A-Za-z0-9._~+/=-]{8,})"), lambda m: m.group(1) + m.group(2) + _GIZLE),
    (re.compile(r"(?i)(--" + _ANAHTAR_ADI + r"(?:=|\s+)[\"']?)(?!(?:bearer|basic|token)\s)([" + _DURGUN + r"]+)"), lambda m: m.group(1) + _GIZLE),
    (re.compile(r"(?i)(" + _ANAHTAR_ADI + r"[A-Za-z0-9_-]*[\"']?\s*[:=]\s*[\"']?)(?!(?:bearer|basic|token)\s)([" + _DURGUN + r"]+)"),
     lambda m: m.group(1) + _GIZLE),
    (re.compile(r"(\s(?:-u|--user)\s+[\"']?[A-Za-z0-9._%+@-]+:)([" + _DURGUN + r"]+)"), lambda m: m.group(1) + _GIZLE),
    (re.compile(r"(?i)(://[^/\s:@]+:)([A-Za-z0-9._~+=%,-]+)@"), lambda m: m.group(1) + _GIZLE + "@"),
    (re.compile(r"\b(?:xox[abposre]-|xapp-|sk-|ghp_|gho_|ghu_|ghs_|ghr_|github_pat_|glpat-|AKIA)[A-Za-z0-9_-]{8,}"),
     lambda m: m.group(0)[:4] + _GIZLE),
    (re.compile(r"\beyJ[A-Za-z0-9_-]{6,}\.[A-Za-z0-9_-]{6,}\.[A-Za-z0-9_-]*"), lambda m: "eyJ" + _GIZLE),
    # Özel anahtar yalnız BEGIN ile END arasında base64'ten başka bir şey yoksa gizlenir (arasına kod saklanamaz)
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[A-Za-z0-9+/=\s]*-----END [A-Z ]*PRIVATE KEY-----"), lambda m: "[özel anahtar " + _GIZLE + "]"),
    # Uzun rastgele dizi: en az 32 karakter, içinde hem harf hem rakam (yollar ve sözcükler genelde bu kadar uzun ve karışık değildir)
    (re.compile(r"(?<![A-Za-z0-9_+=-])(?=[A-Za-z0-9_+=-]*[0-9])(?=[A-Za-z0-9_+=-]*[A-Za-z])[A-Za-z0-9_+=-]{32,}"),
     lambda m: m.group(0)[:4] + _GIZLE),
]


def maskele_say(s):
    """(maskeli metin, maskelenen parça sayısı)."""
    s, n = str(s if s is not None else ""), 0
    for kalip, yerine in _GIZLI:
        s, k = kalip.subn(yerine, s)
        n += k
    return s, n


def maskele(s):
    """Gizli değere benzeyen parçaları "••••" ile değiştirir (yalnız Slack'te gösterilen metin için)."""
    return maskele_say(s)[0]


def _kod_kac(s):
    s = kac(s)
    s = re.sub(r"`(?=`)", "`" + _ZWSP, s)       # ``` dizisi oluşamaz: blok erken kapanmaz
    if s.startswith("`"):
        s = _ZWSP + s
    if s.endswith("`"):
        s += _ZWSP
    return s if s.strip() else "(boş)"


def kod_blogu(metin, uzunluk=None, en=KOMUT_EN_COK, satir=SATIR_EN_COK):
    """Komutu güvenli bir Slack kod bloğuna çevirir. (blok, gösterilmeyen karakter sayısı) döndürür.
    `uzunluk`: komutun panelde bilinen tam uzunluğu (akışa kırpılmış gelmişse kalan sayıya eklenir)."""
    ham = str(metin if metin is not None else "")
    s = _DENETIM.sub("�", maskele(ham.replace("\r\n", "\n"))).rstrip()   # sondaki boşluk/satır sonu çalışmayı değiştirmez
    eksik = max(0, int(uzunluk or 0) - len(ham)) if uzunluk else 0
    kes = s[:en]
    satirlar = kes.split("\n")
    if len(satirlar) > satir:
        kes = "\n".join(satirlar[:satir])
    govde = _kod_kac(kes)
    while len(govde) > KOD_KACISLI_EN_COK and kes:     # & < > kaçışı metni uzatır: bölüm sınırını aşmasın
        kes = kes[: int(len(kes) * 0.8)]
        govde = _kod_kac(kes)
    return "```" + govde + "```", len(s) - len(kes) + eksik


def slackta_tam(komut, uzunluk=None):
    """Komut Slack'te kısaltılmadan gösterilir mi? Değilse Slack mesajında Onayla düğmesi yoktur (yalnız Reddet) ve panel
    Slack'ten gelen onayı reddeder: patron görmediği bir parçayı Slack'ten onaylayamaz. (Maskelenen yerler yalnız düz
    değerdir, kod içeremez; bkz. _DURGUN.)"""
    return kod_blogu(komut, uzunluk)[1] == 0


def _saat(z):
    try:
        return time.strftime("%H:%M", time.localtime(float(z)))
    except (TypeError, ValueError, OverflowError, OSError):
        return ""


def sonuc_durumu(sonuc):
    """Panelin sonuç sözlüğünden ({karar, kaynak, zaman}) (durum, başlık, not) çıkarır."""
    if not sonuc:
        return "bekliyor", None, None
    karar = str(sonuc.get("karar") or "")
    durum = karar if karar in DURUMLAR and karar != "bekliyor" else "gecersiz"
    kaynak = str(sonuc.get("kaynak") or "")
    baslik = KAYNAKLI.get((durum, kaynak))
    saat = _saat(sonuc.get("zaman")) if sonuc.get("zaman") else ""
    yer = "Slack" if kaynak == "slack" else ""
    if kaynak.startswith("masa-"):
        kim = str(sonuc.get("kim") or "")
        yer = "Masa" + (" " + kim if re.fullmatch(r"aj_[0-9a-f]{12}", kim) else "")
    not_ = " · ".join(x for x in (saat, yer) if x)
    return durum, baslik, not_ or None


def dugme_degeri(kimlik, nonce):
    """Düğmenin taşıdığı tek veri: onay kimliği ve panelin bu kart için ürettiği nonce."""
    return json.dumps({"id": str(kimlik), "n": str(nonce)}, separators=(",", ":"))


def deger_coz(deger):
    """Düğme değerini doğrular: (kimlik, nonce) ya da None. Mesaj metnine hiçbir şekilde bakılmaz."""
    try:
        v = json.loads(deger or "")
    except (TypeError, ValueError):
        return None
    if not isinstance(v, dict):
        return None
    kimlik, nonce = str(v.get("id") or ""), str(v.get("n") or "")
    if not (ID_RE.match(kimlik) and NONCE_RE.match(nonce)):
        return None
    return kimlik, nonce


def _posta_ozeti(p):
    """Kartın posta bilgisi ({kime: [...], konu}) -> "📨 alıcı, alıcı · konu" (boşsa "")."""
    if not isinstance(p, dict):
        return ""
    kime = [str(x) for x in (p.get("kime") or []) if str(x).strip()][:20]
    konu = p.get("konu")
    if not kime and not (isinstance(konu, str) and konu.strip()):
        return ""
    alici = ", ".join(notr(x, 80) for x in kime[:3]) + (f" (+{len(kime) - 3})" if len(kime) > 3 else "") if kime else "alıcı yok"
    return "📨 " + alici + (f" · {notr(konu, 100)}" if isinstance(konu, str) and konu.strip() else "")


def kart_ozeti(kart):
    """Diske yazılacak kart: nonce yok, komut maskeli ve kısaltılmış (sonuç mesajını yeniden kurmaya yeter)."""
    k = kart or {}
    komut = str(k.get("komut") or "")
    p = k.get("posta") if isinstance(k.get("posta"), dict) else None
    return {"id": str(k.get("id") or ""), "arac": str(k.get("arac") or "")[:120], "komut": maskele(komut)[:2000],
            "komut_uzunluk": int(k.get("komut_uzunluk") or len(komut)), "aciklama": maskele(k.get("aciklama") or "")[:300],
            "dizin": str(k.get("dizin") or "")[:300], "her_zaman": bool(k.get("her_zaman")),
            "zaman": int(k.get("zaman") or 0), "bitis": int(k.get("bitis") or 0),
            "etiket": SENSEI_ETIKET if str(k.get("etiket") or "").upper() == SENSEI_ETIKET else "",
            "yer": str(k.get("yer") or "")[:60], "yalniz_ret": bool(k.get("yalniz_ret")),
            "posta": {"kime": [str(x)[:200] for x in (p.get("kime") or [])][:20], "konu": p.get("konu") if isinstance(p.get("konu"), str) else None}
            if p else None}


def mesaj(kart, sonuc=None, kisa=False):
    """Kart (ve varsa sonuç) -> `chat.postMessage` / `chat.update` yükü (kanal ve ts hariç).

    `sonuc`: None (bekliyor) ya da panelin {karar: izin|ret|sure|oto|kapandi|gecersiz, kaynak: slack|konsol|bildirim|..., zaman,
    soz?}. `soz` yalnız otomatik onayda gelir: turu başlatan sahibin son sözü ("sözlü teyit"). `kisa`: otomatik onaylanan kartın
    yeni iz mesajı (komut en çok 200 karakter / 4 satır, etiket "Onay izi")."""
    k = kart or {}
    kimlik, nonce = str(k.get("id") or ""), str(k.get("nonce") or "")
    her_zaman = bool(k.get("her_zaman"))
    durum, baslik, not_ = sonuc_durumu(sonuc)
    emoji, varsayilan, renk, dugmeli, cizili = DURUMLAR[durum]
    baslik = baslik or varsayilan
    if durum == "bekliyor" and her_zaman:
        emoji, renk = HER_ZAMAN
    dugmeli = dugmeli and bool(ID_RE.match(kimlik) and NONCE_RE.match(nonce))
    yalniz_ret = bool(k.get("yalniz_ret"))

    arac = notr(k.get("arac") or "?", 80)
    bas = f"{emoji} *{kac(baslik)}*" + (f" · {notr(not_, 60)}" if not_ else "") + "  ·  " + (f"~{arac}~" if cizili else f"*{arac}*")
    if kisa:
        kod, kalan = kod_blogu(k.get("komut"), k.get("komut_uzunluk"), IZ_KOMUT_EN_COK, IZ_SATIR_EN_COK)
    else:
        kod, kalan = kod_blogu(k.get("komut"), k.get("komut_uzunluk"))
    govde = kod + (f"\n… ({kalan} karakter daha)" if kalan > 0 else "")
    bloklar = [{"type": "section", "text": _md(bas)}, {"type": "section", "text": _md(govde)}]
    gizlenen = maskele_say(k.get("komut"))[1]

    ayr = []
    if durum == "oto":                                  # nasıl onaylandı: otomatik onay + sahibin o turdaki son sözü
        soz = " ".join(str((sonuc or {}).get("soz") or "").split())
        ayr.append(f"🗣️ Sözlü teyit: «{notr(maskele(soz), SOZ_EN_COK)}»" if soz else "🗣️ Sözlü teyit yok")
    posta = _posta_ozeti(k.get("posta"))
    if posta:
        ayr.append(posta)
    if str(k.get("yer") or "").strip():
        ayr.append("📍 " + notr(k.get("yer"), 40))
    if str(k.get("aciklama") or "").strip():
        ayr.append("📝 " + notr(maskele(k.get("aciklama")), 160))
    if str(k.get("dizin") or "").strip() and not kisa:
        ayr.append("📁 " + notr(k.get("dizin"), 120))
    if her_zaman and not sonuc:
        ayr.append("🔒 Otomatik onayda bile sorulur")
    if gizlenen:
        ayr.append(f"🔑 {gizlenen} gizli değer maskelendi")
    if dugmeli and yalniz_ret:
        ayr.append("🖥️ Slack'ten başlatılan işte bu kart yalnız konsoldan onaylanır")
    elif dugmeli and kalan > 0:
        ayr.append("🖥️ Komutun tamamı burada görünmüyor: onaylamak için konsolu açın")
    if dugmeli and k.get("bitis"):
        ayr.append("⏱️ Son: " + _saat(k.get("bitis")))
    if ayr:
        bloklar.append({"type": "context", "elements": [_md("   ·   ".join(ayr))]})

    if dugmeli:
        deger = dugme_degeri(kimlik, nonce)
        elemanlar = []
        if kalan == 0 and not yalniz_ret:  # patron görmediği bir parçayı Slack'ten onaylayamaz (panel de denetler)
            izin = {"type": "button", "action_id": "onay_izin", "style": "primary", "value": deger, "text": _duz("Onayla")}
            if her_zaman:
                izin["confirm"] = {"title": _duz("Onaylansın mı?"),
                                   "text": _md("Bu komut otomatik onayda bile sorulanlardandır."),
                                   "confirm": _duz("Onayla"), "deny": _duz("Bekle"), "style": "danger"}
            elemanlar.append(izin)
        elemanlar.append({"type": "button", "action_id": "onay_ret", "style": "danger", "value": deger, "text": _duz("Reddet")})
        bloklar.append({"type": "actions", "block_id": "onay_" + kimlik[:40], "elements": elemanlar})

    ozet = f"{emoji} {baslik}" + (f" · {notr(not_, 60)}" if not_ else "") + f": {notr(k.get('arac') or '?', 60)}"
    komut_kisa = notr(maskele(k.get("komut")), 80)
    if komut_kisa:
        ozet += " · " + komut_kisa
    return {
        "text": ozet,
        "blocks": [ust_satir(IZ_ISLEV if kisa else ISLEV, sensei=str(k.get("etiket") or "").upper() == SENSEI_ETIKET)],
        "attachments": [{"color": renk, "blocks": bloklar}],
        "unfurl_links": False, "unfurl_media": False,
    }


DUYURU_ISLEV = "Masa onayı"
DUYURU_RENK = "#FFA059"                         # 🟠 Orta: geri alınamayan iş, sahte tıklama/ses üretilebilen yerden onaylandı


def masa_duyuru_mesaji(v):
    """Masadan (PC'deki pencereden) kabul edilen posta onayının sahibine anında duyurusu: DM'e YENİ satır (telefonda bildirim
    düşsün; kartın kendi mesajı ayrıca yerinde güncellenir). Panelin `masa_duyuru` olayından ({tur, id, kaynak: masa-ses|
    masa-el, kime[], kutu, konu (None: karttan okunamadı), ajan, ad, zaman}) kurulur; gövde ve komut gelmez, yazılmaz.
    Biçim: "🟠 Masadan sesle onaylandı: <alıcı>, <konu>, ajan <ad>" + tek satır ayrıntı (gönderen kutu, saat, kimlik)."""
    v = v if isinstance(v, dict) else {}
    ne = "sesle" if v.get("kaynak") == "masa-ses" else "elle"
    kime = [str(x) for x in (v.get("kime") or []) if str(x).strip()]
    alici = ", ".join(notr(x, 120) for x in kime[:6]) + (f" (+{len(kime) - 6})" if len(kime) > 6 else "") if kime \
        else "_alıcı karttan okunamadı_"
    konu = v.get("konu")
    konu_m = "_konu karttan okunamadı_" if konu is None else (f"*{notr(konu, 160)}*" if str(konu).strip() else "_(konu yok)_")
    ajan = str(v.get("ajan") or "")
    ajan = ajan if re.fullmatch(r"aj_[0-9a-f]{12}", ajan) else ""
    ad = notr(v.get("ad"), 64) or ajan or "?"
    bas = f"🟠 *Masadan {ne} onaylandı*: {alici}, {konu_m}, ajan {ad}"
    ayr = []
    if str(v.get("kutu") or "").strip():
        ayr.append("👤 " + notr(v.get("kutu"), 120))
    saat = _saat(v.get("zaman")) if v.get("zaman") else ""
    if saat:
        ayr.append("🕐 " + saat)
    if ajan:
        ayr.append("🖥️ Masa " + ajan)
    ayr.append("📧 Taslak" if v.get("tur") == "taslak" else "🔐 İzin kartı")
    ayr.append("Siz onaylamadıysanız konsolu açın")
    ozet = f"🟠 Masadan {ne} onaylandı: " + (", ".join(notr(x, 60) for x in kime[:3]) or "alıcı yok") + \
        (f", {notr(konu, 60)}" if konu else "") + f", ajan {ad}"
    return {
        "text": ozet,
        "blocks": [ust_satir(DUYURU_ISLEV)],
        "attachments": [{"color": DUYURU_RENK, "blocks": [{"type": "section", "text": _md(bas)},
                                                          {"type": "context", "elements": [_md("   ·   ".join(ayr))]}]}],
        "unfurl_links": False, "unfurl_media": False,
    }


def guncelleme_yuku(yuk, kanal, ts):
    """`chat.update` gövdesi: kanal ve ts eklenir, yalnız postMessage'a ait alanlar atılır."""
    return dict({k: v for k, v in yuk.items() if k not in ("unfurl_links", "unfurl_media")}, channel=kanal, ts=ts)
