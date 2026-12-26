package com.ubden.maestro.tv.ajan

import com.ubden.maestro.tv.ajan.EslestirmeAkisi.Acilis
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** Onay penceresinin yaşam döngüsü (Android'siz): olayların gerçek sırası, geç gelen basış ve kapanışlar. */
class EslestirmeAkisiTest {
    private val a = Eslestirme.Istek("AAAAAAAA", "https://a.example.com", null)
    private val b = Eslestirme.Istek("BBBBBBBB", "https://b.example.com", null)

    @Test
    fun acilisKarari() {
        val e = EslestirmeAkisi()
        assertEquals(Acilis.KOD_EKRANI, e.acilis(false))
        assertEquals(Acilis.SAYFA, e.acilis(true))
        e.sor(a)
        assertEquals("pencere açıkken kod ekranına geçilmez", Acilis.BEKLE, e.acilis(false))
        assertEquals("kimlik varsa sayfa pencerenin altında durur", Acilis.SAYFA, e.acilis(true))
    }

    @Test
    fun onaylaninca() {                             // düğme dinleyicisi pencere kapanmadan önce çalışır
        val e = EslestirmeAkisi()
        val p = e.sor(a)
        assertEquals(a, e.onayla(p))
        assertTrue(e.basla())
        assertTrue(e.kapandi(p))
        assertNull(e.bekleyen)
        assertEquals("kayıt sürerken beklenir", Acilis.BEKLE, e.acilis(false))
        e.bitti()
        assertEquals("kayıt olmadı", Acilis.KOD_EKRANI, e.acilis(false))
        assertEquals("kayıt oldu", Acilis.SAYFA, e.acilis(true))
    }

    @Test
    fun vazgecVeGeriTusu() {
        val e = EslestirmeAkisi()
        val p = e.sor(a)
        assertTrue(e.kapandi(p))
        assertEquals(Acilis.KOD_EKRANI, e.acilis(false))
        assertFalse("ikinci kapanış olayı iş yapmaz", e.kapandi(p))
        assertNull("kapanan pencerenin geç basışı", e.onayla(p))
    }

    @Test
    fun pencereAcikkenIkinciNiyet() {               // eski pencerenin kapanışı ve basışı yeni sorudan SONRA gelir
        val e = EslestirmeAkisi()
        val p1 = e.sor(a)
        val p2 = e.sor(b)
        assertNull("eski pencereye basış yeni isteği onaylamaz", e.onayla(p1))
        assertFalse(e.kapandi(p1))
        assertEquals("yeni soru duruyor", b, e.bekleyen)
        assertEquals(Acilis.BEKLE, e.acilis(false))
        assertEquals(b, e.onayla(p2))
        assertTrue(e.kapandi(p2))
    }

    @Test
    fun kayitSurerkenIkinciKayitBaslamaz() {
        val e = EslestirmeAkisi()
        assertTrue(e.basla())
        assertFalse(e.basla())
        assertTrue(e.suruyor)
        e.bitti()
        assertTrue(e.basla())
    }

    @Test
    fun yenidenOlusturma() {                        // bekleyen istek saklanır, yeni etkinlikte yeniden sorulur
        val eski = EslestirmeAkisi()
        eski.sor(a)
        val yeni = EslestirmeAkisi()
        val p = yeni.sor(eski.bekleyen!!)
        assertEquals(Acilis.BEKLE, yeni.acilis(false))
        assertEquals(a, yeni.onayla(p))
    }
}
