package com.ubden.maestro.tv.yoklama

import android.Manifest
import android.annotation.SuppressLint
import android.content.Context
import android.content.pm.PackageManager
import android.graphics.ImageFormat
import android.hardware.camera2.CameraCaptureSession
import android.hardware.camera2.CameraCharacteristics
import android.hardware.camera2.CameraDevice
import android.hardware.camera2.CameraManager
import android.media.ImageReader
import android.os.Handler
import android.os.HandlerThread
import android.os.SystemClock
import android.util.Size
import com.ubden.maestro.tv.Gunluk
import com.ubden.maestro.tv.dinleme.MikrofonAyari
import com.ubden.maestro.tv.dinleme.SesYakalayici
import org.json.JSONObject
import java.time.Instant
import java.util.concurrent.atomic.AtomicBoolean
import java.util.concurrent.atomic.AtomicLong
import java.util.concurrent.atomic.AtomicReference

/**
 * "Mikrofonu dene" (Tanı ekranı, kumandayla): televizyonun mikrofonu KUMANDANIN mikrofon tuşudur. Kayıt
 * dinlemeyle aynı ayarla ([SesYakalayici], [MikrofonAyari]) açılır; kullanıcı 10 sn içinde tuşa basılı tutup konuşur. YALNIZ
 * ölçer: tuşa basana dek geçen süre, basılı kalma süresi, ilk okumanın büyüklüğü (aygıtın tuştan önce biriktirdiği ses),
 * gelen sesin basılı süreye oranı (akış), tepe düzey ve bırakmanın nasıl anlaşıldığı (veri kesildi / sıfıra düştü). Ses
 * saklanmaz ve gönderilmez. Arka plan iş parçacığında çağrılır (bloklar); asıl dinleme o sürede durur (çağıran duraklatır).
 */
class MikrofonDenemesi(private val baglam: Context) {
    private fun izinli() = baglam.checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED

    fun olc(ilerleme: (String, JSONObject) -> Unit = { _, _ -> }): JSONObject {
        val o = JSONObject().put("zaman", Instant.now().toString()).put("ayar", MikrofonAyari.AD)
        if (!izinli()) return o.put("sonuc", "izin_yok").put("hata", "mikrofon izni yok")
        val bas = SystemClock.elapsedRealtime()
        val basildi = AtomicLong(-1)
        val bitis = AtomicReference<JSONObject?>(null)
        val kare = AtomicLong(0)
        val ilk = AtomicLong(-1)
        val hata = AtomicReference<String?>(null)
        val y = SesYakalayici(baglam) { Gunluk.yaz(it) }
        val h = y.baslat(object : SesYakalayici.Alici {
            override fun basildi(ilkParca: Int) {
                basildi.compareAndSet(-1, SystemClock.elapsedRealtime())
                ilk.compareAndSet(-1, ilkParca.toLong())
                ilerleme("mikrofon_basildi", JSONObject())
            }
            override fun kare(pcm: ShortArray, n: Int) { kare.incrementAndGet() }
            override fun birakildi(neden: String, sureMs: Long, tepeDbfs: Double?) {
                bitis.compareAndSet(null, JSONObject().put("bitis", neden).put("sure_ms", sureMs).apply { tepeDbfs?.let { put("tepe_dbfs", it) } })
            }
            override fun duzey(tepeDbfs: Double?) { ilerleme("mikrofon_duzey", JSONObject().apply { tepeDbfs?.let { put("tepe_dbfs", it) } }) }
            override fun hata(neden: String, izin: Boolean) { hata.compareAndSet(null, neden) }
        })
        if (h != null) return o.put("sonuc", if (h == "izin_yok") "izin_yok" else "hata").put("hata", h)
        o.put("aygit", y.aygit)
        ilerleme("mikrofon_bekliyor", JSONObject().put("metin", "Kumandanın mikrofon tuşuna basılı tutup bir cümle söyleyin (10 sn)"))
        try {
            while (true) {
                Thread.sleep(50)
                val an = SystemClock.elapsedRealtime()
                if (bitis.get() != null || hata.get() != null) break
                val b = basildi.get()
                if (b < 0 && an - bas > BEKLE_MS) break
                if (b >= 0 && an - b > EN_UZUN_MS) break
            }
        } catch (e: InterruptedException) {
        } finally {
            y.durdur()
        }
        hata.get()?.let { return o.put("sonuc", "hata").put("hata", it) }
        val b = basildi.get()
        if (b < 0) return o.put("sonuc", "tus_basilmadi").put("hata", "${BEKLE_MS / 1000} sn içinde mikrofon tuşundan ses gelmedi")
        o.put("bekleme_ms", b - bas).put("ilk_parca", ilk.get())
        val bt = bitis.get() ?: JSONObject().put("bitis", "sure_doldu").put("sure_ms", SystemClock.elapsedRealtime() - b)
        for (k in bt.keys()) o.put(k, bt.get(k))
        val sure = bt.optLong("sure_ms")
        val sesMs = kare.get() * SesYakalayici.KARE * 1000 / 16000
        if (sure > 0) o.put("akis_yuzde", minOf(100L, sesMs * 100 / sure))
        o.put("ses_ms", sesMs)
        o.put("sonuc", when { sure < 300 -> "kisa"; !bt.has("tepe_dbfs") -> "sessiz"; else -> "tamam" })
        return o
    }

    companion object {
        const val BEKLE_MS = 10_000L
        const val EN_UZUN_MS = 15_000L
    }
}

/**
 * Elle başlatılan kamera denemesi (Tanı ekranında "Kamerayı dene"). CAMERA izni verildiyse Camera2 ile
 * (harici kamera varsa o) birkaç kare açar, pozlama otursun diye 6. kareyi (en geç 4 sn) ölçer: çözünürlük ve Y düzleminin
 * ortalama parlaklığı. Görüntü saklanmaz ve gönderilmez; kamera hemen kapanır. Kamera listesi boşsa (USB kamera takılı olsa da
 * Android onu kamera olarak görmüyorsa) bunu açıkça söyler. Sonuç `bitti` ile kameranın iş parçacığından döner.
 */
class KameraDenemesi(private val baglam: Context) {
    @SuppressLint("MissingPermission")
    fun dene(bitti: (JSONObject) -> Unit) {
        val o = JSONObject().put("zaman", Instant.now().toString())
        if (baglam.checkSelfPermission(Manifest.permission.CAMERA) != PackageManager.PERMISSION_GRANTED) {
            bitti(o.put("sonuc", "izin_yok").put("hata", "kamera izni yok")); return
        }
        val cm = baglam.getSystemService(CameraManager::class.java)
        val ids: List<String> = try { cm?.cameraIdList?.toList() ?: emptyList() } catch (e: Exception) { emptyList() }
        if (cm == null || ids.isEmpty()) {
            bitti(o.put("sonuc", "kamera_yok").put("hata", "Camera2 listesi boş: Android bu USB kamerayı kamera olarak görmüyor " +
                "(harici kamera desteği yok)")); return
        }
        val yon = { id: String -> try { cm.getCameraCharacteristics(id).get(CameraCharacteristics.LENS_FACING) } catch (e: Exception) { null } }
        val id = ids.firstOrNull { yon(it) == CameraCharacteristics.LENS_FACING_EXTERNAL } ?: ids.first()
        val boyutlar: List<Pair<Int, Int>> = try {
            (cm.getCameraCharacteristics(id).get(CameraCharacteristics.SCALER_STREAM_CONFIGURATION_MAP)
                ?.getOutputSizes(ImageFormat.YUV_420_888) ?: emptyArray<Size>()).map { it.width to it.height }
        } catch (e: Exception) { emptyList() }
        o.put("kimlik", id).put("yon", YoklamaBicim.kameraYonu(yon(id)))
        YoklamaBicim.enBuyukBoyut(boyutlar)?.let { o.put("en_buyuk", "${it.first}x${it.second}") }
        val (gen, yuk) = YoklamaBicim.calismaBoyutu(boyutlar) ?: (640 to 480)

        val is_ = HandlerThread("maestro-kamera").apply { start() }
        val h = Handler(is_.looper)
        val okuyucu = ImageReader.newInstance(gen, yuk, ImageFormat.YUV_420_888, 2)
        var cihaz: CameraDevice? = null
        var oturum: CameraCaptureSession? = null
        val bitti1 = AtomicBoolean(false)
        var kare = 0
        val t0 = SystemClock.elapsedRealtime()
        fun kapat(sonuc: JSONObject) {
            if (!bitti1.compareAndSet(false, true)) return
            try { oturum?.close() } catch (e: Exception) {}
            try { cihaz?.close() } catch (e: Exception) {}
            try { okuyucu.close() } catch (e: Exception) {}
            is_.quitSafely()
            sonuc.put("sure_ms", SystemClock.elapsedRealtime() - t0)
            bitti(sonuc)
        }
        h.postDelayed({ kapat(o.put("sonuc", "hata").put("hata", if (kare == 0) "8 sn'de hiç kare gelmedi" else "zaman aşımı")) }, 8000)
        okuyucu.setOnImageAvailableListener({ r ->
            val img = try { r.acquireLatestImage() } catch (e: Exception) { null }
            if (img != null) {
                try {
                    kare++
                    if (!bitti1.get() && (kare >= 6 || SystemClock.elapsedRealtime() - t0 > 4000)) {
                        val p = img.planes[0]
                        o.put("cozunurluk", "${img.width}x${img.height}").put("kare", kare)
                            .put("parlaklik_yuzde", YoklamaBicim.ortalamaParlaklik(p.buffer, img.width, img.height, p.rowStride, p.pixelStride))
                            .put("sonuc", "tamam")
                        img.close()
                        kapat(o)
                    }
                } catch (e: Exception) {
                    kapat(o.put("sonuc", "hata").put("hata", "kare okunamadı: ${e.javaClass.simpleName}"))
                } finally {
                    try { img.close() } catch (e: Exception) {}
                }
            }
        }, h)
        try {
            cm.openCamera(id, object : CameraDevice.StateCallback() {
                @Suppress("DEPRECATION")
                override fun onOpened(d: CameraDevice) {
                    cihaz = d
                    try {
                        d.createCaptureSession(listOf(okuyucu.surface), object : CameraCaptureSession.StateCallback() {
                            override fun onConfigured(s: CameraCaptureSession) {
                                oturum = s
                                try {
                                    val istek = d.createCaptureRequest(CameraDevice.TEMPLATE_PREVIEW)
                                    istek.addTarget(okuyucu.surface)
                                    s.setRepeatingRequest(istek.build(), null, h)
                                } catch (e: Exception) {
                                    kapat(o.put("sonuc", "hata").put("hata", "kare isteği: ${e.javaClass.simpleName}"))
                                }
                            }

                            override fun onConfigureFailed(s: CameraCaptureSession) {
                                kapat(o.put("sonuc", "hata").put("hata", "kamera oturumu kurulamadı"))
                            }
                        }, h)
                    } catch (e: Exception) {
                        kapat(o.put("sonuc", "hata").put("hata", "oturum: ${e.javaClass.simpleName}"))
                    }
                }

                override fun onDisconnected(d: CameraDevice) {
                    cihaz = d
                    kapat(o.put("sonuc", "hata").put("hata", "kamera bağlantısı koptu"))
                }

                override fun onError(d: CameraDevice, hata: Int) {
                    cihaz = d
                    kapat(o.put("sonuc", "hata").put("hata", YoklamaBicim.kameraHatasi(hata)))
                }
            }, h)
        } catch (e: SecurityException) {
            kapat(o.put("sonuc", "izin_yok").put("hata", "izin verilmedi ya da geri alındı"))
        } catch (e: Exception) {
            kapat(o.put("sonuc", "hata").put("hata", "${e.javaClass.simpleName}: ${e.message?.take(100) ?: ""}"))
        }
    }
}
