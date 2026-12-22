package de.wohnzimmer.assistent.daten

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class UnterhaltungTest {
    @Test
    fun eingabetasteSendetEingefuegteUmbruecheWerdenLeerzeichen() {
        assertEquals("Wie spät ist es?" to true, UnterhaltungLogik.eingabe("Wie spät ist es?", "Wie spät ist es?\n"))
        assertEquals("Wie spät ist es?" to true, UnterhaltungLogik.eingabe("Wie spät ist es?", "Wie spät\n ist es?"))
        assertEquals("Zeile eins Zeile zwei" to false, UnterhaltungLogik.eingabe("", "Zeile eins\nZeile zwei"))
        assertEquals("Hallo" to false, UnterhaltungLogik.eingabe("Hall", "Hallo"))
    }

    @Test
    fun sseLeserWieVomPi() {
        val l = SseLeser()
        val roh = "event: text\ndata: {\"text\": \"Morgen \"}\n\nevent: text\ndata: {\"text\": \"bewölkt.\"}\n\n" +
            ": kommentar\n\nevent: fertig\ndata: {\"antwort\": \"Morgen bewölkt.\"}\n\n"
        val e = roh.split("\n").mapNotNull { l.zeile(it) }
        assertEquals(
            listOf(FrageEreignis.Stueck("Morgen "), FrageEreignis.Stueck("bewölkt."), FrageEreignis.Fertig("Morgen bewölkt.")), e,
        )
        assertEquals(FrageEreignis.Fehler("KI-Server weg"),
            listOf("event: fehler", "data: {\"fehler\": \"KI-Server weg\"}", "").mapNotNull { l.zeile(it) }.single())
        assertNull(listOf("event: unbekannt", "data: {}", "").mapNotNull { l.zeile(it) }.singleOrNull())
    }

    @Test
    fun fertigMeldetDasGedaechtnisDesPi() {
        val l = SseLeser()
        val roh = listOf("event: fertig", """data: {"antwort": "Ja.", "gedaechtnis": {"runden": 3, "rest_s": 290}}""", "")
        assertEquals(FrageEreignis.Fertig("Ja.", 3, 290), roh.mapNotNull { l.zeile(it) }.single())
        // Ältere Pi-Version ohne Angabe
        assertEquals(FrageEreignis.Fertig("Ja."),
            listOf("event: fertig", """data: {"antwort": "Ja."}""", "").mapNotNull { l.zeile(it) }.single())
    }

    @Test
    fun gedaechtnisbalkenReichtVonDerAeltestenBekanntenFrageBisZumEnde() {
        fun runde(z: UnterhaltungZustand, f: String) = UnterhaltungLogik.fertig(UnterhaltungLogik.frage(z, f), "Antwort $f")
        var z = UnterhaltungZustand()
        for (f in listOf("a", "b", "c", "d")) z = runde(z, f)
        assertNull("noch keine Meldung vom Pi", UnterhaltungLogik.gedaechtnisAb(z, 0))
        z = UnterhaltungLogik.gedaechtnis(z, runden = 2, restSekunden = 300, jetzt = 1_000)
        assertEquals("c ist die drittletzte Nachricht … Index 4", 4, UnterhaltungLogik.gedaechtnisAb(z, 2_000))
        assertNull("nach Ablauf vergessen", UnterhaltungLogik.gedaechtnisAb(z, 301_000))
        assertNull(UnterhaltungLogik.gedaechtnisAb(UnterhaltungLogik.gedaechtnis(z, 0, 300, 1_000), 2_000))
    }

    @Test
    fun gedaechtnisbalkenUeberspringtFehlerUndAbbruecheDieDerPiNieGespeichertHat() {
        var z = UnterhaltungZustand()
        z = UnterhaltungLogik.fertig(UnterhaltungLogik.frage(z, "a"), "A")
        z = UnterhaltungLogik.fehler(UnterhaltungLogik.frage(z, "b"), "Server weg")
        z = UnterhaltungLogik.abgebrochen(UnterhaltungLogik.stueck(UnterhaltungLogik.frage(z, "c"), "Halb"), "Abgebrochen.")
        z = UnterhaltungLogik.fertig(UnterhaltungLogik.frage(z, "d"), "D")
        z = UnterhaltungLogik.gedaechtnis(z, runden = 2, restSekunden = 60, jetzt = 0)
        assertEquals("Frage a (Index 0) und d zählen; b und c nicht, der Balken geht trotzdem durch", 0,
            UnterhaltungLogik.gedaechtnisAb(z, 1))
        z = UnterhaltungLogik.gedaechtnis(z, runden = 1, restSekunden = 60, jetzt = 0)
        assertEquals("nur d", 6, UnterhaltungLogik.gedaechtnisAb(z, 1))
    }

    @Test
    fun verlaufBleibtGespeichertAberBegrenzt() {
        var z = UnterhaltungZustand()
        for (i in 1..60) z = UnterhaltungLogik.fertig(UnterhaltungLogik.frage(z, "Frage $i"), "Antwort $i")
        val k = UnterhaltungLogik.kuerzen(z)
        assertEquals(UnterhaltungLogik.MAX_GESPEICHERT, k.nachrichten.size)
        assertEquals("beginnt mit einer Frage, die ältesten fallen weg", "Frage 11", k.nachrichten.first().text)
        assertEquals("Antwort 60", k.nachrichten.last().text)
    }

    @Test
    fun nurBilderOhneText() {
        // „Zeig mir ein Bild von …“: der Pi schickt nur Bilder und eine leere Antwort – kein „Erledigt.“ darüber
        val bild = Bild(bild = "https://example.org/kuchen.jpg")
        val z = UnterhaltungLogik.fertig(UnterhaltungLogik.bilder(UnterhaltungLogik.frage(UnterhaltungZustand(), "Bild"), listOf(bild)), "")
        assertEquals("", z.nachrichten.last().text)
        assertEquals(listOf(bild), z.nachrichten.last().bilder)
        assertFalse(z.antwortLaeuft)
        // ohne Bilder bleibt es beim „Erledigt.“
        assertEquals("Erledigt.", UnterhaltungLogik.fertig(UnterhaltungLogik.frage(UnterhaltungZustand(), "x"), "").nachrichten.last().text)
    }

    @Test
    fun einBeimBeendenLaufendeAntwortGiltNachDemStartAlsAbgebrochen() {
        var z = UnterhaltungLogik.fertig(UnterhaltungLogik.frage(UnterhaltungZustand(), "a"), "A")
        z = UnterhaltungLogik.stueck(UnterhaltungLogik.frage(z, "b"), "Halb")
        val w = UnterhaltungLogik.wiederhergestellt(z)
        assertFalse(w.antwortLaeuft)
        assertTrue(w.nachrichten.last().abgebrochen)
        assertEquals(z.nachrichten.take(2), w.nachrichten.take(2))
        // fertiger Verlauf bleibt unverändert
        val fertig = UnterhaltungLogik.fertig(UnterhaltungLogik.frage(UnterhaltungZustand(), "a"), "A")
        assertEquals(fertig, UnterhaltungLogik.wiederhergestellt(fertig))
    }

    @Test
    fun bilderEreignisVomPi() {
        val l = SseLeser()
        val roh = listOf(
            "event: bilder",
            """data: {"bilder": [{"bild": "https://b.test/1.jpg", "vorschau": "https://b.test/1k.jpg", "titel": "Hund",""" +
                """ "seite": "https://b.test/", "quelle": "b.test", "neu": 1}, {"bild": "javascript:alert(1)"}]}""",
            "",
        )
        val e = roh.mapNotNull { l.zeile(it) }.single() as FrageEreignis.Bilder
        assertEquals(listOf(Bild("https://b.test/1.jpg", "https://b.test/1k.jpg", "Hund", "https://b.test/", "b.test")), e.bilder)
        // Nur unbrauchbare Adressen oder kaputtes JSON: kein Ereignis
        assertNull(listOf("event: bilder", "data: {\"bilder\": [{\"bild\": \"data:x\"}]}", "").mapNotNull { l.zeile(it) }.singleOrNull())
        assertNull(listOf("event: bilder", "data: {kaputt", "").mapNotNull { l.zeile(it) }.singleOrNull())
        assertEquals("ohne Vorschau gilt das Bild", "https://b.test/2.jpg", Bild("https://b.test/2.jpg").klein)
    }

    @Test
    fun videosEreignisVomPi() {
        // „Öffne doch mal so einen Link“ zu einer Mediathek-Seite (Log vom 21.12.2026): der Pi schickt eine Video-Karte
        val l = SseLeser()
        val roh = listOf(
            "event: videos",
            """data: {"videos": [{"url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ", "titel": "Flugzeugbau",""" +
                """ "vorschau": "https://i.ytimg.com/vi/dQw4w9WgXcQ/hqdefault.jpg", "quelle": "YouTube", "art": "youtube",""" +
                """ "einbetten": "https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ", "dauer": "12:34", "neu": 1},""" +
                """ {"url": "https://www.ardmediathek.de/video/die-maus/x", "quelle": "ARD Mediathek", "art": "mediathek"},""" +
                """ {"url": "javascript:alert(1)"}]}""",
            "",
        )
        val e = roh.mapNotNull { l.zeile(it) }.single() as FrageEreignis.Videos
        assertEquals(listOf("YouTube", "ARD Mediathek"), e.videos.map { it.quelle })
        assertEquals("https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ", e.videos[0].player)
        assertEquals("12:34", e.videos[0].dauer)
        assertNull("Mediathek: kein Player, Antippen öffnet die Seite", e.videos[1].player)
        assertNull(listOf("event: videos", "data: {\"videos\": [{\"url\": \"ftp://x\"}]}", "").mapNotNull { l.zeile(it) }.singleOrNull())
    }

    @Test
    fun nurBekanntePlayerLaufenInDerApp() {
        assertNull(Video("https://a.test/", einbetten = "https://evil.test/embed/1").player)
        assertNull(Video("https://a.test/", einbetten = "http://www.youtube-nocookie.com/embed/x").player)   // nur https
        assertNull(Video("https://a.test/", einbetten = "kaputt ::").player)
        assertEquals("https://player.vimeo.com/video/76979871",
            Video("https://vimeo.com/76979871", einbetten = "https://player.vimeo.com/video/76979871").player)
    }

    @Test
    fun nurVideosOhneErledigtUndOhneDoppelte() {
        val v = Video("https://www.youtube.com/watch?v=dQw4w9WgXcQ")
        var z = UnterhaltungLogik.videos(UnterhaltungLogik.frage(UnterhaltungZustand(), "Zeig mir ein Video"), listOf(v))
        z = UnterhaltungLogik.videos(z, listOf(v))
        z = UnterhaltungLogik.fertig(z, "")
        assertEquals("", z.nachrichten.last().text)
        assertEquals(listOf(v), z.nachrichten.last().videos)
        assertEquals(z, UnterhaltungLogik.videos(z, listOf(Video("https://vimeo.com/1"))))   // nach dem Ende nichts mehr
    }

    @Test
    fun playerSeiteMitAutoplayUndSauberemAttribut() {
        val seite = de.wohnzimmer.assistent.ui.playerSeite("https://www.youtube-nocookie.com/embed/abc?start=5")
        assertTrue(seite.contains("""src="https://www.youtube-nocookie.com/embed/abc?start=5&amp;autoplay=1&amp;playsinline=1""""))
        assertTrue(seite.contains("referrerpolicy=\"strict-origin-when-cross-origin\""))
        val ohne = de.wohnzimmer.assistent.ui.playerSeite("https://player.vimeo.com/video/1")
        assertTrue(ohne.contains("video/1?autoplay=1"))
    }

    @Test
    fun bilderHaengenAnDerLaufendenAntwortUndBleiben() {
        val a = Bild("https://b.test/a.jpg")
        val b = Bild("https://b.test/b.jpg")
        var z = UnterhaltungLogik.frage(UnterhaltungZustand(), "Zeig mir einen Hund")
        z = UnterhaltungLogik.stueck(z, "Hier sind ein paar Hunde.")
        z = UnterhaltungLogik.bilder(z, listOf(a, b))
        z = UnterhaltungLogik.bilder(z, listOf(b))                       // doppelt kommt nicht zweimal
        z = UnterhaltungLogik.fertig(z, "Hier sind ein paar Hunde.")
        assertEquals(listOf(a, b), z.nachrichten.last().bilder)
        assertEquals(emptyList<Bild>(), z.nachrichten.first().bilder)    // die Frage hat keine
        // Nach dem Ende ändern spätere Bilder nichts mehr
        assertEquals(z, UnterhaltungLogik.bilder(z, listOf(Bild("https://b.test/c.jpg"))))
    }

    @Test
    fun anordnungDerBilderImChat() {
        val z = de.wohnzimmer.assistent.ui.BildAnordnung
        assertEquals(emptyList<Any>(), z.zeilen(0))
        assertEquals(listOf(listOf(0)), z.zeilen(1).map { it.bilder })
        assertEquals(listOf(listOf(0, 1)), z.zeilen(2).map { it.bilder })
        assertEquals(listOf(listOf(0, 1, 2)), z.zeilen(3).map { it.bilder })
        assertEquals(listOf(listOf(0), listOf(1, 2, 3)), z.zeilen(8).map { it.bilder })
        assertEquals(0, z.mehr(4))
        assertEquals(4, z.mehr(8))
    }

    @Test
    fun antwortWaechstUndWirdFertig() {
        var z = UnterhaltungLogik.frage(UnterhaltungZustand(), "Wie wird das Wetter?")
        assertTrue(z.antwortLaeuft)
        assertEquals(listOf(true, false), z.nachrichten.map { it.vonMir })
        z = UnterhaltungLogik.stueck(z, "Morgen ")
        z = UnterhaltungLogik.stueck(z, "bewölkt")
        assertEquals("Morgen bewölkt", z.nachrichten.last().text)
        z = UnterhaltungLogik.fertig(z, "Morgen bewölkt, 4 bis 9 Grad.")
        assertFalse(z.antwortLaeuft)
        assertEquals("Morgen bewölkt, 4 bis 9 Grad.", z.nachrichten.last().text)
        // Spätere Ereignisse ändern eine fertige Antwort nicht mehr
        assertEquals(z, UnterhaltungLogik.stueck(z, "x"))
        assertEquals(z, UnterhaltungLogik.abgebrochen(z, "weg"))
        // Ids bleiben eindeutig
        z = UnterhaltungLogik.frage(z, "Danke")
        assertEquals(4, z.nachrichten.map { it.id }.toSet().size)
    }

    @Test
    fun leereAntwortWirdErledigt() {
        val z = UnterhaltungLogik.fertig(UnterhaltungLogik.frage(UnterhaltungZustand(), "Licht an"), "")
        assertEquals("Erledigt.", z.nachrichten.last().text)
    }

    @Test
    fun fehlerUndAbbruch() {
        val leer = UnterhaltungLogik.frage(UnterhaltungZustand(), "Hallo")
        val f = UnterhaltungLogik.fehler(leer, "Ich erreiche meinen KI-Server gerade nicht.")
        assertTrue(f.nachrichten.last().fehler)
        assertEquals("Ich erreiche meinen KI-Server gerade nicht.", f.nachrichten.last().text)
        val halb = UnterhaltungLogik.abgebrochen(UnterhaltungLogik.stueck(leer, "Also, "), "Abgebrochen.")
        assertEquals("Also, …", halb.nachrichten.last().text)
        assertFalse(halb.nachrichten.last().fehler)
        val nichts = UnterhaltungLogik.abgebrochen(leer, "Abgebrochen.")
        assertEquals("Abgebrochen.", nichts.nachrichten.last().text)
    }

    @Test
    fun fuehrendeUmbruecheLassenDiePunkteStehen() {
        // Regression: Antwort fing mit Zeilenumbrüchen an – die Punkte verschwanden, die leere Blase wurde höher
        var z = UnterhaltungLogik.frage(UnterhaltungZustand(), "a")
        z = UnterhaltungLogik.stueck(z, "\n\n ")
        assertEquals("", z.nachrichten.last().text)
        z = UnterhaltungLogik.stueck(z, "\nMorgen\n")
        z = UnterhaltungLogik.stueck(z, "bewölkt.")
        assertEquals("Morgen\nbewölkt.", z.nachrichten.last().text)
    }

    @Test
    fun rolltBisZumUnterstenEintrag() {
        assertEquals(-1, UnterhaltungLogik.letzterEintrag(0, hinweis = false, offline = false))
        assertEquals(3, UnterhaltungLogik.letzterEintrag(4, hinweis = false, offline = false))
        assertEquals(5, UnterhaltungLogik.letzterEintrag(4, hinweis = true, offline = true))
    }

    @Test
    fun ueberDemSperrbildschirmNurDieNeueFrage() {
        var z = UnterhaltungLogik.fertig(UnterhaltungLogik.frage(UnterhaltungZustand(), "Geheim?"), "Alter Verlauf")
        val ab = z.naechsteId
        assertEquals(emptyList<Nachricht>(), UnterhaltungLogik.beiGesperrt(z, ab))
        z = UnterhaltungLogik.fertig(UnterhaltungLogik.frage(z, "Wie spät ist es?"), "Halb elf.")
        assertEquals(listOf("Wie spät ist es?", "Halb elf."), UnterhaltungLogik.beiGesperrt(z, ab).map { it.text })
        assertEquals("Verlauf noch nicht geladen", emptyList<Nachricht>(), UnterhaltungLogik.beiGesperrt(z, null))
    }
}
