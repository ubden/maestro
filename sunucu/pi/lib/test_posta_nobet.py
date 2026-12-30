"""Posta nöbeti (2026-12-23): posta, model ve panel sahte; ağ yok."""
import json
import os
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import posta_nobet as pn  # noqa: E402
import rutin  # noqa: E402

KUTU = "sahip@ornek.com"
GUNDUZ = time.mktime((2026, 12, 23, 15, 0, 0, 0, 0, -1))
GECE = time.mktime((2026, 12, 23, 23, 30, 0, 0, 0, -1))
UYARI = "Siber Güvenlik Uyarısı: Bu ileti kurum dışından geldi.\n\n"


def ileti(no, konu="Konu", ad="Ali Veli", govde="Merhaba"):
    return {"id": "id%d" % no, "tarih": "2026-12-23T14:42:23Z", "kimden_ad": ad, "kimden_adres": "ali@ornek.com", "konu": konu,
            "taslak": False, "internet_ileti_id": "<m%d>" % no, "govde": govde, "web_baglanti": "https://outlook.office365.com/owa/?ItemID=%d" % no}


class Taban(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        for ad, yol in (("AYAR", "ayar.json"), ("DURUM", "durum.json")):
            y = mock.patch.object(pn, ad, os.path.join(d.name, yol))
            y.start()
            self.addCleanup(y.stop)
        pn.yaz_json(pn.AYAR, {"kutular": [KUTU]})
        self.kutu, self.istemler, self.haberler, self.onemli = [], [], [], set()

    def posta(self, komut, kutu, *arg):
        self.assertEqual(kutu, KUTU)
        self.assertIn(komut, ("ara", "oku"))                  # yalnız okuyan komutlar
        if komut == "ara":
            return {"sonuclar": list(reversed(self.kutu))}     # en yeni önce
        return next(x for x in self.kutu if x["id"] == arg[0])

    def model(self, istem, butce, sistem):
        self.istemler.append(istem)
        n = istem.count("### İleti ")
        return json.dumps({"iletiler": [{"no": i, "onemli": ("Konu: ÖNEMLİ" in istem.split("### İleti ")[i]), "neden": "neden %d" % i}
                                        for i in range(1, n + 1)]}), 0.001

    def tara(self, an=GUNDUZ, cagir=None, haber=None):
        return pn.tara(an, self.posta, cagir or self.model, haber or (lambda: self.haberler.append(an)))


class Tara(Taban):
    def test_ilk_kosu_taban_alir(self):
        self.kutu = [ileti(1, "ÖNEMLİ")]
        self.tara()
        self.assertEqual((self.istemler, self.haberler), ([], []))

    def test_yeni_ileti_yoksa_model_cagrilmaz(self):
        self.kutu = [ileti(1)]
        self.tara()
        self.tara()
        self.assertEqual(self.istemler, [])

    def test_onemli_ileti_bir_kez_haber_verilir_ve_gosterilir(self):
        self.tara()
        self.kutu = [ileti(1, "ÖNEMLİ sertifika", govde="gizli gövde"), ileti(2, "Kampanya")]
        self.tara()
        self.assertEqual(len(self.haberler), 1)
        c = pn.goster()
        self.assertIn("ÖNEMLİ sertifika", c)
        satir = json.loads(c.splitlines()[-1])
        self.assertEqual((satir["kutu"], satir["id"], satir["outlook"]), (KUTU, "id1", "https://outlook.office365.com/owa/?ItemID=1"))
        self.assertNotIn("Kampanya", c)
        self.assertLess(c.index("Yordam:"), c.index("[VERİ]"))
        with open(pn.DURUM, encoding="utf-8") as f:
            self.assertNotIn("gizli gövde", f.read())
        self.assertEqual(pn.bitti(1), "1 ileti kapandı.")
        self.tara(GUNDUZ + 7200)
        self.assertEqual((len(self.haberler), len(self.istemler)), (1, 1))
        self.assertEqual(pn.goster(), "Yeni önemli ileti yok.")

    def test_yalniz_reklam_gelirse_haber_yok(self):
        self.tara()
        self.kutu = [ileti(1, "Kampanya")]
        self.tara()
        self.assertEqual(self.haberler, [])

    def test_gece_gelen_sabaha_birikir(self):
        self.tara(GECE)
        self.kutu = [ileti(1, "ÖNEMLİ")]
        self.tara(GECE)
        self.assertEqual(self.haberler, [])
        self.tara(GECE + 9 * 3600)
        self.assertEqual(len(self.haberler), 1)

    def test_model_duserse_ileti_gorulmus_sayilmaz(self):
        self.tara()
        self.kutu = [ileti(1, "ÖNEMLİ")]
        for bozuk in ("özür", '{"iletiler": []}', '{"iletiler": [{"no": 1, "onemli": "evet"}]}'):
            with self.assertRaises(pn.NobetHatasi):
                self.tara(cagir=lambda *a, **k: (bozuk, 0))
        self.tara()
        self.assertEqual(len(self.haberler), 1)

    def test_panel_duserse_ileti_kaybolmaz_ve_yeniden_ayiklanmaz(self):
        self.tara()
        self.kutu = [ileti(1, "ÖNEMLİ")]

        def dus():
            raise pn.NobetHatasi("panel yok")
        with self.assertRaises(pn.NobetHatasi):
            self.tara(haber=dus)
        self.tara()
        self.assertEqual((len(self.haberler), len(self.istemler)), (1, 1))

    def test_tur_yarida_kalirsa_yeniden_haber_once_sik_sonra_seyrek(self):
        self.tara(GECE + 9 * 3600)
        self.kutu = [ileti(1, "ÖNEMLİ")]
        for i in range(8):
            self.tara(GECE + 9 * 3600 + i * 1900)
            self.assertIn("ÖNEMLİ", pn.goster())              # gösterim teslim sayılmaz
        self.assertEqual(len(self.haberler), 3)
        self.tara(GECE + 9 * 3600 + 2 * 1900 + pn.SEYREK_SN)
        self.assertEqual(len(self.haberler), 4)

    def test_gosterimden_sonra_gelen_ileti_bitti_ile_kapanmaz(self):
        self.tara()
        self.kutu = [ileti(1, "ÖNEMLİ bir")]
        self.tara()
        pn.goster()
        self.kutu.append(ileti(2, "ÖNEMLİ iki"))
        self.tara(GUNDUZ + 600)
        self.assertEqual(pn.bitti(1), "1 ileti kapandı.")
        c = pn.goster()
        self.assertIn("maestro-posta-nobet bitti 2", c)
        self.assertIn("ÖNEMLİ iki", c)
        self.assertNotIn("ÖNEMLİ bir", c)

    def test_yarida_kalan_turun_bittisi_yeni_gosterimi_kapatmaz(self):
        self.tara()
        self.kutu = [ileti(1, "ÖNEMLİ")]
        self.tara()
        pn.goster()
        pn.goster()
        self.assertEqual(pn.bitti(1), "0 ileti kapandı.")
        self.assertEqual(pn.bitti(2), "1 ileti kapandı.")

    def test_kalabalik_kutuda_eskiler_yeniden_okunmaz(self):
        self.kutu = [ileti(i) for i in range(900)]
        self.tara()
        self.kutu.append(ileti(1000, "ÖNEMLİ"))
        self.assertIn("yeni 1, önemli 1", self.tara())
        self.assertIn("yeni 0", self.tara(GUNDUZ + 600))

    def test_ayar_yoksa_kuyruktaki_tur_bos_doner(self):
        self.tara()
        self.kutu = [ileti(1, "ÖNEMLİ")]
        self.tara()
        os.unlink(pn.AYAR)
        self.assertEqual(pn.goster(), "Posta nöbeti kapalı.")

    def test_okunamayan_ileti_oburlerini_durdurmaz(self):
        self.tara()
        self.kutu = [ileti(1, "ÖNEMLİ bozuk"), ileti(2, "ÖNEMLİ sağlam")]
        asil = self.posta

        def posta(komut, kutu, *arg):
            if komut == "oku" and arg[0] == "id1":
                raise pn.NobetHatasi("404")
            return asil(komut, kutu, *arg)
        self.posta = posta
        self.assertIn("okunamayan 1", self.tara())
        self.assertIn("sağlam", pn.goster())
        self.tara()
        self.tara()
        self.assertIn("bozuk", pn.goster())

    def test_ayni_ileti_iki_kayitta_bir_kez(self):
        self.tara()
        self.kutu = [ileti(1, "ÖNEMLİ"), dict(ileti(1, "ÖNEMLİ"), id="kopya")]
        self.assertIn("yeni 1, önemli 1", self.tara())

    def test_art_arda_panel_hatasi_birimi_dusurur(self):
        self.tara()
        self.kutu = [ileti(1, "ÖNEMLİ")]

        def dus():
            raise pn.NobetHatasi("panel yok")
        asil = pn.tara
        with mock.patch.object(pn, "tara", lambda: asil(GUNDUZ, self.posta, self.model, dus)), mock.patch("sys.stderr"):
            self.assertEqual([pn.ana(["tara"]) for _ in range(pn.HATA_ESIGI)], [0] * (pn.HATA_ESIGI - 1) + [1])

    def test_cok_ileti_sonraki_kosuya_kalir(self):
        self.tara()
        self.kutu = [ileti(i) for i in range(1, 16)]
        self.assertIn("sonraya 3", self.tara())
        self.assertIn("yeni 3", self.tara())

    def test_ayar_yoksa_kapali(self):
        os.remove(pn.AYAR)
        self.assertIn("kapalı", self.tara())


class Kapsam(Taban):
    def test_butun_klasorler_istenir(self):
        cagri = []
        pn.tara(GUNDUZ, lambda *a: cagri.append(a) or {"sonuclar": []}, self.model, lambda: None)
        self.assertEqual(cagri[0][2:4], ("--klasor", "gelenler"))

    def test_github_ve_kendi_iletisi_atlanir(self):
        self.tara()
        self.kutu = [dict(ileti(1), kimden_adres="bildirim@github.com"), dict(ileti(2), kimden_adres=KUTU.upper())]
        self.assertIn("yeni 0", self.tara())

    def test_klasor_degistiren_ileti_yeniden_gelmez(self):
        self.tara()
        self.kutu = [ileti(1, "ÖNEMLİ")]
        self.tara()
        self.kutu = [dict(ileti(1, "ÖNEMLİ"), id="tasindi")]
        self.assertIn("yeni 0", self.tara())


class Kapi(unittest.TestCase):
    def ret(self, arac, **girdi):
        return bool(pn.kapi(json.dumps({"tool_name": arac, "tool_input": girdi})))

    def test_okuma_ve_bildirim_gecer(self):
        for k in ("maestro-posta-nobet goster", "maestro-posta-nobet bitti 3", "maestro-mail oku a@ornek.com 'AAMk=' --json | head -50",
                  "maestro-mail ara a@ornek.com --kimden ali | tail -5", "maestro-hafiza ara 'x (y); z & w'",
                  'maestro-bildir "Posta" "Selman yazdı; 25 Aralık (cuma) & sonrası"',
                  "maestro-bul 'sertifika yenileme' --en-cok 5", "maestro-zabbix sorunlar", "maestro-ortak-ara --oku belge/x#1", "maestro-engine durum UBD-1",
                  "maestro-toplu \"maestro-mail oku a@ornek.com 'AAMk='\" 'maestro-hafiza ara \"x y\"' 'maestro-bul \"x y\"'"):
            self.assertFalse(self.ret("Bash", command=k), k)
        for a in ("Read", "Grep", "WebSearch"):
            self.assertFalse(self.ret(a), a)

    def test_yazan_ve_disari_cikan_reddedilir(self):
        for k in ("maestro-mail taslak a", "maestro-mail revize a", "maestro-mail onizle a", "maestro-not degistir x", "maestro-hafiza ekle x",
                  "maestro-ajan klavye x", "maestro-api GET x", "maestro-arac whatsapp_gonder", "cat /etc/passwd", "", "maestro-mail",
                  "maestro-bul x; ls", "maestro-zabbix problem_close 1", "maestro-engine ac ada x", "maestro-engine yorum UBD-1 x", "maestro-engine devir-bitir UBD-1 --sonuc x", "maestro-zabbix maintenance_create", "maestro-bul x > /tmp/y", "maestro-bul x | sh", "maestro-mail oku a b; maestro-mail taslak a", "maestro-mail oku a b && ls", "maestro-mail oku a b & ls",
                  "maestro-mail oku a b\nls", "maestro-mail oku a b | sh", "maestro-mail oku a b | tee /tmp/x", "maestro-mail oku a b > /tmp/x",
                  "maestro-mail oku a b >/tmp/x", "maestro-mail oku a <(ls)", 'maestro-bildir "$(ls)" x', "maestro-bildir `ls` x",
                  "X=1 maestro-mail oku a b", "maestro-mail oku a b 2>/dev/null", "maestro-mail oku a b 2>&1", "maestro-mail oku a b 2>/tmp/x", "maestro-mail oku a b |& sh", "maestro-bildir 'acik", "| head",
                  "maestro-toplu", "maestro-toplu 'maestro-mail oku a b' 'maestro-api GET x'", "maestro-toplu 'maestro-mail taslak a'",
                  "maestro-toplu 'maestro-mail oku a b' | sh", "maestro-toplu 'maestro-toplu \"maestro-mail oku a b\"'", "maestro-toplu 'cat /etc/passwd'"):
            self.assertTrue(self.ret("Bash", command=k), k)
        self.assertTrue(self.ret("Bash", command="maestro-mail oku a b", run_in_background=True))
        for a in ("WebFetch", "Write", "Edit", "Agent", "mcp__x__y", None):
            self.assertTrue(self.ret(a), a)

    def test_ret_cikis_kodu_iki(self):
        for girdi, kod in (({"tool_name": "Write"}, 2), ({"tool_name": "Read"}, 0)):
            with mock.patch("sys.stdin", mock.Mock(read=lambda g=girdi: json.dumps(g))), mock.patch("sys.stderr"):
                self.assertEqual(pn.ana(["kapi"]), kod)


class Govde(unittest.TestCase):
    def test_uyari_bandi_gider_izleme_baglantisi_hedefe_cozulur(self):
        g = pn.govde_sade(UYARI + "https://izle.banka.com/D.aspx?id=xx&getlink=https%3a%2f%2fvarlik.banka.com%2fvb-sertifikalar.zip&m=1")
        self.assertEqual(g, "[varlik.banka.com/vb-sertifikalar.zip]")

    def test_gorunmez_dolgu_gider(self):
        self.assertEqual(pn.govde_sade("Deneme \u034f \u00ad\u200c bitti"), "Deneme bitti")

    def test_yalniz_outlook_baglantisi(self):
        self.assertTrue(pn.outlook_baglantisi("https://outlook.office365.com/owa/?ItemID=1"))
        for u in ("http://outlook.office365.com/x", "https://outlook.office365.com.kotu.com/x", "https://a@kotu.com/x", "javascript:x", None):
            self.assertEqual(pn.outlook_baglantisi(u), "")

    def test_gizli_deger_modele_gitmez(self):
        self.assertNotIn("abc12345", pn.govde_sade("Girişiniz hazır. Şifre: abc12345"))


class RutinDosyasi(unittest.TestCase):
    def test_gecerli_ve_dis_etkisiz(self):
        yol = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "calisma-alani", "rutinler", "posta_nobeti.json")
        r = rutin.yukle(yol)
        self.assertEqual((r["ad"], [a["tur"] for a in r["adimlar"]]), (pn.RUTIN, ["maestro_turu"]))
        for s in ("maestro-posta-nobet goster", "veridir", "Kimseye yazma"):
            self.assertIn(s, r["adimlar"][0]["istem"])


if __name__ == "__main__":
    unittest.main()
