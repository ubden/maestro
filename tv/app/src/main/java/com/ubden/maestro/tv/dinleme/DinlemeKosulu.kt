package com.ubden.maestro.tv.dinleme

/**
 * Televizyon ne zaman dinler (saf; birim sınamalı). Mikrofon KUMANDANIN tuşudur (bas-konuş), ses yalnız
 * tuş basılıyken gelir. Bu yüzden kayıt, etkin uç olmasa da Maestro TV öndeyken açık kalır ("hazır"): tuşa basmak kasıtlı
 * bir eylemdir ve televizyonu etkin uç yapar. Gizlilik kuralı sürer: merkezde dinleme izni (üst sınır), uygulamanın mikrofon
 * izni, ekran açık ve Maestro sayfası (ya da Tanı) önde olmalı (ya da panel arka planda dinlemeye izin verdiyse).
 *
 * `dinleyebilir` panele bildirilen hazırlık durumudur; `dinlemeli` kaydın şimdi açık olup olmayacağıdır.
 */
data class DinlemeKosulu(
    val acik: Boolean,            // panelde etkin uç açık (MAESTRO_ETKIN_UC)
    val ben: Boolean,             // etkin uç bu televizyon
    val merkezIzni: Boolean?,     // merkezdeki ajan izni "dinleme" (null: merkez henüz bildirmedi → kapalı sayılır)
    val kayitIzni: Boolean,       // RECORD_AUDIO verildi
    val ekranAcik: Boolean,
    val onde: Boolean,            // Maestro sayfası (ya da Tanı) görünür
    val arkaDinle: Boolean,       // panel arka planda dinlemeye izin verdi
    val duraklatildi: Boolean = false,   // Tanı'nın "Mikrofonu dene"si kaydı kullanıyor
    val panelBagli: Boolean = true,
) {
    /** Dinleyemiyorsa nedeni (panele `neden`): izin_kapali, izin_yok, ekran_kapali, arka_plan; dinleyebiliyorsa null. */
    fun engel(): String? = when {
        merkezIzni != true -> "izin_kapali"
        !kayitIzni -> "izin_yok"
        !ekranAcik -> "ekran_kapali"
        !onde && !arkaDinle -> "arka_plan"
        else -> null
    }

    fun dinleyebilir(): Boolean = engel() == null

    /** Kayıt açık mı (bas-konuş: etkin uç olmasa da; tuşa basınca televizyon etkin ucu alır). */
    fun dinlemeli(): Boolean = acik && panelBagli && !duraklatildi && dinleyebilir()

    /** Kapalıysa sayfada görünen kısa neden. */
    fun kapaliNedeni(): String = when {
        !acik -> "etkin_uc_kapali"
        engel() != null -> engel()!!
        !panelBagli -> "panel_yok"
        duraklatildi -> "tani"
        else -> ""
    }

    companion object {
        /** Sayfada ve tanıda okunan metin. */
        fun nedenMetni(n: String, ad: String = ""): String = when (n) {
            "izin_kapali" -> "dinleme izni kapalı (konsoldan açılır)"
            "izin_yok" -> "mikrofon izni yok (Seç tuşuyla izin verin)"
            "ekran_kapali" -> "ekran kapalı"
            "arka_plan" -> "uygulama arka planda"
            "etkin_uc_kapali" -> "panelde etkin uç kapalı"
            "panel_yok" -> "panele bağlanılıyor"
            "tani" -> "mikrofon denemesi sürüyor"
            "kaynak_yok" -> "mikrofon açılamadı"
            else -> n
        }
    }
}
