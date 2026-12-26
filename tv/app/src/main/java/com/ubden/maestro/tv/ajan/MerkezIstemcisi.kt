package com.ubden.maestro.tv.ajan

import okhttp3.ConnectionSpec
import okhttp3.OkHttpClient
import java.util.concurrent.TimeUnit

/** Merkeze giden bütün bağlantıların ortak HTTP istemcisi (ajan, vekil, ses, dinleme ve kamera bağlantıları bundan türer). */
object MerkezIstemcisi {
    /**
     * Yönlendirme izlenmez: 307 yanıtı eşleştirme kodunu, WebSocket el sıkışmasındaki yönlendirme de ajan belirtecini
     * kullanıcının onaylamadığı bir makineye taşıyabilirdi.
     */
    fun kur(): OkHttpClient = OkHttpClient.Builder()
        .connectTimeout(20, TimeUnit.SECONDS)
        .readTimeout(30, TimeUnit.SECONDS)
        .followRedirects(false).followSslRedirects(false)
        .connectionSpecs(listOf(ConnectionSpec.MODERN_TLS, ConnectionSpec.CLEARTEXT))   // düz HTTP yalnız 127.0.0.1 (ag_guvenligi.xml)
        .build()
}
