package de.wohnzimmer.assistent.sprache

import android.util.Log
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/**
 * Sprachausgabe „Remote“: Der Pi spricht mit seiner Stimme (Piper, Phonon … wie im Wohnzimmer), das Handy spielt ab.
 * Der Ton kommt in Stücken und läuft sofort los, nicht erst, wenn der ganze Satz da ist (bei langen Sätzen gut 3 s).
 * Satz für Satz, der nächste wird schon geholt, während der aktuelle läuft.
 * Sätze lassen sich nachreichen ([anhaengen]), während die Antwort noch entsteht; [ende] sagt, dass nichts mehr kommt.
 */
class RemoteVorleser(
    private val warnen: (String, Throwable) -> Unit = { text, e -> Log.w("RemoteVorleser", text, e) },
    private val neueAusgabe: () -> TonAusgabe = { HandyLautsprecher() },
) {
    private var job: Job? = null
    private var ausgabe: TonAusgabe? = null
    private var saetze: Channel<String>? = null

    /** Vorlesen läuft (oder wartet auf den nächsten Satz) – so lange bleibt der Bildschirm an. */
    private val _spricht = MutableStateFlow(false)
    val spricht: StateFlow<Boolean> = _spricht.asStateFlow()

    /**
     * [holen] liefert den Ton zu einem Satz in Stücken; [nochmal] entscheidet nach einem Fehler, ob der Satz ein zweites
     * Mal geholt wird (schon Gespieltes wird übersprungen). [beiFehler] bekommt jeden Satz ab dem ersten, der nicht ging.
     */
    fun beginnen(
        scope: CoroutineScope, holen: (String) -> Flow<TonStueck>, nochmal: suspend (Exception) -> Boolean = { false },
        beiFehler: (String) -> Unit,
    ) {
        stopp()
        val eingang = Channel<String>(Channel.UNLIMITED).also { saetze = it }
        val lautsprecher = neueAusgabe().also { ausgabe = it }
        val toene = Channel<Channel<TonStueck>>(1)   // höchstens ein Satz im Voraus geholt
        _spricht.value = true
        val neu = scope.launch {
            var fehlerAb: String? = null
            val holer = launch {
                var aktuell: String? = null
                try {
                    for (satz in eingang) {
                        aktuell = satz
                        val stuecke = Channel<TonStueck>(Channel.UNLIMITED)
                        try {
                            toene.send(stuecke)     // vor dem Holen: das erste Stück soll sofort spielen
                            satzHolen(satz, stuecke, holen, nochmal)
                        } finally {
                            stuecke.close()
                        }
                        aktuell = null
                    }
                } catch (e: CancellationException) {
                    throw e
                } catch (e: Exception) {
                    warnen("Pi-Stimme nicht verfügbar – Rest mit der Handy-Stimme", e)
                    fehlerAb = aktuell
                } finally {
                    toene.close()
                }
            }
            try {
                withContext(Dispatchers.Default) {      // nicht im Oberflächen-Thread, sonst stockt der Ton beim Zeichnen
                    for (stuecke in toene) {
                        for (ton in stuecke) lautsprecher.schreiben(ton)
                        lautsprecher.satzEnde()
                    }
                    lautsprecher.ausklingen()
                }
            } finally {
                lautsprecher.freigeben()
            }
            holer.join()
            fehlerAb?.let { erster ->
                beiFehler(erster)
                for (satz in eingang) beiFehler(satz)   // was danach noch kommt, auch mit der Handy-Stimme
            }
        }
        job = neu
        neu.invokeOnCompletion { if (job === neu) _spricht.value = false }   // nicht, wenn schon die nächste läuft
    }

    private suspend fun satzHolen(
        satz: String, ziel: Channel<TonStueck>, holen: (String) -> Flow<TonStueck>, nochmal: suspend (Exception) -> Boolean,
    ) {
        var da = 0          // Bytes, die schon beim Lautsprecher sind
        suspend fun versuch() {
            var weg = da
            holen(satz).collect { ton ->
                val ab = minOf(weg, ton.pcm.size)
                weg -= ab
                if (ab < ton.pcm.size) {
                    ziel.send(if (ab == 0) ton else TonStueck(ton.rate, ton.pcm.copyOfRange(ab, ton.pcm.size)))
                    da += ton.pcm.size - ab
                }
            }
        }
        try {
            versuch()
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            if (!nochmal(e)) throw e
            versuch()
        }
    }

    fun anhaengen(satz: String) {
        val sauber = Saetze.ohneEmojis(satz)
        if (sauber.isNotEmpty()) saetze?.trySend(sauber)
    }

    fun ende() {
        saetze?.close()
    }

    fun stopp() {
        saetze?.close()
        saetze = null
        ausgabe?.stumm()
        ausgabe = null
        job?.cancel()
        job = null
        _spricht.value = false
    }
}

/** Text in Sätze teilen, kurze Stücke zusammenlegen – damit der Pi früh anfangen kann und nicht stockt. */
object Saetze {
    // Wie EMOJIS in assistent/sprechen.py: Bildzeichen samt Leerzeichen davor, Hautton-, Verbinde- und Tastenzeichen
    private val EMOJIS = Regex("\\s*[\\x{1F000}-\\x{1FAFF}\\x{2300}-\\x{23FF}\\x{2600}-\\x{27BF}\\x{2B00}-\\x{2BFF}" +
        "\\x{200D}\\x{20E3}\\x{FE0E}\\x{FE0F}\\x{E0020}-\\x{E007F}]+")

    /** Emojis weglassen, sie werden sonst mit Namen vorgelesen. Leer, wenn danach nichts zu sprechen bleibt. */
    fun ohneEmojis(text: String): String =
        text.replace(EMOJIS, "").trim().takeIf { t -> t.any { it.isLetterOrDigit() } } ?: ""

    fun teilen(text: String, min: Int = 25, max: Int = 300): List<String> {
        val roh = text.replace(Regex("[*_#`]"), "").replace(Regex("\\s+"), " ").trim()
        if (roh.isEmpty()) return emptyList()
        val teile = Regex("(?<=[.!?…])\\s+(?=\\S)").split(roh).map { it.trim() }.filter { it.isNotEmpty() }
        val aus = mutableListOf<String>()
        for (t in teile) {
            if (aus.isNotEmpty() && (aus.last().length < min || t.length < min / 2) && aus.last().length + t.length + 1 <= max) {
                aus[aus.size - 1] = aus.last() + " " + t
            } else {
                aus += t.take(max)
            }
        }
        return aus
    }
}
