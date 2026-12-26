# -*- coding: utf-8 -*-
"""maestro-hafiza öğrenme ve güven sınamaları (2026-12-01 gece): köken alanı ve yazma kapısı, aday kuyruğu, düzeltmeden
öğrenme (aday → etkin, yerine geçme, duzeltmeler.md), bayatlama ve dogrula, kullanım sayacı ve sıralama ağırlıkları,
nasıl şablonu (doğrulayıcı), dizinin bir önceki şemadan yerinde yükseltilmesi, hafıza sınavı ve gece bakımına eklenen
adımlar. S3 ve ağ kullanılmaz (sahte rclone, geçici dizin).

Çalıştırma:  python -m unittest test_hafiza_ogrenme -v   (sunucu/pi/lib içinde)
"""
import contextlib
import io
import json
import os
import re
import sqlite3
import sys
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hafiza as h  # noqa: E402
from test_hafiza import Temel  # noqa: E402

DUNKU_SEMA = """
  CREATE TABLE kayit(id TEXT PRIMARY KEY, baslik TEXT, tur TEXT, etiketler TEXT, ozet TEXT, kaynak TEXT, guven TEXT,
    olusturma TEXT, guncelleme TEXT, ham TEXT, boyut INTEGER, erisim INTEGER DEFAULT 0, son_erisim TEXT, durum TEXT, dogrulama TEXT);
  CREATE VIRTUAL TABLE ara USING fts5(id UNINDEXED, baslik, etiketler, ozet, govde, tokenize='unicode61');
  CREATE TABLE silinen(tarih TEXT, ifade TEXT, adet INTEGER);
"""


def gun_once(n, saat="00:00"):
    return time.strftime("%Y-%m-%d ", time.localtime(time.time() - n * 86400)) + saat


class Ortak(Temel):
    def kayit(self, i, alan="*"):
        return h.db().execute("SELECT %s FROM kayit WHERE id=?" % alan, (i,)).fetchone()

    def aday_yaz(self, *arg, beklenen_kod=0):
        kod, out, err = self.cagir("aday", "ekle", *arg)
        self.assertEqual(kod, beklenen_kod, err + out)
        m = re.search(r"aday yazıldı: (\S+)", out)
        return m.group(1) if m else None


# ---------------------------------------------------------------- köken ve yazma kapısı
class Koken(Ortak):
    def test_eski_alanlardan_esleme(self):
        self.assertEqual(h.koken_esle("sohbet", "patron"), "patron_soyledi")
        self.assertEqual(h.koken_esle("sistem", "patron"), "gozlem")
        self.assertEqual(h.koken_esle("web", "patron"), "dis_icerik", "web metni patron kaydetse de dış içeriktir")
        self.assertEqual(h.koken_esle("pdf", "disaridan"), "dis_icerik")
        self.assertEqual(h.koken_esle("dosya", "patron"), "patron_soyledi", "patronun verdiği belge")
        self.assertEqual(h.koken_esle("sistem", "patron", "gunluk, olay, gece-ozeti"), "cikarim")
        self.assertEqual(h.koken_bul({"kaynak": "web", "kaynak_turu": "gozlem"}), "gozlem", "açık alan eşlemeden önce gelir")

    def test_ekle_kokeni_yazar_ve_arama_gosterir(self):
        a = self.ekle("Patronun sözü", "deneme koken alfa")
        b = self.ekle("Gözlem kaydı", "deneme koken alfa", "--kaynak", "sistem")
        c = self.ekle("Web özeti", "deneme koken alfa", "--kaynak", "web")
        d = self.ekle("Tahmin", "deneme koken alfa", "--kaynak-turu", "çıkarım")
        kokenler = {i: h.not_coz(self.not_metni(i))[0]["kaynak_turu"] for i in (a, b, c, d)}
        self.assertEqual(kokenler, {a: "patron_soyledi", b: "gozlem", c: "dis_icerik", d: "cikarim"})
        self.assertEqual(h.not_coz(self.not_metni(c))[0]["guven"], "disaridan", "dış içerik güveni de dışarıdan olur")
        out = self.ara("koken alfa")
        for i, etiket in ((a, "patron"), (b, "gözlem"), (c, "dış"), (d, "çıkarım")):
            self.assertRegex(out, r"%s \| \d{4}-\d\d-\d\d \| bilgi · %s \|" % (i, etiket))
        kod, out, _ = self.cagir("ekle", "--baslik", "x", "--metin", "y")
        self.assertIn("köken: patron (varsayılan", out)

    def test_dis_icerik_ve_cikarim_calisiyor_olamaz(self):
        for ek in (("--kaynak", "web"), ("--guven", "disaridan"), ("--kaynak-turu", "cikarim"), ("--kaynak-turu", "dis_icerik")):
            with self.subTest(ek=ek):
                kod, _, err = self.cagir("ekle", "--baslik", "TV açık", "--metin", "tv", "--durum", "calisiyor",
                                         "--dogrulama", "2026-12-01 ekranla", *ek)
                self.assertEqual(kod, 1)
                self.assertIn("'çalışıyor' olamaz", err)
        self.assertEqual(self.s3.notlar(), {})
        self.ekle("TV açık", "tv", "--durum", "calisiyor", "--dogrulama", "2026-12-01 ekranla", "--kaynak-turu", "gozlem")
        kod, _, err = self.cagir("ekle", "--baslik", "x", "--metin", "y", "--guven", "disaridan", "--kaynak-turu", "gozlem")
        self.assertEqual(kod, 1)
        self.assertIn("çelişiyor", err)
        kod, _, err = self.cagir("ekle", "--baslik", "x", "--metin", "y", "--kaynak-turu", "belki")
        self.assertEqual(kod, 2)

    def test_guncelle_cikarimi_ancak_gozlemle_calisiyor_yapar(self):
        i = self.ekle("Tahmin edilen ayar", "ses yüzde 20 olabilir", "--kaynak-turu", "cikarim", "--durum", "kismen")
        kod, _, err = self.cagir("guncelle", i, "--durum", "calisiyor", "--dogrulama", "2026-12-01 tv ses çıktısı")
        self.assertEqual(kod, 1)
        self.assertIn("çıkarım gözlem değildir", err)
        kod, out, err = self.cagir("guncelle", i, "--durum", "calisiyor", "--dogrulama", "2026-12-01 tv ses çıktısı", "--kaynak-turu", "gozlem")
        self.assertEqual(kod, 0, err)
        self.assertEqual(self.kayit(i, "durum, kaynak_turu"), ("calisiyor", "gozlem"))
        kod, out, err = self.cagir("guncelle", i, "--metin", "ses yüzde 20")      # yalnız metin: kapı yeniden sorgulanmaz
        self.assertEqual(kod, 0, err)


# ---------------------------------------------------------------- aday kuyruğu
class Aday(Ortak):
    def test_aday_arsive_girmez_onayla_girer(self):
        a = self.aday_yaz("--baslik", "SENSEI fan sesi", "--metin", "SENSEI'nin fanı yüksek devirde ötüyor", "--yazan", "kesif",
                          "--kaynak-turu", "gozlem", "--etiket", "sensei")
        self.assertRegex(a, r"^a\d{8}-[0-9a-f]{4}$")
        self.assertEqual(self.s3.notlar(), {})
        self.assertIn("kayıt bulunamadı", self.ara("fan sesi"))
        self.assertIn("**Bekleyen aday: 1**", h.oku_dosya(h.KATALOG))
        kod, out, _ = self.cagir("aday", "liste")
        self.assertIn("%s | " % a, out)
        self.assertIn("| kesif | bilgi · gözlem | SENSEI fan sesi", out)
        self.assertIn("1 bekleyen aday", out)
        kod, out, _ = self.cagir("aday", "oku", a)
        self.assertIn("yüksek devirde", out)
        kod, out, err = self.cagir("aday", "onayla", a)
        self.assertEqual(kod, 0, err)
        kayit = re.search(r"arşive yazıldı: (\S+)", out).group(1)
        k, govde = h.not_coz(self.not_metni(kayit))
        self.assertEqual((k["kaynak_turu"], k["baslik"]), ("gozlem", "SENSEI fan sesi"))
        self.assertIn(a, k["aday"])
        self.assertIn("kesif", k["aday"])
        self.assertIn(kayit, self.ara("fan sesi"))
        self.assertNotIn("Bekleyen aday", h.oku_dosya(h.KATALOG))
        kod, out, _ = self.cagir("aday", "liste")
        self.assertIn("bekleyen aday yok", out)
        kod, out, _ = self.cagir("aday", "liste", "--hepsi")
        self.assertIn("[onaylandi → %s]" % kayit, out)
        kod, _, err = self.cagir("aday", "onayla", a)
        self.assertEqual(kod, 1)
        self.assertIn("zaten onaylandi", err)

    def test_reddet_ve_temizle(self):
        a = self.aday_yaz("--baslik", "Yanlış öneri", "--metin", "x")
        b = self.aday_yaz("--baslik", "Bekleyen öneri", "--metin", "y")
        kod, out, _ = self.cagir("aday", "reddet", a, "--neden", "patron istemedi")
        self.assertIn("reddedildi: " + a, out)
        self.assertEqual(self.s3.notlar(), {})
        kod, _, err = self.cagir("aday", "onayla", a)
        self.assertEqual(kod, 1)
        c = h.db()
        c.execute("UPDATE adaylar SET olusturma=?", (gun_once(20),))
        c.commit()
        kod, out, _ = self.cagir("aday", "temizle", "--gun", "14")
        self.assertIn("bekliyor 1", out)
        self.assertIn("reddedildi 1", out)
        self.assertEqual(h.db().execute("SELECT count(*) FROM adaylar").fetchone()[0], 0)
        self.assertIsNotNone(b)

    def test_aday_kapisi(self):
        self.aday_yaz("--baslik", "x", "--metin", "y", "--kaynak-turu", "cikarim", "--durum", "calisiyor", "--dogrulama", "d", beklenen_kod=1)
        self.aday_yaz("--baslik", "x", "--metin", "y", "--hedef", "20261201-yok-000000", beklenen_kod=1)
        self.aday_yaz("--baslik", "x", "--metin", "y", "--durum", "calisiyor", "--dogrulama", "d", "--tur", "nasil", beklenen_kod=1)
        a = self.aday_yaz("--baslik", "Tahmin", "--metin", "y", "--kaynak-turu", "cikarim", "--durum", "kismen")
        kod, _, err = self.cagir("aday", "onayla", a, "--durum", "calisiyor", "--dogrulama", "2026-12-01 ekranla")
        self.assertEqual(kod, 1, "çıkarım onaylanırken de çalışıyor olamaz")
        kod, out, err = self.cagir("aday", "onayla", a, "--durum", "calisiyor", "--dogrulama", "2026-12-01 ekranla", "--kaynak-turu", "gozlem")
        self.assertEqual(kod, 0, err)
        kayit = re.search(r"arşive yazıldı: (\S+)", out).group(1)
        self.assertEqual(self.kayit(kayit, "durum, kaynak_turu"), ("calisiyor", "gozlem"))

    def test_hedefli_aday_kayda_ek_olur(self):
        i = self.ekle("Salon TV", "Fire TV Vizyon", "--kaynak", "sistem")
        a = self.aday_yaz("--baslik", "Salon TV", "--metin", "HDMI-CEC kapalı", "--hedef", i, "--yazan", "operasyon")
        kod, out, err = self.cagir("aday", "onayla", a)
        self.assertEqual(kod, 0, err)
        simdiki = h.gecmis_ayir(h.not_coz(self.not_metni(i))[1])[0]
        self.assertIn("Fire TV Vizyon", simdiki)
        self.assertRegex(simdiki, r"## Ek \(\d{4}-\d\d-\d\d, operasyon önerisi\)\n\nHDMI-CEC kapalı")
        self.assertEqual(self.kayit(i, "kaynak_turu")[0], "gozlem", "hedefin kökeni korunur")


# ---------------------------------------------------------------- düzeltmeden öğrenme
class Duzeltme(Ortak):
    def duzelt(self, *arg):
        kod, out, err = self.cagir("duzeltme", *arg)
        self.assertEqual(kod, 0, err)
        return re.search(r"düzeltme kaydedildi: (\S+)", out).group(1), out

    def duzeltmeler(self):
        return h.oku_dosya(h.DUZELTMELER)

    def test_ilk_aday_ikinci_etkin_ve_yerine_gecer(self):
        a, out = self.duzelt("--konu", "televizyon sesi", "--yanlis", "sesi yüzde 50 yaptım", "--dogru", "gece sesi en çok yüzde 20")
        self.assertIn("durum: aday", out)
        self.assertEqual(self.kayit(a, "tur, durum, kaynak_turu, tekrar")[:4], ("tercih", "aday", "patron_soyledi", 1))
        self.assertIn("Henüz etkin düzeltme yok", self.duzeltmeler())
        b, out = self.duzelt("--konu", "televizyonun sesi", "--yanlis", "yine yüksek açtım", "--dogru", "gece en çok yüzde 20")
        self.assertIn("durum: etkin", out)
        self.assertIn("yerine geçtiği: " + a, out)
        k, govde = h.not_coz(self.not_metni(b))
        self.assertEqual((k["durum"], k["tekrar"], k["yerine_gecer"]), ("etkin", "2", a))
        self.assertIn("Konu: televizyonun sesi", govde)
        self.assertIn(a, self.s3.notlar()["%s/notlar/%s.md" % (h.S3, a)], "eski kayıt silinmez")
        dz = self.duzeltmeler()
        self.assertIn("**televizyonun sesi**: Doğrusu: gece en çok yüzde 20", dz)
        self.assertIn("2 kez", dz)
        self.assertNotIn("sesi yüzde 50", dz, "yerine geçilen eski düzeltme dosyada yok")
        out = self.ara("düzeltme televizyon sesi")
        ids = self.kimlikler(out)
        self.assertEqual(ids[:2], [b, a], "yerine geçen önde")
        self.assertIn("(yerine yenisi var: %s)" % b, out)
        c, out = self.duzelt("--konu", "televizyon sesi", "--dogru", "gece en çok yüzde 15")
        self.assertIn("yerine geçtiği: " + b, out)
        self.assertEqual(self.kayit(c, "tekrar")[0], 3)
        self.assertIn("yüzde 15", self.duzeltmeler())
        self.assertNotIn("yüzde 20", self.duzeltmeler())

    def test_teyit_ilk_seferde_etkin_farkli_konu_ayri(self):
        a, out = self.duzelt("--konu", "hitap", "--yanlis", "Deniz Bey dedim", "--dogru", "patron de", "--teyit")
        self.assertIn("durum: etkin", out)
        self.assertIn("**hitap**", self.duzeltmeler())
        b, out = self.duzelt("--konu", "slack mesaj biçimi", "--dogru", "kısa yaz")
        self.assertIn("durum: aday", out)
        self.assertNotIn("yerine geçtiği", out)
        c, out = self.duzelt("--konu", "slack mesaj biçimi", "--dogru", "madde işaretiyle yaz", "--ayri")
        self.assertIn("durum: aday", out, "--ayri benzer düzeltmeyi saymaz")
        self.assertNotIn(c, self.duzeltmeler())

    def test_duzeltmeler_dosyasi_sinirli(self):
        for n in range(25):
            self.duzelt("--konu", "konu%02d" % n, "--yanlis", "y" * 60, "--dogru", "doğrusu uzun bir cümle " * 4, "--teyit")
        dz = self.duzeltmeler()
        self.assertLessEqual(len(dz), h.DUZELTME_SINIR)
        self.assertIn("konu24", dz, "en yeni düzeltme her zaman dosyada")
        self.assertRegex(dz, r"… ve \d+ düzeltme daha")
        kod, out, _ = self.cagir("ara", "konu03")
        self.assertIn("Düzeltme: konu03", out, "dosyaya sığmayan düzeltme arşivde aranır")
        self.assertNotIn("duzeltmeler.md", out, "türetilmiş dosya aramada çift sonuç vermez")


# ---------------------------------------------------------------- bayatlama ve dogrula
class Bayatlama(Ortak):
    def test_omur_tablosu(self):
        self.assertIsNone(h.omur("tercih", "etkin", "duzeltme"))
        self.assertIsNone(h.omur("kisi", "bilgi", "cihaz, envanter"), "kişi süresiz (cihaz etiketi olsa da)")
        self.assertEqual(h.omur("bilgi", "denenmedi", ""), 14)
        self.assertEqual(h.omur("bilgi", "calisiyor", "tv, cihaz"), 14)
        self.assertEqual(h.omur("bilgi", "bilgi", "tv, sınır"), 14)
        self.assertEqual(h.omur("nasil", "calisiyor", "tv"), 90)
        self.assertEqual(h.omur("nasil", "kismen", "tv"), 14)
        self.assertEqual(h.omur("bilgi", "bilgi", "sirket"), 180)
        self.assertIsNone(h.bayat_gun("bilgi", "", "cihaz", gun_once(10)))
        self.assertEqual(h.bayat_gun("bilgi", "", "cihaz", gun_once(20)), 20)
        self.assertIsNone(h.bayat_gun("tercih", "", "", gun_once(900)))

    def test_eski_kayit_isaretlenir_dogrula_tazeler(self):
        i = self.ekle("Salon TV adresi", "son adres 192.168.1.50", "--etiket", "tv, cihaz", "--kaynak", "sistem",
                      "--durum", "bilgi", "--dogrulama", gun_once(30) + ", tv liste")
        self.assertEqual(self.kayit(i, "son_dogrulama")[0], gun_once(30))
        out = self.ara("salon adresi")
        self.assertIn("(eski: 30 gün önce doğrulandı; kullanmadan önce doğrula)", out)
        kod, out, _ = self.cagir("oku", i)
        self.assertIn("not: eski: 30 gün", out)
        kod, out, _ = self.cagir("durum")
        self.assertIn("bayat (ömrü geçmiş): 1", out)
        once = self.not_metni(i)
        kod, out, err = self.cagir("dogrula", i, "--dogrulama", "tv liste çıktısı, adres aynı")
        self.assertEqual(kod, 0, err)
        self.assertIn("doğrulandı: " + i, out)
        k, govde = h.not_coz(self.not_metni(i))
        self.assertEqual(govde, h.not_coz(once)[1], "metin değişmez, geçmiş açılmaz")
        self.assertEqual(k["dogrulama"], "tv liste çıktısı, adres aynı")
        self.assertEqual(k["son_dogrulama"], h.simdi())
        self.assertNotIn("eski:", self.ara("salon adresi"))

    def test_dogrula_kapisi(self):
        i = self.ekle("Web'deki yöntem", "adımlar", "--kaynak", "web", "--tur", "nasil")
        kod, _, err = self.cagir("dogrula", i, "--dogrulama", "denedim", "--durum", "calisiyor", "--dogrulayici", "tv durum")
        self.assertEqual(kod, 1)
        self.assertIn("dış içerik", err)
        kod, _, err = self.cagir("dogrula", i, "--dogrulama", "denedim", "--durum", "calisiyor", "--kaynak-turu", "gozlem")
        self.assertEqual(kod, 1)
        self.assertIn("--dogrulayici gerekli", err)
        kod, out, err = self.cagir("dogrula", i, "--dogrulama", "2026-12-01 denedim", "--durum", "calisiyor", "--kaynak-turu", "gozlem",
                                   "--dogrulayici", "maestro-ajan tv durum salon")
        self.assertEqual(kod, 0, err)
        self.assertEqual(self.kayit(i, "durum, kaynak_turu, dogrulayici"), ("calisiyor", "gozlem", "maestro-ajan tv durum salon"))


# ---------------------------------------------------------------- kullanım sayacı ve sıralama
class Siralama(Ortak):
    def test_carpan_sinirlari(self):
        enc = h.sira_carpani("patron_soyledi", h.simdi(), 1000, False)
        self.assertAlmostEqual(enc, 1.0 + sum(h.SIRA_AGIRLIK.values()), places=3)
        self.assertAlmostEqual(h.sira_carpani("dis_icerik", "2000-01-01 00:00", 0, False), 1.0, places=3)
        self.assertLess(h.sira_carpani("patron_soyledi", h.simdi(), 1000, True), 1.0, "yerine geçilen en iyi kayıttan da geride")
        sira = [h.sira_carpani(k, h.simdi(), 0, False) for k in ("patron_soyledi", "gozlem", "cikarim", "dis_icerik")]
        self.assertEqual(sira, sorted(sira, reverse=True))

    def test_esit_metinde_guven_sirasi(self):
        ids = {}
        for koken in ("dis_icerik", "cikarim", "gozlem", "patron_soyledi"):
            ids[koken] = self.ekle("Ortak başlık kalibre", "ortak metin kalibre", "--kaynak-turu", koken)
        out = self.ara("kalibre")
        self.assertEqual(self.kimlikler(out), [ids[k] for k in ("patron_soyledi", "gozlem", "cikarim", "dis_icerik")])

    def test_kullanim_ve_yenilik_esitligi_bozar(self):
        a = self.ekle("Eş kayıt lambda", "lambda metni", "--kaynak", "sistem")
        b = self.ekle("Eş kayıt lambda", "lambda metni", "--kaynak", "sistem")
        c = h.db()
        c.execute("UPDATE kayit SET guncelleme=? WHERE id=?", (gun_once(1), a))
        c.execute("UPDATE kayit SET guncelleme=? WHERE id=?", (gun_once(1), b))
        c.commit()
        kod, out, _ = self.cagir("oku", a)
        kod, out, _ = self.cagir("oku", a)
        self.assertEqual(self.kayit(a, "kullanim, erisim"), (1, 2), "10 dakika içinde ikinci okuma kullanım sayılmaz")
        self.assertEqual(self.kimlikler(self.ara("lambda"))[0], a)
        c = h.db()
        c.execute("UPDATE kayit SET guncelleme=? WHERE id=?", (gun_once(300), a))
        c.commit()
        self.assertEqual(self.kimlikler(self.ara("lambda"))[0], b, "çok eski kaydın yeniliği bir kullanımdan ağır basar")

    def test_guclu_metin_eslesmesi_agirliklara_yenilmez(self):
        dis = self.ekle("Zabbix erişim haritası", "zabbix maestro-zabbix salt okunur zabbix", "--kaynak", "web", "--etiket", "zabbix")
        patron = self.ekle("Uzun not", " ".join(["ajan dosya kabuk görev"] * 30) + " zabbix")
        c = h.db()
        c.execute("UPDATE kayit SET kullanim=50 WHERE id=?", (patron,))
        c.commit()
        self.assertEqual(self.kimlikler(self.ara("zabbix"))[:2], [dis, patron])


# ---------------------------------------------------------------- nasıl şablonu ve doğrulayıcı
class NasilSablonu(Ortak):
    def test_calisiyor_nasil_dogrulayici_ister(self):
        kod, _, err = self.cagir("ekle", "--baslik", "Netflix açma", "--tur", "nasil", "--metin", "adımlar", "--durum", "calisiyor",
                                 "--dogrulama", "2026-12-01 tv durum")
        self.assertEqual(kod, 1)
        self.assertIn("--dogrulayici gerekli", err)
        self.ekle("Kısmi yöntem", "adımlar", "--tur", "nasil", "--durum", "kismen")
        i = self.ekle("Netflix açma", "", "--tur", "nasil", "--durum", "calisiyor", "--dogrulama", "2026-12-01 tv durum",
                      "--kaynak-turu", "gozlem", "--onkosul", "TV açık ve Netflix kurulu", "--adimlar", "1. tv baglanti\n2. tamam",
                      "--dogrulayici", "maestro-ajan tv durum salon → ön planda com.netflix.ninja")
        k, govde = h.not_coz(self.not_metni(i))
        self.assertIn("## Önkoşul\n\nTV açık ve Netflix kurulu", govde)
        self.assertIn("## Adımlar\n\n1. tv baglanti", govde)
        self.assertEqual(k["dogrulayici"], "maestro-ajan tv durum salon → ön planda com.netflix.ninja")
        self.assertEqual(k["ozet"], "TV açık ve Netflix kurulu", "özet başlık satırı olmaz")
        self.assertIn(i, self.ara("netflix ninja"), "doğrulayıcı da aranır")

    def test_eski_dogrulayicisiz_kayit_isaretlenir_ama_kirilmaz(self):
        i = self.ekle("Eski yöntem", "adımlar", "--tur", "nasil", "--durum", "kismen")
        c = h.db()
        c.execute("UPDATE kayit SET durum='calisiyor' WHERE id=?", (i,))     # bugünden önce yazılmış "çalışıyor" kayıt gibi
        c.commit()
        self.assertIn("(doğrulayıcı yok)", self.ara("eski yöntem"))
        k, govde = h.not_coz(self.not_metni(i))
        k["durum"], k["dogrulama"] = "calisiyor", "2026-11-30 ekranla"
        self.s3.d["%s/notlar/%s.md" % (h.S3, i)] = h.not_metni(k, govde).encode()
        os.remove("%s/%s.md" % (h.ILIK, i))
        kod, out, err = self.cagir("guncelle", i, "--metin", "yeni adımlar")
        self.assertEqual(kod, 0, err)
        self.assertIn("not: doğrulayıcı yok", out)


# ---------------------------------------------------------------- sınavın gösterdiği arama düzeltmeleri
class AramaDuzeltmeleri(Ortak):
    def test_tarih_sozcukleri(self):
        t = lambda q: [x[1] for x in h._sozcukler(q)]  # noqa: E731
        self.assertEqual(t("17 Ekim'de ne yaptık"), ["10", "17"])
        self.assertEqual(t("5 aralıkta Netflix"), ["12", "05", "netflix"])
        self.assertEqual(t("sesi yüzde 5 yap"), ["sesi", "yuzde", "yap"], "tek haneli sayı tarih değilse atılır")
        an = time.mktime((2026, 12, 2, 9, 0, 0, 0, 0, -1))
        self.assertEqual([x[1] for x in h._tarihler([("dün", "dun", "dun")], an)], ["12", "01"])
        an = time.mktime((2026, 12, 2, 3, 0, 0, 0, 0, -1))                  # gün 04:00'te başlar
        self.assertEqual([x[1] for x in h._tarihler([("bugün", "bugun", "bugun")], an)], ["12", "01"])
        self.assertEqual(h.sorgu_kur("yüzde 20"), '"yuz"* AND "20"', "sayı önek değil tam aranır")
        self.assertEqual(h.sorgu_kur("pc zzz", hepsi=False), '("pc" OR "bilgisayar"*) OR "zzz"*', "eş anlamdaki kısa sözcük kalır (tam)")

    def test_tarihli_soru_ve_zayif_eslesmede_pc(self):
        olay = self.ekle("Günün olayları · 2026-10-17", "- 21:00 Netflix'te film açıldı", "--tur", "olay")
        self.ekle("Ekim planı", "ekim ayında 17 gün izin var")
        self.assertEqual(self.kimlikler(self.ara("17 Ekim'de ne yaptık"))[0], olay)
        ekran = self.ekle("Ana PC ekranı, fare ve klavye", "Ekran görüntüsü gerçek Ana PC'de çalıştı")
        self.ekle("Masa penceresi", "Ana bilgisayar ekranında pencere; görüntü yok")
        out = self.ara("Ana PC'nin ekran görüntüsünü al")
        self.assertEqual(self.kimlikler(out)[0], ekran)
        a = self.ekle("Ses ayarı", "gece sesi yüzde 20")
        self.ekle("Yıl notu", "2026 yılı planı")
        self.assertEqual(self.kimlikler(self.ara("yüzde 20")), [a])


# ---------------------------------------------------------------- sınavın gösterdiği kapsam düzeltmeleri (2026-12-01, arama 2)
class AramaKapsami(Ortak):
    def dolgu(self, n, metin="ilgisiz not"):
        for i in range(n):
            self.ekle("Dolgu %d" % i, "%s %d" % (metin, i))

    def test_ek_kirpma_ve_yumusama(self):
        for sozcuk, kok in (("hareketiyle", "hareket"), ("kamerasiyla", "kamera"), ("calisiyor", "calis"), ("kapatirim", "kapat"),
                            ("konusabiliyor", "konus"), ("konusabilir", "konus")):
            self.assertEqual(h.kok(sozcuk), kok, sozcuk)
        for sozcuk in ("kurum", "yorum", "yapar", "oluyor"):           # kök 3 harften kısa kalacaksa kırpılmaz
            self.assertEqual(h.kok(sozcuk), sozcuk)
        t = lambda q: [f for kv in h.kavramlar(q) for f, _ in kv["terimler"]]  # noqa: E731
        self.assertEqual(t("aralığı"), ['"aralig"*', '"aralik"*'])
        self.assertEqual(t("rengi"), ['"reng"*', '"renk"*'])
        self.assertEqual(t("kurdu"), ['"kurd"*'], "d/t yumuşaması alınmaz: geçmiş zamanla karışır (kurdu → kurt)")

    def test_kisa_sozcuk_tam_ve_agirliksiz(self):
        kv = h.kavramlar("ekran görüntüsü al")
        self.assertEqual((kv[-1]["terimler"], kv[-1]["kisa"]), ([('"al"', 2)], True))
        self.assertFalse(h.kavramlar("tv")[0]["kisa"], "eş anlam tablosundaki kısa sözcük ağırlıklıdır")
        alkis = self.ekle("Masa penceresi: çift alkışla açılır", "Ana PC ekran görüntüsünde altyazı görünür; alkış algılanır")
        ekran = self.ekle("Ana PC ekranı ve ekran görüntüsü", "Ekran görüntüsü gerçek Ana PC'de çalıştı")
        out = self.ara("Ana PC'nin ekran görüntüsünü al")
        self.assertEqual(self.kimlikler(out), [ekran, alkis], "'al' önek olsaydı yalnız alkış/altyazı kaydı gelirdi")

    def test_baslik_eslesmesi_uzun_govdeyi_yener(self):
        self.dolgu(6)
        dolgu = " ".join(["komut çıktısı ve günlük satırı"] * 60)
        tv = self.ekle("Salon TV: Vizyon V55 modeli", "Salon TV ayrıntıları. " + dolgu, "--etiket", "tv")
        olay = self.ekle("Günün olayları", "Salon TV'de film açıldı; özet haiku modeliyle yazıldı", "--tur", "olay")
        self.assertEqual(self.kimlikler(self.ara("salon televizyonu hangi model")), [tv, olay])
        with mock.patch.object(h, "BASLIK_AGIRLIK", 0.0):
            self.assertEqual(self.kimlikler(self.ara("salon televizyonu hangi model"))[0], olay,
                             "başlık ağırlığı olmadan uzun gövdeli kayıt kısa gövdeye yenilir")

    def test_kismi_eslesme_yalniz_arama_ve_sinavda(self):
        self.dolgu(4, "kuruldu")                                        # 'kurulu' yaygın, bilgisi az
        sensei = self.ekle("SENSEI: ekranlı Raspberry Pi 5", "Yardımcı cihazdır; ev ağında.", "--etiket", "sensei, cihaz")
        orkestra = self.ekle("SENSEI orkestra üyesi", "SENSEI ayrı Claude kurulumu değil; cihaz onun ekranıdır.")
        soru = "SENSEI hangi cihaz, nerede kurulu"
        out = self.ara(soru)
        self.assertEqual(self.kimlikler(out), [sensei, orkestra])
        self.assertIn("(kısmi: 'kurulu' geçmiyor)", out)
        self.assertNotIn("Zayıf", out)
        self.assertEqual([r[0] for r in h.bul(h.db(), soru, 5)], [orkestra], "katı arama (düzeltme, gece özeti, unut) kısmi almaz")
        with mock.patch.object(h, "KISMI_ESIK", 0.05):
            self.assertEqual(self.kimlikler(self.ara(soru)), [orkestra], "eksik payı eşiği aşan kayıt kısmi sayılmaz")
        veri = os.path.join(self.tmp, "sinav.json")
        with open(veri, "w", encoding="utf-8") as f:
            json.dump({"sorular": [{"soru": soru, "beklenen": [sensei]}]}, f, ensure_ascii=False)
        kod, out, _ = self.cagir("sinav", "--veri", veri)
        self.assertEqual(kod, 0, out)
        self.assertIn("ilk-1 %100 (1)", out)

    def test_yeni_es_anlamlar(self):
        t = lambda q: {f for kv in h.kavramlar(q) for f, _ in kv["terimler"]}  # noqa: E731
        self.assertIn('NEAR("wake"* "on"* "lan"*, 2)', t("wol"))
        self.assertIn('"wol"*', t("Wake-on-LAN"))
        self.assertIn('"cihaz"*', t("model"))
        self.assertNotIn('"marka"*', t("cihaz"), "marka (şirketin kurumsal kimliği) cihaz eşi değil")
        self.assertIn('NEAR("192"* "168"*, 2)', t("IP"))
        self.assertIn('NEAR("192"* "168"*, 2)', t("adres aralığı"))
        self.assertEqual(len(h.kavramlar("ev ağının adres aralığı")), 3)
        self.assertIn('NEAR("el"* "hareket"*, 2)', t("kamera"))
        tv = self.ekle("Salon TV", "son adres 192.168.1.50:5555", "--etiket", "tv, cihaz")
        self.ekle("Televizyonda film açma", "adresi tv bağlantı ile gönder")
        self.assertEqual(self.kimlikler(self.ara("televizyonun IP adresi")), [tv])


# ---------------------------------------------------------------- dizin yükseltmesi
class Yukseltme(Ortak):
    def test_dunku_dizin_yerinde_yukselir(self):
        os.makedirs(h.ILIK, exist_ok=True)
        c = sqlite3.connect(h.DB)
        c.executescript(DUNKU_SEMA)
        satirlar = [("20261201-sistem-111111", "Sistem kaydı", "sistem", "patron", "cihaz", "bilgi", "2026-12-01 03:20 ajan liste", 3),
                    ("20261112-web-222222", "Marka kiti", "web", "patron", "marka", "", "", 7),
                    ("20261201-sohbet-333333", "Büşra", "sohbet", "patron", "kisi", "bilgi", "", 0),
                    ("20261201-olay-444444", "Günün olayları · 2026-11-30", "sistem", "patron", "gunluk, olay, gece-ozeti", "bilgi", "", 0)]
        for i, baslik, kaynak, guven, et, durum, dogr, erisim in satirlar:
            c.execute("INSERT INTO kayit(id,baslik,tur,etiketler,ozet,kaynak,guven,olusturma,guncelleme,ham,boyut,erisim,durum,dogrulama) "
                      "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (i, baslik, "bilgi", et, "özet", kaynak, guven, "2026-11-12 04:37",
                                                              "2026-11-12 04:43", "", 10, erisim, durum, dogr))
            c.execute("INSERT INTO ara VALUES(?,?,?,?,?)", (i, h.katla(baslik), h.katla(et), "ozet", "govde"))
        c.commit()
        c.close()
        c = h.db()
        sut = {r[1] for r in c.execute("PRAGMA table_info(kayit)")}
        self.assertTrue({"kaynak_turu", "son_dogrulama", "dogrulayici", "yerine_gecer", "tekrar", "kullanim", "son_kullanim"} <= sut)
        self.assertEqual(c.execute("SELECT count(*) FROM adaylar").fetchone()[0], 0)
        got = {r[0]: r[1:] for r in c.execute("SELECT id, kaynak_turu, kullanim, son_dogrulama, baslik, erisim FROM kayit")}
        self.assertEqual(got["20261201-sistem-111111"], ("gozlem", 3, "2026-12-01 03:20", "Sistem kaydı", 3))
        self.assertEqual(got["20261112-web-222222"], ("dis_icerik", 7, "2026-11-12 04:43", "Marka kiti", 7))
        self.assertEqual(got["20261201-sohbet-333333"][0], "patron_soyledi")
        self.assertEqual(got["20261201-olay-444444"][0], "cikarim")
        c.close()
        h.db().close()                                                     # ikinci açılış bir şey değiştirmez
        self.assertEqual({r[0]: r[1:] for r in h.db().execute("SELECT id, kaynak_turu, kullanim, son_dogrulama, baslik, erisim FROM kayit")}, got)
        self.assertIn("Marka kiti", self.ara("marka"))


# ---------------------------------------------------------------- hafıza sınavı
class Sinav(Ortak):
    def setUp(self):
        super().setUp()
        self.a = self.ekle("Salon TV: Vizyon Fire TV", "Salon TV modeli Vizyon V55", "--etiket", "tv")
        self.b = self.ekle("Büşra'nın PC", "patronun eşinin bilgisayarı", "--tur", "kisi")
        self.veri = os.path.join(self.tmp, "sinav.json")                    # depodaki uydurma sınav: test_hafiza_sinav_uydurma.py

    def yaz(self, sorular):
        with open(self.veri, "w", encoding="utf-8") as f:
            json.dump({"sorular": sorular}, f, ensure_ascii=False)

    def test_gecer_ve_kalir(self):
        self.yaz([{"soru": "salon televizyonu modeli", "beklenen": [self.a]}, {"soru": "eşimin bilgisayarı", "beklenen": [self.b]},
                  {"soru": "silinmiş kayıt", "beklenen": ["20200101-yok-000000"]}, {"soru": "Büşra", "baslik": "büşra'nın pc"}])
        kod, out, _ = self.cagir("sinav", "--veri", self.veri)
        self.assertEqual(kod, 0, out)
        self.assertIn("4 soru (sayılan 3, atlanan 1) · ilk-1 %100 (3) · ilk-3 %100 (3)", out)
        self.assertIn("GEÇTİ", out)
        self.yaz([{"soru": "salon televizyonu modeli", "beklenen": [self.a]}, {"soru": "kuantum fiziği", "beklenen": [self.b]}])
        kod, out, _ = self.cagir("sinav", "--veri", self.veri, "--json")
        self.assertEqual(kod, 1)
        j = json.loads(out)
        self.assertEqual((j["sayilan"], j["ilk3"], j["oran3"]), (2, 1, 0.5))
        self.assertEqual(j["ilk3_disi"][0]["soru"], "kuantum fiziği")


# ---------------------------------------------------------------- gece bakımına eklenen adımlar
class Bakim(Ortak):
    def test_bakim_yeni_adimlari_gunluge_yazar(self):
        i = self.ekle("Eski cihaz bilgisi", "adres", "--etiket", "cihaz", "--dogrulama", gun_once(40) + " ekranla")
        a = self.aday_yaz("--baslik", "Çok eski öneri", "--metin", "x")
        self.aday_yaz("--baslik", "Yeni öneri", "--metin", "y")
        c = h.db()
        c.execute("UPDATE adaylar SET olusturma=? WHERE id=?", (gun_once(h.ADAY_ESKIME_GUN + 5), a))
        c.commit()
        eski = (h.sistem_haritasi_denetle, h.gece_ozeti_bakim, h.kalip_bakim)
        h.sistem_haritasi_denetle = h.gece_ozeti_bakim = lambda: None
        h.kalip_bakim = lambda: print("kalıp taraması (sahte)")     # gerçek tur günlüğüne ve API'ye gitmesin
        try:
            with mock.patch.dict(os.environ, MAESTRO_CALISMA=self.tmp):     # bu makinede özel sınav varsa karışmasın: uydurma koşar
                kod, out, err = self.cagir("bakim")
        finally:
            h.sistem_haritasi_denetle, h.gece_ozeti_bakim, h.kalip_bakim = eski
        self.assertEqual(kod, 0, err)
        self.assertIn("kalıp taraması (sahte)", out)
        self.assertIn("aday: 1 bekliyor; temizlenen (30 günden eski): bekliyor 1", out)
        self.assertIn("bayat kayıt: 1 (en eski: Eski cihaz bilgisi, 40 gün)", out)
        self.assertIn("koşan sınav: uydurma", out)
        self.assertRegex(out, r"hafıza sınavı: 67 soru \(sayılan 67, atlanan 0\).*GEÇTİ")
        self.assertIn("%s/katalog/adaylar.jsonl" % h.S3, self.s3.d)
        dokum = [json.loads(s) for s in self.s3.d["%s/katalog/dizin.jsonl" % h.S3].decode().splitlines() if s]
        self.assertEqual(dokum[0]["kaynak_turu"], "patron_soyledi")
        self.assertIn("son_dogrulama", dokum[0])
        self.assertTrue(i)


if __name__ == "__main__":
    unittest.main()
