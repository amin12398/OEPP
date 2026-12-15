package app.soslive

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class SmsMessagesTest {

    // Alphabet GSM 03.38 (table de base + extension) : tout autre caractère force l'Unicode.
    private val gsmBasic = "@£\$¥èéùìòÇ\nØø\rÅåΔ_ΦΓΛΩΠΨΣΘΞÆæßÉ !\"#¤%&'()*+,-./0123456789:;<=>?" +
        "¡ABCDEFGHIJKLMNOPQRSTUVWXYZÄÖÑÜ§¿abcdefghijklmnopqrstuvwxyzäöñüà"
    private val gsmExtension = "^{}\\[~]|€"

    private fun assertGsm(text: String) {
        val bad = text.filter { it !in gsmBasic && it !in gsmExtension }
        assertTrue("Caractères hors alphabet GSM : '$bad' dans : $text", bad.isEmpty())
    }

    private val now = 1_700_000_000_000L
    private val pos = Position(48.8566, 2.3522, 12.4f, now)

    @Test
    fun mapsLinkUsesDotDecimalsWhateverTheLocale() {
        assertEquals("https://maps.google.com/?q=48.856600,2.352200", SmsMessages.mapsLink(pos))
    }

    @Test
    fun alertMessageContainsPositionNameAndLiveLink() {
        val text = SmsMessages.alertStarted("Amina", pos, "https://x.com/amina", now)
        assertTrue(text.contains("Amina"))
        assertTrue(text.contains("https://maps.google.com/?q=48.856600,2.352200"))
        assertTrue(text.contains("~12 m"))
        assertTrue(text.contains("https://x.com/amina"))
        assertTrue(text.contains("112"))
        assertGsm(text)
    }

    @Test
    fun alertMessageWorksWithoutPositionOrName() {
        val text = SmsMessages.alertStarted("", null, "", now)
        assertTrue(text.contains("Votre proche"))
        assertTrue(text.contains("Position indisponible"))
        assertFalse(text.contains("direct"))
        assertGsm(text)
    }

    @Test
    fun oldPositionMentionsItsAge() {
        val old = pos.copy(timeMillis = now - 10 * 60_000)
        assertTrue(SmsMessages.alertStarted("A", old, "", now).contains("il y a 10 min"))
    }

    @Test
    fun allMessagesStayInGsmAlphabet() {
        assertGsm(SmsMessages.positionUpdate("Amina", pos, now))
        assertGsm(SmsMessages.alertStopped("Amina"))
    }
}
