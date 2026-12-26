"""Ses uçları (sensei/ses/uc.py): zarf, mp3 çözme, ALSA aygıt bulma, sahte yakalama/çalma.

ALSA uçları (arecord/aplay) donanım olmadan sınanamaz; burada yalnız aygıt seçimi ve "aygıt yok" yolu var.
mp3 çözme sınaması mpg123 kuruluysa elle kurulmuş sessiz bir MPEG-1 Layer III akışıyla yapılır.
"""

import asyncio
import math
import os
import shutil
import struct
import sys
import tempfile
import unittest
import wave

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sensei.ses import uc  # noqa: E402

# /proc/asound içeriği: yalnız HDMI çıkışları
SENSEI_KARTLAR = """ 0 [vc4hdmi0       ]: vc4-hdmi - vc4-hdmi-0
                      vc4-hdmi-0
 1 [vc4hdmi1       ]: vc4-hdmi - vc4-hdmi-1
                      vc4-hdmi-1
"""
SENSEI_PCM = """00-00: MAI PCM i2s-hifi-0 : MAI PCM i2s-hifi-0 : playback 1
01-00: MAI PCM i2s-hifi-0 : MAI PCM i2s-hifi-0 : playback 1
"""
USB_KARTLAR = SENSEI_KARTLAR + """ 2 [Device         ]: USB-Audio - USB Audio Device
                      GeneralPlus USB Audio Device at usb-xhci-hcd.0-1, full speed
 3 [Mic            ]: USB-Audio - USB Microphone
                      USB Microphone at usb-xhci-hcd.1-1, full speed
"""
USB_PCM = SENSEI_PCM + """02-00: USB Audio : USB Audio : playback 1
03-00: USB Audio : USB Audio : capture 1
"""

# /proc/asound içeriği: jak adaptörü (AB13X) + USB mikrofon
ADAPTOR_KARTLAR = """ 0 [Audio          ]: USB-Audio - AB13X USB Audio
                      Generic AB13X USB Audio at usb-xhci-hcd.1-1, full speed
 1 [vc4hdmi0       ]: vc4-hdmi - vc4-hdmi-0
                      vc4-hdmi-0
 2 [vc4hdmi1       ]: vc4-hdmi - vc4-hdmi-1
                      vc4-hdmi-1
 3 [Device         ]: USB-Audio - USB PnP Sound Device
                      C-Media Electronics Inc. USB PnP Sound Device at usb-xhci-hcd.1-2, full speed
"""
ADAPTOR_PCM = """00-00: USB Audio : USB Audio : playback 1 : capture 1
01-00: MAI PCM i2s-hifi-0 : MAI PCM i2s-hifi-0 : playback 1
02-00: MAI PCM i2s-hifi-0 : MAI PCM i2s-hifi-0 : playback 1
03-00: USB Audio : USB Audio : capture 1
"""


def pcm_sinus(hiz, sure, genlik):
    n = int(hiz * sure)
    return struct.pack(f"<{n}h", *(int(genlik * 32767 * math.sin(2 * math.pi * 440 * i / hiz)) for i in range(n)))


def sessiz_mp3(kare=40):
    """Elle kurulmuş MPEG-1 Layer III, 128 kbit/sn, 44,1 kHz, mono kareler; yan bilgi sıfır = sessizlik."""
    baslik = bytes([0xFF, 0xFB, 0x90, 0xC0])
    return (baslik + b"\0" * (417 - 4)) * kare


class Zarf(unittest.TestCase):
    def test_sessizlik(self):
        z = uc.zarf_hesapla(b"\0\0" * 22050, 22050)
        self.assertEqual(len(z), 10)
        self.assertEqual(set(z), {0.0})

    def test_yuksek_ses(self):
        z = uc.zarf_hesapla(pcm_sinus(22050, 0.5, 0.9), 22050)
        self.assertEqual(len(z), 5)
        self.assertTrue(all(v == 1.0 for v in z))

    def test_orta_duzey_ve_kesirli_son(self):
        z = uc.zarf_hesapla(pcm_sinus(16000, 0.35, 0.1), 16000)       # ~-23 dBFS RMS (TTS konuşma medyanına yakın)
        self.assertEqual(len(z), 4)
        self.assertTrue(all(0.45 < v < 0.65 for v in z), z)

    def test_bos_ve_tek_bayt(self):
        self.assertEqual(uc.zarf_hesapla(b"", 22050), ())
        self.assertEqual(uc.zarf_hesapla(b"\x01", 22050), ())

    def test_sozlesme_araligi(self):
        z = uc.zarf_hesapla(pcm_sinus(22050, 1.0, 0.3) + b"\0\0" * 4410, 22050)
        self.assertTrue(all(0.0 <= v <= 1.0 and round(v, 2) == v for v in z))


class Mp3Coz(unittest.IsolatedAsyncioTestCase):
    async def test_mpg123_yok(self):
        s = await uc.mp3_coz(b"\xff" * 16000, mpg123="/olmayan/mpg123")
        self.assertFalse(s.cozuldu)
        self.assertIn("mpg123 yok", s.hata)
        self.assertAlmostEqual(s.sure_sn, 1.0)
        self.assertEqual(s.zarf, ())

    @unittest.skipUnless(shutil.which("mpg123"), "mpg123 yok")
    async def test_cop_veri(self):
        s = await uc.mp3_coz(b"bu bir mp3 degil" * 10)
        self.assertFalse(s.cozuldu)
        self.assertTrue(s.hata)

    @unittest.skipUnless(shutil.which("mpg123"), "mpg123 yok")
    async def test_sessiz_mp3_cozulur(self):
        s = await uc.mp3_coz(sessiz_mp3(40))
        self.assertTrue(s.cozuldu, s.hata)
        self.assertEqual(s.hiz, uc.CALMA_HIZI)
        self.assertAlmostEqual(s.sure_sn, 40 * 1152 / 44100, delta=0.06)
        self.assertEqual(len(s.zarf), math.ceil(s.sure_sn / uc.ZARF_ADIM - 1e-9))
        self.assertEqual(set(s.zarf), {0.0})


class Aygitlar(unittest.TestCase):
    def test_sensei_bugun(self):
        a = uc.aygitlari_coz(SENSEI_KARTLAR, SENSEI_PCM)
        self.assertEqual([(x.kart_id, x.calma, x.yakalama, x.hdmi) for x in a],
                         [("vc4hdmi0", True, False, True), ("vc4hdmi1", True, False, True)])
        self.assertIsNone(uc.mikrofon_bul(None, a))
        self.assertIsNone(uc.hoparlor_bul(None, a))        # HDMI hoparlör sayılmaz

    def test_usb_aygitlar(self):
        a = uc.aygitlari_coz(USB_KARTLAR, USB_PCM)
        self.assertEqual(uc.mikrofon_bul(None, a), "plughw:CARD=Mic,DEV=0")
        self.assertEqual(uc.hoparlor_bul(None, a), "plughw:CARD=Device,DEV=0")

    def test_jak_adaptorunun_girisi_mikrofon_sayilmaz(self):
        """Hoparlörün jak adaptörü (kart 0) yakalama girişi de gösterir; ilk kart seçilirse SENSEI mikrofonu değil
        adaptörü dinler."""
        a = uc.aygitlari_coz(ADAPTOR_KARTLAR, ADAPTOR_PCM)
        self.assertEqual(uc.mikrofon_bul(None, a), "plughw:CARD=Device,DEV=0")
        self.assertEqual(uc.hoparlor_bul(None, a), "plughw:CARD=Audio,DEV=0")
        # ayrı mikrofon yoksa (kulaklıklı mikrofon, konferans hoparlörü) aynı kart kullanılır
        self.assertEqual(uc.mikrofon_bul(None, [x for x in a if x.kart_id != "Device"]), "plughw:CARD=Audio,DEV=0")

    def test_ayar_oncelikli(self):
        self.assertEqual(uc.mikrofon_bul("plughw:CARD=X,DEV=1", []), "plughw:CARD=X,DEV=1")
        self.assertEqual(uc.hoparlor_bul("hw:0,0", []), "hw:0,0")

    def test_proc_yoksa_bos(self):
        self.assertEqual(uc.aygitlari_oku("/olmayan/asound"), [])


class SahteUclar(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.klasor = tempfile.mkdtemp(prefix="suc")

    def tearDown(self):
        shutil.rmtree(self.klasor, ignore_errors=True)

    def wav(self, ad, hiz=16000, kanal=1, ornek=1000):
        yol = os.path.join(self.klasor, ad)
        with wave.open(yol, "wb") as w:
            w.setnchannels(kanal)
            w.setsampwidth(2)
            w.setframerate(hiz)
            w.writeframes(b"\x01\x00" * ornek * kanal)
        return yol

    async def test_yakalayici_kareler(self):
        y = uc.SahteYakalayici(self.wav("a.wav", ornek=1100))
        await y.ac()
        kareler = []
        while (k := await y.kare()) is not None:
            kareler.append(k)
        self.assertEqual(len(kareler), 3)                      # 512 + 512 + 76 (sıfırla doldurulur)
        self.assertTrue(all(len(k) == uc.KARE_BAYT for k in kareler))
        self.assertTrue(kareler[-1].endswith(b"\0" * 100))

    async def test_yakalayici_bicim_denetimi(self):
        with self.assertRaises(uc.SesUcuHatasi):
            await uc.SahteYakalayici(self.wav("b.wav", hiz=44100)).ac()
        with self.assertRaises(uc.SesUcuHatasi):
            await uc.SahteYakalayici(self.wav("c.wav", kanal=2)).ac()
        with self.assertRaises(uc.MikrofonYok):
            await uc.SahteYakalayici(os.path.join(self.klasor, "yok.wav")).ac()

    async def test_calici_diske_yazar(self):
        c = uc.SahteCalici(self.klasor, gercek_zaman=False)
        ses = uc.CozulmusSes(b"mp3verisi", b"\0\0" * 2205, 22050, 0.1, (0.0,))
        anlar = []
        self.assertTrue(await c.cal(ses, anlar.append))
        self.assertEqual(len(anlar), 1)
        with open(os.path.join(self.klasor, "000-yanit.mp3"), "rb") as f:
            self.assertEqual(f.read(), b"mp3verisi")
        with wave.open(os.path.join(self.klasor, "000-yanit.wav"), "rb") as w:
            self.assertEqual((w.getframerate(), w.getnframes()), (22050, 2205))
        self.assertEqual(c.calinan[0]["sure_sn"], 0.1)

    async def test_calici_gercek_zaman_ve_kes(self):
        c = uc.SahteCalici(None, gercek_zaman=True)
        ses = uc.CozulmusSes(b"x", b"", 22050, 5.0, ())
        gorev = asyncio.ensure_future(c.cal(ses))
        await asyncio.sleep(0.1)
        await c.kes()
        self.assertFalse(await asyncio.wait_for(gorev, 1))
        self.assertTrue(c.calinan[0]["kesildi"])

    async def test_alsa_aygitsiz(self):
        with self.assertRaises(uc.MikrofonYok):
            await uc.AlsaYakalayici(None).ac()
        with self.assertRaises(uc.HoparlorYok):
            await uc.AlsaCalici(None).cal(uc.CozulmusSes(b"x", b"\0\0", 22050, 0.0, ()))

    async def test_alsa_cozulmemis_ses_calinmaz(self):
        with self.assertRaises(uc.SesUcuHatasi):
            await uc.AlsaCalici("plughw:CARD=X,DEV=0").cal(uc.CozulmusSes(b"x", b"", 22050, 1.0, (), "çözülemedi"))

    def betik(self, govde):
        yol = os.path.join(self.klasor, "aplay")
        with open(yol, "w", encoding="utf-8") as f:
            f.write("#!/bin/sh\n" + govde)
        os.chmod(yol, 0o755)
        return yol

    @unittest.skipIf(os.name == "nt", "sh betiği ister")
    async def test_alsa_calar_ve_kesilir(self):
        ses = uc.CozulmusSes(b"x", b"\1\0" * 30000, 22050, 1.4, ())
        anlar = []
        c = uc.AlsaCalici("plughw:CARD=X,DEV=0", aplay=self.betik("cat > /dev/null\n"))
        self.assertTrue(await c.cal(ses, anlar.append))
        self.assertEqual(len(anlar), 1)
        c = uc.AlsaCalici("plughw:CARD=X,DEV=0", aplay=self.betik("exec sleep 30\n"))
        gorev = asyncio.ensure_future(c.cal(ses))
        await asyncio.sleep(0.3)
        await c.kes()
        self.assertFalse(await asyncio.wait_for(gorev, 3))

    @unittest.skipIf(os.name == "nt", "sh betiği ister")
    async def test_takilan_aplay_oldurulur(self):
        """Ses aygıtı yanıt vermezse (USB koptu) çalma sırası sonsuza dek tutulmaz."""
        eski, uc.CALMA_EK_SN = uc.CALMA_EK_SN, 0.2
        self.addCleanup(setattr, uc, "CALMA_EK_SN", eski)
        pid = os.path.join(self.klasor, "pid")
        c = uc.AlsaCalici("plughw:CARD=X,DEV=0", aplay=self.betik(f"echo $$ > '{pid}'\nexec sleep 30\n"))
        with self.assertRaisesRegex(uc.SesUcuHatasi, "takıldı"):
            await asyncio.wait_for(c.cal(uc.CozulmusSes(b"x", b"\1\0" * 200000, 22050, 0.3, ())), 5)
        with open(pid, encoding="utf-8") as f:
            no = int(f.read())
        for _ in range(100):
            try:
                os.kill(no, 0)
            except ProcessLookupError:
                break
            await asyncio.sleep(0.02)
        else:
            self.fail("aplay hâlâ çalışıyor")


if __name__ == "__main__":
    unittest.main()
