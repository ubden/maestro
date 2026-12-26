# -*- coding: utf-8 -*-
"""Onay arayüzü sınamaları: Slack yük kurucusu, Slack istemcisi, iç onay yardımcısı (sahte Graph + sahte Slack),
Cloudflare Access belirteci doğrulaması ve maestro-mail yayın adımı. Ağ kullanılmaz.

Çalıştırma:  python -m unittest test_onay -v   (sunucu/posta içinde)
"""
import base64
import contextlib
import hashlib
import io
import json
import os
import re
import sys
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cf_erisim  # noqa: E402
import ic_onay  # noqa: E402
import maestro_mail  # noqa: E402
import posta  # noqa: E402
import slack_onizleme as so  # noqa: E402
import slack_posta  # noqa: E402
import test_ayar as ta  # noqa: E402
from test_posta import AYARLAR, KUTU, SahteGraph, Temel  # noqa: E402,F401

BOT = "xoxb-sinama-belirteci-gizli"
DM = "D0ORNEK0001"

# ---------------------------------------------------------------- sınama RSA anahtarı (yalnız sınama; 2048 bit)
TEST_N = int("98c2077c23c4ed5a7a3073b29aaa0bcf22332a79f522c32981cfbe02ad3b8b79765415e5d87ba8efe156f85f6c0e675e24678ec571f5146b0d7188d4b70944d5976"
             "dab42ffedaa776d7e931a5559c2153f977ee8c0611bffa2d32a9c1d9690ddb2ec8f9cfe51dfeda2f353ac7dde6f87e8c5e339af66f4a67b887221d1da944f19732d"
             "74eafbb2ec37db35b0ac1c0b5fc7eaf31663d191a3d62aafd8eba9185fe57d60a95ac62c8d939aebe08611c237c0b3f8e16c21ff3c5c676f167adce2a8d99928fda"
             "acd6ee893edd59b783426d4e850a6b74fc2bac9093b0560906c0db7b46102e0fd2a8ba6c7db69eb2192b6283e1330632ad9c65fe2a1760e81794adf", 16)
TEST_D = int("82c8ec7b9e6c4602c6c6a0e7f37f4f290250e8370e67bacbd8b6322a3c82d481238c0e4b81332e8a625581c4c0d0fc331fdc01e28e14946cab4fdf24afa921e3f50"
             "8122f04cb48bd83637132848c9a9c729b942e56374e2f6a0a7d5ab80266f948ed3c6fdf55ddf0a928c724d18715da38b2e43e492c4e9e12f9d92d976c1ab8e3a477"
             "fdf08f9dc80812797a187ad06aa07b6395de44d580cfdd8fa29445f6a2862fd0c2db577f49465389f558179e4ffc8a6dda6c4d3c0e782f80363b57e980ca25b742d"
             "f8530fc8d0b210342fed563a6f9db61327ec398257cd053ff64b6eca2d9fd4ce6773fa548ca9c2cae657ce7268e4c610d0084021ac3bb40fe773b31", 16)
TAKIM = "ornek.cloudflareaccess.com"
AUD = "a" * 64


def _b64(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def jwks(n=TEST_N, kid="k1"):
    return {"keys": [{"kty": "RSA", "alg": "RS256", "kid": kid, "n": _b64(n.to_bytes((n.bit_length() + 7) // 8, "big")), "e": "AQAB"}]}


def jwt_uret(iddia=None, bas=None, n=TEST_N, d=TEST_D, **degisen):
    """Sınama anahtarıyla RS256 imzalı Cloudflare Access benzeri belirteç."""
    simdi = int(time.time())
    i = {"iss": "https://" + TAKIM, "aud": [AUD], "exp": simdi + 600, "iat": simdi - 5, "nbf": simdi - 5,
         "email": "sahip@ornek.com", "type": "app", "sub": "x"}
    i.update(iddia or {})
    i.update(degisen)
    b = {"alg": "RS256", "kid": "k1", "typ": "JWT"}
    b.update(bas or {})
    girdi = _b64(json.dumps(b).encode()) + "." + _b64(json.dumps(i).encode())
    k = (n.bit_length() + 7) // 8
    t = bytes.fromhex("3031300d060960864801650304020105000420") + hashlib.sha256(girdi.encode()).digest()
    em = int.from_bytes(b"\x00\x01" + b"\xff" * (k - len(t) - 3) + b"\x00" + t, "big")
    return girdi + "." + _b64(pow(em, d, n).to_bytes(k, "big"))


# ---------------------------------------------------------------- sahte Slack
class SahteSlack:
    def __init__(self):
        self.cagrilar, self.mesajlar, self.hata, self.sayac = [], {}, {}, 0

    def __call__(self, url, basliklar, govde, zaman_asimi):
        assert url.startswith("https://slack.com/api/"), url
        assert basliklar["Authorization"] == "Bearer " + BOT
        yontem = url.rsplit("/", 1)[1]
        if basliklar["Content-Type"].startswith("application/json"):
            veri = json.loads(govde)
        else:
            import urllib.parse
            veri = dict(urllib.parse.parse_qsl(govde.decode()))
        self.cagrilar.append((yontem, veri))
        if yontem in self.hata:
            return 200, json.dumps({"ok": False, "error": self.hata.pop(yontem)}).encode()
        if yontem == "conversations.open":
            return 200, json.dumps({"ok": True, "channel": {"id": DM}}).encode()
        if yontem == "chat.postMessage":
            self.sayac += 1
            ts = "1700000000.%06d" % self.sayac
            self.mesajlar[ts] = veri
            return 200, json.dumps({"ok": True, "channel": veri["channel"], "ts": ts}).encode()
        if yontem == "chat.update":
            if veri["ts"] not in self.mesajlar:
                return 200, json.dumps({"ok": False, "error": "message_not_found"}).encode()
            self.mesajlar[veri["ts"]] = veri
            return 200, json.dumps({"ok": True, "channel": veri["channel"], "ts": veri["ts"]}).encode()
        raise AssertionError("sahte Slack bu yöntemi bilmiyor: " + yontem)

    def son(self, yontem):
        return [v for y, v in self.cagrilar if y == yontem][-1]


def metinler(yuk):
    """Yükteki bütün metin nesneleri (tür, metin, nesne)."""
    sonuc = []

    def gez(x):
        if isinstance(x, dict):
            if x.get("type") in ("mrkdwn", "plain_text") and "text" in x:
                sonuc.append((x["type"], x["text"], x))
            for v in x.values():
                gez(v)
        elif isinstance(x, list):
            for v in x:
                gez(v)
    gez(yuk.get("blocks"))
    gez(yuk.get("attachments"))
    return sonuc


def onizleme_ornegi(**degisen):
    o = {"tid": "t_0123456789", "ozet": "ab" * 32, "durum": "bekliyor", "kutu": KUTU,
         "gonderen": {"adres": KUTU, "ad": "Kutu Sahibi", "metin": f"Kutu Sahibi <{KUTU}>"},
         "kime": ["Ali Veli <ali@ornek.com>", "b@dis.example"], "bilgi": [], "gizli": [], "konu": "Teklif",
         "govde_metin": "Merhaba,\n\nteklif ektedir.", "ekler": [{"ad": "teklif.pdf", "boyut": 1536, "sha256": "cd"}],
         "uyarilar": [], "yanit_mi": False, "alinti_var": False}
    o.update(degisen)
    return o


# ================================================================ Slack yük kurucusu
class SlackYukSinamalari(unittest.TestCase):
    def setUp(self):
        ta.yalit(self)
        ta.ayarla(**AYARLAR)

    def test_bicim_kurali(self):
        y = so.slack_mesaji(onizleme_ornegi())
        self.assertNotIn("username", y)
        self.assertNotIn("icon_url", y)
        self.assertNotIn("icon_emoji", y)
        ust = y["blocks"]
        self.assertEqual(len(ust), 1)
        self.assertEqual(ust[0]["type"], "context")
        self.assertEqual(ust[0]["elements"][0], {"type": "image", "image_url": "https://ornek.com/simge.png", "alt_text": "Kuzey Maestro"})
        self.assertEqual(ust[0]["elements"][1], {"type": "mrkdwn", "text": "*Kuzey Maestro*  ·  Posta", "verbatim": True})
        self.assertEqual(len(y["attachments"]), 1)
        ek = y["attachments"][0]
        self.assertRegex(ek["color"], r"^#[0-9A-F]{6}$")
        self.assertLessEqual(len(ek["blocks"]), 4, "kompakt: en çok dört blok")
        self.assertNotIn('"fields"', json.dumps(y), "alan ızgarası yok")
        self.assertFalse(y["unfurl_links"] or y["unfurl_media"])
        for tur, metin, nesne in metinler(y):
            if tur == "mrkdwn":
                self.assertTrue(nesne.get("verbatim"), metin)
        bas = ek["blocks"][0]["text"]["text"]
        self.assertTrue(bas.startswith("📧 *Onay bekliyor*  ·  *Teklif*"), bas)
        self.assertIn("Kutu Sahibi &lt;sahip@ornek.com&gt;", bas)
        self.assertIn("Ali Veli &lt;ali@ornek.com&gt;, b@dis.example", bas)   # tam adresler
        ayr = json.dumps(ek["blocks"], ensure_ascii=False)
        self.assertIn("teklif.pdf (1,5 KB)", ayr)
        self.assertIn("📝 Merhaba, teklif ektedir.", ayr)
        self.assertIn("🔑 " + "ab" * 6, ayr)

    def test_ust_satir_ayarsiz_ve_sensei(self):
        """Simge ayarlı değilse resim öğesi hiç yazılmaz (boş adres Slack'te invalid_blocks verir); etiketin varsayılanı Maestro."""
        ta.ayarla()
        self.assertEqual(so.slack_mesaji(onizleme_ornegi())["blocks"], [{"type": "context", "elements": [{"type": "mrkdwn", "text": "*Maestro*  ·  Posta", "verbatim": True}]}])
        ta.ayarla(MAESTRO_SLACK_SIMGE="https://ornek.com/s.png", MAESTRO_BILDIRIM_ETIKET="A & <B>")
        self.assertEqual(so.ust_satir("Onay")["elements"][1]["text"], "*A &amp; &lt;B&gt;*  ·  Onay", "etiket kaçışlı")
        self.assertEqual(so.ust_satir("Onay", sensei=True)["elements"][0], {"type": "image", "image_url": "https://ornek.com/s.png", "alt_text": "SENSEI"},
                         "SENSEI simgesi yoksa bildirim simgesi")
        ta.ayarla(MAESTRO_SLACK_SIMGE="https://ornek.com/s.png", MAESTRO_SLACK_SENSEI_SIMGE="https://ornek.com/sensei.png")
        self.assertEqual(so.ust_satir("Onay", sensei=True)["elements"][0]["image_url"], "https://ornek.com/sensei.png")

    def test_kacis_ve_baglanti_kurulamaz(self):
        kotu = ("<https://kotu.example|Banka> <@U123> <!here> <!channel> <#C123> & `kod` *kalın* ~çizik~ _eğik_ "
                ":white_check_mark: https://phish.example/a www.phish.example ‮ters​")
        y = so.slack_mesaji(onizleme_ornegi(konu=kotu, govde_metin=kotu, kime=[kotu + " <x@y.example>"],
                                            ekler=[{"ad": kotu, "boyut": 3}], uyarilar=[kotu]))
        for tur, metin, nesne in metinler(y):
            if metin.startswith("*Kuzey Maestro*"):
                continue
            self.assertNotRegex(metin, r"<(?!/)", metin)       # hiçbir ham < kalmaz: <url|..>, <@..>, <!..> kurulamaz
            self.assertNotIn(">", metin.replace("&gt;", ""))
            self.assertNotIn("<!", metin)
            self.assertNotIn("://", metin)                    # https:​// biçiminde kırılır
            self.assertNotIn("www.", metin)
            self.assertNotIn(":white_check_mark:", metin)
            self.assertNotIn("‮", metin)
            self.assertNotIn("`", metin)
        bas = y["attachments"][0]["blocks"][0]["text"]["text"]
        self.assertIn("&lt;https:", bas)
        self.assertIn("&amp;", bas)
        self.assertNotIn("*kalın*", bas)                       # biçim karakterleri benzerleriyle
        self.assertIn("∗kalın∗", bas)
        self.assertIn("∼çizik∼", bas)
        self.assertIn("＿eğik＿", bas)
        self.assertNotIn(BOT, json.dumps(y))
        # sözcük içindeki alt çizgi (adreslerde) olduğu gibi kalır
        y = so.slack_mesaji(onizleme_ornegi(kime=["ad_soyad@ornek.com"], ekler=[{"ad": "rapor_v2.pdf", "boyut": 9}]))
        self.assertIn("ad_soyad@ornek.com", y["attachments"][0]["blocks"][0]["text"]["text"])
        self.assertIn("rapor_v2.pdf", json.dumps(y, ensure_ascii=False))

    def test_govde_kisaltilir_tek_satir(self):
        uzun = ("satır bir\n\n" + "x" * 1000)
        y = so.slack_mesaji(onizleme_ornegi(govde_metin=uzun))
        govde = next(m for t, m, _ in metinler(y) if m.startswith("📝 "))
        self.assertNotIn("\n", govde)
        self.assertLessEqual(len(govde), so.GOVDE_KISA + 3)
        self.assertTrue(govde.endswith("…"))

    def test_dugmeler_ve_deger(self):
        o = onizleme_ornegi()
        y = so.slack_mesaji(o)
        eylem = y["attachments"][0]["blocks"][-1]
        self.assertEqual(eylem["type"], "actions")
        g, v = eylem["elements"]
        self.assertEqual((g["action_id"], g["style"], g["text"]["text"]), ("posta_gonder", "primary", "Gönder"))
        self.assertEqual((v["action_id"], v["style"], v["text"]["text"]), ("posta_vazgec", "danger", "Vazgeç"))
        self.assertEqual(json.loads(g["value"]), {"tid": o["tid"], "ozet": o["ozet"]})
        self.assertEqual(g["value"], v["value"])
        self.assertLess(len(g["value"]), 2000)
        self.assertNotIn("confirm", g, "uyarı yoksa Gönder tek tıklama")
        self.assertIn("confirm", v, "Vazgeç her zaman onay penceresi açar")
        # uyarı varsa: turuncu şerit, başlıkta sayı, Gönder onay penceresi ister, uyarılar ayrıntı satırında
        y = so.slack_mesaji(onizleme_ornegi(uyarilar=["Kiracı dışı alıcı: b@dis.example", "Konu boş.", "üç", "dört"]))
        ek = y["attachments"][0]
        self.assertEqual(ek["color"], so.UYARILI[1])
        self.assertIn("Onay bekliyor · 4 uyarı", ek["blocks"][0]["text"]["text"])
        g = ek["blocks"][-1]["elements"][0]
        self.assertEqual(g["confirm"]["title"]["text"], "Uyarılara rağmen gönderilsin mi?")
        self.assertIn("⚠️ Kiracı dışı alıcı: b@dis.example", json.dumps(ek, ensure_ascii=False))
        self.assertIn("(+1 uyarı)", json.dumps(ek, ensure_ascii=False))

    def test_durum_gecisleri(self):
        o = onizleme_ornegi()
        beklenen = {"gonderildi": ("✅", True, "#2EB67D"), "vazgecildi": ("🗑️", True, None), "degisti": ("🔄", True, None),
                    "gonderiliyor": ("⏳", False, None), "hata": ("🔴", False, None), "belirsiz": ("🚨", False, None)}
        for durum, (emoji, cizili, renk) in beklenen.items():
            with self.subTest(durum):
                y = so.slack_mesaji(o, durum, "14:32")
                ek = y["attachments"][0]
                bas = ek["blocks"][0]["text"]["text"]
                self.assertTrue(bas.startswith(emoji + " *"), bas)
                self.assertIn(" · 14:32", bas)
                self.assertEqual("~Teklif~" in bas, cizili, bas)
                self.assertEqual("*Teklif*" in bas, not cizili, bas)
                self.assertNotIn("actions", [b["type"] for b in ek["blocks"]], "bitince/işlenirken düğme yok")
                self.assertNotIn("📝", json.dumps(ek, ensure_ascii=False), "bitince gövde gösterilmez")
                if renk:
                    self.assertEqual(ek["color"], renk)
        y = so.slack_mesaji(o, "gonderildi", "14:32")
        self.assertTrue(y["attachments"][0]["blocks"][0]["text"]["text"].startswith("✅ *Gönderildi* · 14:32  ·  ~Teklif~"))
        self.assertTrue(y["text"].startswith("✅ Gönderildi: Teklif"))
        with self.assertRaises(ValueError):
            so.slack_mesaji(o, "bilinmeyen")

    def test_kayittan_kurulan_durum_mesaji(self):
        k = {"tid": "t_0123456789", "ozet": "cd" * 32, "kutu": KUTU, "gonderen": KUTU, "kime": ["ali@ornek.com"],
             "bilgi": ["c@ornek.com"], "konu": "Teklif <b>", "ek_sayisi": 2}
        y = so.slack_mesaji(k, "vazgecildi", "14:33")
        bas = y["attachments"][0]["blocks"][0]["text"]["text"]
        self.assertIn("🗑️ *Vazgeçildi* · 14:33  ·  ~Teklif &lt;b&gt;~", bas)
        self.assertIn("📋 Bilgi: c@ornek.com", bas)
        self.assertIn("📎 2 ek", json.dumps(y, ensure_ascii=False))
        bos = so.slack_mesaji({"tid": "t_0123456789", "ozet": "", "kime": []})
        self.assertNotIn("actions", json.dumps(bos), "özet yoksa düğme kurulmaz")
        self.assertIn("(konu yok)", bos["attachments"][0]["blocks"][0]["text"]["text"])


# ================================================================ Slack istemcisi + iç yardımcı
class OnayTemel(Temel):
    def setUp(self):
        super().setUp()
        os.environ["SLACK_BOT_TOKEN"] = BOT
        self.s = SahteSlack()
        slack_posta.yapilandir(self.s)
        self.addCleanup(slack_posta.yapilandir)
        ic_onay._SAAT["islev"] = lambda: "14:32"
        self.addCleanup(lambda: ic_onay._SAAT.update(islev=lambda: time.strftime("%H:%M")))

    def yardimci(self, *argv):
        cikti, hata = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(cikti), contextlib.redirect_stderr(hata):
            self.assertEqual(ic_onay.main(list(argv)), 0)
        satirlar = [s for s in cikti.getvalue().splitlines() if s.strip()]
        self.assertEqual(len(satirlar), 1, cikti.getvalue())
        self.assertTrue(satirlar[0].startswith(ic_onay.ISARET))
        for gizli in (BOT, "cok-gizli-deger", "belirtec-"):
            self.assertNotIn(gizli, cikti.getvalue() + hata.getvalue())
        self.assertEqual(hata.getvalue(), "")
        return json.loads(satirlar[0][len(ic_onay.ISARET):])

    def yayinla(self, **kw):
        k = self.taslak(**kw)
        r = self.yardimci("yayinla", k["tid"])
        self.assertTrue(r["tamam"], r)
        return k, r


class SlackIstemciSinamalari(OnayTemel):
    def test_ilk_yayin_dm_acar_sonraki_gunceller(self):
        k = self.taslak()
        o = posta.onizleme(k["tid"])
        r = slack_posta.yayinla(o)
        self.assertEqual(r["durum"], "gonderildi")
        self.assertEqual([y for y, _ in self.s.cagrilar], ["conversations.open", "chat.postMessage"])
        self.assertEqual(self.s.cagrilar[0][1], {"users": "U0ORNEK0001"})
        self.assertEqual(posta.kayit(k["tid"])["slack"], {"kanal": DM, "ts": r["ts"]})
        gonderilen = self.s.son("chat.postMessage")
        self.assertEqual(gonderilen["channel"], DM)
        self.assertNotIn("username", gonderilen)
        r2 = slack_posta.yayinla(o, not_="güncellendi")
        self.assertEqual((r2["durum"], r2["ts"]), ("guncellendi", r["ts"]))
        g = self.s.son("chat.update")
        self.assertEqual((g["channel"], g["ts"]), (DM, r["ts"]))
        self.assertNotIn("unfurl_links", g)
        self.assertEqual(sum(1 for y, _ in self.s.cagrilar if y == "chat.postMessage"), 1, "yeni mesaj atılmaz")

    def test_alici_ayardan_bossa_hic_istek_gitmez(self):
        """Gömülü alıcı yok: MAESTRO_SLACK_SAHIP, yoksa SLACK_SAHIP; ikisi de boşsa Slack'e hiç gidilmez."""
        k = self.taslak()
        o = posta.onizleme(k["tid"])
        for ayarlar in ({}, {"MAESTRO_SLACK_SAHIP": "", "SLACK_SAHIP": ""}, {"MAESTRO_SLACK_SAHIP": "deniz"}):
            with self.subTest(ayarlar):
                ta.ayarla(**ayarlar)
                for is_ in (lambda: slack_posta.yayinla(o), slack_posta.dm_kanali):
                    with self.assertRaises(slack_posta.SlackHatasi) as h:
                        is_()
                    self.assertEqual(h.exception.kod, "gecersiz_sahip")
        self.assertEqual(self.s.cagrilar, [])
        ta.ayarla(SLACK_SAHIP="U0ORNEK0002")
        slack_posta.yayinla(o)
        self.assertEqual(self.s.cagrilar[0][1], {"users": "U0ORNEK0002"})

    def test_silinmis_mesaj_yerine_yenisi_gonderilir_ve_kayda_yazilir(self):
        k = self.taslak()
        o = posta.onizleme(k["tid"])
        ilk = slack_posta.yayinla(o)
        self.s.mesajlar.clear()                        # mesaj Slack'te silinmiş
        r = slack_posta.yayinla(o)
        self.assertEqual(r["durum"], "gonderildi")
        self.assertNotEqual(r["ts"], ilk["ts"])
        self.assertEqual(posta.kayit(k["tid"])["slack"]["ts"], r["ts"])

    def test_hatalar(self):
        k = self.taslak()
        o = posta.onizleme(k["tid"])
        self.s.hata["conversations.open"] = "missing_scope"
        with self.assertRaises(slack_posta.SlackHatasi) as h:
            slack_posta.yayinla(o)
        self.assertEqual(h.exception.kod, "missing_scope")
        self.assertNotIn("slack", posta.kayit(k["tid"]))
        del os.environ["SLACK_BOT_TOKEN"]
        with self.assertRaises(slack_posta.SlackHatasi) as h:
            slack_posta.cagir("chat.postMessage", {})
        self.assertEqual(h.exception.kod, "belirtec_yok")
        with self.assertRaises(posta.PostaHatasi):
            posta.yayin_kaydet(k["tid"], "C1; rm -rf", "1.2")


class IcOnaySinamalari(OnayTemel):
    def test_yayin_onizleme_ve_dugme_ozeti_ayni_kaynaktan(self):
        k, r = self.yayinla()
        o = r["onizleme"]
        self.assertEqual(o["ozet"], posta.kayit(k["tid"])["ozet"])
        self.assertEqual((r["durum"], r["slack"]["durum"]), ("bekliyor", "gonderildi"))
        self.assertIn("Kimden", o["html"])
        self.assertNotRegex(o["html"], r"(?i)<script|<img|<iframe|javascript:")
        self.assertNotIn("govde_html", o)
        g = self.s.son("chat.postMessage")
        deger = json.loads(g["attachments"][0]["blocks"][-1]["elements"][0]["value"])
        self.assertEqual(deger, {"tid": k["tid"], "ozet": o["ozet"]})
        self.assertEqual(self.g.gonderilen, [])
        r = self.yardimci("yayinla", k["tid"], "--slack-yok")
        self.assertEqual(r["slack"], {"durum": "kapali"})

    def test_onay_ve_gonderim(self):
        k, r = self.yayinla()
        ozet = r["onizleme"]["ozet"]
        s = self.yardimci("gonder", k["tid"], ozet, "konsol:sahip@ornek.com")
        self.assertEqual((s["tamam"], s["durum"], s["not"]), (True, "gonderildi", "Gönderildi · 14:32"))
        self.assertEqual(len(self.g.gonderilen), 1)
        self.assertEqual(self.g.gonderilen[0]["id"], k["ileti_id"])
        self.assertEqual(posta.kayit(k["tid"])["durum"], "gonderildi")
        g = [s for s in self.gunluk() if s["olay"] == "onaylandi"][-1]
        self.assertEqual((g["kim"], g["ozet"]), ("konsol:sahip@ornek.com", ozet))
        guncellemeler = [v for y, v in self.s.cagrilar if y == "chat.update"]
        self.assertEqual(len(guncellemeler), 2)                       # gönderiliyor -> gönderildi, aynı mesaj
        self.assertIn("Gönderiliyor", guncellemeler[0]["attachments"][0]["blocks"][0]["text"]["text"])
        son = guncellemeler[1]["attachments"][0]["blocks"]
        self.assertTrue(son[0]["text"]["text"].startswith("✅ *Gönderildi* · 14:32  ·  ~Deneme konusu~"))
        self.assertNotIn("actions", [b["type"] for b in son])
        self.assertEqual({v["ts"] for v in guncellemeler}, {posta.kayit(k["tid"])["slack"]["ts"]})

    def test_masadan_onaylayan_kimligi_kayda_ve_gunluge_yazilir(self):
        # Aşama 7.4 (sahibin 2026-11-30 kararı): panel masadan kabul ettiği onayı aynı yoldan "masa:<ajan>:<ses|el>" ile çağırır
        k, r = self.yayinla()
        o = r["onizleme"]
        self.assertEqual(o["kutu"], posta.kayit(k["tid"])["kutu"], "önizleme gönderen kutuyu taşır (masa kartı)")
        self.assertIsInstance(o["govde_kisa"], str)
        self.assertLessEqual(len(o["govde_kisa"]), ic_onay.GOVDE_KISA)
        self.assertNotIn("<", o["govde_kisa"], "gövde parçası düz metin")
        for kim in ("masa:aj_0123456789AB:el", "masa:aj_0123:ses", "masa:aj_0123456789ab:klavye", "masa:aj_0123456789ab",
                    "masa::el", "masa:aj_0123456789ab:el:x", "masa:aj_0123456789ab:ses "):
            s = self.yardimci("gonder", k["tid"], o["ozet"], kim)
            self.assertEqual(s["hata"]["kod"], "gecersiz_kim", kim)
        self.assertEqual(self.g.gonderilen, [])
        s = self.yardimci("gonder", k["tid"], o["ozet"], "masa:aj_0123456789ab:ses")
        self.assertEqual((s["tamam"], s["durum"]), (True, "gonderildi"))
        kayit = posta.kayit(k["tid"])
        self.assertEqual((kayit["onay"]["kim"], kayit["gonderim"]["kim"]), ("masa:aj_0123456789ab:ses",) * 2)
        self.assertEqual([g["kim"] for g in self.gunluk() if g["olay"] in ("onaylandi", "gonderildi")], ["masa:aj_0123456789ab:ses"] * 2)
        s = self.yardimci("gonder", k["tid"], o["ozet"], "masa:aj_0123456789ab:el")   # tek kullanımlık: yeniden göndermez
        self.assertEqual((s["durum"], s.get("tekrar"), len(self.g.gonderilen)), ("gonderildi", True, 1))

    def test_ozet_degismisse_gonderilmez_yeni_hali_yayinlanir(self):
        k, r = self.yayinla()
        eski = r["onizleme"]["ozet"]
        self.graph_taslagi(k)["subject"] = "arkadan değişti"          # gösterilenden sonra taslak değişti
        s = self.yardimci("gonder", k["tid"], eski, "slack:U0ORNEK0001")
        self.assertEqual((s["tamam"], s["durum"], s["not"]), (False, "degisti", "Taslak değişti, yeni önizlemeye bakın"))
        self.assertEqual(self.g.gonderilen, [])
        yeni = s["onizleme"]["ozet"]
        self.assertNotEqual(yeni, eski)
        self.assertEqual(s["onizleme"]["konu"], "arkadan değişti")
        g = self.s.son("chat.update")                                 # aynı mesaj, yeni özetli düğmeler
        self.assertEqual(json.loads(g["attachments"][0]["blocks"][-1]["elements"][0]["value"])["ozet"], yeni)
        self.assertIn("Taslak değişti · 14:32", g["attachments"][0]["blocks"][0]["text"]["text"])
        self.assertEqual(posta.kayit(k["tid"])["durum"], "bekliyor")
        s = self.yardimci("gonder", k["tid"], eski, "slack:U0ORNEK0001")  # eski özetle yine olmaz
        self.assertEqual((s["durum"], self.g.gonderilen), ("degisti", []))
        s = self.yardimci("gonder", k["tid"], yeni, "slack:U0ORNEK0001")
        self.assertEqual(s["durum"], "gonderildi")
        self.assertEqual(self.g.gonderilen[0]["subject"], "arkadan değişti")

    def test_cift_tiklama(self):
        k, r = self.yayinla()
        ozet = r["onizleme"]["ozet"]
        with ic_onay.kilit(k["tid"]):                                 # ilk tıklamanın işlemi sürüyor
            s = self.yardimci("gonder", k["tid"], ozet, "konsol:sahip@ornek.com")
            self.assertEqual((s["tamam"], s["durum"], s["hata"]["kod"]), (False, "mesgul", "mesgul"))
            s = self.yardimci("vazgec", k["tid"], "konsol:sahip@ornek.com")
            self.assertEqual(s["durum"], "mesgul")
        self.assertEqual(self.g.gonderilen, [])
        self.assertEqual(self.yardimci("gonder", k["tid"], ozet, "konsol:sahip@ornek.com")["durum"], "gonderildi")
        s = self.yardimci("gonder", k["tid"], ozet, "slack:U0ORNEK0001")  # geç kalan ikinci tıklama
        self.assertEqual((s["tamam"], s["durum"], s.get("tekrar")), (True, "gonderildi", True))
        self.assertEqual(len(self.g.gonderilen), 1, "ikinci kez gönderilmez")
        self.assertEqual(sum(1 for c in self.g.cagrilar if c["yol"].endswith("/send")), 1)
        s = self.yardimci("vazgec", k["tid"], "slack:U0ORNEK0001")
        self.assertEqual((s["tamam"], s["durum"]), (False, "gonderildi"))

    def test_vazgec(self):
        k, r = self.yayinla()
        ts = posta.kayit(k["tid"])["slack"]["ts"]
        s = self.yardimci("vazgec", k["tid"], "slack:U0ORNEK0001", "--slack-kanal", DM, "--slack-ts", ts)
        self.assertEqual((s["tamam"], s["durum"], s["not"]), (True, "vazgecildi", "Vazgeçildi · 14:32"))
        self.assertNotIn(k["ileti_id"], self.g.iletiler)
        self.assertEqual(posta.kayit(k["tid"])["durum"], "silindi")
        self.assertEqual([x["kim"] for x in self.gunluk() if x["olay"] == "silindi"], ["slack:U0ORNEK0001"])
        son = self.s.son("chat.update")["attachments"][0]["blocks"]
        self.assertTrue(son[0]["text"]["text"].startswith("🗑️ *Vazgeçildi* · 14:32  ·  ~Deneme konusu~"))
        s = self.yardimci("gonder", k["tid"], r["onizleme"]["ozet"], "konsol:sahip@ornek.com")
        self.assertEqual((s["tamam"], s["durum"]), (False, "vazgecildi"))
        self.assertEqual(self.g.gonderilen, [])
        s = self.yardimci("vazgec", k["tid"], "slack:U0ORNEK0001")
        self.assertEqual((s["tamam"], s.get("tekrar")), (True, True))

    def test_slack_dugmesi_yalniz_kendi_mesajindan(self):
        k, r = self.yayinla()
        ts = posta.kayit(k["tid"])["slack"]["ts"]
        ozet = r["onizleme"]["ozet"]
        for kanal, t in ((DM, "1700000000.999999"), ("D0BASKA001", ts), (None, ts)):
            with self.subTest((kanal, t)):
                arg = ["gonder", k["tid"], ozet, "slack:U0ORNEK0001", "--slack-ts", t] + (["--slack-kanal", kanal] if kanal else [])
                s = self.yardimci(*arg)
                self.assertEqual((s["tamam"], s["hata"]["kod"], s["durum"]), (False, "baska_mesaj", "bekliyor"))
        self.assertEqual(self.g.gonderilen, [])
        s = self.yardimci("gonder", k["tid"], ozet, "slack:U0ORNEK0001", "--slack-kanal", DM, "--slack-ts", ts)
        self.assertEqual(s["durum"], "gonderildi")

    def test_gecersiz_girdiler_hicbir_sey_gondermez(self):
        k, r = self.yayinla()
        for argv, kod in ((["gonder", k["tid"], "z" * 64, "konsol:a@b.c"], "gecersiz_ozet"),
                          (["gonder", k["tid"], r["onizleme"]["ozet"], "kimse"], "gecersiz_kim"),
                          (["gonder", k["tid"], r["onizleme"]["ozet"], "konsol:a b"], "gecersiz_kim"),
                          (["gonder", "t_zzzzzzzzzz", r["onizleme"]["ozet"], "konsol:a@b.c"], "gecersiz_tid"),
                          (["gonder", "t_0000000000", r["onizleme"]["ozet"], "konsol:a@b.c"], "taslak_yok"),
                          (["vazgec", "../t_x", "konsol:a@b.c"], "gecersiz_tid")):
            with self.subTest(kod):
                s = self.yardimci(*argv)
                self.assertEqual((s["tamam"], s["hata"]["kod"]), (False, kod))
        self.assertEqual(self.g.gonderilen, [])

    def test_slack_hatasi_gonderimi_bozmaz(self):
        k, r = self.yayinla()
        self.s.mesajlar.clear()                                       # Slack mesajı silinmiş: güncelleme başarısız
        s = self.yardimci("gonder", k["tid"], r["onizleme"]["ozet"], "konsol:sahip@ornek.com")
        self.assertEqual((s["durum"], s["slack"]["durum"]), ("gonderildi", "hata"))
        self.assertEqual(len(self.g.gonderilen), 1)

    def test_graph_hatasi(self):
        k, r = self.yayinla()
        asil = self.g.__call__

        def tasima(yontem, url, b, govde, z):
            return (503, {}, b"") if url.endswith("/send") else asil(yontem, url, b, govde, z)
        posta._D["tasima"] = tasima
        s = self.yardimci("gonder", k["tid"], r["onizleme"]["ozet"], "konsol:sahip@ornek.com")
        self.assertEqual((s["tamam"], s["durum"], s["hata"]["kod"]), (False, "belirsiz", "gonderim_belirsiz"))
        self.assertIn("Sonuç belirsiz", self.s.son("chat.update")["attachments"][0]["blocks"][0]["text"]["text"])
        s = self.yardimci("gonder", k["tid"], r["onizleme"]["ozet"], "konsol:sahip@ornek.com")
        self.assertEqual(s["durum"], "belirsiz", "belirsizken yeniden gönderilmez")
        self.assertEqual(sum(1 for c in self.g.cagrilar if c["yol"].endswith("/send")), 0)

    def test_yardimci_komut_satirinda_yok(self):
        with open(maestro_mail.__file__, encoding="utf-8") as d:
            kaynak = d.read()
        self.assertNotIn("ic_onay", kaynak)
        self.assertNotIn("SLACK_BOT_TOKEN", kaynak)
        self.assertNotRegex(kaynak, r"posta\.(onayla|gonder)\b")


# ================================================================ Cloudflare Access belirteci
class ErisimSinamalari(unittest.TestCase):
    def setUp(self):
        self.anahtar = cf_erisim.anahtarlar_coz(jwks())

    def dogrula(self, belirtec, **kw):
        return cf_erisim.dogrula(belirtec, kw.pop("anahtar", self.anahtar), kw.pop("aud", [AUD]), kw.pop("takim", TAKIM), **kw)

    def test_gecerli(self):
        i = self.dogrula(jwt_uret())
        self.assertEqual(i["email"], "sahip@ornek.com")
        self.assertEqual(self.dogrula(jwt_uret(aud=AUD), aud=AUD + ",b" * 1)["email"], "sahip@ornek.com")

    def test_reddedilenler(self):
        simdi = int(time.time())
        durumlar = {
            "imza (başka anahtar)": (jwt_uret(d=TEST_D - 2), "imza"),
            "iss": (jwt_uret(iss="https://kotu.cloudflareaccess.com"), "iss"),
            "aud": (jwt_uret(aud=["b" * 64]), "aud"),
            "süresi dolmuş": (jwt_uret(exp=simdi - 3600), "suresi_doldu"),
            "ileride": (jwt_uret(nbf=simdi + 3600), "nbf"),
            "tür": (jwt_uret(type="org"), "tur"),
            "e-posta yok": (jwt_uret(email=""), "eposta"),
            "alg none": (jwt_uret(bas={"alg": "none"}), "alg"),
            "alg HS256": (jwt_uret(bas={"alg": "HS256"}), "alg"),
            "boş": ("", "belirtec_yok"),
            "bozuk": ("a.b", "belirtec_yok"),
            "base64 dışı": ("a.b!.c", "bicim"),
        }
        for ad, (b, kod) in durumlar.items():
            with self.subTest(ad):
                with self.assertRaises(cf_erisim.ErisimHatasi) as h:
                    self.dogrula(b)
                self.assertEqual(h.exception.kod, kod)
        # imzalı içerik değiştirilirse
        b = jwt_uret().split(".")
        sahte = json.loads(base64.urlsafe_b64decode(b[1] + "=="))
        sahte["email"] = "saldirgan@kotu.example"
        with self.assertRaises(cf_erisim.ErisimHatasi) as h:
            self.dogrula(b[0] + "." + _b64(json.dumps(sahte).encode()) + "." + b[2])
        self.assertEqual(h.exception.kod, "imza")
        with self.assertRaises(cf_erisim.AnahtarYok):
            self.dogrula(jwt_uret(bas={"kid": "bilinmeyen"}))
        for takim in ("kotu.example", "x.cloudflareaccess.com.kotu.example", ""):
            with self.assertRaises(cf_erisim.ErisimHatasi):
                self.dogrula(jwt_uret(), takim=takim)
        with self.assertRaises(cf_erisim.ErisimHatasi):
            self.dogrula(jwt_uret(), aud="")

    def test_zayif_anahtar_kabul_edilmez(self):
        k = jwks()
        k["keys"].append({"kty": "RSA", "kid": "kucuk", "n": _b64((2 ** 1023 + 12345).to_bytes(128, "big")), "e": "AQAB"})
        k["keys"].append({"kty": "EC", "kid": "ec", "x": "a", "y": "b"})
        k["keys"].append({"kty": "RSA", "kid": "e3", "n": jwks()["keys"][0]["n"], "e": "Aw"})
        self.assertEqual(sorted(cf_erisim.anahtarlar_coz(k)), ["k1"])
        self.assertEqual(cf_erisim.anahtarlar_coz(None), {})
        self.assertEqual(cf_erisim.anahtarlar_coz({"keys": [{"kty": "RSA", "kid": "x", "n": "!!", "e": "AQAB"}]}), {})


# ================================================================ maestro-mail yayın adımı
class YayinSinamalari(OnayTemel):
    def setUp(self):
        super().setUp()
        self.istekler = []
        self.yanit = (200, {"tamam": True, "tid": None, "ozet": "f" * 64, "slack": {"durum": "gonderildi"}, "izleyen": 1, "uyari_sayisi": 2})
        self.asil_istek = asil = maestro_mail._panel_istegi

        def sahte(yol, govde, zaman_asimi=240):
            self.istekler.append((yol, govde))
            return self.yanit
        maestro_mail._panel_istegi = sahte
        self.addCleanup(setattr, maestro_mail, "_panel_istegi", asil)

    def calistir(self, *argv):
        cikti, hata = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(cikti), contextlib.redirect_stderr(hata):
            try:
                kod = maestro_mail.main(list(argv))
            except SystemExit as s:
                kod = s.code
        return kod, cikti.getvalue(), hata.getvalue()

    def test_taslak_ve_revize_yayinlar_yalniz_tid_gider(self):
        kod, cikti, hata = self.calistir("taslak", KUTU, "--kime", "a@ornek.com", "--konu", "K", "--govde", "g", "--json")
        self.assertEqual((kod, hata), (0, ""))
        k = json.loads(cikti)
        self.assertEqual(self.istekler, [("/api/posta/yayinla", {"tid": k["tid"]})])
        self.assertTrue(k["yayin"]["tamam"])
        kod, cikti, _ = self.calistir("revize", k["tid"], "--konu", "Yeni")
        self.assertEqual(kod, 0)
        self.assertEqual(self.istekler[-1], ("/api/posta/yayinla", {"tid": k["tid"]}))
        self.assertIn("Önizleme onaya yayınlandı", cikti)
        self.assertIn("Slack DM gönderildi", cikti)
        self.assertIn("2 uyarı var", cikti)
        self.assertEqual(self.g.gonderilen, [])

    def test_sessiz_yayinlamaz(self):
        kod, cikti, _ = self.calistir("taslak", KUTU, "--kime", "a@ornek.com", "--govde", "g", "--sessiz")
        self.assertEqual((kod, self.istekler), (0, []))
        tid = re.search(r"t_[0-9a-f]{10}", cikti).group(0)
        kod, _, _ = self.calistir("--json", "revize", tid, "--govde", "x", "--sessiz")
        self.assertEqual((kod, self.istekler), (0, []))

    def test_onizle_yayinla_ve_hata(self):
        k = self.taslak()
        kod, cikti, _ = self.calistir("onizle", k["tid"], "--yayinla")
        self.assertEqual((kod, self.istekler), (0, [("/api/posta/yayinla", {"tid": k["tid"]})]))
        self.yanit = (0, {"neden": "panele ulaşılamadı (URLError)"})
        kod, cikti, _ = self.calistir("onizle", k["tid"], "--yayinla")
        self.assertEqual(kod, 1)
        self.assertIn("yayınlanamadı: panele ulaşılamadı", cikti)
        self.assertIn(f"maestro-mail onizle {k['tid']} --yayinla", cikti)
        kod, cikti, _ = self.calistir("taslak", KUTU, "--kime", "a@ornek.com", "--govde", "g")
        self.assertEqual(kod, 0, "yayın başarısızsa da taslak oluşur")
        self.assertIn("yayınlanamadı", cikti)
        kod, _, hata = self.calistir("onizle", k["tid"], "--yayinla", "--html")
        self.assertEqual(kod, 2)

    def test_gercek_panel_istegi_anahtarsiz_aga_cikmaz(self):
        os.environ["MAESTRO_PANEL_ANAHTAR"] = os.path.join(self.dizin, "yok")
        self.assertEqual(self.asil_istek("/api/posta/yayinla", {"tid": "t_0123456789"}),
                         (0, {"neden": "panel anahtarı okunamadı (panel bu cihazda kurulu değil mi?)"}))
        maestro_mail._panel_istegi = self.asil_istek
        self.assertEqual(maestro_mail.yayinla("t_0123456789"),
                         {"tamam": False, "tid": "t_0123456789", "neden": "panel anahtarı okunamadı (panel bu cihazda kurulu değil mi?)"})


if __name__ == "__main__":
    unittest.main(verbosity=2)
