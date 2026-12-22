package de.wohnzimmer.assistent.sprache

import android.content.Context
import android.media.AudioAttributes
import android.media.MediaPlayer
import android.util.Log
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch
import kotlinx.coroutines.suspendCancellableCoroutine
import java.io.File
import kotlin.coroutines.resume

/**
 * Sprachausgabe „Remote“: Der Pi spricht mit seiner Stimme (Piper, Phonon … wie im Wohnzimmer), das Handy spielt ab.
 * Satz für Satz, der nächste wird schon geholt, während der aktuelle läuft – so beginnt die Ausgabe früh.
 * Sätze lassen sich nachreichen ([anhaengen]), während die Antwort noch entsteht; [ende] sagt, dass nichts mehr kommt.
 */
class RemoteVorleser(private val context: Context) {
    private var job: Job? = null
    private var spieler: MediaPlayer? = null
    private var saetze: Channel<String>? = null

    /** Vorlesen läuft (oder wartet auf den nächsten Satz) – so lange bleibt der Bildschirm an. */
    private val _spricht = MutableStateFlow(false)
    val spricht: StateFlow<Boolean> = _spricht.asStateFlow()

    /** [holen] liefert das WAV zu einem Satz; [beiFehler] bekommt jeden Satz ab dem ersten, der nicht ging. */
    fun beginnen(scope: CoroutineScope, holen: suspend (String) -> ByteArray, beiFehler: (String) -> Unit) {
        stopp()
        val eingang = Channel<String>(Channel.UNLIMITED).also { saetze = it }
        val toene = Channel<ByteArray>(1)   // höchstens ein Satz im Voraus geholt
        _spricht.value = true
        val neu = scope.launch {
            var fehlerAb: String? = null
            val holer = launch {
                var aktuell: String? = null
                try {
                    for (satz in eingang) {
                        aktuell = satz
                        toene.send(holen(satz))
                        aktuell = null
                    }
                } catch (e: CancellationException) {
                    throw e
                } catch (e: Exception) {
                    Log.w("RemoteVorleser", "Pi-Stimme nicht verfügbar – Rest mit der Handy-Stimme", e)
                    fehlerAb = aktuell
                } finally {
                    toene.close()
                }
            }
            var nr = 0
            for (wav in toene) abspielen(wav, nr++)
            holer.join()
            fehlerAb?.let { erster ->
                beiFehler(erster)
                for (satz in eingang) beiFehler(satz)   // was danach noch kommt, auch mit der Handy-Stimme
            }
        }
        job = neu
        neu.invokeOnCompletion { if (job === neu) _spricht.value = false }   // nicht, wenn schon die nächste läuft
    }

    fun anhaengen(satz: String) {
        if (satz.isNotBlank()) saetze?.trySend(satz)
    }

    fun ende() {
        saetze?.close()
    }

    /** Ganze Antwort auf einmal (wenn nicht schon beim Entstehen vorgelesen wird). */
    fun sprechen(scope: CoroutineScope, text: String, holen: suspend (String) -> ByteArray, beiFehler: (String) -> Unit) {
        val teile = Saetze.teilen(text)
        if (teile.isEmpty()) return
        beginnen(scope, holen, beiFehler)
        teile.forEach(::anhaengen)
        ende()
    }

    private suspend fun abspielen(wav: ByteArray, nr: Int) {
        val datei = File(context.cacheDir, "vorlesen_${nr % 2}.wav").apply { writeBytes(wav) }
        suspendCancellableCoroutine { weiter ->
            val p = MediaPlayer()
            spieler = p
            p.setAudioAttributes(AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_ASSISTANT)
                .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH).build())
            p.setDataSource(datei.absolutePath)
            p.setOnCompletionListener { it.release(); if (spieler === it) spieler = null; if (weiter.isActive) weiter.resume(Unit) }
            p.setOnErrorListener { mp, _, _ -> mp.release(); if (weiter.isActive) weiter.resume(Unit); true }
            weiter.invokeOnCancellation { runCatching { p.stop(); p.release() } }
            p.prepare()
            p.start()
        }
    }

    fun stopp() {
        saetze?.close()
        saetze = null
        job?.cancel()
        job = null
        _spricht.value = false
        spieler?.let { runCatching { it.stop(); it.release() } }
        spieler = null
    }
}

/** Text in Sätze teilen, kurze Stücke zusammenlegen – damit der Pi früh anfangen kann und nicht stockt. */
object Saetze {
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
