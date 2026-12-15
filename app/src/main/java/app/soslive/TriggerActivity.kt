package app.soslive

import android.app.Activity
import android.content.Intent

/**
 * Écran invisible qui déclenche l'alerte puis se ferme aussitôt.
 *
 * Utilisé par le widget et la tuile des réglages rapides : Android n'autorise un service
 * à ouvrir la caméra et le micro que s'il a été lancé pendant que l'appli est visible.
 * Si la configuration est incomplète, on ouvre l'appli à la place.
 */
class TriggerActivity : Activity() {

    private var done = false

    // Dans onResume (et pas onCreate) : l'appli est alors réellement au premier plan,
    // condition pour que le service ait droit à la caméra et au micro.
    override fun onResume() {
        super.onResume()
        if (done) return
        done = true
        if (Settings(this).missingSetup().isEmpty()) {
            AlertService.start(this)
        } else {
            startActivity(Intent(this, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
        }
        finish()
    }

    companion object {
        fun intent(activity: android.content.Context): Intent =
            Intent(activity, TriggerActivity::class.java)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_NO_ANIMATION)
    }
}
