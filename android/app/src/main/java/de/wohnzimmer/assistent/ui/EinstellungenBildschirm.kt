package de.wohnzimmer.assistent.ui

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Row
import androidx.compose.material3.RadioButton
import androidx.compose.ui.Alignment
import de.wohnzimmer.assistent.sprache.Sprachausgabe
import de.wohnzimmer.assistent.sprache.Spracheingabe
import de.wohnzimmer.assistent.netz.WireGuard
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.material3.Switch
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.OutlinedTextField
import androidx.compose.ui.text.input.ImeAction
import de.wohnzimmer.assistent.sprache.Vorlesen
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import de.wohnzimmer.assistent.StandardAssistent
import androidx.lifecycle.compose.LifecycleResumeEffect
import androidx.compose.ui.platform.LocalContext
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import de.wohnzimmer.assistent.AppModell
import de.wohnzimmer.assistent.daten.AnhangLogik
import de.wohnzimmer.assistent.daten.Verbindung
import de.wohnzimmer.assistent.daten.KiModellZustand
import androidx.compose.foundation.layout.Box
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem

@Composable
fun EinstellungenBildschirm(verbindung: Verbindung, modell: AppModell) {
    val z by modell.einstellungen.collectAsStateWithLifecycle()
    val vorlieben by modell.vorlieben.collectAsStateWithLifecycle()
    val netz by modell.netz.collectAsStateWithLifecycle()
    val wgErlauben = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { modell.wgAktualisieren() }
    LaunchedEffect(Unit) { modell.wgAktualisieren() }
    var fragen by remember { mutableStateOf(false) }
    val anhangBytes by modell.anhangBytes.collectAsStateWithLifecycle()
    var freigeben by remember { mutableStateOf(false) }
    var logOffen by remember { mutableStateOf(false) }

    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState())) {
    Kopf("Einstellungen", "Verbindung, KI-Modell, Sprache und Kopplung")
    Column(
        Modifier.padding(start = 16.dp, end = 16.dp, bottom = 20.dp),
        verticalArrangement = Arrangement.spacedBy(14.dp),
    ) {
        Card(Modifier.fillMaxWidth(), colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceContainerLow)) {
            Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                Text("Verbindung", style = MaterialTheme.typography.titleMedium)
                Wert("Assistent", verbindung.name)
                Wert("Adresse", verbindung.adresse)
                Wert("Dieses Handy", verbindung.geraetename.ifBlank { "–" })
                Button(onClick = modell::verbindungTesten, enabled = !z.prueft, modifier = Modifier.padding(top = 8.dp)) {
                    if (z.prueft) CircularProgressIndicator(Modifier.size(18.dp), strokeWidth = 2.dp) else Text("Verbindung testen")
                }
                z.meldung?.let { Meldung(it, fehler = z.fehler) }
                // Fehlersuche von unterwegs: dasselbe Log wie im Webinterface unter System → Logs
                OutlinedButton(onClick = { logOffen = true }) { Text("Log anzeigen") }
            }
        }
        KiModellKarte(modell)
        Card(Modifier.fillMaxWidth(), colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceContainerLow)) {
            Row(Modifier.padding(16.dp), verticalAlignment = Alignment.CenterVertically) {
                Column(Modifier.weight(1f)) {
                    Text("Farbschema: " + if (vorlieben.nacht) "Nacht" else "Tag", style = MaterialTheme.typography.titleMedium)
                    Text("Tag = helles Schema wie die Webseite, Nacht = dunkel.",
                        style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
                Switch(checked = vorlieben.nacht, onCheckedChange = { modell.vorliebenAendern(vorlieben.copy(nacht = it)) })
            }
        }
        Card(Modifier.fillMaxWidth(), colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceContainerLow)) {
            Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                Text("Anhänge", style = MaterialTheme.typography.titleMedium)
                Wert("Belegter Speicher", AnhangLogik.groesse(anhangBytes))
                Text("Kopien der Dateien, die du mit Nachrichten geschickt hast – damit sie sich im Verlauf öffnen lassen.",
                    style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                OutlinedButton(onClick = { freigeben = true }, enabled = anhangBytes > 0) { Text("Speicher freigeben") }
            }
        }
        Card(Modifier.fillMaxWidth(), colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceContainerLow)) {
            Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                Text("Spracheingabe", style = MaterialTheme.typography.titleMedium)
                Spracheingabe.entries.forEach { e ->
                    Auswahl(e.titel, e.erklaerung, vorlieben.spracheingabe == e) { modell.vorliebenAendern(vorlieben.copy(spracheingabe = e)) }
                }
                Text("Antworten auf dem Handy vorlesen", style = MaterialTheme.typography.titleMedium, modifier = Modifier.padding(top = 12.dp))
                Vorlesen.entries.forEach { v ->
                    Auswahl(v.titel, null, vorlieben.vorlesen == v) { modell.vorliebenAendern(vorlieben.copy(vorlesen = v)) }
                }
                Text("Sprachausgabe", style = MaterialTheme.typography.titleMedium, modifier = Modifier.padding(top = 12.dp))
                Sprachausgabe.entries.forEach { a ->
                    Auswahl(a.titel, a.erklaerung, vorlieben.sprachausgabe == a) { modell.vorliebenAendern(vorlieben.copy(sprachausgabe = a)) }
                }
                Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.padding(top = 8.dp)) {
                    Column(Modifier.weight(1f)) {
                        Text("Vorlesen, während die Antwort entsteht", style = MaterialTheme.typography.bodyLarge)
                        Text("Satz für Satz, sobald er da ist – „Moment, ich schaue nach“ kommt vor der Suche. Aus: erst die fertige Antwort.",
                            style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                    Switch(checked = vorlieben.vorlesenSofort, onCheckedChange = { modell.vorliebenAendern(vorlieben.copy(vorlesenSofort = it)) })
                }
                Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.padding(top = 8.dp)) {
                    Column(Modifier.weight(1f)) {
                        Text("Antwort auch auf dem Gerät im Raum ausgeben", style = MaterialTheme.typography.bodyLarge)
                        Text("Der Assistent spricht Antworten aus der App zusätzlich über seinen Lautsprecher.",
                            style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                    Switch(checked = vorlieben.imWohnzimmer, onCheckedChange = { modell.vorliebenAendern(vorlieben.copy(imWohnzimmer = it)) })
                }
                Text(
                    "Ist „Antwort auch auf dem Gerät im Raum ausgeben“ an, bleibt das Handy still – sonst käme die Antwort doppelt.",
                    style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        }
        AssistentKarte()
        Card(Modifier.fillMaxWidth(), colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceContainerLow)) {
            Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text("Unterwegs (WireGuard)", style = MaterialTheme.typography.titleMedium)
                Text(
                    when {
                        !netz.wgInstalliert -> "WireGuard-App nicht gefunden. Ohne sie geht die App unterwegs in den Offline-Modus."
                        !netz.wgErlaubt -> "WireGuard ist da, aber diese App darf den Tunnel noch nicht schalten."
                        else -> "WireGuard ist bereit." + if (netz.tunnelVonApp) " Der Tunnel wurde von dieser App eingeschaltet." else ""
                    },
                    style = MaterialTheme.typography.bodyMedium,
                )
                if (netz.wgInstalliert && !netz.wgErlaubt) {
                    Button(onClick = { wgErlauben.launch(WireGuard.RECHT) }) { Text("Erlauben") }
                }
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Column(Modifier.weight(1f)) {
                        Text("Tunnel automatisch einschalten", style = MaterialTheme.typography.bodyLarge)
                        Text("Wenn der Pi nicht antwortet; 2 Minuten nach dem Verlassen der App wieder aus.",
                            style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                    Switch(checked = vorlieben.autoVpn, onCheckedChange = { modell.vorliebenAendern(vorlieben.copy(autoVpn = it)) })
                }
                var tunnel by remember(vorlieben.tunnel) { mutableStateOf(vorlieben.tunnel) }
                OutlinedTextField(
                    value = tunnel, onValueChange = { tunnel = it }, singleLine = true, modifier = Modifier.fillMaxWidth(),
                    label = { Text("Name des Tunnels in WireGuard") },
                    supportingText = { Text("Genau so geschrieben wie in der WireGuard-App.") },
                    keyboardOptions = KeyboardOptions(imeAction = ImeAction.Done),
                    keyboardActions = KeyboardActions(onDone = { modell.vorliebenAendern(vorlieben.copy(tunnel = tunnel.trim().ifEmpty { "Zuhause" })) }),
                )
                if (tunnel.trim() != vorlieben.tunnel) {
                    OutlinedButton(onClick = { modell.vorliebenAendern(vorlieben.copy(tunnel = tunnel.trim().ifEmpty { "Zuhause" })) }) {
                        Text("Tunnelnamen übernehmen")
                    }
                }
                Text(
                    "Wichtig: In der WireGuard-App unter Einstellungen die Fernsteuerung durch andere Apps erlauben " +
                        "(„Allow remote control apps“) – sonst ignoriert WireGuard den Befehl still.",
                    style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        }
        Card(Modifier.fillMaxWidth(), colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceContainerLow)) {
            Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text("Kopplung", style = MaterialTheme.typography.titleMedium)
                Text(
                    "Entkoppeln löscht den Zugang nur auf diesem Handy. Im Webinterface unter System → Handy-App " +
                        "lässt sich das Handy ebenfalls entfernen – zum Beispiel, wenn es verloren gegangen ist.",
                    style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                OutlinedButton(onClick = { fragen = true }, modifier = Modifier.fillMaxWidth()) { Text("Entkoppeln") }
            }
        }
    }
    }

    if (logOffen) LogDialog(modell) { logOffen = false }

    if (freigeben) {
        AlertDialog(
            onDismissRequest = { freigeben = false },
            title = { Text("Speicher freigeben?") },
            text = { Text("Die Kopien aller Anhänge (${AnhangLogik.groesse(anhangBytes)}) werden gelöscht. Im Verlauf bleiben die Nachrichten, die Anhänge lassen sich dann aber nicht mehr öffnen.") },
            confirmButton = { TextButton(onClick = { freigeben = false; modell.anhangSpeicherFreigeben() }) { Text("Löschen") } },
            dismissButton = { TextButton(onClick = { freigeben = false }) { Text("Abbrechen") } },
        )
    }

    if (fragen) {
        AlertDialog(
            onDismissRequest = { fragen = false },
            title = { Text("Entkoppeln?") },
            text = { Text("Danach muss das Handy mit einem neuen Code aus dem Webinterface gekoppelt werden.") },
            confirmButton = { TextButton(onClick = { fragen = false; modell.entkoppeln() }) { Text("Entkoppeln") } },
            dismissButton = { TextButton(onClick = { fragen = false }) { Text("Abbrechen") } },
        )
    }
}

@Composable
private fun Auswahl(titel: String, erklaerung: String?, gewaehlt: Boolean, onWahl: () -> Unit) {
    Row(Modifier.fillMaxWidth().clickable(onClick = onWahl).padding(vertical = 4.dp), verticalAlignment = Alignment.CenterVertically) {
        RadioButton(selected = gewaehlt, onClick = onWahl)
        Column(Modifier.padding(start = 4.dp)) {
            Text(titel, style = MaterialTheme.typography.bodyLarge)
            erklaerung?.let { Text(it, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant) }
        }
    }
}

@Composable
private fun Wert(name: String, wert: String) {
    Column {
        Text(name, style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
        Text(wert, style = MaterialTheme.typography.bodyLarge)
    }
}

/** KI-Modell des Assistenten umstellen – nur das Modell; Anbieter und Server bleiben dem Webinterface vorbehalten. */
@Composable
private fun KiModellKarte(modell: AppModell) {
    val ki by modell.kiModell.collectAsStateWithLifecycle()
    var offen by remember { mutableStateOf(false) }
    LaunchedEffect(Unit) { modell.kiModellLaden() }
    Card(Modifier.fillMaxWidth(), colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceContainerLow)) {
        Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
            Text("KI-Modell", style = MaterialTheme.typography.titleMedium)
            ki.aktiv?.let {
                Wert("Läuft gerade", "${it.modell.ifBlank { "–" }} (${KiModellZustand.anbieterTitel(it.gehirn)})")
            }
            Box(Modifier.padding(top = 4.dp)) {
                OutlinedButton(
                    onClick = { offen = true }, enabled = !ki.laedt && !ki.speichert && ki.liste.isNotEmpty(),
                    modifier = Modifier.fillMaxWidth(),
                ) {
                    if (ki.laedt) CircularProgressIndicator(Modifier.size(18.dp), strokeWidth = 2.dp)
                    else Text(ki.modellTitel.ifBlank { "Modell wählen" }, maxLines = 1)
                }
                DropdownMenu(expanded = offen, onDismissRequest = { offen = false }) {
                    ki.liste.forEach { m ->
                        DropdownMenuItem(
                            text = { Text(m.anzeige, fontWeight = if (m.id == ki.modell) FontWeight.Bold else null) },
                            onClick = { offen = false; modell.kiModellWaehlen(m.id) },
                        )
                    }
                }
            }
            if (ki.hinweis.isNotBlank()) {
                Text(ki.hinweis, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
            Button(onClick = modell::kiModellUebernehmen, enabled = ki.geaendert && !ki.speichert && !ki.laedt,
                modifier = Modifier.padding(top = 4.dp)) {
                if (ki.speichert) CircularProgressIndicator(Modifier.size(18.dp), strokeWidth = 2.dp) else Text("Übernehmen")
            }
            ki.meldung?.let { Meldung(it, fehler = ki.fehler) }
            Text(
                "Beim Übernehmen startet der Assistent neu (etwa 30 Sekunden). Anbieter und Server stellst du im " +
                    "Webinterface unter KI-Agent ein.",
                style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
    }
}

/** Als Standard-Assistent einrichten: Ein/Aus-Taste gedrückt halten startet die App und sie hört zu. */
@Composable
private fun AssistentKarte() {
    val context = LocalContext.current
    var standard by remember { mutableStateOf(StandardAssistent.istStandard(context)) }
    // Nach dem Zurückkommen aus den Einstellungen neu prüfen
    LifecycleResumeEffect(Unit) {
        standard = StandardAssistent.istStandard(context)
        onPauseOrDispose { }
    }
    Card(Modifier.fillMaxWidth(), colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceContainerLow)) {
        Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Text("Assistent des Handys", style = MaterialTheme.typography.titleMedium)
            Text(
                when (standard) {
                    true -> "Eingerichtet: Ein/Aus-Taste gedrückt halten startet die Unterhaltung und die App hört gleich zu."
                    false -> "Ein/Aus-Taste gedrückt halten öffnet noch einen anderen Assistenten."
                    null -> "Ob die App Standard-Assistent ist, lässt sich auf diesem Android nicht prüfen."
                },
                style = MaterialTheme.typography.bodyMedium,
            )
            if (standard != true) {
                Text(
                    "In den Einstellungen unter „Standard-Apps“ → „Digitaler Assistent“ die App „Wohnzimmer“ wählen. " +
                        "Je nach Handy zusätzlich unter „System“ → „Gesten“ (bzw. „Seitentaste“) „Ein/Aus-Taste gedrückt " +
                        "halten“ auf den digitalen Assistenten stellen.",
                    style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                Button(onClick = { StandardAssistent.einrichten(context) }) { Text("Als Standard-Assistent einrichten") }
            }
        }
    }
}
