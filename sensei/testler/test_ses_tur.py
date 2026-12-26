"""Konuşma turu yorumlayıcısı (sensei/ses/tur.py): ağ, ses ve ekran gerekmez.

Çalıştırma (depo kökünde): python3 -m unittest discover -s testler -v
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sensei.ses.tur import TurIzleyici, kart_konusu  # noqa: E402

AJAN = "aj_0123456789ab"


def tur(*eylemler):
    return [e[0] for e in eylemler]


class TurSinama(unittest.TestCase):
    def setUp(self):
        self.iz = TurIzleyici(AJAN, "  Saat   kaç? ")

    def isle(self, *olaylar):
        e = []
        for o in olaylar:
            e += self.iz.isle(o)
        return e

    def yanki(self):
        return {"t": "kullanici", "metin": "Saat kaç?", "sesli": True, "masa": AJAN}

    def test_olagan_tur(self):
        e = self.isle({"t": "gecmis", "olaylar": [], "mesgul": False}, self.yanki(), {"t": "dusunuyor"},
                      {"t": "delta", "metin": "Saat "}, {"t": "delta", "metin": "on iki."},
                      {"t": "ses", "sira": 0, "veri": b"mp3"}, {"t": "bitti", "hata": False})
        self.assertEqual(tur(*e), ["tur_basladi", "dusunuyor", "yanit", "yanit", "ses", "tur_bitti"])
        self.assertEqual(e[3], ("yanit", "Saat on iki."))
        self.assertTrue(self.iz.bitti)
        self.assertFalse(self.iz.acik_tur)
        self.assertEqual(self.iz.tum_yanit, "Saat on iki.")
        self.assertIs(self.iz.panel_mesgul, False)

    def test_yankidan_onceki_baska_tur_yok_sayilir(self):
        e = self.isle({"t": "kullanici", "metin": "konsoldan bir soru", "sesli": False},
                      {"t": "delta", "metin": "eski yanıt"}, {"t": "ses", "sira": 3, "veri": b"x"},
                      {"t": "bitti"}, self.yanki(), {"t": "delta", "metin": "yeni"})
        self.assertEqual(tur(*e), ["tur_basladi", "yanit"])
        self.assertEqual(self.iz.tum_yanit, "yeni")
        self.assertEqual(self.iz.yok_sayilan, 4)

    def test_yanki_eslesmesi_tam(self):
        for o in ({"t": "kullanici", "metin": "Saat kaç?"},                       # masa alanı yok (konsol)
                  {"t": "kullanici", "metin": "Saat kaç?", "masa": "aj_ffffffffffff"},
                  {"t": "kullanici", "metin": "Saat kaç", "masa": AJAN}):
            self.assertEqual(self.iz.isle(o), [])
        self.assertFalse(self.iz.bizim)
        self.assertEqual(tur(*self.iz.isle({"t": "kullanici", "metin": "Saat\tkaç? ", "masa": AJAN})), ["tur_basladi"])

    def test_masaya_ozel_ses_yankidan_once_de_calinir(self):
        e = self.isle({"t": "ses", "sira": -1, "masa": "kart", "id": "k1", "veri": b"x"})
        self.assertEqual(tur(*e), ["ses"])

    def test_bos_ses_yok_sayilir(self):
        self.isle(self.yanki())
        self.assertEqual(self.isle({"t": "ses", "sira": 0, "veri": b""}, {"t": "ses", "sira": 1}), [])

    def test_onay_karti_yalniz_bildirilir(self):
        kart = {"t": "onay", "id": "k1", "arac": "Bash", "komut": "systemctl restart x", "aciklama": "x'i yeniden başlat",
                "ozet": "a" * 64, "masa": {"tur": "siradan", "el": True, "ses": True}}
        e = self.isle(self.yanki(), kart, dict(kart), {"t": "onay_sonuc", "id": "k1", "karar": "izin", "kaynak": "konsol"})
        self.assertEqual(tur(*e), ["tur_basladi", "onay", "onay_kapandi"])
        self.assertEqual(e[1], ("onay", "k1", "Bash: x'i yeniden başlat"))
        self.assertEqual(e[2], ("onay_kapandi", "k1", "izin"))
        self.assertEqual(self.iz.kartlar, {})

    def test_oto_onay_karti_gosterilmez(self):
        self.assertEqual(self.isle({"t": "onay", "id": "k2", "arac": "Read", "oto": True}), [])

    def test_bilinmeyen_kartin_sonucu(self):
        self.assertEqual(self.isle({"t": "onay_sonuc", "id": "yok", "karar": "ret"}), [])

    def test_posta_karti(self):
        p = {"t": "masa_posta", "id": "posta:t_0123456789", "tid": "t_0123456789", "durum": "bekliyor",
             "kime": ["a@ornek.com"], "konu": "Teklif", "ozet": "b" * 64}
        e = self.isle(p, dict(p, durum="gonderiliyor"), dict(p, durum="gonderildi"))
        self.assertEqual(tur(*e), ["onay", "onay_kapandi"])
        self.assertEqual(e[0][2], "Posta → a@ornek.com · Teklif")

    def test_hata_yankidan_once_reddedilme(self):
        e = self.isle({"t": "hata", "metin": "kuyruk dolu, önceki iş bitsin"})
        self.assertEqual(e, [("reddedildi", "kuyruk dolu, önceki iş bitsin")])

    def test_hata_tur_sirasinda_olumcul_degil(self):
        e = self.isle(self.yanki(), {"t": "hata", "metin": "seslendirme HTTP 401"}, {"t": "bitti", "hata": False})
        self.assertEqual(tur(*e), ["tur_basladi", "panel_hatasi", "tur_bitti"])
        self.assertEqual(self.iz.panel_hatalari, ["seslendirme HTTP 401"])

    def test_hatali_bitti(self):
        e = self.isle(self.yanki(), {"t": "bitti", "hata": True})
        self.assertEqual(e[-1], ("tur_bitti", True))
        self.assertTrue(self.iz.hatali)

    def test_kendiliginden_tur(self):
        self.isle(self.yanki(), {"t": "bitti"})
        e = self.isle({"t": "kendiliginden"}, {"t": "delta", "metin": "arka plan bitti"}, {"t": "bitti"})
        self.assertEqual(tur(*e), ["dusunuyor", "yanit", "tur_bitti"])
        self.assertEqual(e[1], ("yanit", "arka plan bitti"))

    def test_bizden_once_kendiliginden_yok_sayilir(self):
        self.assertEqual(self.isle({"t": "kendiliginden"}, {"t": "delta", "metin": "x"}), [])

    def test_bitti_sonrasi_konsol_turu_yok_sayilir(self):
        self.isle(self.yanki(), {"t": "bitti"})
        e = self.isle({"t": "kullanici", "metin": "konsoldan", "sesli": True}, {"t": "delta", "metin": "y"},
                      {"t": "ses", "sira": 0, "veri": b"x"}, {"t": "bitti"})
        self.assertEqual(e, [])

    def test_yeniden_baglanti_tur_bitmis(self):
        self.isle(self.yanki(), {"t": "delta", "metin": "a"})
        self.iz.yeniden_baglandi()
        e = self.isle({"t": "gecmis", "olaylar": [], "mesgul": False})
        self.assertEqual(e, [("tur_bitti", False)])

    def test_yeniden_baglanti_tur_suruyor(self):
        self.isle(self.yanki())
        self.iz.yeniden_baglandi()
        self.assertEqual(self.isle({"t": "gecmis", "olaylar": [], "mesgul": True}), [])
        self.assertEqual(tur(*self.isle({"t": "bitti"})), ["tur_bitti"])

    def test_yanit_sinirli(self):
        self.isle(self.yanki())
        e = self.isle({"t": "delta", "metin": "x" * 5000})
        self.assertEqual(len(e[0][1]), 600)

    def test_bilgi_olaylari(self):
        e = self.isle({"t": "masa_durum", "ad": "SENSEI"}, {"t": "oto", "acik": False}, {"t": "sistem", "metin": "oturum açıldı"},
                      {"t": "sifirlandi"}, {"t": "masa_karsilama", "metin": ""})
        self.assertEqual(e, [])

    def test_masa_sira(self):
        # panel.masa_ileti: söz sıraya girince yalnız bu bağlantıya {"t": "masa_sira", "n": önündeki iş}
        self.assertEqual(self.isle({"t": "masa_sira", "n": 2}), [("sirada", 2)])
        self.assertEqual(self.iz.sira, 2)
        for bozuk in ({"t": "masa_sira"}, {"t": "masa_sira", "n": 0}, {"t": "masa_sira", "n": "3"},
                      {"t": "masa_sira", "n": True}, {"t": "masa_sira", "n": -1}):
            self.assertEqual(self.isle(bozuk), [], bozuk)
        self.isle(self.yanki())
        self.assertEqual(self.isle({"t": "masa_sira", "n": 1}), [])       # tur başladıysa anlamsız

    def test_masa_soylendi(self):
        e = self.isle({"t": "masa_soylendi", "kod": "onay_telefonda", "metin": "  Onayı telefonunuza   gönderdim. "})
        self.assertEqual(e, [("soylendi", "onay_telefonda", "Onayı telefonunuza gönderdim.")])
        self.assertEqual(self.isle({"t": "masa_soylendi", "kod": "veda", "metin": ""}), [])
        self.assertEqual(self.isle({"t": "masa_soylenemedi", "kod": "veda"}), [])
        # sesi masaya özel (masa="soyle") gelir: yankıdan önce de çalınır
        self.assertEqual(tur(*self.isle({"t": "ses", "sira": -1, "masa": "soyle", "kod": "veda", "veri": b"m"})), ["ses"])


class KartKonusu(unittest.TestCase):
    def test_arac_ve_komut(self):
        self.assertEqual(kart_konusu({"t": "onay", "arac": "Bash", "komut": "ls -l"}), "Bash: ls -l")
        self.assertEqual(kart_konusu({"t": "onay"}), "iş")

    def test_uzun_kirpilir(self):
        k = kart_konusu({"t": "onay", "arac": "Bash", "komut": "x " * 200})
        self.assertLessEqual(len(k), 120)
        self.assertTrue(k.endswith("…"))

    def test_izin_kartindaki_posta(self):
        k = kart_konusu({"t": "onay", "arac": "mail", "posta": {"kime": ["a@b.c", "d@e.f", "g@h.i"], "konu": "Rapor"}})
        self.assertEqual(k, "Posta → a@b.c, d@e.f … · Rapor")


if __name__ == "__main__":
    unittest.main()
