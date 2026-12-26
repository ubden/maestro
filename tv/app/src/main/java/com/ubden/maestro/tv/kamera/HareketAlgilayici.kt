package com.ubden.maestro.tv.kamera

/**
 * Nöbet kipinin hareket algılayıcısı (saf, birim sınamalı). Girdi: düşük çözünürlüklü parlaklık
 * ızgarası (ör. 160x90, kameranın Y düzleminden örneklenir; saniyede 2-4 kare). Yöntem kare farkı:
 *
 *  - Arka plan: kayan ortalama (hareketsizken hızlı %10, hareketliyken yavaş %2 öğrenir; hareket eden kişi arka plana
 *    hemen karışmaz, yerinde duran yeni eşya bir süre sonra karışır).
 *  - Işık telafisi: karenin ortalama parlaklığı ile arka planınki arasındaki fark her piksele eklenir (perde, akşam ışığı,
 *    televizyonun kendi ışığı); fark [ISIK_ESIK]'i aşarsa ya da karenin çoğu birden değişirse (ışık açıldı/kapandı, kamera
 *    pozlaması) olay sayılmaz, arka plan yenilenir.
 *  - Bölgesel eşik: ızgara [IZGARA_G]x[IZGARA_Y] bölgeye ayrılır; bölgedeki değişen piksel oranı duyarlılığın oranını aşarsa
 *    bölge "hareketli" (tek pikseldeki gürültü ya da küçük titreşim yetmez).
 *  - Süreklilik: art arda [Duyarlilik.ardArda] karede hareket → olay. Soğuma: iki olay arasında en az `sogumaMs`.
 * Duyarlılık: düşük / orta / yüksek (piksel eşiği, bölge oranı, art arda kare).
 */
class HareketAlgilayici(val duyarlilik: Duyarlilik = Duyarlilik.ORTA, private val sogumaMs: Long = 30_000L) {
    enum class Duyarlilik(val pikselEsik: Int, val bolgeOran: Double, val ardArda: Int) {
        DUSUK(34, 0.16, 3), ORTA(26, 0.09, 2), YUKSEK(18, 0.05, 2);

        companion object {
            fun ad(s: String?): Duyarlilik = when (s) { "dusuk" -> DUSUK; "yuksek" -> YUKSEK; else -> ORTA }
        }
    }

    data class Sonuc(val hareket: Boolean, val olay: Boolean, val skor: Double, val bolgeler: List<Int>, val isik: Boolean)

    private var arka: FloatArray? = null
    private var g = 0
    private var y = 0
    private var ardisik = 0
    private var sonOlay = Long.MIN_VALUE / 2
    var olaySayisi = 0; private set

    fun sifirla() { arka = null; ardisik = 0 }

    fun isle(l: ByteArray, g0: Int, y0: Int, anMs: Long): Sonuc {
        val a = arka
        if (a == null || g0 != g || y0 != y || a.size != l.size) {
            g = g0; y = y0
            arka = FloatArray(l.size) { (l[it].toInt() and 0xff).toFloat() }
            ardisik = 0
            return Sonuc(false, false, 0.0, emptyList(), false)
        }
        var tk = 0.0
        var ta = 0.0
        for (i in l.indices) { tk += (l[i].toInt() and 0xff); ta += a[i] }
        val fark = (tk - ta) / l.size
        val esik = duyarlilik.pikselEsik
        val bg = maxOf(1, g / IZGARA_G)
        val by = maxOf(1, y / IZGARA_Y)
        val degisen = IntArray(IZGARA_G * IZGARA_Y)
        val toplamBolge = IntArray(IZGARA_G * IZGARA_Y)
        var toplamDegisen = 0
        for (r in 0 until y) {
            val br = minOf(IZGARA_Y - 1, r / by)
            for (c in 0 until g) {
                val i = r * g + c
                val b = br * IZGARA_G + minOf(IZGARA_G - 1, c / bg)
                toplamBolge[b]++
                val d = Math.abs((l[i].toInt() and 0xff) - (a[i] + fark))
                if (d > esik) { degisen[b]++; toplamDegisen++ }
            }
        }
        val skor = toplamDegisen.toDouble() / l.size
        val isik = Math.abs(fark) > ISIK_ESIK || skor > TUMU_DEGISTI
        if (isik) {                                     // ışık ya da pozlama: arka plan yenilenir, olay yok
            for (i in l.indices) a[i] = (l[i].toInt() and 0xff).toFloat()
            ardisik = 0
            return Sonuc(false, false, skor, emptyList(), true)
        }
        val bolgeler = ArrayList<Int>()
        for (b in degisen.indices) if (toplamBolge[b] > 0 && degisen[b].toDouble() / toplamBolge[b] > duyarlilik.bolgeOran) bolgeler.add(b)
        val hareket = bolgeler.isNotEmpty()
        ardisik = if (hareket) ardisik + 1 else 0
        val olay = hareket && ardisik >= duyarlilik.ardArda && anMs - sonOlay >= sogumaMs
        if (olay) { sonOlay = anMs; olaySayisi++ }
        val ogren = if (hareket) 0.02f else 0.10f
        for (i in l.indices) a[i] += ((l[i].toInt() and 0xff) - a[i]) * ogren
        return Sonuc(hareket, olay, skor, bolgeler, false)
    }

    companion object {
        const val IZGARA_G = 8
        const val IZGARA_Y = 6
        const val ISIK_ESIK = 38.0
        const val TUMU_DEGISTI = 0.85
    }
}
