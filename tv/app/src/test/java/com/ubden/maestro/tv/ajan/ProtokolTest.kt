package com.ubden.maestro.tv.ajan

import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** Çerçeveler protokol/PROTOKOL.md ve Go protokol paketiyle aynı biçimde (protokol/asama11_test.go aynı merhabayı çözer). */
class ProtokolTest {
    @Test
    fun ajanCerceveleri() {
        val m = JSONObject(Protokol.merhaba("tv-1.2.3", JSONObject().put("os", "android")))
        assertEquals("merhaba", m.getString("t"))
        assertEquals("tv-1.2.3", m.getString("surum"))
        assertEquals(1, m.getInt("protokol"))
        assertEquals("android", m.getJSONObject("bilgi").getString("os"))

        val b = JSONObject(Protokol.desteklenmiyor("g_0123456789ab"))
        assertEquals("bitti", b.getString("t"))
        assertEquals("g_0123456789ab", b.getString("gorev"))
        assertEquals(-1, b.getInt("kod"))
        assertEquals("desteklenmiyor", b.getString("hata"))

        val i = JSONObject(Protokol.masaBiletIste("tv01", 10123, null))
        assertEquals("masa_bilet_iste", i.getString("t"))
        assertEquals(10123L, i.getLong("oturum"))
        assertFalse(i.has("yenile"))
        assertEquals("m1.x.y", JSONObject(Protokol.masaBiletIste("tv02", 1, "m1.x.y")).getString("yenile"))

        assertEquals("uyku", JSONObject(Protokol.veda(Protokol.VEDA_UYKU)).getString("neden"))
        assertEquals(listOf("tv_ekran", "ses_cikis", "izin", "ses_giris"), Protokol.YETENEKLER)
    }

    @Test
    fun merkezCerceveleri() {
        assertEquals(Protokol.Gelen.Hosgeldin("aj_0123456789ab", "Oturma odası", "0.7.16", 20),
            Protokol.coz("""{"t":"hosgeldin","ajan_id":"aj_0123456789ab","ad":"Oturma odası","sunucu_surum":"0.7.16","nabiz_sn":20}"""))
        assertEquals(20, (Protokol.coz("""{"t":"hosgeldin","nabiz_sn":0}""") as Protokol.Gelen.Hosgeldin).nabizSn)
        assertEquals(Protokol.Gelen.Gorev("g_1", "kabuk"), Protokol.coz("""{"t":"gorev","gorev":"g_1","tur":"kabuk","arg":{"komut":"rm -rf /"}}"""))
        assertEquals(Protokol.Gelen.MasaBilet("tv01", "m1.aa.bb", 600, null),
            Protokol.coz("""{"t":"masa_bilet","istek":"tv01","bilet":"m1.aa.bb","sure_sn":600,"gecerlilik":"2026-01-02T20:10:00Z"}"""))
        assertEquals(Protokol.Gelen.MasaBilet("tv02", null, 0, "masa_izin_yok"), Protokol.coz("""{"t":"masa_bilet","istek":"tv02","hata":"masa_izin_yok"}"""))
        assertEquals(Protokol.Gelen.Izinler(masa = true, dinleme = false, el = false), Protokol.coz("""{"t":"izinler","masa":true,"dinleme":false,"el":false}"""))
        assertEquals(Protokol.Gelen.Bilinmeyen("guncelleme_var"), Protokol.coz("""{"t":"guncelleme_var","surum":"0.7.17","sira":5}"""))
        assertNull(Protokol.coz("bozuk"))
        assertNull(Protokol.coz("""{"x":1}"""))
    }

    @Test
    fun kayit() {
        val k = JSONObject(Protokol.kayitIstegi("ABCD1234", "Oturma odası", JSONObject().put("os", "android")))
        assertEquals("ABCD1234", k.getString("kod"))
        assertEquals("Oturma odası", k.getString("ad"))
        val y = Protokol.kayitYanitiCoz("""{"ajan_id":"aj_0123456789ab","belirtec":"${"A".repeat(43)}","ad":"Oturma odası"}""")!!
        assertEquals("aj_0123456789ab", y.ajanId)
        assertNull(Protokol.kayitYanitiCoz("""{"ajan_id":"kotu","belirtec":"x"}"""))
        assertEquals("kod_gecersiz", Protokol.hataKodu("""{"hata":"kod_gecersiz"}"""))
        assertNull(Protokol.hataKodu("<html>"))
    }

    @Test
    fun bekleme() {
        for (d in 0..20) {
            val b = AjanIstemcisi.bekleme(d)
            assertTrue("$d: $b", b in 800L..72_000L)
        }
        assertTrue(AjanIstemcisi.bekleme(0) <= 1_200L)
        assertTrue(AjanIstemcisi.bekleme(10) >= 48_000L)
    }
}
