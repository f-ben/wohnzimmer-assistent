package de.wohnzimmer.assistent.sprache

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class SatzStromTest {
    /** Wie der Pi die Rezept-Frage streamt: erst der Satz vor der Suche, dann ein Absatz, dann die Antwort in Stücken. */
    @Test
    fun momentSatzKommtSofortNichtErstMitDerAntwort() {
        val s = SatzStrom()
        assertEquals(emptyList<String>(), s.feed("Moment, ich schaue"))
        assertEquals(emptyList<String>(), s.feed(" nach."))             // Punkt am Ende: noch nicht sicher
        assertEquals(listOf("Moment, ich schaue nach."), s.feed("\n"))   // Absatz vor dem Werkzeugaufruf: sofort raus
        assertEquals(emptyList<String>(), s.feed("Ich vermute, du meinst Suaa"))
        assertEquals(listOf("Ich vermute, du meinst Suaasat."), s.feed("sat. Das ist "))
        assertEquals(emptyList<String>(), s.feed("eine Suppe"))
        assertEquals("Das ist eine Suppe", s.rest())
        assertNull(s.rest())
    }

    @Test
    fun keineGrenzeBeiDatumZahlUndAbkuerzung() {
        val s = SatzStrom()
        assertEquals(emptyList<String>(), s.feed("Er wurde am 15. September gewählt, z. B. mit ca. "))
        assertEquals(listOf("Er wurde am 15. September gewählt, z. B. mit ca. 60 Prozent."), s.feed("60 Prozent. "))
    }

    @Test
    fun kurzerErsterSatzDarfRausSpaeterNichtZuKurz() {
        val s = SatzStrom()
        assertEquals(listOf("51 Euro."), s.feed("51 Euro. "))            // Antwort auf eine Rechenfrage: gleich sprechen
        assertEquals(emptyList<String>(), s.feed("Okay. "))              // später: zu kurz, wird angehängt
        assertEquals(listOf("Okay. Sonst noch etwas?"), s.feed("Sonst noch etwas? "))
    }

    @Test
    fun markdownUndLeereAbsaetzeFallenWeg() {
        val s = SatzStrom()
        assertEquals(listOf("Wichtig: so geht es."), s.feed("**Wichtig:** so geht es.\n\n\n"))
        assertEquals(emptyList<String>(), s.feed("\n"))
    }
}
