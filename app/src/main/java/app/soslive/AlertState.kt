package app.soslive

import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update

/** État de l'alerte, partagé entre le service et l'écran. */
data class AlertStatus(
    val active: Boolean = false,
    val startedAt: Long = 0L,
    val recording: Boolean = false,
    val live: CameraStreamer.LiveStatus = CameraStreamer.LiveStatus.OFF,
    val liveDetail: String = "",
    val smsSent: Int = 0,
    val lastPosition: Position? = null,
    val messages: List<String> = emptyList(),
)

object AlertState {
    private val _status = MutableStateFlow(AlertStatus())
    val status: StateFlow<AlertStatus> = _status.asStateFlow()

    fun update(transform: (AlertStatus) -> AlertStatus) = _status.update(transform)

    /** Ajoute une ligne au journal affiché à l'écran (les 20 dernières). */
    fun log(message: String) = _status.update { it.copy(messages = (it.messages + message).takeLast(20)) }

    fun reset() {
        _status.value = AlertStatus()
    }
}
