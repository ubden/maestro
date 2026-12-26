package com.ubden.maestro.tv

import android.Manifest
import android.app.Activity
import android.app.AlertDialog
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Color
import android.graphics.Typeface
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.text.SpannableStringBuilder
import android.text.Spanned
import android.text.style.RelativeSizeSpan
import android.text.style.StyleSpan
import android.view.Gravity
import android.view.KeyEvent
import android.view.View
import android.view.WindowManager
import android.webkit.WebView
import android.widget.FrameLayout
import android.widget.TextView
import com.ubden.maestro.tv.ajan.AjanIstemcisi
import com.ubden.maestro.tv.ajan.Eslestirme
import com.ubden.maestro.tv.ajan.EslestirmeAkisi
import com.ubden.maestro.tv.ajan.Kayit
import com.ubden.maestro.tv.ajan.KayitHatasi
import com.ubden.maestro.tv.ajan.Kimlik
import com.ubden.maestro.tv.kumanda.Kumanda
import com.ubden.maestro.tv.kumanda.KumandaIstegi
import com.ubden.maestro.tv.pano.PanoGorunumu
import com.ubden.maestro.tv.web.AnaIsleri
import com.ubden.maestro.tv.web.AnaKoprusu
import com.ubden.maestro.tv.web.WebKurulum
import com.ubden.maestro.tv.web.WebOlaylari

/**
 * Tam ekran Maestro: panelin TV kipi sayfası (/masa/tv) yerel vekil üzerinden. Eşleştirme niyetini de karşılar
 * (adb `--es kod`, VIEW `https://.../tv/eslestir?kod=`). Kumanda: Menü → Tanı; Oynat/Duraklat → sesi keser; Geri → çıkar
 * (ajan arka planda bağlı kalır, ses yerli istemciden çalar). Sayfa yalnız Activity görünürken vardır (durunca yok edilir,
 * başlayınca yeni yüklenir: ekran açılınca da tazelenir). Dinleme: KUMANDANIN mikrofon tuşu basılı tutulup konuşulur
 * (bas-konuş; bu etkinlik öndeyken mikrofon hazırdır, dinleme/Dinleyici.kt). Seç yalnız mikrofon izni yoksa izin penceresini
 * açar (Fire OS yan yüklenen uygulamanın iznini geri alabiliyor).
 */
class AnaEtkinlik : Activity() {
    private val u get() = application as MaestroUygulamasi
    private val ana = Handler(Looper.getMainLooper())
    private lateinit var kok: FrameLayout
    private lateinit var not: TextView
    private var web: WebView? = null
    private var yenidenYukle: Runnable? = null
    private var cokme = 0
    private val durumDinleyici: () -> Unit = { ana.post { notGuncelle() } }
    private var sayfaAcilis = 0L
    /** Ekran beklemeden döndü: sayfa tazelenir (Activity durup başladıysa sayfa zaten yeni; iki kez yüklenmez). */
    private val ekranDinleyici: () -> Unit = {
        ana.post { if (web != null && System.currentTimeMillis() - sayfaAcilis > 3000) { sayfaKapat(); sayfaAc() } }
    }
    /** Dinlemenin durumu sayfaya (gösterge ve canlı altyazı; metin yalnız ekranda). */
    private val dinlemeSayfasi: (String) -> Unit = { json ->
        ana.post { web?.evaluateJavascript("window.maestroTvDinleme&&maestroTvDinleme($json)", null) }
    }
    /** Ses televizyona geçti ama mikrofon izni yok (Fire OS geri almış olabilir): izin penceresi açılır. */
    private val izinIsteyici: () -> Unit = { ana.post { izinIste("ses televizyonda") } }
    /** Yerel durdurma sözü: sayfanın çalan sesi hemen kesilir. */
    private val yerelKes: () -> Unit = { web?.evaluateJavascript("window.maestroTvTus&&maestroTvTus('dur')", null) }
    // Kumanda katmanı (sayfa istediği tuşları bildirir) ve Grafana panosu görünümü
    private val kumanda = Kumanda { ad -> web?.evaluateJavascript("window.maestroTvTus&&maestroTvTus('$ad')", null) }
    private lateinit var pano: PanoGorunumu
    /** Kamera durumu sayfaya (gösterge, Nöbetçi görünümü) ve nöbet önizlemesi (küçük JPEG; yalnız cihazda). */
    private val kameraSayfasi: (String) -> Unit = { json ->
        ana.post { web?.evaluateJavascript("window.maestroTvKamera&&maestroTvKamera($json)", null); kameraGostergesi(json) }
    }
    /** Kamera açıkken Grafana görünümü Maestro sayfasını örter: gösterge o zaman yerli (sayfanınki görünmez). */
    private lateinit var kameraYerli: TextView
    @Volatile private var kameraAcik = false
    private fun kameraGostergesi(json: String? = null) {
        if (json != null) kameraAcik = try { org.json.JSONObject(json).optBoolean("acik") } catch (e: Exception) { false }
        if (!::kameraYerli.isInitialized || !::pano.isInitialized) return
        kameraYerli.visibility = if (kameraAcik && pano.acik) View.VISIBLE else View.GONE
        if (kameraYerli.visibility == View.VISIBLE) kameraYerli.bringToFront()
    }
    private val kameraOnizleme: (String) -> Unit = { d ->
        if (d.startsWith("data:image/jpeg;base64,") && d.all { it.isLetterOrDigit() || it in "+/=:;,-" })
            ana.post { web?.evaluateJavascript("window.maestroTvNobetKare&&maestroTvNobetKare('$d')", null) }
    }
    private val anaIsleri = object : AnaIsleri {
        override fun panoAc(adres: String, baslik: String, olcek: Int) { ana.post { if (web != null) pano.ac(adres, baslik, olcek); kameraGostergesi() } }
        override fun panoKapat() { ana.post { pano.kapat(); kameraGostergesi() } }
        override fun kumandaDurumu(json: String) { kumanda.istek = KumandaIstegi.coz(json) }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        kok = FrameLayout(this).apply { setBackgroundColor(Color.parseColor("#05060F")) }
        not = TextView(this).apply {
            setTextColor(Color.parseColor("#A9B1CC")); textSize = 20f; gravity = Gravity.CENTER
            setPadding(96, 24, 96, 24)
            setBackgroundColor(Color.parseColor("#E60D1122"))
            visibility = View.GONE
        }
        kok.addView(not, FrameLayout.LayoutParams(FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.WRAP_CONTENT,
            Gravity.BOTTOM or Gravity.CENTER_HORIZONTAL).apply { bottomMargin = 54 })
        setContentView(kok)
        kameraYerli = TextView(this).apply {
            text = "●  KAMERA AÇIK"; setTextColor(Color.parseColor("#FECACA")); textSize = 14f; letterSpacing = 0.12f
            setPadding(28, 10, 28, 10); setBackgroundColor(Color.parseColor("#E6280A0E")); visibility = View.GONE
        }
        kok.addView(kameraYerli, FrameLayout.LayoutParams(FrameLayout.LayoutParams.WRAP_CONTENT, FrameLayout.LayoutParams.WRAP_CONTENT,
            Gravity.TOP or Gravity.END).apply { topMargin = 28; rightMargin = 96 })
        pano = PanoGorunumu(this, kok, { u.vekil() }, { gorunur -> web?.visibility = if (gorunur) View.VISIBLE else View.INVISIBLE },
            { web?.evaluateJavascript("window.maestroTvPano&&maestroTvPano({durum:'coktu'})", null) })
        if (savedInstanceState == null) niyetIsle(intent)
        else onayGeriYukle(savedInstanceState)          // özgün niyet ilk açılışta işlendi; ikinci kez sorulmaz
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        niyetIsle(intent)
    }

    override fun onStart() {
        super.onStart()
        try { startForegroundService(Intent(this, AjanServisi::class.java)) } catch (e: Exception) { Gunluk.yaz("servis başlatılamadı: ${e.javaClass.simpleName}") }
        u.ajan.dinleyiciler.add(durumDinleyici)
        u.ekranAcildi.add(ekranDinleyici)
        u.dinleyici.sayfaDinleyicileri.add(dinlemeSayfasi)
        u.dinleyici.izinIsteyicileri.add(izinIsteyici)
        u.yerelKesDinleyicileri.add(yerelKes)
        u.kamera.sayfaDinleyicileri.add(kameraSayfasi)   // kamera göstergesi ve Nöbetçi
        u.kamera.onizlemeDinleyicileri.add(kameraOnizleme)
        u.ajan.baslat()
        u.anaGorunurluk(true)
        u.yoklamaYap("on_plan")                         // her açılışta izinsiz aygıt yoklaması (`tv ac` de tetikler)
        if (u.kimlik.oku() != null) sayfayiGoster()      // kimlik yoksa karar onResume'da
    }

    /** Kod ekranına geçiş kararı burada: durmuş etkinliğe gelen niyette onNewIntent, onStart'tan SONRA ama onResume'dan önce gelir. */
    override fun onResume() {
        super.onResume()
        onde = true
        acilisUygula()
    }

    override fun onPause() {
        onde = false
        super.onPause()
    }

    private var onde = false

    private fun sayfayiGoster() {
        if (!sayfaBildirildi) { sayfaBildirildi = true; u.anaSayfaGorunur(true) }
        sayfaAc()
    }

    /** Sayfa, kod ekranı ya da bekleme ([EslestirmeAkisi.acilis]). Önde değilken bir şey açılmaz; dönüşte onResume karar verir. */
    private fun acilisUygula(hata: String? = null) {
        if (hata != null) kodEkraniHatasi = hata
        if (!onde || isFinishing || isDestroyed) return
        when (akis.acilis(u.kimlik.oku() != null)) {
            EslestirmeAkisi.Acilis.SAYFA -> sayfayiGoster()
            EslestirmeAkisi.Acilis.BEKLE -> {}
            EslestirmeAkisi.Acilis.KOD_EKRANI -> {           // eşleştirince AnaEtkinlik yeniden açılır
                startActivity(Intent(this, EslestirmeEtkinligi::class.java)
                    .addFlags(Intent.FLAG_ACTIVITY_REORDER_TO_FRONT)          // zaten açıksa ikinci kopyası açılmasın
                    .putExtra(EslestirmeEtkinligi.HATA, kodEkraniHatasi))
                finish()
            }
        }
    }

    /** Kod ekranında gösterilecek neden (ör. niyetle gelen kod geçersiz). */
    private var kodEkraniHatasi: String? = null

    /** Sayfa görünürlüğü uygulamaya bildirildi mi (arka plan ses istemcisi yalnız sayfa görünmüyorken bağlıdır). */
    private var sayfaBildirildi = false

    override fun onStop() {
        u.ajan.dinleyiciler.remove(durumDinleyici)
        u.ekranAcildi.remove(ekranDinleyici)
        u.dinleyici.sayfaDinleyicileri.remove(dinlemeSayfasi)
        u.dinleyici.izinIsteyicileri.remove(izinIsteyici)
        u.yerelKesDinleyicileri.remove(yerelKes)
        u.kamera.sayfaDinleyicileri.remove(kameraSayfasi)
        u.kamera.onizlemeDinleyicileri.remove(kameraOnizleme)
        u.anaGorunurluk(false)
        sayfaKapat()
        if (sayfaBildirildi) { sayfaBildirildi = false; u.anaSayfaGorunur(false) }   // Tanı açıldıysa da: yerli ses istemcisi devralır
        u.sesOdagi.birak()
        super.onStop()
    }

    // ------------------------------------------------------------------------------------------------ sayfa
    private fun sayfaAc() {
        if (web != null) return
        val v = u.vekil()
        val w = WebView(this)
        WebKurulum.kur(w, v.koken, object : WebOlaylari {
            override fun anaHata(durum: Int) = ana.post { yuklenemedi(durum) }.let {}
            override fun yuklendi(url: String) = ana.post { if (web === w) notGuncelle() }.let {}
            override fun cizerOldu(coktu: Boolean) = ana.post { cizerOldu(w) }.let {}
        })
        w.addJavascriptInterface(AnaKoprusu(u, anaIsleri), "MaestroTv")
        kok.addView(w, 0, FrameLayout.LayoutParams(FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT))
        web = w
        sayfaAcilis = System.currentTimeMillis()
        w.requestFocus()
        w.loadUrl(v.adres() + "masa/tv")
        notGuncelle()
    }

    private fun sayfaKapat() {
        yenidenYukle?.let { ana.removeCallbacks(it) }
        yenidenYukle = null
        if (::pano.isInitialized) pano.kapat()          // sayfa giderse pano da (yeni sayfa panelden yeniden alır)
        kumanda.sifirla()
        val w = web ?: return
        web = null
        kok.removeView(w)
        w.stopLoading()
        w.loadUrl("about:blank")
        w.destroy()
    }

    private fun yuklenemedi(durum: Int) {
        val d = u.vekil().durum()
        val neden = when {
            d.biletHata.isNotEmpty() -> AjanIstemcisi.biletHataMetni(d.biletHata)
            durum == 403 -> "Maestro bu televizyona kapalı (izin). Konsolda bu ajanın masa iznini açın."
            durum == -1 -> "Sayfa açılamadı (ağ)."
            else -> "Sayfa açılamadı (HTTP $durum)."
        }
        notGoster("$neden 15 sn sonra yeniden denenecek.")
        yenidenYukle?.let { ana.removeCallbacks(it) }
        // yenidenYukle yüklemeden önce boşaltılır: notGuncelle yalnız o null iken gizler; dolu kalsaydı sayfa düzelse de not
        // ("masa bileti alınamadı", "HTTP 503") ekranda kalırdı.
        val r = Runnable { yenidenYukle = null; web?.reload() }
        yenidenYukle = r
        ana.postDelayed(r, 15_000)
    }

    private fun cizerOldu(w: WebView) {
        if (web !== w) return
        cokme++
        sayfaKapat()
        notGoster("Sayfa çizicisi kapandı ($cokme. kez); yeniden açılıyor.")
        ana.postDelayed({ if (web == null && !isFinishing) sayfaAc() }, if (cokme > 3) 30_000L else 2_000L)
    }

    private fun notGoster(m: String) { not.text = m; not.visibility = View.VISIBLE }

    /** Ajanın durumu sayfanın altında kısa not olarak (bağlıyken gizli). */
    private fun notGuncelle() {
        val a = u.ajan
        val m = when {
            u.kimlik.bozukMu() -> "Kimlik okunamadı (Keystore). Menü → Tanı → Yeniden eşleştir."
            a.durum == AjanIstemcisi.Durum.IPTAL -> "Bu televizyonun kimliği merkezde iptal edilmiş. Menü → Tanı → Yeniden eşleştir."
            a.durum == AjanIstemcisi.Durum.KOPUK -> "Merkeze bağlanılamıyor: ${a.sonHata}"
            a.izinler?.masa == false -> AjanIstemcisi.biletHataMetni("masa_izin_yok")
            else -> ""
        }
        if (m.isEmpty()) { if (yenidenYukle == null) not.visibility = View.GONE } else notGoster(m)
    }

    // ------------------------------------------------------------------------------------------------ kumanda
    override fun dispatchKeyEvent(e: KeyEvent): Boolean {
        if (e.repeatCount == 0) u.dinleyici.tusKaydi(e.keyCode, e.action)   // tanı: mikrofon tuşu uygulamaya olay olarak geliyor mu
        if (kumanda.isle(e)) return true                // sayfanın istediği tuşlar (pano, Grafana, Nöbetçi)
        if (e.action == KeyEvent.ACTION_DOWN) {
            when (e.keyCode) {
                KeyEvent.KEYCODE_MENU -> { startActivity(Intent(this, TaniEtkinligi::class.java)); return true }
                KeyEvent.KEYCODE_MEDIA_PLAY_PAUSE, KeyEvent.KEYCODE_MEDIA_STOP -> {
                    web?.evaluateJavascript("window.maestroTvTus&&maestroTvTus('dur')", null)
                    u.arkaPlanSes.kes()
                    u.dinleyici.kumandaKes()                 // dinlerken turun seslendirmesi de durur (panele "kes")
                    return true
                }
                KeyEvent.KEYCODE_DPAD_CENTER, KeyEvent.KEYCODE_ENTER -> {
                    web?.evaluateJavascript("window.maestroTvTus&&maestroTvTus('sec')", null)
                    if (e.repeatCount == 0 && !mikrofonIzni()) izinIste("Seç")
                }
            }
        }
        return super.dispatchKeyEvent(e)
    }

    // ------------------------------------------------------------------------------------------------ dinleme (bas-konuş)
    private fun mikrofonIzni() = checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED

    /** Mikrofon izni penceresi (Fire TV'de kumandayla onaylanır); verilince dinleme hazır olur. */
    private fun izinIste(neden: String) {
        if (mikrofonIzni() || izinPenceresi) return
        izinPenceresi = true
        izinIstemi = android.os.SystemClock.elapsedRealtime()
        Gunluk.yaz("dinleme için mikrofon izni isteniyor ($neden)")
        notGoster("Kumandanın mikrofon tuşuyla konuşabilmeniz için mikrofon iznini onaylayın.")
        requestPermissions(arrayOf(Manifest.permission.RECORD_AUDIO), IZIN_DINLEME)
    }

    private var izinIstemi = 0L
    private var izinPenceresi = false

    override fun onRequestPermissionsResult(kod: Int, izinler: Array<out String>, sonuclar: IntArray) {
        if (kod != IZIN_DINLEME) return
        izinPenceresi = false
        u.dinleyici.guncelle()
        u.yoklamaYap("izin")
        if (sonuclar.isNotEmpty() && sonuclar[0] == PackageManager.PERMISSION_GRANTED) {
            Gunluk.yaz("mikrofon izni verildi (dinleme)")
            notGuncelle()
            u.dinleyici.izinVerildi()
            return
        }
        val hemen = android.os.SystemClock.elapsedRealtime() - izinIstemi < 600
        Gunluk.yaz("mikrofon izni verilmedi (dinleme${if (hemen) ", pencere çıkmadı" else ""})")
        notGoster("Mikrofon izni verilmedi; televizyon dinleyemez." +
            if (hemen) " Elle: adb shell pm grant $packageName android.permission.RECORD_AUDIO" else "")
        ana.postDelayed({ notGuncelle() }, 8000)
    }

    // ------------------------------------------------------------------------------------------------ eşleştirme niyeti
    private val akis = EslestirmeAkisi()
    private var onayPenceresi: AlertDialog? = null

    private fun niyetIsle(i: Intent?) {
        if (i == null) return
        // Aygıt yoklaması: adb `--ez yokla true` (ya da `--ez tani true`: Tanı ekranı da açılır) veya
        // `maestro-ajan tv baglanti <tv> "https://…/tv/yokla" --uygulama com.ubden.maestro.tv`. Yalnız izin gerektirmeyen
        // okuma; sonuç merkeze bilgi.android.yoklama ile gider. Kayıt ya da çekim YOK (o denemeler yalnız kumandayla).
        val tani = i.getBooleanExtra("tani", false)
        if (i.getBooleanExtra("yokla", false) || tani || (i.action == Intent.ACTION_VIEW && Eslestirme.yoklamaMi(i.dataString))) {
            i.removeExtra("yokla"); i.removeExtra("tani")
            if (i.action == Intent.ACTION_VIEW) i.data = null
            u.yoklamaYap("istek")
            Gunluk.yaz("aygıt yoklaması istendi (niyet${if (tani) ", tanı" else ""})")
            if (tani) startActivity(Intent(this, TaniEtkinligi::class.java))
            else { notGoster("Aygıt yoklaması merkeze yollanıyor."); ana.postDelayed({ notGuncelle() }, 6000) }
            return
        }
        val istek = try {
            Eslestirme.eklerden(i.getStringExtra("kod"), i.getStringExtra("merkez"), i.getStringExtra("ad"), BuildConfig.VARSAYILAN_MERKEZ)
                ?: (if (i.action == Intent.ACTION_VIEW) Eslestirme.baglantidan(i.dataString) else null)
        } catch (e: IllegalArgumentException) {
            kodEkraniHatasi = "Eşleştirme isteği geçersiz: ${e.message}"
            notGoster("Eşleştirme isteği geçersiz: ${e.message}")
            return
        } ?: return
        i.removeExtra("kod"); i.data = null
        istekIsle(istek)
    }

    /** Eşleştirme isteği: onay gerekiyorsa pencere, gerekmiyorsa kayıt ([Eslestirme.onayGerekir]). */
    private fun istekIsle(istek: Eslestirme.Istek) {
        kodEkraniHatasi = null
        if (akis.suruyor) { notGoster("Bir eşleştirme sürüyor; bitince yeniden deneyin."); return }
        val mevcut = u.kimlik.oku()                             // bozuk kimlikte null
        val gecerli = mevcut != null && mevcut.durum != "iptal"
        if (Eslestirme.onayGerekir(istek, BuildConfig.VARSAYILAN_MERKEZ, u.kimlik.merkez(), gecerli)) onaySor(istek, mevcut)
        else eslestir(istek)
    }

    /**
     * Kumandayla onay. Etkinlik dışa açıktır: isteği cihazdaki başka bir uygulama da yollamış olabilir. Merkez televizyonu
     * yöneteceği için makine adı büyük yazılır ve odak "Vazgeç"tedir (yanlışlıkla basılan Seç onaylamasın). Pencere açıkken
     * yeni istek gelirse eskisinin yerine geçer; Geri "Vazgeç" sayılır; arka plana düşünce pencere durur.
     */
    private fun onaySor(istek: Eslestirme.Istek, mevcut: Kimlik?) {
        val eski = onayPenceresi
        val no = akis.sor(istek)
        val konak = Eslestirme.konak(istek.merkez)
        val metin = SpannableStringBuilder(konak)
        metin.setSpan(RelativeSizeSpan(1.6f), 0, konak.length, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)
        metin.setSpan(StyleSpan(Typeface.BOLD), 0, konak.length, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)
        metin.append("\n${istek.merkez}\nKod: ${Eslestirme.goster(istek.kod)}\n\n")
        if (mevcut != null) metin.append("Televizyon şu an ${mevcut.ad.ifEmpty { mevcut.ajanId }} adıyla " +
            "${Eslestirme.konak(mevcut.merkez)} merkezine kayıtlı; onaylarsanız o kayıt bu televizyondan silinir.\n\n")
        metin.append("Bu merkez televizyonun ekranını, izin verdiyseniz kamerasını ve mikrofonunu kullanabilir.")
        val p = AlertDialog.Builder(this)
            .setTitle("Bu televizyon şu merkeze bağlansın mı?")
            .setMessage(metin)
            .setPositiveButton("Eşleştir") { _, _ -> akis.onayla(no)?.let { eslestir(it) } }
            .setNegativeButton("Vazgeç", null)
            .create()
        p.setCanceledOnTouchOutside(false)
        p.setOnShowListener { p.getButton(AlertDialog.BUTTON_NEGATIVE)?.requestFocus() }
        p.setOnDismissListener {
            if (akis.kapandi(no)) { onayPenceresi = null; acilisUygula() }
        }
        onayPenceresi = p
        p.create()
        p.getButton(AlertDialog.BUTTON_NEGATIVE)?.isFocusedByDefault = true      // onShow'dan önceki ilk odak da "Vazgeç"
        p.show()
        eski?.dismiss()
    }

    /** Onay beklerken etkinlik yeniden oluşturulursa (yapılandırma değişti, süreç öldü) aynı soru yeniden sorulur. */
    override fun onSaveInstanceState(b: Bundle) {
        super.onSaveInstanceState(b)
        val i = akis.bekleyen ?: return
        b.putStringArray(BEKLEYEN, arrayOf(i.kod, i.merkez, i.ad ?: ""))
    }

    private fun onayGeriYukle(b: Bundle) {
        val d = b.getStringArray(BEKLEYEN) ?: return
        if (d.size == 3) istekIsle(Eslestirme.Istek(d[0], d[1], d[2].ifEmpty { null }))
    }

    override fun onDestroy() {
        onayPenceresi?.let { it.setOnDismissListener(null); it.dismiss() }      // etkinlik giderken pencere sızmasın
        onayPenceresi = null
        super.onDestroy()
    }

    companion object {
        private const val IZIN_DINLEME = 51
        private const val BEKLEYEN = "bekleyen_eslestirme"
    }

    private fun eslestir(istek: Eslestirme.Istek) {
        if (!akis.basla()) return
        notGoster("Eşleştiriliyor: ${Eslestirme.goster(istek.kod)} → ${istek.merkez}")
        Thread({
            val sonuc = try {
                val k = Kayit.kaydol(u.http, istek.merkez, istek.kod, istek.ad ?: u.bilgi.cihazAdi(), u.bilgiJson())
                u.kimlikKaydet(k)
                null
            } catch (e: KayitHatasi) { e.message } catch (e: Exception) { "Eşleştirilemedi (${e.javaClass.simpleName})." }
            ana.post {
                akis.bitti()
                if (isDestroyed) return@post
                if (sonuc == null) {
                    notGoster("Eşleştirildi. Merkeze bağlanılıyor…")
                    ana.postDelayed({ notGuncelle() }, 4000)
                    sayfaKapat(); acilisUygula()
                } else {
                    notGoster(sonuc)
                    acilisUygula(sonuc)                          // kimlik yoksa kod ekranı nedeniyle birlikte açılır
                }
            }
        }, "maestro-eslestir").start()
    }
}
