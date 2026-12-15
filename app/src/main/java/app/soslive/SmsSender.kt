package app.soslive

import android.Manifest
import android.content.Context
import android.content.pm.PackageManager
import android.os.Build
import android.telephony.SmsManager
import android.util.Log
import androidx.core.content.ContextCompat

/** Envoie un SMS à chaque proche. Ne lève jamais d'exception : une erreur sur un numéro n'empêche pas les autres. */
class SmsSender(private val context: Context) {

    /** Retourne le nombre de proches à qui l'envoi a été confié au réseau. */
    fun sendToAll(numbers: List<String>, text: String): Int {
        if (ContextCompat.checkSelfPermission(context, Manifest.permission.SEND_SMS)
            != PackageManager.PERMISSION_GRANTED
        ) {
            Log.w(TAG, "Permission SMS refusée")
            return 0
        }
        val sms = smsManager() ?: return 0
        var sent = 0
        for (number in numbers) {
            try {
                val parts = sms.divideMessage(text)
                if (parts.size == 1) {
                    sms.sendTextMessage(number, null, text, null, null)
                } else {
                    sms.sendMultipartTextMessage(number, null, parts, null, null)
                }
                sent++
            } catch (e: Exception) {
                Log.e(TAG, "Échec d'envoi du SMS vers un proche", e)
            }
        }
        return sent
    }

    private fun smsManager(): SmsManager? = try {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
            context.getSystemService(SmsManager::class.java)
        } else {
            @Suppress("DEPRECATION")
            SmsManager.getDefault()
        }
    } catch (e: Exception) {
        Log.e(TAG, "Pas de service SMS sur cet appareil", e)
        null
    }

    private companion object {
        const val TAG = "SosSms"
    }
}
