package com.ubden.maestro.tv.dinleme

import java.text.Normalizer

/**
 * Sözün karşılaştırma biçimi (saf; birim sınamalı): panelin `masa.soz_duzle`'si ve konsol.js `sozDuzle` ile aynı kural.
 * NFC, Türkçe büyük/küçük harf (I→ı, İ→i), küçük harf, birleşik nokta atılır, Türkçe harfler ASCII'ye, harf ve rakam dışı
 * her şey boşluk, boşluklar teke.
 */
object Metin {
    private val TR = mapOf('ç' to 'c', 'ğ' to 'g', 'ı' to 'i', 'ö' to 'o', 'ş' to 's', 'ü' to 'u', 'â' to 'a', 'î' to 'i', 'û' to 'u')

    fun duzle(s: String?): String {
        val n = Normalizer.normalize(s ?: "", Normalizer.Form.NFC).replace('I', 'ı').replace('İ', 'i').lowercase(java.util.Locale.ROOT)
            .replace("̇", "")
        val b = StringBuilder(n.length)
        for (c in n) {
            val t = TR[c] ?: c
            b.append(if (Character.isLetterOrDigit(t)) t else ' ')
        }
        return b.toString().split(' ').filter { it.isNotEmpty() }.joinToString(" ")
    }

    fun sozcukler(s: String?): List<String> = duzle(s).split(' ').filter { it.isNotEmpty() }

    // ------------------------------------------------------------------------------------------------ biriktirme
    /** konsol.js BAGLAC: cümle bu sözcükle biterse yarımdır (daha uzun beklenir). */
    private val BAGLAC = setOf("ve", "veya", "ya", "ama", "fakat", "ancak", "cunku", "yani", "ki", "ile", "icin", "gibi", "de", "da",
        "hem", "sey", "hani", "mesela", "ornegin", "ayrica", "bir", "sonra", "eger", "ise", "diye", "kadar", "daha", "su", "bu", "o",
        "bide", "birde", "hatta", "ayni", "zamanda", "ee", "ii")

    /** Söz yarım mı (konsol.js `yarim`): virgül/noktalı virgül/iki nokta/üç nokta/tire ile ya da bağlaçla bitiyor ya da nokta,
     *  ünlem, soru işaretiyle bitmiyor. */
    fun yarim(t: String): Boolean {
        val s = t.trim()
        if (s.isEmpty()) return true
        if (s.last() in ",;:…-" || s.endsWith("..")) return true
        val w = sozcukler(s)
        if (w.isEmpty() || w.last() in BAGLAC) return true
        return s.last() !in ".!?"
    }

    /** Kesinleşen sözden sonra gönderimden önce beklenen süre (ms): konsol.js BEKLEME.normal [tamam, yarım]. */
    const val BEKLE_TAMAM_MS = 1100L
    const val BEKLE_YARIM_MS = 2800L

    fun bekleme(birikim: String): Long = if (yarim(birikim)) BEKLE_YARIM_MS else BEKLE_TAMAM_MS
}
