package de.wohnzimmer.assistent.sprache

import android.content.Context
import android.speech.tts.TextToSpeech
import java.util.Locale

/** Antworten auf dem Handy vorlesen (Sprachausgabe des Handys, Deutsch). */
class Vorleser(context: Context) {
    private var bereit = false
    private val wartend = mutableListOf<String>()
    private var nummer = 0
    private val tts: TextToSpeech = TextToSpeech(context.applicationContext) { status ->
        if (status == TextToSpeech.SUCCESS) {
            bereit = true
            wartend.toList().forEach { anhaengen(it) }
            wartend.clear()
        }
    }.apply { language = Locale.GERMANY }

    /** Neue Antwort: Bisheriges abbrechen und vorlesen. */
    fun sprechen(text: String) {
        stopp()
        anhaengen(text)
    }

    /** Hinten anstellen – für Sätze, die nachkommen, während die Antwort noch entsteht. */
    fun anhaengen(text: String) {
        val sauber = Saetze.ohneEmojis(text.replace(Regex("[*_#`]"), ""))   // Markdown und Emojis nicht vorlesen
        if (sauber.isEmpty()) return
        if (!bereit) {
            wartend += sauber
            return
        }
        tts.speak(sauber, TextToSpeech.QUEUE_ADD, null, "antwort${nummer++}")
    }

    fun stopp() {
        wartend.clear()
        if (bereit) tts.stop()
    }

    fun freigeben() = tts.shutdown()
}

/** Wann die Antwort auf dem Handy vorgelesen wird. */
enum class Vorlesen(val titel: String) {
    AUS("Nie"),
    SPRACHE("Wenn ich gesprochen habe"),
    IMMER("Immer");

    /** Nicht doppelt: Spricht der Assistent schon im Wohnzimmer, bleibt das Handy still. */
    fun jetzt(perSprache: Boolean, imWohnzimmer: Boolean): Boolean =
        !imWohnzimmer && when (this) {
            AUS -> false
            SPRACHE -> perSprache
            IMMER -> true
        }
}

/** Woher der Text kommt, wenn man aufs Mikrofon tippt. */
enum class Spracheingabe(val titel: String, val erklaerung: String) {
    ANDROID("Lokal", "Spracherkennung des Handys – schnell, belastet den Pi nicht."),
    REMOTE("Remote", "Aufnahme geht an den Pi und wird mit dem dort eingestellten Dienst erkannt – wie im Wohnzimmer."),
}

/** Mit welcher Stimme das Handy vorliest. */
enum class Sprachausgabe(val titel: String, val erklaerung: String) {
    LOKAL("Lokal", "Sprachausgabe des Handys – sofort da, auch offline."),
    REMOTE("Remote", "Der Pi spricht mit der dort eingestellten Stimme (wie im Wohnzimmer), das Handy spielt ab."),
}
