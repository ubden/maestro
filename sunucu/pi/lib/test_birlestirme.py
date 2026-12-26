# -*- coding: utf-8 -*-
"""Olay birleştirme (kararlilik.Birlestirici, Aşama 1 madde 3, 2026-12-11): aynı konudaki (host) olaylar farklı kaynaklardan gelse de
10 dk içinde TEK Slack mesajında birleşir; mesaj yerinde güncellenir; telefon konu başına bir kez; Zabbix yalnız açık konuya katılır.
Slack ve telefon sahtedir; ağ yok.

Çalıştırma:  python -m unittest test_birlestirme -v   (sunucu/pi/lib içinde)
"""
import os
import shutil
import sys
import tempfile
import time
import unittest

BURA = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BURA)
import alarm_duyur as ad  # noqa: E402
import kararlilik as kr  # noqa: E402

GUNDUZ = time.mktime((2026, 12, 11, 14, 0, 0, 0, 0, -1))


class SahteSlack:
    def __init__(self):
        self.cagrilar, self.n = [], 0

    def __call__(self, yontem, yuk):
        self.cagrilar.append((yontem, yuk))
        if yontem == "chat.postMessage":
            self.n += 1
            return {"ok": True, "kanal": "D1", "ts": "100.%d" % self.n}
        return {"ok": True, "kanal": yuk.get("channel"), "ts": yuk.get("ts")}

    def yeni(self):
        return [y for m, y in self.cagrilar if m == "chat.postMessage"]

    def guncel(self):
        return [y for m, y in self.cagrilar if m == "chat.update"]


def metin(yuk):
    return yuk["text"] + "\n" + "\n".join(e.get("text", "") for a in yuk.get("attachments", []) for b in a["blocks"]
                                         for e in ([b.get("text")] if b.get("text") else b.get("elements", [])) if isinstance(e, dict))


class Birlestirme(unittest.TestCase):
    def setUp(self):
        self.dizin = tempfile.mkdtemp()
        self.yol = os.path.join(self.dizin, "birlesik.json")
        self.slack = SahteSlack()
        self.tel = []

    def tearDown(self):
        shutil.rmtree(self.dizin, ignore_errors=True)

    def bir(self, simdi=GUNDUZ):
        return kr.Birlestirici(yol=self.yol, slack=self.slack, simdi=simdi)

    def bildirici(self, etiket, durum, simdi=GUNDUZ, konu="host:dugum4"):
        return kr.Bildirici(etiket, durum, slack=self.slack, telefon_gonder=lambda b, m: self.tel.append(b) or True, simdi=simdi,
                            aralik=(23, 8), konu=konu, birlestirici=self.bir(simdi))

    def test_konu_anahtari(self):
        self.assertEqual(kr.konu_anahtari(host="Dugum4.ornek.lan"), "host:dugum4")
        self.assertEqual(kr.konu_anahtari(host="203.0.113.65"), "host:203.0.113.65")
        self.assertEqual(kr.konu_anahtari(grup="Ornek/Bir"), "grup:ornek/bir")
        self.assertEqual(kr.konu_anahtari(servis="Panel"), "servis:panel")
        self.assertIsNone(kr.konu_anahtari())

    def test_iki_kaynak_tek_mesaj(self):
        """Bekçi ve kanarya aynı host için 2 dk arayla alarm verir: tek postMessage, ikincisi aynı mesajı günceller; telefon bir kez."""
        bekci = self.bildirici("Maestro · Bekçi", {})
        bekci.alarm("birim:maestro-panel", "Panel çalışmıyor", "🖥️ maestro-panel · ❗ 502", "yuksek")
        kanarya = self.bildirici("Maestro · Kanarya", {}, simdi=GUNDUZ + 120)
        kanarya.alarm("denetim:panel", "Kanarya: panel düşüyor", "🐤 panel · ❗ 502", "orta")
        self.assertEqual(len(self.slack.yeni()), 1)
        self.assertEqual(len(self.slack.guncel()), 1)
        g = self.slack.guncel()[0]
        self.assertEqual(g["ts"], "100.1")
        m = metin(g)
        self.assertIn("Panel çalışmıyor", m)
        self.assertIn("Kanarya: panel düşüyor", m)
        self.assertIn("2 kaynak", m)
        self.assertEqual(self.tel, ["Panel çalışmıyor"])         # ikinci kaynak telefonu yeniden çaldırmaz

    def test_tek_kaynak_eski_bicim(self):
        """Tek kaynakta yük, birleştirme yokken üretilenle aynıdır (biçim değişmez)."""
        b = self.bildirici("Maestro · Bekçi", {})
        b.alarm("birim:x", "X çalışmıyor", "🖥️ x · ❗ y", "yuksek")
        self.assertEqual(self.slack.yeni()[0], kr.slack_yuku("Maestro · Bekçi", "X çalışmıyor", "🖥️ x · ❗ y", "yuksek"))

    def test_pencere_disi_yeni_mesaj(self):
        """İlk olay çözüldü ve 10 dk geçti: aynı host için yeni olay YENİ mesaj açar."""
        d = {}
        b = self.bildirici("Maestro · Bekçi", d)
        b.alarm("birim:x", "X çalışmıyor", "a", "yuksek")
        self.bildirici("Maestro · Bekçi", d, simdi=GUNDUZ + 60).duzeldi("birim:x", "X yeniden çalışıyor", "b")
        self.bildirici("Maestro · Kanarya", {}, simdi=GUNDUZ + 60 + 601).alarm("denetim:y", "Kanarya: y", "c", "orta")
        self.assertEqual(len(self.slack.yeni()), 2)

    def test_duzelme_kismi_ve_tam(self):
        d1, d2 = {}, {}
        self.bildirici("Maestro · Bekçi", d1).alarm("birim:x", "X çalışmıyor", "a", "yuksek")
        self.bildirici("Maestro · Kanarya", d2, simdi=GUNDUZ + 30).alarm("denetim:y", "Kanarya: y düşüyor", "b", "orta")
        self.bildirici("Maestro · Bekçi", d1, simdi=GUNDUZ + 90).duzeldi("birim:x", "X yeniden çalışıyor", "ok")
        m = metin(self.slack.guncel()[-1])
        self.assertIn("✅", m)
        self.assertIn("🟠", m)                                    # kanarya hâlâ açık: mesaj alarm olarak kalır
        self.assertNotIn("hepsi düzeldi", m)
        self.bildirici("Maestro · Kanarya", d2, simdi=GUNDUZ + 150).duzeldi("denetim:y", "y yeniden geçiyor", "ok")
        son = self.slack.guncel()[-1]
        self.assertIn("hepsi düzeldi", metin(son))
        self.assertEqual(son["attachments"][0]["color"], kr.RENK["duzeldi"])
        self.assertEqual(len(self.slack.yeni()), 1)

    def test_zabbix_yalniz_katilir(self):
        """Zabbix duyurusu açık konu yoksa Slack'e HİÇ gitmez; açık konuya satır olarak katılır, çözülünce satırı düzelir."""
        p = {"tur": "yeni", "eventid": "77", "host": "dugum4", "metin": "dugum4: Disk dolmak üzere", "siddet": "kritik", "onem": "4"}
        self.assertIsNone(ad.birlestir(p, self.bir()))
        self.assertEqual(self.slack.cagrilar, [])
        self.bildirici("Maestro · Bekçi", {}).alarm("birim:x", "X çalışmıyor", "a", "yuksek")
        self.assertEqual(ad.birlestir(p, self.bir(GUNDUZ + 60)), "katildi")
        self.assertIn("Disk dolmak üzere", metin(self.slack.guncel()[-1]))
        c = {"tur": "cozuldu", "eventid": "77", "host": "dugum4", "metin": "Çözüldü: dugum4: Disk dolmak üzere", "siddet": "bilgi"}
        self.assertEqual(ad.birlestir(c, self.bir(GUNDUZ + 120)), "duzeldi")
        self.assertEqual(len(self.slack.yeni()), 1)

    def test_anlik_kalem_konuyu_acik_tutmaz(self):
        """Ajan kopması (anlık): 10 dk içinde gelen olay katılır; 10 dk sonra yeni mesaj açılır."""
        b = self.bir()
        b.alarm("host:anapc", "kopma", "Maestro · Ajanlar", "Ajan koptu: Ana PC", "a", "orta", anlik=True)
        self.bir(GUNDUZ + 300).alarm("host:anapc", "z", "Z", "Disk", "b", "orta")
        self.assertEqual(len(self.slack.yeni()), 1)
        b2 = self.bir(GUNDUZ + 2000)
        b2.alarm("host:anapc2", "kopma", "Maestro · Ajanlar", "Ajan koptu", "a", "orta", anlik=True)
        self.bir(GUNDUZ + 2000 + 601).alarm("host:anapc2", "z", "Z", "Disk", "b", "orta")
        self.assertEqual(len(self.slack.yeni()), 3)


if __name__ == "__main__":
    unittest.main()
