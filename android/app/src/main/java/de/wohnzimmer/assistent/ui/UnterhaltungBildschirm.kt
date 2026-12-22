package de.wohnzimmer.assistent.ui

import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.LinearEasing
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.foundation.gestures.scrollBy
import androidx.compose.runtime.snapshotFlow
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
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.widthIn
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.ui.platform.LocalContext
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Switch
import androidx.compose.material3.SwitchDefaults
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.draw.shadow
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import kotlinx.coroutines.delay
import de.wohnzimmer.assistent.AppModell
import de.wohnzimmer.assistent.R
import de.wohnzimmer.assistent.daten.UnterhaltungLogik
import de.wohnzimmer.assistent.Ziel
import de.wohnzimmer.assistent.daten.Nachricht
import de.wohnzimmer.assistent.daten.Netz

@Composable
fun UnterhaltungBildschirm(modell: AppModell) {
    val z by modell.unterhaltung.collectAsStateWithLifecycle()
    val kopf by modell.kopfzeile.collectAsStateWithLifecycle()
    val vorlieben by modell.vorlieben.collectAsStateWithLifecycle()
    val netz by modell.netz.collectAsStateWithLifecycle()
    val offline = netz.offline
    val anhaenge by modell.anhaenge.collectAsStateWithLifecycle()
    val dateiWahl = rememberLauncherForActivityResult(ActivityResultContracts.OpenMultipleDocuments()) { modell.anhaengeHinzufuegen(it) }
    var eingabe by rememberSaveable { mutableStateOf("") }
    val liste = rememberLazyListState()
    val mikro = mitMikrofon { modell.zuhoeren(Ziel.FRAGE) }

    LaunchedEffect(Unit) { modell.kopfzeileLaden() }
    // Immer ganz ans Ende rollen (nicht nur an den Anfang der letzten Blase), auch während die Antwort wächst –
    // egal ob getippt oder gesprochen
    val letzteLaenge = z.nachrichten.lastOrNull()?.text?.length ?: 0
    val ende = UnterhaltungLogik.letzterEintrag(z.nachrichten.size, z.hinweis != null, offline)
    // Bilder kommen oft nach dem Text dazu: Text und Anzahl der Nachrichten bleiben gleich, die Blase wird aber höher
    val letzteBilder = z.nachrichten.lastOrNull()?.let { it.bilder.size + it.videos.size } ?: 0
    LaunchedEffect(z.nachrichten.size, letzteLaenge, letzteBilder, z.hinweis, offline, z.hoert) {
        if (ende >= 0) {
            liste.animateScrollToItem(ende)
            liste.scrollBy(100_000f)            // Rest bis ganz unten; mehr als möglich wird nicht gerollt
        }
    }
    // Regression: Beim Sprechen wird das Eingabefeld mehrzeilig, die Liste darüber kleiner – danach stand die Antwort
    // unterhalb des sichtbaren Bereichs. Ändert sich die Höhe der Liste (Feld, Tastatur), wieder ans Ende.
    LaunchedEffect(liste) {
        snapshotFlow { liste.layoutInfo.viewportSize.height }.collect {
            val n = liste.layoutInfo.totalItemsCount
            if (n > 0) { liste.scrollToItem(n - 1); liste.scrollBy(100_000f) }
        }
    }

    // Gedächtnisbalken: ab der ältesten Nachricht, die der Pi noch kennt; läuft mit der Zeit ab (wie auf dem Pi)
    var jetzt by remember { mutableLongStateOf(System.currentTimeMillis()) }
    LaunchedEffect(z.gedaechtnisBis) {
        jetzt = System.currentTimeMillis()
        val rest = z.gedaechtnisBis - jetzt
        if (rest > 0) {
            delay(rest)
            jetzt = System.currentTimeMillis()
        }
    }
    val gedaechtnisAb = UnterhaltungLogik.gedaechtnisAb(z, jetzt)
    val balkenFarbe = MaterialTheme.colorScheme.primary.copy(alpha = 0.55f)

    fun senden() {
        if ((eingabe.isNotBlank() || anhaenge.isNotEmpty()) && !z.antwortLaeuft && !offline) {
            modell.fragen(eingabe)
            eingabe = ""
        }
    }

    Column(Modifier.fillMaxSize()) {
        Kopf(
            "Unterhaltung", if (offline) "Wohnzimmer · nicht erreichbar" else kopf.text.ifEmpty { "Wohnzimmer" },
            punkt = when {
                offline -> Color(0xFFA9A39A)
                kopf.erreichbar == true -> Color(0xFF3F8A5A)
                kopf.erreichbar == false -> Color(0xFFA9A39A)
                else -> null
            },
            knopf = R.drawable.ic_aktualisieren, knopfText = "Neue Unterhaltung", onKnopf = modell::neueUnterhaltung,
        )

        LazyColumn(
            Modifier.weight(1f).fillMaxWidth(), state = liste,
            contentPadding = PaddingValues(horizontal = 16.dp, vertical = 4.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp, Alignment.Bottom),
        ) {
            if (z.nachrichten.isEmpty() && !offline) {
                item {
                    Text(
                        "Frag etwas – getippt oder gesprochen.\nZum Beispiel „Wie wird das Wetter morgen?“ oder „Stell einen Timer auf 12 Minuten“.",
                        Modifier.fillMaxWidth().padding(24.dp), textAlign = TextAlign.Center,
                        color = MaterialTheme.colorScheme.onSurfaceVariant, fontSize = 14.sp,
                    )
                }
            }
            // Offline bleibt der Verlauf lesbar, aber gedimmt (wie im Offline-Mockup)
            // Dünner Balken links über alle Nachrichten, die der Pi noch im Gedächtnis hat (auf die man sich beziehen kann)
            itemsIndexed(z.nachrichten, key = { _, n -> n.id }) { i, n ->
                val imGedaechtnis = gedaechtnisAb != null && i >= gedaechtnisAb
                Box(
                    Modifier.alpha(if (offline) 0.42f else 1f).then(
                        if (imGedaechtnis) Modifier.drawBehind {
                            val luecke = 5.dp.toPx()          // halber Abstand zwischen den Blasen: Balken läuft durch
                            val oben = if (i == gedaechtnisAb) 0f else -luecke
                            val unten = size.height + if (i == z.nachrichten.lastIndex) 0f else luecke
                            drawRoundRect(
                                balkenFarbe, topLeft = Offset(-11.dp.toPx(), oben), size = Size(3.dp.toPx(), unten - oben),
                                cornerRadius = CornerRadius(1.5.dp.toPx()),
                            )
                        } else Modifier,
                    ),
                ) { Blase(n, modell) }
            }
            if (offline) {
                item(key = "offline") {
                    val rest = restSekunden(netz.naechsterVersuch)
                    OfflineKarte(
                        "Keine Verbindung zum Pi",
                        "Unterhaltung geht wieder, sobald du zu Hause bist oder der Tunnel steht. Der Verlauf bleibt erhalten.",
                        knopf = if (netz.netz == Netz.VERBINDET) "Verbinde …" else "Erneut versuchen",
                        knopfKlein = if (netz.netz == Netz.VERBINDET || rest == 0) null else "automatisch in $rest s",
                        onKnopf = modell::verbindungPruefen,
                    )
                }
            }
            z.hinweis?.let { h ->
                item(key = "hinweis") {
                    Text(h, Modifier.fillMaxWidth().clickable(onClick = modell::hinweisWegUnterhaltung).padding(4.dp),
                        textAlign = TextAlign.Center, fontSize = 12.5.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
            }
        }

        // ---- Eingabe wie im Mockup
        Column(Modifier.padding(start = 14.dp, end = 14.dp, top = 10.dp, bottom = 12.dp)) {
            if (anhaenge.isNotEmpty()) AnhangVorschau(anhaenge, modell.anhangSpeicher, modell::anhangEntfernen, Modifier.fillMaxWidth().padding(bottom = 6.dp))
            // Unten bündig: wächst das Feld mit langem Text in die Höhe, bleibt der Knopf neben der letzten Zeile
            Row(verticalAlignment = Alignment.Bottom, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                val anzeige = when {
                    offline -> ""
                    z.hoert -> z.zwischentext.ifEmpty { "Hört zu …" }
                    else -> eingabe
                }
                Box(
                    Modifier.weight(1f).padding(bottom = 4.dp).heightIn(min = 48.dp).clip(RoundedCornerShape(24.dp))
                        .background(if (offline) MaterialTheme.colorScheme.surfaceVariant else MaterialTheme.colorScheme.surfaceContainerLow)
                        .border(1.dp, MaterialTheme.colorScheme.outlineVariant, RoundedCornerShape(24.dp))
                        .padding(start = 18.dp, end = 7.dp, top = 7.dp, bottom = 7.dp),
                    contentAlignment = Alignment.CenterStart,
                ) {
                  // Text und Plus nebeneinander: Der Text endet vor dem Plus (bricht um), das Plus bleibt neben der letzten Zeile
                  Row(verticalAlignment = Alignment.Bottom) {
                    BasicTextField(
                        value = anzeige,
                        onValueChange = {
                            if (!z.hoert && !offline) {
                                val (text, los) = UnterhaltungLogik.eingabe(eingabe, it)
                                eingabe = text
                                if (los) senden()
                            }
                        },
                        // Mehrzeilig: langer Text oder lange Sätze beim Sprechen machen das Feld höher (bis 6 Zeilen,
                        // dann scrollt es innen) – kein seitliches Scrollen. „Senden“ auf der Tastatur schickt weiter ab.
                        singleLine = false, minLines = 1, maxLines = 6, readOnly = z.hoert || offline, enabled = !offline,
                        textStyle = TextStyle(fontSize = 14.5.sp, color = if (z.hoert) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.onSurface),
                        cursorBrush = SolidColor(MaterialTheme.colorScheme.primary),
                        keyboardOptions = KeyboardOptions(capitalization = KeyboardCapitalization.Sentences, imeAction = ImeAction.Send),
                        keyboardActions = KeyboardActions(onSend = { senden() }),
                        modifier = Modifier.weight(1f).padding(vertical = 6.dp),
                        decorationBox = { feld ->
                            if (anzeige.isEmpty()) Text(if (offline) "Offline – nicht verfügbar" else "Frag etwas …", fontSize = 14.5.sp, color = MaterialTheme.colorScheme.outline)
                            feld()
                        },
                    )
                    val plusAus = z.hoert || offline || z.antwortLaeuft
                    Box(
                        Modifier.size(34.dp).clip(CircleShape).clickable(enabled = !plusAus, onClickLabel = "Anhang hinzufügen") { dateiWahl.launch(arrayOf("*/*")) }
                            .semantics { contentDescription = "Anhang hinzufügen" },
                        contentAlignment = Alignment.Center,
                    ) {
                        Icon(painterResource(R.drawable.ic_plus), null, Modifier.size(22.dp),
                            tint = if (anhaenge.isNotEmpty()) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.onSurfaceVariant.copy(alpha = if (plusAus) 0.4f else 1f))
                    }
                  }
                }
                val knopf: Triple<Int, String, () -> Unit> = when {
                    z.antwortLaeuft -> Triple(R.drawable.ic_stopp, "Antwort abbrechen", modell::antwortAbbrechen)
                    z.hoert -> Triple(R.drawable.ic_mikro, "Fertig gesprochen", modell::zuhoerenBeenden)
                    eingabe.isNotBlank() || anhaenge.isNotEmpty() -> Triple(R.drawable.ic_senden, "Senden", ::senden)
                    else -> Triple(R.drawable.ic_mikro, "Sprechen", mikro)
                }
                MikroKnopf(knopf.first, knopf.second, hoert = z.hoert, aus = offline && !z.antwortLaeuft, onKlick = knopf.third)
            }
        }
    }
}

/** Der Bernstein-Knopf aus dem Mockup; pulsiert, solange das Mikrofon offen ist. */
@Composable
internal fun MikroKnopf(symbol: Int, beschreibung: String, hoert: Boolean, aus: Boolean = false, onKlick: () -> Unit) {
    val puls by rememberInfiniteTransition(label = "puls").animateFloat(
        1f, 0.55f, infiniteRepeatable(tween(650), RepeatMode.Reverse), label = "puls",
    )
    val form = RoundedCornerShape(18.dp)
    Box(
        Modifier.size(56.dp).shadow(if (hoert || aus) 0.dp else 8.dp, form, ambientColor = Color(0xFFE0953A), spotColor = Color(0xFFE0953A))
            .clip(form).background(when { aus -> Color(0xFFD8D2C8); hoert -> Farben.Offline; else -> MaterialTheme.colorScheme.secondary })
            .clickable(enabled = !aus, onClick = onKlick),
        contentAlignment = Alignment.Center,
    ) {
        Icon(painterResource(symbol), beschreibung, Modifier.size(24.dp).alpha(if (hoert) puls else 1f), tint = Color.White)
    }
}

@Composable
private fun Blase(n: Nachricht, modell: AppModell) {
    val maxBreite = (LocalConfiguration.current.screenWidthDp * 0.82f).dp
    Row(Modifier.fillMaxWidth(), horizontalArrangement = if (n.vonMir) Arrangement.End else Arrangement.Start) {
        if (n.vonMir && n.anhaenge.isNotEmpty()) {
            // Meine Nachricht mit Dateien: Fotos und Kacheln, darunter der Text; Antippen öffnet die Kopie
            val context = LocalContext.current
            // Der Speicher kann inzwischen geleert sein („Speicher freigeben“): dann neu bestimmen, was noch da ist
            val fotos = remember(n.anhaenge, modell.anhangBytes.collectAsStateWithLifecycle().value) { anhangBilder(n.anhaenge, modell.anhangSpeicher) }
            var offen by remember { mutableStateOf<Int?>(null) }
            Column(
                Modifier.widthIn(max = (LocalConfiguration.current.screenWidthDp * 0.78f).dp).fillMaxWidth(if (n.anhaenge.size > 1) 0.78f else 0.6f)
                    .clip(RoundedCornerShape(18.dp, 18.dp, 6.dp, 18.dp))
                    .background(MaterialTheme.colorScheme.primary).padding(6.dp),
            ) {
                AnhangBlock(n.anhaenge, modell.anhangSpeicher, onOeffnen = { a ->
                    if (a.istBild) offen = n.anhaenge.filter { it.istBild && modell.anhangSpeicher.vorhanden(it) }.indexOf(a).takeIf { it >= 0 }
                    else if (!anhangOeffnen(context, modell.anhangSpeicher, a)) modell.hinweisUnterhaltung("Keine App zum Öffnen von „${a.name}“ gefunden.")
                })
                if (n.text.isNotBlank()) Text(
                    mitLinks(n.text, MaterialTheme.colorScheme.onPrimary), Modifier.padding(start = 8.dp, end = 8.dp, top = 8.dp, bottom = 4.dp),
                    color = MaterialTheme.colorScheme.onPrimary, fontSize = 14.sp, lineHeight = 19.sp,
                )
            }
            offen?.let { BildVollbild(fotos, it) { offen = null } }
        } else if (n.vonMir) {
            // Links in Nachrichten (z. B. das Rezept) öffnen den Browser
            Text(
                mitLinks(n.text, MaterialTheme.colorScheme.onPrimary),
                Modifier.widthIn(max = maxBreite)
                    .clip(RoundedCornerShape(18.dp, 18.dp, 6.dp, 18.dp))
                    .background(MaterialTheme.colorScheme.primary)
                    .padding(horizontal = 14.dp, vertical = 10.dp),
                color = MaterialTheme.colorScheme.onPrimary, fontSize = 14.sp, lineHeight = 19.sp,
            )
        } else if (n.laeuft && n.text.isBlank()) {
            Tippt()
        } else if (n.bilder.isNotEmpty() || n.videos.isNotEmpty()) {
            // Antwort mit Bildern (Bildersuche) und/oder Videos: Text, darunter Raster bzw. Video-Karten
            var offen by remember { mutableStateOf<Int?>(null) }
            val form = RoundedCornerShape(18.dp, 18.dp, 18.dp, 6.dp)
            Column(
                Modifier.widthIn(max = (LocalConfiguration.current.screenWidthDp * 0.88f).dp).fillMaxWidth(0.88f).clip(form)
                    .background(MaterialTheme.colorScheme.surfaceContainerLow)
                    .border(1.dp, MaterialTheme.colorScheme.outlineVariant, form)
                    .padding(start = 10.dp, end = 10.dp, top = 10.dp, bottom = 8.dp),
            ) {
                if (n.text.isNotBlank()) Text(mitLinks(n.text.trim(), MaterialTheme.colorScheme.primary), Modifier.padding(horizontal = 4.dp),
                    color = MaterialTheme.colorScheme.onSurface, fontSize = 14.sp, lineHeight = 19.sp)
                if (n.bilder.isNotEmpty()) {
                    BildRaster(n.bilder, onOeffnen = { offen = it }, modifier = Modifier.padding(top = 9.dp).fillMaxWidth())
                    Row(Modifier.padding(start = 4.dp, top = 7.dp), verticalAlignment = Alignment.CenterVertically) {
                        Icon(painterResource(R.drawable.ic_bild), null, Modifier.size(12.dp), tint = MaterialTheme.colorScheme.outline)
                        Text(if (n.bilder.size == 1) "Bildersuche · 1 Bild" else "Bildersuche · ${n.bilder.size} Bilder",
                            Modifier.padding(start = 5.dp), fontSize = 11.sp, color = MaterialTheme.colorScheme.outline)
                    }
                }
                if (n.videos.isNotEmpty()) VideoKarten(n.videos, Modifier.padding(top = 9.dp).fillMaxWidth())
            }
            offen?.let { BildVollbild(n.bilder, it) { offen = null } }
        } else {
            val form = RoundedCornerShape(18.dp, 18.dp, 18.dp, 6.dp)
            Text(
                mitLinks(n.text, if (n.fehler) MaterialTheme.colorScheme.onErrorContainer else MaterialTheme.colorScheme.primary),
                Modifier.widthIn(max = maxBreite).clip(form)
                    .background(if (n.fehler) MaterialTheme.colorScheme.errorContainer else MaterialTheme.colorScheme.surfaceContainerLow)
                    .border(1.dp, if (n.fehler) Color.Transparent else MaterialTheme.colorScheme.outlineVariant, form)
                    .padding(horizontal = 14.dp, vertical = 10.dp),
                color = if (n.fehler) MaterialTheme.colorScheme.onErrorContainer else MaterialTheme.colorScheme.onSurface,
                fontSize = 14.sp, lineHeight = 19.sp,
            )
        }
    }
}

/**
 * „...“, von links nach rechts aufgebaut, solange noch kein Zeichen der Antwort da ist. Alle drei Punkte stehen
 * immer im Text (unsichtbar, bis sie dran sind) und die Blase hat Rand und Schrift wie eine einzeilige Antwort –
 * so ändert sie ihre Größe nicht, bis das erste Zeichen kommt.
 */
@Composable
internal fun Tippt() {
    val form = RoundedCornerShape(18.dp, 18.dp, 18.dp, 6.dp)
    val schritt by rememberInfiniteTransition(label = "tippt").animateFloat(
        0f, 4f, infiniteRepeatable(tween(1600, easing = LinearEasing)), label = "schritt",
    )
    val farbe = MaterialTheme.colorScheme.onSurfaceVariant
    Text(
        buildAnnotatedString {
            repeat(3) { i -> withStyle(SpanStyle(color = if (schritt >= i + 1) farbe else Color.Transparent)) { append('.') } }
        },
        Modifier.clip(form).background(MaterialTheme.colorScheme.surfaceContainerLow)
            .border(1.dp, MaterialTheme.colorScheme.outlineVariant, form).padding(horizontal = 14.dp, vertical = 10.dp)
            .semantics { contentDescription = "Antwort kommt" },
        fontSize = 14.sp, lineHeight = 19.sp, fontWeight = FontWeight.Bold, letterSpacing = 1.sp,
    )
}
