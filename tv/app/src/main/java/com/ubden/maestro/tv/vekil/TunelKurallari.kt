package com.ubden.maestro.tv.vekil

import java.security.MessageDigest

/**
 * Masa tünelinin ortak kuralları: Go'daki `masatunel` paketinin Kotlin karşılığı (bayt bayt aynı kurallar).
 *
 * Yol kuralı bilerek dardır: panelin sayfasının istediği bütün yollar yalnız `[A-Za-z0-9-._~/]` harflerinden oluşur.
 * Yüzde kodlaması, ters bölü, çift bölü, "." ve ".." bölümleri, nokta ile başlayan bölüm, mutlak biçimli hedef ve aşırı
 * uzun yol reddedilir; iletilen yol denetlenen yolun aynısıdır.
 */
object TunelKurallari {
    const val EN_UZUN_YOL = 256
    const val EN_UZUN_SORGU = 256

    /** Merkezin HTML ve JavaScript gövdesinin SHA-256 özeti ("sha256=<64 hex>"). */
    const val GOVDE_OZETI_BASLIGI = "X-Maestro-Govde-Ozeti"
    const val OZET_SINIRI = 8 shl 20

    /** Sayfadan merkeze iletilen istek başlıkları (izin listesi). */
    val ISTEK_BASLIKLARI = listOf(
        "Accept", "Accept-Language", "Cache-Control", "Content-Type",
        "If-Modified-Since", "If-None-Match", "Pragma", "Range", "User-Agent",
    )

    /** Merkezden sayfaya iletilen yanıt başlıkları (izin listesi). Set-Cookie ve Location geçmez. */
    val YANIT_BASLIKLARI = listOf(
        "Accept-Ranges", "Cache-Control", "Content-Encoding", "Content-Language", "Content-Length",
        "Content-Range", "Content-Type", "ETag", "Expires", "Last-Modified", "Vary", "X-Content-Type-Options",
    )

    private fun yolHarfi(c: Char) = c in 'a'..'z' || c in 'A'..'Z' || c in '0'..'9' || c == '-' || c == '.' || c == '_' || c == '~' || c == '/'
    private fun sorguHarfi(c: Char) = c in 'a'..'z' || c in 'A'..'Z' || c in '0'..'9' || c == '-' || c == '.' || c == '_' || c == '~' || c == '=' || c == '&'

    /** Ham istek hedefini yol ve sorguya ayırır; mutlak biçimli, "//" ile başlayan ya da "#" içeren hedef null. */
    fun hedefBol(hedef: String): Pair<String, String>? {
        if (!hedef.startsWith("/") || hedef.startsWith("//") || hedef.contains('#')) return null
        val i = hedef.indexOf('?')
        return if (i < 0) hedef to "" else hedef.substring(0, i) to hedef.substring(i + 1)
    }

    /** "/" ile başlar, en çok 256 bayt, yalnız izinli harfler, boş bölüm yok (kök ve sondaki tek bölü hariç), "." ile başlayan bölüm yok. */
    fun yolGecerli(yol: String): Boolean {
        if (yol.isEmpty() || yol.length > EN_UZUN_YOL || yol[0] != '/') return false
        if (!yol.all { yolHarfi(it) }) return false
        if (yol == "/") return true
        val bolumler = yol.substring(1).split('/')
        bolumler.forEachIndexed { i, b ->
            if (b.isEmpty()) {
                if (i != bolumler.size - 1) return false
            } else if (b[0] == '.') {
                return false
            }
        }
        return true
    }

    fun sorguGecerli(sorgu: String): Boolean = sorgu.length <= EN_UZUN_SORGU && sorgu.all { sorguHarfi(it) }

    /** HTML ve JavaScript türleri gövde özeti taşır. */
    fun ozetliTur(icerikTuru: String?): Boolean {
        val t = (icerikTuru ?: return false).substringBefore(';').trim().lowercase()
        return t in setOf(
            "text/html", "text/javascript", "application/javascript", "application/x-javascript",
            "application/ecmascript", "text/ecmascript",
        )
    }

    fun ozetDegeri(govde: ByteArray): String {
        val o = MessageDigest.getInstance("SHA-256").digest(govde)
        return "sha256=" + o.joinToString("") { "%02x".format(it) }
    }

    private val DONUSUM_IZLERI = listOf(
        "/cdn-cgi/", "-text/javascript\"", "-module\"", "data-cf-settings", "rocket-loader", "cloudflareinsights",
    )

    /** HTML'de ara katman (Cloudflare Rocket Loader...) değişikliğinin izi; yoksa null. */
    fun htmlDonusmus(govde: ByteArray): String? {
        val s = String(govde, Charsets.ISO_8859_1)
        return DONUSUM_IZLERI.firstOrNull { s.contains(it) }
    }

    /**
     * Merkezden gelen HTML/JavaScript gövdesi yolda değişmiş mi: özet başlığı varsa karşılaştırılır, yoksa (eski merkez)
     * HTML'de değişiklik izi aranır. Değişmişse kısa neden, değilse null.
     */
    fun govdeDegismis(ozetBasligi: String?, icerikTuru: String?, govde: ByteArray): String? {
        if (!ozetBasligi.isNullOrBlank()) {
            return if (ozetDegeri(govde) != ozetBasligi.trim()) "gövde özeti uymuyor" else null
        }
        val t = (icerikTuru ?: "").substringBefore(';').trim()
        if (t.equals("text/html", ignoreCase = true)) {
            htmlDonusmus(govde)?.let { return "HTML'de değişiklik izi \"$it\"" }
        }
        return null
    }

    /** WebSocket kapanış kodu karşı uca aynen yollanabilir mi (1005, 1006, 1015 kabloda yollanmaz). */
    fun gonderilebilir(kod: Int): Boolean = kod in 1000..1003 || kod in 1007..1014 || kod in 3000..4999
}
