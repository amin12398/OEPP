package app.soslive

import android.media.MediaCodec
import android.media.MediaFormat
import com.pedro.common.AudioCodec
import com.pedro.common.VideoCodec
import com.pedro.library.base.recording.RecordController
import com.pedro.library.util.AndroidMuxerRecordController
import java.io.FileDescriptor
import java.io.IOException
import java.nio.ByteBuffer

/**
 * Contrôleur d'enregistrement RootEncoder qui écrit la vidéo en plusieurs fichiers.
 *
 * Les encodeurs (caméra, micro) ne s'arrêtent jamais pendant un changement de fichier :
 * on ferme seulement le MP4 courant et on en ouvre un nouveau, qui démarre à la prochaine
 * image clé. Le direct, s'il tourne, n'est pas affecté.
 */
class SegmentingRecordController(
    private val openSegment: () -> VideoStorage.Segment?,
) : RecordController {

    private val inner = AndroidMuxerRecordController()
    private val lock = Any()
    private var current: VideoStorage.Segment? = null
    private var listener: RecordController.Listener? = null
    private var tracks = RecordController.RecordTracks.ALL
    private var requestKeyFrame: RecordController.RequestKeyFrame? = null
    @Volatile private var rotating = false

    /** Masque les passages STOPPED/STARTED internes pendant un changement de fichier. */
    private val innerListener = RecordController.Listener { status ->
        if (!rotating) listener?.onStatusChange(status)
    }

    /** Appelé par RootEncoder via `startRecord(path)` : le chemin est ignoré, on ouvre un segment. */
    override fun startRecord(path: String, listener: RecordController.Listener?, tracks: RecordController.RecordTracks) {
        synchronized(lock) {
            this.listener = listener
            this.tracks = tracks
            val segment = openSegment() ?: throw IOException("Impossible de créer le fichier vidéo")
            startInner(segment)
        }
    }

    override fun startRecord(fd: FileDescriptor, listener: RecordController.Listener?, tracks: RecordController.RecordTracks) {
        synchronized(lock) {
            this.listener = listener
            this.tracks = tracks
            inner.setRequestKeyFrame(requestKeyFrame)
            inner.startRecord(fd, innerListener, tracks)
        }
    }

    /**
     * Ferme le fichier courant et passe au suivant. Si le nouveau fichier ne peut pas être
     * créé (mémoire pleine…), on continue dans le fichier courant.
     */
    fun rotate(): Boolean = synchronized(lock) {
        if (!inner.isRunning() || current == null) return false
        val next = openSegment() ?: return false
        rotating = true
        try {
            inner.stopRecord()
            current?.finish()
            current = null
            startInner(next)
        } finally {
            rotating = false
        }
        true
    }

    private fun startInner(segment: VideoStorage.Segment) {
        inner.setRequestKeyFrame(requestKeyFrame)
        try {
            inner.startRecord(segment.pfd.fileDescriptor, innerListener, tracks)
            current = segment
        } catch (e: Exception) {
            segment.finish()
            throw e
        }
    }

    override fun stopRecord() {
        synchronized(lock) {
            inner.stopRecord()
            current?.finish()
            current = null
        }
    }

    override fun setRequestKeyFrame(requestKeyFrame: RecordController.RequestKeyFrame?) {
        this.requestKeyFrame = requestKeyFrame
        inner.setRequestKeyFrame(requestKeyFrame)
    }

    override fun recordVideo(videoBuffer: ByteBuffer, videoInfo: MediaCodec.BufferInfo) =
        inner.recordVideo(videoBuffer, videoInfo)

    override fun recordAudio(audioBuffer: ByteBuffer, audioInfo: MediaCodec.BufferInfo) =
        inner.recordAudio(audioBuffer, audioInfo)

    override fun setVideoFormat(videoFormat: MediaFormat) = inner.setVideoFormat(videoFormat)
    override fun setAudioFormat(audioFormat: MediaFormat) = inner.setAudioFormat(audioFormat)
    override fun resetFormats() = inner.resetFormats()
    // Pendant un changement de fichier, on reste « en cours » pour que RootEncoder ne coupe pas la caméra.
    override fun isRunning(): Boolean = rotating || inner.isRunning()
    override fun isRecording(): Boolean = inner.isRecording()
    override fun setVideoCodec(videoCodec: VideoCodec) = inner.setVideoCodec(videoCodec)
    override fun setAudioCodec(audioCodec: AudioCodec) = inner.setAudioCodec(audioCodec)
    override fun pauseRecord() = inner.pauseRecord()
    override fun resumeRecord() = inner.resumeRecord()
    override fun updateInfo(videoCodec: VideoCodec, audioCodec: AudioCodec) = inner.updateInfo(videoCodec, audioCodec)
    override fun getVideoCodec(): VideoCodec = inner.getVideoCodec()
    override fun getAudioCodec(): AudioCodec = inner.getAudioCodec()
    override fun getStatus(): RecordController.Status =
        if (rotating) RecordController.Status.RECORDING else inner.getStatus()
}
