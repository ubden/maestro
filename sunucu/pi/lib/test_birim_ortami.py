# -*- coding: utf-8 -*-
"""systemd birimlerinin ortam bekçisi: sır sarmalayıcısıyla açılan birimde ayar `Environment=` satırıyla verilmez.

maestro-kimlikli (maestro-secret ve `ayar.py calistir`in sır yolu) ortamı boşaltır; birime yazılan MAESTRO_* / SLACK_* değeri servise
hiç ulaşmaz ve bunu kimse görmez. Ayarın yeri /etc/maestro/ops.env'dir; `calistir` kümenin ayarlarını komuta kendisi verir.

BEKLEYEN, bugün bu kurala uymayan yerlerdir ("dosya:ad", yol depo köküne göre): listede olmayan yeni bir yer sınamayı düşürür, liste boş
değilken uyarı basılır.

Çalıştırma:  python -m unittest test_birim_ortami -v   (sunucu/pi/lib içinde)
"""
import glob
import os
import re
import shlex
import unittest
import warnings

DEPO = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", ".."))
KALIPLAR = ("sunucu/pi/systemd/**/*.service", "sunucu/kurulum/*.service")
SARAN = {"maestro-secret", "maestro-kimlikli"}

BEKLEYEN = set()


def satirlar(metin):
    """Birim dosyasının (anahtar, değer) satırları; satır sonundaki ters bölü bir sonraki satırla birleşir."""
    for s in re.sub(r"\\\r?\n", " ", metin).splitlines():
        s = s.strip()
        if "=" in s and s[0] not in "#;[":
            k, v = s.split("=", 1)
            yield k.strip(), v.strip()


def sarmali_mi(komut):
    """ExecStart sır sarmalayıcısıyla mı başlıyor: maestro-secret run … | [python3 -I] …/ayar.py calistir …"""
    p = komut.lstrip("-@:+!").split()
    return bool(p) and (os.path.basename(p[0]) in SARAN or "calistir" in p[1:5] and any(x.endswith("/ayar.py") for x in p[:4]))


def ortam_adlari(deger):
    """Environment= satırındaki adlar (tırnaklı ve çok atamalı biçimler dahil)."""
    try:
        return [x.split("=", 1)[0] for x in shlex.split(deger) if "=" in x]
    except ValueError:
        return re.findall(r"([A-Za-z_][A-Za-z0-9_]*)=", deger)


def yanlis_yerler(birim, ekler=()):
    """Birim ve drop-in metinleri [(dosya, metin), …] → ayar taşıyan Environment satırları ["dosya:ad", …]; sarmalı değilse boş."""
    komut, ortam = "", []
    for dosya, metin in [birim, *ekler]:
        for k, v in satirlar(metin):
            if k == "ExecStart":
                komut = v                       # drop-in önce boş ExecStart= ile sıfırlar; son yazılan geçerlidir
            elif k == "Environment":
                ortam += [(dosya, ad) for ad in ortam_adlari(v)] if v else []
    return ["%s:%s" % x for x in ortam if x[1].startswith(("MAESTRO_", "SLACK_"))] if sarmali_mi(komut) else []


class Ayristirma(unittest.TestCase):
    def test_sarmalayici_taninir(self):
        for k in ("/usr/local/bin/maestro-secret run --env A=proje/klasor/AD -- /usr/bin/x", "-maestro-secret run -- x",
                  "/usr/bin/python3 -I /usr/local/lib/maestro/ayar.py calistir slack -- /usr/bin/x", "/usr/local/lib/maestro/ayar.py calistir merkez -- x"):
            self.assertTrue(sarmali_mi(k), k)
        for k in ("", "/usr/bin/python3 /usr/local/lib/maestro/bekci.py", "/usr/bin/python3 -I /usr/local/lib/maestro/ayar.py cek", "/usr/bin/x calistir"):
            self.assertFalse(sarmali_mi(k), k)

    def test_ortam_satirlari(self):
        govde = '[Service]\n# Environment=MAESTRO_YORUM=1\nEnvironment=PATH=/bin MAESTRO_A=1\nEnvironment="SLACK_B=iki sözcük"\nExecStart=%s\n'
        self.assertEqual(yanlis_yerler(("x.service", govde % "maestro-secret run -- x")), ["x.service:MAESTRO_A", "x.service:SLACK_B"])
        self.assertEqual(yanlis_yerler(("x.service", govde % "/usr/bin/x")), [])

    def test_drop_in_de_bakilir(self):
        ek = ("x.service.d/10.conf", "[Service]\nEnvironment=MAESTRO_C=1\n")
        self.assertEqual(yanlis_yerler(("x.service", "ExecStart=maestro-secret run -- \\\n  x\n"), [ek]), ["x.service.d/10.conf:MAESTRO_C"])
        sifir = ("x.service.d/20.conf", "ExecStart=\nExecStart=/usr/bin/x\n")
        self.assertEqual(yanlis_yerler(("x.service", "ExecStart=maestro-secret run -- x\n"), [ek, sifir]), [])


@unittest.skipUnless(os.path.isdir(os.path.join(DEPO, "sunucu", "pi", "systemd")), "depo dışında: birim dosyaları yok")
class Birimler(unittest.TestCase):
    def test_sarmali_birimde_ayar_ortamdan_verilmez(self):
        def oku(y):
            with open(y, encoding="utf-8") as f:
                return os.path.relpath(y, DEPO).replace(os.sep, "/"), f.read()

        yollar = sorted({y for k in KALIPLAR for y in glob.glob(os.path.join(DEPO, *k.split("/")), recursive=True)})
        self.assertGreater(len(yollar), 10)
        bugun = {x for y in yollar for x in yanlis_yerler(oku(y), [oku(e) for e in sorted(glob.glob(glob.escape(y) + ".d/*.conf"))])}
        self.assertEqual(sorted(bugun - BEKLEYEN), [], "değer ops.env'e yazılır; servis ayar.al ile okur ya da calistir verir")
        if BEKLEYEN:
            biten = sorted(BEKLEYEN - bugun)
            warnings.warn("sarmalı birimde ortamdan verilen %d ayar bekliyor%s" % (len(BEKLEYEN & bugun), "; düzelmiş, BEKLEYEN'den silinmeli: " + ", ".join(biten) if biten else ""))


if __name__ == "__main__":
    unittest.main()
