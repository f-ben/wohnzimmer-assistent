package de.wohnzimmer.assistent.widget

import android.content.Context
import android.content.Intent
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.glance.ColorFilter
import androidx.glance.GlanceId
import androidx.glance.GlanceModifier
import androidx.glance.Image
import androidx.glance.ImageProvider
import androidx.glance.LocalSize
import androidx.glance.action.ActionParameters
import androidx.glance.action.actionParametersOf
import androidx.glance.action.clickable
import androidx.glance.appwidget.GlanceAppWidget
import androidx.glance.appwidget.GlanceAppWidgetReceiver
import androidx.glance.appwidget.SizeMode
import androidx.glance.appwidget.action.ActionCallback
import androidx.glance.appwidget.action.actionRunCallback
import androidx.glance.appwidget.action.actionStartActivity
import androidx.glance.appwidget.cornerRadius
import androidx.glance.appwidget.lazy.GridCells
import androidx.glance.appwidget.lazy.LazyColumn
import androidx.glance.appwidget.lazy.LazyVerticalGrid
import androidx.glance.appwidget.lazy.items
import androidx.glance.appwidget.provideContent
import androidx.glance.appwidget.updateAll
import androidx.glance.background
import androidx.glance.layout.Alignment
import androidx.glance.layout.Box
import androidx.glance.layout.Column
import androidx.glance.layout.Row
import androidx.glance.layout.Spacer
import androidx.glance.layout.fillMaxSize
import androidx.glance.layout.fillMaxWidth
import androidx.glance.layout.height
import androidx.glance.layout.padding
import androidx.glance.layout.size
import androidx.glance.layout.width
import androidx.glance.text.FontWeight
import androidx.glance.text.Text
import androidx.glance.text.TextStyle
import androidx.glance.unit.ColorProvider
import androidx.work.CoroutineWorker
import androidx.work.ExistingWorkPolicy
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import androidx.work.workDataOf
import de.wohnzimmer.assistent.MainActivity
import de.wohnzimmer.assistent.R
import de.wohnzimmer.assistent.daten.Api
import de.wohnzimmer.assistent.daten.ApiFehler
import de.wohnzimmer.assistent.daten.Kachel
import de.wohnzimmer.assistent.daten.KachelAusfuehrung
import de.wohnzimmer.assistent.daten.SchnellzugriffDaten
import de.wohnzimmer.assistent.daten.Speicher
import de.wohnzimmer.assistent.daten.WidgetZuletzt
import de.wohnzimmer.assistent.timer.TimerWecker
import kotlinx.coroutines.flow.first
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/**
 * Schnellzugriff auf dem Startbildschirm: die Kacheln aus „Befehle“ (vom Pi und eigene) als Liste oder als Kacheln
 * (1 oder 2 Spalten, je nach Breite), beide hoch und runter scrollbar. Antippen führt den Befehl im Hintergrund aus,
 * ohne die App zu öffnen; oben steht, was läuft bzw. was zuletzt herauskam. Antippen dieser Zeile öffnet „Befehle“.
 */
abstract class SchnellzugriffWidget(private val alsKacheln: Boolean) : GlanceAppWidget() {
    override val sizeMode: SizeMode = SizeMode.Exact

    override suspend fun provideGlance(context: Context, id: GlanceId) {
        val speicher = Speicher(context)
        val anfang = speicher.schnellzugriff.first()
        provideContent {
            val d by speicher.schnellzugriff.collectAsState(anfang)
            Inhalt(d, spalten = if (!alsKacheln) 0 else if (LocalSize.current.width >= BREITE_ZWEI_SPALTEN) 2 else 1)
        }
    }

    companion object {
        val TITEL = ActionParameters.Key<String>("titel")
        /** Ab dieser Breite zwei Kacheln nebeneinander. */
        val BREITE_ZWEI_SPALTEN = 230.dp

        private val PAPIER = ColorProvider(Color(0xFFFBF8F3))
        private val WEISS = ColorProvider(Color.White)
        private val TINTE = ColorProvider(Color(0xFF1C2725))
        private val TINTE2 = ColorProvider(Color(0xFF56625F))
        private val ROT = ColorProvider(Color(0xFFA24F48))
        private val LAEUFT = ColorProvider(Color(0xFFFBE9D2))
        private val SYMBOLGRUND = ColorProvider(Color(0xFFF1EBE1))

        private val SYMBOLE = mapOf(
            "licht" to R.drawable.ic_licht, "mond" to R.drawable.ic_mond, "timer" to R.drawable.ic_timer,
            "wetter" to R.drawable.ic_wetter, "sonne" to R.drawable.ic_sonne, "musik" to R.drawable.ic_musik,
            "einkauf" to R.drawable.ic_einkauf,
        )

        fun symbol(name: String) = SYMBOLE[name.lowercase()] ?: R.drawable.ic_befehle

        /** Unterzeile einer Kachel: der Satz bzw. bei Geräten „umschalten“. */
        fun unterzeile(k: Kachel) = if (k.befehl.entity.isNotBlank()) "umschalten" else k.befehl.satz

        /** Nach jeder Änderung an Kacheln oder Widget-Zustand aufrufen. */
        suspend fun aktualisieren(context: Context) {
            SchnellzugriffListe().updateAll(context)
            SchnellzugriffKacheln().updateAll(context)
        }
    }

    @Composable
    private fun Inhalt(d: SchnellzugriffDaten, spalten: Int) {
        val oeffnen = actionStartActivity(
            Intent().setClassName("de.wohnzimmer.assistent", MainActivity::class.java.name).putExtra(MainActivity.BEFEHLE_ZEIGEN, true)
        )
        Column(GlanceModifier.fillMaxSize().background(PAPIER).cornerRadius(20.dp).padding(12.dp)) {
            // Ohne Überschrift „Schnellzugriff“ (Punkt 13) – oben steht nur, was läuft bzw. zuletzt herauskam;
            // Antippen öffnet „Befehle“
            Column(GlanceModifier.fillMaxWidth().clickable(oeffnen)) {
                // Immer da (gleicher Aufbau): Ändert sich der Aufbau, baut der Startbildschirm die Liste neu und sie
                // springt nach oben
                val zeile = when {
                    d.laeuft != null -> "„${d.laeuft}“ läuft …"
                    d.zuletzt != null -> "${d.zuletzt.titel}: ${d.zuletzt.antwort}"
                    else -> "Antippen führt den Befehl aus."
                }
                Text(
                    zeile, GlanceModifier.padding(horizontal = 2.dp), maxLines = 2,
                    style = TextStyle(color = if (d.zuletzt?.fehler == true && d.laeuft == null) ROT else TINTE2, fontSize = 12.sp),
                )
            }
            Spacer(GlanceModifier.height(8.dp))
            when {
                !d.gekoppelt -> Text("Erst in der App mit dem Wohnzimmer koppeln.", GlanceModifier.clickable(oeffnen),
                    style = TextStyle(color = TINTE2, fontSize = 13.sp))
                d.kacheln.isEmpty() -> Text("Noch keine Befehle – sie kommen, sobald die App „Befehle“ einmal geladen hat.",
                    GlanceModifier.clickable(oeffnen), style = TextStyle(color = TINTE2, fontSize = 13.sp))
                spalten == 0 -> LazyColumn(GlanceModifier.fillMaxSize()) {
                    items(d.kacheln, itemId = { it.befehl.titel.hashCode().toLong() }) { k ->
                        Column(GlanceModifier.fillMaxWidth().padding(bottom = 6.dp)) { ListenZeile(k, k.befehl.titel == d.laeuft) }
                    }
                }
                else -> LazyVerticalGrid(GridCells.Fixed(spalten), GlanceModifier.fillMaxSize()) {
                    items(d.kacheln, itemId = { it.befehl.titel.hashCode().toLong() }) { k ->
                        Box(GlanceModifier.padding(3.dp)) { KachelFeld(k, k.befehl.titel == d.laeuft) }
                    }
                }
            }
        }
    }

    @Composable
    private fun Symbol(k: Kachel) {
        Box(GlanceModifier.size(30.dp).background(SYMBOLGRUND).cornerRadius(9.dp), contentAlignment = Alignment.Center) {
            Image(ImageProvider(symbol(k.befehl.symbol)), contentDescription = null, modifier = GlanceModifier.size(17.dp),
                colorFilter = ColorFilter.tint(TINTE))
        }
    }

    @Composable
    private fun ListenZeile(k: Kachel, laeuft: Boolean) {
        Row(
            GlanceModifier.fillMaxWidth().height(52.dp).background(if (laeuft) LAEUFT else WEISS).cornerRadius(14.dp)
                .padding(horizontal = 10.dp).clickable(actionRunCallback<KachelAntippen>(actionParametersOf(TITEL to k.befehl.titel))),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Symbol(k)
            Spacer(GlanceModifier.width(10.dp))
            Column {
                Text(k.befehl.titel, maxLines = 1, style = TextStyle(color = TINTE, fontSize = 14.sp, fontWeight = FontWeight.Medium))
                Text(unterzeile(k), maxLines = 1, style = TextStyle(color = TINTE2, fontSize = 11.5.sp))
            }
        }
    }

    @Composable
    private fun KachelFeld(k: Kachel, laeuft: Boolean) {
        Column(
            GlanceModifier.fillMaxWidth().height(100.dp).background(if (laeuft) LAEUFT else WEISS).cornerRadius(16.dp)
                .padding(10.dp).clickable(actionRunCallback<KachelAntippen>(actionParametersOf(TITEL to k.befehl.titel))),
        ) {
            Symbol(k)
            Spacer(GlanceModifier.height(6.dp))
            Text(k.befehl.titel, maxLines = 1, style = TextStyle(color = TINTE, fontSize = 13.5.sp, fontWeight = FontWeight.Medium))
            Text(unterzeile(k), maxLines = 1, style = TextStyle(color = TINTE2, fontSize = 11.sp))
        }
    }
}

class SchnellzugriffListe : SchnellzugriffWidget(alsKacheln = false)
class SchnellzugriffKacheln : SchnellzugriffWidget(alsKacheln = true)

class SchnellzugriffListeEmpfaenger : GlanceAppWidgetReceiver() {
    override val glanceAppWidget: GlanceAppWidget = SchnellzugriffListe()
}

class SchnellzugriffKachelnEmpfaenger : GlanceAppWidgetReceiver() {
    override val glanceAppWidget: GlanceAppWidget = SchnellzugriffKacheln()
}

/** Kachel im Widget angetippt: sofort „läuft …“ zeigen, ausgeführt wird im Hintergrund (KachelArbeit). */
class KachelAntippen : ActionCallback {
    override suspend fun onAction(context: Context, glanceId: GlanceId, parameters: ActionParameters) {
        val titel = parameters[SchnellzugriffWidget.TITEL] ?: return
        val speicher = Speicher(context)
        // Eins nach dem anderen – außer der letzte Auftrag ist gar nicht mehr da (z. B. vom System beendet)
        val wm = WorkManager.getInstance(context)
        if (speicher.schnellzugriff.first().laeuft != null &&
            wm.getWorkInfosForUniqueWorkFlow(KachelArbeit.NAME).first().any { !it.state.isFinished }) return
        speicher.widgetStand(laeuft = titel)
        SchnellzugriffWidget.aktualisieren(context)
        wm.enqueueUniqueWork(
            KachelArbeit.NAME, ExistingWorkPolicy.REPLACE,
            OneTimeWorkRequestBuilder<KachelArbeit>().setInputData(workDataOf(KachelArbeit.TITEL to titel)).build(),
        )
    }
}

/** Führt die im Widget angetippte Kachel aus und schreibt das Ergebnis für die Anzeige zurück. */
class KachelArbeit(context: Context, params: WorkerParameters) : CoroutineWorker(context, params) {
    override suspend fun doWork(): Result {
        val speicher = Speicher(applicationContext)
        val titel = inputData.getString(TITEL) ?: return Result.success()
        val uhr = SimpleDateFormat("HH:mm", Locale.GERMANY).format(Date())
        val ergebnis = try {
            val v = speicher.verbindungJetzt() ?: throw ApiFehler.NichtGekoppelt()
            val k = speicher.schnellzugriff.first().kacheln.firstOrNull { it.befehl.titel == titel }
                ?: return fertig(speicher, WidgetZuletzt(titel, "Diesen Befehl gibt es nicht mehr.", true, uhr))
            val laut = speicher.vorliebenJetzt().imWohnzimmer
            // Timer-Kacheln stellen den Timer auf dem Handy (wie in der App)
            val e = KachelAusfuehrung.ausfuehren(
                Api(v.adresse, v.schluessel), k.befehl, laut,
                handyTimer = if (laut) null else TimerWecker.fuerPi(applicationContext),
                timer = { TimerWecker.anwenden(applicationContext, it) },
            )
            WidgetZuletzt(titel, e.text, e.fehler, uhr)
        } catch (e: ApiFehler) {
            WidgetZuletzt(titel, if (e is ApiFehler.NichtErreichbar) "Keine Verbindung zum Pi." else e.message ?: "Fehler", true, uhr)
        }
        return fertig(speicher, ergebnis)
    }

    private suspend fun fertig(speicher: Speicher, z: WidgetZuletzt): Result {
        speicher.widgetStand(laeuft = null, zuletzt = z)
        SchnellzugriffWidget.aktualisieren(applicationContext)
        return Result.success()
    }

    companion object {
        const val NAME = "kachel_aus_widget"
        const val TITEL = "titel"
    }
}
