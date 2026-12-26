package com.ubden.maestro.tv.ajan

/**
 * AnaEtkinlik'teki eşleştirmenin durumu (saf; sınanır; yalnız ana iş parçacığından kullanılır): kumandayla onay bekleyen
 * istek ve merkeze giden kayıt. Pencerelerin kapanış ve düğme olayları Android'de sonradan (kuyruktan) gelir; bu yüzden her
 * pencerenin bir numarası vardır ve eski pencerenin geç gelen olayı yeni isteği ne onaylar ne düşürür.
 */
class EslestirmeAkisi {
    /** Etkinlik ne gösterir. */
    enum class Acilis { SAYFA, KOD_EKRANI, BEKLE }

    /** Onay penceresindeki istek; pencere yoksa null. Etkinlik yeniden oluşturulurken saklanır. */
    var bekleyen: Eslestirme.Istek? = null; private set
    /** Kayıt isteği merkezde. */
    var suruyor = false; private set
    private var pencere = 0

    /** Yeni onay penceresi: önceki bekleyen isteğin yerine geçer. Pencerenin numarasını döndürür. */
    fun sor(istek: Eslestirme.Istek): Int { bekleyen = istek; return ++pencere }

    /** "Eşleştir"e basıldı: istek yalnız güncel pencereden döner. */
    fun onayla(no: Int): Eslestirme.Istek? = if (no == pencere) bekleyen else null

    /** Pencere kapandı (düğme ya da Geri). Güncel pencere değilse false: yapılacak iş yok. */
    fun kapandi(no: Int): Boolean {
        if (no != pencere || bekleyen == null) return false
        bekleyen = null
        return true
    }

    /** Kayıt başlıyor; başka bir kayıt sürüyorsa false. */
    fun basla(): Boolean { if (suruyor) return false; suruyor = true; return true }

    fun bitti() { suruyor = false }

    /** Kimlik varsa sayfa; yoksa kod ekranı. Onay ya da kayıt sürerken beklenir: kod ekranına geçiş pencereyi kapatırdı. */
    fun acilis(kimlikVar: Boolean): Acilis = when {
        kimlikVar -> Acilis.SAYFA
        suruyor || bekleyen != null -> Acilis.BEKLE
        else -> Acilis.KOD_EKRANI
    }
}
