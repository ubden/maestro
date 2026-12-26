package com.ubden.maestro.tv.dinleme

import android.Manifest
import android.annotation.SuppressLint
import android.content.Context
import android.content.pm.PackageManager
import android.media.AudioFormat
import android.media.AudioRecord
import android.os.Process
import android.os.SystemClock
import com.ubden.maestro.tv.yoklama.YoklamaBicim

/**
 * Kumandanın mikrofon tuşundan ses (bas-konuş). Kayıt [MikrofonAyari] ile açılır ve Maestro TV öndeyken açık kalır:
 * tuş basılı değilken okuma boş döner (hata değil, bekleme), basılıyken ses gelir. Okuma bloklamaz; [BasKonusAlgilayici]
 * basışı ve bırakışı çıkarır. Yalnız basılıyken kareler (16 kHz mono PCM16, 512 örnek) verilir. Ses SAKLANMAZ: kareler yalnız
 * konuşma tanımaya gider.
 */
class SesYakalayici(private val baglam: Context, private val gunluk: (String) -> Unit) {
    interface Alici {
        /** Tuş basıldı: [ilkParca] ilk okumanın çerçeve sayısı (aygıtın tuştan önce biriktirdiği ses varsa büyük). */
        fun basildi(ilkParca: Int)
        /** 16 kHz'te 512 örneklik kare (32 ms); yalnız basılıyken. Tampon çağrıdan sonra yeniden kullanılır. */
        fun kare(pcm: ShortArray, n: Int)
        /** Tuş bırakıldı ([neden]: veri_kesildi | sifir; [sureMs]: basılı kalma süresi). */
        fun birakildi(neden: String, sureMs: Long, tepeDbfs: Double?)
        /** Basılıyken ~10 kez/sn anlık tepe (ekrandaki düzey). */
        fun duzey(tepeDbfs: Double?) {}
        /** Kayıt durdu: [izin] true ise izin geri alındı. */
        fun hata(neden: String, izin: Boolean)
    }

    @Volatile private var is_: Thread? = null
    @Volatile private var calisiyor = false
    /** Kaydın yönlendiği aygıt ("yerleşik mikrofon" = kumandanın ses kanalı). */
    @Volatile var aygit: String = ""; private set

    private fun izinli() = baglam.checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED

    /** Kaydı başlatır. Başarıda null, açılamazsa neden: "izin_yok" ya da "kaynak_yok: …". */
    @SuppressLint("MissingPermission")
    fun baslat(alici: Alici): String? {
        durdur()
        if (!izinli()) return "izin_yok"
        val kanal = AudioFormat.CHANNEL_IN_MONO
        val bicim = AudioFormat.ENCODING_PCM_16BIT
        val enAz = AudioRecord.getMinBufferSize(MikrofonAyari.HIZ, kanal, bicim)
        if (enAz <= 0) return "kaynak_yok: ${MikrofonAyari.HIZ} Hz desteklenmiyor"
        val r = try { AudioRecord(MikrofonAyari.KAYNAK, MikrofonAyari.HIZ, kanal, bicim, maxOf(enAz, MikrofonAyari.HIZ / 5 * 2)) } catch (e: Exception) {
            return "kaynak_yok: ${e.javaClass.simpleName}"
        }
        if (r.state != AudioRecord.STATE_INITIALIZED) { r.release(); return "kaynak_yok: hazırlanamadı" }
        try { r.startRecording() } catch (e: SecurityException) { r.release(); return "izin_yok" } catch (e: Exception) {
            r.release(); return "kaynak_yok: ${e.javaClass.simpleName}"
        }
        if (r.recordingState != AudioRecord.RECORDSTATE_RECORDING) { r.release(); return "kaynak_yok: kayıt başlamadı" }
        aygit = try { r.routedDevice?.let { d -> YoklamaBicim.sesTuru(d.type) + (d.address?.let { a -> if (a.isNotEmpty()) " $a" else "" } ?: "") } } catch (e: Exception) { null } ?: ""
        calisiyor = true
        val t = Thread({ oku(r, alici) }, "maestro-mikrofon")
        is_ = t
        t.start()
        gunluk("dinleme: mikrofon açık (${MikrofonAyari.AD}, aygıt $aygit); kumandanın mikrofon tuşu bekleniyor")
        return null
    }

    private fun oku(r: AudioRecord, alici: Alici) {
        try { Process.setThreadPriority(Process.THREAD_PRIORITY_URGENT_AUDIO) } catch (e: Exception) {}
        val okuma = ShortArray(MikrofonAyari.HIZ / 50)                 // 20 ms
        val kare = ShortArray(KARE)
        var kareDolu = 0
        var indir = Indirgeyici()
        val tus = BasKonusAlgilayici()
        var segTepe = 0
        var duzeyTepe = 0
        var duzeyAn = 0L
        var hata: String? = null
        var izin = false
        try {
            while (calisiyor) {
                val n = r.read(okuma, 0, okuma.size, AudioRecord.READ_NON_BLOCKING)
                val an = SystemClock.elapsedRealtime()
                if (n < 0) { hata = "okuma hatası $n"; izin = n == AudioRecord.ERROR_INVALID_OPERATION && !izinli(); break }
                if (n == 0) {
                    val o = tus.bos(an)
                    if (o is BasKonusAlgilayici.Olay.Birakildi) { kareDolu = 0; alici.birakildi(o.neden, o.sureMs, BasKonusAlgilayici.dbfs(segTepe)) }
                    try { Thread.sleep(10) } catch (e: InterruptedException) { break }
                    continue
                }
                var tepe = 0
                for (i in 0 until n) { val v = okuma[i].toInt(); val m = if (v < 0) -v else v; if (m > tepe) tepe = m }
                when (val o = tus.veri(tepe, an)) {
                    is BasKonusAlgilayici.Olay.Basildi -> { segTepe = 0; kareDolu = 0; duzeyAn = 0L; indir = Indirgeyici(); alici.basildi(n) }
                    is BasKonusAlgilayici.Olay.Birakildi -> { kareDolu = 0; alici.birakildi(o.neden, o.sureMs, BasKonusAlgilayici.dbfs(segTepe)) }
                    else -> {}
                }
                if (!tus.basili) continue
                if (tepe > segTepe) segTepe = tepe
                if (tepe > duzeyTepe) duzeyTepe = tepe
                if (an - duzeyAn >= 100) { duzeyAn = an; val d = duzeyTepe; duzeyTepe = 0; try { alici.duzey(BasKonusAlgilayici.dbfs(d)) } catch (e: Exception) {} }
                for (v in indir.indir(okuma, n)) {
                    kare[kareDolu++] = v
                    if (kareDolu == KARE) { alici.kare(kare, KARE); kareDolu = 0 }
                }
            }
        } catch (e: SecurityException) {
            hata = "izin_yok"; izin = true
        } catch (e: Exception) {
            hata = "${e.javaClass.simpleName}: ${e.message?.take(80) ?: ""}"
        } finally {
            try { r.stop() } catch (e: Exception) {}
            try { r.release() } catch (e: Exception) {}
            kare.fill(0); okuma.fill(0)
        }
        if (hata != null && calisiyor) {
            calisiyor = false
            alici.hata(if (izin) "izin_yok" else hata, izin)
        }
    }

    fun durdur() {
        calisiyor = false
        val t = is_ ?: return
        is_ = null
        if (t !== Thread.currentThread()) try { t.join(1500) } catch (e: InterruptedException) {}
    }

    val acik: Boolean get() = calisiyor

    companion object {
        const val KARE = 512
    }
}
