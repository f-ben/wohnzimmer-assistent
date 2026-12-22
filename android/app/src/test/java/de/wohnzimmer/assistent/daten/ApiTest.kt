package de.wohnzimmer.assistent.daten

import com.sun.net.httpserver.HttpServer
import de.wohnzimmer.assistent.sprache.NachbauAusgabe
import de.wohnzimmer.assistent.sprache.RemoteVorleser
import de.wohnzimmer.assistent.sprache.Wav
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.toList
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withTimeout
import java.io.IOException
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Before
import org.junit.Test
import java.net.InetSocketAddress

/** Gegen einen kleinen Server, der wie das Webinterface antwortet (Pfade und JSON aus docs/WEBINTERFACE.md). */
class ApiTest {
    private lateinit var server: HttpServer
    private val anfragen = mutableListOf<Triple<String, Map<String, String?>, String>>()
    private val antworten = mutableMapOf<String, Pair<Int, String>>()
    private val roheKoerper = mutableListOf<ByteArray>()
    private val adresse get() = "http://127.0.0.1:${server.address.port}"

    // Für /api/app/fragen: wie das Webinterface Stücke einzeln schicken (ohne Länge), mit Pause in der Mitte
    private val streamWeiter = CountDownLatch(1)
    private val streamAbgebrochen = CountDownLatch(1)

    @Volatile
    private var endlos = false

    private fun sse(art: String, json: String) = "event: $art\ndata: $json\n\n".toByteArray()

    @Before
    fun starten() {
        server = HttpServer.create(InetSocketAddress("127.0.0.1", 0), 0)
        server.executor = java.util.concurrent.Executors.newCachedThreadPool()   // mehrere Anfragen gleichzeitig
        server.createContext("/api/app/fragen") { ex ->
            anfragen += Triple("POST /api/app/fragen", mapOf("auth" to ex.requestHeaders.getFirst("Authorization")),
                ex.requestBody.readBytes().decodeToString())
            ex.responseHeaders.add("Content-Type", "text/event-stream; charset=utf-8")
            ex.sendResponseHeaders(200, 0)
            try {
                ex.responseBody.use { aus ->
                    aus.write(sse("text", """{"text": "Moment, "}""")); aus.flush()
                    streamWeiter.await(5, TimeUnit.SECONDS)
                    if (endlos) {
                        repeat(200) { aus.write(sse("text", """{"text": "bla "}""")); aus.flush(); Thread.sleep(20) }
                    }
                    aus.write(sse("text", """{"text": "halb elf."}""")); aus.flush()
                    aus.write(sse("fertig", """{"antwort": "Moment, halb elf."}""")); aus.flush()
                }
            } catch (e: IOException) {
                streamAbgebrochen.countDown()
            }
        }
        server.createContext("/") { ex ->
            val roh = ex.requestBody.readBytes()
            roheKoerper += roh
            val koerper = roh.decodeToString()
            anfragen += Triple(
                "${ex.requestMethod} ${ex.requestURI.path}" + (ex.requestURI.rawQuery?.let { "?$it" } ?: ""),
                mapOf("auth" to ex.requestHeaders.getFirst("Authorization"), "schutz" to ex.requestHeaders.getFirst("X-Assistent")),
                koerper,
            )
            val (code, text) = antworten[ex.requestURI.path] ?: (404 to """{"fehler": "nicht gefunden"}""")
            val raus = text.toByteArray()
            ex.responseHeaders.add("Content-Type", "application/json; charset=utf-8")
            ex.sendResponseHeaders(code, raus.size.toLong())
            ex.responseBody.use { it.write(raus) }
        }
        server.start()
    }

    @After
    fun stoppen() = runCatching { server.stop(0) }.let { }

    @Test
    fun koppelnSchicktCodeUndNameOhneSchluessel() = runBlocking {
        antworten["/api/app/koppeln"] = 200 to """{"token": "abc", "name": "Alexa"}"""
        val a = Api(adresse).koppeln("483920", "Pixel 8")
        assertEquals(KoppelAntwort("abc", "Alexa"), a)
        val (was, kopf, koerper) = anfragen.single()
        assertEquals("POST /api/app/koppeln", was)
        assertEquals(null, kopf["auth"])
        assertEquals("1", kopf["schutz"])
        assertEquals("""{"code":"483920","name":"Pixel 8"}""", koerper)
    }

    @Test
    fun falscherCodeIstServerfehlerMitMeldung() = runBlocking {
        antworten["/api/app/koppeln"] = 401 to """{"fehler": "Code falsch oder abgelaufen – im Webinterface neu erzeugen"}"""
        try {
            Api(adresse).koppeln("000000", "x")
            fail()
        } catch (e: ApiFehler.Server) {
            assertEquals(401, e.status)
            assertTrue(e.message!!.startsWith("Code falsch"))
        }
    }

    @Test
    fun logAbrufenMitSuche() = runBlocking {
        // Punkt 22: „Log anzeigen“ in den Einstellungen nutzt GET /api/app/logs
        antworten["/api/app/logs"] = 200 to """{"text": "12:00 INFO Du: Hallo\n12:01 WARNING Groq langsam"}"""
        val text = Api(adresse, "k").logs(500, "groq langsam")
        assertEquals("12:00 INFO Du: Hallo\n12:01 WARNING Groq langsam", text)
        assertEquals("GET /api/app/logs?zeilen=500&suche=groq+langsam", anfragen.single().first)
        assertEquals("Bearer k", anfragen.single().second["auth"])
        Api(adresse, "k").logs(99_999)
        assertEquals("GET /api/app/logs?zeilen=5000", anfragen.last().first)
    }

    @Test
    fun einkaufMitSchluessel() = runBlocking {
        antworten["/api/app/einkauf"] = 200 to """{"artikel": ["Milch", "Eier"]}"""
        assertEquals(listOf("Milch", "Eier"), Api(adresse, "geheim").einkauf())
        assertEquals("Bearer geheim", anfragen.single().second["auth"])
    }

    @Test
    fun einkaufAendern() = runBlocking {
        antworten["/api/app/einkauf"] = 200 to
            """{"hinzugefuegt": ["Brot"], "stand_schon_drauf": [], "entfernt": ["Milch"], "nicht_gefunden": [],
               "artikel": ["Eier", "Brot"], "neu_vom_pi": 1}"""
        val e = Api(adresse, "geheim").einkaufAendern(hinzufuegen = listOf("Brot"), entfernen = listOf("Milch"))
        assertEquals(listOf("Eier", "Brot"), e.artikel)
        assertEquals(listOf("Milch"), e.entfernt)
        assertEquals("""{"hinzufuegen":["Brot"],"entfernen":["Milch"]}""", anfragen.single().third)
    }

    @Test
    fun frageSchicktHandyTimerNurWennGesetzt() = runBlocking {
        // Punkt 10: mit den Timern des Handys stellt der Pi Timer hier; ohne (Antwort im Wohnzimmer) wie bisher
        streamWeiter.countDown()
        Api(adresse, "k").fragen("Timer 10 Minuten", false, handyTimer = listOf(TimerAnPi("a1", "Tee", 180, 90))).toList()
        assertTrue(anfragen.last().third.contains(""""handy_timer":[{"id":"a1","name":"Tee","dauer_s":180,"rest_s":90}]"""))
        Api(adresse, "k").fragen("Hallo", true).toList()
        assertTrue(!anfragen.last().third.contains("handy_timer"))
    }

    @Test
    fun frageSchicktAnhaengeAlsBase64NurWennVorhanden() = runBlocking {
        streamWeiter.countDown()
        Api(adresse, "k").fragen("Was ist das?", false, anhaenge = listOf(AnhangDaten("p.jpg", "image/jpeg", "QUJD"))).toList()
        assertTrue(anfragen.last().third.contains(""""anhaenge":[{"name":"p.jpg","typ":"image/jpeg","daten":"QUJD"}]"""))
        Api(adresse, "k").fragen("Hallo", false, anhaenge = emptyList()).toList()
        assertTrue(!anfragen.last().third.contains("anhaenge"))
        Api(adresse, "k").fragen("Hallo", false).toList()
        assertTrue(!anfragen.last().third.contains("anhaenge"))
    }

    @Test
    fun kachelAusDemWidgetAusfuehren() = runBlocking {
        streamWeiter.countDown()
        val e = KachelAusfuehrung.ausfuehren(Api(adresse, "k"), Befehl("Uhrzeit", "Wie spät ist es?"), laut = false)
        assertEquals(KachelAusfuehrung.Ergebnis("Moment, halb elf.", false), e)
        assertTrue("als Kachel markiert – keine Rückfragen", anfragen.last().third.contains(""""kachel":true"""))
        antworten["/api/app/schalten"] = 200 to """{"entity": "light.couch", "zustand": "on", "helligkeit": 60}"""
        val g = KachelAusfuehrung.ausfuehren(Api(adresse, "k"), Befehl("Couch", entity = "light.couch"), laut = false)
        assertEquals("an · 60 %", g.text)
        assertEquals(GeraetZustand("on", 60, "light.couch"), g.geraet)
    }

    @Test
    fun einkaufMitErledigtenUndLoeschen() = runBlocking {
        antworten["/api/app/einkauf"] = 200 to """{"artikel": ["Eier"], "erledigt": ["Milch", "Tee"]}"""
        assertEquals(EinkaufListe(listOf("Eier"), listOf("Milch", "Tee")), Api(adresse, "k").einkaufGanz())
        antworten["/api/app/einkauf"] = 200 to """{"artikel": ["Eier"], "erledigt": ["Tee"], "geloescht": ["Milch"], "nicht_gefunden": []}"""
        val e = Api(adresse, "k").einkaufAendern(loeschen = listOf("Milch"))
        assertEquals(listOf("Milch"), e.geloescht)
        assertEquals(listOf("Tee"), e.erledigt)
        assertTrue(anfragen.last().third!!.contains(""""loeschen":["Milch"]"""))
    }

    @Test
    fun statusMitUndOhneAssistent() = runBlocking {
        antworten["/api/app/status"] = 200 to
            """{"name": "Alexa", "assistent": {"zustand": "bereit", "spricht": false, "letzte_frage": "Wie spät?",
               "letzte_antwort": "Halb elf.", "letzte_zeit": 1.5}}"""
        val s = Api(adresse, "k").status()
        assertEquals("Alexa", s.name)
        assertEquals("Halb elf.", s.assistent!!.letzteAntwort)
        antworten["/api/app/status"] = 200 to """{"name": "Alexa", "assistent": null}"""
        assertEquals(null, Api(adresse, "k").status().assistent)
    }

    @Test
    fun statusFuerDieStatuskarteUndBefehle() = runBlocking {
        antworten["/api/app/status"] = 200 to
            """{"name": "Alexa", "assistent": {"zustand": "bereit", "spricht": false, "lautstaerke": 35,
               "ausgabe": "Soundcore Boom 2", "strom_kw": 0.1, "timer": [{"name": "Nudeln", "rest_s": 707, "aktion": false}]}}"""
        val a = Api(adresse, "k").status().assistent!!
        assertEquals(35, a.lautstaerke)
        assertEquals("Soundcore Boom 2", a.ausgabe)
        assertEquals(0.1, a.stromKw!!, 0.0001)
        assertEquals(listOf(TimerInfo("Nudeln", 707, false)), a.timer)
        Api(adresse, "k").status()
        assertEquals("GET /api/app/status", anfragen.last().first)          // die App schickt keinen Sensor mehr
        antworten["/api/app/befehle"] = 200 to
            """{"befehle": [{"titel": "Wetter morgen", "satz": "Wie wird das Wetter morgen?", "symbol": "wetter"}]}"""
        assertEquals(listOf(Befehl("Wetter morgen", "Wie wird das Wetter morgen?", "wetter")), Api(adresse, "k").befehle())
    }

    @Test
    fun widerrufenerSchluessel() = runBlocking {
        antworten["/api/app/einkauf"] = 401 to """{"fehler": "nicht gekoppelt"}"""
        try {
            Api(adresse, "alt").einkauf()
            fail()
        } catch (e: ApiFehler.NichtGekoppelt) {
        }
    }

    @Test
    fun assistentAusLiefertMeldungDesPi() = runBlocking {
        antworten["/api/app/einkauf"] = 503 to """{"fehler": "Assistent nicht erreichbar (URLError)"}"""
        try {
            Api(adresse, "k").einkauf()
            fail()
        } catch (e: ApiFehler.Server) {
            assertEquals(503, e.status)
            assertEquals("Assistent nicht erreichbar (URLError)", e.message)
        }
    }

    @Test
    fun fragenKommtStueckFuerStueck() = runBlocking {
        val api = Api(adresse, "k")
        // Das erste Stück ist da, obwohl der Server den Rest noch zurückhält
        val erstes = withTimeout(3000) { api.fragen("Wie spät ist es?", laut = true).first() }
        assertEquals(FrageEreignis.Stueck("Moment, "), erstes)
        streamWeiter.countDown()
        val alle = withTimeout(5000) { api.fragen("Wie spät ist es?", laut = true).toList() }
        assertEquals(
            listOf(FrageEreignis.Stueck("Moment, "), FrageEreignis.Stueck("halb elf."), FrageEreignis.Fertig("Moment, halb elf.")),
            alle,
        )
        assertEquals("""{"text":"Wie spät ist es?","laut":true}""", anfragen.last().third)
        assertEquals("Bearer k", anfragen.last().second["auth"])
    }

    @Test
    fun abbrechenTrenntDieVerbindung() = runBlocking {
        endlos = true
        // first() bricht den Fluss nach dem ersten Stück ab → die Verbindung wird getrennt
        Api(adresse, "k").fragen("Erzähl was", laut = false).first()
        streamWeiter.countDown()
        assertTrue("Der Server hätte das Auflegen bemerken müssen", streamAbgebrochen.await(5, TimeUnit.SECONDS))
    }

    @Test
    fun fragenMitFehlerstatus() = runBlocking {
        server.removeContext("/api/app/fragen")
        antworten["/api/app/fragen"] = 503 to """{"fehler": "Assistent nicht erreichbar (URLError)"}"""
        try {
            Api(adresse, "k").fragen("Hallo", false).toList()
            fail()
        } catch (e: ApiFehler.Server) {
            assertEquals("Assistent nicht erreichbar (URLError)", e.message)
        }
        antworten["/api/app/fragen"] = 401 to """{"fehler": "nicht gekoppelt"}"""
        try {
            Api(adresse, "k").fragen("Hallo", false).toList()
            fail()
        } catch (e: ApiFehler.NichtGekoppelt) {
        }
    }

    @Test
    fun hoerenSchicktWav() = runBlocking {
        antworten["/api/app/hoeren"] = 200 to """{"text": "Milch und Eier"}"""
        val wav = Wav.bauen(ShortArray(1600))
        assertEquals("Milch und Eier", Api(adresse, "k").hoeren(wav))
        assertTrue(roheKoerper.last().contentEquals(wav))
    }

    @Test
    fun kachelSchaltenGeraeteSprechen() = runBlocking {
        antworten["/api/app/schalten"] = 200 to """{"entity": "light.wohnzimmer", "zustand": "off", "helligkeit": null}"""
        assertEquals(GeraetZustand("off", null, "light.wohnzimmer"), Api(adresse, "k").schalten("light.wohnzimmer"))
        assertEquals("""{"entity":"light.wohnzimmer"}""", anfragen.last().third)
        antworten["/api/app/geraete"] = 200 to """{"geraete": [{"entity": "light.flur", "name": "Flur", "bereich": "Diele"}]}"""
        assertEquals(listOf(HaGeraet("light.flur", "Flur", "Diele")), Api(adresse, "k").geraete())
        // Pi mit älterem Paket: kennt „strom“ nicht und schickt den ganzen Satz als WAV
        antworten["/api/app/sprechen"] = 200 to Wav.bauen(shortArrayOf(1, 2, 3), 8_224).decodeToString()   // Rate ohne Bytes über 127
        val ton = Api(adresse, "k").sprechen("Hallo").toList().single()
        assertEquals(8_224 to 6, ton.rate to ton.pcm.size)
        assertEquals("""{"text":"Hallo","strom":true}""", anfragen.last().third)
        antworten["/api/app/status"] = 200 to """{"name": "Alexa", "assistent": {"zustand": "bereit",
            "geraete": {"light.wohnzimmer": {"zustand": "on", "helligkeit": 60}}}}"""
        val st = Api(adresse, "k").status(listOf("light.wohnzimmer", "light.flur"))
        assertEquals(GeraetZustand("on", 60), st.assistent!!.geraete["light.wohnzimmer"])
        assertEquals("GET /api/app/status?geraete=light.wohnzimmer,light.flur", anfragen.last().first)
    }

    @Test
    fun kiModellLesenUndSetzen() = runBlocking {
        antworten["/api/app/sprachmodell"] = 200 to """{"aktiv": {"gehirn": "lokal", "modell": "Qwen", "url": "http://basalt/v1"},
            "gehirn": "claude", "url": "http://basalt/v1", "modell": "claude-x", "unbekannt": 1,
            "liste": [{"id": "claude-x", "titel": "Claude X"}, {"id": "claude-y"}], "hinweis": ""}"""
        val a = Api(adresse, "k").kiModelle()
        assertEquals("GET /api/app/sprachmodell", anfragen.last().first)
        assertEquals(KiAktiv("lokal", "Qwen", "http://basalt/v1"), a.aktiv)
        assertEquals(listOf("Claude X", "claude-y"), a.liste.map { it.anzeige })

        antworten["/api/app/sprachmodell"] = 200 to """{"ok": true, "hinweis": "claude-x übernommen"}"""
        assertEquals("claude-x übernommen", Api(adresse, "k").kiModellSetzen("claude-x"))
        assertEquals("POST /api/app/sprachmodell", anfragen.last().first)
        assertEquals("""{"modell":"claude-x"}""", anfragen.last().third)   // nur das Modell, kein Anbieter/Server

        antworten["/api/app/sprachmodell"] = 400 to """{"fehler": "Für Claude fehlt der ANTHROPIC_API_KEY"}"""
        try {
            Api(adresse, "k").kiModellSetzen("claude-x")
            fail()
        } catch (e: ApiFehler.Server) {
            assertEquals("Für Claude fehlt der ANTHROPIC_API_KEY", e.message)
        }
    }

    @Test
    fun vergessen() = runBlocking {
        antworten["/api/app/vergessen"] = 200 to """{"ok": true}"""
        Api(adresse, "k").vergessen()
        assertEquals("POST /api/app/vergessen", anfragen.single().first)
    }

    @Test
    fun piNichtErreichbar() = runBlocking {
        val port = server.address.port
        server.stop(0)
        try {
            Api("http://127.0.0.1:$port", "k").einkauf()
            fail()
        } catch (e: ApiFehler.NichtErreichbar) {
            assertTrue(e.message!!.contains("nicht erreichbar"))
        }
    }

    /** Antwortet wie der Pi mit Ton in Stücken; [tun] schreibt sie. */
    private fun tonServer(anfragen: Int = 1, tun: (Int, java.io.OutputStream) -> Unit): Pair<Api, () -> Unit> {
        val s = java.net.ServerSocket(0, 5, java.net.InetAddress.getByName("127.0.0.1"))
        val faden = kotlin.concurrent.thread {
            repeat(anfragen) { nr ->
                s.accept().use { c ->
                    c.getInputStream().read(ByteArray(4096))
                    val aus = c.getOutputStream()
                    aus.write("HTTP/1.1 200 OK\r\nX-Sample-Rate: 24000\r\nTransfer-Encoding: chunked\r\n\r\n".toByteArray())
                    tun(nr, aus)
                    aus.flush()
                }
            }
        }
        return Api("http://127.0.0.1:${s.localPort}", "k") to { faden.join(3_000); s.close() }
    }

    @Test
    fun tonKommtAnBevorDerSatzFertigIst() = runBlocking {
        // Regression 22.12.2026: Die App wartete auf das ganze WAV, bei langen Sätzen gut 3 s
        val weiter = CountDownLatch(1)
        val (api, ende) = tonServer { _, aus ->
            aus.write("3\r\nabc\r\n".toByteArray()); aus.flush()
            weiter.await(5, TimeUnit.SECONDS)
            aus.write("3\r\ndef\r\n0\r\n\r\n".toByteArray())
        }
        val stuecke = mutableListOf<String>()
        withTimeout(4_000) {
            api.sprechen("Hallo").collect {
                assertEquals(24_000, it.rate)
                stuecke += it.pcm.decodeToString()
                weiter.countDown()      // erst wenn der Anfang da ist, rechnet der „Pi“ weiter
            }
        }
        assertEquals(listOf("ab", "cdef"), stuecke)       // halbe Abtastwerte warten auf das nächste Stück
        ende()
    }

    @Test
    fun abgerissenerSatzWirdNochEinmalGeholtOhneDoppelung() = runBlocking {
        // Regression: Riss der Ton mittendrin ab (Mobilfunk → WLAN beim Aufwachen), sprach den Rest die Handy-Stimme
        val (api, ende) = tonServer(2) { nr, aus ->
            aus.write((if (nr == 0) "4\r\nabcd\r\n" else "8\r\nabcdefgh\r\n0\r\n\r\n").toByteArray())
        }
        val aus = NachbauAusgabe()
        val mitHandyStimme = mutableListOf<String>()
        val v = RemoteVorleser({ _, _ -> }) { aus }
        v.beginnen(this, api::sprechen, { it is ApiFehler.NichtErreichbar && it.kurzerAussetzer }) { mitHandyStimme += it }
        v.anhaengen("Hallo")
        v.ende()
        withTimeout(4_000) { v.spricht.first { !it } }
        assertEquals("abcdefgh|", aus.gespielt)
        assertEquals(emptyList<String>(), mitHandyStimme)
        assertEquals("nach langem Warten nicht noch einmal", false, ApiFehler.NichtErreichbar("SocketTimeoutException").kurzerAussetzer)
        ende()
    }

    @Test
    fun fehlerWeissObDieAnfrageRausging() = runBlocking {
        // Annehmen und sofort auflegen, nachdem die Anfrage da ist: gesendet. Kein Server: nicht gesendet.
        val auflegen = java.net.ServerSocket(0, 5, java.net.InetAddress.getByName("127.0.0.1"))
        val faden = kotlin.concurrent.thread {
            runCatching { while (true) auflegen.accept().use { it.getInputStream().read(ByteArray(4096)) } }
        }
        val besetzt = "http://127.0.0.1:${auflegen.localPort}"
        suspend fun gesendet(a: String, tun: suspend (Api) -> Unit): Boolean = try {
            tun(Api(a, "k"))
            error("hätte scheitern müssen")
        } catch (e: ApiFehler.NichtErreichbar) {
            e.gesendet
        }
        val arten = listOf<suspend (Api) -> Unit>({ it.fragen("Hallo", false).toList() }, { it.sprechen("Hallo").toList() }, { it.hoeren(ByteArray(4)) })
        for (art in arten) assertTrue(gesendet(besetzt, art))
        auflegen.close()
        faden.join(2_000)
        for (art in arten) assertEquals(false, gesendet(besetzt, art))
    }
}
