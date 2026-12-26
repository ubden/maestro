# -*- coding: utf-8 -*-
"""Sese hazırlama süzgeci (2026-12-01; sunucu/pi/panel/sese_hazirla.py): (F) tablosunun 44 satırı, yanlış pozitifler, Türkçe
ek uyumu, sayı okuyucu (kardinal, sıra, ondalık, eksi), onay kartı kipi, akışta bölünme ([[EKRAN]] ve ``` parça sınırında),
idempotentlik, okunuş sözlüğü (sahibinin eki), sözlük güvenliği (Maestro'nun sesi onay/kesme sözü söylemez), maskeleme.
Örnekler: sese_hazirla_ornekleri.json.

Çalıştırma:  python -m unittest test_sese_hazirla -v   (sunucu/posta içinde)
"""
import collections
import datetime
import json
import os
import random
import shutil
import sys
import tempfile
import time
import unittest

BURA = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(BURA, "..", "pi", "panel"))
import masa  # noqa: E402
import sese_hazirla as sh  # noqa: E402

with open(os.path.join(BURA, "sese_hazirla_ornekleri.json"), encoding="utf-8") as _f:
    ORNEK = json.load(_f)


def gun(s):
    return datetime.date.fromisoformat(s) if s else None


class FTablosu(unittest.TestCase):
    def test_kirk_dort_satir(self):
        with tempfile.NamedTemporaryFile("w", suffix=".json", encoding="utf-8", delete=False) as f:      # IP adları kurulumun kendi dosyasından
            json.dump({"ip": {"203.0.113.65": "birinci sunucu"}}, f)
        self.addCleanup(os.unlink, f.name)
        self.addCleanup(setattr, sh, "SOZLUK_OZEL", sh.SOZLUK_OZEL)
        sh.SOZLUK_OZEL = f.name
        self.assertEqual(sorted(r["no"] for r in ORNEK["f_tablosu"]), list(range(1, 45)), "tablonun her satırı bir örnek")
        for r in ORNEK["f_tablosu"]:
            with self.subTest(no=r["no"], girdi=r["girdi"]):
                s = sh.ayrinti(r["girdi"], bugun=gun(r.get("bugun")))
                self.assertEqual(s.metin, r["beklenen"])
                if r["tur"]:
                    self.assertIn(r["tur"], s.isabet, "isabet sayacı türü yazmalı")

    def test_okunmaz_seyler_sese_kacmaz(self):
        """Hiçbir F satırının sesinde bağlantı, kimlik, yol, komut ya da JSON deseni kalmaz (ölçüm planı: hedef 0)."""
        import re
        kacak = re.compile(r"https?://|www\.|[0-9a-f]{8}-[0-9a-f]{4}|[A-Za-z]:\\|/[\w.-]+/[\w.-]+|\{\"|sk-live|@\w+\.\w+|\d{10,}")
        for r in ORNEK["f_tablosu"]:
            with self.subTest(no=r["no"]):
                self.assertIsNone(kacak.search(sh.hazirla(r["girdi"])), r["girdi"])

    def test_gizlenenler_ekrana_gider_anahtar_maskeli(self):
        g = []
        sh.hazirla("Bak https://github.com/ubden/maestro/pull/42 ve sk-live-9f8e7d6c5b4a3f2e1d0c, kimlik aj_000000000001.", gizlenen=g)
        g = dict(g)
        self.assertEqual(sorted(g), ["anahtar", "kimlik", "url"])
        self.assertEqual(g["url"], "https://github.com/ubden/maestro/pull/42")
        self.assertEqual(g["anahtar"], "•••1d0c", "anahtar hiçbir yere tam yazılmaz")
        self.assertEqual(g["kimlik"], "aj_000000000001")

    def test_sayac_birikir(self):
        c = collections.Counter()
        sh.hazirla("Disk %20, bellek %30.", sayac=c)
        sh.hazirla("https://x.com/a", sayac=c)
        self.assertEqual(c["yuzde"], 2)
        self.assertEqual(c["url"], 1)

    def test_yer_slack_ve_konsol(self):
        self.assertEqual(sh.hazirla("Kimlik aj_000000000001.", yer="slack"), "Kimlik Slack'te.")
        self.assertEqual(sh.hazirla("Kimlik aj_000000000001.", yer="konsol"), "Kimlik konsolda.")
        self.assertEqual(sh.EKRANA_BIRAKTIM.format(yere=sh.YERLER["slack"][1]), "Ayrıntıyı Slack'e bıraktım.")

    def test_modelin_yer_sozu_turun_yerine_gore(self):
        """Modelin kendi "ekrana yazdım" sözü (2026-12-01): ayrıntı Slack'e ya da konsola gidiyorsa sesle yerin adı söylenir."""
        durumlar = [
            ("Bağlantıyı ekrana yazdım.", "Bağlantıyı Slek'e yazdım.", "Bağlantıyı konsola yazdım."),
            ("Ekrana gönderdim, patron!", "Slek'e gönderdim, patron!", "Konsola gönderdim, patron!"),
            ("Komutu ekrana da yazdım.", "Komutu Slek'e de yazdım.", "Komutu konsola da yazdım."),
            ("Ayrıntılar ekranda.", "Ayrıntılar Slek'te.", "Ayrıntılar konsolda."),
            ("Ayrıntıyı ekrana bıraktım", "Ayrıntıyı Slek'e bıraktım.", "Ayrıntıyı konsola bıraktım."),
        ]
        for girdi, slack, konsol in durumlar:
            with self.subTest(girdi):
                self.assertEqual(sh.hazirla(girdi, yer="slack"), slack)
                self.assertEqual(sh.hazirla(girdi, yer="konsol"), konsol)
                self.assertEqual(sh.hazirla(girdi, yer="ekran"), sh.hazirla(girdi), "ekranlı turda dokunulmaz")
                self.assertNotIn("kran", sh.hazirla(girdi, yer="slack"))
        for girdi in ("Ekrana getirdim.", "SENSEI'nin ekranına yazdım.", "Televizyon ekranda film gösteriyor.",
                      "Ekranda bir pencere açtım.", "Ekrana bakın.", "Ekrandaki yazıyı okudum.", "Slack'e yazdım."):
            with self.subTest(dokunulmaz=girdi):
                s = sh.ayrinti(girdi, yer="slack")
                self.assertEqual(s.metin, sh.hazirla(girdi), "teslim fiili ya da cümle sonu yoksa değişmez")
                self.assertNotIn("yer_duzeltme", s.isabet)
        g = []
        self.assertEqual(sh.hazirla("Bak https://x.com/ekrana/yaz ekrana yazdım.", yer="slack", gizlenen=g),
                         "Bak x nokta com bağlantısı Slack'te Slek'e yazdım.")
        self.assertEqual(g, [("url", "https://x.com/ekrana/yaz")], "korunan bağlantının ham değeri değişmez")
        self.assertEqual(sh.ayrinti("Bağlantıyı ekrana yazdım.", yer="slack").isabet["yer_duzeltme"], 1)


class Bos(unittest.TestCase):
    def test_yalniz_kod_tablo_json_soylenmez(self):
        for x in ORNEK["bos"]:
            with self.subTest(x):
                s = sh.ayrinti(x)
                self.assertEqual(s.metin, "")
                self.assertTrue(s.tamamen_gizli)

    def test_ekran_blogu_ve_bos_metin(self):
        self.assertEqual(sh.hazirla("[[EKRAN]]https://x.com/a[[/EKRAN]]"), "")
        self.assertFalse(sh.ayrinti("[[EKRAN]]x[[/EKRAN]]").tamamen_gizli, "EKRAN bloğu LLM'in kendi kararıdır: tek cümle eklenmez")
        self.assertEqual(sh.hazirla(""), "")
        self.assertEqual(sh.hazirla(None), "")
        self.assertEqual(sh.hazirla("Adres ekranda. [[EKRAN]]https://x.com/a[[/EKRAN]] Tamam."), "Adres ekranda. Tamam.")


class YanlisPozitif(unittest.TestCase):
    def test_ornekler(self):
        for girdi, beklenen in ORNEK["yanlis_pozitif"]:
            with self.subTest(girdi):
                self.assertEqual(sh.hazirla(girdi), beklenen)


class IpBlogu(unittest.TestCase):
    def test_k7_blok_ve_adres_sozu(self):
        """2026-12-02 sınaması (K7): "192.168.0.x bloğunda değil, 192.168.1.x bloğunda" sese "yüz doksan iki nokta … sıfır.x"
        diye, CIDR "adres ekranda/yirmi dört" diye gidiyordu; "IP adresi 1.2.3.4" "adresi adres ekranda" oluyordu."""
        for girdi, beklenen in [
                ("Pi'nin yerel IP adresi 192.168.1.20; 192.168.0.x bloğunda değil, 192.168.1.x bloğunda.",
                 "Pi'nin yerel ay pi adresi ekranda; ekrandaki adres bloğunda değil, ekrandaki adres bloğunda."),
                ("192.168.0.0/24 ağında.", "ekrandaki adres ağında."),
                ("Ağ 192.168.1.x.", "Ağ adres bloğu ekranda."),
                ("IP adresi: 10.0.0.5", "ay pi adresi: ekranda."),
                # ikinci sınama (Y6): "adres ekranda adresinde" yinelemesi
                ("Pi 192.0.2.20 adresinde çalışıyor.", "Pi ekrandaki adresinde çalışıyor.")]:
            with self.subTest(girdi):
                self.assertEqual(sh.hazirla(girdi), beklenen)
        self.assertNotIn("nokta", sh.hazirla("192.168.0.* bloğunda"))
        self.assertEqual(sh.hazirla("192.168.1.x bloğunda", yer="slack"), "Slack'teki adres bloğunda.")


class UslupAgi(unittest.TestCase):
    def test_k4_ihlaller_yakalanir_metin_degismez(self):
        """2026-12-02 ikinci sınama (K4): SENSEI "süreyi söylemeniz yeter" dedi. Kalıp yeniden yazılmaz, yalnız yakalanır."""
        for metin, tur in [("Sessize almamı isterseniz süreyi söylemeniz yeter.", "yeter"), ("Demeniz yeterli olur.", "yeter"),
                           ("Evet ya da hayır yeter.", "yeter"), ("Bunu siz yapmadıysanız söyleyin, bakmam gerekir.", "buyruk"),
                           ("İstersen sessiz kipe alabilirim.", "sen")]:
            with self.subTest(metin):
                self.assertIn(tur, [t for t, _ in sh.uslup_ihlalleri(metin)])
                self.assertNotIn("…", sh.hazirla(metin))
        for metin in ("Disk yeterli, patron.", "Şöyle bir sorun var.", 'Patron "bana söyle" dedi.', "Bakın, yedek tamam.",
                      "İsterseniz sessiz kipe alabilirim.", "Süreyi söyler misiniz?", "[[EKRAN]]söyleyin[[/EKRAN]] Tamam."):
            with self.subTest(metin):
                self.assertEqual(sh.uslup_ihlalleri(metin), [])


class EkUyumu(unittest.TestCase):
    def test_metin(self):
        for girdi, beklenen in ORNEK["ek_uyumu"]:
            with self.subTest(girdi):
                self.assertEqual(sh.hazirla(girdi), beklenen)

    def test_ek_uyumla(self):
        for (k, e), b in [(("beş", "i"), "beşi"), (("dört", "ü"), "dördü"), (("lira", "ye"), "liraya"), (("dolar", "ye"), "dolara"),
                          (("dört", "te"), "dörtte"), (("otuz", "da"), "otuzda"), (("altı", "sı"), "altısı"), (("ey pi ay", "yi"), "ey pi ayı"),
                          (("es es he", "a"), "es es heye"), (("üç", "üncü"), "üçüncü"), (("gigabayt", "lık"), "gigabaytlık"),
                          (("bin", "den"), "binden"), (("x", ""), "x"), (("Ormaks", "taki"), "Ormakstaki"),
                          (("lira", "daki"), "liradaki"), (("Dokploy", "dakiler"), "Dokploydakiler")]:
            self.assertEqual(sh.ek_uyumla(k, e), b, (k, e))


class SayiOkuyucu(unittest.TestCase):
    def test_kardinal(self):
        for n, b in ORNEK["sayi"]:
            self.assertEqual(sh.sayi_oku(n), b, n)

    def test_sira(self):
        for n, b in ORNEK["sira"]:
            self.assertEqual(sh.sira_oku(n), b, n)

    def test_ondalik_ve_binlik(self):
        for s, b in ORNEK["ondalik"]:
            self.assertEqual(sh._sayi_metni(s), b, s)
        self.assertEqual(sh.ondalik_oku("3", "5", bucuk=True), "üç buçuk")
        self.assertEqual(sh.ondalik_oku("0", "5", bucuk=True, yarim=True), "yarım")
        self.assertEqual(sh.ondalik_oku("2", "0"), "iki virgül sıfır")

    def test_metin_icinde(self):
        for girdi, beklenen in ORNEK["metin_sayi"]:
            with self.subTest(girdi):
                self.assertEqual(sh.hazirla(girdi), beklenen)

    def test_cok_buyuk_rakam_rakam(self):
        self.assertEqual(sh.sayi_oku(10 ** 22), "bir " + " ".join(["sıfır"] * 22))
        self.assertEqual(sh.rakam_oku("0123"), "sıfır bir iki üç")


class KartKipi(unittest.TestCase):
    def test_eposta_her_zaman_okunur(self):
        for girdi, beklenen in ORNEK["kart_kipi"]:
            with self.subTest(girdi):
                self.assertEqual(sh.hazirla(girdi, kip="kart"), beklenen)
        self.assertEqual(sh.hazirla("Alıcı: muhasebe.fatura@sirket-adi.com.tr."), "Alıcı: e-posta adresi ekranda.",
                         "yanıt kipinde uzun adres okunmaz")


class Akis(unittest.TestCase):
    def calistir(self, parcalar):
        a = sh.Akis()
        ses, ekran = [], []
        for p in parcalar:
            for t, s in a.ekle(p):
                (ses if t == "ses" else ekran if t == "ekran" else []).append(s.strip())
        for t, s in a.bosalt():
            (ses if t == "ses" else ekran if t == "ekran" else []).append(s.strip())
        return ses, ekran

    def test_her_bolunmede_ayni_sonuc(self):
        rastgele = random.Random(42)
        for o in ORNEK["akis"]:
            m = o["metin"]
            bolunmeler = [[m]] + [[m[i:i + n] for i in range(0, len(m), n)] for n in (1, 2, 3, 5, 7, 11)]
            for _ in range(20):
                kes = sorted(rastgele.sample(range(1, len(m)), min(6, len(m) - 1)))
                bolunmeler.append([m[a:b] for a, b in zip([0] + kes, kes + [len(m)])])
            for parcalar in bolunmeler:
                with self.subTest(metin=m[:30], parca=len(parcalar)):
                    ses, ekran = self.calistir(parcalar)
                    self.assertEqual(ses, o["ses"])
                    self.assertEqual(ekran, o["ekran"])

    def test_kod_blogu_bolunse_de_seslenmez(self):
        m = "Şunu çalıştır:\n```bash\nls -la. x\n```\nSonra bak. Bitti."
        for n in (1, 2, 3, 4, 9):
            a = sh.Akis()
            cikti = []
            for i in range(0, len(m), n):
                cikti += a.ekle(m[i:i + n])
            cikti += a.bosalt()
            ses = [sh.hazirla(s) for t, s in cikti if t == "ses"]
            self.assertEqual([s for t, s in cikti if t == "kod"], ["bash\nls -la. x"])
            self.assertEqual(" ".join(ses), "Şunu çalıştır: kod ekranda. Sonra bak. Bitti.")

    def test_gosterim_blogu_kaynagi_okunmaz_adi_soylenir(self):
        # Sohbetin gösterim blokları (md.js, 2026-12-10): şema, kart ve çubuk kaynağı sese girmez; yerine kısa adı
        m = ("Akış şöyle:\n```mermaid\nflowchart TD\n A[İstek] --> B{Yönlendirici}\n```\nMaliyet düşük.\n"
             "```kartlar\n1 milyon token | $0.042 | 4,2 sent\n```\nGecikme de öyle:\n```Çubuk\nA | 0,42 | sn\niyi: düşük\n```\nBitti.")
        beklenen = "Akış şöyle: şema ekranda. Maliyet düşük. özet kartları ekranda. Gecikme de öyle: karşılaştırma grafiği ekranda. Bitti."
        self.assertEqual(sh.hazirla(m), beklenen)
        for n in (1, 2, 5, 11):
            a = sh.Akis()
            cikti = []
            for i in range(0, len(m), n):
                cikti += a.ekle(m[i:i + n])
            cikti += a.bosalt()
            ses = " ".join(x for x in (sh.hazirla(s) for t, s in cikti if t == "ses") if x)
            self.assertEqual(ses, beklenen, "parça boyu %d" % n)
            for yasak in ("flowchart", "Yönlendirici", "0.042", "iyi"):
                self.assertNotIn(yasak, ses)
        self.assertEqual(sh.hazirla("```mermaid\ngraph TD\nA-->B\n```"), "", "yalnız şemadan oluşan parça söylenmez")
        self.assertEqual(sh.hazirla("Akış:\n```mermaid\nA-->B\n```", yer="slack"), "Akış: şema Slack'te.")

    def test_adimlar_ilerleme_durum_kaynagi_okunmaz_adi_soylenir(self):
        # Etkileşimli sohbet 1. aşama (2026-12-14): üç yeni gösterim bloğu; eşanlamlı ve büyük harfli adlar da tanınır.
        # 2026-12-14 (kucukler-4, BİLEREK DEĞİŞTİ): çözülebilen blokta adı değil SAYILARI söylenir (GosterimOzeti sınıfı); adım başlığı
        # ve sonucu yine okunmaz; durum etiketi ve ilerlemenin iş adı sayının ne olduğunu söyler. Çözülemeyen blokta eski davranış.
        m = ("Plan şu:\n```adimlar\nDağıtım\ntamam | Yedek alındı | 2,1 GB\nhata | Bildirim | Slack yanıt vermedi\n```\n"
             "Tarama sürüyor:\n```İlerleme\nkesif | Depolar | 60\nkod | Sınamalar | bitti\n```\n"
             "Özet:\n```durum\niyi | 12 | çalışıyor\nkritik | 1 | yanıt vermiyor\n```\nBitti.")
        beklenen = ("Plan şu: iki adımdan biri tamam, biri hatalı; ayrıntı ekranda. Tarama sürüyor: Depolar yüzde altmış, Sınamalar bitti. "
                    "Özet: on iki çalışıyor, bir yanıt vermiyor; ayrıntı ekranda. Bitti.")
        self.assertEqual(sh.hazirla(m), beklenen)
        for n in (1, 3, 7, 13):
            a = sh.Akis()
            cikti = []
            for i in range(0, len(m), n):
                cikti += a.ekle(m[i:i + n])
            cikti += a.bosalt()
            ses = " ".join(x for x in (sh.hazirla(s) for t, s in cikti if t == "ses") if x)
            self.assertEqual(ses, beklenen, "parça boyu %d" % n)
            for yasak in ("Yedek", "Slack", "Bildirim", "Dağıtım", "kesif", "60", "12", "|"):
                self.assertNotIn(yasak, ses)
        for ad, soz in (("Adımlar", "bir adım bekliyor; ayrıntı"), ("adim", "bir adım bekliyor; ayrıntı"), ("İlerleme", "ilerleme"),
                        ("DURUM", "durum özeti"), ("steps", "kod"), ("progress", "kod"), ("status", "kod")):   # İngilizce ad: kod bloğu
            self.assertEqual(sh.hazirla("Bak:\n```%s\na | b\n```" % ad), "Bak: %s ekranda." % soz, ad)
        self.assertEqual(sh.hazirla("```durum\niyi: 3\n```"), "", "yalnız (çözülemeyen) bloktan oluşan parça söylenmez")
        self.assertEqual(sh.hazirla("```durum\niyi | 3 | tamam\n```"), "üç tamam; ayrıntı ekranda.", "çözülen blokta sayılar söylenir")
        self.assertEqual(sh.hazirla("Adımlar:\n```adimlar\ntamam | x\n```", yer="konsol"), "Adımlar: bir adım tamam; ayrıntı konsolda.")

    def test_cip_gorsel_ve_not_isareti(self):
        self.assertEqual(sh.hazirla("Fiyat düştü ([Anthropic](https://www.anthropic.com/pricing), [OpenRouter](https://openrouter.ai/docs)). Tamam."),
                         "Fiyat düştü. Tamam.")
        self.assertEqual(sh.hazirla("Panel böyle görünüyor: ![ekran](/gelen/ekran-1.png)\nBakabilirsiniz."),
                         "Panel böyle görünüyor: görsel ekranda. Bakabilirsiniz.")
        s = sh.hazirla("Bak: ![x](data:image/png;base64,%s)\nBitti." % ("iVBORw0KGgo" * 400))
        self.assertEqual(s, "Bak: görsel ekranda. Bitti.")
        self.assertEqual(sh.hazirla("> [!UYARI] Kota\n> Güçlü katman kotayı hızlı tüketir."), "Uyarı: Kota. Güçlü katman kotayı hızlı tüketir.")
        self.assertEqual(sh.hazirla("> [!İPUCU]\n> Kısa soru hızlı katmana gider."), "İpucu: Kısa soru hızlı katmana gider.")
        self.assertEqual(sh.hazirla("> [!AYRINTI] Kurallar\n> Kalıp eşleşirse model çağrılmaz."), "Kurallar. Kalıp eşleşirse model çağrılmaz.")

    def test_sayidan_sonra_nokta_beklenir(self):
        a = sh.Akis()
        self.assertEqual(a.ekle("Bu sıralamada 3. "), [], "ardındaki harf gelmeden bölünmez")
        self.assertEqual(a.ekle("sırada."), [])
        self.assertEqual(a.bosalt(), [("ses", "Bu sıralamada 3. sırada.")])

    def test_onsoz_hemen_cikar(self):
        a = sh.Akis()
        self.assertEqual(a.ekle("Hemen bakıyorum. "), [("ses", "Hemen bakıyorum.")], "araçtan önceki önsöz beklemez")

    def test_uzun_noktalamasiz_bolunur_baglanti_bolunmez(self):
        a = sh.Akis()
        url = "https://ornek.com/" + "a" * 300
        cikti = a.ekle("kelime " * 60 + url + " son")
        self.assertTrue(cikti and all(t == "ses" for t, _ in cikti))
        tum = "".join(s for _, s in cikti) + "".join(s for _, s in a.bosalt())
        self.assertIn(url, tum.replace("  ", " "))
        for _, s in cikti:
            self.assertTrue(url in s or "https" not in s, "bağlantı parça sınırında bölünmez")

    def test_ekran_suzgeci_ve_etiketsiz(self):
        e = sh.EkranSuzgeci()
        cikti = [e.ekle(p) for p in ["Adres ekranda. [[EK", "RAN]]https://x.com/", "a[[/EKR", "AN]] Tamam."]] + [e.bitir()]
        self.assertEqual("".join(c[0] for c in cikti), "Adres ekranda.  Tamam.")
        self.assertEqual([b for c in cikti for b in c[1]], ["https://x.com/a"])
        self.assertEqual(sh.etiketsiz("A. [[EKRAN]]x[[/EKRAN]] B."), "A. \nx\n B.")
        e = sh.EkranSuzgeci()
        self.assertEqual(e.ekle("kod ```x``` kalır [[EKRAN]]y"), ("kod ```x``` kalır ", []))
        self.assertEqual(e.bitir(), ("", ["y"]), "kapanmamış blok sonda ekrana")


def akis_sesi(m, n):
    """Metni n karakterlik parçalarla Akis'e verir; sese giden cümlelerin hazırlanmış hâli (panelin TTS yolu)."""
    a = sh.Akis()
    cikti = []
    for i in range(0, len(m), n):
        cikti += a.ekle(m[i:i + n])
    cikti += a.bosalt()
    return " ".join(x for x in (sh.hazirla(s) for t, s in cikti if t == "ses") if x)


class OneriSatirlari(unittest.TestCase):
    """2026-12-14 (4. aşama Paket G): yanıt sonu ```oneri bloğu seste hiç yoktur: ne satırları ne adı ("kod ekranda" da denmez); tam metin
    yolu (hazirla) ve akış yolu (Akis, panelin TTS'i) aynı; kapanmamış blok da sessiz; yalnız bu ad."""

    def test_ne_satirlari_ne_adi_okunur(self):
        m = "Rapor hazır, ayrıntılar tabloda.\n```oneri\nTabloyu Excel olarak ver\nGeçen ayla karşılaştır\n```"
        beklenen = "Rapor hazır, ayrıntılar tabloda."
        self.assertEqual(sh.hazirla(m), beklenen)
        for n in (1, 2, 5, 11, 400):
            self.assertEqual(akis_sesi(m, n), beklenen, "parça boyu %d" % n)
        for ad in ("Öneri", "ÖNERİ", "ONERI", "öneri"):
            self.assertEqual(sh.hazirla("Bitti.\n```%s\nTabloyu ver\n```" % ad), "Bitti.", ad)
            self.assertEqual(akis_sesi("Bitti.\n```%s\nTabloyu ver\n```" % ad, 3), "Bitti.", ad)
        self.assertEqual(sh.hazirla("```oneri\nTabloyu ver\n```"), "", "yalnız öneriden oluşan parça söylenmez")
        self.assertEqual(sh.hazirla("Bitti.\n```oneri\nTabloyu"), "Bitti.", "kapanmamış blok da sessiz")
        self.assertEqual(akis_sesi("Bitti.\n```oneri\nTabloyu", 4), "Bitti.")
        self.assertEqual(sh.hazirla("Bak:\n```oneriler\nA\n```"), "Bak: kod ekranda.", "yalnız bu ad: başka ad olağan kod bloğu")
        s = sh.ayrinti("Bitti.\n```oneri\nTabloyu ver\n```")
        self.assertEqual((s.metin, s.gizlenen), ("Bitti.", []), "ayrıntı kanalına (Slack / bildirim) da gizlenen olarak gitmez")


class GosterimOzeti(unittest.TestCase):
    """2026-12-14 (kucukler-4): durum / adimlar / ilerleme bloğunun sayıları tek cümleyle söylenir; konsolun çözücüsüyle (md.js) aynı
    satırlar sayılır; çözülemeyen ya da kapanmamış blokta eski davranış; tam metin ve akış yolu aynı sonucu verir."""

    def ayni(self, m, beklenen, yer="ekran"):
        self.assertEqual(sh.hazirla(m, yer=yer), beklenen)
        if yer == "ekran":
            for n in (1, 2, 5, 11, len(m)):
                self.assertEqual(akis_sesi(m, n), beklenen, "akış, parça boyu %d" % n)

    def test_durum_tek_cumle(self):
        m = "Defterde durum:\n```durum\nDefter\nkritik | 13 | gecikmiş\nuyarı | 7 | kanıtsız\niyi | 2 | bugün vadeli\n```\nGerisi düzenli."
        self.ayni(m, "Defterde durum: on üç gecikmiş, yedi kanıtsız, iki bugün vadeli; ayrıntı ekranda. Gerisi düzenli.")
        self.ayni(m, "Defterde durum: on üç gecikmiş, yedi kanıtsız, iki bugün vadeli; ayrıntı Slack'te. Gerisi düzenli.", yer="slack")
        self.assertNotIn("Defter ", sh.hazirla(m).split(":", 1)[1], "başlık satırı okunmaz")
        s = sh.ayrinti(m)
        self.assertEqual(s.isabet["gosterim_ozeti"], 1)
        self.assertFalse(s.tamamen_gizli)

    def test_durum_md_js_kurallari(self):
        # tür başına tek satır (ikinci kritik atılır), bilinmeyen tür ve sayısız satır atlanır, eşanlamlı tür, etiketsiz satırda tür adı
        m = "```durum\n| tur | sayi | etiket |\n|---|---|---|\n🔴 | 1 | yanıt vermiyor\ncritical | 9 | ikinci\nbilinmez | 4 | x\nwarning | yok | y\n✅ | 12\n```"
        self.ayni(m, "bir yanıt vermiyor, on iki iyi; ayrıntı ekranda.")
        self.ayni("```durum\nuyarı | 3\n```", "üç uyarı; ayrıntı ekranda.")
        self.ayni("```durum\nkritik | %20 | disk\n```", "yüzde yirmi disk; ayrıntı ekranda.")

    def test_durum_etiketi_guvenlik_kurallarindan_gecer(self):
        g = []
        s = sh.hazirla("```durum\nkritik | 2 | https://ornek.com/panel/x hata\nuyarı | 1 | /etc/maestro/ops.env\n```", gizlenen=g)
        self.assertNotIn("http", s)
        self.assertNotIn("/etc", s)
        self.assertIn(("url", "https://ornek.com/panel/x"), g)

    def test_adimlar(self):
        self.ayni("Durum:\n```adimlar\ntamam | Yedek\ntamam | Paket\ntamam | Kurulum\nsuruyor | Yeniden başlatma\nbekliyor | Sınama\n```",
                  "Durum: beş adımdan üçü tamam, biri sürüyor; ayrıntı ekranda.")
        self.ayni("```adimlar\n✓ | a\nhata | b | Slack yanıt vermedi\natlandi | c\n⏳ | d\n```",
                  "dört adımdan biri tamam, biri sürüyor, biri hatalı, biri atlandı; ayrıntı ekranda.")
        self.ayni("```adimlar\ntamam | a\nbitti | b\n```", "iki adımın hepsi tamam; ayrıntı ekranda.")
        self.ayni("```adimlar\nBaşlık\na | b\nc\n```", "bir adım bekliyor; ayrıntı ekranda.")
        self.ayni("```adimlar\n" + "".join("tamam | a%d\n" % i for i in range(10)) + "hata | z\n```",
                  "on bir adımdan onu tamam, biri hatalı; ayrıntı ekranda.")
        for yasak in ("Yedek", "Paket", "Slack"):
            self.assertNotIn(yasak, sh.hazirla("```adimlar\ntamam | Yedek | Paket\nhata | Slack\n```"))

    def test_ilerleme(self):
        self.ayni("Tarama:\n```ilerleme\nkesif | Depolar taranıyor | 60\n```", "Tarama: yüzde altmış.")
        self.ayni("```ilerleme\nTarama | 3/5\n```", "yüzde altmış.")
        self.ayni("```ilerleme\na | x | bitti\nb | y | hata\nc | z | 0\n```", "x bitti, y hata, z yüzde sıfır.")
        self.ayni("```ilerleme\n" + "".join("a%d | iş%d | %d\n" % (i, i, 10 * i + 5) for i in range(5)) + "```",
                  "iş0 yüzde beş, iş1 yüzde on beş, iş2 yüzde yirmi beş, iş3 yüzde otuz beş; ayrıntı ekranda.")

    def test_bozuk_ve_yarim_blokta_bugunku_davranis(self):
        for m, beklenen in (("Özet:\n```durum\nkritik: 13 gecikmiş\n```\nBitti.", "Özet: durum özeti ekranda. Bitti."),
                            ("Özet:\n```adimlar\n\n```\nBitti.", "Özet: adımlar ekranda. Bitti."),
                            ("Özet:\n```ilerleme\na | b | c\n```\nBitti.", "Özet: ilerleme ekranda. Bitti."),
                            ("Özet:\n```durum\nkritik | 13 | gecikmiş", "Özet: durum özeti ekranda."),
                            ("Özet:\n```adimlar\ntamam | a\ntamam | b", "Özet: adımlar ekranda.")):
            with self.subTest(m):
                self.ayni(m, beklenen)
        self.assertEqual(sh.hazirla("```durum\nkritik | 13 | gecikmiş"), "", "yarım blok tek başına söylenmez")
        self.assertIsNone(sh.gosterim_ozeti("```mermaid\nA | 1\n```"))
        self.assertIsNone(sh.gosterim_ozeti("```kartlar\nA | 1 | x\n```"))

    def test_alan_ve_toplam_siniri(self):
        """Güvenlik gözden geçirmesi: etiket, sayı alanı ve iş adı en çok 60 karakter (sözcük sınırında); blok özeti en çok 300 karakter;
        akış yolu ve tam metin yolu aynı cümleyi üretir (uzun etiketli ilerleme örneği)."""
        uzun = "Depolar taranıyor ve her biri için sınama koşuluyor, sonra rapor yazılıyor ve patrona gönderiliyor"
        m = "Tarama:\n```ilerleme\nkesif | %s | 60\nkod | %s | bitti\n```\nBitti." % (uzun, uzun.replace("Depolar", "Belgeler"))
        ozet = sh.gosterim_ozeti(m[m.index("```"):m.rindex("```") + 3])
        self.assertEqual(ozet, ("Depolar taranıyor ve her biri için sınama koşuluyor, sonra yüzde 60, "
                                "Belgeler taranıyor ve her biri için sınama koşuluyor, sonra bitti", False))
        self.ayni(m, "Tarama: Depolar taranıyor ve her biri için sınama koşuluyor, sonra yüzde altmış, Belgeler taranıyor ve her biri "
                     "için sınama koşuluyor, sonra bitti. Bitti.")
        for satir in ("```ilerleme\n" + "".join("a%d | %s %d | %d\n" % (i, uzun, i, 10 + i) for i in range(8)) + "```",
                      "```durum\nkritik | 13 %s | %s\nuyarı | 7 %s | %s\niyi | 2 %s | %s\n```" % ((uzun,) * 6),
                      "```durum\nkritik | 13 | %s\n```" % ("x" * 200)):
            with self.subTest(satir[:40]):
                cumle, ayrinti = sh.gosterim_ozeti(satir)
                self.assertLessEqual(len(cumle), sh.OZET_TOPLAM_EN_COK)
                for parca in cumle.split(", "):
                    self.assertLessEqual(len(parca), 2 * sh.OZET_ALAN_EN_COK + 12, parca)
                self.assertTrue(ayrinti, "sığmayan öğe varsa ya da durum bloğunda ayrıntı ekrana")
                self.assertEqual(sh.hazirla(satir), akis_sesi(satir, 7))
        self.assertEqual(sh.gosterim_ozeti("```durum\nkritik | 13 | %s\n```" % ("x" * 200))[0], "13 " + "x" * 60, "boşluksuz metin 60'ta kesilir")
        self.assertEqual((sh.OZET_ALAN_EN_COK, sh.OZET_TOPLAM_EN_COK), (60, 300))

    def test_ozet_kurali_ayrintida_tek_yer(self):
        self.assertEqual(sh.gosterim_ozeti("durum\nkritik | 13 | gecikmiş"), ("13 gecikmiş", True), "çitsiz (akış) biçim")
        self.assertEqual(sh.gosterim_ozeti("```adimlar\ntamam | a\ntamam | b\nsuruyor | c\n```"), ("3 adımdan 2'si tamam, 1'si sürüyor", True))
        self.assertEqual(sh.gosterim_ozeti("```ilerleme\na | 60\n```"), ("yüzde 60", False))
        self.assertEqual(sh.OZET_EN_COK, 4)


class KartKimligi(unittest.TestCase):
    """2026-12-14: kart ve görev kimliği (K-12, G-3) YALNIZ bağlamı kimlik olduğunu söylüyorsa sese girmez (güvenlik gözden geçirmesi:
    "kart" / "görev" sözcüğünün yanında, parantez ya da ters tırnak içinde, [kart K-n] / (kart K-n) / gorev://G-n); yazı yolu değişmez."""

    def test_baglamla_okunmaz(self):
        for girdi, beklenen in (("Kartı açtım (K-1).", "Kartı açtım."), ("Seçenekleri karta koydum (K-12), bekliyorum.",
                                                                          "Seçenekleri karta koydum, bekliyorum."),
                                ("K-3 kartından seçebilirsiniz.", "kartından seçebilirsiniz."), ("Kart K-5 açıldı.", "Kart açıldı."),
                                ("G-12 görevini durdurdum.", "görevini durdurdum."), ("Görev: G-4 sürüyor.", "Görev: sürüyor."),
                                ("[kart K-7] Seçim geldi.", "Seçim geldi."), ("(kart K-2) açıldı.", "açıldı."),
                                ("Kart `K-4` açık.", "Kart açık."), ("Ayrıntı gorev://G-5 kaydında.", "Ayrıntı kaydında."),
                                ("Seçimi aldım (K-8 kartı).", "Seçimi aldım, kartı.")):
            with self.subTest(girdi):
                self.assertEqual(sh.hazirla(girdi), beklenen)
                self.assertNotRegex(akis_sesi(girdi, 3), r"[KG]-\d|[Kk]e bir")
        self.assertEqual(sh.ayrinti("kart K-1 ve (K-2) açık.").isabet["kart_kimligi"], 2)

    def test_baglamsiz_okunmaya_devam_eder(self):
        for girdi in ("G-20 zirvesinde konuşuldu.", "K-9 köpek birimi geldi.", "G-7 ülkeleri toplandı.", "K-12 açıldı.",
                      "K-1'i kapattım.", "Toplantı G-20 ile ilgili."):
            with self.subTest(girdi):
                s = sh.ayrinti(girdi)
                self.assertEqual(s.isabet["kart_kimligi"], 0)
                self.assertRegex(s.metin, r"[KG]-\d", "kimlik okunur")
                self.assertRegex(akis_sesi(girdi, 3), r"[KG]-\d")
        for girdi in ("K-0 sıfır.", "AK-47 tüfeği.", "k-1 kartı küçük harf.", "K-1a sürümü.", "K-1-2 aralığı.", "UBD-12 görevi."):
            with self.subTest(girdi):
                self.assertEqual(sh.ayrinti(girdi).isabet["kart_kimligi"], 0)
        self.assertEqual(sh.etiketsiz("Kartı açtım (K-1)."), "Kartı açtım (K-1).", "yazı yolu değişmez")


class Genel(unittest.TestCase):
    def tum_girdiler(self):
        g = [r["girdi"] for r in ORNEK["f_tablosu"]] + [x for x, _ in ORNEK["yanlis_pozitif"]] + [x for x, _ in ORNEK["ek_uyumu"]]
        return g + [x for x, _ in ORNEK["metin_sayi"]]

    def test_idempotent(self):
        for x in self.tum_girdiler():
            with self.subTest(x):
                bir = sh.hazirla(x)
                self.assertEqual(sh.hazirla(bir), bir)

    def test_maestronun_sesi_onay_ya_da_kesme_sozu_soylemez(self):
        """Süzgecin kendi ifadeleri ve okunuş sözlüğünün değerleri masa sözlüklerinden (onay, ret, kapat, yerel sözler) ve
        araya girme kesme listesinden hiçbir söz içermez (masa: yankı tuzağı)."""
        ifadeler = [sh.GIZLI_IFADE, "kod ekranda", "komut ekranda", "adres ekranda", "e-posta adresi ekranda", "veri ekranda",
                    "bir satırlık tablo ekranda", "sonu sıfır bir", "son dört hanesi"] + \
                   [sh.EKRANA_BIRAKTIM.format(yere=y[1]) for y in sh.YERLER.values()]
        sz = sh.sozluk()
        ifadeler += list(sz["kisaltma"].values()) + list(sz["ad"].values()) + list(sz["alan_adi"].values()) + list(sz["ip"].values())
        sozlukler = (masa.VARSAYILAN_ONAY_SOZLERI, masa.VARSAYILAN_RET_SOZLERI, masa.VARSAYILAN_KAPAT_SOZLERI) + \
            tuple(masa.VARSAYILAN_KOMUT_SOZLERI.values()) + (masa.KESME_SOZLERI,)
        for x in ifadeler:
            with self.subTest(x):
                self.assertTrue(masa._sozsuz(x, sozlukler), x)

    def test_sozluk_eki_ve_kapatma(self):
        d = tempfile.mkdtemp(prefix="okunus-")
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        ek = os.path.join(d, "ek.json")
        with open(ek, "w", encoding="utf-8") as f:
            json.dump({"ad": {"Portainer": "Portayner", "Zabbix": ""}, "kisaltma": {"XYZ": "iks ye ze"}}, f)
        sz = sh.sozluk((sh.SOZLUK_YOLU, ek))
        self.assertEqual(sh.hazirla("Portainer ve Zabbix, XYZ.", sz=sz), "Portayner ve Zabbix, iks ye ze.")
        self.assertEqual(sh.sozluk((sh.SOZLUK_YOLU, ek)), sz, "değişmeyen dosya önbellekten")
        bozuk = os.path.join(d, "bozuk.json")
        with open(bozuk, "w", encoding="utf-8") as f:
            f.write("{bozuk")
        self.assertEqual(sh.sozluk((sh.SOZLUK_YOLU, bozuk))["ad"]["Portainer"], "Portaynır", "bozuk ek yok sayılır")
        sh._SOZLUK.update(imza=None, veri=None)

    def test_maskele(self):
        m = sh.maskele("token: abc123, sk-live-9f8e7d6c5b4a3f2e1d0c ve Ab3dEf6hIj9kLm2nOp5qRs8tUv1wXy4z; adres https://x.com/a")
        self.assertEqual(m, "token: ••• sk-live-9f8e7d6c5b4a3f2e1d0c ve •••Xy4z; adres https://x.com/a".replace(
            "sk-live-9f8e7d6c5b4a3f2e1d0c", "•••1d0c").replace("token: •••", "token: •••"))

    def test_hiz(self):
        metin = " ".join(r["girdi"] for r in ORNEK["f_tablosu"]) * 3
        t = time.perf_counter()
        sh.hazirla(metin)
        self.assertLess(time.perf_counter() - t, 0.5, "uzun metin bile yarım saniyenin altında")


# Ses etiketleri (2026-12-11, sahibinin kararı): izin listesindeki [etiket] SESE aynen gider, YAZIDA çıkarılır; kod korunur.
SAHIBIN_ORNEGI = ('[thoughtful] Sabah saat yedi... [short pause] Telefonunuza bir bildirim geliyor. [whisper] "Günaydın. Gece '
                  'boyunca tamamlanan operasyonlarınızın raporu hazır." [thoughtful] Peki ya bu mesajı gönderen, şirketinizin '
                  'yapay zekâ operasyon yöneticisiyse?')


class SesEtiketi(unittest.TestCase):
    def test_izin_listesi(self):
        for e in ("laughs", "sighs", "whispers", "whisper", "short pause", "thoughtful", "let down", "clears throat", "excited"):
            self.assertIn(e, sh.SES_ETIKETLERI)
        self.assertTrue(all(e == e.lower() for e in sh.SES_ETIKETLERI))
        self.assertTrue(sh.ses_etiketi_mi("Laughs") and sh.ses_etiketi_mi("whispering,  playful") and sh.ses_etiketi_mi("let  down"))
        self.assertFalse(sh.ses_etiketi_mi("0") or sh.ses_etiketi_mi("foo") or sh.ses_etiketi_mi("laughs, foo"))
        self.assertEqual(sh.ETIKETLI_MODELLER >= {"eleven_v4", "eleven_v4_turbo"}, True)

    def test_sahibin_ornegi_ses(self):
        s = sh.hazirla(SAHIBIN_ORNEGI)
        for e in ("[thoughtful]", "[short pause]", "[whisper]"):
            self.assertIn(e, s)
        self.assertEqual(sum(s.count(e) for e in ("[thoughtful]", "[short pause]", "[whisper]")), 4, "dört etiket sese aynen gider")
        self.assertIn("yedi...", s, "üç nokta (duraksama) korunur")
        self.assertIn('"Günaydın.', s)
        self.assertIn('hazır."', s, "tırnaklar korunur")

    def test_sahibin_ornegi_yazi(self):
        y = sh.ses_etiketsiz(SAHIBIN_ORNEGI)
        self.assertNotIn("[", y)
        self.assertEqual(y, 'Sabah saat yedi... Telefonunuza bir bildirim geliyor. "Günaydın. Gece boyunca tamamlanan '
                            'operasyonlarınızın raporu hazır." Peki ya bu mesajı gönderen, şirketinizin yapay zekâ operasyon '
                            'yöneticisiyse?')
        self.assertEqual(sh.etiketsiz(SAHIBIN_ORNEGI), y)

    def test_ses_yolu(self):
        self.assertEqual(sh.hazirla("[laughs] Harika, sunucu açıldı."), "[laughs] Harika, sunucu açıldı.")
        self.assertEqual(sh.hazirla("Evet [sighs]."), "Evet [sighs].")
        self.assertEqual(sh.hazirla("[whispering, playful] Sır bu."), "[whispering, playful] Sır bu.")
        self.assertEqual(sh.hazirla("Bilinmeyen [foo] parantez."), "Bilinmeyen foo parantez.", "listede olmayan: bugünkü gibi")
        self.assertEqual(sh.hazirla("[laughs]"), "", "yalnız etiket tek başına gitmez")
        self.assertEqual(sh.hazirla("Bak `[laughs]` kodu."), "Bak kod ekranda kodu.", "satır içi koddaki etiket sese gitmez")
        self.assertEqual(sh.hazirla("[metin](https://a.com/x) güzel."), "metin güzel.", "markdown bağlantısı eskisi gibi")
        self.assertEqual(sh.hazirla("[[EKRAN]][laughs] x[[/EKRAN]] Tamam."), "Tamam.", "EKRAN bloğu sese gitmez")
        self.assertEqual(sh.ayrinti("[laughs] Tamam.").isabet["ses_etiketi"], 1)

    def test_etiketsiz_model(self):
        self.assertEqual(sh.hazirla("[laughs] Harika. [sighs] Peki.", etiket=False), "Harika. Peki.", "etiket okunmaz, silinir")

    def test_yazi_yolu_kod_korunur(self):
        girdi = ("Önce [laughs] şuna bakın: `arr[0]` ve `[laughs]` dizgesi, [belge](https://x.com/a), ![g](https://x.com/g.png), "
                 '["a", "b"] dizisi, liste[1] ve [foo].\n'
                 "```python\nx = arr[0]  # [laughs]\nprint(\"[sighs]\")\n```\n\n"
                 "    girintili [laughs] kod\n\n"
                 "| a [laughs] | b |\n|---|---|\n"
                 "> [!NOT] dikkat [sighs] edin\n"
                 "[[EKRAN]]\n```json\n[\"[laughs]\"]\n```\nDüz [laughs] satır.\n[[/EKRAN]]\n"
                 "[hopeful] [nervous] Tamam. Evet [sighs]. a[laughs] b")
        y = sh.ses_etiketsiz(girdi)
        self.assertEqual(y.split("\n")[0], "Önce şuna bakın: `arr[0]` ve `[laughs]` dizgesi, [belge](https://x.com/a), "
                                           '![g](https://x.com/g.png), ["a", "b"] dizisi, liste[1] ve [foo].')
        for korunan in ("x = arr[0]  # [laughs]", 'print("[sighs]")', "    girintili [laughs] kod", "| a [laughs] | b |",
                        '["[laughs]"]'):
            self.assertIn(korunan, y)
        self.assertIn("> [!NOT] dikkat edin", y)
        self.assertIn("Düz satır.", y)
        self.assertTrue(y.endswith("Tamam. Evet. a[laughs] b"), "harfe bitişik [..] dizi indisidir: dokunulmaz")

    def test_akis_bolunmus_etiket(self):
        a, cikti = sh.Akis(), []
        for p in ["[la", "ughs] Harika, sunucu açıldı. [sh", "ort pause] Ama yedek yine gecikti.", " [sighs]"]:
            cikti += a.ekle(p)
        cikti += a.bosalt()
        ses = [s for t, s in cikti if t == "ses"]
        self.assertEqual(ses, ["[laughs] Harika, sunucu açıldı.", "[short pause] Ama yedek yine gecikti."], "sondaki yalnız etiket atılır")
        self.assertEqual([sh.hazirla(s) for s in ses], ["[laughs] Harika, sunucu açıldı.", "[short pause] Ama yedek yine gecikti."])

    def test_akis_ton_tasinir(self):
        a = sh.Akis()
        ses = [s for t, s in a.ekle(SAHIBIN_ORNEGI) + a.bosalt() if t == "ses"]
        self.assertEqual(ses[0], "[thoughtful] Sabah saat yedi...")
        self.assertTrue(ses[2].startswith('[whisper] "Günaydın.'))
        self.assertTrue(ses[3].startswith("[whisper] Gece boyunca"), "ton yeni ton etiketine dek sonraki cümleye taşınır")
        b = sh.Akis()
        ses = [s for t, s in b.ekle("[laughs] Çok iyi oldu. Sonra devam ettik. ") + b.bosalt() if t == "ses"]
        self.assertEqual(ses[1], "Sonra devam ettik.", "tepki etiketi taşınmaz")
        c = sh.Akis()
        c.ekle("[sighs] ")
        ses = [s for t, s in c.ekle("Tamam, bakıyorum. ") + c.bosalt() if t == "ses"]
        self.assertEqual(ses, ["[sighs] Tamam, bakıyorum."])

    def test_akis_uzun_cumle_etiketten_bolunmez(self):
        a = sh.Akis()
        uzun = "kelime " * 56 + "[clears throat] devam " * 3
        ses = [s for t, s in a.ekle(uzun) + a.bosalt() if t == "ses"]
        self.assertTrue(all(s.count("[") == s.count("]") for s in ses), ses)

    def test_yazi_suzgeci_akis(self):
        girdi = SAHIBIN_ORNEGI + "\nKod: `a[0]` ve `[laughs]`.\n```\n[laughs] kalır\n```\n[belge](https://x.com) [sighs] son"
        beklenen = sh.ses_etiketsiz(girdi)
        for boy in (1, 2, 3, 7, 50):
            y, cikti = sh.YaziSuzgeci(), ""
            for i in range(0, len(girdi), boy):
                cikti += y.ekle(girdi[i:i + boy])
            cikti += y.bitir()
            self.assertEqual(cikti, beklenen, "parça boyu %d" % boy)
            self.assertNotIn("[la", cikti.split("```")[0].replace("`[laughs]`", ""))

    def test_yazi_suzgeci_baglanti_bekler(self):
        y = sh.YaziSuzgeci()
        self.assertEqual(y.ekle("Bak [laughs]"), "Bak", "sondaki etiket bağlantı olabilir: beklenir")
        self.assertEqual(y.ekle("(https://x.com) ok"), " [laughs](https://x.com) ok")


# Girdi işaretleri (2026-12-13): Maestro sesli yanıtının başına girdinin işaretini ("[sesli]") yazdı; işaret konsolda göründü ve
# sese gitti. Yanıt bloğunun başındaki panel işaretleri (kapalı küme: panel.py girdi_isaretleri) yazıdan ve sesten atılır.
ISARETLER = ["[sesli]", "[Slack]", "[SENSEI]", "[SENSEI'ye]", "[Ana PC]", "[ayrıntı:konsol]", "[ayrıntı:Slack]", "[SENSEI bağlı değil]",
             "[Salon TV ekranı]"]
GIRDI_ORNEKLERI = [
    ("[sesli] Yayınladım, patron.", "Yayınladım, patron."),
    ("[sesli][SENSEI] Yayınladım.", "Yayınladım."),
    ("  \n[sesli]  [SENSEI'ye]\n\nYayınladım.", "Yayınladım."),
    ("[sesli][SENSEI][SENSEI'ye][ayrıntı:konsol] Saat on dört otuz.", "Saat on dört otuz."),
    ("[Sesli] [SENSEI’ye] Tamam.", "Tamam."),                                   # büyük harf, eğik kesme işareti
    ("[Slack] Disk yüzde kırk dolu.", "Disk yüzde kırk dolu."),
    ("[sesli] [thoughtful] Peki, bakalım.", "[thoughtful] Peki, bakalım."),     # ses etiketi kalır (sese gider, yazıdan çıkar)
    ("[sesli] [[EKRAN]]https://x.com/a[[/EKRAN]] Bağlantıyı ekrana gönderdim.", "[[EKRAN]]https://x.com/a[[/EKRAN]] Bağlantıyı ekrana gönderdim."),
    ("[sesli]", ""),
    ("[sesli]\n", ""),
    # 2026-12-13 (koordinatör kararı): işaretten hemen sonra izin listesindeki ses etiketi gelirse işaret atılır, etiket kalır
    ("[sesli][thoughtful] Peki.", "[thoughtful] Peki."),
    ("[sesli][SENSEI][excited] Oldu.", "[excited] Oldu."),
    ("[sesli][whispering, playful] Sır.", "[whispering, playful] Sır."),
]
DOKUNULMAZ = [
    "Yayınladım. Girdide [sesli] yazıyordu.",                                   # yanıtın ortası
    "[thoughtful] Sabah saat yedi...",                                         # izin listesindeki ses etiketi
    "`[sesli]` işareti girdinindir.",                                          # satır içi kod
    "```\n[sesli] kodda\n```\nTamam.",                                         # kod bloğu
    "    [sesli] girintili kod",                                               # girintili kod
    "\t[sesli] sekmeli kod",
    "[[EKRAN]]x[[/EKRAN]] Tamam.",
    "[1] numaralı kayıt hazır.",
    "[sesliydi] dedim.",
    "[ses li] ayrı.",
    "[metin](https://x.com) bağlantı.",
    "",
    "   ",
    # gözden geçirme (2026-12-13): "]"'den hemen sonra "(", ":" ya da işaret olmayan "[" gelirse işaret değildir
    "[Slack](https://slack.com/x) kanalına yazdım.",
    "[Slack]: kanal sessiz.",
    "[Ana PC](https://x.com/ana) penceresi açık.",
    "[sesli][[EKRAN]]x[[/EKRAN]] Tamam.",
    "[sesli][Slack](https://slack.com/x) zincirin sonu bağlantı.",
    "[sesli][1] numaralı kayıt.",
    "[sesli][bilinmeyen] x",
    "[sesli][short pa",                                                        # yarım ses etiketiyle biten blok: kayıp yok
]


class GirdiIsareti(unittest.TestCase):
    def test_kapali_kume(self):
        self.assertEqual(sh.isaret_kumesi(["[Ana PC]", "[thoughtful]", "[Short Pause]", "[1]", "[x]", "[ ]", "[[EKRAN]]", "sesli",
                                           "[a]b]", "[a\nb]", "[SENSEI'ye]", None]),
                         frozenset({"[ana pc]", "[sensei'ye]"}), "ses etiketi, harfsiz / tek harfli, iç içe ve köşesiz girmez")

    def test_bastaki_isaretler_atilir(self):
        for girdi, beklenen in GIRDI_ORNEKLERI:
            with self.subTest(girdi=girdi):
                self.assertEqual(sh.girdi_isaretsiz(girdi, ISARETLER), beklenen)

    def test_ortadaki_kod_ve_ses_etiketi_dokunulmaz(self):
        for girdi in DOKUNULMAZ:
            with self.subTest(girdi=girdi):
                self.assertEqual(sh.girdi_isaretsiz(girdi, ISARETLER), girdi)

    def test_ses_etiketi_bugunku_gibi(self):
        y = sh.girdi_isaretsiz("[sesli] [thoughtful] Peki. [short pause] Bakalım.", ISARETLER)
        self.assertEqual(sh.hazirla(y), "[thoughtful] Peki. [short pause] Bakalım.", "ses etiketleri sese aynen gider")
        self.assertEqual(sh.ses_etiketsiz(y), "Peki. Bakalım.", "yazıdan çıkar")
        self.assertNotIn("sesli", sh.hazirla(sh.girdi_isaretsiz("[sesli] Tamam.", ISARETLER)))
        self.assertIn("sesli", sh.hazirla("[sesli] Tamam."), "süzgeçsiz bugünkü hâl: işaret 'sesli' diye okunuyordu")

    def test_akis_bolunmus_isaret(self):
        g = sh.GirdiIsaretiSuzgeci(ISARETLER)
        self.assertEqual(g.ekle("[ses"), "", "işaretin öneki tutulur")
        self.assertEqual(g.ekle("li] Yayın"), "Yayın")
        self.assertEqual(g.ekle("ladım. [sesli] dedin."), "ladım. [sesli] dedin.", "karar verildikten sonra metin olduğu gibi akar")
        self.assertEqual(g.bitir(), "")
        g = sh.GirdiIsaretiSuzgeci(ISARETLER)
        self.assertEqual(g.ekle("[1"), "[1", "işaret öneki olmayan köşeli metin beklemez")
        g = sh.GirdiIsaretiSuzgeci(ISARETLER)
        self.assertEqual(g.ekle("[thou"), "[thou", "ses etiketinin öneki bu süzgeçte beklemez")

    def test_akis_kapanistan_sonraki_karakter_beklenir(self):
        g = sh.GirdiIsaretiSuzgeci(ISARETLER)
        self.assertEqual(g.ekle("[ses"), "")
        self.assertEqual(g.ekle("li]"), "", "']' tamponun sonunda: karar için bir karakter daha beklenir")
        self.assertEqual(g.ekle("(https://x.com) bağlantı."), "[sesli](https://x.com) bağlantı.", "ardından '(' : işaret değil")
        g = sh.GirdiIsaretiSuzgeci(ISARETLER)
        self.assertEqual(g.ekle("[Slack]"), "")
        self.assertEqual(g.ekle(": sessiz"), "[Slack]: sessiz")
        g = sh.GirdiIsaretiSuzgeci(ISARETLER)
        self.assertEqual(g.ekle("[sesli]"), "")
        self.assertEqual(g.ekle("[SEN"), "", "ardından '[': sonraki işaret beklenir")
        self.assertEqual(g.ekle("SEI]"), "")
        self.assertEqual(g.ekle(" Tamam."), "Tamam.", "art arda iki geçerli işaret: ikisi de atılır")
        g = sh.GirdiIsaretiSuzgeci(ISARETLER)
        self.assertEqual(g.ekle("[sesli]"), "")
        self.assertEqual(g.bitir(), "", "tur / blok sonunda ']' son karakterse işarettir")

    def test_isaretten_sonra_ses_etiketi(self):
        """2026-12-13 (koordinatör kararı): "[sesli][thoughtful] Peki." en olası biçimlerden biri; işaret atılır, ses etiketi kalır."""
        g = sh.GirdiIsaretiSuzgeci(ISARETLER)
        self.assertEqual(g.ekle("[sesli]["), "")
        self.assertEqual(g.ekle("short pa"), "", "ses etiketi tamamlanana dek beklenir")
        self.assertEqual(g.ekle("use] Tamam."), "[short pause] Tamam.")
        g = sh.GirdiIsaretiSuzgeci(ISARETLER)
        self.assertEqual(g.ekle("[sesli][bil"), "[sesli][bil", "ses etiketi olamayacağı belli: işaret değil, olduğu gibi akar")
        g = sh.GirdiIsaretiSuzgeci(ISARETLER)
        self.assertEqual(g.ekle("[sesli][short pa"), "")
        self.assertEqual(g.bitir(), "[sesli][short pa", "blok sonunda yarım kalırsa kayıp yok")
        for girdi, yazi, ses in (("[sesli][thoughtful] Peki.", "Peki.", "[thoughtful] Peki."),
                                 ("[sesli][SENSEI][excited] Oldu.", "Oldu.", "[excited] Oldu.")):
            for boy in (1, 3, 50):
                g, a, y, sesler, yazilan = sh.GirdiIsaretiSuzgeci(ISARETLER), sh.Akis(), sh.YaziSuzgeci(), [], ""
                for i in range(0, len(girdi), boy):
                    p = g.ekle(girdi[i:i + boy])
                    sesler += [s for t, s in a.ekle(p) if t == "ses"]
                    yazilan += y.ekle(p)
                p = g.bitir()
                sesler += [s for t, s in a.ekle(p) + a.bosalt() if t == "ses"]
                yazilan += y.ekle(p) + y.bitir()
                with self.subTest(girdi=girdi, boy=boy):
                    self.assertEqual(yazilan, yazi, "yazıda işaret de ses etiketi de yok")
                    self.assertEqual([sh.hazirla(s) for s in sesler], [ses], "ses yolunda etiket var, işaret yok")

    def test_akis_her_bolunmede_saf_islevle_ayni(self):
        for girdi in [g for g, _ in GIRDI_ORNEKLERI] + DOKUNULMAZ + ["[ses", "  [S", "[sesli] [", "[Salon TV ek"]:
            beklenen = sh.girdi_isaretsiz(girdi, ISARETLER)
            for boy in (1, 2, 3, 5, 50):
                with self.subTest(girdi=girdi, boy=boy):
                    g, cikti = sh.GirdiIsaretiSuzgeci(ISARETLER), ""
                    for i in range(0, len(girdi), boy):
                        cikti += g.ekle(girdi[i:i + boy])
                    self.assertEqual(cikti + g.bitir(), beklenen)

    def test_akis_yeni_blok(self):
        g, cikti = sh.GirdiIsaretiSuzgeci(ISARETLER), ""
        cikti += g.ekle("Bakıyorum. ")
        g.yeni_blok()                                                          # araç çağrısından sonraki metin bloğu
        cikti += g.ekle("[sesli] ")
        cikti += g.ekle("Yayınladım.")
        self.assertEqual(cikti + g.bitir(), "Bakıyorum. Yayınladım.")
        g = sh.GirdiIsaretiSuzgeci(ISARETLER)
        self.assertEqual(g.ekle("[ses"), "")
        g.yeni_blok()                                                          # blok yarım önekle bitti: kalanı kaybolmaz
        self.assertEqual(g.ekle("Tamam."), "[sesTamam.")
        self.assertEqual(g.sil("[SENSEI] Tamam."), "Tamam.")

    def test_akis_ses_ve_yazi_yolu(self):
        girdi = "[sesli][SENSEI] [thoughtful] Yayınladım, patron. Girdide [sesli] vardı. `[sesli]` kodda."
        for boy in (1, 4, 9):
            g, a, y, ses, yazi = sh.GirdiIsaretiSuzgeci(ISARETLER), sh.Akis(), sh.YaziSuzgeci(), [], ""
            for i in range(0, len(girdi), boy):
                p = g.ekle(girdi[i:i + boy])
                ses += [s for t, s in a.ekle(p) if t == "ses"]
                yazi += y.ekle(p)
            p = g.bitir()
            ses += [s for t, s in a.ekle(p) + a.bosalt() if t == "ses"]
            yazi += y.ekle(p) + y.bitir()
            with self.subTest(boy=boy):
                self.assertEqual(yazi, "Yayınladım, patron. Girdide [sesli] vardı. `[sesli]` kodda.")
                self.assertEqual(ses[0], "[thoughtful] Yayınladım, patron.", "ses etiketi kalır, girdi işareti sese gitmez")
                self.assertFalse(sh.hazirla(ses[0]).startswith("sesli"))


if __name__ == "__main__":
    unittest.main()
