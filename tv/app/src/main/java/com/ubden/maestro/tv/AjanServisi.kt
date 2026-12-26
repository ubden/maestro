package com.ubden.maestro.tv

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Intent
import android.content.pm.ServiceInfo
import android.net.wifi.WifiManager
import android.os.IBinder
import android.os.PowerManager

/**
 * Ön plan servisi: uygulama arka plandayken (Ana ekran, başka
 * uygulama) ve ekran kapalıyken süreç ve merkez bağlantısı yaşasın. Kalıcı, en düşük öncelikli bildirim (Fire OS ön plan
 * servisi için ister). Televizyon prizde olduğu için sade tutuldu: servis çalıştıkça kısmi uyanıklık kilidi (işlemci
 * beklemede uyumasın) ve Wi-Fi kilidi (kablosuz ağ beklemede kapanmasın) tutulur. İş yapmaz: bağlantı
 * MaestroUygulamasi'ndaki ajan istemcisinde, arka plan sesi ArkaPlanSes'te. Açılışta kendiliğinden başlama YOK (ikinci sürüm;
 * uygulama bir kez açılınca servis START_STICKY ile süreç öldürülse de geri gelir).
 *
 * Panel arka planda dinlemeye izin verdiyse (MAESTRO_TV_ARKA_DINLE; varsayılan KAPALI) ve mikrofon
 * açıksa bildirim "mikrofon açık" der ve servis ön plan türü olarak "microphone" alır (Android 11'de hedef SDK 30 uygulaması
 * arka planda mikrofonu yalnız bu türle duyar). Tür yalnız o durumda verilir; olmazsa (Fire OS reddederse) tür olmadan sürer.
 */
class AjanServisi : Service() {
    private var uyanik: PowerManager.WakeLock? = null
    private var wifi: WifiManager.WifiLock? = null

    override fun onBind(intent: Intent?): IBinder? = null

    @Suppress("DEPRECATION")
    private fun kilitleriAl() {
        if (uyanik == null) uyanik = try {
            getSystemService(PowerManager::class.java)?.newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "maestro:baglanti")
                ?.apply { setReferenceCounted(false); acquire() }
        } catch (e: Exception) { Gunluk.yaz("uyanıklık kilidi alınamadı: ${e.javaClass.simpleName}"); null }
        if (wifi == null) wifi = try {
            applicationContext.getSystemService(WifiManager::class.java)?.createWifiLock(WifiManager.WIFI_MODE_FULL_HIGH_PERF, "maestro:baglanti")
                ?.apply { setReferenceCounted(false); acquire() }
        } catch (e: Exception) { Gunluk.yaz("Wi-Fi kilidi alınamadı: ${e.javaClass.simpleName}"); null }
    }

    override fun onDestroy() {
        try { uyanik?.release() } catch (e: Exception) {}
        try { wifi?.release() } catch (e: Exception) {}
        uyanik = null; wifi = null
        super.onDestroy()
    }

    @Volatile private var mikrofon = false
    @Volatile private var kamera = false                 // TV ikinci aşama: arka planda nöbet (panelin izniyle)

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent != null && intent.hasExtra(MIKROFON)) mikrofon = intent.getBooleanExtra(MIKROFON, false)
        if (intent != null && intent.hasExtra(KAMERA)) kamera = intent.getBooleanExtra(KAMERA, false)
        val nm = getSystemService(NotificationManager::class.java)
        nm.createNotificationChannel(NotificationChannel(KANAL, "Maestro bağlantısı", NotificationManager.IMPORTANCE_MIN).apply {
            description = "Televizyonun Maestro'ya bağlı kalması"
            setShowBadge(false)
        })
        val ac = PendingIntent.getActivity(this, 0, Intent(this, AnaEtkinlik::class.java), PendingIntent.FLAG_IMMUTABLE)
        val n = Notification.Builder(this, KANAL)
            .setContentTitle("Maestro")
            .setContentText(when {
                kamera -> "Nöbet kipi açık · kamera izliyor" + (if (mikrofon) " · mikrofon açık" else "")
                mikrofon -> "Arka planda merkeze bağlı · mikrofon açık (Maestro dinliyor)"
                else -> "Arka planda merkeze bağlı"
            })
            .setSmallIcon(R.drawable.bildirim_simgesi)
            .setContentIntent(ac)
            .setOngoing(true)
            .build()
        try {
            val tur = (if (mikrofon) ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE else 0) or
                (if (kamera) ServiceInfo.FOREGROUND_SERVICE_TYPE_CAMERA else 0)
            startForeground(1, n, if (tur != 0) tur else ServiceInfo.FOREGROUND_SERVICE_TYPE_NONE)
        } catch (e: Exception) {
            Gunluk.yaz("ön plan servis türü verilemedi (${e.javaClass.simpleName}); türsüz sürüyor")
            startForeground(1, n)
        }
        kilitleriAl()
        (application as MaestroUygulamasi).ajan.baslat()
        return START_STICKY
    }

    companion object {
        private const val KANAL = "maestro_baglanti"
        /** Niyet eki: arka planda mikrofon açık mı (bildirim metni ve ön plan servis türü). */
        const val MIKROFON = "mikrofon"
        /** Niyet eki (TV ikinci aşama): arka planda nöbet kipi açık mı (ön plan servis türü camera). */
        const val KAMERA = "kamera"
    }
}
