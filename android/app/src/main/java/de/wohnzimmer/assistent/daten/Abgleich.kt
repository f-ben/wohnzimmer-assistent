package de.wohnzimmer.assistent.daten

/**
 * Offline gemachte Änderungen an den Pi schicken – aus der App und aus der Hintergrund-Arbeit.
 * Gibt das Ergebnis zurück (null = nichts zu tun). Klappt es nicht, bleibt die Warteschlange stehen.
 */
object Abgleich {
    suspend fun ausfuehren(api: Api, speicher: Speicher): EinkaufErgebnis? {
        val ws = speicher.warteschlange()
        if (ws.isEmpty()) return null
        val p = EinkaufLogik.zusammenfassen(ws)
        val e = api.einkaufAendern(hinzufuegen = p.hinzu, entfernen = p.weg, loeschen = p.loeschen)
        // Nur löschen, was wir geschickt haben – kam inzwischen etwas dazu, bleibt es stehen
        speicher.warteschlangeSpeichern(speicher.warteschlange().drop(ws.size))
        speicher.einkaufCacheSpeichern(e.artikel, e.erledigt)
        return e
    }
}
