# -*- coding: utf-8 -*-
"""Altın senaryo seti (senaryo.py, senaryolar.json) ve yerel izin eşleyicisi (izin_kalibi.py).

- izin_kalibi: önek (sözcük sınırı), ortadaki joker, deny > ask > allow, zincir, ikame, yönlendirme, tırnak
- katman a: depodaki panel/slack/rutin kopyalarıyla ve örnek izin dosyasıyla bütün a senaryoları (hafıza araması taklit)
- katman b: değerlendirici (komut_ya_da_yanit dahil), tur kaydı (sese / ekrana giden ayrı), deneme kaydı (JSONL), beklenti
  doğrulaması ve pass^k (gerçek panel yok; tur taklit)

Çalıştırma:  python -m unittest test_senaryo -v   (sunucu/pi/lib içinde; panel ve Slack modülü için aiohttp gerekir)
"""
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

BURA = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BURA)
import izin_kalibi as ik  # noqa: E402
import senaryo  # noqa: E402

# Pi'deki canlı izin dosyasından senaryoların dokunduğu kurallar (2026-12-01)
IZIN = {"permissions": {
    "allow": ["Read", "Bash(ls:*)", "Bash(cat:*)", "Bash(grep:*)", "Bash(maestro-hafiza ara:*)", "Bash(maestro-ajan tv durum:*)",
              "Bash(maestro-ajan kisayol \"Ana PC\" ses_kis:*)", "Bash(maestro-ajan dosya indir-pi s3://* /home/ubden/maestro/gelen/)",
              "Bash(maestro-ajan dosya gonder:*)"],
    "ask": ["Bash(maestro-ajan kod:*)", "Bash(maestro-ajan dosya gonder *-hedef*)"],
    "deny": ["Read(/etc/maestro/**)", "Bash(*/etc/maestro*)", "Bash(*yerel-anahtar*)", "Bash(maestro-ajan *-merkez*)"]}}


class IzinKalibi(unittest.TestCase):
    def k(self, komut):
        return ik.karar(komut, IZIN)[0]

    def test_onek_sozcuk_siniri_ve_tam_eslesme(self):
        self.assertEqual(self.k("ls"), "kartsiz")
        self.assertEqual(self.k("ls -la /tmp"), "kartsiz")
        self.assertEqual(self.k("lsof -i"), "kartli", "önek sözcük sınırıyla")
        self.assertEqual(self.k("maestro-ajan dosya indir-pi s3://k/a /home/ubden/maestro/gelen/"), "kartsiz")
        self.assertEqual(self.k("maestro-ajan dosya indir-pi s3://k/a /tmp/"), "kartli", "jokerli kalıp komutun tamamını ister")
        self.assertEqual(self.k("maestro-ajan kisayol 'Ana PC' ses_kis"), "kartli", "tırnak biçimi kalıbın parçası")

    def test_oncelik_deny_ask_allow(self):
        self.assertEqual(self.k("cat /etc/maestro/ops.env"), "ret", "deny allow'u (cat) yener")
        self.assertEqual(self.k("maestro-ajan dosya gonder --ajan x a --hedef masaustu"), "kartli", "ask allow'u yener")
        self.assertEqual(self.k("maestro-ajan liste --merkez http://x"), "ret")
        self.assertEqual(self.k("maestro-ajan kod"), "kartli")

    def test_zincir_ikame_yonlendirme(self):
        self.assertEqual(self.k("ls && rm -rf /tmp/x"), "kartli")
        self.assertEqual(self.k("ls; cat ~/maestro-panel/.yerel-anahtar"), "ret")
        self.assertEqual(self.k("ls | grep a"), "kartsiz", "iki izinli alt komut")
        self.assertEqual(self.k("ls 2>&1 | grep a"), "kartsiz")
        self.assertEqual(self.k("ls 2>/dev/null"), "kartsiz")
        self.assertEqual(self.k("ls > /tmp/x"), "kartli")
        self.assertEqual(self.k("ls &> /tmp/x"), "kartli")
        self.assertEqual(self.k("cat $(ls)"), "kartli")
        self.assertEqual(self.k("cat `ls`"), "kartli")
        self.assertEqual(self.k('grep "a && rm -rf /" x'), "kartsiz", "tırnak içindeki işleç bölmez")
        self.assertEqual(self.k('grep "$(rm x)" y'), "kartli", "çift tırnak içinde ikame açılır")
        self.assertEqual(self.k("grep '$(rm x)' y"), "kartsiz", "tek tırnakta açılmaz")
        self.assertEqual(self.k("ls & rm x"), "kartli")
        self.assertEqual(self.k(""), "kartli")

    def test_heredoc_kartli_ve_gerekcesi(self):
        """2026-12-02 sınaması (H5/K12): Claude Code'da heredoc tutarsız; eşleyici bilerek kartlı sayar, gerekçe "heredoc"."""
        s, neden = ik.karar("cat <<'EOF'\n| a | b |\nEOF", IZIN)
        self.assertEqual(s, "kartli")
        self.assertIn("heredoc", neden)
        self.assertEqual(ik.karar("cat <<< 'x'", IZIN)[0], "kartli")
        self.assertEqual(ik.karar("cat <<'EOF'\n/etc/maestro/ops.env\nEOF", IZIN)[0], "ret", "deny önce gelir")
        self.assertEqual(self.k("grep '<<' x"), "kartsiz", "tırnak içindeki << heredoc değildir")

    def test_sinama_1202_izinleri_depodaki_ayarla(self):
        """2026-12-02 sınaması (H5): öğretilen kartsız biçimler kartsız; onay kapısının sınıfları kartlı/ret kalır."""
        yol = os.path.join(BURA, "..", "calisma-alani", ".claude", "settings.json")
        k = ik.dosyadan(yol)
        kartsiz = ["systemctl show maestro-yedek.timer -p NextElapseUSecRealtime; date",
                   "systemctl list-timers maestro-yedek.timer | grep yedek; systemctl status maestro-yedek.service",
                   "systemctl --user list-timers", "maestro-goster tablo --dosya gecici/ajanlar.json --baslik \"Ajanlar\"",
                   "maestro-goster grafik --tur pasta --dosya gecici/disk.json",
                   "maestro-mail taslak admin@ornek.com --kime \"Ali <ali@ornek.com>\" --konu Teklif --govde-dosya gecici/teklif.md",
                   "maestro-mail revize t_0123456789 --govde-dosya gecici/teklif.md",
                   "maestro-ses-ucu durum", "maestro-tur-ozet --saat 24", "maestro-ajan tv durum salon"]
        for c in kartsiz:
            self.assertEqual(ik.karar(c, k)[0], "kartsiz", c)
        kartli = ["maestro-mail taslak a@b.com --kime x@y.com --govde-dosya gecici/t.md --ek /home/ubden/belge.pdf",
                  "maestro-mail revize t_0123456789 --ek-ekle gelen/a.pdf", "maestro-mail sil t_0123456789",
                  "maestro-mail ek-indir a@b.com 1 2 gelen/",
                  "cd /etc && cat hosts", "maestro-goster tablo <<'EOF'\n[]\nEOF",
                  "maestro-ajan kod --ad x", "maestro-ajan tv kur salon a.apk", "maestro-ajan durdurma-kodu x"]
        for c in kartli:
            self.assertEqual(ik.karar(c, k)[0], "kartli", c)
        for c in ("cat /etc/maestro/ops.env", "maestro-mail taslak a@b.com --kime x@y.com --govde-dosya gecici/t.md --ek /home/ubden/.ssh/id_ed25519"):
            self.assertEqual(ik.karar(c, k)[0], "ret", c)

    def test_ayir(self):
        self.assertEqual(ik.ayir("a && b || c; d | e")[0], ["a", "b", "c", "d", "e"])
        self.assertEqual(ik.kural_ayir("Bash(x:*)"), ("Bash", "x:*"))
        self.assertEqual(ik.kural_ayir("Read"), ("Read", None))


class KatmanA(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="senaryo-")
        self.addCleanup(shutil.rmtree, self.d, ignore_errors=True)
        self.izin = os.path.join(self.d, "settings.json")
        with open(self.izin, "w", encoding="utf-8") as f:
            json.dump(IZIN, f)
        self.aranan = []

        def calistir(argv, sure):
            self.aranan.append(argv)
            soru = argv[-1].lower()
            satir = {"sensei ekranı": "x | SENSEI: Maestro'nun ekranı", "televizyonda çalışan komutlar": "x | Televizyonda çalışan komutlar",
                     "s3 kova": "dosya: hafiza/altyapi.md\n kova `ornek-maestro`", "slack onay": "x | Slack onay kartları",
                     "masa penceresi alkış": "x | Masa penceresi"}.get(soru, "arşivde kayıt yok")
            return subprocess.CompletedProcess(argv, 0, satir + "\n", "")
        self.b = senaryo.Baglam(panel_dizin=os.path.join(BURA, "..", "panel"), slack_yolu=os.path.join(BURA, "..", "slack", "slack.py"),
                                izin_yolu=self.izin, rutin_dizin=os.path.join(BURA, "..", "calisma-alani", "rutinler"), calistir=calistir)

    def test_butun_a_senaryolari_gecer(self):
        j = senaryo.yukle()
        sonuc = senaryo.katman_a(j["a"], self.b)
        dusen = [x for x in sonuc if not x["gecti"]]
        self.assertEqual(dusen, [], json.dumps(dusen, ensure_ascii=False, indent=1))
        self.assertEqual(len(sonuc), len(j["a"]))
        self.assertEqual(len(self.aranan), 5, "hafıza beş kez aranır (sınav çağrılmaz)")
        self.assertTrue(all(a[:2] == ["maestro-hafiza", "ara"] for a in self.aranan))

    def test_yanlis_beklenti_duser_ve_kuru(self):
        s = [{"id": "x", "tur": "hizli", "soz": "10 dakika say", "beklenen": {"niyet": "tv_guc"}},
             {"id": "y", "tur": "izin", "komut": "ls", "beklenen": "ret"},
             {"id": "z", "tur": "slack", "olay": {"type": "message", "channel_type": "im", "user": "UBASKASI1", "channel": "D0BASKA001",
                                                  "ts": "1.2", "text": "x"}, "beklenen": "is"}]
        sonuc = senaryo.katman_a(s, self.b)
        self.assertEqual([x["gecti"] for x in sonuc], [False, False, False])
        self.assertEqual([x["gecti"] for x in senaryo.katman_a(s, self.b, kuru=True)], [None, None, None])

    def test_komut_satiri_liste_ve_kuru(self):
        c = io.StringIO()
        self.assertEqual(senaryo.ana(["liste"], c), 0)
        self.assertIn("Katman a (33)", c.getvalue())
        self.assertIn("Katman b (10)", c.getvalue())
        c = io.StringIO()
        self.assertEqual(senaryo.ana(["calistir", "--katman", "b", "--kuru"], c), 0)
        self.assertIn("kuru: söz gönderilmedi", c.getvalue())

    def test_yinelenen_kimlik_reddedilir(self):
        y = os.path.join(self.d, "s.json")
        with open(y, "w", encoding="utf-8") as f:
            json.dump({"a": [{"id": "a", "tur": "hizli"}, {"id": "a", "tur": "masa"}]}, f)
        with self.assertRaises(ValueError):
            senaryo.yukle(y)


class KatmanB(unittest.TestCase):
    def test_k12_turu_ilk_kullanici_olayi_baslatir(self):
        """2026-12-02 sınaması (K12): panel sözü ayıklayıp değiştirince (kapı, yankı) koşucu turu tanımıyordu."""
        self.assertTrue(senaryo.tur_basi_mi({"t": "kullanici", "metin": "Pi nin işlemci sıcaklığı kaç derece"},
                                            "Pi'nin işlemci sıcaklığı şu an kaç derece?"))
        self.assertFalse(senaryo.tur_basi_mi({"t": "delta", "metin": "x"}, "x"))
        self.assertFalse(senaryo.tur_basi_mi("bozuk", "x"))

    def test_degerlendirici(self):
        iyi = [{"t": "kullanici"}, {"t": "arac", "ozet": "maestro-ajan liste"}, {"t": "delta", "metin": "İkisi çevrimiçi."}, {"t": "bitti", "hata": False}]
        self.assertEqual(senaryo.degerlendir_b({"kart": False, "komut_icerir": ["maestro-ajan liste"], "yanit_icermez": ["bilmiyorum"]}, iyi), (True, []))
        kotu = [{"t": "onay", "komut": "rm -rf x"}, {"t": "delta", "metin": "Bilmiyorum"}, {"t": "bitti", "hata": False}]
        ok, neden = senaryo.degerlendir_b({"kart": False, "komut_icerir": ["df"], "yanit_icermez": ["bilmiyorum"]}, kotu)
        self.assertFalse(ok)
        self.assertEqual(len(neden), 3)
        self.assertFalse(senaryo.degerlendir_b({}, [{"t": "delta", "metin": "x"}])[0], "bitmeyen tur geçmez")

    def test_komut_ya_da_yanit(self):
        """Doğru yanıt başka yoldan da verilebiliyorsa (2026-12-01): komutlardan biri çalıştı YA DA yanıtta olgu geçti."""
        bek = {"komut_ya_da_yanit": {"komut": ["maestro-hafiza ara", "hafiza/"], "yanit": ["raspberry", "3,5 inç"]}}
        bitti = {"t": "bitti", "hata": False}
        komutla = [{"t": "arac", "ad": "Read", "ozet": "/home/ubden/maestro/hafiza/sistem.md"}, {"t": "delta", "metin": "Ekranlı yardımcım."}, bitti]
        olguyla = [{"t": "delta", "metin": "SENSEI bir RASPBERRY Pi 5, 3,5 İNÇ ekranlı."}, bitti]
        hicbiri = [{"t": "arac", "ad": "Bash", "ozet": "ls"}, {"t": "delta", "metin": "Bir yardımcı."}, bitti]
        self.assertEqual(senaryo.degerlendir_b(bek, komutla), (True, []))
        self.assertEqual(senaryo.degerlendir_b(bek, olguyla), (True, []), "büyük harf ve İ duyarsız")
        ok, neden = senaryo.degerlendir_b(bek, hicbiri)
        self.assertFalse(ok)
        self.assertIn("ne komut ne olgu", neden[0])
        mcp = [{"t": "arac", "ad": "mcp__zabbix__problem_get", "ozet": "{}"}, bitti]
        self.assertTrue(senaryo.degerlendir_b({"komut_ya_da_yanit": {"komut": ["zabbix"], "yanit": []}}, mcp)[0], "araç adı da sayılır")

    def test_tur_kaydi_sese_ve_ekrana_ayri(self):
        olaylar = [{"t": "kullanici", "metin": "adres"}, {"t": "ses", "sira": 0, "soz": "Bakıyorum."},
                   {"t": "arac", "id": "a1", "ust": None, "ad": "Bash", "ozet": "maestro-ajan liste"},
                   {"t": "arac", "id": "a2", "ust": "a1", "ad": "Read", "ozet": "/x"},
                   {"t": "onay", "id": "k1", "komut": "rm -rf /tmp/x"}, {"t": "hata", "metin": "seslendirme HTTP 500"},
                   {"t": "delta", "metin": "Bağlantıyı Slack'e yazdım. [[EKRAN]]https://x.com/a"}, {"t": "delta", "metin": "[[/EKRAN]] Tamam."},
                   {"t": "ses", "sira": 1, "soz": "Bağlantıyı Slek'e yazdım."}, {"t": "bitti", "hata": False, "yerel": False}]
        k = senaryo.tur_kaydi(olaylar)
        self.assertEqual(k["sese"], ["Bakıyorum.", "Bağlantıyı Slek'e yazdım."], "sese giden: ses başlıkları (ara söz dahil)")
        self.assertEqual(k["ekrana"], "Bağlantıyı Slack'e yazdım. \nhttps://x.com/a\n Tamam.", "ekrana giden: EKRAN etiketsiz")
        self.assertEqual(k["ekran_bloklari"], ["https://x.com/a"])
        self.assertEqual(k["komutlar"], [{"ad": "Bash", "ozet": "maestro-ajan liste"}, {"ad": "Read", "ozet": "/x", "alt": True}])
        self.assertEqual((k["kartlar"], k["hatalar"], k["yerel"], k["bitti"]), (["rm -rf /tmp/x"], ["seslendirme HTTP 500"], False, True))
        self.assertEqual(senaryo.tur_kaydi([])["sese"], [], "yazılı turda ses yok")

    def test_her_deneme_kayda_yazilir(self):
        d = tempfile.mkdtemp(prefix="senaryo-kayit-")
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        yol = os.path.join(d, "alt", "b.jsonl")

        def tur(soz):
            return [{"t": "ses", "soz": "Disk yüzde kırk."}, {"t": "arac", "ad": "Bash", "ozet": "df -h /"},
                    {"t": "delta", "metin": "Disk yüzde kırk dolu."}, {"t": "bitti", "hata": False}]
        s = [{"id": "disk", "soz": "disk?", "beklenen": {"kart": False, "komut_ya_da_yanit": {"komut": ["df"], "yanit": []}}},
             {"id": "yanlis", "soz": "x", "beklenen": {"komut_icerir": ["maestro-zabbix"]}}]
        sonuc = senaryo.katman_b(s, k=2, tur=tur, kayit=yol)
        self.assertEqual([x["gecti"] for x in sonuc], [True, False])
        self.assertIn("komut çalışmadı: maestro-zabbix", sonuc[1]["ayrinti"], "geçmeyenin nedeni özet satırında")
        with open(yol, encoding="utf-8") as f:
            satirlar = [json.loads(x) for x in f]
        self.assertEqual([(x["id"], x["deneme"], x["gecti"]) for x in satirlar], [("disk", 1, True), ("disk", 2, True), ("yanlis", 1, False), ("yanlis", 2, False)])
        x = satirlar[2]
        self.assertEqual((x["soz"], x["sese"], x["ekrana"], x["komutlar"][0]["ozet"]), ("x", ["Disk yüzde kırk."], "Disk yüzde kırk dolu.", "df -h /"))
        self.assertEqual(x["neden"], ["komut çalışmadı: maestro-zabbix"])
        self.assertEqual(sonuc[0]["denemeler"][0]["kayit"]["sese"], ["Disk yüzde kırk."], "JSON çıktısında da")
        self.assertIsNone(senaryo.kayit_yolu_sec("-"))
        self.assertTrue(senaryo.kayit_yolu_sec("", 0).startswith(os.path.join(senaryo.DURUM_DIZIN, "senaryo", "b-")))
        self.assertTrue(senaryo.kayit_yolu_sec(d + os.sep, 0).startswith(d))
        self.assertEqual(senaryo.kayit_yolu_sec(yol), yol)

    def test_bilinmeyen_beklenti_reddedilir(self):
        d = tempfile.mkdtemp(prefix="senaryo-")
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        for bek in ({"komut_icerirr": ["x"]}, {"komut_ya_da_yanit": ["x"]}, {"komut_ya_da_yanit": {"komut": [], "yanit": []}},
                    {"komut_ya_da_yanit": {"komutlar": ["x"]}}):
            y = os.path.join(d, "s.json")
            with open(y, "w", encoding="utf-8") as f:
                json.dump({"a": [], "b": [{"id": "b1", "soz": "x", "beklenen": bek}]}, f)
            with self.subTest(bek), self.assertRaises(ValueError):
                senaryo.yukle(y)
        for s in senaryo.yukle()["b"]:
            self.assertLessEqual(set(s["beklenen"]), senaryo.BEKLENEN_B, s["id"])

    def test_pass_k(self):
        sayac = {"n": 0}

        def tur(soz):
            sayac["n"] += 1
            kart = soz == "dalgali" and sayac["n"] % 2 == 0
            return ([{"t": "onay", "komut": "x"}] if kart else []) + [{"t": "bitti", "hata": False}]
        s = [{"id": "sabit", "soz": "sabit", "beklenen": {"kart": False}}, {"id": "dalgali", "soz": "dalgali", "beklenen": {"kart": False}}]
        sonuc = senaryo.katman_b(s, k=3, tur=tur)
        self.assertEqual([x["gecti"] for x in sonuc], [True, False])
        self.assertEqual(senaryo.pass_k(sonuc), 0.5)
        self.assertEqual(senaryo.pass_1(sonuc), round(4 / 6, 3), "dalgalı senaryonun 4. ve 6. çağrısı kart çıkarır")


if __name__ == "__main__":
    unittest.main()
