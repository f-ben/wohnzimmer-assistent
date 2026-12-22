package de.wohnzimmer.assistent.sprache

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import java.nio.ByteBuffer
import java.nio.ByteOrder

class SpracheTest {
    @Test
    fun nachNeuinstallationSprichtDerPi() {
        // Punkt 8: frische Vorlieben (nichts gespeichert) → Sprachausgabe „Remote“
        assertTrue(de.wohnzimmer.assistent.daten.Vorlieben().nacht)   // Standard: Nacht = bisheriges Farbschema
        assertEquals(Sprachausgabe.REMOTE, de.wohnzimmer.assistent.daten.Vorlieben().sprachausgabe)
    }

    @Test
    fun wavKopfWieVomPiErwartet() {
        val wav = Wav.bauen(shortArrayOf(1, -2, 3))
        val b = ByteBuffer.wrap(wav).order(ByteOrder.LITTLE_ENDIAN)
        assertEquals(44 + 6, wav.size)
        assertEquals("RIFF", String(wav, 0, 4))
        assertEquals(36 + 6, b.getInt(4))
        assertEquals("WAVEfmt ", String(wav, 8, 8))
        assertEquals(1, b.getShort(20).toInt())        // PCM
        assertEquals(1, b.getShort(22).toInt())        // mono
        assertEquals(16000, b.getInt(24))
        assertEquals(32000, b.getInt(28))
        assertEquals(16, b.getShort(34).toInt())
        assertEquals("data", String(wav, 36, 4))
        assertEquals(6, b.getInt(40))
        assertEquals(-2, b.getShort(46).toInt())
    }

    @Test
    fun pegel() {
        assertEquals(-90.0, SprachEnde.pegel(ShortArray(100)), 0.01)
        assertEquals(0.0, SprachEnde.pegel(ShortArray(100) { 32767 }), 0.01)
        assertEquals(-20.0, SprachEnde.pegel(ShortArray(100) { 3277 }), 0.1)
    }

    private fun lauf(ende: SprachEnde, db: Double, ms: Int): SprachEnde.Stand {
        var s = SprachEnde.Stand.WEITER
        repeat(ms / 80) { if (s == SprachEnde.Stand.WEITER) s = ende.weiter(db, 80) }
        return s
    }

    @Test
    fun endetNachSprechpause() {
        val e = SprachEnde()
        assertEquals(SprachEnde.Stand.WEITER, lauf(e, -60.0, 400))   // Rauschen
        assertEquals(SprachEnde.Stand.WEITER, lauf(e, -25.0, 1500))  // Sprache
        assertEquals(SprachEnde.Stand.WEITER, lauf(e, -58.0, 800))   // kurze Pause: weiter
        assertEquals(SprachEnde.Stand.WEITER, lauf(e, -25.0, 500))
        assertEquals(SprachEnde.Stand.FERTIG, lauf(e, -58.0, 1300))  // 1,2 s Stille: fertig
    }

    @Test
    fun ohneSpracheNichtsGehoert() {
        val e = SprachEnde()
        assertEquals(SprachEnde.Stand.NICHTS_GEHOERT, lauf(e, -60.0, 7000))
    }

    @Test
    fun knackenIstKeineSprache() {
        val e = SprachEnde()
        lauf(e, -60.0, 400)
        assertEquals(SprachEnde.Stand.WEITER, lauf(e, -20.0, 160))   // kurzes Geräusch < 300 ms
        assertEquals(SprachEnde.Stand.WEITER, lauf(e, -60.0, 2000))  // danach Stille: noch nicht fertig
    }

    @Test
    fun lautesZimmerHebtDieSchwelle() {
        val e = SprachEnde()
        lauf(e, -35.0, 400)                                           // laufender Fernseher
        assertEquals(SprachEnde.Stand.WEITER, lauf(e, -33.0, 2000))   // kaum lauter: keine Sprache
        assertEquals(SprachEnde.Stand.WEITER, lauf(e, -15.0, 800))
        assertEquals(SprachEnde.Stand.FERTIG, lauf(e, -34.0, 1300))
    }

    @Test
    fun spaetestensNachDreissigSekunden() {
        val e = SprachEnde()
        lauf(e, -60.0, 400)
        assertEquals(SprachEnde.Stand.FERTIG, lauf(e, -20.0, 31_000))
    }

    @Test
    fun vorlesenNichtDoppelt() {
        assertTrue(Vorlesen.SPRACHE.jetzt(perSprache = true, imWohnzimmer = false))
        assertFalse(Vorlesen.SPRACHE.jetzt(perSprache = false, imWohnzimmer = false))
        assertTrue(Vorlesen.IMMER.jetzt(perSprache = false, imWohnzimmer = false))
        assertFalse(Vorlesen.IMMER.jetzt(perSprache = true, imWohnzimmer = true))   // Wohnzimmer spricht schon
        assertFalse(Vorlesen.AUS.jetzt(perSprache = true, imWohnzimmer = false))
    }

    @Test
    fun saetzeFuerDiePiStimme() {
        assertEquals(
            listOf("Morgen bewölkt, 4 bis 9 Grad.", "Ab Mittag leichter Regen. Schirm mit!"),
            Saetze.teilen("Morgen bewölkt, 4 bis 9 Grad. Ab Mittag leichter Regen. Schirm mit!"),
        )
        // kurze Stücke kommen zusammen, Markdown fällt weg
        assertEquals(listOf("Ja. Gern. **Erledigt**, Licht ist aus.".replace("**", "")), Saetze.teilen("Ja. Gern. **Erledigt**, Licht ist aus."))
        assertEquals(emptyList<String>(), Saetze.teilen("  "))
        assertTrue(Saetze.teilen("a".repeat(500)).all { it.length <= 300 })
    }

    @Test
    fun emojisWerdenNichtVorgelesen() {
        assertEquals("Morgen wird es klar. Viel Spaß!", Saetze.ohneEmojis("Morgen wird es klar ☀️. Viel Spaß! 🍎👨‍🍳"))
        assertEquals("Die 1 aus Köln", Saetze.ohneEmojis("❤️ 👍🏽 Die 1️⃣ aus Köln 🇩🇪"))
        assertEquals("", Saetze.ohneEmojis("😅"))
        assertEquals("", Saetze.ohneEmojis(" 😅 !"))
        assertEquals("4 bis 9 Grad – „Schirm“ mit, 15 %.", Saetze.ohneEmojis("4 bis 9 Grad – „Schirm“ mit, 15 %."))
    }
}
