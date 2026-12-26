package com.ubden.maestro.tv.web

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class AdresKuraliTest {
    private val koken = "http://127.0.0.1:40123"
    private val taban = "$koken/0nEkGizli_-x"

    @Test
    fun yalnizVekilinKokeni() {
        for (g in listOf(false, true)) {
            assertTrue(AdresKurali.izinli("$taban/masa/tv", koken, g))
            assertTrue(AdresKurali.izinli("$taban/_tv/tani.html", koken, g))
            for (kotu in listOf("https://example.com/", "http://127.0.0.1:40124/x/", "http://127.0.0.1:401234/", "$koken.example.com/",
                "http://127.0.0.1:40123@example.com/", "file:///sdcard/x", "about:blank", "", koken))
                assertFalse("$kotu ($g)", AdresKurali.izinli(kotu, koken, g))
        }
    }

    @Test
    fun grafanaYoluYalnizPanoGorunumunde() {
        for (yol in listOf("/masa/tv/grafana/", "/masa/tv/grafana/d/abc/pano?kiosk=1", "/masa/tv/grafana/public/build/app.js",
            "/masa/tv/grafana", "/masa/tv/grafana?x=1", "/masa/tv/grafana#x", "/masa/tv/grafana/#/a")) {
            assertFalse("köprülü görünüm: $yol", AdresKurali.izinli(taban + yol, koken, false))
            assertTrue("pano görünümü: $yol", AdresKurali.izinli(taban + yol, koken, true))
        }
    }

    @Test
    fun benzerYollarEngellenmez() {
        for (yol in listOf("/masa/tv/grafanax", "/masa/tv/pano", "/masa/tv?donus=/masa/tv/grafana/", "/masa/tv#/masa/tv/grafana/", "/", "/static/tv-grafana.js"))
            assertTrue(yol, AdresKurali.izinli(taban + yol, koken, false))
    }
}
