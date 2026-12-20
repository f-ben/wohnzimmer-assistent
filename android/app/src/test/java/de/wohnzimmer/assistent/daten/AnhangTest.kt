package de.wohnzimmer.assistent.daten

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Assert.assertFalse
import org.junit.Test

class AnhangTest {
    private fun a(name: String, bytes: Long = 100, typ: String = "") = Anhang(name, typ, "x_$name", bytes)

    @Test
    fun kachelZeigtDieEndungInGrossbuchstaben() {
        assertEquals(".PDF", AnhangLogik.kachelText("Pflege Anleitung.pdf"))
        assertEquals(".XLSX", AnhangLogik.kachelText("liste.final.xlsx"))
        assertEquals("DATEI", AnhangLogik.kachelText("Makefile"))
        assertEquals("DATEI", AnhangLogik.kachelText("ende."))
        assertEquals("DATEI", AnhangLogik.kachelText("seltsam.zu-lange-endung"))
    }

    @Test
    fun bilderErkenntManAnTypOderEndung() {
        assertTrue(a("foto.JPG").istBild)
        assertTrue(a("ohneendung", typ = "image/heic").istBild)
        assertFalse(a("zettel.pdf", typ = "application/pdf").istBild)
    }

    @Test
    fun groesseAufDeutsch() {
        assertEquals("0 KB", AnhangLogik.groesse(0))
        assertEquals("< 1 KB", AnhangLogik.groesse(400))
        assertEquals("120 KB", AnhangLogik.groesse(120_000))
        assertEquals("48,3 MB", AnhangLogik.groesse(48_300_000))
    }

    @Test
    fun grenzenProNachricht() {
        assertNull(AnhangLogik.pruefen(emptyList(), "a.txt", 1000))
        val acht = (1..8).map { a("$it.txt") }
        assertTrue(AnhangLogik.pruefen(acht, "neu.txt", 10)!!.contains("Höchstens 8"))
        assertTrue(AnhangLogik.pruefen(emptyList(), "gross.pdf", AnhangLogik.MAX_DATEI_BYTES + 1)!!.contains("gross.pdf"))
        val fast = listOf(a("a", AnhangLogik.MAX_DATEI_BYTES), a("b", AnhangLogik.MAX_DATEI_BYTES))
        assertNotNull(AnhangLogik.pruefen(fast, "c", AnhangLogik.MAX_DATEI_BYTES))   // zusammen über 50 MB
    }

    @Test
    fun bilderWerdenAufDieMaximaleKanteVerkleinert() {
        assertEquals(1, AnhangLogik.skalierung(1200, 800))
        assertEquals(1, AnhangLogik.skalierung(3000, 2000))       // 3000/2 = 1500 < 1600: noch nicht halbieren
        assertEquals(2, AnhangLogik.skalierung(4000, 3000))
        assertEquals(4, AnhangLogik.skalierung(8000, 6000))
        assertEquals(1200 to 800, AnhangLogik.zielMasse(1200, 800))
        assertEquals(1600 to 1200, AnhangLogik.zielMasse(4000, 3000))
        assertEquals(900 to 1600, AnhangLogik.zielMasse(1800, 3200))
    }

    @Test
    fun exifDrehung() {
        assertEquals(0, AnhangLogik.drehung(1))
        assertEquals(90, AnhangLogik.drehung(6))
        assertEquals(180, AnhangLogik.drehung(3))
        assertEquals(270, AnhangLogik.drehung(8))
    }

    @Test
    fun nachrichtMitAnhaengenUndAltesFormatOhne() {
        val z = UnterhaltungLogik.frage(UnterhaltungZustand(), "Was ist das?", listOf(a("p.jpg"), a("t.pdf")))
        assertEquals(listOf("p.jpg", "t.pdf"), z.nachrichten[0].anhaenge.map { it.name })
        assertTrue(z.nachrichten[1].anhaenge.isEmpty())                  // die Antwort hat keine
        assertEquals(setOf("x_p.jpg", "x_t.pdf"), z.anhangDateien())
        // Verlauf, den eine ältere App-Version gespeichert hat (ohne „anhaenge“), bleibt lesbar
        val alt = """{"id":1,"vonMir":true,"text":"Hallo"}"""
        assertTrue(Api.json.decodeFromString(Nachricht.serializer(), alt).anhaenge.isEmpty())
        val neu = Api.json.encodeToString(Nachricht.serializer(), z.nachrichten[0])
        assertEquals(z.nachrichten[0], Api.json.decodeFromString(Nachricht.serializer(), neu))
    }

    @Test
    fun frageOhneAnhaengeWieBisher() {
        val z = UnterhaltungLogik.frage(UnterhaltungZustand(), "Hallo")
        assertTrue(z.nachrichten[0].anhaenge.isEmpty() && z.anhangDateien().isEmpty())
    }
}
