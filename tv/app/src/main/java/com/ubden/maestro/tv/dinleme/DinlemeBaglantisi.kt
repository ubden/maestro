package com.ubden.maestro.tv.dinleme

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
 * Panelle yerli dinleme bağlantısı: `{merkez}/masa/ws?tv=1&dinleme=1`, masa biletiyle doğrudan
 * merkeze (ArkaPlanSes gibi). Panel bu bağlantıyı "televizyonun dinlemesi" sayar: ses, gösterim ve ekran blokları buraya
 * gelmez; buradan yalnız `uc`, `kullanici` (yalnız televizyon etkin uçken kabul edilir) ve `kes` gider. Etkin uç değişimini
 * (`masa_etkin_uc`) uygulama buradan öğrenir. Uygulamanın kimliği oldukça açık tutulur, koparsa üstel beklemeyle yeniden kurulur.
 */
class DinlemeBaglantisi(
    http: OkHttpClient,
    private val biletAl: () -> Bilet,
    private val biletUnut: () -> Unit,
    private val acildi: () -> Unit,
    private val olay: (PanelIleti.Olay) -> Unit,
    private val koptu: (String) -> Unit,
    private val gunluk: (String) -> Unit,
) {
    private val ws0 = http.newBuilder().readTimeout(0, TimeUnit.MILLISECONDS).pingInterval(30, TimeUnit.SECONDS).build()
    private val zamanlayici = Executors.newSingleThreadScheduledExecutor { r -> Thread(r, "maestro-dinleme-panel").apply { isDaemon = true } }
    @Volatile private var calisiyor = false
    @Volatile private var ws: WebSocket? = null
    @Volatile private var nesil = 0
    @Volatile private var deneme = 0
    @Volatile var bagli = false; private set

    private fun yaz(s: String) = try { gunluk("dinleme bağlantısı: $s") } catch (e: Exception) {}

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

    fun gonder(ileti: String): Boolean {
        val w = ws ?: return false
        if (!bagli) return false
        return try { w.send(ileti) } catch (e: Exception) { false }
    }

    private fun baglan() {
        if (!calisiyor) return
        val b = try { biletAl() } catch (e: Exception) { yenidenDene(); return }
        val adres = try { MerkezAdresi.hedef(b.merkez, "/ws", "tv=1&dinleme=1") } catch (e: Exception) { yenidenDene(); return }
        val benim = ++nesil
        ws = ws0.newWebSocket(Request.Builder().url(adres).header("X-Maestro-Bilet", b.deger).build(), object : WebSocketListener() {
            override fun onOpen(webSocket: WebSocket, response: Response) {
                if (benim != nesil) { webSocket.close(1000, null); return }
                bagli = true; deneme = 0
                yaz("panele bağlandı")
                try { acildi() } catch (e: Exception) {}
            }
            override fun onMessage(webSocket: WebSocket, text: String) {
                if (benim != nesil) return
                val o = PanelIleti.coz(text)
                if (o !is PanelIleti.Olay.Diger) try { olay(o) } catch (e: Exception) { yaz("olay işlenemedi: ${e.javaClass.simpleName}") }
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
        if (onceki) { yaz("koptu ($neden)"); try { koptu(neden) } catch (e: Exception) {} }
        yenidenDene()
    }

    private fun yenidenDene() {
        if (!calisiyor) return
        val n = deneme++
        val ms = minOf(30_000L, 1_000L shl minOf(n, 5))
        zamanlayici.schedule(Runnable { baglan() }, ms, TimeUnit.MILLISECONDS)
    }
}
