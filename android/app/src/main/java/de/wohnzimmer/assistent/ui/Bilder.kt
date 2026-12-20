package de.wohnzimmer.assistent.ui

import android.content.ActivityNotFoundException
import android.content.Context
import android.content.Intent
import android.net.Uri
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.gestures.rememberTransformableState
import androidx.compose.foundation.gestures.transformable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.pager.HorizontalPager
import androidx.compose.foundation.pager.rememberPagerState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.clipToBounds
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import coil3.compose.AsyncImage
import coil3.compose.SubcomposeAsyncImage
import de.wohnzimmer.assistent.R
import de.wohnzimmer.assistent.daten.Bild
import kotlinx.coroutines.launch

/** Wie die Bilder in der Antwortblase liegen: Zeilen mit je (Bild-Index, Seitenverhältnis); „+N“ auf dem letzten. */
object BildAnordnung {
    data class Zeile(val bilder: List<Int>, val verhaeltnis: Float)

    /** 1: groß · 2: nebeneinander · 3: eine Reihe · ab 4: groß oben, drei klein darunter (letztes ggf. „+N“). */
    fun zeilen(anzahl: Int): List<Zeile> = when {
        anzahl <= 0 -> emptyList()
        anzahl == 1 -> listOf(Zeile(listOf(0), 16f / 10f))
        anzahl == 2 -> listOf(Zeile(listOf(0, 1), 2f * 4f / 3f))
        anzahl == 3 -> listOf(Zeile(listOf(0, 1, 2), 3f * 3f / 2f))
        else -> listOf(Zeile(listOf(0), 2f), Zeile(listOf(1, 2, 3), 3f * 4f / 3f))
    }

    /** Wie viele weitere Bilder es gibt, die im Raster nicht zu sehen sind. */
    fun mehr(anzahl: Int): Int = (anzahl - 4).coerceAtLeast(0)
}

/** Vorschaubilder unter der Antwort; Antippen öffnet [onOeffnen] mit dem Index. */
@Composable
fun BildRaster(bilder: List<Bild>, onOeffnen: (Int) -> Unit, modifier: Modifier = Modifier) {
    val mehr = BildAnordnung.mehr(bilder.size)
    Column(modifier.clip(RoundedCornerShape(13.dp)), verticalArrangement = Arrangement.spacedBy(3.dp)) {
        BildAnordnung.zeilen(bilder.size).forEach { zeile ->
            Row(Modifier.fillMaxWidth().aspectRatio(zeile.verhaeltnis), horizontalArrangement = Arrangement.spacedBy(3.dp)) {
                zeile.bilder.forEach { i ->
                    Box(Modifier.weight(1f).fillMaxSize().clickable { onOeffnen(i) }) {
                        Vorschau(bilder[i], Modifier.fillMaxSize())
                        if (mehr > 0 && i == 3) {
                            Box(Modifier.fillMaxSize().background(Color(0x7A141C1A)), contentAlignment = Alignment.Center) {
                                Text("+$mehr", color = Color.White, fontSize = 18.sp, fontWeight = FontWeight.Bold)
                            }
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun Vorschau(b: Bild, modifier: Modifier, groesse: Int = 22) {
    SubcomposeAsyncImage(
        model = b.klein, contentDescription = b.titel.ifBlank { "Bild" }, contentScale = ContentScale.Crop,
        modifier = modifier.background(MaterialTheme.colorScheme.surfaceVariant),
        error = { Platzhalter(groesse) }, loading = { Box(Modifier.fillMaxSize()) },
    )
}

@Composable
private fun Platzhalter(groesse: Int) {
    Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
        Icon(painterResource(R.drawable.ic_bild), null, Modifier.size(groesse.dp), tint = MaterialTheme.colorScheme.outline)
    }
}

/**
 * Vollbild: wischen zum nächsten Bild, zoomen mit zwei Fingern oder Doppeltippen, unten Titel, Seite und
 * „Quelle öffnen“, oben Schließen, Zählung und Teilen.
 */
@Composable
fun BildVollbild(bilder: List<Bild>, start: Int, onZu: () -> Unit) {
    val pager = rememberPagerState(initialPage = start.coerceIn(0, bilder.lastIndex)) { bilder.size }
    val scope = rememberCoroutineScope()
    val context = LocalContext.current
    var zoomt by remember { mutableStateOf(false) }   // gezoomt: Wischen verschiebt das Bild statt zu blättern
    Dialog(onDismissRequest = onZu, properties = DialogProperties(usePlatformDefaultWidth = false, decorFitsSystemWindows = false)) {
        Box(Modifier.fillMaxSize().background(Color(0xFF0D1110))) {
            Column(Modifier.fillMaxSize().safeDrawingPadding()) {
                Row(Modifier.fillMaxWidth().padding(horizontal = 14.dp, vertical = 8.dp), verticalAlignment = Alignment.CenterVertically) {
                    RunderKnopf(R.drawable.ic_x, "Schließen", onZu)
                    Text("${pager.currentPage + 1} / ${bilder.size}", Modifier.weight(1f), color = Color.White.copy(alpha = 0.9f),
                        fontSize = 14.sp, fontWeight = FontWeight.SemiBold, textAlign = androidx.compose.ui.text.style.TextAlign.Center)
                    RunderKnopf(R.drawable.ic_teilen, "Teilen") { teilen(context, bilder[pager.currentPage]) }
                }
                HorizontalPager(pager, Modifier.weight(1f).fillMaxWidth(), userScrollEnabled = !zoomt, key = { bilder[it].bild }) { seite ->
                    ZoomBild(bilder[seite], aktiv = seite == pager.currentPage, onZoom = { zoomt = it })
                }
                val b = bilder[pager.currentPage]
                Column(Modifier.fillMaxWidth().padding(start = 18.dp, end = 18.dp, top = 12.dp, bottom = 16.dp)) {
                    if (b.titel.isNotBlank()) Text(b.titel, color = Color.White, fontSize = 15.5.sp, fontWeight = FontWeight.SemiBold,
                        maxLines = 2, overflow = TextOverflow.Ellipsis)
                    // Eigene Anhänge (Datei auf dem Handy) haben keine Quelle im Netz
                    if (!b.bild.startsWith("file:")) Row(Modifier.padding(top = 3.dp), verticalAlignment = Alignment.CenterVertically) {
                        if (b.quelle.isNotBlank()) Text(b.quelle + " · ", color = Color.White.copy(alpha = 0.7f), fontSize = 12.5.sp)
                        Row(Modifier.clip(RoundedCornerShape(6.dp)).clickable { oeffnen(context, b.seite.ifBlank { b.bild }) }.padding(vertical = 4.dp),
                            verticalAlignment = Alignment.CenterVertically) {
                            Text("Quelle öffnen", color = Color(0xFF9FD8C9), fontSize = 12.5.sp, fontWeight = FontWeight.SemiBold)
                            Icon(painterResource(R.drawable.ic_extern), null, Modifier.padding(start = 4.dp).size(12.dp), tint = Color(0xFF9FD8C9))
                        }
                    }
                    if (bilder.size > 1) {
                        val film = rememberLazyListState()
                        LaunchedEffect(pager.currentPage) { film.animateScrollToItem((pager.currentPage - 2).coerceAtLeast(0)) }
                        LazyRow(Modifier.padding(top = 12.dp), state = film, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                            itemsIndexed(bilder, key = { _, x -> x.bild }) { i, x ->
                                val an = i == pager.currentPage
                                Box(
                                    Modifier.size(52.dp).clip(RoundedCornerShape(10.dp))
                                        .then(if (an) Modifier.border(2.dp, Color.White, RoundedCornerShape(10.dp)) else Modifier.alpha(0.55f))
                                        .clickable { scope.launch { pager.animateScrollToPage(i) } },
                                ) { Vorschau(x, Modifier.fillMaxSize(), 16) }
                            }
                        }
                    }
                }
            }
        }
    }
}

/** Ein Bild im Vollbild: erst die Vorschau, darüber das große Bild, sobald es geladen ist. */
@Composable
private fun ZoomBild(b: Bild, aktiv: Boolean, onZoom: (Boolean) -> Unit) {
    var faktor by remember { mutableFloatStateOf(1f) }
    var versatz by remember { mutableStateOf(Offset.Zero) }
    fun setzen(f: Float, v: Offset) {
        faktor = f.coerceIn(1f, 5f)
        versatz = if (faktor == 1f) Offset.Zero else v
        onZoom(faktor > 1f)
    }
    LaunchedEffect(aktiv) { if (!aktiv && faktor != 1f) setzen(1f, Offset.Zero) }   // weggeblättert: zurück auf 1×
    val zustand = rememberTransformableState { zoom, pan, _ -> setzen(faktor * zoom, versatz + pan * faktor) }
    Box(
        Modifier.fillMaxSize().clipToBounds()     // gezoomt nicht über Kopfzeile und Titel ragen
            .pointerInput(b.bild) { detectTapGestures(onDoubleTap = { if (faktor > 1f) setzen(1f, Offset.Zero) else setzen(2.5f, Offset.Zero) }) }
            .transformable(zustand, canPan = { faktor > 1f }),
        contentAlignment = Alignment.Center,
    ) {
        val ebene = Modifier.fillMaxSize().graphicsLayer {
            scaleX = faktor; scaleY = faktor; translationX = versatz.x; translationY = versatz.y
        }
        AsyncImage(model = b.klein, contentDescription = null, contentScale = ContentScale.Fit, modifier = ebene)
        AsyncImage(model = b.bild, contentDescription = b.titel.ifBlank { "Bild" }, contentScale = ContentScale.Fit, modifier = ebene)
    }
}

@Composable
private fun RunderKnopf(symbol: Int, beschreibung: String, onKlick: () -> Unit) {
    Box(Modifier.size(40.dp).clip(CircleShape).background(Color.White.copy(alpha = 0.12f)).clickable(onClick = onKlick),
        contentAlignment = Alignment.Center) {
        Icon(painterResource(symbol), beschreibung, Modifier.size(19.dp), tint = Color.White)
    }
}

private fun oeffnen(context: Context, adresse: String) {
    try {
        context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(adresse)).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
    } catch (e: ActivityNotFoundException) {
        // kein Browser – nichts zu tun
    }
}

private fun teilen(context: Context, b: Bild) {
    if (b.bild.startsWith("file:")) {      // Anhang: die Datei selbst teilen
        val datei = java.io.File(Uri.parse(b.bild).path.orEmpty())
        val uri = androidx.core.content.FileProvider.getUriForFile(context, "${context.packageName}.anhaenge", datei)
        val senden = Intent(Intent.ACTION_SEND).setType("image/jpeg").putExtra(Intent.EXTRA_STREAM, uri)
            .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
        context.startActivity(Intent.createChooser(senden, "Bild teilen").addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
        return
    }
    val text = listOf(b.titel, b.seite.ifBlank { b.bild }).filter { it.isNotBlank() }.joinToString("\n")
    val senden = Intent(Intent.ACTION_SEND).setType("text/plain").putExtra(Intent.EXTRA_TEXT, text)
    context.startActivity(Intent.createChooser(senden, "Bild teilen").addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
}
