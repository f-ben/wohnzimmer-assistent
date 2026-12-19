package de.wohnzimmer.assistent.sprache

import android.annotation.SuppressLint
import android.media.AudioFormat
import android.media.AudioRecord
import android.media.MediaRecorder
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.isActive
import kotlinx.coroutines.withContext
import java.io.ByteArrayOutputStream
import java.nio.ByteBuffer
import java.nio.ByteOrder
import kotlin.coroutines.coroutineContext

/** Aufnahme für „Remote“: 16 kHz mono, endet von selbst nach einer Sprechpause (oder per [stopp]). */
class Aufnahme {
    @Volatile
    private var anhalten = false

    /** Aufnahme von Hand beenden (Mikro-Knopf noch einmal gedrückt). */
    fun stopp() {
        anhalten = true
    }

    /** Nimmt auf, bis fertig gesprochen wurde; null, wenn nichts zu hören war. Braucht RECORD_AUDIO. */
    @SuppressLint("MissingPermission")
    suspend fun aufnehmen(beiPegel: (Double) -> Unit = {}): ByteArray? = withContext(Dispatchers.IO) {
        anhalten = false
        val stueck = Wav.RATE / 1000 * 80                     // 80 ms wie im Wohnzimmer
        val puffer = maxOf(AudioRecord.getMinBufferSize(Wav.RATE, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT), stueck * 4)
        val rec = AudioRecord(MediaRecorder.AudioSource.VOICE_RECOGNITION, Wav.RATE, AudioFormat.CHANNEL_IN_MONO,
            AudioFormat.ENCODING_PCM_16BIT, puffer)
        if (rec.state != AudioRecord.STATE_INITIALIZED) {
            rec.release()
            throw IllegalStateException("Mikrofon nicht verfügbar")
        }
        val alles = ByteArrayOutputStream()
        val ende = SprachEnde()
        var gehoert = true
        try {
            rec.startRecording()
            val pcm = ShortArray(stueck)
            while (coroutineContext.isActive && !anhalten) {
                val n = rec.read(pcm, 0, pcm.size)
                if (n <= 0) continue
                val bytes = ByteBuffer.allocate(n * 2).order(ByteOrder.LITTLE_ENDIAN)
                for (i in 0 until n) bytes.putShort(pcm[i])
                alles.write(bytes.array())
                val db = SprachEnde.pegel(pcm, n)
                beiPegel(db)
                when (ende.weiter(db, n * 1000 / Wav.RATE)) {
                    SprachEnde.Stand.WEITER -> Unit
                    SprachEnde.Stand.FERTIG -> break
                    SprachEnde.Stand.NICHTS_GEHOERT -> { gehoert = false; break }
                }
            }
        } finally {
            rec.stop()
            rec.release()
        }
        if (!gehoert) return@withContext null
        val roh = alles.toByteArray()
        val samples = ShortArray(roh.size / 2)
        ByteBuffer.wrap(roh).order(ByteOrder.LITTLE_ENDIAN).asShortBuffer().get(samples)
        Wav.bauen(samples)
    }
}
