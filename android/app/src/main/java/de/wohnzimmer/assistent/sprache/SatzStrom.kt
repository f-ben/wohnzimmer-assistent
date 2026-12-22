package de.wohnzimmer.assistent.sprache

/**
 * Teilt gestreamten Antworttext in Sätze, sobald sie fertig sind – damit das Vorlesen beginnt, während die Antwort
 * noch entsteht (wie der SatzSplitter auf dem Pi). Ein Zeilenumbruch beendet immer einen Satz: Der Pi schickt ihn vor
 * einem Werkzeugaufruf, damit „Moment, ich schaue nach.“ vor der Suche zu hören ist. Nur der Anfang der Antwort darf
 * schon an einem Komma oder Gedankenstrich enden (ab [teilsatzMin] Zeichen), damit ein langer erster Satz nicht aufhält.
 */
class SatzStrom(private val ersterMin: Int = 6, private val min: Int = 12, private val teilsatzMin: Int = 25) {
    private val puffer = StringBuilder()
    private var erster = true

    /** Neuen Text anhängen; liefert die Sätze, die damit fertig geworden sind. */
    fun feed(text: String): List<String> {
        puffer.append(text)
        val aus = mutableListOf<String>()
        while (true) {
            val satzEnde = grenze()
            val ende = (if (erster) teilsatz(satzEnde ?: puffer.length) else null) ?: satzEnde ?: break
            val satz = sauber(puffer.substring(0, ende))
            puffer.delete(0, ende)
            if (satz.isNotEmpty()) {
                aus += satz
                erster = false
            }
        }
        return aus
    }

    /** Was am Ende der Antwort noch übrig ist (ohne Satzzeichen am Schluss). */
    fun rest(): String? {
        val r = sauber(puffer.toString())
        puffer.clear()
        return r.ifEmpty { null }
    }

    private fun teilsatz(bis: Int): Int? = TEILSATZ.findAll(puffer.substring(0, bis))
        .firstOrNull { sauber(puffer.substring(0, it.range.first)).length >= teilsatzMin }?.let { it.range.last + 1 }

    private fun grenze(): Int? {
        for (m in GRENZE.findAll(puffer)) {
            if ('\n' in m.value) return m.range.last + 1
            val zeichen = m.value.trimEnd()
            val kandidat = puffer.substring(0, m.range.first + zeichen.length).trim()
            if (kandidat.length < (if (erster) ersterMin else min)) continue
            if (zeichen.startsWith(".") && m.range.first > 0 && puffer[m.range.first - 1].isDigit()) continue  // „15. September“
            val letztes = kandidat.split(Regex("\\s+")).last().lowercase()
            if (letztes in ABKUERZUNGEN) continue
            return m.range.last + 1
        }
        return null
    }

    private fun sauber(s: String) = s.replace(Regex("[*_#`]"), "").replace(Regex("\\s+"), " ").trim()

    private companion object {
        val GRENZE = Regex("[.!?…]+[\"»«“”')]*\\s+|\\n+")
        // Komma, Semikolon, Doppelpunkt, Gedankenstrich – nicht „1,5“ oder „18:25“ (wie _KLAUSEL auf dem Pi)
        val TEILSATZ = Regex("[,;:]\\s+|\\s[–—-]\\s+")
        val ABKUERZUNGEN = setOf(
            "z.", "b.", "z.b.", "d.h.", "bzw.", "ca.", "usw.", "ggf.", "dr.", "nr.", "str.", "st.", "prof.", "inkl.",
            "evtl.", "vgl.", "u.a.", "etc.", "min.", "max.", "mio.", "mrd.",
        )
    }
}
