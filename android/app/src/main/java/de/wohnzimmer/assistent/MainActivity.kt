package de.wohnzimmer.assistent

import android.Manifest
import android.app.KeyguardManager
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.content.pm.PackageManager
import androidx.core.content.ContextCompat
import android.os.Build
import android.os.Bundle
import android.view.WindowManager
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.contract.ActivityResultContracts
import androidx.activity.viewModels
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveableStateHolder
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import de.wohnzimmer.assistent.netz.WireGuard
import de.wohnzimmer.assistent.timer.TimerWecker
import de.wohnzimmer.assistent.ui.Hauptbildschirm
import de.wohnzimmer.assistent.ui.KoppelnBildschirm
import de.wohnzimmer.assistent.ui.Sperrbildschirm
import de.wohnzimmer.assistent.ui.WohnzimmerThema

class MainActivity : ComponentActivity() {
    private val modell: AppModell by viewModels()

    /** Heimnetz (Android 17+), WireGuard-Steuerung und Benachrichtigungen auf einmal erfragen; danach neu verbinden. */
    private val erlaubnisse = registerForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) {
        modell.wgAktualisieren()
        modell.verbindungPruefen()
    }

    /** Beim Start als Assistent ohne Mikrofon-Recht: erst fragen, dann zuhören. */
    private val mikroErlaubnis = registerForActivityResult(ActivityResultContracts.RequestPermission()) { erlaubt ->
        if (erlaubt) modell.alsAssistentGestartet(zuhoeren = true)
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        enableEdgeToEdge()
        super.onCreate(savedInstanceState)
        if (savedInstanceState == null) {
            val wg = WireGuard(this)
            val fehlen = listOfNotNull(
                LokalesNetz.RECHT.takeIf { LokalesNetz.fehlt(this) },
                WireGuard.RECHT.takeIf { wg.installiert() && !wg.darf() },
                // Timer auf dem Handy klingeln über eine Benachrichtigung (Android 13+ fragt einmal)
                Manifest.permission.POST_NOTIFICATIONS.takeIf { !TimerWecker.darfMelden(this) },
            )
            if (fehlen.isNotEmpty()) erlaubnisse.launch(fehlen.toTypedArray())
            linkVerarbeiten(intent)
        }
        setContent {
            val v by modell.vorlieben.collectAsStateWithLifecycle()
            // Statusleisten-Symbole passend zum gewählten Schema (nicht zum System)
            androidx.compose.runtime.DisposableEffect(v.nacht) {
                enableEdgeToEdge(
                    statusBarStyle = if (v.nacht) androidx.activity.SystemBarStyle.dark(android.graphics.Color.TRANSPARENT)
                        else androidx.activity.SystemBarStyle.light(android.graphics.Color.TRANSPARENT, android.graphics.Color.TRANSPARENT),
                    navigationBarStyle = if (v.nacht) androidx.activity.SystemBarStyle.dark(android.graphics.Color.TRANSPARENT)
                        else androidx.activity.SystemBarStyle.light(android.graphics.Color.TRANSPARENT, android.graphics.Color.TRANSPARENT),
                )
                onDispose {}
            }
            // Hört zu, antwortet oder spricht: Bildschirm nicht ausgehen lassen (sonst verstummt die Pi-Stimme)
            val beschaeftigt by modell.beschaeftigt.collectAsStateWithLifecycle()
            androidx.compose.runtime.DisposableEffect(beschaeftigt) {
                if (beschaeftigt) window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
                onDispose { window.clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON) }
            }
            WohnzimmerThema(nacht = v.nacht) {
                // Reiter und angefangener Text der App bleiben über den Sperrbildschirm hinweg erhalten
                val merker = rememberSaveableStateHolder()
                if (gesperrt) Sperrbildschirm(modell, onEntsperren = ::entsperren)
                else merker.SaveableStateProvider("app") { App(modell) }
            }
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        linkVerarbeiten(intent)
    }

    override fun onStart() {
        super.onStart()
        gesperrtLesen()
        ContextCompat.registerReceiver(this, entsperrt, IntentFilter(Intent.ACTION_USER_PRESENT), ContextCompat.RECEIVER_EXPORTED)
    }

    override fun onResume() {
        super.onResume()
        gesperrtLesen()
    }

    override fun onStop() {
        super.onStop()
        unregisterReceiver(entsperrt)
        // Bildschirm aus oder App verlassen: beim nächsten Einschalten kommt wieder der normale Sperrbildschirm
        if (!isChangingConfigurations) ueberSperrbildschirm(false)
    }

    /** Handy gesperrt (PIN, Finger …)? Dann zeigt die App nur [Sperrbildschirm] statt Verlauf, Listen und Einstellungen. */
    private var gesperrt by mutableStateOf(false)

    private fun gesperrtLesen() {
        gesperrt = getSystemService(KeyguardManager::class.java).isDeviceLocked
    }

    private val entsperrt = object : BroadcastReceiver() {
        override fun onReceive(context: Context, intent: Intent) = gesperrtLesen()
    }

    /**
     * Als Assistent bei gesperrtem Handy: über dem Sperrbildschirm zeigen. Sonst läuft die App unsichtbar dahinter und
     * zählt als Hintergrund-App – Android schaltet dann die Pi-Stimme stumm bzw. sperrt das Netz (Handy-Stimme sprang ein).
     */
    private fun ueberSperrbildschirm(an: Boolean) {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O_MR1) {
            setShowWhenLocked(an)
            setTurnScreenOn(an)
        } else {
            @Suppress("DEPRECATION")
            val flags = WindowManager.LayoutParams.FLAG_SHOW_WHEN_LOCKED or WindowManager.LayoutParams.FLAG_TURN_SCREEN_ON
            if (an) window.addFlags(flags) else window.clearFlags(flags)
        }
    }

    private fun entsperren() = getSystemService(KeyguardManager::class.java).requestDismissKeyguard(this, null)

    /**
     * QR-Code mit der Kamera-App gescannt → wohnzimmer://koppeln?… koppelt gleich.
     * „Teilen → Wohnzimmer“ → Text ins Eingabefeld der Einkaufsliste. Widget-Kopf → Einkaufsliste nach vorne.
     */
    private fun linkVerarbeiten(intent: Intent?) {
        when {
            intent == null -> Unit
            intent.action == Intent.ACTION_VIEW -> intent.dataString?.let { modell.kopplungslink(it) }
            intent.action == Intent.ACTION_SEND -> intent.getStringExtra(Intent.EXTRA_TEXT)?.let { modell.geteilt(it) }
            intent.getBooleanExtra(EINKAUF_ZEIGEN, false) -> modell.einkaufNachVorne()
            intent.getBooleanExtra(BEFEHLE_ZEIGEN, false) -> modell.befehleNachVorne()
            intent.action == Intent.ACTION_ASSIST -> {
                gesperrtLesen()
                ueberSperrbildschirm(true)
                // Als Standard-Assistent aufgerufen: Unterhaltung nach vorne und gleich zuhören (wenn das Mikro darf)
                val mikro = ContextCompat.checkSelfPermission(this, Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED
                modell.alsAssistentGestartet(zuhoeren = mikro)
                if (!mikro) mikroErlaubnis.launch(Manifest.permission.RECORD_AUDIO)
            }
        }
    }

    companion object {
        const val EINKAUF_ZEIGEN = "einkauf_zeigen"
        const val BEFEHLE_ZEIGEN = "befehle_zeigen"
    }
}

@Composable
fun App(modell: AppModell) {
    val zugang by modell.zugang.collectAsStateWithLifecycle()
    when (val z = zugang) {
        Zugang.Laden -> Box(Modifier.fillMaxSize())
        Zugang.Ungekoppelt -> KoppelnBildschirm(modell)
        is Zugang.Gekoppelt -> Hauptbildschirm(z.verbindung, modell)
    }
}
