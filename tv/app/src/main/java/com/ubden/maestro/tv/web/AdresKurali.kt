package com.ubden.maestro.tv.web

import com.ubden.maestro.tv.vekil.IcerikPolitikasi

/** WebView'ların yükleyebileceği adresler (saf; sınanır). Gezinti ve alt kaynak isteklerinin ikisi de buradan geçer. */
object AdresKurali {
    /**
     * Yalnız vekilin kökeni. Grafana yolu ([IcerikPolitikasi.GRAFANA_ONEK]) yalnız köprüsüz pano görünümüne açıktır
     * ([grafana] true): o yolun içerik politikası daha gevşektir (`'unsafe-eval'`) ve betiği uygulamanın köprüsünü
     * (window.MaestroTv) görmemelidir. Yüzde kodlaması, "." bölümü ve çift bölü içeren yolları vekil zaten reddeder.
     */
    fun izinli(url: String, koken: String, grafana: Boolean): Boolean {
        if (!url.startsWith("$koken/")) return false
        if (grafana) return true
        val yol = url.substring(koken.length).substringBefore('#').substringBefore('?')
        val oneksiz = "/" + yol.removePrefix("/").substringAfter('/', "")        // "/<önek>/masa/tv/..." → "/masa/tv/..."
        return !IcerikPolitikasi.grafanaMi("$oneksiz/")
    }
}
