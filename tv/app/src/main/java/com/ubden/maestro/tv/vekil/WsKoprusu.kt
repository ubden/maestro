package com.ubden.maestro.tv.vekil

import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.Response
import okhttp3.WebSocket
import okhttp3.WebSocketListener
import okio.ByteString
import okio.ByteString.Companion.toByteString
import java.io.ByteArrayOutputStream
import java.io.IOException
import java.io.InputStream
import java.io.OutputStream
import java.net.Socket
import java.util.concurrent.CountDownLatch
import java.util.concurrent.CompletableFuture
import java.util.concurrent.ScheduledExecutorService
import java.util.concurrent.TimeUnit

/**
 * Sayfanın WebSocket'i (vekilin kendi çerçeve okuyucusu) ile merkezin WebSocket'i (OkHttp) arasında iki yönlü, sınırlı
 * aktarım (Go `masatunel.Aktar` karşılığı): ileti en çok 1 MiB (aşan 1009), iki yönde 5 dk veri yoksa 1001, sayfaya 30 sn'de
 * bir ping (yanıtsızsa 1001; merkez tarafında OkHttp'nin pingInterval'i). Bir uç kapatırsa öbür uç aynı kodu ve nedeni alır.
 */
internal class WsKoprusu(
    private val soket: Socket,
    private val g: InputStream,
    private val c: OutputStream,
    private val ayar: VekilAyari,
    private val gunluk: (String) -> Unit,
    private val ad: String,
) {
    private val yazKilidi = Any()
    private val sayfaHazir = CountDownLatch(1)
    @Volatile private var ust: WebSocket? = null
    @Volatile private var bitti = false
    @Volatile private var sonVeri = System.nanoTime()
    @Volatile private var pingBekliyor = false
    @Volatile private var kapatan = ""
    @Volatile private var kapanisKodu = 0
    private var sayfadanIleti = 0L
    @Volatile private var merkezdenIleti = 0L

    /** Merkeze bağlanır; 101 (açıldı), merkezin HTTP durumu (401, 404, 429...) ya da 0 (yanıt yok) döner. */
    fun merkezeBaglan(istemci: OkHttpClient, adres: String, bilet: String, sureMs: Long): Int {
        val sonuc = CompletableFuture<Int>()
        val istek = Request.Builder().url(adres).header("X-Maestro-Bilet", bilet).build()
        val dinleyici = object : WebSocketListener() {
            override fun onOpen(webSocket: WebSocket, response: Response) {
                ust = webSocket
                sonuc.complete(101)
            }

            override fun onMessage(webSocket: WebSocket, text: String) {
                if (webSocket === ust) sayfayaYaz(WsCerceve.METIN, text.toByteArray(Charsets.UTF_8))
            }

            override fun onMessage(webSocket: WebSocket, bytes: ByteString) {
                if (webSocket === ust) sayfayaYaz(WsCerceve.IKILI, bytes.toByteArray())
            }

            override fun onClosing(webSocket: WebSocket, code: Int, reason: String) {
                if (webSocket === ust) merkezKapatti(code, reason)
                webSocket.close(if (TunelKurallari.gonderilebilir(code)) code else 1000, null)
            }

            override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) {
                if (!sonuc.complete(response?.code ?: 0) && webSocket === ust) {
                    sayfaHazir.await(30, TimeUnit.SECONDS)
                    kapat(1001, "merkez_koptu", "merkez")
                }
            }
        }
        val ws = istemci.newWebSocket(istek, dinleyici)
        val kod = try { sonuc.get(sureMs, TimeUnit.MILLISECONDS) } catch (e: Exception) { 0 }
        if (kod != 101) ws.cancel()
        return kod
    }

    private fun sayfayaYaz(opkod: Int, veri: ByteArray) {
        if (!sayfaHazir.await(30, TimeUnit.SECONDS) || bitti) return
        sonVeri = System.nanoTime()
        merkezdenIleti++
        try {
            synchronized(yazKilidi) { WsCerceve.yaz(c, opkod, veri) }
        } catch (e: IOException) {
            kapat(1001, "sayfa_koptu", "sayfa")
        }
    }

    /** Sayfa tarafını okur ve merkeze aktarır; bağlantı bitene dek döner. */
    fun aktar(zamanlayici: ScheduledExecutorService) {
        sayfaHazir.countDown()
        val bas = System.nanoTime()
        val nabiz = zamanlayici.scheduleAtFixedRate({ nabizDenetle() }, ayar.wsNabizMs, ayar.wsNabizMs, TimeUnit.MILLISECONDS)
        gunluk("WebSocket açıldı ($ad)")
        var parca: ByteArrayOutputStream? = null
        var parcaTur = 0
        try {
            while (!bitti) {
                val f = WsCerceve.oku(g, ayar.wsIletiSiniri.toLong())
                when (f.opkod) {
                    WsCerceve.PING -> synchronized(yazKilidi) { WsCerceve.yaz(c, WsCerceve.PONG, f.veri) }
                    WsCerceve.PONG -> pingBekliyor = false
                    WsCerceve.KAPAT -> {
                        val (kod, neden) = WsCerceve.kapanisCoz(f.veri)
                        sayfaKapatti(kod, neden)
                        return
                    }
                    WsCerceve.METIN, WsCerceve.IKILI -> {
                        if (parca != null) throw WsHatasi(1002, "bölünmüş ileti bitmeden yeni ileti")
                        if (f.fin) {
                            merkezeIlet(f.opkod, f.veri)
                        } else {
                            val p = ByteArrayOutputStream()
                            p.write(f.veri)
                            parca = p
                            parcaTur = f.opkod
                        }
                    }
                    WsCerceve.DEVAM -> {
                        val p = parca ?: throw WsHatasi(1002, "beklenmeyen devam çerçevesi")
                        p.write(f.veri)
                        if (p.size() > ayar.wsIletiSiniri) throw WsHatasi(1009, "ileti çok büyük")
                        if (f.fin) {
                            merkezeIlet(parcaTur, p.toByteArray())
                            parca = null
                        }
                    }
                }
            }
        } catch (e: WsHatasi) {
            kapat(e.kod, if (e.kod == 1009) "ileti_cok_buyuk" else "protokol", "sayfa")
        } catch (e: IOException) {
            kapat(1001, "sayfa_koptu", "sayfa")
        } finally {
            nabiz.cancel(false)
            kapat(1001, "", "")
            val sn = TimeUnit.NANOSECONDS.toSeconds(System.nanoTime() - bas)
            gunluk("WebSocket kapandı ($ad, kapatan ${kapatan.ifEmpty { "-" }}, kod $kapanisKodu, $sn sn, " +
                "ileti $sayfadanIleti/$merkezdenIleti)")
        }
    }

    private fun merkezeIlet(opkod: Int, veri: ByteArray) {
        sonVeri = System.nanoTime()
        sayfadanIleti++
        val u = ust ?: throw IOException("merkez bağlantısı yok")
        val gitti = if (opkod == WsCerceve.METIN) u.send(String(veri, Charsets.UTF_8)) else u.send(veri.toByteString())
        if (!gitti) kapat(1001, "merkez_koptu", "merkez")
    }

    private fun nabizDenetle() {
        if (bitti) return
        if (System.nanoTime() - sonVeri > TimeUnit.MILLISECONDS.toNanos(ayar.wsBostaMs)) { kapat(1001, "bosta", "bosta"); return }
        if (pingBekliyor) { kapat(1001, "nabiz", "nabiz"); return }
        pingBekliyor = true
        try { synchronized(yazKilidi) { WsCerceve.yaz(c, WsCerceve.PING, ByteArray(0)) } } catch (e: IOException) { kapat(1001, "sayfa_koptu", "sayfa") }
    }

    /** Sayfa kapattı: merkez aynı kodu alır, sayfaya kapanış yanıtı gider. */
    private fun sayfaKapatti(kod: Int, neden: String) {
        if (bitti) return
        bitti = true; kapatan = "sayfa"; kapanisKodu = kod
        ust?.close(if (TunelKurallari.gonderilebilir(kod)) kod else 1000, neden.take(60).ifEmpty { null })
        try {
            synchronized(yazKilidi) {
                WsCerceve.yaz(c, WsCerceve.KAPAT, if (TunelKurallari.gonderilebilir(kod)) WsCerceve.kapanisVerisi(kod, neden) else ByteArray(0))
            }
        } catch (e: IOException) {}
        try { soket.close() } catch (e: IOException) {}
    }

    /** Merkez kapattı: sayfa aynı kodu ve nedeni alır (gönderilemeyen kodda 1001). */
    private fun merkezKapatti(kod: Int, neden: String) {
        sayfaHazir.await(30, TimeUnit.SECONDS)            // sayfaya 101 yazılmadan kapanış çerçevesi gitmesin
        if (bitti) return
        bitti = true; kapatan = "merkez"; kapanisKodu = kod
        val k = if (TunelKurallari.gonderilebilir(kod)) kod else 1001
        try { synchronized(yazKilidi) { WsCerceve.yaz(c, WsCerceve.KAPAT, WsCerceve.kapanisVerisi(k, neden)) } } catch (e: IOException) {}
        try { soket.close() } catch (e: IOException) {}
    }

    /** İki ucu [kod] ve [neden] ile kapatır (bir kez). */
    fun kapat(kod: Int, neden: String, kim: String) {
        if (bitti) return
        bitti = true
        if (kim.isNotEmpty()) { kapatan = kim; kapanisKodu = kod }
        val k = if (TunelKurallari.gonderilebilir(kod)) kod else 1001
        try { ust?.close(k, neden.take(60).ifEmpty { null }) } catch (e: Exception) { ust?.cancel() }
        try { synchronized(yazKilidi) { WsCerceve.yaz(c, WsCerceve.KAPAT, WsCerceve.kapanisVerisi(k, neden)) } } catch (e: IOException) {}
        try { soket.close() } catch (e: IOException) {}
    }
}
