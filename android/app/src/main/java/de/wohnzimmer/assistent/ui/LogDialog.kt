package de.wohnzimmer.assistent.ui

import android.content.Intent
import androidx.compose.foundation.background
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import de.wohnzimmer.assistent.AppModell

/**
 * „Log anzeigen“ (Einstellungen): die letzten Zeilen aus dem Log des Pi – wie im Webinterface unter System → Logs.
 * Suche filtert auf dem Pi, „Teilen“ gibt den Text z. B. an einen Messenger weiter. Neueste Zeilen stehen unten.
 */
@Composable
fun LogDialog(modell: AppModell, onSchliessen: () -> Unit) {
    val z by modell.log.collectAsStateWithLifecycle()
    var suche by remember { mutableStateOf(z.suche) }
    LaunchedEffect(Unit) { modell.logLaden(suche) }
    val context = LocalContext.current

    Dialog(onDismissRequest = onSchliessen, properties = DialogProperties(usePlatformDefaultWidth = false)) {
        Surface(Modifier.fillMaxSize(), color = MaterialTheme.colorScheme.surface) {
            Column(Modifier.fillMaxSize().safeDrawingPadding().padding(12.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text("Log des Assistenten", style = MaterialTheme.typography.titleLarge, modifier = Modifier.weight(1f))
                    TextButton(onClick = onSchliessen) { Text("Schließen") }
                }
                OutlinedTextField(
                    value = suche, onValueChange = { suche = it }, singleLine = true, modifier = Modifier.fillMaxWidth(),
                    label = { Text("Suchen (z. B. WARNING, Timer, Groq)") },
                    keyboardOptions = KeyboardOptions(imeAction = ImeAction.Search),
                    keyboardActions = KeyboardActions(onSearch = { modell.logLaden(suche) }),
                )
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    TextButton(onClick = { modell.logLaden(suche) }, enabled = !z.laedt) { Text("Neu laden") }
                    TextButton(
                        onClick = {
                            val teilen = Intent(Intent.ACTION_SEND).setType("text/plain").putExtra(Intent.EXTRA_TEXT, z.text.orEmpty())
                            context.startActivity(Intent.createChooser(teilen, "Log teilen"))
                        },
                        enabled = !z.text.isNullOrEmpty(),
                    ) { Text("Teilen") }
                }
                if (z.laedt) LinearProgressIndicator(Modifier.fillMaxWidth().height(2.dp))
                z.fehler?.let { Meldung(it, fehler = true) }
                val senkrecht = rememberScrollState()
                // Neueste Zeilen unten: nach dem Laden ans Ende springen
                LaunchedEffect(z.text) { senkrecht.scrollTo(senkrecht.maxValue) }
                Box(
                    Modifier.weight(1f).fillMaxWidth().clip(RoundedCornerShape(12.dp))
                        .background(MaterialTheme.colorScheme.surfaceContainerLow).padding(10.dp),
                ) {
                    val text = z.text
                    when {
                        text == null -> Unit
                        text.isBlank() -> Text(
                            if (suche.isBlank()) "Das Log ist leer." else "Keine Zeile enthält „${suche.trim()}“.",
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                        else -> SelectionContainer {
                            Text(
                                text, fontFamily = FontFamily.Monospace, fontSize = 11.sp, lineHeight = 15.sp, softWrap = false,
                                modifier = Modifier.verticalScroll(senkrecht).horizontalScroll(rememberScrollState()),
                            )
                        }
                    }
                }
            }
        }
    }
}
