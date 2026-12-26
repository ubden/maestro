# -*- coding: utf-8 -*-
"""Posta önizlemesinin Slack DM'i: saf işlev (önizleme sözlüğü + durum -> Slack yükü). Ağa gitmez.

Biçim (Slack bildirim kuralı):
- Gönderen uygulamanın kendisidir: `username` / `icon_url` KULLANILMAZ.
- Gönderen adının hemen altında üst düzey `context` etiketi: küçük simge + kalın etiket · Posta. Etiket MAESTRO_BILDIRIM_ETIKET,
  simge MAESTRO_SLACK_SIMGE ayarıdır (ayar.py; çağrı anında okunur); simge boşsa resim öğesi hiç konmaz.
- İçerik durum rengine göre şeritli tek `attachments` girdisinde, kompakt Block Kit: başlık satırı (durum + konu,
  altında kimden -> kime), yeni gövdenin ilk ~300 karakteri, tek satır ayrıntı (ekler, uyarılar, özet), düğmeler.
  Alan ızgarası (`fields`) yok.
- Durum değişince aynı mesaj güncellenir (`chat.update`); bitince (gönderildi, vazgeçildi, taslak değişti) başlığın
  üstü çizilir ve düğmeler kalkar.

E-posta içeriği güvenilmezdir:
- Slack mrkdwn denetim karakterleri (&, <, >) kaçışlanır: içerik `<url|metin>` bağlantısı, `<@U..>` / `<!here>`
  anması ya da `<#C..>` kanal bağlantısı kuramaz.
- Bütün mrkdwn metin nesneleri `verbatim: true`: Slack çıplak adresleri, #kanal ve @ad yazılarını kendiliğinden
  bağlantıya çevirmez. Ek önlem olarak `://` ve `www.` sıfır genişlikli boşlukla kırılır, `:emoji:` kodları bozulur.
- Biçim karakterleri (* ~ ` ve sözcük sınırındaki _) benzer görünen karakterlerle değiştirilir: içerik kalın/üstü
  çizili yazı ya da sahte durum satırı çizemez; sözcük içindeki _ (ad_soyad@...) olduğu gibi kalır.
"""
from __future__ import annotations

import json
import os
import re
import sys

BURA = os.path.dirname(os.path.abspath(__file__))
for _d in (os.path.dirname(BURA), os.path.join(BURA, "..", "pi", "lib")):       # kurulu: /usr/local/lib/maestro · depo: sunucu/pi/lib
    if os.path.isfile(os.path.join(_d, "ayar.py")):
        if _d not in sys.path:
            sys.path.append(_d)
        break
import ayar  # noqa: E402

ISLEV = "Posta"
SENSEI_ETIKET = "SENSEI"                       # SENSEI kaynaklı iş
GOVDE_KISA = 300
EN_COK_ADRES, EN_COK_EK, EN_COK_UYARI = 6, 5, 3

# durum: (emoji, başlık, şerit rengi, düğmeler var mı, başlığın üstü çizili mi)
DURUMLAR = {
    "bekliyor": ("📧", "Onay bekliyor", "#FFC859", True, False),
    "gonderiliyor": ("⏳", "Gönderiliyor…", "#7499FF", False, False),
    "isleniyor": ("⏳", "Siliniyor…", "#7499FF", False, False),
    "gonderildi": ("✅", "Gönderildi", "#2EB67D", False, True),
    "vazgecildi": ("🗑️", "Vazgeçildi", "#97AAB3", False, True),
    "degisti": ("🔄", "Taslak değişti", "#97AAB3", False, True),
    "hata": ("🔴", "Gönderilemedi", "#E97659", False, False),
    "belirsiz": ("🚨", "Sonuç belirsiz", "#E45959", False, False),
}
UYARILI = ("⚠️", "#FFA059")      # bekliyor + en az bir uyarı

_DENETIM = re.compile(r"[\x00-\x08\x0b-\x1f\x7f​-‏‪-‮⁠-⁩﻿]")
_EMOJI_KODU = re.compile(r":(?=[A-Za-z0-9_+\-']{1,60}:)")
_ALT_CIZGI = re.compile(r"(?<![^\W_])_|_(?![^\W_])")
_ZWSP = "​"


def kac(s):
    """Slack mrkdwn kaçışı: yalnız &, <, > (Slack'in istediği üç karakter)."""
    return str(s if s is not None else "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def notr(s, en=None):
    """Güvenilmez metni tek satırlık, biçimsiz, bağlantısız mrkdwn'a çevirir (önce kısaltır, sonra kaçışlar)."""
    s = _DENETIM.sub("", " ".join(str(s if s is not None else "").split()))
    if en and len(s) > en:
        s = s[:en - 1].rstrip() + "…"
    s = s.replace("*", "∗").replace("~", "∼").replace("`", "ˋ")
    s = _ALT_CIZGI.sub("＿", s)
    s = re.sub(r"(?i)://", ":" + _ZWSP + "//", s)
    s = re.sub(r"(?i)\bwww\.", "www" + _ZWSP + ".", s)
    s = _EMOJI_KODU.sub(":" + _ZWSP, s)
    return kac(s)


def insan_boyut(n):
    try:
        n = float(n)
    except (TypeError, ValueError):
        return "?"
    for birim in ("B", "KB", "MB", "GB"):
        if n < 1024 or birim == "GB":
            return f"{int(n)} B" if birim == "B" else f"{n:.1f} {birim}".replace(".", ",")
        n /= 1024


def etiket_adi(sensei=False):
    """Üst satırdaki ad: SENSEI kaynaklı işte "SENSEI", yoksa MAESTRO_BILDIRIM_ETIKET (boşsa "Maestro")."""
    return SENSEI_ETIKET if sensei else ayar.al("MAESTRO_BILDIRIM_ETIKET", "Maestro") or "Maestro"


def ust_satir(islev, sensei=False):
    """Üst düzey context etiketi: simge (ayarlıysa) + kalın ad · işlev. SENSEI'nin simgesi ayarlı değilse bildirim simgesi."""
    ad = etiket_adi(sensei)
    simge = (ayar.al("MAESTRO_SLACK_SENSEI_SIMGE", "") if sensei else "") or ayar.al("MAESTRO_SLACK_SIMGE", "")
    resim = [{"type": "image", "image_url": simge, "alt_text": ad}] if simge else []
    return {"type": "context", "elements": resim + [_md(f"*{kac(ad)}*  ·  {islev}")]}


def _md(metin):
    return {"type": "mrkdwn", "text": metin, "verbatim": True}


def _duz(metin):
    return {"type": "plain_text", "text": metin[:150], "emoji": True}


def _liste(degerler, en=EN_COK_ADRES):
    d = [x for x in (degerler or []) if str(x).strip()]
    metin = ", ".join(notr(x, 160) for x in d[:en])
    return metin + (f" (+{len(d) - en})" if len(d) > en else "")


def _gonderen(o):
    g = o.get("gonderen")
    if isinstance(g, dict):
        g = g.get("metin") or g.get("adres") or ""
    return g or o.get("kutu") or ""


def _ekler(o):
    ekler = o.get("ekler")
    if isinstance(ekler, list):
        if not ekler:
            return ""
        p = [f"{notr(e.get('ad'), 80)} ({insan_boyut(e.get('boyut'))})" for e in ekler[:EN_COK_EK]]
        return "📎 " + ", ".join(p) + (f" (+{len(ekler) - EN_COK_EK})" if len(ekler) > EN_COK_EK else "")
    n = int(o.get("ek_sayisi") or 0)
    return f"📎 {n} ek" if n else ""


def _uyarilar(uyarilar):
    u = [x for x in (uyarilar or []) if str(x).strip()]
    if not u:
        return ""
    metin = "  ·  ".join(notr(x, 160) for x in u[:EN_COK_UYARI])
    return "⚠️ " + metin + (f"  (+{len(u) - EN_COK_UYARI} uyarı)" if len(u) > EN_COK_UYARI else "")


def dugme_degeri(tid, ozet):
    """Düğmenin taşıdığı tek veri: taslak kimliği ve GÖSTERİLEN önizlemenin özeti."""
    return json.dumps({"tid": str(tid), "ozet": str(ozet)}, separators=(",", ":"))


def slack_mesaji(o, durum="bekliyor", not_=None):
    """`posta.onizleme()` sözlüğünden (ya da kayıttaki özet bilgiden: kutu, kime, bilgi, konu, ek_sayisi) Slack
    `chat.postMessage` / `chat.update` yükünü kurar (kanal ve ts hariç).

    `durum`: bekliyor | gonderiliyor | isleniyor | gonderildi | vazgecildi | degisti | hata | belirsiz.
    `not_`: başlığa düşülen kısa not ("14:32", "Taslak değişti · 14:32; yeni hâli bu" gibi); kaçışlanır."""
    o = o or {}
    if durum not in DURUMLAR:
        raise ValueError("bilinmeyen durum: %r" % (durum,))
    emoji, baslik, renk, dugmeli, cizili = DURUMLAR[durum]
    tid, ozet = str(o.get("tid") or ""), str(o.get("ozet") or "")
    uyarilar = [x for x in (o.get("uyarilar") or []) if str(x).strip()]
    if durum == "bekliyor" and uyarilar:
        emoji, renk = UYARILI
        baslik = f"{baslik} · {len(uyarilar)} uyarı"
    dugmeli = dugmeli and bool(tid and ozet)

    konu = notr(o.get("konu"), 200) or "_(konu yok)_"
    konu = f"~{konu}~" if cizili else f"*{konu}*"
    bas = f"{emoji} *{kac(baslik)}*" + (f" · {notr(not_, 200)}" if not_ else "") + f"  ·  {konu}"
    adres = f"👤 {notr(_gonderen(o), 160)}  →  📨 {_liste(o.get('kime')) or '_(alıcı yok)_'}"
    if o.get("bilgi"):
        adres += f"  ·  📋 Bilgi: {_liste(o.get('bilgi'))}"
    if o.get("gizli"):
        adres += f"  ·  🕶️ Gizli: {_liste(o.get('gizli'))}"
    bloklar = [{"type": "section", "text": _md(bas + "\n" + adres)}]

    if dugmeli and str(o.get("govde_metin") or "").strip():
        bloklar.append({"type": "context", "elements": [_md("📝 " + notr(o.get("govde_metin"), GOVDE_KISA))]})
    ayr = [x for x in (_ekler(o), _uyarilar(uyarilar) if dugmeli else "") if x]
    if ozet:
        ayr.append(f"🔑 {kac(ozet[:12])}")
    if ayr:
        bloklar.append({"type": "context", "elements": [_md("   ·   ".join(ayr))]})

    if dugmeli:
        deger = dugme_degeri(tid, ozet)
        gonder = {"type": "button", "action_id": "posta_gonder", "style": "primary", "value": deger,
                  "text": _duz("Gönder")}
        if uyarilar:
            gonder["confirm"] = {"title": _duz("Uyarılara rağmen gönderilsin mi?"),
                                 "text": _md(f"{len(uyarilar)} uyarı var. Taslak gösterilen hâliyle gönderilecek."),
                                 "confirm": _duz("Gönder"), "deny": _duz("Bekle"), "style": "danger"}
        vazgec = {"type": "button", "action_id": "posta_vazgec", "style": "danger", "value": deger,
                  "text": _duz("Vazgeç"),
                  "confirm": {"title": _duz("Taslak silinsin mi?"),
                              "text": _md("Taslak kutudan kalıcı olarak silinir; hiçbir şey gönderilmez."),
                              "confirm": _duz("Sil"), "deny": _duz("Bekle"), "style": "danger"}}
        bloklar.append({"type": "actions", "block_id": "posta_" + tid[:40], "elements": [gonder, vazgec]})

    kime = [x for x in (o.get("kime") or []) if str(x).strip()]
    ozet_metin = f"{emoji} {baslik}: {notr(o.get('konu'), 80) or '(konu yok)'}"
    if kime:
        ozet_metin += f" → {notr(kime[0], 80)}" + (f" +{len(kime) - 1}" if len(kime) > 1 else "")
    return {
        "text": ozet_metin,
        "blocks": [ust_satir(ISLEV)],
        "attachments": [{"color": renk, "blocks": bloklar}],
        "unfurl_links": False, "unfurl_media": False,
    }
