package com.ubden.maestro.tv.yoklama

import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.nio.ByteBuffer

/** Aygıt yoklamasının saf kuralları. */
class YoklamaBicimTest {
    @Test
    fun adlar() {
        assertEquals("USB aygıtı", YoklamaBicim.sesTuru(11))
        assertEquals("yerleşik mikrofon", YoklamaBicim.sesTuru(15))
        assertEquals("sistem karışımı", YoklamaBicim.sesTuru(25))
        assertEquals("tür 99", YoklamaBicim.sesTuru(99))
        assertTrue(YoklamaBicim.usbMu(11) && YoklamaBicim.usbMu(22) && YoklamaBicim.usbMu(12))
        assertFalse(YoklamaBicim.usbMu(15))
        assertEquals("video", YoklamaBicim.usbSinifi(0x0E))
        assertEquals("ses", YoklamaBicim.usbSinifi(0x01))
        assertEquals("sınıf 0x42", YoklamaBicim.usbSinifi(0x42))
        assertEquals("0a11", YoklamaBicim.onaltilik(0x0a11))           // baştaki sıfır korunur
        assertEquals("5b7e", YoklamaBicim.onaltilik(0x5b7e))
        assertEquals("harici", YoklamaBicim.kameraYonu(2))
        assertEquals("bilinmiyor", YoklamaBicim.kameraYonu(null))
        assertEquals("harici", YoklamaBicim.kameraDuzeyi(4))
        assertEquals("sistem kamerayı kapattı (politika)", YoklamaBicim.kameraHatasi(3))
    }

    @Test
    fun sesDuzeyi() {
        assertNull(YoklamaBicim.dbfs(0.0))
        assertEquals(0.0, YoklamaBicim.dbfs(1.0)!!, 0.0)
        assertEquals(-6.0, YoklamaBicim.dbfs(0.5)!!, 0.05)
        val o = YoklamaBicim.SesOlcer()
        o.ekle(shortArrayOf(0, 16384, -16384, 0), 4)
        assertEquals(16384, o.tepe)
        assertEquals(-6.0, o.tepeDbfs()!!, 0.05)
        assertEquals(-9.0, o.ortalamaDbfs()!!, 0.05)                  // RMS: sqrt(2·0.25/4) = 0.354 → -9 dBFS
        assertFalse(o.sessiz())
        val s = YoklamaBicim.SesOlcer()
        s.ekle(ShortArray(480), 480)
        assertTrue("bütün örnekler sıfır: sessiz (sistem susturuyor olabilir)", s.sessiz())
        assertNull(s.tepeDbfs())
        val k = YoklamaBicim.SesOlcer()
        k.ekle(shortArrayOf(Short.MIN_VALUE), 1)
        assertEquals(0.0, k.tepeDbfs()!!, 0.0)
        assertTrue("okunmayan örnek sayılmaz", YoklamaBicim.SesOlcer().apply { ekle(ShortArray(4), -3) }.sayi == 0L)
    }

    @Test
    fun parlaklik() {
        val gen = 8; val yuk = 4; val satir = 10                       // satır adımı genişlikten büyük (dolgu)
        val b = ByteBuffer.allocate(satir * yuk)
        for (y in 0 until yuk) for (x in 0 until gen) b.put(y * satir + x, 255.toByte())
        assertEquals(100.0, YoklamaBicim.ortalamaParlaklik(b, gen, yuk, satir, 1, 1), 0.0)
        val k = ByteBuffer.allocate(satir * yuk)
        assertEquals(0.0, YoklamaBicim.ortalamaParlaklik(k, gen, yuk, satir, 1, 2), 0.0)
        for (i in 0 until satir * yuk) k.put(i, 128.toByte())
        assertEquals(50.2, YoklamaBicim.ortalamaParlaklik(k, gen, yuk, satir, 1, 2), 0.05)
        assertEquals(0.0, YoklamaBicim.ortalamaParlaklik(ByteBuffer.allocate(0), gen, yuk, satir, 1), 0.0)
    }

    @Test
    fun boyutlar() {
        val l = listOf(640 to 480, 1920 to 1080, 1280 to 720, 320 to 240)
        assertEquals(1920 to 1080, YoklamaBicim.enBuyukBoyut(l))
        assertEquals(1280 to 720, YoklamaBicim.calismaBoyutu(l))
        assertEquals("küçüğü yoksa en küçüğü", 2592 to 1944, YoklamaBicim.calismaBoyutu(listOf(3840 to 2160, 2592 to 1944)))
        assertNull(YoklamaBicim.enBuyukBoyut(emptyList()))
    }

    @Test
    fun sinirVeOzet() {
        val y = JSONObject().put("zaman", "2026-01-02T20:00:00Z").put("neden", "acilis")
            .put("ses_girisleri", JSONArray().put(JSONObject().put("tur", "USB aygıtı").put("usb", true)).put(JSONObject().put("usb", false)))
            .put("kameralar", JSONArray()).put("usb", JSONArray().put(JSONObject().put("vid", "0a11")))
            .put("ozellikler", JSONObject().put("mikrofon", true)).put("izinler", JSONObject().put("mikrofon", "verilmedi"))
        assertEquals("ses girişi 2 (1 USB), kamera 0, USB 1", YoklamaBicim.kisaOzet(y))
        assertEquals("sınırın altındaki dokunulmaz", y.toString(), YoklamaBicim.sinirla(y).toString())
        val z = JSONObject(y.toString()).put("zaman", "2026-01-02T20:10:00Z").put("neden", "zamanlayici")
        assertEquals("zaman ve neden içerik sayılmaz", YoklamaBicim.icerik(y), YoklamaBicim.icerik(z))
        val buyuk = JSONObject(y.toString()).put("ekstra", JSONObject().put("adlar", "x".repeat(9000)))
        val k = YoklamaBicim.sinirla(buyuk)
        assertTrue(k.toString().toByteArray().size <= YoklamaBicim.SINIR)
        assertTrue(k.getBoolean("kirpildi"))
        assertEquals("özet: sayılar ve izinler kalır", 2, k.getInt("ses_girisleri_toplam"))
        assertEquals("verilmedi", k.getJSONObject("izinler").getString("mikrofon"))
        val cok = JSONObject(y.toString())
        val usb = JSONArray()
        for (i in 0 until 400) usb.put(JSONObject().put("vid", "%04x".format(i)).put("urun", "u".repeat(30)))
        cok.put("usb", usb)
        val c = YoklamaBicim.sinirla(cok)
        assertTrue(c.toString().toByteArray().size <= YoklamaBicim.SINIR)
        assertEquals(400, c.getInt("usb_toplam"))
    }
}
