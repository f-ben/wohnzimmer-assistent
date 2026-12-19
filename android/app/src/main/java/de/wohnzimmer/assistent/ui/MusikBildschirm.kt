package de.wohnzimmer.assistent.ui

import androidx.annotation.DrawableRes
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyListScope
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Slider
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewmodel.compose.viewModel
import de.wohnzimmer.assistent.R
import de.wohnzimmer.assistent.daten.MusikBefehl
import de.wohnzimmer.assistent.daten.MusikLogik
import de.wohnzimmer.assistent.daten.MusikModell
import de.wohnzimmer.assistent.daten.MusikStatus
import de.wohnzimmer.assistent.daten.MusikZustand
import de.wohnzimmer.assistent.daten.Verbindung
import kotlinx.coroutines.delay

/** Reiter „Musik“: Musik vom NAS, die im Wohnzimmer läuft – steuern, suchen, abspielen. */
@Composable
fun MusikBildschirm(verbindung: Verbindung, offline: Boolean, modell: MusikModell = viewModel()) {
    LaunchedEffect(verbindung) { modell.verbinden(verbindung) }
    // Solange der Reiter offen ist: alle 2 s nachsehen, was läuft (Sprache und andere Handys steuern mit)
    LaunchedEffect(verbindung, offline) {
        while (!offline) {
            modell.laden()
            delay(MusikModell.AKTUALISIEREN_MS)
        }
    }
    val z by modell.zustand.collectAsStateWithLifecycle()
    Column(Modifier.fillMaxSize()) {
        Kopf("Musik", MusikLogik.unterzeile(z, offline))
        if (z.laedt || z.sucht) LinearProgressIndicator(Modifier.fillMaxWidth().padding(horizontal = 16.dp).height(2.dp))
        val s = z.status
        when {
            offline -> Box(Modifier.padding(16.dp)) {
                OfflineKarte("Musik geht nur mit dem Pi", "Die Musik läuft im Wohnzimmer und kommt vom NAS – dafür muss " +
                    "der Pi erreichbar sein.")
            }
            s != null && !s.eingerichtet -> Box(Modifier.padding(16.dp)) {
                Meldung("Noch keine Musik eingerichtet. Im Webinterface unter Einstellungen → Musik vom NAS die Freigabe " +
                    "eintragen.", fehler = false)
            }
            else -> MusikInhalt(z, modell)
        }
    }
}

@Composable
private fun MusikInhalt(z: MusikZustand, modell: MusikModell) {
    val s = z.status
    LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(16.dp, 4.dp, 16.dp, 24.dp),
               verticalArrangement = Arrangement.spacedBy(10.dp)) {
        item(key = "spieler") { Spieler(s, z, modell) }
        (z.fehler ?: z.meldung)?.let { text ->
            item(key = "meldung") {
                Meldung(text, fehler = z.fehler != null, modifier = Modifier.clickable(onClick = modell::meldungWeg))
            }
        }
        item(key = "suche") { Suchfeld(z.suche, modell::sucheAendern) }
        val t = z.treffer
        if (z.suche.isBlank()) {
            item(key = "zufall") {
                Knopfzeile("Zufall aus der ganzen Sammlung", R.drawable.ic_zufall) {
                    modell.senden(MusikBefehl(art = "alles", suche = ""))
                }
            }
        } else if (t != null && t.leer && !z.sucht) {
            item(key = "nichts") { Text("Nichts gefunden.", Modifier.padding(8.dp), color = MaterialTheme.colorScheme.onSurfaceVariant) }
        } else if (t != null) {
            gruppe("Künstler", t.kuenstler.map { it.name to "${it.titel} Titel" }) { i ->
                modell.senden(MusikBefehl(kuenstler = t.kuenstler[i].name))
            }
            gruppe("Alben", t.alben.map { it.name to listOf(it.kuenstler, "${it.titel} Titel").filter { x -> x.isNotBlank() }.joinToString(" · ") }) { i ->
                modell.senden(MusikBefehl(album = t.alben[i].name, kuenstler = t.alben[i].kuenstler))
            }
            gruppe("Playlists", t.listen.map { it to "" }) { i -> modell.senden(MusikBefehl(liste = t.listen[i])) }
            gruppe("Titel", t.titel.map { it.anzeige to listOf(it.kuenstler, it.album).filter { x -> x.isNotBlank() }.joinToString(" · ") }) { i ->
                modell.senden(MusikLogik.titelBefehl(t.titel, i, z.suche))
            }
        }
    }
}

/** Karte oben: laufender Titel, Knöpfe, Lautstärke. */
@Composable
private fun Spieler(s: MusikStatus?, z: MusikZustand, modell: MusikModell) {
    val form = RoundedCornerShape(18.dp)
    Column(
        Modifier.fillMaxWidth().clip(form).background(MaterialTheme.colorScheme.surfaceContainerLow)
            .border(1.dp, MaterialTheme.colorScheme.outlineVariant, form).padding(16.dp),
    ) {
        val titel = s?.titel?.takeIf { s.hatTitel || s.zustand == "gestoppt" }
        Text(titel?.anzeige ?: "Es läuft nichts", fontSize = 18.sp, fontWeight = FontWeight.Bold, maxLines = 2,
             overflow = TextOverflow.Ellipsis)
        val unter = listOfNotNull(titel?.kuenstler?.takeIf { it.isNotBlank() }, titel?.album?.takeIf { it.isNotBlank() })
        Text(
            if (titel != null) unter.joinToString(" · ") else "Such unten etwas aus oder sag „Alexa, spiel …“",
            fontSize = 13.sp, color = MaterialTheme.colorScheme.onSurfaceVariant, maxLines = 2, overflow = TextOverflow.Ellipsis,
        )
        if (s != null && s.hatTitel) {
            val dauer = s.dauerS ?: 0.0
            if (dauer > 0) {
                LinearProgressIndicator(
                    progress = { ((s.zeitS ?: 0.0) / dauer).toFloat().coerceIn(0f, 1f) },
                    modifier = Modifier.fillMaxWidth().padding(top = 12.dp).height(3.dp).clip(CircleShape),
                )
                Row(Modifier.fillMaxWidth().padding(top = 3.dp)) {
                    Text(MusikLogik.zeit(s.zeitS), fontSize = 11.sp, color = MaterialTheme.colorScheme.outline)
                    Spacer(Modifier.weight(1f))
                    Text(MusikLogik.zeit(dauer), fontSize = 11.sp, color = MaterialTheme.colorScheme.outline)
                }
            }
            MusikLogik.warteschlange(s).takeIf { it.isNotBlank() }?.let {
                Text(it, fontSize = 11.5.sp, color = MaterialTheme.colorScheme.outline, maxLines = 1, overflow = TextOverflow.Ellipsis,
                     modifier = Modifier.padding(top = 2.dp))
            }
        }
        val aktiv = s != null && (s.hatTitel || s.zustand == "gestoppt")
        Row(
            Modifier.fillMaxWidth().padding(top = 12.dp), horizontalArrangement = Arrangement.SpaceEvenly,
            verticalAlignment = Alignment.CenterVertically,
        ) {
            RunderKnopf(R.drawable.ic_vorheriger, "Vorheriger Titel", aktiv && s?.hatTitel == true) { modell.aktion("vorheriges") }
            RunderKnopf(R.drawable.ic_stopp, "Stopp", s?.hatTitel == true) { modell.aktion("stopp") }
            RunderKnopf(
                if (s?.spielt == true) R.drawable.ic_pause else R.drawable.ic_abspielen,
                if (s?.spielt == true) "Pause" else "Abspielen", aktiv, gross = true,
            ) { modell.aktion(if (s?.spielt == true) "pause" else "weiter") }
            RunderKnopf(R.drawable.ic_naechster, "Nächster Titel", s?.hatTitel == true) { modell.aktion("naechstes") }
            RunderKnopf(R.drawable.ic_zufall, "Rest mischen", s?.hatTitel == true) { modell.aktion("mischen") }
        }
        if (s != null) {
            val wert = z.lautstaerkeZiehen ?: s.lautstaerke
            Row(Modifier.fillMaxWidth().padding(top = 8.dp), verticalAlignment = Alignment.CenterVertically) {
                Icon(painterResource(R.drawable.ic_lautsprecher), "Lautstärke", Modifier.size(18.dp),
                     tint = MaterialTheme.colorScheme.onSurfaceVariant)
                Slider(
                    value = wert.toFloat(), onValueChange = { modell.lautstaerkeZiehen(it.toInt()) },
                    onValueChangeFinished = modell::lautstaerkeLoslassen, valueRange = 0f..100f,
                    modifier = Modifier.weight(1f).padding(horizontal = 8.dp),
                )
                Text("$wert %", fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.width(40.dp))
            }
        }
    }
}

@Composable
private fun RunderKnopf(@DrawableRes symbol: Int, text: String, aktiv: Boolean, gross: Boolean = false, onKlick: () -> Unit) {
    val groesse = if (gross) 56.dp else 44.dp
    Box(
        Modifier.size(groesse).clip(CircleShape)
            .background(if (gross) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.surfaceVariant)
            .clickable(enabled = aktiv, onClick = onKlick).then(if (aktiv) Modifier else Modifier.alpha(0.35f)),
        contentAlignment = Alignment.Center,
    ) {
        Icon(painterResource(symbol), text, Modifier.size(if (gross) 26.dp else 20.dp),
             tint = if (gross) MaterialTheme.colorScheme.onPrimary else MaterialTheme.colorScheme.onSurfaceVariant)
    }
}

@Composable
private fun Suchfeld(text: String, onAendern: (String) -> Unit) {
    val form = RoundedCornerShape(14.dp)
    Row(
        Modifier.fillMaxWidth().height(48.dp).clip(form).background(MaterialTheme.colorScheme.surfaceContainerLow)
            .border(1.5.dp, MaterialTheme.colorScheme.primary, form).padding(horizontal = 12.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        BasicTextField(
            value = text, onValueChange = onAendern, singleLine = true,
            textStyle = TextStyle(fontSize = 14.5.sp, color = MaterialTheme.colorScheme.onSurface),
            cursorBrush = SolidColor(MaterialTheme.colorScheme.primary),
            keyboardOptions = KeyboardOptions(imeAction = ImeAction.Search),
            modifier = Modifier.weight(1f),
            decorationBox = { feld ->
                if (text.isEmpty()) Text("Künstler, Album, Titel …", fontSize = 14.5.sp, color = MaterialTheme.colorScheme.outline)
                feld()
            },
        )
        if (text.isNotEmpty()) Box(
            Modifier.size(32.dp).clip(RoundedCornerShape(10.dp)).clickable { onAendern("") },
            contentAlignment = Alignment.Center,
        ) {
            Icon(painterResource(R.drawable.ic_x), "Suche leeren", Modifier.size(15.dp), tint = MaterialTheme.colorScheme.outline)
        }
    }
}

@Composable
private fun Knopfzeile(text: String, @DrawableRes symbol: Int, onKlick: () -> Unit) {
    val form = RoundedCornerShape(16.dp)
    Row(
        Modifier.fillMaxWidth().clip(form).background(MaterialTheme.colorScheme.surfaceContainerLow).clickable(onClick = onKlick)
            .padding(horizontal = 14.dp, vertical = 13.dp),
        verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        Icon(painterResource(symbol), null, Modifier.size(20.dp), tint = MaterialTheme.colorScheme.primary)
        Text(text, fontSize = 15.sp)
    }
}

/** Eine Treffergruppe als Karte; Antippen spielt den Eintrag. */
private fun LazyListScope.gruppe(titel: String, zeilen: List<Pair<String, String>>, onKlick: (Int) -> Unit) {
    if (zeilen.isEmpty()) return
    item(key = "kopf:$titel") {
        Text(titel, fontSize = 13.sp, fontWeight = FontWeight.SemiBold, color = MaterialTheme.colorScheme.primary,
             modifier = Modifier.padding(start = 4.dp, top = 6.dp))
    }
    itemsIndexed(zeilen, key = { i, _ -> "$titel:$i" }) { i, (oben, unten) ->
        val r = 16.dp
        val form = RoundedCornerShape(
            topStart = if (i == 0) r else 0.dp, topEnd = if (i == 0) r else 0.dp,
            bottomStart = if (i == zeilen.lastIndex) r else 0.dp, bottomEnd = if (i == zeilen.lastIndex) r else 0.dp,
        )
        Column(Modifier.clip(form).background(MaterialTheme.colorScheme.surfaceContainerLow)) {
            Row(
                Modifier.fillMaxWidth().clickable { onKlick(i) }.padding(horizontal = 14.dp, vertical = 10.dp),
                verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp),
            ) {
                Column(Modifier.weight(1f)) {
                    Text(oben, fontSize = 15.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
                    if (unten.isNotBlank()) Text(unten, fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant,
                                                 maxLines = 1, overflow = TextOverflow.Ellipsis)
                }
                Icon(painterResource(R.drawable.ic_abspielen), "Abspielen", Modifier.size(16.dp), tint = MaterialTheme.colorScheme.primary)
            }
            if (i != zeilen.lastIndex) HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant.copy(alpha = 0.6f))
        }
    }
}
