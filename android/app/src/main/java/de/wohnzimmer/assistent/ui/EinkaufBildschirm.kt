package de.wohnzimmer.assistent.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.TextButton
import androidx.compose.material3.Icon
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.drawWithContent
import androidx.compose.ui.graphics.BlendMode
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.CompositingStrategy
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.unit.TextUnit
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.LinkAnnotation
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.TextLinkStyles
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.text.style.TextDecoration
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import de.wohnzimmer.assistent.R
import de.wohnzimmer.assistent.daten.EinkaufLogik
import de.wohnzimmer.assistent.daten.EinkaufZustand

@Composable
fun EinkaufBildschirm(
    z: EinkaufZustand,
    hoert: Boolean,
    zwischentext: String,
    /** Offline mit Spracheingabe „Remote“ geht Diktieren nicht (der Pi erkennt). */
    mikroGeht: Boolean,
    offline: Boolean,
    onLaden: () -> Unit,
    onEingabe: (String) -> Unit,
    onHinzufuegen: (String) -> Boolean,
    onAbhaken: (String) -> Unit,
    onZuruecklegen: (String) -> Unit,
    /** ✕ bei einem erledigten Eintrag bzw. „Alle löschen“: ganz aus der Liste. */
    onLoeschen: (List<String>) -> Unit,
    onHinweisWeg: () -> Unit,
    onMikro: () -> Unit,
) {
    LaunchedEffect(Unit) { onLaden() }
    var erledigteOffen by rememberSaveable { mutableStateOf(false) }
    var alleLoeschenFragen by remember { mutableStateOf(false) }
    if (alleLoeschenFragen) AlertDialog(
        onDismissRequest = { alleLoeschenFragen = false },
        title = { Text("Alle erledigten löschen?") },
        text = {
            val n = z.erledigt.size
            Text((if (n == 1) "1 Eintrag wird" else "$n Einträge werden") + " ganz aus der Liste genommen – auch in Home Assistant.")
        },
        confirmButton = {
            TextButton(onClick = { alleLoeschenFragen = false; onLoeschen(z.erledigt) }) {
                Text("Löschen", color = MaterialTheme.colorScheme.error)
            }
        },
        dismissButton = { TextButton(onClick = { alleLoeschenFragen = false }) { Text("Abbrechen") } },
    )

    Column(Modifier.fillMaxSize()) {
        Kopf(
            "Einkaufsliste", when {
                z.geladen -> "${z.artikel.size} offen"
                offline -> "noch nie geladen"
                else -> "lädt …"
            },
            zusatz = z.warteschlange.size.takeIf { it > 0 }?.let { if (it == 1) "1 Änderung wartet" else "$it Änderungen warten" },
            knopf = R.drawable.ic_aktualisieren, knopfText = "Neu laden", onKnopf = onLaden,
        )
        if (z.laedt) LinearProgressIndicator(Modifier.fillMaxWidth().padding(horizontal = 16.dp).height(2.dp))

        // Eingabefeld wie im Mockup: grüner Rand, Plus vorne, Mikrofon hinten
        val form = RoundedCornerShape(14.dp)
        Row(
            Modifier.padding(horizontal = 16.dp, vertical = 8.dp).fillMaxWidth().height(48.dp).clip(form)
                .background(MaterialTheme.colorScheme.surfaceContainerLow)
                .border(1.5.dp, MaterialTheme.colorScheme.primary, form)
                .padding(start = 6.dp, end = 7.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            val anzeige = if (hoert) zwischentext.ifEmpty { "Hört zu …" } else z.eingabe
            Box(
                Modifier.size(36.dp).clip(RoundedCornerShape(10.dp)).clickable(enabled = z.eingabe.isNotBlank()) {
                    onHinzufuegen(z.eingabe)
                },
                contentAlignment = Alignment.Center,
            ) {
                Icon(painterResource(R.drawable.ic_neu), "Hinzufügen", Modifier.size(20.dp), tint = MaterialTheme.colorScheme.primary)
            }
            BasicTextField(
                value = anzeige, onValueChange = { if (!hoert) onEingabe(it) }, singleLine = true, readOnly = hoert,
                textStyle = TextStyle(fontSize = 14.5.sp, color = if (hoert) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.onSurface),
                cursorBrush = SolidColor(MaterialTheme.colorScheme.primary),
                keyboardOptions = KeyboardOptions(capitalization = KeyboardCapitalization.Sentences, imeAction = ImeAction.Done),
                keyboardActions = KeyboardActions(onDone = { onHinzufuegen(z.eingabe) }),
                modifier = Modifier.weight(1f).padding(horizontal = 4.dp),
                decorationBox = { feld ->
                    if (anzeige.isEmpty()) Text("Hinzufügen …", fontSize = 14.5.sp, color = MaterialTheme.colorScheme.outline)
                    feld()
                },
            )
            Box(
                Modifier.size(34.dp).clip(RoundedCornerShape(10.dp))
                    .background(if (hoert) Farben.Offline else MaterialTheme.colorScheme.primaryContainer)
                    .clickable(enabled = mikroGeht || hoert, onClick = onMikro)
                    .then(if (mikroGeht || hoert) Modifier else Modifier.alpha(0.4f)),
                contentAlignment = Alignment.Center,
            ) {
                Icon(painterResource(R.drawable.ic_mikro), if (hoert) "Fertig gesprochen" else "Diktieren", Modifier.size(17.dp),
                    tint = if (hoert) MaterialTheme.colorScheme.onError else MaterialTheme.colorScheme.primary)
            }
        }
        z.fehler?.let { Meldung(it, fehler = true, modifier = Modifier.padding(horizontal = 16.dp, vertical = 4.dp)) }
        z.hinweis?.let {
            Meldung(it, fehler = false, modifier = Modifier.padding(horizontal = 16.dp, vertical = 4.dp).clickable(onClick = onHinweisWeg))
        }

        LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(16.dp, 6.dp, 16.dp, 24.dp)) {
            if (offline && !z.geladen) {
                item {
                    OfflineKarte(null, "Die Liste wurde auf diesem Handy noch nie geladen. Hinzufügen geht trotzdem – " +
                        "alles wird beim nächsten Kontakt mit dem Pi abgeglichen.")
                }
            }
            if (z.geladen && z.artikel.isEmpty()) {
                item { Text("Die Liste ist leer.", Modifier.padding(8.dp), color = MaterialTheme.colorScheme.onSurfaceVariant) }
            }
            items(z.artikel, key = { "offen:$it" }) { a ->
                Eintrag(a, erledigt = false, erster = a == z.artikel.first(), letzter = a == z.artikel.last()) { onAbhaken(a) }
            }
            if (z.erledigt.isNotEmpty()) {
                item(key = "kopf") {
                    Row(
                        Modifier.fillMaxWidth().padding(top = 10.dp, bottom = 4.dp).clip(RoundedCornerShape(10.dp))
                            .clickable { erledigteOffen = !erledigteOffen }.padding(horizontal = 4.dp, vertical = 8.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Text(
                            (if (erledigteOffen) "Erledigte ausblenden" else "Erledigte anzeigen") + " (${z.erledigt.size})",
                            Modifier.weight(1f), fontSize = 13.sp, fontWeight = FontWeight.SemiBold, color = MaterialTheme.colorScheme.primary,
                        )
                        if (erledigteOffen) Text(
                            "Alle löschen", Modifier.clip(RoundedCornerShape(8.dp)).clickable { alleLoeschenFragen = true }.padding(6.dp),
                            fontSize = 12.sp, color = MaterialTheme.colorScheme.error,
                        )
                    }
                }
                if (erledigteOffen) items(z.erledigt, key = { "erledigt:$it" }) { a ->
                    Eintrag(a, erledigt = true, erster = a == z.erledigt.first(), letzter = a == z.erledigt.last(),
                        onLoeschen = { onLoeschen(listOf(a)) }) { onZuruecklegen(a) }
                }
            }
        }
    }
}

/**
 * Text immer einzeilig; ist er länger als die Zeile, lässt er sich mit dem Finger seitlich schieben. Ein weicher Rand
 * zeigt, auf welcher Seite noch mehr steht. Antippen geht weiter an die Zeile (abhaken).
 */
@Composable
private fun EineZeile(text: String, modifier: Modifier, fontSize: TextUnit, color: Color, textDecoration: TextDecoration?) {
    val scroll = rememberScrollState()
    val rand = with(LocalDensity.current) { 22.dp.toPx() }
    // Links (z. B. ein Rezept) sind anklickbar und öffnen den Browser; der Rest der Zeile hakt weiter ab (Punkt 15)
    val linkFarbe = MaterialTheme.colorScheme.primary
    val inhalt = remember(text, linkFarbe) {
        buildAnnotatedString {
            append(text)
            EinkaufLogik.links(text).forEach { l ->
                addLink(
                    LinkAnnotation.Url(l.adresse, TextLinkStyles(SpanStyle(color = linkFarbe, textDecoration = TextDecoration.Underline))),
                    l.bereich.first, l.bereich.last + 1,
                )
            }
        }
    }
    Text(
        inhalt, fontSize = fontSize, color = color, textDecoration = textDecoration, maxLines = 1, softWrap = false,
        modifier = modifier
            .graphicsLayer { compositingStrategy = CompositingStrategy.Offscreen }
            .drawWithContent {
                drawContent()
                val b = size.width
                if (scroll.canScrollBackward) drawRect(
                    Brush.horizontalGradient(listOf(Color.Transparent, Color.Black), startX = 0f, endX = rand), blendMode = BlendMode.DstIn,
                )
                if (scroll.canScrollForward) drawRect(
                    Brush.horizontalGradient(listOf(Color.Black, Color.Transparent), startX = b - rand, endX = b), blendMode = BlendMode.DstIn,
                )
            }
            .horizontalScroll(scroll),
    )
}

/**
 * Eine Zeile; die Zeilen einer Gruppe bilden zusammen eine Karte mit Rand (wie im Mockup).
 * Erledigt: Antippen (Haken weg) legt zurück auf die Liste, ✕ löscht ganz.
 */
@Composable
private fun Eintrag(
    text: String, erledigt: Boolean, erster: Boolean, letzter: Boolean, onLoeschen: (() -> Unit)? = null, onKlick: () -> Unit,
) {
    val r = 16.dp
    val form = RoundedCornerShape(
        topStart = if (erster) r else 0.dp, topEnd = if (erster) r else 0.dp,
        bottomStart = if (letzter) r else 0.dp, bottomEnd = if (letzter) r else 0.dp,
    )
    Column(Modifier.clip(form).background(MaterialTheme.colorScheme.surfaceContainerLow)) {
        Row(
            Modifier.fillMaxWidth().height(if (erledigt) 42.dp else 47.dp).clickable(onClick = onKlick)
                .padding(start = 14.dp, end = if (onLoeschen != null) 4.dp else 14.dp),
            verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(13.dp),
        ) {
            Kaestchen(erledigt)
            EineZeile(
                text, Modifier.weight(1f), fontSize = if (erledigt) 14.sp else 15.sp,
                color = if (erledigt) MaterialTheme.colorScheme.outline else MaterialTheme.colorScheme.onSurface,
                textDecoration = if (erledigt) TextDecoration.LineThrough else null,
            )
            if (onLoeschen != null) Box(
                Modifier.size(36.dp).clip(RoundedCornerShape(10.dp)).clickable(onClick = onLoeschen),
                contentAlignment = Alignment.Center,
            ) {
                Icon(painterResource(R.drawable.ic_x), "Ganz löschen", Modifier.size(16.dp), tint = MaterialTheme.colorScheme.outline)
            }
        }
        if (!letzter) HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant.copy(alpha = 0.6f))
    }
}
