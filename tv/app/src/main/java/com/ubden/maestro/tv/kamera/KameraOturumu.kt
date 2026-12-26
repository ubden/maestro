package com.ubden.maestro.tv.kamera

import android.Manifest
import android.annotation.SuppressLint
import android.content.Context
import android.content.pm.PackageManager
import android.graphics.ImageFormat
import android.hardware.camera2.CameraCaptureSession
import android.hardware.camera2.CameraCharacteristics
import android.hardware.camera2.CameraDevice
import android.hardware.camera2.CameraManager
import android.hardware.camera2.CaptureRequest
import android.media.ImageReader
import android.os.Handler
import android.os.HandlerThread
import android.os.SystemClock
import android.util.Range
import android.util.Size

/**
 * Yerli Camera2 oturumu (WebView değil). Fire OS 8, USB web kamerasını Camera2'de harici kamera olarak
 * gösterir. Harici kamera varsa o seçilir; YUV_420_888 çıktı
 * isteğe en yakın boyutta (varsayılan 1280x720). Otomatik pozlamanın kare hızı aralığı düşük tutulur (USB bant genişliği ve
 * işlemci). Kareler kameranın iş parçacığında NV21'e ve küçük parlaklık ızgarasına çevrilip dinleyiciye verilir, görüntü
 * hemen bırakılır; dinleyici en çok `aralikMs`'de bir kare alır (arası atılır). Ses YOK (yalnız görüntü).
 */
class KameraOturumu(private val baglam: Context, private val gunluk: (String) -> Unit) {
    class Bilgi(val kimlik: String, val genislik: Int, val yukseklik: Int, val harici: Boolean)

    class Kare(val nv21: ByteArray, val genislik: Int, val yukseklik: Int, val luma: ByteArray, val lumaG: Int, val lumaY: Int, val anMs: Long)

    interface Dinleyici {
        fun acildi(b: Bilgi)
        fun kare(k: Kare)
        fun hata(neden: String)
    }

    private var is_: HandlerThread? = null
    private var h: Handler? = null
    private var cihaz: CameraDevice? = null
    private var oturum: CameraCaptureSession? = null
    private var okuyucu: ImageReader? = null
    @Volatile private var nesil = 0
    @Volatile var aralikMs = 333L
    @Volatile private var sonKare = 0L
    @Volatile var acik = false; private set

    fun izinVar() = baglam.checkSelfPermission(Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED

    /** Kamera açılır (zaten açıksa yalnız aralık değişir). false: hemen açılamadı (neden dinleyiciye). */
    @SuppressLint("MissingPermission")
    fun ac(istenenG: Int, istenenY: Int, aralik: Long, d: Dinleyici): Boolean {
        aralikMs = aralik
        if (acik) return true
        if (!izinVar()) { d.hata("kamera_izni_yok"); return false }
        val cm = baglam.getSystemService(CameraManager::class.java) ?: run { d.hata("kamera_yok"); return false }
        val ids = try { cm.cameraIdList.toList() } catch (e: Exception) { emptyList() }
        if (ids.isEmpty()) { d.hata("kamera_yok"); return false }
        val yon = { id: String -> try { cm.getCameraCharacteristics(id).get(CameraCharacteristics.LENS_FACING) } catch (e: Exception) { null } }
        val id = ids.firstOrNull { yon(it) == CameraCharacteristics.LENS_FACING_EXTERNAL } ?: ids.first()
        val oz = try { cm.getCameraCharacteristics(id) } catch (e: Exception) { d.hata("kamera_okunamadi"); return false }
        val boyutlar = (oz.get(CameraCharacteristics.SCALER_STREAM_CONFIGURATION_MAP)?.getOutputSizes(ImageFormat.YUV_420_888)
            ?: emptyArray<Size>()).map { it.width to it.height }
        val (g, y) = GoruntuIsleme.boyutSec(boyutlar, istenenG, istenenY) ?: (640 to 480)
        val fpsAraligi = oz.get(CameraCharacteristics.CONTROL_AE_AVAILABLE_TARGET_FPS_RANGES)
            ?.filter { it.upper >= 10 }?.minWithOrNull(compareBy<Range<Int>> { it.upper }.thenBy { it.lower })
        val benim = ++nesil
        val t = HandlerThread("maestro-kamera").apply { start() }
        val hh = Handler(t.looper)
        is_ = t; h = hh
        val r = ImageReader.newInstance(g, y, ImageFormat.YUV_420_888, 2)
        okuyucu = r
        acik = true
        sonKare = 0L
        r.setOnImageAvailableListener({ rr ->
            val img = try { rr.acquireLatestImage() } catch (e: Exception) { null } ?: return@setOnImageAvailableListener
            try {
                val an = SystemClock.elapsedRealtime()
                if (benim != nesil || an - sonKare < aralikMs) return@setOnImageAvailableListener
                sonKare = an
                val p = img.planes
                val gg = img.width and 1.inv()
                val yy = img.height and 1.inv()
                val nv = GoruntuIsleme.nv21(gg, yy, p[0].buffer, p[0].rowStride, p[0].pixelStride, p[1].buffer, p[2].buffer,
                    p[1].rowStride, p[1].pixelStride)
                val l = GoruntuIsleme.kucukLuma(p[0].buffer, p[0].rowStride, p[0].pixelStride, gg, yy, LUMA_G, LUMA_Y)
                img.close()
                d.kare(Kare(nv, gg, yy, l, LUMA_G, LUMA_Y, System.currentTimeMillis()))
            } catch (e: Exception) {
                gunluk("kamera karesi işlenemedi: ${e.javaClass.simpleName}")
            } finally {
                try { img.close() } catch (e: Exception) {}
            }
        }, hh)
        try {
            cm.openCamera(id, object : CameraDevice.StateCallback() {
                override fun onOpened(c: CameraDevice) {
                    if (benim != nesil) { c.close(); return }
                    cihaz = c
                    try {
                        @Suppress("DEPRECATION")
                        c.createCaptureSession(listOf(r.surface), object : CameraCaptureSession.StateCallback() {
                            override fun onConfigured(s: CameraCaptureSession) {
                                if (benim != nesil) { s.close(); return }
                                oturum = s
                                try {
                                    val ist = c.createCaptureRequest(CameraDevice.TEMPLATE_PREVIEW)
                                    ist.addTarget(r.surface)
                                    if (fpsAraligi != null) ist.set(CaptureRequest.CONTROL_AE_TARGET_FPS_RANGE, fpsAraligi)
                                    s.setRepeatingRequest(ist.build(), null, hh)
                                    gunluk("kamera açıldı: $id ${g}x$y${if (fpsAraligi != null) " ae $fpsAraligi" else ""}")
                                    d.acildi(Bilgi(id, g, y, oz.get(CameraCharacteristics.LENS_FACING) == CameraCharacteristics.LENS_FACING_EXTERNAL))
                                } catch (e: Exception) { kapatVeBildir(d, "kare_istegi") }
                            }
                            override fun onConfigureFailed(s: CameraCaptureSession) { kapatVeBildir(d, "oturum_kurulamadi") }
                        }, hh)
                    } catch (e: Exception) { kapatVeBildir(d, "oturum_kurulamadi") }
                }
                override fun onDisconnected(c: CameraDevice) { cihaz = c; kapatVeBildir(d, "kamera_koptu") }
                override fun onError(c: CameraDevice, hata: Int) { cihaz = c; kapatVeBildir(d, "kamera_hatasi_$hata") }
            }, hh)
        } catch (e: SecurityException) {
            kapat(); d.hata("kamera_izni_yok"); return false
        } catch (e: Exception) {
            kapat(); d.hata("kamera_acilamadi"); return false
        }
        return true
    }

    private fun kapatVeBildir(d: Dinleyici, neden: String) {
        if (!acik) return
        gunluk("kamera: $neden")
        kapat()
        d.hata(neden)
    }

    fun kapat() {
        if (!acik && cihaz == null) return
        acik = false
        nesil++
        val hh = h
        val s = oturum; val c = cihaz; val r = okuyucu; val t = is_
        oturum = null; cihaz = null; okuyucu = null; is_ = null; h = null
        val is0 = Runnable {
            try { s?.close() } catch (e: Exception) {}
            try { c?.close() } catch (e: Exception) {}
            try { r?.close() } catch (e: Exception) {}
            t?.quitSafely()
        }
        if (hh != null) hh.post(is0) else is0.run()
        gunluk("kamera kapandı")
    }

    companion object {
        const val LUMA_G = 160
        const val LUMA_Y = 90
    }
}
