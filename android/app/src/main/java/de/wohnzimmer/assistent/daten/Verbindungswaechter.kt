package de.wohnzimmer.assistent.daten

/** Ist der Pi gerade erreichbar? */
enum class Netz { PRUEFT, ONLINE, VERBINDET, OFFLINE }

/**
 * Ablauf aus dem Plan (docs/ANDROID_APP.md, „VPN automatisch“) – ohne Android, damit er sich testen lässt:
 * 1. Pi fragen (3 s). Antwort → online.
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
) {
    data class Ergebnis(val online: Boolean, val tunnelEingeschaltet: Boolean)

    suspend fun pruefen(autoVpn: Boolean): Ergebnis {
        if (erreichbar()) return Ergebnis(online = true, tunnelEingeschaltet = false)
        if (!autoVpn || !tunnelAn()) return Ergebnis(online = false, tunnelEingeschaltet = false)
        repeat(VERSUCHE_MIT_TUNNEL) {
            warten(1_000)
            if (erreichbar()) return Ergebnis(online = true, tunnelEingeschaltet = true)
        }
        return Ergebnis(online = false, tunnelEingeschaltet = true)
    }

    companion object {
        /** WireGuard braucht kalt gestartet (Prozess, Handshake) gern mehr als 5 s. */
        const val VERSUCHE_MIT_TUNNEL = 10
        /** So oft wird es offline von selbst wieder versucht. */
        const val NEU_VERSUCHEN_MS = 30_000L
    }
}
