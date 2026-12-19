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
}
