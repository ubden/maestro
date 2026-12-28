# -*- coding: utf-8 -*-
"""maestro-takvim: takvimi bağlayıcıdan tek çağrıyla okur; sabit yol (yalnız graph_get /me/calendarView), doğru gün sınırı ve saat dilimi.

Sahte bağlayıcı gerçek node ile koşar (node yoksa atlanır); ağ ve gerçek kimlik yok.
Çalıştırma:  python3 -W error -m unittest test_takvim -v   (sunucu/pi/lib içinde)
"""
import contextlib
import datetime as dt
import importlib.machinery
import importlib.util
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
import zoneinfo
from unittest import mock

BURA = os.path.dirname(os.path.abspath(__file__))
YOL = os.path.join(os.path.dirname(BURA), "bin", "maestro-takvim")
_y = importlib.machinery.SourceFileLoader("maestro_takvim", YOL)
sys.dont_write_bytecode = True
takvim = importlib.util.module_from_spec(importlib.util.spec_from_loader("maestro_takvim", _y))
_y.exec_module(takvim)
LIZBON = zoneinfo.ZoneInfo("Europe/Lisbon")
SIMDI = dt.datetime(2027, 3, 27, 15, 30, tzinfo=LIZBON)          # ertesi gün yaz saatine geçilir


def olay(konu, bas, son, **ek):
    return {"subject": konu, "start": {"dateTime": bas + ".0000000", "timeZone": "Europe/Lisbon"}, "end": {"dateTime": son + ".0000000", "timeZone": "Europe/Lisbon"}, **ek}


class Temel(unittest.TestCase):
    def ana(self, *a, liste=(), eksik=False, hata=None):
        self.cagri = []

        def cagir(bas, son, dilim):
            self.cagri.append((bas.isoformat(), son.isoformat(), dilim.key))
            if hata:
                raise hata
            return list(liste), eksik
        c, h = io.StringIO(), io.StringIO()
        with mock.patch.object(takvim, "cagir", cagir), mock.patch.object(takvim, "saat_dilimi", lambda: LIZBON), \
                contextlib.redirect_stdout(c), contextlib.redirect_stderr(h):
            kod = takvim.ana(list(a), simdi=SIMDI)
        return kod, c.getvalue(), h.getvalue()


class Aralik(Temel):
    def test_gun_sinirlari(self):
        for a, bas, son in (((), "2027-03-27T00:00:00+00:00", "2027-03-28T00:00:00+00:00"), (("yarin",), "2027-03-28T00:00:00+00:00", "2027-03-29T00:00:00+01:00"),
                            (("hafta",), "2027-03-27T00:00:00+00:00", "2027-04-03T00:00:00+01:00"), (("--gun", "2"), "2027-03-27T00:00:00+00:00", "2027-03-29T00:00:00+01:00"),
                            (("siradaki",), "2027-03-27T15:30:00+00:00", "2027-04-10T00:00:00+01:00")):
            with self.subTest(a=a):
                self.assertEqual(self.ana(*a)[0], 0)
                self.assertEqual(self.cagri, [(bas, son, "Europe/Lisbon")])

    def test_kullanim(self):
        for a in (("--gun", "0"), ("--gun", "61"), ("dun",)):
            with self.assertRaises(SystemExit) as h:
                self.ana(*a)
            self.assertEqual(h.exception.code, 2)


class Yazim(Temel):
    LISTE = [olay("Öğle", "2027-03-27T12:00:00", "2027-03-27T13:00:00", location={"displayName": "Oda 2"}, organizer={"emailAddress": {"name": "Deniz"}},
                  onlineMeeting={"joinUrl": "https://toplanti.example/1"}),
             olay("Tatil", "2027-03-27T00:00:00", "2027-03-29T00:00:00", isAllDay=True), olay("İptal: x", "2027-03-27T09:00:00", "2027-03-27T10:00:00", isCancelled=True),
             olay("Akşam\nkonu", "2027-03-27T16:00:00", "2027-03-27T17:00:00")]

    def test_satirlar(self):
        kod, c, _ = self.ana(liste=self.LISTE)
        self.assertEqual(kod, 0)
        self.assertEqual(c.split("\n"), ["27.03.2027: 3 kayıt (Europe/Lisbon)", takvim.VERI_ISARETI, "27.03 Cmt - 28.03 Paz tüm gün · Tatil",
                                         "27.03 Cmt 12:00-13:00 · Öğle · Oda 2 · Deniz · https://toplanti.example/1", "27.03 Cmt 16:00-17:00 · Akşam konu", ""])

    def test_bos_eksik_siradaki_json(self):
        self.assertEqual(self.ana()[1], "27.03.2027: kayıt yok (Europe/Lisbon)\n")
        self.assertIn("liste eksik", self.ana(liste=self.LISTE, eksik=True)[1])
        self.assertIn("Akşam konu", self.ana("siradaki", liste=self.LISTE)[1])
        self.assertNotIn("Öğle", self.ana("siradaki", liste=self.LISTE)[1])
        self.assertEqual([x["konu"] for x in json.loads(self.ana("--json", liste=self.LISTE)[1])], ["Tatil", "Öğle", "Akşam konu"])

    def test_anlik_ag_hatasi_bir_kez_yeniden_denenir(self):
        for hatalar, beklenen, cagri in (([takvim.AgHatasi("HATA: fetch failed")], 0, 2), ([takvim.AgHatasi("HATA: fetch failed")] * 3, 1, 2),
                                         ([takvim.Hata("HATA: giriş yok")] * 3, 1, 1)):
            sira, sayi = list(hatalar), []

            def cagir(*_):
                sayi.append(1)
                if sira:
                    raise sira.pop(0)
                return [], False
            with self.subTest(beklenen=beklenen, cagri=cagri), mock.patch.object(takvim, "cagir", cagir), mock.patch.object(takvim.time, "sleep"), \
                    mock.patch.object(takvim, "saat_dilimi", lambda: LIZBON), contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual((takvim.ana(["bugun"], simdi=SIMDI), len(sayi)), (beklenen, cagri))

    def test_hata_uydurmaz(self):
        self.assertEqual(self.ana(hata=takvim.Hata("bağlı değil", 78))[::2], (78, "maestro-takvim: bağlı değil\n"))
        kod, c, h = self.ana(liste=[{"subject": "x"}])
        self.assertEqual((kod, c), (1, ""))


@unittest.skipUnless(shutil.which("node"), "node yok")
class Baglayici(unittest.TestCase):
    """cagir(): gerçek süreç, sahte bağlayıcı."""

    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.d = d.name
        for ad, deger in (("BAGLAYICI", os.path.join(self.d, "index.mjs")), ("CLAUDE_AYARI", os.path.join(self.d, "claude.json")), ("SURE", 5)):
            p = mock.patch.object(takvim, ad, deger)
            p.start()
            self.addCleanup(p.stop)
        self.yaz("claude.json", json.dumps({"mcpServers": {"m": {"command": "baska", "env": {"M365_CLIENT_ID": "c", "M365_TENANT_ID": "t"}}}}))

    def yaz(self, ad, metin):
        with open(os.path.join(self.d, ad), "w", encoding="utf-8") as f:
            f.write(metin)

    def sunucu(self, yanit):
        self.yaz("index.mjs", "import rl from 'node:readline'; import fs from 'node:fs';\n"
                 "rl.createInterface({input: process.stdin}).on('line', (s) => { const m = JSON.parse(s); if (m.id !== 2) { console.log(JSON.stringify({id: m.id, result: {}})); return; }\n"
                 "fs.writeFileSync(%s, JSON.stringify([m.params, process.env.M365_CLIENT_ID])); %s });\n" % (json.dumps(os.path.join(self.d, "istek.json")), yanit))

    def cagir(self):
        return takvim.cagir(SIMDI, SIMDI + dt.timedelta(days=1), LIZBON)

    def test_sabit_okuma_yolu(self):
        self.sunucu("setTimeout(() => console.log(JSON.stringify({id: 2, result: {content: [{type: 'text', text: JSON.stringify({value: [{a: 1}], devami_var: true})}]}})), 200);")
        self.assertEqual(self.cagir(), ([{"a": 1}], True))
        with open(os.path.join(self.d, "istek.json"), encoding="utf-8") as f:
            p, kimlik = json.load(f)
        self.assertEqual((p["name"], p["arguments"]["path"], kimlik), ("graph_get", "/me/calendarView", "c"))
        self.assertEqual(p["arguments"]["query"]["startDateTime"], "2027-03-27T15:30:00+00:00")

    def test_hatalar(self):
        for yanit, soz in (("console.log(JSON.stringify({id: 2, result: {isError: true, content: [{type: 'text', text: 'HATA: giriş yok'}]}}));", "giriş yok"),
                           ("console.log(JSON.stringify({id: 2, result: {content: [{type: 'text', text: '{yarım'}]}}));", "daha az gün"),
                           ("process.exit(3);", "yanıt vermeden kapandı"), ("console.log('x');", "okunamadı")):
            self.sunucu(yanit)
            with self.subTest(soz=soz), self.assertRaisesRegex(takvim.Hata, soz):
                self.cagir()

    def test_ag_hatasi_ayrilir(self):
        self.sunucu("console.log(JSON.stringify({id: 2, result: {isError: true, content: [{type: 'text', text: 'HATA: fetch failed'}]}}));")
        with self.assertRaises(takvim.AgHatasi):
            self.cagir()

    def test_yanitsiz_baglayici_sureyle_biter(self):
        self.sunucu("")
        with mock.patch.object(takvim, "SURE", 1), self.assertRaisesRegex(takvim.Hata, "saniyede yanıt vermedi"):
            self.cagir()

    def test_bagli_degil(self):
        with self.assertRaises(takvim.Hata) as h:              # bağlayıcı dosyası yok
            self.cagir()
        self.assertEqual(h.exception.kod, 78)
        self.sunucu("")
        self.yaz("claude.json", "{}")
        with self.assertRaises(takvim.Hata) as h:
            self.cagir()
        self.assertEqual(h.exception.kod, 78)


if __name__ == "__main__":
    unittest.main()
