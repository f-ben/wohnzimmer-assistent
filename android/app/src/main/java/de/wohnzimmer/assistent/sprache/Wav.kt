package de.wohnzimmer.assistent.sprache

import java.nio.ByteBuffer
import java.nio.ByteOrder

/** WAV-Datei (PCM, 16 bit, mono) aus Abtastwerten – so, wie der Pi sie für „Remote“ erwartet (16 kHz). */
object Wav {
    const val RATE = 16_000

    fun bauen(pcm: ShortArray, rate: Int = RATE): ByteArray {
        val daten = pcm.size * 2
        val b = ByteBuffer.allocate(44 + daten).order(ByteOrder.LITTLE_ENDIAN)
        b.put("RIFF".toByteArray()).putInt(36 + daten).put("WAVE".toByteArray())
        b.put("fmt ".toByteArray()).putInt(16).putShort(1).putShort(1)      // PCM, mono
            .putInt(rate).putInt(rate * 2).putShort(2).putShort(16)          // Byterate, Blockgröße, Bits
        b.put("data".toByteArray()).putInt(daten)
        pcm.forEach { b.putShort(it) }
        return b.array()
    }

    /** Ton aus einer WAV-Datei (16 bit, mono) des Pi; null, wenn es keine ist. */
    fun lesen(wav: ByteArray): TonStueck? {
        if (wav.size < 12 || String(wav, 0, 4, Charsets.ISO_8859_1) != "RIFF") return null
        val b = ByteBuffer.wrap(wav).order(ByteOrder.LITTLE_ENDIAN)
        var rate = 0
        var ab = 12
        while (ab + 8 <= wav.size) {
            val art = String(wav, ab, 4, Charsets.ISO_8859_1)
            val laenge = b.getInt(ab + 4)
            if (laenge < 0) return null
            if (art == "fmt " && ab + 16 <= wav.size) rate = b.getInt(ab + 12)
            if (art == "data") {
                val bis = minOf(wav.size.toLong(), ab + 8L + laenge).toInt()
                return if (rate > 0) TonStueck(rate, wav.copyOfRange(ab + 8, ab + 8 + (bis - ab - 8) / 2 * 2)) else null
            }
            ab += 8 + laenge + laenge % 2
        }
        return null
    }
}
