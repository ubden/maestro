# -*- coding: utf-8 -*-
"""Posta önizlemesini sahibine Slack DM'i olarak gönderen küçük istemci (yalnız standart kitaplık).

Yalnız iç onay yardımcısı (`ic_onay.py`) kullanır. Bot belirteci `SLACK_BOT_TOKEN` ortam değişkeninden okunur
(çağıran ayar.sir_komutu'nun `slack` kümesiyle verir), yalnız
https://slack.com/api/ adresine gönderilir, hiçbir yere yazılmaz ve hata iletilerine girmez.

Alıcı MAESTRO_SLACK_SAHIP ayarıdır, o boşsa SLACK_SAHIP; ikisi de boşsa hiçbir ileti gönderilmez (`gecersiz_sahip`).

Akış: `conversations.open` ile sahibin DM kanalı açılır, önizleme `chat.postMessage` ile gönderilir ve mesajın yeri
(kanal, ts) taslak kaydına yazılır (`posta.yayin_kaydet`). Sonraki her yayın ve durum değişikliği aynı mesajı
`chat.update` ile günceller; mesaj silinmişse yenisi gönderilir ve yeni yer kayda yazılır.
"""
from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request

import posta
import slack_onizleme
from slack_onizleme import ayar

API = "https://slack.com/api/"
# chat.update bu hatalarla güncelleyemezse yeni mesaj gönderilir
GUNCELLENEMEZ = {"message_not_found", "cant_update_message", "channel_not_found", "edit_window_closed",
                 "not_in_channel", "is_archived", "msg_too_long"}
_YONTEM_RE = re.compile(r"^[a-z]+(?:\.[A-Za-z]+)+$")
_KULLANICI_RE = re.compile(r"^[UW][A-Z0-9]{2,30}$")


class SlackHatasi(Exception):
    """Slack çağrısı başarısız: `kod` Slack'in kısa hata kodudur (ör. missing_scope); belirteç içermez."""

    def __init__(self, kod):
        super().__init__(kod)
        self.kod = kod


def _urllib_tasima(url, basliklar, govde, zaman_asimi):
    istek = urllib.request.Request(url, data=govde, method="POST", headers=basliklar)
    try:
        with urllib.request.urlopen(istek, timeout=zaman_asimi) as y:
            return y.status, y.read()
    except urllib.error.HTTPError as h:
        return h.code, h.read()
    except (urllib.error.URLError, TimeoutError, OSError) as h:
        raise SlackHatasi("ag_" + type(h).__name__) from None


_D = {"tasima": _urllib_tasima}


def yapilandir(tasima=None):
    """HTTP taşımasını değiştirir (sınamalar için): `tasima(url, basliklar, govde, zaman_asimi)` -> (durum, gövde)."""
    _D["tasima"] = tasima or _urllib_tasima


def cagir(yontem, veri, form=False):
    """Slack Web API çağrısı. `form=True` okuma türü yöntemler içindir (JSON gövde kabul etmezler)."""
    belirtec = os.environ.get("SLACK_BOT_TOKEN", "").strip()
    if not belirtec:
        raise SlackHatasi("belirtec_yok")
    if not _YONTEM_RE.match(yontem):
        raise SlackHatasi("gecersiz_yontem")
    if form:
        govde, tur = urllib.parse.urlencode(veri).encode(), "application/x-www-form-urlencoded"
    else:
        govde, tur = json.dumps(veri, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8"
    durum, yanit = _D["tasima"](API + yontem, {"Authorization": "Bearer " + belirtec, "Content-Type": tur}, govde, 20)
    if durum != 200:
        raise SlackHatasi("http_%s" % durum)
    try:
        j = json.loads(yanit)
    except ValueError:
        raise SlackHatasi("json_degil") from None
    if not j.get("ok"):
        raise SlackHatasi(re.sub(r"[^a-z0-9_]", "", str(j.get("error") or "bilinmeyen"))[:60] or "bilinmeyen")
    return j


def alici():
    """Bildirimlerin alıcısı (Slack kullanıcı kimliği); ayarlı değilse boş."""
    return ayar.al("MAESTRO_SLACK_SAHIP", "") or ayar.al("SLACK_SAHIP", "")


def dm_kanali(sahip=None):
    sahip = sahip or alici()
    if not _KULLANICI_RE.match(sahip):
        raise SlackHatasi("gecersiz_sahip")
    kanal = (cagir("conversations.open", {"users": sahip}, form=True).get("channel") or {}).get("id")
    if not kanal:
        raise SlackHatasi("dm_acilamadi")
    return kanal


def _guncelle_yuku(yuk, kanal, ts):
    y = {k: v for k, v in yuk.items() if k not in ("unfurl_links", "unfurl_media")}
    return dict(y, channel=kanal, ts=ts)


def yayinla(o, not_=None, sahip=None, durum="bekliyor"):
    """Önizlemeyi sahibinin DM'ine yazar. Kayıtta mesaj varsa yerinde günceller; yoksa ya da güncellenemezse
    yenisini gönderir ve yerini kayda yazar. {"durum": "guncellendi"|"gonderildi", "kanal", "ts"} döndürür."""
    yuk = slack_onizleme.slack_mesaji(o, durum, not_)
    eski = posta.kayit(o["tid"]).get("slack") or {}
    if eski.get("kanal") and eski.get("ts"):
        try:
            cagir("chat.update", _guncelle_yuku(yuk, eski["kanal"], eski["ts"]))
            return {"durum": "guncellendi", "kanal": eski["kanal"], "ts": eski["ts"]}
        except SlackHatasi as h:
            if h.kod not in GUNCELLENEMEZ:
                raise
    j = cagir("chat.postMessage", dict(yuk, channel=dm_kanali(sahip)))
    posta.yayin_kaydet(o["tid"], j.get("channel"), j.get("ts"))
    return {"durum": "gonderildi", "kanal": j.get("channel"), "ts": j.get("ts")}


def guncelle(k, yuk):
    """Durum değişikliği: kayıttaki mesajı yerinde günceller. Kayıtta mesaj yoksa hiçbir şey yapmaz."""
    s = (k or {}).get("slack") or {}
    if not (s.get("kanal") and s.get("ts")):
        return {"durum": "yok"}
    cagir("chat.update", _guncelle_yuku(yuk, s["kanal"], s["ts"]))
    return {"durum": "guncellendi", "kanal": s["kanal"], "ts": s["ts"]}
