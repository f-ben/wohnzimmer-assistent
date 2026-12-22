package de.wohnzimmer.assistent

import android.app.Application
import android.net.ConnectivityManager
import android.net.Uri
import android.os.Build
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.DefaultLifecycleObserver
import androidx.lifecycle.LifecycleOwner
import androidx.lifecycle.ProcessLifecycleOwner
import androidx.lifecycle.viewModelScope
import de.wohnzimmer.assistent.daten.Abgleich
import de.wohnzimmer.assistent.daten.Aenderung
import de.wohnzimmer.assistent.daten.Netz
import de.wohnzimmer.assistent.daten.Verbindungswaechter
import de.wohnzimmer.assistent.netz.Aufraeumen
import de.wohnzimmer.assistent.netz.WireGuard
import de.wohnzimmer.assistent.timer.TimerWecker
import de.wohnzimmer.assistent.widget.EinkaufWidget
import de.wohnzimmer.assistent.daten.Api
import de.wohnzimmer.assistent.daten.KiModellZustand
import de.wohnzimmer.assistent.daten.Befehl
import de.wohnzimmer.assistent.daten.BefehleLogik
import de.wohnzimmer.assistent.daten.BefehleZustand
import de.wohnzimmer.assistent.daten.Zuletzt
import de.wohnzimmer.assistent.daten.ApiFehler
import de.wohnzimmer.assistent.daten.EinkaufLogik
import de.wohnzimmer.assistent.daten.EinkaufZustand
import de.wohnzimmer.assistent.daten.Kopplungslink
import de.wohnzimmer.assistent.daten.FrageEreignis
import de.wohnzimmer.assistent.daten.Anhang
import de.wohnzimmer.assistent.daten.AnhangFehler
import de.wohnzimmer.assistent.daten.AnhangSpeicher
import de.wohnzimmer.assistent.daten.Speicher
import de.wohnzimmer.assistent.daten.anhangDateien
import de.wohnzimmer.assistent.daten.mitWiederholung
import de.wohnzimmer.assistent.daten.UnterhaltungLogik
import de.wohnzimmer.assistent.daten.UnterhaltungZustand
import de.wohnzimmer.assistent.daten.Verbindung
import de.wohnzimmer.assistent.daten.Vorlieben
import de.wohnzimmer.assistent.sprache.AndroidErkennung
import de.wohnzimmer.assistent.sprache.Aufnahme
import de.wohnzimmer.assistent.sprache.RemoteVorleser
import de.wohnzimmer.assistent.sprache.Saetze
import de.wohnzimmer.assistent.sprache.SatzStrom
import de.wohnzimmer.assistent.sprache.Sprachausgabe
import de.wohnzimmer.assistent.sprache.Spracheingabe
import de.wohnzimmer.assistent.sprache.Vorleser
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.combine
import kotlinx.coroutines.flow.distinctUntilChanged
import kotlinx.coroutines.flow.filter
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.flow.stateIn
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withTimeoutOrNull

sealed interface Zugang {
    data object Laden : Zugang
    data object Ungekoppelt : Zugang
    data class Gekoppelt(val verbindung: Verbindung) : Zugang
}

data class KoppelnZustand(
    val adresse: String = "http://",
    val code: String = "",
    val geraetename: String = "",
    val laeuft: Boolean = false,
    val fehler: String? = null,
)

data class EinstellungenZustand(
    val prueft: Boolean = false,
    val meldung: String? = null,
    val fehler: Boolean = false,
)

/** „Log anzeigen“ in den Einstellungen: Log des Pi, [suche] filtert auf dem Pi. */
data class LogZustand(val laedt: Boolean = false, val text: String? = null, val fehler: String? = null, val suche: String = "")

/** Wohin das Gesprochene geht: als Frage an den Assistenten oder ins Eingabefeld der Einkaufsliste. */
enum class Ziel { FRAGE, EINKAUF }

/**
 * Verbindung zum Pi. [naechsterVersuch]: wann es offline von selbst wieder versucht wird (System-Millisekunden).
 * [wgInstalliert]/[wgErlaubt]: WireGuard-App vorhanden bzw. darf von uns gesteuert werden.
 */
data class NetzZustand(
    val netz: Netz = Netz.PRUEFT,
    val naechsterVersuch: Long = 0,
    val wgInstalliert: Boolean = false,
    val wgErlaubt: Boolean = false,
    val tunnelVonApp: Boolean = false,
) {
    val offline: Boolean get() = netz == Netz.OFFLINE || netz == Netz.VERBINDET
}

/** Kopfzeile: „Wohnzimmer · bereit“; [erreichbar] null = noch unbekannt. */
data class Kopfzeile(val text: String = "", val erreichbar: Boolean? = null)

class AppModell(app: Application) : AndroidViewModel(app) {
    private val speicher = Speicher(app)

    /** Kopien der Anhänge im App-Ordner (Vorschau, Öffnen, „Speicher freigeben“). */
    val anhangSpeicher = AnhangSpeicher(app)

    /** Gewählt, noch nicht gesendet: Vorschau über dem Eingabefeld. */
    private val _anhaenge = MutableStateFlow<List<Anhang>>(emptyList())
    val anhaenge: StateFlow<List<Anhang>> = _anhaenge.asStateFlow()

    /** Größe des Anhang-Ordners in Bytes (Einstellungen). */
    private val _anhangBytes = MutableStateFlow(0L)
    val anhangBytes: StateFlow<Long> = _anhangBytes.asStateFlow()

    private val _zugang = MutableStateFlow<Zugang>(Zugang.Laden)
    val zugang: StateFlow<Zugang> = _zugang.asStateFlow()

    private val _koppeln = MutableStateFlow(KoppelnZustand(geraetename = geraetename()))
    val koppeln: StateFlow<KoppelnZustand> = _koppeln.asStateFlow()

    private val _einkauf = MutableStateFlow(EinkaufZustand())
    val einkauf: StateFlow<EinkaufZustand> = _einkauf.asStateFlow()

    private val _einstellungen = MutableStateFlow(EinstellungenZustand())
    val einstellungen: StateFlow<EinstellungenZustand> = _einstellungen.asStateFlow()

    private val _unterhaltung = MutableStateFlow(UnterhaltungZustand())
    val unterhaltung: StateFlow<UnterhaltungZustand> = _unterhaltung.asStateFlow()

    private val _kopfzeile = MutableStateFlow(Kopfzeile())
    val kopfzeile: StateFlow<Kopfzeile> = _kopfzeile.asStateFlow()

    val vorlieben: StateFlow<Vorlieben> = speicher.vorlieben.stateIn(viewModelScope, SharingStarted.Eagerly, Vorlieben())

    private val _befehle = MutableStateFlow(BefehleZustand())
    val befehle: StateFlow<BefehleZustand> = _befehle.asStateFlow()

    /** Wird hochgezählt, wenn die Unterhaltung nach vorne soll (als Standard-Assistent gestartet). */
    private val _unterhaltungZeigen = MutableStateFlow(0L)
    val unterhaltungZeigen: StateFlow<Long> = _unterhaltungZeigen.asStateFlow()

    /** Erste Nachricht, die über dem Sperrbildschirm sichtbar ist (UnterhaltungLogik.beiGesperrt); null = keine. */
    private val _gesperrtAb = MutableStateFlow<Long?>(null)
    val gesperrtAb: StateFlow<Long?> = _gesperrtAb.asStateFlow()

    /** Der gespeicherte Verlauf ist da – vorher würde er eine neue Frage überschreiben (Kaltstart als Assistent). */
    private val verlaufGeladen = CompletableDeferred<Unit>()

    /** Ein/Aus-Taste gedrückt gehalten: Unterhaltung zeigen und (wenn möglich) gleich zuhören. */
    fun alsAssistentGestartet(zuhoeren: Boolean) {
        _unterhaltungZeigen.value = _unterhaltungZeigen.value + 1
        _gesperrtAb.value = null
        viewModelScope.launch {
            verlaufGeladen.await()
            _gesperrtAb.value = _unterhaltung.value.naechsteId
            if (!zuhoeren) return@launch
            // Kaltstart: erst abwarten, ob die App gekoppelt ist (Zugang wird gerade geladen)
            if (zugang.first { it !is Zugang.Laden } !is Zugang.Gekoppelt) return@launch
            if (_unterhaltung.value.hoert || _unterhaltung.value.antwortLaeuft) return@launch
            // Offline geht nur die Android-Erkennung – mit „Remote“ erkennt der Pi. „Offline“ kann aber der alte Stand
            // von vor der Pause sein: erst neu prüfen
            if (_netz.value.offline && vorlieben.value.spracheingabe == Spracheingabe.REMOTE && !verbindungAbwarten()) {
                _unterhaltung.update { it.copy(hinweis = "Der Pi ist nicht erreichbar.") }
                return@launch
            }
            zuhoeren(Ziel.FRAGE)
        }
    }

    /** Wird hochgezählt, wenn „Befehle“ nach vorne soll (Überschrift des Schnellzugriff-Widgets angetippt). */
    private val _befehleZeigen = MutableStateFlow(0L)
    val befehleZeigen: StateFlow<Long> = _befehleZeigen.asStateFlow()

    fun befehleNachVorne() {
        _befehleZeigen.value = _befehleZeigen.value + 1
    }

    /** Wird hochgezählt, wenn die Einkaufsliste nach vorne soll (Widget angetippt, Text geteilt). */
    private val _einkaufZeigen = MutableStateFlow(0L)
    val einkaufZeigen: StateFlow<Long> = _einkaufZeigen.asStateFlow()

    private val _netz = MutableStateFlow(NetzZustand())
    val netz: StateFlow<NetzZustand> = _netz.asStateFlow()

    private val wireGuard = WireGuard(app)
    private val waechter = Verbindungswaechter(
        erreichbar = { api()?.erreichbar() ?: false },
        tunnelAn = { wireGuard.schalten(true, vorlieben.value.tunnel) },
        warten = { delay(it) },
        netzDa = { app.getSystemService(ConnectivityManager::class.java)?.activeNetwork != null },
    )
    private var pruefJob: Job? = null
    private var wiederJob: Job? = null
    private var imVordergrund = false

    /** Vordergrund: Hintergrund-Arbeit streichen, Verbindung prüfen. Hintergrund: in 2 Minuten aufräumen. */
    private val lebenslauf = object : DefaultLifecycleObserver {
        override fun onStart(owner: LifecycleOwner) {
            imVordergrund = true
            Aufraeumen.streichen(getApplication())
            viewModelScope.launch {
                einkaufAusSpeicher()      // das Widget kann inzwischen abgehakt haben
                verbindungPruefen()
            }
        }

        override fun onStop(owner: LifecycleOwner) {
            imVordergrund = false
            wiederJob?.cancel()
            Aufraeumen.planen(getApplication())
        }
    }

    /** Änderungen an der Liste nacheinander schicken, damit Antworten in derselben Reihenfolge ankommen. */
    private val einkaufSperre = Mutex()

    private val erkennung = AndroidErkennung(app)
    private val aufnahme = Aufnahme()
    private val vorleser by lazy { Vorleser(app) }
    private val fernVorleser = RemoteVorleser()

    /**
     * Hört zu, antwortet oder spricht: Bildschirm anlassen. Geht er aus, zählt die App als Hintergrund-App – Android
     * schaltet ihr dann den Ton stumm bzw. sperrt das Netz, und statt der Pi-Stimme käme die des Handys.
     */
    val beschaeftigt: StateFlow<Boolean> =
        combine(_unterhaltung, fernVorleser.spricht) { u, spricht -> u.hoert || u.antwortLaeuft || spricht }
            .stateIn(viewModelScope, SharingStarted.Eagerly, false)
    private var antwortJob: Job? = null
    private var aufnahmeJob: Job? = null
    private var hoertFuer = Ziel.FRAGE

    init {
        viewModelScope.launch {
            speicher.eigeneBefehle.collect { e -> _befehle.update { it.copy(eigene = e) } }
        }
        viewModelScope.launch {          // Verlauf der Unterhaltung: bleibt, bis man „Neue Unterhaltung“ drückt
            _unterhaltung.value = UnterhaltungLogik.wiederhergestellt(speicher.unterhaltung())
            verlaufGeladen.complete(Unit)
            // Reste von Anhängen, die nie gesendet wurden oder aus dem gekürzten Verlauf fielen, wegräumen
            kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.IO) { anhangSpeicher.aufraeumen(_unterhaltung.value.anhangDateien()) }
            anhangGroesseLesen()
            _unterhaltung
                .filter { !it.antwortLaeuft }               // nicht bei jedem Textstück schreiben
                .map { Triple(it.nachrichten, it.gedaechtnisRunden to it.gedaechtnisBis, it.naechsteId) }
                .distinctUntilChanged()
                .collect { speicher.unterhaltungSpeichern(_unterhaltung.value) }
        }
        viewModelScope.launch {          // Einkaufsliste vom letzten Mal – sofort da, auch ohne Netz
            einkaufAusSpeicher()
            _netz.update { it.copy(tunnelVonApp = speicher.tunnelVonApp()) }
            speicher.befehleCache()?.let { b -> _befehle.update { it.copy(vomPi = b, geladen = true) } }
        }
        ProcessLifecycleOwner.get().lifecycle.addObserver(lebenslauf)
        viewModelScope.launch {
            speicher.verbindung.collect { v ->
                val vorher = _zugang.value
                _zugang.value = if (v == null) Zugang.Ungekoppelt else Zugang.Gekoppelt(v)
                // Gerade gekoppelt: gleich prüfen und alles laden – sonst gäbe es offline keine gespeicherte Liste
                if (v != null && vorher !is Zugang.Gekoppelt && imVordergrund) verbindungPruefen()
            }
        }
    }

    private fun api(): Api? = (zugang.value as? Zugang.Gekoppelt)?.verbindung?.let { Api(it.adresse, it.schluessel) }

    private fun geraetename(): String =
        listOf(Build.MANUFACTURER, Build.MODEL).filter { !it.isNullOrBlank() }.joinToString(" ")
            .replaceFirstChar { it.uppercase() }.ifBlank { "Handy" }

    // ------------------------------------------------------------ Koppeln

    fun koppelnAendern(adresse: String? = null, code: String? = null, geraetename: String? = null) =
        _koppeln.update {
            it.copy(adresse = adresse ?: it.adresse, code = code ?: it.code, geraetename = geraetename ?: it.geraetename, fehler = null)
        }

    fun koppelnMeldung(text: String) = _koppeln.update { it.copy(fehler = text) }

    /** Inhalt eines gescannten QR-Codes oder eines geöffneten wohnzimmer://-Links. */
    fun kopplungslink(text: String) {
        val k = Kopplungslink.lesen(text)
        if (k == null) {
            _koppeln.update { it.copy(fehler = "Das ist kein Kopplungscode vom Wohnzimmer-Webinterface.") }
            return
        }
        _koppeln.update { it.copy(adresse = k.adresse, code = k.code, fehler = null) }
        koppelnStarten()
    }

    fun koppelnStarten() {
        val z = _koppeln.value
        val adresse = Kopplungslink.adresseBereinigen(z.adresse)
        val code = Kopplungslink.codeBereinigen(z.code)
        when {
            adresse == null -> return _koppeln.update { it.copy(fehler = "Adresse prüfen, z. B. http://192.168.100.20:8080") }
            code == null -> return _koppeln.update { it.copy(fehler = "Der Code hat 6 Ziffern.") }
            z.laeuft -> return
        }
        _koppeln.update { it.copy(laeuft = true, fehler = null) }
        viewModelScope.launch {
            try {
                val name = z.geraetename.trim().ifEmpty { geraetename() }
                val antwort = Api(adresse).koppeln(code, name)
                speicher.speichern(Verbindung(adresse, antwort.token, antwort.name, name))
                _koppeln.value = KoppelnZustand(geraetename = name)
                _einkauf.value = EinkaufZustand()
            } catch (e: ApiFehler) {
                _koppeln.update { it.copy(laeuft = false, fehler = text(e)) }
            }
        }
    }

    fun entkoppeln() {
        viewModelScope.launch {
            speicher.vergessen()
            _unterhaltung.value = UnterhaltungZustand()
            _einkauf.value = EinkaufZustand()
            _einstellungen.value = EinstellungenZustand()
        }
    }

    /** Zugangsschlüssel gilt nicht mehr (im Webinterface entfernt): zurück zum Koppeln. */
    private suspend fun fehlerBehandeln(e: ApiFehler): String {
        // Ein einzelner Fehlschlag heißt noch nicht offline (WLAN wacht gerade auf): prüfen, das entscheidet. Steht
        // „offline“ schon fest und der nächste Versuch ist geplant, dabei bleiben.
        val stehtFest = _netz.value.netz == Netz.OFFLINE && wiederJob?.isActive == true
        if (e is ApiFehler.NichtErreichbar && !stehtFest && !LokalesNetz.fehlt(getApplication())) verbindungPruefen()
        if (e is ApiFehler.NichtGekoppelt) {
            val bisher = (zugang.value as? Zugang.Gekoppelt)?.verbindung
            speicher.vergessen()
            _koppeln.update {
                it.copy(
                    adresse = bisher?.adresse ?: it.adresse,   // nur der Code fehlt dann noch
                    geraetename = bisher?.geraetename?.ifBlank { null } ?: it.geraetename,
                    fehler = "Dieses Handy wurde im Webinterface entfernt – bitte neu koppeln.",
                )
            }
        }
        return text(e)
    }

    /** Fehlt die Erlaubnis fürs Heimnetz (Android 17+), sieht das wie ein ausgeschalteter Pi aus – sag es direkt. */
    private fun text(e: ApiFehler): String =
        if (e is ApiFehler.NichtErreichbar && LokalesNetz.fehlt(getApplication())) LokalesNetz.HINWEIS
        else e.message ?: "Unbekannter Fehler"

    // ------------------------------------------------------------ Einkaufsliste

    fun einkaufLaden() {
        if (_netz.value.offline) return
        val api = api() ?: return
        _einkauf.update { it.copy(laedt = true, fehler = null) }
        viewModelScope.launch {
            einkaufSperre.withLock {
                try {
                    val l = api.einkaufGanz()
                    speicher.einkaufCacheSpeichern(l.artikel, l.erledigt)
                    widgetAktualisieren()
                    _einkauf.update { z ->
                        EinkaufLogik.liste(z, EinkaufLogik.anwenden(l.artikel, z.warteschlange),
                            erledigt = EinkaufLogik.anwendenErledigt(l.erledigt, z.warteschlange)).copy(fehler = null)
                    }
                } catch (e: ApiFehler) {
                    val text = fehlerBehandeln(e)
                    // Offline: die zwischengespeicherte Liste bleiben lassen, der rote Balken sagt genug
                    _einkauf.update {
                        if (e is ApiFehler.NichtErreichbar) it.copy(laedt = false, fehler = null)
                        else it.copy(laedt = false, fehler = text)
                    }
                }
            }
        }
    }

    fun einkaufEingabe(text: String) = _einkauf.update { it.copy(eingabe = text) }

    fun einkaufNachVorne() {
        _einkaufZeigen.value = _einkaufZeigen.value + 1
    }

    /** „Teilen → Wohnzimmer“: Einträge ins Eingabefeld (nicht gleich auf die Liste), Einkaufsliste nach vorne. */
    fun geteilt(text: String) {
        val neu = EinkaufLogik.ausGeteiltemText(text)
        if (neu.isEmpty()) return
        _einkauf.update { z -> z.copy(eingabe = (listOf(z.eingabe.trim()).filter { it.isNotEmpty() } + neu).joinToString(", ")) }
        einkaufNachVorne()
    }

    /** Liste und Warteschlange aus dem Speicher – beim Start und wenn die App wieder nach vorne kommt. */
    private suspend fun einkaufAusSpeicher() {
        val ws = speicher.warteschlange()
        val cache = speicher.einkaufCacheGanz()
        _einkauf.update {
            if (cache == null) it.copy(warteschlange = ws)
            else it.copy(artikel = EinkaufLogik.anwenden(cache.artikel, ws).filter { a -> a !in it.wartet },
                erledigt = EinkaufLogik.anwendenErledigt(cache.erledigt, ws), geladen = true, warteschlange = ws)
        }
    }

    private fun widgetAktualisieren() {
        viewModelScope.launch { EinkaufWidget.aktualisieren(getApplication()) }
    }

    fun hinzufuegen(text: String): Boolean {
        val neu = EinkaufLogik.eingabe(text)
        val api = api() ?: return false
        if (neu.isEmpty()) return false
        _einkauf.update { it.copy(hinweis = null, eingabe = if (it.eingabe == text) "" else it.eingabe) }
        if (_netz.value.offline) {
            merken(neu.map { Aenderung(hinzu = true, artikel = it) })
            return true
        }
        _einkauf.update { it.copy(laedt = true, fehler = null) }
        viewModelScope.launch {
            einkaufSperre.withLock {
                try {
                    val e = api.einkaufAendern(hinzufuegen = neu)
                    speicher.einkaufCacheSpeichern(e.artikel, e.erledigt)
                    widgetAktualisieren()
                    _einkauf.update { EinkaufLogik.ergebnis(it, e) }
                } catch (e: ApiFehler) {
                    val meldung = fehlerBehandeln(e)
                    if (e is ApiFehler.NichtErreichbar) merken(neu.map { Aenderung(hinzu = true, artikel = it) })
                    else _einkauf.update { it.copy(laedt = false, fehler = "Nicht hinzugefügt: $meldung") }
                }
            }
        }
        return true
    }

    fun abhaken(artikel: String) {
        val api = api() ?: return
        if (_netz.value.offline) return merken(listOf(Aenderung(hinzu = false, artikel = artikel)))
        _einkauf.update { EinkaufLogik.abhaken(it, artikel) }
        viewModelScope.launch {
            einkaufSperre.withLock {
                try {
                    val e = api.einkaufAendern(entfernen = listOf(artikel))
                    speicher.einkaufCacheSpeichern(e.artikel, e.erledigt)
                    widgetAktualisieren()
                    _einkauf.update { EinkaufLogik.ergebnis(it, e, listOf(artikel)).copy(hinweis = null) }
                } catch (e: ApiFehler) {
                    val meldung = fehlerBehandeln(e)
                    if (e is ApiFehler.NichtErreichbar) {
                        // Bleibt abgehakt und wird später abgeglichen
                        _einkauf.update { it.copy(wartet = it.wartet - artikel) }
                        merken(listOf(Aenderung(hinzu = false, artikel = artikel)))
                    } else {
                        _einkauf.update { EinkaufLogik.abhakenRueckgaengig(it, artikel).copy(fehler = "Nicht abgehakt: $meldung") }
                    }
                }
            }
        }
    }

    /** Offline: sofort anzeigen und für den Abgleich merken (überlebt auch einen Neustart der App). */
    private fun merken(aenderungen: List<Aenderung>) {
        _einkauf.update { EinkaufLogik.offline(it, aenderungen) }
        viewModelScope.launch {
            // Anhängen statt überschreiben: das Widget schreibt in dieselbe Warteschlange
            val ws = speicher.warteschlangeAnhaengen(aenderungen)
            _einkauf.update { it.copy(warteschlange = ws) }
            EinkaufWidget.aktualisieren(getApplication())
        }
    }

    /** Wartende Änderungen an den Pi – direkt nachdem er wieder erreichbar ist. */
    private suspend fun abgleichen() {
        val api = api() ?: return
        einkaufSperre.withLock {
            try {
                val e = Abgleich.ausfuehren(api, speicher) ?: return
                widgetAktualisieren()
                val rest = speicher.warteschlange()
                _einkauf.update {
                    it.copy(artikel = EinkaufLogik.anwenden(e.artikel, rest), erledigt = EinkaufLogik.anwendenErledigt(e.erledigt, rest),
                        warteschlange = rest, wartet = emptySet(),
                        geladen = true, laedt = false,
                        hinweis = if (e.nichtGefunden.isNotEmpty()) "Beim Abgleich schon weg: " + e.nichtGefunden.joinToString(", ") else null)
                }
            } catch (e: ApiFehler) {
                fehlerBehandeln(e)
            }
        }
    }

    /**
     * Haken unter „Erledigte“ entfernt: wieder auf die Liste. Beim Pi ist das ein Hinzufügen – er holt den erledigten
     * Eintrag zurück, statt einen zweiten anzulegen.
     */
    fun zuruecklegen(artikel: String) {
        val vorher = _einkauf.value
        _einkauf.update { EinkaufLogik.zuruecklegen(it, artikel) }
        if (!hinzufuegen(artikel)) _einkauf.value = vorher
    }

    /** ✕ unter „Erledigte“ (oder „Alle löschen“): ganz aus der Liste – auch in Home Assistant. */
    fun loeschen(artikel: List<String>) {
        val api = api() ?: return
        if (artikel.isEmpty()) return
        val aenderungen = artikel.map { Aenderung(hinzu = false, artikel = it, loeschen = true) }
        if (_netz.value.offline) return merken(aenderungen)
        val vorher = _einkauf.value.erledigt
        _einkauf.update { EinkaufLogik.loeschen(it, artikel) }
        viewModelScope.launch {
            einkaufSperre.withLock {
                try {
                    val e = api.einkaufAendern(loeschen = artikel)
                    speicher.einkaufCacheSpeichern(e.artikel, e.erledigt)
                    widgetAktualisieren()
                    _einkauf.update { EinkaufLogik.ergebnis(it, e).copy(hinweis = null) }
                } catch (e: ApiFehler) {
                    val meldung = fehlerBehandeln(e)
                    if (e is ApiFehler.NichtErreichbar) merken(aenderungen)
                    else _einkauf.update { it.copy(erledigt = vorher, fehler = "Nicht gelöscht: $meldung") }
                }
            }
        }
    }

    fun hinweisWeg() = _einkauf.update { it.copy(hinweis = null) }

    // ------------------------------------------------------------ Unterhaltung

    fun vorliebenAendern(v: Vorlieben) {
        viewModelScope.launch { speicher.vorliebenSpeichern(v) }
    }

    fun kopfzeileLaden() {
        if (_netz.value.offline) return
        val api = api() ?: return
        viewModelScope.launch {
            _kopfzeile.value = try {
                val s = api.status()
                Kopfzeile(s.assistent?.let { "Wohnzimmer · ${zustandText(it.zustand, it.spricht)}" } ?: "Assistent läuft nicht",
                    erreichbar = s.assistent != null)
            } catch (e: ApiFehler) {
                Kopfzeile(if (e is ApiFehler.NichtErreichbar) "Wohnzimmer · nicht erreichbar" else text(e), erreichbar = false)
            }
        }
    }

    // ------------------------------------------------------------ Anhänge

    private suspend fun anhangGroesseLesen() {
        _anhangBytes.value = kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.IO) { anhangSpeicher.groesse() }
    }

    /** Gewählte Dateien kopieren und in die Vorschau legen; was nicht geht (zu groß, zu viele), steht als Hinweis. */
    fun anhaengeHinzufuegen(uris: List<Uri>) {
        viewModelScope.launch {
            for (uri in uris) {
                try {
                    val a = anhangSpeicher.aufnehmen(uri, _anhaenge.value)
                    _anhaenge.update { it + a }
                } catch (e: AnhangFehler) {
                    _unterhaltung.update { it.copy(hinweis = e.message) }
                }
            }
            anhangGroesseLesen()
        }
    }

    /** Antippen der Vorschau: Anhang wieder entfernen (auch die Kopie). */
    fun anhangEntfernen(a: Anhang) {
        _anhaenge.update { it - a }
        viewModelScope.launch {
            kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.IO) { anhangSpeicher.loeschen(a) }
            anhangGroesseLesen()
        }
    }

    /** „Speicher freigeben“: alle Kopien löschen. Im Verlauf bleiben die Kacheln, lassen sich aber nicht mehr öffnen. */
    fun anhangSpeicherFreigeben() {
        _anhaenge.value = emptyList()
        viewModelScope.launch {
            kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.IO) { anhangSpeicher.alleLoeschen() }
            anhangGroesseLesen()
        }
    }

    fun fragen(text: String, perSprache: Boolean = false) {
        val api = api() ?: return
        val frage = text.trim()
        val angehaengt = _anhaenge.value
        if ((frage.isEmpty() && angehaengt.isEmpty()) || _unterhaltung.value.antwortLaeuft) return
        // Gesprochenes nie still verwerfen: „offline“ kann der Stand von vor der Pause sein, unten wird neu geprüft
        if (_netz.value.offline && !perSprache) return
        vorlesenStoppen()
        val v = vorlieben.value
        val vorlesenJetzt = v.vorlesen.jetzt(perSprache, v.imWohnzimmer)
        // Satz für Satz schon beim Entstehen vorlesen (Schalter in den Einstellungen), sonst erst die fertige Antwort
        val strom = if (vorlesenJetzt && v.vorlesenSofort) SatzStrom() else null
        _unterhaltung.update { UnterhaltungLogik.frage(it, frage, angehaengt) }
        _anhaenge.value = emptyList()           // die Dateien gehören jetzt zur Nachricht im Verlauf
        antwortJob = viewModelScope.launch {
            try {
                if (_netz.value.offline && !verbindungAbwarten()) {
                    _unterhaltung.update { UnterhaltungLogik.fehler(it, "Der Pi ist nicht erreichbar.") }
                    return@launch
                }
                // Erst jetzt: Vorher könnte „offline“ noch gelten, dann spräche die Handy-Stimme
                if (strom != null) vorlesenBeginnen()
                var antwort: String? = null
                val dateien = angehaengt.mapNotNull { anhangSpeicher.lesen(it) }
                val handyTimer = handyTimerFuerPi(v)
                mitWiederholung(::verbindungAbwarten) { api.fragen(frage, v.imWohnzimmer, handyTimer = handyTimer, anhaenge = dateien).collect { e ->
                    when (e) {
                        is FrageEreignis.Stueck -> {
                            _unterhaltung.update { UnterhaltungLogik.stueck(it, e.text) }
                            strom?.feed(e.text)?.forEach { vorlesenSatz(it) }
                        }
                        is FrageEreignis.Fertig -> {
                            _unterhaltung.update { UnterhaltungLogik.fertig(it, e.antwort) }
                            if (e.runden != null && e.restSekunden != null) {
                                _unterhaltung.update { UnterhaltungLogik.gedaechtnis(it, e.runden, e.restSekunden, System.currentTimeMillis()) }
                            }
                            antwort = _unterhaltung.value.nachrichten.last().text
                            strom?.rest()?.let { vorlesenSatz(it) }
                        }
                        is FrageEreignis.Fehler -> _unterhaltung.update { UnterhaltungLogik.fehler(it, e.meldung) }
                        is FrageEreignis.Bilder -> _unterhaltung.update { UnterhaltungLogik.bilder(it, e.bilder) }
                        is FrageEreignis.Videos -> _unterhaltung.update { UnterhaltungLogik.videos(it, e.videos) }
                        is FrageEreignis.Timer -> TimerWecker.anwenden(getApplication(), e)
                    }
                } }
                if (strom != null) vorlesenEnde()
                _unterhaltung.update { UnterhaltungLogik.abgebrochen(it, "Die Verbindung ist abgerissen – bitte noch einmal fragen.") }
                antwort?.let { if (vorlesenJetzt && strom == null) vorlesen(it) }
            } catch (e: CancellationException) {
                _unterhaltung.update { UnterhaltungLogik.abgebrochen(it, "Abgebrochen.") }
                throw e
            } catch (e: ApiFehler) {
                if (strom != null) vorlesenEnde()        // sonst wartet das Vorlesen ewig und hält den Bildschirm an
                val meldung = fehlerBehandeln(e)
                _unterhaltung.update { UnterhaltungLogik.fehler(it, meldung) }
            }
        }
    }

    /**
     * Timer aus der App kommen aufs Handy (nicht auf die Box im Wohnzimmer): laufende Timer mitschicken. Mit „Antwort
     * auch im Wohnzimmer ausgeben“ bleibt alles wie bisher auf dem Pi (null).
     */
    private suspend fun handyTimerFuerPi(v: Vorlieben) = if (v.imWohnzimmer) null else TimerWecker.fuerPi(getApplication())

    /** Mit der Stimme des Pi („Remote“) vorlesen? Sonst und wenn die ausfällt: die des Handys. */
    private var fernAktiv = false

    /** Vorlesen einer neuen Antwort beginnen; die Sätze kommen mit [vorlesenSatz], Schluss mit [vorlesenEnde]. */
    private fun vorlesenBeginnen() {
        vorlesenStoppen()
        val api = api()
        fernAktiv = vorlieben.value.sprachausgabe == Sprachausgabe.REMOTE && api != null && !_netz.value.offline
        if (fernAktiv && api != null) {
            fernVorleser.beginnen(viewModelScope, holen = { api.sprechen(it) }, nochmal = { e ->
                // Kurzer Aussetzer: noch einmal, bevor die Handy-Stimme übernimmt
                (e is ApiFehler.NichtErreichbar && e.kurzerAussetzer).also { if (it) delay(SPRECHEN_NEU_MS) }
            }, beiFehler = { vorleser.anhaengen(it) })
        }
    }

    private fun vorlesenSatz(satz: String) {
        if (fernAktiv) fernVorleser.anhaengen(satz) else vorleser.anhaengen(satz)
    }

    private fun vorlesenEnde() {
        if (fernAktiv) fernVorleser.ende()
    }

    /** Fertige Antwort vorlesen – mit der Handy-Stimme oder („Remote“) mit der Stimme des Pi. */
    private fun vorlesen(text: String) {
        vorlesenBeginnen()
        Saetze.teilen(text).forEach { vorlesenSatz(it) }
        vorlesenEnde()
    }

    private fun vorlesenStoppen() {
        vorleser.stopp()
        fernVorleser.stopp()
    }

    /** Laufende Antwort abbrechen (auch auf dem Pi) und Vorlesen stoppen. */
    fun antwortAbbrechen() {
        antwortJob?.cancel()
        vorlesenStoppen()
    }

    fun neueUnterhaltung() {
        antwortAbbrechen()
        zuhoerenAbbrechen()
        _unterhaltung.value = UnterhaltungZustand()
        anhangSpeicherFreigeben()               // neue Unterhaltung: die Kopien der alten Anhänge brauchen wir nicht mehr
        val api = api() ?: return
        viewModelScope.launch {
            try {
                api.vergessen()
            } catch (e: ApiFehler) {
                fehlerBehandeln(e)
            }
        }
    }

    fun hinweisWegUnterhaltung() = _unterhaltung.update { it.copy(hinweis = null) }

    /** Kurze Meldung unter dem Verlauf (Tippen blendet sie aus). */
    fun hinweisUnterhaltung(text: String) = _unterhaltung.update { it.copy(hinweis = text) }

    // ------------------------------------------------------------ Befehle

    fun befehleLaden() {
        if (_netz.value.offline && _befehle.value.geladen) return
        val api = api() ?: return
        viewModelScope.launch {
            try {
                val liste = api.befehle()
                speicher.befehleCacheSpeichern(liste)
                de.wohnzimmer.assistent.widget.SchnellzugriffWidget.aktualisieren(getApplication())
                _befehle.update { it.copy(vomPi = liste, geladen = true, fehler = null) }
            } catch (e: ApiFehler) {
                val meldung = fehlerBehandeln(e)
                // Offline sagt der rote Balken genug; die Kacheln vom letzten Mal bleiben stehen
                _befehle.update { it.copy(geladen = true, fehler = if (e is ApiFehler.NichtErreichbar) null else meldung) }
            }
        }
    }

    /** Für die Statuskarte; der Bildschirm ruft das alle paar Sekunden auf, solange er sichtbar ist. */
    fun statusLaden() {
        if (_netz.value.offline) return
        val api = api() ?: return
        viewModelScope.launch {
            try {
                val s = api.status(_befehle.value.kachelGeraete)
                val uhr = java.text.SimpleDateFormat("HH:mm", java.util.Locale.GERMANY).format(java.util.Date())
                _befehle.update { it.copy(status = s, statusFehler = null, statusUhrzeit = uhr) }
            } catch (e: ApiFehler) {
                val meldung = fehlerBehandeln(e)
                _befehle.update { it.copy(statusFehler = meldung) }
            }
        }
    }

    /**
     * Kachel angetippt. Mit Gerät: direkt umschalten (an → aus, aus → an ohne Helligkeit). Sonst den Satz an den
     * Assistenten – als Kachel markiert, damit die KI keine Rückfragen stellt (der Nutzer kann nicht antworten).
     */
    fun befehlAusfuehren(b: Befehl) {
        val api = api() ?: return
        if (_befehle.value.laeuft != null || _netz.value.offline) return
        _befehle.update { it.copy(laeuft = b.titel) }
        if (b.entity.isNotBlank()) return umschalten(api, b)
        viewModelScope.launch {
            var text = ""
            var fehler = false
            try {
                api.fragen(b.satz, vorlieben.value.imWohnzimmer, kachel = true, handyTimer = handyTimerFuerPi(vorlieben.value)).collect { e ->
                    when (e) {
                        is FrageEreignis.Stueck -> text += e.text
                        is FrageEreignis.Fertig -> text = e.antwort.ifBlank { text }
                        is FrageEreignis.Fehler -> { text = e.meldung; fehler = true }
                        is FrageEreignis.Bilder, is FrageEreignis.Videos -> Unit   // Kacheln zeigen nur den Text
                        is FrageEreignis.Timer -> TimerWecker.anwenden(getApplication(), e)
                    }
                }
            } catch (e: ApiFehler) {
                text = fehlerBehandeln(e)
                fehler = true
            } finally {
                val uhr = java.text.SimpleDateFormat("HH:mm", java.util.Locale.GERMANY).format(java.util.Date())
                _befehle.update {
                    it.copy(laeuft = null, zuletzt = Zuletzt(b.titel, text.trim().ifEmpty { "Erledigt." }, fehler, uhr))
                }
            }
            statusLaden()
        }
    }

    private fun umschalten(api: Api, b: Befehl) {
        viewModelScope.launch {
            val uhr = { java.text.SimpleDateFormat("HH:mm", java.util.Locale.GERMANY).format(java.util.Date()) }
            try {
                val z = api.schalten(b.entity)
                _befehle.update { s ->
                    val status = s.status?.let { st -> st.copy(assistent = st.assistent?.let { a -> a.copy(geraete = a.geraete + (b.entity to z)) }) }
                    s.copy(laeuft = null, status = status, zuletzt = Zuletzt(b.titel, BefehleLogik.geraetText(z) ?: "geschaltet", false, uhr()))
                }
            } catch (e: ApiFehler) {
                val meldung = fehlerBehandeln(e)
                _befehle.update { it.copy(laeuft = null, zuletzt = Zuletzt(b.titel, meldung, true, uhr())) }
            }
            statusLaden()
        }
    }

    /** Lichter und Schalter aus Home Assistant für den Dialog „Eigener Befehl“. */
    fun haGeraeteLaden() {
        val api = api() ?: return
        _befehle.update { it.copy(haGeraeteFehler = null) }
        viewModelScope.launch {
            try {
                val g = api.geraete()
                _befehle.update { it.copy(haGeraete = g) }
            } catch (e: ApiFehler) {
                val meldung = fehlerBehandeln(e)
                _befehle.update { it.copy(haGeraeteFehler = meldung) }
            }
        }
    }

    /** Eigenen Befehl anlegen ([alt] = null) oder ändern; false = Titel bzw. Satz/Gerät fehlt. */
    fun eigenenBefehlSpeichern(alt: Befehl?, titel: String, satz: String, symbol: String, entity: String = ""): Boolean {
        val neu = BefehleLogik.speichern(_befehle.value.eigene, alt, titel, satz, symbol, entity) ?: return false
        viewModelScope.launch {
            speicher.eigeneBefehleSpeichern(neu)
            de.wohnzimmer.assistent.widget.SchnellzugriffWidget.aktualisieren(getApplication())
        }
        return true
    }

    fun eigenenBefehlLoeschen(b: Befehl) {
        val neu = _befehle.value.eigene - b
        viewModelScope.launch {
            speicher.eigeneBefehleSpeichern(neu)
            de.wohnzimmer.assistent.widget.SchnellzugriffWidget.aktualisieren(getApplication())
        }
    }

    // ------------------------------------------------------------ Verbindung, Offline-Modus, WireGuard

    /** Pi erreichbar? Sonst Tunnel versuchen, sonst offline. Auch beim Tippen auf den roten Balken. */
    fun verbindungPruefen() {
        if (api() == null || pruefJob?.isActive == true) return
        wiederJob?.cancel()
        wgAktualisieren()
        _netz.update { it.copy(netz = if (it.offline) Netz.VERBINDET else Netz.PRUEFT) }
        pruefJob = viewModelScope.launch {
            val ergebnis = try {
                waechter.pruefen(vorlieben.value.autoVpn)
            } catch (e: ApiFehler) {
                fehlerBehandeln(e)          // nicht (mehr) gekoppelt
                return@launch
            }
            if (ergebnis.tunnelEingeschaltet) {
                speicher.tunnelVonAppSetzen(true)
                _netz.update { it.copy(tunnelVonApp = true) }
            }
            if (ergebnis.online) online() else offlineMelden()
        }
    }

    /** Verbindung neu prüfen und das Ergebnis abwarten (WLAN aufwachen lassen, ggf. Tunnel einschalten). */
    private suspend fun verbindungAbwarten(): Boolean {
        verbindungPruefen()
        // Nicht auf pruefJob warten: der gleicht nach „online“ noch die Einkaufsliste ab
        val stand = withTimeoutOrNull(VERBINDEN_MAX_MS) { _netz.first { it.netz == Netz.ONLINE || it.netz == Netz.OFFLINE } }
        return stand?.netz == Netz.ONLINE
    }

    private suspend fun online() {
        val warOffline = _netz.value.netz != Netz.ONLINE
        _netz.update { it.copy(netz = Netz.ONLINE) }
        abgleichen()          // auch wenn wir online waren: das Widget kann inzwischen etwas abgehakt haben
        einkaufLaden()
        if (warOffline) {
            befehleLaden()
            kopfzeileLaden()
            statusLaden()
        }
    }

    /** Offline schalten und in 30 s von selbst wieder versuchen (solange die App vorne ist). */
    private fun offlineMelden() {
        // Schon offline und der nächste Versuch ist geplant: den Zähler nicht bei jedem Fehler neu starten
        if (_netz.value.netz == Netz.OFFLINE && wiederJob?.isActive == true) return
        val naechster = System.currentTimeMillis() + Verbindungswaechter.NEU_VERSUCHEN_MS
        _netz.update { it.copy(netz = Netz.OFFLINE, naechsterVersuch = naechster) }
        _unterhaltung.update { if (it.antwortLaeuft) UnterhaltungLogik.abgebrochen(it, "Keine Verbindung zum Pi.") else it }
        wiederJob?.cancel()
        if (imVordergrund) {
            wiederJob = viewModelScope.launch {
                delay(Verbindungswaechter.NEU_VERSUCHEN_MS)
                verbindungPruefen()
            }
        }
    }

    fun wgAktualisieren() = _netz.update { it.copy(wgInstalliert = wireGuard.installiert(), wgErlaubt = wireGuard.darf()) }

    /**
     * Knopf „VPN starten“: Tunnel einschalten (oder, wenn das nicht erlaubt ist, die WireGuard-App öffnen).
     * Steht die Verbindung danach immer noch nicht, die WireGuard-App öffnen – dort sieht man, was fehlt
     * (Fernsteuerung nicht erlaubt, Tunnel heißt anders, VPN-Erlaubnis fehlt), und kann von Hand schalten.
     */
    fun vpnStarten() {
        wgAktualisieren()
        if (wireGuard.schalten(true, vorlieben.value.tunnel)) {
            viewModelScope.launch {
                speicher.tunnelVonAppSetzen(true)
                _netz.update { it.copy(tunnelVonApp = true) }
                delay(2_000)
                pruefJob?.join()
                verbindungPruefen()
                pruefJob?.join()
                if (_netz.value.offline && imVordergrund) wireGuard.oeffnen()
            }
        } else {
            wireGuard.oeffnen()
        }
    }

    // ------------------------------------------------------------ Spracheingabe (Mikrofon-Knopf)

    /** Mikro auf (oder, wenn schon offen, fertig). Die Berechtigung hat die Oberfläche vorher eingeholt. */
    fun zuhoeren(ziel: Ziel) {
        if (_unterhaltung.value.hoert) return zuhoerenBeenden()
        vorlesenStoppen()
        hoertFuer = ziel
        when (vorlieben.value.spracheingabe) {
            Spracheingabe.ANDROID -> androidZuhoeren()
            Spracheingabe.REMOTE -> remoteZuhoeren()
        }
    }

    fun zuhoerenBeenden() {
        erkennung.beenden()
        aufnahme.stopp()
    }

    private fun zuhoerenAbbrechen() {
        erkennung.abbrechen()
        aufnahmeJob?.cancel()
        _unterhaltung.update { it.copy(hoert = false, zwischentext = "") }
    }

    private fun gehoert(text: String) {
        _unterhaltung.update { it.copy(hoert = false, zwischentext = "") }
        val t = text.trim()
        if (t.isEmpty()) return hinweisZeigen("Nichts verstanden – noch einmal?")
        when (hoertFuer) {
            Ziel.FRAGE -> fragen(t, perSprache = true)
            Ziel.EINKAUF -> _einkauf.update { it.copy(eingabe = listOf(it.eingabe.trim(), t).filter { s -> s.isNotEmpty() }.joinToString(", ")) }
        }
    }

    private fun hinweisZeigen(text: String) {
        _unterhaltung.update { it.copy(hoert = false, zwischentext = "") }
        when (hoertFuer) {
            Ziel.FRAGE -> _unterhaltung.update { it.copy(hinweis = text) }
            Ziel.EINKAUF -> _einkauf.update { it.copy(hinweis = text) }
        }
    }

    private fun androidZuhoeren() {
        if (!erkennung.verfuegbar()) {
            return hinweisZeigen("Auf diesem Handy gibt es keine Spracherkennung – in den Einstellungen auf „Remote“ umstellen.")
        }
        _unterhaltung.update { it.copy(hoert = true, zwischentext = "", hinweis = null) }
        erkennung.starten(
            zwischendurch = { t -> _unterhaltung.update { it.copy(zwischentext = t) } },
            fertig = ::gehoert,
            fehler = ::hinweisZeigen,
        )
        // Sicherheitsgrenze wie bei „Remote“: Bei ständigem Geräusch hört die Android-Erkennung sonst nie auf
        aufnahmeJob?.cancel()
        aufnahmeJob = viewModelScope.launch {
            delay(MAX_ZUHOEREN_MS)
            if (_unterhaltung.value.hoert) erkennung.beenden()
        }
    }

    private companion object {
        const val MAX_ZUHOEREN_MS = 30_000L
        const val LOG_ZEILEN = 500
        const val SPRECHEN_NEU_MS = 700L
        /** Länger als der Verbindungswächter mit Tunnel höchstens braucht. */
        const val VERBINDEN_MAX_MS = 60_000L
    }

    private fun remoteZuhoeren() {
        val api = api() ?: return
        _unterhaltung.update { it.copy(hoert = true, zwischentext = "", hinweis = null) }
        aufnahmeJob = viewModelScope.launch {
            try {
                val wav = aufnahme.aufnehmen()
                if (wav == null) return@launch hinweisZeigen("Nichts gehört – noch einmal?")
                _unterhaltung.update { it.copy(zwischentext = "Erkenne …") }
                gehoert(mitWiederholung(::verbindungAbwarten) { api.hoeren(wav) })
            } catch (e: ApiFehler) {
                hinweisZeigen(fehlerBehandeln(e))
            } catch (e: IllegalStateException) {
                hinweisZeigen(e.message ?: "Mikrofon nicht verfügbar.")
            }
        }
    }

    override fun onCleared() {
        ProcessLifecycleOwner.get().lifecycle.removeObserver(lebenslauf)
        erkennung.abbrechen()
        fernVorleser.stopp()
        vorleser.freigeben()
    }

    // ------------------------------------------------------------ Einstellungen

    fun verbindungTesten() {
        val api = api() ?: return
        _einstellungen.value = EinstellungenZustand(prueft = true)
        viewModelScope.launch {
            _einstellungen.value = try {
                val s = api.status()
                val zustand = s.assistent?.let { "Assistent „${s.name}“ läuft (${zustandText(it.zustand)})." }
                    ?: "Pi erreichbar, aber der Assistent läuft gerade nicht."
                EinstellungenZustand(meldung = zustand, fehler = s.assistent == null)
            } catch (e: ApiFehler) {
                EinstellungenZustand(meldung = fehlerBehandeln(e), fehler = true)
            }
        }
    }

    // ------------------------------------------------------------ KI-Modell (wie KI-Agent im Webinterface)

    private val _kiModell = MutableStateFlow(KiModellZustand())
    val kiModell: StateFlow<KiModellZustand> = _kiModell.asStateFlow()
    private var kiLaden: Job? = null

    /** Modelle des eingestellten Anbieters holen. */
    fun kiModellLaden() {
        val api = api() ?: return
        kiLaden?.cancel()
        _kiModell.update { it.copy(laedt = true, meldung = null, fehler = false) }
        kiLaden = viewModelScope.launch {
            try {
                val a = api.kiModelle()
                _kiModell.update { it.mit(a) }
            } catch (e: ApiFehler) {
                val meldung = KiModellZustand.fehlertext(e, fehlerBehandeln(e))
                _kiModell.update { it.copy(laedt = false, meldung = meldung, fehler = true) }
            }
        }
    }

    fun kiModellWaehlen(modell: String) = _kiModell.update { it.copy(modell = modell, meldung = null, fehler = false) }

    /** Auswahl auf dem Pi einstellen; der Assistent startet dabei neu (etwa 30 s). */
    fun kiModellUebernehmen() {
        val api = api() ?: return
        val z = _kiModell.value
        if (!z.geaendert || z.speichert) return
        _kiModell.update { it.copy(speichert = true, meldung = null, fehler = false) }
        viewModelScope.launch {
            try {
                val hinweis = api.kiModellSetzen(z.modell)
                _kiModell.update { it.uebernommen(hinweis) }
            } catch (e: ApiFehler) {
                val meldung = KiModellZustand.fehlertext(e, fehlerBehandeln(e))
                _kiModell.update { it.copy(speichert = false, meldung = meldung, fehler = true) }
            }
        }
    }

    private val _log = MutableStateFlow(LogZustand())
    val log: StateFlow<LogZustand> = _log.asStateFlow()

    /** Log des Pi holen (Knopf „Log anzeigen“, „Neu laden“, Suche). */
    fun logLaden(suche: String = _log.value.suche) {
        val api = api() ?: return
        _log.update { it.copy(laedt = true, fehler = null, suche = suche) }
        viewModelScope.launch {
            try {
                val text = api.logs(LOG_ZEILEN, suche)
                _log.update { it.copy(laedt = false, text = text) }
            } catch (e: ApiFehler) {
                val meldung = fehlerBehandeln(e)
                _log.update { it.copy(laedt = false, fehler = meldung) }
            }
        }
    }

    private fun zustandText(z: String, spricht: Boolean = false) = when {
        spricht -> "spricht gerade"
        z == "bereit" -> "bereit"
        z == "zuhoeren" -> "hört zu"
        z == "arbeiten" -> "denkt nach"
        else -> z
    }
}
