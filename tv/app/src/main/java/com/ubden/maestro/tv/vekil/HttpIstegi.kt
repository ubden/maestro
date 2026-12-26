package com.ubden.maestro.tv.vekil

import java.io.IOException
import java.io.InputStream

/** Biçimsiz istek: vekil 400 döner. */
class HttpHatasi(mesaj: String) : IOException(mesaj)

/** Büyük/küçük harf duyarsız, sıralı, yinelenebilir başlıklar. */
class Basliklar {
    private val liste = ArrayList<Pair<String, String>>()
    fun ekle(ad: String, deger: String) { liste.add(ad to deger) }
    fun al(ad: String): String? = liste.firstOrNull { it.first.equals(ad, ignoreCase = true) }?.second
    fun hepsi(ad: String): List<String> = liste.filter { it.first.equals(ad, ignoreCase = true) }.map { it.second }
    fun sayi(ad: String): Int = liste.count { it.first.equals(ad, ignoreCase = true) }

    /** Virgülle ayrılmış başlık değerlerinde jeton var mı (Connection: keep-alive, Upgrade). */
    fun jetonVar(ad: String, jeton: String): Boolean =
        hepsi(ad).any { v -> v.split(',').any { it.trim().equals(jeton, ignoreCase = true) } }
}

/** Ham istek: yöntem, hedef (ham, kodlaması çözülmemiş), sürüm ve başlıklar. Gövde akışta kalır. */
class HttpIstegi(val yontem: String, val hedef: String, val surum: String, val basliklar: Basliklar) {
    val webSocketMi: Boolean
        get() = yontem == "GET" && basliklar.al("Upgrade")?.trim().equals("websocket", ignoreCase = true) &&
            basliklar.jetonVar("Connection", "upgrade")
}

object HttpOkuyucu {
    const val EN_BUYUK_BASLIK = 16 * 1024
    private val YONTEM = Regex("[A-Z]{1,16}")
    private val BASLIK_ADI = Regex("[!#$%&'*+.^_`|~0-9A-Za-z-]{1,64}")

    /** Başlık bölümünü okur ("\r\n\r\n"e kadar, en çok 16 KiB). Akış başlamadan kapandıysa null. */
    fun oku(giris: InputStream): HttpIstegi? {
        val tampon = java.io.ByteArrayOutputStream(1024)
        var son4 = 0
        while (true) {
            val b = giris.read()
            if (b < 0) {
                if (tampon.size() == 0) return null
                throw HttpHatasi("başlık yarım kaldı")
            }
            tampon.write(b)
            son4 = (son4 shl 8) or b
            if (son4 == 0x0d0a0d0a) break
            if (tampon.size() > EN_BUYUK_BASLIK) throw HttpHatasi("başlık çok büyük")
        }
        val metin = String(tampon.toByteArray(), Charsets.ISO_8859_1)
        val satirlar = metin.substring(0, metin.length - 4).split("\r\n")
        val ilk = satirlar[0].split(' ')
        if (ilk.size != 3) throw HttpHatasi("istek satırı bozuk")
        val (yontem, hedef, surum) = ilk
        if (!YONTEM.matches(yontem)) throw HttpHatasi("yöntem bozuk")
        if (surum != "HTTP/1.1" && surum != "HTTP/1.0") throw HttpHatasi("HTTP sürümü desteklenmiyor")
        if (hedef.isEmpty() || hedef.any { it.code <= 0x20 || it.code >= 0x7f }) throw HttpHatasi("hedef bozuk")
        val b = Basliklar()
        for (s in satirlar.drop(1)) {
            if (s.isEmpty()) continue
            if (s[0] == ' ' || s[0] == '\t') throw HttpHatasi("katlanmış başlık")
            val i = s.indexOf(':')
            if (i <= 0) throw HttpHatasi("başlık bozuk")
            val ad = s.substring(0, i)
            if (!BASLIK_ADI.matches(ad)) throw HttpHatasi("başlık adı bozuk")
            val deger = s.substring(i + 1).trim()
            if (deger.any { it.code < 0x20 && it != '\t' || it.code == 0x7f }) throw HttpHatasi("başlık değeri bozuk")
            b.ekle(ad, deger)
        }
        return HttpIstegi(yontem, hedef, surum, b)
    }

    /** Tam [n] bayt okur. */
    fun govdeOku(giris: InputStream, n: Int): ByteArray {
        val d = ByteArray(n)
        var o = 0
        while (o < n) {
            val k = giris.read(d, o, n - o)
            if (k < 0) throw HttpHatasi("gövde yarım kaldı")
            o += k
        }
        return d
    }
}
