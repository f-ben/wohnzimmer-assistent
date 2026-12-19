package de.wohnzimmer.assistent.daten

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class BefehleTest {
    private val licht = Befehl("Licht Wohnzimmer", "Mach das Licht im Wohnzimmer an.", "licht")
    private val nacht = Befehl("Gute Nacht", "Mach alle Lichter aus.", "mond")

    @Test
    fun eigeneNachDenenVomPiUndGleicherTitelErsetzt() {
        val eigen = Befehl("gute nacht", "Mach alles aus und schließ die Rollläden.", "mond")
        val k = BefehleLogik.kacheln(listOf(licht, nacht), listOf(eigen))
        assertEquals(listOf(licht to false, eigen to true), k.map { it.befehl to it.eigen })
    }

    @Test
    fun speichernAnlegenAendernUngueltig() {
        var e = BefehleLogik.speichern(emptyList(), null, " Flur aus ", " Licht im Flur aus. ", "licht")!!
        assertEquals(listOf(Befehl("Flur aus", "Licht im Flur aus.", "licht")), e)
        e = BefehleLogik.speichern(e, null, "Kaffee", "Schalte die Kaffeemaschine ein.", "")!!
        // Ändern behält die Stelle
        e = BefehleLogik.speichern(e, e[0], "Flur", "Licht im Flur aus.", "mond")!!
        assertEquals(listOf("Flur", "Kaffee"), e.map { it.titel })
        // gleicher Titel überschreibt statt doppelt
        e = BefehleLogik.speichern(e, null, "kaffee", "Kaffee kochen.", "")!!
        assertEquals(listOf("Flur", "kaffee"), e.map { it.titel })
        assertNull(BefehleLogik.speichern(e, null, " ", "x", ""))
        assertNull(BefehleLogik.speichern(e, null, "x", "", ""))
    }

    @Test
    fun anzeigeDerStatuskarte() {
        assertEquals("0,1 kW", BefehleLogik.pv(0.12))
        assertEquals("2,3 kW", BefehleLogik.pv(2.3))
        assertEquals("−1,5 kW", BefehleLogik.pv(-1.5))
        assertEquals("0,0 kW", BefehleLogik.pv(-0.01))
        assertEquals("–", BefehleLogik.pv(null))
        assertEquals("35 %", BefehleLogik.lautstaerke(35))
        assertEquals("–", BefehleLogik.lautstaerke(null))
        assertEquals("11:47", BefehleLogik.restzeit(707))
        assertEquals("0:05", BefehleLogik.restzeit(5))
        assertEquals("1:05:00", BefehleLogik.restzeit(3900))
    }

    @Test
    fun pvSensorPruefen() {
        assertEquals(true, BefehleLogik.pvSensorGueltig(""))
        assertEquals(true, BefehleLogik.pvSensorGueltig("sensor.zahler_411_kpl_leistung"))
        assertEquals(true, BefehleLogik.pvSensorGueltig(" Sensor.Neu "))
        assertEquals(false, BefehleLogik.pvSensorGueltig("light.wohnzimmer"))
        assertEquals(false, BefehleLogik.pvSensorGueltig("sensor."))
        assertEquals(false, BefehleLogik.pvSensorGueltig("sensor.a b"))
    }

    @Test
    fun zustandUndGrosseZeile() {
        val z = AssistentZustand(zustand = "bereit", letzteAntwort = "Licht ist an, 60 Prozent.", letzteZeit = 1000.0)
        assertEquals("bereit", BefehleLogik.zustandText(z))
        assertEquals("spricht gerade", BefehleLogik.zustandText(z.copy(spricht = true)))
        assertEquals("Assistent läuft nicht", BefehleLogik.zustandText(null))
        assertEquals("„Licht ist an, 60 Prozent.“", BefehleLogik.grosseZeile(z, 1100.0))
        assertEquals("Alles ruhig", BefehleLogik.grosseZeile(z, 1000.0 + 601))
    }

    @Test
    fun geraeteKacheln() {
        // Mit Gerät braucht es keinen Satz; nur Lichter und Schalter
        val e = BefehleLogik.speichern(emptyList(), null, "Flur", "", "licht", " Light.Flur ")!!
        assertEquals(Befehl("Flur", "", "licht", "light.flur"), e.single())
        assertNull(BefehleLogik.speichern(emptyList(), null, "Tür", "", "", "lock.haustuer"))
        assertNull(BefehleLogik.speichern(emptyList(), null, "Leer", "", "", ""))
        assertEquals("an · 60 %", BefehleLogik.geraetText(GeraetZustand("on", 60)))
        assertEquals("an", BefehleLogik.geraetText(GeraetZustand("on")))
        assertEquals("aus", BefehleLogik.geraetText(GeraetZustand("off")))
        assertEquals("nicht erreichbar", BefehleLogik.geraetText(GeraetZustand("unavailable")))
        assertNull(BefehleLogik.geraetText(null))
        val z = BefehleZustand(vomPi = listOf(Befehl("Licht", entity = "light.wohnzimmer")),
            eigene = listOf(Befehl("Flur", entity = "light.flur"), Befehl("Wetter", "Wie wird das Wetter?")))
        assertEquals(listOf("light.wohnzimmer", "light.flur"), z.kachelGeraete)
    }
}
