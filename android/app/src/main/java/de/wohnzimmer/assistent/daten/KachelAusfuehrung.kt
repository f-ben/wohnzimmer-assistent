package de.wohnzimmer.assistent.daten

/**
 * Eine Kachel ausführen – für die Schnellzugriff-Widgets (im Hintergrund, ohne App): Gerät direkt umschalten oder den
 * Satz als Kachel-Frage an den Pi (die KI stellt dann keine Rückfragen). ApiFehler gehen an den Aufrufer.
 */
object KachelAusfuehrung {
    data class Ergebnis(val text: String, val fehler: Boolean, val geraet: GeraetZustand? = null)

    /** [handyTimer]/[timer]: Timer-Kacheln stellen den Timer auf dem Handy (siehe [TimerLogik]). */
    suspend fun ausfuehren(
        api: Api, b: Befehl, laut: Boolean,
        handyTimer: List<TimerAnPi>? = null, timer: suspend (FrageEreignis.Timer) -> Unit = {},
    ): Ergebnis {
        if (b.entity.isNotBlank()) {
            val z = api.schalten(b.entity)
            return Ergebnis(BefehleLogik.geraetText(z) ?: "geschaltet", false, z)
        }
        var text = ""
        var fehler = false
        api.fragen(b.satz, laut, kachel = true, handyTimer = handyTimer).collect { e ->
            when (e) {
                is FrageEreignis.Stueck -> text += e.text
                is FrageEreignis.Fertig -> text = e.antwort.ifBlank { text }
                is FrageEreignis.Fehler -> { text = e.meldung; fehler = true }
                is FrageEreignis.Bilder, is FrageEreignis.Videos -> Unit
                is FrageEreignis.Timer -> timer(e)
            }
        }
        return Ergebnis(text.trim().ifEmpty { "Erledigt." }, fehler)
    }
}
