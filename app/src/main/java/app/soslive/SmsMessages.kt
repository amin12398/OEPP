package app.soslive

import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import kotlin.math.roundToInt

/** Une position simplifiée, indépendante d'Android pour pouvoir être testée. */
data class Position(
    val latitude: Double,
    val longitude: Double,
    val accuracyMeters: Float?,
    val timeMillis: Long,
)

/**
 * Textes des SMS. Ils n'utilisent que l'alphabet GSM des SMS (é, è, à, ù oui ; ê, ç, emoji non) :
 * un seul caractère hors de cet alphabet fait passer le SMS en Unicode, limité à 70 caractères
 * par SMS au lieu de 160, donc plus de SMS envoyés et plus de risques d'échec.
 */
object SmsMessages {

    fun mapsLink(p: Position): String =
        "https://maps.google.com/?q=%.6f,%.6f".format(Locale.US, p.latitude, p.longitude)

    private fun describe(p: Position?, now: Long): String {
        if (p == null) return "Position indisponible pour l'instant (pas de signal GPS)."
        val time = SimpleDateFormat("HH:mm", Locale.FRANCE).format(Date(p.timeMillis))
        val acc = p.accuracyMeters?.let { " (précision ~${it.roundToInt()} m)" } ?: ""
        val age = (now - p.timeMillis) / 60_000
        val ageText = if (age >= 2) ", relevée il y a $age min" else ""
        return "Position à $time$acc$ageText : ${mapsLink(p)}"
    }

    private fun who(name: String) = name.ifBlank { "Votre proche" }

    fun alertStarted(name: String, position: Position?, liveLink: String, now: Long = System.currentTimeMillis()): String =
        buildString {
            append("ALERTE SOS - ${who(name)} a déclenché une alerte et pourrait avoir besoin d'aide. ")
            append(describe(position, now))
            if (liveLink.isNotBlank()) append(" Vidéo en direct (si disponible) : $liveLink")
            append(" Si vous ne pouvez pas le/la joindre, appelez le 112.")
        }

    fun positionUpdate(name: String, position: Position, now: Long = System.currentTimeMillis()): String =
        "SOS - ${who(name)} : alerte toujours en cours. ${describe(position, now)}"

    fun alertStopped(name: String): String =
        "SOS - ${who(name)} a mis fin à l'alerte avec son code secret."
}
