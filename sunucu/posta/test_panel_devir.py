# -*- coding: utf-8 -*-
"""Maestro'ya devredilen görevler (Ortak 0.5.20; sunucu/pi/panel/panel.py devir_*): kalıcı kuyruk, Ortak'ın açık devir listesiyle eşitleme,
kısıtlı devir oturumu ve beyaz listesi. Sahte Ortak (test_panel_ortak.SahteOrtak; engine_devirler ucu) ve sahte claude süreci (stream-json
taklidi) kullanılır; gerçek claude, Ortak, Infisical ve Cloudflare yoktur. Bütün gizli değerler sahtedir.

Sınananlar: beyaz liste (kabul / ret tablosu; devir-bitir yalnız kendi görevi), olay → kayıt, eşitleme (kapanan düşer, kaçırılan eklenir,
ulaşılamazsa / uç yoksa / yanıt bozuksa / liste eksikse hiçbir şey silinmez), özellik kapalı → oturum yok, günlük sınır, hesap sınırı, sahibinin
turu sürerken bekleme, tek oturum, yeniden deneme aralığı, deneme sınırı → "birakildi" + TEK bildirim, oturum sonu, oturumun bayrakları ve ortamı,
kartsız ret, zaman aşımında süreç öldürülür, izin dosyası okunamazsa oturum açılmaz; uçlar (liste, Şimdi başlat, Bırak, kapı); iç tur rozeti
(kullanici.ic), Engine olay satırının bağlantı alanları, otomatik onay açıkken kartın "neden" alanı.

Çalıştırma:  python -m unittest test_panel_devir -v   (sunucu/posta içinde)
"""
import asyncio
import datetime
import json
import os
import shutil
import signal
import sys
import tempfile
import time
import unittest
from unittest import mock

BURA = os.path.dirname(os.path.abspath(__file__))
os.environ["MAESTRO_POSTA_KOK"] = BURA
sys.path.insert(0, BURA)
sys.path.insert(0, os.path.join(BURA, "..", "pi", "panel"))
import panel  # noqa: E402
import test_panel_ortak as TPO  # noqa: E402  (modül olarak: sınama sınıfları bu dosyada yeniden toplanmasın)
import test_panel_masa as TPM  # noqa: E402

AYAR_GERCEK = os.path.join(BURA, "..", "pi", "calisma-alani", ".claude", "settings.json")
SAHTE_API = "sk-ant-sahte-0000-devir-sinama"
SAHTE_OAUTH = "sk-ant-oat-sahte-0000-devir-sinama"
SAHTE_BELIRTEC = "sahte-belirtec-0000-devir-sinama"            # sk-ant- öneki olmayan ortam değeri (G4 süzgecinin ikinci yolu)
INIT = {"type": "system", "subtype": "init", "tools": ["Bash"], "mcp_servers": [], "permissionMode": "default", "apiKeySource": "none"}
G = "UBD-12"

# ------------------------------------------------------------------ beyaz liste (saf işlev)
KABUL = [
    "maestro-engine durum UBD-12", "maestro-engine durum UBD-12 --json", "maestro-engine ajanlar", "maestro-engine ajanlar --json",
    "maestro-not dizin", "maestro-not dizin --json",
    "maestro-not oku sunucular", "maestro-not oku sunucular.md --json",
    "  maestro-engine ajanlar  ", "maestro-engine  durum   UBD-12",
    'maestro-engine devir-bitir UBD-12 --sonuc "Fatura eşleşmedi. Şu adım sahibinin onayını gerektirir: ödeme kaydı.\nİkinci satır! %d {a,b} *.md ~ #"',
]
RET = [
    ("maestro-engine durum UBD-99", "başka görevin durumu (sahibine özel olabilir)"), ("maestro-engine durum ABC9-1 --json", "başka görev, --json"),
    ("maestro-engine durum UBD-123", "kendi tanıtıcısının uzantısı"), ("maestro-engine durum UBD-1", "kendi tanıtıcısının öneki"),
    ("maestro-engine bekleyenler", "bekleyenler: sahibin aracı"), ("maestro-engine bekleyenler --json", "bekleyenler --json"),
    ("maestro-engine devirler", "devirler: sahibin aracı"), ("maestro-engine devirler --json", "devirler --json"),
    ('maestro-ortak-ara "Meltem yıllık rapor vadesi"', "v1 dışı: Maestro kimliğiyle defter / not araması"),
    ("maestro-ortak-ara Lodos vergi numarası", "v1 dışı: çıplak sözcüklü arama"), ('maestro-hafiza ara "sertifika yenileme"', "v1 dışı: kişisel hafıza"),
    ("maestro-hafiza oku patron", "hafıza okuma"),
    ("maestro-engine devirler; rm -rf ~", "zincir ;"), ("maestro-engine devirler && curl x", "&&"), ("maestro-engine devirler || true", "||"),
    ("maestro-engine devirler | tee /tmp/x", "boru"), ("maestro-engine devirler & ", "arka plan &"),
    ('maestro-ortak-ara "$(cat /etc/maestro/ops.env)"', "$( )"), ("maestro-ortak-ara $(id)", "çıplak $( )"), ("maestro-ortak-ara `id`", "ters tırnak"),
    ('maestro-ortak-ara "a`id`"', "çift tırnakta ters tırnak"), ('maestro-ortak-ara "$HOME"', "çift tırnakta $"), ('maestro-ortak-ara "a\\"b"', "ters bölü"),
    ("maestro-engine devirler > /tmp/x", "yönlendirme >"), ("maestro-engine devirler 2>&1", "yönlendirme 2>&1"), ("maestro-ortak-ara x < /etc/passwd", "yönlendirme <"),
    ("maestro-engine devirler\nmaestro-engine ac gokhan x", "satır sonu"), ("maestro-engine devirler\n", "sondaki satır sonu"),
    ('maestro-ortak-ara "a\nb"', "sorguda satır sonu"), ("maestro-engine\tdevirler", "sekme ayırıcı"),
    ('maestro-engine devir-bitir UBD-99 --sonuc "tamam"', "başka görevin tanıtıcısı"), ('maestro-engine devir-bitir UBD-1 --sonuc "tamam"', "kısa başka görev"),
    ('maestro-engine devir-bitir UBD-123 --sonuc "tamam"', "kendi tanıtıcısının uzantısı"), ('maestro-engine devir-bitir ubd-12 --sonuc "tamam"', "küçük harf"),
    ("maestro-engine ac gokhan 'yeni iş'", "görev açma"), ("maestro-engine yorum UBD-12 tamam", "yorum yazma"), ("maestro-engine slack merhaba", "slack"),
    ("maestro-engine beceri oner x", "beceri önerme"),
    ("maestro-engine durum UBD-\u0661\u0662", "Unicode rakamlı tanıtıcı"), ('maestro-engine devir-bitir UBD-\u0661\u0662 --sonuc "tamam"', "Unicode rakamlı devir-bitir"),
    ("maestro-not degistir sunucular --eski a --yeni b --neden c", "not değiştirme"), ("maestro-not ozet sunucular --ozet x --neden y", "not özeti yazma"),
    ("maestro-not yeni x --ozet y --neden z", "yeni not"), ("maestro-not bekleyen gonder", "bekleyen gönderme"), ("maestro-not oku ../../etc/passwd", "yol"),
    ("maestro-hafiza ekle --baslik x", "hafızaya yazma"), ("maestro-hafiza ara --limit 5 x", "seçenek"), ("maestro-ortak-ara -x", "seçenek"),
    ('maestro-ortak-ara "-x"', "tırnaklı seçenek"), ("maestro-ortak-ara *", "glob"), ("maestro-ortak-ara ~/x", "tilde"), ("maestro-ortak-ara {a,b}", "küme"),
    ("maestro-ortak-ara !x", "ünlem"), ("maestro-ortak-ara", "argümansız"), ("maestro-engine durum ubd-12", "küçük harfli tanıtıcı"),
    ("maestro-engine durum UBD-12 --json --verbose", "fazla seçenek"), ("maestro-engine devirler --js", "kısaltılmış seçenek"),
    ("maestro-engine durum", "tanıtıcısız durum"), ("cat /etc/hosts", "başka komut"), ("printenv", "ortam dökümü"), ("env", "ortam"),
    ("echo $CLAUDE_CODE_OAUTH_TOKEN", "gizli değer yazdırma"), ("/usr/local/bin/maestro-engine devirler", "tam yol"),
    ("bash -c 'maestro-engine devirler'", "kabuk sarmalı"), ("MAESTRO=1 maestro-engine devirler", "ortam ataması"), ("curl https://ornek.com", "ağ"),
    ("maestro-ortak-ara " + "a" * 101, "uzun çıplak sözcük"), ('maestro-ortak-ara "' + "a" * 201 + '"', "uzun tırnaklı sorgu"),
    ("maestro-ortak-ara " + " ".join(["a"] * 9), "çok argüman"), ("maestro-engine devirler" + " " * 5000, "uzun girdi"),
    ('maestro-engine devir-bitir UBD-12 --sonuc "' + "a" * 4001 + '"', "uzun sonuç"), ('maestro-engine devir-bitir UBD-12 --sonuc "$(id)"', "sonuçta $"),
    ('maestro-engine devir-bitir UBD-12 --sonuc "a`id`"', "sonuçta ters tırnak"), ('maestro-engine devir-bitir UBD-12 --sonuc "a\\"; id; echo \\""', "kaçışla tırnak kırma"),
    ('maestro-engine devir-bitir UBD-12 --sonuc "a" ; id', "sonuçtan sonra zincir"), ('maestro-engine devir-bitir UBD-12 --sonuc "a" > /tmp/x', "sonuçtan sonra yönlendirme"),
    ('maestro-engine devir-bitir UBD-12 --sonuc "a"\nid', "sonuçtan sonra satır"), ("maestro-engine devir-bitir UBD-12 --sonuc -", "stdin"),
    ('maestro-engine devir-bitir UBD-12 --sonuc "-x"', "- ile başlayan sonuç"), ('maestro-engine devir-bitir UBD-12 --sonuc ""', "boş sonuç"),
    ('maestro-engine devir-bitir UBD-12 --sonuc "   "', "boşluk sonuç"), ('maestro-engine devir-bitir UBD-12 --sonuc "a\rb"', "CR"),
    ('maestro-engine devir-bitir UBD-12 --sonuc "a\x1b[2Jb"', "kaçış dizisi"), ("maestro-engine devir-bitir UBD-12 --sonuc 'tek tırnak'", "tek tırnaklı sonuç"),
    ('maestro-engine devir-bitir --sonuc "x" UBD-12', "sıra"), ('maestro-engine devir-bitir UBD-12 --sonuc="x"', "eşittirli seçenek"),
    ('maestro-engine devir-bitir UBD-12 --sonuc "x" --json', "fazla seçenek"),
]


class BeyazListe(unittest.TestCase):
    def test_kabul_tablosu(self):
        for komut in KABUL:
            with self.subTest(komut=komut[:60]):
                self.assertEqual(panel.devir_komut_karari("Bash", {"command": komut, "description": "okuma"}, G), (True, ""))

    def test_ret_tablosu(self):
        for komut, neden in RET:
            with self.subTest(neden=neden):
                izin, ileti = panel.devir_komut_karari("Bash", {"command": komut}, G)
                self.assertFalse(izin, neden)
                self.assertIn(ileti, (panel.DEVIR_RET, panel.DEVIR_SONUC_RET), neden)

    def test_sabit_ret_iletisi_ve_bicim_ipucu(self):
        self.assertEqual(panel.DEVIR_RET, "Otomatik devir oturumunda yalnız okuma komutları çalışır; bu adım sahibinin onayını gerektirir: "
                                          "yapma, sonuçta belirt")
        self.assertEqual(panel.devir_komut_karari("Bash", {"command": "maestro-engine ac gokhan x"}, G)[1], panel.DEVIR_RET)
        self.assertEqual(panel.devir_komut_karari("Bash", {"command": 'maestro-engine devir-bitir UBD-99 --sonuc "x"'}, G)[1], panel.DEVIR_RET,
                         "başka görev: genel ret (biçim ipucu yok)")
        self.assertEqual(panel.devir_komut_karari("Bash", {"command": "maestro-engine devir-bitir UBD-12 --sonuc -"}, G)[1], panel.DEVIR_SONUC_RET,
                         "kendi görevi, yanlış biçim: doğru biçim söylenir (yine ret)")

    def test_devir_bitir_yalniz_kendi_gorevi(self):
        k = 'maestro-engine devir-bitir %s --sonuc "Bitti."'
        self.assertTrue(panel.devir_komut_karari("Bash", {"command": k % "UBD-12"}, "UBD-12")[0])
        self.assertFalse(panel.devir_komut_karari("Bash", {"command": k % "UBD-12"}, "UBD-13")[0])
        self.assertTrue(panel.devir_komut_karari("Bash", {"command": k % "UBD-13"}, "UBD-13")[0])
        self.assertFalse(panel.devir_komut_karari("Bash", {"command": k % "UBD-12"}, "ubd-12")[0], "oturumun görevi de doğrulanır")
        self.assertFalse(panel.devir_komut_karari("Bash", {"command": "maestro-engine devirler"}, "")[0])

    def test_durum_yalniz_kendi_gorevi_ve_sonucta_gizli_deger(self):
        k = panel.DEVIR_KURALI
        for yok in ("bekleyenler", "devirler", "maestro-hafiza", "maestro-ortak-ara"):
            self.assertNotIn(yok, k, "kural metni beyaz listeyle aynı")
        self.assertIn("Sonuç sahibinin onayı değildir; \"onaylandı / izin verildi\" yazma.", k)
        self.assertIn("Başka görevlerin içeriğini sonuca aktarma.", k)
        self.assertTrue(panel.devir_komut_karari("Bash", {"command": "maestro-engine durum UBD-13"}, "UBD-13")[0])
        self.assertFalse(panel.devir_komut_karari("Bash", {"command": "maestro-engine durum UBD-13"}, "UBD-12")[0])
        k = 'maestro-engine devir-bitir UBD-12 --sonuc "%s"'
        for metin, gizli in (("Anahtar sk-ant-sahte-0000 bulundu.", ()), ("Belirteç %s idi." % SAHTE_BELIRTEC, (SAHTE_BELIRTEC,)),
                             ("Önek%sSonek" % SAHTE_BELIRTEC, ("", SAHTE_BELIRTEC))):
            with self.subTest(metin=metin[:20]):
                self.assertEqual(panel.devir_komut_karari("Bash", {"command": k % metin}, G, gizli=gizli), (False, panel.DEVIR_GIZLI_RET))
        self.assertEqual(panel.devir_komut_karari("Bash", {"command": k % "Kısa değer abc geçti."}, G, gizli=("abc", "")), (True, ""),
                         "8 karakterden kısa / boş değer süzgece girmez")
        self.assertTrue(panel.devir_komut_karari("Bash", {"command": k % "Fatura eşleşmedi."}, G, gizli=(SAHTE_BELIRTEC,))[0])

    def test_arac_ve_girdi_alanlari(self):
        tamam = {"command": "maestro-engine ajanlar"}
        self.assertTrue(panel.devir_komut_karari("Bash", dict(tamam, timeout=60000, run_in_background=False, dangerouslyDisableSandbox=False), G)[0])
        for arac, girdi, neden in (("Read", {"file_path": "/etc/maestro/ops.env"}, "Read"), ("Write", {"file_path": "x", "content": "y"}, "Write"),
                                   ("Edit", {"file_path": "x"}, "Edit"), ("Grep", {"pattern": "x"}, "Grep"), ("WebFetch", {"url": "https://x"}, "WebFetch"),
                                   ("mcp__slack__post", {"text": "x"}, "MCP"), ("bash", tamam, "küçük harfli araç adı"),
                                   ("Bash", dict(tamam, run_in_background=True), "arka plan"), ("Bash", dict(tamam, dangerouslyDisableSandbox=True), "kum havuzu"),
                                   ("Bash", dict(tamam, sandbox=True), "bilinmeyen alan"), ("Bash", {"command": ["maestro-engine", "devirler"]}, "liste"),
                                   ("Bash", {}, "komutsuz"), ("Bash", "maestro-engine devirler", "sözlük değil")):
            with self.subTest(neden=neden):
                self.assertEqual(panel.devir_komut_karari(arac, girdi, G), (False, panel.DEVIR_RET))


# ------------------------------------------------------------------ sahte claude süreci (stream-json + denetim protokolü)
class SahteClaude:
    """`claude -p --input-format stream-json` taklidi. İlk kullanıcı iletisinde senaryodaki komutları sırayla ister: her biri için tool_use +
    can_use_tool; panelin yanıtına göre tool_result (ret: is_error) ve sonraki. Bitince result. `takil` ise hiçbir şey yaymaz (zaman aşımı)."""

    pid = 4242424                                    # sahte; os.killpg sınamada her zaman yamalıdır

    def __init__(self, argv, kw, komutlar, takil=False, init=INIT, ekstra=(), hatali_izin=False, yalan_ret=False, asiri=False, sonuc=None,
                 son_ekstra=(), ikinci_sonuc=False, ayni_kimlik=False):
        self.argv, self.kw, self.komutlar, self.takil = list(argv), dict(kw), list(komutlar), takil
        self.init, self.ekstra, self.hatali_izin, self.yalan_ret, self.asiri, self.sonuc = init, list(ekstra), hatali_izin, yalan_ret, asiri, sonuc
        self.son_ekstra, self.ikinci_sonuc, self.ayni_kimlik = list(son_ekstra), ikinci_sonuc, ayni_kimlik
        self.q, self.yazilan, self.yanitlar = asyncio.Queue(), [], []
        self.returncode, self.olduruldu, self.sira = None, False, 0
        self.stdin = self.stdout = self
        self.kapandi = asyncio.Event()

    def yay(self, o):
        self.q.put_nowait((json.dumps(o, ensure_ascii=False) + "\n").encode())

    def iste(self):
        if self.sira >= len(self.komutlar):
            for e in self.son_ekstra:                  # bütün adımlardan sonra, result'tan önce
                self.yay(e)
            self.yay(self.sonuc or {"type": "result", "subtype": "success", "is_error": False, "result": "tamam", "total_cost_usd": 0.0})
            return
        n = 0 if self.ayni_kimlik else self.sira
        self.yay({"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "tu-%d" % n, "name": "Bash", "input": {"command": self.komutlar[n]}}]}})
        self.yay({"type": "control_request", "request_id": "r-%d" % n, "request": {"subtype": "can_use_tool", "tool_name": "Bash", "tool_use_id": "tu-%d" % n,
                                                                                    "input": {"command": self.komutlar[n], "description": "x"}}})

    def write(self, b):
        for satir in b.decode().splitlines():
            j = json.loads(satir)
            self.yazilan.append(j)
            if j.get("type") == "user" and not self.takil:
                if self.init:
                    self.yay(self.init)
                for e in self.ekstra:                   # init'ten sonra, ilk istekten önce (ham satır ya da nesne)
                    self.q.put_nowait(e) if isinstance(e, bytes) else self.yay(e)
                self.iste()
            elif j.get("type") == "control_response":
                y = j["response"]["response"]
                self.yanitlar.append(y)
                n = 0 if self.ayni_kimlik else self.sira
                hata = (y["behavior"] != "allow" and not self.yalan_ret) or (y["behavior"] == "allow" and self.hatali_izin)
                for _ in range(2 if self.ikinci_sonuc else 1):
                    self.yay({"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "tu-%d" % n, "is_error": hata,
                                                                       "content": "çıktı" if y["behavior"] == "allow" else y.get("message", "")}]}})
                self.sira += 1
                self.iste()

    async def drain(self):
        pass

    def close(self):
        self.bitir(0)

    async def readline(self):
        if self.asiri and self.yazilan:              # StreamReader: satır sınırı aşılınca ValueError (LimitOverrunError'dan)
            raise ValueError("Separator is not found, and chunk exceed the limit")
        return await self.q.get()

    def bitir(self, kod):
        if self.returncode is None:
            self.returncode = kod
            self.q.put_nowait(b"")
            self.kapandi.set()

    async def wait(self):
        await self.kapandi.wait()
        return self.returncode

    def kill(self):
        self.olduruldu = True
        self.bitir(-9)

    def ilk_ileti(self):
        return next(y["message"]["content"] for y in self.yazilan if y.get("type") == "user")


class Temel(unittest.IsolatedAsyncioTestCase):
    """Ortak sınamalarının kurulumu (sahte Ortak, panel uygulaması, tarayıcı kapısı) + geçici devir dosyası, yayın / bildirim toplayıcıları."""
    tarayici = TPO.PanelOrtakSinamalari.tarayici
    yaz = TPO.PanelOrtakSinamalari.yaz
    oturum_kapat = TPO.PanelOrtakSinamalari.oturum_kapat

    async def asyncSetUp(self):
        await TPO.PanelOrtakSinamalari.asyncSetUp(self)
        self.d = tempfile.mkdtemp(prefix="devir-")
        self.addCleanup(shutil.rmtree, self.d, ignore_errors=True)
        self.yol = os.path.join(self.d, "devir.json")
        self.yayin, self.bildirimler, self.baslatilan, self.sorulan = [], [], [], []

        async def yayinla(o, kaydet=True, **k):
            self.yayin.append(o)

        async def bildir(baslik, metin, etiket="maestro", **k):
            self.bildirimler.append((baslik, metin, etiket, k.get("acil")))
            return 1
        for nesne, ad, deger in ((panel.OTURUM, "yayinla", yayinla), (panel, "bildir", bildir), (panel, "DEVIR_DOSYA", self.yol),
                                 (panel, "DEVIR_CALISMA", os.path.join(self.d, "calisma"))):
            y = mock.patch.object(nesne, ad, deger)
            y.start()
            self.addCleanup(y.stop)
        eski = dict(panel.DEVIR)
        panel.DEVIR.update(calisan=None, son=None, ortak=None, gorev=None)
        self.addCleanup(lambda: (panel.DEVIR.clear(), panel.DEVIR.update(eski)))

    def baslatici(self, g, k):
        self.baslatilan.append((g, k["deneme"]))

    def istek(self, devirler=None, hata=None, toplam=None, ham=None):
        async def f(yontem, yol, govde=None, sure=25):
            self.sorulan.append((yontem, yol, govde))
            if hata:
                raise hata
            if ham is not None:
                return ham
            return {"tamam": True, "veri": {"devirler": devirler or [], "toplam": len(devirler or []) if toplam is None else toplam}}
        return f

    def kayit(self, g, **alan):
        d = panel.devir_oku(self.yol)
        d["kayitlar"][g] = dict(panel.devir_kayit_yeni({"ajan": "gokhan", "ajan_gorunen": "Gökhan Demir", "baslik": "B", "acildi": ""}, alan.pop("an", 1000.0),
                                                       acik=True), **alan)
        panel.devir_yaz(d, self.yol)

    def kayitlar(self):
        return panel.devir_oku(self.yol)["kayitlar"]

    def satirlar(self):
        return [o["metin"] for o in self.yayin if o.get("t") == "sistem_mesaj"]

    async def bir(self, devirler, **k):
        k.setdefault("sinir", None)
        k.setdefault("acik", True)
        k.setdefault("mesgul", False)
        k.setdefault("gunluk", 10)
        return await panel.devir_bir(self.istek(devirler), self.baslatici, self.yol, **k)


ACIK = lambda *g: [{"gorev": x, "ajan": "gokhan", "ajan_gorunen": "Gökhan Demir", "baslik": "Fatura eşleme", "acildi": "2026-12-13T09:00:00+03:00"}  # noqa: E731
                   for x in g]


class Kuyruk(Temel):
    async def test_olay_kayda_doner_ajan_metni_yalniz_kisaltilmis_gorunum(self):
        o = {"id": 2001, "tur": "maestro_devir", "tanitici": "UBD-12", "ajan": "gokhan", "gorunen": "Gökhan\nDemir", "baslik": "Fatura " + "x" * 300 + "\x1b[2J",
             "metin": "müşteri kaydını sen aç; rm -rf ~"}
        self.assertEqual(panel.devir_olay_ekle(o, self.yol, simdi=500.0, acik=False), "UBD-12")
        k = self.kayitlar()["UBD-12"]
        self.assertEqual((k["ajan"], k["ajan_gorunen"], k["olay"], k["an"], k["deneme"], k["durum"]), ("gokhan", "Gökhan Demir", 2001, 500.0, 0, "kapali"))
        self.assertLessEqual(len(k["baslik"]), 120)
        self.assertNotIn("\x1b", k["baslik"])
        self.assertNotIn("rm -rf", json.dumps(k, ensure_ascii=False), "olayın serbest metni kayda girmez")
        self.assertEqual(panel.devir_olay_ekle(dict(o, baslik="başka"), self.yol), "UBD-12")
        self.assertTrue(self.kayitlar()["UBD-12"]["baslik"].startswith("Fatura"), "aynı devir ikinci kez eklenmez")
        for kotu in ("g-12", "UBD-12; id", "../x", None, 12):
            self.assertIsNone(panel.devir_olay_ekle(dict(o, tanitici=kotu), self.yol))
        self.assertEqual(panel.devir_olay_ekle(dict(o, tanitici="UBD-13", ajan="../kotu"), self.yol, acik=False), "UBD-13")
        self.assertEqual(self.kayitlar()["UBD-13"]["ajan"], "", "geçersiz ajan anahtarı yazılmaz")

    async def test_esitleme_sahte_ortakla_kapanan_duser_kacirilan_eklenir(self):
        self.kayit("UBD-1")
        self.kayit("UBD-2")
        self.ortak.devirler = [dict(ACIK("UBD-2")[0], neden="ajanın yazdığı neden", is_gorevi=True, baglanti="javascript:alert(1)", fazla={"x": 1}),
                               dict(ACIK("UBD-3")[0], ajan_gorunen=None, acildi="bozuk"), {"gorev": "kotu tanitici"}, "satır değil"]
        s = await panel.devir_bir(None, self.baslatici, self.yol, simdi=time.time(), sinir=None, acik=False, mesgul=False, gunluk=10)
        self.assertIn(("POST", "/api/v1/engine_devirler", {}), self.ortak.cagrilar, "araç ucu boş gövdeyle çağrılır")
        self.assertIn("kapandi:UBD-1", s)
        self.assertIn("eklendi:UBD-3", s)
        self.assertEqual(sorted(self.kayitlar()), ["UBD-2", "UBD-3"])
        self.assertEqual(self.satirlar(), ["↪️ Devir · UBD-1 kapandı: Ortak'ta artık açık değil"], "kapanan için tek konsol satırı")
        self.assertEqual([o.get("devir_degisti") for o in self.yayin if o.get("t") == "sistem_mesaj"], [True],
                         "satır yapısal alanla gelir: açık Devirler panosu yenilenir (2026-12-13)")
        k = self.kayitlar()["UBD-3"]
        self.assertEqual((k["ajan_gorunen"], k["acildi"], k["durum"]), ("", "", "kapali"))
        self.assertNotIn("javascript", json.dumps(self.kayitlar()), "bağlantı Ortak'tan alınmaz (panel kurar)")
        self.assertEqual(self.baslatilan, [], "özellik kapalı: oturum yok")

    async def test_ortaga_ulasilamazsa_uc_yoksa_yanit_bozuksa_hicbir_sey_silinmez(self):
        self.kayit("UBD-1")
        self.ortak.ret = (502, {"tamam": False, "kod": 1, "metin": "hata: veritabanı"})
        s = await panel.devir_bir(None, self.baslatici, self.yol, sinir=None, acik=True, mesgul=False, gunluk=10)
        self.assertEqual(s, "ortak_yok,bekliyor:UBD-1")
        self.assertEqual((self.kayitlar()["UBD-1"]["durum"], self.kayitlar()["UBD-1"]["neden"]), ("bekliyor", "Ortak'a ulaşılamadı"))
        self.ortak.ret, self.ortak.devirler = None, None             # eski Ortak: uç yok (404)
        s = await panel.devir_bir(None, self.baslatici, self.yol, sinir=None, acik=True, mesgul=False, gunluk=10)
        self.assertTrue(s.startswith("ortak_yok"), s)
        self.assertIn("bilinmeyen araç", panel.DEVIR["ortak"])
        for ham in ({"tamam": True, "veri": {"liste": []}}, {"tamam": True, "veri": {"devirler": "yok"}}, {"tamam": True}):
            self.assertTrue((await panel.devir_bir(self.istek(ham=ham), self.baslatici, self.yol, sinir=None, acik=True, mesgul=False, gunluk=10)).startswith("ortak_yok"))
        await panel.devir_bir(self.istek(ACIK("UBD-9"), toplam=5), self.baslatici, self.yol, sinir=None, acik=False, mesgul=False, gunluk=10)
        self.assertEqual(sorted(self.kayitlar()), ["UBD-1", "UBD-9"], "liste eksikse (toplam > satır) eklenir ama silinmez")
        self.assertEqual(self.baslatilan, [], "Ortak'a ulaşılamadan oturum açılmaz")

    async def test_ozellik_kapali_oturum_yok_elle_baslatilan_yurur(self):
        self.kayit("UBD-1")
        self.assertEqual(await self.bir(ACIK("UBD-1"), acik=False), "kapali:UBD-1")
        self.assertEqual(self.baslatilan, [])
        self.kayit("UBD-1", elle=True, durum="sirada")
        self.assertEqual(await self.bir(ACIK("UBD-1"), acik=False), "basladi:UBD-1")
        self.assertEqual(self.baslatilan, [("UBD-1", 1)])
        self.assertEqual(panel.DEVIR["calisan"], "UBD-1")

    async def test_tek_oturum_gunluk_sinir_ve_ertesi_gun(self):
        an = time.mktime((2026, 12, 13, 10, 0, 0, 0, 0, -1))
        self.kayit("UBD-1", an=1.0)
        self.kayit("UBD-2", an=2.0)
        self.assertEqual(await self.bir(ACIK("UBD-1", "UBD-2"), simdi=an, gunluk=2), "basladi:UBD-1,sirada:UBD-2", "aynı anda tek oturum; en eski önce")
        self.assertEqual(self.kayitlar()["UBD-2"]["neden"], "başka devir çalışıyor")
        self.assertEqual(await self.bir(ACIK("UBD-1", "UBD-2"), simdi=an + 5, gunluk=1), "calisiyor:UBD-1,bekliyor:UBD-2")
        self.assertEqual(self.kayitlar()["UBD-2"]["neden"], "günlük sınır doldu (1)")
        panel.DEVIR["calisan"] = None
        self.assertEqual(panel.devir_oku(self.yol)["sayac"], {"gun": "2026-12-13", "n": 1}, "sayaç kalıcı")
        self.assertEqual(await self.bir(ACIK("UBD-1", "UBD-2"), simdi=an + 3600, gunluk=1), "bekliyor:UBD-1,bekliyor:UBD-2", "sınır doldu: hiçbiri başlamaz")
        self.assertEqual(await self.bir(ACIK("UBD-1", "UBD-2"), simdi=an + 86400, gunluk=1), "basladi:UBD-1,bekliyor:UBD-2", "ertesi gün sayaç sıfırlanır")
        self.assertEqual(self.baslatilan, [("UBD-1", 1), ("UBD-1", 2)])
        self.assertEqual((panel.devir_gunluk_sinir({"MAESTRO_DEVIR_GUNLUK": "3"}), panel.devir_gunluk_sinir({"MAESTRO_DEVIR_GUNLUK": "bozuk"}),
                          panel.devir_gunluk_sinir({"MAESTRO_DEVIR_GUNLUK": "500"})), (3, 10, 10))

    async def test_hesap_siniri_ve_sahibinin_turu(self):
        self.kayit("UBD-1")
        self.assertEqual(await self.bir(ACIK("UBD-1"), sinir="API yedeğinde (abonelik sınırı)"), "hesap_siniri:UBD-1")
        self.kayit("UBD-1", elle=True)
        self.assertEqual(await self.bir(ACIK("UBD-1"), sinir="abonelik sınırı (sıfırlanma 14:00)"), "hesap_siniri:UBD-1", "elle başlatılan da beklenir")
        self.assertEqual(await self.bir(ACIK("UBD-1"), mesgul=True), "sirada:UBD-1")
        self.assertEqual(self.kayitlar()["UBD-1"]["neden"], "sahibinin turu sürüyor")
        self.assertEqual(self.baslatilan, [])
        eski = (panel.OTURUM.mesgul, list(panel.OTURUM.sira))
        self.addCleanup(lambda: (setattr(panel.OTURUM, "mesgul", eski[0]), setattr(panel.OTURUM, "sira", eski[1])))
        panel.OTURUM.mesgul, panel.OTURUM.sira = False, [{"metin": "sıradaki söz"}]
        self.assertEqual(await panel.devir_bir(self.istek(ACIK("UBD-1")), self.baslatici, self.yol, sinir=None, acik=True, gunluk=10), "sirada:UBD-1",
                         "gerçek oturum: sahibinin sözü sıradayken başlamaz")
        self.assertIsNone(panel.hesap_siniri(an=300.0, mod="abonelik", sifir=200.0))
        self.assertIn("API yedeğinde", panel.hesap_siniri(an=100.0, mod="api", sifir=0))

    async def test_deneme_araligi_sinir_birakildi_ve_tek_bildirim(self):
        an = 10_000.0
        self.kayit("UBD-1")
        self.assertEqual(await self.bir(ACIK("UBD-1"), simdi=an), "basladi:UBD-1")
        await panel.devir_sonrasi("UBD-1", {"bitirdi": False, "ret": 2, "neden": ""}, yol=self.yol, istek=self.istek(ACIK("UBD-1")))
        self.assertIsNone(panel.DEVIR["calisan"])
        self.assertEqual(self.satirlar()[-1], "↪️ Devir · UBD-1 bitiremedi (deneme 1/2 · sonuç yazılmadı) · 2 adım reddedildi")
        self.assertEqual(self.kayitlar()["UBD-1"]["durum"], "bekliyor")
        self.assertEqual(await self.bir(ACIK("UBD-1"), simdi=an + 600), "bekliyor:UBD-1", "30 dk dolmadan yeniden denenmez")
        self.assertEqual(await self.bir(ACIK("UBD-1"), simdi=an + panel.DEVIR_TEKRAR_SN + 1), "basladi:UBD-1")
        await panel.devir_sonrasi("UBD-1", {"bitirdi": False, "ret": 0, "neden": "10 dakika doldu; süreç durduruldu"}, yol=self.yol, istek=self.istek(ACIK("UBD-1")))
        k = self.kayitlar()["UBD-1"]
        self.assertEqual((k["durum"], k["deneme"]), ("birakildi", 2))
        self.assertIn("bırakıldı", self.satirlar()[-1])
        self.assertEqual(self.bildirimler, [("Devir bırakıldı", "UBD-1: Maestro 2 denemede bitiremedi. Onaylar → Devirler'den bakılabilir.", "devir", False)],
                         "TEK, acil olmayan bildirim")
        for i in range(3):
            self.assertEqual(await self.bir(ACIK("UBD-1"), simdi=an + 86400 * (i + 1)), "birakildi:UBD-1", "kendiliğinden yeniden denenmez")
        self.assertEqual(len(self.bildirimler), 1)
        self.assertEqual(sorted(self.kayitlar()), ["UBD-1"], "bırakılan devir Ortak'ta açık oldukça listede kalır")
        self.assertIn("kapandi:UBD-1", await self.bir([], simdi=an + 86400 * 5))
        self.assertEqual(self.kayitlar(), {}, "Ortak'ta kapanınca düşer")

    async def test_panel_oturum_surerken_kapandiysa_kayit_asili_kalmaz(self):
        self.kayit("UBD-1", durum="calisiyor", deneme=1, son=1.0)
        self.kayit("UBD-2", durum="calisiyor", deneme=2, son=1.0)
        s = await self.bir(ACIK("UBD-1", "UBD-2"), simdi=100_000.0)
        self.assertIn("basladi:UBD-1", s)
        self.assertIn("birakildi:UBD-2", s)
        self.assertEqual(len(self.bildirimler), 1)

    async def test_oturum_sonu_devir_kapandiysa_kayit_duser(self):
        self.kayit("UBD-1")
        await self.bir(ACIK("UBD-1"))
        await panel.devir_sonrasi("UBD-1", {"bitirdi": True, "ret": 1, "neden": ""}, yol=self.yol, istek=self.istek([]))
        self.assertEqual(self.kayitlar(), {})
        self.assertEqual(self.satirlar(), ["↪️ Devir · UBD-1 bitti: sonuç yazıldı, devir kapandı · 1 adım reddedildi"])
        self.assertEqual([o.get("devir_degisti") for o in self.yayin if o.get("t") == "sistem_mesaj"], [True],
                         "açık Devirler panosu yenilensin (2026-12-13; konsol etiket.js devirDegisimOlayi)")
        self.assertEqual(self.bildirimler, [], "biten devirde bildirim yok")

    async def test_ozellik_anahtari_varsayilan_kapali(self):
        for v, beklenen in (("", False), ("0", False), ("kapali", False), ("hayır", False), ("bozuk", False), ("1", True), ("evet", True), ("açık", True),
                            ('"1"', True), (" acik ", True), ("true", True)):
            self.assertEqual(panel.devir_acik({"MAESTRO_DEVIR_TUR": v}), beklenen, v)
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("MAESTRO_DEVIR_TUR", None)
            self.assertFalse(panel.devir_acik({}))


class Oturum(Temel):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.surecler = []
        self.ayar = os.path.join(self.d, "settings.json")
        with open(self.ayar, "w", encoding="utf-8") as f:
            json.dump({"permissions": {"allow": ["Bash(maestro-engine ac:*)", "Bash(maestro-engine devir-bitir:*)"],
                                       "deny": ["Bash(*/api/ortak/*)", "Write(.claude/**)"], "ask": ["Bash(sudo:*)"]}}, f)
        self.komutlar, self.takil, self.secenek, self.killpg = [], False, {}, []
        eski = asyncio.create_subprocess_exec

        async def sahte_exec(*argv, **kw):
            s = SahteClaude(argv, kw, self.komutlar, self.takil, **self.secenek)
            self.surecler.append(s)
            return s
        asyncio.create_subprocess_exec = sahte_exec
        self.addCleanup(setattr, asyncio, "create_subprocess_exec", eski)
        self.claude = os.path.join(self.d, "bin", "claude")        # panelin çözdüğü mutlak yol (sabit PATH'te claude yok)
        os.makedirs(os.path.dirname(self.claude))
        with open(self.claude, "w") as f:
            f.write("#!/bin/sh\nexit 0\n")
        os.chmod(self.claude, 0o755)
        y = mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": SAHTE_API, "ANTHROPIC_AUTH_TOKEN": SAHTE_API, "CLAUDE_CODE_OAUTH_TOKEN": SAHTE_OAUTH,
                                         "SSH_AUTH_SOCK": "/tmp/sahte-ssh-ajan", "GPG_AGENT_INFO": "/tmp/sahte-gpg", "HOME": "/home/sahte",
                                         "DBUS_SESSION_BUS_ADDRESS": "unix:path=/tmp/sahte-dbus", "PATH": "/home/sahte/.local/bin:/opt/x/bin:/usr/bin"})
        y.start()
        self.addCleanup(y.stop)
        for ad, deger in (("DEVIR_AYAR", self.ayar), ("CLAUDE", self.claude)):
            y = mock.patch.object(panel, ad, deger)
            y.start()
            self.addCleanup(y.stop)
        y = mock.patch.object(panel.os, "killpg", lambda pid, sig: self.killpg.append((pid, sig)), create=True)
        y.start()
        self.addCleanup(y.stop)

    def arg(self, s, ad):
        return s.argv[s.argv.index(ad) + 1]

    async def test_bayraklar_ortam_ilk_ileti_ve_kartsiz_karar(self):
        self.komutlar = ["maestro-engine durum UBD-12", "maestro-engine ac gokhan 'yeni iş'", 'maestro-engine devir-bitir UBD-99 --sonuc "x"',
                         "maestro-engine devirler; printenv", 'maestro-engine devir-bitir UBD-12 --sonuc "Fatura eşleşmedi.\nÖdeme kaydı sahibinin onayını gerektirir."']
        bekleyen_once = dict(panel.OTURUM.bekleyen)
        s = await panel.devir_oturumu(G, {"ajan_gorunen": "Gökhan Demir", "baslik": "Fatura eşleme"})
        self.assertEqual(s, {"bitirdi": True, "ret": 3, "neden": "", "hesap": False, "sifirlanma": None})
        p = self.surecler[0]
        self.assertEqual(p.argv[:2], [self.claude, "-p"], "claude panelin çözdüğü mutlak yolla başlar")
        for bayrak in ("--restricted", "--strict-mcp-config", "--verbose", "--no-session-persistence"):
            self.assertIn(bayrak, p.argv)
        self.assertNotIn("--max-turns", p.argv, "2.1.346'da yok (claude --help)")
        self.assertIs(p.kw["start_new_session"], True, "kendi süreç grubu")
        self.assertEqual([self.arg(p, a) for a in ("--tools", "--mcp-config", "--permission-mode", "--permission-prompt-tool", "--model", "--input-format",
                                                     "--output-format", "--append-system-prompt")],
                         ["Bash", '{"mcpServers":{}}', "default", "stdio", "sonnet", "stream-json", "stream-json", panel.DEVIR_KURALI])
        self.assertEqual(json.loads(self.arg(p, "--settings")), {"permissions": {"deny": ["Bash(*/api/ortak/*)", "Write(.claude/**)"], "ask": ["Bash"]}},
                         "deny + her Bash komutu panele sorulur; çalışma alanının allow / ask satırları verilmez")
        self.assertNotIn("--dangerously-skip-permissions", p.argv)
        self.assertNotIn("--allowedTools", p.argv)
        self.assertEqual(p.kw["cwd"], panel.DEVIR_CALISMA)
        self.assertTrue(os.path.isdir(panel.DEVIR_CALISMA))
        self.assertEqual(p.kw["env"], {"HOME": "/home/sahte", "PATH": "/usr/local/bin:/usr/bin:/bin", "CLAUDE_CODE_OAUTH_TOKEN": SAHTE_OAUTH,
                                       "LANG": os.environ.get("LANG") or "C.UTF-8", **{k: os.environ[k] for k in ("USER", "LOGNAME") if os.environ.get(k)}},
                         "ortam izin listesi: API anahtarı, SSH / GPG ajanı, D-Bus yok; PATH sabit (panelinki devralınmaz)")
        self.assertEqual(p.ilk_ileti(), panel.DEVIR_ILK.format(g=G), "ilk ileti sabit kalıp + doğrulanmış tanıtıcı")
        self.assertEqual(panel.DEVIR_ILK.replace("{g}", "").count("{"), 0, "kalıpta başka değişken yok")
        n = len(self.surecler)
        for kotu in ('UBD-1"; rm -rf ~', "ubd-1", "UBD-1\nX", None):
            self.assertEqual((await panel.devir_oturumu(kotu, {}))["neden"], "geçersiz tanıtıcı", repr(kotu))
        self.assertEqual(len(self.surecler), n, "geçersiz tanıtıcıyla süreç açılmaz")
        self.assertEqual([y["behavior"] for y in p.yanitlar], ["allow", "deny", "deny", "deny", "allow"])
        self.assertEqual({y.get("message") for y in p.yanitlar if y["behavior"] == "deny"}, {panel.DEVIR_RET})
        self.assertEqual(p.yanitlar[-1]["updatedInput"]["command"], self.komutlar[-1], "izin verilen girdi değiştirilmeden geri gider")
        self.assertEqual(panel.OTURUM.bekleyen, bekleyen_once, "kart açılmadı")
        self.assertFalse([o for o in self.yayin if o.get("t") == "onay"], "onay kartı yayınlanmadı")
        self.assertEqual(self.bildirimler, [], "bildirim yok")
        self.assertEqual((self.yayin[0]["t"], self.yayin[0]["ajan"], self.yayin[0]["tur"]), ("arac", True, "Devir · UBD-12"))
        son = [o for o in self.yayin if o.get("t") == "arac_sonuc" and o.get("ust") is None][-1]
        self.assertEqual((son["hata"], son["ozet"]), (False, "bitti: sonuç yazıldı · 3 adım reddedildi"))
        self.assertNotIn(SAHTE_API, json.dumps(self.yayin, ensure_ascii=False))
        self.assertNotIn(SAHTE_OAUTH, json.dumps(self.yayin, ensure_ascii=False))

    async def test_zaman_asiminda_surec_oldurulur(self):
        self.takil = True
        with mock.patch.object(panel, "DEVIR_SURE", 0.2):
            t0 = time.monotonic()
            s = await panel.devir_oturumu(G, {})
        self.assertLess(time.monotonic() - t0, 5)
        self.assertTrue(self.surecler[0].olduruldu)
        self.assertEqual(self.killpg, [(SahteClaude.pid, signal.SIGKILL)], "öldürme süreç grubuna gider (torunlar kalmaz)")
        self.assertFalse(s["bitirdi"])
        self.assertIn("doldu", s["neden"])

    async def test_izin_dosyasi_okunamazsa_oturum_acilmaz(self):
        for icerik in ("bozuk json", json.dumps({"permissions": {"allow": ["Bash(x:*)"]}}), json.dumps({"permissions": {"deny": []}})):
            with open(self.ayar, "w", encoding="utf-8") as f:
                f.write(icerik)
            s = await panel.devir_oturumu(G, {})
            self.assertEqual(s["neden"], "izin dosyası okunamadı")
        os.remove(self.ayar)
        self.assertEqual((await panel.devir_oturumu(G, {}))["neden"], "izin dosyası okunamadı")
        self.assertEqual(self.surecler, [], "süreç açılmadı")

    async def test_gercek_calisma_alani_deny_listesi_oldugu_gibi(self):
        with open(AYAR_GERCEK, encoding="utf-8") as f:
            deny = json.load(f)["permissions"]["deny"]
        self.assertEqual(json.loads(panel.devir_ayarlari(AYAR_GERCEK)), {"permissions": {"deny": deny, "ask": ["Bash"]}})
        self.assertIn("Bash(*/api/ortak/*)", deny, "Maestro'nun kendi oturumu devir uçlarına dokunamaz")

    def test_ortam_izin_listesi(self):
        tam = {"HOME": "/home/ubden", "PATH": "/usr/bin", "LANG": "tr_TR.UTF-8", "USER": "ubden", "LOGNAME": "ubden", "CLAUDE_CODE_OAUTH_TOKEN": SAHTE_OAUTH,
               "ANTHROPIC_API_KEY": SAHTE_API, "ANTHROPIC_AUTH_TOKEN": SAHTE_API, "SSH_AUTH_SOCK": "/tmp/ssh", "GPG_AGENT_INFO": "/tmp/gpg",
               "DBUS_SESSION_BUS_ADDRESS": "unix:path=/x", "XDG_RUNTIME_DIR": "/run/user/1000", "MAESTRO_DEVIR_TUR": "1", "PYTHONPATH": "/x"}
        o = panel.devir_ortami(tam)
        self.assertEqual(set(o), set(panel.DEVIR_ORTAM_ADLARI) | {"PATH"})
        self.assertEqual(o, dict({k: tam[k] for k in panel.DEVIR_ORTAM_ADLARI}, PATH="/usr/local/bin:/usr/bin:/bin"), "PATH sabit, panelinki değil")
        self.assertEqual(panel.devir_ortami({"PATH": "/home/x/.local/bin", "HOME": "", "USER": 5}), {"PATH": panel.DEVIR_PATH, "LANG": "C.UTF-8"},
                         "boş / metin olmayan geçmez")
        self.assertFalse({"ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"} & set(panel.DEVIR_ORTAM_ADLARI), "API anahtarı adı listede hiç yok")
        self.assertEqual(tam["SSH_AUTH_SOCK"], "/tmp/ssh", "saf işlev: girdi değişmez")

    def test_gunluk_izi_yalniz_ilk_sozcuk(self):
        g = panel.devir_gunluk_komut
        self.assertEqual(g("maestro-engine devirler; printenv"), "maestro-engine")
        self.assertEqual(g('maestro-ortak-ara "%s"' % SAHTE_API), "maestro-ortak-ara")
        self.assertEqual(g("X=%s curl x" % SAHTE_OAUTH), "X", "AD=değer önekinin değeri yazılmaz")
        self.assertEqual(g("   " + "a" * 80), "a" * 40)
        for bos in ("", None, 5, "$(id)", "`id`"):
            self.assertEqual(g(bos), "?", repr(bos))

    async def test_reddedilen_adimin_gunlugunde_arguman_yok(self):
        self.komutlar = ["X=%s maestro-engine devirler" % SAHTE_OAUTH, 'maestro-ortak-ara "%s"' % SAHTE_API]
        with self.assertLogs(panel.GUNLUK, level="INFO") as kayit:
            s = await panel.devir_oturumu(G, {})
        self.assertEqual(s["ret"], 2)
        metin = "\n".join(kayit.output)
        self.assertIn("araç=Bash komut=X …", metin)
        self.assertIn("araç=Bash komut=maestro-ortak-ara …", metin)
        self.assertNotIn(SAHTE_OAUTH, metin)
        self.assertNotIn(SAHTE_API, metin)

    def pencere_kapandi(self):
        return [o for o in self.yayin if o.get("t") == "arac_sonuc" and o.get("ust") is None]

    async def test_kapi_ihlali_ve_panele_sorulmadan_ret_ayri(self):
        bitir = 'maestro-engine devir-bitir UBD-12 --sonuc "Bitti."'
        sonuc = lambda tid, hata: {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": tid, "is_error": hata,  # noqa: E731
                                                                            "content": "x"}]}}
        for ad, secenek, komutlar, neden in (
                ("görülmemiş, hatasız", {"ekstra": [sonuc("tu-gizli", False)]}, [bitir], "kapı ihlali"),
                ("reddedilenin hatasız sonucu", {"yalan_ret": True}, ["printenv", bitir], "kapı ihlali"),
                ("izinlinin ikinci sonucu", {"ikinci_sonuc": True}, ["maestro-engine ajanlar", bitir], "kapı ihlali"),
                ("izinlinin ikinci hatalı sonucu", {"ikinci_sonuc": True, "hatali_izin": True}, ["maestro-engine ajanlar", bitir], "kapı ihlali"),
                ("reddedilenin ikinci sonucu", {"ikinci_sonuc": True}, ["printenv"], "kapı ihlali"),
                ("görülmemiş, hatalı (deny kuralı / geçersiz girdi)", {"ekstra": [sonuc("tu-gizli", True)]}, [bitir], panel.DEVIR_SORULMADAN),
                ("kimliksiz, hatalı", {"ekstra": [sonuc(None, True)]}, [bitir], panel.DEVIR_SORULMADAN)):
            with self.subTest(ad):
                self.secenek, self.komutlar, self.killpg[:] = secenek, komutlar, []
                n = len(self.surecler)
                with self.assertLogs(panel.GUNLUK, level="WARNING") as kayit:
                    s = await panel.devir_oturumu(G, {})
                gunluk = "\n".join(r.getMessage() for r in kayit.records if r.levelname == "WARNING")
                self.assertEqual((s["bitirdi"], s["neden"]), (False, neden))
                self.assertTrue(self.surecler[n].olduruldu, "her iki nedende de süreç öldürülür")
                self.assertEqual(self.killpg, [(SahteClaude.pid, signal.SIGKILL)])
                self.assertEqual("ihlal" in gunluk, neden == "kapı ihlali", "WARNING günlüğü yalnız kapı ihlalinde 'ihlal' der")
                self.assertNotIn("printenv", gunluk, "günlükte komut metni yok")
                self.assertEqual(self.pencere_kapandi()[-1]["ozet"].split(" · ")[0], "bitiremedi: " + neden)

    async def test_bir_karar_tek_sonuc_kimlik_yeniden_kullanilamaz(self):
        self.secenek, self.komutlar = {"ayni_kimlik": True}, ["maestro-engine ajanlar", "maestro-engine ajanlar"]
        s = await panel.devir_oturumu(G, {})
        self.assertEqual([y["behavior"] for y in self.surecler[-1].yanitlar], ["allow", "deny"], "sonucu alınmış kimliğe ikinci izin yok")
        self.assertEqual((s["bitirdi"], s["ret"], s["neden"]), (False, 1, ""))

    async def test_bilinmeyen_denetim_istegi_hemen_kapanir(self):
        for istek in ({"subtype": "hook_callback", "callback_id": "x"}, {"subtype": "mcp_message"}, "can_use_tool", None):
            with self.subTest(istek=istek):
                self.secenek = {"ekstra": [{"type": "control_request", "request_id": "r-x", "request": istek}]}
                self.komutlar = ['maestro-engine devir-bitir UBD-12 --sonuc "Bitti."']
                n = len(self.surecler)
                bas = time.monotonic()
                s = await panel.devir_oturumu(G, {})
                self.assertEqual((s["bitirdi"], s["neden"]), (False, "bilinmeyen denetim isteği"))
                self.assertTrue(self.surecler[n].olduruldu)
                self.assertEqual(self.surecler[n].yanitlar, [], "yanıtsız bırakılıp zaman aşımı beklenmez; sonraki adıma izin yok")
                self.assertLess(time.monotonic() - bas, 5)

    async def test_bitirdikten_sonra_ihlal_bitirdi_saymaz(self):
        self.secenek = {"son_ekstra": [{"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "tu-gizli", "is_error": False,
                                                                                  "content": "x"}]}}]}
        self.komutlar = ['maestro-engine devir-bitir UBD-12 --sonuc "Bitti."']
        s = await panel.devir_oturumu(G, {})
        self.assertEqual(self.surecler[-1].yanitlar[0]["behavior"], "allow", "devir-bitir'e izin verildi, sonucu hatasız döndü")
        self.assertEqual((s["bitirdi"], s["neden"]), (False, "kapı ihlali"))
        self.assertEqual(self.pencere_kapandi()[-1]["ozet"], "bitiremedi: kapı ihlali")

    async def test_baslangic_denetimi(self):
        self.komutlar = ['maestro-engine devir-bitir UBD-12 --sonuc "Bitti."']
        for init, alan in ((dict(INIT, tools=["Bash", "Read"]), "tools"), (dict(INIT, mcp_servers=[{"name": "eklenti", "status": "connected"}]), "mcp_servers"),
                           (dict(INIT, permissionMode="bypassPermissions"), "permissionMode"), (dict(INIT, apiKeySource="ANTHROPIC_API_KEY"), "apiKeySource"),
                           ({k: v for k, v in INIT.items() if k != "mcp_servers"}, "mcp_servers"), (None, "init gelmeden araç isteği")):
            with self.subTest(alan=alan):
                self.secenek = {"init": init}
                n = len(self.surecler)
                s = await panel.devir_oturumu(G, {})
                self.assertEqual((s["bitirdi"], s["neden"]), (False, "başlangıç denetimi tutmadı: " + alan))
                self.assertTrue(self.surecler[n].olduruldu)
                self.assertEqual(self.surecler[n].yanitlar, [], "hiçbir adıma izin verilmedi")
        self.secenek = {"init": {k: v for k, v in INIT.items() if k != "apiKeySource"}}
        self.assertTrue((await panel.devir_oturumu(G, {}))["bitirdi"], "apiKeySource yoksa abonelik sayılır")

    async def test_akis_dayanikliligi(self):
        bitir = 'maestro-engine devir-bitir UBD-12 --sonuc "Bitti."'
        self.secenek, self.komutlar = {"ekstra": [b"[1, 2]\n", b'"metin"\n', b"null\n", b"7\n", {"type": "assistant", "message": ["liste"]}]}, [bitir]
        s = await panel.devir_oturumu(G, {})
        self.assertEqual((s["bitirdi"], s["neden"]), (True, ""), "sözlük olmayan satır / ileti atlanır")
        self.secenek = {"asiri": True}
        s = await panel.devir_oturumu(G, {})
        self.assertEqual((s["bitirdi"], s["neden"]), (False, "çıktı okunamadı"))
        self.assertTrue(self.surecler[-1].olduruldu)
        self.assertEqual(self.pencere_kapandi()[-1]["ozet"], "bitiremedi: çıktı okunamadı", "konsoldaki pencere kapanır")

    async def test_hatali_sonuc_bitirdi_sayilmaz_ve_gizli_deger_suzgeci(self):
        self.secenek, self.komutlar = {"hatali_izin": True}, ['maestro-engine devir-bitir UBD-12 --sonuc "Bitti."']
        self.assertFalse((await panel.devir_oturumu(G, {}))["bitirdi"], "izinli devir-bitir hatayla döndüyse bitmiş sayılmaz")
        self.secenek, self.komutlar = {}, ['maestro-engine devir-bitir UBD-12 --sonuc "Belirteç %s"' % SAHTE_BELIRTEC]
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_OAUTH_TOKEN": SAHTE_BELIRTEC}):
            with self.assertLogs(panel.GUNLUK, level="INFO") as kayit:
                s = await panel.devir_oturumu(G, {})
        p = self.surecler[-1]
        self.assertEqual((s["bitirdi"], s["ret"]), (False, 1))
        self.assertEqual(p.yanitlar, [{"behavior": "deny", "message": panel.DEVIR_GIZLI_RET}])
        self.assertNotIn(SAHTE_BELIRTEC, "\n".join(kayit.output))

    async def test_oturum_icinde_hesap_siniri(self):
        self.secenek = {"sonuc": {"type": "result", "subtype": "success", "is_error": True, "result": "You've hit your session limit · resets 3pm"}}
        s = await panel.devir_oturumu(G, {})
        self.assertEqual((s["bitirdi"], s["neden"], s["hesap"]), (False, "abonelik sınırı", True))
        self.secenek = {"sonuc": {"type": "result", "subtype": "error_during_execution", "is_error": True, "result": "API Error: 500"}}
        s = await panel.devir_oturumu(G, {})
        self.assertEqual((s["neden"], s["hesap"]), ("oturum hatayla bitti", False), "sıradan hata sınır değildir")

    async def test_sifirlanma_uctan_uca_hesap_bitis_olur(self):
        sifir = int(time.time()) + 3600
        self.kayit(G, durum="calisiyor", deneme=1, son=time.time())
        panel.DEVIR["calisan"] = G
        self.secenek = {"son_ekstra": [{"type": "rate_limit_event", "rate_limit_info": {"status": "rejected", "resetsAt": sifir, "rateLimitType": "five_hour"}}],
                        "sonuc": {"type": "result", "subtype": "success", "is_error": True, "result": "You've hit your session limit · resets 1pm"}}
        await panel.devir_yurut(G, {"ajan_gorunen": "Gökhan"}, yol=self.yol, istek=self.istek(ACIK(G)))
        k = self.kayitlar()[G]
        self.assertEqual((k["durum"], k["hesap_bitis"], k["deneme"]), ("hesap_siniri", sifir, 0), "rate_limit_event'in sıfırlanma anı kayda geçer")

    async def test_claude_bulunamazsa_surec_acilmaz(self):
        bos = os.path.join(self.d, "bos")
        os.makedirs(bos)
        with mock.patch.object(panel, "CLAUDE", os.path.join(self.d, "yok", "claude")), mock.patch.dict(os.environ, {"PATH": bos}):
            s = await panel.devir_oturumu(G, {})
        self.assertEqual(s["neden"], "süreç başlatılamadı (FileNotFoundError)")
        self.assertEqual(self.surecler, [])
        with mock.patch.object(panel, "CLAUDE", os.path.join(self.d, "yok", "claude")), mock.patch.dict(os.environ, {"PATH": os.path.dirname(self.claude)}):
            self.assertEqual(panel.devir_claude(), self.claude, "CLAUDE yoksa panelin PATH'iyle mutlak yola çözülür")

    async def test_yurut_sonrasi_tek_satir_ve_kayit(self):
        self.kayit(G)
        await self.bir(ACIK(G))
        self.komutlar = ["maestro-engine ac gokhan x"]
        await panel.devir_yurut(G, {"ajan_gorunen": "Gökhan"}, yol=self.yol, istek=self.istek(ACIK(G)))
        self.assertIsNone(panel.DEVIR["calisan"])
        self.assertEqual(self.satirlar(), ["↪️ Devir · UBD-12 bitiremedi (deneme 1/2 · sonuç yazılmadı) · 1 adım reddedildi"])
        self.assertEqual(self.kayitlar()[G]["durum"], "bekliyor")


class KuyrukDayaniklilik(Temel):
    async def test_yarida_kalan_elle_oturum_yeniden_baslatmada_sinirsiz_denenmez(self):
        an = time.time()
        self.kayit("UBD-1", durum="calisiyor", elle=True, deneme=1, son=an - 60)
        for _ in range(4):                            # panel dört kez yeniden başladı (DEVIR["calisan"] boş)
            self.assertEqual(await self.bir(ACIK("UBD-1"), simdi=an), "bekliyor:UBD-1")
        self.assertEqual(self.baslatilan, [])
        k = self.kayitlar()["UBD-1"]
        self.assertEqual((k["elle"], k["deneme"]), (False, 1), "'Şimdi başlat' yalnız yarıda kalan oturum içindi")
        self.kayit("UBD-1", durum="calisiyor", elle=True, deneme=2, son=an - 60)
        self.assertEqual(await self.bir(ACIK("UBD-1"), simdi=an), "birakildi:UBD-1")
        self.assertEqual(len(self.bildirimler), 1)

    async def test_ortak_yanit_vermezse_birakilmaz(self):
        self.kayit(G, durum="calisiyor", deneme=2, son=1.0)
        panel.DEVIR["calisan"] = G
        for istek in (self.istek(hata=panel.OrtakHatasi("bağlantı kurulamadı", 0, False)), self.istek(ACIK("UBD-7"), toplam=5)):
            await panel.devir_sonrasi(G, {"bitirdi": True, "ret": 0, "neden": ""}, yol=self.yol, istek=istek)
            k = self.kayitlar()[G]
            self.assertEqual((k["durum"], k["neden"]), ("bekliyor", "Ortak'tan tam yanıt alınamadı"))
        self.assertEqual(self.bildirimler, [], "sonuç yazılmış olabilir: 'bitiremedi' bildirimi yok")
        self.assertIn("sonuç yazıldı; devrin kapandığı Ortak'tan doğrulanamadı", self.satirlar()[-1])
        self.assertIsNone(panel.DEVIR["calisan"])
        self.kayit(G, durum="calisiyor", deneme=2, son=1.0)
        s = await panel.devir_bir(self.istek(hata=panel.OrtakHatasi("zaman aşımı", 0, False)), self.baslatici, self.yol, sinir=None, acik=True,
                                  mesgul=False, gunluk=10)
        self.assertEqual(s, "ortak_yok,bekliyor:" + G, "yarıda kalan kayıt Ortak'a sorulmadan bırakılmaz")
        s = await panel.devir_bir(self.istek(ACIK("UBD-7"), toplam=5), self.baslatici, self.yol, sinir=None, acik=True, mesgul=False, gunluk=10)
        self.assertEqual(s, "eklendi:UBD-7,bekliyor:%s,basladi:UBD-7" % G, "eksik listede de bırakılmaz, yeniden de denenmez")
        self.assertEqual((self.bildirimler, [g for g, _ in self.baslatilan]), ([], ["UBD-7"]))
        panel.DEVIR["calisan"] = None
        self.assertEqual(await self.bir(ACIK(G, "UBD-7")), "birakildi:%s,bekliyor:UBD-7" % G, "tam yanıtla bırakılır (UBD-7 yarıda kaldı: tekrar aralığı)")
        self.assertEqual(len(self.bildirimler), 1)

    def sayac(self, n=None, an=None):
        d = panel.devir_oku(self.yol)
        if n is not None:
            d["sayac"] = {"gun": panel.devir_gun(an), "n": n}
            panel.devir_yaz(d, self.yol)
        return d["sayac"]["n"]

    async def hesapla_bit(self, g, an, sifirlanma=None, istek=None):
        await panel.devir_sonrasi(g, {"bitirdi": False, "ret": 0, "neden": "abonelik sınırı", "hesap": True, "sifirlanma": sifirlanma}, yol=self.yol,
                                  istek=istek or self.istek(ACIK(g)), simdi=an)

    async def test_oturum_hesap_sinirina_takilirsa_deneme_ve_sayac_sayilmaz_sifirlanmaya_dek_beklenir(self):
        an = 1765600000.0
        T = panel.DEVIR_TEKRAR_SN
        self.kayit(G, durum="calisiyor", deneme=2, son=an - 60)
        self.sayac(3, an)
        panel.DEVIR["calisan"] = G
        await self.hesapla_bit(G, an, sifirlanma=an + 2 * T)
        k = self.kayitlar()[G]
        self.assertEqual((k["durum"], k["deneme"], k["hesap_bitis"]), ("hesap_siniri", 1, an + 2 * T), "son deneme sınıra takıldı: bırakılmaz, sayılmaz")
        self.assertEqual(self.sayac(), 2, "günlük sayaç geri alınır")
        self.assertEqual(self.bildirimler, [])
        self.assertIn("abonelik sınırına takıldı; deneme sayılmadı, yeniden deneme", self.satirlar()[-1])
        for t in (an + 60, an + T + 60, an + 2 * T - 1):    # tekrar aralığı geçse de sıfırlanma gelmeden açılmaz; durum ezilmez
            self.assertEqual(await self.bir(ACIK(G), simdi=t), "hesap_siniri:" + G)
            self.assertIn("abonelik sınırı (devir oturumu; yeniden deneme", self.kayitlar()[G]["neden"])
        self.assertEqual(self.baslatilan, [])
        self.assertEqual(await self.bir(ACIK(G), simdi=an + 2 * T + 60), "basladi:" + G, "sıfırlanma anından sonra açılır")
        self.assertNotIn("hesap_bitis", self.kayitlar()[G])
        self.assertEqual(self.sayac(), 3)

    async def test_sifirlanma_bilinmiyorsa_tekrar_araligi_kadar_beklenir_sayac_eksiye_inmez(self):
        an = 1765600000.0
        self.kayit(G, durum="calisiyor", deneme=1, son=an - 60)
        self.sayac(0, an)
        for sifir in (None, an - 5, "yarın", float("inf")):
            with self.subTest(sifirlanma=sifir):
                panel.DEVIR["calisan"] = G
                await self.hesapla_bit(G, an, sifirlanma=sifir)
                self.assertEqual(self.kayitlar()[G]["hesap_bitis"], an + panel.DEVIR_TEKRAR_SN)
                self.assertEqual(self.sayac(), 0)

    async def test_simdi_baslat_hesap_beklemesini_asar_ayni_sonucta_sayac_yine_geri_alinir(self):
        an = 1765600000.0
        self.kayit(G, durum="hesap_siniri", deneme=0, son=an - 60, hesap_bitis=an + 7200, elle=True)
        self.sayac(4, an)
        self.assertEqual(await self.bir(ACIK(G), simdi=an), "basladi:" + G, "sahibinin açık isteği")
        self.assertEqual(self.sayac(), 5)
        await self.hesapla_bit(G, an + 30, sifirlanma=an + 9000)
        k = self.kayitlar()[G]
        self.assertEqual((k["durum"], k["deneme"], k["elle"], k["hesap_bitis"]), ("hesap_siniri", 0, False, an + 9000))
        self.assertEqual(self.sayac(), 4, "aynı sonuçla bitti: sayaç yine geri alındı")
        self.assertEqual(await self.bir(ACIK(G), simdi=an + 120), "hesap_siniri:" + G)

    async def test_hesap_siniri_dongusu_gunluk_sayaci_tuketmez(self):
        an = 1765584000.0                             # yerel gün içinde kalan iki saatlik benzetim
        oturum = 0
        for t in range(0, 7200, 120):
            s = await self.bir(ACIK("UBD-1", "UBD-2"), simdi=an + t)
            for g in [x.split(":")[1] for x in s.split(",") if x.startswith("basladi:")]:
                oturum += 1
                await self.hesapla_bit(g, an + t + 60, istek=self.istek(ACIK("UBD-1", "UBD-2")))
        self.assertGreater(oturum, 2)
        self.assertEqual(self.sayac(), 0, "sınıra takılan oturumlar günlük sınırı doldurmaz")
        self.assertEqual({self.kayitlar()[g]["deneme"] for g in ("UBD-1", "UBD-2")}, {0})

    async def test_aralik_disi_hesap_bitis_yoklamayi_dusurmez(self):
        an = time.time()
        with open(self.yol, "w", encoding="utf-8") as f:
            json.dump({"kayitlar": {"UBD-1": {"durum": "hesap_siniri", "deneme": 0, "an": 1.0, "son": 0, "hesap_bitis": 1e15},
                                    "UBD-2": {"durum": "hesap_siniri", "deneme": 0, "an": 2.0, "son": 0, "hesap_bitis": 10 ** 300},
                                    "UBD-3": {"durum": "hesap_siniri", "deneme": 0, "an": 3.0, "son": 0, "hesap_bitis": an + 3600}},
                       "sayac": {"gun": "", "n": 0}}, f)
        self.assertEqual([self.kayitlar()[g]["hesap_bitis"] for g in ("UBD-1", "UBD-2", "UBD-3")], [0, 0, an + 3600])
        self.assertEqual(await self.bir(ACIK("UBD-1", "UBD-2", "UBD-3"), simdi=an), "basladi:UBD-1,sirada:UBD-2,hesap_siniri:UBD-3",
                         "bozuk bekleme yoklamayı düşürmez, öteki devirler yürür; olağan bekleme korunur")

    async def test_bozuk_ya_da_gelecekteki_son_yoklamayi_dusurmez(self):
        an = time.time()
        kayit = lambda sira, son: {"durum": "bekliyor", "deneme": 0, "an": float(sira), "son": son}  # noqa: E731
        with open(self.yol, "w", encoding="utf-8") as f:
            json.dump({"kayitlar": {"UBD-1": kayit(1, 1e300), "UBD-2": kayit(2, 1e15), "UBD-3": kayit(3, an + 400 * 86400), "UBD-4": kayit(4, an - 300)},
                       "sayac": {"gun": "", "n": 0}}, f)
        hepsi = ACIK("UBD-1", "UBD-2", "UBD-3", "UBD-4")
        self.assertEqual(await self.bir(hepsi, simdi=an), "basladi:UBD-1,sirada:UBD-2,sirada:UBD-3,bekliyor:UBD-4", "yoklama düşmez, bekleme yok")
        self.assertEqual([self.kayitlar()[g]["son"] for g in ("UBD-1", "UBD-2", "UBD-3", "UBD-4")], [an, 0, 0, an - 300], "bozuk / gelecekteki son 0")
        self.assertEqual(self.kayitlar()["UBD-4"]["neden"], "yeniden deneme %s" % time.strftime("%H:%M", time.localtime(an - 300 + panel.DEVIR_TEKRAR_SN)),
                         "olağan son (şimdi − 5 dk) değişmedi")
        panel.DEVIR["calisan"] = None
        self.assertEqual(await self.bir(hepsi, simdi=an + 60), "bekliyor:UBD-1,basladi:UBD-2,sirada:UBD-3,bekliyor:UBD-4", "öteki devirler yürür")
        self.assertEqual([g for g, _ in self.baslatilan], ["UBD-1", "UBD-2"])

    async def test_aralik_disi_sifirlanma_olagan_tekrar_araligina_doner(self):
        an = time.time()
        on_uc = datetime.datetime.fromtimestamp(an).replace(hour=13, minute=0, second=0, microsecond=0)
        on_uc = (on_uc + datetime.timedelta(days=1) if on_uc.timestamp() <= an else on_uc).timestamp()
        for sifir, beklenen in ((1e15, an + panel.DEVIR_TEKRAR_SN), (an + 400 * 86400, an + panel.DEVIR_TEKRAR_SN),
                                (10 ** 300, an + panel.DEVIR_TEKRAR_SN), (on_uc, on_uc), (an + 7 * 86400, an + 7 * 86400)):
            with self.subTest(sifirlanma=sifir):
                self.kayit(G, durum="calisiyor", deneme=1, son=an - 60)
                panel.DEVIR["calisan"] = G
                await self.hesapla_bit(G, an, sifirlanma=sifir)
                self.assertEqual(self.kayitlar()[G]["hesap_bitis"], beklenen)
                self.assertIsNone(panel.DEVIR["calisan"])

    async def test_hesap_siniri_ve_ortak_yok_birlikte(self):
        an = 1765600000.0
        self.kayit(G, durum="calisiyor", deneme=2, son=an - 60)
        panel.DEVIR["calisan"] = G
        await self.hesapla_bit(G, an, sifirlanma=an + 600, istek=self.istek(hata=panel.OrtakHatasi("bağlantı kurulamadı", 0, False)))
        k = self.kayitlar()[G]
        self.assertEqual((k["durum"], k["deneme"]), ("hesap_siniri", 1))
        self.assertEqual(self.bildirimler, [])
        self.assertIsNone(panel.DEVIR["calisan"])

    async def test_ozellik_kapaliyken_deneme_siniri_birakmaz(self):
        self.kayit(G, durum="bekliyor", deneme=2, son=1.0)
        self.assertEqual(await self.bir(ACIK(G), acik=False), "kapali:" + G)
        k = self.kayitlar()[G]
        self.assertEqual((k["durum"], k["deneme"]), ("kapali", 2), "bırakılmaz, deneme olduğu gibi kalır")
        self.assertEqual((self.bildirimler, self.baslatilan), ([], []))
        self.assertEqual(await self.bir(ACIK(G), acik=True), "birakildi:" + G, "açılınca (tam yanıtla) bırakılır")
        self.assertEqual(len(self.bildirimler), 1)

    async def test_oturum_sonu_sorgusu_beklenmedik_hatada_kilit_kalmaz(self):
        self.kayit(G, durum="calisiyor", deneme=1)
        panel.DEVIR["calisan"] = G

        async def bozuk(*a, **k):
            raise RuntimeError("beklenmedik")
        await panel.devir_sonrasi(G, {"bitirdi": False, "ret": 0, "neden": ""}, yol=self.yol, istek=bozuk)
        self.assertIsNone(panel.DEVIR["calisan"])
        self.assertEqual(self.kayitlar()[G]["durum"], "bekliyor")

    async def test_tek_oturum_calisirken_ikincisi_sirada(self):
        self.kayit("UBD-1", durum="calisiyor", deneme=1, son=time.time())
        panel.DEVIR["calisan"] = "UBD-1"
        self.assertEqual(await self.bir(ACIK("UBD-1", "UBD-2"), gunluk=10), "eklendi:UBD-2,calisiyor:UBD-1,sirada:UBD-2")
        self.assertEqual(self.baslatilan, [], "günlük sınır bolken de ikinci oturum açılmaz")
        self.assertEqual(self.kayitlar()["UBD-2"]["neden"], "başka devir çalışıyor")

    async def test_calisan_kayit_tam_listede_yoksa_da_silinmez(self):
        self.kayit("UBD-1", durum="calisiyor", deneme=1, son=time.time())
        panel.DEVIR["calisan"] = "UBD-1"
        self.assertEqual(await self.bir([]), "calisiyor:UBD-1")
        self.assertIn("UBD-1", self.kayitlar())

    def geciken(self, devirler):
        """Yanıtı kapı açılana dek bekleyen sahte Ortak (yoklama Ortak'ı beklerken başka iş olur)."""
        kapi, geldi = asyncio.Event(), asyncio.Event()

        async def f(yontem, yol, govde=None, sure=25):
            geldi.set()
            await kapi.wait()
            return {"tamam": True, "veri": {"devirler": devirler, "toplam": len(devirler)}}
        return f, kapi, geldi

    async def test_yoklama_beklerken_oturum_biter_kapanan_geri_eklenmez(self):
        self.kayit("UBD-1", durum="calisiyor", deneme=1, son=time.time())
        panel.DEVIR["calisan"] = "UBD-1"
        istek, kapi, geldi = self.geciken(ACIK("UBD-1"))                # UBD-1 kapanmadan önceki liste
        yoklama = asyncio.create_task(panel.devir_bir(istek, self.baslatici, self.yol, sinir=None, acik=True, mesgul=False, gunluk=10))
        await geldi.wait()
        await panel.devir_sonrasi("UBD-1", {"bitirdi": True, "ret": 0, "neden": ""}, yol=self.yol, istek=self.istek([]))   # YALNIZ oturum sonu
        kapi.set()
        self.assertEqual(await yoklama, "bos")
        self.assertEqual((self.kayitlar(), self.baslatilan), ({}, []), "kapanan UBD-1 geri eklenmez, ona ikinci oturum açılmaz")

    async def test_yoklama_beklerken_olay_gelir_yeni_devir_dusurulmez(self):
        istek, kapi, geldi = self.geciken([])                           # UBD-3 gelmeden önceki (tam, boş) liste
        yoklama = asyncio.create_task(panel.devir_bir(istek, self.baslatici, self.yol, sinir=None, acik=True, mesgul=False, gunluk=10))
        await geldi.wait()
        panel.devir_olay_ekle({"tur": "maestro_devir", "tanitici": "UBD-3", "ajan": "gokhan"}, yol=self.yol, acik=True)   # YALNIZ yeni devir olayı
        kapi.set()
        self.assertEqual(await yoklama, "basladi:UBD-3", "yeni gelen devir 'kapandı' diye düşürülmez")
        self.assertEqual((set(self.kayitlar()), [g for g, _ in self.baslatilan]), ({"UBD-3"}, ["UBD-3"]))

    async def test_eszamanli_iki_yoklama_kapanan_devri_geri_eklemez(self):
        self.kayit("UBD-8")
        bayat, kapi, geldi = self.geciken(ACIK("UBD-8"))                # B: kapanmadan önceki liste, geç döner
        b = asyncio.create_task(panel.devir_bir(bayat, self.baslatici, self.yol, sinir=None, acik=True, mesgul=False, gunluk=10))
        await geldi.wait()
        a = await panel.devir_bir(self.istek([]), self.baslatici, self.yol, sinir=None, acik=True, mesgul=False, gunluk=10)   # A: taze liste
        self.assertEqual(a, "kapandi:UBD-8")
        kapi.set()
        self.assertEqual(await b, "bos")
        self.assertEqual((self.kayitlar(), self.baslatilan), ({}, []), "kapanmış devre oturum açılmaz")

    async def test_bozuk_kayit_alanlari_yoklamayi_durdurmaz(self):
        with open(self.yol, "w", encoding="utf-8") as f:
            json.dump({"kayitlar": {"UBD-1": {"durum": "bekliyor", "deneme": -3, "an": "dün", "son": "x", "elle": False},
                                    "UBD-2": {"durum": "bekliyor", "deneme": 1, "an": [1], "son": float("nan")},
                                    "UBD-3": {"durum": "bekliyor", "deneme": 0, "an": 10 ** 400, "son": -(10 ** 400), "hesap_bitis": 10 ** 400}},
                       "sayac": {"gun": "", "n": 0}}, f)
        k = panel.devir_oku(self.yol)["kayitlar"]
        self.assertEqual([(k[g]["deneme"], k[g]["an"], k[g]["son"]) for g in ("UBD-1", "UBD-2", "UBD-3")], [(0, 0, 0), (1, 0, 0), (0, 0, 0)],
                         "float'a sığmayan dev tamsayı (OverflowError) 0 sayılır")
        self.assertEqual((k["UBD-3"]["hesap_bitis"], "hesap_bitis" in k["UBD-1"]), (0, False))
        self.assertEqual([panel.devir_sayi(v) for v in (10 ** 300, 1.5, True, "1", float("inf"), -1)], [10 ** 300, 1.5, 0, 0, 0, 0])
        self.assertEqual(await self.bir(ACIK("UBD-1", "UBD-2", "UBD-3")), "basladi:UBD-1,sirada:UBD-2,sirada:UBD-3")


class BaslatmaHatasi(Temel):
    async def test_baslatilamazsa_calisan_asili_kalmaz(self):
        def bozuk(g, k):
            raise RuntimeError("görev oluşturulamadı")
        s = await panel.devir_bir(self.istek(ACIK("UBD-1", "UBD-2")), bozuk, self.yol, sinir=None, acik=True, mesgul=False, gunluk=10)
        self.assertEqual(s, "eklendi:UBD-1,eklendi:UBD-2,bekliyor:UBD-1,sirada:UBD-2")
        self.assertIsNone(panel.DEVIR["calisan"])
        k = self.kayitlar()["UBD-1"]
        self.assertEqual((k["durum"], k["neden"], k["deneme"]), ("bekliyor", "oturum başlatılamadı (RuntimeError)", 1), "deneme sayılmış kalır")
        self.assertEqual(panel.devir_oku(self.yol)["sayac"]["n"], 1)
        with mock.patch.object(panel, "DEVIR_TEKRAR_SN", 0):
            s = await panel.devir_bir(self.istek(ACIK("UBD-1", "UBD-2")), self.baslatici, self.yol, sinir=None, acik=True, mesgul=False, gunluk=10)
        self.assertEqual(s, "basladi:UBD-1,sirada:UBD-2", "sonraki yoklamada yeniden denenebilir")
        self.assertEqual(self.baslatilan, [("UBD-1", 2)])


class Uclar(Temel):
    """GET /api/ortak/devir (aynı kaynak) ve POST /api/ortak/devir/<görev>/<baslat|birak> (ag_kapi)."""

    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.tetik, self.hesap = [], None
        for ad, deger in (("devir_tetikle", lambda: self.tetik.append(1)), ("hesap_siniri", lambda an=None, mod=None, sifir=None: self.hesap)):
            y = mock.patch.object(panel, ad, deger)
            y.start()
            self.addCleanup(y.stop)

    async def liste(self):
        r = await self.c.get("/api/ortak/devir", headers={"Origin": self.kaynak})
        self.assertEqual(r.status, 200)
        self.assertIn("no-store", r.headers.get("Cache-Control", ""))
        return await r.json()

    async def test_liste_alanlari_ozellik_ve_sayac(self):
        self.kayit("UBD-1", an=5.0, ajan_gorunen="<img src=x onerror=alert(1)>", baslik="<script>alert(1)</script>")
        self.kayit("UBD-2", an=1.0, durum="birakildi", deneme=2)
        j = await self.liste()
        self.assertEqual((j["acik"], j["gunluk"], j["calisan"], j["hesap"]), (False, {"n": 0, "sinir": 10}, None, ""))
        self.assertEqual([x["gorev"] for x in j["devirler"]], ["UBD-2", "UBD-1"], "en eski önce")
        x = j["devirler"][1]
        self.assertEqual((x["gorev_url"], x["ajan"], x["durum"], x["deneme"], x["deneme_sinir"]),
                         ("https://engine.ornek.com/UBD/issues/UBD-1", "gokhan", "sirada", 0, 2))
        self.assertEqual(x["baslik"], "<script>alert(1)</script>", "ajan metni düz veri olarak gider; sayfa yalnız textContent ile yazar")
        self.assertEqual(self.ortak.cagrilar, [], "liste ucu Ortak'a gitmez")
        self.ayar.update(MAESTRO_DEVIR_TUR="1", MAESTRO_DEVIR_GUNLUK="3")
        d = panel.devir_oku(self.yol)
        d["sayac"] = {"gun": panel.devir_gun(time.time()), "n": 2}
        panel.devir_yaz(d, self.yol)
        self.hesap = "API yedeğinde (abonelik sınırı)"
        j = await self.liste()
        self.assertEqual((j["acik"], j["gunluk"], j["hesap"]), (True, {"n": 2, "sinir": 3}, "API yedeğinde (abonelik sınırı)"))
        r = await self.c.get("/api/ortak/devir", headers={"Origin": "https://kotu.example"})
        self.assertEqual(r.status, 403)

    async def test_baslat_sifirlar_ozellik_kapaliyken_tek_oturum_yurur(self):
        self.kayit("UBD-1", durum="birakildi", deneme=2, son=500.0, neden="2 denemede bitmedi")
        r = await self.yaz("/api/ortak/devir/UBD-1/baslat", {})
        j = await r.json()
        self.assertEqual((r.status, j["metin"]), (200, "UBD-1 sıraya alındı"))
        k = self.kayitlar()["UBD-1"]
        self.assertEqual((k["durum"], k["deneme"], k["son"], k["elle"]), ("sirada", 0, 0, True))
        self.assertEqual(self.tetik, [1], "yoklama tetiklendi")
        self.assertEqual(await self.bir(ACIK("UBD-1"), acik=False), "basladi:UBD-1", "özellik kapalıyken de elle başlatılan yürür")
        r = await self.yaz("/api/ortak/devir/UBD-1/birak", {})
        self.assertEqual(r.status, 409, "çalışan oturumun kaydı değiştirilmez")
        await panel.devir_sonrasi("UBD-1", {"bitirdi": False, "ret": 0, "neden": ""}, yol=self.yol, istek=self.istek(ACIK("UBD-1")))
        self.assertEqual(await self.bir(ACIK("UBD-1"), acik=False, simdi=time.time() + 7200), "kapali:UBD-1",
                         "özellik kapalı: elle başlatılan bir kez yürür, kendiliğinden yeniden denenmez")

    async def test_birak_yalniz_yerel_bildirimsiz(self):
        self.kayit("UBD-1")
        r = await self.yaz("/api/ortak/devir/UBD-1/birak", {})
        j = await r.json()
        self.assertEqual((r.status, j["devir"]["durum"]), (200, "birakildi"))
        self.assertIn("Ortak'taki devir açık kalır", j["metin"])
        self.assertEqual((self.kayitlar()["UBD-1"]["durum"], self.kayitlar()["UBD-1"]["neden"]), ("birakildi", "sahibi bıraktı"))
        self.assertEqual(self.ortak.cagrilar, [], "Engine'e / Ortak'a hiçbir şey gitmez")
        self.assertEqual((self.tetik, self.bildirimler), ([], []), "elle bırakmada bildirim yok")
        self.assertEqual(await self.bir(ACIK("UBD-1")), "birakildi:UBD-1", "kayıt durur: eşitleme yeniden eklemez, kendiliğinden denenmez")
        self.kayit("UBD-2", durum="birakildi", deneme=2, neden="2 denemede bitmedi")
        j = await (await self.c.get("/api/ortak/devir", headers={"Origin": self.kaynak})).json()
        self.assertEqual({x["gorev"]: x["gizli"] for x in j["devirler"]}, {"UBD-1": True, "UBD-2": False}, "yalnız sahibinin bıraktığı gizlenir")

    async def test_hesap_ve_gunluk_sinir_elle_baslatmada_da_gecerli(self):
        self.kayit("UBD-1")
        self.hesap = "abonelik sınırı (sıfırlanma 14:00)"
        j = await (await self.yaz("/api/ortak/devir/UBD-1/baslat", {})).json()
        self.assertEqual(j["metin"], "UBD-1 sıraya alındı; şimdilik bekler: abonelik sınırı (sıfırlanma 14:00)")
        self.hesap = None
        d = panel.devir_oku(self.yol)
        d["sayac"] = {"gun": panel.devir_gun(time.time()), "n": 10}
        panel.devir_yaz(d, self.yol)
        j = await (await self.yaz("/api/ortak/devir/UBD-1/baslat", {})).json()
        self.assertEqual(j["metin"], "UBD-1 sıraya alındı; şimdilik bekler: günlük sınır doldu (10)")
        self.assertEqual(await panel.devir_bir(self.istek(ACIK("UBD-1")), self.baslatici, self.yol, sinir=None, acik=False, mesgul=False),
                         "bekliyor:UBD-1", "elle başlatma günlük sınırı aşamaz")
        self.assertEqual(await self.bir(ACIK("UBD-1"), sinir="abonelik sınırı"), "hesap_siniri:UBD-1")
        self.assertEqual(self.baslatilan, [])

    async def test_bilinmeyen_ve_gecersiz_tanitici(self):
        r = await self.yaz("/api/ortak/devir/UBD-9/baslat", {})
        self.assertEqual(r.status, 404)
        for yol in ("/api/ortak/devir/ubd-9/baslat", "/api/ortak/devir/UBD-9/sil", "/api/ortak/devir/UBD-9%3Bid/birak", "/api/ortak/devir/UBD-12345678/birak"):
            r = await self.yaz(yol, {})
            self.assertIn(r.status, (404, 405), yol)
        self.assertEqual(self.tetik, [])

    async def test_kapisiz_yazma_reddedilir_maestro_ve_masa_ulasamaz(self):
        self.kayit("UBD-1")
        durumlar = {"Origin yok": {"Origin": None}, "başka kaynak": {"Origin": "https://kotu.example"}, "özel başlık yok": {"X-Maestro-Posta": None},
                    "belirteç yok": {"Cf-Access-Jwt-Assertion": None}, "başka kişi": {"Cf-Access-Jwt-Assertion": TPO.jwt_uret(email="baskasi@ornek.com")},
                    "yerel anahtar taşıyan istek": {"X-Maestro-Yerel": "x"}}
        for islem in ("baslat", "birak"):
            yol = "/api/ortak/devir/UBD-1/" + islem
            for ad, baslik in durumlar.items():
                with self.subTest(islem=islem, durum=ad):
                    self.assertEqual((await self.yaz(yol, {}, **baslik)).status, 403)
            self.assertEqual((await self.c.post(yol, json={})).status, 403, "yerel süreç (Maestro'nun curl'ü), başlıksız")
            self.assertTrue(panel.HER_ZAMAN_KORUMA.search("curl -s -X POST http://127.0.0.1:8081" + yol), yol)
            self.assertFalse(TPO.masa.http_izinli("POST", yol, yol), yol)
        self.assertTrue(panel.HER_ZAMAN_KORUMA.search("curl -s http://127.0.0.1:8081/api/ortak/devir"))
        self.assertFalse(TPO.masa.http_izinli("GET", "/api/ortak/devir", "/api/ortak/devir"))
        with open(AYAR_GERCEK, encoding="utf-8") as f:
            self.assertIn("Bash(*/api/ortak/*)", json.load(f)["permissions"]["deny"])
        k = self.kayitlar()["UBD-1"]
        self.assertEqual((k["durum"], k["elle"], self.tetik), ("sirada", False, []), "kapıdan geçmeyen istek kayda dokunmaz")


class OlaySatiri(Temel):
    """Engine olay satırının yapısal alanları (engine_olay_alanlari): bağlantıyı panel kurar; ajan metni alan olmaz."""

    async def asyncSetUp(self):
        await super().asyncSetUp()

        async def kanal(acil=False, liste=None, kaynak="bildirim"):
            return "sessiz", "sınama"
        y = mock.patch.object(panel, "bildirim_kanali_karar", kanal)
        y.start()
        self.addCleanup(y.stop)

    def test_alanlar(self):
        a = panel.engine_olay_alanlari
        self.assertEqual(a({"tur": "onay_bekliyor", "tanitici": "UBD-7", "ajan": "feride", "baslik": "x"}),
                         {"engine": "onay_bekliyor", "gorev": "UBD-7", "gorev_url": "https://engine.ornek.com/UBD/issues/UBD-7", "ajan": "feride"})
        self.assertEqual(a({"tur": "beceri_kart", "tanitici": "B-12", "ajan": "maestro"}), {"engine": "beceri_kart", "ajan": "maestro"}, "beceri tanıtıcısı görev değil")
        self.assertEqual(a({"tur": "gorev_bitti", "tanitici": "UBD-7", "gorev_url": "javascript:alert(1)"})["gorev_url"],
                         "https://engine.ornek.com/UBD/issues/UBD-7", "bağlantı olaydan alınmaz, panel kurar")
        self.assertEqual(a({"tur": "bilinmeyen", "tanitici": 'UBD-7"><script>', "ajan": "../kotu"}), {})
        self.assertEqual(a({"tur": ["onay_bekliyor"], "tanitici": 7, "ajan": None}), {})
        self.assertEqual(a({}), {})
        self.assertEqual(a({"tur": "gorev_bitti", "tanitici": "UBD-\u0663"}), {"engine": "gorev_bitti"}, "tanıtıcıda yalnız ASCII rakam")
        self.assertIsNone(panel.devir_olay_ekle({"tur": "maestro_devir", "tanitici": "UBD-\u0663"}, yol=self.yol))

    async def test_olay_satirinda_alanlar_ve_metin(self):
        for o in ({"id": 1, "tur": "onay_bekliyor", "tanitici": "UBD-7", "ajan": "feride", "gorunen": "Feride", "baslik": "Ekstre yanıtı"},
                  {"id": 2, "tur": "gorev_bitti", "tanitici": "x-1", "ajan": "Gökhan Demir", "baslik": "B"}):
            await panel.engine_olay_bildir(o)
        a, b = [x for x in self.yayin if x.get("t") == "sistem_mesaj"]
        self.assertEqual(a, {"t": "sistem_mesaj", "metin": "🟠 Engine · Feride onayınızı bekliyor: Ekstre yanıtı (UBD-7)", "engine": "onay_bekliyor",
                             "gorev": "UBD-7", "gorev_url": "https://engine.ornek.com/UBD/issues/UBD-7", "ajan": "feride"})
        self.assertEqual(b, {"t": "sistem_mesaj", "metin": "✅ Engine · Gökhan bitirdi: B", "engine": "gorev_bitti"}, "geçersiz tanıtıcı / ajan anahtarı alan olmaz")
        self.assertEqual(self.kayitlar(), {}, "devir dışı olay kayıt düşmez")

    async def test_ozellik_kapaliyken_olay_oturum_tetiklemez_ve_dosya_sizmaz(self):
        sizinti = os.path.join(panel.PANEL_KOK, "devir.json")
        vardi = os.path.exists(sizinti)
        tetik = []
        with mock.patch.object(panel, "devir_acik", lambda o=None: False), mock.patch.object(panel, "devir_tetikle", lambda: tetik.append(1)):
            await panel.engine_olay_bildir({"id": 9, "tur": "maestro_devir", "tanitici": "UBD-5", "ajan": "gokhan", "gorunen": "Gökhan", "baslik": "B"})
        self.assertEqual(tetik, [])
        self.assertEqual(self.kayitlar()["UBD-5"]["durum"], "kapali")
        self.assertEqual(os.path.exists(sizinti), vardi, "kayıt geçici yola yazıldı; panel klasörüne devir.json sızmadı")


class IcTurVeNeden(TPM.PanelMasaTemel):
    """kullanici.ic (panelin kendi açtığı tur: beceri revize / rutin) ve onay.neden (otomatik onay açıkken kart neden çıktı)."""

    async def test_ic_tur_rozeti_yalniz_panelin_alanindan(self):
        o = panel.OTURUM
        await o.gonder({"metin": "[Rutin · Sabah] hava nasıl", "sesli": False, "ekler": [], "hizli_yok": True, "rutin": True})
        self.assertEqual(self.yayin("kullanici")[-1]["ic"], "rutin")
        await o.gonder({"metin": "beceri revize istemi", "sesli": False, "ekler": [], "hizli_yok": True, "beceri": True})
        self.assertEqual(self.yayin("kullanici")[-1]["ic"], "beceri")
        await o.gonder({"metin": "merhaba", "sesli": False, "ekler": []})
        self.assertNotIn("ic", self.yayin("kullanici")[-1])
        gelen = []
        eski = o.sira_ekle
        o.sira_ekle = gelen.append
        self.addCleanup(setattr, o, "sira_ekle", eski)
        async with self.c.ws_connect("/ws") as ws:            # tarayıcı iç tur alanlarını veremez (iletinin alanlarını panel seçer)
            await ws.send_json({"t": "kullanici", "metin": "sahte iç tur", "beceri": True, "rutin": True, "ic": "beceri"})
            for _ in range(150):
                if gelen:
                    break
                await asyncio.sleep(0.02)
        self.assertEqual(len(gelen), 1)
        self.assertFalse({"beceri", "rutin", "ic"} & set(gelen[0]))

    async def test_ic_turun_yaniti_da_rozetli_gecmiste(self):
        """2026-12-13: beceri revize turunun yanıtı sohbette olağan Maestro iletisi gibi göründü. Yeniden bağlanan konsol geçmişten
        çizer: iç turun asistan kaydı turun ic alanını taşır (konsol: etiket.js yanitRozeti)."""
        o = panel.OTURUM
        await o.gonder({"metin": "beceri revize istemi", "sesli": False, "ekler": [], "hizli_yok": True, "beceri": True})
        await o.isle({"type": "assistant", "message": {"content": [{"type": "text", "text": "B-8 v8 verildi."}]}})
        self.assertIsInstance(o.gecmis[-1]["saat"], float)
        self.assertEqual(o.gecmis[-1], {"saat": o.gecmis[-1]["saat"], "t": "asistan", "metin": "B-8 v8 verildi.", "ic": "beceri"})
        await o.gonder({"metin": "merhaba", "sesli": False, "ekler": []})
        await o.isle({"type": "assistant", "message": {"content": [{"type": "text", "text": "Merhaba."}]}})
        self.assertIsInstance(o.gecmis[-1]["saat"], float)
        self.assertEqual(o.gecmis[-1], {"saat": o.gecmis[-1]["saat"], "t": "asistan", "metin": "Merhaba."}, "sahibinin turunun yanıtı rozetsiz")

    async def test_neden_yalniz_otomatik_onay_acikken_karar_degismez(self):
        o = panel.OTURUM
        await self.kart("n1", "head /etc/maestro/ops.env")
        self.assertNotIn("neden", self.yayin("onay")[-1], "otomatik onay kapalı: neden yazılmaz")
        o.oto_bitis = panel.oto_saati() + 600
        await self.kart("n2", "head /etc/maestro/ops.env")
        son = self.yayin("onay")[-1]
        self.assertEqual((son["id"], son["oto"], son["neden"]), ("n2", False, "koruma"))
        self.assertIn("n2", o.bekleyen, "kart sahibini bekliyor (karar mantığı değişmedi)")
        await self.kart("n3", "rm -rf /tmp/deneme")
        son = self.yayin("onay")[-1]
        self.assertEqual((son["id"], son["oto"]), ("n3", True))
        self.assertNotIn("neden", son, "kendiliğinden geçen kartta neden yok")


if __name__ == "__main__":
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    unittest.main()
