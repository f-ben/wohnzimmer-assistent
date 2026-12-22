package de.wohnzimmer.assistent.daten

import kotlinx.serialization.Serializable

@Serializable
data class Nachricht(
    val id: Long,
    val vonMir: Boolean,
    val text: String,
    val laeuft: Boolean = false,
    val fehler: Boolean = false,
    /** Antwort abgebrochen (steht nicht im Gedächtnis des Pi). */
    val abgebrochen: Boolean = false,
    /** Bilder zur Antwort (Bildersuche), unter dem Text. */
    val bilder: List<Bild> = emptyList(),
    /** Videos zur Antwort (Karten unter dem Text). */
    val videos: List<Video> = emptyList(),
    /** Dateien, die ich mit der Frage geschickt habe (in meiner Blase). */
    val anhaenge: List<Anhang> = emptyList(),
)

/**
 * Zustand der Unterhaltung. [hoert]: Mikrofon offen; [zwischentext]: was bisher verstanden wurde
 * (oder „Erkenne …“ bei „Remote“); [hinweis]: kurze Meldung unter dem Verlauf.
 */
data class UnterhaltungZustand(
    val nachrichten: List<Nachricht> = emptyList(),
    val hoert: Boolean = false,
    val zwischentext: String = "",
    val hinweis: String? = null,
    val naechsteId: Long = 1,
    /** Was der Pi laut seiner letzten Antwort noch weiß: Runden (Frage + Antwort) und bis wann (Uhrzeit in ms). */
    val gedaechtnisRunden: Int = 0,
    val gedaechtnisBis: Long = 0,
) {
    val antwortLaeuft: Boolean get() = nachrichten.lastOrNull()?.laeuft == true
}

object UnterhaltungLogik {
    /**
     * Eingabefeld (mehrzeilig, wächst mit): Ein getippter Zeilenumbruch – die Eingabetaste – heißt „senden“, eingefügte
     * Umbrüche werden Leerzeichen. → (neuer Text, jetzt senden)
     */
    fun eingabe(alt: String, neu: String): Pair<String, Boolean> {
        val eingetippt = neu.length == alt.length + 1 && neu.count { it == '\n' } == alt.count { it == '\n' } + 1
        return if (eingetippt) neu.replace("\n", "") to true else neu.replace('\n', ' ') to false
    }

    fun frage(z: UnterhaltungZustand, text: String, anhaenge: List<Anhang> = emptyList()) = z.copy(
        nachrichten = z.nachrichten +
            Nachricht(z.naechsteId, vonMir = true, text = text, anhaenge = anhaenge) +
            Nachricht(z.naechsteId + 1, vonMir = false, text = "", laeuft = true),
        naechsteId = z.naechsteId + 2,
        hinweis = null,
        zwischentext = "",
    )

    private fun letzte(z: UnterhaltungZustand, aendern: (Nachricht) -> Nachricht): UnterhaltungZustand {
        val l = z.nachrichten.lastOrNull() ?: return z
        if (l.vonMir || !l.laeuft) return z      // nur die gerade laufende Antwort ändern
        return z.copy(nachrichten = z.nachrichten.dropLast(1) + aendern(l))
    }

    /**
     * Index des untersten Eintrags im Verlauf (Nachrichten, danach ggf. Offline-Karte und Hinweis), -1 wenn leer.
     * Dorthin rollt die Unterhaltung bei jeder Antwort.
     */
    fun letzterEintrag(nachrichten: Int, hinweis: Boolean, offline: Boolean): Int =
        nachrichten + (if (hinweis) 1 else 0) + (if (offline) 1 else 0) - 1

    /**
     * Ein Stück der Antwort anhängen. Leerzeichen und Zeilenumbrüche am Anfang fallen weg: Solange noch kein Zeichen
     * da ist, zeigt die Blase die Punkte – vorher machten führende Umbrüche sie leer, aber immer höher.
     */
    fun stueck(z: UnterhaltungZustand, text: String) = letzte(z) { it.copy(text = (it.text + text).trimStart()) }

    /** Bilder zur laufenden Antwort; dasselbe Bild nicht zweimal. */
    fun bilder(z: UnterhaltungZustand, bilder: List<Bild>) =
        letzte(z) { n -> n.copy(bilder = (n.bilder + bilder).distinctBy { it.bild }) }

    /** Videos zur laufenden Antwort; dasselbe Video nicht zweimal. */
    fun videos(z: UnterhaltungZustand, videos: List<Video>) =
        letzte(z) { n -> n.copy(videos = (n.videos + videos).distinctBy { it.url }) }

    /**
     * Der Pi schickt am Ende die ganze Antwort; sie gilt (die Stücke waren nur die Vorschau). Leer mit Bildern oder
     * Videos („Zeig mir ein Bild von …“): nur die Bilder bzw. Videos, kein „Erledigt.“.
     */
    fun fertig(z: UnterhaltungZustand, antwort: String) =
        letzte(z) {
            val text = antwort.trim().ifEmpty { it.text.trim() }
            it.copy(text = if (text.isEmpty() && it.bilder.isEmpty() && it.videos.isEmpty()) "Erledigt." else text, laeuft = false)
        }

    fun fehler(z: UnterhaltungZustand, meldung: String) =
        letzte(z) { it.copy(text = if (it.text.isBlank()) meldung else it.text.trim() + "\n\n" + meldung, laeuft = false, fehler = true) }

    /** Verbindung ohne „fertig“ zu Ende oder von mir abgebrochen. */
    fun abgebrochen(z: UnterhaltungZustand, grund: String) =
        letzte(z) {
            if (it.text.isBlank()) it.copy(text = grund, laeuft = false, fehler = true)
            else it.copy(text = it.text.trim() + " …", laeuft = false, abgebrochen = true)
        }

    /**
     * Über dem Sperrbildschirm nur zeigen, was seit dem Start als Assistent dazukam ([ab] = erste neue Nachricht) –
     * der alte Verlauf bleibt ohne Entsperren verborgen. null: noch nichts.
     */
    fun beiGesperrt(z: UnterhaltungZustand, ab: Long?): List<Nachricht> =
        if (ab == null) emptyList() else z.nachrichten.filter { it.id >= ab }

    /** So viele Nachrichten bleiben auf dem Handy gespeichert (50 Fragen mit Antworten). */
    const val MAX_GESPEICHERT = 100

    /** Nur die letzten [MAX_GESPEICHERT] Nachrichten behalten, immer ab einer Frage. */
    fun kuerzen(z: UnterhaltungZustand): UnterhaltungZustand {
        val zuviel = z.nachrichten.size - MAX_GESPEICHERT
        if (zuviel <= 0) return z
        return z.copy(nachrichten = z.nachrichten.drop((zuviel + 1) / 2 * 2))
    }

    /** Verlauf nach dem Start der App: Eine Antwort, die beim Beenden noch lief, gilt als abgebrochen. */
    fun wiederhergestellt(z: UnterhaltungZustand) =
        kuerzen(abgebrochen(z, "Die App wurde beendet – bitte noch einmal fragen."))

    /** Der Pi meldet mit der fertigen Antwort, wie viele Runden er noch kennt und wie lange (Sekunden). */
    fun gedaechtnis(z: UnterhaltungZustand, runden: Int, restSekunden: Int, jetzt: Long) =
        z.copy(gedaechtnisRunden = runden, gedaechtnisBis = jetzt + restSekunden * 1000L)

    /**
     * Index der ältesten Nachricht, die der Pi noch kennt – von dort bis zur neuesten läuft der Balken. null: der Pi
     * weiß nichts mehr (vergessen oder noch keine Antwort). Nur vollständige Runden zählen; Fehler und abgebrochene
     * Antworten hat der Pi nie gespeichert.
     */
    fun gedaechtnisAb(z: UnterhaltungZustand, jetzt: Long): Int? {
        if (z.gedaechtnisRunden <= 0 || jetzt >= z.gedaechtnisBis) return null
        var uebrig = z.gedaechtnisRunden
        var ab: Int? = null
        var i = z.nachrichten.size - 2
        while (i >= 0 && uebrig > 0) {
            val antwort = z.nachrichten[i + 1]
            if (z.nachrichten[i].vonMir && !antwort.vonMir && !antwort.laeuft && !antwort.fehler && !antwort.abgebrochen) {
                ab = i
                uebrig--
            }
            i -= 2
        }
        return ab
    }
}

/** Alle Dateinamen im Verlauf – was davon nicht dabei ist, darf aus dem Anhang-Ordner weg. */
fun UnterhaltungZustand.anhangDateien(): Set<String> = nachrichten.flatMap { n -> n.anhaenge.map { it.datei } }.toSet()
