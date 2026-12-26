package com.ubden.maestro.tv.yoklama

import org.json.JSONArray
import org.json.JSONObject
import java.nio.ByteBuffer
import kotlin.math.log10
import kotlin.math.sqrt

/**
 * Aygıt yoklamasının saf kuralları (birim sınamalı): ses aygıtı ve USB sınıfı adları, kamera yönü ve düzeyi,
 * ses düzeyi (dBFS), kameranın Y düzleminden ortalama parlaklık, boyut seçimi, merkeze giden JSON'un sınırı. Android sınıfı
 * kullanmaz: AudioDeviceInfo.TYPE_*, CameraMetadata.* değerleri sayı olarak (API 30) yazılıdır.
 */
object YoklamaBicim {
    /** bilgi.android.yoklama için üst sınır (kodlanmış JSON, bayt; protokol.AndroidYoklamaSiniri). */
    const val SINIR = 8 * 1024

    /** Elle başlatılan denemelerin depodaki ve yoklamadaki adları. */
    val DENEMELER = listOf("mikrofon_denemesi", "kamera_denemesi")

    /** AudioDeviceInfo.TYPE_* → kısa Türkçe ad. */
    fun sesTuru(t: Int): String = when (t) {
        1 -> "ahize"
        2 -> "yerleşik hoparlör"
        3 -> "kablolu kulaklık (mikrofonlu)"
        4 -> "kablolu kulaklık"
        5 -> "analog hat"
        6 -> "dijital hat"
        7 -> "Bluetooth (SCO)"
        8 -> "Bluetooth (A2DP)"
        9 -> "HDMI"
        10 -> "HDMI ARC"
        11 -> "USB aygıtı"
        12 -> "USB aksesuarı"
        13 -> "yuva"
        14 -> "FM"
        15 -> "yerleşik mikrofon"
        16 -> "FM alıcısı"
        17 -> "TV alıcısı"
        18 -> "telefon hattı"
        19 -> "yardımcı hat"
        20 -> "IP"
        21 -> "veri yolu"
        22 -> "USB kulaklık"
        23 -> "işitme cihazı"
        24 -> "yerleşik hoparlör (güvenli)"
        25 -> "sistem karışımı"
        26 -> "BLE kulaklık"
        27 -> "BLE hoparlör"
        28 -> "yankı referansı"
        29 -> "HDMI eARC"
        else -> "tür $t"
    }

    /** USB üzerinden gelen ses aygıtı mı (TYPE_USB_DEVICE, TYPE_USB_ACCESSORY, TYPE_USB_HEADSET). */
    fun usbMu(t: Int) = t == 11 || t == 12 || t == 22

    /** USB sınıf kodu (aygıt ya da arayüz) → ad. */
    fun usbSinifi(c: Int): String = when (c) {
        0x01 -> "ses"
        0x02 -> "iletişim"
        0x03 -> "HID"
        0x06 -> "görüntü (PTP)"
        0x07 -> "yazıcı"
        0x08 -> "depolama"
        0x09 -> "hub"
        0x0A -> "iletişim verisi"
        0x0B -> "akıllı kart"
        0x0E -> "video"
        0x10 -> "ses/video"
        0xE0 -> "kablosuz"
        0xEF -> "çok işlevli"
        0xFE -> "uygulamaya özel"
        0xFF -> "üreticiye özel"
        else -> "sınıf 0x%02x".format(c)
    }

    fun onaltilik(v: Int): String = "%04x".format(v and 0xffff)

    /** CameraCharacteristics.LENS_FACING (0 ön, 1 arka, 2 harici). */
    fun kameraYonu(v: Int?): String = when (v) {
        0 -> "ön"
        1 -> "arka"
        2 -> "harici"
        else -> "bilinmiyor"
    }

    /** INFO_SUPPORTED_HARDWARE_LEVEL (0 LIMITED, 1 FULL, 2 LEGACY, 3 LEVEL_3, 4 EXTERNAL). */
    fun kameraDuzeyi(v: Int): String = when (v) {
        0 -> "sınırlı"
        1 -> "tam"
        2 -> "eski"
        3 -> "düzey 3"
        4 -> "harici"
        else -> "düzey $v"
    }

    /** CameraDevice.StateCallback.ERROR_* → neden. */
    fun kameraHatasi(k: Int): String = when (k) {
        1 -> "kamera başka bir uygulamada açık"
        2 -> "çok fazla kamera açık"
        3 -> "sistem kamerayı kapattı (politika)"
        4 -> "kamera aygıt hatası"
        5 -> "kamera servisi hatası"
        else -> "kamera hatası $k"
    }

    /** Oran (0..1, tam ölçeğe göre) → dBFS (bir ondalık); sessiz (0) → null. */
    fun dbfs(oran: Double): Double? = if (oran <= 0.0 || oran.isNaN()) null else Math.round(20 * log10(minOf(oran, 1.0)) * 10) / 10.0

    /** 16 bit PCM ölçer: tepe, ortalama (RMS), sıfır örnek sayısı. Ses verisi tutulmaz, yalnız sayılar. */
    class SesOlcer {
        var tepe = 0; private set
        var sayi = 0L; private set
        private var kareToplam = 0.0
        private var sifir = 0L

        fun ekle(b: ShortArray, n: Int) {
            for (i in 0 until minOf(n, b.size)) {
                val s = b[i].toInt()
                val a = if (s < 0) -s else s
                if (a > tepe) tepe = a
                kareToplam += s.toDouble() * s
                if (s == 0) sifir++
            }
            sayi += minOf(n, b.size).coerceAtLeast(0)
        }

        fun tepeDbfs(): Double? = dbfs(tepe / 32768.0)
        fun ortalamaDbfs(): Double? = if (sayi == 0L) null else dbfs(sqrt(kareToplam / sayi) / 32768.0)
        fun sessiz(): Boolean = sayi > 0 && sifir == sayi
    }

    /**
     * Y düzleminin (YUV_420_888 düzlem 0) ortalama parlaklığı, yüzde (bir ondalık). Her `adim`ıncı satır ve sütun okunur;
     * görüntü saklanmaz.
     */
    fun ortalamaParlaklik(b: ByteBuffer, gen: Int, yuk: Int, satirAdimi: Int, pikselAdimi: Int, adim: Int = 4): Double {
        var t = 0L
        var n = 0L
        var y = 0
        while (y < yuk) {
            val bas = y * satirAdimi
            var x = 0
            while (x < gen) {
                val i = bas + x * pikselAdimi
                if (i >= b.limit()) break
                t += (b.get(i).toInt() and 0xff)
                n++
                x += adim
            }
            y += adim
        }
        return if (n == 0L) 0.0 else Math.round(t * 1000.0 / n / 255.0) / 10.0
    }

    /** En büyük boyut (alana göre). */
    fun enBuyukBoyut(l: List<Pair<Int, Int>>): Pair<Int, Int>? = l.maxByOrNull { it.first.toLong() * it.second }

    /** Deneme karesinin boyutu: en çok 1280x720 olanların en büyüğü (işlemesi hafif), yoksa en küçüğü. */
    fun calismaBoyutu(l: List<Pair<Int, Int>>): Pair<Int, Int>? =
        l.filter { it.first <= 1280 && it.second <= 720 }.maxByOrNull { it.first.toLong() * it.second }
            ?: l.minByOrNull { it.first.toLong() * it.second }

    /** Karşılaştırma için içerik (zaman ve neden dışarıda): aynıysa düzenli yoklama merkeze yeniden bilgi yollamaz. */
    fun icerik(o: JSONObject): String {
        val k = JSONObject(o.toString())
        k.remove("zaman")
        k.remove("neden")
        return k.toString()
    }

    /** Sınırı aşan yoklama kırpılır: önce WebView ayrıntısı, sonra listeler 4 öğeye; yine aşarsa yalnız sayılar. */
    fun sinirla(o: JSONObject, sinir: Int = SINIR): JSONObject {
        if (o.toString().toByteArray().size <= sinir) return o
        val k = JSONObject(o.toString())
        k.put("kirpildi", true)
        for (ad in listOf("ses_girisleri", "kameralar", "usb")) {
            val l = k.optJSONArray(ad) ?: continue
            if (l.length() > 4) {
                val y = JSONArray()
                for (i in 0 until 4) y.put(l.get(i))
                k.put(ad, y)
                k.put(ad + "_toplam", l.length())
            }
        }
        if (k.toString().toByteArray().size <= sinir) return k
        val s = JSONObject().put("kirpildi", true).put("zaman", o.optString("zaman")).put("neden", o.optString("neden"))
        for (ad in listOf("ses_girisleri", "kameralar", "usb")) s.put(ad + "_toplam", o.optJSONArray(ad)?.length() ?: 0)
        o.optJSONObject("ozellikler")?.let { s.put("ozellikler", it) }
        o.optJSONObject("izinler")?.let { s.put("izinler", it) }
        o.optJSONObject("dinleme")?.let { s.put("dinleme", it) }      // küçük (durum, kaynak, sayaçlar)
        return s
    }

    /** Günlük için kısa özet: "ses girişi 2 (1 USB), kamera 0, USB 1". */
    fun kisaOzet(o: JSONObject): String {
        val ses = o.optJSONArray("ses_girisleri")
        var usb = 0
        for (i in 0 until (ses?.length() ?: 0)) if (ses!!.optJSONObject(i)?.optBoolean("usb") == true) usb++
        return "ses girişi ${ses?.length() ?: 0} ($usb USB), kamera ${o.optJSONArray("kameralar")?.length() ?: 0}, " +
            "USB ${o.optJSONArray("usb")?.length() ?: 0}"
    }
}
