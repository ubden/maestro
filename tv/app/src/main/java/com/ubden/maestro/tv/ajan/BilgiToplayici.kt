package com.ubden.maestro.tv.ajan

import android.content.Context
import android.content.pm.PackageManager
import android.hardware.display.DisplayManager
import android.net.ConnectivityManager
import android.net.NetworkCapabilities
import android.os.Build
import android.provider.Settings
import android.util.DisplayMetrics
import android.view.Display
import android.webkit.WebSettings
import android.webkit.WebView
import org.json.JSONArray
import org.json.JSONObject
import java.net.Inet4Address
import java.net.NetworkInterface
import java.security.MessageDigest

/**
 * merhaba/bilgi'nin "bilgi" alanı (protokol.Bilgi + bilgi.android). Gizli değer yok. MAC adresi Android 11'de uygulamaya
 * verilmez: ag satırlarında "mac" boş kalır (merkez bu satırları uyandırmada kullanmaz; televizyonu ADB yolu uyandırır).
 */
class BilgiToplayici(private val baglam: Context, private val surumAdi: String, private val surumKodu: Int = 0,
                     private val derleme: String = "") {
    @Volatile private var ua: String? = null

    /** İmza sertifikasının SHA-256'sı (64 küçük hex; `tv kur --imza` ile aynı biçim). Gizli değil; okunamazsa boş. */
    val imza: String by lazy {
        try {
            val pi = baglam.packageManager.getPackageInfo(baglam.packageName, PackageManager.GET_SIGNING_CERTIFICATES)
            val s = pi.signingInfo?.apkContentsSigners?.firstOrNull()
            if (s == null) "" else MessageDigest.getInstance("SHA-256").digest(s.toByteArray()).joinToString("") { "%02x".format(it) }
        } catch (e: Exception) { "" }
    }

    fun cihazAdi(): String =
        Settings.Global.getString(baglam.contentResolver, Settings.Global.DEVICE_NAME)?.trim()?.ifEmpty { null } ?: Build.MODEL

    private fun mimari(): String = when (Build.SUPPORTED_ABIS.firstOrNull()) {
        "arm64-v8a" -> "arm64"
        "x86_64" -> "amd64"
        "x86" -> "386"
        else -> "arm"
    }

    private fun ag(): JSONArray {
        val d = JSONArray()
        val cm = baglam.getSystemService(ConnectivityManager::class.java) ?: return d
        @Suppress("DEPRECATION")
        for (n in cm.allNetworks) {
            val lp = cm.getLinkProperties(n) ?: continue
            val nc = cm.getNetworkCapabilities(n)
            val ad = lp.interfaceName ?: continue
            for (la in lp.linkAddresses) {
                val a = la.address
                if (a !is Inet4Address || a.isLoopbackAddress) continue
                val ip = a.hostAddress ?: continue
                val mac = try {
                    NetworkInterface.getByName(ad)?.hardwareAddress?.joinToString(":") { "%02x".format(it) } ?: ""
                } catch (e: Exception) { "" }
                val o = JSONObject().put("ad", ad).put("mac", if (mac == "02:00:00:00:00:00") "" else mac)
                    .put("ip", ip).put("cidr", "$ip/${la.prefixLength}")
                when {
                    nc?.hasTransport(NetworkCapabilities.TRANSPORT_ETHERNET) == true -> o.put("kablolu", true)
                    nc?.hasTransport(NetworkCapabilities.TRANSPORT_WIFI) == true -> o.put("kablolu", false)
                }
                d.put(o)
            }
        }
        return d
    }

    @Suppress("DEPRECATION")
    private fun ekran(): JSONObject? = try {
        val dm = baglam.getSystemService(DisplayManager::class.java)
        val ekr = dm.getDisplay(Display.DEFAULT_DISPLAY)
        val m = DisplayMetrics()
        ekr.getRealMetrics(m)
        JSONObject().put("genislik", m.widthPixels).put("yukseklik", m.heightPixels).put("yogunluk", m.densityDpi)
            .put("olcek", m.density.toDouble()).put("yenileme", ekr.refreshRate.toDouble())
    } catch (e: Exception) { null }

    fun webView(): JSONObject {
        val o = JSONObject()
        try {
            WebView.getCurrentWebViewPackage()?.let { o.put("paket", it.packageName).put("surum", it.versionName ?: "") }
        } catch (e: Exception) {}
        val u = ua ?: try { WebSettings.getDefaultUserAgent(baglam).also { ua = it } } catch (e: Exception) { null }
        if (u != null) o.put("ua", u.take(300))
        return o
    }

    /** bilgi.android (sayfa ve tanı ham JSON; sınırı aşan alınmaz): sürüm kodu, derleme türü, imza özeti ve
     *  aygıt yoklaması (yoklama: AygitYoklamasi + elle başlatılan denemelerin son sonuçları). */
    fun android(keystore: String, sayfa: String?, tani: String?, ekranAcik: Boolean, onPlanda: Boolean, arkaPlanSes: Boolean,
                yoklama: JSONObject? = null): JSONObject {
        val o = JSONObject().put("uygulama", surumAdi).put("paket", baglam.packageName)
        if (surumKodu > 0) o.put("surum_kodu", surumKodu)
        if (derleme.isNotEmpty()) o.put("derleme", derleme)
        if (imza.isNotEmpty()) o.put("imza", imza)
        o
            .put("model", Build.MODEL).put("uretici", Build.MANUFACTURER).put("cihaz", Build.DEVICE)
            .put("android", Build.VERSION.RELEASE).put("sdk", Build.VERSION.SDK_INT).put("yapi", Build.DISPLAY)
            .put("abi", JSONArray(Build.SUPPORTED_ABIS.toList()))
            .put("webview", webView()).put("keystore", keystore)
            .put("ekran_acik", ekranAcik).put("on_planda", onPlanda).put("arka_plan_ses", arkaPlanSes)
        ekran()?.let { o.put("ekran", it) }
        if (sayfa != null && sayfa.length <= 4096) try { o.put("sayfa", JSONObject(sayfa)) } catch (e: Exception) {}
        if (tani != null && tani.length <= 16384) try { o.put("tani", JSONObject(tani)) } catch (e: Exception) {}
        if (yoklama != null) o.put("yoklama", yoklama)
        return o
    }

    fun bilgi(keystore: String, sayfa: String?, tani: String?, ekranAcik: Boolean, onPlanda: Boolean, arkaPlanSes: Boolean,
              yoklama: JSONObject? = null): JSONObject =
        JSONObject().put("os", "android").put("arch", mimari()).put("host", cihazAdi()).put("kullanici", "")
            .put("yetenekler", JSONArray(Protokol.YETENEKLER)).put("ag", ag())
            .put("android", android(keystore, sayfa, tani, ekranAcik, onPlanda, arkaPlanSes, yoklama))
}
