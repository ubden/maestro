package com.ubden.maestro.tv.ajan

import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONObject
import java.io.IOException

/** Eşleştirme başarısız; [mesaj] ekranda gösterilir (Türkçe, kısa). */
class KayitHatasi(mesaj: String) : Exception(mesaj)

/** POST {merkez}/kayit {kod, ad, bilgi} → {ajan_id, belirtec, ad}. Belirteç yalnız bu yanıtta görünür. */
object Kayit {
    fun kaydol(http: OkHttpClient, merkez: String, kod: String, ad: String?, bilgi: JSONObject): Kimlik {
        val govde = Protokol.kayitIstegi(Eslestirme.kodDuzle(kod), ad ?: "", bilgi)
        val istek = Request.Builder().url(merkez.trimEnd('/') + "/kayit")
            .post(govde.toRequestBody("application/json; charset=utf-8".toMediaType()))
            .build()
        val yanit = try { http.newCall(istek).execute() } catch (e: IOException) {
            throw KayitHatasi("Merkeze ulaşılamadı (${e.javaClass.simpleName}). Ağ bağlantısını ve merkez adresini denetleyin.")
        }
        yanit.use { y ->
            val metin = y.body?.string()?.take(64 * 1024) ?: ""
            when (y.code) {
                200 -> {
                    val k = Protokol.kayitYanitiCoz(metin) ?: throw KayitHatasi("Merkezin yanıtı anlaşılamadı.")
                    return Kimlik(k.ajanId, k.belirtec, k.ad, merkez.trimEnd('/'), "etkin")
                }
                403 -> throw KayitHatasi(if (Protokol.hataKodu(metin) == "kod_gecersiz")
                    "Kod geçersiz, kullanılmış ya da süresi dolmuş (15 dk). Yeni kod alın: maestro-ajan kod --ad \"Oturma odası\""
                else "Merkez kaydı reddetti (HTTP 403).")
                429 -> throw KayitHatasi("Çok sık denendi; bir dakika bekleyip yeniden deneyin.")
                404 -> throw KayitHatasi("Merkez adresi yanlış görünüyor (HTTP 404). Örnek: https://maestro.example.com/pwa/ajan")
                in 300..399 -> throw KayitHatasi("Merkez yönlendiriyor (HTTP ${y.code}); son adresi yazın.")
                else -> throw KayitHatasi("Merkez HTTP ${y.code} döndü.")
            }
        }
    }
}
