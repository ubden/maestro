# -*- coding: utf-8 -*-
"""Nöbet kipinin Slack DM'i (TV ikinci aşama, 2026-12-02): panel çağırır, yalnız standart kitaplık.

    ayar.py calistir slack --sir SLACK_BOT_TOKEN -- /usr/bin/python3 -I slack_nobet.py
    standart girdi: {"yuk": {...Block Kit...}, "kanal"?: "D…", "ts"?: "…", "gorsel"?: "/yol/kare.jpg", "yorum"?: "21:04:12 · hareket"}
    standart çıktı: {"tamam": true, "kanal": "D…", "ts": "…", "durum": "gonderildi"|"guncellendi", "gorsel": "yuklendi"|…}

Mesaj (yuk) panelin tv_nobet.slack_mesaji'sıdır (Slack bildirim biçimi; username/icon_url yok). Kanal ve ts verilirse aynı mesaj
`chat.update` ile güncellenir (silinmişse yenisi gönderilir); yoksa sahibin DM'ine `chat.postMessage`. Görsel verilirse mesajın
iş parçacığına yüklenir (files.getUploadURLExternal → yükleme → files.completeUploadExternal; thread_ts). Bot belirteci yalnız
https://slack.com/api/ ve Slack'in verdiği yükleme adresine gider; hiçbir yere yazılmaz.
"""
import json
import os
import sys
import urllib.error
import urllib.request

BURA = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BURA)
import slack_posta  # noqa: E402

GORSEL_EN_COK = 2 * 1024 * 1024


def _yukle_ham(url, veri, zaman_asimi=30):
    istek = urllib.request.Request(url, data=veri, method="POST", headers={"Content-Type": "application/octet-stream"})
    try:
        with urllib.request.urlopen(istek, timeout=zaman_asimi) as y:
            return y.status
    except urllib.error.HTTPError as h:
        return h.code
    except (urllib.error.URLError, TimeoutError, OSError):
        return -1


def gorsel_yukle(kanal, ts, yol, yorum, yukle_ham=_yukle_ham):
    """Görseli mesajın iş parçacığına yükler. "yuklendi" ya da kısa hata kodu."""
    if not os.path.isfile(yol):
        return "dosya_yok"
    with open(yol, "rb") as f:
        veri = f.read(GORSEL_EN_COK + 1)
    if len(veri) > GORSEL_EN_COK:
        return "buyuk"
    ad = os.path.basename(yol)
    j = slack_posta.cagir("files.getUploadURLExternal", {"filename": ad, "length": len(veri)}, form=True)
    url, kimlik = j.get("upload_url"), j.get("file_id")
    if not url or not kimlik or not str(url).startswith("https://"):
        return "yukleme_adresi_yok"
    kod = yukle_ham(url, veri)
    if kod != 200:
        return "yukleme_%s" % kod
    slack_posta.cagir("files.completeUploadExternal", {"files": [{"id": kimlik, "title": yorum or ad}], "channel_id": kanal,
                                                      "thread_ts": ts, "initial_comment": yorum or ""})
    return "yuklendi"


def calistir(girdi, sahip=None, yukle_ham=_yukle_ham):
    yuk = girdi.get("yuk") if isinstance(girdi, dict) else None
    if not isinstance(yuk, dict):
        return {"tamam": False, "hata": "yuk_yok"}
    kanal, ts = girdi.get("kanal"), girdi.get("ts")
    durum = None
    if kanal and ts:
        try:
            y = {k: v for k, v in yuk.items() if k not in ("unfurl_links", "unfurl_media")}
            slack_posta.cagir("chat.update", dict(y, channel=kanal, ts=ts))
            durum = "guncellendi"
        except slack_posta.SlackHatasi as h:
            if h.kod not in slack_posta.GUNCELLENEMEZ:
                raise
    if durum is None:
        j = slack_posta.cagir("chat.postMessage", dict(yuk, channel=slack_posta.dm_kanali(sahip)))
        kanal, ts, durum = j.get("channel"), j.get("ts"), "gonderildi"
    s = {"tamam": True, "kanal": kanal, "ts": ts, "durum": durum}
    if girdi.get("gorsel"):
        try:
            s["gorsel"] = gorsel_yukle(kanal, ts, str(girdi["gorsel"]), str(girdi.get("yorum") or "")[:200], yukle_ham)
        except slack_posta.SlackHatasi as h:
            s["gorsel"] = h.kod
    return s


def ana():
    try:
        girdi = json.loads(sys.stdin.read() or "{}")
    except ValueError:
        print(json.dumps({"tamam": False, "hata": "json"}))
        return 2
    try:
        s = calistir(girdi)
    except slack_posta.SlackHatasi as h:
        s = {"tamam": False, "hata": h.kod}
    print(json.dumps(s, ensure_ascii=False))
    return 0 if s.get("tamam") else 1


if __name__ == "__main__":
    sys.exit(ana())
