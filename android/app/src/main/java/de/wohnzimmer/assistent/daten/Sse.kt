package de.wohnzimmer.assistent.daten

import kotlinx.serialization.builtins.ListSerializer
import kotlinx.serialization.builtins.serializer
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive

/** Was der Pi beim Beantworten einer Frage schickt (siehe docs/WEBINTERFACE.md, /api/app/fragen). */
sealed interface FrageEreignis {
    /** Ein Stück der Antwort, sobald das Gehirn es geschrieben hat. */
    data class Stueck(val text: String) : FrageEreignis

    /** Antwort vollständig; [runden]/[restSekunden]: was der Pi noch im Gedächtnis hat (null: ältere Pi-Version). */
    data class Fertig(val antwort: String, val runden: Int? = null, val restSekunden: Int? = null) : FrageEreignis

    /** Fehler auf dem Pi (KI-Server weg o. Ä.) – Text ist für Menschen geschrieben. */
    data class Fehler(val meldung: String) : FrageEreignis

    /** Bilder zur Antwort (Bildersuche des Pi) – erscheinen unter dem Text. */
    data class Bilder(val bilder: List<Bild>) : FrageEreignis

    /** Videos zur Antwort – erscheinen als Karten unter dem Text. */
    data class Videos(val videos: List<Video>) : FrageEreignis

    /** Timer auf dem Handy stellen bzw. löschen (nur, wenn die Frage „handy_timer“ mitgeschickt hat). */
    data class Timer(val stellen: TimerNeu? = null, val loeschen: List<String> = emptyList()) : FrageEreignis
}

/** Liest Server-Sent Events Zeile für Zeile: „event: …“, „data: …“, Leerzeile = Ereignis fertig. */
class SseLeser {
    private var ereignis = "message"
    private val daten = StringBuilder()

    /** Nimmt eine Zeile (ohne Zeilenende); liefert ein Ereignis, wenn eins vollständig ist. */
    fun zeile(z: String): FrageEreignis? {
        when {
            z.isEmpty() -> return abschliessen()
            z.startsWith(":") -> Unit                                   // Kommentar
            z.startsWith("event:") -> ereignis = z.removePrefix("event:").trim()
            z.startsWith("data:") -> {
                if (daten.isNotEmpty()) daten.append('\n')
                daten.append(z.removePrefix("data:").removePrefix(" "))
            }
        }
        return null
    }

    private fun abschliessen(): FrageEreignis? {
        val art = ereignis
        val roh = daten.toString()
        ereignis = "message"
        daten.clear()
        if (roh.isEmpty()) return null
        val feld = { name: String ->
            try {
                Api.json.parseToJsonElement(roh).jsonObject[name]?.jsonPrimitive?.content
            } catch (e: Exception) {
                null
            }
        }
        return when (art) {
            "text" -> feld("text")?.let { FrageEreignis.Stueck(it) }
            "fertig" -> {
                val g = try {
                    Api.json.parseToJsonElement(roh).jsonObject["gedaechtnis"]?.jsonObject
                } catch (e: Exception) {
                    null
                }
                FrageEreignis.Fertig(
                    feld("antwort") ?: "",
                    g?.get("runden")?.jsonPrimitive?.content?.toIntOrNull(),
                    g?.get("rest_s")?.jsonPrimitive?.content?.toIntOrNull(),
                )
            }
            "fehler" -> FrageEreignis.Fehler(feld("fehler") ?: "Unbekannter Fehler auf dem Pi.")
            "bilder" -> try {
                val liste = Api.json.parseToJsonElement(roh).jsonObject["bilder"]
                liste?.let { Api.json.decodeFromJsonElement(ListSerializer(Bild.serializer()), it) }
                    ?.filter { it.bild.startsWith("http://") || it.bild.startsWith("https://") }
                    ?.takeIf { it.isNotEmpty() }?.let { FrageEreignis.Bilder(it) }
            } catch (e: Exception) {
                null
            }
            "videos" -> try {
                val liste = Api.json.parseToJsonElement(roh).jsonObject["videos"]
                liste?.let { Api.json.decodeFromJsonElement(ListSerializer(Video.serializer()), it) }
                    ?.filter { it.url.startsWith("http://") || it.url.startsWith("https://") }
                    ?.takeIf { it.isNotEmpty() }?.let { FrageEreignis.Videos(it) }
            } catch (e: Exception) {
                null
            }
            "timer" -> try {
                val o = Api.json.parseToJsonElement(roh).jsonObject
                val stellen = o["stellen"]?.let { Api.json.decodeFromJsonElement(TimerNeu.serializer(), it) }
                val loeschen = o["loeschen"]?.let { Api.json.decodeFromJsonElement(ListSerializer(String.serializer()), it) }
                    ?: emptyList()
                if (stellen == null && loeschen.isEmpty()) null else FrageEreignis.Timer(stellen, loeschen)
            } catch (e: Exception) {
                null
            }
            else -> null
        }
    }
}
