package de.wohnzimmer.assistent.daten

import kotlinx.serialization.Serializable
import java.util.Locale

/**
 * Eine Datei, die mit einer Nachricht an das Modell geht. [datei] liegt als Kopie im App-Ordner (`anhaenge/`), damit
 * Vorschau und Öffnen auch gehen, wenn das Original verschoben oder gelöscht ist (siehe [AnhangSpeicher]).
 */
@Serializable
data class Anhang(val name: String, val typ: String, val datei: String, val bytes: Long = 0) {
    val istBild: Boolean get() = AnhangLogik.istBild(typ, name)
    /** Platzhalter-Text der Kachel, z. B. „.PDF“. */
    val kachelText: String get() = AnhangLogik.kachelText(name)
}

/** So geht eine Datei an den Pi (JSON, Base64) – siehe `assistent/anhaenge.py`. */
@Serializable
data class AnhangDaten(val name: String, val typ: String, val daten: String)

class AnhangFehler(meldung: String) : Exception(meldung)

object AnhangLogik {
    /** Grenzen wie auf dem Pi (`anhaenge.py`); die App prüft vorher, damit der Pi nichts ablehnen muss. */
    const val MAX_ANHAENGE = 8
    const val MAX_DATEI_BYTES = 50_000_000L
    const val MAX_GESAMT_BYTES = 50_000_000L
    /** Längste Bildkante nach dem Verkleinern: spart Platz, Upload-Zeit und Tokens des Modells. */
    const val BILD_KANTE = 1600
    const val BILD_QUALITAET = 85

    private val BILD_ENDUNGEN = setOf("jpg", "jpeg", "png", "webp", "gif", "heic", "heif", "bmp")

    fun endung(name: String): String {
        val i = name.lastIndexOf('.')
        return if (i < 0 || i == name.lastIndex) "" else name.substring(i + 1).lowercase(Locale.ROOT)
    }

    fun istBild(typ: String, name: String): Boolean = typ.startsWith("image/") || endung(name) in BILD_ENDUNGEN

    /** „.PDF“; ohne (brauchbare) Endung „DATEI“. Höchstens 5 Zeichen, damit es in die Kachel passt. */
    fun kachelText(name: String): String {
        val e = endung(name)
        return if (e.isEmpty() || e.length > 5 || !e.all { it.isLetterOrDigit() }) "DATEI" else "." + e.uppercase(Locale.ROOT)
    }

    /** „48,3 MB“, „120 KB“, „< 1 KB“. */
    fun groesse(bytes: Long): String = when {
        bytes <= 0 -> "0 KB"
        bytes < 1000 -> "< 1 KB"
        bytes < 1_000_000 -> "${(bytes + 500) / 1000} KB"
        else -> String.format(Locale.GERMANY, "%.1f MB", bytes / 1_000_000.0)
    }

    /**
     * Darf noch ein Anhang dazu? [vorhanden]: schon gewählte, [neuBytes]: Größe der neuen Datei.
     * → null = ja, sonst die Meldung für den Nutzer.
     */
    fun pruefen(vorhanden: List<Anhang>, name: String, neuBytes: Long): String? = when {
        vorhanden.size >= MAX_ANHAENGE -> "Höchstens $MAX_ANHAENGE Anhänge pro Nachricht."
        neuBytes > MAX_DATEI_BYTES -> "„$name“ ist zu groß (höchstens ${groesse(MAX_DATEI_BYTES)})."
        vorhanden.sumOf { it.bytes } + neuBytes > MAX_GESAMT_BYTES -> "Zusammen höchstens ${groesse(MAX_GESAMT_BYTES)} pro Nachricht."
        else -> null
    }

    /** Verkleinerungsfaktor (Zweierpotenz) fürs Dekodieren, bis die längste Kante höchstens ~[kante] ist. */
    fun skalierung(breite: Int, hoehe: Int, kante: Int = BILD_KANTE): Int {
        var f = 1
        var groesste = maxOf(breite, hoehe)
        while (groesste / 2 >= kante) { groesste /= 2; f *= 2 }
        return f
    }

    /** Endgültige Maße nach dem Dekodieren: längste Kante höchstens [kante], Seitenverhältnis bleibt. */
    fun zielMasse(breite: Int, hoehe: Int, kante: Int = BILD_KANTE): Pair<Int, Int> {
        val groesste = maxOf(breite, hoehe)
        if (groesste <= kante || breite <= 0 || hoehe <= 0) return breite to hoehe
        val s = kante.toDouble() / groesste
        return maxOf(1, Math.round(breite * s).toInt()) to maxOf(1, Math.round(hoehe * s).toInt())
    }

    /** EXIF-Ausrichtung (1–8) → Grad, um die das Bild zu drehen ist. */
    fun drehung(exif: Int): Int = when (exif) { 3, 4 -> 180; 6, 7 -> 90; 8, 5 -> 270; else -> 0 }
}
