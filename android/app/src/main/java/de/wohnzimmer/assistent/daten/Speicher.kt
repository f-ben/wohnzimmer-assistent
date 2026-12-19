package de.wohnzimmer.assistent.daten

import android.content.Context
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import android.util.Log
import androidx.datastore.preferences.core.Preferences
import androidx.datastore.preferences.core.booleanPreferencesKey
import androidx.datastore.preferences.core.edit
import androidx.datastore.preferences.core.stringPreferencesKey
import androidx.datastore.preferences.preferencesDataStore
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.map
import kotlinx.serialization.Serializable
import de.wohnzimmer.assistent.sprache.Sprachausgabe
import de.wohnzimmer.assistent.sprache.Spracheingabe
import de.wohnzimmer.assistent.sprache.Vorlesen
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

/** Einstellungen der Unterhaltung. */
data class Vorlieben(
    val imWohnzimmer: Boolean = false,
    val spracheingabe: Spracheingabe = Spracheingabe.ANDROID,
    val vorlesen: Vorlesen = Vorlesen.SPRACHE,
    /** Nach einer Neuinstallation „Remote“: der Pi spricht mit seiner Stimme (fällt offline aufs Handy zurück). */
    val sprachausgabe: Sprachausgabe = Sprachausgabe.REMOTE,
    /** Schon vorlesen, während die Antwort noch entsteht (Satz für Satz) – aus: erst die fertige Antwort. */
    val vorlesenSofort: Boolean = true,
    /** Home-Assistant-Sensor für die PV-Kachel; leer = pv.ueberschuss_sensor auf dem Pi. */
    val pvSensor: String = "",
    /** Unterwegs den WireGuard-Tunnel selbst einschalten, wenn der Pi nicht erreichbar ist. */
    val autoVpn: Boolean = true,
    val tunnel: String = "Zuhause",
    /** Farbschema: true = Nacht (dunkel, bisheriges Schema der App), false = Tag (hell wie die Webseite). */
    val nacht: Boolean = true,
)

/** Gespeicherte Kopplung: wohin und womit sich die App anmeldet. */
data class Verbindung(val adresse: String, val schluessel: String, val name: String, val geraetename: String)

private val Context.einstellungen by preferencesDataStore(name = "einstellungen")

/**
 * Adresse, Name und Zugangsschlüssel. Der Schlüssel liegt nur verschlüsselt in den Einstellungen; der dazu nötige
 * AES-Schlüssel bleibt im Android-Keystore und verlässt das Gerät nie.
 */
/** Ergebnis der zuletzt im Widget angetippten Kachel. */
@kotlinx.serialization.Serializable
data class WidgetZuletzt(val titel: String, val antwort: String, val fehler: Boolean = false, val uhrzeit: String = "")

/** Was die Schnellzugriff-Widgets zeigen. */
data class SchnellzugriffDaten(
    val gekoppelt: Boolean = false,
    val kacheln: List<Kachel> = emptyList(),
    val laeuft: String? = null,
    val zuletzt: WidgetZuletzt? = null,
)

/** Was das Einkaufs-Widget zeigt; artikel = null: noch nie geladen. */
data class WidgetDaten(val gekoppelt: Boolean = false, val artikel: List<String>? = null, val warten: Int = 0)

class Speicher(private val context: Context) {
    private object K {
        val ADRESSE = stringPreferencesKey("adresse")
        val NAME = stringPreferencesKey("name")
        val GERAET = stringPreferencesKey("geraetename")
        val SCHLUESSEL = stringPreferencesKey("schluessel_verschluesselt")
        val WOHNZIMMER = booleanPreferencesKey("antwort_im_wohnzimmer")
        val EINGABE = stringPreferencesKey("spracheingabe")
        val VORLESEN = stringPreferencesKey("vorlesen")
        val EIGENE = stringPreferencesKey("eigene_befehle")
        val PV_SENSOR = stringPreferencesKey("pv_sensor")
        val AUSGABE = stringPreferencesKey("sprachausgabe")
        val VORLESEN_SOFORT = booleanPreferencesKey("vorlesen_sofort")
        val AUTO_VPN = booleanPreferencesKey("auto_vpn")
        val NACHT = booleanPreferencesKey("farbschema_nacht")
        val TUNNEL = stringPreferencesKey("tunnel")
        val TUNNEL_VON_APP = booleanPreferencesKey("tunnel_von_app")
        val EINKAUF_CACHE = stringPreferencesKey("einkauf_cache")
        val WARTESCHLANGE = stringPreferencesKey("einkauf_warteschlange")
        val BEFEHLE_CACHE = stringPreferencesKey("befehle_cache")
        val WIDGET_LAEUFT = stringPreferencesKey("widget_laeuft")
        val WIDGET_ZULETZT = stringPreferencesKey("widget_zuletzt")
        val HANDY_TIMER = stringPreferencesKey("handy_timer")
        val UNTERHALTUNG = stringPreferencesKey("unterhaltung")
    }

    // ------------------------------------------------------------ Verlauf der Unterhaltung

    @Serializable
    private class UnterhaltungDisk(
        val nachrichten: List<Nachricht> = emptyList(),
        val naechsteId: Long = 1,
        val runden: Int = 0,
        val bis: Long = 0,
    )

    /** Der gespeicherte Verlauf (leer, wenn es keinen gibt oder er nicht lesbar ist). */
    suspend fun unterhaltung(): UnterhaltungZustand {
        val roh = context.einstellungen.data.first()[K.UNTERHALTUNG] ?: return UnterhaltungZustand()
        return try {
            val d = Api.json.decodeFromString(UnterhaltungDisk.serializer(), roh)
            UnterhaltungZustand(nachrichten = d.nachrichten, naechsteId = d.naechsteId, gedaechtnisRunden = d.runden, gedaechtnisBis = d.bis)
        } catch (e: Exception) {
            UnterhaltungZustand()
        }
    }

    suspend fun unterhaltungSpeichern(z: UnterhaltungZustand) {
        val k = UnterhaltungLogik.kuerzen(z)
        context.einstellungen.edit {
            if (k.nachrichten.isEmpty()) it.remove(K.UNTERHALTUNG)
            else it[K.UNTERHALTUNG] = Api.json.encodeToString(
                UnterhaltungDisk.serializer(), UnterhaltungDisk(k.nachrichten, k.naechsteId, k.gedaechtnisRunden, k.gedaechtnisBis),
            )
        }
    }

    // ------------------------------------------------------------ Timer auf dem Handy

    private fun timerLesen(p: Preferences): List<HandyTimer> = p[K.HANDY_TIMER]?.let {
        try {
            Api.json.decodeFromString(HandyTimerListe.serializer(), it).timer
        } catch (e: Exception) {
            emptyList()
        }
    } ?: emptyList()

    suspend fun handyTimer(): List<HandyTimer> = timerLesen(context.einstellungen.data.first())

    /** Lesen und schreiben in einem Schritt (App, Widget und Wecker können gleichzeitig ändern). */
    suspend fun handyTimerAendern(aendern: (List<HandyTimer>) -> List<HandyTimer>): List<HandyTimer> {
        var neu = emptyList<HandyTimer>()
        context.einstellungen.edit { p ->
            neu = aendern(timerLesen(p))
            p[K.HANDY_TIMER] = Api.json.encodeToString(HandyTimerListe.serializer(), HandyTimerListe(neu))
        }
        return neu
    }

    private fun befehleLesen(roh: String?): List<Befehl>? = roh?.let {
        try {
            Api.json.decodeFromString(BefehlListe.serializer(), it).befehle
        } catch (e: Exception) {
            null
        }
    }

    /**
     * Was die Schnellzugriff-Widgets zeigen – als Flow, damit sie sich bei jeder Änderung neu zeichnen:
     * Kacheln vom Pi (zwischengespeichert) und eigene, welche gerade läuft und was zuletzt herauskam.
     */
    val schnellzugriff: Flow<SchnellzugriffDaten> = context.einstellungen.data.map { p ->
        SchnellzugriffDaten(
            gekoppelt = p[K.ADRESSE] != null && p[K.SCHLUESSEL] != null,
            kacheln = BefehleLogik.kacheln(befehleLesen(p[K.BEFEHLE_CACHE]) ?: emptyList(), befehleLesen(p[K.EIGENE]) ?: emptyList()),
            laeuft = p[K.WIDGET_LAEUFT]?.takeIf { it.isNotEmpty() },
            zuletzt = p[K.WIDGET_ZULETZT]?.let {
                try {
                    Api.json.decodeFromString(WidgetZuletzt.serializer(), it)
                } catch (e: Exception) {
                    null
                }
            },
        )
    }

    /** Widget: Kachel läuft (titel) bzw. ist fertig (null) – mit dem Ergebnis. */
    suspend fun widgetStand(laeuft: String?, zuletzt: WidgetZuletzt? = null) {
        context.einstellungen.edit {
            it[K.WIDGET_LAEUFT] = laeuft ?: ""
            if (zuletzt != null) it[K.WIDGET_ZULETZT] = Api.json.encodeToString(WidgetZuletzt.serializer(), zuletzt)
        }
    }

    /** Eigene Schnellbefehle – nur auf diesem Handy. */
    val eigeneBefehle: Flow<List<Befehl>> = context.einstellungen.data.map { p ->
        p[K.EIGENE]?.let {
            try {
                Api.json.decodeFromString(BefehlListe.serializer(), it).befehle
            } catch (e: Exception) {
                emptyList()
            }
        } ?: emptyList()
    }

    suspend fun eigeneBefehleSpeichern(liste: List<Befehl>) {
        context.einstellungen.edit { it[K.EIGENE] = Api.json.encodeToString(BefehlListe.serializer(), BefehlListe(liste)) }
    }

    val vorlieben: Flow<Vorlieben> = context.einstellungen.data.map { p ->
        Vorlieben(
            imWohnzimmer = p[K.WOHNZIMMER] ?: false,
            spracheingabe = Spracheingabe.entries.find { it.name == p[K.EINGABE] } ?: Spracheingabe.ANDROID,
            vorlesen = Vorlesen.entries.find { it.name == p[K.VORLESEN] } ?: Vorlesen.SPRACHE,
            pvSensor = p[K.PV_SENSOR] ?: "",
            sprachausgabe = Sprachausgabe.entries.find { it.name == p[K.AUSGABE] } ?: Vorlieben().sprachausgabe,
            vorlesenSofort = p[K.VORLESEN_SOFORT] ?: true,
            autoVpn = p[K.AUTO_VPN] ?: true,
            nacht = p[K.NACHT] ?: true,
            tunnel = p[K.TUNNEL] ?: "Zuhause",
        )
    }

    suspend fun vorliebenSpeichern(v: Vorlieben) {
        context.einstellungen.edit {
            it[K.WOHNZIMMER] = v.imWohnzimmer
            it[K.EINGABE] = v.spracheingabe.name
            it[K.VORLESEN] = v.vorlesen.name
            it[K.PV_SENSOR] = v.pvSensor
            it[K.AUSGABE] = v.sprachausgabe.name
            it[K.VORLESEN_SOFORT] = v.vorlesenSofort
            it[K.AUTO_VPN] = v.autoVpn
            it[K.NACHT] = v.nacht
            it[K.TUNNEL] = v.tunnel
        }
    }

    // ------------------------------------------------------------ offline

    /** Hat die App den Tunnel eingeschaltet? Dann schaltet sie ihn auch wieder aus – sonst nie. */
    suspend fun tunnelVonApp(): Boolean = context.einstellungen.data.first()[K.TUNNEL_VON_APP] ?: false

    suspend fun tunnelVonAppSetzen(ja: Boolean) {
        context.einstellungen.edit { it[K.TUNNEL_VON_APP] = ja }
    }

    /** Letzte bekannte Liste vom Pi – für den Offline-Modus. */
    suspend fun einkaufCache(): List<String>? = cacheLesen(context.einstellungen.data.first())

    private fun cacheLesen(p: Preferences): List<String>? = p[K.EINKAUF_CACHE]?.let {
        try {
            Api.json.decodeFromString(EinkaufListe.serializer(), it).artikel
        } catch (e: Exception) {
            null
        }
    }

    private fun warteschlangeLesen(p: Preferences): List<Aenderung> = p[K.WARTESCHLANGE]?.let {
        try {
            Api.json.decodeFromString(Warteschlange.serializer(), it).aenderungen
        } catch (e: Exception) {
            emptyList()
        }
    } ?: emptyList()

    /**
     * Alles, was das Widget zeigt – als Flow, damit es sich bei jeder Änderung neu zeichnet (Glance ruft
     * provideGlance nur beim Start einer Sitzung auf; einmal gelesene Werte blieben sonst stehen).
     */
    val widgetDaten: Flow<WidgetDaten> = context.einstellungen.data.map { p ->
        val ws = warteschlangeLesen(p)
        WidgetDaten(
            gekoppelt = p[K.ADRESSE] != null && p[K.SCHLUESSEL] != null,
            artikel = cacheLesen(p)?.let { EinkaufLogik.anwenden(it, ws) },
            warten = ws.size,
        )
    }

    /** Offene und erledigte Einträge vom letzten Mal. */
    suspend fun einkaufCacheGanz(): EinkaufListe? = context.einstellungen.data.first()[K.EINKAUF_CACHE]?.let {
        try {
            Api.json.decodeFromString(EinkaufListe.serializer(), it)
        } catch (e: Exception) {
            null
        }
    }

    suspend fun einkaufCacheSpeichern(artikel: List<String>, erledigt: List<String>) {
        context.einstellungen.edit {
            it[K.EINKAUF_CACHE] = Api.json.encodeToString(EinkaufListe.serializer(), EinkaufListe(artikel, erledigt))
        }
    }

    suspend fun warteschlange(): List<Aenderung> = warteschlangeLesen(context.einstellungen.data.first())

    /**
     * Änderungen anhängen – in einem Schritt gelesen und geschrieben, damit App und Widget sich nicht gegenseitig
     * überschreiben. Gibt die ganze Warteschlange zurück.
     */
    suspend fun warteschlangeAnhaengen(neu: List<Aenderung>): List<Aenderung> {
        var ergebnis = emptyList<Aenderung>()
        context.einstellungen.edit { p ->
            ergebnis = warteschlangeLesen(p) + neu
            p[K.WARTESCHLANGE] = Api.json.encodeToString(Warteschlange.serializer(), Warteschlange(ergebnis))
        }
        return ergebnis
    }

    suspend fun warteschlangeSpeichern(ws: List<Aenderung>) {
        context.einstellungen.edit { it[K.WARTESCHLANGE] = Api.json.encodeToString(Warteschlange.serializer(), Warteschlange(ws)) }
    }

    /** Schnellbefehle vom Pi – damit offline die Kacheln (gesperrt) sichtbar bleiben. */
    suspend fun befehleCache(): List<Befehl>? = context.einstellungen.data.first()[K.BEFEHLE_CACHE]?.let {
        try {
            Api.json.decodeFromString(BefehlListe.serializer(), it).befehle
        } catch (e: Exception) {
            null
        }
    }

    suspend fun befehleCacheSpeichern(liste: List<Befehl>) {
        context.einstellungen.edit { it[K.BEFEHLE_CACHE] = Api.json.encodeToString(BefehlListe.serializer(), BefehlListe(liste)) }
    }

    /** Verbindung ohne Flow – für die Arbeit im Hintergrund. */
    suspend fun verbindungJetzt(): Verbindung? = verbindung.first()
    suspend fun vorliebenJetzt(): Vorlieben = vorlieben.first()

    val verbindung: Flow<Verbindung?> = context.einstellungen.data.map { p -> lesen(p) }

    private fun lesen(p: Preferences): Verbindung? {
        val adresse = p[K.ADRESSE] ?: return null
        val schluessel = p[K.SCHLUESSEL]?.let { Tresor.entschluesseln(it) } ?: return null
        return Verbindung(adresse, schluessel, p[K.NAME] ?: "Assistent", p[K.GERAET] ?: "")
    }

    suspend fun speichern(v: Verbindung) {
        val verschluesselt = Tresor.verschluesseln(v.schluessel)
        context.einstellungen.edit {
            it[K.ADRESSE] = v.adresse
            it[K.NAME] = v.name
            it[K.GERAET] = v.geraetename
            it[K.SCHLUESSEL] = verschluesselt
        }
    }

    /** Kopplung löschen; Vorlieben (Vorlesen, Spracheingabe …) bleiben. */
    suspend fun vergessen() {
        context.einstellungen.edit {
            it.remove(K.ADRESSE)
            it.remove(K.NAME)
            it.remove(K.SCHLUESSEL)
        }
    }
}

/** AES-GCM mit einem Schlüssel aus dem Android-Keystore. */
private object Tresor {
    private const val ALIAS = "wohnzimmer_zugang"
    private const val IV_LAENGE = 12

    private fun schluessel(): SecretKey {
        val ks = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        (ks.getEntry(ALIAS, null) as? KeyStore.SecretKeyEntry)?.let { return it.secretKey }
        val gen = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore")
        gen.init(
            KeyGenParameterSpec.Builder(ALIAS, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                .build()
        )
        return gen.generateKey()
    }

    fun verschluesseln(klartext: String): String {
        val c = Cipher.getInstance("AES/GCM/NoPadding")
        c.init(Cipher.ENCRYPT_MODE, schluessel())
        return Base64.encodeToString(c.iv + c.doFinal(klartext.toByteArray()), Base64.NO_WRAP)
    }

    /** null, wenn es nicht mehr geht (z. B. App-Daten aus einer Sicherung auf einem anderen Gerät). */
    fun entschluesseln(gespeichert: String): String? = try {
        val roh = Base64.decode(gespeichert, Base64.NO_WRAP)
        val c = Cipher.getInstance("AES/GCM/NoPadding")
        c.init(Cipher.DECRYPT_MODE, schluessel(), GCMParameterSpec(128, roh, 0, IV_LAENGE))
        String(c.doFinal(roh, IV_LAENGE, roh.size - IV_LAENGE))
    } catch (e: Exception) {
        Log.w("Speicher", "Zugangsschlüssel nicht lesbar – bitte neu koppeln", e)
        null
    }
}
