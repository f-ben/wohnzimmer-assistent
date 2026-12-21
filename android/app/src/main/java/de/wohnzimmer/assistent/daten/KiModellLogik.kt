package de.wohnzimmer.assistent.daten

/**
 * KI-Modell in den Einstellungen: nur das Modell des eingestellten Anbieters ist wählbar (Anbieter und Server stellt
 * das Webinterface um). [modell] ist die Auswahl in der App, [aktiv] das, was der Pi gerade benutzt (null = noch nicht geladen).
 */
data class KiModellZustand(
    val laedt: Boolean = false,
    val speichert: Boolean = false,
    val aktiv: KiAktiv? = null,
    val modell: String = "",
    val liste: List<KiModell> = emptyList(),
    /** Vom Pi, z. B. „Modellliste nicht abrufbar“ – dann ist [liste] eine Ersatzliste. */
    val hinweis: String = "",
    val meldung: String? = null,
    val fehler: Boolean = false,
) {
    /** „Übernehmen“ lohnt sich nur, wenn die Auswahl vom Laufenden abweicht. */
    val geaendert: Boolean
        get() = aktiv != null && modell.isNotBlank() && modell != aktiv.modell

    /** Anzeigename des gewählten Modells (Titel aus der Liste, sonst die Kennung). */
    val modellTitel: String get() = liste.firstOrNull { it.id == modell }?.anzeige ?: modell

    /** Neue Liste vom Pi übernehmen; Meldungen vom letzten Übernehmen bleiben stehen. */
    fun mit(a: KiAuswahl): KiModellZustand =
        copy(laedt = false, aktiv = a.aktiv, modell = a.modell, liste = a.liste, hinweis = a.hinweis)

    /** Nach dem Übernehmen: der Pi läuft jetzt (nach seinem Neustart) mit der Auswahl. */
    fun uebernommen(hinweis: String): KiModellZustand =
        copy(speichert = false, aktiv = (aktiv ?: KiAktiv()).copy(modell = modell),
            meldung = hinweis.ifBlank { "Übernommen – der Assistent startet neu." }, fehler = false)

    companion object {
        /** Anbieter wie im Webinterface: Kennung des Pi → Anzeige. */
        private val ANBIETER = mapOf(
            "lokal" to "Eigener Server",
            "claude" to "Claude (Anthropic)",
            "openai" to "OpenAI",
        )

        fun anbieterTitel(gehirn: String): String = ANBIETER[gehirn] ?: gehirn

        /** Ein Pi mit älterem Paket kennt die Modellwahl noch nicht (404 „nicht gefunden“). */
        const val ALTES_PAKET = "Der Pi kennt die Modellwahl noch nicht – bitte das neue Paket einspielen (Webinterface → System → Update)."

        fun fehlertext(e: ApiFehler, sonst: String): String =
            if (e is ApiFehler.Server && e.status == 404) ALTES_PAKET else sonst
    }
}
