package com.ubden.maestro.tv.ajan

import android.content.Context
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyInfo
import android.security.keystore.KeyProperties
import android.util.Base64
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.SecretKeyFactory
import javax.crypto.spec.GCMParameterSpec

/** Ajan kimliği (belirteç yalnız şifreli saklanır; günlüğe, sayfaya ve köprüye hiç çıkmaz). */
data class Kimlik(val ajanId: String, val belirtec: String, val ad: String, val merkez: String, val durum: String) {
    override fun toString() = "Kimlik($ajanId, $ad, $merkez, $durum)"
}

/**
 * Kimliği uygulamaya özel depoda saklar. Belirteç Android Keystore'daki çıkarılamaz AES-256-GCM anahtarıyla şifrelenir
 * (anahtar uygulama verisinden okunamaz; donanım destekliyse TEE'de durur). Anahtar kaybolursa (uygulama verisi silindi,
 * Keystore sıfırlandı) belirteç çözülemez: kimlik "bozuk" sayılır ve yeniden eşleştirme gerekir.
 */
class KimlikDeposu(baglam: Context) {
    private val tercih = baglam.getSharedPreferences("maestro_kimlik", Context.MODE_PRIVATE)

    companion object {
        private const val TAKMA_AD = "maestro_tv_kimlik"
        private const val DONUSUM = "AES/GCM/NoPadding"
    }

    private fun anahtar(): SecretKey {
        val ks = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        (ks.getKey(TAKMA_AD, null) as? SecretKey)?.let { return it }
        val kg = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore")
        kg.init(
            KeyGenParameterSpec.Builder(TAKMA_AD, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                .setKeySize(256)
                .build()
        )
        return kg.generateKey()
    }

    private fun sifrele(acik: String): String {
        val c = Cipher.getInstance(DONUSUM)
        c.init(Cipher.ENCRYPT_MODE, anahtar())
        val iv = c.iv
        val veri = c.doFinal(acik.toByteArray(Charsets.UTF_8))
        return Base64.encodeToString(iv + veri, Base64.NO_WRAP)
    }

    private fun coz(sifreli: String): String {
        val ham = Base64.decode(sifreli, Base64.NO_WRAP)
        val c = Cipher.getInstance(DONUSUM)
        c.init(Cipher.DECRYPT_MODE, anahtar(), GCMParameterSpec(128, ham, 0, 12))
        return String(c.doFinal(ham, 12, ham.size - 12), Charsets.UTF_8)
    }

    /** Kayıtlı kimlik; yoksa ya da çözülemiyorsa null. */
    fun oku(): Kimlik? {
        val id = tercih.getString("ajan_id", null) ?: return null
        val sifreli = tercih.getString("belirtec", null) ?: return null
        val belirtec = try { coz(sifreli) } catch (e: Exception) { return null }
        return Kimlik(id, belirtec, tercih.getString("ad", "") ?: "", tercih.getString("merkez", "") ?: "",
            tercih.getString("durum", "etkin") ?: "etkin")
    }

    /** Kimlik var ama belirteç çözülemiyor (Keystore anahtarı yok): yeniden eşleştirme gerekir. */
    fun bozukMu(): Boolean = tercih.contains("ajan_id") && oku() == null

    fun ajanId(): String? = tercih.getString("ajan_id", null)

    /** Kayıtlı merkez adresi; belirteç çözülemese de (bozuk kimlik) okunur. */
    fun merkez(): String? = tercih.getString("merkez", null)

    fun yaz(k: Kimlik) {
        tercih.edit()
            .putString("ajan_id", k.ajanId).putString("belirtec", sifrele(k.belirtec))
            .putString("ad", k.ad).putString("merkez", k.merkez).putString("durum", k.durum)
            .commit()
    }

    fun adYaz(ad: String) { tercih.edit().putString("ad", ad).apply() }
    fun durumYaz(durum: String) { tercih.edit().putString("durum", durum).commit() }
    fun sil() { tercih.edit().clear().commit() }

    /** Keystore anahtarının yeri: "donanim", "yazilim" ya da "bilinmiyor". */
    @Suppress("DEPRECATION")
    fun keystoreDuzeyi(): String = try {
        val a = anahtar()
        val bilgi = SecretKeyFactory.getInstance(a.algorithm, "AndroidKeyStore").getKeySpec(a, KeyInfo::class.java) as KeyInfo
        if (bilgi.isInsideSecureHardware) "donanim" else "yazilim"
    } catch (e: Exception) { "bilinmiyor" }

    // Son tanı sonucu ve sayfa durumu (gizli değer içermez; merkeze bilgi.android ile gider).
    fun taniYaz(json: String) { tercih.edit().putString("tani", json).apply() }
    fun tani(): String? = tercih.getString("tani", null)
}
