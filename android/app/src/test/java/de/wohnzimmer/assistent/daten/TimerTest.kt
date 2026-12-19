package de.wohnzimmer.assistent.daten

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

/** Timer auf dem Handy (Punkt 10): was an den Pi geht und wie Antworten des Pi angewendet werden. */
class TimerTest {
    private val jetzt = 1_000_000L

    private fun t(id: String, dauer: Int, restMs: Long) = HandyTimer(id, "Timer $id", dauer, jetzt + restMs)

    @Test
    fun anDenPiNurLaufendeMitAufgerundeterRestzeit() {
        val liste = listOf(t("b", 1200, 1_195_000), t("a", 600, 300_400), t("alt", 60, -5))
        assertEquals(
            listOf(TimerAnPi("a", "Timer a", 600, 301), TimerAnPi("b", "Timer b", 1200, 1195)),
            TimerLogik.fuerPi(liste, jetzt),
        )
    }

    @Test
    fun beispielAusDerTodoListe() {
        // 10 Minuten stellen, 5 Minuten später 20 Minuten, dann den 10-Minuten-Timer löschen (der Pi wählt per id)
        var liste = TimerLogik.anwenden(emptyList(), FrageEreignis.Timer(TimerNeu("zehn", "Timer", 600, klingelnS = 600)), jetzt).liste
        val spaeter = jetzt + 300_000
        val r1 = TimerLogik.anwenden(liste, FrageEreignis.Timer(TimerNeu("zwanzig", "Timer 20 Minuten", 1200)), spaeter)
        liste = r1.liste
        assertEquals(listOf("zehn", "zwanzig"), liste.map { it.id })
        assertEquals(spaeter + 1_200_000, r1.neu!!.ende)
        val r2 = TimerLogik.anwenden(liste, FrageEreignis.Timer(loeschen = listOf("zehn")), spaeter + 1000)
        assertEquals(listOf("zwanzig"), r2.liste.map { it.id })
        assertEquals(listOf("zehn"), r2.weg.map { it.id })
        assertNull(r2.neu)
    }

    @Test
    fun unsinnigeDauerWirdNichtGestellt() {
        assertNull(TimerLogik.stellen(emptyList(), TimerNeu("x", dauerS = 0), jetzt))
        assertNull(TimerLogik.stellen(emptyList(), TimerNeu("", dauerS = 60), jetzt))
        assertEquals(5, TimerLogik.stellen(emptyList(), TimerNeu("x", dauerS = 60, klingelnS = 1), jetzt)!!.klingelnS)
    }

    @Test
    fun dauerText() {
        assertEquals("10 Minuten", TimerLogik.dauerText(600))
        assertEquals("1 Stunde und 30 Minuten", TimerLogik.dauerText(5400))
        assertEquals("1 Minute und 5 Sekunden", TimerLogik.dauerText(65))
    }

    @Test
    fun ereignisTimerLesen() {
        val l = SseLeser()
        listOf("event: timer", """data: {"stellen": {"id": "a1", "name": "Tee", "dauer_s": 180, "nachricht": "", "klingeln_s": 600}}""")
            .forEach { assertNull(l.zeile(it)) }
        assertEquals(FrageEreignis.Timer(TimerNeu("a1", "Tee", 180, "", 600)), l.zeile(""))
        listOf("event: timer", """data: {"loeschen": ["a1", "b2"]}""").forEach { l.zeile(it) }
        assertEquals(FrageEreignis.Timer(loeschen = listOf("a1", "b2")), l.zeile(""))
        listOf("event: timer", """data: {"loeschen": []}""").forEach { l.zeile(it) }
        assertNull("leeres Ereignis ignorieren", l.zeile(""))
        listOf("event: timer", "data: kaputt").forEach { l.zeile(it) }
        assertNull(l.zeile(""))
    }
}
