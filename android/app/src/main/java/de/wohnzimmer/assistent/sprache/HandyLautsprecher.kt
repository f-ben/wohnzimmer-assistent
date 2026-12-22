package de.wohnzimmer.assistent.sprache

import android.media.AudioAttributes
import android.media.AudioFormat
import android.media.AudioTrack
import android.util.Log
import kotlinx.coroutines.delay
import kotlin.math.max

/** Spielt Ton, während er noch ankommt (AudioTrack im Strom-Betrieb). Für eine Antwort; danach [freigeben]. */
class HandyLautsprecher : TonAusgabe {
    @Volatile
    private var spur: AudioTrack? = null

    @Volatile
    private var still = false
    private var rate = 0
    private var puffer = 0          // Bytes; Android beginnt erst zu spielen, wenn so viel da ist
    private var geschrieben = 0L    // Bytes auf der jetzigen Spur
    private var imSatz = 0L

    override suspend fun schreiben(ton: TonStueck) {
        if (still || ton.pcm.isEmpty()) return
        if (spur != null && rate != ton.rate) {     // andere Stimme, z. B. Piper als Reserve
            ausklingen()
            freigeben()
        }
        if (!hinein(ton.pcm, ton.rate)) {
            Log.w("HandyLautsprecher", "Audiospur verloren – neue Spur")
            freigeben()
            hinein(ton.pcm, ton.rate)
        }
    }

    private suspend fun hinein(pcm: ByteArray, rate: Int): Boolean {
        val s = spur ?: neueSpur(rate)
        var ab = 0
        while (ab < pcm.size && !still) {
            // Nicht blockierend, damit „Stopp“ sofort greift
            val n = s.write(pcm, ab, pcm.size - ab, AudioTrack.WRITE_NON_BLOCKING)
            if (n < 0) return false
            ab += n
            geschrieben += n
            imSatz += n
            if (ab < pcm.size) delay(WARTEN_MS)
        }
        return true
    }

    private fun neueSpur(rate: Int): AudioTrack {
        val min = AudioTrack.getMinBufferSize(rate, AudioFormat.CHANNEL_OUT_MONO, AudioFormat.ENCODING_PCM_16BIT)
        val s = AudioTrack.Builder()
            .setAudioAttributes(AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_ASSISTANT)
                .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH).build())
            .setAudioFormat(AudioFormat.Builder().setSampleRate(rate).setEncoding(AudioFormat.ENCODING_PCM_16BIT)
                .setChannelMask(AudioFormat.CHANNEL_OUT_MONO).build())
            .setTransferMode(AudioTrack.MODE_STREAM)
            .setBufferSizeInBytes(max(min, rate * 2 * PUFFER_MS / 1000))
            .build()
        this.rate = rate
        puffer = s.bufferSizeInFrames * 2
        geschrieben = 0
        imSatz = 0
        spur = s
        s.play()
        return s
    }

    override suspend fun satzEnde() {
        val fehlt = puffer - imSatz
        if (spur != null && imSatz > 0 && fehlt > 0) hinein(ByteArray(fehlt.toInt()), rate)
        imSatz = 0
    }

    override suspend fun ausklingen() {
        val s = spur ?: return
        val ziel = geschrieben / 2
        // Obergrenze, falls die Spur hängt: mehr als der Puffer kann nicht mehr ausstehen
        var uebrig = puffer / 2 * 1000L / rate + 1000
        while (!still && uebrig > 0 && (s.playbackHeadPosition.toLong() and 0xFFFFFFFFL) < ziel) {
            delay(WARTEN_MS)
            uebrig -= WARTEN_MS
        }
        if (!still) delay(NACHLAUF_MS)      // was schon beim Lautsprecher bzw. Kopfhörer unterwegs ist
    }

    override fun stumm() {
        still = true
        spur?.let { runCatching { it.pause(); it.flush() } }
    }

    override fun freigeben() {
        spur?.let { runCatching { it.release() } }
        spur = null
    }

    private companion object {
        const val PUFFER_MS = 200
        const val WARTEN_MS = 10L
        const val NACHLAUF_MS = 200L
    }
}
