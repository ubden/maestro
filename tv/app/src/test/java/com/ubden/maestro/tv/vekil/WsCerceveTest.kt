package com.ubden.maestro.tv.vekil

import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Test
import java.io.ByteArrayInputStream
import java.io.ByteArrayOutputStream

class WsCerceveTest {
    @Test
    fun kabulAnahtariRfcOrnegi() {
        // RFC 6455 bölüm 1.3
        assertEquals("s3pPLMBiTxaQ9kYGzzhZRbK+xOo=", WsCerceve.kabulAnahtari("dGhlIHNhbXBsZSBub25jZQ=="))
        assertTrue(WsCerceve.anahtarGecerli("dGhlIHNhbXBsZSBub25jZQ=="))
        assertFalse(WsCerceve.anahtarGecerli("kisa"))
        assertFalse(WsCerceve.anahtarGecerli(null))
    }

    private fun gidisDonus(veri: ByteArray, opkod: Int = WsCerceve.METIN): WsCerceve.Cerceve {
        val o = ByteArrayOutputStream()
        WsCerceve.yaz(o, opkod, veri, maske = byteArrayOf(1, 2, 3, 4))      // istemci gibi maskeli
        return WsCerceve.oku(ByteArrayInputStream(o.toByteArray()), 1L shl 20)
    }

    @Test
    fun maskeliCerceveUcBoyda() {
        for (n in listOf(0, 125, 126, 65535, 65536, 200_000)) {
            val v = ByteArray(n) { (it * 31).toByte() }
            val c = gidisDonus(v, WsCerceve.IKILI)
            assertTrue(c.fin)
            assertEquals(WsCerceve.IKILI, c.opkod)
            assertArrayEquals(v, c.veri)
        }
    }

    @Test
    fun maskesizIstemciVeBuyukIletiReddedilir() {
        val o = ByteArrayOutputStream()
        WsCerceve.yaz(o, WsCerceve.METIN, "merhaba".toByteArray())          // sunucu çerçevesi (maskesiz)
        try { WsCerceve.oku(ByteArrayInputStream(o.toByteArray()), 1024); fail() } catch (e: WsHatasi) { assertEquals(1002, e.kod) }
        val b = ByteArrayOutputStream()
        WsCerceve.yaz(b, WsCerceve.IKILI, ByteArray(2048), maske = byteArrayOf(9, 9, 9, 9))
        try { WsCerceve.oku(ByteArrayInputStream(b.toByteArray()), 1024); fail() } catch (e: WsHatasi) { assertEquals(1009, e.kod) }
    }

    @Test
    fun kapanis() {
        val v = WsCerceve.kapanisVerisi(4011, "bilet_suresi_doldu")
        assertEquals(4011 to "bilet_suresi_doldu", WsCerceve.kapanisCoz(v))
        assertEquals(1005 to "", WsCerceve.kapanisCoz(ByteArray(0)))
        assertTrue(WsCerceve.kapanisVerisi(1000, "ş".repeat(200)).size <= 125)
    }
}
