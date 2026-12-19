package de.wohnzimmer.assistent.daten

import com.sun.net.httpserver.HttpServer
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.test.StandardTestDispatcher
import kotlinx.coroutines.test.TestScope
import kotlinx.coroutines.test.advanceUntilIdle
import kotlinx.coroutines.test.runTest
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import java.net.InetSocketAddress
import java.util.Collections

/** Reiter „Musik“: Anzeige-Logik, Api gegen einen nachgebauten Pi und das Modell. */
class MusikTest {
    private lateinit var server: HttpServer
    private val anfragen: MutableList<String> = Collections.synchronizedList(mutableListOf())

    private val status = """{"eingerichtet": true, "zustand": "spielt", "name": "Planet Punk von Die Ärzte",
        "position": 1, "anzahl": 12, "lautstaerke": 40, "zeit_s": 65.2, "dauer_s": 185.0,
        "titel": {"pfad": "Die Ärzte/Planet Punk/02 Schunder-Song.mp3", "kuenstler": "Die Ärzte",
                  "album": "Planet Punk", "titel": "Schunder-Song", "nummer": 2, "cd": 0, "dauer": 185.0},
        "bibliothek": {"titel": 9, "listen": 1, "eingelesen_um": 1.8E9, "laeuft": false, "gelesen": 9, "fehler": "", "neu": 0}}"""

    @Before
    fun starten() {
        server = HttpServer.create(InetSocketAddress("127.0.0.1", 0), 0)
        server.createContext("/") { ex ->
            val koerper = ex.requestBody.readBytes().decodeToString()
            anfragen += "${ex.requestMethod} ${ex.requestURI.rawPath}${ex.requestURI.rawQuery?.let { "?$it" } ?: ""} $koerper".trim()
            val text = when (ex.requestURI.path) {
                "/api/app/musik" -> if (ex.requestMethod == "GET") status
                                    else status.replaceFirst("{", """{"text": "Nächster Titel: Super drei von Die Ärzte.", """)
                "/api/app/musik/suche" -> """{"kuenstler": [{"name": "Queen", "titel": 3}],
                    "alben": [{"name": "Greatest Hits", "kuenstler": "Queen", "titel": 1}],
                    "titel": [{"pfad": "Queen/Greatest Hits/01 Bohemian Rhapsody.mp3", "titel": "Bohemian Rhapsody"},
                              {"pfad": "Queen/x/02 ohne tag.ogg"}], "listen": []}"""
                else -> """{"fehler": "nicht gefunden"}"""
            }
            val raus = text.toByteArray()
            ex.responseHeaders.add("Content-Type", "application/json")
            ex.sendResponseHeaders(if (text.contains("nicht gefunden")) 404 else 200, raus.size.toLong())
            ex.responseBody.use { it.write(raus) }
        }
        server.start()
    }

    @After
    fun stoppen() = server.stop(0)

    private val api get() = Api("http://127.0.0.1:${server.address.port}", "schluessel")

    // ---------------------------------------------------------------- Logik

    @Test
    fun zeitUndUnterzeile() {
        assertEquals("3:05", MusikLogik.zeit(185.4))
        assertEquals("0:00", MusikLogik.zeit(null))
        assertEquals("1:02:05", MusikLogik.zeit(3725.0))
        val s = MusikStatus(zustand = "spielt", lautstaerke = 40, bibliothek = MusikBibliothek(titel = 9))
        assertEquals("spielt · 40 %", MusikLogik.unterzeile(MusikZustand(status = s), offline = false))
        assertEquals("nur im Heimnetz", MusikLogik.unterzeile(MusikZustand(status = s), offline = true))
        assertEquals("9 Titel in der Sammlung", MusikLogik.unterzeile(MusikZustand(status = s.copy(zustand = "aus")), false))
        assertEquals("nicht eingerichtet", MusikLogik.unterzeile(MusikZustand(status = MusikStatus(eingerichtet = false)), false))
        assertEquals("Titel 2 von 12 · Planet Punk", MusikLogik.warteschlange(MusikStatus(position = 1, anzahl = 12, name = "Planet Punk")))
    }

    @Test
    fun titelOhneTagZeigtDateinamen() {
        assertEquals("02 ohne tag", MusikTitel("Queen/x/02 ohne tag.ogg").anzeige)
    }

    @Test
    fun titelAusTrefferSpieltDieGanzeListeAbDort() {
        val t = listOf(MusikTitel("a.mp3"), MusikTitel("b.mp3"), MusikTitel("c.mp3"))
        val b = MusikLogik.titelBefehl(t, 1, " queen ")
        assertEquals(listOf("a.mp3", "b.mp3", "c.mp3"), b.pfade)
        assertEquals(1, b.start)
        assertEquals("Suche „queen“", b.name)
    }

    // ---------------------------------------------------------------- Api

    @Test
    fun statusLesen() = runTest {
        val s = api.musik()
        assertTrue(s.spielt && s.hatTitel)
        assertEquals("Schunder-Song", s.titel?.anzeige)
        assertEquals(185.0, s.dauerS!!, 0.01)
        assertEquals(9, s.bibliothek?.titel)
    }

    @Test
    fun befehlSchicktNurGesetzteFelder() = runTest {
        val s = api.musikBefehl(MusikBefehl(aktion = "naechstes"))
        assertEquals("Nächster Titel: Super drei von Die Ärzte.", s.text)
        assertEquals("""POST /api/app/musik {"aktion":"naechstes"}""", anfragen.last())
        api.musikBefehl(MusikBefehl(album = "Greatest Hits", kuenstler = "Queen"))
        assertEquals("""POST /api/app/musik {"album":"Greatest Hits","kuenstler":"Queen"}""", anfragen.last())
    }

    @Test
    fun sucheMitUmlautUndLeerzeichen() = runTest {
        val t = api.musikSuche("die ärzte")
        assertEquals("GET /api/app/musik/suche?q=die%20%C3%A4rzte", anfragen.last())
        assertEquals("Queen", t.kuenstler.single().name)
        assertFalse(t.leer)
    }

    // ---------------------------------------------------------------- Modell

    @OptIn(ExperimentalCoroutinesApi::class)
    @Test
    fun modellLaedtSteuertUndSucht() = runTest {
        val scope = TestScope(StandardTestDispatcher(testScheduler))
        val m = MusikModell({ api }, scope)
        m.laden()
        assertEquals("spielt", m.zustand.value.status?.zustand)
        m.aktion("naechstes")
        scope.bis { m.zustand.value.meldung != null }
        assertEquals("Nächster Titel: Super drei von Die Ärzte.", m.zustand.value.meldung)

        m.lautstaerkeZiehen(150)
        assertEquals(100, m.zustand.value.lautstaerkeZiehen)
        m.lautstaerkeLoslassen()
        scope.bis { m.zustand.value.lautstaerkeZiehen == null }
        assertTrue(anfragen.last().endsWith("""{"aktion":"lautstaerke","wert":100}"""))
        assertNull(m.zustand.value.lautstaerkeZiehen)

        // Tippen: erst nach der Pause eine einzige Anfrage
        val vorher = anfragen.size
        m.sucheAendern("q")
        m.sucheAendern("qu")
        m.sucheAendern("queen")
        scope.bis { m.zustand.value.treffer != null }
        assertEquals(1, anfragen.size - vorher)
        assertEquals("Queen", m.zustand.value.treffer?.kuenstler?.single()?.name)
        m.sucheAendern("")
        assertNull(m.zustand.value.treffer)
    }

    /** Die Api läuft auf Dispatchers.IO (echte Threads): virtuelle Zeit vorspulen und kurz echt warten. */
    @OptIn(ExperimentalCoroutinesApi::class)
    private fun TestScope.bis(bedingung: () -> Boolean) {
        repeat(300) {
            advanceUntilIdle()
            if (bedingung()) return
            Thread.sleep(10)
        }
        advanceUntilIdle()
    }

    @Test
    fun ohneVerbindungPassiertNichts() = runTest {
        val m = MusikModell({ null }, this)
        m.laden()
        m.aktion("pause")
        assertNull(m.zustand.value.status)
        assertTrue(anfragen.isEmpty())
    }
}
