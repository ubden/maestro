package com.ubden.maestro.tv.ajan

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Test

class EslestirmeTest {
    private val varsayilan = "https://maestro.example.com/pwa/ajan"

    @Test
    fun kodDuzle() {
        assertEquals("ABCD1234", Eslestirme.kodDuzle("abcd-1234"))
        assertEquals("0110XYZ9", Eslestirme.kodDuzle("OIL0 xyz9"))          // O→0, I/L→1 (protokol.KodDuzle)
        assertTrue(Eslestirme.kodGecerli("ABCD-EFGH"))
        assertFalse(Eslestirme.kodGecerli("ABCD-EFG"))                    // 7 harf
        assertFalse(Eslestirme.kodGecerli("ABCD-EFGU"))                   // U alfabede yok
        assertEquals("ABCD-EFGH", Eslestirme.goster("abcdefgh"))
    }

    @Test
    fun niyetEkleri() {
        assertNull(Eslestirme.eklerden(null, null, null, varsayilan))
        val i = Eslestirme.eklerden("abcd-efgh", null, " Oturma odası ", varsayilan)!!
        assertEquals(Eslestirme.Istek("ABCDEFGH", varsayilan, "Oturma odası"), i)
        assertEquals("https://ornek.com/pwa/ajan", Eslestirme.eklerden("ABCDEFGH", "https://ornek.com/pwa/ajan/", null, varsayilan)!!.merkez)
        try { Eslestirme.eklerden("ABCDEFGH", "http://ornek.com/pwa/ajan", null, varsayilan); fail() } catch (e: IllegalArgumentException) {}
        try { Eslestirme.eklerden("kisa", null, null, varsayilan); fail() } catch (e: IllegalArgumentException) {}
    }

    @Test
    fun baglanti() {
        assertEquals(Eslestirme.Istek("ABCDEFGH", varsayilan, null),
            Eslestirme.baglantidan("https://maestro.example.com/pwa/ajan/tv/eslestir?kod=ABCD-EFGH"))
        assertEquals(Eslestirme.Istek("ABCDEFGH", varsayilan, "Oturma odası"),
            Eslestirme.baglantidan("https://maestro.example.com/pwa/ajan/tv/eslestir?kod=abcdefgh&ad=Oturma%20odas%C4%B1"))
        assertNull(Eslestirme.baglantidan("https://maestro.example.com/pwa/ajan/baska?kod=ABCDEFGH"))
        assertNull(Eslestirme.baglantidan("http://maestro.example.com/pwa/ajan/tv/eslestir?kod=ABCDEFGH"))   // yalnız https
        assertNull(Eslestirme.baglantidan("https://maestro.example.com/pwa/ajan/tv/eslestir"))
        assertNull(Eslestirme.baglantidan(null))
        try { Eslestirme.baglantidan("https://maestro.example.com/tv/eslestir?kod=XX"); fail() } catch (e: IllegalArgumentException) {}
        assertEquals("https://maestro.example.com", Eslestirme.baglantidan("https://maestro.example.com/tv/eslestir?kod=ABCDEFGH")!!.merkez)
    }

    @Test
    fun ad() {
        assertNull(Eslestirme.adDuzle("   "))
        assertEquals("Oturma odası", Eslestirme.adDuzle("Oturma\u0000 odası"))
        assertEquals(64, Eslestirme.adDuzle("x".repeat(100))!!.length)
    }

    @Test
    fun yoklamaBaglantisi() {                       // tv baglanti ile aygıt yoklaması (kod taşımaz)
        assertTrue(Eslestirme.yoklamaMi("https://maestro.example.com/pwa/ajan/tv/yokla"))
        assertTrue(Eslestirme.yoklamaMi("https://maestro.example.com/x/tv/yokla?neden=kamera"))
        assertFalse("yalnız https", Eslestirme.yoklamaMi("http://maestro.example.com/pwa/ajan/tv/yokla"))
        assertFalse(Eslestirme.yoklamaMi("https://maestro.example.com/pwa/ajan/tv/eslestir?kod=ABCDEFGH"))
        assertFalse(Eslestirme.yoklamaMi(null))
        assertNull("yoklama eşleştirme sayılmaz", Eslestirme.baglantidan("https://maestro.example.com/pwa/ajan/tv/yokla"))
    }

    @Test
    fun varsayilanMerkezBosken() {                  // yayın derlemesinde varsayılan merkez olmayabilir: kod tek başına yetmez
        try { Eslestirme.eklerden("ABCDEFGH", null, null, ""); fail() } catch (e: IllegalArgumentException) {
            assertEquals("merkez adresi gerekli (https)", e.message)
        }
        try { Eslestirme.eklerden("ABCDEFGH", " ", null, ""); fail() } catch (e: IllegalArgumentException) {}
        assertEquals("https://ornek.com/x", Eslestirme.eklerden("ABCDEFGH", "https://ornek.com/x", null, "")!!.merkez)
        assertNull(Eslestirme.eklerden(null, null, null, ""))
    }

    private fun istek(merkez: String) = Eslestirme.Istek("ABCDEFGH", Eslestirme.merkezDuzle(merkez)!!, null)

    @Test
    fun onayKurali() {
        val yabanci = istek("https://baska.example.com/pwa/ajan")
        // eşleşmemiş televizyon
        assertTrue("bilinmeyen merkez", Eslestirme.onayGerekir(yabanci, varsayilan, null, false))
        assertFalse("derlemenin merkezi", Eslestirme.onayGerekir(istek(varsayilan), varsayilan, null, false))
        assertTrue("varsayılan boş", Eslestirme.onayGerekir(istek(varsayilan), "", null, false))
        // kimlik iptal ya da bozuk: eski merkeze onaysız dönülür, başkasına dönülmez
        assertFalse(Eslestirme.onayGerekir(istek(varsayilan), "", varsayilan, false))
        assertTrue(Eslestirme.onayGerekir(yabanci, "", varsayilan, false))
        assertTrue(Eslestirme.onayGerekir(yabanci, varsayilan, varsayilan, false))
        // geçerli kimlik: aynı merkez olsa da sorulur
        assertTrue(Eslestirme.onayGerekir(istek(varsayilan), varsayilan, varsayilan, true))
        assertTrue(Eslestirme.onayGerekir(yabanci, varsayilan, varsayilan, true))
    }

    @Test
    fun merkezKarsilastirmasiYazimaTakilmaz() {
        val i = istek("https://m.example.com/x/")
        assertFalse(Eslestirme.onayGerekir(i, "https://m.example.com/x", null, false))
        assertFalse(Eslestirme.onayGerekir(i, "", "https://m.example.com/x/", false))
        assertTrue("başka kapı başka merkez", Eslestirme.onayGerekir(istek("https://m.example.com:8443/x"), "https://m.example.com/x", null, false))
        assertTrue("başka yol başka merkez", Eslestirme.onayGerekir(istek("https://m.example.com/y"), "https://m.example.com/x", null, false))
        assertTrue("benzer ad", Eslestirme.onayGerekir(istek("https://m.example.com.kotu.example.net/x"), "https://m.example.com/x", null, false))
    }

    @Test
    fun konak() {
        assertEquals("m.example.com", Eslestirme.konak("https://m.example.com/pwa/ajan"))
        assertEquals("m.example.com:8443", Eslestirme.konak("https://m.example.com:8443/pwa/ajan"))
        assertEquals("bozuk", Eslestirme.konak("bozuk"))
    }
}
