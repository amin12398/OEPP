package app.soslive

import android.content.Context
import android.util.Log
import com.pedro.common.ConnectChecker
import com.pedro.encoder.input.sources.video.Camera2Source
import com.pedro.library.base.recording.RecordController
import com.pedro.library.generic.GenericStream

/**
 * Caméra + micro → un seul encodeur H.264/AAC, qui alimente à la fois l'enregistrement
 * sur le téléphone et, si configuré, le direct RTMP(S) vers X.
 *
 * Le direct est un bonus : s'il échoue (pas de réseau, clé refusée par X…), l'enregistrement
 * local continue.
 */
class CameraStreamer(
    context: Context,
    storage: VideoStorage,
    alertStart: Long,
    private val onEvent: (Event) -> Unit,
) : ConnectChecker {

    sealed interface Event {
        data class Recording(val active: Boolean) : Event
        data class Live(val status: LiveStatus, val detail: String = "") : Event
        data class Error(val message: String) : Event
    }

    enum class LiveStatus { OFF, CONNECTING, LIVE, RECONNECTING, FAILED }

    private var segmentIndex = 0
    private val recordController = SegmentingRecordController {
        segmentIndex++
        storage.newSegment(alertStart, segmentIndex)
    }
    private val stream = GenericStream(context.applicationContext, this).apply {
        setRecordController(recordController)
    }
    private var streamUrl = ""

    /** Démarre la caméra et l'enregistrement. Retourne false si la caméra n'a pas pu démarrer. */
    fun start(frontCamera: Boolean, url: String): Boolean {
        if (frontCamera) (stream.videoSource as? Camera2Source)?.switchCamera()
        if (!prepare()) {
            onEvent(Event.Error("Caméra ou micro indisponible"))
            return false
        }
        try {
            stream.startRecord("segment", listener = RecordController.Listener { status ->
                onEvent(Event.Recording(status != RecordController.Status.STOPPED))
            })
        } catch (e: Exception) {
            Log.e(TAG, "Échec du démarrage de l'enregistrement", e)
            onEvent(Event.Error("Impossible d'enregistrer la vidéo : ${e.message}"))
        }
        if (url.isNotBlank()) startLive(url)
        return true
    }

    private fun prepare(): Boolean {
        // Portrait (rotation 90) : c'est ainsi qu'on tient un téléphone dans la main ou la poche.
        for ((w, h, bitrate) in listOf(Triple(1280, 720, 2_500_000), Triple(640, 480, 1_000_000))) {
            try {
                val video = stream.prepareVideo(w, h, bitrate, fps = 30, iFrameInterval = 2, rotation = 90)
                val audio = stream.prepareAudio(44_100, false, 96_000)
                if (video && audio) return true
            } catch (e: Exception) {
                Log.w(TAG, "Résolution ${w}x$h refusée", e)
            }
        }
        return false
    }

    private fun startLive(url: String) {
        streamUrl = url
        try {
            // Le réseau peut couper plusieurs fois pendant une alerte : on réessaie longtemps.
            stream.getStreamClient().setReTries(RETRIES)
            onEvent(Event.Live(LiveStatus.CONNECTING))
            stream.startStream(url)
        } catch (e: Exception) {
            Log.e(TAG, "Échec du démarrage du direct", e)
            onEvent(Event.Live(LiveStatus.FAILED, e.message.orEmpty()))
        }
    }

    /** Ferme le fichier vidéo en cours (il devient lisible) et en commence un nouveau. */
    fun rotateSegment(): Boolean = try {
        recordController.rotate()
    } catch (e: Exception) {
        Log.e(TAG, "Échec du changement de fichier", e)
        false
    }

    fun stop() {
        runCatching { if (stream.isStreaming) stream.stopStream() }
        runCatching { if (stream.isRecording) stream.stopRecord() }
        runCatching { stream.release() }
        onEvent(Event.Recording(false))
        onEvent(Event.Live(LiveStatus.OFF))
    }

    // --- Événements du direct (ConnectChecker) ---

    override fun onConnectionStarted(url: String) {}

    override fun onConnectionSuccess() = onEvent(Event.Live(LiveStatus.LIVE))

    override fun onConnectionFailed(reason: String) {
        if (stream.isStreaming && stream.getStreamClient().reTry(RETRY_DELAY_MS, reason)) {
            onEvent(Event.Live(LiveStatus.RECONNECTING, reason))
        } else {
            runCatching { if (stream.isStreaming) stream.stopStream() }
            onEvent(Event.Live(LiveStatus.FAILED, reason))
        }
    }

    override fun onDisconnect() {
        if (!stream.isStreaming) onEvent(Event.Live(LiveStatus.OFF))
    }

    override fun onAuthError() {
        runCatching { if (stream.isStreaming) stream.stopStream() }
        onEvent(Event.Live(LiveStatus.FAILED, "Clé de stream refusée"))
    }

    override fun onAuthSuccess() {}

    private companion object {
        const val TAG = "SosCamera"
        const val RETRIES = 1000
        const val RETRY_DELAY_MS = 5_000L
    }
}
