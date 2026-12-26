package com.ubden.maestro.tv.vekil

import java.io.EOFException
import java.io.IOException
import java.io.InputStream
import java.io.OutputStream
import java.security.MessageDigest
import java.util.Base64

/** WebSocket protokol hatası; [kod] kapanış kodudur (1002 protokol, 1009 çok büyük). */
class WsHatasi(val kod: Int, mesaj: String) : IOException(mesaj)

/** RFC 6455 çerçevesi (sunucu tarafı): sayfadan gelen maskeli çerçeveyi okur, sayfaya maskesiz yazar. Eklenti yok. */
object WsCerceve {
    const val DEVAM = 0x0
    const val METIN = 0x1
    const val IKILI = 0x2
    const val KAPAT = 0x8
    const val PING = 0x9
    const val PONG = 0xA

    private const val GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"

    class Cerceve(val fin: Boolean, val opkod: Int, val veri: ByteArray)

    /** Sec-WebSocket-Key geçerli mi (16 baytlık base64). */
    fun anahtarGecerli(anahtar: String?): Boolean =
        try { anahtar != null && Base64.getDecoder().decode(anahtar.trim()).size == 16 } catch (e: IllegalArgumentException) { false }

    fun kabulAnahtari(anahtar: String): String {
        val o = MessageDigest.getInstance("SHA-1").digest((anahtar.trim() + GUID).toByteArray(Charsets.ISO_8859_1))
        return Base64.getEncoder().encodeToString(o)
    }

    private fun bayt(g: InputStream): Int {
        val b = g.read()
        if (b < 0) throw EOFException("bağlantı kapandı")
        return b
    }

    /** Tek çerçeve okur. [enBuyuk]: tek çerçevenin en büyük yükü; [maskeli]: istemci çerçevesi (maske zorunlu). */
    fun oku(g: InputStream, enBuyuk: Long, maskeli: Boolean = true): Cerceve {
        val b0 = bayt(g)
        val b1 = bayt(g)
        val fin = b0 and 0x80 != 0
        if (b0 and 0x70 != 0) throw WsHatasi(1002, "RSV bitleri (eklenti) desteklenmiyor")
        val opkod = b0 and 0x0F
        val maske = b1 and 0x80 != 0
        if (maske != maskeli) throw WsHatasi(1002, if (maskeli) "istemci çerçevesi maskesiz" else "sunucu çerçevesi maskeli")
        var boy = (b1 and 0x7F).toLong()
        if (boy == 126L) {
            boy = ((bayt(g) shl 8) or bayt(g)).toLong()
        } else if (boy == 127L) {
            var u = 0L
            repeat(8) { u = (u shl 8) or bayt(g).toLong() }
            if (u < 0) throw WsHatasi(1009, "çerçeve çok büyük")
            boy = u
        }
        val denetim = opkod >= 0x8
        if (denetim && (!fin || boy > 125)) throw WsHatasi(1002, "denetim çerçevesi bölünmüş ya da büyük")
        if (opkod !in setOf(DEVAM, METIN, IKILI, KAPAT, PING, PONG)) throw WsHatasi(1002, "bilinmeyen işlem kodu")
        if (boy > enBuyuk) throw WsHatasi(1009, "ileti çok büyük")
        val m = if (maske) ByteArray(4) { bayt(g).toByte() } else null
        val veri = HttpOkuyucu.govdeOku(g, boy.toInt())
        if (m != null) for (i in veri.indices) veri[i] = (veri[i].toInt() xor m[i and 3].toInt()).toByte()
        return Cerceve(fin, opkod, veri)
    }

    /** Maskesiz (sunucu) çerçeve yazar. Çağıran yazmaları sıraya koymalıdır (eşzamanlı yazma yok). */
    fun yaz(c: OutputStream, opkod: Int, veri: ByteArray, fin: Boolean = true, maske: ByteArray? = null) {
        val bas = java.io.ByteArrayOutputStream(14)
        bas.write((if (fin) 0x80 else 0) or opkod)
        val m = if (maske != null) 0x80 else 0
        when {
            veri.size < 126 -> bas.write(m or veri.size)
            veri.size <= 0xFFFF -> { bas.write(m or 126); bas.write(veri.size ushr 8); bas.write(veri.size and 0xFF) }
            else -> { bas.write(m or 127); for (k in 7 downTo 0) bas.write(((veri.size.toLong() ushr (8 * k)) and 0xFF).toInt()) }
        }
        if (maske != null) {
            bas.write(maske)
            val x = ByteArray(veri.size) { (veri[it].toInt() xor maske[it and 3].toInt()).toByte() }
            c.write(bas.toByteArray()); c.write(x)
        } else {
            c.write(bas.toByteArray()); c.write(veri)
        }
        c.flush()
    }

    fun kapanisVerisi(kod: Int, neden: String): ByteArray {
        val n = neden.toByteArray(Charsets.UTF_8).let { if (it.size > 120) it.copyOf(120) else it }
        return byteArrayOf((kod ushr 8).toByte(), (kod and 0xFF).toByte()) + n
    }

    /** Kapanış yükünü çözer; boşsa 1005 (kod yok). */
    fun kapanisCoz(veri: ByteArray): Pair<Int, String> {
        if (veri.size < 2) return 1005 to ""
        val kod = ((veri[0].toInt() and 0xFF) shl 8) or (veri[1].toInt() and 0xFF)
        return kod to String(veri, 2, veri.size - 2, Charsets.UTF_8)
    }
}
