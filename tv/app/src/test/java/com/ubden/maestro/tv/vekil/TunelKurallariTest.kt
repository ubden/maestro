package com.ubden.maestro.tv.vekil

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** Go masatunel sınamalarıyla aynı örnekler: iki uç (merkez ve vekil) aynı kuralı uygular. */
class TunelKurallariTest {
    @Test
    fun hedefBol() {
        assertEquals("/masa/tv" to "", TunelKurallari.hedefBol("/masa/tv"))
        assertEquals("/ws" to "tv=1", TunelKurallari.hedefBol("/ws?tv=1"))
        assertNull(TunelKurallari.hedefBol("http://127.0.0.1/ws"))
        assertNull(TunelKurallari.hedefBol("*"))
        assertNull(TunelKurallari.hedefBol("//kotu.com/x"))
        assertNull(TunelKurallari.hedefBol("/a#b"))
    }

    @Test
    fun yolGecerli() {
        for (y in listOf("/", "/masa/tv", "/masa/tv.js", "/three.module.min.js", "/masa/", "/pwa/sora-latin-v17.woff2", "/_tv/tani.html")) {
            assertTrue(y, TunelKurallari.yolGecerli(y))
        }
        for (y in listOf("", "masa", "/masa//tv", "/masa/../api", "/./x", "/.gizli", "/a%2e%2e/b", "/a\\b", "/a;b", "/ş", "/" + "a".repeat(256))) {
            assertFalse(y, TunelKurallari.yolGecerli(y))
        }
    }

    @Test
    fun sorguGecerli() {
        assertTrue(TunelKurallari.sorguGecerli(""))
        assertTrue(TunelKurallari.sorguGecerli("tv=1&masa=1"))
        assertFalse(TunelKurallari.sorguGecerli("a=%20"))
        assertFalse(TunelKurallari.sorguGecerli("a=b+c"))
        assertFalse(TunelKurallari.sorguGecerli("a".repeat(257)))
    }

    @Test
    fun ozetVeDonusum() {
        assertTrue(TunelKurallari.ozetliTur("text/html; charset=utf-8"))
        assertTrue(TunelKurallari.ozetliTur("text/javascript"))
        assertFalse(TunelKurallari.ozetliTur("application/json"))
        assertFalse(TunelKurallari.ozetliTur(null))
        val govde = "<html>maestro</html>".toByteArray()
        val ozet = TunelKurallari.ozetDegeri(govde)
        assertTrue(ozet.startsWith("sha256=") && ozet.length == 7 + 64)
        assertNull(TunelKurallari.govdeDegismis(ozet, "text/html", govde))
        assertEquals("gövde özeti uymuyor", TunelKurallari.govdeDegismis(ozet, "text/html", "<html>baska</html>".toByteArray()))
        // özetsiz (eski merkez): HTML'de Rocket Loader izi
        assertTrue(TunelKurallari.govdeDegismis(null, "text/html", "<script type=\"abc-text/javascript\">".toByteArray())!!.contains("değişiklik izi"))
        assertNull(TunelKurallari.govdeDegismis(null, "text/javascript", "/cdn-cgi/".toByteArray()))
    }

    @Test
    fun kapanisKodu() {
        assertTrue(TunelKurallari.gonderilebilir(1000))
        assertTrue(TunelKurallari.gonderilebilir(4011))
        assertFalse(TunelKurallari.gonderilebilir(1005))
        assertFalse(TunelKurallari.gonderilebilir(1006))
        assertFalse(TunelKurallari.gonderilebilir(1015))
    }

    @Test
    fun merkezAdresi() {
        assertEquals("https://maestro.example.com/pwa/ajan/masa/masa/tv",
            MerkezAdresi.hedef("https://maestro.example.com/pwa/ajan", "/masa/tv", ""))
        assertEquals("http://127.0.0.1:8085/pwa/ajan/masa/ws?tv=1", MerkezAdresi.hedef("http://127.0.0.1:8085/pwa/ajan/", "/ws", "tv=1"))
        for (kotu in listOf("http://maestro.example.com/pwa/ajan", "https://a:b@maestro.example.com/", "https://x.com/?a=1", "ftp://x.com", "bozuk")) {
            try { MerkezAdresi.denetle(kotu); throw AssertionError(kotu) } catch (e: BiletHatasi) { assertEquals("gecersiz_merkez", e.kod) }
        }
    }
}
