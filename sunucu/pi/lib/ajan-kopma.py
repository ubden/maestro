#!/usr/bin/env python3
"""Ajan beklenmedik şekilde koptuğunda patrona Slack DM atar. Merkezin kopma kancası çağırır.

Kurulum: /etc/maestro/ops.env içinde
  MAESTRO_KOPMA_KANCASI=/usr/bin/python3 /usr/local/lib/maestro/ajan-kopma.py
Kanca belirteçsiz çalışır: maestro-secret çağıranın ortamını taşımadığı için onunla sarılırsa ajan bilgisi kaybolur. Slack'e
kararlilik.slack_surec gönderir (belirteç yalnız o alt süreçte). Bilgi merkezden ortam değişkenleriyle gelir (MAESTRO_AJAN_AD, MAESTRO_AJAN_HOST, MAESTRO_SON_GORULME, MAESTRO_CEVRIMDISI_SN...).
Biçim: Slack bildirim biçimi kuralı (kararlilik.py). Slack kümesi kapalıysa sessizce biter.
Sınama: `ajan-kopma.py --kuru` yalnız yükü yazdırır, göndermez.
"""
import datetime
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ayar                             # noqa: E402
import kararlilik as kr                 # noqa: E402

ETIKET = kr.kaynak_etiketi("Ajanlar")
RENK = "#FFA059"


def saat(iso):
    try:
        t = datetime.datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone()
        return t.strftime("%d.%m %H:%M")
    except (ValueError, AttributeError):
        return "?"


def sure(sn):
    try:
        sn = int(sn)
    except (TypeError, ValueError):
        return "?"
    if sn < 90:
        return "%d sn" % sn
    if sn < 5400:
        return "%d dk" % round(sn / 60)
    return "%.1f sa" % (sn / 3600)


def yuk(ortam):
    ad = kr.kac(ortam.get("MAESTRO_AJAN_AD") or ortam.get("MAESTRO_AJAN_ID") or "bilinmeyen ajan")
    ayrinti = "🖥️ %s · 🕐 son görülme %s · ⏱️ %s çevrimdışı" % (
        kr.kac(ortam.get("MAESTRO_AJAN_HOST") or "?"), saat(ortam.get("MAESTRO_SON_GORULME", "")), sure(ortam.get("MAESTRO_CEVRIMDISI_SN")))
    baslik = "🟠 *Ajan beklenmedik şekilde koptu*\n*%s*" % ad
    return {
        "text": "Ajan beklenmedik şekilde koptu: %s" % ad,
        "blocks": [kr.ust_satir(ETIKET)],
        "attachments": [{"color": RENK, "blocks": [
            {"type": "section", "text": {"type": "mrkdwn", "text": baslik}},
            {"type": "context", "elements": [{"type": "mrkdwn", "text": ayrinti}]},
            {"type": "context", "elements": [{"type": "mrkdwn", "text": "Kapatma, uyku ya da güncelleme değil; süreç sonlandırılmış ya da bağlantı kesilmiş olabilir."}]},
        ]}],
        "unfurl_links": False, "unfurl_media": False,
    }


def main():
    y = yuk(os.environ)
    if "--kuru" in sys.argv:
        print(json.dumps(y, ensure_ascii=False, indent=1))
        return 0
    if "slack" not in ayar.acik_kumeler():
        return 0
    # 2026-12-11 (Aşama 1 madde 3): aynı hostta 10 dk içinde başka olay (bekçi, kanarya, Zabbix) varsa TEK mesajda birleşir
    try:
        konu = kr.konu_anahtari(host=os.environ.get("MAESTRO_AJAN_HOST")) if str(kr.ayar("MAESTRO_BIRLESTIRME", "1")).strip().lower() not in kr.KAPALI else None
    except Exception:                                    # noqa: BLE001 - birleştirme kurulamazsa eski yol
        konu = None
    if konu:
        ad = os.environ.get("MAESTRO_AJAN_AD") or os.environ.get("MAESTRO_AJAN_ID") or "bilinmeyen ajan"
        ayrinti = "🖥️ %s · 🕐 son görülme %s · ⏱️ %s çevrimdışı" % (os.environ.get("MAESTRO_AJAN_HOST") or "?", saat(os.environ.get("MAESTRO_SON_GORULME", "")),
                                                                 sure(os.environ.get("MAESTRO_CEVRIMDISI_SN")))
        try:
            r = kr.Birlestirici().alarm(konu, "%s|kopma:%s" % (ETIKET, ad), ETIKET, "Ajan beklenmedik şekilde koptu: %s" % ad, ayrinti,
                                                    "orta", anlik=True)
            if r and r.get("ok"):
                return 0
            print("ajan-kopma: birleşik gönderim olmadı (%s); düz mesaj deneniyor" % ((r or {}).get("hata")), file=sys.stderr)
        except Exception as e:                           # noqa: BLE001
            print("ajan-kopma: birleştirme hatası (%s); düz mesaj deneniyor" % type(e).__name__, file=sys.stderr)
    r = kr.slack_surec("chat.postMessage", y)
    if not r.get("ok"):
        print("ajan-kopma: Slack'e gönderilemedi: %s" % r.get("hata"), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
