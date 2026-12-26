package com.ubden.maestro.tv.dinleme

import android.Manifest
import android.content.Context
import android.content.pm.PackageManager
import com.ubden.maestro.tv.ajan.Protokol
import com.ubden.maestro.tv.vekil.Bilet
import okhttp3.OkHttpClient
import org.json.JSONArray
import org.json.JSONObject
import java.text.SimpleDateFormat
import java.util.ArrayDeque
import java.util.Date
import java.util.Locale
import java.util.concurrent.CopyOnWriteArrayList
import java.util.concurrent.Executors
import java.util.concurrent.ScheduledFuture
import java.util.concurrent.TimeUnit

/**
 * Televizyonun dinlemesi: KUMANDANIN mikrofon tuşu (bas-konuş). Tuş basılı tutulunca ses
 * Maestro TV'ye gelir; ses girişlerindeki "yerleşik mikrofon" kumandanın ses kanalıdır. Zincir: [SesYakalayici] (MIC 48 kHz
 * mono, Maestro TV öndeyken hep açık; tuş basılı değilken veri yok: bekleme, hata değil) → tuş basıldı: televizyon etkin uç
 * değilse etkin ucu alır (kasıtlı eylem; panel sesi de televizyona alır), Maestro televizyonda konuşuyorsa ses yerelde ve
 * panelde HEMEN kesilir (bas-konuş araya girer; tuş basılı değilken mikrofon sessiz olduğundan yankı yok) → ses ElevenLabs
 * gerçek zamanlı tanımaya ([SttIstemcisi]; belirteç panelden, yalnız etkin uca) → tuş bırakıldı: söz sonu, hemen
 * kesinleştirilir ve gelen kesin metin panele `kullanici` (`bas_konus`: panel yankı kapısını uygulamaz) olarak gider.
 *
 * Etkinlik kısa süre durursa (Alexa katmanı, kısa geçiş) panele "dinleyemez" hemen bildirilmez: [ONDE_TOLERANS_MS].
 * Tanılama: son bas-konuş sözlerinin zamanları, görülen tuş olayları ve etkinlik geçişleri [ozet]te
 * (merkezde `bilgi.android.yoklama.dinleme`).
 *
 * Bütün durum tek iş parçacığında ([is_]) değişir; mikrofon, tanıma ve panel geri çağrıları buraya aktarılır.
 */
class Dinleyici(
    private val baglam: Context,
    private val http: OkHttpClient,
    biletAl: () -> Bilet,
    biletUnut: () -> Unit,
    private val izinler: () -> Protokol.Gelen.Izinler?,
    private val ekranAcik: () -> Boolean,
    val calma: CalmaDurumu,
    private val yerelKes: () -> Unit,
    private val gunluk: (String) -> Unit,
    private val onemliDegisim: () -> Unit,
) {
    private val is_ = Executors.newSingleThreadScheduledExecutor { r -> Thread(r, "maestro-dinleme").apply { isDaemon = true } }
    private val ag = Executors.newSingleThreadExecutor { r -> Thread(r, "maestro-dinleme-ag").apply { isDaemon = true } }
    private val belirtec = BelirtecKaynagi(http, biletAl, biletUnut)
    private val baglanti = DinlemeBaglantisi(http, biletAl, biletUnut,
        acildi = { is_.execute { panelAcildi() } },
        olay = { o -> is_.execute { panelOlayi(o) } },
        koptu = { _ -> is_.execute { panelBagli = false; kosulGuncelle("panel koptu") } },
        gunluk = gunluk)
    private val yakalayici = SesYakalayici(baglam, gunluk)
    /** Sayfaya (TV sayfası, `maestroTvDinleme`) giden durum; AnaEtkinlik kaydolur. */
    val sayfaDinleyicileri = CopyOnWriteArrayList<(String) -> Unit>()
    /** Arka planda mikrofon açık mı değişti (kalıcı bildirim ve ön plan servis türü). */
    val mikrofonDinleyicileri = CopyOnWriteArrayList<(Boolean) -> Unit>()
    /** Ses televizyona geçti ama mikrofon izni yok (Fire OS izni geri almış olabilir): görünür etkinlik izni ister. */
    val izinIsteyicileri = CopyOnWriteArrayList<() -> Unit>()

    // ---------- panelden ----------
    @Volatile private var acik = false
    @Volatile var ben = false; private set
    @Volatile private var ucAd = ""
    @Volatile private var sesTv = false
    @Volatile var arkaDinle = false; private set
    @Volatile private var panelBagli = false
    @Volatile private var etkinIdi = false
    // ---------- yerel ----------
    @Volatile private var ondeMi = false
    @Volatile private var ondeRapor = false          // panele bildirilen: önde olmama kısa süre (Alexa katmanı) bildirilmez
    private var ondeIsi: ScheduledFuture<*>? = null
    @Volatile private var duraklatildi = false
    @Volatile private var kaynakHatasi = false
    private var bildirilen: Pair<Boolean, String?>? = null
    private var yenidenIsi: ScheduledFuture<*>? = null
    // ---------- bas-konuş sözü ----------
    private var segment = 0
    private var basili = false
    private var segBas = 0L
    private var segBit = 0L
    private var alBekleniyor = false
    private var alAn = 0L
    private val onTampon = ArrayDeque<ShortArray>()
    private var stt: SttIstemcisi? = null
    private var sttSeg = -1
    private var birakildi = false
    private var kesinlemeAn = 0L
    private val birikim = StringBuilder()
    private var sonKismi = ""
    private var kesinIsi: ScheduledFuture<*>? = null
    private var bostaIsi: ScheduledFuture<*>? = null
    private var olcum: JSONObject? = null
    @Volatile private var durum = "kapali"
    @Volatile private var sonNeden = "etkin_uc_kapali"
    @Volatile private var sonHata = ""
    private val sayac = mutableMapOf("bas" to 0, "soz" to 0, "red" to 0, "kes" to 0, "stt" to 0, "stt_hata" to 0, "belirtec_hata" to 0, "bos" to 0)
    private val sozler = ArrayDeque<JSONObject>()        // son bas-konuş sözlerinin ölçümleri (metin yok)
    private val tuslar = ArrayDeque<JSONObject>()        // son görülen tuş olayları (tanı: mikrofon tuşu uygulamaya geliyor mu)
    private val etkinlik = ArrayDeque<JSONObject>()      // son önde/arka plan geçişleri (tanı: Alexa katmanı)
    @Volatile private var bildirilenMikrofon = false
    @Volatile private var sonIzinIstegi = 0L
    @Volatile private var gecisIstendi = -GECIS_IZIN_MS

    private fun simdi() = System.nanoTime() / 1_000_000
    private fun saat() = SimpleDateFormat("HH:mm:ss", Locale.ROOT).format(Date())
    private fun yaz(s: String) = try { gunluk("dinleme: $s") } catch (e: Exception) {}
    private fun kayitIzni() = baglam.checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED
    private fun halka(l: ArrayDeque<JSONObject>, o: JSONObject, n: Int) = synchronized(l) { l.addLast(o); while (l.size > n) l.removeFirst() }

    // ================================================================================================ dışarıdan
    /** Kimlik var: panel bağlantısını kurar (zaten kuruluysa bir şey yapmaz). */
    fun baslat() { baglanti.baslat(); guncelle() }

    fun durdur() { baglanti.durdur(); is_.execute { panelBagli = false; kosulGuncelle("durdu") } }

    /** Ekran, izin ya da merkez izinleri değişmiş olabilir. */
    fun guncelle() { is_.execute { kosulGuncelle(null) } }

    /** Maestro sayfası (ya da Tanı) göründü / gizlendi. Gizlenince panele [ONDE_TOLERANS_MS] sonra bildirilir. */
    fun onde(v: Boolean) {
        is_.execute {
            if (ondeMi != v) halka(etkinlik, JSONObject().put("an", saat()).put("onde", v), 8)
            ondeMi = v
            ondeIsi?.cancel(false)
            if (v) ondeRapor = true
            else ondeIsi = is_.schedule(Runnable { ondeRapor = ondeMi; kosulGuncelle(null) }, ONDE_TOLERANS_MS, TimeUnit.MILLISECONDS)
            kosulGuncelle(null)
        }
    }

    /** Tanı'nın "Mikrofonu dene"si kaydı kullanırken asıl dinleme durur. */
    fun duraklat(v: Boolean) {
        duraklatildi = v
        try { is_.submit(Runnable { kosulGuncelle(if (v) "tanı" else null) }).get(3, TimeUnit.SECONDS) } catch (e: Exception) {}
    }

    /** Kumandada Oynat/Duraklat: sayfa sesi zaten kesti; televizyon etkin uçsa panele de `kes` (turun seslendirmesi durur). */
    fun kumandaKes() { is_.execute { if (ben && acik) baglanti.gonder(PanelIleti.kes("kumanda")) } }

    /** Mikrofon izni verildi (Seç ya da otomatik istek): ses televizyondaysa dinleme de buraya gelir. */
    fun izinVerildi() {
        is_.execute {
            kosulGuncelle("izin verildi")
            val istendi = sesTv || simdi() - gecisIstendi < GECIS_IZIN_MS
            if (istendi && !ben && panelBagli && kosul(true).dinleyebilir()) baglanti.gonder(PanelIleti.al("izin_verildi", dinleyebilir = true))
        }
    }

    /** Tanı: etkinliğin gördüğü tuş olayı (mikrofon tuşu uygulamaya geliyor mu). */
    fun tusKaydi(kod: Int, eylem: Int) {
        halka(tuslar, JSONObject().put("an", saat()).put("kod", kod).put("eylem", if (eylem == 0) "bas" else "birak"), 10)
    }

    fun durumJson(): String = sayfaDurumu(durum, "", sonNeden).toString()

    /** bilgi.android.yoklama.dinleme: durum, sayılar ve bas-konuş ölçümleri (metin yok). */
    fun ozet(): JSONObject {
        val o = JSONObject().put("durum", durum).put("acik", acik).put("ben", ben).put("panel", panelBagli).put("mikrofon", yakalayici.acik)
            .put("neden", sonNeden).put("ayar", MikrofonAyari.AD).put("aygit", yakalayici.aygit).put("onde", ondeMi)
        if (sonHata.isNotEmpty()) o.put("son_hata", sonHata.take(120))
        synchronized(sayac) { o.put("sayac", JSONObject(sayac as Map<*, *>)) }
        synchronized(sozler) { if (sozler.isNotEmpty()) o.put("bas_konus", JSONArray(sozler.toList())) }
        synchronized(tuslar) { if (tuslar.isNotEmpty()) o.put("tuslar", JSONArray(tuslar.toList())) }
        synchronized(etkinlik) { if (etkinlik.isNotEmpty()) o.put("etkinlik", JSONArray(etkinlik.toList())) }
        return o
    }

    // ================================================================================================ panel
    private fun panelAcildi() {
        panelBagli = true
        val k = kosul(true)
        bildirilen = k.dinleyebilir() to neden(k)
        baglanti.gonder(PanelIleti.merhaba(k.dinleyebilir(), neden(k), etkinIdi))
        kosulGuncelle("panel bağlandı")
    }

    private fun panelOlayi(o: PanelIleti.Olay) {
        when (o) {
            is PanelIleti.Olay.EtkinUc -> {
                val eski = ben
                val eskiSes = sesTv
                acik = o.acik; ben = o.acik && o.ben; ucAd = o.ad; arkaDinle = o.tvArkaDinle; sesTv = o.ses == "televizyon"
                etkinIdi = ben
                if (eski != ben) yaz(if (ben) "etkin uç bu televizyon (neden=${o.neden})" else "etkin uç başka yerde: ${o.ad.ifEmpty { "boş" }} (neden=${o.neden})")
                if (ben && alBekleniyor) {
                    alBekleniyor = false
                    olcum?.put("etkin_bekleme_ms", simdi() - alAn)
                    sttAc()                                     // basılıyken biriken ses tanımaya gider
                }
                if (sesTv && !eskiSes && !kayitIzni()) izinIste()
                kosulGuncelle(null)
                if (eski != ben) onemliDegisim()
            }
            is PanelIleti.Olay.EtkinUcRed -> {
                val m = PanelIleti.redMetni(o.neden, o.metin)
                yaz("üstlenme reddedildi: ${o.neden}")
                if (alBekleniyor) { alBekleniyor = false; segmentiBirak("red") }
                sayfaya(durum, "", "red:$m")
            }
            is PanelIleti.Olay.UcAc -> {
                // "televizyona geç": panel geçmeden önce dinleyebilir olmamızı istiyor. İzin yoksa izin penceresi (verilince
                // izinVerildi dinlemeyi ve sesi buraya alır); önde değilsek yapılacak bir şey yok (panel gerçeği söyler)
                gecisIstendi = simdi()
                if (!kayitIzni()) { sonIzinIstegi = 0L; izinIste() } else kosulGuncelle("geçiş isteği")
            }
            is PanelIleti.Olay.KapiRed -> {
                if (o.neden == "etkin_uc" || !o.sessiz) sayfaya(durum, "", "not:" + o.metin.ifBlank { "Söz kabul edilmedi." })
                if (o.neden == "etkin_uc") say("red")
            }
            else -> {}
        }
    }

    /** Ses televizyonda ama izin yok: görünür etkinlik izin penceresini açar (en çok dakikada bir). */
    private fun izinIste() {
        val an = simdi()
        if (an - sonIzinIstegi < 60_000 || !ondeMi) return
        sonIzinIstegi = an
        yaz("ses televizyonda, mikrofon izni yok: izin isteniyor")
        for (f in izinIsteyicileri) try { f() } catch (e: Exception) {}
    }

    // ================================================================================================ koşul
    /** [rapor]: panele bildirilen koşul (önde olmama kısa süre tolere edilir); değilse kaydın koşulu. */
    private fun kosul(rapor: Boolean = false) = DinlemeKosulu(acik, ben, izinler()?.dinleme, kayitIzni(), ekranAcik(),
        if (rapor) ondeRapor || ondeMi else ondeMi, arkaDinle, duraklatildi, panelBagli)

    private fun neden(k: DinlemeKosulu): String? = k.engel() ?: if (kaynakHatasi) "kaynak_yok" else null

    private fun kosulGuncelle(sebep: String?) {
        val r = kosul(true)
        val dn = r.dinleyebilir() && !kaynakHatasi
        val n = neden(r)
        if (panelBagli && bildirilen != (dn to n)) {
            bildirilen = dn to n
            baglanti.gonder(PanelIleti.durum(dn, n))
        }
        val k = kosul()
        val gerek = k.dinlemeli() && !kaynakHatasi
        if (gerek && !yakalayici.acik) mikrofonAc()
        else if (!gerek && yakalayici.acik) mikrofonKapat(sebep ?: k.kapaliNedeni())
        if (!gerek) {
            sonNeden = if (kaynakHatasi && k.engel() == null) "kaynak_yok" else k.kapaliNedeni()
            if (durum != "kapali") { durum = "kapali"; sayfaya("kapali", "", sonNeden) }
        } else if (durum == "kapali") { durum = "hazir"; sonNeden = ""; sayfaya("hazir", "", "") }
        mikrofonBildir()
    }

    private fun mikrofonBildir() {
        val m = yakalayici.acik && arkaDinle
        if (m != bildirilenMikrofon) { bildirilenMikrofon = m; for (f in mikrofonDinleyicileri) try { f(m) } catch (e: Exception) {} }
    }

    // ================================================================================================ mikrofon
    private fun mikrofonAc() {
        val hata = yakalayici.baslat(alici)
        if (hata == null) {
            sonHata = ""
            durum = "hazir"; sonNeden = ""
            sayfaya("hazir", "", "")
            if (ben) belirtecHazirla()
            onemliDegisim()
            return
        }
        sonHata = hata
        yaz("mikrofon açılamadı: $hata")
        if (hata == "izin_yok") { onemliDegisim(); return }    // kosulGuncelle izni yeniden okur ("izin_yok" bildirilir)
        kaynakHatasiKur()
    }

    /** Kayıt açılamadı ya da durdu (izin dışı): 10 sn sonra yeniden denenir; o sürede panele "dinleyemez (kaynak_yok)". */
    private fun kaynakHatasiKur() {
        kaynakHatasi = true
        yenidenIsi?.cancel(false)
        yenidenIsi = is_.schedule(Runnable { kaynakHatasi = false; kosulGuncelle(null) }, YENIDEN_MS, TimeUnit.MILLISECONDS)
        kosulGuncelle(null)
        onemliDegisim()
    }

    private fun mikrofonKapat(neden: String) {
        yakalayici.durdur()
        if (basili || alBekleniyor) segmentiBirak("mikrofon kapandı")
        sttKapat("mikrofon kapandı")
        yaz("mikrofon kapandı ($neden)")
        onemliDegisim()
    }

    private val alici = object : SesYakalayici.Alici {
        override fun basildi(ilkParca: Int) { is_.execute { tusBasildi(ilkParca) } }
        override fun kare(pcm: ShortArray, n: Int) { val c = pcm.copyOf(n); is_.execute { kareIsle(c) } }
        override fun birakildi(neden: String, sureMs: Long, tepeDbfs: Double?) { is_.execute { tusBirakildi(neden, sureMs, tepeDbfs) } }
        override fun duzey(tepeDbfs: Double?) { is_.execute { if (basili) sayfaya("duyuyor", birikim.toString(), "", tepeDbfs) } }
        override fun hata(neden: String, izin: Boolean) { is_.execute { kayitHatasi(neden, izin) } }
    }

    private fun kayitHatasi(neden: String, izin: Boolean) {
        sonHata = neden
        yaz("kayıt durdu: $neden")
        if (basili || alBekleniyor) segmentiBirak("kayıt durdu")
        if (!izin) { kaynakHatasiKur(); return }
        kosulGuncelle(null)
        onemliDegisim()
    }

    // ================================================================================================ bas-konuş
    private fun tusBasildi(ilkParca: Int) {
        segment++; say("bas")
        basili = true; birakildi = false
        segBas = simdi(); segBit = 0
        birikim.setLength(0); sonKismi = ""
        onTampon.clear()
        kesinIsi?.cancel(false); bostaIsi?.cancel(false)
        olcum = JSONObject().put("an", saat()).put("ilk_parca", ilkParca).put("etkin_idi", ben)
        // Maestro televizyonda konuşuyorsa bas-konuş ARAYA GİRER: ses yerelde ve panelde hemen kesilir
        val calarken = calma.konusuyor()
        if (!ben) {
            alBekleniyor = true; alAn = segBas
            baglanti.gonder(PanelIleti.al("bas_konus", dinleyebilir = true))
        }
        if (calarken) {
            try { yerelKes() } catch (e: Exception) {}
            baglanti.gonder(PanelIleti.kes("bas_konus"))
            say("kes"); olcum?.put("araya_girdi", true)
        }
        if (ben) sttAc()
        durum = "duyuyor"
        sayfaya("duyuyor", "", "")
    }

    private fun kareIsle(pcm: ShortArray) {
        if (!basili) return
        val s = stt
        if (s != null && sttSeg == segment && !alBekleniyor) s.gonder(pcm, pcm.size)
        else { onTampon.addLast(pcm); while (onTampon.size > ON_TAMPON_EN_COK) onTampon.removeFirst() }
    }

    private fun tusBirakildi(neden: String, sureMs: Long, tepe: Double?) {
        if (!basili) return
        basili = false; birakildi = true
        segBit = simdi()
        olcum?.put("sure_ms", sureMs)?.put("bitis", neden)?.apply { tepe?.let { put("tepe_dbfs", it) } }
        if (sureMs < EN_KISA_MS) { segmentiBirak("çok kısa"); return }
        durum = "anliyor"
        sayfaya("anliyor", birikim.toString(), "")
        kesinle()
    }

    /** Tuş bırakıldı ve tanıma açıksa: kesinleştirme istenir; kesin metin gelince (en çok [KESIN_BEKLE_MS]) söz panele gider. */
    private fun kesinle() {
        val s = stt
        if (alBekleniyor || s == null || sttSeg != segment) return    // etkin uç/tanıma bekleniyor: açılınca kesinleşir
        s.gonder(ShortArray(1600), 1600, true)
        kesinlemeAn = simdi()
        val seg = segment
        kesinIsi?.cancel(false)
        val bekle = if (s.acik) KESIN_BEKLE_MS else KESIN_BEKLE_MS + 1500     // bağlantı daha açılıyor
        kesinIsi = is_.schedule(Runnable { if (segment == seg && birakildi) gonder("zaman aşımı") }, bekle, TimeUnit.MILLISECONDS)
    }

    private fun segmentiBirak(neden: String) {
        basili = false; birakildi = false; alBekleniyor = false
        onTampon.clear(); birikim.setLength(0)
        kesinIsi?.cancel(false)
        olcum?.let { it.put("sonuc", neden); halka(sozler, it, 5) }
        olcum = null
        say("bos")
        if (neden != "mikrofon kapandı" && neden != "kayıt durdu") { durum = "hazir"; sayfaya("hazir", "", if (neden == "çok kısa") "" else "not:Söz alınamadı ($neden).") }
        onemliDegisim()
    }

    // ================================================================================================ konuşma tanıma
    private fun sttAc() {
        val eski = stt
        if (eski != null && !eski.bitti) {
            sttSeg = segment
            akit(eski)
            return
        }
        val s = SttIstemcisi(http, olay = { k, o -> is_.execute { if (stt === k) sttOlay(o) } },
            kapandi = { k, neden -> is_.execute { if (stt === k) { stt = null; if (neden != "kapandı (1000)") yaz("tanıma bağlantısı kapandı: $neden") } } })
        stt = s
        sttSeg = segment
        say("stt")
        akit(s)                                         // biriken ses sıraya (bağlantı açılınca sırayla gider)
        val t0 = simdi()
        ag.execute {
            try {
                val tok = belirtec.al()
                is_.execute {
                    if (stt === s && !s.bitti) {
                        s.ac(tok)
                        olcum?.put("belirtec_ms", simdi() - t0)
                    }
                }
                belirtec.hazirla()
            } catch (e: BelirtecHatasi) {
                is_.execute { belirtecHatasi(s, e) }
            } catch (e: Exception) {
                is_.execute { belirtecHatasi(s, BelirtecHatasi("ag", e.javaClass.simpleName)) }
            }
        }
    }

    /** Basılıyken biriken ses tanımaya; tuş zaten bırakıldıysa hemen kesinleştirilir. */
    private fun akit(s: SttIstemcisi) {
        while (onTampon.isNotEmpty()) { val k = onTampon.removeFirst(); s.gonder(k, k.size) }
        if (birakildi) kesinle()
    }

    private fun belirtecHazirla() { ag.execute { try { belirtec.hazirla() } catch (e: Exception) {} } }

    private fun belirtecHatasi(s: SttIstemcisi, e: BelirtecHatasi) {
        say("belirtec_hata")
        sonHata = "belirteç: ${e.kod}"
        yaz("konuşma tanıma belirteci alınamadı: ${e.kod} (${e.message})")
        if (stt === s) { s.kapat(); stt = null }
        if (basili || birakildi) { segmentiBirak("belirteç ${e.kod}") }
    }

    private fun sttKapat(neden: String) {
        val s = stt ?: return
        stt = null
        s.kapat()
        if (neden == "sessizlik") yaz("tanıma bağlantısı kapatıldı (sessizlik)")
    }

    private fun sttOlay(o: SttIleti.Olay) {
        when (o) {
            is SttIleti.Olay.Kismi -> if (o.metin.isNotEmpty() && (basili || birakildi)) {
                if (sonKismi.isEmpty()) olcum?.put("ilk_kismi_ms", simdi() - segBas)
                sonKismi = o.metin
                sayfaya(durum, (if (birikim.isNotEmpty()) "$birikim " else "") + o.metin, "")
            }
            is SttIleti.Olay.Kesin -> {
                val t = o.metin.trim()
                if (t.isNotEmpty() && (basili || birakildi)) { if (birikim.isNotEmpty()) birikim.append(' '); birikim.append(t); sonKismi = "" }
                if (birakildi && kesinlemeAn > 0) gonder("kesin")
            }
            is SttIleti.Olay.Hata -> {
                say("stt_hata"); sonHata = "tanıma: ${o.mesaj}"
                yaz("tanıma hatası: ${o.tur} ${o.mesaj}")
                sttKapat("hata")
                if (basili || birakildi) segmentiBirak("tanıma hatası")
            }
            else -> {}
        }
    }

    /** Söz panele: birikim (kesin metinler; kesin gelmediyse son kısmi). */
    private fun gonder(neden: String) {
        if (!birakildi) return
        kesinIsi?.cancel(false)
        val metin = (if (birikim.isNotEmpty()) birikim.toString() else sonKismi).trim()
        val an = simdi()
        olcum?.put("kesin_ms", an - (if (kesinlemeAn > 0) kesinlemeAn else segBit))?.put("kesin", neden)
        birakildi = false; kesinlemeAn = 0
        if (metin.length < 2) { segmentiBirak("söz tanınmadı"); return }
        val ileti = PanelIleti.kullanici(metin, an - segBas, an - (if (segBit > 0) segBit else an), basKonus = true)
        birikim.setLength(0); sonKismi = ""
        if (ben && baglanti.gonder(ileti)) {
            say("soz")
            olcum?.put("sonuc", "gonderildi")?.put("toplam_ms", an - segBas)
            durum = "hazir"
            sayfaya("gonderildi", metin, "")
        } else {
            sonHata = "söz panele gönderilemedi"
            olcum?.put("sonuc", "gonderilemedi")
            durum = "hazir"
            sayfaya("hazir", "", "not:Söz panele gönderilemedi.")
        }
        olcum?.let { halka(sozler, it, 5) }
        olcum = null
        bostaIsi?.cancel(false)
        bostaIsi = is_.schedule(Runnable { if (!basili && !birakildi) sttKapat("sessizlik") }, BOSTA_MS, TimeUnit.MILLISECONDS)
        onemliDegisim()
    }

    // ================================================================================================ sayfa
    private fun sayfaDurumu(d: String, metin: String, neden: String, duzey: Double? = null): JSONObject =
        JSONObject().put("durum", d).put("metin", metin.takeLast(300)).put("neden", neden).put("ad", ucAd).put("ben", ben).put("acik", acik)
            .put("neden_metni", if (neden.startsWith("not:") || neden.startsWith("red:")) neden.substring(4) else DinlemeKosulu.nedenMetni(neden, ucAd))
            .apply { if (duzey != null) put("duzey", duzey) }

    private fun sayfaya(d: String, metin: String, neden: String, duzey: Double? = null) {
        val s = sayfaDurumu(d, metin, neden, duzey).toString()
        for (f in sayfaDinleyicileri) try { f(s) } catch (e: Exception) {}
    }

    private fun say(k: String) { synchronized(sayac) { sayac.put(k, (sayac[k] ?: 0) + 1) } }

    companion object {
        /** Etkinlik bu kadar önde değilse panele "dinleyemez (arka_plan)" bildirilir (Alexa katmanı gibi kısa geçişler sayılmaz). */
        const val ONDE_TOLERANS_MS = 12_000L
        /** Tuş bırakıldıktan sonra kesin metin en çok bu kadar beklenir (sonra son kısmi metin gider). */
        const val KESIN_BEKLE_MS = 2500L
        /** Bundan kısa basış söz sayılmaz (yanlışlıkla dokunma). */
        const val EN_KISA_MS = 300L
        /** Son sözden bu kadar sonra tanıma bağlantısı kapanır (yeni basışta yeniden açılır). */
        const val BOSTA_MS = 10_000L
        const val YENIDEN_MS = 10_000L
        /** Etkin uç ve tanıma açılırken biriken ses (en çok ~20 sn; 32 ms'lik kareler). */
        const val ON_TAMPON_EN_COK = 625
        /** "Televizyona geç" isteğinden sonra bu süre içinde mikrofon izni verilirse dinleme ve ses televizyona gelir. */
        const val GECIS_IZIN_MS = 120_000L
    }
}
