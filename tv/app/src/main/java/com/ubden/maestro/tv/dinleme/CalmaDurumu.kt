package com.ubden.maestro.tv.dinleme

/**
 * "Maestro televizyonda konuşuyor" (saf; birim sınamalı). İki çalıcı bildirir: sayfa (Web Audio; köprünün sesBasladi /
 * sesBitti'si) ve yerli arka plan çalıcısı (ArkaPlanSes). Yerel kapı çalma sürerken ve bitişten sonra [KUYRUK_MS] boyunca
 * (oda yankısı, tanıma gecikmesi) yalnız durdurma/hitap sözü arar.
 */
class CalmaDurumu(private val saat: () -> Long = { System.nanoTime() / 1_000_000 }) {
    private val calan = HashSet<String>()
    @Volatile var sonBitis = Long.MIN_VALUE / 2; private set

    @Synchronized fun basladi(kaynak: String) { calan.add(kaynak) }

    @Synchronized fun bitti(kaynak: String) {
        if (calan.remove(kaynak) && calan.isEmpty()) sonBitis = saat()
    }

    @Synchronized fun konusuyor(): Boolean = calan.isNotEmpty()

    /** Konuşuyor ya da bitişin üzerinden [pay] ms geçmedi. */
    @Synchronized fun kuyrukta(pay: Long = KUYRUK_MS): Boolean = calan.isNotEmpty() || saat() - sonBitis < pay

    companion object {
        const val KUYRUK_MS = 1500L
        const val SAYFA = "sayfa"
        const val ARKA = "arka"
    }
}
