package com.ubden.maestro.tv

import android.util.Log
import java.text.SimpleDateFormat
import java.util.ArrayDeque
import java.util.Date
import java.util.Locale

/**
 * Uygulama günlüğü: logcat (etiket "MaestroTV") ve son 200 satır bellekte (tanı ekranında görünür). Belirteç, bilet ve
 * vekil öneki hiçbir zaman yazılmaz (çağıranlar yalnız özet yazar).
 */
object Gunluk {
    private const val ETIKET = "MaestroTV"
    private val satirlar = ArrayDeque<String>()
    private val bicim = SimpleDateFormat("HH:mm:ss", Locale.ROOT)

    @Synchronized fun yaz(s: String) {
        Log.i(ETIKET, s)
        satirlar.addLast(bicim.format(Date()) + "  " + s.take(300))
        while (satirlar.size > 200) satirlar.removeFirst()
    }

    @Synchronized fun son(n: Int): List<String> = satirlar.toList().takeLast(n)
}
