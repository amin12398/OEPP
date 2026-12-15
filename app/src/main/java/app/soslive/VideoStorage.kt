package app.soslive

import android.content.ContentValues
import android.content.Context
import android.media.MediaScannerConnection
import android.net.Uri
import android.os.Build
import android.os.Environment
import android.os.ParcelFileDescriptor
import android.provider.MediaStore
import android.util.Log
import java.io.File
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/**
 * Fichiers vidéo dans la galerie, dossier « Films/SOS Live ».
 *
 * La vidéo est découpée en segments d'une minute : un MP4 n'est lisible qu'une fois
 * terminé proprement, donc si le téléphone est cassé ou éteint de force, seuls les
 * segments déjà fermés sont sauvés. Avec des segments courts on perd au pire une minute.
 */
class VideoStorage(private val context: Context) {

    /** Un segment ouvert en écriture. Appeler [finish] après la fermeture du MP4. */
    inner class Segment(
        val pfd: ParcelFileDescriptor,
        private val uri: Uri?,
        private val file: File?,
    ) {
        fun finish() {
            runCatching { pfd.close() }
            val uri = uri
            if (uri != null && Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                // Rend le fichier visible dans la galerie.
                val values = ContentValues().apply { put(MediaStore.Video.Media.IS_PENDING, 0) }
                runCatching { context.contentResolver.update(uri, values, null, null) }
                    .onFailure { Log.e(TAG, "Impossible de publier le segment", it) }
            }
            if (file != null) {
                MediaScannerConnection.scanFile(context, arrayOf(file.absolutePath), arrayOf("video/mp4"), null)
            }
        }
    }

    fun newSegment(alertStart: Long, index: Int): Segment? {
        val stamp = SimpleDateFormat("yyyy-MM-dd_HH-mm-ss", Locale.US).format(Date(alertStart))
        val name = "SOS_${stamp}_part%03d.mp4".format(Locale.US, index)
        return try {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) newMediaStoreSegment(name) else newLegacySegment(name)
        } catch (e: Exception) {
            Log.e(TAG, "Impossible de créer le fichier vidéo", e)
            null
        }
    }

    private fun newMediaStoreSegment(name: String): Segment? {
        val values = ContentValues().apply {
            put(MediaStore.Video.Media.DISPLAY_NAME, name)
            put(MediaStore.Video.Media.MIME_TYPE, "video/mp4")
            put(MediaStore.Video.Media.RELATIVE_PATH, "${Environment.DIRECTORY_MOVIES}/$FOLDER")
            put(MediaStore.Video.Media.IS_PENDING, 1)
        }
        val resolver = context.contentResolver
        val uri = resolver.insert(MediaStore.Video.Media.EXTERNAL_CONTENT_URI, values) ?: return null
        val pfd = resolver.openFileDescriptor(uri, "rw") ?: return null
        return Segment(pfd, uri, null)
    }

    @Suppress("DEPRECATION")
    private fun newLegacySegment(name: String): Segment? {
        val dir = File(Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_MOVIES), FOLDER)
        if (!dir.exists() && !dir.mkdirs()) {
            // Permission de stockage refusée : repli sur le dossier propre à l'appli.
            val fallback = File(context.getExternalFilesDir(Environment.DIRECTORY_MOVIES), FOLDER)
            fallback.mkdirs()
            return openLegacy(File(fallback, name))
        }
        return openLegacy(File(dir, name))
    }

    private fun openLegacy(file: File): Segment {
        val pfd = ParcelFileDescriptor.open(
            file,
            ParcelFileDescriptor.MODE_CREATE or ParcelFileDescriptor.MODE_READ_WRITE or ParcelFileDescriptor.MODE_TRUNCATE,
        )
        return Segment(pfd, null, file)
    }

    companion object {
        const val FOLDER = "SOS Live"
        private const val TAG = "SosStorage"
    }
}
