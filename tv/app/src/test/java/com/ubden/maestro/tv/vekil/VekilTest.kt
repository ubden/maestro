package com.ubden.maestro.tv.vekil

import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.Response
import okhttp3.WebSocket
import okhttp3.WebSocketListener
import okhttp3.mockwebserver.Dispatcher
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import okhttp3.mockwebserver.RecordedRequest
import okio.ByteString
import okio.ByteString.Companion.toByteString
import org.json.JSONObject
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import java.io.BufferedReader
import java.io.InputStreamReader
import java.net.InetAddress
import java.net.Socket
import java.util.concurrent.CopyOnWriteArrayList
import java.util.concurrent.LinkedBlockingQueue
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicInteger

/**
 * Vekil uçtan uca: MockWebServer merkez rolünde (geri döngüde düz HTTP kabul edilir). Sayfa tarafı ham soket (başlıklar
 * tam denetimde) ya da OkHttp WebSocket istemcisi. Go masavekil sınamalarının karşılığı.
 */
class VekilTest {
    private lateinit var merkez: MockWebServer
    private lateinit var vekil: Vekil
    private val alinan = CopyOnWriteArrayList<RecordedRequest>()
    private val verilenBilet = AtomicInteger(0)
    @Volatile private var biletHatasi: String? = null
    @Volatile private var yanitlar: (RecordedRequest) -> MockResponse = { MockResponse().setResponseCode(404) }
    private val gunluk = CopyOnWriteArrayList<String>()
    private val http = OkHttpClient.Builder().build()

    @Before
    fun kur() {
        merkez = MockWebServer()
        merkez.dispatcher = object : Dispatcher() {
            override fun dispatch(request: RecordedRequest): MockResponse { alinan.add(request); return yanitlar(request) }
        }
        merkez.start(InetAddress.getByName("127.0.0.1"), 0)
        val taban = merkez.url("/pwa/ajan").toString()
        vekil = Vekil(
            kaynak = { _ ->
                biletHatasi?.let { throw BiletHatasi(it) }
                Bilet("m1.0011223344556677.gizli" + verilenBilet.incrementAndGet(), 600_000, taban)
            },
            istemci = http,
            gunluk = { gunluk.add(it) },
            yerel = YerelKaynak { ad -> if (ad == "tani.html") "<html>tani</html>".toByteArray() to "text/html; charset=utf-8" else null },
        )
    }

    @After
    fun kapat() {
        vekil.close()
        merkez.shutdown()
    }

    /** Ham HTTP isteği; (durum, başlıklar küçük harfli, gövde) döner. */
    private fun ham(istek: String): Triple<Int, Map<String, String>, String> {
        Socket("127.0.0.1", vekil.port).use { s ->
            s.soTimeout = 10_000
            s.getOutputStream().write(istek.toByteArray(Charsets.ISO_8859_1))
            val r = BufferedReader(InputStreamReader(s.getInputStream(), Charsets.UTF_8))
            val durum = r.readLine().split(' ')[1].toInt()
            val b = HashMap<String, String>()
            while (true) {
                val l = r.readLine() ?: break
                if (l.isEmpty()) break
                val i = l.indexOf(':')
                b[l.substring(0, i).lowercase()] = l.substring(i + 1).trim()
            }
            return Triple(durum, b, r.readText())
        }
    }

    private fun onek(): String = vekil.adres().removePrefix(vekil.koken)    // "/<önek>/"
    private fun get(yol: String, ek: String = "", host: String = "127.0.0.1:${vekil.port}") =
        ham("GET $yol HTTP/1.1\r\nHost: $host\r\n${ek}Connection: close\r\n\r\n")

    @Test
    fun onekliIstekBiletleMerkezeGider() {
        yanitlar = {
            MockResponse().setBody("<html>tv</html>").setHeader("Content-Type", "text/html; charset=utf-8")
                .setHeader("Set-Cookie", "kotu=1").setHeader("Location", "https://kotu.com/").setHeader("X-Gizli", "x")
                .setHeader(TunelKurallari.GOVDE_OZETI_BASLIGI, TunelKurallari.ozetDegeri("<html>tv</html>".toByteArray()))
        }
        val (d, b, govde) = get(onek() + "masa/tv?tv=1", "Cookie: a=b\r\nOrigin: ${vekil.koken}\r\nReferer: ${vekil.adres()}\r\nX-Maestro-Yerel: sahte\r\nAccept: text/html\r\n")
        assertEquals(200, d)
        assertEquals("<html>tv</html>", govde)
        assertNull(b["set-cookie"]); assertNull(b["location"]); assertNull(b["x-gizli"])
        assertTrue(b["content-security-policy"]!!.contains("connect-src 'self' ws://127.0.0.1:${vekil.port}"))
        assertEquals("no-referrer", b["referrer-policy"])
        val r = alinan.single()
        assertEquals("/pwa/ajan/masa/masa/tv?tv=1", r.path)
        assertTrue(r.getHeader("X-Maestro-Bilet")!!.startsWith("m1.0011223344556677.gizli"))
        assertNull(r.getHeader("Cookie")); assertNull(r.getHeader("Origin")); assertNull(r.getHeader("Referer"))
        assertNull(r.getHeader("X-Maestro-Yerel"))
        assertEquals("text/html", r.getHeader("Accept"))
        assertEquals("identity", r.getHeader("Accept-Encoding"))
        assertFalse(gunluk.any { it.contains("gizli") || it.contains(onek().trim('/')) })   // bilet ve önek günlüğe yazılmaz
    }

    @Test
    fun kurallaraUymayanIstekMerkezeGitmez() {
        assertEquals(404, get("/masa/tv").first)                                  // öneksiz
        assertEquals(404, get("/yanlisonek/masa/tv").first)
        assertEquals(404, get(onek() + "masa/%2e%2e/api/onay").first)            // yüzde kodlaması
        assertEquals(404, get(onek() + "masa/../api").first)
        assertEquals(404, get(onek() + "ws?a=%20").first)
        assertEquals(403, get(onek() + "masa/tv", host = "localhost:${vekil.port}").first)                  // DNS yeniden bağlama
        assertEquals(403, get(onek() + "masa/tv", "Origin: http://127.0.0.1:1\r\n").first)
        assertEquals(403, get(onek() + "masa/tv", "Sec-Fetch-Site: cross-site\r\n").first)
        assertEquals(400, ham("GET http://127.0.0.1/${onek()} HTTP/1.1\r\nHost: 127.0.0.1:${vekil.port}\r\n\r\n").first)
        assertEquals(400, ham("BOZUK\r\n\r\n").first)
        assertTrue(alinan.isEmpty())
    }

    @Test
    fun yerelDosyaVeYanki() {
        val (d, b, govde) = get(onek() + "_tv/tani.html")
        assertEquals(200, d)
        assertEquals("<html>tani</html>", govde)
        assertTrue(b["content-type"]!!.startsWith("text/html"))
        assertEquals(404, get(onek() + "_tv/yok.js").first)
        val gelen = LinkedBlockingQueue<String>()
        val w = http.newWebSocket(Request.Builder().url(vekil.adres() + "_tv/yanki").header("Origin", vekil.koken).build(),
            object : WebSocketListener() {
                override fun onOpen(webSocket: WebSocket, response: Response) { webSocket.send("maestro-yanki") }
                override fun onMessage(webSocket: WebSocket, text: String) { gelen.add(text) }
            })
        assertEquals("maestro-yanki", gelen.poll(5, TimeUnit.SECONDS))
        w.close(1000, null)
        assertTrue(alinan.isEmpty())
    }

    @Test
    fun yetkisizseTazeBiletleYenidenDenemeVeOzet() {
        // 401: bilet atılır, GET taze biletle bir kez yeniden denenir
        val sayac = AtomicInteger(0)
        yanitlar = { if (sayac.incrementAndGet() == 1) MockResponse().setResponseCode(401) else MockResponse().setBody("{}").setHeader("Content-Type", "application/json") }
        assertEquals(200, get(onek() + "api/durum").first)
        assertEquals(2, alinan.size)
        assertTrue(alinan[0].getHeader("X-Maestro-Bilet") != alinan[1].getHeader("X-Maestro-Bilet"))
        // gövde özeti tutmazsa sayfaya 502 (yolda değiştirilmiş HTML)
        yanitlar = { MockResponse().setBody("<html>degismis</html>").setHeader("Content-Type", "text/html").setHeader(TunelKurallari.GOVDE_OZETI_BASLIGI, "sha256=" + "0".repeat(64)) }
        assertEquals(502, get(onek() + "masa/tv").first)
        assertTrue(gunluk.any { it.contains("yolda değiştirilmiş") })
    }

    @Test
    fun biletYoksaNedenliHizmetYok() {
        biletHatasi = "masa_izin_yok"
        val (d, _, govde) = get(onek() + "masa/tv")
        assertEquals(503, d)
        assertEquals("masa_izin_yok", JSONObject(govde).getString("neden"))
        assertEquals("masa_izin_yok", vekil.durum().biletHata)
        assertTrue(alinan.isEmpty())
    }

    @Test
    fun webSocketIkiYonluVeBiletBasligi() {
        val merkezGelen = LinkedBlockingQueue<Any>()
        yanitlar = {
            MockResponse().withWebSocketUpgrade(object : WebSocketListener() {
                override fun onOpen(webSocket: WebSocket, response: Response) { webSocket.send("""{"t":"masa_durum"}""") }
                override fun onMessage(webSocket: WebSocket, text: String) { merkezGelen.add(text); webSocket.send("yanit:$text") }
                override fun onMessage(webSocket: WebSocket, bytes: ByteString) { merkezGelen.add(bytes); webSocket.send(bytes) }
                override fun onClosing(webSocket: WebSocket, code: Int, reason: String) { merkezGelen.add("kapanis:$code"); webSocket.close(code, reason) }
            })
        }
        val sayfaGelen = LinkedBlockingQueue<Any>()
        val w = http.newWebSocket(Request.Builder().url(vekil.adres() + "ws?tv=1").header("Origin", vekil.koken).build(),
            object : WebSocketListener() {
                override fun onMessage(webSocket: WebSocket, text: String) { sayfaGelen.add(text) }
                override fun onMessage(webSocket: WebSocket, bytes: ByteString) { sayfaGelen.add(bytes) }
                override fun onClosing(webSocket: WebSocket, code: Int, reason: String) { sayfaGelen.add("kapanis:$code") }
            })
        assertEquals("""{"t":"masa_durum"}""", sayfaGelen.poll(5, TimeUnit.SECONDS))
        w.send("""{"t":"masa_tts","olay":"basladi"}""")
        assertEquals("""{"t":"masa_tts","olay":"basladi"}""", merkezGelen.poll(5, TimeUnit.SECONDS))
        assertEquals("""yanit:{"t":"masa_tts","olay":"basladi"}""", sayfaGelen.poll(5, TimeUnit.SECONDS))
        val ikili = ByteArray(70_000) { it.toByte() }.toByteString()
        w.send(ikili)
        assertEquals(ikili, merkezGelen.poll(5, TimeUnit.SECONDS))
        assertEquals(ikili, sayfaGelen.poll(5, TimeUnit.SECONDS))
        val r = alinan.single()
        assertEquals("/pwa/ajan/masa/ws?tv=1", r.path)
        assertTrue(r.getHeader("X-Maestro-Bilet")!!.startsWith("m1."))
        assertEquals(1, vekil.acikWs.get())
        w.close(4000, "sayfa_kapatti")
        assertEquals("kapanis:4000", merkezGelen.poll(5, TimeUnit.SECONDS))
        val son = System.nanoTime() + TimeUnit.SECONDS.toNanos(5)
        while (vekil.acikWs.get() != 0 && System.nanoTime() < son) Thread.sleep(20)
        assertEquals(0, vekil.acikWs.get())
    }

    @Test
    fun merkezKapatinceSayfaAyniKoduAlir() {
        yanitlar = {
            MockResponse().withWebSocketUpgrade(object : WebSocketListener() {
                override fun onOpen(webSocket: WebSocket, response: Response) { webSocket.close(4011, "bilet_suresi_doldu") }
            })
        }
        val sayfaGelen = LinkedBlockingQueue<String>()
        http.newWebSocket(Request.Builder().url(vekil.adres() + "ws").header("Origin", vekil.koken).build(),
            object : WebSocketListener() {
                override fun onClosing(webSocket: WebSocket, code: Int, reason: String) { sayfaGelen.add("$code $reason") }
                override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) { sayfaGelen.add("hata ${response?.code}") }
            })
        assertEquals("4011 bilet_suresi_doldu", sayfaGelen.poll(5, TimeUnit.SECONDS))
    }

    @Test
    fun webSocketMerkezReddederseAyniDurum() {
        yanitlar = { MockResponse().setResponseCode(404) }
        val sonuc = LinkedBlockingQueue<Int>()
        http.newWebSocket(Request.Builder().url(vekil.adres() + "ws").header("Origin", vekil.koken).build(),
            object : WebSocketListener() {
                override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) { sonuc.add(response?.code ?: 0) }
            })
        assertEquals(404, sonuc.poll(5, TimeUnit.SECONDS))
        val son = System.nanoTime() + TimeUnit.SECONDS.toNanos(5)
        while (vekil.acikWs.get() != 0 && System.nanoTime() < son) Thread.sleep(20)
        assertEquals(0, vekil.acikWs.get())
    }
}
