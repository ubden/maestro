package com.ubden.maestro.tv.vekil

import okhttp3.MediaType.Companion.toMediaTypeOrNull
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import okhttp3.Response
import java.io.BufferedInputStream
import java.io.BufferedOutputStream
import java.io.Closeable
import java.io.IOException
import java.io.InputStream
import java.io.OutputStream
import java.net.InetAddress
import java.net.ServerSocket
import java.net.Socket
import java.security.MessageDigest
import java.security.SecureRandom
import java.util.Base64
import java.util.concurrent.Executors
import java.util.concurrent.ScheduledFuture
import java.util.concurrent.Semaphore
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicInteger
import java.util.concurrent.atomic.AtomicLong

/** Vekilin sınırları (Go masavekil varsayılanlarıyla aynı). */
class VekilAyari(
    val yenilemePayiMs: Long = 2 * 60_000L,
    val enCokWs: Int = 4,
    val govdeSiniri: Int = 1 shl 20,
    val yanitSiniri: Long = 64L shl 20,
    val istekSuresiMs: Long = 5 * 60_000L,
    val wsIletiSiniri: Int = 1 shl 20,
    val wsBostaMs: Long = 5 * 60_000L,
    val wsNabizMs: Long = 30_000L,
    val enCokBaglanti: Int = 24,
    val baslikSuresiMs: Int = 10_000,
    val merkezBaglanmaMs: Long = 20_000L,
)

/** Vekilin sağlık özeti (gizli değer yok). */
data class VekilDurumu(
    val calisiyor: Boolean, val koken: String, val biletVar: Boolean, val biletKalanSn: Long, val ws: Int,
    val istek: Long, val reddedilen: Long, val yenileme: Long, val sonHata: String, val biletHata: String,
)

/**
 * Masa tüneli yerel vekili (Go `ajan/masavekil`'in Kotlin karşılığı; kurallar `ajan/MASA-TASARIM.md` "Masa tüneli").
 *
 *     WebView --http/ws--> vekil (127.0.0.1:rastgele/önek) --https/wss + X-Maestro-Bilet--> merkez /pwa/ajan/masa/... --> panel
 *
 * Güvenlik:
 *  - Yalnız 127.0.0.1'de, rastgele portta dinler; geri döngü dışından gelen bağlantı reddedilir.
 *  - Her açılışta 192 bit rastgele yol öneki; sayfa http://127.0.0.1:<port>/<önek>/ altından açılır. Öneksiz HER istek
 *    404'tür (Windows vekilindeki çerezli mutlak yol istisnası yok: TV sayfası yalnız göreli adres kullanır).
 *  - Host tam "127.0.0.1:<port>" (DNS yeniden bağlama), Origin varsa kendi kökeni, Sec-Fetch-Site varsa same-origin ya da
 *    none olmalı; mutlak biçimli hedef 400; yol ve sorgu tünel kuralından (TunelKurallari) geçmeli.
 *  - Sayfadan merkeze yalnız izinli başlıklar gider (çerez, Authorization, Origin, Referer, X-Maestro-* gitmez); merkezin
 *    Set-Cookie ve Location'ı sayfaya gelmez; her yanıta içerik politikası ve Referrer-Policy: no-referrer eklenir.
 *  - Bilet yalnız X-Maestro-Bilet başlığıyla merkeze gider; günlüğe, adrese ve sayfaya yazılmaz. Bitmeden yenilenir;
 *    merkez 401 derse bilet atılır, tekrarlanabilir istekler (GET, HEAD, OPTIONS, WebSocket) taze biletle bir kez denenir.
 *  - Merkeze yalnız HTTPS (sistem kökleri, TLS 1.2+); düz HTTP yalnız merkez geri döngüdeyse (sınama).
 *  - Gövde bütünlüğü: merkezden gelen HTML/JavaScript gövdesinin özeti (X-Maestro-Govde-Ozeti) denetlenir; yolda
 *    değişmişse sayfaya 502.
 */
class Vekil(
    private val kaynak: BiletKaynagi,
    istemci: OkHttpClient,
    private val gunluk: (String) -> Unit = {},
    private val yerel: YerelKaynak? = null,
    private val ayar: VekilAyari = VekilAyari(),
    /** Merkez bir bileti 401 ile reddedince (bilet önbelleği atsın). */
    private val biletDustu: ((String) -> Unit)? = null,
) : Closeable {
    private val rastgele = SecureRandom()
    private val sunucu = ServerSocket(0, 64, InetAddress.getByName("127.0.0.1"))
    val port: Int = sunucu.localPort
    private val host = "127.0.0.1:$port"
    val koken = "http://$host"
    private val onek = rastgeleMetin(24)
    private val http: OkHttpClient = istemci.newBuilder()
        .followRedirects(false).followSslRedirects(false)
        .callTimeout(ayar.istekSuresiMs, TimeUnit.MILLISECONDS)
        .readTimeout(30, TimeUnit.SECONDS)
        .build()
    private val wsIstemci: OkHttpClient = istemci.newBuilder()
        .followRedirects(false).followSslRedirects(false)
        .readTimeout(0, TimeUnit.MILLISECONDS)
        .pingInterval(ayar.wsNabizMs, TimeUnit.MILLISECONDS)
        .build()
    private val havuz = Executors.newCachedThreadPool { r -> Thread(r, "maestro-vekil").apply { isDaemon = true } }
    private val zamanlayici = Executors.newSingleThreadScheduledExecutor { r -> Thread(r, "maestro-vekil-zaman").apply { isDaemon = true } }
    private val baglantiYeri = Semaphore(ayar.enCokBaglanti)
    internal val acikWs = AtomicInteger(0)
    private val istekSayisi = AtomicLong()
    private val reddedilen = AtomicLong()
    private val yenilemeSayisi = AtomicLong()
    private val wsler = java.util.Collections.newSetFromMap(java.util.concurrent.ConcurrentHashMap<WsKoprusu, Boolean>())

    @Volatile private var kapandi = false
    private val biletKilidi = Object()
    @Volatile private var etkin: Pair<Bilet, Long>? = null       // bilet + bitiş (System.nanoTime)
    @Volatile private var sonHata = ""
    @Volatile private var sonBiletHata = ""
    @Volatile private var sonHataAni = 0L
    private var yenilemeIsi: ScheduledFuture<*>? = null

    /** İçerik politikası: alt kaynaklar yalnız bu kökene; WebSocket yalnız bu porta. */
    val icerikPolitikasi = "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; " +
        "font-src 'self' data:; media-src 'self' blob: data:; connect-src 'self' ws://$host; worker-src 'self' blob:; " +
        "frame-src 'none'; object-src 'none'; base-uri 'self'; form-action 'none'"

    init {
        Thread({ kabulDongusu() }, "maestro-vekil-kabul").apply { isDaemon = true }.start()
    }

    /** Sayfanın taban adresi: http://127.0.0.1:<port>/<önek>/ (gizli önek içerir; günlüğe yazılmaz). */
    fun adres(): String = "$koken/$onek/"

    fun durum(): VekilDurumu {
        val e = etkin
        val kalan = if (e != null) TimeUnit.NANOSECONDS.toSeconds(e.second - System.nanoTime()).coerceAtLeast(0) else 0
        return VekilDurumu(!kapandi, koken, e != null && kalan > 0, kalan, acikWs.get(), istekSayisi.get(), reddedilen.get(),
            yenilemeSayisi.get(), sonHata, sonBiletHata)
    }

    override fun close() {
        if (kapandi) return
        kapandi = true
        try { sunucu.close() } catch (e: IOException) {}
        for (k in wsler.toList()) k.kapat(1001, "vekil_kapaniyor", "vekil")
        zamanlayici.shutdownNow()
        havuz.shutdownNow()
    }

    private fun rastgeleMetin(n: Int): String {
        val b = ByteArray(n); rastgele.nextBytes(b)
        return Base64.getUrlEncoder().withoutPadding().encodeToString(b)
    }

    private fun yaz(s: String) = try { gunluk("masa vekili: $s") } catch (e: Exception) {}

    private fun gunlukYolu(yol: String): String {
        val y = onekAyir(yol)?.let { "/<önek>$it" } ?: yol
        return if (y.length > 120) y.take(120) + "..." else y
    }

    private fun kabulDongusu() {
        while (!kapandi) {
            val s = try { sunucu.accept() } catch (e: IOException) { if (kapandi) return else continue }
            if (!baglantiYeri.tryAcquire()) { try { s.close() } catch (e: IOException) {}; continue }
            try {
                havuz.execute {
                    try { baglantiIsle(s) } catch (e: Exception) {} finally {
                        baglantiYeri.release()
                        try { s.close() } catch (e: IOException) {}
                    }
                }
            } catch (e: Exception) { baglantiYeri.release(); try { s.close() } catch (e: IOException) {} }
        }
    }

    /** "/<önek>/..." ise önekten sonrasını ("/" ile) döndürür; önek sabit zamanlı karşılaştırılır. */
    internal fun onekAyir(yol: String): String? {
        if (yol.length < 2 || yol[0] != '/') return null
        val i = yol.indexOf('/', 1)
        if (i < 0) return null
        val ilk = yol.substring(1, i)
        if (!MessageDigest.isEqual(ilk.toByteArray(), onek.toByteArray())) return null
        return yol.substring(i)
    }

    // ------------------------------------------------------------------------------------------------ bağlantı
    private fun baglantiIsle(s: Socket) {
        s.soTimeout = ayar.baslikSuresiMs
        s.tcpNoDelay = true
        val giris = BufferedInputStream(s.getInputStream())
        val cikis = BufferedOutputStream(s.getOutputStream())
        if (!s.inetAddress.isLoopbackAddress) { reddet(cikis, 403); return }
        val ist = try { HttpOkuyucu.oku(giris) ?: return } catch (e: HttpHatasi) { reddet(cikis, 400); return }
        if (ist.basliklar.sayi("Host") != 1 || ist.basliklar.al("Host") != host) { reddet(cikis, 403); return }
        val koken0 = ist.basliklar.al("Origin")
        if (koken0 != null && koken0 != koken) { reddet(cikis, 403); return }
        val site = ist.basliklar.al("Sec-Fetch-Site")
        if (site != null && site != "same-origin" && site != "none") { reddet(cikis, 403); return }
        val (yolHam, sorgu) = TunelKurallari.hedefBol(ist.hedef) ?: run { reddet(cikis, 400); return }
        val kalan = onekAyir(yolHam)
        if (kalan == null) {
            if (yolHam.startsWith("/cdn-cgi/")) yaz("sayfa /cdn-cgi/ istedi: merkezden gelen sayfa yolda değiştirilmiş olabilir")
            reddet(cikis, 404); return
        }
        if (!TunelKurallari.yolGecerli(kalan) || !TunelKurallari.sorguGecerli(sorgu)) {
            yaz("sayfanın isteği reddedildi: 404 (${ist.yontem} ${gunlukYolu(yolHam)}: yol ya da sorgu kurala uymuyor)")
            reddet(cikis, 404); return
        }
        if (kalan.startsWith("/_tv/")) { yerelIsle(s, giris, cikis, ist, kalan.removePrefix("/_tv/")); return }
        s.soTimeout = 0
        if (ist.webSocketMi) wsAktar(s, giris, cikis, ist, kalan, sorgu) else httpAktar(giris, cikis, ist, kalan, sorgu)
    }

    private fun durumMetni(d: Int) = when (d) {
        101 -> "Switching Protocols"; 200 -> "OK"; 204 -> "No Content"; 206 -> "Partial Content"; 304 -> "Not Modified"
        400 -> "Bad Request"; 401 -> "Unauthorized"; 403 -> "Forbidden"; 404 -> "Not Found"; 405 -> "Method Not Allowed"
        411 -> "Length Required"; 413 -> "Payload Too Large"; 429 -> "Too Many Requests"; 502 -> "Bad Gateway"
        503 -> "Service Unavailable"; 504 -> "Gateway Timeout"; else -> "Durum"
    }

    private fun basYaz(c: OutputStream, durum: Int, basliklar: List<Pair<String, String>>) {
        val sb = StringBuilder("HTTP/1.1 ").append(durum).append(' ').append(durumMetni(durum)).append("\r\n")
        for ((a, d) in basliklar) sb.append(a).append(": ").append(d).append("\r\n")
        sb.append("\r\n")
        c.write(sb.toString().toByteArray(Charsets.ISO_8859_1))
    }

    /** [yol] verilirse yolun politikası (TV ikinci aşama: Grafana panoları, IcerikPolitikasi). */
    private fun ortakBasliklar(yol: String? = null) = listOf(
        "Referrer-Policy" to "no-referrer", "Content-Security-Policy" to IcerikPolitikasi.sec(yol, icerikPolitikasi), "Connection" to "close",
    )

    /** İsteği merkeze göndermeden kısa gövdeyle yanıtlar. [json] verilirse gövde odur (sayfa nedeni okuyabilsin). */
    private fun reddet(c: OutputStream, durum: Int, json: String? = null) {
        reddedilen.incrementAndGet()
        val govde = (json ?: "${durumMetni(durum)}\n").toByteArray(Charsets.UTF_8)
        try {
            basYaz(c, durum, listOf(
                "Content-Type" to if (json != null) "application/json; charset=utf-8" else "text/plain; charset=utf-8",
                "Cache-Control" to "no-store", "X-Content-Type-Options" to "nosniff", "Content-Length" to govde.size.toString(),
            ) + ortakBasliklar())
            c.write(govde); c.flush()
        } catch (e: IOException) {}
    }

    private fun biletYok(c: OutputStream, e: Exception) {
        val kod = (e as? BiletHatasi)?.kod ?: "cevrimdisi"
        reddet(c, 503, """{"hata":"bilet_yok","neden":"${kod.filter { it.isLetterOrDigit() || it == '_' }}"}""")
    }

    // ------------------------------------------------------------------------------------------------ yerel (/_tv/)
    private fun yerelIsle(s: Socket, g: InputStream, c: OutputStream, ist: HttpIstegi, ad: String) {
        if (ad == "yanki" && ist.webSocketMi) { s.soTimeout = 0; yankiWs(g, c, ist); return }
        if (ist.yontem != "GET" && ist.yontem != "HEAD") { reddet(c, 405); return }
        val (veri, tur) = yerel?.oku(ad) ?: run { reddet(c, 404); return }
        basYaz(c, 200, listOf("Content-Type" to tur, "Cache-Control" to "no-store", "X-Content-Type-Options" to "nosniff",
            "Content-Length" to veri.size.toString()) + ortakBasliklar())
        if (ist.yontem == "GET") c.write(veri)
        c.flush()
    }

    /** Tanı için yerel yankı WebSocket'i: merkeze gitmez, gelen iletiyi aynen döndürür (en çok 64 KiB). */
    private fun yankiWs(g: InputStream, c: OutputStream, ist: HttpIstegi) {
        if (!wsElSikismaGecerli(ist)) { reddet(c, 400); return }
        wsKabulYaz(c, ist)
        try {
            while (true) {
                val f = WsCerceve.oku(g, 64L shl 10)
                when (f.opkod) {
                    WsCerceve.METIN, WsCerceve.IKILI -> WsCerceve.yaz(c, f.opkod, f.veri)
                    WsCerceve.PING -> WsCerceve.yaz(c, WsCerceve.PONG, f.veri)
                    WsCerceve.KAPAT -> { WsCerceve.yaz(c, WsCerceve.KAPAT, WsCerceve.kapanisVerisi(1000, "")); return }
                }
            }
        } catch (e: IOException) {}
    }

    private fun wsElSikismaGecerli(ist: HttpIstegi) =
        ist.basliklar.al("Sec-WebSocket-Version") == "13" && WsCerceve.anahtarGecerli(ist.basliklar.al("Sec-WebSocket-Key"))

    private fun wsKabulYaz(c: OutputStream, ist: HttpIstegi) {
        basYaz(c, 101, listOf("Upgrade" to "websocket", "Connection" to "Upgrade",
            "Sec-WebSocket-Accept" to WsCerceve.kabulAnahtari(ist.basliklar.al("Sec-WebSocket-Key")!!)))
        c.flush()
    }

    // ------------------------------------------------------------------------------------------------ HTTP aktarımı
    private fun tekrarlanabilir(ist: HttpIstegi, govde: ByteArray?) =
        ist.yontem in setOf("GET", "HEAD", "OPTIONS") && (govde == null || govde.isEmpty())

    private fun httpAktar(g: InputStream, c: OutputStream, ist: HttpIstegi, yol: String, sorgu: String) {
        if (ist.basliklar.al("Transfer-Encoding") != null) { reddet(c, 411); return }
        val uzunluk = ist.basliklar.al("Content-Length")?.let { it.toLongOrNull() ?: -1L } ?: 0L
        if (uzunluk < 0) { reddet(c, 400); return }
        if (uzunluk > ayar.govdeSiniri) { reddet(c, 413); return }
        val govde = if (uzunluk > 0) HttpOkuyucu.govdeOku(g, uzunluk.toInt()) else null
        var b = try { biletAl() } catch (e: Exception) {
            yaz("sayfanın isteği yanıtlanamadı: 503 (${ist.yontem} ${gunlukYolu(yol)}: bilet yok: ${e.message})")
            biletYok(c, e); return
        }
        var yanit: Response = try { ilet(b, ist, yol, sorgu, govde) } catch (e: Exception) {
            hataKaydet("merkeze iletilemedi: ${e.message}")
            yaz("merkeze iletilemedi (${ist.yontem} ${gunlukYolu(yol)}): ${e.message}")
            reddet(c, 502); return
        }
        if (yanit.code == 401) {
            biletDusur(b.deger)
            if (tekrarlanabilir(ist, govde)) {
                yanit.close()
                yaz("merkez bileti reddetti (401, ${ist.yontem} ${gunlukYolu(yol)}); taze biletle yeniden deneniyor")
                b = try { biletAl() } catch (e: Exception) { biletYok(c, e); return }
                yanit = try { ilet(b, ist, yol, sorgu, govde) } catch (e: Exception) { reddet(c, 502); return }
            }
        }
        yanit.use { y -> yanitAktar(c, ist, yol, y) }
    }

    private fun ilet(b: Bilet, ist: HttpIstegi, yol: String, sorgu: String, govde: ByteArray?): Response {
        val rb = Request.Builder().url(MerkezAdresi.hedef(b.merkez, yol, sorgu))
        val tur = ist.basliklar.al("Content-Type")
        for (ad in TunelKurallari.ISTEK_BASLIKLARI) {
            if (ad == "Content-Type" && govde != null) continue
            for (d in ist.basliklar.hepsi(ad)) rb.addHeader(ad, d)
        }
        rb.header("X-Maestro-Bilet", b.deger)
        rb.header("Accept-Encoding", "identity")              // OkHttp gövdeyi açmasın: özet ve bayt aynı kalsın
        val body = when {
            ist.yontem == "GET" || ist.yontem == "HEAD" -> null
            govde != null -> govde.toRequestBody(tur?.toMediaTypeOrNull())
            ist.yontem == "POST" || ist.yontem == "PUT" || ist.yontem == "PATCH" -> ByteArray(0).toRequestBody(null)
            else -> null
        }
        rb.method(ist.yontem, body)
        istekSayisi.incrementAndGet()
        return http.newCall(rb.build()).execute()
    }

    private fun yanitAktar(c: OutputStream, ist: HttpIstegi, yol: String, y: Response) {
        if (y.code >= 400) yaz("merkez ${y.code} döndü (${ist.yontem} ${gunlukYolu(yol)})")
        val uzunluk = y.header("Content-Length")?.toLongOrNull() ?: -1L
        if (uzunluk > ayar.yanitSiniri) { reddet(c, 502); return }
        val tur = y.header("Content-Type")
        var tampon: ByteArray? = null
        if (ist.yontem == "GET" && y.code == 200 && TunelKurallari.ozetliTur(tur) && uzunluk <= TunelKurallari.OZET_SINIRI) {
            tampon = sinirliOku(y.body!!.byteStream(), minOf(TunelKurallari.OZET_SINIRI.toLong(), ayar.yanitSiniri) + 1)
                ?: run { reddet(c, 502); return }
            if (tampon.size <= TunelKurallari.OZET_SINIRI) {
                val neden = TunelKurallari.govdeDegismis(y.header(TunelKurallari.GOVDE_OZETI_BASLIGI), tur, tampon)
                if (neden != null) {
                    val m = "merkezden gelen sayfa yolda değiştirilmiş (${gunlukYolu(yol)}: $neden); aradaki katman HTML'i değiştiriyor"
                    hataKaydet(m); yaz(m)
                    reddet(c, 502); return
                }
            }
        }
        val basliklar = ArrayList<Pair<String, String>>()
        for (ad in TunelKurallari.YANIT_BASLIKLARI) for (d in y.headers(ad)) basliklar.add(ad to d)
        basliklar.addAll(ortakBasliklar(yol))
        basYaz(c, y.code, basliklar)
        if (ist.yontem == "HEAD" || y.code == 204 || y.code == 304) { c.flush(); return }
        var yazilan = 0L
        if (tampon != null) {
            c.write(tampon); yazilan = tampon.size.toLong()
            if (tampon.size <= TunelKurallari.OZET_SINIRI) { c.flush(); return }
        }
        val akis = y.body?.byteStream() ?: run { c.flush(); return }
        val t = ByteArray(32 shl 10)
        while (true) {
            val n = akis.read(t)
            if (n < 0) break
            yazilan += n
            if (yazilan > ayar.yanitSiniri) throw IOException("yanıt sınırı aşıldı")
            c.write(t, 0, n); c.flush()
        }
        c.flush()
    }

    /** En çok [sinir] bayt okur; aşarsa (sinir bayt okunduysa) yine döndürür (çağıran boyuta bakar); hata null. */
    private fun sinirliOku(g: InputStream, sinir: Long): ByteArray? = try {
        val o = java.io.ByteArrayOutputStream()
        val t = ByteArray(32 shl 10)
        while (o.size() < sinir) {
            val n = g.read(t, 0, minOf(t.size.toLong(), sinir - o.size()).toInt())
            if (n < 0) break
            o.write(t, 0, n)
        }
        o.toByteArray()
    } catch (e: IOException) { hataKaydet("merkezin yanıtı okunamadı: ${e.message}"); null }

    // ------------------------------------------------------------------------------------------------ WebSocket aktarımı
    private fun wsAktar(s: Socket, g: InputStream, c: OutputStream, ist: HttpIstegi, yol: String, sorgu: String) {
        if (!wsElSikismaGecerli(ist)) { reddet(c, 400); return }
        if (acikWs.incrementAndGet() > ayar.enCokWs) { acikWs.decrementAndGet(); reddet(c, 429); return }
        try {
            var b = try { biletAl() } catch (e: Exception) {
                yaz("WebSocket açılamadı: 503 (${gunlukYolu(yol)}: bilet yok: ${e.message})"); biletYok(c, e); return
            }
            val kopru = WsKoprusu(s, g, c, ayar, ::yaz, gunlukYolu(yol))
            var sonuc = kopru.merkezeBaglan(wsIstemci, MerkezAdresi.hedef(b.merkez, yol, sorgu), b.deger, ayar.merkezBaglanmaMs)
            istekSayisi.incrementAndGet()
            if (sonuc == 401) {
                biletDusur(b.deger)
                yaz("merkez WebSocket biletini reddetti (401, ${gunlukYolu(yol)}); taze biletle yeniden deneniyor")
                b = try { biletAl() } catch (e: Exception) { biletYok(c, e); return }
                sonuc = kopru.merkezeBaglan(wsIstemci, MerkezAdresi.hedef(b.merkez, yol, sorgu), b.deger, ayar.merkezBaglanmaMs)
                istekSayisi.incrementAndGet()
            }
            if (sonuc != 101) {
                val durum = if (sonuc in 400..599) sonuc else 502
                if (durum == 502) hataKaydet("merkez WebSocket'i açılamadı")
                yaz("WebSocket merkeze açılamadı (${gunlukYolu(yol)}; ${if (sonuc > 0) "merkez $sonuc" else "merkezden yanıt yok"}; sayfaya $durum)")
                reddet(c, durum); return
            }
            wsKabulYaz(c, ist)
            wsler.add(kopru)
            try { kopru.aktar(zamanlayici) } finally { wsler.remove(kopru) }
        } finally {
            acikWs.decrementAndGet()
        }
    }

    // ------------------------------------------------------------------------------------------------ bilet
    private fun hataKaydet(m: String) { sonHata = m; sonHataAni = System.nanoTime() }

    /** Geçerli bileti döndürür; yoksa (aynı anda tek istekle) alır. Son 2 sn içinde alınamadıysa yeniden sormaz. */
    fun biletAl(): Bilet {
        etkin?.let { (b, bitis) -> if (System.nanoTime() < bitis) return b }
        synchronized(biletKilidi) {
            etkin?.let { (b, bitis) -> if (System.nanoTime() < bitis) return b }
            if (sonBiletHata.isNotEmpty() && System.nanoTime() - sonHataAni < TimeUnit.SECONDS.toNanos(2)) {
                throw BiletHatasi(sonBiletHata)
            }
            val b = try { kaynak.al(null).also { biletDenetle(it) } } catch (e: BiletHatasi) {
                sonBiletHata = e.kod; hataKaydet("bilet alınamadı: ${e.message}"); yaz("bilet alınamadı: ${e.message}"); throw e
            } catch (e: Exception) {
                sonBiletHata = "cevrimdisi"; hataKaydet("bilet alınamadı: ${e.message}"); throw BiletHatasi("cevrimdisi", e.message ?: "bilet alınamadı")
            }
            biletKoy(b)
            return b
        }
    }

    private fun biletDenetle(b: Bilet) {
        if (b.deger.isEmpty() || b.sureMs <= 0) throw BiletHatasi("bilet_gecersiz", "bilet boş ya da süresiz")
        MerkezAdresi.denetle(b.merkez)
    }

    private fun biletKoy(b: Bilet) {
        etkin = b to (System.nanoTime() + TimeUnit.MILLISECONDS.toNanos(b.sureMs))
        sonBiletHata = ""; sonHata = ""
        yenilemeKur(b, 0)
    }

    /** Yenileme anı: bitişten payı kadar önce (en çok ömrün üçte biri kadar). */
    private fun yenilemeKur(b: Bilet, deneme: Int) {
        if (kapandi) return
        yenilemeIsi?.cancel(false)
        val bekle = if (deneme > 0) minOf(deneme, 6) * 5_000L else b.sureMs - minOf(ayar.yenilemePayiMs, b.sureMs / 3)
        yenilemeIsi = try {
            zamanlayici.schedule(Runnable { yenile(b, deneme) }, bekle.coerceAtLeast(1_000L), TimeUnit.MILLISECONDS)
        } catch (e: Exception) { null }
    }

    private fun yenile(eski: Bilet, deneme: Int) {
        if (etkin?.first !== eski) return
        val yeni = try {
            try { kaynak.al(eski.deger) } catch (e: BiletHatasi) {
                if (e.kod == "bilet_gecersiz") kaynak.al(null) else throw e
            }.also { biletDenetle(it) }
        } catch (e: Exception) {
            hataKaydet("bilet yenilenemedi: ${e.message}"); yaz("bilet yenilenemedi: ${e.message}")
            val e0 = etkin
            if (e0 != null && e0.first === eski && System.nanoTime() >= e0.second) etkin = null
            if (etkin?.first === eski) yenilemeKur(eski, deneme + 1)
            return
        }
        synchronized(biletKilidi) {
            if (etkin == null || etkin?.first === eski) { biletKoy(yeni); yenilemeSayisi.incrementAndGet() }
        }
    }

    /** Ajan yeniden bağlandı ya da kimlik değişti: merkezde eski biletler öldü; önbellek boşalır (sonraki istek taze alır). */
    fun biletiUnut() {
        etkin = null; sonBiletHata = ""                    // kilitsiz: ajanın okuma iş parçacığından çağrılır
        yenilemeIsi?.cancel(false)
    }

    /** Merkez 401 dedi: o bilet (hâlâ geçerli bilet oysa) atılır. */
    private fun biletDusur(deger: String) {
        synchronized(biletKilidi) { if (etkin?.first?.deger == deger) etkin = null }
        biletDustu?.invoke(deger)
    }
}
