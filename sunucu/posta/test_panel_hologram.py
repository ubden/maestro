"""Deneme hologramı yalnız konsolun statik dosyasıdır."""
from test_panel_masa import PanelMasaTemel, panel


class PanelHologram(PanelMasaTemel):
    async def test_konsola_ozel_betik(self):
        yol = "/hologram.js"
        self.assertEqual(panel.STATIK[yol], ("hologram.js", "text/javascript"))
        self.assertIn("hologram.js", panel.STATIK_GRUPLARI["konsol"])
        self.assertNotIn("hologram.js", panel.STATIK_GRUPLARI["tv"])
        yanit = await self.c.get(yol, headers=self.tarayici())
        self.assertEqual(yanit.status, 200)
        self.assertEqual(yanit.content_type, "text/javascript")
        for adres in (yol, "/masa/hologram.js"):
            yanit = await self.c.get(adres, headers=self.masa_basligi())
            self.assertEqual(yanit.status, 404, adres)

    async def test_modul_sirasi_ve_masa_onbellegi(self):
        etiket = '<script type="module" async src="hologram.js"></script>'
        konsol = await self.c.get("/", headers=self.tarayici())
        html = await konsol.text()
        tampon = html.index("window.maestroIlkOlay")
        self.assertTrue(html[tampon:].split("</script>", 1)[1].lstrip().startswith(etiket))
        self.assertEqual(html.count(etiket), 1)
        for yol, baslik in (("/", self.masa_basligi()), ("/?masa=1", self.tarayici())):
            masa = await self.c.get(yol, headers={**baslik, "If-None-Match": konsol.headers["ETag"]})
            self.assertEqual(masa.status, 200)
            self.assertNotIn(etiket, await masa.text())
            geri = await self.c.get("/", headers={**self.tarayici(), "If-None-Match": masa.headers["ETag"]})
            self.assertEqual(geri.status, 200)
            self.assertIn(etiket, await geri.text())
