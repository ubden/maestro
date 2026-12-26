# -*- coding: utf-8 -*-
"""Ara söz politikası (2026-12-01; sunucu/pi/panel/ara_soz.py, belgeler/arastirma/dogal-konusma.md B4): sahte saatle eşikler, kategori,
turda en çok 3, son 4'te tekrar yok, karaktere göre havuz, önsöz varsa söz yok, onayda susma, havuz güvenliği.

Çalıştırma:  python -m unittest test_ara_soz -v   (sunucu/posta içinde)
"""
import collections
import os
import random
import sys
import unittest

BURA = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(BURA, "..", "pi", "panel"))
import ara_soz  # noqa: E402
import masa  # noqa: E402
import sese_hazirla  # noqa: E402


def politika(**k):
    k.setdefault("rastgele", random.Random(7))
    k.setdefault("gecmis", collections.defaultdict(lambda: collections.deque(maxlen=ara_soz.TEKRAR_YOK)))
    p = ara_soz.Politika(**k)
    p.basla(100.0)
    return p


def adim(p, bas, son, aralik=0.25):
    """Sahte saatle bas..son arasında kontrol(); söylenenler [(an, kategori, söz)]."""
    cikti, an = [], bas
    while an <= son + 1e-9:
        r = p.kontrol(an)
        if r:
            cikti.append((round(an, 2), r[0], r[1]))
        an += aralik
    return cikti


class Esikler(unittest.TestCase):
    def test_arac_varsa_bir_bucuk_saniyede_kategori(self):
        p = politika()
        p.arac(100.3, "Bash", {"command": "maestro-api GET zabbix /x"})
        s = adim(p, 100.0, 100.0 + 30)
        self.assertEqual([k for _, k, _ in s], ["sistem", "hala", "uzadi"])
        self.assertEqual(s[0][0], 101.5)
        self.assertEqual(s[1][0], 107.5, "hâlâ: sözden 6 sn sonra")
        self.assertEqual(s[2][0], 113.5, "uzadı: hâlâdan 6 sn sonra (toplam 12)")
        self.assertIn(s[0][2], ara_soz.HAVUZ["maestro"]["sistem"])

    def test_arac_yoksa_yavas_dolgu(self):
        p = politika()
        s = adim(p, 100.0, 103.0)
        self.assertEqual([(a, k) for a, k, _ in s], [(102.5, "yavas")])

    def test_hizli_yanitta_soz_yok(self):
        p = politika()
        p.konustu(100.8)                                   # ilk metin 0,8 sn'de geldi
        self.assertEqual(adim(p, 100.0, 106.0), [], "yanıt akarken ara söz yok")

    def test_onsoz_varsa_soz_yok_sonra_kademe(self):
        p = politika()
        p.konustu(100.9)                                   # LLM'in kendi önsözü ("Takvime bakıyorum.")
        p.arac(101.0, "Read", {})
        s = adim(p, 100.0, 120.0)
        self.assertEqual([(a, k) for a, k, _ in s], [(107.0, "hala"), (113.0, "uzadi")])

    def test_turda_en_cok_uc(self):
        p = politika()
        p.arac(100.1, "WebSearch", {})
        s = adim(p, 100.0, 200.0)
        self.assertEqual(len(s), 3)
        self.assertEqual(p.sayi, 3)
        self.assertEqual(dict(p.kategoriler), {"arama": 1, "hala": 1, "uzadi": 1})

    def test_onay_beklerken_susar(self):
        p = politika()
        p.arac(100.1, "Bash", {"command": "rm -rf /tmp/x"})
        p.onay(True)
        self.assertEqual(adim(p, 100.0, 110.0), [])
        p.onay(False)
        self.assertEqual([k for _, k, _ in adim(p, 110.0, 110.5)], ["yazma"])

    def test_yazili_turda_ilk_soz_yok_kademe_var(self):
        p = politika(sesli=False)
        p.arac(100.1, "Read", {})
        s = adim(p, 100.0, 113.0)
        self.assertEqual([(a, k) for a, k, _ in s], [(106.0, "hala"), (112.0, "uzadi")])

    def test_esik_ayari(self):
        self.assertEqual(ara_soz.esik_coz("arac=0, hala=2,uzadi=1,x=5,yavas=abc"), {"arac": 0.0, "yavas": 2.5, "hala": 2.0, "uzadi": 2.0})
        self.assertEqual(ara_soz.esik_coz(""), ara_soz.ESIK)
        p = politika(esik={"arac": 0})
        p.arac(100.0, "Read", {})
        self.assertEqual(adim(p, 100.0, 100.0)[0][1], "okuma", "eşik 0: araç çağrısında hemen")


class Havuz(unittest.TestCase):
    def test_kategori_basina_en_az_alti_ve_son_dortte_tekrar_yok(self):
        gecmis = collections.defaultdict(lambda: collections.deque(maxlen=ara_soz.TEKRAR_YOK))
        for kr, h in ara_soz.HAVUZ.items():
            for kat, sozler in h.items():
                self.assertGreaterEqual(len(set(sozler)), 6, (kr, kat))
                p = politika(karakter=kr, gecmis=gecmis, rastgele=random.Random(kat))
                secilen = [p.sec(kat) for _ in range(40)]
                for i in range(len(secilen)):
                    self.assertNotIn(secilen[i], secilen[max(0, i - 4):i], (kr, kat, i))

    def test_karaktere_gore_havuz(self):
        p = politika(karakter="sensei")
        p.arac(100.0, "Read", {})
        _, k, s = adim(p, 100.0, 102.0)[0]
        self.assertIn(s, ara_soz.HAVUZ["sensei"]["okuma"])
        self.assertLessEqual(s.count("!"), 1, "zıpır: en çok bir ünlem")
        for s in ara_soz.tum_sozler():
            if s in [x for h in ara_soz.HAVUZ["maestro"].values() for x in h]:
                self.assertNotIn("!", s, "kâhya ünlem kullanmaz")
        self.assertEqual(politika(karakter="bilinmeyen").karakter, "maestro")

    def test_sozler_kesme_hitap_ve_masa_sozu_icermez(self):
        sozlukler = (masa.VARSAYILAN_ONAY_SOZLERI, masa.VARSAYILAN_RET_SOZLERI, masa.VARSAYILAN_KAPAT_SOZLERI, masa.KESME_SOZLERI,
                     tuple(h for hs in masa.HITAP_SOZLERI.values() for h in hs)) + tuple(masa.VARSAYILAN_KOMUT_SOZLERI.values())
        for s in ara_soz.tum_sozler():
            with self.subTest(s):
                self.assertTrue(masa._sozsuz(s, sozlukler), s)
                self.assertNotEqual(masa.araya_sinifla(s, yanit=s), "kes", "mikrofona dönen ara söz yankıdır, kesmez")
                self.assertEqual(sese_hazirla.hazirla(s), s, "süzgeç ara sözü değiştirmez (önbellek anahtarı)")

    def test_kategori(self):
        for (ad, g), k in [(("Agent", {}), "ajan"), (("Task", {}), "ajan"), (("WebFetch", {}), "arama"), (("Edit", {}), "yazma"),
                           (("Grep", {}), "okuma"), (("Bash", {"command": "ls -la"}), "okuma"),
                           (("Bash", {"command": "maestro-api POST slack /api/chat.postMessage"}), "yazma"),
                           (("Bash", {"command": "maestro-api GET zabbix /x"}), "sistem"),
                           (("Bash", {"command": "maestro-tarayici ac https://x"}), "arama"),
                           (("Bash", {"command": "maestro-mail taslak"}), "yazma"),
                           (("mcp__claude_ai_Gmail__send_message", {}), "yazma"), (("mcp__claude_ai_Gmail__search", {}), "sistem"),
                           # 2026-12-02 sınaması (K14): Pi'deki yerel okuma "sunucu/uzak sistem" diye duyurulmaz
                           (("Bash", {"command": "maestro-ajan liste"}), "okuma"),
                           (("Bash", {"command": "journalctl --user -u maestro-yedek -n 20"}), "okuma"),
                           (("Bash", {"command": "systemctl show maestro-yedek.timer -p LastTriggerUSec"}), "okuma"),
                           (("Bash", {"command": "maestro-ajan tv durum salon"}), "cihaz"),
                           (("Bash", {"command": "maestro-sensei-zaman liste"}), "cihaz"),
                           (("Bash", {"command": "systemctl --user restart maestro-panel"}), "yazma"),
                           (("Bash", {"command": 'maestro-toplu "maestro-mail kutular" "maestro-api GET zabbix /x"'}), "okuma"),
                           (("Bash", {"command": "maestro-takvim yarin"}), "okuma"),
                           ((None, None), "okuma")]:
            self.assertEqual(ara_soz.kategori(ad, g), k, (ad, g))


if __name__ == "__main__":
    unittest.main()
