package de.wohnzimmer.assistent.daten

/**
 * Zustand der Einkaufsliste in der App.
 * [erledigt]: abgehakte Einträge (in Home Assistant „erledigt“) – unter „Erledigte anzeigen“ zurücklegen oder löschen.
 * [wartet]: abgehakt, aber der Pi hat es noch nicht bestätigt – solche Einträge bleiben weg, auch wenn eine
 * ältere Antwort sie noch enthält.
 */
data class EinkaufZustand(
    val artikel: List<String> = emptyList(),
    val erledigt: List<String> = emptyList(),
    val wartet: Set<String> = emptySet(),
    val laedt: Boolean = false,
    val geladen: Boolean = false,
    val fehler: String? = null,
    val hinweis: String? = null,
    /** Text im Eingabefeld – liegt hier, damit Diktieren per Mikrofon hineinschreiben kann. */
    val eingabe: String = "",
    /** Offline gemacht, noch nicht beim Pi angekommen. */
    val warteschlange: List<Aenderung> = emptyList(),
)

/**
 * Eine offline gemachte Änderung an der Einkaufsliste: hinzu (auch Zurücklegen), sonst abhaken – oder mit [loeschen]
 * ganz aus der Liste nehmen.
 */
@kotlinx.serialization.Serializable
data class Aenderung(val hinzu: Boolean, val artikel: String, val loeschen: Boolean = false)

/** Was beim Abgleich an den Pi geht. */
data class Abgleichpaket(val hinzu: List<String>, val weg: List<String>, val loeschen: List<String>)

@kotlinx.serialization.Serializable
data class Warteschlange(val aenderungen: List<Aenderung> = emptyList())

object EinkaufLogik {
    /** „Milch, Eier; Brot“ → [Milch, Eier, Brot]. Kein Trennen an „und“ – „Salz und Pfeffer“ bleibt ein Eintrag. */
    fun eingabe(text: String): List<String> =
        text.split(',', ';', '\n').map { it.trim() }.filter { it.isNotEmpty() }.distinctBy { it.lowercase() }

    fun abhaken(z: EinkaufZustand, artikel: String) = z.copy(
        artikel = z.artikel - artikel,
        erledigt = listOf(artikel) + (z.erledigt - artikel),
        wartet = z.wartet + artikel,
        fehler = null,
    )

    /** Abhaken hat nicht geklappt: Eintrag wieder auf die Liste. */
    fun abhakenRueckgaengig(z: EinkaufZustand, artikel: String) = z.copy(
        artikel = if (artikel in z.artikel) z.artikel else z.artikel + artikel,
        erledigt = z.erledigt - artikel,
        wartet = z.wartet - artikel,
    )

    /** Liste vom Pi übernehmen; noch nicht bestätigte Abhak-Wünsche bleiben weg (und stehen schon bei erledigt). */
    fun liste(
        z: EinkaufZustand, artikel: List<String>, bestaetigt: Collection<String> = emptyList(), erledigt: List<String>? = null,
    ): EinkaufZustand {
        val wartet = z.wartet - bestaetigt.toSet()
        val fertig = erledigt?.let { e -> wartet.filter { w -> e.none { gleich(it, w) } } + e } ?: z.erledigt
        return z.copy(artikel = artikel.filter { it !in wartet }, erledigt = fertig, wartet = wartet, laedt = false, geladen = true)
    }

    /** Unter „Erledigte“ zurück auf die Liste – sofort anzeigen, der Pi bestätigt mit der neuen Liste. */
    fun zuruecklegen(z: EinkaufZustand, artikel: String) = z.copy(
        artikel = if (z.artikel.any { gleich(it, artikel) }) z.artikel else z.artikel + artikel,
        erledigt = z.erledigt.filterNot { gleich(it, artikel) }, fehler = null,
    )

    /** ✕ unter „Erledigte“: sofort weg. */
    fun loeschen(z: EinkaufZustand, artikel: List<String>) = z.copy(
        erledigt = z.erledigt.filterNot { e -> artikel.any { gleich(it, e) } }, fehler = null,
    )

    /**
     * „Teilen → Wohnzimmer“: Text aus einer anderen App (Rezept, Nachricht) → Einträge.
     * Eine Zeile oder ein Komma-Stück je Eintrag; Aufzählungszeichen und Überschriften („Zutaten:“) fallen weg.
     */
    fun ausGeteiltemText(text: String): List<String> =
        text.split('\n', ',', ';')
            .map {
                it.trim()
                    .replace(Regex("^[^:\\d]{1,25}:\\s+(?=\\S)"), "")        // „Zutaten: 2 Zwiebeln“ → „2 Zwiebeln“
                    .replace(Regex("^([-–•*·▪◦]|\\d+[.)])\\s*"), "")
                    .replace(Regex("\\s+"), " ").trim()
            }
            .filter { it.isNotEmpty() && !it.endsWith(":") && it.length <= 60 && !it.startsWith("http") }
            .distinctBy { it.lowercase() }
            .take(30)

    // ------------------------------------------------------------ offline

    private fun gleich(a: String, b: String) = a.trim().equals(b.trim(), ignoreCase = true)

    /** Liste so anzeigen, wie sie nach dem Abgleich aussehen wird. */
    fun anwenden(liste: List<String>, ws: List<Aenderung>): List<String> {
        val ergebnis = liste.toMutableList()
        for (a in ws) {
            if (a.hinzu) { if (ergebnis.none { gleich(it, a.artikel) }) ergebnis += a.artikel.trim() }
            else ergebnis.removeAll { gleich(it, a.artikel) }
        }
        return ergebnis
    }

    /** Erledigte so anzeigen, wie sie nach dem Abgleich aussehen werden. */
    fun anwendenErledigt(erledigt: List<String>, ws: List<Aenderung>): List<String> {
        val ergebnis = erledigt.toMutableList()
        for (a in ws) {
            ergebnis.removeAll { gleich(it, a.artikel) }
            if (!a.hinzu && !a.loeschen) ergebnis.add(0, a.artikel.trim())
        }
        return ergebnis
    }

    /**
     * Was beim Abgleich geschickt wird: je Artikel zählt nur die letzte Änderung. Der Pi fügt erst hinzu und entfernt
     * dann – stünde ein Artikel in beiden Listen, wäre er danach weg, obwohl er zuletzt wieder draufkam.
     */
    fun zusammenfassen(ws: List<Aenderung>): Abgleichpaket {
        val letzte = LinkedHashMap<String, Aenderung>()
        for (a in ws) {
            val k = a.artikel.trim().lowercase()
            letzte.remove(k)
            letzte[k] = a.copy(artikel = a.artikel.trim())
        }
        val v = letzte.values
        return Abgleichpaket(
            hinzu = v.filter { it.hinzu }.map { it.artikel },
            weg = v.filter { !it.hinzu && !it.loeschen }.map { it.artikel },
            loeschen = v.filter { it.loeschen }.map { it.artikel },
        )
    }

    /** Offline abhaken, hinzufügen oder löschen: sofort anzeigen, für später merken. */
    fun offline(z: EinkaufZustand, aenderungen: List<Aenderung>): EinkaufZustand = z.copy(
        artikel = anwenden(z.artikel, aenderungen),
        erledigt = anwendenErledigt(z.erledigt, aenderungen),
        warteschlange = z.warteschlange + aenderungen, laedt = false, fehler = null,
    )

    fun ergebnis(z: EinkaufZustand, e: EinkaufErgebnis, angefragtWeg: List<String> = emptyList()): EinkaufZustand {
        val hinweis = when {
            e.standSchonDrauf.isNotEmpty() -> "Stand schon drauf: " + e.standSchonDrauf.joinToString(", ")
            e.nichtGefunden.isNotEmpty() -> "War schon weg: " + e.nichtGefunden.joinToString(", ")
            else -> null
        }
        return liste(z, e.artikel, angefragtWeg, e.erledigt).copy(hinweis = hinweis, fehler = null)
    }

    // ------------------------------------------------------------ Links (Punkt 15)

    /** Ein Link in einem Eintrag: [bereich] im Text, [adresse] zum Öffnen (www.… bekommt https:// davor). */
    data class Link(val bereich: IntRange, val adresse: String)

    private val LINK = Regex("""(?i)\b(?:https?://|www\.)[^\s<>"]+""")
    private const val SATZZEICHEN_AM_ENDE = ".,;:!?)]}'\""

    /** Alle Links in einem Eintrag – z. B. „Rezept https://chefkoch.de/… (Lasagne)“. */
    fun links(text: String): List<Link> = LINK.findAll(text).mapNotNull { m ->
        var ende = m.range.last
        // Satzzeichen hinter dem Link gehören nicht dazu – eine Klammer nur, wenn im Link keine aufgeht
        while (ende > m.range.first && text[ende] in SATZZEICHEN_AM_ENDE &&
            !(text[ende] == ')' && text.substring(m.range.first, ende).contains('('))) ende--
        val roh = text.substring(m.range.first, ende + 1)
        val adresse = if (roh.startsWith("www.", ignoreCase = true)) "https://$roh" else roh
        if (adresse.substringAfter("://").length < 4) null else Link(m.range.first..ende, adresse)
    }.toList()

    /** Erster Link eines Eintrags (für den Knopf im Widget); null, wenn keiner drinsteht. */
    fun ersterLink(text: String): String? = links(text).firstOrNull()?.adresse
}
