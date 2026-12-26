package com.ubden.maestro.tv.ses

import org.json.JSONObject
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** Panelin ses sözleşmesi (konsol.js ile aynı): "ses" başlığından sonraki ilk ikili ileti MP3'tür. */
class SesAkisiTest {
    private fun ses(sira: Int) = """{"t":"ses","sira":$sira,"boyut":3}"""

    @Test
    fun baslikVeIkili() {
        val a = SesAkisi()
        assertNull(a.ikili(byteArrayOf(1)))                                 // başlıksız ikili çalınmaz
        assertEquals(SesAkisi.Olay.SES, a.metin(ses(0)))
        assertArrayEquals(byteArrayOf(1, 2, 3), a.ikili(byteArrayOf(1, 2, 3)))
        assertNull(a.ikili(byteArrayOf(4)))                                 // başlık tek kullanımlık
        assertEquals(SesAkisi.Olay.SES, a.metin(ses(1)))
        assertEquals(SesAkisi.Olay.YOK, a.metin("""{"t":"delta","metin":"x"}"""))   // araya giren metin bekleyen sesi düşürür
        assertNull(a.ikili(byteArrayOf(5)))
        assertEquals(SesAkisi.Olay.YOK, a.metin("bozuk"))
    }

    /** Başka cihazda "dur" (masa_ses_kes) çalanı keser; o turun geç gelen parçaları çalınmaz, yeni tur çalar. */
    @Test
    fun kesilenTurunDevamiCalinmaz() {
        val a = SesAkisi()
        assertEquals(SesAkisi.Olay.SES, a.metin(ses(0)))
        assertEquals(SesAkisi.Olay.KES, a.metin("""{"t":"masa_ses_kes","neden":"soz"}"""))
        assertNull("kes'ten önce başlığı gelmiş parça da düşer", a.ikili(byteArrayOf(1)))
        assertEquals(SesAkisi.Olay.YOK, a.metin(ses(1)))                    // kesilen turun devamı
        assertNull(a.ikili(byteArrayOf(2)))
        assertEquals(SesAkisi.Olay.YOK, a.metin(ses(2)))
        assertNull(a.ikili(byteArrayOf(3)))
        assertEquals("panelin tek seferlik sözü (sıra -1) çalar", SesAkisi.Olay.SES, a.metin(ses(-1)))
        assertArrayEquals(byteArrayOf(4), a.ikili(byteArrayOf(4)))
        assertEquals(SesAkisi.Olay.YOK, a.metin(ses(3)))                    // hâlâ kesik
        assertEquals("yeni turun ilk parçası kesiği kaldırır", SesAkisi.Olay.SES, a.metin(ses(0)))
        assertArrayEquals(byteArrayOf(5), a.ikili(byteArrayOf(5)))
        assertEquals(SesAkisi.Olay.SES, a.metin(ses(1)))
        assertArrayEquals(byteArrayOf(6), a.ikili(byteArrayOf(6)))
    }

    @Test
    fun turBasiKesigiKaldirir() {
        for (olay in listOf("kullanici", "kendiliginden", "sifirlandi")) {
            val a = SesAkisi()
            a.metin("""{"t":"masa_ses_kes"}""")
            assertEquals(SesAkisi.Olay.YOK, a.metin(ses(4)))
            a.metin("""{"t":"$olay","metin":"x"}""")
            assertEquals(olay, SesAkisi.Olay.SES, a.metin(ses(4)))
        }
        val eski = SesAkisi()                                                // sırasız (eski panel) başlık kesikten etkilenmez
        eski.metin("""{"t":"masa_ses_kes"}""")
        assertEquals(SesAkisi.Olay.SES, eski.metin("""{"t":"ses","boyut":3}"""))
    }

    @Test
    fun calmaBildirimiSayfaninBicimiyle() {
        val o = JSONObject(SesAkisi.ttsIletisi("basladi", 123456L))
        assertEquals("masa_tts", o.getString("t"))
        assertEquals("basladi", o.getString("olay"))
        assertEquals(123456L, o.getLong("an"))
    }
}

/** Çalma kuyruğu: zincirin başı/sonu panele bildirilir, kes kuyruğu boşaltır, odağı bırakır, eski geri çağrı yok sayılır. */
class CalmaKuyruguTest {
    private val baslayan = mutableListOf<Int>()
    private val bildirilen = mutableListOf<String>()
    private val odak = mutableListOf<Boolean>()
    private var durdurulan = 0
    private val k = CalmaKuyrugu(
        baslat = { _, n -> baslayan += n },
        durdur = { durdurulan++ },
        bildir = { bildirilen += it },
        odak = { odak += it },
    )

    @Test
    fun zincirBasiVeSonuBildirilir() {
        k.ekle(byteArrayOf(1)); k.ekle(byteArrayOf(2))
        assertEquals(listOf(1), baslayan)
        assertEquals(1, k.bekleyen)
        assertTrue(k.calan)
        assertEquals(listOf<String>(), bildirilen)                         // hazırlanıyor: henüz çalmıyor
        k.parcaBasladi(1)
        assertEquals(listOf("basladi"), bildirilen)
        k.parcaBitti(1)
        assertEquals(listOf(1, 2), baslayan)
        k.parcaBasladi(2)
        assertEquals("zincir sürüyor: ikinci parça yeniden bildirilmez", listOf("basladi"), bildirilen)
        k.parcaBitti(2)
        assertEquals(listOf("basladi", "bitti"), bildirilen)
        assertFalse(k.calan); assertFalse(k.zincir)
        assertEquals(false, odak.last())
        assertTrue(odak.contains(true))
    }

    @Test
    fun kesCalaniDurdururKuyruguBosaltirOdagiBirakir() {
        k.ekle(byteArrayOf(1)); k.ekle(byteArrayOf(2)); k.ekle(byteArrayOf(3))
        k.parcaBasladi(1)
        assertEquals(3, k.kes())
        assertEquals(1, durdurulan)
        assertEquals(listOf("basladi", "bitti"), bildirilen)
        assertEquals(false, odak.last())
        assertEquals(0, k.bekleyen)
        k.parcaBitti(1)                                                    // kesilmiş oynatıcının geç gelen geri çağrısı
        k.parcaBasladi(1)
        assertEquals("kuyruktaki parçalar çalınmadı", listOf(1), baslayan)
        assertEquals(listOf("basladi", "bitti"), bildirilen)
        k.ekle(byteArrayOf(9))                                             // sonra gelen yeni tur çalar
        assertEquals(2, baslayan.size)
        k.parcaBasladi(baslayan.last())
        assertEquals(listOf("basladi", "bitti", "basladi"), bildirilen)
    }

    @Test
    fun calmadanKesSessizdir() {
        assertEquals(0, k.kes())
        assertEquals(0, durdurulan)
        assertEquals(listOf<String>(), bildirilen)                         // çalmamış zincir için "bitti" yok
        k.ekle(byteArrayOf(1))
        k.parcaBitti(baslayan.last())                                      // hata: hiç başlamadan bitti
        assertEquals(listOf<String>(), bildirilen)
        assertFalse(k.calan)
    }
}
