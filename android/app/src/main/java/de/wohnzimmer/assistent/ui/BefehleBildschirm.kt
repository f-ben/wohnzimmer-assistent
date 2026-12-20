package de.wohnzimmer.assistent.ui

import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.combinedClickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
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
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.PathEffect
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import de.wohnzimmer.assistent.AppModell
import de.wohnzimmer.assistent.R
import de.wohnzimmer.assistent.daten.Befehl
import de.wohnzimmer.assistent.daten.BefehleLogik
import de.wohnzimmer.assistent.daten.Kachel
import de.wohnzimmer.assistent.daten.Netz
import androidx.compose.ui.draw.alpha
import kotlinx.coroutines.delay

/** Symbolnamen aus app.befehle → Bild. Unbekannt = Raster-Symbol. */
val SYMBOLE = linkedMapOf(
    "licht" to R.drawable.ic_licht, "mond" to R.drawable.ic_mond, "timer" to R.drawable.ic_timer,
    "wetter" to R.drawable.ic_wetter, "sonne" to R.drawable.ic_sonne, "musik" to R.drawable.ic_musik,
    "einkauf" to R.drawable.ic_einkauf,
)

private fun symbol(name: String) = SYMBOLE[name.lowercase()] ?: R.drawable.ic_befehle

/** Was der lange Druck geöffnet hat: einen vorhandenen Befehl oder (befehl = null) einen neuen. */
private data class Bearbeiten(val kachel: Kachel?)

@Composable
fun BefehleBildschirm(modell: AppModell) {
    val z by modell.befehle.collectAsStateWithLifecycle()
    val netz by modell.netz.collectAsStateWithLifecycle()
    val vorlieben by modell.vorlieben.collectAsStateWithLifecycle()
    val offline = netz.offline
    var bearbeiten by remember { mutableStateOf<Bearbeiten?>(null) }

    LaunchedEffect(Unit) { modell.befehleLaden() }
    LaunchedEffect(Unit) {              // Statuskarte aktuell halten, solange der Bildschirm offen ist
        while (true) {
            modell.statusLaden()
            delay(5_000)
        }
    }

    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState())) {
        Kopf(
            "Befehle", if (offline) "Offline – Befehle gesperrt" else "Antippen = sofort ausführen · lange drücken = ändern",
            knopf = R.drawable.ic_neu, knopfText = "Eigenen Befehl anlegen", onKnopf = { bearbeiten = Bearbeiten(null) },
        )
        Column(Modifier.padding(start = 16.dp, end = 16.dp, bottom = 20.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
            Statuskarte(z.status, z.statusFehler, offline, z.statusUhrzeit)
            Spacer(Modifier.height(4.dp))
            z.fehler?.let { Meldung(it, fehler = true) }
            if (z.geladen && z.alle.isEmpty()) {
                Text("Noch keine Befehle. Mit + einen eigenen anlegen oder auf dem Pi in config.yaml unter app.befehle eintragen.",
                    color = MaterialTheme.colorScheme.onSurfaceVariant, fontSize = 13.sp)
            }
            z.alle.chunked(2).forEach { paar ->
                Row(Modifier.alpha(if (offline) 0.42f else 1f), horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                    paar.forEach { k ->
                        KachelFeld(
                            k, laeuft = z.laeuft == k.befehl.titel, gesperrt = z.laeuft != null || offline,
                            geraet = z.status?.assistent?.geraete?.get(k.befehl.entity),
                            zuletzt = z.zuletzt?.titel == k.befehl.titel, modifier = Modifier.weight(1f),
                            onKlick = { modell.befehlAusfuehren(k.befehl) }, onLang = { bearbeiten = Bearbeiten(k) },
                        )
                    }
                    if (paar.size == 1) Spacer(Modifier.weight(1f))
                }
            }
            if (offline) {
                OfflineKarte(
                    null, "Befehle gehen erst wieder mit Verbindung zum Pi.",
                    knopf = when {
                        netz.netz == Netz.VERBINDET -> "Verbinde …"
                        netz.wgInstalliert -> "VPN „${vorlieben.tunnel}“ starten"
                        else -> "Erneut versuchen"
                    },
                    onKnopf = { if (netz.wgInstalliert) modell.vpnStarten() else modell.verbindungPruefen() },
                )
            }
            z.zuletzt?.takeIf { !offline }?.let { l ->
                val linie = MaterialTheme.colorScheme.outline
                Text(
                    buildString { append("Zuletzt: „${l.titel}“ – ${l.antwort} (${l.uhrzeit})") },
                    Modifier.fillMaxWidth().padding(top = 2.dp)
                        .drawBehind {
                            drawRoundRect(linie.copy(alpha = 0.6f), cornerRadius = CornerRadius(14.dp.toPx()),
                                style = Stroke(1.dp.toPx(), pathEffect = PathEffect.dashPathEffect(floatArrayOf(10f, 8f))))
                        }
                        .padding(horizontal = 12.dp, vertical = 9.dp),
                    fontSize = 12.5.sp, lineHeight = 17.sp,
                    color = if (l.fehler) MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        }
    }

    bearbeiten?.let { b ->
        BefehlDialog(
            b.kachel,
            onSpeichern = { titel, satz, sym, ent -> modell.eigenenBefehlSpeichern(b.kachel?.befehl, titel, satz, sym, ent) },
            geraete = z.haGeraete, geraeteFehler = z.haGeraeteFehler, onGeraeteLaden = modell::haGeraeteLaden,
            onLoeschen = { b.kachel?.let { modell.eigenenBefehlLoeschen(it.befehl) } },
            onZu = { bearbeiten = null },
        )
    }
}

/** Grüne Karte aus dem Mockup: Zustand, letzte Antwort im Wohnzimmer, Ausgabe/Lautstärke/Stromverbrauch, laufende Timer. */
@Composable
private fun Statuskarte(status: de.wohnzimmer.assistent.daten.Status?, fehler: String?, offline: Boolean, uhrzeit: String?) {
    val a = status?.assistent
    val aus = status == null || a == null || offline
    Column(
        Modifier.fillMaxWidth().clip(RoundedCornerShape(20.dp))
            .background(if (aus) Color(0xFF8B938F) else MaterialTheme.colorScheme.primary)
            .padding(horizontal = 16.dp, vertical = 14.dp),
    ) {
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Box(Modifier.size(8.dp).clip(CircleShape).background(if (aus) Color(0xFFD7D2CA) else Color(0xFF8FE0A8)))
            Text(
                when {
                    offline || (status == null && fehler != null) -> "Wohnzimmer · nicht erreichbar"
                    status == null -> "Wohnzimmer · lädt …"
                    else -> "Wohnzimmer · ${BefehleLogik.zustandText(a)}"
                },
                color = Color.White.copy(alpha = 0.9f), fontSize = 13.sp,
            )
        }
        Text(
            when {
                offline && uhrzeit != null -> "Letzter Stand von $uhrzeit"
                offline -> "Kein Stand bekannt"
                status == null -> fehler ?: "…"
                else -> BefehleLogik.grosseZeile(a, System.currentTimeMillis() / 1000.0)
            },
            Modifier.padding(top = 6.dp, bottom = 10.dp), color = Color.White, fontSize = 19.sp, fontWeight = FontWeight.Bold,
            lineHeight = 24.sp, maxLines = 3, overflow = TextOverflow.Ellipsis,
        )
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Wert("Ausgabe", a?.ausgabe ?: "Standard", Modifier.weight(1f))
            Wert("Lautstärke", BefehleLogik.lautstaerke(a?.lautstaerke), Modifier.weight(1f))
            Wert("Stromverbrauch", BefehleLogik.strom(a?.stromKw), Modifier.weight(1f))
        }
        a?.timer?.takeIf { it.isNotEmpty() && !offline }?.let { liste ->   // offline wären die Restzeiten veraltet
            Text(
                "Timer: " + liste.joinToString(" · ") { "${it.name} ${BefehleLogik.restzeit(it.restS)}" },
                Modifier.padding(top = 10.dp), color = Color.White.copy(alpha = 0.9f), fontSize = 13.sp,
            )
        }
    }
}

@Composable
private fun Wert(name: String, wert: String, modifier: Modifier) {
    Column(modifier.clip(RoundedCornerShape(12.dp)).background(Color.White.copy(alpha = 0.13f)).padding(horizontal = 9.dp, vertical = 7.dp)) {
        Text(name, color = Color.White.copy(alpha = 0.8f), fontSize = 10.5.sp)
        Text(wert, color = Color.White, fontSize = 14.sp, fontWeight = FontWeight.Bold, maxLines = 1, overflow = TextOverflow.Ellipsis)
    }
}

@OptIn(ExperimentalFoundationApi::class)
@Composable
private fun KachelFeld(
    k: Kachel, laeuft: Boolean, gesperrt: Boolean, zuletzt: Boolean, modifier: Modifier,
    geraet: de.wohnzimmer.assistent.daten.GeraetZustand? = null,
    onKlick: () -> Unit, onLang: () -> Unit,
) {
    val form = RoundedCornerShape(18.dp)
    // Geräte-Kachel: orange, solange das Licht an ist (wie im Mockup); sonst nach dem Antippen
    val hervor = laeuft || (if (k.befehl.entity.isNotBlank()) geraet?.an == true else zuletzt)
    Column(
        modifier.height(102.dp).clip(form)   // Platz für Symbol, Titel und Unterzeile
            .background(if (hervor) MaterialTheme.colorScheme.secondaryContainer else MaterialTheme.colorScheme.surfaceContainerLow)
            .border(1.dp, if (hervor) Color(0xFFF1CF9F) else MaterialTheme.colorScheme.outlineVariant, form)
            .combinedClickable(enabled = !gesperrt || laeuft, onClick = onKlick, onLongClick = onLang)
            .padding(horizontal = 13.dp, vertical = 12.dp),
        verticalArrangement = Arrangement.SpaceBetween,
    ) {
        Box(
            Modifier.size(32.dp).clip(RoundedCornerShape(10.dp))
                .background(if (hervor) MaterialTheme.colorScheme.secondary else MaterialTheme.colorScheme.surfaceVariant),
            contentAlignment = Alignment.Center,
        ) {
            if (laeuft) CircularProgressIndicator(Modifier.size(16.dp), color = Color.White, strokeWidth = 2.dp)
            else Icon(painterResource(symbol(k.befehl.symbol)), null, Modifier.size(18.dp),
                tint = if (hervor) Color.White else MaterialTheme.colorScheme.onSurface)
        }
        Column {
            Text(k.befehl.titel, fontSize = 13.5.sp, fontWeight = FontWeight.SemiBold, maxLines = 1, overflow = TextOverflow.Ellipsis)
            Text(
                when {
                    laeuft -> "läuft …"
                    k.befehl.entity.isNotBlank() -> BefehleLogik.geraetText(geraet) ?: "umschalten"
                    k.eigen -> "eigener Befehl"
                    else -> k.befehl.satz
                },
                fontSize = 11.sp, color = MaterialTheme.colorScheme.outline, maxLines = 1, overflow = TextOverflow.Ellipsis,
            )
        }
    }
}

/** Anlegen/Ändern eines eigenen Befehls – oder Hinweis, dass ein Befehl vom Pi kommt. */
@Composable
private fun BefehlDialog(
    kachel: Kachel?, onSpeichern: (String, String, String, String) -> Boolean, onLoeschen: () -> Unit, onZu: () -> Unit,
    geraete: List<de.wohnzimmer.assistent.daten.HaGeraet>?, geraeteFehler: String?, onGeraeteLaden: () -> Unit,
) {
    if (kachel != null && !kachel.eigen) {
        AlertDialog(
            onDismissRequest = onZu,
            title = { Text(kachel.befehl.titel) },
            text = {
                Text((if (kachel.befehl.entity.isNotBlank()) "Schaltet ${kachel.befehl.entity} um (an ↔ aus)."
                      else "Schickt: „${kachel.befehl.satz}“") + "\n\nDieser Befehl kommt vom Pi (config.yaml, app.befehle) und lässt " +
                    "sich dort ändern. Ein eigener Befehl mit gleichem Titel ersetzt ihn auf diesem Handy.")
            },
            confirmButton = { TextButton(onClick = onZu) { Text("OK") } },
        )
        return
    }
    var titel by remember { mutableStateOf(kachel?.befehl?.titel ?: "") }
    var satz by remember { mutableStateOf(kachel?.befehl?.satz ?: "") }
    var sym by remember { mutableStateOf(kachel?.befehl?.symbol ?: "") }
    var entity by remember { mutableStateOf(kachel?.befehl?.entity ?: "") }
    var auswahl by remember { mutableStateOf(false) }
    AlertDialog(
        onDismissRequest = onZu,
        title = { Text(if (kachel == null) "Eigener Befehl" else "Befehl ändern") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                OutlinedTextField(titel, { titel = it }, label = { Text("Titel auf der Kachel") }, singleLine = true)
                OutlinedTextField(satz, { satz = it }, label = { Text("Satz an den Assistenten") },
                    placeholder = { Text(if (entity.isBlank()) "Mach das Licht im Flur aus." else "nicht nötig – das Gerät wird umgeschaltet") },
                    enabled = entity.isBlank())
                // Licht/Schalter: dann schaltet die Kachel direkt um, ohne KI
                Box {
                    OutlinedTextField(
                        entity, { entity = it.trim().lowercase() }, singleLine = true,
                        label = { Text("Licht/Schalter (optional)") }, placeholder = { Text("light.wohnzimmer") },
                        isError = !BefehleLogik.entityGueltig(entity),
                        supportingText = { Text("Dann gilt: an → aus, aus → an mit der letzten Helligkeit.") },
                        trailingIcon = {
                            TextButton(onClick = { if (geraete == null) onGeraeteLaden(); auswahl = true }) { Text("Wählen") }
                        },
                    )
                    androidx.compose.material3.DropdownMenu(expanded = auswahl, onDismissRequest = { auswahl = false }) {
                        when {
                            geraeteFehler != null -> androidx.compose.material3.DropdownMenuItem(
                                text = { Text(geraeteFehler) }, onClick = { auswahl = false })
                            geraete == null -> androidx.compose.material3.DropdownMenuItem(
                                text = { Text("Lade Geräte aus Home Assistant …") }, onClick = {})
                            geraete.isEmpty() -> androidx.compose.material3.DropdownMenuItem(
                                text = { Text("Keine Lichter oder Schalter gefunden") }, onClick = { auswahl = false })
                            else -> geraete.forEach { g ->
                                androidx.compose.material3.DropdownMenuItem(
                                    text = { Text(listOf(g.bereich, g.name).filter { it.isNotBlank() }.joinToString(" · ")) },
                                    onClick = {
                                        entity = g.entity
                                        if (titel.isBlank()) titel = g.name.take(40)
                                        if (sym.isBlank() && g.entity.startsWith("light.")) sym = "licht"
                                        auswahl = false
                                    },
                                )
                            }
                        }
                    }
                }
                Text("Symbol", fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                Row(horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                    (listOf("" to R.drawable.ic_befehle) + SYMBOLE.toList()).forEach { (name, bild) ->
                        val gewaehlt = sym == name
                        Box(
                            Modifier.size(28.dp).clip(RoundedCornerShape(8.dp))
                                .background(if (gewaehlt) MaterialTheme.colorScheme.secondary else MaterialTheme.colorScheme.surfaceVariant)
                                .clickable { sym = name },
                            contentAlignment = Alignment.Center,
                        ) {
                            Icon(painterResource(bild), name, Modifier.size(17.dp),
                                tint = if (gewaehlt) Color.White else MaterialTheme.colorScheme.onSurface)
                        }
                    }
                }
            }
        },
        confirmButton = {
            TextButton(
                onClick = { if (onSpeichern(titel, if (entity.isBlank()) satz else "", sym, entity)) onZu() },
                enabled = titel.isNotBlank() && (satz.isNotBlank() || entity.isNotBlank()) && BefehleLogik.entityGueltig(entity),
            ) {
                Text("Speichern")
            }
        },
        dismissButton = {
            Row {
                if (kachel != null) TextButton(onClick = { onLoeschen(); onZu() }) { Text("Löschen", color = MaterialTheme.colorScheme.error) }
                TextButton(onClick = onZu) { Text("Abbrechen") }
            }
        },
    )
}
