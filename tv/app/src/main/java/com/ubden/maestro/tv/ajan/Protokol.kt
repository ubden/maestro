package com.ubden.maestro.tv.ajan

import org.json.JSONArray
import org.json.JSONObject

/**
 * Ajan ↔ merkez protokolünün (protokol/PROTOKOL.md, sürüm 1) bu uygulamanın kullandığı alt kümesi: kayıt, merhaba,
 * hosgeldin, nabiz, bilgi, gorev → bitti (desteklenmiyor), iptal, izinler, masa_bilet_iste / masa_bilet, veda.
 * Görev çalıştırılmaz: televizyon uygulaması "ekran + hoparlör + mikrofon" ucudur (yetenekler: tv_ekran, ses_cikis,
 * izin, ses_giris).
 */
object Protokol {
    const val SURUM = 1
    const val EN_BUYUK_CERCEVE = 1 shl 20
    const val VARSAYILAN_NABIZ_SN = 20

    const val YETENEK_TV_EKRAN = "tv_ekran"
    const val YETENEK_SES_CIKIS = "ses_cikis"
    const val YETENEK_IZIN = "izin"
    /** Uygulama kendi mikrofonundan dinleyebilir (etkin uç; panel bekleyip dinlemeyi buraya alır). */
    const val YETENEK_SES_GIRIS = "ses_giris"
    val YETENEKLER = listOf(YETENEK_TV_EKRAN, YETENEK_SES_CIKIS, YETENEK_IZIN, YETENEK_SES_GIRIS)

    const val KAPANIS_YERINE_GECILDI = 4001
    const val KAPANIS_IPTAL = 4003

    const val VEDA_DURDURULDU = "durduruldu"
    const val VEDA_KAPANIS = "kapanis"
    const val VEDA_UYKU = "uyku"

    const val HATA_DESTEKLENMIYOR = "desteklenmiyor"

    // ------------------------------------------------------------------------------------------------ ajan → merkez
    fun merhaba(surum: String, bilgi: JSONObject): String =
        JSONObject().put("t", "merhaba").put("surum", surum).put("protokol", SURUM).put("bilgi", bilgi).toString()

    fun nabiz(): String = JSONObject().put("t", "nabiz").toString()

    fun bilgi(bilgi: JSONObject): String = JSONObject().put("t", "bilgi").put("bilgi", bilgi).toString()

    fun veda(neden: String): String = JSONObject().put("t", "veda").put("neden", neden).toString()

    /** Her görev reddedilir: bu uç görev çalıştırmaz. */
    fun desteklenmiyor(gorev: String): String =
        JSONObject().put("t", "bitti").put("gorev", gorev).put("kod", -1).put("hata", HATA_DESTEKLENMIYOR).toString()

    /** [oturum]: Android'de tek süreç; bileti alan sürecin uid'i (Linux yerel masa biletiyle aynı anlam). */
    fun masaBiletIste(istek: String, oturum: Long, yenile: String?): String {
        val o = JSONObject().put("t", "masa_bilet_iste").put("istek", istek).put("oturum", oturum)
        if (!yenile.isNullOrEmpty()) o.put("yenile", yenile)
        return o.toString()
    }

    fun kayitIstegi(kod: String, ad: String, bilgi: JSONObject): String =
        JSONObject().put("kod", kod).put("ad", ad).put("bilgi", bilgi).toString()

    // ------------------------------------------------------------------------------------------------ merkez → ajan
    sealed class Gelen {
        data class Hosgeldin(val ajanId: String, val ad: String, val sunucuSurum: String, val nabizSn: Int) : Gelen()
        data class Gorev(val gorev: String, val tur: String) : Gelen()
        data class Iptal(val gorev: String) : Gelen()
        data class MasaBilet(val istek: String, val bilet: String?, val sureSn: Int, val hata: String?) : Gelen()
        data class Izinler(val masa: Boolean, val dinleme: Boolean, val el: Boolean) : Gelen()
        data class Bilinmeyen(val t: String) : Gelen()
    }

    /** Çerçeveyi çözer; bozuk JSON ya da "t"siz çerçeve null (yok sayılır). */
    fun coz(metin: String): Gelen? {
        val o = try { JSONObject(metin) } catch (e: Exception) { return null }
        val t = o.optString("t", "")
        if (t.isEmpty()) return null
        return when (t) {
            "hosgeldin" -> Gelen.Hosgeldin(o.optString("ajan_id"), o.optString("ad"), o.optString("sunucu_surum"),
                o.optInt("nabiz_sn", VARSAYILAN_NABIZ_SN).let { if (it <= 0) VARSAYILAN_NABIZ_SN else it })
            "gorev" -> Gelen.Gorev(o.optString("gorev"), o.optString("tur"))
            "iptal" -> Gelen.Iptal(o.optString("gorev"))
            "masa_bilet" -> Gelen.MasaBilet(o.optString("istek"), o.optString("bilet").ifEmpty { null },
                o.optInt("sure_sn", 0), o.optString("hata").ifEmpty { null })
            "izinler" -> Gelen.Izinler(o.optBoolean("masa"), o.optBoolean("dinleme"), o.optBoolean("el"))
            else -> Gelen.Bilinmeyen(t)
        }
    }

    data class KayitYaniti(val ajanId: String, val belirtec: String, val ad: String)

    fun kayitYanitiCoz(metin: String): KayitYaniti? {
        val o = try { JSONObject(metin) } catch (e: Exception) { return null }
        val id = o.optString("ajan_id"); val b = o.optString("belirtec")
        if (!Regex("aj_[0-9a-f]{12}").matches(id) || b.length < 20) return null
        return KayitYaniti(id, b, o.optString("ad"))
    }

    /** Hata gövdesindeki kod ({"hata":"kod_gecersiz"}); yoksa null. */
    fun hataKodu(govde: String?): String? = try { JSONObject(govde ?: "").optString("hata").ifEmpty { null } } catch (e: Exception) { null }

    /** JSON dizisi (Kotlin listesinden). */
    fun dizi(liste: List<Any?>): JSONArray = JSONArray().apply { liste.forEach { put(it) } }
}
