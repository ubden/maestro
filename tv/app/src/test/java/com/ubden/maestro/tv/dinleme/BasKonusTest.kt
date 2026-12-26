package com.ubden.maestro.tv.dinleme

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * Bas-konuş: televizyonun mikrofonu kumandanın mikrofon tuşu. Tuş basılı değilken AudioRecord veri vermez
 * (okuma boş) ya da sıfır verir; basılıyken ses gelir. Algılayıcı basışı ve bırakışı çıkarır; 48 kHz → 16 kHz indirgeyici.
 */
class BasKonusTest {
    @Test
    fun tekAyarSabit() {
        assertEquals(1, MikrofonAyari.KAYNAK)                    // MIC
        assertEquals(48000, MikrofonAyari.HIZ)
        assertEquals("MIC@48000 mono PCM16", MikrofonAyari.AD)
    }

    @Test
    fun veriYokkenBeklemeHataDegil() {
        val t = BasKonusAlgilayici()
        for (an in 0L..60_000L step 10) assertEquals(BasKonusAlgilayici.Olay.Yok, t.bos(an))   // tuş basılmadı: hiç olay yok
        assertFalse(t.basili)
    }

    @Test
    fun basisVeriKesilinceBiter() {
        val t = BasKonusAlgilayici()
        assertEquals(BasKonusAlgilayici.Olay.Basildi, t.veri(1200, 1000))
        assertTrue(t.basili)
        var an = 1020L
        while (an <= 3000) { assertEquals(BasKonusAlgilayici.Olay.Yok, t.veri(800, an)); an += 20 }
        // tuş bırakıldı: okuma boş döner
        assertEquals(BasKonusAlgilayici.Olay.Yok, t.bos(3000 + BasKonusAlgilayici.BIRAKMA_MS - 10))
        val b = t.bos(2980 + BasKonusAlgilayici.BIRAKMA_MS + 20)
        assertTrue(b is BasKonusAlgilayici.Olay.Birakildi)
        b as BasKonusAlgilayici.Olay.Birakildi
        assertEquals("veri_kesildi", b.neden)
        assertEquals(2000, b.sureMs)                             // ilk veriden son veriye
        assertFalse(t.basili)
        assertEquals(BasKonusAlgilayici.Olay.Yok, t.bos(10_000))   // bir kez
    }

    @Test
    fun basisSifiraDusunceBiter() {
        val t = BasKonusAlgilayici()
        assertEquals(BasKonusAlgilayici.Olay.Yok, t.veri(0, 0))  // yalnız sıfır: basış sayılmaz
        assertFalse(t.basili)
        assertEquals(BasKonusAlgilayici.Olay.Basildi, t.veri(500, 100))
        var an = 120L
        while (an < 1000) { t.veri(400, an); an += 20 }
        var o: BasKonusAlgilayici.Olay = BasKonusAlgilayici.Olay.Yok
        val sifirBas = an
        while (o == BasKonusAlgilayici.Olay.Yok && an < 3000) { o = t.veri(0, an); an += 20 }
        o as BasKonusAlgilayici.Olay.Birakildi
        assertEquals("sifir", o.neden)
        assertTrue(an - 20 - sifirBas >= BasKonusAlgilayici.SIFIR_MS)
        assertEquals(sifirBas - 100, o.sureMs)
        // kısa sıfır boşlukları (sözcük arası) bırakma sayılmaz
        val k = BasKonusAlgilayici()
        k.veri(300, 0)
        for (i in 1..10) { k.veri(0, i * 20L) }
        assertTrue(k.basili)
        assertEquals(BasKonusAlgilayici.Olay.Yok, k.veri(300, 220))
    }

    @Test
    fun yenidenBasis() {
        val t = BasKonusAlgilayici()
        t.veri(100, 0)
        t.bos(1000)
        assertFalse(t.basili)
        assertEquals(BasKonusAlgilayici.Olay.Basildi, t.veri(100, 5000))
        val b = t.bos(5000 + BasKonusAlgilayici.BIRAKMA_MS) as BasKonusAlgilayici.Olay.Birakildi
        assertEquals(0, b.sureMs)
    }

    @Test
    fun dbfs() {
        assertNull(BasKonusAlgilayici.dbfs(0))
        assertEquals(0.0, BasKonusAlgilayici.dbfs(32768)!!, 0.0)
        assertEquals(-90.3, BasKonusAlgilayici.dbfs(1)!!, 0.0)
        assertEquals(-46.0, BasKonusAlgilayici.dbfs(164)!!, 0.1)   // tuş basılıyken ölçülen tepe
    }

    @Test
    fun indirgeyici48den16ya() {
        val d = Indirgeyici()
        val a = d.indir(ShortArray(960) { 300 }, 960)            // 20 ms
        assertEquals(320, a.size); assertTrue(a.all { it.toInt() == 300 })
        val b = d.indir(shortArrayOf(3, 6, 9, 12), 4)             // artan bir örnek sonraki çağrıya
        assertEquals(1, b.size); assertEquals(6, b[0].toInt())
        val c = d.indir(shortArrayOf(12, 12), 2)
        assertEquals(1, c.size); assertEquals(12, c[0].toInt())
    }
}
