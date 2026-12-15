package app.soslive

import android.Manifest
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.PowerManager
import android.os.VibrationEffect
import android.os.Vibrator
import android.util.Log
import androidx.core.app.NotificationCompat
import androidx.core.app.ServiceCompat
import androidx.core.content.ContextCompat
import androidx.lifecycle.LifecycleService
import androidx.lifecycle.lifecycleScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/**
 * Service de premier plan qui mène l'alerte : vidéo + son, SMS avec position, direct.
 * Il continue écran éteint et appli fermée ; seul le code secret l'arrête.
 */
class AlertService : LifecycleService() {

    private lateinit var settings: Settings
    private lateinit var location: LocationProvider
    private lateinit var sms: SmsSender
    private var streamer: CameraStreamer? = null
    private var wakeLock: PowerManager.WakeLock? = null
    private val jobs = mutableListOf<Job>()
    private var running = false

    override fun onCreate() {
        super.onCreate()
        settings = Settings(this)
        location = LocationProvider(this)
        sms = SmsSender(this)
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        super.onStartCommand(intent, flags, startId)
        when (intent?.action) {
            ACTION_START -> startAlert()
            ACTION_STOP -> {
                val pin = intent.getStringExtra(EXTRA_PIN).orEmpty()
                if (running && settings.checkPin(pin)) stopAlert()
            }
        }
        if (!running) stopSelf(startId)
        return START_NOT_STICKY
    }

    private fun startAlert() {
        if (running) return
        running = true
        val start = System.currentTimeMillis()
        AlertState.reset()
        AlertState.update { it.copy(active = true, startedAt = start) }

        if (!goForeground()) {
            // Sans service de premier plan Android couperait tout : on envoie au moins le SMS.
            AlertState.log("Android a refusé le mode alerte en arrière-plan")
        }
        acquireWakeLock()
        vibrate(longArrayOf(0, 150))

        val hasCamera = granted(Manifest.permission.CAMERA) && granted(Manifest.permission.RECORD_AUDIO)
        if (hasCamera) {
            val storage = VideoStorage(this)
            streamer = CameraStreamer(this, storage, start, ::onStreamerEvent).also { s ->
                val url = Settings.fullStreamUrl(settings.streamUrl, settings.streamKey)
                if (s.start(settings.useFrontCamera, url)) {
                    AlertState.log(if (url.isBlank()) "Vidéo en cours d'enregistrement" else "Vidéo en cours, connexion au direct…")
                }
            }
        } else {
            AlertState.log("Pas d'autorisation caméra/micro : pas de vidéo")
        }

        // 1. SMS d'alerte avec la position (on attend 20 s au plus un signal GPS frais).
        jobs += lifecycleScope.launch {
            val position = location.currentPosition(timeoutMs = 20_000)
            AlertState.update { it.copy(lastPosition = position) }
            val text = SmsMessages.alertStarted(settings.userName, position, settings.liveLink)
            val sent = withContext(Dispatchers.IO) { sms.sendToAll(settings.contacts, text) }
            AlertState.update { it.copy(smsSent = it.smsSent + sent) }
            AlertState.log(
                if (sent > 0) "SMS d'alerte envoyé à $sent proche(s)" else "Échec de l'envoi du SMS d'alerte"
            )

            // 2. Puis la position à intervalles réguliers, si demandé.
            val interval = settings.locationIntervalMinutes
            while (interval > 0 && isActive) {
                delay(interval * 60_000L)
                val p = location.currentPosition(timeoutMs = 30_000) ?: continue
                AlertState.update { it.copy(lastPosition = p) }
                val n = withContext(Dispatchers.IO) {
                    sms.sendToAll(settings.contacts, SmsMessages.positionUpdate(settings.userName, p))
                }
                AlertState.update { it.copy(smsSent = it.smsSent + n) }
                if (n > 0) AlertState.log("Position mise à jour envoyée")
            }
        }

        // 3. Un fichier vidéo par minute, pour qu'une coupure brutale ne fasse pas tout perdre.
        jobs += lifecycleScope.launch(Dispatchers.IO) {
            while (isActive) {
                delay(SEGMENT_MS)
                streamer?.rotateSegment()
            }
        }
    }

    private fun stopAlert() {
        if (!running) return
        running = false
        jobs.forEach { it.cancel() }
        jobs.clear()
        streamer?.stop()
        streamer = null
        AlertState.log("Alerte arrêtée")

        val contacts = settings.contacts
        val text = SmsMessages.alertStopped(settings.userName)
        // Envoyé sur un fil à part : le service peut être détruit juste après.
        Thread { sms.sendToAll(contacts, text) }.start()

        AlertState.update { it.copy(active = false, recording = false) }
        releaseWakeLock()
        vibrate(longArrayOf(0, 80, 120, 80))
        ServiceCompat.stopForeground(this, ServiceCompat.STOP_FOREGROUND_REMOVE)
        stopSelf()
    }

    private fun onStreamerEvent(event: CameraStreamer.Event) {
        when (event) {
            is CameraStreamer.Event.Recording -> AlertState.update { it.copy(recording = event.active) }
            is CameraStreamer.Event.Live -> {
                AlertState.update { it.copy(live = event.status, liveDetail = event.detail) }
                when (event.status) {
                    CameraStreamer.LiveStatus.LIVE -> AlertState.log("Direct connecté")
                    CameraStreamer.LiveStatus.FAILED -> AlertState.log("Direct impossible : ${event.detail}")
                    else -> Unit
                }
            }
            is CameraStreamer.Event.Error -> AlertState.log(event.message)
        }
    }

    /** Passe en premier plan avec les seuls types autorisés (sinon Android 14+ refuse tout). */
    private fun goForeground(): Boolean {
        createChannel()
        var types = 0
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
            if (granted(Manifest.permission.CAMERA)) types = types or ServiceInfo.FOREGROUND_SERVICE_TYPE_CAMERA
            if (granted(Manifest.permission.RECORD_AUDIO)) types = types or ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE
        }
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q &&
            (granted(Manifest.permission.ACCESS_FINE_LOCATION) || granted(Manifest.permission.ACCESS_COARSE_LOCATION))
        ) {
            types = types or ServiceInfo.FOREGROUND_SERVICE_TYPE_LOCATION
        }
        return try {
            ServiceCompat.startForeground(this, NOTIFICATION_ID, buildNotification(), types)
            true
        } catch (e: Exception) {
            Log.e(TAG, "startForeground refusé", e)
            false
        }
    }

    private fun buildNotification(): Notification {
        val open = PendingIntent.getActivity(
            this, 0,
            Intent(this, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT,
        )
        return NotificationCompat.Builder(this, CHANNEL_ID)
            .setSmallIcon(R.drawable.ic_sos)
            .setContentTitle(getString(R.string.notif_title))
            .setContentText(getString(R.string.notif_text))
            .setStyle(NotificationCompat.BigTextStyle().bigText(getString(R.string.notif_text)))
            .setContentIntent(open)
            .setOngoing(true)
            .setSilent(true)
            .setCategory(NotificationCompat.CATEGORY_SERVICE)
            .setForegroundServiceBehavior(NotificationCompat.FOREGROUND_SERVICE_IMMEDIATE)
            .build()
    }

    private fun createChannel() {
        val nm = getSystemService(NotificationManager::class.java)
        if (nm.getNotificationChannel(CHANNEL_ID) == null) {
            nm.createNotificationChannel(
                NotificationChannel(CHANNEL_ID, getString(R.string.channel_alert), NotificationManager.IMPORTANCE_LOW)
            )
        }
    }

    private fun acquireWakeLock() {
        val pm = getSystemService(PowerManager::class.java)
        wakeLock = pm.newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "SOSLive:alert").apply {
            setReferenceCounted(false)
            acquire(MAX_ALERT_MS)
        }
    }

    private fun releaseWakeLock() {
        wakeLock?.takeIf { it.isHeld }?.release()
        wakeLock = null
    }

    private fun vibrate(pattern: LongArray) {
        runCatching {
            @Suppress("DEPRECATION")
            val v = getSystemService(Vibrator::class.java)
            v?.vibrate(VibrationEffect.createWaveform(pattern, -1))
        }
    }

    private fun granted(permission: String) =
        ContextCompat.checkSelfPermission(this, permission) == PackageManager.PERMISSION_GRANTED

    override fun onDestroy() {
        // Arrêt imprévu (Android à court de mémoire…) : on ferme proprement le fichier en cours.
        jobs.forEach { it.cancel() }
        streamer?.stop()
        streamer = null
        releaseWakeLock()
        location.close()
        if (running) {
            running = false
            AlertState.update { it.copy(active = false, recording = false) }
        }
        super.onDestroy()
    }

    companion object {
        private const val TAG = "SosService"
        private const val CHANNEL_ID = "alert"
        private const val NOTIFICATION_ID = 1
        private const val SEGMENT_MS = 60_000L
        private const val MAX_ALERT_MS = 6 * 60 * 60 * 1000L
        const val ACTION_START = "app.soslive.START"
        const val ACTION_STOP = "app.soslive.STOP"
        private const val EXTRA_PIN = "pin"

        fun start(context: Context) {
            val intent = Intent(context, AlertService::class.java).setAction(ACTION_START)
            ContextCompat.startForegroundService(context, intent)
        }

        /** Le service vérifie lui-même le code ; un mauvais code est ignoré. */
        fun stop(context: Context, pin: String) {
            val intent = Intent(context, AlertService::class.java).setAction(ACTION_STOP).putExtra(EXTRA_PIN, pin)
            context.startService(intent)
        }
    }
}
