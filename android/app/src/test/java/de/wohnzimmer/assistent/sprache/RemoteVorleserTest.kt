package de.wohnzimmer.assistent.sprache

import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.flow
import kotlinx.coroutines.flow.flowOf
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withTimeout
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

/** Merkt sich, was gespielt wurde; „|“ = Satzende. */
class NachbauAusgabe : TonAusgabe {
    val stand = MutableStateFlow("")
    val gespielt get() = stand.value
    @Volatile var stumm = false
    @Volatile var frei = false

    override suspend fun schreiben(ton: TonStueck) { stand.value += ton.pcm.decodeToString() }
    override suspend fun satzEnde() { stand.value += "|" }
    override suspend fun ausklingen() = Unit
    override fun stumm() { stumm = true }
    override fun freigeben() { frei = true }
}

class RemoteVorleserTest {
    private fun ton(s: String) = TonStueck(24_000, s.toByteArray())

    @Test
    fun spieltDenAnfangBevorDerSatzGanzDaIst() = runBlocking {
        val aus = NachbauAusgabe()
        val weiter = CompletableDeferred<Unit>()
        val v = RemoteVorleser({ _, _ -> }) { aus }
        v.beginnen(this, { flow { emit(ton("an")); weiter.await(); emit(ton("de")) } }) {}
        v.anhaengen("Ein langer Satz.")
        withTimeout(3_000) { aus.stand.first { it == "an" } }     // hängt, wenn erst der ganze Satz geholt wird
        assertTrue(v.spricht.value)
        weiter.complete(Unit)
        v.ende()
        withTimeout(3_000) { v.spricht.first { !it } }
        assertEquals("ande|", aus.gespielt)
        assertTrue(aus.frei)
    }

    @Test
    fun abDemFehlerSprichtDieHandyStimme() = runBlocking {
        val aus = NachbauAusgabe()
        val handy = mutableListOf<String>()
        val v = RemoteVorleser({ _, _ -> }) { aus }
        v.beginnen(this, { s -> if (s == "Zwei.") flow { error("weg") } else flowOf(ton(s)) }) { handy += it }
        listOf("Eins.", "Zwei.", "Drei.").forEach(v::anhaengen)
        v.ende()
        withTimeout(3_000) { v.spricht.first { !it } }
        assertEquals("Eins.||", aus.gespielt)
        assertEquals(listOf("Zwei.", "Drei."), handy)
    }

    @Test
    fun stoppMachtSofortStillUndGibtFrei() = runBlocking {
        val aus = NachbauAusgabe()
        val v = RemoteVorleser({ _, _ -> }) { aus }
        v.beginnen(this, { flow { emit(ton("an")); delay(60_000) } }) {}
        v.anhaengen("Hallo.")
        withTimeout(3_000) { aus.stand.first { it == "an" } }
        v.stopp()
        assertTrue(aus.stumm && !v.spricht.value)
        withTimeout(3_000) { while (!aus.frei) delay(5) }
    }

    @Test
    fun wavLesenUndHalbeAbtastwerte() {
        val t = Wav.lesen(Wav.bauen(shortArrayOf(1, -2), 22_050))!!
        assertEquals(22_050, t.rate)
        assertEquals(listOf<Byte>(1, 0, -2, -1), t.pcm.toList())
        assertEquals(null, Wav.lesen("kein WAV, nur Text".toByteArray()))
        val l = PcmLeser(16_000)
        assertEquals(null, l.stueck("a".toByteArray(), 1))
        assertEquals("abcd", l.stueck("bcdeXX".toByteArray(), 4)!!.pcm.decodeToString())
    }
}
