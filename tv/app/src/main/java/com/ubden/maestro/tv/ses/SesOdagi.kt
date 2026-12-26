package com.ubden.maestro.tv.ses

import android.content.Context
import android.media.AudioAttributes
import android.media.AudioFocusRequest
import android.media.AudioManager

/**
 * Maestro konuşurken başka uygulamanın sesi kısılır (duraklatılmaz). Sayfa çalma
 * başında ve sonunda köprüyle bildirir; geçici odak (GAIN_TRANSIENT_MAY_DUCK) konuşma türünde istenir. Android 11'de odak
 * zorlayıcı değildir: öbür uygulamanın uyması gönüllüdür (Android 8+ kısmayı çoğu uygulama için kendisi yapar).
 */
class SesOdagi(baglam: Context) {
    private val am = baglam.getSystemService(AudioManager::class.java)
    private val istek = AudioFocusRequest.Builder(AudioManager.AUDIOFOCUS_GAIN_TRANSIENT_MAY_DUCK)
        .setAudioAttributes(
            AudioAttributes.Builder()
                .setUsage(AudioAttributes.USAGE_ASSISTANT)
                .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH)
                .build()
        )
        .setWillPauseWhenDucked(false)
        .setOnAudioFocusChangeListener { }
        .build()
    @Volatile private var alindi = false

    @Synchronized fun al() {
        if (alindi || am == null) return
        alindi = am.requestAudioFocus(istek) == AudioManager.AUDIOFOCUS_REQUEST_GRANTED
    }

    @Synchronized fun birak() {
        if (!alindi || am == null) return
        am.abandonAudioFocusRequest(istek)
        alindi = false
    }
}
