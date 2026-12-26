"""Wi-Fi katmanı (sensei/wifi.py): nmcli çıktısı ayrıştırma ve GÜVENLİ GEÇİŞ, sahte NetworkManager ile.

SahteNM nmcli/busctl komutlarını taklit eder: profiller, etkin bağlantı, IP, checkpoint (al / yok et / geri al:
yeni profilleri siler, eski bağlantıyı geri getirir). Saat sahtedir (uyku saati ilerletir). Gerçek ağa dokunulmaz.
Çalıştırma: python3 -m unittest discover -s testler -v
"""

import os
import re
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sensei import wifi as w  # noqa: E402

ESKI = "11111111-1111-4111-8111-111111111111"
PAROLA = "dogru-parola-42"


def kacis(s):
    return s.replace("\\", "\\\\").replace(":", "\\:")


class Saat:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t

    def uyku(self, sn):
        self.t += sn


class SahteNM:
    """Davranış: ssid → "basarili" | "parola" (yanlış parolada etkinleşmez) | "ipsiz" | "internetsiz" | "yok"."""

    def __init__(self, saat):
        self.saat = saat
        self.profiller = {ESKI: {"ad": "netplan-wlan0-Ornek-Ev", "ssid": "Ornek-Ev", "oncelik": 0, "psk": "x"}}
        self.aktif = ESKI
        self.ip = "192.0.2.24"
        self.internet = True
        self.davranis = {}
        self.dogru_parola = {}
        self.cp = None
        self.cp_izin = True
        self.geri_al_calisir = True
        self.psk_kaydet = True
        self.komutlar = []
        self.okunan_parola_dosyalari = []
        self._n = 0

    def _uuid(self):
        self._n += 1
        return f"00000000-0000-4000-8000-{self._n:012d}"

    def calistir(self, argv, sure=30.0):
        self.komutlar.append(list(argv))
        if argv[0] == "busctl":
            return self._busctl(argv)
        a = argv[1:]
        if a[:1] == ["--wait"]:
            a = a[2:]
        if a == ["-t", "-f", "NAME,UUID,TYPE,AUTOCONNECT,AUTOCONNECT-PRIORITY,DEVICE", "con", "show"]:
            satir = [f"{kacis(p['ad'])}:{u}:802-11-wireless:yes:{p['oncelik']}:{'wlan0' if u == self.aktif else ''}"
                     for u, p in self.profiller.items()]
            satir.append("lo:00000000-0000-4000-8000-000000000001:loopback:no:0:lo")
            return 0, "\n".join(satir) + "\n", ""
        if a[:2] == ["-g", "802-11-wireless.ssid"]:
            p = self.profiller.get(a[-1])
            return (0, kacis(p["ssid"]) + "\n", "") if p else (10, "", "Error: no such connection")
        if a == ["-g", "IP4.ADDRESS", "dev", "show", "wlan0"]:
            return 0, (self.ip + "/24\n") if self.ip else "\n", ""
        if a == ["-t", "-f", "UUID,DEVICE", "con", "show", "--active"]:
            return 0, (f"{self.aktif}:wlan0\n" if self.aktif else "") + "00000000:lo\n", ""
        if a[:3] == ["-t", "-f", "IN-USE,SSID,SIGNAL,SECURITY,CHAN"]:
            return 0, "*:Ornek-Ev:82:WPA2:6\n:Komşu\\:Ağ:40:WPA1 WPA2:11\n:Komşu\\:Ağ:55:WPA2:1\n" \
                      ":Kafe:30::6\n::20:WPA2:3\n:Ofis:60:WPA2 802.1X:36\n", ""
        if a[:3] == ["con", "add", "type"]:
            ad, ssid = a[a.index("con-name") + 1], a[a.index("ssid") + 1]
            u = self._uuid()
            self.profiller[u] = {"ad": ad, "ssid": ssid, "psk": None,
                                 "oncelik": int(a[a.index("connection.autoconnect-priority") + 1])}
            return 0, f"Connection '{ad}' ({u}) successfully added.\n", ""
        if a[:3] == ["con", "up", "uuid"]:
            return self._up(a[3], a[a.index("passwd-file") + 1] if "passwd-file" in a else None)
        if a[:3] == ["con", "delete", "uuid"]:
            if a[3] in self.profiller:
                del self.profiller[a[3]]
                return 0, "", ""
            return 10, "", "Error: unknown connection"
        if a[:4] == ["-s", "-g", "802-11-wireless-security.psk", "con"]:
            return 0, (self.profiller[a[-1]]["psk"] or "") + "\n", ""
        if a[:3] == ["con", "modify", "uuid"]:
            if a[4] == "wifi-sec.psk":
                self.profiller[a[3]]["psk"] = a[5]
            return 0, "", ""
        if a[:2] == ["-g", "connection.uuid"]:
            return 0, next(u for u, p in self.profiller.items() if p["ad"] == a[-1]) + "\n", ""
        if a[:3] == ["-t", "general", "permissions"]:
            return 0, "org.freedesktop.NetworkManager.network-control:yes\n", ""
        return 99, "", "bilinmeyen sahte komut: " + " ".join(argv)

    def _up(self, uuid, parola_dosyasi):
        p = self.profiller.get(uuid)
        if p is None:
            return 10, "", "Error: unknown connection"
        parola = None
        if parola_dosyasi:
            with open(parola_dosyasi) as f:
                icerik = f.read()
            self.okunan_parola_dosyalari.append(parola_dosyasi)
            parola = icerik.split(":", 1)[1].rstrip("\n")
        dav = self.davranis.get(p["ssid"], "basarili")
        self.saat.uyku(3)
        self.aktif, self.ip = None, ""            # NM eski bağlantıyı bırakır
        if dav == "yok":
            self.saat.uyku(20)
            return 4, "", "Error: Connection activation failed: The Wi-Fi network could not be found."
        dogru = self.dogru_parola.get(p["ssid"])
        if dav == "parola" or (parola is not None and dogru is not None and parola != dogru):
            self.saat.uyku(10)
            return 4, "", "Error: Connection activation failed: Secrets were required, but not provided."
        if parola is not None and self.psk_kaydet:
            p["psk"] = parola
        self.aktif = uuid
        if dav != "ipsiz":
            self.ip = "10.0.0.5" if p["ssid"] != "Ornek-Ev" else "192.0.2.24"
        self.internet = dav != "internetsiz"
        return 0, f"Connection successfully activated (D-Bus active path: /x/{uuid})\n", ""

    def _busctl(self, argv):
        yontem = argv[6]       # busctl --timeout=N call <servis> <yol> <arayüz> <yöntem>
        if yontem == "GetDeviceByIpIface":
            return 0, 'o "/org/freedesktop/NetworkManager/Devices/3"\n', ""
        if yontem == "CheckpointCreate":
            if not self.cp_izin:
                return 1, "", "Call failed: Not authorized to perform this operation"
            self.cp = {"aktif": self.aktif, "ip": self.ip, "profiller": set(self.profiller)}
            return 0, 'o "/org/freedesktop/NetworkManager/Checkpoint/7"\n', ""
        if yontem == "CheckpointDestroy":
            self.cp = None
            return 0, "", ""
        if yontem == "CheckpointRollback":
            cp, self.cp = self.cp, None
            for u in list(self.profiller):
                if u not in cp["profiller"]:
                    del self.profiller[u]
            if self.geri_al_calisir:
                self.aktif, self.ip, self.internet = cp["aktif"], cp["ip"], True
            return 0, 'a{su} 1 "/org/freedesktop/NetworkManager/Devices/3" 0\n', ""
        return 99, "", "?"


class Ayristirma(unittest.TestCase):
    def test_alanlar(self):
        self.assertEqual(w.alanlari_bol("*:A\\:B:82:WPA2:6"), ["*", "A:B", "82", "WPA2", "6"])
        self.assertEqual(w.alanlari_bol("a\\\\:b"), ["a\\", "b"])
        self.assertEqual(w.kacis_coz("Ev\\:Ağ"), "Ev:Ağ")

    def test_tarama(self):
        nm = SahteNM(Saat())
        agl = w.tarama_coz(nm.calistir(["nmcli", "-t", "-f", "IN-USE,SSID,SIGNAL,SECURITY,CHAN"])[1])
        self.assertEqual([g.ssid for g in agl], ["Ornek-Ev", "Ofis", "Komşu:Ağ", "Kafe"])   # bağlı önde, sonra sinyal
        komsu = agl[2]
        self.assertEqual((komsu.sinyal, komsu.kanal, komsu.tur), (55, "1", "psk"))           # en güçlü BSSID
        self.assertTrue(agl[0].bagli)
        self.assertEqual([g.tur for g in agl], ["psk", "kurumsal", "psk", "acik"])

    def test_ayni_adli_acik_ag_guvenligi_dusurmez(self):
        # güçlü sinyalli açık ağ, kayıtlı WPA2 ağının adını taşıyor: tek satır, güvenlik WPA2 kalır
        for satirlar in (":Ev:90::1\n:Ev:40:WPA2:6\n", ":Ev:40:WPA2:6\n:Ev:90::1\n"):
            [g] = w.tarama_coz(satirlar)
            self.assertEqual((g.ssid, g.sinyal, g.guvenlik, g.tur), ("Ev", 90, "WPA2", "psk"))

    def test_guvenlik_turu(self):
        for sec, tur in (("", "acik"), ("--", "acik"), ("OWE", "acik"), ("WPA2", "psk"), ("WPA1 WPA2", "psk"),
                         ("WPA2 WPA3", "psk"), ("WPA3", "sae"), ("WPA2 802.1X", "kurumsal"), ("WEP", "wep")):
            self.assertEqual(w.guvenlik_turu(sec), tur, sec)

    def test_parola_kurali(self):
        self.assertTrue(w.parola_gecerli("12345678"))
        self.assertTrue(w.parola_gecerli("x" * 63))
        for p in ("1234567", "x" * 64, "şifre-123", "tab\tparola", None):
            self.assertFalse(w.parola_gecerli(p), p)

    def test_hata_metni(self):
        self.assertEqual(w.hata_metni("Error: ... Secrets were required, but not provided."), "parola yanlış ya da eksik")
        self.assertEqual(w.hata_metni("Error: No network with SSID 'x' found."), "ağ bulunamadı")
        self.assertEqual(w.hata_metni("Error: Not authorized to control networking."),
                         "yetki yok (polkit kuralı kurulu mu?)")
        self.assertEqual(w.hata_metni("timeout"), "zaman aşımı")


class Gecis(unittest.TestCase):
    def setUp(self):
        self.saat = Saat()
        self.nm = SahteNM(self.saat)
        self.d = tempfile.TemporaryDirectory()
        self.wifi = w.Wifi(self.nm, saat=self.saat, uyku=self.saat.uyku, internet=lambda: self.nm.internet,
                           gecici_dizin=self.d.name)
        self.evreler = []

    def tearDown(self):
        self.d.cleanup()

    def baglan(self, ssid="Ev2", parola=PAROLA, **kw):
        return self.wifi.baglan(ssid, parola, ilerleme=self.evreler.append, **kw)

    def parola_komut_satirinda(self, parola=PAROLA):
        return any(parola in " ".join(k) for k in self.nm.komutlar)

    def test_basarili_gecis(self):
        s = self.baglan()
        self.assertEqual((s.durum, s.ip, s.eski_ssid, s.checkpoint), ("baglandi", "10.0.0.5", "Ornek-Ev", True))
        self.assertIsNone(self.nm.cp)                                   # checkpoint yok edildi
        yeni = [u for u in self.nm.profiller if u != ESKI]
        self.assertEqual(len(yeni), 1)
        p = self.nm.profiller[yeni[0]]
        self.assertEqual((p["ad"], p["oncelik"], p["psk"]), ("sensei-Ev2", 1, PAROLA))     # öncelik eskiden yüksek
        self.assertIn(ESKI, self.nm.profiller)                         # eski profil silinmedi
        self.assertFalse(self.parola_komut_satirinda())                # parola komut satırına hiç çıkmadı
        self.assertEqual(os.listdir(self.d.name), [])                  # parola dosyası silindi
        self.assertEqual(len(self.nm.okunan_parola_dosyalari), 1)
        self.assertNotIn(PAROLA, repr(s.sozluk()))
        self.assertEqual(self.evreler, ["hazirlik", "checkpoint", "etkinlestiriliyor", "ip_bekleniyor",
                                        "internet_denetleniyor", "baglandi"])

    def test_yanlis_parola_eski_aga_donulur(self):
        self.nm.dogru_parola["Ev2"] = "baska-parola"
        s = self.baglan()
        self.assertEqual((s.durum, s.neden, s.ip), ("geri_donuldu", "parola yanlış ya da eksik", "192.0.2.24"))
        self.assertEqual(self.nm.aktif, ESKI)
        self.assertEqual(list(self.nm.profiller), [ESKI])               # yeni profil silindi, eski duruyor
        self.assertIn("geri_donuluyor", self.evreler)
        self.assertEqual(os.listdir(self.d.name), [])
        self.assertFalse(self.parola_komut_satirinda())

    def test_ag_yok(self):
        self.nm.davranis["Yok"] = "yok"
        s = self.wifi.baglan("Yok", "parola-12345", gizli=True)
        self.assertEqual((s.durum, s.neden), ("geri_donuldu", "ağ bulunamadı"))
        ekle = next(k for k in self.nm.komutlar if k[1:3] == ["con", "add"])
        self.assertIn("802-11-wireless.hidden", ekle)

    def test_internet_yoksa_45_sn_sonra_donulur(self):
        self.nm.davranis["Ev2"] = "internetsiz"
        s = self.baglan()
        self.assertEqual((s.durum, s.neden), ("geri_donuldu", "internet yok"))
        olay = dict((ad, t) for t, ad in s.olaylar)
        self.assertGreaterEqual(olay["geri_donuluyor"], w.GECIS_SN - 0.01)
        self.assertLess(olay["geri_donuluyor"], w.GECIS_SN + 3)
        self.assertEqual(self.nm.aktif, ESKI)

    def test_ip_gelmezse_donulur(self):
        self.nm.davranis["Ev2"] = "ipsiz"
        s = self.baglan()
        self.assertEqual((s.durum, s.neden), ("geri_donuldu", "IP alınamadı"))

    def test_checkpoint_yoksa_elle_donus(self):
        self.nm.cp_izin = False
        self.nm.dogru_parola["Ev2"] = "baska-parola"
        s = self.baglan()
        self.assertEqual((s.durum, s.checkpoint), ("geri_donuldu", False))
        self.assertIn(["nmcli", "--wait", "30", "con", "up", "uuid", ESKI], self.nm.komutlar)
        self.assertEqual(list(self.nm.profiller), [ESKI])

    def test_geri_alma_eski_agi_getirmezse_elle(self):
        self.nm.geri_al_calisir = False
        self.nm.dogru_parola["Ev2"] = "baska-parola"
        s = self.baglan()
        self.assertEqual(s.durum, "geri_donuldu")
        self.assertIn("elle_donus", self.evreler)
        self.assertEqual(self.nm.aktif, ESKI)

    def test_eski_aga_da_donulemezse(self):
        self.nm.geri_al_calisir = False
        self.nm.dogru_parola["Ev2"] = "baska-parola"
        self.nm.davranis["Ornek-Ev"] = "yok"
        s = self.baglan()
        self.assertEqual(s.durum, "donulemedi")
        self.assertIn(ESKI, self.nm.profiller)                         # eski profil yine silinmez

    def test_psk_kaydedilmediyse_profile_islenir(self):
        self.nm.psk_kaydet = False
        s = self.baglan()
        self.assertEqual(s.durum, "baglandi")
        yeni = next(u for u in self.nm.profiller if u != ESKI)
        self.assertEqual(self.nm.profiller[yeni]["psk"], PAROLA)

    def test_yeniden_baglan_ayni_profil(self):
        s = self.wifi.yeniden_baglan(self.evreler.append)
        self.assertEqual((s.durum, s.ssid, s.ip), ("baglandi", "Ornek-Ev", "192.0.2.24"))
        self.assertIn(["nmcli", "--wait", "45", "con", "up", "uuid", ESKI], [k[:7] for k in self.nm.komutlar])
        self.assertEqual(list(self.nm.profiller), [ESKI])               # yeni profil eklenmedi
        self.assertFalse(any(k[1:3] == ["con", "add"] for k in self.nm.komutlar))

    def test_acik_ag_parolasiz(self):
        s = self.wifi.baglan("Kafe", None, "acik")
        self.assertEqual(s.durum, "baglandi")
        ekle = next(k for k in self.nm.komutlar if k[1:3] == ["con", "add"])
        self.assertNotIn("wifi-sec.key-mgmt", ekle)
        self.assertFalse(any("passwd-file" in k for k in self.nm.komutlar))

    def test_baslamadan_reddedilenler(self):
        self.assertEqual(self.wifi.baglan("Ev2", "kisa").durum, "hata")
        self.assertEqual(self.wifi.baglan("Ofis", None, "kurumsal").durum, "hata")
        self.assertEqual(list(self.nm.profiller), [ESKI])
        self.assertFalse(any(k[0] == "busctl" for k in self.nm.komutlar))

    def test_ayni_anda_tek_gecis(self):
        self.wifi._kilit.acquire()
        try:
            self.assertEqual(self.baglan().neden, "başka bir Wi-Fi işlemi sürüyor")
        finally:
            self.wifi._kilit.release()

    def test_unut(self):
        self.baglan()
        yeni = next(u for u in self.nm.profiller if u != ESKI)
        self.assertEqual(self.wifi.unut(yeni), (False, "bağlı ağ unutulamaz"))
        self.wifi.yeniden_baglan()                                     # ESKI'ye dön? hayır: aktif yeni
        self.nm.aktif = ESKI
        self.assertEqual(self.wifi.unut(yeni), (True, ""))
        self.assertEqual(list(self.nm.profiller), [ESKI])

    def test_tara_kayitli_isareti(self):
        agl = self.wifi.tara()
        self.assertEqual([(g.ssid, g.kayitli) for g in agl][:2], [("Ornek-Ev", True), ("Ofis", False)])

    def test_profil_adi_cakismasi(self):
        self.baglan()
        self.nm.aktif = ESKI
        self.baglan()
        adlar = sorted(p["ad"] for u, p in self.nm.profiller.items() if u != ESKI)
        self.assertEqual(adlar, ["sensei-Ev2", "sensei-Ev2-2"])
        self.assertTrue(all(re.fullmatch(r"[\w.-]+", a) for a in adlar))


if __name__ == "__main__":
    unittest.main()
