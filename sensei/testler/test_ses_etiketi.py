"""Ses etiketleri: ekrana giden metinde ElevenLabs ses etiketi ([laughs], [whisper]) görünmez; zarf ve bas
dokunulmaz; izin listesi Maestro panelindekiyle aynıdır (panel aynı depodaysa denetlenir)."""

import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sensei import soyle  # noqa: E402
from sensei import ses_etiketi as se  # noqa: E402
from sensei.ses import etkin  # noqa: E402
from sensei.ses.durum import YuzSurucu  # noqa: E402

ORNEK = ('[thoughtful] Sabah saat yedi... [short pause] Telefonunuza bir bildirim geliyor. [whisper] "Günaydın. Gece boyunca '
         'tamamlanan operasyonlarınızın raporu hazır." [thoughtful] Peki ya bu mesajı gönderen, şirketinizin yapay zekâ '
         'operasyon yöneticisiyse?')
TEMIZ = ('Sabah saat yedi... Telefonunuza bir bildirim geliyor. "Günaydın. Gece boyunca tamamlanan operasyonlarınızın raporu '
         'hazır." Peki ya bu mesajı gönderen, şirketinizin yapay zekâ operasyon yöneticisiyse?')
_UST = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
MAESTRO_PANEL = os.path.join(_UST, "sunucu", "pi", "panel")


class Etiketsiz(unittest.TestCase):
    def test_ornek_anlatim(self):
        self.assertEqual(se.etiketsiz(ORNEK), TEMIZ)

    def test_dokunulmayanlar(self):
        for m in ("dizi[0] ve [foo] kalır", "[belge](https://x.com)", "Etiket yok.", ""):
            self.assertEqual(se.etiketsiz(m), m)
        self.assertEqual(se.etiketsiz("Evet [sighs]. [Laughs] Tamam"), "Evet. Tamam")
        self.assertEqual(se.etiketsiz("[whispering, playful] sır"), "sır")
        self.assertIsNone(se.etiketsiz(None))

    def test_yuz_komutu_metin_ve_ileti(self):
        s = YuzSurucu(gonderici=None)
        s.yuz(durum="konusuyor", metin=ORNEK, zarf=[0.1, 0.5], bas=12.345, ileti="[sighs] Onay bekliyor")
        a = json.loads(s.gonderilen[-1][4:])
        self.assertEqual(a["metin"], TEMIZ)
        self.assertEqual(a["ileti"], "Onay bekliyor")
        self.assertEqual((a["zarf"], a["bas"]), ([0.1, 0.5], 12.345), "zarf ve bas zamanlaması dokunulmaz")
        s.olay("maestro", "[laughs] Tamamdır.")
        self.assertEqual(json.loads(s.gonderilen[-1][5:])["metin"], "Tamamdır.")

    def test_sayfalama_ve_altyazi(self):
        sayfalar = etkin.sayfala(ORNEK)
        self.assertTrue(sayfalar and not any("[thoughtful]" in p or "[whisper]" in p for p in sayfalar))
        self.assertFalse(any("[" in p for p in etkin._parcala("[laughs] Harika, sunucu açıldı.")))
        self.assertEqual(soyle.temizle("[laughs] Merhaba, ben Sensei."), "Merhaba, ben Sensei.")

    @unittest.skipUnless(os.path.isfile(os.path.join(MAESTRO_PANEL, "sese_hazirla.py")), "Maestro deposu yanında değil")
    def test_liste_maestro_ile_ayni(self):
        sys.path.insert(0, MAESTRO_PANEL)
        try:
            import sese_hazirla
        finally:
            sys.path.remove(MAESTRO_PANEL)
        self.assertEqual(se.SES_ETIKETLERI, sese_hazirla.SES_ETIKETLERI)


if __name__ == "__main__":
    unittest.main()
