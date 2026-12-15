package app.soslive

import android.content.Context
import android.content.SharedPreferences
import androidx.core.content.edit
import java.security.MessageDigest
import java.security.SecureRandom

/** Réglages de l'utilisateur, stockés dans les SharedPreferences privées de l'appli. */
class Settings(context: Context) {

    private val prefs: SharedPreferences =
        context.applicationContext.getSharedPreferences("sos_live", Context.MODE_PRIVATE)

    var userName: String
        get() = prefs.getString(KEY_NAME, "").orEmpty()
        set(value) = prefs.edit { putString(KEY_NAME, value.trim()) }

    /** Numéros des proches, un par ligne dans le stockage. */
    var contacts: List<String>
        get() = prefs.getString(KEY_CONTACTS, "").orEmpty()
            .split('\n').map { it.trim() }.filter { it.isNotEmpty() }
        set(value) = prefs.edit {
            putString(KEY_CONTACTS, value.map { it.trim() }.filter { it.isNotEmpty() }.distinct().joinToString("\n"))
        }

    var useFrontCamera: Boolean
        get() = prefs.getBoolean(KEY_FRONT, false)
        set(value) = prefs.edit { putBoolean(KEY_FRONT, value) }

    /** Adresse du serveur RTMP(S) fournie par X (ex. rtmps://…/x). Vide = pas de direct. */
    var streamUrl: String
        get() = prefs.getString(KEY_STREAM_URL, "").orEmpty()
        set(value) = prefs.edit { putString(KEY_STREAM_URL, value.trim()) }

    var streamKey: String
        get() = prefs.getString(KEY_STREAM_KEY, "").orEmpty()
        set(value) = prefs.edit { putString(KEY_STREAM_KEY, value.trim()) }

    /** Lien public ajouté au SMS (ex. https://x.com/monpseudo) pour que les proches trouvent le direct. */
    var liveLink: String
        get() = prefs.getString(KEY_LIVE_LINK, "").orEmpty()
        set(value) = prefs.edit { putString(KEY_LIVE_LINK, value.trim()) }

    /** Intervalle entre deux SMS de position pendant l'alerte, en minutes. 0 = un seul SMS. */
    var locationIntervalMinutes: Int
        get() = prefs.getInt(KEY_INTERVAL, 5)
        set(value) = prefs.edit { putInt(KEY_INTERVAL, value.coerceIn(0, 60)) }

    val hasPin: Boolean get() = prefs.contains(KEY_PIN_HASH)

    val isStreamConfigured: Boolean get() = streamUrl.isNotBlank()

    /** Ce qui manque encore pour pouvoir déclencher une alerte (vide = prêt). */
    fun missingSetup(): List<String> = buildList {
        if (!hasPin) add("Choisir un code secret")
        if (contacts.isEmpty()) add("Ajouter au moins un proche")
    }

    fun setPin(pin: String) {
        require(isValidPin(pin)) { "Le code doit contenir 4 à 8 chiffres" }
        val salt = ByteArray(16).also { SecureRandom().nextBytes(it) }
        prefs.edit {
            putString(KEY_PIN_SALT, salt.toHex())
            putString(KEY_PIN_HASH, hashPin(pin, salt))
        }
    }

    fun checkPin(pin: String): Boolean {
        val salt = prefs.getString(KEY_PIN_SALT, null)?.hexToBytes() ?: return false
        val expected = prefs.getString(KEY_PIN_HASH, null) ?: return false
        return MessageDigest.isEqual(hashPin(pin, salt).toByteArray(), expected.toByteArray())
    }

    companion object {
        private const val KEY_NAME = "name"
        private const val KEY_CONTACTS = "contacts"
        private const val KEY_FRONT = "front_camera"
        private const val KEY_STREAM_URL = "stream_url"
        private const val KEY_STREAM_KEY = "stream_key"
        private const val KEY_LIVE_LINK = "live_link"
        private const val KEY_INTERVAL = "location_interval"
        private const val KEY_PIN_HASH = "pin_hash"
        private const val KEY_PIN_SALT = "pin_salt"

        fun isValidPin(pin: String): Boolean = pin.length in 4..8 && pin.all { it in '0'..'9' }

        /** SHA-256 itéré : le code n'est jamais stocké en clair. */
        fun hashPin(pin: String, salt: ByteArray): String {
            val digest = MessageDigest.getInstance("SHA-256")
            var bytes = salt + pin.toByteArray(Charsets.UTF_8)
            repeat(10_000) {
                digest.reset()
                bytes = digest.digest(bytes + salt)
            }
            return bytes.toHex()
        }

        /** Assemble l'URL complète à partir de l'adresse du serveur et de la clé de stream. */
        fun fullStreamUrl(url: String, key: String): String {
            val base = url.trim()
            val k = key.trim()
            if (base.isEmpty()) return ""
            if (k.isEmpty()) return base
            return if (base.endsWith("/")) base + k else "$base/$k"
        }

        private fun ByteArray.toHex(): String = joinToString("") { "%02x".format(it) }

        private fun String.hexToBytes(): ByteArray? {
            if (length % 2 != 0) return null
            return ByteArray(length / 2) { i ->
                substring(i * 2, i * 2 + 2).toIntOrNull(16)?.toByte() ?: return null
            }
        }
    }
}
