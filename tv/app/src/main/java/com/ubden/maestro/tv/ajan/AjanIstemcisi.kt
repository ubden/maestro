package com.ubden.maestro.tv.ajan

import com.ubden.maestro.tv.vekil.Bilet
import com.ubden.maestro.tv.vekil.BiletHatasi
import com.ubden.maestro.tv.vekil.MerkezAdresi
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.Response
import okhttp3.WebSocket
import okhttp3.WebSocketListener
import org.json.JSONObject
import java.security.SecureRandom
import java.util.concurrent.CompletableFuture
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.CopyOnWriteArrayList
import java.util.concurrent.Executors
import java.util.concurrent.ScheduledFuture
import java.util.concurrent.TimeUnit
import java.util.concurrent.TimeoutException

/**
 * Merkeze bağlı kalan ince ajan istemcisi (Go `ajan/istemci`'nin bu uç için gereken alt kümesi): WebSocket
 * (Authorization: Bearer + X-Maestro-Ajan), merhaba → hosgeldin, nabız, bilgi, izinler, masa_bilet_iste, veda, yeniden
 * bağlanma (1 sn'den 60 sn'ye üstel, ±%20). Görev çalıştırmaz: her görev "desteklenmiyor" ile biter.
 * İptal edilen kimlik (HTTP 403 {"hata":"iptal"} ya da 4003) yeniden denenmez ve "iptal" olarak saklanır.
 */
class AjanIstemcisi(
    istemci: OkHttpClient,
    private val kimlikAl: () -> Kimlik?,
    private val kimlikDurumu: (String) -> Unit,
    private val adDegisti: (String) -> Unit,
    private val bilgiAl: () -> JSONObject,
    private val surum: String,
    private val oturum: Long,
    private val gunluk: (String) -> Unit,
) {
    enum class Durum { KAYITSIZ, BAGLANIYOR, BAGLI, KOPUK, IPTAL, AYRILDI }

    private val http = istemci.newBuilder().readTimeout(0, TimeUnit.MILLISECONDS).build()
    private val zamanlayici = Executors.newSingleThreadScheduledExecutor { r -> Thread(r, "maestro-ajan-zaman").apply { isDaemon = true } }
    private val rastgele = SecureRandom()
    private val kilit = Object()
    private val bekleyenBilet = ConcurrentHashMap<String, CompletableFuture<Protokol.Gelen.MasaBilet>>()
    val dinleyiciler = CopyOnWriteArrayList<() -> Unit>()
    /** Merkeze her yeni bağlanışta (eski masa biletleri ölür). */
    val baglaninca = CopyOnWriteArrayList<() -> Unit>()

    @Volatile var durum = Durum.KAYITSIZ; private set
    @Volatile var sonHata = ""; private set
    @Volatile var izinler: Protokol.Gelen.Izinler? = null; private set
    @Volatile var sunucuSurum = ""; private set
    @Volatile private var etkin: WebSocket? = null
    @Volatile private var etkinMerkez = ""
    @Volatile private var dongu: Thread? = null
    @Volatile private var uyandir = false
    @Volatile private var ayrilmaSonu = 0L        // System.nanoTime; 0: ayrılmadı
    private var nabizIsi: ScheduledFuture<*>? = null

    private fun yaz(s: String) = try { gunluk("ajan: $s") } catch (e: Exception) {}

    private fun degisti(d: Durum? = null, hata: String? = null) {
        if (d != null) durum = d
        if (hata != null) sonHata = hata
        for (f in dinleyiciler) try { f() } catch (e: Exception) {}
    }

    /** Bağlantı döngüsünü başlatır (zaten çalışıyorsa yalnız uyandırır: yeni kimlik, sürdürme). */
    fun baslat() {
        synchronized(kilit) {
            uyandir = true
            (kilit as Object).notifyAll()
            if (dongu?.isAlive == true) return
            dongu = Thread({ donguCalistir() }, "maestro-ajan").apply { isDaemon = true; start() }
        }
    }

    /** Kimlik değişti (yeniden eşleştirme): açık bağlantı kapanır, yeni kimlikle bağlanılır. */
    fun yenidenBaglan() {
        izinler = null                               // eski kimliğin izinleri yenisine geçmez; merkez hosgeldin'den sonra yollar
        etkin?.close(1000, "yeni_kimlik")
        ayrilmaSonu = 0L
        baslat()
    }

    private fun bekle(ms: Long) {
        synchronized(kilit) {
            if (uyandir) { uyandir = false; return }
            try { (kilit as Object).wait(ms) } catch (e: InterruptedException) {}
            uyandir = false
        }
    }

    /** Veda eder (uyku, kapanış); [sureMs] sonra ya da sürdürülünce yeniden bağlanır (0: sürdürülene dek). */
    fun ayril(neden: String, sureMs: Long) {
        ayrilmaSonu = if (sureMs > 0) System.nanoTime() + TimeUnit.MILLISECONDS.toNanos(sureMs) else Long.MAX_VALUE
        val w = etkin ?: run { degisti(Durum.AYRILDI); return }
        w.send(Protokol.veda(neden))
        w.close(1000, neden)
        yaz("merkeze veda edildi ($neden)")
        degisti(Durum.AYRILDI)
    }

    /** Ağ geri geldi ya da ekran açıldı: bağlı değilse bekleme süresini beklemeden yeniden dene. */
    fun simdiDene() {
        if (durum != Durum.BAGLI && ayrilmaSonu == 0L) baslat()
    }

    fun surdur() {
        if (ayrilmaSonu != 0L) { ayrilmaSonu = 0L; baslat() }
    }

    private fun donguCalistir() {
        var deneme = 0
        while (true) {
            val son = ayrilmaSonu
            if (son != 0L) {
                val kalan = son - System.nanoTime()
                if (kalan > 0) { bekle(minOf(TimeUnit.NANOSECONDS.toMillis(kalan), 60_000L).coerceAtLeast(1)); continue }
                ayrilmaSonu = 0L
                yaz("ayrılma süresi doldu; yeniden bağlanılıyor")
            }
            val k = kimlikAl()
            if (k == null) { degisti(Durum.KAYITSIZ); bekle(60_000); continue }
            if (k.durum == "iptal") { degisti(Durum.IPTAL, "kimlik merkezde iptal edilmiş"); bekle(60_000); continue }
            degisti(Durum.BAGLANIYOR)
            val s = oturum(k)
            etkin = null
            nabizIsi?.cancel(false)
            for ((_, f) in bekleyenBilet) f.completeExceptionally(BiletHatasi("cevrimdisi", "merkez bağlantısı koptu"))
            if (s.iptal) {
                kimlikDurumu("iptal")
                yaz("merkez bu televizyonun kimliğini iptal etmiş; yeniden denenmeyecek")
                degisti(Durum.IPTAL, "kimlik merkezde iptal edilmiş")
                continue
            }
            if (ayrilmaSonu != 0L) continue
            if (s.kuruldu && !s.yerineGecildi) deneme = 0
            val sure = bekleme(deneme++)
            degisti(Durum.KOPUK, s.hata)
            yaz("bağlantı yok (${s.hata}); ${sure / 1000.0} sn sonra yeniden denenecek")
            bekle(sure)
        }
    }

    private class OturumSonucu {
        @Volatile var kuruldu = false
        @Volatile var yerineGecildi = false
        @Volatile var iptal = false
        @Volatile var hata = ""
    }

    /** Tek WebSocket bağlantısının ömrü; bağlantı bitince döner. */
    private fun oturum(k: Kimlik): OturumSonucu {
        val s = OturumSonucu()
        val adres = try { MerkezAdresi.denetle(k.merkez).toString().trimEnd('/') + "/ws" } catch (e: Exception) {
            s.hata = "merkez adresi geçersiz"; return s
        }
        val bitti = CompletableFuture<Unit>()
        val istek = Request.Builder().url(adres)
            .header("Authorization", "Bearer ${k.belirtec}")
            .header("X-Maestro-Ajan", k.ajanId)
            .build()
        var hosgeldinIsi: ScheduledFuture<*>? = null
        val dinleyici = object : WebSocketListener() {
            override fun onOpen(webSocket: WebSocket, response: Response) {
                webSocket.send(Protokol.merhaba(surum, try { bilgiAl() } catch (e: Exception) { JSONObject() }))
                hosgeldinIsi = zamanlayici.schedule(Runnable {
                    if (!s.kuruldu) { s.hata = "merkez hosgeldin demedi"; webSocket.cancel() }
                }, 15, TimeUnit.SECONDS)
            }

            override fun onMessage(webSocket: WebSocket, text: String) {
                when (val m = Protokol.coz(text)) {
                    is Protokol.Gelen.Hosgeldin -> {
                        hosgeldinIsi?.cancel(false)
                        s.kuruldu = true
                        sunucuSurum = m.sunucuSurum
                        etkin = webSocket
                        etkinMerkez = k.merkez
                        if (m.ad.isNotEmpty() && m.ad != k.ad) adDegisti(m.ad)
                        yaz("merkeze bağlandı: ${m.ajanId} (${m.ad}), merkez sürümü ${m.sunucuSurum}, nabız ${m.nabizSn} sn")
                        nabizIsi = zamanlayici.scheduleAtFixedRate({ webSocket.send(Protokol.nabiz()) },
                            m.nabizSn.toLong(), m.nabizSn.toLong(), TimeUnit.SECONDS)
                        degisti(Durum.BAGLI, "")
                        for (f in baglaninca) try { f() } catch (e: Exception) {}
                    }
                    is Protokol.Gelen.Gorev -> {
                        yaz("görev reddedildi (desteklenmiyor): ${m.tur.take(32)}")
                        webSocket.send(Protokol.desteklenmiyor(m.gorev))
                    }
                    is Protokol.Gelen.MasaBilet -> bekleyenBilet.remove(m.istek)?.complete(m)
                    is Protokol.Gelen.Izinler -> {
                        if (kimlikAl()?.ajanId != k.ajanId) return    // kapanmakta olan eski kimliğin bağlantısı
                        if (izinler != m) yaz("izinler: masa=${m.masa} dinleme=${m.dinleme} el=${m.el}")
                        izinler = m
                        degisti()
                    }
                    else -> {}                       // iptal, guncelleme_var ve bilinmeyen türler yok sayılır
                }
            }

            override fun onClosing(webSocket: WebSocket, code: Int, reason: String) {
                when (code) {
                    Protokol.KAPANIS_YERINE_GECILDI -> { s.yerineGecildi = true; s.hata = "aynı kimlikle başka bir bağlantı kuruldu" }
                    Protokol.KAPANIS_IPTAL -> s.iptal = true
                    else -> if (s.hata.isEmpty()) s.hata = "bağlantı kapandı ($code)"
                }
                webSocket.close(1000, null)
                bitti.complete(Unit)
            }

            override fun onClosed(webSocket: WebSocket, code: Int, reason: String) { bitti.complete(Unit) }

            override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) {
                if (response != null && response.code != 101) {
                    val kod = try { Protokol.hataKodu(response.peekBody(4096).string()) } catch (e: Exception) { null }
                    when {
                        response.code == 403 && kod == "iptal" -> s.iptal = true
                        response.code == 401 -> s.hata = "merkez kimliği tanımadı (HTTP 401)"
                        response.code in 300..399 -> s.hata = "merkez yönlendiriyor (HTTP ${response.code}); son adresle yeniden eşleştirin"
                        else -> s.hata = "merkez el sıkışmayı reddetti (HTTP ${response.code})"
                    }
                } else if (s.hata.isEmpty()) {
                    s.hata = if (s.kuruldu) "bağlantı koptu: ${t.javaClass.simpleName}" else "merkeze ulaşılamadı: ${t.javaClass.simpleName}"
                }
                bitti.complete(Unit)
            }
        }
        val ws = http.newBuilder().pingInterval(Protokol.VARSAYILAN_NABIZ_SN.toLong(), TimeUnit.SECONDS).build()
            .newWebSocket(istek, dinleyici)
        try { bitti.get() } catch (e: Exception) {}
        hosgeldinIsi?.cancel(false)
        ws.cancel()
        return s
    }

    /** Bağlıyken bilgi çerçevesi yollar (sayfa durumu, tanı sonucu değişince). */
    fun bilgiGonder() {
        val w = etkin ?: return
        try { w.send(Protokol.bilgi(bilgiAl())) } catch (e: Exception) { yaz("bilgi gönderilemedi: ${e.javaClass.simpleName}") }
    }

    /** Merkezden masa bileti ister (yenile: geçerli bilet). En çok 15 sn bekler. Ajan belirteci vekile inmez. */
    fun masaBileti(yenile: String?): Bilet {
        val w = etkin ?: throw BiletHatasi("cevrimdisi", "merkeze bağlı değil")
        val merkez = etkinMerkez
        val b = ByteArray(8); rastgele.nextBytes(b)
        val istek = "tv" + b.joinToString("") { "%02x".format(it) }
        val f = CompletableFuture<Protokol.Gelen.MasaBilet>()
        bekleyenBilet[istek] = f
        try {
            if (!w.send(Protokol.masaBiletIste(istek, oturum, yenile))) throw BiletHatasi("cevrimdisi", "merkeze gönderilemedi")
            val y = try { f.get(15, TimeUnit.SECONDS) } catch (e: TimeoutException) {
                throw BiletHatasi("zaman_asimi", "merkez masa biletine yanıt vermedi")
            } catch (e: java.util.concurrent.ExecutionException) {
                throw (e.cause as? BiletHatasi) ?: BiletHatasi("cevrimdisi", "merkez bağlantısı koptu")
            }
            if (y.hata != null) throw BiletHatasi(y.hata, biletHataMetni(y.hata))
            val deger = y.bilet ?: throw BiletHatasi("bilet_gecersiz", "merkez boş bilet verdi")
            return Bilet(deger, (if (y.sureSn > 0) y.sureSn else 600) * 1000L, merkez)
        } finally {
            bekleyenBilet.remove(istek)
        }
    }

    companion object {
        /** n. başarısız denemeden sonraki bekleme: 1 sn'den 60 sn'ye üstel, ±%20. */
        fun bekleme(deneme: Int): Long {
            var sure = 1_000L
            var n = 0
            while (n < deneme && sure < 60_000L) { sure *= 2; n++ }
            if (sure > 60_000L) sure = 60_000L
            return (sure * (0.8 + 0.4 * Math.random())).toLong()
        }

        fun biletHataMetni(kod: String): String = when (kod) {
            "masa_izin_yok" -> "Maestro bu televizyona kapalı: konsolda bu ajanın masa (Maestro'ya konuşma) iznini açın"
            "masa_yok" -> "merkezde masa tüneli yapılandırılmamış"
            "masa_kapali" -> "masa kipi kapalı"
            "cok_fazla_istek" -> "çok sık bilet istendi"
            "bilet_gecersiz" -> "bilet geçersiz"
            else -> "masa bileti alınamadı ($kod)"
        }
    }
}
