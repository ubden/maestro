package com.ubden.maestro.tv

import android.Manifest
import android.app.Activity
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Color
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import android.view.KeyEvent
import android.view.WindowManager
import android.webkit.WebView
import android.widget.FrameLayout
import com.ubden.maestro.tv.web.TaniIsleri
import com.ubden.maestro.tv.web.TaniKoprusu
import com.ubden.maestro.tv.web.WebKurulum
import com.ubden.maestro.tv.web.WebOlaylari
import com.ubden.maestro.tv.yoklama.KameraDenemesi
import com.ubden.maestro.tv.yoklama.MikrofonDenemesi
import org.json.JSONObject
import java.time.Instant

/**
 * Tanı (ilk gün sınaması): sistem WebView sürümü ve UA, WebGL ve çizici adı, Web Audio deneme sesi, WebSocket (yerel yankı
 * ve panel), three.js çekirdeğinin kare hızı, ekran, ABI, Keystore, merkez bağlantısı. Sayfa APK'nın içindedir
 * (assets/tani/) ve vekilin önekli /_tv/ yolundan, ana sayfayla aynı kökenden açılır; three.js ve panel WebSocket'i masa
 * tünelinden gelir (bilet ve masa izni gerekir; yoksa o satır "yapılamadı" olur). Sonuç merkeze bilgi.android.tani ile gider.
 *
 * Ayrıca aygıt yoklaması satırları ve kullanıcının kumandayla başlattığı iki deneme (çalışma zamanında RECORD_AUDIO /
 * CAMERA izni ister; Fire TV'de izin penceresi kumandayla onaylanır): "Mikrofonu dene" kumandanın mikrofon
 * tuşunu dener (10 sn içinde basılı tutup konuşun: bekleme, basılı kalma süresi, ilk parça, düzey); "Kamerayı dene" tek karenin
 * parlaklığını ölçer. Ses ve görüntü saklanmaz, gönderilmez.
 */
class TaniEtkinligi : Activity(), TaniIsleri {
    private val u get() = application as MaestroUygulamasi
    private val ana = Handler(Looper.getMainLooper())
    private var web: WebView? = null
    private val bekleyen = HashMap<Int, () -> Unit>()
    private val istemAni = HashMap<Int, Long>()
    private var koken = ""

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        setContentView(FrameLayout(this).apply { setBackgroundColor(Color.parseColor("#05060F")) })
    }

    /** Tanı ekranı da Maestro'nun ön yüzüdür: dinleme koşulunda "önde" sayılır. Yoksa "Dinlemeyi dene"nin üstlenmesi panelde
     *  "dinleyemez" (arka_plan) diye reddedilirdi; mikrofonu ise denemenin kendisi tutar (dinleyici duraklatılır). */
    private var gorunurBildirildi = false

    override fun onStart() {
        super.onStart()
        if (!gorunurBildirildi) { gorunurBildirildi = true; u.anaGorunurluk(true) }
        if (web != null) return                       // izin penceresinden dönüş: sayfa duruyor
        val v = u.vekil()
        koken = v.koken
        val w = WebView(this)
        WebKurulum.kur(w, v.koken, object : WebOlaylari {
            override fun cizerOldu(coktu: Boolean) { ana.post { finish() } }
        })
        w.addJavascriptInterface(TaniKoprusu(u, this), "MaestroTv")
        (findViewById<FrameLayout>(android.R.id.content).getChildAt(0) as FrameLayout).addView(w,
            FrameLayout.LayoutParams(FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT))
        web = w
        w.requestFocus()
        w.loadUrl(v.adres() + "_tv/tani.html")
    }

    override fun onStop() {
        if (bekleyen.isEmpty()) sayfaKapat()          // izin penceresi açıkken sayfa kalır (sonuç ona döner)
        u.sesOdagi.birak()
        if (gorunurBildirildi) { gorunurBildirildi = false; u.anaGorunurluk(false) }
        super.onStop()
    }

    override fun onDestroy() {
        sayfaKapat()
        super.onDestroy()
    }

    private fun sayfaKapat() {
        web?.let { w -> (w.parent as? FrameLayout)?.removeView(w); w.loadUrl("about:blank"); w.destroy() }
        web = null
    }

    override fun dispatchKeyEvent(e: KeyEvent): Boolean {
        if (e.action == KeyEvent.ACTION_DOWN && e.keyCode == KeyEvent.KEYCODE_MENU) { finish(); return true }
        return super.dispatchKeyEvent(e)
    }

    // ------------------------------------------------------------------------------------------------ köprünün işleri
    override fun eslestir() { ana.post { startActivity(Intent(this, EslestirmeEtkinligi::class.java)); finish() } }

    override fun kapat() { ana.post { finish() } }

    override fun mikrofonDene() {
        ana.post {
            izinliCalistir(Manifest.permission.RECORD_AUDIO, IZIN_MIKROFON) {
                sayfaya("mikrofon_basladi", JSONObject())
                Thread({
                    u.dinleyici.duraklat(true)              // kayıt tek: asıl dinleme deneme süresince durur
                    val o = try { MikrofonDenemesi(this).olc { tur, j -> sayfaya(tur, j) } } finally { u.dinleyici.duraklat(false) }
                    sonuc("mikrofon_denemesi", o)
                }, "maestro-mikrofon").start()
            }
        }
    }

    override fun kameraDene() {
        ana.post {
            izinliCalistir(Manifest.permission.CAMERA, IZIN_KAMERA) {
                sayfaya("kamera_basladi", JSONObject())
                KameraDenemesi(this).dene { o -> sonuc("kamera_denemesi", o) }
            }
        }
    }

    // ------------------------------------------------------------------------------------------------ izin
    private fun izinliCalistir(izin: String, kod: Int, is_: () -> Unit) {
        if (checkSelfPermission(izin) == PackageManager.PERMISSION_GRANTED) { is_(); return }
        bekleyen[kod] = is_
        istemAni[kod] = SystemClock.elapsedRealtime()
        Gunluk.yaz("izin isteniyor: $izin")
        requestPermissions(arrayOf(izin), kod)
    }

    override fun onRequestPermissionsResult(kod: Int, izinler: Array<out String>, sonuclar: IntArray) {
        val is_ = bekleyen.remove(kod) ?: return
        val gecen = SystemClock.elapsedRealtime() - (istemAni.remove(kod) ?: 0L)
        if (sonuclar.isNotEmpty() && sonuclar[0] == PackageManager.PERMISSION_GRANTED) { Gunluk.yaz("izin verildi: ${izinler.firstOrNull()}"); is_(); return }
        val izin = izinler.firstOrNull() ?: ""
        val ad = if (izin == Manifest.permission.CAMERA) "kamera" else "mikrofon"
        val neden = when {
            sonuclar.isEmpty() -> "sorulamadı (pencere kapandı)"
            gecen < 600 -> "penceresi çıkmadı, sistem hemen reddetti"
            !shouldShowRequestPermissionRationale(izin) -> "reddedildi (bir daha sorulmaz)"
            else -> "reddedildi"
        }
        Gunluk.yaz("izin yok: $izin ($neden, ${gecen} ms)")
        val o = JSONObject().put("zaman", Instant.now().toString()).put("sonuc", "izin_yok").put("hata", "$ad izni $neden")
            .put("adb", "adb shell pm grant ${packageName} ${izin}")
        when (kod) {
            IZIN_MIKROFON -> sonuc("mikrofon_denemesi", o)
            IZIN_KAMERA -> sonuc("kamera_denemesi", o)
            else -> {}
        }
    }

    // ------------------------------------------------------------------------------------------------ sonuç
    private fun sonuc(ad: String, o: JSONObject) {
        u.denemeKaydet(ad, o)
        sayfaya(ad, o)
    }

    private fun sayfaya(tur: String, o: JSONObject) {
        val ileti = JSONObject().put("t", tur).put("sonuc", o).toString()
        ana.post { web?.evaluateJavascript("window.taniOlay&&window.taniOlay($ileti)", null) }
    }

    companion object {
        private const val IZIN_MIKROFON = 41
        private const val IZIN_KAMERA = 42
    }
}
