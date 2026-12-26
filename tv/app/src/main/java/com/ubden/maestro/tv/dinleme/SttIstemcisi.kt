package com.ubden.maestro.tv.dinleme

import com.ubden.maestro.tv.vekil.Bilet
import com.ubden.maestro.tv.vekil.BiletHatasi
import com.ubden.maestro.tv.vekil.MerkezAdresi
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import okhttp3.Response
import okhttp3.WebSocket
import okhttp3.WebSocketListener
import org.json.JSONObject
import java.util.ArrayDeque
import java.util.concurrent.TimeUnit

/** Belirteç alınamadı: [kod] panelin `hata`sı (etkin_degil, dinleme_izni…) ya da HTTP durumu. */
class BelirtecHatasi(val kod: String, mesaj: String) : Exception(mesaj)

/**
 * Konuşma tanıma için tek kullanımlık belirteç (panelin /api/stt-token ucu, masa tünelinden; bilet X-Maestro-Bilet). Panel
 * televizyona belirteci YALNIZ televizyon etkin uçken ve merkezde dinleme izni açıkken verir. Konsol gibi bir sonraki
 * belirteç önceden alınır; [ESKI_MS]'ten eskisi kullanılmaz.
 */
class BelirtecKaynagi(private val http: OkHttpClient, private val biletAl: () -> Bilet, private val biletUnut: () -> Unit) {
    private var hazir: String? = null
    private var hazirAn = 0L

    /** Bloklar (ağ). Hazır belirteç taze ise onu verir. */
    @Synchronized fun al(): String {
        val h = hazir
        hazir = null
        if (h != null && System.currentTimeMillis() - hazirAn < ESKI_MS) return h
        return iste(true)
    }

    /** Sıradakini şimdiden alır (hata yutulur). */
    @Synchronized fun hazirla() {
        if (hazir != null && System.currentTimeMillis() - hazirAn < ESKI_MS) return
        hazir = try { iste(true) } catch (e: Exception) { null }
        hazirAn = System.currentTimeMillis()
    }

    @Synchronized fun unut() { hazir = null }

    private fun iste(yeniden: Boolean): String {
        val b = try { biletAl() } catch (e: BiletHatasi) { throw BelirtecHatasi("bilet_" + e.kod, e.message ?: "bilet yok") }
        val adres = MerkezAdresi.hedef(b.merkez, "/api/stt-token", "")
        val istek = Request.Builder().url(adres).header("X-Maestro-Bilet", b.deger)
            .post(ByteArray(0).toRequestBody("application/json".toMediaType())).build()
        http.newCall(istek).execute().use { r ->
            val govde = r.body?.string() ?: ""
            if (r.code == 401 && yeniden) { biletUnut(); return iste(false) }
            val j = try { JSONObject(govde) } catch (e: Exception) { JSONObject() }
            if (r.isSuccessful) {
                val t = j.optString("token")
                if (t.isNotEmpty()) return t
                throw BelirtecHatasi("bos", "panel boş belirteç verdi")
            }
            throw BelirtecHatasi(j.optString("hata").ifEmpty { "http_${r.code}" }.take(40), "belirteç alınamadı (HTTP ${r.code})")
        }
    }

    companion object {
        const val ESKI_MS = 12 * 60_000L
    }
}

/**
 * ElevenLabs gerçek zamanlı konuşma tanıma bağlantısı (konsol.js sttAc/sttYolla ile aynı). Bağlantı kurulurken gelen
 * parçalar kuyrukta bekler (en çok [KUYRUK_EN_COK]). Geri çağrılar OkHttp'nin iş parçacığından gelir.
 */
class SttIstemcisi(http: OkHttpClient, private val olay: (SttIstemcisi, SttIleti.Olay) -> Unit,
                   private val kapandi: (SttIstemcisi, String) -> Unit) {
    private val ws0 = http.newBuilder().readTimeout(0, TimeUnit.MILLISECONDS).pingInterval(20, TimeUnit.SECONDS).build()
    private val kuyruk = ArrayDeque<String>()
    @Volatile private var ws: WebSocket? = null
    @Volatile var acik = false; private set
    @Volatile var bitti = false; private set
    @Volatile var acilisMs = -1L; private set
    private var t0 = 0L

    fun ac(belirtec: String) {
        t0 = System.nanoTime()
        ws = ws0.newWebSocket(Request.Builder().url(SttIleti.adres(belirtec)).build(), object : WebSocketListener() {
            override fun onOpen(webSocket: WebSocket, response: Response) {
                synchronized(kuyruk) {
                    acik = true
                    acilisMs = (System.nanoTime() - t0) / 1_000_000
                    while (kuyruk.isNotEmpty()) webSocket.send(kuyruk.pollFirst()!!)
                    Unit
                }
            }
            override fun onMessage(webSocket: WebSocket, text: String) { olay(this@SttIstemcisi, SttIleti.coz(text)) }
            override fun onClosing(webSocket: WebSocket, code: Int, reason: String) { webSocket.close(1000, null) }
            override fun onClosed(webSocket: WebSocket, code: Int, reason: String) { son("kapandı ($code)") }
            override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) {
                son(response?.let { "HTTP ${it.code}" } ?: t.javaClass.simpleName)
            }
        })
    }

    private fun son(neden: String) {
        if (bitti) return
        bitti = true; acik = false
        synchronized(kuyruk) { kuyruk.clear() }
        kapandi(this, neden)
    }

    fun gonder(pcm: ShortArray, n: Int, kesinle: Boolean = false) {
        if (bitti) return
        val m = SttIleti.parca(pcm, n, kesinle)
        synchronized(kuyruk) {
            if (acik) { ws?.send(m) } else if (kuyruk.size < KUYRUK_EN_COK) { kuyruk.addLast(m) }
            Unit
        }
    }

    fun kapat() {
        if (bitti) return
        bitti = true; acik = false
        synchronized(kuyruk) { kuyruk.clear() }
        try { ws?.close(1000, "bitti") } catch (e: Exception) {}
        ws = null
    }

    companion object {
        const val KUYRUK_EN_COK = 700
    }
}
