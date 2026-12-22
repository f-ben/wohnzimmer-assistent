package de.wohnzimmer.assistent.daten

/** Ist der Pi gerade erreichbar? */
enum class Netz { PRUEFT, ONLINE, VERBINDET, OFFLINE }

/**
 * Ablauf aus dem Plan (docs/ANDROID_APP.md, „VPN automatisch“) – ohne Android, damit er sich testen lässt:
 * 0. Hat das Handy gerade gar kein Netz (WLAN wacht nach langer Pause erst auf), bis 10 s darauf warten.
 * 1. Pi fragen (3 s). Antwort → online. Sonst kurz warten und noch einmal: Nach längerer Pause mit ausgeschaltetem
 *    Bildschirm wacht das WLAN erst auf – früher hieß es dann sofort „nicht erreichbar“.
 * 2. Keine Antwort und „VPN automatisch“ → WireGuard-Tunnel einschalten, bis 10 s lang jede Sekunde erneut fragen.
 * 3. Immer noch nichts → offline.
 *
 * Der Einschaltbefehl geht bei jedem Fehlversuch neu raus – auch wenn die App den Tunnel schon einmal eingeschaltet
 * hat. Früher wurde er dann übersprungen: Kam der erste Befehl nicht an (WireGuard noch nicht gestartet) oder hatte
 * jemand den Tunnel von Hand ausgeschaltet, blieb die App für immer offline (Punkt 9). Für WireGuard ist „an“ bei
 * einem laufenden Tunnel harmlos.
 */
class Verbindungswaechter(
    private val erreichbar: suspend () -> Boolean,
    /** Tunnel einschalten; true = Befehl ging raus (WireGuard da und erlaubt). */
    private val tunnelAn: () -> Boolean,
    private val warten: suspend (Long) -> Unit,
    /** Hat das Handy überhaupt ein Netz (WLAN, Mobilfunk)? */
    private val netzDa: () -> Boolean = { true },
) {
    data class Ergebnis(val online: Boolean, val tunnelEingeschaltet: Boolean)

    suspend fun pruefen(autoVpn: Boolean): Ergebnis {
        // Ohne Netz scheitert jeder Versuch sofort – die Wiederholungen wären vorbei, bevor das WLAN steht
        var gewartet = 0L
        while (!netzDa() && gewartet < NETZ_WARTEN_MS) {
            warten(NETZ_SCHRITT_MS)
            gewartet += NETZ_SCHRITT_MS
        }
        if (erreichbar()) return Ergebnis(online = true, tunnelEingeschaltet = false)
        repeat(if (autoVpn) NEU_VOR_TUNNEL else NEU_OHNE_TUNNEL) {
            warten(1_000)
            if (erreichbar()) return Ergebnis(online = true, tunnelEingeschaltet = false)
        }
        if (!autoVpn || !tunnelAn()) return Ergebnis(online = false, tunnelEingeschaltet = false)
        repeat(VERSUCHE_MIT_TUNNEL) {
            warten(1_000)
            if (erreichbar()) return Ergebnis(online = true, tunnelEingeschaltet = true)
        }
        return Ergebnis(online = false, tunnelEingeschaltet = true)
    }

    companion object {
        const val NETZ_WARTEN_MS = 10_000L
        private const val NETZ_SCHRITT_MS = 250L
        /** So oft noch einmal fragen, bevor der Tunnel eingeschaltet wird … */
        const val NEU_VOR_TUNNEL = 1
        /** … bzw. ohne „VPN automatisch“, bevor die App offline geht. */
        const val NEU_OHNE_TUNNEL = 3
        /** WireGuard braucht kalt gestartet (Prozess, Handshake) gern mehr als 5 s. */
        const val VERSUCHE_MIT_TUNNEL = 10
        /** So oft wird es offline von selbst wieder versucht. */
        const val NEU_VERSUCHEN_MS = 30_000L
    }
}
