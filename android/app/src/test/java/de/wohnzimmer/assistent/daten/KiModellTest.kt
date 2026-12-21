package de.wohnzimmer.assistent.daten

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class KiModellTest {
    private val auswahl = KiAuswahl(
        aktiv = KiAktiv("lokal", "Qwen", "http://basalt/v1"),
        gehirn = "lokal", modell = "Qwen",
        liste = listOf(KiModell("Qwen", "Qwen 35B"), KiModell("Gemma")),
    )

    @Test
    fun geaendertNurBeiAbweichung() {
        val z = KiModellZustand().mit(auswahl)
        assertFalse(z.geaendert)
        assertTrue(z.copy(modell = "Gemma").geaendert)
        assertFalse(z.copy(modell = "").geaendert)            // ohne Modell gibt es nichts zu übernehmen
        assertFalse(KiModellZustand(modell = "x").geaendert)   // noch nichts vom Pi geladen
    }

    @Test
    fun titelUndAnbieter() {
        val z = KiModellZustand().mit(auswahl)
        assertEquals("Qwen 35B", z.modellTitel)
        assertEquals("Gemma", z.copy(modell = "Gemma").modellTitel)
        assertEquals("eigenes", z.copy(modell = "eigenes").modellTitel)
        assertEquals("Claude (Anthropic)", KiModellZustand.anbieterTitel("claude"))
        assertEquals("neu", KiModellZustand.anbieterTitel("neu"))
    }

    @Test
    fun uebernommenSetztAktiv() {
        val z = KiModellZustand().mit(auswahl).copy(modell = "Gemma", speichert = true)
            .uebernommen("claude-x übernommen")
        assertEquals(KiAktiv("lokal", "Gemma", "http://basalt/v1"), z.aktiv)   // Anbieter und Server bleiben
        assertFalse(z.geaendert || z.speichert || z.fehler)
        assertEquals("claude-x übernommen", z.meldung)
        assertEquals("Übernommen – der Assistent startet neu.", KiModellZustand().uebernommen("").meldung)
    }

    @Test
    fun altesPiPaket() {
        assertEquals(KiModellZustand.ALTES_PAKET, KiModellZustand.fehlertext(ApiFehler.Server(404, "nicht gefunden"), "x"))
        assertEquals("x", KiModellZustand.fehlertext(ApiFehler.Server(400, "Bitte ein Modell wählen"), "x"))
        assertEquals("x", KiModellZustand.fehlertext(ApiFehler.NichtGekoppelt(), "x"))
    }
}
