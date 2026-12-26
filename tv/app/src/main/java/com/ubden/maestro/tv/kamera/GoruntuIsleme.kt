package com.ubden.maestro.tv.kamera

import java.nio.ByteBuffer

/**
 * Görüntü yardımcıları (TV ikinci aşama; saf, birim sınamalı: yalnız java.nio). Camera2'nin YUV_420_888 düzlemleri (satır ve
 * piksel adımlarıyla) NV21'e çevrilir (JPEG için android.graphics.YuvImage NV21 ister); hareket algılayıcı için Y düzleminden
 * küçük bir parlaklık ızgarası örneklenir; nöbet önizlemesi için NV21 tam sayı katsayıyla küçültülür.
 */
object GoruntuIsleme {
    /** Kamera çıktı boyutları arasından istenene en yakın (önce tam eşleşme, sonra aynı en-boy oranında en yakın alan). */
    fun boyutSec(boyutlar: List<Pair<Int, Int>>, g: Int, y: Int): Pair<Int, Int>? {
        if (boyutlar.isEmpty()) return null
        boyutlar.firstOrNull { it.first == g && it.second == y }?.let { return it }
        val oran = g.toDouble() / y
        val ayniOran = boyutlar.filter { Math.abs(it.first.toDouble() / it.second - oran) < 0.02 && it.first <= 1920 }
        val aday = ayniOran.ifEmpty { boyutlar.filter { it.first <= 1920 }.ifEmpty { boyutlar } }
        return aday.minByOrNull { Math.abs(it.first.toLong() * it.second - g.toLong() * y) }
    }

    /**
     * YUV_420_888 → NV21 (Y düzlemi, ardından V,U çiftleri). `g`, `y` çift olmalı. Tamponlar mutlak dizinle okunur (konumları
     * değişmez). Satır adımı genişliğe eşit ve piksel adımı 1 ise Y satırları topluca kopyalanır.
     */
    fun nv21(g: Int, y: Int, yB: ByteBuffer, yRow: Int, yPix: Int, uB: ByteBuffer, vB: ByteBuffer, uvRow: Int, uvPix: Int,
             hedef: ByteArray? = null): ByteArray {
        val boy = g * y + 2 * (g / 2) * (y / 2)
        val o = if (hedef != null && hedef.size == boy) hedef else ByteArray(boy)
        if (yPix == 1) {
            val d = yB.duplicate()
            for (r in 0 until y) { d.position(r * yRow); d.get(o, r * g, g) }
        } else {
            var i = 0
            for (r in 0 until y) { val bas = r * yRow; for (c in 0 until g) o[i++] = yB.get(bas + c * yPix) }
        }
        var i = g * y
        for (r in 0 until y / 2) {
            val bas = r * uvRow
            for (c in 0 until g / 2) {
                val j = bas + c * uvPix
                o[i++] = vB.get(j)
                o[i++] = uB.get(j)
            }
        }
        return o
    }

    /** Y düzleminden hg x hy parlaklık ızgarası (en yakın örnek; hareket algılayıcı için yeterli ve ucuz). */
    fun kucukLuma(yB: ByteBuffer, yRow: Int, yPix: Int, g: Int, y: Int, hg: Int, hy: Int, hedef: ByteArray? = null): ByteArray {
        val o = if (hedef != null && hedef.size == hg * hy) hedef else ByteArray(hg * hy)
        var i = 0
        for (r in 0 until hy) {
            val sy = (r * y + y / 2) / hy
            val bas = sy * yRow
            for (c in 0 until hg) {
                val sx = (c * g + g / 2) / hg
                o[i++] = yB.get(bas + sx * yPix)
            }
        }
        return o
    }

    /** NV21'den küçük parlaklık ızgarası (sınama ve yedek yol için; kucukLuma ile aynı örnekleme). */
    fun kucukLumaNv21(nv: ByteArray, g: Int, y: Int, hg: Int, hy: Int): ByteArray =
        kucukLuma(ByteBuffer.wrap(nv), g, 1, g, y, hg, hy)

    /** NV21'i `kat` katsayıyla küçültür (önizleme); boyutlar çift kalır. (veri, genişlik, yükseklik). */
    fun nv21Kucult(nv: ByteArray, g: Int, y: Int, kat: Int): Triple<ByteArray, Int, Int> {
        val k = kat.coerceAtLeast(1)
        val kg = (g / k) and 1.inv()
        val ky = (y / k) and 1.inv()
        val o = ByteArray(kg * ky + 2 * (kg / 2) * (ky / 2))
        var i = 0
        for (r in 0 until ky) { val sr = r * k * g; for (c in 0 until kg) o[i++] = nv[sr + c * k] }
        val uv = g * y
        for (r in 0 until ky / 2) {
            val sr = uv + (r * k) * g
            for (c in 0 until kg / 2) {
                val s = sr + (c * k) * 2
                o[i++] = nv[s]; o[i++] = nv[s + 1]
            }
        }
        return Triple(o, kg, ky)
    }

    /** Ortalama parlaklık (0-255). */
    fun ortalama(l: ByteArray): Double {
        if (l.isEmpty()) return 0.0
        var t = 0L
        for (b in l) t += (b.toInt() and 0xff)
        return t.toDouble() / l.size
    }
}
