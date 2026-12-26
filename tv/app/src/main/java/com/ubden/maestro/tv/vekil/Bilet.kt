package com.ubden.maestro.tv.vekil

import okhttp3.HttpUrl
import okhttp3.HttpUrl.Companion.toHttpUrlOrNull
import java.net.InetAddress

/** Merkezin verdiği masa bileti. [deger] gizlidir: günlüğe, adrese ve sayfaya yazılmaz. */
class Bilet(val deger: String, val sureMs: Long, val merkez: String) {
    override fun toString() = "Bilet(sure=${sureMs / 1000} sn, merkez=$merkez)"
}

/** Bilet alınamadı; [kod] protokolün hata kodudur (masa_yok, masa_izin_yok, bilet_gecersiz, cevrimdisi...). */
class BiletHatasi(val kod: String, aciklama: String = "masa bileti alınamadı ($kod)") : Exception(aciklama)

/** Bileti verir; [yenile] boş değilse o bileti aynı aileden yeniler. Bekletir (en çok ~20 sn). */
fun interface BiletKaynagi {
    @Throws(BiletHatasi::class)
    fun al(yenile: String?): Bilet
}

/** Vekilin kendi sunduğu yerel dosyalar (önekli /_tv/ altında; tanı sayfası). */
fun interface YerelKaynak {
    /** Ad (ör. "tani.html") için içerik ve tür; yoksa null. */
    fun oku(ad: String): Pair<ByteArray, String>?
}

object MerkezAdresi {
    /** Merkez adresi: yalnız https; düz http yalnız geri döngüde (geliştirme, sınama). Kullanıcı bilgisi, sorgu, parça yok. */
    fun denetle(ham: String): HttpUrl {
        val u = ham.trim().toHttpUrlOrNull() ?: throw BiletHatasi("gecersiz_merkez", "merkez adresi geçersiz")
        if (u.username.isNotEmpty() || u.password.isNotEmpty() || u.encodedQuery != null || u.encodedFragment != null) {
            throw BiletHatasi("gecersiz_merkez", "merkez adresi geçersiz")
        }
        if (u.scheme == "http" && !geriDongu(u.host)) {
            throw BiletHatasi("gecersiz_merkez", "merkeze yalnız HTTPS ile gidilir (${u.host})")
        }
        return u
    }

    fun geriDongu(host: String): Boolean {
        if (host == "localhost") return true
        val sayisal = host.matches(Regex("""\d{1,3}(\.\d{1,3}){3}""")) || host.contains(':')
        if (!sayisal) return false
        return try { InetAddress.getByName(host).isLoopbackAddress } catch (e: Exception) { false }
    }

    /** {merkez}/masa{yol}?{sorgu}: merkezde istenecek adres (yol ve sorgu tünel kuralından geçmiş olmalı). */
    fun hedef(merkez: String, yol: String, sorgu: String): String {
        val taban = denetle(merkez).toString().trimEnd('/')
        return taban + "/masa" + yol + (if (sorgu.isNotEmpty()) "?$sorgu" else "")
    }
}
