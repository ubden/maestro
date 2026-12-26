package com.ubden.maestro.tv.kumanda

import android.view.KeyEvent
import com.ubden.maestro.tv.vekil.IcerikPolitikasi
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class KumandaTest {
    @Test fun tusAdlari() {
        assertEquals("yukari", KumandaEsleme.ad(KeyEvent.KEYCODE_DPAD_UP))
        assertEquals("sec", KumandaEsleme.ad(KeyEvent.KEYCODE_DPAD_CENTER))
        assertEquals("sec", KumandaEsleme.ad(KeyEvent.KEYCODE_ENTER))
        assertEquals("geri", KumandaEsleme.ad(KeyEvent.KEYCODE_BACK))
        assertEquals("ileri_sar", KumandaEsleme.ad(KeyEvent.KEYCODE_MEDIA_FAST_FORWARD))
        assertEquals("oynat", KumandaEsleme.ad(KeyEvent.KEYCODE_MEDIA_PLAY_PAUSE))
        assertNull("Menü hiçbir zaman sayfaya gitmez (Tanı)", KumandaEsleme.ad(KeyEvent.KEYCODE_MENU))
        assertNull(KumandaEsleme.ad(KeyEvent.KEYCODE_VOLUME_UP))
    }

    @Test fun sayfaIstemedikceEskiDavranis() {
        val bos = KumandaIstegi()
        for (ad in listOf("yukari", "sol", "sec", "geri", "oynat", "ileri_sar")) assertFalse(ad, KumandaEsleme.sayfayaMi(ad, bos))
        val pano = KumandaIstegi(aktif = true, geri = true, sec = true, oynat = false)
        assertTrue(KumandaEsleme.sayfayaMi("sag", pano))
        assertTrue(KumandaEsleme.sayfayaMi("geri", pano))
        assertTrue(KumandaEsleme.sayfayaMi("sec", pano))
        assertFalse("Maestro konuşurken Oynat/Duraklat sesi keser", KumandaEsleme.sayfayaMi("oynat", pano))
        assertTrue(KumandaEsleme.sayfayaMi("oynat", pano.copy(oynat = true)))
    }

    @Test fun istekCozumu() {
        assertEquals(KumandaIstegi(true, true, false, false), KumandaIstegi.coz("""{"aktif":true,"geri":true}"""))
        assertEquals(KumandaIstegi(), KumandaIstegi.coz("bozuk"))
        assertEquals(KumandaIstegi(), KumandaIstegi.coz(null))
    }

    @Test fun grafanaPolitikasi() {
        assertTrue(IcerikPolitikasi.grafanaMi("/masa/tv/grafana/public/build/app.js"))
        assertFalse(IcerikPolitikasi.grafanaMi("/masa/tv"))
        assertFalse(IcerikPolitikasi.grafanaMi("/masa/tv.js"))
        assertFalse(IcerikPolitikasi.grafanaMi(null))
        assertEquals("v", IcerikPolitikasi.sec("/masa/tv", "v"))
        val g = IcerikPolitikasi.sec("/masa/tv/grafana/d/x", "v")
        assertTrue(g.contains("'unsafe-eval'"))
        assertFalse("Grafana'da da satır içi betik yok", g.contains("script-src 'self' 'unsafe-inline'"))
        assertTrue(g.contains("frame-src 'none'"))
        assertFalse("WebSocket yok (Grafana Live kapalı)", g.contains("ws:"))
    }
}
