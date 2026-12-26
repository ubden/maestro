package com.ubden.maestro.tv

import android.app.Activity
import android.app.Application
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.hardware.camera2.CameraManager
import android.hardware.usb.UsbManager
import android.media.AudioDeviceCallback
import android.media.AudioDeviceInfo
import android.media.AudioManager
import android.net.ConnectivityManager
import android.net.Network
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.os.PowerManager
import android.os.Process
import com.ubden.maestro.tv.ajan.AjanIstemcisi
import com.ubden.maestro.tv.ajan.BilgiToplayici
import com.ubden.maestro.tv.ajan.Kimlik
import com.ubden.maestro.tv.ajan.KimlikDeposu
import com.ubden.maestro.tv.ajan.MerkezIstemcisi
import com.ubden.maestro.tv.ajan.Protokol
import com.ubden.maestro.tv.dinleme.CalmaDurumu
import com.ubden.maestro.tv.dinleme.Dinleyici
import com.ubden.maestro.tv.kamera.KameraYoneticisi
import com.ubden.maestro.tv.ses.ArkaPlanSes
import com.ubden.maestro.tv.ses.SesOdagi
import com.ubden.maestro.tv.vekil.Vekil
import com.ubden.maestro.tv.vekil.YerelKaynak
import com.ubden.maestro.tv.yoklama.AygitYoklamasi
import com.ubden.maestro.tv.yoklama.YoklamaBicim
import com.ubden.maestro.tv.yoklama.YoklamaDeposu
import okhttp3.OkHttpClient
import org.json.JSONObject
import java.util.concurrent.Executors
import java.util.concurrent.atomic.AtomicBoolean

/**
 * Tek süreç: ajan istemcisi (merkez WebSocket'i), yerel vekil, ses odağı, arka plan sesi. Etkinlikler bunları paylaşır;
 * ajan belirteci yalnız ajan istemcisinde kalır (vekile ve sayfaya yalnız kısa ömürlü masa bileti iner).
 *
 * Arka planda bağlı kalma: ajan, uygulama arka plandayken ve ekran kapalıyken de merkeze
 * bağlı kalır (ön plan servisi AjanServisi; uyku vedası yok). Ekranın açık/kapalı olduğu ve sayfanın görünüp görünmediği
 * bilgi.android'de (ekran_acik, on_planda) bildirilir. Ağ geri gelince ya da ekran açılınca kopmuş bağlantı beklemeden
 * yeniden kurulur. Sayfa görünmüyorken ses ArkaPlanSes'le (yerli çalar) çalar.
 */
class MaestroUygulamasi : Application() {
    lateinit var kimlik: KimlikDeposu; private set
    lateinit var bilgi: BilgiToplayici; private set
    lateinit var ajan: AjanIstemcisi; private set
    lateinit var sesOdagi: SesOdagi; private set
    lateinit var http: OkHttpClient; private set
    private val ana = Handler(Looper.getMainLooper())
    @Volatile private var vekil0: Vekil? = null
    @Volatile var sayfaDurumu: String? = null; private set
    @Volatile private var keystore = "bilinmiyor"
    private var bilgiBekliyor = false
    lateinit var arkaPlanSes: ArkaPlanSes; private set
    // Televizyonun dinlemesi. "Maestro konuşuyor" iki çalıcıdan (sayfa, arka plan) beslenir; dinleyici
    // yalnız televizyon etkin uçken mikrofonu açar (dinleme/Dinleyici.kt). Yerel durdurma sözü çalanı yerelde keser.
    val calma = CalmaDurumu()
    lateinit var dinleyici: Dinleyici; private set
    /** Kamera (anlık, canlı, nöbet); yalnız panelin isteğiyle ve merkezde el izni açıkken. */
    lateinit var kamera: KameraYoneticisi; private set
    /** Yerel durdurma: görünür sayfa sesi keser (AnaEtkinlik kaydolur); arka plan çalıcısı ayrıca kesilir. */
    val yerelKesDinleyicileri = java.util.concurrent.CopyOnWriteArrayList<() -> Unit>()
    @Volatile private var anaGorunur = 0
    @Volatile private var anaSayfa = 0                   // Maestro sayfası (AnaEtkinlik'in WebView'ı) görünür mü
    @Volatile var ekranAcik = true; private set
    @Volatile private var gorunenEtkinlik = 0
    /** Ekran yeniden açıldı (televizyon beklemeden döndü): görünür sayfa tazelenir. */
    val ekranAcildi = java.util.concurrent.CopyOnWriteArrayList<() -> Unit>()
    // Aygıt yoklaması: izin gerektirmeyen okuma; açılışta, aygıt takılıp çıkınca, 10 dakikada bir ve istekle
    // (adb `--ez yokla true`, `maestro-ajan tv baglanti … /tv/yokla`). Değişince merkeze bilgi.android.yoklama gider.
    lateinit var aygitlar: AygitYoklamasi; private set
    lateinit var yoklamaDeposu: YoklamaDeposu; private set
    @Volatile var sonYoklama: JSONObject? = null; private set
    private val yoklamaIsi = Executors.newSingleThreadExecutor { r -> Thread(r, "maestro-yoklama").apply { isDaemon = true } }
    private val yoklamaKuyrukta = AtomicBoolean(false)
    private val yoklamaDongusu = object : Runnable {
        override fun run() { yoklamaYap("zamanlayici"); ana.postDelayed(this, YOKLAMA_ARALIK_MS) }
    }

    val surum: String get() = "tv-" + BuildConfig.VERSION_NAME
    /** Derleme türü: "yayin" (gerçek anahtarla imzalı) ya da "deneme" (hata ayıklama anahtarı). */
    val derleme: String get() = if (BuildConfig.DENEME_IMZASI) "deneme" else "yayin"

    override fun onCreate() {
        super.onCreate()
        kimlik = KimlikDeposu(this)
        bilgi = BilgiToplayici(this, BuildConfig.VERSION_NAME, BuildConfig.VERSION_CODE, derleme)
        aygitlar = AygitYoklamasi(this)
        yoklamaDeposu = YoklamaDeposu(this)
        sesOdagi = SesOdagi(this)
        http = MerkezIstemcisi.kur()
        ajan = AjanIstemcisi(
            istemci = http,
            kimlikAl = { kimlik.oku() },
            kimlikDurumu = { kimlik.durumYaz(it) },
            adDegisti = { kimlik.adYaz(it) },
            bilgiAl = { bilgiJson() },
            surum = surum,
            oturum = Process.myUid().toLong(),
            gunluk = Gunluk::yaz,
        )
        ajan.baglaninca.add { vekil0?.biletiUnut() }       // yeni bağlantı: eski masa biletleri merkezde öldü
        ekranAcik = getSystemService(PowerManager::class.java)?.isInteractive ?: true
        arkaPlanSes = ArkaPlanSes(http, biletAl = { vekil().biletAl() }, biletUnut = { vekil0?.biletiUnut() }, sesOdagi = sesOdagi,
            ekranAcik = { ekranAcik }, gunluk = Gunluk::yaz,
            calmaBildir = { basladi -> if (basladi) calma.basladi(CalmaDurumu.ARKA) else calma.bitti(CalmaDurumu.ARKA) })
        dinleyici = Dinleyici(this, http, biletAl = { vekil().biletAl() }, biletUnut = { vekil0?.biletiUnut() },
            izinler = { ajan.izinler }, ekranAcik = { ekranAcik }, calma = calma,
            yerelKes = { ana.post { for (f in yerelKesDinleyicileri) try { f() } catch (e: Exception) {} }; arkaPlanSes.kes() },
            gunluk = Gunluk::yaz, onemliDegisim = { yoklamaYap("dinleme") })
        dinleyici.mikrofonDinleyicileri.add { acik -> servisMikrofon(acik) }
        ajan.dinleyiciler.add { dinleyici.guncelle() }       // merkezdeki izinler (dinleme) değişince
        if (kimlik.ajanId() != null) dinleyici.baslat()
        kamera = KameraYoneticisi(this, http, biletAl = { vekil().biletAl() }, biletUnut = { vekil0?.biletiUnut() },
            elIzni = { ajan.izinler?.el }, ekranAcik = { ekranAcik }, gunluk = Gunluk::yaz)
        kamera.servisDinleyicileri.add { acik -> servisKamera(acik) }
        ajan.dinleyiciler.add { kamera.guncelle() }            // merkezdeki el izni değişince
        if (kimlik.ajanId() != null) kamera.baslat()
        registerActivityLifecycleCallbacks(GorunurlukIzleyici())
        agDinle()
        Thread({ keystore = kimlik.keystoreDuzeyi() }, "maestro-keystore").start()
        try { bilgi.webView() } catch (e: Exception) {}    // varsayılan UA ana iş parçacığında bir kez okunur
        ekranDinle()
        aygitDinle()
        yoklamaYap("acilis")
        ana.postDelayed(yoklamaDongusu, YOKLAMA_ARALIK_MS)
        Gunluk.yaz("uygulama açıldı: $surum (${BuildConfig.VERSION_CODE}, $derleme; ${android.os.Build.MODEL}, SDK ${android.os.Build.VERSION.SDK_INT})")
    }

    /**
     * İzin gerektirmeyen aygıt yoklaması (arka plan iş parçacığında; üst üste gelen istekler birleşir). Elle başlatılan
     * denemelerin son sonuçları eklenir. Düzenli yoklamada içerik değişmediyse merkeze yeniden bilgi gitmez.
     */
    fun yoklamaYap(neden: String) {
        if (!yoklamaKuyrukta.compareAndSet(false, true)) return
        yoklamaIsi.execute {
            yoklamaKuyrukta.set(false)
            val y = try { aygitlar.yokla(neden) } catch (e: Exception) {
                JSONObject().put("neden", neden).put("hata", "${e.javaClass.simpleName}: ${e.message?.take(80) ?: ""}")
            }
            for (k in YoklamaBicim.DENEMELER) yoklamaDeposu.oku(k)?.let { y.put(k, it) }
            try { y.put("dinleme", dinleyici.ozet()) } catch (e: Exception) {}
            val sinirli = YoklamaBicim.sinirla(y)
            val onceki = sonYoklama
            sonYoklama = sinirli
            val degisti = onceki == null || YoklamaBicim.icerik(onceki) != YoklamaBicim.icerik(sinirli)
            if (degisti || neden != "zamanlayici") {
                Gunluk.yaz("aygıt yoklaması ($neden): ${YoklamaBicim.kisaOzet(y)}")
                bilgiPlanla()
            }
        }
    }

    /** Elle başlatılan denemenin sonucu (mikrofon, kamera, WebView): saklanır ve yoklamayla merkeze gider. Ses/görüntü yok. */
    fun denemeKaydet(ad: String, o: JSONObject, birlestir: Boolean = false) {
        if (ad !in YoklamaBicim.DENEMELER) return
        if (birlestir) yoklamaDeposu.birlestir(ad, o) else yoklamaDeposu.yaz(ad, o)
        Gunluk.yaz("deneme sonucu: $ad ${o.optString("sonuc")}")
        yoklamaYap("deneme")
    }

    /** Ses aygıtı, USB aygıtı ya da kamera takılıp çıkınca yeniden yoklanır. */
    private fun aygitDinle() {
        try {
            getSystemService(AudioManager::class.java)?.registerAudioDeviceCallback(object : AudioDeviceCallback() {
                override fun onAudioDevicesAdded(eklenen: Array<out AudioDeviceInfo>?) { yoklamaYap("aygit_degisti") }
                override fun onAudioDevicesRemoved(cikan: Array<out AudioDeviceInfo>?) { yoklamaYap("aygit_degisti") }
            }, ana)
        } catch (e: Exception) { Gunluk.yaz("ses aygıtları dinlenemiyor: ${e.javaClass.simpleName}") }
        try {
            registerReceiver(object : BroadcastReceiver() {
                override fun onReceive(c: Context?, i: Intent?) { yoklamaYap("usb_degisti") }
            }, IntentFilter().apply { addAction(UsbManager.ACTION_USB_DEVICE_ATTACHED); addAction(UsbManager.ACTION_USB_DEVICE_DETACHED) })
        } catch (e: Exception) { Gunluk.yaz("USB dinlenemiyor: ${e.javaClass.simpleName}") }
        try {
            getSystemService(CameraManager::class.java)?.registerAvailabilityCallback(object : CameraManager.AvailabilityCallback() {
                override fun onCameraAvailable(id: String) { yoklamaYap("kamera_degisti") }
                override fun onCameraUnavailable(id: String) { yoklamaYap("kamera_degisti") }
            }, ana)
        } catch (e: Exception) { Gunluk.yaz("kameralar dinlenemiyor: ${e.javaClass.simpleName}") }
    }

    /** Yerel vekil (ilk istekte açılır; süreç boyunca aynı önek ve port). */
    fun vekil(): Vekil {
        vekil0?.let { return it }
        synchronized(this) {
            vekil0?.let { return it }
            val v = Vekil(
                kaynak = { yenile -> ajan.masaBileti(yenile) },
                istemci = http,
                gunluk = Gunluk::yaz,
                yerel = YerelKaynak { ad -> yerelDosya(ad) },
            )
            vekil0 = v
            return v
        }
    }

    /** Tanı sayfası APK'nın içinden (assets/tani/); yalnız bilinen adlar. */
    private fun yerelDosya(ad: String): Pair<ByteArray, String>? {
        val tur = when (ad) {
            "tani.html" -> "text/html; charset=utf-8"
            "tani.js" -> "text/javascript; charset=utf-8"
            else -> return null
        }
        return try { assets.open("tani/$ad").use { it.readBytes() } to tur } catch (e: Exception) { null }
    }

    fun bilgiJson(): JSONObject = bilgi.bilgi(keystore, sayfaDurumu, kimlik.tani(), ekranAcik, gorunenEtkinlik > 0, arkaPlanSes.bagli, sonYoklama)

    /** Maestro sayfası görünmüyorken (Ana ekran, başka uygulama, uygulamanın kendi Tanı/eşleştirme ekranı)
     *  ses yerli istemciden çalar; sayfa görünürken sayfadan. Tanı da buna dahildir: altındaki sayfa kapandığından yerli
     *  istemci bağlanmazsa panel televizyonu 10 sn sonra kopmuş sayar, sesi ve dinlemeyi geri alır. */
    private fun arkaPlanGuncelle() {
        if (anaSayfa == 0 && kimlik.ajanId() != null) arkaPlanSes.baslat() else arkaPlanSes.durdur()
        bilgiPlanla()
    }

    /** AnaEtkinlik sayfasını açtı / kapattı (onStart / onStop). */
    fun anaSayfaGorunur(v: Boolean) {
        anaSayfa = maxOf(0, anaSayfa + if (v) 1 else -1)
        kamera.onde(anaSayfa > 0)                        // TV ikinci aşama: kamera yalnız Maestro sayfası öndeyken
        arkaPlanGuncelle()
    }

    /** Maestro sayfası (AnaEtkinlik) göründü/gizlendi: dinleme yalnız sayfa öndeyken (ya da panel arka planda izin verdiyse). */
    fun anaGorunurluk(gorunur: Boolean) {
        anaGorunur = maxOf(0, anaGorunur + if (gorunur) 1 else -1)
        if (kimlik.ajanId() != null) dinleyici.baslat()
        dinleyici.onde(anaGorunur > 0)
    }

    /** Arka planda nöbet açıksa (panelin izniyle) ön plan servisi kamera türünü alır (TV ikinci aşama). */
    private fun servisKamera(acik: Boolean) {
        try {
            startForegroundService(android.content.Intent(this, AjanServisi::class.java).putExtra(AjanServisi.KAMERA, acik))
        } catch (e: Exception) { Gunluk.yaz("servis güncellenemedi: ${e.javaClass.simpleName}") }
    }

    /** Kamera ve nöbet durumu (sayfanın göstergesi; görüntü yok). */
    fun kameraDurumuJson(): String = kamera.durumJson()

    /** Arka planda dinleme açıkken kalıcı bildirim "mikrofon açık" der ve ön plan servisi mikrofon türünü alır. */
    private fun servisMikrofon(acik: Boolean) {
        try {
            startForegroundService(android.content.Intent(this, AjanServisi::class.java).putExtra(AjanServisi.MIKROFON, acik))
        } catch (e: Exception) { Gunluk.yaz("servis güncellenemedi: ${e.javaClass.simpleName}") }
    }

    private inner class GorunurlukIzleyici : ActivityLifecycleCallbacks {
        // on_planda (bilgi.android): uygulamanın herhangi bir etkinliği görünür. Arka plan sesi ise yalnız sayfaya bağlıdır
        // (anaSayfaGorunur): etkinlik başlarken burada çağrılsaydı Ana'nın her açılışında yerli istemci bir an bağlanırdı.
        override fun onActivityStarted(a: Activity) { gorunenEtkinlik++; bilgiPlanla() }
        override fun onActivityStopped(a: Activity) { gorunenEtkinlik = maxOf(0, gorunenEtkinlik - 1); bilgiPlanla() }
        override fun onActivityCreated(a: Activity, b: Bundle?) {}
        override fun onActivityResumed(a: Activity) {}
        override fun onActivityPaused(a: Activity) {}
        override fun onActivitySaveInstanceState(a: Activity, b: Bundle) {}
        override fun onActivityDestroyed(a: Activity) {}
    }

    /** Ağ geri gelince kopmuş bağlantı bekleme süresini beklemeden yeniden denenir. */
    private fun agDinle() {
        try {
            getSystemService(ConnectivityManager::class.java)?.registerDefaultNetworkCallback(object : ConnectivityManager.NetworkCallback() {
                override fun onAvailable(network: Network) { ajan.simdiDene() }
            })
        } catch (e: Exception) { Gunluk.yaz("ağ dinlenemiyor: ${e.javaClass.simpleName}") }
    }

    /** Sayfa ve tanı durumu değişince merkeze bilgi (3 sn birleştirme). */
    private fun bilgiPlanla() {
        synchronized(this) { if (bilgiBekliyor) return; bilgiBekliyor = true }
        ana.postDelayed({
            synchronized(this) { bilgiBekliyor = false }
            Thread({ ajan.bilgiGonder() }, "maestro-bilgi").start()
        }, 3000)
    }

    fun sayfaDurumuAl(json: String) {
        if (json.length > 4096) return
        try { JSONObject(json) } catch (e: Exception) { return }
        if (json == sayfaDurumu) return
        sayfaDurumu = json
        Gunluk.yaz("sayfa durumu: ${json.take(200)}")
        bilgiPlanla()
    }

    fun taniAl(json: String) {
        if (json.length > 16384) return
        try { JSONObject(json) } catch (e: Exception) { return }
        kimlik.taniYaz(json)
        Gunluk.yaz("tanı sonucu kaydedildi (${json.length} bayt)")
        bilgiPlanla()
    }

    /** Sayfaların ve tanı ekranının okuduğu durum (gizli değer yok: belirteç, bilet ve önek yazılmaz). */
    fun durumJson(): String {
        val k: Kimlik? = kimlik.oku()
        val v = vekil0?.durum()
        val o = JSONObject()
            .put("surum", surum).put("surum_kodu", BuildConfig.VERSION_CODE).put("derleme", derleme)
            .put("kayitli", k != null).put("bozuk", kimlik.bozukMu())
            .put("durum", ajan.durum.name.lowercase())
            .put("son_hata", ajan.sonHata)
            .put("bilet_hata", v?.biletHata ?: "")
            .put("deneme_imzasi", BuildConfig.DENEME_IMZASI)
        if (k != null) {
            o.put("ajan_id", k.ajanId).put("ad", k.ad).put("merkez", k.merkez).put("kimlik_durumu", k.durum)
        }
        ajan.izinler?.let { o.put("izinler", JSONObject().put("masa", it.masa).put("dinleme", it.dinleme).put("el", it.el)) }
        if (v != null) o.put("vekil", JSONObject().put("bilet_var", v.biletVar).put("bilet_kalan_sn", v.biletKalanSn)
            .put("ws", v.ws).put("istek", v.istek).put("reddedilen", v.reddedilen).put("son_hata", v.sonHata))
        o.put("sunucu_surum", ajan.sunucuSurum)
        return o.toString()
    }

    /** Yeni kimlik (eşleştirme): eski bağlantı kapanır, vekilin bileti unutulur. */
    fun kimlikKaydet(k: Kimlik) {
        kimlik.yaz(k)
        vekil0?.biletiUnut()
        ajan.yenidenBaglan()
        dinleyici.durdur(); dinleyici.baslat()
        kamera.durdur(); kamera.baslat()
        Gunluk.yaz("eşleştirildi: ${k.ajanId} (${k.ad})")
    }

    /** Ekran kapanınca bağlantı sürer, "ekran kapalı" bilgi ile bildirilir; açılınca bildirilir, kopuksa hemen yeniden
     *  bağlanılır ve görünür sayfa tazelenir. Sistem kapanırken veda: kapanis. */
    private fun ekranDinle() {
        val f = IntentFilter().apply {
            addAction(Intent.ACTION_SCREEN_OFF); addAction(Intent.ACTION_SCREEN_ON); addAction(Intent.ACTION_SHUTDOWN)
        }
        registerReceiver(object : BroadcastReceiver() {
            override fun onReceive(c: Context?, i: Intent?) {
                when (i?.action) {
                    Intent.ACTION_SCREEN_OFF -> { ekranAcik = false; Gunluk.yaz("ekran kapandı (bağlantı sürüyor)"); bilgiPlanla(); dinleyici.guncelle(); kamera.guncelle() }
                    Intent.ACTION_SCREEN_ON -> {
                        ekranAcik = true; Gunluk.yaz("ekran açıldı"); ajan.simdiDene(); bilgiPlanla(); dinleyici.guncelle(); kamera.guncelle()
                        for (f in ekranAcildi) try { f() } catch (e: Exception) {}
                    }
                    Intent.ACTION_SHUTDOWN -> ajan.ayril(Protokol.VEDA_KAPANIS, 0)
                }
            }
        }, f)
    }

    companion object {
        /** Düzenli aygıt yoklaması aralığı (USB ve kamera değişimi her zaman olay olarak gelmeyebilir; izin geri alınabilir). */
        const val YOKLAMA_ARALIK_MS = 10 * 60 * 1000L
    }
}
