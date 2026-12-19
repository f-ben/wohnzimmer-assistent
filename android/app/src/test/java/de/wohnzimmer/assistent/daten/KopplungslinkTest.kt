package de.wohnzimmer.assistent.daten

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class KopplungslinkTest {
    @Test
    fun liestLinkAusDemWebinterface() {
        // genau so, wie /api/kopplung ihn baut (Adresse URL-kodiert)
        val k = Kopplungslink.lesen("wohnzimmer://koppeln?u=http%3A%2F%2F192.168.100.20%3A8080&c=483920")
        assertEquals(Kopplung("http://192.168.100.20:8080", "483920"), k)
    }

    @Test
    fun lehntFremdeOderKaputteLinksAb() {
        listOf(
            "https://example.com/?u=x&c=123456",
            "wohnzimmer://anderes?u=http%3A%2F%2Fpi%3A8080&c=123456",
            "wohnzimmer://koppeln?u=http%3A%2F%2Fpi%3A8080",
            "wohnzimmer://koppeln?c=123456",
            "wohnzimmer://koppeln?u=http%3A%2F%2Fpi%3A8080&c=12345",
            "wohnzimmer://koppeln?u=http%3A%2F%2Fpi%3A8080%2Fapi&c=123456",
            "kein link",
            "",
        ).forEach { assertNull(it, Kopplungslink.lesen(it)) }
    }

    @Test
    fun adresseVonHand() {
        assertEquals("http://192.168.100.20:8080", Kopplungslink.adresseBereinigen(" 192.168.100.20:8080/ "))
        assertEquals("http://claude.fey.local:8080", Kopplungslink.adresseBereinigen("http://claude.fey.local:8080"))
        assertEquals("https://pi.example:8443", Kopplungslink.adresseBereinigen("https://pi.example:8443"))
        assertNull(Kopplungslink.adresseBereinigen(""))
        assertNull(Kopplungslink.adresseBereinigen("http://"))
        assertNull(Kopplungslink.adresseBereinigen("http://pi:8080/api/app"))
    }

    @Test
    fun codeVonHand() {
        assertEquals("483920", Kopplungslink.codeBereinigen("483 920"))
        assertEquals("483920", Kopplungslink.codeBereinigen("483-920"))
        assertNull(Kopplungslink.codeBereinigen("48392"))
        assertNull(Kopplungslink.codeBereinigen("4839201"))
        assertNull(Kopplungslink.codeBereinigen("48a920"))
    }
}
