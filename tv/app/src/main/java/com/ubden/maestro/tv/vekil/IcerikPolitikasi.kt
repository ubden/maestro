package com.ubden.maestro.tv.vekil

/**
 * Yolun içerik politikası. Vekil her yanıta içerik politikası ekler; Maestro sayfası (tv.html)
 * için politika [Vekil.icerikPolitikasi] (betik yalnız 'self', çerçeve yok). Grafana panoları (`/masa/tv/grafana/...`, panelin
 * ters vekili) Grafana'nın eklenti yükleyicisi yüzünden `'unsafe-eval'` ister; satır içi betik yine YOK (panel Grafana'nın satır
 * içi önyüklemesini dış betiğe taşır). Grafana sayfası ayrı, köprüsüz bir WebView'da açılır (pano/PanoGorunumu.kt); Maestro
 * sayfasının politikası değişmez.
 */
object IcerikPolitikasi {
    const val GRAFANA_ONEK = "/masa/tv/grafana/"

    fun grafanaMi(yol: String?): Boolean = yol != null && yol.startsWith(GRAFANA_ONEK)

    /** Grafana panolarının politikası: alt kaynaklar yalnız bu kökene; WebSocket yok (Grafana Live panelde kapalı). */
    const val GRAFANA = "default-src 'self'; script-src 'self' 'unsafe-eval'; style-src 'self' 'unsafe-inline'; " +
        "img-src 'self' data: blob:; font-src 'self' data:; media-src 'self' blob: data:; connect-src 'self'; " +
        "worker-src 'self' blob:; frame-src 'none'; object-src 'none'; base-uri 'self'; form-action 'none'"

    /** Yanıtın politikası: Grafana yolu ise [GRAFANA], değilse sayfanın varsayılanı. */
    fun sec(yol: String?, varsayilan: String): String = if (grafanaMi(yol)) GRAFANA else varsayilan
}
