package com.ubden.maestro.tv.kamera

import org.json.JSONArray
import org.json.JSONObject

/**
 * Kamera iletileri (saf, birim sınamalı). Panel ile uygulamanın yerli kamera bağlantısı
 * (`/ws?tv=1&kamera=1`) arasındaki sözleşme:
 *
 *  panel → uygulama  {"t":"tv_kamera","kip":"goruntu"|"canli"|"nobet","belirtec":"…", kalite, fps, sure_sn, genislik, yukseklik,
 *                     duyarlilik, soguma_sn, onizleme}  ya da  {"t":"tv_kamera","kip":"kapat","hangi":"canli"|"nobet"|"hepsi"}
 *  uygulama → panel  {"t":"tv_kamera_durum","durum":"acik"|"kapali"|"hata"|"duraklatildi","kip","neden", ...}
 *                    {"t":"tv_nobet_olay","olay":"…","an":ms,"skor":0..1,"bolgeler":[…]}
 *  kareler           POST {merkez}/masa/tv/kamera/<belirteç>[?olay=…&sira=n] (gövde JPEG, masa bileti; panel yalnız kendi
 *                    verdiği ve o an geçerli belirteci kabul eder)
 *
 * Belirteç panelin rastgele, tahmin edilemez değeridir; uygulama yalnız biçimini denetler. Sayılar sınırlanır.
 */
object KameraIletileri {
    val BELIRTEC_RE = Regex("[A-Za-z0-9_-]{16,64}")
    private val DUYARLILIK = setOf("dusuk", "orta", "yuksek")

    enum class Kip(val ad: String) { GORUNTU("goruntu"), CANLI("canli"), NOBET("nobet") }

    data class Istek(
        val kip: Kip,
        val belirtec: String,
        val kalite: Int = 80,
        val fps: Double = 3.0,
        val sureSn: Int = 600,
        val genislik: Int = 1280,
        val yukseklik: Int = 720,
        val duyarlilik: String = "orta",
        val sogumaSn: Int = 30,
        val onizleme: Boolean = true,
        /** Nöbet arka planda da sürsün (panelin MAESTRO_NOBET_ARKA izni; ekranda gösterge olmaz). */
        val arka: Boolean = false,
    )

    /** Kapatma isteği: hangi kip (null: hepsi). */
    data class Kapat(val kip: Kip?)

    /** Panelin iletisi → [Istek], [Kapat] ya da null (bu bağlantının iletisi değil ya da geçersiz). */
    fun coz(metin: String): Any? {
        val o = try { JSONObject(metin) } catch (e: Exception) { return null }
        if (o.optString("t") != "tv_kamera") return null
        val kip = o.optString("kip")
        if (kip == "kapat") return Kapat(Kip.values().firstOrNull { it.ad == o.optString("hangi") })
        val k = Kip.values().firstOrNull { it.ad == kip } ?: return null
        val b = o.optString("belirtec")
        if (!BELIRTEC_RE.matches(b)) return null
        val g = o.optInt("genislik", 1280).coerceIn(320, 1920)
        val y = o.optInt("yukseklik", 720).coerceIn(180, 1080)
        return Istek(
            kip = k, belirtec = b,
            kalite = o.optInt("kalite", 80).coerceIn(30, 95),
            fps = o.optDouble("fps", 3.0).let { if (it.isNaN()) 3.0 else it }.coerceIn(0.5, 5.0),
            sureSn = o.optInt("sure_sn", 600).coerceIn(5, 3600),
            genislik = g - g % 2, yukseklik = y - y % 2,
            duyarlilik = o.optString("duyarlilik", "orta").let { if (it in DUYARLILIK) it else "orta" },
            sogumaSn = o.optInt("soguma_sn", 30).coerceIn(5, 600),
            onizleme = o.optBoolean("onizleme", true),
            arka = k == Kip.NOBET && o.optBoolean("arka", false),
        )
    }

    fun durum(durum: String, kip: Kip?, neden: String = "", ek: JSONObject? = null): String {
        val o = ek ?: JSONObject()
        return o.put("t", "tv_kamera_durum").put("durum", durum).put("kip", kip?.ad ?: "").put("neden", neden).toString()
    }

    fun nobetOlayi(olay: String, anMs: Long, skor: Double, bolgeler: List<Int>): String =
        JSONObject().put("t", "tv_nobet_olay").put("olay", olay).put("an", anMs)
            .put("skor", Math.round(skor * 1000) / 1000.0).put("bolgeler", JSONArray(bolgeler.take(64))).toString()

    /** Olay kimliği: yalnız [a-z0-9] (sorguda tünel harfleri), çakışmasız (zaman + sayaç). */
    fun olayKimligi(anMs: Long, sayac: Int): String = "o" + java.lang.Long.toString(anMs, 36) + java.lang.Integer.toString(sayac and 0xffff, 36)

    /** Karenin yükleme yolu ve sorgusu: /masa/tv/kamera/<b> + "olay=…&sira=n" (nöbet) ya da "tur=goruntu|canli". */
    fun yukleme(belirtec: String, kip: Kip, olay: String? = null, sira: Int = 0): Pair<String, String> {
        require(BELIRTEC_RE.matches(belirtec))
        val sorgu = when {
            olay != null -> "olay=$olay&sira=$sira"
            kip == Kip.CANLI && sira > 0 -> "tur=canli&n=$sira"          // canlı karelerin sırası
            else -> "tur=${kip.ad}"
        }
        return "/masa/tv/kamera/$belirtec" to sorgu
    }
}
