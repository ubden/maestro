package com.ubden.maestro.tv.kumanda

import android.view.KeyEvent
import org.json.JSONObject

/**
 * Kumanda katmanı: yakınlaştırma, kapatma, birden çok pencereden birini tam ekran yapma ve değiştirme kumandayla. Sayfa (tv.js) o an hangi tuşları istediğini köprüyle bildirir
 * (`MaestroTv.kumandaDurumu({aktif, geri, sec, oynat})`): gösterim panosu, Grafana panosu ya da Nöbetçi görünümü açıkken yön
 * tuşları, Seç, Geri, ileri/geri sar sayfaya gider (`maestroTvTus(ad)`) ve tüketilir. İstenmeyen tuş uygulamada işler:
 * Seç yalnız mikrofon izni yoksa izin ister (dinleme kumandanın mikrofon tuşudur), Oynat/Duraklat Maestro'nun sesini keser,
 * Geri uygulamadan çıkar, Menü Tanı'yı açar (Menü hiçbir zaman sayfaya gitmez). Kumandadan ONAY verilmez: sayfa onay kartına tuş bağlamaz.
 */
data class KumandaIstegi(val aktif: Boolean = false, val geri: Boolean = false, val sec: Boolean = false, val oynat: Boolean = false) {
    companion object {
        fun coz(json: String?): KumandaIstegi = try {
            val o = JSONObject(json ?: "{}")
            KumandaIstegi(o.optBoolean("aktif"), o.optBoolean("geri"), o.optBoolean("sec"), o.optBoolean("oynat"))
        } catch (e: Exception) { KumandaIstegi() }
    }
}

object KumandaEsleme {
    /** Basılı tutulunca yinelenen tuşlar (kaydırma, yakınlaştırma, sarma); öbürleri tek basış. */
    val TEKRARLI = setOf("yukari", "asagi", "sol", "sag", "ileri_sar", "geri_sar")

    /** Tuş kodu → sayfadaki adı (yalnız kumanda katmanının tuşları; Menü ve ses tuşları yok). */
    fun ad(kod: Int): String? = when (kod) {
        KeyEvent.KEYCODE_DPAD_UP -> "yukari"
        KeyEvent.KEYCODE_DPAD_DOWN -> "asagi"
        KeyEvent.KEYCODE_DPAD_LEFT -> "sol"
        KeyEvent.KEYCODE_DPAD_RIGHT -> "sag"
        KeyEvent.KEYCODE_DPAD_CENTER, KeyEvent.KEYCODE_ENTER, KeyEvent.KEYCODE_NUMPAD_ENTER -> "sec"
        KeyEvent.KEYCODE_BACK -> "geri"
        KeyEvent.KEYCODE_MEDIA_FAST_FORWARD -> "ileri_sar"
        KeyEvent.KEYCODE_MEDIA_REWIND -> "geri_sar"
        KeyEvent.KEYCODE_MEDIA_PLAY_PAUSE, KeyEvent.KEYCODE_MEDIA_PLAY, KeyEvent.KEYCODE_MEDIA_PAUSE -> "oynat"
        else -> null
    }

    /** Tuş sayfaya mı gider (true: uygulama kendi işini yapmaz). */
    fun sayfayaMi(ad: String, istek: KumandaIstegi): Boolean = when (ad) {
        "yukari", "asagi", "sol", "sag", "ileri_sar", "geri_sar" -> istek.aktif
        "sec" -> istek.sec
        "geri" -> istek.geri
        "oynat" -> istek.oynat
        else -> false
    }
}

/** Etkinliğin tuş süzgeci: sayfaya giden tuşun bırakılışı (ACTION_UP) da tüketilir (Geri bırakılınca uygulama kapanmasın). */
class Kumanda(private val sayfayaYolla: (String) -> Unit) {
    @Volatile var istek = KumandaIstegi()
    private val tutulan = HashSet<Int>()

    /** true: tuş sayfaya gitti, etkinlik başka iş yapmaz. */
    fun isle(e: KeyEvent): Boolean {
        val ad = KumandaEsleme.ad(e.keyCode) ?: return false
        return when (e.action) {
            KeyEvent.ACTION_DOWN -> {
                if (!KumandaEsleme.sayfayaMi(ad, istek)) return false
                tutulan.add(e.keyCode)
                if (e.repeatCount == 0 || ad in KumandaEsleme.TEKRARLI) sayfayaYolla(ad)
                true
            }
            KeyEvent.ACTION_UP -> tutulan.remove(e.keyCode)
            else -> false
        }
    }

    fun sifirla() { istek = KumandaIstegi(); tutulan.clear() }
}
