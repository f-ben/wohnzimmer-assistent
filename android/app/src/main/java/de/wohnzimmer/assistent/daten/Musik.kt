package de.wohnzimmer.assistent.daten

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

/** Ein Titel aus der Musiksammlung auf dem NAS (wie ihn der Pi liefert). */
@Serializable
data class MusikTitel(
    val pfad: String,
    val kuenstler: String = "",
    val album: String = "",
    val titel: String = "",
    val nummer: Int = 0,
    val dauer: Double = 0.0,
) {
    /** Ohne Tag: der Dateiname ohne Endung. */
    val anzeige: String get() = titel.ifBlank { pfad.substringAfterLast('/').substringBeforeLast('.') }
}

@Serializable
data class MusikBibliothek(val titel: Int = 0, val listen: Int = 0, val laeuft: Boolean = false, val gelesen: Int = 0,
                           val fehler: String = "")

/** GET /api/app/musik – und die Antwort auf jeden Befehl. zustand: spielt | pause | gestoppt | aus. */
@Serializable
data class MusikStatus(
    val eingerichtet: Boolean = true,
    val zustand: String = "aus",
    val name: String = "",
    val position: Int = 0,
    val anzahl: Int = 0,
    val lautstaerke: Int = 0,
    val titel: MusikTitel? = null,
    @SerialName("zeit_s") val zeitS: Double? = null,
    @SerialName("dauer_s") val dauerS: Double? = null,
    val bibliothek: MusikBibliothek? = null,
    /** Kurze Rückmeldung des Pi auf einen Befehl („Nächster Titel: …“). */
    val text: String = "",
) {
    val spielt: Boolean get() = zustand == "spielt"
    val hatTitel: Boolean get() = titel != null && zustand != "aus"
}

@Serializable
data class MusikKuenstler(val name: String, val titel: Int = 0)

@Serializable
data class MusikAlbum(val name: String, val kuenstler: String = "", val titel: Int = 0)

/** GET /api/app/musik/suche?q=… */
@Serializable
data class MusikSuche(
    val kuenstler: List<MusikKuenstler> = emptyList(),
    val alben: List<MusikAlbum> = emptyList(),
    val titel: List<MusikTitel> = emptyList(),
    val listen: List<String> = emptyList(),
) {
    val leer: Boolean get() = kuenstler.isEmpty() && alben.isEmpty() && titel.isEmpty() && listen.isEmpty()
}

/** POST /api/app/musik – genau eines davon: aktion (+wert), suche (+art), album/kuenstler, liste, pfade (+start). */
@Serializable
data class MusikBefehl(
    val aktion: String? = null,
    val wert: Int? = null,
    val suche: String? = null,
    val art: String? = null,
    val album: String? = null,
    val kuenstler: String? = null,
    val liste: String? = null,
    val pfade: List<String>? = null,
    val start: Int? = null,
    val name: String? = null,
)

data class MusikZustand(
    val status: MusikStatus? = null,
    val laedt: Boolean = false,
    val fehler: String? = null,
    val meldung: String? = null,
    val suche: String = "",
    val treffer: MusikSuche? = null,
    val sucht: Boolean = false,
    /** Während der Finger auf dem Regler ist: diese Lautstärke zeigen, nicht die vom Pi. */
    val lautstaerkeZiehen: Int? = null,
)

object MusikLogik {
    /** 185.4 → „3:05“, 3725 → „1:02:05“. */
    fun zeit(sekunden: Double?): String {
        val s = (sekunden ?: 0.0).toLong().coerceAtLeast(0)
        val h = s / 3600
        val m = (s % 3600) / 60
        val r = s % 60
        return if (h > 0) "%d:%02d:%02d".format(h, m, r) else "%d:%02d".format(m, r)
    }

    /** Unterzeile im Kopf. */
    fun unterzeile(z: MusikZustand, offline: Boolean): String {
        val s = z.status
        return when {
            offline -> "nur im Heimnetz"
            s == null -> if (z.laedt) "lädt …" else ""
            !s.eingerichtet -> "nicht eingerichtet"
            s.bibliothek?.laeuft == true -> "Sammlung wird eingelesen …"
            s.zustand == "spielt" -> "spielt · ${s.lautstaerke} %"
            s.zustand == "pause" -> "pausiert · ${s.lautstaerke} %"
            s.zustand == "gestoppt" -> "gestoppt"
            else -> s.bibliothek?.titel?.let { "$it Titel in der Sammlung" } ?: "bereit"
        }
    }

    /** „Titel 3 von 12 · Album X von Y“ */
    fun warteschlange(s: MusikStatus): String =
        listOfNotNull(
            if (s.anzahl > 1) "Titel ${s.position + 1} von ${s.anzahl}" else null,
            s.name.takeIf { it.isNotBlank() },
        ).joinToString(" · ")

    /** Ein Titel aus den Treffern: die ganze Trefferliste ab diesem Titel spielen. */
    fun titelBefehl(treffer: List<MusikTitel>, index: Int, suche: String): MusikBefehl =
        MusikBefehl(pfade = treffer.map { it.pfad }, start = index.coerceIn(0, (treffer.size - 1).coerceAtLeast(0)),
                    name = "Suche „${suche.trim()}“")
}

/**
 * Reiter „Musik“: hält den Zustand und spricht mit dem Pi. [api] liefert die aktuelle Verbindung (null = nicht
 * gekoppelt); [scope] nur für Tests – sonst der viewModelScope.
 */
class MusikModell(
    private var api: () -> Api? = { null },
    scope: CoroutineScope? = null,
) : ViewModel() {
    private val bereich: CoroutineScope = scope ?: viewModelScope
    private val _zustand = MutableStateFlow(MusikZustand())
    val zustand: StateFlow<MusikZustand> = _zustand.asStateFlow()
    private var suchJob: Job? = null

    fun verbinden(v: Verbindung) {
        api = { Api(v.adresse, v.schluessel) }
    }

    /** Zustand holen (der Bildschirm ruft das alle paar Sekunden, solange er sichtbar ist). */
    suspend fun laden() {
        val a = api() ?: return
        _zustand.update { it.copy(laedt = it.status == null) }
        try {
            val s = a.musik()
            _zustand.update { it.copy(status = s, laedt = false, fehler = null) }
        } catch (e: CancellationException) {
            throw e
        } catch (e: ApiFehler) {
            _zustand.update { it.copy(laedt = false, fehler = e.message) }
        }
    }

    fun senden(befehl: MusikBefehl) {
        val a = api() ?: return
        bereich.launch {
            try {
                val s = a.musikBefehl(befehl)
                _zustand.update { it.copy(status = s, fehler = null, meldung = s.text.ifBlank { null }, lautstaerkeZiehen = null) }
            } catch (e: CancellationException) {
                throw e
            } catch (e: ApiFehler) {
                _zustand.update { it.copy(fehler = e.message, lautstaerkeZiehen = null) }
            }
        }
    }

    fun aktion(aktion: String, wert: Int? = null) = senden(MusikBefehl(aktion = aktion, wert = wert))

    fun lautstaerkeZiehen(wert: Int) = _zustand.update { it.copy(lautstaerkeZiehen = wert.coerceIn(0, 100)) }

    fun lautstaerkeLoslassen() {
        _zustand.value.lautstaerkeZiehen?.let { aktion("lautstaerke", it) }
    }

    /** Tippen im Suchfeld: kurz warten, dann suchen (nicht bei jedem Buchstaben eine Anfrage). */
    fun sucheAendern(text: String) {
        _zustand.update { it.copy(suche = text) }
        suchJob?.cancel()
        if (text.isBlank()) {
            _zustand.update { it.copy(treffer = null, sucht = false) }
            return
        }
        val a = api() ?: return
        suchJob = bereich.launch {
            delay(SUCH_PAUSE_MS)
            _zustand.update { it.copy(sucht = true) }
            try {
                val t = a.musikSuche(text.trim())
                _zustand.update { if (it.suche == text) it.copy(treffer = t, sucht = false, fehler = null) else it }
            } catch (e: CancellationException) {
                throw e
            } catch (e: ApiFehler) {
                _zustand.update { it.copy(sucht = false, fehler = e.message) }
            }
        }
    }

    fun meldungWeg() = _zustand.update { it.copy(meldung = null, fehler = null) }

    companion object {
        const val SUCH_PAUSE_MS = 350L
        const val AKTUALISIEREN_MS = 2_000L
    }
}
