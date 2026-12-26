package com.ubden.maestro.tv.web

import android.webkit.JavascriptInterface
import com.ubden.maestro.tv.MaestroUygulamasi

/** Ana sayfanın (Maestro TV sayfası) etkinlikte yapılan işleri (TV ikinci aşama). Hepsi ana iş parçacığına aktarılır. */
interface AnaIsleri {
    fun panoAc(adres: String, baslik: String, olcek: Int)
    fun panoKapat()
    fun kumandaDurumu(json: String)
}

/**
 * Ana sayfanın köprüsü (window.MaestroTv): [JsKoprusu]'na ek olarak Grafana panosunu ayrı
 * görünümde açma/kapama ve kumanda katmanının durumu. Yine en dar yüzey: adres yalnız izinli Grafana biçimi (PanoGorunumu
 * denetler), kumanda durumu dört bayrak. Kamera ve nöbet bilgisi sayfaya uygulamadan gelir (maestroTvKamera), sayfadan
 * kameraya köprü YOK (kamera yalnız panelin isteğiyle açılır).
 */
class AnaKoprusu(u: MaestroUygulamasi, private val isler: AnaIsleri) : JsKoprusu(u) {
    @JavascriptInterface fun panoAc(adres: String?, baslik: String?) { panoAc(adres, baslik, 50) }
    /** olcek: Grafana görünümünün ölçeği (yüzde; 50 → 1920x1080'de 1920 CSS px: panolar masaüstü düzeninde). */
    @JavascriptInterface fun panoAc(adres: String?, baslik: String?, olcek: Int) {
        if (adres != null && adres.length <= 320) isler.panoAc(adres, (baslik ?: "").take(160), olcek.coerceIn(25, 100))
    }
    @JavascriptInterface fun panoKapat() { isler.panoKapat() }
    @JavascriptInterface fun kumandaDurumu(json: String?) { if (json != null && json.length <= 512) isler.kumandaDurumu(json) }
    /** Sayfa, uygulamanın tuşları kendisinin yolladığını buradan bilir (eski uygulamada yok: sayfa keydown'a bakar). */
    @JavascriptInterface fun kumandaSurumu(): Int = 1
    /** Kamera ve nöbet durumu (sayfa açılınca bir kez; sonra maestroTvKamera ile gelir). Görüntü yok. */
    @JavascriptInterface fun kameraDurumu(): String = try { u.kameraDurumuJson() } catch (e: Exception) { "{}" }
}
