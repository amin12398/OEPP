package app.soslive

import android.Manifest
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import android.os.Bundle
import android.provider.ContactsContract
import androidx.activity.ComponentActivity
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.compose.setContent
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Card
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.content.ContextCompat
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import kotlinx.coroutines.delay
import kotlin.concurrent.thread

private val SosRed = Color(0xFFD32F2F)
private val SosDark = Color(0xFF7F0000)

class MainActivity : ComponentActivity() {

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val settings = Settings(this)
        setContent {
            MaterialTheme(colorScheme = lightColorScheme(primary = SosRed, secondary = SosDark)) {
                Surface(Modifier.fillMaxSize()) {
                    App(settings)
                }
            }
        }
    }
}

/** Permissions nécessaires à l'alerte complète. */
fun requiredPermissions(): Array<String> = buildList {
    add(Manifest.permission.CAMERA)
    add(Manifest.permission.RECORD_AUDIO)
    add(Manifest.permission.ACCESS_FINE_LOCATION)
    add(Manifest.permission.ACCESS_COARSE_LOCATION)
    add(Manifest.permission.SEND_SMS)
    if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) add(Manifest.permission.POST_NOTIFICATIONS)
    if (Build.VERSION.SDK_INT < Build.VERSION_CODES.Q) add(Manifest.permission.WRITE_EXTERNAL_STORAGE)
}.toTypedArray()

private fun missingPermissions(context: Context): List<String> = requiredPermissions().filter {
    ContextCompat.checkSelfPermission(context, it) != PackageManager.PERMISSION_GRANTED
}

private fun permissionLabel(p: String): String = when (p) {
    Manifest.permission.CAMERA -> "Caméra"
    Manifest.permission.RECORD_AUDIO -> "Micro"
    Manifest.permission.ACCESS_FINE_LOCATION, Manifest.permission.ACCESS_COARSE_LOCATION -> "Position"
    Manifest.permission.SEND_SMS -> "SMS"
    Manifest.permission.POST_NOTIFICATIONS -> "Notifications"
    Manifest.permission.WRITE_EXTERNAL_STORAGE -> "Stockage"
    else -> p.substringAfterLast('.')
}

@Composable
private fun App(settings: Settings) {
    val status by AlertState.status.collectAsStateWithLifecycle()
    var showSettings by remember { mutableStateOf(settings.missingSetup().isNotEmpty()) }

    Box(Modifier.fillMaxSize().safeDrawingPadding()) {
        when {
            status.active -> ActiveScreen(settings, status)
            showSettings -> SettingsScreen(settings, onDone = { showSettings = false })
            else -> HomeScreen(settings, onOpenSettings = { showSettings = true })
        }
    }
}

// ---------------------------------------------------------------- Accueil

@Composable
private fun HomeScreen(settings: Settings, onOpenSettings: () -> Unit) {
    val context = LocalContext.current
    var missing by remember { mutableStateOf(missingPermissions(context)) }
    val launcher = rememberLauncherForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) {
        missing = missingPermissions(context)
    }
    LaunchedEffect(Unit) {
        if (missing.isNotEmpty()) launcher.launch(missing.toTypedArray())
    }
    val setupMissing = settings.missingSetup()

    Column(
        Modifier.fillMaxSize().padding(24.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        Text("SOS Live", fontSize = 28.sp, fontWeight = FontWeight.Bold, color = SosDark)
        Spacer(Modifier.height(8.dp))
        Text(
            "Un appui : vidéo avec le son, SMS avec votre position à vos proches" +
                if (settings.isStreamConfigured) ", direct sur X." else ".",
            textAlign = TextAlign.Center,
        )

        if (missing.isNotEmpty()) {
            Spacer(Modifier.height(16.dp))
            Card(Modifier.fillMaxWidth()) {
                Column(Modifier.padding(16.dp)) {
                    Text(
                        "Autorisations manquantes : " + missing.map(::permissionLabel).distinct().joinToString(", "),
                        color = SosDark,
                    )
                    Spacer(Modifier.height(8.dp))
                    Button(onClick = { launcher.launch(missing.toTypedArray()) }) { Text("Autoriser") }
                }
            }
        }

        Spacer(Modifier.weight(1f))
        Button(
            onClick = { AlertService.start(context) },
            enabled = setupMissing.isEmpty(),
            shape = CircleShape,
            colors = ButtonDefaults.buttonColors(containerColor = SosRed),
            modifier = Modifier.size(240.dp),
        ) {
            Text("SOS", fontSize = 64.sp, fontWeight = FontWeight.Black, color = Color.White)
        }
        if (setupMissing.isNotEmpty()) {
            Spacer(Modifier.height(12.dp))
            Text("Avant la première utilisation : " + setupMissing.joinToString(", ").lowercase(), color = SosDark)
        }
        Spacer(Modifier.weight(1f))

        Text(
            "Astuce : ajoutez le widget SOS sur l'écran d'accueil ou la tuile SOS Live dans les réglages rapides.",
            style = MaterialTheme.typography.bodySmall,
            textAlign = TextAlign.Center,
        )
        Spacer(Modifier.height(8.dp))
        OutlinedButton(onClick = onOpenSettings) { Text("Réglages") }
    }
}

// ---------------------------------------------------------------- Alerte en cours

@Composable
private fun ActiveScreen(settings: Settings, status: AlertStatus) {
    val context = LocalContext.current
    var pin by remember { mutableStateOf("") }
    var error by remember { mutableStateOf("") }
    var now by remember { mutableLongStateOf(System.currentTimeMillis()) }
    LaunchedEffect(Unit) {
        while (true) {
            now = System.currentTimeMillis()
            delay(1000)
        }
    }
    val elapsed = ((now - status.startedAt) / 1000).coerceAtLeast(0)

    Column(
        Modifier.fillMaxSize().background(Color(0xFF1A1A1A)).padding(24.dp).verticalScroll(rememberScrollState()),
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        Text("ALERTE EN COURS", color = Color(0xFFFF5252), fontSize = 26.sp, fontWeight = FontWeight.Black)
        Text("%02d:%02d".format(elapsed / 60, elapsed % 60), color = Color.White, fontSize = 40.sp)
        Spacer(Modifier.height(12.dp))
        StatusLine("Vidéo", if (status.recording) "enregistrement en cours" else "arrêtée")
        StatusLine("Direct", liveLabel(status, settings))
        StatusLine("SMS envoyés", status.smsSent.toString())
        StatusLine(
            "Position",
            status.lastPosition?.let { "%.5f, %.5f".format(it.latitude, it.longitude) } ?: "en attente…",
        )

        Spacer(Modifier.height(24.dp))
        OutlinedTextField(
            value = pin,
            onValueChange = { v -> pin = v.filter { it.isDigit() }.take(8); error = "" },
            label = { Text("Code secret pour arrêter") },
            singleLine = true,
            visualTransformation = PasswordVisualTransformation(),
            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.NumberPassword),
            modifier = Modifier.fillMaxWidth(),
        )
        if (error.isNotEmpty()) Text(error, color = Color(0xFFFF8A80))
        Spacer(Modifier.height(12.dp))
        Button(
            onClick = {
                if (settings.checkPin(pin)) {
                    AlertService.stop(context, pin)
                } else {
                    error = "Code incorrect"
                }
                pin = ""
            },
            enabled = pin.length >= 4,
            modifier = Modifier.fillMaxWidth(),
        ) { Text("Arrêter l'alerte") }

        Spacer(Modifier.height(24.dp))
        status.messages.asReversed().forEach {
            Text("• $it", color = Color(0xFFBDBDBD), style = MaterialTheme.typography.bodySmall, modifier = Modifier.fillMaxWidth())
        }
    }
}

private fun liveLabel(status: AlertStatus, settings: Settings): String {
    if (!settings.isStreamConfigured) return "non configuré"
    return when (status.live) {
        CameraStreamer.LiveStatus.OFF -> "arrêté"
        CameraStreamer.LiveStatus.CONNECTING -> "connexion…"
        CameraStreamer.LiveStatus.LIVE -> "envoyé à X"
        CameraStreamer.LiveStatus.RECONNECTING -> "reconnexion…"
        CameraStreamer.LiveStatus.FAILED -> "échec" + if (status.liveDetail.isNotBlank()) " (${status.liveDetail})" else ""
    }
}

@Composable
private fun StatusLine(label: String, value: String) {
    Row(Modifier.fillMaxWidth().padding(vertical = 4.dp), horizontalArrangement = Arrangement.SpaceBetween) {
        Text(label, color = Color(0xFF9E9E9E))
        Text(value, color = Color.White, textAlign = TextAlign.End, modifier = Modifier.padding(start = 16.dp))
    }
}

// ---------------------------------------------------------------- Réglages

@Composable
private fun SettingsScreen(settings: Settings, onDone: () -> Unit) {
    val context = LocalContext.current
    var name by remember { mutableStateOf(settings.userName) }
    val contacts = remember { mutableStateListOf<String>().apply { addAll(settings.contacts) } }
    var newNumber by remember { mutableStateOf("") }
    var pin1 by remember { mutableStateOf("") }
    var pin2 by remember { mutableStateOf("") }
    var front by remember { mutableStateOf(settings.useFrontCamera) }
    var streamUrl by remember { mutableStateOf(settings.streamUrl) }
    var streamKey by remember { mutableStateOf(settings.streamKey) }
    var liveLink by remember { mutableStateOf(settings.liveLink) }
    var interval by remember { mutableStateOf(settings.locationIntervalMinutes.toString()) }
    var message by remember { mutableStateOf("") }

    val pickContact = rememberLauncherForActivityResult(ActivityResultContracts.StartActivityForResult()) { result ->
        val uri = result.data?.data ?: return@rememberLauncherForActivityResult
        context.contentResolver.query(
            uri, arrayOf(ContactsContract.CommonDataKinds.Phone.NUMBER), null, null, null,
        )?.use { c ->
            if (c.moveToFirst()) {
                val number = c.getString(0)?.trim().orEmpty()
                if (number.isNotEmpty() && number !in contacts) contacts.add(number)
            }
        }
    }

    fun save(): Boolean {
        if (pin1.isNotEmpty() || !settings.hasPin) {
            if (!Settings.isValidPin(pin1)) { message = "Le code secret doit faire 4 à 8 chiffres."; return false }
            if (pin1 != pin2) { message = "Les deux codes ne sont pas identiques."; return false }
        }
        if (contacts.isEmpty()) { message = "Ajoutez au moins un proche."; return false }
        val url = streamUrl.trim()
        if (url.isNotEmpty() && !url.startsWith("rtmp://", true) && !url.startsWith("rtmps://", true)) {
            message = "L'adresse du serveur doit commencer par rtmp:// ou rtmps://"; return false
        }
        settings.userName = name
        settings.contacts = contacts.toList()
        if (pin1.isNotEmpty()) settings.setPin(pin1)
        settings.useFrontCamera = front
        settings.streamUrl = url
        settings.streamKey = streamKey
        settings.liveLink = liveLink
        settings.locationIntervalMinutes = interval.toIntOrNull() ?: 0
        pin1 = ""; pin2 = ""
        return true
    }

    Column(Modifier.fillMaxSize().padding(20.dp).verticalScroll(rememberScrollState())) {
        Text("Réglages", fontSize = 26.sp, fontWeight = FontWeight.Bold, color = SosDark)

        Section("Vous")
        OutlinedTextField(name, { name = it }, label = { Text("Votre prénom (dans le SMS)") },
            singleLine = true, modifier = Modifier.fillMaxWidth())

        Section("Proches prévenus par SMS")
        contacts.forEach { number ->
            Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                Text(number, Modifier.weight(1f))
                TextButton(onClick = { contacts.remove(number) }) { Text("Retirer") }
            }
        }
        Row(verticalAlignment = Alignment.CenterVertically) {
            OutlinedTextField(
                newNumber, { newNumber = it }, label = { Text("Numéro") }, singleLine = true,
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Phone),
                modifier = Modifier.weight(1f),
            )
            TextButton(onClick = {
                val n = newNumber.trim()
                if (n.isNotEmpty() && n !in contacts) contacts.add(n)
                newNumber = ""
            }) { Text("Ajouter") }
        }
        TextButton(onClick = {
            runCatching {
                pickContact.launch(Intent(Intent.ACTION_PICK, ContactsContract.CommonDataKinds.Phone.CONTENT_URI))
            }
        }) { Text("Choisir dans mes contacts") }

        Section(if (settings.hasPin) "Code secret (laisser vide pour garder l'actuel)" else "Code secret pour arrêter l'alerte")
        PinField(pin1, { pin1 = it }, "Code (4 à 8 chiffres)")
        PinField(pin2, { pin2 = it }, "Confirmer le code")

        Section("Vidéo")
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text("Caméra avant (selfie)", Modifier.weight(1f))
            Switch(front, { front = it })
        }
        Text(
            "Les vidéos sont enregistrées dans Films/SOS Live, en fichiers d'une minute.",
            style = MaterialTheme.typography.bodySmall,
        )

        Section("Direct sur X (facultatif)")
        Text(
            "Sur ordinateur, ouvrez x.com/i/live-studio, créez une source RTMP et copiez ici l'adresse " +
                "du serveur et la clé. Selon les réglages de X, il faudra peut-être lancer la diffusion " +
                "depuis Live Studio : l'appli envoie la vidéo, mais c'est X qui décide de la publier.",
            style = MaterialTheme.typography.bodySmall,
        )
        OutlinedTextField(streamUrl, { streamUrl = it }, label = { Text("Adresse du serveur (rtmps://…)") },
            singleLine = true, modifier = Modifier.fillMaxWidth())
        OutlinedTextField(streamKey, { streamKey = it }, label = { Text("Clé de stream") }, singleLine = true,
            visualTransformation = PasswordVisualTransformation(), modifier = Modifier.fillMaxWidth())
        OutlinedTextField(liveLink, { liveLink = it }, label = { Text("Lien envoyé aux proches (ex. https://x.com/vous)") },
            singleLine = true, modifier = Modifier.fillMaxWidth())

        Section("Position")
        OutlinedTextField(
            interval, { v -> interval = v.filter { it.isDigit() }.take(2) },
            label = { Text("Renvoyer la position toutes les … minutes (0 = jamais)") },
            singleLine = true, keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
            modifier = Modifier.fillMaxWidth(),
        )

        if (message.isNotEmpty()) {
            Spacer(Modifier.height(12.dp))
            Text(message, color = SosDark)
        }
        Spacer(Modifier.height(16.dp))
        Button(onClick = { if (save()) onDone() }, modifier = Modifier.fillMaxWidth()) { Text("Enregistrer") }
        OutlinedButton(
            onClick = {
                if (save()) {
                    val numbers = settings.contacts
                    val text = "Test SOS Live : ${settings.userName.ifBlank { "votre proche" }} vérifie que " +
                        "les alertes vous arrivent bien. Aucune action nécessaire."
                    thread { SmsSender(context.applicationContext).sendToAll(numbers, text) }
                    message = "SMS de test envoyé à ${numbers.size} proche(s)."
                }
            },
            modifier = Modifier.fillMaxWidth(),
        ) { Text("Enregistrer et envoyer un SMS de test") }
        if (settings.missingSetup().isEmpty()) {
            TextButton(onClick = onDone, modifier = Modifier.fillMaxWidth()) { Text("Annuler") }
        }
    }
}

@Composable
private fun Section(title: String) {
    Spacer(Modifier.height(20.dp))
    HorizontalDivider()
    Spacer(Modifier.height(8.dp))
    Text(title, fontWeight = FontWeight.SemiBold)
    Spacer(Modifier.height(4.dp))
}

@Composable
private fun PinField(value: String, onChange: (String) -> Unit, label: String) {
    OutlinedTextField(
        value = value,
        onValueChange = { v -> onChange(v.filter { it.isDigit() }.take(8)) },
        label = { Text(label) },
        singleLine = true,
        visualTransformation = PasswordVisualTransformation(),
        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.NumberPassword),
        modifier = Modifier.fillMaxWidth(),
    )
}
