package de.wohnzimmer.assistent.daten

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

/**
 * Ein Timer auf dem Handy (Punkt 10): Fragen aus der App stellen Timer nicht mehr auf dem Pi – sonst piepte die
 * Box im Wohnzimmer –, sondern hier. Die KI auf dem Pi entscheidet (stellen, löschen über Name oder Dauer), die App
 * schickt dafür ihre laufenden Timer mit jeder Frage und führt aus, was zurückkommt (Ereignis „timer“).
 * [ende] in System-Millisekunden, [klingelnS]: so lange piept er nach dem Ablauf (Webinterface: timer.klingeldauer_s).
 */
@Serializable
data class HandyTimer(
    val id: String,
    val name: String,
    val dauerS: Int,
    val ende: Long,
    val nachricht: String = "",
    val klingelnS: Int = 600,
)

@Serializable
data class HandyTimerListe(val timer: List<HandyTimer> = emptyList())

/** So sieht der Pi die Timer des Handys (Feld „handy_timer“ der Frage). */
@Serializable
data class TimerAnPi(
    val id: String,
    val name: String,
    @SerialName("dauer_s") val dauerS: Int,
    @SerialName("rest_s") val restS: Int,
)

/** „stellen“ aus dem Ereignis „timer“. */
@Serializable
data class TimerNeu(
    val id: String,
    val name: String = "Timer",
    @SerialName("dauer_s") val dauerS: Int,
    val nachricht: String = "",
    @SerialName("klingeln_s") val klingelnS: Int = 600,
)

object TimerLogik {
    /** Höchstens eine Woche – wie auf dem Pi. */
    const val MAX_DAUER_S = 7 * 24 * 3600

    /** Nur laufende Timer, Restzeit aufgerundet (ein Timer mit 0,4 s Rest läuft noch). */
    fun fuerPi(liste: List<HandyTimer>, jetzt: Long): List<TimerAnPi> =
        aktive(liste, jetzt).map { TimerAnPi(it.id, it.name, it.dauerS, ((it.ende - jetzt + 999) / 1000).toInt()) }

    fun aktive(liste: List<HandyTimer>, jetzt: Long): List<HandyTimer> = liste.filter { it.ende > jetzt }.sortedBy { it.ende }

    /** Neuen Timer übernehmen (gleiche id ersetzt); null bei unsinniger Dauer. */
    fun stellen(liste: List<HandyTimer>, neu: TimerNeu, jetzt: Long): HandyTimer? {
        if (neu.id.isBlank() || neu.dauerS !in 1..MAX_DAUER_S) return null
        return HandyTimer(
            id = neu.id, name = neu.name.ifBlank { "Timer" }, dauerS = neu.dauerS, ende = jetzt + neu.dauerS * 1000L,
            nachricht = neu.nachricht, klingelnS = neu.klingelnS.coerceIn(5, 3600),
        )
    }

    /** Ereignis anwenden → neue Liste, dazu, was neu ist und was weg ist (für Wecker und Benachrichtigungen). */
    data class Ergebnis(val liste: List<HandyTimer>, val neu: HandyTimer?, val weg: List<HandyTimer>)

    fun anwenden(liste: List<HandyTimer>, e: FrageEreignis.Timer, jetzt: Long): Ergebnis {
        val weg = liste.filter { it.id in e.loeschen }
        var rest = liste.filter { it.id !in e.loeschen && it.ende > jetzt }
        val neu = e.stellen?.let { stellen(rest, it, jetzt) }
        if (neu != null) rest = rest.filter { it.id != neu.id } + neu
        return Ergebnis(rest.sortedBy { it.ende }, neu, weg)
    }

    /** Text der laufenden Benachrichtigung: „Timer · 10 Minuten“. */
    fun dauerText(s: Int): String {
        val h = s / 3600
        val m = (s % 3600) / 60
        val sek = s % 60
        return listOfNotNull(
            h.takeIf { it > 0 }?.let { if (it == 1) "1 Stunde" else "$it Stunden" },
            m.takeIf { it > 0 }?.let { if (it == 1) "1 Minute" else "$it Minuten" },
            sek.takeIf { it > 0 && h == 0 }?.let { if (it == 1) "1 Sekunde" else "$it Sekunden" },
        ).joinToString(" und ").ifEmpty { "0 Sekunden" }
    }
}
