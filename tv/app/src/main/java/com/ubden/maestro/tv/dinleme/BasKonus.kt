package com.ubden.maestro.tv.dinleme

import kotlin.math.log10
import kotlin.math.roundToInt

/**
 * Televizyonun mikrofonu KUMANDANIN mikrofon tuşudur (bas-konuş).
 *
 * Fire OS 8'de ölçüldü (Android 11, 32 bit): ses girişleri listesindeki "yerleşik mikrofon" (tür 15, adres
 * "bottom", 16 kHz) kumandanın ses kanalıdır. Maestro TV öndeyken ve mikrofonu açıkken tuş basılı tutulunca ses uygulamaya
 * gelir; tuş basılı değilken AudioRecord hiç veri vermez (okuma boş döner) ya da sıfır verir. Kameranın USB mikrofonu Fire OS'ta
 * ses girişi olarak HİÇ görünmez (denenen kaynak/hız/kanal birleşimlerinin hiçbiri sürekli akış vermedi).
 *
 * Tek ayar ([MikrofonAyari]): MIC kaynağı, 48 kHz, mono, PCM16 (tuş basılıyken akış %99, tepe -46 dBFS ölçüldü;
 * Android 16 kHz aygıt biçiminden yükseltir, biz 16 kHz'e indiririz). "Veri gelmiyor" hata DEĞİLDİR: tuş basılmamıştır.
 */
object MikrofonAyari {
    const val KAYNAK = 1          // android.media.MediaRecorder.AudioSource.MIC
    const val HIZ = 48000
    const val AD = "MIC@48000 mono PCM16"
}

/**
 * Bas-konuş algılayıcı (saf, birim sınamalı; kayıt iş parçacığından çağrılır): okuma sonuçlarından tuşun basılıp bırakıldığını
 * çıkarır. Sıfır olmayan ilk veri = BASILDI; basılıyken [BIRAKMA_MS] veri gelmezse ya da [SIFIR_MS] boyunca yalnız sıfır gelirse
 * = BIRAKILDI (tuş bırakma söz sonudur: hızlı kesinleştirme). Yalnız sıfırlardan oluşan veri basış sayılmaz.
 */
class BasKonusAlgilayici(private val birakmaMs: Long = BIRAKMA_MS, private val sifirMs: Long = SIFIR_MS) {
    sealed class Olay {
        object Yok : Olay()
        object Basildi : Olay()
        data class Birakildi(val neden: String, val sureMs: Long) : Olay()   // neden: "veri_kesildi" | "sifir"
    }

    var basili = false; private set
    private var basAn = 0L
    private var sonVeri = -1L
    private var sifirBas = -1L

    /** Okunan parça: [tepe] mutlak tepe genliği (0..32768), [an] ms. */
    fun veri(tepe: Int, an: Long): Olay {
        sonVeri = an
        if (tepe == 0) { if (sifirBas < 0) sifirBas = an } else sifirBas = -1
        if (!basili) {
            if (tepe == 0) return Olay.Yok
            basili = true; basAn = an
            return Olay.Basildi
        }
        if (sifirBas >= 0 && an - sifirBas >= sifirMs) return birak("sifir", sifirBas)
        return Olay.Yok
    }

    /** Okuma boş döndü. */
    fun bos(an: Long): Olay =
        if (basili && sonVeri >= 0 && an - sonVeri >= birakmaMs) birak("veri_kesildi", sonVeri) else Olay.Yok

    private fun birak(neden: String, son: Long): Olay {
        basili = false; sifirBas = -1
        return Olay.Birakildi(neden, maxOf(0L, son - basAn))
    }

    companion object {
        /** Basılıyken bu kadar veri gelmezse tuş bırakılmıştır (aygıt sesi 20-60 ms'lik parçalarla verir). */
        const val BIRAKMA_MS = 350L
        /** Basılıyken bu kadar yalnız sıfır gelirse tuş bırakılmıştır. */
        const val SIFIR_MS = 400L

        /** 16 bit örneğin mutlak tepesi → dBFS (bir ondalık); 0 → null. */
        fun dbfs(tepe: Int): Double? = if (tepe <= 0) null else (20 * log10(minOf(1.0, tepe / 32768.0)) * 10).roundToInt() / 10.0
    }
}

/**
 * 48 kHz mono PCM16'dan 16 kHz'e (saf, birim sınamalı): üç örneğin ortalaması (basit alçak geçiren + seyreltme; konuşma için
 * yeterli). Çağrılar arasında artanlar saklanır.
 */
class Indirgeyici {
    private var toplam = 0
    private var say = 0

    fun indir(g: ShortArray, n: Int): ShortArray {
        val cikti = ShortArray((say + n) / 3)
        var j = 0
        for (i in 0 until n) {
            toplam += g[i]; say++
            if (say == 3) { cikti[j++] = (toplam / 3).toShort(); toplam = 0; say = 0 }
        }
        return cikti
    }
}
