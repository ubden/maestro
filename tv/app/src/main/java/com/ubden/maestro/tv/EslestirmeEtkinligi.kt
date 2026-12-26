package com.ubden.maestro.tv

import android.app.Activity
import android.content.Intent
import android.graphics.Color
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.text.InputFilter
import android.text.InputType
import android.view.Gravity
import android.view.View
import android.view.inputmethod.EditorInfo
import android.widget.Button
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.TextView
import com.ubden.maestro.tv.ajan.Eslestirme
import com.ubden.maestro.tv.ajan.Kayit
import com.ubden.maestro.tv.ajan.KayitHatasi

/**
 * Kumandayla eşleştirme: 8 harflik kod (konsoldan ya da `maestro-ajan kod --ad "Oturma odası"`), merkez adresi (derlemenin
 * varsayılanı; boş olabilir) ve isteğe bağlı ad. Alanlar televizyonun ekran klavyesiyle doldurulur. Kod adb ya da
 * `maestro-ajan tv baglanti` ile de gelebilir (AnaEtkinlik). Adresi burada kullanıcı kendisi yazdığı için ayrıca onay sorulmaz.
 */
class EslestirmeEtkinligi : Activity() {
    private val u get() = application as MaestroUygulamasi
    private val ana = Handler(Looper.getMainLooper())
    private lateinit var kod: EditText
    private lateinit var merkez: EditText
    private lateinit var ad: EditText
    private lateinit var dugme: Button
    private lateinit var durum: TextView

    private fun alan(ipucu: String, deger: String = ""): EditText = EditText(this).apply {
        hint = ipucu; setText(deger); textSize = 22f; setSingleLine(true)
        setTextColor(Color.WHITE); setHintTextColor(Color.parseColor("#68708F"))
        background = GradientDrawable().apply { cornerRadius = 14f; setColor(Color.parseColor("#141A2E")); setStroke(2, Color.parseColor("#2A3556")) }
        setPadding(28, 18, 28, 18)
        setOnFocusChangeListener { v, f ->
            (v.background as GradientDrawable).setStroke(if (f) 4 else 2, Color.parseColor(if (f) "#00D4FF" else "#2A3556"))
        }
    }

    private fun yazi(m: String, boy: Float, renk: String, kalin: Boolean = false) = TextView(this).apply {
        text = m; textSize = boy; setTextColor(Color.parseColor(renk)); if (kalin) typeface = Typeface.DEFAULT_BOLD
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val kok = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL; gravity = Gravity.CENTER_VERTICAL
            setPadding(160, 60, 160, 60); setBackgroundColor(Color.parseColor("#05060F"))
        }
        kok.addView(yazi("MAESTRO", 30f, "#00D4FF", true).apply { letterSpacing = 0.3f })
        kok.addView(yazi("Bu televizyonu Maestro'ya bağla", 26f, "#EEF2FB").apply { setPadding(0, 12, 0, 8) })
        kok.addView(yazi("Kodu konsoldaki Ajanlar penceresinden ya da sunucuda maestro-ajan kod --ad \"Oturma odası\" ile alın (15 dk geçerli, tek kullanımlık).",
            17f, "#A9B1CC").apply { setPadding(0, 0, 0, 28) })
        kod = alan("Eşleştirme kodu (ör. ABCD-EFGH)").apply {
            inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_CAP_CHARACTERS or InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS
            filters = arrayOf(InputFilter.LengthFilter(12), InputFilter.AllCaps())
            imeOptions = EditorInfo.IME_ACTION_NEXT
        }
        merkez = alan("Merkez adresi (ör. $ORNEK_MERKEZ)", BuildConfig.VARSAYILAN_MERKEZ).apply {
            inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_URI
        }
        ad = alan("Ad (isteğe bağlı)", u.bilgi.cihazAdi())
        dugme = Button(this).apply {
            text = "Eşleştir"; textSize = 22f; isAllCaps = false; setTextColor(Color.parseColor("#041018"))
            background = GradientDrawable().apply { cornerRadius = 14f; setColor(Color.parseColor("#00D4FF")) }
            setOnClickListener { eslestir() }
            setOnFocusChangeListener { v, f -> v.alpha = if (f) 1f else 0.75f }
        }
        durum = yazi("", 18f, "#A9B1CC").apply { setPadding(0, 22, 0, 0) }
        // sürüm satırı: hangi uygulamanın kurulu olduğu kod ekranında da görünsün
        val surum = yazi("Maestro TV ${BuildConfig.VERSION_NAME} · kod ${BuildConfig.VERSION_CODE} · " +
            (if (BuildConfig.DENEME_IMZASI) "deneme imzası" else "yayın"), 14f, "#68708F").apply { setPadding(0, 28, 0, 0) }
        val bosluk = { h: Int -> View(this).apply { minimumHeight = h } }
        for (v in listOf(kod, bosluk(16), merkez, bosluk(16), ad, bosluk(24), dugme, durum, surum)) kok.addView(v,
            LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT))
        setContentView(kok)
        kod.requestFocus()
        kimliksizAcildi = u.kimlik.oku() == null
        if (u.kimlik.bozukMu()) durum.text = "Kayıtlı kimlik okunamadı (Keystore anahtarı yok): yeniden eşleştirin."
        hataGoster(intent)
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        hataGoster(intent)
    }

    /** AnaEtkinlik'ten gelen neden (niyetle gelen istek geçersizdi ya da kayıt olmadı). */
    private fun hataGoster(i: Intent) {
        val h = i.getStringExtra(HATA) ?: return
        durum.setTextColor(Color.parseColor("#F3C2C3")); durum.text = h
    }

    private var kimliksizAcildi = false

    override fun onStart() {
        super.onStart()
        if (kimliksizAcildi && u.kimlik.oku() != null) finish()      // bu ekran alttayken niyetle eşleştirildi: Geri'de boşuna görünmesin
    }

    companion object {
        const val HATA = "hata"
        private const val ORNEK_MERKEZ = "https://maestro.example.com/pwa/ajan"
    }

    private fun eslestir() {
        val k = kod.text.toString()
        if (!Eslestirme.kodGecerli(k)) { durum.text = "Kod 8 harf olmalı (0-9, A-Z; I, L, O, U yok)."; return }
        val m = Eslestirme.merkezDuzle(merkez.text.toString())
        if (m == null) { durum.text = "Merkez adresi https ile başlamalı (ör. $ORNEK_MERKEZ)."; return }
        val a = Eslestirme.adDuzle(ad.text.toString())
        dugme.isEnabled = false
        durum.setTextColor(Color.parseColor("#A9B1CC"))
        durum.text = "Eşleştiriliyor…"
        Thread({
            val hata = try {
                u.kimlikKaydet(Kayit.kaydol(u.http, m, k, a, u.bilgiJson())); null
            } catch (e: KayitHatasi) { e.message } catch (e: Exception) { "Eşleştirilemedi (${e.javaClass.simpleName})." }
            ana.post {
                dugme.isEnabled = true
                if (hata == null) {
                    startActivity(Intent(this, AnaEtkinlik::class.java).addFlags(Intent.FLAG_ACTIVITY_CLEAR_TOP))
                    finish()
                } else {
                    durum.setTextColor(Color.parseColor("#F3C2C3")); durum.text = hata
                }
            }
        }, "maestro-eslestir").start()
    }
}
