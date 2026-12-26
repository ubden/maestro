package com.ubden.maestro.tv.pano

import android.app.Activity
import android.graphics.Color
import android.os.Handler
import android.os.Looper
import android.view.Gravity
import android.view.View
import android.webkit.WebView
import android.widget.FrameLayout
import android.widget.TextView
import com.ubden.maestro.tv.Gunluk
import com.ubden.maestro.tv.vekil.Vekil
import com.ubden.maestro.tv.web.WebKurulum
import com.ubden.maestro.tv.web.WebOlaylari

/**
 * Grafana panosu görünümü. Panelin ters vekilindeki Grafana sayfası (`masa/tv/grafana/d/<uid>
 * ?kiosk...`) Maestro sayfasının ÜSTÜNDE, ayrı ve KÖPRÜSÜZ bir WebView'da tam ekran açılır: Grafana'nın (ve eklentilerinin)
 * betiği uygulamanın köprüsünü (window.MaestroTv) görmez; Maestro sayfasının içerik politikası (çerçeve yok, eval yok) değişmez.
 * Aynı sıkılaştırma (WebKurulum: yalnız vekilin kökeni, izin istekleri reddedilir). Görünüm tuş odağı almaz: tuşları etkinlik
 * süzer ve Maestro sayfasına yollar (sol/sağ panolar arası, Geri kapatır; karar tv-grafana.js'te). Açıkken Maestro sayfası
 * gizlenir (çizim durur, ses ve bağlantı sürer). Çizici çökerse görünüm kapanır, sayfaya bildirilir.
 */
class PanoGorunumu(
    private val etkinlik: Activity,
    private val kok: FrameLayout,
    private val vekil: () -> Vekil,
    private val anaSayfaGorunur: (Boolean) -> Unit,
    private val coktu: () -> Unit,
) {
    private val ana = Handler(Looper.getMainLooper())
    private var web: WebView? = null
    private val etiket = TextView(etkinlik).apply {
        setTextColor(Color.parseColor("#EEF2FB")); textSize = 15f; gravity = Gravity.CENTER
        setPadding(36, 12, 36, 12)
        setBackgroundColor(Color.parseColor("#D905060F"))
        visibility = View.GONE
    }
    private val soldur = Runnable { etiket.animate().alpha(0f).setDuration(700).withEndAction { etiket.visibility = View.GONE }.start() }

    val acik: Boolean get() = web != null

    /** [adres]: sayfanın tabanına göre göreli Grafana adresi (yalnız izinli biçim). false: geçersiz adres. */
    fun ac(adres: String, baslik: String, olcek: Int = 50): Boolean {
        if (!ADRES_RE.matches(adres)) { Gunluk.yaz("pano adresi reddedildi"); return false }
        val v = vekil()
        val w = web ?: WebView(etkinlik).also { yeni ->
            WebKurulum.kur(yeni, v.koken, object : WebOlaylari {
                override fun cizerOldu(coktu: Boolean) = ana.post { cizerKapandi(yeni) }.let {}
            }, grafana = true)
            yeni.isFocusable = false
            yeni.isFocusableInTouchMode = false
            // Grafana panoları masaüstü genişliğine göre: görünüm 1920 CSS px (ölçek %50) ya da panelin verdiği ölçek
            yeni.settings.useWideViewPort = true
            yeni.settings.loadWithOverviewMode = false
            yeni.setBackgroundColor(Color.parseColor("#111217"))
            kok.addView(yeni, minOf(1, kok.childCount), FrameLayout.LayoutParams(FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT))
            if (etiket.parent == null) {
                kok.addView(etiket, FrameLayout.LayoutParams(FrameLayout.LayoutParams.WRAP_CONTENT, FrameLayout.LayoutParams.WRAP_CONTENT,
                    Gravity.TOP or Gravity.CENTER_HORIZONTAL).apply { topMargin = 28 })
            }
            web = yeni
        }
        etiket.bringToFront()
        w.setInitialScale(olcek.coerceIn(25, 100))
        w.loadUrl(v.adres() + adres)
        anaSayfaGorunur(false)
        etiketGoster("GRAFANA  ·  " + baslik.take(120))
        Gunluk.yaz("Grafana panosu açıldı: ${adres.substringAfter("/d/").substringBefore('?')}")
        return true
    }

    private fun etiketGoster(m: String) {
        ana.removeCallbacks(soldur)
        etiket.animate().cancel()
        etiket.text = m; etiket.alpha = 1f; etiket.visibility = View.VISIBLE
        ana.postDelayed(soldur, 6000)
    }

    fun kapat() {
        val w = web ?: return
        web = null
        ana.removeCallbacks(soldur)
        etiket.visibility = View.GONE
        kok.removeView(w)
        w.stopLoading()
        w.loadUrl("about:blank")
        w.destroy()
        anaSayfaGorunur(true)
        Gunluk.yaz("Grafana panosu kapandı")
    }

    private fun cizerKapandi(w: WebView) {
        if (web !== w) return
        Gunluk.yaz("Grafana görünümünün çizicisi kapandı")
        kapat()
        coktu()
    }

    companion object {
        val ADRES_RE = Regex("""masa/tv/grafana/d/[A-Za-z0-9_-]{1,40}(\?[A-Za-z0-9._~=&-]{0,240})?""")
    }
}
