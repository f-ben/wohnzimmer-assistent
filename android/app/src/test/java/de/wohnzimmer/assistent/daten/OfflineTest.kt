package de.wohnzimmer.assistent.daten

import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class OfflineTest {
    // ------------------------------------------------------------ Verbindungswächter

    private class Welt(var antwortetAbVersuch: Int = Int.MAX_VALUE, var wgDa: Boolean = true) {
        var versuche = 0
        var tunnelBefehle = 0
        var gewartetMs = 0L
        val waechter = Verbindungswaechter(
            erreichbar = { versuche++; versuche >= antwortetAbVersuch },
            tunnelAn = { tunnelBefehle++; wgDa },
            warten = { gewartetMs += it },
        )
    }

    @Test
    fun zuHauseSofortOnlineOhneTunnel() = runTest {
        val w = Welt(antwortetAbVersuch = 1)
        assertEquals(Verbindungswaechter.Ergebnis(online = true, tunnelEingeschaltet = false), w.waechter.pruefen(true))
        assertEquals(0, w.tunnelBefehle)
    }

    @Test
    fun unterwegsTunnelEinUndOnline() = runTest {
        val w = Welt(antwortetAbVersuch = 3)       // zwei Versuche ohne Tunnel, der erste mit Tunnel klappt
        assertEquals(Verbindungswaechter.Ergebnis(online = true, tunnelEingeschaltet = true), w.waechter.pruefen(true))
        assertEquals(1, w.tunnelBefehle)
        assertEquals(2_000L, w.gewartetMs)
    }

    @Test
    fun tunnelHilftNichtNachZehnSekundenOffline() = runTest {
        val w = Welt()
        assertEquals(Verbindungswaechter.Ergebnis(online = false, tunnelEingeschaltet = true), w.waechter.pruefen(true))
        assertEquals(1 + Verbindungswaechter.NEU_VOR_TUNNEL + Verbindungswaechter.VERSUCHE_MIT_TUNNEL, w.versuche)
        assertEquals(11_000L, w.gewartetMs)
    }

    @Test
    fun tunnelWirdBeiJedemFehlversuchNeuEingeschaltet() = runTest {
        // Punkt 9: Nach einem ersten Versuch (Tunnel kam nicht hoch oder wurde von Hand ausgeschaltet) muss der
        // nächste Versuch wieder einschalten – früher blieb die App dann für immer offline
        val w = Welt()
        w.waechter.pruefen(true)
        w.antwortetAbVersuch = w.versuche + 3
        val e = w.waechter.pruefen(true)
        assertEquals(2, w.tunnelBefehle)
        assertTrue(e.online)
        assertTrue(e.tunnelEingeschaltet)
    }

    @Test
    fun ohneAutoVpnOderOhneWireGuard() = runTest {
        for ((auto, wg) in listOf(false to true, true to false)) {
            val w = Welt(wgDa = wg)
            val e = w.waechter.pruefen(auto)
            assertFalse(e.online)
            assertFalse(e.tunnelEingeschaltet)
            assertEquals("höchstens kurz warten", if (auto) 1_000L else 3_000L, w.gewartetMs)
        }
    }

    // ------------------------------------------------------------ Einkaufsliste offline

    @Test
    fun offlineAbhakenUndHinzufuegenSofortSichtbar() {
        var z = EinkaufZustand(artikel = listOf("Milch", "Eier"), geladen = true)
        z = EinkaufLogik.offline(z, listOf(Aenderung(hinzu = false, artikel = "Milch")))
        z = EinkaufLogik.offline(z, listOf(Aenderung(true, "Brot"), Aenderung(true, "eier")))
        assertEquals(listOf("Eier", "Brot"), z.artikel)          // „eier“ stand schon drauf
        assertEquals(listOf("Milch"), z.erledigt)
        assertEquals(3, z.warteschlange.size)
    }

    @Test
    fun zusammenfassenZaehltNurDieLetzteAenderung() {
        val ws = listOf(
            Aenderung(false, "Milch"), Aenderung(true, "Milch"),   // erst weg, dann wieder drauf → bleibt drauf
            Aenderung(true, "Brot"), Aenderung(false, " brot "),    // offline dazu und wieder weg → weg
            Aenderung(true, "Käse"),
            Aenderung(false, "Eier"),
        )
        val (hinzu, weg, loeschen) = EinkaufLogik.zusammenfassen(ws)
        assertEquals(listOf("Milch", "Käse"), hinzu)
        assertEquals(listOf("brot", "Eier"), weg)
        assertEquals(emptyList<String>(), loeschen)
        assertTrue("nie in beiden Listen", hinzu.map { it.lowercase() }.intersect(weg.map { it.lowercase() }.toSet()).isEmpty())
    }

    @Test
    fun offlineErledigteZuruecklegenUndLoeschen() {
        var z = EinkaufZustand(artikel = listOf("Brot"), erledigt = listOf("Milch", "Eier"), geladen = true)
        z = EinkaufLogik.offline(z, listOf(Aenderung(hinzu = false, artikel = "Brot")))            // abhaken
        assertEquals(listOf("Brot", "Milch", "Eier"), z.erledigt)
        z = EinkaufLogik.offline(z, listOf(Aenderung(hinzu = true, artikel = "milch")))            // zurücklegen
        z = EinkaufLogik.offline(z, listOf(Aenderung(false, "Eier", loeschen = true), Aenderung(false, "Brot", loeschen = true)))
        assertEquals(listOf("milch"), z.artikel)
        assertEquals(emptyList<String>(), z.erledigt)
        // Beim Abgleich: abgehakt und dann gelöscht zählt als löschen (der Pi findet es dann auch unter den offenen)
        val p = EinkaufLogik.zusammenfassen(z.warteschlange)
        assertEquals(listOf("milch"), p.hinzu)
        assertEquals(emptyList<String>(), p.weg)
        assertEquals(listOf("Eier", "Brot"), p.loeschen)
        // Gespeicherte Erledigte mit Warteschlange
        assertEquals(listOf("Käse", "Tee"),
            EinkaufLogik.anwendenErledigt(listOf("Milch", "Tee"), listOf(Aenderung(true, "milch"), Aenderung(false, "Käse"))))
    }

    @Test
    fun alteWarteschlangeOhneLoeschenBleibtLesbar() {
        val alt = Api.json.decodeFromString(Warteschlange.serializer(), """{"aenderungen":[{"hinzu":false,"artikel":"Milch"}]}""")
        assertEquals(listOf(Aenderung(false, "Milch", loeschen = false)), alt.aenderungen)
    }

    @Test
    fun zwischengespeicherteListeMitWarteschlange() {
        assertEquals(listOf("Eier", "Brot"),
            EinkaufLogik.anwenden(listOf("Milch", "Eier"), listOf(Aenderung(false, "milch"), Aenderung(true, "Brot"))))
    }

    @Test
    fun nachLangerPauseAufWlanWartenStattGleichOffline() = runTest {
        // Regression: Bildschirm war länger aus, das WLAN wacht erst auf – der erste Fehlversuch hieß sofort „offline“
        for (auto in listOf(true, false)) {
            val w = Welt(antwortetAbVersuch = 2)
            assertEquals(Verbindungswaechter.Ergebnis(online = true, tunnelEingeschaltet = false), w.waechter.pruefen(auto))
            assertEquals("Tunnel zu Hause nicht anfassen", 0, w.tunnelBefehle)
        }
    }

    @Test
    fun ohneJedesNetzErstDaraufWarten() = runTest {
        // Regression: Ohne Netz scheitert jeder Versuch sofort – die App gab auf, bevor das WLAN wieder da war
        for ((netzNachMs, online) in listOf(6_000L to true, Long.MAX_VALUE to false)) {
            var zeit = 0L
            val e = Verbindungswaechter(
                erreichbar = { zeit >= netzNachMs }, tunnelAn = { false }, warten = { zeit += it }, netzDa = { zeit >= netzNachMs },
            ).pruefen(false)
            assertEquals(online, e.online)
            assertTrue("nicht ewig", zeit <= Verbindungswaechter.NETZ_WARTEN_MS + 3_000L)
        }
    }

    @Test
    fun wiederholungNurWennNichtsGesendetWurde() = runTest {
        var versuche = 0
        var verbunden = 0
        assertEquals("Antwort", mitWiederholung({ verbunden++; true }) {
            if (++versuche == 1) throw ApiFehler.NichtErreichbar("ConnectException", gesendet = false)
            "Antwort"
        })
        assertEquals(2 to 1, versuche to verbunden)

        // Schon unterwegs: „Licht umschalten“ darf nicht doppelt laufen. Und ohne Verbindung bleibt es beim Fehler.
        for ((gesendet, geht) in listOf(true to true, false to false)) {
            versuche = 0
            try {
                mitWiederholung<String>({ geht }) { versuche++; throw ApiFehler.NichtErreichbar("x", gesendet) }
                org.junit.Assert.fail()
            } catch (e: ApiFehler.NichtErreichbar) {
                assertEquals(1, versuche)
            }
        }
    }
}
