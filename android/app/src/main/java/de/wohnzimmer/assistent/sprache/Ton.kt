package de.wohnzimmer.assistent.sprache

/** Ein Stück gesprochener Ton: PCM, 16 bit, mono, immer ganze Abtastwerte. */
class TonStueck(val rate: Int, val pcm: ByteArray)

/** Teilt Bytes, wie sie aus dem Netz kommen, an Abtastwerten: Ein halber wartet auf das nächste Stück. */
class PcmLeser(private val rate: Int) {
    private var rest: Byte? = null

    fun stueck(puffer: ByteArray, laenge: Int): TonStueck? {
        val alles = (rest?.let { byteArrayOf(it) } ?: ByteArray(0)) + puffer.copyOf(laenge)
        val gerade = alles.size / 2 * 2
        rest = if (alles.size > gerade) alles.last() else null
        return if (gerade == 0) null else TonStueck(rate, alles.copyOf(gerade))
    }
}

/** Wohin [RemoteVorleser] spielt: auf dem Handy [HandyLautsprecher], in Tests ein Nachbau. */
interface TonAusgabe {
    /** Hinten anstellen; kehrt zurück, sobald das Stück im Puffer ist. */
    suspend fun schreiben(ton: TonStueck)

    /** Satz zu Ende: Auch ein sehr kurzer muss jetzt zu hören sein, selbst wenn der nächste noch dauert. */
    suspend fun satzEnde()

    /** Warten, bis alles gespielt ist. */
    suspend fun ausklingen()

    /** Sofort still (von jedem Thread). */
    fun stumm()

    fun freigeben()
}
