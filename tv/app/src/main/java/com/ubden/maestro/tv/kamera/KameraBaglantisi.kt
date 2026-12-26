package com.ubden.maestro.tv.kamera

import com.ubden.maestro.tv.vekil.Bilet
import com.ubden.maestro.tv.vekil.MerkezAdresi
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.Response
import okhttp3.WebSocket
import okhttp3.WebSocketListener
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit

/**
 * Panelle yerli kamera bağlantısı: `{merkez}/masa/ws?tv=1&kamera=1`, masa biletiyle doğrudan
 * merkeze (DinlemeBaglantisi gibi). YALNIZ merkezde bu televizyonun `el` (kamera) izni açıkken kurulur (izin üst sınırdır);
 * kapanınca bağlantı da kapanır. Panel bu bağlantıya yalnız `tv_kamera` isteklerini yollar; buradan yalnız `tv_kamera_durum` ve
 * `tv_nobet_olay` gider (panel başka ileti kabul etmez). Kareler bu bağlantıdan değil, panelin verdiği belirteçle HTTP POST'la
 * gider. Koparsa üstel beklemeyle yeniden kurulur.
 */
class KameraBaglantisi(
    http: OkHttpClient,
    private val biletAl: () -> Bilet,
    private val biletUnut: () -> Unit,
    private val acildi: () -> Unit,
    private val ileti: (Any) -> Unit,
    private val gunluk: (String) -> Unit,
) {
    private val ws0 = http.newBuilder().readTimeout(0, TimeUnit.MILLISECONDS).pingInterval(30, TimeUnit.SECONDS).build()
    private val zamanlayici = Executors.newSingleThreadScheduledExecutor { r -> Thread(r, "maestro-kamera-panel").apply { isDaemon = true } }
    @Volatile private var calisiyor = false
    @Volatile private var ws: WebSocket? = null
    @Volatile private var nesil = 0
    @Volatile private var deneme = 0
    @Volatile var bagli = false; private set

    private fun yaz(s: String) = try { gunluk("kamera bağlantısı: $s") } catch (e: Exception) {}

    fun baslat() {
        if (calisiyor) return
        calisiyor = true
        deneme = 0
        zamanlayici.execute { baglan() }
    }

    fun durdur() {
        if (!calisiyor) return
        calisiyor = false
        nesil++
        ws?.close(1000, "durdu")
        ws = null
        bagli = false
    }

    fun gonder(metin: String): Boolean {
        val w = ws ?: return false
        if (!bagli) return false
        return try { w.send(metin) } catch (e: Exception) { false }
    }

    private fun baglan() {
        if (!calisiyor) return
        val b = try { biletAl() } catch (e: Exception) { yenidenDene(); return }
        val adres = try { MerkezAdresi.hedef(b.merkez, "/ws", "tv=1&kamera=1") } catch (e: Exception) { yenidenDene(); return }
        val benim = ++nesil
        ws = ws0.newWebSocket(Request.Builder().url(adres).header("X-Maestro-Bilet", b.deger).build(), object : WebSocketListener() {
            override fun onOpen(webSocket: WebSocket, response: Response) {
                if (benim != nesil) { webSocket.close(1000, null); return }
                bagli = true; deneme = 0
                yaz("panele bağlandı")
                try { acildi() } catch (e: Exception) {}
            }
            override fun onMessage(webSocket: WebSocket, text: String) {
                if (benim != nesil || !text.contains("\"tv_kamera\"")) return
                val o = KameraIletileri.coz(text) ?: return
                try { ileti(o) } catch (e: Exception) { yaz("ileti işlenemedi: ${e.javaClass.simpleName}") }
            }
            override fun onClosing(webSocket: WebSocket, code: Int, reason: String) { webSocket.close(1000, null) }
            override fun onClosed(webSocket: WebSocket, code: Int, reason: String) { kop(benim, "kapandı ($code)") }
            override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) {
                if (response?.code == 401) biletUnut()
                kop(benim, response?.let { "HTTP ${it.code}" } ?: t.javaClass.simpleName)
            }
        })
    }

    private fun kop(n: Int, neden: String) {
        if (n != nesil) return
        val onceki = bagli
        bagli = false
        if (!calisiyor) return
        if (onceki) yaz("koptu ($neden)")
        yenidenDene()
    }

    private fun yenidenDene() {
        if (!calisiyor) return
        val n = deneme++
        val ms = minOf(30_000L, 1_000L shl minOf(n, 5))
        zamanlayici.schedule(Runnable { baglan() }, ms, TimeUnit.MILLISECONDS)
    }
}
