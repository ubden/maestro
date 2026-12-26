package com.ubden.maestro.tv.ajan

import okhttp3.Request
import okhttp3.Response
import okhttp3.WebSocket
import okhttp3.WebSocketListener
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import org.json.JSONObject
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Before
import org.junit.Test
import java.util.concurrent.LinkedBlockingQueue
import java.util.concurrent.TimeUnit

/** Merkez yönlendirirse eşleştirme kodu ve ajan belirteci ikinci makineye gitmez. */
class MerkezIstemcisiTest {
    private val merkez = MockWebServer()
    private val baska = MockWebServer()
    private val http = MerkezIstemcisi.kur()

    @Before fun kur() { merkez.start(); baska.start() }
    @After fun kapat() { merkez.shutdown(); baska.shutdown() }

    private fun yonlendir(durum: Int) =
        merkez.enqueue(MockResponse().setResponseCode(durum).setHeader("Location", baska.url("/pwa/ajan/kayit").toString()))

    @Test
    fun kayitYonlendirmeyiIzlemez() {
        for (durum in listOf(301, 302, 307, 308)) {
            yonlendir(durum)
            baska.enqueue(MockResponse().setBody("""{"ajan_id":"aj_0123456789ab","belirtec":"${"A".repeat(43)}","ad":"x"}"""))
            try {
                Kayit.kaydol(http, merkez.url("/pwa/ajan").toString(), "ABCD-EFGH", null, JSONObject())
                fail("HTTP $durum izlendi")
            } catch (e: KayitHatasi) {
                assertTrue(e.message, e.message!!.contains("yönlendiriyor (HTTP $durum)"))
            }
        }
        assertEquals(4, merkez.requestCount)
        assertEquals("kod ikinci makineye gitmedi", 0, baska.requestCount)
    }

    @Test
    fun webSocketYonlendirmeyiIzlemez() {
        yonlendir(307)
        val sonuc = LinkedBlockingQueue<Int>()
        http.newWebSocket(Request.Builder().url(merkez.url("/pwa/ajan/ws")).header("Authorization", "Bearer gizli").build(),
            object : WebSocketListener() {
                override fun onOpen(webSocket: WebSocket, response: Response) { sonuc.add(response.code) }
                override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) { sonuc.add(response?.code ?: -1) }
            })
        assertEquals(307, sonuc.poll(10, TimeUnit.SECONDS))
        assertEquals(0, baska.requestCount)
    }

    @Test
    fun turetilenIstemcilerdeDeKapali() {
        val t = http.newBuilder().readTimeout(0, TimeUnit.MILLISECONDS).build()
        for (i in listOf(http, t)) { assertFalse(i.followRedirects); assertFalse(i.followSslRedirects) }
    }
}
