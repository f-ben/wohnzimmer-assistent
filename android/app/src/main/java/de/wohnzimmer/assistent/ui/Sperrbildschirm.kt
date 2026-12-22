package de.wohnzimmer.assistent.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import de.wohnzimmer.assistent.AppModell
import de.wohnzimmer.assistent.R
import de.wohnzimmer.assistent.Ziel
import de.wohnzimmer.assistent.daten.UnterhaltungLogik

/**
 * Als Assistent bei gesperrtem Handy: nur die gerade gestellte Frage und ihre Antwort, dazu Mikrofon und „Entsperren“.
 * Verlauf, Listen, Einstellungen, Bilder und Links gibt es erst nach dem Entsperren.
 */
@Composable
fun Sperrbildschirm(modell: AppModell, onEntsperren: () -> Unit) {
    val z by modell.unterhaltung.collectAsStateWithLifecycle()
    val ab by modell.gesperrtAb.collectAsStateWithLifecycle()
    val nachrichten = UnterhaltungLogik.beiGesperrt(z, ab)
    val rollen = rememberScrollState()
    LaunchedEffect(nachrichten.lastOrNull()?.text?.length, rollen.maxValue) { rollen.animateScrollTo(rollen.maxValue) }
    val mikro = mitMikrofon { modell.zuhoeren(Ziel.FRAGE) }

    Surface(Modifier.fillMaxSize(), color = MaterialTheme.colorScheme.background) {
        Column(Modifier.safeDrawingPadding().padding(horizontal = 20.dp, vertical = 16.dp)) {
            Text("Wohnzimmer", fontSize = 22.sp, fontWeight = FontWeight.Bold, color = MaterialTheme.colorScheme.onBackground)
            Column(
                Modifier.weight(1f).fillMaxWidth().verticalScroll(rollen).padding(vertical = 16.dp),
                verticalArrangement = Arrangement.spacedBy(12.dp),
            ) {
                nachrichten.forEach { n ->
                    when {
                        n.laeuft && n.text.isBlank() -> Tippt()
                        n.vonMir -> Text(n.text, fontSize = 15.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                        else -> {
                            if (n.text.isNotBlank()) Text(n.text.trim(), fontSize = 19.sp, lineHeight = 26.sp,
                                color = if (n.fehler) MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.onBackground)
                            if (n.bilder.isNotEmpty() || n.videos.isNotEmpty()) Text("Bilder und Videos nach dem Entsperren.",
                                fontSize = 13.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                        }
                    }
                }
                if (z.hoert) Text(z.zwischentext.ifEmpty { "Hört zu …" }, fontSize = 15.sp, color = MaterialTheme.colorScheme.primary)
                z.hinweis?.let { Text(it, fontSize = 14.sp, color = MaterialTheme.colorScheme.onSurfaceVariant) }
            }
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically) {
                OutlinedButton(onClick = onEntsperren) { Text("Entsperren") }
                when {
                    z.antwortLaeuft -> MikroKnopf(R.drawable.ic_stopp, "Antwort abbrechen", hoert = false, onKlick = modell::antwortAbbrechen)
                    z.hoert -> MikroKnopf(R.drawable.ic_mikro, "Fertig gesprochen", hoert = true, onKlick = modell::zuhoerenBeenden)
                    else -> MikroKnopf(R.drawable.ic_mikro, "Sprechen", hoert = false, onKlick = mikro)
                }
            }
        }
    }
}
