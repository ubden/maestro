package com.ubden.maestro.tv.yoklama

import android.Manifest
import android.content.Context
import android.content.pm.PackageManager
import android.graphics.ImageFormat
import android.hardware.camera2.CameraCharacteristics
import android.hardware.camera2.CameraManager
import android.hardware.usb.UsbManager
import android.media.AudioManager
import android.media.audiofx.AcousticEchoCanceler
import android.media.audiofx.AutomaticGainControl
import android.media.audiofx.NoiseSuppressor
import android.util.Size
import org.json.JSONArray
import org.json.JSONObject
import java.time.Instant

/**
 * İzin gerektirmeyen aygıt yoklaması: televizyonda (ör. USB kamera takılınca) hangi mikrofon ve kameralar
 * görünüyor. YALNIZ OKUR, hiçbir özellik açılmaz: ses giriş aygıtları
 * (AudioManager), kameralar (Camera2 listesi ve özellikleri), takılı USB aygıtları (UsbManager), sistem özellikleri
 * (PackageManager) ve mikrofon/kamera izninin durumu. İzin isteyen bir okuma olursa "izin gerekir" yazılır.
 * Sonuç merkeze bilgi.android.yoklama ile gider (MaestroUygulamasi.yoklamaYap).
 */
class AygitYoklamasi(private val baglam: Context) {
    fun yokla(neden: String): JSONObject {
        val o = JSONObject().put("zaman", Instant.now().toString()).put("neden", neden)
        o.put("ozellikler", ozellikler())
        o.put("ses_girisleri", sesGirisleri())
        o.put("ses_isleme", sesIsleme())
        kameralar(o)
        o.put("usb", usb())
        o.put("izinler", izinler())
        return o
    }

    private fun ozellikler(): JSONObject {
        val pm = baglam.packageManager
        val o = JSONObject()
        for ((ad, oz) in listOf("mikrofon" to PackageManager.FEATURE_MICROPHONE, "kamera" to PackageManager.FEATURE_CAMERA_ANY,
                "kamera_harici" to PackageManager.FEATURE_CAMERA_EXTERNAL, "usb_host" to PackageManager.FEATURE_USB_HOST)) {
            o.put(ad, try { pm.hasSystemFeature(oz) } catch (e: Exception) { false })
        }
        return o
    }

    private fun sesGirisleri(): JSONArray {
        val d = JSONArray()
        val am = baglam.getSystemService(AudioManager::class.java) ?: return d
        val liste = try { am.getDevices(AudioManager.GET_DEVICES_INPUTS) } catch (e: Exception) {
            return d.put(JSONObject().put("hata", e.javaClass.simpleName))
        }
        for (a in liste) {
            val g = JSONObject().put("tur", YoklamaBicim.sesTuru(a.type)).put("tur_kodu", a.type)
                .put("ad", a.productName?.toString()?.take(60) ?: "").put("usb", YoklamaBicim.usbMu(a.type)).put("kimlik", a.id)
            if (a.sampleRates.isNotEmpty()) g.put("hizlar", JSONArray(a.sampleRates.toList()))
            if (a.channelCounts.isNotEmpty()) g.put("kanallar", JSONArray(a.channelCounts.toList()))
            try { a.address?.takeIf { it.isNotEmpty() }?.let { g.put("adres", it.take(40)) } } catch (e: Exception) {}
            d.put(g)
        }
        return d
    }

    /** Android'in ses işleme etkileri bu cihazda var mı (izinsiz; dinlemenin yankı gidericisi AEC'dir). */
    private fun sesIsleme(): JSONObject {
        fun var_(f: () -> Boolean) = try { f() } catch (e: Exception) { false }
        return JSONObject().put("aec", var_ { AcousticEchoCanceler.isAvailable() }).put("ns", var_ { NoiseSuppressor.isAvailable() })
            .put("agc", var_ { AutomaticGainControl.isAvailable() })
    }

    private fun kameralar(o: JSONObject) {
        val l = JSONArray()
        try {
            val cm = baglam.getSystemService(CameraManager::class.java)
            if (cm == null) {
                o.put("kamera_hata", "CameraManager yok")
            } else {
                for (id in cm.cameraIdList) {
                    val k = JSONObject().put("kimlik", id)
                    try {
                        val c = cm.getCameraCharacteristics(id)
                        k.put("yon", YoklamaBicim.kameraYonu(c.get(CameraCharacteristics.LENS_FACING)))
                        c.get(CameraCharacteristics.INFO_SUPPORTED_HARDWARE_LEVEL)?.let { k.put("duzey", YoklamaBicim.kameraDuzeyi(it)) }
                        c.get(CameraCharacteristics.SCALER_STREAM_CONFIGURATION_MAP)?.let { m ->
                            val boy = (m.getOutputSizes(ImageFormat.YUV_420_888) ?: emptyArray<Size>()).map { it.width to it.height }
                            YoklamaBicim.enBuyukBoyut(boy)?.let { k.put("en_buyuk", "${it.first}x${it.second}") }
                            k.put("boyut_sayisi", boy.size)
                        }
                        c.get(CameraCharacteristics.CONTROL_AE_AVAILABLE_TARGET_FPS_RANGES)?.let { r ->
                            r.maxOfOrNull { it.upper }?.let { k.put("fps_en_cok", it) }
                        }
                    } catch (e: SecurityException) {
                        k.put("hata", "izin gerekir")
                    } catch (e: Exception) {
                        k.put("hata", e.javaClass.simpleName)
                    }
                    l.put(k)
                }
            }
        } catch (e: SecurityException) {
            o.put("kamera_hata", "izin gerekir")
        } catch (e: Exception) {
            o.put("kamera_hata", "${e.javaClass.simpleName}: ${e.message?.take(80) ?: ""}")
        }
        o.put("kameralar", l)
    }

    private fun usb(): JSONArray {
        val d = JSONArray()
        val um = baglam.getSystemService(UsbManager::class.java) ?: return d
        val liste = try { um.deviceList } catch (e: Exception) { return d.put(JSONObject().put("hata", e.javaClass.simpleName)) }
        for (u in liste.values) {
            val g = JSONObject().put("vid", YoklamaBicim.onaltilik(u.vendorId)).put("pid", YoklamaBicim.onaltilik(u.productId))
                .put("yol", u.deviceName)
            val siniflar = linkedSetOf<String>()
            if (u.deviceClass != 0 && u.deviceClass != 0xEF) siniflar.add(YoklamaBicim.usbSinifi(u.deviceClass))
            for (i in 0 until u.interfaceCount) siniflar.add(YoklamaBicim.usbSinifi(u.getInterface(i).interfaceClass))
            g.put("siniflar", JSONArray(siniflar.toList()))
            try { u.manufacturerName?.let { g.put("uretici", it.take(60)) } } catch (e: SecurityException) { g.put("uretici_hata", "izin gerekir") } catch (e: Exception) {}
            try { u.productName?.let { g.put("urun", it.take(60)) } } catch (e: SecurityException) { g.put("urun_hata", "izin gerekir") } catch (e: Exception) {}
            d.put(g)
        }
        return d
    }

    private fun izinler(): JSONObject = JSONObject()
        .put("mikrofon", izin(Manifest.permission.RECORD_AUDIO))
        .put("kamera", izin(Manifest.permission.CAMERA))

    private fun izin(ad: String) = if (baglam.checkSelfPermission(ad) == PackageManager.PERMISSION_GRANTED) "verildi" else "verilmedi"
}

/** Elle başlatılan denemelerin son sonuçları (mikrofon, kamera, WebView): yalnız ölçüm sayıları, ses ve görüntü yok. */
class YoklamaDeposu(baglam: Context) {
    private val tercih = baglam.getSharedPreferences("maestro_yoklama", Context.MODE_PRIVATE)

    fun yaz(ad: String, o: JSONObject) { tercih.edit().putString(ad, o.toString()).apply() }

    fun oku(ad: String): JSONObject? = tercih.getString(ad, null)?.let { try { JSONObject(it) } catch (e: Exception) { null } }

    /** WebView sonucu parça parça gelir (aygıt listesi, mikrofon denemesi): öncekinin üstüne eklenir. */
    fun birlestir(ad: String, o: JSONObject) {
        val k = oku(ad) ?: JSONObject()
        for (a in o.keys()) k.put(a, o.get(a))
        yaz(ad, k)
    }
}
