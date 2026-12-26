package com.ubden.maestro.tv.dinleme

import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.util.Base64

/** Konuşma tanıma (ElevenLabs, konsol.js ile aynı) ve panel (etkin uç sözleşmesi) iletileri; dinleme koşulu; çalma durumu. */
class IletilerTest {
    @Test
    fun sttAdresiKonsollaAyni() {
        val a = SttIleti.adres("tek/kullanımlık+")
        assertTrue(a.startsWith("wss://api.elevenlabs.io/v1/speech-to-text/realtime?"))
        for (p in listOf("model_id=scribe_v3_live", "audio_format=pcm_16000", "language_code=tr", "commit_strategy=turn_prediction",
                "vad_silence_threshold_secs=1.5")) assertTrue(p, a.contains(p))
        assertTrue(a.contains("token=tek%2Fkullan%C4%B1ml%C4%B1k%2B"))
    }

    @Test
    fun sttParcasi() {
        val o = JSONObject(SttIleti.parca(shortArrayOf(1, -2, 0x1234), 3))
        assertEquals("input_audio_chunk", o.getString("message_type"))
        assertFalse(o.getBoolean("commit"))
        assertEquals(16000, o.getInt("sample_rate"))
        val b = Base64.getDecoder().decode(o.getString("audio_base_64"))
        assertEquals(listOf(1, 0, 0xfe, 0xff, 0x34, 0x12), b.map { it.toInt() and 0xff })   // küçük sonlu
        assertTrue(JSONObject(SttIleti.parca(ShortArray(1600), 1600, true)).getBoolean("commit"))
        assertEquals(0, Base64.getDecoder().decode(JSONObject(SttIleti.parca(ShortArray(4), 0)).getString("audio_base_64")).size)
    }

    @Test
    fun sttOlaylari() {
        assertEquals(SttIleti.Olay.Kismi("merhaba"), SttIleti.coz("""{"message_type":"partial_transcript","text":" merhaba "}"""))
        assertEquals(SttIleti.Olay.Kesin("Hava nasıl?"), SttIleti.coz("""{"message_type":"committed_transcript","text":"Hava nasıl?"}"""))
        val h = SttIleti.coz("""{"message_type":"auth_error","error":"token expired"}""")
        assertEquals(SttIleti.Olay.Hata("auth_error", "token expired"), h)
        assertEquals(SttIleti.Olay.Diger, SttIleti.coz("""{"message_type":"session_started"}"""))
        assertEquals(SttIleti.Olay.Diger, SttIleti.coz("bozuk"))
    }

    @Test
    fun panelIletileri() {
        val m = JSONObject(PanelIleti.merhaba(false, "izin_yok", true))
        assertEquals("uc", m.getString("t")); assertEquals("merhaba", m.getString("islem")); assertEquals(1, m.getInt("surum"))
        assertEquals("tv", m.getString("tur")); assertFalse(m.getBoolean("dinleyebilir")); assertEquals("izin_yok", m.getString("neden"))
        assertTrue(m.getBoolean("etkin_idi"))
        assertTrue("bas-konuş ucu", m.getBoolean("bas_konus")); assertFalse(m.has("aec"))
        val d = JSONObject(PanelIleti.durum(true, null))
        assertEquals("durum", d.getString("islem")); assertTrue(d.getBoolean("dinleyebilir")); assertEquals("", d.getString("neden"))
        val al = JSONObject(PanelIleti.al("kumanda"))
        assertEquals("al", al.getString("islem")); assertEquals("kumanda", al.getString("neden")); assertTrue(al.getBoolean("guclu"))
        assertFalse("eski biçim: alan yok", al.has("dinleyebilir"))
        val al2 = JSONObject(PanelIleti.al("bas_konus", dinleyebilir = true))
        assertTrue("istek güncel dinleyebilirliği taşır", al2.getBoolean("dinleyebilir")); assertEquals("bas_konus", al2.getString("neden"))
        assertEquals("birak", JSONObject(PanelIleti.birak("kumanda")).getString("islem"))
        val k = JSONObject(PanelIleti.kullanici("Maestro hava nasıl", 3200, 900))
        assertEquals("kullanici", k.getString("t")); assertTrue(k.getBoolean("sesli")); assertTrue(k.getBoolean("mik"))
        assertEquals(3200, k.getJSONArray("soz_once_ms").getLong(0)); assertEquals(900, k.getJSONArray("soz_once_ms").getLong(1))
        assertFalse(k.has("bas_konus"))
        val k2 = JSONObject(PanelIleti.kullanici("hava nasıl", 500_000, 600_000, basKonus = true))
        assertTrue("panel yankı kapısını uygulamaz", k2.getBoolean("bas_konus"))
        assertEquals(120_000, k2.getJSONArray("soz_once_ms").getLong(0))           // sınırlı; son ≤ baş
        assertEquals(120_000, k2.getJSONArray("soz_once_ms").getLong(1))
        assertEquals("kes", JSONObject(PanelIleti.kes("dur_sozu")).getString("t"))
    }

    @Test
    fun paneldenGelen() {
        val e = PanelIleti.coz("""{"t":"masa_etkin_uc","acik":true,"ben":true,"uc":"ajan:aj_7e1e7e1e7e1e","ad":"Oturma odası","tur":"televizyon",
            "neden":"soz","ses":"televizyon","tv_arka_dinle":false}""") as PanelIleti.Olay.EtkinUc
        assertTrue(e.acik && e.ben); assertEquals("Oturma odası", e.ad); assertEquals("televizyon", e.ses); assertFalse(e.tvArkaDinle)
        val bos = PanelIleti.coz("""{"t":"masa_etkin_uc","acik":true,"ben":false,"uc":null,"ad":"","tur":null,"neden":"birak"}""") as PanelIleti.Olay.EtkinUc
        assertNull(bos.uc); assertNull(bos.tur); assertFalse(bos.ben)
        assertEquals(PanelIleti.Olay.EtkinUcRed("kapali_ayar", ""), PanelIleti.coz("""{"t":"masa_etkin_uc_red","neden":"kapali_ayar"}"""))
        assertEquals("Televizyona ses ayarda kapalı; dinleme açılamaz.", PanelIleti.redMetni("kapali_ayar", ""))
        assertEquals("panelin metni", PanelIleti.redMetni("izin_kapali", "panelin metni"))
        assertTrue(PanelIleti.redMetni("etkin_uc_kapali", "").contains("MAESTRO_ETKIN_UC"))
        assertEquals(PanelIleti.Olay.Diger, PanelIleti.coz("""{"t":"masa_durum","araya":{"dur_hitap":["dur"]}}"""))
        assertEquals(PanelIleti.Olay.Diger, PanelIleti.coz("""{"t":"delta","metin":"Disk "}"""))
        assertEquals(PanelIleti.Olay.KapiRed("etkin_uc", "Dinleme şu an Ana PC üzerinde.", false),
            PanelIleti.coz("""{"t":"masa_kapi_red","neden":"etkin_uc","metin":"Dinleme şu an Ana PC üzerinde.","sessiz":false}"""))
        assertEquals(PanelIleti.Olay.SesKes, PanelIleti.coz("""{"t":"masa_ses_kes","neden":"soz"}"""))
        assertEquals(PanelIleti.Olay.UcAc, PanelIleti.coz("""{"t":"masa_uc_ac","neden":"gecis"}"""))
        assertEquals(PanelIleti.Olay.Diger, PanelIleti.coz("""{"t":"onay"}"""))
        assertEquals(PanelIleti.Olay.Diger, PanelIleti.coz("bozuk"))
    }

    @Test
    fun dinlemeKosulu() {
        val tam = DinlemeKosulu(acik = true, ben = true, merkezIzni = true, kayitIzni = true, ekranAcik = true, onde = true, arkaDinle = false)
        assertTrue(tam.dinlemeli()); assertNull(tam.engel())
        // bas-konuş: etkin uç olmasa da mikrofon hazır (tuşa basmak televizyonu etkin uç yapar)
        assertTrue(tam.copy(ben = false).dinlemeli()); assertTrue(tam.copy(ben = false).dinleyebilir())
        assertEquals("", tam.copy(ben = false).kapaliNedeni())
        assertFalse(tam.copy(acik = false).dinlemeli()); assertEquals("etkin_uc_kapali", tam.copy(acik = false).kapaliNedeni())
        assertEquals("izin_kapali", tam.copy(merkezIzni = false).engel())          // merkezdeki izin üst sınırdır
        assertEquals("izin_kapali", tam.copy(merkezIzni = null).engel())           // merkez henüz bildirmedi: kapalı
        assertFalse(tam.copy(merkezIzni = null).dinlemeli())
        assertEquals("izin_yok", tam.copy(kayitIzni = false).engel())
        assertEquals("ekran_kapali", tam.copy(ekranAcik = false).engel())
        assertEquals("arka_plan", tam.copy(onde = false).engel())
        assertTrue(tam.copy(onde = false, arkaDinle = true).dinlemeli())           // MAESTRO_TV_ARKA_DINLE
        assertFalse(tam.copy(duraklatildi = true).dinlemeli()); assertEquals("tani", tam.copy(duraklatildi = true).kapaliNedeni())
        assertFalse(tam.copy(panelBagli = false).dinlemeli())
        assertEquals("mikrofon denemesi sürüyor", DinlemeKosulu.nedenMetni("tani"))
    }

    @Test
    fun calmaDurumu() {
        var t = 1000L
        val c = CalmaDurumu { t }
        assertFalse(c.konusuyor()); assertFalse(c.kuyrukta())
        c.basladi(CalmaDurumu.SAYFA); c.basladi(CalmaDurumu.ARKA)
        assertTrue(c.konusuyor())
        c.bitti(CalmaDurumu.SAYFA)
        assertTrue("arka plan çalıcısı hâlâ çalıyor", c.konusuyor())
        t = 2000; c.bitti(CalmaDurumu.ARKA)
        assertFalse(c.konusuyor()); assertTrue(c.kuyrukta())                        // bitişten sonra 1,5 sn kuyruk
        t = 3499; assertTrue(c.kuyrukta())
        t = 3500; assertFalse(c.kuyrukta())
        c.bitti(CalmaDurumu.SAYFA)                                                   // çalmayan kaynağın bitişi bitişi kaydırmaz
        assertFalse(c.kuyrukta())
    }
}
