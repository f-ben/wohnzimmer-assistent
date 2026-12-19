package de.wohnzimmer.assistent.daten

import java.util.Locale

/** Was zuletzt per Kachel geschickt wurde – für die gestrichelte Karte unter den Kacheln. */
data class Zuletzt(val titel: String, val antwort: String, val fehler: Boolean, val uhrzeit: String)

data class BefehleZustand(
    val vomPi: List<Befehl> = emptyList(),
    val eigene: List<Befehl> = emptyList(),
    val geladen: Boolean = false,
    val fehler: String? = null,
    /** Titel der Kachel, deren Befehl gerade läuft. */
    val laeuft: String? = null,
    val zuletzt: Zuletzt? = null,
    val status: Status? = null,
    val statusFehler: String? = null,
    /** Wann [status] geholt wurde („HH:mm“) – offline steht dann „Letzter Stand von …“. */
    val statusUhrzeit: String? = null,
    /** Lichter und Schalter aus Home Assistant für die Auswahl im Dialog (null = noch nicht geladen). */
    val haGeraete: List<HaGeraet>? = null,
    val haGeraeteFehler: String? = null,
) {
    val alle: List<Kachel> get() = BefehleLogik.kacheln(vomPi, eigene)

    /** Geräte, deren Zustand auf Kacheln steht – werden mit dem Status abgefragt. */
    val kachelGeraete: List<String> get() = alle.map { it.befehl.entity }.filter { it.isNotBlank() }.distinct()
}

/** Eine Kachel auf dem Bildschirm; [eigen] = auf dem Handy angelegt (lässt sich dort ändern). */
data class Kachel(val befehl: Befehl, val eigen: Boolean)

object BefehleLogik {
    /** Erst die vom Pi, dann die eigenen; ein eigener mit gleichem Titel ersetzt den vom Pi. */
    fun kacheln(vomPi: List<Befehl>, eigene: List<Befehl>): List<Kachel> {
        val eigeneTitel = eigene.map { it.titel.lowercase() }.toSet()
        return vomPi.filter { it.titel.lowercase() !in eigeneTitel }.map { Kachel(it, false) } + eigene.map { Kachel(it, true) }
    }

    /** Eigenen Befehl anlegen oder ([alt] gesetzt) ändern; null = ungültig. */
    fun speichern(eigene: List<Befehl>, alt: Befehl?, titel: String, satz: String, symbol: String, entity: String = ""): List<Befehl>? {
        val t = titel.trim().take(40)
        val s = satz.trim().take(300)
        val e = entity.trim().lowercase()
        if (t.isEmpty() || (s.isEmpty() && e.isEmpty()) || !entityGueltig(e)) return null
        val neu = Befehl(t, s, symbol, e)
        val ohne = eigene.filter { it != alt && !it.titel.equals(t, ignoreCase = true) }
        val stelle = alt?.let { eigene.indexOf(it) }?.takeIf { it >= 0 }?.coerceAtMost(ohne.size) ?: ohne.size
        return ohne.toMutableList().apply { add(stelle, neu) }
    }

    // ------------------------------------------------------------ Anzeige der Statuskarte

    private val DE = Locale.GERMANY

    /** Leer oder ein Licht/Schalter, z. B. „light.wohnzimmer“ – nur die lassen sich per Kachel umschalten. */
    fun entityGueltig(e: String): Boolean = e.isBlank() || Regex("^(light|switch)\\.[a-z0-9_]{1,100}$").matches(e.trim().lowercase())

    /** Unterzeile einer Geräte-Kachel: „an · 60 %“, „an“, „aus“ – null, wenn unbekannt. */
    fun geraetText(z: GeraetZustand?): String? = when {
        z == null || z.zustand.isBlank() -> null
        z.an -> z.helligkeit?.let { "an · $it %" } ?: "an"
        z.zustand == "off" -> "aus"
        else -> "nicht erreichbar"
    }

    /** Leer (= Pi entscheidet) oder ein Home-Assistant-Sensor wie „sensor.zahler_411_kpl_leistung“. */
    fun pvSensorGueltig(s: String): Boolean = s.isBlank() || Regex("^sensor\\.[a-z0-9_]{1,100}$").matches(s.trim().lowercase())

    fun lautstaerke(p: Int?) = p?.let { "$it %" } ?: "–"

    /** 0.12 → „0,1 kW“, -1.5 → „−1,5 kW“ (Bezug). */
    fun pv(kw: Double?): String {
        kw ?: return "–"
        val text = String.format(DE, "%.1f kW", kotlin.math.abs(kw))
        return if (kw < -0.05) "−$text" else text
    }

    /** Restzeit wie auf einer Küchenuhr: „11:47“ bzw. „1:05:00“. */
    fun restzeit(s: Int): String {
        val h = s / 3600
        val m = s % 3600 / 60
        val sek = s % 60
        return if (h > 0) String.format(DE, "%d:%02d:%02d", h, m, sek) else String.format(DE, "%d:%02d", m, sek)
    }

    fun zustandText(z: AssistentZustand?): String = when {
        z == null -> "Assistent läuft nicht"
        z.spricht -> "spricht gerade"
        z.zustand == "bereit" -> "bereit"
        z.zustand == "zuhoeren" -> "hört zu"
        z.zustand == "arbeiten" -> "denkt nach"
        else -> z.zustand
    }

    /** Große Zeile der Statuskarte: die letzte Antwort im Wohnzimmer, wenn sie frisch ist (10 min). */
    fun grosseZeile(z: AssistentZustand?, jetztS: Double): String = when {
        z == null -> "Der Assistent-Dienst ist aus"
        z.letzteAntwort.isNotBlank() && jetztS - z.letzteZeit < 600 -> "„${z.letzteAntwort.trim().take(120)}“"
        else -> "Alles ruhig"
    }
}
