package com.ubden.maestro.tv.dinleme

import org.json.JSONArray
import org.json.JSONObject
import java.net.URLEncoder
import java.util.Base64

/**
 * ElevenLabs gerçek zamanlı konuşma tanıma iletileri (saf; birim sınamalı). Konsoldaki bağlantının (konsol.js sttAc,
 * sttYolla, sttOlay) birebir karşılığı: aynı model ve parametreler, aynı ileti biçimi.
 */
object SttIleti {
    const val TABAN = "wss://api.elevenlabs.io/v1/speech-to-text/realtime"
    const val HIZ = 16000

    fun adres(belirtec: String): String {
        val p = linkedMapOf("model_id" to "scribe_v3_live", "token" to belirtec, "audio_format" to "pcm_16000", "language_code" to "tr",
            "commit_strategy" to "turn_prediction", "vad_silence_threshold_secs" to "1.5")
        return TABAN + "?" + p.entries.joinToString("&") { (k, v) -> k + "=" + URLEncoder.encode(v, "UTF-8") }
    }

    /** 16 bit PCM (küçük sonlu) parçası; [kesinle] true ise tanıyıcı turu kapatır (konsol: söz bitip yanıt gelmezse). */
    fun parca(pcm: ShortArray, n: Int, kesinle: Boolean = false): String {
        val m = minOf(n, pcm.size).coerceAtLeast(0)
        val b = ByteArray(m * 2)
        for (i in 0 until m) { val v = pcm[i].toInt(); b[2 * i] = (v and 0xff).toByte(); b[2 * i + 1] = ((v shr 8) and 0xff).toByte() }
        return JSONObject().put("message_type", "input_audio_chunk").put("audio_base_64", Base64.getEncoder().encodeToString(b))
            .put("commit", kesinle).put("sample_rate", HIZ).toString()
    }

    sealed class Olay {
        data class Kismi(val metin: String) : Olay()
        data class Kesin(val metin: String) : Olay()
        data class Hata(val tur: String, val mesaj: String) : Olay()
        object Diger : Olay()
    }

    fun coz(json: String): Olay {
        val o = try { JSONObject(json) } catch (e: Exception) { return Olay.Diger }
        val tur = o.optString("message_type")
        return when {
            tur == "partial_transcript" -> Olay.Kismi(o.optString("text").trim())
            tur == "committed_transcript" -> Olay.Kesin(o.optString("text").trim())
            tur.contains("error", ignoreCase = true) ->
                Olay.Hata(tur, (o.optString("error").ifEmpty { o.optString("message") }).ifEmpty { tur }.take(160))
            else -> Olay.Diger
        }
    }
}

/**
 * Panelle etkin uç sözleşmesi (televizyonun yerli dinleme bağlantısı `/ws?tv=1&dinleme=1`; saf, birim sınamalı). Panel tarafı
 * sunucu/pi/panel (ses_ucu.py, panel.py); belgesi protokol/PROTOKOL.md "Etkin uç".
 */
object PanelIleti {
    const val SURUM = 1

    fun merhaba(dinleyebilir: Boolean, neden: String?, etkinIdi: Boolean): String =
        JSONObject().put("t", "uc").put("islem", "merhaba").put("surum", SURUM).put("tur", "tv").put("dinleyebilir", dinleyebilir)
            .put("neden", neden ?: "").put("etkin_idi", etkinIdi).put("bas_konus", true).toString()

    fun durum(dinleyebilir: Boolean, neden: String?): String =
        JSONObject().put("t", "uc").put("islem", "durum").put("dinleyebilir", dinleyebilir).put("neden", neden ?: "").toString()

    /** Üstlenme isteği ("bas_konus": kumandanın mikrofon tuşuna basıldı). [dinleyebilir]: isteğin anındaki güncel durum (ayrı
     *  `durum` iletisi kaybolsa da panel "dinleyemez" demesin; konsolla aynı). */
    fun al(neden: String, guclu: Boolean = true, dinleyebilir: Boolean? = null): String {
        val o = JSONObject().put("t", "uc").put("islem", "al").put("neden", neden).put("guclu", guclu)
        if (dinleyebilir != null) o.put("dinleyebilir", dinleyebilir)
        return o.toString()
    }

    fun birak(neden: String): String = JSONObject().put("t", "uc").put("islem", "birak").put("neden", neden).toString()

    /** Söz: [basMs] sözün başından, [sonMs] sonundan bu yana geçen ms (panel kendi saatiyle hesaplar; saat farkı yok).
     *  [basKonus]: kumandanın mikrofon tuşuyla söylendi (panel yankı kapısını ve içerik süzgeçlerini uygulamaz). */
    fun kullanici(metin: String, basMs: Long, sonMs: Long, basKonus: Boolean = false): String {
        val b = basMs.coerceIn(0, 120_000); val s = sonMs.coerceIn(0, b)
        val o = JSONObject().put("t", "kullanici").put("metin", metin.take(8000)).put("sesli", true).put("mik", true)
            .put("soz_once_ms", JSONArray().put(b).put(s))
        if (basKonus) o.put("bas_konus", true)
        return o.toString()
    }

    fun kes(neden: String): String = JSONObject().put("t", "kes").put("neden", neden).toString()

    sealed class Olay {
        data class EtkinUc(val acik: Boolean, val ben: Boolean, val uc: String?, val ad: String, val tur: String?, val neden: String,
                           val ses: String, val tvArkaDinle: Boolean) : Olay()
        data class EtkinUcRed(val neden: String, val metin: String) : Olay()
        data class KapiRed(val neden: String, val metin: String, val sessiz: Boolean) : Olay()
        object SesKes : Olay()
        /** Panel "televizyona geç" için dinlemeyi açmasını istiyor (izin yoksa izin penceresi). */
        object UcAc : Olay()
        object Diger : Olay()
    }

    fun coz(json: String): Olay {
        val o = try { JSONObject(json) } catch (e: Exception) { return Olay.Diger }
        return when (o.optString("t")) {
            "masa_etkin_uc" -> Olay.EtkinUc(o.optBoolean("acik", false), o.optBoolean("ben", false),
                if (o.isNull("uc")) null else o.optString("uc").ifEmpty { null }, o.optString("ad"),
                if (o.isNull("tur")) null else o.optString("tur").ifEmpty { null }, o.optString("neden"),
                o.optString("ses", "cihaz"), o.optBoolean("tv_arka_dinle", false))
            "masa_etkin_uc_red" -> Olay.EtkinUcRed(o.optString("neden"), o.optString("metin"))
            "masa_kapi_red" -> Olay.KapiRed(o.optString("neden"), o.optString("metin"), o.optBoolean("sessiz", false))
            "masa_ses_kes" -> Olay.SesKes
            "masa_uc_ac" -> Olay.UcAc
            else -> Olay.Diger
        }
    }

    /** masa_etkin_uc_red'in okunaklı metni (panel metin yollamadıysa). */
    fun redMetni(neden: String, metin: String): String = metin.ifBlank {
        when (neden) {
            "kapali_ayar" -> "Televizyona ses ayarda kapalı; dinleme açılamaz."
            "etkin_uc_kapali" -> "Etkin uç ayarda kapalı (MAESTRO_ETKIN_UC); televizyon dinlemez."
            "izin_kapali" -> "Bu televizyonda dinleme izni kapalı (konsolda ajanın dinleme iznini açın)."
            "dinleyemez" -> "Televizyonun mikrofonu hazır değil."
            "baska_uc" -> "Dinleme başka bir cihazda."
            else -> "Dinleme açılamadı ($neden)."
        }
    }
}
