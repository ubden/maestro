package com.ubden.maestro.tv.kamera

import android.content.Context
import android.graphics.ImageFormat
import android.graphics.Rect
import android.graphics.YuvImage
import android.os.SystemClock
import android.util.Base64
import com.ubden.maestro.tv.kamera.KameraIletileri.Kip
import com.ubden.maestro.tv.vekil.Bilet
import com.ubden.maestro.tv.vekil.MerkezAdresi
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONArray
import org.json.JSONObject
import java.io.ByteArrayOutputStream
import java.util.concurrent.CopyOnWriteArrayList
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicBoolean

/**
 * Kamera yöneticisi: anlık görüntü, canlı görüntü ve nöbet.
 * Kamera YALNIZ üç kipte ve YALNIZ panelin isteğiyle açılır:
 *  - goruntu: tek kare (pozlama otursun diye ~1,2 sn sonra), panelin belirteciyle yüklenir, kamera kapanır;
 *  - canli:   saniyede `fps` (en çok 5) kare, yalnız istek süresince (en çok `sure_sn`); panel 404/410 derse (izleyen yok,
 *             süre doldu) durur;
 *  - nobet:   düşük çözünürlüklü parlaklık ızgarasında hareket algılama (HareketAlgilayici, cihazda); olayda panele
 *             `tv_nobet_olay` ve 1-3 tam çözünürlüklü kare. Önizleme (küçük JPEG) yalnız sayfaya gider, panele gitmez.
 * Kurallar: merkezdeki `el` izni kapalıysa bağlantı bile kurulmaz ve kamera hiç açılmaz; CAMERA izni yoksa açılmaz; kamera
 * yalnız Maestro sayfası öndeyken ve ekran açıkken açılır (kameranın göstergesi her zaman ekranda görünsün diye). Nöbet,
 * koşul bozulunca (televizyon başka uygulamada, ekran kapandı, kamera koptu) "duraklatıldı" olur, koşul dönünce kendiliğinden
 * sürer; panelin açık izni (`arka:true`, MAESTRO_NOBET_ARKA) varsa arka planda da sürer (ön plan servisi kamera türüyle;
 * bu durumda ekranda gösterge YOK, bu yüzden varsayılan kapalı). Ses alınmaz.
 */
class KameraYoneticisi(
    baglam: Context,
    private val http: OkHttpClient,
    private val biletAl: () -> Bilet,
    private val biletUnut: () -> Unit,
    private val elIzni: () -> Boolean?,
    private val ekranAcik: () -> Boolean,
    private val gunluk: (String) -> Unit,
) {
    /** Sayfaya durum (maestroTvKamera; görüntü yok). */
    val sayfaDinleyicileri = CopyOnWriteArrayList<(String) -> Unit>()
    /** Sayfaya nöbet önizlemesi (data:image/jpeg;base64; yalnız cihazda kalır). */
    val onizlemeDinleyicileri = CopyOnWriteArrayList<(String) -> Unit>()
    /** Ön plan servisinin kamera türü gerekiyor mu (arka planda nöbet). */
    val servisDinleyicileri = CopyOnWriteArrayList<(Boolean) -> Unit>()

    private class Tuketici(val ist: KameraIletileri.Istek) {
        val basla = SystemClock.elapsedRealtime()
        val gonderiliyor = AtomicBoolean(false)
        val yolda = java.util.concurrent.atomic.AtomicInteger(0)      // canlı: yoldaki kare sayısı
        val sira = java.util.concurrent.atomic.AtomicInteger(0)       // canlı: kare sırası (panel eskiyi atar)
        @Volatile var son = 0L
        @Volatile var kare = 0
    }
    private class Olay(val kimlik: String, var sira: Int = 0, var son: Long = 0L)

    private val oturum = KameraOturumu(baglam, gunluk)
    private val yukle = Executors.newSingleThreadExecutor { r -> Thread(r, "maestro-kamera-yukle").apply { isDaemon = true } }
    private val canliYukle = Executors.newFixedThreadPool(CANLI_YOLDA) { r -> Thread(r, "maestro-kamera-canli").apply { isDaemon = true } }
    private val zaman = Executors.newSingleThreadScheduledExecutor { r -> Thread(r, "maestro-kamera-zaman").apply { isDaemon = true } }
    private val baglanti = KameraBaglantisi(http, biletAl, biletUnut, acildi = { panelDurumu() }, ileti = { isle(it) }, gunluk = gunluk)
    private val kilit = Any()
    @Volatile private var onde = false
    @Volatile private var goruntu: Tuketici? = null
    @Volatile private var canli: Tuketici? = null
    @Volatile private var nobet: Tuketici? = null
    @Volatile private var nobetDuraklatildi = false
    @Volatile private var algilayici: HareketAlgilayici? = null
    @Volatile private var olay: Olay? = null
    @Volatile private var olaySayaci = 0
    @Volatile private var sonOlayAn = 0L
    @Volatile private var sonOnizleme = 0L
    @Volatile private var sonNeden = ""
    @Volatile private var sonHareket = 0L
    @Volatile private var calisiyor = false

    private fun yaz(s: String) = try { gunluk("kamera: $s") } catch (e: Exception) {}

    // ------------------------------------------------------------------------------------------------ yaşam döngüsü
    fun baslat() { calisiyor = true; guncelle() }

    fun durdur() {
        calisiyor = false
        baglanti.durdur()
        hepsiniKapat("durdu", panele = false)
    }

    /** Maestro sayfası göründü/gizlendi. */
    fun onde(v: Boolean) { onde = v; guncelle() }

    /** İzin, ekran ya da görünürlük değişti: bağlantı ve kamera koşula göre açılır/kapanır, nöbet duraklar/sürer. */
    fun guncelle() {
        val el = elIzni() == true
        if (calisiyor && el) baglanti.baslat() else baglanti.durdur()
        val engel = engel()
        synchronized(kilit) {
            if (engel != null) {
                if (goruntu != null || canli != null) {
                    goruntu?.let { panele(KameraIletileri.durum("hata", Kip.GORUNTU, engel)) }
                    canli?.let { panele(KameraIletileri.durum("kapali", Kip.CANLI, engel)) }
                    goruntu = null; canli = null
                }
                val n = nobet
                if (n != null && !(n.ist.arka && el && engel in ARKA_GECER)) {
                    if (!el) { nobet = null; algilayici = null; panele(KameraIletileri.durum("kapali", Kip.NOBET, engel)) }
                    else if (!nobetDuraklatildi) { nobetDuraklatildi = true; panele(KameraIletileri.durum("duraklatildi", Kip.NOBET, engel)) }
                }
            } else if (nobet != null && nobetDuraklatildi) {
                nobetDuraklatildi = false
                algilayici?.sifirla()
                panele(KameraIletileri.durum("acik", Kip.NOBET, "surdu"))
            }
            sonNeden = engel ?: ""
            kameraAyarla()
        }
        sayfaya()
    }

    /** Kameranın açılmasına engel (null: engel yok). */
    private fun engel(): String? = when {
        elIzni() != true -> "el_izni_kapali"
        !oturum.izinVar() -> "kamera_izni_yok"
        !ekranAcik() -> "ekran_kapali"
        !onde -> "arka_planda"
        else -> null
    }

    // ------------------------------------------------------------------------------------------------ panelin istekleri
    private fun isle(o: Any) {
        if (o is KameraIletileri.Kapat) {
            synchronized(kilit) {
                if (o.kip == null || o.kip == Kip.CANLI) canli?.let { canli = null; panele(KameraIletileri.durum("kapali", Kip.CANLI, "istek")) }
                if (o.kip == null || o.kip == Kip.NOBET) nobet?.let { nobetKapat("istek") }
                if (o.kip == null || o.kip == Kip.GORUNTU) goruntu = null
                kameraAyarla()
            }
            sayfaya(); return
        }
        val ist = o as? KameraIletileri.Istek ?: return
        val e = engel()
        synchronized(kilit) {
            when (ist.kip) {
                Kip.GORUNTU -> {
                    if (e != null) { panele(KameraIletileri.durum("hata", Kip.GORUNTU, e)); return }
                    goruntu = Tuketici(ist)
                }
                Kip.CANLI -> {
                    if (e != null) { panele(KameraIletileri.durum("hata", Kip.CANLI, e)); return }
                    canli = Tuketici(ist)
                }
                Kip.NOBET -> {
                    if (e == "el_izni_kapali" || e == "kamera_izni_yok") { panele(KameraIletileri.durum("hata", Kip.NOBET, e)); return }
                    nobet = Tuketici(ist)
                    algilayici = HareketAlgilayici(HareketAlgilayici.Duyarlilik.ad(ist.duyarlilik), ist.sogumaSn * 1000L)
                    olay = null; olaySayaci = 0; sonOlayAn = 0L
                    nobetDuraklatildi = e != null && !(ist.arka && e in ARKA_GECER)
                    panele(KameraIletileri.durum(if (nobetDuraklatildi) "duraklatildi" else "acik", Kip.NOBET, e ?: ""))
                    servisDinleyicileri.forEach { try { it(ist.arka) } catch (x: Exception) {} }
                }
            }
            yaz("istek: ${ist.kip.ad}")
            kameraAyarla()
        }
        sayfaya()
        if (ist.kip == Kip.GORUNTU) zaman.schedule(Runnable { goruntuZamanAsimi(ist.belirtec) }, 12, TimeUnit.SECONDS)
    }

    private fun goruntuZamanAsimi(b: String) {
        synchronized(kilit) {
            val g = goruntu ?: return
            if (g.ist.belirtec != b || g.gonderiliyor.get()) return
            goruntu = null
            panele(KameraIletileri.durum("hata", Kip.GORUNTU, sonNeden.ifEmpty { "zaman_asimi" }))
            kameraAyarla()
        }
        sayfaya()
    }

    private fun nobetKapat(neden: String) {
        nobet = null; algilayici = null; olay = null; nobetDuraklatildi = false
        panele(KameraIletileri.durum("kapali", Kip.NOBET, neden))
        servisDinleyicileri.forEach { try { it(false) } catch (x: Exception) {} }
    }

    private fun hepsiniKapat(neden: String, panele: Boolean) {
        synchronized(kilit) {
            if (panele) {
                goruntu?.let { panele(KameraIletileri.durum("hata", Kip.GORUNTU, neden)) }
                canli?.let { panele(KameraIletileri.durum("kapali", Kip.CANLI, neden)) }
            }
            goruntu = null; canli = null
            if (nobet != null) { nobet = null; algilayici = null; servisDinleyicileri.forEach { try { it(false) } catch (x: Exception) {} } }
            oturum.kapat()
        }
        sayfaya()
    }

    /** Kamera, tüketicilere göre açılır/kapanır; kare aralığı en sık isteyene göre. Kilit altında çağrılır. */
    private fun kameraAyarla() {
        val n = nobet?.takeIf { !nobetDuraklatildi }
        val ar = listOfNotNull(
            goruntu?.let { 150L },
            canli?.let { (1000.0 / it.ist.fps).toLong() },
            n?.let { (1000.0 / it.ist.fps.coerceIn(1.0, 4.0)).toLong() },
        ).minOrNull()
        if (ar == null) { if (oturum.acik) oturum.kapat(); return }
        val ist = (goruntu ?: canli ?: n)!!.ist
        if (!oturum.ac(ist.genislik, ist.yukseklik, ar, dinleyici)) return
        oturum.aralikMs = ar
    }

    // ------------------------------------------------------------------------------------------------ kareler
    private val dinleyici = object : KameraOturumu.Dinleyici {
        override fun acildi(b: KameraOturumu.Bilgi) {
            synchronized(kilit) {
                goruntu?.let { panele(KameraIletileri.durum("acik", Kip.GORUNTU)) }
                canli?.let { panele(KameraIletileri.durum("acik", Kip.CANLI, "", JSONObject().put("cozunurluk", "${b.genislik}x${b.yukseklik}"))) }
            }
            sayfaya()
        }

        override fun kare(k: KameraOturumu.Kare) {
            val an = SystemClock.elapsedRealtime()
            goruntu?.let { g ->
                if (an - g.basla >= POZLAMA_MS && g.gonderiliyor.compareAndSet(false, true)) {
                    val j = jpeg(k.nv21, k.genislik, k.yukseklik, g.ist.kalite)
                    yukle.execute {
                        val kod = gonder(g.ist.belirtec, Kip.GORUNTU, j)
                        synchronized(kilit) {
                            if (goruntu === g) goruntu = null
                            panele(if (kod in 200..299) KameraIletileri.durum("kapali", Kip.GORUNTU, "gonderildi", JSONObject().put("boyut", j.size))
                                   else KameraIletileri.durum("hata", Kip.GORUNTU, "yukleme_$kod"))
                            kameraAyarla()
                        }
                        sayfaya()
                    }
                }
            }
            canli?.let { c ->
                if (an - c.basla > c.ist.sureSn * 1000L) {
                    synchronized(kilit) { if (canli === c) { canli = null; panele(KameraIletileri.durum("kapali", Kip.CANLI, "sure_doldu")); kameraAyarla() } }
                    sayfaya()
                } else if (an - c.son >= (1000.0 / c.ist.fps).toLong() - 40 && c.yolda.get() < CANLI_YOLDA) {
                    // kare kare yüklemede tünelin gidiş-dönüşü (~1 sn) hızı 1 kare/sn'nin altına düşürür;
                    // en çok CANLI_YOLDA kare aynı anda yolda, sıra numarasıyla (panel eskiyi yenisinin yerine koymaz)
                    c.son = an
                    c.yolda.incrementAndGet()
                    val sira = c.sira.incrementAndGet()
                    val j = jpeg(k.nv21, k.genislik, k.yukseklik, c.ist.kalite)
                    canliYukle.execute {
                        val kod = gonder(c.ist.belirtec, Kip.CANLI, j, sira = sira)
                        c.kare++
                        c.yolda.decrementAndGet()
                        if (kod == 404 || kod == 410 || kod == 403) {
                            synchronized(kilit) { if (canli === c) { canli = null; panele(KameraIletileri.durum("kapali", Kip.CANLI, "panel_kapatti")); kameraAyarla() } }
                            sayfaya()
                        }
                    }
                }
            }
            val n = nobet
            val a = algilayici
            if (n != null && a != null && !nobetDuraklatildi) nobetKaresi(n, a, k, an)
        }

        override fun hata(neden: String) {
            yaz("hata: $neden")
            synchronized(kilit) {
                goruntu?.let { panele(KameraIletileri.durum("hata", Kip.GORUNTU, neden)) }
                canli?.let { panele(KameraIletileri.durum("kapali", Kip.CANLI, neden)) }
                goruntu = null; canli = null
                if (nobet != null && !nobetDuraklatildi) {
                    nobetDuraklatildi = true
                    panele(KameraIletileri.durum("duraklatildi", Kip.NOBET, neden))
                    zaman.schedule(Runnable { yenidenDene() }, 15, TimeUnit.SECONDS)
                }
                sonNeden = neden
            }
            sayfaya()
        }
    }

    /** Kamera koptuktan sonra nöbet koşul uygunsa yeniden açılır (koşul yoksa duraklatılmış kalır). */
    private fun yenidenDene() {
        synchronized(kilit) {
            if (nobet == null || !nobetDuraklatildi || engel() != null) return
            nobetDuraklatildi = false
            algilayici?.sifirla()
            panele(KameraIletileri.durum("acik", Kip.NOBET, "surdu"))
            kameraAyarla()
        }
        sayfaya()
    }

    private fun nobetKaresi(n: Tuketici, a: HareketAlgilayici, k: KameraOturumu.Kare, an: Long) {
        val s = a.isle(k.luma, k.lumaG, k.lumaY, k.anMs)
        if (s.hareket) sonHareket = k.anMs
        if (s.olay) {
            olaySayaci++
            sonOlayAn = k.anMs
            val kimlik = KameraIletileri.olayKimligi(k.anMs, olaySayaci)
            olay = Olay(kimlik)
            panele(KameraIletileri.nobetOlayi(kimlik, k.anMs, s.skor, s.bolgeler))
            yaz("nöbet: hareket (olay ${olaySayaci}, skor ${"%.2f".format(s.skor)})")
            sayfaya(hareket = true)
        }
        val o = olay
        if (o != null && o.sira < OLAY_KARE && an - o.son >= OLAY_ARALIK_MS) {   // olayın 1-3 tam çözünürlüklü karesi
            o.sira++; o.son = an
            val sira = o.sira
            val j = jpeg(k.nv21, k.genislik, k.yukseklik, n.ist.kalite)
            yukle.execute { gonder(n.ist.belirtec, Kip.NOBET, j, o.kimlik, sira) }
            if (o.sira >= OLAY_KARE) olay = null
        }
        if (n.ist.onizleme && an - sonOnizleme >= ONIZLEME_MS && onizlemeDinleyicileri.isNotEmpty()) {
            sonOnizleme = an
            val (kv, kg, ky) = GoruntuIsleme.nv21Kucult(k.nv21, k.genislik, k.yukseklik, maxOf(1, k.genislik / 320))
            val d = "data:image/jpeg;base64," + Base64.encodeToString(jpeg(kv, kg, ky, 55), Base64.NO_WRAP)
            onizlemeDinleyicileri.forEach { try { it(d) } catch (x: Exception) {} }
        }
    }

    private fun jpeg(nv: ByteArray, g: Int, y: Int, kalite: Int): ByteArray {
        val o = ByteArrayOutputStream(maxOf(4096, g * y / 6))
        YuvImage(nv, ImageFormat.NV21, g, y, null).compressToJpeg(Rect(0, 0, g, y), kalite, o)
        return o.toByteArray()
    }

    /** Kareyi panele yükler (masa bileti, belirteçli uç). HTTP kodu ya da -1. */
    private fun gonder(belirtec: String, kip: Kip, jpeg: ByteArray, olay: String? = null, sira: Int = 0): Int {
        val b = try { biletAl() } catch (e: Exception) { return -1 }
        return try {
            val (yol, sorgu) = KameraIletileri.yukleme(belirtec, kip, olay, sira)
            val istek = Request.Builder().url(MerkezAdresi.hedef(b.merkez, yol, sorgu)).header("X-Maestro-Bilet", b.deger)
                .post(jpeg.toRequestBody(JPEG)).build()
            http.newCall(istek).execute().use { r -> if (r.code == 401) biletUnut(); r.code }
        } catch (e: Exception) { yaz("kare yüklenemedi: ${e.javaClass.simpleName}"); -1 }
    }

    // ------------------------------------------------------------------------------------------------ durum
    private fun panele(metin: String) { baglanti.gonder(metin) }

    private fun panelDurumu() {
        synchronized(kilit) {
            val n = nobet
            if (n != null) panele(KameraIletileri.durum(if (nobetDuraklatildi) "duraklatildi" else "acik", Kip.NOBET, sonNeden,
                JSONObject().put("olay", olaySayaci)))
            else panele(KameraIletileri.durum("kapali", null, "baglandi"))
        }
    }

    /** Sayfanın göstergesi ve Nöbetçi görünümü için durum (görüntü yok). */
    fun durumJson(hareket: Boolean = false): String {
        val kipler = JSONArray()
        if (goruntu != null) kipler.put("goruntu")
        if (canli != null) kipler.put("canli")
        if (nobet != null) kipler.put("nobet")
        val n = nobet
        return JSONObject()
            .put("acik", oturum.acik)
            .put("kipler", kipler)
            .put("el", elIzni() == true)
            .put("baglanti", baglanti.bagli)
            .put("neden", sonNeden)
            .put("nobet", JSONObject().put("acik", n != null).put("duraklatildi", nobetDuraklatildi)
                .put("olay", olaySayaci).put("son_olay", sonOlayAn).put("son_hareket", sonHareket)
                .put("duyarlilik", n?.ist?.duyarlilik ?: "").put("hareket", hareket))
            .toString()
    }

    private fun sayfaya(hareket: Boolean = false) {
        val j = durumJson(hareket)
        sayfaDinleyicileri.forEach { try { it(j) } catch (e: Exception) {} }
    }

    companion object {
        private val JPEG = "image/jpeg".toMediaType()
        const val POZLAMA_MS = 1200L
        /** Canlı görüntüde aynı anda yolda olabilecek kare (tünelin gidiş-dönüşü ~1 sn). */
        const val CANLI_YOLDA = 3
        const val OLAY_KARE = 3
        const val OLAY_ARALIK_MS = 700L
        const val ONIZLEME_MS = 700L
        /** Panel arka planda nöbete izin verdiyse (arka:true) bu engeller nöbeti durdurmaz. */
        val ARKA_GECER = setOf("arka_planda", "ekran_kapali")
    }
}
