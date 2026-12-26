package com.ubden.maestro.tv.kamera

import org.json.JSONObject
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.nio.ByteBuffer

class KameraTest {
    private val B = "a".repeat(24)

    @Test fun istekCozumu() {
        val i = KameraIletileri.coz("""{"t":"tv_kamera","kip":"canli","belirtec":"$B","fps":9,"kalite":200,"genislik":1281,"yukseklik":721}""")
            as KameraIletileri.Istek
        assertEquals(KameraIletileri.Kip.CANLI, i.kip)
        assertEquals(5.0, i.fps, 0.0)
        assertEquals(95, i.kalite)
        assertEquals(1280, i.genislik)
        assertEquals(720, i.yukseklik)
        assertFalse("arka yalnız nöbette", i.arka)
        assertNull("geçersiz belirteç", KameraIletileri.coz("""{"t":"tv_kamera","kip":"goruntu","belirtec":"kisa"}"""))
        assertNull(KameraIletileri.coz("""{"t":"tv_kamera","kip":"kayit","belirtec":"$B"}"""))
        assertNull("başka ileti", KameraIletileri.coz("""{"t":"delta","metin":"x"}"""))
        assertNull(KameraIletileri.coz("bozuk"))
        val n = KameraIletileri.coz("""{"t":"tv_kamera","kip":"nobet","belirtec":"$B","duyarlilik":"cok","arka":true}""") as KameraIletileri.Istek
        assertEquals("orta", n.duyarlilik)
        assertTrue(n.arka)
        assertEquals(KameraIletileri.Kapat(KameraIletileri.Kip.NOBET), KameraIletileri.coz("""{"t":"tv_kamera","kip":"kapat","hangi":"nobet"}"""))
        assertEquals(KameraIletileri.Kapat(null), KameraIletileri.coz("""{"t":"tv_kamera","kip":"kapat"}"""))
    }

    @Test fun iletilerVeYukleme() {
        val d = JSONObject(KameraIletileri.durum("hata", KameraIletileri.Kip.GORUNTU, "el_izni_kapali"))
        assertEquals("tv_kamera_durum", d.getString("t"))
        assertEquals("goruntu", d.getString("kip"))
        val o = KameraIletileri.olayKimligi(1764700000000L, 3)
        assertTrue(o, Regex("[a-z0-9]{2,20}").matches(o))
        assertEquals("/masa/tv/kamera/$B" to "olay=$o&sira=2", KameraIletileri.yukleme(B, KameraIletileri.Kip.NOBET, o, 2))
        assertEquals("tur=canli", KameraIletileri.yukleme(B, KameraIletileri.Kip.CANLI).second)
        assertEquals("canlı kare sırası", "tur=canli&n=7", KameraIletileri.yukleme(B, KameraIletileri.Kip.CANLI, sira = 7).second)
        val e = JSONObject(KameraIletileri.nobetOlayi(o, 5L, 0.123456, listOf(1, 2)))
        assertEquals(0.123, e.getDouble("skor"), 0.0)
    }

    @Test fun nv21VeKucultme() {
        val g = 4; val y = 2
        val yb = ByteBuffer.wrap(byteArrayOf(1, 2, 3, 4, 0, 0, 5, 6, 7, 8, 0, 0))     // satır adımı 6
        val u = ByteBuffer.wrap(byteArrayOf(10, 0, 11, 0))                           // piksel adımı 2 (yarı düzlem)
        val v = ByteBuffer.wrap(byteArrayOf(20, 0, 21, 0))
        val nv = GoruntuIsleme.nv21(g, y, yb, 6, 1, u, v, 4, 2)
        assertArrayEquals(byteArrayOf(1, 2, 3, 4, 5, 6, 7, 8, 20, 10, 21, 11), nv)
        val (k, kg, ky) = GoruntuIsleme.nv21Kucult(ByteArray(16 * 8 + 2 * 8 * 4) { it.toByte() }, 16, 8, 4)
        assertEquals(4, kg); assertEquals(2, ky)
        assertEquals(kg * ky + 2 * (kg / 2) * (ky / 2), k.size)
        assertEquals(1280 to 720, GoruntuIsleme.boyutSec(listOf(1920 to 1080, 1280 to 720, 640 to 480), 1280, 720))
        assertEquals(1920 to 1080, GoruntuIsleme.boyutSec(listOf(1920 to 1080, 640 to 480), 1280, 720))
        assertNull(GoruntuIsleme.boyutSec(emptyList(), 1280, 720))
        assertEquals(5, GoruntuIsleme.kucukLumaNv21(ByteArray(64) { 5 }, 8, 8, 4, 4)[0].toInt())
    }

    private fun kare(deger: Int, kutu: IntRange? = null, kutuDeger: Int = 0): ByteArray {
        val g = 160; val y = 90
        return ByteArray(g * y) { i ->
            val c = i % g; val r = i / g
            (if (kutu != null && c in kutu && r in 20..60) kutuDeger else deger).toByte()
        }
    }

    @Test fun hareketAlgilama() {
        val a = HareketAlgilayici(HareketAlgilayici.Duyarlilik.ORTA, sogumaMs = 30_000)
        var t = 0L
        for (i in 0 until 5) assertFalse(a.isle(kare(80), 160, 90, t.also { t += 300 }).hareket)
        // bir bölgede belirgin değişiklik (kişi geçti): art arda iki karede olay
        val s1 = a.isle(kare(80, 20..60, 200), 160, 90, t.also { t += 300 })
        assertTrue(s1.hareket); assertFalse("tek kare yetmez", s1.olay)
        val s2 = a.isle(kare(80, 30..70, 200), 160, 90, t.also { t += 300 })
        assertTrue(s2.olay)
        assertEquals(1, a.olaySayisi)
        // soğuma süresinde yeni olay yok
        val s3 = a.isle(kare(80, 50..90, 200), 160, 90, t.also { t += 300 })
        assertTrue(s3.hareket); assertFalse(s3.olay)
        // ışık açıldı: bütün kare birden aydınlandı → olay değil, arka plan yenilenir
        val b = HareketAlgilayici(HareketAlgilayici.Duyarlilik.YUKSEK, 1000)
        b.isle(kare(60), 160, 90, 0)
        val isik = b.isle(kare(140), 160, 90, 300)
        assertTrue(isik.isik); assertFalse(isik.olay)
        assertFalse(b.isle(kare(140), 160, 90, 600).hareket)
        // küçük gürültü (tek piksel) olay değil
        val c = HareketAlgilayici(HareketAlgilayici.Duyarlilik.YUKSEK, 1000)
        c.isle(kare(80), 160, 90, 0)
        val gurultu = kare(80).also { it[500] = 255.toByte() }
        assertFalse(c.isle(gurultu, 160, 90, 300).hareket)
        assertFalse(c.isle(gurultu, 160, 90, 600).olay)
    }
}
