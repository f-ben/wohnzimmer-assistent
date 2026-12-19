package de.wohnzimmer.assistent.daten

import java.net.URI
import java.net.URLDecoder

/** Inhalt des Kopplungs-QR-Codes aus dem Webinterface: `wohnzimmer://koppeln?u=<adresse>&c=<code>`. */
data class Kopplung(val adresse: String, val code: String)

object Kopplungslink {
    /** Liest den QR-Inhalt; null, wenn es kein Kopplungslink ist. */
    fun lesen(text: String): Kopplung? {
        val uri = try {
            URI(text.trim())
        } catch (e: Exception) {
            return null
        }
        if (uri.scheme != "wohnzimmer" || uri.host != "koppeln") return null
        val werte = (uri.rawQuery ?: "").split("&").mapNotNull { teil ->
            val i = teil.indexOf('=')
            if (i <= 0) null else teil.substring(0, i) to URLDecoder.decode(teil.substring(i + 1), "UTF-8")
        }.toMap()
        val adresse = adresseBereinigen(werte["u"] ?: return null) ?: return null
        val code = codeBereinigen(werte["c"] ?: return null) ?: return null
        return Kopplung(adresse, code)
    }

    /** „192.168.100.20:8080/“ → „http://192.168.100.20:8080“; null, wenn es keine Adresse sein kann. */
    fun adresseBereinigen(eingabe: String): String? {
        var a = eingabe.trim()
        if (a.isEmpty()) return null
        if (!a.startsWith("http://") && !a.startsWith("https://")) a = "http://$a"
        a = a.trimEnd('/')   // erst nach dem Schema kürzen: aus „http://“ allein darf nicht „http://http:“ werden
        val uri = try {
            URI(a)
        } catch (e: Exception) {
            return null
        }
        if (uri.host.isNullOrEmpty() || !uri.rawPath.isNullOrEmpty() || uri.rawQuery != null) return null
        return a
    }

    /** „483 920“ → „483920“; null, wenn es nicht genau 6 Ziffern sind. */
    fun codeBereinigen(eingabe: String): String? {
        val ziffern = eingabe.filter { it.isDigit() }
        return if (ziffern.length == 6 && eingabe.all { it.isDigit() || it.isWhitespace() || it == '-' }) ziffern else null
    }
}
