package com.ubden.maestro.tv.ajan

import com.ubden.maestro.tv.vekil.BiletHatasi
import com.ubden.maestro.tv.vekil.MerkezAdresi
import okhttp3.HttpUrl
import okhttp3.HttpUrl.Companion.toHttpUrlOrNull

/**
 * Eşleştirme girdisinin denetimi (saf; sınanır). Kod üç yoldan gelir:
 *  1. adb: `am start -n com.ubden.maestro.tv/.AnaEtkinlik --es kod XXXX-XXXX [--es merkez URL] [--es ad "Oturma odası"]`
 *  2. `maestro-ajan tv baglanti <tv> "https://maestro.example.com/pwa/ajan/tv/eslestir?kod=XXXXXXXX"
 *     --uygulama com.ubden.maestro.tv` (VIEW niyeti)
 *  3. Kod ekranı (kumandayla).
 * İlk iki yolu cihazdaki başka bir uygulama da kullanabilir; [onayGerekir] hangisinin kumandayla onay istediğini söyler.
 */
object Eslestirme {
    /** Crockford base32 (I, L, O, U yok); merkezin kod alfabesi. */
    private const val ALFABE = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
    const val KOD_UZUNLUGU = 8
    const val BAGLANTI_SONU = "/tv/eslestir"
    /** Aygıt yoklaması bağlantısı: https://<merkez>/<taban>/tv/yokla; kod taşımaz, yalnız yoklamayı başlatır. */
    const val YOKLAMA_SONU = "/tv/yokla"

    /** protokol.KodDuzle: büyük harf, tire ve boşluk atılır, O→0, I/L→1. */
    fun kodDuzle(s: String): String {
        val b = StringBuilder()
        for (c in s.uppercase()) {
            when (c) {
                '-', ' ', '\t', '\r', '\n' -> {}
                'O' -> b.append('0')
                'I', 'L' -> b.append('1')
                else -> b.append(c)
            }
        }
        return b.toString()
    }

    fun kodGecerli(s: String): Boolean {
        val k = kodDuzle(s)
        return k.length == KOD_UZUNLUGU && k.all { it in ALFABE }
    }

    /** Merkez taban adresi (ör. https://maestro.example.com/pwa/ajan): https; geçersizse null. Sondaki bölü atılır. */
    fun merkezDuzle(ham: String?): String? {
        if (ham.isNullOrBlank()) return null
        return try {
            MerkezAdresi.denetle(ham).toString().trimEnd('/')
        } catch (e: BiletHatasi) { null }
    }

    /** Görünen ad: en çok 64 harf, denetim karakteri yok; boşsa null (merkez kodun adını ya da cihaz adını kullanır). */
    fun adDuzle(ham: String?): String? {
        val s = (ham ?: "").filter { !it.isISOControl() }.trim().take(64)
        return s.ifEmpty { null }
    }

    data class Istek(val kod: String, val merkez: String, val ad: String?)

    /**
     * Niyetle gelen istek kumandayla onay ister mi. Onaysız yalnız: geçerli kimlik yokken, derlemenin varsayılan merkezine
     * ya da bu televizyonun daha önce eşleştiği merkeze (kodu yalnız o merkez üretebilir).
     */
    fun onayGerekir(istek: Istek, varsayilanMerkez: String, eskiMerkez: String?, kimlikGecerli: Boolean): Boolean {
        if (kimlikGecerli) return true
        return istek.merkez != merkezDuzle(varsayilanMerkez) && istek.merkez != merkezDuzle(eskiMerkez)
    }

    /** Onay penceresinde büyük yazılan makine adı; varsayılan dışı port varsa onunla. */
    fun konak(merkez: String): String {
        val u = merkez.toHttpUrlOrNull() ?: return merkez
        return if (u.port == HttpUrl.defaultPort(u.scheme)) u.host else "${u.host}:${u.port}"
    }

    /** Niyetin ekleri (kod, merkez, ad); kod yoksa null, bozuksa IllegalArgumentException. */
    fun eklerden(kod: String?, merkez: String?, ad: String?, varsayilanMerkez: String): Istek? {
        if (kod.isNullOrBlank()) return null
        require(kodGecerli(kod)) { "eşleştirme kodu geçersiz" }
        val m = merkezDuzle(if (merkez.isNullOrBlank()) varsayilanMerkez else merkez)
        requireNotNull(m) { "merkez adresi gerekli (https)" }
        return Istek(kodDuzle(kod), m, adDuzle(ad))
    }

    /** VIEW niyetinin adresi: https://<makine>/<taban>/tv/eslestir?kod=..&ad=..; merkez = https://<makine>/<taban>. */
    fun baglantidan(adres: String?): Istek? {
        val u = adres?.toHttpUrlOrNull() ?: return null
        if (u.scheme != "https" && !MerkezAdresi.geriDongu(u.host)) return null
        val yol = u.encodedPath
        if (!yol.endsWith(BAGLANTI_SONU)) return null
        val kod = u.queryParameter("kod") ?: return null
        if (!kodGecerli(kod)) throw IllegalArgumentException("eşleştirme kodu geçersiz")
        val taban = u.newBuilder().query(null).fragment(null).encodedPath(yol.removeSuffix(BAGLANTI_SONU).ifEmpty { "/" })
            .build().toString().trimEnd('/')
        val merkez = merkezDuzle(taban) ?: throw IllegalArgumentException("merkez adresi geçersiz")
        return Istek(kodDuzle(kod), merkez, adDuzle(u.queryParameter("ad")))
    }

    /** VIEW niyetinin adresi aygıt yoklaması mı (https ya da geri döngü, yol /tv/yokla ile biter). */
    fun yoklamaMi(adres: String?): Boolean {
        val u = adres?.toHttpUrlOrNull() ?: return false
        if (u.scheme != "https" && !MerkezAdresi.geriDongu(u.host)) return false
        return u.encodedPath.endsWith(YOKLAMA_SONU)
    }

    /** Ekranda gösterilecek biçim: ABCD-EFGH. */
    fun goster(kod: String): String {
        val k = kodDuzle(kod)
        return if (k.length == KOD_UZUNLUGU) k.substring(0, 4) + "-" + k.substring(4) else k
    }
}
