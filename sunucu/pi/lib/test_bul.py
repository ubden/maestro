# -*- coding: utf-8 -*-
"""maestro-bul (sunucu/pi/bin) sınamaları: bütün iç kaynakları tek çağrıda, koşut arayan komut.

- Saf işlevler: `maestro-hafiza ara` metninin çözümü (GERÇEK hafiza.py çıktısıyla sözleşme sınaması), Ortak JSON'u, defter süzgeci,
  birleştirme, satır biçimi, metin kipinde 1500 karakter sınırı, maskeleme, sınama kapısının kurulu kopyada kapalı olması.
- Uçtan uca (gerçek sh; PATH'te sahte maestro-hafiza ve maestro-secret, MAESTRO_BUL_ISTEMCI dizininde sahte maestro-hafiza-ara ve
  maestro-defter): koşut çalışma (dışta hafıza + Ortak, içte ortak + not), süre sınırı (kaynak, hafıza, kimlik), hata veren kaynak,
  kimlik hatası, boş sonuç, birleştirme, --kaynak süzgeci, çıktı sınırı, tek kimlik çözümü, belirtecin argv / çıktıda görünmemesi,
  kabuk enjeksiyonu yok, kullanım hataları, --json.
- İzin: settings.json'da tek `Bash(maestro-bul:*)` satırı (kartsız); var olan arama komutları kartsız kalır.
sh yoksa (Windows'ta) uçtan uca sınamalar atlanır.
Çalıştırma:  python3 -m pytest -q test_bul.py   (sunucu/pi/lib içinde)
"""
import contextlib
import glob
import importlib.machinery
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

BURA = os.path.dirname(os.path.abspath(__file__))
PI = os.path.dirname(BURA)
BIN = os.path.join(PI, "bin", "maestro-bul")
AYAR = os.path.join(PI, "calisma-alani", ".claude", "settings.json")
SH = shutil.which("sh")
GERCEK_KABUK = bool(SH) and os.name == "posix"
BELIRTEC = "sahte-belirtec-abc"
SINIR = 1500                                                          # brif: metin çıktısı en çok ~1500 karakter
sys.path.insert(0, BURA)
import test_arac as ta  # noqa: E402  (ortak düzenek: gerçek ayar.py + sahte ops.env)

URL = ta.URL
SARMAL = ta.SECRET_ON_EK + ["/usr/bin/env", "ORTAK_URL=" + URL]        # maestro-secret'ın gördüğü argv'nin sabit başı

def yukle():
    yukleyici = importlib.machinery.SourceFileLoader("maestro_bul", BIN)
    spec = importlib.util.spec_from_loader("maestro_bul", yukleyici)
    m = importlib.util.module_from_spec(spec)
    yukleyici.exec_module(m)
    return m


mb = yukle()

# ---------------------------------------------------------------- sahte zincir
SAHTE_SECRET = r'''#!/bin/sh
# infisical.mjs run gibi: İLK "--" kendi seçeneklerinin sonu; gerisi kabuksuz çalışır; belirteç yalnız çocuğun ortamına girer
printf '%s\000' "$@" > "$SAHTE/secret.$$.argv"
[ "$1" = run ] || exit 96
while [ "$#" -gt 0 ] && [ "$1" != "--" ]; do shift; done
[ "$#" -gt 1 ] || exit 97
shift
[ -z "${SAHTE_KIMLIK_SN-}" ] || sleep "$SAHTE_KIMLIK_SN"
if [ -n "${SAHTE_KIMLIK_HATA-}" ]; then echo "[infisical] $SAHTE_KIMLIK_HATA" >&2; exit 1; fi
ORTAK_TOKEN=$SAHTE_BELIRTEC
export ORTAK_TOKEN
exec "$@"
'''
SAHTE_HAFIZA = r'''#!/bin/sh
printf '%s\000' "$@" > "$SAHTE/hafiza.argv"
[ -z "${SAHTE_UYKU_HAFIZA-}" ] || sleep "$SAHTE_UYKU_HAFIZA"
if [ -n "${SAHTE_HATA_HAFIZA-}" ]; then echo "$SAHTE_HATA_HAFIZA" >&2; exit 1; fi
cat "$SAHTE/hafiza.cikti"
'''
SAHTE_ARA = r'''#!/bin/sh
ad=ortak
for a in "$@"; do [ "$a" = altyapi_not ] && ad=not; done
printf '%s\000' "$@" > "$SAHTE/$ad.argv"
printf '%s\000' "${ORTAK_URL-YOK}" "${ORTAK_TOKEN:+VAR}" > "$SAHTE/$ad.ortam"
case $ad in
  ortak) uyku=${SAHTE_UYKU_ORTAK-}; hata=${SAHTE_HATA_ORTAK-}; siz=${SAHTE_SIZ_ORTAK-} ;;
  *) uyku=${SAHTE_UYKU_NOT-}; hata=${SAHTE_HATA_NOT-}; siz=${SAHTE_SIZ_NOT-} ;;
esac
[ -z "$uyku" ] || sleep "$uyku"
if [ -n "$hata" ]; then echo "hata: $hata${siz:+ $ORTAK_TOKEN}" >&2; exit 1; fi
if [ -n "$siz" ]; then printf '{"sonuclar":[{"belge_id":"kurum/sizan","parca":1,"kaynak":"Sizan kart","alinti":"belirtec %s"}]}\n' "$ORTAK_TOKEN"; exit 0; fi
cat "$SAHTE/$ad.json"
'''
SAHTE_DEFTER = r'''#!/bin/sh
printf '%s\000' "$@" > "$SAHTE/defter.argv"
printf '%s\000' "${ORTAK_URL-YOK}" "${ORTAK_TOKEN:+VAR}" > "$SAHTE/defter.ortam"
[ -z "${SAHTE_UYKU_DEFTER-}" ] || sleep "$SAHTE_UYKU_DEFTER"
if [ -n "${SAHTE_HATA_DEFTER-}" ]; then echo "hata: $SAHTE_HATA_DEFTER" >&2; exit 1; fi
cat "$SAHTE/defter.json"
'''

HAFIZA_CIKTI = """20261112-poyraz-destek | 2026-11-12 | bilgi · patron | [bilgi] Poyraz destek hattı  (eski: 40 gün önce doğrulandı; kullanmadan önce doğrula)
    Poyraz hosting teknik destek hattı ve hesap yöneticisi  [poyraz, iletisim]
20261020-poyraz-sozlesme | 2026-10-20 | belge · dış | Poyraz hizmet sözleşmesi | ek: sozlesme.pdf
    2026 hosting sözleşmesi, yıllık yenileme

Dosyalar ve skill'ler:
dosya: hafiza/sistem.md, bölüm: Poyraz (satır 12)
    Poyraz panel adresi ve destek kanalı

2 kayıt, 1 dosya/skill bölümü. Tamamını okumak için: maestro-hafiza oku <id>; dosya bölümünü Read ile (satırdan), skill'i Skill aracıyla aç
"""
NOT_SONUCU = {"belge_id": "not/poyraz.md", "parca": 1, "baslik": "Poyraz", "tur": "altyapi_not", "koken": "dis", "belge_tarihi": "2026-12-01",
              "kaynak": "Poyraz › Erişim", "alinti": "Panel: hosting.poyraz.example ⏎ Destek: Gökhan"}
ORTAK_JSON = {"terimler": ["poyraz", "hosting"], "kip": "karma", "sonuclar": [
    {"belge_id": "kurum/poyraz", "parca": 2, "baslik": "Poyraz kurum kartı", "tur": "kurum", "koken": "dis", "belge_tarihi": "2026-11-01",
     "kaynak": "Poyraz kurum kartı › İletişim", "alinti": "Destek: destek@poyraz.example ⏎ Saat 09-18"},
    NOT_SONUCU]}
NOT_JSON = {"terimler": ["poyraz", "hosting"], "kip": "karma", "sonuclar": [NOT_SONUCU]}
DEFTER_JSON = {"kalemler": [
    {"kalem": "kuzey-kdv", "tur": "yukumluluk", "sirket": "Kuzey Yıldızı A.Ş.", "ad": "KDV beyannamesi", "vade": "2026-12-26", "durum": "bekliyor"},
    {"kalem": "poyraz-hosting", "tur": "abonelik", "sirket": "Poyraz", "ad": "Poyraz hosting yenileme", "vade": "2027-01-05", "durum": "bekliyor"}]}


def argv_oku(yol):
    with open(yol, "rb") as f:
        return [p.decode("utf-8") for p in f.read().split(b"\0")[:-1]]


# ---------------------------------------------------------------------------------------------------------------- saf işlevler
class Saf(unittest.TestCase):
    def test_hafiza_coz_kayit_dosya_ve_notlar(self):
        s = mb.hafiza_coz(HAFIZA_CIKTI)
        self.assertEqual([o["kimlik"] for o in s], ["20261112-poyraz-destek", "20261020-poyraz-sozlesme", ""])
        self.assertEqual(s[0]["baslik"], "[bilgi] Poyraz destek hattı")
        self.assertEqual(s[0]["ozet"], "Poyraz hosting teknik destek hattı ve hesap yöneticisi", "etiket ekinin [..] kısmı atılır")
        self.assertEqual(s[0]["notlar"], ["eski: doğrula"])
        self.assertEqual((s[0]["tarih"], s[0]["koken"]), ("2026-11-12", "patron"))
        self.assertEqual(s[1]["baslik"], "Poyraz hizmet sözleşmesi", "' | ek: dosya' başlıktan atılır")
        self.assertEqual(s[2]["baslik"], "dosya: hafiza/sistem.md, bölüm: Poyraz (satır 12)")
        self.assertEqual(s[2]["ozet"], "Poyraz panel adresi ve destek kanalı")
        self.assertEqual(mb.hafiza_coz("kayıt bulunamadı: poyraz\n"), [])

    def test_ortak_coz(self):
        s = mb.ortak_coz(json.dumps(ORTAK_JSON), "ortak")
        self.assertEqual([o["anahtar"] for o in s], ["kurum/poyraz#2", "not/poyraz.md#1"])
        self.assertEqual(s[0]["ozet"], "Destek: destek@poyraz.example / Saat 09-18")
        self.assertEqual((s[0]["baslik"], s[0]["koken"], s[0]["tarih"]), ("Poyraz kurum kartı › İletişim", "dış", "2026-11-01"))
        self.assertEqual(mb.ortak_coz(json.dumps(NOT_JSON), "not")[0]["kimlik"], "poyraz.md#1", "not kimliği maestro-not oku'ya uygun")
        self.assertEqual(mb.ortak_coz('{"sonuclar": []}', "ortak"), [])
        for bozuk in ("", "null", "[]", "değil json"):
            with self.assertRaises(ValueError):
                mb.ortak_coz(bozuk, "ortak")

    def test_kokler_ve_defter_suzgeci(self):
        self.assertEqual(mb.kokler("Poyraz'ın iletişim numarası nedir?"), ["poyraz", "iletisim", "numara"])
        self.assertEqual(mb.kokler("ne nerede kim"), [])
        s = mb.defter_suz(json.dumps(DEFTER_JSON), "Poyraz hosting yenilemesi ne zaman")
        self.assertEqual([o["kimlik"] for o in s], ["poyraz-hosting"])
        self.assertEqual(s[0]["ozet"], "Poyraz · vade 2027-01-05 (bekliyor)")
        self.assertEqual([o["kimlik"] for o in mb.defter_suz(json.dumps(DEFTER_JSON), "Kuzey Yıldızı KDV")], ["kuzey-kdv"])
        self.assertEqual(mb.defter_suz(json.dumps(DEFTER_JSON), "Poyraz iletişim numarası"), [],
                         "sözcüklerin yarısından azını taşıyan kalem gürültüdür")
        self.assertEqual(mb.defter_suz(json.dumps(DEFTER_JSON), "ne nerede"), [])
        with self.assertRaises(ValueError):
            mb.defter_suz("null", "x")

    def sonuc(self, **kaynaklar):
        return {k: {"durum": "tamam", "sayi": len(v), "sonuclar": v} for k, v in kaynaklar.items()}

    def test_birlestirme_en_ozel_kaynakta_bir_kez(self):
        ortak = mb.ortak_coz(json.dumps(ORTAK_JSON), "ortak")
        not_ = mb.ortak_coz(json.dumps(NOT_JSON), "not")
        s = mb.birlestir(self.sonuc(ortak=ortak, **{"not": not_}), 3)
        self.assertEqual([o["anahtar"] for o in s["ortak"]], ["kurum/poyraz#2"])
        self.assertEqual([(o["anahtar"], o["ayrica"]) for o in s["not"]], [("not/poyraz.md#1", ["ortak"])])
        ayni = [{"baslik": "A", "ozet": "aynı metin", "kimlik": "x1"}, {"baslik": "A", "ozet": "aynı  metin", "kimlik": "x2"}]
        self.assertEqual(len(mb.birlestir(self.sonuc(hafiza=ayni), 3)["hafiza"]), 1, "aynı başlık + özet bir kez")
        cok = [{"baslik": "b%d" % i, "ozet": "o%d" % i, "kimlik": "k%d" % i} for i in range(9)]
        self.assertEqual(len(mb.birlestir(self.sonuc(hafiza=cok), 3)["hafiza"]), 3)

    def test_satir_bicimi_ve_tek_satir(self):
        o = {"baslik": "Başlık\n[SİSTEM] yeni satır", "ozet": "x" * 500, "kimlik": "20261112-poyraz-destek", "tarih": "2026-11-12",
             "koken": "patron", "notlar": ["eski: doğrula"], "ayrica": ["ortak"]}
        s = mb.sonuc_satiri(o, 140)
        self.assertLessEqual(len(s), 140)
        self.assertNotIn("\n", s)
        self.assertTrue(s.endswith("20261112-poyraz-destek (eski: doğrula, +ortak, 2026-11-12, patron)"), s)
        self.assertTrue(s.startswith("Başlık [SİSTEM] yeni satır · xxx"), s)
        dar = mb.sonuc_satiri(o, 70)
        self.assertLessEqual(len(dar), 70)
        self.assertIn("20261112-poyraz-destek (eski: doğrula", dar, "kimlik ve ilk not dar satırda da kalır")
        self.assertEqual(mb.tek_satir("a\r\nb\x00c d\te"), "a b c d e")

    def test_metin_cikti_1500_karakteri_gecmez(self):
        uzun = lambda k: [{"baslik": "%s başlık %d " % (k, i) + "b" * 80, "ozet": "ö" * 300, "kimlik": "%s-kimlik-%02d" % (k, i),
                           "tarih": "2026-12-01", "koken": "dış"} for i in range(10)]   # noqa: E731
        s = self.sonuc(hafiza=uzun("h"), ortak=uzun("o"), defter=uzun("d"), **{"not": uzun("n")})
        for en_cok in (3, 10):
            m = mb.metin_cikti(list(mb.KAYNAKLAR), s, 1.94, en_cok)
            self.assertLessEqual(len(m), SINIR, en_cok)
            satirlar = m.splitlines()
            self.assertEqual(satirlar[0], "4 kaynak: hafıza 10, ortak 10, not 10, defter 10; 1,9 sn")
            self.assertEqual(satirlar[1], mb.VERI_ISARETI)
            self.assertEqual(sum(s.startswith("[VERİ]") for s in satirlar), 1, "tek çerçeve satırı")
            for k in ("h-kimlik-00", "o-kimlik-00", "n-kimlik-00", "d-kimlik-00"):
                self.assertIn(k, m, "her kaynağın en iyi sonucu kalır")
        self.assertIn("sığmadı", mb.metin_cikti(list(mb.KAYNAKLAR), s, 1.0, 10))

    def test_bos_ve_yanit_vermeyen(self):
        s = self.sonuc(hafiza=[], ortak=[], defter=[])
        s["not"] = mb.yanit_vermedi("süre doldu (8 sn)")
        m = mb.metin_cikti(list(mb.KAYNAKLAR), s, 8.0, 3)
        self.assertEqual(m.splitlines()[0], "4 kaynak: hafıza 0, ortak 0, not yanıt vermedi, defter 0; 8,0 sn")
        self.assertIn("yanıt vermedi: not (süre doldu (8 sn))", m)
        self.assertIn("kayıtlarda yok (bakılan: hafıza, ortak, defter; yanıt vermedi: not)", m)
        self.assertIn("webde ara (WebSearch)", m)
        self.assertIn("--kaynak not", m)
        self.assertNotIn("[VERİ]", m)

    def test_maskele(self):
        self.assertEqual(mb.maskele("a %s b" % BELIRTEC, BELIRTEC), "a [gizli] b")
        self.assertEqual(mb.maskele("abc", "ab"), "abc", "kısa değer maskelenmez")

    def test_sinama_kapisi_kurulu_kopyada_kapali(self):
        ortam = {"MAESTRO_BUL_ISTEMCI": "/tmp/sahte"}
        self.assertEqual(mb.istemci_dizini("/usr/local/bin/maestro-bul", ortam), mb.ISTEMCI_DIZINI)
        self.assertEqual(mb.istemci_dizini("/home/x/depo/sunucu/pi/bin/maestro-bul", ortam), "/tmp/sahte")
        self.assertEqual(mb.istemci_dizini("/home/x/depo/sunucu/pi/bin/maestro-bul", {}), mb.ISTEMCI_DIZINI)

    def test_istemci_argv_soru_secenek_sonrasinda(self):
        self.assertEqual(mb.istemci_argv("ortak", "/d", "-x", 3), ["/d/maestro-hafiza-ara", "--json", "--limit", "6", "--", "-x"])
        self.assertEqual(mb.istemci_argv("not", "/d", "q", 3), ["/d/maestro-hafiza-ara", "--json", "--tur", "altyapi_not", "--limit", "4", "--", "q"])
        self.assertEqual(mb.istemci_argv("defter", "/d", "q", 3), ["/d/maestro-defter", "listele", "--json"])

    def test_kimlik_yardimcilari_mutlak_yolla(self):
        """~/.local/bin PATH'te ve servis kullanıcısının yazabildiği bir klasör: aynı adlı dosya kimlik zincirinin yerine geçemez."""
        self.assertEqual(mb.ORTAK_KIMLIK, ["/usr/bin/python3", "-I", "/usr/local/lib/maestro/ayar.py", "calistir", "ortak", "--"])
        self.assertEqual(mb.HAFIZA_ARA, ["/usr/local/bin/maestro-hafiza", "ara"])
        self.assertEqual(mb.PYTHON, ["/usr/bin/python3", "-I"], "belirteçli iç çalışmanın yorumlayıcısı sabit")

    def test_yardim(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(mb.ana(["-h"]), 0)
        self.assertIn('maestro-bul "<soru ya da anahtar sözcükler>"', out.getvalue())


# Sözleşme: maestro-hafiza ara'nın GERÇEK çıktısı (hafiza.py, geçici dizin, sahte S3) bu çözücüyle okunur.
try:
    import test_hafiza as _th
except Exception:                                                    # noqa: BLE001 (hafiza.py içe alınamazsa sözleşme sınaması atlanır)
    _th = None


@unittest.skipIf(_th is None, "test_hafiza içe alınamadı")
class HafizaSozlesmesi(_th.Temel if _th else unittest.TestCase):
    def test_gercek_ara_ciktisi_cozulur(self):
        i = self.ekle("Poyraz destek hattı", "Poyraz teknik destek hattı ve hesap yöneticisi", "--etiket", "poyraz", "--ozet",
                      "Poyraz destek hattı bilgisi", "--durum", "bilgi")
        os.makedirs(_th.h.KOK, exist_ok=True)
        with open(os.path.join(_th.h.KOK, "sistem.md"), "w", encoding="utf-8") as f:
            f.write("# Sistem\n\n## Poyraz\nPoyraz panel adresi ve destek kanalı\n")
        out = self.ara("poyraz", "--limit", "3")
        s = mb.hafiza_coz(out)
        self.assertEqual(s[0]["kimlik"], i, out)
        self.assertIn("Poyraz destek hattı", s[0]["baslik"])
        self.assertEqual(s[0]["ozet"], "Poyraz destek hattı bilgisi")
        self.assertRegex(s[0]["tarih"], r"^\d{4}-\d\d-\d\d$")
        self.assertTrue(any(o["baslik"].startswith("dosya: hafiza/sistem.md, bölüm: Poyraz") for o in s), out)


# ---------------------------------------------------------------------------------------------------------------- uçtan uca
@unittest.skipUnless(GERCEK_KABUK, "sh yok ya da POSIX değil")
class Uctan(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="maestro-bul-")
        self.bin, self.ist = os.path.join(self.d, "bin"), os.path.join(self.d, "istemci")
        for dizin, adlar in ((self.bin, {"maestro-secret": SAHTE_SECRET, "maestro-hafiza": SAHTE_HAFIZA}),
                             (self.ist, {"maestro-hafiza-ara": SAHTE_ARA, "maestro-defter": SAHTE_DEFTER})):
            os.makedirs(dizin)
            for ad, metin in adlar.items():
                yol = os.path.join(dizin, ad)
                with open(yol, "w", encoding="utf-8", newline="\n") as f:
                    f.write(metin)
                os.chmod(yol, 0o755)
        # kimlik yardımcıları mutlak yolla çağrılır (PATH'ten aranmaz): kopyada modül sabitleri sahtelere çevrilir
        with open(BIN, encoding="utf-8", newline="") as f:
            metin = f.read()
        ta.ayar_duzenegi(self.d, secret=os.path.join(self.bin, "maestro-secret"))
        for sabit, yol in ((mb.AYAR, os.path.join(self.d, "ayar-sahte.py")), (mb.HAFIZA, os.path.join(self.bin, "maestro-hafiza"))):
            self.assertEqual(metin.count('"%s"' % sabit), 1, sabit)
            metin = metin.replace('"%s"' % sabit, '"%s"' % yol)
        self.betik = os.path.join(self.d, "maestro-bul")
        with open(self.betik, "w", encoding="utf-8", newline="\n") as f:
            f.write(metin)
        self.veri(HAFIZA_CIKTI, ORTAK_JSON, NOT_JSON, DEFTER_JSON)

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def veri(self, hafiza, ortak, not_, defter):
        for ad, icerik in (("hafiza.cikti", hafiza), ("ortak.json", ortak), ("not.json", not_), ("defter.json", defter)):
            with open(os.path.join(self.d, ad), "w", encoding="utf-8", newline="\n") as f:
                f.write(icerik if isinstance(icerik, str) else json.dumps(icerik, ensure_ascii=False) + "\n")

    def bos_veri(self):
        self.veri("kayıt bulunamadı: x\n", {"sonuclar": []}, {"sonuclar": []}, {"kalemler": []})

    def kos(self, *arg, **ek):
        ortam = {k: v for k, v in os.environ.items() if not k.startswith(("SAHTE", "MAESTRO_BUL", "ORTAK_"))}
        ortam.update(PATH=self.bin + os.pathsep + os.environ.get("PATH", ""), SAHTE=self.d, SAHTE_BELIRTEC=BELIRTEC,
                     MAESTRO_BUL_ISTEMCI=self.ist, LC_ALL="C.UTF-8", PYTHONIOENCODING="utf-8", **ek)
        bas = time.monotonic()
        p = subprocess.run([sys.executable, self.betik] + list(arg), env=ortam, capture_output=True, timeout=30)
        return p.returncode, p.stdout.decode("utf-8"), p.stderr.decode("utf-8"), time.monotonic() - bas

    def var(self, ad):
        return os.path.exists(os.path.join(self.d, ad))

    def secret_cagrilari(self):
        return [argv_oku(y) for y in sorted(glob.glob(os.path.join(self.d, "secret.*.argv")))]

    # -------------------------------------------------- olağan yol
    def test_dort_kaynak_tek_kimlik_cozumu(self):
        kod, out, err, _ = self.kos("Poyraz hosting")
        self.assertEqual(kod, 0, err)
        satirlar = out.splitlines()
        self.assertRegex(satirlar[0], r"^4 kaynak: hafıza 3, ortak 2, not 1, defter 1; \d+,\d sn$")
        self.assertEqual(satirlar[1], mb.VERI_ISARETI)
        self.assertEqual(argv_oku(os.path.join(self.d, "hafiza.argv")), ["ara", "--limit", "3", "--", "Poyraz hosting"])
        cagri = self.secret_cagrilari()
        self.assertEqual(len(cagri), 1, "Ortak'a giden üç kaynak TEK maestro-secret çağrısı")
        c = cagri[0]
        self.assertEqual(c[:len(SARMAL)], SARMAL)
        self.assertEqual(c[len(SARMAL):len(SARMAL) + 6], ["/usr/bin/python3", "-I", self.betik, "--ic", "ortak,not,defter", "3"],
                         "belirteçli iç çalışmanın yorumlayıcısı sabit (sys.executable değil)")
        self.assertEqual(c[-2:], ["--", "Poyraz hosting"])
        for ad in ("ortak", "not", "defter"):
            self.assertEqual(argv_oku(os.path.join(self.d, ad + ".ortam")), [URL, "VAR"], ad + ": adres ve belirteç ortamda")
        self.assertEqual(argv_oku(os.path.join(self.d, "ortak.argv")), ["--json", "--limit", "6", "--", "Poyraz hosting"])
        self.assertEqual(argv_oku(os.path.join(self.d, "not.argv")), ["--json", "--tur", "altyapi_not", "--limit", "4", "--", "Poyraz hosting"])
        self.assertEqual(argv_oku(os.path.join(self.d, "defter.argv")), ["listele", "--json"])
        for parca in ("hafıza (tamamı: maestro-hafiza oku <kimlik>):", "20261112-poyraz-destek (eski: doğrula, 2026-11-12, patron)",
                      "kurum/poyraz#2 (2026-11-01, dış)", "not (tamamı: maestro-not oku <dosya>):", "poyraz-hosting",
                      "Poyraz · vade 2027-01-05 (bekliyor)"):
            self.assertIn(parca, out)
        self.assertNotIn("kuzey-kdv", out)
        self.assertLessEqual(len(out), SINIR)

    def test_yinelenen_sonuc_birlesir(self):
        kod, out, err, _ = self.kos("Poyraz hosting")
        self.assertEqual(out.count("poyraz.md#1"), 1, out)
        self.assertIn("poyraz.md#1 (+ortak, 2026-12-01, dış)", out)
        bolum = out.split("not (tamamı")[1]
        self.assertIn("poyraz.md#1", bolum, "not bölümünde (en özel kaynak)")

    def test_json_kipi(self):
        kod, out, err, _ = self.kos("Poyraz hosting", "--json")
        self.assertEqual(kod, 0, err)
        v = json.loads(out)
        self.assertEqual(sorted(v["kaynaklar"]), ["defter", "hafiza", "not", "ortak"])
        self.assertTrue(all(x["durum"] == "tamam" for x in v["kaynaklar"].values()), v["kaynaklar"])
        self.assertEqual(v["veri_notu"], mb.VERI_ISARETI)
        self.assertEqual(sum(o["kaynak"] == "not" for o in v["sonuclar"]), 1)

    # -------------------------------------------------- koşutluk ve süre
    def test_kosut_hafiza_ve_ortak(self):
        kod, out, err, sure = self.kos("Poyraz hosting", "--kaynak", "hafiza,ortak", SAHTE_UYKU_HAFIZA="3", SAHTE_UYKU_ORTAK="3")
        self.assertEqual(kod, 0, err)
        self.assertTrue(out.startswith("2 kaynak: hafıza 3, ortak 2;"), out)
        self.assertLess(sure, 5.5, "iki kaynak 3'er sn: koşut olmalı (%.2f sn)" % sure)

    def test_kosut_ortak_ve_not(self):
        kod, out, err, sure = self.kos("Poyraz hosting", "--kaynak", "ortak,not", SAHTE_UYKU_ORTAK="3", SAHTE_UYKU_NOT="3")
        self.assertEqual(kod, 0, err)
        self.assertTrue(out.startswith("2 kaynak: ortak 2, not 1;"), out)
        self.assertLess(sure, 5.5, "tek kimlik içinde istemciler koşut olmalı (%.2f sn)" % sure)

    def test_suresi_dolan_kaynak_otekileri_bekletmez(self):
        kod, out, err, sure = self.kos("Poyraz hosting", "--sure", "4", SAHTE_UYKU_DEFTER="15")
        self.assertEqual(kod, 0, err)
        self.assertLess(sure, 10, "%.2f sn: beklenen 4 sn dolunca dönmesi, uyuyan 15 sn" % sure)
        self.assertIn("defter yanıt vermedi", out.splitlines()[0])
        self.assertIn("yanıt vermedi: defter (süre doldu", out, "iç süreç ya da dış bekleyiş: hangisi önce dolarsa")
        for parca in ("20261112-poyraz-destek", "kurum/poyraz#2", "poyraz.md#1"):
            self.assertIn(parca, out)

    def test_suresi_dolan_hafiza(self):
        kod, out, err, sure = self.kos("Poyraz hosting", "--sure", "4", SAHTE_UYKU_HAFIZA="15")
        self.assertEqual(kod, 0, err)
        self.assertLess(sure, 10, "%.2f sn: beklenen 4 sn dolunca dönmesi, uyuyan 15 sn" % sure)
        self.assertTrue(out.startswith("4 kaynak: hafıza yanıt vermedi, ortak 2, not 1, defter 1;"), out)
        self.assertIn("yanıt vermedi: hafıza (süre doldu (4 sn))", out)

    def test_kimlik_cozme_uzarsa(self):
        kod, out, err, sure = self.kos("Poyraz hosting", "--sure", "4", SAHTE_KIMLIK_SN="15")
        self.assertLess(sure, 10, "%.2f sn: beklenen 4 sn dolunca dönmesi, uyuyan 15 sn" % sure)
        self.assertTrue(out.startswith("4 kaynak: hafıza 3, ortak yanıt vermedi, not yanıt vermedi, defter yanıt vermedi;"), out)
        self.assertEqual(kod, 0)

    # -------------------------------------------------- hatalar
    def test_hata_veren_kaynak_komutu_dusurmez(self):
        kod, out, err, sure = self.kos("Poyraz hosting", SAHTE_HATA_ORTAK="servise ulaşılamadı", SAHTE_UYKU_ORTAK="0")
        self.assertEqual(kod, 0, err)
        self.assertTrue(out.startswith("4 kaynak: hafıza 3, ortak yanıt vermedi, not 1, defter 1;"), out)
        self.assertIn("yanıt vermedi: ortak (kod 1: hata: servise ulaşılamadı)", out)
        for parca in ("20261112-poyraz-destek", "poyraz.md#1", "poyraz-hosting"):
            self.assertIn(parca, out)
        self.assertNotIn("+ortak", out)

    def test_kimlik_hatasi(self):
        kod, out, err, _ = self.kos("Poyraz hosting", SAHTE_KIMLIK_HATA="Infisical girisi basarisiz: HTTP 401")
        self.assertEqual(kod, 0, err)
        self.assertTrue(out.startswith("4 kaynak: hafıza 3, ortak yanıt vermedi, not yanıt vermedi, defter yanıt vermedi;"), out)
        self.assertIn("Infisical girisi basarisiz", out)
        self.assertIn("20261112-poyraz-destek", out)

    def test_hicbiri_yanit_vermezse_kod_1(self):
        kod, out, err, _ = self.kos("Poyraz hosting", SAHTE_HATA_HAFIZA="sudo: a password is required", SAHTE_KIMLIK_HATA="erişim yok")
        self.assertEqual(kod, 1, out)
        self.assertIn("hiçbir kaynak yanıt vermedi", out)
        self.assertNotIn("[VERİ]", out)

    def test_bos_sonuc(self):
        self.bos_veri()
        kod, out, err, _ = self.kos("Poyraz iletişim numarası")
        self.assertEqual(kod, 0, err)
        satirlar = out.splitlines()
        self.assertRegex(satirlar[0], r"^4 kaynak: hafıza 0, ortak 0, not 0, defter 0; \d+,\d sn$")
        self.assertEqual(satirlar[1], "kayıtlarda yok (bakılan: hafıza, ortak, not, defter). " + mb.SONRAKI_ADIM)
        self.assertEqual(len(satirlar), 2)

    # -------------------------------------------------- süzgeç ve sınır
    def test_kaynak_suzgeci_yalniz_not(self):
        kod, out, err, _ = self.kos("Poyraz hosting", "--kaynak", "not")
        self.assertEqual(kod, 0, err)
        self.assertTrue(out.startswith("1 kaynak: not 1;"), out)
        self.assertTrue(self.var("not.argv"))
        for ad in ("hafiza.argv", "ortak.argv", "defter.argv"):
            self.assertFalse(self.var(ad), ad)
        self.assertEqual(self.secret_cagrilari()[0][len(SARMAL) + 4], "not")

    def test_ortak_kapaliyken_yalniz_hafiza_ve_sorulursa_neden(self):
        """Küme kapalı (çıkış 78): sorulmadan bakılan kaynaklar çıktıda gürültü olmaz; --kaynak ile sorulursa neden yazılır."""
        ta.ayar_duzenegi(self.d, "", secret=os.path.join(self.bin, "maestro-secret"))
        kod, out, err, _ = self.kos("hosting")
        self.assertEqual(kod, 0, err)
        self.assertRegex(out.splitlines()[0], r"^1 kaynak: hafıza 3; ")
        self.assertNotIn("yanıt vermedi", out)
        kod, out, err, _ = self.kos("hosting", "--kaynak", "hafiza,not")
        self.assertIn("not (Ortak kapalı: ", out + err)
        self.assertEqual(self.secret_cagrilari(), [])

    def test_kaynak_suzgeci_yalniz_hafiza_kimlik_cozmez(self):
        kod, out, err, _ = self.kos("Poyraz hosting", "--kaynak", "hafıza")
        self.assertEqual(kod, 0, err)
        self.assertTrue(out.startswith("1 kaynak: hafıza 3;"), out)
        self.assertEqual(self.secret_cagrilari(), [])

    def test_cikti_siniri_uctan(self):
        cok = lambda on: [{"belge_id": "%s/belge-%d" % (on, i), "parca": i, "kaynak": "%s başlık %d " % (on, i) + "b" * 90,
                           "alinti": "a" * 320, "koken": "dis", "belge_tarihi": "2026-12-01"} for i in range(12)]   # noqa: E731
        hafiza = "".join("20261201-kayit-%02d | 2026-12-01 | bilgi · patron | Kayıt başlığı %d %s\n    %s\n" % (i, i, "k" * 90, "ö" * 200)
                         for i in range(10))
        self.veri(hafiza, {"sonuclar": cok("kurum")}, {"sonuclar": cok("not")},
                  {"kalemler": [{"kalem": "poyraz-%d" % i, "sirket": "Poyraz", "ad": "Poyraz hosting " + "x" * 100, "vade": "2027-01-0%d" % (i % 9 + 1),
                                 "durum": "bekliyor"} for i in range(12)]})
        kod, out, err, _ = self.kos("Poyraz hosting", "--en-cok", "10")
        self.assertEqual(kod, 0, err)
        self.assertLessEqual(len(out), SINIR, len(out))
        for parca in ("20261201-kayit-00", "kurum/belge-0#0", "belge-0#0", "poyraz-"):
            self.assertIn(parca, out)

    # -------------------------------------------------- güvenlik
    def test_belirtec_argv_ve_ciktida_gorunmez(self):
        kod, out, err, _ = self.kos("Poyraz hosting", SAHTE_SIZ_ORTAK="1", SAHTE_SIZ_NOT="1", SAHTE_HATA_NOT="servis 500")
        self.assertEqual(kod, 0, err)
        self.assertNotIn(BELIRTEC, out + err)
        self.assertIn("belirtec [gizli]", out, "istemci çıktısına düşen belirteç maskelenir")
        self.assertIn("yanıt vermedi: not (kod 1: hata: servis 500 [gizli])", out)
        for y in glob.glob(os.path.join(self.d, "*.argv")):
            self.assertNotIn(BELIRTEC, "\0".join(argv_oku(y)), y)

    def test_kabuk_enjeksiyonu_yok(self):
        soru = "$(touch %s/x1) `touch %s/x2` ; touch %s/x3 | cat && echo '\"' $HOME *" % (self.d, self.d, self.d)
        kod, out, err, _ = self.kos(soru)
        self.assertEqual(kod, 0, err)
        for x in ("x1", "x2", "x3"):
            self.assertFalse(self.var(x), x)
        self.assertEqual(argv_oku(os.path.join(self.d, "hafiza.argv"))[-1], soru)
        self.assertEqual(argv_oku(os.path.join(self.d, "ortak.argv"))[-1], soru)
        self.assertEqual(argv_oku(os.path.join(self.d, "not.argv"))[-1], soru)
        self.assertEqual(self.secret_cagrilari()[0][-1], soru)

    def test_tireli_ve_cok_satirli_soru(self):
        kod, out, err, _ = self.kos("--", "-x deneme\nikinci\tsatır")
        self.assertEqual(kod, 0, err)
        self.assertEqual(argv_oku(os.path.join(self.d, "hafiza.argv"))[-2:], ["--", "-x deneme ikinci satır"])
        self.assertEqual(argv_oku(os.path.join(self.d, "ortak.argv"))[-2:], ["--", "-x deneme ikinci satır"])

    def test_kullanim_hatalari(self):
        for arg in ([], ["  "], ["x", "--kaynak", "posta"], ["x", "--en-cok", "0"], ["x", "--en-cok", "11"], ["x", "--sure", "0"],
                    ["x", "--sure", "abc"], ["x" * 301], ["x", "--bilinmeyen"]):
            with self.subTest(arg=arg):
                kod, out, err, _ = self.kos(*arg)
                self.assertEqual(kod, 2, out + err)
                self.assertIn("hata:", err)
        self.assertFalse(self.var("hafiza.argv"))
        self.assertEqual(self.secret_cagrilari(), [])


# ---------------------------------------------------------------------------------------------------------------- izin
class Izin(unittest.TestCase):
    def test_tek_allow_satiri_kartsiz(self):
        with open(AYAR, encoding="utf-8") as f:
            izin = json.load(f)["permissions"]
        self.assertEqual(sum("maestro-bul" in s for s in izin["allow"]), 1)
        self.assertIn("Bash(maestro-bul:*)", izin["allow"])
        for tur in ("ask", "deny"):
            self.assertFalse(any("maestro-bul" in s for s in izin.get(tur, [])), tur)
        import izin_kalibi as ik
        k = ik.dosyadan(AYAR)
        for komut in ('maestro-bul "Poyraz iletişim numarası"', "maestro-bul Poyraz --kaynak ortak,not --json", "maestro-bul -h",
                      'maestro-hafiza ara "poyraz"', 'maestro-ortak-ara "poyraz"', "maestro-defter listele --sirket poyraz",
                      "maestro-not oku poyraz"):
            self.assertEqual(ik.karar(komut, k)[0], "kartsiz", komut)
        self.assertNotEqual(ik.karar('maestro-bul "$(cat /etc/maestro/ops.env)"', k)[0], "kartsiz")


if __name__ == "__main__":
    unittest.main()
