package de.wohnzimmer.assistent.sprache

import kotlin.math.log10
import kotlin.math.max
import kotlin.math.min
import kotlin.math.sqrt

/**
 * Erkennt bei der Aufnahme „Remote“, wann jemand fertig gesprochen hat – ähnlich wie die Aufnahme im Wohnzimmer:
 * Sprache = Pegel deutlich über dem Grundrauschen; fertig nach [stilleMs] Stille, aber erst nach mindestens
 * [minSpracheMs] Sprache. Ohne Sprache endet die Aufnahme nach [ohneSpracheMs], spätestens nach [maxMs].
 */
class SprachEnde(
    private val stilleMs: Int = 1200,
    private val minSpracheMs: Int = 300,
    private val ohneSpracheMs: Int = 6000,
    private val maxMs: Int = 30_000,
) {
    enum class Stand { WEITER, FERTIG, NICHTS_GEHOERT }

    private var zeit = 0
    private var sprache = 0
    private var stille = 0
    private var rauschen = -60.0
    private var eingeschwungen = false

    /** Ein Stück Aufnahme mit [db] (dBFS) und [ms] Länge auswerten. */
    fun weiter(db: Double, ms: Int): Stand {
        zeit += ms
        if (!eingeschwungen) {          // die ersten 300 ms: Grundrauschen messen (leisestes Stück)
            rauschen = if (zeit <= ms) db else min(rauschen, db)
            if (zeit >= 300) eingeschwungen = true
            return Stand.WEITER
        }
        val schwelle = max(-50.0, rauschen + 10)
        if (db > schwelle) {
            sprache += ms
            stille = 0
        } else {
            stille += ms
            if (sprache < minSpracheMs) rauschen = 0.95 * rauschen + 0.05 * db   // langsam nachführen
        }
        return when {
            sprache >= minSpracheMs && stille >= stilleMs -> Stand.FERTIG
            zeit >= maxMs -> if (sprache >= minSpracheMs) Stand.FERTIG else Stand.NICHTS_GEHOERT
            sprache < minSpracheMs && zeit >= ohneSpracheMs -> Stand.NICHTS_GEHOERT
            else -> Stand.WEITER
        }
    }

    companion object {
        /** Pegel eines Stücks in dBFS (0 = Vollaussteuerung). */
        fun pegel(pcm: ShortArray, anzahl: Int = pcm.size): Double {
            if (anzahl == 0) return -90.0
            var summe = 0.0
            for (i in 0 until anzahl) summe += pcm[i].toDouble() * pcm[i]
            val rms = sqrt(summe / anzahl) / 32768.0
            return if (rms <= 0) -90.0 else max(-90.0, 20 * log10(rms))
        }
    }
}
