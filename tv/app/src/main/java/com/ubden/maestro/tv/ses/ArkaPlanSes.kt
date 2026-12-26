package com.ubden.maestro.tv.ses

import android.media.AudioAttributes
import android.media.MediaDataSource
import android.media.MediaPlayer
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import com.ubden.maestro.tv.vekil.Bilet
import com.ubden.maestro.tv.vekil.MerkezAdresi
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.Response
import okhttp3.WebSocket
import okhttp3.WebSocketListener
import okio.ByteString
import org.json.JSONObject
import java.util.ArrayDeque
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit

/**
 * Panelin ses akışı (saf; birim sınaması var): "ses" başlığından sonraki ilk ikili ileti çalınacak MP3'tür (konsol.js ile
 * aynı sözleşme). Başlıksız ikili ileti ya da başlıktan sonra gelen metin iletisi bekleyen sesi düşürür.
 *
 * Durdurma: panel başka bir cihazda "dur" denince (mikrofon kapısının durdurma sözü, sayfanın "kes"i)
 * çalan uçlara `masa_ses_kes` yollar. Bu ileti [Olay.KES] döner (çalan durur, kuyruk boşalır) ve kesilen turun sonradan gelen
 * parçaları (sıra > 0) da çalınmaz. Panel turun parçalarını 0'dan sayar; yeni tur ilk parçasıyla (sıra 0) ya da turun
 * başladığını söyleyen olayla (kullanici, kendiliginden, sifirlandi) başlar ve kesiği kaldırır. Panelin tek seferlik
 * sözleri (sıra -1: karşılama, "televizyona geçtim", kart okuma) kesikten etkilenmez.
 */
class SesAkisi {
    enum class Olay { YOK, SES, KES }

    private var bekliyor = false
    private var kesik = false

    /** Metin iletisi: "ses" başlığı (çalınacak) [Olay.SES], durdurma [Olay.KES], gerisi [Olay.YOK]. */
    fun metin(json: String): Olay {
        val o = try { JSONObject(json) } catch (e: Exception) { null }
        bekliyor = false
        when (o?.optString("t") ?: "") {
            "ses" -> {
                val sira = if (o!!.has("sira")) o.optInt("sira", -1) else -1
                if (kesik && sira > 0) return Olay.YOK              // kesilen turun devamı
                if (sira == 0) kesik = false
                bekliyor = true
                return Olay.SES
            }
            "masa_ses_kes" -> { kesik = true; return Olay.KES }
            "kullanici", "kendiliginden", "sifirlandi" -> kesik = false
        }
        return Olay.YOK
    }

    /** İkili ileti; bekleyen ses başlığı varsa çalınacak veri, yoksa null. */
    fun ikili(veri: ByteArray): ByteArray? {
        if (!bekliyor) return null
        bekliyor = false
        return veri
    }

    companion object {
        /** Panele çalma başı/sonu: TV sayfasının `masa_tts` iletisiyle aynı biçim (`an`: bu cihazın tekdüze saati, ms). */
        fun ttsIletisi(olay: String, an: Long): String = JSONObject().put("t", "masa_tts").put("olay", olay).put("an", an).toString()
    }
}

/**
 * Çalma kuyruğu (saf; birim sınaması var; tek iş parçacığından çağrılır). Parçalar sırayla çalar; bir zincirin başı ve sonu
 * panele bildirilir ("basladi" / "bitti": mikrofon kapısı, öbür cihazların mikrofonu bu aralıkta duyulanı Maestro'nun kendi
 * sesi sayar) ve zincir boyunca ses odağı tutulur (diğer uygulama kısılır). [kes] çalanı durdurur, kuyruğu boşaltır, zincir
 * sürüyorduysa "bitti" bildirir ve odağı bırakır. Her parçanın numarası vardır: kesilmiş ya da eskimiş oynatıcının geç gelen
 * geri çağrısı ([parcaBasladi], [parcaBitti]) yok sayılır.
 */
class CalmaKuyrugu(
    private val baslat: (ByteArray, Int) -> Unit,   // parçayı çalmaya hazırlar; başlayınca parcaBasladi, bitince ya da hatada parcaBitti
    private val durdur: () -> Unit,                  // çalan oynatıcıyı durdurur ve bırakır
    private val bildir: (String) -> Unit,            // "basladi" | "bitti" (panele masa_tts)
    private val odak: (Boolean) -> Unit,             // ses odağı al / bırak
) {
    private val kuyruk = ArrayDeque<ByteArray>()
    private var no = 0
    var calan = false; private set                   // bir parça çalıyor ya da hazırlanıyor
    var zincir = false; private set                  // "basladi" bildirildi, "bitti" henüz bildirilmedi
    val bekleyen: Int get() = kuyruk.size

    fun ekle(v: ByteArray) {
        kuyruk.addLast(v)
        if (!calan) sonraki()
    }

    fun parcaBasladi(n: Int) {
        if (n != no || !calan || zincir) return
        zincir = true
        bildir("basladi")
    }

    fun parcaBitti(n: Int) {
        if (n != no || !calan) return
        calan = false
        sonraki()
    }

    /** Durdurma (masa_ses_kes, sayfa göründü): atılan parça sayısı (çalan dahil). */
    fun kes(): Int {
        val atilan = kuyruk.size + if (calan) 1 else 0
        kuyruk.clear()
        no++
        if (calan) { calan = false; durdur() }
        bitir()
        return atilan
    }

    private fun sonraki() {
        val v = kuyruk.pollFirst() ?: return bitir()
        calan = true
        odak(true)
        baslat(v, ++no)
    }

    private fun bitir() {
        if (zincir) { zincir = false; bildir("bitti") }
        odak(false)
    }
}

/**
 * Arka planda ses: panelde ses açıkken yanıt, uygulama arka plandayken de televizyondan çıkar.
 *
 * WebView arka planda (Activity durmuşken) yok edilir; arka planda sesi WebView değil bu yerli istemci çalar: Maestro
 * sayfası görünmüyorken uygulama süreci panele tünelden ikinci bir masa bağlantısı açar (`/ws?tv=1`, merkeze doğrudan,
 * X-Maestro-Bilet ile; Linux yerel masa istemcisiyle aynı yol), "ses" + MP3 çiftlerini alır ve Android'in kendi
 * MediaPlayer'ıyla (ek kitaplık yok) çalar; çalarken ses odağı alınır (diğer uygulama kısılır). Sayfa görünürken bu
 * istemci kapalıdır (aynı sesi iki kez çalmasın). Panel sesi yalnız ses ucu televizyonken yollar; ekran kapalıyken gelen
 * ses çalınmaz (televizyon beklemede). Panel bu bağlantıyı da televizyon sayar (yalnız gösterir).
 *
 * `masa_ses_kes` tanınır (başka cihazda "dur": çalan durur, kuyruk boşalır, o turun geç gelen parçaları
 * çalınmaz; [SesAkisi]); çalma başı/sonu sayfa gibi `masa_tts` ile panele bildirilir (mikrofon kapısı tahmine değil gerçek
 * çalmaya bakar); kesilince ses odağı bırakılır ([CalmaKuyrugu]). Panele gönderilen tek ileti budur.
 */
class ArkaPlanSes(
    private val http: OkHttpClient,
    private val biletAl: () -> Bilet,
    private val biletUnut: () -> Unit,
    private val sesOdagi: SesOdagi,
    private val ekranAcik: () -> Boolean,
    private val gunluk: (String) -> Unit,
    private val calmaBildir: (Boolean) -> Unit = {},   // "Maestro konuşuyor" (televizyonun yerel kapısı)
) {
    private val ws0 = http.newBuilder().readTimeout(0, TimeUnit.MILLISECONDS).pingInterval(30, TimeUnit.SECONDS).build()
    private val zamanlayici = Executors.newSingleThreadScheduledExecutor { r -> Thread(r, "maestro-arka-ses").apply { isDaemon = true } }
    private val ana = Handler(Looper.getMainLooper())
    private var oynatici: MediaPlayer? = null                // yalnız ana iş parçacığında
    private val calma = CalmaKuyrugu(                        // yalnız ana iş parçacığında
        baslat = { v, n -> oynat(v, n) },
        durdur = { birak() },
        bildir = { olay -> panele(olay); try { calmaBildir(olay == "basladi") } catch (e: Exception) {} },
        odak = { al -> if (al) sesOdagi.al() else sesOdagi.birak() },
    )
    @Volatile private var calisiyor = false
    @Volatile private var ws: WebSocket? = null
    @Volatile private var nesil = 0                          // etkin bağlantının sırası (eski bağlantının geri çağrıları yok sayılır)
    @Volatile private var deneme = 0
    @Volatile var bagli = false; private set

    private fun yaz(s: String) = try { gunluk("arka plan sesi: $s") } catch (e: Exception) {}

    /** Sayfa görünmüyor: bağlan (zaten çalışıyorsa bir şey yapmaz). */
    fun baslat() {
        if (calisiyor) return
        calisiyor = true
        deneme = 0
        zamanlayici.execute { baglan() }
    }

    /** Sayfa göründü (ya da kimlik yok): bağlantıyı kapat, kuyruğu boşalt. */
    fun durdur() {
        if (!calisiyor) return
        calisiyor = false
        nesil++
        // Etkinlik yaşam döngüsünden (ana iş parçacığı) çağrılır: çalan durur ve "bitti" bağlantı kapanmadan gider.
        if (Looper.myLooper() == Looper.getMainLooper()) calma.kes() else ana.post { calma.kes() }
        ws?.close(1000, "on_plan")
        ws = null
        bagli = false
    }

    private fun baglan() {
        if (!calisiyor) return
        val b = try { biletAl() } catch (e: Exception) {
            yaz("bilet yok (${e.message}); yeniden denenecek"); yenidenDene(); return
        }
        val adres = try { MerkezAdresi.hedef(b.merkez, "/ws", "tv=1") } catch (e: Exception) { yenidenDene(); return }
        val akis = SesAkisi()
        val istek = Request.Builder().url(adres).header("X-Maestro-Bilet", b.deger).build()
        val benim = ++nesil
        ws = ws0.newWebSocket(istek, object : WebSocketListener() {
            override fun onOpen(webSocket: WebSocket, response: Response) {
                if (benim != nesil) { webSocket.close(1000, null); return }
                bagli = true; deneme = 0
                yaz("panele bağlandı (sayfa görünmüyor; ses ucu televizyonken ses buradan çalar)")
            }

            override fun onMessage(webSocket: WebSocket, text: String) {
                if (akis.metin(text) != SesAkisi.Olay.KES || benim != nesil) return
                ana.post {
                    if (benim != nesil) return@post
                    val n = calma.kes()
                    if (n > 0) yaz("durduruldu (masa_ses_kes): $n parça atıldı")
                }
            }

            override fun onMessage(webSocket: WebSocket, bytes: ByteString) {
                val mp3 = akis.ikili(bytes.toByteArray()) ?: return
                if (benim != nesil || !ekranAcik()) return
                ana.post { if (benim == nesil) calma.ekle(mp3) }
            }

            override fun onClosing(webSocket: WebSocket, code: Int, reason: String) { webSocket.close(1000, null) }

            override fun onClosed(webSocket: WebSocket, code: Int, reason: String) { koptu(benim, "kapandı ($code)") }

            override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) {
                if (response?.code == 401) biletUnut()
                koptu(benim, response?.let { "HTTP ${it.code}" } ?: t.javaClass.simpleName)
            }
        })
    }

    /** Yerel durdurma (televizyonun kendi mikrofonundan "dur"): çalan durur, kuyruk boşalır. */
    fun kes() {
        ana.post {
            val n = calma.kes()
            if (n > 0) yaz("durduruldu (yerel durdurma sözü): $n parça atıldı")
        }
    }

    private fun koptu(n: Int, neden: String) {
        if (n != nesil) return
        bagli = false
        if (!calisiyor) return
        yaz("bağlantı yok ($neden)")
        yenidenDene()
    }

    private fun yenidenDene() {
        if (!calisiyor) return
        val n = deneme++
        val ms = minOf(30_000L, 1_000L shl minOf(n, 5))
        zamanlayici.schedule(Runnable { baglan() }, ms, TimeUnit.MILLISECONDS)
    }

    // ---------- çalma (ana iş parçacığı) ----------
    private fun panele(olay: String) {
        val w = ws ?: return
        try { w.send(SesAkisi.ttsIletisi(olay, SystemClock.elapsedRealtime())) } catch (e: Exception) {}
    }

    private fun oynat(v: ByteArray, n: Int) {
        val p = MediaPlayer()
        oynatici = p
        try {
            p.setAudioAttributes(AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_ASSISTANT)
                .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH).build())
            p.setDataSource(BellekKaynagi(v))
            p.setOnPreparedListener { if (oynatici === it) { calma.parcaBasladi(n); it.start() } }
            p.setOnCompletionListener { it.release(); if (oynatici === it) { oynatici = null; calma.parcaBitti(n) } }
            p.setOnErrorListener { mp, ne, ek ->
                yaz("çalınamadı ($ne/$ek)"); mp.release()
                if (oynatici === mp) { oynatici = null; calma.parcaBitti(n) }
                true
            }
            p.prepareAsync()
        } catch (e: Exception) {
            yaz("çalınamadı (${e.javaClass.simpleName})")
            p.release()
            if (oynatici === p) oynatici = null
            ana.post { calma.parcaBitti(n) }
        }
    }

    private fun birak() {
        oynatici?.let { try { it.stop() } catch (e: Exception) {}; it.release() }
        oynatici = null
    }

    private class BellekKaynagi(private val v: ByteArray) : MediaDataSource() {
        override fun readAt(position: Long, buffer: ByteArray, offset: Int, size: Int): Int {
            if (position >= v.size) return -1
            val n = minOf(size.toLong(), v.size - position).toInt()
            System.arraycopy(v, position.toInt(), buffer, offset, n)
            return n
        }

        override fun getSize(): Long = v.size.toLong()
        override fun close() {}
    }
}
