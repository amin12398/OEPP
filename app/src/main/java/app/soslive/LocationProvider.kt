package app.soslive

import android.Manifest
import android.annotation.SuppressLint
import android.content.Context
import android.content.pm.PackageManager
import android.location.Location
import android.location.LocationManager
import android.os.CancellationSignal
import android.util.Log
import androidx.core.content.ContextCompat
import androidx.core.location.LocationManagerCompat
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.withTimeoutOrNull
import java.util.concurrent.Executors

/**
 * Position du téléphone via le LocationManager d'Android (pas besoin des services Google).
 * Interroge en parallèle le GPS et le réseau, garde la première réponse.
 */
class LocationProvider(private val context: Context) {

    private val manager = context.getSystemService(LocationManager::class.java)
    private val executor = Executors.newSingleThreadExecutor()

    fun hasPermission(): Boolean =
        ContextCompat.checkSelfPermission(context, Manifest.permission.ACCESS_FINE_LOCATION) ==
            PackageManager.PERMISSION_GRANTED ||
            ContextCompat.checkSelfPermission(context, Manifest.permission.ACCESS_COARSE_LOCATION) ==
            PackageManager.PERMISSION_GRANTED

    /** Position fraîche, ou à défaut la dernière connue ; null si rien n'est disponible. */
    suspend fun currentPosition(timeoutMs: Long): Position? {
        if (!hasPermission() || manager == null) return null
        val fresh = withTimeoutOrNull(timeoutMs) { requestFresh() }
        return (fresh ?: lastKnown())?.toPosition()
    }

    @SuppressLint("MissingPermission")
    private suspend fun requestFresh(): Location? {
        val providers = listOf(LocationManager.GPS_PROVIDER, LocationManager.NETWORK_PROVIDER)
            .filter { runCatching { manager!!.isProviderEnabled(it) }.getOrDefault(false) }
        if (providers.isEmpty()) return null
        val result = CompletableDeferred<Location?>()
        val signals = providers.map { CancellationSignal() }
        var pending = providers.size
        providers.forEachIndexed { i, provider ->
            try {
                LocationManagerCompat.getCurrentLocation(manager!!, provider, signals[i], executor) { loc ->
                    synchronized(result) {
                        pending--
                        if (loc != null) result.complete(loc)
                        else if (pending == 0) result.complete(null)
                    }
                }
            } catch (e: Exception) {
                Log.w(TAG, "Fournisseur $provider indisponible", e)
                synchronized(result) {
                    pending--
                    if (pending == 0) result.complete(null)
                }
            }
        }
        return try {
            result.await()
        } finally {
            signals.forEach { it.cancel() }
        }
    }

    @SuppressLint("MissingPermission")
    private fun lastKnown(): Location? = listOf(
        LocationManager.GPS_PROVIDER,
        LocationManager.NETWORK_PROVIDER,
        LocationManager.PASSIVE_PROVIDER,
    ).mapNotNull { runCatching { manager?.getLastKnownLocation(it) }.getOrNull() }
        .maxByOrNull { it.time }

    fun close() = executor.shutdown()

    private fun Location.toPosition() = Position(
        latitude = latitude,
        longitude = longitude,
        accuracyMeters = if (hasAccuracy()) accuracy else null,
        timeMillis = time,
    )

    private companion object {
        const val TAG = "SosLocation"
    }
}
