# -*- coding: utf-8 -*-
"""Mikrofon kapısının söz sınıfı ve içerik süzgeci (2026-12-02; masa.kapi_sinifla, masa.yanki_sozu_mu): ortak örnekler sayfayla
(konsol.js kapiSinifla, yankiSozu) aynı (kapi_ornekleri.json); listeler tek kaynakta (masa.araya_ayari, yanki_suzgec dahil).
Sayfadaki ikizleri Node'da sınanır (kapi_sayfa.test.mjs; node varsa burada da koşar).

Çalıştırma:  python -m unittest test_kapi -v   (sunucu/posta içinde)
"""
import json
import os
import shutil
import subprocess
import sys
import unittest

BURA = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(BURA, "..", "pi", "panel"))
import masa  # noqa: E402

with open(os.path.join(BURA, "kapi_ornekleri.json"), encoding="utf-8") as _f:
    ORNEK = json.load(_f)


class KapiSinifi(unittest.TestCase):
    def test_ortak_ornekler(self):
        for o in ORNEK["kapi"]:
            with self.subTest(o):
                self.assertEqual(masa.kapi_sinifla(o["metin"], o.get("soru", False), o.get("yanit", "")), o["beklenen"])

    def test_yalniz_acik_durdurma_ve_hitap_keser(self):
        """Araya girmenin geniş kesme listesi ("bir dakika", "hayır", "iptal") kapıda kesmez: uzaktaki hoparlörün sesi bunları
        söyleyebilir; kapı yalnız açık durdurma sözü ve hitapla açılır."""
        for s in masa.DURDURMA_SOZLERI:
            with self.subTest(s):
                self.assertEqual(masa.kapi_sinifla(s), "yalniz_dur")
        for s in ("bir dakika", "iptal", "pardon", "tekrar", "hayır"):
            with self.subTest(s):
                self.assertEqual(masa.kapi_sinifla(s), "yanki")

    def test_ayar_esikleri_tek_kaynaktan(self):
        a = masa.araya_ayari(lambda k: "")
        self.assertEqual(a["yanki_suzgec"], masa.YANKI_SUZGEC)
        self.assertEqual(masa.YANKI_SUZGEC, {"en_az": 2, "tek_oran": 0.7, "ikili_oran": 0.5})


class KapiKarari(unittest.TestCase):
    """İkinci sürüm (2026-12-02 akşam): yankı sözcükleri çıkarılır; kip hitap (varsayılan) yalnız durdurma/hitap ve kısa
    cevapla geçer; icerik kipi kalan anlamlıysa "sahip". Karışım örnekleri: salt yankı, yankı + mırıltı, yankı + istek,
    yalnız istek, bozuk tanınmış yankı."""

    def ayar(self, kip):
        return dict(masa.araya_ayari(lambda k: ""), kapi=dict(masa.KAPI_VARSAYILAN, kip=kip))

    def test_ortak_ornekler(self):
        for o in ORNEK["karar"]:
            with self.subTest(o["ad"], kip=o["kip"]):
                r = masa.kapi_karar(o["metin"], o["soru"], o["yanit"], self.ayar(o["kip"]))
                self.assertEqual((r["karar"], r["metin"], r["cikarilan"]), (o["beklenen"], o["tur"], o["cikarilan"]))
                if "tur_aday" in o:
                    self.assertEqual(r["tur_aday"], o["tur_aday"])

    def test_h2_sahibin_kisa_ifadesi_silinmez(self):
        """2026-12-02 sınaması (H2): Maestro "…Sesim şu an televizyondan geliyor." dedikten sonra sahibin "Pi'nin işlemci
        sıcaklığı şu an kaç derece?" sorusundan "şu an" siliniyordu (art arda iki hizalanan birim yankı sayılıyordu). Tur
        metninden yalnız en az 4 birimlik, sözün başındaki (ya da sözün çoğunu kaplayan) yankı dizisi çıkar."""
        o = {(x["ad"], x["kip"]): x for x in ORNEK["karar"]}
        self.assertEqual(o[("H2: Maestro sustuktan sonraki soru, 'şu an' silinmez", "hitap")]["tur_aday"],
                         "Pi'nin işlemci sıcaklığı şu an kaç derece?")
        self.assertEqual(o[("H2: baştaki 'bu gece' silinmez", "hitap")]["tur_aday"], "bu gece çalışmasın iptal et")
        self.assertEqual(o[("H2: baştaki sayı ve 'derece' silinmez", "hitap")]["tur_aday"], "elli sekiz derece yüksek mi")
        self.assertEqual(o[("H2 türevi: hitap + baştaki kısa ortak ifade", "hitap")]["tur"], "bu gece çalışmasın iptal et")
        self.assertEqual(o[("H2 türevi: baştaki uzun yankı çıkar, sahibin sorusu kalır", "hitap")]["tur_aday"], "Pi nin sıcaklığı kaç")
        a = masa.araya_ayari(lambda k: "")
        for x in ORNEK["karar"]:                     # hiçbir örnekte tur metni sözün ortasından/sonundan kısa dizi kaybetmez
            r = masa.kapi_karar(x["metin"], x["soru"], x["yanit"], a)
            self.assertTrue(r["tur_cikarilan"] == 0 or r["tur_cikarilan"] >= 4, x["ad"])

    def test_yanki_maskesi_kurallari(self):
        u = [(w, [w]) for w in "a b c d e f g h".split()]
        self.assertEqual(masa.yanki_maskesi(u, [-1, -1, -1, -1, 0, 1, 2, 3]), [False] * 8, "sondaki dizi, çoğunluk değil")
        self.assertEqual(masa.yanki_maskesi(u, [0, 1, 2, 3, -1, -1, -1, -1]), [True] * 4 + [False] * 4, "baştaki dizi")
        self.assertEqual(masa.yanki_maskesi(u, [0, 1, 2, -1, -1, -1, -1, -1]), [False] * 8, "üç birim yetmez")
        self.assertEqual(masa.yanki_maskesi(u, [0, 1, 2, 3, 4, -1, 9, -1]), [True] * 5 + [False] * 3, "%60 kaplama")
        self.assertEqual(masa.yanki_maskesi(u, [0, 1, 2, 3, -1, 10, 11, 12]), [True] * 4 + [False] * 4, "yalnız baştaki")
        uh = [("hi", ["hı"])] + u[1:]
        self.assertEqual(masa.yanki_maskesi(uh, [-1, 0, 1, 2, 3, -1, -1, -1], {"hi"}), [False] + [True] * 4 + [False] * 3,
                         "baştaki mırıltıdan sonraki dizi de baştadır")

    def test_yanki_ayikla_ornekleri(self):
        for o in ORNEK["ayikla"]:
            with self.subTest(o["ad"]):
                r = masa.yanki_ayikla(o["metin"], o["yanit"])
                self.assertEqual((r["metin"], r["cikarilan"]), (o["kalan"], o["cikarilan"]))

    def test_kisa_artik_ornekleri(self):
        """2026-12-02 ikinci sınama (Y2a): televizyonun yankısından kalan "Hı te" tur oldu. Uzak uç sustuktan hemen sonraki
        çok kısa söz yankı artığıysa atılır; anlamlı kısa istek, hitap ve sorunun kısa cevabı tur olur."""
        for o in ORNEK["kisa"]:
            with self.subTest(o["ad"]):
                self.assertEqual(masa.kisa_artik(o["metin"], o["yanit"], o["soru"]), o["beklenen"])

    def test_y1_kisa_sozcuk_yalniz_tam_eslesir(self):
        """2026-12-02 ikinci sınama (Y1): "bu" ile "buraya", "dur" ile "durumu" eşleşip dönüş ve durdurma sözü yankı sayılıyordu."""
        self.assertFalse(masa._kapi_benzer("bu", "buraya"))
        self.assertFalse(masa._kapi_benzer("dur", "durumu"))
        self.assertTrue(masa._kapi_benzer("kasimin", "kasim"))
        self.assertTrue(masa._kapi_benzer("bu", "bu"))
        u, cik = masa.kapi_ayir("buraya dön", "Bu kartın süresi doldu. Bu gece yedek çalışacak.")
        self.assertEqual(cik, [0, 0])

    def test_karisim_vakalari_hitap_kipinde(self):
        kararlar = {o["ad"]: o["beklenen"] for o in ORNEK["karar"] if o["kip"] == "hitap"}
        for ad in ("salt yankı", "bozuk tanınmış yankı", "yankı + mırıltı (durdurmasız)", "yankı + gerçek istek",
                   "yalnız gerçek istek", "odadaki muhabbet", "Maestro'nun kendi tamam'ı"):
            self.assertEqual(kararlar[ad], "yanki", ad)       # sıradan söz Maestro'yu kesmez (sahibinin kararı)
        self.assertEqual(kararlar["yalnız tamam"], "yalniz_dur")
        self.assertEqual(kararlar["soru + tamam"], "cevap")
        self.assertEqual(kararlar["hitap + saat"], "kes")

    def test_sahibinin_gercek_ornekleri(self):
        """2026-12-02 akşam, ses ucu televizyon: yankının içindeki "Maestro"/"Sensei" kendini kesmez (hitap yalnız hizalanmayan
        kalanda aranır); "yüzde iki" ↔ "%2", "bir buçuk gigabayt" ↔ "1,5 gigabyte" hizalanır; kalan "Tamam, kapat bunu."
        durdurur ve "kapat bunu" tur olur."""
        o = {x["ad"]: x for x in ORNEK["karar"] if x["kip"] == "hitap"}
        r = o["yankı + 'Tamam, kapat bunu.'"]
        self.assertEqual((r["beklenen"], r["tur"]), ("kes", "kapat bunu"))
        self.assertEqual(o["içinde Sensei geçen salt yankı"]["beklenen"], "yanki")

    def test_varsayilanlar_ve_ayar(self):
        self.assertEqual(masa.kapi_ayari(lambda k: ""), {"kip": "hitap", "en_az": 4, "oran": 0.5, "dizi": 3})
        o = {"MAESTRO_KAPI_KIP": "İCERİK ", "MAESTRO_KAPI_EN_AZ": "6", "MAESTRO_KAPI_ORAN": "0,4", "MAESTRO_KAPI_DIZI": "abc"}
        self.assertEqual(masa.kapi_ayari(lambda k: o.get(k, "")), {"kip": "hitap", "en_az": 6, "oran": 0.4, "dizi": 3})
        self.assertEqual(masa.kapi_ayari(lambda k: {"MAESTRO_KAPI_KIP": "icerik"}.get(k, ""))["kip"], "icerik")
        self.assertEqual(masa.araya_kipi(""), "hitap")
        self.assertEqual(masa.araya_kipi("uc_kademe"), "uc_kademe")

    def test_durdurma_listesi_tek_kaynak_ve_genisler(self):
        self.assertTrue({"dur", "tamam", "yeter", "durdur", "sus", "kes", "stop"} <= set(masa.HITAP_DURDURMA_SOZLERI))
        self.assertNotIn("tamam", masa.DURDURMA_SOZLERI, "uc_kademe kipinin listesi değişmedi")
        a = masa.araya_ayari(lambda k: {"MAESTRO_DURDURMA_SOZLERI": "bekle|dur"}.get(k, ""))
        self.assertEqual(a["dur_hitap"], list(masa.HITAP_DURDURMA_SOZLERI) + ["bekle"])
        self.assertEqual(a["durdur"], list(masa.DURDURMA_SOZLERI))
        self.assertEqual(masa.kapi_karar("bekle", False, "", a)["karar"], "yalniz_dur")
        self.assertEqual(masa.kapi_karar("bekle", False, "")["karar"], "yanki")


class IcerikSuzgeci(unittest.TestCase):
    def test_ortak_ornekler(self):
        for o in ORNEK["yanki_sozu"]:
            with self.subTest(o):
                self.assertEqual(masa.yanki_sozu_mu(o["metin"], o.get("yanit", ""), o.get("soru", False)), o["beklenen"])

    def test_esik_ayardan(self):
        sert = dict(masa.araya_ayari(lambda k: ""), yanki_suzgec={"en_az": 4, "tek_oran": 0.7, "ikili_oran": 0.5})
        self.assertFalse(masa.yanki_sozu_mu("yüzde yetmiş bir", "Disk yüzde yetmiş bir dolu.", liste=sert))
        self.assertTrue(masa.yanki_sozu_mu("disk yüzde yetmiş bir", "Disk yüzde yetmiş bir dolu.", liste=sert))


@unittest.skipUnless(shutil.which("node"), "node yok")
class SayfaIkizi(unittest.TestCase):
    def test_node(self):
        r = subprocess.run(["node", "--test", os.path.join(BURA, "kapi_sayfa.test.mjs")], capture_output=True, text=True, timeout=120)
        self.assertEqual(r.returncode, 0, r.stdout[-3000:] + r.stderr[-2000:])


if __name__ == "__main__":
    unittest.main()


class KuyrukYankisi(unittest.TestCase):
    """2026-12-02 gece, gerçek mikrofon: televizyonun son cümlesi bozuk tanınıp tur oldu."""
    YANIT = ("Disk yüzde on altı dolu. Elli dokuz gigabaytın sekiz buçuğu kullanılıyor, kırk yedisi boş. "
             "Altı gigabayttan fazlası kullanılabilir, takas hiç kullanılmıyor. Her şey rahat, patron.")

    def test_bozuk_taninmis_kuyruk_yankidir(self):
        self.assertEqual(masa.kisa_artik("Her şeyi rahat bakıyorum.", self.YANIT, False, kuyruk=True), "kuyruk")

    def test_zaman_kosulu_yoksa_tur_olur(self):
        self.assertIsNone(masa.kisa_artik("Her şeyi rahat bakıyorum.", self.YANIT, False, kuyruk=False))

    def test_gercek_kisa_istek_korunur(self):
        for soz in ("Televizyonu kapat lütfen şimdi", "Disk neden bu kadar dolu peki", "Yarın sabah yedide beni uyandır"):
            self.assertIsNone(masa.kisa_artik(soz, self.YANIT, False, kuyruk=True), soz)

    def test_hitap_ve_durdurma_korunur(self):
        self.assertIsNone(masa.kisa_artik("Maestro her şey rahat mı", self.YANIT, False, kuyruk=True))
