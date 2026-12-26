package com.ubden.maestro.tv.web

import android.annotation.SuppressLint
import android.graphics.Color
import android.net.Uri
import android.webkit.ConsoleMessage
import android.webkit.GeolocationPermissions
import android.webkit.JavascriptInterface
import android.webkit.PermissionRequest
import android.webkit.RenderProcessGoneDetail
import android.webkit.ValueCallback
import android.webkit.WebChromeClient
import android.webkit.WebResourceError
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebSettings
import android.webkit.WebView
import android.webkit.WebViewClient
import com.ubden.maestro.tv.BuildConfig
import com.ubden.maestro.tv.Gunluk
import com.ubden.maestro.tv.MaestroUygulamasi
import com.ubden.maestro.tv.dinleme.CalmaDurumu
import com.ubden.maestro.tv.yoklama.YoklamaBicim
import org.json.JSONArray
import org.json.JSONObject
import java.io.ByteArrayInputStream

/** WebView olayları (ana sayfa ve tanı ekranı). */
interface WebOlaylari {
    fun anaHata(durum: Int) {}
    fun yuklendi(url: String) {}
    fun cizerOldu(coktu: Boolean) {}
}

/**
 * WebView sıkılaştırması: yalnız vekilin kökeni (http://127.0.0.1:<port>/) yüklenir; başka her adres (gezinti ve alt
 * kaynak) engellenir; dosya ve içerik erişimi kapalı; izin istekleri (mikrofon, kamera, konum) HER ZAMAN reddedilir
 * (mikrofon ve kamera yalnız yerli kodda); köprülü görünümler Grafana yolunu yükleyemez ([AdresKurali]); yeni pencere yok;
 * Safe Browsing kapalı (dışarıya bağlantı açmasın). Otomatik ses çalma açık (sayfa Web Audio ile konuşur).
 * Uzaktan hata ayıklama (chrome://inspect) yalnız hata ayıklama derlemesinde.
 */
object WebKurulum {
    /** [grafana]: görünüm Grafana yolunu yükleyebilir; yalnız köprüsüz pano görünümünde true ([AdresKurali]). */
    @SuppressLint("SetJavaScriptEnabled")
    fun kur(w: WebView, koken: String, olay: WebOlaylari, grafana: Boolean = false) {
        WebView.setWebContentsDebuggingEnabled(BuildConfig.WEBVIEW_HATA_AYIKLAMA)
        val s = w.settings
        s.javaScriptEnabled = true
        s.domStorageEnabled = true
        s.mediaPlaybackRequiresUserGesture = false
        s.allowFileAccess = false
        s.allowContentAccess = false
        @Suppress("DEPRECATION") run {
            s.allowFileAccessFromFileURLs = false
            s.allowUniversalAccessFromFileURLs = false
            s.databaseEnabled = false
        }
        s.setGeolocationEnabled(false)
        s.javaScriptCanOpenWindowsAutomatically = false
        s.setSupportMultipleWindows(false)
        s.mixedContentMode = WebSettings.MIXED_CONTENT_NEVER_ALLOW
        s.safeBrowsingEnabled = false
        s.setSupportZoom(false)
        s.builtInZoomControls = false
        s.displayZoomControls = false
        s.textZoom = 100
        s.cacheMode = WebSettings.LOAD_DEFAULT
        w.setBackgroundColor(Color.parseColor("#05060F"))
        w.isFocusable = true
        w.isFocusableInTouchMode = true
        w.isVerticalScrollBarEnabled = false
        w.isHorizontalScrollBarEnabled = false

        w.webViewClient = object : WebViewClient() {
            override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean {
                val u = request.url.toString()
                if (AdresKurali.izinli(u, koken, grafana)) return false
                Gunluk.yaz("gezinti engellendi: ${request.url.scheme}://${request.url.host}")
                return true
            }

            override fun shouldInterceptRequest(view: WebView, request: WebResourceRequest): WebResourceResponse? {
                val u = request.url.toString()
                if (AdresKurali.izinli(u, koken, grafana) || u.startsWith("data:") || u.startsWith("blob:")) return null
                Gunluk.yaz("dış istek engellendi: ${request.url.scheme}://${request.url.host}")
                return WebResourceResponse("text/plain", "utf-8", 403, "Forbidden", mapOf("Cache-Control" to "no-store"),
                    ByteArrayInputStream(ByteArray(0)))
            }

            override fun onReceivedHttpError(view: WebView, request: WebResourceRequest, errorResponse: WebResourceResponse) {
                if (request.isForMainFrame) olay.anaHata(errorResponse.statusCode)
            }

            override fun onReceivedError(view: WebView, request: WebResourceRequest, error: WebResourceError) {
                if (request.isForMainFrame) olay.anaHata(-1)
            }

            override fun onPageFinished(view: WebView, url: String) { olay.yuklendi(url) }

            override fun onRenderProcessGone(view: WebView, detail: RenderProcessGoneDetail): Boolean {
                Gunluk.yaz("WebView çizicisi kapandı (çöktü: ${detail.didCrash()})")
                olay.cizerOldu(detail.didCrash())
                return true
            }
        }
        w.webChromeClient = object : WebChromeClient() {
            override fun onPermissionRequest(request: PermissionRequest) { request.deny() }
            override fun onGeolocationPermissionsShowPrompt(origin: String, callback: GeolocationPermissions.Callback) {
                callback.invoke(origin, false, false)
            }
            override fun onShowFileChooser(w: WebView, c: ValueCallback<Array<Uri>>, p: FileChooserParams): Boolean = false
            override fun onConsoleMessage(m: ConsoleMessage): Boolean {
                if (BuildConfig.WEBVIEW_HATA_AYIKLAMA || m.messageLevel() == ConsoleMessage.MessageLevel.ERROR) {
                    Gunluk.yaz("sayfa: ${m.message().take(200)}")
                }
                return true
            }
        }
    }
}

/**
 * Ana sayfanın köprüsü (window.MaestroTv): en dar yüzey. Ses odağı ve "Maestro konuşuyor" (yerel kapı), durum (gizli değer
 * yok), sayfa durumu, dinleme durumu.
 * Yalnız vekilin kökeni yüklendiği için köprüyü yalnız panelin TV sayfası görür.
 */
open class JsKoprusu(protected val u: MaestroUygulamasi) {
    @JavascriptInterface fun sesBasladi() { u.sesOdagi.al(); u.calma.basladi(CalmaDurumu.SAYFA) }
    @JavascriptInterface fun sesBitti() { u.sesOdagi.birak(); u.calma.bitti(CalmaDurumu.SAYFA) }
    /** Yerli dinlemenin durumu (sayfa açılınca bir kez; sonra maestroTvDinleme ile gelir). Metin yok. */
    @JavascriptInterface fun dinlemeDurumu(): String = try { u.dinleyici.durumJson() } catch (e: Exception) { "{}" }
    @JavascriptInterface fun durum(): String = u.durumJson()
    @JavascriptInterface fun sayfaDurumu(json: String?) { if (json != null) u.sayfaDurumuAl(json) }
}

/** Tanı ekranının etkinlikte yapılan işleri (izin penceresi etkinlik ister). */
interface TaniIsleri {
    fun eslestir()
    fun kapat()
    fun mikrofonDene()
    fun kameraDene()
}

/**
 * Tanı ekranının köprüsü: cihaz bilgisi, tanı sonucu, son günlük satırları, eşleştirme ekranı, aygıt
 * yoklaması (izinsiz okuma) ve elle başlatılan mikrofon/kamera denemesi (sonuçlar sayfaya window.taniOlay ile döner);
 * "Mikrofonu dene" kumandanın mikrofon tuşunu dener.
 */
class TaniKoprusu(u: MaestroUygulamasi, private val isler: TaniIsleri) : JsKoprusu(u) {
    @JavascriptInterface fun bilgi(): String = try { u.bilgiJson().toString() } catch (e: Exception) { "{}" }
    @JavascriptInterface fun taniSonucu(json: String?) { if (json != null) u.taniAl(json) }
    @JavascriptInterface fun gunluk(): String = JSONArray(Gunluk.son(40)).toString()
    @JavascriptInterface fun eslestir() { isler.eslestir() }
    @JavascriptInterface fun kapat() { isler.kapat() }
    /** Güncel yoklama (izinsiz okuma + denemelerin son sonuçları); merkeze de yollanır. */
    @JavascriptInterface fun yoklama(): String = try {
        val y = u.aygitlar.yokla("tani")
        for (k in YoklamaBicim.DENEMELER) u.yoklamaDeposu.oku(k)?.let { y.put(k, it) }
        u.yoklamaYap("tani")
        y.toString()
    } catch (e: Exception) { "{}" }
    @JavascriptInterface fun mikrofonDene() { isler.mikrofonDene() }
    @JavascriptInterface fun kameraDene() { isler.kameraDene() }
}
