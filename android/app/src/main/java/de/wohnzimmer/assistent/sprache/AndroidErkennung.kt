package de.wohnzimmer.assistent.sprache

import android.content.Context
import android.content.Intent
import android.os.Bundle
import android.speech.RecognitionListener
import android.speech.RecognizerIntent
import android.speech.SpeechRecognizer

/**
 * Spracheingabe „Android“: die Spracherkennung des Handys (meist Google), Deutsch, mit Zwischenergebnissen.
 * Muss auf dem Hauptthread benutzt werden.
 */
class AndroidErkennung(private val context: Context) {
    private var erkenner: SpeechRecognizer? = null

    fun verfuegbar(): Boolean = SpeechRecognizer.isRecognitionAvailable(context)

    fun starten(zwischendurch: (String) -> Unit, fertig: (String) -> Unit, fehler: (String) -> Unit) {
        abbrechen()
        val e = SpeechRecognizer.createSpeechRecognizer(context)
        erkenner = e
        e.setRecognitionListener(object : RecognitionListener {
            override fun onPartialResults(b: Bundle?) {
                b?.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION)?.firstOrNull()?.let(zwischendurch)
            }

            override fun onResults(b: Bundle?) {
                fertig(b?.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION)?.firstOrNull().orEmpty())
                abbrechen()
            }

            override fun onError(code: Int) {
                when (code) {
                    SpeechRecognizer.ERROR_NO_MATCH, SpeechRecognizer.ERROR_SPEECH_TIMEOUT -> fertig("")
                    SpeechRecognizer.ERROR_INSUFFICIENT_PERMISSIONS -> fehler("Die App darf das Mikrofon nicht benutzen.")
                    SpeechRecognizer.ERROR_NETWORK, SpeechRecognizer.ERROR_NETWORK_TIMEOUT, SpeechRecognizer.ERROR_SERVER ->
                        fehler("Die Spracherkennung des Handys ist gerade nicht erreichbar – in den Einstellungen auf „Remote“ umstellen?")
                    else -> fehler("Spracherkennung fehlgeschlagen (Fehler $code).")
                }
                abbrechen()
            }

            override fun onReadyForSpeech(p: Bundle?) = Unit
            override fun onBeginningOfSpeech() = Unit
            override fun onRmsChanged(db: Float) = Unit
            override fun onBufferReceived(b: ByteArray?) = Unit
            override fun onEndOfSpeech() = Unit
            override fun onEvent(t: Int, p: Bundle?) = Unit
        })
        e.startListening(Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH).apply {
            putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
            putExtra(RecognizerIntent.EXTRA_LANGUAGE, "de-DE")
            putExtra(RecognizerIntent.EXTRA_PARTIAL_RESULTS, true)
        })
    }

    /** Zuhören beenden; das bis dahin Gesagte kommt noch als Ergebnis. */
    fun beenden() {
        erkenner?.stopListening()
    }

    fun abbrechen() {
        erkenner?.destroy()
        erkenner = null
    }
}
