package de.wohnzimmer.assistent.daten

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class EinkaufLogikTest {
    @Test
    fun eingabeNurAnKommaTrennen() {
        assertEquals(listOf("Milch", "Eier", "Brot"), EinkaufLogik.eingabe(" Milch, Eier;Brot ,, "))
        assertEquals(listOf("Salz und Pfeffer"), EinkaufLogik.eingabe("Salz und Pfeffer"))
        assertEquals(listOf("Milch"), EinkaufLogik.eingabe("Milch, milch"))
        assertEquals(emptyList<String>(), EinkaufLogik.eingabe(" , "))
    }

    @Test
    fun abhakenUndRueckgaengig() {
        val z = EinkaufZustand(artikel = listOf("Milch", "Eier"))
        val a = EinkaufLogik.abhaken(z, "Milch")
        assertEquals(listOf("Eier"), a.artikel)
        assertEquals(listOf("Milch"), a.erledigt)
        val r = EinkaufLogik.abhakenRueckgaengig(a, "Milch")
        assertEquals(listOf("Eier", "Milch"), r.artikel)
        assertEquals(emptyList<String>(), r.erledigt)
        assertEquals(emptySet<String>(), r.wartet)
    }

    @Test
    fun aeltereAntwortHoltSchnellAbgehaktesNichtZurueck() {
        // Milch und Eier schnell nacheinander abgehakt; die Antwort zu Milch kennt Eier noch
        var z = EinkaufZustand(artikel = listOf("Milch", "Eier", "Brot"))
        z = EinkaufLogik.abhaken(z, "Milch")
        z = EinkaufLogik.abhaken(z, "Eier")
        z = EinkaufLogik.ergebnis(z, EinkaufErgebnis(artikel = listOf("Eier", "Brot"), entfernt = listOf("Milch"),
            erledigt = listOf("Milch")), listOf("Milch"))
        assertEquals(listOf("Brot"), z.artikel)
        assertEquals(setOf("Eier"), z.wartet)
        assertEquals("noch nicht bestätigt, steht schon bei erledigt", listOf("Eier", "Milch"), z.erledigt)
        z = EinkaufLogik.ergebnis(z, EinkaufErgebnis(artikel = listOf("Brot"), entfernt = listOf("Eier"),
            erledigt = listOf("Eier", "Milch")), listOf("Eier"))
        assertEquals(listOf("Brot"), z.artikel)
        assertEquals(emptySet<String>(), z.wartet)
        assertEquals(listOf("Eier", "Milch"), z.erledigt)
    }

    @Test
    fun erledigteZuruecklegenUndLoeschen() {
        var z = EinkaufZustand(artikel = listOf("Brot"), erledigt = listOf("Milch", "Eier", "Käse"), geladen = true)
        z = EinkaufLogik.zuruecklegen(z, "milch")
        assertEquals(listOf("Brot", "milch"), z.artikel)
        assertEquals(listOf("Eier", "Käse"), z.erledigt)
        z = EinkaufLogik.loeschen(z, listOf("eier", "Käse"))
        assertEquals(emptyList<String>(), z.erledigt)
        assertEquals(listOf("Brot", "milch"), z.artikel)        // Löschen fasst die offenen nicht an
        // Antwort des Pi ersetzt die erledigten
        z = EinkaufLogik.ergebnis(z, EinkaufErgebnis(artikel = listOf("Brot", "Milch"), erledigt = listOf("Tee")))
        assertEquals(listOf("Tee"), z.erledigt)
    }

    @Test
    fun hinweise() {
        val z = EinkaufZustand()
        assertEquals("Stand schon drauf: Milch",
            EinkaufLogik.ergebnis(z, EinkaufErgebnis(artikel = listOf("Milch"), standSchonDrauf = listOf("Milch"))).hinweis)
        assertEquals("War schon weg: Tomaten",
            EinkaufLogik.ergebnis(z, EinkaufErgebnis(nichtGefunden = listOf("Tomaten"))).hinweis)
        assertNull(EinkaufLogik.ergebnis(z, EinkaufErgebnis(artikel = listOf("x"))).hinweis)
    }

    @Test
    fun geteilterTextAusRezept() {
        val rezept = "Zutaten:\n- 2 Zwiebeln\n• 500 g Mehl\n3) Salz, Pfeffer\n\nhttps://rezepte.example/123\n- 2 zwiebeln"
        assertEquals(listOf("2 Zwiebeln", "500 g Mehl", "Salz", "Pfeffer"), EinkaufLogik.ausGeteiltemText(rezept))
        assertEquals(emptyList<String>(), EinkaufLogik.ausGeteiltemText("Zutaten:\n\n"))
        // alles in einer Zeile (manche Apps teilen so)
        assertEquals(listOf("2 Zwiebeln", "500 g Mehl", "Salz"), EinkaufLogik.ausGeteiltemText("Zutaten: - 2 Zwiebeln, - 500 g Mehl, • Salz"))
        // Uhrzeiten o. Ä. mit Doppelpunkt bleiben heil
        assertEquals(listOf("Brot bis 18:00"), EinkaufLogik.ausGeteiltemText("Brot bis 18:00"))
        assertEquals(30, EinkaufLogik.ausGeteiltemText((1..50).joinToString("\n") { "Artikel $it" }).size)
    }

    @Test
    fun linksInEintraegenFinden() {
        // Punkt 15: Links auf der Einkaufsliste sollen in App und Widget anklickbar sein
        val t = "Lasagne-Rezept: https://www.chefkoch.de/rezepte/123/lasagne.html."
        val l = EinkaufLogik.links(t)
        assertEquals(1, l.size)
        assertEquals("https://www.chefkoch.de/rezepte/123/lasagne.html", l[0].adresse)
        assertEquals(t.indexOf("https"), l[0].bereich.first)
        assertEquals(t.length - 2, l[0].bereich.last)                       // Punkt am Ende gehört nicht dazu
        assertEquals("https://www.example.org/a", EinkaufLogik.ersterLink("Siehe (www.example.org/a) und Milch"))
        assertEquals("https://de.wikipedia.org/wiki/Brot_(Lebensmittel)",
            EinkaufLogik.ersterLink("https://de.wikipedia.org/wiki/Brot_(Lebensmittel)"))
        assertEquals(2, EinkaufLogik.links("http://a.de/x und HTTPS://b.de/y").size)
        assertNull(EinkaufLogik.ersterLink("Milch, 1,5 % Fett"))
        assertNull(EinkaufLogik.ersterLink("http://"))
    }

    @Test
    fun linksInChatAntwortenFinden() {
        // Chat-Antworten nutzen dieselbe Erkennung: Link mitten im Satz, mehrzeilig, mit Doppelpunkt davor
        val t = "Der Link zum Rezept ist: https://www.mamaskiste.de/rezept-apfelkuchen/ Die Zutaten sind auf der Liste.\n" +
            "Mehr unter www.chefkoch.de!"
        val l = EinkaufLogik.links(t)
        assertEquals(listOf("https://www.mamaskiste.de/rezept-apfelkuchen/", "https://www.chefkoch.de"), l.map { it.adresse })
        assertEquals("https://www.mamaskiste.de/rezept-apfelkuchen/", t.substring(l[0].bereich.first, l[0].bereich.last + 1))
        assertEquals("www.chefkoch.de", t.substring(l[1].bereich.first, l[1].bereich.last + 1))   // „!“ nicht dabei
    }
}
