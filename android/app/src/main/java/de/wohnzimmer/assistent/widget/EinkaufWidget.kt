package de.wohnzimmer.assistent.widget

import android.content.Context
import android.content.Intent
import android.net.Uri
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import kotlinx.coroutines.flow.first
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.glance.ColorFilter
import androidx.glance.GlanceId
import androidx.glance.GlanceModifier
import androidx.glance.Image
import androidx.glance.ImageProvider
import androidx.glance.action.ActionParameters
import androidx.glance.action.actionParametersOf
import androidx.glance.action.clickable
import androidx.glance.appwidget.GlanceAppWidget
import androidx.glance.appwidget.GlanceAppWidgetReceiver
import androidx.glance.appwidget.action.ActionCallback
import androidx.glance.appwidget.action.actionRunCallback
import androidx.glance.appwidget.action.actionStartActivity
import androidx.glance.appwidget.cornerRadius
import androidx.glance.appwidget.lazy.LazyColumn
import androidx.glance.appwidget.lazy.items
import androidx.glance.appwidget.provideContent
import androidx.glance.appwidget.updateAll
import androidx.glance.background
import androidx.glance.layout.Alignment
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
import de.wohnzimmer.assistent.MainActivity
import de.wohnzimmer.assistent.R
import de.wohnzimmer.assistent.daten.Aenderung
import de.wohnzimmer.assistent.daten.EinkaufLogik
import de.wohnzimmer.assistent.daten.Speicher

/**
 * Einkaufsliste auf dem Startbildschirm: zeigt die zuletzt bekannte Liste (samt offline Abgehaktem), Antippen hakt ab.
 * Abgehaktes landet in derselben Warteschlange wie in der App und wird im Hintergrund an den Pi geschickt.
 */
class EinkaufWidget : GlanceAppWidget() {
    override suspend fun provideGlance(context: Context, id: GlanceId) {
        val speicher = Speicher(context)
        val anfang = speicher.widgetDaten.first()
        provideContent {
            val d by speicher.widgetDaten.collectAsState(anfang)
            Inhalt(d.gekoppelt, d.artikel, d.warten)
        }
    }

    companion object {
        val ARTIKEL = ActionParameters.Key<String>("artikel")

        private val PAPIER = ColorProvider(Color(0xFFFBF8F3))
        private val WEISS = ColorProvider(Color.White)
        private val TINTE = ColorProvider(Color(0xFF1C2725))
        private val TINTE2 = ColorProvider(Color(0xFF56625F))
        private val ROT = ColorProvider(Color(0xFFA24F48))
        private val LINIE = ColorProvider(Color(0xFFE3DCCF))

        /** Nach jeder Änderung an Liste oder Warteschlange aufrufen. */
        suspend fun aktualisieren(context: Context) = EinkaufWidget().updateAll(context)
    }

    @Composable
    private fun Inhalt(gekoppelt: Boolean, artikel: List<String>?, warten: Int) {
        val oeffnen = actionStartActivity(
            Intent().setClassName("de.wohnzimmer.assistent", MainActivity::class.java.name)
                .putExtra(MainActivity.EINKAUF_ZEIGEN, true)
        )
        Column(GlanceModifier.fillMaxSize().background(PAPIER).cornerRadius(20.dp).padding(12.dp)) {
            Row(GlanceModifier.fillMaxWidth().clickable(oeffnen), verticalAlignment = Alignment.CenterVertically) {
                Text("Einkaufsliste", style = TextStyle(color = TINTE, fontSize = 16.sp, fontWeight = FontWeight.Bold))
                Spacer(GlanceModifier.width(8.dp))
                Text(
                    when {
                        artikel == null -> ""
                        warten > 0 -> "${artikel.size} offen · $warten warten"
                        else -> "${artikel.size} offen"
                    },
                    style = TextStyle(color = if (warten > 0) ROT else TINTE2, fontSize = 12.sp),
                )
            }
            Spacer(GlanceModifier.height(8.dp))
            when {
                !gekoppelt -> Text("Erst in der App mit dem Wohnzimmer koppeln.", GlanceModifier.clickable(oeffnen),
                    style = TextStyle(color = TINTE2, fontSize = 13.sp))
                artikel == null -> Text("Die Liste kommt, sobald die App sie einmal geladen hat.", GlanceModifier.clickable(oeffnen),
                    style = TextStyle(color = TINTE2, fontSize = 13.sp))
                artikel.isEmpty() -> Text("Die Liste ist leer.", style = TextStyle(color = TINTE2, fontSize = 13.sp))
                else -> LazyColumn(GlanceModifier.fillMaxSize().background(WEISS).cornerRadius(14.dp)) {
                    items(artikel) { a ->
                        Column {
                            Row(
                                GlanceModifier.fillMaxWidth().padding(horizontal = 12.dp, vertical = 9.dp)
                                    .clickable(actionRunCallback<Abhaken>(actionParametersOf(ARTIKEL to a))),
                                verticalAlignment = Alignment.CenterVertically,
                            ) {
                                Image(ImageProvider(R.drawable.ic_kaestchen), contentDescription = "abhaken", modifier = GlanceModifier.size(18.dp))
                                Spacer(GlanceModifier.width(10.dp))
                                Text(a, GlanceModifier.defaultWeight(), style = TextStyle(color = TINTE, fontSize = 14.sp), maxLines = 1)
                                // Link im Eintrag (z. B. ein Rezept): eigener Knopf öffnet den Browser, die Zeile hakt weiter ab
                                EinkaufLogik.ersterLink(a)?.let { link ->
                                    Spacer(GlanceModifier.width(6.dp))
                                    Image(
                                        ImageProvider(R.drawable.ic_extern), contentDescription = "Link öffnen",
                                        modifier = GlanceModifier.size(30.dp).padding(6.dp).cornerRadius(8.dp).background(LINIE)
                                            .clickable(actionStartActivity(Intent(Intent.ACTION_VIEW, Uri.parse(link)).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))),
                                        colorFilter = ColorFilter.tint(TINTE),
                                    )
                                }
                            }
                            Spacer(GlanceModifier.fillMaxWidth().height(1.dp).background(LINIE))
                        }
                    }
                }
            }
        }
    }
}

/** Eintrag im Widget angetippt: wie offline abhaken, dann im Hintergrund abgleichen. */
class Abhaken : ActionCallback {
    override suspend fun onAction(context: Context, glanceId: GlanceId, parameters: ActionParameters) {
        val artikel = parameters[EinkaufWidget.ARTIKEL] ?: return
        Speicher(context).warteschlangeAnhaengen(listOf(Aenderung(hinzu = false, artikel = artikel)))
        EinkaufWidget.aktualisieren(context)
        de.wohnzimmer.assistent.netz.Abgleichen.planen(context)
    }
}

class EinkaufWidgetEmpfaenger : GlanceAppWidgetReceiver() {
    override val glanceAppWidget: GlanceAppWidget = EinkaufWidget()
}
