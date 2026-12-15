package app.soslive

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class SettingsTest {

    @Test
    fun pinMustBeFourToEightDigits() {
        assertTrue(Settings.isValidPin("1234"))
        assertTrue(Settings.isValidPin("12345678"))
        assertFalse(Settings.isValidPin("123"))
        assertFalse(Settings.isValidPin("123456789"))
        assertFalse(Settings.isValidPin("12a4"))
        assertFalse(Settings.isValidPin(""))
    }

    @Test
    fun pinHashIsStableAndDependsOnSalt() {
        val salt = ByteArray(16) { it.toByte() }
        val other = ByteArray(16) { (it + 1).toByte() }
        assertEquals(Settings.hashPin("1234", salt), Settings.hashPin("1234", salt))
        assertNotEquals(Settings.hashPin("1234", salt), Settings.hashPin("1235", salt))
        assertNotEquals(Settings.hashPin("1234", salt), Settings.hashPin("1234", other))
        assertFalse(Settings.hashPin("1234", salt).contains("1234"))
    }

    @Test
    fun streamUrlJoinsServerAndKey() {
        assertEquals("rtmps://host:443/x/KEY", Settings.fullStreamUrl("rtmps://host:443/x", "KEY"))
        assertEquals("rtmps://host:443/x/KEY", Settings.fullStreamUrl("rtmps://host:443/x/", " KEY "))
        assertEquals("rtmp://host/app", Settings.fullStreamUrl("rtmp://host/app", ""))
        assertEquals("", Settings.fullStreamUrl("  ", "KEY"))
    }
}
